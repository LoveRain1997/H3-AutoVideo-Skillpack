#![windows_subsystem = "windows"]

mod bridge;
mod console;
mod editor;
mod ui;
use bridge::{label, val};
use serde_json::Value;
use slint::{ComponentHandle, Model, ModelRc, VecModel};
use std::path::Path;
use ui::{Job, Param, Project, Studio};
use windows::{
    Win32::{
        System::Com::{
            CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED, CoCreateInstance, CoInitializeEx,
            CoTaskMemFree, CoUninitialize,
        },
        UI::Shell::{
            FOS_FORCEFILESYSTEM, FOS_PATHMUSTEXIST, FOS_PICKFOLDERS, FileOpenDialog,
            IFileOpenDialog, SIGDN_FILESYSPATH,
        },
    },
    core::w,
};

fn choose_folder() -> windows::core::Result<Option<String>> {
    // All COM objects die before the UI thread releases this apartment reference.
    struct Guard;
    impl Drop for Guard {
        fn drop(&mut self) {
            unsafe { CoUninitialize() }
        }
    }
    unsafe {
        CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok()?;
        let _guard = Guard;
        let dialog: IFileOpenDialog =
            CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER)?;
        dialog.SetOptions(
            dialog.GetOptions()? | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST,
        )?;
        dialog.SetTitle(w!("选择 H3 工程根目录"))?;
        if let Err(err) = dialog.Show(None) {
            if err.code().0 as u32 == 0x800704C7 {
                return Ok(None);
            }
            return Err(err);
        }
        let ptr = dialog.GetResult()?.GetDisplayName(SIGDN_FILESYSPATH)?;
        let text = ptr.to_string();
        CoTaskMemFree(Some(ptr.0.cast()));
        Ok(Some(text?))
    }
}

fn model<T: Clone + 'static>(items: Vec<T>) -> ModelRc<T> {
    ModelRc::new(VecModel::from(items))
}

fn fail(ui: &Studio, msg: String) {
    ui.set_busy(false);
    ui.set_failed(true);
    ui.set_message(msg.into());
}

fn select(ui: &Studio, index: i32) {
    let Some(job) = ui.get_jobs().row_data(index as usize) else {
        return;
    };
    if ui.get_tab() >= 2 {
        ui.set_tab(0);
    }
    ui.set_assets(ModelRc::default());

    ui.set_selected(index);
    ui.set_detail_message("正在读取分段参数…".into());
    ui.set_params(ModelRc::default());
    let path = ui.get_current_path().to_string();
    let id = job.code.to_string();
    let weak = ui.as_weak();
    ui.set_busy(true);
    std::thread::spawn(move || {
        let response = bridge::edit(&path, &id, serde_json::json!({"action":"list"}));
        let _ = weak.upgrade_in_event_loop(move |ui| {
            ui.set_busy(false);
            match response {
                Ok(values) => {
                    let params = editor::parameters(values);
                    let count = params.len();
                    ui.set_params(model(params));
                    ui.set_detail_message(format!("{count} 项参数 · 点击绿色名称修改").into());
                }
                Err(msg) => ui.set_detail_message(format!("参数不可用 · {msg}").into()),
            }
        });
    });
}

fn apply(
    ui: &Studio,
    path: String,
    report: bridge::Report,
    aspect: String,
    mp: String,
    index: i32,
) {
    let doc = &report.doc;
    let ex = &doc["execution_profile"]["execution"];
    let settings = &ex["settings"];
    let jobs = ex["jobs"].as_array().cloned().unwrap_or_default();
    let seconds = |j: &Value| {
        val(&j["seconds"])
            .parse::<f64>()
            .ok()
            .filter(|v| v.is_finite() && *v > 0.)
    };
    let longest = jobs.iter().filter_map(seconds).fold(0.0, f64::max);
    let total = jobs.iter().map(seconds).sum::<Option<f64>>();
    let scenes: std::collections::HashMap<_, _> = report
        .scenes
        .iter()
        .filter_map(|s| Some((s["id"].as_str()?, s)))
        .collect();
    let list = jobs
        .iter()
        .map(|j| {
            let job = val(&j["id"]);
            let scene = scenes.get(job.as_str()).copied().unwrap_or(&Value::Null);
            Job {
                code: job.into(),
                duration: seconds(j)
                    .map(|v| format!("{v:.2} s"))
                    .unwrap_or_else(|| "—".into())
                    .into(),
                fraction: seconds(j).map_or(0., |v| (v / longest) as f32),
                refs: scene["ref_files"]
                    .as_array()
                    .map_or(0, Vec::len)
                    .to_string()
                    .into(),
                audio: if scene["audio_file"].as_str().is_some_and(|v| !v.is_empty()) {
                    "有"
                } else {
                    "—"
                }
                .into(),
                strategy: label(j["strategy"].as_str().unwrap_or("")).into(),
                prompt: scene["prompt"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .unwrap_or("未在分段配置中找到提示词")
                    .into(),
                files: serde_json::json!({"refs":scene["ref_files"],"audio":scene["audio_file"]})
                    .to_string()
                    .into(),
                workflow: val(&j["workflow"]).into(),
            }
        })
        .collect::<Vec<_>>();
    let count = list.len() as i32;
    let title = Path::new(&path)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or(&path);
    ui.set_heading(title.into());
    ui.set_current_path(path.into());
    ui.set_route(label(doc["route"].as_str().unwrap_or("")).into());
    ui.set_stage(label(doc["suggested_stage"].as_str().unwrap_or("")).into());
    let backend = bridge::engine(&ex["engine"]);
    let channel = ex["channel"].as_str().unwrap_or("").to_uppercase();
    ui.set_engine(
        if channel.eq_ignore_ascii_case(&backend) {
            backend
        } else {
            format!("{backend} {channel}")
        }
        .into(),
    );
    let size = &ex["estimated_size"];
    ui.set_size_hint(
        match (size["width"].as_u64(), size["height"].as_u64()) {
            (Some(w), Some(h)) => format!("估算尺寸  {w} × {h}"),
            _ => "尺寸由工作流决定".to_owned(),
        }
        .into(),
    );
    ui.set_total(
        total
            .map_or("—".to_string(), |n| format!("{n:.2} s"))
            .into(),
    );
    ui.set_aspect(
        val(&settings["aspect_ratio"]["value"])
            .split_whitespace()
            .next()
            .unwrap_or("—")
            .into(),
    );
    let mp_value = val(&settings["megapixels"]["value"]);
    ui.set_mp(if mp_value.eq_ignore_ascii_case("auto") {
        "auto（智能清晰度·逐段计算）".to_string()
    } else {
        format!("{mp_value} MP")
    }
    .into());
    ui.set_fps(format!("{} fps", val(&settings["fps"]["value"])).into());
    let src = |key: &str| label(settings[key]["source"].as_str().unwrap_or(""));
    let ratio_src = src("aspect_ratio");
    let mp_src = src("megapixels");
    ui.set_origin(
        if ratio_src == mp_src {
            format!("来源 · {ratio_src}")
        } else {
            format!("画幅 {ratio_src}  /  预算 {mp_src}")
        }
        .into(),
    );
    let preview = !aspect.is_empty() || !mp.is_empty();
    ui.set_ratio_choice(aspect.as_str().into());
    ui.set_applied_ratio(aspect.into());
    ui.set_mp_choice(mp.as_str().into());
    ui.set_applied_mp(mp.into());
    ui.set_selected(-1);
    ui.set_jobs(model(list));
    let status = if preview {
        "已预览本次覆盖，原配置未更改"
    } else {
        "已读取工程配置"
    };
    let lock = if ex["engine_lock"]["status"] == "CONFIRMED" {
        "引擎已确认"
    } else {
        "引擎待确认"
    };
    let note = ex["warnings"]
        .as_array()
        .and_then(|a| a.first())
        .and_then(Value::as_str)
        .unwrap_or("");
    ui.set_message(format!("{status}    /    {lock}    {note}").into());
    ui.set_failed(false);
    ui.set_busy(false);
    if count > 0 {
        select(ui, index.clamp(0, count - 1));
    } else {
        ui.set_detail_message("当前范围没有视频分段".into());
        ui.set_params(ModelRc::default());
    }
}

fn open(ui: &Studio, path: String, aspect: String, mp: String) {
    ui.set_busy(true);
    let idx = if ui.get_current_path().as_str() == path {
        ui.get_selected()
    } else {
        ui.set_tab(0);
        0
    };
    let weak = ui.as_weak();
    std::thread::spawn(move || {
        let report = bridge::inspect(&path, &aspect, &mp);
        let _ = weak.upgrade_in_event_loop(move |ui| match report {
            Ok(data) => apply(&ui, path, data, aspect, mp, idx),
            Err(msg) => fail(&ui, msg),
        });
    });
}

fn filter(ui: &Studio, needle: &str) {
    let query = needle.trim().to_lowercase();
    let items = ui
        .get_library()
        .iter()
        .filter(|p| {
            [&p.title, &p.hint, &p.path]
                .iter()
                .any(|field| field.to_lowercase().contains(&query))
        })
        .collect();
    ui.set_projects(model(items));
}

fn refresh(ui: &Studio, path: Option<String>) {
    let weak = ui.as_weak();
    ui.set_busy(true);
    std::thread::spawn(move || {
        let result = bridge::cli(&["project", "list"]).map(|v| bridge::visible_projects(&v));
        let _ = weak.upgrade_in_event_loop(move |ui| {
            ui.set_busy(false);
            match result {
                Ok(rows) => {
                    ui.set_library(model(
                        rows.into_iter()
                            .map(|(path, title, hint)| Project {
                                path: path.into(),
                                title: title.into(),
                                hint: hint.into(),
                            })
                            .collect(),
                    ));
                    filter(&ui, ui.get_query().as_str());
                    ui.set_message("工程列表已刷新".into());
                    ui.set_failed(false);
                }
                Err(e) => fail(&ui, e),
            }
            if let Some(dir) = path {
                open(&ui, dir, String::new(), String::new());
            }
        });
    });
}

fn run() -> Result<(), slint::PlatformError> {
    slint::BackendSelector::new()
        .backend_name("winit".into())
        .renderer_name("software".into())
        .select()?;
    let ui = Studio::new()?;
    editor::bind(&ui);
    console::bind(&ui);
    let weak = ui.as_weak();
    ui.on_filter_projects(move |query| {
        if let Some(ui) = weak.upgrade() {
            filter(&ui, query.as_str());
        }
    });
    let weak = ui.as_weak();
    ui.on_browse(move || {
        if let Some(ui) = weak.upgrade() {
            match choose_folder() {
                Ok(Some(dir)) => open(&ui, dir, String::new(), String::new()),
                Ok(None) => (),
                Err(e) => fail(&ui, e.to_string()),
            }
        }
    });
    let weak = ui.as_weak();
    ui.on_reload(move || {
        if let Some(ui) = weak.upgrade() {
            refresh(
                &ui,
                (!ui.get_current_path().is_empty()).then(|| ui.get_current_path().to_string()),
            );
        }
    });
    let weak = ui.as_weak();
    ui.on_open_project(move |path| {
        if let Some(ui) = weak.upgrade() {
            open(&ui, path.to_string(), String::new(), String::new());
        }
    });
    let weak = ui.as_weak();
    ui.on_select_job(move |index| {
        if let Some(ui) = weak.upgrade() {
            select(&ui, index);
        }
    });
    let weak = ui.as_weak();
    ui.on_preview(move |ratio, mp| {
        if let Some(ui) = weak.upgrade() {
            open(
                &ui,
                ui.get_current_path().to_string(),
                ratio.to_string(),
                mp.to_string(),
            );
        }
    });
    let mut args = std::env::args().skip(1);
    let path = match args.next().as_deref() {
        Some("--project") => args.next(),
        Some(dir) => Some(dir.to_owned()),
        None => None,
    };
    let path = path.map(|arg| {
        std::path::absolute(&arg)
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or(arg)
    });
    ui.show()?;
    refresh(&ui, path);
    ui.run()
}

fn main() {
    if let Err(error) = run() {
        use windows::{
            Win32::UI::WindowsAndMessaging::{MB_ICONERROR, MessageBoxW},
            core::HSTRING,
        };
        unsafe {
            MessageBoxW(
                None,
                &HSTRING::from(error.to_string()),
                w!("H3 Studio"),
                MB_ICONERROR,
            );
        }
    }
}

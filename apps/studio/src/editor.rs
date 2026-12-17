use super::*;
use serde_json::json;
use ui::Asset;

pub fn parameters(data: Value) -> Vec<Param> {
    data["parameters"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|r| {
            !r["value"].is_null()
                && r["value"] != ""
                && !matches!(
                    r["key"].as_str(),
                    Some("engine.prompt" | "engine.prompt_neg")
                )
        })
        .map(|r| {
            let can = r["job_editable"] == true;
            Param {
                title: val(&r["label"]).into(),
                value: val(&r["value"]).into(),
                source: format!(
                    "{}{}",
                    label(r["source"].as_str().unwrap_or("")),
                    if r["differs"] == true {
                        " · 待构建"
                    } else {
                        ""
                    }
                )
                .into(),
                key: if can {
                    val(&r["key"]).into()
                } else {
                    Default::default()
                },
            }
        })
        .collect()
}

fn thumbnail(root: &Path, name: &str) -> Option<image::RgbaImage> {
    let file = root.join(name).canonicalize().ok()?;
    if !file.starts_with(root) || !file.is_file() || file.metadata().ok()?.len() > 32 * 1024 * 1024
    {
        return None;
    }
    let mut reader = image::ImageReader::open(file).ok()?;
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(8192);
    limits.max_image_height = Some(8192);
    limits.max_alloc = Some(96 * 1024 * 1024);
    reader.limits(limits);
    Some(reader.decode().ok()?.thumbnail(320, 180).to_rgba8())
}

pub fn bind(ui: &Studio) {
    let weak = ui.as_weak();
    ui.on_details(move |tab| {
        let Some(ui) = weak.upgrade() else { return };
        let Some(job) = ui.get_jobs().row_data(ui.get_selected() as usize) else {
            return;
        };
        let path = ui.get_current_path().to_string();
        let files: Value = serde_json::from_str(&job.files).unwrap_or_default();
        ui.set_tab(tab);
        ui.set_busy(true);
        let weak = ui.as_weak();
        std::thread::spawn(move || {
            if tab == 2 {
                let root = Path::new(&path).canonicalize().ok();
                let mut rows = Vec::new();
                for name in files["refs"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_str)
                {
                    let thumb = root.as_ref().and_then(|p| thumbnail(p, name));
                    rows.push((name.to_owned(), thumb));
                }
                if let Some(audio) = files["audio"].as_str().filter(|s| !s.is_empty()) {
                    rows.push((format!("音频 · {audio}"), None));
                }
                let _ = weak.upgrade_in_event_loop(move |ui| {
                    ui.set_assets(model(
                        rows.into_iter()
                            .map(|(name, pixels)| Asset {
                                name: name.into(),
                                loaded: pixels.is_some(),
                                thumb: pixels
                                    .map(|p| {
                                        slint::Image::from_rgba8(slint::SharedPixelBuffer::<
                                            slint::Rgba8Pixel,
                                        >::clone_from_slice(
                                            p.as_raw(),
                                            p.width(),
                                            p.height(),
                                        ))
                                    })
                                    .unwrap_or_default(),
                            })
                            .collect(),
                    ));
                    ui.set_busy(false);
                });
            } else {
                let report = bridge::cli(&["task", "list", &path])
                    .map(|v| {
                        let lines = v["tasks"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .map(|t| {
                                format!(
                                    "{}\n{}   /   {}",
                                    val(&t["task_id"]),
                                    val(&t["state"]),
                                    val(&t["phase"])
                                )
                            })
                            .collect::<Vec<_>>();
                        if lines.is_empty() {
                            "暂无任务记录".into()
                        } else {
                            lines.join("\n\n")
                        }
                    })
                    .unwrap_or_else(|e| e);
                let _ = weak.upgrade_in_event_loop(move |ui| {
                    ui.set_tasks(report.into());
                    ui.set_busy(false);
                });
            }
        });
    });
    let weak = ui.as_weak();
    ui.on_edit(move |action,key|{
        let Some(ui)=weak.upgrade() else{return};
        let Some(job)=ui.get_jobs().row_data(ui.get_selected() as usize) else{return};
        let path=ui.get_current_path().to_string();
        let id=job.code.to_string();
        let action=action.to_string();
        let key=key.to_string();
        let draft=ui.get_draft().to_string();
        let req=json!({"action":action,"key":key,"value":draft,"revision":ui.get_revision().as_str(),
                       "before":ui.get_before().as_str(),"preview":ui.get_token().as_str()});
        ui.set_busy(true);
        let weak=ui.as_weak();
        std::thread::spawn(move ||{
            let res=bridge::edit(&path,&id,req);
            let _=weak.upgrade_in_event_loop(move |ui|{
                ui.set_busy(false);
                let doc=match res {Ok(doc)=>doc,Err(e)=>{
                    if action=="read"{fail(&ui,e);}else{ui.set_feedback(e.into());}return;
                }};
                ui.set_revision(val(&doc["revision"]).into());
                ui.set_token(Default::default());
                match action.as_str(){
                    "read"=>{
                        ui.set_field(key.clone().into());
                        ui.set_edit_title(format!("{id}   /   {key}    ·    {}",val(&doc["path"])).into());
                        let value=&doc["value"];
                        let draft=if value.is_boolean(){value.to_string()}else{val(value)};
                        let choices=if value.is_boolean(){vec!["true".into(),"false".into()]}else{
                            doc["options"].as_array().into_iter().flatten().map(|x|val(x).into()).collect()
                        };
                        ui.set_choices(model(choices));
                        ui.set_original(draft.clone().into());
                        ui.set_draft(draft.into());
                        ui.set_before(Default::default());
                        ui.set_feedback("只修改当前段的源文件。保存后需重新检查与构建。".into());
                        ui.set_editing(true);
                    }
                    "preview"=>{
                        ui.set_checked(draft.into());
                        ui.set_token(val(&doc["preview"]).into());
                        ui.set_feedback("源文件校验通过，可保存。未执行构建、授权检查或生成。".into());
                    }
                    _=>{
                        let msg=if action=="save"{
                            ui.set_before(val(&doc["before"]).into());
                            "已保存源文件。关闭此窗口前可撤销，已编译工程未更新。"
                        }else{
                            ui.set_before(Default::default());
                            ui.set_editing(false);
                            ui.set_draft(Default::default());
                            ui.set_original(Default::default());
                            ui.set_checked(Default::default());
                            "已撤销，源文件已恢复。"
                        };
                        ui.set_feedback(msg.into());ui.set_message(msg.into());ui.set_failed(false);
                        select(&ui,ui.get_selected());
                    }
                }
            });
        });
    });
}

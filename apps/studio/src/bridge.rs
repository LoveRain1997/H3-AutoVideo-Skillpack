//! Narrow, read-only adapter. Never execute a project-local launcher or a shell.
use serde_json::Value;
use std::{
    env, fs,
    os::windows::process::CommandExt,
    path::{Path, PathBuf},
    process::Command,
};

pub type Result<T> = std::result::Result<T, String>;

pub fn root() -> Result<PathBuf> {
    let exe = env::current_exe().map_err(|e| e.to_string())?;
    let candidates = env::var_os("H3_SKILLPACK_ROOT")
        .map(PathBuf::from)
        .into_iter()
        .chain(exe.ancestors().skip(1).flat_map(|p| [p.to_path_buf(), p.join("skillpack")]));
    candidates
        .into_iter()
        .find(|p| p.join("scripts/h3av.py").is_file() && p.join("SKILL.md").is_file())
        .ok_or("找不到 Skillpack。请把程序放在仓库 dist 目录，或设置 H3_SKILLPACK_ROOT。".into())
}

pub fn cli(args: &[&str]) -> Result<Value> {
    cli_input(args, None)
}
pub fn cli_input(args: &[&str], input: Option<Value>) -> Result<Value> {
    let result = execute(args, input, true)?;
    if !result.status.success() {
        let stderr = String::from_utf8_lossy(&result.stderr);
        let stdout = String::from_utf8_lossy(&result.stdout);
        return Err(format!("{} {}", stderr.trim(), stdout.trim())
            .trim()
            .chars()
            .take(400)
            .collect());
    }
    serde_json::from_slice(&result.stdout).map_err(|e| format!("无法解析 CLI 响应。{e}"))
}

fn execute(args: &[&str], input: Option<Value>, json: bool) -> Result<std::process::Output> {
    use std::{io::Write, process::Stdio};
    let dir = root()?;
    let python = env::var_os("H3_STUDIO_PYTHON")
        .or_else(|| env::var_os("H3AV_PYTHON"))
        .or_else(|| {
            if dir.file_name()?.to_str()?.eq_ignore_ascii_case("skillpack") {
                let p = dir.parent()?.join("runtime").join("python").join("python.exe");
                if p.is_file() { return Some(p.into_os_string()); }
            }
            None
        })
        .unwrap_or_else(|| "python.exe".into());
    let mut command = Command::new(python);
    if dir.file_name().and_then(|n| n.to_str()).map_or(false, |n| n.eq_ignore_ascii_case("skillpack")) {
        if let Some(base) = dir.parent() {
            let models = base.join("models");
            if models.is_dir() {
                if ["COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS"].iter().all(|k| env::var_os(k).map_or(true, |v| v.is_empty())) {
                    command.env("COMFYUI_MODELS_DIR", &models);
                }
                if env::var_os("TELA_MODELS").is_none() {
                    command.env("TELA_MODELS", &models);
                }
            }
            let cf = base.join("ComfyUI");
            if cf.join("main.py").is_file() && env::var_os("COMFYUI_ROOT").is_none() {
                command.env("COMFYUI_ROOT", cf);
            }
        }
    }
    let mut child = command
        .current_dir(&dir)
        .env("H3_SKILLPACK_ROOT", &dir)
        .env("PYTHONUTF8", "1")
        .args(["-X", "utf8", "-B"])
        .arg(dir.join("scripts/h3av.py"))
        .args(args)
        .args(json.then_some("--json"))
        .creation_flags(0x08000000)
        .stdin(if input.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("无法启动 Python，请检查 H3_STUDIO_PYTHON。{e}"))?;
    if let Some(doc) = input {
        let sent = child
            .stdin
            .take()
            .unwrap()
            .write_all(doc.to_string().as_bytes());
        if let Err(e) = sent {
            let _ = child.wait();
            return Err(e.to_string());
        }
    }
    let result = child.wait_with_output().map_err(|e| e.to_string())?;
    Ok(result)
}

pub fn diagnosis(path: &str, mode: &str) -> Result<String> {
    let args = match mode {
        "doctor" => vec!["doctor", "--strict"],
        "inspect" => vec!["inspect", "--project", path],
        "build" | "run" => vec![mode, "--project", path, "--preflight-only"],
        _ => return Err("未知检查".into()),
    };
    let out = execute(&args, None, false)?;
    let status = match out.status.code() {
        Some(0) => "完成",
        Some(3) => "未执行",
        _ => "未通过",
    };
    Ok(format!(
        "{}   ·   h3av {}\n\n{}\n{}",
        status,
        args.join(" "),
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    ))
}

pub fn val(x: &Value) -> String {
    match x {
        Value::String(s) => s.clone(),
        Value::Array(a) if a.iter().all(Value::is_string) => {
            a.iter().map(val).collect::<Vec<_>>().join(" · ")
        }
        Value::Null => "—".into(),
        Value::Bool(b) => {
            if *b {
                "开启".into()
            } else {
                "关闭".into()
            }
        }
        _ => x.to_string(),
    }
}

pub fn visible_projects(list: &Value) -> Vec<(String, String, String)> {
    let mut items = list["projects"].as_array().cloned().unwrap_or_default();
    items.sort_by(|a, b| b["last_seen"].as_str().cmp(&a["last_seen"].as_str()));
    items
        .iter()
        .filter(|j| j["exists"] == true)
        .filter_map(|p| {
            Some((
                p["path"].as_str()?.to_string(),
                val(&p["name"]),
                format!("{}    /    {} 段", engine(&p["engine"]), val(&p["scenes"])),
            ))
        })
        .collect()
}

pub fn engine(x: &Value) -> String {
    match x.as_str() {
        Some("comfyui") => "ComfyUI".into(),
        Some("tela") => "Tela".into(),
        _ => val(x),
    }
}

pub fn label(x: &str) -> &str {
    match x {
        "dance" => "舞蹈",
        "drama" => "短剧",
        "motion_transfer" => "动作迁移",
        "galgame" => "互动叙事",
        "design" => "导演设计",
        "prompts" => "提示词",
        "preflight" => "执行前检查",
        "capability" => "能力决策",
        "build" => "构建",
        "final" => "交付检查",
        "intake" => "需求整理",
        "engine_default" => "引擎默认",
        "defaults" => "默认值",
        "package_default" => "包默认",
        "project" => "工程",
        "job" => "分段",
        "workflow" => "工作流",
        "cli" => "本次预览",
        "derived" => "派生",
        "target" => "目标",
        "run" => "本次运行",
        "single_pass" => "单次渲染",
        "windowed_long_video" => "窗口化长视频",
        "" => "—",
        _ => x,
    }
}

pub struct Report {
    pub doc: Value,
    pub scenes: Vec<Value>,
}
pub fn inspect(path: &str, aspect: &str, mp: &str) -> Result<Report> {
    let ratio = format!("--run-arg=--aspect-ratio={aspect}");
    let pixels = format!("--run-arg=--megapixels={mp}");
    let mut args = vec!["inspect", "--project", path];
    if !aspect.is_empty() {
        args.push(&ratio);
    }
    if !mp.is_empty() {
        args.push(&pixels);
    }
    let doc = cli(&args)?;
    let profile = &doc["execution_profile"];
    if !profile.is_object() {
        return Err(format!(
            "当前阶段为{}，请先用 Skillpack 完成视频工程构建。",
            label(doc["suggested_stage"].as_str().unwrap_or(""))
        ));
    }
    let config = match profile["execution"]["config"].as_str() {
        Some("project.tela.json") => "project.tela.json",
        Some("project.json") => "project.json",
        _ => return Err("不支持此配置文件，请核对工程目录。".into()),
    };
    let content = fs::read_to_string(Path::new(path).join(config)).map_err(|e| e.to_string())?;
    let config: Value =
        serde_json::from_str(content.trim_start_matches('\u{feff}')).map_err(|e| e.to_string())?;
    let scenes = config["scenes"].as_array().cloned().unwrap_or_default();
    Ok(Report { doc, scenes })
}

pub fn edit(path: &str, job: &str, input: Value) -> Result<Value> {
    cli_input(&["project", "edit", path, "--job", job], Some(input))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn job_source_round_trip() {
        use serde_json::json;
        let dir = env::temp_dir().join(format!(
            "Studio 编辑-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&dir).unwrap();
        fs::create_dir(dir.join("task")).unwrap();
        fs::create_dir(dir.join("prompts")).unwrap();
        let project = dir.to_str().unwrap();
        let compiled=json!({"engine":"tela","video_workflow":"workflow.api.json","scenes":[{"id":"S01"},{"id":"S02"}]}).to_string();
        fs::write(dir.join("project.json"), &compiled).unwrap();
        fs::write(
            dir.join("workflow.api.json"),
            json!({"1":{"class_type":"TelaVideo","inputs":{"cfg":1.0,"steps":6}}}).to_string(),
        )
        .unwrap();
        fs::write(
            dir.join("task/segment-plan.json"),
            r#"{"segments":[{"id":"S01","seconds":2},{"id":"S02","seconds":2}]}"#,
        )
        .unwrap();
        let cfg = dir.join("task/build-config.json");
        fs::write(&cfg,r#"{"engine":"tela","video_workflow":"workflow.api.json","scenes":{"from":"segment_plan","prompt_file":"prompts/seg{nn}.md"}}"#).unwrap();
        let prompt = dir.join("prompts/seg01.md");
        fs::write(&prompt, "\u{feff}## H3 BODY\r\n原文\r\n").unwrap();
        let call = |req| edit(project, "S01", req);
        for (file, key, bad, value) in [
            (&prompt, "prompt", "## H3 BODY\n", "## H3 BODY\n新内容\n"),
            (&cfg, "sampler.cfg", "NaN", "1.2"),
        ] {
            let raw = fs::read(file).unwrap();
            let info = call(json!({"action":"read","key":key})).unwrap();
            let mut req =
                json!({"key":key,"revision":info["revision"],"action":"preview","value":bad});
            assert!(call(req.clone()).is_err());
            req["value"] = json!(value);
            let check = call(req.clone()).unwrap();
            assert_eq!(raw, fs::read(file).unwrap());
            req["action"] = json!("save");
            assert!(call(req.clone()).is_err());
            req["preview"] = check["preview"].clone();
            let saved = call(req.clone()).unwrap();
            assert!(call(req).is_err());
            let changed = fs::read(file).unwrap();
            if key == "prompt" {
                assert_eq!(changed, "\u{feff}## H3 BODY\r\n新内容\r\n".as_bytes());
            } else {
                let s = String::from_utf8(changed.clone()).unwrap();
                assert!(s.contains("S01") && s.contains("1.2") && !s.contains("S02"));
            }
            let undo = json!({"action":"undo","key":key,"revision":saved["revision"],"before":saved["before"]});
            fs::write(file, "external").unwrap();
            assert!(call(undo.clone()).is_err());
            assert_eq!(fs::read(file).unwrap(), b"external");
            fs::write(file, changed).unwrap();
            call(undo).unwrap();
            assert_eq!(raw, fs::read(file).unwrap());
        }
        assert_eq!(
            fs::read_to_string(dir.join("project.json")).unwrap(),
            compiled
        );
        fs::write(
            dir.join("task/director-plan.json"),
            r#"{"scenes":[{"jobs":[{"job_id":"S01","duration_seconds":2}]}]}"#,
        )
        .unwrap();
        fs::write(&cfg,r#"{"scenes":{"from":"director_plan","file":"task/director-plan.json","prompt_file":"prompts/seg{nn}.md"}}"#).unwrap();
        assert_eq!(
            call(json!({"action":"read","key":"prompt"})).unwrap()["path"],
            "prompts/seg01.md"
        );
        fs::write(
            &cfg,
            r#"{"scenes":{"from":"segment_plan","prompt_file":"prompts/../other.md"}}"#,
        )
        .unwrap();
        fs::write(dir.join("other.md"), "x").unwrap();
        assert!(call(json!({"action":"read","key":"prompt"})).is_err());
        assert!(
            dir.starts_with(env::temp_dir())
                && dir
                    .file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("Studio 编辑-")
        );
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn inspect_preview_does_not_write_the_project() {
        let dir = env::temp_dir().join(format!(
            "H3 Studio 只读测试 {}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&dir).unwrap();
        let path = dir.join("project.json");
        let contents = serde_json::json!({
            "engine":"tela","mode":"dance","video_workflow":"workflow.api.json",
            "defaults":{"fps":24},"output":{"aspect_ratio":"9:16","megapixels":1.0,"align":32},
            "scenes":[{"id":"S01","seconds":2,"prompt":"保留原文"}]
        })
        .to_string();
        fs::write(&path, &contents).unwrap();
        let before = inspect(dir.to_str().unwrap(), "", "").unwrap();
        let after = inspect(dir.to_str().unwrap(), "16:9", "1.2").unwrap();
        assert_eq!(
            before.doc["execution_profile"]["execution"]["estimated_size"]["width"],
            736
        );
        assert_eq!(
            after.doc["execution_profile"]["execution"]["estimated_size"]["width"],
            1472
        );
        assert_eq!(
            after.doc["execution_profile"]["execution"]["estimated_size"]["height"],
            832
        );
        assert_eq!(after.scenes[0]["prompt"], "保留原文");
        assert_eq!(fs::read_to_string(&path).unwrap(), contents);
        fs::remove_file(&path).unwrap();
        fs::remove_dir(&dir).unwrap();
    }
    #[test]
    fn existing_only_newest_first() {
        let p = serde_json::json!({"projects":[{"exists":false,"path":"gone"},
            {"path":"old","exists":true,"last_seen":"2026-01"},
            {"path":"新工程","exists":true,"last_seen":"2026-05"}]});
        let rows = visible_projects(&p);
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].0, "新工程");
    }
    #[test]
    fn zero_and_false_are_visible() {
        assert_eq!(val(&Value::from(false)), "关闭");
        assert_eq!(val(&Value::from(0)), "0");
    }
}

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
        .chain(exe.ancestors().skip(1).map(Path::to_path_buf));
    candidates
        .into_iter()
        .find(|p| p.join("scripts/h3av.py").is_file() && p.join("SKILL.md").is_file())
        .ok_or("找不到 Skillpack。请把程序放在仓库 dist 目录，或设置 H3_SKILLPACK_ROOT。".into())
}

pub fn cli(args: &[&str]) -> Result<Value> {
    let dir = root()?;
    let python = env::var_os("H3_STUDIO_PYTHON").unwrap_or_else(|| "python.exe".into());
    let result = Command::new(python)
        .current_dir(&dir)
        .env("H3_SKILLPACK_ROOT", &dir)
        .env("PYTHONUTF8", "1")
        .args(["-X", "utf8", "-B"])
        .arg(dir.join("scripts/h3av.py"))
        .args(args)
        .arg("--json")
        .creation_flags(0x08000000)
        .output()
        .map_err(|e| format!("无法启动 Python，请检查 H3_STUDIO_PYTHON。{e}"))?;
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

pub fn parameters(path: &str, job: &str) -> Result<Vec<(String, String, String)>> {
    let data = cli(&["params", "show", "--project", path, "--job", job])?;
    let records = data["parameters"].as_array().ok_or("此工程尚无参数目录")?;
    Ok(records
        .iter()
        .filter(|r| {
            !r["value"].is_null()
                && r["value"] != ""
                && !matches!(
                    r["parameter_id"].as_str(),
                    Some("engine.prompt" | "engine.prompt_neg")
                )
        })
        .map(|r| {
            (
                val(&r["label"]),
                val(&r["value"]),
                label(r["source"].as_str().unwrap_or("")).to_string(),
            )
        })
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;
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

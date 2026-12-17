use super::*;
use bridge::Result as CliResult;

fn snapshot(path: &str, id: &str, op: &str, revision: &str) -> CliResult<Value> {
    let mut receipt = String::new();
    if matches!(op, "pause" | "resume" | "stop") {
        bridge::cli(&["task", op, path, "--id", id, "--expect", revision])?;
        receipt = format!("已提交 {op} 请求，请刷新核对实际状态。\n");
    }
    let mut report = bridge::cli(&["task", "status", path, "--id", id, "--monitor"])
        .map_err(|e| format!("{receipt}{e}"))?;
    let state = match report["state"].as_str().unwrap_or("") {
        "running" => "运行中",
        "paused" => "已暂停",
        "resume_requested" => "已请求继续",
        "pause_requested" => "已请求暂停",
        "stop_requested" => "已请求停止",
        "stopping" => "正在停止",
        "completed" => "已完成",
        "cancelled" => "已取消",
        "failed" => "失败",
        "queued" => "排队中",
        other => other,
    };
    let text = format!(
        "{receipt}{}    ·    {}    /    {}    ·    PID {}    ·    {}\n{}\n{}\n日志末尾   /   最多 80 行，64 KiB\n\n{}",
        id,
        state,
        val(&report["phase"]),
        val(&report["pid"]),
        val(&report["updated_at"]),
        report["attention"].as_str().unwrap_or(""),
        report["error"].as_str().unwrap_or(""),
        report["tail"]
            .as_str()
            .filter(|s| !s.is_empty())
            .unwrap_or("暂无日志")
    );
    report["text"] = Value::String(text);
    Ok(report)
}

fn load(path: &str, id: &str, op: &str, revision: &str) -> CliResult<Value> {
    if op == "tasks" {
        let data = bridge::cli(&["task", "list", path])?;
        let ids = data["tasks"]
            .as_array()
            .ok_or("缺少任务列表")?
            .iter()
            .filter_map(|v| v["task_id"].as_str())
            .collect::<Vec<_>>();
        let mut result = match ids.first() {
            None => serde_json::json!({"text":"暂无任务记录"}),
            Some(first) => snapshot(path, first, "refresh", "")
                .unwrap_or_else(|e| serde_json::json!({"text":e,"task_id":first})),
        };
        result["ids"] = serde_json::json!(ids);
        Ok(result)
    } else if matches!(op, "refresh" | "pause" | "resume" | "stop") {
        snapshot(path, id, op, revision)
    } else {
        bridge::diagnosis(path, op).map(|text| serde_json::json!({"text":text}))
    }
}

pub fn bind(ui: &Studio) {
    let weak = ui.as_weak();
    ui.on_operation(move |op, id| {
        let Some(ui) = weak.upgrade() else { return };
        if ui.get_busy() {
            return;
        }
        let path = ui.get_current_path().to_string();
        let op = op.to_string();
        let id = id.to_string();
        let revision = ui.get_snapshot_id().to_string();
        ui.set_busy(true);
        ui.set_console_open(true);
        ui.set_editing(true);
        ui.set_pending(Default::default());
        ui.set_can_pause(false);
        ui.set_can_resume(false);
        ui.set_can_stop(false);
        ui.set_snapshot_id(Default::default());
        if !matches!(op.as_str(), "refresh" | "pause" | "resume" | "stop") {
            ui.set_panel(op.as_str().into());
            ui.set_task_ids(ModelRc::default());
            ui.set_task_id(Default::default());
        }
        if !id.is_empty() {
            ui.set_task_id(id.as_str().into());
        }
        ui.set_report("正在调用本地 CLI…".into());
        let weak = ui.as_weak();
        std::thread::spawn(move || {
            let result = load(&path, &id, &op, &revision);
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                let doc = match result {
                    Ok(data) => data,
                    Err(e) => {
                        ui.set_report(e.into());
                        return;
                    }
                };
                if let Some(ids) = doc["ids"].as_array() {
                    ui.set_task_ids(model(ids.iter().map(|s| val(s).into()).collect()));
                    ui.set_task_id(doc["task_id"].as_str().unwrap_or("").into());
                }
                ui.set_report(val(&doc["text"]).into());
                ui.set_snapshot_id(doc["revision"].as_str().unwrap_or("").into());
                let can = |name: &str| {
                    doc["actions"]
                        .as_array()
                        .is_some_and(|a| a.iter().any(|v| v == name))
                };
                ui.set_can_pause(can("pause"));
                ui.set_can_resume(can("resume"));
                ui.set_can_stop(can("stop"));
            });
        });
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::{env, fs};
    fn fixture(name: &str) -> std::path::PathBuf {
        let dir = env::temp_dir().join(format!(
            "Studio-{name}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&dir).unwrap();
        fs::write(
            dir.join("project.json"),
            r#"{"engine":"tela","mode":"dance","scenes":[{"id":"S01","seconds":2}]}"#,
        )
        .unwrap();
        dir
    }
    #[test]
    fn static_checks_return_reasons_without_running_project_scripts() {
        let dir = fixture("checks");
        fs::create_dir(dir.join("task")).unwrap();
        for file in ["task/build.py", "run_all.py"] {
            fs::write(
                dir.join(file),
                "from pathlib import Path\nPath(__file__).with_suffix('.started').touch()",
            )
            .unwrap();
        }
        for (mode, file) in [("build", "task/build.started"), ("run", "run_all.started")] {
            let report = bridge::diagnosis(dir.to_str().unwrap(), mode).unwrap();
            assert!(
                report.contains("--preflight-only")
                    && report.contains("NEXT_ACTION")
                    && !report.starts_with("完成"),
                "{report}"
            );
            assert!(!dir.join(file).exists());
        }
        assert!(bridge::diagnosis(dir.to_str().unwrap(), "start").is_err());
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn monitor_limits_logs_and_guards_control() {
        let dir = fixture("monitor");
        let path = dir.to_str().unwrap();
        let folder = dir.join("runs/test");
        fs::create_dir_all(&folder).unwrap();
        let state = folder.join("task-state.json");
        let control = folder.join("control.json");
        let record = |status: &str, project: &str, pid: u32| {
            fs::write(
                &state,
                json!({"schema":"task-state/v1","task_id":"test","project":project,
                "state":status,"phase":"videos","pid":pid})
                .to_string(),
            )
            .unwrap();
        };
        let pid = std::process::id();
        record("running", path, pid);
        fs::write(
            folder.join("task.log"),
            format!("{}\n{}末行", "x".repeat(100000), "日志\n".repeat(90)),
        )
        .unwrap();
        let first = load(path, "", "tasks", "").unwrap();
        assert_eq!(first["tail"].as_str().unwrap().lines().count(), 80);
        assert!(first["text"].as_str().unwrap().ends_with("末行"));
        let revision = first["revision"].as_str().unwrap();
        assert!(load(path, "test", "resume", revision).is_err());
        record("paused", path, pid);
        assert!(load(path, "test", "stop", revision).is_err());
        assert!(!control.exists());
        for (status, action, value) in [
            ("running", "pause", "pause"),
            ("paused", "resume", "run"),
            ("running", "stop", "stop"),
        ] {
            record(status, path, pid);
            let doc = snapshot(path, "test", "refresh", "").unwrap();
            snapshot(path, "test", action, doc["revision"].as_str().unwrap()).unwrap();
            assert_eq!(
                serde_json::from_slice::<Value>(&fs::read(&state).unwrap()).unwrap()["state"],
                status
            );
            assert!(snapshot(path, "test", action, doc["revision"].as_str().unwrap()).is_err());
            let actual: Value = serde_json::from_slice(&fs::read(&control).unwrap()).unwrap();
            assert_eq!(actual["action"], value);
            fs::remove_file(&control).unwrap();
        }
        for (status, project, id) in [
            ("completed", path, pid),
            ("running", "elsewhere", pid),
            ("running", path, 0),
        ] {
            record(status, project, id);
            let row = snapshot(path, "test", "refresh", "").unwrap();
            assert_eq!(row["actions"], json!([]));
            assert!(snapshot(path, "test", "stop", row["revision"].as_str().unwrap()).is_err());
            assert!(!control.exists());
        }
        assert!(snapshot(path, "../test", "refresh", "").is_err());
        fs::remove_dir_all(dir).unwrap();
    }
}

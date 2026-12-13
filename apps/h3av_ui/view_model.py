"""界面要显示的表格数据（纯函数）。

为什么要单独一层：tkinter 需要屏幕才能建窗口，而「该显示哪些行、怎么排版」是
纯数据。把它拆出来，就能在没有显示器的环境里测（tests/test_h3av_ui.py），
界面代码只剩「把行画出来」。
"""
from __future__ import annotations

import json

PARAM_COLUMNS = ("参数", "显示名", "类型", "当前值", "来源", "选项 / 枚举",
                 "引擎映射", "层级", "重建/重载/重出片", "兼容性")
LORA_COLUMNS = ("LoRA", "已装", "已登记", "模式要求", "当前强度", "当前模式")
MODEL_COLUMNS = ("类别", "文件", "格式 / 量化", "已装", "已登记", "模式要求")
ARTIFACT_COLUMNS = ("类别", "名称", "路径")
CONTROL_COLUMNS = ("控制项", "显示名", "当前值", "可改层", "说明")
RESOLUTION_COLUMNS = ("内容", "来源 / 槽位")
TASK_COLUMNS = ("编号", "状态", "正在做", "开始时间", "更新时间")
ENGINE_COLUMNS = ("引擎", "当前", "状态", "配置", "工作流", "说明")
ENGINE_SCAN_COLUMNS = ("工具", "状态", "位置", "模型 / LoRA", "服务")
ENGINE_ASSET_COLUMNS = ("用途", "名字", "当前值", "状态")

ENGINE_LABELS = {"comfyui": "ComfyUI", "tela": "Tela"}
TASK_STATE_LABELS = {
    "queued": "排队中", "running": "生成中", "pause_requested": "正在暂停",
    "paused": "已暂停", "stop_requested": "正在停止", "stopping": "正在停止",
    "completed": "已完成", "failed": "失败", "stopped": "已停止",
}


def friendly_engine(engine) -> str:
    """给普通用户看的引擎名；不认识的原样返回。"""
    key = str(engine or "").strip().lower()
    return ENGINE_LABELS.get(key, str(engine or "-"))


def task_state_text(state) -> str:
    key = str(state or "").strip().lower()
    return TASK_STATE_LABELS.get(key, key or "-")


def latest_task(tasks: list[dict]) -> dict:
    """最近创建的任务；时间戳是 ISO 字符串，可直接比较。"""
    rows = [row for row in (tasks or []) if isinstance(row, dict)]
    if not rows:
        return {}
    return max(rows, key=lambda row: str(row.get("created_at")
                                         or row.get("updated_at") or ""))


ACTIVE_TASK_STATES = {"queued", "running", "pause_requested", "paused",
                      "stop_requested", "stopping"}


def project_readiness(state: dict | None = None, tasks: list[dict] | None = None,
                      scan: dict | None = None, models: dict | None = None,
                      output_exists: bool = False) -> dict:
    """生成前检查：把现有 CLI 数据压成四张卡，不让界面自己推断业务。

    只做展示层汇总，不执行命令、不改工程。返回：
      items: 四张卡的 {key,title,status,detail,action}
      blockers: 会阻止生成的原因（模型缺失/引擎没找到/项目没分段）
      ready: True 全就绪；False 有明确阻塞；None 还有未检查项
      next_action / next_action_kind: 首页“下一步”按钮
    """
    state = state if isinstance(state, dict) else {}
    tasks = [row for row in (tasks or []) if isinstance(row, dict)]
    items: list[dict] = []
    blockers: list[str] = []

    path = str(state.get("path") or "").strip()
    scenes = state.get("scenes") or 0
    try:
        scenes = int(scenes)
    except (TypeError, ValueError):
        scenes = 0
    segments = state.get("segments") or []
    engine = str(state.get("engine") or "").strip().lower()

    if not path:
        items.append({"key": "project", "title": "项目", "status": "error",
                      "detail": "还没有选择项目", "action": "选择项目"})
        blockers.append("还没有选择项目")
    elif scenes <= 0:
        items.append({"key": "project", "title": "项目", "status": "warn",
                      "detail": "项目还没有分段，先生成剧本 / 分镜",
                      "action": "补全项目"})
        blockers.append("项目还没有分段")
    else:
        items.append({"key": "project", "title": "项目", "status": "ok",
                      "detail": f"{scenes} 段 · 已出 {len(segments)} 段",
                      "action": "切换项目"})

    if not path:
        items.append({"key": "engine", "title": "出片工具", "status": "unknown",
                      "detail": "先选项目", "action": "去设置"})
        items.append({"key": "models", "title": "模型文件", "status": "unknown",
                      "detail": "先选项目", "action": "查看模型"})
        items.append({"key": "output", "title": "成片", "status": "unknown",
                      "detail": "先选项目", "action": "打开文件夹"})
        return {"items": items, "blockers": ["还没有选择项目"], "ready": False,
                "next_action": "导入或新建项目", "next_action_kind": "project"}

    if not engine:
        items.append({"key": "engine", "title": "出片工具", "status": "error",
                      "detail": "项目还没有绑定出片工具", "action": "去设置"})
        blockers.append("项目还没有绑定出片工具")
    elif scan is None:
        items.append({"key": "engine", "title": "出片工具", "status": "unknown",
                      "detail": f"{friendly_engine(engine)} · 还没检查",
                      "action": "检查工具"})
    else:
        data = (scan or {}).get(engine) or {}
        if not data.get("found"):
            items.append({"key": "engine", "title": "出片工具", "status": "error",
                          "detail": f"本机没找到 {friendly_engine(engine)}",
                          "action": "去设置"})
            blockers.append(f"本机没找到 {friendly_engine(engine)}")
        else:
            location = data.get("binary") or data.get("models_dir") or data.get("root") or ""
            items.append({"key": "engine", "title": "出片工具", "status": "ok",
                          "detail": f"{friendly_engine(engine)} 已找到"
                                    + (f" · {location}" if location else ""),
                          "action": "检查工具"})

    if not models:
        items.append({"key": "models", "title": "模型文件", "status": "unknown",
                      "detail": "还没读取模型清单", "action": "查看模型"})
    else:
        bucket = ((models or {}).get("engines") or {}).get(engine) or {}

        def _installed(entry: dict) -> bool:
            value = entry.get("installed")
            return not (value is False or str(value).lower() in ("false", "0", "no"))

        if engine == "tela":
            # Tela 的 profiles 里同时登记了 image / int4 / nvfp4 / 社区融合权重。
            # 工程只需要「至少一个已安装的视频底模」+ required 的文本/VAE 组件，
            # 不能把没装的 image 模型算成阻塞。
            checkpoints = list(bucket.get("checkpoints") or [])
            video_ok = [c for c in checkpoints
                        if _installed(c)
                        and bool((c.get("capabilities") or {}).get("video"))]
            required = [e for e in (list(bucket.get("text_encoders") or [])
                                    + list(bucket.get("vae") or []))
                        if e.get("required")]
            missing_required = [e for e in required if not _installed(e)]
            if not video_ok:
                items.append({"key": "models", "title": "模型文件", "status": "error",
                              "detail": "没有已安装的 Tela 视频底模",
                              "action": "查看模型"})
                blockers.append("没有已安装的 Tela 视频底模")
            elif missing_required:
                names = "、".join(str(e.get("file") or "未命名")
                                  for e in missing_required[:2])
                more = f" 等 {len(missing_required)} 个" if len(missing_required) > 2 else ""
                items.append({"key": "models", "title": "模型文件", "status": "error",
                              "detail": f"Tela 必要组件缺失：{names}{more}",
                              "action": "查看模型"})
                blockers.append(f"{len(missing_required)} 个 Tela 必要组件没装")
            else:
                items.append({"key": "models", "title": "模型文件", "status": "ok",
                              "detail": f"{len(video_ok)} 个视频底模可用 · 必要组件已就位",
                              "action": "查看模型"})
        else:
            entries = list(bucket.get("checkpoints") or []) + list(bucket.get("loras") or [])
            if not entries:
                items.append({"key": "models", "title": "模型文件", "status": "unknown",
                              "detail": f"{friendly_engine(engine)} 没有模型记录",
                              "action": "查看模型"})
            else:
                missing = [e for e in entries if not _installed(e)]
                if missing:
                    names = "、".join(str(e.get("file") or "未命名") for e in missing[:2])
                    more = f" 等 {len(missing)} 个" if len(missing) > 2 else ""
                    items.append({"key": "models", "title": "模型文件", "status": "error",
                                  "detail": f"{names}{more} 没装", "action": "查看模型"})
                    blockers.append(f"{len(missing)} 个模型没装")
                else:
                    items.append({"key": "models", "title": "模型文件", "status": "ok",
                                  "detail": f"{len(entries)} 个模型 / LoRA 已就位",
                                  "action": "查看模型"})

    if output_exists:
        items.append({"key": "output", "title": "成片", "status": "ok",
                      "detail": "merged.mp4 已生成", "action": "播放"})
    else:
        items.append({"key": "output", "title": "成片", "status": "warn",
                      "detail": "还没有成片，生成完成后会出现在这里",
                      "action": "打开文件夹"})

    running = any(str(row.get("state") or "").lower() in ACTIVE_TASK_STATES
                  for row in tasks)
    if running:
        next_action, next_kind = "查看生成进度", "task"
    elif not path:
        next_action, next_kind = "导入或新建项目", "project"
    elif scenes <= 0:
        next_action, next_kind = "先补全项目分段", "project"
    elif any(item["key"] == "engine" and item["status"] == "error" for item in items):
        next_action, next_kind = "去设置出片工具", "engine"
    elif any(item["key"] == "models" and item["status"] == "error" for item in items):
        next_action, next_kind = "去模型页补齐", "models"
    elif output_exists:
        next_action, next_kind = "播放成片", "output"
    else:
        next_action, next_kind = "开始生成整片", "generate"

    known = [item for item in items if item["key"] in ("project", "engine", "models")]
    if blockers:
        ready = False
    elif all(item["status"] == "ok" for item in known):
        ready = True
    else:
        ready = None
    return {"items": items, "blockers": blockers, "ready": ready,
            "next_action": next_action, "next_action_kind": next_kind}


def _text(value) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def param_rows(catalog: dict, needle: str = "") -> list[list[str]]:
    """参数目录 → 表格行。needle 是过滤词（参数 id / 显示名，大小写不敏感）。"""
    needle = (needle or "").strip().lower()
    rows: list[list[str]] = []
    for entry in (catalog or {}).get("parameters") or []:
        pid = entry.get("ledger_id") or entry.get("parameter_id") or ""
        label = entry.get("label") or ""
        if needle and needle not in str(pid).lower() and needle not in str(label).lower():
            continue
        mapping = entry.get("mapping") or {}
        enum = entry.get("enum") or []
        options = entry.get("options") or []
        if enum:
            opt_text = "枚举 " + " / ".join(str(x) for x in enum)
        elif options:
            opt_text = f"{len(options)} 个已装选项"
        else:
            opt_text = "（无选项）"
        flags = "{}/{}/{}".format(
            "重建" if entry.get("requires_rebuild") else "不重建",
            "重载" if entry.get("requires_model_reload") else "不重载",
            "重出片" if entry.get("requires_regenerate") else "不重出片")
        compat = (entry.get("compatibility") or {}).get("status") or ""
        notes = "；".join((entry.get("compatibility") or {}).get("notes") or [])
        rows.append([
            str(pid), str(label), str(entry.get("type") or ""),
            _text(entry.get("value")), str(entry.get("source") or ""),
            opt_text,
            f"{mapping.get('node')}.{mapping.get('field')}" if mapping else "—",
            "、".join(str(x) for x in (entry.get("scope") or [])),
            flags, f"{compat}{'｜' + notes if notes else ''}",
        ])
    return rows


def lora_rows(catalog: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    for lora in (catalog or {}).get("loras") or []:
        strength = (lora.get("strength") or {}).get("value")
        mode = (lora.get("mode") or {}).get("value")
        rows.append([
            str(lora.get("file") or lora.get("parameter_id") or ""),
            "是" if lora.get("installed") else "否",
            "是" if lora.get("registered") else "否",
            str(lora.get("required_mode") or "—"),
            "" if strength is None else str(strength),
            "" if mode is None else str(mode),
        ])
    return rows


def model_rows(models: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    for engine, data in ((models or {}).get("engines") or {}).items():
        for ck in data.get("checkpoints") or []:
            rows.append([
                f"{engine} 主干", str(ck.get("file") or ""),
                f"{ck.get('format') or '-'}｜{ck.get('quant') or '-'}",
                "是" if ck.get("installed") else "否", "是",
                "可自动选" if ck.get("auto_select") else "—",
            ])
        for lo in data.get("loras") or []:
            rows.append([
                f"{engine} LoRA", str(lo.get("file") or ""), "—",
                "是" if lo.get("installed") else "否",
                "是" if lo.get("registered") else "否",
                str(lo.get("required_mode") or "—"),
            ])
        for sub, names in (data.get("dirs") or {}).items():
            if names:
                rows.append([f"{engine} 目录", str(sub), f"{len(names)} 个文件", "—", "—", "—"])
    return rows


def artifact_rows(state: dict) -> list[list[str]]:
    base = str((state or {}).get("path") or "")
    rows: list[list[str]] = []
    for name in (state or {}).get("segments") or []:
        rows.append(["分段", str(name), f"{base}/segments/{name}"])
    for name in (state or {}).get("runs") or []:
        rows.append(["Run", str(name), f"{base}/runs/{name}"])
    merged = f"{base}/output/merged.mp4"
    if merged != "/output/merged.mp4":
        rows.append(["成片", "merged.mp4", merged])
    ref = (state or {}).get("reference_resolution") or {}
    if ref:
        rows.append(["参考解析", str(ref.get("file") or "reference-resolution.json"),
                     f"{base}/{ref.get('file') or 'reference-resolution.json'}"])
    return rows


def control_rows(catalog: dict) -> list[list[str]]:
    """工程策略控制项（工程级 / Job 级），不是引擎节点参数。"""
    rows: list[list[str]] = []
    for c in (catalog or {}).get("project_controls") or []:
        rows.append([
            str(c.get("control_id") or ""), str(c.get("label") or ""),
            _text(c.get("value")), "、".join(str(x) for x in (c.get("scope") or [])),
            "；".join((c.get("compatibility") or {}).get("notes") or []),
        ])
    return rows


def resolution_tree(doc: dict) -> list[tuple[str, str, str, list[str]]]:
    """参考解析 → 树行：(iid, parent, 显示文本, 右侧列)。

    每段一棵树：段 → 参考图 → 裁剪记录。只读构建产物，不在界面里重新解析。
    """
    out: list[tuple[str, str, str, list[str]]] = []
    for sid, body in ((doc or {}).get("segments") or {}).items():
        take = body.get("shot_execution") or {}
        chain = body.get("inherit_chain") or []
        take_text = str(take.get("mode") or "normal")
        if take.get("injected"):
            take_text += "（已注入）"
        head = f"{sid}｜镜头 {take_text}"
        out.append((f"seg:{sid}", "", head,
                    [("继承链 " + "→".join(chain)) if chain else "（独立声明）", ""]))
        for ref in body.get("references") or []:
            label = str(ref.get("picture_label") or "")
            iid = f"ref:{sid}:{label}"
            origin = ref.get("inherited_from") or "本段"
            crop = ref.get("crop")
            if crop:
                origin = f"{origin} / 裁剪派生"
            out.append((iid, f"seg:{sid}", f"{label} {ref.get('file') or ''}",
                        [f"来源 {origin}", str(ref.get("input_slot") or "")]))
            if crop:
                out.append((f"crop:{sid}:{label}", iid,
                            f"原图 {ref.get('source') or ''}",
                            [f"{crop.get('width')}×{crop.get('height')} "
                             f"@({crop.get('left')},{crop.get('top')})",
                             str(ref.get("file_sha256") or "")[:12]]))
    return out


def layer_text(layers: dict) -> str:
    """四层配置 → 一段可读文本。"""
    layers = layers or {}
    blocks: list[tuple[str, object]] = [("项目默认（project）", layers.get("project") or {})]
    for engine, body in (layers.get("targets") or {}).items():
        blocks.append((f"Target · {engine}", body))
    for job, body in (layers.get("jobs") or {}).items():
        blocks.append((f"Job · {job}", body))
    for run, body in (layers.get("runs") or {}).items():
        blocks.append((f"Run · {run}", body))
    out: list[str] = []
    for title, body in blocks:
        out.append(f"── {title} ──")
        out.append(json.dumps(body, ensure_ascii=False, indent=2))
        out.append("")
    return "\n".join(out)


def param_detail(row: list[str]) -> str:
    if not row:
        return ""
    return (f"{row[0]}\n{row[1]}｜{row[2]}｜来源 {row[4]}\n"
            f"选项 {row[5]}｜映射 {row[6]}\n可改层 {row[7]}｜{row[8]}｜{row[9]}")


def param_values(catalog: dict, pid: str) -> list[str]:
    """参数可选值：枚举优先；布尔没有 enum 时给 true/false。"""
    for entry in (catalog or {}).get("parameters") or []:
        key = str(entry.get("ledger_id") or entry.get("parameter_id") or "")
        if key != str(pid):
            continue
        values = [str(x) for x in (entry.get("enum") or [])]
        if not values and str(entry.get("type") or "").lower() in ("bool", "boolean"):
            values = ["true", "false"]
        return values
    return []


def lora_stem(file_name: str) -> str:
    """LoRA 文件名 → 账本里的 stem（去掉 .safetensors 之类的尾巴）。"""
    return str(file_name).rsplit(".", 1)[0] if "." in str(file_name) else str(file_name)


def lora_detail(row: list[str]) -> str:
    if not row:
        return ""
    stem = lora_stem(row[0])
    return (f"LoRA {row[0]}｜已装 {row[1]}｜已登记 {row[2]}｜模式要求 {row[3]}\n"
            f"当前强度 {row[4] or '（未设）'}｜当前模式 {row[5] or '（未设）'}\n"
            f"改强度：参数名 lora.{stem}.strength，值填数字\n"
            f"改模式：参数名 lora.{stem}.mode，值填 fold / branch / ref")


def lora_strength_param(file_name: str) -> str:
    return f"lora.{lora_stem(file_name)}.strength"


def _stamp(value) -> str:
    text = str(value or "")
    return text[:19].replace("T", " ")


def task_rows(tasks: list[dict]) -> list[list[str]]:
    rows: list[list[str]] = []
    for task in tasks or []:
        rows.append([
            str(task.get("task_id") or ""),
            str(task.get("state") or ""),
            str(task.get("phase") or ""),
            _stamp(task.get("created_at")),
            _stamp(task.get("updated_at")),
        ])
    return rows


def task_detail(task: dict) -> str:
    if not task:
        return ""
    lines = [
        f"{task.get('task_id') or '-'}｜{task.get('state') or '-'}｜{task.get('phase') or '-'}",
        f"PID {task.get('pid') or '-'}｜worker {task.get('worker_pid') or '-'}｜"
        f"退出码 {task.get('exit_code') if task.get('exit_code') is not None else '-'}",
        f"创建 {_stamp(task.get('created_at')) or '-'}｜"
        f"更新 {_stamp(task.get('updated_at')) or '-'}｜"
        f"结束 {_stamp(task.get('finished_at')) or '-'}",
    ]
    if task.get("error"):
        lines.append("错误 " + str(task["error"]))
    log = task.get("log_path") or task.get("log")
    if log:
        lines.append("日志 " + str(log))
    return "\n".join(lines)


def episode_groups(project_doc: dict) -> list[tuple[str, str, str]]:
    """工程里明确标了集/场次时，返回 (集名, 起始段, 结束段)。

    大多数工程没有集字段，这时返回空列表，界面只显示按段范围，不猜。
    """
    doc = project_doc or {}
    groups: dict[str, list[str]] = {}
    for scene in doc.get("scenes") or []:
        sid = str(scene.get("id") or "")
        ep = scene.get("episode") or scene.get("ep") or scene.get("episode_id")
        if sid and ep not in (None, ""):
            groups.setdefault(str(ep), []).append(sid)
    for ep in doc.get("episodes") or []:
        if not isinstance(ep, dict):
            continue
        name = str(ep.get("id") or ep.get("name") or "")
        ids = [str(x) for x in (ep.get("segments") or ep.get("scene_ids") or []) if x]
        if name and ids:
            groups.setdefault(name, []).extend(ids)
    out = []
    for name, ids in groups.items():
        ids = sorted(set(ids), key=lambda s: (len(s), s))
        if ids:
            out.append((name, ids[0], ids[-1]))
    return out


def engine_scan_rows(result: dict) -> list[list[str]]:
    """扫描结果 → 普通用户能懂的五行以内。"""
    rows: list[list[str]] = []
    for key, label in (("comfyui", "ComfyUI"), ("tela", "Tela")):
        data = (result or {}).get(key) or {}
        counts = data.get("counts") or {}
        if key == "comfyui":
            count_text = (f"LoRA {counts.get('loras', 0)} 个 · "
                          f"主干 {len(data.get('checkpoints') or [])} 个")
            location = data.get("models_dir") or data.get("root") or "—"
        else:
            count_text = (f"LoRA {counts.get('loras', 0)} 个 · "
                          f"主干 {counts.get('diffusion_models', 0)} 个")
            location = data.get("binary") or "—"
        runtime = data.get("runtime") or {}
        if not runtime:
            service = "没检查"
        elif runtime.get("reachable"):
            service = "已启动"
        else:
            service = "没启动（生成时会自动启动）"
        rows.append([
            label,
            "已找到" if data.get("found") else "没找到",
            str(location),
            count_text,
            service,
        ])
    return rows


def engine_asset_rows(catalog: dict) -> list[list[str]]:
    """这个项目实际会用到的 checkpoint / 量化 / LoRA。"""
    rows: list[list[str]] = []
    params = {str(p.get("ledger_id") or p.get("parameter_id") or ""): p
              for p in (catalog or {}).get("parameters") or []}
    labels = {"checkpoint": "主干权重", "quant": "量化", "lora.list": "LoRA 列表"}
    for pid, label in labels.items():
        entry = params.get(pid)
        if not entry:
            continue
        value = entry.get("value")
        rows.append([label, pid, _text(value), "已配置" if value not in (None, "", []) else "用默认"])
    for lora in (catalog or {}).get("loras") or []:
        strength = (lora.get("strength") or {}).get("value")
        mode = (lora.get("mode") or {}).get("value")
        rows.append([
            "LoRA",
            str(lora.get("file") or lora.get("parameter_id") or ""),
            f"强度 {strength if strength is not None else '默认'}"
            f"｜模式 {mode or lora.get('required_mode') or '默认'}",
            "已装" if lora.get("installed") else "没装",
        ])
    return rows


def engine_rows(index: dict) -> list[list[str]]:
    active = str((index or {}).get("active_engine") or "")
    views = (index or {}).get("views") or {}
    rows: list[list[str]] = []
    for engine in ("comfyui", "tela"):
        view = views.get(engine) or {}
        rows.append([
            engine,
            "是" if engine == active else "",
            str(view.get("status") or "missing"),
            str(view.get("config") or "-"),
            str(view.get("workflow") or "-"),
            str(view.get("reason") or ""),
        ])
    return rows


def engine_summary(index: dict) -> str:
    active = str((index or {}).get("active_engine") or "-")
    source = str((index or {}).get("source_fingerprint") or "")
    short = source.split(":", 1)[-1][:12] if source else "-"
    issues = []
    for engine, view in ((index or {}).get("views") or {}).items():
        if (view or {}).get("status") not in ("ready",):
            issues.append(f"{engine}={view.get('status') or 'missing'}")
    tail = "｜" + "、".join(issues) if issues else ""
    return f"当前 {active}｜创作源 {short}{tail}"

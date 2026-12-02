#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H3 工作流桌面启动器 —— 纯标准库，Windows / macOS 通用。

双击 start_windows.bat 或 start_macos.command 启动。
从工作流 API JSON 自动生成输入表单，提交到 ComfyUI 并实时显示进度。
"""

import json
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
    HAS_TK = True
except ImportError:
    HAS_TK = False

DEFAULT_URL = "http://127.0.0.1:8188"
DEFAULT_WORKFLOW = str(Path.home() / "Downloads" / "H3-官方长视频api.json")

# ResolutionSelector multiple=32 实测档位表（16:9）；9:16 展示时宽高互换。
# 只作用户可见候选；真实可用值以工作流 object_info 的 combo 为准。
MP_TABLE_16X9 = [
    (0.2, 608, 352), (0.3, 736, 416), (0.4, 864, 480), (0.5, 960, 544),
    (0.6, 1056, 608), (0.7, 1152, 640), (0.8, 1216, 672), (0.9, 1280, 736),
    (0.98, 1344, 768), (1.0, 1376, 768), (1.2, 1504, 832), (1.5, 1664, 928),
    (1.8, 1824, 1024), (2.0, 1920, 1088),
]


# ---------- 核心逻辑（无 GUI 依赖，可单独 import 使用） ----------

def make_opener():
    """绕过环境变量里指向不通地址的 HTTP_PROXY。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_get(url, path, timeout=10):
    req = urllib.request.Request(url.rstrip("/") + path)
    with make_opener().open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def api_post(url, path, payload, timeout=120):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url.rstrip("/") + path,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with make_opener().open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError("HTTP %s %s: %s" % (exc.code, path, body[:1500])) from exc


def analyze_workflow(path):
    """从 API 工作流里提取可编辑字段。返回 (workflow_dict, fields)。

    fields: [{node, class, field, label, value, kind}]
    """
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError("工作流文件不存在：%s" % p)
    wf = json.loads(p.read_text(encoding="utf-8"))

    # 友好识别：界面工作流（顶层 nodes/links）不是 API 格式，不能直接提交。
    if isinstance(wf, dict) and ("nodes" in wf or "links" in wf):
        raise ValueError(
            "这是 ComfyUI 的『界面工作流』（顶层有 nodes/links），不能直接提交执行。\n"
            "请在 ComfyUI 菜单选择 Workflow -> Export (API)（部分版本需先开启 Dev Mode）\n"
            "重新导出 .json 后再载入；普通 Export 导出的文件不行。\n"
            "如需先离线转换，可用包内 tools/workflow-tools/ui_to_api.py。"
        )

    fields = []
    label_map = {
        "PrimitiveStringMultiline": ("value", "提示词", "text"),
        "PrimitiveString": ("value", "文本", "text"),
        "PrimitiveFloat": ("value", "数值", "float"),
        "PrimitiveInt": ("value", "整数", "int"),
        "PrimitiveBoolean": ("value", "布尔", "bool"),
        "RandomNoise": ("noise_seed", "随机种子", "int"),
        "LoadImage": ("image", "参考图（文件名）", "text"),
        "LoadAudio": ("audio", "音频（文件名）", "text"),
        # 分辨率不是只读：aspect_ratio/megapixels 可调，multiple 才是工作流固定
        "ResolutionSelector": ("aspect_ratio", "画幅比例（点右侧按钮确认）", "aspect"),
        "VAELoader": ("vae_name", "VAE 模型（工作流固定）", "readonly"),
        "UNETLoader": ("unet_name", "UNet 模型（工作流固定）", "readonly"),
        "LoraLoaderModelOnly": ("lora_name", "LoRA 模型（工作流固定）", "readonly"),
        "CLIPLoader": ("clip_name", "CLIP 模型（工作流固定）", "readonly"),
    }

    for nid, node in wf.items():
        cls = node.get("class_type", "")
        if cls not in label_map:
            continue
        field, label, kind = label_map[cls]
        inputs = node.get("inputs", {})
        if field is None:
            value = " | ".join("%s=%s" % (k, v) for k, v in inputs.items())
        else:
            value = inputs.get(field, "")
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        fields.append({
            "node": nid,
            "class": cls,
            "field": field,
            "label": "%s [%s]" % (label, nid),
            "value": value,
            "kind": kind,
        })

    # 提示词优先排前面
    # 分辨率节点额外收集 megapixels / multiple（multiple 只读）
    for nid, node in wf.items():
        if node.get("class_type") == "ResolutionSelector":
            ins = node.get("inputs", {})
            if "megapixels" in ins:
                fields.append({"node": nid, "class": "ResolutionSelector", "field": "megapixels",
                               "label": "清晰度 MP [%s]" % nid, "value": ins["megapixels"], "kind": "float"})
            if "multiple" in ins:
                fields.append({"node": nid, "class": "ResolutionSelector", "field": "multiple",
                               "label": "对齐倍数（工作流固定）[%s]" % nid,
                               "value": ins["multiple"], "kind": "readonly"})

    order = {"text": 0, "aspect": 1, "int": 2, "float": 2, "bool": 3, "readonly": 4}
    fields.sort(key=lambda f: (order.get(f["kind"], 9), int(f["node"]) if f["node"].isdigit() else 0))
    return wf, fields


def apply_fields(wf, fields):
    """把表单值写回工作流副本。"""
    out = json.loads(json.dumps(wf, ensure_ascii=False))
    for f in fields:
        if f["kind"] == "readonly" or f["field"] is None:
            continue
        node = out.get(f["node"])
        if not node or f["field"] not in node.get("inputs", {}):
            continue
        raw = f["value"]
        if f["kind"] == "int":
            try:
                raw = int(float(raw))
            except (ValueError, TypeError):
                continue
        elif f["kind"] == "float":
            try:
                raw = float(raw)
            except (ValueError, TypeError):
                continue
        elif f["kind"] == "bool":
            raw = str(raw).strip().lower() in ("true", "1", "yes", "on")
        elif f["kind"] == "aspect":
            raw = str(raw).strip()
        node["inputs"][f["field"]] = raw
    return out


def run_workflow(url, wf, emit, cancel_event=None):
    """提交 → 轮询 → 列出产物。emit(msg) 回调进度。"""
    emit("连接 %s ..." % url)
    stats = api_get(url, "/system_stats", timeout=5)
    ver = stats.get("system", {}).get("comfyui_version", "?")
    emit("已连接 ComfyUI %s" % ver)

    emit("提交工作流 ...")
    resp = api_post(url, "/prompt", {"prompt": wf, "client_id": str(uuid.uuid4())})
    pid = resp.get("prompt_id")
    if not pid:
        raise RuntimeError("提交成功但没有 prompt_id：%s" % json.dumps(resp, ensure_ascii=False)[:500])
    emit("已提交 prompt_id=%s" % pid)

    start = time.time()
    last_tick = 0
    emit("提交后请保持窗口开启；每 15 秒刷新一次进度（含 CF 队列状态）")
    while True:
        if cancel_event and cancel_event.is_set():
            emit("已取消等待（任务可能仍在 ComfyUI 侧运行）")
            return []
        hist = api_get(url, "/history/" + pid, timeout=10)
        elapsed = int(time.time() - start)
        if pid in hist:
            entry = hist[pid]
            status = entry.get("status", {})
            if status.get("status_str") == "error" or status.get("status") in ("error", "failed"):
                raise RuntimeError("ComfyUI 执行出错：%s" % json.dumps(status, ensure_ascii=False)[:1500])
            outputs = entry.get("outputs", {})
            results = []
            for nid, out in outputs.items():
                for kind in ("videos", "gifs", "images", "audio"):
                    for item in out.get(kind, []):
                        name = item.get("filename", "")
                        sub = item.get("subfolder", "")
                        typ = item.get("type", "output")
                        link = "%s/view?filename=%s&subfolder=%s&type=%s" % (
                            url.rstrip("/"), name, sub, typ)
                        results.append((kind, name, link))
            emit("完成，耗时 %ss，产物 %d 个" % (elapsed, len(results)))
            return results
        if elapsed - last_tick >= 15:
            last_tick = elapsed
            try:
                q = api_get(url, "/queue", timeout=5)
                emit("等待中 %ss（CF队列 running=%d pending=%d）" %
                     (elapsed, len(q.get("queue_running", [])), len(q.get("queue_pending", []))))
            except Exception:
                emit("等待中 ... %ss" % elapsed)
        if elapsed > 3600:
            raise RuntimeError("等待超时（3600s）")
        time.sleep(2)


# ---------- GUI ----------

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("H3 工作流启动器")
        self.root.geometry("980x720")
        self.msg_queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None
        self.fields = []
        self.field_vars = {}
        self.field_widgets = {}

        self._build()
        self.root.after(100, self._drain_queue)

    def _build(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="ComfyUI 地址：").grid(row=0, column=0, sticky="w")
        self.url_var = tk.StringVar(value=DEFAULT_URL)
        ttk.Entry(top, textvariable=self.url_var, width=30).grid(row=0, column=1, sticky="w")
        ttk.Button(top, text="测试连接", command=self.test_connection).grid(row=0, column=2, padx=6)

        ttk.Label(top, text="工作流 JSON：").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.wf_var = tk.StringVar(value=DEFAULT_WORKFLOW)
        ttk.Entry(top, textvariable=self.wf_var, width=68).grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Button(top, text="浏览", command=self.pick_workflow).grid(row=1, column=2, padx=6, pady=(8, 0))
        ttk.Button(top, text="载入表单", command=self.load_workflow).grid(row=1, column=3, pady=(8, 0))

        mid = ttk.PanedWindow(self.root, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        left = ttk.Frame(mid)
        self.form = ttk.Frame(left)
        self.form.pack(fill="both", expand=True)
        mid.add(left, weight=1)

        right = ttk.Frame(mid)
        ttk.Label(right, text="运行进度 / 输出").pack(anchor="w")
        self.log = scrolledtext.ScrolledText(right, width=48, height=30, state="disabled")
        self.log.pack(fill="both", expand=True)
        mid.add(right, weight=1)

        bottom = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=200)
        self.progress.pack(side="left", padx=(0, 10))
        self.start_btn = ttk.Button(bottom, text="开始生成", command=self.start)
        self.start_btn.pack(side="left", padx=(0, 6))
        self.cancel_btn = ttk.Button(bottom, text="取消等待", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left")

        self._log("提示：选择工作流 JSON → 载入表单 → 修改输入 → 开始生成")

    def _log(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _drain_queue(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                self._log(msg)
        except queue.Empty:
            pass
        self.root.after(100, self._drain_queue)

    def emit(self, msg):
        self.msg_queue.put(msg)

    def pick_workflow(self):
        path = filedialog.askopenfilename(
            title="选择 ComfyUI API 工作流 JSON",
            filetypes=[("JSON", "*.json"), ("All", "*.*")],
        )
        if path:
            self.wf_var.set(path)
            self.load_workflow()

    def load_workflow(self):
        try:
            wf, fields = analyze_workflow(self.wf_var.get())
        except Exception as exc:
            messagebox.showerror("载入失败", str(exc))
            return
        self.wf = wf
        self.fields = fields
        for w in self.form.winfo_children():
            w.destroy()
        self.field_vars = {}
        self.field_widgets = {}
        canvas = tk.Canvas(self.form, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.form, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))

        ttk.Label(inner, text="输入参数（从工作流自动识别）", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(0, 8))
        for idx, f in enumerate(self.fields):
            ttk.Label(inner, text=f["label"]).pack(anchor="w")
            if f["kind"] == "aspect":
                row = ttk.Frame(inner)
                row.pack(fill="x", pady=(0, 8))
                var = tk.StringVar(value=str(f["value"]))
                ttk.Entry(row, textvariable=var, width=36).pack(side="left")
                ttk.Button(row, text="确认比例/清晰度",
                           command=lambda i=idx: self.pick_resolution(i)).pack(side="left", padx=6)
                self.field_vars[idx] = var
            elif f["kind"] == "text" and f["field"] in ("value",) and f["class"] == "PrimitiveStringMultiline":
                w = tk.Text(inner, height=7, wrap="word")
                w.insert("1.0", str(f["value"]))
                w.pack(fill="x", pady=(0, 8))
                self.field_widgets[idx] = w
            elif f["kind"] == "bool":
                var = tk.BooleanVar(value=bool(f["value"]))
                ttk.Checkbutton(inner, variable=var).pack(anchor="w", pady=(0, 8))
                self.field_vars[idx] = var
            else:
                var = tk.StringVar(value=str(f["value"]))
                state = "readonly" if f["kind"] == "readonly" else "normal"
                ttk.Entry(inner, textvariable=var, state=state).pack(fill="x", pady=(0, 8))
                self.field_vars[idx] = var
        self._log("已载入 %s，识别 %d 个输入项" % (Path(self.wf_var.get()).name, len(fields)))

    def pick_resolution(self, idx):
        """弹窗：真实 combo + 实测 multiple=32 尺寸表，确认后写回表单。"""
        try:
            oi = api_get(self.url_var.get().strip(), "/object_info/ResolutionSelector", timeout=10)
            spec = oi["ResolutionSelector"]["input"]["required"]["aspect_ratio"]
            combos = spec[1].get("options", []) if isinstance(spec, list) and len(spec) > 1 else []
        except Exception as exc:
            combos = []
            self.emit("读取比例 combo 失败，显示实测表：%s" % exc)
        if not combos:
            combos = ["9:16 (Portrait Widescreen)", "16:9 (Widescreen)", "1:1 (Square)"]
        lines = ["可选比例（来自本次工作流 object_info）："] + \
                ["  %s%s" % (c, "  ← 推荐（9:16 竖屏）" if c.startswith("9:16") else "") for c in combos]
        lines += ["", "9:16 清晰度档位（multiple=32，宽×高）："]
        lines += ["  %-5s MP → %s×%s" % (mp, h, w) for mp, w, h in MP_TABLE_16X9]
        lines += ["", "输入比例序号（回车=9:16 推荐）："]
        ans = simpledialog.askstring("确认比例 / 清晰度", "\n".join(lines), parent=self.root)
        if ans is None:
            return
        ans = ans.strip()
        if ans:
            try:
                chosen = combos[int(ans) - 1]
            except Exception:
                messagebox.showwarning("无效输入", "请输入列表中的序号")
                return
            self.field_vars[idx].set(chosen)
        mp = simpledialog.askstring("确认比例 / 清晰度",
                                       "清晰度 MP（回车=当前值 %s）：" %
                                       self.field_vars.get(idx + 1, tk.StringVar(value="?")).get(),
                                       parent=self.root)
        if mp:
            try:
                value = float(mp)
            except ValueError:
                messagebox.showwarning("无效输入", "清晰度必须是数字")
                return
            # 同工作流里 megapixels 字段紧跟 aspect_ratio
            for j, f in enumerate(self.fields):
                if f["class"] == "ResolutionSelector" and f["field"] == "megapixels":
                    self.field_vars[j].set(str(value))
                    break
        self.emit("输出配置已选：%s" % self.field_vars[idx].get())

    def collect_fields(self):
        out = []
        for idx, f in enumerate(self.fields):
            item = dict(f)
            if idx in self.field_widgets:
                item["value"] = self.field_widgets[idx].get("1.0", "end-1c")
            elif idx in self.field_vars:
                raw = self.field_vars[idx].get()
                item["value"] = str(raw) if f["kind"] != "bool" else bool(raw)
            out.append(item)
        return out

    def test_connection(self):
        def task():
            try:
                stats = api_get(self.url_var.get(), "/system_stats", timeout=5)
                self.emit("连接成功：ComfyUI %s" % stats.get("system", {}).get("comfyui_version", "?"))
            except Exception as exc:
                self.emit("连接失败：%s" % exc)
        threading.Thread(target=task, daemon=True).start()

    def start(self):
        if not hasattr(self, "wf"):
            messagebox.showwarning("未载入", "请先选择并载入工作流 JSON")
            return
        fields = self.collect_fields()
        wf = apply_fields(self.wf, fields)
        url = self.url_var.get().strip()
        self.cancel_event.clear()
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress.start(10)

        def task():
            try:
                results = run_workflow(url, wf, self.emit, self.cancel_event)
                for kind, name, link in results:
                    self.emit("[%s] %s" % (kind, name))
                    self.emit("    " + link)
                if not results:
                    self.emit("本次没有产物，请检查 ComfyUI 节点的输出连接")
            except Exception as exc:
                self.emit("错误：%s" % exc)
            finally:
                self.root.after(0, self._finish)

        self.worker = threading.Thread(target=task, daemon=True)
        self.worker.start()

    def cancel(self):
        self.cancel_event.set()
        self.emit("已请求取消等待 ...")

    def _finish(self):
        self.progress.stop()
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")


def main():
    if not HAS_TK:
        print("未找到 tkinter，请使用带 Tk 支持的 Python（python.org 官方安装包自带）")
        sys.exit(1)
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""视频底稿 Power Lora Loader 清理：特效 LoRA 全部移除（加速 LoRA 在节点 169，不受影响）。任务资料，留工作区。"""
import json
from pathlib import Path

UI = Path(r"D:\Users\Administrator\StudioProjects\H3-AutoVideo-Skillpack\templates\drama-default-workflow\工作流-ui.json")
ui = json.loads(UI.read_text(encoding="utf-8"))
node = [n for n in ui["nodes"] if n["type"] == "Power Lora Loader (rgthree)"][0]
wv = node["widgets_values"]
removed = [w["lora"] for w in wv if isinstance(w, dict) and "lora" in w]
node["widgets_values"] = [w for w in wv if not (isinstance(w, dict) and "lora" in w)]
named = node.get("widgets_values_named")
if isinstance(named, dict):
    for k in [k for k in named if k.startswith("lora_")]:
        named.pop(k, None)
UI.write_text(json.dumps(ui, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"removed {len(removed)} lora entries (widgets_values) + lora_* keys in widgets_values_named")
print("remaining widgets:", json.dumps(node["widgets_values"], ensure_ascii=False)[:160])
print("remaining named keys:", list(named.keys()) if isinstance(named, dict) else "n/a")

#!/usr/bin/env python3
"""工作流输入消费检查器：确保「声明的输入真的被工作流使用」。

检查三类实锤断链（全部来自真实运行事故）：
1. 孤儿节点：Load*/audio 链上的节点不被任何输出节点可达——声明了输入但产物根本用不到；
2. 悬空引用：某输入指向图中不存在的节点 id（摘节点时漏摘输入 → 运行时 KeyError）；
3. 映射错位：project.json / video_map 里 audio_input/video_input/image_input 指向的
   节点 id 不存在，或节点类型与映射不符（audio_input 指到 LoadImage 等）。

可选 --server：向运行中的 ComfyUI 拉 /object_info，校验关键 widget
（Load* 的 format、ModelPreviewOverride 的 tiny_vae、数值字段的控制字残留）。

用法:
  python tools/verify_workflow_inputs.py <workflow.api.json> [--map project.json]
      [--server http://127.0.0.1:8188]
退出码: 0 干净；1 发现问题（逐条打印 ISSUES）。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

LOAD_TYPES = {"LoadImage": "image", "LoadAudio": "audio", "VHS_LoadVideo": "video"}
MAP_EXPECT = {"audio_input": "LoadAudio", "video_input": "VHS_LoadVideo",
              "image_input": "LoadImage"}
CONTROL_WORDS = {"fixed", "increment", "decrement", "randomize"}
TELA_CLASSES = ("TelaVideo", "TelaImage")     # Tela 单节点参数模板（engine=tela）


def is_tela_template(g: dict) -> bool:
    """Tela 模板恰好是一个 Tela 节点：没有图可走，输入即输出。"""
    return (isinstance(g, dict) and len(g) == 1
            and isinstance(next(iter(g.values())), dict)
            and next(iter(g.values())).get("class_type") in TELA_CLASSES)


def output_ids(g: dict) -> list[str]:
    return [k for k, v in g.items()
            if v.get("class_type") in ("SaveVideo", "SaveImage", "VHS_VideoCombine")]


def reachable(g: dict) -> set[str]:
    outs = output_ids(g)
    seen, stack = set(), list(outs)
    while stack:
        k = stack.pop()
        if k in seen:
            continue
        seen.add(k)
        for v in (g[k].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                if v[0] in g:
                    stack.append(v[0])
    return seen


def check(path: Path, project: Path | None, server: str | None) -> list[str]:
    issues: list[str] = []
    g = json.loads(path.read_text(encoding="utf-8"))
    rid = f"{path.name}: "

    # 1. 悬空引用
    for nid, n in g.items():
        for k, v in (n.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                if v[0] not in g:
                    issues.append(f"{rid}悬空引用 {nid}.{k} -> [{v[0]},{v[1]}]（节点不存在）")

    # 2. 孤儿 Load*/audio 源节点（不被输出链消费 = 声明的输入没人用）
    reach = reachable(g)
    for nid, n in g.items():
        if n.get("class_type") in LOAD_TYPES and nid not in reach:
            issues.append(f"{rid}孤儿输入节点 {nid} ({n['class_type']}) "
                          f"不在输出链上——声明了输入但产物用不到")

    # 3. 映射一致性（需要 project.json；只查归属本工作流文件的场景）
    if project is not None:
        p = json.loads(project.read_text(encoding="utf-8"))
        maps: dict[str, dict] = {}
        wf_name = path.name
        default_wf = (p.get("video_workflow") or "workflow.api.json")
        top = p.get("video_map") or {}
        for k in MAP_EXPECT:
            if k in top:
                maps[f"top.{k}"] = top[k]
        for sc in p.get("scenes", []):
            sc_wf = sc.get("video_workflow") or default_wf
            # workflow.api.json 是首段的别名；别名与默认工作流视为同一文件
            same = (sc_wf == wf_name
                    or {sc_wf, wf_name} == {"workflow.api.json", default_wf})
            if not same:
                continue
            vm = sc.get("video_map") or {}
            for k in MAP_EXPECT:
                if k in vm:
                    maps[f"{sc.get('id')}.{k}"] = vm[k]
        for where, m in maps.items():
            kind = where.rsplit(".", 1)[1]
            node = str(m.get("node"))
            expect = MAP_EXPECT[kind]
            n = g.get(node)
            if n is None:
                issues.append(f"{rid}映射 {where} -> 节点 {node} 不存在")
            elif n.get("class_type") != expect:
                issues.append(f"{rid}映射 {where} -> 节点 {node} 类型是 "
                              f"{n.get('class_type')}，期望 {expect}")
            elif node not in reach:
                issues.append(f"{rid}映射 {where} -> 节点 {node} 不在输出链上（映射无效）")

    # 4. 可选：运行实例 widget 抽查
    if server:
        try:
            oi = json.loads(urllib.request.urlopen(
                f"{server}/object_info", timeout=20).read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            issues.append(f"{rid}object_info 拉取失败（server={server}）: {e}")
            return issues
        for nid, n in g.items():
            ct = n.get("class_type")
            spec = oi.get(ct, {}).get("input", {})
            required = {**spec.get("required", {}), **spec.get("optional", {})}
            for k, v in (n.get("inputs") or {}).items():
                cfg = required.get(k)
                if not cfg:
                    continue
                opts = cfg[0] if isinstance(cfg[0], list) else None
                if opts is not None and v is None and "None" in [str(o) for o in opts]:
                    issues.append(f"{rid}{nid}.{ct}.{k} 为 null，应为字符串 'None'")
                elif opts is not None and isinstance(v, str) and v in CONTROL_WORDS:
                    issues.append(f"{rid}{nid}.{ct}.{k} 残留控制字 '{v}'（应为数值或合法选项）")
                elif opts is not None and v is not None and str(v) not in [str(o) for o in opts]:
                    if isinstance(v, (int, float)) and "min" in (cfg[1] if len(cfg) > 1 and isinstance(cfg[1], dict) else {}):
                        continue  # 数值范围交给 ComfyUI 校验
                    issues.append(f"{rid}{nid}.{ct}.{k} 值 {v!r} 不在选项列表")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workflow", help="API 格式工作流 json")
    ap.add_argument("--map", help="project.json（校验 audio/video/image_input 映射）")
    ap.add_argument("--server", help="运行中的 ComfyUI（拉 /object_info 校验 widget）")
    a = ap.parse_args()
    try:
        doc = json.loads(Path(a.workflow).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"ISSUES (1):\n - 读取 {a.workflow} 失败: {e}")
        return 1
    if is_tela_template(doc):
        print(f"SKIP: {Path(a.workflow).name} 是 Tela 单节点模板，没有图可走；"
              f"它的硬约束由 Runner --check 核对")
        return 0
    issues = check(Path(a.workflow), Path(a.map) if a.map else None, a.server)
    if issues:
        print(f"ISSUES ({len(issues)}):")
        for i in issues:
            print(" -", i)
        return 1
    print(f"CLEAN: {Path(a.workflow).name} 输入消费检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

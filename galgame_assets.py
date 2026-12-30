#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Galgame 前置视觉资产准备（Visual Asset Preparation）。

数据源是 ``task/galgame/assets.json``（资产台账 + 母版/变体链 + 图片生成配置），
与 Ren'Py 原生工程 ``game/`` 配合：图片默认落 ``game/images/``，由 Ren'Py 按文件名自动注册。

  阶段 1  角色锚点图 + 场景锚点图  →  用户确认定稿
  阶段 2  基于锚点图以图生图生成剧情图片（表情立绘/姿势/场景变体/CG）
          → 支持 全量 / 指定数量 / 章节（story-master scene）/ 路线 / 按需

生成能力（ComfyUI / Tela 客户端、workflow 映射、占位图、G10 出图校验）来自
``tools/galgame_renpy.py``，本脚本只做锚点→确认→剧情图两阶段编排。

零第三方依赖（Python 3.9+ 标准库）。

用法：
  python galgame_assets.py --project . --plan                 # 资产盘点预览
  python galgame_assets.py --project . --phase anchors        # 阶段1：只生成锚点
  python galgame_assets.py --project . --phase anchors --confirm  # 人工确认后标记定稿
  python galgame_assets.py --project . --phase story --scope all        # 阶段2：全量
  python galgame_assets.py --project . --phase story --scope count --n 10
  python galgame_assets.py --project . --phase story --scope chapter --chapter SC02
  python galgame_assets.py --project . --phase story --scope route --route route_a
  python galgame_assets.py --project . --phase anchors --mock-images   # 无 CF 时用标准库占位图演示流程
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tools"))
import galgame_renpy as G  # noqa: E402  资产台账 / 图片客户端 / 工作流映射

STATE_REL = "task/galgame/.assets-state.json"

# 参考组合矩阵（哪种图必须引用哪些锚点）——与 director skill §5 一致
REF_RULES = {
    "character_variant": ["character"],      # 表情/姿势立绘 → 角色锚点
    "scene_variant": ["background"],         # 昼夜/天气变化 → 场景锚点
    "cg_dual": ["character", "character", "background"],  # 双人 CG → 两角色 + 场景
    "cg_single": ["character", "background"],             # 单人 CG → 角色 + 场景
    "cg_new_scene": ["character", "background"],          # 新场景 CG → 角色 + 新场景
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}")


def fail(msg):
    log("ERROR " + msg)
    raise SystemExit(1)


def state_path(project):
    return project.root / STATE_REL


def load_state(project):
    path = state_path(project)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            bad = path.with_suffix(".corrupt.json")
            shutil.copy2(path, bad)
            fail(f"资产状态文件损坏，已备份 {bad}；确认后删除再跑")
    return {"anchors_confirmed": False, "generated": {}}


def save_state(project, state):
    path = state_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def is_anchor(asset):
    return bool(asset.get("is_canonical")) or asset.get("kind") in ("character_anchor", "scene_anchor")


def asset_kind_of(asset):
    k = asset.get("kind")
    if k in ("character_anchor", "scene_anchor"):
        return "character" if k == "character_anchor" else "background"
    return k


# ---------- 阶段 0：资产盘点预览 ----------
def inventory(project):
    """按去重后的资产维度统计，而非剧情节点数量。"""
    counts = {"character_anchor": 0, "scene_anchor": 0,
              "character_variant": 0, "scene_variant": 0,
              "cg": 0, "other": 0}
    for aid, a in project.assets.items():
        if is_anchor(a):
            counts["character_anchor" if asset_kind_of(a) == "character" else "scene_anchor"] += 1
        elif a.get("kind") == "cg":
            counts["cg"] += 1
        elif a.get("kind") == "character":
            counts["character_variant"] += 1
        elif a.get("kind") == "background":
            counts["scene_variant"] += 1
        else:
            counts["other"] += 1
    return counts


def print_inventory(project, state):
    counts = inventory(project)
    anchors = counts["character_anchor"] + counts["scene_anchor"]
    story = counts["character_variant"] + counts["scene_variant"] + counts["cg"] + counts["other"]
    print("\n" + "=" * 56)
    print("  视觉资产盘点（按去重后的资产数量，不是剧情节点数）")
    print("=" * 56)
    print(f"  阶段1 锚点图：角色母版 {counts['character_anchor']} · 场景母版 {counts['scene_anchor']} · 合计 {anchors}")
    print(f"  阶段2 剧情图：表情/姿势 {counts['character_variant']} · 场景变体 {counts['scene_variant']}"
          f" · CG {counts['cg']} · 其他 {counts['other']} · 合计 {story}")
    print(f"  锚点状态：{'已确认' if state.get('anchors_confirmed') else '未确认（阶段2 被阻断）'}")
    print(f"  已生成：{len(state.get('generated', {}))} / {len(project.assets)}")
    print("=" * 56 + "\n")


# ---------- 阶段 1：锚点图生成 + 确认门 ----------
def collect_anchors(project):
    return [aid for aid, a in project.assets.items() if is_anchor(a)]


def confirm_anchors(project, state):
    """人工确认门：检查所有锚点图文件存在且有效，才标记定稿。"""
    anchors = collect_anchors(project)
    if not anchors:
        fail("项目没有声明任何锚点资产（is_canonical 或 kind=character_anchor/scene_anchor）")
    problems = []
    for aid in anchors:
        fp = project.asset_path(aid)
        if not G.is_valid_image_file(fp):
            problems.append(f"锚点 {aid} 的图片不存在或无效：{fp}")
    if problems:
        print("[资产] 锚点确认失败：")
        for p in problems:
            print("  - " + p)
        fail("锚点未全部生成，不能确认定稿")
    state["anchors_confirmed"] = True
    state["confirmed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_state(project, state)
    print(f"[资产] 已确认 {len(anchors)} 张锚点图定稿；后续剧情图将以它们为参考。")


# ---------- 阶段 2：按 scope 选取剧情资产 ----------
def scope_assets(project, scope, n=None, chapter=None, route=None):
    """返回按优先级排序的剧情资产 ID（排除锚点）。

    chapter：story-master scenes[].id（如 SC02），取该场景 ``assets`` 列出的剧情资产；
    route：story-master scenes[].route 等于该值的场景资产集合。
    """
    story = [aid for aid in project.assets if aid not in collect_anchors(project)]
    story = G.order_by_master(project, story)
    if scope == "all":
        return story
    if scope == "count":
        return story[:max(1, int(n or 1))]
    if scope in ("chapter", "route"):
        master = G.load_story_master(project.root)
        if not isinstance(master, dict):
            fail(f"--scope {scope} 需要 {G.STORY_REL}（scenes[].assets）")
        wanted = set()
        matched = False
        for sc in master.get("scenes", []) or []:
            if not isinstance(sc, dict):
                continue
            if scope == "chapter" and chapter is not None:
                if str(sc.get("id")) != str(chapter) and str(sc.get("title")) != str(chapter):
                    continue
            elif scope == "route" and route:
                if str(sc.get("route") or "") != str(route):
                    continue
            else:
                continue
            matched = True
            wanted.update(str(a) for a in (sc.get("assets") or []))
        if not matched:
            fail(f"story-master 的 scenes 里没有匹配的 {scope}：{chapter if scope == 'chapter' else route}")
        return [a for a in story if a in wanted]
    return story  # ondemand: 不预生成


# ---------- 生成器（复用 galgame_renpy 的图片客户端 + make_workflow） ----------
def resolve_client(project, base_url=None, tela_bin=None):
    """按工程声明的图片引擎造客户端：comfyui（HTTP）或 tela（tela render）。"""
    client, desc = G.resolve_image_client(project, base_url, tela_bin, interactive=False)
    if client is None:
        if G.image_engine_of(project) == "tela":
            fail("图片引擎是 tela，但没有可用的 tela 客户端")
        fail(f"ComfyUI 服务不可达：{desc}。请先启动（python main.py --disable-auto-launch --port 8188 --disable-fast-disk），"
             "或在 task/galgame/assets.json 的 image_generation.base_url 里指定地址")
    if not client.health():
        fail(f"图片引擎不可达：{desc}")
    return client, desc


def generate_one(project, client, wf, aid, state, mock=False):
    asset = project.assets[aid]
    target = project.asset_path(aid)
    if G.is_valid_image_file(target) and is_anchor(asset):
        # Existing anchor files are visual authority, not regeneration targets.
        log(f"保留已有母版：{aid}；新状态使用新资产 ID 与文件")
        return True
    if G.is_valid_image_file(target) and state.get("generated", {}).get(aid, {}).get("status") == "completed":
        log(f"跳过已完成资产：{aid}")
        return True
    if mock:
        G.generate_mock_assets(project, force=False)
        state.setdefault("generated", {})[aid] = {"status": "completed", "mock": True,
                                                  "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        save_state(project, state)
        log(f"[mock] 标记占位资产：{aid} -> {target}")
        return True
    graph, mapping, _, _ = wf
    master = G.canonical_of(project, aid)
    if master and not state.get("anchors_confirmed"):
        fail(f"资产 {aid} 是变体，但锚点尚未确认定稿；先跑 --phase anchors --confirm")
    if master and (master not in project.assets or not G.is_valid_image_file(project.asset_path(master))):
        fail(f"资产 {aid} 的母版 {master} 图片不存在；先生成锚点图")
    rendered = G.make_workflow(project, graph, mapping, asset, client)
    pid = client.submit(rendered)
    log(f"提交 {aid}：prompt_id={pid}")
    outputs = client.wait(pid)
    info = client.pick_image(outputs, (mapping.get("image_output") or {}).get("node"))
    client.download(info, target)
    state.setdefault("generated", {})[aid] = {"status": "completed", "prompt_id": pid,
                                              "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_state(project, state)
    log(f"完成 {aid} -> {target}")
    return True


def run_phase(project, phase, state, args):
    anchors = collect_anchors(project)
    if phase == "anchors":
        targets = anchors
    else:
        if not state.get("anchors_confirmed"):
            fail("阶段2 被阻断：锚点图未确认。请先 --phase anchors 生成并 --confirm 定稿")
        targets = scope_assets(project, args.scope, args.n, args.chapter, args.route)
    if not targets:
        log("没有需要生成的资产")
        return
    mock = bool(args.mock_images)
    if mock:
        written = G.generate_mock_assets(project, force=False)
        log(f"[mock] 占位图已就绪 {len(project.assets)} 张（本次新写 {len(written)} 张）")
    client, wf, backend = None, None, "mock" if mock else ""
    if not mock:
        if not project.image_generation.get("enabled"):
            fail("image_generation.enabled=false，且未指定 --mock-images；无法生成")
        client, backend = resolve_client(project, args.base_url, args.tela_bin)
        wf = G.validate_workflow(project)
    for aid in targets:
        generate_one(project, client, wf, aid, state, mock=mock)
    log(f"本阶段完成：{len(targets)} 张（{backend}）")


def main():
    ap = argparse.ArgumentParser(description="Galgame 前置视觉资产准备（锚点 → 剧情图）")
    ap.add_argument("--project", default=".", help="Galgame 工程根目录（含 task/galgame/assets.json）")
    ap.add_argument("--plan", action="store_true", help="只做资产盘点预览，不生成")
    ap.add_argument("--phase", choices=["anchors", "story"], help="生产阶段")
    ap.add_argument("--confirm", action="store_true", help="配合 --phase anchors：人工确认锚点定稿")
    ap.add_argument("--scope", choices=["all", "count", "chapter", "route", "ondemand"], default="all")
    ap.add_argument("--n", type=int, help="--scope count 的张数")
    ap.add_argument("--chapter", help="--scope chapter 的 story-master scene id（如 SC02）")
    ap.add_argument("--route", help="--scope route 的路线标识（scenes[].route）")
    ap.add_argument("--base-url", help="ComfyUI HTTP 地址")
    ap.add_argument("--tela-bin", help="tela 可执行文件（图片引擎是 tela 时用；也可写进 assets.json 的 image_generation.tela.bin）")
    ap.add_argument("--mock-images", action="store_true", help="用标准库占位图演示流程，不连 CF")
    args = ap.parse_args()

    try:
        project = G.load_project(args.project)
    except ValueError as exc:
        fail(str(exc))
    state = load_state(project)
    print(f"[资产] 项目：{project.title} · 资产 {len(project.assets)} 张")
    print_inventory(project, state)
    if args.plan:
        return
    if args.confirm:
        confirm_anchors(project, state)
        return
    if not args.phase:
        fail("请指定 --plan / --phase anchors / --phase story / --confirm")
    if args.phase == "story" and not args.mock_images:
        G.require_generation_review(project)
    run_phase(project, args.phase, state, args)


if __name__ == "__main__":
    main()

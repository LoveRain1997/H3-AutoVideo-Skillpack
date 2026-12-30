#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Galgame 前置视觉资产准备（Visual Asset Preparation）。

数据源是 ``task/galgame/assets.json``（资产台账 + 母版/变体链 + 图片生成配置），
与 Ren'Py 原生工程 ``game/`` 配合：图片默认落 ``game/images/``，由 Ren'Py 按文件名自动注册。

  阶段 1  角色锚点图 + 场景锚点图  →  用户确认定稿
  阶段 2  基于锚点图以图生图生成剧情图片（表情立绘/姿势/场景变体/CG）
          → 支持 全量 / 指定数量 / 章节（story-master scene）/ 路线 / 按需

生成能力（ComfyUI / Tela 客户端、workflow 映射、占位图、图像校验）来自
``tools/galgame_renpy.py``，本脚本只做锚点→确认→剧情图两阶段编排。

正式图片完整性校验使用 Pillow，盘点与制作占位图只需标准库。

用法：
  python galgame_assets.py --project . --plan                 # 资产盘点预览
  python galgame_assets.py --project . --authorized --phase anchors        # 阶段1：只生成锚点
  python galgame_assets.py --project . --phase anchors --confirm  # 人工确认后标记定稿
  python galgame_assets.py --project . --authorized --phase story --scope all        # 阶段2：全量
  python galgame_assets.py --project . --authorized --phase story --scope count --n 10
  python galgame_assets.py --project . --authorized --phase story --scope chapter --chapter SC02
  python galgame_assets.py --project . --authorized --phase story --scope route --route route_a
  python galgame_assets.py --project . --phase anchors --mock-images   # 无 CF 时用标准库占位图演示流程
"""
from __future__ import annotations

import argparse
import tempfile
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tools"))
import galgame_renpy as G  # noqa: E402  资产台账 / 图片客户端 / 工作流映射


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}")


def fail(msg):
    log("ERROR " + msg)
    raise SystemExit(1)


def load_state(project):
    try:
        return G.asset_state(project)
    except (OSError, ValueError) as exc:
        fail(f"资产状态不可读，原件未改动：{G.STATE_REL}（{exc}）")


def save_state(project, state):
    G.write_json(project.root / G.STATE_REL, state)


def is_anchor(asset):
    return bool(asset.get("is_canonical")) or asset.get("kind") in ("character_anchor", "scene_anchor")


def asset_kind_of(asset):
    k = asset.get("kind")
    if k in ("character_anchor", "scene_anchor"):
        return "character" if k == "character_anchor" else "background"
    return k


# ---------- 阶段 0：资产盘点预览 ----------
def image_ids(project):
    return [aid for aid in project.assets if project.asset_path(aid).suffix.lower() in G.IMAGE_TYPES]


def inventory(project):
    """按去重后的资产维度统计，而非剧情节点数量。"""
    counts = {"character_anchor": 0, "scene_anchor": 0,
              "character_variant": 0, "scene_variant": 0,
              "cg": 0, "other": 0}
    for aid in image_ids(project):
        a = project.assets[aid]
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
    print(f"  锚点状态：{'已确认' if anchors_current(project, state) else '未确认（阶段2 被阻断）'}")
    print(f"  生成记录（未复验）：{len(state.get('generated', {}))} / {len(project.assets)}")
    print("=" * 56 + "\n")


# ---------- 阶段 1：锚点图生成 + 确认门 ----------
def collect_anchors(project):
    return [aid for aid in image_ids(project) if is_anchor(project.assets[aid])]


def anchor_snapshot(project):
    return {aid: {"sha256": G.sha256_file(project.asset_path(aid)),
                  "owner_id": project.assets[aid].get("owner_id"), "kind": project.assets[aid].get("kind")}
            for aid in collect_anchors(project) if project.asset_path(aid).is_file()}


def anchors_current(project, state):
    if not state.get("anchors_confirmed") or not state.get("anchor_snapshot"):
        return False
    current = anchor_snapshot(project)
    return len(current) == len(collect_anchors(project)) and current == state["anchor_snapshot"]


def confirm_anchors(project, state):
    """人工确认门：检查所有锚点图文件存在且有效，才标记定稿。"""
    anchors = collect_anchors(project)
    if not anchors:
        fail("项目没有声明任何锚点资产（is_canonical 或 kind=character_anchor/scene_anchor）")
    problems = G.asset_kind_checks(project)
    before = anchor_snapshot(project)
    for aid in anchors:
        fp = project.asset_path(aid)
        if G.image_status(fp, aid) != "ready":
            problems.append(f"锚点 {aid} 的图片不存在或无效：{fp}")
    if problems:
        print("[资产] 锚点确认失败：")
        for p in problems:
            print("  - " + p)
        fail("锚点未全部生成，不能确认定稿")
    if before != anchor_snapshot(project):
        fail("确认期间锚点图已变化，请复核当前文件")
    state["anchor_snapshot"] = before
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
    if scope == "ondemand":
        return []
    story = [aid for aid in image_ids(project) if not is_anchor(project.assets[aid])]
    story = G.order_by_master(project, story)
    if scope == "all":
        return story
    if scope == "count":
        if not n or n < 1:
            fail("--scope count 需给出正整数 --n")
        return story[:n]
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
    fail(f"未知资产范围 {scope}")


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


def generate_one(project, client, wf, aid, state):
    asset = project.assets[aid]
    target = project.asset_path(aid)
    status = G.image_status(target, aid)
    if status == "ready" and is_anchor(asset):
        log(f"保留已有母版：{aid}；新状态使用新资产 ID 与文件")
        return
    if status == "invalid":
        fail(f"保留现有异常文件 {target}，请核实或另用新的资产路径")
    paths = G.reference_paths(project, asset)
    confirmed = {} if is_anchor(asset) else {
        project.asset_path(key): row["sha256"] for key, row in state.get("anchor_snapshot", {}).items()
    }
    fingerprint = G.request_fingerprint(project, wf, asset, paths, confirmed=confirmed)
    if status == "ready":
        last = (state.get("generated") or {}).get(aid) or {}
        if (last.get("status") == "completed" and not last.get("mock")
                and last.get("fingerprint") == fingerprint and last.get("sha256") == G.sha256_file(target)):
            log(f"跳过已核实资产：{aid}")
            return
        fail(f"{aid} 已有图片与本次请求或历史记录不符，保留原图，请给新状态分配新 ID 与文件")
    graph, mapping, _, _ = wf
    previous = G.sha256_file(target) if target.is_file() else None
    rendered = G.make_workflow(project, graph, mapping, asset, client, paths=paths)
    pid = client.submit(rendered)
    log(f"提交 {aid}：prompt_id={pid}")
    info = client.pick_image(client.wait(pid), (mapping.get("image_output") or {}).get("node"))
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        candidate = Path(temp) / target.name
        client.download(info, candidate)
        if G.image_status(candidate, aid) != "ready":
            fail(f"{aid} 下载结果无法作为正式图片，原文件未改动")
        if ((G.sha256_file(target) if target.is_file() else None) != previous
                or G.request_fingerprint(project, wf, asset, paths) != fingerprint):
            fail(f"生成期间 {aid} 的输入或输出已变化，保留原文件")
        digest = G.sha256_file(candidate)
        candidate.replace(target)
    state.setdefault("generated", {})[aid] = {"status": "completed", "prompt_id": pid,
                                              "sha256": digest, "fingerprint": fingerprint,
                                              "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_state(project, state)
    log(f"完成 {aid} -> {target}")


def run_phase(project, phase, state, args):
    targets = (collect_anchors(project) if phase == "anchors" else
               scope_assets(project, args.scope, args.n, args.chapter, args.route))
    if not targets:
        log("没有需要生成的资产")
        return
    if args.mock_images:
        written = G.generate_mock_assets(project, aids=targets)
        log(f"[mock] 本次新写 {len(written)} 张演示图，不计入正式生成记录")
        return
    if not args.authorized:
        fail("正式生图需本次用户授权后传 --authorized，未调用引擎")
    if phase == "story" and not anchors_current(project, state):
        fail("锚点未确认或已变化，复核后使用 --phase anchors --confirm")
    if not project.image_generation.get("enabled"):
        fail("image_generation.enabled=false，且未指定 --mock-images；无法生成")
    problems = G.asset_kind_checks(project)
    if problems:
        fail("\n".join(problems))
    wf = G.validate_workflow(project)
    client, backend = resolve_client(project, args.base_url, args.tela_bin)
    for aid in targets:
        generate_one(project, client, wf, aid, state)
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
    ap.add_argument("--authorized", action="store_true", help="用户已授权本次范围的本地生图")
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
    try:
        if args.confirm:
            if args.phase != "anchors" or args.mock_images:
                fail("确认仅适用于正式 --phase anchors")
            confirm_anchors(project, state)
            return
        if not args.phase:
            fail("请指定 --plan / --phase anchors / --phase story / --confirm")
        run_phase(project, args.phase, state, args)
    except (OSError, ValueError, RuntimeError) as exc:
        fail(str(exc))


if __name__ == "__main__":
    main()

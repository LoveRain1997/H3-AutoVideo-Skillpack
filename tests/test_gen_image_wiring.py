# -*- coding: utf-8 -*-
"""参考图接线：编码器必须吃 vae，第 2 张起按工作流原样直连。

被防的具体事故：底稿从 UI 转 API 时丢了 `TextEncodeQwenImage21.vae <- VAELoader`
这条线，编码器拿不到参考图条件，只能靠 CLIP 侧文字提示凑人物。出图表现为
身份丢失——多长一支角、换一张脸。当时脚本、门禁、测试全绿，因为没有任何一处
断言“参考图真的进了编码器的 vae 口”。

第二条同源事故：后续槽位被自造成 `LoadImage -> ImageScaleToTotalPixels` 链，
和用户手跑通的工作流（image_2 是原始 LoadImage）不一致，出图跟着漂。
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import gen_image as G  # noqa: E402


def _link_targets(node: dict) -> list[str]:
    return [str(v[0]) for v in (node.get("inputs") or {}).values()
            if isinstance(v, list) and len(v) == 2]


def test_base_graph_encoder_has_vae() -> None:
    graph = G.load_base_graph()
    enc = graph[G.NODE_ENCODER]
    assert "vae" in enc["inputs"], "编码器没有 vae：参考图进不了条件，身份必丢"
    vae_node = graph[str(enc["inputs"]["vae"][0])]
    assert vae_node["class_type"] == "VAELoader"


def test_ensure_encoder_vae_is_idempotent() -> None:
    graph = G.load_base_graph()
    before = dict(graph[G.NODE_ENCODER]["inputs"])
    assert G.ensure_encoder_vae(graph) == []
    assert graph[G.NODE_ENCODER]["inputs"] == before


def test_later_references_are_raw_loadimage() -> None:
    graph = G.load_base_graph()
    for i in (1, 2, 3):
        G.wire_reference(graph, i, f"ref_{i}.png")
    enc = graph[G.NODE_ENCODER]["inputs"]
    assert enc["images.image_1"][0] == G.NODE_SCALE1
    for slot in ("images.image_2", "images.image_3"):
        src = graph[str(enc[slot][0])]
        assert src["class_type"] == "LoadImage", f"{slot} 不该接缩放链"


def test_every_wired_slot_points_at_an_existing_node() -> None:
    graph = G.load_base_graph()
    for i in (1, 2, 3):
        G.wire_reference(graph, i, f"ref_{i}.png")
    for nid, node in graph.items():
        for target in _link_targets(node):
            assert target in graph, f"node {nid} 接到不存在的 node {target}"
def test_preview_empty_canvas_retains_reference_conditioning():
    graph = G.load_base_graph()
    G.wire_reference(graph, 1, "a.png")
    G.wire_reference(graph, 2, "b.png")
    mode = G.configure_canvas(graph, True, True, "9:16 (Portrait Widescreen)")
    assert mode == "reference-conditioned-empty"
    assert graph[G.NODE_SWITCH]["inputs"]["switch"] is True
    assert graph[G.NODE_ENCODER]["inputs"]["images.image_1"][0] == G.NODE_SCALE1
    assert "images.image_2" in graph[G.NODE_ENCODER]["inputs"]
    assert "vae" in graph[G.NODE_ENCODER]["inputs"]
    ratio = next(n["inputs"]["aspect_ratio"] for n in graph.values()
                 if n["class_type"] == "ResolutionSelector")
    assert ratio == "9:16 (Portrait Widescreen)"


def test_normal_canvas_modes_unchanged():
    graph = G.load_base_graph()
    assert G.configure_canvas(graph, True) == "img2img"
    assert graph[G.NODE_SWITCH]["inputs"]["switch"] is False
    assert G.configure_canvas(graph, False) == "txt2img"
    assert "images.image_1" not in graph[G.NODE_ENCODER]["inputs"]


def test_fixed_steps_read_from_actual_curve():
    import pytest
    graph = G.load_base_graph()
    steps = len(graph[G.NODE_SIGMAS]["inputs"]["sigmas"].split(",")) - 1
    assert G.fixed_steps(graph) == steps
    assert G.fixed_steps(graph, steps) == steps
    with pytest.raises(ValueError):
        G.fixed_steps(graph, steps + 1)

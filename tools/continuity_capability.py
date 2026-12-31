#!/usr/bin/env python3
"""生成连续性能力合同（continuity-capability/v1）。

规格来源：本轮《H3 生成工程系统改造方案》§六「连续性必须成为独立的引擎能力合同」。
规格给的是**语义**，不是节点 ID——所以本模块只做两件事：

1. 把五个能力标识固定下来，并写死它们**互不冒充**的关系：
   image_keyframe / frame_reference_chain / window_latent_carry /
   native_av_latent_continuation / audio_continuation。
   native_av_latent_continuation（跨 Job 携带同步视频+音频 latent）**不能**由
   frame_reference_chain（上一段末帧当图片参考）或 window_latent_carry
   （单次长任务内部的重叠窗口）代替——这是规格点名的硬规则。

2. 从**真实证据**算出每个能力的 available / allowed：
   - ComfyUI：读真实 API / UI 工作流里真实存在的节点类名与输入键；
   - Tela：读包内 Tela 单节点模板真实存在的输入槽 + Runner 真实识别的输入键；
   - 政策层（allowed）来自 references/generation-continuity-policy.md 与执行合同。
   任何一项算不出证据就写「不可用 + 缺什么」，不猜、不用近似节点名冒充。

用法：
    python tools/continuity_capability.py --project <工程目录> [--json]
    python tools/continuity_capability.py --engine tela [--json]
退出码：0 = 合同生成成功；2 = 工程声明的连续性请求无法满足（见 notices）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = "continuity-capability/v1"

# ---------------------------------------------------------------- 能力标识

CAPABILITY_IDS = (
    "image_keyframe",
    "frame_reference_chain",
    "window_latent_carry",
    "native_av_latent_continuation",
    "audio_continuation",
)

CAPABILITY_MEANING = {
    "image_keyframe": "图片首帧 / 末帧 / 指定帧锚定；原生时间码关键帧必须另有输入槽证据",
    "frame_reference_chain": "显式截取上一生成结果的一帧，作为下一段普通图片参考；自动末帧链仍禁用",
    "window_latent_carry": "单次长任务内部携带重叠窗口状态",
    "native_av_latent_continuation": "跨 Job 携带同步视频与音频 latent",
    "audio_continuation": "音频衔接方式单独声明",
}

# 硬规则：这些能力**不能**被当成 native_av_latent_continuation 的替代品。
FORBIDDEN_SUBSTITUTES = {
    "native_av_latent_continuation": (
        "frame_reference_chain",
        "window_latent_carry",
        "image_keyframe",
    ),
}

# 执行连续性机制（与上面的五项基础能力分开）：它们描述“同一个 Shot 怎么执行”，
# 不是跨 Job 同步 AV latent 的替身，也不能互相顶替。
EXECUTION_MECHANISM_IDS = (
    "single_pass",
    "windowed_long_video",
    "tela_extend",
    "addguide_chain",
)
EXECUTION_MECHANISM_MEANING = {
    "single_pass": "生成过程内连续（Intra-generation）：单个 Generation Window 直接生成（Single Pass）",
    "windowed_long_video": "生成过程内连续（Intra-generation）：Tela Sliding Window / ComfyUI Context Windows 在同一 Job 内滚动窗口推理携带，窗口不是剪辑点",
    "tela_extend": "已有媒体条件后续生成（Media-conditioned）：Tela 跨 Job --extend 续接（默认前段媒体尾部桥接；配 latent_extend: true 时走 video.latent_extend 视频潜空间直传），用于无切镜分阶段反馈迭代",
    "addguide_chain": "已有媒体条件后续生成（Media-conditioned）：ComfyUI 跨 Job AddGuide 尾段视频条件链（消费前段真实视频，非严格 AV latent 同步延续）",
}

# ---------------------------------------------------------------- 事实识别用的真实键名 / 类名片段
# 只允许使用本包工作流 / 模板 / Runner 里真实存在的名字，不允许编造节点 ID。

KEYFRAME_INPUT_KEYS = (
    "first_frame", "last_frame", "first_image", "last_image",
    "start_image", "end_image",
)
NATIVE_KEYFRAME_KEYS = (
    "native_keyframe", "native_keyframes", "timecoded_frames",
    "temporal_keyframes", "keyframe_timecodes",
)
IMAGE_REF_PATTERN = re.compile(r"(^|\.)ref_image_\d+$")
WINDOW_KEY_HINT = "window"
CONTINUATION_CLASS_HINT = "continuation"
AUDIO_INPUT_PREFIXES = ("audio",)
AUDIO_CLASS_NAMES = ("LoadAudio",)

POLICY_DOC = "references/generation-continuity-policy.md"


def _nodes_of(graph: dict) -> list[dict]:
    """返回 [{id, class, keys, mode}]。

    三种图都要认：
    - API 图：nodes 是字典，inputs 是字典（键名 = 输入槽名）；
    - UI 图：nodes 是数组，inputs 是 [{name, type, link}]，参数值在 widgets_values_named；
    - 老 UI 图：inputs 是 [[name, type, value]]。
    只取**真实存在的槽名 / 控件名**，不推断不存在的输入。
    """
    out: list[dict] = []
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if nodes is None and isinstance(graph, dict):
        # API 图：节点号就是顶层键（{"136": {"class_type": ..., "inputs": {...}}}）
        flat = {k: v for k, v in graph.items()
                if isinstance(v, dict) and ("class_type" in v or "inputs" in v)}
        nodes = flat or None
    if isinstance(nodes, dict):
        for nid, node in nodes.items():
            if not isinstance(node, dict):
                continue
            cls = str(node.get("class_type") or node.get("type") or "")
            ins = node.get("inputs")
            keys = sorted(ins.keys()) if isinstance(ins, dict) else []
            out.append({"id": str(nid), "class": cls, "keys": keys,
                        "mode": node.get("mode", 0)})
    elif isinstance(nodes, list):
        for node in nodes:
            if not isinstance(node, dict):
                continue
            nid = str(node.get("id", ""))
            cls = str(node.get("class_type") or node.get("type") or "")
            keys: set[str] = set()
            ins = node.get("inputs")
            if isinstance(ins, list):
                for it in ins:
                    if isinstance(it, dict):
                        name = it.get("name") or it.get("label")
                        if name:
                            keys.add(str(name))
                    elif isinstance(it, (list, tuple)) and it:
                        keys.add(str(it[0]))
            elif isinstance(ins, dict):
                keys |= set(ins.keys())
            named = node.get("widgets_values_named")
            if isinstance(named, dict):
                keys |= {str(k) for k in named.keys()}
            out.append({"id": nid, "class": cls, "keys": sorted(keys), "mode": node.get("mode", 0)})
    return out


def _cap(available: bool, allowed: bool, provider: str,
         evidence: list[str] | None = None, reason: str | None = None,
         level: str = "wired_in_graph") -> dict:
    """level 是证据层级，回答「凭什么说这个能力可用」：

    - wired_in_graph：真实节点接了线，且能走到输出节点；
    - node_present_unwired：节点在，但没接到生成路径（不算可用）；
    - template_slot：模板里真有这个输入槽；
    - runner_accepts_only：只有 Runner 认这个输入键，模板没预置槽；
    - interface_only：只有接口 / CLI 参数层面的支持，没有工作流级证据；
    - absent：找不到任何证据。
    """
    return {
        "available": bool(available),
        "allowed": bool(allowed),
        "provider": provider,
        "evidence_level": level,
        "evidence": list(evidence or []),
        "reason": reason,
    }


def _reaches_output(graph: dict, start: str, nodes: list[dict]) -> tuple[bool, str | None]:
    """从 start 顺着连线往下走，能不能走到输出类节点。

    支持 API 图（inputs 值形如 [node_id, slot]）与 UI 图（顶层 links）。
    只认真实连线，不按类名猜「大概会接上」。
    """
    down: dict[str, set[str]] = {}
    raw = graph.get("nodes") if isinstance(graph.get("nodes"), (dict, list)) else graph
    if isinstance(raw, dict):
        for nid, node in raw.items():
            if not isinstance(node, dict):
                continue
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            for v in ins.values():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)):
                    down.setdefault(str(v[0]), set()).add(str(nid))
    elif isinstance(raw, list):
        for lnk in graph.get("links") or []:
            if isinstance(lnk, list) and len(lnk) >= 4:
                down.setdefault(str(lnk[1]), set()).add(str(lnk[3]))
    cls_of = {n["id"]: n["class"] for n in nodes}
    seen: set[str] = set()
    stack = [start]
    while stack:
        cur = stack.pop()
        for nxt in down.get(cur, ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            cls = cls_of.get(nxt, "")
            if re.search(r"(save|preview|combine|output|vhs_)", cls, re.I):
                return True, nxt
            stack.append(nxt)
    return False, None


# ---------------------------------------------------------------- ComfyUI 事实


def _cf_capabilities(graph: dict, workflow_label: str | None) -> dict:
    nodes = _nodes_of(graph)
    ev_label = workflow_label or "workflow"

    def _hits(pred):
        return [(n["id"], n["class"], k, n.get("mode", 0)) for n in nodes for k in n["keys"]
                if pred(k)]

    def _ev(nid, cls, k=None, mode=0):
        base = f"{ev_label}: node {nid} class_type={cls}"
        if k:
            base += f" 输入/控件含 {k}"
        if mode:
            base += f"（UI mode={mode}）"
        return base

    # 1) image_keyframe：工作流里真的有首 / 尾帧条件输入才算。
    #    原生时间码关键帧是更强的能力：必须有专门的时间码/关键帧输入槽，
    #    不能拿普通 first_frame / last_frame 冒充。
    native_kf = _hits(lambda k: k in NATIVE_KEYFRAME_KEYS)
    kf = _hits(lambda k: k in KEYFRAME_INPUT_KEYS)
    if native_kf:
        nid, cls, k, mode = native_kf[0]
        image_keyframe = _cap(
            True, True,
            f"{cls}#{nid} 的原生时间码关键帧输入 {k}",
            [_ev(nid, cls, k, mode)],
            None,
        )
    elif kf:
        nid, cls, k, mode = kf[0]
        image_keyframe = _cap(
            True, True,
            f"{cls}#{nid} 的 {k} 输入",
            [_ev(nid, cls, k, mode)],
            None,
        )
    else:
        image_keyframe = _cap(
            False, False,
            "本工作流没有首 / 尾帧条件输入",
            [f"{ev_label}: 全部节点的输入槽里没有 {', '.join(KEYFRAME_INPUT_KEYS)}，"
             f"也没有原生时间码关键帧槽 {', '.join(NATIVE_KEYFRAME_KEYS)}"],
            "这份工作流没有任何节点的首 / 尾帧条件输入；"
            "要锚定首尾帧，必须把 H3 的 I2V / FL2VA 条件节点接进工作流，"
            "不能拿普通参考图槽当关键帧锚定。",
        )

    # 2) frame_reference_chain：显式 runtime_refs 截取上一段的一帧作为普通图片参考。
    ref = _hits(lambda k: bool(IMAGE_REF_PATTERN.search(k)))
    if ref:
        nid, cls, k, mode = ref[0]
        frame_reference_chain = _cap(
            True, True,
            f"{cls}#{nid} 的 {k} 图片槽",
            [_ev(nid, cls, k, mode)],
            "只允许在 reference-map 里用 runtime_refs 显式声明 source_job / capture "
            "（start、end 或 seconds）后截帧，并作为普通图片参考。"
            f"（{POLICY_DOC} §3）",
        )
    else:
        frame_reference_chain = _cap(
            False, False,
            "本工作流没有图片参考槽",
            [f"{ev_label}: 全部节点的输入槽里没有 ref_image_<n> 系列"],
            "这份工作流没有图片参考槽，既做不了显式截帧参考，"
            "也接不了普通参考图。",
        )

    # 3) window_latent_carry：ComfyUI 内置 MiniMaxH3ContextWindows 同 Job 窗口化；
    #    也兼容旧/通用窗口键（键名含 window）。默认按已验证可用处理：工作流未显式接线时
    #    Runner 渲染时会把内置节点插到 BasicGuider.model 前。
    ctx_nodes = []
    for n in nodes:
        keys = [str(k) for k in n["keys"]]
        is_ctx_class = "contextwindows" in n["class"].lower()
        has_ctx_keys = any(k in ("context_length", "context_overlap") for k in keys)
        legacy_win = any(WINDOW_KEY_HINT in k.lower() for k in keys)
        if (is_ctx_class and has_ctx_keys) or legacy_win:
            ctx_nodes.append((n, keys))
    active_ctx = None
    for n, keys in ctx_nodes:
        wired, sink = _reaches_output(graph, n["id"], nodes)
        if wired and not n.get("mode", 0):
            active_ctx = (n, keys, sink)
            break
    if active_ctx:
        n, keys, sink = active_ctx
        cls, nid = n["class"], n["id"]
        sequential = "sequential_steps" in keys and "carry_frames" in keys
        detail = ("含 sequential_steps/carry_frames（0.48+ 顺序窗口前 N 步续接）" if sequential
                  else "旧 schema（仅 context_length/context_overlap/fuse_method 等联合采样窗口）")
        key_ev = next((k for k in ("context_length", "context_overlap") if k in keys), keys[0])
        window_latent_carry = _cap(
            True, True,
            f"{cls}#{nid} 同 Job 上下文窗口（MiniMaxH3ContextWindows）",
            [_ev(nid, cls, key_ev, n.get("mode", 0)),
             f"下游可走到输出节点 {sink}", detail],
            "窗口携带只在**同一个 Job 内部**滚动生成同一个不中断镜头（windowed_long_video），"
            "不是跨 Job 的 native_av_latent_continuation；Runner 按 window_plan 写 "
            "context_length/context_overlap，旧版 ComfyUI 缺 sequential_steps/carry_frames 时"
            "自动按联合采样窗口降级。",
            level="wired_in_graph",
        )
    else:
        present = ctx_nodes[0][0] if ctx_nodes else None
        present_note = (f"工作流里已有 {present['class']}#{present['id']} 但未接通输出链路；"
                        "Runner 渲染时改在 BasicGuider.model 前自动插入内置节点"
                        if present else
                        f"{ev_label}: 输入槽里没有 {WINDOW_KEY_HINT} / context_length 键")
        window_latent_carry = _cap(
            True, True,
            "ComfyUI 内置 MiniMaxH3ContextWindows（Runner 自动插入模型链）",
            [present_note,
             "Runner render() 在 BasicGuider / Guider.model 输入前插入 MiniMaxH3ContextWindows，"
             "按 window_plan 写 context_length/context_overlap；"
             "旧版 ComfyUI <0.44 或缺字段时按 live object_info 提示/降级"],
            "默认已验证可用：同一 Job 内用 ComfyUI 内置上下文窗口节点执行不中断长镜头；"
            "跨 Job 仍不是 native_av_latent_continuation（跨 Job 用 addguide_chain）。",
            level="runner_injects_builtin_node",
        )

    # 4) native_av_latent_continuation：节点存在还不够，必须真接到生成输出链上。
    cont = [(n["id"], n["class"], n.get("mode", 0)) for n in nodes
            if CONTINUATION_CLASS_HINT in n["class"].lower()]
    if cont:
        nid, cls, mode = cont[0]
        wired, sink = _reaches_output(graph, nid, nodes)
        if wired and not mode:
            native = _cap(
                True, False,
                f"{cls}#{nid}",
                [_ev(nid, cls, None, mode), f"下游可走到输出节点 {sink}"],
                "工作流里存在已接通的 Continuation 节点；本包仍不把跨 Job 同步音画 latent "
                "纳入执行合同（不自动派生、不宣称可用），声明该能力仍会被构建门禁拒绝。"
                "只有未来明确改写合同并完成真实运行验收后才可放开。",
                level="wired_in_graph",
            )
        else:
            why = "该节点被 bypass（UI mode≠0）" if mode else "该节点没有任何下游连线能走到输出节点"
            native = _cap(
                False, False,
                f"{cls}#{nid}（节点存在，但未计入生成路径）",
                [_ev(nid, cls, None, mode), f"下游可达性：{why}"],
                "工作流里出现了 Continuation 类节点，但" + why
                + "；节点存在 ≠ 工作流接通。要判定可用，必须把它接进采样/输出路径。"
                "在此之前，跨 Job 携带同步视频与音频 latent 仍算不可用，"
                "也不得用末帧图片参考链或窗口携带冒充。",
                level="node_present_unwired",
            )
    else:
        native = _cap(
            False, False,
            "本工作流没有 Continuation 节点",
            [f"{ev_label}: 全部节点 class_type 里不含 {CONTINUATION_CLASS_HINT}"],
            "本包未接入 ComfyUI-Minimax-H3-Continuation；"
            "跨 Job 携带同步视频与音频 latent 在本工程不可用。"
            "不得用末帧图片参考链、单次任务内窗口携带或关键帧锚定冒充它。",
        )

    # 5) audio_continuation：真实音频输入节点 / 音频输入键。
    aud = [(n["id"], n["class"], k, n.get("mode", 0)) for n in nodes for k in n["keys"]
           if n["class"] in AUDIO_CLASS_NAMES
           or any(k.lower().startswith(p) for p in AUDIO_INPUT_PREFIXES)]
    audio_nodes = [a for a in aud if a[1] in AUDIO_CLASS_NAMES]
    pick = (audio_nodes or aud)
    if pick:
        nid, cls, k, mode = pick[0]
        audio_continuation = _cap(
            True, True,
            f"{cls}#{nid}" + (f" 的 {k} 输入" if k else ""),
            [_ev(nid, cls, k, mode)],
            None,
        )
    else:
        audio_continuation = _cap(
            False, False,
            "本工作流没有音频输入",
            [f"{ev_label}: 没有 {', '.join(AUDIO_CLASS_NAMES)} 节点，也没有 audio* 输入"],
            "这份工作流没有音频输入路径，音频衔接只能靠外部预切音频文件。",
        )

    return {
        "image_keyframe": image_keyframe,
        "frame_reference_chain": frame_reference_chain,
        "window_latent_carry": window_latent_carry,
        "native_av_latent_continuation": native,
        "audio_continuation": audio_continuation,
    }


# ---------------------------------------------------------------- Tela 事实


def _tela_capabilities(template_inputs: dict | None, workflow_label: str | None) -> dict:
    ins = template_inputs if isinstance(template_inputs, dict) else {}
    ev_label = workflow_label or "templates/tela/tela-video-ref2va.json"

    if "pins" in ins or "keyframe_until" in ins:
        image_keyframe = _cap(
            True, True,
            "Tela native timecoded frame pins (--pins / --keyframe-until)",
            [f"{ev_label}: 模板输入表含 pins / keyframe_until 槽；"
             "构建期把 native_keyframe 的 time_position 编译成每张参考图的帧号"],
            "pins 把参考图钉在指定输出帧，是真实时间码关键帧输入；"
            "只允许由构建期从 native_keyframe 生成，不能手写成普通参考图。",
            level="template_slot",
        )
    elif "first_frame" in ins or "last_frame" in ins:
        image_keyframe = _cap(
            True, True,
            "Tela first_frame / last_frame 槽",
            [f"{ev_label}: 模板输入表里确有 first_frame / last_frame 槽"],
            None,
            level="template_slot",
        )
    else:
        image_keyframe = _cap(
            False, False,
            "Tela 模板没有 first_frame / last_frame 槽",
            [f"{ev_label}: 模板输入键里没有 first_frame / last_frame"],
            "Runner 认这两个动态键，但当前模板没有预置对应槽——"
            "模板里不存在的槽在提交时写不进去，所以关键帧锚定按不可用计；"
            "要用就把首尾帧槽加进 Tela 模板再重算。",
            level="runner_accepts_only",
        )

    if "ref_image_0" in ins:
        frame_reference_chain = _cap(
            True, True,
            "Tela ref_image_0 普通图片槽（runtime_refs 显式截帧）",
            [f"{ev_label}: 模板输入含 ref_image_0..N 普通参考槽"],
            "只允许 runtime_refs 显式截帧后作为普通图片参考；"
            "不携带 latent，不保证姿态精确复现。"
            f"（{POLICY_DOC} §3）",
            level="template_slot",
        )
    else:
        frame_reference_chain = _cap(
            False, False,
            "Tela 模板没有普通参考图槽",
            [f"{ev_label}: 模板输入不含 ref_image_0"],
            "模板没有 ref_image_N 普通参考槽，显式截帧参考也接不进去。",
            level="absent",
        )

    window_latent_carry = _cap(
        True, True,
        "Tela 单次长任务内的 Context Windows（--window-frames / --window-overlap / --window-blend）",
        ["Tela 上游 long-video.md 明确支持单次 render 内的窗口重叠与 latent 携带；"
         "本项目由 tools/tela_window_plan.py 生成 window_plan 并用 tela render 的 per-Job 参数执行"],
        "仅限**同一个 Tela 长视频任务内部**的窗口携带，用来接窗口接缝；"
        "窗口携带只在同一 Job 内生效；跨 Job 媒体条件续接走 --extend（默认媒体尾部桥接，"
        "或 latent_extend: true 的 video.latent_extend 视频潜空间直传）——它续接的是视频潜空间状态，"
        "不等于跨 Run 同步音视频整体的 native_av_latent_continuation。",
        level="interface_only",
    )

    native = _cap(
        False, False,
        "Tela 公开 CLI 没有跨 Run 的音视频联合 AV latent 整体导入 / 拼接接口（视频单路 latent 续接已由 video.latent_extend 接入）",
        ["视频 latent 续接：--extend <latent.safetensors>（配 latent_extend: true，源段 --decode off 产出，video.latent_extend）；默认 --extend 媒体尾部重编码；--shots 使用末帧；窗口 carry 仅在同一任务内生效"],
        "同步音视频联合 AV latent 跨 Run 整体延续（native_av_latent_continuation）在 Tela 上不可用；"
        "可用的分别是 windowed_long_video（同 Job 窗口携带）、tela_extend（媒体桥接）和"
        " video.latent_extend（跨 Job 视频潜空间直传），后两者都不得冒充音视频联合 native_av_latent_continuation。",
        level="absent",
    )

    audio_slots = [k for k in ("audio", "ref_audio_0") if k in ins]
    if "audio" in ins or "ref_audio_0" in ins:
        audio_continuation = _cap(
            True, True,
            "Tela 音频槽：" + " / ".join(audio_slots),
            [f"{ev_label}: 模板输入确含 {', '.join(audio_slots)}"],
            None if len(audio_slots) == 2 else
            "模板只预置了 " + " / ".join(audio_slots) + "；另一个音频槽不在模板里，"
            "音频衔接的可用范围按现有槽位算，别按 Runner 的键表推算。",
            level="template_slot",
        )
    else:
        audio_continuation = _cap(
            False, False,
            "Tela 模板没有 audio / ref_audio_0 槽",
            [f"{ev_label}: 模板输入键里既没有 audio 也没有 ref_audio_0"],
            "这份模板没有音频输入槽，音频衔接不可用；不要按 Tela CLI 参数假装接通。",
            level="absent",
        )

    return {
        "image_keyframe": image_keyframe,
        "frame_reference_chain": frame_reference_chain,
        "window_latent_carry": window_latent_carry,
        "native_av_latent_continuation": native,
        "audio_continuation": audio_continuation,
    }


# ---------------------------------------------------------------- 合同生成


def compute_capabilities(engine: str, graph: dict | None = None,
                          template_inputs: dict | None = None,
                          workflow_label: str | None = None, transport: str = "cli") -> dict:
    """算出某个引擎 / 这份工作流的连续性能力合同。"""
    engine = (engine or "comfyui").strip().lower()
    if engine == "tela":
        caps = _tela_capabilities(template_inputs, workflow_label)
        if transport != "cli":
            caps["window_latent_carry"].update(allowed=False, reason="段级窗口计划仅支持 Tela CLI")
    else:
        caps = _cf_capabilities(graph or {}, workflow_label)
    return {
        "schema_version": SCHEMA_VERSION,
        "engine": engine,
        "workflow": workflow_label,
        "capabilities": caps,
        "notices": [],
    }


def compute_execution_mechanisms(engine: str, graph: dict | None = None,
                                 template_inputs: dict | None = None,
                                 workflow_label: str | None = None,
                                 transport: str = "cli",
                                 contract: dict | None = None) -> dict:
    """计算某个引擎/工作流的执行连续性机制（与五项基础能力分开，不混写）。

    这三个机制不能互相顶替，也不等于 native_av_latent_continuation：
    - windowed_long_video：Tela 同 Job 内窗口化；
    - tela_extend：Tela 跨 Job 媒体尾部重编码桥接；
    - addguide_chain：ComfyUI 跨 Job 视频条件链，必须真实接通 MiniMaxH3AddGuide。
    """
    engine = (engine or "comfyui").strip().lower()
    transport = str(transport or "cli").strip().lower() or "cli"
    caps = ((contract or {}).get("capabilities") or
            compute_capabilities(engine, graph=graph, template_inputs=template_inputs,
                                 workflow_label=workflow_label, transport=transport).get("capabilities") or {})
    if engine == "tela":
        window = caps.get("window_latent_carry") or {}
        windowed = _cap(
            bool(window.get("available")),
            bool(window.get("available")) and bool(window.get("allowed")) and transport == "cli",
            "Tela 同 Job 窗口化（tela_window_plan / window_latent_carry）",
            list(window.get("evidence") or []),
            window.get("reason") or ("窗口化仅支持 Tela CLI；serve 不保留请求级窗口参数"
                                     if transport != "cli" else None),
            "template_slot" if window.get("available") else "absent",
        )
        extend = _cap(
            True, transport == "cli",
            "Tela 跨 Job 媒体桥接（tela_window_plan.extend_plan / runner 尾部重编码）",
            [], None if transport == "cli" else "Tela Extend 仅支持 CLI 任务；serve 不保留跨 Job 媒体桥接参数",
            "interface_only",
        )
        mechanisms = {
            "single_pass": _cap(
                True, True, "Tela single_pass（tela_window_plan，≤单窗帧数上限）",
                [], None, "interface_only"),
            "windowed_long_video": windowed,
            "tela_extend": extend,
            "addguide_chain": _cap(
                False, False, "ComfyUI MiniMaxH3AddGuide",
                [], "Tela 不支持 MiniMaxH3AddGuide；跨 Job 媒体续接请用 tela_extend",
                "absent"),
        }
    else:
        addguide = _cf_addguide_mechanism(graph, workflow_label)
        window = caps.get("window_latent_carry") or {}
        window_available = bool(window.get("available"))
        windowed = _cap(
            window_available,
            window_available and bool(window.get("allowed")),
            "ComfyUI MiniMaxH3ContextWindows 同 Job 窗口化（Runner 自动注入，≥0.44）",
            list(window.get("evidence") or []),
            None if window_available else (
                window.get("reason") or
                "ComfyUI 同 Job 窗口化节点当前不可用；长镜头可拆 Job 并接 addguide_chain"),
            window.get("evidence_level") or ("runner_injects_builtin_node" if window_available else "absent"),
        )
        mechanisms = {
            "single_pass": _cap(
                True, True, "ComfyUI 普通单窗口（≤15 s / Job）", [], None, "interface_only"),
            "windowed_long_video": windowed,
            "tela_extend": _cap(
                False, False, "Tela tela_extend", [],
                "tela_extend 只支持 Tela CLI，不可用于 ComfyUI", "absent"),
            "addguide_chain": addguide,
        }
    return {
        "schema_version": "execution-continuity-mechanisms/v1",
        "engine": engine,
        "transport": transport,
        "workflow": workflow_label,
        "mechanisms": mechanisms,
        "notices": [
            "windowed_long_video / tela_extend / addguide_chain 是三种不同执行机制，不能互相顶替；",
            "三者都不等于跨 Job 同步 AV latent continuation（本包不做 native_av_latent_continuation）。",
        ],
    }


def _cf_addguide_mechanism(graph: dict | None, workflow_label: str | None = None) -> dict:
    """只承认真实接通到输出、且未被旁路的 MiniMaxH3AddGuide 节点。"""
    nodes = _nodes_of(graph or {})
    guides = [n for n in nodes if "MiniMaxH3AddGuide" in str(n.get("class") or "")]
    if not guides:
        return _cap(
            False, False, "ComfyUI MiniMaxH3AddGuide", [],
            f"{workflow_label or '当前工作流'} 没有 MiniMaxH3AddGuide 节点；"
            "当前工作流不支持真正的连续镜头引导，不能执行 addguide_chain",
            "absent")
    active = [n for n in guides if n.get("mode", 0) == 0]
    if not active:
        return _cap(
            False, False, "ComfyUI MiniMaxH3AddGuide",
            [f"节点 {n['id']} 被旁路或禁用" for n in guides],
            "MiniMaxH3AddGuide 节点存在但被旁路，不能执行 addguide_chain",
            "node_present_unwired")
    wired = []
    for node in active:
        reaches, sink = _reaches_output(graph or {}, str(node["id"]), nodes)
        if reaches:
            wired.append((node, sink))
    if not wired:
        return _cap(
            False, False, "ComfyUI MiniMaxH3AddGuide",
            [f"节点 {n['id']} 未接到输出" for n in active],
            "MiniMaxH3AddGuide 节点存在但没有接到生成/输出路径，不能执行 addguide_chain",
            "node_present_unwired")
    evidence = [f"节点 {n['id']}（{n['class']}）→ 输出 {sink}"
                for n, sink in wired]
    return _cap(True, True, "ComfyUI MiniMaxH3AddGuide 视频条件链",
                evidence, None, "wired_in_graph")


def check_request(requested, contract: dict) -> list[dict]:
    """核对工程声明的连续性请求能不能满足。

    规则：**不满足就是错误**，不做静默替代。返回的 notice 里写明
    「要的能力是什么 / 现在缺什么 / 哪些弱能力不能拿来顶替」。
    """
    caps = (contract or {}).get("capabilities") or {}
    notices: list[dict] = []
    for raw in requested or []:
        name = str(raw or "").strip()
        if not name:
            continue
        if name not in CAPABILITY_IDS:
            notices.append({
                "code": "CONTINUITY_CAPABILITY_UNKNOWN",
                "level": "error",
                "capability": None,
                "requested": name,
                "message": f"未知的连续性能力标识 {name!r}；"
                           f"合法标识只有：{'、'.join(CAPABILITY_IDS)}。",
            })
            continue
        cap = caps.get(name) or {}
        if not cap.get("available"):
            forbids = FORBIDDEN_SUBSTITUTES.get(name, ())
            tail = ""
            if forbids:
                tail = ("；不得用 " + " / ".join(forbids)
                        + " 顶替（它们各自只提供 "
                        + " / ".join(CAPABILITY_MEANING[f] for f in forbids) + "）")
            notices.append({
                "code": "CONTINUITY_CAPABILITY_UNAVAILABLE",
                "level": "error",
                "capability": name,
                "requested": name,
                "message": f"请求的连续性能力 {name}（{CAPABILITY_MEANING[name]}）当前不可用："
                           f"{cap.get('reason') or '原因未记录'}{tail}",
            })
            continue
        if not cap.get("allowed"):
            notices.append({
                "code": "CONTINUITY_CAPABILITY_NOT_ALLOWED",
                "level": "error",
                "capability": name,
                "requested": name,
                "message": f"请求的连续性能力 {name}（{CAPABILITY_MEANING[name]}）引擎具备但执行合同不允许："
                           f"{cap.get('reason') or '原因未记录'}",
            })
            continue
        notices.append({
            "code": "CONTINUITY_CAPABILITY_AVAILABLE",
            "level": "info",
            "capability": name,
            "requested": name,
            "message": f"连续性能力 {name}（{CAPABILITY_MEANING[name]}）可用：{cap.get('provider')}",
        })
    return notices


def contract_for_project(project_dir: Path, repo: Path | None = None) -> dict:
    """从工程的 project.json 算出能力合同（构建期与检查期共用）。"""
    pdir = Path(project_dir)
    project = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    engine = str(project.get("engine") or "comfyui")
    wf = project.get("video_workflow") or ""
    graph: dict = {}
    template_inputs: dict | None = None
    label = wf or None
    if wf:
        wf_path = pdir / wf
        if wf_path.is_file():
            try:
                graph = json.loads(wf_path.read_text(encoding="utf-8"))
            except Exception:
                graph = {}
            if engine == "tela":
                node = (graph.get("1") or {}).get("inputs") or {}
                template_inputs = node if isinstance(node, dict) else {}
    policy = pdir / "execution-policy.json"
    transport = json.loads(policy.read_text(encoding="utf-8-sig")).get("tela_transport", "cli") if policy.is_file() else "cli"
    return compute_capabilities(engine, graph=graph, template_inputs=template_inputs,
                                 workflow_label=label, transport=transport)


def summarize(contract: dict) -> str:
    """人读摘要：一行一个能力，标出可用 / 不可用与原因。"""
    lines = [f"连续性能力合同（{contract.get('schema_version')}）· 引擎 {contract.get('engine')}",
             f"工作流：{contract.get('workflow') or '（未指定）'}"]
    for cid in CAPABILITY_IDS:
        cap = (contract.get("capabilities") or {}).get(cid) or {}
        mark = "可用" if cap.get("available") and cap.get("allowed") else (
            "引擎具备/合同不允许" if cap.get("available") else "不可用")
        lines.append(f"  - {cid}（{CAPABILITY_MEANING[cid]}）：{mark}｜{cap.get('provider')}")
        if cap.get("reason"):
            lines.append(f"      原因：{cap['reason']}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成连续性能力合同（continuity-capability/v1）")
    ap.add_argument("--project", help="工程目录（含 project.json）")
    ap.add_argument("--engine", help="只算某个引擎的能力事实（comfyui / tela）")
    ap.add_argument("--workflow", help="配合 --engine：工作流 / 模板 JSON 路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if args.project:
        contract = contract_for_project(Path(args.project))
        requested = []
        pdir = Path(args.project)
        try:
            project = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
        except Exception:
            project = {}
        req = project.get("continuity") or {}
        if isinstance(req, dict):
            requested = req.get("request") or []
        notices = check_request(requested, contract)
        contract["notices"] = notices
    else:
        engine = args.engine or "comfyui"
        graph, inputs, label = {}, None, None
        if args.workflow:
            label = args.workflow
            try:
                doc = json.loads(Path(args.workflow).read_text(encoding="utf-8"))
            except Exception:
                doc = {}
            if engine == "tela":
                node = (doc.get("1") or {}).get("inputs") or {}
                inputs = node if isinstance(node, dict) else {}
            else:
                graph = doc if isinstance(doc, dict) else {}
        contract = compute_capabilities(engine, graph=graph, template_inputs=inputs,
                                        workflow_label=label)

    if args.json:
        print(json.dumps(contract, ensure_ascii=False, indent=2))
    else:
        print(summarize(contract))
        for n in contract.get("notices") or []:
            print(f"  [{n['level']}] {n['code']}: {n['message']}")
    bad = [n for n in contract.get("notices") or [] if n["level"] == "error"]
    return 2 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

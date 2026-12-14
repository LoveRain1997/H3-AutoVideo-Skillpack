#!/usr/bin/env python3
"""H3 AutoVideo 生成前合同 lint（零依赖）。

用法：
  python contract_lint.py --project <工程根>
  python contract_lint.py --self-test

它只做确定性检查，不判断创作质量。每条 ERROR 都带修复动作。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

FACE_LOCK_MARKERS = ("identity is the photograph", "identity — locked", "identity - locked")
OVERRIDE_TAG = "USER-OVERRIDE"
BANNED_FACE_TOKENS = ("pale skin", "red lips", "almond eyes", "slender neck",
                      "tight coiled updo", "delicate features", "porcelain skin")
DELEGATION_MARKERS = ("exactly as photographed", "exactly the place photographed")

NONE_WORDS = ("NONE", "N/A", "无", "没有")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _probe_aspect(path: Path) -> float | None:
    if not path.is_file():
        return None
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        if r.returncode != 0:
            return None
        w, h = [float(x) for x in r.stdout.strip().split(",")[:2]]
        return w / h if h else None
    except Exception:
        return None


def _target_aspect(project: dict) -> float | None:
    out = project.get("output") or {}
    ar = str(out.get("aspect_ratio") or "").strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)", ar)
    if m:
        return float(m.group(1)) / float(m.group(2))
    return None


def _audio_name(graph: dict, ref) -> str | None:
    if not isinstance(ref, list) or not ref:
        return None
    node = graph.get(str(ref[0]))
    if not isinstance(node, dict):
        return None
    if node.get("class_type") == "LoadAudio":
        return str((node.get("inputs") or {}).get("audio") or "")
    return None


def _audio_refs(graph: dict) -> dict[str, str | None]:
    out = {}
    for nid, node in graph.items():
        if not isinstance(node, dict):
            continue
        if node.get("class_type") in ("CreateVideo", "VHS_VideoCombine"):
            ref = (node.get("inputs") or {}).get("audio")
            out[str(nid)] = _audio_name(graph, ref)
    return out


def _h3_nodes(graph: dict) -> list[tuple[str, dict]]:
    return [(str(nid), node) for nid, node in graph.items()
            if isinstance(node, dict)
            and node.get("class_type") == "MiniMaxH3ReferenceToVideo"]


def _prompt_digest(prompts_dir: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(prompts_dir.glob("seg*.md")):
        h.update(f.relative_to(prompts_dir.parent).as_posix().encode() + b"\0")
        h.update(f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def _audit_digest(audit: Path) -> str | None:
    if not audit.is_file():
        return None
    m = re.search(r"审计对象 SHA256：\s*([0-9a-f]{64})", audit.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def check_ref_map(ref_map: dict | None, scene_ids: list[str]) -> list[str]:
    errs: list[str] = []
    if not ref_map:
        return ["缺少 task/reference-map.json；无法核对逐段参考权责。补齐 references/assets/per_segment。"]
    per = ref_map.get("per_segment") or {}
    for sid in scene_ids:
        if sid not in per:
            errs.append(
                f"段 {sid}: task/reference-map.json 的 per_segment 没有该段。"
                "默认继承会把上一段参考带进来；显式写 inherit_from: null 或指定来源段。"
            )
            continue
        decl = per[sid]
        if not isinstance(decl, dict) or "inherit_from" not in decl:
            errs.append(
                f"段 {sid}: per_segment 未显式声明 inherit_from。"
                "写 inherit_from: null（独立）或上一段 id（有意继承）。"
            )
    return errs


def check_first_frame(scene: dict, root: Path, target: float | None) -> list[str]:
    errs: list[str] = []
    sid = str(scene.get("id"))
    refs = [str(x) for x in (scene.get("ref_files") or [])]
    if not refs:
        return [f"段 {sid}: ref_files 为空；至少要有首帧/身份参考。"]
    for rel in refs:
        p = Path(rel)
        p = p if p.is_absolute() else root / p
        if not p.is_file():
            errs.append(f"段 {sid}: 参考文件不存在：{rel}")
    if target:
        first = Path(refs[0])
        first = first if first.is_absolute() else root / first
        actual = _probe_aspect(first)
        if actual and abs(actual - target) > 0.03:
            errs.append(
                f"段 {sid}: 首帧参考画幅 {actual:.3f} 与输出 {target:.3f} 不一致。"
                "16:9 源图不得硬裁成 9:16 后直接当首帧；先做同画幅首帧或扩图。"
            )
    return errs


def check_lip_sync(prompts: list[Path]) -> list[str]:
    errs: list[str] = []
    cues: list[tuple[str, str]] = []
    for p in prompts:
        text = p.read_text(encoding="utf-8")
        upper = text.upper()
        if "VOCAL AND LIP PERFORMANCE:" in text:
            # 音轨直驱（默认）：音频被锁死，嘴跟着真音节走，不再需要高潮窗口
            continue
        has_generic = "SELECTIVE LIP-SYNC AND VOCAL PERFORMANCE:" in text
        has_mouth_lock = ("MOUTH LOCK —" in text or "MOUTH LOCK:" in text
                          or "NO LIP-SYNC IN THIS SEGMENT" in upper)
        if not (has_generic or has_mouth_lock):
            errs.append(
                f"{p.name}: 缺少口型声明。"
                "NONE 段写 MOUTH LOCK / NO LIP-SYNC；CLIMAX 段写 SELECTIVE LIP-SYNC AND VOCAL PERFORMANCE。"
            )
        m = re.search(r"Selected climax lyric:\s*(.+)", text)
        if not m:
            errs.append(f"{p.name}: 缺少 Selected climax lyric（NONE 或具体高潮句）。")
            continue
        value = m.group(1).strip().strip('"').strip()
        is_none = (not value) or any(value.upper().startswith(w) for w in NONE_WORDS)
        if has_mouth_lock and not is_none:
            errs.append(
                f"{p.name}: 同时写了 MOUTH LOCK 和具体高潮句，口型策略矛盾。"
                "NONE 段写 NONE；只有 CLIMAX 段保留具体 lyric。"
            )
        if not is_none:
            cues.append((p.name, value))
    if len(cues) > 1:
        errs.append(
            "全片出现多个对口型高潮窗口："
            + "；".join(f"{n}={v[:40]}" for n, v in cues)
            + "。一段视频最多一个主窗口；其余段写 Selected climax lyric: NONE。"
        )
    return errs


def check_audio_graph(graph: dict) -> list[str]:
    errs: list[str] = []
    h3 = _h3_nodes(graph)
    if not h3:
        return ["workflow.api.json 中没有 MiniMaxH3ReferenceToVideo；无法核对音频参考。"]
    mux = _audio_refs(graph)
    mux_names = {v for v in mux.values() if v}
    if not mux_names:
        errs.append("workflow.api.json 中 CreateVideo/VHS_VideoCombine 没有可解析的 audio 输入；无法确认成片音轨。")

    drive = [(str(nid), node) for nid, node in graph.items()
             if isinstance(node, dict) and node.get("class_type") == "VRGDG_MiniMaxH3AudioDrive"]

    if drive:
        # 驱动模式：音频 latent 被锁死为源音频，成片音轨原样透传，
        # ref_audio 与成片同为一条轨道是设计使然，不是口型失控的原因。
        for nid, node in drive:
            src = _audio_name(graph, (node.get("inputs") or {}).get("source_audio"))
            if not src:
                errs.append(
                    f"驱动节点 {nid}: source_audio 没有接到可解析的 LoadAudio；驱动模式必须给出真实音轨。"
                )
                continue
            if mux_names and src not in mux_names:
                errs.append(
                    f"驱动节点 {nid}: source_audio={src} 与成片音轨 {sorted(mux_names)} 不是同一条。"
                    "驱动模式要求锁进 latent 的音频与最终 mux 的音频完全一致。"
                )
            for h3id, h3node in h3:
                ref = _audio_name(graph, (h3node.get("inputs") or {}).get("ref_audios.ref_audio_0"))
                if ref and ref != src:
                    errs.append(
                        f"H3 节点 {h3id}: ref_audio_0={ref} 与驱动源 {src} 不一致。"
                        "驱动模式下参考音频必须是同一条真实音轨，否则画面节奏会与锁死的音轨脱节。"
                    )
        return errs

    for nid, node in h3:
        ref = (node.get("inputs") or {}).get("ref_audios.ref_audio_0")
        name = _audio_name(graph, ref)
        if not name:
            errs.append(
                f"H3 节点 {nid}: ref_audios.ref_audio_0 没有接到可解析的 LoadAudio。"
                "非高潮段接 no_vocals 伴奏；高潮段接人声；或接驱动节点锁死音轨。"
            )
            continue
        if name in mux_names and "no_vocals" not in name.lower():
            errs.append(
                f"H3 节点 {nid}: ref_audio={name} 与成片音轨是同一个带人声文件，且没有音频驱动节点。"
                "这会让模型自行重绘音频并按人声做口型；"
                "要么加 VRGDG_MiniMaxH3AudioDrive 锁住音轨，要么非高潮段接 no_vocals。"
            )
    return errs


def check_chains(root: Path) -> list[str]:
    path = root / "task" / "segment-chains.json"
    if not path.is_file():
        return []
    data = _load(path)
    if not isinstance(data, dict):
        return ["task/segment-chains.json 必须是 {段id: [链id...]} 的对象。"]
    seen: dict[str, list[str]] = {}
    for sid, chains in data.items():
        if not isinstance(chains, list):
            continue
        for c in chains:
            seen.setdefault(str(c), []).append(str(sid))
    dup = {c: sids for c, sids in seen.items() if len(sids) > 1}
    if dup:
        detail = "；".join(f"{c} 出现在 {','.join(sids)}" for c, sids in list(dup.items())[:8])
        return [
            f"动作链跨段重复：{detail}。"
            "同一链不能在多个段重复充数；换链或把该链拆成不同舞句。"
        ]
    return []


def check_digest(root: Path) -> list[str]:
    prompts = root / "prompts"
    audit = root / "task" / "prompt-audit.md"
    if not prompts.is_dir():
        return [f"缺少 prompts 目录：{prompts}"]
    expected = _audit_digest(audit)
    if not expected:
        return ["task/prompt-audit.md 缺少“审计对象 SHA256”回执；改完提示词必须重算 digest 再 build。"]
    actual = _prompt_digest(prompts)
    if expected != actual:
        return [
            "提示词 digest 与 task/prompt-audit.md 不一致："
            f"audit={expected[:12]}… actual={actual[:12]}…。"
            "重跑 task/build_prompt_sidecars.py 并更新审计回执后再 build。"
        ]
    return []


def check_picture_slots(prompts: list[Path], root: Path) -> list[str]:
    """提示词声明的 <Picture N> 数量必须等于工作流实际接的参考图槽位数量。"""
    errs: list[str] = []
    wf = root / "workflow.api.json"
    slots = 0
    if wf.is_file():
        graph = _load(wf)
        for node in graph.values():
            if not isinstance(node, dict):
                continue
            for key in (node.get("inputs") or {}):
                if str(key).startswith("ref_images.ref_image_"):
                    slots += 1
    if not slots:
        return errs
    for p in prompts:
        text = p.read_text(encoding="utf-8")
        declared = {int(m) for m in re.findall(r"<Picture (\d+)>", text)}
        if len(declared) < slots:
            errs.append(
                f"{p.name}: 工作流接了 {slots} 张参考图，正文只声明了 {sorted(declared)}。"
                "未声明的图会被模型当成无来源素材；补齐 <Picture N> 及其权责，或删掉多余槽位。"
            )
    return errs


def check_appearance(root: Path, prompts: list[Path]) -> list[str]:
    """只在 style-locked 下调用：外观要么整段照图，要么把合同条目逐条点名。

    背景：逐项枚举外观会被当成完整规格，漏项被删（红点就是这么丢的）。
    所以一旦正文开始用文字描述外观（命中 banned token），就必须把 must_keep 全部写上；
    style-guided / free 不要求这条——那时外观由 STYLE 基线承载，不是逐条对表。
    """
    contract = root / "task" / "appearance-contract.json"
    if not contract.is_file():
        return []
    data = _load(contract)
    must = [str(x) for x in (data.get("must_keep") or [])]
    errs: list[str] = []
    for p in prompts:
        low = p.read_text(encoding="utf-8").lower()
        delegates = (DELEGATION_MARKERS[0] in low and DELEGATION_MARKERS[1] in low)
        enumerates = any(tok in low for tok in BANNED_FACE_TOKENS)
        if delegates and not enumerates:
            continue
        for item in must:
            if item.lower() not in low:
                errs.append(
                    f"{p.name}: 严格模式（style-locked）的外观合同要求保留「{item}」，正文没有点名。"
                    "一旦逐项枚举外观，没写的特征会被当成不存在删掉；"
                    "要么把外观整段写成 STYLE 基线照图（推荐），"
                    "要么把这条锚点原样写进 subject_definitions 与 reference_authority。"
                )
    return errs


def check_face_lock(prompts: list[Path]) -> list[str]:
    """脸是身份，不是风格：任何授权模式下都不许被文字重绘，除非用户覆写。"""
    errs: list[str] = []
    for p in prompts:
        text = p.read_text(encoding="utf-8")
        low = text.lower()
        if not any(m in low for m in FACE_LOCK_MARKERS):
            errs.append(
                f"{p.name}: 缺少身份锁条款（`IDENTITY IS THE PHOTOGRAPH` 或 `IDENTITY — LOCKED`）。"
                "图可以是默认风格，但脸不是风格：脸必须声明只认参考图，不由文字重建；否则模型会重新画一张脸。"
            )
        for tok in BANNED_FACE_TOKENS:
            if tok not in low:
                continue
            if OVERRIDE_TAG.lower() in low:
                # 用户显式要求改外观：允许，但必须写明是谁要求的，便于后来人分辨"改"与"漏"
                continue
            errs.append(
                f"{p.name}: 正文出现「{tok}」，这是拿文字改外观，但没有用户覆写标记。"
                "默认只写表演、运镜、物理，外观与场景一律指认参考图；"
                f"只有用户明确要求改某项时才写 '{OVERRIDE_TAG} — user requested: …' 区块。"
            )
    return errs


BAN_BLOCK_MARKER = "WHAT MUST NOT BE INVENTED"
INVARIANT_MARKER = "WHAT IS ALREADY IN THE FRAME"
FRAME_MARKER = "THE FRAME KEEPS ITS LOOK"
FRAME_DECLARATIONS = (FRAME_MARKER, INVARIANT_MARKER, BAN_BLOCK_MARKER)
# 正文里出现这些名词，等于用文字给画面加了图里没有的东西。
# 分桶只为把修法说清楚：动作里该写"她做了什么"，不该写"画面里多了什么"。
INVENTION_TOKENS: dict[str, tuple[str, ...]] = {
    "换装（非用户覆写）": ("mini dress", "sweater", "t-shirt", "tee shirt", "hoodie", "jeans",
                    "denim", "wide pants", "wide-leg pants", "crop top", "blazer",
                    "sneakers", "sandal", "sundress"),
    "凭空道具": ("toy", "umbrella", "letter", "phone", "a mirror", "a cup", "sword", "cushion"),
    "凭空场景": ("lantern-lit", "led wall", "neon", "studio backdrop", "palace court", "temple hall"),
    "凭空多人": ("crowd", "audience", "the stands", "backup dancer", "formation", "one member"),
    "凭空特效": ("sparkle", "particle", "bokeh", "lens flare", "glow", "mist", "smoke", "film burn"),
    "重新打光": ("warm lamp light", "relight", "studio light", "key light"),
    "手持/自拍/切机": ("handheld selfie", "selfie framing", "handheld medium shot", "tv framing",
                "after the cut", "cut to", "hard cut", "match cut"),
    "遮脸动作": ("palm-covered", "covering her face", "covering her eyes", "covering her mouth"),
}
INVENTION_FIX = ("改写成表演：删掉这个名词，只写她此刻在做什么；外观、场景、道具、人数、光线"
                 "全部交给 <Picture 1>，需要画面里新增东西时必须先拿到 USER-OVERRIDE。")


def _positive_sentences(text: str) -> list[str]:
    """只取"肯定句"正文：跳过禁造清单和一切带否定的句子，否则负面词表会自己触发自己。"""
    kept: list[str] = []
    skipping = False
    for ln in text.split("\n"):
        if ln.strip().upper().startswith((BAN_BLOCK_MARKER, INVARIANT_MARKER)):
            skipping = True
            continue
        if skipping:
            # 清单通常是一段：空行、时间码动作行、或下一个块标题都算结束。
            if not ln.strip() or re.match(r"^\s*\d", ln) or ln.rstrip().endswith(":"):
                skipping = False
            else:
                continue
        kept.append(ln)
    out: list[str] = []
    for sentence in re.split(r"[.;\n]", "\n".join(kept)):
        if not sentence.strip():
            continue
        if re.search(r"\b(no|not|never|without)\b|non-", sentence.lower()):
            continue
        out.append(sentence)
    return out


def _style_contract(root: Path) -> tuple[str, dict]:
    """授权模式只有一处主人：task/style-contract.json。

    缺省按 style-guided：参考图是默认风格，不是白名单；严格要显式声明 locked，
    用户放权（free_play 或 mode=free）时门禁退场。
    """
    p = root / "task" / "style-contract.json"
    if not p.is_file():
        return "style-guided", {}
    doc = _load(p)
    mode = str(doc.get("mode") or "style-guided").strip().lower()
    if mode not in ("style-locked", "style-guided", "free"):
        mode = "style-guided"
    if doc.get("free_play") is True:
        mode = "free"
    return mode, doc


IDENTITY_BUCKETS = ("换装（非用户覆写）", "遮脸动作")


def _scan_invention(p: Path, buckets: tuple[str, ...] | None = None, allow_costume: bool = False) -> list[str]:
    hits: list[str] = []
    for sentence in _positive_sentences(p.read_text(encoding="utf-8")):
        low = sentence.lower()
        for bucket, tokens in INVENTION_TOKENS.items():
            if buckets is not None and bucket not in buckets:
                continue
            if allow_costume and bucket.startswith("换装"):
                continue
            found = next((t for t in tokens if t in low), None)
            if found:
                hits.append(f"{p.name}: {bucket} — 正文明写「{found}」：…{sentence.strip()[:90]}… "
                            f"{INVENTION_FIX}")
                break
    return hits


def check_invention(prompts: list[Path], mode: str = "style-guided") -> list[str]:
    """只拦"改身份"和"超出授权"的部分；风格内的自然延伸不拦。

    style-guided（默认）：换装/改发型/遮脸 → ERROR；道具/人群/特效/补光/持机/切机 → WARN。
    style-locked：上面全部 ERROR。
    free：用户允许自由发挥，一条都不拦。
    带 `USER-OVERRIDE — user requested: …` 的段落，换装一项豁免（那是用户自己要的）。
    """
    if mode == "free":
        return []
    errs: list[str] = []
    for p in prompts:
        low = p.read_text(encoding="utf-8").lower()
        allow_costume = OVERRIDE_TAG.lower() in low
        if mode == "style-locked":
            if not all(m in low for m in DELEGATION_MARKERS):
                continue
            errs += _scan_invention(p, None, allow_costume)
        else:
            errs += _scan_invention(p, IDENTITY_BUCKETS, allow_costume)
    return errs


def check_ban_block(prompts: list[Path]) -> list[str]:
    """委托式段落必须声明"画面里已经有什么、不许动"。

    两种合法形态：`WHAT IS ALREADY IN THE FRAME`（一句不变量，推荐）或
    `WHAT MUST NOT BE INVENTED`（名词清单，对照组）。选哪种交给成片试验，不在这里判。
    """
    errs: list[str] = []
    for p in prompts:
        low = p.read_text(encoding="utf-8").lower()
        if not all(m in low for m in DELEGATION_MARKERS):
            continue
        if any(m.lower() in low for m in FRAME_DECLARATIONS):
            continue
        errs.append(f"{p.name}: 严格模式（style-locked）下段落没声明画面不变量。"
                    f"加一句 {FRAME_MARKER}: 之后的正文，写明石面/栏杆/调色/光向照图，"
                    "天气与衣料可以在里面动，脸和服装不动。"
                    "如果这段本来就该允许风格内延伸，把 task/style-contract.json 改成 style-guided，而不是硬加一条禁令。")
    return errs


def scan_invention_warnings(prompts: list[Path], mode: str = "style-guided") -> list[str]:
    """不拦停，但把"可能只是想加风格、写成加了东西"的地方列出来。free 模式一律不报。"""
    if mode == "free":
        return []
    warns: list[str] = []
    for p in prompts:
        if mode == "style-locked":
            low = p.read_text(encoding="utf-8").lower()
            if all(m in low for m in DELEGATION_MARKERS):
                continue
            hits = _scan_invention(p)
            if hits:
                warns.append(f"{p.name}: 旧式枚举段落，含 {len(hits)} 处画面新增名词（不拦停）。"
                             "新段落请写成 STYLE 基线 + 身份锁定。")
        else:
            hits = _scan_invention(p, tuple(b for b in INVENTION_TOKENS if b not in IDENTITY_BUCKETS))
            if hits:
                warns.append(f"{p.name}: style-guided 下出现 {len(hits)} 处道具/特效/人群类名词。"
                             "这不算违规——确认它们是风格内的自然延伸即可，别写成「新增道具」。")
    return warns


def _class_types(graph: dict) -> set[str]:
    return {str(n.get("class_type")) for n in graph.values() if isinstance(n, dict)}


def _ref_slots(graph: dict) -> int:
    n = 0
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        n += sum(1 for k in (node.get("inputs") or {})
                 if str(k).startswith("ref_images.ref_image_"))
    return n


def _skillpack_root() -> Path | None:
    marker = Path(__file__).resolve().parent / "SKILLPACK_ROOT"
    if not marker.is_file():
        return None
    p = Path(marker.read_text(encoding="utf-8").strip())
    return p if p.is_dir() else None


def _catalog_profiles() -> dict[str, dict]:
    """模型目录只有一个来源：只读仓库的 references/model-profiles/catalog.json。"""
    root = _skillpack_root()
    if not root:
        return {}
    cat = root / "references" / "model-profiles" / "catalog.json"
    if not cat.is_file():
        return {}
    return {p["id"]: p for p in _load(cat).get("profiles", [])}


def check_model_plan_graph(root: Path, graph: dict | None) -> list[str]:
    """task/model-plan.json 声明的模型路线，必须与工作流图对得上。

    路线可不可跑、硬需求满不满足由 tools/model_plan.py check 负责，这里不重复；
    这里只查图级矛盾：声明 DWD 却拿到一张 Ref2VA 图，声明 Ref2VA 却没有参考槽。
    """
    plan_path = root / "task" / "model-plan.json"
    if not plan_path.is_file():
        return []
    if graph is None:
        return ["存在 task/model-plan.json，但缺少可解析的 workflow.api.json；无法核对声明的路线与工作流图。"]
    plan = _load(plan_path)
    pid = str((plan.get("project_default") or {}).get("profile_id") or "")
    if not pid:
        return ["task/model-plan.json 的 project_default 缺 profile_id；"
                "跑 python tools/model_plan.py check --plan task/model-plan.json --engine <引擎>。"]
    profile = _catalog_profiles().get(pid)
    if not profile:
        return [f"model-plan 的 profile_id={pid} 不在仓库 references/model-profiles/catalog.json 中；"
                "先登记 profile 再引用。"]
    classes = _class_types(graph)
    errs: list[str] = []
    if str(profile.get("decoder") or "") == "dwd" and not ({"pi-Flow Scheduler", "DWD Decode"} & classes):
        errs.append(
            f"model-plan 声明 {pid}（DWD 解码），但 workflow.api.json 没有 pi-Flow Scheduler / DWD Decode。"
            "Ref2VA 图不能只换 checkpoint 冒充 pi-H3；换真实 piFlow 图，"
            "或把 profile 改成 Ref2VA 路线后重跑 model_plan check。"
        )
    if str(profile.get("base_mode") or "") == "Ref2VA" and _ref_slots(graph) < 1:
        errs.append(
            f"model-plan 声明 {pid}（Ref2VA 多参考），但工作流没有 ref_images.ref_image_* 槽位。"
            "换成带参考槽的 Ref2VA 图，或改用 FL2VA profile。"
        )
    return errs


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_install_sync(live_root: Path, repo_root: Path) -> list[str]:
    """安装态 skill 必须是仓库同名文件的副本；否则 AI 读到的是旧规则。"""
    repo_skills = repo_root / "skills"
    if not live_root.is_dir() or not repo_skills.is_dir():
        return []
    stale = [d.name for d in sorted(live_root.iterdir())
             if (d / "SKILL.md").is_file()
             and (repo_skills / d.name / "SKILL.md").is_file()
             and _sha(d / "SKILL.md") != _sha(repo_skills / d.name / "SKILL.md")]
    if not stale:
        return []
    return ["安装态 skill 与仓库不一致：" + "、".join(stale[:8])
            + (f" 等 {len(stale)} 个" if len(stale) > 8 else "")
            + f"。AI 会读到旧规则；把仓库版复制到 {live_root}\\<skill>\\SKILL.md 后重跑。"]


def check_project(root: Path) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。mode 由 task/style-contract.json 单点决定。"""
    errs: list[str] = []
    warns: list[str] = []
    mode, _style = _style_contract(root)
    pj = root / "project.json"
    if not pj.is_file():
        return [f"缺少 project.json：{pj}"], warns
    project = _load(pj)
    scenes = project.get("scenes") or []
    scene_ids = [str(s.get("id")) for s in scenes]
    ref_map_path = root / "task" / "reference-map.json"
    ref_map = _load(ref_map_path) if ref_map_path.is_file() else None
    errs += check_ref_map(ref_map, scene_ids)
    target = _target_aspect(project)
    for sc in scenes:
        errs += check_first_frame(sc, root, target)
    prompts = sorted((root / "prompts").glob("seg*.md")) if (root / "prompts").is_dir() else []
    if not prompts:
        errs.append("prompts/ 下没有 seg*.md。")
    else:
        errs += check_lip_sync(prompts)
        errs += check_picture_slots(prompts, root)
        if mode == "style-locked":
            # 严格模式才要求"外观整段委托或全点名""正文列清单"；guided/free 不适用
            errs += check_appearance(root, prompts)
            errs += check_ban_block(prompts)
        if mode != "free":
            # 脸是身份不是风格：任何模式下都不许被文字重绘，除非用户覆写
            errs += check_face_lock(prompts)
        errs += check_invention(prompts, mode)
        warns += scan_invention_warnings(prompts, mode)
    wf = root / "workflow.api.json"
    graph = None
    if not wf.is_file():
        errs.append(f"缺少 workflow.api.json：{wf}")
    else:
        graph = _load(wf)
        errs += check_audio_graph(graph)
    errs += check_model_plan_graph(root, graph)
    errs += check_chains(root)
    errs += check_digest(root)
    return errs, warns


def self_test() -> int:
    failures: list[str] = []
    if not check_ref_map({"per_segment": {"S01": {}}}, ["S01"]):
        failures.append("ref-map 缺 inherit_from 未被拦下")
    if not check_lip_sync([
        _write_temp("seg01.md", "SELECTIVE LIP-SYNC AND VOCAL PERFORMANCE:\nSelected climax lyric: NONE\n"),
        _write_temp("seg11.md", "SELECTIVE LIP-SYNC AND VOCAL PERFORMANCE:\nSelected climax lyric: \"line A\"\n"),
        _write_temp("seg12.md", "SELECTIVE LIP-SYNC AND VOCAL PERFORMANCE:\nSelected climax lyric: \"line B\"\n"),
    ]):
        failures.append("两个高潮窗口未被拦下")
    if check_lip_sync([
        _write_temp("seg01.md", "MOUTH LOCK — NO LIP-SYNC IN THIS SEGMENT\nSelected climax lyric: NONE in this segment.\n"),
    ]):
        failures.append("合法的 MOUTH LOCK + NONE 被误杀")
    graph = {
        "136": {"class_type": "MiniMaxH3ReferenceToVideo",
                "inputs": {"ref_audios.ref_audio_0": ["155", 0]}},
        "155": {"class_type": "LoadAudio", "inputs": {"audio": "S01.mp3"}},
        "130": {"class_type": "CreateVideo", "inputs": {"audio": ["155", 0]}},
        "229": {"class_type": "VHS_VideoCombine", "inputs": {"audio": ["155", 0]}},
    }
    if not check_audio_graph(graph):
        failures.append("ref_audio 与成片同为人声未被拦下")
    if not check_face_lock([_write_temp("seg05.md", "<Subject 1>: pale skin, red lips, almond eyes.\n")]):
        failures.append("文字重绘脸部未被拦下")
    if check_face_lock([_write_temp("seg05.md", "IDENTITY IS THE PHOTOGRAPH, NOT THE TEXT: copy the face exactly.\n")]):
        failures.append("合法的脸锁条款被误杀")
    override = _write_temp("seg05.md", "IDENTITY IS THE PHOTOGRAPH, NOT THE TEXT.\nUSER-OVERRIDE — user requested: 把发色改成银白。silver hair.\n")
    if check_face_lock([override]):
        failures.append("带用户覆写标记的外观修改被误杀")
    drive_ok = {
        "136": {"class_type": "MiniMaxH3ReferenceToVideo",
                "inputs": {"ref_audios.ref_audio_0": ["155", 0]}},
        "250": {"class_type": "VRGDG_MiniMaxH3AudioDrive",
                "inputs": {"av_latent": ["136", 1], "source_audio": ["155", 0], "audio_vae": ["120", 0]}},
        "155": {"class_type": "LoadAudio", "inputs": {"audio": "S02.mp3"}},
        "130": {"class_type": "CreateVideo", "inputs": {"audio": ["155", 0]}},
        "229": {"class_type": "VHS_VideoCombine", "inputs": {"audio": ["155", 0]}},
    }
    if check_audio_graph(drive_ok):
        failures.append("合法的直驱接线被误杀")
    drive_bad = dict(drive_ok)
    drive_bad["250"] = {"class_type": "VRGDG_MiniMaxH3AudioDrive",
                        "inputs": {"av_latent": ["136", 1], "source_audio": ["156", 0], "audio_vae": ["120", 0]}}
    drive_bad["156"] = {"class_type": "LoadAudio", "inputs": {"audio": "S02_silence.wav"}}
    if not check_audio_graph(drive_bad):
        failures.append("直驱源音频与成片音轨不一致未被拦下")
    chain_root = Path(tempfile.mkdtemp(prefix="h3chain_"))
    (chain_root / "task").mkdir()
    (chain_root / "task" / "segment-chains.json").write_text(
        '{"S01":["A1","B4"],"S02":["A1","C7"]}', encoding="utf-8")
    if not check_chains(chain_root):
        failures.append("动作链跨段重复未被拦下")

    plan_root = Path(tempfile.mkdtemp(prefix="h3plan_"))
    (plan_root / "task").mkdir()
    (plan_root / "task" / "model-plan.json").write_text(
        '{"schema":"model-plan/v1","engine":"comfyui",'
        '"project_default":{"profile_id":"pih3-1.5-dwd-4step","reason":"test"}}',
        encoding="utf-8")
    ref2va_graph = {
        "136": {"class_type": "MiniMaxH3ReferenceToVideo",
                "inputs": {"ref_images.ref_image_0": ["137", 0],
                           "ref_images.ref_image_1": ["139", 0]}},
        "250": {"class_type": "VRGDG_MiniMaxH3AudioDrive", "inputs": {}},
    }
    route_err = " ".join(check_model_plan_graph(plan_root, ref2va_graph))
    if "pi-Flow" not in route_err:
        failures.append("声明 DWD 路线、图却是 Ref2VA 图，未被拦下")
    (plan_root / "task" / "model-plan.json").write_text(
        '{"schema":"model-plan/v1","engine":"comfyui",'
        '"project_default":{"profile_id":"h3-ref2va-int8","reason":"test"}}',
        encoding="utf-8")
    if check_model_plan_graph(plan_root, ref2va_graph):
        failures.append("声明 Ref2VA、图也带参考槽时被误杀")
    if not check_model_plan_graph(plan_root, {"136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}}}):
        failures.append("声明 Ref2VA、图却没有参考槽，未被拦下")
    (plan_root / "task" / "model-plan.json").write_text(
        '{"schema":"model-plan/v1","project_default":{"profile_id":"no-such-profile"}}',
        encoding="utf-8")
    if "不在仓库" not in " ".join(check_model_plan_graph(plan_root, ref2va_graph)):
        failures.append("model-plan 引用不存在的 profile，未被拦下")

    live = Path(tempfile.mkdtemp(prefix="h3live_"))
    repo = Path(tempfile.mkdtemp(prefix="h3repo_"))
    for d in (live / "cam", repo / "skills" / "cam"):
        d.mkdir(parents=True)
    (live / "cam" / "SKILL.md").write_text("old rules\n", encoding="utf-8")
    (repo / "skills" / "cam" / "SKILL.md").write_text("new rules\n", encoding="utf-8")
    if not check_install_sync(live, repo):
        failures.append("安装态 skill 比仓库旧，未被拦下")
    (live / "cam" / "SKILL.md").write_text("new rules\n", encoding="utf-8")
    if check_install_sync(live, repo):
        failures.append("安装态与仓库一致时被误杀")

    app_root = Path(tempfile.mkdtemp(prefix="h3app_"))
    (app_root / "task").mkdir()
    (app_root / "task" / "appearance-contract.json").write_text(
        '{"must_keep":["red huadian dot","opaque patterned white stockings"]}', encoding="utf-8")
    delegated = _write_temp(
        "seg05.md",
        "IDENTITY IS THE PHOTOGRAPH, NOT THE TEXT.\n"
        "COSTUME AND BODY: exactly as photographed in <Picture 1>.\n"
        "WORLD: exactly the place photographed in <Picture 1>.\n")
    if check_appearance(app_root, [delegated]):
        failures.append("整段委托给图的写法被误杀")
    enumerated = _write_temp("seg06.md", "IDENTITY IS THE PHOTOGRAPH. pale skin, red lips.\n")
    if not check_appearance(app_root, [enumerated]):
        failures.append("枚举外观却漏掉合同条目，未被拦下")

    # 真实事故：S07 写出了白色迷你裙、S08 写了手持自拍+暖灯补光、S13 写了毛衣粉裤。
    delegated_head = ("IDENTITY IS THE PHOTOGRAPH, NOT THE TEXT.\n"
                      "COSTUME AND BODY: exactly as photographed in <Picture 1>.\n"
                      "WORLD: exactly the place photographed in <Picture 1>.\n")
    ban = "WHAT MUST NOT BE INVENTED:\nNo added props — no toy, fan, lantern, letter, phone.\n"
    if not check_invention([_write_temp("seg07.md", delegated_head + ban
                                        + "8.98-11.02s: micro-activity gesture chain in a slouchy white mini dress.\n")],
                           "style-locked"):
        failures.append("严格模式下 S07「白色迷你裙」这类换装未被拦下")
    s08_line = "9.31-11.19s: paw curls, intimate handheld selfie framing with warm lamp light.\n"
    if not check_invention([_write_temp("seg08.md", delegated_head + ban + s08_line)], "style-locked"):
        failures.append("严格模式下 S08 手持自拍/暖灯补光未被拦下")
    if check_invention([_write_temp("seg08.md", s08_line)], "style-guided"):
        failures.append("guided 模式下把手持/暖光当硬错误，等于替导演做风格决定")
    if not check_invention([_write_temp("seg13.md", delegated_head + ban
                                        + "9.31-10.72s: standing in a white off-shoulder sweater and pink wide pants.\n")],
                           "style-locked"):
        failures.append("严格模式下 S13 毛衣+粉裤换装未被拦下")
    if check_invention([_write_temp("seg05.md", delegated_head + ban
                                    + "8.77-10.21s: she sweeps one hand past her temple and sits back on one palm.\n")],
                       "style-locked"):
        failures.append("合法的委托式表演被误杀")
    if not check_ban_block([_write_temp("seg05.md", delegated_head
                                        + "8.77-10.21s: she sweeps one hand past her temple.\n")]):
        failures.append("严格模式下段落缺画面不变量声明，未被拦下")
    if check_ban_block([_write_temp("seg05.md", delegated_head
                                    + "THE FRAME KEEPS ITS LOOK:\nstone, palette and light as photographed.\n"
                                    + "8.77-10.21s: she sweeps one hand past her temple.\n")]):
        failures.append("带了 THE FRAME KEEPS ITS LOOK 的段落被误杀")

    # 授权模式：图片只是默认风格。风格内的自然延伸不许拦，换装/遮脸仍要拦，free 一律放行。
    style_sentence = _write_temp("seg09.md", "6.06-7.36s: sweeping her arm across the frame with snow "
                                            "drifting thicker through the sleeve and the sleeve edge catching light.\n")
    if check_invention([style_sentence], "style-guided"):
        failures.append("style-guided 下风格内的雪/光延伸被误杀")
    costume = _write_temp("seg07.md", "8.98-11.02s: micro-activity gesture chain in a slouchy white mini dress.\n")
    if not check_invention([costume], "style-guided"):
        failures.append("style-guided 下换装仍应拦下，未拦")
    if not check_invention([_write_temp("seg07.md", delegated_head + costume.read_text(encoding="utf-8"))],
                          "style-locked"):
        failures.append("style-locked 下换装未被拦下")
    if check_invention([costume], "free"):
        failures.append("free 模式下仍然限制创作")

    # 用户自己要的换装：带 USER-OVERRIDE 时，换装一项必须放行。
    overridden = _write_temp("seg12.md",
                             "USER-OVERRIDE — user requested: white safety shorts under the skirt.\n"
                             "9.31-10.72s: micro-activity gesture chain in a slouchy white mini dress.\n")
    if check_invention([overridden], "style-guided"):
        failures.append("带 USER-OVERRIDE 的换装被误杀")
    # 只写了风格基线、什么都没加的段落，必须干净。
    style_only = _write_temp("seg10.md",
                             "STYLE — DEFAULT LOOK, taken from <Picture 1>, not a whitelist: blue moonlight, "
                             "wet stone, gauze and silver.\n"
                             "THE FRAME KEEPS ITS LOOK:\nstone, palette and light as photographed.\n"
                             "9.81-11.44s: crossing the wrists overhead and blooming both arms down and open wide.\n")
    if check_invention([style_only], "style-guided") or check_ban_block([style_only]):
        failures.append("纯风格段落被误杀")
    if failures:
        print("SELF-TEST FAILED")
        for f in failures:
            print(" -", f)
        return 1
    print("SELF-TEST OK：脸部重绘、换装/遮脸、严格模式下的道具人群特效、缺画面不变量、"
          "直驱错线、缺继承、双高潮、动作链重复、model-plan 与工作流图错配、安装态 skill 落后都能被拦下；"
          "style-guided 的风格延伸、USER-OVERRIDE 换装、free 模式不被误杀")
    return 0


def _write_temp(name: str, text: str) -> Path:
    d = Path(tempfile.mkdtemp(prefix="h3lint_"))
    p = d / name
    p.write_text(text, encoding="utf-8")
    return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sync", action="store_true",
                    help="只比对安装态 skill 与仓库同名文件是否一致")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.sync:
        repo = _skillpack_root()
        live = Path(__file__).resolve().parent.parent
        if not repo:
            print("SKILLPACK_ROOT 不可达，无法比对安装态与仓库。")
            return 2
        errs = check_install_sync(live, repo)
        if errs:
            print(f"INSTALL SYNC FAILED ({len(errs)})")
            for i, e in enumerate(errs, 1):
                print(f"{i}. ERROR: {e}")
            return 1
        print("INSTALL SYNC OK")
        return 0
    if not args.project:
        ap.error("--project、--self-test 或 --sync 必填")
    root = args.project.resolve()
    errs, warns = check_project(root)
    mode, _style = _style_contract(root)
    print(f"MODE: {mode}（来源 task/style-contract.json；free 不做内容拦截）")
    if errs:
        print(f"CONTRACT LINT FAILED ({len(errs)})")
        for i, e in enumerate(errs, 1):
            print(f"{i}. ERROR: {e}")
        for w in warns:
            print(f"WARN: {w}")
        return 1
    for w in warns:
        print(f"WARN: {w}")
    print("CONTRACT LINT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

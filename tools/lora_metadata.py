#!/usr/bin/env python3
"""读取 LoRA 的 LoraManager 风格元数据（`.metadata.json`），产出结构化建议值。

优先级（契约见 LORA_DECISION.md 候选发现与决策记录）:
1. `usage_tips`（JSON 字符串）→ 明确数值与区间，最可信；
2. `civitai.trainedWords` → 触发词；
3. `base_model` / `civitai.baseModel` → 体系兼容判断；
4. `modelDescription`（HTML）→ 用途、案例；只有 `usage_tips` 没给强度/区间时才兜底猜；
5. 都没有（含同名 json 是空对象 `{}`）→ `status=unknown`，**不编造推荐值**。

`status=ok` 只表示"解析成功"。强度、CLIP、触发词各自是否有证据，看 `facets`
（`strength` / `clip` / `trigger_words` / `usage_tips`），不要用一个 ok 推断推荐值齐全。

元数据位置：默认与 LoRA 同目录（`<stem>.metadata.json`，其次 `<stem>.json`）；
LoraManager 的集中存储模式用 `--metadata-root` 明确指定，**不做全盘搜索**。

用法:
  python tools/lora_metadata.py DANCE-minimax-h3.safetensors --loras-dir D:/ComfyUI/models/loras
  python tools/lora_metadata.py DANCE.safetensors --loras-dir ... --metadata-root ... --hash --json
退出码: 0 读到结构化/描述建议；1 元数据缺失或损坏（status=unknown）；2 输入错误。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

META_SUFFIX = ".metadata.json"
NUM_RE = r"(\d+(?:\.\d+)?)"
RANGE_RE = re.compile(NUM_RE + r"\s*[-~–—至]\s*" + NUM_RE)
STRENGTH_HINT_RE = re.compile(
    r"(?:strength|lora\s*str(?:ength)?|权重|强度)\D{0,12}" + NUM_RE, re.I)
TRIGGER_TEXT_RE = re.compile(r"(?:trigger\s*words?|触发词)\s*[:：]?\s*(.+)", re.I)


def num(value, default=None):
    """把 0.8 / "0.8" / "0.8-1.0" 里的第一个数取成 float。"""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.search(NUM_RE, value)
        if m:
            return float(m.group(1))
    return default


def parse_range(value) -> list[float] | None:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        lo, hi = num(value[0]), num(value[1])
        if lo is not None and hi is not None:
            return sorted([lo, hi])
    if isinstance(value, str):
        m = RANGE_RE.search(value)
        if m:
            return sorted([float(m.group(1)), float(m.group(2))])
    return None


def html_to_text(raw: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", str(raw), flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{2,}", "\n", text).strip()


def parse_usage_tips(raw) -> tuple[dict, str | None]:
    """usage_tips 是 JSON 字符串（也可能是已解析的 dict）。返回 (字段, 错误)。"""
    if raw in (None, ""):
        return {}, None
    obj = raw
    if isinstance(raw, str):
        try:
            obj = json.loads(raw)
        except ValueError as e:
            return {}, f"usage_tips 不是合法 JSON：{e}"
    if not isinstance(obj, dict):
        return {}, "usage_tips 不是对象"
    out: dict = {}
    model_strength = num(obj.get("strength"))
    lo = num(obj.get("strength_min"))
    hi = num(obj.get("strength_max"))
    rng = parse_range(obj.get("strength_range"))
    if rng is None and lo is not None and hi is not None:
        rng = sorted([lo, hi])
    if model_strength is not None:
        out["model_strength"] = model_strength
    elif rng:
        out["model_strength"] = round((rng[0] + rng[1]) / 2, 3)
    if rng:
        out["strength_range"] = rng
    if obj.get("strength_range") and isinstance(obj.get("strength_range"), str):
        out["strength_range_text"] = str(obj["strength_range"])
    clip = num(obj.get("clip_strength"))
    if clip is not None:
        out["clip_strength"] = clip
    if obj.get("clip_skip") is not None:
        out["clip_skip"] = obj["clip_skip"]
    if obj.get("trigger_words"):
        words = obj["trigger_words"]
        out["trigger_words"] = [w for w in words if isinstance(w, str)] \
            if isinstance(words, list) else [str(words)]
    return out, None


def strength_from_text(text: str) -> tuple[float | None, list[float] | None]:
    rng = None
    m = RANGE_RE.search(text)
    if m:
        rng = sorted([float(m.group(1)), float(m.group(2))])
    m2 = STRENGTH_HINT_RE.search(text)
    single = float(m2.group(1)) if m2 else None
    if rng:
        # 区间内出现的单个数字多半是区间的下界，不是推荐点；取中点更保守。
        if single is None or rng[0] <= single <= rng[1]:
            single = round((rng[0] + rng[1]) / 2, 3)
    return single, rng


@dataclass
class LoraMeta:
    name: str
    lora_file: str = ""
    meta_file: str = ""
    status: str = "unknown"                      # ok | unknown
    base_model: str | None = None
    purpose: str = ""
    trigger_words: list[str] = field(default_factory=list)
    nsfw_level: str | int | None = None
    recommendation: dict = field(default_factory=dict)
    sha256: str | None = None
    errors: list[str] = field(default_factory=list)
    # 分面状态：`status=ok` 只表示"解析成功"，不代表推荐值齐全——
    # 强度、CLIP、触发词各自是否有证据，分开记，避免用一个 ok 掩盖缺项。
    facets: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def candidate_meta_paths(lora_path: Path, metadata_root: Path | None) -> list[Path]:
    stem = lora_path.name
    for suffix in (".safetensors", ".ckpt", ".pt"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    found: list[Path] = []
    if metadata_root:
        found += [metadata_root / f"{stem}{META_SUFFIX}",
                  metadata_root / stem / f"{stem}{META_SUFFIX}"]
    found += [lora_path.with_name(f"{stem}{META_SUFFIX}"),
              lora_path.with_name(f"{stem}.json")]
    return found


def read_lora(name: str, loras_dir: Path | None = None,
              metadata_root: Path | None = None, want_hash: bool = False) -> LoraMeta:
    rel = str(name).replace("\\", "/")
    lora_path = Path(rel)
    if loras_dir and not lora_path.is_absolute():
        lora_path = Path(loras_dir) / rel
    meta = LoraMeta(name=rel, lora_file=str(lora_path))

    if want_hash and lora_path.is_file():
        h = hashlib.sha256()
        with lora_path.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        meta.sha256 = h.hexdigest()

    path = next((p for p in candidate_meta_paths(lora_path, metadata_root) if p.is_file()), None)
    if path is None:
        meta.errors.append("META_MISSING：没有找到同名 .metadata.json")
        return meta
    meta.meta_file = str(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        meta.errors.append(f"META_CORRUPT：{e}")
        return meta
    if not isinstance(doc, dict):
        meta.errors.append("META_CORRUPT：顶层不是对象")
        return meta
    if "nodes" in doc and "links" in doc:
        meta.errors.append("META_IS_WORKFLOW：这是工作流 JSON，不是模型元数据")
        return meta
    if not doc:
        meta.errors.append("META_EMPTY：同名 json 是空对象，按缺失处理（不编造推荐值）")
        return meta

    civitai = doc.get("civitai") if isinstance(doc.get("civitai"), dict) else {}
    meta.base_model = doc.get("base_model") or civitai.get("baseModel") or None
    words = civitai.get("trainedWords")
    if isinstance(words, list):
        meta.trigger_words = [w.strip() for w in words if isinstance(w, str) and w.strip()]
    meta.nsfw_level = doc.get("preview_nsfw_level", civitai.get("nsfwLevel"))

    description = html_to_text(doc.get("modelDescription") or doc.get("description") or "")
    meta.purpose = description.split("\n")[0][:300] if description else ""

    tips, tip_err = parse_usage_tips(doc.get("usage_tips"))
    if tip_err:
        meta.errors.append(tip_err)
    if tips.get("trigger_words") and not meta.trigger_words:
        meta.trigger_words = tips.pop("trigger_words")
    else:
        tips.pop("trigger_words", None)

    rec: dict = {}
    if tips:
        rec = {"source": "usage_tips", **tips}
    # usage_tips 可能只给了 clip_strength/clip_skip：缺的模型强度仍按协议回落到描述，
    # 不能因为"rec 非空"就跳过兜底。
    if description and ("model_strength" not in rec or "strength_range" not in rec):
        single, rng = strength_from_text(description)
        if single is not None and "model_strength" not in rec:
            rec["model_strength"] = single
            rec["source"] = (rec["source"] + "+model_description") if rec.get("source") \
                else "model_description"
        if rng and "strength_range" not in rec:
            rec["strength_range"] = rng
            rec.setdefault("source", "model_description")
    if not meta.trigger_words and description:
        m = TRIGGER_TEXT_RE.search(description)
        if m:
            meta.trigger_words = [w.strip() for w in re.split(r"[,，、;；]", m.group(1))
                                  if w.strip()][:12]
    meta.recommendation = rec
    meta.status = "ok"
    meta.facets = {
        "parsed": True,
        "usage_tips": bool(tips),
        "strength": "model_strength" in rec or "strength_range" in rec,
        "clip": "clip_strength" in rec or "clip_skip" in rec,
        "trigger_words": bool(meta.trigger_words),
    }
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lora", help="LoRA 文件名（相对 loras 目录）或绝对路径")
    ap.add_argument("--loras-dir", help="ComfyUI models/loras 目录")
    ap.add_argument("--metadata-root", help="LoraManager 集中存储元数据的根目录")
    ap.add_argument("--hash", action="store_true", help="计算 LoRA 文件 sha256（大文件较慢）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    loras_dir = Path(a.loras_dir) if a.loras_dir else None
    requested = Path(a.lora.replace("\\", "/"))
    if loras_dir is None and not requested.is_absolute() and not requested.is_file():
        from private_library import find_loras_dir
        try:
            loras_dir = find_loras_dir(Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo")))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f"LoRA 目录定位失败: {exc}")
            return 1
        if loras_dir is None:
            print("未定位 ComfyUI LoRA 目录；请使用已配置的真实模型目录或 --loras-dir。")
            return 1
    meta = read_lora(a.lora, loras_dir,
                     Path(a.metadata_root) if a.metadata_root else None, a.hash)
    if a.json:
        print(json.dumps(meta.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"{meta.name}: {meta.status}")
        if meta.meta_file:
            print(f"  元数据: {meta.meta_file}")
        if meta.base_model:
            print(f"  体系: {meta.base_model}")
        rec = meta.recommendation
        if rec:
            bits = [f"来源 {rec.get('source')}"]
            if rec.get("model_strength") is not None:
                bits.append(f"模型强度 {rec['model_strength']}")
            if rec.get("strength_range"):
                bits.append(f"建议区间 {rec['strength_range']}")
            if rec.get("clip_strength") is not None:
                bits.append(f"CLIP 强度 {rec['clip_strength']}")
            print("  建议: " + "，".join(bits))
        else:
            print("  建议: 无结构化数值（不得编造，需问用户）")
        if meta.trigger_words:
            print("  触发词: " + ", ".join(meta.trigger_words))
        if meta.purpose:
            print(f"  用途: {meta.purpose[:120]}")
        for e in meta.errors:
            print(f"  WARN {e}")
    return 0 if meta.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

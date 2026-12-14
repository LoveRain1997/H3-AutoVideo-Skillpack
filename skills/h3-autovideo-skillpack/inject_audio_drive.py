"""把 VRGDG_MiniMaxH3AudioDrive 接进工程的 workflow.api.json（幂等）。

build 生成的模板里没有直驱节点，所以每个新工程、每次重新 build 之后都必须跑一次本脚本；
不跑就会出现"音频被 H3 重绘、口型乱"的老问题。脚本只改工程目录里的文件，不动仓库模板。

用法：
    python inject_audio_drive.py --project <工程根>

做的事：
1. 找到 MiniMaxH3ReferenceToVideo（H3），读它输出 LATENT 的槽位；
2. 取成片音轨（CreateVideo / VHS_VideoCombine 的 audio 源）作为唯一音轨；
3. 新建（或复用）VRGDG_MiniMaxH3AudioDrive，接 av_latent / source_audio / audio_vae；
4. 把采样节点的 latent_image 改成驱动节点的输出；
5. 把 H3 的 ref_audios.ref_audio_0 改成同一条音轨（直驱要求三处同源）；
6. 打印改了什么；重复运行输出 "already wired"。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

H3_CLASSES = {"MiniMaxH3ReferenceToVideo"}
DRIVE_CLASS = "VRGDG_MiniMaxH3AudioDrive"
SAMPLER_CLASSES = {"SamplerCustomAdvanced", "SamplerCustom", "KSamplerAdvanced", "KSampler"}
MUX_CLASSES = {"CreateVideo", "VHS_VideoCombine"}


def _edges(node: dict, name: str):
    return (node.get("inputs") or {}).get(name)


def _node_of(graph: dict, ref) -> dict | None:
    if isinstance(ref, list) and ref and isinstance(ref[0], str):
        return graph.get(ref[0])
    return None


def wire(project: Path) -> str:
    wf_path = project / "workflow.api.json"
    if not wf_path.is_file():
        raise SystemExit(f"找不到 {wf_path}；先 build 再注入。")
    graph = json.loads(wf_path.read_text(encoding="utf-8"))

    h3_ids = [k for k, v in graph.items()
              if isinstance(v, dict) and v.get("class_type") in H3_CLASSES]
    if not h3_ids:
        raise SystemExit("workflow.api.json 里没有 MiniMaxH3ReferenceToVideo。")
    h3_id = h3_ids[0]
    h3 = graph[h3_id]

    # 成片音轨：优先 CreateVideo，其次 VHS_VideoCombine
    audio_ref = None
    for nid, node in graph.items():
        if isinstance(node, dict) and node.get("class_type") in MUX_CLASSES:
            audio_ref = _edges(node, "audio")
            if audio_ref:
                break
    if not audio_ref:
        raise SystemExit("成片节点没有 audio 输入；无法确定锁哪条音轨。")
    audio_name = (_node_of(graph, audio_ref) or {}).get("inputs", {}).get("audio", "?")
    if not audio_name:
        raise SystemExit("成片音轨不是 LoadAudio 直连；先把音轨接到 LoadAudio 再注入。")

    audio_vae = _edges(h3, "audio_vae")
    if not audio_vae:
        raise SystemExit("H3 节点没有 audio_vae 输入；驱动节点需要它来编码音轨。")

    drive_id = next((k for k, v in graph.items()
                     if isinstance(v, dict) and v.get("class_type") == DRIVE_CLASS), None)
    changes: list[str] = []

    if drive_id is None:
        drive_id = "250"
        while drive_id in graph:
            drive_id = str(int(drive_id) + 1)
        changes.append(f"新增节点 {drive_id} {DRIVE_CLASS}")

    graph[drive_id] = {
        "inputs": {
            "av_latent": [h3_id, 1],
            "source_audio": list(audio_ref),
            "audio_vae": list(audio_vae),
        },
        "class_type": DRIVE_CLASS,
        "_meta": {"title": "VRGDG MiniMax H3 Audio Drive"},
    }

    for nid, node in graph.items():
        if isinstance(node, dict) and node.get("class_type") in SAMPLER_CLASSES:
            if _edges(node, "latent_image") != [drive_id, 0]:
                node["inputs"]["latent_image"] = [drive_id, 0]
                changes.append(f"采样节点 {nid}.latent_image → {drive_id}:0")

    if _edges(h3, "ref_audios.ref_audio_0") != list(audio_ref):
        h3["inputs"]["ref_audios.ref_audio_0"] = list(audio_ref)
        changes.append(f"H3 {h3_id}.ref_audio_0 → 成片同一条音轨 {audio_name}")

    if not changes:
        return f"already wired: {drive_id} → sampler, audio={audio_name}"

    wf_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    return "wired:\n  - " + "\n  - ".join(changes) + f"\n  音轨：{audio_name}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path, required=True)
    args = ap.parse_args()
    print(wire(args.project.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

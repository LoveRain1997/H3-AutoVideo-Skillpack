"""Optional experimental adapter: run one drama Job through an explicit external model process.

This is not part of the normal production review or generation chain. Production review uses
the host-native independent art director session; this adapter only runs when explicitly invoked
by an operator for an experiment. ``include_prompt_skill`` defaults to False so Skill text is not
duplicated into context when the host has already loaded it.
"""
import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import build_drama_job_context as compiler
from check_deliverables import ROOT, load_json, schema_check
from reading_receipt import specialist_details

DIMENSIONS = ["戏剧推进", "人物目标", "表演因果", "台词动作同步", "人物空间调度",
              "摄影机调度", "景别与剪辑", "信息释放", "连续性与资产", "H3 可执行性"]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def prompt_instruction_context():
    skill = "skills/h3-multimodal-prompt/SKILL.md"
    paths = [skill, *specialist_details("drama", skill)]
    return "\n\n".join((ROOT / path).read_text(encoding="utf8") for path in paths)


def prepare(plan, job_id, contract, *, include_prompt_skill=False):
    status, errors = schema_check(plan, "schemas/drama-plan-v2.schema.json")
    if status != "VALID":
        raise ValueError(errors)
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "job.json"
        if compiler.main([str(plan), "--job", job_id, "--out", str(target)]):
            raise ValueError(f"cannot compile {job_id}")
        context = load_json(target)
    evidence = load_json(contract)
    for key in ("user_intent", "source_story", "assets", "techniques", "priorities"):
        if not evidence.get(key) or not str(evidence[key]).strip():
            raise ValueError(f"missing creative contract field {key}")
    if evidence.get("plan_id") != context["plan_id"]:
        raise ValueError("creative contract plan_id mismatch")
    if not context["acceptance"] or context["timeline_conflicts"]:
        raise ValueError("missing acceptance or conflicting timelines")
    for event in context["timeline"]["dialogue_events"]:
        if not event.get("sync_mode"):
            raise ValueError(f"G7 declare sync_mode for {event['event_id']}")
    context.pop("generated_at")
    source = load_json(plan)
    scene = next(s for s in source["scenes"] if s["scene_id"] == context["scene_id"])
    job = next(j for j in scene["jobs"] if j["job_id"] == job_id)
    context["reference_ids"] = job.get("reference_ids", [])
    context["blocking"] = scene.get("blocking") or {}
    context["art_direction"] = scene.get("art_direction") or {}
    local = [event for track in context["timeline"].values() for event in track]
    refs = {e.get(key) for e in local for key in ("action_ref", "trigger_ref", "stimulus_ref")}
    refs.difference_update(e["event_id"] for e in local)
    scene_timeline = scene.get("scene_timeline") or {}
    context["linked_events_scene_seconds"] = [
        event for track in scene_timeline.values() if isinstance(track, list) for event in track
        if isinstance(event, dict) and event.get("event_id") in refs
    ]
    context.update(creative_contract=evidence, review_dimensions=DIMENSIONS,
                   criteria=(ROOT / "references/drama-creative-contract.md").read_text(encoding="utf8"))
    if include_prompt_skill:
        context["prompt_skill"] = prompt_instruction_context()
    return context


def invoke(command, request, *, timeout=None):
    payload = json.dumps(request, ensure_ascii=False).encode()
    if command == ["codex"]:
        if "video_base64" in request:
            raise ValueError("select a video-capable reviewer adapter")
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / "answer.json"
            subprocess.run(["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                            "--sandbox", "read-only", "-o", str(answer), "-"],
                           cwd=folder, input=payload, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, check=True, timeout=timeout)
            return load_json(answer)
    result = subprocess.run(command, input=payload, stdout=subprocess.PIPE, check=True, timeout=timeout)
    return json.loads(result.stdout)


def verdict(rows):
    if not isinstance(rows, list) or len(rows) != len(DIMENSIONS):
        raise ValueError("expected ten review items")
    decision = "approve"
    for dimension, row in zip(DIMENSIONS, rows):
        if not isinstance(row, dict) or row.get("dimension") != dimension or not row.get("evidence"):
            raise ValueError(f"missing evidence for {dimension}")
        if row.get("status") in ("PASS", "NOT_APPLICABLE"):
            continue
        if row.get("status") != "ISSUE" or not row.get("problem") or not row.get("fix"):
            raise ValueError(f"incomplete review for {dimension}")
        severity = row.get("severity")
        if severity == "Critical":
            decision = "blocked"
        elif severity == "Major":
            if decision != "blocked":
                decision = "rework"
        elif severity not in ("Minor", "Optional"):
            raise ValueError(f"unknown severity {severity}")
    return decision


def run(context, output, generator, reviewer, video=None):
    fingerprint = digest(context)

    def save(name, data):
        (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")

    if video:
        trace = load_json(output / "generation.json")
        prompt = (output / "prompt.md").read_text(encoding="utf8")
        if trace["context_sha256"] != fingerprint or trace["prompt_sha256"] != digest(prompt):
            raise ValueError("context or prompt changed since generation")
        if (output / "final_film_review.json").exists():
            previous = load_json(output / "final_film_review.json")
            if previous.get("status") != "NOT_RUN":
                raise ValueError("film already reviewed in this run")
    else:
        output.mkdir(parents=True, exist_ok=False)
        save("context.json", context)
        save("final_film_review.json", {"status": "NOT_RUN", "context_sha256": fingerprint})
        generation_id = uuid.uuid4().hex
        response = invoke(generator, {"role": "generate", "call_id": generation_id, "context": context,
                                      "instruction": "只返回 JSON 对象，prompt 字段为本 Job 的完整 H3 正文。"})
        prompt = response["prompt"]
        if isinstance(prompt, str):
            prompt = prompt.replace("\r\n", "\n")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("empty H3 prompt")
        (output / "prompt.md").write_text(prompt, encoding="utf8")
        trace = {"job_id": context["job_id"], "generation_id": generation_id,
                 "context_sha256": fingerprint, "prompt_sha256": digest(prompt)}
        save("generation.json", trace)

    def review(role, media=None):
        request = {"role": role, "context": context, "prompt": prompt, "call_id": uuid.uuid4().hex,
                   "instruction": "独立审核。按 review_dimensions 顺序返回 JSON 对象，items 为十项证据。"}
        if role == "prompt_review":
            request.pop("context")
            request["instruction"] = (
                "仅审文本艺术性，不调用工具、不看图、不核素材参数。"
                "返回 JSON，decision 为 approve/rework/blocked，feedback 为简短艺术判断，问题标镜头和改法。")
            reply = invoke(reviewer, request)
            decision = reply.get("decision")
            if decision not in ("approve", "rework", "blocked") or not str(reply.get("feedback") or "").strip():
                raise ValueError("missing prompt art verdict or feedback")
            save(role + ".json", dict(trace, role=role, call_id=request["call_id"],
                                       decision=decision, feedback=reply["feedback"]))
            return decision
        if media:
            request["video_base64"] = base64.b64encode(media).decode("ascii")
        rows = invoke(reviewer, request)["items"]
        decision = verdict(rows)
        report = dict(trace, role=role, call_id=request["call_id"], items=rows, decision=decision)
        if media:
            report["video_sha256"] = hashlib.sha256(media).hexdigest()
        save(role + ".json", report)
        return decision

    if not video:
        return int(review("prompt_review") != "approve")
    prior = load_json(output / "prompt_review.json")
    if any(prior[key] != value for key, value in trace.items()):
        raise ValueError("prompt review belongs to another run")
    decision = verdict(prior["items"]) if "items" in prior else prior["decision"]
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                     "-show_entries", "stream=codec_type", "-of", "json", str(video)])
    if not json.loads(probe)["streams"]:
        raise ValueError("no video stream")
    film = review("final_film_review", video.read_bytes())
    if film != "approve":
        return 1
    return int(decision != "approve")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--job", required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--generator", nargs="+", help="explicitly authorized experimental generator; no default")
    parser.add_argument("--reviewer", nargs="+", help="explicitly authorized reviewer; no default")
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    if not args.reviewer or (not args.video and not args.generator):
        print("NOT_RUN: optional external experiment needs explicitly authorized commands; "
              "normal Skillpack work is performed by the current AI, without other AI/CLI discovery.", file=sys.stderr)
        return 3
    try:
        context = prepare(args.plan, args.job, args.contract)
        return run(context, args.out, args.generator, args.reviewer, args.video)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

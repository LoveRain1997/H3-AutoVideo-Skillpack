#!/usr/bin/env python3
"""Minimal Creative OS project initializer.

Creates the shared Core skeleton for one creative project:

  python tools/init_creative_project.py \
      --root task/my-project --domain drama --supporting-domains asset,audio \
      --title "Episode 01" [--task-type short_drama_episode] [--dry-run]

Behaviour:
  - creates the directory skeleton and minimal *valid* contracts under <root>/task/;
  - never scans, moves, copies or deletes anything outside <root>;
  - refuses to overwrite an existing project (reports the conflict list);
  - --dry-run only reports what would be created;
  - prints the generated project_id and creation list.

Exit codes: 0 = created (or dry-run plan), 1 = conflict, 2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

DOMAINS = ["dance", "drama", "galgame", "game", "asset", "audio", "editing",
           "video_analysis", "motion_transfer"]

def now_local() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def build_documents(root: Path, project_id: str, title: str, domain: str,
                    supporting: list[str], task_type: str) -> tuple[dict[str, str], list[str]]:
    """Returns {relative path: file content} for the whole skeleton."""
    task = "task"
    docs: dict[str, str] = {}

    docs[f"{task}/common/user-contract.json"] = json.dumps({
        "schema_version": "user-contract/v1",
        "project_id": project_id,
        "goal": {"summary": title, "deliverables": []},
        "verbatim_requests": [],
        "constraints": [],
        "quality_goals": [],
        "preferences": [],
        "creative_freedom": [],
        "adaptation_policy": "not_applicable",
        "approval_gates": [],
        "accepted_tradeoffs": [],
        "open_questions": [],
        "contract_version": 1,
    }, ensure_ascii=False, indent=2) + "\n"

    docs[f"{task}/common/source-manifest.json"] = json.dumps({
        "schema_version": "source-manifest/v1", "sources": [],
    }, ensure_ascii=False, indent=2) + "\n"

    docs[f"{task}/common/canon.json"] = json.dumps({
        "schema_version": "canon/v1", "entries": [],
    }, ensure_ascii=False, indent=2) + "\n"

    docs[f"{task}/common/reference-registry.json"] = json.dumps({
        "schema_version": "reference-registry/v1", "references": [],
    }, ensure_ascii=False, indent=2) + "\n"

    docs[f"{task}/common/asset-registry.json"] = json.dumps({
        "schema_version": "asset-registry/v1", "assets": [],
    }, ensure_ascii=False, indent=2) + "\n"

    docs[f"{task}/common/decisions.jsonl"] = ""

    docs[f"{task}/creative_project.json"] = json.dumps({
        "schema_version": "creative-project/v1",
        "project_id": project_id,
        "title": title,
        "primary_domain": domain,
        "supporting_domains": supporting,
        "task_type": task_type,
        "status": "intake",
        "authorities": {
            "user_contract": "task/common/user-contract.json",
            "source_manifest": "task/common/source-manifest.json",
            "canon": "task/common/canon.json",
            "reference_registry": "task/common/reference-registry.json",
            "asset_registry": "task/common/asset-registry.json",
        },
        "artifacts": {
            "decisions": "task/common/decisions.jsonl",
            "reviews_dir": "task/reviews",
            "feedback_dir": "task/feedback",
        },
        "domain_plans": {},
        "execution_refs": {"video_project": None, "galgame_project": None},
        "created_at": now_local(),
        "updated_at": now_local(),
    }, ensure_ascii=False, indent=2) + "\n"

    dirs = [f"{task}/reviews", f"{task}/feedback",
            f"{task}/generation/contexts", f"{task}/generation/prompts",
            f"{task}/generation/outputs"]
    return docs, dirs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True, help="project root directory (created if missing)")
    parser.add_argument("--domain", required=True, choices=DOMAINS, help="primary domain")
    parser.add_argument("--supporting-domains", default="",
                        help="comma-separated supporting domains")
    parser.add_argument("--title", required=True)
    parser.add_argument("--task-type", default="general")
    parser.add_argument("--dry-run", action="store_true", help="report without creating anything")
    args = parser.parse_args(argv)

    supporting = [d.strip() for d in args.supporting_domains.split(",") if d.strip()]
    for d in supporting:
        if d not in DOMAINS:
            print(f"ERROR: unknown supporting domain {d!r}", file=sys.stderr)
            return 2
    if args.domain in supporting:
        print("ERROR: supporting_domains must not contain the primary_domain", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    task_dir = root / "task"
    conflicts = []
    if task_dir.exists():
        conflicts = [str(p.relative_to(root)) for p in sorted(task_dir.rglob("*"))
                     if p.is_file()]

    stamp = datetime.now().strftime("%Y%m%d")
    project_id = f"PRJ-{stamp}-001"

    docs, dirs = build_documents(root, project_id, args.title, args.domain,
                                 supporting, args.task_type)

    if args.dry_run:
        print(f"DRY-RUN project_id={project_id} root={root}")
        print("would create:")
        for d in dirs:
            print(f"  dir   {d}/")
        for rel in docs:
            print(f"  file  {rel}")
        if conflicts:
            print(f"NOTE: {len(conflicts)} existing file(s) under task/ - init would refuse:")
            for c in conflicts[:10]:
                print(f"  existing  {c}")
        return 0

    if conflicts:
        print("ERROR: refusing to initialize - task/ already contains files:", file=sys.stderr)
        for c in conflicts[:10]:
            print(f"  {c}", file=sys.stderr)
        if len(conflicts) > 10:
            print(f"  ... and {len(conflicts) - 10} more", file=sys.stderr)
        return 1

    for d in dirs:
        (root / d).mkdir(parents=True, exist_ok=True)
    for rel, content in docs.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    print(f"project_id={project_id}")
    print(f"created {len(dirs)} dir(s) and {len(docs)} file(s) under {root}")
    for rel in sorted(docs):
        print(f"  {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

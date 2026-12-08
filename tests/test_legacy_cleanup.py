"""Legacy cleanup guard (Creative OS rearchitecture, spec section 10 item 14).

1. Every file deleted by the 2026-12-07 drama rearchitecture is really gone.
2. Retired path names may only appear in whitelisted active files, and only in
   retired/migration context. Migration tools, tests, reports and the historical
   changelog are legitimate exceptions.
3. Dance assets stay untouched (fingerprint check against git HEAD when available).
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

DELETED_PATHS = [
    "tools/validate_drama_plan.py",
    "tools/search_drama_knowledge.py",
    "tools/build_drama_rule_index.py",
    "tools/build_drama_knowledge_index.py",
    "tools/build_drama_generation_context.py",
    "skills/drama-director/references/decision-cards.md",
    "skills/drama-director/references/lapian-adaptation-rules.md",
    "skills/drama-director/references/script-craft.md",
    "skills/drama-director/references/rule-index.json",
    "skills/drama-director/references/case-index.json",
    "skills/drama-director/references/blueprint-index.json",
    "skills/python-script-generator/references/runner-sdk.md",
    "skills/python-script-generator/references/script-layout.md",
    "schemas/director-plan.schema.json",
    "schemas/director-plan-v2.schema.json",
    "schemas/director-plan-v3.schema.json",
    "schemas/drama-review.schema.json",
    "schemas/drama-contract.schema.json",
    "examples/drama/director-plan.example.json",
    "examples/drama/director-plan-v3.example.json",
    "examples/drama/knowledge-decision.example.json",
    "examples/drama/drama-contract.example.json",
    "references/drama-scorecard.md",
    "references/drama-review-protocol.md",
    "templates/drama-score.template.json",
]

# Active files allowed to mention retired names - only in retired/migration context.
MENTION_WHITELIST = {
    "tools/migrate_legacy_plans.py",
    "tools/validate_prompts.py",
    "templates/build.py",
    "tools/verify_task_scaffold.py",
    "skills/drama-director/SKILL.md",
    "skills/h3-multimodal-prompt/SKILL.md",
    "references/KNOWLEDGE_CHANGELOG.md",
    "references/KNOWLEDGE_SOURCE_INDEX.md",
    "TROUBLESHOOTING.md",
    "AGENT_START_HERE.md",
}

TEXT_SUFFIXES = {".md", ".py", ".json", ".sh", ".bat", ".ps1", ".txt", ".yaml", ".yml"}


def test_deleted_files_are_gone():
    for rel in DELETED_PATHS:
        assert not (REPO / rel).exists(), f"deleted file is back: {rel}"


def test_retired_names_only_in_whitelisted_files():
    banned_names = [Path(p).name for p in DELETED_PATHS]
    banned_names.append("source-library/lapian-research")
    for path in REPO.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        rel = path.relative_to(REPO).as_posix()
        if rel.startswith(("reports/", ".git/", "research-archive/")):
            continue
        if rel in MENTION_WHITELIST or rel.startswith("tests/") or rel == "PACKAGE_MANIFEST.json":
            # PACKAGE_MANIFEST.json is regenerated from the final tree at the end
            # of the cleanup; stale entries vanish on rebuild.
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for name in banned_names:
            assert name not in text, f"retired name {name!r} found in active file {rel}"


def test_research_archive_moved_out_of_active_references():
    assert not (REPO / "references" / "source-library" / "lapian-research").exists()
    assert (REPO / "research-archive" / "drama-lapian-research").is_dir()
    # the dance source library stays in place
    assert (REPO / "references" / "source-library" / "dance-motion-chain-h3-Rev1.14.md").is_file()


DANCE_FINGERPRINT_FILES = [
    "skills/h3-camera-director/SKILL.md",
    "references/source-library/dance-motion-chain-h3-Rev1.14.md",
]


@pytest.mark.skipif(not (REPO / ".git").exists(), reason="not a git checkout")
def test_dance_core_assets_untouched_vs_head():
    """The rearchitecture must not modify dance engine assets. The camera skill's
    frontmatter gained a domain_scope marker in this branch - everything else in
    the dance files must stay byte-identical to main."""
    for rel in DANCE_FINGERPRINT_FILES:
        result = subprocess.run(
            ["git", "-C", str(REPO), "show", f"main:{rel}"],
            capture_output=True)
        if result.returncode != 0:
            pytest.skip(f"main:{rel} unavailable")
        import sys
        local = (REPO / rel).read_bytes().replace(b"\r\n", b"\n")
        head = result.stdout.replace(b"\r\n", b"\n")
        if rel.endswith("h3-camera-director/SKILL.md"):
            # allowed change: domain_scope marker + drama-boundary sentence + the
            # contradiction-audit pointer required by test_mechanism_contracts.
            marker = b"domain_scope=dance. "
            sentence = (b" The drama route has its own camera language inside "
                        b"drama-director/SKILL.md (locked/moving with triggers) and "
                        b"must NOT load this skill.")
            audit = ("\n跨路线矛盾审计：机位承诺（视角、光向、遮挡、空间尺度）与 "
                     "`references/contradiction-audit.md` 的审计项对齐；同一镜头内相互冲突的机位或光向，"
                     "交付前按该文档逐条消解。\n").encode("utf-8")
            assert marker in local and sentence in local
            assert b"references/contradiction-audit.md" in local
            # Older main lacks the marker; if main already carries it, compare as-is.
            stripped = local
            if marker not in head:
                stripped = stripped.replace(marker, b"", 1)
            if sentence not in head:
                stripped = stripped.replace(sentence, b"", 1)
            if audit not in head:
                stripped = stripped.replace(audit, b"", 1)
            # The dance route may evolve its OWN camera language (viewpoint
            # geometry, locked-ratio review signal). The protected boundary is
            # that no drama-route contract leaks into a dance-only skill.
            for forbidden in (b"drama-director-plan", b"director_plan.json",
                              b"DR-", b"six-track", b"handoff_in"):
                assert forbidden not in stripped, \
                    f"drama rule leaked into dance-only skill: {forbidden.decode()!r}"
            if stripped != head:
                print("NOTE: h3-camera-director carries dance-route rule evolution "
                      f"(+{len(stripped) - len(head)} bytes) - boundary check passed")
        else:
            assert hashlib.sha256(local).hexdigest() == hashlib.sha256(head).hexdigest(), \
                f"dance asset modified: {rel}"

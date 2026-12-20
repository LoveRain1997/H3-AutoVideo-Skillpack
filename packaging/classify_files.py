"""Read-only classification inventory; candidates are not release exclusions."""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV = ("apps/", "audit/", "reports/", "research-archive/", "tests/",
       "tools/intro-video-vf/", "development/", ".github/")
PACKAGING = ("packaging/",)
CORE = ("skills/", "core/", "references/", "scripts/", "runner/", "tools/",
        "templates/", "schemas/", "config/", "profiles/", "launcher/",
        "dance-quality-system/")
ENTRY = {"SKILL.md", "AGENTS.md", "AGENT_START_HERE.md", "CLAUDE.md",
         "GEMINI.md", "install_dsh_skill.bat", "install_dsh_skill.sh",
         "VERSION.json", "PACKAGE_MANIFEST.json"}

def classify(path):
    if path.startswith(DEV):
        return "development_candidate"
    if path.startswith(PACKAGING):
        return "packaging"
    if path in ENTRY or path.startswith(CORE):
        return "runtime_candidate"
    return "review_required"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    raw = subprocess.check_output(
        ["git", "ls-tree", "-r", "-z", "--name-only", args.ref], cwd=ROOT)
    groups = {}
    for path in sorted(raw.decode("utf-8").split("\0")):
        if path:
            groups.setdefault(classify(path), []).append(path)
    print(json.dumps({"status": "INVENTORY_ONLY", "ref": args.ref,
                      "counts": {k: len(v) for k, v in groups.items()},
                      "files": groups}, ensure_ascii=True, indent=2))

if __name__ == "__main__":
    main()

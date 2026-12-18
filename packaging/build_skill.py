"""Stage a standalone Skill from a reviewed, exhaustive Git file decision list."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"SKILL.md", "AGENT_START_HERE.md", "VERSION.json",
            "install_dsh_skill.bat", "install_dsh_skill.sh", "scripts/h3av.py",
            "tools/final_format.py", "runner/run_all.py"}
MANIFEST = "PACKAGE_MANIFEST.json"
TEXT = {".py", ".md", ".json", ".yaml", ".yml", ".txt", ".toml", ".cfg",
        ".ini", ".srt", ".csv", ".html", ".css", ".js", ".bat", ".ps1",
        ".sh", ".xml", ".svg", ".rs", ".lock"}
TEXT_NAMES = {".gitignore", ".gitattributes", ".dockerignore", ".editorconfig",
              "LICENSE", "Makefile"}
FORBIDDEN = {"models", "runtime", "projects", "ComfyUI", "Tela", ".env"}

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)

def build(ref, decisions, output):
    commit = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    entries = {}
    for raw in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if raw:
            meta, path = raw.split(b"\t", 1)
            mode, kind, sha = meta.decode().split()
            entries[path.decode("utf-8")] = (mode, kind, sha)
    if decisions.get("commit") != commit:
        raise ValueError("Review must bind the exact source commit")
    include = decisions["include"]
    exclude = decisions["exclude"]
    if not isinstance(include, list) or not isinstance(exclude, dict):
        raise ValueError("Expected include list and exclude reason map")
    selected = set(include)
    if len(selected) != len(include) or selected & set(exclude):
        raise ValueError("Duplicate or conflicting decisions")
    if selected | set(exclude) != set(entries) - {MANIFEST}:
        raise ValueError("Every tracked path except manifest needs a decision")
    if not REQUIRED <= selected or any(not str(v).strip() for v in exclude.values()):
        raise ValueError("Missing required entrypoint or exclusion reason")
    output = output.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        raise ValueError("Choose a new output directory outside the source repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "skill"
        stage.mkdir()
        rows = []
        for name in sorted(selected):
            p = PurePosixPath(name)
            mode, kind, sha = entries[name]
            if (p.is_absolute() or ".." in p.parts or "\\" in name
                    or p.parts[0] in FORBIDDEN or kind != "blob"
                    or mode not in {"100644", "100755"}):
                raise ValueError("Unsafe release path: " + name)
            data = git("cat-file", "blob", sha)
            if data.startswith(b"version https://git-lfs.github.com/spec/v1"):
                raise ValueError("Unresolved LFS pointer: " + name)
            target = stage.joinpath(*p.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if mode == "100755":
                target.chmod(0o755)
            normalized = data.replace(b"\r\n", b"\n") if p.suffix.lower() in TEXT or p.name in TEXT_NAMES else data
            rows.append({"path": name, "bytes": len(normalized),
                         "sha256": hashlib.sha256(normalized).hexdigest()})
        version = json.loads((stage / "VERSION.json").read_text(encoding="utf-8"))["package_version"]
        manifest = {"package": "H3-AutoVideo-Skillpack", "version": version,
                    "package_version": version, "source_commit": commit,
                    "file_count": len(rows), "files": rows}
        (stage / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)
    return {"status": "STAGED_NOT_ACCEPTED", "files": len(rows), "output": str(output)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--decisions", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.ref, json.loads(args.decisions.read_text(encoding="utf-8")), args.output), ensure_ascii=False))

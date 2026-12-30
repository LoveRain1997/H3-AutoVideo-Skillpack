"""Stage a standalone Skill from a reviewed, exhaustive Git file decision list.

发布期分发检查（`--check` 或 `build`）都在这里完成，不另建扫描脚本：
扫描对象是即将进入分发的文件内容（staged blob），不是开发者当前工作目录。
检出项里不会打印完整凭证，只给掩码。
"""
import argparse
import hashlib
import json
import re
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

# ---- 分发内容扫描 ----------------------------------------------------------
# 只认"真实会泄露"的形态：带用户名的本机绝对路径、开发者工作区目录、凭证。
# 虚构示例路径（D:/ComfyUI/models）、公共模型名、硬件实测数据（RTX 5080 16GB）、
# 系统路径（C:\Windows\Fonts）都不报，因此不需要逐文件豁免清单。
PLACEHOLDER_USERS = {"你", "您", "user", "users", "username", "yourname", "your-name",
                     "your_name", "name", "example", "demo", "test", "xxx", "%username%"}
_LOCAL_USER_PATH = re.compile(
    r"(?:[A-Za-z]:[\\/]+Users[\\/]+|(?<![\w.])/(?:Users|home)/)([^\\/\s\"'<>|,;)\]]+)")
# 拆成多段拼接，避免扫描器在自身源码里命中这些词。
_DEV_WORKSPACE = re.compile(r"Studio" r"Projects|Documents " r"and Settings")
_SECRET_PATTERNS = (
    ("私钥", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("令牌", re.compile(
        r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
        r"|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}"
        r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35})")),
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("Bearer 令牌", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("凭证赋值", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token|password|passwd|access[_-]?key|auth[_-]?token)"
        r"\b\s*[:=]\s*['\"]([^'\"\s]{12,})['\"]")),
)
_STATE_SEGMENTS = {"__pycache__", ".pytest_cache", ".idea", ".venv", ".h3-baseline",
                   "node_modules", ".tela-work", ".build-venv", ".ruff_cache",
                   "dist", "out", "logs", "runs"}
_STATE_NAMES = {".env", "run.log", ".run_state.json", ".run_state.corrupt.json",
                ".galgame_assets_state.json", ".DS_Store", "Thumbs.db"}


def _mask(value: str) -> str:
    return value[:3] + "…" + value[-2:] if len(value) > 8 else "…"


def scan_path(name: str) -> list:
    parts = PurePosixPath(name).parts
    if (_STATE_SEGMENTS & set(parts) or parts[-1] in _STATE_NAMES
            or parts[-1].startswith(("tmp_", "temp_", "scratch_"))):
        return [f"{name}: [本地状态] 运行产物/缓存/临时文件不应进入分发；"
                f"从版本库删除并加入 .gitignore"]
    return []


def scan_text(name: str, text: str) -> list:
    issues = []
    for lineno, line in enumerate(text.splitlines(), 1):
        where = f"{name}:{lineno}"
        for m in _LOCAL_USER_PATH.finditer(line):
            if m.group(1).lower() in PLACEHOLDER_USERS:
                continue
            issues.append(f"{where}: [本机路径] 含带用户名的绝对路径（{_mask(m.group(1))}）；"
                          f"改为仓库相对路径、环境变量或 <占位符>")
        if _DEV_WORKSPACE.search(line):
            issues.append(f"{where}: [本机路径] 含开发者工作区目录名；改为通用描述或 <占位符>")
        for label, pattern in _SECRET_PATTERNS:
            m = pattern.search(line)
            if m:
                issues.append(f"{where}: [凭证] 疑似{label}（{_mask(m.group(0))}）；"
                              f"删除并轮换该凭证，仅改文件不够")
    return issues


def scan_release(files: dict) -> list:
    """files: {路径: 字节}。返回人类可读的检出清单（file:line: 类型: 说明）。"""
    issues = []
    for name in sorted(files):
        data = files[name]
        issues.extend(scan_path(name))
        if b"\0" in data[:4096]:
            continue
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            continue
        issues.extend(scan_text(name, text))
    return issues


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def _tree(ref):
    commit = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    entries = {}
    for raw in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if raw:
            meta, path = raw.split(b"\t", 1)
            mode, kind, sha = meta.decode().split()
            entries[path.decode("utf-8")] = (mode, kind, sha)
    return commit, entries


def check(ref="HEAD"):
    """扫描 ref 下全部 Git 跟踪文件——GitHub main 本身也是分发渠道。"""
    _, entries = _tree(ref)
    blobs = {name: git("cat-file", "blob", sha) for name, (_, _, sha) in entries.items()}
    return scan_release(blobs)


def build(ref, decisions, output):
    commit, entries = _tree(ref)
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
    staged = {}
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
        staged[name] = (mode, data)
    issues = scan_release({name: data for name, (_, data) in staged.items()})
    if issues:
        raise ValueError("Release content scan failed:\n" + "\n".join(issues[:60])
                         + (f"\n… 共 {len(issues)} 项" if len(issues) > 60 else ""))
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "skill"
        stage.mkdir()
        rows = []
        for name in sorted(staged):
            mode, data = staged[name]
            p = PurePosixPath(name)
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
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true",
                        help="只扫描 ref 下全部跟踪文件的分发污染（main 也是分发渠道）")
    args = parser.parse_args()
    if args.check:
        found = check(args.ref)
        for item in found:
            print(item)
        print(f"分发扫描: {len(found)} issue(s)")
        raise SystemExit(1 if found else 0)
    if not args.decisions or not args.output:
        parser.error("--decisions 与 --output 必填（或用 --check）")
    print(json.dumps(build(args.ref, json.loads(args.decisions.read_text(encoding="utf-8")), args.output), ensure_ascii=False))

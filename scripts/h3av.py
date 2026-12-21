#!/usr/bin/env python3
"""H3 AutoVideo Portable Core - one command line for every Agent host.

Cross-Agent by design: no DSH/Hook/API dependency. Any agent with a shell
calls `python scripts/h3av.py <cmd>`. All personal data lives OUTSIDE the
official skillpack repo in ~/.h3-autovideo (or H3AV_HOME), never in Git.

Commands (phase 1):
  init                 one-time setup; idempotent; never repeats wizard
  status               show installation / initialization / knowledge state
  doctor               verify dirs, permissions, version fingerprints
  update --check       check GitHub version (cached, offline-safe, never writes)
  knowledge register   read-only registration of an existing user knowledge dir
  knowledge search     search registered knowledge by keyword
  knowledge verify     rehash registered sources, report drift
  skill-source         report which SKILL.md actually wins in this host

Commands (phase 2 — 工程与配置管理，规格 P1):
  project list/add/remove/show    工程登记与状态
  project engine list/validate/derive/confirm  工程级引擎视图与原引擎确认
  project backup/restore/inspect  工程完整备份、还原与清单检查
  assets add/list/remove         工程素材库（本地文件 / URL）
  task start/status/pause/resume/stop  工程任务生命周期
  task rerun/reset                   重跑（整片 / 指定段 / 段区间）与清跑
  config show/layers/get/set/unset  四层参数配置读写
  models list                     模型 / LoRA 清单
  params list/check               参数描述目录与兼容性检查

  这四组由 tools/project_cli.py 实现，CLI 是唯一执行入口：界面只管项目、
  配置与产物，真正的构建与生成仍然走这里。

Commands (phase 3 — 项目阶段门禁，2026-12-11 统一入口收束):
  inspect              读取项目、业务路线、当前阶段、产物状态（只读）
  check                执行当前阶段全部门禁：产物合同 + H3 格式 + 工程骨架
  build                prompts 门禁通过后调用 task/build.py 编译工程
  run                  preflight 门禁通过后调用 runner/run_all.py 实际执行
  review write/skip    正式审片回执 / 用户跳过回执
  capability           DICI 能力目录、能力请求校验/解析与盘点（list/check/resolve/audit）

  AI / Skill 的阶段交付只走这四条命令：BLOCKED 时每条 ERROR 自带
  Path/Reason/Action，修文件 → 重跑同一命令 → PASS 才算阶段完成。内部
  检查模块（gate.py / final_format.py / verify_task_scaffold.py /
  check_deliverables.py）由这里调度，不直接对 AI 暴露。

Rule: read-only by default. `tela setup ensure --yes` is the only download path inside this
CLI (官方 Ref2VA 底模); engine-level installers `tools/setup_comfyui.py apply --confirmed`
and `tools/setup_tela.py apply --confirmed` are separate scripts that require an explicit user
confirmation flag. `upscale --execute` is the only engine-execution path in this CLI. No
background installs, no overwriting user files, never writes personal data into the skillpack repo.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
SCHEMA = 1
DATA_HOME = Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))
STATE = DATA_HOME / "state"
PROFILE = DATA_HOME / "profile"
KNOWLEDGE = DATA_HOME / "knowledge"
ENVIRONMENT = DATA_HOME / "environment"
CACHE = DATA_HOME / "cache"
BACKUP = DATA_HOME / "backup"
LOGS = DATA_HOME / "logs"
DIRS = (STATE, PROFILE, KNOWLEDGE / "index", ENVIRONMENT, CACHE, BACKUP, LOGS)

INIT_FILE = STATE / "initialization.json"
INSTALL_FILE = STATE / "installation.json"
RUNTIME_FILE = STATE / "runtime.json"
KNOWLEDGE_MANIFEST = KNOWLEDGE / "manifest.json"
PREFS_FILE = PROFILE / "creative-preferences.md"
PRIVACY_FILE = PROFILE / "privacy-policy.json"
GH_CACHE = CACHE / "github-version.json"

def _repo_root() -> Path:
    """冻结壳与源码共用：`H3_SKILLPACK_ROOT`（校验过）优先，其次本文件位置。

    冻结后 `__file__` 在打包目录里，不能代表 Skillpack；启动壳会把真实根写进
    环境变量，这里必须读它，否则 VERSION / tools / 模板会指向错误位置。
    """
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "scripts" / "h3av.py").is_file() \
            and (Path(env) / "tools" / "final_format.py").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


REPO = _repo_root()
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
# Portable defaults are optional and explicitly enabled by the desktop host.
if os.environ.get("H3AV_PORTABLE") == "1":
    from portable_env import apply_defaults
    apply_defaults(REPO)
VERSION_FILE = REPO / "VERSION.json"
PACKAGE_MANIFEST = REPO / "PACKAGE_MANIFEST.json"
UPDATE_INTERVAL_S = 24 * 3600
GH_RELEASES = "https://api.github.com/repos/LoveRain1997/H3-AutoVideo-Skillpack/releases/latest"
GH_MAIN = "https://api.github.com/repos/LoveRain1997/H3-AutoVideo-Skillpack/commits/main"
DEFAULT_REPO_URL = "https://github.com/LoveRain1997/H3-AutoVideo-Skillpack"

# Access policy (user rule: knowledge read-only; secrets never read).
ACCESS_POLICY = {
    "knowledge": "read_only", "project": "read_write", "official_skillpack": "read_only",
    "model_dir": "read_only", "cache": "read_write", "secrets": "deny",
}
SECRET_HINTS = ("credential", "secret", "token", ".ssh", ".aws", "password", "private_key")

# Host-side gate dependencies. Runner has its own venv, but h3av/check_deliverables
# run in the user's Python; missing deps are NOT_RUN, never PASS.
GATE_REQUIREMENTS = REPO / "config" / "requirements-gate.txt"
GATE_DEPS = (("jsonschema", "jsonschema"),)


def gate_deps_state() -> dict:
    missing = []
    for module, package in GATE_DEPS:
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            missing.append(package)
    return {
        "ok": not missing,
        "missing": missing,
        "requirements": str(GATE_REQUIREMENTS),
        "install": f"python -m pip install -r {GATE_REQUIREMENTS}",
    }



def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# 清单指纹按"规范化文本"计算：Windows 上 core.autocrlf=true 会让同一份提交在
# 工作树里变成 CRLF，按原始字节算哈希会让 clones 之间永久漂移。
TEXT_SUFFIXES = {".py", ".md", ".json", ".yaml", ".yml", ".txt", ".toml", ".cfg",
                 ".ini", ".srt", ".csv", ".html", ".css", ".js", ".bat", ".ps1",
                 ".sh", ".xml", ".svg", ".template", ".rs", ".lock"}
TEXT_NAMES = {".gitignore", ".gitattributes", ".dockerignore", ".editorconfig",
              "LICENSE", "Makefile"}


def is_text(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_NAMES


def normalized_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    return data.replace(b"\r\n", b"\n") if is_text(path) else data


def manifest_hash(path: Path) -> tuple[int, str]:
    """(规范长度, sha256)：清单记录与校验都用这一套，换行风格不影响结果。"""
    data = normalized_bytes(path)
    return len(data), hashlib.sha256(data).hexdigest()


def ensure_dirs() -> None:
    for d in DIRS:
        d.mkdir(parents=True, exist_ok=True)


# Path segments that must never be reported as an active skill: backups,
# stale copies and tool caches. A backup named h3-autovideo-skillpack under a
# *_backup_* directory is NOT the installed skill.
EXCLUDED_PARTS = {"node_modules", "__pycache__", ".git", ".cache"}


def _is_backup_path(p: Path) -> bool:
    for part in p.parts:
        low = part.lower()
        if low in EXCLUDED_PARTS:
            return True
        if "backup" in low or low.endswith(".bak") or low.endswith(".old"):
            return True
    return False


def _frontmatter_name(head: str) -> str | None:
    """Read `name:` from YAML frontmatter; only the first block counts."""
    if not head.startswith("---"):
        return None
    for line in head.splitlines()[1:]:
        if line.strip() == "---":
            break
        if line.strip().startswith("name:"):
            value = line.split(":", 1)[1].strip().strip("\"'")
            return value.split()[0] if value else None
    return None


def skill_sources() -> list[dict]:
    """Report each real SKILL.md once, with discovery priority.

    Discovery: project-level > user-level > source_repo; within a scope the
    root Skillpack wins over sub-skills that merely mention "h3-autovideo".
    Backups and stale copies are excluded. Root identity comes from the
    SKILL.md frontmatter `name:`, with the directory name only as a hint.
    Read-only: never deletes, patches, or downloads anything.
    """
    cwd = Path.cwd()
    seen: set[str] = set()
    candidates: list[dict] = []

    def add(p: Path, scope: str) -> None:
        if _is_backup_path(p):
            return
        rp = p.resolve()
        key = str(rp).casefold()  # dedupe the same file reached via symlink/another base
        if key in seen:
            return
        try:
            head = rp.read_text(encoding="utf-8", errors="replace")[:1200]
        except OSError:
            return
        if "h3-autovideo" not in head.lower() and "h3av" not in head.lower():
            return
        seen.add(key)
        name = _frontmatter_name(head)
        dir_ok = rp.parent.name == "h3-autovideo-skillpack"
        # Root identity needs BOTH signals: a stale copy can carry the same
        # frontmatter name under a wrong directory (observed in the wild).
        is_root = name == "h3-autovideo-skillpack" and (dir_ok or scope == "source_repo")
        candidates.append({"path": str(rp), "scope": scope,
                           "name": name or "", "is_root": is_root})

    for base in (cwd / ".dsh/skills", cwd / ".agents/skills",
                 cwd / ".workbuddy/skills", Path.home() / ".dsh/skills",
                 Path.home() / ".agents/skills", Path.home() / ".workbuddy/skills"):
        if not base.is_dir():
            continue
        for p in base.rglob("SKILL.md"):
            add(p, "project" if str(base).startswith(str(cwd)) else "user")
    official = REPO / "SKILL.md"
    if official.is_file():
        add(official, "source_repo")

    order = {"project": 0, "user": 1, "source_repo": 2}
    def rank(c):
        p = Path(c["path"])
        # Canonical installed dir (<skills-root>/h3-autovideo-skillpack/SKILL.md)
        # beats a stale copy that merely has the same frontmatter name.
        canonical = p.parent.name == "h3-autovideo-skillpack" and p.parent.parent.name == "skills"
        return (0 if c["is_root"] else 1, order.get(c["scope"], 9),
                0 if canonical else (1 if c["is_root"] else 2),
                c["path"])
    candidates.sort(key=rank)
    return candidates


def detect_official_version() -> dict:
    v = read_json(VERSION_FILE) or {}
    m = read_json(PACKAGE_MANIFEST) or {}
    return {
        "package_id": v.get("package_id") or "h3-autovideo-skillpack",
        "package_version": v.get("package_version") or m.get("version"),
        "git_commit": v.get("git", {}).get("source_commit") or v.get("git", {}).get("commit"),
        "channel": v.get("release_channel") or "main",
        "initialized_with_core": VERSION,
    }


def _ver_tuple(text: str) -> tuple:
    """把 X.Y.Z 变成可比较的元组（读不出来的当 0）。"""
    out = []
    for part in str(text or "").split(".")[:3]:
        try:
            out.append(int(re.sub(r"\D", "", part) or 0))
        except ValueError:
            out.append(0)
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def install_snapshot() -> dict:
    """初始化那一刻记下的官方版本快照（不会自己更新，只用于对照）。"""
    return (read_json(INSTALL_FILE) or {}).get("official") or {}


def snapshot_drift() -> dict:
    """快照 vs 仓库现状。漂移只说明记账过期，不代表构建有问题。"""
    snap = install_snapshot()
    live = detect_official_version()
    return {
        "snapshot_version": snap.get("package_version"),
        "current_version": live.get("package_version"),
        "snapshot_commit": snap.get("git_commit"),
        "current_commit": live.get("git_commit"),
        "stale": bool(snap.get("package_version"))
                 and snap.get("package_version") != live.get("package_version"),
    }


def repo_url() -> str:
    """仓库地址：VERSION.json 是唯一权威，读不到才退回内置常量。"""
    v = read_json(VERSION_FILE) or {}
    slug = str((v.get("git") or {}).get("repository") or "").strip()
    if slug:
        return slug if slug.startswith("http") else f"https://github.com/{slug}"
    return DEFAULT_REPO_URL


def version_facts() -> dict:
    """本包的版本事实：包版本 / 通道 / Git 基线 / 最低核心 / 仓库地址。"""
    v = read_json(VERSION_FILE) or {}
    m = read_json(PACKAGE_MANIFEST) or {}
    return {
        "package_id": v.get("package_id") or m.get("package") or "h3-autovideo-skillpack",
        "package_version": v.get("package_version") or m.get("version"),
        "manifest_version": m.get("version"),
        "channel": v.get("release_channel") or "main",
        "git_commit": (v.get("git") or {}).get("source_commit")
                      or (v.get("git") or {}).get("commit"),
        "min_core_version": v.get("min_core_version") or VERSION,
        "core_version": VERSION,
        "repo": repo_url(),
    }


def upgrade_hint() -> list[str]:
    """Report the actual source and host refresh steps without changing files."""
    return [
        f"仓库：{repo_url()}",
        f"  1) 更新代码：git -C \"{REPO}\" pull --ff-only",
        "  2) DSH 用户重跑 install_dsh_skill.bat / install_dsh_skill.sh；冲突先核对并把旧副本移出 skills 目录备份，再重跑、重启",
        "  3) 自检：python scripts/h3av.py doctor；旧工程先查 task next，按 USAGE.md 恢复当前合同",
        "  只查有没有新版（只读、离线安全）：python scripts/h3av.py update --check",
    ]


def cmd_version(a) -> int:
    f = version_facts()
    print(f"包版本 {f['package_version'] or '-'}（通道 {f['channel']}）｜核心 {f['core_version']}"
          f"｜最低核心 {f['min_core_version']}")
    print(f"Git 基线 {f['git_commit'] or '-'}｜清单版本 {f['manifest_version'] or '-'}")
    for line in upgrade_hint():
        print("  " + line)
    if a.json:
        print(json.dumps(f, ensure_ascii=False))
    return 0


def _tela_runtime():
    """(路径, 来源, 版本文本)。只跑 `tela --version`，不启动服务、不改文件。"""
    path, source = "", ""
    for key in ("TELA_BIN", "H3AV_TELA_BIN"):
        if os.environ.get(key):
            path, source = os.environ[key], key
            break
    if not path:
        found = shutil.which("tela")
        if found:
            path, source = found, "PATH"
    if not path:
        return "", "未检测到", ""
    try:
        p = subprocess.run([path, "--version"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20)
        out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
    except Exception as exc:  # 不存在 / 无执行权限 / 超时
        return path, source, f"读取失败：{exc}"
    return path, source, out


def cmd_compat(a) -> int:
    from compat import python_status, tela_status, tela_version_from_path, version_text, version_tuple

    f = version_facts()
    py = python_status()
    path, source, raw = _tela_runtime()
    v = version_tuple(raw) or tela_version_from_path(path)
    tela = tela_status(v, path or None)
    core = version_tuple(f.get("core_version"))
    min_core = version_tuple(f.get("min_core_version"))
    core_ok = bool(core and min_core and core >= min_core)

    if a.json:
        print(json.dumps({"package": f, "python": py,
                          "tela": dict(tela, path=path or None, source=source,
                                       raw=raw or None),
                          "core_ok": core_ok}, ensure_ascii=False))
        return 0 if (not py["blocking"] and not tela["blocking"] and core_ok) else 1

    print(f"包       : {f['package_version'] or '-'}（核心 {f['core_version'] or '-'}，"
          f"最低核心 {f['min_core_version'] or '-'}"
          f"{'' if core_ok else '，低于要求'}）")
    print(f"Python   : {py['version']}（{'可用' if py['state'] == 'ok' else py['state']}；"
          f"支持 {version_text((3, 9))}+，验证到 {version_text((3, 13))}）")
    state = {"below_min": "低于最低支持", "newer_untested": "高于验证基线，未验证",
             "tested": "已验证基线", "supported": "支持范围内",
             "unknown": "版本未识别"}.get(tela["state"], tela["state"])
    print(f"Tela     : {tela['version']}（{state}；支持 {tela['min']}–{tela['tested']}）")
    if path:
        print(f"           路径 {path}（来自 {source}）")
    else:
        print("           路径 未检测到（engine=tela 的工程启动前需安装 / 设置 TELA_BIN）")
    for note in py["notes"] + tela["notes"]:
        print("  - " + note)
    return 0 if (not py["blocking"] and not tela["blocking"] and core_ok) else 1


def refresh_install_snapshot() -> bool:
    """把 installation.json 的官方版本快照对齐到仓库现状；返回是否有变化。

    快照是记账不是缓存：仓库 pull 过之后就该刷新，否则 status 永远显示旧号。
    只改这一个文件，不动 initialization.json、不重跑向导。
    """
    doc = read_json(INSTALL_FILE) or {}
    live = detect_official_version()
    if doc and (doc.get("official") or {}) == live:
        return False
    doc.update({"schema": doc.get("schema") or SCHEMA,
                "installed_at": doc.get("installed_at") or now(),
                "refreshed_at": now(),
                "official": live, "repo": str(REPO),
                "host": platform.system(), "python": sys.version.split()[0]})
    write_json(INSTALL_FILE, doc)
    return True


def _private_init_notice() -> None:
    try:
        import private_library
        info = private_library.initialize(DATA_HOME, REPO)
        if info["created"]:
            print(f"  私人创作资料库已建立: {info['root']}")
            print("  今后可直接告诉 AI：把这次经验记下来。经你确认后保存，仅本地使用。")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"  WARN 私人资料库尚未就绪（不阻断创作）: {exc}", file=sys.stderr)


def cmd_init(a) -> int:
    ensure_dirs()
    _private_init_notice()
    import tela_window_plan as tw
    host = tw.probe()
    print("本机资源（规划时重新探测） " + json.dumps(host, ensure_ascii=False))
    if INIT_FILE.is_file():
        st = read_json(INIT_FILE) or {}
        if st.get("status") == "INITIALIZED":
            if refresh_install_snapshot():
                print("已刷新安装记账（官方版本 / 提交已对齐仓库）。")
            print(f"ALREADY INITIALIZED: {INIT_FILE}")
            print("h3av status 查看状态；不会重复初始化向导。")
            return 0
    sources = skill_sources()
    winner = sources[0]["path"] if sources else str(REPO / "SKILL.md")
    init = {"schema": SCHEMA, "status": "INITIALIZED", "initialized_at": now(),
            "core_version": VERSION, "data_home": str(DATA_HOME),
            "active_skill_source": winner,
            "skill_sources": sources,
            "shadowing": bool(sources and sources[0]["scope"] == "project"
                              and any(s["scope"] == "user" for s in sources)),
            "note": "首次初始化只登记路径与权限，不扫描磁盘、不导入项目、不下载模型。"}
    write_json(INIT_FILE, init)
    write_json(INSTALL_FILE, {"schema": SCHEMA, "installed_at": now(),
                              "official": detect_official_version(),
                              "repo": str(REPO), "host": platform.system(),
                              "python": sys.version.split()[0]})
    write_json(RUNTIME_FILE, {"schema": SCHEMA, "updated_at": now(),
                              "host": "generic_skill", "hooks": "not_required", "initial_resources": host})
    write_json(PRIVACY_FILE, {"schema": SCHEMA, "access_policy": ACCESS_POLICY,
                              "disallow": ["whole_disk_scan", "auto_import_projects",
                                           "auto_download", "execute_knowledge_scripts",
                                           "auto_promote_chat_to_rule",
                                           "write_private_data_to_public_repo"]})
    if not PREFS_FILE.is_file():
        PREFS_FILE.write_text(
            "# 用户创作偏好（由用户明确确认后写入；AI 不擅自写入长期规则）\n\n"
            "profile_version: 1\n# 示例键（未启用）：output.language / camera.motivated_camera_movement\n",
            encoding="utf-8")
    if not KNOWLEDGE_MANIFEST.is_file():
        write_json(KNOWLEDGE_MANIFEST, {"schema": SCHEMA, "sources": [], "updated_at": now()})
    print("H3AV INIT OK")
    print(f"  用户数据目录: {DATA_HOME}")
    print(f"  当前生效 Skill: {winner}")
    if init["shadowing"]:
        print("  ⚠ 检测到项目级同名 Skill 可能遮蔽用户级版本：h3av skill-source 查看")
    print("  未扫描磁盘、未导入项目、未下载模型。个人知识可用 knowledge register 只读登记。")
    return 0


def cmd_status(a) -> int:
    init = read_json(INIT_FILE) or {}
    ins = read_json(INSTALL_FILE) or {}
    km = read_json(KNOWLEDGE_MANIFEST) or {}
    print("H3 AutoVideo User Runtime")
    print(f"  状态: {init.get('status', 'NOT_INITIALIZED')}")
    print(f"  数据目录: {DATA_HOME}")
    print(f"  核心版本: {init.get('core_version', '-')}")
    # 仓库版本是事实，安装快照只是初始化时的记账：先报事实，再说快照是否过期
    live = detect_official_version()
    d = snapshot_drift()
    print(f"  仓库版本: {live.get('package_version', '-')} "
          f"(通道 {live.get('channel', '-')}, commit {live.get('git_commit') or '-'})")
    if d["stale"]:
        print(f"  安装记账: {d['snapshot_version']} 是初始化时的快照，已过期"
              f"（h3av.py init 刷新；不影响构建，构建直接读仓库文件）")
    elif d["snapshot_version"]:
        print(f"  安装记账: {d['snapshot_version']}（与仓库一致）")
    else:
        print("  安装记账: 缺失（h3av.py init 补登记）")
    print(f"  生效 Skill: {init.get('active_skill_source', '-')}")
    print(f"  已登记知识源: {len(km.get('sources') or [])}")
    try:
        import private_library
        private = private_library.status(DATA_HOME, REPO)
        print(f"  私人资料库: {private['state']} | {private['root']} | 读取={private['read']} | 保存建议={'on' if private['suggest'] else 'off'}")
        if private["state"] != "READY":
            print("  旧版用户补建: python scripts/h3av.py private init（不导入或保存聊天）")
        if private["source"] == "user_home_fallback" and private["preferred_root"]:
            print(f"  已找到 CF LoRA 目录；原私人库保留，不自动迁移。新默认位置: {private['preferred_root']}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"  私人资料库待修复: {exc}")
    deps = gate_deps_state()
    if deps["ok"]:
        print("  门禁依赖: jsonschema OK")
    else:
        print(f"  门禁依赖: 缺 {', '.join(deps['missing'])}"
              f"（{deps['install']}）")
    print(f"  Hooks: 非必需（普通 Skill 独立可用）")
    f = version_facts()
    print(f"  包版本: {f['package_version'] or '-'}（通道 {f['channel']}）")
    print(f"  升级说明: python scripts/h3av.py version（给出仓库地址与升级步骤）")
    return 0 if init.get("status") == "INITIALIZED" else 1


def git_tracked_files() -> list[str] | None:
    """git 跟踪的文件（相对仓库根，正斜杠）。不是 git 工作树 / 没装 git 时返回 None。"""
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files"],
                           cwd=str(REPO), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    if r.returncode != 0:
        return None
    return [ln.strip().replace("\\", "/") for ln in (r.stdout or "").splitlines() if ln.strip()]


def manifest_coverage(mf: dict | None = None) -> dict:
    """清单与「git 跟踪的文件」的差集：漏登记 / 已失效条目。

    0.19.1 曾把清单从 538 补到 644；2026-12-14 又漂了 16 个文件。手工登记注定漏，
    所以这里给出机器可读的差集，doctor 与测试都用它，不再靠人记得。
    """
    mf = mf if mf is not None else (read_json(PACKAGE_MANIFEST) or {})
    listed = {f["path"] for f in mf.get("files") or [] if f.get("path")}
    tracked = git_tracked_files()
    if tracked is None:
        return {"available": False, "missing": [], "orphan": []}
    track = {p for p in tracked if p != "PACKAGE_MANIFEST.json"}
    return {"available": True,
            "missing": sorted(track - listed),
            "orphan": sorted(listed - track)}


def cmd_test(a) -> int:
    """Small, offline smoke of the current public CLI; not full product acceptance."""
    import tempfile

    if cmd_manifest(argparse.Namespace(check=True)):
        print("SMOKE FAILED: package manifest")
        return 1
    manifest = read_json(PACKAGE_MANIFEST) or {}
    try:
        for row in manifest["files"]:
            path = REPO / row["path"]
            if path.suffix == ".py":
                compile(path.read_bytes(), str(path), "exec")
    except (OSError, SyntaxError, ValueError, KeyError) as exc:
        print(f"SMOKE FAILED: source syntax: {exc}", file=sys.stderr)
        return 1

    try:
        with tempfile.TemporaryDirectory(prefix="h3av-smoke-") as temp:
            scratch = Path(temp)
            project = scratch / "project"
            env = dict(os.environ, H3AV_HOME=str(scratch / "home"),
                       H3_PRIVATE_ROOT=str(scratch / "private"),
                       H3_SKILLPACK_ROOT=str(REPO), PYTHONUTF8="1",
                       PYTHONDONTWRITEBYTECODE="1")

            def call(*args, expected=0, as_json=False, raw=False):
                proc = subprocess.run(
                    [sys.executable, str(REPO / "scripts/h3av.py"), *map(str, args)],
                    cwd=REPO, env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=60)
                if proc.returncode != expected:
                    raise RuntimeError(f"{args}: expected exit {expected}, got {proc.returncode}\n"
                                       + proc.stdout[-2000:] + proc.stderr[-2000:])
                print(f"OK {args[0]} {args[1] if len(args) > 1 else ''}")
                return json.loads(proc.stdout) if as_json else proc.stdout if raw else None

            import runpy
            import jsonschema
            # Decision navigation uses a single discovery projection, not a second resolver.
            from types import SimpleNamespace as ContextArgs
            import capability_engine as context_engine
            review = {"required_comparisons": {"model": ["M2"], "sampling": ["S2"]},
                      "models": [{"id": "M2"}], "other_models": [], "sampling": [{"id": "S2"}],
                      "shared_controls": [], "questions": [], "knowledge": "guide", "limits": []}
            job = {k: None for k in ("model", "workflow", "route_mode", "execution_conditions",
                    "continuity_review", "lora_review", "audio_file", "ref_files", "render_strategy",
                    "window_plan_request", "runtime_requirements", "effective_parameters")}
            job.update(expected={"model": "M1", "sampling": "S1"}, strategy_review=review, model_binding_errors=[])
            context = {"view": "job", "job_id": "S01", "engine": "tela", "mode": "drama",
                       "discovery_sha256": "fixture", "required_axes": ["model", "sampling"],
                       "platform_evidence": "unknown", "job": job, "next": "compare",
                       "platform_snapshot": {}, "requests": [], "resolution": [], "request_scopes": {},
                       "project_blockers": [], "resolution_warnings": []}
            args = ContextArgs(project=scratch, catalog=context_engine.CATALOG_PATH, platform_report=None, section="model")
            head, view = context_engine.decision_context_view(context, args)
            if (head["required_comparisons"] != review["required_comparisons"] or view["models"] != review["models"]
                    or view["discovery_sha256"] != context["discovery_sha256"] or "job" in view
                    or context["job"] != job or not head["section_queries"].get("conditions")):
                raise RuntimeError("decision section lost source evidence or changed full discovery")
            args.section = None
            _, full = context_engine.decision_context_view(context, args)
            if full != context:
                raise RuntimeError("full decision context changed existing fields")
            model_schema = read_json(REPO / "schemas/model-profile.schema.json")
            import setup_comfyui as setup
            from platform_readiness import assess_cf
            portable = scratch / "portable"
            cf = portable / "ComfyUI"
            plugin = cf / "custom_nodes" / "ComfyUI-KJNodes"
            plugin.mkdir(parents=True)
            (cf / "main.py").touch()
            if setup.find_comfy_root(str(portable)) != cf.resolve():
                raise RuntimeError("Portable ComfyUI was not recognized")
            for mode in ("dance", "drama"):
                ui = REPO / f"templates/{mode}-default-workflow/工作流-ui.json"
                rows = setup.plugin_inventory(cf, setup.workflow_nodes([ui]))
                if {x["name"] for x in rows} != set(setup.PLUGINS):
                    raise RuntimeError(f"Missing plugin mapping for {mode}")
                if not any(x["state"] == "inspect" for x in rows):
                    raise RuntimeError("Empty plugin directory reported as installed")
            (plugin / "__init__.py").touch()
            api = scratch / "api.json"
            api.write_text(json.dumps({"1": {"class_type": "VHS_LoadVideo"},
                                       "2": {"class_type": "UnknownNode"}}), encoding="utf-8")
            plan = setup.build_plan(cf, "nvidia", False, "plugins", kinds=setup.workflow_nodes([api]))
            missing = plan["missing"]
            if (missing["comfy"] or missing["models"] or
                    [x["name"] for x in missing["plugins"]] != ["comfyui-videohelpersuite"]):
                raise RuntimeError("Plugin-only setup exceeded workflow scope")
            check = assess_cf({"nodes": [{"node": "1", "class_type": "VHS_LoadVideo"},
                                         {"node": "2", "class_type": "UnknownNode"}]},
                              {"object_info": {"LoadImage": {}}, "devices": ["test"]})
            if (check["state"] != "blocked" or check["node_hints"][0]["url"] != missing["plugins"][0]["url"]
                    or "url" in check["node_hints"][1]):
                raise RuntimeError("Incorrect missing-node guidance")
            print("OK ComfyUI plugin scope, portable path and missing-node diagnostics")

            import analyze_workflow
            schema = read_json(REPO / "schemas/workflow-analysis.schema.json")
            if set(setup.PLUGINS) != set(setup.PLUGIN_NODES) or len(setup.plugin_inventory(cf)) != 4:
                raise RuntimeError("Workflow-specific plugins leaked into default setup")
            for mode in ("dance", "drama"):
                src = REPO / f"templates/{mode}-default-workflow/工作流-ui.json"
                result = analyze_workflow.intake(src, scratch / ("intake-" + mode))
                jsonschema.validate(result, schema)
                if result["video_map_draft"].get("prompt", {}).get("field") != "value":
                    raise RuntimeError("Prompt binding does not match converted UI")
            graph = {
                "p": {"class_type": "CR Prompt Text", "inputs": {"prompt": "draft"}},
                "c": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": ["p", 0]}},
                "x": {"class_type": "LoraLoaderBypassModelOnly", "inputs": {
                    "lora_name": "test.safetensors", "strength_model": 0.25}},
                "v": {"class_type": "SaveVideo", "inputs": {"video": ["c", 0], "test": ["x", 0]}},
                "unused": {"class_type": "LoadImage", "inputs": {"image": "unused.png"}}}
            api.write_text(json.dumps(graph), encoding="utf-8")
            report = analyze_workflow.intake(api, scratch / "external")
            jsonschema.validate(report, schema)
            if (report["inputs"]["image"]["available"] or report["workflow"]["analysis_status"] != "blocked"
                    or report["video_map_draft"]["prompt"]["node"] != "p"
                    or report["lora_bindings"] != [("test.safetensors", 0.25, None)]):
                raise RuntimeError("Incorrect external workflow bindings")
            for kind in ("MiniMaxH3PromptEnhancerT8", "ThirdPartyPromptOptimizer"):
                graph["t"] = {"class_type": kind, "inputs": {"prompt": ["p", 0]}}
                graph["c"]["inputs"]["prompt"] = ["t", 0]
                api.write_text(json.dumps(graph), encoding="utf-8")
                try:
                    analyze_workflow.intake(api, scratch / "rejected")
                except ValueError as exc:
                    if "E_CF_PROMPT_REWRITE" not in str(exc) or setup.plugin_for_node(kind):
                        raise
                else:
                    raise RuntimeError("Prompt optimization plugins must not be integrated")
            del graph["t"]
            graph["c"]["inputs"]["prompt"] = ["p", 0]
            graph["v2"] = graph["v"]
            api.write_text(json.dumps(graph), encoding="utf-8")
            try:
                analyze_workflow.intake(api, scratch / "ambiguous")
            except ValueError as exc:
                if "--output-node" not in str(exc):
                    raise
            else:
                raise RuntimeError("Ambiguous output accepted")
            print("OK UI/API workflow intake, output paths and LoRA evidence")
            import tela_quality_probe as probe
            matrix = probe.plan(REPO, {"engine": "tela", "scenes": [
                {"id": "S01", "seconds": 2}, {"id": "S03", "seconds": 14.68}]}, 336)
            base = matrix["cases"]["base"]
            if (matrix["longest"]["frames"] != 362 or base["frames"] != 56
                    or (base["width"], base["height"]) != (736, 1344)):
                raise RuntimeError("Tela calibration geometry mismatch")
            for name, keys in (("1p2mp", {"width", "height"}), ("decode-fp16", {"quant"}), ("spark-off", {"spark"})):
                if {k for k, v in matrix["cases"][name].items() if v != base[k]} != keys:
                    raise RuntimeError("Tela calibration changed multiple controls")
            try:
                probe.plan(REPO, {}, 0)
            except ValueError as exc:
                if "seed" not in str(exc):
                    raise
            else:
                raise RuntimeError("Tela CLI seed zero accepted")
            print("OK Tela calibration scope, timing and fixed seed")
            models = runpy.run_path(str(REPO / "tools/model_plan.py"))
            catalog = models["load_catalog"]()
            cf_ids = {p["id"] for p in models["candidate_profiles"](catalog, "comfyui", {}, include_unverified=True)}
            for profile in catalog["profiles"]:
                jsonschema.validate(profile, model_schema)
                if profile["family"] == "pih3":
                    issues = models["profile_problems"](profile, "comfyui", allow_unverified=True)
                    if profile["id"] in cf_ids or not any(i["code"] == "E_MODEL_ENGINE_UNAVAILABLE" for i in issues):
                        raise RuntimeError("Tela-only model exposed to ComfyUI")
            print("OK ComfyUI model scope")

            # Exercise actual transport serialization without starting Tela or loading a model.
            runner = runpy.run_path(str(REPO / "runner/run_all.py"))
            # Exercise the actual build/runner timeline-grid contract. No vision model.
            build_ns = runpy.run_path(str(REPO / "templates/build.py"))
            runtime_entries = build_ns["_runtime_ref_entries"]
            scenes = [{"id": "S01", "seconds": 3.0}, {"id": "S02", "seconds": 3.0}]
            spec = {"source_job": "S01", "capture": {"mode": "timeline_grid", "points": [0.2, 1.0, 2.4]},
                    "authority": ["scene_layout"], "required": True}
            entries, errs = runtime_entries({"runtime_refs": [spec]}, scenes, 1, "S02", lambda i: f"ref_image_{i}")
            if errs or len(entries) != 1 or entries[0]["capture"]["points"] != [0.2, 1.0, 2.4]:
                raise RuntimeError("timeline grid did not preserve one slot and planned times")
            for bad in ([0, 0], [1, 0], [3], [i / 10 for i in range(10)]):
                _, errs = runtime_entries({"runtime_refs": [{**spec, "capture": {"mode": "timeline_grid", "points": bad}}]},
                                          scenes, 1, "S02", lambda i: f"ref_image_{i}")
                if not errs:
                    raise RuntimeError("timeline grid accepted invalid times")
            _, errs = runtime_entries({"runtime_refs": [{**spec, "pin_start": True}]}, scenes, 1, "S02", lambda i: f"ref_image_{i}")
            if not errs:
                raise RuntimeError("timeline grid allowed native pin")
            import drama_state
            example = read_json(REPO / "examples/drama/drama-plan.example.json")
            if any(req["source_review_required"] for req in drama_state.seam_requirements(example).values()):
                raise RuntimeError("AI visual review still required before generation")
            # Test authored state and source capture projection, not image content.
            from build_drama_job_context import planned_capture_visibility
            source_plan = {"S01": {"duration": 3.0, "intervals": [
                {"start": 0, "end": 1, "shot_id": "SH1", "frame_subjects": []},
                {"start": 1, "end": 3, "shot_id": "SH2", "frame_subjects": ["A"]}]}}
            ref_map = {"per_segment": {"S02": {"runtime_refs": [
                {"source_job": "S01", "capture": {"mode": "timeline_grid", "points": [0.5, 1, 3]}},
                {"source_job": "S01", "capture": {"mode": "end"}},
                {"source_job": "S00", "capture": {"mode": "start"}}]}}}
            evidence = planned_capture_visibility(ref_map, source_plan)["S02"]
            if ([r["planned_frame_subjects"] for r in evidence[0]["captures"]] != [[], ["A"], None]
                    or evidence[1]["captures"][0]["planned_frame_subjects"] != ["A"]
                    or evidence[2]["captures"][0]["planned_frame_subjects"] is not None):
                raise RuntimeError("capture visibility confused planned empty, visible and unknown")
            world = {"blocking": {"state_timeline": [
                {"at": 0, "state_id": "W1", "characters": [{"character_id": "A", "eye_state": "closed"}], "props": []},
                {"at": 2, "state_id": "W2", "characters": [{"character_id": "A", "eye_state": "open"}], "props": []}]}}
            spans = drama_state.job_world_state(world, 1, 3)
            if [(r["start"], r["end"], r["characters"][0]["eye_state"]) for r in spans] != [(0, 1, "closed"), (1, 2, "open")]:
                raise RuntimeError("persistent world-state projection lost an authored transition")
            print("OK authored world state and planned capture visibility")
            # Exercise actual confirmation code with local byte fixtures, no vision or GPU.
            from types import SimpleNamespace
            import hashlib
            confirm = runner["check_user_source_confirmation"]
            snapshot = runner["confirmation_plan_snapshot"]
            namespace = confirm.__globals__
            original_base = namespace["BASE"]
            confirmation_root = scratch / "confirmation"
            confirmation_root.mkdir()
            try:
                namespace["BASE"] = confirmation_root
                plan_path = confirmation_root / "task/drama/drama-plan.json"
                plan_path.parent.mkdir(parents=True)
                plan_path.write_text(json.dumps({"scenes": [{"jobs": [
                    {"job_id": "S01"}, {"job_id": "S02", "continuity_anchor": {
                        "require_user_source_confirmation": True}}]}]}), encoding="utf-8")
                rr_path = confirmation_root / "reference-resolution.json"
                rr = {"segments": {"S02": {"continuity": {"source_job": "S01",
                      "user_source_confirmation_required": True}}}}
                rr_path.write_text(json.dumps(rr), encoding="utf-8")
                digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
                rr_digest = digest(rr_path)
                plan_snapshot = snapshot("drama")
                source = confirmation_root / "source.mp4"
                source.write_bytes(b"source fixture A")
                state = SimpleNamespace(data={"scene:S01": {
                    "status": "completed", "file": "source.mp4"}})
                target = {"id": "S02"}
                confirm(target, {}, state, None, None, snapshot("dance"))
                def rejected():
                    try:
                        confirm(target, rr, state, rr_path, rr_digest, plan_snapshot)
                    except RuntimeError:
                        return
                    raise RuntimeError("user confirmation invalid state accepted")
                rejected()
                receipt = confirmation_root / "review/seams/S02.json"
                receipt.parent.mkdir(parents=True)
                evidence = {"schema": "film-seam/v1", "source_job": "S01",
                    "target_job": "S02", "source_sha256": digest(source),
                    "plan_sha256": digest(plan_path), "reference_resolution_sha256": rr_digest,
                    "source_verdict": "accepted"}
                receipt.write_text(json.dumps(evidence), encoding="utf-8")
                rejected()
                evidence["user_source_confirmation"] = {"status": "confirmed",
                    "source_sha256": digest(source), "reason": "synthetic test fixture"}
                receipt.write_text(json.dumps(evidence), encoding="utf-8")
                confirm(target, rr, state, rr_path, rr_digest, plan_snapshot)
                source.write_bytes(b"source fixture B")
                rejected()
                source.write_bytes(b"source fixture A")
                rr_path.write_text(json.dumps(rr) + " ", encoding="utf-8")
                rejected()
                rr_path.write_text(json.dumps(rr), encoding="utf-8")
                plan_path.write_text(plan_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
                rejected()
            finally:
                namespace["BASE"] = original_base
            print("OK explicit user confirmation, stale evidence and route isolation")
            ff, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
            if ff and probe:
                renderer = runner["render_timeline_grid"]
                grid_video = scratch / "grid-source.mp4"
                proc = subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                                       "testsrc2=size=160x90:rate=24", "-t", "3", "-c:v", "mpeg4",
                                       "-threads", "1", str(grid_video)], capture_output=True, timeout=30)
                if proc.returncode:
                    raise RuntimeError("test video creation failed")
                for n in (1, 4, 9):
                    image = scratch / f"grid-{n}.png"
                    renderer(grid_video, image, [i / 4 for i in range(n)], ff, probe)
                    if not image.is_file():
                        raise RuntimeError("timeline grid output missing")
                print("OK timeline reference grid 1/4/9, real FFmpeg")
            else:
                print("NOT_RUN: real FFmpeg grid smoke (ffmpeg/ffprobe unavailable)")
            print("OK timeline grid slots, time range, pin exclusion and no visual gate")
            tela_build = runner["tela_build"]
            for route in ("ref2va", "fl2va"):
                graph = read_json(REPO / f"templates/tela/tela-video-{route}.json")
                inputs = graph["1"]["inputs"]
                expected = inputs.copy()
                request = tela_build(graph, str, str)
                if inputs != expected:
                    raise RuntimeError("Tela sampling changed the original template")
                argv, body = request["argv"], request["body"]
                if route == "ref2va":
                    knots = inputs["knots"]
                    if ("--steps" in argv or "steps" in body or "--knots" not in argv
                            or argv[argv.index("--knots") + 1] != knots
                            or any(o.startswith("steps=") for o in body.get("options", []))
                            or "knots=" + knots not in body.get("options", [])):
                        raise RuntimeError("Tela Ref2VA: explicit knots lost or overridden by steps")
                    inputs["steps"] += 1
                    try:
                        tela_build(graph, str, str)
                    except ValueError as exc:
                        if "knots" not in str(exc):
                            raise
                    else:
                        raise RuntimeError("Tela Ref2VA: incompatible steps and knots accepted")
                elif ("--steps" not in argv or argv[argv.index("--steps") + 1] != str(inputs["steps"])
                      or body.get("steps") != inputs["steps"]):
                    raise RuntimeError("Tela FL2VA: steps lost without explicit knots")
            print("OK Tela CLI/HTTP sampling parameters")
            video = dict(codec_type="video", codec_name="h264", pix_fmt="yuv420p",
                         r_frame_rate="24/1", avg_frame_rate="24/1", time_base="1/12288",
                         extradata_hash="hash", start_time="0", duration="1", nb_frames="24")
            compatible = runner["_copyable_tela_streams"]
            if not compatible([[video], [video]], 24):
                raise RuntimeError("Tela: identical video tracks rejected")
            for changed in (dict(time_base="1/90000"), dict(extradata_hash="other"),
                            dict(avg_frame_rate="15/1"), dict(start_time="0.01"), dict(nb_frames="23")):
                if compatible([[video], [dict(video, **changed)]], 24):
                    raise RuntimeError(f"Tela: unsafe direct merge accepted {changed}")
            sample = REPO / "tools/intro-video-vf/out/final.mp4"
            if shutil.which("ffmpeg") and shutil.which("ffprobe") and sample.is_file():
                def packets(path):
                    return subprocess.check_output([
                        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_packets",
                        "-show_data_hash", "sha256", "-show_entries", "packet=data_hash",
                        "-of", "csv=p=0", str(path)]).splitlines()

                join = runner["_copy_tela_video"]
                join.__globals__["LOG_FILE"] = scratch / "merge.log"
                streams, _ = runner["_merge_streams"](sample)
                fps = round(int(streams[0]["nb_frames"]) / float(streams[0]["duration"]))
                merged = scratch / "merged.mp4"
                original = packets(sample)
                if (not original or not compatible([streams, streams], fps)
                        or not join("ffmpeg", [sample, sample], merged, [streams, streams], fps)
                        or packets(merged) != original * 2):
                    raise RuntimeError("Tela: video packets or timing changed during merge")
                print("OK Tela MP4 video packet hashes and timing")
            else:
                print("SKIP Tela MP4 integration (requires ffmpeg, ffprobe and repository sample)")
            call("capability", "list", "--json", as_json=True)
            detail = call("capability", "list", "--id", "sampling.sigma_schedule", as_json=True)
            rows = detail.get("results") or []
            if len(rows) != 1 or rows[0].get("capability", {}).get("id") != "sampling.sigma_schedule":
                raise RuntimeError("targeted capability lookup did not return the registered ID")
            for route in ("dance", "drama", "motion_transfer"):
                project = scratch / route
                call("project", "create", project, "--template", route,
                     "--scope", "prompts", "--engine", "auto", "--no-register", "--json")
                if not (project / "project.manifest.json").is_file():
                    raise RuntimeError(f"{route}: project create did not write manifest")
                output = call("task", "next", project, "--json", raw=True)
                result = json.loads(output)
                # Simulate the actual host line cap, then decode the first JSON member.
                truncated = "\n".join(output.splitlines()[:80])
                key, pos = json.JSONDecoder().raw_decode(truncated, truncated.index('"agent_head"'))
                front, _ = json.JSONDecoder().raw_decode(truncated, truncated.index(":", pos) + 2)
                if key != "agent_head" or front != result.get("agent_head") or not front.get("read_source"):
                    raise RuntimeError("head-limited tool output lost actionable navigation")
                if result.get("action") != "READ" or result.get("stage") != "intake":
                    raise RuntimeError(f"{route}: fresh project did not request intake: {result}")
                recovery = result.get("recovery_context") or {}
                identity = recovery.get("sections", {}).get("project_identity", {}).get("value", {})
                if (identity.get("mode") != route or recovery.get("value_bytes", 16385) > 16384
                        or "current_stage" in identity):
                    raise RuntimeError(f"{route}: recovery did not expose current project identity safely")
                if not any(row["artifact_id"] == "prompts" for row in recovery.get("artifacts", [])):
                    raise RuntimeError(f"{route}: recovery missing registered route artifact navigation")
                head = result.get("agent_head") or {}
                if head.get("action") != result.get("action") or not head.get("section_queries", {}).get("sources"):
                    raise RuntimeError("task next missing actionable front navigation")
                section = call("task", "next", project, "--json", "--section", "recovery", as_json=True)
                if not section.get("recovery_context") or "stage_context" in section:
                    raise RuntimeError("task next recovery section mixed unrelated bulk sources")
                context = result.get("stage_context") or {}
                if not context.get("source_pages") or context.get("source_bytes", 0) > 32768:
                    raise RuntimeError(f"{route}: task next did not expose bounded source context")
                opened = call("reading", "open", "--project", project, "--stage", "intake", as_json=True)
                card = opened.get("execution_card") or {}
                if (opened.get("mode") != "execution_card" or not card.get("sources_index")
                        or card.get("source_bytes", 0) > 4096):
                    raise RuntimeError(f"{route}: reading open did not return bounded execution card")
                ctx_opened = call("reading", "open", "--project", project, "--stage", "intake",
                                  "--context", as_json=True)
                if not (ctx_opened.get("stage_context") or {}).get("source_pages"):
                    raise RuntimeError(f"{route}: reading open --context did not expose source context")
                resumed = call("reading", "open", "--project", project, "--stage", "intake", as_json=True)
                if resumed.get("mode") != "resume" or not resumed.get("recovery"):
                    raise RuntimeError(f"{route}: repeated reading open did not return resume summary")
                metadata = call("task", "next", project, "--json", "--metadata-only", as_json=True)
                if metadata.get("stage_context") is not None or metadata.get("recovery_context") is not None:
                    raise RuntimeError(f"{route}: metadata-only query unexpectedly emitted source/recovery content")
                result = call("reading", "verify", "--project", project, "--stage", "intake",
                              "--json", as_json=True)
                if result.get("status") != "PASS":
                    raise RuntimeError(f"{route}: current intake receipt not verified: {result}")
                for command in ("build", "run"):
                    result = call(command, "--project", project, "--preflight-only",
                                  "--json", expected=1, as_json=True)
                    if not any(issue.get("code") == "E_DELIVERY_SCOPE_BLOCKED"
                               for issue in result.get("issues", [])):
                        raise RuntimeError(f"{route}/{command}: prompts scope not enforced: {result}")
            # Exercise cursor pagination with actual CLI output and compare verbatim bytes.
            source_path = "skills/story-developer/SKILL.md"
            chunks = []
            cursor = None
            while True:
                page_args = ["reading", "page", "--skill", "story-developer", "--path", source_path,
                             "--text", "--max-lines", "12"]
                if cursor:
                    page_args += ["--cursor", cursor]
                page = call(*page_args, raw=True)
                header, _, remainder = page.partition("\n")
                metadata = json.loads(header)
                cursor = metadata.get("next_cursor")
                if cursor:
                    _, _, remainder = remainder.partition("\n")
                chunks.append(remainder)
                if len(page.splitlines()) > 80 or len(chunks) > 100:
                    raise RuntimeError("bounded reading text exceeded host line cap or did not terminate")
                if not cursor:
                    break
            if "".join(chunks) != (REPO / source_path).read_text(encoding="utf-8"):
                raise RuntimeError("reading cursor skipped or duplicated source text")
            unknown = scratch / "unknown-route"
            unknown.mkdir()
            result = call("task", "next", unknown, "--json", "--section", "repair", as_json=True)
            if result.get("action") != "ROUTE" or not result["agent_head"]["section_queries"].get("repair") or not result.get("guide"):
                raise RuntimeError("unknown route lost actionable repair navigation")
            # Explicit adopted chains reuse the search index, excluding mere candidates.
            import reading_receipt as motion_reading
            comp = {"segments": [{"id": "SEG01", "motions": [
                {"id": "M01", "chain": "A13", "source": {"candidates": ["N2"]}},
                {"id": "M02", "origin": "original"}, {"id": "M03", "chain": "A13"}]}]}
            entries = motion_reading.adopted_motion_sources(comp, include_text=True)
            if len(entries) != 1 or entries[0]["chain_id"] != "A13" or len(entries[0]["used_at"]) != 2:
                raise RuntimeError("adopted motion source confused candidates or duplicate use")
            plan = motion_reading.adopted_motion_sources(comp)
            if plan != [{k: v for k, v in entries[0].items() if k != "text"}] or not entries[0]["text"]:
                raise RuntimeError("adopted motion source evidence differs from original entry")
            if motion_reading.adopted_motion_sources({"segments": [{"motions": [{"origin": "original"}]}]}):
                raise RuntimeError("original movement acquired a fabricated library source")
            # Declared source material is not implicitly sent to an external reviewer.
            import importlib.util
            packet_spec = importlib.util.spec_from_file_location("_smoke_material_packet",
                REPO / "dance-quality-system/build_review_request.py")
            packet_module = importlib.util.module_from_spec(packet_spec)
            packet_spec.loader.exec_module(packet_module)
            import hashlib
            source_file = scratch / "original-script.txt"
            source_file.write_bytes(b"actual user script\r\n")
            source_row = {"path": source_file.name, "source_id": "script1", "content_class": "text",
                          "availability": "PRESENT", "source_sha256": hashlib.sha256(b"actual user script\n").hexdigest()}
            fake_basis = {"material_read_plan": [source_row]}
            access, content = packet_module.material_review_inputs(scratch, fake_basis, {})
            if content or access[0]["packet_content"] != "HASH_ONLY":
                raise RuntimeError("external review unexpectedly attached declared source text")
            access, content = packet_module.material_review_inputs(scratch, fake_basis, {}, include_source_text=True)
            if content != {source_file.name: "actual user script\n"} or access[0]["packet_content"] != "IN_DECLARED_SOURCE_TEXT":
                raise RuntimeError("explicit source review lost original text")
            source_file.write_text("changed", encoding="utf-8")
            try:
                packet_module.material_review_inputs(scratch, fake_basis, {}, include_source_text=True)
            except ValueError:
                pass
            else:
                raise RuntimeError("external review accepted stale original source")
            # Exercise the real independent-review subprocess transport with a
            # deterministic test adapter, not a model or artistic acceptance.
            review_project = scratch / "review-transport"
            (review_project / "task/drama").mkdir(parents=True)
            (review_project / "prompts").mkdir()
            (review_project / "task/creative_context.json").write_text("{}", encoding="utf-8")
            (review_project / "task/drama/drama-plan.json").write_text(
                '{"scenes":[{"jobs":[{"job_id":"S01"},{"job_id":"S02"}]}]}', encoding="utf-8")
            (review_project / "task/episode-master.md").write_text("Two shots, one scene.", encoding="utf-8")
            (review_project / "prompts/job01.md").write_text("## H3 BODY\n[Shot 1] First shot", encoding="utf-8")
            adapter = scratch / "review_adapter.py"
            adapter.write_text(
                "import json,sys\n"
                "r=json.load(sys.stdin)\n"
                "assert len(r['prompts']) == 2 and 'design_sources' not in r and r['role']=='prompt_art_review/v1'\n"
                "assert 'call_id' in r and 'g1_status' not in r\n"
                "print(json.dumps(dict(g2_status='FIX',g3_status='PASS',"
                "g2_coverage=['prompts/job01.md'],g2='job01: test evidence',g3='test seam evidence',art_review='test advice')))\n",
                encoding="utf-8")
            args = ("review", "audit", "--project", review_project, "--route", "drama",
                    "--reviewer-command", sys.executable, adapter)
            missing = call(*args, expected=3, as_json=True)
            if missing["status"] != "NOT_RUN" or (review_project / "task/prompt-audit.md").exists():
                raise RuntimeError("partial prompt set entered independent whole-work review")
            (review_project / "prompts/job02.md").write_text("## H3 BODY\n[Shot 1] Second shot", encoding="utf-8")
            observed = call(*args, expected=1, as_json=True)
            if (observed["G1"] != "NOT_RUN" or observed["G2"] != "FIX"
                    or observed["status"] != "REVIEW_REQUIRED"
                    or (review_project / "task/reviews/receipt.json").exists()):
                raise RuntimeError("review transport fabricated approval or film receipt")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"SMOKE FAILED: {exc}", file=sys.stderr)
        return 1
    print("SMOKE OK: manifest, Python syntax, targeted capability lookup, three video route scaffolds, "
          "stage source registration and delivery-scope boundary. "
          "No model inference, platform or creative-quality acceptance was performed.")
    return 0


def cmd_manifest(a) -> int:
    """把清单与工作树对齐：补登记 git 跟踪但没登记的文件，删掉已不存在的条目。

    以前这里只重算已有条目的指纹，不收录新文件——于是新文件永远进不了清单，
    doctor 校验不到它们，`--check` 也看不出来。现在默认同步，`--check` 只报告。
    """
    mf = read_json(PACKAGE_MANIFEST) or {}
    files = mf.get("files") or []
    if not files:
        print("FAIL 没有 PACKAGE_MANIFEST.json 或 files 为空")
        return 1

    by_path = {f["path"]: f for f in files if f.get("path")}
    changed, missing, added, dropped = [], [], [], []

    for path, f in list(by_path.items()):
        p = REPO / path
        if not p.is_file():
            dropped.append(path)
            del by_path[path]
            continue
        n, h = manifest_hash(p)
        if n != f.get("bytes") or h != f.get("sha256"):
            f["bytes"], f["sha256"] = n, h
            changed.append(path)

    cov = manifest_coverage(mf)
    if cov["available"]:
        for path in cov["missing"]:
            p = REPO / path
            if not p.is_file():
                continue
            n, h = manifest_hash(p)
            by_path[path] = {"path": path, "bytes": n, "sha256": h}
            added.append(path)

    out = sorted(by_path.values(), key=lambda e: e["path"])
    print(f"清单：已有 {len(files)} 条 → 同步后 {len(out)} 条"
          f"（改 {len(changed)} / 新增 {len(added)} / 删除 {len(dropped)}）")
    for c in changed[:20]:
        print(f"  updated {c}")
    for c in added[:20]:
        print(f"  added   {c}")
    for c in dropped[:20]:
        print(f"  dropped {c}")
    if not cov["available"]:
        print("  WARN 不是 git 工作树或没有 git：只重算了已有条目，没有做收录/删除对齐")

    if getattr(a, "check", False):
        bad = changed or added or dropped
        return 1 if bad else 0

    files = out
    mf["files"] = files
    mf["file_count"] = len(files)
    v = read_json(VERSION_FILE) or {}          # 版本号只有一个权威：VERSION.json
    if v.get("package_version"):
        mf["version"] = v["package_version"]
        mf["package_version"] = v["package_version"]  # 兼容仍读旧字段的外部工具
    write_json(PACKAGE_MANIFEST, mf)
    print(f"清单已写回：{len(files)} 条，版本 {mf.get('version')}")
    return 0


def cmd_doctor(a) -> int:
    problems = []
    deps = gate_deps_state()
    if not deps["ok"]:
        problems.append(f"门禁依赖缺失 {', '.join(deps['missing'])}；{deps['install']}")
    for d in DIRS:
        if not d.is_dir():
            problems.append(f"缺失目录: {d}")
        elif not os.access(d, os.W_OK):
            problems.append(f"不可写: {d}")
    if not INIT_FILE.is_file():
        problems.append("未初始化: python scripts/h3av.py init")
    if not INSTALL_FILE.is_file():
        problems.append("缺失 installation.json")
    km = read_json(KNOWLEDGE_MANIFEST) or {}
    for s in km.get("sources") or []:
        p = Path(s.get("path") or "")
        if not p.exists():
            problems.append(f"知识源不可达: {p}")
        if any(h in str(p).lower() for h in SECRET_HINTS):
            problems.append(f"知识源命中禁读路径: {p}")
    mf = read_json(PACKAGE_MANIFEST) or {}
    # 版本号一致性：VERSION.json 是唯一权威，清单必须跟着它
    vj = read_json(VERSION_FILE) or {}
    pv, mv = vj.get("package_version"), mf.get("version")
    if not pv:
        problems.append("缺失 VERSION.json 的 package_version")
    elif mv and pv != mv:
        problems.append(f"版本号不一致：VERSION.json {pv} / PACKAGE_MANIFEST.json {mv}"
                        f"（跑一次 h3av.py manifest 同步）")
    if pv and not re.match(r"^\d+\.\d+\.\d+$", str(pv)):
        problems.append(f"VERSION.json 的 package_version 不是 X.Y.Z：{pv}")
    min_core = vj.get("min_core_version")
    if min_core and _ver_tuple(str(min_core)) > _ver_tuple(VERSION):
        print(f"  WARN 本包要求核心 ≥ {min_core}，当前核心 {VERSION}")
    d = snapshot_drift()
    if d["stale"]:
        print(f"  WARN 安装记账过期：初始化快照 {d['snapshot_version']}，仓库当前 "
              f"{d['current_version']}（h3av.py init 刷新；不影响构建）")
    no_hash = [f["path"] for f in mf.get("files", []) if "sha256" not in f]
    drift = []
    for f in mf.get("files", []):
        if not f.get("sha256") or f["path"] == "PACKAGE_MANIFEST.json":
            continue  # self-referential hash cannot be stable by construction
        p = REPO / f["path"]
        if p.is_file() and manifest_hash(p)[1] != f["sha256"]:
            drift.append(f["path"])
    if no_hash:
        print(f"  提示: {len(no_hash)} 个清单条目尚无 sha256")
    for d in drift[:12]:
        print(f"  WARN 官方文件与版本指纹不符（本地修改?）: {d}")
    if drift:
        print(f"  共 {len(drift)} 个文件指纹不符；更新器不会覆盖它们。")
        if getattr(a, "strict", False):
            problems.append(f"{len(drift)} 个文件与清单指纹不符（--strict）")
    cov = manifest_coverage(mf)
    if cov["available"]:
        if cov["missing"]:
            problems.append(f"{len(cov['missing'])} 个 git 跟踪文件没登记进清单"
                            f"（跑 h3av.py manifest 同步）：" + ", ".join(cov["missing"][:5])
                            + (" …" if len(cov["missing"]) > 5 else ""))
        if cov["orphan"]:
            problems.append(f"{len(cov['orphan'])} 条清单条目已不在 git 跟踪里"
                            f"（跑 h3av.py manifest 清理）：" + ", ".join(cov["orphan"][:5]))
    for p in problems:
        print("  FAIL " + p)
    f = version_facts()
    print(f"  版本 {f['package_version'] or '-'}（通道 {f['channel']}）｜清单 {f['manifest_version'] or '-'}"
          f"｜仓库 {f['repo']}")
    print(f"DOCTOR {'OK' if not problems else 'FAILED'}: {len(problems)} issue(s)")
    return 1 if problems else 0


def cmd_install_dsh(a) -> int:
    """Install discoverable cards and their local references, never overwrite edits.

    The source repository remains authoritative; host copies are convenience
    files. Preflight conflicts across the complete set before copying anything.
    """
    host = (Path.home() / ".dsh" / "skills").resolve()
    root_name = "h3-autovideo-skillpack"
    source_dirs = [(root_name, REPO)]
    source_dirs.extend((p.parent.name, p.parent) for p in sorted((REPO / "skills").glob("*/SKILL.md")))
    audio = REPO / "tools/audio-lyric-splitter"
    if (audio / "SKILL.md").is_file():
        source_dirs.append((audio.name, audio))
    names = [name.casefold() for name, _ in source_dirs]
    if len(names) != len(set(names)):
        print("INSTALL INCOMPLETE: duplicate skill names", file=sys.stderr)
        return 1

    planned = {}
    try:
        for name, source in source_dirs:
            target = host / name
            planned[target / "SKILL.md"] = (source / "SKILL.md").read_bytes()
            planned[target / "SKILLPACK_ROOT"] = (str(REPO) + "\n").encode("utf8")
            # Root-level links are resolved against REPO. Sub-skill relative
            # links also work for hosts that open references beside SKILL.md.
            if name != root_name:
                refs = source / "references"
                if refs.is_dir():
                    for path in sorted(refs.rglob("*")):
                        if path.is_file():
                            path.resolve().relative_to(source.resolve())
                            planned[target / path.relative_to(source)] = path.read_bytes()

        def comparable(path, data):
            if path.suffix.lower() in TEXT_SUFFIXES or path.name == "SKILLPACK_ROOT":
                return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            return data

        conflicts = []
        pending = []
        for dst, data in planned.items():
            if any(p.is_symlink() for p in [dst, *dst.parents] if p != host and host in p.parents):
                conflicts.append(f"{dst}: symlink in destination path")
                continue
            dst.resolve().relative_to(host)
            if dst.exists():
                if not dst.is_file() or comparable(dst, dst.read_bytes()) != comparable(dst, data):
                    conflicts.append(str(dst))
            else:
                pending.append((dst, data))
        if conflicts:
            for item in conflicts:
                print(f"[CONFLICT] {item}; kept unchanged")
            print("INSTALL INCOMPLETE: move conflicting host copies to a backup outside the skills directory "
                  "after reviewing them, then rerun. No planned files were copied.", file=sys.stderr)
            return 1
        for dst, data in pending:
            dst.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive creation: even a concurrent file creation must not be overwritten.
            with dst.open("xb") as out:
                out.write(data)
        for dst, data in planned.items():
            if not dst.is_file() or comparable(dst, dst.read_bytes()) != comparable(dst, data):
                raise OSError(f"installed content does not match: {dst}")
    except (OSError, ValueError) as exc:
        print(f"INSTALL INCOMPLETE: {exc}; rerun after resolving the issue", file=sys.stderr)
        return 1
    print(f"OK: {len(source_dirs)-1} sub-skills, {len(planned)} files verified; {len(pending)} copied.")
    print(f"Source repository: {REPO}; restart DSH. Tools, schemas and Runner stay in the repository.")
    return 0


HOST_ENTRY_FILES = {"codex": "AGENTS.md", "cursor": "AGENTS.md",
                    "claude": "CLAUDE.md", "gemini": "GEMINI.md",
                    "generic": "AGENTS.md"}


def host_entry_text(repo: Path) -> str:
    # This is a navigation bridge, not a copy of the Skill or a new root.
    root = str(repo.resolve())
    return (
        "# H3 AutoVideo workspace entry\n\n"
        "For H3 creative, prompt, or video generation tasks only, use the one "
        "authoritative H3 AutoVideo Skillpack at the local path below. "
        "Unrelated tasks follow the workspace's own instructions.\n\n"
        "Skillpack root (literal filesystem path):\n"
        + root + "\n\n"
        "Read its AGENTS.md and SKILL.md; never substitute a cached copy. "
        "Use scripts/h3av.py from that exact root with the workspace/project path "
        "as a separate argument. Existing projects: inspect first; for creative work "
        "or recovery use task next PROJECT --json and read stage_context, continue_command "
        "and repair_context. For new projects follow the root Skill intake. "
        "Read only the relevant stage and specialist details. Do not bypass "
        "checks, invent review evidence, or launch generation without user authorization. "
        "If the source is inaccessible, report it and request access; do not invent "
        "its contents or search for an alternate stale installation.\n"
    )


def cmd_host(a) -> int:
    """Explicit workspace-local bridge; never overwrite or change global settings."""
    try:
        workspace = Path(a.workspace).resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError("workspace must be an existing directory")
        repo = REPO.resolve()
        if not (repo / "SKILL.md").is_file() or not (repo / "AGENTS.md").is_file():
            raise ValueError("authoritative Skillpack root unavailable")
        if "\n" in str(repo) or "\r" in str(repo):
            raise ValueError("unsupported newline in Skillpack path")
        rel = HOST_ENTRY_FILES[a.host]
        target = workspace / rel
        if target.is_symlink():
            raise ValueError(f"refuse symlink: {target}")
        text = host_entry_text(repo)
        # The source repository already ships native project entries. Never
        # embed machine-specific paths in the official checkout.
        inside_repo = workspace == repo or repo in workspace.parents
        if inside_repo and workspace != repo:
            raise ValueError("choose the Skillpack root or an external project workspace")
        if workspace == repo:
            status = "SOURCE_NATIVE" if target.is_file() else "SOURCE_ENTRY_MISSING"
            result = {"status": status, "host": a.host, "workspace": str(workspace),
                      "entry": str(target), "skillpack_root": str(repo),
                      "note": "Source checkout uses its versioned project entry; no writes."}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if status == "SOURCE_NATIVE" else 1
        if target.exists():
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                status = "CONFLICT"
            else:
                status = "PRESENT"
        else:
            status = "MISSING"
        if a.host_cmd == "attach" and a.apply and status == "MISSING":
            # Exclusive create protects any file introduced after preflight.
            with target.open("x", encoding="utf-8", newline="\n") as out:
                out.write(text)
            status = "CREATED"
        result = {"status": status, "host": a.host, "workspace": str(workspace),
                  "entry": str(target), "skillpack_root": str(repo),
                  "entry_text": text,
                  "note": ("Existing entry kept intact; manually merge the suggested navigation if appropriate."
                           if status == "CONFLICT" else
                           "Project context only; restart/reload host and verify access. "
                           "Presence does not prove the host loaded or followed it. "
                           "No global configuration, hooks, permissions or generation changed.")}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if status == "CONFLICT" else 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "NOT_RUN", "reason": str(exc)}, ensure_ascii=False))
        return 3


def cmd_skill_source(a) -> int:
    srcs = skill_sources()
    for i, s in enumerate(srcs):
        print(f"  [{'WINNER' if i == 0 else 'shadow' if s['scope']=='project' else 'other'}] "
              f"{s['scope']:12} {s['path']}")
    if not srcs:
        print("  未发现 SKILL.md")
    return 0


def cmd_update(a) -> int:
    if not a.check:
        print("仅支持 --check（只读检查；本版本不执行任何下载/覆盖/切换）。")
        return 2
    if not ensure_dirs_ok():
        return 2
    cached = read_json(GH_CACHE) or {}
    if not a.force and cached.get("checked_at"):
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(cached["checked_at"])).total_seconds()
            if 0 <= age < UPDATE_INTERVAL_S:
                print(f"缓存未过期（{int(age/3600)}h），用 --force 强制检查。")
                print(f"  本地: {cached.get('local_version')} / 远端: {cached.get('remote')}")
                return 0
        except (ValueError, KeyError):
            pass
    local = detect_official_version()
    try:
        req = urllib.request.Request(GH_MAIN, headers={"User-Agent": "h3av-core/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read().decode("utf-8"))
        remote = {"kind": "main", "commit": data.get("sha")}
    except (urllib.error.URLError, OSError, ValueError) as e:
        # No network must NEVER block normal skill use.
        print(f"OFFLINE: 版本检查跳过，不影响本地使用（{type(e).__name__}）。")
        return 0
    out = {"checked_at": now(), "local_version": local.get("package_version"),
           "local_commit": local.get("git_commit"), "remote": remote,
           "channel": local.get("channel"), "action": "report_only"}
    write_json(GH_CACHE, out)
    print(f"VERSION CHECK: 本地 {out['local_version']} ({out['local_commit'] or '-'})")
    print(f"  远端 main: {remote['commit']}")
    print(f"  仓库: {repo_url()}")
    if out["local_commit"] == remote["commit"]:
        print("  结论: 与远端 main 一致，无需升级。")
    else:
        print("  结论: 与远端 main 不一致（可能落后或有本地提交）。升级步骤：")
        for line in upgrade_hint():
            print("    " + line)
    print("  本命令只报告，不下载、不覆盖、不切换版本。")
    return 0


def ensure_dirs_ok() -> bool:
    try:
        ensure_dirs()
        return True
    except OSError as e:
        print(f"用户数据目录不可用: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------- 工程与配置

PROJECT_CLI_CMDS = ("project", "config", "models", "params", "assets", "task", "engines")


_TOOL_CACHE = {}


def load_tool(name: str):
    """加载 skill 仓库里的 tools/ 模块（不靠 sys.path）。"""
    import importlib.util
    path = REPO / "tools" / f"{name}.py"
    if not path.is_file():
        print(f"FAIL 找不到 {path}", file=sys.stderr)
        return None
    import hashlib
    source = path.read_bytes()
    fingerprint = hashlib.sha256(source).digest()
    cached = _TOOL_CACHE.get(path)
    if cached and cached[0] == fingerprint:
        return cached[1]
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(source, str(path), "exec", dont_inherit=True), mod.__dict__)
    _TOOL_CACHE[path] = (fingerprint, mod)
    return mod


def _metric(root, event: str, **fields) -> None:
    """Best-effort execution metrics; never affects command outcome."""
    try:
        import run_metrics
        run_metrics.record(root, event, **fields)
    except (ImportError, OSError, ValueError, TypeError) as exc:
        if os.environ.get("H3AV_DEBUG"):
            print(f"metrics: {exc}", file=sys.stderr)


def dispatch_project_cli(argv: list[str]) -> int:
    """工程与配置管理：派发给 tools/project_cli.py（CLI 唯一执行入口）。"""
    mod = load_tool("project_cli")
    if mod is None:
        return 2
    mod.cli_host = sys.modules.get(__name__)
    return mod.main(argv)


def dispatch_retire(argv: list[str]) -> int:
    """引擎退役门禁：转发给 tools/engine_retire_gate.py。

    它挂在 engines 子域下而不是另起一套命令，因为退役改变的是「执行入口」，
    属于引擎生命周期，不属于单次产物检查。产物阶段仍是 design/prompts/build/preflight。
    """
    mod = load_tool("engine_retire_gate")
    if mod is None:
        return 2
    return mod.main(argv)


def cmd_knowledge_register(a) -> int:
    p = Path(a.path).expanduser().resolve()
    if not p.is_dir():
        print(f"目录不存在: {p}", file=sys.stderr)
        return 2
    if any(h in str(p).lower() for h in SECRET_HINTS):
        print("拒绝登记：路径命中密钥/凭据目录（privacy policy）。", file=sys.stderr)
        return 2
    if not ensure_dirs_ok():
        return 2
    km = read_json(KNOWLEDGE_MANIFEST) or {"schema": SCHEMA, "sources": []}
    srcs = km.setdefault("sources", [])
    for s in srcs:
        if s.get("path") == str(p):
            print(f"已登记: {s['source_id']}")
            return 0
    sid = f"USER-{a.category.upper()}-{len(srcs)+1:03d}"
    srcs.append({"source_id": sid, "scope": a.scope, "category": a.category,
                 "path": str(p), "access": "read_only", "priority": a.priority,
                 "enabled": True, "registered_at": now(), "content_hash": None,
                 "last_verified": None, "status": "registered"})
    write_json(KNOWLEDGE_MANIFEST, km)
    print(f"已只读登记 {sid} -> {p}")
    print("原文件未移动、未复制、未改写。")
    return 0


def _collect_text(p: Path, limit: int = 40) -> list[str]:
    out = []
    for f in sorted(p.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".md", ".txt", ".json", ".yaml", ".yml"):
            continue
        if any(h in str(f).lower() for h in SECRET_HINTS):
            continue
        try:
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip():
                    out.append(f"{f.relative_to(p)}: {line.strip()}")
                    if len(out) >= limit:
                        return out
        except OSError:
            continue
    return out


def _motion_search(terms, limit, neighbors, exclude=()):
    """Cross-family lexical retrieval; no aesthetic ranking or required action quota."""
    import reading_receipt as rr
    source, data, lines, entries, ranges = rr.motion_library_index()
    keys = list(ranges)
    excluded = {k.strip().upper() for k in exclude}
    if excluded - set(keys):
        raise ValueError("unknown excluded motion IDs: " + ", ".join(sorted(excluded - set(keys))))
    queries = list(dict.fromkeys(term.strip().casefold() for term in terms if term.strip()))
    if not queries:
        raise ValueError("supply at least one motion ID or movement description")
    hits = []
    for i, key in enumerate(keys):
        start, end = ranges[key]
        body = b"".join(lines[start-1:end]).decode()
        name = entries[key]["name"]
        weights = {}
        for term in queries:
            if re.fullmatch(r"[a-z]\d+", term):
                score = 10 if key.casefold() == term else 0
            elif term in name.casefold():
                score = 2
            elif term in body.casefold():
                score = 1
            else:
                score = 0
            if score:
                weights[term] = score
        if weights and key not in excluded:
            hits.append((i, weights))
    # Exact IDs first. Interleave distinct search concepts; among equally
    # relevant hits prefer underrepresented source families, not aesthetics.
    pending = list(hits)
    chosen = []
    family_counts = {}
    term_counts = {term: 0 for term in queries}
    while pending and len(chosen) < limit:
        def rank(row):
            i, weights = row
            return (-int(any(v == 10 for v in weights.values())),
                    min(term_counts[t] for t in weights), -sum(weights.values()),
                    family_counts.get(keys[i][0], 0), i)
        row = min(pending, key=rank)
        pending.remove(row)
        i, weights = row
        chosen.append(row)
        family = keys[i][0]
        family_counts[family] = family_counts.get(family, 0) + 1
        for term in weights:
            term_counts[term] += 1
    results = []
    for i, weights in chosen:
        key = keys[i]
        start, end = ranges[key]
        results.append({"id": key, "name": entries[key]["name"], "family": key[0],
                        "matched_terms": list(weights), "heading_line": start,
                        "end_line": end, "excerpt": b"".join(lines[start-1:end]).decode()[:320],
                        "related": [k for k in keys[max(i-neighbors, 0):i+neighbors+1]
                                    if k != key and k[0] == key[0] and k not in excluded]})
    return {"source": source, "sha256": rr._sha(data), "total": len(hits), "results": results,
            "families_with_hits": sorted({keys[i][0] for i, _ in hits}),
            "returned_families": family_counts, "matched_term_counts": term_counts,
            "excluded_ids": sorted(excluded),
            "retrieval_note": "词面匹配不是风格判定；族别是来源。风格词命中集中时，用当前乐句需要的步伐、换重心、身体线条、动力、方向、层次及动作机制重新跨族检索。related 仅为同族原文邻近条目，不代表最相似。可用 --exclude-motion 暂时避开已经采用的编号以寻找变奏；有意母题回归仍可直接查原编号。",
            "next": "reading page --project P --stage design --path " + source +
                    " --start HEADING_LINE --end END_LINE" if results else "未命中，请更换动作机制描述或编号"}


def _library_search(library, terms, limit, project=None, route=None):
    """Locate relevant original sections in an explicitly registered built-in library.

    Layer state is factual: L3 style/case knowledge is isolated by default and
    excluded entries are skipped instead of returning body hits.
    """
    import reading_receipt as rr
    import knowledge_architecture as ka
    contract = rr.load_contract()
    libraries = contract.get("progressive", {}).get("knowledge_libraries", {})
    if library != "all" and library not in libraries:
        raise ValueError("unknown built-in library; choose all or " + ", ".join(sorted(libraries)))
    if not 1 <= limit <= 50:
        raise ValueError("library limit must be 1..50")
    queries = list(dict.fromkeys(term.strip().casefold() for term in terms if term.strip()))
    if not queries:
        raise ValueError("supply at least one nonempty search term")
    policy = contract.get("progressive", {})
    root = Path(project).resolve() if project else None
    if root is not None and not route:
        route = gate_detect_route(root)[0]
    kres = ka.resolve(route, root=root, contract=contract)
    states = kres["entry_states"]
    ents = ka.entries(contract)
    shared = [row["path"] for row in policy.get("knowledge_sources_shared", [])]
    if library == "all":
        definition = {"files": list(dict.fromkeys(
            [path for lib in libraries.values() for path in lib["files"]] +
            ["references/source-library/dance-motion-chain-h3-Rev1.14.md"] + shared))}
    else:
        definition = libraries[library]

    def file_state(path):
        eids = ka.entries_for_path(path, contract)
        if not eids:
            return "", "unregistered", []
        order = ("excluded", "selected", "required", "available", "incompatible")
        sts = [states.get(e, "") for e in eids]
        for rank in order:
            if rank in sts:
                layer = next((ents[e].get("layer", "") for e in eids if states.get(e) == rank), "")
                return layer, rank, eids
        return ents[eids[0]].get("layer", ""), sts[0], eids

    skipped = []
    hits = []
    for path in definition["files"]:
        layer, state, eids = file_state(path)
        if root is not None and state == "excluded":
            skipped.extend(eids)
            continue
        source = (REPO / path).resolve()
        source.relative_to(REPO.resolve())
        data, _ = rr._normalized(source)
        lines = data.splitlines(keepends=True)
        sections = []
        for raw in rr._outline(lines):
            span, heading = raw.decode("utf8").rstrip("\n").split(" ", 1)
            start, end = map(int, span.split("-"))
            sections.append((start, end, heading))
        for i, (start, end, heading) in enumerate(sections):
            # Score only this heading's own text, not every descendant in a large parent.
            own_end = min(end, sections[i+1][0]-1) if i+1 < len(sections) else end
            own = b"".join(lines[start-1:own_end]).decode("utf8")
            title = heading.casefold()
            folded = own.casefold()
            matched = [term for term in queries if term in title or term in folded]
            if not matched:
                continue
            title_matches = sum(term in title for term in matched)
            score = (len(matched), title_matches)
            # Excerpt is a locator, never a claim of full source coverage.
            excerpt = next((line.strip() for line in own.splitlines()
                            if any(term in line.casefold() for term in matched)), heading)
            hits.append((score, path, start, {"path": path, "layer": layer, "state": state,
                "entry_ids": eids, "sha256": rr._sha(data),
                "heading": heading, "start_line": start, "end_line": own_end,
                "section_end_line": end, "matched_terms": matched, "excerpt": excerpt[:240]}))
    hits.sort(key=lambda x: (-x[0][0], -x[0][1], x[1], x[2]))
    out = {"library": library, "method": "lexical_section_locator",
           "routes": definition.get("routes", []), "layer": definition.get("layer", ""),
           "policy": kres["policy"], "total": len(hits),
           "results": [row[3] for row in hits[:limit]],
           "next": "Use reading page --project P --stage design --path PATH --start START_LINE --end END_LINE; "
                   "expand to section_end_line for child sections and follow next_cursor. "
                   "For a non-video task read the same source path directly. "
                   "A hit or excerpt is not proof of reading or applying the source. "
                   "L2/L3 knowledge used in shots must be authorized in knowledge_policy.select and declared in the shot knowledge_refs."
                   if hits else "No lexical match (or the only matches are excluded by the project knowledge policy); try body action, camera relation, emotion, or Chinese/English synonyms."}
    if skipped:
        out["excluded_skipped"] = sorted(set(skipped))
        out["excluded_note"] = ("excluded 状态的知识不返回正文命中：被项目 knowledge_policy 排除或 L3 默认隔离。"
                                "如确需使用，须由用户明确授权并先写入 knowledge_policy.select。")
    if root is None:
        out["state_note"] = "未提供 --project：仅按路线默认态标注；L3 风格/案例默认隔离（excluded），显式检索仅返回定位，采用前须项目选择。"
    return out


def cmd_knowledge_browse(a) -> int:
    import reading_receipt as rr
    try:
        project = getattr(a, "project", None)
        root = Path(project).resolve() if project else None
        route = getattr(a, "route", None)
        if root is not None and not route:
            route = gate_detect_route(root)[0]
        doc = rr.knowledge_browse(route, a.stage, root=root)
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"knowledge browse: {exc}", file=sys.stderr)
        return 2


def cmd_knowledge_context(a) -> int:
    import knowledge_architecture as ka
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route = getattr(a, "route", None) or gate_detect_route(root)[0]
    if not route:
        print("knowledge context: route unknown; declare project route or pass --route", file=sys.stderr)
        return 2
    try:
        doc = ka.shot_context(root, route, getattr(a, "shot", None))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"knowledge context: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 1 if doc.get("issues") else 0


def cmd_knowledge_check(a) -> int:
    import knowledge_architecture as ka
    issues = []
    scope = []
    try:
        if getattr(a, "repo", False) or not getattr(a, "project", None):
            issues.extend(ka.check_repo())
            admission, costs = ka.check_admission(a.registered_commands)
            issues.extend(admission)
            scope.append("repo")
        if getattr(a, "project", None):
            root = Path(a.project).resolve()
            route = getattr(a, "route", None) or gate_detect_route(root)[0]
            if not route:
                raise ValueError("route unknown; declare project route or pass --route")
            issues.extend(ka.check_project(root, route))
            scope.append("project:" + route)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"knowledge check: {exc}", file=sys.stderr)
        return 2
    doc = {"status": "BLOCKED" if issues else "PASS", "scope": scope,
           "issues": issues, "count": len(issues),
           "note": "只检查索引/文件/路由兼容/依赖/排除/镜头结构化授权等事实约束；"
                   "不判断画面风格是否成立，也不证明外部 AI 从未读取其他文件。"}
    if "repo" in scope:
        doc["reading_cost"] = costs
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 1 if issues else 0


def cmd_knowledge_search(a) -> int:
    if getattr(a, "director", False):
        import knowledge_architecture as ka
        root = Path(a.project).resolve() if a.project else None
        route = gate_detect_route(root)[0] if root else a.route
        try:
            if root and (not route or (a.route and a.route != route)):
                raise ValueError("unknown or conflicting project route")
            result = ka.director_search(a.terms, root=root, route=route, limit=3 if a.limit is None else a.limit)
            rendered = json.dumps(result, ensure_ascii=False)
            if root:
                _metric(root, "knowledge_search", bytes_out=len(rendered.encode("utf8")))
            print(rendered)
            return 1 if result.get("issues") else 0
        except (OSError, ValueError) as exc:
            print(f"director search: {exc}", file=sys.stderr)
            return 2
    if a.limit is None:
        a.limit = 20
    if getattr(a, "library", None):
        try:
            import time
            started = time.perf_counter()
            project = getattr(a, "project", None)
            result = _library_search(a.library, a.terms, a.limit, project=project, route=getattr(a, "route", None))
            rendered = json.dumps(result, ensure_ascii=False)
            if project:
                _metric(project, "knowledge_search", bytes_out=len(rendered.encode("utf8")),
                        wall_ms=round((time.perf_counter() - started) * 1000))
            print(rendered)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            print(f"library search: {exc}", file=sys.stderr)
            return 2
        return 0
    if getattr(a, "motion", False):
        try:
            if not 1 <= a.limit <= 50:
                raise ValueError("motion limit must be 1..50")
            print(json.dumps(_motion_search(a.terms, a.limit, a.neighbors, getattr(a, "exclude_motion", [])), ensure_ascii=False))
        except (OSError, KeyError, ValueError, TypeError) as exc:
            print(f"motion search: {exc}", file=sys.stderr)
            return 2
        return 0
    km = read_json(KNOWLEDGE_MANIFEST) or {}
    hits = 0
    for s in km.get("sources") or []:
        if not s.get("enabled"):
            continue
        p = Path(s.get("path") or "")
        if not p.is_dir():
            continue
        for line in _collect_text(p):
            if any(t.lower() in line.lower() for t in a.terms):
                print(f"[{s['source_id']}] {s['category']} | {line[:200]}")
                hits += 1
                if hits >= (a.limit or 20):
                    print(f"... 达到上限 {a.limit}")
                    return 0
    if not hits:
        print("未命中。可用 knowledge register 登记用户知识目录。")
    return 0


def cmd_knowledge_verify(a) -> int:
    km = read_json(KNOWLEDGE_MANIFEST) or {}
    bad = 0
    for s in km.get("sources") or []:
        p = Path(s.get("path") or "")
        if not p.is_dir():
            print(f"FAIL {s['source_id']}: 目录不可达 {p}")
            bad += 1
            continue
        files = [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in
                 (".md", ".txt", ".json", ".yaml", ".yml")]
        h = hashlib.sha256()
        for f in sorted(files):
            h.update(str(f.relative_to(p)).encode("utf-8"))
            h.update(sha256(f).encode("ascii"))
        s["content_hash"] = h.hexdigest()
        s["last_verified"] = now()
        s["status"] = "verified"
        print(f"OK {s['source_id']}: {len(files)} files, sha256={s['content_hash'][:12]}")
    write_json(KNOWLEDGE_MANIFEST, km)
    return 1 if bad else 0


# ---------------------------------------------------------------------------
# Phase 3 — 项目阶段门禁（2026-12-11 统一入口收束）
#
# AI / Skill 只调用 `python scripts/h3av.py inspect|check|build|run`。内部模块
# tools/gate.py、tools/final_format.py、tools/verify_task_scaffold.py、
# tools/check_deliverables.py 由这里调度，不直接对 AI 暴露。脚本只做确定性
# 合同与配置检查，不判断艺术质量（边界见 EXPECTED_OUTPUT.md / REVIEW_POLICY.md）。
#
# 修复闭环：BLOCKED 时每条 ERROR 自带 Path/Reason/Action，AI 修文件 → 重跑同一
# 命令 → PASS 才算阶段完成。退出码沿用 contract-protocol：PASS=0 / BLOCKED=1 /
# NOT_RUN=3 / 用法错误=2；NOT_RUN 永远不是 PASS。

GATE_ROUTES = ("dance", "drama", "motion_transfer", "galgame")
GATE_STAGES = ("design", "prompts", "build", "preflight", "final")
GATE_RUNNER = REPO / "runner" / "run_all.py"

# 各路线的设计权威产物与提示词形态（探测用；权威定义在 route-units/v5）
GATE_PLAN_CANDIDATES = {
    "dance": ["task/storyboard.json", "task/segment-plan.json"],
    "drama": ["task/drama/drama-plan.json"],
    "motion_transfer": ["master/transfer-plan.json"],
    "galgame": ["task/galgame/story-master.json"],
}
GATE_PROMPT_PATTERN = {
    "dance": "prompts/seg*.md",
    "drama": "prompts/job*.md",
    "motion_transfer": "prompts/seg*.md",
    "galgame": "prompts/scene*.md",
}

# 每个错误码的修复动作（AI 修复闭环的指令部分）
GATE_ACTIONS = {
    "E_ARTIFACT_MISSING": ("CREATE_MISSING_ARTIFACT", "按 Reason 中的路径补齐该产物"),
    "E_COUNT_MISMATCH": ("ALIGN_PROMPT_COUNT", "按计划声明的数量补齐或删除提示词文件"),
    "E_PROMPT_NAMING": ("RENAME_PROMPTS", "重命名为 jobNN.md（drama 路线禁止 segNN.md）"),
    "E_FRESHNESS": ("RECOMPILE_CONTEXTS", "重新编译派生上下文，绑定当前 plan 哈希"),
    "E_FORBIDDEN_ARTIFACT": ("REMOVE_OR_REQUEST_APPROVAL", "删除该文件，或请求用户批准纳入产物合同"),
    "E_SCHEMA_INVALID": ("FIX_SCHEMA_FIELDS", "按 schema 修正字段后重跑"),
    "E_SCHEMA_UNAVAILABLE": ("INSTALL_GATE_DEPS", "安装 config/requirements-gate.txt 后重跑"),
    "E_SERIES_INCOMPLETE": ("DELIVER_EPISODES", "补齐登记范围内缺失的集，或修正 manifest.status"),
    "E_SERIES_EPISODE": ("DELIVER_EPISODE", "补齐该集 plan+prompts，或把 episodes[].status 改回 planned"),
    "E_CONTEXT_ROUTE": ("ALIGN_ROUTE", "task/creative_context.json 的 route 与当前路线不一致，修正后重跑"),
    "E_CONTEXT_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_PLAN_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_DURATION_LIMIT": ("FIX_JOB_DURATION", "按已锁定引擎的单窗上限调整 Job 时长；Tela 超过 single_pass 时声明 windowed_long_video"),
    "E_SHOT_DESIGN_MISSING": ("WRITE_STORYBOARD", "先写 task/storyboard.json（Shot Timeline），再写提示词；Segment 是生成窗口，不是镜头"),
    "E_SHOT_COUNT": ("ALIGN_SHOT_COUNT", "按 storyboard 该段的 shots 数量补/删 [Shot N]，或修正 storyboard"),
    "E_SHOT_FIRST_TS": ("FIX_SHOT_SYNTAX", "[Shot 1] 不写时间码；后续镜头用 'At MM:SS.mmm' 写切点"),
    "E_SHOT_SYNTAX": ("FIX_SHOT_SYNTAX", "首个镜头写 [Shot 1]，后续镜头写 [Shot N] At MM:SS.mmm"),
    "E_SHOT_SEQUENCE": ("FIX_SHOT_SYNTAX", "镜头编号从 1 连续递增"),
    "E_SHOT_ORDER": ("FIX_SHOT_SYNTAX", "切点时间码必须严格递增"),
    "E_SHOT_BEYOND": ("FIX_SHOT_SYNTAX", "切点必须落在本段时长内"),
}
GATE_DEFAULT_ACTION = ("FIX_AND_RERUN", "按 Reason 修复后重跑本命令")

GATE_ACTIONS.setdefault(
    "E_GATE_DEPS_MISSING",
    ("INSTALL_GATE_DEPS", "按 Reason 里的命令装齐 gate 依赖后重跑"),
)

NEXT_REPAIR = "REPAIR_AND_RERUN"
NEXT_PROCEED = "PROCEED_TO_NEXT_STAGE"
NEXT_DEPS = "RESOLVE_DEPENDENCIES"
# 空目录不是"缺依赖"：机器要看到的是"这里还没有工程"，否则它会去装依赖而不是建工程。
NEXT_PROJECT = "CREATE_PROJECT"

# 判定一个目录是不是工程：只看工程骨架标志，不看是否合法（合法性交给后面的合同层）。
GATE_PROJECT_MARKERS = ("project.json", "manifest.json", "task", "prompts", "master")


def gate_looks_like_project(root: Path) -> bool:
    return any((root / marker).exists() for marker in GATE_PROJECT_MARKERS)

_GATE_PATH_RE = re.compile(r"(?:task|prompts|master|workflows|project|schemas)[\w/\\.*<>\[\]-]*")
_GATE_FAIL_RE = re.compile(r"\[FAIL\]\s+(\S+)\s+\(([A-Z0-9_]+)\):\s*(.+)")


def _gate_load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _internal_json(call, *args):
    """Only for trusted synchronous validators in this CLI. Preserve wire and exit checks."""
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = call(*args)
        except (Exception, SystemExit) as exc:
            import traceback
            traceback.print_exc(file=err)
            return 3, "", err.getvalue()
    return code, out.getvalue(), err.getvalue()


def check_stage_json(project, stage, *, no_write=True):
    return _internal_json(cmd_check, argparse.Namespace(project=str(project), stage=stage,
                          no_write=no_write, json=True, route=None))


def _gate_run_tool(*args, capture: bool = True, cwd: Path | None = None):
    """capture 时返回 (code, stdout, stderr)——JSON 解析只信 stdout。"""
    if capture and cwd is None and args and args[0] == REPO / "tools/check_deliverables.py":
        import check_deliverables
        return _internal_json(check_deliverables.main, list(map(str, args[1:])))
    cmd = [sys.executable, "-I", "-X", "utf8", *[str(a) for a in args]]
    if capture:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=str(cwd) if cwd else None)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                          env={**os.environ, "H3_SKILLPACK_ROOT": str(REPO)})
    return proc.returncode, "", ""


def gate_detect_route(root: Path) -> tuple[str | None, str]:
    """返回 (route, 来源说明)。优先级：manifest.mode > project.json.mode > creative_context.route"""
    mf = root / "project.manifest.json"
    if mf.is_file():
        try:
            m = _gate_load_json(mf)
            if str(m.get("mode") or "") in GATE_ROUTES:
                return m["mode"], "project.manifest.json.mode"
        except (OSError, ValueError):
            pass
    pj = root / "project.json"
    if pj.is_file():
        try:
            m = _gate_load_json(pj)
            if str(m.get("mode") or "") in GATE_ROUTES:
                return m["mode"], "project.json.mode"
        except (OSError, ValueError):
            pass
    cc = root / "task" / "creative_context.json"
    if cc.is_file():
        try:
            m = _gate_load_json(cc)
            if str(m.get("route") or "") in GATE_ROUTES:
                return m["route"], "task/creative_context.json.route"
        except (OSError, ValueError):
            pass
    cfg = root / "task/build-config.json"
    if cfg.is_file():
        try:
            mode = _gate_load_json(cfg).get("mode")
            if mode in GATE_ROUTES:
                return mode, "task/build-config.json.mode"
        except (OSError, ValueError, AttributeError):
            pass
    return None, "未声明"


def gate_detect_task_type(root: Path, route: str) -> str:
    """任务子类型只从工程声明读，不从提示词猜。"""
    for rel in ("project.manifest.json", "task/creative_context.json", "project.json"):
        p = root / rel
        if not p.is_file():
            continue
        try:
            doc = _gate_load_json(p)
        except (OSError, ValueError):
            continue
        value = doc.get("task_type")
        if isinstance(value, str) and value:
            return value
    return {"dance": "full_music_mv", "drama": "episode",
            "motion_transfer": "full_source_motion_sequence"}.get(route, "UNKNOWN")


def gate_detect_stage(root: Path, route: str) -> tuple[str, str]:
    """按产物存在链推断建议阶段：design → prompts → preflight。"""
    plan = next((spec for spec in GATE_PLAN_CANDIDATES.get(route, []) if (root / spec).is_file()), None)
    if route == "dance" and plan == "task/storyboard.json" and not all(
            (root / "task" / f).is_file() for f in ("art-direction.json", "dance-composition.json")):
        return "design", "整舞设计母稿尚未齐备"
    if plan is None:
        return "design", "设计权威产物尚未产出"
    if route == "galgame":
        if (root / "galgame.json").is_file():
            return "final", "galgame.json 已产出，按实际交付范围复核节点、素材和 G10"
        return "prompts", "story-master 已产出，galgame.json 待编译"
    pat = GATE_PROMPT_PATTERN.get(route, "prompts/*.md")
    prompts = sorted((root / "prompts").glob(Path(pat).name)) if (root / "prompts").is_dir() else []
    if not prompts:
        return "prompts", f"plan 在位（{plan}）但无提示词文件"
    if not (root / "project.json").is_file() or not (root / "run_all.py").is_file():
        return "prompts", "提示词在位，工程未编译（下一步是 h3av build）"
    return "preflight", "工程已编译，进入执行前检查"


def _gate_extract_path(detail: str, fallback: str) -> str:
    m = _GATE_PATH_RE.search(detail or "")
    return (m.group(0).rstrip(".,;:") if m else fallback)


GATE_REPAIR_CLASS = {
    "E_SHOT_FIRST_TS": "semantic_preserving",
    "E_SHOT_ORDER": "requires_author",
    "E_FRESHNESS": "deterministic_recompile",
    "E_PROMPT_NAMING": "deterministic_rename",
    "E_PROMPT_SEQUENCE": "deterministic_rename",
    "E_READING_STAGE_STALE": "deterministic_register",
    "E_READING_STAGE_MISSING": "deterministic_register",
    "E_READING_RECEIPT_MISSING": "deterministic_register",
    "E_READING_RECEIPT_STALE": "deterministic_register",
    "E_READING_RECEIPT_TASK_TYPE": "deterministic_reset",
    "E_READING_RECEIPT_ROUTE": "deterministic_reset",
    "E_PROMPT_AUDIT_COVERAGE_STALE": "requires_review",
    "E_PROMPT_AUDIT_BATCH_BASIS_STALE": "requires_review",
    "E_PROMPT_AUDIT_BASIS_MISMATCH": "requires_review",
}


def _gate_issue_of(code: str, where: str, detail: str) -> dict:
    act, hint = GATE_ACTIONS.get(code, GATE_DEFAULT_ACTION)
    if code == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
        path = detail.split(":", 1)[0].strip()
    elif code == "E_SCHEMA_INVALID":
        path = where
    else:
        path = _gate_extract_path(detail, where)
    return {"code": code, "path": path,
            "reason": detail, "action": f"{act} — {hint}",
            "action_code": act,
            "repair_class": GATE_REPAIR_CLASS.get(code, "requires_author"),
            "validator": "h3av_gate"}


def _gate_not_run(code, where, detail):
    return {"code": code, "path": str(where), "reason": detail,
            "action": "RESTORE_CHECK_AND_RERUN — restore the actual checker/input; do not edit a verdict or hash to bypass it"}


def _gate_contract_issues(doc, route):
    """Attach registered artifact paths, retaining original check IDs and field pointers."""
    entries = json.loads((REPO / "core/quality/route-units.json").read_text(
        encoding="utf-8"))["routes"][route]["artifact_contract"]
    issues = []
    for row in doc["checks"]:
        if row.get("status") not in ("MISSING", "STALE", "BLOCKED", "FAIL", "NOT_RUN"):
            continue
        aid = row["check_id"]
        entry = entries.get(aid, {})
        detail = row.get("detail", "")
        issue = _gate_issue_of(row.get("code", "E_CONTRACT"), aid, detail)
        issue["artifact_id"] = aid
        if entry.get("path"):
            issue["artifact_path"] = entry["path"]
            if issue["code"] == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
                issue["field_path"] = issue["path"]
                issue["location"] = {"json_path": issue["path"]}
                issue["path"] = entry["path"]
        if entry.get("schema"):
            issue["schema_path"] = entry["schema"]
        if entry.get("producer"):
            issue["producer"] = entry["producer"]
        issues.append(issue)
    return issues


def _gate_contract_check(root: Path, route: str, stage: str, no_write: bool):
    """返回 (状态, issues, advisories, raw)。状态 ∈ PASS/BLOCKED/NOT_RUN。"""
    args = [REPO / "tools" / "check_deliverables.py", root,
            "--route", route, "--stage", stage, "--json"]
    if no_write:
        args.append("--no-write")
    try:
        code, out, err = _gate_run_tool(*args)
        doc = json.loads(out)
        if not isinstance(doc, dict) or doc.get("schema_version") != "contract-result/v1" or doc.get("route") != route:
            raise ValueError("unexpected contract result identity")
        if not isinstance(doc.get("checks"), list) or not doc["checks"]:
            raise ValueError("missing contract checks")
        if any(not isinstance(row, dict) or not row.get("check_id") or
               row.get("status") not in ("MISSING", "STALE", "BLOCKED", "FAIL", "NOT_RUN",
                                         "PASS", "PRESENT", "VALID", "NOT_APPLICABLE")
               for row in doc["checks"]):
            raise ValueError("unknown contract check state")
        issues = _gate_contract_issues(doc, route)
        state = doc.get("state")
        if code == 3 or state == "CONTRACT_NOT_RUN" or any(
                row.get("status") == "NOT_RUN" for row in doc["checks"]):
            raise ValueError("contract checker did not complete")
        if state == "CONTRACT_PASS" and code == 0 and not issues and doc.get("errors", 0) == 0:
            status = "PASS"
        elif state == "CONTRACT_BLOCKED" and code == 1:
            status = "BLOCKED"
            if not issues:
                issues = [_gate_issue_of("E_CONTRACT", route, "contract blocked without detail")]
        else:
            raise ValueError(f"contract exit/state/check mismatch: {code}/{state}")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        detail = f"{exc}; " + locals().get("err", "")[-1500:]
        return "NOT_RUN", [_gate_not_run("E_CONTRACT_NOT_RUN", "tools/check_deliverables.py", detail)], [], {"detail": detail}
    advisories = [f"{n.get('code', 'N_?')} {n.get('where', '')}: {n.get('message', '')}".strip()
                  for n in doc.get("notes", [])]
    # Knowledge policy / shot-level authorization: factual contract checks only.
    try:
        import knowledge_architecture as ka
        k_issues = ka.check_project(root, route)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        k_issues = [{"code": "E_KNOWLEDGE_CHECK_ERROR", "path": "core/quality/route-reading-contract.json",
                     "reason": f"knowledge check failed: {exc}",
                     "action": "修复知识注册表/策略数据后重跑 check。",
                     "repair_class": "requires_dependency", "validator": "knowledge_architecture"}]
    if k_issues:
        issues.extend(k_issues)
        if status == "PASS":
            status = "BLOCKED"
    return status, issues, advisories, doc


def _gate_format_check(root: Path):
    """H3 格式层（final_format.py）。只在有提示词的阶段运行。"""
    checks = [("FINAL-FORMAT", [root])]
    decisions = root / "task" / "creative_decisions.json"
    if decisions.is_file():
        checks.append(("CREATIVE-DECISIONS", [root, "--decisions", str(decisions), "--project", str(root)]))
    statuses, issues, lines = [], [], []
    for name, args in checks:
        try:
            code, out, err = _gate_run_tool(REPO / "tools" / "final_format.py", *args)
        except OSError as exc:
            code, out, err = 3, "", str(exc)
        rows = []
        for ln in (out + err).splitlines():
            match = _GATE_FAIL_RE.search(ln)
            if match:
                rows.append(_gate_issue_of(match.group(2), match.group(1),
                                           f"{match.group(1)}: {match.group(3)}"))
        issues.extend(rows)
        lines.extend(ln.strip() for ln in (out + err).splitlines() if name in ln)
        if code == 0 and not rows and f"{name} OK" in out.splitlines():
            statuses.append("PASS")
        elif code == 1 and rows:
            statuses.append("BLOCKED")
        else:
            statuses.append("NOT_RUN")
            issues.append(_gate_not_run("E_FORMAT_NOT_RUN", "tools/final_format.py",
                                        f"{name} did not return a valid result (exit {code}): {err[-1200:]}"))
    return ("NOT_RUN" if "NOT_RUN" in statuses else "BLOCKED" if "BLOCKED" in statuses else "PASS"), issues, lines


def _gate_scaffold_check(root: Path):
    """工程骨架层（verify_task_scaffold.py）。只在工程已编译后适用。"""
    if not (root / "task" / "build.py").is_file() and not (root / "run_all.py").is_file():
        return "BLOCKED", [_gate_issue_of("E_SCAFFOLD", "task-scaffold",
                "preflight requires compiled launchers: task/build.py and run_all.py")], []
    try:
        code, out, err = _gate_run_tool(REPO / "tools" / "verify_task_scaffold.py", root)
    except OSError as exc:
        return "NOT_RUN", [_gate_not_run("E_SCAFFOLD_NOT_RUN", "tools/verify_task_scaffold.py", str(exc))], []
    issues = []
    for ln in (out + err).splitlines():
        if ln.startswith("❌"):
            issues.append(_gate_issue_of("E_SCAFFOLD", "task-scaffold", ln[1:].strip()))
    if code not in (0, 1) or (code == 1 and not issues) or (code == 0 and issues):
        return "NOT_RUN", issues + [_gate_not_run("E_SCAFFOLD_NOT_RUN", "tools/verify_task_scaffold.py",
                f"scaffold exit {code}: {err[-1200:]}")], []
    return ("PASS" if code == 0 else "BLOCKED"), issues, \
        [ln.strip() for ln in (out + err).splitlines() if ln.startswith(("🔧", "✅"))]


def _gate_reading_check(root: Path, route: str, stage: str) -> list[dict]:
    """Verify source identity, not comprehension or artistic application.

    Checks accumulated stage sources; no whole-file receipt mode.
    Every independent check recomputes current hashes.
    """
    if route not in ("dance", "drama", "motion_transfer"):
        return []
    mod = load_tool("reading_receipt")
    if mod is None:
        return [{
            "code": "E_READING_MODULE_MISSING",
            "path": "tools/reading_receipt.py",
            "reason": "reading receipt 模块缺失，无法证明必读文件已登记",
            "action": "RESTORE_MODULE — 恢复 tools/reading_receipt.py 后重跑",
        }]
    return mod.verify_receipt(root, route, gate_detect_task_type(root, route), stage=stage)


def _gate_emit(status: str, route, stage: str, issues: list, advisories: list,
               extra_lines: list, as_json: bool, next_action: str, next_stage) -> int:
    if as_json:
        doc = {"status": status, "route": route, "stage": stage,
               "issues": issues, "advisories": advisories,
               "next_action": next_action}
        if extra_lines:
            # 人看到的提示，机器也要看到：否则 JSON 只有 RESOLVE_DEPENDENCIES 这种状态码，
            # 冷启动的 agent 无从知道该装什么、该建什么。
            doc["hints"] = list(extra_lines)
        if next_stage:
            doc["next_stage"] = next_stage
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return {"PASS": 0, "BLOCKED": 1, "NOT_RUN": 3}[status]
    print("H3AV GATE RESULT")
    print(f"Status: {status}")
    print(f"Route: {route or '(未声明)'}")
    print(f"Stage: {stage}")
    if extra_lines:
        print()
        for ln in extra_lines:
            print(ln)
    if issues:
        print()
        for i in issues:
            print(f"ERROR {i['code']}")
            print(f"Path: {i['path']}")
            print(f"Reason: {i['reason']}")
            print(f"Action: {i['action']}")
            print()
    if advisories:
        for a in advisories:
            print(f"ADVISORY {a}")
        print()
    if next_stage:
        print(f"NEXT_STAGE: {next_stage}")
    print(f"NEXT_ACTION: {next_action}")
    return {"PASS": 0, "BLOCKED": 1, "NOT_RUN": 3}[status]


def cmd_inspect(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, src = gate_detect_route(root)
    route = getattr(a, "route", None) or route
    if getattr(a, "contracts", False) or getattr(a, "artifact", None):
        if not route:
            print("无法确定路线：请声明 route 或传 --route", file=sys.stderr)
            return 2
        try:
            cs = load_tool("contract_service")
            if getattr(a, "artifact", None):
                doc = cs.describe_artifact(root, route, a.artifact, scope=getattr(a, "scope", None))
            else:
                doc = cs.describe_route(root, route, scope=getattr(a, "scope", None),
                                        stage=getattr(a, "stage", None))
        except (ValueError, OSError, TypeError) as exc:
            print(f"CONTRACT ERROR: {exc}", file=sys.stderr)
            return 2
        if a.json:
            print(json.dumps(doc, ensure_ascii=False, indent=2))
        else:
            print(f"CONTRACT DESCRIBE route={route} scope={doc.get('scope')}")
            rows = doc["artifacts"] if "artifacts" in doc else [doc]
            for row in rows:
                print(f"- {row['artifact_id']}: {row['path']} [{row['type']}/{row['authority']}] "
                      f"requirement={row['requirement']} schema={row.get('schema_path')}")
                if row.get("depends_on"):
                    print(f"    depends_on: {', '.join(row['depends_on'])}")
                if row.get("template"):
                    print(f"    template: {row['template']}")
        return 0
    stage, why = (gate_detect_stage(root, route) + ("",))[:2] if route else (None, "")
    lines = [f"Project: {root}", f"Route: {route or '(未声明)'} (source: {src})"]
    if route:
        lines.append(f"Stage: {stage} (suggested — {why})")
        plan = next((s for s in GATE_PLAN_CANDIDATES.get(route, []) if (root / s).is_file()), None)
        lines.append(f"Plan: {plan or '缺失'}")
        if route in GATE_PROMPT_PATTERN:
            pat = GATE_PROMPT_PATTERN[route]
            n = len(sorted((root / "prompts").glob(Path(pat).name))) if (root / "prompts").is_dir() else 0
            lines.append(f"Prompts: {n} file(s) matching {pat}")
        for name in (("galgame.json", "galgame_launcher.py") if route == "galgame" else ("project.json", "run_all.py")):
            lines.append(f"{name}: {'present' if (root / name).is_file() else 'absent'}")
        gs = root / "task" / "gate-status.json"
        if gs.is_file():
            try:
                g = _gate_load_json(gs)
                if g.get("schema_version") == "gate-status/v3":
                    lines.append(f"Last gate-status: {g.get('contract', {}).get('state')} @ {g.get('generated_at')}")
                else:
                    lines.append(f"Last gate-status: {g.get('final', {}).get('state')} @ {g.get('generated_at')}")
            except (OSError, ValueError):
                lines.append("Last gate-status: unparsable")
        lines.append("")
        lines.append(f"NEXT_ACTION: RUN_CHECK — python scripts/h3av.py check --project \"{root}\""
                     + (f" --stage {stage}" if stage else ""))
    else:
        lines += ["", "NEXT_ACTION: DECLARE_ROUTE — 先在 manifest/project.json 声明 mode，或用 check --route 指定"]
    profile = None
    config = getattr(a, "config", None)
    if route != "galgame" and (config or (root / "project.json").is_file()
                               or (root / "project.tela.json").is_file()):
        import describe_generation
        try:
            profile = describe_generation.collect(root, config, getattr(a, "run_arg", None) or [])
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        lines.insert(-1, describe_generation.markdown(profile))
        if profile.get("engine") == "tela":
            previous = "发现测试记录，先核对原片与实际种子" if (root / "测试记录.md").is_file() else "首次可选，已有样片请加 --samples 目录"
            lines.insert(-1, f'16GB Blackwell 画质探测（仅离线，{previous}） python scripts/h3av.py quality-probe --project "{root}"')
    if a.json:
        print(json.dumps({"execution_profile": profile,
                          "route": route, "route_source": src, "suggested_stage": stage,
                          "stage_reason": why, "project": str(root)}, ensure_ascii=False, indent=2))
    else:
        print("H3AV INSPECT")
        for ln in lines:
            print(ln)
    return 0


def cmd_metrics(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    mod = load_tool("run_metrics")
    if mod is None:
        return 3
    result = mod.repo_budget(REPO) if getattr(a, "repo", False) else mod.summary(root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_compile(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route = getattr(a, "route", None) or gate_detect_route(root)[0]
    if not route:
        print("无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定", file=sys.stderr)
        return 2
    mod = load_tool("artifact_compiler")
    if mod is None:
        print("artifact_compiler module missing", file=sys.stderr)
        return 3
    try:
        result = mod.compile_target(root, route, getattr(a, "target", None),
                                    write=not getattr(a, "dry_run", False))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "NOT_RUN", "route": route, "reason": str(exc)},
                         ensure_ascii=False, indent=2))
        return 3
    _metric(root, "compile", route=route, target=result.get("target"),
            status=result.get("status"), written=result.get("written"))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    status = result.get("status")
    if status in ("COMPILED", "UNCHANGED", "DRY_RUN"):
        return 0
    return 3 if status == "NOT_RUN" else 1


def cmd_contract(a) -> int:
    """Describe artifact contracts, scaffold deterministic shells, or validate locally."""
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    cs = load_tool("contract_service")
    if cs is None:
        print("contract_service module missing", file=sys.stderr)
        return 3
    route = getattr(a, "route", None) or gate_detect_route(root)[0]
    if not route:
        print("无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定",
              file=sys.stderr)
        return 2
    sub = a.contract_cmd
    try:
        if sub == "describe":
            stage = getattr(a, "stage", None)
            if getattr(a, "artifact", None):
                doc = cs.describe_artifact(root, route, a.artifact, scope=getattr(a, "scope", None))
            else:
                doc = cs.describe_route(root, route, scope=getattr(a, "scope", None), stage=stage)
        elif sub == "scaffold":
            doc = cs.scaffold_artifact(root, route, a.artifact, scope=getattr(a, "scope", None))
            if getattr(a, "write", False):
                target = root / doc["path"]
                if target.exists() and not getattr(a, "force", False):
                    doc["written"] = False
                    doc["write_error"] = f"{doc['path']} 已存在；使用 --force 覆盖"
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp = target.with_name(target.name + ".tmp")
                    tmp.write_text(doc["content"], encoding="utf-8")
                    tmp.replace(target)
                    doc["written"] = True
                    doc["written_path"] = doc["path"]
        elif sub == "validate":
            if getattr(a, "file", None):
                doc = cs.validate_prompt_file(root, route, Path(a.file))
            else:
                if not getattr(a, "artifact", None):
                    print("contract validate requires --artifact or --file", file=sys.stderr)
                    return 2
                doc = cs.validate_artifact(root, route, a.artifact, scope=getattr(a, "scope", None))
        else:
            print(f"unknown contract command: {sub}", file=sys.stderr)
            return 2
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"CONTRACT ERROR: {exc}", file=sys.stderr)
        return 2
    _metric(root, "contract_" + str(sub), route=route,
            state=doc.get("state") if isinstance(doc, dict) else None)
    if sub == "validate":
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    elif sub == "scaffold":
        print(json.dumps({k: v for k, v in doc.items() if k != "content"}, ensure_ascii=False, indent=2))
        if getattr(a, "write", False) and doc.get("written"):
            print(f"WROTE {doc['written_path']}")
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    if sub == "validate" and doc.get("state") not in ("PASS", "PRESENT", "VALID"):
        return 1
    if sub == "scaffold" and getattr(a, "write", False) and not doc.get("written"):
        return 1
    return 0


def cmd_audit_basis(a) -> int:
    root = Path(a.project).resolve()
    route = a.route or gate_detect_route(root)[0]
    if not route:
        if (root / "task" / "music" / "music-plan.json").is_file() or (root / "music-plan.json").is_file():
            route = "music"
    try:
        import check_deliverables
        result = check_deliverables.audit_basis(root, route)
        import review_coverage
        if getattr(a, "sync", False):
            result["sync"] = review_coverage.sync_pending(root, result)
        else:
            result["migration_decision"] = review_coverage.migration_decision(root, result)
        _metric(root, "audit_basis", route=route, synced=bool(getattr(a, "sync", False)),
                initialized=bool((result.get("sync") or {}).get("initialized")),
                invalidated=len((result.get("sync") or {}).get("invalidated_files") or []))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "NOT_RUN", "reason": str(exc)}, ensure_ascii=False))
        return 3
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_check(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    # retire 不是产物阶段：分流向引擎退役门禁，避免拿格式层结论冒充引擎退役结论。
    if getattr(a, "stage", None) == "retire":
        rargv = ["check", "--project", str(root)]
        if getattr(a, "no_write", False):
            rargv.append("--no-write")
        if a.json:
            rargv.append("--json")
        return dispatch_retire(rargv)
    route, _ = gate_detect_route(root)
    route = a.route or route
    if getattr(a, "artifact", None) or getattr(a, "file", None) or getattr(a, "changed", False):
        if not route:
            print(json.dumps({"state": "NOT_RUN", "scope": "local", "full_gate": False,
                              "issues": [{"code": "E_ROUTE_UNKNOWN", "reason": "无法确定路线",
                                          "repair_class": "requires_author",
                                          "validator": "local_check"}]}, ensure_ascii=False))
            return 3
        lc = load_tool("local_check")
        if lc is None:
            print(json.dumps({"state": "NOT_RUN", "scope": "local", "full_gate": False,
                              "issues": [{"code": "E_LOCAL_CHECK_MISSING",
                                          "reason": "tools/local_check.py 缺失",
                                          "repair_class": "requires_dependency",
                                          "validator": "local_check"}]}, ensure_ascii=False))
            return 3
        try:
            if getattr(a, "artifact", None):
                result = lc.check_artifact(root, route, a.artifact)
            elif getattr(a, "file", None):
                result = lc.check_file(root, route, a.file)
            else:
                result = lc.check_changed(root, route, stage=a.stage,
                                          parallel=bool(getattr(a, "parallel", False)))
        except (ValueError, OSError, TypeError, KeyError) as exc:
            print(json.dumps({"state": "NOT_RUN", "scope": "local", "full_gate": False,
                              "issues": [{"code": "E_LOCAL_CHECK_ERROR", "reason": str(exc),
                                          "repair_class": "requires_dependency",
                                          "validator": "local_check"}]}, ensure_ascii=False))
            return 3
        _metric(root, "local_check", scope=result.get("scope"), state=result.get("state"),
                issues=len(result.get("issues") or []))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        state = result.get("state")
        if state in ("PASS", "PRESENT", "NO_CHANGES"):
            return 0
        return 3 if state == "NOT_RUN" else 1
    if not route:
        # 没有工程骨架 ≠ 缺依赖。先分辨这两件事，否则 agent 会去装依赖而不是建工程。
        if not gate_looks_like_project(root):
            return _gate_emit(
                "NOT_RUN", None, a.stage or "-", [], [],
                [f'还没有工程：python tools/project_cli.py project create "{root}" --template <dance|drama|motion_transfer>'],
                a.json, NEXT_PROJECT, None)
        return _gate_emit("NOT_RUN", None, a.stage or "-",
                          [], [], ["无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定"],
                          a.json, NEXT_DEPS, None)
    stage = a.stage or gate_detect_stage(root, route)[0]

    status, issues, advisories, extra = _gate_contract_check(root, route, stage, a.no_write)
    extra_lines: list = []
    if isinstance(extra, dict) and extra.get("detail"):
        extra_lines.append(f"contract layer: {extra['detail']}")
    if route in ("dance", "drama", "motion_transfer"):
        if stage == "final":
            delivery = (read_json(root / "task/last-run.json") or {}).get("delivery") or {}
            if delivery.get("scope") == "partial":
                issues = list(issues) + [_gate_issue_of("E_PARTIAL_DELIVERY", "task/last-run.json",
                    "最近只运行部分段，旧合并文件不能证明全片已更新。清除段范围后全段复核并合成。")]
                status = "BLOCKED"
            elif delivery:
                product = root / (delivery.get("file") or "")
                if (delivery.get("status") != "merged" or not product.is_file()
                        or not product.resolve().is_relative_to(root) or sha256(product) != delivery.get("sha256")):
                    issues = list(issues) + [_gate_issue_of("E_DELIVERY_STALE", "task/last-run.json",
                        "最近运行尚未合成、文件缺失或摘要不符，请核对运行状态并完成全段合成。")]
                    status = "BLOCKED"
            if route == "dance" and delivery.get("scope") != "partial":
                import dance_singing
                cfg = read_json(root / "project.json") or {}
                movie = root / (delivery.get("file") or cfg.get("merged_file") or "output/merged.mp4")
                if movie.is_file() and movie.resolve().is_relative_to(root.resolve()):
                    try:
                        dance_singing.check_music_duration(cfg, movie)
                    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                        issues = list(issues) + [_gate_issue_of("E_MUSIC_DURATION", str(movie), str(exc))]
                        status = "BLOCKED"
        if stage in ("design", "prompts") and (root / "task/build-config.json").is_file():
            import gen_build_config as gen
            cfg = read_json(root / "task/build-config.json") or {}
            try:
                gen.apply_output_defaults(cfg, {}, [])
                output = gen.output_contract(cfg)
                extra_lines.append("写词前输出核对 " + json.dumps(output, ensure_ascii=False))
            except (ValueError, gen.GenError) as exc:
                issues = list(issues) + [_gate_issue_of("E_OUTPUT_CONTRACT", "task/build-config.json", str(exc))]
                status = "BLOCKED"
    if stage in ("design", "prompts", "build", "preflight"):
        reading_issues = _gate_reading_check(root, route, stage)
        if reading_issues:
            issues = list(issues) + reading_issues
            status = "BLOCKED" if status in ("PASS", "BLOCKED") else status
    if status == "NOT_RUN" and not gate_deps_state()["ok"]:
        deps = gate_deps_state()
        extra_lines.append(f"install gate deps: {deps['install']}")
        issues = list(issues) + [_gate_issue_of(
            "E_GATE_DEPS_MISSING", "gate-deps",
            f"缺门禁依赖 {', '.join(deps['missing'])}，合同层无法运行：{deps['install']}")]

    if route != "galgame" and stage in ("prompts", "build", "preflight", "final"):
        fs, fi, flines = _gate_format_check(root)
        issues += fi
        extra_lines += flines
        if fs == "NOT_RUN":
            status = "NOT_RUN"
        elif fs == "BLOCKED" and status == "PASS":
            status = "BLOCKED"

    if stage == "preflight":
        ss, si, slines = _gate_scaffold_check(root)
        if ss != "SKIPPED":
            issues += si
            extra_lines += slines
            if ss == "NOT_RUN":
                status = "NOT_RUN"
            elif ss == "BLOCKED" and status == "PASS":
                status = "BLOCKED"

    if route != "galgame" and stage == "build":
        extra_lines.append(
            "覆盖范围：check --stage build 只核对构建产物合同/哈希，不等于编译图拓扑已通过；"
            "真实图接线与双音轨绑定由 `h3av build` 的 check_compiled 及 Runner preflight 校验。"
            "执行 build 前先跑 `h3av diagnose --project <工程> --stage build`。")
    next_action = NEXT_PROCEED if status == "PASS" and not issues else NEXT_REPAIR
    if status == "NOT_RUN":
        next_action = NEXT_DEPS
    next_stage = None
    if status == "PASS" and stage != "final":
        if route == "galgame":
            next_stage = {"design": "prompts", "prompts": "build", "build": "final", "preflight": "final"}[stage]
        else:
            idx = GATE_STAGES.index(stage)
            next_stage = GATE_STAGES[idx + 1] if idx + 1 < len(GATE_STAGES) else "run"
    return _gate_emit(status, route, stage, issues, advisories, extra_lines,
                      a.json, next_action, next_stage)


def engine_policy_guard(root: Path) -> dict:
    """执行许可：engine-policy 说这个引擎此刻还能不能干活。

    没有这一层，converge/retired 只是文档状态，build/run 照样能起旧引擎。
    """
    mod = load_tool("engine_retire_gate")
    if mod is None:
        # 门禁模块缺失：未声明额外退役策略的工程按 parallel 走；
        # 但工程已经写了 engine-policy.json 时不能盲跑——读不懂策略就等于不能证明许可。
        if (root / "engine-policy.json").is_file():
            return {"allowed": False, "code": "E_ENGINE_POLICY_INVALID",
                    "reason": "工程声明了 engine-policy.json，但 engine_retire_gate 不可用，无法确认许可",
                    "action": "恢复 tools/engine_retire_gate.py 并重新核对策略"}
        return {"allowed": True, "code": "N_GUARD_UNAVAILABLE",
                "reason": "未声明 engine-policy，按 parallel 放行", "action": ""}
    return mod.enforce(root)


def forwarded_args(args):
    # argparse.REMAINDER retains the option separator.
    return args[1:] if args[:1] == ["--"] else args


def _execution_scope_issues(root: Path, required: str) -> list[dict]:
    try:
        import reading_receipt as reading
        reading.require_scope(root, required)
        return []
    except Exception as exc:
        return [{"code": "E_DELIVERY_SCOPE_BLOCKED", "path": "project.manifest.json",
                 "reason": str(exc),
                 "action": "Confirm the intended delivery scope and reconcile existing declarations; "
                           "scope alone is not execution authorization."}]


def cmd_build(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = gate_detect_route(root)
    route = a.route or route
    if not route:
        return _gate_emit("NOT_RUN", None, "build", [], [], ["无法确定路线"], a.json, NEXT_DEPS, None)
    if route == "galgame":
        return _gate_emit("NOT_RUN", route, "build", [], [],
                          ["galgame 路线不出视频工程，不使用 build/run；产物为 galgame.json + galgame_launcher.py"],
                          a.json, NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "build")
    if scope_issues:
        return _gate_emit("BLOCKED", route, "build", scope_issues, [], [], a.json, NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return _gate_emit("BLOCKED", route, "build",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"BUILD_REFUSED: {guard['reason']}"], a.json, NEXT_REPAIR, None)
    cap_issues = capability_gate(root) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return _gate_emit("BLOCKED", route, "build", cap_issues + _gate_reading_check(root, route, "build"), [],
                          ["BUILD_REFUSED: DICI 硬要求未满足，拒绝编译"], a.json, NEXT_REPAIR, None)
    reading_issues = _gate_reading_check(root, route, "build")
    if reading_issues:
        return _gate_emit("BLOCKED", route, "build", reading_issues, [],
                          ["BUILD_REFUSED: 阶段来源缺失或过期，拒绝编译"], a.json,
                          NEXT_REPAIR, None)
    status, issues, advisories, _ = _gate_contract_check(
        root, route, "prompts", bool(getattr(a, "preflight_only", False)
                                    or "--dry-run" in forwarded_args(a.extra)))
    if status != "PASS":
        return _gate_emit(status if status != "PASS" else "BLOCKED", route, "build",
                          issues, advisories,
                          ["BUILD_REFUSED: prompts 阶段门禁未通过，拒绝编译"], a.json, NEXT_REPAIR, None)
    build_py = root / "task" / "build.py"
    if not build_py.is_file():
        return _gate_emit("BLOCKED", route, "build",
                          [_gate_issue_of("E_ARTIFACT_MISSING", "task/build.py",
                                          "task/build.py 不存在（由模板 templates/build.py 落成工程，不由 AI 现写）")],
                          advisories, [], a.json, NEXT_REPAIR, None)
    if getattr(a, "preflight_only", False):
        return _gate_emit("PASS", route, "build", [], advisories,
                          ["仅验证编译条件"], a.json, NEXT_PROCEED, None)
    if a.json:
        print(json.dumps({"status": "PASS", "route": route, "stage": "build",
                          "issues": [], "next_action": "BUILDING"}, ensure_ascii=False))
    build_args = forwarded_args(a.extra)
    code, _, _ = _gate_run_tool(build_py, *build_args, capture=False, cwd=root)
    if code == 0 and route in ("dance", "drama", "motion_transfer") and "--dry-run" not in build_args:
        issues = capability_gate(root, runtime=True)
        if issues:
            return _gate_emit("BLOCKED", route, "build", issues, [],
                              ["BUILD_REFUSED: missing or stale execution receipt; update copied build.py"], a.json, NEXT_REPAIR, None)
    return code


def _emit_reading_page(a, result):
    if getattr(a, "text", False) and a.reading_cmd == "page":
        # Header is visible even if a host truncates the original text.
        print(json.dumps({k: result[k] for k in ("path", "start_line", "end_line",
                         "range_complete", "next_cursor", "remaining_lines")}, ensure_ascii=False))
        if result.get("next_cursor"):
            # Keep the original route/stage/scope and bounded page size. The
            # cursor already binds source version, view and original end line.
            prefix = f'"{sys.executable}" "{REPO / "scripts/h3av.py"}" reading page'
            if a.skill:
                prefix += f" --skill {a.skill}"
            else:
                prefix += f' --project "{Path(a.project).resolve()}"'
                if a.stage:
                    prefix += f" --stage {a.stage}"
                if a.route:
                    prefix += f" --route {a.route}"
                if a.scope:
                    prefix += f" --scope {a.scope}"
            print(prefix + f' --path "{result["path"]}" --cursor "{result["next_cursor"]}"'
                  + f" --text --max-lines {a.max_lines} --max-bytes {a.max_bytes}"
                  + (" --outline" if a.outline else ""))
        print(result["text"], end="" if result["text"].endswith("\n") else "\n")
    else:
        print(json.dumps(result, ensure_ascii=False))


def cmd_reading(a) -> int:
    """Read bounded sources or manage a route receipt."""
    standalone_route = None
    if (a.reading_cmd in ("plan", "page") and not a.skill and a.route
            and a.project == "." and not a.stage and not a.scope):
        import reading_receipt
        skill = reading_receipt.standalone_routes().get(a.route)
        if skill:
            a.skill = skill
            standalone_route = a.route
    if a.reading_cmd in ("plan", "page") and a.skill:
        if (a.route and standalone_route != a.route) or a.stage or a.scope or a.project != ".":
            print("--skill is for standalone references only", file=sys.stderr)
            return 2
        import reading_receipt
        try:
            plan = reading_receipt.standalone_plan(a.skill, route=standalone_route)
            result = plan if a.reading_cmd == "plan" else reading_receipt.reading_page(
                plan, a.path or plan["current"][0]["path"], a.start, a.end,
                a.max_bytes, a.max_lines, a.cursor, outline=a.outline, section=a.section)
        except (OSError, ValueError) as exc:
            print(f"READING ERROR: {exc}", file=sys.stderr)
            return 2
        if getattr(a, "brief", False):
            result = reading_receipt.source_index(plan)
        _emit_reading_page(a, result)
        return 0
    if a.reading_cmd == "page" and not a.path:
        print("reading page requires --path or --skill", file=sys.stderr)
        return 2
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = gate_detect_route(root)
    if a.route and route and a.route != route:
        print("reading route conflicts with project", file=sys.stderr)
        return 2
    route = a.route or route
    if not route:
        print("无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定",
              file=sys.stderr)
        return 2
    mod = load_tool("reading_receipt")
    if mod is None:
        return 3
    if a.reading_cmd in ("plan", "page"):
        try:
            stage = a.stage or gate_detect_stage(root, route)[0]
            plan = mod.reading_plan(root, route, stage, a.scope)
            result = plan if a.reading_cmd == "plan" else mod.reading_page(
                plan, a.path, a.start, a.end, a.max_bytes, a.max_lines, a.cursor, outline=a.outline, section=a.section)
            if getattr(a, "brief", False):
                result = mod.source_index(plan, root)
        except (OSError, ValueError, AttributeError) as exc:
            print(f"READING ERROR: {exc}", file=sys.stderr)
            return 2
        _metric(root, "reading_" + a.reading_cmd, route=route, stage=stage,
                path=getattr(a, "path", None), source_sha256=result.get("sha256"),
                start=result.get("start_line"), end=result.get("end_line"), view=result.get("view"),
                source_bytes=result.get("bytes"), cursor=getattr(a, "cursor", None),
                bytes_out=len(json.dumps(result, ensure_ascii=False).encode("utf-8")))
        _emit_reading_page(a, result)
        return 0
    task_type = a.task_type or mod.detect_task_type(root, route)
    if a.reading_cmd == "open":
        try:
            readings = [] if a.content else None
            context = None
            explicit_context = bool(getattr(a, "context", False))
            metadata_only = bool(getattr(a, "metadata_only", False))
            plan = mod.reading_plan(root, route, a.stage)
            if explicit_context and not metadata_only and not a.content:
                context = mod.stage_context(plan)
            receipt_path = root / mod.RECEIPT_REL
            already = False
            if receipt_path.is_file():
                try:
                    previous = json.loads(receipt_path.read_text(encoding="utf-8"))
                    already = isinstance(previous.get("stages"), dict) and a.stage in previous["stages"]
                except (OSError, ValueError):
                    already = False
            record = mod.open_stage(root, route, task_type, a.stage, readings=readings, reset=a.reset)
            payload = {"route": route, "stage": a.stage, "status": "SOURCES_REGISTERED",
                       "files": record["files"], "detail_sources": record.get("detail_sources", []),
                       "metadata_only": metadata_only}
            if readings is not None:
                payload["readings"] = readings
            if context is not None:
                seen = {row["path"]: row["sha256"] for row in context["source_pages"]}
                registered = {row["path"]: row["sha256"] for row in record["files"]}
                if seen != registered:
                    raise ValueError("stage sources changed during context delivery; retry reading open")
                for page in context["source_pages"]:
                    if page.get("next_cursor"):
                        page["continue_command"] = (
                            f'"{sys.executable}" "{REPO / "scripts/h3av.py"}" reading page '
                            f'--project "{root}" --stage {a.stage} --path "{page["path"]}" '
                            f'--cursor "{page["next_cursor"]}" --text --max-lines 60')
                context["note"] += " 本次另已登记来源版本，仍不证明理解或审核。"
                payload["stage_context"] = context
                payload["mode"] = "context"
            elif metadata_only or a.content:
                payload["mode"] = "metadata_only" if metadata_only else "content"
            elif already and not a.reset:
                # Recovery path for a stage already registered: never repeat the full packet.
                stored = None
                try:
                    prev = json.loads(receipt_path.read_text(encoding="utf-8"))
                    stored = (prev.get("stages") or {}).get(a.stage)
                except (OSError, ValueError):
                    stored = None
                diff = mod._record_diff(stored, record) if stored else None
                payload.update({"mode": "resume", "status": "SOURCES_REGISTERED",
                                "changed_sources": diff,
                                "sources_index": [{"path": r["path"], "sha256": r["sha256"],
                                                   "total_lines": r["total_lines"]}
                                                  for r in record["files"]],
                                "recovery": mod.reading_resume(root, route, task_type, a.stage),
                                "note": "本阶段此前已登记：默认只返回变化来源与恢复摘要，不重复输出正文。"
                                        "需要原文用 reading page；需要限预算阶段正文包用 reading open --context。"})
            else:
                card = mod.stage_execution_card(plan)
                seen = {row["path"]: row["sha256"] for row in card["sources_index"]}
                registered = {row["path"]: row["sha256"] for row in record["files"]}
                if seen != registered:
                    raise ValueError("stage sources changed during card delivery; retry reading open")
                for page in card["execution_cards"]:
                    if page.get("next_cursor"):
                        page["continue_command"] = (
                            f'"{sys.executable}" "{REPO / "scripts/h3av.py"}" reading page '
                            f'--project "{root}" --stage {a.stage} --path "{page["path"]}" '
                            f'--cursor "{page["next_cursor"]}" --text --max-lines 60')
                payload.update({"mode": "execution_card", "execution_card": card,
                                "note": "来源已登记；默认返回精简执行卡与索引，不证明已理解或审核。"})
            _metric(root, "reading_open", route=route, stage=a.stage,
                    mode=payload.get("mode"),
                    bytes_out=len(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            print(json.dumps(payload, ensure_ascii=False))
            return 0
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            print(f"FAIL {exc}", file=sys.stderr)
            return 1
    if a.reading_cmd in ("status", "resume"):
        try:
            if a.reading_cmd == "status":
                result = mod.reading_status(root, route, task_type, a.stage)
            else:
                result = mod.reading_resume(root, route, task_type, a.stage)
            _metric(root, "reading_" + a.reading_cmd, route=route, stage=a.stage,
                    status=result.get("status"))
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            print(f"READING ERROR: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    errors = mod.verify_receipt(root, route, task_type, stage=a.stage)
    if a.json:
        print(json.dumps({"status": "PASS" if not errors else "BLOCKED",
                          "route": route, "task_type": task_type,
                          "issues": errors}, ensure_ascii=False, indent=2))
    else:
        print("H3AV READING VERIFY")
        print(f"Status: {'PASS' if not errors else 'BLOCKED'}")
        for e in errors:
            print(f"ERROR {e['code']}\nPath: {e['path']}\nReason: {e['reason']}\nAction: {e['action']}\n")
    return 0 if not errors else 1


def _run_preflight_child(cmd, *, cwd, env, timeout):
    """Run a preflight child with captured output, timeout and process-tree cleanup."""
    kwargs = dict(cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                  text=True, encoding="utf-8", errors="replace")
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            taskkill = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe")
            subprocess.run([taskkill if os.path.isfile(taskkill) else "taskkill",
                            "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            import signal
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
        try:
            proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
        raise
    return proc.returncode, out or "", err or ""


def cmd_run(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = gate_detect_route(root)
    route = a.route or route
    if not route:
        return _gate_emit("NOT_RUN", None, "preflight", [], [], ["无法确定路线"], a.json, NEXT_DEPS, None)
    if route == "galgame":
        return _gate_emit("NOT_RUN", route, "preflight", [], [],
                          ["galgame 路线不使用 run；启动 galgame_launcher.py 即可"], a.json, NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "generate")
    if scope_issues:
        return _gate_emit("BLOCKED", route, "preflight", scope_issues, [], [], a.json, NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return _gate_emit("BLOCKED", route, "preflight",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"RUN_REFUSED: {guard['reason']}"], a.json, NEXT_REPAIR, None)
    import describe_generation
    runner_args = forwarded_args(a.extra)
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--config")
    selected, _ = parser.parse_known_args(runner_args)
    config = selected.config or describe_generation.default_config(root)
    if not selected.config and config != "project.json":
        runner_args = [*runner_args, "--config", config]
    if config != "project.json":
        view = describe_generation.read_json(root / config)
        if not isinstance(view, dict) or not view or view.get("mode", route) != route:
            return _gate_emit("BLOCKED", route, "preflight",
                              [_gate_issue_of("E_CONFIG_VIEW", config, "所选配置不可读或业务路线不一致")],
                              [], [], a.json, NEXT_REPAIR, None)
    cap_issues = capability_gate(root, runtime=True, config=config) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return _gate_emit("BLOCKED", route, "preflight", cap_issues + _gate_reading_check(root, route, "preflight"), [],
                          ["RUN_REFUSED: DICI 硬要求未满足，拒绝执行"], a.json, NEXT_REPAIR, None)
    reading_issues = _gate_reading_check(root, route, "preflight")
    if reading_issues:
        return _gate_emit("BLOCKED", route, "preflight", reading_issues, [],
                          ["RUN_REFUSED: 阶段来源缺失或过期，拒绝执行"], a.json,
                          NEXT_REPAIR, None)
    readonly = bool(getattr(a, "preflight_only", False) or "--check" in runner_args)
    prepare_only = bool(getattr(a, "prepare_only", False))
    status, issues, advisories, _ = _gate_contract_check(root, route, "preflight", readonly or prepare_only)
    extra: list = []
    fs, fi, flines = _gate_format_check(root)
    issues += fi
    extra += flines
    ss, si, slines = _gate_scaffold_check(root)
    if ss != "SKIPPED":
        issues += si
        extra += slines
    if status != "PASS" or fs != "PASS" or ss == "BLOCKED" or issues:
        state = "NOT_RUN" if "NOT_RUN" in (status, fs, ss) else "BLOCKED"
        return _gate_emit(state, route, "preflight", issues, advisories,
                          extra + (["RUN_REFUSED: 执行前门禁未通过"] if not a.json else []),
                          a.json, NEXT_REPAIR, None)
    if not (root / "run_all.py").is_file():
        return _gate_emit("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_PROJECT_RUNNER_MISSING", "run_all.py",
                                          "工程根缺少 run_all.py；Skillpack 的 runner/run_all.py 以脚本所在目录为 BASE，不能替代工程内 Runner")],
                          [], ["RUN_REFUSED: 先运行 h3av build 生成工程内 run_all.py"], a.json,
                          NEXT_REPAIR, None)
    try:
        _, _, plan = describe_generation.resolve_launch(root, config, runner_args)
    except ValueError as exc:
        return _gate_emit("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_LAUNCH_ARGUMENT", config, str(exc))],
                          [], [], a.json, NEXT_REPAIR, None)
    summary = [f"执行配置 {config}", *describe_generation.launch_summary(plan)]
    if (root / "task/capability-requests.json").is_file():
        report = describe_generation.read_json(root / "task/capability-resolution.json")
        for item in report.get("requests", []):
            implementation = (item.get("selected") or {}).get("implementation_id") or "未选定"
            summary.append(f"{item['capability_id']} → {implementation} · {item['outcome']}")
    import runtime_paths
    try:
        env_state = runtime_paths.execution_environment(root, prepare=not readonly, root=REPO)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return _gate_emit("NOT_RUN", route, "preflight", [], advisories, [str(exc)], a.json, NEXT_DEPS, None)
    if not env_state["ok"]:
        return _gate_emit("NOT_RUN", route, "preflight", [], advisories,
                          ["E_EXECUTION_ENVIRONMENT: " + env_state["detail"]], a.json, NEXT_DEPS, None)
    summary += ["生成解释器：" + subprocess.list2cmdline(env_state["python"])]
    if getattr(a, "preflight_only", False) or prepare_only:
        # Preflight PASS 必须覆盖真实启动条件：调用工程内 Runner 的 --check
        # （含模型路径、参考槽位绑定、双音轨与 Dry Compile），但不启动服务、不提交任务。
        # 显式内部标记声明入口所有权：Runner 仍执行自身运行时合同与 Dry Compile，
        # 但不再反向回调 h3av 公共 CLI。
        check_env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_DRY_COMPILE": "1"}
        check_args = list(runner_args)
        if "--_h3av-preflighted" not in check_args:
            check_args = ["--_h3av-preflighted", *check_args]
        if "--check" not in check_args:
            check_args = ["--check", *check_args]
        check_cmd = [*env_state["python"], "-I", "-X", "utf8", str(root / "run_all.py"), *check_args]
        try:
            timeout = float(os.environ.get("H3AV_PREFLIGHT_TIMEOUT_S", "1800") or 0)
        except ValueError:
            timeout = 1800.0
        if timeout <= 0:
            timeout = 1800.0
        try:
            proc_rc, proc_stdout, proc_stderr = _run_preflight_child(
                check_cmd, cwd=root, env=check_env, timeout=timeout)
        except subprocess.TimeoutExpired:
            if a.json:
                print(json.dumps({
                    "status": "BLOCKED", "route": route, "stage": "preflight",
                    "issues": [{"code": "E_PREFLIGHT_TIMEOUT", "path": "run_all.py --check",
                                "reason": f"Runner --check 超过 {timeout:g}s 未结束；已终止子进程树",
                                "action": "查看日志定位卡点后重跑预检"}],
                    "advisories": [], "next_action": "NEXT_REPAIR"}, ensure_ascii=False))
            else:
                print(f"预检超时：Runner --check 超过 {timeout:g}s 未结束；已终止子进程树", file=sys.stderr)
            return 1
        combined = ((proc_stdout or "") + "\n" + (proc_stderr or "")).strip().splitlines()
        if proc_rc != 0:
            tail = [ln for ln in combined if ln.strip()][-12:]
            if a.json:
                print(json.dumps({
                    "status": "BLOCKED", "route": route, "stage": "preflight",
                    "issues": [{"code": "E_PREFLIGHT_RUNNER_CHECK", "path": "run_all.py --check",
                                "reason": "\n".join(tail), "action": "按 Dry Compile / 预检错误修复后重跑"}],
                    "advisories": [], "next_action": "NEXT_REPAIR"}, ensure_ascii=False))
            else:
                print("\n".join(combined), file=sys.stderr)
            return 1
        dry_lines = [ln for ln in combined if "Dry Compile OK" in ln]
        return _gate_emit("PASS", route, "preflight", [], advisories,
                          summary + dry_lines + [
                              "已完成离线预检与 Dry Compile；未启动引擎、未验证实时服务/显存，未提交任务"],
                          a.json, NEXT_PROCEED, None)
    if not a.json:
        print("\n".join(summary), flush=True)
    if a.json:
        print(json.dumps({"status": "PASS", "route": route, "stage": "preflight",
                          "issues": [], "next_action": "RUNNING"}, ensure_ascii=False))
    cmd = [*env_state["python"], "-I", "-X", "utf8", str(root / "run_all.py"), *runner_args]
    own_engine = (os.environ.get("H3AV_TASK_OWN_ENGINE") == "1"
                  and (root / "start_gen.ps1").is_file()
                  and not any(str(x) == "--base-url" or str(x).startswith("--base-url=")
                              for x in runner_args))
    if own_engine:
        # Detached Agent task: the worker owns a private engine process tree inside
        # its own detached session, so AI query timeouts never stop ComfyUI/Tela.
        import shutil
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if shell:
            launch = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", str(root / "start_gen.ps1"), *runner_args]
            return subprocess.run(launch, cwd=root, env={**os.environ, "H3_SKILLPACK_ROOT": str(REPO)}).returncode
    return subprocess.run(cmd, cwd=root, env={**os.environ, "H3_SKILLPACK_ROOT": str(REPO)}).returncode


TELA_ENV_TOOL = REPO / "tools" / "tela_env.py"
TELA_SETUP_TOOL = REPO / "tools" / "setup_tela.py"
SMOKE_MATRIX_TOOL = REPO / "tools" / "engine_smoke_matrix.py"


def cmd_tela(a) -> int:
    """Tela 能力位与依赖入口。默认只做解析与检查：不启动服务、不跑模型。

    setup ensure 是唯一例外：显式 --yes 时才从官方仓库下载缺失底模。
    """
    what = a.tela_cmd
    if what == "smoke":
        if not SMOKE_MATRIX_TOOL.is_file():
            print("FAIL 找不到 tools/engine_smoke_matrix.py", file=sys.stderr)
            return 3
        args = ["--project", a.project, "--engines", "tela"]
        if a.json:
            args.append("--json-out")
            args.append(str(Path(a.project) / "task" / "tela-smoke-matrix.json"))
        # 永远不带 --run：静态审计不碰模型
        return subprocess.run([sys.executable, "-I", "-X", "utf8",
                               str(SMOKE_MATRIX_TOOL), *args]).returncode

    if not TELA_ENV_TOOL.is_file():
        print("FAIL 找不到 tools/tela_env.py", file=sys.stderr)
        return 3

    if what == "capabilities":
        args = ["capabilities"] + (["--json"] if a.json else [])
    elif what == "resolve":
        if not a.task:
            print("FAIL tela resolve 需要 --task <能力位 id>（见 tela capabilities）", file=sys.stderr)
            return 2
        args = ["resolve", "--task", a.task] + (["--json"] if a.json else [])
        if a.models:
            args += ["--models", a.models]
    elif what == "doctor":
        args = ["doctor"] + (["--json"] if a.json else [])
        if a.models:
            args += ["--models", a.models]
    elif what == "drift":
        args = ["drift"] + (["--json"] if a.json else [])
    elif what == "setup":
        mode = getattr(a, "setup_cmd", "plan")
        if mode == "plan":
            if not TELA_SETUP_TOOL.is_file():
                print("FAIL 找不到 tools/setup_tela.py", file=sys.stderr)
                return 3
            args = [str(TELA_SETUP_TOOL), "plan",
                    "--tier", getattr(a, "tier", "auto"),
                    "--preset", getattr(a, "preset", "video")]
            if a.json:
                args.append("--json")
            if a.models:
                args += ["--models", a.models]
            return subprocess.run([sys.executable, "-I", "-X", "utf8", *args]).returncode
        args = ["ensure-ref2va", "--tier", getattr(a, "tier", "auto")]
        if getattr(a, "yes", False):
            args.append("--yes")
        if a.json:
            args.append("--json")
        if a.models:
            args += ["--models", a.models]
    else:
        args = ["check"] + (["--json"] if a.json else [])
        if a.models:
            args += ["--models", a.models]
    return subprocess.run([sys.executable, "-I", "-X", "utf8",
                           str(TELA_ENV_TOOL), *args]).returncode


def cmd_model_plan(a) -> int:
    """转发模型方案目录 / model-plan 校验与解析；不复制第二套规则。"""
    args = list(getattr(a, "rest", []) or [])
    if args and args[0] == "--":
        args = args[1:]
    return subprocess.call([sys.executable, "-X", "utf8", "-B",
                            str(REPO / "tools" / "model_plan.py"), *args])


def cmd_film_review(a) -> int:
    """转发成片技术审查：真实帧 / 切点 / 字幕证据包。"""
    args = list(getattr(a, "rest", []) or [])
    if args and args[0] == "--":
        args = args[1:]
    return subprocess.call([sys.executable, "-X", "utf8", "-B",
                            str(REPO / "tools" / "film_review.py"), *args])


def cmd_capability(a) -> int:
    """转发 DICI 能力目录 / 能力请求解析；不复制第二套语义。"""
    args = list(getattr(a, "rest", []) or [])
    if args and args[0] == "--":
        args = args[1:]
    return subprocess.call([sys.executable, "-X", "utf8", "-B",
                            str(REPO / "tools" / "capability_engine.py"), *args])


def cmd_diagnose(a) -> int:
    """统一只读诊断入口：根因、配置漂移、工作流接线与过期回执。"""
    import diagnose
    report = diagnose.diagnose(a.project, a.stage)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("status") == "PASS" else 1


def capability_gate(root: Path, *, runtime: bool = False, config: str = "project.json") -> list[dict]:
    """Fail closed at the official video execution boundary; never rewrite a decision."""
    try:
        import capability_decision as cd
        errors = cd.verify_receipt(root, config) if runtime else cd.verify(root)
    except Exception as exc:
        errors = [f"capability gate unavailable: {exc}"]
    return [_gate_issue_of("E_CAPABILITY_DECISION_BLOCKED", "task/capability-decisions.json", message)
            for message in errors]


def cmd_upscale(a) -> int:
    """Tela 官方超分：默认 dry-run，--execute 才执行。

    只允许 Tela 原生 --upscaler（relayvsr / seedvr2 / seedvr2-7b）；
    版本低于 0.5.19 直接失败，不回退任何本地第三方工具。
    """
    import tela_upscale

    extra = {}
    for item in a.extra or []:
        if "=" not in item:
            print(f"FAIL --extra 需要 key=value：{item}", file=sys.stderr)
            return 2
        key, value = item.split("=", 1)
        extra[key.strip()] = value.strip()
    src = Path(a.input).expanduser()
    out = Path(a.output).expanduser() if a.output else src.with_name(
        f"{src.stem}_upscaled_x{a.scale:g}{src.suffix or '.mp4'}"
    )
    try:
        rep = tela_upscale.run_upscale(
            src, out, route=a.route, scale=a.scale, tela_bin=a.tela_bin,
            extra=extra, execute=a.execute, timeout_s=a.timeout,
            models_dir=a.models or os.environ.get("TELA_MODELS") or None,
            auto_segment=not getattr(a, "no_segment", False),
            segment_seconds=(getattr(a, "segment_seconds", 0.0) or None),
        )
    except tela_upscale.UpscaleError as exc:
        if a.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"ok": True, **rep}, ensure_ascii=False, indent=2))
    else:
        if rep.get("segmented") or rep.get("segments"):
            print(f"分段放大：{rep.get('segment_count') or len(rep.get('segments') or [])} 段"
                  f"（切法 {rep.get('split_mode')}，估算帧缓冲 "
                  f"{(rep.get('estimated_bytes') or 0) / (1 << 30):.1f} GiB，预算 "
                  f"{(rep.get('ram_budget_bytes') or 0) / (1 << 30):.1f} GiB）")
            for seg in rep.get("segments") or []:
                print(f"  段 {seg['index']}: 起始帧 {seg['start_frame']} / {seg['frames']} 帧"
                      f" @ {seg['start_time']}s")
                print("    " + " ".join(seg.get("command") or []))
        else:
            print(" ".join(rep["command"]))
        print("dry-run；加 --execute 才会执行。" if not rep["executed"]
              else f"完成：{rep['output']}（{rep['bytes']} bytes）")
    return 0


def cmd_review(a) -> int:
    import json
    import review_receipt as rr
    try:
        if a.rcmd == "audit":
            root = Path(a.project).resolve()
            route = a.route or gate_detect_route(root)[0]
            try:
                doc = rr.run_prompt_audit(root, route, a.reviewer_command, timeout=a.timeout,
                                          include_source_text=a.include_source_text)
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
                print(json.dumps({"status": "NOT_RUN", "reason": str(exc),
                                  "note": "No new review verdict issued; inspect prior evidence separately."}, ensure_ascii=False))
                return 3
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0 if doc["status"] == "REVIEW_RETURNED" else 1
        if a.rcmd == "write":
            doc = rr.write_receipt(a.project, reviewer=a.reviewer,
                                   artifacts=a.artifact, request_rel=a.request)
        else:
            doc = rr.write_skip(a.project, confirmation_id=a.confirmation_id,
                                reason=a.reason)
    except (OSError, ValueError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    if sys.version_info[:2] < (3, 9):
        print(f"Python {platform.python_version()} 低于最低要求 3.9："
              "Runner 需要 Python 3.9+（建议 3.13）。"
              "设置 H3AV_PYTHON 或把 3.9+ 加到 PATH 后重试。", file=sys.stderr)
        return 3
    argv = sys.argv[1:]
    if argv and argv[0] == "image":
        if argv[1:2] == ["asset"]:
            import gen_image
            return gen_image.main(argv[2:])
        import storyboard_preview
        return storyboard_preview.main(argv[1:])
    if argv and argv[0] == "storyboard":
        import drama_board
        return drama_board.main(argv[1:])
    if argv and argv[0] == "subtitle":
        import subtitle_delivery
        return subtitle_delivery.main(argv[1:])
    if argv and argv[0] == "edit":
        import edit_plan
        return edit_plan.main(argv[1:])
    if argv and argv[0] == "audio":
        import audio_production
        return audio_production.main(argv[1:])
    if argv and argv[0] == "private":
        import private_library
        return private_library.main(argv[1:], DATA_HOME, REPO)
    # engines retire 是引擎退役门禁，不是引擎扫描：在转发给 project_cli 之前拦下，
    # 否则会被 project_cli 的 engines 子命令当成未知参数。
    if len(argv) >= 2 and argv[0] == "engines" and argv[1] == "retire":
        return dispatch_retire(argv[2:])
    if argv and argv[0] in PROJECT_CLI_CMDS:
        return dispatch_project_cli(argv)
    ap = argparse.ArgumentParser(description="H3 AutoVideo Portable Core (cross-Agent)")
    ap.add_argument("--version", action="version",
                    version=f"H3 AutoVideo Skillpack {version_facts()['package_version']} "
                            f"(core {VERSION})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("image", help="本地图片生产，asset 生成资产，--project P preview 编排分镜")
    sub.add_parser("storyboard", help="短剧逐镜预览，核对局部参考槽、台词与构图")
    sub.add_parser("subtitle", help="独立字幕交付 sidecar/soft/burn")
    sub.add_parser("edit", help="短剧成片剪辑 check/render/verify")
    sub.add_parser("audio", help="声音资产、独立配音/音乐/音效、对白切片与终混（audio --help）")
    sub.add_parser("private", help="私人创作资料库：init/status/policy/save/search（private --help）")
    ver = sub.add_parser("version", help="版本、仓库地址与升级步骤")
    ver.add_argument("--json", action="store_true")
    cp = sub.add_parser("compat", help="Python / 核心 / Tela 版本支持范围与能力门槛")
    cp.add_argument("--json", action="store_true")
    doc = sub.add_parser("doctor")
    doc.add_argument("--strict", action="store_true",
                     help="文件指纹不符也算失败（发布/CI 用）")
    man = sub.add_parser("manifest")
    man.add_argument("--check", action="store_true",
                     help="只报告清单与工作树的差异（CI 用）；默认直接对齐并写回")
    sub.add_parser("test", help="轻量离线 CLI 冒烟；不运行引擎或 AI")
    host = sub.add_parser("host", help="workspace-local host entry status or explicit attach")
    hostsub = host.add_subparsers(dest="host_cmd", required=True)
    for name in ("status", "attach"):
        h = hostsub.add_parser(name)
        h.add_argument("--host", choices=tuple(HOST_ENTRY_FILES), required=True)
        h.add_argument("--workspace", required=True, help="existing project workspace directory")
        if name == "attach":
            h.add_argument("--apply", action="store_true", help="explicitly create missing entry; default preview")
        h.set_defaults(apply=False)
    sub.add_parser("skill-source")
    sub.add_parser("install-dsh", help="explicitly install DSH cards and local references without overwriting user files")
    up = sub.add_parser("update"); up.add_argument("--check", action="store_true")
    up.add_argument("--force", action="store_true")
    kp = sub.add_parser("knowledge"); ksub = kp.add_subparsers(dest="kcmd", required=True)
    kr = ksub.add_parser("register"); kr.add_argument("path")
    kr.add_argument("--category", default="general")
    kr.add_argument("--scope", default="user_global")
    kr.add_argument("--priority", type=int, default=100)
    kb = ksub.add_parser("browse", help="无需关键词浏览知识索引与四态（不自动读正文）")
    kb.add_argument("--route", help="可选路线（dance/drama/motion_transfer/music 或合同内独立路线）；省略则展示全局导航")
    kb.add_argument("--stage", default="design", choices=("intake", "design", "prompts", "capability", "build", "preflight"))
    kb.add_argument("--project", help="可选工程目录：读取 task/creative_context.json 的 knowledge_policy 解析 selected/excluded")
    ks = ksub.add_parser("search"); ks.add_argument("terms", nargs="+")
    ks.add_argument("--limit", type=int)
    ks.add_argument("--project", help="可选工程目录：excluded 状态的知识不返回命中")
    ks.add_argument("--route", help="可选路线（与 --project 一起用于知识策略解析）")
    knowledge_source = ks.add_mutually_exclusive_group()
    knowledge_source.add_argument("--director", action="store_true", help="按意图查少量导演试演与实施边界")
    knowledge_source.add_argument("--motion", action="store_true", help="仅查内置动作原文及编号")
    import reading_receipt as _reading_contract
    _kb_libraries = tuple(_reading_contract.load_contract().get("progressive", {}).get("knowledge_libraries", {}))
    knowledge_source.add_argument("--library", choices=("all",) + _kb_libraries,
                                  help="定位内置专业知识的原文章节，不扫描用户目录")
    ks.add_argument("--neighbors", type=int, choices=range(4), default=1, help="同族原文相邻动作数量（不是相似度）")
    ks.add_argument("--exclude-motion", action="append", default=[], help="仅 --motion：本次探索暂避已采用的动作 ID，可重复；不是编舞禁止项")
    kctx = ksub.add_parser("context", help="按项目 knowledge_policy 与镜头 knowledge_refs 输出镜头级知识注入（只读）")
    kctx.add_argument("--project", required=True)
    kctx.add_argument("--route", choices=("dance", "drama", "motion_transfer", "galgame"), default=None)
    kctx.add_argument("--shot", default=None, help="只查看指定镜头 ID")
    kchk = ksub.add_parser("check", help="知识分层/排除/授权事实检查（仓库索引或项目）")
    kchk.add_argument("--project", default=None)
    kchk.add_argument("--route", choices=("dance", "drama", "motion_transfer", "galgame"), default=None)
    kchk.add_argument("--repo", action="store_true", help="检查知识索引、注册表、依赖与 L3 是否被列为必读/默认导航")
    ksub.add_parser("verify")

    tp = sub.add_parser("tela", help="Tela 能力位与依赖（check 只读；setup ensure 可下载官方底模）")
    tsub = tp.add_subparsers(dest="tela_cmd", required=True)
    tc = tsub.add_parser("capabilities", help="列出 15 个能力位、状态与下一步")
    tc.add_argument("--json", action="store_true")
    tc.set_defaults(fn=cmd_tela)
    tr = tsub.add_parser("resolve", help="按能力位解析：登记/验证/依赖/就绪")
    tr.add_argument("--task", required=True, help="能力位 id，如 video.ref2va")
    tr.add_argument("--json", action="store_true")
    tr.add_argument("--models", help="模型目录（核对权重是否在场）")
    tr.set_defaults(fn=cmd_tela)
    td = tsub.add_parser("doctor", help="转发 tela doctor（只读扫描目录与格式）")
    td.add_argument("--json", action="store_true")
    td.add_argument("--models")
    td.set_defaults(fn=cmd_tela)
    tdr = tsub.add_parser("drift", help="用 render --help 反查登记：哪一位和上游对不上")
    tdr.add_argument("--json", action="store_true")
    tdr.set_defaults(fn=cmd_tela)
    ts = tsub.add_parser("setup", help="依赖计划：缺什么、官方下载命令；不执行下载")
    tssub = ts.add_subparsers(dest="setup_cmd", required=True)
    tsp = tssub.add_parser("plan", help="打印缺失清单与官方下载地址（只读）")
    tsp.add_argument("--tier", choices=("auto", "int8", "nvfp4"), default="auto")
    tsp.add_argument("--preset", choices=("video", "image", "all"), default="video")
    tsp.add_argument("--json", action="store_true")
    tsp.add_argument("--models")
    tsp.set_defaults(fn=cmd_tela)
    tse = tssub.add_parser("ensure", help="补齐官方 Ref2VA 底模（缺省 dry-run，--yes 才下载）")
    tse.add_argument("--tier", choices=("auto", "int8", "nvfp4"), default="auto")
    tse.add_argument("--yes", action="store_true", help="确认下载官方底模")
    tse.add_argument("--json", action="store_true")
    tse.add_argument("--models")
    tse.set_defaults(fn=cmd_tela)
    tsm = tsub.add_parser("smoke", help="Tela 静态审计（绝不真跑）")
    tsm.add_argument("--project", required=True)
    tsm.add_argument("--json", action="store_true",
                     help="同时把 matrix-result/v1 写到 <project>/task/tela-smoke-matrix.json")
    tsm.set_defaults(fn=cmd_tela)

    us = sub.add_parser("upscale", help="Tela 官方超分（默认 dry-run，--execute 才执行）")
    us.add_argument("--input", required=True, help="输入视频或图片")
    us.add_argument("--output", default="", help="输出文件；缺省在输入旁加 _upscaled_xN")
    us.add_argument("--route", choices=("relayvsr", "seedvr2", "seedvr2-7b"),
                    default="relayvsr")
    us.add_argument("--scale", type=float, default=2.0)
    us.add_argument("--tela-bin", default="")
    us.add_argument("--models", default="", help="Tela 模型根；缺省读 TELA_MODELS")
    us.add_argument("--extra", action="append", default=[], metavar="KEY=VALUE",
                    help="官方修饰符，如 detail=1.0、interval=15、color-fix=lab")
    us.add_argument("--segment-seconds", type=float, default=0.0,
                    help="分段放大目标时长（秒）；0=按可用内存自动判断是否需要分段")
    us.add_argument("--no-segment", action="store_true", help="关闭分段放大（整段一次跑）")
    us.add_argument("--timeout", type=int, default=7200)
    us.add_argument("--execute", action="store_true", help="真正执行；缺省只打印命令")
    us.add_argument("--json", action="store_true")
    us.set_defaults(fn=cmd_upscale)

    def _gate_common(p, routes=GATE_ROUTES):
        p.add_argument("--project", default=".", help="项目根目录")
        p.add_argument("--json", action="store_true", help="stdout 仅输出机器对象")
        p.add_argument("--route", choices=routes, default=None)

    wf = sub.add_parser("workflow", help="分析外部 ComfyUI 视频工作流，仅生成本地接入草案")
    wf.add_argument("source", help="UI 或 API JSON")
    wf.add_argument("--intake", required=True, help="新的本地分析目录")
    wf.add_argument("--output-node", help="多保存节点时指定分析目标")
    qp = sub.add_parser("quality-probe", help="Tela 16GB 首次探测计划或核验已有样片，不执行生成")
    qp.add_argument("--project", required=True)
    qp.add_argument("--seed", type=int, default=336, help="预期固定非零种子，默认 336")
    qp.add_argument("--samples", help="已有 NVFP4 样片与日志目录")
    qp.add_argument("--measurements", help="按视频 SHA256 关联的原始测量记录 JSON")
    qp.add_argument("--out", help="新建报告和匿名对比目录，默认只输出 JSON")
    gi = sub.add_parser("inspect", help="读取项目、路线、阶段与产物状态（只读）")
    _gate_common(gi)
    gi.add_argument("--config", help="预览指定工程配置文件")
    gi.add_argument("--run-arg", action="append", help="预览本次覆盖，可重复，如 --run-arg=--segments=S02")
    gi.add_argument("--contracts", action="store_true", help="输出当前路线的产物合同索引（路径/类型/依赖/模板）")
    gi.add_argument("--artifact", help="输出单个产物的字段契约（必填/类型/枚举/依赖/可用资源 ID）")
    gi.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    gi.add_argument("--stage", choices=GATE_STAGES)
    gi.set_defaults(fn=cmd_inspect)
    ct = sub.add_parser("contract", help="产物合同描述 / 确定性模板 / 局部校验")
    ctsub = ct.add_subparsers(dest="contract_cmd", required=True)
    ctd = ctsub.add_parser("describe", help="描述当前路线的产物合同与字段")
    _gate_common(ctd)
    ctd.add_argument("--artifact", help="只描述单个产物 ID")
    ctd.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    ctd.add_argument("--stage", choices=GATE_STAGES)
    ctd.set_defaults(fn=cmd_contract)
    cts = ctsub.add_parser("scaffold", help="生成最小合法结构（仅填确定性事实，列出缺失字段）")
    _gate_common(cts)
    cts.add_argument("--artifact", required=True)
    cts.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    cts.add_argument("--write", action="store_true", help="写入产物路径（已存在则拒绝，除非 --force）")
    cts.add_argument("--force", action="store_true")
    cts.set_defaults(fn=cmd_contract)
    ctv = ctsub.add_parser("validate", help="局部只读校验单个产物或单个提示词文件")
    _gate_common(ctv)
    ctv.add_argument("--artifact")
    ctv.add_argument("--file")
    ctv.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    ctv.set_defaults(fn=cmd_contract)
    ab = sub.add_parser("audit-basis", help="只读输出当前审计对象和依据哈希及来源，不签发 PASS")
    _gate_common(ab, routes=(*GATE_ROUTES, "music"))
    ab.add_argument("--sync", action="store_true", help="更新已有批次的事实摘要，变更部分标为 NOT_RUN")
    ab.set_defaults(fn=cmd_audit_basis)
    gc = sub.add_parser("check", help="执行当前阶段全部适用的确定性门禁（合同+格式+骨架）")
    _gate_common(gc)
    gc.add_argument("--stage", choices=GATE_STAGES + ("retire",), default=None,
                    help="缺省时按产物存在链自动识别；retire 走引擎退役门禁")
    gc.add_argument("--no-write", action="store_true", help="audit only，不写 gate-status.json")
    gc.add_argument("--artifact", help="局部只读校验单个产物（不写 gate-status.json）")
    gc.add_argument("--file", help="局部只读校验单个提示词文件（含 Shot 合同）")
    gc.add_argument("--changed", action="store_true", help="仅校验相对上次门禁基线发生变化的产物")
    gc.add_argument("--parallel", action="store_true", help="可选：并行执行互相独立的局部文件检查")
    gc.set_defaults(fn=cmd_check)
    gb = sub.add_parser("build", help="通过 prompts 门禁后编译工程（调用 task/build.py）")
    _gate_common(gb)
    gb.add_argument("--preflight-only", action="store_true", help="只验证编译条件")
    gb.add_argument("extra", nargs=argparse.REMAINDER, help="透传给 task/build.py 的参数")
    gb.set_defaults(fn=cmd_build)
    gcp = sub.add_parser("compile", help="确定性编译派生产物（segment-plan / drama contexts / galgame visual plan）")
    _gate_common(gcp)
    gcp.add_argument("--target", choices=("segment-plan", "drama-job-contexts", "galgame-visual-plan"))
    gcp.add_argument("--dry-run", action="store_true", help="只计算与比对，不写文件")
    gcp.set_defaults(fn=cmd_compile)
    gmt = sub.add_parser("metrics", help="查看工程执行测量摘要（task/metrics.jsonl，不含 token 估算）")
    gmt.add_argument("--project", default=".")
    gmt.add_argument("--repo", action="store_true", help="开发侧脚本、进程调用和工程产物预算")
    gmt.set_defaults(fn=cmd_metrics)
    gr = sub.add_parser("run", help="通过 preflight 门禁后执行生成（调用 runner/run_all.py）")
    _gate_common(gr)
    prep = gr.add_mutually_exclusive_group()
    prep.add_argument("--preflight-only", action="store_true", help="只读验证执行条件，不安装依赖、不启动 Runner")
    prep.add_argument("--prepare-only", action="store_true", help="通过合同后准备项目生成环境，不启动 Runner（启动器使用）")
    gr.add_argument("extra", nargs=argparse.REMAINDER, help="透传给 run_all.py 的参数（如 --silent）")
    gr.set_defaults(fn=cmd_run)
    rd = sub.add_parser("reading", help="必读 Skill/知识库的机器回执（open 读取登记，verify 只核对）")
    rdsub = rd.add_subparsers(dest="reading_cmd", required=True)
    import reading_receipt
    for name in ("plan", "page"):
        query = rdsub.add_parser(name, help="只读阶段资料清单" if name == "plan" else "按 UTF-8 正文字节分页")
        _gate_common(query, routes=tuple(GATE_ROUTES) + tuple(reading_receipt.standalone_routes()))
        query.add_argument("--stage", choices=reading_receipt.STAGES)
        query.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
        query.add_argument("--skill", choices=reading_receipt.STANDALONE_SKILLS,
                           help="无视频工程时按专业查询（--route music 等价 --skill music-director）")
        if name == "plan":
            query.add_argument("--brief", action="store_true", help="仅返回核心与焦点原文索引及来源变化")
        if name == "page":
            query.add_argument("--path", help="合同内原文路径；--skill 单独使用时默认核心入口")
            query.add_argument("--start", type=int, default=1)
            query.add_argument("--end", type=int)
            query.add_argument("--max-bytes", type=int, default=8192)
            query.add_argument("--max-lines", type=int, default=60)
            query.add_argument("--text", action="store_true", help="首行游标与原文分离；适合有限行数的工具输出")
            query.add_argument("--section", help="精确 Markdown 章节标题，含下级小节，可按游标续读")
            query.add_argument("--outline", action="store_true", help="分页列出标题及原文起止行")
            query.add_argument("--cursor")
        query.set_defaults(fn=cmd_reading)
    rdo = rdsub.add_parser("open", help="登记指定阶段的当前来源（默认精简执行卡）")
    rdo.add_argument("--project", default=".", help="项目根目录")
    rdo.add_argument("--route", choices=GATE_ROUTES, default=None)
    rdo.add_argument("--task-type", default=None)
    rdo.add_argument("--json", action="store_true")
    rdo_context = rdo.add_mutually_exclusive_group()
    rdo_context.add_argument("--context", action="store_true", help="显式输出限预算阶段正文包（32 KiB 原文）")
    rdo_context.add_argument("--content", action="store_true", help="兼容：输出全部当前核心正文，不限默认上下文包预算")
    rdo_context.add_argument("--metadata-only", action="store_true", help="仅登记来源身份，不输出正文；非阅读")
    rdo.add_argument("--stage", choices=reading_receipt.STAGES, required=True)
    rdo.add_argument("--reset", action="store_true", help="仅 intake：重登记当前来源合同，不改创作产物")
    rdo.set_defaults(fn=cmd_reading)
    for name, help_text in (("status", "只读查看阶段来源登记状态"),
                            ("resume", "上下文恢复摘要：任务状态、来源状态与变化项")):
        rdr = rdsub.add_parser(name, help=help_text)
        rdr.add_argument("--project", default=".", help="项目根目录")
        rdr.add_argument("--route", choices=GATE_ROUTES, default=None)
        rdr.add_argument("--task-type", default=None)
        rdr.add_argument("--json", action="store_true")
        rdr.add_argument("--stage", choices=reading_receipt.STAGES)
        rdr.set_defaults(fn=cmd_reading)
    rdv = rdsub.add_parser("verify", help="只核对回执与当前文件，不写任何文件")
    rdv.add_argument("--project", default=".", help="项目根目录")
    rdv.add_argument("--route", choices=GATE_ROUTES, default=None)
    rdv.add_argument("--task-type", default=None)
    rdv.add_argument("--json", action="store_true")
    rdv.add_argument("--stage", choices=reading_receipt.STAGES)
    rdv.set_defaults(fn=cmd_reading)
    rv = sub.add_parser("review", help="写正式审片回执（receipt）或用户跳过回执（skip）")
    rvsub = rv.add_subparsers(dest="rcmd", required=True)
    ra = rvsub.add_parser("audit", help="调用明确选定的独立评审进程，审当前完整视频提示词；不签发成片回执")
    ra.add_argument("--project", default=".")
    ra.add_argument("--route", choices=("dance", "drama", "motion_transfer"))
    ra.add_argument("--timeout", type=int, default=600)
    ra.add_argument("--include-source-text", action="store_true",
                    help="旧参数，提示词艺术审核拒绝附加原始资料")
    ra.add_argument("--reviewer-command", nargs=argparse.REMAINDER, required=True,
                    help="仅用户已明确授权的外部评审适配器命令（放最后）；普通任务不需要此命令")
    ra.set_defaults(fn=cmd_review)
    rw = rvsub.add_parser("write", help="写 task/reviews/receipt.json")
    rw.add_argument("--project", default=".")
    rw.add_argument("--reviewer", required=True)
    rw.add_argument("--artifact", action="append", default=[],
                    help="被审产物相对路径，可重复")
    rw.add_argument("--request", default="task/review-request.md")
    rw.set_defaults(fn=cmd_review)
    rs = rvsub.add_parser("skip", help="写 task/reviews/skip.json")
    rs.add_argument("--project", default=".")
    rs.add_argument("--confirmation-id", required=True)
    rs.add_argument("--reason", default="user declined review")
    rs.set_defaults(fn=cmd_review)
    mp = sub.add_parser("model-plan",
                        help="模型目录体检、model-plan 校验与解析（转发 tools/model_plan.py）")
    mp.add_argument("rest", nargs=argparse.REMAINDER)
    mp.set_defaults(fn=cmd_model_plan)
    fr = sub.add_parser("film-review", help="成片技术审查：切点 / 联系表 / 字幕行宽与 CPS")
    fr.add_argument("rest", nargs=argparse.REMAINDER)
    fr.set_defaults(fn=cmd_film_review)
    cp2 = sub.add_parser("capability",
                         help="DICI 能力目录、能力请求校验与解析（转发 tools/capability_engine.py）")
    cp2.add_argument("rest", nargs=argparse.REMAINDER)
    cp2.set_defaults(fn=cmd_capability)
    dg = sub.add_parser("diagnose", help="统一只读工程诊断：根因 / 配置漂移 / 双音轨接线 / 过期回执")
    dg.add_argument("--project", default=".")
    dg.add_argument("--stage", default="build")
    dg.set_defaults(fn=cmd_diagnose)

    a = ap.parse_args()
    if a.cmd == "knowledge" and a.kcmd == "check":
        a.registered_commands = set(sub.choices).union(PROJECT_CLI_CMDS)
    if a.cmd == "init": return cmd_init(a)
    if a.cmd == "status": return cmd_status(a)
    if a.cmd == "version": return cmd_version(a)
    if a.cmd == "compat": return cmd_compat(a)
    if a.cmd == "doctor": return cmd_doctor(a)
    if a.cmd == "manifest": return cmd_manifest(a)
    if a.cmd == "test": return cmd_test(a)
    if a.cmd == "host": return cmd_host(a)
    if a.cmd == "skill-source": return cmd_skill_source(a)
    if a.cmd == "install-dsh": return cmd_install_dsh(a)
    if a.cmd == "update": return cmd_update(a)
    if a.cmd == "workflow":
        args = [a.source, "--intake", a.intake]
        if a.output_node:
            args.extend(["--output-node", a.output_node])
        return subprocess.call([sys.executable, "-X", "utf8", "-B", str(REPO / "tools/analyze_workflow.py"), *args])
    if a.cmd == "quality-probe":
        import tela_quality_probe
        return tela_quality_probe.main(a, REPO)
    if a.cmd == "inspect": return cmd_inspect(a)
    if a.cmd == "contract": return cmd_contract(a)
    if a.cmd == "audit-basis": return cmd_audit_basis(a)
    if a.cmd == "check": return cmd_check(a)
    if a.cmd == "build": return cmd_build(a)
    if a.cmd == "compile": return cmd_compile(a)
    if a.cmd == "metrics": return cmd_metrics(a)
    if a.cmd == "run": return cmd_run(a)
    if a.cmd == "reading": return cmd_reading(a)
    if a.cmd == "review": return cmd_review(a)
    if a.cmd == "model-plan": return cmd_model_plan(a)
    if a.cmd == "film-review": return cmd_film_review(a)
    if a.cmd == "capability": return cmd_capability(a)
    if a.cmd == "diagnose": return cmd_diagnose(a)
    if a.cmd == "tela": return cmd_tela(a)
    if a.cmd == "upscale": return cmd_upscale(a)
    if getattr(a, "kcmd", None) == "register": return cmd_knowledge_register(a)
    if getattr(a, "kcmd", None) == "browse": return cmd_knowledge_browse(a)
    if getattr(a, "kcmd", None) == "search": return cmd_knowledge_search(a)
    if getattr(a, "kcmd", None) == "context": return cmd_knowledge_context(a)
    if getattr(a, "kcmd", None) == "check": return cmd_knowledge_check(a)
    if getattr(a, "kcmd", None) == "verify": return cmd_knowledge_verify(a)
    return 2


if __name__ == "__main__":
    # CLI JSON is consumed by UTF-8 clients even under a Windows legacy code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())

#!/usr/bin/env python3
"""H3 AutoVideo Portable Core - one command line for every Agent host.

Cross-Agent by design: no host/Hook/API dependency. Any agent with a shell
calls `python scripts/h3av.py <cmd>`. All personal data lives OUTSIDE the
official skillpack repo in ~/.h3-autovideo (or H3AV_HOME), never in Git.

Commands (phase 1):
  init                 one-time setup; idempotent; never repeats wizard
  status               show installation / initialization / knowledge state
  doctor               verify dirs, permissions, version fingerprints
  update --check       check GitHub version (cached, offline-safe, never writes)
  knowledge register   read-only registration of an existing user knowledge dir
  knowledge search     locate registered knowledge (--semantic for local vector recall)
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

Commands (阶段推进 — 创作日常只走 task advance，其余为按需诊断/干预入口):
  task advance         统一任务推进：内部自动派生执行合同、编译与真实技术预检
  inspect              读取项目、业务路线、当前阶段、产物状态（只读）
  check / build / run  按需手动执行阶段检查、工程编译与运行（task advance 内部已覆盖派生与检查）
  review write/skip    正式审片回执 / 用户跳过回执
  capability           H3/引擎能力事实查询与可选请求解析（list/check/resolve；决策不由 JSON 理由门禁裁决）

  AI 阶段推进日常统一走 task advance；inspect / check / build / run 供只读诊断与手动干预：真遇技术阻断时输出
  具体原因与处理方向，调整设计或绑定后重跑 task advance。内部
  检查模块（gate.py / final_format.py / check_deliverables.py）由这里调度，不直接对 AI 暴露。

Rule: read-only by default. `tela setup ensure --yes` is the only download path inside this
CLI (官方 Ref2VA 底模); engine-level installers `tools/setup_comfyui.py apply --confirmed`
and `tools/setup_tela.py apply --confirmed` are separate scripts that require an explicit user
confirmation flag. Engine execution in this CLI is limited to `run` (via Runner) and `upscale --execute`. No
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
import tempfile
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
import gate
from gate import (GATE_ROUTES, GATE_STAGES, GATE_PLAN_CANDIDATES, GATE_PROMPT_PATTERN,
                  gate_detect_route, gate_detect_stage, gate_deps_state, load_tool,
                  _run_preflight_child, _gate_format_check)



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
TEXT_SUFFIXES = {".py", ".rpy", ".md", ".json", ".yaml", ".yml", ".txt", ".toml", ".cfg",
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

    for base in (cwd / ".agents/skills", cwd / ".workbuddy/skills",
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


def _live_git_commit() -> str | None:
    """仓库当前 HEAD 短哈希；无 git、非仓库或超时时返回 None，由调用方回退到 VERSION.json 记录值。"""
    try:
        out = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short=7", "HEAD"],
                             capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (out.stdout or "").strip()
    return text if out.returncode == 0 and text else None


def detect_official_version() -> dict:
    v = read_json(VERSION_FILE) or {}
    m = read_json(PACKAGE_MANIFEST) or {}
    return {
        "package_id": v.get("package_id") or "h3-autovideo-skillpack",
        "package_version": v.get("package_version") or m.get("version"),
        "git_commit": _live_git_commit() or v.get("git", {}).get("source_commit") or v.get("git", {}).get("commit"),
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
        "  2) 用 install --target <skills 目录> 装过标准卡片的宿主：重跑同一命令；冲突先核对并把旧副本移出目录备份，再重跑、重启",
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
    state = {"below_min": "低于最低支持", "supported": "默认支持",
             "unknown": "版本未识别"}.get(tela["state"], tela["state"])
    print(f"Tela     : {tela['version']}（{state}；最低支持 {tela['min']}，能力对照基线 {tela.get('baseline') or '-'}）")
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
            sources = skill_sources()
            winner = sources[0]["path"] if sources else str(REPO / "SKILL.md")
            if st.get("active_skill_source") != winner or st.get("skill_sources") != sources:
                st.update({"active_skill_source": winner, "skill_sources": sources,
                           "refreshed_at": now()})
                write_json(INIT_FILE, st)
                print(f"已刷新登记的实际 Skill 来源: {winner}")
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
    sources = skill_sources()
    live_skill = sources[0]["path"] if sources else "-"
    stored_skill = init.get("active_skill_source", "-")
    print(f"  生效 Skill: {live_skill}")
    if stored_skill and stored_skill != "-" and stored_skill != live_skill:
        print(f"  旧登记来源: {stored_skill}（与当前发现不一致，仅作历史记录，不代表当前生效路径）")
        print("  刷新登记: python scripts/h3av.py init（只刷新记录，不切换宿主实际加载）")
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


# 开发 / 研究 / 打包源码不属于生产 Skill 包，也不进入 PACKAGE_MANIFEST.json。
# 保留在 git 仓库用于回归、构建与审计，不随安装包分发、不进入语义语料与默认上下文。
DEV_ONLY_PREFIXES = (
    "tests/",
    "research-archive/",
    "packaging/",
    "development/",
    "apps/",
    ".local-dev/",
)


def is_dev_only_path(path: str) -> bool:
    normalized = str(path).replace("\\", "/").lstrip("./")
    return any(normalized.startswith(prefix) for prefix in DEV_ONLY_PREFIXES)


def manifest_coverage(mf: dict | None = None) -> dict:
    """清单与「git 跟踪的生产文件」的差集：漏登记 / 已失效条目。

    0.19.1 曾把清单从 538 补到 644；2026-12-14 又漂了 16 个文件。手工登记注定漏，
    所以这里给出机器可读的差集，doctor 与测试都用它，不再靠人记得。
    """
    mf = mf if mf is not None else (read_json(PACKAGE_MANIFEST) or {})
    listed = {f["path"] for f in mf.get("files") or [] if f.get("path")}
    tracked = git_tracked_files()
    if tracked is None:
        return {"available": False, "missing": [], "orphan": []}
    track = {p for p in tracked if p != "PACKAGE_MANIFEST.json"
             and not is_dev_only_path(p) and (REPO / p).is_file()}
    return {"available": True,
            "missing": sorted(track - listed),
            "orphan": sorted(listed - track)}


TEST_LAYERS_FILE = REPO / "tests" / "test_layers.json"


def _load_test_module(path: Path):
    """Load one test file by path without requiring tests/ to be a package."""
    name = f"h3av_test_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_layer_suite(layer: str):
    """Load the requested layer using tests/test_layers.json; --all runs full discovery."""
    import unittest

    loader = unittest.TestLoader()
    tests_dir = REPO / "tests"
    for path in (str(REPO), str(REPO / "tools")):
        if path not in sys.path:
            sys.path.insert(0, path)
    if layer in ("all", "offline"):
        return loader.discover(str(tests_dir))
    doc = read_json(TEST_LAYERS_FILE) or {}
    entries = doc.get(layer)
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"unknown test layer: {layer}")
    suite = unittest.TestSuite()
    for entry in entries:
        entry = str(entry)
        if "::" in entry:
            filename, class_name = entry.split("::", 1)
            path = tests_dir / filename
            if not path.is_file():
                raise FileNotFoundError(f"layer entry not found: {entry}")
            module = _load_test_module(path)
            try:
                cls = getattr(module, class_name)
            except AttributeError as exc:
                raise AttributeError(f"layer entry class not found: {entry}") from exc
            suite.addTests(loader.loadTestsFromTestCase(cls))
        else:
            path = tests_dir / entry
            if not path.is_file():
                raise FileNotFoundError(f"layer entry not found: {entry}")
            suite.addTests(loader.discover(str(tests_dir), pattern=entry))
    return suite


def cmd_test(a) -> int:
    """Offline test entry: default smoke, or --unit/--contract/--integration/--offline/--all."""
    import tempfile
    import unittest

    layer = getattr(a, "layer", None)
    if layer == "generation":
        print("NOT_RUN: 真实生成验收不在离线测试入口中；需明确授权后通过项目的 build/run 流程执行。",
              file=sys.stderr)
        return 2
    if layer:
        try:
            suite = test_layer_suite(layer)
        except (OSError, ValueError, AttributeError, ImportError) as exc:
            print(f"TEST SELECTION FAILED: {exc}", file=sys.stderr)
            return 2
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if result.skipped and not getattr(a, "allow_skips", False):
            for test, reason in result.skipped:
                print(f"SKIPPED: {test} — {reason}", file=sys.stderr)
            print("TEST ENVIRONMENT INCOMPLETE: skipped tests are not a pass for this layer. "
                  "Install ffmpeg/ffprobe and `pip install -r config/requirements-gate.txt "
                  "-r config/requirements-test.txt`; use --allow-skips only for explicitly "
                  "optional local environments.", file=sys.stderr)
            return 1
        return 0 if result.wasSuccessful() else 1

    if sync_manifest(check=True):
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
                {"at": 0, "state_id": "W1", "characters": [{"character_id": "A",
                                                              "appearance_state_asset_ids": ["AST-A-BASE"]}], "props": []},
                {"at": 2, "state_id": "W2", "characters": [{"character_id": "A",
                                                              "appearance_state_asset_ids": ["AST-A-RAIN"]}], "props": []}]}}
            spans = drama_state.job_world_state(world, 1, 3)
            if [(r["start"], r["end"], r["characters"][0]["appearance_state_asset_ids"])
                    for r in spans] != [(0, 1, ["AST-A-BASE"]), (1, 2, ["AST-A-RAIN"])]:
                raise RuntimeError("visual-state asset projection lost an authored transition")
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
                elif inputs.get("knots") not in (None, "", []):
                    if ("--knots" not in argv or argv[argv.index("--knots") + 1] != inputs["knots"]
                            or "--steps" in argv or "steps" in body):
                        raise RuntimeError("Tela FL2VA: explicit knots lost or overridden by steps")
                    steps_graph = json.loads(json.dumps(graph))
                    tela_inputs = steps_graph["1"]["inputs"]
                    tela_inputs.pop("knots", None)
                    s_req = tela_build(steps_graph, str, str)
                    s_argv, s_body = s_req["argv"], s_req["body"]
                    if ("--steps" not in s_argv or s_argv[s_argv.index("--steps") + 1] != str(inputs["steps"])
                            or s_body.get("steps") != inputs["steps"]):
                        raise RuntimeError("Tela FL2VA: steps lost without explicit knots")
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
            sample = scratch / "smoke-fixture.mp4"
            if shutil.which("ffmpeg") and shutil.which("ffprobe"):
                subprocess.run([
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                    "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(sample),
                ], check=True)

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
                print("SKIP Tela MP4 integration (requires ffmpeg and ffprobe)")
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
                if result.get("action") == "READ" or result.get("stage") != "design" or "stage_context" in result:
                    raise RuntimeError(f"{route}: fresh project must reach design without registration")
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
                context = call("task", "next", project, "--section", "sources", "--json", as_json=True)["stage_context"]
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
            # Exercise only the host-native review relay; external AI CLI transports are gone.
            review_project = scratch / "review-transport"
            (review_project / "task/drama").mkdir(parents=True)
            (review_project / "prompts").mkdir()
            (review_project / "task/creative_context.json").write_text("{}", encoding="utf-8")
            (review_project / "task/drama/drama-plan.json").write_text(
                '{"scenes":[{"jobs":[{"job_id":"S01"},{"job_id":"S02"}]}]}', encoding="utf-8")
            (review_project / "task/director-manuscript.md").write_text(
                "# Dialogue scene\nThe first shot poses a question. The second holds the listener's reaction.\n",
                encoding="utf-8")
            (review_project / "prompts/job01.md").write_text("## H3 BODY\n[Shot 1] First shot", encoding="utf-8")
            call("review", "audit", "--project", review_project, "--route", "drama",
                 "--reviewer-command", "unused", expected=2)
            native_args = ("review", "audit", "--project", review_project, "--route", "drama",
                           "--native", "creator-session-1")
            missing = call(*native_args, expected=3, as_json=True)
            if missing["status"] != "NOT_RUN" or (review_project / "task/prompt-audit.md").exists():
                raise RuntimeError("partial prompt set entered independent whole-work review")
            (review_project / "prompts/job02.md").write_text("## H3 BODY\n[Shot 1] Second shot", encoding="utf-8")

            def native_reply(args, status):
                proc = subprocess.Popen(
                    [sys.executable, str(REPO / "scripts/h3av.py"), *map(str, args)],
                    cwd=REPO, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
                first = json.loads(proc.stdout.readline())
                if first.get("status") != "AWAIT_HOST_REVIEW":
                    proc.kill()
                    raise RuntimeError("native review transport did not await host: " + str(first)[:300])
                request = first["request"]
                if (request.get("role") != "prompt_art_review/v2"
                        or len(request.get("prompts") or {}) != 2
                        or request.get("review_mode") != "full"):
                    proc.kill()
                    raise RuntimeError("native review request packet malformed")
                reply = {"call_id": request["call_id"], "review_mode": "HOST_SUBAGENT",
                         "reviewer_session": "reviewer-session-1",
                         "g2_status": "FIX", "g3_status": "PASS",
                         "g2_coverage": ["prompts/job01.md"], "g2": "job01: test evidence",
                         "g3": "test seam evidence"}
                out, err = proc.communicate(json.dumps(reply, ensure_ascii=False) + "\n", timeout=60)
                if proc.returncode != status:
                    raise RuntimeError(f"native review expected {status}, got {proc.returncode}: {out[-1000:]} {err[-1000:]}")
                return json.loads(out)

            observed = native_reply(native_args, 1)
            if (observed.get("G1") is not None or observed.get("G2") != "FIX"
                    or observed.get("G3") != "PASS"
                    or observed["status"] != "REVIEW_REQUIRED"
                    or (review_project / "task/reviews/receipt.json").exists()
                    or (review_project / "task/prompt-audit.md").exists()
                    or (review_project / "task/prompt-review-request.md").exists()):
                raise RuntimeError("review transport fabricated approval, report or film receipt")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"SMOKE FAILED: {exc}", file=sys.stderr)
        return 1
    print("SMOKE OK: manifest, Python syntax, targeted capability lookup, three video route scaffolds, "
          "stage source registration and delivery-scope boundary. "
          "No model inference, platform or creative-quality acceptance was performed.")
    return 0


def cmd_manifest(a) -> int:
    return sync_manifest(check=a.check)


def sync_manifest(*, check=False) -> int:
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
        if not p.is_file() or is_dev_only_path(path):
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

    if check:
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


# ---------------------------------------------------------------- 能力运行状态
# 能力目录的 status.executable 是"登记声明"，不等于本机可用。doctor 才回答本机四态：
# registered（已登记）/ configured（找到配置）/ installed（文件/程序在位）/ executable（可执行）。
# 没探测到就写 "unknown"，不当作 False，更不把登记 ready 当成本机 ready。
_VIDEO_CAPS = {"execution.video_generation", "post.upscale"}
_IMAGE_CAPS = {"visual.image_generation", "visual.image_editing", "visual.opening_hero_keyframe"}
_SCOPES = (
    ("creative", "创作与导演", lambda c: c.startswith(("project.", "creative."))),
    ("video", "视频生成", lambda c: c in _VIDEO_CAPS or c.startswith("video.")),
    ("image", "图片生成", lambda c: c in _IMAGE_CAPS),
    ("music", "音乐生成", lambda c: c.startswith("audio.music") or c == "creative.music_direction"),
    ("tts", "配音生成", lambda c: c == "audio.voice_generation"),
    ("sfx", "音效生成", lambda c: c == "audio.sfx_generation"),
    ("audio", "音频处理", lambda c: c.startswith("audio.")),
)
_ENGINE_SCOPE_HINT = {"video": "python scripts/h3av.py setup --capability video",
                      "image": "python scripts/h3av.py setup --capability image"}


def _engine_kind(cid: str) -> str | None:
    if cid.startswith("audio."):
        return "audio"
    if cid in _VIDEO_CAPS or cid.startswith("video."):
        return "video"
    if cid in _IMAGE_CAPS:
        return "image"
    return None


def _audio_backends() -> dict:
    """音频后端的轻量状态：配置 + 权重/运行时文件是否在位（不加载模型、不探测 GPU）。"""
    try:
        import ace_adapter
        import audio_production as ap
    except Exception as exc:  # noqa: BLE001 - 缺模块时保持 unknown，不要虚报
        return {"__error__": f"{type(exc).__name__}: {exc}"}
    try:
        found = ap.locations()
        layout = ap.LAYOUT
    except Exception as exc:  # noqa: BLE001
        return {"__error__": f"{type(exc).__name__}: {exc}"}
    out = {}
    for name, (_, files) in layout.items():
        root = found.get(name)
        missing = [f for f in files
                   if not root or not (root / f).is_file() or not (root / f).stat().st_size]
        exe_ok = False
        if root and name == "ace":
            try:
                exe = ace_adapter.executable(root)
                exe_ok = bool(exe and exe.is_file())
            except Exception:  # noqa: BLE001
                exe_ok = False
        elif root and name in ("index", "moss", "qwen", "audio_cpp"):
            exe_ok = any((root / p).is_file() for p in
                         (".venv/Scripts/python.exe", ".venv/bin/python"))
        elif root:                                   # cpp_runtime / cpp_models：看文件
            exe_ok = not missing
        out[name] = {
            "root": str(root) if root else None,
            "configured": root is not None,
            "installed": root is not None and not missing,
            "executable": (root is not None and not missing and exe_ok),
            "missing_count": len(missing),
            "missing": missing[:4],
            "reason": ("未配置（H3_AUDIO_ROOT / audio-paths.json）" if not root else
                       f"缺少 {len(missing)} 个文件：{', '.join(missing[:3])}" if missing else
                       "" if exe_ok else "运行时不在位（缺 .venv 或可执行文件）"),
        }
    ffmpeg = shutil.which("ffmpeg")
    out["ffmpeg"] = {"root": ffmpeg, "configured": bool(ffmpeg), "installed": bool(ffmpeg),
                     "executable": bool(ffmpeg), "missing_count": 0, "missing": [],
                     "reason": "" if ffmpeg else "PATH 里没有 ffmpeg"}
    return out


def _engines_light() -> dict:
    """存在性检查：不起子进程、不读权重、不扫目录树。"""
    tela = (os.environ.get("TELA_BIN") or os.environ.get("H3AV_TELA_BIN")
            or shutil.which("tela") or "")
    tela_ok = bool(tela) and Path(tela).is_file()
    comfy_dir = os.environ.get("COMFYUI_DIR") or ""
    comfy_ok = bool(comfy_dir) and any((Path(comfy_dir) / sub / "main.py").is_file()
                                       for sub in ("", "ComfyUI"))
    models = os.environ.get("TELA_MODELS") or ""
    state = {
        "tela": {"configured": bool(tela), "installed": tela_ok, "executable": "unknown",
                 "reason": "" if tela_ok else ("TELA_BIN 指向的文件不存在" if tela
                                               else "未找到 tela 可执行文件（PATH / TELA_BIN）")},
        "comfyui": {"configured": bool(comfy_dir), "installed": comfy_ok, "executable": "unknown",
                    "reason": "" if comfy_ok else "未找到 ComfyUI（COMFYUI_DIR 指向含 main.py 的目录）"},
        "tela_models": {"configured": bool(models),
                        "installed": bool(models) and Path(models).is_dir(),
                        "executable": "unknown",
                        "reason": "" if models and Path(models).is_dir() else "未找到模型目录（TELA_MODELS）"},
    }
    state.update(_audio_backends())
    return state


def _engines_deep() -> dict:
    """显式 --all / --capability 时才跑：复用现有探测函数，保持只读。"""
    state = _engines_light()
    try:
        import media_env
        tela = media_env.find_tela(None)
        if tela.get("present"):
            state["tela"].update({"installed": True,
                                  "executable": bool(tela.get("doctor_ok")),
                                  "reason": tela.get("reason") or ("" if tela.get("doctor_ok") else "tela doctor 未通过")})
        comfy = media_env.find_comfy(None)
        if comfy.get("present"):
            state["comfyui"].update({"installed": True,
                                     "executable": bool(comfy.get("venv_python")) and bool(comfy.get("torch")),
                                     "reason": comfy.get("reason") or ""})
        models = media_env.scan_models(None)
        state["tela_models"]["installed"] = bool(models.get("present"))
        state["tela_models"]["executable"] = "unknown"
        state["tela_models"]["reason"] = models.get("reason") or ""
        state["tela_models"]["detail"] = {k: models.get(k) for k in
                                          ("present", "root", "image_stack_ok", "image_comfy_ok")}
    except Exception as exc:  # noqa: BLE001 - 探测失败是 unknown，不是 False
        state["__deep_error__"] = f"{type(exc).__name__}: {exc}"
    try:
        import audio_production as ap
        report = ap.doctor()
        for name, row in (report.get("backends") or {}).items():
            if name in state:
                state[name]["detail"] = row.get("dimensions")
    except Exception as exc:  # noqa: BLE001
        state["__deep_error__"] = f"{type(exc).__name__}: {exc}"
    return state


def _aggregate_states(rows: list) -> dict:
    """把多个引擎状态合成一个能力的状态（任一可用即可用；探测不到保持 unknown）。"""
    configured = any(r.get("configured") is True for r in rows)
    installed = any(r.get("installed") is True for r in rows)
    vals = [r.get("executable") for r in rows]
    if any(v is True for v in vals):
        executable = True
    elif any(v == "unknown" for v in vals):
        executable = "unknown"
    else:
        executable = False
    reason = next((r.get("reason") for r in rows if r.get("reason")), "")
    return {"configured": configured, "installed": installed, "executable": executable,
            "reason": reason}


def _capability_rows(scope=None, deep=False) -> dict:
    """返回 {scope, deep, items, groups}；scope 为 None/摘要、'all'、组名或能力 ID。"""
    import capability_engine as ce
    catalog = ce.load_catalog(REPO / "core" / "abstraction" / "capability-catalog.json")
    index = ce.index_catalog(catalog)
    caps, impls = index["capabilities"], index["implementations"]
    engines = _engines_deep() if deep else _engines_light()
    audio_err = engines.get("__error__")

    def pick(cid):
        cap = caps[cid]
        kind = _engine_kind(cid)
        row = {"capability": cid, "label": cap.get("label") or "",
               "registered": True, "configured": "unknown", "installed": "unknown",
               "executable": "unknown", "reason": "", "next_action": ""}
        ci = impls.get(cid, [])
        if kind is None:
            paths = [str(i.get("path") or "") for i in ci if i.get("path")]
            if not paths:
                row.update({"configured": True, "reason": "能力目录未登记实现文件路径"})
                return row
            missing = [p for p in paths if p.startswith(("tools/", "scripts/", "runner/", "templates/",
                                                         "core/", "skills/", "references/"))
                       and not (REPO / p).exists()]
            if missing:
                row.update({"configured": True, "installed": False, "executable": False,
                            "reason": f"分发文件缺失：{', '.join(missing[:3])}",
                            "next_action": "从可信发行包恢复或重新安装"})
            else:
                row.update({"configured": True, "installed": True, "executable": True,
                            "reason": "随 Skillpack 分发，无需引擎"})
            return row
        if kind == "video":
            rows = [engines["tela"], engines["comfyui"], engines["tela_models"]]
            row.update(_aggregate_states(rows))
            if row["executable"] is not True:
                row["next_action"] = _ENGINE_SCOPE_HINT["video"]
        elif kind == "image":
            rows = [engines["comfyui"], engines["tela"], engines["tela_models"]]
            row.update(_aggregate_states(rows))
            if row["executable"] is not True:
                row["next_action"] = _ENGINE_SCOPE_HINT["image"]
        else:
            if audio_err:
                row["reason"] = f"音频环境模块不可用：{audio_err}"
                row["next_action"] = "检查 Skillpack 安装完整性"
                return row
            providers = [str(i.get("provider") or "") for i in ci]
            keys = [p for p in providers if p in engines] or ["ace", "index", "qwen", "moss", "audio_cpp", "ffmpeg"]
            rows = []
            for p in keys:
                if p == "audio_cpp":
                    rows.extend(engines.get(k) for k in ("audio_cpp", "cpp_runtime", "cpp_models") if k in engines)
                elif p in engines:
                    rows.append(engines[p])
            rows = [r for r in rows if r]
            if not rows:
                row["reason"] = "没有可探测的后端"
            else:
                row.update(_aggregate_states(rows))
            row["next_action"] = "python scripts/h3av.py audio doctor" if not row["executable"] else ""
        return row

    if scope in (None, "summary"):
        selected = list(caps)
    elif scope == "all":
        selected = list(caps)
    elif scope in dict((s[0], s) for s in _SCOPES):
        rule = next(s[2] for s in _SCOPES if s[0] == scope)
        selected = [cid for cid in caps if rule(cid)]
    elif scope in caps:
        selected = [scope]
    else:
        raise ValueError(f"未知能力/分组：{scope}；可选 "
                         f"{', '.join(s[0] for s in _SCOPES)} 或能力目录 ID")
    items = [pick(cid) for cid in selected]
    groups = []
    for gid, label, rule in _SCOPES:
        members = [cid for cid in caps if rule(cid)]
        states = [pick(cid) for cid in members]
        ok = sum(1 for s in states if s["executable"] is True)
        if members and ok == len(members):
            status = "available"
        elif ok:
            status = "partial"
        elif any(s["installed"] is True for s in states):
            status = "installed"
        elif any(s["configured"] is True for s in states):
            status = "configured"
        elif any("unknown" in (s["configured"], s["installed"], s["executable"]) for s in states):
            status = "unknown"
        else:
            status = "not_configured"
        reason = next((s["reason"] for s in states if s["reason"]), "")
        groups.append({"group": gid, "label": label, "status": status, "ok": ok,
                       "total": len(members), "reason": reason,
                       "next_action": "" if status == "available" else
                       (next((s["next_action"] for s in states if s["next_action"]), "")
                        or "python scripts/h3av.py doctor --capability " + gid)})
    return {"scope": scope or "summary", "deep": deep, "items": items, "groups": groups,
            "engines": {k: {kk: vv for kk, vv in v.items() if kk in ("configured", "installed", "executable", "reason")}
                        for k, v in engines.items() if not k.startswith("__")}}


_GROUP_STATUS_TEXT = {"available": "可用", "partial": "部分可用", "installed": "已安装（执行条件未验证）",
                      "configured": "已配置，文件不全", "unknown": "未探测", "not_configured": "未配置"}


def _doctor_checks() -> dict:
    errors, warnings = [], []
    deps = gate_deps_state()
    if not deps["ok"]:
        errors.append(f"门禁依赖缺失 {', '.join(deps['missing'])}；{deps['install']}")
    missing_dirs = [str(d) for d in DIRS if not d.is_dir()]
    for d in DIRS:
        if d.is_dir() and not os.access(d, os.W_OK):
            errors.append(f"用户数据目录不可写: {d}")
    initialized = INIT_FILE.is_file()
    km = read_json(KNOWLEDGE_MANIFEST) or {}
    for s in km.get("sources") or []:
        p = Path(s.get("path") or "")
        if not p.exists():
            errors.append(f"知识源不可达: {p}")
        if any(h in str(p).lower() for h in SECRET_HINTS):
            errors.append(f"知识源命中禁读路径: {p}")
    mf = read_json(PACKAGE_MANIFEST) or {}
    vj = read_json(VERSION_FILE) or {}
    pv, mv = vj.get("package_version"), mf.get("version")
    coverage = manifest_coverage(mf)
    source_checkout = coverage.get("available", False)
    restore_hint = ("源码检出：python scripts/h3av.py manifest" if source_checkout
                    else "从可信发行包恢复或重新安装")
    if not pv:
        errors.append("缺失 VERSION.json 的 package_version")
    elif mv and pv != mv:
        errors.append(f"版本号不一致：VERSION.json {pv} / PACKAGE_MANIFEST.json {mv}（{restore_hint}）")
    if pv and not re.match(r"^\d+\.\d+\.\d+$", str(pv)):
        errors.append(f"VERSION.json 的 package_version 不是 X.Y.Z：{pv}")
    min_core = vj.get("min_core_version")
    if min_core and _ver_tuple(str(min_core)) > _ver_tuple(VERSION):
        warnings.append(f"本包要求核心 ≥ {min_core}，当前核心 {VERSION}")
    d = snapshot_drift()
    if d["stale"]:
        warnings.append(f"安装记账过期：初始化快照 {d['snapshot_version']}，仓库当前 "
                        f"{d['current_version']}（h3av.py init 刷新；不影响构建）")
    drift = []
    for f in mf.get("files", []):
        if not f.get("sha256") or f["path"] == "PACKAGE_MANIFEST.json":
            continue  # self-referential hash cannot be stable by construction
        p = REPO / f["path"]
        if p.is_file() and manifest_hash(p)[1] != f["sha256"]:
            drift.append(f["path"])
    for path in drift[:12]:
        errors.append(f"官方文件与版本指纹不符（被修改或损坏）: {path}")
    if len(drift) > 12:
        errors.append(f"… 另有 {len(drift) - 12} 个文件指纹不符，共 {len(drift)} 个")
    if drift:
        errors.append(f"清单不匹配时不自动重算（会把异常登记为正常）：{restore_hint}")
    if coverage.get("available"):
        if coverage["missing"]:
            errors.append(f"{len(coverage['missing'])} 个 git 跟踪文件没登记进清单"
                          f"（{restore_hint}）：" + ", ".join(coverage["missing"][:5])
                          + (" …" if len(coverage["missing"]) > 5 else ""))
        if coverage["orphan"]:
            errors.append(f"{len(coverage['orphan'])} 条清单条目已不在 git 跟踪里"
                          f"（{restore_hint}）：" + ", ".join(coverage["orphan"][:5]))
    needs_init = (not initialized) or bool(missing_dirs)
    return {"errors": errors, "warnings": warnings, "needs_init": needs_init,
            "initialized": initialized, "missing_dirs": missing_dirs, "deps": deps,
            "drift": drift, "coverage": coverage, "manifest": mf, "version": vj}


def cmd_doctor(a) -> int:
    """唯一环境诊断入口。

    退出码：核心文件损坏或必要依赖异常 = 1；未初始化 = 0（状态 NEEDS_INIT）；
    可选引擎未安装 = 0（只是提示，不是故障）。--strict 时未初始化/告警也算失败（发布门）。
    """
    if getattr(a, "fix", False):
        try:
            ensure_dirs()
            if not INIT_FILE.is_file():
                print("--fix：补齐用户数据目录并初始化")
                cmd_init(a)
        except OSError as exc:
            print(f"  FAIL --fix 未能完成：{exc}")
    scope = getattr(a, "capability", None)
    deep = bool(getattr(a, "all", False)) or bool(scope)
    chk = _doctor_checks()
    for p in chk["errors"]:
        print("  FAIL " + p)
    for w in chk["warnings"]:
        print("  WARN " + w)
    if chk["needs_init"]:
        print(f"  NEEDS_INIT 未初始化：{DATA_HOME}（运行 python scripts/h3av.py init 或 doctor --fix）")
    try:
        caps = _capability_rows(scope or ("all" if deep else None), deep=deep)
        caps_error = None
    except ValueError as exc:
        print(f"  FAIL {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - 能力摘要失败不掩盖核心检查
        caps, caps_error = None, f"{type(exc).__name__}: {exc}"
    if getattr(a, "json", False):
        status = ("FAILED" if chk["errors"] else "NEEDS_INIT" if chk["needs_init"] else "OK")
        strict_fail = bool(getattr(a, "strict", False)) and status == "NEEDS_INIT"
        f = version_facts()
        payload = {"schema": "h3av-doctor/v2", "status": "FAILED" if strict_fail else status,
                   "scope": caps["scope"] if caps else (scope or "summary"),
                   "deep": bool(deep), "package": f,
                   "init": {"initialized": chk["initialized"], "data_home": str(DATA_HOME),
                            "missing_dirs": chk["missing_dirs"]},
                   "core": {"gate_deps": chk["deps"], "manifest_drift": chk["drift"],
                            "manifest_coverage": chk["coverage"],
                            "manifest_version": chk["manifest"].get("version"),
                            "package_version": chk["version"].get("package_version")},
                   "errors": chk["errors"], "warnings": chk["warnings"],
                   "capabilities": ({"scope": caps["scope"], "deep": caps["deep"],
                                     "groups": caps["groups"], "items": caps["items"],
                                     "engines": caps["engines"]} if caps else {"error": caps_error}),
                   "limits": "能力状态来自本机只读探测；unknown 表示未探测，不等于不可用。"
                             "可选引擎未安装不是故障。"}
        print(json.dumps(payload, ensure_ascii=False))
        return 1 if (chk["errors"] or strict_fail) else 0
    if caps:
        print(f"能力状态（scope={caps['scope']}，深度={'执行条件' if deep else '存在性摘要'}）：")
        if caps["scope"] in ("summary", "all"):
            for g in caps["groups"]:
                extra = f"：{g['reason']}" if g["reason"] and g["status"] != "available" else ""
                print(f"  {g['label']:<8} {g['ok']}/{g['total']} {_GROUP_STATUS_TEXT[g['status']]}{extra}")
                if g["next_action"] and g["status"] != "available":
                    print(f"           下一步 {g['next_action']}")
            print("  可选引擎未安装不是故障：导演、编舞、分镜与提示词设计不需要引擎。")
            print("  完整诊断：python scripts/h3av.py doctor --all；单项：doctor --capability video")
        else:
            for it in caps["items"]:
                print(f"  {it['capability']:<34} executable={it['executable']} "
                      f"installed={it['installed']} configured={it['configured']}")
                if it["reason"]:
                    print(f"      reason: {it['reason']}")
                if it["next_action"]:
                    print(f"      next:   {it['next_action']}")
    elif caps_error:
        print(f"  WARN 能力状态未取到：{caps_error}")
    f = version_facts()
    print(f"  版本 {f['package_version'] or '-'}（通道 {f['channel']}）｜清单 {f['manifest_version'] or '-'}"
          f"｜仓库 {f['repo']}")
    if chk["errors"]:
        print(f"DOCTOR FAILED: {len(chk['errors'])} issue(s)")
        return 1
    if chk["needs_init"]:
        if getattr(a, "strict", False):
            print("DOCTOR FAILED: NEEDS_INIT（--strict）")
            return 1
        print("DOCTOR NEEDS_INIT: 未初始化（退出码 0；python scripts/h3av.py init 或 doctor --fix）")
        return 0
    print(f"DOCTOR OK: 0 issue(s)" + (f"（{len(chk['warnings'])} warn）" if chk["warnings"] else ""))
    return 0

def cmd_install(a) -> int:
    """Install standard SKILL.md cards and their local references into a skills dir.

    `install --target <skills-dir>` 是通用入口（任何支持标准 SKILL.md 的宿主或自定目录）。
    本机源仓库仍是权威，宿主副本只是便利文件。
    复制前对完整清单做冲突预检：任何冲突都不写一个文件，不覆盖用户改动。
    """
    target = getattr(a, "target", None)
    if not target:
        print("INSTALL INCOMPLETE: 需要 --target <skills 目录>", file=sys.stderr)
        return 1
    host = Path(target).expanduser().resolve()
    if host == REPO.resolve() or REPO.resolve() in host.parents:
        print("INSTALL INCOMPLETE: 目标目录不能位于 Skillpack 仓库内", file=sys.stderr)
        return 1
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
            tgt = host / name
            planned[tgt / "SKILL.md"] = (source / "SKILL.md").read_bytes()
            planned[tgt / "SKILLPACK_ROOT"] = (str(REPO) + "\n").encode("utf8")
            # Root-level links are resolved against REPO. Sub-skill relative
            # links also work for hosts that open references beside SKILL.md.
            if name != root_name:
                refs = source / "references"
                if refs.is_dir():
                    for path in sorted(refs.rglob("*")):
                        if path.is_file():
                            path.resolve().relative_to(source.resolve())
                            planned[tgt / path.relative_to(source)] = path.read_bytes()

        def comparable(path, data):
            if path.suffix.lower() in TEXT_SUFFIXES or path.name == "SKILLPACK_ROOT":
                return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            return data

        conflicts = []
        pending = []
        for dst, data in planned.items():
            ancestors = [p for p in dst.parents if p == host or host in p.parents]
            if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in [dst, *ancestors]):
                conflicts.append(f"{dst}: link in destination path")
                continue
            if any(p.exists() and not p.is_dir() for p in ancestors):
                conflicts.append(f"{dst}: destination parent is not a directory")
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
    print(f"Target: {host}；源仓库 {REPO}（工具、Schema 与 Runner 仍留在仓库）。重启宿主机使卡片生效。")
    return 0


# ---------------------------------------------------------------- setup 路由
SETUP_HOME = DATA_HOME / "setup"
SETUP_PREFS = SETUP_HOME / "settings.json"
# 只做路由：具体下载/安装逻辑留在既有安装器里，这里不重新实现下载器。
SETUP_ROUTES = {
    "video": {"label": "视频生成（Tela / H3）", "kind": "tela"},
    "image": {"label": "图片生成（ComfyUI）", "kind": "comfyui"},
    "music": {"label": "音乐生成（ACE）", "kind": "manual"},
    "tts": {"label": "配音生成（Qwen3-TTS 等）", "kind": "manual"},
    "sfx": {"label": "音效生成（MOSS）", "kind": "manual"},
    "audio": {"label": "音频处理（分轨 / 修复 / 转写）", "kind": "manual"},
}
NETWORK_ENDPOINTS = (
    ("github", "https://api.github.com/repos/LoveRain1997/H3-AutoVideo-Skillpack"),
    ("huggingface", "https://huggingface.co"),
    ("hf-mirror", "https://hf-mirror.com"),
    ("pypi", "https://pypi.org/simple/"),
)
NETWORK_MODES = ("auto", "official", "cn", "offline")


def setup_prefs() -> dict:
    return read_json(SETUP_PREFS) or {}


def _network_mode(explicit: str | None) -> str:
    mode = explicit or setup_prefs().get("network") or "auto"
    return mode if mode in NETWORK_MODES else "auto"


def probe_url(url: str, timeout: float = 4.0) -> dict:
    """只读连通性探测：不下载文件、不改代理设置。"""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "h3av-core/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"reachable": True, "status": int(getattr(r, "status", 200) or 200)}
    except Exception as exc:  # noqa: BLE001 - 任何失败都只报"不可达"，不改全局配置
        return {"reachable": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def check_network() -> dict:
    results = {name: probe_url(url) for name, url in NETWORK_ENDPOINTS}
    advice = []
    if not results["github"]["reachable"]:
        advice.append("GitHub 不可达：本机已装能力照常使用；升级/克隆请稍后重试，或用官方离线发布包。"
                      "不自动安装代理、不改系统代理。")
    if not results["huggingface"]["reachable"]:
        if results["hf-mirror"]["reachable"]:
            advice.append("HuggingFace 不可达、hf-mirror 可达：可显式改用镜像 "
                          "`python scripts/h3av.py setup --network cn`（只换下载来源，模型版本与哈希不变）。")
        else:
            advice.append("HuggingFace 与 hf-mirror 都不可达：使用离线模型目录（TELA_MODELS / H3_AUDIO_ROOT）。")
    if not results["pypi"]["reachable"]:
        advice.append("PyPI 不可达或超时：可在 pip 命令里显式加 `-i <可信镜像>`（本工具不修改全局 pip 配置）。")
    return {"results": results, "advice": advice}


def _run_tool(rel: str, args: list) -> int:
    return subprocess.call([sys.executable, "-X", "utf8", "-B", str(REPO / rel), *args])


def cmd_setup(a) -> int:
    """按能力路由到既有安装器；没有自动安装器的能力只给明确人工步骤。"""
    if getattr(a, "check_network", False):
        report = check_network()
        if getattr(a, "json", False):
            print(json.dumps(report, ensure_ascii=False))
            return 0
        for name, row in report["results"].items():
            print(f"  {name:<12} {'可达' if row['reachable'] else '不可达'}"
                  f"{'（HTTP ' + str(row['status']) + '）' if row.get('status') else ''}"
                  f"{'：' + row['error'] if row.get('error') else ''}")
        for line in report["advice"]:
            print("  -> " + line)
        if not report["advice"]:
            print("  官方渠道均可达，无需镜像。")
        return 0
    mode = _network_mode(getattr(a, "network", None))
    if getattr(a, "network", None):
        SETUP_HOME.mkdir(parents=True, exist_ok=True)
        prefs = setup_prefs()
        prefs["network"] = mode
        write_json(SETUP_PREFS, prefs)
        print(f"已记录下载渠道偏好：{mode}（只影响本机；不写入仓库）")
    capability = getattr(a, "capability", None)
    if not capability:
        print("按能力安装（不是按模型安装）。可选：")
        for key, route in SETUP_ROUTES.items():
            auto = "自动安装器" if route["kind"] != "manual" else "人工配置"
            print(f"  {key:<6} {route['label']:<28} {auto}")
        print("用法：python scripts/h3av.py setup --capability video [--apply] [--network official|cn|auto]")
        print("      先看本机现状：python scripts/h3av.py doctor --capability video")
        print("      看下载渠道：python scripts/h3av.py setup --check-network")
        return 0
    route = SETUP_ROUTES.get(capability)
    if not route:
        print(f"未知能力分组：{capability}；可选 {', '.join(SETUP_ROUTES)}", file=sys.stderr)
        return 2
    if route["kind"] == "manual":
        print(f"{route['label']}：没有自动安装器，需要人工准备目录与权重。")
        print("  1) 先看缺什么：python scripts/h3av.py audio doctor")
        print("  2) 设置目录：H3_AUDIO_ROOT=<音频引擎目录>（ACE 另有 H3_ACE_ROOT）；")
        print("     或写入用户配置 " + str(DATA_HOME / "audio-paths.json") + " 的 audio_root / ace_root")
        print("  3) 再跑一次 audio doctor 确认文件在位；模型版本与哈希以能力目录/音频工具登记为准")
        print("  本命令不会下载模型，也不会修改全局环境变量。")
        return 0
    SETUP_HOME.mkdir(parents=True, exist_ok=True)
    mirror = mode == "cn"
    if route["kind"] == "tela":
        plan_file = SETUP_HOME / "tela-plan.json"
        plan_args = ["plan", "--preset", "video", "--out", str(plan_file)]
        if mirror:
            plan_args.append("--mirror-hf")
        print(f"[setup] 生成 Tela/H3 安装计划（只读）：tools/setup_tela.py {' '.join(plan_args)}")
        rc = _run_tool("tools/setup_tela.py", plan_args)
        if rc != 0:
            print("setup: plan 未成功，按上面的输出处理后再重跑")
            return rc
        print(f"[setup] 计划：{plan_file}")
        if not getattr(a, "apply", False):
            print(f"[setup] 下一步（下载并安装缺失权重）：python scripts/h3av.py setup --capability video --apply")
            return 0
        print("[setup] 执行已确认计划：tools/setup_tela.py apply --plan … --confirmed")
        return _run_tool("tools/setup_tela.py", ["apply", "--plan", str(plan_file), "--confirmed"])
    plan_file = SETUP_HOME / "comfyui-plan.json"
    plan_args = ["plan", "--preset", "all", "--out", str(plan_file)]
    if os.environ.get("COMFYUI_DIR"):
        plan_args += ["--root", os.environ["COMFYUI_DIR"]]
    if mirror:
        plan_args.append("--mirror-hf")
    print(f"[setup] 生成 ComfyUI 安装计划（只读）：tools/setup_comfyui.py {' '.join(plan_args)}")
    rc = _run_tool("tools/setup_comfyui.py", plan_args)
    if rc != 0:
        print("setup: plan 未成功，按上面的输出处理后再重跑")
        return rc
    print(f"[setup] 计划：{plan_file}")
    if not getattr(a, "apply", False):
        print(f"[setup] 下一步（下载并安装缺失项）：python scripts/h3av.py setup --capability image --apply")
        return 0
    print("[setup] 执行已确认计划：tools/setup_comfyui.py apply --plan … --confirmed")
    return _run_tool("tools/setup_comfyui.py", ["apply", "--plan", str(plan_file), "--confirmed"])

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
        "or recovery use task advance PROJECT --json. Consult sources on demand "
        "via task next PROJECT --section sources --json. Follow the root Skill for intake. "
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
PROJECT_CLI_HELP = {
    "project": "工程生命周期：create/list/show/prepare/reconcile/run/inspect/backup/restore…",
    "task": "阶段推进：advance/reconcile/next/status/pause/resume/stop/logs/rerun…",
    "assets": "正式视觉资产：needs/add/list/produce/fulfill/remove/reclassify-view",
    "config": "工程配置：generate/show/layers/get/set/unset",
    "models": "模型清单：list",
    "params": "参数：show/list/check",
    "engines": "引擎：scan/set/retire",
}


def _parser_subcommands(parser) -> set[str]:
    for action in getattr(parser, "_actions", []):
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def registered_subcommands(sub) -> dict[str, set[str]]:
    """顶层命令 -> 已注册的二级子命令集合（供文档命令存在性检查，内省真实注册表）。"""
    out = {}
    for name, parser in sub.choices.items():
        nested = _parser_subcommands(parser)
        if nested:
            out[name] = nested
    try:
        mod = load_tool("project_cli")
        pcli = mod.build_parser() if mod is not None else None
    except (ImportError, OSError, AttributeError, ValueError, TypeError):
        pcli = None
    if pcli is not None:
        for action in getattr(pcli, "_actions", []):
            if isinstance(action, argparse._SubParsersAction):
                for name, parser in action.choices.items():
                    nested = _parser_subcommands(parser)
                    if nested:
                        out[name] = nested
    out.setdefault("image", {"asset"})
    out.setdefault("engines", set()).add("retire")  # dispatch_retire 在 project_cli 之前拦下
    return out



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


def _motion_search(terms, limit, neighbors, exclude=(), *, project=None):
    """Cross-family lexical retrieval; no aesthetic ranking or required action quota."""
    import reading_receipt as rr
    import dance_jobs
    library = rr.motion_library_index()
    source, data, lines, entries, ranges = library
    bpm, tempo_source = dance_jobs.search_tempo(project)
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
                        "timing": dance_jobs.timing_view(rr.motion_timing(library, key), bpm),
                        "matched_terms": list(weights), "heading_line": start,
                        "end_line": end, "excerpt": b"".join(lines[start-1:end]).decode()[:320],
                        "related": [k for k in keys[max(i-neighbors, 0):i+neighbors+1]
                                    if k != key and k[0] == key[0] and k not in excluded]})
    return {"source": source, "sha256": rr._sha(data), "total": len(hits), "results": results,
            "tempo_source": tempo_source,
            "timing_note": "标题拍数、源片区间、分解时长与目标乐句分开看。拍数折算只供试排，来源可能包含整段。先选想保留的身体动机与音乐落点，再决定照用、变奏、留白或换链。",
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
    queries = list(dict.fromkeys(
        token.casefold()
        for term in terms
        for token in str(term).split()
        if token.strip()
    ))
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
    cross_route_hits = []
    for path in definition["files"]:
        layer, state, eids = file_state(path)
        if state == "excluded":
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
            # Pure literal locator: heading-title literal match first, then document position (no term-count relevance score).
            # Excerpt is a locator, never a claim of full source coverage.
            excerpt = next((line.strip() for line in own.splitlines()
                            if any(term in line.casefold() for term in matched)), heading)
            kind_hint = "case" if any(ents[e].get("case") for e in eids if e in ents) else "creative_method"
            layer_rank = {"L1": 0, "L2": 1, "L3": 2}.get(layer, 3)
            row = {"path": path, "layer": layer, "state": state,
                "title_match": any(term in title for term in queries),
                "cross_route": state == "incompatible",
                "kind_hint": kind_hint, "entry_ids": eids, "sha256": rr._sha(data),
                "heading": heading, "start_line": start, "end_line": own_end,
                "section_end_line": end, "matched_terms": matched, "excerpt": excerpt[:240]}
            if state == "incompatible":
                cross_route_hits.extend(eids)
            hits.append(row)
    hits.sort(key=lambda r: (0 if r['title_match'] else 1, {"L1": 0, "L2": 1, "L3": 2}.get(r["layer"], 3), r["path"], r["start_line"]))
    out = {"library": library, "method": "lexical_section_locator",
           "query_tokens": queries,
           "routes": definition.get("routes", []), "layer": definition.get("layer", ""),
           "policy": kres["policy"], "total": len(hits),
           "results": hits[:limit],
           "next": "Use knowledge chapter --path PATH [--locator HEADING] for exact section text (or reading page --start START_LINE --end END_LINE). "
                   "kind_hint=creative_method 是创作方法原文，case 是案例参照；命中只用于定位，不等于已阅读、已授权或已采用。"
                   "L2/L3 knowledge used in shots must be authorized in knowledge_policy.select and declared in the shot knowledge_refs."
                   if hits else "No exact literal match (only project-excluded or default-isolated L3 sections are skipped; cross-route knowledge is allowed). Literal matching only locates already-known names; for creative/experience questions use knowledge search --semantic \"<专业问题>\" (HNSW 语义召回), or knowledge browse --around <相关EID> / knowledge chapter --path <文件> before concluding the technique is absent."}
    if skipped:
        out["excluded_skipped"] = sorted(set(skipped))
        out["excluded_note"] = ("excluded 状态的知识不返回检索命中（无论是否传 --project）：含项目 knowledge_policy 排除与 L3 默认隔离。"
                                "如确需使用，须由用户明确授权并先写入 knowledge_policy.select。")
    if cross_route_hits:
        out["cross_route_note"] = ("cross_route=True 表示命中其他业务路线的专业知识（业务路线标签不阻断跨域借鉴）；"
                                   "借鉴方法机制，不照搬该路线的专属字段或默认流程。")
    if root is None:
        out["state_note"] = "未提供 --project：按当前路线默认四态过滤；L3 风格/案例默认隔离（excluded）且不返回检索命中，采用前须项目选择。"
    return out


def cmd_knowledge_browse(a) -> int:
    import reading_receipt as rr
    try:
        project = getattr(a, "project", None)
        root = Path(project).resolve() if project else None
        route = getattr(a, "route", None)
        if root is not None and not route:
            route = gate_detect_route(root)[0]
        request = getattr(a, "brief", None)
        if request is None and (getattr(a, "use", None) or getattr(a, "delivery", None) or getattr(a, "music_source", None) or getattr(a, "story_source", None) or getattr(a, "proposal_only", False)):
            raise ValueError("--use / --delivery / --music-source / --story-source / --proposal-only 仅用于 --brief 试排")
        if request is not None and (project or a.stage != "design"):
            raise ValueError("--brief 是建项前的只读试排，已有工程请用 task advance")
        around = getattr(a, "around", None)
        if around and request is not None:
            raise ValueError("--around 与 --brief 分开使用：--around 看知识关系邻域，--brief 做无工程试排")
        if request is not None:
            import capability_engine as ce
            text = sys.stdin.read() if request == "-" else request
            doc = ce.creative_call(route, text, a.use, delivery=a.delivery,
                                   music_source=getattr(a, "music_source", None),
                                   story_source=getattr(a, "story_source", None),
                                   proposal_only=getattr(a, "proposal_only", False))
        else:
            doc = rr.knowledge_browse(route, a.stage, root=root,
                                      around=around, depth=getattr(a, "depth", 1))
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"knowledge browse: {exc}", file=sys.stderr)
        return 2


def cmd_knowledge_chapter(a) -> int:
    import knowledge_architecture as ka
    root = Path(a.project).resolve() if getattr(a, "project", None) else None
    route = getattr(a, "route", None) or (gate_detect_route(root)[0] if root and root.is_dir() else None)
    try:
        doc = ka.chapter(a.path, locator=a.locator, line=a.line, route=route, root=root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"knowledge chapter: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0 if doc.get("status") in ("OK", "OUTLINE") else 2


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
        doc = ka.writing_context(root, route, job_id=getattr(a, "job", None),
                                 shot_id=getattr(a, "shot", None),
                                 before=getattr(a, "before", None), after=getattr(a, "after", None))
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
            admission, costs = ka.check_admission(a.registered_commands,
                                                  getattr(a, "registered_subcommands", None))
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
    idx_state = None
    if getattr(a, "repo", False) or not getattr(a, "project", None) or getattr(a, "index", False):
        import knowledge_semantic as ks
        st = ks.index_status()
        idx_state = {k: st.get(k) for k in
                     ("status", "units", "fingerprint", "built_fingerprint", "cache_dir", "detail")}
        if st["status"] != "ready":
            idx_state["next"] = st["rebuild_command" if st["status"] in ("corrupt", "incompatible")
                                   else "build_command"]
        if getattr(a, "index", False) and st["status"] != "ready":
            issues.append(ka._issue(
                "E_KNOWLEDGE_INDEX_NOT_READY", "knowledge/index",
                f"本地语义索引状态为 {st['status']}（需 ready 才与当前语料一致）",
                "执行 python scripts/h3av.py knowledge index --build 增量刷新；模型/切片变更用 --rebuild"))
    doc = {"status": "BLOCKED" if issues else "PASS", "scope": scope,
           "issues": issues, "count": len(issues),
           **({"index": idx_state} if idx_state is not None else {}),
           "note": "只检查索引/文件/路由兼容/依赖/排除/镜头结构化授权等事实约束；"
                   "不判断画面风格是否成立，也不证明外部 AI 从未读取其他文件。"}
    if "repo" in scope:
        doc["reading_cost"] = costs
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 1 if issues else 0


def cmd_knowledge_index(a) -> int:
    import knowledge_semantic as ks
    progress = lambda msg: print(msg, file=sys.stderr)  # noqa: E731 - keep stdout pure JSON
    try:
        if getattr(a, "benchmark", False):
            doc = ks.benchmark_index(sample_size=getattr(a, "sample_size", 200) or 200)
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0 if doc.get("status") == "OK" else 2
        if getattr(a, "rebuild", False):
            doc = ks.build_index(rebuild=True, force=True, progress=progress)
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0 if doc.get("status") == "ready" else 2
        if getattr(a, "build", False):
            doc = ks.build_index(force=getattr(a, "force", False), rebuild=False, progress=progress)
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0 if doc.get("status") == "ready" else 2
        doc = ks.index_status()
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"knowledge index: {exc}", file=sys.stderr)
        return 2


def cmd_knowledge_search(a) -> int:
    if getattr(a, "semantic", False):
        import knowledge_semantic as ks
        root = Path(a.project).resolve() if a.project else None
        try:
            if root and not root.is_dir():
                raise ValueError(f"project directory not found: {root}")
            route = getattr(a, "route", None) or (gate_detect_route(root)[0] if root else None)
            if root and a.route and route != a.route:
                raise ValueError("unknown or conflicting project route")
            # Each positional string is one independent retrieval intent decomposed by the AI;
            # CLI batch-encodes all intents in one session and fuses ranks via RRF.
            result = ks.semantic_search(
                a.terms, route=route, root=root, limit=a.limit,
                domains=getattr(a, "domain", None),
                auto_refresh=not getattr(a, "no_auto_refresh", False),
                mmr=getattr(a, "mmr", False),
                exact=a.exact,
                detail=getattr(a, "detail", None) or "l1")
            if not getattr(a, "diagnostics", False):
                result = ks.runtime_view(result)
            rendered = json.dumps(result, ensure_ascii=False)
            print(rendered)
            return 0 if result.get("status") == "OK" else 2
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            print(f"semantic search: {exc}", file=sys.stderr)
            return 2
    if a.limit is None:
        a.limit = 20
    if getattr(a, "library", None):
        try:
            project = getattr(a, "project", None)
            result = _library_search(a.library, a.terms, a.limit, project=project, route=getattr(a, "route", None))
            rendered = json.dumps(result, ensure_ascii=False)
            print(rendered)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            print(f"library search: {exc}", file=sys.stderr)
            return 2
        return 0
    if getattr(a, "motion", False):
        try:
            if not 1 <= a.limit <= 50:
                raise ValueError("motion limit must be 1..50")
            print(json.dumps(_motion_search(a.terms, a.limit, a.neighbors, getattr(a, "exclude_motion", []),
                                            project=a.project), ensure_ascii=False))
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
def _print_result(doc, as_json):
    status, route, stage = doc["status"], doc["route"], doc["stage"]
    issues, advisories = doc["issues"], doc["advisories"]
    extra_lines = doc.get("hints", [])
    next_action, next_stage = doc["next_action"], doc.get("next_stage")
    if as_json:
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
        for name in (("task/galgame/assets.json", "game/script.rpy") if route == "galgame" else ("project.json", "run_all.py")):
            lines.append(f"{name}: {'present' if (root / name).is_file() else 'absent'}")
        if route == "galgame":
            imgs = root / "game" / "images"
            n_img = sum(1 for p in imgs.iterdir() if p.is_file()) if imgs.is_dir() else 0
            lines.append(f"game/images/: {n_img} file(s)")
        gs = root / "task" / "gate-status.json"
        if gs.is_file():
            try:
                g = read_json(gs) or {}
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
    if not getattr(a, "dry_run", False):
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
    if not route and a.contract_cmd == "validate" and getattr(a, "file", None) and getattr(a, "draft", False):
        route = "drama"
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
                    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.",
                                                    suffix=".tmp", dir=str(target.parent))
                    try:
                        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(doc["content"])
                        os.replace(tmp_name, target)
                    finally:
                        try:
                            os.unlink(tmp_name)
                        except FileNotFoundError:
                            pass
                    doc["written"] = True
                    doc["written_path"] = doc["path"]
        elif sub == "validate":
            if getattr(a, "file", None) and getattr(a, "draft", False):
                doc = cs.validate_prompt_draft(route or getattr(a, "route", None) or "drama",
                                               Path(a.file), mode=getattr(a, "mode", None),
                                               duration=getattr(a, "duration", None))
            elif getattr(a, "file", None):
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
    if sub == "scaffold" and doc.get("written"):
        _metric(root, "contract_" + str(sub), route=route,
                state=doc.get("state") if isinstance(doc, dict) else None)
    if sub == "validate":
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    elif sub == "scaffold":
        view = {k: v for k, v in doc.items() if k != "content"}
        if doc["artifact_id"] == "drama_plan" and not getattr(a, "write", False):
            view["draft"] = json.loads(doc["content"])
        print(json.dumps(view, ensure_ascii=False, indent=2))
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
        scope = None
        if route in ("dance", "drama", "motion_transfer", "galgame") and result.get("review_targets"):
            scope = review_coverage.review_scope(root, result, route)
            result["review_scope"] = {k: scope.get(k) for k in
                                      ("status", "review_mode", "required", "context", "affected_handoffs",
                                       "g1_required", "g2_required", "g3_required")}
            result["review_scope"]["covered_count"] = len(scope.get("coverage") or {})
            if scope.get("evidence"):
                result["review_scope"]["tampered"] = len(scope["evidence"].get("tampered") or [])
                result["review_scope"]["unverified"] = len(scope["evidence"].get("unverified") or [])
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
    if a.stage == "all":
        return _print_result(gate.check_all(root, route), a.json)
    return _print_result(gate.check_stage(root, a.stage, route=route, no_write=a.no_write), a.json)


def _execute(a, operation):
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    def notify(action, route, summary):
        if a.json:
            print(json.dumps({"status": "PASS", "route": route,
                              "stage": "build" if action == "BUILDING" else "preflight",
                              "issues": [], "next_action": action}, ensure_ascii=False), flush=True)
        elif summary:
            print("\n".join(summary), flush=True)

    options = {"prepare_only": getattr(a, "prepare_only", False), "human": not a.json} if operation is gate.run_project else {}
    if operation is gate.run_project:
        if getattr(a, "detach", False):
            detach = True
        elif getattr(a, "wait", False):
            detach = False
        else:
            # 非交互（agent / 管道 / 无 TTY）自动后台提交，避免工具超时或轮次结束把长任务杀掉。
            detach = not (sys.stdin.isatty() and sys.stdout.isatty())
        options["detach"] = bool(detach)
    doc = operation(root, route=a.route, extra=a.extra, notify=notify,
                    preflight_only=getattr(a, "preflight_only", False), **options)
    if "exit_code" in doc:
        return doc["exit_code"]
    if not a.json and doc["issues"] and doc["issues"][0]["code"] in ("E_PREFLIGHT_TIMEOUT", "E_PREFLIGHT_RUNNER_CHECK"):
        print(doc["issues"][0]["reason"], file=sys.stderr)
        return 1
    return _print_result(doc, a.json)


def cmd_build(a):
    return _execute(a, gate.build_project)


def cmd_run(a):
    return _execute(a, gate.run_project)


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
            plan = reading_receipt.standalone_plan(
                a.skill, route=standalone_route, include_writing=a.reading_cmd == "plan" and not getattr(a, "brief", False))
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
            plan = mod.reading_plan(root, route, stage, a.scope,
                                    include_writing=getattr(a, "details", False),
                                    include_navigation=getattr(a, "details", False))
            result = plan if a.reading_cmd == "plan" else mod.reading_page(
                plan, a.path, a.start, a.end, a.max_bytes, a.max_lines, a.cursor, outline=a.outline, section=a.section)
            if a.reading_cmd == "plan" and not getattr(a, "details", False):
                result = mod.source_index(plan, root)
                if not getattr(a, "brief", False):
                    result["delivery_scope"] = plan["delivery_scope"]
                    result["expand"] = "--details"
        except (OSError, ValueError, AttributeError) as exc:
            print(f"READING ERROR: {exc}", file=sys.stderr)
            return 2
        _emit_reading_page(a, result)
        return 0
    task_type = a.task_type or mod.detect_task_type(root, route)
    if a.reading_cmd == "open":
        try:
            if getattr(a, "changed", False):
                if a.reset:
                    raise ValueError("--changed cannot reset a receipt")
                print(json.dumps(mod.open_changed(root, route, task_type, a.stage), ensure_ascii=False))
                return 0
            readings = None
            context = None
            explicit_context = bool(getattr(a, "context", False))
            metadata_only = bool(getattr(a, "metadata_only", False))
            plan = mod.reading_plan(root, route, a.stage)
            if explicit_context and not metadata_only:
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
            elif metadata_only:
                payload["mode"] = "metadata_only"
            elif already and not a.reset:
                # Recovery path for a stage already registered: never repeat the full packet.
                stored = previous["stages"].get(a.stage)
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
            delivered_pages = []
            if context is not None:
                delivered_pages = context.get("source_pages") or []
            elif payload.get("mode") == "execution_card":
                delivered_pages = (payload.get("execution_card") or {}).get("execution_cards") or []
            source_intervals = [
                {"path": page.get("path"), "source_sha256": page.get("sha256"),
                 "byte_start": page.get("byte_start"), "byte_end": page.get("byte_end"),
                 "bytes": page.get("bytes")}
                for page in delivered_pages
                if page.get("view") == "source" and isinstance(page.get("byte_start"), int)
                and isinstance(page.get("byte_end"), int)
            ]
            _metric(root, "reading_open", route=route, stage=a.stage,
                    mode=payload.get("mode"), source_intervals=source_intervals,
                    source_bytes=sum(row["bytes"] for row in source_intervals),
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
        if a.rcmd == "host":
            if a.install_public_key:
                result = rr.install_host_public_key(a.install_public_key, a.fingerprint)
            elif a.signed or rr.review_policy() == "signed":
                result = rr.host_readiness()
            else:
                result = {"state": "NATIVE", "assurance": "NOT_RUN",
                          "next": "review audit --project P --native CREATOR_SESSION，宿主转交独立子代理或独立会话"}
            result["policy"] = rr.review_policy()
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["state"] in ("NATIVE", "READY") else 2
        if a.rcmd == "status":
            import check_deliverables as cd
            import review_coverage as rc
            root = Path(a.project).resolve()
            route = a.route or gate_detect_route(root)[0]
            basis = cd.audit_basis(root, route)
            scope = rc.review_scope(root, basis, route)
            combined = rc.combined_audit_status(root, route, basis, scope.get("evidence")) \
                if route in rc.INDEPENDENT_VIDEO_ROUTES else None
            doc = {"route": route, "review_policy": rr.review_policy(),
                   "assurance": (combined or {}).get("assurance") or [],
                   **({"assurance_note": "HOST_RECORDED 表示宿主转交记录（未签名）：内容哈希只防误改，"
                                         "不证明会话身份；需要签名认证时设 H3AV_REVIEW_POLICY=signed"}
                      if "HOST_RECORDED" in ((combined or {}).get("assurance") or []) else {}),
                   "basis_sha256": basis.get("basis_sha256"),
                   "prompt_sha256": basis.get("prompt_sha256"),
                   "basis_components": basis.get("basis_components"),
                   "needs_review": scope.get("status") == "REVIEW_REQUIRED",
                   "review_mode": scope.get("review_mode"),
                   "required_targets": scope.get("required") or [],
                   "context_targets": scope.get("context") or [],
                   "affected_handoffs": scope.get("affected_handoffs") or [],
                   "g1_required": bool(scope.get("g1_required")),
                   "g2_required": bool(scope.get("g2_required")),
                   "g3_required": bool(scope.get("g3_required")),
                   "covered_targets": sorted((scope.get("coverage") or {}).keys()),
                   **({"missing_targets": combined["missing"],
                       "evidence_complete": combined["complete"],
                       "tampered_evidence": len(combined["tampered"]),
                       "unverified_evidence": len(combined["unverified"])} if combined else {})}
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        if a.rcmd == "audit":
            if a.native is not None:
                for stream in (sys.stdin, sys.stdout):
                    if hasattr(stream, "reconfigure"):
                        stream.reconfigure(encoding="utf-8")
            root = Path(a.project).resolve()
            route = a.route or gate_detect_route(root)[0]
            try:
                doc = rr.run_prompt_audit(root, route, timeout=a.timeout, native_creator=a.native)
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
                state = "UNVERIFIED" if str(exc).startswith("UNVERIFIED:") else "NOT_RUN"
                print(json.dumps({"status": state, "reason": str(exc),
                                  "note": "No new review verdict issued; inspect prior evidence separately."}, ensure_ascii=False))
                return 3
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0 if doc["status"] == "REVIEW_RETURNED" else 1
        if a.rcmd == "write":
            doc = rr.write_receipt(a.project, reviewer=a.reviewer,
                                   artifacts=a.artifact, request_rel=a.request,
                                   verdict=a.verdict,
                                   visual_verification=a.visual_verification,
                                   blocking_count=a.blocking_count,
                                   unverified_scope=a.unverified_scope,
                                   evidence_reviewed=a.evidence_reviewed)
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
        print(json.dumps({
            "code": "E_IMAGE_COMMAND_RETIRED",
            "message": "h3av image 只保留正式资产生产子命令 asset；预览、画布、拼版与审批命令已移除，没有替代预览阶段。",
            "usage": "h3av image asset --prompt-file <提示词> --asset-role <角色> [--image <参考图>] --out-dir <目录>",
        }, ensure_ascii=False))
        return 2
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
    # project/task/assets/config/models/params/engines 在 parse_args 之前转发给 project_cli；
    # 这里登记帮助条目，让 `h3av --help` 能列出它们（实际调用不经过这些 stub）。
    for _name in PROJECT_CLI_CMDS:
        _stub = sub.add_parser(_name, help=PROJECT_CLI_HELP[_name])
        _stub.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("image", help="正式图片资产生成（h3av image asset --help）")
    sub.add_parser("subtitle", help="独立字幕交付 sidecar/soft/burn")
    sub.add_parser("edit", help="短剧成片剪辑 check/render/verify")
    sub.add_parser("audio", help="声音资产、独立配音/音乐/音效、对白切片与终混（audio --help）")
    sub.add_parser("private", help="私人创作资料库：init/status/policy/save/search（private --help）")
    ver = sub.add_parser("version", help="版本、仓库地址与升级步骤")
    ver.add_argument("--json", action="store_true")
    cp = sub.add_parser("compat", help="Python / 核心 / Tela 版本支持范围与能力门槛")
    cp.add_argument("--json", action="store_true")
    doc = sub.add_parser("doctor",
                         help="环境诊断：核心文件/初始化/能力状态（0=正常或未初始化，1=核心异常）")
    doc.add_argument("--strict", action="store_true",
                     help="发布门：未初始化也按失败处理")
    doc.add_argument("--json", action="store_true", help="机器可读输出")
    doc.add_argument("--capability", metavar="GROUP_OR_ID",
                     help="只查该能力/分组（video/image/music/tts/sfx/audio/creative 或能力目录 ID），含执行条件")
    doc.add_argument("--all", action="store_true", help="完整环境诊断（探测引擎与音频后端，耗时更长）")
    doc.add_argument("--fix", action="store_true",
                     help="只修安全项：补建用户目录、补做初始化；不重算清单指纹")
    man = sub.add_parser("manifest")
    man.add_argument("--check", action="store_true",
                     help="只报告清单与工作树的差异（CI 用）；默认直接对齐并写回")
    tst = sub.add_parser("test", help="离线测试：默认 CLI 冒烟；按层选择 --unit/--contract/--integration/--offline/--all")
    tgroup = tst.add_mutually_exclusive_group()
    tgroup.add_argument("--unit", dest="layer", action="store_const", const="unit",
                        help="快速逻辑/合同单元测试")
    tgroup.add_argument("--contract", dest="layer", action="store_const", const="contract",
                        help="Schema、接口、参考与分发合同")
    tgroup.add_argument("--integration", dest="layer", action="store_const", const="integration",
                        help="模块协作与离线流程测试")
    tgroup.add_argument("--offline", dest="layer", action="store_const", const="offline",
                        help="完整离线 unittest discovery")
    tgroup.add_argument("--all", dest="layer", action="store_const", const="all",
                        help="全部非生成测试（与 --offline 相同）")
    tgroup.add_argument("--generation", dest="layer", action="store_const", const="generation",
                        help="真实生成验收入口（不在离线测试中执行）")
    tst.add_argument("--allow-skips", action="store_true",
                     help="allow environment-skips for this layer (default: any skip fails the layer)")
    tst.set_defaults(layer=None)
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
    ins = sub.add_parser("install",
                         help="把根与子 Skill 以标准 SKILL.md 卡片和本地引用安装到 --target 指定的 skills 目录（不覆盖用户文件）")
    ins.add_argument("--target", required=True, help="目标 skills 目录，如 <宿主目录>/skills 或自定义目录")
    stp = sub.add_parser("setup",
                         help="按能力路由到既有安装器（video/image 自动；music/tts/sfx/audio 给人工步骤）")
    stp.add_argument("--capability", choices=tuple(SETUP_ROUTES))
    stp.add_argument("--network", choices=NETWORK_MODES,
                     help="下载渠道偏好：official=官方源；cn=显式用 hf-mirror；auto=只诊断不切换")
    stp.add_argument("--check-network", action="store_true", help="只读连通性诊断（GitHub/HF/hf-mirror/PyPI）")
    stp.add_argument("--apply", action="store_true", help="执行已生成的安装计划（传给安装器的 --confirmed）")
    stp.add_argument("--json", action="store_true")
    up = sub.add_parser("update"); up.add_argument("--check", action="store_true")
    up.add_argument("--force", action="store_true")
    kp = sub.add_parser("knowledge"); ksub = kp.add_subparsers(dest="kcmd", required=True)
    kr = ksub.add_parser("register"); kr.add_argument("path")
    kr.add_argument("--category", default="general")
    kr.add_argument("--scope", default="user_global")
    kr.add_argument("--priority", type=int, default=100)
    kb = ksub.add_parser("browse", help="无需关键词浏览知识索引与四态（不自动读正文）")
    kb.add_argument("--route", help="普通浏览不指定路线或工程时显示全局导航。使用 --brief 时必须指定 --route（dance/drama/motion_transfer/galgame/music）")
    kb.add_argument("--stage", default="design", choices=("intake", "design", "prompts", "capability", "build", "preflight"))
    kb.add_argument("--project", help="可选工程目录：读取 task/creative_context.json 的 knowledge_policy 解析 selected/excluded")
    kb.add_argument("--proposal-only", action="store_true", help="只交条件式导演稿，用户只要构思或声称提供的原素材缺失时选用")
    kb.add_argument("--story-source", choices=["seed", "screenplay", "none", "undecided"],
                    help="由导演判断：seed=剧情从头发展走故事开发，screenplay=已有剧本，none=直接导演设计（缺省默认），undecided=显式请求辨认故事层")
    kb.add_argument("--music-source", choices=["original", "existing", "none"], help="舞蹈试排的音乐来源，none 须明确无音乐")
    kb.add_argument("--brief", metavar="TEXT", help="无工程只读试排，须配合 --route。用 - 读取标准输入。AI 判断路线，工具不按原话猜测")
    kb.add_argument("--use", nargs="+", default=[], metavar="SKILL_OR_CAP", help="当前委托显式要用的已登记专业入口（Skill ID 或能力目录 ID）；省略时只返回分层能力导航")
    kb.add_argument("--around", nargs="+", default=None, metavar="EID", help="只展开这些知识 ID（可逗号分隔）的协同/替代/取舍/失败机制关系邻域，不返回全量目录")
    kb.add_argument("--depth", type=int, choices=(1, 2), default=1, help="与 --around 配合的关系跳数（默认 1，最大 2）")
    kb.add_argument("--delivery", nargs=3, metavar=("WIDTHxHEIGHT", "FPS", "FRAMES"), help="试算已锁定的成片规格")
    kch = ksub.add_parser("chapter", help="按问题选定后直接交付知识章节正文（不给 --locator 返回大纲/行号/字数；excluded 条目不交付）")
    kch.add_argument("--path", required=True, help="仓库内相对文件路径")
    kch.add_argument("--locator", default=None, help="完整标题原文（如 '## 章节标题'）；省略时返回大纲")
    kch.add_argument("--line", type=int, help="与 --locator 一起限定标题行号，精确区分同名小节")
    kch.add_argument("--route", default=None, help="可选路线（用于解析四态）")
    kch.add_argument("--project", default=None, help="可选工程目录（读取项目 knowledge_policy 判断 excluded）")
    ks = ksub.add_parser("search"); ks.add_argument("terms", nargs="+")
    ks.add_argument("--limit", type=int)
    ks.add_argument("--project", help="可选工程目录：excluded 状态的知识不返回命中")
    ks.add_argument("--route", help="可选路线（与 --project 一起用于知识策略解析）")
    knowledge_source = ks.add_mutually_exclusive_group()
    knowledge_source.add_argument("--motion", action="store_true", help="仅查内置动作原文及编号")
    knowledge_source.add_argument("--semantic", action="store_true",
                                  help="本地语义检索：每个参数是一段独立的专业检索意图（AI 拆解后的完整问题，不是关键词串），返回候选章节定位")
    import reading_receipt as _reading_contract
    _kb_libraries = tuple(_reading_contract.load_contract().get("progressive", {}).get("knowledge_libraries", {}))
    knowledge_source.add_argument("--library", choices=("all",) + _kb_libraries,
                                  help="定位内置专业知识的原文章节，不扫描用户目录")
    ks.add_argument("--domain", action="append", default=None, metavar="DOMAIN",
                    help="仅 --semantic：按知识域 ID 或中文名过滤候选（可重复或逗号分隔，如 --domain 动作设计 --domain camera），不填则跨域召回")
    ks.add_argument("--no-auto-refresh", action="store_true",
                    help="仅 --semantic：关闭检索前自动刷新，索引缺失/过期/损坏时直接返回非 OK 状态与原文降级指引")
    ks.add_argument("--mmr", action="store_true",
                    help="仅 --semantic：在 RRF 多查询融合后启用 MMR 多样性筛选，降低相邻主题冗余")
    search_mode = ks.add_mutually_exclusive_group()
    search_mode.add_argument("--exact", action="store_true", default=None,
                             help="仅 --semantic：使用精确余弦搜索（默认由阅读合同决定）")
    search_mode.add_argument("--hnsw", dest="exact", action="store_false", default=None,
                             help="仅 --semantic：使用 HNSW 近似搜索，供大语料与对照实验使用")
    ks.add_argument("--detail", choices=("l1", "l2", "l3"), default=None,
                    help="仅 --semantic：l1 定位与摘要，l2 命中原文，l3 按预算展开父章节并去重，越界时仅给命中原文")
    ks.add_argument("--diagnostics", action="store_true",
                    help="仅 --semantic：输出完整分数、参数与索引诊断 JSON；默认只输出运行时所需的紧凑结果")
    kidx = ksub.add_parser("index", help="本地 HNSW 语义知识索引（默认/--status 查状态；--build 增量刷新；--rebuild 全量重编码）")
    idx_mode = kidx.add_mutually_exclusive_group()
    idx_mode.add_argument("--status", action="store_true", help="查询索引状态（ready/stale/not_built/incompatible/corrupt，默认行为）")
    idx_mode.add_argument("--build", action="store_true", help="增量刷新索引：复用未变向量，只编码新增/修改文本，重建干净 HNSW 图并原子替换")
    idx_mode.add_argument("--rebuild", action="store_true", help="完整重编码并重建索引（仅模型迁移或索引修复需要时使用；语料哈希未变也会重算向量）")
    idx_mode.add_argument("--benchmark", action="store_true", help="对照测试 HNSW 相对精确余弦搜索的 Recall@K 与查询延迟（只输出报告不落盘）")
    kidx.add_argument("--sample-size", type=int, default=200, help="--benchmark 抽取的查询向量样本数（默认 200）")
    kidx.add_argument("--force", action="store_true", help="与 --build 同用：即使指纹一致也强制重新建图（仍复用内容哈希缓存向量）")
    ks.add_argument("--neighbors", type=int, choices=range(4), default=1, help="同族原文相邻动作数量（不是相似度）")
    ks.add_argument("--exclude-motion", action="append", default=[], help="仅 --motion：本次探索暂避已采用的动作 ID，可重复；不是编舞禁止项")
    kctx = ksub.add_parser("context", help="按项目 knowledge_policy 与镜头 knowledge_refs 输出镜头级知识注入（只读）")
    kctx.add_argument("--project", required=True)
    kctx.add_argument("--route", choices=("dance", "drama", "motion_transfer", "galgame"), default=None)
    target = kctx.add_mutually_exclusive_group()
    target.add_argument("--shot", default=None, help="镜头 ID，动作迁移用段 ID，Galgame 用场景 ID")
    target.add_argument("--job", help="舞蹈或短剧 Job ID，按母稿查看本 Job 的实际创作上下文")
    kctx.add_argument("--before", type=int, default=None,
                      help="窗口内连续前序 Job 数（缺省回退默认 3；跨镜/长镜头/承接关系需要时可由 AI 任意扩大，不是机械上限，原文随上下文直接返回）")
    kctx.add_argument("--after", type=int, default=None,
                      help="窗口内连续后序 Job 数（缺省回退默认 3；跨镜/长镜头/伏笔回扣需要时可由 AI 任意扩大，不是机械上限）")
    kchk = ksub.add_parser("check", help="知识分层/排除/授权事实检查（仓库索引或项目）")
    kchk.add_argument("--project", default=None)
    kchk.add_argument("--route", choices=("dance", "drama", "motion_transfer", "galgame"), default=None)
    kchk.add_argument("--repo", action="store_true", help="检查知识索引、注册表、依赖与 L3 是否被列为必读/默认导航")
    kchk.add_argument("--index", action="store_true", help="额外严格核对本地语义 HNSW 索引与当前语料指纹一致（非 ready 则报 BLOCKED）")
    ksub.add_parser("verify")

    tp = sub.add_parser("tela", help="Tela 能力位与依赖（capabilities/doctor 只读；setup ensure 可下载官方底模）")
    tsub = tp.add_subparsers(dest="tela_cmd", required=True)
    tc = tsub.add_parser("capabilities", help="列出全部 Tela 能力位、状态与下一步")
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
    ctv.add_argument("--draft", action="store_true",
                     help="配合 --file 只审纯正文草稿（不要求 ## H3 BODY 外壳/jobNN 命名/工程；只读零写盘）")
    ctv.add_argument("--mode", help="草稿模式 Ref2VA/T2VA/I2VA/FL2VA/L2VA（配合 --draft）")
    ctv.add_argument("--duration", type=float, default=None, help="草稿单 Job 时长秒（提供时核对切点不超时）")
    ctv.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    ctv.set_defaults(fn=cmd_contract)
    ab = sub.add_parser("audit-basis", help="只读输出当前审计对象、依据哈希与独立审核覆盖，不签发 PASS")
    _gate_common(ab, routes=(*GATE_ROUTES, "music"))
    ab.set_defaults(fn=cmd_audit_basis)
    gc = sub.add_parser("check", help="执行当前阶段全部适用的确定性门禁（合同+格式）")
    _gate_common(gc)
    gc.add_argument("--stage", choices=GATE_STAGES + ("retire", "all"), default=None,
                    help="缺省时按产物存在链自动识别；retire 走引擎退役门禁")
    gc.add_argument("--no-write", action="store_true", help="audit only，不写 gate-status.json")
    gc.add_argument("--artifact", help="局部只读校验单个产物（不写 gate-status.json）")
    gc.add_argument("--file", help="局部只读校验单个提示词文件（含 Shot 合同）")
    gc.add_argument("--changed", action="store_true", help="仅校验相对上次门禁基线发生变化的产物")
    gc.add_argument("--parallel", action="store_true", help="可选：并行执行互相独立的局部文件检查")
    gc.set_defaults(fn=cmd_check)
    gb = sub.add_parser("build", help="通过 prompts 门禁后编译工程（调用共享 templates/build.py）")
    _gate_common(gb)
    gb.add_argument("--preflight-only", action="store_true", help="只验证编译条件")
    gb.add_argument("extra", nargs=argparse.REMAINDER, help="透传给共享 templates/build.py 的参数")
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
    gr.add_argument("--detach", action="store_true",
                    help="通过门禁后以系统级独立进程后台运行，立即返回；日志写任务根 run.log，pid 写 run.pid（非交互环境默认开启）")
    gr.add_argument("--wait", dest="wait", action="store_true",
                    help="强制前台等待生成完成（交互终端默认；agent/管道默认 --detach）")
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
            view = query.add_mutually_exclusive_group()
            view.add_argument("--brief", action="store_true", help="仅返回核心与焦点原文索引及来源变化")
            view.add_argument("--details", action="store_true", help="展开完整阶段清单与按需导航")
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
    rdo_context.add_argument("--changed", action="store_true", help="累计刷新已登记阶段，仅返回变化原文并去重")
    rdo_context.add_argument("--context", action="store_true", help="显式输出限预算阶段正文包（32 KiB 原文）")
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
    rh = rvsub.add_parser("host", help="检查独立审核宿主；仅管理员可显式登记公钥")
    rh.add_argument("--signed", action="store_true", help="仅诊断可选的签名验证环境")
    rh.add_argument("--install-public-key", help="管理员提供的宿主 Ed25519 原始公钥十六进制文件")
    rh.add_argument("--fingerprint", help="经独立渠道确认的公钥原始字节 SHA256")
    rh.set_defaults(fn=cmd_review)
    ra = rvsub.add_parser("audit", help="经宿主原生独立子代理/会话审当前路线的提示词与相关母稿；不签发成片回执")
    ra.add_argument("--project", default=".")
    ra.add_argument("--route", choices=GATE_ROUTES)
    ra.add_argument("--timeout", type=int, default=600)
    ra.add_argument("--native", metavar="CREATOR_SESSION", required=True,
                    help="输出纯文字请求，由宿主从原生独立子代理/会话转回单行 JSON")
    ra.set_defaults(fn=cmd_review)
    rw = rvsub.add_parser("write", help="写 task/reviews/receipt.json")
    rw.add_argument("--project", default=".")
    rw.add_argument("--reviewer", required=True)
    rw.add_argument("--artifact", action="append", default=[],
                    help="被审产物相对路径，可重复")
    rw.add_argument("--request", default=None, help="可选：被审请求路径；动态审核默认不落盘请求")
    rw.add_argument("--verdict", choices=("PASS", "FIX", "BLOCK", "REVIEW"),
                    help="独立导演/评审对当前成片的最终结论（最终验收必须提供，且与另两个字段同时提供）")
    rw.add_argument("--visual-verification", choices=("verified", "not_run"),
                    help="视觉验收是否实际执行；仅技术抽帧必须填 not_run（最终验收必须提供）")
    rw.add_argument("--blocking-count", type=int,
                    help="当前成片未关闭的 blocking 数量；>0 时最终阶段阻断（最终验收必须提供）")
    rw.add_argument("--unverified-scope", action="append", default=None,
                    help="本次未验证的质量范围标记（如 continuous_playback、audio_listening、visual_frames），可重复")
    rw.add_argument("--evidence-reviewed", action="append", default=None,
                    help="实际查看过的证据类型（contact_sheet、dense_frames、subtitle_band、playback、audio_listening、media_probe），可重复")
    rw.set_defaults(fn=cmd_review)
    rs = rvsub.add_parser("skip", help="写 task/reviews/skip.json")
    rs.add_argument("--project", default=".")
    rs.add_argument("--confirmation-id", required=True)
    rs.add_argument("--reason", default="user declined review")
    rs.set_defaults(fn=cmd_review)
    rst = rvsub.add_parser("status", help="只读输出当前审稿覆盖、增量范围和审核证据状态")
    rst.add_argument("--project", default=".")
    rst.add_argument("--route", choices=("dance", "drama", "motion_transfer"))
    rst.set_defaults(fn=cmd_review)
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
    import galgame_renpy
    galgame_renpy.register_subcommands(sub, wrap=True)

    a = ap.parse_args()
    if a.cmd == "knowledge" and a.kcmd == "check":
        a.registered_commands = set(sub.choices).union(PROJECT_CLI_CMDS)
        a.registered_subcommands = registered_subcommands(sub)
    if a.cmd == "init": return cmd_init(a)
    if a.cmd == "status": return cmd_status(a)
    if a.cmd == "version": return cmd_version(a)
    if a.cmd == "compat": return cmd_compat(a)
    if a.cmd == "doctor": return cmd_doctor(a)
    if a.cmd == "manifest": return cmd_manifest(a)
    if a.cmd == "test": return cmd_test(a)
    if a.cmd == "host": return cmd_host(a)
    if a.cmd == "skill-source": return cmd_skill_source(a)
    if a.cmd == "install": return cmd_install(a)
    if a.cmd == "setup": return cmd_setup(a)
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
    if a.cmd == "galgame": return a.fn(a)
    if a.cmd == "tela": return cmd_tela(a)
    if a.cmd == "upscale": return cmd_upscale(a)
    if getattr(a, "kcmd", None) == "register": return cmd_knowledge_register(a)
    if getattr(a, "kcmd", None) == "browse": return cmd_knowledge_browse(a)
    if getattr(a, "kcmd", None) == "chapter": return cmd_knowledge_chapter(a)
    if getattr(a, "kcmd", None) == "search": return cmd_knowledge_search(a)
    if getattr(a, "kcmd", None) == "index": return cmd_knowledge_index(a)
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

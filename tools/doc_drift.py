# -*- coding: utf-8 -*-
"""文档 ↔ 代码漂移门禁：prose 里复述的机器事实必须与代码一致。

no-prose 审计（2026-12-13）后，文档里仍保留四类“复述代码”的事实。它们不再靠人肉同步：

1. 引擎时长上限——文档写的 N 秒必须等于 ``tools/engine_limits.py`` 的当前值。
   windowed 上限 120 s → 600 s 那一次，同一个常数散落在 33 个文件里逐个手改。
2. 检查码——文档声称工具会报的 ``E_`` / ``W_`` / ``N_`` 码必须在代码里真的被发出，
   且级别字母一致。``N_AUDIO_HANDOFF`` 曾被写成 ``E_``，AI 会把提示当阻断。
3. 仓库路径——文档里以仓库顶层目录开头的反引号路径必须解析到真实文件
   （Skill 内部的相对路径按 Skill 根解析）。
4. 退役的阶段代号——短剧重构前的 ``SD1–SD6`` 在活动文档里已无定义，不许再拿来指阶段。

用法：
    python tools/doc_drift.py            # 逐条列出；退出码 1 表示有漂移
    python tools/doc_drift.py --json     # 机器可读

历史记录如实保留旧名，不参与检查：``reports/``、``research-archive/``、
``references/KNOWLEDGE_CHANGELOG.md`` 与指纹保护的舞蹈动作库原文。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import engine_limits  # noqa: E402

SELF = Path(__file__).resolve()
LIBRARY = "references/source-library/dance-motion-chain-h3-Rev1.14.md"
HISTORY_FILES = (LIBRARY, "references/KNOWLEDGE_CHANGELOG.md",
                 "PACKAGE_MANIFEST.json", "VERSION.json")
# 随包分发、会被 AI 读到的目录；venv、构建产物、基线证据不在其中
SCAN_DIRS = (".cursor", "apps", "config", "core", "dance-quality-system", "launcher",
             "references", "schemas", "scripts", "skills", "templates", "tests", "tools")
CODE_DIRS = ("tools", "scripts", "launcher", "apps", "dance-quality-system", "core",
             "templates", "config")
CODE_SUFFIXES = (".py", ".json", ".ps1", ".bat", ".sh")
# 不是生成时长的秒数：超时、轮询、休息
_NOT_DURATION = re.compile(r"超时|等待|timeout|轮询|休息|重试|retry|延时|宽限", re.I)


def prose_files(suffixes: tuple[str, ...], repo: Path = REPO) -> list[Path]:
    """随包分发、AI 会读到的文档与内嵌说明文本。"""
    files = [p for p in repo.iterdir()
             if p.is_file() and p.suffix.lower() in suffixes and not p.name.startswith(".")]
    for d in SCAN_DIRS:
        base = repo / d
        if not base.is_dir():
            continue
        files += [p for p in base.rglob("*")
                  if p.is_file() and p.suffix.lower() in suffixes and p != SELF
                  and not any(part.startswith(".") or part in ("__pycache__", "node_modules")
                              for part in p.relative_to(base).parts[:-1])]
    return sorted(p for p in files if _rel(p, repo) not in HISTORY_FILES)


def _rel(path: Path, repo: Path) -> str:
    return path.resolve().relative_to(repo.resolve()).as_posix()


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- 1. 时长上限
_CLAUSE = re.compile(r"[。；;|]")
_KEY = re.compile(
    r"(?<![A-Za-z0-9_])(?P<k>windowed|single_pass|comfyui)(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9_])(?P<cf>cf)(?![A-Za-z0-9_])", re.I)
_N = r"(\d+(?:\.\d+)?)"
_U = r"\s*(?:秒|秒钟|s(?![A-Za-z]))"
_F = r"(?<![\d.])(\d{3,4})\s*帧"
_CEIL_WORD = r"(?:上限|最长|最多|不超过|至多|≤|<=|可到|可用到)"
_SECONDS = (
    re.compile(_CEIL_WORD + r"[^，,。；;|\d]{0,14}" + _N + _U),
    # “ComfyUI 当前工作流 15 秒”“CF 单 Job >15 秒报错”：引擎词后紧跟段/窗词再跟秒数
    re.compile(r"(?:comfyui|(?<![A-Za-z0-9_])cf(?![A-Za-z0-9_]))[^，,。；;|\d]{0,18}"
               r"(?:单段|每段|单 ?job|单窗|每镜|单次|工作流)[^，,。；;|\d]{0,8}" + _N + _U, re.I),
    re.compile(_N + r"\s*[–\-~至]\s*" + _N + _U),            # “4–15 秒”，取范围上端
    re.compile(_N + _U + r"[^，,。；;|]{0,6}(?:上限|单窗)"),  # “27.1s 上限”
    re.compile(r"windowed[^\d，,。；;|]{0,8}" + _N + _U, re.I),  # “windowed 600 s 工程防呆上限”
)
_FRAMES = (
    re.compile(_CEIL_WORD + r"\s*" + _F),
    re.compile(r"single_pass[^\d。；;|]{0,8}" + _F, re.I),
    re.compile(_F + r"[^，,。；;|]{0,4}(?:上限|单窗)"),
)
# 文档在纠正旧说法（“不要再写上限 15 秒 / 362 帧”），不是在陈述当前上限
_NEGATED = re.compile(r"不再|不要|勿|别再|别写|旧口径|旧版|以前|过去|曾|已废除|已退役|历史上|no longer")
_KIND_LABEL = {"windowed": "Tela windowed_long_video", "single_pass": "Tela single_pass",
               "comfyui": "ComfyUI 单段", "cf": "ComfyUI 单段"}
_AUTHORITY = {"windowed": "windowed", "single_pass": "single_pass",
              "comfyui": "comfyui", "cf": "comfyui"}


def engine_facts() -> dict:
    """时长上限的唯一事实源：templates/tela/profiles.json 经 engine_limits 读出。"""
    tela = engine_limits.limits_for("tela")
    policy = engine_limits.tela_policy()
    return {
        "comfyui": engine_limits.limits_for("comfyui").single_pass_seconds,
        "single_pass": tela.single_pass_seconds,
        "windowed": tela.max_segment_seconds,
        "frames": int(policy.get("single_pass_frames") or 651),
    }


def _allowed(kind: str, facts: dict) -> set[float]:
    if kind == "windowed":
        return {facts["windowed"]}
    if kind == "single_pass":       # 文档允许写约数：27.125 / 27.1 / 27
        return {facts["single_pass"], round(facts["single_pass"], 1),
                float(round(facts["single_pass"]))}
    return {facts["comfyui"]}


def _value_belongs_to(kind: str, value: float, unit: str, facts: dict) -> bool:
    if unit == "帧":
        return kind in ("single_pass", "windowed") and value == facts["frames"]
    return value in _allowed(kind, facts)


def limit_drift_in_line(line: str, facts: dict) -> list[str]:
    """一行 prose 里与 engine_limits 不一致的时长上限；空列表表示一致或未提及。

    归属规则：一个“上限 N 秒”属于它前面最近的引擎关键词（windowed / single_pass /
    ComfyUI）；同一分句出现多个引擎词时，先按数值命中缩小候选（如“可长于
    single_pass（windowed 防呆上限 600 秒）”归 windowed），再取最近的命中词；
    前面没有关键词就不判。
    """
    out: list[str] = []
    for clause in _CLAUSE.split(line):
        keys = [(m.start(), (m.group("k") or m.group("cf")).lower()) for m in _KEY.finditer(clause)]
        if not keys or _NEGATED.search(clause):
            continue
        hits: dict[tuple[int, float, str], None] = {}
        for unit, patterns in (("秒", _SECONDS), ("帧", _FRAMES)):
            for rx in patterns:
                for m in rx.finditer(clause):
                    if _NOT_DURATION.search(clause[max(0, m.start() - 14):m.start()]):
                        continue
                    hits[(m.start(m.lastindex), float(m.group(m.lastindex)), unit)] = None
        for (pos, value, unit) in hits:
            earlier = [k for p, k in keys if p < pos]
            if not earlier:
                continue
            kinds = list(dict.fromkeys(earlier))
            matched = [k for k in kinds if _value_belongs_to(k, value, unit, facts)]
            pool = matched or kinds
            kind = max(pool, key=lambda k: max(p for p, kk in keys if kk == k and p < pos))
            if unit == "帧":
                if kind in ("single_pass", "windowed") and value != facts["frames"]:
                    out.append(f"文档写 Tela {_KIND_LABEL[kind]} {value:g} 帧，"
                               f"engine_limits 当前 single_pass 是 {facts['frames']} 帧")
            elif value not in _allowed(kind, facts):
                out.append(f"文档写 {_KIND_LABEL[kind]} 上限 {value:g} 秒，"
                           f"tools/engine_limits.py 当前是 {facts[_AUTHORITY[kind]]:g} 秒")
    return out


def limit_drift(repo: Path = REPO) -> list[str]:
    facts = engine_facts()
    out: list[str] = []
    for path in prose_files((".md", ".json"), repo):
        if path.parent.name == "tela" and path.name == "profiles.json":
            continue                                    # 事实源本身
        for no, line in enumerate(_text(path).splitlines(), 1):
            out += [f"{_rel(path, repo)}:{no}: {msg}" for msg in limit_drift_in_line(line, facts)]
    return out


# ---------------------------------------------------------------- 2. 检查码
_CODE = re.compile(r"(?<![A-Za-z0-9])[EWNC]_[A-Z][A-Z0-9_]+")
_BACKTICK = re.compile(r"`([^`\n]+)`")
# 文档在陈述“这个码已经没了”，属于历史说明
_CODE_RETIRED = re.compile(r"已删|已退役|已移除|已废除|不再报|不再输出|不再使用|no longer|retired")
_LEVEL = {"E": "阻断", "W": "警告", "N": "提示", "C": "阻断"}
# 已知欠账：(文档相对路径, 检查码) -> 说明。只在问题仍存在时保留；
# 语义启发式检查已整体移除，当前无豁免。
CODE_KNOWN_DEBT: dict[tuple[str, str], str] = {}


def _docstring_ids(tree: ast.AST) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                found.add(id(first.value))
    return found


def _python_codes(path: Path) -> tuple[set[str], set[str]]:
    """(完整码, 动态前缀)。只认会被发出的字符串字面量；docstring 与注释不算。"""
    exact: set[str] = set()
    prefixes: set[str] = set()
    try:
        tree = ast.parse(_text(path))
    except SyntaxError:
        return exact, prefixes
    docstrings = _docstring_ids(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for part in node.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    prefixes |= {c for c in _CODE.findall(part.value) if c.endswith("_")}
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            exact |= {c for c in _CODE.findall(node.value) if not c.endswith("_")}
    return exact, prefixes


def code_corpus(repo: Path = REPO) -> tuple[set[str], set[str]]:
    """非测试代码里会被发出的检查码，以及 f-string 拼出的前缀（如 ``E_PROMPT_AUDIT_``）。"""
    exact: set[str] = set()
    prefixes: set[str] = set()
    for d in CODE_DIRS:
        base = repo / d
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in CODE_SUFFIXES or path == SELF:
                continue
            if any(part.startswith(".") or part in ("__pycache__", "node_modules")
                   for part in path.relative_to(base).parts[:-1]):
                continue
            if path.suffix.lower() == ".py":
                e, p = _python_codes(path)
                exact, prefixes = exact | e, prefixes | p
            else:
                exact |= {c for c in _CODE.findall(_text(path)) if not c.endswith("_")}
    for name in ("runner/run_all.py", "galgame_launcher.py", "galgame_assets.py"):
        if (repo / name).is_file():
            e, p = _python_codes(repo / name)
            exact, prefixes = exact | e, prefixes | p
    return exact, prefixes


def code_drift_in_token(token: str, exact: set[str], prefixes: set[str]) -> list[str]:
    """反引号片段里代码不会发出的检查码。家族通配（``E_SCHEMA_*``）按前缀匹配。"""
    out: list[str] = []
    for m in _CODE.finditer(token):
        code = m.group(0)
        family = token[m.end():m.end() + 1] in ("*", "…", "<")
        live = exact | prefixes
        if code in exact or (family and any(k.startswith(code.rstrip("_")) for k in live)):
            continue
        if not family and any(code.startswith(p) for p in prefixes):
            continue
        hint = ""
        for letter in "EWNC":
            if letter + code[1:] in exact:
                hint = f"；代码里是 {letter + code[1:]}（{_LEVEL[letter]}）"
        out.append(code + hint)
    return out


def code_drift(repo: Path = REPO) -> list[str]:
    exact, prefixes = code_corpus(repo)
    out: list[str] = []
    for path in prose_files((".md",), repo):
        rel = _rel(path, repo)
        for no, line in enumerate(_text(path).splitlines(), 1):
            if _CODE_RETIRED.search(line):
                continue
            for token in _BACKTICK.findall(line):
                for msg in code_drift_in_token(token, exact, prefixes):
                    code, _, hint = msg.partition("；")
                    if (rel, code) not in CODE_KNOWN_DEBT:
                        out.append(f"{rel}:{no}: 引用了代码里不存在的检查码 {code}{('；' + hint) if hint else ''}")
    return out


# ---------------------------------------------------------------- 3. 仓库路径
_CUT = re.compile(r"[\s:：§(（\[{<>=,，;；\"'*|]")
# “python scripts/h3av.py check”“powershell -File x.ps1”：命令后的脚本路径同样要存在
_COMMAND = re.compile(r"^(?:python3?|py|powershell|pwsh|bash|sh)\s+(?:-[A-Za-z]+\s+\S+\s+)?")
_SHIPPED_DIRS = ("apps", "config", "core", "dance-quality-system", "launcher", "references",
                 "runner", "schemas", "scripts", "skills", "templates", "tests", "tools")
# 外部产品的文件名引述，路径不从本仓库解析
PATH_EXEMPT_FILES = {"references/KNOWLEDGE_SOURCE_INDEX.md"}
PATH_EXEMPT_LINES = re.compile(r"^来源：")
# 文档明说“不存在”的路径，是在纠正旧说法，不算漂移
_SAYS_ABSENT = re.compile(r"不存在|勿引用|已删除|已移除|不要再用")
# 只在合同里出现、不属于仓库路径的记号（显式豁免，逐条写原因）
PATH_EXEMPT = {
    "core/capability-registry": "registry 是合同概念名，不是仓库路径",
    "skills/functional": "能力合同预留的目录，当前不存在",
    "tools/pre-execute": "DSH 宿主事件名，不是仓库路径",
    "tools/post-execute": "DSH 宿主事件名，不是仓库路径",
}


def path_tokens(line: str) -> list[str]:
    """一行里形如 ``skills/x/SKILL.md`` 的仓库路径（以随包顶层目录开头）。"""
    out = []
    for token in _BACKTICK.findall(line):
        head = _CUT.split(_COMMAND.sub("", token, count=1), 1)[0].strip().rstrip(".,;:)）")
        if not head or "/" not in head or head.split("/")[0] not in _SHIPPED_DIRS:
            continue
        if any(ch in head for ch in "*{…") or head.endswith(("-", "_")) or "xxx" in head:
            continue
        out.append(head)
    return out


def path_resolves(head: str, doc: Path, repo: Path) -> bool:
    """仓库根、文档所在目录及其各级上级（Skill 根）任一处存在即算解析成功。"""
    target = head.rstrip("/")
    bases = [repo, doc.parent.resolve(), *doc.parent.resolve().parents]
    return any((base / target).exists() for base in bases)


def path_drift(repo: Path = REPO) -> list[str]:
    out: list[str] = []
    for path in prose_files((".md",), repo):
        rel = _rel(path, repo)
        for no, line in enumerate(_text(path).splitlines(), 1):
            if rel in PATH_EXEMPT_FILES or PATH_EXEMPT_LINES.match(line) or _SAYS_ABSENT.search(line):
                continue
                # 外部知识包/产品的目录引述，路径不从本仓库解析
            for head in path_tokens(line):
                if head.rstrip("/") not in PATH_EXEMPT and not path_resolves(head, path, repo):
                    out.append(f"{rel}:{no}: 仓库里找不到 {head}")
    return out


# ---------------------------------------------------------------- 4. 退役的阶段代号
# 短剧 2026-12 重构前的阶段编号 SD1–SD6；现行流程只按阶段名字说，这套编号在活动文档里已无定义
_RETIRED_STAGE = re.compile(r"(?<![A-Za-z0-9])SD[1-6](?![0-9])")
_STAGE_RETIRED = re.compile(r"旧体系|已退役|migration-only")


def stage_drift(repo: Path = REPO) -> list[str]:
    out: list[str] = []
    for path in prose_files((".md",), repo):
        for no, line in enumerate(_text(path).splitlines(), 1):
            if _RETIRED_STAGE.search(line) and not _STAGE_RETIRED.search(line):
                out.append(f"{_rel(path, repo)}:{no}: 退役的阶段代号 SD1–SD6（改成阶段名字）")
    return out


# ---------------------------------------------------------------- 公共
def scan(repo: Path = REPO) -> dict[str, list[str]]:
    return {"limits": limit_drift(repo), "codes": code_drift(repo), "paths": path_drift(repo),
            "stages": stage_drift(repo)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="文档 ↔ 代码漂移门禁")
    ap.add_argument("--json", action="store_true", help="机器可读")
    a = ap.parse_args(argv)
    result = scan()
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for kind, items in result.items():
            print(f"[{kind}] {len(items)}")
            for item in items:
                print("  " + item)
    total = sum(len(v) for v in result.values())
    if not a.json:
        print("DOC DRIFT OK" if not total else f"DOC DRIFT: {total} 处漂移")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())

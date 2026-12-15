# -*- coding: utf-8 -*-
"""按 git diff 选择受影响测试，避免每次跑全量。

用法：
    python tools/test_impact.py                 # 相对 HEAD 的工作树改动
    python tools/test_impact.py --base main     # 与某个基线比较
    python tools/test_impact.py --json          # 机器可读
    python tools/test_impact.py --run           # 直接跑建议测试

原则：只列有明确映射或能被测试内容命中的测试；没有映射就返回空，
不把“不知道”扩大成全量测试。全量仍由人按风险决定。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def _norm(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def _all_tests() -> list[str]:
    return sorted(p.name for p in TESTS.glob("test_*.py"))


def _expand(globs: list[str]) -> list[str]:
    out: set[str] = set()
    for pattern in globs:
        for p in TESTS.glob(pattern):
            if p.is_file() and p.name.startswith("test_") and p.suffix == ".py":
                out.add(p.name)
    return sorted(out)


def _tests_mentioning(token: str) -> list[str]:
    """测试文件名或正文出现 token 的测试；用于 tools/<stem> 这类局部映射。"""
    token = token.lower()
    out = []
    for name in _all_tests():
        p = TESTS / name
        if token in name.lower():
            out.append(name)
            continue
        try:
            text = p.read_text(encoding="utf-8").lower()
        except (OSError, UnicodeDecodeError):
            continue
        if token in text:
            out.append(name)
    return out


# (路径正则, 测试 glob, 原因)。只写明确的映射，不用“任何改动都跑全量”兜底。
_RULES: list[tuple[re.Pattern[str], list[str], str]] = [
    (re.compile(r"^runner/"), ["test_runner_*.py", "test_runtime_refs.py"], "runner 执行层"),
    (re.compile(r"^runner/run_all\.py$"), ["test_runner_*.py", "test_runtime_refs.py",
                                            "test_build_template.py",
                                            "test_model_plan.py", "test_build_model_plan.py"],
     "runner 与构建产物交界"),
    (re.compile(r"^templates/build\.py$"),
     ["test_build_template.py", "test_gen_build_config.py", "test_contract_versions.py",
      "test_project_controls.py", "test_parameter_catalog.py",
      "test_model_plan.py", "test_build_model_plan.py"], "构建模板 / project 编译"),
    (re.compile(r"^templates/tela/|^templates/.*tela"),
     ["test_tela_*.py", "test_make_tela_view.py", "test_engine_limits.py"], "Tela 模板 / 能力"),
    (re.compile(r"^scripts/h3av\.py$|^launcher/"),
     ["test_h3av_*.py", "test_launcher_*.py", "test_project_cli.py",
      "test_entry_consistency.py", "test_portable_core.py"], "CLI / 启动入口"),
    (re.compile(r"^VERSION\.json$|^PACKAGE_MANIFEST\.json$"),
     ["test_portable_core.py"], "版本与清单"),
    (re.compile(r"^tests/cases\.json$"),
     ["test_behavior_case_packets.py", "test_behavior_probes.py"], "行为用例契约"),
    (re.compile(r"^schemas/"),
     ["test_contract_versions.py", "test_build_template.py", "test_gen_build_config.py",
      "test_drama_timeline_audio.py", "test_character_continuity_contract.py",
      "test_film_directing_schema.py", "test_generation_strategy_schema.py",
      "test_keyframe_binding.py", "test_schema_error_paths.py", "test_plan_contracts.py",
      "test_model_plan.py", "test_build_model_plan.py"],
     "Schema / 合同结构"),
    (re.compile(r"^core/quality/"),
     ["test_quality_protocol.py", "test_review_io_contract.py", "test_review_receipt.py",
      "test_director_behavior_contract.py",
      "test_h3_contracts_audit.py", "test_h3_prompt_craft_audit.py"],
     "质量制度 / 评审合同"),
    (re.compile(r"^skills/intent-router/|^skills/story-developer/|^references/creator-interview-protocol"),
     ["test_contract_versions.py", "test_capability_business_discovery.py"], "故事开发与意图路由结构"),
    (re.compile(r"^skills/drama-director/|^schemas/drama-plan"),
     ["test_drama_*.py", "test_character_continuity_contract.py", "test_plan_contracts.py",
      "test_prompt_contract_single_source.py"], "短剧导演 / 计划"),
    (re.compile(r"^skills/dance-director/|^skills/dance-choreography/"),
     ["test_engine_limits.py", "test_build_template.py", "test_quality_protocol.py",
      "test_reference_scope.py", "test_motion_transfer_contract.py"], "舞蹈导演 / 编舞"),
    (re.compile(r"^skills/video-reverse/"),
     ["test_motion_transfer_contract.py", "test_engine_limits.py", "test_reference_scope.py"],
     "动作迁移"),
    (re.compile(r"^skills/galgame-director/|^GALGAME_MODE"),
     ["test_galgame_*.py", "test_engine_limits.py"], "Galgame"),
    (re.compile(r"^skills/h3-multimodal-prompt/|^core/quality/h3-prompt-integrity|^core/quality/prompt-self-audit"),
     ["test_h3_contracts_audit.py", "test_h3_prompt_craft_audit.py",
      "test_prompt_contract_single_source.py"], "H3 提示词合同"),
    (re.compile(r"^tools/(engine_|model_plan|parameter_ledger)"),
     ["test_model_plan.py", "test_build_model_plan.py", "test_parameter_ledger.py",
      "test_parameter_catalog.py", "test_engine_*.py"], "引擎 / 模型决策 / 参数账本"),
    (re.compile(r"^references/model-"), ["test_model_plan.py", "test_build_model_plan.py"],
     "模型方案目录 / 选模政策"),
    (re.compile(r"^tools/tela_"), ["test_tela_*.py"], "Tela 工具"),
    (re.compile(r"^dance-quality-system/(check_composition\.py|schemas/)"),
     ["test_tempo_facts.py", "test_dance_shot_contract.py", "test_h3_contracts_audit.py"], "舞蹈结构与时间事实"),
    (re.compile(r"^tools/film_review\.py$"), ["test_film_review.py"], "成片审查证据"),
    (re.compile(r"^tools/(gen_build_config|final_format|check_deliverables|gate)"),
     ["test_gen_build_config.py", "test_check_deliverables_series.py",
      "test_delivery_and_gate.py", "test_h3av_gate_unpack.py"], "配置 / 门禁工具"),
    (re.compile(r"^tests/test_.*\.py$"), [], "测试自身（按文件名直接加入）"),
    (re.compile(r"^examples/"), ["test_build_template.py", "test_tela_view_derive.py",
                                 "test_galgame_launcher.py"], "示例工程"),
]

_DOC = re.compile(r"\.(md|txt|rst)$|^docs/")
_GENERIC_TOOL = re.compile(r"^tools/([A-Za-z0-9_]+)\.py$")
_GENERIC_SKILL = re.compile(r"^skills/([A-Za-z0-9_-]+)/")


def suggested_tests(changed: list[str]) -> list[dict]:
    """→ [{path, reasons}]；不返回未映射的测试，也不把无映射变成全量。"""
    reasons: dict[str, set[str]] = {}

    def add(name: str, why: str) -> None:
        if name.startswith("test_") and name.endswith(".py"):
            reasons.setdefault("tests/" + name, set()).add(why)

    for raw in changed:
        path = _norm(raw)
        if not path:
            continue
        if path.startswith("tests/") and path.endswith(".py"):
            if (ROOT / path).is_file():
                add(Path(path).name, "改动测试自身")
            continue
        if _DOC.search(path):
            # 文档没有业务测试，只映射到“文档 ↔ 代码漂移”门禁（它逐行读文档）。
            add("test_doc_drift.py", "文档 ↔ 代码漂移门禁")
            continue

        matched = False
        for pattern, globs, why in _RULES:
            if pattern.search(path):
                matched = True
                for name in _expand(globs):
                    add(name, why)
        if matched:
            continue

        m = _GENERIC_TOOL.match(path)
        if m:
            for name in _tests_mentioning(m.group(1)):
                add(name, f"工具 {m.group(1)}")
            continue

        m = _GENERIC_SKILL.match(path)
        if m:
            token = m.group(1).replace("-", "_")
            for name in _tests_mentioning(token):
                add(name, f"Skill {m.group(1)}")

    return [{"path": p, "reasons": sorted(rs)} for p, rs in sorted(reasons.items())]


def _git_changed(base: str | None) -> list[str]:
    cmd = ["git", "diff", "--name-only"]
    cmd.append(base if base else "HEAD")
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit((r.stderr or "git diff 失败").strip())
    changed = [x for x in r.stdout.splitlines() if x.strip()]
    if not base:
        u = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"],
                           cwd=str(ROOT), capture_output=True, text=True)
        if u.returncode == 0:
            changed.extend(x for x in u.stdout.splitlines() if x.strip())
    return sorted(dict.fromkeys(changed))


def _report(base: str | None, changed: list[str]) -> dict:
    tests = suggested_tests(changed)
    command = [sys.executable, "-X", "utf8", "-B", "-m", "pytest",
               *[t["path"] for t in tests], "-q"] if tests else []
    return {"base": base or "HEAD", "changed": changed, "tests": tests,
            "command": command, "checks": ["python scripts/h3av.py doctor"]}


def _cmdline(cmd: list[str]) -> str:
    """可复制到当前 shell 的命令行；Windows 路径含空格时加引号。"""
    if os.name == "nt":
        return subprocess.list2cmdline(cmd)
    return shlex.join(cmd)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按 git diff 选择受影响测试")
    ap.add_argument("--base", help="git diff 基线；默认 HEAD（含未跟踪文件）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--run", action="store_true", help="直接运行建议测试")
    args = ap.parse_args(argv)

    report = _report(args.base, _git_changed(args.base))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"改动 {len(report['changed'])} 个文件：")
        for p in report["changed"]:
            print(f"  {p}")
        print(f"\n建议测试 {len(report['tests'])} 项：")
        for item in report["tests"]:
            print(f"  {item['path']}")
            print(f"    <- {'；'.join(item['reasons'])}")
        if not report["tests"]:
            print("  （没有明确映射；不要因此自动跑全量，按风险决定）")
        if report["command"]:
            print("\n运行：")
            print("  " + _cmdline(report["command"]))
        print("\n辅助检查：")
        for c in report["checks"]:
            print(f"  {c}")

    if args.run:
        if not report["command"]:
            print("\n没有可运行的映射测试，未执行 pytest。")
            return 0
        return subprocess.run(report["command"], cwd=str(ROOT)).returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

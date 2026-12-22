#!/usr/bin/env python3
"""任务骨架校验（PROJECT_SCAFFOLD §2/§4 的脚本化约束）。

对进入执行路线的任务目录逐项核对：启动三件套在位且与模板逐字节一致、
Runner 与 skill 原件一致、build 产物齐、提示词带分隔标记且与段对齐、
模型路径任务内自带、无任务根私造脚本。--fix 把可复制项从 skill 仓库补齐；
其余违规人工处理。

Usage:
  python tools/verify_task_scaffold.py <task_dir> [--fix] [--skillpack-root DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_rules.prompt_contract import parse_prompt  # noqa: E402
import runtime_sync  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def prompt_marker_ok(path: Path) -> bool:
    return not any(i.severity == "ERROR" for i in parse_prompt(
        path.read_text(encoding="utf-8")).issues)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def template_mismatch(name: str, dst: Path, template: Path, repo: Path, *,
                      history_cache: dict[str, dict] | None = None) -> str:
    provenance = runtime_sync.template_provenance(repo, dst, template, history_cache=history_cache)
    if provenance["old_template"]:
        return (f"{name} 是旧版模板的原样副本，模板在它复制之后更新过"
                f"（从 {template.relative_to(repo).as_posix()} 重新原样复制即可）")
    if provenance["status"] == "unverifiable":
        return (f"{name} 与模板不一致；无法核对 Git 历史（{provenance['reason']}）。"
                f"禁止手改；若是从旧版模板复制的，重新原样复制即可")
    return f"{name} 与模板不一致（禁止手改；若是从旧版模板复制的，重新原样复制即可）"


def check_scaffold(task, repo=REPO, *, fix=False):
    task, repo = Path(task), Path(repo)
    problems: list[str] = []
    fixed: list[str] = []

    def copy_from(src: Path, dst: Path, what: str) -> None:
        # 覆盖用户任务文件前先留底；所有 Skill 备份统一落 .h3-autovideo/backups/。
        if dst.is_file():
            backup = runtime_sync.backup_file(task, dst, label=what)
            fixed.append(f"{what} 旧文件已备份 → {backup.relative_to(task).as_posix()}")
        shutil.copyfile(src, dst)
        fixed.append(f"{what} ← 模板补齐/覆写")

    # ---- 启动三件套 + Runner：在位且与原件逐字节一致（--fix 可补） ----
    trio = {
        "run_all.py": repo / "runner" / "run_all.py",
        "start_gen.ps1": repo / "templates" / "start_gen.ps1",
        "一键启动.bat": repo / "templates" / "一键启动.bat",
    }
    history_cache: dict[str, dict] = {}
    mismatched = [src for name, src in trio.items()
                  if (task / name).is_file() and sha(task / name) != sha(src)]
    if mismatched:
        runtime_sync.prefetch_template_histories(repo, mismatched, history_cache)
    for name, src in trio.items():
        dst = task / name
        if not dst.is_file():
            problems.append(f"缺失 {name}（PROJECT_SCAFFOLD §2）")
            if fix:
                copy_from(src, dst, name)
        elif sha(dst) != sha(src):
            problems.append(template_mismatch(name, dst, src, repo, history_cache=history_cache))
            if fix:
                copy_from(src, dst, name)

    # ---- build 产物与配置 ----
    require = lambda cond, msg: None if cond else problems.append(msg)  # noqa: E731
    require((task / "task" / "build.py").is_file(), "缺失 task/build.py（模板原样复制）")
    require((task / "task" / "build-config.json").is_file(), "缺失 task/build-config.json")
    require((task / "project.json").is_file(), "缺失 project.json（build.py 产物）")
    require((task / "execution-policy.json").is_file(), "缺失 execution-policy.json")
    ref_map = task / "reference-map.json"
    require(ref_map.is_file() or (task / "task" / "reference-map.json").is_file(),
            "缺失 reference-map.json（参考权责）")
    project_data = {}
    try:
        project_data = json.loads((task / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    engine = str(project_data.get("engine") or "comfyui")
    # director_plan 只在 Drama 模式必交；Dance / Motion Transfer 不需要。
    if str(project_data.get("mode") or "") == "drama":
        require((task / "task" / "drama" / "drama-plan.json").is_file()
                or (task / "task" / "director_plan.json").is_file(),
                "缺失 task/drama/drama-plan.json（drama 必交；旧 task/director_plan.json 属迁移过渡）")
    if engine != "tela":
        # Tela 不读 ComfyUI 的模型搜索路径（权重目录由 execution-policy.json 的 tela_models / TELA_MODELS 决定）
        require((task / "extra_model_paths.yaml").is_file(),
                "缺失 extra_model_paths.yaml（模型搜索路径必须任务内自带，§4）")
    require((task / "全部提示词合并.md").is_file(), "缺失 全部提示词合并.md（build 产物）")
    for d in ("prompts", "task", "segments", "reference"):
        require((task / d).is_dir(), f"缺失目录 {d}/")

    # ---- 段与提示词对齐 + 分隔标记 ----
    # 提示词文件名由 task/build-config.json 的 scenes.prompt_file 决定：舞蹈是
    # prompts/seg{nn}.md，短剧是 prompts/job{nn}.md。别再写死 segNN，否则短剧必误报。
    pattern = "prompts/seg{nn}.md"
    try:
        cfg_data = json.loads((task / "task" / "build-config.json").read_text(encoding="utf-8"))
        pattern = str((cfg_data.get("scenes") or {}).get("prompt_file") or pattern)
    except (OSError, ValueError):
        pass

    def prompt_name(index: int) -> str:
        return pattern.replace("{nn}", f"{index:02d}").replace("{index}", str(index))

    proj = task / "project.json"
    if proj.is_file():
        scenes = json.loads(proj.read_text(encoding="utf-8")).get("scenes", [])
        ids = [s["id"] for s in scenes]
        for i, sid in enumerate(ids, 1):
            rel = prompt_name(i)
            seg = task / rel
            require(seg.is_file(), f"缺失 {rel}（段 {sid}）")
            if seg.is_file():
                require(prompt_marker_ok(seg), f"{rel} 缺 H3 BODY 分隔标记")
        stem = Path(pattern).name
        prefix, _, suffix = stem.partition("{nn}")
        actual = {p.as_posix() for p in (task / "prompts").glob(f"{prefix}*{suffix}")
                  if p.is_file()}
        actual = {Path(x).name for x in actual}
        expect = {Path(prompt_name(i)).name for i in range(1, len(ids) + 1)}
        require(actual == expect, f"prompts 与段数不一致：多 {sorted(actual - expect)} 少 {sorted(expect - actual)}")
    else:
        for seg in (task / "prompts").glob("*.md"):
            require(prompt_marker_ok(seg), f"{seg.name} 缺 H3 BODY 分隔标记")

    # ---- workflow 别名（= first）----
    wf = task / "workflow_first.api.json"
    alias = task / "workflow.api.json"
    if wf.is_file() and not alias.is_file():
        require(False, "缺失 workflow.api.json 别名（= first）")
        if fix:
            alias.write_bytes(wf.read_bytes())
            fixed.append("补 workflow.api.json 别名")

    # ---- 任务根卫生：禁止私造脚本与备份弃稿 ----
    strays = [p.name for p in task.glob("*.py") if p.name != "run_all.py"]
    require(not strays, f"任务根出现私造脚本：{strays}（PROJECT_SCAFFOLD §3 禁止）")
    junk = [p.name for p in task.glob("*.bak")] + [p.name for p in task.glob("pre-redesign*")]
    if (task / ".scaffold_backup").exists():
        problems.append("任务根存在旧式 .scaffold_backup；备份应统一放在 .h3-autovideo/backups/，请迁移后移除")
    require(not junk, f"任务根出现备份/弃稿文件：{junk}")

    return {"problems": problems, "fixed": fixed}


def main() -> int:
    ap = argparse.ArgumentParser(description="任务骨架校验/修复（PROJECT_SCAFFOLD §2/§4）")
    ap.add_argument("task", help="任务目录")
    ap.add_argument("--fix", action="store_true", help="可复制项不一致时从 skill 仓库补齐")
    ap.add_argument("--skillpack-root", default=str(REPO), help="skill 仓库根（缺省=本工具所在仓库）")
    a = ap.parse_args()

    task = Path(a.task)
    repo = Path(a.skillpack_root)
    result = check_scaffold(task, repo, fix=a.fix)
    problems, fixed = result["problems"], result["fixed"]
    # ---- 输出 ----
    for m in problems:
        print("❌", m)
    for f in fixed:
        print("🔧", f)
    if not problems:
        print("✅ 任务骨架完整（PROJECT_SCAFFOLD §2/§4）")
    if fixed:
        print("已修复：", "; ".join(fixed))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

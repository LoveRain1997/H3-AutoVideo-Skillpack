# -*- coding: utf-8 -*-
"""文档 ↔ 代码漂移门禁：当前仓库零漂移，且每类检查都抓得住真实漂移。

“抓得住”的用例用的都是这个仓库里真实出现过的错句：windowed 上限 120 s（改成 600 s 时
同一个常数散落在 17 个文件里手改）、把提示码 N_AUDIO_HANDOFF 写成阻断码 E_、
指向已搬家文件的路径。
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import doc_drift  # noqa: E402


def test_docs_do_not_drift_from_code():
    assert doc_drift.scan() == {"limits": [], "codes": [], "paths": [], "stages": []}


# ---------------------------------------------------------------- 退役的阶段代号
def test_retired_drama_stage_code_is_caught():
    """LORA_DECISION.md / SKILL.md 曾写“drama-director SD1–SD6 前”，重构后这套编号已无定义。"""
    assert doc_drift._RETIRED_STAGE.search("drama（在 `drama-director` SD1–SD6 前）")
    assert doc_drift._RETIRED_STAGE.search("SD5 拆段与 handoff 账本对接")
    assert not doc_drift._RETIRED_STAGE.search("Scene → Shot → Job 编译与 handoff 账本对接")
    assert not doc_drift._RETIRED_STAGE.search("SDCARD / USD1 / SD10")
    assert doc_drift._STAGE_RETIRED.search("旧体系（migration-only）里的 SD5")
    assert doc_drift.stage_drift() == []


# ---------------------------------------------------------------- 时长上限
# REVIEW_POLICY.md 在 windowed 上限改成 600 s 之前的写法
STALE_WINDOWED = ("Tela 更长的不中断镜头在同一 Job 内声明 `render_strategy=windowed_long_video`，"
                  "最长 120 秒。")
# FIXED_PIPELINE.md 同一轮漂移里的另一种写法
STALE_INLINE = "生成器从 `templates/tela/profiles.json` 读 651 帧 / 27.125 s / windowed 120 s 工程防呆上限"
# references/ai-driven-test-protocol.md 把成片实测长度当成了引擎上限
STALE_COMFYUI = "| MT 段长 | segment_plan.json | 不超过已锁定引擎上限（CF 15.05s；Tela single_pass 651 帧） |"


def _facts(**override):
    return {"comfyui": 15.0, "single_pass": 27.125, "windowed": 600.0, "frames": 651, **override}


def test_stale_windowed_ceiling_is_caught():
    assert doc_drift.limit_drift_in_line(STALE_WINDOWED, _facts()) == [
        "文档写 Tela windowed_long_video 上限 120 秒，tools/engine_limits.py 当前是 600 秒"]
    assert doc_drift.limit_drift_in_line(STALE_INLINE, _facts())
    assert doc_drift.limit_drift_in_line(STALE_COMFYUI, _facts())


def test_limit_authority_is_read_not_hardcoded():
    """上限改回 120，同一句话就该通过：判据来自 engine_limits，不是写死的 600。"""
    assert doc_drift.limit_drift_in_line(STALE_WINDOWED, _facts(windowed=120.0)) == []
    assert doc_drift.limit_drift_in_line(STALE_COMFYUI, _facts(comfyui=15.05)) == []


def test_current_true_statements_stay_clean():
    lines = [
        "Tela `single_pass` ≤651 帧（约 27.125 秒/24fps）；Tela 更长的不中断镜头在同一 Job 内声明 "
        "`render_strategy=windowed_long_video`，单 Job 可任意长，当前工程防呆上限 600 秒。",
        "- **单次生成上限由已锁定引擎决定。** ComfyUI 当前打包工作流每 Job ≤15 秒；",
        "| 行时钟 Job | 已锁定引擎的单次生成窗口（CF 4–15 秒；Tela single_pass 4–27 秒） |",
        "> 注意：`timeout_s` / `poll_s` 现在从配置生效；ComfyUI 缺省仍为 3600 秒，`poll_s` 缺省 2 秒。",
        "| 16 GB | `16gb` | 1.0MP；single_pass ≤651 帧，实测 328 帧通过 |",
        "| 完整一集 | 全集母稿 → N 个单窗任务（CF 约 15 秒；Tela 按 27.125 秒单窗或 windowed 窗口计划定） |",
        "长视频写 `windowed_long_video=true`，不要再写“上限 15 秒 / 362 帧”。",
    ]
    assert [msg for line in lines for msg in doc_drift.limit_drift_in_line(line, _facts())] == []


# ---------------------------------------------------------------- 检查码
def test_emitted_codes_win_over_docstrings():
    """craft.py 的 docstring 写着“E_AUDIO_* 是错误族”，实际发出的是 W_AUDIO_* / N_AUDIO_*。"""
    exact, prefixes = doc_drift.code_corpus()
    assert {"N_AUDIO_HANDOFF", "W_AUDIO_GLOBAL_OFFSET", "W_AUDIO_REQUIRE_H3_CUT",
            "W_CAMERA_VIEWPOINT_CONFLICT"} <= exact
    assert not {"E_AUDIO_HANDOFF", "E_AUDIO_GLOBAL_OFFSET", "E_CAMERA_VIEWPOINT_CONFLICT"} & exact
    assert "E_AUDIO_" not in prefixes


def test_wrong_severity_letter_is_caught():
    known = {"N_AUDIO_HANDOFF", "W_AUDIO_GLOBAL_OFFSET", "E_SOUNDSCAPE_EMPTY"}
    assert doc_drift.code_drift_in_token("E_AUDIO_HANDOFF", known, set()) == [
        "E_AUDIO_HANDOFF；代码里是 N_AUDIO_HANDOFF（提示）"]
    assert doc_drift.code_drift_in_token("`W_AUDIO_GLOBAL_OFFSET`", known, set()) == []


def test_family_and_dynamic_prefixes_resolve():
    known = {"E_SCHEMA_INVALID", "E_SEGMENT_ID_DUPLICATE", "E_TIME_VAGUE"}
    assert doc_drift.code_drift_in_token("E_SCHEMA_*", known, set()) == []
    assert doc_drift.code_drift_in_token("E_SEGMENT_ID_*", known, set()) == []
    assert doc_drift.code_drift_in_token("E_SCHEMA_CANONICAL", known, set()) == ["E_SCHEMA_CANONICAL"]
    # check_deliverables.py 用 f"E_PROMPT_AUDIT_{label}_MISSING" 拼码，文档写展开后的全名
    assert doc_drift.code_drift_in_token("E_PROMPT_AUDIT_G1_MISSING", set(), {"E_PROMPT_AUDIT_"}) == []


def test_known_debt_is_still_real():
    """欠账条目只在问题仍存在时保留；文件修好后删条目，别让豁免变成永久白名单。"""
    exact, _ = doc_drift.code_corpus()
    for (rel, code), _ in doc_drift.CODE_KNOWN_DEBT.items():
        assert code in (REPO / rel).read_text(encoding="utf-8"), f"{rel} 已修好，删掉 CODE_KNOWN_DEBT 的 {code}"
        assert code not in exact


# ---------------------------------------------------------------- 仓库路径
def test_moved_file_path_is_caught():
    doc = REPO / "references" / "engine-capability-contract.md"
    assert not doc_drift.path_resolves("references/engine-upgrade-runbook.md", doc, REPO)
    assert doc_drift.path_resolves("skills/python-script-generator/references/engine-upgrade-runbook.md", doc, REPO)


def test_skill_relative_paths_resolve_from_skill_root():
    doc = REPO / "skills" / "python-script-generator" / "SKILL.md"
    assert doc_drift.path_resolves("references/build-config.md", doc, REPO)
    # 同一个写法放进仓库级文档就不再成立：scripts/ 下只有 h3av.py
    music = REPO / "skills" / "music-analysis" / "SKILL.md"
    assert not doc_drift.path_resolves("scripts/cut_by_lyrics.py", music, REPO)


def test_path_tokens_keep_only_repo_paths():
    line = ("运行 `python scripts/h3av.py reading open --project <工程>`，读 "
            "`references/film-directing-knowledge/README.md` → `DIRECTING.md`，"
            "产物在 `task/prompt-audit.md`，模板 `templates/tela/tela-video-<mode>.json`")
    assert doc_drift.path_tokens(line) == ["scripts/h3av.py", "references/film-directing-knowledge/README.md"]

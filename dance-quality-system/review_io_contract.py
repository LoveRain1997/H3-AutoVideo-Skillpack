# -*- coding: utf-8 -*-
"""艺术审核的输入输出契约：路径固定，不准随项目漂移。

审核流程只有一份输入清单、一份输出文件；名字写死在这里，测试和文档都从这里取。
项目里出现新名字（例如又冒出一个 `g6-review.json`）就是违约，`tests/test_review_io_contract.py` 会拦。
"""

# 四条业务共用同一个审核产物名与同一个投喂清单名。
REVIEW_PROMPT = "review-prompt.md"          # 项目根：投喂包（固定的题 + 附件清单 + 回执要求）
REVIEW_OUTPUT = "task/art-review.md"        # 审核回执：五问答案 + 一张待改清单
REVIEW_UPGRADE = "task/art-review-upgrade.json"  # 经验升级：改动建议清单

# 每条业务的输入清单。左列是角色，右列是固定相对路径。
ROUTE_INPUTS = {
    "dance": {
        "prompts": "prompts/seg{index:02d}.md",
        "prompt_index": "prompts/all_prompts.md",
        "music_facts": "docs/audio_analysis.json",
        "cuts": "audio/segments/cuts_manifest.json",
        "composition": "task/dance-composition.json",
        "storyboard": "task/storyboard.json",
        "reference_map": "task/reference-map.json",
    },
    "drama": {
        "plan": "task/drama/drama-plan.json",
        "shots": "task/drama/storyboard.json",
        "script": "task/drama/script.md",
    },
    "motion_transfer": {
        "prompts": "prompts/seg{index:02d}.md",
        "reference_video": "refs/reference.mp4",
        "mechanism": "task/mechanism.json",
    },
    "galgame": {
        "branch_script": "task/galgame/branches.json",
        "visual_notes": "task/galgame/visual-notes.md",
    },
}

# 审核里不允许出现的旧产物名。发现即违约：它们属于已退出的打分架构。
BANNED_ARTIFACTS = (
    "g6-review.json",
    "g6-review-v2.json",
    "g6-review-v3.json",
    "g6-review-v4.json",
    "dance-score.json",
    "g6-skill-upgrade.json",
)

# 审核者允许读的“事实单源”。同一类事实只许有一个文件，其余为派生。
FACT_SOURCES = {
    "dance": ("music_facts",),
    "drama": ("plan",),
    "motion_transfer": ("mechanism",),
    "galgame": ("branch_script",),
}


def required_inputs(route: str) -> dict[str, str]:
    """返回该业务的固定输入表；未知业务直接报错，不许静默兜底。"""
    if route not in ROUTE_INPUTS:
        raise KeyError(f"未知业务路线：{route}")
    return dict(ROUTE_INPUTS[route])


def single_fact_source(route: str) -> tuple[str, ...]:
    if route not in FACT_SOURCES:
        raise KeyError(f"未知业务路线：{route}")
    return FACT_SOURCES[route]

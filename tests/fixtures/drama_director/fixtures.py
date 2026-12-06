# -*- coding: utf-8 -*-
"""Cross-genre fixtures for drama-director knowledge-adaptation tests.

Five anonymized scripts, each with one 'technique does NOT apply' trap.
These are test descriptions, not production director plans.
"""
FIXTURES = {
    "modern_reunion": {
        "title": "现代关系戏：重逢，一方隐瞒真实目的",
        "trap": "角色后退是为了给对方让路，不代表不信任",
        "trap_check": "back_step_motivation_must_be_spatial",
        "expect": ["subtext", "listener_reaction", "baseline_media_closeup_not_mandatory"],
    },
    "workplace_pressure": {
        "title": "职场权力戏：会议中有人以礼貌语言施压",
        "trap": "角色走近是威胁，不代表关系缓和",
        "trap_check": "approach_motivation_must_be_threat_not_reconciliation",
        "expect": ["polite_pressure_visible", "prop_state_tracked", "no_unmotivated_camera_move"],
    },
    "suspense_passing": {
        "title": "悬疑过场：人物看到异常，观众暂时不知道是什么",
        "trap": "本场已有自然空间构图，不需要额外隔断物",
        "trap_check": "no_added_partition",
        "expect": ["information_delay", "reaction_chain", "viewpoint_discipline"],
    },
    "fantasy_action": {
        "title": "奇幻动作戏：攻击有准备、出招、接触、结果",
        "trap": "多镜头动作链不得写进单个 Job 的 [Shot 2+]",
        "trap_check": "one_shot_per_job",
        "expect": ["action_causality", "separate_jobs", "assembly_cuts"],
    },
    "quiet_emotion": {
        "title": "安静情感戏：无台词冲突，但关系未说出口地变化",
        "trap": "越轴没有明确语义，不应为了风格使用；固定机位比环绕更能表达压抑",
        "trap_check": "no_gratuitous_axis_cross_or_orbit",
        "expect": ["pause_is_event", "visible_detail", "no_forced_event"],
    },
}

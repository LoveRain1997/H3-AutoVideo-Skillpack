# -*- coding: utf-8 -*-
"""艺术审核的输入输出契约（重做版）。

一个文件一个职责；一类事实只有一个文件说了算；四条业务共用同一个回执名。
名字写死在这里，测试、文档、干跑脚本都从这里取；要改名，先改这里与测试。
"""

# ---- 三种角色，三件事分开 -------------------------------------------------
ROLES = {
    "director": "写：编舞、分镜、提示词；按清单改。不给自己的作品下结论。",
    "reviewer": "判：一次看完全片，给判断与待改清单。不改提示词、不查字段、不算分。",
    "script": "验：结构、引用、时间、来源、切点。不说好不好看。",
}

# ---- 四条业务共用的固定名字 ---------------------------------------------
REVIEW_PROMPT = "review-prompt.md"                 # 项目根：投喂清单
REVIEW_OUTPUT = "task/art-review.md"               # 审核回执（四业务同名）
REVIEW_REQUEST = "task/review-request.md"          # 投喂包（固定题 + 固定附件）
REVIEW_UPGRADE = "task/art-review-upgrade.json"    # 经验升级：改动建议

# ---- 投喂：导演台 + 提示词 + 判断该业务艺术质量所必需的依据 ---------------
# 提示词是评审对象，不是评审者唯一的信息来源。看不到设计意图的评审只能检查
# 文字表面有没有写动作、机位和情绪，无法判断艺术选择是否成立。
DIRECTOR_STAND = "director-stand.md"                # 仓库 core/quality/ 下

ROUTE_INPUTS = {
    "dance": {
        "prompts": "prompts/seg{index:02d}.md",     # 评审对象
        "art_direction": "task/art-direction.json", # 导演构思
        "composition": "task/dance-composition.json",
        "storyboard": "task/storyboard.json",
        "cuts_manifest": "task/cuts_manifest.json", # 段界与节拍
        "music_analysis": "task/music-analysis.json",
    },
    "drama": {
        "prompts": "prompts/job{index:02d}.md",
        "director_plan": "task/drama/drama-plan.json",
        "episode_master": "task/episode-master.md",
        "storyboard": "task/storyboard.json",
    },
    "motion_transfer": {
        "prompts": "prompts/seg{index:02d}.md",
        "reverse_reports": "reverse-engineering/",
        "motion_sequence": "master/motion-sequence.json",
        "transfer_plan": "master/transfer-plan.json",
        "reference_map": "task/reference-map.json",  # 目标人物映射
    },
    "galgame": {
        "prompts": "prompts/scene{index:02d}.md",
        "story_master": "task/galgame/story-master.json",
        "canon": "task/common/canon.json",           # 原文事实账本
        "assets": "task/galgame/assets.json",
    },
}

CUTS_MANIFEST = "task/cuts_manifest.json"
ROUTE_INLINE_JSON = {"dance": (CUTS_MANIFEST,)}


# ---- 每条业务对应哪一台导演台（标题原文） --------------------------------
DIRECTOR_STAND_TITLES = {
    "dance": "## 舞蹈导演台",
    "drama": "## 短剧导演台",
    "motion_transfer": "## 动作迁移导演台",
    "galgame": "## 视觉小说导演台",
}


# ---- 每条业务固定的题（题不随项目变，项目只换附件） ----------------------
REVIEW_QUESTIONS = {
    "dance": [
        "动作成立吗——重心、支撑、呼吸、惯性讲得通吗",
        "与音乐同拍吗——峰值、停顿、收放落在拍点与乐句上吗",
        "镜头服务动作吗——机位随身体走吗，方向感、距离感读得懂吗",
        "画面分层吗——前景、人物、背景站得住吗，光有来处吗",
    ],
    "drama": [
        "意图读得出来吗——观众要知道的那件事，画面给了吗",
        "关系与权力写出来了吗——站位、视线、距离说清谁强谁弱吗",
        "节奏对吗——每个 beat 都有可见落点吗",
        "表演可信吗——反应先于台词吗，沉默里有内容吗",
        "美术一致吗——光、色、质地在一片里不漂吗",
    ],
    "motion_transfer": [
        "机制保真吗——受力、支点、发力顺序来自参考吗",
        "身份稳吗——脸、发型、体型在运动里漂吗",
        "时空一致吗——速度、惯性、接触点对得上吗",
        "改编可见吗——改动有据、说得清吗",
        "不是描摹吗——是新身体做出这件事吗",
    ],
    "galgame": [
        "分支有意义吗——不同选择通向不同处境吗",
        "角色声音一致吗——跨分支是同一个人吗",
        "节奏可读吗——文本量、停顿服务于阅读吗",
        "图文分工吗——画面给在场的、文字给不在此处的吗",
    ],
}

# ---- 已退出的产物：文档里出现即违约 -------------------------------------
BANNED_ARTIFACTS = (
    "g6-review.json",
    "g6-review-v2.json",
    "g6-review-v3.json",
    "g6-review-v4.json",
    "dance-score.json",
    "g6-skill-upgrade.json",
)


def required_inputs(route: str) -> dict[str, str]:
    """返回该业务的固定输入表；未知业务直接报错，不许静默兜底。"""
    if route not in ROUTE_INPUTS:
        raise KeyError(f"未知业务路线：{route}")
    return dict(ROUTE_INPUTS[route])


def director_stand(route: str) -> str:
    """返回该业务的导演台标题；未知业务直接报错。"""
    if route not in DIRECTOR_STAND_TITLES:
        raise KeyError(f"未知业务路线：{route}")
    return DIRECTOR_STAND_TITLES[route]


def inline_json(route: str) -> tuple[str, ...]:
    """该业务除了提示词，还要内嵌哪些 JSON（目前只有舞蹈要 cuts_manifest）。"""
    if route not in ROUTE_INPUTS:
        raise KeyError(f"未知业务路线：{route}")
    return tuple(ROUTE_INLINE_JSON.get(route, ()))



def questions(route: str) -> list[str]:
    if route not in REVIEW_QUESTIONS:
        raise KeyError(f"未知业务路线：{route}")
    return list(REVIEW_QUESTIONS[route])

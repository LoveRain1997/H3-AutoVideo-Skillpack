# -*- coding: utf-8 -*-
"""艺术审核的输入输出契约（重做版）。

一个文件一个职责；一类事实只有一个文件说了算；四条业务共用同一个回执名。
名字写死在这里，测试、文档、干跑脚本都从这里取；要改名，先改这里与测试。
"""

from pathlib import Path

import json

# ---- 三种角色，三件事分开 -------------------------------------------------
ROLES = {
    "director": "写：编舞、分镜、提示词；按清单改。不给自己的作品下结论。",
    "reviewer": "判：一次审完整设计与提示词，判断艺术性、合理性、一致性、可执行性；给证据和修复方向，不改提示词、不重复机械检查、不算分。",
    "script": "验：结构、引用、时间、来源、切点。不说好不好看。",
}

# ---- 四条业务共用的固定名字 ---------------------------------------------
REVIEW_PROMPT = "review-prompt.md"                 # 项目根：艺术评审投喂说明
REVIEW_OUTPUT = "task/art-review.md"               # 艺术评审回执（四业务同名）
REVIEW_REQUEST = "task/review-request.md"          # 艺术评审投喂包（生成器写，Art review AI 读）
PROMPT_REVIEW_REQUEST = "task/prompt-review-request.md"  # 提示词语义审核投喂包（生成器/审核器写，语义审核 AI 读；与艺术评审分离）
PROMPT_AUDIT_OUTPUT = "task/prompt-audit.md"       # G1/G2/G3 语义审核回执（审核 AI 写，合同只验结构/哈希）
# 经验上收不另立文件：写进 art-review.md 末节「经验上收」，一份回执说完所有事。

# ---- 投喂：导演台 + 提示词 + 判断该业务艺术质量所必需的依据 ---------------
# 提示词是评审对象，不是评审者唯一的信息来源。看不到设计意图的评审只能检查
# 文字表面有没有写动作、机位和情绪，无法判断艺术选择是否成立。
COMMON_STAND_TITLE = "## 共通合理性审核台"
DIRECTOR_STAND = "director-stand.md"                # 仓库 core/quality/ 下

# ---- 原文事实账本：位置项目自定，定位只认一个引用 ------------------------
# 账本物理位置允许自定（用共享 Core 的项目是 task/common/canon.json，不用共享 Core 的
# 项目放在项目内任意合法路径），但**定位只认 story-master.json 的 source.canon_ledger**。
# 消费者不许硬编码账本路径；指向的文件缺失时不许回退到别的账本——静默回退会让评审拿到
# 旧账本而导演已经换了新账本，这比直接报错更危险。
STORY_MASTER = "task/galgame/story-master.json"
CANON_FROM_STORY_MASTER = "@story-master:source.canon_ledger"
CREATIVE_PROJECT = "task/creative_project.json"
CANON_SCHEMA_VERSION = "canon/v1"

ROUTE_INPUTS = {
    "dance": {
        "prompts": "prompts/seg{index:02d}.md",     # 评审对象
        "art_direction": "task/art-direction.json", # 导演构思
        "composition": "task/dance-composition.json",
        "storyboard": "task/storyboard.json",
        "reference_map": "task/reference-map.json",  # 参考权责：哪张图管身份/世界/动作起点
        "cuts_manifest": "task/cuts_manifest.json", # 段界与节拍
        "music_analysis": "task/music-analysis.json",
    },
    "drama": {
        "prompts": "prompts/job{index:02d}.md",
        "director_plan": "task/drama/drama-plan.json",
        "episode_master": "task/episode-master.md",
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
        "canon": CANON_FROM_STORY_MASTER,            # 由 story-master 的 source.canon_ledger 定位，不硬编码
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
        "导演命题成立吗——观众能感受到完整的视觉主题吗，开场、中段、高潮、收束之间有真实变化吗",
        "动作发展成立吗——完整舞句的发力、支撑、峰值和回收是否真实展开，还是走位、反复复位替代编舞？",
        "镜头语言成立吗——景别、视角、构图、焦点有清晰安排吗，每个镜头都答得出为什么此刻要看这个吗",
        "镜头组合成立吗——切点保留音乐动作相位吗，摄影相对运动是否压平舞动？有意静止和快切仍合法",
        "仅授权特效：来源、形态、轨迹、衰减和曝光/遮挡是否明确？高风险测试是否真的执行，未验证是否如实记录？",
        "空间与转场成立吗——人物、摄影机、前景背景的关系有意义吗，段内揭示与段间身体状态、画面方向接得住吗",
        "与音乐同拍吗——峰值、停顿、收放落在拍点与乐句上吗，视觉变化回应音乐结构而不是机械逐拍切割吗",
        "节奏导演成立吗——动作密度、身体部位分工、突然停顿/反弹、反拍和方向切换是否把音乐重音变成可读的身体事件，而不是匀速连续、堆形容词或用镜头运动冒充动作？",
        "参考采信合规吗——有参考视频时，是否只采纳 director_intent.reference_inputs 授权的维度，把参考当证据而非模板，且没有自动改变人物/服装/场景权威？",
        "有记忆点吗——看完这支 MV，观众能记住几个真正有力量的画面吗",
    ],
    "drama": [
        "意图读得出来吗——观众要知道的那件事，画面给了吗",
        "关系与权力写出来了吗——站位、视线、距离说清谁强谁弱吗",
        "节奏对吗——每个 beat 都有可见落点吗",
        "表演可信吗——反应、沉默与发声时机是否符合人物知情和行动动机",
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


class ReviewInputError(Exception):
    """输入定位失败。消息本身就是要给用户看的原因，调用方不得吞掉或替换成默认值。"""


def project_rel_path(project: Path, value: object, where: str) -> Path:
    """把项目内相对路径解析成绝对路径。

    只接受相对项目根的路径：绝对路径与 `..` 越界一律拒绝，防止账本被指到项目外，
    也防止两个项目互相读到对方的账本。
    """
    if not isinstance(value, str) or not value.strip():
        raise ReviewInputError(f"{where} 必须是非空的项目内相对路径")
    raw = value.strip()
    rel = Path(raw)
    if rel.is_absolute() or (rel.drive and rel.drive != ""):
        raise ReviewInputError(f"{where} 不接受绝对路径：{raw}")
    if ".." in rel.parts:
        raise ReviewInputError(f"{where} 不允许越界（含 ..）：{raw}")
    resolved = (project / rel).resolve()
    if resolved != project.resolve() and project.resolve() not in resolved.parents:
        raise ReviewInputError(f"{where} 指到项目外：{raw}")
    return resolved


def canon_ledger_path(project: Path) -> Path:
    """galgame 原文账本的唯一权威：story-master.json 的 source.canon_ledger。

    找不到引用、引用不是合法项目内路径、或指向的文件不存在，都直接报错；
    绝不回退到任务常见的默认位置——那会让评审读到一份导演已经不再使用的旧账本。
    """
    master_file = project / STORY_MASTER
    if not master_file.is_file():
        raise ReviewInputError(f"缺 {STORY_MASTER}，无法定位原文账本")
    try:
        master = json.loads(master_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise ReviewInputError(f"{STORY_MASTER} 读不出：{exc}") from exc
    if not isinstance(master, dict):
        raise ReviewInputError(f"{STORY_MASTER} 不是对象")
    source = master.get("source") or {}
    ledger = project_rel_path(project, source.get("canon_ledger"), f"{STORY_MASTER} source.canon_ledger")
    if not ledger.is_file():
        raise ReviewInputError(f"source.canon_ledger 指向的账本不存在：{source.get('canon_ledger')}")
    return ledger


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
    return [*REVIEW_QUESTIONS[route],
            "合理性与一致性——是否符合用户授权、原始参考权威、剧情状态及段落/分支因果？",
            "方案与可执行性——首帧、状态图、模型和真实参考能力选择是否适当；哪些证据未验证？"]

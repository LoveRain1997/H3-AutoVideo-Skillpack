"""故事开发合同：一句话创意先成立故事，不提前进入镜头/引擎。"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def test_story_development_files_exist():
    for name in (
        "skills/story-developer/SKILL.md",
        "references/creator-interview-protocol.md",
        "references/narrative/README.md",
        "references/narrative/story-architecture.md",
        "references/narrative/novel-writing.md",
        "references/narrative/novel-project-state.md",
        "references/narrative/screenplay-writing.md",
        "references/narrative/screenplay-delivery.md",
        "references/narrative/visual-novel-writing.md",
    ):
        assert (REPO / name).is_file(), name


def test_router_treats_story_as_pre_route_not_mode():
    text = read("skills/intent-router/SKILL.md")
    assert "故事开发预路由（先于 mode）" in text
    assert "`story_seed` 是预路由状态，不是 `project.json.mode`" in text
    assert "story-developer" in text
    assert "不写 `project.json`" in text
    assert "不列 Job" in text
    assert "不判引擎" in text


def test_router_keeps_story_out_of_project_mode_enum():
    schema = json.loads(read("schemas/creative-context-v2.schema.json"))
    routes = schema["properties"]["task"]["properties"]["route"]["enum"]
    assert routes == ["dance", "drama", "motion_transfer", "galgame"]


def test_entry_has_story_branch_before_execution_routes():
    text = read("AGENT_START_HERE.md")
    assert "story_seed" in text
    assert "story-developer" in text
    assert "只有一句话创意" in text
    assert "故事成立且用户明确要做视频/Galgame 后" in text


def test_user_guide_has_one_question_story_intake():
    text = read("USER_INPUT_GUIDE.md")
    assert "## 0.3 故事开发与原创写作入口（先于 mode）" in text
    assert "2–3 个差异明确的发展方向" in text
    assert "只问一个最影响方向的决策" in text
    assert "不先问技术参数" in text


def test_protocol_separates_fact_inference_proposal_and_authorization():
    text = read("references/creator-interview-protocol.md")
    for phrase in (
        "一次只追问最重要的一个决策",
        "用户明确事实、素材观察、AI 推断、创作提案、未知项",
        "没有授权时，不擅自改变原作人物关系、关键事件、动机、结局或人物命运",
        "创作确认不等于授权生图、出视频、下载模型或启动引擎",
    ):
        assert phrase in text


def test_protocol_offers_directions_before_questionnaire():
    text = read("references/creator-interview-protocol.md")
    assert "先给方向，再问选择" in text
    assert "2–3 个差异明确的方向" in text
    assert "不把小说、短剧、Galgame 统一成一种问法" in text
    assert "AI 先提出有依据的创作可能性" in text


def test_story_skill_keeps_director_and_engine_out():
    text = read("skills/story-developer/SKILL.md")
    for phrase in (
        "不写 `prompts/jobNN.md`",
        "不探测 ComfyUI",
        "不生成图片、视频、音频",
        "不建第二套权威",
        "故事开发不是第四条视频路线",
    ):
        assert phrase in text
    assert "先故事，后媒介" in text
    assert "创作确认 ≠ 生成授权" in text


def test_story_skill_routes_to_all_three_downstreams():
    text = read("skills/story-developer/SKILL.md")
    for skill in ("novel-to-assets", "drama-director", "galgame-director"):
        assert skill in text
    assert "story-developer 不另造第二份" in text


def test_narrative_refs_do_not_copy_fixed_wordcount_or_hook_law():
    novel = read("references/narrative/novel-writing.md")
    assert "不强制 3000 字" in novel
    assert "不强制每章结尾钩子" in novel
    assert "每章必须有冲突" not in novel

    architecture = read("references/narrative/story-architecture.md")
    assert "Want" in architecture and "Need" in architecture
    assert "因果句" in architecture
    assert "开放结局" in architecture


def test_screenplay_stage_stops_before_directing():
    text = read("references/narrative/screenplay-writing.md")
    assert "单窗上限是执行约束" in text
    assert "不是剧本创作单位" in text
    assert "windowed_long_video" in text
    assert "Scene / Shot / Job" in text
    assert "不提前写镜头、Job 或 H3 提示词" in text


def test_visual_novel_keeps_choice_consequence_and_single_route_authority():
    text = read("references/narrative/visual-novel-writing.md")
    assert "分支可达 ≠ 选择有意义" in text
    assert "不默认好感度系统" in text
    assert "不另造第二份路线权威" in text
    assert "story-master.json" in text


def test_downstream_skills_declare_upstream_boundary():
    assert "先走 `skills/story-developer/SKILL.md`" in read("skills/novel-to-assets/SKILL.md")
    assert "先走 `skills/story-developer/SKILL.md`" in read("skills/drama-director/SKILL.md")
    assert "先走 `skills/story-developer/SKILL.md`" in read("skills/galgame-director/SKILL.md")
    assert "先走 `skills/story-developer/SKILL.md`" in read("GALGAME_MODE.md")


def test_drama_director_does_not_rewrite_complete_screenplay():
    text = read("skills/drama-director/SKILL.md")
    for phrase in (
        "接收完整剧本时先复述并继承",
        "导演不重新编剧",
        "退回 `story-developer`",
        "不在导演层静默改人物、事件、对白或结局",
    ):
        assert phrase in text


def test_whole_work_first_places_story_upstream_not_fifth_route():
    text = read("core/quality/whole-work-first.md")
    assert "故事开发是这四条路线的上游，不是第五条执行路线" in text
    assert "故事开发（上游，非执行路线）" in text


def test_orchestrator_does_not_make_story_a_primary_domain():
    text = read("skills/creative-orchestrator/SKILL.md")
    assert "故事开发不是 `primary_domain`" in text
    assert "先判断故事是否成立" in text


def test_story_behavior_case_set_is_complete():
    text = read("references/narrative/story-regression-cases.md")
    for i in range(1, 20):
        assert f"## STORY-{i:02d}" in text
    assert "不是模型测试脚本" in text
    assert "不进入 `h3av` 门禁" in text
    assert "未运行时只能记 `NOT_RUN`" in text


def test_screenplay_delivery_requires_real_script_body_and_honest_level():
    text = read("references/narrative/screenplay-delivery.md")
    for phrase in (
        "作品定位",
        "一句话故事",
        "故事梗概",
        "主要人物",
        "剧集结构",
        "分场剧本正文",
        "整体情绪曲线",
        "结尾",
        "改编事实与新增提案",
        "不能拿大纲冒充成稿",
        "交付级别必须诚实",
    ):
        assert phrase in text
    assert "单集短篇" in text and "多集连续剧" in text
    assert "不是 H3 单 Job 的单窗上限" in text
    assert "windowed_long_video" in text


def test_single_and_multi_episode_are_split_before_writing():
    skill = read("skills/story-developer/SKILL.md")
    assert "单集短篇 / 多集连续剧 / 系列单元剧" in skill
    assert "全剧主线、人物弧、单集事件、集尾期待" in skill
    assert "不能用大纲、梗概、“省略”或分镜表冒充完整剧本" in skill

    protocol = read("references/creator-interview-protocol.md")
    assert "先定作品形态" in protocol
    assert "交付级别必须诚实" in protocol


def test_novel_state_absorbs_chapter_state_without_new_schema():
    text = read("references/narrative/novel-project-state.md")
    for phrase in (
        "05-state.md",
        "06-summaries.md",
        "谁知道什么、谁不知道、谁误以为什么",
        "上一章结尾原文最后 500–800 字",
        "正文不存在",
        "不是 JSON Schema",
        "不进入 `h3av` 门禁",
        "不强制每章 3000 字",
    ):
        assert phrase in text
    assert "章节完成门槛" in text


def test_story_skill_does_not_allow_outline_as_finished_script():
    text = read("skills/story-developer/SKILL.md")
    assert "不能用大纲、梗概、“省略”或分镜表冒充完整剧本" in text
    assert "交付级别" in text
    assert "novel-project-state.md" in text
    assert "screenplay-delivery.md" in text


def test_story_feature_is_not_a_hidden_project_gate():
    text = read("skills/story-developer/SKILL.md")
    assert "不创建 `task/creative_context.json` 的空壳" in text
    assert "不生成 `route-units` 任务" in text
    assert "不存在故事 Schema" in text
    assert "python scripts/h3av.py check" not in text


def test_auto_authorization_does_not_skip_story_development():
    entry = read("AGENT_START_HERE.md")
    assert "流程完整性与执行授权是两件事" in entry
    assert "全自动的含义是 AI 把完整流程跑完，不是 AI 自行删除流程" in entry
    assert "用户要求全自动 / 无人值守 / 不要打断 / 直接做完" in entry

    router = read("skills/intent-router/SKILL.md")
    assert "授权与阶段正交" in router
    assert "规则 A" in router and "规则 B" in router
    assert "规则 C" in router and "规则 D" in router
    assert "200 张角色图" in router
    assert "不触发 `novel-to-assets`" in router
    assert "不触发 `video-reverse`" in router


def test_unattended_story_mode_self_answers_and_marks_unconfirmed():
    skill = read("skills/story-developer/SKILL.md")
    for phrase in (
        "无人值守决策模式",
        "2–3 个有实质差异的方向",
        "自己回答",
        "decision_mode: unattended",
        "user_confirmation: not_obtained",
        "不得把 AI 的选择、假设或取舍写成“用户已确认”",
    ):
        assert phrase in skill

    protocol = read("references/creator-interview-protocol.md")
    assert "## 3.1 无人值守决策模式（全自动授权）" in protocol
    assert "只改变“是否等待回答”，不改变“哪些阶段必须执行”" in protocol
    assert "不得伪造用户确认" in protocol


def test_story_package_records_route_and_handoff_artifacts():
    skill = read("skills/story-developer/SKILL.md")
    for name in (
        "00-package.md",
        "relationships.md",
        "information.md",
    ):
        assert name in skill
    assert "## 路由记录" in skill
    assert "## 决策状态" in skill
    assert "交棒必须带 `story/00-package.md`" in skill


def test_drama_director_requires_story_package_before_directing():
    text = read("skills/drama-director/SKILL.md")
    assert "导演前检查（强制，规则 C）" in text
    assert "`story/00-package.md`（或用户提供的完整剧本/故事包）" in text
    assert "退回 `story-developer`" in text
    assert "不得自行补写完整故事后继续出片" in text


def test_whole_work_first_separates_stage_from_authorization_and_records_route():
    text = read("core/quality/whole-work-first.md")
    assert "阶段必要性与交互授权正交" in text
    assert "流程执行记录（规则 D）" in text
    assert "最终文件存在，不等于对应阶段真的执行过" in text
    assert "task/common/decisions.jsonl" in text

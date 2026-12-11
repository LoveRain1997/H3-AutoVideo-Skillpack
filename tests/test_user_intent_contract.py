"""入口文档不能把技术实现推回用户。"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def test_product_principle_is_in_the_entry():
    text = read("AGENT_START_HERE.md")
    assert "用户表达创作目标，AI 承担技术实现" in text
    assert "不得把技术实现问题推回用户" in text


def test_old_cf_no_video_slot_claim_is_gone():
    text = read("AGENT_START_HERE.md")
    assert "CF 无视频引导槽" not in text
    assert "ref_videos.ref_video_0" in text


def test_engine_is_not_offered_as_a_user_question():
    text = read("AGENT_START_HERE.md") + read("FIXED_PIPELINE.md")
    assert "任务能力匹配优先于引擎偏好" in text
    assert "列出两种准备成本让用户选" not in text
    assert "默认 ComfyUI" not in text
    router = read("skills/intent-router/SKILL.md")
    assert "进入可执行 H3 导演设计之前" in router
    assert "仅视频意图且要实际出片时" not in router
    assert "在写导演设计、拆 Shot、排 Job 之前完成引擎确认与能力读取" in router


def test_user_guide_does_not_send_user_to_build_a_workflow():
    text = read("USER_INPUT_GUIDE.md")
    assert "先在 ComfyUI 里搭好并导出 API 再回来" not in text
    assert "AI 直接使用随包工作流底料" in text


def test_intent_semantics_keep_action_and_camera_separate():
    text = read("references/user-intent-to-director.md")
    for phrase in ("动作不断 ≠ 镜头不能切", "镜头不断 ≠ 动作必须保持同一状态",
                   "有视频输入 ≠ 都是同一种能力"):
        assert phrase in text
    assert "AddGuide" in text  # 只作为内部规则出现，不进入用户问题

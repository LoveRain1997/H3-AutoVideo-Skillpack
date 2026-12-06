# -*- coding: utf-8 -*-
"""First-invoke flow: environment gate must hand off to intent guidance."""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class TestFirstInvokeFlow(unittest.TestCase):
    def test_skill_env_gate_hands_off_to_intent_guidance(self):
        t = (REPO / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("环境检查完成 ≠ 创作任务已明确", t)
        self.assertIn("skills/intent-router/SKILL.md §意图引导", t)
        self.assertIn("用户意图引导", t)
        self.assertIn("工作流路由", t)

    def test_intent_router_has_guidance_section(self):
        t = (REPO / "skills/intent-router/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## 意图引导", t)
        for mode in ("舞蹈 MV", "短剧", "动作迁移", "Galgame"):
            self.assertIn(mode, t)
        self.assertIn("只问当前真正缺的关键项", t)
        self.assertNotIn("| 信号冲突或全无 | **停下问用户** |", t)

    def test_agent_entry_declares_full_flow(self):
        t = (REPO / "AGENT_START_HERE.md").read_text(encoding="utf-8")
        for step in ("环境门检查", "根 Skill 加载", "用户意图引导", "需求分析",
                     "必要信息补齐", "工作流路由", "素材确认", "执行"):
            self.assertIn(step, t)


if __name__ == "__main__":
    unittest.main()

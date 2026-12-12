from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[1]


class RunnerIntentRecoveryTests(unittest.TestCase):
    def test_intent_state_reenters_full_render_submit_path(self):
        """旧 intent 不能只写日志就继续等：pid 未绑定会 UnboundLocalError。

        真实故障：工程上次停在 intent，Runner 打印“自动重试”后直接进入
        client.wait(pid)，崩在 run_one。修复必须清空 e，让下面的 else
        重新 render + submit。
        """
        src = (REPO / "runner" / "run_all.py").read_text(encoding="utf-8")
        anchor = '上次留在 intent（无 prompt_id），判定未成功提交，自动重试'
        idx = src.index(anchor)
        tail = src[idx:idx + 240]
        self.assertIn("e = None", tail)


if __name__ == "__main__":
    unittest.main()

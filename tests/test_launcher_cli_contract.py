from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_launcher_uses_canonical_segments_flag():
    """菜单选“只跑指定段”时必须发 --segments，不能再发歧义的 --only。"""
    launcher = (ROOT / "templates" / "start_gen.ps1").read_text(encoding="utf-8")
    assert "Test-Flag $args '--segments'" in launcher
    assert "@('--segments', $seg)" in launcher
    assert "@('--only', $seg)" not in launcher


def test_runner_contract_is_exact_and_keeps_legacy_alias():
    """Runner 关闭 argparse 前缀缩写；旧 --only 只作为显式兼容别名。"""
    runner = (ROOT / "runner" / "run_all.py").read_text(encoding="utf-8")
    assert "allow_abbrev=False" in runner
    assert '"--segments", "--only"' in runner

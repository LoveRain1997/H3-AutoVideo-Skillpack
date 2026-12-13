# -*- coding: utf-8 -*-
"""check 的下一步必须自解释：没工程、没声明路线、真工程，三种输入三种结论。

之前这三种输入都回 NOT_RUN / RESOLVE_DEPENDENCIES，冷启动的 agent 只能靠猜。
这些用例守的是外部行为：stdout JSON 的 status / next_action / hints，不看内部函数。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"


def h3av(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", str(H3AV), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(REPO))


def check(project: Path) -> dict:
    r = h3av("check", "--project", str(project), "--json")
    assert r.stdout.strip(), f"check 没有输出：{r.stderr}"
    return json.loads(r.stdout)


def test_empty_dir_asks_for_a_project(tmp_path: Path):
    """空目录：先建工程，不是去装依赖。"""
    doc = check(tmp_path)
    assert doc["status"] == "NOT_RUN"
    assert doc["next_action"] == "CREATE_PROJECT"
    assert doc["route"] is None
    joined = "\n".join(doc.get("hints") or [])
    assert "project_cli.py project create" in joined
    assert str(tmp_path) in joined


def test_skeleton_without_route_asks_for_a_route(tmp_path: Path):
    """有工程骨架但没声明路线：结论要和"缺依赖"区分开，且提示机器可读。"""
    (tmp_path / "task").mkdir()
    doc = check(tmp_path)
    assert doc["status"] == "NOT_RUN"
    assert doc["next_action"] == "RESOLVE_DEPENDENCIES"
    assert doc.get("hints"), "缺少路线时必须给 hints，否则 agent 只能猜"
    assert any("路线" in h for h in doc["hints"])


def test_real_project_keeps_artifact_verdicts(tmp_path: Path):
    """真工程：既有判定链不变——仍然按缺产物逐条报 E_ARTIFACT_MISSING。"""
    (tmp_path / "project.json").write_text(json.dumps({
        "name": "gate_next_action_case", "engine": "comfyui", "mode": "drama",
    }, ensure_ascii=False), encoding="utf-8")
    doc = check(tmp_path)
    assert doc["route"] == "drama"
    assert doc["stage"] == "design"
    assert doc["status"] == "BLOCKED"
    assert doc["next_action"] == "REPAIR_AND_RERUN"
    codes = [i["code"] for i in doc["issues"]]
    assert "E_ARTIFACT_MISSING" in codes
    assert "E_GATE_DEPS_MISSING" not in codes

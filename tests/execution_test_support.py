# -*- coding: utf-8 -*-
"""Execution Efficiency Refactor (Batches A–F) regression tests.

Covers: reading execution card/resume, route-scoped contract identity,
structured errors, contract describe/scaffold/validate, local checks/time code,
deterministic compilation, audit shell/coverage sync, audio facts, metrics,
and optional parallel scheduling.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import artifact_compiler as ac  # noqa: E402
import contract_service as cs  # noqa: E402
import local_check as lc  # noqa: E402
import reading_receipt as rr  # noqa: E402
import review_coverage as rc  # noqa: E402
import run_metrics as rm  # noqa: E402
import scheduler  # noqa: E402
import timeunits as tu  # noqa: E402
from h3_rules import prompt_contract, syntax  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def scaffold_dance_project(root: Path):
    """Schema-valid dance composition/storyboard based on the shipped templates."""
    comp = json.loads((REPO / "dance-quality-system/templates/composition.template.json").read_text(encoding="utf-8"))
    sb = json.loads((REPO / "dance-quality-system/templates/storyboard.template.json").read_text(encoding="utf-8"))
    seg1 = comp["segments"][0]
    seg2 = copy.deepcopy(seg1)
    seg2["id"] = "SEG02"
    seg2["motions"][0]["id"] = "M02"
    comp["segments"].append(seg2)
    sseg1 = sb["segments"][0]
    sseg2 = copy.deepcopy(sseg1)
    sseg2["id"] = "SEG02"
    sseg2["shots"][0]["id"] = "SEG02-SH01"
    sseg2["shots"][0]["motion_refs"] = ["M02"]
    sb["segments"].append(sseg2)
    write_json(root / "task/dance-composition.json", comp)
    write_json(root / "task/storyboard.json", sb)
    write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
    return comp, sb

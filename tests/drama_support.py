"""Fixture builders for drama-director-plan/v1 tests and evals."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sample_plan(**overrides) -> dict:
    """A minimal-but-valid v1 plan: 1 scene, 2 shots, 2 jobs, 1 dialogue line,
    locked camera (no forced movement), overlapping performance/dialogue tracks."""
    plan = {
        "schema_version": "drama-director-plan/v1",
        "plan_id": "DRP-TEST-001",
        "project_id": "PRJ-TEST-001",
        "plan_version": 1,
        "status": "draft",
        "source_refs": [],
        "contract_ref": "task/common/user-contract.json",
        "canon_ref": "task/common/canon.json",
        "reference_registry_ref": "task/common/reference-registry.json",
        "asset_registry_ref": "task/common/asset-registry.json",
        "directorial_thesis": {
            "audience_experience": "观众先感到CHAR-A反应异常，再获得解释异常的证据",
            "dramatic_focus": "CHAR-A试图掩盖文件已被替换的事实",
            "visual_principle": "同框关系与焦点转移管理信息揭示",
            "spine": "CHAR-A要保住替换文件的秘密，CHAR-B要看见原件",
            "type_contract": "给手机竖屏观众看的一部密闭空间悬疑短剧；承诺信息差与关系逆转，不靠动作场面",
            "point_of_view": "objective",
            "form": "closed",
            "fulcrum": [{"scene_id": "SC01", "why": "文件被推到桌面中央，双方都无法再假装没看见"}],
        },
        "story_model": {
            "central_conflict": "CHAR-B 要打开文件，CHAR-A 要阻止",
            "causal_chain": [
                {"event_id": "EV-01", "cause": "文件出现在桌面", "action": "CHAR-A 按住文件",
                 "consequence": "CHAR-B 察觉异常", "evidence_refs": []}
            ],
            "character_states": [
                {"character_id": "CHAR-A", "goal": "阻止文件被打开",
                 "need_or_fear": "怕替换之事败露", "tactic": "先用轻松语气转移注意",
                 "knowledge": {"knows": ["文件被替换"], "believes": [], "hides": ["替换经过"], "unknown": []}},
                {"character_id": "CHAR-B", "goal": "查看文件内容",
                 "need_or_fear": "怕被搪塞", "tactic": "持续向前推文件",
                 "knowledge": {"knows": [], "believes": ["文件是原件"], "hides": [], "unknown": ["已被替换"]}},
            ],
        },
        "scenes": [{
            "scene_id": "SC01",
            "source_segment_refs": [],
            "location_asset_id": None,
            "dramatic_change": "CHAR-B 确认 CHAR-A 在隐瞒文件内容",
            "starting_state": {}, "ending_state": {},
            "art_direction": {
                "lighting": "hard desk lamp from frame right, high ratio, window as weak fill",
                "color": "cool grey walls against warm lamp pool on the table",
                "depth": "medium depth: both figures readable, background office softens",
                "texture": "matte paper, wet window reflection, fine low grain",
                "mood": "late-night office, air still, narrow gap between the two men",
            },
            "audience_state": {
                "knows": ["两人争夺同一份文件"],
                "suspects": ["CHAR-A 不希望文件被打开"],
                "does_not_know": ["文件内容"],
                "attention_target": "CHAR-A 按住文件的手",
                "reveal_plan": [{"information_id": "INFO-01", "planned_reveal": "SC01-SH02",
                                  "must_not_reveal_before": "SC01-SH02"}],
            },
            "beats": [
                {"beat_id": "SC01-BEAT-01", "time_hint": {"start": 0.0, "end": 3.8},
                 "stimulus": "CHAR-B 把文件推到桌面中央",
                 "character_intentions": [{"character_id": "CHAR-A", "intention": "阻止对方打开文件"}],
                 "tactics": [{"character_id": "CHAR-A", "tactic": "先用轻松语气转移注意力"}],
                 "visible_actions": [{"character_id": "CHAR-A", "action": "手指按住文件边缘，视线短暂落在对方手上"}],
                 "dialogue_refs": ["LINE-001"],
                 "opponent_responses": [{"character_id": "CHAR-B", "response": "没有收回文件，继续向前推"}],
                 "audience_information": {"revealed": ["CHAR-A 不希望文件被打开"], "withheld": ["文件内容"], "misdirection": []},
                 "state_change": {"character": "CHAR-A 的策略从转移话题转为直接阻止",
                                   "relationship": "CHAR-B 察觉到异常", "power": "CHAR-B 暂时取得主动"},
                 "evidence_refs": [], "confidence": "high"},
            ],
            "blocking": {
                "space_id": "LOC-01",
                "axis_definition": "CHAR-A 与 CHAR-B 的主要视线轴",
                "initial_positions": [
                    {"character_id": "CHAR-A", "zone": "桌子左侧", "orientation": "面向CHAR-B", "gaze_target": "CHAR-B",
                     "support": "椅面", "screen_layer": "midground"},
                    {"character_id": "CHAR-B", "zone": "门边", "orientation": "斜向桌面", "gaze_target": "文件",
                     "support": "双脚站立", "screen_layer": "background"},
                ],
                "movements": [
                    {"movement_id": "BLK-01", "character_id": "CHAR-B", "from": "门边", "to": "桌边",
                     "trigger_beat": "SC01-BEAT-01", "purpose": "把证据放到对方无法忽视的位置",
                     "path": "沿桌侧靠近，不绕过对方身后"},
                ],
                "prop_states": [],
            },
            "shots": [
                {"shot_id": "SC01-SH01",
                 "audience_purpose": "让观众同时观察CHAR-A的手和CHAR-B的反应",
                 "pov": {"type": "objective", "owner_character_id": None,
                          "reason": "观众需要比较双方反应"},
                 "subject_relationships": ["CHAR-A 与 CHAR-B 保持同一空间关系"],
                 "composition": {"shot_size": "medium_two_shot", "frame_subjects": ["CHAR-A", "CHAR-B"],
                                  "foreground": "文件边缘", "background": "沿用场景锚点",
                                  "visual_hierarchy": "先读手部动作，再读接收者面部"},
                 "camera_design": {"mode": "locked",
                                    "start_position": {"height": "胸口高度", "look_at": "两人和文件"},
                                    "locked_rationale": "固定机位让观众的注意力落在手部与文件的相对关系上，不受镜头运动干扰"},
                 "focus_design": {"start_target": "文件"},
                 "cut_in_reason": "接续前一场空间建立后出现关键动作",
                 "cut_out_reason": "对手反应完成，进入下一信息单元",
                 "duration_estimate": {"min": 3.2, "target": 4.0, "max": 5.3},
                 "reference_ids": [], "technique_refs": []},
                {"shot_id": "SC01-SH02",
                 "audience_purpose": "让观众读到CHAR-A失语的瞬间",
                 "pov": {"type": "objective", "owner_character_id": None, "reason": "保持客观观察"},
                 "subject_relationships": [],
                 "composition": {"shot_size": "close_up", "frame_subjects": ["CHAR-A"],
                                  "visual_hierarchy": "面部为主"},
                 "camera_design": {"mode": "locked",
                                    "start_position": {"height": "眼睛高度", "look_at": "CHAR-A"},
                                    "locked_rationale": "静默失语的瞬间，固定近景让停顿本身成为表达"},
                 "focus_design": {"start_target": "CHAR-A眼睛"},
                 "cut_in_reason": "关键揭示时刻",
                 "cut_out_reason": "场景结束",
                 "duration_estimate": {"min": 2.0, "target": 3.0, "max": 4.0},
                 "reference_ids": [], "technique_refs": []},
            ],
            "jobs": [
                {"job_id": "S01", "shot_id": "SC01-SH01", "duration_seconds": 12.4,
                 "scene_time_range": [0.0, 12.4], "beat_refs": ["SC01-BEAT-01"],
                 "h3_mode": "Ref2VA",
                 "timeline": {
                     "actor_events": [
                         {"event_id": "ACT-01", "start": 0.0, "end": 3.1, "character_id": "CHAR-B",
                          "action": "将文件推到桌面中央"},
                     ],
                     "performance_events": [
                         {"event_id": "PERF-01", "start": 1.4, "end": 4.0, "character_id": "CHAR-A",
                          "stimulus_ref": "ACT-01", "visible_behavior": "手指压住文件，眼睛先看手再抬向对方"},
                     ],
                     "dialogue_events": [
                         {"event_id": "DIA-01", "start": 2.0, "end": 4.8, "line_id": "LINE-001",
                          "character_id": "CHAR-A"},
                     ],
                     "reaction_events": [
                         {"event_id": "REA-01", "start": 4.1, "end": 5.2, "character_id": "CHAR-B",
                          "trigger_ref": "DIA-01", "behavior": "没有立刻回答，目光停在文件上"},
                     ],
                     "camera_events": [
                         {"event_id": "CAM-01", "mode": "locked", "start": 0.0, "end": 12.4,
                          "locked_rationale": "双人同框，观众自行在手部与面部之间分配注意力"},
                     ],
                     "composition_events": [
                         {"event_id": "CMP-01", "start": 0.0, "end": 12.4, "shot_size": "medium_two_shot",
                          "focus": "两人空间关系"},
                     ],
                 },
                 "handoff_in": {"prompt_anchor": "Opening: CHAR-A behind the table, CHAR-B at the doorway, file at centre.", "characters": [{"character_id": "CHAR-A", "position": "桌子左侧"}],
                                 "props": [], "camera": {}, "world": {}},
                 "handoff_out": {"prompt_anchor": "CHAR-A's hand on the file edge; CHAR-B leaning over the table.", "characters": [{"character_id": "CHAR-A", "position": "桌子左侧"},
                                                 {"character_id": "CHAR-B", "position": "桌边"}],
                                  "props": [], "camera": {"position": "双人中景", "movement": "已停止"},
                                  "world": {}},
                 "reference_ids": [],
                 "acceptance": ["对白完整", "机位保持固定", "文件未被替换"]},
                {"job_id": "S02", "shot_id": "SC01-SH02", "duration_seconds": 6.0,
                 "scene_time_range": [12.4, 18.4],
                 "h3_mode": "Ref2VA",
                 "timeline": {
                     "actor_events": [], "performance_events": [
                         {"event_id": "PERF-02", "start": 0.5, "end": 4.0, "character_id": "CHAR-A",
                          "visible_behavior": "失语，喉结动了一下，视线落回文件"},
                     ],
                     "dialogue_events": [], "reaction_events": [],
                     "camera_events": [
                         {"event_id": "CAM-02", "mode": "locked", "start": 0.0, "end": 6.0,
                          "locked_rationale": "静默瞬间固定近景"},
                     ],
                     "composition_events": [
                         {"event_id": "CMP-02", "start": 0.0, "end": 6.0, "shot_size": "close_up",
                          "focus": "CHAR-A反应"},
                     ],
                 },
                 "handoff_in": {"prompt_anchor": "CHAR-A's hand on the file edge; CHAR-B leaning over the table.", "characters": [{"character_id": "CHAR-A", "position": "桌子左侧"},
                                                {"character_id": "CHAR-B", "position": "桌边"}],
                                 "props": [], "camera": {"position": "双人中景", "movement": "已停止"},
                                 "world": {}},
                 "handoff_out": {"prompt_anchor": "CHAR-A silent, hand still on the file; camera locked on both faces.", "characters": [{"character_id": "CHAR-A", "position": "桌子左侧"}],
                                  "props": [], "camera": {"position": "CHAR-A近景", "movement": "已停止"},
                                  "world": {}},
                 "reference_ids": [],
                 "acceptance": ["静默不被配乐填充", "CHAR-A 失语可见"]},
            ],
        }],
        "dialogue_lines": [
            {"line_id": "LINE-001", "character_id": "CHAR-A", "text": "你从哪里拿到的？",
             "source_ref": "测试剧本 第3场"},
        ],
        "decision_refs": [], "review_refs": [], "input_hashes": {},
        "created_at": "2026-12-07T10:00:00+08:00",
        "updated_at": "2026-12-07T10:00:00+08:00",
    }
    for k, v in overrides.items():
        if k == "_scenes" :
            plan["scenes"] = v
        else:
            plan[k] = v
    return plan


def write_plan(root: Path, plan: dict) -> Path:
    d = root / "task" / "drama"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "drama-plan.json"
    p.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def write_contract(root: Path, constraints: list[dict] | None = None) -> Path:
    d = root / "task" / "common"
    d.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema_version": "user-contract/v1",
        "project_id": "PRJ-TEST-001",
        "goal": {"summary": "测试短剧", "deliverables": ["director_plan"]},
        "verbatim_requests": [],
        "constraints": constraints if constraints is not None else [
            {"id": "HC-01", "kind": "hard", "statement": "图1完整控制人物和场景",
             "scope": ["identity", "costume"], "applies_to": ["all_scenes"],
             "failure_condition": "生成结果改写图1背景"}],
        "creative_freedom": ["允许导演自主设计分镜和表演"],
        "adaptation_policy": "light",
        "approval_gates": [], "contract_version": 1,
    }
    p = d / "user-contract.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def contract_hash(root: Path) -> str:
    return hashlib.sha256((root / "task/common/user-contract.json").read_bytes()).hexdigest()


def sample_v3_plan() -> dict:
    """A minimal legacy director-plan/v3 for migration tests."""
    return {
        "schema": "director-plan/v3",
        "status": "approved",
        "mode": "drama",
        "knowledge_status": "complete",
        "rhythm_preference": "medium",
        "foreshadows": [],
        "source": {"kind": "novel", "path": "input/story.txt"},
        "duration_capability": {"max_seconds": 15},
        "budget": {"max_shots_per_scene": 3},
        "knowledge_decisions": [
            {"id": "KD-001", "decision": "使用过肩镜头", "source_rule": "DR-001", "level": "direct"}
        ],
        "identity_map": [{"character": "CHAR-A", "subject_id": "SUBJ-A"}],
        "review": [{"scene_id": "SC01", "verdict": "APPROVE", "evidence": "x"}],
        "scenes": [{
            "id": "SC01",
            "title": "天台戏",
            "segment_ids": ["SEG-01"],
            "budget_note": "2 shots",
            "grammar": "A",
            "beats": [
                {"id": "BEAT-1", "event": "CHAR-B 推文件", "conflict": "打开与阻止",
                 "trigger": "文件被推到桌面中央", "info_reveal": "CHAR-A 在隐瞒",
                 "emotional_turn": "转为直接阻止", "power_shift": "CHAR-B 主动",
                 "tactic": "转移话题", "subtext": "怕败露"}
            ],
            "blocking": {
                "positions": [{"character_id": "CHAR-A", "zone": "桌子左侧"}],
                "axis": "视线轴", "movements": []
            },
            "shots": [
                {"id": "SC01-SH01", "rhythm_role": "setup", "dramatic_motivation": "建立争夺",
                 "camera_motivation": "固定观察", "size": "medium_two_shot",
                 "position": "桌外侧", "camera_path": "", "cut_in_reason": "开场",
                 "cut_out_reason": "动作完成", "estimated_seconds": 4.0,
                 "rule_ids": ["DR-001"], "audience_purpose": "同时看手和反应",
                 "technique_refs": []},
            ],
            "jobs": [
                {"id": "S01", "shot_id": "SC01-SH01", "seconds": 12.0,
                 "shot_span": "single", "exception_reason": None,
                 "capacity": {"performance": 4.0, "action": 3.0, "dialogue": 3.0, "camera": 2.0},
                 "split_reason": None,
                 "lines": [{"id": "L1", "speaker": "CHAR-A", "language": "zh",
                             "text": "你从哪里拿到的？", "in": 2.0, "out": 4.0}],
                 "handoff_in": {"character_state": "CHAR-A 在桌边", "camera_state": "双人中景"},
                 "handoff_out": {"character_state": "CHAR-A 失语", "camera_state": "中景"},
                 "timeline": {
                     "clock": "job_local_seconds",
                     "actor_events": [{"id": "ACT-01", "start": 0.0, "end": 3.0,
                                        "character_id": "CHAR-B", "action": "推文件"}],
                     "performance_events": [],
                     "reaction_events": [],
                     "camera_events": [{"id": "CAM-01", "mode": "locked", "start": 0.0, "end": 12.0}],
                     "composition_events": []
                 }}
            ],
        }]
    }

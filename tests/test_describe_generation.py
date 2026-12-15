"""Generation-profile tests: read on-disk config only, never claim a verified render."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("describe_generation", REPO / "tools" / "describe_generation.py")
D = importlib.util.module_from_spec(spec)
sys.modules["describe_generation"] = D
spec.loader.exec_module(D)


def write(root, rel, obj):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def test_comfyui_models_from_reachable_loaders_only(tmp_path):
    graph = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.1.safetensors"}},
        "2": {"class_type": "LoraLoader", "inputs": {"lora_name": "dance.safetensors",
                                                     "strength_model": 0.8}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "vae.safetensors"}},
        "4": {"class_type": "SaveVideo", "inputs": {"video": ["5", 0]}},
        "5": {"class_type": "SomeNode", "inputs": {"model": ["1", 0], "lora": ["2", 0]}},
        "99": {"class_type": "UNETLoader", "inputs": {"unet_name": "orphan.safetensors"}},
    }
    write(tmp_path, "workflow.api.json", graph)
    write(tmp_path, "project.json", {"engine": "comfyui", "scenes": [{"seconds": 10}]})
    p = D.collect(tmp_path)
    names = [m["name"] for m in p["models"]]
    assert "wan2.1.safetensors" in names
    assert "orphan.safetensors" not in names  # unreachable node
    lora = next(m for m in p["models"] if m["role"] == "lora")
    assert lora["strength"] == 0.8
    assert lora["strength_source"] == "workflow"
    assert p["output"]["segments"] == 1
    assert p["output"]["seconds_per_segment"] == 10


def test_status_never_upgrades_presence_to_verified(tmp_path):
    write(tmp_path, "workflow.api.json", {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "present.safetensors"}},
        "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}},
    })
    write(tmp_path, "project.json", {"engine": "comfyui", "scenes": []})
    (tmp_path / "models" / "diffusion_models").mkdir(parents=True)
    (tmp_path / "models" / "diffusion_models" / "present.safetensors").write_bytes(b"x")
    p = D.collect(tmp_path)
    entry = next(m for m in p["models"] if m["role"] == "main_model")
    assert entry["status"] == "on_disk"
    assert p["environment"]["service_visible"] == "not_checked"
    assert p["environment"]["render_verified"] == "not_checked"


def test_tela_policy_is_read_from_execution_policy(tmp_path):
    write(tmp_path, "project.json", {"engine": "tela", "checkpoint": "tela-ckpt.nvfp4",
                                     "quant": "nvfp4", "scenes": []})
    write(tmp_path, "execution-policy.json", {
        "tela_transport": "cli", "tela_vram_budget": "16gb", "tela_text_quant": "int4",
        "tela_vram_detected": True})
    p = D.collect(tmp_path)
    assert p["engine"] == "tela"
    assert p["execution"]["channel"] == "cli"
    assert p["execution"]["vram_budget"] == "16gb"
    assert p["execution"]["text_quant"] == "int4"
    assert p["environment"]["vram_detected"] is True


def test_unknown_vram_is_not_presented_as_a_tier():
    profiles = json.loads((REPO / "templates" / "tela" / "profiles.json").read_text(encoding="utf-8"))
    rec = D.sys.modules["tela_env"] if "tela_env" in D.sys.modules else None
    # import the real recommender, not via describe_generation
    spec2 = importlib.util.spec_from_file_location("tela_env_mod", REPO / "tools" / "tela_env.py")
    t = importlib.util.module_from_spec(spec2)
    sys.modules["tela_env_mod"] = t
    spec2.loader.exec_module(t)
    out = t.recommend_vram(profiles, None)
    assert out["tier"] == "unknown"
    assert out["vram_detected"] is False
    assert "vram_budget" not in out  # no guessed budget


def test_cli_and_server_write_outputs(tmp_path):
    write(tmp_path, "project.json", {"engine": "comfyui", "scenes": []})
    rc = D.main([str(tmp_path)])
    assert rc == 0
    assert (tmp_path / "generation-profile.json").is_file()
    md = (tmp_path / "生成方案说明.md").read_text(encoding="utf-8")
    assert "配置指定" in md and "实测通过" in md


def test_four_segments_and_full_lora_usage_are_not_truncated(tmp_path, monkeypatch):
    scenes = [{"id": f"S{n:02d}", "seconds": 8,
               "ref_files": [f"reference/p{n}a.png", f"reference/p{n}b.png"],
               "audio_file": f"segments/audio/s{n:02d}.mp3",
               "video_ref": f"reference/motion_{n:02d}.mp4"} for n in range(1, 5)]
    write(tmp_path, "project.json", {"engine": "comfyui", "scenes": scenes})
    write(tmp_path, "workflow.api.json", {
        "1": {"class_type": "LoraLoader", "inputs": {"lora_name": "long.safetensors",
                                                     "strength_model": 0.7}},
        "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}},
    })
    long_usage = "用途说明" * 200
    monkeypatch.setattr(D, "lora_usage", lambda name: long_usage)
    p = D.collect(tmp_path)
    assert p["output"]["segments"] == 4
    assert p["output"]["segment_ids"] == ["S01", "S02", "S03", "S04"]
    assert len(p["inputs"]["reference_images"]) == 4
    assert len(p["inputs"]["audio_files"]) == 4
    assert len(p["inputs"]["guide_videos"]) == 4
    assert len(p["models"][0]["usage"]) == len(long_usage)
    md = D.markdown(p)
    assert "reference/p4a.png" in md and "segments/audio/s04.mp3" in md
    assert "motion_04.mp4" in md


def test_segment_workflows_and_output_sources(tmp_path):
    write(tmp_path, "project.json", {"engine": "tela"})
    write(tmp_path, "project.tela.json", {
        "engine": "tela", "video_workflow": "main.json",
        "output": {"megapixels": 1.2, "sources": {"megapixels": "project"}},
        "scenes": [{"id": "S01", "seconds": 5},
                   {"id": "S02", "seconds": 7, "video_workflow": "alt.json"}]})
    write(tmp_path, "alt.json", {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "selected.safetensors"}},
        "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}}})
    report = D.collect(tmp_path)
    ex = report["execution"]
    assert ex["config"] == "project.tela.json"
    assert [j["workflow"] for j in ex["jobs"]] == ["main.json", "alt.json"]
    assert ex["settings"]["megapixels"] == {"value": 1.2, "source": "project"}
    assert report["output"]["seconds_per_segment"] is None
    assert report["models"][0]["workflow"] == "alt.json"
    assert "--segments" in D.markdown(report)


def test_preview_resolves_runner_flags_without_writes(tmp_path):
    project = {"engine": "tela", "output": {"megapixels": 1.0},
               "runtime": {"rest": {"every": 2, "minutes": 3}},
               "scenes": [{"id": "S01"}, {"id": "S02", "seconds": 9}]}
    path = write(tmp_path, "project.json", project)
    flags = ["--segments=S02", "--megapixels", "1.5", "--no-rest", "--upscale", "relayvsr"]
    profile = D.collect(tmp_path, run_args=flags)
    ex = profile["execution"]
    assert profile["output"]["segment_ids"] == ["S02"]
    assert ex["settings"]["megapixels"] == {"value": 1.5, "source": "cli"}
    assert ex["runtime"]["rest"]["every"] == 0
    assert ex["runtime_sources"]["rest_every"] == "cli"
    assert ex["upscale"]["route"] == "relayvsr"
    assert list(tmp_path.iterdir()) == [path]
    assert json.loads(path.read_text(encoding="utf8")) == project


def test_preview_invalid_segment_does_not_create_logs(tmp_path):
    import pytest
    path = write(tmp_path, "project.json", {"engine": "comfyui", "scenes": [{"id": "S01"}]})
    with pytest.raises(ValueError, match="S99"):
        D.collect(tmp_path, run_args=["--segments=S99"])
    assert list(tmp_path.iterdir()) == [path]

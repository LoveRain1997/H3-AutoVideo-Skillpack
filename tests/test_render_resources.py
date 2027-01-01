"""Offline contracts plus real FFmpeg joins. No model downloads."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import tela_window_plan as tw
import capability_decision as cd
import continuity_capability as cc
import engine_lock
from runner import run_all as runner
from templates import build

POLICY = json.loads((ROOT / "templates/tela/profiles.json").read_text(encoding="utf8"))["vram_guidance"]["single_pass_policy"]


class Resources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, H3AV_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)

    def advice(self, free, seconds=4, mp=1, transport="cli", **kwargs):
        gpu = dict(name="mock", driver="1", total_mb=32000, free_mb=free) if free else None
        return tw.advise({"gpu": gpu}, {"megapixels": mp}, dict(seconds=seconds, **kwargs),
                         {"checkpoint": "fixture", "sampler": "lcm"}, transport, "fixture", POLICY)

    def test_resources_and_explicit_override(self):
        self.assertEqual(self.advice(16000)["scene_override"]["render_strategy"], "single_pass")
        # 12s has both real options; Python raises the choice to the director.
        self.assertEqual(self.advice(16000, seconds=12)["action"], "review_strategy")
        self.assertNotIn("scene_override", self.advice(16000, seconds=12))
        self.assertEqual(self.advice(16000, seconds=12, render_strategy="single_pass")["scene_override"]["render_strategy"],
                         "single_pass")
        self.assertEqual(self.advice(9000, seconds=12, render_strategy="single_pass")["action"],
                         "review_memory")
        self.assertEqual(self.advice(None)["action"], "verify_host")
        self.assertEqual(self.advice(9000, seconds=40, transport="server",
                                     render_strategy="windowed_long_video")["action"], "requires_cli")
        explicit = self.advice(16000, seconds=12, mp=2, render_strategy="windowed_long_video")
        self.assertEqual(explicit["scene_override"]["render_strategy"], "windowed_long_video")
        self.assertEqual(explicit["scene_override"]["window_plan"]["frames"],
                         tw.choose_window_frames(tw.frames_from_seconds(12)))

    def test_draft_to_discovery(self):
        import capability_engine as ce
        import contextlib
        import io
        (self.root/"task").mkdir()
        path = self.root/"task/build-config.json"
        path.write_text(json.dumps(dict(engine="tela", mode="dance", engine_lock=engine_lock.build_lock("tela"),
            output=dict(fps=24,megapixels=1), scenes={"from":"list","list":[
                dict(id="A", seconds=8),dict(id="B",seconds=12,render_strategy="windowed_long_video")]})))
        args = ["render-plan", "--project", str(self.root)]
        host = {"gpu": dict(name="mock",driver="1",total_mb=32000,free_mb=16000)}
        with patch.object(tw, "probe", return_value=host), contextlib.redirect_stdout(io.StringIO()) as out:
            orig = path.read_bytes()
            self.assertEqual(ce.main(args), 0, out.getvalue())
            self.assertEqual(orig,path.read_bytes())
            self.assertEqual(ce.main(args+["--write"]),0,out.getvalue())
            data = json.loads(path.read_bytes())
            # 8s has both single_pass and windowed candidates; --write must not
            # make the creative choice on the director's behalf. B stays explicit.
            self.assertNotIn("A", (data["scenes"].get("overrides") or {}))
            self.assertEqual(data["scenes"]["list"][1]["render_strategy"], "windowed_long_video")
            first = cd.discover(self.root)
            host["gpu"]["free_mb"] = 11000
            self.assertEqual(ce.main(args+["--write"]),0,out.getvalue())
            self.assertEqual(cd.digest(first),cd.digest(cd.discover(self.root)))

    def test_discovery_uses_current_board_before_compilation(self):
        task = self.root / "task"
        task.mkdir()
        cfg = dict(engine="tela", mode="dance", engine_lock=engine_lock.build_lock("tela"),
                   output=dict(fps=24, megapixels=1), scenes={"from": "segment_plan"})
        (task/"build-config.json").write_text(json.dumps(cfg))
        board = {"schema": "storyboard/v2", "segments": [{
            "id": "SEG01", "seconds": 8, "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 2.5},
                {"id": "SEG01-SH02", "start": 2.5, "end": 5.5},
                {"id": "SEG01-SH03", "start": 5.5, "end": 8.0},
            ]}]}
        (task/"storyboard.json").write_text(json.dumps(board))
        plan = task/"segment-plan.json"
        first = cd.discover(self.root)
        self.assertNotIn("_derived_doc", first["source"])
        self.assertFalse(plan.exists())
        self.assertEqual(first["jobs"]["SEG01"]["render_input"]["shots"], 3)
        stale = json.dumps(dict(segments=[dict(id="OLD", seconds=3)]))
        plan.write_text(stale)
        self.assertEqual(cd.digest(cd.discover(self.root)), cd.digest(first))
        self.assertEqual(plan.read_text(), stale)

    def test_cf_requires_bound_chain(self):
        import capability_engine as ce
        _, advise = ce._render_adviser({"engine": "comfyui"})
        binding = {"available": False}
        job = dict(seconds=16, render_input={}, execution_conditions={"addguide_job_binding": binding})
        self.assertNotIn("strategy", advise(job))
        job.update(seconds=11, render_strategy="addguide_chain")
        self.assertEqual(advise(job)["action"], "repair_addguide")
        binding["available"] = True
        self.assertEqual(advise(job)["strategy"], "addguide_chain")

    def test_ambiguous_device(self):
        os.environ.pop("CUDA_VISIBLE_DEVICES", None)
        os.environ.pop("H3AV_GPU_DEVICE", None)
        rows = "0, gpu, 1, 16000, 14000\n1, other, 2, 8000, 7000"
        with patch.dict(os.environ, {"H3AV_DISABLE_TELA_PROBE": ""}), patch.object(
                subprocess, "check_output", return_value=rows), patch(
                "resource_runtime.shutil.which", return_value="nvidia-smi"):
            host = tw.probe()
            self.assertEqual(len(host["gpus"]), 2)
            self.assertEqual(host["gpu"]["free_mb"], 14000)  # multi-GPU: primary = most free
            with patch.dict(os.environ, {"H3AV_GPU_DEVICE": "1"}):
                self.assertEqual(tw.probe()["gpu"]["free_mb"], 7000)
            os.environ["CUDA_VISIBLE_DEVICES"] = "1"
            try:
                self.assertEqual(tw.probe()["gpu"]["free_mb"], 7000)
                self.assertEqual(len(tw.probe()["gpus"]), 1)
            finally:
                os.environ.pop("CUDA_VISIBLE_DEVICES", None)

    def test_history_is_local(self):
        explicit = dict(seconds=12, render_strategy="windowed_long_video")
        key = self.advice(16000, **explicit)["history_key"]
        tw.record(key, {"frames": 294}, "oom", 30, 16000)
        self.assertEqual(self.advice(15900, **explicit)["basis"], "previous_oom")
        self.assertEqual(self.advice(15900, mp=.8, **explicit)["basis"], "estimated")
        tw.record(key, {"frames": 107}, "ok", 55, 15000)
        after = self.advice(16000, **explicit)
        self.assertEqual(after["basis"], "previous_window_success")
        self.assertEqual(after["scene_override"]["render_strategy"], "windowed_long_video")
        self.assertIn("window_plan", after["scene_override"])
        tw.history_path(key).write_text("broken")
        self.assertEqual(self.advice(16000, **explicit)["basis"], "estimated")

    def test_discovery_build_and_cli(self):
        rec = self.advice(9000, seconds=12, render_strategy="windowed_long_video")
        windows = rec["prompt_windows"]
        sc = dict(id="J", seconds=12, prompt=" || ".join(str(i) for i in range(len(windows))),
                  **rec["scene_override"])
        cfg = dict(skillpack_root=str(ROOT), output={"fps": 24})
        graph = {"1": {"class_type": "TelaVideo", "inputs": {"sampler": "lcm"}}}
        fact = cd._execution_conditions(graph, "tela", {}, sc, [sc], cfg, build)["windowed_job_binding"]
        self.assertTrue(fact["available"], fact)
        build.apply_window_plans(cfg, dict(engine="tela", scenes=[sc]), [])
        self.assertEqual(sc["window_plan"], fact["window_plan"])
        client = runner.TelaCliClient("mock", self.root)
        client.set_window_plan(sc["window_plan"])
        self.assertEqual(client.expected_windows, len(windows))
        self.assertEqual(client.window_frames, sc["window_plan"]["frames"])
        self.assertEqual(windows[-1]["end_frame"], tw.frames_from_seconds(12))
        self.assertTrue(tw.validate_plan(sc["window_plan"], prompt="one"))
        self.assertTrue(tw.validate_plan(sc["window_plan"], prompt=sc["prompt"], transport="server"))

    def test_oom_is_reported_without_preview_memory_retry(self):
        client = runner.TelaCliClient("mock", self.root)
        client.last_request = {"payload": {}}
        args = ["render", "--seed", "7"]
        oom = (1, "", ["CUDA out of memory"])
        out = self.root / "test.mp4"
        with patch.object(client, "_run", return_value=oom) as run:
            self.assertEqual(client._render_attempts(args, out), oom)
            run.assert_called_once()
            self.assertTrue(client.render_oom)
        self.assertFalse(hasattr(client, "_recover_preview_memory"))

    def test_window_clock(self):
        rec = self.advice(9000, seconds=35, render_strategy="windowed_long_video")
        blocks = rec["prompt_windows"]
        self.assertGreater(len(blocks), 2)
        cursor = 0
        for row in blocks:
            self.assertEqual(row["repeat_frames"], [row["start_frame"], cursor])
            self.assertEqual(row["advance_frames"], [cursor, row["end_frame"]])
            self.assertLess(row["advance_start_s"], row["action_end_s"])
            cursor = row["end_frame"]
        self.assertEqual(cursor, rec["total_frames"])
        self.assertEqual(blocks[-1]["action_end_s"], 35)
        p = tw.plan(seconds=35, frames=90, render_strategy="windowed_long_video")
        self.assertTrue(tw.validate_plan(p, prompt=" || ".join(["same"] * len(blocks))))

    def test_routes_and_review(self):
        import generation_strategy as gs
        def job(mode):
            return dict(seconds=10, render_input={"shot_id": "X"}, continuity_mode=mode,
                        strategy_review={"required_comparisons": {}})
        jobs = {"A": job(None), "B": job("same_shot_continuation"),
                "C": job("time_jump"), "D": job("reaction_shot")}
        gs.director_routes(jobs, "comfyui", "cli", 24)
        review = jobs["B"]["strategy_review"]
        self.assertEqual(review["director_route"]["source_job"], "A")
        self.assertTrue(gs.comparison_errors(review, {}))
        axes = {"continuity": {"comparisons": {"addguide_chain":"bound", "state_anchor":"insufficient"}}}
        self.assertFalse(gs.comparison_errors(review, axes))
        self.assertIsNone(jobs["C"]["strategy_review"]["director_route"]["source_job"])
        self.assertEqual(jobs["D"]["strategy_review"]["director_route"]["action"], "preserve_state_change_camera")
        gs.director_routes(jobs, "tela", "cli", 24)
        self.assertIn("windowed_long_video", review["required_comparisons"]["continuity"])

    def test_long_cf_jobs_and_explicit_continuity_source(self):
        import generation_strategy as gs
        def job(seconds, shots=1):
            return dict(seconds=seconds, render_input={"shots": shots, "shot_id": "X"},
                        strategy_review={"required_comparisons": {}})
        jobs = {"A": job(8), "B": job(8), "C": job(19, 3), "D": job(20)}
        jobs["B"]["continuity_review"] = {"requirement": {"source_job": "other",
                                                          "mode": "same_shot_continuation"}}
        gs.director_routes(jobs, "comfyui", "cli", 24)
        cards = [j["strategy_review"]["director_route"] for j in jobs.values()]
        self.assertEqual(cards[0]["shot_seconds"], 8)
        self.assertEqual(cards[1]["source_job"], "other")
        self.assertEqual(cards[2]["action"], "split_at_authored_cuts")
        self.assertEqual(cards[3]["action"], "plan_same_shot_chain")

    def test_multi_shot_refs_remain_cuts_in_one_job(self):
        import generation_strategy as gs
        doc = {"scenes": [{"jobs": [{"job_id": "J", "duration_seconds": 10,
                                     "shot_refs": ["X", "Y", "Z"]}]}]}
        (self.root / "plan.json").write_text(json.dumps(doc))
        item = build.load_scene_sources({"scenes": {"from": "director_plan", "file": "plan.json"}}, self.root)[0]
        self.assertEqual(item["shots"], 3)
        job = {"seconds": 10, "render_input": item, "strategy_review": {"required_comparisons": {}}}
        gs.director_routes({"J": job}, "tela", "cli", 24)
        result = job["strategy_review"]["director_route"]
        self.assertEqual(result["action"], "keep_authored_cuts")
        self.assertEqual(result["editorial_unit"], "native_sequence")
        self.assertNotIn("shot_seconds", result)

    def test_director_source(self):
        doc = {"scenes":[{"jobs":[{"job_id":"J", "duration_seconds":10,
                "shot_refs":["X"], "continuity_mode":"scene_opening"}]}]}
        (self.root/"plan.json").write_text(json.dumps(doc))
        cfg = {"scenes":{"from":"director_plan", "file":"plan.json"}}
        self.assertEqual(build.load_scene_sources(cfg, self.root)[0]["shot_id"], "X")

    def test_history_summary(self):
        key = self.advice(16000)["history_key"]
        for i in range(21):
            tw.record(key, {"frames":107}, "ok" if i%2 else "error", 12, 16000, 17000+i)
        perf = self.advice(16000)["performance"]
        self.assertEqual((perf["attempts"], perf["success_rate"], perf["mean_success_s"]), (20,.5,12))
        self.assertEqual(perf["sampled_device_peak_mb"],17020)
        self.assertNotIn("prompt",tw.history_path(key).read_text())

    def test_peak_is_a_warning_only(self):
        key = self.advice(16000)["history_key"]
        tw.record(key, {"frames": 107}, "ok", 10, 16000, 31800)
        advice = self.advice(15400)
        self.assertEqual(advice["observed_growth_mb"],15800)
        self.assertEqual(advice["action"], "review_memory")
        self.assertEqual(advice["scene_override"]["render_strategy"],"single_pass")

    def test_device_meter_and_cli_oom(self):
        import threading
        gpu = dict(name="test", total_mb=16000, free_mb=1000, driver="1")
        seen = threading.Event()
        def device():
            seen.set()
            return {"gpu":gpu}
        client = runner.TelaCliClient("mock", self.root, expected_windows=4)
        client.device_meter = tw.DevicePeak(gpu)
        req = dict(tag="T", nid="N", argv=[], refs=[], prompt="test", out=self.root/"x.mp4",
                   audio_mode=None, audio_file=None)
        def render(*args, **kw):
            self.assertTrue(seen.wait(3))
            return 1, "", ["CUDA out of memory", "exiting"]
        with patch.object(tw, "probe", device), patch.object(client, "_run", render), \
                patch.object(client, "_prepare", return_value=req), patch.object(client, "_log_inputs"):
            client.submit({})
        self.assertTrue(client.render_oom)
        self.assertEqual(client.device_meter.peak,15000)
        self.assertFalse(client.device_meter.worker.is_alive())
        self.assertIn("显存不足",req["error"])

    def test_extend_discovery(self):
        (self.root/"task").mkdir()
        (self.root/"prompts").mkdir()
        for n in ("01", "02"):
            (self.root/f"prompts/seg{n}.md").write_text("## H3 BODY\ntest", encoding="utf8")
        cfg = dict(engine="tela", mode="dance", engine_lock=engine_lock.build_lock("tela"),
                   output=dict(fps=24, megapixels=1), scenes={"from":"list","list":[
                       dict(id="A", seconds=18, shot_id="X"), dict(id="B", seconds=17, shot_id="X")],
                       "overrides":{"B":{"extend_from":"A"}}})
        (self.root/"task/build-config.json").write_text(json.dumps(cfg), encoding="utf8")
        job = cd.discover(self.root)["jobs"]["B"]
        self.assertTrue(job["execution_conditions"]["extend_job_binding"]["available"])
        self.assertEqual(job["strategy_review"]["director_route"]["extend_candidate"]["keep"], 408)

    def test_extend_binding(self):
        import generation_strategy as gs
        scenes = [dict(id="A", seconds=18, shot_id="X", render_strategy="windowed_long_video",
                       prompt=" || ".join([f"shot body {i}" for i in range(5)])),
                  dict(id="B", seconds=17, shot_id="X", extend_from="A",
                       prompt="test")]
        jobs = {s["id"]: dict(seconds=s["seconds"], render_input=s,
                             strategy_review={"required_comparisons": {}}) for s in scenes}
        gs.director_routes(jobs, "tela", "cli", 24)
        self.assertIn("tela_extend", jobs["B"]["strategy_review"]["required_comparisons"]["continuity"])
        cfg = dict(skillpack_root=str(ROOT), output={"fps": 24})
        graph = {"1": {"class_type": "TelaVideo", "inputs": {"audio": "generate"}}}
        def evidence(compiled=False):
            return cd._execution_conditions(graph, "tela", {}, scenes[1], scenes, cfg, build,
                                            compiled=compiled)["extend_job_binding"]
        fact = evidence()
        self.assertTrue(fact["available"], fact)
        self.assertEqual(fact["render_frames"], 447)
        build.apply_window_plans(cfg, dict(engine="tela", scenes=scenes), [])
        self.assertEqual(fact, evidence(True))
        for override in (dict(shot_id="Y"), dict(extend_from="B"), dict(first_frame="x"),
                         dict(continuity_mode="hard_cut"), dict(seconds=27)):
            with self.assertRaises(ValueError):
                tw.extend_plan(scenes, dict(scenes[1], **override), 24, "cli")
        with self.assertRaises(ValueError):
            tw.extend_plan(scenes, scenes[1], 24, "server")
        self.assertNotEqual(self.advice(16000)["history_key"], self.advice(16000, extend_from="A")["history_key"])

    def test_addguide_derivation(self):
        for mode in ("dance", "drama"):
            ui = ROOT/f"templates/{mode}-default-workflow/工作流-ui.json"
            target = self.root/f"{mode}.json"
            response = subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                str(ROOT/"tools/enable_continue_chain.py"), str(ui), "--out", str(target)], encoding="utf8")
            vm = json.loads(response.split("video_map patch ")[1].splitlines()[0])
            api = json.loads(target.read_text(encoding="utf8"))
            scenes = [dict(id="A", shot_id="X", seconds=10),
                      dict(id="B", shot_id="X", seconds=10, addguide=True, video_ref="segments/A.mp4")]
            def proof():
                return cd._execution_conditions(api, "comfyui", vm, scenes[1], scenes, {}, build)["addguide_job_binding"]
            self.assertTrue(proof()["available"], proof())
            self.assertEqual(vm["video_input"]["node"], "193")
            self.assertEqual(api["183"]["inputs"]["model"], ["143", 0])
            vm["video_input"]["node"] = "154"
            self.assertFalse(proof()["available"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_media_bridge(self):
        def clip(path, count):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-t", str(count/24), "-c:v", "libx264", "-c:a", "aac", str(path)], check=True)
        source = self.root/"previous.mp4"
        clip(source,56)
        for forced in [False, True]:
            scenes = [dict(id="A", seconds=2, shot_id="X"),
                      dict(id="B", seconds=2, shot_id="X", extend_from="A", audio_file="s.wav" if forced else "")]
            plan = tw.extend_plan(scenes, scenes[1], 24, "cli")
            client = runner.TelaCliClient("mock", self.root)
            client.extend_plan, client.extend_source = plan, source
            graph = json.loads((ROOT/"templates/tela/tela-video-ref2va.json").read_text(encoding="utf8"))
            graph["1"]["inputs"].update(prompt="test", frames=56)
            if forced:
                wav = self.root/"music.wav"
                subprocess.run(["ffmpeg","-v","error","-i",str(source),str(wav)],check=True)
                graph["1"]["inputs"]["ref_audio_0"] = str(wav)
            def render(args, **kw):
                spec = args[args.index("--extend")+1]
                self.assertTrue(spec.endswith(":22:no-audio" if forced else ":39"), spec)
                self.assertEqual(int(args[args.index("--frames")+1]), plan["render_frames"])
                clip(args[-1], plan["render_frames"])
                return 0, "", ["extend count=1 ms=1", "windows=1"]
            with patch.object(client,"_run",render):
                jid = client.submit(graph)
            result = client._jobs[jid]["out"]
            self.assertEqual(runner.tela_probe_video(result), (24,48,True))
            merged = self.root/f"merged{forced}.mp4"
            self.assertTrue(runner.concat_extended([source,result],merged,scenes,scenes))
            self.assertEqual(runner.tela_probe_video(merged), (24,96,True))

    def test_server_contract(self):
        self.assertFalse(cc.compute_capabilities("tela", transport="server")["capabilities"]["window_latent_carry"]["allowed"])
        self.assertNotIn("windowed_long_video", engine_lock.capability_snapshot("tela", tela_transport="server")["render_strategies"])

    def test_tail_not_loader_cap(self):
        nodes = {"1": dict(class_type="VHS_LoadVideo", inputs={"frame_load_cap": 0}),
                 "2": dict(class_type="GetImageRangeFromBatch", inputs={"start_index": -1, "num_frames": 22}),
                 "3": dict(class_type="ImageAddNoise", inputs={"strength": .3})}
        for start, count, cap, valid in [(-1,22,0,True),(0,22,0,False),(-1,5,90,False)]:
            nodes["2"]["inputs"].update(start_index=start,num_frames=count)
            nodes["1"]["inputs"]["frame_load_cap"] = cap
            self.assertEqual(not runner._guide_frame_chain_errors(nodes,"job","4"), valid)
            self.assertEqual(not build._guide_frame_chain_errors(nodes,nodes,"3","job","4"), valid)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_music(self):
        def ff(*args):
            return subprocess.check_output(["ffmpeg", "-v", "error", *args], cwd=self.root)
        ff("-f","lavfi","-i","sine=frequency=400:duration=4:sample_rate=48000","song.wav")
        ff("-f","lavfi","-i","testsrc2=s=96x64:r=24:d=1","-c:v","libx264","seg.mp4")
        (self.root/"task").mkdir()
        master = self.root/"assets/audio/song.wav"
        master.parent.mkdir(parents=True)
        (self.root/"song.wav").rename(master)
        cuts = [dict(file=f"{i}.wav", start=i, end=i+1, cut_key=[runner.sha256_file(master)]) for i in range(3)]
        with patch.object(runner,"BASE",self.root), patch.object(runner,"LOG_FILE",self.root/"log"):
            for end, indices in [(1,[0,1]),(1,[0,2]),(.81,[0,2])]:
                cuts[0]["end"] = end
                (self.root/"task/cuts_manifest.json").write_text(json.dumps(dict(meta=dict(source="song.wav"), segments=cuts)))
                scenes = [dict(audio_file=cuts[i]["file"], seconds=cuts[i]["end"]-i) for i in indices]
                out = self.root/"out.mp4"
                self.assertTrue(runner.merge_music_master([self.root/"seg.mp4"]*2,out,scenes,{}))
                self.assertEqual(runner.tela_probe_video(out)[1], round((1+end)*24))
                audio = ff("-i","out.mp4","-map","0:a","-f","s16le","-")
                self.assertLess(abs(len(audio)//2 - (1+end)*48000), 1024)
                self.assertTrue(any(audio[int(end*96000)-480:int(end*96000)+480]))
                if end == 1:
                    def packets(name):
                        return ff("-i",name,"-map","0:v","-c","copy","-f","framemd5","-").splitlines()
                    self.assertEqual([x.split()[-1] for x in packets("out.mp4") if not x.startswith(b"#")],
                                     [x.split()[-1] for x in packets("seg.mp4") if not x.startswith(b"#")]*2)


if __name__ == "__main__":
    unittest.main()

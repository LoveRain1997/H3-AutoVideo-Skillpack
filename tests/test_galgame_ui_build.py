import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import galgame_ui_build as gb

PAYLOAD_RE = re.compile(r'<script id="galgame-data" type="application/json">(.*?)</script>', re.S)


def _wav(path, seconds=0.12, rate=16000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", ""))
        f.writeframes((500).to_bytes(2, "little") * int(rate * seconds))


def _png(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\nfixture")


def _write_project(root, cfg):
    (root / "galgame.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def make_project(root, *, missing_voice=True, title="测试标题", extra_node=None):
    """Standard galgame format fixture touching narration / dialogue / choice / cg modes / end."""
    _png(root / "assets/backgrounds/room.png")
    _png(root / "assets/cg/full.png")
    _png(root / "assets/cg/bed.png")
    _png(root / "assets/characters/a.png")
    # assets/characters/missing.png intentionally absent -> graceful null + warning
    _wav(root / "audio/bgm.wav")
    _wav(root / "audio/sfx.wav")
    if not missing_voice:
        _wav(root / "audio/voice/n2.wav")
    _wav(root / "audio/voice/n6.wav")
    cfg = {
        "project": {"id": "ui-test", "title": title, "language": "zh-CN"},
        "start_node": "n1",
        "settings": {"autosave": True, "save_slots": 3, "sfx_click": True},
        "assets": [
            {"id": "bg_room", "kind": "background", "file": "assets/backgrounds/room.png"},
            {"id": "cg_full", "kind": "cg", "file": "assets/cg/full.png", "cg_mode": "fullscreen"},
            {"id": "cg_bed", "kind": "cg", "file": "assets/cg/bed.png", "cg_mode": "inline"},
            {"id": "char_a", "kind": "character", "file": "assets/characters/a.png"},
            {"id": "char_missing", "kind": "character", "file": "assets/characters/missing.png"},
        ],
        "nodes": [
            {"id": "n1", "type": "narration", "text": "夜雨落在窗台上。", "background": "bg_room", "next": "n2"},
            {"id": "n2", "type": "dialogue", "speaker": "阿汐", "text": "你终于来了。", "chapter": 1,
             "background": "bg_room", "bgm_file": "audio/bgm.wav", "sfx_file": "audio/sfx.wav",
             "voice_file": "audio/voice/n2.wav",
             "characters": [{"id": "a", "name": "阿汐", "sprite": "char_a", "position": "left"}],
             "next": "n3"},
            {"id": "n3", "type": "choice", "text": "她把灯推向你。", "chapter": 1,
             "choices": [
                 {"id": "c1", "label": "接过灯", "target": "n4", "set_flags": {"side": "left"}},
                 {"id": "c2", "label": "退后一步", "target": "n5", "requires": {"side": "left"}},
             ]},
            {"id": "n4", "type": "dialogue", "speaker": "阿汐", "text": "小心烫。", "cg": "cg_full",
             "characters": [{"id": "a", "name": "阿汐", "sprite": "char_a", "position": "center"}],
             "next": "n5"},
            {"id": "n5", "type": "dialogue", "speaker": "阿汐", "text": "灯下是一封信。", "cg": "cg_bed",
             "characters": [{"id": "a", "name": "阿汐", "sprite": "char_a", "position": "right"},
                            {"id": "m", "name": "空缺", "sprite": "char_missing", "position": "center"}],
             "next": "n6"},
            {"id": "n6", "type": "end", "speaker": "", "text": "雨停了。", "voice_file": "audio/voice/n6.wav"},
        ],
    }
    if extra_node:
        cfg["nodes"].append(extra_node)
    _write_project(root, cfg)
    return cfg


def payload_from(html_text):
    m = PAYLOAD_RE.search(html_text)
    assert m, "galgame-data payload script missing"
    return json.loads(m.group(1))


class GalgameUiBuildTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    # ---------- payload fidelity ----------
    def test_build_from_example_format_emits_self_contained_player(self):
        make_project(self.root)
        res = gb.build(str(self.root), theme="sakura")
        out = self.root / "galgame.html"
        self.assertTrue(res["written"])
        self.assertEqual(Path(res["out"]), out)
        self.assertEqual(res["nodes"], 6)
        self.assertEqual(res["choices"], 2)
        self.assertEqual(res["endings"], 1)
        self.assertFalse(res["warnings"] and "模板仍有" in " ".join(res["warnings"]))
        html_text = out.read_text(encoding="utf-8")
        self.assertIn('<html lang="zh-CN" data-theme="sakura">', html_text)
        self.assertIn('<meta name="viewport"', html_text)
        self.assertIn("<title>测试标题</title>", html_text)
        self.assertNotIn("{{", html_text.split('<script id="galgame-data"', 1)[0])
        payload = payload_from(html_text)
        meta = payload["meta"]
        self.assertEqual(meta["id"], "ui-test")
        self.assertEqual(meta["title"], "测试标题")
        self.assertEqual(meta["start"], "n1")
        self.assertEqual(meta["theme"], "sakura")
        self.assertEqual(meta["save_slots"], 3)
        self.assertTrue(meta["autosave"])
        self.assertEqual(meta["cover"], "assets/backgrounds/room.png")
        self.assertEqual(meta["stats"], {"nodes": 6, "chapters": 1, "endings": 1, "assets": 5})
        nodes = payload["nodes"]
        self.assertEqual(nodes["n1"]["bg"], "assets/backgrounds/room.png")
        self.assertEqual(nodes["n1"]["next"], "n2")
        self.assertEqual(nodes["n2"]["speaker"], "阿汐")
        self.assertEqual(nodes["n2"]["characters"],
                         [{"id": "a", "name": "阿汐", "url": "assets/characters/a.png", "position": "left"}])
        self.assertEqual(nodes["n2"]["bgm"], "audio/bgm.wav")
        self.assertEqual(nodes["n2"]["sfx"], "audio/sfx.wav")
        self.assertIsNone(nodes["n2"]["voice"], "missing voice file must not emit a dead URL")
        self.assertEqual(nodes["n6"]["voice"], "audio/voice/n6.wav")
        self.assertEqual(nodes["n6"]["type"], "end")
        self.assertIsNone(nodes["n6"]["next"])
        # choices keep target / set_flags / requires so the static player runs the same flag rules
        self.assertEqual(nodes["n3"]["choices"], [
            {"id": "c1", "label": "接过灯", "target": "n4", "set_flags": {"side": "left"}, "requires": {}},
            {"id": "c2", "label": "退后一步", "target": "n5", "set_flags": {}, "requires": {"side": "left"}},
        ])
        self.assertNotIn("{{", html_text)

    def test_fullscreen_cg_suppresses_sprites_inline_cg_keeps_them_and_missing_sprite_is_dropped(self):
        make_project(self.root)
        res = gb.build(str(self.root), theme="midnight")
        payload = payload_from((self.root / "galgame.html").read_text(encoding="utf-8"))
        n4, n5 = payload["nodes"]["n4"], payload["nodes"]["n5"]
        self.assertEqual(n4["bg"], "assets/cg/full.png")
        self.assertEqual(n4["characters"], [])
        self.assertEqual(n5["bg"], "assets/cg/bed.png")
        self.assertEqual(n5["characters"],
                         [{"id": "a", "name": "阿汐", "url": "assets/characters/a.png", "position": "right"}])
        self.assertTrue(any("char_missing" in w for w in res["warnings"]), res["warnings"])
        self.assertTrue(any("assets/characters/missing.png" in w for w in res["warnings"]))

    def test_voice_file_present_is_emitted(self):
        make_project(self.root, missing_voice=False)
        gb.build(str(self.root))
        payload = payload_from((self.root / "galgame.html").read_text(encoding="utf-8"))
        self.assertEqual(payload["nodes"]["n2"]["voice"], "audio/voice/n2.wav")

    def test_missing_background_degrades_to_null_with_warning(self):
        make_project(self.root)
        (self.root / "assets/backgrounds/room.png").unlink()
        res = gb.build(str(self.root))
        payload = payload_from((self.root / "galgame.html").read_text(encoding="utf-8"))
        self.assertIsNone(payload["nodes"]["n1"]["bg"])
        self.assertIsNone(payload["meta"]["cover"])
        self.assertEqual(sum("bg_room" in w for w in res["warnings"]), 1, res["warnings"])

    def test_out_elsewhere_rewrites_relative_urls(self):
        make_project(self.root)
        res = gb.build(str(self.root), out=str(self.root / "dist/ui/player.html"))
        self.assertEqual(Path(res["out"]), self.root / "dist/ui/player.html")
        payload = payload_from((self.root / "dist/ui/player.html").read_text(encoding="utf-8"))
        self.assertEqual(payload["nodes"]["n1"]["bg"], "../../assets/backgrounds/room.png")
        self.assertEqual(payload["nodes"]["n2"]["bgm"], "../../audio/bgm.wav")

    def test_out_directory_argument_uses_galgame_html(self):
        make_project(self.root)
        res = gb.build(str(self.root / "galgame.json"), out=str(self.root / "dist"))
        self.assertEqual(Path(res["out"]), self.root / "dist/galgame.html")
        self.assertTrue((self.root / "dist/galgame.html").is_file())

    # ---------- escaping / injection ----------
    def test_title_is_html_escaped_and_story_text_cannot_close_script_tag(self):
        title = '<b>&"标题"</b>'
        make_project(self.root, title=title)
        cfg = json.loads((self.root / "galgame.json").read_text(encoding="utf-8"))
        cfg["nodes"][0]["text"] = 'a </script><script>alert("x")</script> b'
        _write_project(self.root, cfg)
        gb.build(str(self.root))
        html_text = (self.root / "galgame.html").read_text(encoding="utf-8")
        self.assertIn("<title>&lt;b&gt;&amp;&quot;标题&quot;&lt;/b&gt;</title>", html_text)
        self.assertIn('<h1 id="gameTitle">&lt;b&gt;&amp;&quot;标题&quot;&lt;/b&gt;</h1>', html_text)
        self.assertEqual(html_text.count("</script>"), 2, "payload must not introduce a closing script tag")
        payload = payload_from(html_text)
        self.assertEqual(payload["meta"]["title"], title)
        self.assertEqual(payload["nodes"]["n1"]["text"], 'a </script><script>alert("x")</script> b')
        self.assertIn("\\u003c/script>", html_text)

    # ---------- validation shared with the launcher ----------
    def test_invalid_project_is_rejected_by_same_rules_as_launcher(self):
        make_project(self.root)
        cfg = json.loads((self.root / "galgame.json").read_text(encoding="utf-8"))
        cfg["nodes"].append({"id": "orphan", "type": "dialogue", "text": "没人能到这里", "next": "n1"})
        _write_project(self.root, cfg)
        with self.assertRaises(ValueError) as ctx:
            gb.build(str(self.root))
        self.assertIn("无法到达", str(ctx.exception))
        self.assertFalse((self.root / "galgame.html").exists())

    def test_bad_choice_target_is_rejected(self):
        make_project(self.root)
        cfg = json.loads((self.root / "galgame.json").read_text(encoding="utf-8"))
        cfg["nodes"][2]["choices"][0]["target"] = "nowhere"
        _write_project(self.root, cfg)
        with self.assertRaises(ValueError):
            gb.build(str(self.root))

    def test_missing_config_and_unknown_theme_fail_cleanly(self):
        with self.assertRaises(ValueError):
            gb.build(str(self.root / "no-such-dir"))
        make_project(self.root)
        with self.assertRaises(ValueError) as ctx:
            gb.build(str(self.root), theme="neon")
        self.assertIn("未知主题", str(ctx.exception))

    # ---------- CLI ----------
    def test_cli_check_and_json_output(self):
        make_project(self.root)
        out_file = self.root / "should-not-exist.html"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = gb.main([str(self.root), "--out", str(out_file), "--check", "--json"])
        self.assertEqual(code, 0)
        self.assertFalse(out_file.exists())
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertFalse(data["written"])
        self.assertIsNone(data["out"])
        self.assertEqual(data["nodes"], 6)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = gb.main([str(self.root), "--theme", "forest"])
        self.assertEqual(code, 0)
        self.assertIn("OK", buf.getvalue())
        html_text = (self.root / "galgame.html").read_text(encoding="utf-8")
        self.assertIn('data-theme="forest"', html_text)

    def test_cli_invalid_project_returns_2_with_message(self):
        make_project(self.root)
        cfg = json.loads((self.root / "galgame.json").read_text(encoding="utf-8"))
        cfg["start_node"] = "missing_start"
        _write_project(self.root, cfg)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = gb.main([str(self.root)])
        self.assertEqual(code, 2)
        self.assertIn("FAIL", err.getvalue())
        self.assertIn("start_node", err.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = gb.main([str(self.root), "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(buf.getvalue())["ok"])

    # ---------- template contract ----------
    def test_all_themes_exist_in_template(self):
        template = gb.load_template()
        self.assertIn(":root{", template)  # default midnight tokens live in :root
        for theme in gb.THEMES:
            if theme == "midnight":
                continue
            self.assertIn(f'html[data-theme="{theme}"]', template, theme)
        make_project(self.root)
        for theme in gb.THEMES:
            res = gb.build(str(self.root), out=str(self.root / f"{theme}.html"), theme=theme)
            self.assertIn(f'data-theme="{theme}"', Path(res["out"]).read_text(encoding="utf-8"))

    def test_template_stays_zero_dependency_and_has_vn_accessibility_hooks(self):
        template = gb.load_template()
        # zero external runtime: no remote URLs, stylesheets, scripts, fonts or CDN imports
        self.assertIsNone(re.search(r"https?://", template))
        self.assertNotIn("<script src", template)
        self.assertNotIn("<link ", template)
        self.assertNotIn("@import", template)
        self.assertNotIn("fetch(", template)
        # key reading/accessibility contracts from the design
        for needle in (":focus-visible", "prefers-reduced-motion", "aria-live", 'role="dialog"',
                       "aria-modal", "44px", "localStorage", "focus", "hidden"):
            self.assertIn(needle, template, needle)
        self.assertNotIn("alert(", template)
        self.assertNotIn("confirm(", template)
        # runtime features the static player must keep (parity with launcher + VN additions)
        for needle in ("visibleChoices", "requires", "set_flags", "autosave", "'slot_' + i",
                       "btnReplay", "openHistory", "openSettings", "openMenu", "btnAuto",
                       "AudioContext", "prefers-reduced-motion"):
            self.assertIn(needle, template, needle)


if __name__ == "__main__":
    unittest.main()

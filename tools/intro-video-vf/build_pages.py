#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build three distinct style plans (A/B/C) for the Skillpack intro film.
All timing numbers are injected from audio/vo_timeline.json — never hand-typed."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TL = json.loads((ROOT / "audio" / "vo_timeline.json").read_text(encoding="utf-8"))
LINES = TL["lines"]
CUTS = TL["suggested_cuts"]
TOTAL = TL["total"]

HEAD = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<style>
__CSS__
</style></head><body>
<div id="stage"><canvas id="fx" class="fx" width="1920" height="1080"></canvas><div id="world">
__BODY__
</div></div>
<script src="fx/vf.js"></script><script src="fx/fx-lib.js"></script>
<script>
const TIMELINE = __TIMELINE__;
__JS__
</script></body></html>"""

COMMON_CSS = """
*{margin:0;box-sizing:border-box}
html,body{width:1920px;height:1080px;overflow:hidden;background:#000}
#stage{position:absolute;width:1920px;height:1080px;transform-origin:0 0}
#world{position:absolute;inset:0;overflow:hidden}
.scene{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:26px}
.cap-track{position:absolute;left:0;right:0;bottom:4.5%;text-align:center;font-weight:700}
.cap-line{display:inline-block;font-size:54px;color:#fff;-webkit-text-stroke:3px #000;paint-order:stroke fill;text-shadow:0 2px 12px rgba(0,0,0,.55)}
canvas.fx{position:absolute;inset:0;pointer-events:none}
"""

# ---------------- shared scene JS ----------------
# layer at = prev end - 0.18 (early crossfade per tts rule), dur covers to line end
COMMON_JS = """
const L = TIMELINE.lines;
const at = (i) => (i === 0 ? 0 : L[i-1].end - 0.18);
const dur = (i) => L[i].end - at(i);
const layers = [];
for (let i = 0; i < L.length; i++) {
  layers.push(VF.layer({ id: 's'+(i+1), el: document.getElementById('s'+(i+1)),
    at: at(i), dur: dur(i), z: 5+i, fn: (t) => window['scene'+(i+1)](t, i) }));
}
const film = VF.scene({ dur: TIMELINE.total, layers });
const caps = VF.captions(TIMELINE.lines);
window.render = (t) => {
  document.getElementById('stage').style.transform = VF.camera(t, TIMELINE.suggested_cuts);
  film.render(t); caps(t);
};
"""

def scene_fn(n, body):
    return f"\nwindow.scene{n} = (t, i) => {{\n{body}\n}};\n"

COMMON_JS_TAIL = ""

def card_in(el, dx=0, dy=60):
    return f"    VF.animate(document.getElementById('{el}'), t, [{{ at: 0.12, spring: 'hero', from: {{ opacity: 0, y: {dy}, x: {dx} }} }}]);\n"

# ---------------- Plan A: 导演台（暗色金青，卡片流水线） ----------------
A_CSS = COMMON_CSS + """
body{background:#07090f}
#world{background:linear-gradient(140deg,#0a0c12 0%,#141726 55%,#1c1626 100%);font-family:'Microsoft YaHei',sans-serif;color:#f3ead9}
.big{font-size:96px;font-weight:700;letter-spacing:.04em}
.mid{font-size:56px;font-weight:600}
.dim{font-size:30px;color:#b7ad9c}
.accent{color:#e0b36a}.cyan{color:#00bcd4}
.card{background:rgba(255,255,255,.06);border:1px solid rgba(224,179,106,.4);border-left:6px solid #e0b36a;border-radius:14px;padding:26px 40px;font-size:34px}
.chip{background:rgba(0,188,212,.12);border:1px solid rgba(0,188,212,.5);border-radius:999px;padding:14px 44px;font-size:34px}
.row{display:flex;gap:34px;justify-content:center}
.pipe{display:flex;gap:16px;align-items:center}
.node{border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.05);border-radius:12px;padding:16px 26px;font-size:26px}
.galwin{width:900px;height:470px;border:1px solid rgba(0,188,212,.5);border-radius:16px;background:rgba(7,10,16,.8);overflow:hidden;position:relative}
.galbar{height:44px;background:rgba(0,188,212,.16);display:flex;align-items:center;gap:8px;padding:0 16px;font-size:18px;color:#bfe9f2}
.galsprite{position:absolute;bottom:96px;left:120px;width:250px;height:330px;background:repeating-linear-gradient(45deg,#1b2130 0 14px,#151a26 14px 28px);border:2px dashed rgba(0,188,212,.5);border-radius:8px;display:flex;align-items:flex-end;justify-content:center;color:#4f6c7d;font-size:20px;padding-bottom:10px}
.galdlg{position:absolute;left:30px;right:30px;bottom:20px;background:rgba(0,0,0,.5);border:1px solid rgba(255,255,255,.14);border-radius:10px;padding:18px 24px;font-size:24px}
.galname{position:absolute;top:14px;left:120px;background:rgba(0,188,212,.25);border-radius:8px;padding:6px 18px;font-size:22px}
.badge{background:rgba(224,179,106,.12);border:1px solid rgba(224,179,106,.5);border-radius:999px;padding:16px 40px;font-size:32px;font-weight:600}
.frame{width:420px;height:260px;border:2px dashed rgba(255,255,255,.3);border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:26px;color:#8a94a6;background:rgba(255,255,255,.03)}
.url{font-size:44px;color:#00bcd4;letter-spacing:.02em}
"""

A_BODY = """
<section class="scene" id="s1"><div class="big accent" id="t1">H3 AutoVideo Skillpack</div><div class="dim" id="t1b">代码驱动的自动创作技能包</div></section>
<section class="scene" id="s2"><div class="big" id="t2">还在手动折腾 <span class="cyan">ComfyUI</span> 吗？</div></section>
<section class="scene" id="s3"><div class="row"><div class="card" id="c1">① 准备素材</div><div class="card" id="c2">② 描述需求</div><div class="card" id="c3">③ 交给 AI</div></div></section>
<section class="scene" id="s4"><div class="mid" id="d1">AI 负责理解和设计 · <span class="cyan">ComfyUI</span> 负责执行</div><div class="dim" id="d1b">Runner 通过 HTTP API 串联全流程</div></section>
<section class="scene" id="s5"><div class="mid" id="d2">视频模式</div><div class="row"><div class="chip" id="p1">舞蹈 MV</div><div class="chip" id="p2">短剧视频</div><div class="chip" id="p3">动作迁移</div></div></section>
<section class="scene" id="s6"><div class="mid" id="d3">素材加工作流 → 自动调度</div><div class="pipe"><div class="node" id="n1">素材</div><div class="node" id="n2">AI 设计</div><div class="node" id="n3">ComfyUI</div><div class="node" id="n4">分段</div><div class="node" id="n5">成片</div></div></section>
<section class="scene" id="s7"><div class="mid" id="d4">Galgame 模式：小说 → 可玩的游戏</div><div class="galwin"><div class="galbar">● ● ●  galgame_launcher.py — 本地运行</div><div class="galname" id="gname">【模板占位：角色名】</div><div class="galsprite" id="gspr">立绘占位</div><div class="galdlg" id="gdlg">缺图先占位，后台按玩家进度预生成。</div></div></section>
<section class="scene" id="s8"><div class="row"><div class="frame" id="f1">占位画面</div><div class="frame" id="f2" style="border-color:#00bcd4;color:#00bcd4">生成完成 ✓</div></div><div class="dim" id="d5">后台预生成 · 不阻塞阅读</div></section>
<section class="scene" id="s9"><div class="mid" id="d6">工程可靠性不是可选项</div><div class="row"><div class="badge" id="b1">工作流是你的</div><div class="badge" id="b2">断点续跑 · 指纹幂等</div><div class="badge" id="b3">双质量门</div></div></section>
<section class="scene" id="s10"><div class="big" id="d7">睡前启动 <span class="accent">·</span> 醒来看片</div><div class="dim" id="d8">后台自己跑，不需要手动操作 ComfyUI</div></section>
<section class="scene" id="s11"><div class="mid" id="d9">素材 → 视频</div><div class="mid" id="d10">小说 → 游戏</div></section>
<section class="scene" id="s12"><div class="mid" id="d11">一键工作流</div><div class="url" id="d12">github.com/LoveRain1997/H3-AutoVideo-Skillpack</div><div class="dim" id="d13">AI 理解与生成 · ComfyUI 执行 · Runner 可靠调用</div></section>
"""

A_JS = COMMON_JS + \
    scene_fn(1, card_in("t1") + "    VF.ring(FX, t, 0.55, 960, 470, { color: '#e0b36a' });\n    VF.animate(document.getElementById('t1b'), t, [{ at: 0.5, spring: 'container', from: { opacity: 0, y: 30 } }]);") + \
    scene_fn(2, card_in("t2", 0, 40)) + \
    scene_fn(3, card_in("c1", -60) + card_in("c2", 0, 60) + card_in("c3", 60)) + \
    scene_fn(4, card_in("d1") + "    VF.animate(document.getElementById('d1b'), t, [{ at: 0.6, spring: 'container', from: { opacity: 0, y: 26 } }]);\n    VF.flowdots(FX, t, [[560,560],[960,560],[1360,560]], true);") + \
    scene_fn(5, card_in("d2") + card_in("p1", -40, 40) + card_in("p2", 0, 50) + card_in("p3", 40, 40)) + \
    scene_fn(6, card_in("d3") + card_in("n1") + card_in("n2") + card_in("n3") + card_in("n4") + card_in("n5") + "    VF.flowdots(FX, t, [[330,600],[640,600],[960,600],[1280,600],[1590,600]], true);") + \
    scene_fn(7, card_in("d4") + card_in("gdlg") + "    VF.animate(document.getElementById('gspr'), t, [{ at: 0.4, spring: 'sticker', from: { opacity: 0, y: 40 } }]);\n    VF.comets(FX, t, { n: 26 });") + \
    scene_fn(8, card_in("f1", -50) + card_in("f2", 50, -40) + "    VF.burst(FX, t, 1.1, 1400, 520);\n    VF.animate(document.getElementById('d5'), t, [{ at: 1.2, spring: 'container', from: { opacity: 0 } }]);") + \
    scene_fn(9, card_in("d6") + card_in("b1", -40, 40) + card_in("b2", 0, 55) + card_in("b3", 40, 40)) + \
    scene_fn(10, card_in("d7", 0, 50) + card_in("d8") + "    VF.ring(FX, t, 1.4, 960, 480, { color: '#00bcd4' });") + \
    scene_fn(11, card_in("d9", -30, 46) + card_in("d10", 30, 46)) + \
    scene_fn(12, card_in("d11") + card_in("d12") + "    VF.radialBurst(FX, t, 0.5, 960, 470);\n    VF.sweep(FX, t, 1.0);\n    VF.animate(document.getElementById('d13'), t, [{ at: 1.1, spring: 'container', from: { opacity: 0 } }]);") + \
    "\nconst FX = document.getElementById('fx').getContext('2d');\nVF.theme({ fn:'#e0b36a', alt:'#00bcd4' });\n"

COMMON_JS_TAIL = ""

# ---------------- Plan B: 终端代码（IDE-dark，打字机） ----------------
B_CSS = COMMON_CSS + """
body{background:#07090f}
#world{background:#07090f;font-family:Consolas,'Courier New','Microsoft YaHei',monospace;color:#e8edf8}
#world::after{content:'';position:absolute;inset:0;pointer-events:none;background:repeating-linear-gradient(0deg,rgba(255,255,255,.025) 0 2px,transparent 2px 5px)}
.term{width:1400px;background:rgba(12,16,26,.92);border:1px solid #1d2740;border-radius:12px;padding:34px 44px;text-align:left}
.tbar{font-size:22px;color:#4a5878;margin-bottom:26px}
.ln{font-size:34px;line-height:1.75;white-space:pre-wrap}
.k{color:#6cb2ff}.f{color:#38e1c8}.n{color:#f4c64a}.c{color:#4a5878}.s{color:#e8edf8}
.cursor{display:inline-block;width:18px;height:34px;background:#38e1c8;vertical-align:-4px}
.big{font-size:74px;font-weight:700}
.url{font-size:42px;color:#38e1c8}
.dim{font-size:28px;color:#4a5878}
.galterm{font-size:26px;color:#38e1c8;line-height:1.9;text-align:left}
"""

B_BODY = """
<section class="scene" id="s1"><div class="term"><div class="tbar">h3-autovideo — zsh</div><div class="ln"><span class="f">intro</span>.run(<span class="s">"H3 AutoVideo Skillpack"</span>)<span class="cursor" id="cur"></span></div></div></section>
<section class="scene" id="s2"><div class="term"><div class="ln"><span class="c">// 还在手动折腾 ComfyUI 吗？</span></div><div class="ln big" id="t2"><span class="k">while</span> (manual) <span class="f">stop</span>();</div></div></section>
<section class="scene" id="s3"><div class="term"><div class="ln" id="l1"><span class="k">await</span> <span class="f">prepare</span>(<span class="s">"素材"</span>);</div><div class="ln" id="l2"><span class="k">await</span> <span class="f">describe</span>(<span class="s">"需求"</span>);</div><div class="ln" id="l3"><span class="f">rest</span>(); <span class="c">// 剩下的交给 AI</span></div></div></section>
<section class="scene" id="s4"><div class="term"><div class="ln"><span class="k">const</span> pipeline = {</div><div class="ln">  design: <span class="s">"AI"</span>,  execute: <span class="s">"ComfyUI"</span>,</div><div class="ln">  glue: <span class="s">"runner/run_all.py"</span></div><div class="ln">};</div></div></section>
<section class="scene" id="s5"><div class="term"><div class="ln"><span class="k">switch</span> (intent) {</div><div class="ln">  <span class="k">case</span> <span class="s">"dance"</span>: <span class="k">case</span> <span class="s">"drama"</span>:</div><div class="ln">  <span class="k">case</span> <span class="s">"motion_transfer"</span>: <span class="f">render</span>();</div><div class="ln">}</div></div></section>
<section class="scene" id="s6"><div class="term"><div class="ln"><span class="f">run_all</span>().<span class="f">then</span>(() =&gt; [<span class="n">assets</span>, <span class="n">segments</span>, <span class="n">merged.mp4</span>])</div><div class="ln dim">自动调度 → 断点续跑 → 合成成片</div></div></section>
<section class="scene" id="s7"><div class="term"><div class="ln galterm" id="g1"><span class="f">python</span> galgame_launcher.py --project galgame.json</div><div class="ln galterm" id="g2">→ 小说 → galgame.json → 本地可玩</div><div class="ln galterm dim" id="g3">→ 缺图占位 · 后台按进度预生成</div></div></section>
<section class="scene" id="s8"><div class="term"><div class="ln"><span class="k">if</span> (!<span class="f">ready</span>(img)) <span class="k">return</span> <span class="s">"占位画面"</span>;</div><div class="ln"><span class="f">prefetch</span>(aheadOf(player));</div><div class="ln dim">不阻塞阅读 · 完成自动刷新</div></div></section>
<section class="scene" id="s9"><div class="term"><div class="ln"><span class="c">// 约定优于魔法</span></div><div class="ln">workflow: <span class="s">"你自己的"</span>,  ai: <span class="s">"只做设计"</span>,</div><div class="ln">gates: [<span class="s">"结构门"</span>, <span class="s">"生成门"</span>]</div></div></section>
<section class="scene" id="s10"><div class="term"><div class="ln"><span class="f">sleep</span>(<span class="n">8</span> * <span class="n">3600</span>);</div><div class="ln big"><span class="f">wake</span>() =&gt; <span class="s">"直接看成片"</span></div></div></section>
<section class="scene" id="s11"><div class="term"><div class="ln">素材 <span class="k">=&gt;</span> 视频</div><div class="ln">小说 <span class="k">=&gt;</span> 游戏</div></div></section>
<section class="scene" id="s12"><div class="ln big" id="out">一键工作流</div><div class="url" id="url">github.com/LoveRain1997/H3-AutoVideo-Skillpack</div></section>
"""

def b_type(el, text, at, cps=22):
    return f"    VF.typewriter(document.getElementById('{el}'), {json.dumps(text, ensure_ascii=False)}, t, {at}, {len(text)/cps:.2f});\n"

B_JS = COMMON_JS + \
    scene_fn(1, "    VF.typewriter(document.getElementById('cur').parentNode, '', t, 0, 0);\n    document.getElementById('cur').style.opacity = (Math.sin(t*6)>0)?1:0.15;") + \
    scene_fn(2, card_in("t2")) + \
    scene_fn(3, b_type("l1", "await prepare(\"素材\");", 0.15) + b_type("l2", "await describe(\"需求\");", 0.85) + b_type("l3", "rest(); // 剩下的交给 AI", 1.6)) + \
    scene_fn(4, card_in("t2", 0, 0) if False else "") + \
    scene_fn(5, card_in("t2", 0, 0) if False else "") + \
    scene_fn(6, card_in("t2", 0, 0) if False else "") + \
    scene_fn(7, b_type("g1", "python galgame_launcher.py --project galgame.json", 0.2, 26) + b_type("g2", "→ 小说 → galgame.json → 本地可玩", 1.3, 26) + b_type("g3", "→ 缺图占位 · 后台按进度预生成", 2.2, 26)) + \
    scene_fn(8, "") + \
    scene_fn(9, "") + \
    scene_fn(10, "") + \
    scene_fn(11, "") + \
    scene_fn(12, card_in("out") + card_in("url") + "    VF.sweep(FX, t, 1.0);") + \
    "\nconst FX = document.getElementById('fx').getContext('2d');\nVF.theme({ fn:'#6cb2ff', alt:'#38e1c8' });\n"

# B 方案的部分场景不需要动画（整块 spring 入场即可）——给所有未定义场景一个默认入场
B_JS += """
const DEFAULT_IN = ['s4','s5','s6','s8','s9','s10','s11'].map((id,idx)=>({id, el: null}));
for (let i = 0; i < L.length; i++) {
  if (!window['scene'+(i+1)]) {
    window['scene'+(i+1)] = (t) => {
      const el = document.getElementById('s'+(i+1)).firstElementChild;
      if (el) VF.animate(el, t, [{ at: 0.15, spring: 'hero', from: { opacity: 0, y: 46 } }]);
    };
  }
}
"""

# ---------------- Plan C: 大字报明亮（纸面大字） ----------------
C_CSS = COMMON_CSS + """
body{background:#f7f4ec}
#world{background:radial-gradient(120% 100% at 50% 0%,#fffdf6 0%,#f7f4ec 60%,#efe9db 100%);font-family:'Microsoft YaHei',sans-serif;color:#1c1c1c}
.big{font-size:110px;font-weight:800;letter-spacing:.02em}
.mid{font-size:64px;font-weight:700}
.dim{font-size:30px;color:#8a8578}
.red{color:#e4573d}.blue{color:#2b6cb0}
.block{background:#1c1c1c;color:#f7f4ec;border-radius:16px;padding:20px 44px}
.pill{border:3px solid #1c1c1c;border-radius:999px;padding:14px 42px;font-size:34px;font-weight:600;background:#fff}
.row{display:flex;gap:30px;justify-content:center}
.stamp{border:6px solid #e4573d;color:#e4573d;border-radius:18px;padding:18px 46px;font-size:52px;font-weight:800;transform:rotate(-3deg)}
.url{font-size:46px;color:#2b6cb0;font-weight:700}
.frame{width:420px;height:250px;border:4px dashed #b7b0a0;border-radius:14px;display:flex;align-items:center;justify-content:center;font-size:26px;color:#8a8578;background:#fff}
"""

C_BODY = """
<section class="scene" id="s1"><div class="big" id="t1">一键创作<span class="red">工作流</span></div><div class="dim" id="t1b">H3 AutoVideo Skillpack · 自用分享</div></section>
<section class="scene" id="s2"><div class="big" id="t2">别再手动<span class="red">折腾</span> ComfyUI</div></section>
<section class="scene" id="s3"><div class="row"><div class="block" id="c1">准备素材</div><div class="block" id="c2">描述需求</div><div class="block" id="c3">交给 AI</div></div></section>
<section class="scene" id="s4"><div class="mid" id="d1"><span class="blue">AI</span> 设计 · ComfyUI 执行</div><div class="dim" id="d1b">脚本负责串联整个流程</div></section>
<section class="scene" id="s5"><div class="row"><div class="pill" id="p1">舞蹈 MV</div><div class="pill" id="p2">短剧视频</div><div class="pill" id="p3">动作迁移</div></div><div class="dim" id="d2">三种视频模式 · AI 自动判断</div></section>
<section class="scene" id="s6"><div class="mid" id="d3">素材 + 工作流 = <span class="red">成片</span></div><div class="dim" id="d3b">assets → segments → merged.mp4</div></section>
<section class="scene" id="s7"><div class="stamp" id="d4">小说 ⇒ 可玩 Galgame</div><div class="dim" id="d4b">浏览器本地游玩 · 零依赖</div></section>
<section class="scene" id="s8"><div class="row"><div class="frame" id="f1">缺图先占位</div><div class="frame" id="f2" style="border-color:#2b6cb0;color:#2b6cb0">后台预生成</div></div></section>
<section class="scene" id="s9"><div class="mid" id="d5">工作流还是<span class="red">你自己的</span></div><div class="dim" id="d5b">AI 只做设计 · 不硬编码节点 ID</div></section>
<section class="scene" id="s10"><div class="big" id="d6">睡前启动</div><div class="mid" id="d7">一觉醒来直接<span class="red">看成片</span></div></section>
<section class="scene" id="s11"><div class="mid" id="d8">从素材到视频</div><div class="mid" id="d9">从小说到游戏</div></section>
<section class="scene" id="s12"><div class="mid" id="d10">一键工作流</div><div class="url" id="d11">github.com/LoveRain1997/H3-AutoVideo-Skillpack</div></section>
"""

def c_in(el, dx=0):
    return f"    VF.animate(document.getElementById('{el}'), t, [{{ at: 0.12, spring: 'sticker', from: {{ opacity: 0, y: 70, x: {dx}, rotate: -4 }} }}]);\n"

C_JS = COMMON_JS + \
    scene_fn(1, c_in("t1") + "    VF.animate(document.getElementById('t1b'), t, [{ at: 0.5, spring: 'container', from: { opacity: 0, y: 26 } }]);\n    VF.ring(FX, t, 0.5, 960, 480, { color: '#e4573d' });") + \
    scene_fn(2, c_in("t2")) + \
    scene_fn(3, c_in("c1", -60) + c_in("c2", 0) + c_in("c3", 60)) + \
    scene_fn(4, c_in("d1") + c_in("d1b") + "    VF.flowdots(FX, t, [[520,580],[960,580],[1400,580]], true);") + \
    scene_fn(5, c_in("p1", -50) + c_in("p2", 0) + c_in("p3", 50) + c_in("d2")) + \
    scene_fn(6, c_in("d3") + c_in("d3b") + "    VF.burst(FX, t, 0.9, 960, 500);") + \
    scene_fn(7, c_in("d4") + c_in("d4b") + "    VF.comets(FX, t, { n: 20 });") + \
    scene_fn(8, c_in("f1", -50) + c_in("f2", 50)) + \
    scene_fn(9, c_in("d5") + c_in("d5b")) + \
    scene_fn(10, c_in("d6") + c_in("d7") + "    VF.ring(FX, t, 1.2, 960, 480, { color: '#e4573d' });") + \
    scene_fn(11, c_in("d8", -30) + c_in("d9", 30)) + \
    scene_fn(12, c_in("d10") + c_in("d11") + "    VF.radialBurst(FX, t, 0.5, 960, 470);\n    VF.sweep(FX, t, 1.0);") + \
    "\nconst FX = document.getElementById('fx').getContext('2d');\nVF.theme({ fn:'#e4573d', alt:'#2b6cb0' });\n"

plans = {
    "index-a.html": (A_CSS, A_BODY, A_JS),
    "index-b.html": (B_CSS, B_BODY, B_JS),
    "index-c.html": (C_CSS, C_BODY, C_JS),
}
tl_json = json.dumps(TL, ensure_ascii=False)
for name, (css, body, js) in plans.items():
    html = HEAD.replace("__CSS__", css).replace("__BODY__", body).replace("__JS__", js).replace("__TIMELINE__", tl_json)
    (ROOT / name).write_text(html, encoding="utf-8")
    print("built", name, len(html))

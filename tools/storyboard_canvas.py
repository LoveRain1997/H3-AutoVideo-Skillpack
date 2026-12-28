# -*- coding: utf-8 -*-
"""Local infinite-canvas storyboard review + selection export/apply.

The canvas is a deterministic, self-contained HTML view of the same preview packets,
candidates and approved manifest used by ``storyboard_preview``. It never generates
images and never signs approval: it lets a human pan/zoom storyboard stills, compare
candidates, mark local rework and export a selection file. ``apply_selection`` applies
candidate choices to preview-run receipts and records rework requests under
``previews/storyboard/review/``; rerendering/re-packing stays with the existing
preview commands.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import storyboard_preview as sp

SELECTION_SCHEMA = "storyboard-selection/v1"
REWORK_SCHEMA = "storyboard-rework/v1"


def _rel(path, base):
    return Path(os.path.relpath(Path(path).resolve(), Path(base).resolve())).as_posix()


def _latest_pack(root):
    receipt = sp._load_optional_json(root / sp.APPROVED_PATH)
    if isinstance(receipt, dict):
        source = receipt.get("source_pack") or {}
        path = (root / source.get("file", "")).resolve()
        if path.is_relative_to(root) and path.is_file() and sp.sha(path) == source.get("sha256"):
            return path
        if receipt.get("asset_kind") == sp.LINEART_ASSET_KIND:
            return root / sp.APPROVED_PATH
    home = root / "previews/storyboard/production"
    packs = sorted(home.glob("board-*/pack.json"), key=lambda p: p.stat().st_mtime)
    return packs[-1] if packs else None


def _map_key(job, shot):
    return sp._key(job, int(shot), None)


def _badge(map_row, approved, packed, has_image):
    if not has_image:
        return {"code": "missing", "label": "未生成"}
    if map_row is not None and map_row.get("visual", {}).get("complete") and approved and packed:
        return {"code": "approved", "label": "检查通过"}
    if map_row is not None and not map_row.get("visual", {}).get("complete"):
        return {"code": "stale", "label": "需复核/已过期"}
    if approved and packed:
        return {"code": "approved", "label": "检查通过"}
    return {"code": "pending", "label": "待检查"}


def build_canvas_data(root, project=None, pack=None, html_dir=None):
    root = Path(root).resolve()
    asset_base = Path(html_dir).resolve() if html_dir else (root / "previews/storyboard/review")
    project = project if isinstance(project, dict) else sp.load_preview_project(root)
    if not isinstance(project, dict):
        raise ValueError("project.json 不可读")
    try:
        import director_map
        mapped = director_map.build_director_map(root, project)
    except (OSError, ValueError, TypeError, KeyError):
        mapped = {"jobs": [], "shots": [], "issues": []}
    map_shots = {_map_key(b["job_id"], b["local_shot"]): r
                 for r in mapped.get("shots") or [] for b in r.get("job_bindings") or [r]
                 if b.get("job_id") and b.get("local_shot")}
    map_jobs = {str(j["job_id"]): j for j in mapped.get("jobs") or []}
    pack_path = Path(pack).resolve() if pack else _latest_pack(root)
    pack_doc = sp.read_json(pack_path) if pack_path and pack_path.is_file() else None
    if not isinstance(pack_doc, dict):
        pack_doc = None
        pack_path = None
    lineart = (pack_doc or {}).get("asset_kind") == sp.LINEART_ASSET_KIND
    expected = sp.preview_items(root, project, pack_doc)
    if not expected:
        raise ValueError("没有可预演镜头")
    pack_rows = {}
    for row in (pack_doc or {}).get("shots") or []:
        try:
            key = row.get("key") or sp._key(row["job"], int(row["shot"]), row.get("moment"))
        except (KeyError, TypeError, ValueError):
            continue
        pack_rows[key] = row
    try:
        blockers = sp.approved_errors(root)
        receipt = sp._load_optional_json(root / sp.APPROVED_PATH) or {}
        approved = not blockers and bool(pack_path) and (
            pack_path == root / sp.APPROVED_PATH or
            sp.sha(pack_path) == (receipt.get("source_pack") or {}).get("sha256"))
    except (OSError, ValueError, TypeError, KeyError):
        blockers = []
        approved = False
    renders = root / "previews/storyboard/production/renders"
    cards = []
    group_order = []
    groups = {}
    for row in expected:
        key = row["key"]
        job = str(row["job"])
        shot = int(row["shot"])
        moment = row.get("moment")
        base_key = _map_key(job, shot)
        map_row = map_shots.get(base_key)
        child = renders / key
        run = sp._load_optional_json(child / "preview-run.json") if not lineart else None
        images = run.get("images") if isinstance(run, dict) else []
        selected = (run or {}).get("selected_candidate") if isinstance(run, dict) else None
        selected_name = selected.get("file") if isinstance(selected, dict) else None
        selected_sha = selected.get("sha256") if isinstance(selected, dict) else None
        candidates = []
        for idx, item in enumerate(images or [], 1):
            if not isinstance(item, dict) or not isinstance(item.get("file"), str):
                continue
            image_path = child / item["file"]
            if not image_path.is_file():
                continue
            chosen = bool((selected_name and item["file"] == selected_name)
                          or (selected_sha and item.get("sha256") == selected_sha))
            candidates.append({
                "index": idx,
                "file": item["file"],
                "sha256": item.get("sha256"),
                "url": _rel(image_path, asset_base),
                "selected": chosen,
            })
        if candidates and not any(c["selected"] for c in candidates):
            candidates[0]["selected"] = True
        packed_row = pack_rows.get(key)
        display = None
        if packed_row and isinstance(packed_row.get("image"), str):
            display_path = root / packed_row["image"]
            if display_path.is_file():
                display = {"url": _rel(display_path, asset_base),
                           "sha256": packed_row.get("sha256"),
                           "file": packed_row["image"], "source": "pack"}
        if display is None:
            for cand in candidates:
                if cand["selected"]:
                    display = {"url": cand["url"], "sha256": cand["sha256"],
                               "file": cand["file"], "source": "candidate"}
                    break
        issues = [i.get("reason") for i in mapped.get("issues") or []
                  if key in str(i.get("reason") or "") or base_key in str(i.get("reason") or "")]
        info = map_row or {}
        state = info.get("state") or {}
        badge = _badge(map_row, approved, bool(packed_row), display is not None)
        card = {
            "key": key,
            "job": job,
            "shot": shot,
            "moment": moment,
            "shot_id": info.get("shot_id") or (packed_row or {}).get("shot_id") or base_key,
            "camera": info.get("camera_design"),
            "composition": info.get("composition"),
            "label": ("动作 " + str(moment) if sp._is_action_moment(moment) else
                      f"镜 {shot:02d}"),
            "time": ({"start": info.get("global_start"), "end": info.get("global_end")}
                     if info else {"start": None, "end": None}),
            "prompt_file": info.get("prompt_file") or (map_jobs.get(job) or {}).get("prompt_file"),
            "prompt_anchor": bool(info.get("prompt_anchor")) if info else None,
            "generation_strategy": info.get("generation_strategy"),
            "subject": state.get("subject"),
            "start_state": state.get("start_state"),
            "end_state": state.get("end_state"),
            "handoff_point": state.get("handoff_point"),
            "transition_in": info.get("transition_in"),
            "transition_note": info.get("transition_note"),
            "cut_reason_in": info.get("cut_reason_in"),
            "continued_from": info.get("continued_from"),
            "keyframe_selected": bool(info.get("keyframe_selected")),
            "badge": badge,
            "issues": issues[:6],
            "packed": packed_row is not None,
            "display": display,
            "candidates": candidates,
            "has_candidates": bool(candidates),
        }
        cards.append(card)
        if job not in groups:
            jm = map_jobs.get(job) or {}
            scene = next((s for s in project.get("scenes") or []
                          if str(s.get("id")) == job), {})
            groups[job] = {
                "id": job,
                "segment_id": jm.get("segment_id"),
                "prompt_file": jm.get("prompt_file") or scene.get("prompt_file"),
                "planned_seconds": jm.get("planned_seconds") or scene.get("seconds"),
                "output_ok": bool((jm.get("output") or {}).get("output_ok")),
                "cards": [],
            }
            group_order.append(job)
        groups[job]["cards"].append(key)
    return {
        "schema": "storyboard-canvas/v1",
        "project": str(root),
        "lineart": lineart,
        "pack": str(pack_path) if pack_path else None,
        "approved": approved,
        "approval_blockers": [f"{i.get('code')}: {i.get('reason')}" for i in blockers[:8]]
        if isinstance(blockers, list) else [],
        "groups": [groups[j] for j in group_order],
        "cards": cards,
        "summary": {
            "cards": len(cards),
            "with_image": sum(1 for c in cards if c["display"]),
            "with_candidates": sum(1 for c in cards if c["has_candidates"]),
            "approved": approved,
        },
    }


_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storyboard Canvas · H3 Director Review</title>
<style>
:root{--bg:#0f1218;--panel:#171d27;--panel2:#1e2633;--line:#2a3545;--text:#e8edf4;--muted:#8fa0b5;--accent:#ffb35c;--ok:#55d68b;--warn:#f2c14e;--bad:#ff6b6b;}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font:13px/1.45 system-ui,"Segoe UI","Microsoft YaHei",sans-serif;overflow:hidden}
#app{display:flex;flex-direction:column;height:100%}
#bar{display:flex;align-items:center;gap:10px;padding:10px 14px;background:#121821;border-bottom:1px solid var(--line);z-index:5}
#bar h1{font-size:14px;margin:0 12px 0 0;white-space:nowrap}
#bar .stat{color:var(--muted);font-size:12px;margin-right:auto}
button{background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:6px;padding:6px 10px;cursor:pointer;font:inherit}
button:hover{border-color:var(--accent);color:#fff}
button.primary{background:#8a5520;border-color:#c47a28;color:#fff}
button.danger{border-color:#8c3d3d;color:#ffd2d2}
#main{display:flex;flex:1;min-height:0}
#viewport{position:relative;flex:1;overflow:hidden;cursor:grab;background:
radial-gradient(circle at 1px 1px,rgba(255,255,255,.09) 1px,transparent 0) 0 0/24px 24px}
#viewport.dragging{cursor:grabbing}
#canvas{position:absolute;left:0;top:0;transform-origin:0 0}
#edges{position:absolute;left:0;top:0;overflow:visible;pointer-events:none}
.card{position:absolute;width:248px;background:var(--panel);border:1px solid var(--line);border-radius:10px;box-shadow:0 4px 14px rgba(0,0,0,.35);overflow:hidden;cursor:pointer}
.card:hover{border-color:#58708f}
.card.active{border-color:var(--accent);box-shadow:0 0 0 2px rgba(255,179,92,.28)}
.card.rework{border-color:var(--bad)}
.card .thumb{height:150px;background:#0b0e14;display:flex;align-items:center;justify-content:center;overflow:hidden;position:relative}
.card .thumb img{width:100%;height:100%;object-fit:contain;display:block}
.card .thumb .empty{color:#65758c;font-size:12px}
.card .badge{position:absolute;left:8px;top:8px;border-radius:99px;padding:2px 8px;font-size:11px;font-weight:600;background:#394150;color:#dbe4f0}
.card .badge.approved{background:rgba(32,112,68,.9);color:#d9ffe8}
.card .badge.stale{background:rgba(128,92,18,.92);color:#fff1c8}
.card .badge.missing{background:rgba(110,32,32,.92);color:#ffd6d6}
.card .badge.rework{background:rgba(150,34,34,.95);color:#fff;left:auto;right:8px}
.card .body{padding:8px 10px 10px}
.card .title{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card .meta{color:var(--muted);font-size:11px;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card .strategy{margin-top:5px;font-size:11px;color:#c1cede;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.group-title{position:absolute;height:34px;background:var(--panel2);border:1px solid var(--line);border-radius:8px;display:flex;align-items:center;padding:0 12px;font-weight:700;gap:12px;color:#f2f6fb}
.group-title span{font-weight:400;color:var(--muted);font-size:11px}
#inspector{width:370px;background:var(--panel);border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
#inspector .head{padding:12px 14px;border-bottom:1px solid var(--line)}
#inspector .head .k{font-size:12px;color:var(--muted)}
#inspector .head .t{font-size:16px;font-weight:700;margin-top:2px}
#inspector .scroll{overflow:auto;padding:12px 14px 28px}
#inspector .big{width:100%;background:#0b0e14;border:1px solid var(--line);border-radius:8px;display:flex;justify-content:center;align-items:center;min-height:180px;overflow:hidden}
#inspector .big img{max-width:100%;max-height:280px;display:block}
.section{margin-top:14px}
.section h3{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
.kv{display:grid;grid-template-columns:84px 1fr;gap:4px 8px;font-size:12px}
.kv .k{color:var(--muted)}
.kv .v{color:#d8e2ee;word-break:break-word}
.cands{display:flex;gap:8px;flex-wrap:wrap}
.cand{width:96px;border:2px solid var(--line);border-radius:8px;padding:0;overflow:hidden;background:#0b0e14;cursor:pointer;color:var(--text);text-align:left}
.cand img{width:96px;height:66px;object-fit:cover;display:block}
.cand span{display:block;padding:4px 5px;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cand.selected{border-color:var(--accent)}
.cand.selected span{color:#ffe2b8}
textarea{width:100%;background:#0e131b;border:1px solid var(--line);color:var(--text);border-radius:6px;padding:7px;font:inherit;resize:vertical;min-height:54px}
.issues{margin:0;padding-left:16px;color:#ffc9a8;font-size:12px}
.actions{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
.decision{font-size:12px;margin-top:8px;color:#ffe1bb}
.hint{color:var(--muted);font-size:11px;margin-top:10px}
</style>
</head>
<body>
<div id="app">
  <div id="bar">
    <h1>Storyboard Canvas</h1>
    <div class="stat" id="stat"></div>
    <button id="zoom-out" title="缩小">−</button>
    <button id="zoom-in" title="放大">＋</button>
    <button id="fit">适配</button>
    <button id="export" class="primary">导出选择 JSON</button>
  </div>
  <div id="main">
    <div id="viewport">
      <div id="canvas"><svg id="edges"></svg></div>
    </div>
    <aside id="inspector">
      <div class="head"><div class="k">选择镜头查看详情</div><div class="t">Storyboard Review</div></div>
      <div class="scroll" id="detail"><div class="hint">拖动画布平移 · 滚轮缩放 · 点击卡片选择镜头 · 在右侧切换候选或标记局部返修 · 导出 JSON 后运行 <code>storyboard-preview apply-selection</code>。</div></div>
    </aside>
  </div>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);
const cards = DATA.cards || [];
const byKey = new Map(cards.map(c => [c.key, c]));
const state = new Map();
for (const c of cards) {
  const sel = (c.candidates || []).find(x => x.selected);
  state.set(c.key, {
    selectedFile: sel ? sel.file : null,
    selectedSha: sel ? sel.sha256 : null,
    decision: 'keep',
    note: ''
  });
}
let activeKey = null;
const viewport = document.getElementById('viewport');
const canvas = document.getElementById('canvas');
const edges = document.getElementById('edges');
const detail = document.getElementById('detail');
let view = {x: 36, y: 36, k: 0.9};
let bounds = {w: 1200, h: 800};

function esc(v) {
  if (v && typeof v === 'object') v = JSON.stringify(v);
  return String(v == null ? '' : v).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

function layout() {
  const CW = 248, CH = 222, GAP = 28, GAPX = 40, GAPY = 22, HEAD = 34, PAD = 18;
  const groups = DATA.groups || [];
  let gx = 16, maxH = 0;
  const positions = new Map();
  for (const g of groups) {
    const keys = g.cards || [];
    const rows = Math.max(1, Math.ceil(keys.length / 2));
    const gh = HEAD + 14 + rows * (CH + GAPY) + PAD;
    g._x = gx; g._y = 16; g._w = PAD * 2 + CW * 2 + GAP; g._h = gh;
    keys.forEach((key, i) => {
      const col = i % 2, row = Math.floor(i / 2);
      positions.set(key, {x: gx + PAD + col * (CW + GAP), y: 16 + HEAD + 12 + row * (CH + GAPY)});
    });
    gx += g._w + GAPX;
    maxH = Math.max(maxH, gh);
  }
  bounds = {w: Math.max(1200, gx + 40), h: Math.max(700, maxH + 64)};
  canvas.style.width = bounds.w + 'px';
  canvas.style.height = bounds.h + 'px';
  edges.setAttribute('width', bounds.w);
  edges.setAttribute('height', bounds.h);
  // group titles
  for (const el of canvas.querySelectorAll('.group-title')) el.remove();
  for (const g of groups) {
    const div = document.createElement('div');
    div.className = 'group-title';
    div.style.left = g._x + 'px'; div.style.top = g._y + 'px'; div.style.width = g._w + 'px';
    const sec = g.planned_seconds != null ? `${g.planned_seconds}s` : '';
    const out = g.output_ok ? '输出有效' : '输出未验';
    div.innerHTML = `<b>${esc(g.id)}</b><span>${esc(g.prompt_file || '')} · ${esc(sec)} · ${esc(out)}</span>`;
    canvas.appendChild(div);
  }
  // cards
  for (const el of canvas.querySelectorAll('.card')) el.remove();
  for (const c of cards) {
    const p = positions.get(c.key) || {x: 16, y: 70};
    const el = document.createElement('div');
    el.className = 'card';
    el.dataset.key = c.key;
    if (c.key === activeKey) el.classList.add('active');
    el.style.left = p.x + 'px'; el.style.top = p.y + 'px';
    const st = state.get(c.key);
    const selCand = (c.candidates || []).find(x => x.file === st.selectedFile);
    const img = selCand ? selCand.url : (c.display ? c.display.url : null);
    const time = c.time && c.time.start != null ? `${c.time.start}s–${c.time.end}s` : '';
    const stateTxt = [c.start_state, c.end_state].filter(Boolean).join(' → ');
    el.innerHTML = `<div class="thumb">
      ${img ? `<img src="${esc(img)}" loading="lazy" alt="${esc(c.key)}">` : `<div class="empty">未生成静帧</div>`}
      <span class="badge ${esc(c.badge.code)}">${esc(c.badge.label)}</span>
      ${st.decision === 'rework' ? `<span class="badge rework">返修</span>` : ''}
    </div>
    <div class="body">
      <div class="title">${esc(c.shot_id)} · ${esc(c.label)}</div>
      <div class="meta">${esc(time)}${c.subject ? ' · ' + esc(c.subject) : ''}${stateTxt ? ' · ' + esc(stateTxt) : ''}</div>
      <div class="strategy">${c.generation_strategy ? esc(c.generation_strategy) : (c.prompt_anchor ? '提示词锚点 ✓' : '提示词锚点待核')}${c.keyframe_selected ? ' · 关键帧参考' : ''}</div>
    </div>`;
    el.addEventListener('click', ev => { ev.stopPropagation(); selectCard(c.key); });
    canvas.appendChild(el);
  }
  // timeline edges within each job
  while (edges.firstChild) edges.removeChild(edges.firstChild);
  for (const g of groups) {
    const keys = g.cards || [];
    for (let i = 0; i + 1 < keys.length; i++) {
      const a = positions.get(keys[i]), b = positions.get(keys[i + 1]);
      if (!a || !b) continue;
      const ca = byKey.get(keys[i + 1]);
      const continued = !!(ca && ca.continued_from);
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      const x1 = a.x + 248, y1 = a.y + 90, x2 = b.x, y2 = b.y + 90;
      const d = (Math.abs(y1 - y2) < 4) ? `M ${x1} ${y1} L ${x2} ${y2}` :
        `M ${x1} ${y1} C ${x1 + 26} ${y1}, ${x2 - 26} ${y2}, ${x2} ${y2}`;
      line.setAttribute('d', d);
      line.setAttribute('fill', 'none');
      line.setAttribute('stroke', continued ? '#55d68b' : '#40526a');
      line.setAttribute('stroke-width', continued ? '2' : '1.4');
      if (continued) line.setAttribute('stroke-dasharray', '5 4');
      edges.appendChild(line);
    }
  }
  applyView();
}

function applyView() {
  canvas.style.transform = `translate(${view.x}px,${view.y}px) scale(${view.k})`;
}

function fit() {
  const r = viewport.getBoundingClientRect();
  const k = Math.min(1, Math.max(0.15, Math.min((r.width - 40) / bounds.w, (r.height - 40) / bounds.h)));
  view = {k, x: 20, y: 20};
  applyView();
}

function selectCard(key) {
  activeKey = key;
  for (const el of canvas.querySelectorAll('.card')) el.classList.toggle('active', el.dataset.key === key);
  renderInspector();
}

function candFor(c, st) {
  return (c.candidates || []).find(x => x.file === st.selectedFile) || null;
}

function renderInspector() {
  if (!activeKey) return;
  const c = byKey.get(activeKey);
  const st = state.get(activeKey);
  if (!c) return;
  const sel = candFor(c, st);
  const img = sel ? sel.url : (c.display ? c.display.url : null);
  const time = c.time && c.time.start != null ? `${c.time.start}s – ${c.time.end}s` : '—';
  const issues = (c.issues || []).map(x => `<li>${esc(x)}</li>`).join('');
  const cands = (c.candidates || []).map((x, i) => `<button class="cand ${x.file === st.selectedFile ? 'selected' : ''}" data-cand="${esc(x.file)}" title="${esc(x.file)}">
    <img src="${esc(x.url)}" alt="候选 ${i + 1}"><span>候选 ${i + 1}${x.selected ? ' · 原选' : ''}</span></button>`).join('');
  detail.innerHTML = `<div class="head" style="padding:0 0 10px;border:0">
      <div class="k">${esc(c.key)}</div><div class="t" style="font-size:15px">${esc(c.shot_id)} · ${esc(c.label)}</div>
    </div>
    <div class="big">${img ? `<img src="${esc(img)}" alt="${esc(c.key)}">` : '<span class="hint">该镜头还没有渲染静帧</span>'}</div>
    <div class="section"><h3>镜头设计</h3><div class="kv">
      <div class="k">时间</div><div class="v">${esc(time)}</div>
      <div class="k">提示词</div><div class="v">${esc(c.prompt_file || '—')}${c.prompt_anchor === false ? '（缺锚点）' : ''}</div>
      <div class="k">生成策略</div><div class="v">${esc(c.generation_strategy || '—')}</div>
      <div class="k">摄影机</div><div class="v">${esc(c.camera || '—')}</div>
      <div class="k">构图/调度</div><div class="v">${esc(c.composition || '—')}</div>
      <div class="k">主体/空间</div><div class="v">${esc(c.subject || '—')}</div>
      <div class="k">起始状态</div><div class="v">${esc(c.start_state || '—')}</div>
      <div class="k">结束状态</div><div class="v">${esc(c.end_state || '—')}</div>
      <div class="k">交接点</div><div class="v">${esc(c.handoff_point || '—')}</div>
      <div class="k">入点</div><div class="v">${esc(c.transition_in || '—')}${c.transition_note ? ' · ' + esc(c.transition_note) : ''}${c.cut_reason_in ? ' · ' + esc(c.cut_reason_in) : ''}</div>
      <div class="k">状态</div><div class="v">${esc(c.badge.label)}${c.keyframe_selected ? ' · H3 软参考' : ''}${c.continued_from ? ' · 承接 ' + esc(c.continued_from) : ''}</div>
    </div></div>
    ${issues ? `<div class="section"><h3>脚本对账问题</h3><ul class="issues">${issues}</ul></div>` : ''}
    <div class="section" ${DATA.lineart ? "hidden" : ""}><h3>候选静帧（${(c.candidates || []).length}）</h3>
      ${cands ? `<div class="cands">${cands}</div>` : '<div class="hint">没有可用候选；先运行 storyboard-preview preview --source still --execute 生成。</div>'}
    </div>
    <div class="section"><h3>局部返修意见</h3>
      <textarea id="rework-note" placeholder="写下这一镜要改什么（构图/表演/连续性/参考图…）">${esc(st.note)}</textarea>
      <div class="actions">
        <button id="btn-select" ${DATA.lineart ? "hidden" : ""}>采用当前候选</button>
        <button id="btn-rework" class="danger">标记局部返修</button>
        <button id="btn-reset">恢复未改</button>
      </div>
      <div class="decision" id="decision"></div>
    </div>`;
  for (const b of detail.querySelectorAll('[data-cand]')) {
    b.addEventListener('click', () => {
      const file = b.getAttribute('data-cand');
      const cand = (c.candidates || []).find(x => x.file === file);
      if (!cand) return;
      st.selectedFile = cand.file; st.selectedSha = cand.sha256; st.decision = 'select';
      updateDecision(); renderInspector();
    });
  }
  const note = document.getElementById('rework-note');
  note.addEventListener('input', () => { st.note = note.value; });
  document.getElementById('btn-select').addEventListener('click', () => {
    if (!st.selectedFile) return;
    st.decision = 'select'; updateDecision();
  });
  document.getElementById('btn-rework').addEventListener('click', () => {
    st.decision = 'rework'; st.note = note.value; updateDecision(); layout(); selectCard(activeKey);
  });
  document.getElementById('btn-reset').addEventListener('click', () => {
    const orig = (c.candidates || []).find(x => x.selected);
    st.selectedFile = orig ? orig.file : null;
    st.selectedSha = orig ? orig.sha256 : null;
    st.decision = 'keep'; st.note = '';
    layout(); selectCard(activeKey);
  });
  updateDecision();
  function updateDecision() {
    const el = document.getElementById('decision');
    if (el) el.textContent = st.decision === 'select' ? '决定：采用所选候选（导出后生效）' :
      st.decision === 'rework' ? '决定：标记局部返修（导出后写入返修清单）' : '决定：保持原样';
    layout();
  }
}

function exportSelection() {
  const items = [];
  for (const c of cards) {
    const st = state.get(c.key);
    if (st.decision === 'keep') continue;
    const item = {key: c.key, decision: st.decision, note: st.note || ''};
    if (st.decision === 'select') {
      item.file = st.selectedFile; item.sha256 = st.selectedSha;
    }
    items.push(item);
  }
  const doc = {schema: 'storyboard-selection/v1', project: DATA.project, pack: DATA.pack, items};
  const blob = new Blob([JSON.stringify(doc, null, 2)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'storyboard-selection.json';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// pan / zoom
let drag = null;
viewport.addEventListener('pointerdown', ev => {
  if (ev.button !== 0 || ev.target.closest('.card')) return;
  drag = {x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y};
  viewport.classList.add('dragging');
  viewport.setPointerCapture(ev.pointerId);
});
viewport.addEventListener('pointermove', ev => {
  if (!drag) return;
  view.x = drag.vx + (ev.clientX - drag.x);
  view.y = drag.vy + (ev.clientY - drag.y);
  applyView();
});
function endDrag() { drag = null; viewport.classList.remove('dragging'); }
viewport.addEventListener('pointerup', endDrag);
viewport.addEventListener('pointercancel', endDrag);
viewport.addEventListener('wheel', ev => {
  ev.preventDefault();
  const r = viewport.getBoundingClientRect();
  const mx = ev.clientX - r.left, my = ev.clientY - r.top;
  const factor = ev.deltaY < 0 ? 1.12 : 1 / 1.12;
  const k = Math.min(4, Math.max(0.12, view.k * factor));
  view.x = mx - (mx - view.x) * (k / view.k);
  view.y = my - (my - view.y) * (k / view.k);
  view.k = k;
  applyView();
}, {passive: false});
document.getElementById('zoom-in').addEventListener('click', () => { view.k = Math.min(4, view.k * 1.2); applyView(); });
document.getElementById('zoom-out').addEventListener('click', () => { view.k = Math.max(0.12, view.k / 1.2); applyView(); });
document.getElementById('fit').addEventListener('click', fit);
document.getElementById('export').addEventListener('click', exportSelection);
document.getElementById('stat').textContent = `${DATA.summary.cards} 张卡 · ${DATA.summary.with_image} 张有图 · ${DATA.summary.with_candidates} 张有候选 · ${DATA.approved ? '预演检查通过' : '预演未登记'}`;
layout();
fit();
</script>
</body>
</html>
"""


def build_canvas(root, out=None, pack=None, project=None):
    root = Path(root).resolve()
    target = Path(out).resolve() if out else (root / "previews/storyboard/review/storyboard-canvas.html")
    doc = build_canvas_data(root, project=project, pack=pack, html_dir=target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, ensure_ascii=False).replace("</", "<\\/")
    target.write_text(_HTML.replace("__DATA__", payload), encoding="utf-8")
    return {
        "schema": "storyboard-canvas/v1",
        "status": "READY",
        "canvas": str(target),
        "pack": doc.get("pack"),
        "approved": doc.get("approved"),
        "summary": doc.get("summary"),
        "note": "画布只用于人工查看、选候选与标记返修；导出 JSON 后用 storyboard-preview apply-selection 应用，不签发通过。",
    }


def _candidate_entry(run, file):
    images = run.get("images") if isinstance(run, dict) else []
    for idx, item in enumerate(images or [], 1):
        if isinstance(item, dict) and item.get("file") == file:
            return idx, item
    return None, None


def apply_selection(root, selection_file):
    root = Path(root).resolve()
    selection_file = Path(selection_file).resolve()
    if not selection_file.is_file():
        raise ValueError(f"选择文件不存在：{selection_file}")
    try:
        doc = json.loads(selection_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"选择文件不是有效 JSON：{exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema") != SELECTION_SCHEMA \
            or not isinstance(doc.get("items"), list):
        raise ValueError(f"selection schema 必须为 {SELECTION_SCHEMA} 且包含 items 数组")
    receipt = sp._load_optional_json(root / sp.APPROVED_PATH) or {}
    lineart = receipt.get("asset_kind") == sp.LINEART_ASSET_KIND
    if lineart:
        if not doc.get("pack") or Path(doc["pack"]).resolve() != _latest_pack(root):
            raise ValueError("线稿拼版已变更，请重新打开当前画布")
        drawings = {r.get("key") or sp._key(r["job"], r["shot"]): r for r in receipt["shots"]}
    renders = root / "previews/storyboard/production/renders"
    selected, rework, skipped = [], [], []
    for idx, item in enumerate(doc["items"], 1):
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            raise ValueError(f"items[{idx}] 缺少 key")
        key = item["key"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            raise ValueError(f"items[{idx}] key 不安全：{key!r}")
        decision = item.get("decision")
        if decision == "keep":
            skipped.append({"key": key, "reason": "keep"})
            continue
        if lineart:
            if decision != "rework" or key not in drawings:
                raise ValueError(f"{key}: 线稿只支持对当前镜头提出返修")
            row = drawings[key]
            rework.append({"key": key, "shot_id": row["shot_id"], "sha256": row["sha256"],
                           "note": str(item.get("note") or "").strip()})
            continue
        child = renders / key
        run_path = child / "preview-run.json"
        if not run_path.is_file():
            skipped.append({"key": key, "reason": "缺少 preview-run.json"})
            continue
        run = sp.read_json(run_path)
        if not isinstance(run, dict):
            skipped.append({"key": key, "reason": "preview-run.json 不可读"})
            continue
        if decision == "rework":
            rework.append({"key": key, "note": str(item.get("note") or "").strip()})
            continue
        if decision != "select":
            raise ValueError(f"items[{idx}] decision 只能是 select / rework / keep")
        file = item.get("file")
        if not isinstance(file, str) or not file or Path(file).name != file:
            raise ValueError(f"{key}: file 必须是候选文件名")
        image_path = child / file
        index, cand = _candidate_entry(run, file)
        if index is None or cand is None:
            raise ValueError(f"{key}: {file} 不在该镜头候选列表中")
        if not image_path.is_file():
            raise ValueError(f"{key}: 候选图缺失：{file}")
        actual_sha = sp.sha(image_path)
        if actual_sha != cand.get("sha256"):
            raise ValueError(f"{key}: 候选图缺失或哈希不符：{file}")
        if item.get("sha256") and item["sha256"] != cand.get("sha256"):
            raise ValueError(f"{key}: selection 中的候选哈希与渲染回执不一致")
        old = run.get("selected_candidate") if isinstance(run.get("selected_candidate"), dict) else {}
        run["selected_candidate"] = {
            "file": file,
            "sha256": cand.get("sha256"),
            "index": index,
            "candidates": len(run.get("images") or []),
            "policy": old.get("policy") or ("user_selection" if len(run.get("images") or []) > 1 else "single_output"),
            "selected_by": "storyboard_canvas",
        }
        run_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        selected.append({"key": key, "file": file, "sha256": cand.get("sha256")})
    review_dir = root / "previews/storyboard/review"
    review_dir.mkdir(parents=True, exist_ok=True)
    rework_file = review_dir / "rework.json"
    rework_doc = {"schema": REWORK_SCHEMA, "items": rework,
                  "note": "用 preview --source still --execute --invalidate KEY 局部重渲。"}
    if lineart:
        pending = sp._lineart_rework(root)
        current = {(r["shot_id"], r["sha256"]) for r in drawings.values()}
        updated = {(r["shot_id"], r["sha256"]) for r in rework}
        for (sid, digest), note in pending.items():
            if (sid, digest) in current - updated:
                rework.append({"shot_id": sid, "sha256": digest, "note": note,
                               "key": next(k for k, v in drawings.items() if v["shot_id"] == sid)})
        rework_doc["note"] = "按 shot_id 返回导演母稿检查调度，更新对应线稿资产后重新拼版。"
    sp._atomic_write_json(rework_file, rework_doc)
    result = {
        "schema": "storyboard-selection-apply/v1",
        "status": "APPLIED",
        "selected": selected,
        "rework": [x["key"] for x in rework],
        "skipped": skipped,
        "rework_file": str(rework_file),
    }
    if rework and lineart:
        result["rerender_hint"] = rework_doc["note"]
    elif rework:
        result["rerender_hint"] = ("python scripts/h3av.py image --project <项目根> preview --source still --execute "
                                   + " ".join(f"--invalidate {x['key']}" for x in rework))
    if selected:
        result["repack_hint"] = "preview-run.json 已更新；重新运行 h3av image --project <项目根> preview --source still --execute 以重新拼版并复核确认。"
    return result
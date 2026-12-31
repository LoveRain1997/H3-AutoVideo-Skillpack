"""Asset production decision node for drama projects.

The drama plan (director design) is the source of truth for who appears on
screen, which scene/prop is used and which appearance states are declared.
This module mechanically projects those design facts into visual asset
requirements, matches them against the existing asset registry / manifest /
reference map, and returns the gaps that must be produced or reviewed before
prompt writing or video build.

It intentionally has no second ledger and no approval gate of its own. The
only persisted state is the existing manifest, asset registry and reference
map; ``fulfill`` writes registration and binding through those files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from runtime_paths import read_json, sha256_file, write_json_atomic

DEFAULT_PLAN = "task/drama/drama-plan.json"
DEFAULT_REGISTRY = "task/common/asset-registry.json"
DEFAULT_MANIFEST = "assets/manifest.json"
DEFAULT_REFMAP = "task/reference-map.json"

REFERENCE_ROLES = (
    "identity_costume", "world_master", "environment", "pose_structure",
    "camera_composition", "style", "prop", "opening_hero_keyframe",
    "action_storyboard",
)


def production_authorized_by_default(kind: str, view_role: str | None = None) -> bool:
    """出镜角色身份缺口与场景主视角/反打视角默认自动生成，不逐资产索要授权。

    画面内的人没有身份图就不能进入编译与生成（gate 硬停）；场景双视角是镜头空间的
    基础权威，master（主视角）与 reverse（反打）属于默认资产生产范围，生成它们
    默认视为已授权。场景补充视角（supplement）、道具与状态图仍由导演按需声明，
    需显式 ``--authorized``。不存在用户预览确认阶段：登记状态即正式资产状态。
    本函数是这条策略的唯一权威，CLI 与探针都引用它。
    """
    if kind == "character_identity":
        return True
    # 时间关键帧、多格导演分镜与动作分解宫格由导演设计显式声明，属于正式视觉
    # 规划资产：声明即授权生产，不以用户预览或逐资产确认作为前置条件。
    if kind in ("keyframe", "storyboard_lineart", "action_storyboard"):
        return True
    return kind == "scene_environment" and view_role in ("master", "reverse")

# Defaults mirror IMAGE_GEN.md / asset_canvas.py; they are production defaults,
# not visual direction. The director may override them on the command line.
_KIND_DEFAULTS = {
    "character_identity": {
        "asset_kind": "character_sheet",
        "asset_role": "character_sheet",
        "reference_role": "identity_costume",
        "authority_dimensions": ["identity", "costume", "body_proportion"],
    },
    "character_state": {
        "asset_kind": "character_state",
        "asset_role": "character",
        "reference_role": "identity_costume",
        "authority_dimensions": ["appearance_state"],
    },
    "scene_environment": {
        "asset_kind": "scene_reference",
        "asset_role": "scene_reference",
        "reference_role": "environment",
        "authority_dimensions": ["environment", "lighting_direction", "material"],
    },
    "scene_state": {
        "asset_kind": "scene_state",
        "asset_role": "scene_reference",
        "reference_role": "environment",
        "authority_dimensions": ["scene_state"],
    },
    "prop": {
        "asset_kind": "prop",
        "asset_role": "prop",
        "reference_role": "prop",
        "authority_dimensions": ["prop", "material", "color_palette"],
    },
    "prop_state": {
        "asset_kind": "prop_state",
        "asset_role": "prop",
        "reference_role": "prop",
        "authority_dimensions": ["prop_state"],
    },
    "ensemble": {
        "asset_kind": "ensemble",
        "asset_role": "ensemble",
        "reference_role": "identity_costume",
        "authority_dimensions": ["identity", "staging_blocking"],
    },
    "keyframe": {
        "asset_kind": "still_keyframe",
        "asset_role": "shot_entry",
        "reference_role": "camera_composition",
        "authority_dimensions": ["camera_composition", "staging_blocking"],
    },
    "storyboard_lineart": {
        "asset_kind": "storyboard_lineart",
        "asset_role": "storyboard_lineart",
        "reference_role": "camera_composition",
        "authority_dimensions": ["camera_composition", "staging_blocking"],
    },
    "action_storyboard": {
        "asset_kind": "action_storyboard",
        "asset_role": "action_storyboard",
        "reference_role": "action_storyboard",
        "authority_dimensions": ["action_choreography", "contact_geometry", "staging_blocking"],
    },
}

_REQUEST_KIND_ALIASES = {
    "character": "character_identity",
    "character_identity": "character_identity",
    "character_sheet": "character_identity",
    "character_state": "character_state",
    "appearance_state": "character_state",
    "scene": "scene_environment",
    "scene_reference": "scene_environment",
    "environment": "scene_environment",
    "scene_state": "scene_state",
    "scene_supplement": "scene_environment",
    "prop": "prop",
    "prop_state": "prop_state",
    "ensemble": "ensemble",
    "multi_person": "ensemble",
    "keyframe": "keyframe",
    "still_keyframe": "keyframe",
    "shot_entry": "keyframe",
    "shot_exit": "keyframe",
    "storyboard_lineart": "storyboard_lineart",
    "lineart": "storyboard_lineart",
    "cinematic_storyboard_lineart": "storyboard_lineart",
    "action_storyboard": "action_storyboard",
    "action_previs": "action_storyboard",
    "action_montage": "action_storyboard",
}


def plan_path(root: Path, explicit: str | Path | None = None) -> Path:
    root = Path(root).resolve()
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else root / p
    return root / DEFAULT_PLAN


def load_plan(root: Path, explicit: str | Path | None = None) -> dict:
    path = plan_path(root, explicit)
    doc = read_json(path, None)
    if not isinstance(doc, dict):
        # 非 drama 路线（如 dance / MV）没有 drama-plan：读取同一导演计划根级声明
        # （如 task/storyboard.json 的 lineart_keyframes）与资产登记 requests，
        # 不建立第二套清单或预览回执。
        if explicit is None:
            for rel in ("task/storyboard.json", "master/transfer-plan.json"):
                alt = read_json(root / rel, None)
                if isinstance(alt, dict):
                    out = {"lineart_keyframes": alt.get("lineart_keyframes") or []}
                    return out
            return {}
        raise ValueError(f"drama plan missing or unreadable: {path}")
    return doc


def prompt_slug(requirement_id: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", str(requirement_id)).strip("_")
    return text[:72] or "asset"


def _resolve(root: Path, value: str | Path | None) -> Path | None:
    if not value:
        return None
    p = Path(str(value))
    return p if p.is_absolute() else root / p


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _file_inside(root: Path, rel: str | None) -> tuple[Path | None, str | None]:
    if not rel:
        return None, "missing_path"
    path = _resolve(root, rel)
    if path is None:
        return None, "missing_path"
    try:
        path.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return None, "outside_project"
    if not path.is_file():
        return None, "file_missing"
    return path, None


def _approval_status(entry: dict) -> str:
    value = entry.get("approval")
    if isinstance(value, dict):
        value = value.get("status")
    return str(value or "").strip().lower()


def _normalize_asset(entry: dict, source: str) -> dict | None:
    if not isinstance(entry, dict):
        return None
    aid = entry.get("asset_id") or entry.get("id")
    if not aid:
        return None
    file_rel = entry.get("path") or entry.get("file")
    if isinstance(file_rel, dict):
        file_rel = file_rel.get("path") or file_rel.get("file")
    src = entry.get("source")
    if not file_rel and isinstance(src, str):
        file_rel = src
    image = entry.get("image")
    if not file_rel and isinstance(image, dict):
        file_rel = image.get("path") or image.get("file")
    roles: list[str] = []
    role = entry.get("role")
    if isinstance(role, str) and role:
        roles.append(role)
    for extra in entry.get("roles") or []:
        if isinstance(extra, str) and extra and extra not in roles:
            roles.append(extra)
    row = {
        "asset_id": str(aid),
        "file": str(file_rel) if file_rel else None,
        "sha256": entry.get("sha256"),
        "kind": entry.get("kind") or entry.get("asset_type"),
        "asset_type": entry.get("asset_type") or entry.get("kind"),
        "owner_id": entry.get("owner_id") or entry.get("owner"),
        "character_id": entry.get("character_id"),
        "scene_id": entry.get("scene_id"),
        "roles": roles,
        "state_key": entry.get("state_key"),
        "state_family": entry.get("state_family"),
        "variant_of": entry.get("variant_of"),
        "canonical_asset_id": entry.get("canonical_asset_id"),
        "status": entry.get("status"),
        "approval": _approval_status(entry),
        "effective_scope": list(entry.get("effective_scope") or []) if isinstance(entry.get("effective_scope"), list) else entry.get("effective_scope"),
        "scope": entry.get("scope"),
        "reference_label": entry.get("label"),
        "reference_id": entry.get("reference_id"),
        "view_role": entry.get("view_role"),
        "view_id": entry.get("view_id"),
        "viewpoint": entry.get("viewpoint"),
        "derived_from": entry.get("derived_from"),
        "sources": [source],
    }
    return row


def _registry_entries(doc: dict) -> list[dict]:
    if not isinstance(doc, dict):
        return []
    rows = [a for a in (doc.get("assets") or []) if isinstance(a, dict)]
    # Legacy asset-registry buckets (characters/locations/props) are accepted
    # only as evidence of an existing file; they are not guessed into owners.
    for bucket, kind in (("characters", "character"), ("locations", "scene"), ("props", "prop")):
        for item in doc.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            image = item.get("image") if isinstance(item.get("image"), dict) else {}
            aid = item.get("asset_id") or item.get("id")
            if not aid:
                continue
            row = dict(item)
            row.setdefault("kind", kind)
            row.setdefault("asset_type", kind)
            row.setdefault("path", image.get("path") or item.get("file"))
            row.setdefault("status", item.get("status") or ("active" if image else None))
            row.setdefault("approval", item.get("approval") or image.get("status"))
            rows.append(row)
    return rows


def _load_layers(root: Path, plan: dict) -> dict:
    root = Path(root).resolve()
    registry_rel = plan.get("asset_registry_ref") or DEFAULT_REGISTRY
    registry_path = _resolve(root, registry_rel) or root / DEFAULT_REGISTRY
    manifest_path = root / DEFAULT_MANIFEST
    ref_rel = plan.get("reference_registry_ref") or DEFAULT_REFMAP
    refmap_path = _resolve(root, ref_rel) or root / DEFAULT_REFMAP
    registry_doc = read_json(registry_path, {}) if registry_path.is_file() else {}
    registry_doc = registry_doc if isinstance(registry_doc, dict) else {}
    manifest_doc = read_json(manifest_path, {}) if manifest_path.is_file() else {}
    manifest_doc = manifest_doc if isinstance(manifest_doc, dict) else {}
    refmap_doc = read_json(refmap_path, {}) if refmap_path.is_file() else {}
    refmap_doc = refmap_doc if isinstance(refmap_doc, dict) else {}
    return {
        "root": root,
        "registry_rel": _rel(root, registry_path),
        "registry_path": registry_path,
        "registry_doc": registry_doc,
        "registry_is_manifest": registry_path.resolve() == manifest_path.resolve(),
        "manifest_path": manifest_path,
        "manifest_doc": manifest_doc,
        "refmap_rel": _rel(root, refmap_path),
        "refmap_path": refmap_path,
        "refmap_doc": refmap_doc,
        "requests": [r for r in (registry_doc.get("requests") or []) if isinstance(r, dict)],
    }


def _build_index(root: Path, plan: dict, layers: dict | None = None) -> tuple[dict[str, dict], dict]:
    layers = layers or _load_layers(root, plan)
    root = Path(root).resolve()
    index: dict[str, dict] = {}

    def merge(entry: dict, source: str) -> None:
        row = _normalize_asset(entry, source)
        if not row:
            return
        cur = index.get(row["asset_id"])
        if cur is None:
            cur = {k: None for k in row}
            cur["roles"] = []
            cur["sources"] = []
            index[row["asset_id"]] = cur
        for key, value in row.items():
            if key == "sources":
                continue
            if key == "roles":
                for role in value:
                    if role not in cur["roles"]:
                        cur["roles"].append(role)
                continue
            if value in (None, "", []):
                continue
            if key == "owner_id" and cur.get("owner_id") and cur["owner_id"] != value:
                cur.setdefault("owner_conflicts", []).append(str(value))
                continue
            if cur.get(key) in (None, "", []):
                cur[key] = value
            elif key in ("file", "status", "approval") and source == "registry":
                # Registry metadata is authoritative over manifest defaults.
                cur[key] = value
        for source_name in row["sources"]:
            if source_name not in cur["sources"]:
                cur["sources"].append(source_name)

    for entry in layers["manifest_doc"].get("assets") or []:
        merge(entry, "manifest")
    for entry in _registry_entries(layers["registry_doc"]):
        merge(entry, "registry")
    for entry in layers["refmap_doc"].get("assets") or []:
        merge(entry, "reference-map")
    for rec in index.values():
        file_path, error = _file_inside(root, rec.get("file"))
        rec["file_error"] = error
        rec["file_exists"] = file_path is not None
        rec["sha_match"] = True
        if file_path is not None and rec.get("sha256"):
            try:
                rec["sha_match"] = sha256_file(file_path) == rec["sha256"]
            except OSError:
                rec["sha_match"] = False
        if rec.get("owner_id") is None and rec.get("character_id"):
            rec["owner_id"] = rec["character_id"]
    return index, layers


def _roles(rec: dict) -> list[str]:
    return [str(r) for r in (rec.get("roles") or []) if r]


def _owners(rec: dict) -> set[str]:
    out = set()
    for key in ("owner_id", "character_id"):
        if rec.get(key):
            out.add(str(rec[key]))
    return out


def _file_ok(rec: dict) -> bool:
    return bool(rec.get("file_exists")) and rec.get("sha_match", True) is not False


def _scope_values(rec: dict) -> list[str]:
    values: list[str] = []
    eff = rec.get("effective_scope")
    if isinstance(eff, list):
        values.extend(str(x) for x in eff if x)
    elif isinstance(eff, str) and eff:
        values.append(eff)
    scope = rec.get("scope")
    if isinstance(scope, str) and scope:
        values.append(scope)
    return values


def _scope_hits_any(rec: dict, job_ids: set[str], scene_id: str | None) -> bool:
    tokens = set(job_ids)
    if scene_id:
        tokens.update({scene_id, f"scene:{scene_id}"})
    for value in _scope_values(rec):
        if value in ("all", "全片", "*"):
            return True
        if value in tokens:
            return True
        if value.startswith("job:") and value[4:] in tokens:
            return True
        if value.startswith("scene:") and scene_id and value[6:] == scene_id:
            return True
        # Human-readable scope prose is matched only as exact tokens above;
        # no keyword or substring guessing.
    return False


def _state_scope_tokens(scene_id: str | None, job_id: str | None) -> list[str]:
    out = []
    if scene_id:
        out.append(scene_id)
    if job_id:
        out.append(job_id)
    return out


def _job_views(plan: dict | None) -> dict[str, dict]:
    """Project per-Job cast, shots, scene and declared assets from the plan."""
    if not isinstance(plan, dict):
        return {}
    out: dict[str, dict] = {}
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_id = scene.get("scene_id")
        shots = [s for s in (scene.get("shots") or []) if isinstance(s, dict)]
        shots_by_id = {s.get("shot_id"): s for s in shots if s.get("shot_id")}
        blocking = scene.get("blocking") or {}
        scene_props = set()
        for prop in blocking.get("prop_states") or []:
            if isinstance(prop, dict) and prop.get("asset_id"):
                scene_props.add(str(prop["asset_id"]))
        timeline = scene.get("scene_timeline") or {}
        comp_events = [e for e in (timeline.get("composition_events") or []) if isinstance(e, dict)]
        for job in scene.get("jobs") or []:
            if not isinstance(job, dict) or not job.get("job_id"):
                continue
            jid = str(job["job_id"])
            shot_ids = [str(s) for s in (job.get("shot_refs") or []) if isinstance(s, str)]
            if not shot_ids and job.get("shot_id"):
                shot_ids = [str(job["shot_id"])]
            job_shots = [shots_by_id[s] for s in shot_ids if s in shots_by_id]
            declared_views: set[str] = set()
            for shot in job_shots:
                for raw_view in (shot.get("scene_views") or []):
                    token = str(raw_view or "").strip()
                    if token:
                        declared_views.add(token)
            if not declared_views:
                declared_views = {"master"}
            has_frame_decl = any(
                "frame_subjects" in ((s.get("composition") or {}) if isinstance(s.get("composition"), dict) else {})
                for s in job_shots
            )
            chars: set[str] = set()
            if has_frame_decl:
                for shot in job_shots:
                    comp = shot.get("composition") or {}
                    chars.update(str(c) for c in (comp.get("frame_subjects") or []) if c)
                rng = job.get("scene_time_range")
                if isinstance(rng, list) and len(rng) == 2:
                    start, end = rng[0], rng[1]
                    for ev in comp_events:
                        try:
                            a, b = ev.get("start"), ev.get("end")
                            if a is not None and b is not None and float(a) < float(end) and float(b) > float(start):
                                chars.update(str(c) for c in (ev.get("frame_subjects") or []) if c)
                        except (TypeError, ValueError):
                            continue
            props = set(scene_props)
            state_ids: set[str] = set()
            visual_state_ids: dict[str, str] = {}
            rng = job.get("scene_time_range")
            for row in blocking.get("state_timeline") or []:
                if not isinstance(row, dict):
                    continue
                at = row.get("at")
                in_job = True
                if isinstance(rng, list) and len(rng) == 2 and isinstance(at, (int, float)):
                    in_job = float(at) <= float(rng[1]) + 1e-6
                if not in_job:
                    continue
                for person in row.get("characters") or []:
                    if not isinstance(person, dict):
                        continue
                    cid = str(person.get("character_id") or "")
                    if cid:
                        chars.add(cid)
                    for aid in person.get("appearance_state_asset_ids") or []:
                        if aid:
                            state_ids.add(str(aid))
                for prop in row.get("props") or []:
                    if not isinstance(prop, dict):
                        continue
                    pid = str(prop.get("asset_id") or "")
                    vsid = prop.get("visual_state_asset_id")
                    if pid:
                        props.add(pid)
                    if pid and vsid:
                        visual_state_ids[str(vsid)] = pid
            out[jid] = {
                "job_id": jid,
                "scene_id": str(scene_id) if scene_id else None,
                "shot_ids": shot_ids,
                "characters": chars,
                "props": props,
                "location_asset_id": scene.get("location_asset_id"),
                "scene_views": sorted(declared_views),
                "state_ids": state_ids,
                "visual_state_ids": visual_state_ids,
                "scene_has_frame_subjects": any(
                    "frame_subjects" in ((s.get("composition") or {}) if isinstance(s.get("composition"), dict) else {})
                    for s in shots
                ),
            }
    return out


def _defaults(kind: str, overrides: dict | None = None) -> dict:
    base = dict(_KIND_DEFAULTS.get(kind) or _KIND_DEFAULTS["prop"])
    if overrides:
        base.update({k: v for k, v in overrides.items() if v not in (None, "")})
    return base


def _requirement(req_id: str, kind: str, **fields) -> dict:
    defaults = _defaults(kind, fields.pop("defaults", None))
    row = {
        "requirement_id": req_id,
        "kind": kind,
        "owner_id": fields.pop("owner_id", None),
        "asset_id": fields.pop("asset_id", None),
        "state_key": fields.pop("state_key", None),
        "why": fields.pop("why", ""),
        "jobs": sorted(set(str(x) for x in fields.pop("jobs", []) if x)),
        "scenes": sorted(set(str(x) for x in fields.pop("scenes", []) if x)),
        "shots": sorted(set(str(x) for x in fields.pop("shots", []) if x)),
        **defaults,
    }
    row.update(fields)
    if row.get("asset_id"):
        row["prompt_file"] = f"assets/prompts/{prompt_slug(req_id)}.txt"
    return row


def _role_matches_identity(rec: dict) -> bool:
    roles = _roles(rec)
    if roles:
        return any(r.startswith("identity") for r in roles)
    kind = str(rec.get("asset_type") or rec.get("kind") or "").lower()
    return kind in ("character", "character_sheet", "character_identity", "character_design", "turnaround")


def _scope_covers(rec: dict, job_ids: set[str], scene_id: str | None) -> bool:
    # Unscoped legacy entries are resolved by build's legacy join; only an
    # explicitly scoped entry must name one of the jobs/scene it is needed for.
    return not _scope_values(rec) or _scope_hits_any(rec, job_ids, scene_id)


def _identity_matches(index: dict[str, dict], cid: str,
                      job_ids: set[str] | None = None, scene_id: str | None = None) -> tuple[list[str], list[str]]:
    matched, reasons = [], []
    for rec in index.values():
        if cid not in _owners(rec):
            continue
        aid = rec["asset_id"]
        if not _file_ok(rec):
            reasons.append(f"{aid}:{rec.get('file_error') or 'file_invalid'}")
            continue
        if not _role_matches_identity(rec):
            reasons.append(f"{aid}:non_identity_role")
            continue
        if rec.get("state_key") not in (None, "", "base"):
            reasons.append(f"{aid}:state_only")
            continue
        if job_ids is not None and not _scope_covers(rec, job_ids, scene_id):
            reasons.append(f"{aid}:scope_miss")
            continue
        matched.append(aid)
    return sorted(matched), sorted(reasons)


def _identity_reference_images(index: dict[str, dict], cid: str) -> list[str]:
    matched, _ = _identity_matches(index, cid)
    out = []
    for aid in matched:
        rel = index[aid].get("file")
        if rel and rel not in out:
            out.append(rel)
    return out


def _scene_matches(index: dict[str, dict], scene_id: str | None, location_id: str | None,
                   job_ids: set[str], view_role: str = "master",
                   view_id: str | None = None) -> tuple[list[str], list[str]]:
    """Match same-scene environment assets for one view role.

    A scene has one environment requirement per required view role
    (master always; reverse / supplement only when a Shot declares them).
    Assets without ``view_role`` never satisfy a view requirement — the role is
    the formal semantic, never inferred from file names.
    """
    matched, reasons = [], []
    for rec in index.values():
        aid = rec["asset_id"]
        owners = _owners(rec)
        role_hit = any(r in ("environment", "world_master") for r in _roles(rec))
        owner_hit = bool(scene_id and scene_id in owners) or bool(location_id and aid == location_id)
        scope_hit = role_hit and _scope_hits_any(rec, job_ids, scene_id)
        if not (owner_hit or scope_hit):
            continue
        if rec.get("view_role") != view_role or (
                view_role == "supplement"
                and (rec.get("view_id") or "") != (view_id or "")):
            reasons.append(f"{aid}:view_role_mismatch")
            continue
        if not _file_ok(rec):
            reasons.append(f"{aid}:{rec.get('file_error') or 'file_invalid'}")
            continue
        if not _scope_covers(rec, job_ids, scene_id):
            reasons.append(f"{aid}:scope_miss")
            continue
        if _roles(rec) and not role_hit and not owner_hit:
            reasons.append(f"{aid}:non_environment_role")
            continue
        matched.append(aid)
    return sorted(matched), sorted(reasons)


def _prop_matches(index: dict[str, dict], prop_id: str,
                  job_ids: set[str] | None = None, scene_id: str | None = None) -> tuple[list[str], list[str]]:
    matched, reasons = [], []
    for rec in index.values():
        if rec["asset_id"] != prop_id and prop_id not in _owners(rec):
            continue
        if not _file_ok(rec):
            reasons.append(f"{rec['asset_id']}:{rec.get('file_error') or 'file_invalid'}")
            continue
        if job_ids is not None and not _scope_covers(rec, job_ids, scene_id):
            reasons.append(f"{rec['asset_id']}:scope_miss")
            continue
        if rec.get("state_key") not in (None, "", "base"):
            continue
        matched.append(rec["asset_id"])
    return sorted(matched), sorted(reasons)


def _state_matches(index: dict[str, dict], asset_id: str, owner: str,
                   *, expect_kind: str) -> tuple[list[str], str | None, str]:
    """Return (matched, gap, action) for a declared visual-state asset."""
    rec = index.get(asset_id)
    if rec is None:
        return [], "unregistered_visual_state_asset", "generate"
    if not rec.get("file_exists"):
        return [], f"file_missing:{rec.get('file_error') or 'missing'}", "generate"
    if rec.get("sha_match", True) is False:
        return [], "file_hash_mismatch", "review"
    owners = {str(rec.get("owner_id"))} if rec.get("owner_id") else set()
    if owner not in owners:
        return [], f"owner_mismatch:{rec.get('owner_id')!r}", "review"
    if rec.get("status") != "active":
        return [], f"not_active:{rec.get('status')!r}", "review"
    if rec.get("approval") != "approved":
        return [], f"not_approved:{rec.get('approval') or 'none'}", "review"
    return [asset_id], None, ""


def _scene_view_specs(scene: dict) -> list[tuple[str, str | None]]:
    """View roles a scene needs: master always; reverse / supplement only when
    declared by at least one Shot (``shot.scene_views``)."""
    declared: set[str] = set()
    for shot in scene.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        for raw in shot.get("scene_views") or []:
            token = str(raw or "").strip()
            if token:
                declared.add(token)
    specs: list[tuple[str, str | None]] = [("master", None)]
    if "reverse" in declared:
        specs.append(("reverse", None))
    for token in sorted(t for t in declared if t.startswith("supplement:")):
        view_id = token.split(":", 1)[1].strip()
        if view_id:
            specs.append(("supplement", view_id))
    return specs


def _derived_changes(index: dict[str, dict], matched_ids: list[str]) -> list[dict]:
    """Dependency fact only: a derived view's base asset content changed since
    derivation. Never a gate and never auto-invalidates; the director decides."""
    out: list[dict] = []
    for aid in matched_ids:
        rec = index.get(aid) or {}
        df = rec.get("derived_from")
        if not isinstance(df, dict):
            continue
        base_id = str(df.get("asset_id") or "")
        base_sha = str(df.get("sha256") or "")
        parent = index.get(base_id)
        current = (parent or {}).get("sha256")
        if not parent or not current or (base_sha and str(current) != base_sha):
            out.append({"asset_id": aid, "derived_from": base_id,
                        "base_sha256": base_sha,
                        "current_sha256": current})
    return out


def derive_requirements(root: Path, plan: dict | None = None) -> dict:
    """Derive visual asset requirements and coverage from the director plan."""
    root = Path(root).resolve()
    plan = plan if plan is not None else load_plan(root)
    layers = _load_layers(root, plan)
    index, layers = _build_index(root, plan, layers)
    views = _job_views(plan)
    if not views and not layers.get("requests") and not (plan.get("lineart_keyframes") or plan.get("scenes")):
        return {"schema_version": "drama-asset-production/v1", "status": "NOT_APPLICABLE",
                "requirements": [], "gaps": [], "layers": layers}

    chars: dict[str, dict] = {}
    props: dict[str, dict] = {}
    scenes: dict[str, dict] = {}
    for jid, view in views.items():
        sid = view.get("scene_id")
        if sid:
            entry = scenes.setdefault(sid, {"scene_id": sid, "location_asset_id": view.get("location_asset_id"),
                                            "jobs": set(), "shots": set()})
            entry["jobs"].add(jid)
            entry["shots"].update(view.get("shot_ids") or [])
        for cid in view.get("characters") or []:
            entry = chars.setdefault(cid, {"owner_id": cid, "jobs": set(), "scenes": set(), "shots": set()})
            entry["jobs"].add(jid)
            if sid:
                entry["scenes"].add(sid)
            entry["shots"].update(view.get("shot_ids") or [])
        for pid in view.get("props") or []:
            entry = props.setdefault(pid, {"owner_id": pid, "jobs": set(), "scenes": set(), "shots": set()})
            entry["jobs"].add(jid)
            if sid:
                entry["scenes"].add(sid)
            entry["shots"].update(view.get("shot_ids") or [])

    requirements: list[dict] = []

    # 1. Character identity: only characters that actually appear on screen
    #    (or, for legacy plans without frame_subjects, appear in handoffs).
    for cid in sorted(chars):
        info = chars[cid]
        scene_ref = next(iter(info["scenes"])) if len(info["scenes"]) == 1 else None
        matched, reasons = _identity_matches(index, cid, info["jobs"], scene_ref)
        target = cid if cid.startswith("CHAR-") else f"CHAR-{cid}"
        req = _requirement(
            f"character_identity:{cid}", "character_identity", owner_id=cid,
            asset_id=target,
            why="角色在画面中出场，需要唯一身份/服装视觉权威；后续换装/受伤等以状态资产派生，不另建身份。",
            jobs=info["jobs"], scenes=info["scenes"], shots=info["shots"],
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=None if matched else ("no_identity_asset" if not reasons else "identity_asset_unusable"),
                   gap_detail=reasons, action="" if matched else "generate")
        requirements.append(req)

    # 2. Declared character appearance states.
    state_owners: dict[str, str] = {}
    for scene in plan.get("scenes") or []:
        for row in (scene.get("blocking") or {}).get("state_timeline") or []:
            for person in row.get("characters") or []:
                cid = str(person.get("character_id") or "")
                for aid in person.get("appearance_state_asset_ids") or []:
                    if cid and aid:
                        state_owners[str(aid)] = cid
    state_meta: dict[tuple[str, str], dict] = {}
    for jid, view in views.items():
        sid = view.get("scene_id")
        for aid in sorted(view.get("state_ids") or []):
            owner = state_owners.get(aid)
            if not owner:
                continue
            info = state_meta.setdefault((owner, aid), {"jobs": set(), "scenes": set(), "shots": set()})
            info["jobs"].add(jid)
            if sid:
                info["scenes"].add(sid)
            info["shots"].update(view.get("shot_ids") or [])
    for owner, aid in sorted(state_meta):
        info = state_meta[(owner, aid)]
        matched, gap, action = _state_matches(index, aid, owner, expect_kind="character_state")
        req = _requirement(
            f"character_state:{owner}:{aid}", "character_state", owner_id=owner,
            asset_id=aid, state_key=aid,
            why="导演在视觉状态快照中声明了该角色的外观状态资产，必须已登记、active、获批且文件存在。",
            jobs=info["jobs"], scenes=info["scenes"], shots=info["shots"],
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=gap, action=action)
        if not matched:
            req["reference_images"] = _identity_reference_images(index, owner)
        requirements.append(req)

    # 3. Scene / location environment — one requirement per declared view role.
    #    master is always required (studio base); reverse / supplement only when
    #    at least one Shot declares them through ``shot.scene_views``.
    for sid in sorted(scenes):
        info = scenes[sid]
        scene_obj = next((s for s in (plan.get("scenes") or []) if str(s.get("scene_id")) == sid), {})
        loc = info.get("location_asset_id") or scene_obj.get("location_asset_id")
        base_target = loc or f"SCN-{sid}"
        master_matched, _ = _scene_matches(index, sid, loc, info["jobs"], "master")
        master_files = [index[a]["file"] for a in master_matched
                        if a in index and index[a].get("file")]
        for view_role, view_id in _scene_view_specs(scene_obj):
            matched, reasons = _scene_matches(index, sid, loc, info["jobs"], view_role, view_id)
            if view_role == "master":
                req_id, target = f"scene:{sid}:environment:master", base_target
                why = "场景主视角权威：锁定空间结构、材质与环境光；空镜不带人物和文字。"
            elif view_role == "reverse":
                req_id, target = f"scene:{sid}:environment:reverse", f"{base_target}-REV"
                why = "同一场景的反打视角：补全主视角未覆盖的反向空间，继承世界布局、材质与光源世界位置。"
            else:
                req_id = f"scene:{sid}:environment:supplement:{view_id}"
                target = f"{base_target}-SUP-{view_id}"
                why = "同一场景的补充视角：补全镜头声明的特定盲区，继承世界布局、材质与光源世界位置。"
            req = _requirement(
                req_id, "scene_environment", owner_id=sid, asset_id=target,
                view_role=view_role, why=why,
                jobs=info["jobs"], scenes=[sid], shots=info["shots"],
            )
            if view_id:
                req["view_id"] = view_id
            if view_role != "master":
                req["reference_asset_ids"] = list(master_matched)
                req["reference_images"] = list(master_files)
                req["depends_on_requirement_id"] = f"scene:{sid}:environment:master"
            req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                       gap=None if matched else ("no_scene_asset" if not reasons else "scene_asset_unusable"),
                       gap_detail=reasons, action="" if matched else "generate")
            changed = _derived_changes(index, matched) if matched else []
            if changed:
                req["derived_changed"] = changed
            requirements.append(req)

    # 4. Props.
    for pid in sorted(props):
        info = props[pid]
        scene_ref = next(iter(info["scenes"])) if len(info["scenes"]) == 1 else None
        matched, reasons = _prop_matches(index, pid, info["jobs"], scene_ref)
        req = _requirement(
            f"prop:{pid}:visual", "prop", owner_id=pid, asset_id=pid,
            why="道具跨镜头需要保持外形、材质与尺度权威。",
            jobs=info["jobs"], scenes=info["scenes"], shots=info["shots"],
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=None if matched else ("no_prop_asset" if not reasons else "prop_asset_unusable"),
                   gap_detail=reasons, action="" if matched else "generate")
        requirements.append(req)

    # 5. Declared prop visual states.
    prop_state_meta: dict[tuple[str, str], dict] = {}
    for jid, view in views.items():
        sid = view.get("scene_id")
        for vsid, pid in sorted((view.get("visual_state_ids") or {}).items()):
            info = prop_state_meta.setdefault((pid, vsid), {"jobs": set(), "scenes": set(), "shots": set()})
            info["jobs"].add(jid)
            if sid:
                info["scenes"].add(sid)
            info["shots"].update(view.get("shot_ids") or [])
    for pid, vsid in sorted(prop_state_meta):
        info = prop_state_meta[(pid, vsid)]
        matched, gap, action = _state_matches(index, vsid, pid, expect_kind="prop_state")
        req = _requirement(
            f"prop_state:{pid}:{vsid}", "prop_state", owner_id=pid, asset_id=vsid, state_key=vsid,
            why="状态时间轴声明了道具的持久视觉状态（损坏、变形或外观变化），需要已登记的正式状态资产。",
            jobs=info["jobs"], scenes=info["scenes"], shots=info["shots"],
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=gap, action=action)
        if not matched:
            scene_ref = next(iter(info["scenes"])) if len(info["scenes"]) == 1 else None
            base, _ = _prop_matches(index, pid, info["jobs"], scene_ref)
            req["reference_images"] = [index[a]["file"] for a in base if index[a].get("file")]
        requirements.append(req)

    # 5b. Director-declared multi-panel storyboard lineart and action storyboard
    #     requests come from the existing director plan, never from a preview ledger.
    #     They are matched against the same manifest/registry/reference-map index and
    #     fulfilled through the same ``assets produce/fulfill`` commands as any asset.
    # 多格导演分镜本来就是完整视觉规划资产：不二次拼版，不生成额外展示产物。
    for kf in plan.get("lineart_keyframes") or []:
        if not isinstance(kf, dict) or not kf.get("id") or not kf.get("shot_id"):
            raise ValueError("lineart_keyframes 每条必须是含 id 与锚点 shot_id 的对象")
        if len([p for p in (kf.get("panels") or []) if isinstance(p, dict)]) < 2:
            raise ValueError(f"lineart_keyframes[{kf.get('id')}] 至少需要 2 个有序 panels")
        kid = str(kf["id"])
        shot_id = str(kf["shot_id"])
        job_ids = sorted(jid for jid, view in views.items() if shot_id in (view.get("shot_ids") or []))
        scene_ids = sorted({str(views[j]["scene_id"]) for j in job_ids if views[j].get("scene_id")})
        aid = f"LINEART-{kid}"
        rec = index.get(aid)
        matched = [aid] if rec and _file_ok(rec) and str(rec.get("kind") or rec.get("asset_type") or "") == "storyboard_lineart" else []
        reasons = [] if matched or rec is None else [f"{aid}:{rec.get('file_error') or 'kind_mismatch'}"]
        req = _requirement(
            f"storyboard_lineart:{kid}", "storyboard_lineart", asset_id=aid,
            why=(str(kf.get("purpose") or "").strip() + "；" + str(kf.get("why_text_insufficient") or "").strip()).strip("；"),
            jobs=job_ids, scenes=scene_ids, shots=[shot_id],
            defaults={"shot_id": shot_id, "keyframe_id": kid, "panels": kf.get("panels") or []},
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=None if matched else ("no_lineart_asset" if not reasons else "lineart_asset_unusable"),
                   gap_detail=reasons, action="" if matched else "generate")
        requirements.append(req)

    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        sid = str(scene.get("scene_id") or scene.get("id") or "")
        shots_by_id = {str(s.get("shot_id") or s.get("id")): s
                       for s in (scene.get("shots") or []) if isinstance(s, dict)}
        jobs = [j for j in (scene.get("jobs") or []) if isinstance(j, dict)]
        holders = []
        for job in jobs:
            jid = str(job.get("job_id") or "")
            refs = job.get("shot_refs")
            if isinstance(refs, list) and refs:
                shot_ids = [str(x) for x in refs]
            elif job.get("shot_id"):
                shot_ids = [str(job["shot_id"])]
            else:
                shot_ids = list(shots_by_id)
            holders.append((jid, job, [shots_by_id[x] for x in shot_ids if x in shots_by_id]))
        if not holders:
            holders = [("", scene, [scene] + [s for s in shots_by_id.values()])]
        for jid, job, shot_rows in holders:
            ap_pairs = []
            for holder in [job, scene] + shot_rows:
                ap = holder.get("action_previsualization") if isinstance(holder, dict) else None
                if isinstance(ap, dict) and ap.get("status") == "required":
                    ap_pairs.append(ap)
            if not ap_pairs:
                continue
            moments = []
            for ap in ap_pairs:
                moments.extend(m for m in (ap.get("moments") or []) if isinstance(m, dict))
            if not moments:
                continue
            jid = str(jid or sid)
            aid = f"ACTION-{jid}"
            controls = [str((ap.get("delivery") or {}).get("control") or "storyboard_panels")
                        for ap in ap_pairs if isinstance(ap.get("delivery"), dict)]
            control = "storyboard_panels" if "storyboard_panels" in controls or not controls else controls[0]
            if control not in ("storyboard_panels", "reference_images"):
                control = "storyboard_panels"
            rec = index.get(aid)
            matched = [aid] if rec and _file_ok(rec) and str(rec.get("kind") or rec.get("asset_type") or "") == "action_storyboard" else []
            reasons = [] if matched or rec is None else [f"{aid}:{rec.get('file_error') or 'kind_mismatch'}"]
            req = _requirement(
                f"action_storyboard:{jid}", "action_storyboard", asset_id=aid,
                why="复杂动作镜头需要动作分解宫格作为动作/接触关系软参考：" + "、".join(
                    str(m.get("purpose") or m.get("id") or "") for m in moments[:6]),
                jobs=[jid] if jid else [], scenes=[sid] if sid else [], shots=sorted({
                    str(m.get("shot_id") or m.get("shot") or "") for m in moments
                    if m.get("shot_id") or m.get("shot")}),
                defaults={"keyframe_control": control, "moment_ids": [str(m.get("id") or "") for m in moments]},
            )
            req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                       gap=None if matched else ("no_action_storyboard_asset" if not reasons else "action_storyboard_unusable"),
                       gap_detail=reasons, action="" if matched else "generate")
            requirements.append(req)

    # 6. Director-declared extra requests (ensemble/keyframe/extra state/scene
    #    supplement) live in the same asset-registry file, never a second ledger.
    #    Keyframes, lineart and action storyboards use the same request lane; the
    #    keyframe_* fields travel mechanically into reference-map at fulfill time.
    seen_req_ids = {r["requirement_id"] for r in requirements}
    for i, request in enumerate(layers.get("requests") or []):
        if not isinstance(request, dict):
            continue
        if str(request.get("status") or "").lower() in ("not_required", "skipped"):
            continue
        raw_kind = str(request.get("kind") or request.get("asset_type") or "").lower()
        kind = _REQUEST_KIND_ALIASES.get(raw_kind, raw_kind)
        if kind not in _KIND_DEFAULTS:
            continue
        aid = str(request.get("asset_id") or "").strip()
        rid = str(request.get("requirement_id") or (f"request:{aid}" if aid else f"request:{kind}:{i + 1}"))
        if rid in seen_req_ids:
            continue
        seen_req_ids.add(rid)
        owner = request.get("owner_id")
        jobs = request.get("jobs")
        if isinstance(jobs, str):
            jobs = [jobs]
        if not isinstance(jobs, list):
            jobs = [str(x) for x in (request.get("effective_scope") or []) if isinstance(x, str)]
        matched = []
        gap = "requested_asset_not_registered"
        action = "generate"
        if aid:
            rec = index.get(aid)
            if rec and _file_ok(rec):
                matched = [aid]
                gap, action = None, ""
            elif rec:
                gap = f"file_invalid:{rec.get('file_error') or 'missing'}"
                action = "review"
        defaults = {k: request.get(k) for k in ("asset_kind", "asset_role", "reference_role",
                                                "authority_dimensions") if request.get(k)}
        if kind == "keyframe":
            opening = str(request.get("temporal_role") or "") == "opening_keyframe" or \
                str(request.get("reference_role") or "") == "opening_hero_keyframe"
            if opening and not defaults.get("reference_role"):
                defaults["reference_role"] = "opening_hero_keyframe"
            if opening and not request.get("temporal_role"):
                defaults["temporal_role"] = "opening_keyframe"
            if opening and not request.get("keyframe_control"):
                defaults["keyframe_control"] = "native_keyframe"
            for key in ("shot_id", "keyframe_order", "time_position", "temporal_role",
                        "keyframe_control", "character_id", "instance_id", "instance_kind"):
                if request.get(key) not in (None, "") and key not in defaults:
                    defaults[key] = request.get(key)
        elif kind in ("storyboard_lineart", "action_storyboard"):
            for key in ("shot_id", "keyframe_control", "moment_ids", "panels"):
                if request.get(key) not in (None, "") and key not in defaults:
                    defaults[key] = request.get(key)
        req = _requirement(
            rid, kind, owner_id=owner, asset_id=aid, state_key=request.get("state_key"),
            why=request.get("why") or "导演在资产登记中声明了额外视觉资产需求。",
            jobs=jobs if isinstance(jobs, list) else [], scenes=request.get("scenes") or [],
            shots=request.get("shots") or [],
            defaults=defaults,
        )
        req.update(matched_asset_ids=matched, status="covered" if matched else "gap",
                   gap=gap, action=action)
        if not matched and request.get("reference_asset_ids"):
            req["reference_images"] = [index[a]["file"] for a in request["reference_asset_ids"]
                                       if a in index and index[a].get("file")]
        requirements.append(req)

    gaps = [r for r in requirements if r.get("status") != "covered"]
    summary = {
        "required": len(requirements),
        "covered": len(requirements) - len(gaps),
        "gaps": len(gaps),
        "needs_generation": sum(1 for g in gaps if g.get("action") == "generate"),
        "needs_review": sum(1 for g in gaps if g.get("action") == "review"),
    }
    return {
        "schema_version": "drama-asset-production/v1",
        "status": "READY" if not gaps else "NEEDS_PRODUCTION",
        "summary": summary,
        "requirements": requirements,
        "gaps": gaps,
        "registry": {
            "path": layers["registry_rel"],
            "exists": bool(layers["registry_path"].is_file()),
            "is_manifest": bool(layers["registry_is_manifest"]),
            "request_count": len(layers.get("requests") or []),
        },
        "reference_map": {"path": layers["refmap_rel"], "exists": layers["refmap_path"].is_file()},
    }


def summary(root: Path, plan: dict | None = None) -> dict:
    return derive_requirements(root, plan)


def _find_requirement(doc: dict, requirement_id: str) -> dict:
    for row in doc.get("requirements") or []:
        if row.get("requirement_id") == requirement_id:
            return row
    for row in doc.get("requirements") or []:
        if row.get("asset_id") == requirement_id and row.get("kind") in ("character_state", "prop_state"):
            return row
    raise ValueError(f"unknown asset requirement: {requirement_id!r}")


def _next_picture_label(doc: dict) -> str:
    used = set()
    for row in list(doc.get("assets") or []) + list(doc.get("references") or []):
        label = row.get("label") or row.get("slot") if isinstance(row, dict) else None
        match = re.match(r"^<Picture\s+(\d+)>$", str(label or "").strip())
        if match:
            used.add(int(match.group(1)))
    n = 1
    while n in used:
        n += 1
    return f"<Picture {n}>"


def _default_authority(kind: str, asset_id: str, view_role: str | None = None) -> dict:
    if kind == "character_identity":
        return {
            "controls": ["角色身份、脸部与服装外观以该参考图为准"],
            "preserve": ["同一人物身份", "同一服装结构与配色"],
            "forbid": ["灰棚背景、分格排版与标签文字", "未在服装清单中的配饰"],
        }
    if kind == "character_state":
        return {
            "controls": ["仅改变已授权的外观状态维度，其余身份与服装继承母版"],
            "preserve": ["同一人物身份", "未授权改变的服装结构"],
            "forbid": ["灰棚背景、分格排版与标签文字", "覆盖原始身份权威"],
        }
    if kind in ("scene_environment", "scene_state"):
        if kind == "scene_environment" and view_role == "reverse":
            return {
                "controls": ["该参考图锁定同一场景反向视角可见区域的空间结构、材质与环境光；场景世界布局以导演场景设计为准"],
                "preserve": ["同一场景身份", "导演场景布局在可见区域的一致投影"],
                "forbid": ["画面人物、字幕、水印与品牌标志", "照搬原图机位构图", "把反打做成主视角镜像或改写已确定的场景布局"],
            }
        if kind == "scene_environment" and view_role == "supplement":
            return {
                "controls": ["该参考图锁定同一场景本补充视角可见区域的空间结构、材质与环境光；场景世界布局以导演场景设计为准"],
                "preserve": ["同一场景身份", "导演场景布局在可见区域的一致投影"],
                "forbid": ["画面人物、字幕、水印与品牌标志", "照搬原图机位构图", "改写已确定的场景布局"],
            }
        return {
            "controls": ["场景空间结构、材质与环境光以该参考图为准"],
            "preserve": ["空间结构、材质与主光方向"],
            "forbid": ["画面人物、字幕、水印与品牌标志", "照搬原图机位构图"],
        }
    if kind in ("prop", "prop_state"):
        return {
            "controls": ["道具外形、材质、颜色与尺度以该参考图为准"],
            "preserve": ["道具外形比例、材质与配色"],
            "forbid": ["棚拍背景、品牌标志、文字与线缆", "拟人化身体"],
        }
    if kind == "ensemble":
        return {
            "controls": ["多人空间关系、站位、朝向与视线以该参考图为准"],
            "preserve": ["人物数量与相对站位"],
            "forbid": ["替代个人身份参考图", "文字、水印与界面元素"],
        }
    if kind == "keyframe":
        return {
            "controls": ["该镜头机位、构图与人物调度以该参考图为准"],
            "preserve": ["镜头构图与站位"],
            "forbid": ["覆盖身份/服装/场景权威", "文字、水印与界面元素"],
        }
    if kind == "storyboard_lineart":
        return {
            "controls": ["多格导演分镜只锁定空间调度、机位、构图与人物位置关系"],
            "preserve": ["Panel 顺序、同一空间内的站位与视线关系"],
            "forbid": ["替代人物身份/服装或场景主视角参考", "二次拼版、文字说明、水印与界面元素"],
        }
    if kind == "action_storyboard":
        return {
            "controls": ["动作分解宫格只提供动作顺序、身体力学、间距、轨迹与接触关系"],
            "preserve": ["动作阶段顺序与相邻格接触状态"],
            "forbid": ["替代身份/服装/场景权威", "作为原生首帧或时间码关键帧", "文字说明、水印与界面元素"],
        }
    return {
        "controls": ["按登记用途使用该视觉资产"],
        "preserve": ["资产登记时声明的权威维度"],
        "forbid": ["超出登记范围的外观改动"],
    }


def _upsert_asset(rows: list[dict], entry: dict, key: str = "asset_id") -> dict:
    for row in rows:
        if isinstance(row, dict) and row.get(key) == entry.get(key):
            row.update({k: v for k, v in entry.items() if v is not None})
            return row
    rows.append(entry)
    return entry


def fulfill(root: Path, requirement_id: str, file: str | Path, *, asset_id: str | None = None,
            role: str | None = None, dimensions: list[str] | None = None,
            controls: list[str] | None = None, preserve: list[str] | None = None,
            forbid: list[str] | None = None, approve: bool = False,
            jobs: list[str] | None = None, plan: dict | None = None,
            view_role: str | None = None, view_id: str | None = None,
            viewpoint: dict | None = None) -> dict:
    """Register a chosen asset file and bind it to its derived requirement.

    Writes only to the existing manifest, asset registry and reference map.
    The director decides the image and text; this helper owns the mechanical
    file hash/ID registration, scope, view role/viewpoint metadata, and next
    free Picture label. An already-registered asset's view role is never
    changed here — use :func:`reclassify_view` for that.
    """
    import asset_manager
    root = Path(root).resolve()
    plan = plan if plan is not None else load_plan(root)
    doc = derive_requirements(root, plan)
    req = _find_requirement(doc, requirement_id)
    kind = req["kind"]
    req_view_role, req_view_id = req.get("view_role"), req.get("view_id")
    if kind == "keyframe":
        temporal = str(req.get("temporal_role") or "")
        if temporal not in ("opening_keyframe", "start", "intermediate", "action_peak", "end"):
            raise ValueError("keyframe 资产需在 request 中声明 temporal_role（opening_keyframe/start/intermediate/action_peak/end）")
        control = str(req.get("keyframe_control") or "")
        if control not in ("native_keyframe", "reference_images", "storyboard_panels"):
            raise ValueError("keyframe 资产需声明 keyframe_control（native_keyframe/reference_images/storyboard_panels）")
        if control == "storyboard_panels":
            raise ValueError("storyboard_panels 用于 action_storyboard，不是角色时间关键帧")
        if not req.get("shot_id"):
            raise ValueError("keyframe 资产需声明所属 shot_id")
        order = req.get("keyframe_order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            raise ValueError("keyframe 资产需声明 keyframe_order >= 1 的整数")
        if temporal == "opening_keyframe" and order != 1:
            raise ValueError("opening_keyframe 的 keyframe_order 必须为 1")
        pos = req.get("time_position")
        if pos is not None and (isinstance(pos, bool) or not isinstance(pos, (int, float)) or not 0 <= float(pos) <= 1):
            raise ValueError("keyframe time_position 必须在 0..1")
        if not req.get("reference_role"):
            req["reference_role"] = "opening_hero_keyframe" if temporal == "opening_keyframe" else "camera_composition"
        if temporal == "opening_keyframe":
            req["reference_role"] = role or "opening_hero_keyframe"
    elif kind == "action_storyboard":
        control = str(req.get("keyframe_control") or "")
        if control not in ("storyboard_panels", "reference_images"):
            raise ValueError("action_storyboard 必须声明 keyframe_control=storyboard_panels 或 reference_images")
        for forbidden in ("shot_id", "instance_id", "keyframe_order", "time_position", "temporal_role"):
            if req.get(forbidden) not in (None, ""):
                raise ValueError(f"action_storyboard 不是时间关键帧，不能声明 {forbidden}")
        req["reference_role"] = role or "action_storyboard"
    elif kind == "storyboard_lineart":
        for forbidden in ("shot_id", "instance_id", "keyframe_order", "time_position",
                          "temporal_role", "keyframe_control"):
            # shot_id is requirement metadata for lineart, never a reference-map keyframe field.
            if forbidden != "shot_id" and req.get(forbidden) not in (None, ""):
                raise ValueError(f"storyboard_lineart 不是时间关键帧，不能声明 {forbidden}")
        req["reference_role"] = role or "camera_composition"
    if kind != "scene_environment":
        if view_role or view_id:
            raise ValueError("只有场景环境资产可以声明 view_role / view_id")
        final_view_role, final_view_id = None, None
    else:
        if req_view_role and view_role and view_role != req_view_role:
            raise ValueError(
                f"需求 {requirement_id} 的视角职责是 {req_view_role}，不能用 --view-role {view_role} 登记；"
                "已登记资产改视角请用 assets reclassify-view")
        if req_view_id and view_id and view_id != req_view_id:
            raise ValueError(
                f"需求 {requirement_id} 的 supplement 视角是 {req_view_id}，不能用 --view-id {view_id} 登记")
        final_view_role = req_view_role or view_role
        final_view_id = req_view_id or view_id
        if final_view_role != "supplement" and view_id:
            raise ValueError("view_id 仅用于 supplement 视角")
        if final_view_role == "supplement" and not final_view_id:
            raise ValueError("supplement 视角必须带 view_id")
        if final_view_role not in ("master", "reverse", "supplement"):
            raise ValueError("scene_environment 资产必须声明 view_role: master / reverse / supplement")
        if final_view_role != "supplement":
            final_view_id = None
    if viewpoint is not None and not isinstance(viewpoint, dict):
        raise ValueError("viewpoint 必须是对象（camera_position / look_direction / coverage）")
    final_id = str(asset_id or req.get("asset_id") or "").strip()
    if not final_id:
        raise ValueError(f"requirement {requirement_id} has no target asset_id; pass --asset-id")
    source = Path(file).expanduser()
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.is_file():
        raise ValueError(f"asset file not found: {file}")

    layers = _load_layers(root, plan)
    manifest_doc = layers["manifest_doc"] or {"schema_version": asset_manager.SCHEMA_VERSION, "assets": []}
    manifest_assets = manifest_doc.setdefault("assets", [])
    existing = next((a for a in manifest_assets if str(a.get("asset_id")) == final_id), None)
    asset_kind = str(req.get("asset_kind") or "reference_image")
    if existing is None:
        imported = asset_manager.import_file(root, source, kind=asset_kind, asset_id=final_id)
        if str(imported["asset"].get("asset_id")) != final_id:
            raise ValueError(
                f"same image/kind already registered as {imported['asset'].get('asset_id')!r}; "
                f"cannot create {final_id!r}. Reuse that asset or update the plan reference."
            )
        duplicate = imported["duplicate"]
        # import_file persists into manifest.json; reload before adding metadata
        # so the earlier snapshot cannot overwrite the newly imported entry.
        manifest_doc = asset_manager.load_manifest(root)
        manifest_assets = manifest_doc.setdefault("assets", [])
        asset = next(a for a in manifest_assets if str(a.get("asset_id")) == final_id)
    else:
        asset = existing
        duplicate = False
        if asset.get("sha256") and sha256_file(source) != asset.get("sha256"):
            raise ValueError(f"asset_id {final_id!r} already points to a different file; choose another id")
    if existing is not None and final_view_role and existing.get("view_role") and existing.get("view_role") != final_view_role:
        raise ValueError(
            f"asset {final_id!r} already registered with view_role={existing.get('view_role')!r}; "
            "普通 fulfill 不修改已登记资产的视角职责，请使用 assets reclassify-view 纠正"
        )
    index, _ = _build_index(root, plan, layers)
    derived_from = None
    if final_view_role in ("reverse", "supplement"):
        for pid in req.get("reference_asset_ids") or []:
            parent = index.get(str(pid))
            if parent and parent.get("sha256"):
                derived_from = {"asset_id": str(parent["asset_id"]), "sha256": str(parent["sha256"])}
                break
    approval = {"status": "approved" if approve else "draft"}
    status = "active"
    target_jobs = sorted(set(str(x) for x in (jobs if jobs is not None else req.get("jobs") or []) if x))
    target_scenes = sorted(set(str(x) for x in (req.get("scenes") or []) if x))
    if kind == "character_identity":
        # Identity assets are reused across jobs/episodes; build's visibility
        # filter (character_id + frame_subjects) keeps off-screen characters out.
        effective_scope = ["all"]
    elif kind == "scene_environment" and target_scenes:
        effective_scope = [f"scene:{sid}" for sid in target_scenes]
    else:
        effective_scope = target_jobs or ["all"]
    existing_refs = [r for r in (layers["refmap_doc"].get("references") or []) if isinstance(r, dict)]
    base_ref_id = f"REF-{final_id}"
    ref_id, n = base_ref_id, 2
    while any(r.get("id") == ref_id and str(r.get("file") or "") not in ("", str(asset.get("path") or ""))
              for r in existing_refs):
        ref_id = f"{base_ref_id}-{n}"
        n += 1
    metadata = {
        "owner_id": req.get("owner_id"),
        "asset_type": kind,
        "state_key": req.get("state_key"),
        "state_family": req.get("state_key") if kind in ("character_state", "prop_state") else None,
        "status": status,
        "approval": approval,
        "effective_scope": effective_scope,
        "reference_id": ref_id,
        "view_role": final_view_role,
        "view_id": final_view_id,
        "viewpoint": viewpoint,
        "derived_from": derived_from,
    }
    # Update manifest entry in place.
    asset.update({k: v for k, v in metadata.items() if v is not None})
    asset["sha256"] = sha256_file(source) if not asset.get("sha256") else asset["sha256"]
    try:
        asset_path = (root / str(asset.get("path") or "")).resolve()
        asset["sha256"] = sha256_file(asset_path)
    except OSError:
        pass
    manifest_doc["schema_version"] = asset_manager.SCHEMA_VERSION
    asset_manager.save_manifest(root, manifest_doc)

    # Registry entry (skip when registry_ref already points at manifest.json).
    registry_updated = False
    if not layers["registry_is_manifest"]:
        reg_path = layers["registry_path"]
        reg_doc = layers["registry_doc"] or {"schema_version": "asset-registry/v1", "assets": []}
        reg_doc.setdefault("schema_version", "asset-registry/v1")
        reg_assets = reg_doc.setdefault("assets", [])
        reg_entry = {
            "asset_id": final_id,
            "kind": asset_kind,
            "asset_type": kind,
            "owner_id": req.get("owner_id"),
            "state_key": req.get("state_key"),
            "state_family": metadata.get("state_family"),
            "status": status,
            "approval": approval,
            "path": asset.get("path"),
            "sha256": asset.get("sha256"),
            "effective_scope": effective_scope,
            "reference_id": ref_id,
            "view_role": final_view_role,
            "view_id": final_view_id,
            "viewpoint": viewpoint,
            "derived_from": derived_from,
        }
        _upsert_asset(reg_assets, {k: v for k, v in reg_entry.items() if v is not None})
        reg_path.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(reg_path, reg_doc)
        registry_updated = True

    # Reference map binding + next free Picture label.
    ref_path = layers["refmap_path"]
    ref_doc = layers["refmap_doc"] or {}
    ref_doc.setdefault("references", [])
    ref_doc.setdefault("assets", [])
    ref_doc.setdefault("per_segment", {})
    ref_role = role or req.get("reference_role") or "identity_costume"
    if ref_role not in REFERENCE_ROLES:
        raise ValueError(f"unsupported reference role {ref_role!r}; allowed: {', '.join(REFERENCE_ROLES)}")
    dims = list(dimensions or req.get("authority_dimensions") or [])
    default_auth = _default_authority(kind, final_id, final_view_role)
    ctrl = list(controls or default_auth["controls"])
    pres = list(preserve or default_auth["preserve"])
    forb = list(forbid or default_auth["forbid"])
    scopes = list(effective_scope)
    ref_row = next((r for r in ref_doc["references"]
                    if isinstance(r, dict) and (r.get("id") == ref_id or
                    (r.get("file") == asset.get("path") and r.get("role") == ref_role))), None)
    if ref_row is None:
        ref_row = {"id": ref_id, "file": asset.get("path"), "role": ref_role,
                   "scopes": scopes, "notes": req.get("why") or ""}
        ref_doc["references"].append(ref_row)
    else:
        ref_row["file"] = asset.get("path")
        ref_row["role"] = ref_role
        existing_scopes = list(ref_row.get("scopes") or [])
        for s in scopes:
            if s not in existing_scopes:
                existing_scopes.append(s)
        ref_row["scopes"] = existing_scopes
    entry = next((a for a in ref_doc["assets"]
                  if isinstance(a, dict) and (a.get("asset_id") == final_id or
                  (a.get("source") == asset.get("path") and a.get("role") == ref_role))), None)
    if entry is None:
        entry = {"label": _next_picture_label(ref_doc)}
        ref_doc["assets"].append(entry)
    entry.update({
        "role": ref_role,
        "source": asset.get("path"),
        "asset_id": final_id,
        "authority_dimensions": dims,
        "controls": ctrl,
        "preserve": pres,
        "forbid": forb,
        "scope": ", ".join(target_jobs) if target_jobs else "全片",
        "effective_scope": effective_scope,
    })
    if kind in ("character_identity", "character_state") and req.get("owner_id"):
        entry["character_id"] = req.get("owner_id")
    if req.get("state_key"):
        entry["state_key"] = req.get("state_key")
    for key, value in (("view_role", final_view_role), ("view_id", final_view_id),
                       ("viewpoint", viewpoint), ("derived_from", derived_from)):
        if value is not None:
            entry[key] = value
    if kind == "keyframe":
        for key in ("shot_id", "character_id", "instance_id", "instance_kind",
                    "keyframe_order", "time_position", "temporal_role", "keyframe_control"):
            value = req.get(key)
            if value not in (None, ""):
                entry[key] = value
    elif kind == "action_storyboard":
        entry["keyframe_control"] = str(req.get("keyframe_control") or "storyboard_panels")
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ref_path, ref_doc)
    return {
        "schema_version": "drama-asset-fulfillment/v1",
        "status": "FULFILLED",
        "requirement": req,
        "asset": {k: asset.get(k) for k in ("asset_id", "path", "sha256", "kind",
                                            "owner_id", "asset_type", "status", "approval",
                                            "state_key", "effective_scope",
                                            "view_role", "view_id", "viewpoint", "derived_from")},
        "duplicate": duplicate,
        "registry_updated": registry_updated,
        "reference_map": {
            "path": layers["refmap_rel"],
            "reference_id": ref_id,
            "label": entry.get("label"),
            "role": entry.get("role"),
            "effective_scope": entry.get("effective_scope"),
        },
    }


def reclassify_view(root: Path, asset_id: str, view_role: str, *,
                    view_id: str | None = None, viewpoint: dict | None = None,
                    plan: dict | None = None) -> dict:
    """Correct the view role of an already-registered scene asset.

    Keeps asset_id, file and content hash untouched; only the semantic view
    role / view_id / viewpoint is revised and synced across manifest, asset
    registry and reference map. Ordinary ``fulfill`` never changes an existing
    asset's view role.
    """
    import asset_manager
    from runtime_paths import write_json_atomic
    root = Path(root).resolve()
    if view_role not in ("master", "reverse", "supplement"):
        raise ValueError("view_role must be master / reverse / supplement")
    view_id = (view_id or "").strip() or None
    if view_role == "supplement" and not view_id:
        raise ValueError("supplement 视角必须带 view_id")
    if view_role != "supplement":
        view_id = None
    if viewpoint is not None and not isinstance(viewpoint, dict):
        raise ValueError("viewpoint 必须是对象（camera_position / look_direction / coverage）")
    if plan is None:
        try:
            plan = load_plan(root)
        except Exception:
            plan = {}
    layers = _load_layers(root, plan)
    manifest_doc = layers["manifest_doc"] or {}
    asset = next((a for a in manifest_doc.get("assets") or []
                  if isinstance(a, dict) and str(a.get("asset_id")) == str(asset_id)), None)
    if asset is None:
        raise ValueError(f"asset not found in manifest: {asset_id!r}")
    index, _ = _build_index(root, plan, layers)
    rec = index.get(str(asset_id))
    if rec is None:
        raise ValueError(f"asset not indexed: {asset_id!r}")
    owner = rec.get("owner_id")
    if not owner:
        raise ValueError(f"asset {asset_id!r} has no scene owner; reclassify-view applies to scene assets")
    for other in index.values():
        if other.get("asset_id") == str(asset_id):
            continue
        if (owner and other.get("owner_id") == owner and other.get("view_role") == view_role
                and (view_role != "supplement" or (other.get("view_id") or "") == (view_id or ""))
                and _file_ok(other)):
            raise ValueError(
                f"same scene already has {view_role}"
                + (f":{view_id}" if view_role == "supplement" else "")
                + f" view: {other['asset_id']}"
            )
    asset["view_role"] = view_role
    if view_id:
        asset["view_id"] = view_id
    else:
        asset.pop("view_id", None)
    if viewpoint is not None:
        asset["viewpoint"] = viewpoint
    asset_manager.save_manifest(root, manifest_doc)

    def _patch(rows):
        for row in rows or []:
            if isinstance(row, dict) and str(row.get("asset_id")) == str(asset_id):
                row["view_role"] = view_role
                if view_id:
                    row["view_id"] = view_id
                else:
                    row.pop("view_id", None)
                if viewpoint is not None:
                    row["viewpoint"] = viewpoint

    if not layers["registry_is_manifest"] and layers["registry_path"].is_file():
        reg_doc = layers["registry_doc"] or {}
        _patch(reg_doc.get("assets"))
        write_json_atomic(layers["registry_path"], reg_doc)
    if layers["refmap_path"].is_file():
        ref_doc = layers["refmap_doc"] or {}
        _patch(ref_doc.get("assets"))
        write_json_atomic(layers["refmap_path"], ref_doc)
    return {
        "schema_version": "drama-asset-view-reclassification/v1",
        "status": "RECLASSIFIED",
        "asset_id": str(asset_id),
        "view_role": view_role,
        "view_id": view_id,
        "viewpoint": viewpoint if viewpoint is not None else rec.get("viewpoint"),
    }


def _asset_view_token(asset: dict) -> str | None:
    """Scene-asset view token used by Shot.scene_views: master / reverse / supplement:<view_id>."""
    view_role = asset.get("view_role")
    if not view_role:
        return None
    if view_role == "supplement":
        return f"supplement:{asset.get('view_id') or ''}"
    return str(view_role)


def derive_job_reference_ids(plan: dict, doc: dict | None) -> dict[str, list[str]]:
    """Derive per-Job reference ids from director design + asset relationships.

    Job-level ``reference_ids`` is no longer something the AI must hand-maintain.
    This projection uses on-screen characters, scene location, props, declared
    state assets and explicit reference scopes; it fuses with any legacy
    ``reference_ids`` already present.
    """
    if not isinstance(plan, dict) or not isinstance(doc, dict):
        return {}
    views = _job_views(plan)
    if not views:
        return {}
    assets = [a for a in (doc.get("assets") or []) if isinstance(a, dict)]
    refs = [r for r in (doc.get("references") or []) if isinstance(r, dict)]
    refs_by_key: dict[tuple[str, str], list[str]] = {}
    for ref in refs:
        rid = ref.get("id")
        if not rid:
            continue
        file_key = str(ref.get("file") or "").replace("\\", "/")
        role = str(ref.get("role") or "")
        roles = [role] if role else []
        if isinstance(ref.get("role"), list):
            roles = [str(x) for x in ref["role"]]
        for r in roles:
            refs_by_key.setdefault((file_key, r), []).append(str(rid))
    # Map each asset entry to candidate reference ids by file + matching role.
    asset_refs: dict[int, list[str]] = {}
    for i, asset in enumerate(assets):
        source = str(asset.get("source") or "").replace("\\", "/")
        roles = [str(r) for r in asset.get("roles") or []]
        if asset.get("role"):
            roles.append(str(asset["role"]))
        ids: list[str] = []
        for r in roles or [""]:
            ids.extend(refs_by_key.get((source, r), []))
        if not ids:
            # Unique reference by source alone is still a valid mechanical link.
            ids = [str(ref["id"]) for ref in refs
                   if ref.get("id") and str(ref.get("file") or "").replace("\\", "/") == source]
        asset_refs[i] = list(dict.fromkeys(ids))
    # Which view role each reference belongs to (scene assets only): a Job only
    # receives the scene views its Shots declare (default master).
    ref_views: dict[str, str] = {}
    for i, asset in enumerate(assets):
        token = _asset_view_token(asset)
        if token is None:
            continue
        for rid in asset_refs.get(i) or []:
            ref_views[str(rid)] = token
    out: dict[str, list[str]] = {jid: [] for jid in views}
    for jid, view in views.items():
        chars = set(view.get("characters") or [])
        props = set(view.get("props") or [])
        state_ids = set(view.get("state_ids") or []) | set((view.get("visual_state_ids") or {}).keys())
        loc = view.get("location_asset_id")
        scene_id = view.get("scene_id")
        shot_ids = set(view.get("shot_ids") or [])
        allowed_views = set(view.get("scene_views") or ["master"])
        tokens = set(shot_ids) | set(chars) | set(props) | state_ids
        if scene_id:
            tokens.add(scene_id)
        if loc:
            tokens.add(str(loc))
        for i, asset in enumerate(assets):
            aid = str(asset.get("asset_id") or "")
            asset_view = _asset_view_token(asset)
            if asset_view is not None and asset_view not in allowed_views:
                continue
            cid = asset.get("character_id")
            if cid and str(cid) in chars:
                out[jid].extend(asset_refs.get(i) or [])
                continue
            if aid and aid in tokens:
                out[jid].extend(asset_refs.get(i) or [])
                continue
            if _scope_hits_any(asset, {jid}, scene_id):
                out[jid].extend(asset_refs.get(i) or [])
        # References with explicit scopes also select themselves by declared scope.
        for ref in refs:
            rid = str(ref.get("id") or "")
            if not rid or rid in out[jid]:
                continue
            ref_view = ref_views.get(rid)
            if ref_view is not None and ref_view not in allowed_views:
                continue
            scopes = ref.get("scopes") or []
            if not isinstance(scopes, list):
                scopes = [scopes]
            for scope in scopes:
                s = str(scope)
                if s in ("all", "全片", "*", jid, f"job:{jid}", f"scene:{scene_id}") or s in shot_ids:
                    out[jid].append(rid)
                    break
        out[jid] = list(dict.fromkeys(out[jid]))
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="推导短剧视觉资产需求与缺口（只读）")
    ap.add_argument("project")
    ap.add_argument("--plan", help="drama plan path (default task/drama/drama-plan.json)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.project).expanduser().resolve()
    try:
        doc = summary(root, load_plan(root, args.plan))
    except Exception as exc:
        print(f"ERROR {exc}")
        return 2
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
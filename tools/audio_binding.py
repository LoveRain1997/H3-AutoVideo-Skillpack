"""Single audio binding contract for Discovery, Build, compiled check and Runner.

The effective scene (with overrides already merged) and effective video map
(top-level map + scene override) are resolved together against the concrete graph.
No stage may infer single/dual-track behavior from a partial config view.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
import graph_facts as gf  # noqa: E402


def merge_video_map(top_map, scene_map):
    """Top-level video_map overlaid by the scene override (slot-level merge)."""
    out = dict(top_map or {})
    for key, value in (scene_map or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = {**out[key], **value}
        else:
            out[key] = value
    return out


def _fact(available, reason, *, evidence=(), selected_mapping=None, selected_node=None,
          expected_mapping=None, expected_node=None, target_node=None, target_field=None,
          code=None, root_cause=None, not_applicable=False, **extra):
    return {
        "available": available, "allowed": available, "reason": reason,
        "evidence": list(evidence or []), "not_applicable": not_applicable,
        "selected_mapping": selected_mapping, "selected_node": selected_node,
        "expected_mapping": expected_mapping, "expected_node": expected_node,
        "target_node": target_node, "target_field": target_field,
        "code": code, "root_cause": root_cause, **extra,
    }


@dataclass(frozen=True)
class AudioBindingContext:
    engine: str
    mode: str
    delivery_file: str | None
    driver_file: str | None
    delivery_binding: dict | None
    driver_binding: dict | None
    reference_binding: dict | None
    reference_fact: dict = field(default_factory=dict)
    delivery_fact: dict = field(default_factory=dict)
    crosstalk_evidence: tuple = ()

    def to_dict(self):
        return {
            "engine": self.engine, "mode": self.mode,
            "delivery_file": self.delivery_file, "driver_file": self.driver_file,
            "delivery_binding": self.delivery_binding, "driver_binding": self.driver_binding,
            "reference_binding": self.reference_binding,
            "reference_fact": self.reference_fact, "delivery_fact": self.delivery_fact,
            "crosstalk_evidence": list(self.crosstalk_evidence),
        }

    def available(self):
        if self.crosstalk_evidence:
            return False
        facts = [f for f in (self.reference_fact, self.delivery_fact)
                 if f and not f.get("not_applicable")]
        if not facts:
            return None
        if any(f.get("available") is False for f in facts):
            return False
        if any(f.get("available") is not True for f in facts):
            return None
        return True

    def diagnostics(self, stage, scene_id=None, expected=None):
        if self.mode == "none":
            return []
        expected = expected if isinstance(expected, dict) else {}
        out = []
        if self.mode == "dual_track" and self.engine != "comfyui":
            out.append({
                "code": "E_AUDIO_DUAL_TRACK_UNSUPPORTED", "stage": stage, "scene": scene_id,
                "audio_mode": self.mode, "selected_mapping": None, "selected_node": None,
                "expected_mapping": "audio_driver_input", "expected_node": self.driver_binding.get("node") if self.driver_binding else None,
                "target_node": None, "target_field": "ref_audios.ref_audio_0",
                "discovery_result": (expected.get("reference_fact") or {}).get("available"),
                "compiled_result": False, "root_cause": "engine_dual_track_unsupported",
                "reason": "Tela 未实现双音轨；仅 ComfyUI 双 LoadAudio 支持 audio_driver_file",
            })
            return out
        if self.mode == "dual_track" and self.crosstalk_evidence:
            selected_node = "/".join(str(x) for x in (
                (self.delivery_binding or {}).get("node"), (self.driver_binding or {}).get("node")) if x)
            old = expected.get("reference_fact") if isinstance(expected, dict) else None
            return [{
                "code": "E_AUDIO_TRACK_CROSSTALK", "stage": stage, "scene": scene_id,
                "audio_mode": self.mode,
                "selected_mapping": "audio_input+audio_driver_input",
                "selected_node": selected_node,
                "expected_mapping": "audio_input->mux; audio_driver_input->H3_ref",
                "expected_node": f"{(self.delivery_binding or {}).get('node')}->mux;{(self.driver_binding or {}).get('node')}->H3_ref",
                "target_node": None, "target_field": "CreateVideo.audio / ref_audios",
                "discovery_result": (old or {}).get("available") if isinstance(old, dict) else None,
                "compiled_result": False, "root_cause": "audio_track_crosstalk",
                "reason": "dual-track audio paths are not isolated: " + "; ".join(self.crosstalk_evidence),
                "evidence": list(self.crosstalk_evidence),
            }]
        for kind, fact in (("reference", self.reference_fact), ("delivery", self.delivery_fact)):
            if not fact or fact.get("not_applicable"):
                continue
            blocking = fact.get("available") is False or (
                self.mode == "dual_track" and fact.get("available") is not True)
            if not blocking:
                continue
            old = expected.get(kind + "_fact") if isinstance(expected, dict) else None
            old_av = old.get("available") if isinstance(old, dict) else None
            root_cause = fact.get("root_cause") or (
                "audio_context_mismatch" if old is not None and old_av != fact.get("available")
                else ("audio_delivery_wiring_mismatch" if kind == "delivery" else "audio_reference_wiring_mismatch"))
            code = fact.get("code") or (
                "E_AUDIO_REFERENCE_BINDING" if kind == "reference" else "E_AUDIO_DELIVERY_BINDING")
            out.append({
                "code": code, "stage": stage, "scene": scene_id, "audio_mode": self.mode,
                "selected_mapping": fact.get("selected_mapping"),
                "selected_node": fact.get("selected_node"),
                "expected_mapping": fact.get("expected_mapping"),
                "expected_node": fact.get("expected_node"),
                "target_node": fact.get("target_node"),
                "target_field": fact.get("target_field"),
                "discovery_result": old_av, "compiled_result": fact.get("available"),
                "root_cause": root_cause, "reason": fact.get("reason"),
            })
        return out


def _path_facts(graph, video_map):
    """Return (active, conditioning, h3_nodes, error) for the selected output path."""
    output = str((video_map.get("video_output") or {}).get("node") or "")
    if output not in graph or (graph[output].get("class_type") not in ("SaveVideo", "VHS_VideoCombine")):
        return None, None, None, "video_output is not an actual SaveVideo/VHS_VideoCombine node"
    active, unknown = gf.upstream(graph, output)
    if unknown:
        return None, None, None, f"unresolved switch on selected video output path: {unknown}"
    samplers = [nid for nid in active if graph[nid].get("class_type") in
                ("SamplerCustomAdvanced", "SamplerCustom", "KSampler", "KSamplerAdvanced")]
    if not samplers:
        return None, None, None, "no sampler on selected video output path"
    conditioning = set()
    for nid in samplers:
        up, switches = gf.upstream(graph, nid)
        if switches:
            return None, None, None, f"unresolved switch on sampling path: {switches}"
        conditioning.update(up)
    h3 = sorted(str(n) for n in conditioning
                if str(graph[n].get("class_type") or "").startswith("MiniMaxH3")
                and not graph[n]["class_type"].endswith("Patch"))
    return set(active), conditioning, h3, None


def _reaches(graph, source_binding, scope, predicate):
    if not gf.node_is_load_audio(graph, source_binding):
        return []
    source = str(source_binding["node"])
    evidence = []
    for nid in sorted(scope):
        node = graph.get(nid) or {}
        for name, value in (node.get("inputs") or {}).items():
            if not predicate(nid, str(name), node):
                continue
            if isinstance(value, list) and len(value) == 2 and str(value[0]) in graph:
                up, switches = gf.upstream(graph, str(value[0]))
                if not switches and source in up:
                    evidence.append(f"{source}:{source_binding['field']} -> {nid}:{name}")
    return evidence


def _target(graph, nodes, predicate, default_field):
    for nid in sorted(nodes):
        node = graph.get(nid) or {}
        fields = sorted(f for f in (node.get("inputs") or {}) if predicate(nid, f, node))
        if fields:
            return str(nid), fields[0]
    return (str(nodes[0]) if nodes else None), default_field


def bind_single_track(graph, video_map, scenes):
    """Fill one absent CF input on a derived graph only when all its Jobs agree."""
    if not scenes or video_map.get("audio_driver_input") or any(
            not row.get("audio_file") or row.get("audio_driver_file") or row.get("voice_references")
            or any(value != video_map.get(key) for key, value in (row.get("video_map") or {}).items()
                   if key in ("audio_input", "audio_driver_input", "video_output"))
            for row in scenes):
        return None
    active, _, h3, error = _path_facts(graph, video_map)
    if error or len(h3) != 1 or graph[h3[0]]["class_type"] != "MiniMaxH3ReferenceToVideo":
        return None
    inputs = graph[h3[0]]["inputs"]
    if any(k.startswith(("ref_audio_", "ref_audios.")) for k in inputs):
        return None
    source = gf.mapped_binding(graph, video_map, "audio_input")
    if not source or not gf.node_is_load_audio(graph, source):
        return None
    node = str(source["node"])
    if not any(graph[n]["class_type"] in ("CreateVideo", "VHS_VideoCombine") and
               graph[n]["inputs"].get("audio") == [node, 0] for n in active):
        return None
    inputs["ref_audios.ref_audio_0"] = [node, 0]
    return f"H3#{h3[0]} ref_audios.ref_audio_0 与封装共用 LoadAudio#{node}"


def resolve_audio_context(effective_scene, effective_video_map, effective_graph, engine):
    """Resolve one authoritative audio context from merged scene/map + actual graph."""
    scene = effective_scene if isinstance(effective_scene, dict) else {}
    video_map = effective_video_map if isinstance(effective_video_map, dict) else {}
    graph = effective_graph if isinstance(effective_graph, dict) else {}
    engine = str(engine or "")
    delivery_file = scene.get("audio_file") or None
    driver_file = scene.get("audio_driver_file") or None
    mode = "dual_track" if driver_file else ("single_track" if delivery_file else "none")
    delivery_binding = gf.mapped_binding(graph, video_map, "audio_input")
    driver_binding = gf.mapped_binding(graph, video_map, "audio_driver_input")

    if mode == "none":
        fact = _fact(None, "no audio declared", not_applicable=True)
        return AudioBindingContext(engine, mode, delivery_file, driver_file,
                                   delivery_binding, driver_binding, delivery_binding, fact, fact)

    if engine == "tela":
        nodes = [nid for nid, n in graph.items() if n.get("class_type") == "TelaVideo"]
        if mode == "dual_track":
            ref_fact = _fact(False, "Tela 未实现双音轨（需要 ComfyUI 双 LoadAudio）",
                             selected_mapping="audio_input", selected_node=(delivery_binding or {}).get("node"),
                             expected_mapping="audio_driver_input", expected_node=(driver_binding or {}).get("node"),
                             target_node=str(nodes[0]) if len(nodes) == 1 else None, target_field="ref_audio_0",
                             code="E_AUDIO_DUAL_TRACK_UNSUPPORTED", root_cause="engine_dual_track_unsupported")
            del_fact = dict(ref_fact, not_applicable=True)
            return AudioBindingContext(engine, mode, delivery_file, driver_file,
                                       delivery_binding, driver_binding, driver_binding, ref_fact, del_fact)
        if len(nodes) != 1:
            ref_fact = _fact(None, "Tela requires exactly one TelaVideo node",
                             selected_mapping="audio_input", selected_node=(delivery_binding or {}).get("node"),
                             expected_mapping="audio_input", expected_node=None,
                             target_node=None, target_field="ref_audio_0")
        else:
            nid = str(nodes[0])
            exact = {k: (delivery_binding or {}).get(k) for k in ("node", "field")} == {"node": nid, "field": "ref_audio_0"}
            ref_fact = _fact(True if exact else False,
                             "native external reference audio mapping" if exact
                             else "Tela audio_input must map TelaVideo.ref_audio_0 for a single-track audio file",
                             evidence=[f"{nid}:ref_audio_0"] if exact else [],
                             selected_mapping="audio_input", selected_node=(delivery_binding or {}).get("node"),
                             expected_mapping="audio_input", expected_node=nid,
                             target_node=nid, target_field="ref_audio_0",
                             code=None if exact else "E_AUDIO_REFERENCE_BINDING",
                             root_cause=None if exact else "audio_reference_wiring_mismatch")
        del_fact = _fact(None, "Tela single-track delivery is bound through the native reference audio slot",
                         not_applicable=True)
        return AudioBindingContext(engine, mode, delivery_file, driver_file,
                                   delivery_binding, driver_binding, delivery_binding, ref_fact, del_fact)

    # ---- ComfyUI ----
    active, conditioning, h3, path_error = _path_facts(graph, video_map)

    delivery_target_node = delivery_target_field = None
    if active is not None:
        delivery_target_node, delivery_target_field = _target(
            graph, [n for n in active if (graph.get(n) or {}).get("class_type") in ("CreateVideo", "VHS_VideoCombine")],
            lambda nid, f, node: f == "audio" and node.get("class_type") in ("CreateVideo", "VHS_VideoCombine"),
            "audio")

    if mode == "single_track":
        ref_binding = delivery_binding
        # Delivery fact (audio_input -> CreateVideo.audio / VHS_VideoCombine.audio)
        if delivery_binding is None:
            del_fact = _fact(None, "no valid audio_input mapping", not_applicable=True)
        elif not gf.node_is_load_audio(graph, delivery_binding):
            del_fact = _fact(False, "audio_input must map a LoadAudio.audio node",
                             selected_mapping="audio_input", selected_node=delivery_binding.get("node"),
                             expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                             target_node=delivery_target_node or delivery_binding.get("node"),
                             target_field=delivery_target_field or "audio",
                             code="E_AUDIO_DELIVERY_BINDING", root_cause="audio_delivery_wiring_mismatch")
        elif path_error:
            del_fact = _fact(None, path_error, selected_mapping="audio_input",
                             selected_node=delivery_binding.get("node"),
                             expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                             target_node=delivery_target_node, target_field=delivery_target_field)
        elif delivery_target_node is None:
            del_fact = _fact(None, "no delivery audio sink on selected output path", not_applicable=True)
        else:
            ev = _reaches(graph, delivery_binding, active,
                          lambda nid, f, node: f == "audio" and node.get("class_type") in ("CreateVideo", "VHS_VideoCombine"))
            ok = bool(ev)
            del_fact = _fact(True if ok else False,
                             "mapped delivery LoadAudio enters final mux audio" if ok
                             else "mapped audio_input does not reach CreateVideo.audio / VHS_VideoCombine.audio on selected output path",
                             evidence=ev, selected_mapping="audio_input", selected_node=delivery_binding.get("node"),
                             expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                             target_node=delivery_target_node, target_field=delivery_target_field,
                             code=None if ok else "E_AUDIO_DELIVERY_BINDING",
                             root_cause=None if ok else "audio_delivery_wiring_mismatch")
        # ImageToVideo only accepts frame conditioning. Its mix must still reach the mux.
        image_only = h3 and all(graph[n]["class_type"] == "MiniMaxH3ImageToVideo" for n in h3)
        if not h3 or image_only:
            ref_fact = _fact(None, "no H3 reference audio consumer on selected sampling path",
                             not_applicable=True)
        else:
            tnode, tfield = _target(graph, h3,
                                    lambda nid, f, node: f.startswith("ref_audios.ref_audio_") or f.startswith("ref_audio_"),
                                    "ref_audios.ref_audio_0")
            if delivery_binding is None:
                ref_fact = _fact(False, "audio_file declared but video_map has no valid audio_input mapping",
                                 selected_mapping="audio_input", selected_node=None,
                                 expected_mapping="audio_input", expected_node=None,
                                 target_node=tnode, target_field=tfield,
                                 code="E_AUDIO_REFERENCE_BINDING", root_cause="audio_reference_wiring_mismatch")
            elif not gf.node_is_load_audio(graph, delivery_binding):
                ref_fact = _fact(False, "audio_input must map a LoadAudio.audio node",
                                 selected_mapping="audio_input", selected_node=delivery_binding.get("node"),
                                 expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                                 target_node=tnode, target_field=tfield,
                                 code="E_AUDIO_REFERENCE_BINDING", root_cause="audio_reference_wiring_mismatch")
            elif path_error:
                ref_fact = _fact(None, path_error, selected_mapping="audio_input",
                                 selected_node=delivery_binding.get("node"),
                                 expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                                 target_node=tnode, target_field=tfield)
            else:
                ev = _reaches(graph, delivery_binding, conditioning,
                              lambda nid, f, node: str(node.get("class_type") or "").startswith("MiniMaxH3")
                              and (f.startswith("ref_audios.ref_audio_") or f.startswith("ref_audio_")))
                ok = bool(ev)
                ref_fact = _fact(True if ok else False,
                                 "mapped LoadAudio enters H3 reference audio" if ok
                                 else "mapped audio_input does not reach H3 ref_audio on selected sampling path",
                                 evidence=ev, selected_mapping="audio_input", selected_node=delivery_binding.get("node"),
                                 expected_mapping="audio_input", expected_node=delivery_binding.get("node"),
                                 target_node=tnode, target_field=tfield,
                                 code=None if ok else "E_AUDIO_REFERENCE_BINDING",
                                 root_cause=None if ok else "audio_reference_wiring_mismatch")
        return AudioBindingContext(engine, mode, delivery_file, driver_file,
                                   delivery_binding, driver_binding, ref_binding, ref_fact, del_fact)

    # ---- dual_track ----
    ref_binding = driver_binding
    h3_node, h3_field = (_target(graph, h3, lambda nid, f, node: f.startswith("ref_audios.ref_audio_") or f.startswith("ref_audio_"),
                                 "ref_audios.ref_audio_0") if h3 else (None, "ref_audios.ref_audio_0"))
    dnode = (delivery_binding or {}).get("node")
    rnode = (driver_binding or {}).get("node")
    dfield = (delivery_binding or {}).get("field")
    rfield = (driver_binding or {}).get("field")

    def _distinct_fail():
        return _fact(False, "audio_input and audio_driver_input must map distinct LoadAudio nodes",
                     selected_mapping="audio_driver_input", selected_node=rnode,
                     expected_mapping="audio_driver_input", expected_node=rnode,
                     target_node=h3_node, target_field=h3_field,
                     code="E_AUDIO_TRACKS_NOT_DISTINCT", root_cause="audio_tracks_not_distinct")

    if delivery_binding is None or driver_binding is None:
        ref_fact = _fact(False, "dual-track Job requires both audio_input (delivery) and audio_driver_input (driver) mappings",
                         selected_mapping="audio_driver_input", selected_node=rnode,
                         expected_mapping="audio_driver_input", expected_node=rnode,
                         target_node=h3_node, target_field=h3_field,
                         code="E_AUDIO_REFERENCE_BINDING", root_cause="audio_context_mismatch")
        del_fact = _fact(False, "dual-track Job requires both audio_input (delivery) and audio_driver_input (driver) mappings",
                         selected_mapping="audio_input", selected_node=dnode,
                         expected_mapping="audio_input", expected_node=dnode,
                         target_node=delivery_target_node, target_field=delivery_target_field,
                         code="E_AUDIO_DELIVERY_BINDING", root_cause="audio_context_mismatch")
        return AudioBindingContext(engine, mode, delivery_file, driver_file,
                                   delivery_binding, driver_binding, ref_binding, ref_fact, del_fact)

    if (str(dnode) == str(rnode) and str(dfield or "audio") == str(rfield or "audio")):
        common = _distinct_fail()
        ref_fact = dict(common)
        del_fact = dict(common, target_node=delivery_target_node, target_field=delivery_target_field,
                        selected_mapping="audio_input", expected_mapping="audio_input")
        crosstalk = []
    elif not gf.node_is_load_audio(graph, delivery_binding):
        crosstalk = []
        del_fact = _fact(False, "audio_input must map a LoadAudio.audio node",
                         selected_mapping="audio_input", selected_node=dnode,
                         expected_mapping="audio_input", expected_node=dnode,
                         target_node=delivery_target_node, target_field=delivery_target_field,
                         code="E_AUDIO_DELIVERY_BINDING", root_cause="audio_delivery_wiring_mismatch")
        ref_fact = _fact(None, "delivery mapping invalid; reference binding not independently proved",
                         selected_mapping="audio_driver_input", selected_node=rnode,
                         expected_mapping="audio_driver_input", expected_node=rnode,
                         target_node=h3_node, target_field=h3_field)
    elif not gf.node_is_load_audio(graph, driver_binding):
        crosstalk = []
        ref_fact = _fact(False, "audio_driver_input must map a LoadAudio.audio node",
                         selected_mapping="audio_driver_input", selected_node=rnode,
                         expected_mapping="audio_driver_input", expected_node=rnode,
                         target_node=h3_node, target_field=h3_field,
                         code="E_AUDIO_REFERENCE_BINDING", root_cause="audio_reference_wiring_mismatch")
        del_fact = _fact(None, "driver mapping invalid; delivery binding not independently proved",
                         selected_mapping="audio_input", selected_node=dnode,
                         expected_mapping="audio_input", expected_node=dnode,
                         target_node=delivery_target_node, target_field=delivery_target_field)
    elif path_error:
        crosstalk = []
        ref_fact = _fact(None, path_error, selected_mapping="audio_driver_input", selected_node=rnode,
                         expected_mapping="audio_driver_input", expected_node=rnode,
                         target_node=h3_node, target_field=h3_field)
        del_fact = _fact(None, path_error, selected_mapping="audio_input", selected_node=dnode,
                         expected_mapping="audio_input", expected_node=dnode,
                         target_node=delivery_target_node, target_field=delivery_target_field)
    else:
        # Driver must enter H3 ref audio.
        if not h3:
            ref_fact = _fact(False, "dual-track Job requires an H3 reference audio consumer on selected sampling path",
                             selected_mapping="audio_driver_input", selected_node=rnode,
                             expected_mapping="audio_driver_input", expected_node=rnode,
                             target_node=None, target_field="ref_audios.ref_audio_0",
                             code="E_AUDIO_REFERENCE_BINDING", root_cause="audio_reference_wiring_mismatch")
        else:
            ev = _reaches(graph, driver_binding, conditioning,
                          lambda nid, f, node: str(node.get("class_type") or "").startswith("MiniMaxH3")
                          and (f.startswith("ref_audios.ref_audio_") or f.startswith("ref_audio_")))
            ok = bool(ev)
            ref_fact = _fact(True if ok else False,
                             "mapped driver LoadAudio enters H3 reference audio" if ok
                             else "mapped audio_driver_input does not reach H3 ref_audio on selected sampling path",
                             evidence=ev, selected_mapping="audio_driver_input", selected_node=rnode,
                             expected_mapping="audio_driver_input", expected_node=rnode,
                             target_node=h3_node, target_field=h3_field,
                             code=None if ok else "E_AUDIO_REFERENCE_BINDING",
                             root_cause=None if ok else "audio_reference_wiring_mismatch")
        # Delivery must enter final mux audio.
        if delivery_target_node is None:
            del_fact = _fact(False, "dual-track Job requires a final mux audio sink (CreateVideo.audio / VHS_VideoCombine.audio)",
                             selected_mapping="audio_input", selected_node=dnode,
                             expected_mapping="audio_input", expected_node=dnode,
                             target_node=None, target_field="audio",
                             code="E_AUDIO_DELIVERY_BINDING", root_cause="audio_delivery_wiring_mismatch")
        else:
            ev = _reaches(graph, delivery_binding, active,
                          lambda nid, f, node: f == "audio" and node.get("class_type") in ("CreateVideo", "VHS_VideoCombine"))
            ok = bool(ev)
            del_fact = _fact(True if ok else False,
                             "mapped delivery LoadAudio enters final mux audio" if ok
                             else "mapped audio_input does not reach final mux audio (CreateVideo.audio / VHS_VideoCombine.audio); delivery and driver tracks may be swapped",
                             evidence=ev, selected_mapping="audio_input", selected_node=dnode,
                             expected_mapping="audio_input", expected_node=dnode,
                             target_node=delivery_target_node, target_field=delivery_target_field,
                             code=None if ok else "E_AUDIO_DELIVERY_BINDING",
                             root_cause=None if ok else "audio_delivery_wiring_mismatch")
        # Reverse-path isolation: both positive routes may exist while a custom
        # workflow also cross-feeds the wrong LoadAudio through a mix node or an
        # extra reference slot.  Strict dual-track requires isolated tracks.
        h3_ref_pred = (lambda nid, f, node: str(node.get("class_type") or "").startswith("MiniMaxH3")
                       and (f.startswith("ref_audios.ref_audio_") or f.startswith("ref_audio_")))
        mux_pred = lambda nid, f, node: f == "audio" and node.get("class_type") in ("CreateVideo", "VHS_VideoCombine")
        crosstalk = []
        # Only classify cross-talk after both intended positive routes are proved.
        # If delivery is simply wrong, keep the precise delivery/reference error.
        if ref_fact.get("available") is True and del_fact.get("available") is True:
            if h3 and _reaches(graph, delivery_binding, conditioning, h3_ref_pred):
                crosstalk.append("audio_input (delivery) also reaches H3 reference audio")
            if delivery_target_node is not None and _reaches(graph, driver_binding, active, mux_pred):
                crosstalk.append("audio_driver_input (driver) also reaches final mux audio")
        if crosstalk:
            message = "dual-track cross-track contamination: " + "; ".join(crosstalk)
            ref_fact = dict(ref_fact, available=False, allowed=False, reason=message,
                            code="E_AUDIO_TRACK_CROSSTALK", root_cause="audio_track_crosstalk")
            del_fact = dict(del_fact, available=False, allowed=False, reason=message,
                            code="E_AUDIO_TRACK_CROSSTALK", root_cause="audio_track_crosstalk")

    return AudioBindingContext(engine, mode, delivery_file, driver_file,
                               delivery_binding, driver_binding, ref_binding, ref_fact, del_fact,
                               tuple(crosstalk))


def encode_diagnostic(diag):
    return "AUDIO_DIAG:" + json.dumps(diag, ensure_ascii=False, sort_keys=True)


def decode_diagnostic(line):
    if isinstance(line, str) and line.startswith("AUDIO_DIAG:"):
        try:
            value = json.loads(line[len("AUDIO_DIAG:"):])
            return value if isinstance(value, dict) else None
        except ValueError:
            return None
    return None


def aggregate_diagnostics(diags):
    """Merge identical failures across Jobs into one root-cause entry."""
    groups = {}
    order = []
    for diag in diags or []:
        if not isinstance(diag, dict):
            continue
        key = tuple(diag.get(k) for k in (
            "code", "stage", "audio_mode", "selected_mapping", "selected_node",
            "expected_mapping", "expected_node", "target_node", "target_field",
            "discovery_result", "compiled_result", "root_cause", "reason"))
        if key not in groups:
            groups[key] = {**diag, "affected_scenes": []}
            order.append(key)
        scene = diag.get("scene")
        if scene and scene not in groups[key]["affected_scenes"]:
            groups[key]["affected_scenes"].append(scene)
    out = []
    for key in order:
        row = groups[key]
        scenes = sorted(row["affected_scenes"])
        row["affected_scenes"] = scenes
        row["affected_count"] = len(scenes)
        row["scene"] = scenes[0] if len(scenes) == 1 else None
        out.append(row)
    return out


def format_diagnostic(diag):
    return f"{diag.get('code')} {json.dumps(diag, ensure_ascii=False, sort_keys=True)}"


def format_aggregated(diags):
    return [format_diagnostic(d) for d in aggregate_diagnostics(diags)]


def diff_context(expected, current):
    """Concrete field-by-field difference for discovery-vs-compiled drift."""
    if not isinstance(expected, dict) or not isinstance(current, dict):
        return {"expected": expected, "current": current} if expected != current else {}
    out = {}
    for key in ("engine", "mode", "delivery_file", "driver_file",
                "delivery_binding", "driver_binding", "reference_binding", "crosstalk_evidence"):
        if expected.get(key) != current.get(key):
            out[key] = {"discovery": expected.get(key), "compiled": current.get(key)}
    for key in ("reference_fact", "delivery_fact"):
        old, new = expected.get(key) or {}, current.get(key) or {}
        fields = {}
        for f in ("available", "reason", "evidence", "selected_mapping", "selected_node",
                  "expected_mapping", "expected_node", "target_node", "target_field"):
            if old.get(f) != new.get(f):
                fields[f] = {"discovery": old.get(f), "compiled": new.get(f)}
        if fields:
            out[key] = fields
    return out

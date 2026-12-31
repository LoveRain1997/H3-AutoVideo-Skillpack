#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tela 0.5.23+ 推理/导出优化的单一配置裁决。

Runner 在提交每个 Job 前调用 ``apply``：只补模板里没写的参数，显式模板值永远优先。
所有自动项都按 Tela 版本和本次渲染形态（单窗/分窗、采样器、步数等）判定，不能把
``--spectral`` / ``--step-cache liteca`` 硬塞进不兼容的镜头里。
"""
from __future__ import annotations

DEFAULTS = {
    "tela_spectral": "auto",       # auto | off | on | speed
    "tela_step_cache": "auto",     # auto | off | liteca
    "tela_video_codec": "auto",    # auto | h264_nvenc | libx264 | off
    "tela_video_preset": "p4",     # NVENC / auto 时的预设；空串表示不写
    "tela_prefix_noise_aug": "",   # 0..0.5；仅窗口 pin 时生效，默认关闭
}

# 与 tools/compat.py 的 TELA_FEATURE_FLOORS 保持同一事实；单独放这里供纯函数单测。
_FLOORS = {
    "spectral": (0, 5, 23),
    "spectral_speed": (0, 5, 24),
    "liteca": (0, 5, 24),
    "nvenc": (0, 5, 24),
}

_SPECTRAL_SAMPLERS = frozenset(("lcm", "euler", "piflow", "res_multistep", "dpmpp_2m"))
_LITECA_SAMPLERS = frozenset(("euler", "piflow", "res_multistep", "dpmpp_2m"))
_SPECTRAL_BLOCKERS = frozenset((
    "remake", "dub", "canvas", "mask", "facefix", "controlnet", "latent_upscaler",
    "guidance", "slg", "diff_diffusion", "keyframe_until", "denoise",
    "stop_after_step", "resume_step",
))
_LITECA_BLOCKERS = frozenset(("dwd_adapter", "keyframe_until", "slg", "stop_after_step"))


def _norm(value) -> str:
    if value is True:
        return "on"
    if value is False:
        return "off"
    return str(value if value is not None else "").strip().lower()


def _truthy_present(value) -> bool:
    if value is None or value is False or value == "" or value == 0 or value == []:
        return False
    if isinstance(value, str) and value.strip().lower() in ("off", "none", "false", "0", "no"):
        return False
    return True


def _version(value) -> tuple[int, ...]:
    if not value:
        return ()
    try:
        return tuple(int(x) for x in tuple(value)[:3])
    except (TypeError, ValueError):
        return ()


def settings_from_policy(policy: dict | None) -> dict:
    out = dict(DEFAULTS)
    source = policy if isinstance(policy, dict) else {}
    for key in DEFAULTS:
        if key in source:
            out[key] = source[key]
    return out


def _sampler(inputs: dict) -> str:
    return str(inputs.get("sampler") or "lcm").strip().lower()


def _steps(inputs: dict):
    value = inputs.get("steps")
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _spectral_ok(inputs: dict, *, windowed: bool, extend: bool) -> tuple[bool, str]:
    if windowed:
        return False, "Tela 的 --spectral 不能与 --window-frames 同时出现（含 serve 启动默认值）"
    if extend:
        return False, "extend 与 --spectral 不兼容"
    for key in _SPECTRAL_BLOCKERS:
        if _truthy_present(inputs.get(key)):
            return False, f"模板参数 {key} 与 --spectral 不兼容"
    if _sampler(inputs) not in _SPECTRAL_SAMPLERS:
        return False, f"采样器 {_sampler(inputs)} 不支持 --spectral"
    return True, ""


def _step_cache_ok(inputs: dict, *, windowed: bool, extend: bool) -> tuple[bool, str]:
    if windowed:
        return False, "分窗模式自动关闭 step cache"
    if extend:
        return False, "extend 不启用 LiteCa"
    for key in _LITECA_BLOCKERS:
        if _truthy_present(inputs.get(key)):
            return False, f"模板参数 {key} 与 LiteCa 不兼容"
    if _sampler(inputs) not in _LITECA_SAMPLERS:
        return False, f"采样器 {_sampler(inputs)} 不启用 LiteCa"
    steps = _steps(inputs)
    if steps is not None and steps < 10:
        return False, f"steps={steps} 低于 LiteCa 的 10 步门槛"
    if steps is None:
        return False, "模板未写 steps，无法确认 >=10 步"
    return True, ""


def resolve(inputs: dict, *, kind: str, version, policy: dict | None,
            windowed: bool = False, window_blend: str = "", extend: bool = False,
            window_frames_active: bool = False) -> tuple[dict, list[str]]:
    """返回 (需要补进模板节点的参数, 跳过原因说明)。不修改 inputs。"""
    ins = inputs if isinstance(inputs, dict) else {}
    extra: dict = {}
    notes: list[str] = []
    if kind != "video":
        return extra, notes
    ver = _version(version)
    if not ver:
        return extra, notes
    cfg = settings_from_policy(policy)

    # 1) Spectral Tracing；只支持单窗，自动优先 speed，旧版本退回 on。
    if not _truthy_present(ins.get("spectral")):
        mode = _norm(cfg.get("tela_spectral"))
        if mode not in ("off", "none", "0", "false", "no"):
            floor = _FLOORS["spectral_speed"] if mode in ("auto", "speed") else _FLOORS["spectral"]
            if ver < floor:
                notes.append("Tela 版本过旧，跳过 spectral")
            else:
                ok, why = _spectral_ok(ins, windowed=bool(windowed or window_frames_active), extend=extend)
                if not ok:
                    notes.append(f"跳过 spectral：{why}")
                else:
                    value = "speed" if mode == "auto" else str(cfg.get("tela_spectral") or "on").strip()
                    if mode == "auto" and ver < _FLOORS["spectral_speed"]:
                        value = "on"
                    extra["spectral"] = value
    spectral_on = bool(extra.get("spectral"))

    # 2) LiteCa：10 步以上确定性单阶段采样；与 spectral 不同时强行叠加。
    if spectral_on and not _truthy_present(ins.get("step_cache")) \
            and _norm(cfg.get("tela_step_cache")) not in ("off", "none", "0", "false", "no"):
        notes.append("跳过 step_cache：已启用 spectral，二者不同时叠加")
    if not spectral_on and not _truthy_present(ins.get("step_cache")):
        mode = _norm(cfg.get("tela_step_cache"))
        if mode not in ("off", "none", "0", "false", "no"):
            if ver < _FLOORS["liteca"]:
                notes.append("Tela 版本过旧，跳过 step_cache")
            else:
                ok, why = _step_cache_ok(ins, windowed=windowed, extend=extend)
                if not ok:
                    notes.append(f"跳过 step_cache：{why}")
                else:
                    extra["step_cache"] = "liteca" if mode == "auto" else str(cfg.get("tela_step_cache")).strip()

    # 3) 导出编码：auto / h264_nvenc 统一交给 Tela 自己探测 NVENC 并回退 libx264。
    if ver >= _FLOORS["nvenc"]:
        if not (_truthy_present(ins.get("video_codec")) or _truthy_present(ins.get("video-codec"))):
            mode = _norm(cfg.get("tela_video_codec"))
            if mode not in ("off", "none", "0", "false", "no"):
                codec = "auto" if mode in ("", "auto") else str(cfg.get("tela_video_codec")).strip()
                if codec in ("auto", "h264_nvenc", "libx264"):
                    extra["video_codec"] = codec
                    if not (_truthy_present(ins.get("video_preset")) or _truthy_present(ins.get("preset"))):
                        preset = str(cfg.get("tela_video_preset") or "").strip()
                        if preset:
                            extra["video_preset"] = preset

    # 4) 窗口 pin 的噪声增强（显式配置才开，0 表示关闭）。
    raw_aug = cfg.get("tela_prefix_noise_aug")
    if raw_aug not in (None, "", False) and "pin" in str(window_blend or "").lower():
        try:
            aug = float(raw_aug)
        except (TypeError, ValueError):
            aug = 0.0
        # --prefix-noise-aug 自 Tela 0.6.0 起才有（0.5.26 会把它当未知参数拒绝）。
        if aug > 0 and ver >= (0, 6, 0):
            extra["prefix_noise_aug"] = f"{aug:g}"
    return extra, notes


def apply(inputs: dict, *, kind: str, version, policy: dict | None,
          windowed: bool = False, window_blend: str = "", extend: bool = False,
          window_frames_active: bool = False) -> tuple[dict, list[str]]:
    """返回 (补参数后的新 inputs 副本, 说明)。未显式设置的项不会覆盖模板已有参数。"""
    out = dict(inputs or {})
    extra, notes = resolve(out, kind=kind, version=version, policy=policy,
                           windowed=windowed, window_blend=window_blend, extend=extend,
                           window_frames_active=window_frames_active)
    for k, v in extra.items():
        if not _truthy_present(out.get(k)):
            out[k] = v
    return out, notes
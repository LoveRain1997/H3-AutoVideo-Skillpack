"""Resolve the *requested* native canvas. Never modify source pixels or video settings."""
import copy

SPACE_ROLES = ("scene", "scene_reference", "scene_supplement", "ensemble",
               "scene_anchor", "background")
CHARACTER_ROLES = ("character", "face")
SHOT_ROLES = ("shot_entry", "shot_exit")
CANVAS_FIELDS = ("width", "height", "aspect_ratio", "megapixels")


def scene_size(asset):
    role = asset.get("asset_role") or asset.get("role") or asset.get("kind")
    if role in SHOT_ROLES + ("opening_hero_keyframe",):
        return None
    if role not in SPACE_ROLES:
        return None
    w, h = asset.get("width"), asset.get("height")
    if w is not None or h is not None:
        if not all(type(v) is int and v > 0 for v in (w, h)):
            raise ValueError("场景资产显式尺寸需要正整数 width 和 height")
        return w, h
    if asset.get("megapixels") or (asset.get("aspect_ratio") or "16:9").split()[0] != "16:9":
        return None  # explicit alternative, handled by the caller's native mapping
    return 2560, 1440


def purpose_size(asset):
    """Purpose-specific native canvas defaults; never one global canvas for every image."""
    role = asset.get("asset_role") or asset.get("role") or asset.get("kind")
    if role in CHARACTER_ROLES:
        w, h = asset.get("width"), asset.get("height")
        if w is not None or h is not None:
            if not all(type(v) is int and v > 0 for v in (w, h)):
                raise ValueError("人物设定图显式尺寸需要正整数 width 和 height")
            return w, h
        if asset.get("megapixels") or (asset.get("aspect_ratio") or "1:1").split()[0] != "1:1":
            return None
        return 1440, 1440
    return scene_size(asset)


def set_native_size(graph, size):
    targets = [(nid, n) for nid, n in graph.items()
               if n.get("class_type") in ("EmptyLatentImage", "TelaImage")]
    if len(targets) != 1 or not {"width", "height"} <= targets[0][1].get("inputs", {}).keys():
        raise ValueError(f"无法确定原生画布 {size}，请使用支持该规格的工作流或明确指定其他生成规格")
    nid, node = targets[0]
    if node["class_type"] == "TelaImage" and any(v % 32 for v in size):
        raise ValueError("Tela 图片宽高须为 32 的倍数")
    node["inputs"].update(width=size[0], height=size[1])
    # Select the empty latent only. Image conditioning remains connected.
    for other in graph.values():
        if other.get("class_type") == "ComfySwitchNode":
            inputs = other["inputs"]
            for branch, value in (("on_true", True), ("on_false", False)):
                if inputs.get(branch) == [nid, 0]:
                    inputs["switch"] = value


def asset_request(graph, mapping, asset):
    """Prepare a project Runner request before render() applies its video defaults."""
    size = purpose_size(asset)
    if size is None:
        return graph, mapping
    request = copy.deepcopy(graph)
    set_native_size(request, size)
    filtered = {k: v for k, v in mapping.items() if k not in CANVAS_FIELDS and
                not (isinstance(v, dict) and v.get("source") in CANVAS_FIELDS)}
    return request, filtered

"""Local-only transport and reviewed node types for still-image production."""
from urllib.parse import urlsplit, urlunsplit
import urllib.request

# Only known local operators. A loopback ComfyUI can otherwise invoke partner APIs.
LOCAL_NODES = frozenset({
    "SaveImage", "PreviewImage", "LoadImage", "LoadImageMask", "ImageScale", "ImageScaleBy",
    "ImageScaleToTotalPixels", "ResolutionSelector", "ImageBatch", "ImageCrop", "ImagePadForOutpaint",
    "CheckpointLoaderSimple", "UNETLoader", "CLIPLoader", "DualCLIPLoader", "TripleCLIPLoader",
    "CLIPTextEncode", "CLIPSetLastLayer", "VAELoader", "VAEEncode", "VAEDecode", "VAEDecodeTiled",
    "EmptyLatentImage", "EmptySD3LatentImage", "KSampler", "KSamplerAdvanced", "KSamplerSelect",
    "SamplerCustomAdvanced", "RandomNoise", "ManualSigmas", "CFGGuider", "BasicGuider",
    "BasicScheduler", "FluxGuidance", "ModelSamplingFlux", "ConditioningZeroOut",
    "LoraLoader", "LoraLoaderModelOnly", "Power Lora Loader (rgthree)", "Seed (rgthree)",
    "TextEncodeQwenImage21", "QwenImage21Cache", "ComfySwitchNode", "PrimitiveStringMultiline",
    "TextEncodeQwenImageEdit", "TextEncodeQwenImageEditPlus", "Reroute",
})


def check_graph(graph, *, tela=False):
    allowed = {"TelaImage"} if tela else LOCAL_NODES
    if not isinstance(graph, dict) or not graph:
        raise ValueError("E_IMAGE_LOCAL_ONLY 空工作流")
    unknown = {str(node.get("class_type")) for node in graph.values()
               if node.get("class_type") not in allowed or node.get("api_node")}
    if unknown:
        raise ValueError("E_IMAGE_LOCAL_ONLY 图片节点未经本地执行核对 " + ", ".join(sorted(unknown)))


def local_url(url):
    """Reject userinfo, ambiguous authority, host aliases and remote origins before I/O."""
    if not isinstance(url, str) or any(ord(c) <= 32 for c in url) or "\\" in url:
        raise ValueError("E_IMAGE_LOCAL_ONLY 无效本机地址")
    parts = urlsplit(url)
    host = parts.hostname
    if (parts.scheme not in ("http", "https") or parts.username is not None or parts.fragment
            or host not in ("127.0.0.1", "localhost", "::1")):
        raise ValueError("E_IMAGE_LOCAL_ONLY 只允许本机图片服务 127.0.0.1、localhost 或 [::1]")
    authority = "[::1]" if host == "::1" else "127.0.0.1"
    if parts.port is not None:
        authority += f":{parts.port}"
    return urlunsplit((parts.scheme, authority, parts.path, parts.query, ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("E_IMAGE_LOCAL_ONLY 图片请求禁止重定向")


def open_local(request, *, timeout):
    if isinstance(request, str):
        request = local_url(request)
    else:
        request.full_url = local_url(request.full_url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    return opener.open(request, timeout=timeout)

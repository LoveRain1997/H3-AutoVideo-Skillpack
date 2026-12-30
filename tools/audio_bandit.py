"""Bandit v2 影视三轨分离（speech / music / sfx）的本地 PyTorch 推理实现。

模型是 44.1 kHz 立体声、8 秒窗（2 秒步进）重叠相加的频带掩码网络：STFT →
64 个对数频带编码 → 16 层交替沿时间/沿频带的残差 GRU → 每轨独立掩码头。
结构依据 kwatcharasupat/bandit-v2（Apache License 2.0）的公开模型与检查点键名编写，
仅保留推理路径；权重来自 Bandit-v2-Multi 社区检查点（checkpoint-multi.ckpt）。
"""

import math
from pathlib import Path

STEMS = ("speech", "music", "sfx")
RATE = 44100
N_FFT = 2048
HOP = 512
CHUNK_SECONDS = 8
STEP_SECONDS = 2
BANDS = 64
EMB_DIM = 128


def _torch():
    import importlib.util
    import sys

    if importlib.util.find_spec("torch") is None:
        # 复用已部署的 Qwen TTS 服务 venv 里的 torch，不重复安装一整套 CUDA 轮子。
        import audio_production as audio

        qwen = audio.locations().get("qwen")
        site = qwen / ".venv/Lib/site-packages" if qwen else None
        if site and site.is_dir():
            sys.path.insert(0, str(site))
    import torch

    return torch


def _build(torch, state):
    nn = torch.nn
    numpy = __import__("numpy")

    def fill(module, prefix):
        weights = {}
        for key in module.state_dict():
            source = f"model.{prefix}.{key}"
            if source not in state:
                raise ValueError(f"Bandit 权重缺少 {source}")
            weights[key] = state[source]
        module.load_state_dict(weights)
        return module

    class ResidualBandRNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.norm = nn.LayerNorm(EMB_DIM)
            self.rnn = nn.GRU(EMB_DIM, 2 * EMB_DIM, batch_first=True, bidirectional=True)
            self.fc = nn.Linear(4 * EMB_DIM, EMB_DIM)

        def forward(self, x):
            y, _ = self.rnn(self.norm(x).flatten(0, 1))
            return (x + self.fc(y).reshape_as(x)).transpose(1, 2)

    class Bandit(nn.Module):
        def __init__(self):
            super().__init__()
            if "model.stft.window" not in state:
                raise ValueError("Bandit 权重缺少 STFT 窗")
            self.register_buffer("window", state["model.stft.window"].float())
            self.blocks = nn.ModuleList(
                fill(ResidualBandRNN(), f"tf_model.seqband.{2 * i}") for i in range(16)
            )
            self.encoders = nn.ModuleList()
            self.heads = nn.ModuleDict({stem: nn.ModuleList() for stem in STEMS})
            self.bands = []
            for i, center in enumerate(numpy.geomspace(1, N_FFT // 2, BANDS)):
                weight = state[f"model.mask_estim.speech.freq_weights/{i}"].float()
                start = math.floor(float(center) / 2 ** (10 / BANDS))
                self.bands.append(slice(start, start + len(weight)))
                self.register_buffer(f"freq_weight_{i}", weight)
                width = 2 * len(weight)
                encoder = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, EMB_DIM))
                self.encoders.append(fill(encoder, f"band_split.norm_fc_modules.{i}.combined"))
                for stem in STEMS:
                    head = nn.Sequential(
                        nn.LayerNorm(EMB_DIM),
                        nn.Sequential(nn.Linear(EMB_DIM, 4 * EMB_DIM), nn.Tanh()),
                        nn.Sequential(nn.Linear(4 * EMB_DIM, 2 * width), nn.GLU()),
                    )
                    self.heads[stem].append(
                        fill(head, f"mask_estim.{stem}.norm_mlp.{i}.combined")
                    )

        def forward(self, stereo):
            # stereo: (channels, samples) —— 两个声道作为 batch 维，共用同一套模型。
            spec = torch.stft(
                stereo, N_FFT, HOP, window=self.window, return_complex=True
            ).transpose(1, 2)
            feature = torch.view_as_real(spec / self.window.norm())
            encoded = torch.stack(
                [layer(feature[:, :, band].flatten(2)) for layer, band in zip(self.encoders, self.bands)],
                dim=1,
            )
            hidden = encoded
            for block in self.blocks:
                hidden = block(hidden)
            outputs = []
            for stem in STEMS:
                mask = torch.zeros_like(spec)
                for i, (head, band) in enumerate(zip(self.heads[stem], self.bands)):
                    value = torch.view_as_complex(head(hidden[:, i]).unflatten(-1, (-1, 2)))
                    mask[:, :, band] += value * getattr(self, f"freq_weight_{i}")
                outputs.append(
                    torch.istft(
                        (spec * mask).transpose(1, 2), N_FFT, HOP, window=self.window,
                        length=stereo.size(-1),
                    )
                )
            return torch.stack(outputs)

    return Bandit()


def load(weight, device=None):
    torch = _torch()
    state = torch.load(str(weight), map_location="cpu", weights_only=True, mmap=True)
    if isinstance(state, dict) and "state_dict" in state:
        state = state["state_dict"]
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = _build(torch, state).eval().to(device)
    return model, torch, device


def separate(weight, source_wav, device=None):
    """分离 44.1 kHz 立体声 WAV，返回 (meta, {stem: float32 (frames, 2)})。"""
    import numpy as np
    import soundfile as sf

    model, torch, device = load(weight, device)
    audio, rate = sf.read(str(source_wav), dtype="float32", always_2d=True)
    if audio.shape[1] != 2 or rate != RATE:
        raise ValueError("Bandit 需要 44.1 kHz 立体声输入")
    chunk, step = CHUNK_SECONDS * rate, STEP_SECONDS * rate
    pad = chunk - step
    padded = np.pad(
        audio.T, ((0, 0), (pad, pad + (-len(audio)) % step)), mode="reflect"
    )
    output = np.zeros((len(STEMS), 2, len(audio)), dtype=np.float32)
    window = torch.hann_window(chunk, device=device) * (2 * step / chunk)
    with torch.inference_mode():
        for pos in range(0, padded.shape[1] - chunk + 1, step):
            segment = torch.from_numpy(np.ascontiguousarray(padded[:, pos : pos + chunk])).to(device)
            rendered = model(segment) * window
            start = pos - pad
            lo, hi = max(0, start), min(len(audio), start + chunk)
            output[:, :, lo:hi] += rendered[:, :, lo - start : hi - start].cpu().numpy()
    if not np.isfinite(output).all():
        raise ValueError("Bandit 输出包含非有限值")
    stems = {stem: output[i].T for i, stem in enumerate(STEMS)}
    meta = {
        "engine": "bandit",
        "stem_model": "Bandit-v2-Multi",
        "device": device if isinstance(device, str) else str(device),
        "samples": int(len(audio)),
        "seconds": round(len(audio) / rate, 3),
    }
    return meta, stems

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import lora_compat  # noqa: E402
import lora_prune  # noqa: E402


def write_safetensors(path: Path, tensors: dict[str, bytes]) -> None:
    header = {"__metadata__": {"format": "pt"}}
    offset = 0
    for name, data in tensors.items():
        header[name] = {"dtype": "U8", "shape": [len(data)],
                        "data_offsets": [offset, offset + len(data)]}
        offset += len(data)
    raw = json.dumps(header, separators=(",", ":")).encode("utf-8")
    raw += b" " * ((-len(raw)) % 8)
    with path.open("wb") as fh:
        fh.write(struct.pack("<Q", len(raw)))
        fh.write(raw)
        for data in tensors.values():
            fh.write(data)


class LoraCompatTests(unittest.TestCase):
    def test_v054_audio_target_is_unsupported(self):
        rec = lora_compat.evaluate(
            version="0.5.4",
            target_prefixes=["diffusion_model.blocks.*", "diffusion_model.audio_patch_proj"],
            binary_sha256="a" * 64,
        )
        self.assertEqual(rec["status"], "UNSUPPORTED_TARGET")
        self.assertIn("diffusion_model.audio_patch_proj", rec["unsupported_targets"])

    def test_v0519_audio_target_supported(self):
        rec = lora_compat.evaluate(
            version="0.5.19",
            target_prefixes=["diffusion_model.blocks.*", "diffusion_model.audio_patch_proj"],
            binary_sha256="a" * 64,
        )
        self.assertEqual(rec["unsupported_targets"], [])
        self.assertEqual(rec["status"], "UNVERIFIED_RUNTIME")

    def test_pruned_is_compatible_but_not_verified(self):
        rec = lora_compat.evaluate(
            version="0.5.4",
            target_prefixes=["diffusion_model.blocks.*", "diffusion_model.audio_patch_proj"],
            binary_sha256="a" * 64, pruned=True,
        )
        self.assertEqual(rec["status"], "COMPATIBLE_PRUNED")
        self.assertTrue(lora_compat.can_write(rec)[0])

    def test_unsupported_cannot_write(self):
        rec = lora_compat.evaluate(
            version="0.5.4",
            target_prefixes=["diffusion_model.audio_patch_proj"],
            binary_sha256="a" * 64,
        )
        self.assertFalse(lora_compat.can_write(rec)[0])


class LoraPruneTests(unittest.TestCase):
    def test_prune_preserves_retained_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.safetensors"
            dst = Path(td) / "dst.safetensors"
            write_safetensors(src, {
                "diffusion_model.blocks.0.weight": b"AAAA",
                "diffusion_model.audio_patch_proj.weight": b"BBBB",
            })
            result = lora_prune.prune(
                src, dst, ["diffusion_model.audio_patch_proj"],
                user_confirmed=True, reason="Tela 0.5.4 has no audio host linear",
            )
            self.assertEqual(result["removed_tensor_count"], 1)
            self.assertEqual(result["retained_tensor_count"], 1)
            self.assertEqual(result["retained_tensor_integrity"], "byte_identical")
            self.assertEqual(lora_prune.tensor_names(dst),
                             ["diffusion_model.blocks.0.weight"])

    def test_prune_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.safetensors"
            dst = Path(td) / "dst.safetensors"
            write_safetensors(src, {"diffusion_model.audio_patch_proj.weight": b"BBBB"})
            with self.assertRaises(lora_prune.PruneError):
                lora_prune.prune(src, dst, ["diffusion_model.audio_patch_proj"])

    def test_prune_never_overwrites_source(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.safetensors"
            write_safetensors(src, {"diffusion_model.audio_patch_proj.weight": b"BBBB"})
            with self.assertRaises(lora_prune.PruneError):
                lora_prune.prune(src, src, ["diffusion_model.audio_patch_proj"],
                                 user_confirmed=True)


if __name__ == "__main__":
    unittest.main()

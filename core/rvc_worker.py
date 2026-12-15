"""Processo isolado para o ambiente Python 3.12 do Applio instalado no Windows."""
import sys
import os
import json
import hashlib
import time
from pathlib import Path

start = time.perf_counter()
ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get("APPLIO_HOME", Path.home() / "AppData/Local/Applio"))
MODELS = APP / "data/runtime/rvc/models"
BACKEND = APP / "app/backend/applio"
WEIGHTS = ROOT / "vozes/jarvis_weights.pt"
SHA = "89a70cdd8d906a2b82b9539e6234a53591b754243d5103541efcf4c67f1d90f9"
sys.path.insert(0, str(BACKEND))
os.environ.update(HF_HUB_OFFLINE="1", OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1")
import numpy as np
import soxr
import soundfile as sf
import torch
torch.set_num_threads(4)
from rvc.lib.algorithm.synthesizers import Synthesizer
from rvc.lib.predictors.Swift import SwiftPredictor
from torch.nn import functional as F


def contentvec(w, audio):
    """HuBERT base do ContentVec. Lê os tensores mapeados, sem cópia do encoder."""
    def params(name):
        return w[name + ".weight"], w[name + ".bias"]

    x = audio[None, None]
    for i, stride in enumerate([5, 2, 2, 2, 2, 2, 2]):
        prefix = f"feature_extractor.conv_layers.{i}."
        x = F.conv1d(x, w[prefix + "conv.weight"], stride=stride)
        if i == 0:
            x = F.group_norm(x, 512, *params(prefix + "layer_norm"))
        x = F.gelu(x)
    x = F.layer_norm(x.transpose(1, 2), (512,), *params("feature_projection.layer_norm"))
    x = F.linear(x, *params("feature_projection.projection"))
    pos = "encoder.pos_conv_embed.conv."
    v = w[pos + "weight_v"]
    weight = v * (w[pos + "weight_g"] / torch.linalg.vector_norm(v, dim=(0, 1), keepdim=True))
    conv = F.conv1d(x.transpose(1, 2), weight, w[pos+"bias"], padding=64, groups=16)
    x = x + F.gelu(conv[:, :, :-1].transpose(1, 2))
    x = F.layer_norm(x, (768,), *params("encoder.layer_norm"))
    for i in range(12):
        prefix = f"encoder.layers.{i}."
        qkv = [F.linear(x, *params(prefix+"attention."+k+"_proj"))
               .reshape(1, -1, 12, 64).transpose(1, 2) for k in "qkv"]
        attn = F.scaled_dot_product_attention(*qkv).transpose(1, 2).reshape(1, -1, 768)
        x = x + F.linear(attn, *params(prefix+"attention.out_proj"))
        x = F.layer_norm(x, (768,), *params(prefix+"layer_norm"))
        hidden = F.gelu(F.linear(x, *params(prefix+"feed_forward.intermediate_dense")))
        x = x + F.linear(hidden, *params(prefix+"feed_forward.output_dense"))
        x = F.layer_norm(x, (768,), *params(prefix+"final_layer_norm"))
    return x


class Converter:
    def __init__(self):
        with WEIGHTS.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                raise ValueError("Modelo RVC diferente do validado para 48 kHz.")
        state = torch.load(WEIGHTS, weights_only=True, map_location="cpu")
        config = json.loads((BACKEND / "rvc/configs/48000.json").read_text())["model"]
        self.net = Synthesizer(1025, 32, sr=48000, use_f0=True, **config)
        del self.net.enc_q
        self.net.load_state_dict(state, strict=True)
        del state
        self.net.eval()
        for layer in self.net.modules():
            if torch.nn.utils.parametrize.is_parametrized(layer, "weight"):
                torch.nn.utils.parametrize.remove_parametrizations(layer, "weight")
        self.f0 = SwiftPredictor(str(MODELS / "predictors/swift.onnx"), threads=1)
        self.encoder = torch.load(MODELS / "embedders/contentvec/pytorch_model.bin",
                                  weights_only=True, map_location="cpu", mmap=True)

    @torch.inference_mode()
    def convert(self, src, dst, shift=0):
        src_path = Path(src)
        if not src_path.is_file() or src_path.stat().st_size < 100:
            raise ValueError("Áudio de origem ausente ou vazio")
        data, sr = sf.read(str(src_path), dtype="float32", always_2d=True)
        if not 0.08 <= len(data) / sr <= 35:
            raise ValueError("Duração inválida")
        x = soxr.resample(data.mean(axis=1), sr, 16000)
        pad = 3200
        signal = np.pad(x, pad, mode="reflect")
        hz = self.f0.infer_from_audio(signal, f0_max=520, thred=0.45)
        # Suavização mediana 3 pontos em frames vozeados para eliminar picos metálicos/robóticos
        if len(hz) >= 3:
            hz_smooth = hz.copy()
            for i in range(1, len(hz) - 1):
                if hz[i] > 0 and hz[i - 1] > 0 and hz[i + 1] > 0:
                    hz_smooth[i] = float(np.median(hz[i - 1 : i + 2]))
            hz = hz_smooth
        shift_eff = int(shift or int(os.environ.get("JARVIS_RVC_SHIFT", "0") or 0))
        hz *= 2 ** (shift_eff / 12)
        lo, hi = np.log1p(np.array([50., 1100.]) / 700)
        bins = 1 + 254 * (np.log1p(hz / 700) - lo) / (hi - lo)
        pitch = torch.from_numpy(bins.clip(1, 255).round()).long()
        feats = contentvec(self.encoder, torch.from_numpy(signal))
        feats = feats.repeat_interleave(2, dim=1)
        n = min(feats.shape[1], len(hz))
        out = self.net.infer(feats[:, :n], torch.tensor([n]), pitch[None, :n],
                             torch.from_numpy(hz[:n]).float()[None], torch.tensor([0]))
        y = out[0][0, 0].numpy()[pad*3:(pad+len(x))*3]
        peak = np.max(np.abs(y))
        if not np.isfinite(peak) or peak < 0.005:
            raise ValueError("Conversão sem áudio")
        y = y * (0.88 / peak)
        y[:480] *= np.linspace(0, 1, 480)
        y[-480:] *= np.linspace(1, 0, 480)
        sf.write(dst, y, 48000, subtype="PCM_16")


if __name__ == "__main__":
    pipe, sys.stdout = sys.stdout, sys.stderr
    engine = Converter()
    print("ready", round(time.perf_counter()-start, 2), file=pipe, flush=True)
    for line in sys.stdin:
        try:
            t = time.perf_counter()
            engine.convert(**json.loads(line))
            result = "ok " + str(round(time.perf_counter()-t, 3))
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            result = "erro"
        print(result, file=pipe, flush=True)

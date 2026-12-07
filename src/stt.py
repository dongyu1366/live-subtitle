"""faster-whisper wrapper. Preloads pip-installed CUDA libs (no LD_LIBRARY_PATH needed)."""
import ctypes
import glob
import site
from dataclasses import dataclass


def _preload_cuda() -> None:
    for sp in site.getsitepackages():
        for pat in ("nvidia/cublas/lib/libcublas.so.12", "nvidia/cublas/lib/libcublasLt.so.12",
                    "nvidia/cudnn/lib/libcudnn.so.9"):
            for path in glob.glob(f"{sp}/{pat}"):
                ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)


_preload_cuda()
from faster_whisper import WhisperModel  # noqa: E402


@dataclass
class Seg:
    start: float
    end: float
    text: str
    avg_logprob: float
    no_speech_prob: float
    compression_ratio: float


class Transcriber:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = WhisperModel(cfg["model"], device=cfg["device"], compute_type=cfg["compute_type"])

    def transcribe(self, audio, vad: bool = True) -> list[Seg]:
        segments, _ = self.model.transcribe(
            audio, language=self.cfg["language"], beam_size=self.cfg["beam_size"],
            vad_filter=vad, vad_parameters={"min_silence_duration_ms": 500} if vad else None,
            condition_on_previous_text=False,
        )
        return [Seg(s.start, s.end, s.text.strip(), s.avg_logprob, s.no_speech_prob, s.compression_ratio)
                for s in segments if s.text.strip()]

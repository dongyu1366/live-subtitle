"""Transcribe a wav file with faster-whisper and report speed.

Usage: uv run python eval/stt_test.py <wav> [model] [device]
"""
import sys
import time

from faster_whisper import WhisperModel

wav = sys.argv[1]
model_name = sys.argv[2] if len(sys.argv) > 2 else "large-v3"
device = sys.argv[3] if len(sys.argv) > 3 else "cuda"

t0 = time.perf_counter()
model = WhisperModel(model_name, device=device, compute_type="int8_float16" if device == "cuda" else "int8")
print(f"model load: {time.perf_counter() - t0:.1f}s")

t0 = time.perf_counter()
segments, info = model.transcribe(
    wav, language="ja", vad_filter=True, beam_size=1,
    condition_on_previous_text=False,
)
n = 0
for s in segments:
    n += 1
    print(f"[{s.start:6.1f}-{s.end:6.1f}] {s.text.strip()}")
dt = time.perf_counter() - t0
print(f"\naudio {info.duration:.0f}s, transcribe {dt:.1f}s, RTF {dt / info.duration:.2f}, segments {n}")

"""Offline pipeline: wav -> STT -> filter -> translate -> bilingual SRT.

Usage: uv run python src/offline.py <wav> [out.srt]
"""
import sys
import time
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from filters import reason_to_drop  # noqa: E402
from stt import Transcriber  # noqa: E402
from translate import Translator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def ts(sec: float) -> str:
    ms = int(sec * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main() -> None:
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    wav = sys.argv[1]
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "logs" / (Path(wav).stem + ".srt"))

    tr = Transcriber(cfg["stt"])
    mt = Translator(cfg)
    mt.translate("こんにちは"); mt.history.clear()  # warm-up

    t0 = time.perf_counter()
    segs = tr.transcribe(wav)
    t_stt = time.perf_counter() - t0

    kept, prev = [], None
    for s in segs:
        why = reason_to_drop(s, cfg["filter"], prev)
        if why:
            print(f"DROP[{why}] {s.start:6.1f}-{s.end:6.1f} (lp={s.avg_logprob:.2f} ns={s.no_speech_prob:.2f}) {s.text}")
            continue
        kept.append(s); prev = s.text

    lines, tt = [], []
    for i, s in enumerate(kept, 1):
        t1 = time.perf_counter()
        zh = mt.translate(s.text)
        tt.append(time.perf_counter() - t1)
        print(f"[{s.start:6.1f}-{s.end:6.1f}] {s.text}\n               -> {zh}")
        lines.append(f"{i}\n{ts(s.start)} --> {ts(s.end)}\n{zh}\n{s.text}\n")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSTT {t_stt:.1f}s | kept {len(kept)}/{len(segs)} | translate avg {sum(tt)/max(len(tt),1):.2f}s | srt -> {out}")


if __name__ == "__main__":
    main()

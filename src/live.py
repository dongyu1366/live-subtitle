"""Live pipeline: YouTube live -> ffmpeg PCM -> VAD sentence cut -> STT -> translate -> SSE overlay.

Usage: uv run python src/live.py <youtube-url>
Overlay: http://localhost:<port>/   (OBS Browser Source works too)
"""
import json
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import server  # noqa: E402
from filters import reason_to_drop  # noqa: E402
from stt import Transcriber  # noqa: E402
from translate import Translator  # noqa: E402

import imageio_ffmpeg  # noqa: E402
from faster_whisper.vad import VadOptions, get_speech_timestamps  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SR = 16000


def audio_url(url: str) -> str:
    out = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "-g", "-f", "bestaudio/worst", url],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[0]


def start_ffmpeg(src: str) -> subprocess.Popen:
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-live_start_index", "-1",
           "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
           "-i", src, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "pipe:1"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)


def main() -> None:
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    L = cfg["live"]
    url = sys.argv[1]
    server.start(L["port"])
    print(f"overlay: http://localhost:{L['port']}/", flush=True)

    tr, mt = Transcriber(cfg["stt"]), Translator(cfg)
    mt.translate("こんにちは"); mt.history.clear()
    vad = VadOptions(min_silence_duration_ms=int(L["end_silence_sec"] * 1000), speech_pad_ms=200)

    proc = start_ffmpeg(audio_url(url))
    buf = np.zeros(0, dtype=np.float32)
    lock = threading.Lock()
    clock = {"t0": time.time(), "n": 0}   # wall-clock reference: samples received so far

    def reader():
        nonlocal buf
        while True:
            raw = proc.stdout.read(SR * 2 // 5)
            if not raw:
                print("ffmpeg ended:", proc.stderr.read().decode()[-300:], flush=True); break
            a = np.frombuffer(raw[: len(raw) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768
            with lock:
                buf = np.concatenate([buf, a])[-int(L["max_buffer_sec"] * SR):]
                clock["n"] += len(a)

    threading.Thread(target=reader, daemon=True).start()
    log = (ROOT / "logs" / f"live-{time.strftime('%Y%m%d-%H%M%S')}.jsonl").open("a", encoding="utf-8")
    prev = None
    print("running... Ctrl+C to stop", flush=True)
    while proc.poll() is None:
        time.sleep(L["poll_sec"])
        with lock:
            audio = buf.copy()
        if len(audio) < SR * L["min_segment_sec"]:
            continue
        ts = get_speech_timestamps(audio, vad)
        if not ts:
            with lock:  # keep only a short tail of silence
                buf = buf[-SR:] if len(buf) > SR else buf
            continue
        s, e = ts[0]["start"], ts[-1]["end"]
        tail_silence = (len(audio) - e) / SR
        too_long = (len(audio) - s) / SR >= L["max_segment_sec"]
        if tail_silence < L["end_silence_sec"] and not too_long:
            continue
        cut_end = len(audio) if too_long else e
        seg_audio = audio[max(0, s - int(0.2 * SR)):cut_end]
        t_cut = time.perf_counter()
        with lock:
            buf = buf[cut_end:] if len(buf) >= cut_end else buf[:0]
        if len(seg_audio) < SR * L["min_segment_sec"]:
            continue

        segs = tr.transcribe(seg_audio, vad=False)
        t_stt = time.perf_counter() - t_cut
        for seg in segs:
            why = reason_to_drop(seg, cfg["filter"], prev)
            if why:
                print(f"  drop[{why}] {seg.text}", flush=True); continue
            prev = seg.text
            t1 = time.perf_counter()
            zh = mt.translate(seg.text)
            t_mt = time.perf_counter() - t1
            lag = time.perf_counter() - t_cut
            msg = {"ja": seg.text, "zh": zh, "dur": round(len(seg_audio) / SR, 1),
                   "stt": round(t_stt, 2), "mt": round(t_mt, 2), "lag": round(lag, 2)}
            server.publish(msg)
            log.write(json.dumps(msg, ensure_ascii=False) + "\n"); log.flush()
            print(f"[dur {msg['dur']}s stt {msg['stt']}s mt {msg['mt']}s after-sentence {msg['lag']}s]\n  {seg.text}\n  -> {zh}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

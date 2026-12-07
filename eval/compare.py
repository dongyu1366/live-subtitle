"""Translate sample sentences with one or more Ollama models and report latency.

Usage: python eval/compare.py [--enhanced] [model ...]   (defaults to config.toml model)
"""
import json
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = tomllib.loads((ROOT / "config.toml").read_text())


CONTEXT = (
    "Context: this is a casual Japanese live stream (gaming/chatting) by a streamer. "
    "Keep the colloquial, energetic tone; do not make it formal. "
    "Preserve emotion (e.g. やばい, めっちゃ). "
    "Use Traditional Chinese characters only; never leave Japanese kana or English words untranslated."
)


def load_glossary() -> str:
    path = ROOT / "glossary/default.txt"
    rows = [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return "\n".join(rows)


def translate(model: str, text: str, enhanced: bool = False) -> tuple[str, float]:
    t = CFG["translate"]
    head = f"Translate the following {t['source_lang']} text into {t['target_lang']}. "
    if enhanced:
        head += CONTEXT + f"\nGlossary:\n{load_glossary()}\n"
    prompt = head + f"Output only the translation, no explanation.\n\n{text}"
    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "keep_alive": CFG["ollama"]["keep_alive"],
        "options": {"temperature": t["temperature"], "num_predict": t["max_tokens"]},
    }
    req = urllib.request.Request(
        CFG["ollama"]["host"] + "/api/generate",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)
    return out["response"].strip(), time.perf_counter() - start


def main() -> None:
    args = sys.argv[1:]
    enhanced = "--enhanced" in args
    args = [a for a in args if a != "--enhanced"]
    models = args or [CFG["ollama"]["translate_model"]]
    lines = [l for l in (ROOT / "eval/ja_samples.txt").read_text().splitlines() if l.strip()]
    for model in models:
        print(f"\n===== {model} =====")
        translate(model, "こんにちは", enhanced)  # warm-up, excluded from stats
        times = []
        for line in lines:
            zh, dt = translate(model, line, enhanced)
            times.append(dt)
            print(f"[{dt:.2f}s] {line}\n         -> {zh}")
        times.sort()
        print(f"avg {sum(times)/len(times):.2f}s  median {times[len(times)//2]:.2f}s  max {times[-1]:.2f}s")


if __name__ == "__main__":
    main()

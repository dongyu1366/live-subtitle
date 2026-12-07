"""Ollama translation with glossary and a short rolling context."""
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CONTEXT = (
    "Context: this is a casual Japanese live stream (gaming/chatting) by a streamer. "
    "Keep the colloquial, energetic tone; do not make it formal. "
    "Use Traditional Chinese characters only; never leave Japanese kana or English words untranslated."
)


def load_glossary(name: str = "default") -> str:
    path = ROOT / "glossary" / f"{name}.txt"
    rows = [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return "\n".join(rows)


class Translator:
    def __init__(self, cfg: dict, glossary: str = "default", use_history: bool = False):
        self.use_history = use_history
        self.host = cfg["ollama"]["host"]
        self.model = cfg["ollama"]["translate_model"]
        self.keep_alive = cfg["ollama"]["keep_alive"]
        self.t = cfg["translate"]
        self.glossary = load_glossary(glossary)
        self.history: list[tuple[str, str]] = []

    def translate(self, text: str) -> str:
        short = len(text) <= 6
        head = f"Translate the following {self.t['source_lang']} text into {self.t['target_lang']}. "
        if short:
            head += ("This is a very short utterance or exclamation; translate it literally and briefly. "
                     "Do not add any extra words. Traditional Chinese only.\n")
        else:
            head += CONTEXT + "\n"
        hits = [l for l in self.glossary.splitlines() if l.split("=")[0].strip() in text]
        if hits:
            head += "Glossary:\n" + "\n".join(hits) + "\n"
        if self.use_history and self.history:
            head += "Previous lines (for context only, do not translate them):\n"
            head += "\n".join(f"{ja} => {zh}" for ja, zh in self.history[-2:]) + "\n"
        prompt = head + f"Output only the translation of the last line, no explanation.\n\n{text}"
        body = {"model": self.model, "prompt": prompt, "stream": False, "think": False,
                "keep_alive": self.keep_alive,
                "options": {"temperature": self.t["temperature"], "num_predict": min(self.t["max_tokens"], 10 + 2 * len(text)),
                              "repeat_penalty": 1.15}}
        req = urllib.request.Request(self.host + "/api/generate", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            zh = json.load(r)["response"].strip()
        zh = self._guard(zh, text)
        self.history.append((text, zh))
        return zh

    @staticmethod
    def _guard(zh: str, src: str) -> str:
        """Cut degenerate repetition and runaway output; fall back to empty (caller may skip)."""
        for n in range(2, 8):
            for i in range(len(zh) - n * 3):
                unit = zh[i:i + n]
                if zh[i:i + n * 3] == unit * 3:
                    return zh[:i + n].strip()
        if len(zh) > 6 * len(src) + 20:
            return zh[:3 * len(src) + 10].strip()
        return zh

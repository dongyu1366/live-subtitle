"""Heuristics to drop Whisper hallucinations (silence/music turned into text)."""
from stt import Seg


def reason_to_drop(s: Seg, cfg: dict, prev_text: str | None) -> str | None:
    if any(b in s.text for b in cfg["blocklist"]):
        return "blocklist"
    if s.no_speech_prob > cfg["max_no_speech_prob"] and s.avg_logprob < cfg["min_avg_logprob"]:
        return "no_speech"
    if s.compression_ratio > cfg["max_compression_ratio"]:
        return "repetitive"
    dur = s.end - s.start
    if dur > cfg["long_segment_sec"] and len(s.text) / dur < cfg["min_chars_per_sec"]:
        return "too_sparse"
    if prev_text is not None and s.text == prev_text:
        return "duplicate"
    return None

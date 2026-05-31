"""Whisper word-level timestamps for burnt-in subtitles.

For shorts, burnt-in captions are non-negotiable: they boost retention
in silent autoplay (~85% of Shorts traffic). We use Whisper to align the
text to the audio precisely.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import load_settings

# Whisper expects ISO 639-1 codes.
_LANG_MAP = {
    "en": "en",
    "english": "en",
    "hi": "hi",
    "hindi": "hi",
}


def _normalise_lang(lang: str) -> str:
    return _LANG_MAP.get((lang or "en").lower(), "en")


def extract_timestamps(audio_path: Path, *, language: str = "en") -> list[dict[str, Any]]:
    """Run Whisper on ``audio_path`` and return its segment timings.

    The result is also persisted alongside the audio as ``timestamps.json``.
    """
    settings = load_settings()
    whisper_cfg = settings.get("whisper") or {}
    model_size = str(whisper_cfg.get("model") or "base")
    lang = _normalise_lang(language)

    import whisper  # noqa: PLC0415

    print(f"[whisper] loading model `{model_size}`")
    model = whisper.load_model(model_size)
    print(f"[whisper] transcribing `{audio_path}` (lang={lang})")
    result = model.transcribe(str(audio_path), language=lang, word_timestamps=True)

    segments: list[dict[str, Any]] = []
    for seg in result.get("segments", []) or []:
        words = []
        for w in seg.get("words", []) or []:
            words.append(
                {
                    "word": str(w.get("word", "")).strip(),
                    "start": float(w.get("start", 0.0)),
                    "end": float(w.get("end", 0.0)),
                }
            )
        segments.append(
            {
                "text": str(seg.get("text", "")).strip(),
                "start": float(seg.get("start", 0.0)),
                "end": float(seg.get("end", 0.0)),
                "words": words,
            }
        )

    out_path = Path(audio_path).with_name(
        f"timestamps_{lang}.json" if not Path(audio_path).name.startswith("narration_") else
        f"timestamps_{Path(audio_path).stem.split('_')[-1]}.json"
    )
    out_path.write_text(
        json.dumps(segments, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[whisper] timestamps -> {out_path}")
    return segments

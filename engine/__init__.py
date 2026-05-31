"""Cricket Factory — vertical 9:16 cricket documentary short pipeline.

The pipeline produces one short MP4 per language from a single hand-curated
story JSON. There is no broadcast footage used — every scene is rendered
from Manim or ffmpeg primitives, so the output is copyright-safe.

Module layout
-------------
- ``scenes``                 Manim scene classes (title, stat, pitch, etc.)
- ``voice_generator``        ElevenLabs TTS for any configured language
- ``timestamp_extractor``    Whisper word-level timing (optional)
- ``video_assembler``        ffmpeg trim/concat/mux/burn-subs for vertical 1080x1920
- ``music_mixer``            Optional BGM with auto-ducking under narration
- ``short_renderer``         Orchestrator — story.json + lang -> final MP4
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

__all__ = [
    "PROJECT_ROOT",
    "load_settings",
    "load_voices",
    "BACKGROUND_COLOR",
    "ACCENT_COLOR",
    "BODY_COLOR",
    "DIM_COLOR",
]

# Repository root (this project is standalone — not nested under another pipeline).
PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]

# Cinematic palette tuned for the cricket documentary look.
BACKGROUND_COLOR: str = "#08090F"
ACCENT_COLOR: str = "#F5C84B"        # warm gold
BODY_COLOR: str = "#F4F5F7"
DIM_COLOR: str = "#8B95A8"


def load_settings() -> dict[str, Any]:
    """Load ``config/settings.json`` from the repository root.

    Environment variables override JSON values (useful in CI):
    - ``ELEVENLABS_API_KEY``
    - ``ANTHROPIC_API_KEY``
    """
    cfg_path = PROJECT_ROOT / "config" / "settings.json"
    if cfg_path.is_file():
        try:
            settings: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            settings = {}
    else:
        settings = {}

    if os.environ.get("ELEVENLABS_API_KEY"):
        settings["elevenlabs_api_key"] = os.environ["ELEVENLABS_API_KEY"]
    if os.environ.get("ANTHROPIC_API_KEY"):
        settings["anthropic_api_key"] = os.environ["ANTHROPIC_API_KEY"]
    return settings


def load_voices() -> dict[str, Any]:
    """Load the per-language voice configuration."""
    p = PROJECT_ROOT / "config" / "voices.json"
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))

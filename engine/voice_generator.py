"""ElevenLabs TTS for cricket documentary shorts (English + Hindi).

The generator produces *one MP3 per scene* per language, then concatenates
them into a single ``narration_{lang}.mp3`` track aligned to the scene
schedule built by :mod:`engine.short_renderer`.

Why one MP3 per scene (and not one big monolithic call)?
--------------------------------------------------------
- Lets us pad each scene's audio precisely to its declared visual
  duration so the EN and HI versions stay frame-aligned visually.
- Lets us regenerate a single scene's narration without re-billing the
  entire short.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from shutil import which
from typing import Any, Mapping, Sequence

from . import load_settings, load_voices


# ────────────────────── ffmpeg helpers ──────────────────────


def _ffmpeg() -> str:
    exe = which("ffmpeg")
    if not exe:
        raise EnvironmentError("ffmpeg not on PATH")
    return exe


def _ffprobe() -> str:
    exe = which("ffprobe")
    if not exe:
        raise EnvironmentError("ffprobe not on PATH")
    return exe


def _duration(path: Path) -> float:
    raw = subprocess.check_output(
        [
            _ffprobe(),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _post_process(mp3_path: Path, *, target_lufs: float) -> None:
    """In-place trim trailing silence + EBU R128 loudnorm."""
    if not mp3_path.is_file():
        return
    tmp = mp3_path.with_suffix(mp3_path.suffix + ".norm.mp3")
    af = (
        "silenceremove=stop_periods=-1:stop_duration=0.25:stop_threshold=-40dB,"
        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11"
    )
    subprocess.run(
        [
            _ffmpeg(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(mp3_path),
            "-af",
            af,
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            str(tmp),
        ],
        check=True,
    )
    shutil.move(str(tmp), str(mp3_path))


def _pad_to(mp3_path: Path, dst: Path, *, target_seconds: float) -> Path:
    """Pad ``mp3_path`` with trailing silence so it reaches ``target_seconds``.

    Never truncates. The caller is responsible for choosing a
    ``target_seconds`` that is >= the source duration (in our pipeline we
    compute ``target = max(declared_scene_duration, raw_audio_duration) +
    voice_pad`` so the visual scene auto-extends to fit the narration
    instead of cutting it off).
    """
    cur = _duration(mp3_path)
    target_seconds = max(cur, float(target_seconds))
    if abs(cur - target_seconds) < 0.05:
        if mp3_path != dst:
            shutil.copyfile(str(mp3_path), str(dst))
        return dst

    pad = target_seconds - cur
    subprocess.run(
        [
            _ffmpeg(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(mp3_path),
            "-af",
            f"apad=pad_dur={pad:.3f}",
            "-t",
            f"{target_seconds:.3f}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            str(dst),
        ],
        check=True,
    )
    return dst


def _concat_mp3s(parts: Sequence[Path], dst: Path) -> Path:
    """Concat MP3s losslessly via the concat demuxer."""
    import tempfile

    with tempfile.NamedTemporaryFile(
        "w", suffix=".txt", delete=False, encoding="utf-8"
    ) as fh:
        listfile = Path(fh.name)
        for p in parts:
            path_str = str(p.resolve()).replace("\\", "/").replace("'", r"\''")
            fh.write(f"file '{path_str}'\n")
    try:
        subprocess.run(
            [
                _ffmpeg(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listfile),
                "-c",
                "copy",
                str(dst),
            ],
            check=True,
        )
    finally:
        try:
            listfile.unlink()
        except OSError:
            pass
    return dst


# ────────────────────── ElevenLabs call ──────────────────────


def _voice_settings_for(lang: str) -> dict[str, Any]:
    voices = load_voices()
    cfg = voices.get(lang) or voices.get("en") or {}
    return {
        "voice_id": str(cfg.get("voice_id") or ""),
        "model_id": str(cfg.get("model_id") or "eleven_multilingual_v2"),
        "stability": float(cfg.get("stability", 0.5)),
        "similarity_boost": float(cfg.get("similarity_boost", 0.85)),
        "style": float(cfg.get("style", 0.3)),
        "use_speaker_boost": bool(cfg.get("use_speaker_boost", True)),
    }


def _generate_one(text: str, dst: Path, *, lang: str, api_key: str, target_lufs: float) -> None:
    cfg = _voice_settings_for(lang)
    if not cfg["voice_id"]:
        raise RuntimeError(f"No voice_id configured for language `{lang}`")
    from elevenlabs.client import ElevenLabs  # noqa: PLC0415

    client = ElevenLabs(api_key=api_key)
    stream = client.text_to_speech.convert(
        voice_id=cfg["voice_id"],
        model_id=cfg["model_id"],
        text=text,
        voice_settings={
            "stability": cfg["stability"],
            "similarity_boost": cfg["similarity_boost"],
            "style": cfg["style"],
            "use_speaker_boost": cfg["use_speaker_boost"],
        },
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "wb") as fh:
        for chunk in stream:
            if chunk:
                fh.write(chunk)
    _post_process(dst, target_lufs=target_lufs)


# ────────────────────── public API ──────────────────────


def generate_scene_narrations(
    story: Mapping[str, Any],
    *,
    language: str,
    output_dir: Path,
) -> dict[int, dict[str, Any]]:
    """Generate per-scene MP3s for one language and pad them to fit the scene.

    For each scene we compute an *effective* duration:

        effective_duration = max(declared_scene_duration, raw_voice_duration) + voice_pad

    This guarantees we never truncate speech: if a scene's declared
    duration was too optimistic for the actual narration, the visual is
    extended later to match. The downstream caller reads the effective
    duration from each per-scene dict to know how long to render the
    matching Manim scene.

    Returns
    -------
    dict
        ``{scene_id: {"raw": Path, "padded": Path, "voice_duration": float,
        "effective_duration": float, "text": str}}``
    """
    settings = load_settings()
    api_key = str(settings.get("elevenlabs_api_key") or "").strip()
    if not api_key:
        raise RuntimeError(
            "ElevenLabs API key missing — set `elevenlabs_api_key` in "
            "config/settings.json (copy from config/settings.example.json)."
        )
    target_lufs = float((settings.get("audio") or {}).get("loudnorm_target_lufs", -14))
    voice_pad = float((settings.get("audio") or {}).get("voice_pad_seconds", 0.15))

    output_dir = Path(output_dir).resolve()
    (output_dir / "_raw").mkdir(parents=True, exist_ok=True)
    (output_dir / "_padded").mkdir(parents=True, exist_ok=True)

    out: dict[int, dict[str, Any]] = {}
    for scene in story.get("scenes") or []:
        sid = int(scene.get("id") or len(out) + 1)
        narration_map = scene.get("narration") or {}
        text = str(narration_map.get(language) or narration_map.get("en") or "").strip()
        if not text:
            print(f"[voice][{language}] scene {sid}: no narration — skipping")
            continue

        raw = output_dir / "_raw" / f"scene_{sid:02d}_{language}.mp3"
        padded = output_dir / "_padded" / f"scene_{sid:02d}_{language}.mp3"
        declared = max(2.0, float(scene.get("duration") or 5.0))

        if raw.is_file() and raw.stat().st_size > 1024:
            print(f"[voice][{language}] scene {sid}: cached ({raw.name})")
        else:
            print(f"[voice][{language}] scene {sid}: ElevenLabs ({len(text)} chars)")
            _generate_one(text, raw, lang=language, api_key=api_key, target_lufs=target_lufs)

        voice_duration = _duration(raw)
        effective_duration = max(declared, voice_duration) + voice_pad
        _pad_to(raw, padded, target_seconds=effective_duration)
        if voice_duration > declared:
            print(
                f"[voice][{language}] scene {sid}: auto-extending visual from "
                f"{declared:.1f}s -> {effective_duration:.1f}s (narration is {voice_duration:.1f}s)"
            )
        out[sid] = {
            "raw": raw,
            "padded": padded,
            "voice_duration": voice_duration,
            "effective_duration": effective_duration,
            "text": text,
        }
    return out


def stitch_full_narration(
    per_scene: Mapping[int, Mapping[str, Any]],
    *,
    output_path: Path,
) -> Path:
    """Concat padded per-scene MP3s into one ``narration_{lang}.mp3``."""
    parts = [Path(v["padded"]) for _, v in sorted(per_scene.items())]
    if not parts:
        raise RuntimeError("No per-scene narrations to stitch")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _concat_mp3s(parts, output_path)
    return output_path

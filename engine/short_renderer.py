"""Top-level orchestrator: story.json + language -> final short MP4.

Pipeline (per language):
    1. Render each scene to a silent MP4 via :mod:`scenes`.
    2. Generate per-scene ElevenLabs narration in the target language,
       padded so each scene's audio matches its visual duration.
    3. Stitch padded per-scene MP3s into one ``narration_{lang}.mp3``.
    4. (Optional) Mix narration with background music (auto-ducked).
    5. Run Whisper on the final narration for word-level timestamps.
    6. Assemble the silent reel + audio + burnt-in ASS subtitles into
       ``short_{lang}.mp4`` and write a QA report next to it.

Visual scenes are language-agnostic for graphics that only show numbers
(stat cards, pitch shots) — but localised text (title, sublabel,
quotes, outro headline) means we render the scene pool *per language*.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import PROJECT_ROOT, load_settings
from .music_mixer import mix_voice_with_music, resolve_music_path
from .scenes import render_scene_to_mp4
from .subtitle_builder import build_canonical_segments
from .video_assembler import assemble_short
from .voice_generator import generate_scene_narrations, stitch_full_narration


# ────────────────────── helpers ──────────────────────


def load_story(story_id: str) -> dict[str, Any]:
    """Load a story JSON from ``cricket_factory/stories/<id>.json``."""
    candidates = [
        PROJECT_ROOT / "stories" / f"{story_id}.json",
        PROJECT_ROOT / "stories" / f"{story_id}",
    ]
    for p in candidates:
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        f"Story `{story_id}` not found under {PROJECT_ROOT / 'stories'}"
    )


def _output_dir_for(story: Mapping[str, Any]) -> Path:
    settings = load_settings()
    root = PROJECT_ROOT / str(settings.get("output_dir", "output"))
    return root / str(story.get("story_id") or "story")


# ────────────────────── per-language render ──────────────────────


def render_short(
    story: Mapping[str, Any],
    *,
    language: str,
) -> Path:
    """Render the short for one language and return the path to the MP4.

    Pipeline ordering matters: we generate audio FIRST so we know each
    scene's actual voice duration, then render the Manim visuals at
    those effective durations. This way the narration never gets cut
    off by an over-optimistic declared scene length in the story JSON.
    """
    settings = load_settings()
    v_cfg = settings.get("video") or {}
    width = int(v_cfg.get("resolution_width") or 1080)
    height = int(v_cfg.get("resolution_height") or 1920)
    fps = int(v_cfg.get("fps") or 30)
    xfade_duration = 0.25

    s_cfg = settings.get("subtitles") or {}
    if language == "hi":
        sub_font = str(s_cfg.get("font_hi") or "Nirmala UI")
    else:
        sub_font = str(s_cfg.get("font_en") or "Haettenschweiler")

    out_dir = _output_dir_for(story)
    out_dir.mkdir(parents=True, exist_ok=True)

    scenes = list(story.get("scenes") or [])
    if not scenes:
        raise RuntimeError("story has no scenes")

    # 1) Generate per-scene narrations FIRST so we know how long each
    #    scene actually needs to be on screen.
    voice_dir = out_dir / f"_voice_{language}"
    print(f"\n[render][{language}] -- generating narrations --")
    per_scene = generate_scene_narrations(
        story, language=language, output_dir=voice_dir
    )
    if not per_scene:
        raise RuntimeError(f"No narrations generated for language `{language}`")

    # 2) Compute the effective duration for each scene (audio-driven).
    #    Scenes without narration fall back to their declared duration.
    scene_durations: list[float] = []
    for scene in scenes:
        sid = int(scene.get("id") or len(scene_durations) + 1)
        if sid in per_scene:
            scene_durations.append(float(per_scene[sid]["effective_duration"]))
        else:
            scene_durations.append(max(2.0, float(scene.get("duration") or 5.0)))

    # 3) Render each scene to a silent MP4 at its effective duration.
    scenes_dir = out_dir / f"_scenes_{language}"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    scene_files: list[Path] = []
    print(f"\n[render][{language}] -- rendering {len(scenes)} scenes --")
    for idx, scene in enumerate(scenes):
        sid = int(scene.get("id") or idx + 1)
        path = scenes_dir / f"scene_{sid:02d}.mp4"
        # We deliberately do not cache scene MP4s here: the effective
        # duration may have changed between runs (narration edited,
        # voice regenerated, etc.), and a stale cached scene would
        # produce a misaligned reel. Manim renders are cheap (~3-6s).
        target_duration = scene_durations[idx]
        # Pass the effective duration into the scene via a shallow copy
        # so the Manim ``BaseShortScene`` waits the correct extra time.
        scene_with_dur = {**scene, "duration": target_duration}
        print(
            f"[render][{language}] scene {sid}: {scene.get('type')}  "
            f"({target_duration:.1f}s)"
        )
        render_scene_to_mp4(
            scene_with_dur,
            story=story,
            language=language,
            output_path=path,
            width=width,
            height=height,
            fps=fps,
        )
        scene_files.append(path)

    # 4) Stitch the padded per-scene voice MP3s into one narration track.
    narration_path = out_dir / f"narration_{language}.mp3"
    stitch_full_narration(per_scene, output_path=narration_path)

    # 5) Optional music mix.
    music_path = resolve_music_path(story, PROJECT_ROOT)
    a_cfg = settings.get("audio") or {}
    if music_path is not None:
        mixed_path = out_dir / f"audio_{language}.mp3"
        print(f"[render][{language}] mixing music: {music_path.name}")
        mix_voice_with_music(
            narration_path,
            music_path,
            mixed_path,
            music_db_under_voice=float(a_cfg.get("music_db_under_voice", -22)),
            voice_target_lufs=float(a_cfg.get("loudnorm_target_lufs", -14)),
        )
        audio_for_assembly = mixed_path
    else:
        audio_for_assembly = narration_path

    # 6) Build subtitle segments from canonical narration text — no
    #    Whisper required. Hindi ``base`` Whisper transcribes ~30% of
    #    Devanagari speech as Urdu/Perso-Arabic script, so we avoid it
    #    altogether and time chunks linearly across the spoken window.
    print(f"\n[render][{language}] -- building subtitles --")
    timestamps = build_canonical_segments(
        story=story,
        language=language,
        per_scene_voice=per_scene,
        scene_durations=scene_durations,
        xfade_duration=xfade_duration,
    )

    # 7) Assemble.
    print(f"\n[render][{language}] -- assembling final short --")
    final_path = out_dir / f"short_{language}.mp4"
    assemble_short(
        scene_files=scene_files,
        scene_durations=scene_durations,
        audio_file=audio_for_assembly,
        timestamps=timestamps,
        output_path=final_path,
        width=width,
        height=height,
        fps=fps,
        xfade_duration=xfade_duration,
        subtitle_font=sub_font,
        subtitle_font_size=int(s_cfg.get("font_size", 64)),
        subtitle_margin_bottom=int(s_cfg.get("margin_bottom_px", 380)),
        subtitle_primary_hex=str(s_cfg.get("primary_color", "#FFFFFF")),
        subtitle_highlight_hex=str(s_cfg.get("highlight_color", "#F5C84B")),
        subtitle_outline_px=int(s_cfg.get("outline_px", 5)),
    )
    return final_path


def render_short_multi(
    story_id: str,
    *,
    languages: Sequence[str] = ("en", "hi"),
) -> dict[str, Path]:
    """Render a short in every requested language. Returns {lang: mp4_path}."""
    story = load_story(story_id)
    out: dict[str, Path] = {}
    for lang in languages:
        path = render_short(story, language=lang)
        out[lang] = path
    print("\n[render] all done:")
    for lang, p in out.items():
        print(f"  [{lang}] -> {p}")
    return out

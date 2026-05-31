"""Build Whisper-shaped subtitle segments from canonical story text.

Why not just use Whisper?
-------------------------
Whisper's ``base`` model gets Hindi audio wrong about 30% of the time —
it frequently outputs Urdu (Perso-Arabic) script for Hindi speech
because the two languages are phonetically near-identical. Even when
the script is right, it sometimes mis-transcribes English technical
terms inside a Hindi narration ("Subscribe" → "Subhash krii"). Using
a bigger model (``small``, ``medium``) helps but adds 60-200s to every
render and increases RAM usage.

We already know exactly what the narrator says (it's literally in
``story.scenes[i].narration[lang]``). All we need from Whisper would
have been *word-level timing*. We get "good enough" timing by
distributing the canonical chunks linearly across each scene's known
voice duration — humans speak at roughly constant character-per-second
rate, so within a single scene (~5-7s) the timing error is well under
the ~300ms threshold where viewers notice.

This module produces a list of dicts in the exact shape that
:func:`engine.video_assembler.build_ass_subtitles` consumes, so the
ASS file rendering stays unchanged.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence


_WORD_RE = re.compile(r"\S+")


def _split_into_chunks(text: str, *, chars_per_chunk: int = 28) -> list[str]:
    """Greedy-pack ``text`` into 3-5 word chunks of <= ``chars_per_chunk``.

    We split on whitespace then greedily concatenate words until the
    next word would push us over the budget. Multi-script text (e.g.
    Hindi with embedded English words) is handled naturally because
    we just count Unicode codepoints.
    """
    words = _WORD_RE.findall(text or "")
    if not words:
        return []
    chunks: list[str] = []
    buf: list[str] = []
    buf_chars = 0
    for w in words:
        extra = len(w) + (1 if buf else 0)
        if buf_chars + extra > chars_per_chunk and buf:
            chunks.append(" ".join(buf))
            buf = [w]
            buf_chars = len(w)
        else:
            buf.append(w)
            buf_chars += extra
    if buf:
        chunks.append(" ".join(buf))
    return chunks


def build_canonical_segments(
    *,
    story: Mapping[str, Any],
    language: str,
    per_scene_voice: Mapping[int, Mapping[str, Any]],
    scene_durations: Sequence[float],
    xfade_duration: float = 0.0,
    chars_per_chunk: int = 28,
    chunk_hang_seconds: float = 0.15,
) -> list[dict[str, Any]]:
    """Build subtitle segments aligned to the final reel timeline.

    Parameters
    ----------
    story
        The loaded story JSON (used to look up per-scene narration text).
    language
        The narration language ("en", "hi", ...).
    per_scene_voice
        Output of :func:`engine.voice_generator.generate_scene_narrations` —
        used for each scene's actual ``voice_duration`` (the speech window
        within which the chunks should appear).
    scene_durations
        The per-scene visual durations actually used in assembly (in
        scene-order — i.e. the same list you pass to the assembler).
    xfade_duration
        Crossfade duration in the final reel. If > 0, each scene starts
        ``xfade_duration`` earlier than its raw cumulative-offset because
        the previous scene's tail overlaps with this scene's head. We
        compensate so the subtitle for scene N appears exactly when its
        audio begins.

    Returns
    -------
    list[dict]
        One pseudo-segment per chunk, in the shape Whisper would produce
        (``{"text", "start", "end", "words"}``) so the ASS builder needs
        no changes.
    """
    scenes = list(story.get("scenes") or [])
    if not scenes:
        return []

    segments: list[dict[str, Any]] = []
    cumulative = 0.0

    for idx, scene in enumerate(scenes):
        sid = int(scene.get("id") or idx + 1)
        per_scene_info = per_scene_voice.get(sid)
        if per_scene_info is None:
            # No narration for this scene — still advance the clock.
            cumulative += float(scene_durations[idx])
            continue

        narration_map = scene.get("narration") or {}
        text = str(
            narration_map.get(language) or narration_map.get("en") or ""
        ).strip()
        if not text:
            cumulative += float(scene_durations[idx])
            continue

        scene_visual_duration = float(scene_durations[idx])
        voice_duration = float(per_scene_info.get("voice_duration") or scene_visual_duration)

        # The reel's wall-clock time at which this scene starts (audio side).
        # xfade shortens the visual reel between every pair of scenes; we
        # only need to compensate when caller actually applies xfade in
        # the assembler. (Default 0.0 lets us reason without it.)
        scene_start_wallclock = cumulative - idx * xfade_duration
        scene_start_wallclock = max(0.0, scene_start_wallclock)

        chunks = _split_into_chunks(text, chars_per_chunk=chars_per_chunk)
        if not chunks:
            cumulative += scene_visual_duration
            continue

        total_chars = sum(len(c) for c in chunks) or 1

        # Distribute chunks across the speech window proportional to
        # their character count (gives natural pacing — longer chunks
        # get more screen time). Tiny ``chunk_hang_seconds`` extends
        # each chunk's visible end so the eye has time to finish.
        chars_so_far = 0
        for chunk in chunks:
            chars_in_chunk = len(chunk)
            start_offset = (chars_so_far / total_chars) * voice_duration
            chars_so_far += chars_in_chunk
            end_offset = (chars_so_far / total_chars) * voice_duration

            seg_start = scene_start_wallclock + start_offset
            seg_end = scene_start_wallclock + end_offset + chunk_hang_seconds
            segments.append(
                {
                    "text": chunk,
                    "start": round(seg_start, 3),
                    "end": round(seg_end, 3),
                    # No word-level data; the ASS builder will treat this
                    # as one Dialogue line per chunk.
                    "words": [],
                }
            )

        cumulative += scene_visual_duration

    return segments

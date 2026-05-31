"""Trim → concat (xfade) → mux → burn subs → encode the final short.

Vertical 1080x1920 (9:16) for YouTube Shorts / Instagram Reels / TikTok.
Each scene MP4 is trimmed to its declared duration, the reel is built
with a 0.25s crossfade between scenes, then narration audio is muxed
and Whisper-derived word-level subtitles are burnt in.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from shutil import which
from typing import Any, Mapping, Sequence

from . import load_settings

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


def _stream_duration(path: Path, selector: str) -> float | None:
    try:
        raw = subprocess.check_output(
            [
                _ffprobe(),
                "-v",
                "error",
                "-select_streams",
                selector,
                "-show_entries",
                "stream=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            text=True,
        ).strip()
    except subprocess.CalledProcessError:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


# ────────────────────── ASS subtitle builder ──────────────────────


_LEADING_PUNCT_RE = re.compile(r"^[\s,.;:!?\-–—\"']+")


def _sec_to_ass(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    cs = int(round((t - int(t)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_text(s: str) -> str:
    return s.replace("\\", " ").replace("{", "(").replace("}", ")")


def _ass_color_from_hex(hex_str: str) -> str:
    """Convert ``#RRGGBB`` to ASS ``&H00BBGGRR``."""
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return "&H00FFFFFF"
    rr, gg, bb = h[0:2], h[2:4], h[4:6]
    return f"&H00{bb}{gg}{rr}"


def _chunk_words(words: Sequence[Mapping[str, Any]], *, chars_per_chunk: int = 28) -> list[dict[str, Any]]:
    """Group Whisper words into short caption chunks of ~3-5 words / ~28 chars.

    Vertical shorts have narrow safe-zones; long captions wrap into 2-3 lines
    which kills retention. Short, snappy chunks read better. We greedily pack
    words until adding the next one would exceed ``chars_per_chunk``.
    """
    chunks: list[dict[str, Any]] = []
    buf: list[Mapping[str, Any]] = []
    buf_chars = 0
    for w in words:
        word = str(w.get("word") or "").strip()
        if not word:
            continue
        extra = len(word) + (1 if buf else 0)
        if buf_chars + extra > chars_per_chunk and buf:
            chunks.append(_finalise_chunk(buf))
            buf = []
            buf_chars = 0
        buf.append(w)
        buf_chars += extra
    if buf:
        chunks.append(_finalise_chunk(buf))
    return chunks


def _finalise_chunk(words: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    text = " ".join(str(w.get("word") or "").strip() for w in words).strip()
    text = _LEADING_PUNCT_RE.sub("", text)
    return {
        "text": text,
        "start": float(words[0].get("start") or 0.0),
        "end": float(words[-1].get("end") or words[0].get("end") or 0.0),
    }


def build_ass_subtitles(
    segments: Sequence[Mapping[str, Any]],
    *,
    font: str = "Haettenschweiler",
    font_size: int = 64,
    margin_bottom: int = 380,
    primary_color_hex: str = "#FFFFFF",
    highlight_color_hex: str = "#F5C84B",
    outline_px: int = 5,
    pixel_width: int = 1080,
    pixel_height: int = 1920,
) -> str:
    """Render an ASS-format subtitle string from Whisper segments.

    For vertical shorts we re-chunk Whisper's segment text into 3-5 word
    pop-on captions. Each chunk gets one Dialogue line shown from its
    first word's start to its last word's end (+ a small hang time so
    the eye can finish reading).
    """
    primary = _ass_color_from_hex(primary_color_hex)
    secondary = _ass_color_from_hex(highlight_color_hex)
    outline_col = _ass_color_from_hex("#000000")
    back = "&H80000000"  # 50% black box behind for legibility on bright clips

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {pixel_width}\nPlayResY: {pixel_height}\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
        "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{font_size},{primary},{secondary},{outline_col},"
        f"{back},1,0,0,0,100,100,0,0,1,{outline_px},2,2,80,80,{margin_bottom},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines: list[str] = []
    for seg in segments:
        words = seg.get("words") or []
        if words:
            chunks = _chunk_words(words)
            for c in chunks:
                start = float(c["start"])
                end = max(start + 0.6, float(c["end"]) + 0.15)
                text = _ass_text(c["text"])
                if not text:
                    continue
                lines.append(
                    f"Dialogue: 0,{_sec_to_ass(start)},{_sec_to_ass(end)},Default,,0,0,0,,{text}"
                )
        else:
            # Fallback: one line per segment.
            start = float(seg.get("start") or 0.0)
            end = max(start + 0.6, float(seg.get("end") or start + 1.0))
            text = _ass_text(_LEADING_PUNCT_RE.sub("", str(seg.get("text") or "")))
            if text:
                lines.append(
                    f"Dialogue: 0,{_sec_to_ass(start)},{_sec_to_ass(end)},Default,,0,0,0,,{text}"
                )

    return header + "\n".join(lines) + "\n"


# ────────────────────── per-clip ops ──────────────────────


def _trim_to(
    src: Path,
    dst: Path,
    duration_seconds: float,
    *,
    width: int,
    height: int,
    fps: int,
) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    duration_seconds = max(0.5, duration_seconds)
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(src),
        "-t",
        f"{duration_seconds:.3f}",
        "-vf",
        f"scale={width}:{height}:flags=lanczos,fps={fps},format=yuv420p",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        str(dst),
    ]
    subprocess.run(cmd, check=True)
    return dst


def _concat_videos(parts: Sequence[Path], dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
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


def _concat_with_xfade(
    parts: Sequence[Path],
    dst: Path,
    *,
    xfade_duration: float,
    width: int,
    height: int,
    fps: int,
) -> Path:
    if not parts:
        raise RuntimeError("_concat_with_xfade: no parts")
    if len(parts) == 1 or xfade_duration <= 0:
        return _concat_videos(parts, dst)

    durations = [_duration(p) for p in parts]
    if any(d <= xfade_duration for d in durations):
        return _concat_videos(parts, dst)

    dst.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for p in parts:
        inputs.extend(["-i", str(p)])

    filter_parts: list[str] = []
    last_label = "[0:v]"
    running = durations[0]
    for i in range(1, len(parts)):
        offset = running - xfade_duration
        next_label = f"[v{i:02d}]"
        filter_parts.append(
            f"{last_label}[{i}:v]xfade=transition=fade:duration={xfade_duration:.3f}"
            f":offset={offset:.3f}{next_label}"
        )
        last_label = next_label
        running = running + durations[i] - xfade_duration

    filter_graph = ";".join(filter_parts)
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *inputs,
        "-filter_complex",
        filter_graph,
        "-map",
        last_label,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-s",
        f"{width}x{height}",
        str(dst),
    ]
    subprocess.run(cmd, check=True)
    return dst


def _mux_with_audio_and_subs(
    silent_video: Path,
    audio_path: Path,
    ass_path: Path | None,
    dst: Path,
    *,
    width: int,
    height: int,
    fps: int,
) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    vfilters = [f"scale={width}:{height}:flags=lanczos", f"fps={fps}", "format=yuv420p"]
    if ass_path is not None:
        # Windows path fix for ffmpeg subtitles filter.
        ass_str = str(ass_path.resolve()).replace("\\", "/").replace(":", r"\:")
        vfilters.append(f"subtitles='{ass_str}'")
    vf = ",".join(vfilters)

    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(silent_video),
        "-i",
        str(audio_path),
        "-vf",
        vf,
        "-af",
        "loudnorm=I=-14:TP=-1.5:LRA=11,apad",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True)
    return dst


# ────────────────────── QA ──────────────────────


def _run_qa(final: Path, *, qa_path: Path) -> list[str]:
    lines: list[str] = []
    has_fail = False

    total = _duration(final)
    lines.append(f"[info] duration {total:.1f}s")
    if total > 60.0:
        lines.append("[warn] > 60s — YT Shorts now supports up to 3min but <=60s is safer for reach")
    if total < 15.0:
        lines.append("[warn] < 15s — too short for retention to compound")

    v = _stream_duration(final, "v:0") or total
    a = _stream_duration(final, "a:0")
    if a is None:
        lines.append("[FAIL] no audio stream")
        has_fail = True
    else:
        delta = abs(v - a)
        if delta > 0.5:
            lines.append(f"[FAIL] av drift {delta:.2f}s (v={v:.2f} a={a:.2f})")
            has_fail = True
        else:
            lines.append(f"[PASS] av sync delta={delta:.2f}s")

    # Resolution check via ffprobe.
    try:
        raw = subprocess.check_output(
            [
                _ffprobe(),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "csv=p=0",
                str(final),
            ],
            text=True,
        ).strip()
        if raw:
            w_str, h_str = raw.split(",")[:2]
            w, h = int(w_str), int(h_str)
            if (w, h) == (1080, 1920):
                lines.append("[PASS] resolution 1080x1920 (vertical 9:16)")
            else:
                lines.append(f"[warn] resolution {w}x{h} (expected 1080x1920)")
    except (subprocess.CalledProcessError, ValueError):
        pass

    lines.append("\nSUMMARY: FAIL" if has_fail else "\nSUMMARY: PASS")
    qa_path.parent.mkdir(parents=True, exist_ok=True)
    qa_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


# ────────────────────── public API ──────────────────────


def assemble_short(
    *,
    scene_files: Sequence[Path],
    scene_durations: Sequence[float],
    audio_file: Path,
    timestamps: Sequence[Mapping[str, Any]] | None,
    output_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    xfade_duration: float = 0.25,
    subtitle_font: str = "Haettenschweiler",
    subtitle_font_size: int = 64,
    subtitle_margin_bottom: int = 380,
    subtitle_primary_hex: str = "#FFFFFF",
    subtitle_highlight_hex: str = "#F5C84B",
    subtitle_outline_px: int = 5,
) -> Path:
    """Assemble the final vertical short MP4 + QA report."""
    if len(scene_files) != len(scene_durations):
        raise ValueError("scene_files and scene_durations must be the same length")

    output_path = Path(output_path).resolve()
    work = output_path.parent / f"_assemble_{output_path.stem}"
    work.mkdir(parents=True, exist_ok=True)

    # 1) Normalise each scene clip to its declared duration.
    normalised: list[Path] = []
    for i, (src, dur) in enumerate(zip(scene_files, scene_durations)):
        out = work / f"part_{i:02d}.mp4"
        _trim_to(Path(src), out, float(dur), width=width, height=height, fps=fps)
        normalised.append(out)
    if not normalised:
        raise RuntimeError("No scenes to assemble")

    # 2) Concat with crossfade.
    silent_reel = work / "silent_reel.mp4"
    _concat_with_xfade(
        normalised,
        silent_reel,
        xfade_duration=xfade_duration,
        width=width,
        height=height,
        fps=fps,
    )

    # 3) Burn subs (if timestamps provided) + mux audio.
    ass_path: Path | None = None
    if timestamps:
        ass_path = work / "subs.ass"
        ass_path.write_text(
            build_ass_subtitles(
                timestamps,
                font=subtitle_font,
                font_size=subtitle_font_size,
                margin_bottom=subtitle_margin_bottom,
                primary_color_hex=subtitle_primary_hex,
                highlight_color_hex=subtitle_highlight_hex,
                outline_px=subtitle_outline_px,
                pixel_width=width,
                pixel_height=height,
            ),
            encoding="utf-8",
        )

    _mux_with_audio_and_subs(
        silent_reel,
        Path(audio_file),
        ass_path,
        output_path,
        width=width,
        height=height,
        fps=fps,
    )

    # 4) QA.
    qa_path = output_path.with_suffix(".qa.txt")
    lines = _run_qa(output_path, qa_path=qa_path)
    print("\n".join(lines))
    print(f"[assembler] FINAL: `{output_path}`")
    return output_path

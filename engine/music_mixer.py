"""Optional background-music mixer with auto-ducking under narration.

If the story JSON specifies ``music_file`` and that file exists under
``cricket_factory/media/music/``, this module pre-mixes a single stereo
WAV that is then muxed into the final video.

The ducking is implemented via ffmpeg's ``sidechaincompress`` filter:
the narration drives a compressor on the music bus so the music
automatically drops by ~12dB whenever the narrator speaks and recovers
during pauses.

If no music file is configured (or the file is missing), the function
falls back to returning the original narration path so the assembler
can mux it directly.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from shutil import which
from typing import Mapping


def _ffmpeg() -> str:
    exe = which("ffmpeg")
    if not exe:
        raise EnvironmentError("ffmpeg not on PATH")
    return exe


def mix_voice_with_music(
    voice_mp3: Path,
    music_file: Path | None,
    dst: Path,
    *,
    music_db_under_voice: float = -22.0,
    voice_target_lufs: float = -14.0,
) -> Path:
    """Produce a single ``dst.wav``/``.mp3`` containing voice + ducked music.

    If ``music_file`` is None or missing, ``voice_mp3`` is returned and
    no mix is performed. The caller must then mux ``voice_mp3`` directly
    into the silent reel.
    """
    if music_file is None or not Path(music_file).is_file():
        print("[music] no music file — voice-only mix")
        return voice_mp3

    dst.parent.mkdir(parents=True, exist_ok=True)
    # ffmpeg filter graph:
    #   [voice] loudnorm -> normalised voice (a_voice)
    #   [music] volume=<db> -> level music
    #   sidechaincompress threshold=0.05 ratio=8 attack=20 release=400
    #   amix a_voice + ducked music
    voice_db_gain = 0.0
    music_volume_factor = pow(10.0, music_db_under_voice / 20.0)

    filter_complex = (
        f"[0:a]loudnorm=I={voice_target_lufs}:TP=-1.5:LRA=11,asetpts=PTS-STARTPTS[a_voice];"
        f"[1:a]volume={music_volume_factor:.4f}[a_music_lo];"
        # Side-chain: a_voice triggers compressor on a_music_lo
        "[a_music_lo][a_voice]sidechaincompress=threshold=0.04:ratio=10:attack=15:release=350:makeup=1[a_music_ducked];"
        "[a_voice][a_music_ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
    )

    subprocess.run(
        [
            _ffmpeg(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(voice_mp3),
            "-stream_loop",
            "-1",
            "-i",
            str(music_file),
            "-filter_complex",
            filter_complex,
            "-map",
            "[aout]",
            "-shortest",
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


def resolve_music_path(story: Mapping[str, object], factory_root: Path) -> Path | None:
    """Look up the story's ``music_file`` inside ``media/music/``.

    Returns ``None`` if the story declares no music or the file is missing.
    """
    name = story.get("music_file")
    if not name or not isinstance(name, str):
        return None
    p = factory_root / "media" / "music" / name
    return p if p.is_file() else None

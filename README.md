# Cricket Factory

Vertical (9:16) cinematic cricket documentary **shorts** — built from a single hand-curated story JSON. Every visual is rendered programmatically (Manim + ffmpeg) so the output is **copyright-safe**: no broadcast footage required.

Each story produces one MP4 per language (English, Hindi, …). Scenes auto-extend when narration runs longer than the declared duration, so speech is never cut off.

## Setup

**Requirements:** Python 3.11+, [ffmpeg](https://ffmpeg.org/) on PATH, Manim dependencies (LaTeX optional for this pipeline).

```powershell
git clone https://github.com/techyatra/cricket-factory-youtube-pipeline.git
cd cricket-factory-youtube-pipeline

py -m pip install -r requirements.txt

# API keys (not committed — copy the template)
copy config\settings.example.json config\settings.json
# Edit config\settings.json and add your ElevenLabs API key
```

Alternatively set environment variables: `ELEVENLABS_API_KEY`, `ANTHROPIC_API_KEY`.

## Quick start

```powershell
# Render the test short (Dhoni's 2011 World Cup six) in BOTH languages
py main.py --story 001_dhoni_six

py main.py --story 001_dhoni_six --lang en   # English only
py main.py --story 001_dhoni_six --lang hi   # Hindi only
py main.py --story 001_dhoni_six --dry-run  # plan only, no API calls
py main.py --list                            # list stories
```

## What it produces

```
output/<story_id>/
├── short_en.mp4         <- final English short (1080x1920, 30fps)
├── short_hi.mp4         <- final Hindi   short (1080x1920, 30fps)
├── short_en.qa.txt      <- duration / sync / resolution QA report
├── narration_en.mp3     <- stitched voice-only track
└── _scenes_en/          <- per-scene Manim MP4s (regenerated each run)
    _voice_en/_raw/      <- ElevenLabs MP3s (cached — re-runs skip API)
```

For `001_dhoni_six`: EN ≈ 47s, HI ≈ 42s.

## Project layout

```
├── main.py                   CLI entry point
├── config/
│   ├── settings.example.json <- template (copy to settings.json)
│   └── voices.json           per-language ElevenLabs voice IDs
├── stories/
│   └── 001_dhoni_six.json    hand-curated multilingual scene script
├── engine/
│   ├── scenes.py             Manim scene classes (vertical 9:16)
│   ├── voice_generator.py    ElevenLabs TTS + auto-extend-to-fit
│   ├── subtitle_builder.py   canonical burnt-in subtitles
│   ├── music_mixer.py        optional BGM with sidechain ducking
│   ├── video_assembler.py    ffmpeg trim/xfade/mux/burn-subs
│   └── short_renderer.py     orchestrator
├── media/music/              optional BGM mp3s
└── output/                   final MP4s (gitignored)
```

## Authoring a new story

Copy `stories/001_dhoni_six.json` and edit. Each scene has a `type`, `duration`, `data`, and `narration` with `en` / `hi` keys.

| `type`        | use case                              |
|---------------|---------------------------------------|
| `title_card`  | Opening title                         |
| `stat_card`   | Big number reveal (auto count-up)     |
| `lower_third` | Player intro / situation label        |
| `quote_card`  | Commentary call / iconic quote        |
| `pitch_shot`  | Top-down pitch with ball trajectory   |
| `outro_card`  | Final SUBSCRIBE CTA                   |

## Configuration

Voice IDs per language: `config/voices.json`

| Lang | Voice ID               | Voice name        |
|------|------------------------|-------------------|
| `en` | `pNInz6obpgDQGcFmaJgB` | Adam (documentary) |
| `hi` | `LHJy3mhZWsvhUjy0zUM1` | AmrutDeshmukh     |

## Background music

1. Drop a copyright-safe MP3 into `media/music/`.
2. Set `"music_file": "your_track.mp3"` in the story JSON.
3. Sidechain ducking lowers music under narration automatically.

## License

MIT — use freely for your cricket channel.

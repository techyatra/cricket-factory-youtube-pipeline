"""Cricket Factory CLI — produce vertical 9:16 cricket documentary shorts.

Examples
--------
    # Render both English and Hindi versions of the Dhoni six short:
    py main.py --story 001_dhoni_six

    # Just one language:
    py main.py --story 001_dhoni_six --lang en
    py main.py --story 001_dhoni_six --lang hi

    # Dry-run (print the plan, no API calls):
    py main.py --story 001_dhoni_six --dry-run

    # List available stories:
    py main.py --list
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Windows consoles default to cp1252 which cannot print Devanagari / em-dashes.
# Force UTF-8 on both stdout and stderr so the dry-run plan and progress
# logs render correctly regardless of the user's code page.
for _stream_name in ("stdout", "stderr"):
    _s = getattr(sys, _stream_name, None)
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def _list_stories() -> int:
    from engine import PROJECT_ROOT  # noqa: PLC0415

    stories = sorted((PROJECT_ROOT / "stories").glob("*.json"))
    if not stories:
        print("No stories under cricket_factory/stories/")
        return 1
    print("Available stories:")
    for p in stories:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            title_en = (data.get("title") or {}).get("en", "?")
            print(f"  {p.stem:<28}  {title_en}")
        except (json.JSONDecodeError, OSError):
            print(f"  {p.stem:<28}  (could not parse)")
    return 0


def _dry_run(story_id: str, languages: tuple[str, ...]) -> int:
    from engine.short_renderer import load_story  # noqa: PLC0415

    story = load_story(story_id)
    scenes = story.get("scenes") or []
    total = sum(max(2.0, float(s.get("duration") or 5.0)) for s in scenes)
    print(f"\n[dry-run] story `{story_id}`  —  {len(scenes)} scenes  —  ~{total:.1f}s total")
    for s in scenes:
        sid = s.get("id")
        kind = s.get("type")
        dur = float(s.get("duration") or 5.0)
        narrations = s.get("narration") or {}
        en = (narrations.get("en") or "")[:60]
        hi = (narrations.get("hi") or "")[:50]
        print(f"  scene {sid:>2}  {kind:<14} {dur:>4.1f}s   en: {en!r}")
        if "hi" in languages:
            print(f"                                       hi: {hi!r}")
    print(f"\n[dry-run] would render languages: {', '.join(languages)}")
    print("[dry-run] no API calls made.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cricket_factory",
        description="Render cinematic vertical cricket documentary shorts.",
    )
    parser.add_argument("--story", help="Story ID under stories/ (filename without .json).")
    parser.add_argument(
        "--lang",
        choices=["en", "hi", "both"],
        default="both",
        help="Which language(s) to render. Default: both.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available stories and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the render plan without touching APIs.",
    )
    args = parser.parse_args(argv)

    if args.list:
        return _list_stories()

    if not args.story:
        parser.print_help()
        print("\n[main] provide --story <id> (or --list).", file=sys.stderr)
        return 2

    languages: tuple[str, ...]
    if args.lang == "en":
        languages = ("en",)
    elif args.lang == "hi":
        languages = ("hi",)
    else:
        languages = ("en", "hi")

    if args.dry_run:
        return _dry_run(args.story, languages)

    from engine.short_renderer import render_short_multi  # noqa: PLC0415

    render_short_multi(args.story, languages=languages)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

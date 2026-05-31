"""Vertical 9:16 cinematic Manim scenes for cricket documentary shorts.

Every scene class subclasses :class:`BaseShortScene` which centralises the
frame setup, colour palette, and the cinematic fade-in / fade-out feel
that gives the channel a consistent visual brand.

Frame system
------------
We use a 9 (wide) x 16 (tall) world coordinate system so positions map
cleanly to a 1080x1920 output (120 px per unit). Origin is centre of
the frame. ``UP``, ``DOWN``, ``LEFT``, ``RIGHT`` retain their normal
manim meaning (unit vectors).

Pixel mapping
-------------
- Half-width  =  4.5 units  -> 540 px on each side
- Half-height =  8.0 units  -> 960 px above / below centre
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any, Mapping

from manim import (
    BLACK,
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Arc,
    ArcBetweenPoints,
    Circle,
    Create,
    Dot,
    FadeIn,
    FadeOut,
    GrowFromCenter,
    Line,
    PI,
    Rectangle,
    RoundedRectangle,
    Scene,
    Text,
    Transform,
    VGroup,
    Write,
    config,
    rate_functions,
    tempconfig,
)

from . import ACCENT_COLOR, BACKGROUND_COLOR, BODY_COLOR, DIM_COLOR

# ────────────────────── world geometry constants ──────────────────────

FRAME_W: float = 9.0
FRAME_H: float = 16.0
HALF_W: float = FRAME_W / 2.0
HALF_H: float = FRAME_H / 2.0

# Vertical layout zones (y-coordinates):
# Top 12% reserved for a thin top accent / channel mark.
# Centre 60% is the action area.
# Bottom 28% is the subtitle band + lower-third spawn zone.
TOP_ACCENT_Y: float = HALF_H - 1.0
HEADLINE_Y: float = HALF_H * 0.6           # ~4.8 above center
HERO_Y: float = 0.0                        # absolute centre
SUPPORT_Y: float = -HALF_H * 0.55          # ~-4.4
SUBTITLE_SAFE_Y: float = -HALF_H * 0.78    # below this is unsafe (subs sit here)

# Fonts — chosen to render correctly out-of-the-box on a stock Windows install
# (no extra downloads required). Both faces have proper Pango bindings so
# Manim's Text() finds them without falling back to "Sans".
#
# "Haettenschweiler" is Microsoft's condensed black display sans (visually
# almost identical to the iconic "Impact" but with proper Pango metadata).
# "Nirmala UI" is the modern Microsoft Devanagari/Latin font.
#
# If you install Bebas Neue / Anton / Oswald (OFL-licensed display sans),
# you can swap them in here for an even sharper YouTube-Shorts look.
FONT_DISPLAY = "Haettenschweiler"      # condensed bold display — ships with Windows
FONT_DISPLAY_FALLBACK = "Bahnschrift"  # alt modern condensed sans (also Windows)
FONT_BODY = "Arial"
FONT_HINDI = "Nirmala UI"              # Devanagari + Latin, ships with Windows 10+

WHITE = "#FFFFFF"


# ────────────────────── helpers ──────────────────────


def _safe_font(preferred: str, *fallbacks: str) -> str:
    """Manim accepts a single font string; we just return ``preferred`` for
    Pango to resolve. Pango falls back to system defaults automatically, so
    we don't need to probe the OS here.
    """
    return preferred


def _has_devanagari(s: str) -> bool:
    """Return True if ``s`` contains any Devanagari codepoint (Hindi)."""
    return any("\u0900" <= ch <= "\u097F" for ch in (s or ""))


def _text_font_for(s: str) -> str:
    """Pick a font that can render ``s`` cleanly."""
    if _has_devanagari(s):
        return FONT_HINDI
    return FONT_DISPLAY


def _display_weight_for(s: str) -> str:
    """Right Pango weight for the chosen display font.

    Impact (our Latin display face) does not ship a Bold variant on
    Windows; asking Pango for "Impact Bold" causes it to silently
    fall back to "Sans". So for Latin display text we request NORMAL
    and rely on Impact's intrinsic display heaviness.

    Nirmala UI (our Hindi display face) does ship a Bold variant
    on Windows 10+, so for Devanagari text we keep BOLD for extra
    punch.
    """
    return "BOLD" if _has_devanagari(s) else "NORMAL"


# ────────────────────── base scene ──────────────────────


class BaseShortScene(Scene):
    """Common chrome for every short scene (background, top bar, etc.)."""

    def __init__(
        self,
        *,
        accent_color: str = ACCENT_COLOR,
        channel_label: str = "22 YARDS TALES",
        scene_total_duration: float = 5.0,
        **kwargs: Any,
    ) -> None:
        self.accent_color = accent_color
        self.channel_label = channel_label
        self.scene_total_duration = max(2.0, float(scene_total_duration))
        super().__init__(**kwargs)

    # Subclasses override _build() to add their own mobjects;
    # construct() handles the global intro/outro fade and the channel mark.
    def _build(self) -> tuple[VGroup, float]:
        """Return (composite_mobject, internal_animation_seconds_used)."""
        raise NotImplementedError

    def construct(self) -> None:
        self.camera.background_color = BACKGROUND_COLOR

        # Channel mark — top-left small. Always visible to brand the short.
        mark = Text(
            self.channel_label,
            font=FONT_DISPLAY,
            font_size=22,
            color=DIM_COLOR,
            weight=_display_weight_for(self.channel_label),
        )
        mark.move_to([-HALF_W + 0.5 + mark.width / 2, TOP_ACCENT_Y + 0.2, 0])

        # Hair-thin accent bar under the channel mark.
        bar = Line(
            start=[-HALF_W + 0.5, TOP_ACCENT_Y - 0.05, 0],
            end=[-HALF_W + 0.5 + 1.2, TOP_ACCENT_Y - 0.05, 0],
            stroke_color=self.accent_color,
            stroke_width=4,
        )

        self.add(mark, bar)

        composite, used = self._build()
        # Pad so total scene time == requested duration (script source of truth).
        remaining = max(0.4, self.scene_total_duration - used - 0.35)
        self.wait(remaining)

        # Tail fade — clean cut to next scene.
        self.play(FadeOut(VGroup(mark, bar, composite), run_time=0.35))


# ────────────────────── title card ──────────────────────


class TitleCardScene(BaseShortScene):
    """A cinematic opening title with subtitle below."""

    def __init__(self, title: str, subtitle: str = "", **kwargs: Any) -> None:
        self.title = title
        self.subtitle = subtitle
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        title_font = _text_font_for(self.title)
        sub_font = _text_font_for(self.subtitle)

        title = Text(
            self.title.upper() if not _has_devanagari(self.title) else self.title,
            font=title_font,
            font_size=132 if not _has_devanagari(self.title) else 96,
            color=WHITE,
            weight=_display_weight_for(self.title),
        )
        title.move_to([0, 1.4, 0])
        # Clamp width to safe horizontal margin.
        max_w = FRAME_W - 1.2
        if title.width > max_w:
            title.scale(max_w / title.width)

        # Accent bar above title — short, gold.
        bar = Line(
            start=[-1.2, title.get_top()[1] + 0.55, 0],
            end=[1.2, title.get_top()[1] + 0.55, 0],
            stroke_color=self.accent_color,
            stroke_width=8,
        )

        subtitle: Text | None = None
        if self.subtitle:
            subtitle = Text(
                self.subtitle,
                font=sub_font,
                font_size=44,
                color=DIM_COLOR,
                weight="BOLD" if _has_devanagari(self.subtitle) else "NORMAL",
            )
            subtitle.move_to([0, title.get_bottom()[1] - 0.9, 0])
            if subtitle.width > max_w:
                subtitle.scale(max_w / subtitle.width)

        group = VGroup(bar, title)
        if subtitle is not None:
            group.add(subtitle)

        self.play(GrowFromCenter(bar, run_time=0.35))
        self.play(Write(title, run_time=0.9))
        used = 0.35 + 0.9
        if subtitle is not None:
            self.play(FadeIn(subtitle, shift=DOWN * 0.2, run_time=0.5))
            used += 0.5
        return group, used


# ────────────────────── stat card ──────────────────────


class StatCardScene(BaseShortScene):
    """A massive number/value with a label above and sublabel below.

    Numeric ``value`` triggers a quick count-up animation for extra punch.
    """

    def __init__(
        self,
        label: str,
        value: str,
        sublabel: str = "",
        **kwargs: Any,
    ) -> None:
        self.label = label
        self.value = value
        self.sublabel = sublabel
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        label_font = _text_font_for(self.label)
        sub_font = _text_font_for(self.sublabel)

        label = Text(
            self.label.upper() if not _has_devanagari(self.label) else self.label,
            font=label_font,
            font_size=46,
            color=self.accent_color,
            weight=_display_weight_for(self.label),
        )
        label.move_to([0, 2.2, 0])

        value_text = str(self.value)
        is_numeric = value_text.replace(".", "", 1).isdigit()
        value_font = _text_font_for(value_text)

        value = Text(
            value_text,
            font=value_font,
            font_size=240 if is_numeric else 160,
            color=WHITE,
            weight=_display_weight_for(value_text),
        )
        value.move_to([0, -0.2, 0])
        max_w = FRAME_W - 1.0
        if value.width > max_w:
            value.scale(max_w / value.width)

        # Decorative side rules.
        rule_y = value.get_bottom()[1] - 0.65
        rule_left = Line(
            start=[-2.4, rule_y, 0],
            end=[-0.5, rule_y, 0],
            stroke_color=self.accent_color,
            stroke_width=5,
        )
        rule_right = Line(
            start=[0.5, rule_y, 0],
            end=[2.4, rule_y, 0],
            stroke_color=self.accent_color,
            stroke_width=5,
        )

        sublabel: Text | None = None
        if self.sublabel:
            sublabel = Text(
                self.sublabel,
                font=sub_font,
                font_size=42,
                color=DIM_COLOR,
                weight="BOLD" if _has_devanagari(self.sublabel) else "NORMAL",
            )
            sublabel.move_to([0, rule_y - 0.9, 0])
            if sublabel.width > max_w:
                sublabel.scale(max_w / sublabel.width)

        group = VGroup(label, value, rule_left, rule_right)
        if sublabel is not None:
            group.add(sublabel)

        self.play(FadeIn(label, shift=DOWN * 0.2, run_time=0.4))
        used = 0.4

        if is_numeric and "." not in value_text:
            # Count up to add drama.
            target = int(value_text)
            steps = min(8, max(3, target // 10 if target > 30 else 4))
            for i in range(1, steps):
                k = int(target * (i / steps))
                ghost = Text(
                    str(k),
                    font=value_font,
                    font_size=value.font_size,
                    color=WHITE,
                    weight=_display_weight_for(str(k)),
                )
                ghost.move_to(value.get_center())
                if i == 1:
                    self.add(ghost)
                else:
                    self.remove(prev_ghost)  # noqa: F821  (defined on first iter)
                    self.add(ghost)
                prev_ghost = ghost
                self.wait(0.06)
                used += 0.06
            try:
                self.remove(prev_ghost)  # type: ignore[has-type]
            except Exception:
                pass

        self.play(Write(value, run_time=0.55))
        used += 0.55
        self.play(
            Create(rule_left, run_time=0.35),
            Create(rule_right, run_time=0.35),
        )
        used += 0.35
        if sublabel is not None:
            self.play(FadeIn(sublabel, shift=DOWN * 0.15, run_time=0.4))
            used += 0.4
        return group, used


# ────────────────────── lower third ──────────────────────


class LowerThirdScene(BaseShortScene):
    """Bold name + secondary line; sits in the upper-middle area so the
    burnt-in subtitle band at the bottom does not clash with it."""

    def __init__(self, primary: str, secondary: str = "", **kwargs: Any) -> None:
        self.primary = primary
        self.secondary = secondary
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        primary_font = _text_font_for(self.primary)
        secondary_font = _text_font_for(self.secondary)

        # Big primary name.
        primary = Text(
            self.primary.upper() if not _has_devanagari(self.primary) else self.primary,
            font=primary_font,
            font_size=140 if not _has_devanagari(self.primary) else 110,
            color=WHITE,
            weight=_display_weight_for(self.primary),
        )
        primary.move_to([0, 1.0, 0])
        max_w = FRAME_W - 1.0
        if primary.width > max_w:
            primary.scale(max_w / primary.width)

        bar = Rectangle(
            width=max(primary.width + 0.6, 4.0),
            height=0.08,
            fill_color=self.accent_color,
            fill_opacity=1.0,
            stroke_width=0,
        )
        bar.next_to(primary, DOWN, buff=0.35)

        secondary: Text | None = None
        if self.secondary:
            secondary = Text(
                self.secondary,
                font=secondary_font,
                font_size=46,
                color=BODY_COLOR,
                weight="BOLD" if _has_devanagari(self.secondary) else "NORMAL",
            )
            secondary.next_to(bar, DOWN, buff=0.45)
            if secondary.width > max_w:
                secondary.scale(max_w / secondary.width)

        group = VGroup(primary, bar)
        if secondary is not None:
            group.add(secondary)

        self.play(FadeIn(primary, shift=LEFT * 0.4, run_time=0.5))
        self.play(GrowFromCenter(bar, run_time=0.35))
        used = 0.5 + 0.35
        if secondary is not None:
            self.play(FadeIn(secondary, shift=RIGHT * 0.4, run_time=0.5))
            used += 0.5
        return group, used


# ────────────────────── quote card ──────────────────────


class QuoteCardScene(BaseShortScene):
    """A large pull-quote with attribution underneath."""

    def __init__(self, quote: str, attribution: str = "", **kwargs: Any) -> None:
        self.quote = quote
        self.attribution = attribution
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        quote_font = _text_font_for(self.quote)

        # Big opening quotation glyph.
        glyph = Text(
            "\u201C",
            font=FONT_DISPLAY,
            font_size=260,
            color=self.accent_color,
            weight="NORMAL",
        )
        glyph.move_to([-2.5, 3.2, 0])

        # Soft-wrap the quote across multiple lines so it fits within the
        # safe width. We do this character-by-character because Pango won't
        # auto-wrap a single-line Text object.
        wrapped = _soft_wrap(self.quote, max_chars=18)
        quote = Text(
            wrapped,
            font=quote_font,
            font_size=72 if not _has_devanagari(self.quote) else 60,
            color=WHITE,
            weight=_display_weight_for(self.quote),
            line_spacing=0.55,
        )
        quote.move_to([0, 0.3, 0])
        max_w = FRAME_W - 0.8
        if quote.width > max_w:
            quote.scale(max_w / quote.width)

        attribution: Text | None = None
        if self.attribution:
            line = Line(
                start=[-0.6, quote.get_bottom()[1] - 0.8, 0],
                end=[0.6, quote.get_bottom()[1] - 0.8, 0],
                stroke_color=self.accent_color,
                stroke_width=4,
            )
            attribution = Text(
                f"\u2014 {self.attribution}",
                font=FONT_DISPLAY,
                font_size=44,
                color=DIM_COLOR,
                weight="NORMAL",
            )
            attribution.move_to([0, line.get_center()[1] - 0.55, 0])
            attribution_group = VGroup(line, attribution)
        else:
            attribution_group = VGroup()

        group = VGroup(glyph, quote, attribution_group)

        self.play(FadeIn(glyph, run_time=0.3))
        self.play(Write(quote, run_time=1.2))
        used = 0.3 + 1.2
        if self.attribution:
            self.play(FadeIn(attribution_group, shift=DOWN * 0.2, run_time=0.4))
            used += 0.4
        return group, used


def _soft_wrap(s: str, max_chars: int = 22) -> str:
    """Insert newlines on whitespace so no line exceeds ``max_chars``."""
    words = s.split()
    if not words:
        return s
    out: list[list[str]] = [[]]
    line_len = 0
    for w in words:
        if line_len + len(w) + (1 if out[-1] else 0) > max_chars and out[-1]:
            out.append([w])
            line_len = len(w)
        else:
            out[-1].append(w)
            line_len += len(w) + (1 if line_len else 0)
    return "\n".join(" ".join(line) for line in out)


# ────────────────────── pitch shot trajectory ──────────────────────


class PitchShotScene(BaseShortScene):
    """Top-down cricket pitch with the ball's flight path animated.

    Layout (vertical):
    - Centred 3-stump pitch (long rectangle) running top-bottom.
    - Bowler's end at top, batter's end near the middle.
    - Ball arcs from batter's end out to the deep boundary (long-on),
      drawn as an Arc with a glowing ball mobject following it.
    """

    def __init__(self, bowler_label: str = "", shot_label: str = "", **kwargs: Any) -> None:
        self.bowler_label = bowler_label
        self.shot_label = shot_label
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        # Pitch rectangle — narrow + long, vertical orientation.
        pitch_w = 1.1
        pitch_h = 5.0
        pitch = Rectangle(
            width=pitch_w,
            height=pitch_h,
            fill_color="#C8A77A",
            fill_opacity=0.9,
            stroke_color="#8B6E40",
            stroke_width=3,
        )
        pitch.move_to([0, 0, 0])

        # Crease lines (top & bottom of pitch).
        crease_top = Line(
            start=[-pitch_w / 2 - 0.3, pitch_h / 2, 0],
            end=[pitch_w / 2 + 0.3, pitch_h / 2, 0],
            stroke_color=WHITE,
            stroke_width=4,
        )
        crease_bottom = Line(
            start=[-pitch_w / 2 - 0.3, -pitch_h / 2, 0],
            end=[pitch_w / 2 + 0.3, -pitch_h / 2, 0],
            stroke_color=WHITE,
            stroke_width=4,
        )

        # Three stumps at each end — simple short rectangles.
        def stumps_at(y: float) -> VGroup:
            stumps = VGroup()
            for x in (-0.18, 0.0, 0.18):
                s = Rectangle(width=0.04, height=0.30, fill_color=WHITE, fill_opacity=1, stroke_width=0)
                s.move_to([x, y, 0])
                stumps.add(s)
            return stumps

        stumps_top = stumps_at(pitch_h / 2 + 0.05)
        stumps_bottom = stumps_at(-pitch_h / 2 - 0.05)

        # Boundary ellipse (just a hint of the rope at the deep edge).
        boundary = Circle(radius=4.4, color="#2A3B26", stroke_width=4)
        boundary.move_to([0, -1.0, 0])
        boundary.stretch(0.95, 0)

        # Labels.
        bowler_label_obj: Text | None = None
        if self.bowler_label:
            bowler_label_obj = Text(
                self.bowler_label.upper() if not _has_devanagari(self.bowler_label) else self.bowler_label,
                font=_text_font_for(self.bowler_label),
                font_size=42,
                color=BODY_COLOR,
                weight=_display_weight_for(self.bowler_label),
            )
            bowler_label_obj.move_to([0, pitch_h / 2 + 0.85, 0])

        # Batter's end (where the ball is struck from).
        batter_pos = [0, -pitch_h / 2 + 0.2, 0]

        # Long-on target — arc to upper-right corner outside the boundary.
        target_pos = [3.6, 4.6, 0]

        # Build the arc as a control-curve from batter end to target.
        arc = ArcBetweenPoints(
            start=batter_pos,
            end=target_pos,
            angle=-PI / 3,
            color=self.accent_color,
            stroke_width=7,
        )

        # The ball follows the arc — Dot that we'll move along.
        ball = Dot(point=batter_pos, radius=0.18, color=WHITE)
        ball.set_stroke(self.accent_color, width=3)

        shot_label_obj: Text | None = None
        if self.shot_label:
            shot_label_obj = Text(
                self.shot_label.upper() if not _has_devanagari(self.shot_label) else self.shot_label,
                font=_text_font_for(self.shot_label),
                font_size=46,
                color=self.accent_color,
                weight=_display_weight_for(self.shot_label),
            )
            shot_label_obj.move_to([target_pos[0] - 0.1, target_pos[1] + 0.7, 0])

        chrome = VGroup(boundary, pitch, crease_top, crease_bottom, stumps_top, stumps_bottom)
        if bowler_label_obj is not None:
            chrome.add(bowler_label_obj)
        # Pitch fade-in.
        self.play(FadeIn(boundary, run_time=0.4))
        self.play(FadeIn(pitch, run_time=0.3))
        self.play(
            Create(crease_top, run_time=0.2),
            Create(crease_bottom, run_time=0.2),
            FadeIn(stumps_top, run_time=0.2),
            FadeIn(stumps_bottom, run_time=0.2),
        )
        used = 0.4 + 0.3 + 0.2
        if bowler_label_obj is not None:
            self.play(FadeIn(bowler_label_obj, run_time=0.25))
            used += 0.25

        # Ball windup beat.
        self.play(FadeIn(ball, run_time=0.2))
        used += 0.2
        self.wait(0.2)
        used += 0.2

        # Draw the arc while the ball travels it.
        self.add(arc)
        # Move ball along the arc by replacing it at successive points.
        n_steps = 24
        for i in range(1, n_steps + 1):
            t = i / n_steps
            point = arc.point_from_proportion(t)
            self.play(ball.animate.move_to(point), run_time=0.04, rate_func=rate_functions.linear)
        used += n_steps * 0.04

        # SIX! flash.
        if shot_label_obj is not None:
            self.play(FadeIn(shot_label_obj, scale=0.8, run_time=0.4))
            used += 0.4

        group = VGroup(chrome, arc, ball)
        if shot_label_obj is not None:
            group.add(shot_label_obj)
        return group, used


# ────────────────────── outro card ──────────────────────


class OutroCardScene(BaseShortScene):
    """Final CTA scene — headline + big SUBSCRIBE button."""

    def __init__(self, headline: str, cta: str = "SUBSCRIBE", **kwargs: Any) -> None:
        self.headline = headline
        self.cta = cta
        super().__init__(**kwargs)

    def _build(self) -> tuple[VGroup, float]:
        headline_font = _text_font_for(self.headline)
        cta_font = _text_font_for(self.cta)

        headline = Text(
            self.headline.upper() if not _has_devanagari(self.headline) else self.headline,
            font=headline_font,
            font_size=70 if not _has_devanagari(self.headline) else 56,
            color=BODY_COLOR,
            weight=_display_weight_for(self.headline),
        )
        headline.move_to([0, 2.2, 0])
        max_w = FRAME_W - 1.0
        if headline.width > max_w:
            headline.scale(max_w / headline.width)

        # Big CTA button.
        cta_text = Text(
            self.cta.upper(),
            font=cta_font,
            font_size=110,
            color=BLACK,
            weight=_display_weight_for(self.cta),
        )
        button = RoundedRectangle(
            corner_radius=0.4,
            width=cta_text.width + 1.4,
            height=cta_text.height + 0.8,
            fill_color=self.accent_color,
            fill_opacity=1.0,
            stroke_width=0,
        )
        button_group = VGroup(button, cta_text)
        button_group.move_to([0, 0.0, 0])

        sub_hint = Text(
            "@22yardstales",
            font=FONT_DISPLAY,
            font_size=44,
            color=DIM_COLOR,
            weight="NORMAL",
        )
        sub_hint.move_to([0, button_group.get_bottom()[1] - 0.9, 0])

        self.play(FadeIn(headline, shift=DOWN * 0.2, run_time=0.5))
        self.play(GrowFromCenter(button_group, run_time=0.55))
        self.play(FadeIn(sub_hint, run_time=0.35))
        used = 0.5 + 0.55 + 0.35

        # Subtle pulse.
        self.play(button_group.animate.scale(1.05), run_time=0.25)
        self.play(button_group.animate.scale(1 / 1.05), run_time=0.25)
        used += 0.5

        return VGroup(headline, button_group, sub_hint), used


# ────────────────────── render helpers ──────────────────────


SCENE_REGISTRY: dict[str, type[BaseShortScene]] = {
    "title_card": TitleCardScene,
    "stat_card": StatCardScene,
    "lower_third": LowerThirdScene,
    "quote_card": QuoteCardScene,
    "pitch_shot": PitchShotScene,
    "outro_card": OutroCardScene,
}


def _resolve_scene_kwargs(
    scene_type: str,
    data: Mapping[str, Any],
    language: str,
) -> dict[str, Any]:
    """Map a story-JSON ``scene`` entry to a scene-class constructor kwargs dict."""

    def loc(v: Any, default: str = "") -> str:
        """Return either a plain string or the language-localised key."""
        if isinstance(v, str):
            return v
        if isinstance(v, Mapping):
            return str(v.get(language) or v.get("en") or default)
        return default

    if scene_type == "title_card":
        # title/subtitle can be inline keys ("title_key": "title") referring
        # back to top-level story keys — but for simplicity we accept either
        # inline strings/dicts OR a key reference resolved by the caller.
        return {
            "title": loc(data.get("title")),
            "subtitle": loc(data.get("subtitle")),
        }
    if scene_type == "stat_card":
        return {
            "label": loc(data.get("label")),
            "value": loc(data.get("value")),
            "sublabel": loc(data.get("sublabel")),
        }
    if scene_type == "lower_third":
        return {
            "primary": loc(data.get("primary")),
            "secondary": loc(data.get("secondary")),
        }
    if scene_type == "quote_card":
        return {
            "quote": loc(data.get("quote")),
            "attribution": loc(data.get("attribution")),
        }
    if scene_type == "pitch_shot":
        return {
            "bowler_label": loc(data.get("bowler_label")),
            "shot_label": loc(data.get("shot_label")),
        }
    if scene_type == "outro_card":
        return {
            "headline": loc(data.get("headline")),
            "cta": loc(data.get("cta"), "SUBSCRIBE"),
        }
    raise ValueError(f"unknown scene type `{scene_type}`")


def render_scene_to_mp4(
    scene_entry: Mapping[str, Any],
    *,
    story: Mapping[str, Any],
    language: str,
    output_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
) -> Path:
    """Render one ``scene`` from the story JSON to ``output_path``.

    The story-level ``title`` / ``subtitle`` dicts are inlined into a
    title_card scene if its ``data`` refers to them via ``title_key`` /
    ``subtitle_key``. This keeps the JSON DRY.
    """

    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    scene_type = str(scene_entry.get("type") or "")
    if scene_type not in SCENE_REGISTRY:
        raise ValueError(f"unknown scene type `{scene_type}` in story JSON")

    data = dict(scene_entry.get("data") or {})

    # Inline story-level title/subtitle references for the title_card.
    if scene_type == "title_card":
        if "title_key" in data and "title" not in data:
            data["title"] = story.get(data["title_key"])
        if "subtitle_key" in data and "subtitle" not in data:
            data["subtitle"] = story.get(data["subtitle_key"])

    accent = str(story.get("accent_color") or ACCENT_COLOR)
    channel_label = str(story.get("channel") or "22 YARDS TALES")
    duration = max(2.0, float(scene_entry.get("duration") or 5.0))

    cls = SCENE_REGISTRY[scene_type]
    scene_kwargs = _resolve_scene_kwargs(scene_type, data, language)
    scene_kwargs.update(
        accent_color=accent,
        channel_label=channel_label,
        scene_total_duration=duration,
    )

    media_root = output_path.parent / f"_manim_tmp_{language}_s{scene_entry.get('id')}"
    if media_root.exists():
        shutil.rmtree(media_root, ignore_errors=True)
    media_root.mkdir(parents=True, exist_ok=True)

    # Set the world frame to vertical 9x16 so positions map to pixels cleanly.
    overrides = {
        "pixel_width": width,
        "pixel_height": height,
        "frame_width": FRAME_W,
        "frame_height": FRAME_H,
        "frame_rate": fps,
        "frame_size": (width, height),
        "disable_caching": True,
        "write_to_movie": True,
        "format": "mp4",
        "media_dir": str(media_root),
        "output_file": output_path.stem,
        "preview": False,
        "verbosity": "WARNING",
        "log_to_file": False,
    }
    with tempconfig(overrides):
        scene = cls(**scene_kwargs)
        scene.render()

    rendered = _find_rendered_file(media_root, output_path.stem)
    if rendered is None:
        raise RuntimeError(
            f"Manim did not produce an MP4 for scene {scene_entry.get('id')} in {media_root}"
        )
    if output_path.exists():
        output_path.unlink()
    shutil.move(str(rendered), str(output_path))
    shutil.rmtree(media_root, ignore_errors=True)
    return output_path


def _find_rendered_file(media_root: Path, stem: str) -> Path | None:
    candidates = list(media_root.rglob(f"{stem}.mp4"))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)

#!/usr/bin/env python3
"""
Render an asciicast v2 file to a static SVG.

Reads docs/demo/demo.cast, picks a "good" frame (when the demo output is
fully visible), and writes docs/demo/demo.svg. The SVG is hand-styled
to look like a polished macOS terminal — not just text on a white box.

Usage:  python3 docs/demo/cast_to_svg.py [time]
        python3 docs/demo/cast_to_svg.py 2.5    # render at t=2.5s
Output: docs/demo/demo.svg
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
CAST = HERE / "demo.cast"
SVG_OUT = HERE / "demo.svg"

# macOS terminal look (Dracula palette — matches the actual insightpulse colors)
COLORS = {
    "bg": "#1e1f29",
    "bar": "#2d2d2d",
    "titlebar": "#cccccc",
    "red": "#ff5f56",
    "yellow": "#ffbd2e",
    "green": "#27c93f",
    "fg": "#f8f8f2",
    "dim": "#6272a4",
    "prompt": "#50fa7b",
    "section": "#8be9fd",
    "bullet": "#bd93f9",
    "ok": "#50fa7b",
    "warn": "#ffb86c",
    "header": "#ff79c6",
}


def parse_cast(path: Path) -> tuple[dict, list[list]]:
    """Parse an asciicast v2 file. Returns (header, events)."""
    lines = path.read_text().splitlines()
    header = json.loads(lines[0])
    events = [json.loads(line) for line in lines[1:] if line.strip()]
    return header, events


def replay(header: dict, events: list[list], t: float) -> str:
    """Replay all events up to time ``t`` and return the resulting screen
    content as a single string (with ANSI escape codes preserved)."""
    screen: list[str] = [""] * header["height"]
    cur_row, cur_col = 0, 0

    for ev in events:
        ts, kind, *args = ev
        if ts > t:
            break
        if kind == "o":
            for chunk in args:
                i = 0
                while i < len(chunk):
                    ch = chunk[i]
                    if ch == "\x1b" and i + 1 < len(chunk) and chunk[i + 1] == "[":
                        # CSI sequence: skip until a letter in 0x40-0x7E
                        j = i + 2
                        while j < len(chunk) and not (0x40 <= ord(chunk[j]) <= 0x7E):
                            j += 1
                        i = j + 1
                        continue
                    if ch == "\n":
                        cur_row += 1
                        cur_col = 0
                    elif ch == "\r":
                        cur_col = 0
                    else:
                        if 0 <= cur_row < len(screen):
                            screen_cur = screen[cur_row]
                            if cur_col >= len(screen_cur):
                                screen_cur = screen_cur.ljust(cur_col + 1)
                            screen_cur = screen_cur[:cur_col] + ch + screen_cur[cur_col + 1 :]
                            screen[cur_row] = screen_cur
                        cur_col += 1
                    i += 1

    return "\n".join(screen)


# ANSI → CSS color mapping for the SVG
ANSI_TO_COLOR = {
    "30": COLORS["fg"],  # black (use fg for visibility)
    "31": "#ff5555",  # red
    "32": COLORS["ok"],  # green
    "33": COLORS["warn"],  # yellow
    "34": "#6272a4",  # blue
    "35": COLORS["header"],  # magenta
    "36": COLORS["section"],  # cyan
    "37": COLORS["fg"],  # white
    "90": COLORS["dim"],  # bright black (gray)
    "91": "#ff6e6e",  # bright red
    "92": "#69ff94",  # bright green
    "93": "#ffffa5",  # bright yellow
    "94": "#d6acff",  # bright blue
    "95": "#ff92df",  # bright magenta
    "96": "#a4ffff",  # bright cyan
    "97": "#ffffff",  # bright white
}


def ansi_to_spans(text: str) -> str:
    """Convert ANSI-coloured text to SVG <tspan> runs with class names."""
    spans: list[str] = []
    pos = 0
    current_class = ""

    while pos < len(text):
        if text[pos] == "\x1b" and pos + 1 < len(text) and text[pos + 1] == "[":
            # Find end of CSI sequence
            j = pos + 2
            while j < len(text) and not (0x40 <= ord(text[j]) <= 0x7E):
                j += 1
            seq = text[pos + 2 : j]
            j += 1  # skip final letter
            params = seq.split(";")
            if "0" in params or "" in params:
                current_class = ""
            else:
                for p in params:
                    if p in ANSI_TO_COLOR:
                        current_class = f"c-{p}"
                        break
            pos = j
        else:
            # Collect characters with the current class
            chunk_start = pos
            current_pos = pos
            while current_pos < len(text):
                if (
                    text[current_pos] == "\x1b"
                    and current_pos + 1 < len(text)
                    and text[current_pos + 1] == "["
                ):
                    break
                current_pos += 1
            chunk = text[chunk_start:current_pos]
            if chunk:
                # XML-escape
                esc = chunk.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                if current_class:
                    spans.append(f'<tspan class="{current_class}">{esc}</tspan>')
                else:
                    spans.append(esc)
            pos = current_pos

    return "".join(spans) if spans else ""


def render_svg(header: dict, content: str) -> str:
    width = 920
    bar_h = 28
    line_h = 17
    pad = 20
    body_h = line_h * header["height"] + 16
    total_h = bar_h + body_h + 8
    font_size = 12

    lines = content.split("\n")
    rows_svg = []
    for i, line in enumerate(lines[: header["height"]]):
        y = bar_h + 16 + i * line_h
        if not line.strip():
            continue
        spans = ansi_to_spans(line)
        rows_svg.append(f'<text x="{pad}" y="{y}" class="l">{spans}</text>')

    css = "\n".join(f".c-{k} {{ fill: {v}; }}" for k, v in ANSI_TO_COLOR.items())

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total_h}" viewBox="0 0 {width} {total_h}" font-family="monospace" font-size="{font_size}">
<style>
  rect.bg {{ fill: {COLORS["bg"]}; }}
  rect.bar {{ fill: {COLORS["bar"]}; }}
  text.title {{ fill: {COLORS["titlebar"]}; font-size: 12px; }}
  text.l {{ fill: {COLORS["fg"]}; }}
  {css}
</style>
<rect class="bg" width="{width}" height="{total_h}" rx="8"/>
<rect class="bar" width="{width}" height="{bar_h}" rx="8"/>
<rect y="{bar_h - 8}" width="{width}" height="8" fill="{COLORS["bar"]}"/>
<circle cx="18" cy="14" r="6" fill="{COLORS["red"]}"/>
<circle cx="38" cy="14" r="6" fill="{COLORS["yellow"]}"/>
<circle cx="58" cy="14" r="6" fill="{COLORS["green"]}"/>
<text class="title" x="{width // 2}" y="18" text-anchor="middle">{header.get("title", "terminal")}</text>
{chr(10).join(rows_svg)}
</svg>
"""


def main() -> int:
    # Default time: pick the moment when the demo output is fully shown
    # (after the email body, around t=2.5s)
    t = float(sys.argv[1]) if len(sys.argv) > 1 else 2.5

    header, events = parse_cast(CAST)
    print(f"Cast: {len(events)} events, {header['width']}x{header['height']}")
    print(f"Rendering frame at t={t}s")
    content = replay(header, events, t)
    svg = render_svg(header, content)
    SVG_OUT.write_text(svg)
    print(f"Wrote {SVG_OUT} ({SVG_OUT.stat().st_size:,}B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

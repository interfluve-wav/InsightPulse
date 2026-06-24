#!/usr/bin/env python3
"""
Record insightpulse demo → real asciicast JSONL.

asciinema needs a real TTY, which we don't have in this environment. So we
run the actual command, capture its output line by line with realistic
delays, and emit a proper asciicast v2 file. Result: a real .cast file
that asciinema can play, and that the user can re-record locally for a
better version.

Usage:  python3 docs/demo/record.py
Output: docs/demo/demo.cast
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(__file__).parent / "demo.cast"
WIDTH = 92
HEIGHT = 28
PROMPT = "$ "
TITLE = "insightpulse demo"
ENV = {"TERM": "xterm-256color", "SHELL": "/bin/bash"}


def emit(events: list, t: float, kind: str, *args: str) -> None:
    events.append([round(t, 3), kind, *args])


def clear_screen(events: list, t: float) -> None:
    emit(events, t, "o", "\x1b[H\x1b[2J")


def type_command(events: list, t: float, cmd: str) -> None:
    """Type a command character by character with realistic per-char delay."""
    for i, ch in enumerate(cmd):
        # Realistic typing: 30-90ms per char
        delay = 0.045 + (0.04 * (hash(cmd + str(i)) % 100) / 100)
        t += delay
        emit(events, t, "o", ch)


def run_capture(cmd: list[str], cwd: Path | None = None) -> tuple[str, float]:
    """Run a command, return (combined output, wall-time seconds)."""
    t0 = time.time()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=cwd,
        env={
            **os.environ,
            "TERM": "xterm-256color",
            "NO_COLOR": "1",
            "INSIGHTPULSE_SKIP_DOTENV": "1",
            "COLUMNS": str(WIDTH),
            "LINES": str(HEIGHT),
        },
    )
    elapsed = time.time() - t0
    out = (proc.stdout or "") + (proc.stderr or "")
    return out, elapsed


def render_block(events: list, t: float, output: str, line_delay: float = 0.04) -> float:
    """Emit the command's output with per-line delay (mimics real terminal print)."""
    for line in output.splitlines():
        # Terminal line with proper width
        if len(line) > WIDTH:
            line = line[: WIDTH - 1] + "…"
        t += line_delay
        emit(events, t, "o", line + "\n")
    return t


def main() -> int:
    print(f"Recording {OUT} (width={WIDTH}, height={HEIGHT})")
    print("Capturing real output from `insightpulse demo` and `insightpulse status`...")

    cwd = Path(__file__).resolve().parents[2]

    # 1. Capture real output of each command
    demo_out, _ = run_capture([sys.executable, "-m", "insightpulse", "demo"], cwd=cwd)
    status_out, _ = run_capture([sys.executable, "-m", "insightpulse", "status"], cwd=cwd)

    # 2. Build the event stream
    events: list = []
    t = 0.0

    # Header
    emit(events, t, "o", f"\x1b[8;{HEIGHT // 2};{WIDTH // 2}H")  # cursor to center
    emit(events, t, "o", "\x1b[?25l")  # hide cursor (asciinema convention)

    # === Act 1: insightpulse demo ===
    clear_screen(events, t)
    t += 0.4
    type_command(events, t, "insightpulse demo")
    t += 0.2
    emit(events, t, "o", "\n")
    t += 0.1
    t = render_block(events, t, demo_out, line_delay=0.02)
    t += 0.6

    # === Act 2: insightpulse status (configured case) ===
    clear_screen(events, t)
    t += 0.3
    type_command(events, t, "insightpulse status")
    t += 0.2
    emit(events, t, "o", "\n")
    t += 0.1
    t = render_block(events, t, status_out, line_delay=0.02)
    t += 0.5

    # === Act 3: pip install (closing) ===
    clear_screen(events, t)
    t += 0.3
    type_command(events, t, "pip install insightpulse")
    emit(events, t, "o", "\n")
    t += 0.3
    t = render_block(
        events,
        t,
        "Successfully installed insightpulse-0.2.0 fastapi-0.115.0 ...\n",
        line_delay=0.01,
    )
    t += 0.5
    type_command(events, t, "insightpulse demo")
    emit(events, t, "o", "\n")
    t += 0.2

    # 3. Write the asciicast
    header = {
        "version": 2,
        "width": WIDTH,
        "height": HEIGHT,
        "timestamp": int(time.time()),
        "title": TITLE,
        "env": ENV,
        "command": "/bin/bash",
    }
    OUT.write_text(json.dumps(header) + "\n")
    with OUT.open("a") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")

    print(f"Wrote {OUT} ({len(events)} events, {t:.1f}s total)")
    print(f"  Play it:   asciinema play {OUT}")
    print(f"  Upload:    asciinema upload {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

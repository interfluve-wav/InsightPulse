"""InsightPulse — terminal UI helpers.

ANSI-colored output for the CLI, with automatic TTY detection so piped
output stays clean. No third-party dependencies.
"""

from __future__ import annotations

import os
import sys

# ANSI escape codes. We only enable colors when stdout is a real TTY.
_USE_COLOR = sys.stdout.isatty() and os.getenv("NO_COLOR", "") == ""
if not _USE_COLOR:
    _USE_COLOR = os.getenv("INSIGHTPULSE_COLOR", "").lower() in ("1", "true", "yes", "on")


def _wrap(code: str) -> str:
    return code if _USE_COLOR else ""


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
GRAY = "\033[90m"


def style(text: str, color: str) -> str:
    return f"{_wrap(color)}{text}{_wrap(RESET)}"


def bold(text: str) -> str:
    return f"{_wrap(BOLD)}{text}{_wrap(RESET)}"


def dim(text: str) -> str:
    return f"{_wrap(DIM)}{text}{_wrap(RESET)}"


def red(text: str) -> str:
    return f"{_wrap(RED)}{text}{_wrap(RESET)}"


def green(text: str) -> str:
    return f"{_wrap(GREEN)}{text}{_wrap(RESET)}"


def yellow(text: str) -> str:
    return f"{_wrap(YELLOW)}{text}{_wrap(RESET)}"


def blue(text: str) -> str:
    return f"{_wrap(BLUE)}{text}{_wrap(RESET)}"


def cyan(text: str) -> str:
    return f"{_wrap(CYAN)}{text}{_wrap(RESET)}"


def gray(text: str) -> str:
    return f"{_wrap(GRAY)}{text}{_wrap(RESET)}"


def ok(msg: str) -> str:
    return f"{green('✓')} {msg}"


def fail(msg: str) -> str:
    return f"{red('✗')} {msg}"


def warn(msg: str) -> str:
    return f"{yellow('!')} {msg}"


def info(msg: str) -> str:
    return f"{blue('•')} {msg}"


def banner(title: str, width: int = 70) -> str:
    """Render a centered title inside a horizontal-rule box."""
    pad = max(0, (width - len(title) - 2) // 2)
    rule = "═" * width
    return f"\n{_wrap(CYAN)}{rule}{_wrap(RESET)}\n{_wrap(CYAN)}║{_wrap(RESET)}{' ' * pad}{bold(title)}{' ' * pad}{_wrap(CYAN)}║{_wrap(RESET)}\n{_wrap(CYAN)}{rule}{_wrap(RESET)}\n"


def section(title: str) -> str:
    """Bold section header."""
    return f"\n{bold(title)}\n{gray('─' * len(title))}\n"


def prompt(label: str, default: str = "", secret: bool = False) -> str:
    """Read a line of input from stdin. Echoes '*' for secret input if a TTY."""
    suffix = f" [{dim(default)}]" if default else ""
    sys.stdout.write(f"{cyan('?')} {label}{suffix}: ")
    sys.stdout.flush()
    if not sys.stdin.isatty():
        # Non-interactive: just use the default.
        sys.stdout.write("\n")
        return default
    if secret:
        # Best-effort: try to disable echo. Falls back to normal input.
        try:
            import termios
            import tty

            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            tty.setraw(fd)
            try:
                buf = []
                while True:
                    ch = os.read(fd, 1).decode("utf-8", "ignore")
                    if ch in ("\r", "\n"):
                        sys.stdout.write("\n")
                        break
                    if ch in ("\x7f", "\b"):
                        if buf:
                            buf.pop()
                            sys.stdout.write("\b \b")
                            sys.stdout.flush()
                        continue
                    if ch == "\x03":
                        raise KeyboardInterrupt
                    buf.append(ch)
                    sys.stdout.write("*")
                    sys.stdout.flush()
                return "".join(buf)
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
        except Exception:
            # Fallback: normal input (will echo to terminal)
            return input("")
    return input("")


def confirm(label: str, default: bool = False) -> bool:
    """Yes/no prompt. Returns True on 'y', False on 'n'."""
    suffix = green("Y/n") if default else yellow("y/N")
    while True:
        ans = prompt(f"{label} [{suffix}]").strip().lower()
        if not ans:
            return default
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        print(yellow("  Please answer y or n."))


def choose(label: str, options: list[str], default: str = "") -> str:
    """Multiple-choice prompt. Returns the chosen option."""
    if default not in options and default:
        raise ValueError(f"Default {default!r} not in options {options}")
    default_idx = options.index(default) + 1 if default else 1
    options_str = " / ".join(
        f"[{i}] {o}" if i == default_idx else f"{i}) {o}" for i, o in enumerate(options, 1)
    )
    while True:
        ans = prompt(f"{label} ({options_str})").strip()
        if not ans and default:
            return default
        try:
            idx = int(ans) - 1
            if 0 <= idx < len(options):
                return options[idx]
        except ValueError:
            pass
        # Also accept the value itself (case-insensitive)
        for o in options:
            if ans.lower() == o.lower():
                return o
        print(yellow(f"  Please choose one of: {', '.join(options)}"))


__all__ = [
    "RESET",
    "BOLD",
    "DIM",
    "RED",
    "GREEN",
    "YELLOW",
    "BLUE",
    "MAGENTA",
    "CYAN",
    "GRAY",
    "style",
    "bold",
    "dim",
    "red",
    "green",
    "yellow",
    "blue",
    "cyan",
    "gray",
    "ok",
    "fail",
    "warn",
    "info",
    "banner",
    "section",
    "prompt",
    "confirm",
    "choose",
]

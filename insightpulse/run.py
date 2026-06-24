"""
Backward-compat shim. The CLI now lives in ``insightpulse.cli``.

Prefer: ``python -m insightpulse <command>``
or:     ``insightpulse <command>`` (after `pip install -e .`)
"""

from insightpulse.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

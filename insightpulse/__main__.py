"""InsightPulse — package entry point.

Enables ``python -m insightpulse <command>`` and forwards to the CLI.
"""

from insightpulse.cli import main

if __name__ == "__main__":
    main()

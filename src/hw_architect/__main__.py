"""CLI module entrypoint for `python -m hw_architect`."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from hw_architect import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser for the HW Architect CLI."""
    parser = argparse.ArgumentParser(
        prog="hw_architect",
        description=(
            "HW Architect: turn a low-voltage (3.3V/5V DC) hardware prototype idea "
            "into a verified electronics design bundle."
        ),
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Plain-English hardware prototype specification.",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Bypass the interactive human-in-the-loop (HITL) approval prompt.",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs",
        help="Parent directory for generated run bundles (default: outputs).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override LEHMUS_MODEL for this run.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entrypoint for `python -m hw_architect`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.prompt:
        parser.print_help()
        return 0
    print(
        "HW Architect pipeline is not wired yet (scaffold stage M1-01).",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

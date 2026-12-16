"""CLI module entrypoint for `python -m hw_architect`."""

from __future__ import annotations

from hw_architect.cli import build_parser, main

__all__ = ["build_parser", "main"]

if __name__ == "__main__":
    raise SystemExit(main())

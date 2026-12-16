"""Baseline scaffold smoke tests for hw_architect."""

from __future__ import annotations

import json
from pathlib import Path

import hw_architect
from hw_architect.__main__ import build_parser, main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_package_imports_and_version() -> None:
    assert hw_architect.__version__ == "0.1.0"


def test_cli_parser_defaults() -> None:
    parser = build_parser()
    args = parser.parse_args(["USB temperature monitor", "--auto"])
    assert args.prompt == "USB temperature monitor"
    assert args.auto is True
    assert args.output_dir == "outputs"
    assert args.model is None


def test_cli_no_prompt_exits_cleanly() -> None:
    assert main([]) == 0


def test_starter_catalog_loads_as_valid_json() -> None:
    catalog_path = REPO_ROOT / "data" / "catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert "schema_version" in data
    assert "components" in data
    assert isinstance(data["components"], list)
    assert len(data["components"]) >= 4

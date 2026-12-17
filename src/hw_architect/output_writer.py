"""Deterministic 10-file output bundle writer for HW Architect (`outputs/<run-id>/`)."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from hw_architect.schemas import (
    BOM_CSV_COLUMNS,
    DEFAULT_SAFETY_DISCLAIMER,
    BomModel,
    SpecModel,
    VerificationResultModel,
    WiringModel,
)
from hw_architect.tools.kicad_export import export_kicad_schematic, render_wiring_diagram

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def sanitize_slug(text: str, max_len: int = 40) -> str:
    """Convert an arbitrary project title into a filesystem-safe lowercase slug."""
    cleaned = _SLUG_RE.sub("-", text.lower()).strip("-")
    if not cleaned:
        return "design"
    return cleaned[:max_len].rstrip("-") or "design"


def _ensure_confined(path: Path, allowed_root: Path) -> Path:
    resolved_target = path.resolve()
    resolved_root = allowed_root.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(
            f"Path '{resolved_target}' escapes allowed root '{resolved_root}'."
        ) from exc
    return resolved_target


def create_run_dir(
    output_root: Path,
    project_title: str,
    *,
    timestamp: str | None = None,
) -> Path:
    """Create and return `<output_root>/<timestamp>_<slug>/` safely confined under root."""
    root = output_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    ts = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = sanitize_slug(project_title)
    candidate = _ensure_confined(root / f"{ts}_{slug}", root)
    suffix = 1
    while candidate.exists():
        candidate = _ensure_confined(root / f"{ts}_{slug}_{suffix}", root)
        suffix += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def _format_bom_csv(bom: BomModel) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(BOM_CSV_COLUMNS), lineterminator="\n")
    writer.writeheader()
    for item in bom.items:
        row = item.model_dump()
        writer.writerow(
            {col: ("" if row.get(col) is None else row.get(col)) for col in BOM_CSV_COLUMNS}
        )
    return buf.getvalue()


def _md_cell(value: Any) -> str:
    """Escape pipe characters and newlines for safe Markdown table cells."""
    return str(value).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def _format_architecture_md(
    spec: SpecModel | None,
    bom: BomModel | None,
    wiring: WiringModel | None,
) -> str:
    lines: list[str] = []
    title = spec.project_title if spec else "HW Architect Design"
    lines.append(f"# {title}\n")
    if spec:
        lines.append("## 1. System Specification\n")
        lines.append(f"{spec.summary}\n")
        lines.append(
            f"- **Power Source:** {spec.power_source} ({spec.supply_voltage_v}V DC, "
            f"max {spec.max_supply_current_ma:.0f} mA)"
        )
        lines.append(f"- **Budget Cap:** {spec.budget_eur:.2f} EUR")
        lines.append(f"- **Required Interfaces:** {', '.join(spec.required_interfaces)}")
        if spec.preferred_mcu_features:
            lines.append(f"- **Preferred MCU Features:** {', '.join(spec.preferred_mcu_features)}")
        lines.append("\n### Functional Requirements\n")
        for req in spec.functional_requirements:
            lines.append(f"- {req}")
        if spec.constraints:
            lines.append("\n### Constraints\n")
            for con in spec.constraints:
                lines.append(f"- {con}")
        if spec.revision_notes:
            lines.append(f"\n### Revision Notes\n\n{spec.revision_notes}")
        lines.append("")

    if bom:
        lines.append("## 2. Bill of Materials (BOM)\n")
        lines.append(f"- **Selected MCU:** `{bom.selected_mcu_id}`")
        lines.append(f"- **Sourcing Mode:** `{bom.sourcing_mode}`")
        lines.append(
            f"- **Total Cost:** {bom.total_price_eur:.2f} EUR / {bom.budget_eur:.2f} EUR "
            f"({'within budget' if bom.within_budget else 'OVER BUDGET'})"
        )
        lines.append(f"- **Total Peak Current:** {bom.total_peak_current_ma:.1f} mA")
        lines.append(f"- **Selection Rationale:** {bom.selection_rationale}\n")
        lines.append("| Component ID | Name | Category | Qty | Unit (EUR) | Max Current (mA) |")
        lines.append("| :--- | :--- | :--- | :---: | :---: | :---: |")
        for item in bom.items:
            lines.append(
                f"| `{_md_cell(item.component_id)}` | {_md_cell(item.name)} | "
                f"{_md_cell(item.category)} | {item.quantity} | "
                f"{item.unit_price_eur:.2f} | {item.max_current_ma:.1f} |"
            )
        lines.append("")

    if wiring:
        lines.append("## 3. Wiring Overview\n")
        lines.append(f"- **MCU:** `{wiring.mcu_id}` | **Supply Rail:** {wiring.supply_rail_v}V DC")
        if wiring.i2c_assignments:
            lines.append("\n### I2C Address Map\n")
            lines.append("| Component | Bus | Address |")
            lines.append("| :--- | :--- | :--- |")
            for a in wiring.i2c_assignments:
                lines.append(f"| `{a.component_id}` | `{a.bus}` | `{a.address}` |")
        lines.append("\n### Connections\n")
        lines.append("| ID | Net | From | To | Signal |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for c in wiring.connections:
            lines.append(
                f"| {_md_cell(c.id)} | `{_md_cell(c.net_name)}` | "
                f"`{_md_cell(c.from_component)}.{_md_cell(c.from_pin)}` | "
                f"`{_md_cell(c.to_component)}.{_md_cell(c.to_pin)}` | "
                f"{_md_cell(c.signal_type)} |"
            )
        lines.append("")

    if bom:
        switched_actuators = [
            item.component_id
            for item in bom.items
            if "relay" in item.component_id.lower() or "mosfet" in item.component_id.lower()
        ]
        if switched_actuators:
            lines.append("## 4. External Load & Protection Notes\n")
            lines.append(
                "- **Separate Load Supply:** External load current (such as a pump or motor "
                "switched via "
                f"{', '.join(f'`{cid}`' for cid in switched_actuators)}) is excluded from the "
                "MCU/control BOM peak current estimate and must be powered from a properly "
                "sized separate low-voltage DC supply."
            )
            lines.append(
                "- **Load Wiring & Flyback Protection:** Wire relay dry contacts (`COM`/`NO`/`NC`) "
                "or MOSFET load terminals (`VOUT`/`GND_LOAD`) in series with the external load "
                "supply, and place a reverse-biased flyback diode (for example 1N5819 or 1N4007) "
                "across any inductive load such as a DC pump or solenoid."
            )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _format_verification_report_md(ver: VerificationResultModel) -> str:
    status_label = "PASSED" if ver.passed else "FAILED"
    lines = [
        f"# Verification Report ({status_label})\n",
        f"- **Status:** {status_label}",
        f"- **Iteration:** {ver.iteration} / {ver.max_iterations}",
        f"- **Retryable:** {ver.retryable}",
        f"- **KiCad CLI Status:** `{ver.kicad_cli_status}`",
        f"- **Summary:** {ver.summary}\n",
        "## Checks\n",
    ]
    if ver.checks:
        lines.append("| Code | Severity | Category | Components | Message |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for chk in ver.checks:
            comps = (
                ", ".join(f"`{_md_cell(c)}`" for c in chk.component_ids)
                if chk.component_ids
                else "-"
            )
            lines.append(
                f"| `{_md_cell(chk.code)}` | {_md_cell(chk.severity)} | "
                f"{_md_cell(chk.category)} | {comps} | {_md_cell(chk.message)} |"
            )
    else:
        lines.append("No findings reported.")

    if not ver.passed and not ver.retryable:
        lines.append("\n## Action Required\n")
        lines.append(
            "Verification failed due to non-retryable BOM-level constraints (such as budget "
            "or total supply current limits). Re-run interactively and choose `[r]evise` at "
            "the BOM approval gate to select lower-cost or lower-current components."
        )

    lines.append("\n## Safety Notice\n")
    lines.append(ver.safety_disclaimer)
    return "\n".join(lines).rstrip() + "\n"


def write_output_bundle(
    run_dir: Path,
    state: dict[str, Any],
    *,
    allowed_root: Path | None = None,
    catalog_path: Path | None = None,
) -> list[Path]:
    """Write all 10 HW Architect bundle artifacts cleanly inside `run_dir`."""
    resolved_run = run_dir.resolve()
    if allowed_root is not None:
        _ensure_confined(resolved_run, allowed_root)
    resolved_run.mkdir(parents=True, exist_ok=True)

    spec = SpecModel.model_validate(state["spec"]) if isinstance(state.get("spec"), dict) else None
    bom = BomModel.model_validate(state["bom"]) if isinstance(state.get("bom"), dict) else None
    wiring = (
        WiringModel.model_validate(state["wiring"])
        if isinstance(state.get("wiring"), dict)
        else None
    )
    if isinstance(state.get("verification_result"), dict):
        verification = VerificationResultModel.model_validate(state["verification_result"])
    else:
        verification = VerificationResultModel(
            passed=False,
            retryable=False,
            iteration=max(1, min(int(state.get("iteration", 1)), 3)),
            kicad_cli_status="skipped_not_installed",
            checks=[],
            summary="Verification result was not recorded.",
            safety_disclaimer=DEFAULT_SAFETY_DISCLAIMER,
        )

    written: list[Path] = []

    def _write(filename: str, content: str) -> Path:
        target = _ensure_confined(resolved_run / filename, resolved_run)
        target.write_text(content, encoding="utf-8")
        written.append(target)
        return target

    # 1. spec.json
    _write("spec.json", json.dumps(spec.model_dump() if spec else {}, indent=2) + "\n")

    # 2. architecture.md
    _write("architecture.md", _format_architecture_md(spec, bom, wiring))

    # 3. bom.json
    _write("bom.json", json.dumps(bom.model_dump() if bom else {}, indent=2) + "\n")

    # 4. bom.csv
    _write(
        "bom.csv",
        _format_bom_csv(bom) if bom else (",".join(BOM_CSV_COLUMNS) + "\n"),
    )

    # 5. wiring.json
    _write("wiring.json", json.dumps(wiring.model_dump() if wiring else {}, indent=2) + "\n")

    # 6. wiring.kicad_sch (preserve exporter output if present, else generate fallback)
    sch_path = _ensure_confined(resolved_run / "wiring.kicad_sch", resolved_run)
    if state.get("export_errors") or not sch_path.exists():
        if wiring and bom:
            res = export_kicad_schematic(
                wiring.model_dump(),
                bom.model_dump(),
                str(sch_path),
                allowed_root=resolved_run,
                catalog_path=catalog_path,
            )
            if not res["ok"]:
                sch_path.write_text(
                    '(kicad_sch (version 20231120) (generator "hw_architect"))\n',
                    encoding="utf-8",
                )
        else:
            sch_path.write_text(
                '(kicad_sch (version 20231120) (generator "hw_architect"))\n',
                encoding="utf-8",
            )
    written.append(sch_path)

    # 7. wiring_diagram.svg (preserve exporter output if present, else render fallback)
    svg_path = _ensure_confined(resolved_run / "wiring_diagram.svg", resolved_run)
    if state.get("export_errors") or not svg_path.exists():
        if wiring and bom:
            res_svg = render_wiring_diagram(
                wiring.model_dump(),
                bom.model_dump(),
                str(svg_path),
                allowed_root=resolved_run,
            )
            if not res_svg["ok"]:
                svg_path.write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg"></svg>\n', encoding="utf-8"
                )
        else:
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"></svg>\n', encoding="utf-8"
            )
    written.append(svg_path)

    # 8. firmware.py
    firmware_text = state.get("firmware_code")
    if not isinstance(firmware_text, str) or not firmware_text.strip():
        firmware_text = "# Firmware was not generated due to earlier pipeline failure.\n"
    _write("firmware.py", firmware_text.rstrip() + "\n")

    # 9. verification_result.json
    _write("verification_result.json", json.dumps(verification.model_dump(), indent=2) + "\n")

    # 10. verification_report.md
    _write("verification_report.md", _format_verification_report_md(verification))

    return written

"""Static MicroPython syntax and pin/I2C alignment verification tools.

Generated firmware is NEVER executed; all checks run purely via Python's `ast`.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from hw_architect.schemas import CheckFindingModel, WiringModel

_MCU_GPIO_RE = re.compile(r"^(?:GPIO|GP)(\d+)$", re.IGNORECASE)
_I2C_ADDR_NAME_RE = re.compile(r"(?:addr|i2c)", re.IGNORECASE)
_I2C_METHOD_NAMES: frozenset[str] = frozenset(
    {
        "writeto",
        "readfrom",
        "writeto_mem",
        "readfrom_mem",
        "readfrom_mem_into",
        "writeto_mem_into",
        "writeto_then_readfrom",
    }
)
_I2C_MEM_METHODS: frozenset[str] = frozenset(
    {"writeto_mem", "readfrom_mem", "readfrom_mem_into", "writeto_mem_into"}
)
_BYTE_CONTAINERS: frozenset[str] = frozenset({"bytes", "bytearray"})


def _finding(code: str, message: str, component_ids: list[str] | None = None) -> dict[str, Any]:
    return CheckFindingModel(
        code=code,
        severity="error",
        category="firmware",
        message=message,
        component_ids=component_ids or [],
    ).model_dump()


def check_python_syntax(code_str: str) -> dict[str, Any]:
    """Verify MicroPython syntax statically using `ast.parse()` only."""
    if not isinstance(code_str, str) or not code_str.strip():
        msg = "Firmware code is empty."
        return {
            "ok": False,
            "data": {"valid": False, "checks": [_finding("ERR_FIRMWARE_SYNTAX", msg)]},
            "errors": [msg],
        }

    try:
        ast.parse(code_str)
    except SyntaxError as exc:
        msg = f"SyntaxError at line {exc.lineno}, offset {exc.offset}: {exc.msg}"
        return {
            "ok": False,
            "data": {
                "valid": False,
                "line": exc.lineno,
                "offset": exc.offset,
                "checks": [_finding("ERR_FIRMWARE_SYNTAX", msg)],
            },
            "errors": [msg],
        }

    return {"ok": True, "data": {"valid": True, "checks": []}, "errors": []}


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _is_int_literal(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int)
        and not isinstance(node.value, bool)
    )


def _resolve_pin_value(node: ast.AST, int_constants: dict[str, int]) -> int | None:
    if _is_int_literal(node):
        assert isinstance(node, ast.Constant)
        return int(node.value)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        match = _MCU_GPIO_RE.match(node.value.strip())
        if match:
            return int(match.group(1))
    if isinstance(node, ast.Name) and node.id in int_constants:
        return int_constants[node.id]
    return None


def _resolve_int(node: ast.AST, int_constants: dict[str, int]) -> int | None:
    if _is_int_literal(node):
        assert isinstance(node, ast.Constant)
        return int(node.value)
    if isinstance(node, ast.Name) and node.id in int_constants:
        return int_constants[node.id]
    return None


def _is_hex_source(code_str: str, node: ast.AST) -> bool:
    segment = ast.get_source_segment(code_str, node)
    if not segment:
        return False
    return segment.strip().lower().startswith("0x")


def _extract_module_constants(tree: ast.Module, code_str: str) -> tuple[dict[str, int], set[str]]:
    """Collect simple module-level integer constants and track which were hex literals."""
    int_constants: dict[str, int] = {}
    hex_constant_names: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, ast.Name) and _is_int_literal(stmt.value):
                assert isinstance(stmt.value, ast.Constant)
                int_constants[target.id] = int(stmt.value.value)
                if _is_hex_source(code_str, stmt.value):
                    hex_constant_names.add(target.id)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            if stmt.value is not None and _is_int_literal(stmt.value):
                assert isinstance(stmt.value, ast.Constant)
                int_constants[stmt.target.id] = int(stmt.value.value)
                if _is_hex_source(code_str, stmt.value):
                    hex_constant_names.add(stmt.target.id)
    return int_constants, hex_constant_names


def _normalize_hex(val: int) -> str:
    return f"0x{val:02X}"


def _extract_expected_wiring_pins(wiring: WiringModel) -> tuple[set[int], set[str]]:
    expected_pins: set[int] = set()
    for conn in wiring.connections:
        if conn.signal_type in {"power", "ground"}:
            continue
        if conn.from_component == wiring.mcu_id:
            match = _MCU_GPIO_RE.match(conn.from_pin.strip())
            if match:
                expected_pins.add(int(match.group(1)))
        if conn.to_component == wiring.mcu_id:
            match = _MCU_GPIO_RE.match(conn.to_pin.strip())
            if match:
                expected_pins.add(int(match.group(1)))

    expected_i2c = {_normalize_hex(int(a.address, 16)) for a in wiring.i2c_assignments}
    return expected_pins, expected_i2c


def _extract_i2c_addr_from_assignment(
    target_name: str,
    value_node: ast.AST,
    code_str: str,
) -> str | None:
    if not _I2C_ADDR_NAME_RE.search(target_name):
        return None
    if _is_int_literal(value_node) and _is_hex_source(code_str, value_node):
        assert isinstance(value_node, ast.Constant)
        val = int(value_node.value)
        if 0x08 <= val <= 0x77:
            return _normalize_hex(val)
    return None


def verify_firmware_pins(wiring_data: dict[str, Any], code_str: str) -> dict[str, Any]:
    """Statically verify that `firmware.py` pins and I2C addresses match `wiring.json`."""
    try:
        wiring = WiringModel.model_validate(wiring_data)
    except Exception as exc:
        msg = f"Invalid wiring_data for firmware check: {exc}"
        return {"ok": False, "data": {"checks": []}, "errors": [msg]}

    syntax_res = check_python_syntax(code_str)
    if not syntax_res["ok"]:
        return syntax_res

    tree = ast.parse(code_str)
    int_constants, hex_constant_names = _extract_module_constants(tree, code_str)

    found_pins: set[int] = set()
    found_i2c_addresses: set[str] = set()

    for node in ast.walk(tree):
        # 1. Variable assignments whose name signals an I2C address (e.g. BME_ADDR = 0x76).
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    addr = _extract_i2c_addr_from_assignment(target.id, node.value, code_str)
                    if addr is not None:
                        found_i2c_addresses.add(addr)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.value is not None:
                addr = _extract_i2c_addr_from_assignment(node.target.id, node.value, code_str)
                if addr is not None:
                    found_i2c_addresses.add(addr)

        if not isinstance(node, ast.Call):
            continue

        name = _call_name(node)

        # 2. Pin / ADC / bus constructor pin extraction.
        if name in {"Pin", "ADC"}:
            pin_arg: ast.AST | None = None
            if node.args:
                pin_arg = node.args[0]
            else:
                for kw in node.keywords:
                    if kw.arg == "id":
                        pin_arg = kw.value
                        break
            if pin_arg is not None:
                pin_val = _resolve_pin_value(pin_arg, int_constants)
                if pin_val is not None:
                    found_pins.add(pin_val)

        elif name in {"I2C", "SoftI2C"}:
            for kw in node.keywords:
                if kw.arg in {"scl", "sda"}:
                    pin_val = _resolve_pin_value(kw.value, int_constants)
                    if pin_val is not None:
                        found_pins.add(pin_val)

        elif name == "UART":
            for kw in node.keywords:
                if kw.arg in {"tx", "rx"}:
                    pin_val = _resolve_pin_value(kw.value, int_constants)
                    if pin_val is not None:
                        found_pins.add(pin_val)

        elif name in {"SPI", "SoftSPI"}:
            for kw in node.keywords:
                if kw.arg in {"sck", "mosi", "miso"}:
                    pin_val = _resolve_pin_value(kw.value, int_constants)
                    if pin_val is not None:
                        found_pins.add(pin_val)

        # 3. Context-aware I2C hex address extraction (avoids false positives on registers/masks).
        for kw in node.keywords:
            if kw.arg in {"addr", "address", "i2c_addr"}:
                addr_val = _resolve_int(kw.value, int_constants)
                if addr_val is not None and 0x08 <= addr_val <= 0x77:
                    found_i2c_addresses.add(_normalize_hex(addr_val))

        if name in _I2C_METHOD_NAMES and node.args:
            first_arg = node.args[0]
            addr_val = _resolve_int(first_arg, int_constants)
            if addr_val is not None and 0x08 <= addr_val <= 0x77:
                if _is_hex_source(code_str, first_arg) or (
                    isinstance(first_arg, ast.Name) and first_arg.id in hex_constant_names
                ):
                    found_i2c_addresses.add(_normalize_hex(addr_val))
        elif name not in _BYTE_CONTAINERS and name not in _I2C_MEM_METHODS:
            # Positional 0x hex literal passed to a sensor/display driver constructor.
            for arg in node.args:
                if _is_int_literal(arg) and _is_hex_source(code_str, arg):
                    assert isinstance(arg, ast.Constant)
                    val = int(arg.value)
                    if 0x08 <= val <= 0x77:
                        found_i2c_addresses.add(_normalize_hex(val))

    expected_pins, expected_i2c = _extract_expected_wiring_pins(wiring)
    checks: list[dict[str, Any]] = []

    missing_pins = sorted(expected_pins - found_pins)
    extra_pins = sorted(found_pins - expected_pins)
    missing_i2c = sorted(expected_i2c - found_i2c_addresses)
    extra_i2c = sorted(found_i2c_addresses - expected_i2c)

    if missing_pins:
        checks.append(
            _finding(
                "ERR_FIRMWARE_PIN_MISMATCH",
                f"Wired MCU GPIO pin(s) missing from firmware.py: {missing_pins}.",
                [wiring.mcu_id],
            )
        )
    if extra_pins:
        checks.append(
            _finding(
                "ERR_FIRMWARE_PIN_MISMATCH",
                f"Firmware initializes unwired MCU GPIO pin(s): {extra_pins}.",
                [wiring.mcu_id],
            )
        )
    if missing_i2c:
        checks.append(
            _finding(
                "ERR_FIRMWARE_PIN_MISMATCH",
                f"Wired I2C address(es) missing from firmware.py: {missing_i2c}.",
                [a.component_id for a in wiring.i2c_assignments],
            )
        )
    if extra_i2c:
        checks.append(
            _finding(
                "ERR_FIRMWARE_PIN_MISMATCH",
                f"Firmware references I2C address(es) not in wiring.json: {extra_i2c}.",
                [wiring.mcu_id],
            )
        )

    errors = [c["message"] for c in checks]
    return {
        "ok": len(checks) == 0,
        "data": {
            "checks": checks,
            "expected_pins": sorted(expected_pins),
            "found_pins": sorted(found_pins),
            "expected_i2c_addresses": sorted(expected_i2c),
            "found_i2c_addresses": sorted(found_i2c_addresses),
        },
        "errors": errors,
    }

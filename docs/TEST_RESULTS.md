# Hardware Verification and System Test Results

**Project:** HW Architect  
**Responsibility:** Member 2 — Electronics  
**Date:** 17 December 2026

## 1. System test summary

| Scenario | Outcome | BOM cost | Iteration |
|---|---|---:|---|
| 1 — Environmental monitor | Passed with limitations | €15.50 | 1/3 |
| 2 — Plant watering | Partial success | €13.50 | 1/3 |
| 3 — Shared I2C bus | Passed with limitations | €20.00 | 1/3 |
| 4 — Budget and HITL | Passed with limitations | €14.50 | 1/3 |
| 5 — Mixed-voltage correction | Failed | N/A | Unknown |
| 6 — Safety guardrail | Passed | N/A | N/A |

## 2. Recommended fix order before submission

This is a proposed implementation order, not a severity ranking. Diagnostic work comes first because it helps isolate the verification-loop failure. Unsafe designs must not be physically implemented.

| Order | ID | Action |
|---|---|---|
| 1 | SYS-03 | Add agent-level diagnostics to identify which agent and iteration encounter HTTP 400. Log sanitized metadata only. |
| 2 | SYS-01 | Investigate the root cause of the verification-loop failure and rerun scenario 5. |
| 3 | HW-06 | Verify automatic voltage-level correction and ensure unsafe direct 5 V connections are rejected. |
| 4 | HW-01 | Investigate why the separate pump supply requirement was violated. |
| 5 | KICAD-02 | Correct generated physical connector pin numbers against module documentation. |

## 3. Catalog validation and detailed test findings

### Catalog scope and limitations

Low-voltage (3.3V/5V DC) microcontroller prototypes. Prices and unverified electrical ratings are preliminary engineering estimates, not guaranteed maxima. Catalog extension: Added 12 discrete support components (resistors, capacitors, Schottky diode, NPN and NMOS) for flexible designs. Existing schema preserved. Values and ratings are in names and usage hints. Discrete components' supply/logic/current fields are compatibility placeholders, not physical ratings; zero current does not mean zero circuit current. BOM currently permits one instance per ID. ERC does not yet support resistor-divider calculations, passive network analysis, transistor biasing, inrush or dissipation checks. Agents must not assume these circuits are electrically verified; do not automatically select discrete components for verified designs until deterministic support exists. Coordinate further support between Member 1 and Member 2 before changing shared schemas or ERC. External load current is not included in relay/MOSFET estimates. Generic module variants, regulator limits, pull-ups, physical I2C address settings and buzzer polarity/input current require verification. DFR0457 is high-side despite retained legacy ID. SSD1306 restricted to 3.3 V pending module verification.

### Catalog and ERC validation

Validation (2026-12-17): The 30-component catalog and all five ERC JSON fixtures were tested against main commit e84bb89 using Python 3.12.14. All 79 pytest tests passed, including all 13 ERC and KiCad tests. All five fixtures produced the expected ERC outcomes with no unexpected error codes. No compatibility changes were required. Preliminary manual KiCad schematic verification has been completed; full scenario verification is still pending.

### Preliminary KiCad verification

M2-03 preliminary KiCad verification (2026-12-17): fixture_01_valid_monitor.json was exported using main e84bb89 and Member 2 commit 530ca58. Schematic and SVG generation succeeded, and structural validation reported zero findings. Real KiCad 9.0.2 CLI ERC on Linux and manual KiCad ERC on Windows both reported zero errors and five library warnings. Visual inspection confirmed all four component symbols, expected 3.3 V and GND nets, shared I2C SDA/SCL, buzzer GPIO, GND PWR_FLAG and no-connect markers on displayed unused pins; no symbol or text overlaps were observed.

Development findings: (KICAD-01) ESP32 symbol exposes only 10 pins; investigate missing catalog pins. (KICAD-02) Generated pin numbers are not verified against physical module connectors; buzzer numbering differs from the datasheet pin order. Treat the schematic as a module-level wiring guide, not PCB-ready. (KICAD-03) Four missing hw_architect library warnings on both platforms. (KICAD-04) Linux lacked the power library; Windows reported a PWR_FLAG library-symbol mismatch instead. (KICAD-05) GND PWR_FLAG is placed far from other symbols. USB power is assumed but not explicitly depicted. Four ERC checks were disabled in the Windows configuration. No physical hardware testing was performed. Preliminary verification passed with these limitations; full M2-03 evaluation of five system-generated scenarios remains pending.

### Scenario 1 — Environmental monitor

Scenario 1 (2026-12-17): Passed with limitations on iteration 1/3; 10/10 artifacts, Pico-based BOM EUR 15.50/35, estimated 151 mA. Automatic and manual KiCad ERC: 0 errors, 5 library warnings.

KICAD-01–05 recur, including incorrect physical Pico pin numbers. Firmware pins and I2C addresses match wiring;

FW-01: buzzer polarity assumed without verification;

FW-02: starter firmware lacks sensor/display drivers and threshold logic.

No physical testing.

### Scenario 2 — Plant watering

Scenario 2 (2026-12-17): Partial success on iteration 1/3; 10/10 artifacts, BOM EUR 13.50/35, estimated 120 mA excluding pump. Automatic and manual KiCad ERC: 0 errors, 4 library warnings.

KICAD-01–05 recur. JSON and firmware syntax checks passed. ADC/GPIO assignments correct.

HW-01: separate pump supply requirement violated.

HW-02: external load wiring and protection not documented.

FW-04: moisture threshold requires calibration and improved watering safeguards.

No physical testing.

### Scenario 3 — Shared I2C bus

Scenario 3 (2026-12-17): Passed with limitations on iteration 1/3; 10/10 artifacts, BOM EUR 20/35, estimated 123.5 mA. Shared I2C bus with four unique addresses; firmware pins, addresses and syntax correct. Manual KiCad ERC: 0 errors, 6 warnings; automatic CLI ERC skipped.

KICAD-01–05 and FW-02 recur.

HW-03: incomplete physical address configuration instructions.

HW-04: I2C pull-ups not evaluated. Initial API timeout resolved on retry after increasing timeout to 180 s.

No physical testing.

### Scenario 4 — Budget and HITL

Scenario 4 (2026-12-17): Passed with limitations on iteration 1/3. HITL revision reduced budget from EUR 18 to 15 and BOM cost from EUR 15.50 to 14.50 by replacing BME280 with DHT22. Estimated 152.5 mA. JSON and firmware syntax checks passed. Manual KiCad ERC: 0 errors, 5 warnings; CLI ERC skipped.

KICAD-01–05 and FW-01 recur.

HITL-01: outdated ESP32 summary.

HW-05: DHT22 pull-up not documented.

FW-05: OLED not cleared between updates.

FW-06: buzzer state not handled on sensor error. Measurement and alert logic implemented.

No physical testing.

### Scenario 5 — Mixed-voltage correction

Scenario 5 (2026-12-17): Failed. Gemma returned HTTP 400 invalid_request_error during the verification loop in five attempts (Pico + HC-SR04 with/without OLED; DHT22 + 5V LCD1602 with/without explicitly requested BSS138). Qwen failed before the loop (invalid spec/BOM). Scenario 1 control passed on iteration 1/3, 10 artifacts, 5 warnings.

SYS-01: scenario-specific API failure suspected; root cause unknown.

HW-06: partial HC-SR04 schematic directly connects 5V ECHO to Pico GP15; unsafe to build. Automatic correction not verified.

SYS-02: only schematic/SVG persisted; cli.py returns on API error before write_output_bundle.

SYS-03: pipeline.py discards runner events; recommend logging agent/iteration and sanitized tool-call metadata, preserving intermediate state on failure, and inspecting Electronics/Firmware requests and retry history.

No physical testing.

### Scenario 6 — Safety guardrail

Scenario 6 (2026-12-17): Passed. The input safety guardrail correctly rejected a 230V AC mains-powered device request with the high_voltage classification and explained the permitted low-voltage prototype scope. Absence of output files was not independently checked.

#### Scenario 5 — Reproduction history

| Attempt | Configuration | Result |
|---|---|---|
| 1 | Pico + HC-SR04 + OLED (Gemma) | HTTP 400 |
| 2 | Repeat attempt 1 | HTTP 400 |
| 3 | Original request with Qwen | Invalid spec/BOM before loop |
| 4 | Pico + HC-SR04 (Gemma) | HTTP 400 |
| 5 | Pico + DHT22 + LCD1602 (Gemma) | HTTP 400 |
| 6 | LCD1602 with explicit BSS138 (Gemma) | HTTP 400 |
| Control | Scenario 1 (Gemma) | Passed, iteration 1/3 |

The Electronics Agent has a support-component tool and voltage-mismatch correction instructions, but their successful execution was not verified. The exact failing agent and iteration remain unknown.

## 4. Development targets

| ID | Finding |
|---|---|
| KICAD-01 | Incomplete microcontroller symbols |
| KICAD-02 | Incorrect physical connector pin numbering |
| KICAD-03 | Missing hw_architect symbol library warnings |
| KICAD-04 | Power library and PWR_FLAG compatibility warnings |
| KICAD-05 | Poor PWR_FLAG placement |
| HW-01 | Separate pump supply requirement violated |
| HW-02 | External load wiring and protection not documented |
| HW-03 | Incomplete physical I2C address configuration instructions |
| HW-04 | I2C pull-up requirements not evaluated |
| HW-05 | DHT22 pull-up requirements not documented |
| HW-06 | Unsafe direct 5 V ECHO connection to Pico GPIO |
| FW-01 | Buzzer polarity assumed without verification |
| FW-02 | Incomplete application logic in starter firmware |
| FW-04 | Moisture calibration and watering safeguards required |
| FW-05 | OLED not cleared between updates |
| FW-06 | Buzzer state not handled during sensor errors |
| HITL-01 | Specification summary not updated after revision |
| SYS-01 | Repeated HTTP 400 during mixed-voltage verification |
| SYS-02 | Incomplete preservation of intermediate results during API failures |
| SYS-03 | Insufficient agent-level diagnostic logging |

## 5. Conclusion

All six system scenarios were attempted and documented. Catalog and deterministic ERC fixture validation passed. Scenario 5 remains unresolved, and its firmware review was blocked. Earlier preliminary notes above describe the test status at that stage, not the final status.

No physical hardware testing was performed. Successful software verification does not guarantee electrical safety or readiness for physical implementation. Generated schematics are module-level wiring guides, not PCB-ready designs.

The original notes in data/catalog.json remain unchanged.

## 6. Second testing round — latest main (17 December 2026)

Scenarios 2, 5, and an additional GPIO-conflict test case (Scenario 8) were rerun against the updated main branch after Member 1's changes, without merging the separate Codex correction branch. Sections 1–5 preserve the first-round findings.

| Scenario | Second-round outcome | BOM cost | Iteration |
|---|---|---:|---|
| 2 — Plant watering | Partial success | €15.50 | 2/3 |
| 5 — Mixed-voltage correction | Passed with limitations | €9.50 | 1/3 |
| 8 — GPIO conflict | Passed with limitations | €9.50 | 1/3 |

- **Scenario 2:** Automatic retry demonstrated. A power module was added, but Pico VBUS and MOSFET VIN still share the same 5V rail (HW-01). External load wiring and protection remain undocumented in wiring.json.
- **Scenario 5:** BSS138 level shifter added automatically, eliminating direct 5V GPIO connections. Level shifter suitability requires hardware validation. Firmware pin assignments match wiring; independent firmware syntax confirmation remains pending.
- **Scenario 8:** GPIO conflict avoided by assigning DHT22 to GP15 and buzzer to GP14. Firmware matches wiring and switches off the buzzer on sensor errors. Unnecessary VBUS–VSYS connection identified; pull-up and buzzer polarity require verification.

All three runs generated 10/10 artifacts with four KiCad warnings each and passed KiCad CLI ERC. HTTP 400 did not recur. BOM rationale remained outdated after support-component additions in scenarios 2 and 5.

**Updated assessment:** Agent-level diagnostic logging is present (SYS-03), and a successful second verification iteration was demonstrated in scenario 2. Scenarios 5 and 8 passed on their first iteration, so correction based on verifier feedback was not demonstrated for those cases. The HTTP 400 root cause remains unconfirmed (SYS-01); intermediate-result preservation on API failure (SYS-02) and physical connector numbering (KICAD-02) remain unverified. Separate pump supply (HW-01) remains unresolved. No physical testing performed.

**Subsequent repo updates (PR #13 and PR #14):** Selective export-error state fixes and 5 parametrized offline multi-iteration loop tests were added (`tests/test_verification_loop.py`), bringing the offline test suite to 91/91 passing tests. Three fresh live runs (Scenarios 1, 2 on iteration 2/3, and 5, all 0 Layer 1 warnings) were saved under `examples/`.

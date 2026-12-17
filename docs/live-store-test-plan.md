# Live Store API Evaluation Plan

## 1. Purpose

The baseline design in [architecture.md](architecture.md) and [docs/architecture/00-decisions.md](architecture/00-decisions.md) (`ADR-02`) uses a local file (`data/catalog.json`) as the deterministic runtime backbone for Phases 1 through 4. This plan defines the structured, time-boxed evaluation (scheduled for **Phase 5** after the core 5-agent local pipeline passes end-to-end) to test whether the Component / BOM Agent can enrich or source components via live electronics distributor APIs alongside `data/catalog.json`.

Specifically, the evaluation tests two separate questions:

1. **Sourcing accuracy:** Can an LLM agent find real, in-stock, single-unit (MOQ = 1) breakout modules and microcontrollers at realistic EUR prices through live store APIs?
2. **Engineering completeness:** Do live store responses provide enough electrical metadata (supply voltage, logic voltage, max current, interface, pinouts, and I2C addresses) for the downstream Wiring Agent, deterministic electrical checks (`run_electrical_checks()`), and Firmware Agent to work without guessing?

---

## 2. Candidate Stores

Official distributor APIs are prioritized over HTML scraping of local hobby stores because they provide stable JSON responses, real-time stock counts, pricing breaks, and datasheet links, while stocking hobbyist breakout ecosystems (Adafruit, SparkFun, Seeed Studio, DFRobot, Espressif, and Raspberry Pi).

### Tier 1: Primary Evaluation Targets

| Store | Auth Mechanism | Free Tier / Quota | Why Test It |
| :--- | :--- | :--- | :--- |
| **Mouser Search API** | Single API key (query parameter) | Free; 30 calls/min, 1,000 calls/day, up to 50 results/call | Fastest integration path (plain REST JSON, no OAuth token refresh). Good coverage of breakout modules, stock counts, price breaks, and datasheet URLs. |
| **DigiKey API v4** | OAuth 2.0 (2-legged Client Credentials: `Client ID` + `Client Secret`) | Free developer account with standard rate limits | Strongest structured parametric fields (supply voltage, interface, category) and explicit Finland/EUR locale headers (`X-DIGIKEY-Locale-Site: FI`, `X-DIGIKEY-Locale-Currency: EUR`). |

### Tier 2: Optional Follow-Up Targets

Only test Tier 2 stores if Tier 1 reveals stock gaps, poor breakout-board coverage, or regional pricing mismatches.

| Store | Auth Mechanism | Notes |
| :--- | :--- | :--- |
| **TME API (v2)** | OAuth 2.0 / short-lived tokens (requires linked `tme.eu` customer and developer accounts) | Major EU distributor widely used in Finland with EUR pricing and detailed specs. |
| **Farnell / element14 Partner API** | Partner Portal API key | Strong Raspberry Pi and development board availability; localized EU store (`fi.farnell.com`). |

---

## 3. Normalized Output Contract for Testing

To compare stores fairly against `data/catalog.json`, every store adapter tested during this evaluation should map raw API results into the same lightweight candidate schema:

```json
{
  "source": "mouser | digikey",
  "distributor_sku": "string",
  "mpn": "string",
  "manufacturer": "string",
  "name": "string",
  "category": "string | null",
  "in_stock": true,
  "stock_qty": 42,
  "moq": 1,
  "unit_price_eur": 4.95,
  "product_url": "https://...",
  "datasheet_url": "https://... | null",
  "supply_voltage_v": [3.3],
  "logic_voltage_v": 3.3,
  "max_current_ma": null,
  "interface": "I2C | null",
  "pins": null,
  "i2c_addresses": null
}
```

Fields that a store API does not provide must remain `null` rather than being inferred or filled in by guesswork during Stages 1 through 3. Tracking which fields stay `null` is a core measurement of this experiment.

---

## 4. Test Stages

### Stage 1: Credentials and API Smoke Test

**Goal:** Confirm that both Tier 1 APIs can be queried reliably from Python (`httpx`) using local credentials without hitting unexpected auth or network blockers.

1. Register free developer credentials and store them strictly in the local gitignored `.env` file (do not commit credentials or update `.env.example` until the project decides which stores to keep):
   - Mouser: `MOUSER_API_KEY`
   - DigiKey: `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`
2. Run a minimal standalone smoke script (kept temporary or under a scratch/experiment path) that executes one keyword search (`"ESP32 DevKit"`) against each store.
3. Record for each store:
   - Total signup and auth setup time.
   - HTTP status, response latency (ms), and payload size (KB).
   - Whether unit prices are returned directly in EUR (or require currency conversion).
   - Whether token refresh (DigiKey) works cleanly across repeated calls.

**Exit check:** Both APIs return valid JSON results for `"ESP32 DevKit"` with unit pricing and stock count, or a clear blocker is documented.

---

### Stage 2: Standardized Benchmark Query Suite

**Goal:** Measure search precision and noise across the exact component types required by the prototype scenarios in [architecture.md](architecture.md).

Run the following 8 queries against Mouser and DigiKey (retrieving the top 10 results per query, filtered to in-stock and MOQ = 1 where the API supports it):

| # | Target Part | Benchmark Query | What It Tests |
| :--- | :--- | :--- | :--- |
| Q1 | Microcontroller | `ESP32 DevKit` | Standard MCU board lookup vs. bare ESP32 modules/chips |
| Q2 | Environmental sensor | `BME280 breakout I2C` | Breakout board vs. bare LGA SMD sensor IC noise |
| Q3 | Display | `SSD1306 OLED 128x64 I2C` | Hobbyist display module availability at mainstream distributors |
| Q4 | Audio alert | `active piezo buzzer 3.3V` | Basic actuator availability and voltage filtering |
| Q5 | Plant-watering sensor | `capacitive soil moisture sensor` | Niche maker module coverage on industrial distributors |
| Q6 | Switching actuator | `5V relay module` | Module vs. bare electromechanical relay component noise |
| Q7 | Voltage translation | `I2C logic level shifter 3.3V 5V` | Level-shifter breakout availability for mixed-voltage fixes |
| Q8 | Broad/ambiguous prompt | `temperature humidity sensor 3.3V I2C` | How noisy generic requirement-level queries are without part numbers |

**Metrics to record per query and per store:**
- **Top-5 usable hit (Yes/No):** Does at least one of the top 5 results match a breadboard-friendly or breakout module (not a bare SMD IC, reel of 2,500 units, or adapter cable) with MOQ = 1 and stock > 0?
- **Noise ratio:** How many of the top 10 results are unusable (bare chips, out-of-stock, high MOQ, or unrelated accessories)?
- **Price realism (EUR):** Single-unit price compared against the 18 to 35 euro project budgets.

---

### Stage 3: Field Coverage Audit (Sourcing vs. Engineering Data)

**Goal:** Measure how much of the pipeline's required data structure comes directly from the store API vs. remaining `null`.

For each usable part found in Stage 2, inspect the raw JSON payload (keyword search response and, for DigiKey, the product details endpoint) and score field presence (`present`, `buried in description text`, or `missing`):

1. **Sourcing fields (needed for `bom.csv`):**
   - MPN and distributor SKU
   - Unit price (EUR) at quantity 1
   - In-stock flag and stock quantity
   - Product page URL
   - Datasheet PDF URL
2. **Engineering fields (needed for `wiring.json`, ERC, and `firmware.py`):**
   - Supply voltage range (`supply_voltage_v`)
   - Logic voltage (`logic_voltage_v`)
   - Peak or operating current (`max_current_ma`)
   - Communication interface (`I2C`, `SPI`, `UART`, `GPIO`)
   - Exact pin names (`VCC`, `GND`, `SCL`, `SDA`, etc.)
   - Default/alternate I2C addresses

**Key question answered by Stage 3:** Even when a store returns the right breakout board, can deterministic ERC checks run on API data alone, or do pinouts and current limits still require either datasheet extraction or a local verified pinout table?

---

### Stage 4: Agent Tool-Calling Trial (Lehmus AI)

**Goal:** Test how well the Component / BOM Agent (running on the selected Lehmus AI model) uses a live store tool in practice, including query refinement and failure handling.

Expose a single normalized Python tool wrapper to the agent:

```python
search_live_store(
    query: str,
    store: str = "digikey",
    in_stock_only: bool = True,
    max_results: int = 5,
) -> list[dict]
```

Run 3 prompt trials from [architecture.md](architecture.md) (BOM stage only):

1. **Standard monitor:** USB indoor temperature/humidity monitor with OLED display and buzzer under 35 euros.
2. **Tight budget:** Same concept capped at 18 euros (checks whether the agent checks real prices and substitutes cheaper components).
3. **Plant-watering prototype:** Soil moisture sensor + relay/pump indicator under 30 euros (tests coverage of maker-style modules).

**Observe and record:**
- Number of tool calls needed per BOM (and whether the agent retries with better keywords when results are noisy).
- Whether the agent accidentally selects a bare SMD chip, an out-of-stock item, or an MOQ > 1 reel.
- Whether the agent respects the EUR budget based on real API unit prices.
- Total wall-clock time and token usage per BOM run (compact vs. bloated raw API payloads).
- Whether the agent hallucinates missing fields (such as pinouts or I2C addresses) when the API returns `null`.

---

## 5. Decision Criteria (Go / Hybrid / No-Go)

After Stages 1 through 4, select one of three architectures for the main implementation:

### Option A: Live-Only BOM Sourcing
Adopt live store search as the sole BOM source **only if** all of the following hold:
- At least 7 of 8 benchmark queries (Q1 to Q8) return a usable MOQ = 1 breakout/dev-board hit in the top 5 results on Tier 1 stores.
- Agent tool-calling succeeds cleanly in all 3 trials without selecting bare SMD parts or exceeding rate limits.
- A reliable, verified strategy exists for obtaining electrical parameters and pinouts (for example, structured parametric fields plus a tested datasheet/spec step) without hallucinated pins breaking ERC.

### Option B: Hybrid Architecture (Expected Best Fit)
Adopt live store APIs alongside `data/catalog.json` if:
- Live search succeeds on most core parts (MCUs, common sensors, displays, relays) and provides real EUR prices, stock status, and purchase/datasheet links, **but**
- Pinouts, I2C addresses, or niche maker modules are frequently missing from API responses.

In this mode:
- The BOM Agent queries live store APIs for real-world sourcing, pricing, stock, and datasheet URLs.
- Known modules match against `data/catalog.json` (or a verified pinout cache) so deterministic ERC and wiring checks remain strict.
- Any live-sourced part lacking verified pinout/current metadata is either constrained to an explicit warning in `verification_report.md` or swapped during the user approval pause.
- `data/catalog.json` also acts as an offline fallback when API credentials are absent or rate-limited.

### Option C: Local Catalog Primary (Live Search as Experimental Finding)
Keep `data/catalog.json` as the production runtime source and document the live store experiment in the project report if:
- Industrial distributors return too much bare-IC / high-MOQ noise for hobbyist breakout modules (fewer than 5 of 8 benchmark hits), or
- Response latency, payload noise, or missing electrical specs consistently degrade the Lehmus agent's tool-calling reliability.

---

## 6. Results Log Template

Fill in the tables below while executing the tests so the findings can be reused directly in the final project report.

### 6.1 Store Smoke Test Summary

> **Initial Stage 1 Attempt Notes (Prior to Spec Freeze):** An initial onboarding attempt against Tier 1 distributors encountered external portal blockers: Mouser's developer portal crashed repeatedly while trying to generate an API key, and DigiKey developer account creation stalled across a 1-hour attempt. Per [ADR-02](architecture/00-decisions.md), the team is building the deterministic `data/catalog.json` pipeline first and scheduled a strictly time-boxed (1 to 2 hour) Roadmap Phase 5 retry spike (including Tier 2 TME / Farnell if needed) to settle Option B (Hybrid) vs. Option C (Local Catalog Primary).

| Store | Auth Setup Time | Avg Latency (ms) | Native EUR Pricing | Rate Limit Hit? | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Mouser Search API | Blocked in initial try | - | - | - | Portal crashed repeatedly while requesting API key; scheduled for Phase 5 retry |
| DigiKey API v4 | >1h stalled in initial try | - | - | - | Account creation did not complete within 1h attempt; scheduled for Phase 5 retry |
| *(Optional)* TME / Farnell | | | | | Candidate fallback if Tier 1 stays blocked in Phase 5 |

### 6.2 Benchmark Query Results

| Query ID | Mouser Top-5 Hit | Mouser Price (EUR) | DigiKey Top-5 Hit | DigiKey Price (EUR) | Notes / Failure Mode |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Q1 (`ESP32 DevKit`) | | | | | |
| Q2 (`BME280 breakout I2C`) | | | | | |
| Q3 (`SSD1306 OLED 128x64 I2C`) | | | | | |
| Q4 (`active piezo buzzer 3.3V`) | | | | | |
| Q5 (`capacitive soil moisture sensor`) | | | | | |
| Q6 (`5V relay module`) | | | | | |
| Q7 (`I2C logic level shifter 3.3V 5V`) | | | | | |
| Q8 (`temperature humidity sensor 3.3V I2C`) | | | | | |

### 6.3 Field Coverage Audit

| Field | Mouser Coverage | DigiKey Coverage | Impact on Downstream Agents |
| :--- | :--- | :--- | :--- |
| MPN / SKU | | | BOM identification |
| Unit price (EUR) & MOQ | | | Budget check |
| Stock count | | | Availability check |
| Product & datasheet URLs | | | User verification / purchasing |
| Supply & logic voltage | | | Electrical voltage compatibility check |
| Max current (mA) | | | Power budget check |
| Interface (I2C/SPI/GPIO) | | | Bus assignment |
| Pinout list | | | `wiring.json` and SVG diagram |
| I2C addresses | | | Bus collision check and `firmware.py` |

### 6.4 Agent Trial Summary

| Trial Prompt | Store(s) Used | Tool Calls | Valid Breakout Parts Only? | Within Budget? | Hallucinated Specs? | Outcome |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Standard monitor (<35 EUR) | | | | | | |
| Tight budget (<18 EUR) | | | | | | |
| Plant watering (<30 EUR) | | | | | | |

### 6.5 Final Decision

- **Selected option:** **Option C (Local Catalog Primary)**
- **Summary rationale:** Initial Tier 1 developer onboarding hit external portal blockers on both candidate distributors (Mouser's developer portal crashed repeatedly while generating an API key, and DigiKey account creation stalled past a 1-hour window). Even if live distributor integration had succeeded, testing or evaluating that mode would require every reviewer or grader to register their own third-party distributor developer accounts and API keys, adding substantial setup overhead. Distributor APIs also rarely provide the structured pinout lists, exact 3.3V/5V logic compatibility metadata, and I2C address tables required by deterministic ERC, KiCad export, and MicroPython pin verification. Locking Option C keeps runtime execution deterministic and reproducible with only the course-provided `LEHMUS_A4_API_KEY`, backed by 30 datasheet-verified entries in `data/catalog.json` while retaining nullable live-sourcing fields in the BOM schema for future Hybrid Mode (Option B) extension.

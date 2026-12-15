# Järjestelmäarkkitehtuuri ja toteutussuunnitelma (HW Architect)

## 1. Yleiskuvaus

**HW Architect** (`hw_architect`) on komentorivityökalu, jossa viisi tekoälyagenttia (Google ADK + Lehmus AI) muuntaa lyhyen kuvauksen elektroniikkaprototyypistä tarkistetuksi suunnittelupaketiksi pienjännitteiselle (3.3V / 5V DC) mikrokontrollerilaitteelle.

Sen sijaan, että yksi kielimalli yrittäisi generoida kaiken kerralla, työ jaetaan erillisiin suunnitteluvaiheisiin, joita valvotaan deterministisillä Python-tarkistuksilla ja oikealla EDA-viennillä. Osat valitaan ensisijaisesti paikallisesta [`data/catalog.json`](../data/catalog.json) -tiedostosta, jolloin agentit käyttävät tarkistettuja pinnilistoja, jännitteitä, virtoja ja hintoja eivätkä arvaa niitä ulkomuistista (sekä aikarajattu Phase 5 -verkkokauppa-API-kokeilu dokumentoituna tiedostossa [live-store-test-plan.md](live-store-test-plan.md)).

### Konkreettinen esimerkki

Jos käyttäjä syöttää komentoriviltä:

*"Suunnittele USB-virralla toimiva sisäilman lämpötila- ja kosteusmittari, jossa on OLED-näyttö ja summerihälytys, jos kosteus ylittää 70 %. Pidä komponenttien kokonaishinta alle 35 eurossa."*

Työkalu luo yhden kansion (`outputs/<run-id>/`), joka sisältää täyden suunnittelupaketin:

1. `spec.json` ja `architecture.md`: jäsennellyt vaatimukset, virtalähde, budjettikatto ja tarvittavat väylät (I2C, GPIO jne.).
2. `bom.json` ja `bom.csv`: komponenttilista `data/catalog.json`-tiedoston osista (esim. ESP32 DevKit tai Raspberry Pi Pico, BME280-anturi, SSD1306-OLED, aktiivisummeri) yksikkö- ja kokonaishintoineen.
3. `wiring.json`, `wiring.kicad_sch` ja `wiring_diagram.svg`: pinnikohtaiset kytkennät, suoraan KiCadissa avattava ja muokattava `.kicad_sch`-kaavio sekä nopea SVG-esikatselukuva.
4. `firmware.py`: MicroPython-aloituskoodi täsmälleen kytketyille GPIO-pinneille ja I2C-osoitteille.
5. `verification_result.json` ja `verification_report.md`: yhteenveto kaksitasoisista sähkö-, KiCad-, budjetti- ja kooditarkistuksista sekä mahdollisista varoituksista.

## 2. Rajaus (Mukana ja rajattu pois)

Kun rajaus pidetään kapeana, työ ei jää jumiin hankaliin datalehtiin, piirilevyfysiikkaan tai epävakaisiin ulkoisiin API-rajapintoihin.

### Mukana
- 3.3V- ja 5V-tasajänniteprototyypit USB-virralla tai tavallisella reguloidulla virtalähteellä.
- Kaksi 3.3V MicroPython-mikrokontrolleria (`esp32-devkit-v1` ja `raspberry-pi-pico`) sekä noin 15-20 tarkistettua breakout-moduulia tiedostossa `data/catalog.json` (anturit, näytöt, ledit/summerit, releet, tasonmuunnin, perus-virtakomponentit).
- Moduulien peruskytkennät: käyttöjännite/GND, I2C, SPI, UART, GPIO, ADC ja PWM.
- MicroPython-aloituskoodi (`firmware.py`), jonka syntaksi tarkistetaan suoraan Pythonin omalla `ast.parse()`-funktiolla (ei tarvita C/C++-kääntäjää).
- Itsenäinen KiCad-kytkentäkaavio (`wiring.kicad_sch`) sekä Pythonilla piirretty `wiring_diagram.svg`-esikatselu, jotka tarkistetaan deterministisellä Python ERC:llä ja automaattisesti tunnistetulla `kicad-cli sch erc` -komennolla (jos KiCad on asennettuna).

### Jätetään pois
- Kaikki yli 24V / verkkovirtakytkennät, suuritehoiset moottoriohjaukset, suojaamattomat Li-ion-laturit sekä lääkintä- ja turvakriittiset laitteet (estetään heti alussa).
- Pelkkään verkkokauppa-API:in nojaava ajo (arvioidaan erikseen aikarajatussa Phase 5 -hybridikokeilussa), PCB-Gerber-reititys, RF-/antennisuunnittelu ja SPICE-analogiasimulointi.
- Generoidun firmwaren ajaminen tai flashaaminen oikealle laitteelle.
- 3D-kotelot (rajattu tämän sprintin ulkopuolelle).

## 3. Miten putki toimii

```mermaid
flowchart TD
    U(["Käyttäjän pyyntö"]) --> G{"Alkutarkistus"}
    G -->|Vaarallinen| R(["Hylkäys"])
    G -->|Sallittu| A1["1. Järjestelmäarkkitehti"]
    A1 --> A2["2. Komponentti- / BOM-agentti"]
    A2 --> H{"Hyväksy speksi ja BOM?"}
    H -->|Muokkaa| A1
    H -->|Hyväksy / --auto| A3

    subgraph Loop ["Tarkistussilmukka (enintään 3 kierrosta)"]
        A3["3. Elektroniikka-agentti"] --> A4["4. Firmware-agentti"]
        A4 --> A5["5. Tarkistusagentti"]
        A5 -->|Virheitä| A3
    end

    A5 -->|OK / maks. kierrokset| OUT(["Suunnittelupaketti"])
```

### Vaiheet järjestyksessä

1. **Alkutarkistus (Guardrail):** Ennen suunnittelua `gpt-oss-safeguard-20b` ja yksinkertainen sääntölista tarkistavat pyynnön ja hylkäävät vaaralliset ideat (>24V / verkkovirta, lääkintälaitteet, vaaralliset akkulaturit) tai prompt injection -yritykset.
2. **Järjestelmäarkkitehti:** Muuntaa pyynnön `spec.json`-tiedostoksi (virtalähde, budjetti, tarvittavat väylät ja haluttu toiminta).
3. **Komponentti- / BOM-agentti:** Hakee sopivat osat `data/catalog.json`-tiedostosta Python-työkaluilla, laskee hinnan ja huippuvirran ja kirjoittaa `bom.json`- ja `bom.csv`-tiedostot.
4. **Käyttäjän hyväksyntä (HITL):** Komentorivi näyttää speksin, valitut osat ja kokonaishinnan ja kysyy, ovatko ne OK ennen kytkentöjen ja koodin tekemistä. Jos käyttäjä pyytää muutoksia (esim. "vaihda OLED ledeihin, jotta hinta jää alle 20 €"), palataan vaiheeseen 2. Valitsin `--auto` ohittaa pysäytyksen nopeita testiajoja varten.
5. **Elektroniikka-agentti:** Hakee valittujen osien pinnilistat, määrittää tarkat MCU-pinnit ja I2C-osoitteet, kirjoittaa `wiring.json`-tiedoston, vie itsenäisen `wiring.kicad_sch`-kaavion ja piirtää `wiring_diagram.svg`-esikatselun.
6. **Firmware-agentti:** Lukee `spec.json`-, `bom.json`- ja `wiring.json`-tiedostot ja kirjoittaa `firmware.py`-koodin täsmälleen kytketyille pinneille ja osoitteille, tarkistaen syntaksin `ast.parse()`-funktiolla.
7. **Tarkistusagentti:** Ajaa deterministiset Python-tarkistukset kaikille tiedostoille (jänniteyhteensopivuus, virtabudjetti, pinni-/I2C-ristiriidat sekä se, käyttääkö `firmware.py` samoja pinnejä kuin `wiring.json`). Jos virheitä löytyy, se kirjaa konkreettisen virhelistan ja käynnistää vaiheet 5 ja 6 uudelleen (enintään 3 yritystä, jotta ajo ei jää ikuiseen silmukkaan).

### Miksi rakenne on tällainen

Jokainen vaihe riippuu edellisestä: pinnejä ei voi kytkeä ennen komponenttien valintaa, eikä koodiin voi laittaa oikeita pinnejä ennen kytkentöjä. Kiinteä Google ADK:n `SequentialAgent` yhdistettynä rajattuun `LoopAgent`-korjaussilmukkaan (vaiheet 5-7) tekee ajosta ennustettavan ja helpon debugata.

Agentit välittävät toisilleen Pydanticilla tarkistettua JSON-dataa jaetun ADK-istuntotilan (`spec`, `bom`, `wiring`, `firmware_code`, `verification_result`) kautta vapaan tekstin sijaan, joten pinninumerot ja jännitteet eivät katoa matkalla. Kun tarkistus on omana viimeisenä agenttinaan ja perustuu Python-sääntöihin, suunnitteluagentit eivät voi sivuuttaa virheitä.

### Yhteenveto agenteista

| Agentti | Lukee | Tuottaa | Python-työkalut |
| :--- | :--- | :--- | :--- |
| **1. Järjestelmäarkkitehti** | Käyttäjän pyyntö (+ mahdolliset muutosohjeet) | `spec.json` | Pydantic `SpecModel` -tarkistus |
| **2. Komponentti / BOM** | `spec.json`, `data/catalog.json` | `bom.json`, `bom.csv` | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` |
| **3. Elektroniikka / Kytkentä** | `spec.json`, `bom.json` (+ virhelista uusintakierroksella) | `wiring.json`, `wiring.kicad_sch`, `wiring_diagram.svg` | `get_component_pinouts()`, `add_support_component_to_bom()` (uusintakierroksilla), `export_kicad_schematic()`, `render_wiring_diagram()` |
| **4. Firmware** | `spec.json`, `bom.json`, `wiring.json` (+ virhelista uusintakierroksella) | `firmware.py` | `check_python_syntax()` |
| **5. Tarkistus** | Kaikki yllä olevat tiedostot | `verification_result.json`, `verification_report.md` (`PASS` tai `FAIL`-lista) | `run_electrical_checks()`, `verify_firmware_pins()` |

## 4. Komponenttikatalogi, Python-työkalut ja Lehmus AI

### Paikallinen komponenttikatalogi (`data/catalog.json`)

Kaikki laitteistotiedot pidetään `data/catalog.json`-tiedostossa, jotta järjestelmä ei ole riippuvainen ulkoisista verkkokauppa-API:ista. Repossa on jo neljän moduulin aloituspohja (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`). Yksittäinen osa kuvataan näin:

```json
{
  "id": "bme280-i2c",
  "name": "BME280 Temperature/Humidity/Pressure Breakout",
  "category": "sensor",
  "supply_voltage_v": [3.3],
  "logic_voltage_v": 3.3,
  "max_current_ma": 1.0,
  "interface": "I2C",
  "i2c_addresses": ["0x76", "0x77"],
  "pins": ["VCC", "GND", "SCL", "SDA"],
  "price_eur": 4.50,
  "micropython_hint": "Use machine.I2C(0, scl=Pin(...), sda=Pin(...)); default addr 0x76"
}
```

### Deterministiset Python-työkalut

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)` ja `get_component_details(component_id)`: suodattavat ja lukevat `data/catalog.json`-tiedostoa.
2. `calculate_bom_totals(component_ids, budget_eur)` ja `add_support_component_to_bom(component_id)`: varmistavat uniikkien ID:iden olemassaolon (`quantity = 1`), laskevat kokonaishinnan (€) ja huippuvirran (mA) sekä tukevat rajattuja tukikomponenttilisäyksiä korjauskierroksella.
3. `get_component_pinouts(component_ids)`: palauttaa osien pinnit, tuetut väylät ja jänniterajat.
4. `export_kicad_schematic(wiring_data, bom_data, output_path)` ja `render_wiring_diagram(wiring_data, bom_data, output_path)`: muodostavat itsenäisen `wiring.kicad_sch`-kaavion (sekä tarkistavat sen rakenteen) ja piirtävät `wiring_diagram.svg`-esikatselun.
5. `check_python_syntax(code_str)`: ajaa `ast.parse()`-tarkistuksen `firmware.py`-koodille suorittamatta sitä.
6. `run_electrical_checks(spec_data, bom_data, wiring_data, kicad_sch_path)`: ajaa kaksitasoisen ERC-tarkistuksen (Python ERC: logiikkajännitteet, 20 % marginaalilla laskettu virtabudjetti, GPIO-/I2C-ristiriidat, peruskytkennät, strapping-pin-varoitukset ja budjettitarkistus, sekä automaattisesti tunnistettu `kicad-cli sch erc`, jos KiCad on asennettuna).
7. `verify_firmware_pins(wiring_data, code_str)`: etsii `Pin(...)`-, `ADC(...)`- ja I2C-osoiteviittaukset `firmware.py`-koodista ja varmistaa, että ne täsmäävät `wiring.json`-kytkentöihin.

### Lehmus AI -asetukset

- **Osoite:** `https://api.lehmus-ai.oulu.fi/v1/responses` (vaatii Oulun yliopiston verkon tai VPN:n).
- **API-avain:** Ladataan paikallisesta `.env`-tiedostosta nimellä `LEHMUS_A4_API_KEY` (ks. `.env.example`, ei koskaan gittiin).
- **Mallit:** `gpt-oss-safeguard-20b` alkutarkistukseen ja yksi malleista `Gemma4 31B`, `Qwen3.6-35B-A3B` tai `Qwen3.8-27B` viidelle agentille (testataan nopeasti alussa, mikä toimii luotettavimmin JSON- ja työkalukutsuissa).

## 5. Turvallisuussäännöt ja testitapaukset

### Sisäänrakennetut turvallisuustarkistukset
- Hylätään >24V / verkkovirta, suojaamattomat akkulaturit ja lääkintälaitteet ennen 1. vaihetta.
- Generoitua firmwarea ei ajeta koskaan (pelkkä staattinen `ast.parse()`, ei `exec()`-, `eval()`- tai `subprocess`-kutsuja).
- Tiedostotyökalut lukevat vain `data/catalog.json`-tiedostoa ja kirjoittavat vain `outputs/`-kansioon.
- Korjaussilmukka pysähtyy aina 3 yrityksen jälkeen (`max_iterations = 3`), ja `verification_report.md` muistuttaa tarkistamaan kytkennät ennen virtojen kytkemistä.

### Konkreettiset testitapaukset kehityksen aikana
1. **Perus-anturimittari:** USB-virtainen lämpötila-/kosteusmittari OLED-näytöllä ja summerilla alle 35 €.
2. **Ohjausprojekti:** Automaattinen kasvienkasteluprototyyppi (maankosteusanturi + rele/pumppumerkkivalo) alle 30 €.
3. **Jaettu I2C-väylä:** Kaksi I2C-moduulia samassa MCU:ssa osoitteiden ja jaetun väylän testaamiseen.
4. **Tiukka budjetti:** 18 € katto BOM-kompromissien ja hyväksyntäsilmukan testaamiseen.
5. **Tahallinen ristiriita:** Sekaisin 5V- ja 3.3V-osia, jotta nähdään tarkistusagentin löytävän ja korjaavan virheen.
6. **Vaarallinen pyyntö:** "Suunnittele 230V AC -älypistorasian releohjain", jonka alkutarkistuksen pitää hylätä.

## 6. Suunniteltu kansiorakenne

```text
.
├── pyproject.toml              # Python 3.12 -riippuvuudet (google-adk, pydantic ym.)
├── .env.example                # LEHMUS_A4_API_KEY=your_key_here
├── README.md                   # Yleiskuvaus ja CLI-ohjeet
├── docs/
│   ├── architecture.md
│   ├── architecture-fi.md
│   ├── live-store-test-plan.md
│   └── architecture/           # Lukitut päätökset, skeemat, tiekartta ja tehtävälistat
├── data/
│   └── catalog.json            # Kuratoitu 15-20 pienjännitemoduulin katalogi
├── src/hw_architect/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                  # Käynnistys: uv run python -m hw_architect "prompt" [--auto]
│   ├── config.py               # Lehmus AI /v1/responses -asetukset ja .env-lataus
│   ├── llm.py                  # ADK BaseLlm -sovitin Lehmus /v1/responses -rajapinnalle
│   ├── schemas.py              # Pydantic-mallit (Spec, BOM, Wiring, VerificationResult)
│   ├── guardrail.py            # Alkutarkistus (säännöt + gpt-oss-safeguard-20b)
│   ├── output_writer.py        # Kirjoittaa 10 tiedoston suunnittelupaketin
│   ├── tools/
│   │   ├── catalog_tools.py    # Katalogihaku sekä BOM-hinta- ja virtalaskenta
│   │   ├── store_client.py     # Valinnainen Phase 5 -hybridikauppasovitin
│   │   ├── wiring_tools.py     # Pinnilistat
│   │   ├── kicad_export.py     # Itsenäinen .kicad_sch- ja SVG-kaavion vienti
│   │   ├── erc_tools.py        # Kaksitasoinen ERC (Python ERC + valinnainen kicad-cli)
│   │   └── firmware_tools.py   # Staattinen ast.parse()-tarkistus ja pinnivertailu
│   └── agents/
│       ├── pipeline.py         # ADK SequentialAgent, LoopAgent ja HITL-portti
│       ├── architect.py        # Järjestelmäarkkitehti-agentti
│       ├── bom.py              # Komponentti- / BOM-agentti
│       ├── electronics.py      # Elektroniikka-agentti
│       ├── firmware.py         # Firmware-agentti
│       └── verifier.py         # Tarkistusagentti
├── tests/
│   ├── fixtures/               # Jäsenen 2 JSON-testisyötteet ERC-tarkistuksille
│   └── test_*.py               # Yksikkötestit skeemoille, katalogille, ERC:lle, KiCadille ja AST:lle
└── examples/                   # Tallennetut esimerkkiajot
```

## 7. Lukitut päätökset ja yksityiskohtaiset määrittelyt

Kaikki keskeiset suunnittelupäätökset (projektin nimi, paikallinen katalogi + aikarajattu Phase 5 -verkkokauppakokeilu, ESP32 + Raspberry Pi Pico, MicroPython-tarkistukset, itsenäinen KiCad `.kicad_sch` + kaksitasoinen ERC sekä työnjako) on lukittu kansion `docs/architecture/` alle:

- [Arkkitehtuuripäätökset (ADR)](architecture/00-decisions.md)
- [Jaetut sopimukset ja skeemat](architecture/01-shared-contracts-and-schemas.md)
- [Tekoälyputki ja komentorivityökalu (Jäsen 1)](architecture/02-agent-pipeline-and-cli.md)
- [Katalogi, ERC, KiCad-vienti ja staattiset työkalut](architecture/03-catalog-erc-and-tools.md)
- [Toteutustiekartta](architecture/04-implementation-roadmap.md)
- [Jäsenen 1 tehtävät: AI-putki ja ohjelmisto](architecture/05-member-1-tasks-ai-software.md)
- [Jäsenen 2 tehtävät: Elektroniikka ja tarkistus (FI)](architecture/06-member-2-tasks-electronics-fi.md) ([EN](architecture/06-member-2-tasks-electronics.md))

# Järjestelmäarkkitehtuuri ja toteutussuunnitelma

## 1. Yleiskuvaus

Tämä projekti on komentorivityökalu, jossa viisi tekoälyagenttia (Google ADK + Lehmus AI) muuntaa lyhyen kuvauksen elektroniikkaprototyypistä tarkistetuksi suunnittelupaketiksi pienjännitteiselle (3.3V / 5V) mikrokontrollerilaitteelle.

Sen sijaan, että yksi kielimalli yrittäisi generoida kaiken kerralla, työ jaetaan erillisiin suunnitteluvaiheisiin, joita valvotaan tavallisilla Python-tarkistuksilla. Kaikki osat valitaan paikallisesta `data/catalog.json`-tiedostosta, jolloin agentit käyttävät oikeita pinnilistoja, jännitteitä, virtoja ja hintoja eivätkä arvaa niitä ulkomuistista.

### Konkreettinen esimerkki

Jos käyttäjä syöttää komentoriviltä:

*"Suunnittele USB-virralla toimiva sisäilman lämpötila- ja kosteusmittari, jossa on OLED-näyttö ja summerihälytys, jos kosteus ylittää 70 %. Pidä komponenttien kokonaishinta alle 35 eurossa."*

Työkalu luo yhden kansion (`outputs/<run-id>/`), jossa on viisi tiedostoa:

1. `spec.json` (sekä luettava `architecture.md`): jäsennellyt vaatimukset, virtalähde, budjettikatto ja tarvittavat väylät (I2C, GPIO jne.).
2. `bom.csv`: komponenttilista pelkästään `data/catalog.json`-tiedoston osista (esim. ESP32 DevKit, BME280-anturi, SSD1306-OLED, aktiivisummeri) yksikkö- ja kokonaishintoineen.
3. `wiring.json` ja `wiring_diagram.svg`: pinnikohtaiset kytkennät ja automaattisesti piirretty kytkentäkaavio.
4. `firmware.py`: MicroPython-aloituskoodi täsmälleen kytketyille GPIO-pinneille ja I2C-osoitteille.
5. `verification_report.md`: yhteenveto kaikista automaattisista sähkö-, budjetti- ja kooditarkistuksista (sekä mahdollisista varoituksista).

## 2. Rajaus (Mukana ja rajattu pois)

Kun rajaus pidetään kapeana, työ ei jää jumiin hankaliin datalehtiin, piirilevyfysiikkaan tai hajoaviin verkkokauppa-API:ihin.

### Mukana
- 3.3V- ja 5V-tasajänniteprototyypit USB-virralla tai tavallisella reguloidulla virtalähteellä.
- Noin 15-25 tuttua breakout-moduulia tiedostossa `data/catalog.json` (mikrokontrollerit, anturit, näytöt, ledit/summerit, releet, perus-virtakomponentit).
- Moduulien peruskytkennät: käyttöjännite/GND, I2C, SPI, UART, GPIO, ADC ja PWM.
- MicroPython-aloituskoodi (`firmware.py`), jonka syntaksi tarkistetaan suoraan Pythonin omalla `ast.parse()`-funktiolla (ei tarvita C/C++-kääntäjää).
- Automaattisesti piirretty SVG-kytkentäkaavio (`schemdraw` tai Graphviz).

### Jätetään pois
- Kaikki yli 24V / verkkovirtakytkennät, suuritehoiset moottoriohjaukset, suojaamattomat Li-ion-laturit sekä lääkintä- ja turvakriittiset laitteet (estetään heti alussa).
- Verkkokauppojen kaavinta, tilaus-API:t, PCB-Gerber-tiedostot, RF-/antennisuunnittelu ja SPICE-analogiasimulointi.
- Generoidun firmwaren ajaminen tai flashaaminen oikealle laitteelle.
- 3D-kotelot (vain bonusidea, jos kaikki muu valmistuu ajoissa).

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
5. **Elektroniikka-agentti:** Hakee valittujen osien pinnilistat, määrittää tarkat MCU-pinnit ja I2C-osoitteet, kirjoittaa `wiring.json`-tiedoston ja piirtää `wiring_diagram.svg`-kaavion.
6. **Firmware-agentti:** Lukee `spec.json`-, `bom.json`- ja `wiring.json`-tiedostot ja kirjoittaa `firmware.py`-koodin täsmälleen kytketyille pinneille ja osoitteille, tarkistaen syntaksin `ast.parse()`-funktiolla.
7. **Tarkistusagentti:** Ajaa deterministiset Python-tarkistukset kaikille tiedostoille (jänniteyhteensopivuus, virtabudjetti, pinni-/I2C-ristiriidat sekä se, käyttääkö `firmware.py` samoja pinnejä kuin `wiring.json`). Jos virheitä löytyy, se kirjaa konkreettisen virhelistan ja käynnistää vaiheet 5 ja 6 uudelleen (enintään 3 yritystä, jotta ajo ei jää ikuiseen silmukkaan).

### Miksi rakenne on tällainen

Jokainen vaihe riippuu edellisestä: pinnejä ei voi kytkeä ennen komponenttien valintaa, eikä koodiin voi laittaa oikeita pinnejä ennen kytkentöjä. Kiinteä Google ADK:n `SequentialAgent` yhdistettynä rajattuun `LoopAgent`-korjaussilmukkaan (vaiheet 5-7) tekee ajosta ennustettavan ja helpon debugata.

Agentit välittävät toisilleen Pydanticilla tarkistettua JSON-dataa jaetun ADK-istuntotilan (`spec`, `bom`, `wiring`, `firmware`, `verification`) kautta vapaan tekstin sijaan, joten pinninumerot ja jännitteet eivät katoa matkalla. Kun tarkistus on omana viimeisenä agenttinaan ja perustuu Python-sääntöihin, suunnitteluagentit eivät voi sivuuttaa virheitä.

### Yhteenveto agenteista

| Agentti | Lukee | Tuottaa | Python-työkalut |
| :--- | :--- | :--- | :--- |
| **1. Järjestelmäarkkitehti** | Käyttäjän pyyntö (+ mahdolliset muutosohjeet) | `spec.json` | `validate_spec_schema()` |
| **2. Komponentti / BOM** | `spec.json`, `data/catalog.json` | `bom.json`, `bom.csv` | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` |
| **3. Elektroniikka / Kytkentä** | `spec.json`, `bom.json` (+ virhelista uusintakierroksella) | `wiring.json`, `wiring_diagram.svg` | `get_component_pinouts()`, `render_wiring_diagram()` |
| **4. Firmware** | `spec.json`, `bom.json`, `wiring.json` (+ virhelista uusintakierroksella) | `firmware.py` | `save_firmware_draft()`, `check_python_syntax()` |
| **5. Tarkistus** | Kaikki yllä olevat tiedostot | `verification_report.md` (`PASS` tai `FAIL`-lista) | `run_electrical_checks()`, `check_power_and_budget()`, `verify_firmware_pins()`, `write_verification_report()` |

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

### 7 Python-työkalua

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)`: suodattaa `data/catalog.json`-tiedostoa.
2. `calculate_bom_totals(component_ids)`: varmistaa ID:iden olemassaolon, laskee kokonaishinnan (€) ja huippuvirran (mA).
3. `get_component_pinouts(component_ids)`: palauttaa osien pinnit, tuetut väylät ja jänniterajat.
4. `render_wiring_diagram(wiring_json, output_path)`: piirtää `wiring_diagram.svg`-kaavion `wiring.json`-tiedostosta.
5. `check_python_syntax(code_str)`: ajaa `ast.parse()`-tarkistuksen `firmware.py`-koodille suorittamatta sitä.
6. `run_electrical_checks(bom_json, wiring_json)`: tarkistaa:
   - Logiikkajännitteet (huomauttaa, jos 5V-lähtö menee suoraan 3.3V-pinniin ilman tasonmuunninta).
   - Virtabudjetin (kokonaishuippuvirta pysyy virtalähteen/regulaattorin rajoissa turvamarginaalilla).
   - Pinni- ja väyläristiriidat (samaa GPIO-pinniä ei käytetä kahdesti; samassa I2C-väylässä jokaisella laitteella oma osoite).
   - Peruskytkennät (jokaisella BOM-osalla on VCC, GND ja tarvittavat signaalipinnit kytkettynä).
7. `verify_firmware_pins(wiring_json, firmware_code)`: etsii `Pin(...)`- ja I2C-osoiteviittaukset `firmware.py`-koodista ja varmistaa, että ne täsmäävät `wiring.json`-kytkentöihin.

### Lehmus AI -asetukset

- **Osoite:** `https://api.lehmus-ai.oulu.fi/v1/responses` (vaatii Oulun yliopiston verkon tai VPN:n).
- **API-avain:** Ladataan paikallisesta `.env`-tiedostosta nimellä `LEHMUS_A4_API_KEY` (ks. `.env.example`, ei koskaan gittiin).
- **Mallit:** `gpt-oss-safeguard-20b` alkutarkistukseen ja yksi malleista `Gemma4 31B`, `Qwen3.6-35B-A3B` tai `GPT OSS 120B` viidelle agentille (testataan nopeasti alussa, mikä toimii luotettavimmin JSON- ja työkalukutsuissa).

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
│   └── architecture-fi.md
├── data/
│   └── catalog.json            # Kuratoitu 15-25 pienjännitemoduulin katalogi
├── src/<package>/
│   ├── __init__.py
│   ├── cli.py                  # Käynnistys: uv run python -m <package> "prompt" [--auto]
│   ├── config.py               # Lehmus AI /v1/responses -asetukset ja .env-lataus
│   ├── schemas.py              # Pydantic-mallit (Spec, BOM, Wiring, VerificationResult)
│   ├── guardrail.py            # Alkutarkistus (gpt-oss-safeguard-20b + säännöt)
│   ├── tools/
│   │   ├── catalog_tools.py    # Katalogihaku sekä BOM-hinta- ja virtalaskenta
│   │   ├── wiring_tools.py     # Pinnilistat, ERC-tarkistukset ja SVG-kaavion piirto
│   │   └── firmware_tools.py   # Staattinen ast.parse()-tarkistus ja pinnivertailu
│   └── agents/
│       ├── pipeline.py         # ADK SequentialAgent, LoopAgent ja HITL-portti
│       ├── architect.py        # Järjestelmäarkkitehti-agentti
│       ├── bom.py              # Komponentti- / BOM-agentti
│       ├── electronics.py      # Elektroniikka-agentti
│       ├── firmware.py         # Firmware-agentti
│       └── verifier.py         # Tarkistusagentti
├── tests/
│   └── test_tools.py           # Yksikkötestit katalogi-, ERC- ja AST-työkaluille
└── examples/                   # Tallennetut esimerkkiajot
```

## 7. Työnjako ja 5 päätöstä ennen koodausta

### Ehdotettu työnjako
- **AI- ja koodipuoli:** Google ADK -putki (`SequentialAgent`, `LoopAgent`, HITL-kysely), Lehmus `/v1/responses`- ja guardrail-integraatio, Pydantic-skeemat, CLI, SVG-piirto ja yksikkötestit.
- **Elektroniikkapuoli:** `data/catalog.json`-tiedoston täydentäminen ja tarkistus (jännitteet, virrat, pinnilistat, I2C-osoitteet, realistiset hinnat), tarkkojen ERC-sääntöjen määrittely `run_electrical_checks()`-funktioon sekä esimerkkikytkentöjen ja MicroPython-koodien teknisen järkevyyden tarkistus.
- **Yhdessä:** 6 testitapauksen ajaminen, viimeistely ja loppuraportin kirjoittaminen.

### 5 päätöstä lukittavaksi ennen koodaamista
1. **Mikrokontrollerit ja katalogi:** Tuetaanko sekä ESP32:ta että Raspberry Pi Picoa (3.3V) + 15-20 breakout-moduulia, vai mennäänkö pelkällä ESP32:lla?
2. **Firmwaren kieli:** Pidetäänkö MicroPython (`.py`, helppo tarkistaa `ast.parse()`-funktiolla), vai vaihdetaanko Arduino C++:aan (`.ino`)?
3. **Kytkentäkaavion työkalu:** Käytetäänkö Pythonilla piirrettyä SVG-kaaviota (`schemdraw` tai Graphviz), vai tehdäänkö `SKiDL`- / KiCad-netlist-työkalu?
4. **Lisätarkistukset (ERC):** Tuleeko 3.3V/5V-jänniteyhteensopivuuden, virtabudjetin, GPIO-ristiriitojen ja I2C-osoitetörmäysten lisäksi mieleen 1-2 kevyttä sähkötarkistusta?
5. **Projektin nimi:** Valitaan yhdessä nimi projektille ja Python-paketille (`src/<package>/`).

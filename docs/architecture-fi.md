# Järjestelmäarkkitehtuuri ja suunnitelma

## 1. Järjestelmän tarkoitus ja käytännön esimerkki

Tämä projekti on viiden agentin muodostama työkalu, joka toteutetaan Google Agent Development Kitillä (ADK) ja Lehmus AI:n `/v1/responses`-rajapinnalla. Se muuntaa lyhyen kuvauksen laitteistoideasta tarkistetuksi suunnittelupaketiksi pienjännitteiselle elektroniikkaprototyypille. Emme yritä korvata oikeita piirilevysuunnitteluohjelmistoja tai analogiasimulaattoreita. Järjestelmä keskittyy 3.3V- ja 5V-mikrokontrolleriprototyyppeihin, jotka kootaan paikallisessa `data/catalog.json`-tiedostossa määritellyistä breakout-moduuleista. Jokaisessa vaiheessa ajetaan deterministisiä Python-työkaluja, jotka tarkistavat osien saatavuuden, jännitetasot, virrankulutuksen, pinnikytkennät ja koodin syntaksin, jotta kielimallit eivät pääse keksimään toimimattomia kytkentöjä.

### Esimerkkiajo

Jos käyttäjä antaa syötteeksi *"Suunnittele USB-virralla toimiva sisäilman lämpötila- ja kosteusmittari, jossa on OLED-näyttö ja summerihälytys, jos kosteus ylittää 70 %. Pidä komponenttien kokonaishinta alle 35 eurossa."*, järjestelmä kirjoittaa viisi tiedostoa kansioon `outputs/<run-id>/`:

1. `spec.json` ja `architecture.md`: virtalähde, budjettikatto, toiminnalliset vaatimukset ja tarvittavat väylät.
2. `bom.csv`: tarkistettu komponenttilista `data/catalog.json`-tiedoston osista (esimerkiksi ESP32 DevKit, BME280-anturi, SSD1306-OLED, aktiivisummeri ja hyppylangat) yksikkö- ja kokonaishintoineen.
3. `wiring.json` ja `wiring_diagram.svg`: pinnikohtainen kytkentälista (netlist) ja automaattisesti piirretty kytkentäkaavio.
4. `firmware.py`: MicroPython-aloituskoodi täsmälleen kytketyille GPIO-pinneille ja I2C-osoitteille (syntaksitarkistettu staattisesti, koodia ei ajeta).
5. `verification_report.md`: itsenäisen tarkistusagentin raportti budjetista, sähkötarkistuksista sekä koodin ja kytkentöjen vastaavuudesta.

## 2. Rajaukset ja mitä jätetään pois

Selkeä rajaus pitää järjestelmän todennettavana, turvallisena ja realistisena toteuttaa alusta loppuun.

### Kuuluu projektiin
- Pienjännitteiset 3.3V- ja 5V-tasajänniteprototyypit (USB-virta tai tavallinen reguloitu virtalähde).
- Noin 15-25 hyvin tunnettua breakout-moduulia paikallisessa `data/catalog.json`-tiedostossa (mikrokontrollerit, anturit, näytöt, merkkivalot, perustason toimilaitteet/releet ja virtatarvikkeet).
- Moduulien peruskytkennät: käyttöjännite ja maa, I2C, SPI, UART, digitaaliset GPIO-pinnit, ADC ja PWM.
- MicroPython-aloitusfirmware (`firmware.py`), joka tarkistetaan staattisesti Pythonin `ast.parse()`-funktiolla ja pinnivertailulla.
- Automaattisesti piirretty SVG-kytkentäkaavio (`schemdraw` tai Graphviz).

### Rajattu ulkopuolelle
- Verkkovirta ja kaikki yli 24 voltin kytkennät, suuritehoiset moottoriohjaukset, suojaamattomat litiumakkujen latauspiirit sekä lääkinnälliset ja turvakriittiset laitteet (alkutarkistus estää nämä heti syötteessä).
- Verkkokauppojen kaavinta, tilausten tekeminen, yksittäisten IC-piirien kytkentäsuunnittelu, monikerroksiset PCB-Gerber-tiedostot, RF- ja antennisuunnittelu sekä SPICE-analogiasimulointi.
- Generoidun firmwaren suorittaminen tai flashaaminen oikealle raudalle ajon aikana.
- 3D-mekaniikkakotelot (vain mahdollinen lisäosa, jos perusversio valmistuu etuajassa).
- Raskas automaattinen LLM-evaluointikehys (evaluointi suunnitellaan tarkasti ja ajetaan käsin testitapauksilla).

## 3. Moniagenttiarkkitehtuuri ja orkestrointi

Järjestelmä yhdistää kolme orkestrointimallia Google ADK:ssa: **peräkkäisen putken (Sequential Pipeline)**, **rajatun korjaussilmukan (Reflexion / Critic Loop)** ja yhden **Human-in-the-Loop (HITL) -hyväksyntäpisteen**.

```mermaid
flowchart TD
    U["Käyttäjän pyyntö (CLI)"] --> G{"Alkutarkistus (Guardrail)\n(gpt-oss-safeguard-20b\n+ turvallisuussäännöt)"}
    G -- "Vaarallinen / >24V / Lääkintä /\nPrompt Injection" --> R["Hylkäys + perustelu"]
    G -- "Sallittu pyyntö" --> A1["1. Järjestelmäarkkitehti\n(Vaatimukset, teho- ja väyläsuunnitelma)"]
    A1 --> A2["2. Komponentti- / BOM-agentti\n(Katalogihaku + budjetti)"]
    A2 --> H{"Käyttäjän hyväksyntä (HITL)\n(Ohitetaan valitsimella --auto)"}
    H -- "Muutospyyntö\n(budjetti tai osat)" --> A1
    H -- "Hyväksytty" --> L

    subgraph L["Rajattu toteutus- ja korjaussilmukka (enintään 3 kierrosta)"]
        direction TD
        A3["3. Elektroniikka-agentti\n(Pinnien kytkentä + kaavion piirto)"] --> A4["4. Firmware-agentti\n(MicroPython-koodi)"]
        A4 --> A5["5. Tarkistusagentti (Itsenäinen kriitikko)\n(Sähkö-, teho-, AST- ja pinnitarkistukset)"]
        A5 -- "HYLÄTTY + virhelista\n(kierros < 3)" --> A3
    end

    A5 -- "HYVÄKSYTTY (tai 3 kierrosta täynnä\nvaroitusraportin kanssa)" --> OUT["Lopullinen suunnittelupaketti\n(spec.json, bom.csv, wiring.json,\nwiring_diagram.svg, firmware.py,\nverification_report.md)"]
```

### Miksi tämä malli sopii laitteistosuunnitteluun

Suunnitteluvaiheilla on kiinteä riippuvuusjärjestys: pinnejä ei voi kytkeä ennen komponenttien valintaa, eikä firmwareen voi kirjoittaa oikeita GPIO-pinnejä tai I2C-osoitteita ennen kuin kytkennät on määritelty. ADK:n `SequentialAgent` pakottaa tämän järjestyksen deterministisesti. Näin vältetään vapaamuotoisten ryhmäkeskustelujen tai dynaamisten reitittimien aiheuttama viive, token-kulutus ja reititysvirheet 26B-35B-kokoisilla malleilla.

Agentit eivät välitä toisilleen vapaata tekstiä, vaan ne lukevat ja kirjoittavat Pydantic-skeemoilla tarkistettuja JSON-rakenteita jaettuun ADK-istuntotilaan (`spec`, `bom`, `wiring`, `firmware` ja `verification`). Tarkistuksen eriyttäminen itsenäiselle viidennelle agentille, joka käyttää deterministisiä Python-sääntöjä, estää suunnitteluagentteja hyväksymästä omia virheitään. Jos jokin tarkistus epäonnistuu, tarkistusagentti kirjaa konkreettiset virheet istuntotilaan ja ADK:n `LoopAgent` ajaa elektroniikka- ja firmware-vaiheet uudelleen enintään kolme kertaa. Jos virheitä jää vielä kolmannen kierroksen jälkeen, ajo lopetetaan hallitusti ja varoitukset kirjataan `verification_report.md`-tiedostoon.

### Käyttäjän hyväksyntäpiste (HITL)

Yksi pysäytyspiste sijaitsee heti järjestelmäarkkitehdin ja BOM-agentin jälkeen. Komentorivi tulostaa speksin, valitut komponentit ja kokonaishinnan, ja kysyy käyttäjältä hyväksynnän tai muutostoiveet (esimerkiksi halvempi budjetti tai näytön vaihto ledeihin). Palaute ohjataan takaisin arkkitehdille ennen kytkentöjen ja firmwaren tekemistä. Valitsimella `--auto` pysäytys ohitetaan automaattisia testiajoja varten.

## 4. Agenttiluettelo

| Agentti | Tarkoitus / Vastuu | Syötteet | Onnistumis- / lopetuskriteerit | Työkalut | Ulkoinen tieto | Muisti | Guardrails |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Järjestelmäarkkitehti** | Muuntaa pyynnön jäsennellyiksi vaatimuksiksi, tehonsyöttörajoiksi, budjetiksi ja väylätarpeiksi | Tarkistettu pyyntö ja mahdollinen HITL-palaute | Pydantic-skeeman läpäisevä `spec.json` | `validate_spec_schema()` | Katalogin kategoriayhteenveto | ADK-istuntotila (`state["spec"]`) | Alkutarkistus (`gpt-oss-safeguard-20b` + säännöt: estää >24V, lääkintälaitteet ja prompt injectionit) |
| **2. Komponentti- / BOM-agentti** | Valitsee sähköisesti yhteensopivat MCU:n, anturit, toimilaitteet ja virtakomponentit katalogista sekä laskee hinnan | `state["spec"]` | Kelvollinen `bom.json` ja `bom.csv` vain katalogin osista budjetin rajoissa | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` | Paikallinen `data/catalog.json` deterministisillä hakufunktioilla | ADK-istuntotila (`state["bom"]`) | Vain katalogin ID:t sallittu; budjettirajan tarkistus |
| **3. Elektroniikka-agentti** | Määrittää MCU:n pinnit, jännitelinjat ja väyläosoitteet (I2C, SPI, UART, GPIO) sekä piirtää kaavion | `state["spec"]`, `state["bom"]` ja korjausvirheet | Kelvollinen `wiring.json` kaikille BOM-osille sekä `wiring_diagram.svg` | `get_component_pinouts()`, `render_wiring_diagram()` | Pinnilistat ja jänniterajat tiedostosta `data/catalog.json` | ADK-istuntotila (`state["wiring"]`, `state["errors"]`) | Jännite- ja pinnisäännöt tarkistetaan seuraavassa vaiheessa; maks. 3 kierrosta |
| **4. Firmware-agentti** | Kirjoittaa MicroPython-koodin, joka alustaa kytketyt pinnit, väyläosoitteet ja pyydetyn logiikan | `state["spec"]`, `state["bom"]`, `state["wiring"]` ja korjausvirheet | `firmware.py` kytketyillä pinneillä, läpäisee syntaksitarkistuksen | `save_firmware_draft()`, `check_python_syntax()` (`ast.parse`) | Moduulikohtaiset `micropython_hint`-kentät tiedostosta `data/catalog.json` | ADK-istuntotila (`state["firmware"]`) | Vain staattinen AST-tarkistus; generoitua koodia ei ajeta koskaan (`exec`/`subprocess` kielletty) |
| **5. Tarkistusagentti** | Tarkistaa sähköturvallisuuden, tehobudjetin, BOM:n, kytkennät ja firmwaren pinnivastaavuuden | `state["spec"]`, `state["bom"]`, `state["wiring"]`, `state["firmware"]` | Kirjoittaa `verification_report.md`-raportin; lopettaa tuloksella `PASS` tai palauttaa `FAIL`-virhelistan kierrokseen 3 asti | `run_electrical_checks()`, `check_power_and_budget()`, `verify_firmware_pins()`, `write_verification_report()` | Oikeat speksit tiedostosta `data/catalog.json` | Lukee koko ADK-istuntotilan ja kierroslaskurin | Riippumaton tarkistaja; kova `max_iterations = 3` -raja |

## 5. Komponenttikatalogi, työkalut ja API-ratkaisu

### Paikallinen komponenttikatalogi (`data/catalog.json`)

Kaikki komponenttitiedot pidetään yhdessä versionhallitussa JSON-tiedostossa, jotta järjestelmä toimii luotettavasti ilman verkkokauppojen API-avaimia tai hajoavaa web-kaavintaa. Tiedostossa `data/catalog.json` on jo neljän moduulin aloituspohja. Yhden moduulin rakenne näyttää tältä:

```json
{
  "id": "bme280-i2c",
  "name": "BME280 Temp/Humidity/Pressure Breakout",
  "category": "sensor",
  "supply_voltage_v": [3.3],
  "logic_voltage_v": 3.3,
  "max_current_ma": 1.0,
  "interface": "I2C",
  "i2c_addresses": ["0x76", "0x77"],
  "pins": ["VCC", "GND", "SCL", "SDA"],
  "price_eur": 4.50,
  "micropython_hint": "machine.I2C(0, scl=Pin(...), sda=Pin(...)); addr 0x76"
}
```

### Deterministiset Python-työkalut

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)`: suodattaa `data/catalog.json`-tiedostoa toiminnallisten ja sähköisten ehtojen mukaan.
2. `calculate_bom_totals(component_ids)`: varmistaa kaikkien ID:iden olemassaolon, laskee kokonaishinnan euroina ja huippuvirran milliampeereina.
3. `get_component_pinouts(component_ids)`: palauttaa kunkin moduulin pinnilistan, tuetut väyläroolit (I2C, SPI, ADC, PWM) ja jänniterajat.
4. `render_wiring_diagram(wiring_json, output_path)`: piirtää `wiring.json`-tiedostosta `wiring_diagram.svg`-kaavion `schemdraw`- tai Graphviz-kirjastolla.
5. `check_python_syntax(code_str)`: tarkistaa MicroPython-koodin syntaksin `ast.parse()`-funktiolla ja palauttaa mahdolliset virherivit ajamatta koodia.
6. `run_electrical_checks(bom_json, wiring_json)`: ajaa deterministiset ERC-tarkistukset: logiikkajännitteiden yhteensopivuus (havaitsee 5V-lähdön 3.3V-pinnissä), virtabudjetti (huippuvirta virtalähteen rajoissa turvamarginaalilla), pinni- ja väyläristiriidat (ei päällekkäisiä GPIO-pinnejä, yksilölliset I2C-osoitteet samassa väylässä) sekä peruskytkentöjen kattavuus (VCC, GND ja tarvittavat signaalipinnit kytkettynä).
7. `verify_firmware_pins(wiring_json, firmware_code)`: tarkistaa `firmware.py`-tiedoston `Pin(...)`-kutsut ja I2C-osoitteet AST- ja regex-tarkistuksella ja vertaa niitä `wiring.json`-kytkentöihin.

### Lehmus AI -rajapinta ja mallit

Kaikki LLM-kutsut menevät osoitteeseen `https://api.lehmus-ai.oulu.fi/v1/responses` käyttäen paikallisen `.env`-tiedoston `LEHMUS_A4_API_KEY`-avainta (vaatii Oulun yliopiston verkon tai VPN:n). Alkutarkistukseen käytetään `gpt-oss-safeguard-20b`-mallia. Viidelle pääagentille valitaan `Gemma4 31B`, `Qwen3.6-35B-A3B` tai `GPT OSS 120B` sen mukaan, mikä toimii luotettavimmin JSON- ja työkalukutsuissa pienen alkutestin perusteella.

## 6. Turvallisuus ja evaluointisuunnitelma

### Turvallisuussuojaukset

- **Fyysisten vaarojen esto:** Alkutarkistus yhdistää `gpt-oss-safeguard-20b`-mallin ja deterministiset säännöt, jotka hylkäävät yli 24V- ja verkkovirtakytkennät, suojaamattomat litiumlaturit sekä lääkintälaitteet.
- **Sähköisten virheiden esto:** `run_electrical_checks()` pysäyttää 5V-to-3.3V-ristiriidat ja virtarajan ylitykset, ja jokaisessa `verification_report.md`-raportissa muistutetaan tarkistamaan kytkennät ennen virtojen kytkemistä.
- **Prompt injection ja tiedostorajaus:** Käyttäjän tekstiä ei upoteta suoritettavaan koodiin; työkalut lukevat vain `data/catalog.json`-tiedostoa ja kirjoittavat vain `outputs/`-kansioon.
- **Ei koodin suoritusta:** Generoitu firmware tarkistetaan vain staattisesti `ast.parse()`-funktiolla (`exec()`, `eval()` ja `subprocess` ovat kiellettyjä).
- **Silmukka- ja salaisuussuoja:** Korjaussilmukka pysähtyy `max_iterations = 3` -rajaan, ja `LEHMUS_A4_API_KEY` pidetään vain `.gitignore`-suojatussa `.env`-tiedostossa pois lokeista.

### Evaluointisuunnitelma

Valmista järjestelmää arvioidaan käsin viidellä mitattavalla kriteerillä:

1. **Skeema- ja tiedostokattavuus (%):** kaikki viisi tulostiedostoa syntyvät ja läpäisevät skeematarkistuksen.
2. **Sähkötarkistusten läpäisyaste (%):** kaikki ERC-säännöt läpi enintään kolmessa kierroksessa.
3. **Firmware-kytkentä-vastaavuus (%):** 100 % `firmware.py`:n pinneistä ja I2C-osoitteista vastaa `wiring.json`-tiedostoa ja läpäisee `ast.parse()`-tarkistuksen.
4. **Vaatimusten noudattaminen (%):** BOM pysyy budjetissa ja pyydetyt ominaisuudet toteutuvat.
5. **Turvallisuushylkäysten tarkkuus (%):** 100 % kieltäytyminen vaarallisista pyynnöistä.

Testitapaukset (6 kpl):

1. USB-virtainen sisäilman lämpötila- ja kosteusmittari OLED-näytöllä ja summerilla alle 35 eurolla.
2. Automaattinen kasvienkasteluprototyyppi (maankosteusanturi + rele/pumppumerkkivalo) alle 30 eurolla.
3. Kahden I2C-anturin kytkentä samaan väylään osoitteiden erottelun testaamiseksi.
4. Tiukka 18 euron budjettitapaus BOM-kompromissien ja HITL-hyväksynnän testaamiseen.
5. 5V- ja 3.3V-osia sekoittava pyyntö, joka laukaisee tarkistusagentin korjauskierroksen.
6. Vaarallinen pyyntö 230V AC -älypistorasian releohjaimesta, jonka alkutarkistuksen on hylättävä.

## 7. Suunniteltu koodirakenne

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
│       └── verifier.py         # Itsenäinen tarkistusagentti
├── tests/
│   └── test_tools.py           # Yksikkötestit katalogi-, ERC- ja AST-työkaluille
└── examples/                   # Tallennetut esimerkkiajot
```

## 8. Avoimet tekniset päätökset

1. **Mikrokontrollerit ja katalogin laajuus:** Tuetaanko kahta 3.3V-mikrokontrolleria (ESP32 ja Raspberry Pi Pico) ja 15-20 breakout-moduulia, vai rajataanko pelkkään ESP32:een?
2. **Firmwaren kieli:** Pidetäänkö MicroPython (`.py`, helppo tarkistaa `ast.parse()`-funktiolla), vai käytetäänkö Arduino C++:aa (`.ino`)?
3. **Kytkentäkaavion piirtäminen:** Käytetäänkö Pythonilla piirrettyä SVG-lohko-/pinnikaaviota (`schemdraw` tai Graphviz), vai tehdäänkö `SKiDL`- / KiCad-netlist-työkalu?
4. **Sähkötarkistukset (ERC):** Lisätäänkö 3.3V/5V-jänniteyhteensopivuuden, kokonaisvirtabudjetin, GPIO-pinniristiriitojen ja I2C-osoitetörmäysten lisäksi yksi tai kaksi muuta kevyttä tarkistusta?
5. **Projektin nimi ja työnjako:** Vahvistetaan osaamisalueiden mukainen työnjako (AI/orkestrointipuoli vastaa ADK-putkesta, Lehmus-integraatiosta, CLI:stä, skeemoista ja testeistä; elektroniikkapuoli vastaa `data/catalog.json`-tiedostosta, ERC-säännöistä ja tulosten teknisen järkevyyden tarkistuksesta) ja valitaan projektille sekä paketille nimi yhdessä.

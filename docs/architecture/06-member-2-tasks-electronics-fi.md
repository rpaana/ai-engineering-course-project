# Jäsenen 2 tehtävät: Elektroniikka, komponenttikatalogi ja laitteistotarkistus

## Kokonaisvastuu

Jäsen 2 vastaa **HW Architect** -projektin elektroniikkapuolen teknisestä oikeellisuudesta ja tarkistuksesta ilman raskasta Python-ohjelmointia: [`data/catalog.json`](../../data/catalog.json) -tiedoston laajentamisesta ja datalehtien tarkistamisesta, ERC-reunatapausten ja virheellisten kytkentöjen JSON-testisyötteiden (`tests/fixtures/`) laatimisesta, generoitujen `wiring.kicad_sch`-kytkentäkaavioiden avaamisesta ja tarkistamisesta oikeassa KiCadissa, generoidun MicroPython-koodin teknisen järkevyyden arvioinnista sekä loppuraportin laitteisto- ja arviointiosuuksien kirjoittamisesta.

Jäsen 2 **ei** vastaa Google ADK -agenttiputken ohjelmoinnista, Lehmus `/v1/responses` -rajapinnasta, komentorivityökalusta eikä KiCad/SVG-tiedostoja generoivasta Python-koodista.

**Git-työnkulku:** Älä tee committeja äläkä pushaa suoraan `main`-haaraan. Hae ensin tuorein `main` (`git pull origin main`), luo tehtävälle oma kehityshaara (esimerkiksi `feat/m2-catalog-fixtures`), pushaa se `origin`-etärepositorioon ja avaa Pull Request `main`-haaraan, jotta Jäsen 1 voi katselmoida muutokset ja ajaa testit ennen yhdistämistä.

---

## Tehtävä M2-00: Jäädytettyjen sopimusten tarkistus ja hyväksyntä
- **Prioriteetti:** Kriittinen | **Riippuvuus:** `docs/architecture/`-dokumentit luotu
- **Tehtävät:** Lue [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) sekä [03-catalog-erc-and-tools.md](03-catalog-erc-and-tools.md) ja varmista, että mikrokontrolleri- ja moduuliskeemat, ERC-säännöt (20 % virtamarginaali, 3.3V/5V-logiikkatarkistukset, strapping-pinnit) sekä KiCad-pinnityypit ovat sähköteknisesti järkeviä.
- **Valmiuskriteerit (Definition of Done):**
  - [ ] `catalog.json`-tiedoston kenttien nimet ja yksiköt (`supply_voltage_v`, `logic_voltage_v`, `max_current_ma`, `price_eur`) tarkistettu
  - [ ] Mahdolliset lisätarkistukset ja reunatapaukset sovittu Jäsenen 1 kanssa

## Tehtävä M2-01: `data/catalog.json`-katalogin laajennus ja datalehtien tarkistus
- **Prioriteetti:** Kriittinen | **Riippuvuus:** `M2-00`
- **Tiedosto:** `data/catalog.json`
- **Tehtävät:**
  - Säilytä nykyiset ylätason avaimet (`schema_version`, `notes`) ja neljä aloitustunnusta (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`) muuttumattomina. Lisää `esp32-devkit-v1`-kohteeseen `strapping_pins` (`["GPIO0", "GPIO2", "GPIO12", "GPIO15"]`, säilytetään validissa pinnijoukossa), `adc` (ADC1-pinnit `GPIO32`-`GPIO35`; pidä pelkästään tulona toimivat `GPIO34`/`GPIO35` poissa yleisestä `gpio`-lähtölistasta) sekä `pwm`-pinnilistat.
  - Lisää noin 11-16 uutta datalehdistä tarkistettua moduulia dokumentin [03-catalog-erc-and-tools.md](03-catalog-erc-and-tools.md) luvun 3 mukaisesti:
    - `raspberry-pi-pico` (edullinen 3.3V RP2040-mikrokontrolleri tiukan budjetin testiajoihin)
    - Anturit (`bmp280-i2c`, `dht22-gpio`, `sht31-i2c`, `bh1750-light-i2c`, `capacitive-soil-moisture-v12`, `hc-sr04-ultrasonic-5v`, `pir-hc-sr501`)
    - Näytöt ja merkkivalot (`status-led-pack-3v3`, `lcd1602-i2c-5v`)
    - Toimilaitteet (`relay-module-5v-1ch`, `mosfet-switch-3v3-lowside`)
    - Tukimoduulit (`bss138-i2c-level-shifter-4ch`, `usb-5v-power-rail`)
  - Tarkista jokaisen osan `supply_voltage_v`, `logic_voltage_v` (`null` kaksijännitteiselle `level_shifter`- tai `power`-moduulille), `max_current_ma`, `pins`, valinnainen `required_pins` (releen kuormaliitännöille, käyttämättömille tasonmuuntimen kanaville ja passiivisille LED-moduuleille), `i2c_addresses`, `pin_directions` sekä realistinen eurohinta (EUR). Merkitse mahdolliset arvioidut arvot selkeästi, jotta ne voidaan dokumentoida raporttiin.
- **Hyväksymiskriteerit:** Kelvollinen JSON-tiedosto, jossa on 15-20 tarkistettua komponenttia ja joka kattaa kaikki 6 testitapausta (mukaan lukien 3.3V- ja 5V-logiikkamoduulit sekä tasonmuunnin).
- **Valmiuskriteerit:**
  - [ ] `data/catalog.json` on syntaksiltaan validi JSON-tiedosto
  - [ ] Alkuperäiset neljä ID-tunnusta säilytetty ennallaan
  - [ ] Kaikkien uusien osien jännitteet, huippuvirrat, pinnit ja I2C-osoitteet tarkistettu

## Tehtävä M2-02: Virheellisten kytkentöjen JSON-testisyötteiden laatiminen
- **Prioriteetti:** Korkea | **Riippuvuus:** `M2-00`
- **Tiedostot:** `tests/fixtures/fixture_01_valid_monitor.json` ... `fixture_05_gpio_conflict_and_unconnected.json`
- **Tehtävät:**
  - Laadi 5 tiivistä JSON-testipakettia jäädytetyn testikehysskeeman (`description`, `expected_passed`, `expected_error_codes`, `spec`, `bom`, `wiring`) mukaisesti ([01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md), luku 6.1), jotta Jäsenen 1 `pytest`-yksikkötestit voivat testata ERC-sääntöjä ilman kielimallikutsuja:
    1. Toimiva perusmittari (`expected_passed: true`)
    2. 5V- ja 3.3V-logiikkajänniteristiriita (`ERR_LOGIC_VOLTAGE_MISMATCH`)
    3. Jaetun I2C-väylän osoitetörmäys (`bme280-i2c` ja `bmp280-i2c` molemmat osoitteessa `0x76`, `ERR_I2C_ADDRESS_COLLISION`)
    4. Virtabudjetin ylitys yli 80 % rajan (`ERR_CURRENT_BUDGET_EXCEEDED`)
    5. GPIO-pinniristiriita + puuttuva GND-kytkentä (`ERR_GPIO_CONFLICT` + `ERR_UNCONNECTED_PIN`)
- **Valmiuskriteerit:**
  - [ ] Kaikki 5 JSON-testisyötettä noudattavat jäädytettyä skeemaa
  - [ ] Jäsen 1 vahvistaa, että `pytest` menee läpi kaikkia viittä syötettä vasten (`M1-04`)

## Tehtävä M2-03: Generoitujen `.kicad_sch`-kytkentöjen tarkistus KiCadissa
- **Prioriteetti:** Korkea | **Riippuvuus:** `M1-04`, `M1-06`
- **Tehtävät:**
  - Avaa testitapausten 1-5 tuottamat `outputs/<run-id>/wiring.kicad_sch`-kaaviot **KiCad Schematic Editorissa**.
  - Tarkista symbolit, pinninimet, verkkonimet (`global_label`) ja kaavion luettavuus; aja KiCadin oma Electrical Rules Checker (`Inspect -> Electrical Rules Checker` tai `kicad-cli sch erc`).
  - Raportoi mahdolliset syntaksivirheet, päällekkäiset symbolit, puuttuvat `no_connect`-merkinnät tai väärät ERC-hälytykset Jäsenelle 1 `kicad_export.py`-moduulin korjaamiseksi.
  - Ota siistit kuvakaappaukset KiCad-kaavioista loppuraporttia varten.
- **Valmiuskriteerit:**
  - [ ] Generoidut `.kicad_sch`-tiedostot avautuvat KiCadissa ilman jäsentelyvirheitä
  - [ ] KiCadin ERC-virheet ratkaistu (tai kirjattu ennen korjauskierrosta ilmeneviksi virheiksi)
  - [ ] Kuvakaappaukset tallennettu raporttia varten

## Tehtävä M2-04: MicroPython-koodien laitteistotason katselmointi
- **Prioriteetti:** Keskitaso | **Riippuvuus:** `M1-06`
- **Tehtävät:**
  - Tarkista testitapausten 1-5 tuottamat `firmware.py`-tiedostot elektroniikan näkökulmasta: oikeat `machine.Pin`-numerot, toimivat `I2C(0, scl=Pin(...), sda=Pin(...))`-alustukset ESP32:lle ja Raspberry Pi Picolle, releen ja summerin ohjauslogiikka (aktiivinen korkea/matala) sekä turvalliset alkutilat.
  - Ehdota tarvittaessa parannuksia `data/catalog.json`-tiedoston `micropython_hint`-kenttiin tai agenttien kehotteisiin.
- **Valmiuskriteerit:**
  - [ ] `firmware.py`-tulosteet käyty läpi testitapauksille 1-5
  - [ ] Havaitut pinninumero- tai logiikkapuutteet kirjattu ja korjattu

## Tehtävä M2-05: Kaikkien 6 testitapauksen ajaminen ja arviointi yhdessä
- **Prioriteetti:** Korkea | **Riippuvuus:** `M1-07`, `M2-01`
- **Tehtävät:**
  - Osallistu kaikkien 6 testitapauksen ajamiseen ja tulosten läpikäyntiin (perusanturimittari, kasvienkastelulaite, jaettu I2C-väylä, tiukka 18 € budjetti ja HITL-muokkaus, 5V/3.3V-jänniteristiriidan automaattinen korjaus, vaarallisen 230V AC -pyynnön esto).
  - Kirjaa sähkötekninen toimivuus, BOM-kompromissit ja korjaussilmukan onnistuminen raportin arviointiosiota varten.
- **Valmiuskriteerit:**
  - [ ] Kaikki 6 testitapausta arvioitu sähköteknisesti ja BOM:n osalta
  - [ ] Havainnot koottu raportin kohtaan 7

## Tehtävä M2-06: Loppuraportin, agenttitaulukon ja oman reflektion kirjoittaminen
- **Prioriteetti:** Kriittinen | **Riippuvuus:** `M2-05`
- **Tehtävät:**
  - Kirjoita `Final project report.docx`-raporttiin elektroniikan sovellusalueen kuvaus, järjestelmän rajaukset, sähköturvallisuuden perustelut, komponenttikatalogin kuvaus sekä laitteistoarvioinnin tulokset.
  - Tarkista elektroniikkatyökalujen ja ulkoisen tiedon kuvaukset `AI Engineering - Agents.pptx`-taulukosta.
  - Kirjoita projektin pohdintaosuus (Reflection) kokonaan itse ilman tekoälyä kurssin ohjeen mukaisesti.
- **Valmiuskriteerit:**
  - [ ] Laitteisto- ja arviointiosiot täydennetty `Final project report.docx`-tiedostoon
  - [ ] Pohdintaosuus valmis hyvissä ajoin ennen perjantain 18:00 palautusta

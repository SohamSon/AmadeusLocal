# Amadeus Cryptic Console Emulator

A cross-platform terminal-based **Amadeus GDS cryptic command emulator** built with Python (standard library core, zero mandatory dependencies), featuring **official Flightradar24 REST API v1 integration** and **full local persistence** in SQLite, JSON snapshots, and CSV/JSON exports.

> **Important Note on Flightradar24 Data:**
> Flightradar24 only publishes public flight-movement and aviation reference data (live positions, tracks, flight summaries, airports, airlines). Real PNR numbers, e-tickets, and passenger PII are private airline/GDS records and do **not** exist in Flightradar24. This emulator fetches/caches public flight data from the official Flightradar24 API v1 (when an API key is configured) and creates/stores all **PNRs, e-tickets, coupons, TSTs, customer records, profiles, queues, sales reports, and command logs** locally on your machine.

## Installation & Quick Start

Requires **Python 3.10+**.

### Option 1: Install as a CLI command (`amadeus`)

```bash
git clone https://github.com/SohamSon/AmadeusLocal.git
cd AmadeusLocal
pip install .
amadeus
```

For enhanced ANSI color support on Windows:

```bash
pip install ".[color]"
```

### Option 2: Run directly from source (no install needed)

```bash
git clone https://github.com/SohamSon/AmadeusLocal.git
cd AmadeusLocal
python amadeus.py
```

Optional CLI flags (works with both `amadeus` and `python amadeus.py`):
- `--theme amber` (`green` | `amber` | `connect` | `plain`)
- `-c "AN15JULDELDXB" -c "FQDDELDXB/AEK"`
- `-s workflow.txt`
- `--db ./my_amadeus.db`
- `--data-dir ./my_data`

## Flightradar24 API Setup (Optional)

The emulator works **100% offline out of the box** using 7,964 seeded global IATA airports across 233 countries/territories, 64 airlines, 28 aircraft types, 123 curated routes/schedules, dynamic route generation, fares, MCT rules, and Timatic stubs. (Extended airport dataset sourced from `mborsetti/airportsdata` under the MIT License, which includes data from `mwgg/Airports`; country names/regions from OurAirports `countries.csv`, Public Domain; ISO-4217 currencies from `datasets/country-codes`, ODC-PDDL.)

To pull data from the **official Flightradar24 API v1** (`https://fr24api.flightradar24.com/api`):

1. Copy `.env.example` to `.env`, or configure directly inside the console:
   ```text
   FR24 ENV sandbox
   FR24 KEY <your_official_fr24_api_key>
   FR24 STATUS
   FR24 SYNC DEL-DXB
   ```
   - `sandbox` uses a free Flightradar24 sandbox key (returns static schema-accurate test responses without consuming credits).
   - `live` uses a paid Flightradar24 API subscription key for live flights, summaries, tracks, airports, and airlines.
2. You can also import a local JSON dump matching the FR24 schema:
   ```text
   FR24 IMPORT path/to/fr24_response.json
   ```
3. All raw API responses, flight telemetry, track waypoints, airports, and airlines are persisted in SQLite (`fr24_raw_responses`, `fr24_flights`, `fr24_tracks`, `airports`, `airlines`) and automatically merged into `AN` availability and `DO` flight info.

## Complete End-to-End Booking Example

Chain entries with `;` just like Amadeus:

```text
AN15JULDELDXB/AEK
DO1
SS1Y1
NM1SHARMA/AARAV MR
AP DEL 9811001122
APE-AARAV@EXAMPLE.COM
SR VGML/P1/S1
SR DOCS YY HK1-P-IND-Z1234567-IND-15MAY90-M-14MAY30-SHARMA-AARAV
FFN EK-123456789/P1
TKOK
RF PAX
ER
FXP
FP CASH
FM 5
RF PAX
TTP/RT
TWD
ITR
TJQ
DB EXPORT JSON
```

## Command Families Supported

Type `HE` (or `HE <TOPIC>`) inside the terminal for full syntax help:

- **Availability / Schedules / Info:** `AN`, `AD`, `AA`, `SN`, `TN`, `AC`, `ACR`, `MN`, `MY`, `DO`, `SM`, `MD`, `MU`, `MT`, `MB`
- **PNR Creation & Elements:** `SS` (short & long sell), `SI ARNK`, `SO`, `NM` (ADT/CHD/INF), `AP`, `APM`, `APE`, `APF`, `TK`, `RF`, `SR` (incl. `DOCS`), `OS`, `FFN`, `ST/`, `RM`, `RC`, `RX`, `OP`, `FP`, `FM`, `FV`, `FE`, `FT`, `FHE`, `FHM`
- **PNR Lifecycle & History:** `ER`, `ET`, `IG`, `IR`, `RT` (`*A`, `/SURNAME`, `A/I/N/R/F/T/M/O/P/K`), `RL`, `RH`, `XE`, `XI`, `SB`, `RS`, `SP`, `RRN`, `RRI`, `RRP`, `NU`, `<line>/<text>`
- **Fares, Pricing & TST:** `FQD`, `FQN`, `FQP`, `FQR`, `FQS`, `FXX`, `FXP`, `FXB`, `FXR`, `FXA`, `FXL`, `FXU`, `TQT`, `TTE`
- **Ticketing & Reports:** `TTP` (`/RT`, `/P<n>`), `TWD` (`/TKT<13>`, `/L<n>`), `ITR`, `TWX`, `TRDC`, `TRF`, `TRFP`, `TJQ`, `TJD`
- **Queues:** `QT`, `QTQ`, `QS`, `QN`, `QD`, `QE`, `QI`, `QU`, `QX`, `QR`
- **Profiles:** `PL`, `PD`, `PC`, `PT`
- **Encoding / Decoding / Utilities:** `DAN`, `DAC`, `DNA`, `DNE`, `DC`, `DNS`, `DD`, `DM`, `DF`, `FQC`, `TI`/`TIM`, `GG`
- **Work Areas, Local Logins & GUI:** `JI`, `JO`, `JD`, `JB`, `JU`, `JM`, `JMA`–`JMF`, `JMB`, `AGENT LIST|CREATE|DELETE`, `GUI` (graphical browser for PNRs, E-Tickets, EMDs/TSMs, Refunds/Voids, Car Vouchers, Hotels/Cars, Sales Journal, Saved Files & Agents), `NET SYNC`, `THEME`, `CLS`, `EXIT`/`QUIT`
- **Hotels (17) & Car Rentals (15):** `HL`, `HA`, `HF`, `HFS`, `HP`, `RTSVCH`, `HS` (`/G`, `/DP`, `/SI`), `GGHTL`, `HEHTL`, `CL`, `CA`, `CAS`, `CR`, `RTSVCC`, `CPO`, `CS` (`/G`, `/SQ`), `CVP`, `GGCAR`
- **EMDs/TSMs & ATC Exchange/Refund:** `FXK`, `FXG`, `TTM`, `TQM`, `TMC`, `TMI`, `TMX`, `EGVD`, `EWD`, `TGAD`, `FXF`, `FXQ`, `FXE`, `FXO`, `FXI`, `TQR`, `TTP/ETRV`, `TTP/EXCH`, `TTP/J`, `TTP/TTM`, `TTP/ITR-EMLA`, `TRFU`, `TRFT`, `TRFIG`, `TRF/L/ATC`, `TWH`, `TTH`, `TJS`, `TJP`
- **FR24 & Local DB:** `FR24 STATUS|KEY|ENV|USAGE|LIVE|SUMMARY|TRACK|AIRPORT|AIRLINE|SYNC|IMPORT`, `DB STATUS|PATH|LIST|SHOW|EXPORT|BACKUP`

Launch the graphical local records viewer anytime with `python amadeus.py --gui` (or type `GUI` inside the console). Optional live FX rates refresh via `NET SYNC` (`AMADEUS_LIVE_NETWORK=1` enables auto-sync on `FQC`) and optional SMTP email delivery for `TTP/ITR-EMLA` uses `AMADEUS_SMTP_*` variables (always archiving a local `.eml` receipt under `data/emails/`).

## Local Storage Layout

By default, data is saved to:
- `./data/` when running from a source checkout
- Your OS user data directory when installed via `pip install .`:
  - **Windows:** `%LOCALAPPDATA%\amadeus-local-console\data\`
  - **macOS:** `~/Library/Application Support/amadeus-local-console/data/`
  - **Linux:** `~/.local/share/amadeus-local-console/data/` (or `$XDG_DATA_HOME/amadeus-local-console/data/`)

Override anytime with `--data-dir`, `--db`, `AMADEUS_DATA_DIR`, or `AMADEUS_DB_PATH`. Run `DB PATH` inside the console to see the active directories.

| Path | Contents |
|---|---|
| `amadeus.db` | SQLite WAL database with 24 tables (PNRs, passengers, segments, elements, history, customers, profiles, TSTs, tickets, coupons, refunds, sales journal, queues, schedules, inventory, fares, airports, airlines, aircraft, FR24 flights/tracks/raw JSON, command log) |
| `pnrs/<LOCATOR>.json` | Automatic full JSON snapshot written whenever a PNR is saved or ticketed |
| `tickets/<TICKET>.json` | Automatic full JSON snapshot written whenever an e-ticket is issued or voided |
| `exports/export_<timestamp>/` | Full dump created by `DB EXPORT JSON` or `DB EXPORT CSV` |
| `backups/amadeus_backup_<timestamp>.db` | Point-in-time SQLite backup created by `DB BACKUP` |

## Running Tests

```bash
python -m unittest discover -s tests -v
```

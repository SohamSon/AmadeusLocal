"""Core Amadeus cryptic command engine with Work Areas A-F, full PNR/TST/Ticketing lifecycle, Queues, Profiles, FR24, and local DB."""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .config import Config, mask_secret, save_env_values
from .db import LocalDB, utc_now_iso
from .formatter import Formatter
from .fr24_client import FR24Client, FR24Error
from .parser import (
    DAY_ABBR,
    expand_number_list,
    format_duration,
    format_gds_date,
    mask_card_number,
    parse_availability,
    parse_gds_date,
    parse_nm,
    parse_refs,
    parse_sr_docs,
    parse_ss_long,
    parse_ss_short,
    split_chained_commands,
    today_ref,
)
from .pricing import convert_amount, lookup_fares, make_tst_record, price_itinerary
from .seed_data import ensure_dynamic_route, haversine_km

LOCATOR_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _gen_locator(db: LocalDB) -> str:
    for _ in range(50):
        loc = "".join(random.choice(LOCATOR_CHARS) for _ in range(6))
        if not db.conn.execute("SELECT 1 FROM pnrs WHERE record_locator=?", (loc,)).fetchone():
            return loc
    return "".join(random.choice(LOCATOR_CHARS) for _ in range(6))


def _gen_airline_locator() -> str:
    return "".join(random.choice(LOCATOR_CHARS) for _ in range(6))


def _gen_ticket_number(db: LocalDB, prefix: str) -> str:
    pfx = prefix.zfill(3)[:3]
    row = db.conn.execute(
        "SELECT MAX(ticket_number) AS m FROM tickets WHERE airline_prefix=?", (pfx,)
    ).fetchone()
    if row and row["m"] and str(row["m"]).isdigit():
        nxt = int(str(row["m"])[3:]) + 1
    else:
        nxt = 2400000001
    return f"{pfx}{nxt:010d}"


def _empty_pnr() -> dict[str, Any]:
    return {
        "locator": "",
        "status": "DRAFT",
        "parent_locator": "",
        "received_from": "",
        "ticketing_status": "UNTICKETED",
        "passengers": [],
        "segments": [],
        "elements": [],
        "tsts": [],
        "tickets": [],
        "dirty": False,
        "pending_history": [],
        "created_at": "",
        "updated_at": "",
        "office_id": "",
        "agent_sine": "",
    }


@dataclass
class WorkArea:
    name: str
    signed_in: bool = True
    pnr: dict[str, Any] = field(default_factory=_empty_pnr)
    last_avail_params: dict[str, Any] | None = None
    last_avail_rows: dict[int, dict[str, Any]] = field(default_factory=dict)
    last_fqd: list[dict[str, Any]] = field(default_factory=list)
    last_lines: list[str] = field(default_factory=list)
    page_offset: int = 0
    active_queue: tuple[int, int] | None = None
    queue_items: list[dict[str, Any]] = field(default_factory=list)
    queue_idx: int = 0
    last_ticket: str = ""
    last_refund_calc: dict[str, Any] | None = None

    def clear_pnr(self) -> None:
        self.pnr = _empty_pnr()

    def queue_tag(self) -> str:
        if self.active_queue is None:
            return ""
        q, c = self.active_queue
        return f"Q{q}C{c}"


HELP_TOPICS: dict[str, str] = {
    "MAIN": """** AMADEUS CRYPTIC COMMAND HELP
  HE AVAIL   Availability, Schedules, Timetable, Flight Info, Seat Map
  HE PNR     Sell Seats, Names, Contacts, SSR, OSI, Remarks, Save, Split
  HE FARE    Fare Display (FQD), FQP, Pricing (FXP/FXB/FXR/FXX), TST
  HE TKT     Ticketing (TTP), E-Ticket (TWD), Void (TRDC/TWX), Refund (TRF)
  HE QUEUE   Queues (QT/QS/QN/QD/QE/QI/QU/QX)
  HE PROF    Customer Profiles (PL/PD/PC/PM/PT)
  HE REF     Encode/Decode (DAN/DAC/DNA/DNE/DC/DNS), MCT (DM), DD, DF, FQC, TI
  HE FR24    Live Flightradar24 API Integration & JSON Import
  HE DB      Local Database Inspection, Export (JSON/CSV), Backup
  HE AREA    Work Areas (JI/JO/JD/JMA-JMF/JMB), Paging (MD/MU/MT/MB), THEME

  Chain commands with ';' e.g.:
    NM1SHARMA/AARAV MR;AP DEL 9811001122;TKOK;RF PAX;ER""",
    "AVAIL": """** AVAILABILITY, SCHEDULES & FLIGHT INFO
  AN15JULDELDXB             Neutral availability (AD=Dep, AA=Arr, SN=Sched, TN=Time)
  AN15JULDELDXB/AEK         Filter by carrier(s) e.g. /AEK,AI
  AN15JULDELDXB/CY          Filter by cabin (F/C/W/Y) or /FN (non-stop)
  AN15JULDELDXB*20JUL       Round-trip availability (return lines 11+)
  AC20JUL / ACR25JUL        Change departure / return date
  AC/AEK / AC/ALL           Change carrier filter
  MN / MY                   Move Next day / Move Yesterday
  DO1 / DO EK511/15JUL      Flight operation details (merges FR24 telemetry)
  SM1 / SM EK511/Y/15JUL    Seat map for segment or flight
  MD / MU / MT / MB         Page Down / Up / Top / Bottom""",
    "PNR": """** PNR CREATION, RETRIEVAL & MODIFICATION
  SS1Y1 / SS2J1*11          Sell from availability (line 1, optional return line)
  SS EK511 Y 15JULDELDXB 1  Long sell segment directly
  SI ARNK / SO EK Y DELDXB  Surface (ARNK) / Open segment
  NM1SHARMA/AARAV MR        Add passenger name (supports CHD/DOB and INF/NAME/DOB)
  AP DEL 9811001122         Agency/home phone (APM=mobile, APE=email, APF=fax)
  TKOK / TKTL10JUL/1800     Ticketing arrangement / time limit
  RF PAX                    Received From (mandatory before ER/ET)
  SR VGML / SR WCHR /P1/S1  Special Service Request (meal, wheelchair, etc.)
  SR DOCS YY HK1-P-IND-Z123456-IND-15MAY90-M-14MAY30-SHARMA-AARAV
  OS EK VIP PAX             Other Service Information
  FFN EK-123456789          Frequent flyer number
  ST/12A/P1/S1              Assign seat
  RM/RC/RX <text>           General / Confidential / Corporate remark
  OP10JUL/CHECK VISA        Option reminder
  FP CASH / FP CCVI4111...  Form of payment (FP INV, FP CASH)
  FM 5 / FV EK / FE <text>  Commission / Validating carrier / Endorsement
  FT <tourcode>             Tour code
  ER / ET / IG / IR         End & Retrieve / End / Ignore / Ignore & Retrieve
  RT <LOC> / RT/SURNAME     Retrieve PNR (*A=full, RTA/I/N/R/F/T/M/O/P/K)
  RH / RHA / RHN / RHS      Retrieve PNR audit history
  XE3 / XE3-5 / XI          Cancel element(s) / Cancel entire itinerary
  SBJ / SBJ2 / SB20JUL2     Rebook class / segment date
  RS                        Re-sort itinerary chronologically
  SP2 / SP1,3               Split passenger(s) to a new PNR
  RRN / RRI / RRP           Clone full PNR / Itinerary / Passengers
  NU 1/1NEW/NAME MR         Update passenger name | <line>/<text> modify element""",
    "FARE": """** FARES, PRICING & TST
  FQDDELDXB / FQDDELDXB/AEK Fare display (adds FQN line numbers)
  FQN1                      View fare rules/notes for FQD line 1
  FQPDELDXBDEL/AEK          Informative point-to-point pricing
  FQP DEL-EK-DXB-EK-LHR     Multi-sector informative pricing
  FXX                       Informative PNR price (no TST saved)
  FXP                       Price PNR and store TST
  FXB                       Best Buy lowest available fare & rebook + store TST
  FXR                       Best Buy lowest available fare & rebook (no TST)
  FXA / FXL / FXU           List lower fares / Lowest fare / Select fare
  TQT / TQT/T1              Display TST(s)
  TTE / TTE/T1 / TTE/ALL    Delete TST(s)""",
    "TKT": """** TICKETING, VOIDS, REFUNDS & SALES REPORTS
  TTP / TTP/RT / TTP/ET     Issue e-ticket(s) from active TST (requires FP & RF)
  TTP/T1 / TTP/P1           Issue for specific TST or passenger
  TWD / TWD/TKT176... / L<n> Display e-ticket & coupon status
  ITR                       Passenger itinerary receipt
  TWX / TRDC / TRDC/TKT...  Void/cancel same-day e-ticket
  TRF / TRF/TKT... / TRFP   Display refund calculation / Confirm refund (TRFP)
  TJQ / TJD                 Sales journal query / Daily sales summary""",
    "QUEUE": """** QUEUE MANAGEMENT
  QT / QTQ                  Queue count summary (QTQ = active only)
  QS8C0 / QS50              Start/open queue (e.g. Q8 cat 0)
  QN / QD / QI / QU / QX    Next / Delay / Ignore / Redisplay / Exit & remove
  QE8 / QE30C0              Place active PNR onto queue""",
    "PROF": """** CUSTOMER PROFILES
  PL                        List all saved customer/company profiles
  PD P0001 / PD/SHARMA      Display profile by ID or surname search
  PC                        Create profile from active PNR passenger 1
  PC NAME/EMAIL/PHONE       Quick-create profile manually
  PT P0001                  Transfer profile elements into active PNR""",
    "REF": """** ENCODING / DECODING & UTILITIES
  DAN MUMBAI / DAC BOM      Encode / Decode city or airport
  DNA EK / DNA EMIRATES     Decode / Encode airline
  DNE 77W / DNE BOEING      Decode / Encode aircraft equipment
  DC IN / DC INDIA          Decode / Encode country
  DNS CA / DNS CALIFORNIA   Decode / Encode US state
  DD / DD LON / DD LON1200/JFK  Current date/time & zone conversion
  DM DXB / DM DXB/EK-EK     Minimum Connecting Time (MCT)
  DF 1250+340*2             Calculator
  FQC 100USD/INR            Currency conversion
  TI AE / TIM GB            Passport/visa reference (simulated Timatic)
  GG PCA / GG AIR EK        Information pages""",
    "FR24": """** FLIGHTRADAR24 OFFICIAL API v1 INTEGRATION
  NOTE: FR24 supplies public flight/route/airport/airline data only.
        Real PNR/ticket/customer records are private; this app creates & stores them locally.
  FR24 STATUS               Show API key status, env (sandbox/live), and cached counts
  FR24 KEY <token>          Save your official FR24 API key to local .env
  FR24 ENV <sandbox|live>   Switch between sandbox (free test) and live API mode
  FR24 USAGE                Query API credit usage
  FR24 LIVE [DEL-DXB|bounds] Fetch live flight positions & cache into SQLite
  FR24 SUMMARY <DEL-DXB|EK511> Fetch flight summary history & merge into schedules
  FR24 TRACK <fr24_id>      Fetch flight track waypoints & store locally
  FR24 AIRPORT <IATA>       Fetch & cache airport metadata from FR24
  FR24 AIRLINE <IATA|ICAO>  Fetch & cache airline metadata from FR24
  FR24 SYNC <ORIG><DEST>    Sync live + summary flights for a city pair into AN
  FR24 IMPORT <file.json>   Import a local FR24 JSON file into SQLite""",
    "DB": """** LOCAL PERSISTENCE & EXPORTS
  DB STATUS                 Show DB path, file size, and row counts for all tables
  DB PATH                   Print exact local storage directories
  DB LIST <table> [limit]   List rows (pnrs, tickets, customers, profiles, fr24_flights, etc.)
  DB SHOW <locator>         Full raw JSON view of a stored PNR
  DB EXPORT [JSON|CSV]      Export ALL local tables to configured exports dir
  DB BACKUP                 Create a timestamped SQLite backup in backups dir""",
    "AREA": """** WORK AREAS, SESSIONS & DISPLAY
  JI 0001AA/SU              Sign in with agent sine & duty code
  JO / JD / JB              Sign out / Display work areas / Display office profile
  JMA .. JMF / JMB          Jump to work area A-F / Cycle next work area
  THEME <green|amber|connect|plain>  Change terminal color theme
  CLS / CLEAR               Clear screen
  EXIT / QUIT               Exit emulator""",
}


class AmadeusEngine:
    def __init__(self, config: Config, db: LocalDB, formatter: Formatter):
        self.config = config
        self.db = db
        self.fmt = formatter
        self.fr24 = FR24Client(config, db)
        self.areas: dict[str, WorkArea] = {name: WorkArea(name=name) for name in "ABCDEF"}
        self.current_area_name = "A"
        self.should_exit = False
        self.clear_screen = False

    @property
    def area(self) -> WorkArea:
        return self.areas[self.current_area_name]

    def prompt(self) -> str:
        return self.fmt.prompt_str(
            self.area.name,
            self.area.pnr.get("locator", ""),
            self.area.queue_tag(),
        )

    def execute_line(self, raw_input: str) -> tuple[str, bool]:
        raw = raw_input.strip()
        if not raw:
            return "", True

        parts = split_chained_commands(raw)
        if not parts:
            return "", True

        outputs: list[str] = []
        all_ok = True
        for cmd in parts:
            out, ok = self._execute_single(cmd)
            self.db.log_command(
                self.current_area_name,
                self.config.agent_sine,
                self.config.office_id,
                cmd,
                out,
                ok,
            )
            if out:
                outputs.append(out)
            if not ok:
                all_ok = False
                if len(parts) > 1:
                    outputs.append(f"** STOPPED CHAIN AT: {cmd}")
                    break
            if self.should_exit:
                break
        return "\n".join(outputs), all_ok

    def _set_paged(self, lines: list[str]) -> str:
        self.area.last_lines = lines
        self.area.page_offset = 0
        text, off, _ = self.fmt.paginate(lines, 0)
        self.area.page_offset = off
        return text

    def _execute_single(self, raw: str) -> tuple[str, bool]:
        cmd = raw.strip()
        up = cmd.upper()

        # Global session / utility
        if up in {"EXIT", "QUIT", "BYE"}:
            self.should_exit = True
            return "END OF SESSION - ALL LOCAL DATA SAVED.", True
        if up in {"CLS", "CLEAR"}:
            self.clear_screen = True
            return "", True
        if up.startswith("THEME"):
            parts = up.split()
            if len(parts) < 2:
                return f"CURRENT THEME: {self.fmt.theme.upper()} (OPTIONS: GREEN, AMBER, CONNECT, PLAIN)", True
            if self.fmt.set_theme(parts[1]):
                save_env_values({"AMADEUS_THEME": parts[1].lower()}, self.config.env_path)
                return f"THEME SET TO {parts[1].upper()}", True
            return "INVALID THEME - USE GREEN, AMBER, CONNECT, OR PLAIN", False

        # Help
        if up == "HE" or up == "HELP" or up.startswith("HE ") or up.startswith("HELP "):
            return self._cmd_help(up), True

        # Paging
        if up in {"MD", "MU", "MT", "MB"}:
            return self._cmd_paging(up)

        # Work areas & session
        if up in {"JD", "JB", "JO", "JMB", "JM"} or re.fullmatch(r"JM[A-F]", up) or up.startswith("JI") or up.startswith("JU"):
            return self._cmd_session(up)

        # Custom FR24 & DB extensions
        if up == "FR24" or up.startswith("FR24 "):
            return self._cmd_fr24(cmd)
        if up == "DB" or up.startswith("DB "):
            return self._cmd_db(cmd)

        # Information pages
        if up.startswith("GG"):
            return self._cmd_gg(up)

        # Encoding / decoding / reference
        if re.match(r"^(DAN|DAC|DNA|DNE|DC|DNS|DD|DM|DF|FQC|TIM|TI)\b", up) or re.match(r"^(DAN|DAC|DNA|DNE|DC|DNS|DM)[A-Z0-9]", up):
            return self._cmd_reference(cmd, up)

        # Availability / schedules / timetable / change
        if re.match(r"^(AN|AD|AA|SN|TN)\s*[A-Z0-9]", up) and not up.startswith("AN "):
            return self._cmd_availability(up)
        if re.match(r"^(AN|AD|AA|SN|TN)\s+", up):
            return self._cmd_availability(up)
        if up in {"MN", "MY"} or up.startswith("ACR") or re.match(r"^AC(\d|/)", up):
            return self._cmd_avail_change(up)

        # Flight operation info & seat map
        if re.match(r"^DO\b|^DO\d+", up):
            return self._cmd_do(up)
        if re.match(r"^SM\b|^SM\d+", up):
            return self._cmd_sm(up)

        # Queues
        if up in {"QT", "QTQ", "QN", "QD", "QI", "QU", "QX"} or re.match(r"^(QS|QE|QR)\s*\d", up):
            return self._cmd_queue(up)

        # Profiles
        if up in {"PL", "PC"} or up.startswith("PD") or up.startswith("PC ") or up.startswith("PT ") or up.startswith("PM"):
            return self._cmd_profile(cmd, up)

        # PNR Save / Ignore / Retrieve / History / Cancel / Clone / Split / Modify
        if up in {"ER", "ET", "IG", "IR"}:
            return self._cmd_transaction(up)
        if up == "RL":
            return self._cmd_rl()
        if up.startswith("RT"):
            return self._cmd_retrieve(up)
        if up.startswith("RH"):
            return self._cmd_history(up)
        if up == "XI":
            return self._cmd_xi()
        if re.match(r"^XE\s*[\d,\-]+$", up):
            return self._cmd_xe(up)
        if up == "RS":
            return self._cmd_rs()
        if re.match(r"^SP\s*[\d,]+$", up):
            return self._cmd_sp(up)
        if up in {"RRN", "RRI", "RRP"}:
            return self._cmd_clone(up)
        if re.match(r"^SB[A-Z0-9]", up):
            return self._cmd_sb(up)
        if re.match(r"^NU\s*\d+/", up) or re.match(r"^\d+/\d+[A-Z]", up):
            return self._cmd_name_update(cmd)

        # Fares / Pricing / TST
        if re.match(r"^(FQD|FQP|FQR|FQS|FQN)\b|^(FQD|FQP|FQR|FQS|FQN)[A-Z0-9]", up):
            return self._cmd_fares(up)
        if re.match(r"^(FXP|FXX|FXB|FXR|FXA|FXU|FXL|FXY)\b", up):
            return self._cmd_price(up)
        if up.startswith("TQT") or up.startswith("TTE"):
            return self._cmd_tst(up)

        # Ticketing / Refund / Void / Reports
        if up.startswith("TTP"):
            return self._cmd_ttp(up)
        if up.startswith("TWD"):
            return self._cmd_twd(up)
        if up == "ITR":
            return self._cmd_itr()
        if up.startswith("TWX") or up.startswith("TRDC"):
            return self._cmd_void(up)
        if up.startswith("TRF"):
            return self._cmd_refund(up)
        if up.startswith("TJQ") or up.startswith("TJD") or up.startswith("TJI"):
            return self._cmd_sales_report(up)

        # PNR Building Elements
        if up.startswith("SS"):
            return self._cmd_sell(up)
        if up in {"SI ARNK", "SIARNK"}:
            return self._cmd_si_arnk()
        if up.startswith("SO ") or re.match(r"^SO[A-Z0-9]{2}", up):
            return self._cmd_so(up)
        if up.startswith("NM"):
            return self._cmd_nm(cmd)
        if re.match(r"^(APM|APE|APF|AP)\b|^(APM|APE|APF|AP)\-", up):
            return self._cmd_ap(cmd, up)
        if up.startswith("TK"):
            return self._cmd_tk(up)
        if up.startswith("RF"):
            return self._cmd_rf(cmd)
        if re.match(r"^(RM|RC|RX)\b", up):
            return self._cmd_remark(cmd, up)
        if up.startswith("OP"):
            return self._cmd_op(cmd, up)
        if up.startswith("SR"):
            return self._cmd_sr(cmd, up)
        if up.startswith("OS"):
            return self._cmd_os(cmd, up)
        if up.startswith("FFN"):
            return self._cmd_ffn(cmd, up)
        if up.startswith("ST/"):
            return self._cmd_st(up)
        if re.match(r"^(FHE|FHM|FP|FM|FV|FE|FT)(?:\s|$|[A-Z0-9*\-/.])", up):
            return self._cmd_ticket_elem(cmd, up)

        # Element modification e.g. 5/NEW TEXT
        mod_m = re.fullmatch(r"(\d+)/(.+)", cmd)
        if mod_m:
            return self._cmd_modify_element(int(mod_m.group(1)), mod_m.group(2).strip())

        return f"CHECK ENTRY - UNRECOGNIZED COMMAND: {up}  (TYPE HE FOR HELP)", False

    # ------------------------------------------------------------------
    # Help / Paging / Session / GG
    # ------------------------------------------------------------------

    def _cmd_help(self, up: str) -> str:
        toks = up.split()
        if len(toks) == 1:
            return HELP_TOPICS["MAIN"]
        topic = toks[1]
        if topic in HELP_TOPICS:
            return HELP_TOPICS[topic]
        alias = {
            "AN": "AVAIL", "AD": "AVAIL", "AA": "AVAIL", "SN": "AVAIL", "TN": "AVAIL", "DO": "AVAIL", "SM": "AVAIL",
            "SS": "PNR", "NM": "PNR", "AP": "PNR", "TK": "PNR", "RF": "PNR", "ER": "PNR", "RT": "PNR", "SR": "PNR", "SP": "PNR",
            "FQD": "FARE", "FQP": "FARE", "FQN": "FARE", "FXP": "FARE", "FXB": "FARE", "FXR": "FARE", "FXX": "FARE", "TQT": "FARE",
            "TTP": "TKT", "TWD": "TKT", "TRF": "TKT", "TRDC": "TKT", "TWX": "TKT", "TJQ": "TKT",
            "QT": "QUEUE", "QS": "QUEUE", "QE": "QUEUE", "QN": "QUEUE", "QD": "QUEUE",
            "PD": "PROF", "PC": "PROF", "PT": "PROF", "PL": "PROF",
            "DAN": "REF", "DAC": "REF", "DNA": "REF", "DNE": "REF", "DC": "REF", "DM": "REF", "DD": "REF", "FQC": "REF", "TI": "REF",
            "JI": "AREA", "JM": "AREA", "MD": "AREA",
        }.get(topic, "MAIN")
        return HELP_TOPICS[alias]

    def _cmd_paging(self, up: str) -> tuple[str, bool]:
        lines = self.area.last_lines
        if not lines:
            return "NO PREVIOUS DISPLAY TO PAGE", False
        step = self.fmt.page_size
        if up == "MD":
            new_off = self.area.page_offset + step
        elif up == "MU":
            new_off = self.area.page_offset - step
        elif up == "MT":
            new_off = 0
        else:
            new_off = max(0, len(lines) - step)
        text, clamped, _ = self.fmt.paginate(lines, new_off)
        self.area.page_offset = clamped
        return text, True

    def _cmd_session(self, up: str) -> tuple[str, bool]:
        if up == "JD":
            rows = ["WORK AREA STATUS:"]
            for name in "ABCDEF":
                wa = self.areas[name]
                mark = "*" if name == self.current_area_name else " "
                st = f"PNR {wa.pnr['locator']}" if wa.pnr.get("locator") else ("DRAFT PNR" if wa.pnr["segments"] or wa.pnr["passengers"] else "EMPTY")
                if wa.active_queue:
                    st += f" [{wa.queue_tag()}]"
                rows.append(f" {mark} {name}  {self.config.office_id}  {self.config.agent_sine}/{self.config.agent_duty}  {st}")
            return "\n".join(rows), True
        if up == "JB":
            return (
                f"OFFICE ID : {self.config.office_id}\n"
                f"HOME CITY : {self.config.home_city}\n"
                f"CURRENCY  : {self.config.currency}\n"
                f"AGENT SIGN: {self.config.agent_sine}/{self.config.agent_duty}\n"
                f"FR24 MODE : {self.fr24.status_summary()}\n"
                f"LOCAL DB  : {self.config.db_path}"
            ), True
        if up == "JO":
            self.area.signed_in = False
            self.area.clear_pnr()
            return f"SIGNED OUT OF AREA {self.current_area_name}", True
        if up.startswith("JI"):
            m = re.match(r"^JI\s*([A-Z0-9]{4,6})(?:/([A-Z]{2}))?", up)
            if m:
                self.config.agent_sine = m.group(1)
                if m.group(2):
                    self.config.agent_duty = m.group(2)
            self.area.signed_in = True
            return f"SIGNED IN - AREA {self.current_area_name} - {self.config.office_id} {self.config.agent_sine}/{self.config.agent_duty}", True
        if up == "JMB" or up == "JM":
            order = "ABCDEF"
            idx = (order.index(self.current_area_name) + 1) % len(order)
            self.current_area_name = order[idx]
            return f"SWITCHED TO AREA {self.current_area_name}", True
        if re.fullmatch(r"JM[A-F]", up):
            self.current_area_name = up[2]
            return f"SWITCHED TO AREA {self.current_area_name}", True
        if up.startswith("JU"):
            return f"DUTY CODE {self.config.agent_duty} ACTIVE IN AREA {self.current_area_name}", True
        return "CHECK ENTRY", False

    def _cmd_gg(self, up: str) -> tuple[str, bool]:
        if up.startswith("GGAIR"):
            code = up[5:].strip()
            al = self.db.get_airline(code) if code else None
            if al:
                return (
                    f"** GGAIR {al['iata']} - {al['name']}\n"
                    f"  ICAO: {al['icao']}  PREFIX: {al['prefix']}  ALLIANCE: {al['alliance'] or 'NONE'}\n"
                    f"  CALLSIGN: {al['callsign']}  COUNTRY: {al['country']}"
                ), True
            return "SPECIFY AIRLINE CODE E.G. GGAIR EK", False
        return (
            f"** AMADEUS LOCAL EMULATOR INFO (GGPCA)\n"
            f"  OFFICE: {self.config.office_id}  CURRENCY: {self.config.currency}\n"
            f"  AIRPORTS: {self.db.conn.execute('SELECT COUNT(*) FROM airports').fetchone()[0]}  "
            f"AIRLINES: {self.db.conn.execute('SELECT COUNT(*) FROM airlines').fetchone()[0]}\n"
            f"  FR24: {self.fr24.status_summary()}\n"
            f"  LOCAL DB: {self.config.db_path}"
        ), True

    # ------------------------------------------------------------------
    # Reference / Encoding / Decoding / MCT / Currency / Timatic
    # ------------------------------------------------------------------

    def _cmd_reference(self, raw: str, up: str) -> tuple[str, bool]:
        if up.startswith("DAN"):
            q = up[3:].strip()
            if not q:
                return "SPECIFY CITY OR AIRPORT NAME E.G. DAN MUMBAI", False
            hits = self.db.search_airports(q)
            if not hits:
                return f"NO AIRPORT FOUND FOR '{q}'", False
            lines = [f"A   {h['iata']}  {h['city'].upper():<16} {h['country_code']}  {h['name'].upper():<32} [{h['source']}]" for h in hits]
            return self._set_paged([f"** ENCODE RESULT FOR {q}:"] + lines), True

        if up.startswith("DAC"):
            q = up[3:].strip()
            if not q:
                return "SPECIFY AIRPORT CODE E.G. DAC BOM", False
            ap = self.db.get_airport(q)
            if not ap and self.fr24.configured and len(q) in (3, 4):
                try:
                    self.fr24.fetch_airport(q)
                    ap = self.db.get_airport(q)
                except FR24Error:
                    pass
            if not ap:
                return f"AIRPORT CODE NOT FOUND: {q}", False
            title = f"{ap['city'].upper()} - {ap['name'].upper()}" if ap['city'] else ap['name'].upper()
            return (
                f"{ap['iata']}/{ap['icao']}  {title}\n"
                f"  COUNTRY: {ap['country']} ({ap['country_code']})  TZ: {ap['timezone']}\n"
                f"  POS: {ap['lat']}, {ap['lon']}  ELEV: {ap['elevation_ft']} FT  [{ap['source']}]"
            ), True

        if up.startswith("DNA"):
            q = up[3:].strip()
            if not q:
                return "SPECIFY AIRLINE CODE OR NAME E.G. DNA EK", False
            al = self.db.get_airline(q)
            if not al and self.fr24.configured and len(q) in (2, 3):
                try:
                    self.fr24.fetch_airline(q)
                    al = self.db.get_airline(q)
                except FR24Error:
                    pass
            if al:
                return (
                    f"{al['iata']}/{al['icao']}  {al['name'].upper()}  PREFIX:{al['prefix'] or '---'}\n"
                    f"  CALLSIGN: {al['callsign'] or '-'}  COUNTRY: {al['country'] or '-'}  "
                    f"ALLIANCE: {al['alliance'] or '-'}  [{al['source']}]"
                ), True
            hits = self.db.search_airlines(q)
            if not hits:
                return f"NO AIRLINE FOUND FOR '{q}'", False
            return self._set_paged(
                [f"{h['iata']}/{h['icao']}  {h['name'].upper():<30} PFX:{h['prefix'] or '---'} [{h['source']}]" for h in hits]
            ), True

        if up.startswith("DNE"):
            q = up[3:].strip()
            if not q:
                return "SPECIFY AIRCRAFT CODE OR NAME E.G. DNE 77W", False
            ac = self.db.get_aircraft(q)
            if ac:
                return (
                    f"{ac['iata']}/{ac['icao']}  {ac['name'].upper()} ({ac['manufacturer']})\n"
                    f"  CAPACITY: {ac['capacity']}  CONFIG: {ac['cabin_config']}  LAYOUT: {ac['seat_layout']}  RANGE: {ac['range_km']} KM"
                ), True
            hits = self.db.search_aircraft(q)
            if not hits:
                return f"NO EQUIPMENT FOUND FOR '{q}'", False
            return "\n".join(f"{h['iata']}/{h['icao']}  {h['name']:<26} CAP:{h['capacity']}  {h['cabin_config']}" for h in hits), True

        if up.startswith("DC"):
            q = up[2:].strip()
            if not q:
                return "SPECIFY COUNTRY CODE OR NAME E.G. DC IN", False
            row = self.db.conn.execute(
                "SELECT * FROM countries WHERE code=? OR UPPER(name) LIKE ?", (q, f"%{q}%")
            ).fetchall()
            if not row:
                return f"COUNTRY NOT FOUND: {q}", False
            return "\n".join(f"{r['code']}  {r['name'].upper():<26} CUR:{r['currency']}  {r['region']}" for r in row), True

        if up.startswith("DNS"):
            q = up[3:].strip()
            rows = self.db.conn.execute(
                "SELECT * FROM us_states WHERE code=? OR UPPER(name) LIKE ?", (q, f"%{q}%")
            ).fetchall()
            if not rows:
                return f"STATE NOT FOUND: {q}", False
            return "\n".join(f"{r['code']}  {r['name'].upper()}" for r in rows), True

        if up.startswith("DD"):
            tz_offsets = {
                "Asia/Kolkata": 5.5, "Asia/Dubai": 4.0, "Asia/Qatar": 3.0,
                "Asia/Muscat": 4.0, "Asia/Bahrain": 3.0, "Asia/Kuwait": 3.0,
                "Asia/Riyadh": 3.0, "Asia/Amman": 3.0, "Asia/Jerusalem": 2.0,
                "Europe/London": 0.0, "Europe/Dublin": 0.0, "Europe/Lisbon": 0.0,
                "Europe/Paris": 1.0, "Europe/Berlin": 1.0, "Europe/Amsterdam": 1.0,
                "Europe/Zurich": 1.0, "Europe/Vienna": 1.0, "Europe/Rome": 1.0,
                "Europe/Madrid": 1.0, "Europe/Brussels": 1.0, "Europe/Copenhagen": 1.0,
                "Europe/Stockholm": 1.0, "Europe/Oslo": 1.0, "Europe/Warsaw": 1.0,
                "Europe/Prague": 1.0, "Europe/Budapest": 1.0, "Europe/Helsinki": 2.0,
                "Europe/Athens": 2.0, "Europe/Istanbul": 3.0, "Asia/Singapore": 8.0,
                "Asia/Kuala_Lumpur": 8.0, "Asia/Hong_Kong": 8.0, "Asia/Taipei": 8.0,
                "Asia/Shanghai": 8.0, "Asia/Manila": 8.0, "Asia/Makassar": 8.0,
                "Australia/Perth": 8.0, "Asia/Bangkok": 7.0, "Asia/Jakarta": 7.0,
                "Asia/Ho_Chi_Minh": 7.0, "Asia/Tokyo": 9.0, "Asia/Seoul": 9.0,
                "Asia/Colombo": 5.5, "Indian/Maldives": 5.0, "Asia/Kathmandu": 5.75,
                "Asia/Dhaka": 6.0, "Australia/Sydney": 11.0, "Australia/Melbourne": 11.0,
                "Australia/Brisbane": 10.0, "Pacific/Auckland": 13.0, "America/New_York": -5.0,
                "America/Toronto": -5.0, "America/Chicago": -6.0, "America/Denver": -7.0,
                "America/Los_Angeles": -8.0, "America/Vancouver": -8.0, "America/Mexico_City": -6.0,
                "America/Sao_Paulo": -3.0, "America/Argentina/Buenos_Aires": -3.0, "America/Bogota": -5.0,
                "Africa/Cairo": 2.0, "Africa/Johannesburg": 2.0, "Africa/Addis_Ababa": 3.0,
                "Africa/Nairobi": 3.0, "Africa/Casablanca": 1.0, "Africa/Lagos": 1.0,
                "Indian/Mauritius": 4.0, "Africa/Abidjan": 0.0, "Africa/Accra": 0.0,
                "Africa/Algiers": 1.0, "Africa/Asmara": 3.0, "Africa/Bamako": 0.0,
                "Africa/Bangui": 1.0, "Africa/Banjul": 0.0, "Africa/Bissau": 0.0,
                "Africa/Blantyre": 2.0, "Africa/Brazzaville": 1.0, "Africa/Bujumbura": 2.0,
                "Africa/Ceuta": 1.0, "Africa/Conakry": 0.0, "Africa/Dakar": 0.0,
                "Africa/Dar_es_Salaam": 3.0, "Africa/Djibouti": 3.0, "Africa/Douala": 1.0,
                "Africa/El_Aaiun": 0.0, "Africa/Freetown": 0.0, "Africa/Gaborone": 2.0,
                "Africa/Harare": 2.0, "Africa/Juba": 2.0, "Africa/Kampala": 3.0,
                "Africa/Khartoum": 2.0, "Africa/Kigali": 2.0, "Africa/Kinshasa": 1.0,
                "Africa/Libreville": 1.0, "Africa/Lome": 0.0, "Africa/Luanda": 1.0,
                "Africa/Lubumbashi": 2.0, "Africa/Lusaka": 2.0, "Africa/Malabo": 1.0,
                "Africa/Maputo": 2.0, "Africa/Maseru": 2.0, "Africa/Mbabane": 2.0,
                "Africa/Mogadishu": 3.0, "Africa/Monrovia": 0.0, "Africa/Ndjamena": 1.0,
                "Africa/Niamey": 1.0, "Africa/Nouakchott": 0.0, "Africa/Ouagadougou": 0.0,
                "Africa/Porto-Novo": 1.0, "Africa/Sao_Tome": 0.0, "Africa/Tripoli": 2.0,
                "Africa/Tunis": 1.0, "Africa/Windhoek": 2.0, "America/Adak": -10.0,
                "America/Anchorage": -9.0, "America/Anguilla": -4.0, "America/Antigua": -4.0,
                "America/Araguaina": -3.0, "America/Argentina/Catamarca": -3.0, "America/Argentina/Cordoba": -3.0,
                "America/Argentina/Jujuy": -3.0, "America/Argentina/La_Rioja": -3.0, "America/Argentina/Mendoza": -3.0,
                "America/Argentina/Rio_Gallegos": -3.0, "America/Argentina/Salta": -3.0, "America/Argentina/San_Juan": -3.0,
                "America/Argentina/San_Luis": -3.0, "America/Argentina/Tucuman": -3.0, "America/Argentina/Ushuaia": -3.0,
                "America/Aruba": -4.0, "America/Asuncion": -3.0, "America/Atikokan": -5.0,
                "America/Bahia": -3.0, "America/Barbados": -4.0, "America/Belem": -3.0,
                "America/Belize": -6.0, "America/Blanc-Sablon": -4.0, "America/Boa_Vista": -4.0,
                "America/Boise": -7.0, "America/Cambridge_Bay": -7.0, "America/Campo_Grande": -4.0,
                "America/Cancun": -5.0, "America/Caracas": -4.0, "America/Cayenne": -3.0,
                "America/Cayman": -5.0, "America/Chihuahua": -6.0, "America/Ciudad_Juarez": -7.0,
                "America/Costa_Rica": -6.0, "America/Coyhaique": -3.0, "America/Creston": -7.0,
                "America/Cuiaba": -4.0, "America/Curacao": -4.0, "America/Dawson": -7.0,
                "America/Dawson_Creek": -7.0, "America/Detroit": -5.0, "America/Dominica": -4.0,
                "America/Edmonton": -6.0, "America/Eirunepe": -5.0, "America/El_Salvador": -6.0,
                "America/Fort_Nelson": -7.0, "America/Fortaleza": -3.0, "America/Glace_Bay": -4.0,
                "America/Goose_Bay": -4.0, "America/Grand_Turk": -5.0, "America/Grenada": -4.0,
                "America/Guadeloupe": -4.0, "America/Guatemala": -6.0, "America/Guayaquil": -5.0,
                "America/Guyana": -4.0, "America/Halifax": -4.0, "America/Havana": -5.0,
                "America/Hermosillo": -7.0, "America/Indiana/Indianapolis": -5.0, "America/Indiana/Vincennes": -5.0,
                "America/Inuvik": -6.0, "America/Iqaluit": -5.0, "America/Jamaica": -5.0,
                "America/Juneau": -9.0, "America/Kentucky/Louisville": -5.0, "America/Kralendijk": -4.0,
                "America/La_Paz": -4.0, "America/Lima": -5.0, "America/Lower_Princes": -4.0,
                "America/Maceio": -3.0, "America/Managua": -6.0, "America/Manaus": -4.0,
                "America/Marigot": -4.0, "America/Martinique": -4.0, "America/Matamoros": -6.0,
                "America/Mazatlan": -7.0, "America/Menominee": -6.0, "America/Merida": -6.0,
                "America/Metlakatla": -9.0, "America/Miquelon": -3.0, "America/Moncton": -4.0,
                "America/Monterrey": -6.0, "America/Montevideo": -3.0, "America/Montserrat": -4.0,
                "America/Nassau": -5.0, "America/Nome": -9.0, "America/Noronha": -2.0,
                "America/Nuuk": -2.0, "America/Panama": -5.0, "America/Paramaribo": -3.0,
                "America/Phoenix": -7.0, "America/Port-au-Prince": -5.0, "America/Port_of_Spain": -4.0,
                "America/Porto_Velho": -4.0, "America/Puerto_Rico": -4.0, "America/Punta_Arenas": -3.0,
                "America/Rankin_Inlet": -6.0, "America/Recife": -3.0, "America/Regina": -6.0,
                "America/Resolute": -6.0, "America/Rio_Branco": -5.0, "America/Santarem": -3.0,
                "America/Santiago": -4.0, "America/Santo_Domingo": -4.0, "America/Scoresbysund": -2.0,
                "America/Sitka": -9.0, "America/St_Barthelemy": -4.0, "America/St_Johns": -3.5,
                "America/St_Kitts": -4.0, "America/St_Lucia": -4.0, "America/St_Thomas": -4.0,
                "America/St_Vincent": -4.0, "America/Swift_Current": -6.0, "America/Tegucigalpa": -6.0,
                "America/Thule": -4.0, "America/Tijuana": -8.0, "America/Tortola": -4.0,
                "America/Whitehorse": -7.0, "America/Winnipeg": -5.0, "America/Yakutat": -9.0,
                "Antarctica/Palmer": -3.0, "Arctic/Longyearbyen": 1.0, "Asia/Aden": 3.0,
                "Asia/Almaty": 5.0, "Asia/Anadyr": 12.0, "Asia/Aqtau": 5.0,
                "Asia/Aqtobe": 5.0, "Asia/Ashgabat": 5.0, "Asia/Atyrau": 5.0,
                "Asia/Baghdad": 3.0, "Asia/Baku": 4.0, "Asia/Barnaul": 7.0,
                "Asia/Beirut": 2.0, "Asia/Bishkek": 6.0, "Asia/Brunei": 8.0,
                "Asia/Chita": 9.0, "Asia/Damascus": 3.0, "Asia/Dili": 9.0,
                "Asia/Dushanbe": 5.0, "Asia/Famagusta": 2.0, "Asia/Hovd": 7.0,
                "Asia/Irkutsk": 8.0, "Asia/Jayapura": 9.0, "Asia/Kabul": 4.5,
                "Asia/Kamchatka": 12.0, "Asia/Karachi": 5.0, "Asia/Khandyga": 9.0,
                "Asia/Krasnoyarsk": 7.0, "Asia/Kuching": 8.0, "Asia/Macau": 8.0,
                "Asia/Magadan": 11.0, "Asia/Nicosia": 2.0, "Asia/Novokuznetsk": 7.0,
                "Asia/Novosibirsk": 7.0, "Asia/Omsk": 6.0, "Asia/Oral": 5.0,
                "Asia/Phnom_Penh": 7.0, "Asia/Pontianak": 7.0, "Asia/Pyongyang": 9.0,
                "Asia/Qostanay": 5.0, "Asia/Qyzylorda": 5.0, "Asia/Sakhalin": 11.0,
                "Asia/Samarkand": 5.0, "Asia/Srednekolymsk": 11.0, "Asia/Tashkent": 5.0,
                "Asia/Tbilisi": 4.0, "Asia/Tehran": 3.5, "Asia/Thimphu": 6.0,
                "Asia/Tomsk": 7.0, "Asia/Ulaanbaatar": 8.0, "Asia/Ust-Nera": 10.0,
                "Asia/Vientiane": 7.0, "Asia/Vladivostok": 10.0, "Asia/Yakutsk": 9.0,
                "Asia/Yangon": 6.5, "Asia/Yekaterinburg": 5.0, "Asia/Yerevan": 4.0,
                "Atlantic/Azores": -1.0, "Atlantic/Bermuda": -4.0, "Atlantic/Canary": 0.0,
                "Atlantic/Cape_Verde": -1.0, "Atlantic/Faroe": 0.0, "Atlantic/Madeira": 0.0,
                "Atlantic/Reykjavik": 0.0, "Atlantic/St_Helena": 0.0, "Atlantic/Stanley": -3.0,
                "Australia/Adelaide": 9.5, "Australia/Broken_Hill": 9.5, "Australia/Darwin": 9.5,
                "Australia/Eucla": 8.75, "Australia/Hobart": 10.0, "Australia/Lindeman": 10.0,
                "Australia/Lord_Howe": 10.5, "Europe/Astrakhan": 4.0, "Europe/Belgrade": 1.0,
                "Europe/Bratislava": 1.0, "Europe/Bucharest": 2.0, "Europe/Chisinau": 2.0,
                "Europe/Gibraltar": 1.0, "Europe/Guernsey": 0.0, "Europe/Isle_of_Man": 0.0,
                "Europe/Jersey": 0.0, "Europe/Kaliningrad": 2.0, "Europe/Kirov": 3.0,
                "Europe/Kyiv": 2.0, "Europe/Ljubljana": 1.0, "Europe/Luxembourg": 1.0,
                "Europe/Malta": 1.0, "Europe/Mariehamn": 2.0, "Europe/Minsk": 3.0,
                "Europe/Moscow": 3.0, "Europe/Podgorica": 1.0, "Europe/Riga": 2.0,
                "Europe/Samara": 4.0, "Europe/Sarajevo": 1.0, "Europe/Saratov": 4.0,
                "Europe/Simferopol": 3.0, "Europe/Skopje": 1.0, "Europe/Sofia": 2.0,
                "Europe/Tallinn": 2.0, "Europe/Tirane": 1.0, "Europe/Ulyanovsk": 4.0,
                "Europe/Vilnius": 2.0, "Europe/Volgograd": 3.0, "Europe/Zagreb": 1.0,
                "Indian/Antananarivo": 3.0, "Indian/Christmas": 7.0, "Indian/Cocos": 6.5,
                "Indian/Comoro": 3.0, "Indian/Mahe": 4.0, "Indian/Mayotte": 3.0,
                "Indian/Reunion": 4.0, "Pacific/Apia": 13.0, "Pacific/Bougainville": 11.0,
                "Pacific/Chatham": 12.75, "Pacific/Chuuk": 10.0, "Pacific/Easter": -6.0,
                "Pacific/Efate": 11.0, "Pacific/Fiji": 12.0, "Pacific/Funafuti": 12.0,
                "Pacific/Galapagos": -6.0, "Pacific/Gambier": -9.0, "Pacific/Guadalcanal": 11.0,
                "Pacific/Guam": 10.0, "Pacific/Honolulu": -10.0, "Pacific/Kanton": 13.0,
                "Pacific/Kiritimati": 14.0, "Pacific/Kosrae": 11.0, "Pacific/Kwajalein": 12.0,
                "Pacific/Majuro": 12.0, "Pacific/Marquesas": -9.5, "Pacific/Midway": -11.0,
                "Pacific/Nauru": 12.0, "Pacific/Niue": -11.0, "Pacific/Norfolk": 11.0,
                "Pacific/Noumea": 11.0, "Pacific/Pago_Pago": -11.0, "Pacific/Palau": 9.0,
                "Pacific/Pohnpei": 11.0, "Pacific/Port_Moresby": 10.0, "Pacific/Rarotonga": -10.0,
                "Pacific/Saipan": 10.0, "Pacific/Tahiti": -10.0, "Pacific/Tarawa": 12.0,
                "Pacific/Tongatapu": 13.0, "Pacific/Wake": 12.0, "Pacific/Wallis": 12.0,
            }

            def _tz_obj(name: str):
                try:
                    return ZoneInfo(name)
                except Exception:
                    return timezone(timedelta(hours=tz_offsets.get(name, 0.0)))

            rest = up[2:].strip()
            now_utc = datetime.now(timezone.utc)
            if not rest:
                return f"{now_utc.strftime('%H%M')}Z  {format_gds_date(now_utc.date(), True)}  (LOCAL: {datetime.now().strftime('%H%M %d%b%y').upper()})", True
            m_conv = re.fullmatch(r"([A-Z]{3})(\d{4})/([A-Z]{3})", rest)
            if m_conv:
                c1, hhmm, c2 = m_conv.groups()
                ap1, ap2 = self.db.get_airport(c1), self.db.get_airport(c2)
                if not ap1 or not ap2:
                    return "UNKNOWN CITY CODE", False
                z1, z2 = _tz_obj(ap1["timezone"]), _tz_obj(ap2["timezone"])
                local_dt = datetime(now_utc.year, now_utc.month, now_utc.day, int(hhmm[:2]), int(hhmm[2:]), tzinfo=z1)
                conv = local_dt.astimezone(z2)
                return f"{c1} {hhmm}  =  {c2} {conv.strftime('%H%M')} ({conv.strftime('%d%b').upper()})", True
            ap = self.db.get_airport(rest)
            if not ap:
                return f"CITY CODE NOT FOUND: {rest}", False
            loc_dt = now_utc.astimezone(_tz_obj(ap["timezone"]))
            return f"{ap['iata']} ({ap['city'].upper()})  {loc_dt.strftime('%H%M')}  {format_gds_date(loc_dt.date(), True)}  [{ap['timezone']}]", True

        if up.startswith("DM"):
            rest = up[2:].strip()
            m = re.fullmatch(r"([A-Z]{3})(?:/([A-Z0-9*]{2})-([A-Z0-9*]{2}))?", rest)
            if not m:
                return "USE DM <APT> OR DM <APT>/<AL1>-<AL2> E.G. DM DXB/EK-EK", False
            apt, a1, a2 = m.groups()
            rows = self.db.conn.execute(
                "SELECT * FROM mct_rules WHERE airport=? ORDER BY arr_type, dep_type", (apt,)
            ).fetchall()
            if not rows:
                return f"STANDARD MCT AT {apt}: D/D 0045  D/I 0130  I/D 0130  I/I 0100 (DEFAULT)", True
            lines = [f"** MINIMUM CONNECTING TIME - {apt}"]
            for r in rows:
                if a1 and a2 and r["arr_carrier"] != "**" and (r["arr_carrier"] != a1 or r["dep_carrier"] != a2):
                    continue
                hh, mm = divmod(int(r["minutes"]), 60)
                lines.append(f"  {r['arr_type']}/{r['dep_type']}  {r['arr_carrier']}-{r['dep_carrier']}   {hh:02d}:{mm:02d} ({r['minutes']} MIN)")
            return "\n".join(lines), True

        if up.startswith("DF"):
            expr = raw[2:].strip()
            if not re.fullmatch(r"[\d\s\+\-\*/\.\(\)]+", expr):
                return "INVALID CALCULATOR EXPRESSION (USE DIGITS AND +-*/())", False
            try:
                val = eval(expr, {"__builtins__": {}}, {})  # restricted numeric chars only
                return f"{expr} = {val}", True
            except Exception as exc:
                return f"CALC ERROR: {exc}", False

        if up.startswith("FQC"):
            m = re.fullmatch(r"FQC\s*(\d+(?:\.\d+)?)\s*([A-Z]{3})/([A-Z]{3})", up)
            if not m:
                return "USE FQC <AMOUNT><SRC>/<DST> E.G. FQC 100USD/INR", False
            amt, src, dst = float(m.group(1)), m.group(2), m.group(3)
            res = convert_amount(self.db, amt, src, dst)
            return f"{src} {amt:,.2f}  =  {dst} {res:,.2f}  (LOCAL REF RATE)", True

        if up.startswith("TIM") or up.startswith("TI"):
            code = re.sub(r"^TIM?", "", up).strip()
            if not code:
                rows = self.db.conn.execute("SELECT country_code, country_name FROM timatic_rules ORDER BY country_code").fetchall()
                return "TIMATIC COUNTRIES: " + ", ".join(f"{r['country_code']}({r['country_name']})" for r in rows), True
            row = self.db.conn.execute(
                "SELECT * FROM timatic_rules WHERE country_code=? OR UPPER(country_name) LIKE ?", (code, f"%{code}%")
            ).fetchone()
            if not row:
                return f"NO TIMATIC ENTRY FOR '{code}' (TRY: IN, AE, GB, US, SG, TH, FR, DE, JP, AU, QA)", False
            return (
                f"** TIMATIC REFERENCE - {row['country_name'].upper()} ({row['country_code']})\n"
                f"  PASSPORT : {row['passport_req']}\n"
                f"  VISA     : {row['visa_req']}\n"
                f"  HEALTH   : {row['health_req']}\n"
                f"  CURRENCY : {row['currency_info']}\n"
                f"  NOTE     : {row['notes']}"
            ), True

        return "CHECK REFERENCE ENTRY", False

    # ------------------------------------------------------------------
    # Availability / Schedules / Change / DO / Seat Map
    # ------------------------------------------------------------------

    def _query_schedule_rows(self, origin: str, dest: str, carriers: list[str], direct_only: bool = False) -> tuple[list[dict[str, Any]], str]:
        source_tag = "SIM"
        # Optional live FR24 enrichment if configured
        if self.fr24.configured:
            try:
                live = self.fr24.fetch_live_positions(routes=f"{origin}-{dest}", limit=15)
                if live:
                    source_tag = "FR24-SANDBOX" if self.config.fr24_env == "sandbox" else "FR24"
            except FR24Error:
                pass

        sql = "SELECT * FROM schedules WHERE origin=? AND dest=?"
        params: list[Any] = [origin, dest]
        if carriers:
            placeholders = ",".join("?" for _ in carriers)
            sql += f" AND airline IN ({placeholders})"
            params.extend(carriers)
        sql += " ORDER BY dep_time ASC"
        rows = [dict(r) for r in self.db.conn.execute(sql, params).fetchall()]

        if not rows and not carriers:
            ensure_dynamic_route(self.db, origin, dest)
            rows = [dict(r) for r in self.db.conn.execute(sql, params).fetchall()]

        if any(str(r.get("source", "")).startswith("FR24") for r in rows):
            source_tag = "FR24+SIM" if any(r.get("source") == "SIM" for r in rows) else rows[0]["source"]

        # Synthesize 1-stop connecting flights via major hub if requested or no direct flights exist
        if not direct_only and len(rows) < 2:
            for hub in ("DXB", "DOH", "DEL", "BOM", "LHR", "SIN", "FRA"):
                if hub in (origin, dest):
                    continue
                l1 = self.db.conn.execute(
                    "SELECT * FROM schedules WHERE origin=? AND dest=? ORDER BY dep_time LIMIT 1", (origin, hub)
                ).fetchone()
                l2 = self.db.conn.execute(
                    "SELECT * FROM schedules WHERE origin=? AND dest=? ORDER BY dep_time LIMIT 1", (hub, dest)
                ).fetchone()
                if l1 and l2:
                    d1, d2 = dict(l1), dict(l2)
                    rows.append({"kind": "CONN", "legs": [d1, d2], "hub": hub})
                    if len(rows) >= 6:
                        break
        return rows, source_tag

    def _format_avail_block(
        self,
        params: dict[str, Any],
        rows: list[dict[str, Any]],
        dep_date: date,
        source_tag: str,
        line_start: int = 1,
        header_label: str | None = None,
    ) -> tuple[list[str], dict[int, dict[str, Any]]]:
        orig, dest = params["origin"], params["dest"]
        d_str = format_gds_date(dep_date)
        dow = DAY_ABBR[dep_date.weekday()]
        title = header_label or f"** AMADEUS {params['verb']} - {orig}{dest}  {dow} {d_str}  [{source_tag}]"
        lines = [title]
        mapping: dict[int, dict[str, Any]] = {}
        line_no = line_start
        cabin_filter = params.get("cabin_class")
        allowed_rbds = {
            "F": {"F", "A"},
            "C": {"J", "C", "D", "I"},
            "W": {"W", "E"},
            "Y": {"Y", "B", "M", "H", "K", "L", "Q", "V", "N"},
        }.get(cabin_filter or "", None)

        for item in rows:
            if item.get("kind") == "CONN":
                legs = item["legs"]
                l1, l2 = legs[0], legs[1]
                inv1 = self.db.get_inventory(l1["airline"], l1["flight_num"], d_str, l1["origin"], l1["dest"], json.loads(l1["booking_classes_json"]))
                cls1 = " ".join(f"{k}{v}" for k, v in list(inv1.items())[:7] if not allowed_rbds or k in allowed_rbds)
                lines.append(
                    f"{line_no:>2}  {l1['airline']}{l1['flight_num']:>4}  {cls1:<20} {l1['origin']}{l1['dest']} {l1['dep_time']} {l1['arr_time']} E0/{l1['equipment']} {format_duration(l1['duration_min'])}"
                )
                mapping[line_no] = {"sched": l1, "dep_date": d_str, "dep_date_obj": dep_date}
                line_no += 1
                inv2 = self.db.get_inventory(l2["airline"], l2["flight_num"], d_str, l2["origin"], l2["dest"], json.loads(l2["booking_classes_json"]))
                cls2 = " ".join(f"{k}{v}" for k, v in list(inv2.items())[:7] if not allowed_rbds or k in allowed_rbds)
                lines.append(
                    f"{line_no:>2}  {l2['airline']}{l2['flight_num']:>4}  {cls2:<20} {l2['origin']}{l2['dest']} {l2['dep_time']} {l2['arr_time']} E0/{l2['equipment']} {format_duration(l2['duration_min'])}"
                )
                mapping[line_no] = {"sched": l2, "dep_date": d_str, "dep_date_obj": dep_date}
                line_no += 1
                continue

            default_cls = json.loads(item["booking_classes_json"]) if item.get("booking_classes_json") else {"Y": 9, "M": 9}
            inv = self.db.get_inventory(item["airline"], item["flight_num"], d_str, orig, dest, default_cls)
            cls_pairs = [(k, v) for k, v in inv.items() if not allowed_rbds or k in allowed_rbds]
            cls_str = " ".join(f"{k}{v}" for k, v in cls_pairs[:9])
            day_tag = f"+{item['day_offset']}" if int(item.get("day_offset", 0)) > 0 else "  "
            src_mark = "*" if str(item.get("source", "")).startswith("FR24") else " "
            term_o = item.get("origin_terminal") or " "
            term_d = item.get("dest_terminal") or " "
            lines.append(
                f"{line_no:>2}{src_mark} {item['airline']}{item['flight_num']:>4}  {cls_str:<27} {orig}{term_o:<2}{dest}{term_d:<2} "
                f"{item['dep_time']} {item['arr_time']}{day_tag} E{item['stops']}/{item['equipment']:<3} {format_duration(item['duration_min'])}"
            )
            mapping[line_no] = {"sched": item, "dep_date": d_str, "dep_date_obj": dep_date}
            line_no += 1
        return lines, mapping

    def _cmd_availability(self, up: str) -> tuple[str, bool]:
        params = parse_availability(up)
        if not params:
            return "CHECK AVAILABILITY ENTRY (E.G. AN15JULDELDXB OR AN15JULDELDXB/AEK)", False
        orig_ap = self.db.get_airport(params["origin"])
        dest_ap = self.db.get_airport(params["dest"])
        if not orig_ap:
            return f"UNKNOWN ORIGIN AIRPORT CODE: {params['origin']}", False
        if not dest_ap:
            return f"UNKNOWN DESTINATION AIRPORT CODE: {params['dest']}", False
        orig, dest = orig_ap["iata"], dest_ap["iata"]
        params["origin"], params["dest"] = orig, dest

        rows, src = self._query_schedule_rows(orig, dest, params["carriers"], params["direct_only"])
        if params["verb"] == "AA":
            rows.sort(key=lambda r: r.get("arr_time", "9999") if "arr_time" in r else "9999")
        if params["dep_time"]:
            t_req = params["dep_time"]
            rows.sort(key=lambda r: (0 if r.get("dep_time", "0000") >= t_req else 1, r.get("dep_time", "0000")))

        lines, mapping = self._format_avail_block(params, rows, params["dep_date"], src, line_start=1)
        if params["return_date"]:
            ret_params = dict(params, origin=dest, dest=orig)
            ret_rows, ret_src = self._query_schedule_rows(dest, orig, params["carriers"], params["direct_only"])
            ret_lines, ret_map = self._format_avail_block(
                ret_params,
                ret_rows,
                params["return_date"],
                ret_src,
                line_start=11,
                header_label=f"** RETURN - {dest}{orig}  {DAY_ABBR[params['return_date'].weekday()]} {params['return_date_str']}  [{ret_src}]",
            )
            lines.append("")
            lines.extend(ret_lines)
            mapping.update(ret_map)

        if len(rows) == 0:
            lines.append("NO FLIGHTS MATCH YOUR CRITERIA")
        else:
            lines.append("(* = FR24 LIVE/SYNCED DATA | SS1Y1 TO SELL | DO1 FOR FLIGHT INFO | SM1 SEAT MAP)")

        self.area.last_avail_params = params
        self.area.last_avail_rows = mapping
        return self._set_paged(lines), True

    def _cmd_avail_change(self, up: str) -> tuple[str, bool]:
        if not self.area.last_avail_params:
            return "NO PREVIOUS AVAILABILITY DISPLAY (RUN AN FIRST)", False
        p = dict(self.area.last_avail_params)
        if up == "MN":
            p["dep_date"] = p["dep_date"] + timedelta(days=1)
        elif up == "MY":
            p["dep_date"] = p["dep_date"] - timedelta(days=1)
        elif up.startswith("ACR"):
            d = parse_gds_date(up[3:])
            if not d:
                return "INVALID RETURN DATE", False
            p["return_date"] = d
            p["return_date_str"] = format_gds_date(d)
        elif up.startswith("AC/ALL"):
            p["carriers"] = []
        elif up.startswith("AC/A"):
            p["carriers"] = [c.strip() for c in up[4:].split(",") if c.strip()]
        else:
            d = parse_gds_date(up[2:])
            if not d:
                return "INVALID DATE FOR AC", False
            p["dep_date"] = d
        p["dep_date_str"] = format_gds_date(p["dep_date"])
        opt = f"/A{','.join(p['carriers'])}" if p["carriers"] else ""
        ret = f"*{p['return_date_str']}" if p.get("return_date") else ""
        return self._cmd_availability(f"{p['verb']}{p['dep_date_str']}{p['origin']}{p['dest']}{opt}{ret}")

    def _cmd_do(self, up: str) -> tuple[str, bool]:
        arg = up[2:].strip()
        sched: dict[str, Any] | None = None
        dep_date_str = ""

        if arg.isdigit():
            idx = int(arg)
            if idx in self.area.last_avail_rows:
                entry = self.area.last_avail_rows[idx]
                sched = entry["sched"]
                dep_date_str = entry["dep_date"]
            elif 1 <= idx <= len(self.area.pnr["segments"]):
                seg = self.area.pnr["segments"][idx - 1]
                row = self.db.conn.execute(
                    "SELECT * FROM schedules WHERE airline=? AND flight_num=? AND origin=? AND dest=? LIMIT 1",
                    (seg["airline"], seg["flight_num"], seg["origin"], seg["dest"]),
                ).fetchone()
                sched = dict(row) if row else {
                    "airline": seg["airline"], "flight_num": seg["flight_num"],
                    "origin": seg["origin"], "dest": seg["dest"],
                    "dep_time": seg["dep_time"], "arr_time": seg["arr_time"],
                    "equipment": seg["equipment"], "duration_min": seg["duration_min"],
                    "distance_km": 0, "origin_terminal": seg["origin_terminal"],
                    "dest_terminal": seg["dest_terminal"], "meal": seg["meal"],
                    "source": "SIM", "fr24_id": seg.get("fr24_id", ""), "registration": "",
                }
                dep_date_str = seg["dep_date"]
            else:
                return f"LINE/SEGMENT {idx} NOT FOUND", False
        else:
            m = re.match(r"([A-Z0-9]{2})\s*(\d{1,4})(?:/(\d{1,2}[A-Z]{3}\d{0,2}))?", arg)
            if not m:
                return "USE DO1 OR DO EK511/15JUL", False
            al, fn, dt_tok = m.groups()
            fn_clean = fn.lstrip("0") or "0"
            row = self.db.conn.execute(
                "SELECT * FROM schedules WHERE airline=? AND flight_num=? LIMIT 1", (al, fn_clean)
            ).fetchone()
            if row:
                sched = dict(row)
                dep_date_str = dt_tok or format_gds_date(today_ref() + timedelta(days=1))
            elif self.fr24.configured:
                try:
                    items = self.fr24.fetch_live_positions(flights=f"{al}{fn_clean}", limit=5)
                    if items:
                        row = self.db.conn.execute(
                            "SELECT * FROM schedules WHERE airline=? AND flight_num=? LIMIT 1", (al, fn_clean)
                        ).fetchone()
                        sched = dict(row) if row else None
                        dep_date_str = dt_tok or format_gds_date(today_ref())
                except FR24Error:
                    pass
            if not sched:
                return f"FLIGHT {al}{fn_clean} NOT FOUND LOCALLY", False

        al_info = self.db.get_airline(sched["airline"])
        ac_info = self.db.get_aircraft(sched.get("equipment", ""))
        fr24_row = None
        if sched.get("fr24_id"):
            fr24_row = self.db.conn.execute(
                "SELECT * FROM fr24_flights WHERE fr24_id=?", (sched["fr24_id"],)
            ).fetchone()
        if not fr24_row:
            code = f"{sched['airline']}{sched['flight_num']}"
            fr24_row = self.db.conn.execute(
                "SELECT * FROM fr24_flights WHERE flight=? OR callsign=? ORDER BY fetched_at DESC LIMIT 1",
                (code, sched.get("callsign", code)),
            ).fetchone()

        lines = [
            f"** FLIGHT INFO: {sched['airline']}{sched['flight_num']} / {dep_date_str}  [{sched.get('source','SIM')}]",
            f"  CARRIER   : {(al_info['name'] if al_info else sched['airline']).upper()} (CALLSIGN: {sched.get('callsign') or '-'})",
            f"  ROUTE     : {sched['origin']} (T{sched.get('origin_terminal') or '-'}) -> {sched['dest']} (T{sched.get('dest_terminal') or '-'})",
            f"  TIMES     : DEP {sched['dep_time']}   ARR {sched['arr_time']}   ELAPSED {format_duration(int(sched.get('duration_min', 0)))}",
            f"  EQUIPMENT : {sched.get('equipment','-')} ({ac_info['name'] if ac_info else 'N/A'})  MEAL: {sched.get('meal','M')}  DIST: {sched.get('distance_km','-')} KM",
        ]
        if sched.get("registration"):
            lines.append(f"  REG       : {sched['registration']}")
        if fr24_row:
            lines.extend(
                [
                    "  --- FLIGHTRADAR24 TELEMETRY ---",
                    f"  FR24 ID   : {fr24_row['fr24_id']}  ENV: {fr24_row['source_env']}  HEX: {fr24_row['hex']}  REG: {fr24_row['registration']}",
                    f"  POS       : LAT {fr24_row['lat']}  LON {fr24_row['lon']}  ALT {fr24_row['alt']} FT  GS {fr24_row['gspeed']} KT  HDG {fr24_row['track']}",
                    f"  SQUAWK    : {fr24_row['squawk']}  ETA: {fr24_row['eta']}  TAKEOFF: {fr24_row['datetime_takeoff']}",
                    f"  FETCHED   : {fr24_row['fetched_at']}",
                ]
            )
        return "\n".join(lines), True

    def _cmd_sm(self, up: str) -> tuple[str, bool]:
        arg = up[2:].strip()
        equip = "320"
        title = "SEAT MAP"
        if arg.isdigit():
            idx = int(arg)
            if idx in self.area.last_avail_rows:
                s = self.area.last_avail_rows[idx]["sched"]
                equip = s.get("equipment", "320")
                title = f"SM {s['airline']}{s['flight_num']} {s['origin']}{s['dest']} {self.area.last_avail_rows[idx]['dep_date']} EQP {equip}"
            elif 1 <= idx <= len(self.area.pnr["segments"]):
                s = self.area.pnr["segments"][idx - 1]
                equip = s.get("equipment", "320")
                title = f"SM {s['airline']}{s['flight_num']} {s['origin']}{s['dest']} {s['dep_date']} EQP {equip}"
        elif arg:
            title = f"SM {arg}"
            m = re.match(r"([A-Z0-9]{2})\s*(\d+)", arg)
            if m:
                r = self.db.conn.execute(
                    "SELECT equipment FROM schedules WHERE airline=? AND flight_num=? LIMIT 1",
                    (m.group(1), m.group(2).lstrip("0") or "0"),
                ).fetchone()
                if r:
                    equip = r["equipment"]

        ac = self.db.get_aircraft(equip)
        layout = ac["seat_layout"] if ac else "ABC-DEF"
        groups = layout.split("-")
        cols = [c for g in groups for c in g]
        assigned: set[str] = set()
        for el in self.area.pnr["elements"]:
            if el["elem_type"] == "ST":
                sm = re.search(r"\b(\d+[A-Z])\b", el["content"])
                if sm:
                    assigned.add(sm.group(1))

        header_cols = "  ".join(" ".join(g) for g in groups)
        lines = [f"** {title}", f"  LAYOUT: {layout}   (O=OPEN  X=OCCUPIED  *=ASSIGNED IN PNR)", f"     {header_cols}"]
        for row_num in range(10, 22):
            parts = []
            for g in groups:
                g_str = []
                for c in g:
                    seat = f"{row_num}{c}"
                    if seat in assigned:
                        g_str.append("*")
                    elif (row_num * 7 + ord(c)) % 5 == 0:
                        g_str.append("X")
                    else:
                        g_str.append("O")
                parts.append(" ".join(g_str))
            lines.append(f" {row_num:>2}  {'  '.join(parts)}")
        return "\n".join(lines), True

    # ------------------------------------------------------------------
    # PNR Elements
    # ------------------------------------------------------------------

    def _next_elem_line(self) -> int:
        base = len(self.area.pnr["passengers"]) + len(self.area.pnr["segments"])
        return base + len(self.area.pnr["elements"]) + 1

    def _add_history(self, action: str, text: str) -> None:
        self.area.pnr["pending_history"].append(
            {
                "action": action,
                "element_text": text,
                "agent_sine": self.config.agent_sine,
                "office_id": self.config.office_id,
                "timestamp": utc_now_iso(),
            }
        )
        self.area.pnr["dirty"] = True

    def _cmd_sell(self, up: str) -> tuple[str, bool]:
        short = parse_ss_short(up)
        if short:
            if not self.area.last_avail_rows:
                return "NO AVAILABILITY DISPLAY ACTIVE (RUN AN FIRST)", False
            added_lines: list[str] = []
            for line_no, rbd in short["legs"]:
                if line_no not in self.area.last_avail_rows:
                    return f"LINE {line_no} NOT FOUND IN AVAILABILITY DISPLAY", False
                entry = self.area.last_avail_rows[line_no]
                sched = entry["sched"]
                d_str = entry["dep_date"]
                default_cls = json.loads(sched["booking_classes_json"]) if sched.get("booking_classes_json") else {"Y": 9}
                inv = self.db.get_inventory(sched["airline"], sched["flight_num"], d_str, sched["origin"], sched["dest"], default_cls)
                avail_cnt = int(inv.get(rbd, 0))
                if avail_cnt < short["seats"]:
                    return f"CHECK AVAILABILITY - {sched['airline']}{sched['flight_num']} CLASS {rbd} HAS {avail_cnt} SEAT(S)", False
                seg = {
                    "seg_num": len(self.area.pnr["segments"]) + 1,
                    "kind": "AIR",
                    "airline": sched["airline"],
                    "flight_num": sched["flight_num"],
                    "rbd": rbd,
                    "dep_date": d_str,
                    "origin": sched["origin"],
                    "dest": sched["dest"],
                    "dep_time": sched["dep_time"],
                    "arr_time": sched["arr_time"],
                    "day_offset": int(sched.get("day_offset", 0)),
                    "status_code": "HK",
                    "seat_count": short["seats"],
                    "equipment": sched.get("equipment", ""),
                    "airline_locator": _gen_airline_locator(),
                    "meal": sched.get("meal", "M"),
                    "stops": int(sched.get("stops", 0)),
                    "origin_terminal": sched.get("origin_terminal", ""),
                    "dest_terminal": sched.get("dest_terminal", ""),
                    "duration_min": int(sched.get("duration_min", 0)),
                    "fr24_id": sched.get("fr24_id", ""),
                    "raw_entry": up,
                }
                self.area.pnr["segments"].append(seg)
                self._add_history("AS", f"{seg['airline']}{seg['flight_num']} {rbd} {d_str} {seg['origin']}{seg['dest']} HK{short['seats']}")
                added_lines.append(
                    f"  {seg['seg_num']}  {seg['airline']}{seg['flight_num']:>4} {rbd} {d_str} {seg['origin']}{seg['dest']} HK{short['seats']}  {seg['dep_time']} {seg['arr_time']}  RLOC:{seg['airline_locator']}"
                )
            return "SEGMENT(S) SOLD:\n" + "\n".join(added_lines), True

        lng = parse_ss_long(up)
        if lng:
            row = self.db.conn.execute(
                "SELECT * FROM schedules WHERE airline=? AND flight_num=? AND origin=? AND dest=? LIMIT 1",
                (lng["airline"], lng["flight_num"], lng["origin"], lng["dest"]),
            ).fetchone()
            sched = dict(row) if row else {
                "dep_time": "0900", "arr_time": "1200", "day_offset": 0, "equipment": "320",
                "meal": "M", "stops": 0, "origin_terminal": "", "dest_terminal": "", "duration_min": 180, "fr24_id": "",
            }
            seg = {
                "seg_num": len(self.area.pnr["segments"]) + 1,
                "kind": "AIR",
                "airline": lng["airline"],
                "flight_num": lng["flight_num"],
                "rbd": lng["rbd"],
                "dep_date": lng["dep_date_str"],
                "origin": lng["origin"],
                "dest": lng["dest"],
                "dep_time": sched["dep_time"],
                "arr_time": sched["arr_time"],
                "day_offset": int(sched.get("day_offset", 0)),
                "status_code": "HK",
                "seat_count": lng["seats"],
                "equipment": sched.get("equipment", "320"),
                "airline_locator": _gen_airline_locator(),
                "meal": sched.get("meal", "M"),
                "stops": int(sched.get("stops", 0)),
                "origin_terminal": sched.get("origin_terminal", ""),
                "dest_terminal": sched.get("dest_terminal", ""),
                "duration_min": int(sched.get("duration_min", 180)),
                "fr24_id": sched.get("fr24_id", ""),
                "raw_entry": up,
            }
            self.area.pnr["segments"].append(seg)
            self._add_history("AS", f"{seg['airline']}{seg['flight_num']} {seg['rbd']} {seg['dep_date']} {seg['origin']}{seg['dest']} HK{lng['seats']}")
            return f"SOLD {seg['airline']}{seg['flight_num']} {seg['rbd']} {seg['dep_date']} {seg['origin']}{seg['dest']} HK{lng['seats']} RLOC:{seg['airline_locator']}", True

        return "CHECK SS ENTRY (E.G. SS1Y1 OR SS EK511 Y 15JUL DELDXB 1)", False

    def _cmd_si_arnk(self) -> tuple[str, bool]:
        seg = {
            "seg_num": len(self.area.pnr["segments"]) + 1,
            "kind": "ARNK",
            "airline": "", "flight_num": "", "rbd": "", "dep_date": "",
            "origin": "", "dest": "", "dep_time": "", "arr_time": "", "day_offset": 0,
            "status_code": "HK", "seat_count": 0, "equipment": "", "airline_locator": "",
            "meal": "", "stops": 0, "origin_terminal": "", "dest_terminal": "", "duration_min": 0,
            "fr24_id": "", "raw_entry": "SI ARNK",
        }
        self.area.pnr["segments"].append(seg)
        self._add_history("AS", "ARNK")
        return f"  {seg['seg_num']}  ARNK  (SURFACE SEGMENT ADDED)", True

    def _cmd_so(self, up: str) -> tuple[str, bool]:
        m = re.fullmatch(r"SO\s*([A-Z0-9]{2})\s*([A-Z])\s*([A-Z]{3})([A-Z]{3})", up)
        if not m:
            return "USE SO <AL> <CLS> <ORIG><DEST> E.G. SO EK Y DELDXB", False
        al, rbd, orig, dest = m.groups()
        seg = {
            "seg_num": len(self.area.pnr["segments"]) + 1,
            "kind": "OPEN",
            "airline": al, "flight_num": "OPEN", "rbd": rbd, "dep_date": "OPEN",
            "origin": orig, "dest": dest, "dep_time": "", "arr_time": "", "day_offset": 0,
            "status_code": "DS", "seat_count": max(1, len(self.area.pnr["passengers"])), "equipment": "",
            "airline_locator": "", "meal": "", "stops": 0, "origin_terminal": "", "dest_terminal": "",
            "duration_min": 0, "fr24_id": "", "raw_entry": up,
        }
        self.area.pnr["segments"].append(seg)
        self._add_history("AS", f"{al} OPEN {rbd} {orig}{dest}")
        return f"OPEN SEGMENT ADDED: {al} {rbd} {orig}{dest}", True

    def _cmd_nm(self, raw: str) -> tuple[str, bool]:
        parsed = parse_nm(raw)
        if not parsed:
            return "CHECK NAME FORMAT (E.G. NM1SMITH/JOHN MR OR NM1SMITH/TOM(CHD/12MAY18))", False
        out: list[str] = []
        for p in parsed:
            pax = {
                "pax_num": len(self.area.pnr["passengers"]) + 1,
                "customer_id": None,
                "surname": p["surname"],
                "first_name": p["first_name"],
                "title": p["title"],
                "pax_type": p["pax_type"],
                "dob": p["dob"],
                "infant_name": p["infant_name"],
                "infant_dob": p["infant_dob"],
                "raw_entry": raw.upper(),
            }
            self.area.pnr["passengers"].append(pax)
            disp = f"{pax['surname']}/{pax['first_name']} {pax['title']}".strip()
            if pax["pax_type"] != "ADT":
                disp += f" ({pax['pax_type']}{('/' + pax['dob']) if pax['dob'] else ''})"
            if pax["infant_name"]:
                disp += f" (INF/{pax['infant_name']}{('/' + pax['infant_dob']) if pax['infant_dob'] else ''})"
            self._add_history("AN", disp)
            out.append(f"  {pax['pax_num']}.{disp}")
        return "NAME(S) ADDED:\n" + "\n".join(out), True

    def _add_element(self, elem_type: str, content: str, raw: str, pax_ref: str = "", seg_ref: str = "") -> dict[str, Any]:
        el = {
            "line_num": self._next_elem_line(),
            "elem_type": elem_type.upper(),
            "pax_ref": pax_ref,
            "seg_ref": seg_ref,
            "content": content.strip(),
            "raw_entry": raw.strip(),
            "created_at": utc_now_iso(),
        }
        self.area.pnr["elements"].append(el)
        self._add_history("AE", f"{elem_type} {content}")
        return el

    def _cmd_ap(self, raw: str, up: str) -> tuple[str, bool]:
        if up.startswith("APM"):
            etype, body = "APM", raw[3:].lstrip(" -")
        elif up.startswith("APE"):
            etype, body = "APE", raw[3:].lstrip(" -")
        elif up.startswith("APF"):
            etype, body = "APF", raw[3:].lstrip(" -")
        else:
            etype, body = "AP", raw[2:].lstrip(" -")
        if not body:
            return f"CHECK {etype} ENTRY (E.G. AP DEL 9811001122 OR APE-USER@EXAMPLE.COM)", False
        clean, pr, sr = parse_refs(body)
        self._add_element(etype, clean.upper() if etype != "APE" else clean, raw, pr, sr)
        return f"ADDED {etype} {clean}", True

    def _cmd_tk(self, up: str) -> tuple[str, bool]:
        body = up[2:].strip()
        if not body:
            return "CHECK TK ENTRY (E.G. TKOK, TKTL10JUL, TKXL10JUL/1800)", False
        # Replace existing TK element like Amadeus
        self.area.pnr["elements"] = [e for e in self.area.pnr["elements"] if e["elem_type"] != "TK"]
        self._add_element("TK", body, up)
        return f"TICKETING ELEMENT UPDATED: TK {body}", True

    def _cmd_rf(self, raw: str) -> tuple[str, bool]:
        body = raw[2:].strip().upper()
        if not body:
            return "CHECK RF ENTRY (E.G. RF PAX)", False
        self.area.pnr["received_from"] = body
        self.area.pnr["dirty"] = True
        self._add_history("RF", body)
        return f"RECEIVED FROM: {body}", True

    def _cmd_remark(self, raw: str, up: str) -> tuple[str, bool]:
        etype = up[:2]
        body = raw[2:].strip()
        if not body:
            return f"CHECK {etype} ENTRY", False
        clean, pr, sr = parse_refs(body)
        self._add_element(etype, clean, raw, pr, sr)
        return f"ADDED {etype} {clean}", True

    def _cmd_op(self, raw: str, up: str) -> tuple[str, bool]:
        body = raw[2:].strip().upper()
        if not body:
            return "CHECK OP ENTRY (E.G. OP10JUL/CHECK VISA)", False
        self._add_element("OP", body, raw)
        return f"ADDED OP {body}", True

    def _cmd_sr(self, raw: str, up: str) -> tuple[str, bool]:
        body = raw[2:].strip().upper()
        if not body:
            return "CHECK SR ENTRY (E.G. SR VGML, SR WCHR/P1/S1, SR DOCS ...)", False
        clean, pr, sr = parse_refs(body)
        self._add_element("SR", clean, raw, pr, sr)
        return f"ADDED SSR {clean} {pr} {sr}".strip(), True

    def _cmd_os(self, raw: str, up: str) -> tuple[str, bool]:
        body = raw[2:].strip().upper()
        if not body:
            return "CHECK OS ENTRY (E.G. OS EK VIP PAX)", False
        clean, pr, sr = parse_refs(body)
        self._add_element("OS", clean, raw, pr, sr)
        return f"ADDED OSI {clean}", True

    def _cmd_ffn(self, raw: str, up: str) -> tuple[str, bool]:
        body = raw[3:].strip().upper()
        if not body:
            return "CHECK FFN ENTRY (E.G. FFN EK-123456789/P1)", False
        clean, pr, sr = parse_refs(body)
        self._add_element("FFN", clean, raw, pr, sr)
        return f"ADDED FFN {clean}", True

    def _cmd_st(self, up: str) -> tuple[str, bool]:
        body = up[3:].strip()
        clean, pr, sr = parse_refs(body)
        if not clean:
            return "USE ST/<SEAT>[/P1][/S1] E.G. ST/12A/P1/S1", False
        self._add_element("ST", clean, up, pr, sr)
        return f"SEAT {clean} REQUESTED {pr} {sr}".strip(), True

    def _cmd_ticket_elem(self, raw: str, up: str) -> tuple[str, bool]:
        for prefix in ("FHE", "FHM", "FP", "FM", "FV", "FE", "FT"):
            if up.startswith(prefix):
                body = raw[len(prefix):].strip()
                if not body:
                    return f"CHECK {prefix} ENTRY", False
                clean, pr, sr = parse_refs(body)
                if prefix == "FM":
                    fm_norm = clean.upper().replace(" ", "")
                    if not re.fullmatch(r"\*?\d+(?:\.\d+)?[%A]?", fm_norm):
                        return "CHECK FM ENTRY - USE E.G. FM5, FM0, FM5.5, FM*5, OR FM500A", False
                    clean = fm_norm.lstrip("*").rstrip("%")
                if prefix in {"FP", "FM", "FV"} and not pr:
                    self.area.pnr["elements"] = [e for e in self.area.pnr["elements"] if e["elem_type"] != prefix]
                self._add_element(prefix, clean.upper(), raw, pr, sr)
                shown = mask_card_number(clean) if prefix == "FP" else clean.upper()
                return f"ADDED {prefix} {shown}", True
        return "CHECK ENTRY", False

    def _cmd_modify_element(self, line_num: int, new_text: str) -> tuple[str, bool]:
        pnr = self.area.pnr
        base = len(pnr["passengers"]) + len(pnr["segments"])
        el_idx = line_num - base - 1
        if 0 <= el_idx < len(pnr["elements"]):
            el = pnr["elements"][el_idx]
            old = el["content"]
            el["content"] = new_text.upper() if el["elem_type"] != "APE" else new_text
            el["raw_entry"] = f"{el['elem_type']} {el['content']}"
            self._add_history("ME", f"{el['elem_type']} {old} -> {el['content']}")
            return f"ELEMENT {line_num} UPDATED: {el['elem_type']} {el['content']}", True
        return f"ELEMENT LINE {line_num} NOT FOUND OR NOT MODIFIABLE", False

    def _cmd_name_update(self, raw: str) -> tuple[str, bool]:
        m = re.match(r"^(?:NU\s*)?(\d+)/(\d+[A-Z\-\s']+/.+)$", raw.strip().upper())
        if not m:
            return "USE NU 1/1SMITH/JOHN MR", False
        pnum = int(m.group(1))
        parsed = parse_nm("NM" + m.group(2))
        if not parsed:
            return "INVALID NEW NAME FORMAT", False
        for pax in self.area.pnr["passengers"]:
            if pax["pax_num"] == pnum:
                old = f"{pax['surname']}/{pax['first_name']} {pax['title']}"
                np = parsed[0]
                pax.update({"surname": np["surname"], "first_name": np["first_name"], "title": np["title"], "pax_type": np["pax_type"], "dob": np["dob"]})
                new_n = f"{pax['surname']}/{pax['first_name']} {pax['title']}"
                self._add_history("CN", f"{old} -> {new_n}")
                return f"NAME {pnum} UPDATED TO {new_n}", True
        return f"PASSENGER {pnum} NOT FOUND", False

    # ------------------------------------------------------------------
    # PNR Save (ER/ET), Ignore (IG/IR), Retrieve (RT), History (RH)
    # ------------------------------------------------------------------

    def _renumber_pnr(self) -> None:
        pnr = self.area.pnr
        for idx, p in enumerate(pnr["passengers"], start=1):
            p["pax_num"] = idx
        for idx, s in enumerate(pnr["segments"], start=1):
            s["seg_num"] = idx
        offset = len(pnr["passengers"]) + len(pnr["segments"])
        for idx, e in enumerate(pnr["elements"], start=1):
            e["line_num"] = offset + idx

    def _sync_customers_from_pnr(self, locator: str) -> None:
        pnr = self.area.pnr
        global_phone = ""
        global_mobile = ""
        global_email = ""
        for e in pnr["elements"]:
            if e["elem_type"] == "AP" and not global_phone:
                global_phone = e["content"]
            elif e["elem_type"] == "APM" and not global_mobile:
                global_mobile = e["content"]
            elif e["elem_type"] == "APE" and not global_email:
                global_email = e["content"]

        for p in pnr["passengers"]:
            p_tag = f"P{p['pax_num']}"
            phone, mobile, email = global_phone, global_mobile, global_email
            passport_no = passport_exp = passport_cc = nat = gender = dob = ""
            ffn_c = ffn_n = meal = ""
            dob = p.get("dob", "")

            for e in pnr["elements"]:
                if e.get("pax_ref") and e["pax_ref"] != p_tag:
                    continue
                et = e["elem_type"]
                cnt = e["content"]
                if et == "AP" and e.get("pax_ref") == p_tag:
                    phone = cnt
                elif et == "APM" and e.get("pax_ref") == p_tag:
                    mobile = cnt
                elif et == "APE" and e.get("pax_ref") == p_tag:
                    email = cnt
                elif et == "SR" and "DOCS" in cnt.upper():
                    parsed = parse_sr_docs(cnt)
                    if parsed:
                        passport_cc = parsed["passport_country"]
                        passport_no = parsed["passport_no"]
                        nat = parsed["nationality"]
                        dob = dob or parsed["dob"]
                        gender = parsed["gender"]
                        passport_exp = parsed["passport_expiry"]
                elif et == "FFN" and "-" in cnt:
                    ffn_c, ffn_n = cnt.split("-", 1)
                elif et == "SR" and cnt.upper().split()[0] in {"VGML", "AVML", "MOML", "KSML", "CHML", "BBML", "DBML", "GFML", "HNML", "LCML", "NLML", "SPML", "VLML", "VJML"}:
                    meal = cnt.upper().split()[0]

            cid = self.db.upsert_customer_from_pax(
                surname=p["surname"],
                first_name=p["first_name"],
                title=p.get("title", ""),
                pax_type=p.get("pax_type", "ADT"),
                dob=dob,
                phone=phone,
                mobile=mobile,
                email=email,
                passport_no=passport_no,
                passport_expiry=passport_exp,
                passport_country=passport_cc,
                nationality=nat,
                gender=gender,
                ffn_carrier=ffn_c,
                ffn_number=ffn_n,
                meal_pref=meal,
                source_locator=locator,
            )
            p["customer_id"] = cid

    def _persist_active_pnr(self, decrement_inventory_for_new: bool = True) -> str:
        pnr = self.area.pnr
        is_new = not bool(pnr.get("locator"))
        if is_new:
            pnr["locator"] = _gen_locator(self.db)
            pnr["created_at"] = utc_now_iso()
            pnr["office_id"] = self.config.office_id
            pnr["agent_sine"] = self.config.agent_sine
        loc = pnr["locator"]
        now = utc_now_iso()
        pnr["updated_at"] = now
        if pnr.get("status") == "DRAFT":
            pnr["status"] = "ACTIVE"
        if not pnr["segments"] and pnr["status"] != "SPLIT":
            pnr["status"] = "CANCELLED" if pnr.get("tickets") or pnr.get("received_from") else "ACTIVE"

        self._renumber_pnr()
        self._sync_customers_from_pnr(loc)

        # Previous segments to avoid double-decrementing inventory
        old_segs = {
            (r["airline"], r["flight_num"], r["dep_date"], r["origin"], r["dest"], r["rbd"]): int(r["seat_count"])
            for r in self.db.conn.execute(
                "SELECT airline, flight_num, dep_date, origin, dest, rbd, seat_count FROM pnr_segments WHERE locator=? AND kind='AIR'",
                (loc,),
            ).fetchall()
        }

        cur = self.db.conn
        cur.execute(
            """
            INSERT INTO pnrs (record_locator, office_id, agent_sine, status, parent_locator, received_from, ticketing_status, created_at, updated_at, raw_snapshot_json)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(record_locator) DO UPDATE SET
                status=excluded.status,
                parent_locator=excluded.parent_locator,
                received_from=excluded.received_from,
                ticketing_status=excluded.ticketing_status,
                updated_at=excluded.updated_at,
                raw_snapshot_json=excluded.raw_snapshot_json
            """,
            (
                loc, pnr["office_id"] or self.config.office_id, pnr["agent_sine"] or self.config.agent_sine,
                pnr["status"], pnr.get("parent_locator", ""), pnr.get("received_from", ""),
                pnr.get("ticketing_status", "UNTICKETED"), pnr["created_at"], now, "{}",
            ),
        )
        cur.execute("DELETE FROM pnr_passengers WHERE locator=?", (loc,))
        for p in pnr["passengers"]:
            cur.execute(
                "INSERT INTO pnr_passengers (locator, pax_num, customer_id, surname, first_name, title, pax_type, dob, infant_name, infant_dob, raw_entry) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (loc, p["pax_num"], p.get("customer_id"), p["surname"], p["first_name"], p.get("title", ""), p.get("pax_type", "ADT"), p.get("dob", ""), p.get("infant_name", ""), p.get("infant_dob", ""), p.get("raw_entry", "")),
            )

        cur.execute("DELETE FROM pnr_segments WHERE locator=?", (loc,))
        new_segs_map: dict[tuple[str, ...], int] = {}
        for s in pnr["segments"]:
            cur.execute(
                """
                INSERT INTO pnr_segments (
                    locator, seg_num, kind, airline, flight_num, rbd, dep_date, origin, dest,
                    dep_time, arr_time, day_offset, status_code, seat_count, equipment, airline_locator,
                    meal, stops, origin_terminal, dest_terminal, duration_min, fr24_id, raw_entry
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    loc, s["seg_num"], s.get("kind", "AIR"), s.get("airline", ""), s.get("flight_num", ""),
                    s.get("rbd", ""), s.get("dep_date", ""), s.get("origin", ""), s.get("dest", ""),
                    s.get("dep_time", ""), s.get("arr_time", ""), int(s.get("day_offset", 0)),
                    s.get("status_code", "HK"), int(s.get("seat_count", 1)), s.get("equipment", ""),
                    s.get("airline_locator", ""), s.get("meal", ""), int(s.get("stops", 0)),
                    s.get("origin_terminal", ""), s.get("dest_terminal", ""), int(s.get("duration_min", 0)),
                    s.get("fr24_id", ""), s.get("raw_entry", ""),
                ),
            )
            if s.get("kind", "AIR") == "AIR" and s.get("status_code") in {"HK", "HL", "TK"}:
                k = (s["airline"], s["flight_num"], s["dep_date"], s["origin"], s["dest"], s["rbd"])
                new_segs_map[k] = new_segs_map.get(k, 0) + int(s.get("seat_count", 1))

        cur.execute("DELETE FROM pnr_elements WHERE locator=?", (loc,))
        for e in pnr["elements"]:
            cur.execute(
                "INSERT INTO pnr_elements (locator, line_num, elem_type, pax_ref, seg_ref, content, raw_entry, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (loc, e["line_num"], e["elem_type"], e.get("pax_ref", ""), e.get("seg_ref", ""), e["content"], e.get("raw_entry", ""), e.get("created_at", now)),
            )

        # Persist pending history entries
        max_seq_row = cur.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM pnr_history WHERE locator=?", (loc,)).fetchone()
        seq = int(max_seq_row["m"])
        for h in pnr["pending_history"]:
            seq += 1
            cur.execute(
                "INSERT INTO pnr_history (locator, seq, action, element_text, agent_sine, office_id, timestamp) VALUES (?,?,?,?,?,?,?)",
                (loc, seq, h["action"], h["element_text"], h["agent_sine"], h["office_id"], h["timestamp"]),
            )
        pnr["pending_history"] = []

        # Persist TSTs
        cur.execute("DELETE FROM tsts WHERE locator=?", (loc,))
        for t in pnr["tsts"]:
            cur.execute(
                """
                INSERT INTO tsts (
                    locator, tst_num, pax_refs_json, seg_refs_json, fare_basis_json, validating_carrier,
                    base_fare, currency, taxes_json, total_tax, total_amount, fare_calc, baggage,
                    status, last_tkt_date, pricing_cmd, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    loc, t["tst_num"], t["pax_refs_json"], t["seg_refs_json"], t["fare_basis_json"],
                    t["validating_carrier"], t["base_fare"], t["currency"], t["taxes_json"],
                    t["total_tax"], t["total_amount"], t["fare_calc"], t["baggage"],
                    t["status"], t["last_tkt_date"], t["pricing_cmd"], t["created_at"],
                ),
            )
        cur.commit()

        # Adjust seat inventory
        if decrement_inventory_for_new:
            for k, new_cnt in new_segs_map.items():
                diff = new_cnt - old_segs.get(k, 0)
                if diff != 0:
                    self.db.adjust_inventory(k[0], k[1], k[2], k[3], k[4], k[5], -diff, {"Y": 9, "J": 9, "M": 9})
            for k, old_cnt in old_segs.items():
                if k not in new_segs_map:
                    self.db.adjust_inventory(k[0], k[1], k[2], k[3], k[4], k[5], old_cnt, {"Y": 9, "J": 9, "M": 9})

        snapshot = self.db.load_pnr(loc) or {}
        cur.execute("UPDATE pnrs SET raw_snapshot_json=? WHERE record_locator=?", (json.dumps(snapshot), loc))
        cur.commit()
        self.db.write_pnr_snapshot(loc, snapshot)
        pnr["dirty"] = False
        return loc

    def _validate_mandatory_pnr(self) -> str | None:
        pnr = self.area.pnr
        if not pnr["passengers"]:
            return "NEED PASSENGER NAME (USE NM1SURNAME/FIRSTNAME MR)"
        if not any(e["elem_type"].startswith("AP") for e in pnr["elements"]):
            return "NEED PHONE/CONTACT ELEMENT (USE AP OR APM OR APE)"
        if not any(e["elem_type"] == "TK" for e in pnr["elements"]):
            return "NEED TICKETING ARRANGEMENT (USE TKOK OR TKTL10JUL)"
        if not pnr.get("received_from"):
            return "NEED RECEIVED FROM (USE RF PAX)"
        return None

    def _load_pnr_into_area(self, locator: str) -> bool:
        data = self.db.load_pnr(locator)
        if not data:
            return False
        m = data["meta"]
        self.area.pnr = {
            "locator": m["record_locator"],
            "status": m["status"],
            "parent_locator": m.get("parent_locator") or "",
            "received_from": m.get("received_from") or "",
            "ticketing_status": m.get("ticketing_status") or "UNTICKETED",
            "office_id": m.get("office_id") or self.config.office_id,
            "agent_sine": m.get("agent_sine") or self.config.agent_sine,
            "created_at": m.get("created_at") or "",
            "updated_at": m.get("updated_at") or "",
            "passengers": data["passengers"],
            "segments": data["segments"],
            "elements": data["elements"],
            "tsts": data["tsts"],
            "tickets": data["tickets"],
            "pending_history": [],
            "dirty": False,
        }
        return True

    def _cmd_transaction(self, up: str) -> tuple[str, bool]:
        if up == "IG":
            self.area.clear_pnr()
            return "IGNORED", True
        if up == "IR":
            loc = self.area.pnr.get("locator")
            if not loc:
                return "NO ACTIVE STORED PNR TO RETRIEVE", False
            self._load_pnr_into_area(loc)
            return self._render_pnr("ALL"), True

        err = self._validate_mandatory_pnr()
        if err:
            return err, False
        is_new = not bool(self.area.pnr.get("locator"))
        loc = self._persist_active_pnr()
        if is_new:
            self.db.conn.execute(
                "INSERT INTO queue_items (queue_num, category, locator, reason, added_by, added_at, status) VALUES (?,?,?,?,?,?,?)",
                (0, 0, loc, "NEW PNR", self.config.agent_sine, utc_now_iso(), "ACTIVE"),
            )
            self.db.conn.commit()
        if up == "ET":
            self.area.clear_pnr()
            return f"OK TO ET - {loc}  (SAVED TO LOCAL DB: {self.config.pnrs_dir / (loc + '.json')})", True
        self._load_pnr_into_area(loc)
        return self._render_pnr("ALL") + f"\n\n** SAVED LOCALLY: {self.config.pnrs_dir / (loc + '.json')}", True

    def _render_pnr(self, section: str = "ALL") -> str:
        pnr = self.area.pnr
        self._renumber_pnr()
        loc = pnr.get("locator") or "UNSAVED"
        hdr = f"RP/{pnr.get('office_id') or self.config.office_id}/{pnr.get('agent_sine') or self.config.agent_sine}   {loc}   [{pnr.get('status','DRAFT')}/{pnr.get('ticketing_status','UNTICKETED')}]"
        if pnr.get("parent_locator"):
            hdr += f"  (SPLIT FROM {pnr['parent_locator']})"
        lines = [hdr]

        if section in {"ALL", "N"}:
            pax_chunks = []
            for p in pnr["passengers"]:
                s = f"{p['pax_num']}.{p['surname']}/{p['first_name']} {p.get('title','')}".strip()
                if p.get("pax_type", "ADT") != "ADT":
                    s += f"({p['pax_type']}{('/' + p['dob']) if p.get('dob') else ''})"
                if p.get("infant_name"):
                    s += f"(INF/{p['infant_name']})"
                pax_chunks.append(s)
            if pax_chunks:
                lines.append("  " + "   ".join(pax_chunks))

        if section in {"ALL", "A", "I"}:
            for seg in pnr["segments"]:
                if seg.get("kind") == "ARNK":
                    lines.append(f"  {seg['seg_num']}  ARNK")
                    continue
                if seg.get("kind") == "OPEN":
                    lines.append(f"  {seg['seg_num']}  {seg['airline']} OPEN {seg['rbd']} {seg['origin']}{seg['dest']} {seg['status_code']}{seg['seat_count']}")
                    continue
                day_tag = f"+{seg['day_offset']}" if int(seg.get("day_offset", 0)) > 0 else " "
                rloc = f"/{seg['airline_locator']}" if seg.get("airline_locator") else ""
                lines.append(
                    f"  {seg['seg_num']}  {seg['airline']}{seg['flight_num']:>4} {seg['rbd']} {seg['dep_date']} {seg['origin']}{seg['dest']} "
                    f"{seg['status_code']}{seg['seat_count']}  {seg['dep_time']} {seg['arr_time']}{day_tag}  E*{seg.get('equipment','')}{rloc}"
                )

        if section != "I" and section != "A":
            for e in pnr["elements"]:
                et = e["elem_type"]
                if section == "R" and et not in {"RM", "RC", "RX", "OP"}:
                    continue
                if section == "F" and et not in {"FP", "FM", "FV", "FE", "FT", "FA", "FHE", "FHM"}:
                    continue
                if section == "T" and et not in {"TK", "FA", "FHE", "FHM"}:
                    continue
                if section == "M" and et not in {"SR", "OS", "FFN", "ST"}:
                    continue
                if section == "O" and et not in {"OP", "OS"}:
                    continue
                if section == "K" and et != "TK":
                    continue
                if section == "P" and not et.startswith("AP"):
                    continue
                if section == "N":
                    continue
                content = mask_card_number(e["content"]) if et == "FP" else e["content"]
                refs = "".join(f"/{r}" for r in (e.get("pax_ref"), e.get("seg_ref")) if r)
                lines.append(f"  {e['line_num']} {et} {content}{refs}")

        if section == "ALL" and pnr.get("tsts"):
            active_tsts = [t for t in pnr["tsts"] if t.get("status") != "DELETED"]
            if active_tsts:
                t_strs = [f"T{t['tst_num']}:{t['currency']} {t['total_amount']:,.0f}({t['status']})" for t in active_tsts]
                lines.append("  TST: " + "  ".join(t_strs))

        return self._set_paged(lines)

    def _cmd_retrieve(self, up: str) -> tuple[str, bool]:
        if up in {"RT", "RT*A", "RTA", "RTI", "RTN", "RTR", "RTF", "RTT", "RTM", "RTO", "RTP", "RTK"}:
            if not self.area.pnr["passengers"] and not self.area.pnr["segments"] and not self.area.pnr.get("locator"):
                return "NO ACTIVE PNR IN WORK AREA", False
            sec = up[2:] if len(up) > 2 else "ALL"
            if sec == "*A":
                sec = "ALL"
            return self._render_pnr(sec), True

        # Search by surname RT/SMITH
        if up.startswith("RT/"):
            query = up[3:].strip()
            rows = self.db.conn.execute(
                """
                SELECT DISTINCT p.record_locator, pp.surname, pp.first_name, p.status, p.ticketing_status, p.updated_at
                FROM pnrs p JOIN pnr_passengers pp ON p.record_locator = pp.locator
                WHERE UPPER(pp.surname) LIKE ?
                ORDER BY p.updated_at DESC LIMIT 30
                """,
                (f"%{query}%",),
            ).fetchall()
            if not rows:
                return f"NO PNR FOUND FOR SURNAME '{query}'", False
            if len(rows) == 1:
                self._load_pnr_into_area(rows[0]["record_locator"])
                return self._render_pnr("ALL"), True
            lines = [f"** PNR MATCH LIST FOR '{query}' ({len(rows)}):"]
            for i, r in enumerate(rows, start=1):
                lines.append(f"  {i:>2}  {r['record_locator']}  {r['surname']}/{r['first_name']:<18}  {r['status']}/{r['ticketing_status']}  {r['updated_at'][:10]}")
            return self._set_paged(lines), True

        # Retrieve by 6-char locator
        loc = up[2:].strip()
        if not self._load_pnr_into_area(loc):
            return f"RECORD LOCATOR NOT FOUND: {loc}", False
        return self._render_pnr("ALL"), True

    def _cmd_rl(self) -> tuple[str, bool]:
        if not self.area.pnr["segments"]:
            return "NO SEGMENTS IN ACTIVE PNR", False
        lines = ["** AIRLINE RECORD LOCATORS:"]
        for s in self.area.pnr["segments"]:
            if s.get("kind") == "AIR":
                lines.append(f"  {s['seg_num']}  {s['airline']}{s['flight_num']:>4} {s['dep_date']} {s['origin']}{s['dest']}  ->  {s['airline']}/{s.get('airline_locator','------')}")
        return "\n".join(lines), True

    def _cmd_history(self, up: str) -> tuple[str, bool]:
        loc = self.area.pnr.get("locator")
        if not loc:
            return "PNR NOT YET SAVED - NO STORED HISTORY", False
        filt = up[2:].strip()
        rows = self.db.conn.execute(
            "SELECT * FROM pnr_history WHERE locator=? ORDER BY seq ASC", (loc,)
        ).fetchall()
        if not rows:
            return f"NO HISTORY FOR {loc}", True
        lines = [f"** HISTORY FOR PNR {loc}:"]
        for r in rows:
            act = r["action"]
            if filt == "A" and act not in {"AS", "XS", "SB"}:
                continue
            if filt == "N" and act not in {"AN", "CN", "XN"}:
                continue
            if filt == "R" and not act.startswith(("A", "M", "X")):
                continue
            lines.append(f"  {r['seq']:03d} {act:<3} {r['element_text']:<42} {r['agent_sine']} {r['timestamp'][:19]}")
        return self._set_paged(lines), True

    def _cmd_xi(self) -> tuple[str, bool]:
        if not self.area.pnr["segments"]:
            return "NO SEGMENTS TO CANCEL", False
        for s in self.area.pnr["segments"]:
            self._add_history("XS", f"{s.get('airline','')}{s.get('flight_num','')} {s.get('dep_date','')} {s.get('origin','')}{s.get('dest','')}")
        self.area.pnr["segments"] = []
        self.area.pnr["tsts"] = [t for t in self.area.pnr["tsts"] if t.get("status") == "TICKETED"]
        return "ITINERARY CANCELLED (USE RF <NAME>;ER TO SAVE)", True

    def _cmd_xe(self, up: str) -> tuple[str, bool]:
        nums = expand_number_list(up[2:].strip())
        if not nums:
            return "CHECK XE ENTRY (E.G. XE3 OR XE3-5)", False
        pnr = self.area.pnr
        self._renumber_pnr()
        p_cnt = len(pnr["passengers"])
        s_cnt = len(pnr["segments"])
        removed: list[str] = []

        # Collect deletions by descending index
        del_pax: list[int] = []
        del_seg: list[int] = []
        del_el: list[int] = []
        for n in nums:
            if 1 <= n <= p_cnt:
                del_pax.append(n - 1)
            elif p_cnt < n <= p_cnt + s_cnt:
                del_seg.append(n - p_cnt - 1)
            elif p_cnt + s_cnt < n <= p_cnt + s_cnt + len(pnr["elements"]):
                del_el.append(n - p_cnt - s_cnt - 1)
            else:
                return f"LINE {n} OUT OF RANGE", False

        for i in sorted(set(del_pax), reverse=True):
            p = pnr["passengers"].pop(i)
            removed.append(f"PAX {p['surname']}/{p['first_name']}")
            self._add_history("XN", f"{p['surname']}/{p['first_name']}")
        for i in sorted(set(del_seg), reverse=True):
            s = pnr["segments"].pop(i)
            removed.append(f"SEG {s.get('airline','')}{s.get('flight_num','')} {s.get('origin','')}{s.get('dest','')}")
            self._add_history("XS", f"{s.get('airline','')}{s.get('flight_num','')} {s.get('dep_date','')} {s.get('origin','')}{s.get('dest','')}")
        for i in sorted(set(del_el), reverse=True):
            e = pnr["elements"].pop(i)
            removed.append(f"{e['elem_type']} {e['content']}")
            self._add_history("XE", f"{e['elem_type']} {e['content']}")

        self._renumber_pnr()
        return "CANCELLED: " + ", ".join(removed) + "\n(USE RF <NAME>;ER TO COMMIT CHANGES)", True

    def _cmd_rs(self) -> tuple[str, bool]:
        self.area.pnr["segments"].sort(
            key=lambda s: (parse_gds_date(s.get("dep_date", "")) or date.max, s.get("dep_time", "9999"))
        )
        self._renumber_pnr()
        return "SEGMENTS RE-SORTED CHRONOLOGICALLY:\n" + self._render_pnr("I"), True

    def _cmd_sb(self, up: str) -> tuple[str, bool]:
        # SBJ (all segments to J), SBJ2 (seg 2 to J), SB20JUL2 (seg 2 to date 20JUL)
        m_cls = re.fullmatch(r"SB([A-Z])(\d+)?", up)
        m_dt = re.fullmatch(r"SB(\d{1,2}[A-Z]{3}\d{0,2})(\d+)?", up)
        segs = self.area.pnr["segments"]
        if not segs:
            return "NO SEGMENTS TO REBOOK", False
        if m_cls:
            new_rbd, seg_s = m_cls.group(1), m_cls.group(2)
            targets = [segs[int(seg_s) - 1]] if seg_s else segs
            for s in targets:
                if s.get("kind") == "AIR":
                    old = s["rbd"]
                    s["rbd"] = new_rbd
                    self._add_history("SB", f"SEG {s['seg_num']} {s['airline']}{s['flight_num']} {old}->{new_rbd}")
            return f"REBOOKED TO CLASS {new_rbd} (RE-PRICE WITH FXP & SAVE WITH RF;ER)", True
        if m_dt:
            d = parse_gds_date(m_dt.group(1))
            if not d:
                return "INVALID DATE FOR SB", False
            d_str = format_gds_date(d)
            targets = [segs[int(m_dt.group(2)) - 1]] if m_dt.group(2) else segs
            for s in targets:
                if s.get("kind") == "AIR":
                    old = s["dep_date"]
                    s["dep_date"] = d_str
                    self._add_history("SB", f"SEG {s['seg_num']} {s['airline']}{s['flight_num']} {old}->{d_str}")
            return f"REBOOKED TO DATE {d_str} (SAVE WITH RF;ER)", True
        return "USE SBJ, SBJ2, OR SB20JUL2", False

    def _cmd_sp(self, up: str) -> tuple[str, bool]:
        if not self.area.pnr.get("locator"):
            return "SAVE PNR FIRST (ER) BEFORE SPLITTING", False
        nums = expand_number_list(up[2:].strip())
        if not nums:
            return "USE SP2 OR SP1,3", False
        pnr = self.area.pnr
        if len(nums) >= len(pnr["passengers"]):
            return "CANNOT SPLIT ALL PASSENGERS FROM PNR", False

        parent_loc = pnr["locator"]
        split_pax = [p for p in pnr["passengers"] if p["pax_num"] in nums]
        keep_pax = [p for p in pnr["passengers"] if p["pax_num"] not in nums]
        if not split_pax:
            return "SPECIFIED PASSENGER NUMBER(S) NOT FOUND", False

        # Save child PNR
        child_pnr = {
            "locator": "",
            "status": "ACTIVE",
            "parent_locator": parent_loc,
            "received_from": pnr.get("received_from") or "SPLIT",
            "ticketing_status": "UNTICKETED",
            "office_id": self.config.office_id,
            "agent_sine": self.config.agent_sine,
            "created_at": utc_now_iso(),
            "updated_at": utc_now_iso(),
            "passengers": [dict(p) for p in split_pax],
            "segments": [dict(s, seat_count=len(split_pax)) for s in pnr["segments"]],
            "elements": [dict(e) for e in pnr["elements"] if e["elem_type"] in {"AP", "APM", "APE", "TK", "RM"}],
            "tsts": [],
            "tickets": [],
            "pending_history": [{"action": "SP", "element_text": f"SPLIT FROM {parent_loc}", "agent_sine": self.config.agent_sine, "office_id": self.config.office_id, "timestamp": utc_now_iso()}],
            "dirty": True,
        }
        orig_pnr = pnr
        self.area.pnr = child_pnr
        child_loc = self._persist_active_pnr(decrement_inventory_for_new=False)

        # Update parent PNR
        orig_pnr["passengers"] = keep_pax
        for s in orig_pnr["segments"]:
            if s.get("kind") == "AIR":
                s["seat_count"] = len(keep_pax)
        orig_pnr["pending_history"].append(
            {"action": "SP", "element_text": f"SPLIT TO {child_loc}", "agent_sine": self.config.agent_sine, "office_id": self.config.office_id, "timestamp": utc_now_iso()}
        )
        self.area.pnr = orig_pnr
        self._persist_active_pnr(decrement_inventory_for_new=False)
        self._load_pnr_into_area(parent_loc)
        return (
            f"** SPLIT COMPLETE\n"
            f"  PARENT PNR: {parent_loc} ({len(keep_pax)} PAX)\n"
            f"  CHILD  PNR: {child_loc} ({len(split_pax)} PAX)\n"
            f"  (USE RT {child_loc} TO VIEW NEW PNR)"
        ), True

    def _cmd_clone(self, up: str) -> tuple[str, bool]:
        src = self.area.pnr
        if not src["passengers"] and not src["segments"]:
            return "NO ACTIVE PNR TO CLONE", False
        cloned = _empty_pnr()
        if up in {"RRN", "RRP"}:
            cloned["passengers"] = [dict(p) for p in src["passengers"]]
        if up in {"RRN", "RRI"}:
            cloned["segments"] = [dict(s, airline_locator=_gen_airline_locator()) for s in src["segments"]]
        if up == "RRN":
            cloned["elements"] = [dict(e) for e in src["elements"] if e["elem_type"] in {"AP", "APM", "APE", "TK", "SR", "OS", "RM"}]
        self.area.pnr = cloned
        self._add_history("CL", f"CLONED ({up}) FROM {src.get('locator') or 'DRAFT'}")
        return f"CLONED ({up}) INTO NEW UNSAVED PNR:\n" + self._render_pnr("ALL"), True

    # ------------------------------------------------------------------
    # Fares, Pricing & TST
    # ------------------------------------------------------------------

    def _cmd_fares(self, up: str) -> tuple[str, bool]:
        if up.startswith("FQN"):
            idx_s = up[3:].strip()
            if not idx_s.isdigit():
                return "USE FQN1 AFTER FQD", False
            idx = int(idx_s) - 1
            if not (0 <= idx < len(self.area.last_fqd)):
                return f"FQD LINE {idx + 1} NOT FOUND (RUN FQD FIRST)", False
            f = self.area.last_fqd[idx]
            return f.get("rules_text") or f"FARE BASIS {f['fare_basis']} ({f['carrier']})", True

        if up.startswith("FQD"):
            m = re.fullmatch(r"FQD\s*([A-Z]{3})([A-Z]{3})(?:/A([A-Z0-9]{2}))?(?:/C([A-Z]))?", up)
            if not m:
                return "USE FQD<ORIG><DEST>[/A<AL>][/C<CABIN>] E.G. FQDDELDXB/AEK", False
            orig, dest, carrier, cabin = m.groups()
            o_ap = self.db.get_airport(orig)
            d_ap = self.db.get_airport(dest)
            orig = o_ap["iata"] if o_ap else orig
            dest = d_ap["iata"] if d_ap else dest
            fares = lookup_fares(self.db, orig, dest, carrier, self.config.currency)
            if cabin:
                fares = [f for f in fares if f["cabin"] == cabin]
            if not fares:
                return f"NO FARES FOUND FOR {orig}{dest}", False
            self.area.last_fqd = fares
            lines = [
                f"** FARE DISPLAY: {orig}-{dest}  CURRENCY: {self.config.currency}  (FQN<n> FOR RULES)",
                "  LN  CX  FARE BASIS  BK  CAB  OW/RT       FARE  REF  CHG FEE    BAG  MAX",
            ]
            for i, f in enumerate(fares, start=1):
                refl = "YES" if f["refundable"] else "NO "
                lines.append(
                    f"  {i:02d}  {f['carrier']:<2}  {f['fare_basis']:<10}  {f['rbd']:<2}   {f['cabin']}    {f['ow_rt']:<3} {f['display_amount']:>10,.0f}  {refl}  {f['display_change_fee']:>7,.0f}    {f['baggage']:<3}  {f['max_stay']}"
                )
            return self._set_paged(lines), True

        if up.startswith("FQP") or up.startswith("FQR") or up.startswith("FQS"):
            body = re.sub(r"^FQ[PRS]\s*", "", up)
            # Accept FQP DEL-EK-DXB-EK-LHR or FQP DELDXBDEL
            if "-" in body:
                toks = body.split("-")
                ap_codes = [t for t in toks if len(t) == 3 and t.isalpha()]
                al_codes = [t for t in toks if len(t) == 2]
            else:
                core = body.split("/")[0]
                if len(core) < 6 or len(core) % 3 != 0:
                    return "USE FQP DELDXB OR FQP DEL-EK-DXB-EK-LHR", False
                ap_codes = [core[i : i + 3] for i in range(0, len(core), 3)]
                al_m = re.search(r"/A([A-Z0-9]{2})", body)
                al_codes = [al_m.group(1)] if al_m else []
            segs = []
            for i in range(len(ap_codes) - 1):
                carrier = al_codes[i] if i < len(al_codes) else (al_codes[0] if al_codes else "EK")
                segs.append(
                    {
                        "seg_num": i + 1, "kind": "AIR", "airline": carrier, "flight_num": "001",
                        "rbd": "Y", "dep_date": format_gds_date(today_ref() + timedelta(days=7)),
                        "origin": ap_codes[i], "dest": ap_codes[i + 1], "status_code": "HK", "seat_count": 1,
                    }
                )
            priced = price_itinerary(self.db, segs, [], self.config.currency, best_buy=True)
            if "error" in priced:
                return priced["error"], False
            lines = [f"** INFORMATIVE PRICING ({up[:3]}) - {'-'.join(ap_codes)}"]
            for sf in priced["seg_fares"]:
                s, f = sf["seg"], sf["fare"]
                lines.append(f"  {s['origin']}-{s['dest']} ({s['airline']})  {f['fare_basis']:<10} RBD:{f['rbd']}  {priced['currency']} {f['display_amount']:,.0f}")
            lines.append(f"  BASE FARE : {priced['currency']} {priced['grand_base']:,.0f}")
            lines.append(f"  TAXES     : {priced['currency']} {priced['grand_tax_total']:,.0f}  ({', '.join(f'{k}:{v:,.0f}' for k,v in priced['grand_taxes'].items())})")
            lines.append(f"  TOTAL     : {priced['currency']} {priced['grand_total']:,.0f}")
            return "\n".join(lines), True

        return "CHECK FARE COMMAND", False

    def _cmd_price(self, up: str) -> tuple[str, bool]:
        pnr = self.area.pnr
        if not pnr["segments"]:
            return "NO SEGMENTS IN PNR TO PRICE", False

        verb = up.split()[0].split("/")[0]
        if verb in {"FXA", "FXL", "FXY"}:
            seg = pnr["segments"][0]
            fares = lookup_fares(self.db, seg["origin"], seg["dest"], seg["airline"], self.config.currency)
            if verb == "FXL":
                fares = fares[:1]
            self.area.last_fqd = fares
            lines = [f"** {verb} AVAILABLE FARES FOR {seg['origin']}-{seg['dest']} ({seg['airline']}):"]
            for i, f in enumerate(fares, start=1):
                lines.append(f"  {i:02d}  {f['fare_basis']:<10}  RBD:{f['rbd']}  {self.config.currency} {f['display_amount']:>10,.0f}  BAG:{f['baggage']}  REF:{'Y' if f['refundable'] else 'N'}")
            return "\n".join(lines), True

        best_buy = verb in {"FXB", "FXR", "FXU"}
        priced = price_itinerary(self.db, pnr["segments"], pnr["passengers"], self.config.currency, best_buy=best_buy)
        if "error" in priced:
            return priced["error"], False

        # Rebook into lower RBD on FXB / FXR
        if best_buy and priced["rebook_suggestions"]:
            for sug in priced["rebook_suggestions"]:
                for s in pnr["segments"]:
                    if s["seg_num"] == sug["seg_num"]:
                        s["rbd"] = sug["to_rbd"]
                        self._add_history("SB", f"FXB REBOOK SEG {s['seg_num']} {sug['from_rbd']}->{sug['to_rbd']} ({sug['fare_basis']})")

        lines = [f"** {verb} PRICING SUMMARY  (VAL CARRIER: {priced['validating_carrier']}  CUR: {priced['currency']})"]
        if priced["rebook_suggestions"]:
            for sug in priced["rebook_suggestions"]:
                lines.append(f"  REBOOKED SEG {sug['seg_num']}: {sug['from_rbd']} -> {sug['to_rbd']} ({sug['fare_basis']})")
        for sf in priced["seg_fares"]:
            s, f = sf["seg"], sf["fare"]
            lines.append(f"  {s['seg_num']}  {s['airline']}{s['flight_num']:>4} {sf['chosen_rbd']} {s['dep_date']} {s['origin']}{s['dest']}  FB:{f['fare_basis']:<10} BAG:{f['baggage']}")
        lines.append("  --- PASSENGER BREAKDOWN ---")
        for pb in priced["pax_breakdowns"]:
            tax_s = " ".join(f"{k}{v:,.0f}" for k, v in pb["taxes"].items())
            lines.append(f"  {pb['pax_num']}.{pb['name']:<24} ({pb['pax_type']})  BASE:{pb['base_fare']:>9,.0f}  TAX:{pb['total_tax']:>7,.0f}  TOT:{pb['total']:>10,.0f}")
            lines.append(f"     TAXES: {tax_s}")
        lines.append(f"  GRAND TOTAL: {priced['currency']} {priced['grand_total']:,.0f}  (BASE {priced['grand_base']:,.0f} + TAX {priced['grand_tax_total']:,.0f})")
        lines.append(f"  {priced['fare_calc']}")

        if verb in {"FXP", "FXB", "FXU"}:
            # Mark previous active TSTs deleted if re-pricing
            for old in pnr["tsts"]:
                if old.get("status") == "ACTIVE":
                    old["status"] = "DELETED"
            next_num = max([int(t["tst_num"]) for t in pnr["tsts"]], default=0) + 1
            tst = make_tst_record(
                pnr.get("locator") or "",
                next_num,
                priced,
                pnr["passengers"] or [{"pax_num": 1}],
                pnr["segments"],
                verb,
            )
            pnr["tsts"].append(tst)
            self._add_history("AT", f"TST T{next_num} {priced['currency']} {priced['grand_total']:,.0f}")
            lines.append(f"  ** TST T{next_num} STORED (ADD FP CASH & RF PAX THEN ER / TTP)")
        else:
            lines.append("  (INFORMATIVE ONLY - NO TST CREATED)")
        return "\n".join(lines), True

    def _cmd_tst(self, up: str) -> tuple[str, bool]:
        pnr = self.area.pnr
        tsts = [t for t in pnr["tsts"] if t.get("status") != "DELETED"]
        if up.startswith("TTE"):
            if not tsts:
                return "NO ACTIVE TST TO DELETE", False
            if "/ALL" in up:
                for t in pnr["tsts"]:
                    t["status"] = "DELETED"
                self._add_history("DT", "ALL TST DELETED")
                return "ALL TSTS DELETED", True
            m = re.search(r"/T(\d+)", up)
            target = int(m.group(1)) if m else tsts[-1]["tst_num"]
            for t in pnr["tsts"]:
                if int(t["tst_num"]) == target:
                    t["status"] = "DELETED"
                    self._add_history("DT", f"TST T{target} DELETED")
                    return f"TST T{target} DELETED", True
            return f"TST T{target} NOT FOUND", False

        if not tsts:
            return "NO STORED TST IN PNR (RUN FXP OR FXB)", False
        lines = ["** STORED TRANSITIONAL STORED TICKETS (TST):"]
        for t in tsts:
            taxes = json.loads(t["taxes_json"]) if isinstance(t["taxes_json"], str) else t["taxes_json"]
            tax_s = " ".join(f"{k}{v:,.0f}" for k, v in taxes.items())
            lines.append(
                f"  T{t['tst_num']}  [{t['status']}]  VAL:{t['validating_carrier']}  CUR:{t['currency']}  "
                f"BASE:{t['base_fare']:,.0f}  TAX:{t['total_tax']:,.0f}  TOTAL:{t['total_amount']:,.0f}  BAG:{t['baggage']}"
            )
            lines.append(f"      FB:{','.join(json.loads(t['fare_basis_json']))}  TAXES:{tax_s}")
            lines.append(f"      {t['fare_calc']}")
        return "\n".join(lines), True

    # ------------------------------------------------------------------
    # Ticketing (TTP), E-Ticket (TWD), Void (TRDC/TWX), Refund (TRF), Sales (TJQ)
    # ------------------------------------------------------------------

    def _cmd_ttp(self, up: str) -> tuple[str, bool]:
        pnr = self.area.pnr
        if not pnr["passengers"] or not pnr["segments"]:
            return "NO COMPLETE PNR IN WORK AREA", False
        if not pnr.get("locator"):
            err = self._validate_mandatory_pnr()
            if err:
                return f"SAVE PNR FIRST: {err}", False
            self._persist_active_pnr()

        active_tsts = [t for t in pnr["tsts"] if t.get("status") == "ACTIVE"]
        if not active_tsts:
            return "NEED TST TO ISSUE TICKET (RUN FXP OR FXB FIRST)", False
        fp_els = [e for e in pnr["elements"] if e["elem_type"] == "FP"]
        if not fp_els:
            return "NEED FORM OF PAYMENT (E.G. FP CASH OR FP CCVI4111111111111111/1228)", False
        if not pnr.get("received_from"):
            return "NEED RECEIVED FROM (RF PAX)", False

        tst = active_tsts[-1]
        val_carrier = tst["validating_carrier"]
        fv_el = next((e for e in pnr["elements"] if e["elem_type"] == "FV"), None)
        if fv_el:
            val_carrier = fv_el["content"].strip().upper()[:2]
        al = self.db.get_airline(val_carrier)
        prefix = (al["prefix"] if al and al["prefix"] else "999")
        fop = fp_els[-1]["content"]
        fop_masked = mask_card_number(fop)
        fm_el = next((e for e in pnr["elements"] if e["elem_type"] == "FM"), None)
        fe_el = next((e for e in pnr["elements"] if e["elem_type"] == "FE"), None)
        ft_el = next((e for e in pnr["elements"] if e["elem_type"] == "FT"), None)
        comm = fm_el["content"] if fm_el else "0"
        endorse = fe_el["content"] if fe_el else "NON-END/RES RESTRICTIONS APPLY"
        tour = ft_el["content"] if ft_el else ""

        p_filter = None
        pm = re.search(r"/P(\d+)", up)
        if pm:
            p_filter = int(pm.group(1))
        targets = [p for p in pnr["passengers"] if p_filter is None or p["pax_num"] == p_filter]
        if not targets:
            return "PASSENGER NOT FOUND FOR TTP", False

        now = utc_now_iso()
        issue_date = format_gds_date(today_ref(), include_year=True)
        issued: list[str] = []
        air_segs = [s for s in pnr["segments"] if s.get("kind", "AIR") == "AIR"]
        fare_bases = json.loads(tst["fare_basis_json"])

        for pax in targets:
            tkt_no = _gen_ticket_number(self.db, prefix)
            pax_name = f"{pax['surname']}/{pax['first_name']} {pax.get('title','')}".strip()
            factor = 0.10 if pax.get("pax_type") == "INF" else (0.75 if pax.get("pax_type") in {"CHD", "CNN"} else 1.0)
            base_amt = round(float(tst["base_fare"]) * factor, 0 if tst["currency"] in {"INR", "JPY", "KRW"} else 2)
            taxes_dict = json.loads(tst["taxes_json"])
            p_taxes = {k: round(float(v) * factor, 0 if tst["currency"] in {"INR", "JPY", "KRW"} else 2) for k, v in taxes_dict.items()}
            tot_tax = round(sum(p_taxes.values()), 2)
            tot_amt = round(base_amt + tot_tax, 2)

            coupons = []
            for c_idx, seg in enumerate(air_segs, start=1):
                fb = fare_bases[c_idx - 1] if c_idx - 1 < len(fare_bases) else fare_bases[0]
                coupons.append(
                    {
                        "coupon_num": c_idx,
                        "seg_num": seg["seg_num"],
                        "airline": seg["airline"],
                        "flight_num": seg["flight_num"],
                        "origin": seg["origin"],
                        "dest": seg["dest"],
                        "dep_date": seg["dep_date"],
                        "dep_time": seg["dep_time"],
                        "rbd": seg["rbd"],
                        "fare_basis": fb,
                        "baggage": tst["baggage"],
                        "status": "O",
                        "not_valid_before": seg["dep_date"],
                        "not_valid_after": seg["dep_date"],
                    }
                )

            tkt_record = {
                "ticket_number": tkt_no,
                "airline_prefix": prefix,
                "validating_carrier": val_carrier,
                "locator": pnr["locator"],
                "pax_num": pax["pax_num"],
                "customer_id": pax.get("customer_id"),
                "pax_name": pax_name,
                "issue_date": issue_date,
                "office_id": self.config.office_id,
                "agent_sine": self.config.agent_sine,
                "fop": fop_masked,
                "commission": comm,
                "tour_code": tour,
                "endorsement": endorse,
                "base_fare": base_amt,
                "currency": tst["currency"],
                "taxes": p_taxes,
                "total_tax": tot_tax,
                "total_amount": tot_amt,
                "fare_calc": tst["fare_calc"],
                "status": "OPEN",
                "coupons": coupons,
                "created_at": now,
                "updated_at": now,
            }

            self.db.conn.execute(
                """
                INSERT INTO tickets (
                    ticket_number, airline_prefix, validating_carrier, locator, pax_num, customer_id,
                    pax_name, issue_date, office_id, agent_sine, fop, commission, tour_code, endorsement,
                    base_fare, currency, taxes_json, total_tax, total_amount, fare_calc, status, raw_json,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    tkt_no, prefix, val_carrier, pnr["locator"], pax["pax_num"], pax.get("customer_id"),
                    pax_name, issue_date, self.config.office_id, self.config.agent_sine, fop_masked,
                    comm, tour, endorse, base_amt, tst["currency"], json.dumps(p_taxes), tot_tax, tot_amt,
                    tst["fare_calc"], "OPEN", json.dumps(tkt_record), now, now,
                ),
            )
            for cp in coupons:
                self.db.conn.execute(
                    """
                    INSERT INTO ticket_coupons (
                        ticket_number, coupon_num, seg_num, airline, flight_num, origin, dest,
                        dep_date, dep_time, rbd, fare_basis, baggage, status, not_valid_before, not_valid_after
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        tkt_no, cp["coupon_num"], cp["seg_num"], cp["airline"], cp["flight_num"],
                        cp["origin"], cp["dest"], cp["dep_date"], cp["dep_time"], cp["rbd"],
                        cp["fare_basis"], cp["baggage"], "O", cp["not_valid_before"], cp["not_valid_after"],
                    ),
                )
            comm_val = 0.0
            comm_norm = comm.upper().lstrip("*").rstrip("%")
            if comm_norm.endswith("A") and comm_norm[:-1].replace(".", "", 1).isdigit():
                comm_val = round(float(comm_norm[:-1]), 2)
            elif comm_norm.replace(".", "", 1).isdigit():
                comm_val = round(base_amt * float(comm_norm) / 100.0, 2)
            self.db.conn.execute(
                """
                INSERT INTO sales_journal (
                    office_id, agent_sine, trans_type, ticket_number, locator, pax_name, fop,
                    base_fare, tax_amount, total_amount, commission, currency, trans_date, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    self.config.office_id, self.config.agent_sine, "TKTT", tkt_no, pnr["locator"],
                    pax_name, fop_masked, base_amt, tot_tax, tot_amt, comm_val, tst["currency"],
                    issue_date, now,
                ),
            )
            self.db.conn.commit()
            self.db.write_ticket_snapshot(tkt_no, tkt_record)
            self._add_element("FA", f"PAX {prefix}-{tkt_no[3:]}/ET{val_carrier}/{tst['currency']}{tot_amt:,.0f}/{issue_date}/{self.config.office_id}", f"FA {tkt_no}", f"P{pax['pax_num']}")
            self._add_history("TT", f"ISSUED E-TICKET {tkt_no} FOR {pax_name}")
            self.area.last_ticket = tkt_no
            issued.append(f"  {tkt_no}  {pax_name:<24}  {tst['currency']} {tot_amt:,.0f}  (SAVED: {self.config.tickets_dir / (tkt_no + '.json')})")

        tst["status"] = "TICKETED"
        pnr["ticketing_status"] = "TICKETED"
        pnr["status"] = "TICKETED"
        self._persist_active_pnr(decrement_inventory_for_new=False)
        self._load_pnr_into_area(pnr["locator"])
        out = "** OK ETICKET ISSUED:\n" + "\n".join(issued)
        if "/RT" in up:
            out += "\n\n" + self._render_pnr("ALL")
        return out, True

    def _resolve_ticket_arg(self, up: str) -> str | None:
        m = re.search(r"(\d{13})", up)
        if m:
            return m.group(1)
        lm = re.search(r"/L(\d+)", up)
        if lm:
            line = int(lm.group(1))
            for e in self.area.pnr["elements"]:
                if e["line_num"] == line and e["elem_type"] in {"FA", "FHE"}:
                    tm = re.search(r"(\d{3})-?(\d{10})", e["content"])
                    if tm:
                        return tm.group(1) + tm.group(2)
        if self.area.last_ticket:
            return self.area.last_ticket
        if self.area.pnr.get("locator"):
            r = self.db.conn.execute(
                "SELECT ticket_number FROM tickets WHERE locator=? ORDER BY created_at DESC LIMIT 1",
                (self.area.pnr["locator"],),
            ).fetchone()
            if r:
                return r["ticket_number"]
        return None

    def _cmd_twd(self, up: str) -> tuple[str, bool]:
        tkt_no = self._resolve_ticket_arg(up)
        if not tkt_no:
            return "NO TICKET SPECIFIED (USE TWD/TKT<13DIGITS> OR TWD/L<line>)", False
        row = self.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone()
        if not row:
            return f"TICKET NOT FOUND: {tkt_no}", False
        coupons = self.db.conn.execute(
            "SELECT * FROM ticket_coupons WHERE ticket_number=? ORDER BY coupon_num", (tkt_no,)
        ).fetchall()
        taxes = json.loads(row["taxes_json"])
        self.area.last_ticket = tkt_no
        comm_disp = str(row["commission"])
        if not comm_disp.upper().endswith(("A", "%")):
            comm_disp += "%"
        lines = [
            f"** E-TICKET DISPLAY  TKT-{row['ticket_number']}  [{row['status']}]",
            f"  LOCATOR : {row['locator']}   OFFICE: {row['office_id']}   SIGN: {row['agent_sine']}   DATE: {row['issue_date']}",
            f"  PASSNGR : {row['pax_name']}   VAL CARRIER: {row['validating_carrier']}",
            f"  FOP     : {row['fop']}   COMM: {comm_disp}   TOUR: {row['tour_code'] or '-'}",
            f"  ENDORSE : {row['endorsement']}",
            "  --- COUPONS ---",
            "  CPN  FLT      CLS  DATE   OD      DEP   FB          BAG  ST",
        ]
        for c in coupons:
            lines.append(
                f"   {c['coupon_num']}   {c['airline']}{c['flight_num']:<5}  {c['rbd']}    {c['dep_date']:<5}  {c['origin']}{c['dest']}  {c['dep_time']:<4}  {c['fare_basis']:<10}  {c['baggage']:<3}  {c['status']}"
            )
        lines.append(f"  BASE    : {row['currency']} {row['base_fare']:,.0f}")
        lines.append(f"  TAXES   : {row['currency']} {row['total_tax']:,.0f}  ({', '.join(f'{k}:{v:,.0f}' for k,v in taxes.items())})")
        lines.append(f"  TOTAL   : {row['currency']} {row['total_amount']:,.0f}")
        lines.append(f"  FCALC   : {row['fare_calc']}")
        return "\n".join(lines), True

    def _cmd_itr(self) -> tuple[str, bool]:
        pnr = self.area.pnr
        if not pnr.get("locator"):
            return "RETRIEVE OR SAVE A PNR FIRST", False
        tickets = self.db.conn.execute(
            "SELECT * FROM tickets WHERE locator=? ORDER BY ticket_number", (pnr["locator"],)
        ).fetchall()
        lines = [
            "========================================================================",
            f"  ELECTRONIC TICKET ITINERARY RECEIPT   BOOKING REF: {pnr['locator']}",
            f"  ISSUING OFFICE: {self.config.office_id}   DATE: {format_gds_date(today_ref(), True)}",
            "========================================================================",
        ]
        for t in tickets:
            lines.append(f"  PASSENGER: {t['pax_name']}    E-TICKET: {t['ticket_number']} [{t['status']}]")
        for s in pnr["segments"]:
            if s.get("kind") == "AIR":
                lines.append(
                    f"  {s['airline']}{s['flight_num']:<4}  {s['dep_date']}  {s['origin']}({s.get('origin_terminal','')}) -> {s['dest']}({s.get('dest_terminal','')})  "
                    f"DEP {s['dep_time']} ARR {s['arr_time']}  CLS {s['rbd']}  EQP {s.get('equipment','')}"
                )
        if tickets:
            tot = sum(float(t["total_amount"]) for t in tickets)
            lines.append(f"  TOTAL PAID: {tickets[0]['currency']} {tot:,.0f}  (FOP: {tickets[0]['fop']})")
        return "\n".join(lines), True

    def _cmd_void(self, up: str) -> tuple[str, bool]:
        tkt_no = self._resolve_ticket_arg(up)
        if not tkt_no:
            return "SPECIFY TICKET TO VOID (E.G. TRDC/TKT1762400000001)", False
        row = self.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone()
        if not row:
            return f"TICKET NOT FOUND: {tkt_no}", False
        if row["status"] != "OPEN":
            return f"TICKET {tkt_no} CANNOT BE VOIDED (STATUS: {row['status']})", False
        now = utc_now_iso()
        self.db.conn.execute("UPDATE tickets SET status='VOID', updated_at=? WHERE ticket_number=?", (now, tkt_no))
        self.db.conn.execute("UPDATE ticket_coupons SET status='V' WHERE ticket_number=?", (tkt_no,))
        self.db.conn.execute(
            "INSERT INTO sales_journal (office_id, agent_sine, trans_type, ticket_number, locator, pax_name, fop, base_fare, tax_amount, total_amount, commission, currency, trans_date, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self.config.office_id, self.config.agent_sine, "CANX", tkt_no, row["locator"],
                row["pax_name"], row["fop"], -float(row["base_fare"]), -float(row["total_tax"]),
                -float(row["total_amount"]), 0.0, row["currency"], format_gds_date(today_ref(), True), now,
            ),
        )
        self.db.conn.commit()
        updated = dict(self.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone())
        updated["coupons"] = [dict(c) for c in self.db.conn.execute("SELECT * FROM ticket_coupons WHERE ticket_number=?", (tkt_no,)).fetchall()]
        self.db.write_ticket_snapshot(tkt_no, updated)
        return f"OK - E-TICKET {tkt_no} VOIDED (COUPONS SET TO V, LOGGED IN SALES JOURNAL)", True

    def _cmd_refund(self, up: str) -> tuple[str, bool]:
        if up == "TRFP":
            calc = self.area.last_refund_calc
            if not calc:
                return "RUN TRF FIRST TO CALCULATE REFUND", False
            now = utc_now_iso()
            tkt_no = calc["ticket_number"]
            self.db.conn.execute("UPDATE tickets SET status='REFUNDED', updated_at=? WHERE ticket_number=?", (now, tkt_no))
            self.db.conn.execute("UPDATE ticket_coupons SET status='R' WHERE ticket_number=?", (tkt_no,))
            self.db.conn.execute(
                "INSERT INTO refunds (ticket_number, locator, refund_date, fare_paid, fare_used, penalty, tax_refund, net_refund, currency, fop, status, agent_sine, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    tkt_no, calc["locator"], format_gds_date(today_ref(), True),
                    calc["fare_paid"], 0.0, calc["penalty"], calc["tax_refund"], calc["net_refund"],
                    calc["currency"], calc["fop"], "COMPLETED", self.config.agent_sine, now,
                ),
            )
            self.db.conn.execute(
                "INSERT INTO sales_journal (office_id, agent_sine, trans_type, ticket_number, locator, pax_name, fop, base_fare, tax_amount, total_amount, commission, currency, trans_date, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.config.office_id, self.config.agent_sine, "RFND", tkt_no, calc["locator"],
                    calc["pax_name"], calc["fop"], -calc["net_refund"], 0.0, -calc["net_refund"],
                    0.0, calc["currency"], format_gds_date(today_ref(), True), now,
                ),
            )
            self.db.conn.commit()
            self.area.last_refund_calc = None
            return f"OK - REFUND PROCESSED FOR {tkt_no}: NET REFUND {calc['currency']} {calc['net_refund']:,.0f}", True

        tkt_no = self._resolve_ticket_arg(up)
        if not tkt_no:
            return "SPECIFY TICKET FOR TRF (E.G. TRF/TKT1762400000001)", False
        row = self.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone()
        if not row:
            return f"TICKET NOT FOUND: {tkt_no}", False
        if row["status"] != "OPEN":
            return f"TICKET {tkt_no} STATUS IS {row['status']} - CANNOT REFUND", False
        fare_paid = float(row["base_fare"])
        tax_ref = float(row["total_tax"])
        penalty = round(min(fare_paid, convert_amount(self.db, 2500.0, "INR", row["currency"])), 0)
        net = max(0.0, round(fare_paid - penalty + tax_ref, 2))
        self.area.last_refund_calc = {
            "ticket_number": tkt_no, "locator": row["locator"], "pax_name": row["pax_name"],
            "fare_paid": fare_paid, "penalty": penalty, "tax_refund": tax_ref, "net_refund": net,
            "currency": row["currency"], "fop": row["fop"],
        }
        return (
            f"** REFUND RECORD DISPLAY - {tkt_no}\n"
            f"  FARE PAID  : {row['currency']} {fare_paid:,.0f}\n"
            f"  TAX REFUND : {row['currency']} {tax_ref:,.0f}\n"
            f"  PENALTY    : {row['currency']} {penalty:,.0f}\n"
            f"  NET REFUND : {row['currency']} {net:,.0f}\n"
            f"  (TYPE TRFP TO CONFIRM AND SAVE REFUND)"
        ), True

    def _cmd_sales_report(self, up: str) -> tuple[str, bool]:
        rows = self.db.conn.execute(
            "SELECT * FROM sales_journal ORDER BY id DESC LIMIT 40"
        ).fetchall()
        if not rows:
            return "SALES JOURNAL EMPTY - NO TICKETS ISSUED YET", True
        if up.startswith("TJD"):
            totals: dict[str, float] = {}
            counts: dict[str, int] = {}
            for r in rows:
                t = r["trans_type"]
                counts[t] = counts.get(t, 0) + 1
                totals[t] = totals.get(t, 0.0) + float(r["total_amount"])
            lines = [f"** DAILY SALES SUMMARY - OFFICE {self.config.office_id}"]
            for k in sorted(counts):
                lines.append(f"  {k:<6}  COUNT: {counts[k]:>3}   NET AMOUNT: {totals[k]:>12,.0f}")
            return "\n".join(lines), True
        lines = [
            f"** TICKET JOURNAL QUERY (TJQ) - {self.config.office_id}",
            "  TYPE  TICKET NUMBER  LOC     PASSENGER              DATE     AMOUNT      FOP",
        ]
        for r in rows:
            lines.append(
                f"  {r['trans_type']:<4}  {r['ticket_number']:<13}  {r['locator']:<6}  {r['pax_name'][:20]:<20}  {r['trans_date']:<7}  {r['total_amount']:>10,.0f}  {r['fop'][:15]}"
            )
        return self._set_paged(lines), True

    # ------------------------------------------------------------------
    # Queues
    # ------------------------------------------------------------------

    def _cmd_queue(self, up: str) -> tuple[str, bool]:
        if up in {"QT", "QTQ"}:
            queues = self.db.conn.execute("SELECT * FROM queues ORDER BY queue_num, category").fetchall()
            lines = [f"** QUEUE SUMMARY - {self.config.office_id}"]
            for q in queues:
                cnt = self.db.conn.execute(
                    "SELECT COUNT(*) AS c FROM queue_items WHERE queue_num=? AND category=? AND status='ACTIVE'",
                    (q["queue_num"], q["category"]),
                ).fetchone()["c"]
                if up == "QTQ" and cnt == 0:
                    continue
                lines.append(f"  Q{q['queue_num']:<2} C{q['category']}  {q['name']:<26}  TTL: {cnt}")
            return "\n".join(lines), True

        if up.startswith("QE"):
            loc = self.area.pnr.get("locator")
            if not loc:
                return "SAVE OR RETRIEVE A PNR FIRST BEFORE QE", False
            m = re.match(r"QE\s*(\d+)(?:C(\d+))?", up)
            if not m:
                return "USE QE<QUEUE>[C<CAT>] E.G. QE8 OR QE30C0", False
            qn = int(m.group(1))
            cat = int(m.group(2) or 0)
            self.db.conn.execute(
                "INSERT OR IGNORE INTO queues (queue_num, category, name) VALUES (?,?,?)",
                (qn, cat, f"QUEUE {qn}"),
            )
            self.db.conn.execute(
                "INSERT INTO queue_items (queue_num, category, locator, reason, added_by, added_at, status) VALUES (?,?,?,?,?,?,?)",
                (qn, cat, loc, "MANUAL QE", self.config.agent_sine, utc_now_iso(), "ACTIVE"),
            )
            self.db.conn.commit()
            return f"ON QUEUE {self.config.office_id} Q{qn}C{cat} - {loc}", True

        if up.startswith("QS"):
            m = re.match(r"QS\s*(\d+)(?:C(\d+))?", up)
            if not m:
                return "USE QS<QUEUE>[C<CAT>] E.G. QS0 OR QS8C0", False
            qn = int(m.group(1))
            cat = int(m.group(2) or 0)
            items = [
                dict(r)
                for r in self.db.conn.execute(
                    "SELECT * FROM queue_items WHERE queue_num=? AND category=? AND status='ACTIVE' ORDER BY id ASC",
                    (qn, cat),
                ).fetchall()
            ]
            if not items:
                return f"QUEUE Q{qn}C{cat} IS EMPTY", True
            self.area.active_queue = (qn, cat)
            self.area.queue_items = items
            self.area.queue_idx = 0
            self._load_pnr_into_area(items[0]["locator"])
            return f"** ENTERED Q{qn}C{cat} (ITEM 1/{len(items)})\n" + self._render_pnr("ALL"), True

        if up.startswith("QR"):
            m = re.match(r"QR\s*(\d+)(?:C(\d+))?", up)
            if m and self.area.pnr.get("locator"):
                self.db.conn.execute(
                    "UPDATE queue_items SET status='REMOVED' WHERE queue_num=? AND category=? AND locator=?",
                    (int(m.group(1)), int(m.group(2) or 0), self.area.pnr["locator"]),
                )
                self.db.conn.commit()
                return f"REMOVED {self.area.pnr['locator']} FROM Q{m.group(1)}C{m.group(2) or 0}", True
            return "USE QR<Q> WITH ACTIVE PNR", False

        if self.area.active_queue is None:
            return "NOT CURRENTLY IN A QUEUE (USE QS0)", False
        qn, cat = self.area.active_queue
        if up == "QI":
            self.area.active_queue = None
            self.area.queue_items = []
            return f"IGNORED AND EXITED Q{qn}C{cat}", True
        if up == "QU":
            return self._render_pnr("ALL"), True
        if up == "QX":
            cur = self.area.queue_items[self.area.queue_idx]
            self.db.conn.execute("UPDATE queue_items SET status='REMOVED' WHERE id=?", (cur["id"],))
            self.db.conn.commit()
            self.area.active_queue = None
            return f"REMOVED {cur['locator']} AND EXITED Q{qn}C{cat}", True
        if up == "QN":
            cur = self.area.queue_items[self.area.queue_idx]
            self.db.conn.execute("UPDATE queue_items SET status='REMOVED' WHERE id=?", (cur["id"],))
            self.db.conn.commit()
        # QN and QD advance
        self.area.queue_idx += 1
        if self.area.queue_idx >= len(self.area.queue_items):
            self.area.active_queue = None
            self.area.queue_items = []
            return f"END OF QUEUE Q{qn}C{cat}", True
        nxt = self.area.queue_items[self.area.queue_idx]
        self._load_pnr_into_area(nxt["locator"])
        return f"** Q{qn}C{cat} ITEM {self.area.queue_idx + 1}/{len(self.area.queue_items)}\n" + self._render_pnr("ALL"), True

    # ------------------------------------------------------------------
    # Customer Profiles
    # ------------------------------------------------------------------

    def _cmd_profile(self, raw: str, up: str) -> tuple[str, bool]:
        if up == "PL":
            rows = self.db.conn.execute("SELECT * FROM profiles ORDER BY created_at DESC LIMIT 50").fetchall()
            if not rows:
                return "NO SAVED PROFILES (USE PC TO CREATE FROM ACTIVE PNR)", True
            lines = ["** SAVED PROFILES:"]
            for r in rows:
                lines.append(f"  {r['profile_id']}  {r['name']:<24}  {r['email'] or '-':<24}  {r['phone'] or '-'}")
            return self._set_paged(lines), True

        if up.startswith("PD"):
            q = up[2:].lstrip(" /").strip()
            if not q:
                return "USE PD P0001 OR PD/SURNAME", False
            row = self.db.conn.execute(
                "SELECT * FROM profiles WHERE profile_id=? OR UPPER(name) LIKE ? LIMIT 1", (q, f"%{q}%")
            ).fetchone()
            if not row:
                return f"PROFILE NOT FOUND: {q}", False
            return (
                f"** PROFILE {row['profile_id']} ({row['profile_type']})\n"
                f"  NAME    : {row['name']}\n"
                f"  PHONE   : {row['phone'] or '-'}   MOBILE: {row['mobile'] or '-'}\n"
                f"  EMAIL   : {row['email'] or '-'}\n"
                f"  PASSPORT: {row['passport_no'] or '-'}  EXP:{row['passport_expiry'] or '-'}  NAT:{row['nationality'] or '-'}\n"
                f"  FFN     : {row['ffn_carrier'] or '-'}-{row['ffn_number'] or '-'}   MEAL: {row['meal_pref'] or '-'}"
            ), True

        if up == "PC" or up.startswith("PC "):
            cnt = self.db.conn.execute("SELECT COUNT(*) AS c FROM profiles").fetchone()["c"]
            pid = f"P{cnt + 1:04d}"
            now = utc_now_iso()
            if up == "PC":
                if not self.area.pnr["passengers"]:
                    return "LOAD A PNR OR USE PC SURNAME/FIRSTNAME/EMAIL/PHONE", False
                p = self.area.pnr["passengers"][0]
                name = f"{p['surname']}/{p['first_name']} {p.get('title','')}".strip()
                phone = next((e["content"] for e in self.area.pnr["elements"] if e["elem_type"] == "AP"), "")
                mobile = next((e["content"] for e in self.area.pnr["elements"] if e["elem_type"] == "APM"), "")
                email = next((e["content"] for e in self.area.pnr["elements"] if e["elem_type"] == "APE"), "")
                ffn = next((e["content"] for e in self.area.pnr["elements"] if e["elem_type"] == "FFN"), "")
                fc, fn = ffn.split("-", 1) if "-" in ffn else ("", "")
                self.db.conn.execute(
                    "INSERT INTO profiles (profile_id, name, phone, mobile, email, ffn_carrier, ffn_number, raw_elements_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (pid, name, phone, mobile, email, fc, fn, json.dumps(self.area.pnr["elements"]), now, now),
                )
            else:
                parts = [x.strip() for x in raw[2:].strip().split("/")]
                name = (parts[0] + ("/" + parts[1] if len(parts) > 1 and "@" not in parts[1] and not parts[1].isdigit() else "")).upper()
                email = next((x for x in parts if "@" in x), "")
                phone = next((x for x in parts if any(ch.isdigit() for ch in x) and "@" not in x), "")
                self.db.conn.execute(
                    "INSERT INTO profiles (profile_id, name, phone, email, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                    (pid, name, phone, email, now, now),
                )
            self.db.conn.commit()
            return f"PROFILE CREATED: {pid} - {name}", True

        if up.startswith("PT "):
            pid = up[3:].strip()
            row = self.db.conn.execute("SELECT * FROM profiles WHERE profile_id=?", (pid,)).fetchone()
            if not row:
                return f"PROFILE NOT FOUND: {pid}", False
            self._cmd_nm("NM1" + row["name"])
            if row["phone"]:
                self._add_element("AP", row["phone"], f"AP {row['phone']}")
            if row["mobile"]:
                self._add_element("APM", row["mobile"], f"APM {row['mobile']}")
            if row["email"]:
                self._add_element("APE", row["email"], f"APE {row['email']}")
            if row["ffn_carrier"] and row["ffn_number"]:
                self._add_element("FFN", f"{row['ffn_carrier']}-{row['ffn_number']}", f"FFN {row['ffn_carrier']}-{row['ffn_number']}")
            return f"TRANSFERRED PROFILE {pid} ({row['name']}) INTO ACTIVE PNR", True

        return "CHECK PROFILE COMMAND (PL, PD, PC, PT)", False

    # ------------------------------------------------------------------
    # Flightradar24 Official API Integration
    # ------------------------------------------------------------------

    def _cmd_fr24(self, raw: str) -> tuple[str, bool]:
        parts = raw.split()
        sub = parts[1].upper() if len(parts) > 1 else "STATUS"

        if sub == "STATUS":
            fc = self.db.conn.execute("SELECT COUNT(*) FROM fr24_flights").fetchone()[0]
            tc = self.db.conn.execute("SELECT COUNT(*) FROM fr24_tracks").fetchone()[0]
            rc = self.db.conn.execute("SELECT COUNT(*) FROM fr24_raw_responses").fetchone()[0]
            return (
                f"** FLIGHTRADAR24 API STATUS\n"
                f"  ENDPOINT   : {self.config.fr24_base_url}\n"
                f"  MODE       : {self.config.fr24_env.upper()}  (KEY: {mask_secret(self.config.fr24_api_key)})\n"
                f"  CACHED DB  : {fc} flights | {tc} track pts | {rc} raw API responses\n"
                f"  NOTE       : Official FR24 API v1 supplies public flight/route/airport/airline data only.\n"
                f"               PNR, ticket, and customer records are created and stored locally in SQLite."
            ), True

        if sub == "KEY":
            if len(parts) < 3:
                return "USE FR24 KEY <your_official_fr24_api_key>", False
            key = parts[2].strip()
            self.config.fr24_api_key = key
            save_env_values({"FR24_API_KEY": key}, self.config.env_path)
            return f"FR24 API KEY SAVED TO LOCAL .env ({mask_secret(key)})", True

        if sub == "ENV":
            if len(parts) < 3 or parts[2].lower() not in {"sandbox", "live"}:
                return "USE FR24 ENV sandbox OR FR24 ENV live", False
            env = parts[2].lower()
            self.config.fr24_env = env
            save_env_values({"FR24_ENV": env}, self.config.env_path)
            return f"FR24 ENVIRONMENT SET TO {env.upper()}", True

        if sub == "IMPORT":
            if len(parts) < 3:
                return "USE FR24 IMPORT <path_to_json>", False
            try:
                res = self.fr24.import_json_file(" ".join(parts[2:]))
                return f"FR24 JSON IMPORTED: {res['flights']} flights, {res['tracks']} track pts, {res['airports']} airports, {res['airlines']} airlines", True
            except Exception as exc:
                return f"FR24 IMPORT ERROR: {exc}", False

        if not self.fr24.configured:
            return (
                "FR24_API_KEY NOT SET - RUNNING IN OFFLINE MODE (SIM + CACHE).\n"
                "Set your official key with: FR24 KEY <token>  (and FR24 ENV sandbox|live)\n"
                "Or import a saved JSON dump with: FR24 IMPORT <file.json>"
            ), False

        try:
            if sub == "USAGE":
                data = self.fr24.fetch_usage()
                return "** FR24 API USAGE:\n" + json.dumps(data, indent=2), True
            if sub == "AIRPORT" and len(parts) >= 3:
                data = self.fr24.fetch_airport(parts[2])
                return f"** FR24 AIRPORT {parts[2].upper()} CACHED:\n" + json.dumps(data, indent=2)[:1500], True
            if sub == "AIRLINE" and len(parts) >= 3:
                data = self.fr24.fetch_airline(parts[2])
                return f"** FR24 AIRLINE {parts[2].upper()} CACHED:\n" + json.dumps(data, indent=2)[:1500], True
            if sub == "LIVE":
                arg = parts[2].upper() if len(parts) >= 3 else ""
                if "," in arg:
                    items = self.fr24.fetch_live_positions(bounds=arg)
                elif "-" in arg:
                    items = self.fr24.fetch_live_positions(routes=arg)
                elif arg:
                    items = self.fr24.fetch_live_positions(flights=arg)
                else:
                    items = self.fr24.fetch_live_positions(limit=20)
                lines = [f"** FR24 LIVE POSITIONS ({len(items)}) - CACHED LOCALLY:"]
                for it in items[:20]:
                    flt = str(it.get("flight") or "-")
                    cs = str(it.get("callsign") or "-")
                    label = f"{flt}/{cs}" if cs != "-" and cs != flt else flt
                    lines.append(
                        f"  {str(it.get('fr24_id','')):<10}  {label:<15}  "
                        f"{str(it.get('orig_iata','---'))}->{str(it.get('dest_iata','---'))}  {str(it.get('type','---')):<4}  "
                        f"ALT:{str(it.get('alt','-')):<6} GS:{str(it.get('gspeed','-')):<4} REG:{it.get('reg','-')}"
                    )
                return self._set_paged(lines), True
            if sub == "SUMMARY":
                arg = parts[2].upper() if len(parts) >= 3 else ""
                if "-" in arg:
                    items = self.fr24.fetch_flight_summary(routes=arg)
                elif arg:
                    items = self.fr24.fetch_flight_summary(flights=arg)
                else:
                    items = self.fr24.fetch_flight_summary(limit=20)
                lines = [f"** FR24 FLIGHT SUMMARIES ({len(items)}) - MERGED INTO SCHEDULES:"]
                for it in items[:20]:
                    lines.append(
                        f"  {str(it.get('fr24_id','')):<10}  {str(it.get('flight') or it.get('callsign') or '-'):<8}  "
                        f"{str(it.get('orig_iata','---'))}->{str(it.get('dest_iata','---'))}  {str(it.get('datetime_takeoff',''))[:16]}  REG:{it.get('reg','-')}"
                    )
                return self._set_paged(lines), True
            if sub == "TRACK" and len(parts) >= 3:
                pts = self.fr24.fetch_flight_tracks(parts[2])
                return f"** FR24 TRACKS FOR {parts[2]}: {len(pts)} WAYPOINTS SAVED TO LOCAL DB", True
            if sub == "SYNC" and len(parts) >= 3:
                pair = parts[2].upper().replace("-", "")
                if len(pair) != 6:
                    return "USE FR24 SYNC DELDXB OR FR24 SYNC DEL-DXB", False
                res = self.fr24.sync_route(pair[:3], pair[3:])
                msg = f"** FR24 SYNC {res['route']}: {res['live_count']} LIVE, {res['summary_count']} SUMMARY FLIGHTS CACHED"
                if res["errors"]:
                    msg += "\n  WARNINGS: " + "; ".join(res["errors"])
                return msg, True
        except FR24Error as exc:
            return f"FR24 ERROR: {exc}", False

        return "CHECK FR24 COMMAND (TYPE HE FR24)", False

    # ------------------------------------------------------------------
    # Local Database Inspection / Export / Backup
    # ------------------------------------------------------------------

    def _cmd_db(self, raw: str) -> tuple[str, bool]:
        parts = raw.split()
        sub = parts[1].upper() if len(parts) > 1 else "STATUS"

        if sub == "PATH":
            return (
                f"DB FILE     : {self.config.db_path}\n"
                f"PNR JSON    : {self.config.pnrs_dir}\n"
                f"TICKET JSON : {self.config.tickets_dir}\n"
                f"EXPORTS     : {self.config.exports_dir}\n"
                f"BACKUPS     : {self.config.backups_dir}"
            ), True

        if sub == "STATUS":
            counts = self.db.table_counts()
            total_bytes = self.config.db_path.stat().st_size if self.config.db_path.exists() else 0
            wal_path = self.config.db_path.with_name(self.config.db_path.name + "-wal")
            if wal_path.exists():
                total_bytes += wal_path.stat().st_size
            size_kb = total_bytes / 1024.0
            lines = [
                f"** LOCAL DATABASE STATUS  ({self.config.db_path}  -  {size_kb:,.1f} KB)",
            ]
            items = list(counts.items())
            for i in range(0, len(items), 2):
                k1, v1 = items[i]
                left = f"  {k1:<22}: {v1:>6}"
                right = f"  {items[i+1][0]:<22}: {items[i+1][1]:>6}" if i + 1 < len(items) else ""
                lines.append(left + right)
            return "\n".join(lines), True

        if sub == "LIST":
            if len(parts) < 3:
                return "TABLES: " + ", ".join(self.db.EXPORTABLE_TABLES), False
            tbl = parts[2].lower()
            if tbl not in self.db.EXPORTABLE_TABLES:
                return f"INVALID TABLE '{tbl}'. OPTIONS: {', '.join(self.db.EXPORTABLE_TABLES)}", False
            limit = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 25
            rows = [dict(r) for r in self.db.conn.execute(f"SELECT * FROM {tbl} LIMIT ?", (limit,)).fetchall()]
            if not rows:
                return f"TABLE '{tbl}' IS EMPTY", True
            lines = [f"** DB LIST {tbl} ({len(rows)} rows):"]
            for r in rows:
                summary = " | ".join(f"{k}={str(v)[:28]}" for k, v in list(r.items())[:6])
                lines.append("  " + summary)
            return self._set_paged(lines), True

        if sub == "SHOW" and len(parts) >= 3:
            data = self.db.load_pnr(parts[2])
            if not data:
                return f"PNR NOT FOUND: {parts[2].upper()}", False
            return self._set_paged(json.dumps(data, indent=2).splitlines()), True

        if sub == "EXPORT":
            fmt = parts[2].lower() if len(parts) >= 3 else "json"
            if fmt not in {"json", "csv"}:
                return "USE DB EXPORT JSON OR DB EXPORT CSV", False
            written = self.db.export_all(fmt)
            return f"** EXPORTED {len(written)} {fmt.upper()} FILE(S) TO:\n  {written[0].parent}", True

        if sub == "BACKUP":
            dest = self.db.backup_db()
            return f"** BACKUP CREATED:\n  {dest}", True

        return "CHECK DB COMMAND (STATUS, PATH, LIST, SHOW, EXPORT, BACKUP)", False

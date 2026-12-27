"""SQLite persistence layer storing all GDS, PNR, ticket, customer, and FR24 data locally."""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import secrets
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .extra_data import (
    ANCILLARY_CATALOG,
    CAR_COMPANIES,
    CAR_LOCATIONS,
    EMD_READY_CARRIERS,
    HOTEL_CHAINS,
    HOTELS,
    INTERLINE_AGREEMENTS,
)

SCHEMA_VERSION = "2"

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS airports (
    iata TEXT PRIMARY KEY,
    icao TEXT,
    name TEXT,
    city TEXT,
    country TEXT,
    country_code TEXT,
    lat REAL,
    lon REAL,
    elevation_ft INTEGER,
    timezone TEXT,
    source TEXT DEFAULT 'SIM',
    raw_json TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS airlines (
    iata TEXT PRIMARY KEY,
    icao TEXT,
    name TEXT,
    callsign TEXT,
    country TEXT,
    prefix TEXT,
    alliance TEXT,
    source TEXT DEFAULT 'SIM',
    raw_json TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS countries (
    code TEXT PRIMARY KEY,
    name TEXT,
    currency TEXT,
    region TEXT
);

CREATE TABLE IF NOT EXISTS us_states (
    code TEXT PRIMARY KEY,
    name TEXT
);

CREATE TABLE IF NOT EXISTS aircraft (
    iata TEXT PRIMARY KEY,
    icao TEXT,
    name TEXT,
    manufacturer TEXT,
    capacity INTEGER,
    cabin_config TEXT,
    seat_layout TEXT,
    range_km INTEGER
);

CREATE TABLE IF NOT EXISTS mct_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    airport TEXT,
    arr_type TEXT,
    dep_type TEXT,
    arr_carrier TEXT,
    dep_carrier TEXT,
    minutes INTEGER,
    UNIQUE(airport, arr_type, dep_type, arr_carrier, dep_carrier)
);

CREATE TABLE IF NOT EXISTS currency_rates (
    code TEXT PRIMARY KEY,
    name TEXT,
    rate_to_usd REAL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS timatic_rules (
    country_code TEXT PRIMARY KEY,
    country_name TEXT,
    passport_req TEXT,
    visa_req TEXT,
    health_req TEXT,
    currency_info TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    airline TEXT NOT NULL,
    flight_num TEXT NOT NULL,
    callsign TEXT,
    origin TEXT NOT NULL,
    dest TEXT NOT NULL,
    dep_time TEXT NOT NULL,
    arr_time TEXT NOT NULL,
    day_offset INTEGER DEFAULT 0,
    days_of_week TEXT DEFAULT '1234567',
    equipment TEXT DEFAULT '320',
    duration_min INTEGER DEFAULT 120,
    distance_km INTEGER DEFAULT 1000,
    stops INTEGER DEFAULT 0,
    origin_terminal TEXT DEFAULT '',
    dest_terminal TEXT DEFAULT '',
    meal TEXT DEFAULT 'M',
    booking_classes_json TEXT,
    source TEXT DEFAULT 'SIM',
    fr24_id TEXT,
    registration TEXT,
    updated_at TEXT,
    UNIQUE(airline, flight_num, origin, dest, dep_time)
);

CREATE TABLE IF NOT EXISTS inventory (
    flight_key TEXT PRIMARY KEY,
    rbd_counts_json TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS fares (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origin TEXT NOT NULL,
    dest TEXT NOT NULL,
    carrier TEXT NOT NULL,
    fare_basis TEXT NOT NULL,
    rbd TEXT NOT NULL,
    cabin TEXT NOT NULL,
    ow_rt TEXT DEFAULT 'OW',
    base_amount REAL NOT NULL,
    currency TEXT DEFAULT 'INR',
    min_stay TEXT DEFAULT '-',
    max_stay TEXT DEFAULT '12M',
    refundable INTEGER DEFAULT 0,
    change_fee REAL DEFAULT 0,
    baggage TEXT DEFAULT '1PC',
    rules_text TEXT,
    valid_from TEXT,
    valid_to TEXT,
    UNIQUE(origin, dest, carrier, fare_basis)
);

CREATE TABLE IF NOT EXISTS fr24_flights (
    fr24_id TEXT PRIMARY KEY,
    flight TEXT,
    callsign TEXT,
    hex TEXT,
    registration TEXT,
    aircraft_type TEXT,
    orig_iata TEXT,
    orig_icao TEXT,
    dest_iata TEXT,
    dest_icao TEXT,
    operating_as TEXT,
    painted_as TEXT,
    lat REAL,
    lon REAL,
    track INTEGER,
    alt INTEGER,
    gspeed INTEGER,
    vspeed INTEGER,
    squawk TEXT,
    eta TEXT,
    datetime_takeoff TEXT,
    datetime_landed TEXT,
    flight_time INTEGER,
    actual_distance REAL,
    source_env TEXT,
    raw_json TEXT,
    fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS fr24_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fr24_id TEXT NOT NULL,
    timestamp TEXT,
    lat REAL,
    lon REAL,
    alt INTEGER,
    gspeed INTEGER,
    vspeed INTEGER,
    track INTEGER,
    callsign TEXT,
    squawk TEXT,
    raw_json TEXT
);

CREATE TABLE IF NOT EXISTS fr24_raw_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    endpoint TEXT NOT NULL,
    params_json TEXT,
    source_env TEXT,
    http_status INTEGER,
    payload_json TEXT,
    fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS profiles (
    profile_id TEXT PRIMARY KEY,
    profile_type TEXT DEFAULT 'TRAVELLER',
    name TEXT NOT NULL,
    code TEXT,
    phone TEXT,
    mobile TEXT,
    email TEXT,
    address TEXT,
    company TEXT,
    passport_no TEXT,
    passport_expiry TEXT,
    nationality TEXT,
    dob TEXT,
    gender TEXT,
    ffn_carrier TEXT,
    ffn_number TEXT,
    meal_pref TEXT,
    seat_pref TEXT,
    notes TEXT,
    raw_elements_json TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT,
    surname TEXT NOT NULL,
    first_name TEXT NOT NULL,
    title TEXT DEFAULT '',
    pax_type TEXT DEFAULT 'ADT',
    dob TEXT DEFAULT '',
    gender TEXT DEFAULT '',
    nationality TEXT DEFAULT '',
    passport_no TEXT DEFAULT '',
    passport_expiry TEXT DEFAULT '',
    passport_country TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    mobile TEXT DEFAULT '',
    email TEXT DEFAULT '',
    address TEXT DEFAULT '',
    ffn_carrier TEXT DEFAULT '',
    ffn_number TEXT DEFAULT '',
    meal_pref TEXT DEFAULT '',
    seat_pref TEXT DEFAULT '',
    remarks TEXT DEFAULT '',
    source_locator TEXT DEFAULT '',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS pnrs (
    record_locator TEXT PRIMARY KEY,
    office_id TEXT,
    agent_sine TEXT,
    status TEXT DEFAULT 'ACTIVE',
    parent_locator TEXT,
    received_from TEXT,
    ticketing_status TEXT DEFAULT 'UNTICKETED',
    created_at TEXT,
    updated_at TEXT,
    raw_snapshot_json TEXT
);

CREATE TABLE IF NOT EXISTS pnr_passengers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT NOT NULL REFERENCES pnrs(record_locator) ON DELETE CASCADE,
    pax_num INTEGER NOT NULL,
    customer_id INTEGER,
    surname TEXT NOT NULL,
    first_name TEXT NOT NULL,
    title TEXT DEFAULT '',
    pax_type TEXT DEFAULT 'ADT',
    dob TEXT DEFAULT '',
    infant_name TEXT DEFAULT '',
    infant_dob TEXT DEFAULT '',
    raw_entry TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pnr_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT NOT NULL REFERENCES pnrs(record_locator) ON DELETE CASCADE,
    seg_num INTEGER NOT NULL,
    kind TEXT DEFAULT 'AIR',
    airline TEXT,
    flight_num TEXT,
    rbd TEXT,
    dep_date TEXT,
    origin TEXT,
    dest TEXT,
    dep_time TEXT,
    arr_time TEXT,
    day_offset INTEGER DEFAULT 0,
    status_code TEXT DEFAULT 'HK',
    seat_count INTEGER DEFAULT 1,
    equipment TEXT DEFAULT '',
    airline_locator TEXT DEFAULT '',
    meal TEXT DEFAULT '',
    stops INTEGER DEFAULT 0,
    origin_terminal TEXT DEFAULT '',
    dest_terminal TEXT DEFAULT '',
    duration_min INTEGER DEFAULT 0,
    fr24_id TEXT DEFAULT '',
    raw_entry TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pnr_elements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT NOT NULL REFERENCES pnrs(record_locator) ON DELETE CASCADE,
    line_num INTEGER NOT NULL,
    elem_type TEXT NOT NULL,
    pax_ref TEXT DEFAULT '',
    seg_ref TEXT DEFAULT '',
    content TEXT NOT NULL,
    raw_entry TEXT DEFAULT '',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS pnr_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT NOT NULL REFERENCES pnrs(record_locator) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    action TEXT NOT NULL,
    element_text TEXT NOT NULL,
    agent_sine TEXT,
    office_id TEXT,
    timestamp TEXT
);

CREATE TABLE IF NOT EXISTS tsts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT NOT NULL REFERENCES pnrs(record_locator) ON DELETE CASCADE,
    tst_num INTEGER NOT NULL,
    pax_refs_json TEXT,
    seg_refs_json TEXT,
    fare_basis_json TEXT,
    validating_carrier TEXT,
    base_fare REAL,
    currency TEXT,
    taxes_json TEXT,
    total_tax REAL,
    total_amount REAL,
    fare_calc TEXT,
    baggage TEXT,
    status TEXT DEFAULT 'ACTIVE',
    last_tkt_date TEXT,
    pricing_cmd TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_number TEXT PRIMARY KEY,
    airline_prefix TEXT,
    validating_carrier TEXT,
    locator TEXT,
    pax_num INTEGER,
    customer_id INTEGER,
    pax_name TEXT,
    issue_date TEXT,
    office_id TEXT,
    agent_sine TEXT,
    fop TEXT,
    commission TEXT,
    tour_code TEXT,
    endorsement TEXT,
    base_fare REAL,
    currency TEXT,
    taxes_json TEXT,
    total_tax REAL,
    total_amount REAL,
    fare_calc TEXT,
    status TEXT DEFAULT 'OPEN',
    raw_json TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS ticket_coupons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_number TEXT NOT NULL REFERENCES tickets(ticket_number) ON DELETE CASCADE,
    coupon_num INTEGER NOT NULL,
    seg_num INTEGER,
    airline TEXT,
    flight_num TEXT,
    origin TEXT,
    dest TEXT,
    dep_date TEXT,
    dep_time TEXT,
    rbd TEXT,
    fare_basis TEXT,
    baggage TEXT,
    status TEXT DEFAULT 'O',
    not_valid_before TEXT,
    not_valid_after TEXT
);

CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_number TEXT NOT NULL,
    locator TEXT,
    refund_date TEXT,
    fare_paid REAL,
    fare_used REAL,
    penalty REAL,
    tax_refund REAL,
    net_refund REAL,
    currency TEXT,
    fop TEXT,
    status TEXT DEFAULT 'COMPLETED',
    agent_sine TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS sales_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    office_id TEXT,
    agent_sine TEXT,
    trans_type TEXT,
    ticket_number TEXT,
    locator TEXT,
    pax_name TEXT,
    fop TEXT,
    base_fare REAL,
    tax_amount REAL,
    total_amount REAL,
    commission REAL,
    currency TEXT,
    trans_date TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS queues (
    queue_num INTEGER NOT NULL,
    category INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL,
    PRIMARY KEY(queue_num, category)
);

CREATE TABLE IF NOT EXISTS queue_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_num INTEGER NOT NULL,
    category INTEGER NOT NULL DEFAULT 0,
    locator TEXT NOT NULL,
    reason TEXT DEFAULT '',
    added_by TEXT DEFAULT '',
    added_at TEXT,
    status TEXT DEFAULT 'ACTIVE'
);

CREATE TABLE IF NOT EXISTS command_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    area TEXT,
    agent_sine TEXT,
    office_id TEXT,
    command TEXT NOT NULL,
    response_preview TEXT,
    ok INTEGER DEFAULT 1,
    executed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_schedules_route ON schedules(origin, dest);
CREATE INDEX IF NOT EXISTS idx_fr24_route ON fr24_flights(orig_iata, dest_iata);
CREATE INDEX IF NOT EXISTS idx_fr24_callsign ON fr24_flights(callsign);
CREATE INDEX IF NOT EXISTS idx_fr24_tracks_id ON fr24_tracks(fr24_id);
CREATE INDEX IF NOT EXISTS idx_pnr_pax_surname ON pnr_passengers(surname);
CREATE INDEX IF NOT EXISTS idx_customers_name ON customers(surname, first_name);
CREATE INDEX IF NOT EXISTS idx_tickets_locator ON tickets(locator);
CREATE INDEX IF NOT EXISTS idx_queue_items_q ON queue_items(queue_num, category, status);

CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT NOT NULL,
    suffix TEXT NOT NULL DEFAULT 'SU',
    display_name TEXT DEFAULT '',
    office_id TEXT DEFAULT '',
    password_hash TEXT DEFAULT '',
    password_salt TEXT DEFAULT '',
    created_at TEXT,
    last_login_at TEXT,
    PRIMARY KEY(agent_id, suffix)
);

CREATE TABLE IF NOT EXISTS tst_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT,
    tst_num INTEGER,
    action TEXT NOT NULL,
    details TEXT,
    agent_sine TEXT,
    office_id TEXT,
    timestamp TEXT
);

CREATE TABLE IF NOT EXISTS ticket_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_number TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT,
    agent_sine TEXT,
    office_id TEXT,
    timestamp TEXT
);

CREATE TABLE IF NOT EXISTS queue_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_num INTEGER NOT NULL,
    category INTEGER NOT NULL DEFAULT 0,
    office_id TEXT,
    sender TEXT,
    message_text TEXT NOT NULL,
    status TEXT DEFAULT 'ACTIVE',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS ancillary_catalog (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    carrier TEXT NOT NULL,
    ssr_code TEXT NOT NULL,
    rfisc TEXT NOT NULL,
    name TEXT NOT NULL,
    price_usd REAL NOT NULL,
    emd_type TEXT DEFAULT 'EMD-A',
    description TEXT,
    UNIQUE(carrier, ssr_code)
);

CREATE TABLE IF NOT EXISTS tsms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT,
    tsm_num INTEGER NOT NULL,
    carrier TEXT,
    ssr_code TEXT,
    rfisc TEXT,
    description TEXT,
    pax_ref TEXT DEFAULT 'P1',
    seg_ref TEXT DEFAULT '',
    emd_type TEXT DEFAULT 'EMD-A',
    base_amount REAL DEFAULT 0,
    currency TEXT DEFAULT 'USD',
    fop TEXT DEFAULT '',
    commission TEXT DEFAULT '0',
    status TEXT DEFAULT 'ACTIVE',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS emds (
    emd_number TEXT PRIMARY KEY,
    airline_prefix TEXT,
    validating_carrier TEXT,
    locator TEXT,
    tsm_num INTEGER,
    pax_name TEXT,
    ssr_code TEXT,
    rfisc TEXT,
    description TEXT,
    emd_type TEXT DEFAULT 'EMD-A',
    amount REAL,
    currency TEXT,
    fop TEXT,
    status TEXT DEFAULT 'OPEN',
    issue_date TEXT,
    office_id TEXT,
    agent_sine TEXT,
    raw_json TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS interline_agreements (
    validating_carrier TEXT NOT NULL,
    partner_carrier TEXT NOT NULL,
    flags TEXT NOT NULL,
    PRIMARY KEY(validating_carrier, partner_carrier)
);

CREATE TABLE IF NOT EXISTS emd_ready_carriers (
    country_code TEXT NOT NULL,
    carrier TEXT NOT NULL,
    emd_a INTEGER DEFAULT 1,
    emd_s INTEGER DEFAULT 1,
    notes TEXT,
    PRIMARY KEY(country_code, carrier)
);

CREATE TABLE IF NOT EXISTS hotel_chains (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    group_brand TEXT,
    policy_summary TEXT
);

CREATE TABLE IF NOT EXISTS hotels (
    property_code TEXT PRIMARY KEY,
    chain_code TEXT NOT NULL,
    city_code TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT,
    phone TEXT,
    rating TEXT,
    amenities TEXT,
    rate_bar REAL,
    rate_cor REAL,
    rate_gov REAL,
    rate_pkg REAL,
    currency TEXT,
    cancel_policy TEXT
);

CREATE TABLE IF NOT EXISTS hotel_bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT,
    conf_code TEXT NOT NULL,
    property_code TEXT NOT NULL,
    property_name TEXT,
    chain_code TEXT,
    city_code TEXT,
    check_in TEXT,
    nights INTEGER,
    rooms INTEGER DEFAULT 1,
    rate_code TEXT DEFAULT 'BAR',
    rate_per_night REAL,
    total_amount REAL,
    currency TEXT,
    guarantee TEXT DEFAULT '',
    deposit TEXT DEFAULT '',
    special_request TEXT DEFAULT '',
    status TEXT DEFAULT 'HK',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS car_companies (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT,
    coverage_info TEXT,
    equipment_info TEXT,
    policy_summary TEXT
);

CREATE TABLE IF NOT EXISTS car_locations (
    loc_code TEXT PRIMARY KEY,
    company_code TEXT NOT NULL,
    airport_code TEXT NOT NULL,
    name TEXT,
    address TEXT,
    hours TEXT,
    phone TEXT,
    tax_pct REAL DEFAULT 10.0,
    surcharge REAL DEFAULT 20.0,
    coverage_rate REAL DEFAULT 18.0,
    currency TEXT DEFAULT 'USD',
    vehicles_json TEXT
);

CREATE TABLE IF NOT EXISTS car_bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    locator TEXT,
    conf_code TEXT NOT NULL,
    loc_code TEXT NOT NULL,
    company_code TEXT,
    pickup_city TEXT,
    dropoff_city TEXT,
    pickup_date TEXT,
    days INTEGER,
    arr_times TEXT,
    sipp_code TEXT,
    rate_per_day REAL,
    total_amount REAL,
    currency TEXT,
    corp_discount TEXT DEFAULT '',
    guarantee TEXT DEFAULT '',
    equipment TEXT DEFAULT '',
    status TEXT DEFAULT 'HK',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS car_vouchers (
    voucher_number TEXT PRIMARY KEY,
    locator TEXT,
    seg_num INTEGER,
    conf_code TEXT,
    company_code TEXT,
    value_type TEXT DEFAULT 'FC',
    amount REAL,
    currency TEXT,
    issue_date TEXT,
    office_id TEXT,
    agent_sine TEXT,
    raw_json TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS print_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT,
    file_path TEXT,
    office_id TEXT,
    agent_sine TEXT,
    created_at TEXT
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LocalDB:
    """Thread-safe-enough single-process SQLite storage manager."""

    EXPORTABLE_TABLES = [
        "pnrs",
        "pnr_passengers",
        "pnr_segments",
        "pnr_elements",
        "pnr_history",
        "customers",
        "profiles",
        "tsts",
        "tickets",
        "ticket_coupons",
        "refunds",
        "sales_journal",
        "queues",
        "queue_items",
        "schedules",
        "inventory",
        "fares",
        "airports",
        "airlines",
        "aircraft",
        "fr24_flights",
        "fr24_tracks",
        "fr24_raw_responses",
        "command_log",
        "agents",
        "tst_history",
        "ticket_history",
        "queue_messages",
        "ancillary_catalog",
        "tsms",
        "emds",
        "interline_agreements",
        "emd_ready_carriers",
        "hotel_chains",
        "hotels",
        "hotel_bookings",
        "car_companies",
        "car_locations",
        "car_bookings",
        "car_vouchers",
        "print_jobs",
    ]

    def __init__(self, config: Config):
        self.config = config
        self.config.ensure_dirs()
        self.conn = sqlite3.connect(str(config.db_path))
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA_SQL)
        now = utc_now_iso()
        self.conn.execute(
            "INSERT OR IGNORE INTO meta (key, value, updated_at) VALUES (?, ?, ?)",
            ("schema_version", SCHEMA_VERSION, now),
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO meta (key, value, updated_at) VALUES (?, ?, ?)",
            ("office_id", self.config.office_id, now),
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO hotel_chains (code, name, group_brand, policy_summary) VALUES (?,?,?,?)",
            HOTEL_CHAINS,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO hotels (property_code, chain_code, city_code, name, address, phone, rating, amenities, rate_bar, rate_cor, rate_gov, rate_pkg, currency, cancel_policy) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            HOTELS,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO car_companies (code, name, phone, coverage_info, equipment_info, policy_summary) VALUES (?,?,?,?,?,?)",
            CAR_COMPANIES,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO car_locations (loc_code, company_code, airport_code, name, address, hours, phone, tax_pct, surcharge, coverage_rate, currency, vehicles_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            CAR_LOCATIONS,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO ancillary_catalog (carrier, ssr_code, rfisc, name, price_usd, emd_type, description) VALUES (?,?,?,?,?,?,?)",
            ANCILLARY_CATALOG,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO interline_agreements (validating_carrier, partner_carrier, flags) VALUES (?,?,?)",
            INTERLINE_AGREEMENTS,
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO emd_ready_carriers (country_code, carrier, emd_a, emd_s, notes) VALUES (?,?,?,?,?)",
            EMD_READY_CARRIERS,
        )
        # Ensure default configured agent exists locally (password-free unless set)
        self.conn.execute(
            "INSERT OR IGNORE INTO agents (agent_id, suffix, display_name, office_id, password_hash, password_salt, created_at, last_login_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (self.config.agent_sine, self.config.agent_duty, "Default Local Agent", self.config.office_id, "", "", now, ""),
        )
        # Keep backward-compatible migrations for columns added to existing tables
        self._safe_add_column("tickets", "orig_ticket_number", "TEXT DEFAULT ''")
        self._safe_add_column("tickets", "revalidation_count", "INTEGER DEFAULT 0")
        self.conn.commit()

    def _safe_add_column(self, table: str, col: str, col_def: str) -> None:
        cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in cols:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")

    # --- Agent accounts / local login ---

    @staticmethod
    def _hash_password(password: str, salt_hex: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100_000).hex()

    def create_agent(
        self,
        agent_id: str,
        suffix: str = "SU",
        display_name: str = "",
        office_id: str = "",
        password: str = "",
    ) -> dict[str, Any]:
        aid = agent_id.strip().upper()
        suf = suffix.strip().upper() or "SU"
        salt = secrets.token_hex(16) if password else ""
        pw_hash = self._hash_password(password, salt) if password else ""
        now = utc_now_iso()
        self.conn.execute(
            "INSERT INTO agents (agent_id, suffix, display_name, office_id, password_hash, password_salt, created_at, last_login_at) "
            "VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(agent_id, suffix) DO UPDATE SET "
            "display_name=COALESCE(NULLIF(excluded.display_name,''), agents.display_name), "
            "office_id=COALESCE(NULLIF(excluded.office_id,''), agents.office_id), "
            "password_hash=excluded.password_hash, "
            "password_salt=excluded.password_salt",
            (aid, suf, display_name.strip() or aid, (office_id or self.config.office_id).upper(), pw_hash, salt, now, ""),
        )
        self.conn.commit()
        return self.get_agent(aid, suf) or {}

    def get_agent(self, agent_id: str, suffix: str | None = None) -> dict[str, Any] | None:
        aid = agent_id.strip().upper()
        if suffix:
            row = self.conn.execute(
                "SELECT * FROM agents WHERE agent_id=? AND suffix=?", (aid, suffix.strip().upper())
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT * FROM agents WHERE agent_id=? ORDER BY created_at DESC LIMIT 1", (aid,)
            ).fetchone()
        return dict(row) if row else None

    def verify_agent(self, agent_id: str, suffix: str, password: str = "") -> tuple[bool, str, dict[str, Any] | None]:
        ag = self.get_agent(agent_id, suffix)
        if not ag:
            return False, "NOT_FOUND", None
        if ag["password_hash"]:
            if not password:
                return False, "PASSWORD_REQUIRED", ag
            calc = self._hash_password(password, ag["password_salt"])
            if not hmac.compare_digest(calc, ag["password_hash"]):
                return False, "INVALID_PASSWORD", ag
        now = utc_now_iso()
        self.conn.execute(
            "UPDATE agents SET last_login_at=? WHERE agent_id=? AND suffix=?",
            (now, ag["agent_id"], ag["suffix"]),
        )
        self.conn.commit()
        ag["last_login_at"] = now
        return True, "OK", ag

    def list_agents(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT agent_id, suffix, display_name, office_id, CASE WHEN password_hash='' THEN 0 ELSE 1 END AS has_password, created_at, last_login_at "
            "FROM agents ORDER BY agent_id, suffix"
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_agent(self, agent_id: str, suffix: str) -> bool:
        cur = self.conn.execute(
            "DELETE FROM agents WHERE agent_id=? AND suffix=?", (agent_id.strip().upper(), suffix.strip().upper())
        )
        self.conn.commit()
        return cur.rowcount > 0

    # --- TST / Ticket history & snapshot writers ---

    def log_tst_history(self, locator: str, tst_num: int, action: str, details: str, agent_sine: str, office_id: str) -> None:
        self.conn.execute(
            "INSERT INTO tst_history (locator, tst_num, action, details, agent_sine, office_id, timestamp) VALUES (?,?,?,?,?,?,?)",
            (locator or "", int(tst_num), action.upper(), details, agent_sine, office_id, utc_now_iso()),
        )
        self.conn.commit()

    def log_ticket_history(self, ticket_number: str, action: str, details: str, agent_sine: str, office_id: str) -> None:
        self.conn.execute(
            "INSERT INTO ticket_history (ticket_number, action, details, agent_sine, office_id, timestamp) VALUES (?,?,?,?,?,?)",
            (ticket_number, action.upper(), details, agent_sine, office_id, utc_now_iso()),
        )
        self.conn.commit()

    def write_emd_snapshot(self, emd_number: str, payload: dict[str, Any]) -> Path | None:
        if not self.config.auto_snapshot:
            return None
        self.config.emds_dir.mkdir(parents=True, exist_ok=True)
        path = self.config.emds_dir / f"{emd_number}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def write_voucher_snapshot(self, voucher_number: str, payload: dict[str, Any]) -> Path | None:
        if not self.config.auto_snapshot:
            return None
        self.config.vouchers_dir.mkdir(parents=True, exist_ok=True)
        path = self.config.vouchers_dir / f"{voucher_number}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def write_print_file(self, report_type: str, content: str, agent_sine: str, office_id: str) -> Path:
        self.config.prints_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.config.prints_dir / f"{report_type}_{stamp}.txt"
        path.write_text(content, encoding="utf-8")
        self.conn.execute(
            "INSERT INTO print_jobs (report_type, file_path, office_id, agent_sine, created_at) VALUES (?,?,?,?,?)",
            (report_type.upper(), str(path), office_id, agent_sine, utc_now_iso()),
        )
        self.conn.commit()
        return path

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, utc_now_iso()),
        )
        self.conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def log_command(
        self, area: str, agent_sine: str, office_id: str, command: str, response: str, ok: bool = True
    ) -> None:
        preview = response[:500]
        self.conn.execute(
            "INSERT INTO command_log (area, agent_sine, office_id, command, response_preview, ok, executed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (area, agent_sine, office_id, command, preview, 1 if ok else 0, utc_now_iso()),
        )
        self.conn.commit()

    def table_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for tbl in self.EXPORTABLE_TABLES:
            row = self.conn.execute(f"SELECT COUNT(*) AS c FROM {tbl}").fetchone()
            counts[tbl] = int(row["c"]) if row else 0
        return counts

    # --- Reference helpers ---

    CITY_ALIASES = {
        "LON": "LHR",
        "NYC": "JFK",
        "PAR": "CDG",
        "TYO": "HND",
        "ROM": "FCO",
        "MIL": "MXP",
        "SEL": "ICN",
        "BJS": "PEK",
        "SHA": "PVG",
        "CHI": "ORD",
        "WAS": "IAD",
        "SAO": "GRU",
        "BUE": "EZE",
        "STO": "ARN",
        "YTO": "YYZ",
        "YMQ": "YUL",
        "GOA": "GOI",
    }

    def get_airport(self, code: str) -> dict[str, Any] | None:
        c = code.strip().upper()
        c = self.CITY_ALIASES.get(c, c)
        row = self.conn.execute(
            "SELECT * FROM airports WHERE iata=? OR icao=?", (c, c)
        ).fetchone()
        return dict(row) if row else None

    def search_airports(self, query: str) -> list[dict[str, Any]]:
        term = query.strip().upper()
        q = f"%{term}%"
        rows = self.conn.execute(
            "SELECT * FROM airports WHERE UPPER(city) LIKE ? OR UPPER(name) LIKE ? OR iata LIKE ? OR icao LIKE ? "
            "ORDER BY CASE WHEN iata=? THEN 0 WHEN icao=? THEN 1 WHEN UPPER(city)=? THEN 2 ELSE 3 END, iata LIMIT 30",
            (q, q, q, q, term, term, term),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_airline(self, code: str) -> dict[str, Any] | None:
        c = code.strip().upper()
        row = self.conn.execute(
            "SELECT * FROM airlines WHERE iata=? OR icao=? OR prefix=?", (c, c, c)
        ).fetchone()
        return dict(row) if row else None

    def search_airlines(self, query: str) -> list[dict[str, Any]]:
        q = f"%{query.strip().upper()}%"
        rows = self.conn.execute(
            "SELECT * FROM airlines WHERE UPPER(name) LIKE ? OR iata LIKE ? OR icao LIKE ? OR UPPER(callsign) LIKE ? "
            "ORDER BY iata LIMIT 30",
            (q, q, q, q),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_aircraft(self, code: str) -> dict[str, Any] | None:
        c = code.strip().upper()
        row = self.conn.execute(
            "SELECT * FROM aircraft WHERE iata=? OR icao=?", (c, c)
        ).fetchone()
        return dict(row) if row else None

    def search_aircraft(self, query: str) -> list[dict[str, Any]]:
        q = f"%{query.strip().upper()}%"
        rows = self.conn.execute(
            "SELECT * FROM aircraft WHERE UPPER(name) LIKE ? OR UPPER(manufacturer) LIKE ? OR iata LIKE ? OR icao LIKE ? "
            "ORDER BY iata LIMIT 30",
            (q, q, q, q),
        ).fetchall()
        return [dict(r) for r in rows]

    def search_car_companies(self, query: str) -> list[dict[str, Any]]:
        term = query.strip().upper()
        q = f"%{term}%"
        rows = self.conn.execute(
            "SELECT * FROM car_companies WHERE code=? OR UPPER(name) LIKE ? "
            "ORDER BY CASE WHEN code=? THEN 0 ELSE 1 END, code LIMIT 30",
            (term, q, term),
        ).fetchall()
        return [dict(r) for r in rows]

    def search_hotel_chains(self, query: str) -> list[dict[str, Any]]:
        term = query.strip().upper()
        q = f"%{term}%"
        rows = self.conn.execute(
            "SELECT * FROM hotel_chains WHERE code=? OR UPPER(name) LIKE ? OR UPPER(group_brand) LIKE ? "
            "ORDER BY CASE WHEN code=? THEN 0 ELSE 1 END, code LIMIT 30",
            (term, q, q, term),
        ).fetchall()
        return [dict(r) for r in rows]

    def ensure_city_hotels(self, city_code: str, chain_code: str = "") -> list[dict[str, Any]]:
        """Return hotels for any city/airport code, synthesizing properties dynamically if not seeded."""
        city = city_code.strip().upper()
        cc_filt = chain_code.strip().upper()
        sql = "SELECT * FROM hotels WHERE city_code=?"
        params: list[Any] = [city]
        if cc_filt:
            sql += " AND chain_code=?"
            params.append(cc_filt)
        rows = [dict(r) for r in self.conn.execute(sql + " ORDER BY rate_bar ASC", params).fetchall()]
        if rows:
            return rows
        ap = self.get_airport(city)
        city_name = ap["city"] if (ap and ap["city"]) else city
        country_code = ap["country_code"] if ap else "US"
        cur_row = self.conn.execute("SELECT currency FROM countries WHERE code=?", (country_code,)).fetchone()
        currency = (cur_row["currency"] if cur_row and cur_row["currency"] else "USD").upper()
        mult_row = self.conn.execute("SELECT rate_to_usd FROM currency_rates WHERE code=?", (currency,)).fetchone()
        fx = float(mult_row["rate_to_usd"]) if mult_row else 1.0
        if not mult_row:
            currency, fx = "USD", 1.0
        chains = [cc_filt] if cc_filt else ["HL", "MC", "HI"]
        created: list[dict[str, Any]] = []
        for idx, ch in enumerate(chains, start=1):
            ch_row = self.conn.execute("SELECT name FROM hotel_chains WHERE code=?", (ch,)).fetchone()
            brand = (ch_row["name"].split()[0] if ch_row else ch)
            prop = f"{ch}{city[:3]}{100 + idx}"
            base = round((160 + idx * 45) * fx, 0 if currency in {"INR", "JPY", "KRW"} else 2)
            row_tuple = (
                prop, ch, city, f"{brand} {city_name} Airport Hotel",
                f"Airport District, {city_name}", f"+1-555-010-{100 + idx}",
                "5*" if idx == 2 else "4*", "WIFI,GYM,RESTAURANT,SHUTTLE",
                base, round(base * 0.84, 2), round(base * 0.78, 2), round(base * 0.92, 2),
                currency, "CXL 24H PRIOR TO ARRIVAL",
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO hotels (property_code, chain_code, city_code, name, address, phone, rating, amenities, rate_bar, rate_cor, rate_gov, rate_pkg, currency, cancel_policy) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                row_tuple,
            )
        self.conn.commit()
        return [dict(r) for r in self.conn.execute(sql + " ORDER BY rate_bar ASC", params).fetchall()]

    def ensure_city_car_locations(self, airport_code: str, company_code: str = "") -> list[dict[str, Any]]:
        """Return car rental locations for any airport code, synthesizing dynamically if not seeded."""
        apt = airport_code.strip().upper()
        co_filt = company_code.strip().upper()
        sql = "SELECT * FROM car_locations WHERE airport_code=?"
        params: list[Any] = [apt]
        if co_filt:
            sql += " AND company_code=?"
            params.append(co_filt)
        rows = [dict(r) for r in self.conn.execute(sql + " ORDER BY company_code ASC", params).fetchall()]
        if rows:
            return rows
        ap = self.get_airport(apt)
        city_name = ap["city"] if (ap and ap["city"]) else apt
        country_code = ap["country_code"] if ap else "US"
        cur_row = self.conn.execute("SELECT currency FROM countries WHERE code=?", (country_code,)).fetchone()
        currency = (cur_row["currency"] if cur_row and cur_row["currency"] else "USD").upper()
        mult_row = self.conn.execute("SELECT rate_to_usd FROM currency_rates WHERE code=?", (currency,)).fetchone()
        fx = float(mult_row["rate_to_usd"]) if mult_row else 1.0
        if not mult_row:
            currency, fx = "USD", 1.0
        companies = [co_filt] if co_filt else ["ZE", "ZI", "EP"]
        for co in companies:
            co_row = self.conn.execute("SELECT name, phone FROM car_companies WHERE code=?", (co,)).fetchone()
            co_name = co_row["name"] if co_row else co
            phone = co_row["phone"] if co_row else "+1-800-555-0100"
            loc_code = f"{co}{apt[:3]}"
            vehicles = {
                "ECAR": round(48 * fx, 2),
                "CCAR": round(62 * fx, 2),
                "ICAR": round(76 * fx, 2),
                "SCAR": round(90 * fx, 2),
                "IFAR": round(102 * fx, 2),
                "FCAR": round(120 * fx, 2),
            }
            self.conn.execute(
                "INSERT OR IGNORE INTO car_locations (loc_code, company_code, airport_code, name, address, hours, phone, tax_pct, surcharge, coverage_rate, currency, vehicles_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    loc_code, co, apt, f"{co_name} {city_name} Airport",
                    f"{city_name} Airport Arrivals Terminal", "0600-2330", phone,
                    12.0, round(22 * fx, 2), round(18 * fx, 2), currency, json.dumps(vehicles),
                ),
            )
        self.conn.commit()
        return [dict(r) for r in self.conn.execute(sql + " ORDER BY company_code ASC", params).fetchall()]

    def upsert_airport(self, data: dict[str, Any], source: str = "FR24") -> None:
        iata = (data.get("iata") or "").upper().strip()
        if not iata:
            return
        self.conn.execute(
            """
            INSERT INTO airports (iata, icao, name, city, country, country_code, lat, lon, elevation_ft, timezone, source, raw_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(iata) DO UPDATE SET
                icao=COALESCE(NULLIF(excluded.icao,''), airports.icao),
                name=COALESCE(NULLIF(excluded.name,''), airports.name),
                city=COALESCE(NULLIF(excluded.city,''), airports.city),
                country=COALESCE(NULLIF(excluded.country,''), airports.country),
                country_code=COALESCE(NULLIF(excluded.country_code,''), airports.country_code),
                lat=COALESCE(excluded.lat, airports.lat),
                lon=COALESCE(excluded.lon, airports.lon),
                elevation_ft=COALESCE(excluded.elevation_ft, airports.elevation_ft),
                timezone=COALESCE(NULLIF(excluded.timezone,''), airports.timezone),
                source=excluded.source,
                raw_json=excluded.raw_json,
                updated_at=excluded.updated_at
            """,
            (
                iata,
                (data.get("icao") or "").upper(),
                data.get("name") or iata,
                data.get("city") or "",
                data.get("country") or "",
                (data.get("country_code") or "").upper(),
                data.get("lat"),
                data.get("lon"),
                data.get("elevation_ft"),
                data.get("timezone") or "",
                source,
                json.dumps(data.get("raw", data)),
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    def upsert_airline(self, data: dict[str, Any], source: str = "FR24") -> None:
        iata = (data.get("iata") or "").upper().strip()
        if not iata:
            return
        self.conn.execute(
            """
            INSERT INTO airlines (iata, icao, name, callsign, country, prefix, alliance, source, raw_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(iata) DO UPDATE SET
                icao=COALESCE(NULLIF(excluded.icao,''), airlines.icao),
                name=COALESCE(NULLIF(excluded.name,''), airlines.name),
                callsign=COALESCE(NULLIF(excluded.callsign,''), airlines.callsign),
                country=COALESCE(NULLIF(excluded.country,''), airlines.country),
                prefix=COALESCE(NULLIF(excluded.prefix,''), airlines.prefix),
                alliance=COALESCE(NULLIF(excluded.alliance,''), airlines.alliance),
                source=excluded.source,
                raw_json=excluded.raw_json,
                updated_at=excluded.updated_at
            """,
            (
                iata,
                (data.get("icao") or "").upper(),
                data.get("name") or iata,
                (data.get("callsign") or "").upper(),
                data.get("country") or "",
                data.get("prefix") or "",
                data.get("alliance") or "",
                source,
                json.dumps(data.get("raw", data)),
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    # --- FR24 persistence ---

    def log_fr24_raw(
        self, endpoint: str, params: dict[str, Any], source_env: str, http_status: int, payload: Any
    ) -> None:
        self.conn.execute(
            "INSERT INTO fr24_raw_responses (endpoint, params_json, source_env, http_status, payload_json, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (endpoint, json.dumps(params), source_env, http_status, json.dumps(payload), utc_now_iso()),
        )
        self.conn.commit()

    def upsert_fr24_flight(self, item: dict[str, Any], source_env: str = "live") -> str | None:
        fr24_id = str(item.get("fr24_id") or "").strip()
        if not fr24_id:
            return None
        flight_code = (item.get("flight") or item.get("callsign") or "").upper()
        self.conn.execute(
            """
            INSERT INTO fr24_flights (
                fr24_id, flight, callsign, hex, registration, aircraft_type,
                orig_iata, orig_icao, dest_iata, dest_icao, operating_as, painted_as,
                lat, lon, track, alt, gspeed, vspeed, squawk, eta,
                datetime_takeoff, datetime_landed, flight_time, actual_distance,
                source_env, raw_json, fetched_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(fr24_id) DO UPDATE SET
                flight=COALESCE(NULLIF(excluded.flight,''), fr24_flights.flight),
                callsign=COALESCE(NULLIF(excluded.callsign,''), fr24_flights.callsign),
                hex=COALESCE(NULLIF(excluded.hex,''), fr24_flights.hex),
                registration=COALESCE(NULLIF(excluded.registration,''), fr24_flights.registration),
                aircraft_type=COALESCE(NULLIF(excluded.aircraft_type,''), fr24_flights.aircraft_type),
                orig_iata=COALESCE(NULLIF(excluded.orig_iata,''), fr24_flights.orig_iata),
                orig_icao=COALESCE(NULLIF(excluded.orig_icao,''), fr24_flights.orig_icao),
                dest_iata=COALESCE(NULLIF(excluded.dest_iata,''), fr24_flights.dest_iata),
                dest_icao=COALESCE(NULLIF(excluded.dest_icao,''), fr24_flights.dest_icao),
                operating_as=COALESCE(NULLIF(excluded.operating_as,''), fr24_flights.operating_as),
                painted_as=COALESCE(NULLIF(excluded.painted_as,''), fr24_flights.painted_as),
                lat=COALESCE(excluded.lat, fr24_flights.lat),
                lon=COALESCE(excluded.lon, fr24_flights.lon),
                track=COALESCE(excluded.track, fr24_flights.track),
                alt=COALESCE(excluded.alt, fr24_flights.alt),
                gspeed=COALESCE(excluded.gspeed, fr24_flights.gspeed),
                vspeed=COALESCE(excluded.vspeed, fr24_flights.vspeed),
                squawk=COALESCE(NULLIF(excluded.squawk,''), fr24_flights.squawk),
                eta=COALESCE(NULLIF(excluded.eta,''), fr24_flights.eta),
                datetime_takeoff=COALESCE(NULLIF(excluded.datetime_takeoff,''), fr24_flights.datetime_takeoff),
                datetime_landed=COALESCE(NULLIF(excluded.datetime_landed,''), fr24_flights.datetime_landed),
                flight_time=COALESCE(excluded.flight_time, fr24_flights.flight_time),
                actual_distance=COALESCE(excluded.actual_distance, fr24_flights.actual_distance),
                source_env=excluded.source_env,
                raw_json=excluded.raw_json,
                fetched_at=excluded.fetched_at
            """,
            (
                fr24_id,
                flight_code,
                (item.get("callsign") or "").upper(),
                (item.get("hex") or "").upper(),
                (item.get("reg") or item.get("registration") or "").upper(),
                (item.get("type") or item.get("aircraft_type") or "").upper(),
                (item.get("orig_iata") or "").upper(),
                (item.get("orig_icao") or "").upper(),
                (item.get("dest_iata") or item.get("dest_iata_actual") or "").upper(),
                (item.get("dest_icao") or item.get("dest_icao_actual") or "").upper(),
                (item.get("operating_as") or "").upper(),
                (item.get("painted_as") or "").upper(),
                item.get("lat"),
                item.get("lon"),
                item.get("track"),
                item.get("alt"),
                item.get("gspeed"),
                item.get("vspeed"),
                str(item.get("squawk") or ""),
                item.get("eta") or "",
                item.get("datetime_takeoff") or "",
                item.get("datetime_landed") or "",
                item.get("flight_time"),
                item.get("actual_distance"),
                source_env,
                json.dumps(item),
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return fr24_id

    def save_fr24_tracks(self, fr24_id: str, tracks: list[dict[str, Any]]) -> int:
        self.conn.execute("DELETE FROM fr24_tracks WHERE fr24_id=?", (fr24_id,))
        for pt in tracks:
            self.conn.execute(
                "INSERT INTO fr24_tracks (fr24_id, timestamp, lat, lon, alt, gspeed, vspeed, track, callsign, squawk, raw_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    fr24_id,
                    pt.get("timestamp") or "",
                    pt.get("lat"),
                    pt.get("lon"),
                    pt.get("alt"),
                    pt.get("gspeed"),
                    pt.get("vspeed"),
                    pt.get("track"),
                    (pt.get("callsign") or "").upper(),
                    str(pt.get("squawk") or ""),
                    json.dumps(pt),
                ),
            )
        self.conn.commit()
        return len(tracks)

    def upsert_schedule_from_fr24(self, item: dict[str, Any], source_label: str = "FR24") -> dict[str, Any] | None:
        orig = (item.get("orig_iata") or "").upper()
        dest = (item.get("dest_iata") or item.get("dest_iata_actual") or "").upper()
        if not orig or not dest:
            return None

        flight_raw = (item.get("flight") or item.get("callsign") or "").upper().strip()
        airline = ""
        flight_num = ""
        if len(flight_raw) >= 3 and flight_raw[:2].isalnum():
            airline = flight_raw[:2]
            flight_num = "".join(ch for ch in flight_raw[2:] if ch.isdigit())
        op_icao = (item.get("operating_as") or item.get("painted_as") or "").upper()
        if (not airline or not flight_num) and op_icao:
            al = self.get_airline(op_icao)
            if al:
                airline = al["iata"]
                flight_num = "".join(ch for ch in flight_raw if ch.isdigit()) or "101"
        if not airline:
            airline = "ZZ"
        if not flight_num:
            flight_num = "101"

        dep_time = "0800"
        arr_time = "1130"
        day_offset = 0
        duration_min = 180
        takeoff = item.get("datetime_takeoff") or ""
        landed = item.get("datetime_landed") or item.get("eta") or ""
        if len(takeoff) >= 16 and "T" in takeoff:
            dep_time = takeoff[11:13] + takeoff[14:16]
        if len(landed) >= 16 and "T" in landed:
            arr_time = landed[11:13] + landed[14:16]
        if takeoff and landed:
            try:
                dt1 = datetime.fromisoformat(takeoff.replace("Z", "+00:00"))
                dt2 = datetime.fromisoformat(landed.replace("Z", "+00:00"))
                diff = int((dt2 - dt1).total_seconds() // 60)
                if 15 <= diff <= 1500:
                    duration_min = diff
                    day_offset = (dt2.date() - dt1.date()).days
            except ValueError:
                pass
        if item.get("flight_time"):
            try:
                ft = int(item["flight_time"])
                if ft > 60:
                    duration_min = max(15, ft // 60)
            except (ValueError, TypeError):
                pass

        equip_raw = (item.get("type") or item.get("aircraft_type") or "320").upper()
        ac = self.get_aircraft(equip_raw)
        equip = ac["iata"] if ac else equip_raw[:3]

        default_classes = {
            "J": 9, "C": 9, "D": 7, "I": 4,
            "Y": 9, "B": 9, "M": 9, "H": 7, "K": 6, "L": 5, "Q": 4, "V": 3, "N": 2,
        }
        distance_km = int(item.get("actual_distance") or 1200)

        self.conn.execute(
            """
            INSERT INTO schedules (
                airline, flight_num, callsign, origin, dest, dep_time, arr_time, day_offset,
                days_of_week, equipment, duration_min, distance_km, stops,
                origin_terminal, dest_terminal, meal, booking_classes_json,
                source, fr24_id, registration, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(airline, flight_num, origin, dest, dep_time) DO UPDATE SET
                callsign=excluded.callsign,
                arr_time=excluded.arr_time,
                day_offset=excluded.day_offset,
                equipment=excluded.equipment,
                duration_min=excluded.duration_min,
                distance_km=excluded.distance_km,
                source=excluded.source,
                fr24_id=excluded.fr24_id,
                registration=excluded.registration,
                updated_at=excluded.updated_at
            """,
            (
                airline,
                flight_num,
                (item.get("callsign") or "").upper(),
                orig,
                dest,
                dep_time,
                arr_time,
                day_offset,
                "1234567",
                equip,
                duration_min,
                distance_km,
                0,
                "",
                "",
                "M" if duration_min >= 90 else "S",
                json.dumps(default_classes),
                source_label,
                str(item.get("fr24_id") or ""),
                (item.get("reg") or item.get("registration") or "").upper(),
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return {
            "airline": airline,
            "flight_num": flight_num,
            "origin": orig,
            "dest": dest,
            "dep_time": dep_time,
            "arr_time": arr_time,
            "source": source_label,
        }

    # --- Inventory helpers ---

    @staticmethod
    def flight_key(airline: str, flight_num: str, dep_date: str, origin: str, dest: str) -> str:
        return f"{airline.upper()}{flight_num}|{dep_date.upper()}|{origin.upper()}|{dest.upper()}"

    def get_inventory(
        self, airline: str, flight_num: str, dep_date: str, origin: str, dest: str, default_classes: dict[str, int]
    ) -> dict[str, int]:
        key = self.flight_key(airline, flight_num, dep_date, origin, dest)
        row = self.conn.execute("SELECT rbd_counts_json FROM inventory WHERE flight_key=?", (key,)).fetchone()
        if row:
            return json.loads(row["rbd_counts_json"])
        return dict(default_classes)

    def adjust_inventory(
        self,
        airline: str,
        flight_num: str,
        dep_date: str,
        origin: str,
        dest: str,
        rbd: str,
        delta: int,
        default_classes: dict[str, int],
    ) -> int:
        key = self.flight_key(airline, flight_num, dep_date, origin, dest)
        counts = self.get_inventory(airline, flight_num, dep_date, origin, dest, default_classes)
        rbd_u = rbd.upper()
        current = int(counts.get(rbd_u, 9))
        updated = max(0, min(9, current + delta))
        counts[rbd_u] = updated
        self.conn.execute(
            "INSERT INTO inventory (flight_key, rbd_counts_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(flight_key) DO UPDATE SET rbd_counts_json=excluded.rbd_counts_json, updated_at=excluded.updated_at",
            (key, json.dumps(counts), utc_now_iso()),
        )
        self.conn.commit()
        return updated

    # --- Customer & Profile helpers ---

    def upsert_customer_from_pax(
        self,
        surname: str,
        first_name: str,
        title: str = "",
        pax_type: str = "ADT",
        dob: str = "",
        phone: str = "",
        mobile: str = "",
        email: str = "",
        passport_no: str = "",
        passport_expiry: str = "",
        passport_country: str = "",
        nationality: str = "",
        gender: str = "",
        ffn_carrier: str = "",
        ffn_number: str = "",
        meal_pref: str = "",
        source_locator: str = "",
    ) -> int:
        sn = surname.upper().strip()
        fn = first_name.upper().strip()
        existing = self.conn.execute(
            "SELECT * FROM customers WHERE surname=? AND first_name=? AND (source_locator=? OR ?= '') ORDER BY customer_id DESC LIMIT 1",
            (sn, fn, source_locator, source_locator),
        ).fetchone()
        now = utc_now_iso()
        if existing:
            cid = int(existing["customer_id"])
            self.conn.execute(
                """
                UPDATE customers SET
                    title=COALESCE(NULLIF(?,''), title),
                    pax_type=COALESCE(NULLIF(?,''), pax_type),
                    dob=COALESCE(NULLIF(?,''), dob),
                    gender=COALESCE(NULLIF(?,''), gender),
                    nationality=COALESCE(NULLIF(?,''), nationality),
                    passport_no=COALESCE(NULLIF(?,''), passport_no),
                    passport_expiry=COALESCE(NULLIF(?,''), passport_expiry),
                    passport_country=COALESCE(NULLIF(?,''), passport_country),
                    phone=COALESCE(NULLIF(?,''), phone),
                    mobile=COALESCE(NULLIF(?,''), mobile),
                    email=COALESCE(NULLIF(?,''), email),
                    ffn_carrier=COALESCE(NULLIF(?,''), ffn_carrier),
                    ffn_number=COALESCE(NULLIF(?,''), ffn_number),
                    meal_pref=COALESCE(NULLIF(?,''), meal_pref),
                    source_locator=COALESCE(NULLIF(?,''), source_locator),
                    updated_at=?
                WHERE customer_id=?
                """,
                (
                    title, pax_type, dob, gender, nationality,
                    passport_no, passport_expiry, passport_country,
                    phone, mobile, email, ffn_carrier, ffn_number, meal_pref,
                    source_locator, now, cid,
                ),
            )
            self.conn.commit()
            return cid

        cur = self.conn.execute(
            """
            INSERT INTO customers (
                surname, first_name, title, pax_type, dob, gender, nationality,
                passport_no, passport_expiry, passport_country, phone, mobile, email,
                ffn_carrier, ffn_number, meal_pref, source_locator, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                sn, fn, title.upper(), pax_type.upper(), dob.upper(), gender.upper(), nationality.upper(),
                passport_no.upper(), passport_expiry.upper(), passport_country.upper(),
                phone, mobile, email, ffn_carrier.upper(), ffn_number.upper(), meal_pref.upper(),
                source_locator.upper(), now, now,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    # --- PNR snapshot & export helpers ---

    def write_pnr_snapshot(self, locator: str, payload: dict[str, Any]) -> Path | None:
        if not self.config.auto_snapshot:
            return None
        self.config.pnrs_dir.mkdir(parents=True, exist_ok=True)
        path = self.config.pnrs_dir / f"{locator.upper()}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def write_ticket_snapshot(self, ticket_number: str, payload: dict[str, Any]) -> Path | None:
        if not self.config.auto_snapshot:
            return None
        self.config.tickets_dir.mkdir(parents=True, exist_ok=True)
        path = self.config.tickets_dir / f"{ticket_number}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def load_pnr(self, locator: str) -> dict[str, Any] | None:
        loc = locator.strip().upper()
        pnr = self.conn.execute("SELECT * FROM pnrs WHERE record_locator=?", (loc,)).fetchone()
        if not pnr:
            return None
        passengers = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM pnr_passengers WHERE locator=? ORDER BY pax_num", (loc,)
            ).fetchall()
        ]
        segments = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM pnr_segments WHERE locator=? ORDER BY seg_num", (loc,)
            ).fetchall()
        ]
        elements = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM pnr_elements WHERE locator=? ORDER BY line_num", (loc,)
            ).fetchall()
        ]
        history = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM pnr_history WHERE locator=? ORDER BY seq", (loc,)
            ).fetchall()
        ]
        tsts = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM tsts WHERE locator=? ORDER BY tst_num", (loc,)
            ).fetchall()
        ]
        tickets = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM tickets WHERE locator=? ORDER BY ticket_number", (loc,)
            ).fetchall()
        ]
        return {
            "meta": dict(pnr),
            "passengers": passengers,
            "segments": segments,
            "elements": elements,
            "history": history,
            "tsts": tsts,
            "tickets": tickets,
        }

    def export_all(self, fmt: str = "json") -> list[Path]:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = self.config.exports_dir / f"export_{stamp}"
        out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        fmt_l = fmt.lower()

        if fmt_l == "json":
            bundle: dict[str, Any] = {"exported_at": utc_now_iso(), "db_path": str(self.config.db_path), "tables": {}}
            for tbl in self.EXPORTABLE_TABLES:
                rows = [dict(r) for r in self.conn.execute(f"SELECT * FROM {tbl}").fetchall()]
                bundle["tables"][tbl] = rows
            path = out_dir / "amadeus_full_export.json"
            path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
            written.append(path)
        else:
            for tbl in self.EXPORTABLE_TABLES:
                cur = self.conn.execute(f"SELECT * FROM {tbl}")
                cols = [d[0] for d in cur.description] if cur.description else []
                rows = cur.fetchall()
                path = out_dir / f"{tbl}.csv"
                with path.open("w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(cols)
                    for row in rows:
                        writer.writerow(list(row))
                written.append(path)
        return written

    def backup_db(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.config.backups_dir / f"amadeus_backup_{stamp}.db"
        self.conn.commit()
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        shutil.copy2(self.config.db_path, dest)
        return dest

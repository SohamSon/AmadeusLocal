"""Hotel Reservations (17 commands) and Car Rentals (15 commands) handlers for AmadeusEngine."""

from __future__ import annotations

import json
import random
import re
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from .db import utc_now_iso
from .extra_data import SIPP_NAMES
from .parser import format_gds_date, parse_gds_date, today_ref

if TYPE_CHECKING:
    from .engine import AmadeusEngine

_CONF_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _gen_conf(prefix: str = "") -> str:
    return prefix + "".join(random.choice(_CONF_CHARS) for _ in range(7))


def _rate_for_code(hotel: dict[str, Any], sr_code: str) -> float:
    c = sr_code.upper()
    if "COR" in c:
        return float(hotel["rate_cor"])
    if "GOV" in c:
        return float(hotel["rate_gov"])
    if "PKG" in c:
        return float(hotel["rate_pkg"])
    return float(hotel["rate_bar"])


def _sipp_matches(code: str, pattern: str) -> bool:
    if not pattern:
        return True
    p = pattern.upper().strip()
    if len(p) != 4:
        return code.upper().startswith(p.replace("*", ""))
    return all(pc == "*" or pc == cc for pc, cc in zip(p, code.upper()))


def _gen_voucher_number(engine: AmadeusEngine) -> str:
    row = engine.db.conn.execute("SELECT COUNT(*) AS c FROM car_vouchers").fetchone()
    seq = int(row["c"]) + 1 if row else 1
    return f"CVP{today_ref().strftime('%y%m')}{seq:05d}"


# ----------------------------------------------------------------------
# Hotel commands (17):
# HL, HA, HA chain, HA line, HA SR, HA LOW, HA NR,
# HF, HFS, HP, RTSVCH, HS, HS G, HS DP, HS SI, GGHTL, HEHTL
# ----------------------------------------------------------------------

def cmd_hotel_help() -> tuple[str, bool]:
    return (
        "** AMADEUS HOTELS ONLINE HELP (HEHTL)\n"
        "  HLLON / HLHLLON               Hotel list (all / by chain)\n"
        "  HALON15JUN-3                  Hotel availability (city, date, -nights)\n"
        "  HAHLLON15JUN-2                Hotel availability filtered by chain\n"
        "  HA.../SR-COR / /LOW / /NR-3   Special rate / Lowest first / Multi-room\n"
        "  HA2                           Single-property display (required before HS)\n"
        "  HFHLLON123 / HFS2             Hotel features by property or PNR segment\n"
        "  HP1 / RTSVCH                  Hotel pricing terms / booked hotel terms\n"
        "  HS1 / /G-CCVI... / /DP-CC...  Sell room (guarantee / deposit / /SI-text)\n"
        "  GGHTLHL                       Hotel chain policies & info"
    ), True


def cmd_gg_hotel(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    code = up[5:].strip()
    if not code:
        rows = engine.db.conn.execute("SELECT code, name, group_brand FROM hotel_chains ORDER BY code").fetchall()
        return "** GGHTL CHAINS:\n" + "\n".join(f"  {r['code']}  {r['name']:<28} ({r['group_brand']})" for r in rows), True
    row = engine.db.conn.execute("SELECT * FROM hotel_chains WHERE code=?", (code[:2],)).fetchone()
    if not row:
        return f"HOTEL CHAIN NOT FOUND: {code}", False
    return (
        f"** GGHTL{row['code']} - {row['name'].upper()}\n"
        f"  BRAND  : {row['group_brand']}\n"
        f"  POLICY : {row['policy_summary']}"
    ), True


def cmd_hotel_list(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    rest = up[2:].strip()
    chain = ""
    city = ""
    if len(rest) == 5:
        chain, city = rest[:2], rest[2:]
    elif len(rest) == 3:
        city = rest
    else:
        return "USE HL<CITY> OR HL<CHAIN><CITY> E.G. HLLON OR HLHLLON", False
    rows = engine.db.ensure_city_hotels(city, chain)
    if not rows:
        return f"NO HOTELS FOUND FOR {chain}{city}", False
    lines = [f"** HOTEL LIST ({city}{' / CHAIN ' + chain if chain else ''}):"]
    for i, h in enumerate(rows, start=1):
        lines.append(
            f"  {i:>2}  {h['property_code']}  {h['chain_code']}  {h['rating']:<2}  {h['name'][:36]:<36}  {h['currency']} {h['rate_bar']:,.0f}"
        )
    engine.area.last_hotel_list = rows
    return engine._set_paged(lines), True


def cmd_hotel_avail(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # Single-property display: HA2
    m_line = re.fullmatch(r"HA\s*(\d+)", up)
    if m_line:
        idx = int(m_line.group(1)) - 1
        if not (0 <= idx < len(engine.area.last_hotel_list)):
            return f"HOTEL LINE {idx + 1} NOT FOUND (RUN HA<CITY><DATE>-<NIGHTS> FIRST)", False
        h = engine.area.last_hotel_list[idx]
        p = engine.area.last_hotel_params or {
            "check_in": format_gds_date(today_ref() + timedelta(days=7)),
            "nights": 1,
            "rooms": 1,
            "sr": "",
        }
        nights = int(p.get("nights", 1))
        rooms = int(p.get("rooms", 1))
        rates = [
            ("BAR", "Best Available Rate", float(h["rate_bar"])),
            ("COR", "Corporate Rate", float(h["rate_cor"])),
            ("GOV", "Government Rate", float(h["rate_gov"])),
            ("PKG", "Breakfast Package", float(h["rate_pkg"])),
        ]
        if p.get("sr"):
            sr_codes = [c.strip().upper() for c in p["sr"].split(",")]
            rates = [r for r in rates if r[0] in sr_codes] or rates[:1]
        if p.get("low"):
            rates.sort(key=lambda x: x[2])
        engine.area.last_hotel_property = h
        engine.area.last_hotel_rates = [
            {
                "rate_code": code,
                "desc": desc,
                "rate_per_night": rpn,
                "total": round(rpn * nights * rooms, 2),
                "currency": h["currency"],
                "nights": nights,
                "rooms": rooms,
                "check_in": p["check_in"],
                "property": h,
            }
            for code, desc, rpn in rates
        ]
        lines = [
            f"** SINGLE PROPERTY: {h['name'].upper()} ({h['property_code']})  {h['rating']}",
            f"  ADDRESS : {h['address']}   TEL: {h['phone']}",
            f"  DATES   : IN {p['check_in']}  ({nights} NT, {rooms} RM)   POLICY: {h['cancel_policy']}",
            "  LN  CODE  DESCRIPTION             NIGHTLY          TOTAL",
        ]
        for i, rt in enumerate(engine.area.last_hotel_rates, start=1):
            lines.append(
                f"  {i:>2}  {rt['rate_code']:<4}  {rt['desc']:<22}  {rt['currency']} {rt['rate_per_night']:>8,.0f}   {rt['currency']} {rt['total']:>9,.0f}"
            )
        lines.append("  (USE HP1 FOR TERMS | HS1 TO SELL | HS1/G-CCVI...EXP1228)")
        return "\n".join(lines), True

    # Follow-up modifiers on existing HA display: HA.../SR-COR, HA.../LOW, HA.../NR-3
    if engine.area.last_hotel_params and (up.startswith("HA/") or up.startswith("HA...")):
        tail = re.sub(r"^HA(?:\.\.\.)?", "", up)
        p = dict(engine.area.last_hotel_params)
        sr_m = re.search(r"/SR-([A-Z0-9,]+)", tail)
        if sr_m:
            p["sr"] = sr_m.group(1)
        if "/LOW" in tail:
            p["low"] = True
        nr_m = re.search(r"/NR-(\d+)", tail)
        if nr_m:
            p["rooms"] = max(1, min(9, int(nr_m.group(1))))
        chain_part = p.get("chain", "")
        sr_part = f"/SR-{p['sr']}" if p.get("sr") else ""
        low_part = "/LOW" if p.get("low") else ""
        nr_part = f"/NR-{p['rooms']}" if p.get("rooms", 1) > 1 else ""
        up = f"HA{chain_part}{p['city']}{p['check_in']}-{p['nights']}{sr_part}{low_part}{nr_part}"

    # Full HA entry: HA[CHAIN]<CITY><DATE>-<NIGHTS>[/SR-COR][/LOW][/NR-3]
    parts = up.split("/", 1)
    head = parts[0].strip()
    opts = "/" + parts[1] if len(parts) > 1 else ""
    m = re.fullmatch(r"HA([A-Z]{2})?([A-Z]{3})(\d{1,2}[A-Z]{3}\d{0,2})-(\d+)", head)
    if not m:
        return "USE HA[CHAIN]<CITY><DATE>-<NIGHTS> E.G. HALON15JUN-3 OR HA2", False
    chain, city, dt_tok, nights_s = m.groups()
    d = parse_gds_date(dt_tok)
    if not d:
        return f"INVALID CHECK-IN DATE: {dt_tok}", False
    d_str = format_gds_date(d)
    nights = max(1, int(nights_s))
    sr_m = re.search(r"/SR-([A-Z0-9,]+)", opts)
    sr_code = sr_m.group(1) if sr_m else ""
    low_only = "/LOW" in opts
    nr_m = re.search(r"/NR-(\d+)", opts)
    rooms = max(1, min(9, int(nr_m.group(1)))) if nr_m else 1

    rows = engine.db.ensure_city_hotels(city, chain or "")
    if not rows:
        return f"NO HOTEL AVAILABILITY IN {city}", False
    if low_only:
        rows.sort(key=lambda h: _rate_for_code(h, sr_code))

    engine.area.last_hotel_list = rows
    engine.area.last_hotel_params = {
        "chain": chain or "",
        "city": city,
        "check_in": d_str,
        "nights": nights,
        "rooms": rooms,
        "sr": sr_code,
        "low": low_only,
    }
    label = f"SR:{sr_code}" if sr_code else "BAR"
    if low_only:
        label += " LOW"
    lines = [
        f"** HOTEL AVAILABILITY - {city}  IN:{d_str}  {nights}NT  {rooms}RM  [{label}]" + (f"  CHAIN:{chain}" if chain else ""),
        "  LN  CODE      CHAIN  RT  PROPERTY                            NIGHTLY",
    ]
    for i, h in enumerate(rows, start=1):
        rpn = _rate_for_code(h, sr_code)
        lines.append(
            f"  {i:>2}  {h['property_code']:<8}  {h['chain_code']:<5}  {h['rating']:<2}  {h['name'][:34]:<34}  {h['currency']} {rpn:>8,.0f}"
        )
    lines.append("  (HA<n> FOR ROOMS/RATES | HF<PROP> FEATURES | HS1 TO SELL AFTER HA<n>)")
    return engine._set_paged(lines), True


def cmd_hotel_features(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    if up.startswith("HFS"):
        arg = up[3:].strip()
        segs = engine.area.pnr["segments"]
        seg = None
        if arg.isdigit():
            idx = int(arg) - 1
            if 0 <= idx < len(segs):
                seg = segs[idx]
        else:
            seg = next((s for s in segs if s.get("kind") == "HOTEL"), None)
        if not seg or seg.get("kind") != "HOTEL":
            return "NO HOTEL SEGMENT FOUND (USE HFS<seg_num>)", False
        prop_code = seg.get("airline", "")
    else:
        prop_code = up[2:].strip()
    if not prop_code:
        return "USE HF<PROPERTY_CODE> E.G. HFHLLON123", False
    row = engine.db.conn.execute("SELECT * FROM hotels WHERE property_code=?", (prop_code,)).fetchone()
    if not row:
        return f"HOTEL PROPERTY NOT FOUND: {prop_code}", False
    return (
        f"** HOTEL FEATURES - {row['name'].upper()} ({row['property_code']})\n"
        f"  CHAIN     : {row['chain_code']}   RATING: {row['rating']}   CITY: {row['city_code']}\n"
        f"  ADDRESS   : {row['address']}\n"
        f"  PHONE     : {row['phone']}\n"
        f"  AMENITIES : {row['amenities']}\n"
        f"  CANCEL    : {row['cancel_policy']}\n"
        f"  RATES     : BAR {row['currency']} {row['rate_bar']:,.0f} | COR {row['rate_cor']:,.0f} | GOV {row['rate_gov']:,.0f} | PKG {row['rate_pkg']:,.0f}"
    ), True


def cmd_hotel_pricing(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.fullmatch(r"HP\s*(\d+)", up)
    if not m:
        return "USE HP<line> AFTER HA<n> E.G. HP1", False
    idx = int(m.group(1)) - 1
    if not (0 <= idx < len(engine.area.last_hotel_rates)):
        return f"HOTEL RATE LINE {idx + 1} NOT FOUND (RUN HA<n> FIRST)", False
    rt = engine.area.last_hotel_rates[idx]
    h = rt["property"]
    return (
        f"** HOTEL PRICING/TERMS - {h['name'].upper()} ({rt['rate_code']})\n"
        f"  RATE     : {rt['currency']} {rt['rate_per_night']:,.0f} / NIGHT  ({rt['desc']})\n"
        f"  TOTAL    : {rt['currency']} {rt['total']:,.0f}  ({rt['nights']} NT x {rt['rooms']} RM)\n"
        f"  INCLUDES : WIFI, LOCAL TAXES EXCL. CITY FEE\n"
        f"  POLICY   : {h['cancel_policy']}"
    ), True


def cmd_hotel_rtsvch(engine: AmadeusEngine) -> tuple[str, bool]:
    h_segs = [s for s in engine.area.pnr["segments"] if s.get("kind") == "HOTEL"]
    if not h_segs:
        return "NO HOTEL SEGMENTS IN ACTIVE PNR", False
    lines = ["** BOOKED HOTEL TERMS (RTSVCH):"]
    for s in h_segs:
        b = engine.db.conn.execute(
            "SELECT * FROM hotel_bookings WHERE conf_code=? ORDER BY id DESC LIMIT 1",
            (s.get("airline_locator", ""),),
        ).fetchone()
        if b:
            lines.append(
                f"  SEG {s['seg_num']}  {b['property_name']} ({b['property_code']})  CONF:{b['conf_code']}\n"
                f"    IN:{b['check_in']}  {b['nights']}NT {b['rooms']}RM  RATE:{b['rate_code']} {b['currency']} {b['rate_per_night']:,.0f}/NT  TOT:{b['total_amount']:,.0f}\n"
                f"    GUAR:{b['guarantee'] or '-'}  DEP:{b['deposit'] or '-'}  SI:{b['special_request'] or '-'}"
            )
        else:
            lines.append(f"  SEG {s['seg_num']}  {s['airline']} {s['origin']} {s['dep_date']}  {s['meal']}")
    return "\n".join(lines), True


def cmd_hotel_sell(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.match(r"HS\s*(\d+)(.*)$", up)
    if not m:
        return "USE HS1 (OR HS1/G-CCVI...EXP1228, HS1/DP-CCVI..., HS1/SI-TEXT)", False
    idx = int(m.group(1)) - 1
    opts = m.group(2) or ""
    if not (0 <= idx < len(engine.area.last_hotel_rates)):
        return "RUN HA<CITY><DATE>-<NT> THEN HA<n> BEFORE HS1", False
    rt = engine.area.last_hotel_rates[idx]
    h = rt["property"]
    g_m = re.search(r"/G-([^/]+)", opts)
    dp_m = re.search(r"/DP-([^/]+)", opts)
    si_m = re.search(r"/SI-([^/]+)", opts)
    guar = g_m.group(1).strip() if g_m else ""
    dep = dp_m.group(1).strip() if dp_m else ""
    si = si_m.group(1).strip() if si_m else ""
    conf = _gen_conf("H")
    now = utc_now_iso()
    engine.db.conn.execute(
        """
        INSERT INTO hotel_bookings (
            locator, conf_code, property_code, property_name, chain_code, city_code,
            check_in, nights, rooms, rate_code, rate_per_night, total_amount, currency,
            guarantee, deposit, special_request, status, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            engine.area.pnr.get("locator", ""), conf, h["property_code"], h["name"], h["chain_code"],
            h["city_code"], rt["check_in"], rt["nights"], rt["rooms"], rt["rate_code"],
            rt["rate_per_night"], rt["total"], rt["currency"], guar, dep, si, "HK", now,
        ),
    )
    engine.db.conn.commit()
    seg = {
        "seg_num": len(engine.area.pnr["segments"]) + 1,
        "kind": "HOTEL",
        "airline": h["property_code"],
        "flight_num": rt["rate_code"],
        "rbd": str(rt["rooms"]),
        "dep_date": rt["check_in"],
        "origin": h["city_code"],
        "dest": f"{rt['nights']}NT",
        "dep_time": "1500",
        "arr_time": "1200",
        "day_offset": int(rt["nights"]),
        "status_code": "HK",
        "seat_count": int(rt["rooms"]),
        "equipment": f"{rt['currency']}{rt['total']:.0f}",
        "airline_locator": conf,
        "meal": si or h["name"][:30],
        "stops": 0,
        "origin_terminal": guar[:16],
        "dest_terminal": dep[:16],
        "duration_min": 0,
        "fr24_id": "",
        "raw_entry": up,
    }
    engine.area.pnr["segments"].append(seg)
    engine._add_history("AH", f"HOTEL {h['property_code']} {rt['check_in']} {rt['nights']}NT CONF:{conf}")
    return (
        f"HOTEL SEGMENT SOLD:\n"
        f"  {seg['seg_num']}  HHL {h['chain_code']} HK{rt['rooms']} {h['city_code']} {rt['check_in']}/{rt['nights']}NT {h['name']}\n"
        f"  RATE: {rt['rate_code']} {rt['currency']} {rt['total']:,.0f}   CONF: {conf}"
        + (f"   GUAR: {guar}" if guar else "")
        + (f"   DEP: {dep}" if dep else "")
        + (f"   SI: {si}" if si else "")
    ), True


# ----------------------------------------------------------------------
# Car Rental commands (15):
# CL, CA, CA chain, CAS, CA VT, CA DO, CA CD, CR,
# RTSVCC, CPO, CS, CS G, CS SQ, CVP, GGCAR
# ----------------------------------------------------------------------

def cmd_gg_car(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    rest = up[5:].strip()
    if not rest:
        rows = engine.db.conn.execute("SELECT code, name FROM car_companies ORDER BY code").fetchall()
        return "** GGCAR VENDORS:\n" + "\n".join(f"  {r['code']}  {r['name']}" for r in rows), True
    code = rest[:2]
    topic = rest[2:].strip()
    row = engine.db.conn.execute("SELECT * FROM car_companies WHERE code=?", (code,)).fetchone()
    if not row:
        return f"CAR COMPANY NOT FOUND: {code}", False
    if topic == "SQ":
        return f"** GGCAR{code}SQ - SPECIAL EQUIPMENT\n  {row['equipment_info']}", True
    if topic in {"COV", "INS"}:
        return f"** GGCAR{code}{topic} - COVERAGE\n  {row['coverage_info']}", True
    return (
        f"** GGCAR{code} - {row['name'].upper()}\n"
        f"  PHONE    : {row['phone']}\n"
        f"  POLICY   : {row['policy_summary']}\n"
        f"  COVERAGE : {row['coverage_info']}\n"
        f"  EQUIP    : {row['equipment_info']}"
    ), True


def cmd_car_list(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    rest = up[2:].strip()
    co = ""
    apt = ""
    if len(rest) == 5:
        co, apt = rest[:2], rest[2:]
    elif len(rest) == 3:
        apt = rest
    else:
        return "USE CL<APT> OR CL<VENDOR><APT> E.G. CLPAR OR CLZELHR", False
    rows = engine.db.ensure_city_car_locations(apt, co)
    if not rows:
        return f"NO CAR LOCATIONS FOUND FOR {rest}", False
    lines = [f"** CAR LOCATION LIST ({apt}{' / ' + co if co else ''}):"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"  {i:>2}  {r['loc_code']:<6}  {r['company_code']}  {r['name'][:36]:<36}  HRS:{r['hours']}")
    return engine._set_paged(lines), True


def cmd_car_avail(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # CAS4: car availability from PNR air segment
    if up.startswith("CAS"):
        arg = up[3:].strip()
        segs = engine.area.pnr["segments"]
        seg = None
        if arg.isdigit():
            idx = int(arg) - 1
            if 0 <= idx < len(segs):
                seg = segs[idx]
        else:
            seg = next((s for s in segs if s.get("kind") == "AIR"), None)
        if not seg:
            return "NO AIR SEGMENT FOUND FOR CAS", False
        apt = seg["dest"]
        dt = seg["dep_date"] or format_gds_date(today_ref() + timedelta(days=7))
        up = f"CA{apt}{dt}-2/ARR-{seg.get('arr_time') or '1000'}-1000"

    # Follow-up modifiers: CA.../VT-ECAR, CA.../DO-CDG, CA.../CD-IBM5678
    if engine.area.last_car_params and (up.startswith("CA/") or up.startswith("CA...")):
        tail = re.sub(r"^CA(?:\.\.\.)?", "", up)
        p = dict(engine.area.last_car_params)
        vt_m = re.search(r"/VT-([A-Z*]{1,4})", tail)
        do_m = re.search(r"/DO-([A-Z]{3})", tail)
        cd_m = re.search(r"/CD-([A-Z0-9]+)", tail)
        if vt_m:
            p["vt"] = vt_m.group(1)
        if do_m:
            p["dropoff"] = do_m.group(1)
        if cd_m:
            p["cd"] = cd_m.group(1)
        extra = (
            f"/ARR-{p['arr_times']}"
            + (f"/VT-{p['vt']}" if p.get("vt") else "")
            + (f"/DO-{p['dropoff']}" if p.get("dropoff") else "")
            + (f"/CD-{p['cd']}" if p.get("cd") else "")
        )
        up = f"CA{p.get('company','')}{p['apt']}{p['pickup']}-{p['days']}{extra}"

    parts = up.split("/", 1)
    head = parts[0].strip()
    opts = "/" + parts[1] if len(parts) > 1 else ""
    m = re.fullmatch(r"CA([A-Z]{2})?([A-Z]{3})(\d{1,2}[A-Z]{3}\d{0,2})-(\d+)", head)
    if not m:
        return "USE CA[CO]<APT><DATE>-<DAYS>/ARR-1000-1000 E.G. CALHR15JUN-3/ARR-1000-1000", False
    co, apt, dt_tok, days_s = m.groups()
    d = parse_gds_date(dt_tok)
    if not d:
        return f"INVALID PICKUP DATE: {dt_tok}", False
    d_str = format_gds_date(d)
    days = max(1, int(days_s))
    arr_m = re.search(r"/ARR-([0-9\-]+)", opts)
    arr_times = arr_m.group(1) if arr_m else "1000-1000"
    vt_m = re.search(r"/VT-([A-Z*]{1,4})", opts)
    vt = vt_m.group(1) if vt_m else ""
    do_m = re.search(r"/DO-([A-Z]{3})", opts)
    dropoff = do_m.group(1) if do_m else apt
    cd_m = re.search(r"/CD-([A-Z0-9]+)", opts)
    cd = cd_m.group(1) if cd_m else ""

    locs = engine.db.ensure_city_car_locations(apt, co or "")
    if not locs:
        return f"NO CAR AVAILABILITY AT {apt}", False
    offers: list[dict[str, Any]] = []
    for loc in locs:
        vehicles = json.loads(loc["vehicles_json"])
        for sipp, base_rate in vehicles.items():
            if not _sipp_matches(sipp, vt):
                continue
            rate = float(base_rate)
            if cd:
                rate = round(rate * 0.85, 2)
            drop_fee = 55.0 if dropoff != apt else 0.0
            total = round(rate * days + float(loc["surcharge"]) + drop_fee, 2)
            offers.append(
                {
                    "loc": loc,
                    "company_code": loc["company_code"],
                    "sipp": sipp,
                    "sipp_name": SIPP_NAMES.get(sipp, sipp),
                    "rate_per_day": rate,
                    "drop_fee": drop_fee,
                    "total": total,
                    "currency": loc["currency"],
                    "pickup": d_str,
                    "days": days,
                    "apt": apt,
                    "dropoff": dropoff,
                    "arr_times": arr_times,
                    "cd": cd,
                }
            )
    if not offers:
        return f"NO VEHICLES MATCHING {vt} AT {apt}", False
    offers.sort(key=lambda o: o["total"])
    engine.area.last_car_params = {
        "company": co or "",
        "apt": apt,
        "pickup": d_str,
        "days": days,
        "arr_times": arr_times,
        "vt": vt,
        "dropoff": dropoff if dropoff != apt else "",
        "cd": cd,
    }
    engine.area.last_car_offers = offers
    lines = [
        f"** CAR AVAILABILITY - {apt}->{dropoff}  PU:{d_str}  {days}D  ARR:{arr_times}"
        + (f"  CO:{co}" if co else "")
        + (f"  VT:{vt}" if vt else "")
        + (f"  CD:{cd}" if cd else ""),
        "  LN  CO  LOC     SIPP  CLASS                      DAILY       TOTAL",
    ]
    for i, o in enumerate(offers, start=1):
        lines.append(
            f"  {i:>2}  {o['company_code']:<2}  {o['loc']['loc_code']:<6}  {o['sipp']:<4}  {o['sipp_name'][:25]:<25}  {o['currency']} {o['rate_per_day']:>6,.0f}   {o['currency']} {o['total']:>7,.0f}"
        )
    lines.append("  (CR1 FOR TERMS | CPO<LOC> POLICY | CS1 TO SELL)")
    return engine._set_paged(lines), True


def cmd_car_rate_features(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.fullmatch(r"CR\s*(\d+)(?:/([A-Z]+))?", up)
    if not m:
        return "USE CR1 OR CR1/COV AFTER CA", False
    idx = int(m.group(1)) - 1
    topic = m.group(2) or ""
    if not (0 <= idx < len(engine.area.last_car_offers)):
        return f"CAR OFFER {idx + 1} NOT FOUND (RUN CA FIRST)", False
    o = engine.area.last_car_offers[idx]
    loc = o["loc"]
    co = engine.db.conn.execute("SELECT * FROM car_companies WHERE code=?", (o["company_code"],)).fetchone()
    if topic == "COV":
        return (
            f"** CAR COVERAGE (CR{idx+1}/COV) - {loc['loc_code']} {o['sipp']}\n"
            f"  RATE    : {o['currency']} {loc['coverage_rate']:,.0f}/DAY OPTIONAL CDW/LDW\n"
            f"  DETAILS : {co['coverage_info'] if co else 'Standard CDW/TP'}"
        ), True
    return (
        f"** CAR RATE FEATURES (CR{idx+1}) - {loc['name']} ({o['sipp']})\n"
        f"  PICKUP/DROP : {o['apt']} -> {o['dropoff']}  {o['pickup']} ({o['days']}D)  ARR:{o['arr_times']}\n"
        f"  RATE        : {o['currency']} {o['rate_per_day']:,.0f}/DAY  SURCHARGE:{loc['surcharge']}  TAX:{loc['tax_pct']}%"
        + (f"  ONE-WAY FEE:{o['drop_fee']}" if o["drop_fee"] else "")
        + f"\n  TOTAL       : {o['currency']} {o['total']:,.0f}"
        + (f"  (CD:{o['cd']} 15% APPLIED)" if o["cd"] else "")
        + f"\n  POLICY      : {co['policy_summary'] if co else '-'}"
    ), True


def cmd_car_rtsvcc(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    arg = re.sub(r"^RTSVCC", "", up).strip()
    segs = engine.area.pnr["segments"]
    targets = []
    if arg.isdigit():
        idx = int(arg) - 1
        if 0 <= idx < len(segs) and segs[idx].get("kind") == "CAR":
            targets = [segs[idx]]
    else:
        targets = [s for s in segs if s.get("kind") == "CAR"]
    if not targets:
        return "NO CAR SEGMENT FOUND IN ACTIVE PNR", False
    lines = ["** BOOKED CAR TERMS (RTSVCC):"]
    for s in targets:
        b = engine.db.conn.execute(
            "SELECT * FROM car_bookings WHERE conf_code=? ORDER BY id DESC LIMIT 1",
            (s.get("airline_locator", ""),),
        ).fetchone()
        if b:
            lines.append(
                f"  SEG {s['seg_num']}  {b['company_code']} {b['loc_code']} {b['sipp_code']}  CONF:{b['conf_code']}\n"
                f"    {b['pickup_city']}->{b['dropoff_city']}  PU:{b['pickup_date']}  {b['days']}D  ARR:{b['arr_times']}\n"
                f"    RATE:{b['currency']} {b['rate_per_day']:,.0f}/D  TOT:{b['total_amount']:,.0f}  SQ:{b['equipment'] or '-'}  GUAR:{b['guarantee'] or '-'}"
            )
        else:
            lines.append(f"  SEG {s['seg_num']}  {s['airline']} {s['rbd']} {s['origin']}->{s['dest']} {s['dep_date']}")
    return "\n".join(lines), True


def cmd_car_policy(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    parts = up[3:].strip().split("/", 1)
    loc_code = parts[0].strip()
    topic = parts[1].strip() if len(parts) > 1 else ""
    if len(loc_code) < 5:
        return "USE CPO<VENDOR><APT> E.G. CPOZELHR OR CPOZELHR/TAX", False
    co, apt = loc_code[:2], loc_code[2:5]
    locs = engine.db.ensure_city_car_locations(apt, co)
    if not locs:
        return f"CAR LOCATION NOT FOUND: {loc_code}", False
    loc = locs[0]
    co_row = engine.db.conn.execute("SELECT * FROM car_companies WHERE code=?", (co,)).fetchone()
    if topic == "TAX":
        return f"** CPO {loc['loc_code']}/TAX: LOCAL TAX {loc['tax_pct']}%", True
    if topic == "SUR":
        return f"** CPO {loc['loc_code']}/SUR: AIRPORT SURCHARGE {loc['currency']} {loc['surcharge']}", True
    if topic == "COV":
        return f"** CPO {loc['loc_code']}/COV: {loc['currency']} {loc['coverage_rate']}/DAY  ({co_row['coverage_info'] if co_row else '-'})", True
    if topic == "VEH":
        veh = json.loads(loc["vehicles_json"])
        return f"** CPO {loc['loc_code']}/VEH: " + ", ".join(f"{k}({loc['currency']}{v})" for k, v in veh.items()), True
    return (
        f"** CAR LOCATION POLICY - {loc['name']} ({loc['loc_code']})\n"
        f"  ADDRESS   : {loc['address']}   TEL: {loc['phone']}   HRS: {loc['hours']}\n"
        f"  TAX/SUR   : {loc['tax_pct']}%  /  {loc['currency']} {loc['surcharge']}\n"
        f"  COVERAGE  : {loc['currency']} {loc['coverage_rate']}/DAY  ({co_row['coverage_info'] if co_row else '-'})\n"
        f"  POLICY    : {co_row['policy_summary'] if co_row else '-'}"
    ), True


def cmd_car_sell(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # Direct sell: CSZELHR15JUN-2/VT-ECAR/ARR-1000-1000
    m_dir = re.match(r"CS([A-Z]{2})([A-Z]{3})(\d{1,2}[A-Z]{3}\d{0,2})-(\d+)(.*)$", up)
    m_line = re.match(r"CS\s*(\d+)(.*)$", up)
    offer: dict[str, Any] | None = None
    opts = ""
    if m_dir:
        co, apt, dt_tok, days_s, opts = m_dir.groups()
        d = parse_gds_date(dt_tok)
        if not d:
            return f"INVALID PICKUP DATE: {dt_tok}", False
        vt_m = re.search(r"/VT-([A-Z]{4})", opts)
        sipp = vt_m.group(1) if vt_m else "ECAR"
        locs = engine.db.ensure_city_car_locations(apt, co)
        loc = locs[0]
        veh = json.loads(loc["vehicles_json"])
        rate = float(veh.get(sipp, list(veh.values())[0]))
        days = max(1, int(days_s))
        offer = {
            "loc": loc,
            "company_code": co,
            "sipp": sipp,
            "rate_per_day": rate,
            "total": round(rate * days + float(loc["surcharge"]), 2),
            "currency": loc["currency"],
            "pickup": format_gds_date(d),
            "days": days,
            "apt": apt,
            "dropoff": apt,
            "arr_times": "1000-1000",
            "cd": "",
        }
    elif m_line:
        idx = int(m_line.group(1)) - 1
        opts = m_line.group(2) or ""
        if not (0 <= idx < len(engine.area.last_car_offers)):
            return "RUN CA FIRST (OR DIRECT SELL CSZELHR15JUN-2/VT-ECAR)", False
        offer = engine.area.last_car_offers[idx]
    else:
        return "USE CS1 (WITH OPTIONAL /G-CCVI... OR /SQ-CST) OR CSZELHR15JUN-2/VT-ECAR", False

    g_m = re.search(r"/G-([^/]+)", opts)
    sq_m = re.search(r"/SQ-([^/]+)", opts)
    guar = g_m.group(1).strip() if g_m else ""
    sq = sq_m.group(1).strip() if sq_m else ""
    conf = _gen_conf("C")
    now = utc_now_iso()
    engine.db.conn.execute(
        """
        INSERT INTO car_bookings (
            locator, conf_code, loc_code, company_code, pickup_city, dropoff_city,
            pickup_date, days, arr_times, sipp_code, rate_per_day, total_amount, currency,
            corp_discount, guarantee, equipment, status, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            engine.area.pnr.get("locator", ""), conf, offer["loc"]["loc_code"], offer["company_code"],
            offer["apt"], offer["dropoff"], offer["pickup"], offer["days"], offer["arr_times"],
            offer["sipp"], offer["rate_per_day"], offer["total"], offer["currency"],
            offer["cd"], guar, sq, "HK", now,
        ),
    )
    engine.db.conn.commit()
    seg = {
        "seg_num": len(engine.area.pnr["segments"]) + 1,
        "kind": "CAR",
        "airline": offer["company_code"],
        "flight_num": offer["sipp"],
        "rbd": offer["sipp"][0],
        "dep_date": offer["pickup"],
        "origin": offer["apt"],
        "dest": offer["dropoff"],
        "dep_time": offer["arr_times"][:4] if len(offer["arr_times"]) >= 4 else "1000",
        "arr_time": f"{offer['days']}D",
        "day_offset": int(offer["days"]),
        "status_code": "HK",
        "seat_count": 1,
        "equipment": f"{offer['currency']}{offer['total']:.0f}",
        "airline_locator": conf,
        "meal": sq or offer["loc"]["loc_code"],
        "stops": 0,
        "origin_terminal": guar[:16],
        "dest_terminal": sq[:16],
        "duration_min": 0,
        "fr24_id": "",
        "raw_entry": up,
    }
    engine.area.pnr["segments"].append(seg)
    engine._add_history("AC", f"CAR {offer['company_code']} {offer['sipp']} {offer['apt']} {offer['pickup']} CONF:{conf}")
    return (
        f"CAR SEGMENT SOLD:\n"
        f"  {seg['seg_num']}  CCR {offer['company_code']} HK1 {offer['apt']}-{offer['dropoff']} {offer['pickup']} {offer['days']}D {offer['sipp']}\n"
        f"  TOTAL: {offer['currency']} {offer['total']:,.0f}   CONF: {conf}"
        + (f"   GUAR: {guar}" if guar else "")
        + (f"   SQ: {sq}" if sq else "")
    ), True


def cmd_car_voucher(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # CVP/S2/ET or CVP/S2/VV-FC
    seg_m = re.search(r"/S(\d+)", up)
    vv_m = re.search(r"/VV-([A-Z0-9]+)", up)
    val_type = vv_m.group(1) if vv_m else "FC"
    segs = engine.area.pnr["segments"]
    seg = None
    if seg_m:
        idx = int(seg_m.group(1)) - 1
        if 0 <= idx < len(segs):
            seg = segs[idx]
    else:
        seg = next((s for s in segs if s.get("kind") == "CAR"), None)
    if not seg or seg.get("kind") != "CAR":
        return "NO CAR SEGMENT FOUND FOR CVP (SELL CAR FIRST OR SPECIFY /S<n>)", False
    b = engine.db.conn.execute(
        "SELECT * FROM car_bookings WHERE conf_code=? ORDER BY id DESC LIMIT 1",
        (seg.get("airline_locator", ""),),
    ).fetchone()
    amt = float(b["total_amount"]) if b else 0.0
    cur = b["currency"] if b else engine.config.currency
    conf = seg.get("airline_locator", "")
    vno = _gen_voucher_number(engine)
    now = utc_now_iso()
    issue_date = format_gds_date(today_ref(), True)
    payload = {
        "voucher_number": vno,
        "locator": engine.area.pnr.get("locator", ""),
        "seg_num": seg["seg_num"],
        "conf_code": conf,
        "company_code": seg["airline"],
        "value_type": val_type,
        "amount": amt,
        "currency": cur,
        "issue_date": issue_date,
        "office_id": engine.config.office_id,
        "agent_sine": engine.config.agent_sine,
        "created_at": now,
    }
    engine.db.conn.execute(
        "INSERT INTO car_vouchers (voucher_number, locator, seg_num, conf_code, company_code, value_type, amount, currency, issue_date, office_id, agent_sine, raw_json, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            vno, payload["locator"], seg["seg_num"], conf, seg["airline"], val_type,
            amt, cur, issue_date, engine.config.office_id, engine.config.agent_sine,
            json.dumps(payload), now,
        ),
    )
    engine.db.conn.commit()
    path = engine.db.write_voucher_snapshot(vno, payload)
    engine._add_history("CV", f"CAR E-VOUCHER {vno} SEG {seg['seg_num']} {val_type}")
    return (
        f"** CAR E-VOUCHER ISSUED: {vno}\n"
        f"  VENDOR : {seg['airline']}   CONF: {conf}   VALUE: {val_type} ({cur} {amt:,.0f})\n"
        f"  SAVED  : {path}"
    ), True

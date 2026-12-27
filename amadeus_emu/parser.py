"""Amadeus cryptic command parsing utilities (dates, city pairs, segments, names, SSR, FOP)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

MONTHS = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
MONTH_NAMES = {v: k for k, v in MONTHS.items()}
DAY_LETTERS = {0: "M", 1: "T", 2: "W", 3: "T", 4: "F", 5: "S", 6: "S"}
DAY_ABBR = {0: "MO", 1: "TU", 2: "WE", 3: "TH", 4: "FR", 5: "SA", 6: "SU"}


def today_ref() -> date:
    return date.today()


def format_gds_date(d: date, include_year: bool = False) -> str:
    base = f"{d.day:02d}{MONTH_NAMES[d.month]}"
    return f"{base}{d.year % 100:02d}" if include_year else base


def parse_gds_date(token: str, ref: date | None = None) -> date | None:
    """Parse DDMMM or DDMMMYY (e.g. 15JUL, 03JAN27) into a date."""
    ref_d = ref or today_ref()
    t = token.strip().upper()
    m = re.fullmatch(r"(\d{1,2})([A-Z]{3})(\d{2})?", t)
    if not m:
        return None
    day = int(m.group(1))
    mon = MONTHS.get(m.group(2))
    if not mon:
        return None
    if m.group(3):
        yy = int(m.group(3))
        year = 2000 + yy if yy < 80 else 1900 + yy
        try:
            return date(year, mon, day)
        except ValueError:
            return None
    # Pick closest future date (or today) within 365 days
    for year in (ref_d.year, ref_d.year + 1):
        try:
            cand = date(year, mon, day)
        except ValueError:
            continue
        if cand >= ref_d - timedelta(days=1):
            return cand
    return None


def split_chained_commands(raw: str) -> list[str]:
    """Split semicolon-chained Amadeus entries while preserving empty check."""
    parts = [p.strip() for p in raw.split(";")]
    return [p for p in parts if p]


def expand_number_list(spec: str) -> list[int]:
    """Expand Amadeus line/pax/seg lists like '3', '3-5', '3,5,7-9' into sorted ints."""
    out: list[int] = []
    for chunk in spec.split(","):
        c = chunk.strip()
        if not c:
            continue
        if "-" in c:
            a_s, b_s = c.split("-", 1)
            if a_s.isdigit() and b_s.isdigit():
                a, b = int(a_s), int(b_s)
                if a <= b:
                    out.extend(range(a, b + 1))
        elif c.isdigit():
            out.append(int(c))
    # Preserve order while deduplicating
    seen: set[int] = set()
    uniq: list[int] = []
    for n in out:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def parse_availability(cmd: str) -> dict[str, Any] | None:
    """
    Parse AN / AD / AE / AA / SN / SD / SE / SA / TN entries with full qualifiers:
      AN15JULDELDXB
      AN/15MARDELLHR (7-day range search)
      AN15JULDELDXB/AAI,EK  or /A-AI (preferred / excluded carriers)
      AN15JULDELDXB/FN  /FD  /FC  /O  /B3  /CM  /KC  /XDXB
      AN15JULDELDXB*22MAR
    """
    raw = cmd.strip().upper()
    m_range = re.fullmatch(
        r"(AN|AD|AE|AA|SN|SD|SE|SA|TN)/(\d{1,2}[A-Z]{3}\d{0,2})([A-Z]{3})([A-Z]{3})(.*)",
        raw,
    )
    seven_day = False
    if m_range:
        verb, date_tok, orig, dest, tail = m_range.groups()
        time_tok = ""
        seven_day = True
    else:
        m = re.fullmatch(
            r"(AN|AD|AE|AA|SN|SD|SE|SA|TN)\s*(\d{1,2}[A-Z]{3}\d{0,2})?([A-Z]{3})([A-Z]{3})(\d{4})?(.*)",
            raw,
        )
        if not m:
            return None
        verb, date_tok, orig, dest, time_tok, tail = m.groups()

    dep_date = parse_gds_date(date_tok) if date_tok else (today_ref() + timedelta(days=1))
    if not dep_date:
        return None

    return_date: date | None = None
    carriers: list[str] = []
    exclude_carriers: list[str] = []
    cabin_class: str | None = None
    booking_classes: list[str] = []
    direct_only = False
    direct_or_stop = False
    connecting_only = False
    online_only = False
    min_seats = 0
    via_hub = ""

    if tail:
        ret_m = re.search(r"\*(\d{1,2}[A-Z]{3}\d{0,2})", tail)
        if ret_m:
            return_date = parse_gds_date(ret_m.group(1))
            tail = tail[:ret_m.start()] + tail[ret_m.end():]
        for opt in tail.split("/"):
            o = opt.strip()
            if not o or o.startswith("*"):
                continue
            if o.startswith("A-"):
                exclude_carriers.extend([c.strip() for c in o[2:].split(",") if c.strip()][:3])
            elif o.startswith("A") and len(o) >= 3:
                carriers.extend([c.strip() for c in o[1:].split(",") if c.strip()][:3])
            elif o == "FN":
                direct_only = True
            elif o == "FD":
                direct_or_stop = True
            elif o == "FC":
                connecting_only = True
            elif o == "O":
                online_only = True
            elif re.fullmatch(r"B(\d+)", o):
                min_seats = int(o[1:])
            elif re.fullmatch(r"K[FYCW]", o):
                cabin_class = o[1]
            elif o.startswith("X") and len(o) >= 4:
                via_hub = o[1:4]
            elif o.startswith("C") and len(o) >= 2:
                tok_c = o[1:].replace(",", "")
                # Single cabin C{F,C,W,Y} vs booking class filter /CM or /CY,M,B
                if len(tok_c) == 1 and tok_c in {"F", "W", "Y", "C"} and o == f"C{tok_c}":
                    booking_classes = [tok_c]
                    cabin_class = cabin_class or tok_c
                else:
                    booking_classes = [ch for ch in tok_c if ch.isalpha()][:3]

    return {
        "verb": verb,
        "dep_date": dep_date,
        "dep_date_str": format_gds_date(dep_date),
        "origin": orig,
        "dest": dest,
        "dep_time": time_tok or "",
        "return_date": return_date,
        "return_date_str": format_gds_date(return_date) if return_date else "",
        "carriers": carriers,
        "exclude_carriers": exclude_carriers,
        "cabin_class": cabin_class,
        "booking_classes": booking_classes,
        "direct_only": direct_only,
        "direct_or_stop": direct_or_stop,
        "connecting_only": connecting_only,
        "online_only": online_only,
        "min_seats": min_seats,
        "via_hub": via_hub,
        "seven_day": seven_day,
    }


def parse_nm(cmd: str) -> list[dict[str, str]]:
    """
    Parse Amadeus NM entries:
      NM1SMITH/JOHN MR
      NM2SMITH/JOHN MR/JANE MRS
      NM1SMITH/TOM(CHD/12MAY18)
      NM1SMITH/JOHN MR(INF/BABY/01JAN26)
      NM1DOE/JANE MS/P1 (ignored extra)
    """
    body = cmd.strip().upper()
    if body.startswith("NM"):
        body = body[2:].strip()
    if not body:
        return []

    pax_list: list[dict[str, str]] = []
    # Split multiple family groups separated by space only when followed by digit + word/word
    groups = re.split(r"(?<=\S)\s+(?=\d+[A-Z])", body)
    # Wait: handles "NM1SMITH/JOHN MR" without splitting before MR.
    for grp in groups:
        m = re.match(r"^(\d+)([A-Z\-\s']+?)/(.+)$", grp.strip())
        if not m:
            continue
        count = int(m.group(1))
        surname = m.group(2).strip()
        rest = m.group(3).strip()
        # Handle infant / child annotations attached to names
        given_parts = [p.strip() for p in rest.split("/") if p.strip()]
        # Re-join accidentally split CHD/12MAY18 or INF/BABY/01JAN26 inside parentheses
        merged: list[str] = []
        i = 0
        while i < len(given_parts):
            tok = given_parts[i]
            while tok.count("(") > tok.count(")") and i + 1 < len(given_parts):
                i += 1
                tok = tok + "/" + given_parts[i]
            merged.append(tok)
            i += 1

        for idx, g_raw in enumerate(merged):
            if idx >= max(count, len(merged)):
                break
            pax_type = "ADT"
            dob = ""
            inf_name = ""
            inf_dob = ""
            clean = g_raw

            inf_m = re.search(r"\(INF/([^/)]+?)(?:/([^)]+))?\)", clean)
            if inf_m:
                inf_name = inf_m.group(1).strip()
                inf_dob = (inf_m.group(2) or "").strip()
                clean = (clean[:inf_m.start()] + clean[inf_m.end():]).strip()

            chd_m = re.search(r"\((CHD|CNN|YTH|STU|SRC)(?:/([^)]+))?\)", clean)
            if chd_m:
                pax_type = chd_m.group(1)
                dob = (chd_m.group(2) or "").strip()
                clean = (clean[:chd_m.start()] + clean[chd_m.end():]).strip()

            # Trailing title MR/MRS/MS/MISS/MSTR/DR/PROF
            title = ""
            t_m = re.search(r"\s+(MR|MRS|MS|MISS|MSTR|DR|PROF|CHD|INF)$", clean)
            if t_m:
                title = t_m.group(1)
                clean = clean[:t_m.start()].strip()

            pax_list.append(
                {
                    "surname": surname,
                    "first_name": clean,
                    "title": title,
                    "pax_type": pax_type,
                    "dob": dob,
                    "infant_name": inf_name,
                    "infant_dob": inf_dob,
                }
            )
    return pax_list


def parse_ss_short(cmd: str) -> dict[str, Any] | None:
    """
    Parse short sell from availability:
      SS1Y1
      SS2J3
      SS2ID3  (connecting flight, different classes: I leg 1, D leg 2)
      SS1K1*12 (round-trip / return leg)
      SS1Y1*Y11
      SS1I1/PE (priority waitlist)
    """
    c = cmd.strip().upper()
    waitlist = False
    if c.endswith("/PE"):
        waitlist = True
        c = c[:-3].strip()
    m = re.fullmatch(r"SS\s*(\d+)([A-Z])([A-Z])?(\d+)(?:\*([A-Z])?(\d+))?", c)
    if not m:
        return None
    seats, rbd1, rbd2_conn, line1, rbd_ret, line2 = m.groups()
    legs: list[tuple[int, str]]
    if rbd2_conn and not line2:
        # SS2ID3 -> sell line 3 in rbd1, next line 4 (if conn) in rbd2_conn
        legs = [(int(line1), rbd1), (int(line1) + 1, rbd2_conn)]
        conn_diff = True
    else:
        legs = [(int(line1), rbd1)] + ([(int(line2), rbd_ret or rbd1)] if line2 else [])
        conn_diff = False
    return {
        "mode": "short",
        "seats": int(seats),
        "legs": legs,
        "waitlist": waitlist,
        "conn_diff": conn_diff,
    }


def parse_ss_long(cmd: str) -> dict[str, Any] | None:
    """
    Parse long sell including GK (ghost), PK (passive), NN/HN (group):
      SS EK001 Y 15JUL DXBLHR 1
      SSAI101Y15MARBOMDEL1
      SSAI302Y15MARDELBOMGK1
      SSUA293T25DECMEXLAXPK1
      SSAI101G15MARBOMDELNN15
    """
    c = cmd.strip().upper()
    m = re.fullmatch(
        r"SS\s*([A-Z0-9]{2})\s*(\d{1,4})\s*([A-Z])\s*(\d{1,2}[A-Z]{3}\d{0,2})\s*([A-Z]{3})([A-Z]{3})\s*(NN|HK|LL|GK|PK|HN|HL)?(\d+)",
        c,
    )
    if not m:
        return None
    airline, fnum, rbd, d_tok, orig, dest, act_code, seats = m.groups()
    dep_date = parse_gds_date(d_tok)
    if not dep_date:
        return None
    status = act_code or "HK"
    if status == "NN":
        status = "HN"
    return {
        "mode": "long",
        "airline": airline,
        "flight_num": fnum.lstrip("0") or "0",
        "rbd": rbd,
        "dep_date": dep_date,
        "dep_date_str": format_gds_date(dep_date),
        "origin": orig,
        "dest": dest,
        "seats": int(seats),
        "action_code": act_code or "HK",
        "status_code": status,
    }


def parse_sr_docs(content: str) -> dict[str, str]:
    """
    Parse SR DOCS YY HK1-P-IND-Z1234567-IND-15MAY90-M-14MAY30-SHARMA-AARAV
    (or shortened SR DOCS P/IND/Z1234567/IND/15MAY90/M/14MAY30/SHARMA/AARAV)
    """
    c = content.strip().upper()
    # Strip trailing /P1 /S1 references
    c = re.sub(r"/P\d+(/S\d+)?$", "", c).strip()
    parts = re.split(r"[\-/]", c)
    # Find 'P' token (passport doc type)
    for idx, p in enumerate(parts):
        if p == "P" and len(parts) >= idx + 7:
            return {
                "doc_type": "P",
                "passport_country": parts[idx + 1] if len(parts) > idx + 1 else "",
                "passport_no": parts[idx + 2] if len(parts) > idx + 2 else "",
                "nationality": parts[idx + 3] if len(parts) > idx + 3 else "",
                "dob": parts[idx + 4] if len(parts) > idx + 4 else "",
                "gender": parts[idx + 5] if len(parts) > idx + 5 else "",
                "passport_expiry": parts[idx + 6] if len(parts) > idx + 6 else "",
                "surname": parts[idx + 7] if len(parts) > idx + 7 else "",
                "first_name": parts[idx + 8] if len(parts) > idx + 8 else "",
            }
    return {}


def parse_refs(text: str) -> tuple[str, str, str]:
    """Extract trailing /P1 and /S1 references from an element body."""
    pax_ref = ""
    seg_ref = ""
    clean = text.strip()
    pm = re.search(r"/P(\d+(?:[,\-]\d+)*)\b", clean, re.IGNORECASE)
    if pm:
        pax_ref = f"P{pm.group(1)}"
        clean = (clean[:pm.start()] + clean[pm.end():]).strip()
    sm = re.search(r"/S(\d+(?:[,\-]\d+)*)\b", clean, re.IGNORECASE)
    if sm:
        seg_ref = f"S{sm.group(1)}"
        clean = (clean[:sm.start()] + clean[sm.end():]).strip()
    return clean, pax_ref, seg_ref


def format_duration(minutes: int) -> str:
    h, m = divmod(max(0, int(minutes)), 60)
    return f"{h:02d}:{m:02d}"


def mask_card_number(fop: str) -> str:
    """Mask credit card PAN digits inside FP CC... for display."""
    def _repl(match: re.Match[str]) -> str:
        prefix, digits = match.group(1), match.group(2)
        if len(digits) <= 8:
            return prefix + digits
        return f"{prefix}{digits[:4]}{'X' * (len(digits) - 8)}{digits[-4:]}"
    return re.sub(r"(CC[A-Z]{2})(\d{12,19})", _repl, fop.upper())


def parse_date_from_iso(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return format_gds_date(dt.date(), include_year=True)
    except ValueError:
        return iso_str[:10]

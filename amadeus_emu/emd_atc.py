"""EMD/Ancillaries (FXK, FXG, TTM, TQM, TMC, TMI, TMX, EGVD, EWD), TGAD, Fare Follow-ups, ATC Exchange & Refund extensions."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from .db import utc_now_iso
from .extra_data import FARE_FAMILIES
from .parser import format_gds_date, mask_card_number, today_ref
from .pricing import convert_amount

if TYPE_CHECKING:
    from .engine import AmadeusEngine


def _gen_emd_number(engine: AmadeusEngine, prefix: str) -> str:
    pfx = prefix.zfill(3)[:3]
    row = engine.db.conn.execute(
        "SELECT MAX(emd_number) AS m FROM emds WHERE airline_prefix=?", (pfx,)
    ).fetchone()
    if row and row["m"] and str(row["m"]).isdigit():
        nxt = int(str(row["m"])[3:]) + 1
    else:
        nxt = 4500000001
    return f"{pfx}{nxt:010d}"


# ----------------------------------------------------------------------
# Pre-Ticketing / Interline & EMD Readiness
# ----------------------------------------------------------------------

def cmd_tgad(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # TGAD-BA/UA or TGAD-BA
    m = re.fullmatch(r"TGAD-?([A-Z0-9]{2})(?:/([A-Z0-9]{2}))?", up)
    if not m:
        return "USE TGAD-<CARRIER>[/<PARTNER>] E.G. TGAD-BA/UA", False
    c1, c2 = m.groups()
    if c2:
        row = engine.db.conn.execute(
            "SELECT * FROM interline_agreements WHERE validating_carrier=? AND partner_carrier=?",
            (c1, c2),
        ).fetchone()
        if not row:
            return f"NO INTERLINE AGREEMENT ON FILE FOR {c1}/{c2} (T=TKT P=PAPER E=ETKT D=BAG)", True
        return f"** TGAD-{c1}/{c2}: {row['flags']}  (T=TICKETING  P=PAPER  E=E-TICKET  D=INTERLINE BAG)", True
    rows = engine.db.conn.execute(
        "SELECT partner_carrier, flags FROM interline_agreements WHERE validating_carrier=? ORDER BY partner_carrier",
        (c1,),
    ).fetchall()
    if not rows:
        return f"NO INTERLINE AGREEMENTS FOUND FOR {c1}", True
    return f"** TGAD-{c1} INTERLINE AGREEMENTS:\n  " + "  ".join(f"{r['partner_carrier']}:{r['flags']}" for r in rows), True


def cmd_egvd(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.search(r"/C([A-Z]{2})", up)
    cc = m.group(1) if m else "IN"
    rows = engine.db.conn.execute(
        "SELECT * FROM emd_ready_carriers WHERE country_code=? ORDER BY carrier", (cc,)
    ).fetchall()
    if not rows:
        # Provide global list fallback
        rows = engine.db.conn.execute(
            "SELECT DISTINCT carrier, emd_a, emd_s, 'Global BSP EMD-A/S' AS notes FROM emd_ready_carriers ORDER BY carrier LIMIT 15"
        ).fetchall()
        hdr = f"** EMD-READY CARRIERS (DEFAULT / {cc}):"
    else:
        hdr = f"** EMD-READY CARRIERS - COUNTRY {cc}:"
    lines = [hdr, "  CX   EMD-A   EMD-S   NOTES"]
    for r in rows:
        lines.append(f"  {r['carrier']:<3}  {'YES' if r['emd_a'] else 'NO ':<6}  {'YES' if r['emd_s'] else 'NO ':<6}  {r['notes']}")
    return "\n".join(lines), True


# ----------------------------------------------------------------------
# EMD & Ancillary Services (8 commands + EWD)
# ----------------------------------------------------------------------

def cmd_fxk(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    carrier_m = re.search(r"/A([A-Z0-9]{2})", up)
    carrier = carrier_m.group(1) if carrier_m else ""
    if not carrier and engine.area.pnr["segments"]:
        air = next((s for s in engine.area.pnr["segments"] if s.get("kind") == "AIR"), None)
        carrier = air["airline"] if air else ""
    rows = []
    if carrier:
        rows = engine.db.conn.execute(
            "SELECT * FROM ancillary_catalog WHERE carrier=? ORDER BY price_usd ASC", (carrier,)
        ).fetchall()
    if not rows:
        rows = engine.db.conn.execute(
            "SELECT * FROM ancillary_catalog WHERE carrier='YY' ORDER BY price_usd ASC"
        ).fetchall()
    lines = [f"** ANCILLARY SERVICES CATALOGUE (FXK) - {carrier or 'ALL'} ({engine.config.currency}):"]
    lines.append("  LN  SSR   RFISC  TYPE   PRICE       SERVICE")
    for i, r in enumerate(rows, start=1):
        amt = convert_amount(engine.db, float(r["price_usd"]), "USD", engine.config.currency)
        lines.append(
            f"  {i:>2}  {r['ssr_code']:<4}  {r['rfisc']:<5}  {r['emd_type']:<5}  {amt:>9,.0f}   {r['name']}"
        )
    return "\n".join(lines), True


def _create_tsm_entry(engine: AmadeusEngine, carrier: str, ssr_code: str, pax_ref: str = "P1", seg_ref: str = "") -> dict[str, Any]:
    row = engine.db.conn.execute(
        "SELECT * FROM ancillary_catalog WHERE carrier=? AND ssr_code=? LIMIT 1", (carrier, ssr_code)
    ).fetchone()
    if not row:
        row = engine.db.conn.execute(
            "SELECT * FROM ancillary_catalog WHERE carrier='YY' AND ssr_code=? LIMIT 1", (ssr_code,)
        ).fetchone()
    if row:
        rfisc, desc, price_usd, emd_type = row["rfisc"], row["name"], float(row["price_usd"]), row["emd_type"]
    else:
        rfisc, desc, price_usd, emd_type = "099", f"Ancillary {ssr_code}", 50.0, "EMD-S"
    amt = convert_amount(engine.db, price_usd, "USD", engine.config.currency)
    loc = engine.area.pnr.get("locator", "")
    mx = engine.db.conn.execute("SELECT COALESCE(MAX(tsm_num), 0) AS m FROM tsms WHERE locator=?", (loc,)).fetchone()
    tnum = int(mx["m"]) + 1
    now = utc_now_iso()
    engine.db.conn.execute(
        """
        INSERT INTO tsms (locator, tsm_num, carrier, ssr_code, rfisc, description, pax_ref, seg_ref, emd_type, base_amount, currency, fop, commission, status, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (loc, tnum, carrier, ssr_code, rfisc, desc, pax_ref, seg_ref, emd_type, amt, engine.config.currency, "", "0", "ACTIVE", now),
    )
    engine.db.conn.commit()
    return {"tsm_num": tnum, "carrier": carrier, "ssr_code": ssr_code, "rfisc": rfisc, "description": desc, "emd_type": emd_type, "base_amount": amt, "currency": engine.config.currency}


def cmd_fxg(engine: AmadeusEngine) -> tuple[str, bool]:
    pnr = engine.area.pnr
    sr_els = [e for e in pnr["elements"] if e["elem_type"] == "SR" and "DOCS" not in e["content"].upper()]
    if not sr_els:
        return "NO ANCILLARY SSR FOUND IN PNR (ADD E.G. SR XBAG OR SR WCHR FIRST)", False
    air = next((s for s in pnr["segments"] if s.get("kind") == "AIR"), None)
    carrier = air["airline"] if air else "YY"
    created = []
    for e in sr_els:
        code = e["content"].split()[0].split("-")[0][:4].upper()
        tsm = _create_tsm_entry(engine, carrier, code, e.get("pax_ref") or "P1", e.get("seg_ref") or "")
        created.append(f"  M{tsm['tsm_num']}  {tsm['carrier']}  {tsm['ssr_code']} ({tsm['rfisc']})  {tsm['emd_type']}  {tsm['currency']} {tsm['base_amount']:,.0f}  {tsm['description']}")
    engine._add_history("TM", f"CREATED {len(created)} TSM(S) VIA FXG")
    return "** FXG - TSM(S) CREATED:\n" + "\n".join(created), True


def cmd_tmc(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # TMC/L6/VBA
    lm = re.search(r"/L(\d+)", up)
    vm = re.search(r"/V([A-Z0-9]{2})", up)
    pnr = engine.area.pnr
    target_el = None
    if lm:
        line = int(lm.group(1))
        target_el = next((e for e in pnr["elements"] if e["line_num"] == line), None)
    else:
        target_el = next((e for e in pnr["elements"] if e["elem_type"] == "SR"), None)
    if not target_el:
        return "SPECIFY SSR LINE E.G. TMC/L6/VBA", False
    code = target_el["content"].split()[0].split("-")[0][:4].upper()
    air = next((s for s in pnr["segments"] if s.get("kind") == "AIR"), None)
    carrier = vm.group(1) if vm else (air["airline"] if air else "YY")
    tsm = _create_tsm_entry(engine, carrier, code, target_el.get("pax_ref") or "P1", target_el.get("seg_ref") or "")
    engine._add_history("TM", f"TMC M{tsm['tsm_num']} {carrier} {code}")
    return f"TSM M{tsm['tsm_num']} CREATED: {carrier} {code} ({tsm['emd_type']})  {tsm['currency']} {tsm['base_amount']:,.0f}", True


def cmd_tqm(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    loc = engine.area.pnr.get("locator", "")
    rows = engine.db.conn.execute(
        "SELECT * FROM tsms WHERE locator=? AND status!='DELETED' ORDER BY tsm_num ASC", (loc,)
    ).fetchall()
    if not rows:
        return "NO STORED TSMS (USE FXG OR TMC/L<n>/V<AL>)", False
    lines = ["** STORED TRANSITIONAL STORED MISCELLANEOUS (TSM):"]
    for r in rows:
        fop = mask_card_number(r["fop"]) if r["fop"] else "(NO FP)"
        lines.append(
            f"  M{r['tsm_num']}  [{r['status']}]  {r['carrier']}  {r['ssr_code']}/{r['rfisc']}  {r['emd_type']}  "
            f"{r['currency']} {r['base_amount']:,.0f}  FOP:{fop}  COMM:{r['commission']}"
        )
    return "\n".join(lines), True


def cmd_tmi(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    # TMI/FP-CASH, TMI/FM-5, TMI/M1/FP-CASH
    loc = engine.area.pnr.get("locator", "")
    m_num = re.search(r"/M(\d+)", up)
    fp_m = re.search(r"/FP-([^/]+)", up)
    fm_m = re.search(r"/FM-([^/]+)", up)
    if not fp_m and not fm_m:
        return "USE TMI/FP-CASH OR TMI/M1/FM-5", False
    rows = engine.db.conn.execute(
        "SELECT * FROM tsms WHERE locator=? AND status='ACTIVE' ORDER BY tsm_num", (loc,)
    ).fetchall()
    if not rows:
        return "NO ACTIVE TSM TO UPDATE", False
    targets = [r for r in rows if not m_num or int(r["tsm_num"]) == int(m_num.group(1))]
    if not targets:
        return f"TSM M{m_num.group(1)} NOT FOUND", False
    for t in targets:
        if fp_m:
            engine.db.conn.execute("UPDATE tsms SET fop=? WHERE id=?", (fp_m.group(1).strip(), t["id"]))
        if fm_m:
            engine.db.conn.execute("UPDATE tsms SET commission=? WHERE id=?", (fm_m.group(1).strip(), t["id"]))
    engine.db.conn.commit()
    return f"UPDATED {len(targets)} TSM(S)" + (f" FP:{fp_m.group(1)}" if fp_m else "") + (f" FM:{fm_m.group(1)}" if fm_m else ""), True


def cmd_tmx(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    loc = engine.area.pnr.get("locator", "")
    m_num = re.search(r"/M(\d+)", up)
    if "/ALL" in up:
        engine.db.conn.execute("UPDATE tsms SET status='DELETED' WHERE locator=?", (loc,))
        engine.db.conn.commit()
        return "ALL TSMS DELETED", True
    if not m_num:
        return "USE TMX/M1 OR TMX/ALL", False
    cur = engine.db.conn.execute(
        "UPDATE tsms SET status='DELETED' WHERE locator=? AND tsm_num=?", (loc, int(m_num.group(1)))
    )
    engine.db.conn.commit()
    if cur.rowcount == 0:
        return f"TSM M{m_num.group(1)} NOT FOUND", False
    return f"TSM M{m_num.group(1)} DELETED", True


def cmd_ttm(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    loc = engine.area.pnr.get("locator", "")
    m_num = re.search(r"/M(\d+)", up)
    rows = engine.db.conn.execute(
        "SELECT * FROM tsms WHERE locator=? AND status='ACTIVE' ORDER BY tsm_num", (loc,)
    ).fetchall()
    if not rows:
        return "NO ACTIVE TSM TO ISSUE EMD (RUN FXG OR TMC FIRST)", False
    targets = [r for r in rows if not m_num or int(r["tsm_num"]) == int(m_num.group(1))]
    if not targets:
        return f"TSM M{m_num.group(1)} NOT FOUND", False
    pax = engine.area.pnr["passengers"][0] if engine.area.pnr["passengers"] else {"surname": "PAX", "first_name": "TEST", "title": ""}
    pax_name = f"{pax['surname']}/{pax['first_name']} {pax.get('title','')}".strip()
    now = utc_now_iso()
    issue_date = format_gds_date(today_ref(), True)
    issued = []
    for t in targets:
        al = engine.db.get_airline(t["carrier"])
        pfx = al["prefix"] if al and al["prefix"] else "999"
        emd_no = _gen_emd_number(engine, pfx)
        fop = t["fop"] or "CASH"
        payload = {
            "emd_number": emd_no,
            "airline_prefix": pfx,
            "validating_carrier": t["carrier"],
            "locator": loc,
            "tsm_num": t["tsm_num"],
            "pax_name": pax_name,
            "ssr_code": t["ssr_code"],
            "rfisc": t["rfisc"],
            "description": t["description"],
            "emd_type": t["emd_type"],
            "amount": float(t["base_amount"]),
            "currency": t["currency"],
            "fop": mask_card_number(fop),
            "status": "OPEN",
            "issue_date": issue_date,
            "office_id": engine.config.office_id,
            "agent_sine": engine.config.agent_sine,
            "created_at": now,
        }
        engine.db.conn.execute(
            """
            INSERT INTO emds (
                emd_number, airline_prefix, validating_carrier, locator, tsm_num, pax_name,
                ssr_code, rfisc, description, emd_type, amount, currency, fop, status,
                issue_date, office_id, agent_sine, raw_json, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                emd_no, pfx, t["carrier"], loc, t["tsm_num"], pax_name, t["ssr_code"],
                t["rfisc"], t["description"], t["emd_type"], float(t["base_amount"]),
                t["currency"], mask_card_number(fop), "OPEN", issue_date,
                engine.config.office_id, engine.config.agent_sine, json.dumps(payload), now,
            ),
        )
        engine.db.conn.execute("UPDATE tsms SET status='ISSUED' WHERE id=?", (t["id"],))
        engine.db.conn.execute(
            "INSERT INTO sales_journal (office_id, agent_sine, trans_type, ticket_number, locator, pax_name, fop, base_fare, tax_amount, total_amount, commission, currency, trans_date, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                engine.config.office_id, engine.config.agent_sine, "EMDA" if t["emd_type"] == "EMD-A" else "EMDS",
                emd_no, loc, pax_name, mask_card_number(fop), float(t["base_amount"]), 0.0,
                float(t["base_amount"]), 0.0, t["currency"], issue_date, now,
            ),
        )
        engine.db.conn.commit()
        path = engine.db.write_emd_snapshot(emd_no, payload)
        engine.area.last_emd = emd_no
        issued.append(f"  {emd_no}  {t['emd_type']}  {t['ssr_code']}  {t['currency']} {t['base_amount']:,.0f}  (SAVED: {path})")
    engine._add_history("EM", f"ISSUED {len(issued)} EMD(S)")
    return "** OK EMD ISSUED:\n" + "\n".join(issued), True


def cmd_ewd(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.search(r"(\d{13})", up)
    emd_no = m.group(1) if m else engine.area.last_emd
    if not emd_no and engine.area.pnr.get("locator"):
        r = engine.db.conn.execute(
            "SELECT emd_number FROM emds WHERE locator=? ORDER BY created_at DESC LIMIT 1",
            (engine.area.pnr["locator"],),
        ).fetchone()
        emd_no = r["emd_number"] if r else ""
    if not emd_no:
        r = engine.db.conn.execute("SELECT emd_number FROM emds ORDER BY created_at DESC LIMIT 1").fetchone()
        emd_no = r["emd_number"] if r else ""
    if not emd_no:
        return "NO EMD RECORD FOUND (ISSUE WITH FXG -> TTM)", False
    row = engine.db.conn.execute("SELECT * FROM emds WHERE emd_number=?", (emd_no,)).fetchone()
    if not row:
        return f"EMD NOT FOUND: {emd_no}", False
    return (
        f"** EMD DISPLAY  {row['emd_number']}  [{row['status']}]\n"
        f"  TYPE    : {row['emd_type']}   LOCATOR: {row['locator'] or '-'}   CARRIER: {row['validating_carrier']}\n"
        f"  PASSNGR : {row['pax_name']}   SSR: {row['ssr_code']} / RFISC: {row['rfisc']}\n"
        f"  SERVICE : {row['description']}\n"
        f"  AMOUNT  : {row['currency']} {row['amount']:,.0f}   FOP: {row['fop']}   DATE: {row['issue_date']}"
    ), True


# ----------------------------------------------------------------------
# Fare Rule follow-ups (FQQ, FQF, FWR), TST History (TTH), Ticket History (TWH)
# ----------------------------------------------------------------------

def cmd_fqq(engine: AmadeusEngine) -> tuple[str, bool]:
    tsts = [t for t in engine.area.pnr["tsts"] if t.get("status") != "DELETED"]
    if not tsts:
        return "NO PRICED FARE IMAGE (RUN FXP OR FXB FIRST)", False
    t = tsts[-1]
    taxes = json.loads(t["taxes_json"]) if isinstance(t["taxes_json"], str) else t["taxes_json"]
    return (
        f"** FQQ - FARE IMAGE (TST T{t['tst_num']})\n"
        f"  VAL CX   : {t['validating_carrier']}   FB: {','.join(json.loads(t['fare_basis_json']))}   BAG: {t['baggage']}\n"
        f"  BASE     : {t['currency']} {t['base_fare']:,.0f}\n"
        f"  TAXES    : {t['currency']} {t['total_tax']:,.0f}  ({', '.join(f'{k}:{v:,.0f}' for k,v in taxes.items())})\n"
        f"  TOTAL    : {t['currency']} {t['total_amount']:,.0f}\n"
        f"  FARE CALC: {t['fare_calc']}"
    ), True


def cmd_fqf(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    m = re.fullmatch(r"FQF\s*(\d+)?", up)
    idx = (int(m.group(1)) - 1) if (m and m.group(1)) else 0
    if engine.area.last_fqd and 0 <= idx < len(engine.area.last_fqd):
        f = engine.area.last_fqd[idx]
        fam_name = "FLEX" if f["refundable"] else ("LIGHT" if f["baggage"] == "0PC" else "CLASSIC")
        if f["cabin"] == "C":
            fam_name = "BUSINESS"
        elif f["cabin"] == "F":
            fam_name = "FIRST"
        fam = FARE_FAMILIES[fam_name]
        return (
            f"** FQF{idx+1} - FARE FAMILY DETAILS: {fam_name}\n"
            f"  FARE BASIS : {f['fare_basis']} ({f['carrier']})   RBD: {f['rbd']}   CABIN: {f['cabin']}\n"
            f"  BAGGAGE    : {f['baggage']}   SEAT: {fam['seat']}   REFUNDABLE: {'YES' if f['refundable'] else 'NO'}\n"
            f"  BENEFITS   : {fam['desc']}"
        ), True
    lines = ["** FARE FAMILIES (FQF):"]
    for name, info in FARE_FAMILIES.items():
        lines.append(f"  {name:<10}  BAG:{info['baggage']}  REF:{'Y' if info['refundable'] else 'N'}  SEAT:{info['seat']:<9}  {info['desc']}")
    return "\n".join(lines), True


def cmd_fwr(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    tsts = [t for t in engine.area.pnr["tsts"] if t.get("status") != "DELETED"]
    if not tsts:
        return "NO STORED TST FOR MINI RULES (RUN FXP FIRST)", False
    m = re.search(r"/T(\d+)", up)
    t = next((x for x in tsts if not m or int(x["tst_num"]) == int(m.group(1))), tsts[-1])
    fbs = json.loads(t["fare_basis_json"])
    chg_fee = round(convert_amount(engine.db, 2000.0, "INR", t["currency"]), 0)
    cxl_fee = round(convert_amount(engine.db, 3500.0, "INR", t["currency"]), 0)
    return (
        f"** FWR - MINI RULES FOR TST T{t['tst_num']} ({','.join(fbs)})\n"
        f"  CHANGE BEFORE DEP : PERMITTED - FEE {t['currency']} {chg_fee:,.0f}\n"
        f"  CANCEL BEFORE DEP : PERMITTED - FEE {t['currency']} {cxl_fee:,.0f}\n"
        f"  NO-SHOW PENALTY   : {t['currency']} {cxl_fee * 1.5:,.0f}\n"
        f"  BAGGAGE ALLOWANCE : {t['baggage']}   MAX STAY: 12M"
    ), True


def cmd_tth(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    loc = engine.area.pnr.get("locator", "")
    rows = engine.db.conn.execute(
        "SELECT * FROM tst_history WHERE locator=? ORDER BY id ASC", (loc,)
    ).fetchall()
    if not rows:
        return f"NO TST HISTORY FOR {loc or 'UNSAVED PNR'}", True
    lines = [f"** TST HISTORY (TTH) - {loc or 'DRAFT'} (A=ADD C=CHANGE X=DELETE):"]
    for r in rows:
        lines.append(f"  T{r['tst_num']}  {r['action']:<2}  {r['details']:<44}  {r['agent_sine']} {r['timestamp'][:19]}")
    return "\n".join(lines), True


def cmd_twh(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    tkt_no = engine._resolve_ticket_arg(up)
    if not tkt_no:
        return "NO TICKET SPECIFIED FOR TWH", False
    rows = engine.db.conn.execute(
        "SELECT * FROM ticket_history WHERE ticket_number=? ORDER BY id ASC", (tkt_no,)
    ).fetchall()
    if not rows:
        # Derive baseline event from ticket row
        t = engine.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone()
        if not t:
            return f"TICKET NOT FOUND: {tkt_no}", False
        return (
            f"** E-TICKET HISTORY (TWH) - {tkt_no}\n"
            f"  001  ISS  ISSUED {t['issue_date']} STATUS:{t['status']} {t['currency']} {t['total_amount']:,.0f}  {t['agent_sine']}"
        ), True
    lines = [f"** E-TICKET HISTORY (TWH) - {tkt_no}:"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"  {i:03d}  {r['action']:<4}  {r['details']:<44}  {r['agent_sine']} {r['timestamp'][:19]}")
    return "\n".join(lines), True


# ----------------------------------------------------------------------
# ATC Exchange / Reissue / Revalidation (FXF, FXQ, FXE, FXO, TQR, FXI, TTP/ETRV, TTP/EXCH)
# ----------------------------------------------------------------------

def cmd_atc_price(engine: AmadeusEngine, up: str) -> tuple[str, bool]:
    verb = up.split("/")[0].split()[0]
    pnr = engine.area.pnr
    if not pnr["segments"]:
        return f"NO SEGMENTS IN PNR FOR {verb}", False
    tkt_no = engine._resolve_ticket_arg(up)
    if not tkt_no:
        return f"NO ORIGINAL E-TICKET FOUND FOR {verb} (ISSUE TICKET FIRST)", False
    orig = engine.db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (tkt_no,)).fetchone()
    if not orig:
        return f"ORIGINAL TICKET NOT FOUND: {tkt_no}", False
    cur = orig["currency"]
    involuntary = verb == "FXI"
    penalty = 0.0 if involuntary else round(convert_amount(engine.db, 2500.0, "INR", cur), 0)
    add_coll = 0.0 if involuntary else (round(float(orig["base_fare"]) * 0.05, 0) if verb in {"FXF", "FXQ"} else 0.0)
    tax_diff = 0.0 if involuntary else round(float(orig["total_tax"]) * 0.02, 0)
    total_due = round(penalty + add_coll + tax_diff, 2)
    panel = {
        "verb": verb,
        "orig_ticket": tkt_no,
        "currency": cur,
        "orig_base": float(orig["base_fare"]),
        "new_base": round(float(orig["base_fare"]) + add_coll, 2),
        "add_coll": add_coll,
        "tax_diff": tax_diff,
        "penalty": penalty,
        "total_due": total_due,
        "involuntary": involuntary,
        "fop": orig["fop"],
        "validating_carrier": orig["validating_carrier"],
    }
    engine.area.last_atc_panel = panel
    if verb in {"FXQ", "FXO", "FXI"}:
        next_num = max([int(t["tst_num"]) for t in pnr["tsts"]], default=0) + 1
        tst = {
            "locator": pnr.get("locator", ""),
            "tst_num": next_num,
            "pax_refs_json": json.dumps([p["pax_num"] for p in pnr["passengers"]] or [1]),
            "seg_refs_json": json.dumps([s["seg_num"] for s in pnr["segments"] if s.get("kind") == "AIR"]),
            "fare_basis_json": json.dumps(["EXCH" + ("INV" if involuntary else "ATC")]),
            "validating_carrier": orig["validating_carrier"],
            "base_fare": panel["new_base"],
            "currency": cur,
            "taxes_json": json.dumps({"OD": tax_diff, "XP": penalty}),
            "total_tax": round(tax_diff + penalty, 2),
            "total_amount": total_due,
            "fare_calc": f"ATC {verb} ORIG {tkt_no} ADC {add_coll:.2f} PEN {penalty:.2f}",
            "baggage": "2PC",
            "status": "ACTIVE",
            "last_tkt_date": format_gds_date(today_ref()),
            "pricing_cmd": verb,
            "created_at": utc_now_iso(),
        }
        pnr["tsts"].append(tst)
        engine.db.log_tst_history(pnr.get("locator", ""), next_num, "A", f"{verb} REISSUE ORIG {tkt_no}", engine.config.agent_sine, engine.config.office_id)
        tst_note = f"\n  ** TST T{next_num} STORED (USE TQR TO REVIEW | TTP/EXCH TO ISSUE)"
    else:
        tst_note = "\n  (INFORMATIVE ONLY - NO TST CREATED)"
    return (
        f"** {verb} - ATC {'INVOLUNTARY ' if involuntary else ''}REISSUE PRICING  ORIG: {tkt_no}\n"
        f"  ORIG BASE : {cur} {panel['orig_base']:,.0f}   NEW BASE: {cur} {panel['new_base']:,.0f}\n"
        f"  ADD COLL  : {cur} {add_coll:,.0f}   TAX DIFF: {cur} {tax_diff:,.0f}   PENALTY: {cur} {penalty:,.0f}\n"
        f"  TOTAL DUE : {cur} {total_due:,.0f}{tst_note}"
    ), True


def cmd_tqr(engine: AmadeusEngine) -> tuple[str, bool]:
    p = engine.area.last_atc_panel
    if not p:
        return "NO ATC REISSUE PANEL (RUN FXF, FXQ, FXE, FXO, OR FXI FIRST)", False
    return (
        f"** TQR - ATC REISSUE PANEL ({p['verb']})\n"
        f"  ORIG TKT  : {p['orig_ticket']}   VAL CX: {p['validating_carrier']}\n"
        f"  FARE DIFF : {p['currency']} {p['add_coll']:,.0f}\n"
        f"  TAX DIFF  : {p['currency']} {p['tax_diff']:,.0f}\n"
        f"  PENALTY   : {p['currency']} {p['penalty']:,.0f}\n"
        f"  TOTAL DUE : {p['currency']} {p['total_due']:,.0f}"
    ), True

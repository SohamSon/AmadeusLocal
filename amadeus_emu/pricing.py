"""Fare display, informative pricing, PNR pricing (FXP/FXB/FXR/FXX), and tax calculation."""

from __future__ import annotations

import json
import math
from typing import Any

from .db import LocalDB, utc_now_iso
from .seed_data import ensure_dynamic_route

RBD_ORDER_Y = ["N", "V", "Q", "L", "K", "H", "M", "B", "Y"]
RBD_ORDER_W = ["E", "W"]
RBD_ORDER_C = ["I", "D", "C", "J"]
RBD_ORDER_F = ["A", "F"]
ALL_RBD_ORDER = RBD_ORDER_Y + RBD_ORDER_W + RBD_ORDER_C + RBD_ORDER_F


def convert_amount(db: LocalDB, amount: float, src_currency: str, dst_currency: str) -> float:
    s = src_currency.upper()
    d = dst_currency.upper()
    if s == d:
        return round(amount, 2)
    r_src = db.conn.execute("SELECT rate_to_usd FROM currency_rates WHERE code=?", (s,)).fetchone()
    r_dst = db.conn.execute("SELECT rate_to_usd FROM currency_rates WHERE code=?", (d,)).fetchone()
    if not r_src or not r_dst:
        return round(amount, 2)
    usd = amount / float(r_src["rate_to_usd"])
    val = usd * float(r_dst["rate_to_usd"])
    return round(val, 0 if d in {"INR", "JPY", "KRW"} else 2)


def get_cabin_for_rbd(rbd: str) -> str:
    r = rbd.upper()
    if r in RBD_ORDER_F:
        return "F"
    if r in RBD_ORDER_C:
        return "C"
    if r in RBD_ORDER_W:
        return "W"
    return "Y"


def lookup_fares(
    db: LocalDB,
    origin: str,
    dest: str,
    carrier: str | None = None,
    currency: str = "INR",
) -> list[dict[str, Any]]:
    orig = origin.upper()
    dst = dest.upper()
    params: list[Any] = [orig, dst]
    sql = "SELECT * FROM fares WHERE origin=? AND dest=?"
    if carrier:
        sql += " AND carrier=?"
        params.append(carrier.upper())
    sql += " ORDER BY base_amount ASC"
    rows = [dict(r) for r in db.conn.execute(sql, params).fetchall()]
    if not rows:
        ensure_dynamic_route(db, orig, dst)
        rows = [dict(r) for r in db.conn.execute(sql, params).fetchall()]
    # Fallback: synthesize generic carrier fare if FR24 imported a brand new airline/route
    if not rows:
        fallback_rows = db.conn.execute(
            "SELECT * FROM fares WHERE origin=? AND dest=? ORDER BY base_amount ASC", (orig, dst)
        ).fetchall()
        if fallback_rows and carrier:
            for r in fallback_rows[:6]:
                d = dict(r)
                d["carrier"] = carrier.upper()
                d["fare_basis"] = f"{d['rbd']}{carrier.upper()[:1]}FR24"
                rows.append(d)
    for row in rows:
        row["display_amount"] = convert_amount(db, float(row["base_amount"]), row["currency"], currency)
        row["display_currency"] = currency.upper()
        row["display_change_fee"] = convert_amount(db, float(row["change_fee"]), row["currency"], currency)
    return rows


def compute_taxes(
    db: LocalDB, origin: str, dest: str, carrier: str, base_fare: float, currency: str
) -> list[dict[str, Any]]:
    orig_ap = db.get_airport(origin)
    dest_ap = db.get_airport(dest)
    is_dom = bool(orig_ap and dest_ap and orig_ap["country_code"] == dest_ap["country_code"])
    o_cc = orig_ap["country_code"] if orig_ap else ""
    d_cc = dest_ap["country_code"] if dest_ap else ""

    taxes: list[dict[str, Any]] = []
    # Carrier fuel/distribution surcharge
    yq_pct = 0.04 if is_dom else 0.14
    yq_amt = max(convert_amount(db, 350.0 if is_dom else 2800.0, "INR", currency), base_fare * yq_pct)
    taxes.append({"code": "YQ", "amount": _round_cur(yq_amt, currency), "desc": "Carrier Surcharge"})

    # Origin/destination realistic tax codes
    if o_cc == "IN":
        psf = convert_amount(db, 236.0 if is_dom else 1180.0, "INR", currency)
        taxes.append({"code": "IN", "amount": _round_cur(psf, currency), "desc": "User Development Fee"})
        gst = base_fare * (0.05 if base_fare < convert_amount(db, 100000, "INR", currency) else 0.12)
        taxes.append({"code": "K3", "amount": _round_cur(gst, currency), "desc": "GST"})
        yr = convert_amount(db, 150.0 if is_dom else 650.0, "INR", currency)
        taxes.append({"code": "YR", "amount": _round_cur(yr, currency), "desc": "Cute / Ticketing Fee"})
    elif o_cc == "GB":
        taxes.append({"code": "GB", "amount": _round_cur(convert_amount(db, 88.0, "GBP", currency), currency), "desc": "UK Air Passenger Duty"})
        taxes.append({"code": "UB", "amount": _round_cur(convert_amount(db, 42.0, "GBP", currency), currency), "desc": "Passenger Service Charge"})
    elif o_cc == "AE":
        taxes.append({"code": "AE", "amount": _round_cur(convert_amount(db, 75.0, "AED", currency), currency), "desc": "Passenger Service Charge"})
        taxes.append({"code": "ZR", "amount": _round_cur(convert_amount(db, 35.0, "AED", currency), currency), "desc": "Advance Passenger Info Fee"})
    elif o_cc == "US":
        taxes.append({"code": "US", "amount": _round_cur(convert_amount(db, 22.90, "USD", currency), currency), "desc": "US Transport Tax"})
        taxes.append({"code": "AY", "amount": _round_cur(convert_amount(db, 5.60, "USD", currency), currency), "desc": "September 11 Security Fee"})
    else:
        taxes.append({"code": "XT", "amount": _round_cur(convert_amount(db, 18.0 if is_dom else 42.0, "USD", currency), currency), "desc": "Airport / Gov Taxes"})

    if not is_dom and d_cc == "GB":
        taxes.append({"code": "UB", "amount": _round_cur(convert_amount(db, 35.0, "GBP", currency), currency), "desc": "Arrival Facility Fee"})
    elif not is_dom and d_cc == "US":
        taxes.append({"code": "XY", "amount": _round_cur(convert_amount(db, 7.00, "USD", currency), currency), "desc": "US Immigration Fee"})
        taxes.append({"code": "YC", "amount": _round_cur(convert_amount(db, 7.20, "USD", currency), currency), "desc": "US Customs Fee"})
    return taxes


def _round_cur(val: float, currency: str) -> float:
    if currency.upper() in {"INR", "JPY", "KRW"}:
        return float(round(val))
    return round(val, 2)


def _pax_discount_factor(pax_type: str) -> float:
    pt = pax_type.upper()
    if pt in {"INF"}:
        return 0.10
    if pt in {"CHD", "CNN"}:
        return 0.75
    return 1.0


def find_fare_for_segment(
    db: LocalDB,
    origin: str,
    dest: str,
    carrier: str,
    rbd: str,
    currency: str,
) -> dict[str, Any]:
    fares = lookup_fares(db, origin, dest, carrier, currency)
    for f in fares:
        if f["rbd"].upper() == rbd.upper():
            return f
    # Same cabin fallback
    cabin = get_cabin_for_rbd(rbd)
    same_cabin = [f for f in fares if f["cabin"] == cabin]
    if same_cabin:
        pick = dict(same_cabin[-1])
        pick["rbd"] = rbd.upper()
        return pick
    if fares:
        pick = dict(fares[0])
        pick["rbd"] = rbd.upper()
        return pick
    # Emergency flat fare fallback
    base_amt = convert_amount(db, 12500.0, "INR", currency)
    return {
        "origin": origin,
        "dest": dest,
        "carrier": carrier,
        "fare_basis": f"{rbd.upper()}{carrier[:1]}STD",
        "rbd": rbd.upper(),
        "cabin": cabin,
        "display_amount": base_amt,
        "display_currency": currency,
        "baggage": "1PC",
        "refundable": 0,
        "change_fee": 0,
        "rules_text": f"STANDARD {carrier} {origin}-{dest} FARE",
    }


def price_itinerary(
    db: LocalDB,
    segments: list[dict[str, Any]],
    passengers: list[dict[str, Any]],
    currency: str = "INR",
    best_buy: bool = False,
) -> dict[str, Any]:
    """Price active AIR segments; if best_buy=True, locate lowest available RBD in inventory."""
    air_segs = [s for s in segments if s.get("kind", "AIR") == "AIR" and s.get("status_code", "HK") in {"HK", "HL", "TK"}]
    if not air_segs:
        return {"error": "NO ACTIVE AIR SEGMENTS TO PRICE"}

    if not passengers:
        passengers = [{"pax_num": 1, "surname": "PAX", "first_name": "TEST", "title": "", "pax_type": "ADT"}]

    cur = currency.upper()
    rebook_suggestions: list[dict[str, Any]] = []
    seg_fares: list[dict[str, Any]] = []

    for seg in air_segs:
        chosen_rbd = seg["rbd"].upper()
        if best_buy:
            sched = db.conn.execute(
                "SELECT booking_classes_json FROM schedules WHERE airline=? AND flight_num=? AND origin=? AND dest=? LIMIT 1",
                (seg["airline"], seg["flight_num"], seg["origin"], seg["dest"]),
            ).fetchone()
            default_cls = json.loads(sched["booking_classes_json"]) if sched else {"Y": 9, "M": 9, "L": 5, "Q": 4, "V": 3, "N": 2}
            inv = db.get_inventory(seg["airline"], seg["flight_num"], seg["dep_date"], seg["origin"], seg["dest"], default_cls)
            needed = max(1, int(seg.get("seat_count", len(passengers))))
            avail_fares = lookup_fares(db, seg["origin"], seg["dest"], seg["airline"], cur)
            lowest = None
            for f in avail_fares:
                if f["cabin"] == get_cabin_for_rbd(chosen_rbd) or f["cabin"] == "Y":
                    if int(inv.get(f["rbd"].upper(), 0)) >= needed:
                        lowest = f
                        break
            if lowest and lowest["rbd"].upper() != chosen_rbd:
                rebook_suggestions.append(
                    {
                        "seg_num": seg["seg_num"],
                        "from_rbd": chosen_rbd,
                        "to_rbd": lowest["rbd"].upper(),
                        "fare_basis": lowest["fare_basis"],
                    }
                )
                chosen_rbd = lowest["rbd"].upper()

        fare = find_fare_for_segment(db, seg["origin"], seg["dest"], seg["airline"], chosen_rbd, cur)
        seg_fares.append({"seg": seg, "fare": fare, "chosen_rbd": chosen_rbd})

    # Group passenger totals by pax_type or single TST summary
    validating = air_segs[0]["airline"].upper()
    pax_breakdowns: list[dict[str, Any]] = []
    grand_base = 0.0
    grand_tax = 0.0
    combined_taxes: dict[str, float] = {}
    fare_calc_parts: list[str] = [air_segs[0]["origin"]]

    for sf in seg_fares:
        s = sf["seg"]
        f = sf["fare"]
        nuc = round(convert_amount(db, float(f["display_amount"]), cur, "USD"), 2)
        fare_calc_parts.append(f"{s['airline']} {s['dest']}{nuc:.2f}")

    fare_bases = [sf["fare"]["fare_basis"] for sf in seg_fares]
    baggage = seg_fares[0]["fare"].get("baggage", "1PC")

    for p in passengers:
        factor = _pax_discount_factor(p.get("pax_type", "ADT"))
        pax_base = 0.0
        pax_taxes: dict[str, float] = {}
        for sf in seg_fares:
            s = sf["seg"]
            f = sf["fare"]
            seg_base = _round_cur(float(f["display_amount"]) * factor, cur)
            pax_base += seg_base
            for t in compute_taxes(db, s["origin"], s["dest"], s["airline"], seg_base, cur):
                pax_taxes[t["code"]] = _round_cur(pax_taxes.get(t["code"], 0.0) + float(t["amount"]), cur)
                combined_taxes[t["code"]] = _round_cur(combined_taxes.get(t["code"], 0.0) + float(t["amount"]), cur)
        p_tax_total = _round_cur(sum(pax_taxes.values()), cur)
        grand_base += pax_base
        grand_tax += p_tax_total
        pax_breakdowns.append(
            {
                "pax_num": p["pax_num"],
                "name": f"{p['surname']}/{p['first_name']} {p.get('title','')}".strip(),
                "pax_type": p.get("pax_type", "ADT"),
                "base_fare": _round_cur(pax_base, cur),
                "taxes": pax_taxes,
                "total_tax": p_tax_total,
                "total": _round_cur(pax_base + p_tax_total, cur),
            }
        )

    per_adt_base = pax_breakdowns[0]["base_fare"]
    per_adt_taxes = pax_breakdowns[0]["taxes"]
    per_adt_tax_total = pax_breakdowns[0]["total_tax"]
    roe = convert_amount(db, 1.0, "USD", cur)
    fare_calc = " ".join(fare_calc_parts) + f" NUC{convert_amount(db, grand_base, cur, 'USD'):.2f}END ROE{roe:.4f}"

    return {
        "validating_carrier": validating,
        "currency": cur,
        "per_pax_base": per_adt_base,
        "per_pax_taxes": per_adt_taxes,
        "per_pax_tax_total": per_adt_tax_total,
        "per_pax_total": _round_cur(per_adt_base + per_adt_tax_total, cur),
        "grand_base": _round_cur(grand_base, cur),
        "grand_taxes": combined_taxes,
        "grand_tax_total": _round_cur(grand_tax, cur),
        "grand_total": _round_cur(grand_base + grand_tax, cur),
        "fare_bases": fare_bases,
        "baggage": baggage,
        "fare_calc": fare_calc,
        "seg_fares": seg_fares,
        "pax_breakdowns": pax_breakdowns,
        "rebook_suggestions": rebook_suggestions,
        "last_tkt_date": air_segs[0]["dep_date"],
        "created_at": utc_now_iso(),
    }


def make_tst_record(locator: str, tst_num: int, priced: dict[str, Any], passengers: list[dict[str, Any]], segs: list[dict[str, Any]], cmd: str) -> dict[str, Any]:
    return {
        "locator": locator,
        "tst_num": tst_num,
        "pax_refs_json": json.dumps([p["pax_num"] for p in passengers]),
        "seg_refs_json": json.dumps([s["seg_num"] for s in segs if s.get("kind", "AIR") == "AIR"]),
        "fare_basis_json": json.dumps(priced["fare_bases"]),
        "validating_carrier": priced["validating_carrier"],
        "base_fare": priced["per_pax_base"],
        "currency": priced["currency"],
        "taxes_json": json.dumps(priced["per_pax_taxes"]),
        "total_tax": priced["per_pax_tax_total"],
        "total_amount": priced["per_pax_total"],
        "fare_calc": priced["fare_calc"],
        "baggage": priced["baggage"],
        "status": "ACTIVE",
        "last_tkt_date": priced["last_tkt_date"],
        "pricing_cmd": cmd.upper(),
        "created_at": utc_now_iso(),
    }

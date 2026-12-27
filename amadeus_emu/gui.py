"""Graphical local repository viewer (tkinter/ttk) for PNRs, E-Tickets, EMDs, Refunds, Vouchers, Sales, Files, and Agents."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import Config
from .db import LocalDB


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def build_summary_data(config: Config, db: LocalDB) -> dict[str, Any]:
    """Gather all dashboard KPIs and records (also directly testable headlessly)."""
    def _cnt(tbl: str, where: str = "") -> int:
        sql = f"SELECT COUNT(*) AS c FROM {tbl}" + (f" WHERE {where}" if where else "")
        return int(db.conn.execute(sql).fetchone()["c"])

    def _rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in db.conn.execute(sql, params).fetchall()]

    file_items: list[dict[str, Any]] = []
    for label, dpath in [
        ("PNR JSON", config.pnrs_dir),
        ("Ticket JSON", config.tickets_dir),
        ("EMD JSON", config.emds_dir),
        ("Voucher JSON", config.vouchers_dir),
        ("Email EML", config.emails_dir),
        ("Print TXT", config.prints_dir),
        ("Export", config.exports_dir),
        ("Backup DB", config.backups_dir),
    ]:
        if not dpath.exists():
            continue
        for p in sorted(dpath.rglob("*"), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
            if p.is_file():
                st = p.stat()
                file_items.append(
                    {
                        "category": label,
                        "name": p.name,
                        "size": st.st_size,
                        "path": str(p),
                    }
                )

    sales_by_type = _rows(
        "SELECT trans_type, COUNT(*) AS cnt, COALESCE(SUM(total_amount),0) AS net FROM sales_journal GROUP BY trans_type ORDER BY trans_type"
    )
    return {
        "kpis": {
            "pnrs": _cnt("pnrs"),
            "tickets_open": _cnt("tickets", "status='OPEN'"),
            "tickets_total": _cnt("tickets"),
            "tickets_void": _cnt("tickets", "status='VOID'"),
            "tickets_refunded": _cnt("tickets", "status='REFUNDED'"),
            "tickets_exchanged": _cnt("tickets", "status='EXCHANGED'"),
            "emds": _cnt("emds"),
            "tsms": _cnt("tsms", "status!='DELETED'"),
            "refunds": _cnt("refunds"),
            "vouchers": _cnt("car_vouchers"),
            "hotels": _cnt("hotel_bookings"),
            "cars": _cnt("car_bookings"),
            "agents": _cnt("agents"),
            "airports": _cnt("airports"),
            "files": len(file_items),
        },
        "pnrs": _rows("SELECT * FROM pnrs ORDER BY updated_at DESC LIMIT 500"),
        "tickets": _rows("SELECT * FROM tickets ORDER BY created_at DESC LIMIT 500"),
        "emds": _rows("SELECT * FROM emds ORDER BY created_at DESC LIMIT 500"),
        "tsms": _rows("SELECT * FROM tsms ORDER BY id DESC LIMIT 500"),
        "refunds": _rows("SELECT * FROM refunds ORDER BY id DESC LIMIT 500"),
        "vouchers": _rows("SELECT * FROM car_vouchers ORDER BY created_at DESC LIMIT 500"),
        "hotel_bookings": _rows("SELECT * FROM hotel_bookings ORDER BY id DESC LIMIT 500"),
        "car_bookings": _rows("SELECT * FROM car_bookings ORDER BY id DESC LIMIT 500"),
        "sales": _rows("SELECT * FROM sales_journal ORDER BY id DESC LIMIT 500"),
        "sales_by_type": sales_by_type,
        "agents": db.list_agents(),
        "files": file_items,
    }


def format_pnr_detail(db: LocalDB, locator: str) -> str:
    data = db.load_pnr(locator)
    if not data:
        return f"PNR {locator} not found."
    m = data["meta"]
    lines = [
        f"RECORD LOCATOR : {m['record_locator']}",
        f"OFFICE / SIGN  : {m.get('office_id','')} / {m.get('agent_sine','')}",
        f"STATUS         : {m.get('status','')} / {m.get('ticketing_status','')}",
        f"RECEIVED FROM  : {m.get('received_from','')}",
        f"UPDATED        : {m.get('updated_at','')}",
        "",
        "--- PASSENGERS ---",
    ]
    for p in data["passengers"]:
        lines.append(f"  {p['pax_num']}. {p['surname']}/{p['first_name']} {p.get('title','')} ({p.get('pax_type','ADT')})")
    lines.append("\n--- SEGMENTS ---")
    for s in data["segments"]:
        lines.append(
            f"  {s['seg_num']}. [{s.get('kind','AIR')}] {s.get('airline','')}{s.get('flight_num','')} "
            f"{s.get('rbd','')} {s.get('dep_date','')} {s.get('origin','')}-{s.get('dest','')} "
            f"{s.get('status_code','')}{s.get('seat_count','')} CONF:{s.get('airline_locator','')}"
        )
    lines.append("\n--- ELEMENTS ---")
    for e in data["elements"]:
        refs = "".join(f"/{r}" for r in (e.get("pax_ref"), e.get("seg_ref")) if r)
        lines.append(f"  {e['line_num']:>2}  {e['elem_type']:<4} {e['content']}{refs}")
    if data["tsts"]:
        lines.append("\n--- TSTs ---")
        for t in data["tsts"]:
            lines.append(f"  T{t['tst_num']} [{t['status']}] {t['currency']} {t['total_amount']:,.2f}  {t['fare_calc']}")
    if data["tickets"]:
        lines.append("\n--- TICKETS ---")
        for tk in data["tickets"]:
            lines.append(f"  {tk['ticket_number']} [{tk['status']}] {tk['pax_name']} {tk['currency']} {tk['total_amount']:,.2f}")
    if data["history"]:
        lines.append("\n--- HISTORY ---")
        for h in data["history"]:
            lines.append(f"  {h['seq']:03d} {h['action']:<3} {h['element_text']}  ({h['agent_sine']} {h['timestamp']})")
    return "\n".join(lines)


def format_ticket_detail(db: LocalDB, ticket_number: str) -> str:
    row = db.conn.execute("SELECT * FROM tickets WHERE ticket_number=?", (ticket_number,)).fetchone()
    if not row:
        return f"Ticket {ticket_number} not found."
    t = dict(row)
    coupons = db.conn.execute(
        "SELECT * FROM ticket_coupons WHERE ticket_number=? ORDER BY coupon_num", (ticket_number,)
    ).fetchall()
    hist = db.conn.execute(
        "SELECT * FROM ticket_history WHERE ticket_number=? ORDER BY id", (ticket_number,)
    ).fetchall()
    refunds = db.conn.execute(
        "SELECT * FROM refunds WHERE ticket_number=? ORDER BY id", (ticket_number,)
    ).fetchall()
    lines = [
        f"E-TICKET      : {t['ticket_number']}  [{t['status']}]",
        f"LOCATOR       : {t.get('locator','')}   VAL CARRIER: {t.get('validating_carrier','')}",
        f"PASSENGER     : {t.get('pax_name','')}   DATE: {t.get('issue_date','')}",
        f"FOP / COMM    : {t.get('fop','')}   /   COMM: {t.get('commission','')}",
        f"TOUR / ENDORS : {t.get('tour_code') or '-'}   /   {t.get('endorsement') or '-'}",
        f"BASE / TAX    : {t['currency']} {t['base_fare']:,.2f}  +  {t['total_tax']:,.2f}  =  {t['total_amount']:,.2f}",
        f"TAXES         : {t.get('taxes_json','')}",
        f"FARE CALC     : {t.get('fare_calc','')}",
    ]
    if t.get("orig_ticket_number"):
        lines.append(f"ORIG TICKET   : {t['orig_ticket_number']}")
    if t.get("revalidation_count"):
        lines.append(f"REVALIDATIONS : {t['revalidation_count']}")
    lines.append("\n--- COUPONS ---")
    for c in coupons:
        lines.append(
            f"  CPN {c['coupon_num']}  {c['airline']}{c['flight_num']} {c['rbd']} {c['dep_date']} "
            f"{c['origin']}-{c['dest']} {c['dep_time']}  FB:{c['fare_basis']}  BAG:{c['baggage']}  ST:{c['status']}"
        )
    if refunds:
        lines.append("\n--- REFUNDS ---")
        for r in refunds:
            lines.append(
                f"  {r['refund_date']}  PAID:{r['currency']} {r['fare_paid']:,.2f}  PEN:{r['penalty']:,.2f}  "
                f"TAX_REF:{r['tax_refund']:,.2f}  NET:{r['net_refund']:,.2f}  [{r['status']}]"
            )
    if hist:
        lines.append("\n--- TICKET HISTORY ---")
        for h in hist:
            lines.append(f"  {h['timestamp'][:19]}  {h['action']:<4}  {h['details']} ({h['agent_sine']})")
    return "\n".join(lines)


def launch_gui(config: Config, db: LocalDB) -> None:
    """Open the interactive tkinter GUI browser for all local Amadeus GDS records & saved files."""
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.title(f"Amadeus Local Console — Records & Files Explorer ({config.office_id})")
    root.geometry("1180x740")
    root.minsize(920, 560)
    root.configure(bg="#0d1412")

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TFrame", background="#0d1412")
    style.configure("TLabel", background="#0d1412", foreground="#b8f5c7", font=("Consolas", 10))
    style.configure("Header.TLabel", background="#0d1412", foreground="#48ff83", font=("Consolas", 13, "bold"))
    style.configure("Card.TFrame", background="#15221e", relief="solid", borderwidth=1)
    style.configure("CardVal.TLabel", background="#15221e", foreground="#57ff8c", font=("Consolas", 18, "bold"))
    style.configure("CardKey.TLabel", background="#15221e", foreground="#8fc2a0", font=("Consolas", 9))
    style.configure("TNotebook", background="#0d1412", borderwidth=0)
    style.configure("TNotebook.Tab", background="#182722", foreground="#b8f5c7", padding=(12, 6), font=("Consolas", 10, "bold"))
    style.map("TNotebook.Tab", background=[("selected", "#214034")], foreground=[("selected", "#66ff99")])
    style.configure("Treeview", background="#101917", foreground="#d7ffe1", fieldbackground="#101917", rowheight=24, font=("Consolas", 9))
    style.configure("Treeview.Heading", background="#1b3028", foreground="#66ff99", font=("Consolas", 9, "bold"))
    style.map("Treeview", background=[("selected", "#265441")], foreground=[("selected", "#ffffff")])
    style.configure("TButton", background="#1d382d", foreground="#c9ffd6", font=("Consolas", 9, "bold"), padding=(8, 4))

    header = ttk.Frame(root)
    header.pack(fill="x", padx=12, pady=(10, 4))
    ttk.Label(header, text=f"AMADEUS LOCAL CONSOLE  |  OFFICE: {config.office_id}  |  DB: {config.db_path}", style="Header.TLabel").pack(side="left")

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=10, pady=8)

    tabs: dict[str, ttk.Frame] = {}
    for title in ["Dashboard", "PNRs", "E-Tickets", "EMDs & TSMs", "Refunds & Voids", "Vouchers", "Hotels & Cars", "Sales Journal", "Saved Files", "Agents"]:
        fr = ttk.Frame(notebook)
        notebook.add(fr, text=title)
        tabs[title] = fr

    # Helper for split Treeview + detail Text
    def _make_split_tab(parent: ttk.Frame, cols: list[tuple[str, str, int]]) -> tuple[ttk.Treeview, scrolledtext.ScrolledText, tk.StringVar]:
        top_bar = ttk.Frame(parent)
        top_bar.pack(fill="x", padx=6, pady=4)
        ttk.Label(top_bar, text="Filter:").pack(side="left")
        search_var = tk.StringVar()
        ent = tk.Entry(top_bar, textvariable=search_var, bg="#15221e", fg="#d7ffe1", insertbackground="#66ff99", font=("Consolas", 10), width=32)
        ent.pack(side="left", padx=6)

        paned = ttk.PanedWindow(parent, orient="vertical")
        paned.pack(fill="both", expand=True, padx=6, pady=4)
        tree_frame = ttk.Frame(paned)
        tree = ttk.Treeview(tree_frame, columns=[c[0] for c in cols], show="headings")
        for cid, label, width in cols:
            tree.heading(cid, text=label)
            tree.column(cid, width=width, anchor="w")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        paned.add(tree_frame, weight=2)

        txt = scrolledtext.ScrolledText(paned, bg="#0b1210", fg="#b8f5c7", insertbackground="#66ff99", font=("Consolas", 10), wrap="word")
        paned.add(txt, weight=2)
        return tree, txt, search_var

    def _set_text(widget: scrolledtext.ScrolledText, content: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.configure(state="disabled")

    # Dashboard tab
    dash = tabs["Dashboard"]
    kpi_grid = ttk.Frame(dash)
    kpi_grid.pack(fill="x", padx=12, pady=12)
    chart_canvas = tk.Canvas(dash, bg="#101917", height=320, highlightthickness=1, highlightbackground="#214034")
    chart_canvas.pack(fill="both", expand=True, padx=12, pady=8)

    # Record tabs
    pnr_tree, pnr_txt, pnr_q = _make_split_tab(tabs["PNRs"], [
        ("loc", "LOCATOR", 90), ("status", "STATUS", 100), ("tkt", "TICKETING", 110),
        ("rf", "RECEIVED FROM", 140), ("agent", "AGENT", 90), ("updated", "UPDATED", 180),
    ])
    tkt_tree, tkt_txt, tkt_q = _make_split_tab(tabs["E-Tickets"], [
        ("tkt", "TICKET #", 130), ("status", "STATUS", 95), ("loc", "LOCATOR", 85),
        ("pax", "PASSENGER", 200), ("cx", "CX", 45), ("tot", "TOTAL", 120), ("fop", "FOP", 130), ("date", "DATE", 90),
    ])
    emd_tree, emd_txt, emd_q = _make_split_tab(tabs["EMDs & TSMs"], [
        ("kind", "KIND", 65), ("num", "NUMBER", 135), ("loc", "LOCATOR", 85), ("cx", "CX", 45),
        ("ssr", "SSR/RFISC", 110), ("type", "TYPE", 75), ("amt", "AMOUNT", 110), ("status", "STATUS", 90),
    ])
    ref_tree, ref_txt, ref_q = _make_split_tab(tabs["Refunds & Voids"], [
        ("kind", "TYPE", 85), ("tkt", "TICKET #", 135), ("loc", "LOCATOR", 85),
        ("paid", "PAID", 105), ("pen", "PENALTY", 100), ("net", "NET REFUND", 115), ("status", "STATUS", 95), ("date", "DATE", 90),
    ])
    vch_tree, vch_txt, vch_q = _make_split_tab(tabs["Vouchers"], [
        ("vno", "VOUCHER #", 135), ("loc", "LOCATOR", 85), ("co", "CO", 50),
        ("conf", "CONF", 100), ("vt", "TYPE", 70), ("amt", "AMOUNT", 120), ("date", "DATE", 95),
    ])
    hc_tree, hc_txt, hc_q = _make_split_tab(tabs["Hotels & Cars"], [
        ("kind", "TYPE", 70), ("conf", "CONF", 105), ("loc", "LOCATOR", 85),
        ("code", "PROP/LOC", 110), ("city", "CITY", 90), ("date", "DATE", 90), ("amt", "TOTAL", 120), ("status", "STATUS", 80),
    ])
    sales_tree, sales_txt, sales_q = _make_split_tab(tabs["Sales Journal"], [
        ("id", "SEQ", 50), ("type", "TYPE", 65), ("doc", "DOCUMENT #", 135),
        ("loc", "LOCATOR", 85), ("pax", "PASSENGER", 190), ("amt", "AMOUNT", 110), ("cur", "CUR", 50), ("date", "DATE", 90),
    ])
    files_tree, files_txt, files_q = _make_split_tab(tabs["Saved Files"], [
        ("cat", "CATEGORY", 120), ("name", "FILE NAME", 280), ("size", "BYTES", 90), ("path", "FULL PATH", 480),
    ])
    file_btns = ttk.Frame(tabs["Saved Files"])
    file_btns.pack(fill="x", padx=6, pady=(0, 6))
    ttk.Button(file_btns, text="Open Data Folder", command=lambda: _open_folder(config.data_dir)).pack(side="left", padx=4)
    ttk.Button(file_btns, text="Open Tickets Folder", command=lambda: _open_folder(config.tickets_dir)).pack(side="left", padx=4)
    ttk.Button(file_btns, text="Open PNRs Folder", command=lambda: _open_folder(config.pnrs_dir)).pack(side="left", padx=4)
    ttk.Button(file_btns, text="Open Emails Folder", command=lambda: _open_folder(config.emails_dir)).pack(side="left", padx=4)

    # Agents tab
    ag_frame = tabs["Agents"]
    ag_form = ttk.Frame(ag_frame)
    ag_form.pack(fill="x", padx=10, pady=8)
    ttk.Label(ag_form, text="Agent ID:").grid(row=0, column=0, padx=4, sticky="w")
    ag_id_var = tk.StringVar()
    tk.Entry(ag_form, textvariable=ag_id_var, width=12, bg="#15221e", fg="#d7ffe1", font=("Consolas", 10)).grid(row=0, column=1, padx=4)
    ttk.Label(ag_form, text="Suffix:").grid(row=0, column=2, padx=4, sticky="w")
    ag_suf_var = tk.StringVar(value="SU")
    tk.Entry(ag_form, textvariable=ag_suf_var, width=6, bg="#15221e", fg="#d7ffe1", font=("Consolas", 10)).grid(row=0, column=3, padx=4)
    ttk.Label(ag_form, text="Name:").grid(row=0, column=4, padx=4, sticky="w")
    ag_name_var = tk.StringVar()
    tk.Entry(ag_form, textvariable=ag_name_var, width=20, bg="#15221e", fg="#d7ffe1", font=("Consolas", 10)).grid(row=0, column=5, padx=4)
    ttk.Label(ag_form, text="Password (opt):").grid(row=0, column=6, padx=4, sticky="w")
    ag_pw_var = tk.StringVar()
    tk.Entry(ag_form, textvariable=ag_pw_var, show="*", width=16, bg="#15221e", fg="#d7ffe1", font=("Consolas", 10)).grid(row=0, column=7, padx=4)

    ag_tree = ttk.Treeview(ag_frame, columns=["id", "suffix", "name", "office", "pw", "last"], show="headings")
    for cid, label, width in [
        ("id", "AGENT ID", 120), ("suffix", "SUFFIX", 80), ("name", "DISPLAY NAME", 220),
        ("office", "OFFICE ID", 120), ("pw", "PASSWORD", 100), ("last", "LAST LOGIN", 200),
    ]:
        ag_tree.heading(cid, text=label)
        ag_tree.column(cid, width=width, anchor="w")
    ag_tree.pack(fill="both", expand=True, padx=10, pady=6)

    state: dict[str, Any] = {}

    def refresh_all() -> None:
        data = build_summary_data(config, db)
        state["data"] = data

        # KPI cards
        for w in kpi_grid.winfo_children():
            w.destroy()
        k = data["kpis"]
        cards = [
            ("PNRS", k["pnrs"]), ("OPEN TICKETS", k["tickets_open"]), ("VOID", k["tickets_void"]),
            ("REFUNDED", k["tickets_refunded"]), ("EXCHANGED", k["tickets_exchanged"]), ("EMDS", k["emds"]),
            ("VOUCHERS", k["vouchers"]), ("HOTELS", k["hotels"]), ("CARS", k["cars"]),
            ("AGENTS", k["agents"]), ("AIRPORTS", f"{k['airports']:,}"), ("SAVED FILES", k["files"]),
        ]
        for idx, (label, val) in enumerate(cards):
            cf = ttk.Frame(kpi_grid, style="Card.TFrame", padding=(12, 8))
            cf.grid(row=idx // 6, column=idx % 6, padx=6, pady=6, sticky="nsew")
            kpi_grid.columnconfigure(idx % 6, weight=1)
            ttk.Label(cf, text=str(val), style="CardVal.TLabel").pack(anchor="w")
            ttk.Label(cf, text=label, style="CardKey.TLabel").pack(anchor="w")

        # Bar chart on canvas
        chart_canvas.delete("all")
        chart_items = [
            ("PNRs", k["pnrs"], "#38e878"),
            ("Tickets (Open)", k["tickets_open"], "#4fd1ff"),
            ("Tickets (Void)", k["tickets_void"], "#ff6b6b"),
            ("Refunds", k["refunds"], "#ffc857"),
            ("Exchanged", k["tickets_exchanged"], "#b388ff"),
            ("EMDs", k["emds"], "#26c6da"),
            ("Hotels", k["hotels"], "#81c784"),
            ("Cars", k["cars"], "#ffb74d"),
            ("Vouchers", k["vouchers"], "#e57373"),
        ]
        mx = max([c[1] for c in chart_items] + [1])
        chart_canvas.create_text(20, 20, anchor="w", text="LOCAL DOCUMENT BREAKDOWN", fill="#66ff99", font=("Consolas", 11, "bold"))
        for i, (lbl, val, color) in enumerate(chart_items):
            y = 48 + i * 28
            bar_w = int((val / mx) * 620)
            chart_canvas.create_text(20, y + 8, anchor="w", text=f"{lbl:<16}", fill="#c9ffd6", font=("Consolas", 10))
            chart_canvas.create_rectangle(180, y, 180 + max(4 if val else 0, bar_w), y + 18, fill=color, outline="")
            chart_canvas.create_text(192 + max(4 if val else 0, bar_w), y + 8, anchor="w", text=str(val), fill="#ffffff", font=("Consolas", 10, "bold"))

        _populate_trees()

    def _populate_trees() -> None:
        data = state.get("data") or build_summary_data(config, db)

        # PNRs
        q = pnr_q.get().strip().upper()
        pnr_tree.delete(*pnr_tree.get_children())
        for r in data["pnrs"]:
            vals = (r["record_locator"], r["status"], r["ticketing_status"], r["received_from"], r["agent_sine"], r["updated_at"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            pnr_tree.insert("", "end", iid=r["record_locator"], values=vals)

        # E-Tickets
        q = tkt_q.get().strip().upper()
        tkt_tree.delete(*tkt_tree.get_children())
        for r in data["tickets"]:
            vals = (r["ticket_number"], r["status"], r["locator"], r["pax_name"], r["validating_carrier"], f"{r['currency']} {r['total_amount']:,.0f}", r["fop"], r["issue_date"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            tkt_tree.insert("", "end", iid=r["ticket_number"], values=vals)

        # EMDs & TSMs
        q = emd_q.get().strip().upper()
        emd_tree.delete(*emd_tree.get_children())
        for i, r in enumerate(data["emds"]):
            vals = ("EMD", r["emd_number"], r["locator"], r["validating_carrier"], f"{r['ssr_code']}/{r['rfisc']}", r["emd_type"], f"{r['currency']} {r['amount']:,.0f}", r["status"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            emd_tree.insert("", "end", iid=f"EMD:{r['emd_number']}", values=vals)
        for r in data["tsms"]:
            vals = ("TSM", f"M{r['tsm_num']}", r["locator"], r["carrier"], f"{r['ssr_code']}/{r['rfisc']}", r["emd_type"], f"{r['currency']} {r['base_amount']:,.0f}", r["status"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            emd_tree.insert("", "end", iid=f"TSM:{r['id']}", values=vals)

        # Refunds & Voids
        q = ref_q.get().strip().upper()
        ref_tree.delete(*ref_tree.get_children())
        for r in data["refunds"]:
            vals = ("REFUND", r["ticket_number"], r["locator"], f"{r['currency']} {r['fare_paid']:,.0f}", f"{r['penalty']:,.0f}", f"{r['net_refund']:,.0f}", r["status"], r["refund_date"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            ref_tree.insert("", "end", iid=f"REF:{r['id']}", values=vals)
        for r in data["tickets"]:
            if r["status"] == "VOID":
                vals = ("VOID", r["ticket_number"], r["locator"], f"{r['currency']} {r['total_amount']:,.0f}", "0", "0", "VOID", r["issue_date"])
                if q and not any(q in str(v).upper() for v in vals):
                    continue
                ref_tree.insert("", "end", iid=f"VOID:{r['ticket_number']}", values=vals)

        # Vouchers
        q = vch_q.get().strip().upper()
        vch_tree.delete(*vch_tree.get_children())
        for r in data["vouchers"]:
            vals = (r["voucher_number"], r["locator"], r["company_code"], r["conf_code"], r["value_type"], f"{r['currency']} {r['amount']:,.0f}", r["issue_date"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            vch_tree.insert("", "end", iid=r["voucher_number"], values=vals)

        # Hotels & Cars
        q = hc_q.get().strip().upper()
        hc_tree.delete(*hc_tree.get_children())
        for r in data["hotel_bookings"]:
            vals = ("HOTEL", r["conf_code"], r["locator"], r["property_code"], r["city_code"], r["check_in"], f"{r['currency']} {r['total_amount']:,.0f}", r["status"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            hc_tree.insert("", "end", iid=f"HTL:{r['id']}", values=vals)
        for r in data["car_bookings"]:
            vals = ("CAR", r["conf_code"], r["locator"], r["loc_code"], f"{r['pickup_city']}->{r['dropoff_city']}", r["pickup_date"], f"{r['currency']} {r['total_amount']:,.0f}", r["status"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            hc_tree.insert("", "end", iid=f"CAR:{r['id']}", values=vals)

        # Sales Journal
        q = sales_q.get().strip().upper()
        sales_tree.delete(*sales_tree.get_children())
        for r in data["sales"]:
            vals = (r["id"], r["trans_type"], r["ticket_number"], r["locator"], r["pax_name"], f"{r['total_amount']:,.0f}", r["currency"], r["trans_date"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            sales_tree.insert("", "end", iid=str(r["id"]), values=vals)

        # Saved Files
        q = files_q.get().strip().upper()
        files_tree.delete(*files_tree.get_children())
        for idx, r in enumerate(data["files"]):
            vals = (r["category"], r["name"], f"{r['size']:,}", r["path"])
            if q and not any(q in str(v).upper() for v in vals):
                continue
            files_tree.insert("", "end", iid=str(idx), values=vals)

        # Agents
        ag_tree.delete(*ag_tree.get_children())
        for a in data["agents"]:
            ag_tree.insert("", "end", iid=f"{a['agent_id']}/{a['suffix']}", values=(
                a["agent_id"], a["suffix"], a["display_name"], a["office_id"], "YES" if a["has_password"] else "NO", a["last_login_at"] or "-"
            ))

    for var in (pnr_q, tkt_q, emd_q, ref_q, vch_q, hc_q, sales_q, files_q):
        var.trace_add("write", lambda *_: _populate_trees())

    # Selection handlers
    pnr_tree.bind("<<TreeviewSelect>>", lambda _: _set_text(pnr_txt, format_pnr_detail(db, pnr_tree.selection()[0])) if pnr_tree.selection() else None)
    tkt_tree.bind("<<TreeviewSelect>>", lambda _: _set_text(tkt_txt, format_ticket_detail(db, tkt_tree.selection()[0])) if tkt_tree.selection() else None)

    def _on_emd(_e: Any) -> None:
        if not emd_tree.selection():
            return
        iid = emd_tree.selection()[0]
        if iid.startswith("EMD:"):
            r = db.conn.execute("SELECT raw_json FROM emds WHERE emd_number=?", (iid[4:],)).fetchone()
            _set_text(emd_txt, json.dumps(json.loads(r["raw_json"]), indent=2) if r else "")
        else:
            r = db.conn.execute("SELECT * FROM tsms WHERE id=?", (int(iid[4:]),)).fetchone()
            _set_text(emd_txt, json.dumps(dict(r), indent=2) if r else "")

    emd_tree.bind("<<TreeviewSelect>>", _on_emd)

    def _on_ref(_e: Any) -> None:
        if not ref_tree.selection():
            return
        iid = ref_tree.selection()[0]
        if iid.startswith("REF:"):
            r = db.conn.execute("SELECT * FROM refunds WHERE id=?", (int(iid[4:]),)).fetchone()
            _set_text(ref_txt, json.dumps(dict(r), indent=2) if r else "")
        else:
            _set_text(ref_txt, format_ticket_detail(db, iid[5:]))

    ref_tree.bind("<<TreeviewSelect>>", _on_ref)
    vch_tree.bind("<<TreeviewSelect>>", lambda _: _set_text(vch_txt, json.dumps(json.loads(db.conn.execute("SELECT raw_json FROM car_vouchers WHERE voucher_number=?", (vch_tree.selection()[0],)).fetchone()["raw_json"]), indent=2)) if vch_tree.selection() else None)

    def _on_hc(_e: Any) -> None:
        if not hc_tree.selection():
            return
        iid = hc_tree.selection()[0]
        if iid.startswith("HTL:"):
            r = db.conn.execute("SELECT * FROM hotel_bookings WHERE id=?", (int(iid[4:]),)).fetchone()
        else:
            r = db.conn.execute("SELECT * FROM car_bookings WHERE id=?", (int(iid[4:]),)).fetchone()
        _set_text(hc_txt, json.dumps(dict(r), indent=2) if r else "")

    hc_tree.bind("<<TreeviewSelect>>", _on_hc)
    sales_tree.bind("<<TreeviewSelect>>", lambda _: _set_text(sales_txt, json.dumps(dict(db.conn.execute("SELECT * FROM sales_journal WHERE id=?", (int(sales_tree.selection()[0]),)).fetchone()), indent=2)) if sales_tree.selection() else None)

    def _on_file(_e: Any) -> None:
        if not files_tree.selection():
            return
        vals = files_tree.item(files_tree.selection()[0], "values")
        p = Path(vals[3])
        if p.suffix.lower() in {".db", ".sqlite"}:
            _set_text(files_txt, f"Binary SQLite backup file:\n{p}\nSize: {p.stat().st_size:,} bytes")
        else:
            try:
                _set_text(files_txt, p.read_text(encoding="utf-8", errors="replace")[:50000])
            except OSError as exc:
                _set_text(files_txt, f"Could not read file: {exc}")

    files_tree.bind("<<TreeviewSelect>>", _on_file)

    def _create_agent() -> None:
        aid = ag_id_var.get().strip().upper()
        suf = ag_suf_var.get().strip().upper() or "SU"
        if not aid:
            messagebox.showwarning("Agent ID Required", "Enter an Agent ID (e.g. 1234AA).")
            return
        db.create_agent(aid, suf, ag_name_var.get().strip(), config.office_id, ag_pw_var.get())
        ag_id_var.set("")
        ag_name_var.set("")
        ag_pw_var.set("")
        refresh_all()

    def _delete_agent() -> None:
        if not ag_tree.selection():
            return
        aid, suf = ag_tree.selection()[0].split("/", 1)
        if messagebox.askyesno("Delete Agent", f"Delete local login {aid}/{suf}?"):
            db.delete_agent(aid, suf)
            refresh_all()

    ttk.Button(ag_form, text="Create / Update", command=_create_agent).grid(row=0, column=8, padx=6)
    ttk.Button(ag_form, text="Delete Selected", command=_delete_agent).grid(row=0, column=9, padx=4)
    ttk.Button(header, text="Refresh", command=refresh_all).pack(side="right", padx=6)

    refresh_all()
    root.mainloop()

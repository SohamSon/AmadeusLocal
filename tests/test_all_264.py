"""Comprehensive test suite exercising ALL 264 Amadeus GDS cheat-sheet commands, local agent logins, network hooks, and GUI data layer."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from amadeus_emu.config import Config
from amadeus_emu.db import LocalDB
from amadeus_emu.engine import AmadeusEngine
from amadeus_emu.formatter import Formatter
from amadeus_emu.gui import build_summary_data, format_pnr_detail, format_ticket_detail
from amadeus_emu.network import deliver_itinerary_email, sync_live_currency_rates
from amadeus_emu.seed_data import seed_database


def _make_engine(tmp: Path) -> AmadeusEngine:
    cfg = Config(
        data_dir=tmp / "data",
        db_path=tmp / "data" / "amadeus.db",
        env_path=tmp / ".env",
        theme="plain",
        fr24_api_key="",
        fr24_env="sandbox",
        live_network=False,
    )
    db = LocalDB(cfg)
    seed_database(db)
    return AmadeusEngine(cfg, db, Formatter(theme="plain"))


class All264CommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.engine = _make_engine(self.tmp)
        self.verified: list[str] = []

    def tearDown(self) -> None:
        self.engine.db.close()
        self._tmp.cleanup()

    def run_cmd(self, label: str, cmd: str, expect: str | None = None) -> str:
        out, ok = self.engine.execute_line(cmd)
        self.assertTrue(ok, f"[{label}] FAILED `{cmd}`:\n{out}")
        if expect:
            self.assertIn(expect.upper(), out.upper(), f"[{label}] `{cmd}` missing {expect!r}:\n{out}")
        self.verified.append(label)
        return out

    def test_all_264_commands_end_to_end(self) -> None:
        # 1. Sign In/Out & Basics (4)
        self.run_cmd("AGENT CREATE", "AGENT CREATE 1234AA/SU Alice Secret123", "AGENT SAVED")
        out_bad, ok_bad = self.engine.execute_line("JI 1234AA/SU/WrongPw")
        self.assertFalse(ok_bad, out_bad)
        self.run_cmd("JI", "JI 1234AA/SU/Secret123", "SIGNED IN")
        self.run_cmd("JD", "JD", "1234AA/SU")
        self.run_cmd("JO", "JO", "SIGNED OUT")
        self.run_cmd("JI-BACK", "JI 1234AA/SU/Secret123", "SIGNED IN")
        self.run_cmd("HELP", "HELP AN", "AVAILABILITY")

        # 2. Encoding & Decoding (8)
        self.run_cmd("DAN", "DAN MUMBAI", "BOM")
        self.run_cmd("DAC", "DAC JFK", "NEW YORK")
        self.run_cmd("DNA", "DNAEK", "EMIRATES")
        self.run_cmd("DC", "DCINDIA", "INDIA")
        self.run_cmd("DNS", "DNSCA", "CALIFORNIA")
        self.run_cmd("DNE", "DNE 320", "AIRBUS A320")
        self.run_cmd("DNC", "DNC HERTZ", "ZE")
        self.run_cmd("DNH", "DNH HILTON", "HL")

        # 3. Availability & Flights (36)
        self.run_cmd("AN", "AN15MARBOMDEL", "BOMDEL")
        self.run_cmd("AD", "AD15MARBOMDEL0800", "AD - BOMDEL")
        self.run_cmd("AE", "AE15MARDELLHR", "AE - DELLHR")
        self.run_cmd("AA", "AA15MARDELLHR1700", "AA - DELLHR")
        self.run_cmd("AN.../A", "AN15MARBOMDEL/AAI", "AI")
        self.run_cmd("AN.../A-", "AN15MARBOMDEL/A-AI", "BOMDEL")
        self.run_cmd("AN.../FN", "AN15MARBOMDEL/FN", "BOMDEL")
        self.run_cmd("AN.../FD", "AN15MARBOMDEL/FD", "BOMDEL")
        self.run_cmd("AN.../FC", "AN15MARDELLHR/FC", "DELLHR")
        self.run_cmd("AN.../KC", "AN15MARDELLHR/KC", "DELLHR")
        self.run_cmd("AN.../B", "AN15MARBOMDEL/B3", "BOMDEL")
        self.run_cmd("AN.../C", "AN15MARDELLHR/CM", "DELLHR")
        self.run_cmd("AN.../X", "AN15MARDELLHR/XDXB", "DELLHR")
        self.run_cmd("AN.../O", "AN15MARDELLHR/O", "DELLHR")
        self.run_cmd("AN/Date", "AN/15MARDELLHR", "7-DAY")
        self.run_cmd("AN...*date", "AN15MARBOMDEL*22MAR", "RETURN")
        self.run_cmd("AC*date", "AC*25MAR", "RETURN")
        self.run_cmd("AC", "AC20MAR", "20MAR")
        self.run_cmd("AC5", "AC5", "25MAR")
        self.run_cmd("AC/A", "AC/AAI", "AI")
        self.run_cmd("AC cities", "ACLAXORD", "LAXORD")
        self.run_cmd("AC//", "AC//DXB", "LAXDXB")
        self.run_cmd("AC*", "AC*", "RETURN")
        self.run_cmd("SN", "SN15MARBOMDEL", "SN - BOMDEL")
        self.run_cmd("SD", "SD15MARBOMDEL0800", "SD - BOMDEL")
        self.run_cmd("SE", "SE15MARBOMDEL", "SE - BOMDEL")
        self.run_cmd("SA", "SA15MARBOMDEL", "SA - BOMDEL")
        self.run_cmd("DO", "DOEK511/15MAR", "FLIGHT INFO")
        self.run_cmd("DH", "DHEK511/15MAR", "HISTORY")
        self.run_cmd("AN-SELL", "AN15JULDELDXB*20JUL", "DELDXB")
        self.run_cmd("SS", "SS1Y1", "SOLD")
        self.run_cmd("MD", "MD")
        self.run_cmd("MU", "MU")
        self.run_cmd("MT", "MT")
        self.run_cmd("MB", "MB")
        self.run_cmd("MP", "MP")
        self.run_cmd("TN", "TN15MARBOMDEL", "TN - BOMDEL")
        self.run_cmd("HE", "HE AN", "AVAILABILITY")

        # 4. Selling Segments (8)
        self.run_cmd("AN-CONN", "AN15MARDELLHR/FC", "DELLHR")
        conn_line = next(iter(self.engine.area.last_avail_rows.keys()))
        self.run_cmd("SS connect", f"SS1Y{conn_line}", "SEGMENT(S) SOLD")
        self.run_cmd("SS diff class", f"SS1ID{conn_line}", "SEGMENT(S) SOLD")
        self.run_cmd("AN-RT", "AN15JULDELDXB*20JUL", "RETURN")
        self.run_cmd("SS dual", "SS1Y1*11", "SEGMENT(S) SOLD")
        self.run_cmd("SS Long", "SSAI101Y15MARBOMDEL1", "HK1")
        self.run_cmd("SS PE", "SS1Y1/PE", "HL1")
        self.run_cmd("RTSVC", "RTSVC", "EST CO2")
        self.run_cmd("NG", "NG15MUMBAITOUR", "GROUP PNR CREATED")
        self.run_cmd("SS group", "SSAI101G15MARBOMDELNN15", "HN15")

        # Start clean PNR for categories 5-8
        self.run_cmd("IG-PNR", "IG", "IGNORED")
        self.run_cmd("SS-BASE", "SSAI101Y15MARBOMDEL1", "HK1")

        # 5. PNR Creation (25)
        self.run_cmd("NM1", "NM1SHARMA/RAHUL MR", "SHARMA/RAHUL")
        self.run_cmd("NM2", "NM2SHARMA/RAJ MR/PRIYA MRS", "PRIYA")
        self.run_cmd("NM CHD", "NM1KAPOOR/ANJALI MISS(CHD/15MAR18)", "CHD")
        self.run_cmd("NM INF", "NM1SHARMA/AMIT MR(INF/BABY MISS/01DEC24)", "INF/BABY")
        self.run_cmd("NU", "NU2/1PATEL/HANS MR", "PATEL/HANS")
        self.run_cmd("AP", "APBOM 022-12345678", "ADDED AP")
        self.run_cmd("APM", "APM-9876543210", "ADDED APM")
        self.run_cmd("APE", "APE-TEST@EMAIL.COM", "ADDED APE")
        self.run_cmd("APH", "APH-02212345678", "ADDED APH")
        self.run_cmd("APB", "APB-02298766111", "ADDED APB")
        self.run_cmd("TKOK", "TKOK", "TK OK")
        self.run_cmd("TKTL", "TKTL20MAR/1800", "TK TL20MAR")
        self.run_cmd("TKXL", "TKXL25MAR", "TK XL25MAR")
        self.run_cmd("RF", "RF RAHUL", "RAHUL")
        self.run_cmd("RM", "RM VIP PASSENGER", "ADDED RM")
        self.run_cmd("RC", "RC BERBB2102-W/CIP", "ADDED RC")
        self.run_cmd("RX", "RX TERMINAL CHANGE CDG", "ADDED RX")
        self.run_cmd("RIR", "RIR ARRIVE 3 HRS EARLY", "ADDED RIR")
        self.run_cmd("SR", "SRVGML/P1/S1", "VGML")
        self.run_cmd("SR UMNR", "SR UMNR-UM08", "UMNR")
        self.run_cmd("SR WCHR", "SRWCHR/P1", "WCHR")
        self.run_cmd("SR PETC", "SR PETC AI NN1-DOG W-05KG", "PETC")
        self.run_cmd("OS", "OS AI VIP PAX", "ADDED OSI")
        self.run_cmd("OS YY", "OS YY CTCM 9876543210", "ALL CARRIERS")
        self.run_cmd("FFN", "FFNAI-1234567890/P1", "SSR FQTV")

        # 6. End Transaction (5)
        self.run_cmd("ER", "ER", "SAVED LOCALLY")
        loc = self.engine.area.pnr["locator"]
        self.run_cmd("IR", "IR", loc)
        self.run_cmd("ET", "ET", "OK TO ET")
        self.run_cmd("IG", "IG", "IGNORED")

        # 7. PNR Retrieval & Display (11)
        self.run_cmd("RT", f"RT{loc}", loc)
        self.run_cmd("RT name", "RT/SHARMA", "SHARMA")
        self.run_cmd("RT N", "RT N", "SHARMA")
        self.run_cmd("RT I", "RT I", "AI")
        self.run_cmd("RT A", "RT A", "AI")
        self.run_cmd("RT J", "RT J", "APM")
        self.run_cmd("RT K", "RT K", "TK")
        self.run_cmd("RT R", "RT R", "RM")
        self.run_cmd("RT G", "RT G", "SR")
        self.run_cmd("RH", "RH", "HISTORY")
        self.run_cmd("RHA", "RHA", "HISTORY")

        # 8. Modifications & Cancellations (12)
        self.run_cmd("GK", "SSAI302Y15MARDELBOMGK1", "GK1")
        self.run_cmd("PK", "SSUA293T25DECMEXLAXPK1", "PK1")
        self.run_cmd("SO", "SOAIYBOMDEL", "OPEN SEGMENT")
        self.run_cmd("SIARNK", "SIARNK12OCT", "ARNK")
        self.run_cmd("SB class", "SBY1", "CLASS Y")
        self.run_cmd("SB date", "SB18AUG/S1", "18AUG")
        self.run_cmd("SB both", "SBJ15MAR/S1", "CLASS J ON 15MAR")
        # Add dummy remarks to XE safely
        self.run_cmd("RM-XE1", "RM D1")
        self.run_cmd("RM-XE2", "RM D2")
        self.run_cmd("RM-XE3", "RM D3")
        self.run_cmd("RM-XE4", "RM D4")
        last_ln = self.engine.area.pnr["elements"][-1]["line_num"]
        self.run_cmd("XE", f"XE{last_ln}", "CANCELLED")
        last_ln = self.engine.area.pnr["elements"][-1]["line_num"]
        self.run_cmd("XE multi", f"XE{last_ln-1},{last_ln}", "CANCELLED")
        self.run_cmd("RM-XER1", "RM R1")
        self.run_cmd("RM-XER2", "RM R2")
        last_ln = self.engine.area.pnr["elements"][-1]["line_num"]
        self.run_cmd("XE range", f"XE{last_ln-1}-{last_ln}", "CANCELLED")
        self.run_cmd("SP", "SP2", "SPLIT COMPLETE")
        self.run_cmd("EF", "EF", "OK TO EF")
        self.run_cmd("XI", "XI", "CANCELLED")

        # Rebuild crisp air PNR for Pricing/Ticketing/EMD/Seats/Refunds/ATC
        self.run_cmd("IG2", "IG")
        self.run_cmd("AN-MAIN", "AN15JULDELDXB/AEK", "EK")
        self.run_cmd("SS-MAIN", "SS2Y1", "HK2")
        self.run_cmd("NM-MAIN1", "NM1SHARMA/AARAV MR", "SHARMA")
        self.run_cmd("NM-MAIN2", "NM1SHARMA/ANANYA MS(INF/BABY/01JAN26)", "INF/BABY")
        self.run_cmd("AP-MAIN", "AP DEL 9811001122")
        self.run_cmd("APE-MAIN", "APE-AARAV@EXAMPLE.COM")
        self.run_cmd("RIR-MAIN", "RIR BRING PASSPORT")
        self.run_cmd("SR-XBAG", "SR XBAG/P1/S1")
        self.run_cmd("TK-MAIN", "TKOK")
        self.run_cmd("RF-MAIN", "RF PAX")
        self.run_cmd("ER-MAIN", "ER", "SAVED LOCALLY")

        # 9. Fares & Pricing (16)
        self.run_cmd("FXX", "FXX", "NO TST CREATED")
        self.run_cmd("FXP RU", "FXP/R,U", "UNIFARE")
        self.run_cmd("FXP PAX", "FXP/PAX", "PRICING SUMMARY")
        self.run_cmd("FXP INF", "FXP/INF", "INF")
        self.run_cmd("FXP RCH", "FXP/RCH/P1", "CHD")
        self.run_cmd("FXP KC", "FXP/KC", "CABIN:C")
        self.run_cmd("FXP FF", "FXP/FF-CLASSIC", "FF:CLASSIC")
        self.run_cmd("FXP", "FXP", "TST T")
        self.run_cmd("FXT", "FXT1", "FXT1 STORED")
        self.run_cmd("FXA", "FXA", "FXA AVAILABLE")
        self.run_cmd("FXZ", "FXZ1", "FXZ1 SELECTED")
        self.run_cmd("FXU", "FXU1", "TST T")
        self.run_cmd("FXR", "FXR", "NO TST CREATED")
        self.run_cmd("FXL", "FXL", "FXL AVAILABLE")
        self.run_cmd("FXY", "FXY", "FXY AVAILABLE")
        self.run_cmd("FXB", "FXB", "TST T")

        # 10. Fare Display (7)
        self.run_cmd("FQD", "FQDBOMDEL", "FARE DISPLAY")
        self.run_cmd("FQD D", "FQDBOMDEL/D15MAR", "DATE:15MAR")
        self.run_cmd("FQD A", "FQDBOMDEL/AAI", "AI")
        self.run_cmd("FQD C", "FQDBOMDEL/CM", "FARE DISPLAY")
        self.run_cmd("FQD KF", "FQDDELLHR/KF", "FARE DISPLAY")
        self.run_cmd("FQD IO", "FQDDELDXB/IO", "OW")
        self.run_cmd("FQD IR", "FQDDELDXB/IR", "RT")

        # 11. Fare Rules & Follow-ups (12)
        self.run_cmd("FQN", "FQN1", "FARE BASIS")
        self.run_cmd("FQN range", "FQN1-1", "FARE BASIS")
        self.run_cmd("FQN PE", "FQN1*PE", "PENALTIES")
        self.run_cmd("FQN VC", "FQN1*VC", "VOLUNTARY CHANGES")
        self.run_cmd("FQN VR", "FQN1*VR", "VOLUNTARY REFUNDS")
        self.run_cmd("FQN AP", "FQN1*AP", "ADVANCE PURCHASE")
        self.run_cmd("FQN MN", "FQN1*MN", "MINIMUM STAY")
        self.run_cmd("FQN CO", "FQN1*CO", "COMBINABILITY")
        self.run_cmd("FQR", "FQR1", "ROUTING INFO")
        self.run_cmd("FQS", "FQS1", "BOOKING CODE")
        self.run_cmd("FQQ", "FQQ", "FARE IMAGE")
        self.run_cmd("FQF", "FQF1", "FARE FAMILY")
        self.run_cmd("FWR", "FWR/T1", "MINI RULES")

        # 12. TST (7)
        self.run_cmd("TQT", "TQT", "TST")
        active_t = [t for t in self.engine.area.pnr["tsts"] if t.get("status") == "ACTIVE"][-1]["tst_num"]
        self.run_cmd("TQT T1", f"TQT/T{active_t}", f"T{active_t}")
        self.run_cmd("TQT P1", "TQT/P1", "TST")
        self.run_cmd("TTH", "TTH", "TST HISTORY")
        self.run_cmd("TTE T1", f"TTE/T{active_t}", "DELETED")
        self.run_cmd("FXP-FOR-TTEALL", "FXP", "TST T")
        self.run_cmd("TTE ALL", "TTE/ALL", "DELETED")
        self.run_cmd("FXP-RECREATE", "FXP", "TST T")
        active_t = [t for t in self.engine.area.pnr["tsts"] if t.get("status") == "ACTIVE"][-1]["tst_num"]

        # 13. Informative Pricing & Currency (5)
        self.run_cmd("FQP", "FQPBOM/AAI14NOVDEL", "INFORMATIVE PRICING")
        self.run_cmd("FQP ADT", "FQPDEL/AEK14NOVDXB-CHD", "PAX:CHD")
        self.run_cmd("FQP RU", "FQPBOM/AAI14NOVDEL/R,U", "UNIFARE")
        self.run_cmd("FQC rate", "FQCUSD/INR", "BSR 1 USD")
        self.run_cmd("FQC convert", "FQC50000INR/USD", "INR 50,000.00")

        # 14. Pre-Ticketing Elements (11)
        self.run_cmd("FM", "FM5", "ADDED FM 5")
        self.run_cmd("FM A", "FM20.00A", "ADDED FM 20.00A")
        self.run_cmd("FP CHECK", "FP CHECK", "CHECK")
        self.run_cmd("FP INV", "FP INV", "INV")
        self.run_cmd("FP NONREF", "FP NONREF", "NONREF")
        self.run_cmd("FPCC", "FPCCVI4111111111111234/1228", "XXXX")
        self.run_cmd("FP CASH", "FP CASH", "CASH")
        self.run_cmd("FE", "FE NON REFUNDABLE", "ADDED FE")
        self.run_cmd("FT", "FT*IT1234123", "ADDED FT")
        self.run_cmd("FV", "FV EK", "ADDED FV EK")
        self.run_cmd("TGAD", "TGAD-BA/UA", "TPED")

        # 18. EMD & Ancillary Services (8) — before TTP/TTM
        self.run_cmd("FXK", "FXK/AEK", "ANCILLARY")
        self.run_cmd("EGVD", "EGVD/CIN", "EMD-READY")
        self.run_cmd("FXG", "FXG", "TSM(S) CREATED")
        self.run_cmd("TMC", "TMC/L6/VEK", "TSM M")
        self.run_cmd("TQM", "TQM", "TSM")
        self.run_cmd("TMI", "TMI/M1/FP-CASH", "UPDATED")
        self.run_cmd("TMX", "TMX/M2", "DELETED")

        # 15. Ticket Issuance (10)
        self.run_cmd("TTP J", "TTP/J", "INVOICE / ITR ONLY")
        self.run_cmd("TTP ITR", "TTP/ITR-EMLA", "ITR SENT")
        self.run_cmd("TTP V", "TTP/VEK/P1", "OK ETICKET ISSUED")
        tkt1 = self.engine.area.last_ticket
        self.run_cmd("FXP-T2", "FXP", "TST T")
        t2_num = [t for t in self.engine.area.pnr["tsts"] if t.get("status") == "ACTIVE"][-1]["tst_num"]
        self.run_cmd("TTP TST+TTM", f"TTP/T{t2_num}/TTM/M1/RT", "OK ETICKET ISSUED")
        self.run_cmd("FXP-T3", "FXP", "TST T")
        self.run_cmd("TTP S", "TTP/S1/P1", "OK ETICKET ISSUED")
        self.run_cmd("FXP-T4", "FXP", "TST T")
        self.run_cmd("TTP INF", "TTP/INF", "OK ETICKET ISSUED")
        self.run_cmd("FXP-T5", "FXP", "TST T")
        self.run_cmd("TTP", "TTP", "OK ETICKET ISSUED")
        self.run_cmd("FXP-T6", "FXP", "TST T")
        self.run_cmd("TTP RT", "TTP/RT", "OK ETICKET ISSUED")
        self.run_cmd("TTM", "FXG", "TSM(S) CREATED")
        self.run_cmd("TTM-ISSUE", "TTM", "OK EMD ISSUED")

        # 16. Ticket Display & Verification (6)
        self.run_cmd("TWD", "TWD", "E-TICKET DISPLAY")
        self.run_cmd("TWD TKT", f"TWD/TKT{tkt1[:3]}-{tkt1[3:]}", tkt1)
        self.run_cmd("TWD TAX", f"TWD/TAX/TKT{tkt1}", "TAX BREAKDOWN")
        self.run_cmd("TWH", f"TWH/TKT{tkt1}", "HISTORY")
        self.run_cmd("EWD", "EWD", "EMD DISPLAY")

        # 17. Void, Refund & Exchange (17)
        self.run_cmd("FXF", f"FXF/TKT{tkt1}", "REISSUE PRICING")
        self.run_cmd("FXE", f"FXE/TKT{tkt1}", "NO TST CREATED")
        self.run_cmd("FXO", f"FXO/TKT{tkt1}", "TST T")
        self.run_cmd("FXI", f"FXI/TKT{tkt1}", "INVOLUNTARY")
        self.run_cmd("FXQ", f"FXQ/TKT{tkt1}", "TST T")
        self.run_cmd("TQR", "TQR", "REISSUE PANEL")
        self.run_cmd("TTP EXCH", "TTP/EXCH", "EXCHANGED E-TICKET ISSUED")
        exch_tkt = self.engine.area.last_ticket
        self.run_cmd("TWD O", f"TWD/O*/TKT{exch_tkt}", tkt1)
        self.run_cmd("TTP ETRV", f"TTP/ETRV/TKT{exch_tkt}", "REVALIDATED")

        # Refund workflow
        self.run_cmd("TRF", f"TRF{exch_tkt[:3]}-{exch_tkt[3:]}", "REFUND RECORD")
        self.run_cmd("TRFT", "TRFT", "TAX DETAIL")
        self.run_cmd("TRFU", "TRFU/CP3000A", "TRFU UPDATED")
        self.run_cmd("TRFIG", "TRFIG", "ABANDONED")
        self.run_cmd("TRF ATC", f"TRF/ATC/TKT{exch_tkt}", "ATC CAT 33")
        self.run_cmd("TRFP", "TRFP", "REFUND PROCESSED")

        # Void variants (line, 10-digit TK, TJQ seq)
        open_set = {r["ticket_number"] for r in self.engine.db.conn.execute("SELECT ticket_number FROM tickets WHERE status='OPEN'").fetchall()}
        fa_line = next(
            e["line_num"]
            for e in self.engine.area.pnr["elements"]
            if e["elem_type"] == "FA" and any(t[3:] in e["content"] for t in open_set)
        )
        self.run_cmd("TRDC L", f"TRDC/L{fa_line}", "VOIDED")
        open_tkts = [r["ticket_number"] for r in self.engine.db.conn.execute("SELECT ticket_number FROM tickets WHERE status='OPEN'").fetchall()]
        self.run_cmd("TRDC TK", f"TRDC/TK-{open_tkts[0][3:]}", "VOIDED")

        # 19. Sales Reports (3)
        self.run_cmd("TJQ", "TJQ/SOF", "SEQ")
        self.run_cmd("TJS", "TJS", "SUMMARY SALES REPORT")
        self.run_cmd("TJP", "TJP", "PRINTED")
        # TRDC by TJQ seq (pick an open doc seq)
        seq_rows = self.engine.db.conn.execute("SELECT ticket_number, trans_type FROM sales_journal ORDER BY id DESC LIMIT 100").fetchall()
        open_set = {r["ticket_number"] for r in self.engine.db.conn.execute("SELECT ticket_number FROM tickets WHERE status='OPEN'").fetchall()}
        seq_idx = next(i for i, r in enumerate(seq_rows, start=1) if r["trans_type"] == "TKTT" and r["ticket_number"] in open_set)
        self.run_cmd("TRDC n", f"TRDC/{seq_idx}", "VOIDED")

        # 20. Seat Selection (4)
        self.run_cmd("SM", "SM1", "LAYOUT")
        self.run_cmd("ST", "ST/12A/P1/S1", "SEAT 12A")
        self.run_cmd("ST W", "ST/W/P1/S1", "PREFERENCE W")
        self.run_cmd("SX", "SX/S1", "CANCELLED")

        # 21. Queue Management (17)
        self.run_cmd("QT", "QT", "QUEUE SUMMARY")
        self.run_cmd("QTQ", "QTQ", "QUEUE SUMMARY")
        self.run_cmd("QE", "QE8C1", "ON QUEUE")
        self.run_cmd("QP", "QP8C1", "ON QUEUE")
        self.run_cmd("QM", "QM97 TEST MESSAGE//", "MESSAGE PLACED ON Q97C0")
        self.run_cmd("OP", "OPBOM1A2345,DEL1A6789/01JAN/NOTE", "MULTI-OFFICE OP")
        self.run_cmd("QC", "QC8CA", "Q8C1")
        self.run_cmd("QCA", "QCA", "QUEUE SUMMARY")
        self.run_cmd("QV", "QV/8C1", "QUEUE VIEW")
        self.run_cmd("QB", "QB8C1D1-/DELI22100/7C0D1", "TRANSFERRED")
        self.run_cmd("QS", "QS7C0", "ENTERED Q7C0")
        self.run_cmd("QD", "QD20DEC/1300", "DELAYED UNTIL")
        self.run_cmd("QS-QN", "QS7C0", "ENTERED Q7C0")
        self.run_cmd("QN", "QN")
        self.run_cmd("QS-QI", "QS0C0", "ENTERED Q0C0")
        self.run_cmd("QI", "QI", "IGNORED AND EXITED")
        self.run_cmd("QS-QF", "QS0C0", "ENTERED Q0C0")
        self.run_cmd("QF", "QF", "REMOVED")
        self.run_cmd("QR-1", "QR97", "CONFIRM PURGE")
        self.run_cmd("QR-2", "QR97", "PURGED")
        self.run_cmd("QPURGE-1", "QPURGE97", "CONFIRM PURGE")
        self.run_cmd("QPURGE-2", "QPURGE97", "PURGED")

        # 22. Hotel Reservations (17)
        self.run_cmd("HEHTL", "HEHTL", "AMADEUS HOTELS")
        self.run_cmd("GGHTL", "GGHTLHL", "HILTON")
        self.run_cmd("HL", "HLLON", "HOTEL LIST")
        self.run_cmd("HA", "HALON15JUN-3", "HOTEL AVAILABILITY")
        self.run_cmd("HA chain", "HAHLLON15JUN-2", "CHAIN:HL")
        self.run_cmd("HA SR", "HA.../SR-COR", "SR:COR")
        self.run_cmd("HA LOW", "HA.../LOW", "LOW")
        self.run_cmd("HA NR", "HA.../NR-3", "3RM")
        self.run_cmd("HA line", "HA1", "SINGLE PROPERTY")
        self.run_cmd("HF", "HFHLLON123", "HOTEL FEATURES")
        self.run_cmd("HP", "HP1", "HOTEL PRICING/TERMS")
        self.run_cmd("HS", "HS1", "HOTEL SEGMENT SOLD")
        self.run_cmd("HS G", "HS1/G-CCVI4111111111111234EXP1228", "GUAR:")
        self.run_cmd("HS DP", "HS1/DP-CCVI4111111111111234EXP1228", "DEP:")
        self.run_cmd("HS SI", "HS1/SI-NON SMOKING", "NON SMOKING")
        h_seg = next(s["seg_num"] for s in self.engine.area.pnr["segments"] if s["kind"] == "HOTEL")
        self.run_cmd("HFS", f"HFS{h_seg}", "HOTEL FEATURES")
        self.run_cmd("RTSVCH", "RTSVCH", "BOOKED HOTEL TERMS")

        # 23. Car Rentals (15)
        self.run_cmd("GGCAR", "GGCARZESQ", "SPECIAL EQUIPMENT")
        self.run_cmd("CL", "CLPAR", "CAR LOCATION LIST")
        self.run_cmd("CA", "CALHR15JUN-3/ARR-1000-1000", "CAR AVAILABILITY")
        self.run_cmd("CA chain", "CAZEFRA15JUN-2/ARR-0900-0900", "CO:ZE")
        self.run_cmd("CAS", "CAS1", "CAR AVAILABILITY")
        self.run_cmd("CA VT", "CA.../VT-ECAR", "VT:ECAR")
        self.run_cmd("CA DO", "CA.../DO-CDG", "CDG")
        self.run_cmd("CA CD", "CA.../CD-IBM5678", "CD:IBM5678")
        self.run_cmd("CR", "CR1", "CAR RATE FEATURES")
        self.run_cmd("CPO", "CPOZELHR/TAX", "TAX")
        self.run_cmd("CS", "CS1", "CAR SEGMENT SOLD")
        self.run_cmd("CS G", "CS1/G-CCVI4111111111111234EXP1228", "GUAR:")
        self.run_cmd("CS SQ", "CS1/SQ-CST", "SQ: CST")
        self.run_cmd("RTSVCC", "RTSVCC", "BOOKED CAR TERMS")
        c_seg = next(s["seg_num"] for s in self.engine.area.pnr["segments"] if s["kind"] == "CAR")
        self.run_cmd("CVP", f"CVP/S{c_seg}/VV-FC", "CAR E-VOUCHER ISSUED")

        # Verify saved artifacts & GUI summary layer
        summary = build_summary_data(self.engine.config, self.engine.db)
        k = summary["kpis"]
        self.assertGreaterEqual(k["pnrs"], 2)
        self.assertGreaterEqual(k["tickets_total"], 5)
        self.assertGreaterEqual(k["tickets_void"], 3)
        self.assertGreaterEqual(k["tickets_refunded"], 1)
        self.assertGreaterEqual(k["tickets_exchanged"], 1)
        self.assertGreaterEqual(k["emds"], 2)
        self.assertGreaterEqual(k["vouchers"], 1)
        self.assertGreaterEqual(k["hotels"], 4)
        self.assertGreaterEqual(k["cars"], 3)
        self.assertGreaterEqual(k["agents"], 2)
        self.assertGreaterEqual(k["files"], 10)
        self.assertIn("SHARMA", format_pnr_detail(self.engine.db, summary["pnrs"][0]["record_locator"]))
        self.assertIn("E-TICKET", format_ticket_detail(self.engine.db, summary["tickets"][0]["ticket_number"]))

        # Verify local email & print files exist on disk
        self.assertTrue(list(self.engine.config.emails_dir.glob("*.eml")))
        self.assertTrue(list(self.engine.config.prints_dir.glob("*.txt")))
        self.assertTrue(list(self.engine.config.emds_dir.glob("*.json")))
        self.assertTrue(list(self.engine.config.vouchers_dir.glob("*.json")))

    def test_live_network_fx_mock_and_email(self) -> None:
        fake_fx = {"rates": {"USD": 1.0, "INR": 86.25, "EUR": 0.91}}
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(fake_fx).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False
        with patch("urllib.request.urlopen", return_value=mock_resp):
            ok, cnt, msg = sync_live_currency_rates(self.engine.db)
        self.assertTrue(ok, msg)
        self.assertEqual(cnt, 3)
        out, ok = self.engine.execute_line("FQCUSD/INR")
        self.assertTrue(ok, out)
        self.assertIn("86.25", out)

        res = deliver_itinerary_email(self.engine.config, "test@example.com", "ITR Test", "Body", "ABC123")
        self.assertTrue(Path(res["path"]).exists())
        self.assertFalse(res["smtp_sent"])
        self.assertIn("Saved locally", res["note"])

    def test_agent_password_hashing_and_cli_case_preservation(self) -> None:
        from amadeus_emu.cli import _should_preserve_case

        self.engine.execute_line("AGENT CREATE 9999ZZ/GS Bob MySecretPw!")
        raw = self.engine.db.conn.execute("SELECT password_hash, password_salt FROM agents WHERE agent_id='9999ZZ'").fetchone()
        self.assertNotEqual(raw["password_hash"], "MySecretPw!")
        self.assertTrue(len(raw["password_hash"]) == 64)
        self.assertTrue(_should_preserve_case("JI 9999ZZ/GS/"))
        self.assertFalse(_should_preserve_case("JI 9999ZZ/"))
        self.assertTrue(_should_preserve_case("AGENT CREATE 9999ZZ/GS Bob "))
        self.assertFalse(_should_preserve_case("AGENT CREATE 9999ZZ/GS "))
        self.assertTrue(self.engine.execute_line("AGENT DELETE 9999ZZ/GS")[1])

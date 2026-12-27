"""Automated test suite for the Amadeus GDS cryptic console emulator."""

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
from amadeus_emu.seed_data import seed_database


def _make_engine(tmp: Path) -> AmadeusEngine:
    cfg = Config(
        data_dir=tmp / "data",
        db_path=tmp / "data" / "amadeus.db",
        env_path=tmp / ".env",
        theme="plain",
        fr24_api_key="",
        fr24_env="sandbox",
    )
    db = LocalDB(cfg)
    seed_database(db)
    fmt = Formatter(theme="plain")
    return AmadeusEngine(cfg, db, fmt)


class AmadeusEmulatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.engine = _make_engine(self.tmp)

    def tearDown(self) -> None:
        self.engine.db.close()
        self._tmp.cleanup()

    def test_end_to_end_booking_pricing_ticketing_persistence(self) -> None:
        # 1. Availability & flight info
        out, ok = self.engine.execute_line("AN15JULDELDXB/AEK")
        self.assertTrue(ok, out)
        self.assertIn("EK", out)

        out, ok = self.engine.execute_line("DO1")
        self.assertTrue(ok, out)
        self.assertIn("FLIGHT INFO", out)

        # 2. Chained PNR build + save
        chain = (
            "SS1Y1;"
            "NM1SHARMA/AARAV MR;"
            "AP DEL 9811001122;"
            "APE-AARAV@EXAMPLE.COM;"
            "SR VGML/P1/S1;"
            "SR DOCS YY HK1-P-IND-Z1234567-IND-15MAY90-M-14MAY30-SHARMA-AARAV;"
            "FFN EK-123456789/P1;"
            "TKOK;"
            "RF PAX;"
            "ER"
        )
        out, ok = self.engine.execute_line(chain)
        self.assertTrue(ok, out)
        loc = self.engine.area.pnr["locator"]
        self.assertEqual(len(loc), 6)
        self.assertTrue((self.engine.config.pnrs_dir / f"{loc}.json").exists())

        # Customer auto-captured with passport, email, FFN, meal
        cust = self.engine.db.conn.execute("SELECT * FROM customers WHERE surname='SHARMA'").fetchone()
        self.assertIsNotNone(cust)
        self.assertEqual(cust["passport_no"], "Z1234567")
        self.assertEqual(cust["email"], "AARAV@EXAMPLE.COM")
        self.assertEqual(cust["ffn_number"], "123456789")
        self.assertEqual(cust["meal_pref"], "VGML")

        # 3. Price & TST & Issue ticket
        out, ok = self.engine.execute_line("FXP")
        self.assertTrue(ok, out)
        self.assertIn("TST T1 STORED", out)

        out, ok = self.engine.execute_line("FP CASH;FM 5;RF PAX;TTP/RT")
        self.assertTrue(ok, out)
        tkt_no = self.engine.area.last_ticket
        self.assertEqual(len(tkt_no), 13)
        self.assertTrue(tkt_no.startswith("176"))  # Emirates prefix
        self.assertTrue((self.engine.config.tickets_dir / f"{tkt_no}.json").exists())

        # 4. E-ticket display, ITR, sales report
        out, ok = self.engine.execute_line(f"TWD/TKT{tkt_no}")
        self.assertTrue(ok, out)
        self.assertIn("OPEN", out)

        out, ok = self.engine.execute_line("ITR")
        self.assertTrue(ok, out)
        self.assertIn(loc, out)

        out, ok = self.engine.execute_line("TJQ")
        self.assertTrue(ok, out)
        self.assertIn(tkt_no, out)

        # 5. Restart engine from disk and verify full persistence
        self.engine.db.close()
        self.engine = _make_engine(self.tmp)
        out, ok = self.engine.execute_line(f"RT {loc}")
        self.assertTrue(ok, out)
        self.assertIn("SHARMA/AARAV", out)
        self.assertIn("TICKETED", out)

        out, ok = self.engine.execute_line("RH")
        self.assertTrue(ok, out)
        self.assertIn("ISSUED E-TICKET", out)

        # 6. Refund flow
        out, ok = self.engine.execute_line(f"TRF/TKT{tkt_no}")
        self.assertTrue(ok, out)
        self.assertIn("NET REFUND", out)
        out, ok = self.engine.execute_line("TRFP")
        self.assertTrue(ok, out)
        self.assertIn("REFUND PROCESSED", out)

    def test_split_clone_queue_profile_void(self) -> None:
        out, ok = self.engine.execute_line(
            "AN15JULDELDXB/AEK;SS2Y1;NM2PATEL/ROHAN MR/PRIYA MRS;AP BOM 9900112233;TKOK;RF PAX;ER"
        )
        self.assertTrue(ok, out)
        parent_loc = self.engine.area.pnr["locator"]

        # Split passenger 2
        out, ok = self.engine.execute_line("SP2")
        self.assertTrue(ok, out)
        self.assertIn("CHILD  PNR:", out)
        child_loc = [line for line in out.splitlines() if "CHILD  PNR:" in line][0].split()[2]
        self.assertNotEqual(parent_loc, child_loc)
        self.assertEqual(len(self.engine.area.pnr["passengers"]), 1)

        # Queue operations
        out, ok = self.engine.execute_line("QE8")
        self.assertTrue(ok, out)
        out, ok = self.engine.execute_line("QTQ")
        self.assertTrue(ok, out)
        self.assertIn("Q8", out)
        out, ok = self.engine.execute_line("QS8")
        self.assertTrue(ok, out)
        self.assertEqual(self.engine.area.pnr["locator"], parent_loc)
        out, ok = self.engine.execute_line("QI")
        self.assertTrue(ok, out)

        # Profile create & transfer in Area B
        out, ok = self.engine.execute_line("PC")
        self.assertTrue(ok, out)
        self.assertIn("P0001", out)
        out, ok = self.engine.execute_line("JMB")
        self.assertTrue(ok, out)
        self.assertEqual(self.engine.current_area_name, "B")
        out, ok = self.engine.execute_line("PT P0001")
        self.assertTrue(ok, out)
        self.assertEqual(len(self.engine.area.pnr["passengers"]), 1)

        # Clone & Void ticket
        out, ok = self.engine.execute_line(f"RT {child_loc};FXP;FP CASH;RF PAX;TTP")
        self.assertTrue(ok, out)
        tkt_no = self.engine.area.last_ticket
        out, ok = self.engine.execute_line(f"TRDC/TKT{tkt_no}")
        self.assertTrue(ok, out)
        self.assertIn("VOIDED", out)

    def test_reference_fares_seatmap_exports(self) -> None:
        cases = [
            ("DAN MUMBAI", "BOM"),
            ("DAC LHR", "LONDON"),
            ("DNA EK", "EMIRATES"),
            ("DNE 77W", "BOEING 777-300ER"),
            ("DC IN", "INDIA"),
            ("DNS CA", "CALIFORNIA"),
            ("DD LON", "LONDON"),
            ("DM DXB/EK-EK", "01:00"),
            ("DF 100+25*2", "150"),
            ("FQC 100USD/INR", "INR"),
            ("TI AE", "PASSPORT"),
            ("FQDDELDXB/AEK", "FARE BASIS"),
            ("FQN1", "PENALTIES"),
            ("FQP DEL-EK-DXB-EK-LHR", "TOTAL"),
            ("SM EK511", "LAYOUT"),
            ("DB STATUS", "PNRS"),
            ("DB EXPORT JSON", "EXPORTED"),
            ("DB EXPORT CSV", "EXPORTED"),
            ("DB BACKUP", "BACKUP CREATED"),
        ]
        for cmd, expected in cases:
            out, ok = self.engine.execute_line(cmd)
            self.assertTrue(ok, f"Failed {cmd}: {out}")
            self.assertIn(expected, out.upper(), f"Missing {expected} in output for {cmd}:\n{out}")

    def test_fr24_mock_api_and_json_import(self) -> None:
        sample_payload = {
            "data": [
                {
                    "fr24_id": "3880abcd",
                    "flight": "EK511",
                    "callsign": "UAE511",
                    "hex": "896123",
                    "reg": "A6-EGB",
                    "type": "B77W",
                    "orig_iata": "DEL",
                    "orig_icao": "VIDP",
                    "dest_iata": "DXB",
                    "dest_icao": "OMDB",
                    "operating_as": "UAE",
                    "lat": 26.5,
                    "lon": 65.2,
                    "track": 262,
                    "alt": 36000,
                    "gspeed": 485,
                    "vspeed": 0,
                    "squawk": "2145",
                    "eta": "2026-12-26T06:40:00Z",
                    "datetime_takeoff": "2026-12-26T04:15:00Z",
                }
            ]
        }
        # Test local JSON import path
        dump_path = self.tmp / "fr24_sample.json"
        dump_path.write_text(json.dumps(sample_payload), encoding="utf-8")
        out, ok = self.engine.execute_line(f"FR24 IMPORT {dump_path}")
        self.assertTrue(ok, out)
        self.assertIn("1 flights", out)

        # Verify telemetry merges into DO command
        out, ok = self.engine.execute_line("DO EK511")
        self.assertTrue(ok, out)
        self.assertIn("A6-EGB", out)
        self.assertIn("3880abcd", out)

        # Test mocked HTTP call to official FR24 API v1 endpoint
        self.engine.config.fr24_api_key = "test-sandbox-key-123456"
        self.engine.config.fr24_env = "sandbox"
        mock_resp = MagicMock()
        mock_resp.getcode.return_value = 200
        mock_resp.read.return_value = json.dumps(sample_payload).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("urllib.request.urlopen", return_value=mock_resp) as mocked:
            out, ok = self.engine.execute_line("FR24 LIVE DEL-DXB")
            self.assertTrue(ok, out)
            self.assertIn("UAE511", out)
            req = mocked.call_args[0][0]
            self.assertEqual(req.get_header("Accept-version"), "v1")
            self.assertEqual(req.get_header("Authorization"), "Bearer test-sandbox-key-123456")
            self.assertIn("fr24api.flightradar24.com/api/live/flight-positions/full", req.full_url)

        # Key should be masked in FR24 STATUS
        out, ok = self.engine.execute_line("FR24 STATUS")
        self.assertTrue(ok, out)
        self.assertNotIn("test-sandbox-key-123456", out)
        self.assertIn("test...3456", out)

    def test_expanded_airports_and_backfill(self) -> None:
        from amadeus_emu.seed_data import AIRPORTS, COUNTRIES

        self.assertEqual(len(AIRPORTS), 7964)
        self.assertEqual(len({a[0] for a in AIRPORTS}), 7964)
        self.assertEqual(len(COUNTRIES), 233)
        self.assertEqual(len({c[0] for c in COUNTRIES}), 233)

        # Exact IATA prioritized in DAN search even with 7,964 airports
        out, ok = self.engine.execute_line("DAN SIN")
        self.assertTrue(ok, out)
        self.assertTrue(out.splitlines()[1].startswith("A   SIN "), out)

        # DAC, DC, DD, and dynamic routing on newly added airports
        for cmd, expected in [
            ("DAC IXC", "CHANDIGARH"),
            ("DAC CHY", "CHY/AGGC  CHOISEUL BAY AIRPORT"),
            ("DC IS", "ISK"),
            ("DD ANC", "AMERICA/ANCHORAGE"),
            ("DD KEF", "ATLANTIC/REYKJAVIK"),
            ("AN15JULANCKEF", "ANC"),
        ]:
            out, ok = self.engine.execute_line(cmd)
            self.assertTrue(ok, f"Failed {cmd}: {out}")
            self.assertIn(expected, out.upper(), f"Missing {expected} in {cmd}:\n{out}")

        # Backfill upgrades a legacy 115-airport DB while preserving FR24 overrides
        legacy_dir = self.tmp / "legacy"
        legacy_cfg = Config(
            data_dir=legacy_dir,
            db_path=legacy_dir / "amadeus.db",
            env_path=legacy_dir / ".env",
            theme="plain",
        )
        legacy_db = LocalDB(legacy_cfg)
        try:
            legacy_db.conn.executemany(
                "INSERT INTO airports (iata, icao, name, city, country, country_code, lat, lon, elevation_ft, timezone, source, raw_json, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9], "SIM", "{}", "2026-01-01T00:00:00Z")
                    for a in AIRPORTS[:115]
                ],
            )
            legacy_db.conn.execute(
                "UPDATE airports SET name='Custom FR24 Delhi', source='FR24-LIVE' WHERE iata='DEL'"
            )
            legacy_db.conn.commit()
            self.assertEqual(legacy_db.conn.execute("SELECT COUNT(*) FROM airports").fetchone()[0], 115)

            seed_database(legacy_db)
            self.assertEqual(legacy_db.conn.execute("SELECT COUNT(*) FROM airports").fetchone()[0], 7964)
            self.assertEqual(legacy_db.conn.execute("SELECT COUNT(*) FROM countries").fetchone()[0], 233)
            del_row = legacy_db.get_airport("DEL")
            self.assertEqual(del_row["name"], "Custom FR24 Delhi")
            self.assertEqual(del_row["source"], "FR24-LIVE")
        finally:
            legacy_db.close()

    def test_fm_and_compact_ticket_elements(self) -> None:
        out, ok = self.engine.execute_line(
            "AN15JULDELDXB/AEK;SS1Y1;NM1TEST/PAX MR;AP DEL 9999999999;TKOK;RF PAX;ER;FXP"
        )
        self.assertTrue(ok, out)

        for cmd, expected in [
            ("FM0", "ADDED FM 0"),
            ("FM5", "ADDED FM 5"),
            ("FM20", "ADDED FM 20"),
            ("FM 5.5", "ADDED FM 5.5"),
            ("FM*7", "ADDED FM 7"),
            ("FM5%", "ADDED FM 5"),
            ("FM500A", "ADDED FM 500A"),
            ("FPCASH", "ADDED FP CASH"),
            ("FVEK", "ADDED FV EK"),
        ]:
            out, ok = self.engine.execute_line(cmd)
            self.assertTrue(ok, f"Failed {cmd}: {out}")
            self.assertEqual(out, expected)

        out, ok = self.engine.execute_line("FMO")
        self.assertFalse(ok)
        self.assertIn("CHECK FM ENTRY", out)

        # Flat amount commission displays without '%' and writes exact amount to sales_journal
        out, ok = self.engine.execute_line("TTP")
        self.assertTrue(ok, out)
        tkt_no = self.engine.area.last_ticket
        out, ok = self.engine.execute_line(f"TWD/TKT{tkt_no}")
        self.assertTrue(ok, out)
        self.assertIn("COMM: 500A ", out)
        self.assertNotIn("500A%", out)
        row = self.engine.db.conn.execute(
            "SELECT commission FROM sales_journal WHERE ticket_number=?", (tkt_no,)
        ).fetchone()
        self.assertEqual(row["commission"], 500.0)

    def test_uppercase_terminal_input(self) -> None:
        from amadeus_emu.cli import _format_typed_char, read_uppercase_line

        self.assertEqual(_format_typed_char("a", "an15jul"), "A")
        self.assertEqual(_format_typed_char("x", "fr24 key AbC"), "x")
        self.assertEqual(_format_typed_char("p", "fr24 import /tmp/"), "p")
        self.assertEqual(_format_typed_char("d", "fr24 key AbC;an"), "D")

        # Non-TTY fallback uppercases normal commands while preserving FR24 KEY/IMPORT args
        with patch("sys.stdin.isatty", return_value=False), patch("builtins.input", return_value="an15juldeldxb;fm5"):
            self.assertEqual(read_uppercase_line("A> "), "AN15JULDELDXB;FM5")
        with patch("sys.stdin.isatty", return_value=False), patch("builtins.input", return_value="fr24 key AbCdEf123"):
            self.assertEqual(read_uppercase_line("A> "), "FR24 KEY AbCdEf123")
        with patch("sys.stdin.isatty", return_value=False), patch("builtins.input", return_value="fr24 import C:\\Temp\\MyDump.json"):
            self.assertEqual(read_uppercase_line("A> "), "FR24 IMPORT C:\\Temp\\MyDump.json")

        # Interactive Windows msvcrt path echoes uppercase live and handles backspace
        keys = iter(["a", "n", "1", "x", "\x08", "5", "\r"])
        buf_out = MagicMock()
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("sys.stdout", buf_out),
            patch("os.name", "nt"),
            patch("msvcrt.getwch", side_effect=lambda: next(keys)),
        ):
            line = read_uppercase_line("A> ", [])
        self.assertEqual(line, "AN15")
        written = "".join(call.args[0] for call in buf_out.write.call_args_list)
        self.assertIn("AN1X", written)
        self.assertIn("5", written)


if __name__ == "__main__":
    unittest.main()

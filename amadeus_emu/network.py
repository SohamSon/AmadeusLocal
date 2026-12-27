"""Optional live-internet connectors (currency rates & SMTP email ITR) with full local fallback."""

from __future__ import annotations

import json
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from .config import Config
from .db import LocalDB, utc_now_iso

EXCHANGE_RATE_URL = "https://open.er-api.com/v6/latest/USD"


def sync_live_currency_rates(db: LocalDB, timeout: int = 5) -> tuple[bool, int, str]:
    """Fetch live USD-based FX rates into currency_rates table; returns (ok, updated_count, message)."""
    req = urllib.request.Request(
        EXCHANGE_RATE_URL,
        headers={"Accept": "application/json", "User-Agent": "AmadeusLocalConsole/1.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return False, 0, f"Offline/FX fetch failed ({exc}); using cached local rates."

    rates = payload.get("rates")
    if not isinstance(rates, dict) or not rates:
        return False, 0, "FX feed returned unexpected payload; using cached local rates."

    now = utc_now_iso()
    count = 0
    for code, val in rates.items():
        if not isinstance(code, str) or len(code) != 3 or not isinstance(val, (int, float)):
            continue
        c = code.upper()
        db.conn.execute(
            "INSERT INTO currency_rates (code, name, rate_to_usd, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(code) DO UPDATE SET rate_to_usd=excluded.rate_to_usd, updated_at=excluded.updated_at",
            (c, c, float(val), now),
        )
        count += 1
    db.set_meta("currency_rates_updated_at", now)
    db.conn.commit()
    return True, count, f"Synced {count} live FX rates from open.er-api.com ({now})."


def deliver_itinerary_email(
    config: Config,
    to_addr: str,
    subject: str,
    body_text: str,
    locator: str,
) -> dict[str, Any]:
    """Always archive a local .eml receipt; optionally transmit via SMTP when configured."""
    config.emails_dir.mkdir(parents=True, exist_ok=True)
    msg = EmailMessage()
    msg["From"] = config.smtp_from or f"no-reply@{config.office_id.lower()}.local"
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body_text)

    stamp = utc_now_iso().replace(":", "").replace("-", "")
    eml_path: Path = config.emails_dir / f"ITR_{locator}_{stamp}.eml"
    eml_path.write_text(msg.as_string(), encoding="utf-8")

    smtp_sent = False
    smtp_note = "Saved locally (SMTP not configured)"
    if config.smtp_host:
        try:
            with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if config.smtp_user:
                    smtp.login(config.smtp_user, config.smtp_pass)
                smtp.send_message(msg)
            smtp_sent = True
            smtp_note = f"Sent via SMTP ({config.smtp_host})"
        except Exception as exc:
            smtp_note = f"SMTP send failed ({exc}); archived locally"

    return {
        "path": str(eml_path),
        "to": to_addr,
        "smtp_sent": smtp_sent,
        "note": smtp_note,
    }

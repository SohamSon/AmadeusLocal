"""Configuration, paths, and .env handling for the Amadeus console emulator."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_default_home() -> Path:
    """Use the repo directory when run from a source checkout, or an OS user data dir when installed."""
    if (BASE_DIR / "pyproject.toml").exists() or (BASE_DIR / "amadeus.py").exists():
        return BASE_DIR
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "amadeus-local-console"
        return Path.home() / "amadeus-local-console"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "amadeus-local-console"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "amadeus-local-console"
    return Path.home() / ".local" / "share" / "amadeus-local-console"


DEFAULT_HOME_DIR = _resolve_default_home()
DEFAULT_DATA_DIR = DEFAULT_HOME_DIR / "data"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "amadeus.db"
DEFAULT_ENV_PATH = DEFAULT_HOME_DIR / ".env"

FR24_BASE_URL = "https://fr24api.flightradar24.com/api"


def load_dotenv(env_path: Path | None = None) -> dict[str, str]:
    """Minimal .env parser (no external dependency required)."""
    candidates = [env_path] if env_path is not None else [Path.cwd() / ".env", DEFAULT_ENV_PATH]
    loaded: dict[str, str] = {}
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.exists():
            continue
        seen.add(resolved)
        for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in loaded:
                loaded[key] = value
                os.environ.setdefault(key, value)
    return loaded


def save_env_values(updates: dict[str, str], env_path: Path | None = None) -> Path:
    """Persist configuration values locally in .env while preserving comments/other keys."""
    path = env_path or DEFAULT_ENV_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines: list[str] = []
    if path.exists():
        existing_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    remaining = dict(updates)
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    for key, val in updates.items():
        os.environ[key] = val
    return path


def mask_secret(value: str) -> str:
    """Mask an API token for safe display in console output."""
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


@dataclass
class Config:
    data_dir: Path = DEFAULT_DATA_DIR
    db_path: Path = DEFAULT_DB_PATH
    env_path: Path = DEFAULT_ENV_PATH
    office_id: str = "DELI22100"
    agent_sine: str = "0001AA"
    agent_duty: str = "SU"
    currency: str = "USD"
    home_city: str = "DEL"
    theme: str = "green"
    fr24_api_key: str = ""
    fr24_env: str = "sandbox"  # "sandbox" or "live"
    fr24_timeout: int = 12
    fr24_base_url: str = FR24_BASE_URL
    auto_snapshot: bool = True
    live_network: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""

    @property
    def pnrs_dir(self) -> Path:
        return self.data_dir / "pnrs"

    @property
    def tickets_dir(self) -> Path:
        return self.data_dir / "tickets"

    @property
    def emds_dir(self) -> Path:
        return self.data_dir / "emds"

    @property
    def vouchers_dir(self) -> Path:
        return self.data_dir / "vouchers"

    @property
    def emails_dir(self) -> Path:
        return self.data_dir / "emails"

    @property
    def prints_dir(self) -> Path:
        return self.data_dir / "prints"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.pnrs_dir.mkdir(parents=True, exist_ok=True)
        self.tickets_dir.mkdir(parents=True, exist_ok=True)
        self.emds_dir.mkdir(parents=True, exist_ok=True)
        self.vouchers_dir.mkdir(parents=True, exist_ok=True)
        self.emails_dir.mkdir(parents=True, exist_ok=True)
        self.prints_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        db_path: Path | None = None,
        theme: str | None = None,
        data_dir: Path | None = None,
    ) -> "Config":
        load_dotenv()
        resolved_data = Path(data_dir or os.environ.get("AMADEUS_DATA_DIR") or DEFAULT_DATA_DIR)
        resolved_db = Path(db_path or os.environ.get("AMADEUS_DB_PATH") or (resolved_data / "amadeus.db"))
        cfg = cls(
            data_dir=resolved_data,
            db_path=resolved_db,
            env_path=DEFAULT_ENV_PATH,
            office_id=os.environ.get("AMADEUS_OFFICE_ID", "DELI22100").upper(),
            agent_sine=os.environ.get("AMADEUS_AGENT_SINE", "0001AA").upper(),
            agent_duty=os.environ.get("AMADEUS_AGENT_DUTY", "SU").upper(),
            currency=os.environ.get("AMADEUS_CURRENCY", "USD").upper(),
            home_city=os.environ.get("AMADEUS_HOME_CITY", "DEL").upper(),
            theme=(theme or os.environ.get("AMADEUS_THEME", "green")).lower(),
            fr24_api_key=os.environ.get("FR24_API_KEY", "").strip(),
            fr24_env=os.environ.get("FR24_ENV", "sandbox").strip().lower() or "sandbox",
            fr24_timeout=int(os.environ.get("FR24_TIMEOUT", "12") or "12"),
            auto_snapshot=os.environ.get("AMADEUS_AUTO_SNAPSHOT", "1").strip() not in {"0", "false", "no"},
            live_network=os.environ.get("AMADEUS_LIVE_NETWORK", "0").strip() in {"1", "true", "yes"},
            smtp_host=os.environ.get("AMADEUS_SMTP_HOST", "").strip(),
            smtp_port=int(os.environ.get("AMADEUS_SMTP_PORT", "587") or "587"),
            smtp_user=os.environ.get("AMADEUS_SMTP_USER", "").strip(),
            smtp_pass=os.environ.get("AMADEUS_SMTP_PASS", "").strip(),
            smtp_from=os.environ.get("AMADEUS_SMTP_FROM", "").strip(),
        )
        cfg.ensure_dirs()
        return cfg

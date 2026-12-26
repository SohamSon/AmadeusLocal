"""Official Flightradar24 REST API v1 client (supports Sandbox, Live, JSON import, and local caching)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .db import LocalDB


class FR24Error(Exception):
    """Structured error from the Flightradar24 API client."""

    def __init__(self, message: str, status_code: int = 0):
        super().__init__(message)
        self.status_code = status_code


class FR24Client:
    """Client for the documented Flightradar24 API v1 at https://fr24api.flightradar24.com/api."""

    def __init__(self, config: Config, db: LocalDB):
        self.config = config
        self.db = db

    @property
    def configured(self) -> bool:
        return bool(self.config.fr24_api_key.strip())

    def status_summary(self) -> str:
        if not self.configured:
            return "OFFLINE (SIM+CACHE)"
        return f"API-{self.config.fr24_env.upper()}"

    def _request(self, endpoint: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        if not self.configured:
            raise FR24Error("FR24_API_KEY is not configured. Use FR24 KEY <token> or set it in .env.")

        ep = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        url = f"{self.config.fr24_base_url.rstrip('/')}{ep}"
        clean_params = {k: str(v) for k, v in (params or {}).items() if v is not None and v != ""}
        if clean_params:
            url = f"{url}?{urllib.parse.urlencode(clean_params)}"

        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Accept-Version": "v1",
                "Authorization": f"Bearer {self.config.fr24_api_key.strip()}",
                "User-Agent": "AmadeusLocalConsole/1.0",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.fr24_timeout) as resp:
                status = resp.getcode()
                raw = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(raw) if raw else {}
                self.db.log_fr24_raw(ep, clean_params, self.config.fr24_env, status, payload)
                return status, payload
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(body)
            except ValueError:
                err_json = {"message": body[:300]}
            self.db.log_fr24_raw(ep, clean_params, self.config.fr24_env, exc.code, err_json)
            msg = err_json.get("message") or err_json.get("error") or f"HTTP {exc.code}"
            raise FR24Error(f"FR24 HTTP {exc.code}: {msg}", status_code=exc.code) from exc
        except urllib.error.URLError as exc:
            raise FR24Error(f"FR24 connection failed: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise FR24Error(f"FR24 returned invalid JSON: {exc}") from exc

    def _extract_list(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict):
            for key in ("data", "flights", "results", "items"):
                val = payload.get(key)
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
            if payload.get("fr24_id") or payload.get("iata"):
                return [payload]
        return []

    def fetch_usage(self) -> dict[str, Any]:
        _, payload = self._request("/usage")
        return payload if isinstance(payload, dict) else {"data": payload}

    def fetch_airport(self, code: str) -> dict[str, Any] | None:
        c = code.strip().upper()
        _, payload = self._request(f"/static/airports/{c}/full")
        if not isinstance(payload, dict) or not payload:
            return None
        data = payload.get("data", payload) if isinstance(payload.get("data"), dict) else payload
        if data.get("iata") or data.get("icao"):
            tz_info = data.get("timezone")
            tz_name = tz_info.get("name", "") if isinstance(tz_info, dict) else str(tz_info or "")
            country_info = data.get("country")
            country_name = country_info.get("name", "") if isinstance(country_info, dict) else str(country_info or "")
            country_code = country_info.get("code", "") if isinstance(country_info, dict) else ""
            self.db.upsert_airport(
                {
                    "iata": data.get("iata") or c,
                    "icao": data.get("icao") or "",
                    "name": data.get("name") or "",
                    "city": data.get("city") or "",
                    "country": country_name,
                    "country_code": country_code,
                    "lat": data.get("lat"),
                    "lon": data.get("lon"),
                    "elevation_ft": data.get("elevation"),
                    "timezone": tz_name,
                    "raw": data,
                },
                source=f"FR24-{self.config.fr24_env.upper()}",
            )
        return data

    def fetch_airline(self, code: str) -> dict[str, Any] | None:
        c = code.strip().upper()
        _, payload = self._request(f"/static/airlines/{c}/light")
        if not isinstance(payload, dict) or not payload:
            return None
        data = payload.get("data", payload) if isinstance(payload.get("data"), dict) else payload
        if data.get("iata") or data.get("icao"):
            self.db.upsert_airline(
                {
                    "iata": data.get("iata") or (c if len(c) == 2 else ""),
                    "icao": data.get("icao") or (c if len(c) == 3 else ""),
                    "name": data.get("name") or "",
                    "raw": data,
                },
                source=f"FR24-{self.config.fr24_env.upper()}",
            )
        return data

    def fetch_live_positions(
        self,
        bounds: str = "",
        routes: str = "",
        flights: str = "",
        callsigns: str = "",
        airports: str = "",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if bounds:
            params["bounds"] = bounds
        if routes:
            params["routes"] = routes.upper()
        if flights:
            params["flights"] = flights.upper()
        if callsigns:
            params["callsigns"] = callsigns.upper()
        if airports:
            params["airports"] = airports.upper()

        _, payload = self._request("/live/flight-positions/full", params)
        items = self._extract_list(payload)
        source_label = "FR24-SANDBOX" if self.config.fr24_env == "sandbox" else "FR24"
        for item in items:
            self.db.upsert_fr24_flight(item, source_env=self.config.fr24_env)
            self.db.upsert_schedule_from_fr24(item, source_label=source_label)
        return items

    def fetch_flight_summary(
        self,
        routes: str = "",
        flights: str = "",
        callsigns: str = "",
        operating_as: str = "",
        days_back: int = 7,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        now_utc = datetime.now(timezone.utc)
        start_utc = now_utc - timedelta(days=max(1, days_back))
        params: dict[str, Any] = {
            "flight_datetime_from": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "flight_datetime_to": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": limit,
        }
        if routes:
            params["routes"] = routes.upper()
        if flights:
            params["flights"] = flights.upper()
        if callsigns:
            params["callsigns"] = callsigns.upper()
        if operating_as:
            params["operating_as"] = operating_as.upper()

        _, payload = self._request("/flight-summary/full", params)
        items = self._extract_list(payload)
        source_label = "FR24-SANDBOX" if self.config.fr24_env == "sandbox" else "FR24"
        for item in items:
            self.db.upsert_fr24_flight(item, source_env=self.config.fr24_env)
            self.db.upsert_schedule_from_fr24(item, source_label=source_label)
        return items

    def fetch_flight_tracks(self, fr24_id: str) -> list[dict[str, Any]]:
        fid = fr24_id.strip()
        _, payload = self._request("/flight-tracks", {"flight_id": fid})
        items = self._extract_list(payload)
        tracks: list[dict[str, Any]] = []
        for entry in items:
            if isinstance(entry.get("tracks"), list):
                tracks.extend([t for t in entry["tracks"] if isinstance(t, dict)])
            elif "lat" in entry and "lon" in entry:
                tracks.append(entry)
        self.db.save_fr24_tracks(fid, tracks)
        return tracks

    def sync_route(self, origin: str, dest: str) -> dict[str, Any]:
        route = f"{origin.upper()}-{dest.upper()}"
        live_items: list[dict[str, Any]] = []
        summary_items: list[dict[str, Any]] = []
        errors: list[str] = []

        try:
            live_items = self.fetch_live_positions(routes=route, limit=20)
        except FR24Error as exc:
            errors.append(f"live: {exc}")

        try:
            summary_items = self.fetch_flight_summary(routes=route, days_back=7, limit=20)
        except FR24Error as exc:
            errors.append(f"summary: {exc}")

        return {
            "route": route,
            "live_count": len(live_items),
            "summary_count": len(summary_items),
            "errors": errors,
        }

    def import_json_file(self, path_str: str) -> dict[str, int]:
        """Ingest any local JSON dump matching FR24 live/summary/tracks/airport/airline schema."""
        path = Path(path_str.strip().strip('"'))
        if not path.exists():
            raise FR24Error(f"File not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.db.log_fr24_raw(f"IMPORT:{path.name}", {}, "import", 200, payload)

        flights_n = 0
        tracks_n = 0
        airports_n = 0
        airlines_n = 0

        items = self._extract_list(payload)
        for item in items:
            if item.get("fr24_id") and isinstance(item.get("tracks"), list):
                tracks_n += self.db.save_fr24_tracks(str(item["fr24_id"]), item["tracks"])
            elif item.get("fr24_id") or (item.get("orig_iata") and item.get("dest_iata")):
                if not item.get("fr24_id"):
                    item["fr24_id"] = f"imp_{item.get('callsign','flt')}_{flights_n}"
                self.db.upsert_fr24_flight(item, source_env="import")
                self.db.upsert_schedule_from_fr24(item, source_label="FR24-IMP")
                flights_n += 1
            elif item.get("iata") and ("city" in item or "elevation" in item):
                self.db.upsert_airport(item, source="FR24-IMP")
                airports_n += 1
            elif item.get("iata") and "icao" in item and "name" in item:
                self.db.upsert_airline(item, source="FR24-IMP")
                airlines_n += 1

        return {
            "flights": flights_n,
            "tracks": tracks_n,
            "airports": airports_n,
            "airlines": airlines_n,
        }

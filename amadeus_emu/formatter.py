"""Terminal paging buffer and authentic Amadeus cryptic screen ANSI themes."""

from __future__ import annotations

import os
import sys

try:
    import colorama  # type: ignore
    colorama.just_fix_windows_console()
    HAS_COLOR = True
except Exception:
    HAS_COLOR = False

THEMES = {
    "green": {
        "fg": "\033[92m",
        "dim": "\033[32m",
        "accent": "\033[97m",
        "warn": "\033[93m",
        "err": "\033[91m",
        "prompt": "\033[1;92m",
        "bar": "\033[30;42m",
        "reset": "\033[0m",
    },
    "amber": {
        "fg": "\033[33m",
        "dim": "\033[2;33m",
        "accent": "\033[1;93m",
        "warn": "\033[96m",
        "err": "\033[91m",
        "prompt": "\033[1;93m",
        "bar": "\033[30;43m",
        "reset": "\033[0m",
    },
    "connect": {
        "fg": "\033[96m",
        "dim": "\033[36m",
        "accent": "\033[1;97m",
        "warn": "\033[93m",
        "err": "\033[91m",
        "prompt": "\033[1;94m",
        "bar": "\033[97;44m",
        "reset": "\033[0m",
    },
    "plain": {
        "fg": "",
        "dim": "",
        "accent": "",
        "warn": "",
        "err": "",
        "prompt": "",
        "bar": "",
        "reset": "",
    },
}


class Formatter:
    def __init__(self, theme: str = "green", page_size: int = 22):
        self.theme = theme.lower() if theme.lower() in THEMES else "green"
        self.page_size = page_size
        self.use_color = self.theme != "plain" and (HAS_COLOR or os.environ.get("TERM") or sys.stdout.isatty())

    def set_theme(self, theme: str) -> bool:
        t = theme.lower().strip()
        if t not in THEMES:
            return False
        self.theme = t
        self.use_color = t != "plain" and (HAS_COLOR or bool(os.environ.get("TERM")) or sys.stdout.isatty())
        return True

    def _c(self, key: str) -> str:
        if not self.use_color:
            return ""
        return THEMES[self.theme][key]

    def prompt_str(self, area: str, locator: str = "", queue_tag: str = "") -> str:
        loc_part = f" [{locator}]" if locator else ""
        q_part = f" <{queue_tag}>" if queue_tag else ""
        raw = f"{area}{loc_part}{q_part}> "
        if not self.use_color:
            return raw
        return f"{self._c('prompt')}{raw}{self._c('reset')}"

    def style_output(self, text: str, ok: bool = True) -> str:
        if not self.use_color:
            return text
        reset = self._c("reset")
        out_lines: list[str] = []
        for idx, line in enumerate(text.splitlines()):
            upper = line.upper()
            if not ok and idx == 0:
                out_lines.append(f"{self._c('err')}{line}{reset}")
            elif line.startswith("** ") or line.startswith("--- ") or line.startswith("==="):
                out_lines.append(f"{self._c('accent')}{line}{reset}")
            elif "ERROR" in upper or "CHECK " in upper and upper.startswith("CHECK") or "NOT FOUND" in upper or "INVALID" in upper:
                out_lines.append(f"{self._c('err')}{line}{reset}")
            elif "WARNING" in upper or "NO LIVE FR24" in upper or "SIM" in upper and "[" in line:
                out_lines.append(f"{self._c('warn')}{line}{reset}")
            elif line.startswith("PAGE ") or line.endswith("END OF DISPLAY") or line.startswith(")"):
                out_lines.append(f"{self._c('dim')}{line}{reset}")
            else:
                out_lines.append(f"{self._c('fg')}{line}{reset}")
        return "\n".join(out_lines)

    def paginate(self, lines: list[str], offset: int = 0) -> tuple[str, int, int]:
        """Return (page_text, new_offset, total_pages)."""
        if not lines:
            return "", 0, 1
        total = len(lines)
        max_off = max(0, total - self.page_size)
        clamped = max(0, min(offset, max_off))
        chunk = lines[clamped : clamped + self.page_size]
        cur_page = (clamped // self.page_size) + 1
        total_pages = ((total - 1) // self.page_size) + 1
        footer = ""
        if total > self.page_size:
            more = "  (MD=NEXT MU=PREV MT=TOP MB=END)" if clamped < max_off else "  (END OF DISPLAY - MU=PREV MT=TOP)"
            footer = f"\nPAGE {cur_page}/{total_pages}{more}"
        return "\n".join(chunk) + footer, clamped, total_pages

    def banner(self, office_id: str, agent_sine: str, area: str, fr24_status: str, db_path: str) -> str:
        bar = "=" * 78
        text = "\n".join(
            [
                bar,
                "  AMADEUS SELLING PLATFORM CRYPTIC EMULATOR  v2.0.0  (LOCAL TERMINAL)",
                f"  OFFICE: {office_id:<12} SIGN: {agent_sine:<8} AREA: {area}   FR24: {fr24_status}",
                f"  LOCAL DB: {db_path}",
                "  Type HE for full command help | FR24 STATUS | DB STATUS | QUIT",
                bar,
            ]
        )
        if not self.use_color:
            return text
        return f"{self._c('accent')}{text}{self._c('reset')}"

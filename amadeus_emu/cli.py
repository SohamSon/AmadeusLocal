"""Command-line interface for the Amadeus GDS cryptic console emulator."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .config import Config
from .db import LocalDB
from .engine import AmadeusEngine
from .formatter import Formatter
from .gui import launch_gui
from .seed_data import seed_database


def clear_terminal() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def build_engine(
    db_path: Path | None = None,
    theme: str | None = None,
    data_dir: Path | None = None,
) -> AmadeusEngine:
    cfg = Config.from_env(db_path=db_path, theme=theme, data_dir=data_dir)
    db = LocalDB(cfg)
    seed_database(db)
    fmt = Formatter(theme=cfg.theme)
    return AmadeusEngine(cfg, db, fmt)


_CASE_SENSITIVE_PREFIXES = ("FR24 KEY ", "FR24 IMPORT ")


def _should_preserve_case(prefix: str) -> bool:
    """Preserve argument case for API tokens, file paths, and local agent passwords."""
    seg = prefix.rsplit(";", 1)[-1].lstrip()
    up = seg.upper()
    if any(up.startswith(p) for p in _CASE_SENSITIVE_PREFIXES):
        return True
    if up.startswith("JI ") and seg.count("/") >= 2:
        return True
    if up.startswith("AGENT CREATE ") and (len(seg.split()) >= 5 or (len(seg.split()) == 4 and seg.endswith(" "))):
        return True
    return False


def _format_typed_char(ch: str, prefix: str) -> str:
    """Uppercase typed characters unless entering a case-sensitive FR24 token or file path."""
    return ch if _should_preserve_case(prefix) else ch.upper()


def _redraw_input(buf: list[str], old_len: int, old_cursor: int, new_cursor: int) -> None:
    """Redraw the active input buffer in place without disturbing the ANSI prompt."""
    text = "".join(buf)
    pad = max(0, old_len - len(buf))
    if old_cursor:
        sys.stdout.write("\b" * old_cursor)
    sys.stdout.write(text + (" " * pad))
    back = (len(buf) + pad) - new_cursor
    if back > 0:
        sys.stdout.write("\b" * back)
    sys.stdout.flush()


def _read_char_posix() -> str:
    ch = sys.stdin.read(1)
    if ch != "\x1b":
        return ch
    seq = sys.stdin.read(1)
    if seq != "[":
        return "\x1b"
    code = sys.stdin.read(1)
    if code == "3":
        tail = sys.stdin.read(1)
        return "DEL" if tail == "~" else ""
    return {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT", "H": "HOME", "F": "END"}.get(code, "")


def _read_uppercase_interactive(prompt: str, history: list[str]) -> str:
    """Read a line character-by-character, echoing uppercase live in interactive terminals."""
    sys.stdout.write(prompt)
    sys.stdout.flush()

    buf: list[str] = []
    cursor = 0
    hist_idx = len(history)
    draft: list[str] = []

    def _replace_buf(new_chars: list[str]) -> None:
        nonlocal buf, cursor
        old_len, old_cur = len(buf), cursor
        buf = list(new_chars)
        cursor = len(buf)
        _redraw_input(buf, old_len, old_cur, cursor)

    def _handle_key(key: str) -> str | None:
        nonlocal cursor, hist_idx, draft
        if key in ("\r", "\n"):
            sys.stdout.write("\n")
            sys.stdout.flush()
            return "".join(buf)
        if key == "\x03":
            raise KeyboardInterrupt
        if key in ("\x04", "\x1a"):
            if not buf:
                raise EOFError
            return None
        if key == "\x1b":
            _replace_buf([])
            return None
        if key in ("\x08", "\x7f"):
            if cursor > 0:
                old_len, old_cur = len(buf), cursor
                buf.pop(cursor - 1)
                cursor -= 1
                _redraw_input(buf, old_len, old_cur, cursor)
            return None
        if key == "DEL":
            if cursor < len(buf):
                old_len, old_cur = len(buf), cursor
                buf.pop(cursor)
                _redraw_input(buf, old_len, old_cur, cursor)
            return None
        if key == "LEFT":
            if cursor > 0:
                cursor -= 1
                sys.stdout.write("\b")
                sys.stdout.flush()
            return None
        if key == "RIGHT":
            if cursor < len(buf):
                sys.stdout.write(buf[cursor])
                sys.stdout.flush()
                cursor += 1
            return None
        if key == "HOME":
            if cursor > 0:
                sys.stdout.write("\b" * cursor)
                sys.stdout.flush()
                cursor = 0
            return None
        if key == "END":
            if cursor < len(buf):
                sys.stdout.write("".join(buf[cursor:]))
                sys.stdout.flush()
                cursor = len(buf)
            return None
        if key == "UP":
            if history and hist_idx > 0:
                if hist_idx == len(history):
                    draft = list(buf)
                hist_idx -= 1
                _replace_buf(list(history[hist_idx]))
            return None
        if key == "DOWN":
            if hist_idx < len(history):
                hist_idx += 1
                _replace_buf(list(history[hist_idx]) if hist_idx < len(history) else draft)
            return None
        if len(key) == 1 and key.isprintable():
            out_ch = _format_typed_char(key, "".join(buf[:cursor]))
            old_len, old_cur = len(buf), cursor
            buf.insert(cursor, out_ch)
            cursor += 1
            if cursor == len(buf):
                sys.stdout.write(out_ch)
                sys.stdout.flush()
            else:
                _redraw_input(buf, old_len, old_cur, cursor)
        return None

    if os.name == "nt":
        import msvcrt

        ext_map = {"H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT", "G": "HOME", "O": "END", "S": "DEL"}
        while True:
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):
                key = ext_map.get(msvcrt.getwch(), "")
                if not key:
                    continue
            else:
                key = ch
            result = _handle_key(key)
            if result is not None:
                return result
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while True:
                key = _read_char_posix()
                if not key:
                    continue
                result = _handle_key(key)
                if result is not None:
                    return result
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def read_uppercase_line(prompt: str, history: list[str] | None = None) -> str:
    """Read a command line with live uppercase echo in interactive TTYs."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            return _read_uppercase_interactive(prompt, history if history is not None else [])
        except (ImportError, OSError):
            pass
    line = input(prompt)
    # Transform non-TTY fallback per segment too
    out: list[str] = []
    for ch in line:
        out.append(_format_typed_char(ch, "".join(out)))
    return "".join(out)


def run_repl(engine: AmadeusEngine) -> int:
    # Enable basic arrow-key/history editing when falling back to input()
    try:
        import readline  # type: ignore # noqa: F401
    except Exception:
        pass

    print(
        engine.fmt.banner(
            engine.config.office_id,
            engine.config.agent_sine,
            engine.area.name,
            engine.fr24.status_summary(),
            str(engine.config.db_path),
        )
    )
    print()

    history: list[str] = []
    try:
        while not engine.should_exit:
            try:
                raw = read_uppercase_line(engine.prompt(), history)
            except EOFError:
                print()
                break
            except KeyboardInterrupt:
                print("\n(Press QUIT or EXIT to close session)")
                continue

            if raw.strip() and (not history or history[-1] != raw):
                history.append(raw)

            out, ok = engine.execute_line(raw)
            if engine.clear_screen:
                clear_terminal()
                engine.clear_screen = False
            if engine.launch_gui_requested:
                engine.launch_gui_requested = False
                launch_gui(engine.config, engine.db)
            if out:
                print(engine.fmt.style_output(out, ok=ok))
                print()
    finally:
        engine.db.close()
    return 0


def run_commands(engine: AmadeusEngine, cmds: list[str], quiet: bool = False) -> int:
    exit_code = 0
    try:
        for line in cmds:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if not quiet:
                print(f"{engine.prompt()}{s}")
            out, ok = engine.execute_line(s)
            if out:
                print(engine.fmt.style_output(out, ok=ok))
                print()
            if not ok:
                exit_code = 1
            if engine.should_exit:
                break
    finally:
        engine.db.close()
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Amadeus GDS cryptic console emulator with local SQLite/JSON storage and Flightradar24 API v1 support."
    )
    parser.add_argument(
        "-c",
        "--cmd",
        action="append",
        help="Execute one or more cryptic commands (supports ';' chaining) and exit.",
    )
    parser.add_argument(
        "-s",
        "--script",
        type=Path,
        help="Execute a text file containing one cryptic command per line.",
    )
    parser.add_argument(
        "--theme",
        choices=["green", "amber", "connect", "plain"],
        help="Terminal color theme.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        help="Override path to the SQLite database file.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Override local data directory for DB, JSON snapshots, exports, and backups.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress echoed prompts in --cmd / --script mode.",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Open the graphical local PNRs, E-Tickets, Refunds, EMDs, Files & Agents viewer.",
    )
    args = parser.parse_args(argv)

    engine = build_engine(db_path=args.db, theme=args.theme, data_dir=args.data_dir)
    if args.gui:
        try:
            launch_gui(engine.config, engine.db)
        finally:
            engine.db.close()
        return 0
    if args.cmd:
        return run_commands(engine, args.cmd, quiet=args.quiet)
    if args.script:
        if not args.script.exists():
            print(f"Script file not found: {args.script}", file=sys.stderr)
            engine.db.close()
            return 2
        lines = args.script.read_text(encoding="utf-8").splitlines()
        return run_commands(engine, lines, quiet=args.quiet)
    return run_repl(engine)

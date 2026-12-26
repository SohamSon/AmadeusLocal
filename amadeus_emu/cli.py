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


def run_repl(engine: AmadeusEngine) -> int:
    # Enable basic arrow-key/history editing when readline is available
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

    try:
        while not engine.should_exit:
            try:
                raw = input(engine.prompt())
            except EOFError:
                print()
                break
            except KeyboardInterrupt:
                print("\n(Press QUIT or EXIT to close session)")
                continue

            out, ok = engine.execute_line(raw)
            if engine.clear_screen:
                clear_terminal()
                engine.clear_screen = False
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
    args = parser.parse_args(argv)

    engine = build_engine(db_path=args.db, theme=args.theme, data_dir=args.data_dir)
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

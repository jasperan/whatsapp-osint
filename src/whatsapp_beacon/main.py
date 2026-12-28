import argparse
import sqlite3
import sys
from pathlib import Path
from .config import Config
from .database import Database
from .logger import setup_logging

# The analytics, export and tracker modules are imported inside their branches:
# beacon pulls in Selenium and db_to_excel pulls in openpyxl, together ~85% of
# CLI startup, and only the tracking path needs them.

_LOG_LEVELS = ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')


def _printable(value: object) -> str:
    """Return *value* with terminal control characters removed.

    Contact names and status text come from other people's WhatsApp accounts
    and can carry ANSI escape sequences or OSC clipboard writes. Printing them
    raw lets stored data reprogram the operator's terminal, so control
    characters are dropped at the print site.
    """
    text = str(value)
    return ''.join(ch for ch in text if ch in '\t\n' or not (ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WhatsApp OSINT Tracker")
    parser.add_argument('-u', '--username', help='Username to track')
    parser.add_argument('-l', '--language', help='Language code (en, es, etc.)')
    # default=None (not False): update_from_args skips None, so a value set in
    # config.yaml survives when the flag is absent.
    parser.add_argument('-e', '--excel', help="Export DB to Excel", action='store_true', default=None)
    parser.add_argument('--headless', help="Run in headless mode", action='store_true', default=None)
    parser.add_argument('--chrome-driver-path', dest='chrome_driver_path',
                        help="Path to chromedriver binary (default: auto-detect)")
    parser.add_argument('--chrome-binary-path', dest='chrome_binary_path',
                        help="Path to the Chrome/Chromium browser binary (default: auto-detect)")
    parser.add_argument('--analytics', help="Generate the analytics dashboard and exit", action='store_true')
    parser.add_argument('--analytics-output', dest='analytics_output', default='analytics/index.html',
                        help="Output path for the analytics dashboard HTML file")
    parser.add_argument('--export-json', dest='export_json', default=None,
                        help="Export sessions and presence signals to a JSON file and exit (no browser needed)")
    parser.add_argument('--last-seen', dest='last_seen', action='store_true',
                        help="Print the latest presence signal per contact and exit (no browser needed)")
    parser.add_argument('--config', help="Path to config file", default='config.yaml')
    return parser


def _fail(message: str, code: int = 1) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(code)


def main():
    parser = _build_parser()
    args = parser.parse_args()

    # An explicitly passed --config that does not exist is a typo, not a
    # request for defaults: a wrong data_dir would point at the wrong history.
    explicit_config = args.config != 'config.yaml'
    if explicit_config and not Path(args.config).is_file():
        _fail(f"config file not found: {args.config}")

    config = Config(config_file=args.config)
    config.update_from_args(args)

    if not isinstance(config.username, str):
        _fail(f"'username' in {args.config} must be text, got {type(config.username).__name__}.")
    if not isinstance(config.data_dir, str) or not config.data_dir:
        _fail(f"'data_dir' in {args.config} must be a non-empty path string.")
    if str(config.log_level).upper() not in _LOG_LEVELS:
        _fail(f"'log_level' must be one of {', '.join(_LOG_LEVELS)}; got {config.log_level!r}.")

    setup_logging(log_level=str(config.log_level).upper())

    db_path = Path(config.data_dir) / 'victims_logs.db'

    if args.analytics:
        from .analytics import AnalyticsDashboard
        dashboard = AnalyticsDashboard(db_path=str(db_path), output_file=args.analytics_output)
        try:
            output_path = dashboard.export()
        except sqlite3.Error as e:
            _fail(f"could not read the database at {db_path}: {e}")
        print(f"Analytics dashboard written to {output_path}")
        sys.exit(0)

    if args.export_json:
        from .db_to_excel import export_json
        try:
            output_path = export_json(db_path=str(db_path), output_path=args.export_json)
        except sqlite3.Error as e:
            _fail(f"could not read the database at {db_path}: {e}")
        print(f"JSON export written to {output_path}")
        sys.exit(0)

    if args.last_seen:
        if db_path.exists():
            latest = Database(db_path=str(db_path), read_only=True).get_latest_presence_by_user()
            if latest is None:
                _fail(f"could not read the database at {db_path}.")
        else:
            latest = {}
        if not latest:
            print("No presence data recorded yet. Run the tracker once to start collecting.")
            sys.exit(0)
        filter_name = config.username.strip()
        printed = 0
        for name in sorted(latest):
            if filter_name and name != filter_name:
                continue
            snapshot = latest[name]
            print(
                f"{_printable(name)}: {_printable(snapshot['status_text'])} "
                f"(observed {snapshot['observed_at']})"
            )
            printed += 1
        if not printed:
            print(f"No presence data for {_printable(filter_name)!r}.")
        sys.exit(0)

    if config.excel and not config.username:
        # Export-only run: no contact to track, so do not start a browser.
        if not db_path.exists():
            print(f"No database at {db_path}. Run the tracker once to start collecting.")
            sys.exit(1)
        from .db_to_excel import Converter
        converter = Converter(db_path=str(db_path))
        if not converter.db_to_excel():
            _fail(f"Excel export failed; {converter.excel_file} was not written.")
        print(f"Excel export written to {converter.excel_file}")
        sys.exit(0)

    if not config.username:
        print("Error: Username is required. Set it in config.yaml or use --username.")
        parser.print_help()
        sys.exit(1)

    from .beacon import WhatsAppBeacon
    beacon = WhatsAppBeacon(config)
    beacon.run()

if __name__ == '__main__':
    main()

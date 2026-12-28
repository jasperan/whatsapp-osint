"""Terminal-output guards for the CLI.

Contact names and status text are written by other people on WhatsApp, so they can contain
ANSI escape sequences. Generation 1 of the audit hardened the dashboard (HTML), the Excel
export and the embedded-JSON paths; the ``--last-seen`` listing prints the same data to the
operator's terminal and was not covered (.audit/SECURITY.md, generation 2).

These tests drive the real CLI entry point against a database seeded with hostile text, so
they fail if the sanitising is removed or bypassed by a new print site.
"""
import sys
from pathlib import Path

import pytest

from src.whatsapp_beacon.config import Config
from src.whatsapp_beacon.database import Database
from src.whatsapp_beacon.main import main

# C0 ESC with a colour sequence, a bell, and an OSC 52 clipboard write.
HOSTILE_STATUS = 'online\x1b[31mPWNED\x1b[0m\x07\x1b]52;c;aGFjaw==\x07'
HOSTILE_NAME = 'Evil\x1b[2JContact'


def _seed(data_dir: Path) -> None:
    db = Database(db_path=str(data_dir / 'victims_logs.db'))
    user_id = db.get_or_create_user(HOSTILE_NAME)
    db.insert_presence(user_id, '2026-09-11 08:00:00', 'online', HOSTILE_STATUS)


def _config(data_dir: Path) -> Path:
    config = data_dir / 'config.yaml'
    config.write_text(
        f"data_dir: {data_dir}\nlog_level: INFO\nusername: ''\n", encoding='utf-8'
    )
    return config


def test_last_seen_output_contains_no_control_characters(tmp_path, capsys, monkeypatch):
    _seed(tmp_path)

    # main() reads sys.argv itself, so drive it the way the shell would.
    monkeypatch.setattr(sys, 'argv', ['whatsapp-beacon', '--last-seen', '--config', str(_config(tmp_path))])
    with pytest.raises(SystemExit):
        main()

    out = capsys.readouterr().out
    assert '\x1b' not in out, f"escape sequence reached the terminal: {out!r}"
    assert '\x07' not in out, f"bell/OSC terminator reached the terminal: {out!r}"
    # The visible text must survive: sanitising must not be "drop the whole line".
    assert 'PWNED' in out
    assert 'Evil' in out and 'Contact' in out


def test_last_seen_read_does_not_create_database(tmp_path, capsys, monkeypatch):
    """A read-only query on a fresh install must not leave an empty DB behind."""
    monkeypatch.setattr(sys, 'argv', ['whatsapp-beacon', '--last-seen', '--config', str(_config(tmp_path))])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0
    assert 'No presence data recorded yet' in capsys.readouterr().out
    assert not (tmp_path / 'victims_logs.db').exists()


def test_last_seen_unknown_contact_is_not_silent(tmp_path, capsys, monkeypatch):
    _seed(tmp_path)
    monkeypatch.setattr(
        sys, 'argv',
        ['whatsapp-beacon', '--last-seen', '-u', 'Nobody', '--config', str(_config(tmp_path))],
    )
    with pytest.raises(SystemExit):
        main()
    out = capsys.readouterr().out
    assert "No presence data for 'Nobody'." in out


def test_last_seen_corrupt_database_fails_loudly(tmp_path, capsys, monkeypatch):
    """A corrupt database is not the same thing as an empty one."""
    config = _config(tmp_path)
    (tmp_path / 'victims_logs.db').write_bytes(b'not a database at all')
    monkeypatch.setattr(sys, 'argv', ['whatsapp-beacon', '--last-seen', '--config', str(config)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert 'could not read the database' in capsys.readouterr().err


def _corrupt(tmp_path):
    db_path = tmp_path / 'victims_logs.db'
    db_path.write_bytes(b'not a database at all')
    return db_path


def test_excel_corrupt_database_fails_loudly(tmp_path, capsys, monkeypatch):
    _corrupt(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['whatsapp-beacon', '--excel', '--config', str(_config(tmp_path))])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert 'Excel export written' not in captured.out
    assert not (tmp_path / 'History_wp.xlsx').exists()


def test_export_json_corrupt_database_fails_loudly(tmp_path, capsys, monkeypatch):
    _corrupt(tmp_path)
    monkeypatch.setattr(
        sys, 'argv',
        ['whatsapp-beacon', '--export-json', 'out.json', '--config', str(_config(tmp_path))],
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert not (tmp_path / 'out.json').exists()


def test_config_file_controls_headless(tmp_path):
    """headless:true in config.yaml must survive when the flag is absent.

    argparse store_true used to default these to False, and update_from_args
    copied that False over the config file's value.
    """
    from src.whatsapp_beacon.main import _build_parser

    config_file = tmp_path / 'config.yaml'
    config_file.write_text('headless: true\nexcel: true\n', encoding='utf-8')

    config = Config(config_file=str(config_file))
    config.update_from_args(_build_parser().parse_args([]))
    assert config.headless is True
    assert config.excel is True

    config.update_from_args(_build_parser().parse_args(['--headless']))
    assert config.headless is True


def test_missing_explicit_config_file_is_an_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['whatsapp-beacon', '--config', str(tmp_path / 'nope.yaml')])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert 'config file not found' in capsys.readouterr().err


def test_cli_import_does_not_load_selenium_or_openpyxl():
    """The no-browser commands must not pay for Selenium/openpyxl at startup."""
    import subprocess
    import sys
    from pathlib import Path

    code = (
        "import sys, src.whatsapp_beacon.main; "
        "print(sorted(m for m in ('selenium', 'openpyxl') if m in sys.modules))"
    )
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, '-c', code], cwd=root, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == '[]'

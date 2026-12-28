from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, Alignment
import sqlite3
import logging
import json
from datetime import datetime
from pathlib import Path

from .database import Database
from .private_files import create_private_file, make_private_dir

logger = logging.getLogger(__name__)

# Excel (and LibreOffice) evaluate a leading '=' as a formula. Contact names and presence
# text are attacker-influenced, so those cells are forced to text.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _write_text(sheet, coordinate: str, value) -> None:
    """Write a cell value, forcing text when it could be read as a spreadsheet formula."""
    cell = sheet[coordinate]
    if isinstance(value, str):
        # Control characters that XML cannot carry make openpyxl raise on assignment; one such
        # character in a stored status text would otherwise block every later export.
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell.value = value
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        # openpyxl infers a formula from a leading '='; forcing the string type keeps the
        # stored value identical while preventing evaluation when the file is opened.
        cell.data_type = "s"


def _as_seconds(value) -> int:
    """A stored time_connected as an int; tolerate text that is not seconds."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0

class Converter:
    def __init__(self, db_path: str = 'data/victims_logs.db', excel_file: str = 'History_wp.xlsx'):
        self.db_path = Path(db_path)
        self.excel_file = Path(excel_file)

    def db_to_excel(self) -> bool:
        """Exports data from the database to an Excel file.

        Returns True when the workbook was written. Every failure is logged
        here AND returned, so callers can report it instead of claiming a
        success that never happened.
        """
        if not self.db_path.exists():
            logger.error(f"Database not found at {self.db_path}")
            return False

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                wb = Workbook()
                ws = wb.active

                bold = Font(bold=True, name='Arial', color="00800000", size=10)
                align = Alignment(horizontal="center")

                headers = [
                    ("A", 15, "Session ID"),
                    ("B", 17, "Username"),
                    ("C", 20, "Start DateTime"),
                    ("D", 20, "End DateTime"),
                    ("E", 15, "Time Connected (s)")
                ]

                for col, width, title in headers:
                    ws.column_dimensions[col].width = width
                    cell = ws[f"{col}1"]
                    cell.font = bold
                    cell.alignment = align
                    cell.value = title

                ws.title = "History Of Their Wp"

                query = '''
                    SELECT
                        s.id,
                        u.user_name,
                        s.start_date || ' ' || s.start_hour || ':' || s.start_minute || ':' || s.start_second AS start_datetime,
                        s.end_date || ' ' || s.end_hour || ':' || s.end_minute || ':' || s.end_second AS end_datetime,
                        s.time_connected
                    FROM Sessions s
                    JOIN Users u ON s.user_id = u.id
                    WHERE s.end_date IS NOT NULL
                    ORDER BY s.start_date DESC, s.start_hour DESC, s.start_minute DESC, s.start_second DESC
                '''
                cursor.execute('SELECT COUNT(*) FROM Sessions WHERE end_date IS NULL')
                open_count = cursor.fetchone()[0]
                if open_count:
                    logger.warning(
                        f"{open_count} session(s) still in progress are not included "
                        "in this export; they have no end time yet."
                    )

                cursor.execute(query)
                all_data = cursor.fetchall()

                # Presence worksheet: passive "last seen" / typing / online evidence.
                presence_headers = [
                    ("A", 17, "Username"),
                    ("B", 20, "Observed At"),
                    ("C", 15, "Status Kind"),
                    ("D", 34, "Status Text"),
                    ("E", 20, "Last Seen (parsed)"),
                ]
                ws2 = wb.create_sheet(title="Presence")
                for col, width, title in presence_headers:
                    ws2.column_dimensions[col].width = width
                    cell = ws2[f"{col}1"]
                    cell.font = bold
                    cell.alignment = align
                    cell.value = title

                presence_data = list(reversed(
                    Database(str(self.db_path), read_only=True).get_presence_history()
                ))

            for row_idx, data in enumerate(all_data, start=2):
                _write_text(ws, f"A{row_idx}", data[0])
                _write_text(ws, f"B{row_idx}", data[1])
                _write_text(ws, f"C{row_idx}", data[2])
                _write_text(ws, f"D{row_idx}", data[3])
                # Seconds as a number, so spreadsheet SUM over the column works.
                _write_text(ws, f"E{row_idx}", _as_seconds(data[4]))

            for row_idx, data in enumerate(presence_data, start=2):
                _write_text(ws2, f"A{row_idx}", data['user_name'])
                _write_text(ws2, f"B{row_idx}", data['observed_at'])
                _write_text(ws2, f"C{row_idx}", data['status_kind'])
                _write_text(ws2, f"D{row_idx}", data['status_text'])
                _write_text(ws2, f"E{row_idx}", data['last_seen'])

            try:
                make_private_dir(self.excel_file.parent)
                create_private_file(self.excel_file)
                wb.save(self.excel_file)
                if not all_data and not presence_data:
                    logger.info(
                        f"No sessions or presence data recorded yet. "
                        f"Wrote a header-only workbook to {self.excel_file}"
                    )
                else:
                    logger.info(f"All data added to your Excel file: {self.excel_file}")
            except PermissionError:
                logger.error(f"Please close '{self.excel_file}' and restart the program.")
                return False

            return True

        except sqlite3.Error as e:
            logger.error(f"Database error: {e}")
            return False


def export_json(db_path: str = 'data/victims_logs.db', output_path: str = 'analytics/sessions.json') -> Path:
    """Writes sessions and presence signals to a JSON file for pipelines.

    Returns the written path.
    """
    out = Path(output_path)
    db = Path(db_path)
    payload = {
        'exported_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'sessions': [],
        'presence': [],
    }
    if db.exists():
        # An unreadable database must fail the export loudly (sqlite3.Error
        # propagates), not quietly replace a good earlier export with empty lists.
        with sqlite3.connect(str(db)) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT
                    u.user_name,
                    s.start_date || ' ' || s.start_hour || ':' || s.start_minute || ':' || s.start_second AS start_datetime,
                    s.end_date || ' ' || s.end_hour || ':' || s.end_minute || ':' || s.end_second AS end_datetime,
                    s.time_connected
                FROM Sessions s
                JOIN Users u ON s.user_id = u.id
                ORDER BY s.start_date ASC, s.start_hour ASC, s.start_minute ASC, s.start_second ASC
            ''')
            for row in cursor.fetchall():
                payload['sessions'].append({
                    'user_name': row[0],
                    'start_datetime': row[1],
                    'end_datetime': row[2],
                    'time_connected': row[3],
                })
        # Presence rows come from the canonical Database accessor so the query
        # and row shape stay defined in exactly one place.
        payload['presence'] = Database(db_path=str(db), read_only=True).get_presence_history()

    make_private_dir(out.parent)
    create_private_file(out)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    logger.info(f"JSON export written to {out}")
    return out

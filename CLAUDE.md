# whatsapp-osint

WhatsApp Beacon: Selenium tool that watches WhatsApp Web for a contact's online/offline presence, logs sessions to SQLite, and exports Excel/JSON and an HTML dashboard (`src/whatsapp_beacon/`, Python 3.10+).
Tests: `uv run pytest` from the repo root (offline; no browser needed).

- Session timestamps are stored split across separate date/hour/minute/second columns, not a single column.
- Runtime outputs (`data/`, `logs/`, `analytics/`, `History_wp.xlsx`) hold monitored contacts' data and are gitignored; never commit them.
- When WhatsApp's DOM changes break selectors, update the `_*_XPATHS` candidate lists in `beacon.py`.
- Prefer `data-testid` and `aria-label` over positional XPaths.

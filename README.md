# WhatsApp Beacon

WhatsApp Beacon watches a contact's presence on WhatsApp Web, records every
online session to a local SQLite database, and turns that history into an
Excel export, a JSON dump, and a static analytics dashboard you can open in
any browser.

It is for OSINT research and personal forensics: you want to know *when* a
contact is online, how predictable their schedule is, and what evidence
exists between sessions — with all data kept local and private on your
machine.

> **Disclaimer**: This tool is for educational and research purposes only.
> Do not use it for stalking or any illegal activities.

|  |
|---|
| ![Analytics dashboard overview](https://raw.githubusercontent.com/jasperan/whatsapp-osint/master/assets/analytics-dashboard-overview.jpg) |
| The analytics dashboard: KPIs over closed sessions, a weekday/hour heatmap, and a leaderboard
with last-seen evidence and a schedule-regularity score per contact. The still-running session is
listed, not counted. |

[![PyPI](https://img.shields.io/pypi/v/whatsapp-osint)](https://pypi.org/project/whatsapp-osint/)
[![CI](https://img.shields.io/github/actions/workflow/status/jasperan/whatsapp-osint/ci.yml?branch=master&label=CI)](https://github.com/jasperan/whatsapp-osint/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

## About the author

Built by [Nacho Martinez](https://jasperan.github.io), AI engineer and co-instructor of two
[DeepLearning.AI](https://www.deeplearning.ai/courses/building-adaptive-ai-agents) courses on AI agents.
[Follow @jasperan on GitHub](https://github.com/jasperan) for new open-source projects, or try:

- [After Hours](https://github.com/jasperan/omp-agent-sim): a live pixel-art office for your coding agents ([demo](https://jasperan.github.io/omp-agent-sim/demo/))
- [Agent Reasoning](https://github.com/jasperan/agent-reasoning): reasoning strategies for open-source LLMs, from chain of thought to tree search

## Compatibility

The tracker reads WhatsApp Web's DOM, which WhatsApp changes without notice.
When a selector breaks, the XPath candidate lists to update live in
`src/whatsapp_beacon/beacon.py`. Only Chrome/Chromium is supported.

## Features

- **Session tracking**: logs every online → offline transition with exact
  timestamps, in a visible or headless browser.
- **Presence intelligence**: while tracking, it also records the status text
  WhatsApp shows — "online", "last seen today at 14:32", "last seen on
  12/31/2025 at 23:59", "typing…" — in 8 UI languages, so you keep evidence
  between sessions.
- **Analytics dashboard**: one static HTML file with KPIs, a per-contact
  leaderboard with last-seen evidence and a schedule-regularity score (0–100),
  daily online-time bars, a weekday/hour heatmap, duration buckets, recent and
  longest session tables, a presence trail, and live filtering — no server,
  no JavaScript framework.
- **Exports**: Excel (`History_wp.xlsx`, sessions + presence worksheets) and
  JSON for your own pipelines.
- **Browser-free commands**: `--analytics`, `--last-seen`, `--export-json`
  and export-only `--excel` run without a browser and without touching the
  database.
- **Private by default**: the database, exports and logs are created
  owner-only (`0600`); nothing leaves your machine.
- One contact per run. Runs share the saved browser profile, so tracking a
  second contact in parallel needs its own `data_dir` (and its own WhatsApp
  login).

## Installation

### Install from PyPI

```bash
python3 -m pip install whatsapp-osint
```

The package installs 2 equivalent entry points:

- `whatsapp-osint`
- `whatsapp-beacon`

### One-click installer from GitHub

```bash
curl -fsSL https://raw.githubusercontent.com/jasperan/whatsapp-osint/master/install.sh | bash
```

What it does:

- clones or updates the repo into `./whatsapp-osint`
- creates `./whatsapp-osint/.venv`
- installs the package and the `whatsapp-beacon` command
- on Linux, uses `sudo` when needed to install missing system packages and Chrome/Chromium
- verifies that a browser binary is available before it finishes

If you want a custom location:

```bash
curl -fsSL https://raw.githubusercontent.com/jasperan/whatsapp-osint/master/install.sh | PROJECT_DIR="$HOME/whatsapp-osint" bash
```

<details>
<summary>Manual / development install</summary>

Use this only if you explicitly want to manage setup yourself.

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/jasperan/whatsapp-osint.git
cd whatsapp-osint
uv sync                       # creates .venv with the package and the dev tools
uv run pytest                 # run the test suite
uv run whatsapp-beacon --help
```

</details>

### Install with OTinstaller (Linux)

[OTinstaller](https://github.com/OSINTVerseHQ/OTinstaller) is a third-party tool manager that installs the PyPI release into its own virtualenv. It isn't maintained here, so please report problems with it [on the OTinstaller tracker](https://github.com/OSINTVerseHQ/OTinstaller/issues). Chrome or Chromium is still needed.

```bash
pipx install otinstaller
otinstaller init
otinstaller install whatsapp-osint
otinstaller run whatsapp-osint -- -u "John Doe"   # same as whatsapp-beacon -u "John Doe"
```

## Run it

If you installed from PyPI:

```bash
whatsapp-osint -u "John Doe"
```

`whatsapp-osint` and `whatsapp-beacon` run the same CLI. The rest of the examples keep using `whatsapp-beacon`.

If you used the GitHub installer:

```bash
cd whatsapp-osint
source .venv/bin/activate
whatsapp-beacon -u "John Doe"
```

If you do not want to activate the venv first:

```bash
./whatsapp-osint/.venv/bin/whatsapp-beacon -u "John Doe"
```

### First run

The first run must authenticate with WhatsApp Web.

- **Non-headless** is the easiest path. Scan the QR code once, then the saved browser profile will be reused.
- **Headless** also works. If the session is not authenticated yet, the tool will save a QR screenshot to `qrcode.png`.

Example:

```bash
whatsapp-beacon -u "Maria" --headless
```

|  |
|---|
| ![First-run WhatsApp Web authentication](https://raw.githubusercontent.com/jasperan/whatsapp-osint/master/assets/whatsapp-web-first-run.jpg) |

## Analytics

Generate a static HTML dashboard from the collected SQLite history:

```bash
whatsapp-beacon --analytics
```

By default, the report is written to:

```text
analytics/index.html
```

Custom output path:

```bash
whatsapp-beacon --analytics --analytics-output reports/contact-dashboard.html
```

Once generated, open it in your browser:

```bash
xdg-open analytics/index.html
# or on macOS
open analytics/index.html
```

The same dashboard, filtered to a single contact — every figure and table on
the page is recomputed for the selection:

|  |
|---|
| ![Analytics dashboard filtered to one contact](https://raw.githubusercontent.com/jasperan/whatsapp-osint/master/assets/analytics-dashboard-filtered.jpg) |

## Presence intelligence

Beyond online/offline blocks, the tracker records the status text WhatsApp shows for a contact ("online", "last seen today at 14:32", "last seen yesterday at 21:05", "last seen on 12/31/2025 at 23:59", "typing…"). This fills the gaps between sessions with actionable evidence.

Query the latest evidence per contact without launching a browser:

```bash
# All contacts
whatsapp-beacon --last-seen
# Single contact
whatsapp-beacon -u "Maria" --last-seen
```

Export everything to JSON for your own tooling:

```bash
whatsapp-beacon --export-json export.json
```

The JSON contains `sessions` (per-session online blocks) and `presence` (per-observation status signals with parsed `last_seen` timestamps).

The Excel export (`--excel`) also gains a **Presence** worksheet alongside the session history.

## Command line arguments

| Argument | Description | Default |
|----------|-------------|---------|
| `-u`, `--username` | Exact WhatsApp contact name to track. | Required for tracking |
| `-l`, `--language` | WhatsApp Web UI language: `en`, `es`, `de`, `fr`, `it`, `pt`, `cat` or `tr`. | `en` |
| `-e`, `--excel` | Export the database to `History_wp.xlsx`. Without `-u` it exports and exits (no browser needed); with `-u` it exports, then starts tracking. | `False` |
| `--headless` | Run without a visible browser window. | `False` |
| `--chrome-driver-path` | Explicit path to `chromedriver`. | Auto-detect |
| `--chrome-binary-path` | Explicit path to Chrome or Chromium. | Auto-detect |
| `--analytics` | Generate the analytics dashboard and exit. | `False` |
| `--analytics-output` | Output path for the analytics HTML report. | `analytics/index.html` |
| `--export-json` | Export sessions + presence to a JSON file and exit (no browser needed). | Off |
| `--last-seen` | Print the latest presence signal per contact and exit (no browser needed). | `False` |
| `--config` | Path to a custom config file. | `config.yaml` |

## Configuration

You can keep defaults in `config.yaml`:

```yaml
username: "Target Name"
language: "en"
headless: false
excel: false
log_level: "INFO"
data_dir: "data"
chrome_driver_path: null
chrome_binary_path: null
```

Command-line flags override the file. Only Chrome/Chromium is supported.

## Output

- **Logs**: `logs/whatsapp_beacon.log`
- **Database**: `data/victims_logs.db`
- **Excel export**: `History_wp.xlsx`
- **Analytics report**: `analytics/index.html` by default
- **Saved WhatsApp profile**: `data/chrome_profile`

## Troubleshooting

### `cannot find Chrome binary`

The installer now tries to fix this automatically on Linux. If your distro keeps the browser in a weird place, launch with an explicit path:

```bash
whatsapp-beacon -u "John Doe" --chrome-binary-path /full/path/to/browser
```

Useful checks:

```bash
which google-chrome google-chrome-stable chromium chromium-browser
whatsapp-beacon --help
```

### `Username is required`

Tracking mode needs a contact name:

```bash
whatsapp-beacon -u "John Doe"
```

Analytics mode does not:

```bash
whatsapp-beacon --analytics
```

### The tracker stopped detecting online/offline

WhatsApp Web's DOM changed. Update the XPath candidate lists
(`_LOGIN_READY_XPATHS`, `_SEARCH_BOX_XPATHS`, `_SEARCH_RESULT_XPATHS`,
`_STATUS_XPATHS`) in `src/whatsapp_beacon/beacon.py`; prefer `data-testid`
and `aria-label` selectors over positional ones.

## Contributing

Contributions are welcome. Fork it, build what you need, and send a PR.

## License

Distributed under the MIT License. See `LICENSE` for more information.

## Credits

Original concept developed in 2019. Revamped in 2025 for better performance and usability.

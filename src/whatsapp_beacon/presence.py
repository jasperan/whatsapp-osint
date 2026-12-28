"""Parsing of WhatsApp Web presence / status strings.

WhatsApp Web exposes a contact's current presence in the chat header and in
the sidebar subtitles. Typical values look like::

    online
    typing…
    last seen today at 14:32
    last seen yesterday at 21:05
    last seen at 14:32                  (older builds, implies today)
    last seen on 31/12/2025 at 23:59    (EU / other locales)
    last seen on 12/31/2025 at 23:59    (US locale)

The classic WhatsApp Beacon only records *online* blocks. This module turns
the status *text* into structured snapshots so the tool can passively record
"last seen" evidence — the moments between sessions when a contact was active
but not currently online.

The parser is deliberately best-effort: it understands a curated set of
languages and date layouts, and it always preserves the raw text, so a new
WhatsApp wording degrades to ``other`` instead of silently dropping data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

# Status kinds emitted by PresenceParser.
ONLINE = 'online'
LAST_SEEN = 'last_seen'
TYPING = 'typing'
OTHER = 'other'

# Canonical online-status word per language. beacon.py imports this dict so the
# tracker's online-detection XPath and the parser can never drift apart.
ONLINE_WORDS: Dict[str, str] = {
    'en': 'online',
    'de': 'online',
    'pt': 'online',
    'es': 'en línea',
    'fr': 'en ligne',
    'it': 'in linea',
    'cat': 'en línia',
    'tr': 'çevrimiçi',
}

# Localized "last seen" stems (as they appear in WhatsApp Web).
# Accented vowels are matched explicitly so 'última' and 'último' parse.
LAST_SEEN_STEMS: Dict[str, str] = {
    'en': 'last seen',
    'es': r'visto por (?:u|ú)ltima vez',
    'de': 'zuletzt online',
    'fr': r'vu(?:e)? en ligne|derni[eè]re connexion',
    'it': r'visto online|ultimo accesso',
    'pt': r'visto por (?:u|ú)ltimo',
    'tr': r'son g[oö]r[üu]lme',
    'cat': r'vist per (?:u|ú)ltima vegada',
}

TODAY_WORDS: Dict[str, str] = {
    'en': 'today',
    'es': 'hoy',
    'de': 'heute',
    'fr': r"aujourd'hui",
    'it': 'oggi',
    'pt': 'hoje',
    'tr': 'bugün',
    'cat': 'avui',
}

YESTERDAY_WORDS: Dict[str, str] = {
    'en': 'yesterday',
    'es': 'ayer',
    'de': 'gestern',
    'fr': 'hier',
    'it': 'ieri',
    'pt': 'ontem',
    'tr': 'dün',
    'cat': 'ahir',
}

# Substrings that indicate active typing / recording states.
_TYPING_MARKERS = (
    'typing',
    'escribiendo',
    'grabando',
    'recording',
    'digitando',
    'yazıyor',
    'yaziyor',
    'écrit',
)

_TIME_RE = re.compile(r'(?<!\d)(\d{1,2}):(\d{2})(?!\d)')

# Date layouts tried for "last seen on <DATE> at HH:MM", day-first for the
# locales that write dates that way. English WhatsApp builds write month-first
# (US order), so English tries that before day-first.
_DATE_FORMATS_DAY_FIRST = (
    '%Y-%m-%d',
    '%d/%m/%Y',
    '%d-%m-%Y',
    '%m/%d/%Y',
    '%m-%d-%Y',
    '%d.%m.%Y',
    '%Y/%m/%d',
)
_DATE_FORMATS_MONTH_FIRST = (
    '%Y-%m-%d',
    '%m/%d/%Y',
    '%d/%m/%Y',
    '%m-%d-%Y',
    '%d-%m-%Y',
    '%d.%m.%Y',
    '%Y/%m/%d',
)
_MONTH_FIRST_LANGUAGES = ('en',)

# A date written with separators but without a localized introducer (Turkish
# and Catalan builds have none): "last seen 5/12/2026 at …".
_BARE_DATE_RE = re.compile(r'[0-9]{1,4}[./\-][0-9]{1,2}[./\-][0-9]{1,4}')

# Localized introducers for "last seen on <DATE> at …" per language.
_ON_WORDS: Dict[str, Optional[str]] = {
    'en': 'on', 'es': 'el', 'de': 'am', 'fr': 'le',
    'it': 'il', 'pt': 'em', 'tr': None, 'cat': None,
}

# Localized weekday names, Monday first. A "last seen <weekday>" status
# anchors to the most recent day with that name, not to today.
_WEEKDAY_WORDS: Dict[str, tuple] = {
    'en': ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
    'es': ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'),
    'de': ('montag', 'dienstag', 'mittwoch', 'donnerstag', 'freitag', 'samstag', 'sonntag'),
    'fr': ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'),
    'it': ('lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica'),
    'pt': ('segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo'),
    'cat': ('dilluns', 'dimarts', 'dimecres', 'dijous', 'divendres', 'dissabte', 'diumenge'),
    'tr': ('pazartesi', 'salı', 'çarşamba', 'perşembe', 'cuma', 'cumartesi', 'pazar'),
}

# Meridiem markers tried after the time match, longest first so 'p.m.' wins
# over a naive 'p' match.
_MERIDIEM_RE = re.compile(r'\s*(a\.?\s?m\.?|p\.?\s?m\.?|am|pm)\b', re.IGNORECASE)


@dataclass
class PresenceSnapshot:
    """A parsed presence observation.

    ``kind`` is one of ``online``, ``last_seen``, ``typing``, ``other``.
    ``last_seen`` carries the parsed local datetime as ``%Y-%m-%d %H:%M:%S``
    when ``kind == last_seen`` (it is also populated for the plain / no-anchor
    forms when a time of day could be extracted). ``text`` is the raw status
    string, always preserved.
    """

    kind: str
    text: str
    last_seen: Optional[str] = None

    @property
    def is_online(self) -> bool:
        return self.kind == ONLINE


class PresenceParser:
    """Parses one presence string into a :class:`PresenceSnapshot`.

    ``now`` is injectable so tests can pin the reference clock. The language
    follows :data:`ONLINE_WORDS` keys (``en``, ``es``, ``de``, ``fr``, ``it``,
    ``pt``, ``cat``, ``tr``); unknown languages fall back to English wording.
    """

    def __init__(self, language: str = 'en', now: Optional[datetime] = None) -> None:
        self.language = (language or 'en').lower()
        self.now = now or datetime.now()
        self._stem = re.compile(
            LAST_SEEN_STEMS.get(self.language, LAST_SEEN_STEMS['en']),
            re.IGNORECASE,
        )
        self._today = re.compile(
            TODAY_WORDS.get(self.language, TODAY_WORDS['en']),
            re.IGNORECASE,
        )
        self._yesterday = re.compile(
            YESTERDAY_WORDS.get(self.language, YESTERDAY_WORDS['en']),
            re.IGNORECASE,
        )

    def parse(self, raw_text: Optional[str]) -> PresenceSnapshot:
        text = (raw_text or '').strip()
        if not text:
            return PresenceSnapshot(kind=OTHER, text='')

        lowered = text.lower()

        # Check the localized "last seen" stem first: texts like German
        # "zuletzt online heute um 14:32" contain the word "online" yet
        # describe a past presence, not a current one.
        if self._stem.search(lowered):
            return self._parse_last_seen(text, lowered)

        if self._is_online(lowered):
            return PresenceSnapshot(kind=ONLINE, text=text)

        if self._is_typing(lowered):
            return PresenceSnapshot(kind=TYPING, text=text)

        return PresenceSnapshot(kind=OTHER, text=text)

    # -- helpers ----------------------------------------------------------

    def _is_online(self, lowered: str) -> bool:
        word = ONLINE_WORDS.get(self.language, ONLINE_WORDS['en']).lower()
        if word in lowered:
            return True
        # Generic fallback: bare "online" appears in every locale.
        return bool(re.search(r'(^|[^a-z])online([^a-z]|$)', lowered))

    def _is_typing(self, lowered: str) -> bool:
        return any(marker in lowered for marker in _TYPING_MARKERS)

    def _parse_last_seen(self, text: str, lowered: str) -> PresenceSnapshot:
        anchor = self._resolve_anchor(lowered)
        date_match, explicit_date_seen = self._resolve_on_date(lowered)
        time_match = _TIME_RE.search(text)

        if not time_match:
            return PresenceSnapshot(kind=LAST_SEEN, text=text)

        hour, minute = int(time_match.group(1)), int(time_match.group(2))
        # 12-hour builds: "last seen today at 2:32 PM" means 14:32.
        meridiem = _MERIDIEM_RE.match(text, time_match.end())
        if meridiem and hour < 13:
            if meridiem.group(1).lower().startswith('p'):
                hour += 12 if hour < 12 else 0
            elif hour == 12:
                hour = 0
        if hour > 23 or minute > 59:
            return PresenceSnapshot(kind=LAST_SEEN, text=text)

        # An explicit date we could not understand (unknown order, other
        # calendar) must not silently become "today": storing a wrong
        # timestamp is worse than storing none.
        if explicit_date_seen and date_match is None:
            return PresenceSnapshot(kind=LAST_SEEN, text=text)

        base = date_match or anchor
        candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)

        # "last seen today at 23:00" observed at 07:00 means the clock on the
        # status refers to the previous day. An explicit date ("last seen on
        # 12/5/2026") is not relative wording: shifting it a day would invent
        # a different day, so it is kept as parsed.
        if date_match is None and candidate > self.now + timedelta(minutes=5):
            candidate -= timedelta(days=1)

        return PresenceSnapshot(
            kind=LAST_SEEN,
            text=text,
            last_seen=candidate.strftime('%Y-%m-%d %H:%M:%S'),
        )

    def _resolve_anchor(self, lowered: str) -> datetime:
        """The day a 'last seen' status refers to, as midnight.

        'yesterday' anchors a day back; a weekday name ('last seen Friday …')
        anchors to the most recent day with that name, today included.
        """
        today = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self._yesterday.search(lowered):
            return today - timedelta(days=1)

        # Longest first so Turkish 'cumartesi' (Saturday) wins over 'cuma'
        # (Friday), which it contains.
        weekdays = _WEEKDAY_WORDS.get(self.language, _WEEKDAY_WORDS['en'])
        best_index, best_length = None, 0
        for index, name in enumerate(weekdays):
            if len(name) > best_length and name in lowered:
                best_index, best_length = index, len(name)
        if best_index is not None:
            return today - timedelta(days=(today.weekday() - best_index) % 7)

        return today

    def _resolve_on_date(self, lowered: str) -> Tuple[Optional[datetime], bool]:
        """Extract a concrete date from 'last seen on <DATE> at …'.

        Returns the parsed date (or None) and whether the text carries an
        explicit date at all — a date that is present but unparseable must
        not fall back to today.

        Date layouts vary by locale; English builds write month-first (US
        order), the others day-first. Turkish and Catalan have no localized
        introducer, so a bare separated date pattern is matched instead.
        """
        on_word = _ON_WORDS.get(self.language)
        if on_word:
            pattern = re.compile(
                r'\b' + re.escape(on_word) + r'\s+([0-9]{1,4}[./\-][0-9]{1,2}[./\-][0-9]{1,4})',
                re.IGNORECASE,
            )
            match = pattern.search(lowered)
            if not match:
                # No introducer in the text at all: no explicit date.
                return None, False
            raw_date = match.group(1)
        else:
            match = _BARE_DATE_RE.search(lowered)
            if not match:
                return None, False
            raw_date = match.group(0)

        if self.language in _MONTH_FIRST_LANGUAGES:
            formats = _DATE_FORMATS_MONTH_FIRST
        else:
            formats = _DATE_FORMATS_DAY_FIRST
        for fmt in formats:
            try:
                return datetime.strptime(raw_date, fmt), True
            except ValueError:
                continue
        return None, True

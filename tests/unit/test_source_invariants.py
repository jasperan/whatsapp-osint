"""Repo invariants that used to live as prose in agent instructions.

* every supported language is present in every per-language table,
* the Selenium XPath candidate lists keep their shape,
* presence capture never raises into the polling loop,
* every third-party import in the package is declared in pyproject.toml,
* settings layer defaults -> config file -> CLI args.
"""
import ast
import re
import sys
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.whatsapp_beacon import beacon as beacon_module
from src.whatsapp_beacon import presence
from src.whatsapp_beacon.beacon import WhatsAppBeacon
from src.whatsapp_beacon.config import Config

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = REPO_ROOT / 'src' / 'whatsapp_beacon'


def test_every_language_table_has_the_same_languages():
    """Adding a language to one presence table but not the others silently degrades it to English."""
    tables = {
        'ONLINE_WORDS': presence.ONLINE_WORDS,
        'LAST_SEEN_STEMS': presence.LAST_SEEN_STEMS,
        'TODAY_WORDS': presence.TODAY_WORDS,
        'YESTERDAY_WORDS': presence.YESTERDAY_WORDS,
        '_ON_WORDS': presence._ON_WORDS,
    }
    expected = set(presence.ONLINE_WORDS)
    for name, table in tables.items():
        assert set(table) == expected, f"{name} languages differ from ONLINE_WORDS: {set(table) ^ expected}"


@pytest.mark.parametrize('language', sorted(presence.ONLINE_WORDS))
def test_every_language_builds_a_parser_that_reads_its_own_online_word(language):
    snapshot = presence.PresenceParser(language=language).parse(presence.ONLINE_WORDS[language])
    assert snapshot.kind == presence.ONLINE


def _xpath_lists():
    return {
        name: value
        for name, value in vars(beacon_module).items()
        if name.startswith('_') and name.endswith('_XPATHS')
    }


def test_xpath_candidate_lists_are_well_formed():
    lists = _xpath_lists()
    assert set(lists) >= {'_LOGIN_READY_XPATHS', '_SEARCH_BOX_XPATHS', '_SEARCH_RESULT_XPATHS', '_STATUS_XPATHS'}
    for name, candidates in lists.items():
        assert isinstance(candidates, list) and candidates, f"{name} must be a non-empty list"
        assert all(isinstance(x, str) and x.startswith('//') for x in candidates), f"{name} has a non-XPath entry"
        assert len(set(candidates)) == len(candidates), f"{name} has duplicate candidates"
        for xpath in candidates:
            assert xpath.count('[') == xpath.count(']'), f"{name}: unbalanced brackets in {xpath}"
            assert xpath.count('"') % 2 == 0, f"{name}: unbalanced quotes in {xpath}"


def _beacon(tmp_path, language='en'):
    config = Config('nonexistent.yaml')
    config.config['data_dir'] = str(tmp_path)
    config.config['language'] = language
    beacon = WhatsAppBeacon(config)
    beacon.database = MagicMock()
    return beacon


def test_presence_capture_swallows_dom_read_failures(tmp_path):
    beacon = _beacon(tmp_path)
    with patch.object(WhatsAppBeacon, '_read_status_text', side_effect=RuntimeError('DOM changed')):
        beacon._maybe_capture_presence(user_id=1)
    beacon.database.insert_presence.assert_not_called()


def test_presence_capture_swallows_parser_failures(tmp_path):
    beacon = _beacon(tmp_path)
    with patch.object(WhatsAppBeacon, '_read_status_text', return_value='online'), \
            patch.object(presence.PresenceParser, 'parse', side_effect=ValueError('boom')):
        beacon._maybe_capture_presence(user_id=1)
    beacon.database.insert_presence.assert_not_called()


def _declared_dependencies():
    text = (REPO_ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    block = re.search(r'^dependencies = \[(.*?)^\]', text, re.MULTILINE | re.DOTALL).group(1)
    return {
        re.split(r'[<>=!~\[; ]', name, maxsplit=1)[0].lower().replace('_', '-')
        for name in re.findall(r'"([^"]+)"', block)
    }


# import name -> distribution name, where they differ
_DISTRIBUTION = {'yaml': 'pyyaml'}


def test_third_party_imports_are_declared_dependencies():
    declared = _declared_dependencies()
    undeclared = {}
    for path in sorted(PACKAGE_DIR.glob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            else:
                continue
            for module in modules:
                top = module.split('.')[0]
                if top in sys.stdlib_module_names or top in {'src', 'whatsapp_beacon'}:
                    continue
                if _DISTRIBUTION.get(top, top).lower().replace('_', '-') not in declared:
                    undeclared.setdefault(top, []).append(path.name)
    assert not undeclared, f"imported but not in pyproject dependencies: {undeclared}"


def test_settings_layer_defaults_then_file_then_cli(tmp_path):
    config_file = tmp_path / 'config.yaml'
    config_file.write_text('language: es\nlog_level: DEBUG\n', encoding='utf-8')

    config = Config(config_file=str(config_file))
    assert config.language == 'es' and config.log_level == 'DEBUG'
    assert config.data_dir == 'data'  # untouched default

    config.update_from_args(Namespace(language='de', log_level=None))
    assert config.language == 'de'  # CLI beats the file
    assert config.log_level == 'DEBUG'  # an unset CLI value does not clobber the file

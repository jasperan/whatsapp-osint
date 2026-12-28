import pytest
from unittest.mock import MagicMock, patch
from src.whatsapp_beacon.beacon import WhatsAppBeacon
from src.whatsapp_beacon.config import Config

@pytest.fixture
def mock_driver():
    with patch('src.whatsapp_beacon.beacon.webdriver.Chrome') as mock:
        yield mock

@pytest.fixture
def mock_resolve_chromedriver():
    with patch.object(WhatsAppBeacon, '_resolve_chromedriver_path', return_value="/path/to/driver"):
        yield

@pytest.fixture
def config(tmp_path):
    c = Config("nonexistent.yaml")
    c.config['username'] = "Test User"
    c.config['headless'] = True
    c.config['data_dir'] = str(tmp_path)  # keep every run's files inside the test's tmp dir
    return c


class _FakeResultRow:
    """A chat-list row: WhatsApp sets the contact name on the title attribute."""

    def __init__(self, title, text=''):
        self.title = title
        self.text = text
        self.clicked = False

    def get_attribute(self, name):
        return self.title if name == 'title' else ''

    def click(self):
        self.clicked = True


def test_find_user_chat_rejects_similarly_named_contact(config):
    """Clicking the first generic result row could open the wrong chat.

    Searching 'Maria' must not track 'Mario Rossi'; only an exact name match
    (title attribute or first text line, case-insensitive) may be clicked.
    """
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()

    mario, maria = _FakeResultRow('Mario Rossi'), _FakeResultRow('Maria')
    beacon.driver.find_element.return_value = MagicMock()  # search box found at once
    beacon.driver.find_elements.return_value = [mario, maria]

    with patch('src.whatsapp_beacon.beacon.time.sleep'):
        assert beacon.find_user_chat('Maria') is True
    assert maria.clicked
    assert not mario.clicked


def test_find_user_chat_without_exact_match_does_not_click(config):
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    mario = _FakeResultRow('Mario Rossi')
    beacon.driver.find_element.return_value = MagicMock()
    beacon.driver.find_elements.return_value = [mario]

    with patch('src.whatsapp_beacon.beacon.time.sleep'):
        assert beacon.find_user_chat('Maria') is False
    assert not mario.clicked

def test_beacon_init(config):
    beacon = WhatsAppBeacon(config)
    assert beacon.driver is None
    assert beacon.config.username == "Test User"

def test_setup_driver(config, mock_driver, mock_resolve_chromedriver):
    beacon = WhatsAppBeacon(config)
    beacon.setup_driver()

    mock_driver.assert_called_once()
    # Check if headless options were added
    args, kwargs = mock_driver.call_args
    options = kwargs['options']
    assert '--headless=new' in options.arguments

def test_whatsapp_login_headless(config, mock_driver, mock_resolve_chromedriver):
    beacon = WhatsAppBeacon(config)
    beacon.setup_driver()

    # Mock driver instance
    driver_instance = mock_driver.return_value
    beacon.driver = driver_instance

    # The MagicMock driver finds every login XPath, so login succeeds at once;
    # skip the headless render pause.
    with patch('src.whatsapp_beacon.beacon.time.sleep'):
        beacon.whatsapp_login()

    driver_instance.get.assert_called_with('https://web.whatsapp.com')

class _FakeSubtitle:
    """A header subtitle element: visible text plus optional title attribute."""

    def __init__(self, text, title=''):
        self.text = text
        self.title = title

    def get_attribute(self, name):
        return self.title if name == 'title' else ''


def test_check_online_status_true(config):
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.return_value = _FakeSubtitle('online')

    assert beacon.check_online_status() is True


def test_check_online_status_false(config):
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.return_value = _FakeSubtitle('last seen today at 14:32')

    assert beacon.check_online_status() is False


def test_german_last_seen_text_is_not_online(config):
    """'zuletzt online heute um 14:32' contains the word 'online' but is not online.

    The previous XPath matched any span title containing 'online' anywhere on
    the page, so an offline German contact (or any chat titled 'Online Shop')
    opened false online sessions.
    """
    config.config['language'] = 'de'
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.return_value = _FakeSubtitle('zuletzt online heute um 14:32')

    assert beacon.check_online_status() is False


def test_contact_name_is_not_recorded_as_presence(config):
    """The header fallback can match the name span; it must not become evidence."""
    from src.whatsapp_beacon.beacon import WhatsAppBeacon
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.return_value = _FakeSubtitle('Maria')

    assert beacon._read_status_text('Maria') == ''

def test_resolve_chromedriver_explicit_path(config, tmp_path):
    """Config chrome_driver_path takes priority when the file exists."""
    fake_driver = tmp_path / "chromedriver"
    fake_driver.touch()
    config.config['chrome_driver_path'] = str(fake_driver)
    beacon = WhatsAppBeacon(config)
    assert beacon._resolve_chromedriver_path() == str(fake_driver)

def test_resolve_chromedriver_falls_back_to_system(config):
    """Falls back to system chromedriver on PATH when no config path is set."""
    with patch('src.whatsapp_beacon.beacon.shutil.which', return_value="/usr/bin/chromedriver"):
        beacon = WhatsAppBeacon(config)
        assert beacon._resolve_chromedriver_path() == "/usr/bin/chromedriver"


def test_resolve_chromedriver_defers_to_selenium_manager(config):
    """Uses Selenium Manager when there is no configured or system chromedriver."""
    with patch('src.whatsapp_beacon.beacon.shutil.which', return_value=None):
        beacon = WhatsAppBeacon(config)
        assert beacon._resolve_chromedriver_path() is None


def test_resolve_chrome_binary_explicit_path(config, tmp_path):
    """Config chrome_binary_path takes priority when the file exists."""
    fake_binary = tmp_path / "google-chrome"
    fake_binary.touch()
    fake_binary.chmod(0o755)
    config.config['chrome_binary_path'] = str(fake_binary)
    beacon = WhatsAppBeacon(config)
    assert beacon._resolve_chrome_binary_path() == str(fake_binary)


def test_resolve_chrome_binary_falls_back_to_chromium(config):
    """Falls back to a Chromium binary when Google Chrome is not present."""
    def fake_which(command):
        mapping = {
            'chromium': '/usr/bin/chromium',
        }
        return mapping.get(command)

    with patch('src.whatsapp_beacon.beacon.shutil.which', side_effect=fake_which):
        beacon = WhatsAppBeacon(config)
        assert beacon._resolve_chrome_binary_path() == '/usr/bin/chromium'


def test_setup_driver_uses_resolved_chrome_binary(config, mock_driver, mock_resolve_chromedriver):
    beacon = WhatsAppBeacon(config)

    with patch.object(WhatsAppBeacon, '_resolve_chrome_binary_path', return_value='/usr/bin/chromium'):
        beacon.setup_driver()

    options = mock_driver.call_args.kwargs['options']
    assert options.binary_location == '/usr/bin/chromium'


def _beacon_with_mocked_status(config, status_text):
    """Builds a beacon whose driver reports a fixed status text."""
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    element = MagicMock()
    element.text = status_text
    element.get_attribute.return_value = None
    beacon.driver.find_element.return_value = element
    return beacon


def test_element_text_or_title_prefers_text(config):
    beacon = WhatsAppBeacon(config)
    element = MagicMock()
    element.text = 'last seen today at 14:32'
    element.get_attribute.return_value = 'title text'
    assert beacon._element_text_or_title(element) == 'last seen today at 14:32'


def test_element_text_or_title_falls_back_to_title(config):
    beacon = WhatsAppBeacon(config)
    element = MagicMock()
    element.text = ''
    element.get_attribute.return_value = 'online'
    assert beacon._element_text_or_title(element) == 'online'


def test_read_status_text_uses_cached_xpath(config):
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    element = MagicMock()
    element.text = 'last seen today at 14:32'
    element.get_attribute.return_value = None
    beacon.driver.find_element.return_value = element

    beacon._last_status_xpath = '//header//span'
    assert beacon._read_status_text() == 'last seen today at 14:32'


def test_maybe_capture_presence_persists_on_new_signal(config):
    beacon = _beacon_with_mocked_status(config, 'last seen today at 14:32')
    beacon.database = MagicMock()

    beacon._maybe_capture_presence(user_id=7)

    beacon.database.insert_presence.assert_called_once()
    kwargs = beacon.database.insert_presence.call_args.kwargs
    assert kwargs['user_id'] == 7
    assert kwargs['status_kind'] == 'last_seen'
    assert kwargs['status_text'] == 'last seen today at 14:32'
    assert kwargs['last_seen'] is not None


def test_maybe_capture_presence_throttles_identical_signal(config):
    beacon = _beacon_with_mocked_status(config, 'online')
    beacon.database = MagicMock()

    beacon._maybe_capture_presence(user_id=7)
    beacon._maybe_capture_presence(user_id=7)  # identical text, no time passed

    beacon.database.insert_presence.assert_called_once()


def test_maybe_capture_presence_records_again_after_30s(config):
    beacon = _beacon_with_mocked_status(config, 'online')
    beacon.database = MagicMock()

    beacon._maybe_capture_presence(user_id=7)
    beacon._last_presence_ts -= 31  # simulate 31 elapsed seconds
    beacon._maybe_capture_presence(user_id=7)

    assert beacon.database.insert_presence.call_count == 2


def test_maybe_capture_presence_skips_empty_status(config):
    beacon = _beacon_with_mocked_status(config, '')
    beacon.database = MagicMock()

    beacon._maybe_capture_presence(user_id=7)
    beacon.database.insert_presence.assert_not_called()


def test_run_closes_orphaned_sessions_at_startup(config):
    beacon = WhatsAppBeacon(config)

    def fake_setup_driver(self):
        self.driver = MagicMock()
        self.driver.find_element.return_value.text = ''  # no presence text

    beacon.database = MagicMock()
    beacon.database.get_or_create_user.return_value = 3

    with (
        patch.object(WhatsAppBeacon, 'setup_driver', fake_setup_driver),
        patch.object(WhatsAppBeacon, 'whatsapp_login'),
        patch.object(WhatsAppBeacon, 'find_user_chat', return_value=True),
        patch('src.whatsapp_beacon.beacon.time.sleep'),
        patch.object(WhatsAppBeacon, 'check_online_status', side_effect=[False, KeyboardInterrupt]),
    ):
        beacon.run()

    beacon.database.close_open_sessions.assert_called_once()
    beacon.driver.quit.assert_called_once()


def test_online_status_is_single_source_of_truth(config):
    """ONLINE_STATUS must be the same dict as presence.ONLINE_WORDS.

    The tracker's online-detection XPath and the presence parser share one
    language mapping; if they ever diverge, online XPath probing and parsing
    would disagree about what 'online' means per locale.
    """
    from src.whatsapp_beacon import beacon as beacon_module
    from src.whatsapp_beacon.presence import ONLINE_WORDS

    assert beacon_module.ONLINE_STATUS is ONLINE_WORDS


def test_status_text_from_returns_text_or_empty(config):
    from selenium.common.exceptions import NoSuchElementException

    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    element = MagicMock()
    element.text = 'online'
    element.get_attribute.return_value = None

    beacon.driver.find_element.return_value = element
    assert beacon._status_text_from('//span') == 'online'

    beacon.driver.find_element.side_effect = NoSuchElementException('gone')
    assert beacon._status_text_from('//span') == ''


def test_status_probe_does_not_block_the_polling_loop(config):
    """With no status subtitle on the page, one probe is a single pass, not a wait."""
    from selenium.common.exceptions import NoSuchElementException
    from src.whatsapp_beacon.beacon import _STATUS_XPATHS
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.side_effect = NoSuchElementException("absent")

    with patch('src.whatsapp_beacon.beacon.time.sleep') as sleep:
        assert beacon._read_status_text() == ''

    sleep.assert_not_called()
    assert beacon.driver.find_element.call_count == len(_STATUS_XPATHS)


def test_find_first_present_zero_timeout_checks_once(config):
    beacon = WhatsAppBeacon(config)
    beacon.driver = MagicMock()
    beacon.driver.find_element.return_value = "Element"
    assert beacon._find_first_present(['//a', '//b'], timeout=0) == '//a'

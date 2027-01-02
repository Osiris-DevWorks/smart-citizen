"""An unchanged translation is not a new one (#763).

``download_file_if_changed`` asked with the cached file's modified time alone, which
raw.githubusercontent.com ignores. So every start in a language other than English
downloaded the whole global.ini again, took it for a new translation and generated the
language's enhancements again (the startup check, #579). Now it asks with the ETag and
Last-Modified the host sent with that file, kept beside it in ``DOWNLOAD_STAMP``, and
compares the bytes when the host sends the file anyway.

Those repeats also hid sets that still held an older text, as each start made them
again. So a download that changed the file now empties the set's stamp itself, and a
generation it arrives in does not certify its set.

The hosts are ``tests/web_host.py``'s, the disk and the generator
``tests/test_enhancements_stale_startup.py``'s, and the window is a real one.
"""
import os

import pytest

import src.gui.main_window as main_window
from src.gui.workers import LanguageBaseDownloadWorker, StartupSyncWorker
from src.utils import updater
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window
from tests.test_enhancements_stale_startup import (  # noqa: F401 (disk and generator: fixtures)
    _run_worker, _stamp, _write_set, disk, generator,
)
from tests.web_host import DATED, EARLIER, GITHUB, LATER, NEITHER, WebHost

pytestmark = [pytest.mark.unit, pytest.mark.regression]

URL = "https://example.test/german/global.ini"
OTHER_URL = "https://example.test/another/global.ini"
TEXT, NEW_TEXT = b"greeting=Hallo\n", b"greeting=Servus\n"

every_host = pytest.mark.parametrize("host", [GITHUB, NEITHER, DATED], indirect=True)
# The two that can answer 304.
hosts_that_can_tell = pytest.mark.parametrize("host", [GITHUB, DATED], indirect=True)


@pytest.fixture
def host(request, monkeypatch):
    made = WebHost(getattr(request, "param", GITHUB))
    made.put(URL, TEXT)
    monkeypatch.setattr(updater, "urlopen", made.urlopen)
    return made


class TestTheDownload:
    @pytest.fixture
    def base_ini(self, tmp_path):
        return tmp_path / "lang" / "german" / "base.ini"

    @every_host
    def test_only_a_changed_file_is_a_new_one(self, host, base_ini):
        assert updater.download_file_if_changed(URL, base_ini) is True
        written = base_ini.stat().st_mtime_ns

        assert updater.download_file_if_changed(URL, base_ini) is False
        assert base_ini.stat().st_mtime_ns == written
        assert host.sent[-1] == (len(TEXT) if host.kind == NEITHER else 0)

        host.put(URL, NEW_TEXT, LATER)
        assert updater.download_file_if_changed(URL, base_ini) is True
        assert base_ini.read_bytes() == NEW_TEXT
        assert updater.download_file_if_changed(URL, base_ini) is False

    @hosts_that_can_tell
    def test_another_url_is_never_unchanged(self, host, base_ini):
        """Map Language File, to a file that is older than the cached one."""
        host.put(URL, TEXT, LATER)
        updater.download_file_if_changed(URL, base_ini)
        host.put(OTHER_URL, NEW_TEXT, EARLIER)

        assert updater.download_file_if_changed(OTHER_URL, base_ini) is True
        assert base_ini.read_bytes() == NEW_TEXT

    @hosts_that_can_tell
    @pytest.mark.parametrize("left", [None, TEXT.swapcase()], ids=["deleted", "replaced"])
    def test_a_file_that_is_gone_is_never_unchanged(self, host, base_ini, left):
        """The replaced one has the same size and date, so only its bytes differ."""
        updater.download_file_if_changed(URL, base_ini)
        written = base_ini.stat()
        base_ini.unlink()
        if left is not None:
            base_ini.write_bytes(left)
            os.utime(base_ini, ns=(written.st_atime_ns, written.st_mtime_ns))

        assert updater.download_file_if_changed(URL, base_ini) is True
        assert base_ini.read_bytes() == TEXT

    @pytest.mark.parametrize("stamp", [None, b"\0" * 40, b"[]", b"{}"],
                             ids=["missing", "zeroes", "another-shape", "empty"])
    def test_without_a_usable_stamp_it_is_compared_once(self, host, base_ini, stamp):
        """A file from before 5.0.0 has none, and a crash can leave a broken one."""
        updater.download_file_if_changed(URL, base_ini)
        path = base_ini.parent / updater.DOWNLOAD_STAMP
        path.unlink()
        if stamp is not None:
            path.write_bytes(stamp)

        assert updater.download_file_if_changed(URL, base_ini) is False
        assert updater.download_file_if_changed(URL, base_ini) is False
        assert host.sent == [len(TEXT), len(TEXT), 0]

    def test_a_stamp_that_cannot_be_written_fails_nothing(self, host, base_ini, caplog):
        (base_ini.parent / updater.DOWNLOAD_STAMP).mkdir(parents=True)

        assert updater.download_file_if_changed(URL, base_ini) is True
        assert updater.download_file_if_changed(URL, base_ini) is False
        # An ERROR would open the error box.
        assert {record.levelname for record in caplog.records} <= {"INFO", "WARNING"}

    def test_a_304_nobody_asked_for_is_an_error(self, monkeypatch, base_ini):
        """There is no file, so it must not read as unchanged."""
        def answer(request, timeout=None):
            raise updater.HTTPError(request.full_url, 304, "Not Modified", None, None)

        monkeypatch.setattr(updater, "urlopen", answer)
        with pytest.raises(updater.HTTPError):
            updater.download_file_if_changed(URL, base_ini)

    def test_a_local_file_is_new_only_when_it_changed(self, tmp_path, base_ini):
        """Korean's, which every switch to it copies. Same size and date again."""
        source = tmp_path / "global.ini"
        source.write_bytes(TEXT)
        assert updater.fetch_language_base(str(source), base_ini) is True
        assert updater.fetch_language_base(str(source), base_ini) is False

        written = source.stat()
        source.write_bytes(TEXT.swapcase())
        os.utime(source, ns=(written.st_atime_ns, written.st_mtime_ns))
        assert updater.fetch_language_base(str(source), base_ini) is True
        assert base_ini.read_bytes() == TEXT.swapcase()


def test_the_startup_sync_says_updated_only_after_a_change(disk, host):  # noqa: F811
    """The other caller: a `global` source with a URL of its own."""
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, URL)
    said = []
    for data in (TEXT, TEXT, NEW_TEXT):
        host.put(URL, data)
        worker = StartupSyncWorker()
        worker.source_synced.connect(lambda name, updated: said.append(updated))
        worker.source_error.connect(lambda name, message: said.append(message))
        worker.run()
    assert said == [True, False, True]


class _FetchNow(LanguageBaseDownloadWorker):
    """Fetches as it is started, on the test's own thread."""

    def start(self):
        self.run()


class TestTheEnhancements:
    """German is selected, downloaded, and its enhancements generated from that file."""

    @pytest.fixture
    def german(self, disk, host):  # noqa: F811
        AppSettings.set_language_source_override("german", URL)
        AppSettings.set_selected_language("german")
        _write_set("german")
        base_ini = AppSettings.get_base_ini_path("german")
        updater.download_file_if_changed(URL, base_ini)
        _stamp("german", "current")
        return base_ini

    @pytest.fixture
    def window(self, german, tmp_path, monkeypatch):
        """With what it would generate, and how often it would load, in ``did``."""
        monkeypatch.setattr(main_window, "LanguageBaseDownloadWorker", _FetchNow)
        window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
        window.did = []

        def generate(language, **_how):
            window.did.append(f"generate {language}")
            return True    # it started

        monkeypatch.setattr(window, "_run_enhancements_generation", generate)
        monkeypatch.setattr(window, "_show_loading_progress",
                            lambda *_text: window.did.append("load"))
        yield window
        retire_main_window(window)

    @staticmethod
    def _what_a_start_does(window) -> list:
        window.did.clear()
        window._check_language_translation_at_startup()
        assert pump_until(lambda: not window._asks_after_the_job)
        return list(window.did)

    @pytest.mark.parametrize("host", [GITHUB, NEITHER], indirect=True)
    def test_a_start_generates_only_after_a_new_translation(self, host, window):
        """Every start did, on the hosts of all the bundled translations."""
        assert self._what_a_start_does(window) == []

        host.put(URL, NEW_TEXT)
        assert self._what_a_start_does(window) == ["generate german"]
        _stamp("german", "current")    # as that generation leaves it
        assert self._what_a_start_does(window) == []

    def test_a_switch_generates_only_after_a_new_translation(self, host, window):
        """It loaded the enhancements it had, which held the old text."""
        window._apply_language_base_source("german")
        assert window.did == ["load"]

        host.put(URL, NEW_TEXT)
        window._apply_language_base_source("german")
        assert window.did == ["load", "generate german"]

    def test_a_window_that_closes_during_the_check(self, host, german, window, monkeypatch):
        """It never acts on the new translation, and the next check finds it unchanged."""
        def answer(request, timeout=None):
            window._close_committed = True
            return host.urlopen(request, timeout)

        host.put(URL, NEW_TEXT)
        monkeypatch.setattr(updater, "urlopen", answer)
        assert self._what_a_start_does(window) == []

        assert german.read_bytes() == NEW_TEXT
        assert not window._language_enhancements_fresh("german")

    @pytest.mark.parametrize("new", [True, False])
    def test_a_new_translation_during_a_generation(
        self, host, german, generator, new  # noqa: F811
    ):
        """After a game patch, a start offers to generate while its check is still
        downloading. That generation may have read the old text already."""
        if new:
            host.put(URL, NEW_TEXT)
        generator.during_main = lambda: _FetchNow(URL, german).start()

        assert _run_worker("german") == ([True], [])

        assert AppSettings.enhancements_built_from_current_dataforge("german") is not new

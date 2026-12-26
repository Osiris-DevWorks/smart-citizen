"""download_file_if_changed sends an explicit User-Agent (#300).

Some source hosts (ini.42kit.com, the Chinese base.ini source) reject
urllib's default "Python-urllib/x.y" agent with a 403, so every request
must carry the SmartCitizen UA. Locks the header on both request shapes:
the fresh download and the conditional re-check.
"""
import pytest

from src.utils import updater
from src.utils.version import get_version
from tests.web_host import GITHUB, WebHost

pytestmark = pytest.mark.unit


def test_both_requests_send_the_smartcitizen_user_agent(tmp_path, monkeypatch):
    host = WebHost(GITHUB)
    host.put("https://example.test/global.ini", b"key=value\n")
    monkeypatch.setattr(updater, "urlopen", host.urlopen)
    target = tmp_path / "base.ini"

    assert updater.download_file_if_changed("https://example.test/global.ini", target)
    updater.download_file_if_changed("https://example.test/global.ini", target)

    fresh, recheck = host.requests
    assert fresh.get_header("User-agent") == f"SmartCitizen/{get_version()}"
    assert target.read_bytes() == b"key=value\n"
    assert recheck.get_header("User-agent") == f"SmartCitizen/{get_version()}"
    assert recheck.get_header("If-none-match") is not None

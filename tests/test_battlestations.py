"""The Battlestations account link and its mining loadouts (5.0.0,
``src/utils/battlestations.py``): the PKCE pair, the browser's way back to
127.0.0.1, the token trade, the ship answer and its mining block, and the
token kept out of backups and Smart Sync."""

from __future__ import annotations

import io
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.utils import battlestations as bs  # noqa: E402
from src.utils import mining_break as mb  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.test_mining_break import BASE_INI  # noqa: E402

pytestmark = [pytest.mark.unit]

# Battlestations' answer for a Prospector (PR 523's backend, trimmed).
PROSPECTOR = {
    "vehicle_id": "MISC_Prospector", "name": "Prospector", "source": "loadout",
    "loadout_name": "Mine", "readout": {"v": 2, "vehicle_id": "MISC_Prospector", "mining": {
        "heads": [{"port": "hardpoint_mining_laser#2", "class_name": "Mining_Laser_GRIN_Arbor_S1",
                   "name": "Arbor MH1 Mining Laser", "size": 1, "stock": True,
                   "power": {"min": 117, "max": 2340}, "modifiers": {"resistance": 25},
                   "module_slots": 1, "modules": [None]}]}},
}


@pytest.fixture
def parts(tmp_path):
    path = tmp_path / "base.ini"
    path.write_text(BASE_INI, encoding="utf-8")
    return mb.read_mining_parts(path)


def test_the_challenge_is_rfc_7636s():
    # RFC 7636 appendix B.
    assert bs.challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") \
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_a_new_link_has_a_fresh_verifier_and_state():
    one, two = bs.new_link(), bs.new_link()
    assert one.verifier != two.verifier and one.state != two.state
    assert 43 <= len(one.verifier) <= 128 and 16 <= len(one.state) <= 128
    assert one.challenge == bs.challenge_for(one.verifier)
    url = bs.link_url(5555, one)
    assert url.startswith(bs.WEB_URL + "/app-link?app=smart-citizen&port=5555&")
    assert f"state={one.state}" in url and f"challenge={one.challenge}" in url


def _visit(port, query):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/{query}", timeout=5) as page:
            return page.status
    except urllib.error.HTTPError as error:
        return error.code


def _listen(link):
    listener = bs.LinkListener(link)
    result = {}

    def wait():
        try:
            result["code"] = listener.wait(timeout=10)
        except bs.LinkError as error:
            result["error"] = error.reason

    thread = threading.Thread(target=wait)
    thread.start()
    return listener, thread, result


def test_the_listener_takes_the_code_with_its_state_only():
    link = bs.new_link()
    listener, thread, result = _listen(link)
    assert _visit(listener.port, "callback?code=abc&state=wrong") == 404
    assert _visit(listener.port, f"other?code=abc&state={link.state}") == 404
    assert _visit(listener.port, f"callback?code=abc&state={link.state}") == 200
    thread.join(5)
    assert result == {"code": "abc"}


def test_cancel_on_battlestations_is_denied():
    link = bs.new_link()
    listener, thread, result = _listen(link)
    assert _visit(listener.port, f"callback?error=access_denied&state={link.state}") == 200
    thread.join(5)
    assert result == {"error": "denied"}


def test_the_wait_stops_when_asked():
    listener = bs.LinkListener(bs.new_link())
    stop = threading.Event()
    stop.set()
    with pytest.raises(bs.LinkError) as error:
        listener.wait(timeout=10, stop=stop)
    assert error.value.reason == "cancelled"


class _Answer(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _http_error(code):
    return urllib.error.HTTPError("https://x", code, "no", {}, io.BytesIO(b"{}"))


def test_redeeming_a_code_gives_the_token_and_name(monkeypatch):
    sent = {}

    def urlopen(request, timeout):
        sent["url"], sent["body"] = request.full_url, json.loads(request.data)
        sent["auth"] = request.get_header("Authorization")
        return _Answer(json.dumps({"token": "bsat_abc", "user": {
            "display_name": "Osiris", "discord_username": "osiris"}}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert bs.redeem_code("code1", "verifier1") == ("bsat_abc", "Osiris")
    assert sent == {"url": bs.API_URL + "/auth/app/token", "auth": None,
                    "body": {"code": "code1", "code_verifier": "verifier1"}}


def test_a_refused_code_has_run_out(monkeypatch):
    def urlopen(request, timeout):
        raise _http_error(400)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(bs.LinkError) as error:
        bs.redeem_code("old", "v")
    assert error.value.reason == "expired"


def test_the_ship_answer_sends_the_token_and_reads_401_and_404(monkeypatch):
    sent = {}

    def urlopen(request, timeout):
        sent["url"], sent["auth"] = request.full_url, request.get_header("Authorization")
        return _Answer(json.dumps(PROSPECTOR).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert bs.ship_readout("MISC_Prospector", "bsat_x") == PROSPECTOR
    assert sent == {"url": bs.API_URL + "/sco/ships/MISC_Prospector", "auth": "Bearer bsat_x"}
    for code, outcome in ((401, bs.Unlinked), (404, None)):
        monkeypatch.setattr(urllib.request, "urlopen",
                            lambda request, timeout, code=code: (_ for _ in ()).throw(
                                _http_error(code)))
        if outcome is None:
            assert bs.ship_readout("Nope", "bsat_x") is None
        else:
            with pytest.raises(outcome):
                bs.ship_readout("MISC_Prospector", "bsat_x")


def test_the_mining_block_becomes_the_resolvers_loadout(parts):
    assert bs.mining_loadout(PROSPECTOR, parts) == [
        {"laser": mb.STOCK_S1_ARBOR, "modules": [""]}]


def test_only_a_saved_loadout_with_a_mining_block_counts(parts):
    stock = dict(PROSPECTOR, source="stock")
    old = dict(PROSPECTOR, readout={"v": 1, "vehicle_id": "MISC_Prospector"})
    unknown = json.loads(json.dumps(PROSPECTOR))
    unknown["readout"]["mining"]["heads"][0]["name"] = "Laser from a later patch"
    for answer in (stock, old, unknown, dict(PROSPECTOR, readout=None), None):
        assert bs.mining_loadout(answer, parts) is None


def test_a_crafted_laser_brings_battlestations_bonus_not_its_power(parts):
    answer = json.loads(json.dumps(PROSPECTOR))
    head = answer["readout"]["mining"]["heads"][0]
    head.update(quality=[800, 900], power={"min": 140, "max": 2808},
                stock_power={"min": 117, "max": 2340})
    assert bs.mining_loadout(answer, parts) == [
        {"laser": mb.STOCK_S1_ARBOR, "modules": [""], "crafted": pytest.approx(1.2)}]
    # Not crafted, or no stock power to compare with: no bonus.
    assert bs.crafted_bonus(dict(head, quality=None)) == 1.0
    assert bs.crafted_bonus({k: v for k, v in head.items() if k != "stock_power"}) == 1.0


def test_names_match_without_the_part_words():
    assert bs.name_key("Arbor MH1 Mining Laser") == bs.name_key("Arbor MH1") == "arbormh1"
    assert bs.name_key("Rieger-C3 Mining Module") == bs.name_key("Rieger-C3 Module")


def test_the_token_is_kept_and_forgotten(tmp_profile):
    assert AppSettings.get_battlestations_token() == ""
    AppSettings.set_battlestations_link("bsat_abc", "Osiris")
    assert AppSettings.get_battlestations_token() == "bsat_abc"
    assert AppSettings.get_battlestations_name() == "Osiris"
    AppSettings.set_battlestations_link("")
    assert AppSettings.get_battlestations_token() == ""
    assert AppSettings.get_battlestations_name() == ""


def test_a_stored_value_that_is_no_token_reads_as_none():
    assert bs.unprotect("garbage") == "" and bs.unprotect("dpapi:@@@") == ""
    assert bs.unprotect(bs.protect("bsat_abc")) == "bsat_abc"


def test_the_link_never_leaves_this_pc():
    for key in (AppSettings.BATTLESTATIONS_TOKEN, AppSettings.BATTLESTATIONS_NAME):
        assert key in AppSettings.PROFILE_EXCLUDE_KEYS
        assert AppSettings.is_smart_sync_local_key(key)

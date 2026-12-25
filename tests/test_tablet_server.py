"""#654: the tablet view's web server (src/utils/tablet_server.py), Qt-free.

A real server on a free port of 127.0.0.1, asked as a tablet's browser asks
it: the page's files, the tabs as JSON only when they changed, an action
handed on, and what it refuses (another site's page, a name in place of an
address, a body too big, a public client). A page still open when the server
stops is told so, also when the program is closing.
"""

import http.client
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from src.utils import tablet_server as ts
from src.utils.tablet_server import TabletServer

FILES = {path: f"file {path}".encode() for path in ts.PAGE_FILES}
ROOT = Path(__file__).resolve().parent.parent
# The interpreter itself: a venv's python.exe is a launcher, and killing it
# would leave its child behind.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def served():
    actions = []
    clock = Clock()
    server = TabletServer(FILES, actions.append, clock=clock)
    server.start(0, host="127.0.0.1")
    yield server, actions, clock
    server.stop()


def ask(server, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    sent = {"Host": f"127.0.0.1:{server.port}"}
    sent.update(headers or {})
    connection.request(method, path, body=body, headers=sent)
    answer = connection.getresponse()
    data = answer.read()
    connection.close()
    return answer.status, answer.getheader("Content-Type"), data


def test_it_serves_the_page_files_and_nothing_else(served):
    server, _, _ = served
    for path, data in FILES.items():
        status, kind, body = ask(server, "GET", path)
        assert (status, body) == (200, data)
        assert kind == ts.PAGE_FILES[path]
    assert ask(server, "GET", "/../settings.json")[0] == 404
    assert ask(server, "GET", "/index.html")[0] == 404


def test_the_tabs_come_only_when_something_changed(served):
    server, _, _ = served
    server.set_meta({"tabs": [{"name": "ship"}]})
    server.publish("ship", {"t": "label", "text": "Gladius"})
    status, _, body = ask(server, "GET", "/state?v=0&tabs=ship")
    state = json.loads(body)
    assert status == 200
    assert state["tabs"] == {"ship": {"t": "label", "text": "Gladius"}}
    assert state["meta"] == {"tabs": [{"name": "ship"}]}
    version = state["version"]
    assert ask(server, "GET", f"/state?v={version}&tabs=ship")[0] == 204
    assert not server.publish("ship", {"t": "label", "text": "Gladius"})   # the same
    assert ask(server, "GET", f"/state?v={version}&tabs=ship")[0] == 204
    assert server.publish("ship", {"t": "label", "text": "Arrow"})
    status, _, body = ask(server, "GET", f"/state?v={version}&tabs=ship")
    assert status == 200 and json.loads(body)["tabs"]["ship"]["text"] == "Arrow"


def test_what_is_round_the_tabs_comes_once_and_when_it_changes(served):
    """A page asks for its readings many times a second, and has the rest."""
    server, _, _ = served

    def state(version):
        return json.loads(ask(server, "GET", f"/state?v={version}&tabs=ship")[2])

    server.set_meta({"theme": "scle"})
    server.publish("ship", 1)
    first = state(0)
    assert first["meta"] == {"theme": "scle"}
    server.publish("ship", 2)
    second = state(first["version"])
    assert second["meta"] is None and second["tabs"] == {"ship": 2}
    server.set_meta({"theme": "drake"})
    server.publish("ship", 3)
    third = state(second["version"])
    assert third["meta"] == {"theme": "drake"} and third["tabs"] == {"ship": 3}
    # A page that comes back, or one ahead of this server, gets all of it.
    for version in (0, third["version"] + 5):
        assert state(version)["meta"] == {"theme": "drake"}


def test_only_the_tabs_asked_for_are_sent(served):
    server, _, _ = served
    server.publish("ship", 1)
    server.publish("info", 2)
    _, _, body = ask(server, "GET", "/state?v=0&tabs=info")
    assert json.loads(body)["tabs"] == {"info": 2}


def test_a_tab_is_wanted_and_a_device_watching_for_a_while(served):
    server, _, clock = served
    assert server.wanted_tabs() == set() and server.watching() == 0
    ask(server, "GET", "/state?v=0&tabs=ship,player")
    assert server.wanted_tabs() == {"ship", "player"}
    assert server.watching() == 1
    clock.now += ts.WATCHING_S + 1
    assert server.wanted_tabs() == set() and server.watching() == 0


def test_only_the_tabs_a_device_shows_are_kept(served):
    """One nobody showed for a while, or that a device may no longer have,
    would come back with what was on it then."""
    server, _, _ = served
    for tab in ("ship", "controls"):
        server.publish(tab, tab)
    version = json.loads(ask(server, "GET", "/state?v=0&tabs=ship,controls")[2])["version"]
    server.keep({"ship"})
    body = json.loads(ask(server, "GET", "/state?v=0&tabs=ship,controls")[2])
    assert body["tabs"] == {"ship": "ship"} and body["version"] == version
    assert server.publish("controls", "controls")           # the same, but new to the page
    server.stop()
    server.start(0, host="127.0.0.1")
    assert json.loads(ask(server, "GET", "/state?v=0&tabs=ship,controls")[2])["tabs"] == {}


def test_a_tab_a_device_opens_is_asked_for_at_once():
    """And once: a page that goes on asking for one it cannot have costs
    nothing."""
    opened, clock = [], Clock()
    server = TabletServer(FILES, print, clock=clock, on_opened=lambda: opened.append(clock.now))
    for _ in range(5):
        server.state("tablet", ["ship"], 0)
        clock.now += 0.1
    assert opened == [100.0]
    server.publish("ship", {})
    clock.now += ts.WATCHING_S * 2
    server.state("tablet", ["ship"], 0)                     # there is one of it still
    assert len(opened) == 1
    server.keep(set())
    server.state("tablet", ["ship"], 0)                     # shown just now, so it comes anyway
    assert len(opened) == 1
    clock.now += ts.WATCHING_S
    server.state("tablet", ["ship"], 0)
    assert len(opened) == 2


def test_an_action_is_handed_on(served):
    server, actions, _ = served
    action = {"tab": "crafting", "path": "123", "kind": "text", "value": "agni"}
    status, _, _ = ask(server, "POST", "/action", json.dumps(action),
                       {"Origin": f"http://127.0.0.1:{server.port}",
                        "Content-Type": "application/json"})
    assert status == 204
    assert actions == [action]


@pytest.mark.parametrize("age, taken", [(0.1, True), (ts.LATE_S - 0.1, True), (-5.0, True),
                                        (-10.0 ** 300, True), (None, True),
                                        (ts.LATE_S + 0.1, False), (60.0, False)])
def test_a_press_made_too_long_ago_is_not_taken(served, age, taken):
    """A tablet whose Wi-Fi was gone sends it once that is back, minutes later. It
    says when it was made, by the clock that every answer brings."""
    server, actions, clock = served
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    connection.request("GET", "/state?v=0&tabs=flight")
    answer = connection.getresponse()
    answer.read()
    connection.close()
    now = int(answer.getheader("X-Now"))
    assert now == clock.now * 1000
    action = {"tab": "cockpit", "path": "gear:down", "kind": "press"}
    if age is not None:
        action["at"] = int(now - age * 1000)
    status, _, _ = ask(server, "POST", "/action", json.dumps(action))
    # Not 408: a browser sends one again at that, on each connection it has open.
    assert (status, actions) == ((204, [action]) if taken else (409, []))


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'{"tab": 1, "path": "x", "kind": "y"}',
                                  b'{"tab": "a", "kind": "y"}'])
def test_an_action_that_is_not_one_is_refused(served, body):
    server, actions, _ = served
    assert ask(server, "POST", "/action", body)[0] == 400
    assert actions == []


def test_another_sites_page_cannot_send_a_tap(served):
    server, actions, _ = served
    action = json.dumps({"tab": "a", "path": "b", "kind": "click"})
    status, _, _ = ask(server, "POST", "/action", action, {"Origin": "http://evil.example"})
    assert status == 403
    assert actions == []


def test_a_name_in_place_of_an_address_is_refused(served):
    """A site that points its own name at this PC (DNS rebinding) sends that
    name as the Host: it reads nothing and sends nothing."""
    server, actions, _ = served
    server.publish("ship", 1)
    host = {"Host": f"evil.example:{server.port}"}
    assert ask(server, "GET", "/state?v=0&tabs=ship", headers=host)[0] == 403
    assert ask(server, "GET", "/", headers=host)[0] == 403
    action = json.dumps({"tab": "a", "path": "b", "kind": "click"})
    assert ask(server, "POST", "/action", action,
               {**host, "Origin": f"http://evil.example:{server.port}"})[0] == 403
    assert actions == []
    assert ask(server, "GET", "/", headers={"Host": f"localhost:{server.port}"})[0] == 200


def test_a_body_too_big_is_refused_unread(served):
    server, actions, _ = served
    big = b"x" * (ts.MAX_ACTION_BYTES + 1)
    assert ask(server, "POST", "/action", big)[0] == 413
    assert actions == []


def test_an_action_that_fails_does_not_stop_the_server(served):
    server, _, _ = served

    def boom(_action):
        raise RuntimeError("bad tap")

    server._on_action = boom
    action = json.dumps({"tab": "a", "path": "b", "kind": "click"})
    assert ask(server, "POST", "/action", action)[0] == 204
    assert ask(server, "GET", "/")[0] == 200


@pytest.mark.parametrize("host, local", [
    ("192.168.1.20", True), ("10.0.0.5", True), ("172.16.3.4", True), ("127.0.0.1", True),
    ("169.254.1.1", True), ("::1", True), ("::ffff:192.168.1.20", True), ("fe80::1%eth0", True),
    ("8.8.8.8", False), ("::ffff:8.8.8.8", False), ("not an address", False)])
def test_only_this_networks_devices_count_as_local(host, local):
    assert ts.is_local_client(host) is local


@pytest.mark.parametrize("host, ok", [
    ("192.168.1.20:8765", True), ("127.0.0.1", True), ("localhost:8765", True),
    ("[::1]:8765", True), ("evil.example:8765", False), ("", False), (None, False)])
def test_the_host_must_be_an_address(host, ok):
    assert ts.named_by_address(host) is ok


def test_a_busy_port_moves_on_to_the_next():
    first = TabletServer(FILES, lambda action: None)
    port = first.start(0, host="127.0.0.1")
    second = TabletServer(FILES, lambda action: None)
    try:
        assert second.start(port, host="127.0.0.1", tries=5) > port
    finally:
        second.stop()
        first.stop()


def test_stop_frees_the_port_and_start_twice_is_one_server():
    server = TabletServer(FILES, lambda action: None)
    port = server.start(0, host="127.0.0.1")
    assert server.start(0, host="127.0.0.1") == port
    assert server.address().endswith(f":{port}")
    server.stop()
    assert not server.running and server.address() == ""
    again = TabletServer(FILES, lambda action: None)
    try:
        assert again.start(port, host="127.0.0.1", tries=1) == port
    finally:
        again.stop()


class OpenPage:
    """A page a tablet has open: it asks on the one connection it made."""

    def __init__(self, port):
        self._host = f"127.0.0.1:{port}"
        self._connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self._connection.connect()
        self._connection.auto_open = 0           # a closed one is an error, not a new one

    def ask(self, method="GET", path="/state?v=0&tabs=ship", body=None):
        self._connection.request(method, path, body=body, headers={"Host": self._host})
        answer = self._connection.getresponse()
        return answer.status, answer.getheader("Cache-Control"), answer.read()


def test_an_open_page_hears_that_the_view_stopped_and_when_it_is_back(served):
    """``stop`` closes the port, not the connections already open. Their
    threads went on answering that nothing had changed, so a page that was
    open never knew that the overlay had stopped."""
    server, actions, _ = served
    server.publish("ship", {"n": 1})
    port = server.port
    page = OpenPage(port)
    assert page.ask()[0] == 200
    server.stop()
    for path in ("/state?v=0&tabs=ship", "/", "/img/sco_logos/aegis.png"):
        assert page.ask(path=path) == (503, "no-store", b"")
    tap = json.dumps({"tab": "ship", "path": "1", "kind": "click"})
    assert page.ask("POST", "/action", tap)[0] == 503
    assert actions == [] and server.watching() == 0
    server.start(port, host="127.0.0.1", tries=1)
    assert page.ask()[0] == 200


CLOSING_PROGRAM = """
import sys
from src.utils import tablet_server as ts
ts.GOODBYE_S = 3.0
server = ts.TabletServer(dict.fromkeys(ts.PAGE_FILES, b""), print)
print(server.start(0, host="127.0.0.1"), flush=True)
sys.stdin.readline()
server.stop()
print("stopped", flush=True)
"""


def test_a_closing_program_stays_until_an_open_page_has_heard():
    """Python ends as soon as only daemon threads are left, and the server's
    are. A page's next ask would then get no answer at all."""
    program = subprocess.Popen([PYTHON, "-c", CLOSING_PROGRAM], cwd=ROOT, text=True,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        page = OpenPage(int(program.stdout.readline()))
        assert page.ask()[0] == 204
        program.stdin.write("\n")
        program.stdin.flush()
        assert program.stdout.readline().strip() == "stopped"
        assert page.ask()[0] == 503
        assert program.wait(30) == 0             # and it does end, by itself
    finally:
        program.kill()
        program.communicate()


def test_with_no_page_open_a_closing_program_waits_for_nothing(served):
    server, _, clock = served
    ask(server, "GET", "/state?v=0&tabs=ship")
    clock.now += ts.WATCHING_S + 1               # that page was closed a while ago
    before = set(threading.enumerate())
    server.stop()
    assert set(threading.enumerate()) <= before


def test_many_devices_at_once(served):
    server, _, _ = served
    server.publish("ship", {"n": 1})
    answers = []

    def poll():
        answers.append(ask(server, "GET", "/state?v=0&tabs=ship")[0])

    threads = [threading.Thread(target=poll) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert answers == [200] * 8


def test_pictures_come_from_the_lookup_and_may_be_kept():
    asked = []

    def images(name):
        asked.append(name)
        return (b"PNG", "image/png") if name == "sco_logos/aegis.png" else None

    server = TabletServer(FILES, lambda action: None, images=images)
    server.start(0, host="127.0.0.1")
    try:
        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        connection.request("GET", "/img/sco_logos/aegis.png",
                           headers={"Host": f"127.0.0.1:{server.port}"})
        answer = connection.getresponse()
        assert (answer.status, answer.read()) == (200, b"PNG")
        assert answer.getheader("Content-Type") == "image/png"
        assert answer.getheader("Cache-Control") == f"max-age={ts.IMAGE_MAX_AGE_S}"
        connection.close()
        assert ask(server, "GET", "/img/nothing.png")[0] == 404
        assert asked == ["sco_logos/aegis.png", "nothing.png"]
    finally:
        server.stop()


def test_without_a_lookup_there_are_no_pictures(served):
    server, _, _ = served
    assert ask(server, "GET", "/img/sco_logos/aegis.png")[0] == 404

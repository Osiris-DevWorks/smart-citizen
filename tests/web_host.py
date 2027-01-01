"""A web host for ``src.utils.updater``'s ``urlopen``, which answers as the hosts of
the community translations do (measured 2026-12-26 on each URL in
``languages/sources.json``).

* ``GITHUB`` (raw.githubusercontent.com) sends an ETag and no Last-Modified. It answers
  304 to If-None-Match, and 200 with the whole file to If-Modified-Since.
* ``NEITHER`` (ini.42kit.com, Chinese) sends both, and answers 200 with the whole file
  to either.
* ``DATED`` sends a Last-Modified alone and answers 304 to If-Modified-Since. No bundled
  one does, but Map Language File takes any URL.
"""
import io
from email.message import Message
from email.utils import parsedate_to_datetime
from hashlib import sha256
from urllib.error import HTTPError

GITHUB, NEITHER, DATED = "github", "neither", "dated"

EARLIER, LATER = "Tue, 01 Dec 2026 00:00:00 GMT", "Wed, 02 Dec 2026 00:00:00 GMT"


class WebHost:
    """Serves what ``put`` gives it. ``requests`` has each request it got, and ``sent``
    how many bytes each answer held (0 for a 304)."""

    def __init__(self, kind: str):
        self.kind = kind
        self._files = {}
        self.requests, self.sent = [], []

    def put(self, url: str, data: bytes, modified: str = EARLIER) -> None:
        self._files[url] = data, modified

    def urlopen(self, request, timeout=None):
        self.requests.append(request)
        data, modified = self._files[request.full_url]
        headers = Message()
        if self.kind != DATED:
            headers["ETag"] = f'"{sha256(data).hexdigest()}"'
        if self.kind != GITHUB:
            headers["Last-Modified"] = modified
        asked = {
            GITHUB: request.get_header("If-none-match"),
            DATED: request.get_header("If-modified-since"),
        }.get(self.kind)
        if asked is not None and (
            asked == headers["ETag"] if self.kind == GITHUB
            else parsedate_to_datetime(asked) >= parsedate_to_datetime(modified)
        ):
            self.sent.append(0)
            raise HTTPError(request.full_url, 304, "Not Modified", headers, None)
        self.sent.append(len(data))
        response = io.BytesIO(data)
        response.headers = headers
        return response

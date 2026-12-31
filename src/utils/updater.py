"""Download utilities for fetching source files from remote URLs."""
import hashlib
import json
import logging
import shutil
import socket
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from src.utils.version import get_version

logger = logging.getLogger(__name__)

# Kept beside a file download_file_if_changed fetched: its URL, its SHA-256 and
# the request headers that ask the host whether it still has that same file.
DOWNLOAD_STAMP = ".download_stamp"
# Each of those headers, with the response header its value comes from.
_CONDITIONS = {"If-None-Match": "ETag", "If-Modified-Since": "Last-Modified"}


def download_file(url: str, output_path: str | Path) -> Path:
    """Download a file from a URL and save to disk.

    Args:
        url: URL to download from
        output_path: Path to save the downloaded file

    Returns:
        Path to saved file

    Raises:
        Exception if download fails
    """
    output_path = Path(output_path)

    try:
        logger.info(f"Downloading from {url}")

        with urlopen(url, timeout=60) as response:
            chunks = []
            chunk_size = 65536  # 64KB chunks

            while True:
                try:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    chunks.append(chunk)
                except socket.timeout:
                    logger.warning("Download timeout, retrying...")
                    raise

            file_data = b''.join(chunks)

        # Write to output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(file_data)

        logger.info(f"Downloaded to {output_path} ({len(file_data)} bytes)")
        return output_path

    except Exception as e:
        logger.error(f"Failed to download {url}: {e}")
        raise


def download_file_if_changed(url: str, output_path: str | Path) -> bool:
    """Download a file only if it has changed since the cached version.

    A conditional GET with the ETag and the Last-Modified the host sent with
    that version (DOWNLOAD_STAMP), so an unchanged file costs one short
    answer. raw.githubusercontent.com honors only the ETag. A host that
    honors neither (ini.42kit.com) sends the whole file each time, so a file
    that comes is compared with the cached one.

    Args:
        url: Raw URL to download from
        output_path: Path to save/overwrite the downloaded file

    Returns:
        True if the file was written (new or updated), False if the cached
        one is already current.

    Raises:
        Exception on non-304 HTTP errors, timeouts, or write failures.
    """
    output_path = Path(output_path)
    cached = _cached_bytes(output_path)
    conditions = _conditions_for(url, output_path, cached)
    # Some source hosts (e.g. ini.42kit.com) reject requests carrying
    # urllib's default "Python-urllib/x.y" User-Agent with a 403, even though
    # the same request succeeds with any explicit UA. GitHub raw content
    # doesn't care either way, so this was latent until a non-GitHub source
    # was added.
    headers = {"User-Agent": f"SmartCitizen/{get_version()}", **conditions}

    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=60) as response:
            data = response.read()
            answer = response.headers

        changed = data != cached
        if changed:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(data)
            logger.info(f"Downloaded updated {output_path.name} ({len(data):,} bytes) from {url}")
        else:
            logger.info(f"{output_path.name} is up to date (the same {len(data):,} bytes)")
        _write_download_stamp(url, output_path, data, answer)
        return changed

    except HTTPError as e:
        if e.code == 304 and conditions:
            logger.info(f"{output_path.name} is up to date (304 Not Modified)")
            return False
        logger.warning(f"HTTP {e.code} downloading {url}: {e}")
        raise


def _cached_bytes(path: Path) -> "bytes | None":
    try:
        return path.read_bytes()
    except OSError:
        return None


def _conditions_for(url: str, output_path: Path, cached: "bytes | None") -> dict[str, str]:
    """The headers that ask *url* whether it still has *cached*. None of them
    when *cached* is not known to come from there: there is no stamp, or it is
    for another URL (Map Language File) or another file (one deleted, replaced
    or cut off since)."""
    if cached is None:
        return {}
    try:
        stamp = json.loads((output_path.parent / DOWNLOAD_STAMP).read_text(encoding="utf-8"))
        if stamp["url"] == url and stamp["sha256"] == hashlib.sha256(cached).hexdigest():
            return dict(stamp["conditions"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def _write_download_stamp(url: str, output_path: Path, data: bytes, answer) -> None:
    """Record where *data*, now at *output_path*, came from. A stamp that
    cannot be written only costs the next check a whole download."""
    stamp = {
        "url": url,
        "sha256": hashlib.sha256(data).hexdigest(),
        "conditions": {ask: answer[name] for ask, name in _CONDITIONS.items() if answer.get(name)},
    }
    try:
        (output_path.parent / DOWNLOAD_STAMP).write_text(json.dumps(stamp), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Could not write {DOWNLOAD_STAMP} beside {output_path}: {e}")


def fetch_language_base(source: str, dest_path: str | Path) -> bool:
    """Fetch a language's global.ini to *dest_path* from *source* (#367).

    *source* is either an ``http(s)://`` URL (downloaded via
    :func:`download_file_if_changed`) or a local file path — a language whose
    community source can't be redistributed (e.g. Korean) is mapped to a file
    the user already has on disk, so it's copied instead of fetched.

    Returns True if *dest_path* was written, False if it already held the
    same file: it is present and usable either way. Raises on a failed
    download or a missing/unreadable local source.
    """
    dest_path = Path(dest_path)
    if source.startswith(("http://", "https://")):
        return download_file_if_changed(source, dest_path)
    if Path(source).read_bytes() == _cached_bytes(dest_path):
        return False
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest_path)
    return True

"""Windows' own text reader (Windows.Media.Ocr), for Safe Citizen (5.0.0).

Safe Citizen reads the interdiction warning off the screen
(``src/utils/interdiction_warning.py``). Windows 10 and 11 come with a text
reader for each language the player has installed, so no model ships with
the app. It is reached through the ``winrt`` packages (Python/WinRT), which
only exist on Windows: elsewhere, or when Windows has no reader for any of
the player's languages, ``OcrReader.available`` is False and Safe Citizen
says so on its tab.

Everything runs on the reader's one thread, which joins the Windows runtime's
multi-threaded apartment: a WinRT call waits there, never on the GUI thread.
The reader only sees the pixels it is handed (a capture of the screen, as the
overlay takes); nothing leaves the PC.
"""
from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Optional

logger = logging.getLogger(__name__)

# The language tried when none of the player's languages has a reader.
FALLBACK_LANGUAGE = "en-US"


def _make_engine():
    """The Windows text reader for the player's languages, else English;
    None when there is none (or no Windows runtime)."""
    try:
        from winrt.runtime import ApartmentType, init_apartment
        try:
            init_apartment(ApartmentType.MULTI_THREADED)
        except Exception:   # noqa: BLE001 (already in an apartment)
            pass
        import winrt.windows.foundation  # noqa: F401 (IAsyncOperation.get)
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
    except Exception as e:  # noqa: BLE001 (any failure means no reader)
        logger.info(f"Safe Citizen: Windows' text reader is not available ({e})")
        return None
    try:
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            engine = OcrEngine.try_create_from_language(Language(FALLBACK_LANGUAGE))
    except Exception as e:  # noqa: BLE001
        logger.info(f"Safe Citizen: Windows' text reader did not start ({e})")
        return None
    if engine is None:
        logger.info("Safe Citizen: Windows has no text reader for the player's languages")
    else:
        logger.info(f"Safe Citizen: Windows' text reader reads "
                    f"{engine.recognizer_language.language_tag}")
    return engine


def _recognize(engine, bgra: bytes, width: int, height: int) -> list[str]:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter
    writer = DataWriter()
    writer.write_bytes(bgra)
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height)
    result = engine.recognize_async(bitmap).get()
    return [line.text for line in result.lines]


class OcrReader:
    """The text reader on its own thread. ``read`` hands it a picture and
    gives back a ``Future`` of its lines (``[]`` for none, or when there is
    no reader). Its thread starts on first use; ``shut_down`` ends it."""

    def __init__(self, make_engine=_make_engine, recognize=_recognize):
        self._make_engine, self._recognize = make_engine, recognize
        self._pool: Optional[ThreadPoolExecutor] = None
        self._engine = None
        self._tried = False
        self.available: Optional[bool] = None   # None until it has been tried

    def _start(self) -> None:
        if not self._tried:
            self._tried = True
            self._engine = self._make_engine()
            self.available = self._engine is not None

    def run(self, job, *args) -> Future:
        """Run ``job(*args)`` on the reader's thread (where ``read_now``
        may be called), as a ``Future``."""
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="SafeCitizenOcr")
        return self._pool.submit(job, *args)

    def read(self, bgra: bytes, width: int, height: int) -> Future:
        """``read_now`` on the reader's thread."""
        return self.run(self.read_now, bgra, width, height)

    def read_now(self, bgra: bytes, width: int, height: int) -> list[str]:
        """The lines in *bgra*: ``width`` x ``height`` pixels, four bytes each
        (blue, green, red, alpha), rows top to bottom with no padding. Only
        on the reader's thread."""
        self._start()
        if self._engine is None or width <= 0 or height <= 0:
            return []
        try:
            return self._recognize(self._engine, bgra, width, height)
        except Exception as e:  # noqa: BLE001 (one bad read is not fatal)
            logger.debug(f"Safe Citizen: the text reader failed ({e})")
            return []

    def shut_down(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

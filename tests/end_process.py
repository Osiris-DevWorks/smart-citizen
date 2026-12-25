"""Ends a test's child process at once, whatever its other threads are doing.

``os._exit`` stops those threads where they are, and then Windows has every DLL
tidy up. When a stopped thread held a lock that one of them wants, the process
never ends: about one start of Smart Citizen in 150 did not, and a CI run of
#742 waited 180 seconds for one. ``test_startup_refused_cache`` makes it happen.
"""

import _winapi
import sys


def end_process(code: int = 0) -> None:
    """End this process with *code*, once what it printed is out."""
    sys.stdout.flush()
    sys.stderr.flush()
    _winapi.TerminateProcess(_winapi.GetCurrentProcess(), code)

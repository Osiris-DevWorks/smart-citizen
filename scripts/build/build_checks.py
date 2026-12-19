"""Checks build_exe.py runs before PyInstaller does (#644).

build_exe.py collects some packages whole, by name (--collect-all=<name>),
for code PyInstaller's import graph cannot see. When such a package is not
installed, PyInstaller only warns ("skipping data collection for module
'grpc' as it is not a package") and builds an app that cannot load it: every
4.0.0 preview build was made without grpcio, so the overlay drawer's telemetry
tabs said Reader missing. build_exe.py stops instead.

Kept out of build_exe.py, which starts building as soon as it is run, so the
tests can import it (tests/test_build_requirements.py).
"""
import importlib

COLLECT_ALL = '--collect-all='


def collected_packages(args):
    """The package names *args*, PyInstaller's arguments, collect whole with
    --collect-all=<name>, in order."""
    return [arg[len(COLLECT_ALL):] for arg in args if arg.startswith(COLLECT_ALL)]


def missing_packages(names, import_module=importlib.import_module):
    """``(name, error)`` for each of *names* this Python cannot import.

    Any exception counts, not only ImportError: a package whose native
    module will not load here is no more use to the build than one that is
    not installed."""
    missing = []
    for name in names:
        try:
            import_module(name)
        except Exception as e:
            missing.append((name, e))
    return missing

"""Release-candidate version helpers (src/utils/version.py)."""
from src.utils import version
from src.utils.release_notes import release_notes_path
from src.utils.version import base_version, release_candidate


def test_base_version_strips_rc_suffix():
    assert base_version("4.0.0-rc2") == "4.0.0"
    assert base_version("4.0.0-RC12") == "4.0.0"
    assert base_version(" 4.0.0-rc1\n") == "4.0.0"


def test_base_version_leaves_a_release_alone():
    assert base_version("4.0.0") == "4.0.0"
    assert base_version("4.0.0-beta") == "4.0.0-beta"
    assert base_version("") == ""


def test_release_candidate_number():
    assert release_candidate("4.0.0-rc2") == 2
    assert release_candidate("4.0.0-rc10") == 10
    assert release_candidate("4.0.0") is None
    assert release_candidate("") is None


def test_get_base_version_strips_the_running_builds_suffix(monkeypatch):
    monkeypatch.setattr(version, "get_version", lambda: "4.0.0-rc3")
    assert version.get_base_version() == "4.0.0"


def test_release_candidate_reads_its_releases_notes():
    assert release_notes_path("4.0.0-rc2") == release_notes_path("4.0.0")
    assert release_notes_path("4.0.0").name == "4.0.0-RELEASE-NOTES.md"

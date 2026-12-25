"""user.ini helpers' gaps mutation testing found."""

from pathlib import Path

import pytest

from src.utils.user_ini_manager import (
    _is_dataforge_cache, backup_user_ini, list_user_ini_backups, migrate_user_data_dir,
)

pytestmark = pytest.mark.unit


def test_five_backups_are_kept_by_default(tmp_path):
    user_ini = tmp_path / "LIVE" / "user.ini"
    user_ini.parent.mkdir()
    for n in range(7):
        user_ini.write_text(f"a={n}\n", encoding="utf-8")
        backup_user_ini(user_ini)
    backups = list_user_ini_backups(user_ini)
    assert len(backups) == 5
    kept = sorted(b.read_text(encoding="utf-8") for b in backups)
    assert kept == [f"a={n}\n" for n in range(2, 7)]


@pytest.mark.parametrize("rel, cache", [
    ("cache/dataforge/raw/a.xml", True),
    ("cache/dataforge.extracting-1a2b3c4d/a.xml", True),
    ("cache/globalini.extracting-1a2b3c4d/global.ini", True),
    ("cache/dataforge", False),        # a file of that name, not the tree
    ("cache/base.ini", False),
    ("backups/dataforge/a.xml", False),
])
def test_what_counts_as_the_dataforge_cache(rel, cache):
    assert _is_dataforge_cache(Path(rel)) is cache


def test_a_move_into_the_same_folder_moves_nothing(tmp_path):
    (tmp_path / "LIVE").mkdir()
    (tmp_path / "LIVE" / "user.ini").write_text("a=1\n", encoding="utf-8")
    assert migrate_user_data_dir(tmp_path, tmp_path, move=True) == 0
    assert (tmp_path / "LIVE" / "user.ini").read_text(encoding="utf-8") == "a=1\n"


def test_a_move_from_a_missing_folder_moves_nothing(tmp_path):
    assert migrate_user_data_dir(tmp_path / "gone", tmp_path / "new") == 0
    assert not (tmp_path / "new").exists()


def test_a_move_into_another_folder_moves_the_files(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "LIVE").mkdir(parents=True)
    (old / "LIVE" / "user.ini").write_text("a=1\n", encoding="utf-8")
    assert migrate_user_data_dir(old, new, move=True) == 1
    assert (new / "LIVE" / "user.ini").read_text(encoding="utf-8") == "a=1\n"
    assert not (old / "LIVE" / "user.ini").exists()

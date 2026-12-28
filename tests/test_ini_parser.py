"""INI parsing gaps mutation testing found: user.ini values kept whole,
comment lines skipped, and where a key with no source says it came from."""

import pytest

from src.parser.ini_parser import load_source_files, parse_ini_text, read_user_ini

pytestmark = pytest.mark.unit


def test_user_ini_values_keep_their_spaces(tmp_path):
    """#100: a favourite prefix of a space was lost on every reload."""
    path = tmp_path / "user.ini"
    path.write_text("a= spaced \nb=plain\n", encoding="utf-8")
    assert read_user_ini(path) == {"a": " spaced ", "b": "plain"}


def test_other_files_strip_their_values():
    assert parse_ini_text("a=  x  \n") == {"a": "x"}


@pytest.mark.parametrize("line", [";a=commented", "  ;a=commented", ";"])
def test_a_comment_line_is_no_key(line):
    assert parse_ini_text(f"{line}\nb=kept\n") == {"b": "kept"}


def test_blank_lines_are_skipped():
    assert parse_ini_text("\n   \nb=kept\n") == {"b": "kept"}


def test_a_key_only_the_user_has_came_from_the_user():
    entries = load_source_files({"global": {"base_key": "Base"}}, ["global"],
                                user_overrides={"new_key": "Mine"})
    by_key = {entry.key: entry for entry in entries}
    assert by_key["new_key"].source_file == "user"
    assert by_key["base_key"].source_file == "global"

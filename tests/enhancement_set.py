"""A generated enhancement set on disk, for tests that need nothing to be left
to generate.

A helper module, not a test file. Everything goes where the settings say, so
the caller redirects those first (the ``tmp_profile`` fixture).
"""
from __future__ import annotations

from src.utils.blueprint_meta import MISSION_BLUEPRINT_DESCS_FILE
from src.utils.pak_extractor import (
    DATAFORGE_LIBS_SUBPATH, DATAFORGE_TAGS_FILE, P4K_MTIME_STAMP, P4K_SIZE_STAMP,
    write_dataforge_keep_stamp,
)
from src.utils.settings import AppSettings


def write_generated_set(*, record: bool = True) -> None:
    """A DataForge cache of the Data.p4k there is, if any, and the selected
    language's set, generated from it with the settings as they are saved now.
    Without *record*, as 4.0.0 left it: nothing beside the files says which
    settings those were."""
    forge, p4k = AppSettings.get_dataforge_cache_leaf(), AppSettings.get_p4k_path()
    (forge / DATAFORGE_LIBS_SUBPATH).mkdir(parents=True, exist_ok=True)
    (forge / DATAFORGE_LIBS_SUBPATH / "record.xml").write_text("<x/>", encoding="utf-8")
    (forge / P4K_MTIME_STAMP).write_text("1", encoding="utf-8")
    if p4k.exists():
        (forge / P4K_SIZE_STAMP).write_text(str(p4k.stat().st_size), encoding="utf-8")
    (forge / DATAFORGE_TAGS_FILE).write_text("{}", encoding="utf-8")
    write_dataforge_keep_stamp(forge)
    folder = AppSettings.get_enhancements_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for name in AppSettings.ENHANCEMENTS_FILES.values():
        (folder / name).write_text("; generated\n", encoding="utf-8")
    (folder / MISSION_BLUEPRINT_DESCS_FILE).write_text("{}", encoding="utf-8")
    if record:
        AppSettings.set_generated_with(AppSettings.generation_settings())
    AppSettings.set_tag_config_stamp(AppSettings.get_current_tag_config_fingerprint())
    AppSettings.set_enhancements_stamp(AppSettings.enhancements_stamp_value(
        AppSettings.get_dataforge_build_key(), AppSettings.get_selected_language()))

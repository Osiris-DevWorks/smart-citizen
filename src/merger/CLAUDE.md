# src/merger/CLAUDE.md

Source merge engine. See the root `CLAUDE.md` for project context (incl. the *Merge hierarchy* design decision).

## Files

- `ini_merger.py` — merge engine: `merge_sources_by_hierarchy(sources_dict, hierarchy, user_overrides)`. Sources merge in order; user overrides win. `sync_key_variants` then gives the spellings of one item's key the same text: one the user edited, else the longest among the spellings the first source (base.ini) has, else the longest. A key base.ini lacks is a discovered item with a made-up text, which never replaces a real one. `merge_ini_files(source, overrides, output)` writes the game's file: every line of the source with its overrides filled in, then the overrides for keys the source lacks, sorted, one a line, after a line break of its own where the source ends without one (the German and Turkish community files do). With nothing to add the file ends as the source does. Which keys are in there is the caller's decision (`strip_unwritten_new_keys`, see `src/parser/CLAUDE.md`). `tests/test_ini_merger.py` locks both.

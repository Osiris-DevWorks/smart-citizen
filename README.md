# Smart Citizen

[![Platform: Windows](https://img.shields.io/badge/platform-Windows-0078D6)](https://github.com/Osiris-DevWorks/smart-citizen/releases/latest)
[![Platform: Linux (Wine)](https://img.shields.io/badge/platform-Linux%20(Wine)-E95420)](docs/LINUX.md)
[![Latest version](https://img.shields.io/github/v/release/Osiris-DevWorks/smart-citizen?label=version&color=2EA043)](https://github.com/Osiris-DevWorks/smart-citizen/releases)
[![License](https://img.shields.io/badge/license-all%20rights%20reserved-007EC6)](LICENSE)
[![VirusTotal scan of the latest installer](https://img.shields.io/badge/VirusTotal-scan%20results-394EFF)](https://osiris-devworks.github.io/smart-citizen/virustotal/)

*Smarter Gameplay for Star Citizen*

A Windows desktop app for customizing Star Citizen's localization strings. Layer auto-generated stat and crafting enhancements on top of stock text, edit any in-game string in a sortable filterable table, and apply the result to your game install with a single click and an automatic backup.

> [!NOTE]
> This project was originally inspired by [ExoAE's ScCompLangPack](https://github.com/ExoAE/ScCompLangPack) and the merge concepts from [MrKraken's ASOP terminal enhancements](https://www.youtube.com/@MrKraken). Smart Citizen evolved into a standalone desktop app sourcing its data directly from your installed `Data.p4k`.

## Features

- **Multi-Channel Star Citizen Support**: LIVE / PTU / EPTU / HOTFIX / TECH-PREVIEW each get their own isolated workspace — independent `user.ini`, cache, backups, DataForge extraction, and enhancement INIs. Switch channels from the Config tab without restarting.
- **Verify Install Location**: If you have more than one Star Citizen install, the Config tab's **Verify Install Location** finds them and reads the RSI Launcher's own log to tell you which one the game really starts, so Apply doesn't write to a copy you never launch. **Use this install** repoints Smart Citizen in one click, and **Scan all drives** searches custom folders.
- **Multi-Language Support**: Switch the app and game strings between English, French, Spanish, Brazilian Portuguese, Japanese, Chinese (Simplified), Italian, German, Turkish, Korean, Traditional Chinese, and Russian from the Config tab. Non-English languages layer a community-translated `global.ini` (from [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization), [42Kit](https://ini.42kit.com/), [stdblue/StarCitizenJapaneseResources](https://github.com/stdblue/StarCitizenJapaneseResources), [Thord82/Star_citizen_ES](https://github.com/Thord82/Star_citizen_ES), [rjcncpt/StarCitizen-Deutsch-INI](https://github.com/rjcncpt/StarCitizen-Deutsch-INI), and [Orbit-Startech/StarCitizen-TCTP](https://github.com/Orbit-Startech/StarCitizen-TCTP)) over the English base, with English fallback for anything untranslated. Korean is bring-your-own-file: its community translation can't be redistributed, so *Map Language File* points Smart Citizen at a copy you already have instead of a bundled URL.
- **Simple & Advanced Mode**: A three-button Simple screen (one applies enhancements with your saved settings, one starts or stops the Overlay, the last switches to Advanced), or the full Advanced UI (table, filters, Enhancements, Config) for hand-editing. Pick your default at install; switch anytime in-app.
- **Multi-Source Merge System**: Sources (stock base, language overlay, enhancements, user) merge in a drag-and-drop priority order, with user overrides always applied last so your edits never get overwritten.
- **Sourced from Data.p4k**: All stock localization and DataForge entity data is extracted directly from your installed game — no community mirrors, no version drift, no network required after install.
- **Inline Editing & Live Preview**: Click a ship, an item or a mission to edit its text in the editor beside the list. A preview pane under it renders the selected string with the game's loc-tokens (line breaks, EM3/EM4 emphasis, mission placeholders) translated to styled HTML so you see roughly how it will appear in-game.
- **Persistent Edits**: Your customizations are saved to `user.ini` per channel and automatically re-applied across game updates.
- **Auto-Generated Enhancements**: Stat overlays for ships, ship components, ship weapons, FPS weapons, missions (with `[BP]`/`[BP?]` blueprint reward tags + structured detail blocks), journal entries, commodity crafting cross-references, and medical consumable effects — all togglable per category in the Enhancements tab. Stat blocks can sit above or below the description. Mission XP names the reputation track it feeds, Battaglia scan/mine titles carry `[RS ####]` resource-signature tags, and the Mining Compendium journal lists each ore's base RS.
- **Tag Builder & Mission Titles**: Customize the bracketed name tags on components, missiles, ship weapons, commodities, and armor, and lead hauling mission titles with their route (e.g. `Area18 > Lorville`) — configurable placement, arrow, separator, and location detail, plus optional stock-title shortening, with a live preview.
- **Blueprint Tracker**: A dedicated tab for marking the crafting blueprints you already own. Shuttle items between Available and Owned, narrow the list with search and Mission / Type / Class / Size / Grade filters, and owned items get a blue `[Owned]` tag in mission blueprint lists. Once you own every blueprint a mission lists, its title gets a `[BP Complete]` tag (**BP Completed** under General Tags, on by default; it appears after your next **Generate Enhancements**). **Scan Logs for Owned Blueprints** reads your Star Citizen log files to populate ownership automatically, importing only what's new since the last scan. It always reads LIVE, plus HOTFIX when installed (they share one account progression), and never the PTU, EPTU or TECH-PREVIEW test servers; a **Rescan all logs** checkbox forces a full re-read when something looks off. **Auto-scan logs on startup** (off by default) runs the same scan every time the app starts. **Export / Import Owned Blueprints** moves your owned list between PCs (JSON or CSV; imports only ever add, and scmdb.net exports work too).
- **Smart Citizen Overlay**: Optional windows over the game (borderless windowed). A mining scan decoder reads the scan signature under your radar and shows the deposit behind it (e.g. `3 × Lindinium`), with an alert for minerals or salvage you watch. A drawer, with its own hotkey, searches your blueprints, where minerals are found, and which items a mineral crafts into. It also plans crafting orders, finds where to buy or rent items and ships, and finds trade routes with prices from UEX, and its tabs can be dragged out into windows of their own. It can start with the game, and you can set where on your screen it looks for the scan number. With **Enable game telemetry** on, its Ship, Player and Info tabs show what the game itself reports, and **Tablet view** has tabs for flying, combat, mining and more on a tablet, phone or another PC. It only captures the screen, reads `Game.log` and the game's saved window mode, asks Windows which screen the game is on, which window is in front and whether the mouse pointer shows and, if you set a drawer hotkey, whether its key and the Ctrl, Alt, Shift and Win keys are down. With telemetry on, it also reads the game's own telemetry feed on your PC. Nothing touches the game's memory. It sends the game nothing unless you turn on **Enable game controls**, which lets you use ship, mining, salvage and first person controls through that same feed.
- **Declarative CIG Data-Bug Patches**: A patch system applies fixes to known DataForge bugs at extraction time so the in-game text reads correctly without waiting on CIG.
- **Search & Filter**: Free-text search, category filter (Ships, Ship Items, Missions, Gear, Commodities, Journal, Other), modified/unmodified status, per-column filter rows under every header of the Full Table, and a **Ship/Vehicle Names Only** toggle that narrows the table to the ship name rows favoriting applies to.
- **Ship Favorites**: Star a ship to prepend a configurable prefix (default `*`) so your favorites sort to the top of the in-game ASOP terminal.
- **Flexible Window & Columns**: Resize the window freely — every tab scrolls its own content instead of squeezing or clipping controls. Drag the dividers between String Editor column headers to any width, or double-click a divider to fit that column to its content; your widths and window layout are remembered between launches. **More → Reset Window Proportions** puts everything back to defaults without touching your settings, edits, or localization data.
- **Apply Enhancements**: Writes the merged result to your `global.ini`, takes a timestamped backup first, and validates the output against the stock key set — auto-rolls back on any mismatch.
- **Backup & Restore**: Up to 5 automatic backups per channel, oldest auto-pruned. One-click restore from any of them.
- **Settings Backup**: Export your preferences, tag configurations, and every channel's string overrides to one small zip; import it on a new PC (or a fresh portable unzip) and Smart Citizen restores everything but your folders and window position, asking first about what belongs to one PC (the overlay's telemetry, tablet view and game controls switches, and its detached tabs and layouts), and snapshotting your current files first so the import is reversible.
- **Clear Localization**: Revert your game to vanilla text without losing your saved overrides.
- **Guided Tutorial**: A coach-mark tour walks new users through the workflow on first launch of each version. Replayable any time from the Tutorial button.
- **In-App FAQ**: **More → FAQ** answers the common questions (what files get touched, ban risk, the Windows unrecognized-app warning, undoing changes) without leaving the app.
- **In-App Log Viewer**: Real-time application log with search, warning and error filters, auto-scroll, and Copy and Export buttons for bug reports.
- **Auto-Updater**: Smart Citizen checks GitHub Releases at every launch. When a new version is out, review the release notes in-app and click **Update Now**: the installer downloads, Windows asks for permission, and the app reopens updated. Portable builds link to the release page instead.
- **Themes**: Four built-in themes — SCLE (default deep-navy mobiGlas), Light, Dark, and ODW (Osiris DevWorks signature).

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="assets/screenshots/ss.png" alt="Smart Citizen main window"/><br/><em>Smart Citizen — main window</em></td>
    <td width="50%"><img src="assets/screenshots/asop.png" alt="ASOP terminal with ship favorites"/><br/><em>ASOP terminal — favorites prefixed to top</em></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/item_stats.png" alt="Item and ship stat overlays"/><br/><em>Item &amp; ship stat overlays</em></td>
    <td width="50%"><img src="assets/screenshots/mission_deets.png" alt="Mission details with blueprint reward tags"/><br/><em>Mission details with reward tags</em></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/bps.png" alt="Blueprint reward list"/><br/><em>Blueprint reward list</em></td>
    <td width="50%"><img src="assets/screenshots/blue_prints.png" alt="Blueprint enhancements"/><br/><em>Blueprint enhancements</em></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/journal.png" alt="Journal entries"/><br/><em>Journal entries</em></td>
    <td width="50%"><img src="assets/screenshots/radar.png" alt="Mission contract radar"/><br/><em>Mission contract radar</em></td>
  </tr>
</table>

## Quick Start

### Using the Release
Grab the latest release here: [Smart Citizen Releases](https://github.com/Osiris-DevWorks/smart-citizen/releases)

Download the **`SmartCitizen-{VERSION}-Setup.exe`** installer and run it. The app auto-detects your Star Citizen installation.

> [!IMPORTANT]
> **Windows Smart App Control may block the installer.** Smart Citizen is not yet code-signed, and Windows 11's Smart App Control (SAC) silently blocks unsigned installers — right-click → Properties → Unblock does **not** help with SAC. To install:
>
> 1. Open **Settings → Privacy & security → Windows Security → App & browser control**.
> 2. Click **Smart App Control settings** and set Smart App Control to **Off**.
> 3. Run `SmartCitizen-{VERSION}-Setup.exe` and finish installation.
> 4. After install, you can return to that screen and turn Smart App Control back on if you'd like.
>
> Note: on stock Windows 11, turning SAC off can be a one-way change — Microsoft does not always permit re-enabling without resetting Windows. Weigh that before disabling. A code-signing certificate is the only way to remove this friction permanently; Smart Citizen is a free side project, so signing will only happen if community donations cover the recurring cost.

### On Linux

Smart Citizen runs on Linux through the same Wine prefix as Star Citizen — see **[LINUX.md](docs/LINUX.md)** for the full guide (download the portable build, then point a launch script at the Wine runner your game uses).

> [!IMPORTANT]
> **The Smart Citizen Overlay needs an X11 session, not Wayland.** If you want the overlay on Linux, log out and pick the **X11** (or **Xorg**) session on your login screen. Steps are in [LINUX.md](docs/LINUX.md).

### For Developers

See **[docs/CONTRIBUTOR_GUIDE.md](docs/CONTRIBUTOR_GUIDE.md)** for local setup (prerequisites, clone, install, run).

## Usage

### First Run
1. The app creates `<data folder>\<channel>\` for user data — cache, backups, `user.ini`. The default data folder is `Documents\Smart Citizen`, and it can be changed in the Config tab.
2. Open the Config tab and click **Extract from Data.p4k** to unpack stock localization from your installed game. When extraction finishes, sources merge by hierarchy and the strings load into the table automatically.
3. The guided tutorial auto-runs the first time you launch a new version, walking you through the rest.

### Standard Workflow
1. **Find & Edit**:
   - On the String Editor tab, use the **Search** box to find strings, the **Category** filter to narrow by domain (Ships, Ship Items, Missions, Gear, Commodities, Journal, Other), and the Full Table's per-column filter boxes for fine-grained narrowing.
   - Click a row to edit its text in the editor beside the list. The preview pane shows the rendered result.
2. **Apply Changes**: Click **Apply Enhancements**. Your edits are persisted to `user.ini`, the merged file is written to your game's `global.ini`, and a timestamped backup is created automatically.
3. **Restore** (if needed): Click **Restore Backup** to revert to a previous version.

### After Star Citizen Updates
1. Re-run **Extract from Data.p4k** in the Config tab to pull fresh stock strings from the patched game. The table reloads automatically and your customizations re-apply on top.
2. Click **Apply Enhancements** to push the updated merge into the new build.

## Configuration

All settings are stored in Windows Registry under:
- **Organization**: Osiris DevWorks
- **Application**: Smart Citizen

The Config tab lets you set:
- **Star Citizen install path** (the SC root folder containing `LIVE/`, `PTU/`, etc. — auto-detected at install time)
- **Active channel** (LIVE / PTU / EPTU / HOTFIX / TECH-PREVIEW)
- **Language** (English, French, Spanish, Brazilian Portuguese, Japanese, Chinese, Italian, German, Turkish, Korean, Traditional Chinese, Russian; switches the app UI and the game strings)
- **Smart Citizen data folder** (where `user.ini`, cache, DataForge extraction, enhancement INIs, and backups live)
- **Theme** and **Font size** (Small / Medium / Large; applies after a restart)
- **Data sources**: enable/disable, drag-drop merge priority
- **Import INI**: fold an external `.ini` into your overrides (empty values and values that match the original are skipped)
- **Export / Import CSV** (More menu): save the rows the table shows to a CSV, edit the Custom Value column in a spreadsheet, and bring it back
- **Reset / Restore user.ini**: wipe your edits for the channel (with an auto-backup), or roll them back to an earlier rotating snapshot
- **Clear Shader Cache** (Star Citizen Tools): clean a build's shader cache in `%LOCALAPPDATA%\Star Citizen` (graphics settings kept), or remove the whole build folder

The Enhancements tab lets you toggle each enhancement category (ship stats, weapon stats, mission tags, etc.), configure the ship favorite prefix, customize the **Tag Builder** for components, missiles, ship weapons, commodities, and armor (plus **Mission Titles** route tags), and adjust **Mission Labels** (section headers, XP label, emphasis tag).

### Data Storage

All per-user data lives under `<data folder>\<channel>\`, where `<data folder>` defaults to `Documents\Smart Citizen` and `<channel>` is one of `LIVE`, `PTU`, `EPTU`, `HOTFIX`, `TECH-PREVIEW`:

- **Your edits**: `user.ini`
- **Cached sources & extracted DataForge**: `cache\` (`base.ini`, `cache\dataforge\`, and the generated `*_enhancements.ini` files)
- **Backups**: `backups\` (max 5, oldest auto-deleted)

Each channel is fully isolated — you can run a different customization set on PTU than on LIVE without one bleeding into the other.

## Building & Release

### Development Run
```bash
python src/main.py
```

### Create Executable
```bash
python scripts/build/build_exe.py
```
This creates a PyInstaller onedir at `dist/SmartCitizen-v{VERSION}\` containing `SmartCitizen-v{VERSION}.exe`. VERSION comes from `VERSION.TXT`.

### Create Installer (Windows)
Requires [Inno Setup 6.6 or newer](https://jrsoftware.org/isdl.php) (`installer.iss` stops with an error on older versions):
```bash
powershell -NoProfile -Command "& 'C:\Users\<you>\AppData\Local\Programs\Inno Setup 6\ISCC.exe' installer.iss"
```

Outputs:
- `dist/SmartCitizen-v{VERSION}\` — Standalone executable (onedir, distributed via the installer)
- `dist/SmartCitizen-{VERSION}-Setup.exe` — Installer (this is what users download)

The installer preserves user data — `user.ini` and `backups/` survive both upgrades and uninstalls; only the regeneratable cache is removed on uninstall. The one exception is the uninstall dialog's **Also delete all saved settings** box (off by default). It also removes the Smart Citizen registry settings (including the old `SC Localization Editor` ones), the old `Documents\SC Localization Editor` folder, and what Smart Citizen created in its data and cache folders, the default ones too if you moved them: the channel folders, its own crash and exported logs, the old root-level `cache` folder (only when it holds Smart Citizen's own cache: a `base.ini`, a `dataforge` folder or a channel's `cache` folder, so another program's `cache` folder in the same place stays) and `user.ini` / `overrides.ini` / `base.ini`. It never touches anything else in those folders. It does not clean a folder that is or contains the Star Citizen install, a whole drive, Documents or your user profile folder, though folders named for Smart Citizen inside one, such as `Documents\Smart Citizen`, may still be cleaned. The cache cleaning that runs on every install, upgrade and normal uninstall refuses the same folders (it logs why and does nothing there) and clears the old root-level `cache` folder only when it holds Smart Citizen's own cache. The uninstaller lists any folder it skipped or could not clear. An old cache in a folder other than the default (kept when you moved the cache in the Config tab, or left behind when you changed the cache folder in the installer) is not tracked, so delete that one yourself.

Setup removes only Smart Citizen's own files from the install folder. Before an install or upgrade it empties the folder only when nothing but Smart Citizen is in it. Anywhere else it deletes only Smart Citizen's program file (the names its releases used) and its `_internal` folder, which it cannot tell apart from another program's `_internal` in the same folder. If you choose a folder that already holds other files, Smart Citizen is installed in a `Smart Citizen` folder inside it, unless that is where your previous Smart Citizen install is. If that longer path would pass the 240 characters Setup allows, Setup tells you so and asks you to choose a shorter folder or an empty one. A silent install (`/SILENT` or `/VERYSILENT`) cannot ask, so it stops without installing, and its log says why.

## Project Structure

```
src/
├── main.py                       # Application entry point
├── gui/                          # PyQt6 widgets and dialogs
├── models/                       # StringEntry dataclass, category extraction
├── parser/                       # INI parsing + source loading
├── merger/                       # Source merge engine
└── utils/                        # Settings, paths, P4K extraction, patcher,
                                  # version, updater, app_updater, progress sink

scripts/
├── generate_enhancements_ini.py  # DataForge XML → enhancement INI files
├── extract_components.py         # base.ini delta extraction
├── gen_commodity_crafting.py     # Commodity crafting cross-reference INI
├── diff_*.py                     # Diagnostic / research tools
└── build/                        # PyInstaller build script + helpers

patches/                          # Declarative DataForge patches (JSON)
tests/                            # pytest suite
assets/                           # Bundled resources (unp4k, fonts, icon, tutorial)
```

For a deeper guide to architecture and conventions, see `CLAUDE.md` at the repo root.

## Game Installation Path

After applying localization, the relevant path inside your Star Citizen install looks like:
```
StarCitizen/
└── LIVE/                    (or PTU/, EPTU/, HOTFIX/, TECH-PREVIEW/)
    ├── user.cfg
    └── data/
        └── Localization/
            └── english/     (or the selected language's folder,
                └── global.ini   e.g. french_(france)/)
```

## Legal

> [!IMPORTANT]
> **Made by the Community** — This is an unofficial Star Citizen fan project, not affiliated with the Cloud Imperium group of companies. All content in this repository not authored by its host or users is the property of its respective owners.

- The ability to customize your localization using extracted `global.ini` files is **authorized by CIG** to support community translations until officially integrated.
  - *[Star Citizen: Community Localization Update](https://robertsspaceindustries.com/spectrum/community/SC/forum/1/thread/star-citizen-community-localization-update) 2023-10-11*
- Use at your own discretion as a third-party contribution.
- [RSI Terms of Service](https://robertsspaceindustries.com/en/tos)
- [Translation & Fan Localization Statement](https://support.robertsspaceindustries.com/hc/en-us/articles/360006895793-Star-Citizen-Fankit-and-Fandom-FAQ#h_01JNKSPM7MRSB1WNBW6FGD2H98)

## Contributors

Thanks to those who've contributed code to Smart Citizen:

- [**Stealrull**](https://github.com/Stealrull)
- [**Ishikudeska**](https://github.com/Ishikudeska)
- **jonigirl**
- [**Coerwyn**](https://github.com/Coerwyn)
- **Den McConan** aka [h0use](https://github.com/h0useRus)
- [**scubamount**](https://github.com/scubamount)
- **hkstrongside**
- [**odw-okano**](https://github.com/odw-okano)
- [**RWolfyo**](https://github.com/RWolfyo)
- [**CircuitGuy**](https://github.com/CircuitGuy)

## Acknowledgments

- **Boogie Man, Perseuscz, Flat Earth, Lord Valium, Zero, Apolleon Phoibos, Epiq, XaileiShiv, Mindbulletz** — testers who helped shape Smart Citizen with their feedback
- **Akwa** — French interface translation
- **Nxzzin** — Brazilian Portuguese interface translation
- [**Thord82**](https://github.com/Thord82) — Spanish interface translation, plus the [Spanish `global.ini` source](https://github.com/Thord82/Star_citizen_ES) that powers the Spanish game strings
- [**stdblue/StarCitizenJapaneseResources**](https://github.com/stdblue/StarCitizenJapaneseResources) — the Japanese `global.ini` source that powers the Japanese game strings; the Japanese interface translation is AI-generated pending a human reviewer
- [**42Kit**](https://ini.42kit.com/) — the [Chinese `global.ini` source](https://ini.42kit.com/full/global.ini) that powers the Chinese game strings; the Chinese interface translation is AI-generated pending a human reviewer
- The Italian interface translation is AI-generated pending a human reviewer; the Italian `global.ini` source is the same [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) repo credited below
- The Turkish interface translation is AI-generated pending a human reviewer; the Turkish `global.ini` source is the same [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) repo credited below
- [**rjcncpt**](https://github.com/rjcncpt) — the [German `global.ini` source](https://github.com/rjcncpt/StarCitizen-Deutsch-INI) that powers the German game strings; the German interface translation is AI-generated pending a human reviewer
- **스타 시티즌 유저 한국어 프로젝트** (the Shatagon, MGM Star Fleet, and Falco Rescue guilds at [sc.galaxyhub.kr](https://sc.galaxyhub.kr)) — the community team behind the Korean localization; their file isn't bundled (their license doesn't allow redistribution), so Korean is bring-your-own-file via *Map Language File*. The Korean interface translation is AI-generated pending a human reviewer
- [**Orbit-Startech/StarCitizen-TCTP**](https://github.com/Orbit-Startech/StarCitizen-TCTP) — the Traditional Chinese `global.ini` source that powers the Traditional Chinese game strings; the Traditional Chinese interface translation is machine-converted from Smart Citizen's own Simplified Chinese AI translation, pending a human reviewer
- [**n1ghter/StarCitizenRu**](https://github.com/n1ghter/StarCitizenRu) — the Russian `global.ini` source that powers the Russian game strings; the Russian interface translation is AI-generated pending a human reviewer
- [**Osiris-DevWorks/odw-fast-unp4k**](https://github.com/Osiris-DevWorks/odw-fast-unp4k) — Bundled `unp4k.exe` / `unforge.exe` used to unpack `Data.p4k` and convert DataForge to XML; our parallelized fork of the original [dolkensp/unp4k](https://github.com/dolkensp/unp4k)
- [**Dymerz/StarCitizen-Localization**](https://github.com/Dymerz/StarCitizen-Localization) — Community-maintained `global.ini` translations that power the non-English language options
- [**ExoAE**](https://github.com/ExoAE/ScCompLangPack) — Original ScCompLangPack concept and merge logic that inspired Smart Citizen's foundation
- [**MrKraken**](https://github.com/MrKraken/StarStrings) — ASOP terminal enhancements, workflow improvements, and mission contract localization work
- The **Star Citizen community** — for endless feedback, testing, and ideas

### Supporters

Thanks to those who've supported the project financially — your contributions help keep Smart Citizen free for everyone:

- **Dimwit the Wise**

## License

Copyright © 2026 Osiris DevWorks, LLC. **All rights reserved.** The source code is public so you can see how Smart Citizen works, but you may not copy, change, share or sell it, or build other software from it, without written permission. See [LICENSE](LICENSE) for the full terms and [NOTICE](NOTICE) for bundled third-party software (`unp4k` / `unforge`) and the Star Citizen / CIG trademark notice.

Versions up to and including 4.1.0 were released under the Apache License, Version 2.0, and keep that licence.

## Support & Community

### Feedback, Bugs & Feature Voting
All bug reports, feature requests, and prioritization happen in the dedicated `#smart-citizen` channel on the Osiris DevWorks Discord. Reactions and polls drive what lands next.

- **[Discord Server Invite](https://discord.gg/BNzRegKZ7k)** — join the server first, then jump into the [Smart Citizen feedback channel](https://discord.com/channels/1438175448420057323/1472394204347895890).
- When reporting a bug, attach the log (Log tab → **Copy Log** or **Export**) and mention the SC version you're on.

### Video Guides

- **[Star Citizen Hides Important Mission Info – This Tool Shows It In-Game & More!](https://www.youtube.com/watch?v=Xo1t404gsgs)** by **Karolinger** — a community overview of Smart Citizen's features.

### Support the Project

Smart Citizen is a free, open-source project. If you find it useful and want to support development:

- [PayPal Donation](https://www.paypal.com/ncp/payment/YAWXHMGZH8T76)

---

**Fly safe, Citizen!** o7

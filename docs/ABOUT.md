# Smart Citizen

*Smarter Gameplay for Star Citizen*

## About This Project

**Smart Citizen** is a powerful, user-friendly tool for Star Citizen players to customize their game's localization strings. Load, edit, and apply localization changes with full persistence, automatic backups, and seamless support for game updates.

Developed by **Osiris DevWorks**, a one-man development studio dedicated to creating valuable tools for the gaming community.

## The Osiris DevWorks Promise

All Osiris DevWorks tools will be either **completely free** or have a **free tier**. We believe in creating value for gamers without paywalls or mandatory subscriptions.

## ODW Team

- **Osiris_x**
- **Tichro**

## Contributors

Thanks to those who've contributed code to Smart Citizen:

- **Stealrull**
- **Ishikudeska**
- **jonigirl**
- **Coerwyn**
- **Den McConan** aka h0use
- **scubamount**
- **hkstrongside**
- **odw-okano**
- **RWolfyo**
- **CircuitGuy**

## Translators

Thanks to those who've translated Smart Citizen's interface:

- **Akwa** (Français)
- **Nxzzin** (Português brasileiro)
- **Thord82** (Español)

## Acknowledgements

Thanks to the testers who helped shape Smart Citizen with their feedback:

- **Boogie Man**
- **Perseuscz**
- **Flat Earth**
- **Lord Valium**
- **Zero**
- **Apolleon Phoibos**
- **Epiq**
- **XaileiShiv**
- **Mindbulletz**

### Supporters

Thanks to those who've supported the project financially — your contributions help keep Smart Citizen free for everyone:

- **Dimwit the Wise**

Smart Citizen also bundles upstream tooling from:

- [**Osiris-DevWorks/odw-fast-unp4k**](https://github.com/Osiris-DevWorks/odw-fast-unp4k) — `unp4k.exe` and `unforge.exe`, used to unpack `Data.p4k` and convert DataForge to XML. This is our fork of the original [**dolkensp/unp4k**](https://github.com/dolkensp/unp4k) with parallel extraction and other performance improvements.

The overlay's ship pictures come from:

- [**Starjump Fleetviewer**](https://hangar.link/fleet/canvas) — the ship renders the overlay's Ship tab draws inside its shield display, shared with us by the Starjump team.

The non-English game strings are community translations:

- [**Dymerz/StarCitizen-Localization**](https://github.com/Dymerz/StarCitizen-Localization) — the community-maintained `global.ini` translations that power the French, Brazilian Portuguese, Italian, and Turkish language options. Their translators do the real work here; we just deliver it.
- [**Thord82/Star_citizen_ES**](https://github.com/Thord82/Star_citizen_ES): the community-maintained `global.ini` translation that powers the Spanish language option.
- [**stdblue/StarCitizenJapaneseResources**](https://github.com/stdblue/StarCitizenJapaneseResources) — the community-maintained `global.ini` translation that powers the Japanese language option.
- [**42Kit**](https://ini.42kit.com/) — the community-maintained `global.ini` translation that powers the Chinese (Simplified) language option.
- [**rjcncpt/StarCitizen-Deutsch-INI**](https://github.com/rjcncpt/StarCitizen-Deutsch-INI) — the community-maintained `global.ini` translation that powers the German language option.
- **[스타 시티즌 유저 한국어 프로젝트](https://sc.galaxyhub.kr)** (the Shatagon, MGM Star Fleet, and Falco Rescue guilds) — the community team behind the Korean localization. Their file isn't bundled with Smart Citizen (their license doesn't allow redistribution); Korean is a bring-your-own-file language, mapped via *Map Language File* to a local copy you get directly from them.
- [**Orbit-Startech/StarCitizen-TCTP**](https://github.com/Orbit-Startech/StarCitizen-TCTP) — the community-maintained `global.ini` translation that powers the Traditional Chinese language option. Last updated May 2024, so it covers roughly two-thirds of current in-game strings; the rest fall back to English.
- [**n1ghter/StarCitizenRu**](https://github.com/n1ghter/StarCitizenRu) — the community-maintained `global.ini` translation that powers the Russian language option.

## Key Features

### 🎯 Core Features
- **Load & Edit**: Load `global.ini` from your Star Citizen installation and customize strings in an intuitive table view
- **Multi-Channel Support**: LIVE / PTU / EPTU / HOTFIX / TECH-PREVIEW each get their own isolated `user.ini`, cache, backups, and DataForge extraction — switch channels from the Config tab without restarting
- **Verify Install Location**: Finds every Star Citizen install on your PC and reads the RSI Launcher's log to tell you which one the game really starts, so Apply never writes to a copy you don't launch
- **Multi-Language Support**: Switch the app and game strings between English, French, Spanish, Brazilian Portuguese, Japanese, Chinese (Simplified), Italian, German, Turkish, Korean (bring your own file), Traditional Chinese, and Russian from the Config tab. Non-English languages layer a community-translated `global.ini` over the English base, with English fallback for anything untranslated. More languages will be exposed as community translations land (see `languages/TRANSLATIONS.md`)
- **Mission Contracts**: Edit mission contract and briefing text from the dedicated Missions category
- **Smart Filtering**: Search strings, filter by category (Ships, Ship Items, Missions, Gear, Commodities, Journal, Other), or modification status
- **Per-Column Filters**: In the Full Table, type directly into filter boxes below each column header for fine-grained searching
- **Live Preview Pane**: A side preview renders the selected row's text with the game's loc-tokens (line breaks, EM3/EM4 emphasis, mission placeholders) translated to styled HTML so you see roughly how the string will read in-game
- **Editor Side-Panel**: Drag-resizable canvas beside the list, with Pop Out for a window of its own, for editing long values (journal entries, mission briefings, ship descriptions) with Underline/Highlight buttons and live cross-pane sync
- **Safe Application**: Apply writes to `global.ini` with an automatic timestamped backup first, validates the output against the stock key set, and auto-rolls back on any mismatch
- **Restore Backups**: Keep up to 5 backup versions per channel — revert changes anytime with one click
- **Clear Localization**: Revert your game to vanilla text without losing your saved overrides
- **Import INI**: Import an existing INI file and resolve conflicts key-by-key with the built-in conflict dialog
- **Clear Shader Cache**: Clean a Star Citizen build's shader cache (graphics settings kept) or remove the whole build folder from the Config tab; the game rebuilds the cache on the next launch
- **Simple & Advanced Mode**: Open to a three-button Simple screen (one applies enhancements with your saved settings, one starts or stops the Overlay, the last switches to Advanced), or use the full Advanced UI (table, filters, Enhancements, Config) whenever you want to hand-edit. Pick your default at install and flip between them in-app
- **In-App FAQ**: The questions we hear most, answered right in the app under **More → FAQ** — what files get touched, ban risk, the Windows unrecognized-app warning, and how to undo changes
- **Flexible Window & Columns**: Resize the window to any size — each tab scrolls its own content rather than squeezing or clipping controls. String Editor columns are drag-resizable (double-click a divider to fit its content) and your widths and window layout persist between launches, with **More → Reset Window Proportions** to restore the defaults
- **Guided Tutorial**: A coach-mark tour walks new users through the workflow on first launch of each version — replayable any time from the Tutorial button

### 🔄 Data Sourcing & Persistence
- **Sourced from Data.p4k**: All stock localization and DataForge entity data is unpacked directly from your installed `Data.p4k` — no downloads, no community mirrors, always in sync with your actual game version
- **Persistent Edits**: Your customizations are automatically saved and reloaded in every session
- **Seamless Migration**: When Star Citizen updates, re-extract from the patched `Data.p4k` — your saved edits re-apply to the new base strings automatically
- **Clean UI**: High-performance table view with filters, in-line editing, keyboard shortcuts, and a modern interface

### 📊 Enhancements
- **Ship Stats**: SCM speed, hydrogen/quantum fuel, cargo capacity, full weapon loadouts, and armor multipliers (physical / energy / distortion / thermal) appended to ship descriptions
- **Component Stats**: Shield HP, power draw, cooling rate, regen, and similar stats for shields, coolers, power plants, quantum drives, and radars — with `[MIL-S2-A]`-style name tags by default (fully customizable in the Tag Builder)
- **Weapon Stats**: DPS, fire rate, range, and damage on ship guns and turrets from S1 through capital. Ship weapons get a `[E-S2]`-style damage+size tag, missiles `[IR-S1] Arrester III`, and bombs `[S5] 500SCB Cluster`
- **Mission Annotations**: `[BP]` / `[BP?]` blueprint reward tags on titles, plus structured *MISSION DETAILS*, *POTENTIAL BLUEPRINTS*, and *ITEM REWARDS* blocks in descriptions. Reputation tier lines show actual rank names (Rookie, Jr. Contractor, etc.) instead of generic numbering. Mission XP names the reputation track it feeds, and Battaglia scan/mine titles carry `[RS ####]` resource-signature tags, joined by a MISSION DETAILS "Resource Signatures" breakdown per targeted ore and an ore-name annotation shown everywhere the game displays that name, including the mission tracker (two independent toggles, both on by default). MISSION DETAILS also names the ships each hostile and friendly wave can bring, read from the game data (a big pool shows as its type, and **Ships per type** sets how many of each type's ships are named), and a Cooldown line says how long until you can take the mission again
- **Journal Cross-References**: Mining Compendium entries get crafting cross-references and each ore's base resource signature; commodities used in crafting get a customizable `[CF]` name tag and a list of every blueprint that calls for them
- **Medical Consumable Effects**: The base CureLife pens (MedPen, OxyPen, AdrenaPen, and friends) get a plain-language effect line, so the description says what the pen does instead of just its lore
- **Ship Favorites**: Star a ship to prepend a configurable prefix (default `*`) so favorites sort to the top of the in-game ASOP terminal
- **Tag Builder**: Customize the bracketed tags on components, missiles, ship weapons, commodities, and armor — reorder elements, change abbreviation length (M / MIL / Military), pick separators and brackets, or place the tag after the name instead of before. Components have an optional Type element (Shield, Cooler, etc.); commodities have a Used To Craft element showing what their crafting materials feed into; armor has an optional Weight element that marks each piece Light, Medium, Heavy, Super Heavy, Utility or Clothing
- **Mission Titles**: Lead hauling titles with their route (e.g. `Area18 > Lorville`) — configurable placement, arrow, separator, and location detail, plus optional stock-title shortening, with a live preview
- **Stats Above or Below**: Choose whether a stat block sits at the top or the bottom of the description
- **Blueprint Tracker**: A dedicated tab for marking the crafting blueprints you already own. Shuttle items between Available and Owned, filter by Mission / Type / Class / Size / Grade, and owned items get a blue `[Owned]` tag in mission blueprint lists. Once you own every blueprint a mission lists, its title gets a `[BP Complete]` tag (**BP Completed** under General Tags, on by default; it appears after your next **Generate Enhancements**). **Scan Logs for Owned Blueprints** populates ownership automatically from your Star Citizen log files, importing only what's new since the last scan (or automatically on startup, when **Auto-scan logs on startup** is on), and **Export / Import Owned Blueprints** moves the owned list between PCs (JSON or CSV; imports only ever add, and scmdb.net exports work too)
- **Smart Citizen Overlay**: Optional windows over the game (borderless windowed). A mining scan decoder shows the deposit behind a signature (`3 × Lindinium`) and can glow, flash or chime for minerals or salvage you watch; a drawer, with its own hotkey, searches your blueprints, where minerals are found, and what they craft; and blueprints you earn are marked owned from `Game.log` while it runs. The drawer also plans crafting orders, finds where to buy or rent items and ships, and finds trade routes with prices from UEX, and its tabs can be dragged out into windows of their own. It can start with the game, and you can set where on your screen it looks for the scan number. With **Enable game telemetry** on, its Ship, Player and Info tabs show what the game itself reports, its Earnings tab shows what you earn and spend while you play, and **Tablet view** has tabs for flying, combat, mining and more on a tablet, phone or another PC. Screen pixels, `Game.log`, the game's saved window mode, which screen the game is on, which window is in front, whether the pointer shows and an optional hotkey, plus the game's own telemetry feed on your PC when you turn it on, only: no injection or memory reads, and nothing sent to the game unless you turn on **Enable game controls**
- **Mission Labels**: Rename the section headers (MISSION DETAILS, POTENTIAL BLUEPRINTS, etc.), the XP label, and the emphasis tag used for headers
- **Declarative CIG Data-Bug Patches**: A patch system applies fixes to known DataForge bugs at extraction time so in-game text reads correctly without waiting on CIG
- **Selective Categories**: Enable or disable each enhancement category independently from the Enhancements tab

### 🎨 Themes
- **Default**: Deep-navy cyber theme inspired by Star Citizen's mobiGlas UI
- **Light / Dark**: Classic UI themes
- **ODW**: Osiris DevWorks signature theme — navy charcoal with antique gold

### 🛡️ Data Management
- **Automatic Backups**: Timestamped backups created before applying changes to your game (up to 5 per channel)
- **Registry Persistence**: All paths and preferences saved securely in Windows Registry
- **Configurable Data Storage**: Your custom edits are stored under `<data folder>\<channel>\` (default `Documents\Smart Citizen`, one isolated subtree per Star Citizen channel) for safe persistence across sessions
- **Settings Backup**: Export your whole setup (preferences, tag configurations, and every channel's string overrides) to one small zip, then import it on a new PC or after a fresh portable unzip. Imports snapshot your current files first, so they're reversible
- **In-App Log Viewer**: Real-time application log with search, warning and error filters, auto-scroll, and Copy and Export buttons for bug reports
- **Auto-Updater**: Smart Citizen checks GitHub Releases at launch and shows the release notes in-app; one click (plus a Windows permission prompt) downloads the update, installs it, and reopens the app

## Quick Start

1. **First Launch**: App auto-detects your Star Citizen installation (editable in the **Config** tab)
2. **Extract**: Click **Extract from Data.p4k** in the Config tab to unpack stock localization from your installed game — the strings load into the table automatically when extraction finishes
3. **Edit Strings**: Use the search and filter tools, then click a row to customize its text in the editor beside it
4. **Apply**: Click **Apply Enhancements** — your changes are saved and applied with an automatic backup
5. **Enhancements (Optional)**: Open the Enhancements tab to enable stat overlays for ships, components, weapons, and mission rewards
6. **After Game Updates**: Re-run Extract from Data.p4k — your edits reapply automatically

## Community & Support

### Join Us
- 💬 [Discord Community](https://discord.gg/BNzRegKZ7k) - Get support, share configs, request features
- 🐛 [Smart Citizen Feedback, Bugs, & Feature Voting](https://discord.com/channels/1438175448420057323/1472394204347895890) - Dedicated channel for bug reports, feedback, and voting on upcoming features (join the server first via the invite above)

### Video Guides
- 🎥 [Star Citizen Hides Important Mission Info – This Tool Shows It In-Game & More!](https://www.youtube.com/watch?v=Xo1t404gsgs) by **Karolinger** - a community overview of Smart Citizen's features

### Support This Project
Smart Citizen is completely free. If you find it valuable:
- 💳 [Donate via PayPal](https://www.paypal.com/ncp/payment/YAWXHMGZH8T76)

## Other Tools by Osiris DevWorks

- **[Battlestations](https://battlestations.osiris-devworks.com/)** - Manage and share Star Citizen hangar battlestation builds
- **[SC Profile Editor](https://github.com/Osiris-DevWorks/sc-profile-editor)** - Import, edit, and export Star Citizen control profiles
- **[Extended AFK](https://github.com/Osiris-RK/extended-afk)** - AFK tool to prevent idle timeouts

## Built On

Built with **PyQt6** and inspired by the Star Citizen community's localization work.

**GitHub**: https://github.com/Osiris-DevWorks/smart-citizen

## License & Legal

Smart Citizen is licensed under the **Apache License, Version 2.0**.

See **More → Legal** for the full license summary, bundled third-party software attributions (unp4k / PyQt6 / lxml), Cloud Imperium "Made by the Community" acknowledgements, privacy & data-handling disclosure, and AI-use statement.

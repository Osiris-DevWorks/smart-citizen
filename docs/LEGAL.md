# Smart Citizen — Legal & Compliance

This page collects every legal, licensing, and data-handling disclosure for Smart Citizen in one place. If something here conflicts with the `LICENSE` or `NOTICE` files shipped next to the executable, those files are authoritative.

## Star Citizen / Cloud Imperium Acknowledgement

Smart Citizen is an **unofficial community tool** for Star Citizen. It is not developed, endorsed, sponsored, or affiliated with Cloud Imperium Games (CIG) or Roberts Space Industries (RSI) in any way. Smart Citizen falls under CIG's "Made by the Community" guidelines for fan-made content and tools.

**Star Citizen®**, **Roberts Space Industries®**, and **Cloud Imperium®** are registered trademarks of Cloud Imperium Rights LLC and Cloud Imperium Rights Ltd. All Star Citizen game data, including the contents of `Data.p4k`, ship and component models, item names, mission text, and lore, is the intellectual property of Cloud Imperium Rights LLC.

Apart from the ship pictures, the ship maker logos and the aUEC sign the overlay shows (see *Bundled Third-Party Software*), Smart Citizen does not redistribute any CIG or RSI content. The app reads files from **your own licensed Star Citizen installation** on your local machine and writes user-customized strings back to that same installation. No CIG-owned content leaves your computer through Smart Citizen.

## Smart Citizen License

Smart Citizen is open-source software licensed under the **Apache License, Version 2.0**. You may obtain a copy of the License at [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). The full license text ships in the `LICENSE` file next to the executable, and the source code is available at the [GitHub repository](https://github.com/Osiris-DevWorks/smart-citizen).

Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an **"AS IS" basis, without warranties or conditions of any kind**, either express or implied. See the License for the specific language governing permissions and limitations.

## Bundled Third-Party Software

Smart Citizen ships the following third-party software inside its installer. The full attribution text for each is in the `NOTICE` file next to the executable.

- **unp4k / unforge** — Bundled at `assets/unp4k/` as `unp4k.exe` and `unforge.exe`. Osiris DevWorks ships its own fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) of the original [dolkensp/unp4k](https://github.com/dolkensp/unp4k) project with parallel extraction and performance improvements. Used to unpack `Data.p4k` and convert DataForge entity files to XML. Licensed under the **MIT License**.
- **PyQt6** — GUI framework, by Riverbank Computing. Used under the **GNU General Public License v3 (GPL-3.0)** for non-commercial distribution; commercial licensing is also available from Riverbank. Smart Citizen is a free, open-source community tool and qualifies under the GPL-3.0 terms.
- **lxml** — XML parsing library, by lxml.de. Used under the **BSD-3-Clause License**.
- **grpcio** — gRPC library, by the gRPC Authors. Used under the **Apache License 2.0**, only for the game's own telemetry feed when you turn it on.
- **Overlay theme fonts**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One and Teko, bundled at `assets/fonts/makers/` for the overlay's ship maker themes. Each is licensed under the **SIL Open Font License 1.1**, with its licence text beside it. The ship maker names and logos those themes show are Star Citizen trademarks of Cloud Imperium Rights LLC, used here as fan content.
- **segno** — QR code library, by Lars Heuer. Used under the **BSD 3-Clause License**, only to draw the Overlay tab's tablet view QR code.
- **PyAV** and **FFmpeg** (with x264) — video libraries, by the PyAV Project and the FFmpeg and x264 developers. PyAV is used under the **BSD 3-Clause License**, FFmpeg and x264 under the **GNU General Public License v2 or later**, only to write Citizen Guard's screen clips.
- **Ship top views**: the pictures of each ship from above that the overlay's Ship tab draws inside its shield display, bundled at `assets/ship_tops/`. Ship renders courtesy of [Starjump Fleetviewer](https://hangar.link/fleet/canvas), by way of Osiris DevWorks' Battlestations. The ships themselves are Star Citizen content of Cloud Imperium Rights LLC, used here as fan content.
- **aUEC sign**: the game's own sign for its credits, shown on the overlay's Earnings tab. It is Star Citizen content of Cloud Imperium Rights LLC, used here as fan content.
- **Safe Citizen voices**: the spoken alerts bundled at `assets/sounds/safe_citizen/`, made ahead of time with the Kokoro text-to-speech model by hexgrad (UK Female, UK Male and US Female voices), used under the **Apache License 2.0**, and the Supertonic text-to-speech model by Supertone (US Male voice), used under the **OpenRAIL-M License**. Smart Citizen plays the recordings and bundles neither model.

The Python standard library and other runtime dependencies bundled by PyInstaller carry their own licenses; see the Python Software Foundation License at [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Privacy & Data Handling

Smart Citizen is a **local desktop application**. It does not transmit your edits, your `user.ini`, your `base.ini`, your customizations, or any other content from your computer to any server operated by Osiris DevWorks or any third party.

### What stays on your computer

Everything. Your localization edits, backups, application settings, and DataForge cache live exclusively on your local disk:

- **Settings** — Windows Registry under `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` in the default install, or `config.json` next to the executable in the portable build.
- **User edits + backups** — `Documents\Smart Citizen\{channel}\` by default (configurable in the Config tab; portable build uses `<exe-dir>\data\` instead).
- **DataForge XML cache** — `%LOCALAPPDATA%\Smart Citizen\{channel}\cache\dataforge\`.
- **Crash dumps + manual log exports** — `Documents\Smart Citizen\logs\` (or portable equivalent), only written when the app crashes or you click *Export* in the Log tab.
- **Smart Sync** — only if you turn it on. Smart Citizen writes your owned blueprints, string edits and settings to the folder you pick in the Config tab, and reads your other PCs' files from it. If that folder is a cloud folder (OneDrive, Dropbox, Google Drive), that service copies the files; Smart Citizen itself sends nothing.

### What goes over the network

Smart Citizen makes outbound network requests in only eight circumstances:

- **Update check** — A small unauthenticated request to `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` approximately once every 6 hours to compare the installed version against the latest GitHub release. Returns release metadata only (tag name, release URL); no Smart Citizen state is sent.
- **Language downloads** — When you switch to a non-English language, Smart Citizen downloads that language's community-translated `global.ini` from the configured URL (by default the [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) GitHub repository). The download is cached locally; nothing from your machine is sent.
- **User-configured remote sources** — If you have configured a data source pointing at an `http(s)://` URL in the Config tab, Smart Citizen fetches that URL when refreshing source files. Out of the box this only applies to the `global` source's GitHub-raw URL form; the standard configuration since v1.0 reads `base.ini` from your local Data.p4k extraction instead.
- **SCO Item Finder shop list** — While the overlay runs with its Item Finder section switched on, Smart Citizen downloads the list of shops and item prices from the [UEX](https://uexcorp.space) API (`api.uexcorp.uk`), at most once every 12 hours. It is two plain requests that carry only the app's name and version; nothing from your machine is sent. The list is cached locally. Switch the Item Finder off on the Overlay tab to stop it.
- **SCO Commodity tab prices** — While the overlay runs with its Commodity section switched on, Smart Citizen downloads commodity prices, trade terminals and ship cargo sizes from the [UEX](https://uexcorp.space) API (`api.uexcorp.uk`), at most once an hour or when you press Refresh. Once you set where you are or sort by nearest, it also asks UEX for the distance between pairs of trade terminals, one small request per pair, and keeps those for 30 days. The requests carry only the app's name and version and the terminal numbers; your wallet, ship and location stay on your machine. Everything is cached locally. Switch the Commodity section off on the Overlay tab to stop it.
- **SCO Executive Hangar timer** — While the overlay runs with its Info section switched on, Smart Citizen reads the hangar timer's settings from [exec.xyxyll.com](https://exec.xyxyll.com) (Xyxyll's Executive Hangar timer, MIT license), at most once every 6 hours. It is one plain request that carries only the app's name and version; nothing from your machine is sent. The settings are cached locally, and the world clock above it uses only your PC's clock. Switch the Info section off on the Overlay tab to stop it.
- **Battlestations account link** — Only if you click **Link account** on the Overlay tab. Your browser opens Battlestations (`battlestations.osiris-devworks.com`, made by Osiris DevWorks), where you sign in with Discord and press Allow; Smart Citizen never sees your Discord login. It then keeps a link key, encrypted with your Windows account and never put in a settings backup or Smart Sync. While linked, the Resolver asks `api-battlestations.osiris-devworks.com` for the loadout you saved for the mining ship it shows, once per ship each session; the request carries the key and the ship's name only. **Unlink** on the Overlay tab, or Linked Apps on the website, removes the key.
- **Ship tab loadout** — Only while the overlay runs with its Ship tab and game telemetry on. The first time you fly a ship each session, Smart Citizen asks `api-battlestations.osiris-devworks.com` for that ship's loadout: your saved loadout while linked, else its stock fit. The request carries the ship's name only, plus the link key while linked. Turn off the Ship tab to stop it.

### The Smart Citizen Overlay

The overlay is off until you start it. While it runs, everything it reads stays on your computer:

- **Screen** — it captures a small area around the mining scanner's readout to read the signal number. **Auto detect** in the Set scan area window looks for the number on the whole screen. Captures are read in memory and not saved.
- **Game.log** — it reads Star Citizen's log to find blueprints you receive and, for the Earnings tab, the missions you accept and complete, what you buy and sell, and the ships you claim.
- **Windows** — it asks Windows which window is in front and whether the mouse pointer shows, so the drawer lets your clicks through to the game while you aim. It also asks which screen the game is on. The Overlay tab asks this too while you have it open, and so does **Auto start** with Star Citizen, to see when the game starts and closes.
- **Window mode** — the Overlay tab reads the window mode saved in your game profile, to warn you if the game isn't set to Borderless.
- **Drawer hotkey** — only if you set one. While Star Citizen is in front, it asks Windows whether the hotkey's key is down, and the Ctrl, Alt, Shift and Win keys only when it is. It asks about no other key and never receives what you type.

It never reads the game's memory, and never hooks or injects into the game. It sends the game nothing unless you turn on **Enable game controls** (see below).

**Enable game telemetry** on the Overlay tab is off until you turn it on. While it is on, Smart Citizen adds three lines to Star Citizen's `user.cfg` in each installed channel (turning it off takes them out), and while the overlay runs it reads the telemetry feed the game itself offers on this PC (127.0.0.1, port 2942) to fill the drawer's Ship, Player, Info and Earnings tabs and the tablet view's tabs. On its own it only reads that feed and never sends the game a command. Nothing it reads leaves your computer, apart from what **Tablet view** shows on your own network. In Star Citizen 5.0 it also reads the feed's passphrase from your game profile each time it connects and sends it only to the game on this PC. A passphrase you paste on the Overlay tab is kept in Smart Citizen's settings on this PC, and is never exported or synced.

**Earnings** on the Overlay tab is off until you turn it on. During a session it notes each time your aUEC goes up or down, what you buy, sell and claim and, with **Track missions completed** on, the missions you complete. Only the last session is kept, in Smart Citizen's settings on this PC. It is never exported or synced, and starting a new session replaces it.

**Notes** on the Overlay tab is off until you turn it on. What you write there, and when you started a timer, is kept in Smart Citizen's settings on this PC and goes into a settings backup. It is never synced. While the tablet view is on, any device on your home network that opens its page can read and change your notes.

**Safe Citizen** asks the game to do something only when you tap a button on a tablet: Exit Quantum asks the game's telemetry feed for the game's own `v_toggle_qdrive_engagement` action and Power Off for `v_power_set_off`, once for each tap. Nothing is ever sent because of what the telemetry or the screen shows, and it sends no keys or other input. While Safe Citizen is on it reads the telemetry feed (when Enable game telemetry is on) even with the overlay stopped. To show your own keys, it reads the key bindings saved in your game profile (`actionmaps.xml`). To spot an interdiction, it captures the box you set on your screen about once a second while you fly and reads it with Windows' own text reader, on your PC. The pictures are not kept or sent anywhere.

**Citizen Guard** is off until you turn it on. While it is on it asks Windows every few seconds which programs are connected to the game's telemetry port (127.0.0.1:2942), with each one's file and signer, and it reads `user.cfg` and your game profile for the telemetry settings. With the key check on it asks Windows whether the keys and joystick buttons you bound to power, eject and self-destruct are down, and no other key. With Save clip on it keeps the last seconds of the game's screen in memory. Incidents, clips and the programs you trust stay on this PC, in `Documents\Smart Citizen\incidents` and Smart Citizen's settings; nothing is sent anywhere, and you choose what to attach to a CIG support ticket. It changes `user.cfg` only when you press Fix or Turn off, and closes a program only when you press Close program.

**Enable game controls** on the Overlay tab is off until you turn it on, and it also needs **Game Telemetry Actions** turned on in the game's own options. While it is on, you can use ship, mining, salvage and first person controls from the overlay, such as the landing gear, doors, power, flight assists, fire settings, landing requests, docking and starting a quantum jump. Smart Citizen sends a control only when you use it, never by itself, and only through the feed the game offers on this PC. It sends no key presses or mouse input, and it can't fire weapons, eject or self-destruct.

**Tablet view** on the Overlay tab is off until you turn it on. While it is on and the overlay runs, Smart Citizen serves the drawer's tabs as a web page from this PC (port 8765, or the next free one) to tablets, phones and other PCs on your local network only. Anyone on that network can open the page, see what the drawer shows (your wallet and location too, when game telemetry is on) and use it as you do in the drawer. Nothing goes to the Internet. The page can't use the game controls unless you also turn on **Enable game controls on the tablet view**, which is off until you turn it on. While it is on, anyone on that network can use them.

### What Smart Citizen does **not** do

- No telemetry, analytics, or usage reporting of any kind.
- No personally identifiable information collected, stored, or transmitted.
- No background data uploads.
- No automatic crash reporting to a remote server — crash dumps are written **locally only** under `Documents\Smart Citizen\logs\`. If you want to share one for a bug report, you copy and paste the file yourself.
- No accounts, no login, no remote identity.

If you discover behavior that conflicts with the above, please file a bug report at [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## AI Use Statement

Portions of Smart Citizen's source code were written with assistance from **Claude**, Anthropic's AI coding assistant. Generated code is **reviewed and approved by a human maintainer before merging** — the AI does not commit directly and is treated the same as any other code contribution: read, tested, and accepted only on its merits.

Specifically:

- AI assistance accelerates development of generators, classifiers, refactors, and tests; commits authored with AI help carry a `Co-Authored-By: Claude` trailer in their commit message so the history is auditable.
- All Star Citizen game-data parsing logic, mission classification, and string-handling rules are designed by the human maintainers and validated against real DataForge cache samples.
- Some of Smart Citizen's interface and documentation translations are AI-generated as placeholders until human translations arrive. They are tracked, per language and per string, in `languages/TRANSLATIONS.md`, and are replaced as human translations land. Existing human translations are never modified by AI.
- **The application itself contains no AI or machine-learning features.** Smart Citizen does not bundle any model, does not call any AI service at runtime, and does not transmit your edits or Star Citizen game data to an AI provider.
- Safe Citizen's voice lines were made with text-to-speech models before release (see the credits above). The app plays those recordings; it runs no model.

## Reporting Legal Concerns

If you believe Smart Citizen infringes on a copyright, trademark, or other right you hold — or if you have a question about how the app handles your data — open an issue or contact the maintainers via the [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k).

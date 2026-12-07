"""The tester test-plan: content, progress math, and report formatting (#144).

Smart Citizen ships a "Test Plan" panel so testers on a pre-release build can
work through what changed in the release and check items off as they verify
them. This module is the Qt-free core: the plan content itself, the
progress/key helpers, and the markdown report a tester submits. The Qt panel
(`src/gui/test_plan_panel.py`) and the Discord-submit worker
(`TestPlanSubmitWorker` in `src/gui/workers.py`) build on these.

The content tracks the diff that the active release branch carries over its
integration base, so each release's plan covers exactly what's new. Update
TEST_SECTIONS when a release's scope changes; `plan_hash()` changes with it, so
a tester's stale check-marks are dropped rather than silently mislabelled.
"""
from __future__ import annotations

import hashlib
import json

# Each section is a title plus a flat list of one-line test items. Keep items
# imperative and self-contained ("do X, confirm Y") so a tester needs no other
# doc. This plan covers Smart Citizen 4.0.0 (the diff over its 3.0.1 base).
#
# Keep each item under ~190 characters. tests/test_test_plan.py chunks the
# submitted report at a 200-char limit and asserts every line survives intact,
# so a longer item fails that test rather than just wrapping awkwardly.
TEST_SECTIONS: list[dict] = [
    {
        "title": "Core workflow (smoke)",
        "items": [
            "Launch the app: it opens to the strings table with no crash dialog.",
            "Edit a string's Custom Value, then Apply to Game; confirm the change shows in game.",
            "Upgrade over 3.0.1: settings, user.ini, owned blueprints and backups survive.",
            "Run the installer: Windows shows Osiris DevWorks, LLC as the verified publisher, and Smart App Control does not block it.",
            "In this Test Plan, type a note under an item and restart: it is still there, and Copy Report shows it under that item.",
        ],
    },
    {
        "title": "Apply when Windows blocks the game file",
        "items": [
            "Right-click the game's global.ini, tick Read-only, then Apply: it works, and the file is no longer read-only.",
            "Start Star Citizen, then Apply: the box says the game is running and to close it.",
            "With the game in Program Files, turn on Controlled folder access in Windows Security, then Apply: the box lists the steps to try instead of an Errno 13 error.",
        ],
    },
    {
        "title": "Smart Sync (#567)",
        "items": [
            "Two PCs, Smart Sync on both pointed at one cloud-synced folder: on A mark a blueprint Owned and edit a string. B shows both, and its Apply button turns red.",
            "Change a setting on A (e.g. Theme to Light), then restart B: B uses it.",
            "After each sync that changes B, B's backups\\smart-sync folder has a new zip, and only the newest 5 are kept.",
            "Turn on Smart Sync on a third PC with that folder: it takes the shared settings, string edits and Owned blueprints.",
        ],
    },
    {
        "title": "Minimize to Tray (#577)",
        "items": [
            "Tick Minimize to Tray on the Config tab and minimise: the window goes to the tray. Start Smart Citizen again: the hidden window comes back, no second copy.",
        ],
    },
    {
        "title": "Blueprint names in every language (#638)",
        "items": [
            "With English selected, Export Owned Blueprints. Select French and Import that file: no blueprint is skipped as not tracked.",
            "Select French or Spanish and restart: Owned keeps the English mission blueprints and the starter S-38 shows once, in that language.",
            "With a log from a game shown in Spanish (skip without one), select Spanish and Scan Logs: found blueprints land in Owned under the names Available lists.",
        ],
    },
    {
        "title": "Generated text in your language (#579)",
        "items": [
            "Select German and Generate Enhancements: ship stats, mission details and journal lines in the table are in German.",
        ],
    },
    {
        "title": "Linked channel folder (#595)",
        "items": [
            "With PTU linked to LIVE, install over 3.0.1 with Launch Smart Citizen ticked: the app opens with no WinError 448 and is not running as admin.",
        ],
    },
    {
        "title": "Simple mode Overlay button",
        "items": [
            "In Simple mode, click Start Overlay: the overlay starts and the button reads Stop Overlay. Click it: the overlay stops.",
        ],
    },
    {
        "title": "Overlay before generating (#627)",
        "items": [
            "On a fresh portable (or after More > Clear Cache), answer No to the Extract from Data.p4k prompt, then click Start Overlay: it starts with no message box. Simple mode's Start Overlay starts it too.",
            "Open the drawer's Minerals tab: a note says to use Extract from Data.p4k on the Config tab, in full. Salvage is still listed and can be watched. Click that button: the list fills.",
            "Open Blueprints: a note says to extract DataForge and generate with Missions and its Blueprints field ticked. It wraps and reads in full.",
            "Open Crafting and Order: each says to generate with Commodities or Journal ticked. Order's empty-order line wraps and reads in full too.",
            "Keep the overlay running and generate with Missions and Commodities ticked: Blueprints, Crafting and Order fill in and their notes go, with no restart.",
        ],
    },
    {
        "title": "[BP Complete] mission tag",
        "items": [
            "Generate with Missions ticked, own every blueprint a mission rewards, then Apply: in game that mission's title reads [BP Complete] in place of [BP].",
        ],
    },
    {
        "title": "Karolinger Guides footer (#602)",
        "items": [
            "Click the Karolinger Guides logo in the footer: a page opens in your browser. The logo matches the Osiris DevWorks logo's size and gold.",
        ],
    },
    {
        "title": "r/LowSodiumStarCitizen footer (#637)",
        "items": [
            "Right of Karolinger Guides: the community badge in the same gold, with r/LowSodiumStarCitizen and The Official Sub of Smart Citizen beside it.",
            "Click the badge or the text: the subreddit opens in your browser.",
            "Make the window narrow (about 900 px wide): the two lines of text go, the badge stays, and no scroll bar appears under the window. Widen it again: the text comes back.",
            "Switch the language to German: the line under the name and the tooltip read in German.",
            "Bottom right of the footer: the PayPal button is the only donation button. The About tab and README list only PayPal under donations.",
        ],
    },
    {
        "title": "Overlay: Order tab (4.0.0)",
        "items": [
            "Extract DataForge, then generate with Commodities ticked. Drawer Order tab: search an item and click it. It shows as a line, and the Order summary at the top lists its materials.",
            "Add the same item again: its count goes up, with no second line. Use - and + and the X: the count and the summary follow.",
            "Open a line: each slot shows its material and amount. Drag a quality slider: the stat bonuses change, and the summary splits that material by quality.",
            "Compare one blueprint with RK Crafting Central: same materials, amounts and stat bonuses at the same qualities.",
            "Show SCU and Show cSCU switch the amounts. Copy, then paste in Discord: the order and its materials.",
            "Click Copy (or Save), then stop the overlay within 2 seconds: no error box, and Copy reads Copy again next time.",
            "Watch minerals: the Minerals tab ticks the order's minerals. New order needs a second click, and its Sure? stays on screen.",
            "Restart the app: the order is still there.",
            "Generate with Commodities ticked, then search NDB: the NDB-26, NDB-28 and NDB-30 Repeaters all show, and clicking one adds it with its materials.",
            "Search Novian: the Novian crossbows the Blueprint list shows (Novian Crossbow, \"Nighthunter\", \"Ghostmaker\") show here too, and one can be added.",
            "With a DataForge cache from 3.0.x: the first start asks to extract DataForge again, once. Then on a weapon or armor line, a quality slider changes its stats.",
            "Search other items you know: they show whether you own them or not. Tick Owned only: only owned blueprints are listed.",
            "With the overlay running, mark a blueprint owned in the Blueprint Tracker tab: the Order card's not-owned mark goes at once.",
            "Type a name, click Save, then New order. Pick the name under Saved orders and click Load: the order comes back. The file is in your data folder under orders.",
            "Pick a saved order and click Delete twice: the name leaves the list and the order you built stays.",
            "Open an item made of an ore: its slider has tick marks and stops only on them, and the label shows the tier (e.g. Q 786 (C)).",
            "Untick Snap to ore qualities: the ticks go and the slider takes any quality, e.g. Q 650. Tick it again: each slider snaps back to a tier. Restart: the choice is kept.",
        ],
    },
    {
        "title": "Overlay: Item Finder (#606)",
        "items": [
            "Start the overlay and open the magnifying glass tab: the bottom line says where the shop data is from and when it was updated.",
            "Type an item (e.g. P4-AR): matches show with a shop count. Expand one: its shops are grouped by star system, cheapest first in each.",
            "Hover a shop: the tooltip shows its full place and price. Long item and shop names wrap onto a second line, not cut off.",
            "Type a single exact item name: its match opens by itself. Type a nonsense name: the tab says no shop sells it.",
            "Turn off your internet and restart the app and overlay: the finder still works from the saved copy and says UEX could not be reached.",
            "Hover the magnifying glass tab: the tooltip says Item Search (in German, Gegenstandssuche).",
            "Turn Item Finder off on the Overlay tab: its tab leaves the drawer.",
        ],
    },
    {
        "title": "Overlay: ships in Item Search (#633)",
        "items": [
            "Type cutlass in the magnifying glass tab: the Cutlass ships show among the items by name, with no Ship label in the list.",
            "Expand Cutlass Black: it opens to Buy and Rent, 1 day, each by star system, cheapest first. A ship nobody sells only shows Rent, and one nobody rents only Buy.",
            "Hover the ship: the tooltip says Ship and gives its buy price and its rent price range. Hover a showroom and a rental desk: each says Buy or Rent, 1 day, its full place and price.",
            "Hover an item (not a ship): its tooltip has no Ship, Buy or Rent line.",
            "Type a single exact ship name: it opens by itself all the way down to the showrooms and desks.",
            "Select German: the placeholder, Buy and Rent rows and tooltips are in German. Ship names stay in English.",
        ],
    },
    {
        "title": "Overlay: Ship, Player and Info tabs (#636)",
        "items": [
            "Overlay tab: the Game telemetry box has Read game telemetry, off by default, and the Telemetry Test panel and its button are gone.",
            "Start the overlay with Read game telemetry off: the drawer has a ship, a head-and-shoulders and an i tab. Ship and Player say game telemetry is off and how to turn it on.",
            "Info tab with telemetry off: channel, language and applied state are filled, and the UEX price, shop list and enhancements ages show (or a dash for one never fetched).",
            "Turn Read game telemetry on: each installed channel's user.cfg gets three telemetry lines, the rest of the file unchanged. Turn it off: the three lines are gone.",
            "With it on and the game not running, the status line under the switch and the Ship tab say waiting for the game. No error box opens.",
            "Restart Star Citizen with it on and get in a ship: within a few seconds the status reads live and Ship shows the ship, mode, speed, shields, hull and fuel.",
            "Get out of the ship: Ship says no ship within a few seconds. Player shows your wallet, location and vitals; anything the game does not send is a dash.",
            "Info in game: game state, FPS, ping, server FPS and shard fill in. Close the game: the tabs go back to waiting, with no error box.",
            "Open the Commodity tab with telemetry live: Ship and Wallet fill in by themselves and are read-only; the not-available line is gone.",
            "Drag the Ship tab off the drawer: it works as a detached window like the other tabs, and its switch on the Overlay tab hides it.",
            "In the drawer's Ship, Player and Info tabs, hold F in game: nothing takes the keyboard, and the tabs scroll with the wheel.",
            "Stop the overlay: the reader stops (status off). Close the app with it running: it closes at once.",
            "Select German: the tab texts, statuses and the switch and its hint are in German.",
        ],
    },
    {
        "title": "Overlay: Commodity tab (#630)",
        "items": [
            "Start the overlay and open the two-arrows tab: a line says game telemetry is not available, and the bottom line says where the prices are from and when they were updated.",
            "With the commodity box empty, the tab shows Best routes, all commodities, each row starting with its commodity's name. Nothing has to be typed.",
            "Type part of a name (e.g. ium) in the box: only routes of commodities holding it stay, still named, with Best price or Nearest sorting across all of them.",
            "Type Laranite: Best routes, Buy at and Sell at list places with an aUEC price. Type gold or empty the box: no match is said, or every commodity is back.",
            "Set I'm at to a station, then pick Nearest: the Gm column fills in within a few seconds and the lists sort by distance. A place in another system has a jump mark.",
            "Pick a ship and type a wallet: Affordable Hold sizes the routes to what you can buy, Full Hold to the whole hold, and the route title shows the SCU.",
            "Try each filter (system, Stations or Ground, Fills my hold): the lists change to match. Hover a row: its tooltip has the full place, prices, stock and report age.",
            "Restart the app and overlay: the commodity, I'm at, ship, wallet and filters are as you left them. Refresh fetches new prices.",
            "Turn off your internet and restart: the tab still works from the saved copy and says UEX could not be reached. Turn Commodity off on the Overlay tab: its tab leaves the drawer.",
        ],
    },
    {
        "title": "#631: Detached drawer tabs and layouts",
        "items": [
            "Start the overlay. Click a drawer tab: it opens as before. Drag a tab off the drawer: a dashed box follows the pointer; letting go opens it in its own window and the tab leaves the drawer.",
            "Drag a tab and let go over the drawer: nothing changes. Drag the Layouts tab (four squares): it does not come off.",
            "On the game's screen the window is see-through and on top. Fire across it: shots are not stopped. Hold F: its search and lists take clicks; moving off gives the game its mouse back.",
            "Drag a window by its title to another monitor: it turns solid and acts as a normal window. Resize it from its bottom-right corner on both screens.",
            "Drag a window's title back onto the drawer: the section goes back to its old place in the drawer. Detach it again and click the window's X: same result.",
            "Detach three tabs. On the drawer's Layouts tab click Tile, then Single column: the windows line up in a grid, then in one column at a screen edge away from the drawer.",
            "Type Mining and click Save layout. Put the windows elsewhere, save as Trading. Click Mining: the windows jump back. Saving under Mining again asks Replace? first.",
            "Restart the app and start the overlay: the detached windows come back where you left them. Stop the overlay: they hide with the drawer.",
            "Overlay tab, Detached tab layouts: the list reads like Mining (Game's screen, Tile). Use, Rename, Delete (asks first) and Save current as… work; the drawer's Layouts tab follows.",
            "Pick a screen and Single column in Arrange on, then Arrange now: the windows stack on that screen. Put every tab back: every section returns to the drawer.",
            "Turn a detached section off on the Overlay tab: its window hides; turn it on again: it comes back. Export settings: the file has no layouts or window places.",
            "Select German: the Layouts tab, the window titles and tooltips, and the Overlay tab's box are in German.",
        ],
    },
    {
        "title": "#632: Tag Builder tags in the overlay drawer",
        "items": [
            "Generate enhancements with Components ticked, then start the overlay. In the drawer's Blueprints tab, components show their tag, such as [MIL-S2-A] Bracer. Items with no tag look as before.",
            "Type s2 in the Blueprints search: every size 2 component is listed by its tag. Tick one: it moves to Owned in the Blueprint Tracker under its bare name.",
            "Crafting tab: search a mineral such as Quantainium. The items under Used in show their tags. Search mil: military items are found.",
            "Order tab: search an item and add it. The result and the card show the tag. Click Copy and save the order: both use the bare name, and an older saved order still loads.",
            "Overlay tab, Drawer box: untick Show Tag Builder tags. Blueprints, Crafting and Order show bare names at once and searching s2 finds nothing by tag. Turn off the drawer: the switch greys out.",
            "Select German: the switch and its hint are in German.",
        ],
    },
    {
        "title": "#634: Overlay panel opacity",
        "items": [
            "Overlay tab, Drawer box: Panel opacity reads 70%. Start the overlay over the game and open the drawer: it looks as see-through as before.",
            "Drag the slider to 20%, then 100%: the drawer panel and its tabs fade and fill as you drag. The text, icons and outline stay sharp.",
            "Detach a drawer tab onto the game's screen: it follows the slider. Move it to another monitor: it is solid at any setting.",
            "At 20%, aim in game with the drawer and a detached tab open: shots still pass through both.",
            "Set 40%, restart Smart Citizen: the slider still reads 40% and the overlay starts at that look.",
        ],
    },
    {
        "title": "Overlay: scans and screens (#573, #592)",
        "items": [
            "Game on your second monitor: start the overlay. The drawer docks on the game's screen and a rock scan still reads.",
            "Open a cargo inventory showing a µSCU amount with the overlay on: no scan label pops up. Then scan a rock: it reads as usual.",
        ],
    },
    {
        "title": "Mission ships and cooldowns (4.0.0)",
        "items": [
            "Upgrade from 3.0.x and start the app: it asks to extract DataForge again. Say Yes and let it generate.",
            "Enhancements tab: beside Hostiles, Ships per type reads 8 and offers 4 to 128 and All. Unticking Hostiles greys it out.",
            "Find an Eckhart Ship Ambush (Medium): Hostiles lists ships by name, one heading per variant, e.g. Targets: 1x of Argo RAFT, Drake Cutlass Black, or MISC Freelancer MIS.",
            "At 8, find Stand Our Ground (Headhunters, Very Hard): each variant's groups read Wave 1, Wave 2, ..., one line each, with type names.",
            "In that mission, Ship types under Friendlies lists each type biggest first: up to 8 ships, or 3, (… N others), 3.",
            "Pick 4 and generate: each big type reads largest, (… N others), smallest. Pick All: every ship is listed.",
            "Find Tactical Strike Group Needed: its waves read Wave 1 to Wave 8, each on one line, and name the RSI Constellation Mk IV Andromeda.",
            "Find Gilly's Combat Gauntlet part 7: its wave names the Aegis Hammerhead.",
            "Find a Headhunters claim sweep: a ship no real model matches reads as a kind, e.g. 1x Very Easy Ninetails ship, with no brackets.",
            "Missions with ground enemies still list them with a count, e.g. Soldiers x6, in the same list.",
            "Mission details carry a Cooldown line: e.g. 15 min, or None. An abandon time of 1 min is left out; a longer one shows, e.g. None (abandon: 2 min).",
            "Find Ambush Op (HeadHunters, Medium): no Ace Pilots or Hostile Allies line, no Ace Pilot line, and no [ACE?] in its title.",
            "Its variants are named, not numbered: Hostiles (Stanton, Pyro), Hostiles (Nyx), Hostiles (Nyx, Vanduul), and the Cooldown line names them the same way.",
            "Find Crash some ships (Headhunters, Medium): a Regions block after the flavour text, e.g. Pyro Region B: Bloom; Orbituary, Starlight Service Station.",
            "In that mission, blueprint headers read [Pyro Region A] and Hostiles read (Pyro Regions B, C, D). No mission text says Pyro RegionA any more.",
            "Rat's Nest, Rod's Fuel and the Terminus stops other than Ruin Station appear on no Regions line (they carry no region tag).",
            "Find a CFP security patrol: it lists Ace Pilots (5% chance), its title reads [ACE?], Ace Pilot reads 5% chance, and the CHCO Auris PDC Monitor shows.",
            "Find a CleanAir ship escort: its two Reinforcements lines read Reinforcements 1 and Reinforcements 2. A Headhunters claim sweep lists Prospectors once, 4x.",
            "Find an IASI patrol: a type reads Criminal Combat Rating 2 ship (not Raiting2), numbered ship 1 and ship 2 where two pools differ, each listed under Ship types.",
            "In that patrol, Targets 2 reads 3x Criminal Combat Rating 2 ship 1, not 1x ... ship 1 and 2x ... ship 1. No line names one ship type twice.",
            "Find a Headhunters ship ambush (Easy): Hostiles (Stanton, Nyx, Pyro) and Hostiles (Nyx, Vanduul); Cooldown reads Stanton, Nyx, Pyro: 15 min; Nyx, Vanduul: 1 h.",
            "Without the tag tree (before the first extraction), a wave that spawns 3 or 4 ships reads Hostile Wave x3-4, not every option added up.",
            "Enhancements tab: untick Cooldown, then Hostiles, and generate: each line leaves the mission text.",
            "Select German and generate: ship names come from the German strings and the words (Abklingzeit, oder, Welle, eines von) are German.",
        ],
    },
    {
        "title": "Overlay: drawer after a screen change (#583)",
        "items": [
            "Start the overlay, drawer closed at middle right. Change the Windows display scale (e.g. 100% to 150%): within a second the drawer is back against the right edge at its usual size.",
            "Open the drawer and change the scale back: it stays open and docks back against the edge.",
            "With the overlay running, change the screen resolution: the drawer docks back against its edge, fully on the screen.",
            "Drawer at bottom right: turn taskbar auto-hide on, then off. The drawer moves down to the screen's bottom edge, then back up above the taskbar.",
            "Windows 10 only: move the taskbar to the right edge, then back to the bottom. Each time the drawer docks beside the taskbar, never under it.",
        ],
    },
    {
        "title": "What's New pop-up (4.0.0)",
        "items": [
            "Install over 3.0.1 and start the app: once the update check is done, What's New opens with the 4.0.0 notes, no download or Windows blocks text at the top.",
            "Close it and restart the app: What's New does not open again.",
            "Fresh install on a PC that never had Smart Citizen: What's New opens once on the first start.",
            "Select German and restart after a fresh install: the title, line and button are in German; the notes stay English.",
            "When it offers an update, take it: after the update, What's New shows the new version's notes.",
        ],
    },
    {
        "title": "README badges (#601)",
        "items": [
            "Open the README on GitHub: a row of five badges sits under the title (Windows, Linux (Wine), version, license, VirusTotal).",
            "Click the Linux (Wine) badge: it opens the Linux guide. Click the version badge: it opens Releases.",
            "After the 4.0.0 release is published: the version badge reads v4.0.0 and the VirusTotal badge opens the 4.0.0 installer's scan.",
            "The 4.0.0 release notes on GitHub have no VirusTotal links added at the end.",
        ],
    },
    {
        "title": "CSV export and import (#565)",
        "items": [
            "Filter the String Editor to Missions, then More > Export CSV: the saved file holds only the rows the table showed, in the same order.",
            "Open the CSV in Excel: accents and other scripts show right, and the columns are Key, Category, Default Value, Current Value, Custom Value, Status.",
            "Fill in Custom Value on a few rows, save as CSV, then More > Import CSV: the box counts the new keys and the skipped rows; after Yes those rows show Modified.",
            "Save the CSV from Excel as plain CSV (not CSV UTF-8) with a ; separator and import it: it still reads.",
            "Import a CSV whose Custom Value matches a row's Current Value (an Enhanced row): it is skipped and the row stays Enhanced.",
            "Import a CSV that changes a key you already edited: the conflict box opens, as it does for Import INI.",
            "Import a CSV with no Key or Custom Value column: one box says what the file needs, nothing changes.",
            "Export INI, then Import INI that same file: nothing to import, and the box says how many were skipped.",
            "Switch to German: both CSV items in More and their tooltips are in German.",
        ],
    },
]


def plan_hash() -> str:
    """Short stable digest of the plan content.

    Stored alongside a tester's check-marks; when the plan changes the hash
    changes, so stale marks (now pointing at different items) are discarded.
    """
    blob = json.dumps(TEST_SECTIONS, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def item_key(section_idx: int, item_idx: int) -> str:
    """Stable key for one checklist item (``"<section>:<item>"``)."""
    return f"{section_idx}:{item_idx}"


def all_item_keys() -> list[str]:
    """Every item key in section/item order."""
    return [
        item_key(s, i)
        for s, section in enumerate(TEST_SECTIONS)
        for i in range(len(section["items"]))
    ]


def total_items() -> int:
    return sum(len(section["items"]) for section in TEST_SECTIONS)


def progress(checked) -> tuple[int, int, int]:
    """Return (done, total, percent) for the set of checked item keys.

    Only keys that exist in the current plan count, so a stale/foreign key
    can't push the count past the total.
    """
    valid = set(all_item_keys())
    done = sum(1 for k in checked if k in valid)
    total = len(valid)
    pct = round(done * 100 / total) if total else 0
    return done, total, pct


def build_report(
    checked,
    tester_name: str,
    version: str,
    notes: str = "",
    item_notes: dict | None = None,
) -> str:
    """Render the tester's run as a markdown report (clipboard or Discord).

    Shows overall and per-section progress and a ✅/⬜ line per item, so a
    reader sees exactly what was and wasn't verified. A tester's note on an
    item (*item_notes*, keyed by ``item_key``) follows that item's line.
    """
    checked = set(checked)
    item_notes = item_notes or {}
    done, total, pct = progress(checked)
    tester = tester_name.strip() or "Anonymous"
    lines = [
        f"**Smart Citizen v{version} - Test Plan Report**",
        f"Tester: {tester}",
        f"Progress: {done}/{total} ({pct}%)",
        "",
    ]
    for s, section in enumerate(TEST_SECTIONS):
        sec_keys = [item_key(s, i) for i in range(len(section["items"]))]
        sec_done = sum(1 for k in sec_keys if k in checked)
        lines.append(f"__{section['title']}__ ({sec_done}/{len(sec_keys)})")
        for i, text in enumerate(section["items"]):
            key = item_key(s, i)
            mark = "✅" if key in checked else "⬜"
            lines.append(f"{mark} {text}")
            note = " ".join(str(item_notes.get(key, "")).split())
            if note:
                lines.append(f"> 📝 {note}")
        lines.append("")
    notes = notes.strip()
    if notes:
        lines.append("__Notes__")
        lines.append(notes)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def discord_chunks(report: str, limit: int = 1900) -> list[str]:
    """Split a report into Discord-message-sized chunks (2000-char hard cap).

    Splits on line boundaries so a markdown line is never cut mid-way. A single
    line longer than *limit* is hard-sliced as a last resort.
    """
    chunks: list[str] = []
    current = ""
    for line in report.split("\n"):
        while len(line) > limit:
            # Pathological single long line: hard-slice it.
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = line if not current else current + "\n" + line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks

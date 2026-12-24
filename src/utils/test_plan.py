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
# doc. This plan covers new features only: 4.0.1's first, then Smart Citizen
# 4.0.0's (over its 3.0.1 base). Bug fixes and regression checks belong in
# tests/, not here.
#
# Keep each item under ~190 characters. tests/test_test_plan.py chunks the
# submitted report at a 200-char limit and asserts every line survives intact,
# so a longer item fails that test rather than just wrapping awkwardly.
TEST_SECTIONS: list[dict] = [
    {
        "title": "4.1.0: Scan result on the Minerals tab (#746)",
        "items": [
            "On the Overlay tab set Show result to Minerals tab and scan a rock: nothing shows below the scan number, and the drawer's Minerals tab shows the deposit and the number.",
            "Undock the Minerals tab and scan a rock: a box there shows the result in large text.",
            "Tick a mineral as a target and scan it: on the Minerals tab it flashes and turns green.",
            "Set Show result to Both: the result shows in game and on the Minerals tab. Set it to On HUD: the tab has no scan line.",
            "With Minerals tab picked, the Preview picture shows the result on that tab. Press Preview Overlay with the drawer open on Crafting: it goes to Minerals with the result, then back.",
            "With Minerals tab picked, untick Minerals: the result shows in game again, and Show result is greyed out.",
            "Click the Preview picture, beside the circles: it opens larger, with the drawer and the scan result at the size they have in game. A click beside the circles, or off the picture, closes it.",
        ],
    },
    {
        "title": "4.1.0: What's New title bar and support bar",
        "items": [
            "Open More > What's New: the title and an X sit above the notes, and only the notes scroll.",
            "Click the X, then open it again and press Esc: both close it.",
            "The gold bar under the notes is signed by Osiris & the ODW team, and Support Smart Citizen opens the PayPal page.",
            "Switch the language to another one and open What's New: the title, the support text and the button are in that language.",
            "Switch to the Light theme and open What's New: the support text can still be read.",
        ],
    },
    {
        "title": "4.1.0: Localization Enhancements folds away",
        "items": [
            "Open the Enhancements tab: Localization Enhancements is an expand box like Missions below it, and it starts open.",
            "Click its title: it closes, and its line lists the categories that are ticked. Untick Journal: Journal leaves that line.",
            "With it closed, untick a category and tick it back: the orange dot shows on its line while the change waits for Generate.",
        ],
    },
    {
        "title": "4.1.0: overlay tabs on a tablet (#654)",
        "items": [
            "On the Overlay tab open Tablet view, tick its first box and start the overlay: a QR code and an address like http://192.168.x.x:8765 show.",
            "Scan the QR code with a tablet or phone on the same Wi-Fi: its browser opens the drawer's tabs. If Windows asks about private networks, allow it.",
            "Tap anywhere on the tablet's page: it goes full screen. Leave full screen: a full-screen button shows at the top right and brings it back.",
            "On an iPhone, Share > Add to Home Screen in Safari, then open Smart Citizen from the new icon: it opens with no browser bar.",
            "The page's first tabs are Flight to On foot. After them come the drawer's other tabs that you switched on. Tap each of those: it shows what the drawer shows.",
            "In a ship with a maker theme, the maker's logo is at the top of the tablet's page, and the ship's picture is inside the shield ring on Flight and Salvage.",
            "Change the overlay theme on the Overlay tab, or let Follow my ship change it: the tablet's colours, heading font and logo change with it.",
            "Turn the tablet: its tabs move between the side and the bottom, and the page is laid out again with nothing cut off.",
            "On a tablet held sideways, open Info: its groups sit two to a row. Upright, they stack.",
            "On the tablet, pinch, and tap + and - at the top right: the page zooms and lays itself out again. Reload: the zoom stays. Tap twice with two fingers: back to 100 %.",
            "On the tablet, type in the Crafting search: the list narrows, the keyboard stays up, and the drawer on the PC shows the same search.",
            "On the tablet, tick a blueprint on Crafting > Blueprints: it is owned in the drawer and on the Blueprint Tracker tab too.",
            "On the tablet, open Crafting > Craft, add an item and move a quality slider: the drawer's Craft tab shows the same order.",
            "Open the page on two devices at once: Devices watching on the Overlay tab says 2.",
            "Stop the overlay: the tablet says Smart Citizen cannot be reached. Start it again: the page comes back by itself.",
            "Untick Tablet view: the address goes and the tablet can no longer open the page.",
        ],
    },
    {
        "title": "4.1.0: game controls",
        "items": [
            "On the Overlay tab open Game telemetry: Enable game controls starts unticked, and is greyed out while Enable game telemetry is off. The Controls row says Requires game controls.",
            "With the overlay running tick Enable game telemetry, then Enable game controls: the Controls row gets ticked and the drawer has a new tab (three sliders). Untick it: the tab goes.",
            "In Star Citizen 5.0 turn on Game Telemetry Actions beside Game Telemetry, and sit in a powered ship: Controls shows how its gear, headlights, power and modes stand.",
            "Click Down beside Landing gear: it lights up as you press and stays lit while the gear moves. Raise the gear with your own key: the tab follows.",
            "Click each choice of Master mode and Headlights, and Off and On for Weapons, Engines and Shields: each lights up as you press, the ship does it, and you can fly on right after.",
            "Turn Weapons, Engines and Shields off: All stays On. Click Off beside All: all power goes off at once. On brings it all back.",
            "In SCM click Quantum: a line under the controls says You need to be in NAV mode. Click NAV, then Quantum: it lights up. In NAV, Combat says SCM mode.",
            "Sit in a ship that can't mine, salvage or refuel others: Mining, Salvage and Refuel aren't there. In a mining ship Mining is.",
            "In a mining ship click Mining, in SCM and in NAV: Fracture / Extract and the three modules show, and each one works. Click Mining again: its light goes out, and they go.",
            "In a salvage ship click Salvage, in SCM and in NAV: Focus, Next modifier, Gimbal, Beam spacing and Beam axis show, and each one works. Click Salvage again: its light goes out, and they go.",
            "Turn Game Telemetry Actions off in the game and click a control: a line says the game isn't taking controls and names the option to turn on.",
            "Get out of the ship: Controls has the first person controls, from Wipe visor to the emotes, and each one works. Sit down again: the ship's controls are back.",
            "Tick Tablet view, with its Enable game controls on the tablet view off: the tablet's tabs have no buttons. Tick that too: the buttons come, and each lights up as you touch it.",
            "Open the tablet page in a browser on another PC and click a control: the ship does it. Untick Enable game controls on the tablet view: the page's buttons go at once.",
            "Switch the app to German: both tick boxes, the Controls row and tab, and its messages are in German.",
        ],
    },
    {
        "title": "4.1.0: the tablet's flight tabs, on the overlay too",
        "items": [
            "With game telemetry and both game controls switches on, sit in a ship and open the tablet view: Flight shows speed, shields, fuel and, near a planet, altitude and heading, over buttons for the ship.",
            "Fly low over a planet, then up into space: near the ground Flight shows how high you are, and in space it shows the shields' total.",
            "Tap Landing gear, Headlights, VTOL and Doors open: each lights up as you touch it and the ship does it. Use your own keys: the buttons follow.",
            "On Flight, ESP, Proximity assist and Doors locked are greyed out and say (Disabled, CIG Bug) under their names. Press them: nothing happens.",
            "On Flight in SCM tap each of the Fire settings, then G-Safe and Gravity compensation: the game's own display changes with each one, and the button stays as the game has it.",
            "On Flight press Decoupled: it lights up and stays there. Press it again: its light goes out, and the ship flies coupled.",
            "On Flight in SCM, Weapons has a line for each kind of gun, with how many, Power and Ready. Take a hit from one side: that side of the shield ring drops, with its percent.",
            "On Flight tap NAV, pick a place on the Starmap and tap Engage quantum: Quantum drive shows where you are going, the time and distance left, and Spool and Calibration filling up.",
            "On Flight tap NAV: Quantum drive takes the place of Fire settings and Weapons. Tap SCM: they are back.",
            "Scan a deposit: Last scan on Mining names it, with where that mineral is found. Scan another one: the first moves to Before that.",
            "Tap Scanning at the top, then Narrower and Wider on Mining: the scan gets narrower and wider.",
            "With Auto switch on, tap Mining: Mining opens. Tap it again: Flight opens. Leave the ship: On foot opens. Pick another tab: it stays.",
            "With Auto switch on, take a hit in mining mode: Flight opens. 20 seconds after the last hit Mining is back.",
            "On foot tap Wipe visor, Flashlight and a few emotes on the On foot tab: your character does each one.",
            "Open the page on a phone, a tablet and a monitor: text and buttons are larger on the larger screen, and nothing is cut off or on top of something else.",
            "On the Overlay tab tick Enable tablet tabs on overlay: the drawer has Flight to On foot in place of Ship, Controls and Player, whose rows say Replaced by the new tabs.",
            "Untick a few of its tabs: they go from the drawer and from the tablet. Set one to Undocked and drag its window larger, wide and tall: it is laid out for each shape.",
            "In the drawer click a control, Auto switch and the gear on one of those tabs: each works, and you can fly on right after a click.",
            "Untick Enable game controls: those tabs only show how the ship stands. Tick it again: the buttons are back.",
            "Untick Enable tablet tabs on overlay: Ship, Controls and Player are back in place of those tabs.",
            "Switch the app to German: the tabs, buttons and readings are in German, on the tablet and in the drawer.",
        ],
    },
    {
        "title": "4.1.0: Overlay tab, Preview settings lined up (#721)",
        "items": [
            "Open the Overlay tab: under the Preview picture, the names of the settings line up, their boxes are one width, and Preview Overlay is at the end of the Drawer hotkey row.",
            "Untick Crafting: Show Tag Builder tags, right under it, greys out. Tick Crafting again: it is as you left it.",
            "Switch the app to German: the Preview settings still line up, and nothing is cut off.",
        ],
    },
    {
        "title": "4.0.1: easier Overlay tab and Set scan area (#656)",
        "items": [
            "Open the Overlay tab: the top says Overlay is off. Click Start Overlay with the game closed: it says Overlay is on, waiting for Star Citizen.",
            "Start Star Citizen: the top says Overlay is running. Set the game to Fullscreen and restart it: an orange line says it isn't set to Borderless.",
            "Set Auto start to With Star Citizen, then start the game: the overlay starts by itself. Close the game: it stops. With Smart Citizen starts it with the app.",
            "Scan a rock, click Set scan area and drag the box over the number: it says Found, the number and the mineral. Click Save: the next result shows there.",
            "In the Set scan area window click Auto detect while a scan number shows: the box moves onto it. Press Esc: nothing is saved.",
            "Click Reset scan area: the result goes back to the default position, and the button greys out.",
            "Click Select under Target minerals and tick Gold and Salvage: the tab names both, and both are ticked on the drawer's Minerals tab.",
            "With the overlay on, click each circle on the Preview picture: the drawer moves there, on the picture and on your screen.",
            "Click Preview Overlay with the game closed: the scan text and the drawer show while the button counts down from 10. Click it again: they go at once.",
            "With the overlay on, change Minerals to Undocked: it opens in its own window. Drag that window back onto the drawer: the list says Docked again.",
            "With Enable game telemetry off, click Requires game telemetry beside Ship Telemetry: the Game telemetry section opens.",
            "Make the window narrow: Preview moves under the other boxes, and nothing is cut off.",
            "Switch the app to German: the tab, its tooltips, the Set scan area window and the Target minerals window are in German.",
        ],
    },
    {
        "title": "4.0.1: tab order, and About, FAQ and Legal in the More menu",
        "items": [
            "In Simple mode click Switch to Advanced: it opens on Overlay. The tabs run Overlay, Enhancements, Blueprint Tracker, String Editor, Config, Log.",
            "Open the String Editor tab, then More > Switch to Simple Mode, then Switch to Advanced: the Overlay tab is open again.",
            "The More menu ends with About, FAQ and Legal. Each opens a panel on the right. Choose the same one again: the panel closes.",
            "With About open, choose More > FAQ: FAQ takes its place. Choose More > Legal: Legal does, with the Made by the Community badge at its end.",
            "Pull the Legal panel out by its title, then choose More > FAQ: Legal stays in its own window beside it.",
            "Put Legal back on the right, then More > Switch to Simple Mode: the panel goes with the tabs.",
            "With the FAQ panel open, switch the app to German: the panel's title and text, and the three entries in the More menu, are in German.",
        ],
    },
    {
        "title": "4.0.1: easier Log tab",
        "items": [
            "Open the Log tab: the card at the top says No problems, or counts the errors and warnings. Scroll to the top: the first line names this version.",
            "Click Warnings, then Errors: only those lines show. Click All: every line is back.",
            "Type a word in Search the log: only the lines with that word show. Clear the box: every line is back.",
            "Pick Errors, click Copy Log and paste it in Notepad: the whole log is there, not just the errors.",
            "Click Export to file, save the log, then click Open Logs Folder: the file is there.",
            "Scroll up in the log, open the Config tab and come back: the log is where you left it.",
            "If an error box opens, click Show Log: the Log tab opens with that error picked. Click the arrow beside it: its details open.",
            "Switch the app to German: the tab and the names in the list are in German.",
        ],
    },
    {
        "title": "4.0.1: easier Blueprint Tracker tab",
        "items": [
            "On a new install, open the Blueprint Tracker tab before generating: it shows what to do first. Click Generate Enhancements there: once it is done, the two lists take its place.",
            "The card at the top shows how many blueprints you own, as a number and a ring. Click Scan Logs for Owned Blueprints: the card shows when that scan was and how many were new.",
            "Click Apply Enhancements: the card says your [Owned] tags are in the game. Move a blueprint with a number under Missions: it says they are not in the game yet.",
            "Select two blueprints on the left and click Owned →: they are on the right, still selected, and the left list stays where it was scrolled.",
            "Double-click a blueprint in each list: it moves to the other list.",
            "Move a blueprint to the other list: Apply Owned Tags, next to Scan Logs for Owned Blueprints, turns red. Click it: it greys out, and the status bar says the tags were refreshed.",
            "Switch channel on the Config tab, then come back to the Blueprint Tracker: Apply Owned Tags is red again.",
            "Move a blueprint, click Apply Enhancements, then Apply Owned Tags: Apply Enhancements is green again after a moment, and closing does not offer Apply Now.",
            "Click the Type heading of a list, then Missions: the list sorts by the heading you clicked. Hover a blueprint: its tooltip names every mission that gives it.",
            "Pick Shield beside Type, then type a letter in the search box: both lists narrow, and the number in each list's heading is how many rows are left.",
            "Make the window narrow (about 900 px wide): the filters go on to two lines, and every button and filter can still be read in full.",
            "Switch the app to German: the tab's own words are in German. Blueprint names, types and classes stay in English.",
        ],
    },
    {
        "title": "4.0.1: the Config tab on one page",
        "items": [
            "Open the Config tab in a full size window: everything is on one page, with no scrolling. Make the window narrow: the right side moves under the left one.",
            "Set Installation to a folder without the game: the card on top turns red and offers Verify Install Location and Browse. Set it back: the card is as it was.",
            "Click Generate Enhancements, press Esc and pick Run in Background. On Config the card is blue and says why the folders, channel and language are greyed out until it is done.",
            "Point at a button or a line of text: the box with its explanation is one or a few long lines, not a small square.",
            "Click the words Minimize to Tray or Disable Tutorial instead of the box beside them: the box ticks, and another click unticks it.",
            "Turn the mouse wheel over the Channel, Language, Theme and Font size lists: the page scrolls and none of them changes.",
            "Switch the theme, then the language: the whole tab follows, the buttons still line up and no text is cut off.",
            "Portable version only: App data folder is greyed out, and pointing at it says the portable version keeps its data next to the program.",
        ],
    },
    {
        "title": "String Editor: one row for each ship, item and mission",
        "items": [
            "Open the String Editor tab: each row is a ship, an item or a mission, with its name and description, and the editor is beside the list.",
            "Search for gladius: the ship is the first row, and the word is colored in every name and description that has it.",
            "Click Ships, then uncheck everything but Modified beside Status: only the ships you changed stay. Click Clear Filters: every row is back.",
            "Make the window narrow (about 900 px wide): the filters go on to more lines, and every one is still there.",
            "Click a ship and type in the Custom Value box: the list and the preview change as you type. Click Undo, then Reset to Original: the old name is back.",
            "Click Description above the box: the ship's description is there to edit, and the preview shows it as the game does.",
            "Edit a name, wait two seconds, then end Smart Citizen in Task Manager and start it again: your edit is still there.",
            "Click a ship's star, then its # and pick a number: the preview shows its place in the in-game ship list.",
            "Click Pop Out: the editor is in a window of its own and follows the row you pick. Close it: the editor is back beside the list.",
            "Click Full Table: every text has its own row, with the search boxes under the headers and the same filters. Double-click a Custom Value cell: you can edit it there.",
        ],
    },
    {
        "title": "4.0.1: easier Enhancements tab",
        "items": [
            "Open the Enhancements tab: the categories are in two columns, and Missions, Mission Titles, Tag Builder and Favorites are closed under them. Each line shows how that section is set.",
            "Untick Journal, then open Missions and untick Cooldown: the card at the top turns amber and names both, with a dot beside each one.",
            "Untick a category and click Apply Enhancements, then tick it again: the card names only that category and offers Generate, and Apply Enhancements stays green.",
            "With Apply to game when done ticked, click Generate Enhancements: when it finishes the card is green, and the changes are in the game without clicking Apply Enhancements.",
            "Untick Apply to game when done, change a setting and generate: the button now says Apply Enhancements. Click it: the card turns green.",
            "Open Mission Titles and change Route arrow: the Preview changes with it. Close the section: its line shows the new title.",
            "Open Tag Builder and click through Components, Missiles, Ship Weapons, Commodities and Armor: each has its own settings and Preview.",
            "Change a tag and a Mission Titles setting, then click Reset to defaults in Tag Builder: the tags are back to default and Mission Titles keeps your change.",
            "Make the window narrow (about 900 px wide): the columns go under each other, and every setting is still there when you scroll.",
            "Switch the app to German: the tab and its hover texts are in German, and no text is cut off.",
            "Run the Tutorial: its Enhancements steps open Favorites, Missions and Tag Builder by themselves and point at them.",
        ],
    },
    {
        "title": "Install, What's New and Test Plan notes",
        "items": [
            "Run the installer: Windows shows Osiris DevWorks, LLC as the verified publisher, and Smart App Control does not block it.",
            "Install over 3.0.1 and start the app: once the update check is done, What's New opens with the 4.0.0 notes.",
            "In What's New, scroll the Overlay notes: five screenshots show, none wider than the window, with no broken-picture icon or stray exclamation mark.",
            "Close What's New and restart the app: it does not open again.",
            "In this Test Plan, type a note under an item and restart: it is still there, and Copy Report shows it under that item.",
            "Install a release candidate from its GitHub pre-release: the installer name, window title and About all show the RC number (e.g. v4.0.0-rc1).",
            "Install the next release candidate over it: the tour and What's New do not open again, and Copy Report names the new RC.",
        ],
    },
    {
        "title": "Smart Sync (#567)",
        "items": [
            "Two PCs, Smart Sync on both pointed at one cloud-synced folder: on A mark a blueprint Owned and edit a string. B shows both, and its Apply button turns red.",
            "Change a setting on A (e.g. Theme to Light), then restart B: B uses it.",
            "After each sync that changes B, B's backups\\smart-sync folder has a new zip.",
        ],
    },
    {
        "title": "Minimize to Tray (#577)",
        "items": [
            "Tick Minimize to Tray on the Config tab and minimise: the window goes to the tray. Start Smart Citizen again: the hidden window comes back, no second copy.",
        ],
    },
    {
        "title": "Generated text in your language (#579)",
        "items": [
            "Select German and Generate Enhancements: ship stats, mission details and journal lines in the table are in German.",
        ],
    },
    {
        "title": "Footer: Karolinger Guides (#602) and r/LowSodiumStarCitizen (#637)",
        "items": [
            "Wide window: PayPal sits mid-footer, Karolinger Guides and the subreddit at the right end, all in the Osiris logo's gold.",
            "Click the Karolinger Guides logo in the footer: karolinger.games opens in your browser.",
            "Run the Tutorial to its last step: its button says Open Karolinger Guides and opens karolinger.games too.",
            "Right of it: the community badge in the same gold, with r/LowSodiumStarCitizen and The Official Sub of Smart Citizen beside it. Click it: the subreddit opens.",
            "Make the window narrow (about 900 px wide): the two lines of text go and the badge stays. Widen it again: the text comes back.",
        ],
    },
    {
        "title": "[BP Complete] mission tag",
        "items": [
            "Generate with Missions ticked, own every blueprint a mission rewards, then Apply: in game that mission's title reads [BP Complete] in place of [BP].",
        ],
    },
    {
        "title": "CSV export and import (#565)",
        "items": [
            "Filter the String Editor to Missions, then More > Export CSV: the saved file holds only the missions that showed, in the same order.",
            "Open the CSV in Excel: accents and other scripts show right.",
            "Fill in Custom Value on a few rows, save as CSV, then More > Import CSV: those rows show Modified.",
        ],
    },
    {
        "title": "Mission ships and cooldowns (#620)",
        "items": [
            "Upgrade from 3.0.x and start the app: it asks to extract DataForge again. Say Yes and let it generate.",
            "Find an Eckhart Ship Ambush (Medium): Hostiles lists ships by name, one heading per variant.",
            "Find Stand Our Ground (Headhunters, Very Hard): each variant's groups read Wave 1, Wave 2, ..., one line each.",
            "Enhancements tab: open Missions, change Ships per type (beside Hostiles) to 4, then All, and generate: big ship lists shorten, then list every ship.",
            "Mission details carry a Cooldown line, e.g. 15 min, or None.",
            "Find Crash some ships (Headhunters, Medium): a Regions block after the flavour text, e.g. Pyro Region B: Bloom; Orbituary, Starlight Service Station.",
            "Find a CFP security patrol: it lists Ace Pilots (5% chance) and its title reads [ACE?].",
        ],
    },
    {
        "title": "Overlay before generating (#627)",
        "items": [
            "After More > Clear Cache, answer No to the Extract from Data.p4k prompt, then click Start Overlay: it starts with no message box.",
            "Open the drawer's Minerals tab: a note says to use Extract from Data.p4k on the Config tab. Click that button: the list fills.",
            "Keep the overlay running and generate with Missions and Commodities ticked: Blueprints and Crafting (Search and Craft) fill in, with no restart.",
        ],
    },
    {
        "title": "Overlay: game's monitor (#573) and Simple mode button",
        "items": [
            "Game on your second monitor: start the overlay. The drawer docks on the game's screen and a rock scan still reads.",
            "In Simple mode, click Start Overlay: the overlay starts and the button reads Stop Overlay.",
        ],
    },
    {
        "title": "Overlay: Thrust gauge is no scan (#650)",
        "items": [
            "Prospector with the overlay on: switch to mining and fire at a rock. No Salvage or FPS label shows under the Thrust gauge's 000, and a rock scan still reads.",
        ],
    },
    {
        "title": "Overlay: new tabs off by default",
        "items": [
            "Install over 3.0.1, start the overlay: the drawer shows Minerals and Crafting only. Item Finder, Commodity, Ship Telemetry, Player Telemetry and Info are unticked.",
            "Overlay tab: tick Item Finder and Commodity. Their tabs appear in the running drawer at once. Restart: they are still ticked.",
            "Tick Enable game telemetry: Ship Telemetry, Player Telemetry and Info tick themselves and their tabs appear. Untick Ship Telemetry: only its tab goes.",
        ],
    },
    {
        "title": "Overlay: Blueprints and Craft tabs in Crafting",
        "items": [
            "Overlay tab: Crafting is the only switch for it. The drawer's Crafting tab shows Blueprints, Search and Craft under its search box, the open one filled in the accent colour.",
            "The drawer has no Blueprints or Order tab of its own any more.",
            "Type a blueprint on Blueprints, a mineral on Search and an item on Craft, then switch between them: each tab still has its own text and results.",
            "Blueprints tab: tick an item owned. The Blueprint Tracker tab shows it owned too.",
            "Untick Crafting: the Crafting tab goes from the drawer, with all three inside it.",
            "Drag the Crafting tab off the drawer: its window has Blueprints, Search and Craft. Put it back: all three are in the drawer again.",
            "Extract DataForge, then generate with Commodities ticked. Crafting > Craft: type an item in the search box and click it. It shows as a line, and the Order summary lists its materials.",
            "Open a line: each slot shows its material and amount. Drag a quality slider: the stat bonuses change.",
            "Compare one blueprint with RK Crafting Central: same materials, amounts and stat bonuses at the same qualities.",
            "Click Copy, then paste in Discord: the order and its materials.",
            "Watch minerals: the Minerals tab ticks the order's minerals.",
            "Type a name, click Save, then New order. Pick the name under Saved orders and click Load: the order comes back.",
            "Untick Snap to ore qualities: the slider takes any quality, e.g. Q 650. Tick it again: each slider snaps back to a tier.",
        ],
    },
    {
        "title": "Overlay: Item Search (#606, #633)",
        "items": [
            "Open the magnifying glass tab and type an item (e.g. P4-AR): matches show. Expand one: its shops are grouped by star system, cheapest first.",
            "Type cutlass: the Cutlass ships show among the items. Expand Cutlass Black: it opens to Buy and Rent, 1 day, each by star system.",
            "Hover a shop or a ship: the tooltip shows the full place and price (a ship's says Ship, with buy and rent prices).",
        ],
    },
    {
        "title": "Overlay: Commodity tab (#630)",
        "items": [
            "Open the two-arrows tab with the box empty: Best routes for all commodities show, each row starting with its commodity's name.",
            "Type Laranite: Best routes, Buy at and Sell at list places with an aUEC price.",
            "Set I'm at to a station, then pick Trip: Trip and Route fill in within a few seconds and routes sort by Trip, shortest first.",
            "Pick Route: routes sort by Route length, shortest first, with an arrow on the Route header. Profit puts the arrow back on aUEC.",
            "Pick a ship and type a wallet: Affordable Hold sizes the routes to what you can buy, Full Hold to the whole hold.",
        ],
    },
    {
        "title": "Overlay: detached tabs and layouts (#631)",
        "items": [
            "Drag a tab off the drawer: letting go opens it in its own window and the tab leaves the drawer.",
            "On the game's screen the window is see-through and on top, and shots pass through it. Hold F: its search and lists take clicks.",
            "Drag the window's title back onto the drawer: the section goes back to its place in the drawer.",
            "Detach three tabs. On the drawer's Layouts tab click Tile, then Single column: the windows line up.",
            "Save a layout as Mining, move the windows, then click Mining: they jump back. Restart: the detached windows come back where you left them.",
            "Drag a detached tab to another monitor and click the button left of its X: it fills that screen. Esc puts it back.",
            "With Star Citizen closed, the full screen button works on your main monitor too. With the game running it is greyed out on the game's screen, and a click says why.",
            "Overlay tab: untick Layouts (hover it: a tooltip says what it is). The drawer's Layouts tab goes away at once. Tick it: it is back last (#646).",
        ],
    },
    {
        "title": "Overlay: Tag Builder tags (#632) and transparency (#634)",
        "items": [
            "Generate with Components ticked, start the overlay: Blueprints shows components with their tag, e.g. [MIL-S2-A] Bracer. Type s2: every size 2 component is listed.",
            "Overlay tab: untick Show Tag Builder tags. The drawer shows bare names at once.",
            "Drag Transparency to 80%, then 0%: the drawer and a detached tab fade and fill as you drag. Text and icons stay sharp.",
        ],
    },
    {
        "title": "Overlay: selected drawer tab",
        "items": [
            "Start the overlay and click each drawer tab in turn: the open tab fills solid in the accent colour with a dark icon, the others stay dark. Try it with the drawer on the left, right, top and bottom.",
        ],
    },
    {
        "title": "Overlay: Ship, Player and Info tabs (#636)",
        "items": [
            "Enable game telemetry off, tick Ship and Player Telemetry and Info, start the overlay: Ship and Player say telemetry is off and how to turn it on. Info shows channel, language, data ages.",
            "Turn Enable game telemetry on: each installed channel's user.cfg gets three telemetry lines. Turn it off: the three lines are gone.",
            "With Star Citizen closed and Enable game telemetry on, start the overlay: the Overlay tab and the Info tab say Waiting for the game, never Reader missing (#644).",
            "Restart Star Citizen with it on and get in a ship: within a few seconds Ship shows the ship, mode, speed, shields, hull and fuel.",
            "Get out of the ship: Player shows your wallet, location and vitals. Info shows game state, FPS, ping and shard.",
            "Open the Commodity tab with telemetry live: Ship and Wallet fill in by themselves.",
            "Start Star Citizen with Enable game telemetry off, then turn it on and start the overlay: after about 90 seconds Ship says the game is not sending telemetry.",
        ],
    },
    {
        "title": "Overlay: Star Citizen 5.0 telemetry and passphrase",
        "items": [
            "In 5.0 turn on Game Telemetry in the game's options. With Enable game telemetry on, the Overlay tab says Connected and that the passphrase came from your game profile.",
            "Press Regenerate in the game's FOIP options: the tabs go quiet for a moment, then read again by themselves.",
            "Paste a wrong passphrase on a channel whose profile has none: the Overlay tab says Wrong passphrase and shows the paste box. Paste the right one: it reads again within seconds.",
            "Player tab: your character name and what you are doing (FLIGHT, MINING...) show at the top.",
            "Player tab: stand in a space station and Gravity reads 1.00 G.",
            "Track a contract: Player shows its title, giver, current objective, objectives done and time left. Untrack it: the group goes.",
            "During a quantum jump the Ship tab shows the destination, Arrives in, Distance left and Spool and Calibration bars. It goes after the jump.",
            "With FOIP Debug Info on, Info shows ms a frame, GPU and video memory, packet loss and server hitches. With it off, a tip says to turn it on.",
            "Stand at a trade terminal (e.g. Area18 TDD): the Commodity tab's I'm at fills in by itself, tagged telemetry.",
            "Switch the app to German: the new rows, the paste box, the hint and the messages are in German.",
        ],
    },
    {
        "title": "Overlay: choose readings on Ship, Player and Info",
        "items": [
            "Start the overlay with Ship, Player and Info on: each tab has a gear at its top right, and everything shows as before.",
            "Click the gear on Ship: a list opens under it with a box per group. Untick Power: the Power group goes from the tab at once.",
            "Open Levels in that list and untick only Boost: the Boost bar goes, Hull and fuel stay, and the Levels box shows half ticked.",
            "Click away from the list: it closes. Restart the app and the overlay: Boost and Power are still hidden.",
            "Drag Player out to its own window, open its gear and untick Wallet: the wallet goes in the detached window too.",
            "On the Overlay tab click the gear beside Ship Telemetry: a window with a tab each for Ship, Player and Info opens, with Boost, Power and Wallet unticked.",
            "In that window untick World clock on the Info tab: the drawer's Info tab drops the clock at once.",
            "Untick every reading on a tab: it says every reading is hidden and to use the gear. Show all brings them all back.",
            "Switch the app to German: the gear's tooltip, the lists, Select readings and Show all are in German.",
        ],
    },
    {
        "title": "Overlay: world clock and Executive Hangar timer",
        "items": [
            "Tick Info, start the overlay and open the Info tab with telemetry off: World clock and Executive Hangars show at the top, and the seconds count down.",
            "The big local time matches the Windows clock. Switch Windows between 12 and 24 hour time and restart: the times follow it.",
            "Each city's time and UTC offset match a world clock site (e.g. time.is), Sydney and Los Angeles included.",
            "Executive Hangars says Open or Closed, the countdown, the times and the five lights match exec.xyxyll.com at the same moment.",
            "Synced says exec.xyxyll.com and how long ago. Disconnect the network, delete exec_hangar.json from the channel's cache folder and restart: the timer still runs and Synced says built-in times.",
            "Switch the app's language: the headings, regions, cities and hangar rows are in that language.",
        ],
    },
    {
        "title": "README badges (#601)",
        "items": [
            "Open the README on GitHub: a row of five badges sits under the title (Windows, Linux (Wine), version, license, VirusTotal).",
            "After the 4.0.0 release is published: the version badge reads v4.0.0 and the VirusTotal badge opens the 4.0.0 installer's scan.",
        ],
    },
    {
        "title": "Overlay: Blueprints filters (#653)",
        "items": [
            "Open the overlay's Crafting > Blueprints: a Filters button sits right of Owned only, and the dropdowns are hidden.",
            "Click Filters: Mission, Type, Class, Size and Grade show, all at Any. Pick Type Shield: only shields are listed.",
            "Also pick a Size, then close Filters: the button reads Filters (2) and stays lit, and the list stays filtered.",
            "With a filter set, tick Owned only and type in the search box: all three narrow the list together.",
            "Restart the app and open Blueprints: Filters is closed and every filter is back at Any.",
        ],
    },
    {
        "title": "Overlay: nearest shops in Item Search (#652)",
        "items": [
            "Open Item Search with Enable game telemetry off and I'm at empty: Nearest is greyed, and the line under it says how to set where you are.",
            "Set I'm at on the Commodity tab to Area 18, back to Item Search: the line says From ... Area 18, from I'm at. Click Nearest.",
            "Search P8-SC and open it: one list, nearest first. Area 18 shops say Here, others show Gm a moment later. Restart the app: Nearest is still picked.",
            "With telemetry on in game, land at another city: the line says from the game, and the list reorders around the new place.",
            "Click Cheapest: the list goes back to star systems, cheapest first. Search a ship on Nearest: Buy and Rent each list nearest first.",
        ],
    },
    {
        "title": "Overlay: Commodity tab Prices view",
        "items": [
            "Open the Commodity tab: a Show row with Routes and Prices sits under the box, Routes lit. The list is today's Best routes.",
            "Click Prices with the box empty: Buy at and Sell at list every commodity once, A to Z, each with a price. Sort is greyed.",
            "Type gold: both lists narrow to Gold and Gold (Ore). Type Gold in full: Gold's whole Buy at and Sell at lists show.",
            "Set I'm at: the Trip column fills with Gm from you. Restart the app: the tab still shows Prices.",
        ],
    },
    {
        "title": "Tag Builder: max craft-usage codes (#661)",
        "items": [
            "Open Enhancements > Tag Builder > Commodities: Max craft-usage codes sits under Craft-usage separator, set to 4.",
            "Tick Used To Craft. Pick 2: the preview shows two codes then +4. Pick All: six codes show, no +.",
            "Pick 2, Generate and Apply. In game, tractor a resource crate: the name ends in [..|..|+N] and [AVG ...Q] shows.",
            "Restart the app: Commodities still shows 2.",
        ],
    },
    {
        "title": "Main window opens on the monitor it was closed on",
        "items": [
            "With two or more monitors, close the app on one that is not the primary. Start it again: it opens there, at the same size.",
            "Close the app on a second monitor, then change the monitors' order (Display settings, or swap their ports). Start it: it opens on that monitor.",
            "Close the app on a monitor, then turn that monitor off or unplug it. Start the app: it opens on the primary monitor.",
            "In Advanced, More > Reset Window Proportions, then restart: it opens maximized on the primary, never reaching onto the next monitor first.",
        ],
    },
    {
        "title": "4.1.0: Undocked tabs scale with their window",
        "items": [
            "On the Overlay tab set Ship to Undocked and tick Scale tabs with window size when undocked. Drag its window larger: text, bars and shield ring grow with it.",
            "Make that window wide, then tall: its groups sit side by side when it is wide and under each other when it is tall, and nothing is cut off.",
            "Undock Minerals, Crafting and Commodity and make each window large: the text grows and the lists use more columns. Nothing overlaps.",
            "Drag an undocked tab back onto the drawer: it looks as it did before. The docked drawer never changes size.",
            "Untick it: every undocked tab goes back to the drawer's size at once. Restart: the tick is as you left it.",
            "With it ticked, open Info on the tablet view: it fills the screen. Turn the tablet: it is laid out again.",
        ],
    },
    {
        "title": "4.1.0: Overlay themes and Follow my ship (#715)",
        "items": [
            "On the Overlay tab, Overlay theme says Same as app. Start the overlay: the drawer looks as before, and the scan text takes the app theme's colours.",
            "Pick Drake: the Preview picture turns red and dark, with the drawer open on Ship and Drake's logo at its top.",
            "Start the overlay with Drake: the drawer, its detached tabs and the scan text are in Drake's colours.",
            "With Drake, sit in a ship and open the drawer's Ship tab: the Drake logo and name are at its top, and the headings and text tabs use Drake's font.",
            "Pick Argo and open the Ship tab: its logo is no wider than Drake's. The Info tab has no logo.",
            "Try MISC, RSI and Esperia: each changes the colours, the heading font and the Ship tab logo. The main window keeps its own theme.",
            "Watch a mineral and scan it with a maker theme on: the alert colour and the flash look the same as in the app's theme.",
            "Turn on game telemetry and tick Follow my ship. Sit in a Drake ship: the overlay turns Drake, with Drake's logo on the Ship tab.",
            "Get out of the seat: the overlay takes the Not in a ship theme. Set Not in a ship to ODW: on foot it is ODW.",
            "Sit in a Banu or Mirai ship with Follow my ship on: the overlay uses the Not in a ship theme.",
            "Restart the app: Overlay theme, Follow my ship and Not in a ship are as you left them.",
            "Switch the app to German: the three theme rows and their tooltips are in German, and the maker names stay as they are.",
        ],
    },    {
        "title": "4.1.0: Ship top views in the shield display",
        "items": [
            "Turn on game telemetry and sit in a Cutlass Black: the Ship tab shows a big shield ring under the speed, with the Cutlass seen from above inside it, nose up.",
            "Each shield face shows its percent beside its arc. Take shield hits on one side: that arc fades, turns yellow under 50 % and red under 25 %, and its percent follows.",
            "Full shields are blue in every overlay theme: try Drake, Aegis and Same as app.",
            "Sit in three or four other ships, a small one and a big one among them: each shows its own top view.",
            "Sit in a ship with no picture (a new one, or a ground vehicle): the ring shows an arrow instead, and nothing breaks.",
            "Untick Shield faces in the Ship tab's gear: the ring and the ship go away. Tick it again and they come back.",
            "Make the drawer narrow: the ring gets smaller and the side percents still fit.",
            "Open Flight on a tablet: the shield arcs use the same colours as the overlay.",
            "On a tablet, in a ship with four shields such as an RSI Galaxy: on Flight, all four percents are clear of the ring.",
            "Open More > Legal: Bundled Third-Party Software lists Ship top views with the Starjump Fleetviewer credit. Switch to Spanish: the Legal page has it too.",
            "Open More > About: under the bundled tools it says the overlay's ship pictures come from Starjump Fleetviewer, and the link opens hangar.link/fleet/canvas. Switch to German: About has it too.",
        ],
    },
    {
        "title": "Export and Import Settings: what belongs to one PC (#747)",
        "items": [
            "Turn on game telemetry, game controls and the tablet view, undock a tab, save a layout, set a scan area and save a crafting order. Then use Export Settings.",
            "Unzip a fresh portable and use Import Settings: the box lists three groups, all ticked, and the number of saved crafting orders. Choose Yes, then Restart Now.",
            "After the restart the three switches are on, the undocked tab, the layout and the scan area are back, and the crafting order is listed on Craft.",
            "On another fresh portable, import the same file with every group unticked: telemetry, game controls and the tablet view stay off, and no tab is undocked.",
            "Import a backup made with 4.0.1: the box looks as it always did, with nothing to tick.",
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

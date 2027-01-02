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
# doc. This plan covers Smart Citizen 4.1.0's new features only (over its 4.0.1
# base). Bug fixes and regression checks belong in tests/, not here.
#
# Keep each item under ~190 characters. tests/test_test_plan.py chunks the
# submitted report at a 200-char limit and asserts every line survives intact,
# so a longer item fails that test rather than just wrapping awkwardly.
TEST_SECTIONS: list[dict] = [
    {
        "title": "5.0.0: Turn features on and off",
        "items": [
            "Open Config: a Features box under the card lists Overlay, Safe Citizen, Localization Enhancements, Blueprint Tracker and String Editor, all ticked.",
            "Untick Blueprint Tracker: its tab goes at once. Tick it again: the tab and your owned blueprints are back as they were.",
            "Untick Overlay while it runs: it stops, its tab and the Start Overlay buttons go, and Auto start With Smart Citizen or With Star Citizen starts nothing.",
            "Untick Safe Citizen with it on: no voice alert or interdiction pop-up. Tick it again: it works as before, with its own settings kept.",
            "Untick String Editor and press Apply Enhancements: the game shows none of your own edits. Tick it again and apply: they are back, and user.ini still has them.",
            "Untick Localization Enhancements, Generate and apply: the game has no extra stats or mission details, and the Blueprint Tracker and the overlay's crafting lists still fill.",
            "Untick both Localization Enhancements and String Editor: the Apply Enhancements button goes, on the toolbar and on the Simple page.",
            "Switch to Simple: the same switches show as ticks under the buttons, set as on Config, and a change there shows on Config.",
            "Turn some off and restart Smart Citizen: the same ones are still off.",
            "Turn one off, Export Settings, turn it on, Import Settings: it is off again.",
            "With some off, start the Tutorial: it skips the steps for what is off.",
        ],
    },
    {
        "title": "5.0.0: Minerals grouped by what mines them (#682)",
        "items": [
            "Open the overlay drawer's Minerals tab: the list has three blue headings, Ship Mineable, ROC/GEO Mineable and Hand Mineable, and ends with Salvage in blue.",
            "Caranite is under both ROC/GEO Mineable and Hand Mineable. Ship minerals, those two headings and Salvage have a tick box, the single gems don't.",
            "Click Ship Mineable: its minerals fold away. Click it again: they come back, and one you had open is still open.",
            "Fold Ship Mineable, then search Daymar: each group shows what was found. Clear the search: Ship Mineable is still folded.",
            "Undock Minerals and make its window wide: the groups run over several columns and still fold. On the tablet, a tap on a heading folds it too.",
            "Tick Hand Mineable: the group doesn't fold, and Target minerals on the Overlay tab names it too. Scan a hand mineable deposit: the scan alerts you.",
        ],
    },
    {
        "title": "5.0.0: Safe Citizen",
        "items": [
            "Open the new Safe Citizen tab (after Overlay): it shows a card, Escape, Voice and Alerts boxes. Turn Safe Citizen on with the card's button.",
            "Press Voice Test: UK Female (the default) says the beep and \"Interdiction. Act now.\" once. Pick each other voice and test it.",
            "Press the card's Test alert: a red glowing alert shows top centre with Exit Quantum, Noise and Power Off and your keys; each step ticks green in turn.",
            "After the steps the combat advisor shows its 4 lines with a countdown bar and closes after 30 s. Set 15 s, test again: it closes after 15 s.",
            "Turn Tablet view on and start the overlay, open it on a tablet, press Test alert: the tablet pops up the steps with Exit Quantum and Power Off buttons.",
            "Change a key in game (Exit Quantum to Left Alt+B), restart Smart Citizen, press Test alert: the PC alert shows Left Alt + B.",
            "Enable game telemetry, fly in quantum and press the tablet's Exit Quantum: the ship drops out, then fire noise: the step moves on. Power Off turns the ship off.",
            "In a fight with Shields and Hull on: a hit is called once, then each ticked stage. A quadrant-shield ship names the face (fore, aft, port, starboard).",
            "Get a missile lock with the Missile alert on Every 3 s: the call repeats with 3 s of quiet between, and stops when the lock ends.",
            "Pick No voice: Voice Test is greyed out and no alert speaks, but Test alert still shows the pop-ups.",
            "The Voice box has a Volume row with a slider (100% to start). Drag it to 30% and let go: the Test line plays quieter. Restart: it is still 30%.",
            "Set Volume to 0%: no alert speaks, but Test alert still shows the pop-ups. Pick No voice: the Volume slider greys out with Test.",
            "With Faults on, switch to NAV mode: no weapons fault is spoken. Switch to SCM: no quantum fault is spoken. Nothing is said while the ship spools, or for 5 s after.",
            "Power the ship off, then on again: no fault is spoken while it powers down or wakes up, nor for 5 s after. A light still lit after that is spoken.",
            "Switch off coolers (or shields, or the whole ship) in the power panel: no fault is spoken for them, and switching shields off says no Shields hit or Shields down.",
            "Switch them back on: nothing is said while they charge.",
            "Sit in a turret as a gunner: you hear shields, hull, oxygen and health, but no missile, fault, fuel, quantum or interdiction call.",
            "In an engineering seat (crew) you also hear faults. In the pilot seat you hear every alert.",
        ],
    },
    {
        "title": "5.0.0: Citizen Guard",
        "items": [
            "Open the new Citizen Guard tab (after Safe Citizen): it is off. Press Turn on: the I understand box shows its four points; press I understand and it turns on.",
            "In user.cfg set grpc.client.server.external=1, wait a few seconds: the Exposure check shows a warning. Press Fix: the window says what changes; OK sets it back to 0.",
            "Turn on Game Telemetry Actions with no tablet or game controls in use: an Actions warning shows. Turn off… explains it; Keep it on silences it until something changes.",
            "With Citizen Guard on, edit user.cfg to turn Actions on yourself: a red alert and an incident appear. Press It was me on the tab: the warning goes away.",
            "Connect a program you have not trusted to the telemetry port (any gRPC test tool): an amber alert and the voice line. Programs lists it; Trust it, reconnect: no alert.",
            "In Programs, Close program on the untrusted tool asks first, then closes it. Smart Citizen, StarDeck, Wingman AI and the game have no Close button.",
            "With telemetry on, in flight: power off with your own key, and Eject with yours: no incident. Power off from a tablet button: no incident, logged as Smart Citizen's.",
            "Press Ctrl+Alt+C in game: a clip of the last 30 s saves to incidents\\Clips. Set 15 s, press again: the new clip is about 15 s. Plays in Windows' player.",
            "Incidents (N) opens the list with the disclaimer on top. Each incident has report.txt, telemetry.json and clip.mp4; Copy report, Play clip and Delete work.",
            "Turn Citizen Guard off in the Config tab's Features box: its tab hides and nothing watches. Turn it back on: the tab, settings and incidents are still there.",
        ],
    },
    {
        "title": "5.0.0: Safe Citizen reads the interdiction warning",
        "items": [
            "On the Safe Citizen tab, the Watch for interdiction row has a Set area button. Untick Watch: the button greys out.",
            "Press Set area: a box shows over the game's screen, top centre. Drag it, resize it by an edge, press Save, then Set area again: the box is where you left it.",
            "In the Set area box, over orange HUD text the line says Reads: and the text. Press Reset to default: the box goes back. Esc closes it with nothing saved.",
            "Get interdicted (a Mantis snare or a Quantum Snare mission): within a second or two of WARNING: QUANTUM INTERDICTION ALERT the escape alert and voice start.",
            "While the warning stays up after the steps and the advisor, the escape does not start again. Leave the snare, get interdicted again later: it starts again.",
            "Walk around on foot with telemetry on: nothing is read and the escape never starts. Fly in quantum with no snare: no false alert.",
            "With the game in French (Config tab language), get interdicted: the French warning starts the escape too.",
        ],
    },
    {
        "title": "5.0.0: Safe Citizen shows your helmet key",
        "items": [
            "With Safe Citizen and telemetry on, step out of your ship into space: a red Air not breathable pop-up shows at the top with Put your helmet on and Left Alt + H.",
            "Stay out in space: the Air not breathable pop-up closes by itself after 10 seconds, and comes back only after you have been in breathable air again.",
            "Get back into air you can breathe: the pop-up closes by itself. Let your oxygen fall to the Oxygen level: an Oxygen low pop-up shows, and closes once it is back above.",
            "Bind Equip Helmet (Toggle) to another key in the game, restart Smart Citizen: the pop-up shows your key.",
            "With Tablet view on, the tablet shows the same pop-up with the key and no button to press. Untick Steps on tablets: the tablet shows nothing.",
            "Untick Keys on this screen: the PC pop-up shows without the key. Turn off the Oxygen and air alert: no helmet pop-up anywhere.",
            "Press Test alert while the helmet pop-up is up: the escape shows instead, and the helmet pop-up comes back after it.",
        ],
    },
    {
        "title": "5.0.0: Overlay screen (#680)",
        "items": [
            "With two or more monitors, start the overlay and set Overlay screen to another monitor: the drawer moves there at once, to the position picked in the Preview.",
            "With the drawer on another monitor, scan a rock: the result still shows below the scan number in game.",
            "Close Smart Citizen, open it and start the overlay: the drawer is on the monitor you selected.",
            "Unplug that monitor or turn it off in Windows: the drawer moves to the game's screen. Connect it again: the drawer goes back.",
            "Set Overlay screen to Game's screen: the drawer goes back to the screen Star Citizen is on.",
        ],
    },
    {
        "title": "5.0.0: Small fixes in the overlay",
        "items": [
            "Pick the last choice of a drop-down, in the app and in the overlay, and open it again: the list is under its box, and the choice stays marked while the mouse is on another row.",
            "On Flight, Mining, Salvage and On foot the gear is at the bottom right. Click it: the list of readings opens.",
            "With telemetry on, fly low and land: Flight shows 0 m above ground once the ship has landed.",
            "The Info tab shows the language with a capital, for example English.",
        ],
    },
    {
        "title": "5.0.0: Plan ahead on the Commodity tab",
        "items": [
            "With telemetry on in game, type another place in Location: Auto fill unticks on that line only, and the trips are measured from there.",
            "Tick Auto fill again: Location is back where you are in game. Untick it: your own place is back.",
            "Pick Prices, then Name, Price and Trip: the list goes A to Z, by price, and nearest first. There is no Route column.",
            "Click each Sort button on Routes and on Prices: the headings stay in place, and only the arrow moves. The distances say Gm.",
            "Open Item Search with telemetry on and Star Citizen closed: the line under the sort says it is waiting for the game.",
        ],
    },
    {
        "title": "5.0.0: Transparency up to 100%",
        "items": [
            "Drag Transparency on the overlay's Settings tab: the overlay fades as you drag, and the slider on the app's Overlay tab moves with it.",
            "Drag Overlay height and Overlay width: both tabs' sliders move together.",
            "Set Transparency to 100%: the background and the cards are gone and the text stays sharp. A click there does not go through to the game.",
        ],
    },
    {
        "title": "5.0.0: Cards in the overlay",
        "items": [
            "Start the overlay and open every tab: what belongs together is in a card of its own, with thin lines between its rows, and nothing is cut off.",
            "On Craft click the words Owned only: it ticks. On Blueprints click a blueprint's name, then the box at the end of its row: only the box ticks it.",
            "Click the gear at the bottom of Ship, Player and Info: the list opens in the tab. Untick a reading and it goes. Click the gear again: the list closes.",
            "In landscape click the same gear: the list opens in a window of its own, and a click beside it closes it.",
            "In the Resolver's loadout change the ship from Argo MOLE to MISC Prospector: nothing of the taller card is left behind.",
            "Undock a few tabs and make their windows larger, with Scale tabs with window size when undocked off, then on: the cards fill the window, and with it on they grow.",
            "Pick Light and then a ship maker's theme under Overlay theme: the cards, ticks and buttons take its colors, and all text is easy to read.",
            "Open each tab on a tablet and turn it: its cards are beside each other when it lies down and under each other when it stands, and nothing is cut off.",
        ],
    },
    {
        "title": "5.0.0: Landscape (#780)",
        "items": [
            "On the Overlay tab click the top center circle: Landscape is not ticked and the drawer is upright. Tick it: the Preview picture and the running drawer open wide and low.",
            "Open each tab in landscape: everything on it shows and nothing is cut off.",
            "Click the circle of a corner: the drawer opens wide and low from that corner and its tabs start there. At middle left and middle right it is upright and Landscape is greyed out.",
            "Move Overlay height and Overlay width with Landscape on, then untick it: the drawer has its old size again. Each keeps its own, and so does Reset.",
            "Tick and untick Landscape in the drawer's Settings tab, under Appearance: the drawer turns at once, and the Overlay tab shows it too.",
            "Drag a tab off the landscape drawer: its window is as before. Put it back: it is wide and low again.",
        ],
    },
    {
        "title": "5.0.0: Overlay height and width",
        "items": [
            "Start the overlay and open a tab. Move Overlay height and Overlay width on the Overlay tab: the drawer and the Preview picture follow as you drag.",
            "Dock the drawer at the top center and set another height, then pick a side again: each keeps its own height.",
            "Change both in the drawer's Settings tab, under Appearance: the drawer changes when you let go, and the Overlay tab shows it too.",
            "Close Smart Citizen and open it again: the drawer opens at the size you set.",
            "Change both sliders and click Reset: the drawer goes back to its default size, and Reset is greyed out.",
        ],
    },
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
            "Open More > What's New: the title and a Close button sit above the notes, only the notes scroll, and Close shuts it.",
            "Open More > What's New: the holiday banner spans the window under the title, with the same cyan line and gap above and below it.",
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
        "title": "4.1.0: easier Overlay tab and Set scan area (#656)",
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
        "title": "4.1.0: tab order, and About, FAQ and Legal in the More menu",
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
        "title": "4.1.0: easier Log tab",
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
        "title": "4.1.0: easier Blueprint Tracker tab",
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
        "title": "4.1.0: the Config tab on one page",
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
        "title": "4.1.0: String Editor: one row for each ship, item and mission",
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
        "title": "4.1.0: easier Enhancements tab",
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
        "title": "4.1.0: Overlay: nearest shops in Item Search (#652)",
        "items": [
            "Open Item Finder with Enable game telemetry off and Location empty: Nearest is greyed, and the line under it says how to set where you are.",
            "Set Location on the Commodity tab to Area 18, back to Item Finder: the line says From ... Area 18, from Location. Click Nearest.",
            "Search P8-SC and open it: one list, nearest first. Area 18 shops say Here, others show Gm a moment later. Restart the app: Nearest is still picked.",
            "With telemetry on in game, land at another city: the line says from the game, and the list reorders around the new place.",
            "Click Cheapest: the list goes back to star systems, cheapest first. Search a ship on Nearest: Buy and Rent each list nearest first.",
        ],
    },
    {
        "title": "4.1.0: new DataForge tools (#726)",
        "items": [
            "On Star Citizen 5.0, Extract DataForge from P4K and then Generate Enhancements: the Log tab has no Trimmed ftl_careerboard.xml line.",
            "The same run finishes faster than on 4.0.1, and the mission texts are the same as before.",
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
        "title": "5.0.0: Mining Resolver sub-tab",
        "items": [
            "Open the overlay drawer's Minerals tab: it has two sub-tabs, Scan and Resolver. Scan has the mineral list.",
            "Open Resolver with nothing typed: it asks for the rock's mass and resistance. Only the three rock boxes take typing; hold F in game and nothing types into them.",
            "In a Prospector, type a scanned rock's mass and resistance: it says Breaks or Can't break, the bar shows Need and Have, and the head icon pulses green if needed, red if not.",
            "Try a rock you know you can't break with the stock Arbor: it says Can't break with a hint. Pick Sabir under Gadget: the power needed drops.",
            "With game telemetry on, sit in a MOLE: the ship turns to Argo MOLE by itself with three heads. On a small rock only one head pulses green and it says fire 1 of 3 heads.",
            "Click Change and pick other lasers and modules: the verdict updates and the ship line says Your loadout. Restart the app: your loadout and the rock are still there.",
            "Put an active module (Surge, Brandt...) on a head and untick Count active modules as on: the power goes down. Reset to stock puts the ship's own lasers back.",
            "Compare a few rocks against another mining calculator you trust: the verdict should agree.",
            "Switch to German: the Resolver tab's texts are German, and part names follow the game's German names where the German file has them.",
        ],
    },
    {
        "title": "5.0.0: Battlestations link for the Resolver",
        "items": [
            "Overlay tab: open the Battlestations box. It says Not linked, with a Link account button.",
            "Click Link account: Battlestations opens in your browser. Sign in with Discord and press Allow. The tab says you can close it, and the app says Linked as your name.",
            "Try again and press Cancel on Battlestations: the app says nothing was linked. Click Link account, then the app's Cancel: it stops waiting.",
            "Save a mining laser and module for your Prospector in Battlestations. In the Resolver, the ship line shows them with Your Battlestations loadout.",
            "Click Change and pick another laser: it says Your loadout. Use Battlestations loadout puts the saved one back.",
            "Mark that laser Crafted in Battlestations with its slot qualities. Back in the Resolver, its power under the head icon is higher than the stock laser's, by the same share Battlestations shows.",
            "Restart the app: it is still linked. Export Settings: the zip holds no battlestations entries.",
            "Unlink in the app: it says Not linked and Linked Apps on the website no longer lists Smart Citizen. The Resolver goes back to stock.",
            "Link again, then remove the link on the website and open the Resolver on another ship: the app says the link was removed.",
        ],
    },
    {
        "title": "5.0.0: Settings tab in the overlay",
        "items": [
            "Tick Settings under Overlay drawer on the Overlay tab and start the overlay. A gear is the drawer's last tab.",
            "Each tab there has the same name as on the Overlay tab, such as Item Finder and Ship Telemetry. Point at the drawer's tabs: they say the same.",
            "Safe Citizen is above Appearance, which is the last section.",
            "In Settings, turn a tab off and on. The drawer and the Overlay tab both follow at once.",
            "Change the theme, transparency, drawer position and scan text size there. Each applies at once.",
            "Turn every other tab off. The drawer stays, with only Settings.",
            "In game, click Set scan area… there, move the box and save. You're back in the game, not in Smart Citizen.",
            "In Settings, open Safe Citizen and move Volume. Let go: the test line plays at that volume, and the Safe Citizen tab shows the same one.",
            "Turn Safe Citizen off under Features in Config. Its section leaves the overlay's Settings tab. Turn it on again: it is back with the same settings.",
        ],
    },
    {
        "title": "5.0.0: Earnings tab in the overlay",
        "items": [
            "With game telemetry on, tick Earnings under Overlay drawer on the Overlay tab and start the overlay. The aUEC sign is one of the drawer's tabs.",
            "In game, open Earnings. Current aUEC matches your wallet in the mobiGlas. Click Start session: the time counts up.",
            "Buy something and sell something. Expenses and Income go up by the exact amounts, and Net and the graph follow. Net is green for a gain and red for a loss.",
            "Per hour counts down from \"in 5 min\", then shows a number.",
            "Click the gear and turn on Net per hour. A second number shows beside Net: what you keep per hour after what you spend.",
            "Complete a mission. It's listed with its pay and when you accepted and completed it.",
            "Complete a mission and click Stop session straight away. The mission is still listed.",
            "Sell an item, then some cargo. Income lists both with what you got for them: Sold with the item's name, and Cargo sold.",
            "Buy an item at a kiosk and one from a stall, then click Expenses. Both are listed by name with what they cost.",
            "Turn off Track missions completed. The box with their number is gone, their pay is listed as Unknown income, and the total stays the same.",
            "Turn off Track missions completed, complete a mission, then turn it on again. That mission isn't listed by name.",
            "Go back to the main menu. The time stands still. Go back into the game within 30 minutes: the session goes on.",
            "Click Stop session and restart Smart Citizen. The figures are still there.",
            "Turn on Start when I log in and log in again. A new session starts by itself.",
        ],
    },
    {
        "title": "5.0.0: Battlestations loadout on the Ship tab",
        "items": [
            "Unlinked, with the Ship tab and telemetry on, sit in a ship: a Loadout group under Power says Stock fit.",
            "It shows DPS, Range, Missiles, Max salvo, Shield, Regen, Hull and Armor, then each weapon with its range.",
            "Click Save a loadout in Battlestations to see yours: Battlestations opens the Crucible on that ship.",
            "Link your account and save a loadout for that ship: the next time you sit in it, the group shows your loadout's name and its numbers.",
            "Missiles show their lock range (for example 25.0 km lock). Range next to DPS is your shortest gun range.",
            "Hover a weapon: its alpha (and ammo for ballistics) shows in a tooltip.",
            "Shields reads its HP under the percent (for example 4,625 / 6,336 HP), and the speed caption adds of 226 SCM, or the NAV top speed in NAV mode.",
            "Gear on the Ship tab: untick Loadout, then single rows of it, then Shield HP and Top speed. Each disappears and comes back when ticked.",
            "Fly a ship Battlestations doesn't know: no Loadout group, nothing else changes.",
            "Switch to another language: the Loadout group's words change with it.",
        ],
    },
    {
        "title": "5.0.0: Scans read in HDR (#770)",
        "items": [
            "With Windows HDR off, open the Overlay tab: there is no HDR line beside Show result.",
            "Turn HDR on for the game's monitor (Settings > Display > Use HDR): within a few seconds the line says HDR is on for the game screen.",
            "With HDR on, scan rocks over snow or a bright planet: the result under the scanner matches the number you see.",
            "With HDR on, Set scan area: the picture in the box is not washed out and Auto detect finds the scanner number.",
            "With HDR on, get interdicted with Safe Citizen on: it spots the warning as it does without HDR.",
            "With two monitors, HDR on one only: move the game between them and the line comes and goes with it.",
            "The Log tab says Screen readers on <monitor>: HDR capture when a scan starts on the HDR monitor.",
        ],
    },
    {
        "title": "5.0.0: Player-market prices in Item Search (#765)",
        "items": [
            "With the overlay running and Item Finder on, search NDB-30: it is listed as NDB-30 Repeater (player market) and opens to a Player market group.",
            "The group shows an Average and a low to high range in amber, and Find on UEX under them.",
            "Hover the Player market group: the tooltip lists each quality tier with its price and its listings (or 30-day average).",
            "Click Find on UEX: your browser opens UEX's marketplace searched for that item.",
            "Search an item shops also sell (for example a ship gun): its shops come first, then its Player market group. Hovering the item shows the shop price and the market average.",
            "Switch to the Light theme in the Overlay tab: the market lines stay readable.",
            "On the tablet view, tap Find on UEX: nothing opens on the PC.",
            "Switch the app's language: the Player market lines change language with it.",
        ],
    },
    {
        "title": "4.1.0: Export and Import Settings: what belongs to one PC (#747)",
        "items": [
            "Turn on game telemetry, game controls and the tablet view, undock a tab, save a layout, set a scan area and save a crafting order. Then use Export Settings.",
            "Unzip a fresh portable and use Import Settings: the box lists three groups, all ticked, and the number of saved crafting orders. Choose Yes, then Restart Now.",
            "After the restart the three switches are on, the undocked tab, the layout and the scan area are back, and the crafting order is listed on Craft.",
            "On another fresh portable, import the same file with every group unticked: telemetry, game controls and the tablet view stay off, and no tab is undocked.",
            "Import a backup made with 4.0.1: the box looks as it always did, with nothing to tick.",
        ],
    },
    {
        "title": "5.0.0: Reputation on the new missions (#822)",
        "items": [
            "Update from an older version and start: Smart Citizen asks once to extract DataForge again. Let it, generate and apply.",
            "In game, open a career board mission in Nyx (Covalex, Shubin, Hockrow): its title ends with the faction's reputation, e.g. [400 Rep].",
            "Open that mission's details: each rank's line has the guild's reputation beside the faction's, e.g. Contractor: 400 Rep | Guild: 200 Rep.",
            "Open a mission from before 5.0.0: its reputation is as it was, with no Guild on its lines.",
            "Citizens for Prosperity's Extensive Repairs Needed (Pyro) reads [400 Rep], not 100-400.",
            "A guild's first mission (e.g. Foxwell's Exciting New Opportunities, Eckhart's Security Contractor Evaluation) shows its reputation in the title.",
            "Vaughn's Another Chance to Impress has no Rep tag: the game does not offer it, and the 250 came from an old record.",
            "A Verified Bounty (Bounty Hunters Guild board) reads at most 425 Rep in its title, not 16,000: an older mission that shares its title no longer adds its reputation.",
            "Open a Bounty Hunters Guild certification and Covalex's first Nyx haul: each detail line has the rank's reputation with the Guild beside it, not Rep: 50.",
            "Adagio's salvage titles on the guild board still show [BP?]: an older mission under the same title still counts for its blueprints.",
        ],
    },
    {
        "title": "5.0.0: Quality bars on the Craft tab",
        "items": [
            "Overlay > Crafting > Craft: add S71 Rifle, open it and drag Frame's bar slowly from end to end. The knob stays under the mouse, never jumps back, and the bar keeps its length.",
            "Let go between two marks: the knob settles on the nearest ore quality, and the number beside the bar doesn't change.",
            "Uncheck Snap to ore qualities and drag: the bar takes any quality and keeps its length.",
            "Drag Frame to the right end: the three Recoil stats show a minus in green. Drag it to the left end: they show a plus in red.",
            "Add Agni, open it and drag Containment Matrix to the right end: Quantum Fuel Burn shows a minus in green.",
            "Pick the Light theme: the green and red numbers on the Craft tab are easy to read.",
        ],
    },
    {
        "title": "5.0.0: Clearer stats on the Craft tab",
        "items": [
            "Overlay > Crafting > Craft: open S71 Rifle. Each slot has its quality at the right of its name, and its stats one under another with the numbers at the right.",
            "Under the last slot, All slots lists only the three Recoil stats, which Frame and Stock both change. Open Agni: it has no All slots.",
            "Click on a bar away from its knob: the knob goes to the ore quality nearest to the click, and you can keep dragging.",
            "Drag a bar: the mark it will land on is lit, and nothing under the bar moves up or down.",
            "Turn on Landscape with the overlay at the top center: the slots stand side by side. Undock Crafting and make its window narrow: they go under one another.",
            "Open Craft on the tablet view: the stats are green and red, each quality shows once, and a dragged bar lands on a mark.",
            "Switch the app to German, then Russian: no name or number on the Craft tab is cut off.",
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

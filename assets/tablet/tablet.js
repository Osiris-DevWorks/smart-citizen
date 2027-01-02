// The overlay drawer on a tablet (#654). Smart Citizen serves what it shows as
// JSON at /state: the cockpit's pages (cockpit.js draws those) and the drawer's
// other tabs as they stand, drawn here at the tablet's size. A tap or typing goes
// back to /action, where Smart Citizen does it in the drawer. What a finger on a
// game control comes to is in taps.js.
"use strict";
(() => {
  const SCALE = 1.35;          // the drawer's 12 px text is 16 px here
  const POLL_MS = 500;
  const RETRY_MS = 1500;
  // Smart Citizen answers in a moment while it runs. Once it is closed its port
  // is silent, not refused (Windows' firewall), and a browser waits 21 seconds
  // or more, so the page stops waiting by itself. An answer that has begun may
  // take longer: a long list on a slow Wi-Fi.
  const ANSWER_MS = 3000;
  const LOAD_MS = 20000;
  const TYPE_MS = 250;         // typing is sent this long after the last key
  const TYPED_KEEP_MS = 3000;  // what was typed wins this long over an older page
  const SLID_KEEP_MS = 1500;   // and a bar that was let go
  // The cockpit: what each of its pages asks for beside its own, how often while
  // one shows (or while a tab is still to come), and how long the last page stays
  // for a new one that is on its way.
  const COCKPIT = "cockpit";
  const COCKPIT_POLL_MS = 100;
  const PICK_KEEP_MS = 400;
  const KEY_AROUND = 18;       // a key's padding, the gap between its icon and its name, and what they round up to
  const BIG_LINE = 1.12;       // how high a line of the big figures is against its letters (cockpit.css .big)
  // The signs of the buttons that have one, as strokes on a field of 10 by 10.
  const SIGNS = { "−": "M1 5H9", "+": "M1 5H9M5 1V9", "✕": "M1.5 1.5L8.5 8.5M8.5 1.5L1.5 8.5" };
  // The labels a maker theme draws in its heading font, by their Qt names.
  const HEADINGS = new Set(["scoTelemetryTitle", "scoTelemetryHeading", "scoCardHeading"]);
  // The page's own pixels: #page's padding, across and down, and from how much room for
  // it on a tab's parts stand beside each other, on a screen that lies down.
  const PAGE_ACROSS = 24;
  const PAGE_DOWN = 22;
  const BESIDE = 700;
  // What fit.js lays Info out by with Scale tabs with window size when undocked. A
  // column is as wide as the drawer is at SCALE.
  const SIZE = { column: 430, gap: 10, between: 10, across: PAGE_ACROSS, down: PAGE_DOWN };
  // A tab that got smaller for a group that came up grows back only once there
  // has been room for this long, so its size never pumps.
  const GROW_BACK_MS = 5000;

  const at = (id) => document.getElementById(id);
  const rail = at("rail");
  const strip = at("strip");
  const about = at("about");
  const follow = at("follow");
  const full = at("full");
  const lost = at("lost");
  const room = at("room");
  const page = at("page");
  const say = at("say");
  const root = document.documentElement;

  let meta = null;
  let metaText = "";
  let version = 0;
  let asked = "";
  let tabs = {};
  let current = localStorage.getItem("scoTablet.tab") || "";
  let pickedAt = 0;
  let onScreen = "";           // the tab the page shows
  let chosen = "";             // the one the player opened last, "" once Auto switch went on
  const opened = new Map();    // tree row id -> open
  const typed = new Map();     // box id -> {text, at, timer}
  let wake = null;
  let stands = { zoom: 1 };    // how the page suits the screen (fit.js shape)
  let fitted = 1;              // how large the page draws the tab by itself
  let plan = null;             // the columns a tab of blocks is laid out in
  let abreast = false;         // the parts of a tab stand beside each other
  let slim = false;            // or in a column no wider than the drawer

  const cockpit = Cockpit(el, svg);
  const taps = Taps((control, choice, at) => send(COCKPIT, `${control}:${choice}`, "press", undefined, at),
    () => { if (meta) render(); }, Date.now, (done, ms) => setTimeout(done, ms));
  const fingers = Fingers();
  const follower = Follow();
  const clock = Clock(Date.now);
  const rests = Rests();
  const looks = Looks();
  const note = Note((text, solid) => {
    // One that says something else keeps the place it had, for a tap that is on its way there.
    const { width, height } = solid ? getComputedStyle(say) : { width: "", height: "" };
    Object.assign(say.style, { minWidth: width, minHeight: height });
    if (text) say.textContent = text;          // nor does one that goes let go of it yet
    say.hidden = !text && !solid;
    say.classList.toggle("solid", solid);
    say.classList.toggle("gone", !text);
  }, (done, ms) => setTimeout(done, ms), () => fingers.held().length > 0);
  say.addEventListener("click", () => {
    if (note.close()) send(COCKPIT, "note", "close", undefined, Date.now());
  });
  // A swipe that begins on it scrolls the page, as anywhere else over it.
  let swiped = null;
  say.addEventListener("pointerdown", ({ clientY, pointerType }) => { swiped = pointerType === "mouse" ? null : clientY; });
  window.addEventListener("pointermove", ({ clientY }) => {
    if (swiped === null) return;
    room.scrollBy(0, swiped - clientY);
    swiped = clientY;
  });
  for (const over of ["pointerup", "pointercancel"]) window.addEventListener(over, () => { swiped = null; });

  const sleep = (ms) => new Promise((done) => {
    const timer = setTimeout(done, ms);
    wake = () => { clearTimeout(timer); done(); };
  });

  function shownTab() {
    if (!meta) return null;
    return meta.tabs.find((tab) => tab.name === current) || meta.tabs[0] || null;
  }

  function wanted() {
    const tab = shownTab();
    if (!tab) return [];
    return tab.cockpit ? [COCKPIT, tab.name] : [tab.name];
  }

  // Every ask for the tabs and every tap goes through here (the browser loads
  // pictures and fonts by itself). The JSON that came back, or null for an
  // answer without any (nothing changed, a tap taken); throws when none came
  // in time, or when Smart Citizen says the view has stopped (503). *load* is for the
  // rest of an answer that has begun.
  async function ask(url, options, load = LOAD_MS) {
    const limit = new AbortController();
    let timer = setTimeout(() => limit.abort(), ANSWER_MS);
    try {
      const answer = await fetch(url, { ...options, signal: limit.signal });
      clock.said(Number(answer.headers.get("X-Now")));
      if (!answer.ok) throw new Error(`${answer.status} for ${url}`);
      if (answer.status !== 200) return null;
      clearTimeout(timer);
      timer = setTimeout(() => limit.abort(), load);
      return await answer.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function poll() {
    for (;;) {
      try {
        const asking = wanted().join(",");
        // Tabs not asked for last time come whole, even when nothing changed
        // (the first answer names the tabs before the page knows which shows).
        if (asking !== asked) version = 0;
        asked = asking;
        const url = `/state?v=${version}&tabs=${encodeURIComponent(asking)}`;
        // The cockpit's are small, and its readings may not stand still for long.
        const body = await ask(url, { cache: "no-store" }, asking.startsWith(COCKPIT) ? ANSWER_MS : LOAD_MS);
        if (body) {
          version = body.version;
          tabs = body.tabs || {};
          takeMeta(body.meta);
          looks.heard((tabs[COCKPIT] || {}).afresh);
          followAlong();
          render();
        }
        showLost(false);
        // Another tab was picked meanwhile: ask for it at once.
        if (wanted().join(",") !== asked) continue;
        const soon = wanted().some((name) => name === COCKPIT || !(name in tabs));
        await sleep(soon ? COCKPIT_POLL_MS : POLL_MS);
      } catch (error) {
        showLost(true);
        version = 0;             // it may come back as another run: take it whole
        await sleep(RETRY_MS);
      }
    }
  }

  // Nothing new comes: say so, and show what is on the page as old.
  function showLost(on) {
    if (on) lost.textContent = meta ? meta.texts.lost : "Smart Citizen cannot be reached. Trying again...";
    lost.hidden = !on;
    document.body.classList.toggle("old", on);
  }

  // Gives whether it arrived. A tap on a game control says when it was made, *at*, by
  // the app's clock: the Wi-Fi can hold one back for as long as it is gone, and the app
  // takes none that old.
  function send(tab, path, kind, value, at) {
    const body = JSON.stringify({ tab, path, kind, value, at: at && clock.at(at) });
    return ask("/action", { method: "POST", headers: { "Content-Type": "application/json" }, body })
      .then(() => true, () => false)
      .finally(() => { if (wake) setTimeout(wake, tab === COCKPIT ? 25 : 120); });
  }

  // -- the tabs and the theme -----------------------------------------------

  function takeMeta(next) {
    if (!next) return;
    drawSafe(next.safe || null);
    next = Object.assign({}, next);
    delete next.safe;
    const text = JSON.stringify(next);
    if (text === metaText) return;
    metaText = text;
    meta = next;
    takeColors(next.colors);
    takeFont(next.font);
    root.classList.toggle("fit", Boolean(next.scale));
    root.lang = next.language;
    zoom = keptZoom();
    plan = null;
    looks.forget();
    cockpit.takeIcons(next.icons, next.solid);
    follow.textContent = next.texts.follow;
    for (const [button, text] of [[follow, next.texts.follow_tip], [full, next.texts.fullscreen],
      [at("zoomin"), next.texts.zoom_in], [at("zoomout"), next.texts.zoom_out]]) {
      button.title = text;
      button.setAttribute("aria-label", text);
    }
    drawTabs();
  }

  // -- Safe Citizen's pop-up (5.0.0) ----------------------------------------
  // Over every tab while an interdiction escape runs: the steps in order, the
  // one on now glowing. Exit Quantum and Power Off are buttons, one tap one
  // game action; the noise step is the player's own key. Then the combat
  // advisor with its countdown. Smart Citizen sends nothing by itself.
  const safe = document.getElementById("safe");
  let safeText = "";

  function safeEl(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function drawSafe(next) {
    const text = JSON.stringify(next);
    if (text === safeText) return;
    safeText = text;
    safe.hidden = !next;
    safe.replaceChildren();
    if (!next) return;
    const panel = safeEl("div", next.advisor ? "safePanel adv" : "safePanel");
    panel.setAttribute("role", "alertdialog");
    if (next.helmet) {
      // The helmet reminder: the key to press in the game, shown, never sent.
      const helmet = next.helmet;
      panel.append(safeEl("h3", "", helmet.title), safeEl("p", "safeMsg", helmet.message));
      const key = safeEl("div", "safeStep wait safeKey");
      key.append(safeEl("span", "", helmet.key), safeEl("small", "", helmet.label));
      panel.append(key, safeEl("p", "safeNote", helmet.closes));
    } else if (next.advisor) {
      const adv = next.advisor;
      panel.append(safeEl("h3", "", adv.title));
      const list = safeEl("ol");
      for (const line of adv.lines) list.append(safeEl("li", "", line));
      panel.append(list);
      const bar = safeEl("div", "safeTimer");
      const fill = safeEl("div");
      fill.style.width = `${Math.max(0, Math.min(100, (adv.left / Math.max(1, adv.total)) * 100))}%`;
      bar.append(fill);
      panel.append(bar, safeEl("div", "safeLeft", adv.closes));
    } else {
      panel.append(safeEl("h3", "", next.title));
      panel.append(safeEl("p", "safeMsg", next.message));
      const steps = safeEl("div", "safeSteps");
      for (const step of next.steps) {
        const live = step.state === "now" && step.button;
        const node = safeEl(live ? "button" : "div",
          `safeStep ${step.state === "now" ? (step.button ? "now" : "wait") : step.state}`);
        if (live) {
          node.type = "button";
          node.disabled = next.sending;
          node.addEventListener("click", () => send(next.tab, `step:${step.id}`, "press"));
        }
        node.append(safeEl("span", "", (step.state === "done" ? "✓ " : "") + step.label),
          safeEl("small", "", step.tip));
        steps.append(node);
      }
      panel.append(steps);
      if (next.note) panel.append(safeEl("p", "safeNote", next.note));
    }
    safe.append(panel);
  }

  // The theme's colors, and fainter ones made of them. What is on, low or wrong is
  // the same in every theme, but darker on a light one.
  function takeColors(colors) {
    const parts = (color) => [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
    const faint = (color, much) => `rgba(${parts(color).join(", ")}, ${much})`;
    const [red, green, blue] = parts(colors.background);
    const light = 0.299 * red + 0.587 * green + 0.114 * blue > 140;
    root.classList.toggle("light", light);
    for (const [name, color] of Object.entries({ "--bg": colors.background, "--text": colors.text,
      "--accent": colors.accent, "--secondary": colors.secondary, "--edge": faint(colors.secondary, 0.35),
      "--track": faint(colors.secondary, 0.22),
      "--lit": faint(colors.accent, 0.3), "--tab": colors.tab })) {
      root.style.setProperty(name, color);
    }
    document.querySelector('meta[name="theme-color"]').content = colors.background;
  }

  // A maker theme's heading font, loaded from Smart Citizen, for the tabs
  // and headings; the page's own font for the app themes.
  const fonts = new Map();     // url -> its FontFace, loaded once
  function takeFont(font) {
    const style = root.style;
    if (!font) {
      style.removeProperty("--heading-font");
      style.removeProperty("--heading-weight");
      style.removeProperty("--heading-style");
      style.removeProperty("--heading-scale");
      return;
    }
    const family = `sc-${font.family.replace(/[^A-Za-z0-9]/g, "-")}`;
    if (!fonts.has(font.url) && window.FontFace) {
      const face = new FontFace(family, `url(${font.url})`);
      fonts.set(font.url, face);
      face.load().then((loaded) => {
        document.fonts.add(loaded);
        looks.forget();        // it is wider or taller than the page's own
        afresh();
      }).catch(() => {});
    }
    style.setProperty("--heading-font", `"${family}"`);
    style.setProperty("--heading-weight", String(font.weight));
    style.setProperty("--heading-style", font.italic ? "italic" : "normal");
    style.setProperty("--heading-scale", String(font.scale || 1));
  }

  // The cockpit's pages first, then the drawer's other tabs.
  function drawTabs() {
    const parts = [];
    meta.tabs.forEach((tab, i) => {
      if (i && !tab.cockpit && meta.tabs[i - 1].cockpit) parts.push(el("hr"));
      // On two lines at most: a short word stays with the one after it.
      const label = tab.label.replace(/ (\S{1,3}) /g, " $1\u00A0");
      const button = el("button", { role: "tab", type: "button", "data-name": tab.name },
        cockpit.icon(tab.name), el("span", {}, label));
      button.addEventListener("click", () => { follower.picked(); pick(tab.name); });
      parts.push(button);
    });
    rail.replaceChildren(...parts);
    markTab();
  }

  function markTab() {
    const shown = shownTab();
    for (const button of rail.querySelectorAll("button")) {
      const on = Boolean(shown) && button.dataset.name === shown.name;
      button.setAttribute("aria-selected", String(on));
      if (on) button.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }

  // *byItself*: Auto switch did.
  function pick(name, byItself) {
    if (name === current) return;
    chosen = byItself ? "" : name;
    current = name;
    pickedAt = Date.now();
    localStorage.setItem("scoTablet.tab", name);
    markTab();
    render();
    if (wake) wake();
  }

  // -- Auto switch ----------------------------------------------------------
  // The cockpit's page changes with what the player does (Follow in taps.js).
  // Each device has its own.
  const FOLLOW_KEY = "scoTablet.follow";
  let following = localStorage.getItem(FOLLOW_KEY) !== "off";

  // The page of the cockpit that shows, "" for any other tab.
  const cockpitPage = () => ((tab) => (tab && tab.cockpit ? tab.name : ""))(shownTab());

  function followAlong() {
    openPage(follower.next(tabs[COCKPIT] || {}, following ? cockpitPage() : "", hasPage), true);
  }

  const hasPage = (name) => meta.tabs.some((one) => one.cockpit && one.name === name);

  function openPage(name, byItself) {
    if (cockpitPage() && cockpitPage() !== name && hasPage(name)) pick(name, byItself);
  }

  follow.addEventListener("click", () => {
    following = !following;
    localStorage.setItem(FOLLOW_KEY, following ? "on" : "off");
    showFollow();
    if (following) openPage(follower.now(cockpitPage(), hasPage));
    render();
  });

  // -- the page -------------------------------------------------------------

  function render() {
    const tab = shownTab();
    // One just picked is a moment away. Until it is here the last one stays as it is,
    // with what is over it, or the page would blink and its keys move.
    if (tab && !(tab.name in tabs) && onScreen && Date.now() - pickedAt < PICK_KEEP_MS) return;
    const from = room.scrollTop;
    const [before, seen] = [from ? standing() : [], inSight()];
    takeShape();
    drawStrip(tab);
    fitted = tab && !tab.cockpit ? Math.max(1, stands.zoom)
      : stands.zoom * ((tab && looks.smaller.get(place(tab.name))) || 1);
    let content;
    if (!tab) content = el("div", { class: "empty" }, meta ? meta.texts.none : "");
    else if (!tabs[tab.name]) content = el("div", { class: "empty" }, "\u2026");
    else if (tab.cockpit) content = cockpit.page(tabs[tab.name], taps.on);
    else content = drawTab(tab);
    page.classList.toggle("cockpit", Boolean(tab && tab.cockpit));
    const old = page.firstElementChild;
    const same = Boolean(old && tab && onScreen === tab.name);
    // The app forgets a page that no tablet asked for in a while, and has it again next time.
    const says = Boolean(tab && tab.cockpit && (!tabs[tab.name] || tabs[tab.name].says));
    const back = rests.drawn(from, same, says);
    // They know where to go on a page that they opened themselves.
    const own = !same && (!onScreen || Boolean(tab && chosen === tab.name));
    if (same) {
      morph(old, content);
    } else {
      page.replaceChildren(content);
      room.scrollTo(0, 0);
      zoom = keptZoom();
    }
    onScreen = tab ? tab.name : "";
    showZoom();
    if (tab && tab.cockpit) {
      evenOut();
      if (tooMuch(tab.name)) evenOut();
      shrink(tab.name);
      if (back !== null) room.scrollTop = back;
      else if (same) keepInPlace(before, seen);
    }
    tintDowns();
    room.style.overflowAnchor = page.querySelector("button[data-control]") ? "none" : "";
    fingers.draws(performance.now(), seen, inSight(), own, from, room.scrollTop);
  }

  // Where each key is on the screen now.
  const boxOf = (button) => {
    const { left, top, right, bottom } = button.getBoundingClientRect();
    return { id: button.dataset.id, over: strip.contains(button), left, top, right, bottom };
  };
  const standing = () => [...document.querySelectorAll("button[data-control]")].map(boxOf);

  // How many of the pixels its box is measured in go to one of the screen's (Fit.pixels).
  const pixels = (button) => Fit.pixels(button.getBoundingClientRect().width, button.offsetWidth,
    strip.contains(button) ? stands.zoom : Number(page.style.zoom) || 1);

  // Where what the page has room for starts and ends, in those of its keys.
  function sight() {
    const { top, bottom } = room.getBoundingClientRect();
    const button = page.querySelector("button[data-control]");
    return [top, bottom].map((at) => at * (button ? pixels(button) : 1));
  }

  // And as much of it as can be seen, where it is not scrolled away.
  function inSight() {
    const [top, bottom] = sight();
    return standing().map((key) => (key.over ? key
      : { ...key, top: Math.max(key.top, top), bottom: Math.min(key.bottom, bottom) })).filter((key) => key.bottom > key.top);
  }

  // A page that is scrolled down keeps its keys where they are as a line over them, or one
  // of them, comes or goes: the most of those that were *seen*. The browser's own way
  // (overflow-anchor) does it after the drawing, and Safari has none, so a page with keys
  // goes without.
  function keepInPlace(before, seen) {
    const [edge] = sight();
    const buttonOf = (key) => page.querySelector(`button[data-id="${key.id}"]`);
    const off = (key) => buttonOf(key).getBoundingClientRect().top - key.top;
    const stay = before.filter((key) => !key.over && buttonOf(key))
      .sort((one, other) => one.top - other.top || one.left - other.left);
    const could = new Set(seen.map((key) => key.id));
    // With none of them in sight the next one under it.
    const keys = stay.some((key) => could.has(key.id)) ? stay.filter((key) => could.has(key.id))
      : stay.filter((key) => key.top >= edge).slice(0, 1);
    const holds = room.scrollTop && keys.length ? keys[steadiest(keys.map(off))] : null;
    // Again, since one that is zoomed can be measured in pixels of its own.
    for (let turn = 0; holds && turn < 3; turn += 1) {
      const by = off(holds);
      if (Math.abs(by) < 1) return;
      room.scrollTop += by;
    }
  }

  // A page of the cockpit with a little more on it than its screen has room for, in
  // a language of long words or with a contract, is drawn closer together (the
  // style sheet's .low) instead of scrolling. It stays so on that screen (Looks). A
  // phone's scrolls as it is.
  const place = (name) => `${name} ${Math.round(root.clientWidth)}x${Math.round(root.clientHeight)}`;

  // Whether it is taller than its room, with no scroll bar in that. One in a browser on a PC
  // takes some of the width, and a page that had more on it can be too tall for that alone.
  function tooTall(by) {
    const tall = () => room.scrollHeight > room.clientHeight + by;
    if (!tall() || room.offsetWidth === room.clientWidth) return tall();
    room.style.overflowY = "hidden";
    evenOut();
    const still = tall();
    room.style.overflowY = "";
    return still;
  }

  function tooMuch(name) {
    // One zoomed in has less room for as long as that takes.
    if (zoom > 1 || stands.phone || stands.low || looks.closer.has(place(name)) || !tooTall(1)) return false;
    looks.closer.add(place(name));
    document.body.classList.add("low", "crowded");
    return true;
  }

  // And one with still more on it is drawn a little smaller, as much as it takes, down
  // to LEAST, and on a small tablet only as far as a finger can still use its keys. Where
  // that is not enough it scrolls, at its usual size (0). But one that was smaller already
  // stays as small as it goes: a line more, as a jump begins, had all of it larger at once.
  const LEAST = 0.8;
  const STEP = 0.04;
  const FINGER = 0.74;

  function shrink(name) {
    const at = place(name);
    const was = looks.smaller.get(at) || 0;
    const goes = (size) => size >= LEAST - STEP / 2 && stands.zoom * size >= FINGER;
    if (zoom > 1 || stands.phone || stands.narrow || (was && !goes(was - STEP))
      || !looks.tries(at, room.scrollHeight) || !tooTall(0)) return;
    const drawn = (size) => {
      fitted = stands.zoom * size;
      showZoom();
      evenOut();
    };
    let much = was || 1;
    let fits = false;
    while (!fits && goes(much - STEP)) {
      much -= STEP;
      drawn(much);
      fits = !tooTall(0);
    }
    if (fits || was) {
      looks.smaller.set(at, much);
      return;
    }
    drawn(1);
    looks.scrolls(at, room.scrollHeight);
  }

  // How many go side by side in a grid of the style sheet's.
  const columnsOf = (grid) => getComputedStyle(grid).gridTemplateColumns.split(" ")
    .filter((track) => parseFloat(track) > 0).length;

  const pen = el("canvas").getContext("2d");           // measures a name
  const measured = new Map();                          // how wide each word of the keys' names is

  // How wide the longest word of a block's keys is. The style sheet can only count its letters,
  // which comes to a fifth more than most take: in German each key got a row of its own.
  function longestWord(keys) {
    const { fontWeight, fontSize, fontFamily } = getComputedStyle(keys[0]);
    const font = `${fontWeight} ${fontSize} ${fontFamily}`;
    const wide = (word) => {
      const known = `${font} ${word}`;
      if (!measured.has(known)) {
        pen.font = font;
        // One of Chinese, Japanese or Korean goes on two lines anywhere.
        measured.set(known, pen.measureText(word).width / (word >= "\u1100" ? 2 : 1));
      }
      return measured.get(known);
    };
    return Math.max(...keys.map((key) => Math.max(...key.lastElementChild.firstChild.textContent.split(/\s+/).map(wide))));
  }

  // What only a page on the screen can say. How many of a block's keys, or lights,
  // go side by side (fit.js keysAcross): the style sheet's own answer is as many as
  // fit, which can leave one by itself in the last row. The block is then as high as
  // its rows go, so that they stay together in a tall panel. And how large a big
  // figure can be: on a phone, in a maker's wide font, it can be wider than its place.
  // Where a jump goes gets the height that its panel has to spare, up to a figure's, and is
  // written as large as its name lets it in there (fit.js nameSize).
  function evenOut() {
    const text = document.createRange();
    const bigs = [...page.querySelectorAll(".figure > .big")];
    const places = [...page.querySelectorAll(".jump > .big")];
    const grids = [...page.querySelectorAll(".keys, .panel > .lamps:last-child")];
    // As the style sheet has them, where this was done at another size just now.
    for (const one of bigs) one.style.fontSize = one.style.lineHeight = "";
    for (const one of places) {
      one.style.fontSize = one.parentNode.style.height = one.parentNode.style.minHeight = "";
      if (one.nextSibling) one.nextSibling.style.fontSize = "";
    }
    for (const one of grids) {
      one.style.gridTemplateColumns = one.style.maxHeight = "";
      one.style.removeProperty("--icon");
      const keys = [...one.querySelectorAll(":scope > .key:not(.wide)")];
      if (keys.length) one.style.setProperty("--longest", `${Math.ceil(longestWord(keys))}px`);
    }
    const across = (node) => {
      text.selectNodeContents(node);
      return text.getBoundingClientRect().width;
    };
    const wide = bigs.map((big) => {
      const place = big.closest(".instruments > div, .stack, .panel").getBoundingClientRect().width;
      const [all, figure] = [big, big.firstChild].map(across);
      return { big, over: all > place ? figure / (place - all + figure) : 1 };   // its unit stays as large
    });
    for (const { big, over } of wide) {
      if (over <= 1) continue;
      const { fontSize, lineHeight } = getComputedStyle(big);
      big.style.lineHeight = lineHeight;       // as high as before, or its digits would move what is under it
      big.style.fontSize = `${Math.floor(parseFloat(fontSize) / over)}px`;
    }
    // A title of one long word in a maker's wide font is as much smaller as it takes.
    const titles = [...page.querySelectorAll(".panel > h2")];
    for (const one of titles) one.style.fontSize = "";
    const wider = titles.map((one) => one.scrollWidth / one.clientWidth);
    titles.forEach((one, i) => {
      if (wider[i] > 1) one.style.fontSize = `${Math.floor(parseFloat(getComputedStyle(one).fontSize) / wider[i])}px`;
    });
    const blocks = grids.map((block) => {
      const piece = block.matches(".keys") ? Fit.KEY : Fit.LAMP;
      const drawn = columnsOf(block);
      const fitting = Math.min(drawn, Math.max(1,
        Math.floor((block.clientWidth + piece.gap) / (piece.least + piece.gap))));
      const wide = block.querySelectorAll(":scope > .wide");
      const count = block.children.length - wide.length;
      const taken = [...wide].reduce((sum, key) => sum + key.clientHeight + piece.gap, 0);
      return { block, piece, drawn, count, wide: wide.length, across: count
        && Fit.keysAcross(count, fitting, block.clientWidth, block.clientHeight - taken, piece) };
    });
    for (const { block, piece, drawn, count, wide, across } of blocks) {
      if (across && across !== drawn) block.style.gridTemplateColumns = `repeat(${across}, minmax(0, 1fr))`;
      const rows = wide + (across && Math.ceil(count / across));
      block.style.maxHeight = `${rows * (piece.tall + piece.gap) - piece.gap}px`;
    }
    // What the keys are taller than their names need goes to their icons.
    const spare = blocks.filter(({ piece, count }) => piece.icon && count).map(({ block, piece }) => {
      const keys = [...block.querySelectorAll(":scope > .key:not(.wide)")];
      const names = Math.max(...keys.map((key) => key.lastElementChild.offsetHeight));
      return { block, icon: Math.min(piece.icon, keys[0].clientHeight - names - KEY_AROUND) };
    });
    const rooms = places.map((name) => {
      const { fontStyle, fontWeight, fontSize, fontFamily } = getComputedStyle(name);
      const stack = name.closest(".stack");
      const gap = parseFloat(getComputedStyle(stack).rowGap);
      const taken = [...stack.children].reduce((sum, one) => sum + one.offsetHeight + gap, 0);
      const tall = Math.min(name.parentNode.offsetHeight + Math.max(stack.clientHeight - taken, 0),
        parseFloat(fontSize) * BIG_LINE);
      pen.font = `${fontStyle} ${fontWeight} ${tall / BIG_LINE}px ${fontFamily}`;
      const does = name.nextSibling;
      return { name, tall, size: Fit.nameSize(name.textContent, (part) => pen.measureText(part).width,
        name.clientWidth, tall / BIG_LINE), does, over: does ? does.scrollWidth / does.clientWidth : 1 };
    });
    for (const { block, icon } of spare) block.style.setProperty("--icon", `${Math.max(icon, 26)}px`);
    for (const { name, tall, size, does, over } of rooms) {
      name.style.fontSize = `${size}px`;
      if (over > 1) does.style.fontSize = `${Math.floor(parseFloat(getComputedStyle(does).fontSize) / over)}px`;
      name.parentNode.style.height = "auto";   // one that needs more lines still gets them
      name.parentNode.style.minHeight = `${tall}px`;
    }
    for (const { name, tall, size } of rooms) {              // letters do not shrink evenly
      for (let less = size * 0.97; name.offsetHeight > tall + 1 && less > Fit.LEAST_NAME; less *= 0.97) {
        name.style.fontSize = `${less}px`;
      }
    }
  }

  // What is over the page: the ship or the place, and the ship's modes.
  function drawStrip(tab) {
    const state = tab && tab.cockpit ? tabs[COCKPIT] : null;
    takeNote(state ? state.note : "");
    const parts = state ? cockpit.strip(state[tab.name === "foot" ? "foot" : "ship"], taps.on) : [];
    if (!parts.length) {
      parts.push(el("div", { class: "title" }, el("b", {}, meta ? meta.texts.title : "Smart Citizen")));
    }
    morph(about, el("div", { id: "about" }, ...parts));
    follow.hidden = !(tab && tab.cockpit);
    showFollow();
  }

  const showFollow = () => follow.setAttribute("aria-pressed", String(following));

  // How the page suits the screen: the tabs at its side or at the bottom, and all
  // of it larger on a larger one (fit.js shape, tablet.css and cockpit.css).
  function takeShape() {
    const { width, height } = sizeOf(root);
    stands = Fit.shape(width, height);
    const tab = shownTab();
    for (const name of ["side", "phone", "lying", "narrow", "low"]) {
      document.body.classList.toggle(name, stands[name]);
    }
    if (tab && looks.closer.has(place(tab.name))) document.body.classList.add("low", "crowded");
    else document.body.classList.remove("crowded");
    root.style.setProperty("--zoom", String(stands.zoom));
    // A hundredth of the page's width, for its big figures.
    root.style.setProperty("--part", `${(width / stands.zoom / 100).toFixed(2)}px`);
  }

  // A box's size. A keyboard that comes up over a search does not count: the page
  // stays as it is while something is typed.
  const sizes = new Map();
  function sizeOf(box) {
    const size = { width: box.clientWidth, height: box.clientHeight };
    const typing = document.activeElement && document.activeElement.type === "search";
    const last = sizes.get(box);
    if (typing && last && size.width === last.width && size.height < last.height) return last;
    sizes.set(box, size);
    return size;
  }

  // -- the drawer's other tabs ----------------------------------------------
  // In cards, as they are there. A tab's node has its parts in the drawer's order, each with
  // its place here if it has one: what looks through a list over that (bar), what a tab is
  // told beside what it says (side), and at its end what it can do (foot). tablet.css puts
  // them beside each other on a screen that lies down, and one after the other on one that
  // stands. It is one page either way, so that a box being typed in stays as the tablet is
  // turned.

  function drawTab(tab) {
    const node = tabs[tab.name];
    const { width, height } = sizeOf(room);
    slim = stands.phone;
    if (meta.scale) {
      // Scale tabs with window size when undocked: Info fills the screen, in the columns
      // that let it be largest, and any other tab is drawn larger on a larger screen. A
      // little less, for what the edges round up to: a line drawn smaller than usual is
      // still a pixel. A pinch or the zoom buttons go on from there.
      if (node.blocks) return drawBlocks(tab.name, { width, height: height - 1 });
      const screen = sizeOf(root);
      fitted = Math.max(fitted, Fit.listZoom(screen.width, screen.height));
    }
    abreast = stands.side && !stands.phone && width / fitted - PAGE_ACROSS >= BESIDE;
    const places = { bar: [], side: [], main: [], foot: [] };
    node.kids.forEach((part, order) => {
      const made = draw(part, tab.name);
      made.style.order = String(order);
      (places[part.at] || places.main).push(made);
    });
    const sheet = el("div", { class: `tab ${tab.name}${abreast ? " abreast" : ""}`,
      style: `--cards: ${node.kids.filter((part) => part.at !== "wide").length}` });
    for (const [place, parts] of Object.entries(places)) {
      if (parts.length) sheet.append(el("div", { class: place }, ...parts));
    }
    return sheet;
  }

  // In how many columns a long list goes on, lying down and upright.
  const across = (lying, upright) => (slim ? 1 : abreast ? lying : upright);

  const measure = el("div", { id: "measure", "aria-hidden": "true" });
  document.body.append(measure);

  // A tab's blocks, each with its number in the app: one that comes up later goes
  // to the column it belongs in.
  function drawBlocks(name, space) {
    const node = tabs[name];
    slim = true;
    const blocks = node.blocks.map(([start, number], i) => {
      const next = node.blocks[i + 1];
      const kids = node.kids.slice(start, next ? next[0] : undefined);
      return { number, block: el("div", {}, ...kids.map((kid) => draw(kid, name))) };
    });
    measure.style.width = `${SIZE.column}px`;
    measure.replaceChildren(...blocks.map((part) => part.block));
    for (const part of blocks) part.height = part.block.getBoundingClientRect().height;
    planFor(name, blocks, space);
    fitted = plan.zoom;
    return el("div", { class: "fitcols" }, ...inColumns(blocks).map((run) => el("div", { class: "fitcol" },
      ...run.map((part) => part.block))));
  }

  // The blocks in the plan's columns, whose *starts* are the first number in each.
  function inColumns(blocks) {
    return plan.starts.map((start, i) => blocks.filter(({ number }) => (i === 0 || number >= start)
      && (i + 1 === plan.starts.length || number < plan.starts[i + 1])));
  }

  function planFor(name, blocks, space) {
    const key = `${name} ${space.width}x${space.height}`;
    const best = Fit.bestColumns(blocks.map((part) => part.height), SIZE, space.width, space.height, 1);
    if (plan && plan.key === key && planFits(blocks, space)) {
      if (plan.scroll ? best.scroll : best.zoom <= plan.zoom + 0.02) {
        plan.growAt = 0;
        return;
      }
      if (!plan.growAt) {
        plan.growAt = Date.now() + GROW_BACK_MS;
        setTimeout(render, GROW_BACK_MS + 50);
      }
      if (Date.now() < plan.growAt) return;
    }
    plan = { key, zoom: best.zoom, scroll: best.scroll, growAt: 0,
      starts: best.runs.map((run) => (run.length ? blocks[run[0]].number : 0)) };
  }

  function planFits(blocks, space) {
    const tall = Math.max(...inColumns(blocks).map(
      (run) => run.reduce((sum, part) => sum + part.height, 0) + SIZE.gap * Math.max(run.length - 1, 0)));
    // More to scroll through changes nothing.
    return plan.scroll || (tall + SIZE.down) * plan.zoom <= space.height + 1;
  }

  function afresh() {
    plan = null;
    if (meta) render();
  }
  window.addEventListener("resize", () => { fingers.moves(performance.now()); afresh(); });
  // The maker's logo, where a browser kept no room for it.
  strip.addEventListener("load", () => { if (meta) render(); }, true);
  // The strip takes room from the page.
  if (window.ResizeObserver) new ResizeObserver(() => { if (meta && meta.scale) afresh(); }).observe(strip);

  // Bring *old* in line with *fresh* in place, so the box being typed in
  // keeps its focus, caret and keyboard, and a list keeps its scroll.
  function key(node) {
    return node.nodeType === 1 ? (node.getAttribute("data-id") || node.getAttribute("data-row") || "") : "";
  }

  function morph(old, fresh) {
    if (old.nodeName === "svg" && old.isEqualNode(fresh)) return;
    if (old.nodeType !== fresh.nodeType || old.nodeName !== fresh.nodeName
        || key(old) !== key(fresh) || old.nodeName === "svg") {
      old.replaceWith(fresh);
      return;
    }
    if (old.nodeType !== 1) {
      if (old.nodeValue !== fresh.nodeValue) old.nodeValue = fresh.nodeValue;
      return;
    }
    for (const { name } of [...old.attributes]) {
      if (!fresh.hasAttribute(name)) old.removeAttribute(name);
    }
    for (const { name, value } of [...fresh.attributes]) {
      if (old.getAttribute(name) !== value) old.setAttribute(name, value);
    }
    if (old.nodeName === "INPUT" || old.nodeName === "SELECT") {
      if (old !== document.activeElement) old.value = fresh.value;
      old.checked = fresh.checked;
      old.indeterminate = fresh.indeterminate;
      old.disabled = fresh.disabled;
    }
    if (old.nodeName === "BUTTON") old.disabled = fresh.disabled;
    const olds = [...old.childNodes];
    const freshes = [...fresh.childNodes];
    freshes.forEach((kid, index) => {
      if (index < olds.length) morph(olds[index], kid);
      else old.append(kid);
    });
    for (const extra of olds.slice(freshes.length)) extra.remove();
  }

  // -- the game controls ----------------------------------------------------
  // The keys of the cockpit's pages and of the strip.

  // Nothing while the page says that Smart Citizen cannot be reached.
  function press({ control, choice, lights, opens }) {
    if (!lost.hidden) return;
    taps.press(control, choice, lights);
    if (!following || !opens) return;
    follower.picked();
    openPage(opens);
  }

  // What stopped a press. New, it says that what was tapped did not go through, and the
  // app knows best.
  function takeNote(text) {
    if (note.says(text)) taps.clear();
  }

  // What a press on a key asks for, whether it lights the key, and the page it
  // opens with Auto switch on.
  function readKey(button) {
    const { id, control, choice, opens, asks } = button.dataset;
    return { id, control, choice, opens: asks ? "" : opens, lights: !asks && button.hasAttribute("aria-pressed"),
      over: strip.contains(button) };
  }

  let tinted = false;
  function tintDowns() {
    const held = new Set(fingers.held());
    if (!held.size && !tinted) return;
    tinted = held.size > 0;
    for (const button of document.querySelectorAll("button[data-control]")) {
      button.classList.toggle("down", held.has(button.dataset.id));
    }
  }

  Listen(window, room, fingers, { read: readKey, press, tint: tintDowns, pixels });

  function draw(node, tab) {
    const make = DRAW[node.t];
    return make ? make(node, tab) : el("div");
  }

  // Every control carries what it does in data- attributes, and one handler
  // on the page reads them, so a control kept by morph() still works.
  const act = (tab, id, kind) => ({ "data-tab": tab, "data-id": id, "data-act": kind });
  const joined = (node) => node.t === "button" && node.name === "scoSubTab";
  const holds = (node, kind) => node.t === kind || (node.kids || []).some((kid) => holds(kid, kind));

  // -- Craft's quality bars ---------------------------------------------------
  // A bar that is dragged says by itself what it will land on, and the page that comes in
  // meanwhile, or just after, does not know yet: by the bar's id, where its knob is and
  // what quality that means.
  const slid = new Map();
  const part = (range, value) => (value - range.min) / Math.max(1, range.max - range.min);
  const textOf = (range, value) => JSON.parse(range.dataset.texts)[value]
    ?? range.dataset.plain.replace("{}", value);

  function slide(range, held) {
    const knob = Number(range.value);
    const marks = range.dataset.marks ? range.dataset.marks.split(" ").map(Number) : [knob];
    const value = marks.reduce((best, mark) => (Math.abs(mark - knob) <= Math.abs(best - knob) ? mark : best));
    slid.set(range.dataset.id, { knob: held ? knob : value, value, held, at: Date.now() });
    if (!held) range.value = String(value);
    range.style.setProperty("--at", part(range, Number(range.value)));
    const slot = range.closest(".slot");
    slot.querySelector("output").textContent = textOf(range, value);
    slot.querySelectorAll(".marks > i").forEach((mark, index) => mark.classList.toggle("on", marks[index] === value));
  }

  // A finger that leaves a bar where it was changes nothing, so no "change" says so.
  for (const end of ["pointerup", "pointercancel"]) {
    window.addEventListener(end, () => slid.forEach((at) => { if (at.held) Object.assign(at, { held: false, at: Date.now() }); }));
  }

  const DRAW = {
    col(node, tab) { return el("div", { class: "col" }, ...node.kids.map((kid) => draw(kid, tab))); },
    row(node, tab) {
      const drawn = (kids) => kids.map((kid) => draw(kid, tab));
      const picks = node.kids.filter(joined);
      // Joined buttons, with what they pick before them.
      if (picks.length > 1) {
        return el("div", { class: "row" }, ...drawn(node.kids.filter((kid) => !joined(kid))),
          el("div", { class: "subtabs" }, ...drawn(picks)));
      }
      let names = "row";
      if (node.kids.every((kid) => kid.t === "card")) names += " even";
      if (node.kids.some((kid) => holds(kid, "head"))) names += " heads";
      return el("div", { class: names }, ...drawn(node.kids));
    },
    grow() { return el("div", { class: "grow" }); },
    card(node, tab) {
      let names = "card";
      for (const [name, on] of [[node.at, node.at === "slim" || node.at === "wide"], ["ruled", node.ruled],
        ["lit", node.main], [`tile ${node.tile}`, node.tile], ["verdict", holds(node, "power")]]) if (on) names += ` ${name}`;
      const card = el("section", { class: names }, ...node.kids.map((kid) => draw(kid, tab)));
      if (node.headed) card.firstChild.classList.add("top");
      return card;
    },
    grid(node, tab) {
      if (node.ruled) return DRAW.lines(node, tab);
      const columns = node.stretch.length
        ? node.stretch.map((weight) => (weight > 0 ? `minmax(0, ${weight}fr)` : "auto")).join(" ")
        : "auto";
      const grid = el("div", { class: "grid", style: `grid-template-columns: ${columns}` });
      for (const cell of node.cells) {
        const part = draw(cell.n, tab);
        part.style.gridRow = `${cell.r + 1} / span ${Math.max(1, cell.rs)}`;
        part.style.gridColumn = `${cell.c + 1} / span ${Math.max(1, cell.cs)}`;
        grid.append(part);
      }
      return grid;
    },
    // A grid with thin lines between its rows. Rows under a caption of their own (the clocks'
    // regions) go beside those of the next.
    lines(node, tab) {
      const rows = new Map();
      for (const cell of node.cells) rows.set(cell.r, [...(rows.get(cell.r) || []), cell]);
      const groups = [];
      for (const [, cells] of [...rows].sort(([one], [other]) => one - other)) {
        const caption = cells.length === 1 && cells[0].cs > 1;
        if (caption || !groups.length) groups.push([]);
        groups[groups.length - 1].push(el("div", { class: caption ? "line-of caption" : "line-of" },
          ...cells.sort((one, other) => one.c - other.c).map((cell) => draw(cell.n, tab))));
      }
      const columns = Math.min(groups.length, across(4, 2));
      return el("div", { class: "groups", style: `--cols: ${columns}` },
        ...groups.map((lines) => el("div", { class: "lines" }, ...lines)));
    },
    label(node) {
      if (node.dot) {
        return el("span", { class: "dot",
          style: `background: ${node.dot.fill || "transparent"}; border-color: ${node.dot.edge}` });
      }
      let style = `color: ${node.color}; font-size: ${node.px * SCALE}px;`;
      if (node.bold) style += " font-weight: 700;";
      let names = "label";
      if (!node.wrap) names += " nowrap";
      if (node.right) names += " right";
      if (HEADINGS.has(node.name)) names += " heading";
      return el("div", { class: names, style }, node.text);
    },
    button(node, tab) {
      let names = "act";
      if (joined(node)) names += " sub";
      if (node.name === "scoMain") names += " main";
      if (node.name === "scoGear") names += " gear";
      if (node.name === "scoCardHeading") names += " fold";
      if (node.checkable && node.on) names += " on";
      const attrs = { class: names, type: "button", ...act(tab, node.id, "click") };
      if (node.tip && node.tip !== node.text) attrs.title = node.tip;
      if ("open" in node) attrs["data-open"] = node.open ? "1" : "0";
      const picture = node.icon ? cockpit.icon(node.icon) || el("i", { class: node.icon }) : null;
      if (node.name === "scoGear") attrs["aria-label"] = node.text;
      // A sign is drawn, since a text stands on its line and not in the middle.
      if (SIGNS[node.text]) {
        attrs["aria-label"] = node.tip || node.text;
        const sign = el("button", attrs, svg("svg", { class: "drawn", viewBox: "0 0 10 10", "aria-hidden": "true" },
          svg("path", { d: SIGNS[node.text] })));
        sign.disabled = !node.enabled;
        return sign;
      }
      const button = el("button", attrs, picture, node.name === "scoGear" ? null : node.text);
      button.disabled = !node.enabled;
      return button;
    },
    check(node, tab) {
      const box = el("input", { type: "checkbox", ...act(tab, node.id, "click") });
      box.checked = node.on;
      box.disabled = !node.enabled;
      return el("label", { class: "check" }, el("span", {}, node.text), box);
    },
    edit(node, tab) {
      const box = el("input", { type: "search", ...act(tab, node.id, "text"), enterkeyhint: "go",
        autocomplete: "off", autocorrect: "off", autocapitalize: "off", spellcheck: "false",
        placeholder: node.hint || "" });
      box.disabled = !node.enabled;
      const mine = typed.get(node.id);
      box.value = mine && Date.now() - mine.at < TYPED_KEEP_MS ? mine.text : node.text;
      return box;
    },
    combo(node, tab) {
      const attrs = act(tab, node.id, "index");
      if (node.tip) attrs.title = node.tip;
      const items = node.items.length ? node.items : [node.hint || ""];
      const select = el("select", attrs,
        ...items.map((text, index) => el("option", { value: String(index) }, text)));
      select.value = String(Math.max(node.index, 0));
      select.disabled = !node.enabled;
      return select;
    },
    slider(node, tab) {
      const range = el("input", { type: "range", ...act(tab, node.id, "value"),
        min: String(node.min), max: String(node.max), step: String(node.step) });
      range.value = String(node.value);
      range.disabled = !node.enabled;
      return el("div", { class: "slider" }, range, el("output", {}, String(node.value)));
    },
    // What an item on Craft is made of: its slots, and what they add up to.
    slots(node, tab) { return el("div", { class: "slots" }, ...node.kids.map((kid) => draw(kid, tab))); },
    slot(node, tab) {
      const stats = el("div", { class: "stats" }, ...node.stats.map(([name, change, sign]) =>
        el("div", {}, el("span", {}, name), el("b", { class: ["none", "better", "worse"].at(sign) }, change))));
      if (node.head) return el("div", { class: "slot added" }, el("div", { class: "sum-of" }, node.head), stats);
      const at = slid.get(node.id);
      const mine = at && (at.held || Date.now() - at.at < SLID_KEEP_MS) ? at : null;
      const value = mine ? mine.value : node.value;
      const range = el("input", { type: "range", ...act(tab, node.id, "value"), "data-slot": "1", step: "1",
        min: String(node.min), max: String(node.max), "data-marks": node.marks.join(" "),
        "data-texts": JSON.stringify(node.texts), "data-plain": node.plain, "aria-label": node.name });
      range.value = String(mine ? mine.knob : value);
      range.disabled = !node.enabled;
      // What the longest text takes, so that a drag moves nothing else.
      const longest = Object.values(node.texts).reduce((one, other) => (other.length > one.length ? other : one), "");
      const slot = el("div", { class: node.enabled ? "slot" : "slot off", style: `font-size: ${node.px * SCALE}px;` },
        el("div", { class: "names" }, el("span", { class: "name" }, node.name),
          el("span", { class: "quality" }, el("output", {}, mine ? textOf(range, value) : node.quality),
            el("i", { "aria-hidden": "true" }, longest)),
          ...(node.tick ? [draw(node.tick, tab)] : [])),
        el("div", { class: "bar" }, range, el("div", { class: "marks" }, ...node.marks.map((mark) =>
          el("i", { class: mark === value ? "on" : "", style: `--at: ${part(range, mark)}` })))),
        el("div", { class: "under" }, stats, ...(node.note ? [draw(node.note, tab)] : [])));
      range.style.setProperty("--at", part(range, Number(range.value)));
      return slot;
    },
    // The sign of the game's credits, before an amount.
    sign() { return el("span", { class: "sign" }, cockpit.icon("earnings")); },
    // Earnings over the time played: points in shares of the graph from its bottom left.
    graph(node) {
      const line = `M${node.way.map(([x, y]) => `${x * 100} ${(1 - y) * 100}`).join("L")}`;
      const dot = (names) => ([x, y]) => el("i", { class: names, style: `left: ${x * 100}%; bottom: ${y * 100}%` });
      return el("div", { class: "graph" },
        svg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
          ...[0, 50, 100].map((y) => svg("path", { class: "level", d: `M0 ${y}H100` })),
          svg("path", { class: "under", d: `${line}L100 100L0 100Z` }), svg("path", { class: "way", d: line })),
        ...node.dots.map(dot("")), ...node.now.map(dot("now")));
    },
    // The Resolver's: the power the lasers have against what the rock needs, and each laser.
    power(node) {
      return el("div", { class: node.breaks ? "power" : "power bad" },
        el("i", { style: `width: ${node.have * 100}%` }), el("b", { style: `left: ${node.needed * 100}%` }));
    },
    head(node) {
      return el("div", { class: node.needed ? "laser" : "laser bad" },
        svg("svg", { viewBox: "0 0 32 32", "aria-hidden": "true" },
          svg("path", { d: "M10 12h7v8h-7ZM6 16h4M17 16h9M23 13l3 3-3 3" })));
    },
    // Everything earned or spent: what for, how much and when, and a note.
    money(node) {
      return el("div", { class: "money" }, ...node.items.map(({ text: [name, pay, times] }) => {
        const [what, ...note] = name.split("\n");
        const way = pay.startsWith("+") ? "in" : pay.startsWith("-") ? "out" : "none";
        return el("div", { class: `event ${way}` }, el("i"), el("div", {}, el("div", {}, what),
          el("div", { class: "row" }, el("b", {}, pay), el("div", { class: "grow" }), el("span", {}, times)),
          ...note.map((line) => el("div", { class: "note" }, line))));
      }));
    },
    tree(node, tab) {
      if (!node.items.length) return el("div");
      if (node.look === "money") return DRAW.money(node);
      const list = (items, columns = 1, more = "") => el("div", { class: `card list${more}`, style: `--cols: ${columns}` },
        ...inRows(node, items, columns, tab));
      if (node.look === "cards") {
        // A card for each. What one opens moves only those under it.
        const half = across(2, 1) > 1 ? Math.floor(node.items.length / 2) : 0;
        const columns = [node.items.slice(0, half), node.items.slice(half)].filter((items) => items.length);
        return el("div", { class: "groups", style: `--cols: ${columns.length}` }, ...columns.map(
          (items) => el("div", { class: "col" }, ...items.map((item) => list([item])))));
      }
      if (node.headed) return drawGroups(node, list);
      if (node.bare) return drawRows(node, node.items, tab);
      if (node.heads.some((head) => head)) return list(node.items, 1, " table");
      return list(node.items, node.flat ? across(3, 2) : 1, node.flat ? "" : " found");
    },
  };

  // Minerals: a card for each group, the largest over most of the page and in columns.
  function drawGroups(node, list) {
    const groups = [];
    for (const item of node.items) {
      if (item.heading || !groups.length) groups.push([]);
      groups[groups.length - 1].push(item);
    }
    const [first, ...others] = groups.map((items, i) => {
      const headed = items[0].heading ? 1 : 0;
      const columns = i ? 1 : Math.max(1, Math.min(items.length - headed, across(3, 2)));
      const card = list(items.slice(headed), columns);
      if (headed) {
        const over = list(items.slice(0, 1)).firstChild;
        over.classList.add("over");
        card.prepend(over);
      }
      return card;
    });
    return el("div", { class: others.length ? "groups most" : "groups" }, first,
      ...(others.length ? [el("div", { class: "col" }, ...others)] : []));
  }

  // The rows of a list in columns: down each in turn, so what a row opens moves only its own
  // column, or across for a long one, which only scrolls.
  function inRows(node, items, columns, tab) {
    if (!items.length) return [];
    if (node.flat) return [drawRows(node, items, tab)];
    return Fit.dealRows(items, columns).map((some) => drawRows(node, some, tab));
  }

  function drawRows(node, items, tab) {
    const heads = node.heads.filter((_, column) => !node.hidden.includes(column));
    let names = "tree";
    if (node.headed) names += " headed";
    if (node.flat) names += " across";
    const tree = el("div", { class: names });
    if (heads.some((head) => head)) {
      tree.append(el("div", { class: "heads" }, el("span", { class: "twist none" }),
        ...heads.map((head) => el("span", { class: "cell" }, head))));
    }
    const rows = (some, into) => {
      for (const item of some) {
        const kids = item.kids || [];
        const open = opened.has(item.id) ? opened.get(item.id) : item.open;
        let look = "item";
        if (item.picked) look += " picked";
        if (item.heading) look += " heading";
        const line = el("div", { class: look,
          "data-row": item.id, "data-tab": tab, "data-open": open ? "1" : "0",
          "data-kids": kids.length ? "1" : "0" });
        // A heading folds rows of the drawer's own list, so a tap on it goes there.
        if (!node.flat) {
          line.append(el("button", { class: kids.length || item.folds ? "twist" : "twist none",
            type: "button", ...(item.folds ? {} : { "data-toggle": item.id }),
            "data-open": open ? "1" : "0" }, open ? "▾" : "▸"));
        }
        const boxes = [];
        item.text.forEach((text, column) => {
          if (node.hidden.includes(column)) return;
          let style = "";
          if (column === 0 && item.color) style += `color: ${item.color};`;
          if (column === 0 && item.bold) style += " font-weight: 700;";
          if (text || column === 0) line.append(el("span", { class: "cell", style }, text));
          const check = item.checks && item.checks[String(column)];
          if (check === undefined) return;
          const box = el("input", { type: "checkbox", ...act(tab, item.checkIds[String(column)], "check") });
          box.checked = check === 2;
          box.indeterminate = check === 1;
          boxes.push(box);
        });
        line.append(...boxes);              // at the end of its row, as in the drawer
        into.append(line);
        if (kids.length && open) {
          const under = el("div", { class: "kids", style: `--cols: ${across(3, 2)}` });
          rows(kids, under);
          into.append(under);
        }
      }
    };
    rows(items, tree);
    return tree;
  }

  function toggleRow(id, open) {
    opened.set(id, !open);
    render();
  }

  page.addEventListener("click", (event) => {
    const twist = event.target.closest("[data-toggle]");
    if (twist) {
      toggleRow(twist.dataset.toggle, twist.dataset.open === "1");
      return;
    }
    const control = event.target.closest("[data-act]");
    if (control) {
      if (control.dataset.act === "click" && control.tagName === "BUTTON") {
        send(control.dataset.tab, control.dataset.id, "click");
      }
      return;                  // check boxes and boxes are sent on change
    }
    const line = event.target.closest("[data-row]");
    if (line) {
      send(line.dataset.tab, line.dataset.row, "click");
      if (line.dataset.kids === "1") toggleRow(line.dataset.row, line.dataset.open === "1");
    }
  });

  page.addEventListener("change", (event) => {
    const control = event.target.closest("[data-act]");
    if (!control) return;
    const { tab, id } = control.dataset;
    const kind = control.dataset.act;
    if (kind === "click" || kind === "check") send(tab, id, kind);
    else if (kind === "index") send(tab, id, "index", Number(control.value));
    else if (kind === "value") {
      if (control.dataset.slot) slide(control, false);
      send(tab, id, "value", Number(control.value));
    }
  });

  page.addEventListener("input", (event) => {
    const control = event.target;
    if (!control.dataset) return;
    if (control.dataset.slot) slide(control, true);
    else if (control.dataset.act === "value") {
      const out = control.parentElement.querySelector("output");
      if (out) out.textContent = control.value;
    }
    if (control.dataset.act !== "text") return;
    const { tab, id } = control.dataset;
    const entry = typed.get(id) || {};
    clearTimeout(entry.timer);
    entry.text = control.value;
    entry.at = Date.now();
    entry.timer = setTimeout(() => send(tab, id, "text", entry.text), TYPE_MS);
    typed.set(id, entry);
  });

  page.addEventListener("keydown", (event) => {
    const control = event.target;
    if (event.key !== "Enter" || !control.dataset || control.dataset.act !== "text") return;
    event.preventDefault();
    const { tab, id } = control.dataset;
    const entry = typed.get(id);
    if (entry) clearTimeout(entry.timer);
    send(tab, id, "text", control.value).then(() => send(tab, id, "submit"));
  });

  // -- full screen ----------------------------------------------------------
  // A browser goes full screen only on a tap, so the first tap anywhere does
  // it, and the button at the top right does it again after the tablet left
  // it. A page opened from the home screen is full screen already (the
  // manifest asks for it), and a browser without the Fullscreen API (Safari
  // on an iPhone) gets no button: there, Add to Home Screen does it.
  const goFull = root.requestFullscreen || root.webkitRequestFullscreen;
  const isFull = () => Boolean(document.fullscreenElement || document.webkitFullscreenElement);
  const fromHome = ["fullscreen", "standalone"].some(
    (mode) => window.matchMedia(`(display-mode: ${mode})`).matches) || navigator.standalone === true;

  function enterFull() {
    if (!goFull || isFull()) return;
    try {
      const asked = goFull.call(root, { navigationUI: "hide" });
      if (asked && asked.catch) asked.catch(() => {});
    } catch (error) { /* the browser said no; the button stays */ }
  }

  function showFullButton() {
    full.hidden = !goFull || fromHome || isFull();
    if (meta) render();        // the modes take its room
  }

  if (goFull && !fromHome) {
    full.textContent = "\u26F6";
    full.addEventListener("click", enterFull);
    document.addEventListener("fullscreenchange", showFullButton);
    document.addEventListener("webkitfullscreenchange", showFullButton);
    document.addEventListener("pointerup", enterFull, { once: true, capture: true });
    showFullButton();
  }

  // Pinch to zoom: two fingers make the tab's page bigger or smaller and it
  // lays itself out again at that size (the tabs keep theirs). The
  // browser's own pinch only magnifies, so it is held off; each tablet keeps
  // its own zoom. A double tap with two fingers goes back to 100 %.
  const ZOOM_KEY = "scoTablet.zoom";
  const ZOOM_MIN = 0.6;
  const ZOOM_MAX = 2.5;
  const zoomTip = el("div", { id: "zoomtip", hidden: "" });
  document.body.append(zoomTip);
  // The cockpit, and a tab that fills the screen, keep a zoom of their own: one
  // picked for a list would only push them off it.
  function zoomKey() {
    const tab = shownTab();
    if (tab && tab.cockpit) return `${ZOOM_KEY}.cockpit`;
    return meta && meta.scale ? `${ZOOM_KEY}.fitted` : ZOOM_KEY;
  }
  const keptZoom = () => clampZoom(Number(localStorage.getItem(zoomKey())) || 1);
  let zoom = keptZoom();
  let pinch = null;
  let tipTimer = 0;
  let lastTwoTap = 0;

  function clampZoom(value) {
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(value * 20) / 20));
  }

  function showZoom() {
    page.style.zoom = zoom * fitted === 1 ? "" : String(zoom * fitted);
  }

  function setZoom(value, show) {
    zoom = clampZoom(value);
    showZoom();
    if (page.matches(".cockpit")) evenOut();     // it has another width now
    fingers.zooms();
    localStorage.setItem(zoomKey(), String(zoom));
    if (!show) return;
    zoomTip.textContent = `${Math.round(zoom * 100)} %`;
    zoomTip.hidden = false;
    clearTimeout(tipTimer);
    tipTimer = setTimeout(() => { zoomTip.hidden = true; }, 900);
  }

  function spread(touches) {
    return Math.hypot(touches[0].clientX - touches[1].clientX,
      touches[0].clientY - touches[1].clientY);
  }

  document.addEventListener("touchstart", (event) => {
    if (event.touches.length !== 2) return;
    pinch = { from: spread(event.touches), zoom, moved: false };
  }, { passive: true });
  document.addEventListener("touchmove", (event) => {
    if (!pinch || event.touches.length !== 2) return;
    event.preventDefault();
    const ratio = spread(event.touches) / (pinch.from || 1);
    if (Math.abs(ratio - 1) > 0.04) pinch.moved = true;
    if (pinch.moved) {
      fingers.clear();
      tintDowns();
      setZoom(pinch.zoom * ratio, true);
    }
  }, { passive: false });
  document.addEventListener("touchend", (event) => {
    if (!pinch || event.touches.length) return;
    if (!pinch.moved) {
      const now = Date.now();
      if (now - lastTwoTap < 400) setZoom(1, true);
      lastTwoTap = now;
    }
    pinch = null;
  });
  // Safari pinches the whole page on these unless told not to.
  for (const name of ["gesturestart", "gesturechange"]) {
    document.addEventListener(name, (event) => event.preventDefault(), { passive: false });
  }
  // The same in steps of 10 %, for one hand or a tablet in a stand.
  at("zoomout").addEventListener("click", () => setZoom(zoom - 0.1, true));
  at("zoomin").addEventListener("click", () => setZoom(zoom + 0.1, true));
  setZoom(zoom, false);

  function el(tag, attrs = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    for (const kid of kids) {
      if (kid === null || kid === undefined) continue;
      node.append(typeof kid === "string" ? document.createTextNode(kid) : kid);
    }
    return node;
  }

  function svg(tag, attrs = {}, ...kids) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...kids);
    return node;
  }

  poll();
})();

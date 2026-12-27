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
  // The cockpit: what each of its pages asks for beside its own, how often while
  // one shows (or while a tab is still to come), and how long the last page stays
  // for a new one that is on its way.
  const COCKPIT = "cockpit";
  const COCKPIT_POLL_MS = 100;
  const PICK_KEEP_MS = 400;
  const KEY_AROUND = 18;       // a key's padding, the gap between its icon and its name, and what they round up to
  const BIG_LINE = 1.12;       // how high a line of the big figures is against its letters (cockpit.css .big)
  // The labels a maker theme draws in its heading font, by their Qt names.
  const HEADINGS = new Set(["scoTelemetryTitle", "scoTelemetryHeading"]);
  // Scale tabs with window size when undocked: what fit.js works with, in the
  // page's own pixels. A column of blocks is as wide as the drawer is at SCALE.
  const PAGE_ACROSS = 28;      // #page's padding, across and down
  const PAGE_DOWN = 24;
  const SIZE = { column: 420, gap: 14, between: 28, across: PAGE_ACROSS, down: PAGE_DOWN };
  const LIST_COLUMN = 400;     // as wide as the controls beside a list
  const LIST_BETWEEN = 16;
  const PANES_BETWEEN = 28;
  const LIST_ROW = 47;
  const LIST_CONTROLS = 130;   // the search box and what else is over a list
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
  let list = null;             // the room a list has, in the page's own pixels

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
    cockpit.takeIcons(next.icons);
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
      if (next.evade) {
        // One tap: Exit Quantum, a pause for the player's noise key, Power Off.
        const evade = safeEl("button", "safeStep now safeEvade");
        evade.type = "button";
        evade.disabled = next.sending;
        evade.addEventListener("click", () => send(next.tab, next.evade.path, "press"));
        evade.append(safeEl("span", "", next.evade.label), safeEl("small", "", next.evade.tip));
        panel.append(evade);
      }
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
      "--soft": faint(colors.secondary, 0.07), "--track": faint(colors.secondary, 0.22),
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
    list = null;
    fitted = tab && !tab.cockpit ? Math.max(1, stands.zoom)
      : stands.zoom * ((tab && looks.smaller.get(place(tab.name))) || 1);
    let content;
    if (!tab) content = el("div", { class: "empty" }, meta ? meta.texts.none : "");
    else if (!tabs[tab.name]) content = el("div", { class: "empty" }, "\u2026");
    else if (tab.cockpit) content = cockpit.page(tabs[tab.name], taps.on);
    else if (meta.scale) content = drawFitted(tab);
    else content = drawTab(tabs[tab.name], tab.name);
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

  // -- as large as the screen has room for ----------------------------------
  // Scale tabs with window size when undocked: Info fills the screen, in the columns
  // that let it be largest, and a list is drawn larger on a larger screen and runs
  // on in more columns. fit.js has the sums. A pinch or the zoom buttons go on from
  // there.
  const measure = el("div", { id: "measure", "aria-hidden": "true" });
  document.body.append(measure);

  function drawFitted(tab) {
    // A little less, for what the edges round up to: a line drawn smaller than
    // usual is still a pixel.
    const { width, height } = sizeOf(room);
    const space = { width, height: height - 1 };
    if (tabs[tab.name].blocks) return drawBlocks(tab.name, space);
    const screen = sizeOf(root);
    fitted = Math.max(fitted, Fit.listZoom(screen.width, screen.height));
    list = { width: space.width / fitted - PAGE_ACROSS, height: space.height / fitted - PAGE_DOWN };
    return draw(tabs[tab.name], tab.name);
  }

  // A tab's blocks, each with its number in the app: one that comes up later goes
  // to the column it belongs in.
  function drawBlocks(name, space) {
    const node = tabs[name];
    const blocks = node.blocks.map(([start, number], i) => {
      const next = node.blocks[i + 1];
      const kids = node.kids.slice(start, next ? next[0] : undefined);
      return { number, block: el("div", { class: "block" }, ...kids.map((kid) => draw(kid, name))) };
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

  // -- the drawer's other tabs ----------------------------------------------

  // Info is cut into blocks at its headings. tablet.css lays the blocks out for
  // the shape of the screen: side by side lying down, one under another upright.
  const BLOCKED_TAB = "info";
  const BLOCK_HEADING = "scoTelemetryHeading";

  function drawTab(node, tab) {
    if (tab !== BLOCKED_TAB || node.t !== "col") return draw(node, tab);
    const blocks = el("div", { class: "blocks" });
    let block = el("div", { class: "block first" });
    for (const kid of node.kids) {
      if (kid.t === "label" && kid.name === BLOCK_HEADING) {
        if (block.childNodes.length) blocks.append(block);
        block = el("div", { class: "block" });
      }
      block.append(draw(kid, tab));
    }
    if (block.childNodes.length) blocks.append(block);
    // The box around is what the layout measures (a container query cannot
    // change the box it measures).
    return el("div", { class: "blockbox" }, blocks);
  }

  function draw(node, tab) {
    const make = DRAW[node.t];
    return make ? make(node, tab) : el("div");
  }

  // Every control carries what it does in data- attributes, and one handler
  // on the page reads them, so a control kept by morph() still works.
  const act = (tab, id, kind) => ({ "data-tab": tab, "data-id": id, "data-act": kind });

  const DRAW = {
    col(node, tab) {
      const kids = (from, to) => node.kids.slice(from, to).map((kid) => draw(kid, tab));
      if (!list || !node.panes) return el("div", { class: "col" }, ...kids(0));
      // A tab's controls over what they are for, or beside it where there is
      // room for both. In one box either way, so that a box being typed in
      // stays as the tablet is turned, and what is in each is laid out for the
      // room that side has.
      const [first, middle, last] = node.panes;
      const whole = list;
      const beside = whole.width >= 2 * LIST_COLUMN + LIST_BETWEEN;
      const side = (width, from, to) => {
        list = { ...whole, width: beside ? width : whole.width };
        return el("div", { class: "col" }, ...kids(from, to));
      };
      const panes = el("div", { class: beside ? "panes" : "panes over" }, side(LIST_COLUMN, first, middle),
        side(whole.width - LIST_COLUMN - PANES_BETWEEN, middle, last));
      list = whole;
      return el("div", { class: "col" }, ...kids(0, first), panes, ...kids(last));
    },
    row(node, tab) {
      const row = el("div", { class: "row" }, ...node.kids.map((kid) => draw(kid, tab)));
      if (node.kids.length > 1 && node.kids.every((kid) => kid.t === "button" && kid.name === "scoSubTab")) {
        row.classList.add("subtabs");
      }
      return row;
    },
    grow() { return el("div", { class: "grow" }); },
    card(node, tab) {
      return el("div", { class: "card" }, ...node.kids.map((kid) => draw(kid, tab)));
    },
    grid(node, tab) {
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
      if (node.name === "scoSubTab") names += " sub";
      if (node.checkable && node.on) names += " on";
      const attrs = { class: names, type: "button", ...act(tab, node.id, "click") };
      if (node.tip && node.tip !== node.text) attrs.title = node.tip;
      const button = el("button", attrs, node.text);
      button.disabled = !node.enabled;
      return button;
    },
    check(node, tab) {
      const box = el("input", { type: "checkbox", ...act(tab, node.id, "click") });
      box.checked = node.on;
      box.disabled = !node.enabled;
      return el("label", { class: "check" }, box, el("span", {}, node.text));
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
      const select = el("select", attrs,
        ...node.items.map((text, index) => el("option", { value: String(index) }, text)));
      select.value = String(node.index);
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
    tree(node, tab) {
      if (!node.items.length) return el("div");
      const heads = (node.heads || []).filter((_, column) => !node.hidden.includes(column));
      const columns = list && !node.part && !heads.some((head) => head) ? Fit.listColumns(node.items.length,
        Math.floor((list.height - LIST_CONTROLS) / LIST_ROW), list.width, LIST_COLUMN, LIST_BETWEEN) : 1;
      if (columns > 1) {
        // Down each column in turn, so what a row opens moves only its own
        // column, or across for a long list, which only scrolls.
        const each = Math.ceil(node.items.length / columns);
        const parts = node.flat ? [node.items]
          : [...Array(columns).keys()].map((i) => node.items.slice(i * each, (i + 1) * each));
        return el("div", { class: node.flat ? "listcols across" : "listcols", style: `--cols: ${columns}` },
          ...parts.map((items) => DRAW.tree({ ...node, items, part: true }, tab)));
      }
      const tree = el("div", { class: "tree" });
      if (heads.some((head) => head)) {
        tree.append(el("div", { class: "heads" },
          el("span", { class: "twist none" }),
          ...heads.map((head) => el("span", { class: "cell" }, head))));
      }
      const rows = (items, into) => {
        for (const item of items) {
          const kids = item.kids || [];
          const open = opened.has(item.id) ? opened.get(item.id) : item.open;
          const line = el("div", { class: item.picked ? "item picked" : "item",
            "data-row": item.id, "data-tab": tab, "data-open": open ? "1" : "0",
            "data-kids": kids.length ? "1" : "0" });
          line.append(el("button", { class: kids.length ? "twist" : "twist none", type: "button",
            "data-toggle": item.id, "data-open": open ? "1" : "0" }, open ? "▾" : "▸"));
          item.text.forEach((text, column) => {
            if (node.hidden.includes(column)) return;
            let style = "";
            if (column === 0 && item.color) style += `color: ${item.color};`;
            if (column === 0 && item.bold) style += " font-weight: 700;";
            const cell = el("span", { class: "cell", style });
            const check = item.checks && item.checks[String(column)];
            if (check !== undefined) {
              const box = el("input", { type: "checkbox", style: "margin-right: 10px",
                ...act(tab, item.checkIds[String(column)], "check") });
              box.checked = check === 2;
              box.indeterminate = check === 1;
              cell.append(box);
            }
            cell.append(document.createTextNode(text));
            line.append(cell);
          });
          into.append(line);
          if (kids.length && open) {
            const box = el("div", { class: "kids" });
            rows(kids, box);
            into.append(box);
          }
        }
      };
      rows(node.items, tree);
      return tree;
    },
  };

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
    else if (kind === "value") send(tab, id, "value", Number(control.value));
  });

  page.addEventListener("input", (event) => {
    const control = event.target;
    if (!control.dataset) return;
    if (control.dataset.act === "value") {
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

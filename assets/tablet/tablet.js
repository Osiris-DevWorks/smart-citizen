// The overlay drawer's tabs on a tablet (#654). Smart Citizen reads each
// drawer tab as it stands and serves it as JSON at /state; this page draws it
// at the tablet's size, in portrait or landscape, and sends a tap or typing
// back to /action, where Smart Citizen does it in the drawer.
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
  // The labels a maker theme draws in its heading font, by their Qt names.
  const HEADINGS = new Set(["scoTelemetryTitle", "scoTelemetryHeading"]);
  // Scale tabs with window size when undocked: what fit.js works with, in the
  // page's own pixels. A column of blocks is as wide as the drawer is at SCALE.
  const PAGE_ACROSS = 28;      // #page's padding, across and down
  const PAGE_DOWN = 24;
  const SIZE = { column: 420, gap: 14, between: 28, across: PAGE_ACROSS, down: PAGE_DOWN,
    box: { across: 22, gap: 14 } };
  // Ship, Player and Info at once may be this much smaller, to show them all: on a
  // 1280x800 tablet in Drake's theme too, whose headings are the largest.
  const LEAST_AT_ONCE = 0.6;
  const LIST_COLUMN = 400;     // as wide as the controls beside a list
  const LIST_BETWEEN = 16;
  const PANES_BETWEEN = 28;
  const LIST_ROW = 47;
  const LIST_CONTROLS = 130;   // the search box and what else is over a list
  // A tab that got smaller for a group that came up (a quantum jump) grows back
  // only once there has been room for this long, so its size never pumps.
  const GROW_BACK_MS = 5000;

  const tabsNav = document.getElementById("tabs");
  const page = document.getElementById("page");
  const lost = document.getElementById("lost");
  const full = document.getElementById("full");
  const bar = document.getElementById("bar");

  let meta = null;
  let metaText = "";
  let version = 0;
  let asked = "";
  let tabs = {};
  let current = localStorage.getItem("scoTablet.tab") || "";
  const opened = new Map();    // tree row id -> open
  const typed = new Map();     // box id -> {text, at, timer}
  let wake = null;
  let fitted = 1;              // how large the page draws the tab by itself
  let plan = null;             // the columns a telemetry tab is laid out in
  let list = null;             // the room a list has, in the page's own pixels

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
    return tab ? (tab.parts || [tab.name]) : [];
  }

  // Every ask for the tabs and every tap goes through here (the browser loads
  // pictures and fonts by itself). The JSON that came back, or null for an
  // answer without any (nothing changed, a tap taken); throws when none came
  // in time, or when Smart Citizen says the view has stopped (503).
  async function ask(url, options) {
    const limit = new AbortController();
    let timer = setTimeout(() => limit.abort(), ANSWER_MS);
    try {
      const answer = await fetch(url, { ...options, signal: limit.signal });
      if (!answer.ok) throw new Error(`${answer.status} for ${url}`);
      if (answer.status !== 200) return null;
      clearTimeout(timer);
      timer = setTimeout(() => limit.abort(), LOAD_MS);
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
        const body = await ask(url, { cache: "no-store" });
        if (body) {
          version = body.version;
          tabs = body.tabs || {};
          takeMeta(body.meta);
          render();
        }
        showLost(false);
        await sleep(POLL_MS);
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
    page.classList.toggle("old", on);
  }

  function send(tab, path, kind, value) {
    const body = JSON.stringify({ tab, path, kind, value });
    return ask("/action", { method: "POST", headers: { "Content-Type": "application/json" }, body })
      .catch(() => {})
      .finally(() => { if (wake) setTimeout(wake, 120); });
  }

  // -- the tab bar ----------------------------------------------------------

  function takeMeta(next) {
    if (!next) return;
    const text = JSON.stringify(next);
    if (text === metaText) return;
    metaText = text;
    meta = next;
    const root = document.documentElement.style;
    root.setProperty("--bg", next.colors.background);
    root.setProperty("--text", next.colors.text);
    root.setProperty("--accent", next.colors.accent);
    root.setProperty("--secondary", next.colors.secondary);
    document.querySelector('meta[name="theme-color"]').content = next.colors.background;
    takeFont(next.font);
    document.documentElement.classList.toggle("fit", Boolean(next.scale));
    zoom = keptZoom();
    plan = null;
    full.title = next.texts.fullscreen;
    full.setAttribute("aria-label", next.texts.fullscreen);
    for (const [id, text] of [["zoomin", next.texts.zoom_in], ["zoomout", next.texts.zoom_out]]) {
      const button = document.getElementById(id);
      button.title = text;
      button.setAttribute("aria-label", text);
    }
    drawTabs();
  }

  // A maker theme's heading font, loaded from Smart Citizen, for the tabs
  // and headings; the page's own font for the app themes.
  const fonts = new Map();     // url -> its FontFace, loaded once
  function takeFont(font) {
    const style = document.documentElement.style;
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
        afresh();              // it is wider or taller than the page's own
      }).catch(() => {});
    }
    style.setProperty("--heading-font", `"${family}"`);
    style.setProperty("--heading-weight", String(font.weight));
    style.setProperty("--heading-style", font.italic ? "italic" : "normal");
    style.setProperty("--heading-scale", String(font.scale || 1));
  }

  function drawTabs() {
    const shown = shownTab();
    tabsNav.replaceChildren(...meta.tabs.map((tab) => {
      const button = el("button", { role: "tab", type: "button" }, tab.label);
      button.setAttribute("aria-selected", shown && tab.name === shown.name ? "true" : "false");
      button.addEventListener("click", () => pick(tab.name));
      return button;
    }));
  }

  function pick(name) {
    if (name === current) return;
    current = name;
    localStorage.setItem("scoTablet.tab", name);
    version = 0;               // the new tab's page may not have changed
    drawTabs();
    page.replaceChildren();
    render();
    window.scrollTo(0, 0);
    if (wake) wake();
  }

  // -- the page -------------------------------------------------------------

  function render() {
    const tab = shownTab();
    let content;
    list = null;
    fitted = 1;
    if (!tab) {
      content = el("div", { class: "empty" }, meta ? meta.texts.none : "");
    } else if (meta.scale) {
      content = drawFitted(tab);
    } else if (tab.parts) {
      content = el("div", { class: "combined", style: `--parts: ${tab.parts.length}` });
      for (const part of tab.parts) {
        const label = (meta.tabs.find((t) => t.name === part) || { label: part }).label;
        content.append(el("section", {}, el("h2", {}, label), drawTab(tabs[part], part)));
      }
    } else {
      content = drawTab(tabs[tab.name], tab.name);
    }
    const old = page.firstElementChild;
    if (old) morph(old, content);
    else page.append(content);
    showZoom();
  }

  // -- as large as the screen has room for ----------------------------------
  // Scale tabs with window size when undocked: Ship, Player and Info fill the
  // screen, in the columns that let them be largest, and a list is drawn larger on
  // a larger screen and runs on in more columns. fit.js has the sums. A pinch or
  // the zoom buttons go on from there.
  const measure = el("div", { id: "measure", "aria-hidden": "true" });
  document.body.append(measure);

  // The screen's size without the browser's bars, which come and go as the page
  // scrolls. A keyboard that comes up over a search does not count either: the
  // page stays as it is while something is typed.
  let screenSize = { width: 0, height: 0 };
  function takeScreen() {
    const { clientWidth: width, clientHeight: height } = document.documentElement;
    const typing = document.activeElement && document.activeElement.type === "search";
    if (!typing || width !== screenSize.width || height > screenSize.height) screenSize = { width, height };
    return screenSize;
  }

  function drawFitted(tab) {
    const { width, height } = takeScreen();
    const larger = Fit.listZoom(width, height);
    // The tablet can keep its edges for itself (the body's padding).
    const edge = getComputedStyle(document.body);
    const across = width - parseFloat(edge.paddingLeft) - parseFloat(edge.paddingRight);
    // The tabs keep to one line where they do at their usual size.
    bar.style.setProperty("--bar", "1");
    const one = tabsNav.scrollWidth > tabsNav.clientWidth ? 1 : across / (barWidth() || across);
    bar.style.setProperty("--bar", String(Math.max(1, Math.min(larger, one))));
    // A little less, for what the edges round up to: a line drawn smaller than
    // usual is still a pixel, and three tabs at once are.
    const room = { width: across, height: height - bar.offsetHeight - lost.offsetHeight
      - parseFloat(edge.paddingBottom) - (tab.parts ? 3 : 1) };
    if (tab.parts || (tabs[tab.name] && tabs[tab.name].blocks)) return drawBlocks(tab, tab.parts || [tab.name], room);
    fitted = larger;
    list = { width: room.width / fitted - PAGE_ACROSS, height: room.height / fitted - PAGE_DOWN };
    return draw(tabs[tab.name], tab.name);
  }

  function barWidth() {
    return [...bar.children].reduce((sum, part) => sum + (part === tabsNav
      ? [...part.children].reduce((all, button) => all + button.offsetWidth + 6, 20)
      : part.offsetWidth + 10), 0);
  }

  // A telemetry tab's blocks, each with its number in the app: one that comes
  // up later (a quantum jump, a contract) goes to the column it belongs in.
  function blocksOf(node, tab) {
    if (!node || !node.blocks) return [{ number: 0, block: el("div", { class: "block" }, draw(node, tab)) }];
    return node.blocks.map(([start, number], i) => {
      const next = node.blocks[i + 1];
      const kids = node.kids.slice(start, next ? next[0] : undefined);
      return { number, block: el("div", { class: "block" }, ...kids.map((kid) => draw(kid, tab))) };
    });
  }

  const heading = (name) => el("h2", {}, (meta.tabs.find((tab) => tab.name === name) || { label: name }).label);

  function drawBlocks(tab, names, room) {
    const boxes = names.map((name) => blocksOf(tabs[name], name));
    // A heading over each of the three takes what the theme's font does.
    const headed = tab.parts ? names.map((name) => el("section", {}, heading(name))) : [];
    measure.style.width = `${SIZE.column}px`;
    measure.replaceChildren(el("div", { class: "combined" }, ...headed), ...boxes.flat().map((part) => part.block));
    const tall = (node) => node.getBoundingClientRect().height;
    for (const part of boxes.flat()) part.height = tall(part.block);
    planFor(tab, boxes, room, { ...SIZE, box: { ...SIZE.box, down: Math.max(0, ...headed.map(tall)) } });
    fitted = plan.zoom;
    const columns = boxes.map((parts, box) => inColumns(parts, plan.starts[box])
      .map((run) => el("div", { class: "fitcol" }, ...run.map((part) => part.block))));
    if (!tab.parts) return el("div", { class: "fitcols" }, ...columns[0]);
    const across = plan.stacked ? "minmax(0, 1fr)"
      : columns.map((runs) => `minmax(0, ${runs.length}fr)`).join(" ");
    return el("div", { class: "combined fitboxes", style: `grid-template-columns: ${across}` },
      ...names.map((name, box) => el("section", {}, heading(name),
        el("div", { class: "fitcols" }, ...columns[box]))));
  }

  // The parts of a box in its columns, *starts* being the first number in each.
  function inColumns(parts, starts) {
    return starts.map((start, i) => parts.filter(({ number }) => (i === 0 || number >= start)
      && (i + 1 === starts.length || number < starts[i + 1])));
  }

  function planFor(tab, boxes, room, size) {
    const key = `${tab.name} ${room.width}x${room.height}`;
    const heights = boxes.map((parts) => parts.map((part) => part.height));
    const best = tab.parts ? Fit.bestBoxes(heights, size, room.width, room.height, LEAST_AT_ONCE,
      room.width > 760 && window.matchMedia("(orientation: landscape)").matches)
      : Fit.bestColumns(heights[0], size, room.width, room.height, 1);
    if (plan && plan.key === key && planFits(boxes, room, tab, size)) {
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
    const runs = tab.parts ? best.runs : [best.runs];
    plan = { key, zoom: best.zoom, scroll: best.scroll, stacked: Boolean(best.stacked), growAt: 0,
      starts: runs.map((some, box) => some.map((run) => (run.length ? boxes[box][run[0]].number : 0))) };
  }

  function planFits(boxes, room, tab, size) {
    const tall = boxes.map((parts, box) => Math.max(...inColumns(parts, plan.starts[box]).map(
      (run) => run.reduce((sum, part) => sum + part.height, 0) + size.gap * Math.max(run.length - 1, 0))));
    let height = Math.max(...tall);
    if (tab.parts) {
      height = plan.stacked
        ? tall.reduce((sum, each) => sum + each + size.box.down, (tall.length - 1) * size.box.gap)
        : height + size.box.down;
    }
    // More to scroll through changes nothing.
    return plan.scroll || (height + size.down) * plan.zoom <= room.height + 1;
  }

  function afresh() {
    plan = null;
    if (meta) render();
  }
  const refit = () => { if (meta && meta.scale) afresh(); };
  window.addEventListener("resize", refit);
  // The line that Smart Citizen is gone takes room from the page, and gives it back.
  if (window.ResizeObserver) new ResizeObserver(refit).observe(lost);

  // Bring *old* in line with *fresh* in place, so the box being typed in
  // keeps its focus, caret and keyboard, and a list keeps its scroll.
  function key(node) {
    return node.nodeType === 1 ? (node.getAttribute("data-id") || node.getAttribute("data-row") || "") : "";
  }

  function morph(old, fresh) {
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

  // The Ship, Player and Info tabs are cut into blocks at their headings:
  // the part above the first heading (the ship's name, speed and shield ring)
  // and one block a heading. tablet.css lays the blocks out for the shape of
  // the screen: side by side in landscape, one under another in portrait.
  const BLOCKED_TABS = new Set(["ship", "player", "info"]);
  const BLOCK_HEADING = "scoTelemetryHeading";
  // The Ship tab stays one block: in landscape its groups (state, power...)
  // go on under the Boost bar, beside the shield ring.
  const ONE_BLOCK_TABS = new Set(["ship"]);

  // The ship's state as icons (sco_telemetry.ShipSection.state_parts), each
  // named by its text; a dimmed one is off.
  const STATE_ICONS = {
    flying: '<path d="M12 3 19 20 12 16 5 20Z"/>',
    landed: '<path d="M12 4 17 15 12 12.5 7 15Z"/><path d="M3 20H21"/>',
    gear_up: '<path d="M12 9V2M9 5l3-3 3 3"/><circle cx="12" cy="16" r="4"/>',
    gear_down: '<path d="M12 2v7M9 6l3 3 3-3"/><circle cx="12" cy="16" r="4"/>',
    lights_on: '<circle cx="12" cy="10" r="5"/><path d="M10 17h4M10 20h4M12 1.5V3M3 10h1.5M19.5 10H21M5.6 3.6l1 1M18.4 3.6l-1 1"/>',
    lights_off: '<circle cx="12" cy="10" r="5"/><path d="M10 17h4M10 20h4"/>',
    doors_locked: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    doors_unlocked: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.7-1.5"/>',
    decoys: '<circle cx="12" cy="12" r="2"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9M5.6 18.4l2.9-2.9M15.5 8.5l2.9-2.9"/>',
    noise: '<path d="M4 9h4l5-4v14l-5-4H4Z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11"/>',
  };
  const STATE_OFF = new Set(["lights_off", "doors_unlocked"]);

  function drawTab(node, tab) {
    if (!node || !BLOCKED_TABS.has(tab) || node.t !== "col") return draw(node, tab);
    const blocks = el("div", { class: "blocks" });
    let block = el("div", { class: "block hero" });
    for (const kid of node.kids || []) {
      if (kid.t === "label" && kid.name === BLOCK_HEADING && !ONE_BLOCK_TABS.has(tab)) {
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
    if (!node) return el("div", { class: "empty" }, "…");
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
      // The warning lights fill the row, each as wide as the next, as in the drawer.
      const lights = node.cells.length > 0 && node.cells.every((cell) => cell.n.pill);
      const columns = lights ? `repeat(${Math.max(...node.cells.map((cell) => cell.c)) + 1}, minmax(0, 1fr))`
        : node.stretch.length
          ? node.stretch.map((weight) => (weight > 0 ? `minmax(0, ${weight}fr)` : "auto")).join(" ")
          : "auto";
      const grid = el("div", { class: lights ? "grid lights" : "grid",
        style: `grid-template-columns: ${columns}` });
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
      if (node.pill) {
        const fill = node.pill.fill;
        return el("div", {}, el("span", { class: "pill",
          style: `border-color: ${node.pill.edge}; background: ${fill || "transparent"};`
            + ` color: ${fill ? "var(--bg)" : node.pill.edge}` }, node.text));
      }
      let style = `color: ${node.color}; font-size: ${node.px * SCALE}px;`;
      if (node.bold) style += " font-weight: 700;";
      let names = "label";
      if (!node.wrap) names += " nowrap";
      if (node.right) names += " right";
      if (HEADINGS.has(node.name)) names += " heading";
      return el("div", { class: names, style }, node.text);
    },
    bar(node) {
      const width = Math.round((node.level || 0) * 100);
      return el("div", { class: "bar" },
        el("div", { style: `width: ${width}%; background: ${node.color}` }));
    },
    rose(node) {
      const ns = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(ns, "svg");
      svg.setAttribute("class", "rose");
      // The place *r* from the ring's middle at *deg*, further out by *wide*
      // at the sides and by *high* above and below.
      const point = (deg, r = 27, wide = 0, high = 0) => {
        const rad = (deg * Math.PI) / 180;
        const [dx, dy] = [Math.cos(rad), -Math.sin(rad)];
        return [40 + dx * (r + wide * Math.abs(dx)), 40 + dy * (r + high * Math.abs(dy))];
      };
      const room = { wide: 8, high: 3.5 };   // half of what a face's percent takes
      let half = 40;           // half the picture's width: more for a percent at a side
      for (const [start, span, face, color] of node.arcs) {
        const [x1, y1] = point(start);
        const [x2, y2] = point(start + span);
        const path = document.createElementNS(ns, "path");
        path.setAttribute("d", `M ${x1} ${y1} A 27 27 0 ${span > 180 ? 1 : 0} 0 ${x2} ${y2}`);
        path.setAttribute("fill", "none");
        path.setAttribute("stroke", color);
        path.setAttribute("stroke-opacity", String(0.3 + 0.7 * face));
        path.setAttribute("stroke-width", "5");
        path.setAttribute("stroke-linecap", "round");
        svg.append(path);
        // The face's percent just outside its arc, as the drawer shows it: past
        // the ring by half the room it takes, so a wide "100 %" clears the ring
        // at the sides too (the drawer's _label_spot).
        const [tx, ty] = point(start + span / 2, 32, room.wide, room.high);
        half = Math.max(half, Math.abs(tx - 40) + room.wide);
        const text = document.createElementNS(ns, "text");
        text.setAttribute("x", String(tx));
        text.setAttribute("y", String(ty));
        text.setAttribute("fill", color);
        text.setAttribute("font-size", "5");
        text.setAttribute("text-anchor", "middle");
        text.setAttribute("dominant-baseline", "central");
        text.textContent = `${Math.round(face * 100)} %`;
        svg.append(text);
      }
      // The ship's own top view sits inside the ring as an <img> beside the
      // <svg>, so morph() keeps it and the tablet does not fetch it again.
      if (!node.top) {
        const hull = document.createElementNS(ns, "polygon");
        hull.setAttribute("points", "40,28 48,50 40,45 32,50");
        hull.setAttribute("fill", "none");
        hull.setAttribute("stroke", node.color);
        hull.setAttribute("stroke-width", "1.4");
        svg.append(hull);
      }
      svg.setAttribute("viewBox", `${40 - half} 0 ${2 * half} 80`);
      const box = el("div", { class: "rosebox", style: `--wide: ${half / 40}` });
      if (node.top) box.append(el("img", { class: "top", src: node.top, alt: "" }));
      box.append(svg);
      return box;
    },
    states(node) {
      const row = el("div", { class: "states" });
      for (const item of node.items) {
        const chip = el("span", { class: STATE_OFF.has(item.icon) ? "state off" : "state",
          title: item.text, "aria-label": item.text, role: "img" });
        const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        icon.setAttribute("viewBox", "0 0 24 24");
        icon.innerHTML = STATE_ICONS[item.icon] || "";
        chip.append(icon);
        if (item.count !== null && item.count !== undefined) chip.append(el("b", {}, String(item.count)));
        row.append(chip);
      }
      return row;
    },
    maker(node) {
      const row = el("div", { class: "maker" });
      if (node.logo) row.append(el("img", { src: node.logo, alt: "" }));
      row.append(el("span", { style: `color: ${node.color}` }, node.name));
      return row;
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
  // it, and the button beside the tabs does it again after the tablet left
  // it. A page opened from the home screen is full screen already (the
  // manifest asks for it), and a browser without the Fullscreen API (Safari
  // on an iPhone) gets no button: there, Add to Home Screen does it.
  const root = document.documentElement;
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
  // lays itself out again at that size (the tabs bar keeps its size). The
  // browser's own pinch only magnifies, so it is held off; each tablet keeps
  // its own zoom. A double tap with two fingers goes back to 100 %.
  const ZOOM_KEY = "scoTablet.zoom";
  const ZOOM_MIN = 0.6;
  const ZOOM_MAX = 2.5;
  const zoomTip = el("div", { id: "zoomtip", hidden: "" });
  document.body.append(zoomTip);
  // A page that fills the screen keeps a zoom of its own: one picked before, to
  // make up for the room that was left, would only push the tabs off it.
  const zoomKey = () => (meta && meta.scale ? `${ZOOM_KEY}.fitted` : ZOOM_KEY);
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
    if (pinch.moved) setZoom(pinch.zoom * ratio, true);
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
  document.getElementById("zoomout").addEventListener("click", () => setZoom(zoom - 0.1, true));
  document.getElementById("zoomin").addEventListener("click", () => setZoom(zoom + 0.1, true));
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

  poll();
})();

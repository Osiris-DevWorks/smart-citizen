// The overlay drawer's tabs on a tablet (#654). Smart Citizen reads each
// drawer tab as it stands and serves it as JSON at /state; this page draws it
// at the tablet's size, in portrait or landscape, and sends a tap or typing
// back to /action, where Smart Citizen does it in the drawer.
"use strict";
(() => {
  const SCALE = 1.35;          // the drawer's 12 px text is 16 px here
  const POLL_MS = 500;
  const RETRY_MS = 1500;
  const TYPE_MS = 250;         // typing is sent this long after the last key
  const TYPED_KEEP_MS = 3000;  // what was typed wins this long over an older page
  // The labels a maker theme draws in its heading font, by their Qt names.
  const HEADINGS = new Set(["scoTelemetryTitle", "scoTelemetryHeading"]);

  const tabsNav = document.getElementById("tabs");
  const page = document.getElementById("page");
  const lost = document.getElementById("lost");
  const full = document.getElementById("full");

  let meta = null;
  let metaText = "";
  let version = 0;
  let asked = "";
  let tabs = {};
  let current = localStorage.getItem("scoTablet.tab") || "";
  const opened = new Map();    // tree row id -> open
  const typed = new Map();     // box id -> {text, at, timer}
  let wake = null;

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

  async function poll() {
    for (;;) {
      try {
        const asking = wanted().join(",");
        // Tabs not asked for last time come whole, even when nothing changed
        // (the first answer names the tabs before the page knows which shows).
        if (asking !== asked) version = 0;
        asked = asking;
        const url = `/state?v=${version}&tabs=${encodeURIComponent(asking)}`;
        const answer = await fetch(url, { cache: "no-store" });
        if (answer.status === 200) {
          const body = await answer.json();
          version = body.version;
          tabs = body.tabs || {};
          takeMeta(body.meta);
          render();
        }
        lost.hidden = true;
        await sleep(POLL_MS);
      } catch (error) {
        lost.textContent = meta ? meta.texts.lost : "Smart Citizen cannot be reached. Trying again...";
        lost.hidden = false;
        await sleep(RETRY_MS);
      }
    }
  }

  function send(tab, path, kind, value) {
    const body = JSON.stringify({ tab, path, kind, value });
    return fetch("/action", { method: "POST", headers: { "Content-Type": "application/json" }, body })
      .catch(() => {})
      .finally(() => { if (wake) setTimeout(wake, 120); });
  }

  // -- the tab bar ----------------------------------------------------------

  function takeMeta(next) {
    if (!next) return;
    drawSafe(next.safe || null);
    next = Object.assign({}, next);
    delete next.safe;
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
    full.title = next.texts.fullscreen;
    full.setAttribute("aria-label", next.texts.fullscreen);
    for (const [id, text] of [["zoomin", next.texts.zoom_in], ["zoomout", next.texts.zoom_out]]) {
      const button = document.getElementById(id);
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

  function el(tag, cls, text) {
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
    const panel = el("div", next.advisor ? "safePanel adv" : "safePanel");
    panel.setAttribute("role", "alertdialog");
    if (next.advisor) {
      const adv = next.advisor;
      panel.append(el("h3", "", adv.title));
      const list = el("ol");
      for (const line of adv.lines) list.append(el("li", "", line));
      panel.append(list);
      const bar = el("div", "safeTimer");
      const fill = el("div");
      fill.style.width = `${Math.max(0, Math.min(100, (adv.left / Math.max(1, adv.total)) * 100))}%`;
      bar.append(fill);
      panel.append(bar, el("div", "safeLeft", adv.closes));
    } else {
      panel.append(el("h3", "", next.title));
      panel.append(el("p", "safeMsg", next.message));
      const steps = el("div", "safeSteps");
      for (const step of next.steps) {
        const live = step.state === "now" && step.button;
        const node = el(live ? "button" : "div",
          `safeStep ${step.state === "now" ? (step.button ? "now" : "wait") : step.state}`);
        if (live) {
          node.type = "button";
          node.disabled = next.sending;
          node.addEventListener("click", () => send(next.tab, `step:${step.id}`, "press"));
        }
        node.append(el("span", "", (step.state === "done" ? "✓ " : "") + step.label),
          el("small", "", step.tip));
        steps.append(node);
      }
      panel.append(steps);
      if (next.note) panel.append(el("p", "safeNote", next.note));
    }
    safe.append(panel);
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
      face.load().then((loaded) => document.fonts.add(loaded)).catch(() => {});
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
    if (!tab) {
      content = el("div", { class: "empty" }, meta ? meta.texts.none : "");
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
  }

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
      return el("div", { class: "col" }, ...node.kids.map((kid) => draw(kid, tab)));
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
      svg.setAttribute("viewBox", "0 0 80 80");
      svg.setAttribute("class", "rose");
      const point = (deg, r = 27) => {
        const rad = (deg * Math.PI) / 180;
        return [40 + r * Math.cos(rad), 40 - r * Math.sin(rad)];
      };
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
        // The face's percent just outside its arc, as the drawer shows it.
        const [tx, ty] = point(start + span / 2, 35.5);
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
      const box = el("div", { class: "rosebox" });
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
      const tree = el("div", { class: "tree" });
      const heads = (node.heads || []).filter((_, column) => !node.hidden.includes(column));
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
  let zoom = clampZoom(Number(localStorage.getItem(ZOOM_KEY)) || 1);
  let pinch = null;
  let tipTimer = 0;
  let lastTwoTap = 0;

  function clampZoom(value) {
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(value * 20) / 20));
  }

  function setZoom(value, show) {
    zoom = clampZoom(value);
    page.style.zoom = zoom === 1 ? "" : String(zoom);
    localStorage.setItem(ZOOM_KEY, String(zoom));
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

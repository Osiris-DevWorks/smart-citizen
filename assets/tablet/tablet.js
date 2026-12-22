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
        const url = `/state?v=${version}&tabs=${encodeURIComponent(wanted().join(","))}`;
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
        content.append(el("section", {}, el("h2", {}, label), draw(tabs[part], part)));
      }
    } else {
      content = draw(tabs[tab.name], tab.name);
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
      svg.setAttribute("viewBox", "0 0 64 64");
      svg.setAttribute("class", "rose");
      const point = (deg) => {
        const rad = (deg * Math.PI) / 180;
        return [32 + 27 * Math.cos(rad), 32 - 27 * Math.sin(rad)];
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
      }
      // The ship's own top view sits inside the ring as an <img> beside the
      // <svg>, so morph() keeps it and the tablet does not fetch it again.
      if (!node.top) {
        const hull = document.createElementNS(ns, "polygon");
        hull.setAttribute("points", "32,20 40,42 32,37 24,42");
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

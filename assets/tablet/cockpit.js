// The tablet view's cockpit (4.1.0): draws its pages. What is on each page comes
// from src/gui/sco_cockpit.py, as a tree of plain parts with their texts; the
// overlay drawer draws the same trees (src/gui/sco_cockpit_page.py). tablet.js puts
// what is made here on the screen, and does the presses with taps.js: each key names
// its control in its data- attributes. PARTS has the parts, by the names Python gives
// them.
"use strict";
var Cockpit = (el, svg) => {
  let icons = {};              // name -> the path of its picture
  let solid = [];              // the names of those that are filled, and not lines
  let tap = null;              // tap("gear"): the choice tapped a moment ago, while the app does not say so yet
  let turn = null;             // the heading the tape stands at, on past 360 as the ship goes round

  const icon = (name) => (icons[name] ? svg("svg", { class: solid.includes(name) ? "icon solid" : "icon",
    viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: icons[name] })) : null);
  const draw = (part) => PARTS[part.t](part);
  const drawn = (parts) => parts.map(draw);

  // -- a control ----------------------------------------------------------------

  // A key: one with "ends" is on one of two things, and a press switches it over;
  // any other has a choice of its own, lit while the control is on it. Only those
  // with a reading have "on". A press on one that is lit asks for its "again", where it
  // has one, with the choice that it takes back, and opens no page. One that "asks" only
  // says which mode it needs first. "under" is a small line below its name. A "disabled"
  // one takes no press (buttonAt in taps.js).
  function key(one) {
    const label = [icon(one.icon), el("span", {}, one.name, one.under ? el("small", {}, one.under) : null)];
    const tapped = tap(one.control);
    let on = one.on;
    if (tapped && on !== undefined) on = tapped === (one.ends ? one.ends[1] : one.choice);
    const again = on && one.again;
    const attrs = { type: "button", class: one.wide ? "key wide" : "key",
      "data-id": one.ends ? one.control : `${one.control}:${one.choice}`, "data-control": one.control,
      "data-choice": one.ends ? one.ends[on ? 0 : 1] : again ? `${again}:${one.choice}` : one.choice };
    if (on !== undefined) attrs["aria-pressed"] = String(on);
    if (one.asks) attrs["data-asks"] = "1";
    if (one.disabled) attrs["aria-disabled"] = "true";
    if (one.opens && !again) attrs["data-opens"] = one.opens;
    return el("button", attrs, ...label);
  }

  // How many letters the longest word has, a wide Cyrillic one counted for what it
  // takes. A key in a block is never narrower than that, and one that shares a width
  // with others draws it as small as it needs. A word of Chinese, Japanese or Korean goes
  // on two lines anywhere, but where it is to stay *whole* a letter of it takes the room of two.
  const letters = (word, whole) => [...word].reduce((sum, letter) => sum
    + (letter >= "\u0400" && letter <= "\u04FF" ? 1.15 : whole && letter >= "\u1100" ? 1.9 : 1), 0);
  const longest = (names, whole) => Math.max(...names.map((name) => Math.max(
    ...name.split(/\s+/).map((word) => letters(word, whole))))).toFixed(1);

  // -- the instruments ------------------------------------------------------------

  // The heading on a tape that turns under a mark. It goes the short way round, so
  // that past north it does not run back over all of it.
  const TAPE_STEP = 5;         // pixels a degree
  const TAPE_REACH = 90;       // degrees to each side, past the edge of the widest panel
  const POINTS = { 0: "N", 90: "E", 180: "S", 270: "W" };
  const around = (degrees) => ((degrees % 360) + 360) % 360;
  const three = (degrees) => String(degrees).padStart(3, "0");

  function tape(part) {
    turn = turn === null ? part.at : turn + around(part.at - turn + 180) - 180;
    const middle = Math.round(turn / 15) * 15;
    const ticks = [];
    for (let at = middle - TAPE_REACH; at <= middle + TAPE_REACH; at += 5) {
      const named = around(at) % 15 === 0;
      ticks.push(el("span", { class: named ? "named" : "", style: `left: ${at * TAPE_STEP}px` },
        named ? POINTS[around(at)] || three(around(at)) : ""));
    }
    return el("div", { class: "tape" },
      el("div", { class: "ticks", style: `transform: translateX(${(-turn * TAPE_STEP).toFixed(1)}px)` }, ...ticks),
      el("b", {}, three(Math.round(part.at) % 360)));
  }

  // The shields round the ship from above, bow up: an arc a face, as much of it lit
  // as is left. The ship is a picture of its own, which stays as they change.
  const VIEW = "-150 -118 300 236";
  const RING = 84;

  function rose(part) {
    const span = 360 / part.faces.length - 18;
    const spot = (degrees, across, down) => {
      const angle = degrees * Math.PI / 180;
      return [(across * Math.sin(angle)).toFixed(1), (-down * Math.cos(angle)).toFixed(1)];
    };
    const arcs = [];
    for (const [level, text, look, middle] of part.faces) {
      const d = `M${spot(middle - span / 2, RING, RING).join(" ")}A${RING} ${RING} 0 ${span > 180 ? 1 : 0} 1 `
        + spot(middle + span / 2, RING, RING).join(" ");
      const [x, y] = spot(middle, 122, 106);       // clear of the ring, "100 %" too
      arcs.push(svg("path", { d, class: "track" }),
        svg("path", { d, class: look, pathLength: "100", "stroke-dasharray": `${level * 100} 100` }),
        svg("text", { x, y: String(Number(y) + 6), "text-anchor": "middle" }, text));
    }
    return el("div", { class: "rose" },
      svg("svg", { viewBox: VIEW, "aria-hidden": "true" }, part.top
        ? svg("image", { href: part.top, x: "-66", y: "-66", width: "132", height: "132" })
        : svg("text", { class: "total", y: "12", "text-anchor": "middle" }, part.total)),
      svg("svg", { viewBox: VIEW, role: "img", "aria-label": part.name }, ...arcs));
  }

  const lamp = (lit) => el("span", { class: lit[1] }, lit[0]);

  // How wide the names of the levels among *parts* are to be, so that their bars start together.
  const levels = (parts) => `--longest: ${longest(["", ...parts.filter((one) => one.t === "gauge").map((one) => one.name)],
    true)}ch`;

  const PARTS = {
    stack: (part) => el("div", { class: part.kids.some((kid) => kid.t === "row") ? "stack choices" : "stack",
      style: levels(part.kids) }, ...drawn(part.kids)),
    beside: (part) => el("div", { class: "beside" }, ...drawn(part.kids)),
    words: (part) => el("p", { class: part.look }, part.text),
    fact: (part) => el("div", { class: "fact" }, el("span", { style: `--longest: ${longest([part.name], true)}ch` }, part.name),
      el("b", { class: part.look }, part.text)),
    figure: (part) => el("div", { class: "figure" },
      el("div", { class: "big" }, part.text, part.unit ? el("small", {}, part.unit) : null),
      el("p", { class: "hint" }, part.name)),
    gauge: (part) => el("div", { class: part.look ? `gauge ${part.look}` : "gauge" }, el("span", {}, part.name),
      el("i", {}, el("i", { style: `width: ${part.level * 100}%` })), el("b", {}, part.text)),
    // As many side by side as go, or no more than part.across.
    lamps: (part) => el("div", part.across ? { class: "lamps", style: `--across: ${part.across}` }
      : { class: "lamps words", style: `--longest: ${longest(part.lamps.map((lit) => lit[0]))}ch` },
    ...part.lamps.map(lamp)),
    gun: (part) => el("div", { class: "gun" }, el("i", {}, part.number), el("b", {}, part.name),
      el("div", { class: "lamps", style: `--across: ${part.lamps.length}` }, ...part.lamps.map(lamp))),
    // Where a quantum jump goes, and what the drive does.
    jump: (part) => el("div", { class: "jump" }, el("div", { class: "big" }, part.to),
      part.state ? el("b", {}, part.state) : null),
    instruments: (part) => el("div", { class: "instruments",
      style: `--sides: ${part.sides.filter((side) => side.length).length}` },
    ...part.sides.map((side, i) => (side.length ? el("div", { class: ["left", "middle", "right"][i],
      style: levels(side) }, ...drawn(side)) : null))),
    tape,
    rose,
    keys: (part) => el("div", { class: "keys", style: `--longest: ${longest(part.keys.map((one) => one.name))}ch` },
      ...part.keys.map(key)),
    // "across" is for the modes on a phone, where it takes several lines: none is left by
    // itself in one.
    joined: (part) => el("div", { class: "joined", "data-control": part.keys[0].control,
      style: `--count: ${part.keys.length}; --across: ${part.keys.length === 4 ? 2 : 3}; --letters: ${longest(part.keys.map((one) => one.name))}` },
    ...part.keys.map(key)),
    row: (part) => el("div", { class: "choice" }, el("span", {}, part.name), PARTS.joined(part)),
  };

  // -- a page -----------------------------------------------------------------------
  // On a screen lying down its lines are under each other, each with its part of the
  // height that is left and its panels as wide as theirs of the line. Upright cockpit.css
  // takes the lines apart, and the half panels go two to a line.

  let alone = null;            // the half panel that has none beside it, and gets the whole line

  // One in the place of several has the gaps between them too.
  const places = (one) => [].concat(one.wide);

  function panel(one) {
    const head = one.title ? el("h2", {}, one.title, one.aside ? el("span", {}, one.aside) : null) : null;
    const kind = one.half && one !== alone ? "panel half" : "panel";
    return el("section", { class: one.late ? `${kind} late` : kind, style: `--places: ${places(one).length}` },
      head, ...drawn(one.kids));
  }

  function sheet(all) {
    const halves = [].concat(...all.map((line) => line.panels)).filter((one) => one.half);
    const keys = (one) => one.kids.reduce((sum, kid) => sum + (kid.keys || []).length, 0);
    // The one that makes the most of it.
    alone = halves.length % 2 ? halves.reduce((most, one) => (keys(one) >= keys(most) ? one : most)) : null;
    return el("div", { class: "sheet" }, ...all.map((line) => el("div", {
      class: line.shares ? "line shares" : "line",
      style: `--grows: ${line.grows}; --cols: ${[].concat(...line.panels.map(places)).map((wide) => `minmax(0, ${wide}fr)`).join(" ")}` },
    ...line.panels.map(panel))));
  }

  return {
    icon,
    takeIcons(all, filled = []) { icons = all; solid = filled; },
    // The page, or why there is nothing on it.
    page(tree, tapped) {
      tap = tapped;
      return tree.lines && tree.lines.length ? sheet(tree.lines) : el("div", { class: "empty" }, tree.says || "");
    },
    // What is over it: the ship or the place, and the ship's modes.
    strip(tree, tapped) {
      tap = tapped;
      const title = tree.title;
      const logo = title && title.logo ? el("img", { src: title.logo, alt: "", class: title.white ? "white" : "",
        width: String(title.size[0]), height: String(title.size[1]) }) : null;
      return [title ? el("div", { class: "title" }, logo,
        el("b", {}, title.text, title.small ? el("small", {}, title.small) : null)) : null,
      ...drawn(tree.modes)].filter((part) => part);
    },
  };
};

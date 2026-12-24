// What a finger on the tablet view's cockpit (4.1.0) comes to: whether it presses a key
// (Fingers, told of the browser's events by Listen), what becomes of that press (Taps, by
// the app's Clock) and the line that says what stopped one (Note), the page Auto switch goes
// to (Follow), how far down a page is (Rests) and how it was drawn to fit (Looks). Each is
// handed what it needs of the page by tablet.js, and tests/test_sco_cockpit.py runs it in Qt's
// JavaScript engine.
"use strict";

// For so long a finger is on its way. Where another key stood it was meant for that one:
// Auto switch opened another page, or a line came up over the keys, and All power may be
// there now. The overlay has the same (Places in sco_cockpit_page.py).
var SETTLE_MS = 700;

// A press is a finger, or the mouse, that goes down on a key and is let go on that same
// one. Not the browser's click, which would be whatever the finger is over by then:
// another control, when the ship left mining mode in between. Times are the events' own.
var Fingers = () => {
  const SLOP = 14;             // a finger that moved further was not tapping
  const TOGETHER_MS = 60;      // two down this close are one gesture, not two taps
  const GLIDE_MS = 100;        // a page that moved this short a time ago is still gliding
  const NEAR = 5;              // of the gap round a key: a finger there meant it
  const downs = new Map();     // pointer -> the key it went down on, and where
  let stand = null;            // how the keys stand by the last drawing, each { id, left, top, right, bottom }
  let stood = [];              // and stood before it: { until, keys, moved }, *moved* by itself
  let scrolled = 0;            // how far down the page is, by its last drawing or scroll
  let last = -Infinity;        // when one went down, on a key or beside them
  let glided = -Infinity;
  let moved = -Infinity;

  // The player moved the keys: they look where they want to now. What moved by itself still
  // counts, since they can have been scrolling yet as Auto switch opened the page.
  function forget() {
    stand = null;
    stood = stood.filter((one) => one.moved);
  }

  function glide(at, to) {
    if (to === scrolled) return;
    scrolled = to;
    glided = at;
    forget();
  }

  // Whether these keys stand as those do.
  const alike = (these, those) => these.length === those.length && these.every((one) => those.some((other) => (
    other.id === one.id && ["left", "top", "right", "bottom"].every((side) => Math.abs(other[side] - one[side]) < 2))));

  // Whether another key than *id* stood there a moment ago. Something else than a drawing
  // can have moved them since the last one: a picture that came, or a font.
  const another = (id, x, y, at) => [...stood, { until: at, keys: stand || [] }].some(({ until, keys }) => {
    const there = at - until < SETTLE_MS ? keys.filter((one) => x > one.left - NEAR && x < one.right + NEAR
      && y > one.top - NEAR && y < one.bottom + NEAR) : [];
    return there.length > 0 && !there.some((one) => one.id === id);
  });

  return {
    // The page was drawn again: the keys that can be seen, as they stood right *before* and
    // stand *after*. *own*: the player opened this page. *from* and *to*: how far down it
    // was, and is.
    draws(at, before, after, own, from, to) {
      glide(at, from);
      const until = at;
      stood = own ? [] : [...stood.filter((one) => at - one.until < SETTLE_MS),
        ...[stand || [], before].map((keys) => ({ until, keys, moved: !alike(keys, after) }))];
      stand = after;
      scrolled = to;
    },
    // The player zoomed it.
    zooms: forget,
    // All of it moved on the glass: the browser's bars went as the first tap made it full
    // screen, or the tablet was turned.
    moves(at) { moved = at; },
    // The page scrolled, *to* so far down: not by itself, which draws() told of. A finger
    // that comes down now is there to stop it.
    glides(at, to) { glide(at, to); },
    // *key.over*: one over the page, which does not glide with it. *spot*: the place in
    // the pixels that the keys are measured in, where those are others.
    down(pointer, key, x, y, at, spot = [x, y]) {
      const together = at - last < TOGETHER_MS;
      last = at;
      if (together) downs.clear();
      else if (key && (key.over || at - glided >= GLIDE_MS) && at - moved >= SETTLE_MS
        && !another(key.id, ...spot, at)) downs.set(pointer, { key, x, y });
    },
    // Let go over the key *id*: the key that this pressed, or null.
    up(pointer, id, x, y) {
      const down = downs.get(pointer);
      downs.delete(pointer);
      return down && down.key.id === id && Math.hypot(x - down.x, y - down.y) <= SLOP ? down.key : null;
    },
    // The browser took it, to scroll or to zoom with.
    cancel(pointer) { downs.delete(pointer); },
    clear() { downs.clear(); },
    held: () => [...downs.values()].map((down) => down.key.id),
  };
};

// Every way to a key: the browser's own events, for *fingers*. *read*(button) says which
// key that is, *press*(key) is told of each press, and *tint*() of what is held down now.
// *pixels*(button): how many of those that its box is measured in go to one of the finger's
// (Fit.pixels).
var Listen = (window, room, fingers, { read, press, tint, pixels }) => {
  const { document, performance } = window;
  const buttonAt = (node) => (node && node.closest ? node.closest("button[data-control]:not([aria-disabled])") : null);

  // When it happened, by the page's own clock: not every browser has counted an
  // event's time from the same moment, and with another one no tap would count.
  function when(event) {
    const now = performance.now();
    const age = now - event.timeStamp;
    return age >= 0 && age < 1000 ? event.timeStamp : now;
  }

  // Where the finger is, in the pixels that a key's box is measured in.
  const spotOn = (button, { clientX, clientY }) => [clientX, clientY].map((at) => at * pixels(button));

  room.addEventListener("scroll", (event) => fingers.glides(when(event), room.scrollTop), { passive: true });
  document.addEventListener("pointerdown", (event) => {
    const button = event.button === 0 ? buttonAt(event.target) : null;
    fingers.down(event.pointerId, button && read(button), event.clientX, event.clientY, when(event),
      button ? spotOn(button, event) : undefined);
    tint();
  });
  window.addEventListener("pointercancel", (event) => { fingers.cancel(event.pointerId); tint(); });
  window.addEventListener("pointerup", (event) => {
    const button = buttonAt(document.elementFromPoint(event.clientX, event.clientY));
    const key = fingers.up(event.pointerId, button && button.dataset.id, event.clientX, event.clientY);
    tint();
    if (key) press(key);
  });
  // The space bar or Enter on one, once however long it is held. A finger's or the
  // mouse's own click is done by now, and must not leave the key to the keyboard.
  document.addEventListener("click", (event) => {
    const button = buttonAt(event.target);
    if (!button) return;
    if (event.detail === 0) press(read(button));
    else button.blur();
  });
  document.addEventListener("keydown", (event) => { if (event.repeat && buttonAt(event.target)) event.preventDefault(); });
  // A finger held on a control is no right click.
  document.addEventListener("contextmenu", (event) => { if (buttonAt(event.target)) event.preventDefault(); });
};

// The line that says what stopped a press, over the page's end, for as long as the app says
// it. It moves no key, and a finger that was on its way as it came goes through it, or is
// down on one yet (*held*()). A later tap on it closes it, and presses nothing that is under
// it. Nor does the next one there for a moment: a double tap is one on the line. The overlay
// has the same (Note in sco_cockpit_page.py). *show*(text, solid) draws it, "" for none,
// *solid* while it takes the taps, which it can with no text.
var Note = (show, later, held) => {
  let said = "";               // the app's word
  let text = "";               // what shows of it
  let solid = false;
  let turn = 0;

  function turns(to, next) {
    text = to;
    turn += 1;
    show(text, solid);
    if (solid === next) return;
    const mine = turn;
    const due = () => {
      if (mine !== turn) return;
      if (next && held()) {
        later(due, 50);
        return;
      }
      solid = next;
      show(text, solid);
    };
    later(due, SETTLE_MS);
  }

  return {
    // The app's word now, "" for none. Whether it says something new.
    says(note) {
      if (note === said) return false;
      said = note;
      if (note || text) turns(note, note !== "");
      return note !== "";
    },
    // A tap on it: whether there was something to close. The app has to hear of that, or
    // what it says of the next press in the same words would be nothing new.
    close() {
      if (!text) return false;
      turns("", false);
      return true;
    },
  };
};

// How far down a page is, past a moment that the game has no word of the ship: there is
// nothing on it then, and it is at its top.
var Rests = () => {
  let down = 0;
  let silent = false;

  return {
    // It is drawn again, *from* so far down. *same*: it is the page from before. *says*: it
    // only says why it shows nothing. Gives how far down it goes back to, null to stay.
    drawn(from, same, says) {
      if (!silent) down = same ? from : 0;
      const back = same && silent && !says ? down : null;
      if (!same) down = 0;
      silent = says;
      return back;
    },
  };
};

// How each page is drawn to fit on a screen of each size it was on: closer together, and how
// much smaller, 0 for one that scrolls all the same. That stays, or a page would come and go
// with what the game brings and takes, until something changed for good: the language, the
// theme or its font, or what the app counts for it (another ship, readings picked with the
// gear, the controls on or off).
var Looks = () => {
  const closer = new Set();
  const smaller = new Map();
  const gave = new Map();      // how tall the ones were that scroll, as that was found
  let counted;

  const forget = () => {
    closer.clear();
    smaller.clear();
    gave.clear();
  };

  return {
    closer,
    smaller,
    forget,
    // Even at its smallest it is too tall, and it is so *tall* at its usual size.
    scrolls(page, tall) {
      smaller.set(page, 0);
      gave.set(page, tall);
    },
    // Whether one that is so *tall* now can fit when it is drawn smaller. Not one that scrolls,
    // but with less on it than it had then: it did for as long as the player was in that ship.
    tries: (page, tall) => smaller.get(page) !== 0 || tall < gave.get(page) - 1,
    // With each of the app's answers, undefined in one without a page of the cockpit.
    heard(count) {
      if (count === undefined || count === counted) return;
      counted = count;
      forget();
    },
  };
};

// Which of the keys keeps the most of them where they are as a page is drawn again, for how
// far each has moved by itself. The first one where several do. The overlay has the same.
var steadiest = (moves) => {
  const near = moves.map((by) => moves.filter((other) => Math.abs(by - other) < 1).length);
  return near.indexOf(Math.max(...near));
};

// The app's clock, by the time that comes with each of its answers. The one that came
// fastest knows it best.
var Clock = (now) => {
  const ahead = [];            // how far it is ahead of this one, by the last few

  return {
    said(time) {
      if (!time) return;
      ahead.unshift(time - now());
      ahead.length = Math.min(ahead.length, 10);
    },
    // The time *at* of this clock by the app's, or undefined before it has said any.
    at: (at) => (ahead.length ? at + Math.max(...ahead) : undefined),
  };
};

// The presses on their way. *send*(control, choice, at) hands the app one, made at that
// time, and gives a promise of whether it arrived. A control is lit as soon as it is
// pressed, before the app has said so, and goes by the app again a moment after the press
// arrived there, or at once when it got lost. Two presses of one control go out one after
// the other, so that they arrive in their order. *changed*() draws the page again.
var Taps = (send, changed, now, later) => {
  const KEEP_MS = 600;         // how long one stays lit without the app's word
  // One that had to wait so long is not sent, nor would the app take it: the ship has
  // moved on (LATE_S in tablet_server.py).
  const LATE_MS = 2500;
  const lit = new Map();       // control -> {choice, until}: what it was pressed on last
  const queue = new Map();     // control -> its last press, while that is on its way

  return {
    // The choice *control* was pressed on a moment ago, or null.
    on(control) {
      const tap = lit.get(control);
      return tap && now() < tap.until ? tap.choice : null;
    },
    clear() { lit.clear(); },
    // *lights*: the game says how this control stands, so it shows what was pressed.
    press(control, choice, lights) {
      const at = now();
      const sent = (queue.get(control) || Promise.resolve()).then(() => (
        now() - at > LATE_MS ? false : send(control, choice, at)));
      queue.set(control, sent);
      const tap = { choice, until: Infinity };
      if (lights) {
        lit.set(control, tap);
        changed();
      }
      sent.then((arrived) => {
        if (queue.get(control) === sent) queue.delete(control);
        if (!lights) return;
        if (!arrived) {
          if (lit.get(control) === tap) lit.delete(control);
          changed();
          return;
        }
        const keep = Math.max(KEEP_MS, 2 * (now() - at));    // longer on a slow Wi-Fi
        tap.until = now() + keep;
        later(changed, keep + 20);
      });
    },
  };
};

// Auto switch: the page to go to as what the player does changes (Doing in sco_cockpit.py),
// and only then, so one picked by hand stays until they do something else. The drawer goes
// by the same rules (set_telemetry in sco_overlay.py).
var Follow = () => {
  const pageFor = (doing) => (doing === "fight" ? "flight" : doing);
  let did = "";                // what they did when it was last asked, null once a tab is picked
  let known = "";              // what they did apart from a fight as that began, or as they picked a tab in it
  let came = false;            // the page that shows is one that Auto switch went to

  return {
    // A tab picked by hand, or with a press: whatever they did up to now is nothing new.
    picked() {
      did = null;
      came = false;
    },
    // The page to go to by the app's word on it, "" to stay. *here* is the page that
    // shows, "" for one that stays: any other tab, or Auto switch is off. *has* says whether
    // there is such a page: each can be switched off.
    next({ doing, apart }, here, has = () => true) {
      if (!doing || doing === did) return "";
      if (doing === "fight") known = apart;
      // Nor is a fight that is over, which takes it back only from where it went by itself.
      const stays = did === null || (did === "fight" && doing === known && !came);
      did = doing;
      const page = pageFor(doing);
      if (stays || !here || here === page || !has(page)) return "";
      came = true;
      return page;
    },
    // Where it goes as it is switched on.
    now(here, has = () => true) {
      const page = pageFor(did);
      if (!did || !here || here === page || !has(page)) return "";
      came = true;
      return page;
    },
  };
};

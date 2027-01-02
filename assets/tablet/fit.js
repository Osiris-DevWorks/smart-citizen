// How the tablet page suits the screen it is on: how large it is drawn and in
// what shape, and with Scale tabs with window size when undocked how large a tab
// is and in how many columns. Only sums, nothing of the page itself: tablet.js
// measures and draws. src/utils/sco_scale.py works the same out for a tab in a
// window on the PC, and a test holds the two together.
"use strict";
var Fit = (() => {
  const LARGEST = 12;
  const MOST_COLUMNS = 4;
  // A tablet's own screen, where a list is drawn at its usual size.
  const TABLET = 1280 * 800;
  // The least a list keeps across, so a phone's never runs out of room.
  const NARROWEST = 360;
  // The tablet the cockpit's pages are laid out for, lying down or upright. They
  // are drawn larger on a larger screen, and on a smaller tablet as much smaller
  // as a finger can still use. A phone gets them at their usual size, to scroll.
  const LONG = 1180;
  const SHORT = 820;
  const SMALLEST = 0.85;
  const PHONE = 500;           // a screen's shorter side, under which it is one
  // Room for a page's panels beside each other, and for two of them at all.
  const LYING = 780;
  const NARROW = 560;
  const RAIL = 104;            // the tabs, at the side of a screen lying down

  // An older browser (Safari until late in 2025) measures what is zoomed in pixels of its
  // own. How many of them go to one of the screen's, for a button that is *wide* by its box
  // and *own* by itself, drawn *zoom* times as large: 1 in any other browser.
  const pixels = (wide, own, zoom) => (Math.abs(wide / own - 1) < Math.abs(wide / own - zoom) ? 1 / zoom : 1);

  // How the page stands on a screen: *zoom* is how large it is drawn; the tabs are
  // at the *side*, or at the bottom; a page's panels lie beside each other
  // (*lying*), or go under each other two to a line, or on a *narrow* screen one;
  // *low* is one with little height for them.
  function shape(width, height) {
    const least = Math.min(width, height);
    const phone = least < PHONE;
    const zoom = phone ? 1 : Math.max(SMALLEST,
      Math.min(Math.max(width, height) / LONG, least / SHORT, LARGEST));
    const side = width >= height;
    const across = width / zoom - (side ? RAIL : 0);
    return { zoom, side, phone, lying: side && !phone && across >= LYING, narrow: across < NARROW,
      low: side && height / zoom < 700 };
  }

  // What a block of the cockpit's is made of, its keys and its lights: the gap
  // between two, the least and the most one is tall, how much wider than tall it
  // looks best, and the least one is wide: a key as its longest word says (0).
  const KEY = { gap: 8, short: 72, tall: 132, shape: 1.25, icon: 38, least: 0 };
  const LAMP = { gap: 6, short: 38, tall: 72, shape: 1.6, icon: 0, least: 46 };

  // How many of a block's *count* keys, or lights, go side by side, where
  // *fitting* do at most: as many as leave none by itself in the last row, or fewer
  // in more rows, all of them full, where *height* gives those a better shape.
  function keysAcross(count, fitting, width, height, piece = KEY) {
    const each = (rows) => Math.ceil(count / rows);
    const least = each(Math.max(fitting, 1));
    let best = each(least);
    let nearest = Infinity;
    for (let rows = least; rows <= count; rows += 1) {
      const across = each(rows);
      const tall = Math.min((height - piece.gap * (rows - 1)) / rows, piece.tall);
      if (rows > least && (across * rows !== count || tall < piece.short)) continue;
      const wide = (width - piece.gap * (across - 1)) / across;
      const off = Math.abs(Math.log(Math.max(wide, 1) / Math.max(tall, 1) / piece.shape));
      if (off < nearest) {
        best = across;
        nearest = off;
      }
    }
    return best;
  }

  // The smallest letters of a place's name.
  const LEAST_NAME = 20;

  // How large a place's name is written in *width*, where a short one has letters of
  // *big*: as large as goes on one line, or on two of half the height, so that a long
  // one takes no more of it. *wide* says how wide a text is in the big ones.
  function nameSize(name, wide, width, big) {
    const words = name.split(" ");
    const halves = words.map((_, i) => Math.max(wide(words.slice(0, i).join(" ")), wide(words.slice(i).join(" "))));
    const size = (lines, widest) => Math.min(big / lines, big * 0.98 * width / Math.max(widest, 1));
    return Math.max(size(1, wide(name)), size(2, Math.min(...halves)), LEAST_NAME);
  }

  function runHeight(heights, run, gap) {
    return run.reduce((sum, i) => sum + heights[i], 0) + gap * Math.max(run.length - 1, 0);
  }

  // Blocks in reading order cut into at most *columns* runs, so that the
  // tallest is as short as it can be: each run's places.
  function splitBlocks(heights, columns, gap) {
    const whole = heights.map((_, i) => i);
    if (columns <= 1 || heights.length < 2) return [whole];
    // As few runs as go within *limit*, and how tall the tallest is.
    const within = (limit) => {
      const runs = [[0]];
      let height = heights[0];
      let tallest = height;
      for (let i = 1; i < heights.length; i += 1) {
        if (height + gap + heights[i] <= limit) {
          runs[runs.length - 1].push(i);
          height += gap + heights[i];
        } else {
          runs.push([i]);
          height = heights[i];
        }
        tallest = Math.max(tallest, height);
      }
      return { runs, tallest };
    };
    // Halfway between what one block takes and what all of them do, again and
    // again: a cut that goes is held to its own tallest run, so it ends on that.
    let low = Math.max(...heights);
    let high = runHeight(heights, whole, gap);
    const first = within(low);
    if (first.runs.length <= columns) return first.runs;
    let best = [whole];
    while (high - low > 1e-6) {
      const middle = (low + high) / 2;
      const { runs, tallest } = within(middle);
      if (runs.length <= columns) {
        best = runs;
        high = tallest;
      } else {
        low = middle;
      }
    }
    return best;
  }

  const tallestOf = (heights, runs, gap) => Math.max(...runs.map((run) => runHeight(heights, run, gap)));

  // The columns that let the blocks be drawn largest in *width* by *height*,
  // and how large, never smaller than *least* (they *scroll* then). *size* has
  // the column, the gap between two blocks, the one between two columns, and
  // what else there is across and down.
  function bestColumns(heights, size, width, height, least) {
    let best = { runs: splitBlocks(heights, 1, size.gap), zoom: 0 };
    const most = Math.min(MOST_COLUMNS, Math.max(heights.length, 1));
    for (let columns = 1; columns <= most; columns += 1) {
      const across = width / (columns * size.column + (columns - 1) * size.between + size.across);
      if (columns > 1 && across < least) break;
      const runs = splitBlocks(heights, columns, size.gap);
      const tall = tallestOf(heights, runs, size.gap) + size.down;
      const zoom = Math.min(across, height / tall, LARGEST);
      if (zoom > best.zoom + 1e-6) best = { runs, zoom };
    }
    return { runs: best.runs, zoom: Math.max(best.zoom, least), scroll: best.zoom < least };
  }

  // How large a list is drawn: as the screen is against a tablet's, whichever
  // way up it is held, since there is always more of a list to show.
  function listZoom(width, height) {
    const zoom = Math.sqrt((width * height) / TABLET);
    return Math.max(1, Math.min(zoom, LARGEST, width / NARROWEST));
  }

  // How many columns of at least *column* a list of *rows* runs on in, with
  // room for *room* rows in each: no more than it needs.
  function listColumns(rows, room, width, column, between) {
    const most = Math.min(MOST_COLUMNS, Math.floor((width + between) / (column + between)));
    return Math.max(1, Math.min(most, Math.ceil(rows / Math.max(room, 1))));
  }

  // A list's rows in that many columns, read down each in turn. A heading at the
  // foot of one goes with the rows it is for, where the next has room for it.
  function dealRows(rows, columns) {
    const each = Math.ceil(rows.length / columns);
    const parts = [...Array(columns).keys()].map((i) => rows.slice(i * each, (i + 1) * each));
    parts.forEach((part, i) => {
      const last = part[part.length - 1], after = parts[i + 1];
      if (part.length > 1 && after && after.length < each && last.folds && last.open) {
        after.unshift(part.pop());
      }
    });
    return parts;
  }

  return { pixels, LARGEST, KEY, LAMP, LEAST_NAME, shape, keysAcross, nameSize, runHeight, splitBlocks, bestColumns,
    listZoom, listColumns, dealRows };
})();

// How large the tablet page draws a tab for the screen it is on, and in how
// many columns (Scale tabs with window size when undocked). Only sums, nothing of
// the page itself: tablet.js measures and draws. src/utils/sco_scale.py works the
// same out for a tab in a window on the PC, and a test holds the two together.
"use strict";
var Fit = (() => {
  const LARGEST = 12;
  const MOST_COLUMNS = 4;
  // A tablet's own screen, where a list is drawn at its usual size.
  const TABLET = 1280 * 800;
  // The least a list keeps across, so a phone's never runs out of room.
  const NARROWEST = 360;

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

  // Several tabs at once, each a box of blocks with *size*.box around it: side
  // by side, a tall one in more columns than a short one, or one under another
  // on an upright screen. Each box's runs, whichever lets them be largest, which
  // may be smaller than usual down to *least*. Where not even that shows them
  // all they keep their usual size, side by side when *beside*, and *scroll*.
  function bestBoxes(boxes, size, width, height, least, beside) {
    let best = null;
    const weigh = (stacked, runs) => {
      const tall = runs.map((run, i) => tallestOf(boxes[i], run, size.gap) + size.box.down);
      const wide = runs.map((run) => run.length * size.column
        + (run.length - 1) * size.between + size.box.across);
      const gaps = (boxes.length - 1) * size.box.gap;
      const sum = (lengths) => lengths.reduce((a, b) => a + b, 0) + gaps;
      const across = width / ((stacked ? Math.max(...wide) : sum(wide)) + size.across);
      const down = height / ((stacked ? sum(tall) : Math.max(...tall)) + size.down);
      const zoom = Math.min(across, down, LARGEST);
      if (!best || zoom > best.zoom + 1e-6) best = { stacked, runs, zoom, scroll: false };
      return tall;
    };
    const columns = boxes.map(() => 1);
    for (;;) {
      const runs = boxes.map((heights, i) => splitBlocks(heights, columns[i], size.gap));
      const tall = weigh(false, runs);
      const tallest = tall.indexOf(Math.max(...tall));
      if (columns[tallest] >= Math.min(MOST_COLUMNS, boxes[tallest].length)) break;
      columns[tallest] += 1;
    }
    for (let count = 1; count <= MOST_COLUMNS; count += 1) {
      weigh(true, boxes.map((heights) => splitBlocks(heights, count, size.gap)));
    }
    if (best.zoom >= least) return best;
    return { stacked: !beside, runs: boxes.map((heights) => splitBlocks(heights, 1, size.gap)), zoom: 1,
      scroll: true };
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

  return { LARGEST, runHeight, splitBlocks, bestColumns, bestBoxes, listZoom, listColumns };
})();

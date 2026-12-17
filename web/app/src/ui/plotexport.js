/*
 * lcmsdeconv web: image and data export of plots (classic script; registers LCMS.ui.plotexport).
 *
 *   plotToSVG(plot, opts?)   -> string: a standalone SVG drawn from the plot's own data at the current zoom
 *                               (axes, ticks, grid, series with the dots on data points the screen
 *                               shows, plot.markerIndices, shaded windows, comb and isotope marks, the
 *                               theoretical envelope, the picks and targets of 手工计算, notes, legend, title and subtitle, not the
 *                               on-screen note spec.subNote; a relative y axis with its per-cent ticks
 *                               and 「100 % = <value>」 placed as on screen; 「视图内无信号」 where the
 *                               view holds no point above zero; the m/z labels of 标峰 where the screen
 *                               drew them; the title's colour square, spec.swatch;
 *                               x tick labels also where the screen hides them); fonts are named. opts.idPrefix: prefix of the
 *                               clip path id (default none: "plotarea"); opts.xAxis false: no x tick
 *                               labels and no x title, the image ending 6 px below the plot area.
 *   plotToPNG(plot, scale=2) -> Promise<Blob>: that SVG drawn to a canvas at `scale` times the screen size.
 *   svgToPNG(svg, scale=2)   -> Promise<Blob>: any of these SVGs drawn to a canvas (the light surface).
 *   plotToCSV(plot)          -> string: the visible series (x and each y) inside the current x range,
 *                               UTF-8 with BOM, header naming the units (the data's: a relative axis
 *                               still writes the intensities as given); a spectrum drawn with zeros put
 *                               in its gaps gives its data points only (rawX/rawY: the points as given,
 *                               with those fetched for the zoomed range while they are shown).
 *   csvRows(plot)            -> [[x, y1, ...], ...]: the rows of plotToCSV, without the header.
 *   stackToSVG(entries, {title, sharedX}) -> string: plots stacked top to bottom in one SVG
 *                               (entries [{plot}]): a title line, then each plot as plotToSVG draws it
 *                               (nested <svg>, clip ids "s<i>-plotarea"); with sharedX only the last
 *                               one has its x tick labels and title. The plot areas share their left edge.
 *   stackToCSV(entries)      -> string: entries [{plot, key, label, polarity}] in one table, one row per
 *                               data point: 谱图编号,谱图,极性,m/z,强度,视图 m/z 起,视图 m/z 止 (csvRows of
 *                               each plot: the points inside its view, which the last two columns
 *                               state); numbers without float noise (12 significant digits at most).
 *   saveStack(entries, "svg"|"png"|"csv", {fileBase, title, sharedX}) -> Promise: as save, the file
 *                               named fileBase + extension, the bus events with plot "spectrum-stack".
 *   save(plot, "svg"|"png"|"csv") -> Promise: writes the file through LCMS.saveFile (or a download link).
 *                               Bus events: plot:exported {kind, filename, plot, saved_as} when written,
 *                               plot:export-cancelled {...} when the save dialog was closed without
 *                               saving, plot:export-error {kind, filename, message_zh} on failure.
 *   fileName(plot, ext)      -> "<run>_<species>_<plot>.<ext>" from spec.fileBase.
 *
 * Images are documents for reports: they are always drawn in the light theme (white surface, light
 * palette; LCMS.ui.plots.THEME_LIGHT), whatever the screen shows. The plot's colour references are
 * resolved against that theme here, never read from the page's computed style.
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};

  function P() { return LCMS.ui.plots; }
  var FONT_FAMILY_ATTR = "'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', sans-serif";

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&apos;")
      // characters not allowed in XML 1.0
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "");
  }
  function n2(v) { return Math.round(v * 100) / 100; }
  // A colour of the plot (a token reference or a CSS colour) in the export's fixed light theme.
  function L(c) { return P().resolveColor(c, P().THEME_LIGHT); }
  // stroke="..." / fill="..." with rgba() split into a colour and an opacity (portable SVG 1.1);
  // `opacity` (optional) is multiplied in.
  function paint(attr, color, opacity) {
    color = L(color);
    var m = /^rgba\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\)$/i.exec(color || "");
    if (!m) return " " + attr + '="' + esc(color) + '"' + (opacity != null ? " " + attr + '-opacity="' + opacity + '"' : "");
    var a = +m[4] * (opacity != null ? +opacity : 1);
    return " " + attr + '="rgb(' + m[1] + "," + m[2] + "," + m[3] + ')" ' + attr + '-opacity="' + +a.toFixed(4) + '"';
  }

  var measureCtx = null;
  function textWidth(text, size, bold) {
    try {
      if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
      measureCtx.font = (bold ? "600 " : "") + size + "px " + P().FONT_FAMILY;
      return measureCtx.measureText(String(text)).width;
    } catch (e) {
      var w = 0;
      String(text).split("").forEach(function (ch) { w += ch.charCodeAt(0) > 0x2e80 ? size : size * 0.58; });
      return w;
    }
  }

  function lowerBound(xs, v) {
    var lo = 0, hi = xs.length;
    while (lo < hi) { var mid = (lo + hi) >> 1; if (xs[mid] < v) lo = mid + 1; else hi = mid; }
    return lo;
  }
  function visibleIdx(xs, xmin, xmax, pad) {
    var i0 = lowerBound(xs, xmin) - (pad ? 1 : 0);
    var i1 = lowerBound(xs, xmax);
    if (i1 < xs.length && xs[i1] <= xmax) i1++;
    i1 = i1 - 1 + (pad ? 1 : 0);
    return [Math.max(0, i0), Math.min(xs.length - 1, i1)];
  }

  // Geometry of the plot as drawn on screen, in CSS pixels.
  function geometry(plot) {
    var u = plot.u;
    var r = window.devicePixelRatio || 1;
    var b = u.bbox;
    var g = {
      width: u.width, height: u.height,
      left: b.left / r, top: b.top / r, pw: b.width / r, ph: b.height / r,
      xmin: u.scales.x.min, xmax: u.scales.x.max, ymin: u.scales.y.min, ymax: u.scales.y.max,
    };
    if (g.xmin == null || g.xmax == null) {   // scales not set yet (just made): the range asked for
      var xr = plot.getXRange && plot.getXRange();
      if (xr) { g.xmin = xr[0]; g.xmax = xr[1]; }
    }
    if (!(isFinite(g.xmin) && isFinite(g.xmax)) || g.xmax === g.xmin) { g.xmin = 0; g.xmax = 1; }
    if (!(isFinite(g.ymin) && isFinite(g.ymax)) || g.ymax === g.ymin) { g.ymin = 0; g.ymax = 1; }
    g.x = function (v) { return g.left + (v - g.xmin) / (g.xmax - g.xmin) * g.pw; };
    g.y = function (v) { return g.top + g.ph - (v - g.ymin) / (g.ymax - g.ymin) * g.ph; };
    return g;
  }
  function ticksOf(plot, axisIdx, min, max) {
    var ax = plot.u.axes[axisIdx];
    var splits = ax && ax._splits, values = ax && ax._values;
    // tick labels hidden on screen (an inner plot of a stack): an image still shows them
    if (axisIdx === 0 && splits && plot.spec.x.hideTicks) values = P().tickLabels(splits);
    if (splits && values && splits.length === values.length) {
      return splits.map(function (v, i) { return { v: v, label: values[i] }; })
        .filter(function (t) { return t.v >= min - 1e-12 * Math.abs(min || 1) && t.v <= max + 1e-12 * Math.abs(max || 1) && t.label != null; });
    }
    // fallback: nice ticks
    var span = max - min, target = axisIdx === 0 ? 6 : 4;
    var raw = span / target, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return span / s <= target; }) || mag * 10;
    var out = [];
    for (var v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(+v.toPrecision(12));
    var labels = P().tickLabels(out);
    return out.map(function (v, i) { return { v: v, label: labels[i] }; });
  }

  // Line series decimated to about 2 points per pixel; within each bucket the first, the minimum,
  // the maximum and the last point are kept in their order, so peaks survive.
  function linePath(g, xs, ys, i0, i1) {
    var parts = [], seg = [];
    var bucket = null, pts = null;
    function flushBucket() {
      if (!pts) return;
      var keep = [pts.first, pts.min, pts.max, pts.last].filter(function (p, k, a) { return a.indexOf(p) === k; });
      keep.sort(function (a, b) { return a - b; });
      keep.forEach(function (i) { seg.push(n2(g.x(xs[i])) + " " + n2(g.y(ys[i]))); });
      pts = null;
    }
    function flushSeg() {
      flushBucket();
      if (seg.length === 1) seg.push(seg[0]);
      if (seg.length) parts.push("M" + seg.join("L"));
      seg = [];
      bucket = null;
    }
    for (var i = i0; i <= i1; i++) {
      var v = ys[i];
      if (v === undefined) continue;
      if (v === null || !isFinite(v)) { flushSeg(); continue; }
      var bk = Math.floor((g.x(xs[i]) - g.left) * 2);
      if (bk !== bucket) { flushBucket(); bucket = bk; pts = { first: i, min: i, max: i, last: i }; }
      else {
        pts.last = i;
        if (v < ys[pts.min]) pts.min = i;
        if (v > ys[pts.max]) pts.max = i;
      }
    }
    flushSeg();
    return parts.join("");
  }
  function sticksPath(g, xs, ys, i0, i1) {
    var y0 = g.y(Math.max(0, g.ymin));
    var best = new Map();
    for (var i = i0; i <= i1; i++) {
      var v = ys[i];
      if (v == null || !isFinite(v)) continue;
      var px = Math.round(g.x(xs[i]) * 2) / 2;
      if (!best.has(px) || v > best.get(px)) best.set(px, v);
    }
    var d = [];
    best.forEach(function (v, px) { d.push("M" + px + " " + n2(y0) + "V" + n2(g.y(v))); });
    return d.join("");
  }
  function dashAttr(dash) {
    return dash && dash.length ? ' stroke-dasharray="' + dash.join(" ") + '"' : "";
  }

  function legendLayout(items, width) {
    var x = 0, y = 0, rows = items.length ? 1 : 0, out = [];
    items.forEach(function (it) {
      var w = 22 + textWidth(it.label, 12) + 14;
      if (x > 0 && x + w > width) { x = 0; y += 16; rows++; }
      out.push({ it: it, x: x, y: y });
      x += w;
    });
    return { items: out, height: rows ? rows * 16 + 4 : 0 };
  }
  function legendSwatch(it, x, y) {
    var c = it.color || P().COLORS.ink;
    var kind = it.kind || "line";
    if (kind === "text") return "";
    if (kind === "area") {
      return '<rect x="' + x + '" y="' + (y - 4) + '" width="16" height="8"' + paint("fill", c, it.alpha != null ? Math.max(it.alpha, 0.25) : 0.3) + "/>";
    }
    if (kind === "bar" || kind === "stick") {
      return [4, 8, 12].map(function (dx, i) {
        var top = kind === "bar" ? [1, -4, 0][i] : -4;
        return '<line x1="' + (x + dx) + '" x2="' + (x + dx) + '" y1="' + (y + 5) + '" y2="' + (y + top) + '"' + paint("stroke", c) + ' stroke-width="1.5"' + (it.dash ? ' stroke-dasharray="2 1.5"' : "") + "/>";
      }).join("");
    }
    return '<line x1="' + x + '" x2="' + (x + 16) + '" y1="' + y + '" y2="' + y + '"' + paint("stroke", c) + ' stroke-width="' + Math.max(1.5, it.width || 1.5) + '"' +
      (it.dash ? ' stroke-dasharray="' + it.dash.map(function (d) { return Math.max(1, d * 0.6); }).join(" ") + '"' : "") + "/>";
  }

  function plotToSVG(plot, opts) {
    opts = opts || {};
    var plots = P();
    var clipId = (opts.idPrefix || "") + "plotarea";
    var xAxis = opts.xAxis !== false;
    var C = {};   // the roles of plots.COLORS in the light theme
    Object.keys(plots.COLORS).forEach(function (k) { C[k] = L(plots.COLORS[k]); });
    var spec = plot.spec;
    var g = geometry(plot);
    var titleH = 24;
    var W = Math.round(g.width), H = Math.round(g.height);
    var legend = legendLayout(plot.legendItems ? plot.legendItems() : [], W - g.left);
    // a standalone image always names its x axis and labels its ticks, also where the screen leaves
    // them to the plot below
    var shortX = spec.x.hideTitle || spec.x.hideTicks;
    var extraX = (shortX ? 18 : 0) + (spec.x.hideTicks ? 16 : 0);
    g.top += titleH;
    // the end of the axes: below the x axis, or 6 px below the plot area without it
    var bodyEnd = xAxis ? titleH + H + extraX : Math.round(g.top + g.ph + 6);
    var totalH = xAxis ? bodyEnd + legend.height + 6 : bodyEnd + legend.height;
    var out = [];
    out.push('<?xml version="1.0" encoding="UTF-8"?>');
    out.push('<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="' + W + '" height="' + totalH + '" viewBox="0 0 ' + W + " " + totalH +
             '" font-family="' + FONT_FAMILY_ATTR + '" font-size="11">');
    out.push("<title>" + esc((spec.title || "") + (spec.subtitle ? " · " + spec.subtitle : "")) + "</title>");
    out.push('<defs><clipPath id="' + clipId + '"><rect x="' + n2(g.left) + '" y="' + n2(g.top) + '" width="' + n2(g.pw) + '" height="' + n2(g.ph) + '"/></clipPath></defs>');
    out.push('<rect x="0" y="0" width="' + W + '" height="' + totalH + '"' + paint("fill", C.surface) + "/>");
    // title
    var tx = Math.max(4, g.left);
    if (spec.swatch) {
      out.push('<rect class="swatch" x="' + n2(tx) + '" y="6" width="11" height="11" rx="2"' + paint("fill", spec.swatch) + "/>");
      tx += 16;
    }
    out.push('<text x="' + n2(tx) + '" y="16" font-size="13" font-weight="600" fill="' + C.ink + '">' + esc(spec.title || "") +
             (spec.subtitle ? '<tspan font-size="12" font-weight="400" fill="' + C.ink2 + '" dx="8">' + esc(spec.subtitle) + "</tspan>" : "") + "</text>");

    var xt = ticksOf(plot, 0, g.xmin, g.xmax), yt = ticksOf(plot, 1, g.ymin, g.ymax);
    // grid
    var grid = [];
    xt.forEach(function (t) { var x = n2(g.x(t.v)); grid.push("M" + x + " " + n2(g.top) + "V" + n2(g.top + g.ph)); });
    yt.forEach(function (t) { var y = n2(g.y(t.v)); grid.push("M" + n2(g.left) + " " + y + "H" + n2(g.left + g.pw)); });
    out.push('<path d="' + grid.join("") + '" stroke="' + C.grid + '" stroke-width="1" fill="none"/>');

    out.push('<g clip-path="url(#' + clipId + ')">');
    // shaded windows and note ranges (under the series)
    (spec.windows || []).forEach(function (w) {
      var a = g.x(Math.min(w.x0, w.x1)), c = g.x(Math.max(w.x0, w.x1));
      out.push('<rect class="window" x="' + n2(a) + '" y="' + n2(g.top) + '" width="' + n2(Math.max(1, c - a)) + '" height="' + n2(g.ph) + '"' +
               paint("fill", w.color || plots.COLORS.window, w.alpha != null ? w.alpha : 0.12) + "/>");
    });
    var notes = (spec.notes || []).concat(plot.localNotes || []);
    notes.forEach(function (nt) {
      if (!Array.isArray(nt.x)) return;
      var a = g.x(Math.min(nt.x[0], nt.x[1])), c = g.x(Math.max(nt.x[0], nt.x[1]));
      out.push('<rect class="note-range" x="' + n2(a) + '" y="' + n2(g.top) + '" width="' + n2(Math.max(1, c - a)) + '" height="' + n2(g.ph) + '"' + paint("fill", C.noteFill) + "/>");
    });
    // series
    var xs = plot.table[0] || [];
    var vis = plot.visibleSeries ? plot.visibleSeries() : [];
    if (xs.length) {
      var rng = visibleIdx(xs, g.xmin, g.xmax, true);
      vis.forEach(function (o) {
        var s = o.s, ys = plot.table[o.idx] || [];
        var d = s.style === "sticks" ? sticksPath(g, xs, ys, rng[0], rng[1]) : linePath(g, xs, ys, rng[0], rng[1]);
        if (!d) return;
        out.push('<path class="series" data-label="' + esc(s.label || "") + '" d="' + d + '" fill="none"' + paint("stroke", s.color || C.ink) +
                 ' stroke-width="' + (s.width != null ? s.width : 1.25) + '" stroke-linejoin="round" stroke-linecap="butt"' + dashAttr(s.dash) + "/>");
        // the dots the screen shows on sparse data points (plot.markerIndices)
        var dots = plot.markerIndices ? plot.markerIndices(o.idx) : null;
        if (dots) {
          dots.forEach(function (k) {
            out.push('<circle class="marker" cx="' + n2(g.x(xs[k])) + '" cy="' + n2(g.y(ys[k])) + '" r="1.5"' + paint("fill", s.color || C.ink) + "/>");
          });
          return;
        }
        var cnt = 0;
        for (var i = rng[0]; i <= rng[1] && cnt < 2; i++) if (ys[i] != null) cnt++;
        if (cnt === 1) {
          for (var k = rng[0]; k <= rng[1]; k++) if (ys[k] != null) {
            out.push('<circle cx="' + n2(g.x(xs[k])) + '" cy="' + n2(g.y(ys[k])) + '" r="2.5"' + paint("fill", s.color || C.ink) + "/>");
            break;
          }
        }
      });
    }
    // theoretical envelope
    var env = spec.envelope;
    if (env && env.bars && env.bars.length) {
      var y0 = g.y(Math.max(0, g.ymin));
      var ec = env.color || C.ink;
      var bars = [];
      var dense = plots.envelopeDense(env.bars, g.x, g.left, g.left + g.pw, 8);
      env.bars.forEach(function (bar) {
        if (bar.x < g.xmin || bar.x > g.xmax) return;
        var x = n2(g.x(bar.x)), y = n2(g.y(bar.y));
        bars.push('<line x1="' + x + '" x2="' + x + '" y1="' + n2(y0) + '" y2="' + y + '"' + paint("stroke", ec, 0.75) + ' stroke-width="' + (dense ? 1 : 2) + '"/>' +
                  (dense ? "" : '<circle cx="' + x + '" cy="' + y + '" r="3"' + paint("fill", C.surface) + paint("stroke", ec, 0.75) + ' stroke-width="1.25"/>'));
      });
      if (bars.length) out.push('<g class="envelope">' + bars.join("") + "</g>");
    }
    // sticks (comb and isotope positions)
    var labelRows = [-1e9, -1e9];
    var stickOut = [];
    plots.sortedSticks(spec.sticks).forEach(function (s) {
      if (s.x < g.xmin || s.x > g.xmax) return;
      var x = n2(g.x(s.x));
      var ya = g.top + (s.from != null ? s.from : 0) * g.ph, yb = g.top + (s.to != null ? s.to : 1) * g.ph;
      stickOut.push('<line x1="' + x + '" x2="' + x + '" y1="' + n2(ya) + '" y2="' + n2(yb) + '"' + paint("stroke", s.color || C.ink) + ' stroke-width="' + (s.width || 1) + '"' + dashAttr(s.dash) + "/>");
      if (s.label) {
        var w = textWidth(s.label, 11);
        var lx = plots.stickLabelX(+x, w, g.left + g.pw, 1);   // left of the stick near the right edge (as on screen)
        var row = labelRows[0] + 4 < lx ? 0 : labelRows[1] + 4 < lx ? 1 : -1;
        if (row < 0) return;
        var ty = (s.labelAt != null ? g.top + s.labelAt * g.ph : ya) + 2 + row * 14;
        stickOut.push('<rect x="' + n2(lx - 2) + '" y="' + n2(ty - 1) + '" width="' + n2(w + 4) + '" height="14"' + paint("fill", C.labelBg) + "/>" +
                      '<text x="' + n2(lx) + '" y="' + n2(ty + 10) + '" fill="' + C.ink + '">' + esc(s.label) + "</text>");
        labelRows[row] = lx + w;
      }
    });
    if (stickOut.length) out.push('<g class="sticks">' + stickOut.join("") + "</g>");
    // markers: dashed line at x; label and range bar in rows near the bottom (as on screen)
    var mk = [];
    plots.layoutMarkers(spec.markers, g.x, function (t) { return textWidth(t, 10); }, 3, 4).forEach(function (o) {
      var m = o.m, x = n2(o.x), col = m.color || C.mark;
      var inside = o.x >= g.left && o.x <= g.left + g.pw;
      if (inside) mk.push('<line x1="' + x + '" x2="' + x + '" y1="' + n2(g.top) + '" y2="' + n2(g.top + g.ph) + '"' + paint("stroke", col) + ' stroke-width="1" stroke-dasharray="3 2"/>');
      if (o.row < 0) return;
      var ly = g.top + g.ph - 15 - o.row * 14;
      if (m.x0 != null && m.x1 != null) {
        mk.push('<g opacity="0.6"><line x1="' + n2(Math.max(g.left, o.xa)) + '" x2="' + n2(Math.min(g.left + g.pw, o.xb)) + '" y1="' + n2(ly + 6) + '" y2="' + n2(ly + 6) + '"' +
                paint("stroke", m.barColor || m.color || C.mark) + ' stroke-width="2"/></g>');
      }
      if (m.label && inside) {
        mk.push('<rect x="' + n2(o.x + 1) + '" y="' + n2(ly - 1) + '" width="' + n2(o.w + 4) + '" height="13"' + paint("fill", C.labelBg) + "/>" +
                '<text x="' + n2(o.x + 3) + '" y="' + n2(ly + 9) + '" font-size="10"' + paint("fill", C.mark) + ">" + esc(m.label) + "</text>");
      }
    });
    if (mk.length) out.push('<g class="markers">' + mk.join("") + "</g>");
    // targets (质量核对) and picks (手工计算), as on screen
    var man = [];
    (spec.targets || []).forEach(function (t, k) {
      if (t.x < g.xmin || t.x > g.xmax) return;
      var x = n2(g.x(t.x)), tc = t.color || C.target;
      man.push('<line x1="' + x + '" x2="' + x + '" y1="' + n2(g.top) + '" y2="' + n2(g.top + g.ph) + '"' + paint("stroke", tc) + ' stroke-width="1.25" stroke-dasharray="6 3"/>');
      if (t.label) {
        var tw = textWidth(t.label, 10), tx = +x + 3 + tw > g.left + g.pw ? +x - 3 - tw : +x + 3, ty = g.top + 16 + (k % 3) * 13;
        man.push('<rect x="' + n2(tx - 2) + '" y="' + n2(ty - 1) + '" width="' + n2(tw + 4) + '" height="13"' + paint("fill", C.labelBg) + "/>" +
                 '<text x="' + n2(tx) + '" y="' + n2(ty + 9) + '" font-size="10"' + paint("fill", tc) + ">" + esc(t.label) + "</text>");
      }
    });
    (spec.picks || []).forEach(function (pk) {
      if (pk.x < g.xmin || pk.x > g.xmax) return;
      var x = g.x(pk.x), pc = pk.color || C.pick;
      var yp = pk.y != null && isFinite(pk.y) ? g.y(pk.y) : g.top + g.ph / 2;
      var y = Math.min(g.top + g.ph, Math.max(g.top + 20, yp - 3));
      man.push('<path d="M' + n2(x) + " " + n2(y) + "L" + n2(x - 4.5) + " " + n2(y - 8) + "L" + n2(x + 4.5) + " " + n2(y - 8) + 'Z"' + paint("fill", pc) + "/>");
      if (pk.label) {
        var pw = textWidth(pk.label, 10);
        man.push('<rect x="' + n2(x - pw / 2 - 2) + '" y="' + n2(y - 22) + '" width="' + n2(pw + 4) + '" height="13"' + paint("fill", C.labelBg) + "/>" +
                 '<text x="' + n2(x - pw / 2) + '" y="' + n2(y - 12) + '" font-size="10" font-weight="600"' + paint("fill", pc) + ">" + esc(pk.label) + "</text>");
      }
    });
    if (man.length) out.push('<g class="manual">' + man.join("") + "</g>");
    // notes
    var noteRight = -1e9, noteRow = 0;
    notes.forEach(function (nt) {
      var isRange = Array.isArray(nt.x);
      var xa = g.x(isRange ? Math.min(nt.x[0], nt.x[1]) : nt.x), xb = isRange ? g.x(Math.max(nt.x[0], nt.x[1])) : xa;
      if (xb < g.left || xa > g.left + g.pw) return;
      var parts = ['<line x1="' + n2(xa) + '" x2="' + n2(xa) + '" y1="' + n2(g.top) + '" y2="' + n2(g.top + g.ph) + '" stroke="' + C.note + '" stroke-width="1"' + (isRange ? "" : ' stroke-dasharray="4 3"') + "/>"];
      if (isRange) parts.push('<line x1="' + n2(xb) + '" x2="' + n2(xb) + '" y1="' + n2(g.top) + '" y2="' + n2(g.top + g.ph) + '" stroke="' + C.note + '" stroke-width="1"/>');
      if (!isRange && nt.y != null && isFinite(nt.y)) parts.push('<circle cx="' + n2(xa) + '" cy="' + n2(g.y(nt.y)) + '" r="3.5" fill="' + C.note + '"/>');
      var text = "▼ " + String(nt.text || "标注");
      var lx = Math.max(g.left + 2, xa + 3);
      noteRow = lx < noteRight + 4 ? (noteRow + 1) % 3 : 0;
      var ty = g.top + g.ph * 0.28 + noteRow * 15;
      var w = textWidth(text, 11);
      parts.push('<rect x="' + n2(lx - 2) + '" y="' + n2(ty - 1) + '" width="' + n2(w + 4) + '" height="14"' + paint("fill", C.labelBg) + paint("stroke", C.noteLine) + "/>" +
                 '<text x="' + n2(lx) + '" y="' + n2(ty + 10) + '" fill="' + C.note + '">' + esc(text) + "</text>");
      noteRight = lx + w;
      out.push('<g class="note">' + parts.join("") + "</g>");
    });
    // a relative y axis: the value 100 % stands for, at the top right, or the top left where the
    // screen put it there (as on screen)
    var rl = plot.yRefLabel ? plot.yRefLabel() : null;
    if (rl) {
      var rw = textWidth(rl.text, 12) * 1.05;
      var rx = plot._refLeft ? g.left + 4 : g.left + g.pw - rw - 4, ry = g.top + 3;
      out.push('<g class="yref"><rect x="' + n2(rx - 2) + '" y="' + n2(ry - 1) + '" width="' + n2(rw + 4) + '" height="16"' + paint("fill", C.labelBg) + "/>" +
               '<text x="' + n2(rx) + '" y="' + n2(ry + 11) + '" font-size="12" font-weight="600" fill="' + (rl.low ? C.warn : C.ink) + '">' + esc(rl.text) + "</text></g>");
    }
    // 标峰: the labels the screen drew, at the same places
    var pk = plot.peakLabels ? plot.peakLabels() : [];
    if (pk.length) {
      out.push('<g class="peak-labels">' + pk.map(function (l) {
        var w = textWidth(l.text, 10), x = g.left + l.rect.x, y = g.top + l.rect.y;
        x = Math.min(Math.max(x + (l.rect.w - w) / 2, g.left + 2), g.left + g.pw - 2 - w);
        return '<rect x="' + n2(x - 2) + '" y="' + n2(y - 1) + '" width="' + n2(w + 4) + '" height="13"' + paint("fill", C.labelBg) + "/>" +
               '<text x="' + n2(x) + '" y="' + n2(y + 9) + '" font-size="10" fill="' + C.ink2 + '">' + esc(l.text) + "</text>";
      }).join("") + "</g>");
    }
    out.push("</g>");

    // axes
    var ax = [];
    ax.push('<path d="M' + n2(g.left) + " " + n2(g.top) + "V" + n2(g.top + g.ph) + "H" + n2(g.left + g.pw) + '" stroke="' + C.axis + '" stroke-width="1" fill="none"/>');
    var tk = [];
    xt.forEach(function (t) {
      var x = n2(g.x(t.v));
      tk.push("M" + x + " " + n2(g.top + g.ph) + "v4");
      if (xAxis) ax.push('<text x="' + x + '" y="' + n2(g.top + g.ph + 18) + '" text-anchor="middle" fill="' + C.ink2 + '">' + esc(t.label) + "</text>");
    });
    yt.forEach(function (t) {
      var y = n2(g.y(t.v));
      tk.push("M" + n2(g.left) + " " + y + "h-4");
      ax.push('<text x="' + n2(g.left - 7) + '" y="' + n2(+y + 4) + '" text-anchor="end" fill="' + C.ink2 + '">' + esc(t.label) + "</text>");
    });
    ax.push('<path d="' + tk.join("") + '" stroke="' + C.axis + '" stroke-width="1"/>');
    var xTitle = xAxis ? plots.axisTitle(spec.x) : "";
    var yTitle = plots.yAxisTitle ? plots.yAxisTitle(spec, g.ph) : plots.fitTitle(spec.y, g.ph);
    var xAxisH = shortX ? 24 : 32;
    if (xTitle) ax.push('<text class="axis-title" x="' + n2(g.left + g.pw / 2) + '" y="' + n2(g.top + g.ph + xAxisH + 13) + '" text-anchor="middle" font-size="12" fill="' + C.ink2 + '">' + esc(xTitle) + "</text>");
    var yx = n2(Math.max(12, g.left - 50 - 6)), yy = n2(g.top + g.ph / 2);
    if (yTitle) ax.push('<text class="axis-title" x="' + yx + '" y="' + yy + '" text-anchor="middle" font-size="12" fill="' + C.ink2 + '" transform="rotate(-90 ' + yx + " " + yy + ')">' + esc(yTitle) + "</text>");
    out.push('<g class="axes">' + ax.join("") + "</g>");
    if (!xs.length) {
      out.push('<text x="' + n2(g.left + g.pw / 2) + '" y="' + n2(g.top + g.ph / 2) + '" text-anchor="middle" font-size="13" fill="' + C.ink2 + '">' + esc(spec.emptyText || "无数据") + "</text>");
    } else if (plot.emptyInView && plot.emptyInView()) {
      out.push('<text class="empty-view" x="' + n2(g.left + g.pw / 2) + '" y="' + n2(g.top + g.ph * 0.4 + 10) + '" text-anchor="middle" font-size="13" fill="' + C.ink2 + '">视图内无信号</text>');
    }
    // legend
    if (legend.items.length) {
      var ly = bodyEnd + (xAxis ? 12 : 10);
      var lg = [];
      legend.items.forEach(function (o) {
        var x = g.left + o.x, y = ly + o.y;
        lg.push(legendSwatch(o.it, x, y) + '<text x="' + n2(x + 22) + '" y="' + n2(y + 4) + '" font-size="12" fill="' + C.ink2 + '">' + esc(o.it.label) + "</text>");
      });
      out.push('<g class="legend">' + lg.join("") + "</g>");
    }
    out.push("</svg>");
    return out.join("\n");
  }

  function plotToPNG(plot, scale) {
    return svgToPNG(plotToSVG(plot), scale);
  }
  // an SVG of this module drawn to a canvas at `scale` times its size, on the light surface
  function svgToPNG(svg, scale) {
    scale = scale || 2;
    var m = /width="(\d+)" height="(\d+)"/.exec(svg);
    var w = +m[1], h = +m[2];
    var url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () {
        try {
          var c = document.createElement("canvas");
          c.width = Math.round(w * scale);
          c.height = Math.round(h * scale);
          var ctx = c.getContext("2d");
          ctx.fillStyle = L(P().COLORS.surface);   // always the light theme's white
          ctx.fillRect(0, 0, c.width, c.height);
          ctx.drawImage(img, 0, 0, c.width, c.height);
          URL.revokeObjectURL(url);
          c.toBlob(function (blob) {
            if (blob) resolve(blob); else reject(new Error("PNG 生成失败 (canvas.toBlob returned null)"));
          }, "image/png");
        } catch (e) { URL.revokeObjectURL(url); reject(e); }
      };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("SVG 无法绘制为图片 (SVG image failed to load)")); };
      img.src = url;
    });
  }

  function csvCell(v) {
    if (v == null) return "";
    if (typeof v === "number") return isFinite(v) ? String(v) : "";
    var s = String(v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  // The rows of the plot's CSV: x and each visible series inside the current x range; a spectrum
  // drawn with zeros put in its gaps gives its data points as given (with the points fetched for
  // the zoomed range while they are shown).
  function csvRows(plot) {
    var xs = plot.table[0] || [];
    var vis = plot.visibleSeries ? plot.visibleSeries() : [];
    var rows = [];
    var xr0 = (plot.getXRange && plot.getXRange()) || [-Infinity, Infinity];
    if (vis.length === 1 && vis[0].s.rawX && plot.u) {
      var rx = vis[0].s.rawX, ry = vis[0].s.rawY;
      var rr = visibleIdx(rx, xr0[0], xr0[1], false);
      for (var j = rr[0]; j <= rr[1] && rx.length; j++) rows.push([rx[j], ry[j]]);
    } else if (xs.length && plot.u) {
      var rng = visibleIdx(xs, xr0[0], xr0[1], false);
      for (var i = rng[0]; i <= rng[1]; i++) {
        var row = [xs[i]], any = false;
        vis.forEach(function (o) {
          var v = (plot.table[o.idx] || [])[i];
          if (v != null) any = true;
          row.push(v);
        });
        if (any || !vis.length) rows.push(row);
      }
    }
    return rows;
  }
  function plotToCSV(plot) {
    var plots = P();
    var spec = plot.spec;
    var vis = plot.visibleSeries ? plot.visibleSeries() : [];
    // x column: "保留时间 (min)"; y columns: series label, the quantity where it says more, the unit
    // (the data's, also where the axis is drawn as relative intensity)
    var header = [plots.axisTitle(spec.x) || "x"].concat(vis.map(function (o) {
      var col = o.s.label || spec.y.label || "y";
      if (spec.y.label && o.s.label && spec.y.label !== o.s.label) col += " " + spec.y.label;
      return spec.y.unit ? col + " (" + spec.y.unit + ")" : col;
    }));
    var lines = [header.map(csvCell).join(",")];
    csvRows(plot).forEach(function (row) { lines.push(row.map(csvCell).join(",")); });
    return "﻿" + lines.join("\r\n") + "\r\n";
  }

  // ---------------------------------------------------------------- stacked plots
  // Plots one above the other in one SVG: a title line, then each plot as plotToSVG draws it,
  // nested at its offset (its own clip id). With sharedX the x tick labels and title are drawn
  // under the last plot only.
  function stackToSVG(entries, opts) {
    opts = opts || {};
    var C = {};
    Object.keys(P().COLORS).forEach(function (k) { C[k] = L(P().COLORS[k]); });
    var headH = opts.title ? 22 : 4, y = headH, W = 0, parts = [];
    var list = (entries || []).filter(function (e) { return e && e.plot && e.plot.u; });
    list.forEach(function (e, i) {
      var last = i === list.length - 1;
      var svg = plotToSVG(e.plot, { idPrefix: "s" + i + "-", xAxis: !opts.sharedX || last });
      var m = /width="(\d+)" height="(\d+)"/.exec(svg);
      var w = m ? +m[1] : 0, h = m ? +m[2] : 0;
      svg = svg.replace(/^<\?xml[^>]*\?>\s*/, "").replace(/^<svg /, '<svg x="0" y="' + y + '" ');
      parts.push(svg);
      y += h;
      if (w > W) W = w;
    });
    W = Math.max(W, 200);
    var H = y + 4;
    var out = [];
    out.push('<?xml version="1.0" encoding="UTF-8"?>');
    out.push('<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H +
             '" font-family="' + FONT_FAMILY_ATTR + '" font-size="11">');
    out.push("<title>" + esc(opts.title || "") + "</title>");
    out.push('<rect x="0" y="0" width="' + W + '" height="' + H + '"' + paint("fill", C.surface) + "/>");
    if (opts.title) out.push('<text x="4" y="15" font-size="13" font-weight="600" fill="' + C.ink + '">' + esc(opts.title) + "</text>");
    out.push(parts.join("\n"));
    out.push("</svg>");
    return out.join("\n");
  }
  // A number without float noise (1189.1462999999999 -> 1189.1463): 12 significant digits at most,
  // more than the data hold (m/z to 1e-8 below m/z 10000, intensities as float32 at most)
  function clean(v) { return typeof v === "number" && isFinite(v) ? +v.toPrecision(12) : v; }
  // One table of several plots, one row per data point inside each plot's view, which the last two
  // columns state: 谱图编号,谱图,极性,m/z,强度,视图 m/z 起,视图 m/z 止
  function stackToCSV(entries) {
    var lines = [["谱图编号", "谱图", "极性", "m/z", "强度", "视图 m/z 起", "视图 m/z 止"].map(csvCell).join(",")];
    (entries || []).forEach(function (e) {
      if (!e || !e.plot) return;
      var r = e.plot.getXRange && e.plot.getXRange();
      var lo = r && isFinite(r[0]) ? +r[0].toFixed(4) : "", hi = r && isFinite(r[1]) ? +r[1].toFixed(4) : "";
      csvRows(e.plot).forEach(function (row) {
        lines.push([e.key == null ? "" : String(e.key), e.label || "", e.polarity == null ? "" : String(e.polarity), clean(row[0]), clean(row[1]), lo, hi].map(csvCell).join(","));
      });
    });
    return "﻿" + lines.join("\r\n") + "\r\n";
  }

  function sanitize(s) {
    return String(s || "").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "_").replace(/\s+/g, "_").replace(/_+/g, "_").replace(/^_|_$/g, "").slice(0, 120);
  }
  function fileName(plot, ext) {
    var base = sanitize(plot.spec.fileBase || plot.spec.id || "plot") || "plot";
    return base + "." + ext;
  }

  function saveData(data, filename, mime) {
    if (typeof LCMS.saveFile === "function") return Promise.resolve(LCMS.saveFile(data, filename, mime));
    var blob = data instanceof Blob ? data : new Blob([data], { type: mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); if (a.parentNode) a.parentNode.removeChild(a); }, 1000);
    return Promise.resolve();
  }

  function save(plot, kind) {
    var name = fileName(plot, kind);
    var p;
    if (kind === "svg") p = saveData(plotToSVG(plot), name, "image/svg+xml");
    else if (kind === "png") p = plotToPNG(plot, 2).then(function (blob) { return saveData(blob, name, "image/png"); });
    else if (kind === "csv") p = saveData(plotToCSV(plot), name, "text/csv");
    else return Promise.reject(new Error("unknown export kind " + kind));
    return reported(p, kind, name, plot.spec.id);
  }
  /** Plots stacked in one file (stackToSVG / stackToCSV); opts {fileBase, title, sharedX}. */
  function saveStack(entries, kind, opts) {
    opts = opts || {};
    var name = (sanitize(opts.fileBase || "spectra") || "spectra") + "." + kind;
    var p;
    try {
      if (kind === "svg") p = saveData(stackToSVG(entries, opts), name, "image/svg+xml");
      else if (kind === "png") p = svgToPNG(stackToSVG(entries, opts), 2).then(function (blob) { return saveData(blob, name, "image/png"); });
      else if (kind === "csv") p = saveData(stackToCSV(entries), name, "text/csv");
      else return Promise.reject(new Error("unknown export kind " + kind));
    } catch (e) { p = Promise.reject(e); }
    return reported(p, kind, name, "spectrum-stack");
  }
  // the bus events of a save: written, cancelled in the save dialog, or failed
  function reported(p, kind, name, plotId) {
    return p.then(function (r) {
      // the save dialog was closed without saving: nothing was written, so no 「已保存」 message
      var cancelled = !!(r && (r.cancelled || r.saved === false));
      if (LCMS.bus && LCMS.bus.emit) {
        LCMS.bus.emit(cancelled ? "plot:export-cancelled" : "plot:exported",
                      { kind: kind, filename: name, plot: plotId, saved_as: r && r.name || name });
      }
      return r;
    }, function (err) {
      console.warn("导出失败 (export failed)", err);
      if (LCMS.bus && LCMS.bus.emit) LCMS.bus.emit("plot:export-error", { kind: kind, filename: name, message_zh: "导出失败：" + (err && err.message || err) });
      throw err;
    });
  }

  LCMS.ui.plotexport = {
    plotToSVG: plotToSVG, plotToPNG: plotToPNG, plotToCSV: plotToCSV, csvRows: csvRows, svgToPNG: svgToPNG,
    stackToSVG: stackToSVG, stackToCSV: stackToCSV, saveStack: saveStack,
    save: save, fileName: fileName, sanitize: sanitize,
  };
})();

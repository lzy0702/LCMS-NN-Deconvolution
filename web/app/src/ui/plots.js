/*
 * lcmsdeconv web: plot wrapper over uPlot (classic script; registers LCMS.ui.plots).
 *
 *   const plot = LCMS.ui.plots.create(container, spec);
 *
 * spec = {
 *   id:        "tic" | "bpc" | "uv" | "eic" | "spectrum" | "deconv" | ...   (plot key: notes, file names)
 *   title, subtitle,                       Chinese text shown above the plot (subtitle is muted)
 *   x: {label, unit, digits?},  y: {label, unit, min0?: true}
 *   height: px (canvas height; default 180)
 *   series: [{label, x:[..], y:[..], color?, width?, dash?:[on,off], style?: "line"|"sticks", show?,
 *             legend?: false (not listed in the legend), legendLabel? (shorter text for the legend),
 *             tooltip?: false (not listed in the tooltip)}]
 *   windows:  [{x0, x1, color?, alpha?, label?}]                  shaded x ranges (under the series)
 *   sticks:   [{x, color?, dash?, width?, label?, from?, to?, labelAt?}]   vertical marks; from/to/labelAt
 *                                                                   are fractions of the plot height from the top
 *   envelope: {bars:[{x, y}], color?, label?}                      theoretical bars in data units
 *   markers:  [{x, label?, color?, x0?, x1?, barColor?, priority?}] dashed line at x with a label near the
 *                                                                   bottom; x0..x1 adds a range bar beside it;
 *                                                                   labels that do not fit are left out, the
 *                                                                   highest priority placed first
 *   notes:    [{id, x: number | [a,b], y?, text}]
 *   legendExtra: [{label, color, dash?, kind?: "line"|"bar"|"area"|"stick"|"text"}]   ("text": no mark)
 *   syncKey:  cursor and zoom group (plots with the same key share the cursor and the x zoom)
 *   home:     [a,b] initial x range and the first target of 重置缩放
 *   tools:    [{label, title?, onClick(plot, button), pressed?}]   extra toolbar buttons (left of the standard ones)
 *   onClick(x, y, event, plot)            single click on the plot area (runs after a short wait, and not
 *                                         at all for a double-click, which resets the zoom)
 *   onRangeSelect(x0, x1, event, plot)    Shift + drag (zoom is plain drag)
 *   onNote({plot, x, y?, text}, plot)     a note was placed with 添加标注; return a Promise or nothing.
 *                                         Without it the note is kept on the plot only.
 *   onHover(x, y, plot)                   cursor moved inside the plot area
 *   fileBase: "run_species_plot"          base of exported file names
 *   emptyText: "无数据"
 * }
 *
 * The returned plot object: {spec, el, u, update(patch), setSeries(series), setOverlays(o), setNotes(notes),
 *   setXRange(a, b, {group}), resetZoom(), getXRange(), getYRange(), fullXRange(), setHeight(h),
 *   startNote(), promptNote(x, y), visibleSeries(), table, destroy()}.
 * Export (SVG, PNG, CSV) lives in plotexport.js and reads the plot object only.
 *
 * Colours (color, barColor, ...) are references to the page's colour tokens, e.g. COLORS.trace,
 * chargeColor(z) = "var(--plot-cat-N,<light value>)", or withAlpha() of one; they are resolved when drawn, on
 * screen in the current light or dark theme, in exported images always in THEME_LIGHT.
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};

  var FONT_FAMILY = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif';

  // ---------------------------------------------------------------- colours and themes
  // Colours in plot specs are references to the page's colour tokens ("var(--plot-ink,<light>)",
  // "var(--plot-cat-3,<light>)", or withAlpha() of one), resolved when a plot is drawn: on screen against
  // the page's current theme (read from getComputedStyle), in exported images against THEME_LIGHT.
  // A series therefore keeps its slot (and meaning) in both themes, and a theme switch only redraws.
  //
  // THEME_LIGHT: the light theme's token values. The export renderer always uses it (images and
  // reports stay white with the light palette); on screen it is the fallback for a token the page
  // does not define. The categorical palette (fixed order, never cycled; validated adjacent-pair
  // order) is --plot-cat-1..8; the dark values are in app.css.
  var THEME_LIGHT = Object.freeze({
    "--plot-surface": "#ffffff", "--plot-ink": "#191919", "--plot-ink-2": "#666666", "--plot-grid": "#e7e7e7",
    "--plot-axis": "#c2c2c2", "--plot-trace": "#191919", "--plot-grey": "#9c9c9c", "--plot-mark": "#3d4852",
    "--plot-range": "#00a383", "--plot-note": "#7a4b00", "--plot-note-fill": "rgba(250,200,80,0.16)",
    "--plot-note-line": "rgba(122,75,0,0.35)", "--plot-select": "rgba(37,125,224,0.10)", "--plot-window": "#257de0",
    "--plot-label-bg": "rgba(255,255,255,0.88)", "--plot-tip-bg": "rgba(255,255,255,0.96)",
    "--plot-cat-1": "#2a78d6", "--plot-cat-2": "#eb6834", "--plot-cat-3": "#1baf7a", "--plot-cat-4": "#eda100",
    "--plot-cat-5": "#e87ba4", "--plot-cat-6": "#008300", "--plot-cat-7": "#6250d6", "--plot-cat-8": "#e34948",
    // page tokens used by the plots' controls and panels (fallbacks where app.css is not loaded)
    "--bg": "#ffffff", "--panel": "#f6f8fa", "--fg": "#1d2329", "--muted": "#5b6670", "--line": "#d8dde2",
    "--line-soft": "#eceff2", "--line-strong": "#c3cad1", "--control-border": "#7d8791", "--hover": "#f0f4f8",
    "--sel": "#dbeafe", "--sel-line": "#7aa7e8", "--accent": "#1f6feb", "--on-accent": "#ffffff", "--info": "#0969da",
    "--bad": "#cf222e", "--warn-bg": "#fff8c5", "--warn-text": "#6b4a00",
    "--shadow-sm": "rgba(0,0,0,0.08)", "--shadow-md": "rgba(0,0,0,0.12)",
  });
  // a token reference with its light value as the CSS fallback, so it also works in CSS on a page
  // without app.css (the plots test page)
  function ref(name) { return "var(" + name + "," + THEME_LIGHT[name] + ")"; }
  // The same references, by role (kept as COLORS for the modules that use them).
  var COLORS = {
    ink: ref("--plot-ink"), ink2: ref("--plot-ink-2"), grid: ref("--plot-grid"), axis: ref("--plot-axis"),
    surface: ref("--plot-surface"), trace: ref("--plot-trace"), grey: ref("--plot-grey"), mark: ref("--plot-mark"),
    range: ref("--plot-range"), note: ref("--plot-note"), noteFill: ref("--plot-note-fill"), noteLine: ref("--plot-note-line"),
    select: ref("--plot-select"), window: ref("--plot-window"), labelBg: ref("--plot-label-bg"), tipBg: ref("--plot-tip-bg"),
  };
  // Colour-blind-safe categorical order (validated adjacent-pair order). A charge state's colour is
  // fixed by z, never by its rank among the states shown.
  var PALETTE = [1, 2, 3, 4, 5, 6, 7, 8].map(function (i) { return ref("--plot-cat-" + i); });
  /** "var(--name, <light value>)" for CSS written by the plot modules. */
  function cssVar(name) { return "var(" + name + "," + (THEME_LIGHT[name] || "currentColor") + ")"; }

  function parseColor(c) {
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(c || "");
    if (m) {
      var hx = m[1].length === 3 ? m[1].replace(/(.)/g, "$1$1") : m[1];
      return [parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2, 4), 16), parseInt(hx.slice(4, 6), 16), 1];
    }
    m = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(c || "");
    if (m) return [+m[1], +m[2], +m[3], m[4] != null ? +m[4] : 1];
    return null;
  }
  // rgba() of a colour with its alpha multiplied by a (named system colours are returned as they are)
  function alphaOf(c, a) {
    var p = parseColor(c);
    if (!p) return c;
    return "rgba(" + p[0] + "," + p[1] + "," + p[2] + "," + +(p[3] * a).toFixed(4) + ")";
  }
  var VAR_RE = /^var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)$/;
  var MIX_RE = /^color-mix\(\s*in srgb\s*,\s*(.+?)\s+([\d.]+)%\s*,\s*transparent\s*\)$/;
  /** A colour of a plot spec as a concrete colour of `theme` (default: the screen's current theme). */
  function resolveColor(c, theme) {
    if (typeof c !== "string") return c;
    var m = VAR_RE.exec(c);
    if (m) {
      var t = theme || screenTheme();
      var v = t[m[1]];
      if (v == null || v === "") v = m[2] != null ? resolveColor(m[2].trim(), t) : THEME_LIGHT[m[1]];
      return v;
    }
    m = MIX_RE.exec(c);
    if (m) return alphaOf(resolveColor(m[1], theme), +m[2] / 100);
    return c;
  }

  var root = document.documentElement;
  var forcedMq = null;
  try { forcedMq = window.matchMedia ? window.matchMedia("(forced-colors: active)") : null; } catch (e) { forcedMq = null; }
  function forced() { return !!(forcedMq && forcedMq.matches); }
  function themeKey() { return (root.getAttribute("data-theme") || "") + (forced() ? "|forced" : ""); }
  // A CSS system colour as rgb() (for the canvas), read through a probe element.
  function systemColor(name) {
    var host = document.body || root;
    var p = document.createElement("span");
    p.style.cssText = "position:absolute;display:none;color:" + name;
    host.appendChild(p);
    var v = getComputedStyle(p).color;
    host.removeChild(p);
    return v || name;
  }
  // Windows high contrast: plots in the system's colours (text colour on the window colour; marks of
  // interest in the highlight colour). Charge states keep their labels and dash patterns.
  function forcedTheme() {
    var ink = systemColor("CanvasText"), bg = systemColor("Canvas"), hi = systemColor("Highlight");
    var grey = systemColor("GrayText"), link = systemColor("LinkText");
    var t = {
      "--plot-surface": bg, "--plot-ink": ink, "--plot-ink-2": ink, "--plot-grid": grey, "--plot-axis": ink,
      "--plot-trace": ink, "--plot-grey": grey, "--plot-mark": ink, "--plot-range": hi, "--plot-note": hi,
      "--plot-note-fill": alphaOf(hi, 0.15), "--plot-note-line": hi, "--plot-select": alphaOf(hi, 0.25),
      "--plot-window": hi, "--plot-label-bg": bg, "--plot-tip-bg": bg,
    };
    [ink, hi, link, grey, ink, hi, link, grey].forEach(function (c, i) { t["--plot-cat-" + (i + 1)] = c; });
    return t;
  }
  var themeCache = null, themeCacheKey = null;
  /** The screen's current theme: {"--token": value} read from the page's CSS (light values where missing). */
  function screenTheme() {
    var key = themeKey();
    if (themeCache && key === themeCacheKey) return themeCache;
    var t = {};
    var cs = null;
    try { cs = getComputedStyle(root); } catch (e) { cs = null; }
    Object.keys(THEME_LIGHT).forEach(function (k) {
      var v = cs ? cs.getPropertyValue(k).trim() : "";
      t[k] = v || THEME_LIGHT[k];
    });
    if (forced()) Object.assign(t, forcedTheme());
    themeCache = t;
    themeCacheKey = key;
    return t;
  }
  function col(c) { return resolveColor(c, screenTheme()); }
  // uPlot takes colour functions: evaluated at every draw, so a redraw shows the current theme.
  function themed(c) { return function () { return col(c); }; }

  var STATUS = {
    listed: { label_zh: "已列出", dash: null, width: 1.5 },
    unconfirmed: { label_zh: "未确认", dash: [5, 4], width: 1.25 },
    fitted: { label_zh: "仅拟合", dash: [2, 3], width: 1, grey: true },
  };

  // Colour with opacity a: hex -> rgba(); a token reference -> color-mix() of it (resolved when drawn).
  function withAlpha(hex, a) {
    if (typeof hex === "string" && (VAR_RE.test(hex) || MIX_RE.test(hex))) {
      return "color-mix(in srgb, " + hex + " " + +(a * 100).toFixed(2) + "%, transparent)";
    }
    var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
    if (!m) return hex;
    return "rgba(" + parseInt(m[1], 16) + "," + parseInt(m[2], 16) + "," + parseInt(m[3], 16) + "," + a + ")";
  }
  function chargeColor(z) {
    z = Math.abs(Math.round(+z)) || 1;
    return PALETTE[(z - 1) % PALETTE.length];
  }
  // Style of a charge state's line, stick or comb mark: listed = solid, unconfirmed = dashed, fitted-only = grey.
  function stateStyle(z, status) {
    var st = STATUS[status] || STATUS.listed;
    return {
      color: st.grey ? COLORS.grey : chargeColor(z),
      dash: st.dash ? st.dash.slice() : null,
      width: st.width,
      status_zh: st.label_zh,
      hollow: status === "unconfirmed",
    };
  }

  // ---------------------------------------------------------------- formatting
  // Decimals that show a tick increment exactly (0.25 -> 2, 0.2 -> 1, 5 -> 0).
  function decimalsFor(incr) {
    if (!(incr > 0) || !isFinite(incr)) return 2;
    for (var d = 0; d <= 6; d++) {
      var v = incr * Math.pow(10, d);
      if (Math.abs(v - Math.round(v)) < 1e-6 * Math.max(1, v)) return d;
    }
    return 6;
  }
  function fmtNum(v, digits) {
    if (v == null || !isFinite(v)) return "—";
    var a = Math.abs(v);
    if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(digits != null ? Math.min(digits, 3) : 3).replace("e+", "e");
    if (digits != null) return v.toFixed(digits);
    return String(+v.toPrecision(5));
  }
  // Tick labels: one exponent for the whole axis when values are large (0, 0.5e6, 1.0e6, ...).
  function tickLabels(splits) {
    if (!splits || !splits.length) return [];
    var maxAbs = 0;
    for (var i = 0; i < splits.length; i++) maxAbs = Math.max(maxAbs, Math.abs(splits[i]));
    var incr = splits.length > 1 ? Math.abs(splits[1] - splits[0]) : maxAbs || 1;
    if (maxAbs >= 1e5) {
      var e = Math.floor(Math.log10(maxAbs));
      var f = Math.pow(10, e);
      var d = decimalsFor(incr / f);
      return splits.map(function (v) { return v === 0 ? "0" : (v / f).toFixed(d) + "e" + e; });
    }
    var dd = decimalsFor(incr);
    return splits.map(function (v) { return v.toFixed(dd); });
  }
  function axisTitle(ax) {
    if (!ax) return "";
    return ax.unit ? ax.label + " (" + ax.unit + ")" : ax.label || "";
  }
  function approxWidth(text, size) {
    var w = 0;
    String(text).split("").forEach(function (ch) { w += ch.charCodeAt(0) > 0x2e80 ? size : size * 0.56; });
    return w;
  }
  // The y-axis title as long as the plot is tall enough for it: label (unit), else the label alone.
  function fitTitle(ax, avail) {
    var full = axisTitle(ax);
    if (!(avail > 0) || approxWidth(full, 12) + 6 <= avail) return full;
    if (approxWidth(ax.label || "", 12) + 6 <= avail) return ax.label || "";
    return "";
  }

  // ---------------------------------------------------------------- styles
  var CSS = [
    ".lp-plot{position:relative;margin:0 0 10px 0;font-family:" + FONT_FAMILY + ";color:" + cssVar("--plot-ink") + ";min-width:0}",
    ".lp-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-height:22px;margin-bottom:0}",
    ".lp-title{flex:1 1 auto;min-width:120px;font-size:13px;line-height:1.3}",
    ".lp-title .lp-t{font-weight:600}",
    ".lp-title .lp-sub{color:" + cssVar("--plot-ink-2") + ";font-size:12px;margin-left:8px}",
    ".lp-tools{display:flex;gap:4px;align-items:center;flex-wrap:wrap;position:relative}",
    ".lp-tools .lp-keep{display:inline-flex;gap:4px;align-items:center}",
    ".lp-btn{font:12px/1.3 " + FONT_FAMILY + ";padding:1px 7px;border:1px solid " + cssVar("--control-border") + ";border-radius:4px;background:" + cssVar("--bg") + ";color:" + cssVar("--fg") + ";cursor:pointer;white-space:nowrap}",
    ".lp-btn:hover{background:" + cssVar("--hover") + "}",
    ".lp-btn[aria-pressed=true]{background:" + cssVar("--sel") + ";border-color:" + cssVar("--sel-line") + ";color:" + cssVar("--fg") + "}",
    ".lp-btn:disabled{opacity:.5;cursor:default}",
    ".lp-menu{position:absolute;right:0;top:100%;z-index:30;background:" + cssVar("--bg") + ";border:1px solid " + cssVar("--line-strong") + ";border-radius:4px;box-shadow:0 4px 12px " + cssVar("--shadow-md") + ";padding:4px 0;min-width:150px}",
    ".lp-menu button{display:block;width:100%;text-align:left;font:12px/1.6 " + FONT_FAMILY + ";padding:2px 12px;border:0;background:none;cursor:pointer;color:" + cssVar("--fg") + "}",
    ".lp-menu button:hover,.lp-menu button:focus{background:" + cssVar("--hover") + "}",
    ".lp-menu button:focus-visible{outline:2px solid " + cssVar("--accent") + ";outline-offset:-2px}",
    ".lp-canvas{position:relative;width:100%}",
    ".lp-canvas .uplot{font-family:" + FONT_FAMILY + "}",
    ".lp-canvas .u-select{background:" + cssVar("--plot-select") + "}",
    ".lp-plot.lp-notemode .u-over{cursor:crosshair}",
    // above the uPlot canvas, which comes later in the box and is filled with the plot surface
    // (below the note-mode hint, the tooltip and the prompt)
    ".lp-empty{position:absolute;z-index:10;left:0;right:0;top:40%;text-align:center;color:" + cssVar("--plot-ink-2") + ";font-size:13px;pointer-events:none}",
    ".lp-tip{position:absolute;z-index:20;pointer-events:none;background:" + cssVar("--plot-tip-bg") + ";border:1px solid " + cssVar("--line-strong") + ";border-radius:4px;padding:3px 7px;font-size:12px;line-height:1.45;box-shadow:0 2px 6px " + cssVar("--shadow-sm") + ";white-space:nowrap;display:none;color:" + cssVar("--plot-ink") + "}",
    ".lp-tip .lp-tx{color:" + cssVar("--plot-ink-2") + "}",
    ".lp-tip .lp-sw,.lp-legend .lp-sw{display:inline-block;vertical-align:middle;margin-right:4px}",
    ".lp-tip .lp-v{font-variant-numeric:tabular-nums;margin-left:6px}",
    ".lp-legend{display:flex;flex-wrap:wrap;gap:2px 12px;font-size:12px;color:" + cssVar("--plot-ink-2") + ";padding:2px 0 0 0}",
    ".lp-legend .lp-li{cursor:default;white-space:nowrap;user-select:none}",
    ".lp-legend .lp-li.lp-ser{cursor:pointer}",
    ".lp-legend .lp-li.lp-off{opacity:.4;text-decoration:line-through}",
    ".lp-hint{position:absolute;left:8px;top:4px;z-index:15;background:" + cssVar("--warn-bg") + ";border:1px solid " + cssVar("--plot-note-line") + ";border-radius:4px;padding:1px 8px;font-size:12px;color:" + cssVar("--warn-text") + "}",
    ".lp-prompt{position:absolute;left:8px;right:8px;top:4px;z-index:25;display:flex;gap:6px;align-items:center;background:" + cssVar("--bg") + ";border:1px solid " + cssVar("--sel-line") + ";border-radius:5px;padding:4px 6px;box-shadow:0 3px 10px " + cssVar("--shadow-md") + ";font-size:12px}",
    ".lp-prompt input{flex:1 1 auto;min-width:80px;font:12px/1.5 " + FONT_FAMILY + ";padding:2px 6px;border:1px solid " + cssVar("--control-border") + ";border-radius:3px;background:" + cssVar("--bg") + ";color:" + cssVar("--fg") + "}",
    ".lp-prompt .lp-pl{color:" + cssVar("--plot-ink-2") + ";white-space:nowrap}",
  ].join("\n");
  function ensureCss() {
    if (document.getElementById("lcms-plots-css")) return;
    var st = document.createElement("style");
    st.id = "lcms-plots-css";
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  // the "?" of an option: nothing on pages without the help panel (test harness pages); a null
  // label takes the help text's title
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== "function") return null;
    var o = opts || {};
    return H.trigger(id, { label: label, target: o.target || null, small: !!o.small });
  }
  // A small inline SVG swatch for legends and tooltips.
  function swatch(item) {
    var ns = "http://www.w3.org/2000/svg";
    var s = document.createElementNS(ns, "svg");
    s.setAttribute("width", "18");
    s.setAttribute("height", "10");
    s.setAttribute("class", "lp-sw");
    var kind = item.kind || "line";
    if (kind === "text") { s.setAttribute("width", "0"); return s; }   // a note in the legend, no mark
    var c = col(item.color || COLORS.ink);
    var shape;
    if (kind === "area") {
      shape = document.createElementNS(ns, "rect");
      shape.setAttribute("x", "1"); shape.setAttribute("y", "1"); shape.setAttribute("width", "16"); shape.setAttribute("height", "8");
      shape.setAttribute("fill", c); shape.setAttribute("fill-opacity", String(item.alpha != null ? Math.max(item.alpha, 0.25) : 0.3));
    } else if (kind === "bar" || kind === "stick") {
      shape = document.createElementNS(ns, "g");
      [5, 9, 13].forEach(function (x, i) {
        var l = document.createElementNS(ns, "line");
        l.setAttribute("x1", x); l.setAttribute("x2", x); l.setAttribute("y1", "10"); l.setAttribute("y2", String(kind === "bar" ? [5, 1, 4][i] : 1));
        l.setAttribute("stroke", c); l.setAttribute("stroke-width", "1.5");
        if (item.dash) l.setAttribute("stroke-dasharray", "2 1.5");
        shape.appendChild(l);
      });
    } else {
      shape = document.createElementNS(ns, "line");
      shape.setAttribute("x1", "1"); shape.setAttribute("x2", "17"); shape.setAttribute("y1", "5"); shape.setAttribute("y2", "5");
      shape.setAttribute("stroke", c); shape.setAttribute("stroke-width", String(Math.max(1.5, item.width || 1.5)));
      if (item.dash) shape.setAttribute("stroke-dasharray", item.dash.map(function (d) { return Math.max(1, d * 0.6); }).join(" "));
    }
    s.appendChild(shape);
    return s;
  }

  // ---------------------------------------------------------------- data helpers
  function toArr(a) {
    if (!a) return [];
    return Array.isArray(a) ? a : Array.prototype.slice.call(a);
  }
  function sameX(a, b) {
    if (a === b) return true;
    if (!a || !b || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }
  // Join the series onto one ascending x axis (uPlot needs aligned columns); gaps from the join are
  // `undefined` (spanned), real nulls stay gaps.
  function buildTable(series) {
    if (!series.length) return [[]];
    var x0 = series[0].x;
    var allSame = series.every(function (s) { return sameX(s.x, x0); });
    if (allSame) {
      var t = [toArr(x0)];
      series.forEach(function (s) { t.push(toArr(s.y)); });
      return t;
    }
    var tables = series.map(function (s) { return [toArr(s.x), toArr(s.y)]; });
    return window.uPlot.join(tables);
  }
  function finiteRange(arr) {
    var lo = Infinity, hi = -Infinity;
    for (var i = 0; i < arr.length; i++) {
      var v = arr[i];
      if (v == null || !isFinite(v)) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    return lo <= hi ? [lo, hi] : null;
  }
  function nearestDefined(ys, idx, reach) {
    if (idx == null || !ys) return null;
    if (ys[idx] != null) return ys[idx];
    for (var k = 1; k <= reach; k++) {
      if (idx - k >= 0 && ys[idx - k] != null) return ys[idx - k];
      if (idx + k < ys.length && ys[idx + k] != null) return ys[idx + k];
    }
    return null;
  }

  // Path builder for centroid (stick) spectra: one vertical line per point, max kept per pixel column.
  function sticksPaths(u, sidx, idx0, idx1) {
    var xs = u.data[0], ys = u.data[sidx];
    var stroke = new Path2D();
    var yBase = u.valToPos(Math.max(0, u.scales.y.min), "y", true);
    var lastPx = null, lastTop = null;
    for (var i = idx0; i <= idx1; i++) {
      var v = ys[i];
      if (v == null) continue;
      var px = Math.round(u.valToPos(xs[i], "x", true)) + 0.5;
      var top = u.valToPos(v, "y", true);
      if (px === lastPx) {
        if (top < lastTop) { stroke.moveTo(px, yBase); stroke.lineTo(px, top); lastTop = top; }
        continue;
      }
      stroke.moveTo(px, yBase);
      stroke.lineTo(px, top);
      lastPx = px; lastTop = top;
    }
    return { stroke: stroke, fill: null, clip: null, band: null, gaps: null, flags: 0 };
  }

  // Sticks in x order (labels are placed left to right); unlabelled ones first so labels stay on top.
  // Left edge of a stick's label (width w): right of the stick at x, or left of it where the label
  // would run past the plot's right edge. r = pixels per CSS pixel.
  function stickLabelX(x, w, right, r) {
    r = r || 1;
    var lx = x + 3 * r;
    if (lx + w + 2 * r > right) lx = x - 3 * r - w;
    return lx;
  }
  function sortedSticks(sticks) {
    return (sticks || []).slice().sort(function (a, b) {
      if (!a.label !== !b.label) return a.label ? 1 : -1;
      return a.x - b.x;
    });
  }

  // True when the visible envelope bars stand closer than `minGap` pixels.
  function envelopeDense(bars, toPx, lo, hi, minGap) {
    var xs = [];
    (bars || []).forEach(function (b) { var x = toPx(b.x); if (x >= lo && x <= hi) xs.push(x); });
    xs.sort(function (a, b) { return a - b; });
    for (var i = 1; i < xs.length; i++) if (xs[i] - xs[i - 1] < minGap) return true;
    return false;
  }

  // Places marker labels (and their range bars) in up to `maxRows` rows so that none overlap;
  // a marker that fits no row keeps its line but has no label (zoom in to see it).
  // Markers with a larger `priority` are placed first (then by x).
  // toPx(x) -> pixel; measure(text) -> pixel width. Returns [{m, x, xa, xb, w, row}].
  function layoutMarkers(markers, toPx, measure, maxRows, gap) {
    var rows = [];
    for (var k = 0; k < maxRows; k++) rows.push([]);
    return (markers || []).slice().sort(function (a, b) {
      return (b.priority || 0) - (a.priority || 0) || a.x - b.x;
    }).map(function (m) {
      var x = toPx(m.x);
      var xa = m.x0 != null ? toPx(m.x0) : x, xb = m.x1 != null ? toPx(m.x1) : x;
      var w = m.label ? measure(m.label) : 0;
      var lo = Math.min(xa, x), hi = Math.max(xb, x + 3 + w);
      var row = -1;
      for (var r = 0; r < maxRows && (m.label || m.x0 != null); r++) {
        var free = rows[r].every(function (iv) { return hi + gap < iv[0] || lo > iv[1] + gap; });
        if (free) { row = r; rows[r].push([lo, hi]); break; }
      }
      return { m: m, x: x, xa: xa, xb: xb, w: w, row: row };
    });
  }

  // Profile spectra are often stored with the empty stretches left out; drawn as a line, the gaps
  // would be bridged. Where the step to the next point is far above the typical step, the trace is
  // brought down to zero on both sides, as the profile was there.
  function profileWithGaps(mz, y) {
    var n = mz ? mz.length : 0;
    if (n < 4) return { x: toArr(mz), y: toArr(y) };
    var rel = [];
    var stride = Math.max(1, Math.floor(n / 2000));
    for (var i = 1; i < n; i += stride) if (mz[i] > mz[i - 1]) rel.push((mz[i] - mz[i - 1]) / mz[i]);
    rel.sort(function (a, b) { return a - b; });
    var r = rel.length ? rel[Math.floor(rel.length / 2)] : 0;
    if (!(r > 0)) return { x: toArr(mz), y: toArr(y) };
    var ox = [], oy = [];
    for (var k = 0; k < n; k++) {
      ox.push(mz[k]); oy.push(y[k]);
      if (k + 1 < n && (mz[k + 1] - mz[k]) / mz[k] > 4 * r) {
        if (y[k] !== 0) { ox.push(mz[k] * (1 + r)); oy.push(0); }
        if (y[k + 1] !== 0) { ox.push(mz[k + 1] * (1 - r)); oy.push(0); }
      }
    }
    return { x: ox, y: oy };
  }
  // "sticks" for centroid spectra, "line" for profile ones: from the run's scan kind when known,
  // else from the data (centroid lists have no zero points and wide steps).
  function spectrumStyle(mz, y, scanKind) {
    if (scanKind === "centroid") return "sticks";
    if (scanKind === "profile") return "line";
    if (!mz || mz.length < 3) return "sticks";
    var zeros = 0;
    for (var i = 0; i < y.length; i++) if (!(y[i] > 0)) zeros++;
    if (zeros / y.length > 0.03) return "line";
    var gaps = [];
    for (var k = 1; k < mz.length; k += Math.max(1, Math.floor(mz.length / 400))) gaps.push((mz[k] - mz[k - 1]) / mz[k]);
    gaps.sort(function (a, b) { return a - b; });
    return gaps[Math.floor(gaps.length / 2)] > 2e-5 ? "sticks" : "line";
  }
  // A spectrum series ready for create(): style chosen, gaps of profile data closed at zero.
  function spectrumSeries(label, mz, y, scanKind, extra) {
    var style = spectrumStyle(mz, y, scanKind);
    var d = style === "line" ? profileWithGaps(mz, y) : { x: toArr(mz), y: toArr(y) };
    var ser = { label: label, x: d.x, y: d.y, color: COLORS.trace, width: 1, style: style };
    if (d.x.length !== mz.length) { ser.rawX = toArr(mz); ser.rawY = toArr(y); } // the data as given, for CSV
    return Object.assign(ser, extra || {});
  }

  // ---------------------------------------------------------------- groups and shared state
  var groups = new Map(); // syncKey -> Set(plot)
  var drag = null; // {plot, x, y, shift, note}
  // A click on a plot acts after this wait, unless a second click (double-click = 复原) follows.
  // A press anywhere else on a plot first runs the click that is waiting, so actions keep their order.
  var CLICK_DELAY_MS = 280;
  var pendingClick = null; // {plot, run, timer}
  function flushClick() {
    var p = pendingClick;
    if (!p) return;
    pendingClick = null;
    clearTimeout(p.timer);
    p.run();
  }
  function dropClick(plot) {
    if (pendingClick && (!plot || pendingClick.plot === plot)) {
      clearTimeout(pendingClick.timer);
      pendingClick = null;
    }
  }
  var hover = { plot: null, x: null, y: null };
  var allPlots = new Set();

  function groupOf(plot) {
    var key = plot.spec.syncKey;
    if (!key) return [plot];
    return Array.from(groups.get(key) || [plot]).filter(function (p) { return !p.destroyed; });
  }

  // ---------------------------------------------------------------- create
  function create(container, spec) {
    if (!window.uPlot) throw new Error("uPlot 未加载 (uPlot not loaded)");
    ensureCss();
    spec = Object.assign({ height: 180, series: [], windows: [], sticks: [], notes: [], markers: [] }, spec || {});
    spec.x = Object.assign({ label: "", unit: "" }, spec.x || {});
    spec.y = Object.assign({ label: "强度", unit: "", min0: true }, spec.y || {});

    var plot = {
      spec: spec, u: null, table: [[]], destroyed: false, noteMode: false,
      localNotes: [], _hidden: {},
    };
    var root = el("div", "lp-plot");
    root.setAttribute("data-plot", spec.id || "");
    var head = el("div", "lp-head");
    var titleBox = el("div", "lp-title");
    var titleT = el("span", "lp-t");
    var titleS = el("span", "lp-sub");
    titleBox.appendChild(titleT);
    titleBox.appendChild(titleS);
    var tools = el("div", "lp-tools");
    head.appendChild(titleBox);
    head.appendChild(tools);
    var canvasBox = el("div", "lp-canvas");
    var tip = el("div", "lp-tip");
    var empty = el("div", "lp-empty");
    var legend = el("div", "lp-legend");
    canvasBox.appendChild(tip);
    canvasBox.appendChild(empty);
    root.appendChild(head);
    root.appendChild(canvasBox);
    root.appendChild(legend);
    container.appendChild(root);
    plot.el = root;
    plot.canvasEl = canvasBox;
    plot.legendEl = legend;
    plot.toolsEl = tools;

    function renderTitle() {
      titleT.textContent = spec.title || "";
      titleS.textContent = spec.subtitle || "";
      titleS.style.display = spec.subtitle ? "" : "none";
    }

    // -------- toolbar
    function button(label, title, onClick) {
      var b = el("button", "lp-btn", label);
      b.type = "button";
      if (title) b.title = title;
      b.addEventListener("click", function (ev) { ev.stopPropagation(); onClick(b, ev); });
      return b;
    }
    // 保存图片 ▾ opens a menu (a menu button): Enter, Space or the down arrow open it with the
    // focus on its first item; the arrows, Home and End move between the items; Escape closes it
    // and gives the focus back to the button; Tab closes it and moves on.
    var menu = null, menuButton = null;
    function onDocClick(e) {
      if (!menu) return;
      if (menu.contains(e.target) || (menuButton && menuButton.contains(e.target))) return;   // the items and the button act themselves
      closeMenu(false);
    }
    function closeMenu(refocus) {
      if (menu && menu.parentNode) menu.parentNode.removeChild(menu);
      menu = null;
      document.removeEventListener("click", onDocClick, true);
      if (menuButton) {
        menuButton.setAttribute("aria-expanded", "false");
        if (refocus === true && menuButton.isConnected) menuButton.focus();
      }
    }
    function menuItems() { return menu ? Array.prototype.slice.call(menu.querySelectorAll('[role="menuitem"]')) : []; }
    function focusItem(i) {
      var items = menuItems();
      if (!items.length) return;
      items[(i % items.length + items.length) % items.length].focus();
    }
    function onMenuKey(e) {
      var items = menuItems(), at = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); focusItem(at + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); focusItem(at < 0 ? -1 : at - 1); }
      else if (e.key === "Home") { e.preventDefault(); focusItem(0); }
      else if (e.key === "End") { e.preventDefault(); focusItem(-1); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(true); }
      else if (e.key === "Tab") closeMenu(false);
    }
    function openMenu(btn, first) {
      menu = el("div", "lp-menu");
      menu.setAttribute("role", "menu");
      menu.setAttribute("aria-label", "保存图片的格式");
      var item = function (label, title, kind) {
        var b = button(label, title, function () { closeMenu(true); exporter(kind); });
        b.setAttribute("role", "menuitem");
        b.setAttribute("tabindex", "-1");
        b.setAttribute("data-export", kind);
        menu.appendChild(b);
      };
      item("SVG 矢量图", "可缩放的矢量图，适合报告", "svg");
      item("PNG 图片（2 倍分辨率）", "位图，2 倍屏幕分辨率", "png");
      menu.addEventListener("keydown", onMenuKey);
      tools.appendChild(menu);
      btn.setAttribute("aria-expanded", "true");
      focusItem(first || 0);
      setTimeout(function () { if (menu) document.addEventListener("click", onDocClick, true); }, 0);
    }
    function exporter(kind) {
      var ex = LCMS.ui.plotexport;
      if (!ex) { console.warn("plotexport 未加载 (plotexport.js not loaded)"); return; }
      return ex.save(plot, kind).catch(function () { /* reported by plotexport */ });
    }
    function renderTools() {
      closeMenu(false);
      tools.innerHTML = "";
      // one "?" after each run of tools that share a help id (t.help), marking that run; the
      // run's last tool and the "?" stay on one line where the bar wraps
      var run = [], runHelp = null;
      function keepWith(b, q) {
        var g = el("span", "lp-keep");
        tools.insertBefore(g, b);
        g.appendChild(b);
        g.appendChild(q);
      }
      function endRun() {
        var q = runHelp && run.length ? helpBtn(runHelp, null, { small: true, target: run.slice() }) : null;
        if (q) keepWith(run[run.length - 1], q);
        run = []; runHelp = null;
      }
      (spec.tools || []).forEach(function (t) {
        if ((t.help || null) !== runHelp) endRun();
        var b = button(t.label, t.title, function (btn, ev) { t.onClick(plot, btn, ev); });
        if (t.pressed != null) b.setAttribute("aria-pressed", t.pressed ? "true" : "false");
        if (t.id) b.setAttribute("data-tool", t.id);
        tools.appendChild(b);
        if (t.help) { runHelp = t.help; run.push(b); }
      });
      endRun();
      var save = button("保存图片 ▾", "保存为 SVG 或 PNG 图片（按当前缩放）。导出的图片始终为白底浅色样式，便于插入报告", function (btn) {
        if (menu) { closeMenu(true); return; }
        openMenu(btn, 0);
      });
      menuButton = save;
      save.setAttribute("aria-haspopup", "menu");
      save.setAttribute("aria-expanded", "false");
      save.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
        e.preventDefault();
        if (!menu) openMenu(save, e.key === "ArrowUp" ? -1 : 0);
        else focusItem(e.key === "ArrowUp" ? -1 : 0);
      });
      save.setAttribute("data-tool", "save-image");
      var csv = button("导出数据", "导出图中各曲线的数据（CSV，按当前缩放）", function () { exporter("csv"); });
      csv.setAttribute("data-tool", "export-csv");
      var note = button("添加标注", "单击放置标注，拖动标注一个范围；Esc 取消", function () { plot.startNote(); });
      note.setAttribute("data-tool", "add-note");
      var reset = button("重置缩放", "恢复缩放（也可双击图）", function () { plot.resetZoom(); });
      reset.setAttribute("data-tool", "reset-zoom");
      tools.appendChild(save);
      tools.appendChild(csv);
      tools.appendChild(note);
      tools.appendChild(reset);
      var common = helpBtn("plot:common", "图的操作", { small: true, target: root });
      if (common) keepWith(reset, common);
    }

    // -------- legend
    function legendItems() {
      var items = [];
      var ser = spec.series || [];
      if (ser.length >= 2) {
        ser.forEach(function (s, i) {
          if (s.legend === false) return;
          items.push({ label: s.legendLabel || s.label, color: s.color || COLORS.trace, dash: s.dash || null, width: s.width,
                       kind: s.style === "sticks" ? "stick" : "line", seriesIdx: i + 1 });
        });
      }
      if (spec.envelope && spec.envelope.bars && spec.envelope.bars.length) {
        items.push({ label: spec.envelope.label || "理论同位素包络", color: spec.envelope.color || COLORS.ink, kind: "bar" });
      }
      (spec.legendExtra || []).forEach(function (it) { items.push(it); });
      return items;
    }
    plot.legendItems = legendItems;
    function renderLegend() {
      legend.innerHTML = "";
      var items = legendItems();
      legend.style.display = items.length ? "" : "none";
      items.forEach(function (it) {
        var li = el("span", "lp-li");
        li.appendChild(swatch(it));
        li.appendChild(document.createTextNode(it.label));
        if (it.seriesIdx) {
          li.classList.add("lp-ser");
          li.title = "单击显示/隐藏";
          if (plot._hidden[it.seriesIdx]) li.classList.add("lp-off");
          li.addEventListener("click", function () {
            var hidden = !plot._hidden[it.seriesIdx];
            plot._hidden[it.seriesIdx] = hidden;
            li.classList.toggle("lp-off", hidden);
            if (plot.u) plot.u.setSeries(it.seriesIdx, { show: !hidden });
          });
        }
        legend.appendChild(li);
      });
    }

    // -------- drawing hooks
    function pxr() { return window.devicePixelRatio || 1; }
    function clipToPlot(u, ctx) {
      var b = u.bbox;
      ctx.save();
      ctx.beginPath();
      ctx.rect(b.left, b.top, b.width, b.height);
      ctx.clip();
    }
    function notesAll() { return (spec.notes || []).concat(plot.localNotes); }
    function drawUnder(u) {
      var ctx = u.ctx, b = u.bbox;
      // the plot's own surface (the canvas is otherwise transparent): the theme's --plot-surface
      ctx.fillStyle = col(COLORS.surface);
      ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
      clipToPlot(u, ctx);
      (spec.windows || []).forEach(function (w) {
        var a = u.valToPos(Math.min(w.x0, w.x1), "x", true), c = u.valToPos(Math.max(w.x0, w.x1), "x", true);
        if (!isFinite(a) || !isFinite(c)) return;
        ctx.globalAlpha = w.alpha != null ? w.alpha : 0.12;
        ctx.fillStyle = col(w.color || COLORS.window);
        ctx.fillRect(a, b.top, Math.max(1, c - a), b.height);
        ctx.globalAlpha = 1;
      });
      notesAll().forEach(function (n) {
        if (!Array.isArray(n.x)) return;
        var a = u.valToPos(Math.min(n.x[0], n.x[1]), "x", true), c = u.valToPos(Math.max(n.x[0], n.x[1]), "x", true);
        ctx.fillStyle = col(COLORS.noteFill);
        ctx.fillRect(a, b.top, Math.max(1, c - a), b.height);
      });
      ctx.restore();
    }
    function drawLabel(ctx, text, x, y, opts) {
      var r = pxr();
      ctx.font = (opts.bold ? "600 " : "") + Math.round((opts.size || 11) * r) + "px " + FONT_FAMILY;
      ctx.textBaseline = "top";
      ctx.textAlign = "left";   // uPlot leaves the alignment of its last axis label set
      var w = ctx.measureText(text).width;
      if (opts.box) {
        ctx.fillStyle = col(COLORS.labelBg);
        ctx.fillRect(x - 2 * r, y - 1 * r, w + 4 * r, (opts.size || 11) * r + 3 * r);
        if (opts.border) {
          ctx.strokeStyle = col(opts.border);
          ctx.lineWidth = 1 * r;
          ctx.setLineDash([]);
          ctx.strokeRect(x - 2 * r, y - 1 * r, w + 4 * r, (opts.size || 11) * r + 3 * r);
        }
      }
      ctx.fillStyle = col(opts.color || COLORS.ink);
      ctx.fillText(text, x, y);
      return w;
    }
    function drawOver(u) {
      var ctx = u.ctx, b = u.bbox, r = pxr();
      clipToPlot(u, ctx);
      // sticks (comb positions, isotope positions)
      var labelRows = [-1e9, -1e9];
      sortedSticks(spec.sticks).forEach(function (s) {
        var x = Math.round(u.valToPos(s.x, "x", true)) + 0.5;
        if (!(x >= b.left - 1 && x <= b.left + b.width + 1)) return;
        var y0 = b.top + (s.from != null ? s.from : 0) * b.height;
        var y1 = b.top + (s.to != null ? s.to : 1) * b.height;
        ctx.strokeStyle = col(s.color || COLORS.ink);
        ctx.lineWidth = (s.width || 1) * r;
        ctx.setLineDash(s.dash ? s.dash.map(function (d) { return d * r; }) : []);
        ctx.beginPath();
        ctx.moveTo(x, y0);
        ctx.lineTo(x, y1);
        ctx.stroke();
        if (s.label) {
          ctx.setLineDash([]);
          ctx.font = Math.round(11 * r) + "px " + FONT_FAMILY;
          var w = ctx.measureText(s.label).width;
          var lx = stickLabelX(x, w, b.left + b.width, r);
          var row = labelRows[0] + 4 * r < lx ? 0 : labelRows[1] + 4 * r < lx ? 1 : -1;
          if (row >= 0) { // labels that would overlap both rows are left out (zoom in to see them)
            var ly = s.labelAt != null ? b.top + s.labelAt * b.height : y0;
            drawLabel(ctx, s.label, lx, ly + 2 * r + row * 14 * r, { color: COLORS.ink, box: true });
            labelRows[row] = lx + w;
          }
        }
      });
      ctx.setLineDash([]);
      // theoretical envelope
      var env = spec.envelope;
      if (env && env.bars && env.bars.length) {
        var y0p = u.valToPos(Math.max(0, u.scales.y.min), "y", true);
        ctx.strokeStyle = col(env.color || COLORS.ink);
        ctx.globalAlpha = 0.75;
        // bars closer than 8 px (whole spectrum of a large molecule): thin bars, no dots
        var dense = envelopeDense(env.bars, function (v) { return u.valToPos(v, "x", true); }, b.left, b.left + b.width, 8 * r);
        env.bars.forEach(function (bar) {
          var x = Math.round(u.valToPos(bar.x, "x", true)) + 0.5;
          if (!(x >= b.left && x <= b.left + b.width)) return;
          var y = u.valToPos(bar.y, "y", true);
          ctx.lineWidth = (dense ? 1 : 2) * r;
          ctx.beginPath();
          ctx.moveTo(x, y0p);
          ctx.lineTo(x, y);
          ctx.stroke();
          if (dense) return;
          ctx.lineWidth = 1.25 * r;
          ctx.fillStyle = col(COLORS.surface);
          ctx.beginPath();
          ctx.arc(x, y, 3 * r, 0, 2 * Math.PI);
          ctx.fill();
          ctx.stroke();
        });
        ctx.globalAlpha = 1;
      }
      // markers (species overlay in the free viewer)
      // markers: dashed line at x; label and range bar in rows near the bottom
      ctx.font = Math.round(10 * r) + "px " + FONT_FAMILY;
      var placed = layoutMarkers(spec.markers, function (v) { return u.valToPos(v, "x", true); },
                                 function (t) { return ctx.measureText(t).width; }, 3, 4 * r);
      placed.forEach(function (o) {
        var m = o.m, x = Math.round(o.x) + 0.5;
        if (x >= b.left && x <= b.left + b.width) {
          ctx.strokeStyle = col(m.color || COLORS.mark);
          ctx.lineWidth = 1 * r;
          ctx.setLineDash([3 * r, 2 * r]);
          ctx.beginPath();
          ctx.moveTo(x, b.top);
          ctx.lineTo(x, b.top + b.height);
          ctx.stroke();
          ctx.setLineDash([]);
        }
        if (o.row < 0) return;
        var ly = b.top + b.height - (15 + o.row * 14) * r;
        if (m.x0 != null && m.x1 != null) {
          ctx.strokeStyle = col(withAlpha(m.barColor || m.color || COLORS.mark, 0.6));
          ctx.lineWidth = 2 * r;
          ctx.beginPath();
          ctx.moveTo(Math.max(b.left, o.xa), ly + 6 * r);
          ctx.lineTo(Math.min(b.left + b.width, o.xb), ly + 6 * r);
          ctx.stroke();
        }
        if (m.label && x >= b.left && x <= b.left + b.width) drawLabel(ctx, m.label, x + 3 * r, ly, { color: COLORS.mark, box: true, size: 10 });
      });
      // notes
      var noteRight = -1e9, noteRow = 0;
      notesAll().forEach(function (n) {
        var isRange = Array.isArray(n.x);
        var xa = u.valToPos(isRange ? Math.min(n.x[0], n.x[1]) : n.x, "x", true);
        var xb = isRange ? u.valToPos(Math.max(n.x[0], n.x[1]), "x", true) : xa;
        if (xb < b.left || xa > b.left + b.width) return;
        ctx.strokeStyle = col(COLORS.note);
        ctx.lineWidth = 1 * r;
        ctx.setLineDash(isRange ? [] : [4 * r, 3 * r]);
        ctx.beginPath();
        ctx.moveTo(Math.round(xa) + 0.5, b.top);
        ctx.lineTo(Math.round(xa) + 0.5, b.top + b.height);
        if (isRange) {
          ctx.moveTo(Math.round(xb) + 0.5, b.top);
          ctx.lineTo(Math.round(xb) + 0.5, b.top + b.height);
        }
        ctx.stroke();
        ctx.setLineDash([]);
        if (!isRange && n.y != null && isFinite(n.y)) {
          var yy = u.valToPos(n.y, "y", true);
          ctx.fillStyle = col(COLORS.note);
          ctx.beginPath();
          ctx.arc(xa, yy, 3.5 * r, 0, 2 * Math.PI);
          ctx.fill();
        }
        var text = String(n.text || "标注");
        if (text.length > 18) text = text.slice(0, 17) + "…";
        var lx = Math.max(b.left + 2 * r, xa + 3 * r);
        noteRow = lx < noteRight + 4 * r ? (noteRow + 1) % 3 : 0;
        var w = drawLabel(ctx, "▼ " + text, lx, b.top + b.height * 0.28 + noteRow * 15 * r,
                          { color: COLORS.note, box: true, border: COLORS.noteLine });
        noteRight = lx + w;
      });
      ctx.restore();
    }

    // -------- select (zoom, range select, note range) and clicks
    function hideSelect(u) { u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false); }
    function onSelect(u) {
      var sel = u.select;
      var src = drag && drag.plot === plot;
      if (!src) { if (sel.width > 0) hideSelect(u); return; }
      if (sel.width < 3) { hideSelect(u); return; }
      var x0 = u.posToVal(sel.left, "x"), x1 = u.posToVal(sel.left + sel.width, "x");
      hideSelect(u);
      var ctx = drag;
      drag = null;
      if (ctx.note) { finishNote([x0, x1], null); return; }
      if (ctx.shift && spec.onRangeSelect) { spec.onRangeSelect(x0, x1, ctx.event, plot); return; }
      plot.setXRange(x0, x1);
    }
    function onCursor(u) {
      var c = u.cursor;
      // the horizontal cursor line means something on the plot under the mouse only
      var yl = u.root.querySelector(".u-cursor-y");
      if (yl) yl.style.visibility = c.event == null ? "hidden" : "";
      if (c.left == null || c.left < 0 || c.idx == null) { tip.style.display = "none"; return; }
      // Only the plot under the mouse shows a tooltip; plots that follow through the shared cursor
      // only draw the cursor line.
      if (c.event == null) { tip.style.display = "none"; return; }
      var x = u.posToVal(c.left, "x"), y = u.posToVal(c.top, "y");
      hover.plot = plot; hover.x = x; hover.y = y;
      if (spec.onHover) spec.onHover(x, y, plot);
      renderTip(u, c.idx, c.left, c.top);
    }
    function renderTip(u, idx, left, top) {
      var xs = u.data[0];
      if (!xs || !xs.length) { tip.style.display = "none"; return; }
      var xd = spec.x.digits != null ? spec.x.digits : (spec.id === "spectrum" ? 4 : 3);
      tip.innerHTML = "";
      var head = el("div", "lp-tx", (spec.x.label || "x") + " " + fmtNum(xs[idx], xd) + (spec.x.unit ? " " + spec.x.unit : ""));
      tip.appendChild(head);
      var n = 0;
      (spec.series || []).forEach(function (s, i) {
        var si = i + 1;
        if (!u.series[si] || !u.series[si].show || s.tooltip === false) return;
        var v = nearestDefined(u.data[si], idx, 3);
        if (v == null) return;
        var row = el("div");
        row.appendChild(swatch({ color: s.color, dash: s.dash, kind: s.style === "sticks" ? "stick" : "line" }));
        row.appendChild(document.createTextNode(s.label || ""));
        row.appendChild(el("span", "lp-v", fmtNum(v)));
        tip.appendChild(row);
        n++;
      });
      if (!n) { tip.style.display = "none"; return; }
      tip.style.display = "block";
      var r = pxr();
      var offL = u.bbox.left / r, offT = u.bbox.top / r;
      var w = tip.offsetWidth, boxW = canvasBox.clientWidth;
      var lx = offL + left + 14;
      if (lx + w > boxW - 4) lx = offL + left - w - 14;
      tip.style.left = Math.max(0, lx) + "px";
      tip.style.top = Math.max(0, offT + Math.min(top, u.bbox.height / r - tip.offsetHeight) - 6) + "px";
    }

    function buildOpts(width) {
      var ser = spec.series || [];
      var useSticksHead = (spec.sticks && spec.sticks.length) || (spec.notes && spec.notes.length);
      var opts = {
        width: width,
        height: spec.height,
        padding: [10, 14, 0, 2],
        legend: { show: false },
        cursor: {
          drag: { x: true, y: false, setScale: false },
          bind: { dblclick: function () { return null; } },
          points: { size: 6, width: 1 },
          focus: { prox: -1 },
        },
        select: { show: true },
        scales: {
          x: {
            time: false,
            range: function (u, min, max) {
              if (min == null || max == null || !isFinite(min) || !isFinite(max)) {
                return spec.home ? spec.home.slice() : [0, 1];
              }
              if (min === max) {
                var d = Math.abs(min) * 0.01 || 1;
                return [min - d, max + d];
              }
              return [min, max];
            },
          },
          y: {
            range: function (u, min, max) {
              if (min == null || max == null || !isFinite(min) || !isFinite(max)) return [0, 1];
              var lo = spec.y.min0 === false ? min : Math.min(0, min);
              var hi = max;
              var env = spec.envelope && spec.envelope.bars;
              if (env && env.length) {
                var xs = u.scales.x;
                env.forEach(function (bar) { if (bar.x >= xs.min && bar.x <= xs.max && bar.y > hi) hi = bar.y; });
              }
              if (!(hi > lo)) hi = lo + (Math.abs(lo) || 1);
              return [lo, hi + (hi - lo) * (useSticksHead ? 0.16 : 0.06)];
            },
          },
        },
        axes: [
          {
            stroke: themed(COLORS.ink2), font: "11px " + FONT_FAMILY, labelFont: "12px " + FONT_FAMILY,
            label: spec.x.hideTitle ? null : axisTitle(spec.x), labelSize: spec.x.hideTitle ? 0 : 18, labelGap: 0,
            size: spec.x.hideTitle ? 24 : 32, gap: 3, space: 64,
            grid: { stroke: themed(COLORS.grid), width: 1 }, ticks: { stroke: themed(COLORS.axis), width: 1, size: 4 },
            border: { show: true, stroke: themed(COLORS.axis), width: 1 },
            values: function (u, splits) { return tickLabels(splits); },
          },
          {
            stroke: themed(COLORS.ink2), font: "11px " + FONT_FAMILY, labelFont: "12px " + FONT_FAMILY,
            label: function (u) { return fitTitle(spec.y, u.bbox.height / (window.devicePixelRatio || 1)); },
            labelSize: 18, labelGap: 0, size: 50, gap: 3, space: 26,
            grid: { stroke: themed(COLORS.grid), width: 1 }, ticks: { stroke: themed(COLORS.axis), width: 1, size: 4 },
            border: { show: true, stroke: themed(COLORS.axis), width: 1 },
            values: function (u, splits) { return tickLabels(splits); },
          },
        ],
        series: [{ label: axisTitle(spec.x) }],
        hooks: {
          drawClear: [drawUnder],
          draw: [drawOver],
          setSelect: [onSelect],
          setCursor: [onCursor],
        },
      };
      if (spec.syncKey) opts.cursor.sync = { key: spec.syncKey, setSeries: false, scales: ["x", null] };
      if (!ser.length) {
        opts.series.push({ label: "", stroke: "transparent", width: 0, points: { show: false } });
      }
      ser.forEach(function (s, i) {
        var o = {
          label: s.label || "",
          stroke: themed(s.color || COLORS.trace),
          width: s.width != null ? s.width : 1.25,
          dash: s.dash || undefined,
          spanGaps: false,
          show: !plot._hidden[i + 1] && s.show !== false,
          points: { show: s.points != null ? s.points : undefined, size: 5, fill: themed(s.color || COLORS.trace), stroke: themed(s.color || COLORS.trace) },
        };
        if (s.style === "sticks") {
          o.paths = sticksPaths;
          o.points = { show: false };
        }
        opts.series.push(o);
      });
      return opts;
    }

    function dataFor() {
      var ser = spec.series || [];
      if (!ser.length) return [[], []];
      return buildTable(ser);
    }

    function currentWidth() {
      var w = canvasBox.clientWidth || container.clientWidth || 0;
      return Math.max(200, w || 600);
    }

    // A single click acts only once it is clear that no second click follows: a double-click
    // (复原缩放) must not also run the plot's click action, once or twice.
    function cancelPendingClick() { dropClick(plot); }
    function attachEvents(u) {
      var over = u.over;
      over.addEventListener("mousedown", function (ev) {
        if (ev.button !== 0) return;
        if (pendingClick) {
          if (pendingClick.plot === plot && ev.detail >= 2) dropClick(plot); // second press of a double-click
          else flushClick();
        }
        drag = { plot: plot, x: ev.clientX, y: ev.clientY, shift: ev.shiftKey, note: plot.noteMode, event: ev };
        var up = function (e2) {
          window.removeEventListener("mouseup", up, true);
          var ctx = drag;
          if (!ctx || ctx.plot !== plot) return;
          var moved = Math.abs(e2.clientX - ctx.x) + Math.abs(e2.clientY - ctx.y);
          if (moved >= 4) return; // a drag: handled by setSelect
          drag = null;
          var rect = over.getBoundingClientRect();
          var lx = e2.clientX - rect.left, ty = e2.clientY - rect.top;
          var x = u.posToVal(lx, "x"), y = u.posToVal(ty, "y");
          if (ctx.note) { finishNote(x, y); return; }
          if (!spec.onClick) return;
          flushClick();
          if (e2.detail >= 2) return; // second click of a double-click: the zoom reset only
          var run = function () { if (!plot.destroyed && plot.u === u && spec.onClick) spec.onClick(x, y, e2, plot); };
          var entry = { plot: plot, run: run, timer: 0 };
          entry.timer = setTimeout(function () {
            if (pendingClick === entry) pendingClick = null;
            run();
          }, CLICK_DELAY_MS);
          pendingClick = entry;
        };
        window.addEventListener("mouseup", up, true);
      });
      over.addEventListener("dblclick", function (ev) {
        ev.preventDefault();
        cancelPendingClick();
        if (plot.noteMode) return;
        plot.resetZoom();
      });
      over.addEventListener("mouseleave", function () { tip.style.display = "none"; });
    }

    function build() {
      if (plot.u) { plot.u.destroy(); plot.u = null; }
      plot._askedRange = null;
      var data = dataFor();
      plot.table = data;
      var keepRange = plot._pendingRange;
      plot._pendingRange = null;
      var u = new window.uPlot(buildOpts(currentWidth()), data, canvasBox);
      plot.u = u;
      attachEvents(u);
      var n = data[0] ? data[0].length : 0;
      empty.textContent = spec.emptyText || "无数据";
      empty.style.display = n ? "none" : "";
      if (keepRange) plot.setXRange(keepRange[0], keepRange[1], { group: false });
      else if (spec.home) plot.setXRange(spec.home[0], spec.home[1], { group: false });
      else if (n === 1) { var fr = plot.fullXRange(); plot.setXRange(fr[0], fr[1], { group: false }); }
    }

    // -------- public methods
    plot.update = function (patch, opts) {
      var keep = opts && opts.keepZoom ? plot.getXRange() : null;
      // a TIC plot with the background-ion switch: what the caller changes is the base the
      // switch draws from (the series of all ions, the caller's tools and subtitle)
      var tx = plot._tic && !plot._tic.applying && patch ? plot._tic : null;
      if (tx) ["series", "tools", "subtitle"].forEach(function (k) { if (k in patch) tx.base[k] = patch[k] || (k === "subtitle" ? "" : []); });
      Object.assign(spec, patch || {});
      renderTitle();
      renderTools();
      renderLegend();
      if (patch && ("series" in patch || "x" in patch || "y" in patch || "height" in patch || "syncKey" in patch)) {
        if ("series" in patch) plot._hidden = {};
        if (keep) plot._pendingRange = keep;
        build();
      } else if (plot.u) {
        plot.u.redraw(false);
      }
      if (tx && tx.shown && ("series" in patch || "tools" in patch || "subtitle" in patch)) ticApply(plot);
      return plot;
    };
    plot.setSeries = function (series, opts) { return plot.update({ series: series || [] }, opts); };
    plot.setOverlays = function (o) {
      ["windows", "sticks", "envelope", "markers", "legendExtra"].forEach(function (k) { if (o && k in o) spec[k] = o[k]; });
      renderLegend();
      if (plot.u) plot.u.redraw(false);
      return plot;
    };
    plot.setNotes = function (notes) {
      spec.notes = notes || [];
      if (plot.u) plot.u.redraw(false);
      return plot;
    };
    plot.setTitle = function (title, subtitle) {
      if (title != null) spec.title = title;
      if (subtitle != null) spec.subtitle = subtitle;
      renderTitle();
    };
    plot.fullXRange = function () {
      var xs = plot.table[0] || [];
      var r = finiteRange(xs.length > 2 ? [xs[0], xs[xs.length - 1]] : xs);
      if (!r) return spec.home ? spec.home.slice() : [0, 1];
      if (r[0] === r[1]) { var d = Math.abs(r[0]) * 0.01 || 1; return [r[0] - d, r[1] + d]; }
      return r;
    };
    plot.getXRange = function () {
      if (!plot.u) return null;
      var a = plot.u.scales.x.min, b = plot.u.scales.x.max;
      if (a != null && b != null) return [a, b];
      // uPlot sets its scales a moment after it is made: answer with the range asked for
      return plot._askedRange ? plot._askedRange.slice() : spec.home ? spec.home.slice() : plot.fullXRange();
    };
    plot.getYRange = function () {
      if (!plot.u) return null;
      return [plot.u.scales.y.min, plot.u.scales.y.max];
    };
    plot.setXRange = function (a, b, opts) {
      if (!(isFinite(a) && isFinite(b))) return;
      if (a > b) { var t = a; a = b; b = t; }
      if (a === b) { var d = Math.abs(a) * 0.001 || 0.01; a -= d; b += d; }
      var targets = opts && opts.group === false ? [plot] : groupOf(plot);
      targets.forEach(function (p) { if (p.u) { p._askedRange = [a, b]; p.u.setScale("x", { min: a, max: b }); } });
    };
    plot.resetZoom = function () {
      var cur = plot.getXRange();
      var home = spec.home;
      var atHome = home && cur && Math.abs(cur[0] - home[0]) < 1e-9 * (1 + Math.abs(home[0])) &&
                   Math.abs(cur[1] - home[1]) < 1e-9 * (1 + Math.abs(home[1]));
      var mode = home && !atHome ? "home" : "full";
      groupOf(plot).forEach(function (p) {
        if (!p.u) return;
        var r = mode === "home" && p.spec.home ? p.spec.home : p.fullXRange();
        p._askedRange = [r[0], r[1]];
        p.u.setScale("x", { min: r[0], max: r[1] });
      });
    };
    plot.setHeight = function (h) {
      if (!h || h === spec.height) return;
      spec.height = h;
      if (plot.u) plot.u.setSize({ width: currentWidth(), height: h });
    };
    // the page's theme changed: legends and canvas in the new colours; zoom, hidden series,
    // notes and the selection stay as they are
    plot.refreshTheme = function () {
      renderLegend();
      if (plot.u) plot.u.redraw(false);
    };
    plot.visibleSeries = function () {
      return (spec.series || []).map(function (s, i) { return { s: s, idx: i + 1 }; })
        .filter(function (o) { return plot.u && plot.u.series[o.idx] && plot.u.series[o.idx].show; });
    };

    // -------- notes
    var hintEl = null, escHandler = null;
    function endNoteMode() {
      plot.noteMode = false;
      root.classList.remove("lp-notemode");
      if (hintEl && hintEl.parentNode) hintEl.parentNode.removeChild(hintEl);
      hintEl = null;
      if (escHandler) document.removeEventListener("keydown", escHandler, true);
      escHandler = null;
      var b = tools.querySelector('[data-tool="add-note"]');
      if (b) b.setAttribute("aria-pressed", "false");
    }
    plot.startNote = function () {
      if (plot.noteMode) { endNoteMode(); return; }
      plot.noteMode = true;
      root.classList.add("lp-notemode");
      hintEl = el("div", "lp-hint", "单击放置标注，拖动标注一个范围；Esc 取消");
      canvasBox.appendChild(hintEl);
      var b = tools.querySelector('[data-tool="add-note"]');
      if (b) b.setAttribute("aria-pressed", "true");
      // Esc ends the note mode, except in the option help panel, where it closes the panel
      escHandler = function (e) {
        if (e.key !== "Escape") return;
        if (e.target && e.target.closest && e.target.closest("#help-panel")) return;
        e.stopPropagation();
        endNoteMode();
      };
      document.addEventListener("keydown", escHandler, true);
    };
    function finishNote(x, y) {
      endNoteMode();
      plot.promptNote(x, y);
    }
    plot.promptNote = function (x, y) {
      var where = Array.isArray(x)
        ? fmtNum(Math.min(x[0], x[1]), 3) + "–" + fmtNum(Math.max(x[0], x[1]), 3)
        : fmtNum(x, spec.id === "spectrum" ? 4 : 3);
      return promptText(plot, { label: "标注 @ " + (spec.x.label || "x") + " " + where + (spec.x.unit ? " " + spec.x.unit : "") })
        .then(function (text) {
          if (text == null) return null;
          var note = { plot: spec.id, x: x, text: text };
          if (y != null && isFinite(y) && !Array.isArray(x)) note.y = y;
          if (spec.onNote) return Promise.resolve(spec.onNote(note, plot)).then(function () { return note; });
          note.id = "local-" + Date.now() + "-" + plot.localNotes.length;
          plot.localNotes.push(note);
          if (plot.u) plot.u.redraw(false);
          return note;
        });
    };

    plot.destroy = function () {
      plot.destroyed = true;
      closeMenu(false);
      cancelPendingClick();
      endNoteMode();
      if (ro) ro.disconnect();
      if (plot.u) plot.u.destroy();
      plot.u = null;
      if (spec.syncKey && groups.get(spec.syncKey)) groups.get(spec.syncKey).delete(plot);
      allPlots.delete(plot);
      if (hover.plot === plot) hover.plot = null;
      if (root.parentNode) root.parentNode.removeChild(root);
    };

    // -------- init
    if (spec.syncKey) {
      if (!groups.has(spec.syncKey)) groups.set(spec.syncKey, new Set());
      groups.get(spec.syncKey).add(plot);
    }
    allPlots.add(plot);
    renderTitle();
    renderTools();
    renderLegend();
    build();
    if (spec.id === "tic" && spec.ticSwitch !== false) ticAttach(plot);
    var lastW = currentWidth();
    var ro = null;
    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () {
        if (!plot.u || plot.destroyed) return;
        var w = canvasBox.clientWidth;
        if (w > 0 && Math.abs(w - lastW) >= 1) {
          lastW = w;
          plot.u.setSize({ width: Math.max(200, w), height: spec.height });
        }
      });
      ro.observe(canvasBox);
    }
    return plot;
  }

  // Inline text prompt inside a plot (not window.prompt). Resolves with the text or null.
  function promptText(plot, opts) {
    opts = opts || {};
    var host = plot && plot.canvasEl ? plot.canvasEl : document.body;
    var old = host.querySelector(".lp-prompt");
    if (old) old.parentNode.removeChild(old);
    return new Promise(function (resolve) {
      var form = el("form", "lp-prompt");
      form.appendChild(el("span", "lp-pl", opts.label || "标注"));
      var input = el("input");
      input.type = "text";
      input.placeholder = opts.placeholder || "标注内容";
      input.value = opts.value || "";
      input.setAttribute("aria-label", "标注内容");
      form.appendChild(input);
      var ok = el("button", "lp-btn", "确定");
      ok.type = "submit";
      var cancel = el("button", "lp-btn", "取消");
      cancel.type = "button";
      form.appendChild(ok);
      form.appendChild(cancel);
      var done = false;
      function finish(v) {
        if (done) return;
        done = true;
        if (form.parentNode) form.parentNode.removeChild(form);
        resolve(v);
      }
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var v = input.value.trim();
        finish(v ? v : null);
      });
      cancel.addEventListener("click", function () { finish(null); });
      input.addEventListener("keydown", function (e) {
        e.stopPropagation();
        if (e.key === "Escape") { e.preventDefault(); finish(null); }
      });
      form.addEventListener("mousedown", function (e) { e.stopPropagation(); });
      host.appendChild(form);
      setTimeout(function () { input.focus(); }, 0);
    });
  }

  // ---------------------------------------------------------------- theme changes
  // Every live plot is redrawn in the new colours when the page's theme changes: on the bus event
  // 'theme:changed' (LCMS.ui.theme), when <html data-theme> changes by any other means, and when
  // Windows high contrast is switched on or off.
  var appliedKey = themeKey();
  function applyTheme(force) {
    var key = themeKey();
    if (!force && key === appliedKey) return;
    appliedKey = key;
    themeCache = null;
    allPlots.forEach(function (p) {
      if (p.destroyed || !p.refreshTheme) return;
      try { p.refreshTheme(); } catch (e) { console.error("plot theme", e); }
    });
  }
  if (LCMS.bus && LCMS.bus.on) LCMS.bus.on("theme:changed", function () { applyTheme(false); });
  if (window.MutationObserver) {
    new MutationObserver(function () { applyTheme(false); })
      .observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  }
  if (forcedMq) {
    var onForced = function () { applyTheme(false); };
    if (forcedMq.addEventListener) forcedMq.addEventListener("change", onForced);
    else if (forcedMq.addListener) forcedMq.addListener(onForced);
  }

  // ---------------------------------------------------------------- TIC with background ions left out
  // A TIC plot (spec.id "tic": the review's and the free viewer's) offers 全部离子 / 已排除背景离子 /
  // 两者 where a TIC with the background ions of regions.tic_exclude left out exists for its
  // polarity (spec.polarity, else the polarity of the result's trace it draws, else the run's
  // only polarity). That trace is
  //   - the result's own (bundle.chromatograms, key "tic_excluded:<polarity>"), while the list in
  //     the settings (LCMS.store.ticExclude) gives the windows the result was processed with
  //     (bundle.tic_exclude.polarities["+" | "-"].mz_windows), or where the page holds no list;
  //   - else, before processing or after the list changed, the one computed from the open run with
  //     the list (LCMS.view.tic({op: "trace", polarity, entries, kind: "tic"}));
  //   - else the result's own where it has one (the list no longer gives windows for the polarity).
  // A polarity the list leaves nothing out of gets no switch (the result has no such trace for it
  // either). The choice is one for every TIC plot of the page; both traces by default.
  // Recomputed on tic:exclude-changed, run:opened, process:done, results:cleared, run:closed.
  var TICX = { mode: "both", cache: new Map(), timer: 0 };
  var TIC_MODES = [
    { id: "tic-all", mode: "all", label: "全部离子", title: "只显示全部离子的 TIC", help: "plot:tic-mode" },
    { id: "tic-excluded", mode: "excluded", label: "已排除背景离子",
      title: "只显示排除背景离子后的 TIC（处理时划分区域、积分 TIC 峰所用的 TIC）", help: "plot:tic-mode" },
    { id: "tic-both", mode: "both", label: "两者", title: "同时显示全部离子和已排除背景离子的 TIC", help: "plot:tic-mode" },
  ];
  var TIC_EXCLUDED_COLOR = PALETTE[1];
  var SCRIPT_SRC = (document.currentScript && document.currentScript.src) || "";
  /** Promise of LCMSTic (tic_core.js): the page's, else loaded once from beside this file's folder. */
  function ticCore() {
    if (window.LCMSTic) return Promise.resolve(window.LCMSTic);
    if (!LCMS._ticCoreLoading) {
      var src = SCRIPT_SRC.replace(/ui\/plots\.js(?:[?#].*)?$/, "tic_core.js");
      if (!SCRIPT_SRC || src === SCRIPT_SRC) return Promise.resolve(null);
      LCMS._ticCoreLoading = new Promise(function (resolve) {
        var s = document.createElement("script");
        s.src = src;
        s.onload = function () { resolve(window.LCMSTic || null); };
        s.onerror = function () { LCMS._ticCoreLoading = null; resolve(null); };
        (document.head || document.documentElement).appendChild(s);
      });
    }
    return LCMS._ticCoreLoading;
  }
  function polSign(p) {
    if (p === 1 || p === -1) return p;
    if (p == null || p === "") return null;
    if (typeof p === "string") return /^(neg|-)/i.test(p) ? -1 : /^(pos|\+)/i.test(p) ? 1 : null;
    return p < 0 ? -1 : p > 0 ? 1 : null;
  }
  function pageBundle() { var s = LCMS.store; return s && s.bundle ? s.bundle : null; }
  function pageList() { var s = LCMS.store; return s && Array.isArray(s.ticExclude) ? s.ticExclude : null; }
  function ticPolarity(plot) {
    var p = polSign(plot.spec.polarity);
    if (p != null) return p;
    var b = pageBundle(), s0 = plot._tic.base.series[0];
    if (b && s0) {
      var cs = b.chromatograms || [];
      for (var i = 0; i < cs.length; i++) {
        if (cs[i] && (cs[i].y === s0.y || cs[i].t === s0.x) && polSign(cs[i].polarity) != null) return polSign(cs[i].polarity);
      }
    }
    var run = (LCMS.store && LCMS.store.runInfo) || (b && b.run);
    var pols = run && run.polarities;
    return pols && pols.length === 1 ? polSign(pols[0]) : null;
  }
  function bundleTrace(b, sign) {
    var cs = (b && b.chromatograms) || [];
    for (var i = 0; i < cs.length; i++) {
      var c = cs[i];
      if (!c || c.kind !== "tic" || !c.t || !c.t.length) continue;
      if (c.key === "tic_excluded:" + sign || (c.excluded === true && polSign(c.polarity) === sign)) return c;
    }
    return null;
  }
  function processedWindows(T, b, sign) {
    var te = b && b.tic_exclude;
    if (!te) return [];
    var p = te.polarities && te.polarities[sign < 0 ? "-" : "+"];
    if (p && Array.isArray(p.mz_windows)) return p.mz_windows;
    try { return T.windows(te.entries || [], sign); } catch (e) { return null; }
  }
  function sameWindows(a, b) {
    if (!a || !b || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) {
      var tol = 1e-9 * Math.max(1, Math.abs(+a[i].hi));
      if (Math.abs(a[i].lo - b[i].lo) > tol || Math.abs(a[i].hi - b[i].hi) > tol) return false;
    }
    return true;
  }
  function fromBundle(c, note) {
    var info = c.tic_exclude || {};
    return { t: c.t, y: c.y, source: "bundle", note: note || "", removed_share: info.removed_share };
  }
  function computedTrace(sign, list, want) {
    var v = LCMS.view;
    if (!v || typeof v.tic !== "function") return Promise.resolve(null);
    var src = typeof v.source === "function" ? v.source() : "";
    var key = sign + "|" + src + "|" + JSON.stringify(want);
    if (TICX.cache.has(key)) return TICX.cache.get(key);
    var p = Promise.resolve().then(function () {
      return v.tic({ op: "trace", polarity: sign, entries: list, kind: "tic" });
    }).then(function (r) {
      if (!r || !r.t || !r.t.length) return null;
      return { t: r.t, y: r.y, source: "run", note: "按当前排除列表从数据计算（尚未重新处理）", removed_share: r.removed_share };
    }, function () { TICX.cache.delete(key); return null; });
    TICX.cache.set(key, p);
    return p;
  }
  /** Promise of the TIC of a polarity with the background ions left out ({t, y, source:
   *  "bundle" | "run", note, removed_share}), or null where there is none (see above). */
  function excludedTrace(sign) {
    var b = pageBundle(), list = pageList(), bx = b ? bundleTrace(b, sign) : null;
    if (list === null) return Promise.resolve(bx ? fromBundle(bx) : null);
    return ticCore().then(function (T) {
      if (!T) return bx ? fromBundle(bx) : null;
      var want;
      try { want = T.windows(list, sign); } catch (e) { want = []; }
      if (bx && sameWindows(want, processedWindows(T, b, sign))) return fromBundle(bx);
      var old = bx ? fromBundle(bx, "处理时所用的排除列表（当前列表与之不同，重新处理后更新）") : null;
      if (!want.length) return old;
      return computedTrace(sign, list, want).then(function (r) { return r || old; });
    });
  }
  function pct(v) { return v == null || !isFinite(v) ? "" : (100 * v).toFixed(v > 0 && v < 0.001 ? 3 : 1) + " %"; }
  function ticAttach(plot) {
    if (!plot._tic) {
      plot._tic = { base: { series: plot.spec.series || [], tools: plot.spec.tools || [], subtitle: plot.spec.subtitle || "" },
                    trace: null, gen: 0, applying: false, shown: false };
    }
    var t = plot._tic, gen = ++t.gen;
    var sign = t.base.series.length ? ticPolarity(plot) : null;
    var p = sign == null ? Promise.resolve(null) : excludedTrace(sign);
    return p.then(function (x) {
      if (plot.destroyed || gen !== t.gen) return null;
      t.trace = x;
      ticApply(plot);
      return x;
    }, function () { return null; });
  }
  function ticApply(plot) {
    var t = plot._tic;
    if (!t || plot.destroyed) return;
    var base = t.base, x = t.trace, patch;
    if (!x) {
      if (!t.shown) return;
      t.shown = false;
      patch = { series: base.series, tools: base.tools, subtitle: base.subtitle };
    } else {
      var mode = TICX.mode;
      var all = base.series.map(function (s) { return Object.assign({}, s, { label: "TIC（全部离子）", legendLabel: "全部离子" }); });
      var ex = { label: "TIC（已排除背景离子）", legendLabel: "已排除背景离子", x: x.t, y: x.y, color: TIC_EXCLUDED_COLOR, width: 1.25 };
      var tools = TIC_MODES.map(function (m) {
        return { id: m.id, label: m.label, title: m.title, help: m.help, pressed: mode === m.mode, onClick: function () { setTicMode(m.mode); } };
      });
      var info = "已排除背景离子" + (x.removed_share != null && isFinite(x.removed_share) ? "（去除 " + pct(x.removed_share) + " 的离子流）" : "");
      patch = {
        series: mode === "all" ? all : mode === "excluded" ? [ex] : all.concat([ex]),
        tools: (base.tools || []).concat(tools),
        subtitle: [base.subtitle, info, x.note].filter(Boolean).join(" · "),
      };
      t.shown = true;
    }
    t.applying = true;
    try { plot.update(patch, { keepZoom: true }); } finally { t.applying = false; }
  }
  /** Which TIC every TIC plot with the switch shows: "all" | "excluded" | "both". */
  function setTicMode(mode) {
    if (["all", "excluded", "both"].indexOf(mode) < 0) return false;
    TICX.mode = mode;
    allPlots.forEach(function (p) { if (!p.destroyed && p._tic && p._tic.trace) ticApply(p); });
    return true;
  }
  /** Look the excluded traces up again (the list, the run or the result changed). */
  function ticRefresh() {
    clearTimeout(TICX.timer);
    TICX.cache.clear();
    var ps = [];
    allPlots.forEach(function (p) { if (!p.destroyed && p._tic) ps.push(ticAttach(p)); });
    return Promise.all(ps);
  }
  if (LCMS.bus && LCMS.bus.on) {
    ["tic:exclude-changed", "run:opened", "process:done", "results:cleared", "run:closed"].forEach(function (name) {
      LCMS.bus.on(name, function () {
        // after the other listeners of the event (the store takes the new result first)
        clearTimeout(TICX.timer);
        TICX.cache.clear();
        TICX.timer = setTimeout(ticRefresh, 0);
      });
    });
  }

  // the y-axis name of a UV trace: 吸光度 only where its unit is an absorbance unit (AU, mAU,
  // µAU, absorbance unit); a trace in counts or of no stated unit is a 信号 (signal)
  var ABSORBANCE_UNIT = /(^|[^a-z])(m|\u00b5|\u03bc|u)?au($|[^a-z])|absorb/i;
  function uvAxisLabel(unit) {
    return ABSORBANCE_UNIT.test(String(unit || "")) ? "吸光度" : "信号";
  }

  LCMS.ui.plots = {
    create: create,
    uvAxisLabel: uvAxisLabel,
    /** The TIC switch: mode(), setMode(m), refresh(), excludedTrace(polarity), core() (LCMSTic). */
    tic: {
      mode: function () { return TICX.mode; },
      setMode: setTicMode,
      refresh: ticRefresh,
      excludedTrace: function (p) { var s = polSign(p); return s == null ? Promise.resolve(null) : excludedTrace(s); },
      core: ticCore,
      MODES: TIC_MODES,
    },
    THEME_LIGHT: THEME_LIGHT,
    theme: screenTheme,
    resolveColor: resolveColor,
    cssVar: cssVar,
    color: col,
    /** Re-read the theme tokens and redraw every plot (after the page's stylesheet changed). */
    refreshTheme: function () { applyTheme(true); },
    promptText: promptText,
    chargeColor: chargeColor,
    withAlpha: withAlpha,
    stateStyle: stateStyle,
    STATUS: STATUS,
    PALETTE: PALETTE,
    COLORS: COLORS,
    FONT_FAMILY: FONT_FAMILY,
    fmtNum: fmtNum,
    tickLabels: tickLabels,
    axisTitle: axisTitle,
    fitTitle: fitTitle,
    sortedSticks: sortedSticks,
    stickLabelX: stickLabelX,
    layoutMarkers: layoutMarkers,
    envelopeDense: envelopeDense,
    spectrumSeries: spectrumSeries,
    spectrumStyle: spectrumStyle,
    hover: function () { return hover.plot && !hover.plot.destroyed ? { plot: hover.plot, x: hover.x, y: hover.y } : null; },
    all: function () { return Array.from(allPlots); },
  };
})();

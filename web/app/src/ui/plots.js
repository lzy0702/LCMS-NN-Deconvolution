/*
 * lcmsdeconv web: plot wrapper over uPlot (classic script; registers LCMS.ui.plots).
 *
 *   const plot = LCMS.ui.plots.create(container, spec);
 *
 * spec = {
 *   id:        "tic" | "bpc" | "uv" | "eic" | "spectrum" | "deconv" | ...   (plot key: notes, file names)
 *   title, subtitle,                       Chinese text shown above the plot (subtitle is muted); the
 *                                         plot's box is a group named by its title (role, aria-label)
 *   swatch:   colour of a filled square before the title (the series' colour where a number in the
 *             title is its only link to marks elsewhere; also in exported images)
 *   subNote:  muted text after the subtitle, on screen only (not in exported images; setSubNote)
 *   x: {label, unit, digits?, hideTitle?, hideTicks?}   hideTicks: no tick labels on screen (a
 *             plot of a stack with the labels under the lowest one; exported images keep them)
 *   y: {label, unit, min0?: true, relative?, relLabel?, shared?, relGroup?, zoomGroup?}
 *             label/unit name the data (tooltip, CSV). relative: true draws the axis as 0-100 % of
 *             the highest point in view (re-normalised on zoom; the data are not changed): ticks at
 *             multiples of 10, 20, 25, 50 or 100 % (the smallest step that fits, one tick per 26 px
 *             at most), the axis title relLabel or 「相对强度 (%)」, 「100 % = <value>」 (3 significant
 *             digits, fmtRef) at the top right of the plot area, or at its top left where the data
 *             reach under it there; the tooltip adds the per cent. relGroup: "<key>" compares the
 *             relative plots of a key: where a plot's 100 % is below 5 % of the largest among them
 *             its label says 「低信号」 and how small it is. shared: "<key>" gives every plot with
 *             that key one y axis: 0 to 1.16 x the largest highest point in view among them (set
 *             again after each change of a member's x range or data, and when a member goes; a
 *             member with nothing in view takes it too).
 *             "In view" is the data points inside the x range. A plot with data but no point above
 *             zero in view says 「视图内无信号」 in its plot area (not for y.min0 false).
 *             zoomGroup: "<key>": the plots of a key take one y zoom (a drag up or down, or the
 *             y part of a box drag, sets the top of the y axis): the same per cent of each one's
 *             100 % on a relative axis, the same value otherwise; without a key a plot zooms alone.
 *             A switch between a relative and an absolute axis carries the zoom over: the
 *             member with the largest highest point in view keeps its picture.
 *             A drag mostly across zooms x, one mostly up or down zooms y, a box zooms both;
 *             后退缩放 goes back one step (x and y, with the x group and the y zoom group); 重置缩放
 *             and a double-click drop the y zoom too.
 *   height: px (canvas height; default 180)
 *   peakLabels: true labels the m/z of the tallest peaks in view of the first series shown (标峰;
 *             tallest first, none overlapping, decimals from the spacing of the points; in images
 *             too). plot.peakLabels(): the labels drawn [{x, y, text, rect}] (rect: CSS px in the
 *             plot area).
 *   series: [{label, x:[..], y:[..], color?, width?, dash?:[on,off], style?: "line"|"sticks", show?,
 *             legend?: false (not listed in the legend), legendLabel? (shorter text for the legend),
 *             tooltip?: false (not listed in the tooltip), markers?: true (dots on the data points where
 *             they lie 4 px or more apart on screen, see markerIndices; a line series only), real? (1 on
 *             the data points where zeros were put in, spectrumSeries), rawX?, rawY? (the data as given,
 *             for CSV)}]
 *   windows:  [{x0, x1, color?, alpha?, label?, edge?}]            shaded x ranges (under the series);
 *                                                                   edge: lines at both ends and along the top
 *   sticks:   [{x, color?, dash?, width?, label?, from?, to?, labelAt?, keepLabel?}]   vertical marks;
 *                                                                   from/to/labelAt are fractions of the plot
 *                                                                   height from the top. Labels go in two rows
 *                                                                   and are left out where both are taken;
 *                                                                   keepLabel: never left out (a third row,
 *                                                                   else over the others)
 *   envelope: {bars:[{x, y}], color?, label?}                      theoretical bars in data units
 *   markers:  [{x, label?, color?, x0?, x1?, barColor?, priority?}] dashed line at x with a label near the
 *                                                                   bottom; x0..x1 adds a range bar beside it;
 *                                                                   labels that do not fit are left out, the
 *                                                                   highest priority placed first
 *   notes:    [{id, x: number | [a,b], y?, text}]
 *   picks:    [{x, y, label?, color?}]                             peaks picked by hand (手工计算): a small
 *                                                                   triangle over (x, y), the label above it
 *   targets:  [{x, label?, color?}]                                 m/z worked out by hand (质量核对): a dashed
 *                                                                   line over the whole height, the label at
 *                                                                   the top (three rows, in order)
 *   legendExtra: [{label, color, dash?, kind?: "line"|"bar"|"area"|"stick"|"text"}]   ("text": no mark)
 *   syncKey:  cursor and zoom group (plots with the same key share the cursor and the x zoom); a
 *             plot joins its group when it is made and leaves it when destroyed; update({syncKey})
 *             moves it to the other group (and makes the plot again)
 *   groupReset: true (with syncKey): 重置缩放 and a double-click take the whole group to the union
 *             of the full x ranges of its members that have groupReset and data
 *   home:     [a,b] initial x range and the first target of 重置缩放
 *   tools:    [{id?, label, title?, ariaLabel?, onClick(plot, button), pressed?, help?}]   extra toolbar
 *             buttons (left of the standard ones; id: data-tool; help: the help id of a "?" after a run
 *             of such tools). When the toolbar is made again, a button that had the focus keeps it
 *             (same data-tool).
 *   onClick(x, y, event, plot)            single click on the plot area (runs after a short wait, and not
 *                                         at all for a double-click, which resets the zoom)
 *   onRangeSelect(x0, x1, event, plot, box)  Shift + drag (zoom is plain drag); a plain drag too while
 *                                         plot.setRangeMode(true) (the viewer's 扣背景 picks a time range;
 *                                         手工计算 picks peaks), where Ctrl (⌘) + drag zooms. box: {y0, y1}
 *                                         the y range of a box drag (null for a drag across, which spans
 *                                         the whole height); event.altKey: Alt was held
 *   onNote({plot, x, y?, text}, plot)     a note was placed with 添加标注; return a Promise or nothing.
 *                                         Without it the note is kept on the plot only.
 *   onHover(x, y, plot)                   cursor moved inside the plot area (no tooltip where the
 *                                         nearest data point lies outside the view)
 *   fileBase: "run_species_plot"          base of exported file names
 *   emptyText: "无数据"
 *   detail:   {fetch(lo, hi, maxPoints) -> Promise<{mz, y, gaps?, complete, points} | null>,
 *              full: [[a, b], ...], bounds: [lo, hi], onUnavailable(reason, error?)}
 *             more points for the first series where the view is zoomed in. `full`: the x ranges
 *             where the series holds every point of its data (elsewhere it may be cut down). 220 ms
 *             after the x range last changed (or the plot got wider), unless the view shows the whole
 *             series or lies inside a range of `full`, the parts of the view not known to hold every
 *             point (outside `full`, outside a complete answer, outside a cut-down answer asked for a
 *             view at most 2.5 times as wide) are looked at: where 16 px or more on screen hold no
 *             data point (a step listed in `gaps` included: on a cut-down stretch it may still have
 *             points left out), or a stretch of 16 px is drawn from fewer than 2 data points per
 *             pixel (over the width its points take), fetch(lo, hi, maxPoints) is asked
 *             for the view and half its width either side (within `bounds`, widened to the series'
 *             own points); its answer replaces the series' points between lo and hi (`gaps`: the
 *             answer's steps k -> k+1 that no scan measured, drawn at zero); a cut-down answer keeps
 *             the series' own points inside the ranges of `full`. An answer to an older view is
 *             dropped; E_STALE is ignored; null (no source) or E_MISMATCH calls onUnavailable once
 *             ('none' | 'E_MISMATCH') and nothing more is asked until the series change. Zooming
 *             out to the whole series, or new series, bring the series as given back, and so does
 *             a view inside a range of `full` where a cut-down answer was drawn; each settled view
 *             drops an answer still awaited for an earlier one.
 * }
 *
 * The returned plot object: {spec, el, u, update(patch), setSeries(series), setOverlays(o), setNotes(notes),
 *   setXRange(a, b, {group, history}), resetZoom(), zoomY(top, {history, lo}), yZoom(), zoomBack(),
 *   canZoomBack(), zoomState(), adoptZoom(state, ref), peakLabels(), setRangeMode(on), getXRange(), getYRange(), fullXRange(), setHeight(h),
 *   startNote(), promptNote(x, y), visibleSeries(), markerIndices(seriesIdx), detailState(),
 *   setTitle(title, subtitle), setSubNote(text), yRef(), visibleMax(), table, destroy()}. yRef(): the
 *   value 100 % stands for on a relative axis (null otherwise or without a point above zero in
 *   view); visibleMax(): the highest point in view (null where none is above zero). visibleSeries() gives the first
 *   series with the fetched points while they are shown (rawX/rawY: base and fetched points, never
 *   the zeros put in); markerIndices(i) the table indices in view that get dots (null: none): the
 *   data points (not the zeros put in) where the series holds every point (with spec.detail: inside
 *   `full` or a complete answer), on each run of neighbouring points whose steps on screen are
 *   mostly 4 px or more, and lone points 4 px or more from the next; detailState() {layer: {lo,
 *   hi, complete, points} | null, pending, unavailable}.
 * Export (SVG, PNG, CSV) lives in plotexport.js and reads the plot object only.
 *
 * Module functions besides create: groupOf(plot), groupMembers(key); menuButton(label, title,
 * items, attrs, opts) -> a button opening a menu of items [{label, title, kind, run}] (as 保存图片:
 * Enter, Space or the down arrow open it on its first item, the up arrow on its last; the arrows,
 * Home and End move; Escape closes it and gives the focus back to the button; Tab or a click
 * elsewhere closes it); attrs: attributes of the button; opts.menuLabel: the menu's name for
 * screen readers. The menu is put in the button's parent, under the button.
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
    "--bad": "#cf222e", "--ok": "#1a7f37", "--warn-bg": "#fff8c5", "--warn-text": "#6b4a00",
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
    warn: ref("--warn-text"), ok: ref("--ok"), bad: ref("--bad"), pick: ref("--plot-window"), target: ref("--plot-cat-7"),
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
  // The value 100 % stands for on a relative axis: 3 significant digits with an exponent, one form
  // for every size (7.52e3, 1.05e5, 3.90e1), so that the panels of a stack compare at a glance.
  function fmtRef(v) {
    if (v == null || !isFinite(v)) return "—";
    return v.toExponential(2).replace("e+", "e");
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
    // the subtitle wraps between its parts (" · "), not inside a word ("负离/子")
    ".lp-title .lp-sub{color:" + cssVar("--plot-ink-2") + ";font-size:12px;margin-left:8px;word-break:keep-all;overflow-wrap:anywhere}",
    ".lp-title .lp-tsw{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:5px;vertical-align:-1px}",
    ".lp-title .lp-subnote:before{content:' · '}",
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
  function lbound(arr, x) {   // first index with arr[index] >= x
    var lo = 0, hi = arr.length;
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }
  function ubound(arr, x) {   // first index with arr[index] > x
    var lo = 0, hi = arr.length;
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] <= x) lo = m + 1; else hi = m; }
    return lo;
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
  // would be bridged. With `gaps` (the steps k -> k+1 that no scan measured, as the engine lists
  // them) the trace is brought down to zero exactly there, one local step beyond each end (at most
  // 0.45 of the gap); without, where the step to the next point is far above the typical step.
  // Returns {x, y, real} (real: 1 on the data points, 0 on the zeros put in).
  function profileWithGaps(mz, y, gaps) {
    var n = mz ? mz.length : 0;
    var ox = [], oy = [], real = [];
    var k;
    function put(x, v, r) { ox.push(x); oy.push(v); real.push(r); }
    if (gaps) {
      var isGap = new Uint8Array(Math.max(0, n - 1));
      for (k = 0; k < gaps.length; k++) if (gaps[k] >= 0 && gaps[k] < n - 1) isGap[gaps[k]] = 1;
      var steps = [];
      var stride0 = Math.max(1, Math.floor(n / 2000));
      for (k = 0; k + 1 < n; k += stride0) if (!isGap[k] && mz[k + 1] > mz[k]) steps.push(mz[k + 1] - mz[k]);
      steps.sort(function (a, b) { return a - b; });
      var typical = steps.length ? steps[Math.floor(steps.length / 2)] : 0;
      for (k = 0; k < n; k++) {
        put(mz[k], y[k], 1);
        if (k + 1 < n && isGap[k]) {
          var w = mz[k + 1] - mz[k];
          var sl = k > 0 && !isGap[k - 1] ? mz[k] - mz[k - 1] : typical;
          var sr = k + 2 < n && !isGap[k + 1] ? mz[k + 2] - mz[k + 1] : typical;
          if (!(sl > 0) || sl > 0.45 * w) sl = 0.45 * w;
          if (!(sr > 0) || sr > 0.45 * w) sr = 0.45 * w;
          if (y[k] !== 0) put(mz[k] + sl, 0, 0);
          if (y[k + 1] !== 0) put(mz[k + 1] - sr, 0, 0);
        }
      }
      return { x: ox, y: oy, real: Uint8Array.from(real) };
    }
    if (n < 4) return { x: toArr(mz), y: toArr(y), real: null };
    var rel = [];
    var stride = Math.max(1, Math.floor(n / 2000));
    for (var i = 1; i < n; i += stride) if (mz[i] > mz[i - 1]) rel.push((mz[i] - mz[i - 1]) / mz[i]);
    rel.sort(function (a, b) { return a - b; });
    var r = rel.length ? rel[Math.floor(rel.length / 2)] : 0;
    if (!(r > 0)) return { x: toArr(mz), y: toArr(y), real: null };
    for (k = 0; k < n; k++) {
      put(mz[k], y[k], 1);
      if (k + 1 < n && (mz[k + 1] - mz[k]) / mz[k] > 4 * r) {
        if (y[k] !== 0) put(mz[k] * (1 + r), 0, 0);
        if (y[k + 1] !== 0) put(mz[k + 1] * (1 - r), 0, 0);
      }
    }
    return { x: ox, y: oy, real: ox.length === n ? null : Uint8Array.from(real) };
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
  // A spectrum series ready for create(): style chosen, gaps of profile data closed at zero
  // (extra.gaps: the engine's list, else found from the steps), dots on its points when they are
  // sparse. extra.gaps and extra.full are read here (full belongs to spec.detail); the rest of
  // extra is copied onto the series. src keeps the data as given for the detail layer.
  function spectrumSeries(label, mz, y, scanKind, extra) {
    extra = extra || {};
    var style = spectrumStyle(mz, y, scanKind);
    var gaps = extra.gaps ? toArr(extra.gaps) : null;
    var d = style === "line" ? profileWithGaps(mz, y, gaps) : { x: toArr(mz), y: toArr(y), real: null };
    var ser = { label: label, x: d.x, y: d.y, color: COLORS.trace, width: 1, style: style,
                src: { x: toArr(mz), y: toArr(y), gaps: gaps }, real: d.real };
    if (style === "line") ser.markers = true;
    if (d.x.length !== mz.length) { ser.rawX = toArr(mz); ser.rawY = toArr(y); } // the data as given, for CSV
    var rest = Object.assign({}, extra);
    delete rest.gaps;
    delete rest.full;
    return Object.assign(ser, rest);
  }

  // ---------------------------------------------------------------- menu button
  // A button that opens a menu of actions (保存图片 ▾ of every plot, and the pages' own menus).
  // opts.align "end": the menu keeps its stylesheet place (right edge of a positioned parent);
  // otherwise it is placed under the button, right-aligned with it where there is room.
  function menuButton(label, title, items, attrs, opts) {
    ensureCss();
    opts = opts || {};
    var btn = el("button", "lp-btn", label);
    btn.type = "button";
    if (title) btn.title = title;
    Object.keys(attrs || {}).forEach(function (k) { if (attrs[k] != null) btn.setAttribute(k, attrs[k]); });
    btn.setAttribute("aria-haspopup", "menu");
    btn.setAttribute("aria-expanded", "false");
    var menu = null;
    function onDocClick(e) {
      if (!menu) return;
      if (menu.contains(e.target) || btn.contains(e.target)) return;   // the items and the button act themselves
      close(false);
    }
    function close(refocus) {
      if (menu && menu.parentNode) menu.parentNode.removeChild(menu);
      menu = null;
      document.removeEventListener("click", onDocClick, true);
      btn.setAttribute("aria-expanded", "false");
      if (refocus === true && btn.isConnected) btn.focus();
    }
    function menuItems() { return menu ? Array.prototype.slice.call(menu.querySelectorAll('[role="menuitem"]')) : []; }
    function focusItem(i) {
      var list = menuItems();
      if (!list.length) return;
      list[(i % list.length + list.length) % list.length].focus();
    }
    function onMenuKey(e) {
      var list = menuItems(), at = list.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); focusItem(at + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); focusItem(at < 0 ? -1 : at - 1); }
      else if (e.key === "Home") { e.preventDefault(); focusItem(0); }
      else if (e.key === "End") { e.preventDefault(); focusItem(-1); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
      else if (e.key === "Tab") close(false);
    }
    function open(first) {
      var host = btn.parentNode;
      if (!host) return;
      menu = el("div", "lp-menu");
      menu.setAttribute("role", "menu");
      menu.setAttribute("aria-label", opts.menuLabel || String(label).replace(/\s*▾\s*$/, ""));
      (items || []).forEach(function (it) {
        var b = el("button", "lp-btn", it.label);
        b.type = "button";
        if (it.title) b.title = it.title;
        b.setAttribute("role", "menuitem");
        b.setAttribute("tabindex", "-1");
        if (it.kind) b.setAttribute("data-export", it.kind);
        b.addEventListener("click", function (ev) {
          ev.stopPropagation();
          close(true);
          if (it.run) it.run(ev);
        });
        menu.appendChild(b);
      });
      menu.addEventListener("keydown", onMenuKey);
      if (getComputedStyle(host).position === "static") host.style.position = "relative";
      host.appendChild(menu);
      if (opts.align !== "end") {
        menu.style.top = (btn.offsetTop + btn.offsetHeight) + "px";
        menu.style.right = "auto";
        var w = menu.offsetWidth, left = btn.offsetLeft + btn.offsetWidth - w;
        if (btn.getBoundingClientRect().right - w < 0) left = btn.offsetLeft;
        menu.style.left = left + "px";
      }
      btn.setAttribute("aria-expanded", "true");
      focusItem(first || 0);
      // added while the opening click is at the button, past the document's capture phase
      document.addEventListener("click", onDocClick, true);
    }
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (menu) { close(true); return; }
      open(0);
    });
    btn.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      if (!menu) open(e.key === "ArrowUp" ? -1 : 0);
      else focusItem(e.key === "ArrowUp" ? -1 : 0);
    });
    btn.closeMenu = function (refocus) { if (menu) close(refocus === true); };
    return btn;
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
  function groupMembers(key) {
    return key ? Array.from(groups.get(key) || []).filter(function (p) { return !p.destroyed; }) : [];
  }

  // ---------------------------------------------------------------- y zoom and zoom history
  // A y zoom (plot._yZoom) holds the top of the y axis: {rel: f} on a relative axis (f of the
  // plot's 100 %, so that every relative plot of the group shows the same per cent), else
  // {abs: v} (the same intensity on each). Plots with the same spec.y.zoomGroup take one y zoom
  // together; a plot without one zooms alone. A plot made in a zoomed group takes its zoom.
  function zoomGroupOf(plot) {
    var key = plot.spec.y && plot.spec.y.zoomGroup;
    if (!key) return [plot];
    var out = Array.from(allPlots).filter(function (p) { return !p.destroyed && p.spec.y && p.spec.y.zoomGroup === key; });
    return out.indexOf(plot) < 0 ? out.concat([plot]) : out;
  }
  function zoomTop(p) {
    var z = p._yZoom;
    if (!z) return null;
    if (z.rel != null) return p._yVis > 0 ? z.rel * p._yVis : null;
    return z.abs > 0 ? z.abs : null;
  }
  // a y zoom made on one kind of axis taken to another (relative <-> absolute): ref, the highest
  // point in view whose picture stays (the largest of a zoom group, so that the others follow the
  // new axis's rule: the same per cent, or the same intensity); null without a ref
  function convertZoom(yz, fromRel, toRel, ref) {
    if (!yz) return null;
    var out;
    if (!!fromRel === !!toRel) out = yz.rel != null ? { rel: yz.rel } : { abs: yz.abs };
    else if (!(ref > 0)) return null;
    else if (toRel) out = yz.abs != null ? { rel: yz.abs / ref } : { rel: yz.rel };
    else out = yz.rel != null ? { abs: yz.rel * ref } : { abs: yz.abs };
    if (yz.lo != null) out.lo = yz.lo;
    return out;
  }
  function groupRef(plot) {
    var ref = 0;
    zoomGroupOf(plot).forEach(function (p) { if (p._yVis > ref) ref = p._yVis; });
    return ref > 0 ? ref : null;
  }
  function convertHistory(hist, fromRel, toRel, ref) {
    return (hist || []).map(function (h) { return { x: h.x.slice(), yz: convertZoom(h.yz, fromRel, toRel, ref) }; });
  }
  // the y scale again from the zoom (or the data, without one) at the same x range
  function applyYZoom(p) {
    if (!p.u || p.destroyed) return;
    var r = p.getXRange();
    if (r) p.u.setScale("x", { min: r[0], max: r[1] });
  }
  // the plots one zoom step moves: its x group and its y zoom group
  function zoomScope(plot) {
    var out = groupOf(plot).slice();
    zoomGroupOf(plot).forEach(function (p) { if (out.indexOf(p) < 0) out.push(p); });
    return out;
  }
  var HISTORY_MAX = 50;
  function pushZoomHistory(plots) {
    plots.forEach(function (p) {
      if (!p.u || p.destroyed) return;
      var x = p.getXRange();
      if (!x) return;
      p._zoomHist.push({ x: x.slice(), yz: p._yZoom ? Object.assign({}, p._yZoom) : null });
      if (p._zoomHist.length > HISTORY_MAX) p._zoomHist.shift();
      if (p._refreshBack) p._refreshBack();
    });
  }

  // ---------------------------------------------------------------- peak labels (标峰)
  // The m/z of the tallest peaks in view above them (spec.peakLabels): tallest first, none over
  // another, over the 「100 % =」 label or crossed by another peak (so a cluster of isotope peaks
  // has one label until zoomed apart), at most one per 70 px of width (3 to 12), on peaks of
  // 5 % of the axis top or more (a line: also 3 x its median in view, above a noise floor). A line's apex is the top of the parabola through its highest
  // point and the two beside it; its decimals follow the spacing of the points drawn (one more
  // than the spacing's first digit, x.digits at most); a stick is its own m/z with x.digits.
  var PEAK_LABEL = { size: 10, gap: 3, minFrac: 0.05, floor: 3, perPx: 70, min: 3, max: 12 };
  // the median of ys[i0..i1] (every k-th point past 4000)
  function medianOf(ys, i0, i1) {
    var k = Math.max(1, Math.ceil((i1 - i0 + 1) / 4000)), v = [];
    for (var i = i0; i <= i1; i += k) if (ys[i] != null && isFinite(ys[i])) v.push(ys[i]);
    if (!v.length) return 0;
    v.sort(function (a, b) { return a - b; });
    return v[v.length >> 1];
  }
  function peakApex(xs, ys, i) {
    var a = i - 1, c = i + 1;
    if (a < 0 || c >= xs.length || ys[a] == null || ys[c] == null) return xs[i];
    // y = A u^2 + B u + ys[i] through the three points, u = x - xs[i]
    var u1 = xs[a] - xs[i], u3 = xs[c] - xs[i], d1 = ys[a] - ys[i], d3 = ys[c] - ys[i];
    var den = u1 * u3 * (u1 - u3);
    if (!den) return xs[i];
    var A = (d1 * u3 - d3 * u1) / den, B = (u1 * u1 * d3 - u3 * u3 * d1) / den;
    if (!(A < 0)) return xs[i];
    var v = -B / (2 * A);
    return v >= u1 && v <= u3 ? xs[i] + v : xs[i];
  }
  function peakDigits(xs, i, sticks, digits) {
    if (sticks) return digits;
    var a = Math.max(0, i - 1), c = Math.min(xs.length - 1, i + 1);
    var step = c > a ? (xs[c] - xs[a]) / (c - a) : 0;
    if (!(step > 0)) return digits;
    // (a spacing of 0.0099999… from summed steps counts as 0.01)
    return Math.max(1, Math.min(digits, Math.ceil(-Math.log10(step) - 1e-6) + 1));
  }
  // a label of width w and height h over the point (px, py): centred, inside the box
  function peakLabelRect(px, py, w, h, box, gap) {
    var x = Math.min(Math.max(px - w / 2, box.left + 2 * gap / PEAK_LABEL.gap), box.left + box.width - 2 * gap / PEAK_LABEL.gap - w);
    return { x: x, y: Math.max(py - gap - h, box.top + 2 * gap / PEAK_LABEL.gap), w: w, h: h };
  }
  // another point drawn up into the label (a taller isotope peak next to this one at a wide view)
  function lineThrough(xs, ys, i, rect, o, axisTop) {
    var bottom = rect.y + rect.h, j;
    for (j = i - 1; j >= 0 && o.xPos(xs[j]) >= rect.x - 1; j--) if (ys[j] != null && o.yPos(Math.min(ys[j], axisTop)) < bottom) return true;
    for (j = i + 1; j < xs.length && o.xPos(xs[j]) <= rect.x + rect.w + 1; j++) if (ys[j] != null && o.yPos(Math.min(ys[j], axisTop)) < bottom) return true;
    return false;
  }
  function rectsMeet(a, b, pad) {
    return a.x < b.x + b.w + pad && b.x < a.x + a.w + pad && a.y < b.y + b.h + pad && b.y < a.y + a.h + pad;
  }
  /** The labels of 标峰 for the points i0..i1 of one series: [{x, y, text, rect}], tallest first.
   *  o: {xPos, yPos (data -> drawing units), textW(text), box {left, top, width, height}, top (the
   *  y axis's top, data), sticks, digits, avoid: [rect], scale (drawing units per CSS px)}. */
  function layoutPeakLabels(xs, ys, i0, i1, o) {
    var s = o.scale || 1, out = [], maxIn = 0, i, k;
    for (i = i0; i <= i1; i++) if (ys[i] != null && ys[i] > maxIn) maxIn = ys[i];
    if (!(maxIn > 0)) return out;
    var axisTop = o.top > 0 ? o.top : maxIn;
    var lim = PEAK_LABEL.minFrac * Math.min(maxIn, axisTop), cand = [];
    // a line with a noise floor (continuum data): 3 x the median in view, so the floor's own
    // wiggles go unlabelled (zero-filled profiles keep 5 %)
    if (!o.sticks) lim = Math.max(lim, PEAK_LABEL.floor * medianOf(ys, i0, i1));
    for (k = i0; k <= i1; k++) {
      var y = ys[k];
      if (y == null || !(y >= lim)) continue;
      if (!o.sticks) {   // a local maximum (the first point of a flat top)
        var yl = k > 0 ? ys[k - 1] : null, yr = k + 1 < ys.length ? ys[k + 1] : null;
        if ((yl != null && yl >= y) || (yr != null && yr > y)) continue;
      }
      cand.push(k);
    }
    cand.sort(function (a, b) { return ys[b] - ys[a] || a - b; });
    var max = Math.max(PEAK_LABEL.min, Math.min(PEAK_LABEL.max, Math.floor(o.box.width / s / PEAK_LABEL.perPx)));
    var taken = (o.avoid || []).slice(), h = PEAK_LABEL.size * s;
    for (var j = 0; j < cand.length && out.length < max; j++) {
      i = cand[j];
      var x = o.sticks ? xs[i] : peakApex(xs, ys, i);
      var px = o.xPos(x);
      if (!(px >= o.box.left && px <= o.box.left + o.box.width)) continue;
      var text = x.toFixed(peakDigits(xs, i, o.sticks, o.digits));
      var rect = peakLabelRect(px, o.yPos(Math.min(ys[i], axisTop)), o.textW(text), h, o.box, PEAK_LABEL.gap * s);
      if (taken.some(function (t) { return rectsMeet(rect, t, 3 * s); })) continue;
      // a peak cut by a y zoom has its label at the top, over its own line
      if (ys[i] < axisTop && lineThrough(xs, ys, i, rect, o, axisTop)) continue;
      taken.push(rect);
      out.push({ x: x, y: ys[i], text: text, rect: rect });
    }
    return out;
  }

  // One y axis for the plots of a spec.y.shared key: 0 to SHARED_HEAD x the largest highest point
  // in view among them. Each plot's y range function records its highest point in view (_yVis)
  // and forgets the top it was given (_ySharedTop); after a change of scale, and when a member
  // goes (destroyed, or another key), the pass (one per key, in a microtask, before the next
  // paint) sets every member whose top differs, those with nothing in view included. An explicit
  // y scale does not run the range function, so the next pass finds every top in place and stops.
  var SHARED_HEAD = 1.16;
  var sharedDue = {};
  function scheduleShared(key) {
    if (!key || sharedDue[key]) return;
    sharedDue[key] = true;
    Promise.resolve().then(function () { sharedDue[key] = false; sharedPass(key); });
  }
  function sharedPass(key) {
    var members = [], max = 0;
    allPlots.forEach(function (p) {
      // a plot made a moment ago whose first y range is still to come is left to that range (an
      // explicit top set before it would keep its highest point in view unknown)
      if (p.destroyed || !p.u || !p._yRanged || !p.spec.y || p.spec.y.shared !== key) return;
      if (p._yZoom) return;   // a y zoom keeps its own top (given to the whole group)
      members.push(p);
      if (p._yVis > max) max = p._yVis;
    });
    if (!(max > 0)) return;
    var top = SHARED_HEAD * max;
    members.forEach(function (p) {
      if (p._ySharedTop === top) return;
      p._ySharedTop = top;
      p.u.setScale("y", { min: 0, max: top });
    });
  }
  // The relative plots of a spec.y.relGroup key: the largest 100 % among them (relMax), read when a
  // member draws its 「100 % = …」; after a change of a member's scale, or when one goes, the pass
  // redraws the members that drew with another largest value.
  var LOW_SIGNAL = 0.05;
  var relDue = {};
  function relMax(key) {
    var max = 0;
    allPlots.forEach(function (p) {
      if (!p.destroyed && p.u && p.spec.y && p.spec.y.relative && p.spec.y.relGroup === key && p._yVis > max) max = p._yVis;
    });
    return max > 0 ? max : null;
  }
  function scheduleRel(key) {
    if (!key || relDue[key]) return;
    relDue[key] = true;
    Promise.resolve().then(function () {
      relDue[key] = false;
      var max = relMax(key);
      allPlots.forEach(function (p) {
        if (p.destroyed || !p.u || !p.spec.y || p.spec.y.relGroup !== key || p._relDrawn === max) return;
        p.u.redraw(false);
      });
    });
  }

  // A relative y axis: ticks at multiples of ref x step % up to the scale's top (100 % at most),
  // the smallest step of RELATIVE_STEPS whose ticks over that span are 26 px apart or more (a
  // y zoom to a few per cent gets steps below 10 %).
  var RELATIVE_STEPS = [0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100];
  function relativeSplits(ref, top, heightPx) {
    if (!(ref > 0)) return [0];
    var room = Math.max(2, Math.floor(heightPx / 26));
    var lim = Math.min(100, top != null && isFinite(top) ? top / ref * 100 : 100), out = [];
    var step = 100;
    for (var i = 0; i < RELATIVE_STEPS.length; i++) {
      if (lim / RELATIVE_STEPS[i] + 1 <= room) { step = RELATIVE_STEPS[i]; break; }
    }
    for (var k = 0; k * step <= lim + 1e-9; k++) out.push(ref * (k * step) / 100);
    return out.length ? out : [0];
  }
  function relativeLabels(splits, ref) {
    var step = splits.length > 1 && ref > 0 ? (splits[1] - splits[0]) / ref * 100 : 100;
    var dec = 0;
    while (dec < 3 && Math.abs(step * Math.pow(10, dec) - Math.round(step * Math.pow(10, dec))) > 1e-6) dec++;
    return splits.map(function (v) { return ref > 0 ? (v / ref * 100).toFixed(dec) : "0"; });
  }
  // The y-axis title of a spec as drawn: the relative axis's own, else the data's (label (unit)),
  // shortened to fit avail pixels (fitTitle).
  function yAxisTitle(spec, avail) {
    var y = spec.y || {};
    if (y.relative) return fitTitle(y.relLabel ? { label: y.relLabel, unit: "" } : { label: "相对强度", unit: "%" }, avail);
    return fitTitle(y, avail);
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
      localNotes: [], _hidden: {}, _baseTable: [[]], _realCache: {}, _yVis: null, _ySharedTop: null,
      _yZoom: null, _zoomHist: [],
      _detail: { gen: 0, timer: 0, layer: null, series: null, pending: false, unavailable: null },
    };
    // made in a y zoom group that is zoomed: the same zoom (its top)
    if (spec.y.zoomGroup) {
      var zm = Array.from(allPlots).filter(function (p) { return !p.destroyed && p._yZoom && p.spec.y && p.spec.y.zoomGroup === spec.y.zoomGroup; })[0];
      if (zm) plot._yZoom = zm._yZoom.rel != null ? { rel: zm._yZoom.rel } : { abs: zm._yZoom.abs };
    }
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
      if (spec.swatch) {
        var sw = el("span", "lp-tsw");
        sw.style.background = spec.swatch;
        sw.setAttribute("aria-hidden", "true");
        titleT.insertBefore(sw, titleT.firstChild);
      }
      // the plot is a group named by its title (screen readers announce it on entering)
      root.setAttribute("role", "group");
      if (spec.title) root.setAttribute("aria-label", spec.title); else root.removeAttribute("aria-label");
      titleS.textContent = spec.subtitle || "";
      if (spec.subNote) titleS.appendChild(el("span", "lp-subnote", spec.subNote));
      titleS.style.display = spec.subtitle || spec.subNote ? "" : "none";
    }

    // -------- toolbar
    function button(label, title, onClick) {
      var b = el("button", "lp-btn", label);
      b.type = "button";
      if (title) b.title = title;
      b.addEventListener("click", function (ev) { ev.stopPropagation(); onClick(b, ev); });
      return b;
    }
    // 保存图片 ▾ opens a menu (menuButton): Enter, Space or the down arrow open it with the focus
    // on its first item; the arrows, Home and End move between the items; Escape closes it and
    // gives the focus back to the button; Tab closes it and moves on.
    var saveBtn = null;
    function closeMenu() { if (saveBtn) saveBtn.closeMenu(false); }
    function exporter(kind) {
      var ex = LCMS.ui.plotexport;
      if (!ex) { console.warn("plotexport 未加载 (plotexport.js not loaded)"); return; }
      return ex.save(plot, kind).catch(function () { /* reported by plotexport */ });
    }
    function renderTools() {
      closeMenu();
      // a button of this toolbar with the focus keeps it when the toolbar is made again
      var act = document.activeElement, focusTool = act && tools.contains(act) ? act.getAttribute("data-tool") : null;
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
        if (t.ariaLabel) b.setAttribute("aria-label", t.ariaLabel);
        tools.appendChild(b);
        if (t.help) { runHelp = t.help; run.push(b); }
      });
      endRun();
      var save = menuButton("保存图片 ▾", "保存为 SVG 或 PNG 图片（按当前缩放）。导出的图片始终为白底浅色样式，便于插入报告", [
        { label: "SVG 矢量图", title: "可缩放的矢量图，适合报告", kind: "svg", run: function () { exporter("svg"); } },
        { label: "PNG 图片（2 倍分辨率）", title: "位图，2 倍屏幕分辨率", kind: "png", run: function () { exporter("png"); } },
      ], { "data-tool": "save-image" }, { menuLabel: "保存图片的格式", align: "end" });
      saveBtn = save;
      var csv = button("导出数据", "导出图中各曲线的数据（CSV，按当前缩放）", function () { exporter("csv"); });
      csv.setAttribute("data-tool", "export-csv");
      var note = button("添加标注", "单击放置标注，拖动标注一个范围；Esc 取消", function () { plot.startNote(); });
      note.setAttribute("data-tool", "add-note");
      var back = button("后退缩放", "回到上一步的缩放（横轴与纵轴；联动的图一起后退）", function () { plot.zoomBack(); });
      back.setAttribute("data-tool", "zoom-back");
      plot._refreshBack = function () { back.disabled = !plot._zoomHist.length; };
      plot._refreshBack();
      var reset = button("重置缩放", "恢复缩放：横轴与纵轴都回到全图（也可双击图）", function () { plot.resetZoom(); });
      reset.setAttribute("data-tool", "reset-zoom");
      tools.appendChild(save);
      tools.appendChild(csv);
      tools.appendChild(note);
      tools.appendChild(back);
      tools.appendChild(reset);
      var common = helpBtn("plot:common", "图的操作", { small: true, target: root });
      if (common) keepWith(reset, common);
      if (focusTool) {
        var again = tools.querySelector('[data-tool="' + focusTool + '"]');
        if (again) again.focus();
      }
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
        if (w.edge) {   // a bracket: both ends and the top, so that overlapping windows stay apart
          var r = pxr(), xa = Math.round(a) + 0.5, xc = Math.round(c) - 0.5;
          ctx.strokeStyle = col(w.color || COLORS.window);
          ctx.setLineDash([]);
          ctx.lineWidth = 1 * r;
          ctx.beginPath();
          ctx.moveTo(xa, b.top + b.height);
          ctx.lineTo(xa, b.top + 1 * r);
          ctx.lineTo(Math.max(xa, xc), b.top + 1 * r);
          ctx.lineTo(Math.max(xa, xc), b.top + b.height);
          ctx.stroke();
          ctx.lineWidth = 3 * r;
          ctx.beginPath();
          ctx.moveTo(xa, b.top + 1.5 * r);
          ctx.lineTo(Math.max(xa, xc), b.top + 1.5 * r);
          ctx.stroke();
        }
      });
      notesAll().forEach(function (n) {
        if (!Array.isArray(n.x)) return;
        var a = u.valToPos(Math.min(n.x[0], n.x[1]), "x", true), c = u.valToPos(Math.max(n.x[0], n.x[1]), "x", true);
        ctx.fillStyle = col(COLORS.noteFill);
        ctx.fillRect(a, b.top, Math.max(1, c - a), b.height);
      });
      ctx.restore();
    }
    // True when a shown series has a data point between the canvas x positions x0 and x1 drawn
    // above the canvas y position yPx (nearer the top).
    function dataAbove(u, x0, x1, yPx) {
      var xs = u.data[0], b = u.bbox, r = pxr();
      if (!xs || !xs.length) return false;
      var a = u.posToVal((x0 - b.left) / r, "x"), c = u.posToVal((x1 - b.left) / r, "x"), lim = u.posToVal((yPx - b.top) / r, "y");
      for (var si = 1; si < u.data.length; si++) {
        if (!u.series[si] || !u.series[si].show) continue;
        var ys = u.data[si];
        for (var i = lbound(xs, a), e = ubound(xs, c); i < e; i++) if (ys[i] != null && ys[i] >= lim) return true;
      }
      return false;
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
      var labelRows = [-1e9, -1e9, -1e9];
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
          // a label that must show: a third row, else the row that ends furthest left
          if (row < 0 && s.keepLabel) {
            row = labelRows[2] + 4 * r < lx ? 2 : labelRows.indexOf(Math.min.apply(null, labelRows));
          }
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
      // targets (质量核对): dashed lines over the whole height, labels in three rows at the top
      (spec.targets || []).forEach(function (t, k) {
        var x = Math.round(u.valToPos(t.x, "x", true)) + 0.5;
        if (!(x >= b.left - 1 && x <= b.left + b.width + 1)) return;
        ctx.strokeStyle = col(t.color || COLORS.target);
        ctx.lineWidth = 1.25 * r;
        ctx.setLineDash([6 * r, 3 * r]);
        ctx.beginPath();
        ctx.moveTo(x, b.top);
        ctx.lineTo(x, b.top + b.height);
        ctx.stroke();
        ctx.setLineDash([]);
        if (t.label) {
          ctx.font = Math.round(10 * r) + "px " + FONT_FAMILY;
          var tw = ctx.measureText(t.label).width;
          drawLabel(ctx, t.label, x + 3 * r + tw > b.left + b.width ? x - 3 * r - tw : x + 3 * r, b.top + (16 + (k % 3) * 13) * r,
                    { color: t.color || COLORS.target, box: true, size: 10 });
        }
      });
      // picks (手工计算): a triangle over each peak, its label above
      (spec.picks || []).forEach(function (p) {
        var x = u.valToPos(p.x, "x", true);
        if (!(x >= b.left - 1 && x <= b.left + b.width + 1)) return;
        var yp = p.y != null && isFinite(p.y) ? u.valToPos(p.y, "y", true) : b.top + b.height / 2;
        var y = Math.min(b.top + b.height, Math.max(b.top + 20 * r, yp - 3 * r));
        ctx.fillStyle = col(p.color || COLORS.pick);
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x - 4.5 * r, y - 8 * r);
        ctx.lineTo(x + 4.5 * r, y - 8 * r);
        ctx.closePath();
        ctx.fill();
        if (p.label) {
          ctx.font = "600 " + Math.round(10 * r) + "px " + FONT_FAMILY;
          var pw = ctx.measureText(p.label).width;
          drawLabel(ctx, p.label, x - pw / 2, y - 21 * r, { color: p.color || COLORS.pick, box: true, size: 10, bold: true });
        }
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
      // a relative axis: the value 100 % stands for, at the top right (top left where the data
      // reach under it there); 「低信号」 where it is small next to the others of its group
      var rl = plot.yRefLabel();
      plot._relDrawn = spec.y.relGroup ? relMax(spec.y.relGroup) : null;
      if (rl) {
        ctx.font = "600 " + Math.round(12 * r) + "px " + FONT_FAMILY;
        var rw = ctx.measureText(rl.text).width;
        var rh = 15 * r, ry = b.top + 3 * r;
        var under = function (x0, x1) { return dataAbove(u, x0 - 3 * r, x1 + 3 * r, ry + rh + 2 * r); };
        var rx = b.left + b.width - rw - 4 * r;
        plot._refLeft = false;
        if (under(rx, rx + rw) && !under(b.left + 4 * r, b.left + 4 * r + rw)) { rx = b.left + 4 * r; plot._refLeft = true; }
        drawLabel(ctx, rl.text, rx, ry, { color: rl.low ? COLORS.warn : COLORS.ink, box: true, bold: true, size: 12 });
      }
      // 标峰: the m/z of the tallest peaks in view (the first series shown)
      plot._peakDrawn = [];
      var pv = spec.peakLabels ? plot.visibleSeries()[0] : null;
      if (pv && u.data[0] && u.data[0].length && !plot.emptyInView()) {
        var pxs = u.data[0], pys = u.data[pv.idx] || [];
        var pi0 = lbound(pxs, u.scales.x.min), pi1 = ubound(pxs, u.scales.x.max) - 1;
        ctx.font = Math.round(PEAK_LABEL.size * r) + "px " + FONT_FAMILY;
        var labs = layoutPeakLabels(pxs, pys, pi0, pi1, {
          xPos: function (v) { return u.valToPos(v, "x", true); }, yPos: function (v) { return u.valToPos(v, "y", true); },
          textW: function (t) { return ctx.measureText(t).width; }, box: b, top: u.scales.y.max,
          sticks: pv.s.style === "sticks", digits: spec.x.digits != null ? spec.x.digits : 4,
          avoid: rl ? [{ x: rx - 2 * r, y: ry - 1 * r, w: rw + 4 * r, h: rh }] : [], scale: r,
        });
        labs.forEach(function (l) { drawLabel(ctx, l.text, l.rect.x, l.rect.y, { color: COLORS.ink2, box: true, size: PEAK_LABEL.size }); });
        plot._peakDrawn = labs.map(function (l) {
          return { x: l.x, y: l.y, text: l.text, rect: { x: (l.rect.x - b.left) / r, y: (l.rect.y - b.top) / r, w: l.rect.w / r, h: l.rect.h / r } };
        });
      }
      // data, but no point above zero in view
      if (plot.emptyInView()) {
        ctx.font = Math.round(13 * r) + "px " + FONT_FAMILY;
        var et = "视图内无信号";
        drawLabel(ctx, et, b.left + (b.width - ctx.measureText(et).width) / 2, b.top + b.height * 0.4, { color: COLORS.ink2, size: 13 });
      }
      ctx.restore();
    }

    // -------- select (zoom, range select, note range) and clicks
    function hideSelect(u) { u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false); }
    function onSelect(u) {
      var sel = u.select;
      var src = drag && drag.plot === plot;
      if (!src) { if (sel.width > 0 || sel.height > 0) hideSelect(u); return; }
      var r = pxr(), bw = u.bbox.width / r, bh = u.bbox.height / r;
      // uPlot's select spans the whole height for a drag across, the whole width for one up or down
      var across = sel.height >= bh - 1, upDown = sel.width >= bw - 1 && !across;
      if ((across || !upDown) && sel.width < 3) { hideSelect(u); return; }
      if (upDown && sel.height < 3) { hideSelect(u); return; }
      var x0 = u.posToVal(sel.left, "x"), x1 = u.posToVal(sel.left + sel.width, "x");
      var yTop = u.posToVal(sel.top, "y"), yLow = u.posToVal(sel.top + sel.height, "y");
      hideSelect(u);
      var ctx = drag;
      drag = null;
      if (ctx.note) { if (!upDown) finishNote([x0, x1], null); return; }
      if ((ctx.shift || (plot._rangeMode && !ctx.ctrl)) && spec.onRangeSelect) {
        if (!upDown) spec.onRangeSelect(x0, x1, ctx.event, plot, across ? null : { y0: Math.min(yLow, yTop), y1: Math.max(yLow, yTop) });
        return;
      }
      pushZoomHistory(zoomScope(plot));
      // the y zoom first: the plots whose x changes take it when their y is ranged on the new x
      // (uPlot commits the scales after this hook)
      if (!across) plot.zoomY(yTop, { history: false, lo: spec.y.min0 === false ? yLow : null, skip: upDown ? null : groupOf(plot) });
      if (!upDown) plot.setXRange(x0, x1);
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
      // the nearest data point lies outside the view (none in it there): no reading
      var sx = u.scales.x;
      if (sx.min != null && sx.max != null && (xs[idx] < sx.min || xs[idx] > sx.max)) { tip.style.display = "none"; return; }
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
        var ref = plot.yRef();
        row.appendChild(el("span", "lp-v", fmtNum(v) + (ref ? "（" + (100 * v / ref).toFixed(1) + " %）" : "")));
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

    // [min, max] of the shown series' data points inside xr (null values skipped); [null, null]
    // where none is inside; null where xr is unknown (uPlot's own min and max hold)
    function inView(u, xr) {
      var xs = u.data && u.data[0];
      if (!xr || !xs) return null;
      var i0 = lbound(xs, xr[0]), e = ubound(xs, xr[1]), lo = Infinity, hi = -Infinity;
      for (var si = 1; si < u.data.length; si++) {
        if (!u.series[si] || !u.series[si].show) continue;
        var ys = u.data[si];
        for (var i = i0; i < e; i++) {
          var v = ys[i];
          if (v == null || !isFinite(v)) continue;
          if (v < lo) lo = v;
          if (v > hi) hi = v;
        }
      }
      // a view narrower than the spacing of the points holds none, but a line drawn through it
      // (a profile peak zoomed at its top): its values at the two edges of the view
      if (!(hi >= lo) && i0 === e && i0 > 0 && i0 < xs.length) {
        var xa = xs[i0 - 1], xb = xs[i0];
        for (var sj = 1; sj < u.data.length; sj++) {
          var ss = (spec.series || [])[sj - 1];
          if (!u.series[sj] || !u.series[sj].show || !ss || ss.style === "sticks") continue;
          var ya = u.data[sj][i0 - 1], yb = u.data[sj][i0];
          if (ya == null || yb == null || !isFinite(ya) || !isFinite(yb) || !(xb > xa)) continue;
          [xr[0], xr[1]].forEach(function (x) {
            var w = Math.min(1, Math.max(0, (x - xa) / (xb - xa))), yv = ya + (yb - ya) * w;
            if (yv < lo) lo = yv;
            if (yv > hi) hi = yv;
          });
        }
      }
      return hi >= lo ? [lo, hi] : [null, null];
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
          // a drag mostly across zooms x, mostly up or down zooms y, otherwise both (a box)
          drag: { x: true, y: true, uni: 16, setScale: false },
          bind: { dblclick: function () { return null; } },
          points: { size: 6, width: 1 },
          focus: { prox: -1 },
        },
        select: { show: true },
        scales: {
          x: {
            time: false,
            // the x range being set, kept for the y range function (uPlot runs the x range first
            // and commits both scales after)
            range: function (u, min, max) {
              var r;
              if (min == null || max == null || !isFinite(min) || !isFinite(max)) {
                r = spec.home ? spec.home.slice() : [0, 1];
              } else if (min === max) {
                var d = Math.abs(min) * 0.01 || 1;
                r = [min - d, max + d];
              } else r = [min, max];
              plot._xView = r;
              return r;
            },
          },
          y: {
            range: function (u, min, max) {
              // the lowest and highest data points inside the x range (uPlot's own min and max may
              // take a point just outside it where the view holds one point or none)
              var mm = inView(u, plot._xView);
              if (mm) { min = mm[0]; max = mm[1]; }
              // the highest point in view (relative axis, shared axis); a top given by the shared
              // pass no longer holds
              plot._yVis = max != null && isFinite(max) && max > 0 ? max : null;
              plot._ySharedTop = null;
              plot._yRanged = true;
              // a y zoom: its top (the bottom stays where the data put it)
              var zt = zoomTop(plot);
              if (zt != null) {
                var zlo = spec.y.min0 === false && min != null && isFinite(min) ? Math.min(min, zt * 0.999) : 0;
                if (plot._yZoom.lo != null && plot._yZoom.lo < zt) zlo = plot._yZoom.lo;
                return [zlo, zt];
              }
              if (min == null || max == null || !isFinite(min) || !isFinite(max)) return [0, 1];
              var lo = spec.y.min0 === false ? min : Math.min(0, min);
              var hi = max;
              var env = spec.envelope && spec.envelope.bars;
              if (env && env.length) {
                var xs = u.scales.x;
                env.forEach(function (bar) { if (bar.x >= xs.min && bar.x <= xs.max && bar.y > hi) hi = bar.y; });
              }
              if (!(hi > lo)) hi = lo + (Math.abs(lo) || 1);
              // a relative axis keeps room above the highest point for its 「100 % = …」
              return [lo, hi + (hi - lo) * (useSticksHead || spec.y.relative ? 0.16 : 0.06)];
            },
          },
        },
        axes: [
          {
            stroke: themed(COLORS.ink2), font: "11px " + FONT_FAMILY, labelFont: "12px " + FONT_FAMILY,
            label: spec.x.hideTitle ? null : axisTitle(spec.x), labelSize: spec.x.hideTitle ? 0 : 18, labelGap: 0,
            size: (spec.x.hideTicks ? 8 : 24) + (spec.x.hideTitle ? 0 : 8), gap: 3, space: 64,
            grid: { stroke: themed(COLORS.grid), width: 1 }, ticks: { stroke: themed(COLORS.axis), width: 1, size: 4 },
            border: { show: true, stroke: themed(COLORS.axis), width: 1 },
            values: function (u, splits) { return spec.x.hideTicks ? splits.map(function () { return ""; }) : tickLabels(splits); },
          },
          {
            stroke: themed(COLORS.ink2), font: "11px " + FONT_FAMILY, labelFont: "12px " + FONT_FAMILY,
            label: function (u) { return yAxisTitle(spec, u.bbox.height / (window.devicePixelRatio || 1)); },
            labelSize: 18, labelGap: 0, size: 50, gap: 3, space: 26,
            grid: { stroke: themed(COLORS.grid), width: 1 }, ticks: { stroke: themed(COLORS.axis), width: 1, size: 4 },
            border: { show: true, stroke: themed(COLORS.axis), width: 1 },
            values: function (u, splits) { return spec.y.relative ? relativeLabels(splits, plot._yVis) : tickLabels(splits); },
          },
        ],
        series: [{ label: axisTitle(spec.x) }],
        hooks: {
          drawClear: [drawUnder],
          draw: [drawOver],
          setSelect: [onSelect],
          setCursor: [onCursor],
          setScale: [onSetScale],
        },
      };
      if (spec.y.relative) {
        opts.axes[1].splits = function (u) {
          return relativeSplits(plot._yVis, u.scales.y.max, u.bbox.height / (window.devicePixelRatio || 1));
        };
      }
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
        } else if (s.markers) {
          // dots on the data points where they are sparse (uPlot draws the filter's indices)
          o.points = { show: false, size: 3, width: 0, fill: themed(s.color || COLORS.trace), stroke: themed(s.color || COLORS.trace),
                       filter: function (u, si) { return plot.markerIndices(si); } };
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
        drag = { plot: plot, x: ev.clientX, y: ev.clientY, shift: ev.shiftKey, ctrl: ev.ctrlKey || ev.metaKey, note: plot.noteMode, event: ev };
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

    // -------- the series as drawn: dots on sparse points, the detail layer (spec.detail)
    // series si as the table holds it: the first one with the fetched points while they are shown
    function seriesAt(si) {
      var d = plot._detail;
      return si === 1 && d.series ? d.series : (spec.series || [])[si - 1];
    }
    // 1 on the table rows that are data points of series si (null: every row it has a value in)
    function realFlags(si) {
      if (Object.prototype.hasOwnProperty.call(plot._realCache, si)) return plot._realCache[si];
      var s = seriesAt(si), xs = plot.table[0] || [], out = null;
      if (s && s.real) {
        if (xs.length === s.real.length && sameX(xs, s.x)) out = s.real;
        else {
          // joined with other series onto one axis: its rows found by x, in order
          out = new Uint8Array(xs.length);
          for (var k = 0, j = 0; k < s.x.length; k++) {
            while (j < xs.length && xs[j] < s.x[k]) j++;
            if (j < xs.length && xs[j] === s.x[k]) out[j] = s.real[k];
          }
        }
      }
      plot._realCache[si] = out;
      return out;
    }
    // The x ranges where series si holds every point of its data: everywhere (null) unless the
    // plot has spec.detail; then, for the first series, the ranges of `full` and the range of a
    // complete answer shown.
    function wholeRanges(si) {
      if (!spec.detail || si !== 1) return null;
      var out = (spec.detail.full || []).map(function (f) { return [f[0], f[1]]; });
      var l = plot._detail.layer;
      if (l && l.complete) out.push([l.lo, l.hi]);
      return out;
    }
    function inRanges(ranges, x) {
      for (var k = 0; k < ranges.length; k++) if (x >= ranges[k][0] && x <= ranges[k][1]) return true;
      return false;
    }
    // The rows of series si in view that get a dot (null: none). The dots show how the data were
    // sampled, so they go only where the series holds every point (wholeRanges: not on points
    // kept of a cut-down stretch), on each run of neighbouring data points (no zero put in between)
    // whose steps on screen are mostly MARKER_STEP_PX or more: points crowded on a narrow peak get
    // none, a peak drawn from a few points gets one on each. A lone data point gets one when the
    // data points next to it are that far away.
    var MARKER_STEP_PX = 4;
    function markerIdx(si) {
      var u = plot.u, s = seriesAt(si);
      if (!u || !s || !s.markers || s.style === "sticks" || !u.series[si] || !u.series[si].show) return null;
      var sc = u.scales.x, xs = u.data[0], ys = u.data[si];
      if (sc.min == null || sc.max == null || !(sc.max > sc.min) || !xs || !ys) return null;
      var real = realFlags(si), whole = wholeRanges(si);
      var pxPer = u.bbox.width / (window.devicePixelRatio || 1) / (sc.max - sc.min);
      var i0 = lbound(xs, sc.min), e = ubound(xs, sc.max);
      var isData = function (k) { return ys[k] != null && (!real || real[k]); };
      var out = [], run = [], wide = 0;
      function near(k, dir) {   // the screen distance to the next data point that way (Infinity: none)
        for (var q = k + dir; q >= 0 && q < xs.length; q += dir) if (isData(q)) return Math.abs(xs[q] - xs[k]) * pxPer;
        return Infinity;
      }
      function close() {
        var take = run.length > 1 ? 2 * wide >= run.length - 1
          : run.length === 1 && Math.min(near(run[0], -1), near(run[0], 1)) >= MARKER_STEP_PX;
        if (take) run.forEach(function (k) { if (k >= i0 && k < e) out.push(k); });
        run = [];
        wide = 0;
      }
      // one row either side of the view: the steps to the points just outside count
      for (var i = Math.max(0, i0 - 1), end = Math.min(xs.length, e + 1); i < end; i++) {
        if (ys[i] == null) continue;   // another series' row
        if ((real && !real[i]) || (whole && !inRanges(whole, xs[i]))) { close(); continue; }
        if (run.length && (xs[i] - xs[run[run.length - 1]]) * pxPer >= MARKER_STEP_PX) wide++;
        run.push(i);
      }
      close();
      return out.length ? out : null;
    }
    function resetDetail() {
      var d = plot._detail;
      d.gen++;
      clearTimeout(d.timer);
      d.timer = 0;
      d.layer = null;
      d.series = null;
      d.pending = false;
      d.unavailable = null;
    }
    // every change of the x range (drag, group zoom, setXRange, reset) starts the wait again; a
    // shared y axis is set again after any change of scale
    function onSetScale(u, key) {
      if (plot.destroyed) return;
      if (spec.y.shared) scheduleShared(spec.y.shared);
      if (spec.y.relGroup) scheduleRel(spec.y.relGroup);
      if (key !== "x" || !spec.detail) return;
      var d = plot._detail;
      clearTimeout(d.timer);
      d.timer = setTimeout(detailCheck, 220);
    }
    // the first series' data as given (not the zeros put in)
    function baseData(s) {
      return s.src || { x: toArr(s.rawX || s.x), y: toArr(s.rawY || s.y), gaps: null };
    }
    // new data for the plot at the same x range (y is ranged again on it)
    function setTable(table) {
      var u = plot.u, cur = plot.getXRange();
      plot.table = table;
      plot._realCache = {};
      u.setData(table, false);
      if (cur) u.setScale("x", { min: cur[0], max: cur[1] });
    }
    function dropLayer() {
      var d = plot._detail;
      if (!d.series) return;
      d.layer = null;
      d.series = null;
      setTable(plot._baseTable);
    }
    // [lo, hi] without the ranges given: the pieces left, sorted
    function without(lo, hi, ranges) {
      var parts = [[lo, hi]];
      ranges.forEach(function (r) {
        var next = [];
        parts.forEach(function (p) {
          if (r[1] <= p[0] || r[0] >= p[1]) { next.push(p); return; }
          if (r[0] > p[0]) next.push([p[0], r[0]]);
          if (r[1] < p[1]) next.push([r[1], p[1]]);
        });
        parts = next;
      });
      return parts;
    }
    // The first series is drawn from fewer than 2 points per pixel somewhere in [a, b], a part of
    // the view not known to hold every point (xs: the series' data points, sorted): a stretch of
    // DETAIL_BUCKET_PX or more on screen with no data point in it (between neighbouring points, or
    // between an end of [a, b] and the point next to it), or, split into stretches of
    // DETAIL_BUCKET_PX, one whose data points (two or more) lie less than 2 per pixel over the width
    // they take. A step listed among the gaps counts like any other: on a cut-down stretch its
    // flag says that some m/z inside it was measured by no scan, not that no point was left out
    // there (views.shipped_gaps flags a kept step when any step of the whole average inside it is
    // a gap), so only an answer can tell.
    var DETAIL_BUCKET_PX = 16;
    function sparseIn(xs, a, b, pxPer) {
      var bucket = -1, cnt = 0, first = a, last = a;
      for (var i = lbound(xs, a), e = ubound(xs, b); i < e; i++) {
        var x = xs[i];
        if ((x - last) * pxPer >= DETAIL_BUCKET_PX) return true;
        var k = Math.floor((x - a) * pxPer / DETAIL_BUCKET_PX);
        if (k !== bucket) {
          if (cnt >= 2 && cnt - 1 < 2 * (last - first) * pxPer) return true;
          bucket = k; cnt = 0; first = x;
        }
        cnt++;
        last = x;
      }
      if (cnt >= 2 && cnt - 1 < 2 * (last - first) * pxPer) return true;
      return (b - last) * pxPer >= DETAIL_BUCKET_PX;
    }
    function detailCheck() {
      var d = plot._detail, u = plot.u, det = spec.detail, s = (spec.series || [])[0];
      d.timer = 0;
      if (!det || !u || plot.destroyed || !s) return;
      var view = plot.getXRange();
      if (!view) return;
      var lo = view[0], hi = view[1];
      var base = baseData(s), bx = base.x, n = bx.length;
      if (n < 2 || !(hi > lo)) return;
      // what is decided here is for the view now: an answer still awaited for an earlier view is
      // dropped when it comes
      d.gen++;
      d.pending = false;
      // 1. the whole series in view: the data as given
      if (lo <= bx[0] && hi >= bx[n - 1]) { dropLayer(); return; }
      // 2. every point is there already (the series as given holds every point of a range of
      // `full`: an answer cut down over it gives way to the series)
      var full = det.full || [], l = d.layer;
      for (var f = 0; f < full.length; f++) {
        if (lo >= full[f][0] && hi <= full[f][1]) {
          if (l && !l.complete && l.lo < hi && l.hi > lo) dropLayer();
          return;
        }
      }
      if (d.unavailable) return;
      // 3. the parts of the view not known to hold every point (outside `full`, outside a
      // complete answer, outside a cut-down one asked for a view at most 2.5 times as wide): is
      // any of them drawn from fewer than 2 points per pixel?
      var known = full.slice();
      if (l && (l.complete || l.hi - l.lo <= 2.5 * (hi - lo))) known.push([l.lo, l.hi]);
      var cssW = u.bbox.width / (window.devicePixelRatio || 1), pxPer = cssW / (hi - lo);
      var lo1 = Math.max(lo, det.bounds ? det.bounds[0] : bx[0]), hi1 = Math.min(hi, det.bounds ? det.bounds[1] : bx[n - 1]);
      if (!(hi1 > lo1)) return;
      var open = without(lo1, hi1, known).filter(function (p) { return (p[1] - p[0]) * pxPer >= 1; });
      var shown = baseData(seriesAt(1) || s).x;
      if (!open.some(function (p) { return sparseIn(shown, p[0], p[1], pxPer); })) return;
      // 4. the view and half its width either side, within bounds, widened to the series' points
      // (beyond the series' first or last point: to the bounds)
      var w = hi - lo, a = lo - w / 2, b = hi + w / 2;
      if (det.bounds) { a = Math.max(a, det.bounds[0]); b = Math.min(b, det.bounds[1]); }
      var ua = ubound(bx, a), lb = lbound(bx, b);
      var pa = ua > 0 ? bx[ua - 1] : Math.min(a, bx[0]), pb = lb < n ? bx[lb] : Math.max(b, bx[n - 1]);
      if (!(pb > pa)) return;
      var maxPoints = Math.min(60000, Math.max(4000, Math.ceil(8 * cssW * (window.devicePixelRatio || 1))));
      var gen = ++d.gen;
      d.pending = true;
      Promise.resolve().then(function () { return det.fetch(pa, pb, maxPoints); }).then(function (r) {
        if (gen !== d.gen || plot.destroyed || plot.u !== u) return;   // an answer to an older view
        d.pending = false;
        if (!r) {
          d.unavailable = "none";
          if (det.onUnavailable) det.onUnavailable("none");
          return;
        }
        applyLayer(s, base, pa, pb, r);
      }, function (err) {
        if (gen !== d.gen || plot.destroyed || plot.u !== u) return;
        d.pending = false;
        if (err && err.code === "E_STALE") return;
        if (err && err.code === "E_MISMATCH") {
          d.unavailable = "E_MISMATCH";
          if (det.onUnavailable) det.onUnavailable("E_MISMATCH", err);
          return;
        }
        if (window.console) console.warn("plot " + (spec.id || "") + ": more points not available", err && (err.message || err.code) || err);
      });
    }
    // 1 on the steps k -> k + 1 listed in gaps (null without a list)
    function gapFlags(gaps, n) {
      if (!gaps) return null;
      var out = new Uint8Array(Math.max(0, n - 1));
      for (var k = 0; k < gaps.length; k++) if (gaps[k] >= 0 && gaps[k] < n - 1) out[gaps[k]] = 1;
      return out;
    }
    // A cut-down answer over ranges of `full`: there the series' own points (every one) take the
    // place of the answer's, so that nothing kept whole is cut down. The steps between the series'
    // points keep the series' flags; a step from an answer point to a series point (or back) lies
    // inside one step of the answer and takes its flag (so it may close at zero where the empty m/z
    // is on the other side of the series' point, never bridge empty m/z). Ranges where the
    // series holds no more points than the answer are left as the answer has them.
    function keepWhole(mz, yy, rg, bx, by, bflag, full) {
      var m = mz.length, aflag = gapFlags(rg, m), flags = !!(aflag && bflag);
      var ox = [], oy = [], og = flags ? [] : null, j = 0, k;
      function put(x, v, gap) { if (og && gap) og.push(ox.length); ox.push(x); oy.push(v); }
      full.slice().sort(function (p, q) { return p[0] - q[0]; }).forEach(function (f) {
        var lo = Math.max(f[0], mz[0]), hi = Math.min(f[1], mz[m - 1]);
        if (!(hi >= lo)) return;
        // the series' points in it, after those put already
        var bf = Math.max(lbound(bx, lo), ox.length ? ubound(bx, ox[ox.length - 1]) : 0), bl = ubound(bx, hi) - 1;
        var j0 = Math.max(j, lbound(mz, lo)), q = Math.max(j0, ubound(mz, hi));   // the answer's in it: j0 .. q - 1
        if (bl < bf || bl - bf + 1 <= q - j0) return;
        for (k = j; k < j0; k++) put(mz[k], yy[k], flags && aflag[k]);
        for (k = bf; k < bl; k++) put(bx[k], by[k], flags && bflag[k]);
        put(bx[bl], by[bl], flags && q < m && aflag[q - 1]);
        j = q;
      });
      if (!ox.length) return { mz: mz, y: yy, gaps: rg };
      for (k = j; k < m; k++) put(mz[k], yy[k], flags && k < m - 1 && aflag[k]);
      return { mz: ox, y: oy, gaps: og };
    }
    // The answer (points from pa to pb) in place of the base points there: base points before pa,
    // the answer, base points after pb. Where the base and the answer both list their gaps and the
    // answer starts and ends on the base's own points, the steps at the joins are base steps and
    // keep their flags; otherwise each piece is drawn on its own, with no zero at the joins.
    function applyLayer(s, base, pa, pb, r) {
      var d = plot._detail;
      var bx = base.x, by = base.y, n = bx.length;
      var mz = toArr(r.mz), yy = toArr(r.y), rg = r.gaps ? toArr(r.gaps) : null;
      var k0 = lbound(mz, pa), k1 = ubound(mz, pb);
      if (k1 <= k0) return;
      if (k0 > 0 || k1 < mz.length) {
        mz = mz.slice(k0, k1);
        yy = yy.slice(k0, k1);
        if (rg) rg = rg.filter(function (g) { return g >= k0 && g < k1 - 1; }).map(function (g) { return g - k0; });
      }
      var bg = base.gaps, bflag = gapFlags(bg, n);
      var full = (spec.detail && spec.detail.full) || [];
      if (!r.complete && full.length) {
        var kw = keepWhole(mz, yy, rg, bx, by, bflag, full);
        mz = kw.mz; yy = kw.y; rg = kw.gaps;
      }
      var ia = lbound(bx, pa), ib = ubound(bx, pb), m = mz.length;
      var cx = bx.slice(0, ia).concat(mz, bx.slice(ib)), cy = by.slice(0, ia).concat(yy, by.slice(ib));
      var cg = null, drawn;
      if (bg && rg) {
        cg = [];
        var g;
        for (g = 0; g + 1 < ia; g++) if (bflag[g]) cg.push(g);
        if (ia > 0 && mz[0] === pa && bflag[ia - 1]) cg.push(ia - 1);
        rg.forEach(function (k) { cg.push(ia + k); });
        if (ib < n && mz[m - 1] === pb && bflag[ib - 1]) cg.push(ia + m - 1);
        for (g = ib; g + 1 < n; g++) if (bflag[g]) cg.push(ia + m + g - ib);
      }
      if (s.style === "sticks") drawn = { x: cx, y: cy, real: null };
      else if (cg) drawn = profileWithGaps(cx, cy, cg);
      else {
        drawn = { x: [], y: [], real: [] };
        var piece = function (px, py, pg) {
          if (!px.length) return;
          var w = profileWithGaps(px, py, pg);
          for (var q = 0; q < w.x.length; q++) { drawn.x.push(w.x[q]); drawn.y.push(w.y[q]); drawn.real.push(w.real ? w.real[q] : 1); }
        };
        var gapsIn = function (g0, g1) {
          if (!bflag) return null;
          var out = [];
          for (var g2 = g0; g2 < g1; g2++) if (bflag[g2]) out.push(g2 - g0);
          return out;
        };
        piece(bx.slice(0, ia), by.slice(0, ia), gapsIn(0, ia - 1));
        piece(mz, yy, rg);
        piece(bx.slice(ib), by.slice(ib), gapsIn(ib, n - 1));
        drawn.real = Uint8Array.from(drawn.real);
      }
      var ls = Object.assign({}, s, { x: drawn.x, y: drawn.y, real: drawn.real, rawX: cx, rawY: cy, src: { x: cx, y: cy, gaps: cg } });
      var all = spec.series || [];
      d.series = ls;
      d.layer = { lo: pa, hi: pb, complete: !!r.complete, points: r.points != null ? r.points : m };
      setTable(all.length === 1 ? [drawn.x, drawn.y] : buildTable([ls].concat(all.slice(1))));
    }

    function build() {
      if (plot.u) { plot.u.destroy(); plot.u = null; }
      plot._askedRange = null;
      resetDetail();
      var data = dataFor();
      plot.table = data;
      plot._baseTable = data;
      plot._realCache = {};
      var keepRange = plot._pendingRange;
      plot._pendingRange = null;
      plot._yRanged = false;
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
      var oldKey = spec.syncKey, oldShared = spec.y && spec.y.shared, oldRel = spec.y && spec.y.relGroup;
      var wasRelative = !!(spec.y && spec.y.relative);
      // the points fetched for a zoom stay drawn when the plot is made again over the same series
      // and range (a new title or axis), so it does not flash back to the overview
      var d0 = plot._detail;
      var keepLayer = keep && d0.series && patch && !("series" in patch) && !("detail" in patch) && !("y" in patch)
        ? { layer: d0.layer, series: d0.series } : null;
      Object.assign(spec, patch || {});
      var nowRelative = !!(spec.y && spec.y.relative);
      if (patch && "y" in patch && wasRelative !== nowRelative) {
        var gref = groupRef(plot);
        plot._yZoom = convertZoom(plot._yZoom, wasRelative, nowRelative, gref);
        plot._zoomHist = convertHistory(plot._zoomHist, wasRelative, nowRelative, gref);
      }
      if (spec.syncKey !== oldKey) {
        // another sync group: leave the old one, join the new one (the plot is made again below)
        if (oldKey && groups.get(oldKey)) groups.get(oldKey).delete(plot);
        if (spec.syncKey) {
          if (!groups.has(spec.syncKey)) groups.set(spec.syncKey, new Set());
          groups.get(spec.syncKey).add(plot);
        }
      }
      renderTitle();
      renderTools();
      renderLegend();
      if (patch && ("series" in patch || "x" in patch || "y" in patch || "height" in patch || "syncKey" in patch)) {
        if ("series" in patch) plot._hidden = {};
        if (keep) plot._pendingRange = keep;
        build();
        if (keepLayer && plot.u) {
          var d1 = plot._detail, ls = keepLayer.series, all = spec.series || [];
          d1.layer = keepLayer.layer;
          d1.series = ls;
          setTable(all.length === 1 ? [ls.x, ls.y] : buildTable([ls].concat(all.slice(1))));
        }
      } else if (plot.u) {
        plot.u.redraw(false);
      }
      // a shared axis or a relative group the plot left: its former members are set again
      var nowShared = spec.y && spec.y.shared, nowRel = spec.y && spec.y.relGroup;
      if (oldShared && oldShared !== nowShared) scheduleShared(oldShared);
      if (oldRel && oldRel !== nowRel) scheduleRel(oldRel);
      if (tx && tx.shown && ("series" in patch || "tools" in patch || "subtitle" in patch)) ticApply(plot);
      return plot;
    };
    plot.setSeries = function (series, opts) { return plot.update({ series: series || [] }, opts); };
    plot.setOverlays = function (o) {
      ["windows", "sticks", "envelope", "markers", "legendExtra", "picks", "targets"].forEach(function (k) { if (o && k in o) spec[k] = o[k]; });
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
    // the note after the subtitle, on screen only ("" or null: none)
    plot.setSubNote = function (text) {
      spec.subNote = text || "";
      renderTitle();
    };
    plot.fullXRange = function () {
      var xs = plot._baseTable[0] || [];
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
      if (opts && opts.history) pushZoomHistory(targets);
      targets.forEach(function (p) { if (p.u) { p._askedRange = [a, b]; p.u.setScale("x", { min: a, max: b }); } });
    };
    /** The top of the y axis set by hand (data units of this plot; null: from the data again), for
     *  its y zoom group: the same per cent of each one's 100 % on a relative axis, else the same
     *  value. opts.history false: no step for 后退缩放; opts.lo: the bottom too (y.min0 false);
     *  opts.skip: plots whose x range is about to change (their y is ranged again with it). */
    plot.zoomY = function (top, opts) {
      var z = null;
      if (top != null && isFinite(top) && top > 0) {
        z = spec.y.relative && plot._yVis > 0 ? { rel: top / plot._yVis } : { abs: top };
        if (opts && opts.lo != null && isFinite(opts.lo) && opts.lo < top) z.lo = opts.lo;
      }
      var targets = zoomGroupOf(plot);
      if (!opts || opts.history !== false) pushZoomHistory(zoomScope(plot));
      targets.forEach(function (p) {
        // the others take the top only (a bottom set by hand is this plot's own)
        p._yZoom = !z ? null : p === plot ? Object.assign({}, z) : z.rel != null ? { rel: z.rel } : { abs: z.abs };
        if (!(opts && opts.skip && opts.skip.indexOf(p) >= 0)) applyYZoom(p);
      });
    };
    /** {rel} | {abs} | null: the y zoom in force. */
    plot.yZoom = function () { return plot._yZoom ? Object.assign({}, plot._yZoom) : null; };
    /** 后退缩放: the zoom before the last zoom step (x and y), for its x group and y zoom group;
     *  false when there is none. */
    plot.zoomBack = function () {
      if (!plot._zoomHist.length) return false;
      zoomScope(plot).forEach(function (p) {
        var h = p._zoomHist.pop();
        if (p._refreshBack) p._refreshBack();
        if (!h || !p.u) return;
        p._yZoom = h.yz;
        p._askedRange = h.x.slice();
        p.u.setScale("x", { min: h.x[0], max: h.x[1] });
      });
      return true;
    };
    plot.canZoomBack = function () { return plot._zoomHist.length > 0; };
    // a plain drag selects a range (onRangeSelect) instead of zooming, until set off again
    plot._rangeMode = false;
    plot.setRangeMode = function (on) {
      plot._rangeMode = !!on;
      if (plot.el) plot.el.classList.toggle("lp-range-mode", plot._rangeMode);
    };
    /** The zoom to carry to a plot made again in its place (adoptZoom): the y zoom, the steps of
     *  后退缩放, the highest point in view and the kind of axis. */
    plot.zoomState = function () {
      return { yz: plot._yZoom ? Object.assign({}, plot._yZoom) : null, vis: plot._yVis,
               relative: !!(spec.y && spec.y.relative),
               hist: plot._zoomHist.map(function (h) { return { x: h.x.slice(), yz: h.yz ? Object.assign({}, h.yz) : null }; }) };
    };
    /** Take a zoomState of the plot this one replaces (after its x range is set): on another kind
     *  of axis the y zoom is converted with ref (default: that plot's highest point in view). */
    plot.adoptZoom = function (state, ref) {
      if (!state) return plot;
      var nowRel = !!(spec.y && spec.y.relative), r = ref > 0 ? ref : state.vis;
      plot._zoomHist = convertHistory(state.hist, state.relative, nowRel, r);
      plot._yZoom = convertZoom(state.yz, state.relative, nowRel, r);
      if (plot._refreshBack) plot._refreshBack();
      applyYZoom(plot);
      return plot;
    };
    plot.resetZoom = function () {
      pushZoomHistory(zoomScope(plot));
      var xs = groupOf(plot);
      zoomGroupOf(plot).forEach(function (p) { if (p._yZoom) { p._yZoom = null; if (p !== plot && xs.indexOf(p) < 0) applyYZoom(p); } });
      if (spec.groupReset && spec.syncKey) {
        var lo = Infinity, hi = -Infinity;
        groupOf(plot).forEach(function (p) {
          if (!p.u || !p.spec.groupReset || !(p._baseTable[0] || []).length) return;
          var fr = p.fullXRange();
          if (fr[0] < lo) lo = fr[0];
          if (fr[1] > hi) hi = fr[1];
        });
        if (hi > lo) { plot.setXRange(lo, hi); return; }
      }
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
      return (spec.series || []).map(function (s, i) { return { s: seriesAt(i + 1), idx: i + 1 }; })
        .filter(function (o) { return plot.u && plot.u.series[o.idx] && plot.u.series[o.idx].show; });
    };
    plot.markerIndices = function (si) { return markerIdx(si); };
    /** 标峰 as last drawn: [{x, y, text, rect {x, y, w, h}}] (rect in CSS px from the plot area's
     *  top left), tallest first; [] when off. */
    plot.peakLabels = function () {
      return (plot._peakDrawn || []).map(function (l) { return { x: l.x, y: l.y, text: l.text, rect: Object.assign({}, l.rect) }; });
    };
    plot.yRef = function () { return spec.y.relative && plot._yVis > 0 ? plot._yVis : null; };
    /** 「100 % = …」 of a relative axis as drawn ({text, low}; null without one): low where it is
     *  below LOW_SIGNAL of the largest 100 % of its relGroup. */
    plot.yRefLabel = function () {
      var ref = plot.yRef();
      if (!ref) return null;
      var text = "100 % = " + fmtRef(ref), low = false;
      var max = spec.y.relGroup ? relMax(spec.y.relGroup) : null;
      if (max && ref < LOW_SIGNAL * max) {
        low = true;
        var pc = 100 * ref / max;
        text += " · 低信号（为最高者的 " + (pc < 0.1 ? "<0.1" : pc < 1 ? pc.toFixed(1) : pc.toFixed(0)) + " %）";
      }
      return { text: text, low: low };
    };
    /** Data, but no point above zero inside the x range (not for y.min0 false). */
    plot.emptyInView = function () {
      return !!(plot.u && plot._yRanged && spec.y.min0 !== false && (plot._baseTable[0] || []).length && !(plot._yVis > 0));
    };
    plot.visibleMax = function () { return plot._yVis > 0 ? plot._yVis : null; };
    plot.detailState = function () {
      var d = plot._detail, l = d.layer;
      return { layer: l ? { lo: l.lo, hi: l.hi, complete: l.complete, points: l.points } : null,
               pending: d.pending, unavailable: d.unavailable };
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
      resetDetail();
      closeMenu();
      cancelPendingClick();
      endNoteMode();
      if (ro) ro.disconnect();
      if (plot.u) plot.u.destroy();
      plot.u = null;
      if (spec.syncKey && groups.get(spec.syncKey)) groups.get(spec.syncKey).delete(plot);
      allPlots.delete(plot);
      // the members left of its shared axis and of its relative group are set again without it
      if (spec.y && spec.y.shared) scheduleShared(spec.y.shared);
      if (spec.y && spec.y.relGroup) scheduleRel(spec.y.relGroup);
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
          var wider = w > lastW;
          lastW = w;
          plot.u.setSize({ width: Math.max(200, w), height: spec.height });
          // the same view on more pixels may now be drawn from too few points (setSize changes
          // no scale, so the x-range wait does not start by itself)
          if (wider && spec.detail) onSetScale(plot.u, "x");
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
    groupOf: groupOf,
    groupMembers: groupMembers,
    menuButton: menuButton,
    yAxisTitle: yAxisTitle,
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
    fmtNum: fmtNum, fmtRef: fmtRef,
    tickLabels: tickLabels,
    axisTitle: axisTitle,
    fitTitle: fitTitle,
    sortedSticks: sortedSticks,
    stickLabelX: stickLabelX,
    layoutMarkers: layoutMarkers,
    envelopeDense: envelopeDense,
    spectrumSeries: spectrumSeries,
    spectrumStyle: spectrumStyle,
    profileWithGaps: profileWithGaps,
    hover: function () { return hover.plot && !hover.plot.destroyed ? { plot: hover.plot, x: hover.x, y: hover.y } : null; },
    all: function () { return Array.from(allPlots); },
  };
})();

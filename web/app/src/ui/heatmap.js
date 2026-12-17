/*
 * lcmsdeconv web: 2D map 「二维图」 (classic script; registers LCMS.ui.heatmap).
 *
 *   LCMS.ui.heatmap.mount(el, {bundle, runInfo, getMap: req => Promise<Map>, exclude?})
 *       -> {setSpecies(bundle), setTheme, redraw(rebin?), toSVG, toPNG, toCSV, exportFile, reset,
 *           focus({species_id?, kind?}), select(id), setExclude(windows|fn), setKind, setPolarity,
 *           setView, getView, getMap, thresholds() -> {floor, ceiling}, belowFloor() -> [id], setResolution,
 *           colorIndices() -> {id: 0-based colour index}, colors(theme?) -> {id: "#rrggbb"},
 *           geometry, stats, state, destroy}
 *       setSpecies(bundle) with bundle.run (process:done) takes the processed run's facts: its
 *       polarities (the shown polarity is changed if it is not among them), new maps, new ranges.
 *   LCMS.ui.heatmap.mountPage(el)   the page's tab: reads LCMS.store and the bus; maps come from
 *       LCMS.view.heatmap(req) (the View worker) where it exists, else from LCMSHeatmap.handle on
 *       an in-page store (LCMS.heatmapStore; test pages).
 *
 * Shows the run as intensity over retention time and m/z, or over retention time and neutral mass
 * (a display aid: each time column's peaks are given a charge by the charge comb; not the
 * deconvolution result, never used for amounts). Requests and maps: see heatmap_core.js.
 *
 * Bus: emits viewer:goto {rt, mz, polarity} (m/z map) / {rt, mass, polarity} (neutral map) on a
 * click, species:select {species_id, id} on a click on a species mark, plot:exported /
 * plot:export-cancelled / plot:export-error after 保存图片 / 导出数据. Listens (mountPage) to
 * run:opened, process:done, results:cleared, species:select, theme:changed, tab:show,
 * heatmap:show {species_id?, kind?}, tic:exclude-changed {windows?}.
 *
 * Ions left out of the TIC (regions.tic_exclude): the option 「隐藏已排除的离子」 (off by default)
 * shows only where exclusions exist: mount's opts.exclude ([{lo, hi}] m/z windows, or a function
 * (polarity) -> windows); mountPage reads LCMS.store.ticExcludeWindows (windows or such a
 * function), else LCMS.store.ticExclude or bundle.tic_exclude.entries (regions.tic_exclude
 * entries, made windows by LCMSTic.windows from tic_core.js). With the option on, requests carry
 * exclude: windows and the core drops those points.
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};

  var PROTON = 1.00727646688;
  var FONT = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif';
  var FONT_ATTR = "'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', sans-serif";
  // Fixed themes: the fallbacks of the page's tokens, and the export's light theme. The species
  // colours are not page tokens: every species has its own colour from heatmap_core.js
  // (LCMSHeatmap.speciesColors, index = the species' place in the result's species_order, else
  // ascending id), the same index in both themes.
  var THEME_LIGHT = {
    name: "light", surface: "#ffffff", ink: "#191919", ink2: "#666666", grid: "#e7e7e7", axis: "#c2c2c2",
    select: "rgba(37,125,224,0.10)", selectLine: "#257de0", halo: "rgba(255,255,255,0.85)",
    palette: window.LCMSHeatmap && window.LCMSHeatmap.SPECIES_LIGHT ? window.LCMSHeatmap.SPECIES_LIGHT.slice() : [],
  };
  var THEME_DARK = {
    name: "dark", surface: "#17191c", ink: "#e6e8eb", ink2: "#a9b2bb", grid: "#2a2e33", axis: "#41474e",
    select: "rgba(79,143,219,0.18)", selectLine: "#4f8fdb", halo: "rgba(23,25,28,0.85)",
    palette: window.LCMSHeatmap && window.LCMSHeatmap.SPECIES_DARK ? window.LCMSHeatmap.SPECIES_DARK.slice() : [],
  };
  // without heatmap_core.js (never in the app): the categorical colours of the other plots, cycled
  var FALLBACK_PALETTE = {
    light: ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
    dark: ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"],
  };
  var KIND_ZH = { mz: "m/z × 时间", neutral: "中性质量 × 时间" };
  var YSCALE_ZH = { linear: "线性", log: "对数" };
  var ISCALE_ZH = { linear: "线性", log: "对数", sqrt: "平方根" };
  var RAMP_ZH = { gray: "灰度", blue: "蓝", viridis: "蓝绿黄", inferno: "黑红黄" };
  var STATUS_ZH = { listed: "已列出", unconfirmed: "未确认", fitted: "仅拟合" };
  var NEUTRAL_NOTE = "中性质量图是显示辅助：按各时间列的电荷梳给峰赋予电荷后画出，不是解卷积结果，也不用于含量。";
  var BELOW_TAG = "低于显示阈值";
  // the tag's tooltip: a box with weak signal (shown by a lower display threshold) or none at all
  function belowTip(empty, kind) {
    return empty ?
      "该物种的框内（保留时间窗口和质量范围内）没有信号，图上只有空框；调低显示阈值也看不到。" + (kind === "neutral" ? "可改看 m/z 图。" : "") :
      "该物种的框内（保留时间窗口和质量范围内）没有高于当前显示阈值的格子，图上只有空框。调低显示阈值即可看到它的信号。";
  }
  // the count above the legend's list: n species tagged, nz of them with no signal in their boxes
  function belowNote(n, nz, kind) {
    if (!n) return "";
    var s = "当前显示阈值下有 " + n + " 个物种框内为空（标“" + BELOW_TAG + "”）";
    if (kind === "neutral") s += "，常见于只有一个电荷态的物种和偶数电荷态与单体重合的二聚体";
    var mz = kind === "neutral" ? "改看 m/z 图" : "";
    if (!nz) return s + "；调低显示阈值" + (mz ? "或" + mz : "") + "即可看到。";
    if (nz >= n) return s + "；这些框内没有信号，调低显示阈值也看不到" + (mz ? "，可" + mz : "") + "。";
    return s + "；调低显示阈值可看到其中 " + (n - nz) + " 个的信号，另 " + nz + " 个框内没有信号" + (mz ? "，可" + mz : "") + "。";
  }
  var NO_RUN = "尚未打开数据文件。在「处理」页选择 mzML / mzMLb 文件后，即可在这里查看二维图（处理前、处理后均可）。";
  var HINT = "拖动框选 = 缩放 · 滚轮 = 时间轴缩放 · Shift + 滚轮 = 质量轴缩放 · 右键拖动或按住空格拖动 = 平移 · 双击 = 全图 · 单击 = 在「自由浏览」中查看该处";
  var EXPORT_TIP = "导出的图片始终为白底浅色样式，便于插入报告";
  var CSV_MAX_CELLS = 4000000;

  function core() { return window.LCMSHeatmap || null; }
  function h(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  // the "?" of an option: nothing on pages without the help panel (test harness pages)
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== "function") return null;
    var o = opts || {};
    return H.trigger(id, { label: label, target: o.target || null, small: !!o.small });
  }
  // a small "?" appended to `parent` (never inside a label or an .hm-seg); returns it or null
  function addHelp(parent, id, label, target) {
    var q = helpBtn(id, label, { small: true, target: target || null });
    if (q) parent.appendChild(q);
    return q;
  }
  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function polOf(v) {
    if (v === 1 || v === -1) return v;
    if (v == null) return null;
    if (typeof v === "string") return /^(neg|-)/i.test(v) ? -1 : /^(pos|\+)/i.test(v) ? 1 : null;
    return v < 0 ? -1 : v > 0 ? 1 : null;
  }
  function polZh(p) { return p === -1 ? "负离子" : "正离子"; }
  // intensity with 3 significant figures
  function fmtI(v) {
    if (v == null || !isFinite(v)) return "—";
    if (v === 0) return "0";
    var a = Math.abs(v);
    if (a >= 1e6 || a < 1e-2) return v.toExponential(2).replace("e+", "e");
    return String(Number(v.toPrecision(3)));
  }
  function fmtN(v, d) { return v == null || !isFinite(v) ? "—" : Number(v).toFixed(d); }
  function fmtMass(v) { return v == null || !isFinite(v) ? "—" : v >= 1000 ? v.toFixed(1) : v.toFixed(3); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&apos;").replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "");
  }
  function n2(v) { return Math.round(v * 100) / 100; }
  function paint(attr, color) {
    var m = /^rgba\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\)$/i.exec(color || "");
    if (!m) return " " + attr + '="' + esc(color) + '"';
    return " " + attr + '="rgb(' + m[1] + "," + m[2] + "," + m[3] + ')" ' + attr + '-opacity="' + m[4] + '"';
  }
  function sanitize(s) {
    var ex = LCMS.ui.plotexport;
    if (ex && ex.sanitize) return ex.sanitize(s);
    return String(s || "").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "_").replace(/\s+/g, "_").replace(/_+/g, "_").replace(/^_|_$/g, "").slice(0, 120);
  }

  // ---------------------------------------------------------------- method facts (from its YAML text)
  function yamlRange(yaml, key) {
    if (!yaml) return null;
    var t = "\n" + yaml;
    var m = new RegExp("\\n[ \\t]*" + key + ":[ \\t]*\\[\\s*([-+\\d.eE]+|null)\\s*,\\s*([-+\\d.eE]+|null)\\s*\\]").exec(t) ||
      new RegExp("\\n[ \\t]*" + key + ":[ \\t]*\\r?\\n[ \\t]*-[ \\t]*([-+\\d.eE]+|null)[ \\t]*\\r?\\n[ \\t]*-[ \\t]*([-+\\d.eE]+|null)").exec(t);
    if (!m) return null;
    var a = m[1] === "null" ? null : +m[1], b = m[2] === "null" ? null : +m[2];
    return [a, b];
  }
  function yamlWord(yaml, key) {
    if (!yaml) return null;
    var m = new RegExp("\\n[ \\t]*" + key + ":[ \\t]*([A-Za-z_]+)").exec("\n" + yaml);
    return m ? m[1] : null;
  }

  // ---------------------------------------------------------------- ticks
  function niceStep(span, target) {
    var raw = span / Math.max(1, target), mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var steps = [1, 2, 2.5, 5, 10];
    for (var i = 0; i < steps.length; i++) if (raw <= steps[i] * mag) return steps[i] * mag;
    return 10 * mag;
  }
  function ticksLinear(lo, hi, target) {
    var span = hi - lo;
    if (!(span > 0)) return [];
    var step = niceStep(span, target), out = [];
    for (var v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toPrecision(12));
    return out;
  }
  function ticksLog(lo, hi, target) {
    if (!(lo > 0 && hi > lo)) return [];
    var decades = Math.log10(hi / lo);
    if (decades < 0.6) return ticksLinear(lo, hi, target);
    var mults = decades > 3 ? [1] : decades > 1.6 ? [1, 3] : [1, 2, 5];
    var out = [];
    for (var e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
      for (var i = 0; i < mults.length; i++) {
        var v = mults[i] * Math.pow(10, e);
        if (v >= lo * (1 - 1e-9) && v <= hi * (1 + 1e-9)) out.push(v);
      }
    }
    return out;
  }
  function tickText(v, step) {
    var a = Math.abs(v);
    if (a >= 1e6) return v.toExponential(1).replace("e+", "e");
    var d = step >= 1 ? 0 : Math.min(4, Math.max(0, Math.ceil(-Math.log10(step) - 1e-9)));
    return v.toFixed(d);
  }

  // ---------------------------------------------------------------- styles
  var CSS = [
    ".hm{--hm-bg:var(--bg,#ffffff);--hm-panel:var(--panel,#f6f8fa);--hm-fg:var(--fg,#1d2329);--hm-muted:var(--muted,#5b6670);",
    "--hm-line:var(--line,#d8dde2);--hm-ctl:var(--control-border,#8a949e);--hm-hover:var(--hover,#f0f4f8);--hm-sel:var(--sel,#dbeafe);",
    "--hm-sel-line:var(--sel-line,#7aa7e8);--hm-accent:var(--accent,#1f6feb);--hm-on-accent:#ffffff;--hm-warn:var(--warn,#9a6700);--hm-warn-bg:var(--warn-bg,#fff8c5);--hm-warn-text:var(--warn-text,#6b4a00);",
    "--hm-surface:var(--plot-surface,#ffffff);--hm-ink:var(--plot-ink,#191919);--hm-ink2:var(--plot-ink-2,#666666);",
    "--hm-grid:var(--plot-grid,#e7e7e7);--hm-axis:var(--plot-axis,#c2c2c2);--hm-select:var(--plot-select,rgba(37,125,224,0.10));",
    "--hm-select-line:var(--plot-window,#257de0);--hm-halo:rgba(255,255,255,0.85);",
    "display:flex;flex-direction:column;height:100%;min-height:440px;box-sizing:border-box;padding:6px 10px 8px 10px;",
    "font-family:" + FONT + ";font-size:13px;color:var(--hm-fg);background:var(--hm-bg)}",
    "html[data-theme=dark] .hm{--hm-bg:var(--bg,#17191c);--hm-panel:var(--panel,#1d2024);--hm-fg:var(--fg,#e6e8eb);--hm-muted:var(--muted,#a9b2bb);",
    "--hm-line:var(--line,#30353b);--hm-ctl:var(--control-border,#6e7781);--hm-hover:var(--hover,#2a2f35);--hm-sel:var(--sel,#1d3556);",
    "--hm-sel-line:var(--sel-line,#4f8fdb);--hm-accent:var(--accent,#4f8fdb);--hm-on-accent:#0d1117;--hm-warn:var(--warn,#d29922);--hm-warn-bg:var(--warn-bg,#3a2d0b);--hm-warn-text:var(--warn-text,#d29922);",
    "--hm-surface:var(--plot-surface,#17191c);--hm-ink:var(--plot-ink,#e6e8eb);--hm-ink2:var(--plot-ink-2,#a9b2bb);",
    "--hm-grid:var(--plot-grid,#2a2e33);--hm-axis:var(--plot-axis,#41474e);--hm-select:var(--plot-select,rgba(79,143,219,0.18));",
    "--hm-select-line:var(--plot-window,#4f8fdb);--hm-halo:rgba(23,25,28,0.85);color-scheme:dark}",
    ".hm-bar{display:flex;flex-wrap:wrap;gap:5px 12px;align-items:center;margin:0 0 5px 0;font-size:12px}",
    ".hm-bar label{display:inline-flex;gap:4px;align-items:center;white-space:nowrap}",
    ".hm-bar select,.hm-bar input[type=number],.hm-bar input[type=text]{font:12px " + FONT + ";padding:1px 4px;border:1px solid var(--hm-ctl);border-radius:3px;background:var(--hm-bg);color:var(--hm-fg)}",
    ".hm-bar input[type=number]{width:84px}",
    ".hm-bar input.hm-z{width:46px}",
    ".hm-bar input[type=range]{width:120px;accent-color:var(--hm-accent)}",
    ".hm-l{color:var(--hm-muted)}",
    ".hm-g{display:inline-flex;gap:4px;align-items:center;white-space:nowrap}",
    ".hm-seg{display:inline-flex}",
    ".hm-seg button{font:12px/1.4 " + FONT + ";padding:1px 8px;border:1px solid var(--hm-ctl);background:var(--hm-bg);color:var(--hm-fg);cursor:pointer;margin-left:-1px}",
    ".hm-seg button:first-child{border-radius:4px 0 0 4px;margin-left:0}",
    ".hm-seg button:last-child{border-radius:0 4px 4px 0}",
    ".hm-seg button[aria-pressed=true]{background:var(--hm-sel);border-color:var(--hm-sel-line);position:relative}",
    ".hm-btn{font:12px/1.4 " + FONT + ";padding:1px 9px;border:1px solid var(--hm-ctl);border-radius:4px;background:var(--hm-bg);cursor:pointer;color:var(--hm-fg);white-space:nowrap}",
    ".hm-btn:hover,.hm-seg button:hover{background:var(--hm-hover)}",
    ".hm-btn:disabled{opacity:.5;cursor:default}",
    ".hm-btn.hm-primary{background:var(--hm-accent);border-color:var(--hm-accent);color:var(--hm-on-accent)}",
    ".hm-sp{flex:1 1 auto}",
    ".hm-menuwrap{position:relative;display:inline-block}",
    ".hm-menu{position:absolute;right:0;top:100%;z-index:30;background:var(--hm-bg);border:1px solid var(--hm-ctl);border-radius:4px;box-shadow:0 4px 12px rgba(0,0,0,.18);padding:4px 0;min-width:170px}",
    ".hm-menu button{display:block;width:100%;text-align:left;font:12px/1.6 " + FONT + ";padding:2px 12px;border:0;background:none;cursor:pointer;color:var(--hm-fg)}",
    ".hm-menu button:hover{background:var(--hm-hover)}",
    ".hm-cbar{display:inline-flex;flex-direction:column;gap:0;align-items:stretch;font-size:11px;color:var(--hm-muted)}",
    ".hm-cbar canvas{display:block;width:200px;height:18px}",
    ".hm-cbar .hm-cbl{display:flex;justify-content:space-between;line-height:13px;height:13px}",
    ".hm-status{color:var(--hm-muted);font-size:12px;white-space:nowrap}",
    ".hm-status.hm-busy::before{content:'';display:inline-block;width:8px;height:8px;margin-right:5px;border-radius:50%;background:var(--hm-accent);vertical-align:middle;animation:hm-pulse 1s infinite alternate}",
    "@keyframes hm-pulse{from{opacity:.25}to{opacity:1}}",
    ".hm-body{flex:1 1 auto;display:flex;gap:10px;min-height:300px;min-width:0}",
    ".hm-plot{position:relative;flex:1 1 auto;min-width:0;min-height:300px;user-select:none;-webkit-user-select:none;outline:none}",
    ".hm-plot canvas{position:absolute;left:0;top:0;width:100%;height:100%;cursor:crosshair}",
    ".hm-plot.hm-panning canvas{cursor:grabbing}",
    ".hm-msg{position:absolute;left:80px;right:20px;top:38%;text-align:center;color:var(--hm-muted);font-size:13px;pointer-events:none}",
    ".hm-tip{position:absolute;z-index:20;pointer-events:none;background:var(--hm-bg);border:1px solid var(--hm-line);border-radius:4px;padding:3px 8px;font-size:12px;line-height:1.5;box-shadow:0 2px 6px rgba(0,0,0,.14);white-space:nowrap;display:none;color:var(--hm-fg)}",
    ".hm-tip .hm-tk{color:var(--hm-muted)}",
    ".hm-tip .hm-v{font-variant-numeric:tabular-nums}",
    ".hm-legend{flex:0 0 250px;width:250px;display:flex;flex-direction:column;border-left:1px solid var(--hm-line);padding-left:8px;min-height:0;font-size:12px}",
    ".hm-legend h4{margin:2px 0 2px 0;font-size:12px;font-weight:600;color:var(--hm-fg)}",
    ".hm-legend .hm-lhead{display:flex;align-items:center;gap:2px}",
    ".hm-legend h4.hm-apart{margin-top:8px;color:var(--hm-muted);font-weight:500}",
    ".hm-legend ul.hm-apart-list{flex:0 1 auto;max-height:35%}",
    ".hm-legend .hm-lhint{color:var(--hm-muted);margin:0 0 4px 0;line-height:1.4}",
    ".hm-legend ul{list-style:none;margin:0;padding:0;overflow:auto;flex:0 1 auto;min-height:0}",
    ".hm-legend li{display:flex;flex-wrap:wrap;align-items:center;gap:0 5px;padding:2px 3px;border-radius:4px;line-height:1.35}",
    ".hm-legend .hm-below{flex:1 0 100%;box-sizing:border-box;padding-left:37px;font-size:11px;line-height:1.3;color:var(--hm-warn-text)}",
    ".hm-legend .hm-lbelow{color:var(--hm-warn-text);margin:0 0 4px 0;line-height:1.4}",
    ".hm-legend li:hover,.hm-legend li.hm-hl{background:var(--hm-hover)}",
    ".hm-legend li.hm-selrow{box-shadow:inset 0 0 0 1px var(--hm-sel-line)}",
    ".hm-legend li.hm-off .hm-ln{opacity:.55;text-decoration:line-through}",
    ".hm-legend .hm-sw{flex:0 0 auto;width:14px;height:10px;border-radius:2px;border:1px solid transparent;box-sizing:border-box}",
    ".hm-legend .hm-name{flex:1 1 0;min-width:0;display:flex;align-items:center;gap:5px;border:0;background:none;padding:0;font:inherit;color:inherit;cursor:pointer;text-align:left}",
    ".hm-legend .hm-ln{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
    ".hm-legend .hm-lm{color:var(--hm-muted);font-variant-numeric:tabular-nums;white-space:nowrap}",
    ".hm-legend .hm-lp{color:var(--hm-muted);font-variant-numeric:tabular-nums;width:46px;text-align:right;white-space:nowrap}",
    ".hm-thint{color:var(--hm-warn);background:var(--hm-warn-bg);border-radius:3px;padding:0 6px;font-size:12px;display:none;white-space:nowrap}",
    ".hm-legend .hm-empty{color:var(--hm-muted);padding:6px 2px}",
    ".hm-hint{color:var(--hm-muted);font-size:12px;margin:4px 0 0 0}",
    ".hm-note{color:var(--hm-muted);font-size:12px;margin:0 0 4px 0}",
    ".hm-nomsg{color:var(--hm-muted);padding:20px 4px}",
  ].join("\n");
  function ensureCss() {
    if (document.getElementById("lcms-heatmap-css")) return;
    var s = document.createElement("style");
    s.id = "lcms-heatmap-css";
    s.textContent = CSS;
    (document.head || document.documentElement).appendChild(s);
  }

  // ---------------------------------------------------------------- species
  // The result's species ids in colour order: species_order first, then the others by ascending id.
  function speciesIds(bundle) {
    if (!bundle || !bundle.species) return [];
    var seen = {}, ids = [];
    (bundle.species_order || []).forEach(function (k) {
      k = String(k);
      if (bundle.species[k] && !seen[k]) { seen[k] = true; ids.push(k); }
    });
    Object.keys(bundle.species).filter(function (k) { return !seen[k]; }).sort(function (a, b) {
      var x = +a, y = +b;
      if (isFinite(x) && isFinite(y) && x !== y) return x - y;
      return a < b ? -1 : a > b ? 1 : 0;
    }).forEach(function (k) { ids.push(k); });
    return ids;
  }
  function speciesOf(bundle) {
    return speciesIds(bundle).map(function (k) { return bundle.species[k]; })
      .filter(function (s) { return s && s.mass != null && isFinite(s.mass); });
  }
  function percentOf(s) {
    var p = s.percent != null ? s.percent : s.percent_base != null ? s.percent_base : s.percent_merged;
    return p != null && isFinite(p) ? +p : null;
  }
  function stateList(s, carrier) {
    var v = s.view || {};
    if (v.states && v.states.length) {
      return v.states.filter(function (st) { return st && st.mz != null && isFinite(st.mz); })
        .map(function (st) {
          return { z: st.z, mz: +st.mz, lo: isFinite(st.mz_lo) ? +st.mz_lo : null, hi: isFinite(st.mz_hi) ? +st.mz_hi : null, status: st.status || "listed" };
        });
    }
    var out = [];
    (s.charges_listed || []).forEach(function (z) { out.push({ z: z, mz: (s.mass + z * carrier) / Math.abs(z), status: "listed" }); });
    (s.charges_unconfirmed || []).forEach(function (z) { out.push({ z: z, mz: (s.mass + z * carrier) / Math.abs(z), status: "unconfirmed" }); });
    return out;
  }
  // half-width of the species' mass envelope in Da: the comb's isotope span, else a share of the mass
  function envelopeHalf(s) {
    var v = s.view || {};
    var c = (v.comb || []).filter(function (x) { return x && x.isotopes && x.isotopes.length >= 2 && x.z; })[0];
    if (c) {
      var lo = Math.min.apply(null, c.isotopes), hi = Math.max.apply(null, c.isotopes);
      var w = (hi - lo) * Math.abs(c.z) / 2;
      if (w > 0 && isFinite(w)) return w;
    }
    return Math.max(0.5, s.mass * 3e-4);
  }
  // adduct mass shifts the result gives (only then the adduct forms can be drawn): {label: Da}
  function adductShifts(bundle, s) {
    var m = (s && s.adduct_shifts) || (bundle && (bundle.adduct_shifts || bundle.adduct_masses)) || null;
    if (!m || typeof m !== "object") return null;
    var out = {};
    Object.keys(m).forEach(function (k) { var v = +m[k]; if (isFinite(v) && v !== 0) out[k] = v; });
    return Object.keys(out).length ? out : null;
  }

  // ================================================================ the view
  function mount(el, opts) {
    opts = opts || {};
    ensureCss();
    var C = core();
    var S = {
      bundle: opts.bundle || null, runInfo: opts.runInfo || (opts.bundle && opts.bundle.run) || null,
      getMap: opts.getMap || null, excludeSrc: opts.exclude || null,
      kind: "mz", polarity: null, yscale: "linear", iscale: "log", ramp: "gray",
      marks: true, labels: true, adducts: false, hideExcluded: false,
      zmin: 1, zmax: 60, single: false,
      view: { mz: null, neutral: null }, full: { mz: null, neutral: null }, stack: { mz: [], neutral: [] },
      thr: {}, maps: {}, imgs: {}, seq: 0, timer: null, busy: false, lastReqKey: null,
      species: [], colorIdx: {}, pal: { light: [], dark: [] }, hidden: {}, hover: null, selected: null, marksDrawn: [], scene: null,
      drag: null, space: false, clickTimer: null, theme: null, destroyed: false,
      resolution: null, noRun: false, error: null,
      stats: { requests: 0, responses: 0, dropped: 0, draws: 0 },
    };
    var E = {};
    var root = h("div", "hm");
    root.setAttribute("data-heatmap", "");
    el.innerHTML = "";
    el.appendChild(root);

    // ---------------------------------------------------------------- DOM
    function seg(ctl, items, get, set, title) {
      var wrap = h("span", "hm-seg");
      wrap.setAttribute("data-ctl", ctl);
      wrap.setAttribute("role", "group");
      if (title) wrap.title = title;
      items.forEach(function (it) {
        var b = h("button", null, it[1]);
        b.type = "button";
        b.setAttribute("data-value", it[0]);
        b.addEventListener("click", function () { set(it[0]); syncControls(); });
        wrap.appendChild(b);
      });
      wrap.sync = function () {
        Array.prototype.forEach.call(wrap.children, function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-value") === get() ? "true" : "false"); });
      };
      return wrap;
    }
    function check(ctl, text, title, get, set) {
      var lab = h("label");
      var cb = h("input");
      cb.type = "checkbox";
      cb.setAttribute("data-ctl", ctl);
      cb.addEventListener("change", function () { set(cb.checked); });
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(text));
      if (title) lab.title = title;
      lab.sync = function () { cb.checked = !!get(); };
      return lab;
    }
    function button(text, ctl, title, fn, cls) {
      var b = h("button", "hm-btn" + (cls ? " " + cls : ""), text);
      b.type = "button";
      b.setAttribute("data-ctl", ctl);
      if (title) b.title = title;
      b.addEventListener("click", function (ev) { ev.stopPropagation(); fn(b, ev); });
      return b;
    }
    function numberBox(ctl, label, w) {
      var inp = h("input");
      inp.type = "text";
      inp.inputMode = "decimal";
      inp.setAttribute("data-ctl", ctl);
      inp.setAttribute("aria-label", label);
      inp.style.width = (w || 84) + "px";
      inp.addEventListener("keydown", function (e) { e.stopPropagation(); });
      return inp;
    }

    var bar1 = h("div", "hm-bar");
    var kindLab = h("label");
    kindLab.appendChild(h("span", "hm-l", "图类型"));
    E.kind = h("select");
    E.kind.setAttribute("data-ctl", "kind");
    [["mz", KIND_ZH.mz], ["neutral", KIND_ZH.neutral]].forEach(function (o) { var op = h("option", null, o[1]); op.value = o[0]; E.kind.appendChild(op); });
    E.kind.addEventListener("change", function () { setKind(E.kind.value); });
    kindLab.appendChild(E.kind);
    bar1.appendChild(kindLab);
    addHelp(bar1, "heatmap:kind", "图类型", kindLab);
    E.polLab = h("label");
    E.polLab.appendChild(h("span", "hm-l", "极性"));
    E.pol = h("select");
    E.pol.setAttribute("data-ctl", "polarity");
    E.pol.addEventListener("change", function () { setPolarity(+E.pol.value); });
    E.polLab.appendChild(E.pol);
    bar1.appendChild(E.polLab);
    E.polQ = addHelp(bar1, "heatmap:polarity", "极性", E.polLab);
    var yg = h("span", "hm-g");
    yg.appendChild(h("span", "hm-l", "质量轴"));
    E.yscale = seg("yscale", [["linear", "线性"], ["log", "对数"]], function () { return S.yscale; }, setYScale, "质量（m/z 或中性质量）坐标轴");
    yg.appendChild(E.yscale);
    addHelp(yg, "heatmap:yscale", "质量轴");
    bar1.appendChild(yg);
    var ig = h("span", "hm-g");
    ig.appendChild(h("span", "hm-l", "强度"));
    E.iscale = seg("iscale", [["linear", "线性"], ["log", "对数"], ["sqrt", "平方根"]], function () { return S.iscale; },
      function (v) { S.iscale = v; rebuildImage(); drawColorbar(); }, "强度到颜色的标度");
    ig.appendChild(E.iscale);
    addHelp(ig, "heatmap:iscale", "强度标度");
    bar1.appendChild(ig);
    var rg = h("span", "hm-g");
    rg.appendChild(h("span", "hm-l", "色带"));
    E.ramp = seg("ramp", [["gray", "灰度"], ["blue", "蓝"], ["viridis", "蓝绿黄"], ["inferno", "黑红黄"]], function () { return S.ramp; },
      function (v) { S.ramp = v; rebuildImage(); drawColorbar(); },
      "强度色带：灰度、蓝为单一色相（物种颜色在灰度上最醒目）；蓝绿黄、黑红黄为多色相，亮度随强度递增（此时物种标注带一圈底色描边）");
    rg.appendChild(E.ramp);
    addHelp(rg, "heatmap:ramp", "色带");
    bar1.appendChild(rg);
    E.marks = check("marks", "物种标注", "在图上标出结果中的各物种（颜色对应右侧列表）", function () { return S.marks; }, function (v) { S.marks = v; draw(); });
    E.labels = check("labels", "标签", "标注文字（放不下或会压在其他物种框上的标签不画，指针所指或选中的物种除外；m/z 图上电荷状态较多时，只标出指针所指或选中物种的电荷）", function () { return S.labels; }, function (v) { S.labels = v; draw(); });
    E.adducts = check("adducts", "显示加合物形式", "在中性质量图上以虚线框标出加合物形式的位置（结果给出加合物质量时）", function () { return S.adducts; }, function (v) { S.adducts = v; draw(); });
    E.hideEx = check("hide-excluded", "隐藏已排除的离子", "不画已从 TIC 中排除的背景离子（m/z 窗口）", function () { return S.hideExcluded; }, function (v) { S.hideExcluded = v; scheduleMap(0); });
    bar1.appendChild(E.marks);
    bar1.appendChild(E.labels);
    addHelp(bar1, "heatmap:marks", "物种标注 / 标签", [E.marks, E.labels]);
    bar1.appendChild(E.adducts);
    E.adductsQ = addHelp(bar1, "heatmap:adducts", "显示加合物形式", E.adducts);
    bar1.appendChild(E.hideEx);
    E.hideExQ = addHelp(bar1, "heatmap:hide-excluded", "隐藏已排除的离子", E.hideEx);
    E.zg = h("span", "hm-g");
    E.zg.appendChild(h("span", "hm-l", "电荷 z"));
    E.zmin = numberBox("zmin", "最小电荷", 40);
    E.zmax = numberBox("zmax", "最大电荷", 40);
    E.zg.appendChild(E.zmin);
    E.zg.appendChild(h("span", "hm-l", "–"));
    E.zg.appendChild(E.zmax);
    E.single = check("single", "无多电荷证据的峰按 z = 1", "电荷范围含 1 时：没有多电荷证据的峰按单电荷画出", function () { return S.single; }, function (v) { S.single = v; scheduleMap(0); });
    E.zg.appendChild(E.single);
    addHelp(E.zg, "heatmap:charge", "电荷 z 范围");
    function zChanged() {
      var a = parseInt(E.zmin.value, 10), b = parseInt(E.zmax.value, 10);
      if (!(a >= 1)) a = 1;
      if (!(b >= 1)) b = a;
      if (b < a) { var t = a; a = b; b = t; }
      S.zmin = clamp(a, 1, 400); S.zmax = clamp(b, 1, 400);
      syncControls();
      fullNeutral(true);
      scheduleMap(0);
    }
    E.zmin.addEventListener("change", zChanged);
    E.zmax.addEventListener("change", zChanged);
    bar1.appendChild(E.zg);
    bar1.appendChild(h("span", "hm-sp"));
    E.back = button("后退", "back", "回到上一个缩放范围", function () { back(); });
    E.reset = button("全图", "reset", "显示全部范围（也可双击图）", function () { fullView(); });
    bar1.appendChild(E.back);
    bar1.appendChild(E.reset);
    var mw = h("span", "hm-menuwrap");
    E.save = button("保存图片 ▾", "save-image", EXPORT_TIP, function () { toggleMenu(); });
    mw.appendChild(E.save);
    E.menuWrap = mw;
    bar1.appendChild(mw);
    E.csv = button("导出数据", "export-csv", "导出当前视图的格子数据（CSV 矩阵）", function () { exportFile("csv"); });
    bar1.appendChild(E.csv);
    addHelp(bar1, "heatmap:export", "保存二维图 / 导出数据", [E.save, E.csv]);
    root.appendChild(bar1);

    var bar2 = h("div", "hm-bar");
    function thrGroup(which, label, title) {
      var g = h("span", "hm-g");
      g.title = title;
      g.appendChild(h("span", "hm-l", label));
      var sl = h("input");
      sl.type = "range"; sl.min = "0"; sl.max = "1000"; sl.step = "1";
      sl.setAttribute("data-ctl", which + "-slider");
      sl.setAttribute("aria-label", label);
      var nb = numberBox(which, label + "（绝对强度）", 78);
      sl.addEventListener("input", function () { setThreshold(which, sliderValue(+sl.value), "slider-" + which); });
      nb.addEventListener("change", function () {
        var v = parseFloat(String(nb.value).replace(/[,，\s]/g, ""));
        if (isFinite(v) && v >= 0) setThreshold(which, v, "box"); else syncThresholds();
      });
      g.appendChild(sl);
      g.appendChild(nb);
      addHelp(g, "heatmap:" + which, label);
      E[which + "Slider"] = sl;
      E[which + "Box"] = nb;
      return g;
    }
    bar2.appendChild(thrGroup("floor", "显示阈值", "强度不高于此值的格子不画（绝对强度，缩放后保持不变）"));
    bar2.appendChild(thrGroup("ceiling", "饱和阈值", "强度不低于此值的格子画成最深的颜色（绝对强度）"));
    E.auto = button("自动", "auto", "按当前视图重算：显示阈值 ≈ 非零格子的中位数（中性质量图取第 90 百分位，但不高于最强格子的千分之一），饱和阈值 ≈ 第 99.5 百分位", function () { autoThresholds(); });
    bar2.appendChild(E.auto);
    var cb = h("span", "hm-cbar");
    cb.title = "色标：横轴为当前图中非零格子的强度范围（对数刻度，从最弱到最强的非零格子；不到最强格子 10⁻¹⁰ 的浮点残差不计入）；两条竖线为显示阈值与饱和阈值";
    E.cbar = h("canvas");
    E.cbar.setAttribute("data-ctl", "colorbar");
    cb.appendChild(E.cbar);
    var cbl = h("span", "hm-cbl");
    E.cbMin = h("span", null, "");
    E.cbMax = h("span", null, "");
    cbl.appendChild(E.cbMin);
    cbl.appendChild(E.cbMax);
    cb.appendChild(cbl);
    bar2.appendChild(cb);
    E.thint = h("span", "hm-thint");
    E.thint.setAttribute("data-role", "threshold-hint");
    bar2.appendChild(E.thint);
    root.appendChild(bar2);

    var bar3 = h("div", "hm-bar");
    var tr = h("span", "hm-g");
    tr.appendChild(h("span", "hm-l", "时间 从"));
    E.t0 = numberBox("t0", "时间起点（min）", 64);
    tr.appendChild(E.t0);
    tr.appendChild(h("span", "hm-l", "到"));
    E.t1 = numberBox("t1", "时间终点（min）", 64);
    tr.appendChild(E.t1);
    tr.appendChild(h("span", "hm-l", "min"));
    bar3.appendChild(tr);
    var mr = h("span", "hm-g");
    E.yLabel = h("span", "hm-l", "m/z 从");
    mr.appendChild(E.yLabel);
    E.y0 = numberBox("y0", "质量起点", 80);
    mr.appendChild(E.y0);
    mr.appendChild(h("span", "hm-l", "到"));
    E.y1 = numberBox("y1", "质量终点", 80);
    mr.appendChild(E.y1);
    E.yUnit = h("span", "hm-l", "");
    mr.appendChild(E.yUnit);
    bar3.appendChild(mr);
    E.apply = button("应用", "apply", "按输入的范围显示", function () { applyRange(); }, "hm-primary");
    bar3.appendChild(E.apply);
    addHelp(bar3, "heatmap:range", "时间 / 质量范围", [tr, mr, E.apply]);
    [E.t0, E.t1, E.y0, E.y1].forEach(function (inp) { inp.addEventListener("keydown", function (e) { if (e.key === "Enter") applyRange(); }); });
    E.status = h("span", "hm-status");
    E.status.setAttribute("data-role", "status");
    bar3.appendChild(E.status);
    root.appendChild(bar3);

    E.note = h("div", "hm-note", NEUTRAL_NOTE);
    root.appendChild(E.note);
    E.noRun = h("div", "hm-nomsg", NO_RUN);
    root.appendChild(E.noRun);

    var body = h("div", "hm-body");
    E.plot = h("div", "hm-plot");
    E.plot.tabIndex = 0;
    E.canvas = h("canvas");
    E.canvas.setAttribute("data-role", "map");
    E.canvas.setAttribute("aria-label", "二维图");
    E.plot.appendChild(E.canvas);
    E.msg = h("div", "hm-msg");
    E.plot.appendChild(E.msg);
    E.tip = h("div", "hm-tip");
    E.plot.appendChild(E.tip);
    body.appendChild(E.plot);
    E.legend = h("aside", "hm-legend");
    E.legend.setAttribute("data-role", "legend");
    body.appendChild(E.legend);
    root.appendChild(body);
    E.hint = h("div", "hm-hint", HINT);
    root.appendChild(E.hint);
    E.bars = [bar1, bar2, bar3];
    E.body = body;

    // ---------------------------------------------------------------- theme
    function readTheme() {
      var dark = document.documentElement.getAttribute("data-theme") === "dark";
      var base = dark ? THEME_DARK : THEME_LIGHT;
      var cs;
      try { cs = getComputedStyle(root); } catch (e) { cs = null; }
      function tok(name, fb) {
        var v = cs ? String(cs.getPropertyValue(name) || "").trim() : "";
        return v || fb;
      }
      var t = {
        name: base.name, surface: tok("--hm-surface", base.surface), ink: tok("--hm-ink", base.ink), ink2: tok("--hm-ink2", base.ink2),
        grid: tok("--hm-grid", base.grid), axis: tok("--hm-axis", base.axis), select: tok("--hm-select", base.select),
        selectLine: tok("--hm-select-line", base.selectLine), halo: tok("--hm-halo", base.halo),
      };
      return t;
    }
    function setTheme() {
      S.theme = readTheme();
      S.imgs = {};
      rebuildImage();
      drawColorbar();
      renderLegend();
    }
    var themeObs = null;
    if (typeof MutationObserver === "function") {
      themeObs = new MutationObserver(function () { setTheme(); });
      themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    }

    // ---------------------------------------------------------------- run facts
    function runInfo() { return S.runInfo || (S.bundle && S.bundle.run) || null; }
    function runName() { var r = runInfo(); return (r && r.name) || "run"; }
    function methodYaml() { return S.bundle && S.bundle.method && S.bundle.method.yaml || ""; }
    function polarities() {
      var r = runInfo(), out = [];
      ((r && r.polarities) || []).forEach(function (p) { p = polOf(p); if (p && out.indexOf(p) < 0) out.push(p); });
      if (!out.length) {
        var w = polOf(yamlWord(methodYaml(), "polarity"));
        out.push(w || 1);
      }
      return out;
    }
    // the method's charge carrier where it applies to the polarity shown (m/z = M / z + it)
    function carrier() {
      var sign = S.polarity === -1 ? -1 : 1;
      var c = yamlWord(methodYaml(), "charge_carrier");
      var mass = { NH4: 18.03382555, Na: 22.9892207, K: 38.96315791, Li: 7.01545486,
                   Cl: 34.96940126, formate: 44.99820285, acetate: 59.01385292 }[c];
      var cpol = { NH4: 1, Na: 1, K: 1, Li: 1, Cl: -1, formate: -1, acetate: -1 }[c];
      return mass != null && cpol === sign ? mass : PROTON * sign;
    }
    function rtRange() {
      var r = runInfo();
      var rr = r && r.rt_range;
      if (rr && isFinite(rr[0]) && isFinite(rr[1]) && rr[1] > rr[0]) return [+rr[0], +rr[1]];
      return [0, 10];
    }
    function mzRange() {
      var r = runInfo();
      var mr = r && r.mz_range;
      if (mr && isFinite(mr[0]) && isFinite(mr[1]) && mr[1] > mr[0]) return [Math.max(1e-3, +mr[0]), +mr[1]];
      return [100, 3000];
    }
    function methodCharges() {
      var cr = yamlRange(methodYaml(), "charge_range");
      if (cr && cr[0] >= 1 && cr[1] >= cr[0]) return [Math.round(cr[0]), Math.round(cr[1])];
      return [1, 60];
    }
    function fullMz() { var t = rtRange(), m = mzRange(); return { t0: t[0], t1: t[1], y0: m[0], y1: m[1] }; }
    function fullNeutral(keepView) {
      var t = rtRange(), m = mzRange(), c = carrier();
      var lo = Math.max(1, (m[0] - c) * S.zmin), hi = Math.max(lo * 1.01, (m[1] - c) * S.zmax);
      var mr = yamlRange(methodYaml(), "mass_range");
      if (mr && mr[0] != null && mr[1] != null && mr[1] > mr[0]) { lo = Math.max(lo, mr[0]); hi = Math.min(hi, mr[1]); }
      if (!(hi > lo)) { lo = Math.max(1, (m[0] - c) * S.zmin); hi = (m[1] - c) * S.zmax; }
      S.full.neutral = { t0: t[0], t1: t[1], y0: lo, y1: hi };
      if (keepView && S.view.neutral) S.view.neutral = clampView(S.view.neutral, S.full.neutral);
      return S.full.neutral;
    }
    function speciesSpanView() {
      var sp = visibleSpecies();
      var f = S.full.neutral;
      if (!sp.length) return Object.assign({}, f);
      var lo = Infinity, hi = -Infinity;
      sp.forEach(function (s) { lo = Math.min(lo, s.mass); hi = Math.max(hi, s.mass); });
      var v = { t0: f.t0, t1: f.t1, y0: Math.max(f.y0, lo * 0.6), y1: Math.min(f.y1, hi * 1.4) };
      if (!(v.y1 > v.y0)) return Object.assign({}, f);
      return v;
    }

    // ---------------------------------------------------------------- species and their colours
    function polSpecies() {
      return S.species.filter(function (s) { var p = polOf(s.polarity); return p == null || S.polarity == null || p === S.polarity; });
    }
    function visibleSpecies() { return polSpecies().filter(function (s) { return !S.hidden[s.id]; }); }
    // every species its own colour: index = place in speciesIds (species_order, then ascending id),
    // so a species keeps its colour across zoom, polarity, hiding others and theme changes
    function computeColors() {
      var ids = speciesIds(S.bundle), idx = {};
      ids.forEach(function (k, i) { idx[k] = i; });
      S.colorIdx = idx;
      var C2 = core();
      S.pal = C2 && C2.speciesColors ? C2.speciesColors(Math.max(1, ids.length)) : { light: FALLBACK_PALETTE.light, dark: FALLBACK_PALETTE.dark };
    }
    function colorIndex(id) { var i = S.colorIdx[String(id)]; return i == null ? null : i; }
    function speciesColor(id, theme) {
      var t = theme || S.theme || THEME_LIGHT;
      var list = t.name === "dark" ? S.pal.dark : S.pal.light, i = colorIndex(id);
      if (i == null || !list.length) return t.ink2;
      return list[i % list.length];
    }
    function multiHue() { return !!(C && C.isMultiHue && C.isMultiHue(S.ramp)); }
    function setSpecies(bundle) {
      var same = S.bundle && bundle && S.bundle.run && bundle.run && S.bundle.run.name === bundle.run.name;
      S.bundle = bundle || null;
      // the processed run's facts (the polarity may only be stated at processing): new maps
      if (bundle && bundle.run) {
        S.runInfo = bundle.run;
        var pols = polarities();
        if (S.polarity == null || pols.indexOf(S.polarity) < 0) S.polarity = pols[0];
        S.maps = {}; S.imgs = {};
      }
      S.species = speciesOf(bundle);
      computeColors();
      var ids = {};
      S.species.forEach(function (s) { ids[s.id] = true; });
      if (!same) S.hidden = {};
      if (S.selected != null && !ids[S.selected]) S.selected = null;
      if (bundle) { var mc = methodCharges(); S.zmin = mc[0]; S.zmax = mc[1]; }
      if (bundle && bundle.run && (S.noRun || !S.view.mz)) { start(); return; }
      if (bundle && bundle.run) {
        S.full.mz = fullMz();
        fullNeutral(false);
        S.view.mz = S.view.mz ? clampView(S.view.mz, S.full.mz) : Object.assign({}, S.full.mz);
        S.view.neutral = S.view.neutral && same ? clampView(S.view.neutral, S.full.neutral) : clampView(speciesSpanView(), S.full.neutral);
        S.stack = { mz: [], neutral: [] };
      } else {
        fullNeutral(true);
      }
      syncControls();
      renderLegend();
      draw();
      if (bundle && bundle.run) scheduleMap(0);
    }

    // ---------------------------------------------------------------- legend
    // the legend lists the species of the results table (heading count = the table's), then, under
    // their own heading, the species the table does not list on their own (in_table false: adduct
    // forms marked apart, species below the listing limit), which the map marks all the same
    function renderLegend() {
      var L = E.legend;
      L.innerHTML = "";
      var all = polSpecies();
      var sp = all.filter(function (s) { return s.in_table !== false; });
      var apart = all.filter(function (s) { return s.in_table === false; });
      // the heading and its "?" side by side (the "?" outside the heading)
      var lh = L.appendChild(h("div", "hm-lhead"));
      lh.appendChild(h("h4", null, "物种（" + sp.length + "）"));
      addHelp(lh, "heatmap:legend", "物种列表", L);
      if (!all.length) {
        L.appendChild(h("div", "hm-empty", S.bundle ? "该极性没有物种结果。" : "没有物种结果。处理后，这里列出各物种并在图上用颜色标注。"));
        return;
      }
      L.appendChild(h("div", "hm-lhint", "每个物种一种颜色（按结果表的顺序，缩放、隐藏其他物种、切换主题时不变）。勾选 = 显示/隐藏；单击名称 = 选中；双击 = 放大到该物种"));
      // how many species show empty boxes at the display threshold: said here, in the legend,
      // whose width is fixed, so that the plot keeps its size (a longer note above the map would
      // shrink it and fetch the map again)
      E.belowNote = h("div", "hm-lbelow", S.below ? belowNote(S.below.n, S.below.nz, S.kind) : "");
      E.belowNote.setAttribute("data-role", "below-note");
      E.belowNote.hidden = !(S.below && S.below.n);
      L.appendChild(E.belowNote);
      L.appendChild(legendList(sp));
      if (apart.length) {
        var hd = h("h4", "hm-apart", "未单独列出（" + apart.length + "）");
        hd.title = "结果表不单独列出的物种（单独标出的加合物形式或低于列表下限的物种），图上照样标出";
        L.appendChild(hd);
        var ua = legendList(apart);
        ua.className = "hm-apart-list";
        L.appendChild(ua);
      }
    }
    function legendList(sp) {
      var ul = h("ul");
      sp.forEach(function (s) {
        var li = h("li");
        li.setAttribute("data-species", String(s.id));
        if (S.hidden[s.id]) li.className = "hm-off";
        if (S.hover === s.id) li.classList.add("hm-hl");
        if (S.selected === s.id) li.classList.add("hm-selrow");
        var cb = h("input");
        cb.type = "checkbox";
        cb.checked = !S.hidden[s.id];
        cb.setAttribute("aria-label", "显示 " + (s.name || ""));
        cb.addEventListener("change", function () { if (cb.checked) delete S.hidden[s.id]; else S.hidden[s.id] = true; renderLegend(); draw(); });
        li.appendChild(cb);
        var b = h("button", "hm-name");
        b.type = "button";
        var ci = colorIndex(s.id);
        b.title = (s.name || "") + " · " + fmtMass(s.mass) + " Da" + (s.mass_type ? "（" + (s.mass_type === "mono" ? "单同位素" : "平均") + "质量）" : "") +
          "\n颜色 " + (ci == null ? "—" : ci + 1) + " · 单击选中，双击放大到该物种";
        var sw = h("span", "hm-sw");
        sw.setAttribute("data-color", ci == null ? "" : String(ci + 1));
        sw.style.background = speciesColor(s.id);
        b.appendChild(sw);
        b.appendChild(h("span", "hm-ln", s.name || ("#" + s.id)));
        b.appendChild(h("span", "hm-lm", fmtMass(s.mass)));
        b.addEventListener("click", function () { selectSpecies(s.id, true); });
        b.addEventListener("dblclick", function () { focus({ species_id: s.id }); });
        li.appendChild(b);
        var p = percentOf(s);
        li.appendChild(h("span", "hm-lp", p == null ? "—" : (p >= 0.1 ? p.toFixed(1) : p.toFixed(2)) + "%"));
        var tag = h("span", "hm-below", BELOW_TAG);
        tag.setAttribute("data-role", "below-floor");
        tag.title = belowTip(!!(S.below && S.below.zero[s.id]), S.kind);
        tag.hidden = !(S.below && S.below.ids[s.id]);
        li.appendChild(tag);
        li.addEventListener("mouseenter", function () { setHover(s.id); });
        li.addEventListener("mouseleave", function () { setHover(null); });
        ul.appendChild(li);
      });
      return ul;
    }
    function selectSpecies(id, emit) {
      var changed = S.selected !== id;
      S.selected = id;
      renderLegend();
      draw();
      if (emit && changed && LCMS.bus) LCMS.bus.emit("species:select", { species_id: id, id: id, source: "heatmap" });
    }
    function setHover(id) {
      if (S.hover === id) return;
      S.hover = id;
      Array.prototype.forEach.call(E.legend.querySelectorAll("li[data-species]"), function (li) {
        li.classList.toggle("hm-hl", id != null && li.getAttribute("data-species") === String(id));
      });
      draw();
    }

    // ---------------------------------------------------------------- geometry
    var M = { left: 66, right: 12, top: 10, bottom: 40 };
    function geom() {
      var w = Math.max(200, E.plot.clientWidth || 600), hh = Math.max(200, E.plot.clientHeight || 400);
      return { width: w, height: hh, left: M.left, top: M.top, pw: w - M.left - M.right, ph: hh - M.top - M.bottom };
    }
    function Yf(v, log) { return log ? Math.log(v) : v; }
    function toPx(g, v) {
      var log = S.yscale === "log";
      var Y0 = Yf(v.y0, log), Y1 = Yf(v.y1, log);
      return {
        x: function (t) { return g.left + (t - v.t0) / (v.t1 - v.t0) * g.pw; },
        y: function (y) { return g.top + g.ph - (Yf(y, log) - Y0) / (Y1 - Y0) * g.ph; },
        t: function (px) { return v.t0 + (px - g.left) / g.pw * (v.t1 - v.t0); },
        v: function (py) { var f = (g.top + g.ph - py) / g.ph; var Y = Y0 + f * (Y1 - Y0); return log ? Math.exp(Y) : Y; },
      };
    }
    function curView() { return S.view[S.kind]; }
    function minSpan(kind) { return kind === "mz" ? 0.02 : 1; }
    function clampView(v, f) {
      var o = { t0: v.t0, t1: v.t1, y0: v.y0, y1: v.y1 };
      var ts = Math.min(f.t1 - f.t0, Math.max(o.t1 - o.t0, 1e-3));
      if (o.t1 - o.t0 !== ts) { var tc = (o.t0 + o.t1) / 2; o.t0 = tc - ts / 2; o.t1 = tc + ts / 2; }
      if (o.t0 < f.t0) { o.t1 += f.t0 - o.t0; o.t0 = f.t0; }
      if (o.t1 > f.t1) { o.t0 -= o.t1 - f.t1; o.t1 = f.t1; }
      var log = S.yscale === "log";
      if (log) {
        var l0 = Math.log(Math.max(o.y0, 1e-6)), l1 = Math.log(Math.max(o.y1, 2e-6)), F0 = Math.log(f.y0), F1 = Math.log(f.y1);
        var ls = Math.min(F1 - F0, Math.max(l1 - l0, 1e-5));
        if (l1 - l0 !== ls) { var lc = (l0 + l1) / 2; l0 = lc - ls / 2; l1 = lc + ls / 2; }
        if (l0 < F0) { l1 += F0 - l0; l0 = F0; }
        if (l1 > F1) { l0 -= l1 - F1; l1 = F1; }
        o.y0 = Math.exp(l0); o.y1 = Math.exp(l1);
      } else {
        var ys = Math.min(f.y1 - f.y0, Math.max(o.y1 - o.y0, minSpan(S.kind) * 0.01));
        if (o.y1 - o.y0 !== ys) { var yc = (o.y0 + o.y1) / 2; o.y0 = yc - ys / 2; o.y1 = yc + ys / 2; }
        if (o.y0 < f.y0) { o.y1 += f.y0 - o.y0; o.y0 = f.y0; }
        if (o.y1 > f.y1) { o.y0 -= o.y1 - f.y1; o.y1 = f.y1; }
      }
      return o;
    }
    function setView(v, push) {
      var f = S.full[S.kind];
      if (!f) return;
      var cur = S.view[S.kind];
      if (push && cur) {
        var st = S.stack[S.kind];
        st.push(Object.assign({}, cur));
        if (st.length > 100) st.shift();
      }
      S.view[S.kind] = clampView(v, f);
      syncRange();
      draw();
      scheduleMap();
    }
    function back() {
      var st = S.stack[S.kind];
      if (!st.length) return;
      S.view[S.kind] = clampView(st.pop(), S.full[S.kind]);
      syncRange();
      draw();
      scheduleMap();
    }
    function fullView() { setView(Object.assign({}, S.full[S.kind]), true); }

    // ---------------------------------------------------------------- maps
    function exclusions() {
      var src = S.excludeSrc;
      var w = typeof src === "function" ? src(S.polarity) : src;
      return Array.isArray(w) && w.length ? w : null;
    }
    function mapKey() { return S.kind + "|" + S.polarity; }
    function resolution(g) {
      var dpr = window.devicePixelRatio || 1;
      if (S.resolution) return S.resolution;
      if (S.kind === "mz") return { nx: clamp(Math.round(g.pw * dpr), 40, 2000), ny: clamp(Math.round(g.ph * dpr), 40, 1400) };
      return { nx: clamp(Math.round(g.pw), 40, 800), ny: clamp(Math.round(g.ph * dpr), 40, 1000) };
    }
    function buildReq() {
      var v = curView(), g = geom(), r = resolution(g);
      var req = { kind: S.kind, polarity: S.polarity, t0: v.t0, t1: v.t1, y0: v.y0, y1: v.y1, nx: r.nx, ny: r.ny, yscale: S.yscale, agg: "sum" };
      if (S.kind === "neutral") {
        req.zmin = S.zmin; req.zmax = S.zmax; req.carrier = carrier(); req.evidenceFloor = 0.05; req.singleCharge = !!S.single;
      }
      var ex = exclusions();
      if (ex && S.hideExcluded) req.exclude = ex.map(function (w) { return { lo: +w.lo, hi: +w.hi }; });
      return req;
    }
    function scheduleMap(delay) {
      if (S.destroyed || S.noRun || !S.view[S.kind]) return;
      clearTimeout(S.timer);
      S.timer = setTimeout(requestMap, delay == null ? 120 : delay);
      busy(true);
    }
    function requestMap() {
      if (S.destroyed || !S.getMap || !S.view[S.kind]) return;
      var req = buildReq();
      var id = ++S.seq;
      req.id = id;
      S.stats.requests++;
      busy(true);
      var p;
      try { p = Promise.resolve(S.getMap(req)); } catch (e) { p = Promise.reject(e); }
      p.then(function (map) {
        if (S.destroyed) return;
        S.stats.responses++;
        if (id !== S.seq) { S.stats.dropped++; return; }   // a newer view was asked for
        if (!map || !map.grid) throw new Error("empty map");
        S.error = null;
        S.maps[map.kind + "|" + (map.polarity == null ? S.polarity : map.polarity)] = map;
        initThresholds(map);
        rebuildImage();
        busy(false);
        status(map);
        syncThresholds();
        drawColorbar();
      }).catch(function (err) {
        if (S.destroyed || id !== S.seq) return;
        busy(false);
        if (err && err.code === "E_INPUT") { showNoRun(true); return; }
        S.error = (err && (err.message_zh || err.message)) || String(err);
        E.status.textContent = "计算失败：" + S.error;
        draw();
      });
    }
    function busy(on) {
      S.busy = on;
      E.status.classList.toggle("hm-busy", !!on);
      if (on) E.status.textContent = "正在计算…";
    }
    function status(map) {
      var t = (map.kind === "mz" ? "m/z 图" : "中性质量图") + " " + map.nx + " × " + map.ny + " 格 · " + map.scans_used + " 次扫描 · " + Math.round(map.ms || 0) + " ms";
      if (map.kind === "neutral" && map.coarsened) t += " · 为保持速度已降低分辨率（ln 步长 " + (map.step ? map.step.toExponential(1) : "—") + "，" + map.groups + " 个时间组）";
      if (map.excluded_windows) t += " · 已隐藏 " + map.excluded_windows + " 个排除窗口";
      E.status.textContent = t;
    }
    function curMap() { return S.maps[mapKey()] || null; }
    function thrKey() { return mapKey(); }
    function thr() { return S.thr[thrKey()] || (S.thr[thrKey()] = { floor: null, ceiling: null }); }
    // automatic thresholds of a map: display threshold = median of the non-zero cells (m/z map) or
    // their 90th percentile (neutral map: most of its weak cells are noise peaks given some charge,
    // scattered over masses where nothing elutes), there at most a thousandth of the strongest
    // cell: where one species is far stronger than the rest, the 90th percentile lies above the
    // minor species' cells and would hide them; saturation threshold = 99.5th percentile
    var NEUTRAL_FLOOR_OF_MAX = 1e-3;
    function autoValues(map) {
      var floor = map.p50 || 0;
      if (map.kind === "neutral") {
        floor = map.p90 || map.p75 || map.p50 || 0;
        if (map.max > 0 && floor > NEUTRAL_FLOOR_OF_MAX * map.max) floor = NEUTRAL_FLOOR_OF_MAX * map.max;
      }
      var ceiling = map.p995 > floor ? map.p995 : (map.max > floor ? map.max : floor * 1.01 || 1);
      return { floor: floor, ceiling: ceiling };
    }
    function initThresholds(map) {
      var t = thr();
      if (t.floor == null || t.ceiling == null) {
        var a = autoValues(map);
        t.floor = a.floor; t.ceiling = a.ceiling;
      }
    }
    function autoThresholds() {
      var map = curMap();
      if (!map) return;
      var t = thr(), a = autoValues(map);
      t.floor = a.floor; t.ceiling = a.ceiling;
      thrHint("");
      syncThresholds();
      rebuildImage();
      drawColorbar();
    }
    // range of the threshold sliders and the colour bar: from the smallest to the largest non-zero
    // cell of the current map, leaving out cells under 1e-10 of the strongest one. Those are
    // floating-point residue of the sums (about 1e-14 where terms cancel), not signal, and would
    // put a meaningless value at the low end. Weak real cells (a millionth of the strongest one
    // and less) stay in the range. The cells left out are still drawn when a display threshold
    // under them is typed in.
    var RESIDUE_OF_MAX = 1e-10;
    var rangeLowOf = typeof WeakMap === "function" ? new WeakMap() : null;
    function rangeLow(map) {
      var cut = RESIDUE_OF_MAX * map.max;
      if (map.min >= cut) return map.min;
      var lo = rangeLowOf ? rangeLowOf.get(map) : undefined;
      if (lo !== undefined) return lo;
      lo = Infinity;
      var g = map.grid, n = g ? g.length : 0;
      for (var i = 0; i < n; i++) { var v = g[i]; if (v >= cut && v < lo) lo = v; }
      if (!isFinite(lo)) lo = cut;
      if (rangeLowOf) rangeLowOf.set(map, lo);
      return lo;
    }
    function sliderRange() {
      var map = curMap();
      var hi = map && map.max > 0 ? map.max : 10;
      var lo = map && map.min > 0 ? (map.max > 0 ? rangeLow(map) : map.min) : 1;
      if (!(hi > lo)) hi = lo * 10;
      return [Math.log(lo), Math.log(hi)];
    }
    function sliderValue(s) { var r = sliderRange(); return Math.exp(r[0] + s / 1000 * (r[1] - r[0])); }
    function sliderPos(v) { var r = sliderRange(); return v > 0 ? clamp(Math.round((Math.log(v) - r[0]) / (r[1] - r[0]) * 1000), 0, 1000) : 0; }
    // the display threshold stays below the saturation threshold: a value past the other one moves
    // the other one (x2 or /2) and says so
    function setThreshold(which, v, from) {
      var t = thr();
      v = Number(v.toPrecision(3));
      if (which === "ceiling" && !(v > 0)) { thrHint("饱和阈值必须大于 0。"); syncThresholds(); return; }
      var hint = "";
      if (which === "floor" && t.ceiling != null && v >= t.ceiling) {
        t.ceiling = Number((Math.max(v, 1e-12) * 2).toPrecision(3));
        hint = "显示阈值须低于饱和阈值：已把饱和阈值调为 " + fmtI(t.ceiling) + "。";
      } else if (which === "ceiling" && t.floor != null && v <= t.floor) {
        t.floor = Number((v / 2).toPrecision(3));
        hint = "饱和阈值须高于显示阈值：已把显示阈值调为 " + fmtI(t.floor) + "。";
      }
      t[which] = v;
      thrHint(hint);
      syncThresholds(from);
      rebuildImage();
      drawColorbar();
    }
    var hintTimer = null;
    function thrHint(text) {
      clearTimeout(hintTimer);
      E.thint.textContent = text || "";
      E.thint.style.display = text ? "inline-block" : "none";
      if (text) hintTimer = setTimeout(function () { E.thint.style.display = "none"; }, 8000);
    }
    function syncThresholds(from) {
      var t = thr();
      ["floor", "ceiling"].forEach(function (w) {
        if (from !== "slider-" + w) E[w + "Slider"].value = String(sliderPos(t[w]));
        E[w + "Box"].value = t[w] == null ? "" : fmtI(t[w]);
      });
    }

    function rebuildImage() {
      var map = curMap();
      if (!map || !C) { draw(); return; }
      var t = thr();
      if (t.floor == null) initThresholds(map);
      S.imgs[mapKey()] = makeImage(map, S.theme || readTheme());
      draw();
    }
    function makeImage(map, theme) {
      var t = thr();
      var rgba = C.colorize(map.grid, map.nx, map.ny, { scale: S.iscale, floor: t.floor, ceiling: t.ceiling, ramp: S.ramp, theme: theme.name });
      var c = document.createElement("canvas");
      c.width = map.nx; c.height = map.ny;
      var ctx = c.getContext("2d");
      ctx.putImageData(new ImageData(rgba, map.nx, map.ny), 0, 0);
      return c;
    }

    // ---------------------------------------------------------------- drawing
    function sizeCanvas() {
      var g = geom(), dpr = window.devicePixelRatio || 1;
      var w = Math.round(g.width * dpr), hh = Math.round(g.height * dpr);
      if (E.canvas.width !== w || E.canvas.height !== hh) { E.canvas.width = w; E.canvas.height = hh; }
      return g;
    }
    function draw() {
      if (S.destroyed) return;
      if (!S.theme) S.theme = readTheme();
      var g = sizeCanvas(), T = S.theme, dpr = window.devicePixelRatio || 1;
      var ctx = E.canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, g.width, g.height);
      ctx.fillStyle = T.surface;
      ctx.fillRect(0, 0, g.width, g.height);
      S.stats.draws++;
      var v = curView();
      if (!v) { E.msg.textContent = ""; return; }
      var P = toPx(g, v);
      var map = curMap(), img = S.imgs[mapKey()];
      ctx.save();
      ctx.beginPath();
      ctx.rect(g.left, g.top, g.pw, g.ph);
      ctx.clip();
      if (map && img && map.yscale === S.yscale) {
        ctx.imageSmoothingEnabled = false;
        var x0 = P.x(map.t0), x1 = P.x(map.t1), yTop = P.y(map.y1), yBot = P.y(map.y0);
        ctx.drawImage(img, x0, yTop, x1 - x0, yBot - yTop);
      }
      ctx.restore();
      var msg = "";
      if (S.error) msg = "计算失败：" + S.error;
      else if (map && map.yscale === S.yscale) {
        if (!map.scans_used) msg = "所选极性（" + polZh(S.polarity) + "）没有扫描。";
        else if (!(map.max > 0)) msg = "当前范围内没有信号。";
      } else if (S.busy) msg = "正在计算…";
      E.msg.textContent = msg;
      drawAxes(ctx, g, v, P, T);
      S.marksDrawn = [];
      S.scene = null;
      if (S.marks) drawMarks(ctx, g, v, P, T, S.marksDrawn);
      syncBelow();
      if (S.drag && S.drag.mode === "box") {
        var d = S.drag;
        var bx0 = Math.min(d.x0, d.x1), by0 = Math.min(d.y0, d.y1), bw = Math.abs(d.x1 - d.x0), bh = Math.abs(d.y1 - d.y0);
        ctx.fillStyle = T.select;
        ctx.fillRect(bx0, by0, bw, bh);
        ctx.strokeStyle = T.selectLine;
        ctx.lineWidth = 1;
        ctx.strokeRect(bx0 + 0.5, by0 + 0.5, bw, bh);
      }
    }
    function axisTicks(v) {
      var xt = ticksLinear(v.t0, v.t1, 8);
      var yt = S.yscale === "log" ? ticksLog(v.y0, v.y1, 7) : ticksLinear(v.y0, v.y1, 7);
      var xs = xt.length > 1 ? xt[1] - xt[0] : 1;
      var ys = S.yscale === "log" ? (yt.length > 1 ? Math.min.apply(null, yt.slice(1).map(function (t, i) { return t - yt[i]; })) : 1) : (yt.length > 1 ? yt[1] - yt[0] : 1);
      return {
        x: xt.map(function (t) { return { v: t, label: tickText(t, xs) }; }),
        y: yt.map(function (t) { return { v: t, label: tickText(t, ys) }; }),
      };
    }
    function yTitle() { return S.kind === "mz" ? "m/z" : "中性质量 (Da)"; }
    function xTitle() { return "保留时间 (min)"; }
    function drawAxes(ctx, g, v, P, T) {
      var tk = axisTicks(v);
      ctx.strokeStyle = T.axis;
      ctx.lineWidth = 1;
      ctx.strokeRect(g.left - 0.5, g.top - 0.5, g.pw + 1, g.ph + 1);
      ctx.fillStyle = T.ink2;
      ctx.font = "11px " + FONT;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.beginPath();
      tk.x.forEach(function (t) {
        var x = Math.round(P.x(t.v)) + 0.5;
        ctx.moveTo(x, g.top + g.ph); ctx.lineTo(x, g.top + g.ph + 4);
        ctx.fillText(t.label, x, g.top + g.ph + 6);
      });
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      tk.y.forEach(function (t) {
        var y = Math.round(P.y(t.v)) + 0.5;
        ctx.moveTo(g.left - 4, y); ctx.lineTo(g.left, y);
        ctx.fillText(t.label, g.left - 6, y);
      });
      ctx.stroke();
      ctx.fillStyle = T.ink;
      ctx.font = "12px " + FONT;
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(xTitle(), g.left + g.pw / 2, g.height - 2);
      ctx.save();
      ctx.translate(13, g.top + g.ph / 2);
      ctx.rotate(-Math.PI / 2);
      ctx.textBaseline = "middle";
      ctx.fillText(yTitle(), 0, 0);
      ctx.restore();
    }

    // marks as drawing instructions (shared by the screen and the SVG export)
    var measureCtx = null;
    function textW(text, size) {
      try {
        if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
        measureCtx.font = size + "px " + FONT;
        return measureCtx.measureText(String(text)).width;
      } catch (e) { return String(text).length * size * 0.6; }
    }
    function overlaps(boxes, b) {
      for (var i = 0; i < boxes.length; i++) {
        var o = boxes[i];
        if (b.x < o.x + o.w && b.x + b.w > o.x && b.y < o.y + o.h && b.y + b.h > o.y) return true;
      }
      return false;
    }
    // crisp outlines: edges on the pixel grid (odd widths on half pixels)
    function snapBox(it) {
      var odd = Math.round(it.width) % 2 === 1;
      var f = odd ? function (x) { return Math.round(x - 0.5) + 0.5; } : Math.round;
      it.x0 = f(it.x0); it.x1 = f(it.x1); it.y0 = f(it.y0); it.y1 = f(it.y1);
      return it;
    }
    // label placement: true when the label rectangle b lies on another species' outline o:
    // crossing an edge of it, or inside it (where it reads as that species' label), with a margin
    // of LABEL_GAP px
    var LABEL_GAP = 2;
    function onOutline(b, o) {
      return b.x < o.x1 + LABEL_GAP && b.x + b.w > o.x0 - LABEL_GAP && b.y < o.y1 + LABEL_GAP && b.y + b.h > o.y0 - LABEL_GAP;
    }
    // Species marks as drawing instructions (screen and SVG export): items in drawing order (smaller
    // amounts first, larger on top, the pointed or selected species last) and labels, placed in order
    // of importance (pointed or selected species first, then by amount, largest first) so that the
    // main species keeps its label. A label never overlaps another label, and it is not put on or
    // inside another species' box either: where none of its places is clear of them the label is
    // left out (pointing at the species or selecting it shows it). Only the pointed or selected
    // species keeps its labels at their first free place all the same, and on the neutral-mass map
    // also the largest species (one label each there; on the m/z map the largest species' charge
    // labels would land on the boxes of the species around it).
    function markScene(g, v, P, T) {
      var items = [], wants = [];
      var sp = visibleSpecies();
      var c = carrier(), sign = S.polarity === -1 ? "−" : "+";
      var inY = function (y) { return y >= g.top - 1 && y <= g.top + g.ph + 1; };
      var rank = function (s) { return (S.hover === s.id || S.selected === s.id) ? 1 : 0; };
      var drawOrder = sp.slice().sort(function (a, b) { return rank(a) - rank(b) || (percentOf(a) || 0) - (percentOf(b) || 0); });
      var halo = multiHue();
      // charge labels for every state only while few are in view; else for the pointed or selected species
      var labelAll = true;
      if (S.kind === "mz") {
        var nIn = 0;
        sp.forEach(function (s) { stateList(s, c).forEach(function (st) { if (inY(P.y(st.mz))) nIn++; }); });
        labelAll = nIn <= 60;
      }
      var outlines = [];   // [{id, x0, x1, y0, y1}] for label placement
      drawOrder.forEach(function (s) {
        var t0 = s.rt_start != null ? s.rt_start : s.rt_apex, t1 = s.rt_end != null ? s.rt_end : s.rt_apex;
        if (t0 == null || t1 == null) return;
        var x0 = P.x(Math.min(t0, t1)), x1 = P.x(Math.max(t0, t1));
        if (x1 - x0 < 2) { var xm = (x0 + x1) / 2; x0 = xm - 1; x1 = xm + 1; }
        if (x1 < g.left - 8 || x0 > g.left + g.pw + 8) return;
        var color = speciesColor(s.id, T);
        var dim = S.hover != null && S.hover !== s.id;
        var strong = S.hover === s.id || S.selected === s.id;
        if (S.kind === "mz") {
          var sts = stateList(s, c).map(function (st) { return { st: st, y: P.y(st.mz) }; }).sort(function (a, b) { return a.y - b.y; });
          sts.forEach(function (o, k) {
            var st = o.st, y = o.y;
            if (!inY(y)) return;
            var gap = Infinity;
            if (k > 0) gap = Math.min(gap, y - sts[k - 1].y);
            if (k + 1 < sts.length) gap = Math.min(gap, sts[k + 1].y - y);
            var dash = st.status === "unconfirmed" ? [4, 3] : st.status === "fitted" ? [1.5, 2.5] : null;
            // an open box around the ion's trace, so that the trace stays visible inside
            var yt = st.hi != null ? Math.min(P.y(st.hi), y - 1) : y - 1, yb = st.lo != null ? Math.max(P.y(st.lo), y + 1) : y + 1;
            yt -= 2.5; yb += 2.5;
            if (yb - yt < 7) { yt = y - 3.5; yb = y + 3.5; }
            var lx;
            if (yb - yt + 2 <= gap) {
              items.push(snapBox({ type: "box", id: s.id, x0: x0, x1: x1, y0: yt, y1: yb, color: color, dash: dash, width: strong ? 2 : 1, dim: dim, z: st.z, status: st.status, nohalo: !halo }));
              outlines.push({ id: s.id, x0: x0, x1: x1, y0: yt, y1: yb });
              lx = 3;
            } else {
              // charge states closer than a box: short ticks at both ends of the time window, the
              // trace itself left free
              var yy = Math.round(y) + 0.5, half = Math.max(1.5, Math.min(gap / 2, 3.5));
              var tw = strong ? 2 : 1.5, tdash = st.status === "unconfirmed" ? [2, 2] : st.status === "fitted" ? [1, 2] : null;
              var hitBox = { x0: x0 - 8, x1: x1 + 8, y0: y - half, y1: y + half };
              items.push({ type: "seg", id: s.id, x0: x0 - 8, x1: x0 - 1, y: yy, color: color, width: tw, dash: tdash, dim: dim, z: st.z, status: st.status, hit: hitBox, halo: true });
              items.push({ type: "seg", id: s.id, x0: x1 + 1, x1: x1 + 8, y: yy, color: color, width: tw, dash: tdash, dim: dim, z: st.z, status: st.status, halo: true });
              outlines.push({ id: s.id, x0: x0 - 8, x1: x0 - 1, y0: yy - 1, y1: yy + 1 }, { id: s.id, x0: x1 + 1, x1: x1 + 8, y0: yy - 1, y1: yy + 1 });
              lx = 10;
            }
            if (S.labels && (labelAll || strong)) {
              var txt = Math.abs(st.z) + sign;
              var w = textW(txt, 10) + 2;
              wants.push({ s: s, size: 10, color: T.ink2, dim: dim, text: txt, w: w, h: 12, sub: -Math.abs(st.z), strict: true,
                cands: [{ x: x1 + lx, y: y - 6 }, { x: x0 - lx - w, y: y - 6 }] });
            }
          });
        } else {
          var half2 = envelopeHalf(s);
          var yTop = P.y(s.mass + half2), yBot = P.y(s.mass - half2);
          if (yBot - yTop < 10) { var ym = (yTop + yBot) / 2; yTop = ym - 5; yBot = ym + 5; }
          if (yBot < g.top || yTop > g.top + g.ph) return;
          items.push(snapBox({ type: "box", id: s.id, x0: x0, x1: x1, y0: yTop, y1: yBot, color: color, width: strong ? 3 : 2, dim: dim }));
          outlines.push({ id: s.id, x0: x0, x1: x1, y0: yTop, y1: yBot });
          var shifts = S.adducts ? adductShifts(S.bundle, s) : null;
          if (shifts) {
            Object.keys(shifts).forEach(function (lab) {
              var m = s.mass + shifts[lab];
              var a = P.y(m + half2), bb = P.y(m - half2);
              if (bb - a < 10) { var mm = (a + bb) / 2; a = mm - 5; bb = mm + 5; }
              if (bb < g.top || a > g.top + g.ph) return;
              items.push(snapBox({ type: "box", id: s.id, x0: x0, x1: x1, y0: a, y1: bb, color: color, width: 1, dash: [3, 3], dim: dim, adduct: lab }));
            });
          }
          if (S.labels) {
            var txt2 = (s.name || "#" + s.id) + " · " + fmtMass(s.mass) + " Da";
            var w2 = textW(txt2, 11) + 4;
            var ymid = (yTop + yBot) / 2 - 7;
            // above and below the box (left-aligned, right-aligned), beside it, then one line further out
            wants.push({ s: s, size: 11, color: T.ink, dim: dim, text: txt2, w: w2, h: 14, sub: 0, clampX: true, strict: true, keepFirst: true,
              cands: [{ x: x0, y: yTop - 15 }, { x: x0, y: yBot + 2 }, { x: x1 - w2, y: yTop - 15 }, { x: x1 - w2, y: yBot + 2 },
                      { x: x1 + 3, y: ymid }, { x: x0 - w2 - 3, y: ymid }, { x: x0, y: yTop - 29 }, { x: x0, y: yBot + 16 },
                      { x: x1 - w2, y: yTop - 29 }, { x: x1 - w2, y: yBot + 16 }] });
          }
        }
      });
      // labels by importance
      wants.sort(function (a, b) {
        return rank(b.s) - rank(a.s) || (percentOf(b.s) || 0) - (percentOf(a.s) || 0) || colorIndex(a.s.id) - colorIndex(b.s.id) || a.sub - b.sub;
      });
      var placed = [], labels = [];
      // the largest species (by amount, as the sort orders them) of those that keep their label
      // (the neutral-mass map), also while another one is pointed at or selected
      var top = null;
      wants.forEach(function (wnt) {
        if (!wnt.keepFirst) return;
        var d = top ? (percentOf(wnt.s) || 0) - (percentOf(top.s) || 0) : 1;
        if (d > 0 || (d === 0 && colorIndex(wnt.s.id) < colorIndex(top.s.id))) top = wnt;
      });
      var first = top ? top.s.id : null;
      wants.forEach(function (wnt) {
        var fits = [];
        wnt.cands.forEach(function (cd) {
          var b = { x: cd.x, y: cd.y, w: wnt.w, h: wnt.h };
          if (wnt.clampX && b.x + b.w > g.left + g.pw) b.x = g.left + g.pw - b.w;
          if (wnt.clampX && b.x < g.left) b.x = g.left;
          if (b.x < g.left || b.x + b.w > g.left + g.pw || b.y < g.top || b.y + b.h > g.top + g.ph) return;
          if (overlaps(placed, b)) return;
          fits.push(b);
        });
        if (!fits.length) return;
        var clear = fits.filter(function (b) {
          return !outlines.some(function (o) { return String(o.id) !== String(wnt.s.id) && onOutline(b, o); });
        });
        var keep = !wnt.strict || rank(wnt.s) || (wnt.keepFirst && String(wnt.s.id) === String(first));
        if (!clear.length && !keep) return;
        var b = (clear.length ? clear : fits)[0];
        placed.push(b);
        labels.push({ text: wnt.text, x: b.x + (wnt.size === 10 ? 1 : 2), y: b.y + b.h / 2, size: wnt.size, id: wnt.s.id, dim: wnt.dim, color: wnt.color,
          box: { x: b.x, y: b.y, w: b.w, h: b.h } });
      });
      return { items: items, labels: labels };
    }
    function drawMarks(ctx, g, v, P, T, hit) {
      var sc = markScene(g, v, P, T);
      S.scene = sc;   // the last drawn marks and labels (read by tests and the page)
      ctx.save();
      ctx.beginPath();
      ctx.rect(g.left, g.top, g.pw, g.ph);
      ctx.clip();
      sc.items.forEach(function (it) {
        ctx.globalAlpha = it.dim ? 0.25 : 1;
        if (it.type === "seg") {
          ctx.setLineDash([]);
          ctx.strokeStyle = T.halo;
          ctx.lineWidth = it.width + 2;
          ctx.beginPath(); ctx.moveTo(it.x0, it.y); ctx.lineTo(it.x1, it.y); ctx.stroke();
          ctx.strokeStyle = it.color;
          ctx.lineWidth = it.width;
          ctx.setLineDash(it.dash || []);
          ctx.beginPath(); ctx.moveTo(it.x0, it.y); ctx.lineTo(it.x1, it.y); ctx.stroke();
          if (it.hit) hit.push({ id: it.id, x0: it.hit.x0, x1: it.hit.x1, y0: it.hit.y0, y1: it.hit.y1, z: it.z, status: it.status });
        } else {
          ctx.setLineDash([]);
          if (!it.nohalo) {
            ctx.strokeStyle = T.halo;
            ctx.lineWidth = it.width + 2;
            ctx.strokeRect(it.x0, it.y0, it.x1 - it.x0, it.y1 - it.y0);
          }
          ctx.strokeStyle = it.color;
          ctx.lineWidth = it.width;
          ctx.setLineDash(it.dash || []);
          ctx.strokeRect(it.x0, it.y0, it.x1 - it.x0, it.y1 - it.y0);
          if (!it.adduct) hit.push({ id: it.id, x0: it.x0 - 3, x1: it.x1 + 3, y0: it.y0 - 3, y1: it.y1 + 3, z: it.z, status: it.status });
        }
      });
      ctx.setLineDash([]);
      sc.labels.forEach(function (lb) {
        ctx.globalAlpha = lb.dim ? 0.3 : 1;
        ctx.font = lb.size + "px " + FONT;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.lineWidth = 3;
        ctx.strokeStyle = T.halo;
        ctx.strokeText(lb.text, lb.x, lb.y);
        ctx.fillStyle = lb.color;
        ctx.fillText(lb.text, lb.x, lb.y);
      });
      ctx.restore();
      ctx.globalAlpha = 1;
    }

    // ---------------------------------------------------------------- species under the display threshold
    // A species whose time window and mass range hold no cell of the current map above the display
    // threshold shows as an empty box (on the neutral-mass map often a species seen in one charge
    // state only, or a dimer whose even charge states fall on its monomer). On both maps the legend
    // tags it 「低于显示阈值」 and says above its list how many there are, and how many of them
    // have no signal in their boxes at all (a lower threshold shows nothing there). A species whose
    // boxes lie outside the map is not judged.
    function boxPeak(map, t0, t1, ya, yb) {
      var log = map.yscale === "log";
      if (log && !(ya > 0)) ya = Math.min(map.y0, yb);
      if (!(yb >= map.y0) || !(ya <= map.y1) || !(t1 >= map.t0) || !(t0 <= map.t1)) return null;
      var Y0 = Yf(map.y0, log), Y1 = Yf(map.y1, log);
      var cx0 = clamp(Math.floor((t0 - map.t0) / (map.t1 - map.t0) * map.nx), 0, map.nx - 1);
      var cx1 = clamp(Math.floor((t1 - map.t0) / (map.t1 - map.t0) * map.nx), 0, map.nx - 1);
      var cy0 = clamp(Math.floor((Yf(Math.max(ya, map.y0), log) - Y0) / (Y1 - Y0) * map.ny), 0, map.ny - 1);
      var cy1 = clamp(Math.floor((Yf(Math.min(yb, map.y1), log) - Y0) / (Y1 - Y0) * map.ny), 0, map.ny - 1);
      var best = 0;
      for (var y = cy0; y <= cy1; y++) {
        var row = y * map.nx;
        for (var x = cx0; x <= cx1; x++) { var val = map.grid[row + x]; if (val > best) best = val; }
      }
      return best;
    }
    /** The highest cell of the map inside the species' boxes as drawn (null when none lies on the
     *  map): the time window, and per charge state (m/z map) or around the mass (neutral map) the
     *  box's height, at least the few pixels a box is drawn with. */
    function speciesPeak(map, s, P) {
      var t0 = s.rt_start != null ? s.rt_start : s.rt_apex, t1 = s.rt_end != null ? s.rt_end : s.rt_apex;
      if (t0 == null || t1 == null || !isFinite(t0) || !isFinite(t1)) return null;
      var a = Math.min(t0, t1), b = Math.max(t0, t1), peak = null;
      var take = function (pxTop, pxBot) {
        var v = boxPeak(map, a, b, P.v(pxBot), P.v(pxTop));
        if (v != null) peak = peak == null ? v : Math.max(peak, v);
      };
      if (map.kind === "neutral") {
        var half = envelopeHalf(s), yTop = P.y(s.mass + half), yBot = P.y(s.mass - half);
        if (yBot - yTop < 10) { var ym = (yTop + yBot) / 2; yTop = ym - 5; yBot = ym + 5; }
        take(yTop, yBot);
      } else {
        stateList(s, carrier()).forEach(function (st) {
          var y = P.y(st.mz);
          var yt = st.hi != null ? Math.min(P.y(st.hi), y - 1) : y - 1, yb = st.lo != null ? Math.max(P.y(st.lo), y + 1) : y + 1;
          yt -= 2.5; yb += 2.5;
          if (yb - yt < 7) { yt = y - 3.5; yb = y + 3.5; }
          take(yt, yb);
        });
      }
      return peak;
    }
    function belowIds() {
      // judged again for another map, threshold, view, plot height or set of species
      var map = curMap(), t = thr(), v = curView(), g = geom();
      var key = map && map.yscale === S.yscale && map.max > 0 && t.floor != null && v ?
        [map.kind, t.floor, v.t0, v.t1, v.y0, v.y1, g.ph].join("|") : "";
      if (S.below && S.below.key === key && S.below.map === map && S.below.species === S.species) return S.below;
      var ids = {}, zero = {}, n = 0, nz = 0;
      if (key) {
        var P = toPx(g, v);
        polSpecies().forEach(function (s) {
          var pk = speciesPeak(map, s, P);
          if (pk != null && !(pk > t.floor)) {
            ids[s.id] = true; n++;
            if (!(pk > 0)) { zero[s.id] = true; nz++; }   // no signal in the boxes at all
          }
        });
      }
      S.below = { key: key, map: map, species: S.species, ids: ids, n: n, zero: zero, nz: nz };
      return S.below;
    }
    function syncBelow() {
      var b = belowIds();
      Array.prototype.forEach.call(E.legend.querySelectorAll("li[data-species]"), function (li) {
        var tag = li.querySelector(".hm-below");
        var id = li.getAttribute("data-species"), on = !!b.ids[id];
        if (tag && tag.hidden === on) tag.hidden = !on;
        if (tag && on) {
          var tip = belowTip(!!b.zero[id], S.kind);
          if (tag.title !== tip) tag.title = tip;
        }
      });
      if (E.belowNote && E.belowNote.isConnected) {
        var text = belowNote(b.n, b.nz, S.kind);
        if (E.belowNote.textContent !== text) E.belowNote.textContent = text;
        E.belowNote.hidden = !b.n;
      }
    }

    // ---------------------------------------------------------------- colour bar
    function drawColorbar() {
      var c = E.cbar, dpr = window.devicePixelRatio || 1;
      var w = 200, hh = 18;
      c.width = w * dpr; c.height = hh * dpr;
      var ctx = c.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var T = S.theme || readTheme();
      ctx.fillStyle = T.surface;
      ctx.fillRect(0, 0, w, hh);
      var map = curMap();
      if (!map || !C || !(map.max > 0)) { E.cbMin.textContent = ""; E.cbMax.textContent = ""; return; }
      var r = sliderRange(), t = thr();
      var n = w - 2, grid = new Float32Array(n);
      for (var i = 0; i < n; i++) grid[i] = Math.exp(r[0] + (i + 0.5) / n * (r[1] - r[0]));
      var rgba = C.colorize(grid, n, 1, { scale: S.iscale, floor: t.floor, ceiling: t.ceiling, ramp: S.ramp, theme: T.name });
      var im = new ImageData(rgba, n, 1), tmp = document.createElement("canvas");
      tmp.width = n; tmp.height = 1;
      tmp.getContext("2d").putImageData(im, 0, 0);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(tmp, 1, 4, n, 10);
      ctx.strokeStyle = T.axis;
      ctx.lineWidth = 1;
      ctx.strokeRect(0.5, 3.5, w - 1, 11);
      [t.floor, t.ceiling].forEach(function (v) {
        if (!(v > 0)) return;
        var x = 1 + clamp((Math.log(v) - r[0]) / (r[1] - r[0]), 0, 1) * n;
        ctx.strokeStyle = T.ink;
        ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, hh); ctx.stroke();
      });
      E.cbMin.textContent = fmtI(Math.exp(r[0]));
      E.cbMax.textContent = fmtI(Math.exp(r[1]));
    }

    // ---------------------------------------------------------------- controls
    function syncControls() {
      E.kind.value = S.kind;
      var pols = polarities();
      E.pol.innerHTML = "";
      pols.forEach(function (p) { var o = h("option", null, polZh(p)); o.value = String(p); E.pol.appendChild(o); });
      if (S.polarity != null) E.pol.value = String(S.polarity);
      E.polLab.style.display = pols.length > 1 ? "" : "none";
      if (E.polQ) E.polQ.style.display = E.polLab.style.display;
      [E.yscale, E.iscale, E.ramp].forEach(function (x) { x.sync(); });
      [E.marks, E.labels, E.adducts, E.hideEx, E.single].forEach(function (x) { x.sync(); });
      var neutral = S.kind === "neutral";
      E.zg.style.display = neutral ? "" : "none";
      E.single.style.display = neutral && S.zmin <= 1 ? "" : "none";
      E.zmin.value = String(S.zmin);
      E.zmax.value = String(S.zmax);
      var hasShifts = neutral && S.species.some(function (s) { return !!adductShifts(S.bundle, s); });
      E.adducts.style.display = hasShifts ? "" : "none";
      E.hideEx.style.display = exclusions() ? "" : "none";
      if (E.adductsQ) E.adductsQ.style.display = E.adducts.style.display;
      if (E.hideExQ) E.hideExQ.style.display = E.hideEx.style.display;
      E.note.style.display = neutral && !S.noRun ? "" : "none";
      E.yLabel.textContent = neutral ? "质量 从" : "m/z 从";
      E.yUnit.textContent = neutral ? "Da" : "";
      E.back.disabled = !S.stack[S.kind].length;
      syncRange();
    }
    function syncRange() {
      var v = curView();
      if (!v) return;
      var digits = S.kind === "mz" ? 3 : 1;
      E.t0.value = fmtN(v.t0, 3); E.t1.value = fmtN(v.t1, 3);
      E.y0.value = fmtN(v.y0, digits); E.y1.value = fmtN(v.y1, digits);
      E.back.disabled = !S.stack[S.kind].length;
    }
    function applyRange() {
      var a = parseFloat(E.t0.value), b = parseFloat(E.t1.value), c = parseFloat(E.y0.value), d = parseFloat(E.y1.value);
      if (![a, b, c, d].every(isFinite) || !(b > a) || !(d > c) || (S.yscale === "log" && !(c > 0))) {
        E.status.textContent = "范围无效：请输入从小到大的数值";
        return;
      }
      setView({ t0: a, t1: b, y0: c, y1: d }, true);
    }
    function setKind(k) {
      if (k !== "mz" && k !== "neutral") return;
      S.kind = k;
      if (!S.view[k]) initView(k);
      syncControls();
      drawColorbar();
      syncThresholds();
      draw();
      scheduleMap(0);
    }
    function setPolarity(p) {
      p = polOf(p);
      if (!p || p === S.polarity) return;
      S.polarity = p;
      S.full.mz = fullMz();
      fullNeutral(true);
      syncControls();
      renderLegend();
      draw();
      scheduleMap(0);
    }
    function setYScale(v) {
      if (v === S.yscale) return;
      S.yscale = v;
      ["mz", "neutral"].forEach(function (k) {
        if (S.view[k] && S.full[k]) S.view[k] = clampView(S.view[k], S.full[k]);
        S.stack[k] = S.stack[k].map(function (x) { return clampView(x, S.full[k]); });
      });
      draw();
      scheduleMap(0);
    }
    function initView(k) {
      if (k === "mz") { S.full.mz = fullMz(); S.view.mz = Object.assign({}, S.full.mz); }
      else { fullNeutral(false); S.view.neutral = clampView(speciesSpanView(), S.full.neutral); }
    }

    // ---------------------------------------------------------------- menu and export
    var menu = null;
    function closeMenu() {
      if (menu && menu.parentNode) menu.parentNode.removeChild(menu);
      menu = null;
      document.removeEventListener("click", closeMenu, true);
    }
    function toggleMenu() {
      if (menu) { closeMenu(); return; }
      menu = h("div", "hm-menu");
      menu.setAttribute("role", "menu");
      var bs = h("button", null, "SVG 矢量图");
      bs.type = "button";
      bs.setAttribute("data-export", "svg");
      bs.title = "坐标轴、标注、图例为矢量，热图为内嵌位图；" + EXPORT_TIP;
      bs.addEventListener("click", function (e) { e.stopPropagation(); closeMenu(); exportFile("svg"); });
      var bp = h("button", null, "PNG 图片（2 倍分辨率）");
      bp.type = "button";
      bp.setAttribute("data-export", "png");
      bp.title = EXPORT_TIP;
      bp.addEventListener("click", function (e) { e.stopPropagation(); closeMenu(); exportFile("png"); });
      menu.appendChild(bs);
      menu.appendChild(bp);
      E.menuWrap.appendChild(menu);
      setTimeout(function () { document.addEventListener("click", closeMenu, true); }, 0);
    }
    function fileBase() { return sanitize(runName() + "_二维图_" + (S.kind === "mz" ? "mz-时间" : "中性质量-时间")); }
    function saveData(data, filename, mime) {
      if (typeof LCMS.saveFile === "function") return Promise.resolve(LCMS.saveFile(data, filename, mime));
      var blob = data instanceof Blob ? data : new Blob([data], { type: mime });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url; a.download = filename; a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(url); if (a.parentNode) a.parentNode.removeChild(a); }, 1000);
      return Promise.resolve({ saved: true, method: "download", name: filename });
    }
    function exportFile(kind) {
      var name = fileBase() + "." + kind;
      var p;
      try {
        if (kind === "svg") p = saveData(toSVG(), name, "image/svg+xml");
        else if (kind === "png") p = toPNG(2).then(function (b) { return saveData(b, name, "image/png"); });
        else p = saveData(toCSV(), name, "text/csv");
      } catch (err) { p = Promise.reject(err); }
      return p.then(function (r) {
        var cancelled = !!(r && (r.cancelled || r.saved === false));
        if (LCMS.bus && LCMS.bus.emit) LCMS.bus.emit(cancelled ? "plot:export-cancelled" : "plot:exported", { kind: kind, filename: name, plot: "heatmap", saved_as: (r && r.name) || name });
        E.status.textContent = cancelled ? "已取消" : (kind === "csv" ? "已导出数据：" : "已保存图片：") + ((r && r.name) || name);
        return r;
      }, function (err) {
        var zh = (err && (err.message_zh || err.message)) || String(err);
        if (LCMS.bus && LCMS.bus.emit) LCMS.bus.emit("plot:export-error", { kind: kind, filename: name, message_zh: "导出失败：" + zh });
        E.status.textContent = "导出失败：" + zh;
        return { saved: false, error: zh };
      });
    }
    function settingsLine(map) {
      var t = thr();
      var parts = [polZh(S.polarity), "质量轴 " + YSCALE_ZH[S.yscale], "强度 " + ISCALE_ZH[S.iscale], "显示阈值 " + fmtI(t.floor), "饱和阈值 " + fmtI(t.ceiling), "色带 " + RAMP_ZH[S.ramp]];
      if (S.kind === "neutral") parts.push("电荷 " + S.zmin + "–" + S.zmax + (map && map.coarsened ? "（已降低分辨率）" : ""));
      if (map && map.excluded_windows) parts.push("已隐藏排除的离子");
      return parts.join(" · ");
    }
    // Standalone SVG of the current view in the fixed light theme.
    function toSVG() {
      var T = THEME_LIGHT, g = geom(), v = curView(), map = curMap();
      if (!v) throw new Error("没有可导出的图");
      var P = toPx(g, v);
      var sp = visibleSpecies();
      var LW = sp.length ? 240 : 0, TH = 46, CB = 44;
      var W = Math.round(g.width + LW), H = Math.round(TH + g.height + CB);
      var out = [];
      out.push('<?xml version="1.0" encoding="UTF-8"?>');
      out.push('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" font-family="' + FONT_ATTR + '" font-size="11">');
      out.push('<rect x="0" y="0" width="' + W + '" height="' + H + '" fill="#ffffff"/>');
      out.push('<text x="10" y="19" font-size="14" font-weight="600" fill="' + T.ink + '">' + esc(runName() + " · 二维图 · " + KIND_ZH[S.kind]) + "</text>");
      out.push('<text x="10" y="37" fill="' + T.ink2 + '">' + esc(settingsLine(map)) + "</text>");
      out.push('<g transform="translate(0,' + TH + ')">');
      out.push('<defs><clipPath id="hm-clip"><rect x="' + g.left + '" y="' + g.top + '" width="' + n2(g.pw) + '" height="' + n2(g.ph) + '"/></clipPath></defs>');
      out.push('<rect x="' + g.left + '" y="' + g.top + '" width="' + n2(g.pw) + '" height="' + n2(g.ph) + '" fill="' + T.surface + '"/>');
      if (map && map.yscale === S.yscale && C) {
        var img = makeImage(map, T);
        var uri = img.toDataURL("image/png");
        var x0 = P.x(map.t0), x1 = P.x(map.t1), yT = P.y(map.y1), yB = P.y(map.y0);
        out.push('<g clip-path="url(#hm-clip)"><image x="' + n2(x0) + '" y="' + n2(yT) + '" width="' + n2(x1 - x0) + '" height="' + n2(yB - yT) +
          '" preserveAspectRatio="none" image-rendering="optimizeSpeed" style="image-rendering:pixelated" href="' + uri + '" xlink:href="' + uri + '"/></g>');
      }
      out.push('<rect x="' + (g.left - 0.5) + '" y="' + (g.top - 0.5) + '" width="' + n2(g.pw + 1) + '" height="' + n2(g.ph + 1) + '" fill="none" stroke="' + T.axis + '"/>');
      var tk = axisTicks(v), d = [];
      tk.x.forEach(function (t) { var x = n2(P.x(t.v)); d.push("M" + x + " " + n2(g.top + g.ph) + "v4"); });
      tk.y.forEach(function (t) { var y = n2(P.y(t.v)); d.push("M" + (g.left - 4) + " " + y + "h4"); });
      out.push('<path d="' + d.join("") + '" stroke="' + T.ink2 + '" stroke-width="1" fill="none"/>');
      tk.x.forEach(function (t) { out.push('<text x="' + n2(P.x(t.v)) + '" y="' + n2(g.top + g.ph + 17) + '" text-anchor="middle" fill="' + T.ink2 + '">' + esc(t.label) + "</text>"); });
      tk.y.forEach(function (t) { out.push('<text x="' + (g.left - 6) + '" y="' + n2(P.y(t.v) + 4) + '" text-anchor="end" fill="' + T.ink2 + '">' + esc(t.label) + "</text>"); });
      out.push('<text x="' + n2(g.left + g.pw / 2) + '" y="' + n2(g.height - 4) + '" text-anchor="middle" font-size="12" fill="' + T.ink + '">' + esc(xTitle()) + "</text>");
      out.push('<text transform="translate(14,' + n2(g.top + g.ph / 2) + ') rotate(-90)" text-anchor="middle" font-size="12" fill="' + T.ink + '">' + esc(yTitle()) + "</text>");
      if (S.marks) {
        var sc = markScene(g, v, P, T);
        out.push('<g clip-path="url(#hm-clip)">');
        sc.items.forEach(function (it) {
          var op = it.dim ? ' opacity="0.25"' : "";
          var dash = it.dash ? ' stroke-dasharray="' + it.dash.join(" ") + '"' : "";
          if (it.type === "seg") {
            var ln = 'x1="' + n2(it.x0) + '" y1="' + n2(it.y) + '" x2="' + n2(it.x1) + '" y2="' + n2(it.y) + '"';
            out.push("<line " + ln + paint("stroke", T.halo) + ' stroke-width="' + (it.width + 2) + '"' + op + "/>");
            out.push("<line " + ln + ' stroke="' + it.color + '" stroke-width="' + it.width + '"' + dash + op + "/>");
          } else {
            var rc = 'x="' + n2(it.x0) + '" y="' + n2(it.y0) + '" width="' + n2(it.x1 - it.x0) + '" height="' + n2(it.y1 - it.y0) + '" fill="none"';
            if (!it.nohalo) out.push("<rect " + rc + paint("stroke", T.halo) + ' stroke-width="' + (it.width + 2) + '"' + op + "/>");
            out.push("<rect " + rc + ' stroke="' + it.color + '" stroke-width="' + it.width + '"' + dash + op + "/>");
          }
        });
        sc.labels.forEach(function (lb) {
          var a = 'x="' + n2(lb.x) + '" y="' + n2(lb.y + lb.size * 0.35) + '" font-size="' + lb.size + '"' + (lb.dim ? ' opacity="0.3"' : "");
          out.push("<text " + a + paint("stroke", T.halo) + ' stroke-width="3" fill="none">' + esc(lb.text) + "</text>");
          out.push("<text " + a + ' fill="' + lb.color + '">' + esc(lb.text) + "</text>");
        });
        out.push("</g>");
      }
      out.push("</g>");
      // colour bar
      var t = thr(), cy = TH + g.height + 8;
      if (map && map.max > 0 && C) {
        var r = sliderRange(), n = 240, grid = new Float32Array(n);
        for (var i = 0; i < n; i++) grid[i] = Math.exp(r[0] + (i + 0.5) / n * (r[1] - r[0]));
        var rgba = C.colorize(grid, n, 1, { scale: S.iscale, floor: t.floor, ceiling: t.ceiling, ramp: S.ramp, theme: "light" });
        var cv = document.createElement("canvas");
        cv.width = n; cv.height = 1;
        cv.getContext("2d").putImageData(new ImageData(rgba, n, 1), 0, 0);
        var cu = cv.toDataURL("image/png"), cx = g.left;
        out.push('<text x="' + (cx - 6) + '" y="' + (cy + 10) + '" text-anchor="end" fill="' + T.ink2 + '">强度</text>');
        out.push('<image x="' + cx + '" y="' + cy + '" width="' + n + '" height="12" preserveAspectRatio="none" image-rendering="optimizeSpeed" style="image-rendering:pixelated" href="' + cu + '" xlink:href="' + cu + '"/>');
        out.push('<rect x="' + (cx - 0.5) + '" y="' + (cy - 0.5) + '" width="' + (n + 1) + '" height="13" fill="none" stroke="' + T.axis + '"/>');
        [[t.floor, "显示阈值"], [t.ceiling, "饱和阈值"]].forEach(function (q) {
          if (!(q[0] > 0)) return;
          var x = n2(cx + clamp((Math.log(q[0]) - r[0]) / (r[1] - r[0]), 0, 1) * n);
          out.push('<path d="M' + x + " " + (cy - 3) + "V" + (cy + 15) + '" stroke="' + T.ink + '" stroke-width="1.5"/>');
        });
        out.push('<text x="' + cx + '" y="' + (cy + 27) + '" fill="' + T.ink2 + '">' + esc(fmtI(Math.exp(r[0]))) + "</text>");
        out.push('<text x="' + (cx + n) + '" y="' + (cy + 27) + '" text-anchor="end" fill="' + T.ink2 + '">' + esc(fmtI(Math.exp(r[1]))) + "</text>");
        out.push('<text x="' + (cx + n + 14) + '" y="' + (cy + 10) + '" fill="' + T.ink2 + '">' + esc("竖线：显示阈值 " + fmtI(t.floor) + "，饱和阈值 " + fmtI(t.ceiling) + "（" + ISCALE_ZH[S.iscale] + "标度）") + "</text>");
      }
      var below = belowIds();
      if (S.kind === "neutral") out.push('<text x="' + (g.left + 400) + '" y="' + (cy + 27) + '" fill="' + T.ink2 + '" font-size="10">' + esc(NEUTRAL_NOTE) + "</text>");
      // legend
      if (sp.length) {
        var lx = Math.round(g.width + 8), ly = TH + 14, rowH = 16, maxRows = Math.floor((g.height - 30) / rowH);
        out.push('<text x="' + lx + '" y="' + ly + '" font-size="12" font-weight="600" fill="' + T.ink + '">物种</text>');
        sp.slice(0, maxRows).forEach(function (s, i) {
          var y = ly + 8 + (i + 1) * rowH - 4, col = speciesColor(s.id, T);
          if (S.kind === "mz") out.push('<line x1="' + lx + '" y1="' + (y - 4) + '" x2="' + (lx + 16) + '" y2="' + (y - 4) + '" stroke="' + col + '" stroke-width="2"/>');
          else out.push('<rect x="' + (lx + 1) + '" y="' + (y - 9) + '" width="14" height="9" fill="none" stroke="' + col + '" stroke-width="1.5"/>');
          var p = percentOf(s);
          var name = String(s.name || "#" + s.id);
          if (name.length > 20) name = name.slice(0, 19) + "…";
          if (below.ids[s.id]) name += " *";
          out.push('<text x="' + (lx + 22) + '" y="' + y + '" fill="' + T.ink + '">' + esc(name) + "</text>");
          out.push('<text x="' + (lx + 226) + '" y="' + y + '" text-anchor="end" fill="' + T.ink2 + '">' + esc(fmtMass(s.mass) + " Da" + (p == null ? "" : "  " + (p >= 0.1 ? p.toFixed(1) : p.toFixed(2)) + "%")) + "</text>");
        });
        var rows = Math.min(sp.length, maxRows);
        if (sp.length > maxRows) out.push('<text x="' + lx + '" y="' + (ly + 8 + (++rows) * rowH) + '" fill="' + T.ink2 + '">' + esc("…另有 " + (sp.length - maxRows) + " 个物种") + "</text>");
        if (sp.some(function (s) { return below.ids[s.id]; })) {
          out.push('<text x="' + lx + '" y="' + (ly + 8 + (rows + 1) * rowH) + '" font-size="10" fill="' + T.ink2 + '">' + esc("* " + BELOW_TAG + "：框内为空") + "</text>");
        }
      }
      out.push("</svg>");
      return out.join("\n");
    }
    function toPNG(scale) {
      scale = scale || 2;
      var svg = toSVG();
      var m = /width="(\d+)" height="(\d+)"/.exec(svg);
      var w = +m[1], hh = +m[2];
      var url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
      return new Promise(function (resolve, reject) {
        var img = new Image();
        img.onload = function () {
          try {
            var c = document.createElement("canvas");
            c.width = Math.round(w * scale); c.height = Math.round(hh * scale);
            var ctx = c.getContext("2d");
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, c.width, c.height);
            ctx.imageSmoothingEnabled = false;
            ctx.drawImage(img, 0, 0, c.width, c.height);
            URL.revokeObjectURL(url);
            c.toBlob(function (b) { if (b) resolve(b); else reject(new Error("PNG 生成失败")); }, "image/png");
          } catch (e) { URL.revokeObjectURL(url); reject(e); }
        };
        img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("SVG 无法绘制为图片")); };
        img.src = url;
      });
    }
    function centres(a, b, n, log) {
      var out = new Float64Array(n);
      var A = log ? Math.log(a) : a, B = log ? Math.log(b) : b;
      for (var i = 0; i < n; i++) { var c = A + (i + 0.5) / n * (B - A); out[i] = log ? Math.exp(c) : c; }
      return out;
    }
    function num(v) { return v === 0 ? "0" : String(Number(v.toPrecision(6))); }
    function toCSV() {
      var map = curMap();
      if (!map) { var e0 = new Error("没有可导出的数据"); e0.message_zh = "没有可导出的数据（图尚未计算完成）。"; throw e0; }
      if (map.nx * map.ny > CSV_MAX_CELLS) {
        var e = new Error("too many cells");
        e.message_zh = "当前视图有 " + (map.nx * map.ny).toLocaleString("zh-CN") + " 个格子，超过 400 万，无法导出 CSV。请先放大到较小的范围再导出。";
        throw e;
      }
      var neutral = map.kind === "neutral";
      var yname = neutral ? "中性质量 (Da)" : "m/z";
      var lines = [];
      lines.push("# lcmsdeconv 二维图数据 (2D map data)");
      lines.push("# 运行 (run): " + runName());
      lines.push("# 图类型 (map): " + KIND_ZH[map.kind] + (neutral ? "（显示辅助，不是解卷积结果，不用于含量 / display aid, not the deconvolution result）" : ""));
      lines.push("# 极性 (polarity): " + polZh(S.polarity) + " (" + (S.polarity === -1 ? "negative" : "positive") + ")");
      lines.push("# 质量轴 (mass axis): " + YSCALE_ZH[map.yscale] + (map.yscale === "log" ? "（格子在 ln 坐标上等宽 / cells uniform in ln）" : "（格子等宽 / uniform cells）"));
      lines.push("# 格子 (cells): " + map.nx + " 列（时间）× " + map.ny + " 行（" + yname + "）");
      lines.push("# 强度 (intensity): 格内强度之和，计数 (sum of the intensities in a cell, counts)" + (neutral ? "；时间列按平均每列扫描数归一" : ""));
      lines.push("# 时间范围 (time, min): " + num(map.t0) + " – " + num(map.t1) + "; " + yname + " 范围: " + num(map.y0) + " – " + num(map.y1));
      if (neutral) lines.push("# 电荷范围 (charges): " + map.zmin + "–" + map.zmax + "; ln 步长 (ln step): " + (map.step ? map.step.toExponential(3) : "") + (map.coarsened ? "; 已降低分辨率 (coarsened)" : ""));
      if (map.excluded_windows) lines.push("# 已隐藏排除的离子窗口 (excluded m/z windows left out): " + map.excluded_windows);
      lines.push("# 第一行为时间格中心 (min)，第一列为" + yname + "格中心；行按" + yname + "由低到高 (first row: time bin centres; first column: " + (neutral ? "mass" : "m/z") + " bin centres, ascending)");
      var tc = centres(map.t0, map.t1, map.nx, false), yc = centres(map.y0, map.y1, map.ny, map.yscale === "log");
      var head = [neutral ? "mass \\ t (min)" : "m/z \\ t (min)"];
      for (var i = 0; i < map.nx; i++) head.push(num(tc[i]));
      lines.push(head.join(","));
      for (var y = 0; y < map.ny; y++) {
        var row = [num(yc[y])], base = y * map.nx;
        for (var x = 0; x < map.nx; x++) row.push(num(map.grid[base + x]));
        lines.push(row.join(","));
      }
      return "\ufeff" + lines.join("\r\n") + "\r\n";
    }

    // ---------------------------------------------------------------- interaction
    function local(ev) {
      var r = E.canvas.getBoundingClientRect();
      return { x: ev.clientX - r.left, y: ev.clientY - r.top };
    }
    function inPlot(g, p) { return p.x >= g.left && p.x <= g.left + g.pw && p.y >= g.top && p.y <= g.top + g.ph; }
    function hitMark(p) {
      var best = null;
      for (var i = S.marksDrawn.length - 1; i >= 0; i--) {
        var m = S.marksDrawn[i];
        if (p.x >= m.x0 && p.x <= m.x1 && p.y >= m.y0 && p.y <= m.y1) { best = m; break; }
      }
      return best;
    }
    function hitAll(p) {
      return S.marksDrawn.filter(function (m) { return p.x >= m.x0 && p.x <= m.x1 && p.y >= m.y0 && p.y <= m.y1; });
    }
    function speciesById(id) {
      for (var i = 0; i < S.species.length; i++) if (String(S.species[i].id) === String(id)) return S.species[i];
      return null;
    }
    function cellValue(t, y) {
      var map = curMap();
      if (!map || map.yscale !== S.yscale) return null;
      var log = map.yscale === "log";
      var cx = Math.floor((t - map.t0) / (map.t1 - map.t0) * map.nx);
      var cy = Math.floor((Yf(y, log) - Yf(map.y0, log)) / (Yf(map.y1, log) - Yf(map.y0, log)) * map.ny);
      if (cx < 0 || cx >= map.nx || cy < 0 || cy >= map.ny) return null;
      return map.grid[cy * map.nx + cx];
    }
    function showTip(p) {
      var g = geom(), v = curView();
      if (!v || !inPlot(g, p) || S.drag) { E.tip.style.display = "none"; return; }
      var P = toPx(g, v);
      var t = P.t(p.x), y = P.v(p.y);
      var val = cellValue(t, y);
      var rows = [];
      rows.push(["RT", fmtN(t, 3) + " min"]);
      rows.push(S.kind === "mz" ? ["m/z", fmtN(y, y >= 1000 ? 2 : 3)] : ["中性质量", fmtMass(y) + " Da"]);
      rows.push(["强度", val == null ? "—" : fmtI(val) + "（格内总和）"]);
      E.tip.innerHTML = "";
      rows.forEach(function (r) {
        var d = h("div");
        d.appendChild(h("span", "hm-tk", r[0] + " "));
        d.appendChild(h("span", "hm-v", r[1]));
        E.tip.appendChild(d);
      });
      var hits = hitAll(p), seen = {};
      hits.forEach(function (m) {
        if (seen[m.id + "|" + m.z]) return;
        seen[m.id + "|" + m.z] = true;
        var s = speciesById(m.id);
        if (!s) return;
        var d = h("div");
        var sw = h("span");
        sw.style.cssText = "display:inline-block;width:10px;height:3px;margin-right:5px;vertical-align:middle;background:" + speciesColor(s.id);
        d.appendChild(sw);
        d.appendChild(document.createTextNode((s.name || "#" + s.id) + " · " + fmtMass(s.mass) + " Da" +
          (S.kind === "mz" && m.z != null ? " · z = " + Math.abs(m.z) + (m.status && m.status !== "listed" && STATUS_ZH[m.status] ? "（" + STATUS_ZH[m.status] + "）" : "") : "")));
        d.setAttribute("data-tip-species", String(s.id));
        E.tip.appendChild(d);
      });
      E.tip.style.display = "block";
      var tw = E.tip.offsetWidth, th = E.tip.offsetHeight;
      var x = p.x + 14, yy = p.y + 14;
      if (x + tw > g.width - 4) x = p.x - tw - 12;
      if (yy + th > g.height - 4) yy = p.y - th - 12;
      E.tip.style.left = Math.max(0, x) + "px";
      E.tip.style.top = Math.max(0, yy) + "px";
      setHover(hits.length ? hits[hits.length - 1].id : null);
    }
    function onDown(ev) {
      if (S.noRun || !curView()) return;
      var g = geom(), p = local(ev);
      if (!inPlot(g, p)) return;
      E.plot.focus({ preventScroll: true });
      ev.preventDefault();
      var pan = ev.button === 2 || (ev.button === 0 && S.space);
      if (ev.button !== 0 && ev.button !== 2) return;
      S.drag = { mode: pan ? "pan" : "box", x0: p.x, y0: p.y, x1: p.x, y1: p.y, view: Object.assign({}, curView()), moved: false, pushed: false };
      if (pan) E.plot.classList.add("hm-panning");
      E.tip.style.display = "none";
      try { E.canvas.setPointerCapture(ev.pointerId); } catch (e) { /* not a pointer event */ }
    }
    function onMove(ev) {
      var p = local(ev);
      var d = S.drag;
      if (!d) { showTip(p); return; }
      var g = geom();
      d.x1 = clamp(p.x, g.left, g.left + g.pw);
      d.y1 = clamp(p.y, g.top, g.top + g.ph);
      if (Math.abs(p.x - d.x0) > 3 || Math.abs(p.y - d.y0) > 3) d.moved = true;
      if (d.mode === "pan" && d.moved) {
        if (!d.pushed) { S.stack[S.kind].push(Object.assign({}, d.view)); d.pushed = true; }
        var v = d.view, log = S.yscale === "log";
        var dt = (p.x - d.x0) / g.pw * (v.t1 - v.t0);
        var dy = (p.y - d.y0) / g.ph * (Yf(v.y1, log) - Yf(v.y0, log));
        var nv = { t0: v.t0 - dt, t1: v.t1 - dt, y0: log ? v.y0 * Math.exp(dy) : v.y0 + dy, y1: log ? v.y1 * Math.exp(dy) : v.y1 + dy };
        S.view[S.kind] = clampView(nv, S.full[S.kind]);
        syncRange();
        scheduleMap();
      }
      draw();
    }
    function onUp(ev) {
      var d = S.drag;
      if (!d) return;
      S.drag = null;
      E.plot.classList.remove("hm-panning");
      try { E.canvas.releasePointerCapture(ev.pointerId); } catch (e) { /* not a pointer event */ }
      var g = geom();
      if (d.mode === "box") {
        var dx = Math.abs(d.x1 - d.x0), dy = Math.abs(d.y1 - d.y0);
        if (dx >= 5 || dy >= 5) {
          var P = toPx(g, d.view), v = Object.assign({}, d.view);
          if (dx >= 5) { v.t0 = P.t(Math.min(d.x0, d.x1)); v.t1 = P.t(Math.max(d.x0, d.x1)); }
          if (dy >= 5) { v.y0 = P.v(Math.max(d.y0, d.y1)); v.y1 = P.v(Math.min(d.y0, d.y1)); }
          setView(v, true);
          return;
        }
        if (ev.button === 0) scheduleClick(local(ev));
      }
      draw();
    }
    function scheduleClick(p) {
      clearTimeout(S.clickTimer);
      S.clickTimer = setTimeout(function () { doClick(p); }, 280);
    }
    function doClick(p) {
      var g = geom(), v = curView();
      if (!v || !inPlot(g, p)) return;
      var m = hitMark(p);
      var bus = LCMS.bus;
      if (m) {
        S.selected = m.id;
        renderLegend();
        draw();
        if (bus) bus.emit("species:select", { species_id: m.id, id: m.id, source: "heatmap" });
        return;
      }
      var P = toPx(g, v), t = P.t(p.x), y = P.v(p.y);
      var payload = S.kind === "mz" ? { rt: t, mz: y, polarity: S.polarity, source: "heatmap" } : { rt: t, mass: y, polarity: S.polarity, source: "heatmap" };
      if (bus) bus.emit("viewer:goto", payload);
    }
    function onDbl(ev) {
      clearTimeout(S.clickTimer);
      var g = geom(), p = local(ev);
      if (!inPlot(g, p)) return;
      ev.preventDefault();
      fullView();
    }
    var lastWheel = 0;
    function onWheel(ev) {
      var g = geom(), p = local(ev), v = curView();
      if (!v || !inPlot(g, p)) return;
      ev.preventDefault();
      var delta = ev.deltaY || ev.deltaX || 0;
      if (ev.deltaMode === 1) delta *= 30;
      if (!delta) return;
      var f = Math.exp(clamp(delta, -400, 400) * 0.0015);
      var now = Date.now();
      if (now - lastWheel > 600) { S.stack[S.kind].push(Object.assign({}, v)); if (S.stack[S.kind].length > 100) S.stack[S.kind].shift(); }
      lastWheel = now;
      var P = toPx(g, v), nv = Object.assign({}, v);
      if (ev.shiftKey) {
        var log = S.yscale === "log", c = Yf(P.v(p.y), log), a = Yf(v.y0, log), b = Yf(v.y1, log);
        var na = c - (c - a) * f, nb = c + (b - c) * f;
        nv.y0 = log ? Math.exp(na) : na; nv.y1 = log ? Math.exp(nb) : nb;
      } else {
        var tc = P.t(p.x);
        nv.t0 = tc - (tc - v.t0) * f; nv.t1 = tc + (v.t1 - tc) * f;
      }
      S.view[S.kind] = clampView(nv, S.full[S.kind]);
      syncRange();
      draw();
      scheduleMap();
    }
    function onKey(ev) {
      if (ev.key === " " || ev.code === "Space") {
        // a release always ends the Space pan, wherever the pointer or the focus is by then
        if (ev.type === "keyup") S.space = false;
        if (ev.target && /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(ev.target.tagName)) return;
        if (!E.plot.matches(":hover") && document.activeElement !== E.plot) return;
        S.space = ev.type === "keydown";
        ev.preventDefault();
      } else if (ev.key === "Escape" && S.drag) { S.drag = null; E.plot.classList.remove("hm-panning"); draw(); }
    }
    function onLeave() { if (!S.drag) { E.tip.style.display = "none"; setHover(null); } }
    E.canvas.addEventListener("pointerdown", onDown);
    E.canvas.addEventListener("pointermove", onMove);
    E.canvas.addEventListener("pointerup", onUp);
    E.canvas.addEventListener("pointercancel", function () { S.drag = null; draw(); });
    E.canvas.addEventListener("dblclick", onDbl);
    E.canvas.addEventListener("wheel", onWheel, { passive: false });
    E.canvas.addEventListener("contextmenu", function (ev) { ev.preventDefault(); });
    E.canvas.addEventListener("pointerleave", onLeave);
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKey);
    var ro = null, lastSize = "";
    function onResize() {
      var k = E.plot.clientWidth + "x" + E.plot.clientHeight;
      if (k === lastSize || S.destroyed) return;
      lastSize = k;
      draw();
      if (E.plot.clientWidth > 0) scheduleMap();
    }
    if (typeof ResizeObserver === "function") { ro = new ResizeObserver(onResize); ro.observe(E.plot); }
    else window.addEventListener("resize", onResize);

    // ---------------------------------------------------------------- run state
    function showNoRun(on) {
      S.noRun = !!on;
      E.bars.forEach(function (b) { b.style.display = on ? "none" : ""; });
      E.body.style.display = on ? "none" : "";
      E.hint.style.display = on ? "none" : "";
      E.noRun.style.display = on ? "" : "none";
      if (!on) syncControls(); else E.note.style.display = "none";
    }
    function start() {
      var hasRun = !!runInfo() || !!S.getMap;
      if (!runInfo() && !S.bundle) { showNoRun(true); return; }
      showNoRun(!hasRun);
      var pols = polarities();
      if (S.polarity == null || pols.indexOf(S.polarity) < 0) S.polarity = pols[0];
      S.full.mz = fullMz();
      fullNeutral(false);
      if (!S.view.mz) S.view.mz = Object.assign({}, S.full.mz);
      if (!S.view.neutral) S.view.neutral = clampView(speciesSpanView(), S.full.neutral);
      syncControls();
      renderLegend();
      draw();
      lastSize = E.plot.clientWidth + "x" + E.plot.clientHeight;
      scheduleMap(0);
    }
    function reset(o) {
      o = o || {};
      S.runInfo = o.runInfo || null;
      S.bundle = o.bundle || null;
      S.species = speciesOf(S.bundle);
      S.hidden = {}; S.selected = null; S.hover = null;
      computeColors();
      S.view = { mz: null, neutral: null }; S.full = { mz: null, neutral: null }; S.stack = { mz: [], neutral: [] };
      S.thr = {}; S.maps = {}; S.imgs = {}; S.polarity = null; S.error = null;
      if (S.species.length || S.bundle) { var mc = methodCharges(); S.zmin = mc[0]; S.zmax = mc[1]; }
      start();
    }
    // zoom to a species (and show it highlighted)
    function focus(p) {
      p = p || {};
      if (p.kind === "mz" || p.kind === "neutral") setKind(p.kind);
      var s = p.species_id != null ? speciesById(p.species_id) : null;
      if (!s) return;
      var sp = polOf(s.polarity);
      if (sp && sp !== S.polarity) setPolarity(sp);
      S.selected = s.id;
      delete S.hidden[s.id];
      var t0 = s.rt_start != null ? s.rt_start : s.rt_apex, t1 = s.rt_end != null ? s.rt_end : s.rt_apex;
      var pad = Math.max(0.1, (t1 - t0) * 0.6);
      var v = { t0: t0 - pad, t1: t1 + pad };
      if (S.kind === "mz") {
        var mzs = stateList(s, carrier()).map(function (x) { return x.mz; });
        var lo = Math.min.apply(null, mzs), hi = Math.max.apply(null, mzs);
        if (!isFinite(lo)) { lo = 0; hi = 0; }
        var pm = Math.max(5, (hi - lo) * 0.1);
        v.y0 = lo - pm; v.y1 = hi + pm;
      } else {
        v.y0 = s.mass * 0.9; v.y1 = s.mass * 1.1;
      }
      renderLegend();
      setView(v, true);
    }

    var inst = {
      setSpecies: setSpecies,
      setTheme: setTheme,
      redraw: function (rebin) { onResize(); draw(); if (rebin) scheduleMap(0); },
      toSVG: toSVG,
      toPNG: toPNG,
      toCSV: toCSV,
      exportFile: exportFile,
      reset: reset,
      focus: focus,
      select: function (id) { S.selected = id == null ? null : id; renderLegend(); draw(); },
      setExclude: function (w) { S.excludeSrc = w || null; syncControls(); if (S.hideExcluded) scheduleMap(0); },
      setKind: setKind,
      setPolarity: setPolarity,
      setView: function (v) { var c = curView(); setView(Object.assign({}, c, v), true); },
      getView: function () { return Object.assign({ kind: S.kind, polarity: S.polarity, yscale: S.yscale }, curView()); },
      getMap: curMap,
      thresholds: function () { var t = thr(); return { floor: t.floor, ceiling: t.ceiling }; },
      /** Ids of the species with no cell of the current map above the display threshold (empty boxes). */
      belowFloor: function () { return Object.keys(belowIds().ids); },
      setResolution: function (r) { S.resolution = r || null; scheduleMap(0); },
      // colour index of each species ({id: index}, 0-based) and its colour in the current theme
      colorIndices: function () { var o = {}; Object.keys(S.colorIdx).forEach(function (k) { o[k] = S.colorIdx[k]; }); return o; },
      colors: function (themeName) {
        var t = themeName === "dark" ? THEME_DARK : themeName === "light" ? THEME_LIGHT : S.theme, o = {};
        S.species.forEach(function (sp) { o[sp.id] = speciesColor(sp.id, t); });
        return o;
      },
      geometry: geom,
      stats: S.stats,
      state: S,
      destroy: function () {
        S.destroyed = true;
        clearTimeout(S.timer); clearTimeout(S.clickTimer);
        if (ro) ro.disconnect(); else window.removeEventListener("resize", onResize);
        if (themeObs) themeObs.disconnect();
        window.removeEventListener("keydown", onKey);
        window.removeEventListener("keyup", onKey);
        closeMenu();
        if (root.parentNode) root.parentNode.removeChild(root);
      },
    };
    S.theme = readTheme();
    if (S.bundle) { S.species = speciesOf(S.bundle); var mc0 = methodCharges(); S.zmin = mc0[0]; S.zmax = mc0[1]; }
    computeColors();
    start();
    return inst;
  }

  // ================================================================ the page's tab
  var page = null;
  function pageGetMap(req) {
    var v = LCMS.view;
    if (v && typeof v.heatmap === "function") return v.heatmap(req);
    var st = LCMS.heatmapStore;
    if (st && core()) {
      return new Promise(function (resolve, reject) {
        try { resolve(core().handle(st, req)); } catch (e) { reject(e); }
      });
    }
    return Promise.reject({ code: "E_INPUT", message: "no run open", message_zh: "尚未打开数据文件" });
  }
  function pageExclude(pol) {
    var s = LCMS.store;
    var e = s && (s.ticExcludeWindows || s.ticExclude ||
      (s.bundle && s.bundle.tic_exclude && s.bundle.tic_exclude.entries));
    if (typeof e === "function") return e(pol);
    if (!Array.isArray(e) || !e.length) return null;
    if (e[0] && (e[0].lo != null || e[0].hi != null)) return e;
    if (window.LCMSTic && typeof window.LCMSTic.windows === "function") return window.LCMSTic.windows(e, pol);
    return null;
  }
  function mountPage(el) {
    if (page && page.el === el) return page.inst;
    if (page) page.inst.destroy();
    var s = LCMS.store || {};
    var inst = mount(el, { bundle: s.bundle || null, runInfo: s.runInfo || null, getMap: pageGetMap, exclude: pageExclude });
    page = { el: el, inst: inst };
    var bus = LCMS.bus;
    if (bus && !mountPage.wired) {
      mountPage.wired = true;
      bus.on("run:opened", function (p) { if (page) page.inst.reset({ runInfo: (p && p.runInfo) || (LCMS.store && LCMS.store.runInfo) || null, bundle: null }); });
      bus.on("process:done", function (p) { if (page && p && p.bundle) page.inst.setSpecies(p.bundle); });
      bus.on("results:cleared", function () { if (page) page.inst.setSpecies(null); });
      bus.on("species:select", function (p) { if (page && p && p.source !== "heatmap") page.inst.select(p.species_id != null ? p.species_id : null); });
      bus.on("theme:changed", function () { if (page) page.inst.setTheme(); });
      bus.on("tab:show", function (p) { if (page && p && p.name === "heatmap") page.inst.redraw(true); });
      bus.on("heatmap:show", function (p) { if (page) page.inst.focus(p || {}); });
      bus.on("tic:exclude-changed", function (p) { if (page) page.inst.setExclude((p && p.windows) || pageExclude); });
    }
    return inst;
  }

  LCMS.ui.heatmap = { mount: mount, mountPage: mountPage, THEME_LIGHT: THEME_LIGHT, THEME_DARK: THEME_DARK };
})();

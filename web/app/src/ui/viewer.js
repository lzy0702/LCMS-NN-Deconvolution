/*
 * lcmsdeconv web: free viewer 「自由浏览」 (classic script; registers LCMS.ui.viewer).
 *
 * In #viewer-root: TIC/BPC and UV traces of the open run (LCMS.view.chromatograms) for one polarity;
 * a click on a trace shows the scan at that time (LCMS.view.scanAt), Shift + drag shows the averaged
 * spectrum of the range (LCMS.view.spectrum, 显示用; zoomed in, the m/z range in view is averaged again
 * with more points where the first answer was cut down); a click on a spectrum peak, or an m/z typed with
 * its tolerance, adds an EIC (LCMS.view.eic) to the list drawn together. An overlay switch marks the
 * species of the result (RT windows on the traces, state m/z on the spectrum). Notes have scope
 * "viewer". The peak clicked last on the spectrum can be added to the settings' list of ions left
 * out of the TIC (regions.tic_exclude; 「从 TIC 中排除此离子」: m/z of the peak ± 0.05 Da, the
 * polarity shown, one isotope peak; LCMS.ui.settings.addTicExclude, which emits
 * tic:exclude-changed); the TIC plot then offers 全部离子 / 已排除背景离子 (plots.js).
 *
 * Pinned spectra (对比谱图): 「固定此谱」 on the spectrum's toolbar, the P key or the viewer:pin event
 * keep the spectrum shown (a scan or a range's average) as a definition {kind, rt | rt0, rt1,
 * polarity, slot, ...} in the review (LCMS.store.pins / setPins: draft, review file; held here
 * where the store has no such API). Up to 8, each with the lowest free slot of the categorical
 * palette (--plot-cat-<slot>, kept until removed). They are drawn under the live spectrum in RT
 * order as plots with id "spectrum-pin" (the live one stays "spectrum"), their data read again from
 * the View worker (base reads on the plain queue, zoomed detail on channel viewer-pin-<id>-detail),
 * marked on the RT plots in their colour and number, and linked in m/z (sync group viewer-mz,
 * 「联动 m/z」). The y axis of every spectrum panel is 相对强度 / 绝对强度 / 统一纵轴 (plots.js
 * spec.y.relative with relGroup viewer-spectra / spec.y.shared); 紧凑 shares the window's height
 * among the pinned panels (the bar stays at the top of the viewer while they scroll by); those
 * choices and the link are kept in the browser (lcmsdeconv.web.viewer). A new spectrum note records the spectrum it was made on (note.spectrum)
 * and shows on that spectrum's panel only. After processing, the live spectrum and every pin are
 * read again from the processed run.
 * Listens to run:opened, process:done, viewer:goto, viewer:pin, note:changed, review:changed,
 * note:new.
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};

  var SYNC = "viewer-rt";
  var RT_PLOTS = { tic: 1, bpc: 1, uv: 1, eic: 1, deconv: 1 };
  // Colours are references to the page's colour tokens (resolved by the plot module in the current
  // theme; exported images use the light theme): slot i of the categorical palette is --plot-cat-i.
  function tok(name) { var P = LCMS.ui.plots; return P && P.cssVar ? P.cssVar(name) : "var(" + name + ")"; }
  function cat(i) { return tok("--plot-cat-" + i); }
  // TIC and BPC: one trace each on a plot of its own, in the neutral trace ink, so that the
  // categorical colours stay with the pins marked on them (谱 1 in --plot-cat-1, …)
  var TRACE_COLORS = { tic: tok("--plot-trace"), bpc: tok("--plot-trace") };
  // species in the free viewer's spectrum: the page's categorical order
  var SPECIES_COLORS = [cat(1), cat(2), cat(3), cat(4), cat(5), cat(6), cat(7), cat(8)];
  var UV_COLORS = [tok("--plot-trace"), cat(7), cat(6), cat(8)];
  var EIC_COLORS = [cat(1), cat(2), cat(3), cat(4), cat(5), cat(6), cat(7), cat(8)];

  // pinned spectra: one sync group for the m/z axes of the live spectrum and the pins with data
  var PIN_SYNC = "viewer-mz";
  // and one y zoom for them while linked
  var PIN_Y_ZOOM = "viewer-spectra-yzoom";
  var PIN_Y_SHARED = "viewer-mz-y";   // the common y axis of 统一纵轴
  var PIN_REL = "viewer-spectra";     // the relative axes compared for 「低信号」
  var MAX_PINS = 8;                   // the categorical palette has 8 colours, never cycled
  // min: two spectra are the same when their times agree within tol(): TOL_MAX (6 ms), or half
  // the run's shortest median scan interval of a polarity where scans come faster than that
  // (neighbouring scans of a fast run stay two spectra)
  var TOL_MAX = 1e-4;
  var COMPACT_MIN = 56;               // px: the lowest plot of a pinned panel in 紧凑
  var PANEL_CHROME = 32;              // px: a panel's title row and margin
  var PREF_KEY = "lcmsdeconv.web.viewer";
  var Y_MODES = ["rel", "abs", "common"];
  var Y_ZH = { rel: "相对强度", abs: "绝对强度", common: "统一纵轴" };

  var st = {
    root: null, els: {}, plots: {}, chroms: [], polarity: null, show: { tic: true, bpc: true, uv: true },
    uvAligned: true, speciesOverlay: false, eics: [], eicSeq: 0, spectrum: null, sel: null, pick: null,
    loading: null, loadingFor: null, loadedFor: null, localNotes: [], lastBundle: null, layoutH: 0, gen: 0,
    // pins: id -> {id, def, data, plot, box, gen, keepRange, specKey}; localPins: the definitions
    // where the store keeps none; handover: data of a pin made from the live spectrum
    pins: {}, localPins: [], handover: {}, pinSeq: 0, dataSeq: 0, syncQueued: false, pinStatus: "",
    yMode: "rel", linked: true, compact: false, peakLabels: true, prefsRead: false, liveKeep: null, liveZoomKeep: null, tol: 0,
    // 扣背景: liveBg {rt0, rt1} taken off every live spectrum; bgCache: polarity|rt0|rt1 -> the
    // promise of its averaged spectrum; bgPick {target: "live" | pin id} while a range is picked
    liveBg: null, bgCache: {}, bgPick: null, liveSeq: 0,
  };
  function tol() { return st.tol > 0 ? st.tol : TOL_MAX; }
  // half the shortest median scan interval among the run's TIC / BPC traces, at most TOL_MAX
  function scanTol(chroms) {
    var best = TOL_MAX;
    chroms.forEach(function (c) {
      if (c.kind !== "tic" && c.kind !== "bpc") return;
      var t = c.t, d = [];
      for (var i = 1; i < t.length; i++) if (t[i] > t[i - 1]) d.push(t[i] - t[i - 1]);
      if (d.length < 2) return;
      d.sort(function (a, b) { return a - b; });
      best = Math.min(best, d[d.length >> 1] / 2);
    });
    return best;
  }
  var NO_RUN = "尚未打开数据文件。在「处理」页选择 mzML / mzMLb 文件后，即可在这里浏览整个运行（处理前、处理中均可）。";

  function P() { return LCMS.ui.plots; }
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
  // a labelled control with its "?" right beside it (outside the label); the control alone
  // where there is no help panel
  function withHelp(lab, id, label) {
    var q = helpBtn(id, label, { target: lab });
    if (!q) return lab;
    var g = h("span", "vw-g");
    g.appendChild(lab);
    g.appendChild(q);
    return g;
  }
  function fmt(v, d) { return v == null || !isFinite(v) ? "—" : Number(v).toFixed(d); }
  function pol(v) {
    if (v === 1 || v === -1) return v;
    if (v == null) return null;
    if (typeof v === "string") return /^(neg|-)/i.test(v) ? -1 : 1;
    return v < 0 ? -1 : 1;
  }
  function polZh(p) { return pol(p) < 0 ? "负离子" : "正离子"; }
  function view() { return LCMS.view || null; }
  function store() { return LCMS.store || null; }
  // The page's store holds the result of the open run (null once another run is opened); the result
  // handed over with process:done is used only where there is no store.
  function getBundle() {
    var s = store();
    if (s && "bundle" in s) return s.bundle || null;
    return st.lastBundle;
  }
  function runInfo() {
    var s = store();
    var b = getBundle();
    return (s && s.runInfo) || (b && b.run) || null;
  }
  function runName() { var r = runInfo(); return (r && r.name) || "run"; }
  function base(plotId) {
    var ex = LCMS.ui.plotexport;
    var n = runName() + "_自由浏览_" + plotId;
    return ex ? ex.sanitize(n) : n;
  }
  // The UV-to-MS delay the result draws UV traces with (UV time - delay = MS time), or null.
  function uvDelay() {
    var b = getBundle();
    if (!b) return null;
    var d = b.uv_delay;
    if (d && d.delay_min != null && isFinite(d.delay_min) && d.delay_from !== "none") return +d.delay_min;
    if (!b.species) return null;
    var keys = Object.keys(b.species);
    for (var i = 0; i < keys.length; i++) {
      var v = b.species[keys[i]].view;
      if (v && v.uv && v.uv.delay_min != null && isFinite(v.uv.delay_min) && v.uv.delay_from !== "none") return +v.uv.delay_min;
    }
    return null;
  }
  function uvDelayLabel() {
    var b = getBundle();
    return (b && b.uv_delay && b.uv_delay.label_zh) || "";
  }

  // ---------------------------------------------------------------- notes
  function allNotes() {
    var s = store();
    var notes = s && s.review && Array.isArray(s.review.notes) ? s.review.notes : [];
    return notes.concat(st.localNotes);
  }
  function viewerNotes() { return allNotes().filter(function (n) { return n.scope === "viewer"; }); }
  function rtNotes(offset) {
    return viewerNotes().filter(function (n) { return RT_PLOTS[n.plot]; }).map(function (n) {
      return { id: n.id, x: Array.isArray(n.x) ? [n.x[0] + offset, n.x[1] + offset] : n.x + offset, text: n.text };
    });
  }
  // The spectrum notes of a panel: those made on that spectrum (note.spectrum, same rule as the
  // pins' dedupe); the live panel also shows the older notes without a spectrum, of the polarity
  // shown.
  function notesFor(def, isLive) {
    return viewerNotes().filter(function (n) {
      if (n.plot !== "spectrum") return false;
      if (n.spectrum) return !!def && sameSpectrum(n.spectrum, def);
      return !!isLive && (n.polarity == null || pol(n.polarity) === st.polarity);
    }).map(function (n) { return { id: n.id, x: n.x, y: n.y, text: n.text }; });
  }
  function uvOffset() { var d = uvDelay(); return d != null && !st.uvAligned ? d : 0; }
  // def: the spectrum a spectrum note is made on (a definition, or a function giving the live one)
  function onNoteFor(plotId, def) {
    return function (note) {
      var x = note.x;
      if (plotId === "uv") {
        var off = uvOffset();
        x = Array.isArray(x) ? [x[0] - off, x[1] - off] : x - off;
      }
      var n = { scope: "viewer", plot: plotId, x: x, text: note.text };
      if (note.y != null) n.y = note.y;
      var d = typeof def === "function" ? def() : def;
      if (plotId === "spectrum" && d) {
        n.polarity = d.polarity;
        n.spectrum = specRef(d);
      } else if (st.polarity != null) n.polarity = st.polarity;
      var s = store();
      if (s && typeof s.addNote === "function") s.addNote(n);
      else { n.id = "v" + Date.now() + "-" + st.localNotes.length; st.localNotes.push(n); }
      refreshNotes();
    };
  }
  function removeNote(id) {
    var s = store();
    if (s && typeof s.removeNote === "function") s.removeNote(id);
    st.localNotes = st.localNotes.filter(function (n) { return n.id !== id; });
    refreshNotes();
  }
  function refreshNotes() {
    if (!st.root) return;
    if (st.plots.chrom) st.plots.chrom.setNotes(rtNotes(0));
    if (st.plots.bpc) st.plots.bpc.setNotes(rtNotes(0));
    if (st.plots.uv) st.plots.uv.setNotes(rtNotes(uvOffset()));
    if (st.plots.eic) st.plots.eic.setNotes(rtNotes(0));
    if (st.plots.spectrum) st.plots.spectrum.setNotes(notesFor(liveDef(), true));
    recs().forEach(function (r) { if (r.plot) r.plot.setNotes(notesFor(r.def, false)); });
    renderNoteList();
  }
  // where a spectrum note was made, for the note list
  function specWhere(s) {
    if (!s) return "";
    return s.kind === "scan" ? " · 扫描 RT " + fmt(s.rt, 3) : " · RT " + fmt(s.rt0, 2) + "–" + fmt(s.rt1, 2) + " 平均";
  }
  function renderNoteList() {
    var el = st.els.notes;
    if (!el) return;
    el.innerHTML = "";
    var notes = viewerNotes();
    el.appendChild(h("h4", null, "自由浏览标注（" + notes.length + "）"));
    if (!notes.length) return;
    var ul = h("ul");
    notes.forEach(function (n) {
      var li = h("li");
      li.setAttribute("data-note", n.id || "");
      var isSpec = n.plot === "spectrum";
      var d = isSpec ? 3 : 2;
      var where = Array.isArray(n.x) ? fmt(Math.min(n.x[0], n.x[1]), d) + "–" + fmt(Math.max(n.x[0], n.x[1]), d) : fmt(n.x, d);
      li.appendChild(h("span", "vw-nk", (isSpec ? "[质谱" + specWhere(n.spectrum) + "] m/z " : "[" + (n.plot || "").toUpperCase() + "] RT ") + where + (isSpec ? "" : " min")));
      li.appendChild(h("span", "vw-nt", n.text || ""));
      var go = h("button", "vw-lnk", "跳转");
      go.type = "button";
      go.addEventListener("click", function (e) { e.stopPropagation(); zoomToNote(n); });
      var del = h("button", "vw-lnk vw-del", "删除");
      del.type = "button";
      del.addEventListener("click", function (e) { e.stopPropagation(); removeNote(n.id); });
      li.appendChild(go);
      li.appendChild(del);
      li.addEventListener("click", function () { zoomToNote(n); });
      ul.appendChild(li);
    });
    el.appendChild(ul);
  }
  // 跳转: a note made on a spectrum goes to the panel showing that spectrum; when none does, that
  // spectrum is shown as the live one (in its polarity), then zoomed
  function zoomToNote(n) {
    var isSpec = n.plot === "spectrum";
    var a, b;
    if (Array.isArray(n.x)) {
      a = Math.min(n.x[0], n.x[1]); b = Math.max(n.x[0], n.x[1]);
      var pad = Math.max((b - a) * 0.6, isSpec ? 0.2 : 0.05);
      a -= pad; b += pad;
    } else {
      var half = isSpec ? 2 : 0.5;
      a = n.x - half; b = n.x + half;
    }
    var s = isSpec ? n.spectrum : null;
    if (!s) {
      var plot = isSpec ? st.plots.spectrum : st.plots.chrom;
      if (plot) plot.setXRange(a, b);
      return Promise.resolve(!!plot);
    }
    var live = liveDef();
    if (live && st.plots.spectrum && sameSpectrum(live, s)) {
      st.plots.spectrum.setXRange(a, b);
      reveal(st.els.spectrum);
      return Promise.resolve(true);
    }
    var rec = shownRecs().filter(function (r) { return r.plot && sameSpectrum(r.def, s); })[0];
    if (rec) {
      rec.plot.setXRange(a, b);
      reveal(rec.box);
      return Promise.resolve(true);
    }
    var p = pol(s.polarity);
    if (p != null && p !== st.polarity) setPolarity(p);
    var go = s.kind === "scan" ? showScan(s.rt) : showRange(s.rt0, s.rt1);
    return go.then(function (r) {
      if (!r || !st.plots.spectrum) return false;
      st.plots.spectrum.setXRange(a, b);
      reveal(st.els.spectrum);
      return true;
    });
  }

  // ---------------------------------------------------------------- layout
  function ensureCss() {
    if (document.getElementById("lcms-viewer-css")) return;
    var s = document.createElement("style");
    s.id = "lcms-viewer-css";
    var F = P().FONT_FAMILY;
    var v = P().cssVar;   // the page's colour tokens (light values where the page defines none)
    s.textContent = [
      ".vw{font-family:" + F + ";font-size:13px;color:" + v("--fg") + ";padding:6px 10px 16px 10px;max-width:100%;box-sizing:border-box}",
      ".vw-bar{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;margin:0 0 6px 0;font-size:12px}",
      ".vw-bar label{display:inline-flex;gap:4px;align-items:center;white-space:nowrap}",
      ".vw-bar select,.vw-bar input{font:12px " + F + ";padding:1px 4px;border:1px solid " + v("--control-border") + ";border-radius:3px;background:" + v("--bg") + ";color:" + v("--fg") + "}",
      ".vw-bar input[type=number]{width:96px}",
      ".vw-bar .vw-g{display:inline-flex;gap:6px;align-items:center}",
      ".vw-bar .vw-l{color:" + v("--muted") + "}",
      ".vw-btn{font:12px/1.4 " + F + ";padding:1px 9px;border:1px solid " + v("--control-border") + ";border-radius:4px;background:" + v("--bg") + ";cursor:pointer;color:" + v("--fg") + "}",
      ".vw-btn:hover{background:" + v("--hover") + "}",
      ".vw-btn.vw-primary{background:" + v("--accent") + ";border-color:" + v("--accent") + ";color:" + v("--on-accent") + "}",
      ".vw-btn[aria-pressed=true]{background:" + v("--sel") + ";border-color:" + v("--sel-line") + ";color:" + v("--fg") + "}",
      ".vw-hint{color:" + v("--muted") + ";font-size:12px;margin:0 0 6px 0}",
      ".vw-msg{color:" + v("--muted") + ";padding:20px 4px}",
      ".vw-eics{display:flex;flex-wrap:wrap;gap:4px 6px;margin:0 0 4px 0;font-size:12px}",
      ".vw-eic{display:inline-flex;align-items:center;gap:5px;padding:1px 4px 1px 8px;border:1px solid " + v("--line-strong") + ";border-radius:11px;background:" + v("--bg") + "}",
      ".vw-eic .vw-sw{display:inline-block;width:14px;height:3px;border-radius:1px}",
      ".vw-eic button{border:0;background:none;cursor:pointer;color:" + v("--bad") + ";font:12px " + F + ";padding:0 4px}",
      ".vw-notes{margin-top:4px;font-size:12px}",
      ".vw-notes h4{font-size:12px;margin:4px 0;color:" + v("--fg") + ";font-weight:600}",
      ".vw-notes ul{list-style:none;margin:0;padding:0}",
      ".vw-notes li{display:flex;gap:8px;align-items:center;padding:2px 4px;border-radius:4px;cursor:pointer}",
      ".vw-notes li:hover{background:" + v("--panel") + "}",
      ".vw-nk{color:" + v("--muted") + ";white-space:nowrap}",
      ".vw-nt{flex:1 1 auto}",
      ".vw-lnk{border:0;background:none;cursor:pointer;color:" + v("--info") + ";font:12px " + F + ";padding:0 4px}",
      ".vw-del{color:" + v("--bad") + "}",
      ".vw-err{color:" + v("--bad") + ";font-size:12px}",
      ".vw-eicbar{margin-top:8px}",
      // the viewer scrolls inside its own box (the page's pane around it does not scroll)
      ".vw-root{height:100%;overflow:auto;box-sizing:border-box}",
      ".vw-eicbar .vw-eict{font-weight:600;color:" + v("--fg") + ";font-size:13px}",
      ".vw-pick{margin:-4px 0 6px 0}",
      ".vw-pick .vw-pk{font-variant-numeric:tabular-nums}",
      ".vw-pick .vw-ok{color:" + v("--ok-text") + "}",
      // the bar of pinned spectra: one chip per pin (shown, colour and number, label, ×)
      ".vw-pins{margin:0 0 6px 0;padding:4px 0}",
      // the bar stays at the top while the panels scroll under it (wide screens only: on a
      // phone it would take too much of the height)
      "@media (min-width:700px){.vw-pinarea > .vw-pins{position:sticky;top:0;z-index:32;background:" + v("--bg") + ";border-bottom:1px solid " + v("--line") + "}}",
      ".vw-pins .vw-pt{font-weight:600;color:" + v("--fg") + ";font-size:13px}",
      ".vw-pinchips{display:inline-flex;flex-wrap:wrap;gap:4px 6px}",
      ".vw-pin{display:inline-flex;align-items:center;gap:4px;padding:0 0 0 2px;border:1px solid " + v("--line-strong") + ";border-radius:11px;background:" + v("--bg") + ";white-space:nowrap}",
      // hit areas of 24 px at least (the checkbox through its label, the × itself)
      ".vw-pin label{gap:4px;min-height:24px;padding:0 2px 0 4px;cursor:pointer}",
      ".vw-pin input{margin:0;width:16px;height:16px}",
      ".vw-pin .vw-pp{font-weight:700;width:.8em;text-align:center}",
      ".vw-pin .vw-sw{display:inline-block;width:12px;height:12px;border-radius:2px;flex:0 0 auto}",
      ".vw-pin .vw-pn{font-weight:600;font-variant-numeric:tabular-nums}",
      ".vw-pin .vw-pl{font-variant-numeric:tabular-nums}",
      ".vw-pin button{border:0;background:none;cursor:pointer;color:" + v("--bad") + ";font:14px " + F + ";min-width:24px;min-height:24px;padding:0;border-radius:11px}",
      ".vw-pin.vw-off .vw-pl,.vw-pin.vw-off .vw-pn{color:" + v("--muted") + ";text-decoration:line-through}",
      ".vw-pin.vw-off .vw-sw{opacity:.35}",
      ".vw-pin.vw-miss .vw-pl{color:" + v("--muted") + "}",
      ".vw-pinstack > div{margin:0}",
    ].join("\n");
    document.head.appendChild(s);
  }

  function buildDom() {
    var root = st.root;
    root.innerHTML = "";
    ensureCss();
    var wrap = h("div", "vw");
    root.appendChild(wrap);
    var bar = h("div", "vw-bar");
    // polarity
    var pg = h("label");
    pg.appendChild(h("span", "vw-l", "极性"));
    var polSel = h("select");
    polSel.setAttribute("data-ctl", "polarity");
    pg.appendChild(polSel);
    bar.appendChild(withHelp(pg, "viewer:polarity", "极性"));
    // traces
    var tg = h("span", "vw-g");
    tg.appendChild(h("span", "vw-l", "色谱"));
    ["tic", "bpc", "uv"].forEach(function (k) {
      var lab = h("label");
      var cb = h("input");
      cb.type = "checkbox";
      cb.checked = st.show[k];
      cb.setAttribute("data-ctl", "show-" + k);
      cb.addEventListener("change", function () { st.show[k] = cb.checked; renderChroms(true); });
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(k.toUpperCase()));
      tg.appendChild(lab);
    });
    var tq = helpBtn("viewer:traces", "色谱 TIC / BPC / UV");
    if (tq) tg.appendChild(tq);
    bar.appendChild(tg);
    var ovl = h("label");
    var ovcb = h("input");
    ovcb.type = "checkbox";
    ovcb.checked = st.speciesOverlay;
    ovcb.setAttribute("data-ctl", "species-overlay");
    ovcb.addEventListener("change", function () { st.speciesOverlay = ovcb.checked; applyOverlays(); });
    ovl.appendChild(ovcb);
    ovl.appendChild(document.createTextNode("显示物种标记"));
    ovl.title = "在色谱上标出结果中各物种的 RT 窗口，在质谱上标出该时间段内物种各电荷态的 m/z";
    bar.appendChild(withHelp(ovl, "viewer:species-overlay", "显示物种标记"));
    wrap.appendChild(bar);
    st.els.polSel = polSel;
    st.els.overlayCb = ovcb;
    polSel.addEventListener("change", function () { setPolarity(+polSel.value); });
    st.els.bar = bar;
    st.els.hint = h("div", "vw-hint", "单击色谱 = 该时刻的单次扫描谱 · Shift + 拖动 = 区间平均谱（显示用） · P = 固定当前谱 · 拖动 = 缩放 · 双击 = 复原 · 单击质谱峰 = 提取 EIC");
    wrap.appendChild(st.els.hint);
    st.els.msg = h("div", "vw-msg");
    wrap.appendChild(st.els.msg);
    // chromatograms, then the spectrum they select (in view without scrolling), then the EICs
    var body = h("div", "vw-body");
    wrap.appendChild(body);
    st.els.body = body;
    st.els.chrom = h("div");
    st.els.bpc = h("div");
    st.els.uv = h("div");
    st.els.spectrum = h("div");
    st.els.eic = h("div");
    body.appendChild(st.els.chrom);
    body.appendChild(st.els.bpc);
    body.appendChild(st.els.uv);
    body.appendChild(st.els.spectrum);
    // the peak clicked last on the spectrum: leave it out of the TIC
    var pick = h("div", "vw-bar vw-pick");
    pick.setAttribute("data-ctl", "pick");
    pick.style.display = "none";
    st.els.pickText = h("span", "vw-pk");
    var exBtn = h("button", "vw-btn", "从 TIC 中排除此离子");
    exBtn.type = "button";
    exBtn.setAttribute("data-ctl", "tic-exclude-peak");
    exBtn.title = "把该峰加入处理设置中的“从 TIC 中排除的离子”（m/z ± " + PICK_TOL_DA + " Da、当前极性、1 个同位素峰），用于流动相添加剂等一直存在的背景离子";
    exBtn.addEventListener("click", function () { excludePick(); });
    st.els.pickStatus = h("span", "vw-l");
    st.els.pickStatus.setAttribute("role", "status");
    pick.appendChild(h("span", "vw-l", "所选峰"));
    pick.appendChild(st.els.pickText);
    pick.appendChild(exBtn);
    var pq = helpBtn("viewer:tic-exclude-peak", "从 TIC 中排除此离子", { target: exBtn });
    if (pq) pick.appendChild(pq);
    pick.appendChild(st.els.pickStatus);
    st.els.pick = pick;
    body.appendChild(pick);
    // 手工计算 (manual.js): picked peaks' charge and mass, mass checks, their records
    st.els.manual = h("div", "vw-manual");
    body.appendChild(st.els.manual);
    if (LCMS.ui.manual) LCMS.ui.manual.mount(st.els.manual, manualHost());
    // pinned spectra: the bar, then their panels (the pick row stays right under the live spectrum)
    buildPinBar(body);
    st.els.pinStack = h("div", "vw-pinstack");
    st.els.pinStack.setAttribute("data-ctl", "pin-stack");
    st.els.pinStack.style.display = "none";
    st.els.pinArea.appendChild(st.els.pinStack);
    // EIC input row
    var er = h("div", "vw-bar vw-eicbar");
    er.appendChild(h("span", "vw-l vw-eict", "EIC"));
    var ml = h("label");
    ml.appendChild(h("span", "vw-l", "m/z"));
    var mz = h("input");
    mz.type = "number";
    mz.step = "any";
    mz.min = "0";
    mz.placeholder = "例如 1289.79";
    mz.setAttribute("data-ctl", "eic-mz");
    ml.appendChild(mz);
    er.appendChild(ml);
    var tl = h("label");
    tl.appendChild(h("span", "vw-l", "±"));
    var tol = h("input");
    tol.type = "number";
    tol.step = "any";
    tol.min = "0";
    tol.value = String(defaultTol().value);
    tol.style.width = "64px";
    tol.setAttribute("data-ctl", "eic-tol");
    tl.appendChild(tol);
    var unit = h("select");
    unit.setAttribute("data-ctl", "eic-unit");
    [["ppm", "ppm"], ["Da", "Da"]].forEach(function (o) {
      var op = h("option", null, o[1]);
      op.value = o[0];
      unit.appendChild(op);
    });
    unit.value = defaultTol().unit;
    tl.appendChild(unit);
    er.appendChild(tl);
    var add = h("button", "vw-btn vw-primary", "提取 EIC");
    add.type = "button";
    add.setAttribute("data-ctl", "eic-add");
    var clr = h("button", "vw-btn", "清除全部 EIC");
    clr.type = "button";
    clr.setAttribute("data-ctl", "eic-clear");
    er.appendChild(add);
    er.appendChild(clr);
    var eq = helpBtn("viewer:eic", "EIC m/z ± 容差", { target: [ml, tl, add, clr] });
    if (eq) er.appendChild(eq);
    var err = h("span", "vw-err");
    er.appendChild(err);
    st.els.eicHint = h("span", "vw-l", "单击上方质谱峰或输入 m/z 提取，可多条叠加显示");
    er.appendChild(st.els.eicHint);
    st.els.mz = mz;
    st.els.tol = tol;
    st.els.unit = unit;
    st.els.eicErr = err;
    function submit() {
      var v = parseFloat(mz.value);
      if (!(v > 0)) { err.textContent = "请输入有效的 m/z"; return; }
      err.textContent = "";
      addEic(v, parseFloat(tol.value), unit.value, { reveal: true });
    }
    add.addEventListener("click", submit);
    mz.addEventListener("keydown", function (e) { e.stopPropagation(); if (e.key === "Enter") submit(); });
    tol.addEventListener("keydown", function (e) { e.stopPropagation(); if (e.key === "Enter") submit(); });
    clr.addEventListener("click", function () { st.eics = []; renderEics(); });
    body.appendChild(er);
    st.els.eicList = h("div", "vw-eics");
    body.appendChild(st.els.eicList);
    body.appendChild(st.els.eic);
    st.els.notes = h("div", "vw-notes");
    body.appendChild(st.els.notes);
  }

  function defaultTol() {
    var r = runInfo();
    var kind = r && (r.instrument_kind || (r.instrument && r.instrument.kind)) || "";
    if (/orbitrap|ft|icr/i.test(kind)) return { value: 10, unit: "ppm" };
    if (/tof/i.test(kind)) return { value: 30, unit: "ppm" };
    return { value: 20, unit: "ppm" };
  }

  // ---------------------------------------------------------------- data
  function message(text) {
    if (!st.els.msg) return;
    st.els.msg.textContent = text || "";
    st.els.msg.style.display = text ? "" : "none";
  }
  // The page's store knows whether a run is open; without a store the data API is asked.
  function noRunOpen() {
    var s = store();
    return !!(s && "runInfo" in s && !s.runInfo && !getBundle());
  }
  // no run: the hint alone (no controls, no empty plots)
  function showControls(on) {
    ["bar", "hint", "body"].forEach(function (k) { if (st.els[k]) st.els[k].style.display = on ? "" : "none"; });
  }
  function showNoRun() {
    message(NO_RUN);
    showControls(false);
  }
  function runKey() { return runName() + "|" + (runInfo() && runInfo().file); }
  function load() {
    var v = view();
    if (!v || typeof v.chromatograms !== "function" || noRunOpen()) {
      showNoRun();
      return Promise.resolve(false);
    }
    showControls(true);
    var key = runKey();
    if (st.loadedFor === key && st.chroms.length) return Promise.resolve(true);
    if (st.loadingFor === key && st.loading) return st.loading;
    message("正在读取色谱…");
    st.loadingFor = key;
    var gen = st.gen;
    st.loading = Promise.resolve(v.chromatograms()).then(function (list) {
      if (gen !== st.gen) return false;
      st.loadingFor = null;
      st.chroms = (list || []).filter(function (c) { return c && c.t && c.t.length; });
      st.tol = scanTol(st.chroms);
      st.loadedFor = key;
      var pols = [];
      st.chroms.forEach(function (c) { var p = pol(c.polarity); if (p != null && pols.indexOf(p) < 0) pols.push(p); });
      var ri = runInfo();
      (ri && ri.polarities || []).forEach(function (p) { p = pol(p); if (pols.indexOf(p) < 0) pols.push(p); });
      if (!pols.length) pols.push(1);
      var sel = st.els.polSel;
      sel.innerHTML = "";
      pols.forEach(function (p) { var o = h("option", null, polZh(p)); o.value = String(p); sel.appendChild(o); });
      if (st.polarity == null || pols.indexOf(st.polarity) < 0) st.polarity = pols[0];
      sel.value = String(st.polarity);
      message(st.chroms.length ? "" : "该文件没有色谱数据。");
      renderChroms(false);
      renderEics();
      showApexScan();
      syncPins();    // the review's pinned spectra wait for the run's chromatograms
      return true;
    }, function (err) {
      if (gen !== st.gen) return false;
      st.loadingFor = null;
      // the data API's "no run open" is a state, not a failure
      if (err && err.code === "E_INPUT") showNoRun();
      else message("读取色谱失败：" + ((err && (err.message_zh || err.message)) || err));
      return false;
    });
    return st.loading;
  }

  function chromsOf(kind) {
    return st.chroms.filter(function (c) {
      if (c.kind !== kind) return false;
      if (kind === "uv") return true;
      return c.polarity == null || pol(c.polarity) === st.polarity;
    });
  }
  function rtRangeAll() {
    var lo = Infinity, hi = -Infinity;
    st.chroms.forEach(function (c) { if (c.t.length) { lo = Math.min(lo, c.t[0]); hi = Math.max(hi, c.t[c.t.length - 1]); } });
    return lo < hi ? [lo, hi] : null;
  }

  // ---------------------------------------------------------------- heights
  // TIC/BPC/UV and the spectrum share the visible height of the viewer, so that the spectrum a click
  // on a chromatogram selects is in view; the EIC plot comes below them. Only the lowest trace has
  // the time axis title (export always writes it).
  var AXIS_TITLE_PX = 26;
  function traceCount() {
    var two = st.show.tic && st.show.bpc;
    var uv = st.show.uv && chromsOf("uv").length > 0;
    return (two ? 2 : 1) + (uv ? 1 : 0);
  }
  function visibleHeight() {
    var H = st.root ? st.root.clientHeight : 0;
    return H > 360 ? H : 0;
  }
  function layout() {
    var n = traceCount();
    var H = visibleHeight() || 700;
    // the control bar and hint, a title row per plot, the time axis title and the spectrum's axis
    var avail = H - 64 - 32 * (n + 1) - AXIS_TITLE_PX - 8;
    var spec = Math.max(200, Math.round(avail * 0.42));
    var rest = Math.max(avail - spec, 84 * n);
    var share = n === 1 ? [1] : n === 2 ? [0.55, 0.45] : [0.37, 0.31, 0.32];
    var traces = share.map(function (f, i) { return Math.max(84, Math.round(rest * f)) + (i === n - 1 ? AXIS_TITLE_PX : 0); });
    return { traces: traces, spectrum: spec };
  }
  function applyHeights() {
    var H = visibleHeight();
    if (!H || H === st.layoutH) return;
    st.layoutH = H;
    var L = layout();
    [st.plots.chrom, st.plots.bpc, st.plots.uv].filter(Boolean).forEach(function (p, i) {
      if (L.traces[i]) p.setHeight(L.traces[i]);
    });
    if (st.plots.spectrum) st.plots.spectrum.setHeight(L.spectrum);
    var shown = shownRecs(), last = shown[shown.length - 1];
    recs().forEach(function (r) { if (r.plot) r.plot.setHeight(pinH(L, r === last)); });
  }
  // a pinned panel is somewhat lower than the live spectrum; the lowest of a linked stack also
  // carries the m/z title, so it is that much higher and every panel's plot area is the same.
  // 紧凑: the panels share the viewer's height under the bar (the inner panels of a linked stack
  // without m/z tick labels; the lowest one carries them), COMPACT_MIN at least
  function pinH(L, last) {
    if (st.compact) {
      var n = Math.max(1, shownRecs().length);
      var barH = st.els.pinBar && st.els.pinBar.offsetHeight ? st.els.pinBar.offsetHeight + 6 : 34;
      var lowest = st.linked ? 24 : 0;   // the lowest one's tick labels and m/z title (32 px, not 8)
      var per = Math.floor(((visibleHeight() || 700) - barH - 8 - lowest) / n) - PANEL_CHROME;
      return Math.max(COMPACT_MIN, per) + (last ? lowest : 0);
    }
    return Math.max(130, Math.min(200, Math.round(L.spectrum * 0.75))) + (last && st.linked ? AXIS_TITLE_PX : 0);
  }
  // panels made while the tab is hidden are sized from a guess: size them again when it shows
  function resizeOnShow() { if (!visibleHeight()) st.layoutH = 0; }
  // after a click: bring the plot that changed into view when it is below the fold
  function reveal(el) {
    if (!el || !el.scrollIntoView || !st.root || !st.root.getClientRects().length) return;
    // after the new plot has its size (the chart is laid out on the next frame). A pinned panel
    // scrolls under the bar of pins, which stays at the top on wide screens: it stops below the bar
    // so that its title is not hidden behind it
    var go = function () {
      var bar = st.els.pinBar, under = 0;
      if (bar && st.els.pinArea && st.els.pinArea.contains(el) && bar.offsetHeight && window.getComputedStyle &&
          window.getComputedStyle(bar).position === "sticky") under = bar.offsetHeight + 4;
      el.style.scrollMarginTop = under ? under + "px" : "";
      el.scrollIntoView({ block: "nearest" });
    };
    if (window.requestAnimationFrame) requestAnimationFrame(function () { requestAnimationFrame(go); });
    else setTimeout(go, 30);
  }

  function chromHandlers(plotId) {
    return {
      onClick: function (x) {
        showScan(plotId === "uv" ? x - uvOffset() : x).then(function (r) { if (r) reveal(st.els.spectrum); });
      },
      onRangeSelect: function (a, b) {
        var off = plotId === "uv" ? uvOffset() : 0;
        if (st.bgPick) {
          var target = st.bgPick.target;
          endBgPick();
          setBackground(target, { rt0: a - off, rt1: b - off });
          return;
        }
        showRange(a - off, b - off).then(function (r) { if (r) reveal(st.els.spectrum); });
      },
      onNote: onNoteFor(plotId),
    };
  }

  function renderChroms(keepZoom) {
    if (!st.root || !st.els.chrom) return;
    var plots = P();
    var keep = keepZoom && st.plots.chrom ? st.plots.chrom.getXRange() : null;
    ["chrom", "bpc", "uv"].forEach(function (k) { if (st.plots[k]) { st.plots[k].destroy(); delete st.plots[k]; } });
    if (!st.chroms.length) return;
    // TIC and BPC differ in scale by orders of magnitude: each gets its own plot (one y axis each),
    // zoomed together with the other RT plots. The first shown is the main chromatogram.
    var kinds = ["tic", "bpc"].filter(function (k) { return st.show[k]; });
    var traces = kinds.map(function (k) {
      return { kind: k, ser: chromsOf(k).map(function (c) {
        return { label: k.toUpperCase(), x: c.t, y: c.y, color: TRACE_COLORS[k], width: 1.25, unit: c.unit };
      }) };
    });
    var mainK = traces.length ? traces[0].kind : "tic";
    var L = layout(), n = L.traces.length;
    st.layoutH = visibleHeight();
    function chromSpec(k, ser, height, last) {
      var unit = ser.length && ser[0].unit ? ser[0].unit : "";
      return Object.assign({
        id: k, title: k === "tic" ? "TIC（总离子流色谱）" : "BPC（基峰色谱）", subtitle: polZh(st.polarity),
        x: { label: "保留时间", unit: "min", hideTitle: !last }, y: { label: k.toUpperCase(), unit: unit },
        height: height, series: ser, syncKey: SYNC, notes: rtNotes(0), home: rtRangeAll(), polarity: st.polarity,
        emptyText: kinds.length ? "该极性没有 " + k.toUpperCase() : "请勾选 TIC 或 BPC",
        fileBase: base(k),
      }, chromHandlers(k));
    }
    var two = traces.length > 1;
    st.plots.chrom = plots.create(st.els.chrom, chromSpec(mainK, traces.length ? traces[0].ser : [], L.traces[0], n === 1));
    st.els.bpc.style.display = two ? "" : "none";
    if (two) st.plots.bpc = plots.create(st.els.bpc, chromSpec(traces[1].kind, traces[1].ser, L.traces[1], n === 2));
    var uvs = st.show.uv ? chromsOf("uv") : [];
    st.els.uv.style.display = uvs.length ? "" : "none";
    if (uvs.length) {
      var d = uvDelay();
      var known = d != null;
      var aligned = known && st.uvAligned;
      var ser = uvs.map(function (c, i) {
        return { label: c.name || "UV", x: aligned ? Array.prototype.map.call(c.t, function (t) { return t - d; }) : c.t, y: c.y, color: UV_COLORS[i % UV_COLORS.length], width: 1.25, unit: c.unit };
      });
      var tools = known ? [
        { id: "uv-aligned", label: "对齐", pressed: aligned, title: "按 UV→MS 延迟把 UV 移到 MS 时间轴", help: "plot:uv-align",
          onClick: function () { if (!st.uvAligned) { st.uvAligned = true; renderChroms(true); refreshOverlays(); } } },
        { id: "uv-raw", label: "原始", pressed: !aligned, title: "显示 UV 检测器的原始时间", help: "plot:uv-align",
          onClick: function () { if (st.uvAligned) { st.uvAligned = false; renderChroms(true); refreshOverlays(); } } },
      ] : [];
      st.plots.uv = plots.create(st.els.uv, Object.assign({
        id: "uv", title: "UV", subtitle: !known ? "无延迟信息，显示原始 UV 时间" : aligned ? "已按 UV→MS 延迟 " + fmt(d, 3) + " min 对齐" + (uvDelayLabel() ? "（" + uvDelayLabel() + "）" : "") : "原始 UV 时间（延迟 " + fmt(d, 3) + " min）",
        x: { label: "保留时间", unit: "min" }, y: { label: plots.uvAxisLabel(ser[0].unit), unit: ser[0].unit || "", min0: false },
        // zoomed with the MS plots also in raw UV time (same numbers on the axis; the subtitle says which time)
        height: L.traces[n - 1], series: ser, syncKey: SYNC, notes: rtNotes(uvOffset()), tools: tools, home: rtRangeAll(),
        fileBase: base("uv"),
      }, chromHandlers("uv")));
    }
    if (keep) st.plots.chrom.setXRange(keep[0], keep[1]);
    applyOverlays();
  }

  function addEic(mz, tol, unit, opts) {
    var v = view();
    if (!v || typeof v.eic !== "function") return Promise.resolve(null);
    if (!(tol > 0)) tol = defaultTol().value;
    unit = unit === "Da" ? "Da" : "ppm";
    var half = unit === "ppm" ? mz * tol * 1e-6 : tol;
    var e = { id: ++st.eicSeq, mz: mz, tol: tol, unit: unit, lo: mz - half, hi: mz + half,
              color: EIC_COLORS[(st.eicSeq - 1) % EIC_COLORS.length], t: [], y: [], polarity: st.polarity };
    st.eics.push(e);
    return fetchEic(e).then(function () {
      renderEics();
      if (opts && opts.reveal) reveal(st.els.eic);
      return e;
    });
  }
  function fetchEic(e) {
    return Promise.resolve(view().eic(e.lo, e.hi, { polarity: st.polarity })).then(function (r) {
      e.t = (r && r.t) || [];
      e.y = (r && r.y) || [];
      e.polarity = st.polarity;
      e.stale = false;
    }, function (err) {
      e.error = (err && (err.message_zh || err.message)) || String(err);
    });
  }
  function refreshEics() {
    var stale = st.eics.filter(function (e) { return e.stale; });
    if (!stale.length) return Promise.resolve();
    return Promise.all(stale.map(fetchEic)).then(renderEics);
  }
  function eicLabel(e) { return "m/z " + fmt(e.mz, 4) + " ± " + e.tol + " " + e.unit; }
  function renderEics() {
    var list = st.els.eicList;
    if (!list) return;
    list.innerHTML = "";
    st.eics.forEach(function (e) {
      var chip = h("span", "vw-eic");
      chip.setAttribute("data-eic", String(e.id));
      var sw = h("span", "vw-sw");
      sw.style.background = e.color;
      chip.appendChild(sw);
      chip.appendChild(document.createTextNode(eicLabel(e) + (e.error ? "（失败）" : "")));
      var x = h("button", null, "×");
      x.type = "button";
      x.title = "移除该 EIC";
      x.addEventListener("click", function () { st.eics = st.eics.filter(function (o) { return o !== e; }); renderEics(); });
      chip.appendChild(x);
      list.appendChild(chip);
    });
    var keep = st.plots.eic ? st.plots.eic.getXRange() : (st.plots.chrom ? st.plots.chrom.getXRange() : null);
    if (st.plots.eic) { st.plots.eic.destroy(); delete st.plots.eic; }
    // no EIC yet: only the input row (with its hint), no empty plot
    if (st.els.eicHint) st.els.eicHint.style.display = st.eics.length ? "none" : "";
    st.els.eic.style.display = st.eics.length ? "" : "none";
    if (!st.eics.length) return;
    st.plots.eic = P().create(st.els.eic, Object.assign({
      id: "eic", title: "EIC", subtitle: st.eics.length ? polZh(st.polarity) + " · " + st.eics.length + " 条" : "单击质谱峰或输入 m/z 提取",
      x: { label: "保留时间", unit: "min" }, y: { label: "强度", unit: "" },
      height: 170, syncKey: SYNC, notes: rtNotes(0), home: rtRangeAll(),
      series: st.eics.filter(function (e) { return e.t && e.t.length; }).map(function (e) {
        return { label: eicLabel(e), x: e.t, y: e.y, color: e.color, width: 1.25 };
      }),
      emptyText: "尚无 EIC",
      fileBase: base("eic"),
    }, chromHandlers("eic")));
    if (keep) st.plots.eic.setXRange(keep[0], keep[1], { group: false });
    applyOverlays();
  }

  function showApexScan() {
    var tic = chromsOf("tic")[0] || chromsOf("bpc")[0];
    if (!tic) { renderSpectrum(); return; }
    var bi = 0;
    for (var i = 1; i < tic.y.length; i++) if (tic.y[i] > tic.y[bi]) bi = i;
    showScan(tic.t[bi]);
  }
  // opts.keep: the m/z range to show (the spectrum read again after processing keeps its zoom)
  function showScan(rt, opts) {
    var v = view();
    if (!v || typeof v.scanAt !== "function" || !isFinite(rt)) return Promise.resolve(null);
    var g = st.gen, polarity = st.polarity, seq = ++st.liveSeq;
    return Promise.resolve(v.scanAt(rt, { polarity: polarity })).then(function (r) {
      if (!r || g !== st.gen) return null;
      var at = r.rt != null ? r.rt : rt;
      var sp = { mz: r.mz || [], y: r.y || [], title: "质谱：扫描 #" + r.index + " · RT " + fmt(at, 3) + " min",
                 rt0: at, rt1: at, kind: "scan", index: r.index, polarity: polarity };
      return withBg(sp, polarity, st.liveBg).then(function () {
        if (g !== st.gen || seq !== st.liveSeq) return null;
        st.sel = { kind: "scan", rt: at };
        showLive(sp, opts && opts.keep ? opts.keep : null);
        return r;
      });
    }, function (err) { message("读取扫描失败：" + ((err && (err.message_zh || err.message)) || err)); });
  }
  // the points of a range's averaged spectrum at first; zoomed in, the range in view is averaged
  // again with up to the plot's own number (rangeDetail)
  var RANGE_POINTS = 20000;
  // The detail layer of an averaged spectrum (rt0..rt1 of one polarity; mz and points of the
  // first answer). One channel per panel: a zoom waiting for the worker gives way to a newer one
  // of the same panel (E_STALE); the first reads of a spectrum use no channel, so that a zoom
  // never replaces them.
  // the zoomed detail of an averaged spectrum, read on a channel of its own; box (a pinned
  // panel): its reads wait behind those of the panels in sight (bridge priority 0, else 2)
  // bg {rt0, rt1}: the background taken off the spectrum; the zoomed detail loses the background
  // read over the same m/z range with the same number of points (on a channel of its own)
  function rangeDetailOf(rt0, rt1, polarity, mz, points, channel, box, bg) {
    var n = mz.length;
    return {
      // every bin is there already when the first answer was not cut down
      full: points != null && points <= n && n ? [[mz[0], mz[n - 1]]] : [],
      fetch: function (lo, hi, maxPoints) {
        var v = view();
        if (!v || typeof v.spectrum !== "function") return Promise.resolve(null);
        var prio = box ? (inSight(box) ? 0 : 2) : 0;
        return Promise.resolve(v.spectrum(rt0, rt1, { polarity: polarity, mzRange: [lo, hi], maxPoints: maxPoints,
                                                      channel: channel, priority: prio })).then(function (r) {
          if (!r) return null;
          var pts = r.points != null ? r.points : (r.mz ? r.mz.length : 0);
          var out = { mz: r.mz || [], y: r.y || [], complete: pts <= maxPoints, points: pts };
          if (!bg) return out;
          return readBg(polarity, bg, { mzRange: [lo, hi], maxPoints: maxPoints, channel: channel + "-bg", priority: prio }).then(function (b) {
            if (b.error) throw new Error(b.error);
            out.y = bgSub().subtract(out.mz, out.y, b.mz, b.y, bgOpts(out.mz, out.y)).y;
            return out;
          });
        });
      },
    };
  }
  function rangeDetail(sp) {
    return rangeDetailOf(sp.rt0, sp.rt1, sp.polarity != null ? sp.polarity : st.polarity, sp.mz, sp.points, "viewer-spectrum",
                         null, sp.bg || null);
  }
  function showRange(a, b, opts) {
    var v = view();
    if (!v || typeof v.spectrum !== "function") return Promise.resolve(null);
    var lo = Math.min(a, b), hi = Math.max(a, b);
    var g = st.gen, polarity = st.polarity, seq = ++st.liveSeq;
    return Promise.resolve(v.spectrum(lo, hi, { polarity: polarity, maxPoints: RANGE_POINTS })).then(function (r) {
      if (!r || g !== st.gen) return null;
      // no scan in the range: the worker answers with the nearest scan (r.nearest, its time in r.rt)
      var near = !!r.nearest;
      var nearRt = near && r.rt && r.rt.length ? r.rt[0] : null;
      var sp = { mz: r.mz || [], y: r.y || [], kind: "range", rt0: lo, rt1: hi, points: r.points, scans: r.scans,
                 polarity: polarity, nearest: near && nearRt != null, nearestRt: nearRt,
                 title: "显示用平均谱 · RT " + fmt(lo, 3) + "–" + fmt(hi, 3) + " min（" + (r.scans != null ? r.scans : "?") + " 次扫描）" };
      return withBg(sp, polarity, st.liveBg).then(function () {
        if (g !== st.gen || seq !== st.liveSeq) return null;
        st.sel = { kind: "range", rt0: lo, rt1: hi };
        showLive(sp, opts && opts.keep ? opts.keep : null);
        return r;
      });
    }, function (err) { message("计算平均谱失败：" + ((err && (err.message_zh || err.message)) || err)); });
  }
  function scanKind() {
    var r = runInfo();
    return (r && r.scan_kind) || null;
  }
  /** True when some intensity is above zero (a finite, positive value). */
  function hasSignal(y) {
    for (var i = 0; i < (y ? y.length : 0); i++) if (y[i] > 0) return true;
    return false;
  }
  function liveHasSignal() { var sp = st.spectrum; return !!(sp && sp.mz.length && hasSignal(sp.y)); }
  // nearest local maximum within a few pixels of the click
  function peakNear(plot, x) {
    var u = plot.u;
    var xs = plot.table[0] || [], ys = plot.table[1] || [];
    if (!xs.length) return x;
    var r = plot.getXRange();
    var reach = (r[1] - r[0]) / Math.max(100, u.bbox.width / (window.devicePixelRatio || 1)) * 6;
    var best = -1;
    for (var i = 0; i < xs.length; i++) {
      if (xs[i] < x - reach) continue;
      if (xs[i] > x + reach) break;
      if (best < 0 || ys[i] > ys[best]) best = i;
    }
    return best >= 0 ? xs[best] : x;
  }
  // the y axis of every spectrum panel (相对强度 / 绝对强度 / 统一纵轴); the data stay as they are.
  // Linked (联动), the panels also take one y zoom: the same per cent on a relative axis, the same
  // intensity on the others
  function yAxis() {
    var zg = st.linked ? PIN_Y_ZOOM : null;
    if (st.yMode === "rel") return { label: "强度", unit: "", relative: true, relGroup: PIN_REL, zoomGroup: zg };
    if (st.yMode === "common") return { label: "强度", unit: "", shared: PIN_Y_SHARED, zoomGroup: zg };
    return { label: "强度", unit: "", zoomGroup: zg };
  }
  function liveSubtitle() {
    var sp = st.spectrum;
    if (!sp) return "单击色谱选择时间";
    var s = polZh(sp.polarity != null ? sp.polarity : st.polarity);
    if (sp.nearest) s += " · 该范围内没有扫描，显示最近一次扫描（RT " + fmt(sp.nearestRt, 3) + " min）";
    else if (sp.kind === "range") s += " · 仅供显示，软件判别用的是各物种的窗口谱";
    if (sp.bg) s += " · " + bgNote(sp.bg);
    else if (sp.bgError) s += " · " + sp.bgError + "，未扣除背景";
    var d = liveDef();
    var rec = d && recs().filter(function (r) { return sameSpectrum(r.def, d) && sameBg(r.def.bg, d.bg); })[0];
    if (rec) s += " · 已固定为谱 " + rec.def.slot;
    return s;
  }
  // 固定此谱 with the count once there are pins: 「固定此谱（3/8）」
  function pinBtnLabel() {
    var n = st.root ? pinDefs().length : 0;
    return n ? "固定此谱（" + n + "/" + MAX_PINS + "）" : "固定此谱";
  }
  // the live spectrum's toolbar: 固定此谱 (when it shows a spectrum), then the y axis of all spectra
  function liveTools() {
    var t = [];
    if (st.spectrum) {
      t.push({ id: "pin", label: pinBtnLabel(), title: "把当前质谱固定到下方，与其他时间的谱图对比（P）；最多 " + MAX_PINS + " 张", help: "viewer:pin",
               onClick: function () { pinLive(); } });
      t = t.concat(bgTools("live", !!st.liveBg));
    }
    [["rel", "以显示范围内的最高点为 100 %，右上角标出它的强度"], ["abs", "各图用自己的原始强度纵轴"],
     ["common", "所有谱图共用一个原始强度纵轴，可直接比较高低"]].forEach(function (m) {
      t.push({ id: "y-" + m[0], label: Y_ZH[m[0]], title: m[1], pressed: st.yMode === m[0], help: "viewer:spectrum-y",
               onClick: function () { setYMode(m[0]); } });
    });
    t.push({ id: "peak-labels", label: "标峰", pressed: st.peakLabels, help: "viewer:peak-labels",
             title: "在当前谱和固定的谱图上标出显示范围内最高的几个峰的 m/z（导出的图中也有）",
             onClick: function () { setPeakLabels(!st.peakLabels); } });
    if (st.spectrum && LCMS.ui.manual) t.push(LCMS.ui.manual.tool("viewer"));
    return t;
  }
  // the live spectrum as 手工计算 (manual.js) sees it
  function manualHost() {
    return {
      id: "viewer",
      plot: function () { return st.plots.spectrum || null; },
      polarity: function () { var sp = st.spectrum; return sp && sp.polarity != null ? sp.polarity : st.polarity; },
      // the carrier most of the species of this polarity were read with (H where none)
      carrier: function () {
        var count = {};
        speciesList().forEach(function (s) { var c = s.charge_carrier || "H"; count[c] = (count[c] || 0) + 1; });
        var best = "H";
        Object.keys(count).forEach(function (c) { if (count[c] > (count[best] || 0)) best = c; });
        return best;
      },
      spectrum: function () {
        var d = liveDef();
        if (!d) return null;
        var o = { from: "viewer", kind: d.kind, polarity: d.polarity, key: JSON.stringify(d) };
        if (d.kind === "scan") o.rt = d.rt; else { o.rt0 = d.rt0; o.rt1 = d.rt1; }
        return o;
      },
      refreshTools: function () {
        var p = st.plots.spectrum;
        if (p && !p.destroyed) p.update({ tools: liveTools() });
      },
    };
  }
  function renderSpectrum() {
    if (!st.els.spectrum) return;
    var sp = st.spectrum;
    // a scan (or range) whose points all have zero intensity is shown as empty, with the message,
    // not as a flat line on a 0–1 axis a few thousandths of an m/z wide
    var signal = liveHasSignal();
    // linked with pinned spectra: the new spectrum opens at their m/z range
    var range = st.liveKeep;
    st.liveKeep = null;
    if (!range && st.linked && signal && shownRecs().some(recHasData)) range = linkedRange();
    // a tool of the old panel with the keyboard focus (say 绝对强度) has it again on the new one
    var act = document.activeElement, focusTool = null;
    if (st.plots.spectrum) {
      var oldEl = st.plots.spectrum.el;
      if (act && oldEl && oldEl.contains(act)) focusTool = act.getAttribute("data-tool");
      st.plots.spectrum.destroy();
      delete st.plots.spectrum;
    }
    st.plots.spectrum = P().create(st.els.spectrum, {
      id: "spectrum", title: sp ? sp.title : "质谱", subtitle: liveSubtitle(),
      x: { label: "m/z", unit: "", digits: 4, hideTitle: liveTitleHidden() }, y: yAxis(),
      height: layout().spectrum,
      series: signal ? [P().spectrumSeries((sp.kind === "range" ? "平均谱" : "单次扫描") + (sp.bg ? " − 背景" : ""), sp.mz, sp.y, drawKind(sp))] : [],
      detail: signal && sp.kind === "range" ? rangeDetail(sp) : null,
      syncKey: st.linked && signal ? PIN_SYNC : null, groupReset: true, peakLabels: st.peakLabels,
      tools: liveTools(),
      notes: notesFor(liveDef(), true),
      emptyText: !sp ? "单击上方色谱选择时间" : sp.bg ? "扣除背景后没有信号" : sp.kind === "range" ? "该时间范围没有信号" : "该扫描没有信号",
      onClick: function (x, y, ev, plot) {
        if (!(plot.table[0] || []).length || !isFinite(x)) return;   // nothing drawn: no peak to take
        if (LCMS.ui.manual && LCMS.ui.manual.click("viewer", x, y, plot)) return;   // 选峰 mode
        var mz = peakNear(plot, x);
        if (st.els.mz) st.els.mz.value = mz.toFixed(4);
        setPick(mz);
        addEic(mz, parseFloat(st.els.tol.value), st.els.unit.value, { reveal: true });
      },
      onRangeSelect: function (x0, x1, ev, plot, box) {
        // 选峰 mode takes the drag; otherwise Shift + drag zooms as before
        if (!(LCMS.ui.manual && LCMS.ui.manual.box("viewer", x0, x1, ev, plot, box))) plot.setXRange(x0, x1);
      },
      onNote: onNoteFor("spectrum", liveDef),
      fileBase: base("spectrum"),
    });
    if (range && signal) st.plots.spectrum.setXRange(range[0], range[1], { group: false });
    if (LCMS.ui.manual) LCMS.ui.manual.plotReady("viewer", st.plots.spectrum);
    // made again by a switch of 纵轴 / 联动 / 紧凑: its y zoom and zoom steps (rebuildPanels)
    var zk = st.liveZoomKeep;
    st.liveZoomKeep = null;
    if (zk && signal) st.plots.spectrum.adoptZoom(zk.state, zk.ref);
    if (focusTool) {
      var again = st.plots.spectrum.el.querySelector('[data-tool="' + focusTool + '"]');
      if (again) again.focus();
    }
    resizeOnShow();
  }
  // the m/z title is written once, under the lowest of the linked spectra
  function liveTitleHidden() { return !!(st.linked && shownRecs().length); }

  // ---------------------------------------------------------------- leave a peak out of the TIC
  // 「从 TIC 中排除此离子」: the entry added to regions.tic_exclude for the peak clicked last.
  var PICK_TOL_DA = 0.05;
  // polarity: the spectrum's the peak was clicked on (the polarity shown when not given); hint: a
  // note shown in the pick row
  function setPick(mz, polarity, hint) {
    var p = pol(polarity);
    st.pick = mz != null && isFinite(mz) ? { mz: mz, polarity: p != null ? p : st.polarity } : null;
    // an offer to switch the polarity holds for the peak it was made for only
    recs().forEach(function (r) {
      if (r.offer && !(st.pick && r.offer.mz === st.pick.mz && r.offer.polarity === st.pick.polarity)) setOffer(r, null);
    });
    renderPick(hint || "");
    applyOverlays();
  }
  function renderPick(status, bad) {
    var el = st.els.pick;
    if (!el) return;
    el.style.display = st.pick ? "" : "none";
    if (!st.pick) return;
    st.els.pickText.textContent = "m/z " + fmt(st.pick.mz, 4) + "（" + polZh(st.pick.polarity) + "）";
    st.els.pickStatus.textContent = status || "";
    st.els.pickStatus.className = bad ? "vw-err" : status ? "vw-ok" : "vw-l";
  }
  /** The regions.tic_exclude entry for the peak at mz (the polarity shown): m/z ± 0.05 Da, one
   *  isotope peak; named as the preset ion it matches, else by its m/z. */
  function pickEntry(mz, polarity) {
    var polName = pol(polarity) < 0 ? "negative" : "positive";
    var set = LCMS.ui.settings;
    var preset = set && typeof set.ticPresetFor === "function" ? set.ticPresetFor(mz, polName, PICK_TOL_DA) : null;
    return {
      entry: { mz: Math.round(mz * 1e5) / 1e5, tol: PICK_TOL_DA, tol_unit: "Da", polarity: polName, charge: 1, isotopes: 1,
               label: preset && preset.label ? preset.label : "m/z " + fmt(mz, 4) },
      preset: preset,
    };
  }
  function excludePick() {
    var p = st.pick;
    if (!p) return null;
    var set = LCMS.ui.settings;
    if (!set || typeof set.addTicExclude !== "function") {
      renderPick("本页没有处理设置，无法加入。", true);
      return null;
    }
    var made = pickEntry(p.mz, p.polarity);
    var r = set.addTicExclude([made.entry], { source: "viewer", covered: true });
    if (!r || !r.ok) { renderPick((r && r.reason_zh) || "未能加入。", true); return r; }
    var what = "m/z " + fmt(made.entry.mz, 4) + " ± " + PICK_TOL_DA + " Da";
    var text;
    if (r.added) {
      text = "已加入“从 TIC 中排除的离子”（第 " + r.index + " 条：" + what + (made.preset ? "，与预设离子「" + made.preset.label + "」相符" : "") + "）。" +
        (made.preset && (made.preset.entries || []).length > 1 ? "该预设另有 " + (made.preset.entries.length - 1) + " 条（如 M+4），可在设置的“预设”中一次加入全部条目。" : "") +
        "重新处理后用于结果；TIC 图上可切换“全部离子 / 已排除背景离子”。";
      if (LCMS.ui.toast) LCMS.ui.toast("已加入从 TIC 中排除的离子：" + what, "ok");
    } else {
      text = r.reason_zh || "该离子已在排除列表中。";
    }
    renderPick(text, false);
    return r;
  }

  // ---------------------------------------------------------------- overlays
  function speciesList(polarity) {
    var b = getBundle();
    var p = polarity != null ? pol(polarity) : st.polarity;
    if (!b || !b.species) return [];
    return Object.keys(b.species).map(function (k) { return b.species[k]; })
      .filter(function (s) { return s && (s.polarity == null || pol(s.polarity) === p); });
  }
  // In a spectrum of lo..hi (min) and one polarity: the charge states of the species eluting there,
  // the largest four by area; colour = species (fixed by its place in the run's species order)
  function speciesSticks(lo, hi, polarity) {
    var sticks = [], legend = [];
    var order = speciesList(polarity);
    var here = order.filter(function (s) {
      return s.rt_start != null && s.rt_end != null && !(s.rt_end < lo || s.rt_start > hi) && s.view && (s.view.states || []).length;
    }).sort(function (a, b) { return (b.area || 0) - (a.area || 0); });
    here.slice(0, 4).forEach(function (s) {
      var color = SPECIES_COLORS[order.indexOf(s) % SPECIES_COLORS.length];
      s.view.states.forEach(function (x) {
        if (x.mz == null) return;
        var listed = x.status === "listed", fitted = x.status === "fitted";
        sticks.push({ x: x.mz, color: fitted ? P().COLORS.grey : color, dash: listed ? null : fitted ? [2, 3] : [5, 4],
                      width: 1.25, from: 0, to: 0.12, labelAt: 0.02, label: "z=" + Math.abs(x.z) });
      });
      legend.push({ label: (s.mass != null ? Number(s.mass).toFixed(1) + " Da" : "#" + s.id) + "（RT " + fmt(s.rt_apex, 2) + "）",
                    color: color, kind: "line" });
    });
    if (legend.length) {
      legend.push({ label: "顶部短线=各电荷态 m/z，虚线=未确认", color: P().COLORS.ink2, dash: [5, 4], kind: "line" });
      if (here.length > 4) legend.push({ label: "另有 " + (here.length - 4) + " 个物种在此时间段，未标出（按面积取前 4 个）", kind: "text" });
    }
    return { sticks: sticks, legend: legend };
  }
  // the marks of a spectrum panel: the species of its own time range and polarity (when shown) and
  // the picked peak where the pick's polarity is the panel's
  function spectrumOverlays(lo, hi, polarity) {
    var o = st.speciesOverlay ? speciesSticks(lo, hi, polarity) : { sticks: [], legend: [] };
    if (st.pick && pol(st.pick.polarity) === pol(polarity)) {
      o.sticks.push({ x: st.pick.mz, color: P().COLORS.mark, dash: [2, 2], width: 1, from: 0, to: 1 });
    }
    return { sticks: o.sticks, legendExtra: o.legend };
  }
  // where the pinned spectra come from, on the RT plots: a dashed line (scan) or a bracketed band
  // (range) in the pin's colour with its number (a band's at its left end, inside it), never left
  // out; shown pins of the polarity shown, read in the current data. Dashes and brackets keep the
  // marks apart from the traces drawn in the same palette.
  function pinMarks() {
    var windows = [], sticks = [];
    shownRecs().forEach(function (r) {
      var d = r.def;
      if (pol(d.polarity) !== st.polarity || !(r.data && r.data.found)) return;
      var c = cat(d.slot), lab = String(d.slot);
      if (d.kind === "scan") {
        sticks.push({ x: r.data.rt != null ? r.data.rt : d.rt, color: c, width: 1.5, dash: [6, 3], from: 0, to: 1,
                      label: lab, labelAt: 0.02, keepLabel: true });
      } else {
        windows.push({ x0: d.rt0, x1: d.rt1, color: c, alpha: 0.07, edge: true });
        sticks.push({ x: d.rt0, color: c, width: 1.5, from: 0, to: 0, label: lab, labelAt: 0.02, keepLabel: true });
      }
    });
    return { windows: windows, sticks: sticks };
  }
  function applyOverlays() {
    var selWin = [], selSticks = [];
    if (st.sel && st.sel.kind === "range") selWin.push({ x0: st.sel.rt0, x1: st.sel.rt1, color: P().COLORS.ink, alpha: 0.08 });
    if (st.sel && st.sel.kind === "scan") selSticks.push({ x: st.sel.rt, color: P().COLORS.ink, dash: [2, 2], width: 1, from: 0, to: 1 });
    var pm = pinMarks(), bm = bgMarks();
    selWin = pm.windows.concat(bm.windows, selWin);
    selSticks = pm.sticks.concat(bm.sticks, selSticks);
    // picking a background: a plain drag on the RT plots selects its range
    ["chrom", "bpc", "uv", "eic"].forEach(function (k) { if (st.plots[k] && st.plots[k].setRangeMode) st.plots[k].setRangeMode(!!st.bgPick); });
    // species: a dashed line at the apex, the mass as label and the RT window as a bar beside it
    // (no shading: windows of co-eluting species would pile up into one block)
    var spMarks = [];
    if (st.speciesOverlay) {
      speciesList().forEach(function (s) {
        if (s.rt_apex == null) return;
        spMarks.push({ x: s.rt_apex, label: s.mass != null ? Number(s.mass).toFixed(1) : "#" + s.id, color: P().COLORS.mark,
                       x0: s.rt_start != null ? s.rt_start : null, x1: s.rt_end != null ? s.rt_end : null, barColor: P().COLORS.range,
                       priority: s.area || s.percent_base || 0 });
      });
    }
    var spWin = [];
    var legendRt = st.speciesOverlay && spMarks.length ? [{ label: "物种：虚线=峰顶，数字=质量 (Da)，绿条=RT 范围", color: P().COLORS.range, kind: "line" }] : [];
    if (st.plots.chrom) st.plots.chrom.setOverlays({ windows: spWin.concat(selWin), markers: spMarks, sticks: selSticks, legendExtra: legendRt });
    // the labels and RT bars once, on the main chromatogram and the EIC; the other RT plots get the apex lines only
    var spLines = spMarks.map(function (m) { return { x: m.x, color: m.color }; });
    if (st.plots.bpc) st.plots.bpc.setOverlays({ windows: spWin.concat(selWin), markers: spLines, sticks: selSticks });
    if (st.plots.eic) st.plots.eic.setOverlays({ windows: spWin.concat(selWin), markers: spMarks, sticks: selSticks });
    if (st.plots.uv) {
      var off = uvOffset();
      st.plots.uv.setOverlays({
        windows: spWin.concat(selWin).map(function (w) { return Object.assign({}, w, { x0: w.x0 + off, x1: w.x1 + off }); }),
        markers: spLines.map(function (m) { return { x: m.x + off, color: m.color }; }),
        sticks: selSticks.map(function (m) { return Object.assign({}, m, { x: m.x + off }); }),
      });
    }
    var sp = st.spectrum;
    if (st.plots.spectrum) {
      st.plots.spectrum.setOverlays(sp ? spectrumOverlays(sp.rt0, sp.rt1, sp.polarity != null ? sp.polarity : st.polarity)
                                       : { sticks: [], legendExtra: [] });
    }
    recs().forEach(function (r) {
      if (!r.plot) return;
      var d = r.def;
      r.plot.setOverlays(d.kind === "scan" ? spectrumOverlays(d.rt, d.rt, d.polarity) : spectrumOverlays(d.rt0, d.rt1, d.polarity));
    });
  }
  function refreshOverlays() { applyOverlays(); }

  // ---------------------------------------------------------------- 扣背景 (background subtraction)
  // As MassLynx's Subtract: the averaged spectrum of a background time range (of the spectrum's own
  // polarity) is taken off a spectrum point by point (LCMSBgSub: profile data on the straight line
  // between the background's points, nothing outside its m/z range or across its gaps; centroid
  // sticks lose the tallest background stick within the EIC tolerance). What is left below zero is
  // 0. The live spectrum keeps its background (st.liveBg) from scan to scan until it is taken back;
  // a pin keeps its own (def.bg, stored with the review).
  var BG_POINTS = 200000;   // the background's points (all of them in practice), read once per run
  function bgSub() { return (typeof self !== "undefined" && self.LCMSBgSub) || null; }
  function cleanBg(b) {
    if (!b || typeof b !== "object") return null;
    var a = b.rt0 === null ? NaN : +b.rt0, c = b.rt1 === null ? NaN : +b.rt1;
    if (!isFinite(a) || !isFinite(c)) return null;
    return { rt0: Math.min(a, c), rt1: Math.max(a, c) };
  }
  /** Two backgrounds are the same: none on either, or both times within tol(). */
  function sameBg(a, b) {
    if (!a || !b) return !a && !b;
    var e = tol();
    return Math.abs(a.rt0 - b.rt0) <= e && Math.abs(a.rt1 - b.rt1) <= e;
  }
  function bgText(b) { return "RT " + fmt(b.rt0, 3) + "–" + fmt(b.rt1, 3) + " min"; }
  function bgNote(b) { return "已扣除背景 " + bgText(b) + (b.scans != null ? "（" + b.scans + " 次扫描平均）" : ""); }
  // how a spectrum loses its background: as it is drawn (sticks or a line), the EIC tolerance
  function bgOpts(mz, y) {
    var t = st.els.tol ? parseFloat(st.els.tol.value) : NaN, unit = st.els.unit && st.els.unit.value === "Da" ? "Da" : "ppm";
    if (!(t > 0)) { var d = defaultTol(); t = d.value; unit = d.unit; }
    var style = P().spectrumStyle ? P().spectrumStyle(mz, y, scanKind()) : (scanKind() === "centroid" ? "sticks" : "line");
    return { kind: style === "line" ? "profile" : "centroid", tol: t, unit: unit };
  }
  // the background's averaged spectrum: a promise of {mz, y, scans} or {error}; the whole of it is
  // read once per run, polarity and range (opts.mzRange: a zoom's part, never kept, errors thrown)
  function readBg(polarity, bg, opts) {
    var v = view();
    if (!v || typeof v.spectrum !== "function") return Promise.resolve({ error: "没有可读取的数据" });
    opts = opts || {};
    var part = !!opts.mzRange;
    var key = pol(polarity) + "|" + bg.rt0 + "|" + bg.rt1;
    if (!part && st.bgCache[key]) return st.bgCache[key];
    var q = { polarity: polarity, maxPoints: opts.maxPoints || BG_POINTS };
    if (part) { q.mzRange = opts.mzRange; q.channel = opts.channel; q.priority = opts.priority; }
    var p = Promise.resolve(v.spectrum(bg.rt0, bg.rt1, q)).then(function (r) {
      if (!r || !(r.scans > 0) || r.nearest) return { error: "背景范围内没有该极性的扫描" };
      return { mz: r.mz || [], y: r.y || [], scans: r.scans };
    }, function (err) {
      if (part) throw err;   // a zoom's read given way to a newer one stays E_STALE
      return { error: "读取背景失败：" + ((err && (err.message_zh || err.message)) || err) };
    });
    if (!part) {
      st.bgCache[key] = p;
      p.then(function (r) { if (r.error && st.bgCache[key] === p) delete st.bgCache[key]; });
    }
    return p;
  }
  // data {mz, y, ...} with background bg taken off (polarity: the spectrum's): y is what is left,
  // rawY the data as read, bg {rt0, rt1, scans}; bgError where it could not be taken off
  function withBg(data, polarity, bg) {
    if (!bg) return Promise.resolve(data);
    var B = bgSub();
    if (!B) { data.bgError = "扣背景模块未加载"; return Promise.resolve(data); }
    return readBg(polarity, bg).then(function (b) {
      if (b.error) { data.bgError = b.error; return data; }
      data.rawY = data.y;
      data.y = B.subtract(data.mz, data.y, b.mz, b.y, bgOpts(data.mz, data.y)).y;
      data.bg = { rt0: bg.rt0, rt1: bg.rt1, scans: b.scans };
      return data;
    });
  }
  // how data {mz, y, rawY?} are drawn: the run's scan kind, else (a background taken off) as the
  // data read look (the zeros left by the subtraction would make sticks a line)
  function drawKind(data) {
    var k = scanKind();
    if (k || !data.rawY) return k;
    return P().spectrumStyle(data.mz, data.rawY, null) === "line" ? "profile" : "centroid";
  }
  // a new live spectrum, drawn (keep: the m/z range to show)
  function showLive(sp, keep) {
    st.spectrum = sp;
    st.liveKeep = keep;
    renderSpectrum();
    applyOverlays();
  }
  // the live spectrum drawn again with background bg (null: as read); it keeps its m/z range
  function setLiveBg(bg) {
    st.liveBg = bg;
    var sp = st.spectrum;
    if (!sp) { refreshBgTools(); applyOverlays(); return Promise.resolve({ ok: true }); }
    var keep = st.plots.spectrum && liveHasSignal() ? st.plots.spectrum.getXRange() : null;
    var fresh = Object.assign({}, sp, { y: sp.rawY || sp.y });
    delete fresh.rawY;
    delete fresh.bg;
    delete fresh.bgError;
    var g = st.gen, seq = ++st.liveSeq;
    return withBg(fresh, fresh.polarity != null ? fresh.polarity : st.polarity, bg).then(function () {
      if (g !== st.gen || seq !== st.liveSeq) return { ok: false, reason_zh: "谱图已更换" };
      showLive(fresh, keep);
      if (fresh.bgError) {
        toast(fresh.bgError + "，未扣除背景", "warn");
        return { ok: false, reason_zh: fresh.bgError };
      }
      if (bg) toast("已扣除背景 " + bgText(bg) + "（" + fresh.bg.scans + " 次扫描平均）", "ok");
      return { ok: true };
    });
  }
  /** 扣背景: takes the averaged spectrum of time range bg {rt0, rt1} off the live spectrum
   *  (target "live") or a pinned one (its id); bg null takes it back. Resolves {ok, reason_zh?}. */
  function setBackground(target, bg) {
    bg = bg ? cleanBg(bg) : null;
    if (target === "live" || target == null) return setLiveBg(bg);
    var defs = pinDefs(), me = null;
    var next = defs.map(function (d) {
      if (d.id !== target) return d;
      me = Object.assign({}, d);
      if (bg) me.bg = bg; else delete me.bg;
      return me;
    });
    if (!me) return Promise.resolve({ ok: false, reason_zh: "没有该对比谱图" });
    var dup = next.filter(function (d) { return d.id !== target && sameSpectrum(d, me) && sameBg(d.bg, me.bg); })[0];
    if (dup) {
      var why = "与谱 " + dup.slot + " 相同（同一谱图、同一背景）";
      toast(why, "warn");
      return Promise.resolve({ ok: false, reason_zh: why });
    }
    writePins(next);
    return Promise.resolve({ ok: true });
  }
  // 扣背景 (pressed while its range is picked) and, with a background, 取消扣背景
  function bgTools(target, has) {
    var picking = !!(st.bgPick && st.bgPick.target === target);
    var t = [{ id: "bg-pick", label: "扣背景", pressed: picking, help: "viewer:background",
               title: picking ? "正在选择背景：在 TIC/BPC 上拖动选出时间范围（再按一次或 Esc 取消）"
                              : "在 TIC/BPC 上拖动选出一段背景时间，从这张谱中扣除它的平均谱",
               onClick: function () { if (picking) endBgPick(); else startBgPick(target); } }];
    if (has) {
      t.push({ id: "bg-clear", label: "取消扣背景", help: "viewer:background", title: "恢复为未扣除背景的谱图",
               onClick: function () { setBackground(target, null); } });
    }
    return t;
  }
  function refreshBgTools() {
    var p = st.plots.spectrum;
    if (p && !p.destroyed) p.update({ tools: liveTools() });
    recs().forEach(function (r) { if (r.plot && !r.plot.destroyed) r.plot.update({ tools: pinTools(r) }); });
  }
  /** Starts picking the background of target ("live" or a pin id): the next plain drag on an RT
   *  plot gives its range. */
  function startBgPick(target) {
    if (!st.plots.chrom && !st.plots.bpc) { toast("没有可选择背景的色谱"); return false; }
    st.bgPick = { target: target };
    refreshBgTools();
    applyOverlays();
    reveal(st.els.chrom);
    toast("在 TIC/BPC 上拖动，选出背景的时间范围（Esc 取消）");
    return true;
  }
  function endBgPick() {
    if (!st.bgPick) return;
    st.bgPick = null;
    refreshBgTools();
    applyOverlays();
  }
  // the backgrounds taken off, on the RT plots: a bracket with 背景 (the live spectrum's, in the
  // neutral ink) or 背景 n (pin n's, in its colour), for the polarity shown
  function bgMarks() {
    var windows = [], sticks = [], C = P().COLORS;
    var sp = st.spectrum;
    if (sp && sp.bg && pol(sp.polarity != null ? sp.polarity : st.polarity) === st.polarity) {
      windows.push({ x0: sp.bg.rt0, x1: sp.bg.rt1, color: C.ink2, alpha: 0.05, edge: true });
      sticks.push({ x: sp.bg.rt0, color: C.ink2, width: 1, from: 0, to: 0, label: "背景", labelAt: 0.12, keepLabel: true });
    }
    shownRecs().forEach(function (r) {
      var b = r.data && r.data.bg, d = r.def;
      if (!b || pol(d.polarity) !== st.polarity) return;
      windows.push({ x0: b.rt0, x1: b.rt1, color: cat(d.slot), alpha: 0.04, edge: true });
      sticks.push({ x: b.rt0, color: cat(d.slot), width: 1, from: 0, to: 0, label: "背景 " + d.slot, labelAt: 0.12, keepLabel: true });
    });
    return { windows: windows, sticks: sticks };
  }

  // ---------------------------------------------------------------- pinned spectra (对比谱图)
  // The y axis mode, the m/z link, 紧凑 and 标峰 are kept in this browser (not in the review).
  function readPrefs() {
    if (st.prefsRead) return;
    st.prefsRead = true;
    var raw = null;
    try {
      var U = LCMS.ui.util;
      raw = U && U.storage ? U.storage.get(PREF_KEY) : window.localStorage.getItem(PREF_KEY);
    } catch (e) { raw = null; }
    try {
      var o = JSON.parse(raw || "null");
      if (o && Y_MODES.indexOf(o.yMode) >= 0) st.yMode = o.yMode;
      if (o && typeof o.linked === "boolean") st.linked = o.linked;
      if (o && typeof o.compact === "boolean") st.compact = o.compact;
      if (o && typeof o.peakLabels === "boolean") st.peakLabels = o.peakLabels;
    } catch (e) { /* stored text unreadable: the defaults */ }
  }
  function writePrefs() {
    var text = JSON.stringify({ yMode: st.yMode, linked: st.linked, compact: st.compact, peakLabels: st.peakLabels });
    try {
      var U = LCMS.ui.util;
      if (U && U.storage) U.storage.set(PREF_KEY, text);
      else window.localStorage.setItem(PREF_KEY, text);
    } catch (e) { /* no storage: the choice holds until the page is closed */ }
  }

  function recs() { return Object.keys(st.pins).map(function (k) { return st.pins[k]; }); }
  function startOf(d) { return d.kind === "scan" ? d.rt : d.rt0; }
  function byTime(a, b) {
    return (startOf(a) - startOf(b)) || String(a.created_at || "").localeCompare(String(b.created_at || "")) || (a.slot - b.slot);
  }
  // the panels shown, top to bottom: in retention-time order
  function shownRecs() {
    return recs().filter(function (r) { return !r.def.hidden; }).sort(function (a, b) { return byTime(a.def, b.def); });
  }
  function recHasData(r) { return !!(r.data && r.data.found && r.data.mz.length && hasSignal(r.data.y)); }

  // The definitions: the review's (LCMS.store.pins / setPins), else held here.
  function pinDefs() {
    var S = store();
    if (S && typeof S.pins === "function") return S.pins() || [];
    return st.localPins.slice();
  }
  function writePins(list) {
    var S = store();
    if (S && typeof S.setPins === "function") return S.setPins(list);   // review:changed brings syncPins
    st.localPins = S && typeof S.normalisePins === "function" ? S.normalisePins(list).pins : list.slice();
    scheduleSync();
    return st.localPins;
  }
  /** Two spectra are the same: same kind and polarity, times within tol() (a scan's rt; a range's rt0 and rt1). */
  function sameSpectrum(a, b) {
    if (!a || !b || a.kind !== b.kind || pol(a.polarity) !== pol(b.polarity)) return false;
    var e = tol();
    if (a.kind === "scan") return Math.abs(a.rt - b.rt) <= e;
    return Math.abs(a.rt0 - b.rt0) <= e && Math.abs(a.rt1 - b.rt1) <= e;
  }
  // what a note records of the spectrum it is made on
  function specRef(d) {
    return d.kind === "scan" ? { kind: "scan", rt: d.rt, polarity: d.polarity }
                             : { kind: "range", rt0: d.rt0, rt1: d.rt1, polarity: d.polarity };
  }
  // The live spectrum as a definition (null when none is shown). A range answered with the
  // nearest scan (no scan in it) is that scan: that is what is drawn.
  function liveDef() {
    var sp = st.spectrum;
    if (!sp) return null;
    var p = sp.polarity != null ? sp.polarity : st.polarity;
    var d;
    if (sp.kind === "scan") d = { kind: "scan", rt: sp.rt0, index: sp.index, polarity: p };
    else if (sp.nearest) d = { kind: "scan", rt: sp.nearestRt, polarity: p };
    else d = { kind: "range", rt0: sp.rt0, rt1: sp.rt1, scans: sp.scans, polarity: p };
    if (sp.bg) d.bg = { rt0: sp.bg.rt0, rt1: sp.bg.rt1 };   // the background taken off what is drawn
    return d;
  }
  // a definition as given by a caller, checked (null when it is not one)
  function cleanDef(d) {
    if (!d || (d.kind !== "scan" && d.kind !== "range")) return null;
    var p = pol(d.polarity);
    if (p == null) p = st.polarity;
    if (p == null) return null;
    var o = { kind: d.kind, polarity: p, from: d.from === "species" ? "species" : "viewer" };
    if (d.kind === "scan") {
      if (!isFinite(d.rt) || d.rt === null) return null;
      o.rt = +d.rt;
      if (d.index != null && isFinite(d.index)) o.index = +d.index;
    } else {
      var a = d.rt0 === null ? NaN : +d.rt0, b = d.rt1 === null ? NaN : +d.rt1;
      if (!isFinite(a) || !isFinite(b)) return null;
      o.rt0 = Math.min(a, b);
      o.rt1 = Math.max(a, b);
      if (d.scans != null && isFinite(d.scans)) o.scans = +d.scans;
    }
    if (o.from === "species" && d.species) {
      o.species = { mass: d.species.mass != null && isFinite(d.species.mass) ? +d.species.mass : null, name: String(d.species.name || "") };
    }
    var bg = cleanBg(d.bg);
    if (bg) o.bg = bg;
    return o;
  }
  function toast(text, kind) { if (LCMS.ui.toast) LCMS.ui.toast(text, kind || "info", 4000); }
  function setPinStatus(text, bad) {
    st.pinStatus = text || "";
    var el = st.els.pinStatusEl;
    if (!el) return;
    el.textContent = st.pinStatus;
    el.className = bad ? "vw-err" : "vw-l";
  }

  /** 固定此谱 (button, P): pins the live spectrum with the data already drawn. */
  function pinLive() {
    if (noRunOpen() || !view()) {
      toast("尚未打开数据文件");
      return { ok: false, reason_zh: "尚未打开数据文件" };
    }
    var def = liveDef();
    if (!def) {
      toast("先单击色谱选择要固定的谱图");
      return { ok: false, reason_zh: "先单击色谱选择要固定的谱图" };
    }
    var sp = st.spectrum, live = st.plots.spectrum;
    var hand = null;
    if (sp.kind === def.kind) {
      hand = { def: def, range: live && liveHasSignal() ? live.getXRange() : null,
               data: { found: true, kind: sp.kind, mz: sp.mz, y: sp.y, rawY: sp.rawY, bg: sp.bg, index: sp.index, rt: def.rt, scans: sp.scans,
                       points: sp.points, note: "" } };
    }
    return addPin(def, hand);
  }
  /** Adds a pin: {kind: "scan", rt, polarity} or {kind: "range", rt0, rt1, polarity, scans?}, with
   *  from: "species" and species {mass, name} for one from the review. Returns {ok, pin?, reason_zh?}. */
  function addPin(d, hand) {
    if (noRunOpen()) return { ok: false, reason_zh: "尚未打开数据文件" };
    var def = cleanDef(d);
    if (!def) return { ok: false, reason_zh: "对比谱图的定义无效" };
    var defs = pinDefs();
    // the same spectrum with another background (or none) is another pin
    var dup = defs.filter(function (x) { return sameSpectrum(x, def) && sameBg(x.bg, def.bg); })[0];
    // each outcome also as a toast: the bar may be below the fold
    if (dup) {
      var r1 = { ok: false, pin: Object.assign({}, dup), reason_zh: "该谱图已固定（谱 " + dup.slot + "）" };
      setPinStatus(r1.reason_zh, true);
      toast(r1.reason_zh, "warn");
      return r1;
    }
    if (defs.length >= MAX_PINS) {
      var r2 = { ok: false, reason_zh: "最多固定 " + MAX_PINS + " 张谱图（颜色共 8 种、不循环使用）；请先移除一张" };
      setPinStatus(r2.reason_zh, true);
      toast(r2.reason_zh, "warn");
      return r2;
    }
    var used = {}, ids = {};
    defs.forEach(function (x) { used[x.slot] = true; ids[x.id] = true; });
    var slot = 1;
    while (used[slot]) slot++;
    var id;
    do { st.pinSeq += 1; id = "p" + st.pinSeq; } while (ids[id]);
    def.id = id;
    def.slot = slot;
    def.hidden = false;
    def.created_at = new Date().toISOString();
    if (hand) {
      hand.data.seq = ++st.dataSeq;
      st.handover[id] = hand;
    }
    var stored = writePins(defs.concat([def])) || pinDefs();
    var mine = stored.filter(function (x) { return x.id === id; })[0] || def;
    setPinStatus("已固定：谱 " + mine.slot);
    toast("已固定为谱 " + mine.slot + "（" + polSign(mine.polarity) + " " + rtText(mine) + "）；对比谱图 " + stored.length + "/" + MAX_PINS, "ok");
    return { ok: true, pin: Object.assign({}, mine) };
  }
  function removePin(id) {
    var defs = pinDefs();
    var left = defs.filter(function (d) { return d.id !== id; });
    if (left.length === defs.length) return false;
    writePins(left);
    setPinStatus("");
    return true;
  }
  function setPinHidden(id, hidden) {
    var defs = pinDefs(), hit = false;
    var next = defs.map(function (d) {
      if (d.id !== id) return d;
      hit = true;
      return Object.assign({}, d, { hidden: !!hidden });
    });
    if (hit) writePins(next);
    return hit;
  }
  /** 全部清除: asks first in the page's dialog (where there is one). Resolves true when cleared. */
  function clearPins() {
    var n = pinDefs().length;
    if (!n) return Promise.resolve(false);
    var sh = LCMS.ui.shell;
    var ask = sh && typeof sh.ask === "function"
      ? sh.ask("全部清除对比谱图", "移除全部 " + n + " 张对比谱图？在其上添加的标注保留。", "全部清除", "取消")
      : Promise.resolve(true);
    return Promise.resolve(ask).then(function (yes) {
      if (!yes) return false;
      writePins([]);
      setPinStatus("");
      return true;
    });
  }

  // after any change of the definitions: one sync, once the run's chromatograms are read
  function scheduleSync() {
    if (st.syncQueued) return;
    st.syncQueued = true;
    Promise.resolve().then(function () { st.syncQueued = false; syncPins(); });
  }
  function syncPins() {
    if (!st.root || !st.els.pinStack) return;
    if (st.loadedFor !== runKey() || !st.chroms.length) return;
    var seen = {};
    pinDefs().forEach(function (d) {
      if (!d || !d.id) return;
      seen[d.id] = true;
      var rec = st.pins[d.id];
      if (rec && !sameSpectrum(rec.def, d)) { dropPin(rec); rec = null; }
      if (!rec) {
        rec = st.pins[d.id] = { id: d.id, def: d, data: null, plot: null, box: null, gen: 0, keepRange: null, keepZoom: null, specKey: null };
        var hand = st.handover[d.id];
        delete st.handover[d.id];
        if (hand && sameSpectrum(hand.def, d) && sameBg(hand.def.bg, d.bg)) {
          rec.data = hand.data;
          rec.keepRange = hand.range;
        } else {
          fetchPin(rec);
        }
      } else {
        var bgChanged = !sameBg(rec.def.bg, d.bg);
        rec.def = d;
        if (bgChanged) {   // read again with the new background (the panel keeps its m/z range)
          if (rec.plot && rec.hadData) rec.keepRange = rec.plot.getXRange();
          fetchPin(rec);
        }
      }
    });
    recs().forEach(function (r) { if (!seen[r.id]) dropPin(r); });
    if (st.bgPick && st.bgPick.target !== "live" && !seen[st.bgPick.target]) endBgPick();
    renderPins();
    renderPinBar();
    applyOverlays();
    refreshNotes();
  }
  function dropPinPlot(rec) {
    if (rec.plot) rec.plot.destroy();
    rec.plot = null;
    rec.specKey = null;
  }
  function dropPin(rec) {
    rec.gen++;
    dropPinPlot(rec);
    if (rec.box && rec.box.parentNode) rec.box.parentNode.removeChild(rec.box);
    rec.box = null;
    if (st.pins[rec.id] === rec) delete st.pins[rec.id];
  }
  function dropAllPins() {
    recs().forEach(dropPin);
    st.pins = {};
    st.handover = {};
  }

  function notFound(note) { return { found: false, mz: [], y: [], note: note }; }
  /** Reads a pin's spectrum from the run as it is now (no channel: never replaced by a zoom). A scan
   *  is found only where a scan of its polarity lies within tol() of its time; a range where scans of
   *  its polarity lie in it. */
  function fetchPin(rec) {
    var v = view(), d = rec.def, g = st.gen, my = ++rec.gen;
    function done(data) {
      if (my !== rec.gen || g !== st.gen || st.pins[rec.id] !== rec) return;
      if (data.found && d.bg && !data.bgDone) {
        data.bgDone = true;
        withBg(data, d.polarity, d.bg).then(function () {
          if (data.bgError) data.note = (data.note ? data.note + "；" : "") + data.bgError + "，未扣除背景";
          done(data);
        });
        return;
      }
      delete data.bgDone;
      data.seq = ++st.dataSeq;
      rec.data = data;
      renderPins();
      renderPinBar();
      applyOverlays();
    }
    function failed(err) {
      if (err && err.code === "E_STALE") return;
      if (d.kind === "scan" && err && err.code === "E_INPUT") done(notFound("在当前数据中找不到该扫描"));
      else done(notFound("读取失败：" + ((err && (err.message_zh || err.message)) || err)));
    }
    if (!v || typeof v.scanAt !== "function" || typeof v.spectrum !== "function") { done(notFound("读取失败：没有可读取的数据")); return; }
    if (d.kind === "scan") {
      Promise.resolve(v.scanAt(d.rt, { polarity: d.polarity })).then(function (r) {
        if (!r || !(r.index >= 0) || !(Math.abs(r.rt - d.rt) <= tol())) { done(notFound("在当前数据中找不到该扫描")); return; }
        done({ found: true, kind: "scan", mz: r.mz || [], y: r.y || [], index: r.index, rt: r.rt, note: "" });
      }, failed);
    } else {
      Promise.resolve(v.spectrum(d.rt0, d.rt1, { polarity: d.polarity, maxPoints: RANGE_POINTS })).then(function (r) {
        if (!r || !(r.scans > 0) || r.nearest) { done(notFound("该时间范围内没有该极性的扫描")); return; }
        var note = d.scans != null && r.scans !== d.scans ? "扫描数与固定时不同（固定时 " + d.scans + "，现在 " + r.scans + "）" : "";
        done({ found: true, kind: "range", mz: r.mz || [], y: r.y || [], scans: r.scans, points: r.points, note: note });
      }, failed);
    }
  }
  function pinDetail(rec) {
    var d = rec.def, data = rec.data;
    return rangeDetailOf(d.rt0, d.rt1, d.polarity, data.mz, data.points, "viewer-pin-" + rec.id + "-detail", rec.box, data.bg || null);
  }
  // some of el within the viewer's visible height (and the window's)
  function inSight(el) {
    if (!el || !el.isConnected || !st.root) return false;
    var r = el.getBoundingClientRect(), v = st.root.getBoundingClientRect();
    if (!r.height || !v.height) return false;
    var top = Math.max(v.top, 0), bottom = Math.min(v.bottom, window.innerHeight || v.bottom);
    return r.bottom > top && r.top < bottom;
  }

  // Titles are composed from the definition and the data as read now (scan numbers and counts can
  // change after processing; species ids change on reprocessing).
  function pinTitle(rec) {
    var d = rec.def, data = rec.data, found = !!(data && data.found);
    var s = "谱 " + d.slot + " · ";
    var scans = found && data.scans != null ? "（" + data.scans + " 次扫描）" : "";
    if (d.kind === "range" && d.from === "species" && d.species) {
      return s + "物种 " + (d.species.mass != null ? fmt(d.species.mass, 2) + " Da" : "") +
        (d.species.name ? "「" + d.species.name + "」" : "") + " · RT " + fmt(d.rt0, 3) + "–" + fmt(d.rt1, 3) + " min 平均" + scans;
    }
    if (d.kind === "scan") {
      return s + "扫描" + (found && data.index != null ? " #" + data.index : "") + " · RT " + fmt(found && data.rt != null ? data.rt : d.rt, 3) + " min";
    }
    return s + "显示用平均谱 · RT " + fmt(d.rt0, 3) + "–" + fmt(d.rt1, 3) + " min" + scans;
  }
  function pinSubtitle(rec) {
    var data = rec.data;
    return polZh(rec.def.polarity) + (data && data.bg ? " · " + bgNote(data.bg) : "") +
      (!data ? " · 正在读取…" : data.note ? " · " + data.note : "");
  }
  // a pin's times as its title gives them (3 decimals)
  function rtText(d) { return d.kind === "scan" ? "RT " + fmt(d.rt, 3) : "RT " + fmt(d.rt0, 3) + "–" + fmt(d.rt1, 3); }
  function polSign(p) { return pol(p) < 0 ? "−" : "+"; }
  // the short text of a chip in the bar (the polarity sign is a span of its own)
  function pinLabel(d) {
    if (d.from === "species" && d.species && d.species.mass != null) return "物种 " + fmt(d.species.mass, 2) + " Da";
    return rtText(d);
  }
  // what a chip's checkbox is called (screen readers): number, polarity, times, kind
  function pinName(d) {
    return "谱 " + d.slot + "：" + polZh(d.polarity) + " " + (d.from === "species" && d.species && d.species.mass != null ? "物种 " + fmt(d.species.mass, 2) + " Da " : "") +
      rtText(d) + " min" + (d.kind === "range" ? " 平均" : " 扫描");
  }
  function pinSpec(rec, has, last, L) {
    var d = rec.def, data = rec.data, slot = d.slot;
    return {
      id: "spectrum-pin", title: pinTitle(rec), subtitle: pinSubtitle(rec),
      x: { label: "m/z", unit: "", digits: 4, hideTitle: !!(st.linked && !last), hideTicks: !!(st.compact && st.linked && !last) }, y: yAxis(),
      height: pinH(L, last),
      // the number's colour in front of the title: the link to its chip and its marks on the RT plots
      swatch: cat(slot),
      // 1.5 px: the lighter slots of the palette stay visible next to the live trace
      series: has ? [P().spectrumSeries((d.kind === "range" ? "平均谱" : "单次扫描") + (data.bg ? " − 背景" : ""), data.mz, data.y, drawKind(data),
                                        { color: cat(slot), width: 1.5 })] : [],
      // a panel without data stays out of the group: its range would spoil the common one
      syncKey: st.linked && has ? PIN_SYNC : null, groupReset: true, peakLabels: st.peakLabels,
      detail: has && d.kind === "range" ? pinDetail(rec) : null,
      notes: notesFor(d, false),
      onNote: onNoteFor("spectrum", d),
      onClick: pinClick(rec),
      tools: pinTools(rec),
      emptyText: !data ? "正在读取…" : data.found ? (data.bg ? "扣除背景后没有信号" : d.kind === "range" ? "该时间范围没有信号" : "该扫描没有信号")
                                                  : (data.note || "无数据"),
      fileBase: base("谱" + slot),
    };
  }
  // a pinned panel's tools: 移除, and after a click on a peak of the other polarity a button that
  // switches the polarity and extracts that peak's EIC
  function pinTools(rec) {
    var slot = rec.def.slot, t = [];
    var o = rec.offer;
    if (o) {
      t.push({ id: "pin-switch-eic", label: "切换到" + polZh(o.polarity) + "并提取 EIC", help: "viewer:pins",
               title: "把色谱切换到" + polZh(o.polarity) + "，并提取 m/z " + fmt(o.mz, 4) + " 的 EIC",
               onClick: function () { switchAndExtract(rec); } });
    }
    t = t.concat(bgTools(rec.id, !!rec.def.bg));
    t.push({ id: "pin-remove", label: "移除", title: "移除谱 " + slot + "（在其上添加的标注保留）", ariaLabel: "移除谱 " + slot, help: "viewer:pins",
             onClick: function () { removePin(rec.id); } });
    return t;
  }
  function setOffer(rec, offer) {
    rec.offer = offer;
    if (rec.plot) rec.plot.update({ tools: pinTools(rec) });
  }
  function switchAndExtract(rec) {
    var o = rec.offer;
    if (!o) return;
    // the button goes with the offer: when it had the keyboard focus, the focus stays on this
    // panel (its group, named by its title) rather than falling to the page
    var btn = rec.plot && rec.plot.el ? rec.plot.el.querySelector('[data-tool="pin-switch-eic"]') : null;
    var keep = !!btn && document.activeElement === btn;
    var hold = function () {
      var g = rec.plot && !rec.plot.destroyed ? rec.plot.el : null;
      if (!keep || !g || !g.isConnected) return;
      var a = document.activeElement;
      if (a && a !== document.body && a.isConnected) return;
      if (!g.hasAttribute("tabindex")) g.setAttribute("tabindex", "-1");
      try { g.focus({ preventScroll: true }); } catch (e) { g.focus(); }
    };
    setOffer(rec, null);
    setPolarity(o.polarity);
    if (st.els.mz) st.els.mz.value = o.mz.toFixed(4);
    setPick(o.mz, o.polarity);
    hold();
    addEic(o.mz, parseFloat(st.els.tol.value), st.els.unit.value).then(function (e) {
      hold();
      if (e) toast("已切换到" + polZh(o.polarity) + "并提取 EIC：m/z " + fmt(o.mz, 4) + "（见下方 EIC 图）", "ok");
    });
  }
  // the m/z range of the linked spectra (a member of the group), or null
  function linkedRange() {
    var cands = [st.plots.spectrum].concat(shownRecs().map(function (r) { return r.plot; }));
    for (var i = 0; i < cands.length; i++) {
      var p = cands[i];
      if (p && !p.destroyed && p.u && p.spec.syncKey === PIN_SYNC) return p.getXRange();
    }
    return null;
  }
  /** The pinned panels, in RT order under the live spectrum. A panel is made again only when what
   *  it draws changed (its data, the y mode, the link, being the lowest); it keeps its m/z range,
   *  and a new one opens at the linked range. */
  function renderPins() {
    var stack = st.els.pinStack;
    if (!stack) return;
    recs().forEach(function (r) {
      if (!r.def.hidden) return;
      dropPinPlot(r);
      if (r.box && r.box.parentNode) r.box.parentNode.removeChild(r.box);
    });
    var shown = shownRecs();
    var last = shown[shown.length - 1];
    var L = layout();
    var group = st.linked ? linkedRange() : null;
    shown.forEach(function (rec) {
      if (!rec.box) {
        rec.box = h("div", "vw-pinbox");
        rec.box.setAttribute("data-pin", rec.id);
      }
      stack.appendChild(rec.box);   // in RT order
      var has = recHasData(rec);
      var key = [rec.data ? rec.data.seq : 0, st.yMode, st.linked ? 1 : 0, st.compact ? 1 : 0, rec === last ? 1 : 0, rec.def.slot, scanKind()].join("|");
      if (rec.plot && rec.specKey === key) {
        rec.plot.setTitle(pinTitle(rec), pinSubtitle(rec));
        rec.plot.setHeight(pinH(L, rec === last));   // 紧凑: the share changes with the count
        return;
      }
      var keep = rec.keepRange || (rec.plot && rec.hadData ? rec.plot.getXRange() : null);
      rec.keepRange = null;
      // its y zoom and 后退缩放 steps too (converted on a switch of 纵轴, rebuildPanels)
      var zkeep = rec.keepZoom || (rec.plot && rec.hadData ? { state: rec.plot.zoomState(), ref: null } : null);
      rec.keepZoom = null;
      dropPinPlot(rec);
      rec.plot = P().create(rec.box, pinSpec(rec, has, rec === last, L));
      rec.specKey = key;
      rec.hadData = has;
      var r = keep || group;
      if (has && r) rec.plot.setXRange(r[0], r[1], { group: false });
      if (has && zkeep) rec.plot.adoptZoom(zkeep.state, zkeep.ref);
    });
    stack.style.display = shown.length ? "" : "none";
    resizeOnShow();
    updateLive();
  }
  // the live panel: 「已固定为谱 n」, the count on 固定此谱, and its m/z title under the pins when
  // linked (made again with its zoomed points kept, plots.update)
  function updateLive() {
    var p = st.plots.spectrum;
    if (!p) return;
    p.setTitle(null, liveSubtitle());
    var t0 = (p.spec.tools || [])[0];
    if (t0 && t0.id === "pin" && t0.label !== pinBtnLabel()) p.update({ tools: liveTools() });
    var hide = liveTitleHidden();
    if (!!p.spec.x.hideTitle !== hide) p.update({ x: Object.assign({}, p.spec.x, { hideTitle: hide }) }, { keepZoom: true });
  }
  // re-creates the live panel and every shown pin with the current mode and link; each keeps its
  // m/z range, or all take `to`
  // src: the panel whose range the others take (联动 switched on); its y zoom goes to all of them
  function rebuildPanels(to, src) {
    var live = st.plots.spectrum;
    st.liveKeep = to || (live && liveHasSignal() ? live.getXRange() : null);
    // each panel keeps its y zoom and its 后退缩放 steps; a switch between 相对强度 and an absolute
    // axis converts them, linked, with the largest highest point in view among the panels
    // keeping its picture
    var panels = shownRecs().filter(function (r) { return r.plot; }).map(function (r) { return r.plot; });
    if (live) panels.unshift(live);
    var ref = 0, one = src ? src.zoomState() : null;
    if (st.linked) panels.forEach(function (p) { var v = p.zoomState().vis; if (v > ref) ref = v; });
    function zoomKeep(p) {
      var z = p.zoomState();
      if (one) z.yz = one.yz;
      return { state: z, ref: st.linked && ref > 0 ? ref : null };
    }
    st.liveZoomKeep = live ? zoomKeep(live) : null;
    shownRecs().forEach(function (r) {
      if (to) r.keepRange = to.slice();
      else if (r.plot && r.hadData) r.keepRange = r.plot.getXRange();
      if (r.plot) r.keepZoom = zoomKeep(r.plot);
    });
    if (st.els.spectrum && st.plots.spectrum) renderSpectrum();
    renderPins();
    applyOverlays();
  }
  /** 相对强度 / 绝对强度 / 统一纵轴 for every spectrum panel. */
  function setYMode(m) {
    if (Y_MODES.indexOf(m) < 0) return st.yMode;
    if (m === st.yMode) return m;
    st.yMode = m;
    writePrefs();
    rebuildPanels(null);
    return m;
  }
  /** 标峰 on every spectrum panel (the live one and the pins): the m/z of the tallest peaks in view. */
  function setPeakLabels(on) {
    on = !!on;
    if (on === st.peakLabels) return on;
    st.peakLabels = on;
    writePrefs();
    var live = st.plots.spectrum;
    if (live) live.update({ peakLabels: on, tools: liveTools() });
    recs().forEach(function (r) { if (r.plot) r.plot.update({ peakLabels: on }); });
    return on;
  }
  /** 联动 m/z: on, every panel takes the live panel's range (or the top pin's when it is empty). */
  function setLinked(on) {
    on = !!on;
    if (st.els.linkCb) st.els.linkCb.checked = on;
    if (on === st.linked) return on;
    var to = null, src = null;
    if (on) {
      var live = st.plots.spectrum;
      if (live && liveHasSignal()) { to = live.getXRange(); src = live; }
      else {
        var top = shownRecs().filter(function (r) { return r.plot && recHasData(r); })[0];
        to = top ? top.plot.getXRange() : null;
        src = top ? top.plot : null;
      }
    }
    st.linked = on;
    writePrefs();
    rebuildPanels(to, src);
    return on;
  }
  /** 紧凑: the pinned panels share the viewer's height (see pinH). */
  function setCompact(on) {
    on = !!on;
    if (st.els.compactCb) st.els.compactCb.checked = on;
    if (on === st.compact) return on;
    st.compact = on;
    writePrefs();
    renderPins();
    applyOverlays();
    return on;
  }
  // a peak clicked on a pinned panel: picked and its EIC extracted as on the live one, but the
  // page stays where it is (the panel clicked stays in view; a toast says where the EIC is); a
  // spectrum of the other polarity only picks the peak (EICs are read in the polarity shown): a
  // toast says so and the panel offers to switch the polarity and extract
  function pinClick(rec) {
    return function (x, y, ev, plot) {
      if (!(plot.table[0] || []).length || !isFinite(x)) return;
      var mz = peakNear(plot, x);
      var p = pol(rec.def.polarity);
      if (st.els.mz) st.els.mz.value = mz.toFixed(4);
      if (p === st.polarity) {
        setPick(mz, p);
        addEic(mz, parseFloat(st.els.tol.value), st.els.unit.value).then(function (e) {
          if (e) toast("已提取 EIC：m/z " + fmt(mz, 4) + "（见下方 EIC 图）", "ok");
        });
      } else {
        var hint = "谱 " + rec.def.slot + " 为" + polZh(p) + "谱：EIC 按当前极性（" + polZh(st.polarity) + "）提取，可在该图上切换极性并提取";
        setPick(mz, p, hint);
        setOffer(rec, { mz: mz, polarity: p });
        toast(hint, "info");
      }
    };
  }

  // the bar: 对比谱图（n/8）, a chip per pin, 联动 m/z, 纵轴, 紧凑, 导出对比 ▾, 全部清除, status.
  // The bar and the panels are one section: the bar stays at the top of the viewer while the
  // panels scroll under it (on wide screens), and goes with the last panel
  function buildPinBar(body) {
    var area = h("div", "vw-pinarea");
    st.els.pinArea = area;
    body.appendChild(area);
    var bar = h("div", "vw-bar vw-pins");
    bar.setAttribute("data-ctl", "pins");
    bar.style.display = "none";
    var tg = h("span", "vw-g");
    st.els.pinCount = h("span", "vw-pt", "对比谱图");
    tg.appendChild(st.els.pinCount);
    var q = helpBtn("viewer:pins", "对比谱图", { target: bar });
    if (q) tg.appendChild(q);
    bar.appendChild(tg);
    st.els.pinChips = h("span", "vw-pinchips");
    bar.appendChild(st.els.pinChips);
    var ll = h("label");
    var lcb = h("input");
    lcb.type = "checkbox";
    lcb.checked = st.linked;
    lcb.setAttribute("data-ctl", "pin-link");
    lcb.addEventListener("change", function () { setLinked(lcb.checked); });
    ll.appendChild(lcb);
    ll.appendChild(document.createTextNode("联动 m/z"));
    ll.title = "当前谱和固定的谱图共用 m/z 范围，一起缩放";
    st.els.linkCb = lcb;
    bar.appendChild(withHelp(ll, "viewer:pin-link", "联动 m/z"));
    // the y axis of all spectra, as the live toolbar's buttons (here too: it stays in view)
    var yl = h("label");
    yl.appendChild(h("span", "vw-l", "纵轴"));
    var ys = h("select");
    ys.setAttribute("data-ctl", "pin-ymode");
    Y_MODES.forEach(function (m) {
      var o = h("option", null, Y_ZH[m]);
      o.value = m;
      ys.appendChild(o);
    });
    ys.value = st.yMode;
    ys.addEventListener("change", function () { setYMode(ys.value); });
    yl.appendChild(ys);
    st.els.yModeSel = ys;
    bar.appendChild(withHelp(yl, "viewer:spectrum-y", "质谱纵轴"));
    var cl = h("label");
    var ccb = h("input");
    ccb.type = "checkbox";
    ccb.checked = st.compact;
    ccb.setAttribute("data-ctl", "pin-compact");
    ccb.addEventListener("change", function () { setCompact(ccb.checked); });
    cl.appendChild(ccb);
    cl.appendChild(document.createTextNode("紧凑"));
    cl.title = "固定的谱图一起放进窗口高度（每张较矮，联动时只在最下面一张标 m/z 刻度）";
    st.els.compactCb = ccb;
    bar.appendChild(cl);   // explained by the bar's own "?" (对比谱图)
    var items = [
      { label: "对比图 SVG", title: "当前谱和显示中的固定谱图合成一张矢量图（按当前缩放）", kind: "svg", run: function () { exportStack("svg"); } },
      { label: "对比图 PNG（2 倍分辨率）", title: "合成一张位图，2 倍屏幕分辨率", kind: "png", run: function () { exportStack("png"); } },
      { label: "对比数据 CSV", title: "各谱图在当前 m/z 范围内的数据，每行一个数据点（原始强度）", kind: "csv", run: function () { exportStack("csv"); } },
    ];
    var ex;
    if (typeof P().menuButton === "function") {
      ex = P().menuButton("导出对比 ▾", "把当前谱和显示中的固定谱图一起保存为图片或数据", items, { "data-ctl": "pins-export" });
    } else {
      ex = h("button", "vw-btn", "导出对比");
      ex.type = "button";
      ex.setAttribute("data-ctl", "pins-export");
      ex.addEventListener("click", function () { exportStack("svg"); });
    }
    var eg = h("span", "vw-g");
    eg.appendChild(ex);
    var eq = helpBtn("viewer:pins-export", "导出对比", { target: ex });
    if (eq) eg.appendChild(eq);
    bar.appendChild(eg);
    var clr = h("button", "vw-btn", "全部清除");
    clr.type = "button";
    clr.setAttribute("data-ctl", "pins-clear");
    clr.title = "移除全部对比谱图（先询问；在其上添加的标注保留）";
    clr.addEventListener("click", function () { clearPins(); });
    bar.appendChild(clr);
    st.els.pinStatusEl = h("span", "vw-l");
    st.els.pinStatusEl.setAttribute("role", "status");
    bar.appendChild(st.els.pinStatusEl);
    st.els.pinBar = bar;
    area.appendChild(bar);
  }
  // the chips are made again on every change: the focused control (a chip's checkbox or ×) keeps
  // the focus, on the next chip's (or the one before) when its own chip went, else on 固定此谱
  function focusedChip() {
    var box = st.els.pinChips, a = document.activeElement;
    if (!box || !a || !box.contains(a)) return null;
    var chip = a.closest ? a.closest("[data-pin]") : null;
    if (!chip) return null;
    var all = Array.prototype.slice.call(box.querySelectorAll(".vw-pin"));
    return { id: chip.getAttribute("data-pin"), ctl: a.getAttribute("data-ctl"), index: all.indexOf(chip) };
  }
  function restoreChipFocus(f) {
    if (!f) return;
    var box = st.els.pinChips;
    var chips = Array.prototype.slice.call(box.querySelectorAll(".vw-pin"));
    var chip = chips.filter(function (c) { return c.getAttribute("data-pin") === f.id; })[0];
    if (!chip && chips.length) chip = chips[Math.min(f.index, chips.length - 1)];
    var el = chip ? chip.querySelector('[data-ctl="' + f.ctl + '"]') || chip.querySelector("input") : null;
    if (!el && st.plots.spectrum && st.plots.spectrum.el) el = st.plots.spectrum.el.querySelector('[data-tool="pin"]');
    if (el && el.focus) el.focus();
  }
  function renderPinBar() {
    var bar = st.els.pinBar;
    if (!bar) return;
    var ready = st.loadedFor === runKey() && st.chroms.length > 0;
    var defs = ready ? pinDefs().slice().sort(byTime) : [];
    bar.style.display = defs.length ? "" : "none";
    st.els.pinCount.textContent = "对比谱图（" + defs.length + "/" + MAX_PINS + "）";
    if (st.els.linkCb) st.els.linkCb.checked = st.linked;
    if (st.els.yModeSel) st.els.yModeSel.value = st.yMode;
    if (st.els.compactCb) st.els.compactCb.checked = st.compact;
    var box = st.els.pinChips;
    var focus = focusedChip();
    box.innerHTML = "";
    defs.forEach(function (d) {
      var rec = st.pins[d.id];
      var miss = !!(rec && rec.data && !rec.data.found);
      var chip = h("span", "vw-pin" + (d.hidden ? " vw-off" : "") + (miss ? " vw-miss" : ""));
      chip.setAttribute("data-pin", d.id);
      chip.title = (rec ? pinTitle(rec) : "谱 " + d.slot) + " · " + polZh(d.polarity) + (miss ? " · " + rec.data.note : "");
      var lab = h("label");
      var cb = h("input");
      cb.type = "checkbox";
      cb.checked = !d.hidden;
      cb.setAttribute("data-ctl", "pin-show");
      cb.setAttribute("aria-label", "显示" + pinName(d) + (miss ? "（未找到）" : ""));
      cb.addEventListener("change", function () { setPinHidden(d.id, !cb.checked); });
      lab.appendChild(cb);
      var sw = h("span", "vw-sw");
      sw.style.background = cat(d.slot);
      sw.setAttribute("aria-hidden", "true");
      lab.appendChild(sw);
      lab.appendChild(h("span", "vw-pn", String(d.slot)));
      var pp = h("span", "vw-pp", polSign(d.polarity));
      pp.setAttribute("aria-hidden", "true");
      lab.appendChild(pp);
      lab.appendChild(h("span", "vw-pl", pinLabel(d) + (miss ? "（未找到）" : "")));
      chip.appendChild(lab);
      var x = h("button", null, "×");
      x.type = "button";
      x.setAttribute("data-ctl", "pin-remove");
      x.title = "移除谱 " + d.slot + "（Delete）";
      x.setAttribute("aria-label", "移除谱 " + d.slot);
      x.addEventListener("click", function () { removePin(d.id); });
      chip.appendChild(x);
      // Delete / Backspace on a chip's control removes the pin
      chip.addEventListener("keydown", function (e) {
        if ((e.key === "Delete" || e.key === "Backspace") && !e.ctrlKey && !e.metaKey && !e.altKey) {
          e.preventDefault();
          e.stopPropagation();
          removePin(d.id);
        }
      });
      box.appendChild(chip);
    });
    setPinStatus(defs.length ? st.pinStatus : "");
    restoreChipFocus(focus);
  }

  // 导出对比: what is on screen, top to bottom: the live spectrum (unless a shown pin is the same
  // spectrum), then the shown pins with data
  function stackEntries() {
    var out = [], live = liveDef();
    var shown = shownRecs().filter(function (r) { return r.plot && recHasData(r); });
    if (st.plots.spectrum && liveHasSignal() && !shown.some(function (r) { return sameSpectrum(r.def, live); })) {
      out.push({ plot: st.plots.spectrum, key: "当前", label: st.plots.spectrum.spec.title, polarity: polZh(live.polarity) });
    }
    shown.forEach(function (r) {
      out.push({ plot: r.plot, key: String(r.def.slot), label: r.plot.spec.title, polarity: polZh(r.def.polarity) });
    });
    return out;
  }
  function exportStack(kind) {
    var ex = LCMS.ui.plotexport;
    var entries = stackEntries();
    if (!entries.length) { setPinStatus("没有可导出的谱图", true); return Promise.resolve(null); }
    if (!ex || typeof ex.saveStack !== "function") { setPinStatus("本页不能导出对比图", true); return Promise.resolve(null); }
    var opts = { fileBase: base("对比谱图"), title: runName() + " · 对比谱图 · 纵轴：" + Y_ZH[st.yMode], sharedX: st.linked };
    return Promise.resolve(ex.saveStack(entries, kind, opts)).catch(function () { return null; /* reported by plotexport */ });
  }

  // after processing: the live spectrum and every pin are read again from the run processing used
  function refetchAll() {
    st.bgCache = {};
    if (st.sel && st.spectrum) {
      var keep = st.plots.spectrum && liveHasSignal() ? st.plots.spectrum.getXRange() : null;
      if (st.sel.kind === "scan") showScan(st.sel.rt, { keep: keep });
      else showRange(st.sel.rt0, st.sel.rt1, { keep: keep });
    }
    recs().forEach(function (r) {
      if (r.plot && r.hadData) r.keepRange = r.plot.getXRange();
      fetchPin(r);
    });
  }
  function setPolarity(p) {
    p = pol(p);
    if (p == null || p === st.polarity) return;
    st.polarity = p;
    if (st.els.polSel) st.els.polSel.value = String(p);
    st.eics.forEach(function (e) { e.stale = true; });
    renderChroms(true);
    refreshEics();
    st.spectrum = null;
    setPick(null);
    renderSpectrum();
  }
  // P on the free viewer pins the live spectrum: no modifier, not while typing (as N for notes)
  function onKey(e) {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.isComposing) return;
    if (e.key === "Escape") {
      if (st.bgPick) { endBgPick(); toast("已取消选择背景"); }
      return;
    }
    if (e.key !== "p" && e.key !== "P") return;
    var sh = LCMS.ui.shell;
    if (sh ? sh.current !== "viewer" : !isShown()) return;
    var U = LCMS.ui.util;
    var t = e.target;
    var typing = U && typeof U.isTyping === "function" ? U.isTyping(e)
      : !!(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName || "")));
    if (typing || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    pinLive();
  }

  // ---------------------------------------------------------------- public
  function goto(p) {
    p = p || {};
    return (st.loading || load()).then(function () {
      if (p.polarity != null && pol(p.polarity) !== st.polarity && st.els.polSel) {
        st.polarity = pol(p.polarity);
        st.els.polSel.value = String(st.polarity);
        renderChroms(false);
      }
      var tasks = [];
      if (p.rt != null && isFinite(p.rt)) {
        var half = p.half_width != null ? p.half_width : 1;
        if (st.plots.chrom) st.plots.chrom.setXRange(p.rt - half, p.rt + half);
        tasks.push(showScan(p.rt));
      }
      if (p.mz != null && isFinite(p.mz)) tasks.push(addEic(+p.mz, parseFloat(st.els.tol.value), st.els.unit.value, { reveal: true }));
      return Promise.all(tasks);
    });
  }
  function isShown() { return !!(st.root && st.root.offsetParent !== null && st.root.getClientRects().length); }
  function onNoteNew(p) {
    if (!st.root || (p && p.scope === "species")) return;
    if (!(p && p.scope === "viewer") && !isShown()) return;
    var hv = P().hover();
    var mine = function (pl) {
      return Object.keys(st.plots).some(function (k) { return st.plots[k] === pl; }) ||
        recs().some(function (r) { return r.plot === pl; });
    };
    var plot = (hv && mine(hv.plot) ? hv.plot : null) || st.plots.chrom;
    if (!plot) return;
    var x = hv && hv.plot === plot ? hv.x : null;
    if (x == null) { var r = plot.getXRange(); x = r ? (r[0] + r[1]) / 2 : 0; }
    var isSpec = plot.spec.id === "spectrum" || plot.spec.id === "spectrum-pin";
    plot.promptNote(x, isSpec && hv && hv.plot === plot ? hv.y : null);
  }

  function init(root) {
    var el = root || document.getElementById("viewer-root");
    if (!el) return false;
    if (st.root !== el) {
      st.root = el;
      readPrefs();
      ensureCss();
      el.classList.add("vw-root");
      buildDom();
      renderNoteList();
    }
    load();
    return true;
  }
  function reset() {
    Object.keys(st.plots).forEach(function (k) { st.plots[k].destroy(); });
    st.plots = {};
    dropAllPins();       // the pins of the next run come with its review
    st.localPins = [];
    st.pinStatus = "";
    st.liveKeep = null;
    st.liveZoomKeep = null;
    st.liveBg = null;
    st.bgCache = {};
    st.bgPick = null;
    st.chroms = [];
    st.eics = [];
    st.spectrum = null;
    st.sel = null;
    st.pick = null;
    st.gen++;            // a reading of the previous run that is still under way is dropped
    st.loadedFor = null;
    st.loadingFor = null;
    st.loading = null;
    st.polarity = null;
    if (st.root) { buildDom(); renderNoteList(); }
  }

  var wired = false;
  function wire() {
    if (wired || !LCMS.bus) return;
    wired = true;
    var bus = LCMS.bus;
    // another run: nothing of the previous run's result is kept (UV delay, species marks)
    bus.on("run:opened", function () { st.lastBundle = null; st.localNotes = []; reset(); init(); });
    bus.on("process:done", function (p) {
      if (p && p.bundle) st.lastBundle = p.bundle;
      // the chromatograms may have been drawn before the result (and its UV delay) was there
      // the processed store is in the View worker before process:done: the live spectrum and every
      // pin are read again from it (lock-mass corrected, polarity as stated, RT window)
      if (!st.root) init();
      else load().then(function (ok) { if (ok) { renderChroms(true); refetchAll(); } });
    });
    bus.on("viewer:goto", function (p) { if (!st.root) init(); goto(p); });
    bus.on("tab:show", function (p) { if (p && p.name === "viewer") { init(); applyHeights(); } });
    var resizeTimer = null;
    window.addEventListener("resize", function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(applyHeights, 150);
    });
    bus.on("note:changed", function () { refreshNotes(); });
    bus.on("review:changed", function () { refreshNotes(); scheduleSync(); });
    bus.on("note:new", onNoteNew);
    bus.on("viewer:pin", function () { pinLive(); });
    document.addEventListener("keydown", onKey);
  }

  LCMS.ui.viewer = {
    init: init, goto: goto, addEic: addEic, showScan: showScan, showRange: showRange, reset: reset,
    setSpeciesOverlay: function (on) { st.speciesOverlay = !!on; if (st.els.overlayCb) st.els.overlayCb.checked = !!on; applyOverlays(); },
    plots: function () { return st.plots; },
    eics: function () { return st.eics.slice(); },
    /** The peak clicked last on the spectrum ({mz, polarity}), or null; setPick(mz) chooses one. */
    pick: function () { return st.pick ? { mz: st.pick.mz, polarity: st.pick.polarity } : null; },
    setPick: setPick,
    /** 「从 TIC 中排除此离子」 for the chosen peak: the settings' answer ({ok, added, ...}) or null. */
    excludePick: excludePick,
    pickEntry: function (mz, polarity) { return pickEntry(mz, polarity == null ? st.polarity : polarity).entry; },
    ready: function () { return st.loading || Promise.resolve(false); },
    // pinned spectra
    /** 固定此谱: pins the live spectrum; {ok, pin?, reason_zh?}. */
    pin: pinLive,
    addPin: function (def) { return addPin(def, null); },
    /** The definitions in slot order, with found (null while reading), note and shown. */
    pins: function () {
      return pinDefs().slice().sort(function (a, b) { return a.slot - b.slot; }).map(function (d) {
        var r = st.pins[d.id];
        return Object.assign({}, d, { found: r && r.data ? !!r.data.found : null, note: r && r.data ? r.data.note || "" : "",
                                      shown: !!(r && r.plot), bgApplied: !!(r && r.data && r.data.bg) });
      });
    },
    removePin: removePin,
    setPinHidden: setPinHidden,
    clearPins: clearPins,
    yMode: function () { return st.yMode; },
    setYMode: setYMode,
    peakLabels: function () { return st.peakLabels; },
    setPeakLabels: setPeakLabels,
    linked: function () { return st.linked; },
    setLinked: setLinked,
    compact: function () { return st.compact; },
    setCompact: setCompact,
    /** The time tolerance (min) within which two spectra are the same (half the run's shortest
     *  median scan interval, at most 1e-4 min). */
    tol: tol,
    /** {id: plot} of the pinned panels shown. */
    pinPlots: function () {
      var o = {};
      recs().forEach(function (r) { if (r.plot) o[r.id] = r.plot; });
      return o;
    },
    exportStack: exportStack,
    // 扣背景
    /** The live spectrum's background {rt0, rt1} (kept from scan to scan), or null. */
    background: function () { return st.liveBg ? { rt0: st.liveBg.rt0, rt1: st.liveBg.rt1 } : null; },
    setBackground: setBackground,
    /** Picks the background of target ("live" or a pin id) by the next drag on an RT plot. */
    pickBackground: function (target) { return startBgPick(target == null ? "live" : target); },
    cancelBackgroundPick: endBgPick,
    /** The target whose background is being picked, or null. */
    backgroundPick: function () { return st.bgPick ? st.bgPick.target : null; },
  };

  wire();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { wire(); init(); });
  else setTimeout(function () { wire(); init(); }, 0);
})();

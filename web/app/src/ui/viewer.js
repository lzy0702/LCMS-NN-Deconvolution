/*
 * lcmsdeconv web: free viewer 「自由浏览」 (classic script; registers LCMS.ui.viewer).
 *
 * In #viewer-root: TIC/BPC and UV traces of the open run (LCMS.view.chromatograms) for one polarity;
 * a click on a trace shows the scan at that time (LCMS.view.scanAt), Shift + drag shows the averaged
 * spectrum of the range (LCMS.view.spectrum, 显示用); a click on a spectrum peak, or an m/z typed with
 * its tolerance, adds an EIC (LCMS.view.eic) to the list drawn together. An overlay switch marks the
 * species of the result (RT windows on the traces, state m/z on the spectrum). Notes have scope
 * "viewer". The peak clicked last on the spectrum can be added to the settings' list of ions left
 * out of the TIC (regions.tic_exclude; 「从 TIC 中排除此离子」: m/z of the peak ± 0.05 Da, the
 * polarity shown, one isotope peak; LCMS.ui.settings.addTicExclude, which emits
 * tic:exclude-changed); the TIC plot then offers 全部离子 / 已排除背景离子 (plots.js).
 * Listens to run:opened, process:done, viewer:goto, note:changed, review:changed, note:new.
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
  var TRACE_COLORS = { tic: cat(1), bpc: cat(2) };
  // species in the free viewer's spectrum: the page's categorical order
  var SPECIES_COLORS = [cat(1), cat(2), cat(3), cat(4), cat(5), cat(6), cat(7), cat(8)];
  var UV_COLORS = [tok("--plot-trace"), cat(7), cat(6), cat(8)];
  var EIC_COLORS = [cat(1), cat(2), cat(3), cat(4), cat(5), cat(6), cat(7), cat(8)];

  var st = {
    root: null, els: {}, plots: {}, chroms: [], polarity: null, show: { tic: true, bpc: true, uv: true },
    uvAligned: true, speciesOverlay: false, eics: [], eicSeq: 0, spectrum: null, sel: null, pick: null,
    loading: null, loadingFor: null, loadedFor: null, localNotes: [], lastBundle: null, layoutH: 0, gen: 0,
  };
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
  function specNotes() {
    return viewerNotes().filter(function (n) { return n.plot === "spectrum"; })
      .map(function (n) { return { id: n.id, x: n.x, y: n.y, text: n.text }; });
  }
  function uvOffset() { var d = uvDelay(); return d != null && !st.uvAligned ? d : 0; }
  function onNoteFor(plotId) {
    return function (note) {
      var x = note.x;
      if (plotId === "uv") {
        var off = uvOffset();
        x = Array.isArray(x) ? [x[0] - off, x[1] - off] : x - off;
      }
      var n = { scope: "viewer", plot: plotId, x: x, text: note.text };
      if (note.y != null) n.y = note.y;
      if (st.polarity != null) n.polarity = st.polarity;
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
    if (st.plots.spectrum) st.plots.spectrum.setNotes(specNotes());
    renderNoteList();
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
      li.appendChild(h("span", "vw-nk", (isSpec ? "[质谱] m/z " : "[" + (n.plot || "").toUpperCase() + "] RT ") + where + (isSpec ? "" : " min")));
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
  function zoomToNote(n) {
    var isSpec = n.plot === "spectrum";
    var plot = isSpec ? st.plots.spectrum : st.plots.chrom;
    if (!plot) return;
    var a, b;
    if (Array.isArray(n.x)) {
      a = Math.min(n.x[0], n.x[1]); b = Math.max(n.x[0], n.x[1]);
      var pad = Math.max((b - a) * 0.6, isSpec ? 0.2 : 0.05);
      a -= pad; b += pad;
    } else {
      var half = isSpec ? 2 : 0.5;
      a = n.x - half; b = n.x + half;
    }
    plot.setXRange(a, b);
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
    polSel.addEventListener("change", function () {
      st.polarity = +polSel.value;
      st.eics.forEach(function (e) { e.stale = true; });
      renderChroms(true);
      refreshEics();
      st.spectrum = null;
      setPick(null);
      renderSpectrum();
    });
    st.els.bar = bar;
    st.els.hint = h("div", "vw-hint", "单击色谱 = 该时刻的单次扫描谱 · Shift + 拖动 = 区间平均谱（显示用） · 拖动 = 缩放 · 双击 = 复原 · 单击质谱峰 = 提取 EIC");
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
  function load() {
    var v = view();
    if (!v || typeof v.chromatograms !== "function" || noRunOpen()) {
      showNoRun();
      return Promise.resolve(false);
    }
    showControls(true);
    var key = runName() + "|" + (runInfo() && runInfo().file);
    if (st.loadedFor === key && st.chroms.length) return Promise.resolve(true);
    if (st.loadingFor === key && st.loading) return st.loading;
    message("正在读取色谱…");
    st.loadingFor = key;
    var gen = st.gen;
    st.loading = Promise.resolve(v.chromatograms()).then(function (list) {
      if (gen !== st.gen) return false;
      st.loadingFor = null;
      st.chroms = (list || []).filter(function (c) { return c && c.t && c.t.length; });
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
  }
  // after a click: bring the plot that changed into view when it is below the fold
  function reveal(el) {
    if (!el || !el.scrollIntoView || !st.root || !st.root.getClientRects().length) return;
    // after the new plot has its size (the chart is laid out on the next frame)
    var go = function () { el.scrollIntoView({ block: "nearest" }); };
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
  function showScan(rt) {
    var v = view();
    if (!v || typeof v.scanAt !== "function" || !isFinite(rt)) return Promise.resolve(null);
    return Promise.resolve(v.scanAt(rt, { polarity: st.polarity })).then(function (r) {
      if (!r) return null;
      st.sel = { kind: "scan", rt: r.rt != null ? r.rt : rt };
      st.spectrum = { mz: r.mz || [], y: r.y || [], title: "质谱：扫描 #" + r.index + " · RT " + fmt(st.sel.rt, 3) + " min",
                      rt0: st.sel.rt, rt1: st.sel.rt, kind: "scan" };
      renderSpectrum();
      applyOverlays();
      return r;
    }, function (err) { message("读取扫描失败：" + ((err && (err.message_zh || err.message)) || err)); });
  }
  function showRange(a, b) {
    var v = view();
    if (!v || typeof v.spectrum !== "function") return Promise.resolve(null);
    var lo = Math.min(a, b), hi = Math.max(a, b);
    return Promise.resolve(v.spectrum(lo, hi, { polarity: st.polarity, maxPoints: 20000 })).then(function (r) {
      if (!r) return null;
      st.sel = { kind: "range", rt0: lo, rt1: hi };
      st.spectrum = { mz: r.mz || [], y: r.y || [], kind: "range", rt0: lo, rt1: hi,
                      title: "显示用平均谱 · RT " + fmt(lo, 3) + "–" + fmt(hi, 3) + " min（" + (r.scans != null ? r.scans : "?") + " 次扫描）" };
      renderSpectrum();
      applyOverlays();
      return r;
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
  function renderSpectrum() {
    if (!st.els.spectrum) return;
    if (st.plots.spectrum) {
      st.plots.spectrum.destroy();
      delete st.plots.spectrum;
    }
    var sp = st.spectrum;
    // a scan (or range) whose points all have zero intensity is shown as empty, with the message,
    // not as a flat line on a 0–1 axis a few thousandths of an m/z wide
    var signal = !!(sp && sp.mz.length && hasSignal(sp.y));
    st.plots.spectrum = P().create(st.els.spectrum, {
      id: "spectrum", title: sp ? sp.title : "质谱", subtitle: sp ? polZh(st.polarity) + (sp.kind === "range" ? " · 仅供显示，软件判别用的是各物种的窗口谱" : "") : "单击色谱选择时间",
      x: { label: "m/z", unit: "", digits: 4 }, y: { label: "强度", unit: "" },
      height: layout().spectrum,
      series: signal ? [P().spectrumSeries(sp.kind === "range" ? "平均谱" : "单次扫描", sp.mz, sp.y, scanKind())] : [],
      notes: specNotes(),
      emptyText: !sp ? "单击上方色谱选择时间" : sp.kind === "range" ? "该时间范围没有信号" : "该扫描没有信号",
      onClick: function (x, y, ev, plot) {
        if (!(plot.table[0] || []).length || !isFinite(x)) return;   // nothing drawn: no peak to take
        var mz = peakNear(plot, x);
        if (st.els.mz) st.els.mz.value = mz.toFixed(4);
        setPick(mz);
        addEic(mz, parseFloat(st.els.tol.value), st.els.unit.value, { reveal: true });
      },
      onNote: onNoteFor("spectrum"),
      fileBase: base("spectrum"),
    });
  }

  // ---------------------------------------------------------------- leave a peak out of the TIC
  // 「从 TIC 中排除此离子」: the entry added to regions.tic_exclude for the peak clicked last.
  var PICK_TOL_DA = 0.05;
  function setPick(mz) {
    st.pick = mz != null && isFinite(mz) ? { mz: mz, polarity: st.polarity } : null;
    renderPick("");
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
  function speciesList() {
    var b = getBundle();
    if (!b || !b.species) return [];
    return Object.keys(b.species).map(function (k) { return b.species[k]; })
      .filter(function (s) { return s && (s.polarity == null || pol(s.polarity) === st.polarity); });
  }
  function applyOverlays() {
    var selWin = [], selSticks = [];
    if (st.sel && st.sel.kind === "range") selWin.push({ x0: st.sel.rt0, x1: st.sel.rt1, color: P().COLORS.ink, alpha: 0.08 });
    if (st.sel && st.sel.kind === "scan") selSticks.push({ x: st.sel.rt, color: P().COLORS.ink, dash: [2, 2], width: 1, from: 0, to: 1 });
    // species: a dashed line at the apex, the mass as label and the RT window as a bar beside it
    // (no shading: windows of co-eluting species would pile up into one block)
    var spMarks = [], spSticks = [], spLegend = [];
    if (st.speciesOverlay) {
      speciesList().forEach(function (s) {
        if (s.rt_apex == null) return;
        spMarks.push({ x: s.rt_apex, label: s.mass != null ? Number(s.mass).toFixed(1) : "#" + s.id, color: P().COLORS.mark,
                       x0: s.rt_start != null ? s.rt_start : null, x1: s.rt_end != null ? s.rt_end : null, barColor: P().COLORS.range,
                       priority: s.area || s.percent_base || 0 });
      });
      // in the spectrum: the charge states of the species eluting at the shown scan or range, the
      // largest four by area; colour = species (fixed by its place in the run's species order)
      var sp = st.spectrum;
      if (sp) {
        var lo = sp.rt0, hi = sp.rt1;
        var order = speciesList();
        var here = order.filter(function (s) {
          return s.rt_start != null && s.rt_end != null && !(s.rt_end < lo || s.rt_start > hi) && s.view && (s.view.states || []).length;
        }).sort(function (a, b) { return (b.area || 0) - (a.area || 0); });
        here.slice(0, 4).forEach(function (s) {
          var color = SPECIES_COLORS[order.indexOf(s) % SPECIES_COLORS.length];
          s.view.states.forEach(function (x) {
            if (x.mz == null) return;
            var listed = x.status === "listed", fitted = x.status === "fitted";
            spSticks.push({ x: x.mz, color: fitted ? P().COLORS.grey : color, dash: listed ? null : fitted ? [2, 3] : [5, 4],
                            width: 1.25, from: 0, to: 0.12, labelAt: 0.02, label: "z=" + Math.abs(x.z) });
          });
          spLegend.push({ label: (s.mass != null ? Number(s.mass).toFixed(1) + " Da" : "#" + s.id) + "（RT " + fmt(s.rt_apex, 2) + "）",
                          color: color, kind: "line" });
        });
        if (spLegend.length) {
          spLegend.push({ label: "顶部短线=各电荷态 m/z，虚线=未确认", color: P().COLORS.ink2, dash: [5, 4], kind: "line" });
          if (here.length > 4) spLegend.push({ label: "另有 " + (here.length - 4) + " 个物种在此时间段，未标出（按面积取前 4 个）", kind: "text" });
        }
      }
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
    if (st.plots.spectrum) {
      if (st.pick && st.pick.polarity === st.polarity) {
        spSticks.push({ x: st.pick.mz, color: P().COLORS.mark, dash: [2, 2], width: 1, from: 0, to: 1 });
      }
      st.plots.spectrum.setOverlays({ sticks: spSticks, legendExtra: spLegend });
    }
  }
  function refreshOverlays() { applyOverlays(); }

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
    var mine = function (pl) { return Object.keys(st.plots).some(function (k) { return st.plots[k] === pl; }); };
    var plot = (hv && mine(hv.plot) ? hv.plot : null) || st.plots.chrom;
    if (!plot) return;
    var x = hv && hv.plot === plot ? hv.x : null;
    if (x == null) { var r = plot.getXRange(); x = r ? (r[0] + r[1]) / 2 : 0; }
    plot.promptNote(x, plot.spec.id === "spectrum" && hv && hv.plot === plot ? hv.y : null);
  }

  function init(root) {
    var el = root || document.getElementById("viewer-root");
    if (!el) return false;
    if (st.root !== el) {
      st.root = el;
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
      if (!st.root) init(); else load().then(function (ok) { if (ok) renderChroms(true); });
    });
    bus.on("viewer:goto", function (p) { if (!st.root) init(); goto(p); });
    bus.on("tab:show", function (p) { if (p && p.name === "viewer") { init(); applyHeights(); } });
    var resizeTimer = null;
    window.addEventListener("resize", function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(applyHeights, 150);
    });
    bus.on("note:changed", function () { refreshNotes(); });
    bus.on("review:changed", function () { refreshNotes(); });
    bus.on("note:new", onNoteNew);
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
  };

  wire();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { wire(); init(); });
  else setTimeout(function () { wire(); init(); }, 0);
})();

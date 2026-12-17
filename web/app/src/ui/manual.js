/*
 * lcmsdeconv web: 手工计算 on a spectrum (classic script; registers LCMS.ui.manual).
 *
 * A panel under a spectrum plot (the free viewer's live spectrum, host "viewer"; the review's
 * species spectrum, host "review") where the analyst
 *   - picks peaks: 选峰 on the plot's toolbar (or in the panel) puts the plot in pick mode: a click
 *     on a peak picks it or drops it; a drag draws a box and adds the peaks whose apex is inside it
 *     (the box's lower and upper edges bound their heights), drops them (框选「去掉」, or Alt held)
 *     or turns each one over (「反选」); Ctrl (⌘) + drag still zooms;
 *   - reads their charge and neutral mass (LCMSManual): 同位素分辨 (one isotope envelope: the
 *     charge from the spacing, the monoisotopic mass of the peak marked 单同位素, the mass of the
 *     intensity-weighted mean and of the highest peak) or 不分辨 (one species at several charges:
 *     the charges that put every peak on one mass, with the spread);
 *   - works out the m/z of a neutral mass at the charges given (质量核对), marks them on the plot,
 *     jumps there, and marks each 找到 or 未找到 (the nearest peak and its error are shown);
 *   - keeps each calculation, with a note, as a record of the review (LCMS.store.addManual: saved
 *     with the review file; 手工计算记录 lists, edits, shows again and exports them).
 * Picks belong to the spectrum they were made on and go when the host shows another; the m/z
 * marks of 质量核对 stay. The charge carrier is the run's (the species' for the review), H
 * otherwise; it can be changed in the panel.
 *
 *   LCMS.ui.manual.mount(container, host) -> api of that host
 *     host: {id, plot(), polarity(), carrier(), spectrum() -> {from, kind, rt?, rt0?, rt1?,
 *            species_id?, species?, key}, refreshTools()}
 *   LCMS.ui.manual.tool(hostId) -> the toolbar entry 选峰 for the host's spectrum plot
 *   LCMS.ui.manual.click(hostId, x, y, plot) -> true when the click was taken (pick mode)
 *   LCMS.ui.manual.box(hostId, x0, x1, event, plot, box) -> true when the drag was taken
 *   LCMS.ui.manual.plotReady(hostId, plot)   after the host made its spectrum plot again
 *   LCMS.ui.manual.picking(hostId) -> bool
 *
 * Listens to: manual:changed, review:changed (records list), run:opened (picks dropped).
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};
  var M = window.LCMSManual;
  var hosts = {};
  var KEY = "lcmsdeconv.web.manual";
  var MAX_ROWS = 60;

  function store() { return LCMS.store || null; }
  function bus() { return LCMS.bus || null; }
  function h(tag, attrs) {
    var e = document.createElement(tag);
    if (typeof attrs === "string") e.className = attrs;
    else if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k === "dataset") Object.keys(v).forEach(function (d) { e.dataset[d] = v[d]; });
      else e.setAttribute(k, v === true ? "" : v);
    });
    for (var i = 2; i < arguments.length; i++) {
      var c = arguments[i];
      if (c == null || c === false) continue;
      (Array.isArray(c) ? c : [c]).forEach(function (x) {
        if (x == null || x === false) return;
        e.appendChild(typeof x === "string" ? document.createTextNode(x) : x);
      });
    }
    return e;
  }
  function btn(text, attrs, onClick) {
    var b = h("button", Object.assign({ type: "button" }, attrs || {}), text);
    if (onClick) b.addEventListener("click", function (ev) { onClick(ev, b); });
    return b;
  }
  function fmt(v, d) { return v == null || !isFinite(v) ? "—" : Number(v).toFixed(d); }
  function fmtY(v) {
    if (v == null || !isFinite(v)) return "—";
    var a = Math.abs(v);
    return a >= 1e5 || (a > 0 && a < 0.01) ? Number(v).toExponential(2) : Number(v).toFixed(a >= 100 ? 0 : 2);
  }
  function helpBtn(id, label, opts) {
    var H = LCMS.help;
    if (!H || typeof H.trigger !== "function") return null;
    var o = opts || {};
    return H.trigger(id, { label: label, target: o.target || null, small: !!o.small });
  }
  function pol(v) { return v < 0 ? -1 : 1; }
  function nowText(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return (d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }
  function prefs() {
    try { return JSON.parse(window.localStorage.getItem(KEY) || "{}") || {}; } catch (e) { return {}; }
  }
  function savePrefs(patch) {
    try { window.localStorage.setItem(KEY, JSON.stringify(Object.assign(prefs(), patch))); } catch (e) { /* storage off */ }
  }
  function stopKeys(input) {
    // typing in the panel never reaches the page's shortcuts (P, N, T, ...)
    input.addEventListener("keydown", function (e) { e.stopPropagation(); });
    return input;
  }

  // ---------------------------------------------------------------- state of a host
  function hostState(id) {
    if (!hosts[id]) {
      var pf = prefs();
      hosts[id] = {
        id: id, host: null, root: null, els: {}, picking: false,
        boxMode: "add", mode: pf.mode === "series" ? "series" : "isotope", carrier: null,
        peaks: [], monoIndex: 0, specKey: null, result: null,
        check: { mass: "", charges: "", rows: [], shown: true },
        recNote: "",
      };
    }
    return hosts[id];
  }
  function plotOf(s) {
    var p = s.host && s.host.plot ? s.host.plot() : null;
    return p && !p.destroyed ? p : null;
  }
  function polarityOf(s) { return pol(s.host && s.host.polarity ? s.host.polarity() : 1); }
  function carrierOf(s) {
    var ids = M.carriersFor(polarityOf(s)).map(function (c) { return c.id; });
    if (s.carrier && ids.indexOf(s.carrier) >= 0) return s.carrier;
    var c = s.host && s.host.carrier ? s.host.carrier() : null;
    return c && ids.indexOf(c) >= 0 ? c : "H";
  }
  function shiftOf(s) { return M.carrierShift(carrierOf(s), polarityOf(s)); }
  function spectrumOf(s) {
    var r = s.host && s.host.spectrum ? s.host.spectrum() : null;
    return r || null;
  }
  // the points of the plot's spectrum (the fetched points where they are shown)
  function data(plot) {
    if (!plot) return null;
    var v = plot.visibleSeries ? plot.visibleSeries() : [];
    var s = v.length ? v[0].s : null;
    if (s && s.x && s.y && s.x.length) return { xs: s.x, ys: s.y };
    var t = plot.table || [];
    return t[0] && t[0].length ? { xs: t[0], ys: t[1] } : null;
  }
  // m/z units of a few pixels on the plot at x
  function pxWidth(plot, x, px) {
    var u = plot && plot.u;
    if (!u) return 0.05;
    var p = u.valToPos(x, "x");
    return Math.abs(u.posToVal(p + px, "x") - x) || 0.05;
  }

  // ---------------------------------------------------------------- marks on the plot
  function overlays(s) {
    var picks = s.peaks.map(function (p, i) {
      var label = String(i + 1);
      if (s.result && s.mode === "series" && s.result.charges) label += " z" + s.result.charges[i];
      if (s.result && s.mode === "isotope" && i === s.monoIndex) label += " 单";
      return { x: p.mz, y: p.y, label: label };
    });
    var C = LCMS.ui.plots && LCMS.ui.plots.COLORS;
    var targets = s.check.shown ? s.check.rows.map(function (r) {
      var mark = r.status === "found" ? "✓ " : r.status === "not_found" ? "✗ " : "";
      return { x: r.mz, label: mark + "z=" + r.z + " " + fmt(r.mz, 3),
               color: C ? (r.status === "found" ? C.ok : r.status === "not_found" ? C.bad : C.target) : null };
    }) : [];
    return { picks: picks, targets: targets };
  }
  function applyMarks(s) {
    var p = plotOf(s);
    if (p && p.setOverlays) p.setOverlays(overlays(s));
  }

  // ---------------------------------------------------------------- picking
  function setPicking(s, on) {
    s.picking = !!on;
    var p = plotOf(s);
    if (p && p.setRangeMode) p.setRangeMode(s.picking);
    if (s.host && s.host.refreshTools) s.host.refreshTools();
    renderPickRow(s);
  }
  function sameSpectrum(s) {
    var r = spectrumOf(s);
    var key = r ? r.key : null;
    if (s.specKey !== null && key !== s.specKey && s.peaks.length) {
      s.peaks = [];
      s.result = null;
      s.monoIndex = 0;
      s.dropNote = "谱图已更换，先前选的峰已清空。";
    }
    s.specKey = key;
  }
  function addPeaks(s, list, how) {
    sameSpectrum(s);
    var tol = function (a, b) { return Math.abs(a.mz - b.mz) <= Math.max(1e-4, a.mz * 2e-6); };
    list.forEach(function (p) {
      var i = s.peaks.findIndex(function (q) { return tol(p, q); });
      if (how === "add") { if (i < 0) s.peaks.push({ mz: p.mz, y: p.y }); }
      else if (how === "remove") { if (i >= 0) s.peaks.splice(i, 1); }
      else if (i >= 0) s.peaks.splice(i, 1);
      else s.peaks.push({ mz: p.mz, y: p.y });
    });
    s.peaks.sort(function (a, b) { return a.mz - b.mz; });
    if (s.monoIndex >= s.peaks.length) s.monoIndex = 0;
    s.dropNote = "";
    compute(s);
  }
  function click(id, x, y, plot) {
    var s = hosts[id];
    if (!s || !s.picking) return false;
    var d = data(plot);
    if (!d) return true;
    var p = M.peakAt(d.xs, d.ys, x, pxWidth(plot, x, 6));
    if (p) addPeaks(s, [p], "toggle");
    return true;
  }
  function box(id, x0, x1, ev, plot, b) {
    var s = hosts[id];
    if (!s || !s.picking) return false;
    var d = data(plot);
    if (!d) return true;
    var list = M.peaksIn(d.xs, d.ys, x0, x1, b ? b.y0 : null, b ? b.y1 : null);
    var how = ev && ev.altKey ? "remove" : s.boxMode === "remove" ? "remove" : s.boxMode === "invert" ? "toggle" : "add";
    if (how === "add" && s.peaks.length + list.length > MAX_ROWS) {
      list = list.slice().sort(function (a, b2) { return b2.y - a.y; }).slice(0, Math.max(0, MAX_ROWS - s.peaks.length));
      s.capNote = "框内的峰太多，只取了最高的 " + list.length + " 个（最多 " + MAX_ROWS + " 个）。";
    } else s.capNote = "";
    addPeaks(s, list, how);
    return true;
  }

  // ---------------------------------------------------------------- calculation
  function compute(s) {
    var shift = shiftOf(s);
    if (s.peaks.length < 2) s.result = null;
    else if (s.mode === "isotope") s.result = M.isotopeCharge(s.peaks, { shift: shift, monoIndex: s.monoIndex });
    else s.result = M.chargeSeries(s.peaks, { shift: shift });
    renderPeaks(s);
    applyMarks(s);
  }
  function resultText(s) {
    var r = s.result;
    if (s.peaks.length < 2) return s.peaks.length ? "再选至少一个峰。" : "";
    if (!r) {
      return s.mode === "isotope"
        ? "这些峰不在同一个同位素峰组上（间距不是 1.00235 / z 的整数倍）。可改用「不分辨」，或去掉不属于该峰组的峰。"
        : "找不到让这些峰落在同一个中性质量上的电荷。请检查是否混入了其它物种的峰。";
    }
    var cz = carrierOf(s) === "H" ? "" : "（电荷载体 " + carrierOf(s) + "）";
    if (s.mode === "isotope") {
      return "z = " + r.z + cz + "；单同位素中性质量（第 " + (r.mono_index + 1) + " 个峰）" + fmt(r.mass_mono, 4) + " Da；" +
        "所选峰强度加权平均 " + fmt(r.mass_mean, 4) + " Da（选全整个峰组时即平均质量）；最高峰 " + fmt(r.mass_top, 4) + " Da；" +
        "峰位偏差 " + fmt(r.rms * 1000, 1) + " mDa（RMS）" +
        (r.alternatives.length ? "。也符合 z = " + r.alternatives.map(function (a) { return a.z; }).join("、") + "（跳过了同位素峰时）" : "") + "。";
    }
    return "中性质量 " + fmt(r.mass, 3) + " ± " + fmt(r.sd, 3) + " Da（" + fmt(r.ppm, 1) + " ppm）" + cz + "；电荷 " +
      s.peaks.map(function (p, i) { return r.charges[i]; }).join("、") +
      (r.gaps ? "，中间缺 " + r.gaps + " 个电荷态" : "") +
      (r.alternatives.length ? "。其它可能：" + r.alternatives.slice(0, 2).map(function (a) {
        return fmt(a.mass, 2) + " Da（" + fmt(a.ppm, 0) + " ppm" + (a.gaps ? "，缺 " + a.gaps + " 个" : "") + "）";
      }).join("；") : "") + (r.within ? "" : "。各峰算出的质量相差较大，请核对。") + "。";
  }

  // ---------------------------------------------------------------- the panel
  function mount(container, host) {
    var s = hostState(host.id);
    s.host = host;
    container.innerHTML = "";
    var open = prefs()["open_" + host.id];
    var det = h("details", { class: "manual help-target", id: "manual-" + host.id, open: open === false ? null : (open ? true : null) });
    det.addEventListener("toggle", function () { var o = {}; o["open_" + host.id] = det.open; savePrefs(o); });
    s.els.count = h("span", "manual-count");
    det.appendChild(h("summary", null, "手工计算", h("span", "manual-sub", "（选峰算电荷与中性质量 · 质量核对 · 记录）"), s.els.count));
    var body = h("div", "manual-body");
    det.appendChild(body);
    s.root = det;
    container.appendChild(det);

    // -- pick
    var pickSec = h("section", { class: "manual-sec help-target", dataset: { tour: "manual-pick" } });
    s.els.pickRow = h("div", "manual-row");
    pickSec.appendChild(h("h4", null, "选峰计算 ", helpBtn("manual:pick", "选峰计算")));
    pickSec.appendChild(s.els.pickRow);
    s.els.peaks = h("div", "manual-peaks");
    pickSec.appendChild(s.els.peaks);
    s.els.result = h("p", { class: "manual-result", role: "status", id: "manual-result-" + host.id });
    pickSec.appendChild(s.els.result);
    var note = stopKeys(h("input", { type: "text", class: "manual-note", id: "manual-note-" + host.id, placeholder: "备注（随记录保存）" }));
    note.addEventListener("input", function () { s.recNote = note.value; });
    s.els.recNote = note;
    s.els.recBtn = btn("记录此计算", { id: "manual-record-" + host.id, class: "primary" }, function () { recordCharge(s); });
    pickSec.appendChild(h("div", "manual-row", note, s.els.recBtn));
    body.appendChild(pickSec);

    // -- check
    var chkSec = h("section", { class: "manual-sec help-target", dataset: { tour: "manual-check" } });
    chkSec.appendChild(h("h4", null, "质量核对 ", helpBtn("manual:check", "质量核对")));
    var mass = stopKeys(h("input", { type: "number", step: "any", min: "0", id: "manual-mass-" + host.id, placeholder: "例如 14305.14", class: "manual-mass" }));
    var zs = stopKeys(h("input", { type: "text", id: "manual-z-" + host.id, placeholder: "如 5 或 3-8", class: "manual-z" }));
    mass.value = s.check.mass;
    zs.value = s.check.charges;
    var go = btn("计算 m/z", { id: "manual-check-go-" + host.id, class: "primary" }, function () { runCheck(s); });
    [mass, zs].forEach(function (i) { i.addEventListener("keydown", function (e) { if (e.key === "Enter") runCheck(s); }); });
    var show = h("input", { type: "checkbox", id: "manual-check-show-" + host.id });
    show.checked = s.check.shown;
    show.addEventListener("change", function () { s.check.shown = show.checked; applyMarks(s); });
    var clr = btn("清除", { id: "manual-check-clear-" + host.id }, function () { s.check.rows = []; renderCheck(s); applyMarks(s); });
    s.els.mass = mass;
    s.els.zs = zs;
    chkSec.appendChild(h("div", "manual-row",
      h("label", null, "中性质量 ", mass, " Da"), h("label", null, "电荷 ", zs), go,
      h("label", "manual-inline", show, "在图上标出"), clr));
    s.els.checkMsg = h("p", { class: "manual-msg", role: "status" });
    chkSec.appendChild(s.els.checkMsg);
    s.els.check = h("div", "manual-check");
    chkSec.appendChild(s.els.check);
    body.appendChild(chkSec);

    // -- records
    var recSec = h("section", { class: "manual-sec help-target", dataset: { tour: "manual-records" } });
    s.els.csv = btn("导出 CSV", { id: "manual-csv-" + host.id }, function () { exportCsv(); });
    recSec.appendChild(h("h4", null, "手工计算记录 ", helpBtn("manual:records", "手工计算记录"), s.els.csv));
    s.els.records = h("div", "manual-records");
    recSec.appendChild(s.els.records);
    body.appendChild(recSec);

    renderPickRow(s);
    renderPeaks(s);
    renderCheck(s);
    renderRecords(s);
    return api(host.id);
  }
  function renderPickRow(s) {
    var row = s.els.pickRow;
    if (!row) return;
    row.innerHTML = "";
    var tog = btn(s.picking ? "选峰模式：开" : "选峰模式：关", { id: "manual-picking-" + s.id, "aria-pressed": s.picking ? "true" : "false",
      class: s.picking ? "on" : "", title: "开：在质谱上单击峰 = 选中或取消，拖动框 = 框选；Ctrl（⌘）+ 拖动仍为缩放（快捷键 M）" },
      function () { setPicking(s, !s.picking); });
    var seg = h("div", { class: "seg", role: "group", "aria-label": "框选方式" });
    [["add", "加入"], ["remove", "去掉"], ["invert", "反选"]].forEach(function (m) {
      seg.appendChild(btn(m[1], { class: s.boxMode === m[0] ? "on" : "", "aria-pressed": s.boxMode === m[0] ? "true" : "false",
        dataset: { box: m[0] }, title: { add: "框内的峰加入所选", remove: "框内已选的峰去掉（也可按住 Alt 拖动）", invert: "框内的峰逐个反选：已选的去掉，未选的加入" }[m[0]] },
        function () { s.boxMode = m[0]; renderPickRow(s); }));
    });
    var modeSeg = h("div", { class: "seg", role: "group", "aria-label": "计算方式" });
    [["isotope", "同位素分辨"], ["series", "不分辨（电荷系列）"]].forEach(function (m) {
      modeSeg.appendChild(btn(m[1], { class: s.mode === m[0] ? "on" : "", "aria-pressed": s.mode === m[0] ? "true" : "false", dataset: { mode: m[0] },
        title: m[0] === "isotope" ? "所选峰是一个离子的同位素峰：由峰间距读电荷，求单同位素和平均中性质量" : "所选峰是同一物种的不同电荷态：求让各峰落在同一中性质量上的电荷" },
        function () { s.mode = m[0]; savePrefs({ mode: m[0] }); renderPickRow(s); compute(s); }));
    });
    var sel = h("select", { id: "manual-carrier-" + s.id, "aria-label": "电荷载体" });
    M.carriersFor(polarityOf(s)).forEach(function (c) {
      var o = h("option", { value: c.id }, c.zh);
      sel.appendChild(o);
    });
    sel.value = carrierOf(s);
    sel.addEventListener("change", function () { s.carrier = sel.value; compute(s); recheck(s); });
    var clear = btn("清空所选", { id: "manual-clear-" + s.id }, function () { s.peaks = []; s.result = null; s.monoIndex = 0; compute(s); });
    row.appendChild(tog);
    row.appendChild(h("span", "manual-l", "框选"));
    row.appendChild(seg);
    row.appendChild(modeSeg);
    row.appendChild(h("label", null, "电荷载体 ", sel));
    row.appendChild(clear);
    s.els.carrier = sel;
  }
  function renderPeaks(s) {
    var el = s.els.peaks;
    if (!el) return;
    el.innerHTML = "";
    if (s.els.count) {
      var n = (store() && store().manual ? store().manual().length : 0);
      s.els.count.textContent = n ? " · " + n + " 条记录" : "";
    }
    var hint = [];
    if (!s.peaks.length) {
      hint.push(s.picking ? "单击质谱上的峰选中它，或拖动画框选中框内的峰。" : "打开「选峰模式」（或质谱工具栏的「选峰」）后在质谱上选峰。");
    }
    if (s.dropNote) hint.push(s.dropNote);
    if (s.capNote) hint.push(s.capNote);
    if (hint.length) el.appendChild(h("p", "manual-msg", hint.join(" ")));
    if (s.peaks.length) {
      var r = s.result;
      var head = ["#", "m/z", "强度"];
      if (s.mode === "isotope") head.push("单同位素峰");
      else head.push("z", "中性质量 (Da)", "偏差 (ppm)");
      head.push("");
      var tbl = h("table", { class: "manual-table", id: "manual-peaks-" + s.id },
        h("thead", null, h("tr", null, head.map(function (t) { return h("th", null, t); }))));
      var tb = h("tbody");
      s.peaks.forEach(function (p, i) {
        var cells = [h("td", null, String(i + 1)), h("td", "num", fmt(p.mz, 4)), h("td", "num", fmtY(p.y))];
        if (s.mode === "isotope") {
          var rb = h("input", { type: "radio", name: "manual-mono-" + s.id, "aria-label": "第 " + (i + 1) + " 个峰为单同位素峰" });
          rb.checked = i === s.monoIndex;
          rb.addEventListener("change", function () { s.monoIndex = i; compute(s); });
          cells.push(h("td", null, rb));
        } else {
          cells.push(h("td", "num", r ? String(r.charges[i]) : "—"), h("td", "num", r ? fmt(r.masses[i], 3) : "—"),
                     h("td", "num", r ? fmt(r.residual_ppm[i], 1) : "—"));
        }
        cells.push(h("td", null, btn("×", { class: "small", title: "去掉此峰", "aria-label": "去掉第 " + (i + 1) + " 个峰" }, function () {
          s.peaks.splice(i, 1);
          if (s.monoIndex >= s.peaks.length) s.monoIndex = 0;
          compute(s);
        })));
        tb.appendChild(h("tr", null, cells));
      });
      tbl.appendChild(tb);
      el.appendChild(tbl);
    }
    if (s.els.result) s.els.result.textContent = resultText(s);
    if (s.els.recBtn) s.els.recBtn.disabled = !s.result;
  }

  // ---------------------------------------------------------------- 质量核对
  function runCheck(s) {
    var mass = parseFloat(s.els.mass.value);
    var zs = M.parseCharges(s.els.zs.value);
    s.check.mass = s.els.mass.value;
    s.check.charges = s.els.zs.value;
    if (!(mass > 0)) { s.els.checkMsg.textContent = "请输入中性质量（Da）。"; return; }
    if (!zs) { s.els.checkMsg.textContent = "电荷请写整数，如 5、3-8 或 3,5,7（1–200）。"; return; }
    if (zs.length > MAX_ROWS) { s.els.checkMsg.textContent = "电荷最多 " + MAX_ROWS + " 个。"; return; }
    s.els.checkMsg.textContent = "";
    var shift = shiftOf(s);
    var old = s.check.rows;
    s.check.rows = zs.map(function (z) {
      var mz = M.mzFor(mass, z, shift);
      var prev = old.find(function (r) { return r.z === z && Math.abs(r.mass - mass) < 1e-9; });
      return { mass: mass, z: z, mz: mz, status: prev ? prev.status : null, note: prev ? prev.note : "", record: prev ? prev.record : null, nearest: null };
    }).filter(function (r) { return r.mz > 0; });
    s.check.shown = true;
    recheck(s);
    var p = plotOf(s);
    if (p && s.check.rows.length) {
      var lo = Math.min.apply(null, s.check.rows.map(function (r) { return r.mz; }));
      var hi = Math.max.apply(null, s.check.rows.map(function (r) { return r.mz; }));
      var fr = p.getXRange ? p.getXRange() : null;
      if (fr && (lo < fr[0] || hi > fr[1])) {
        var pad = Math.max(2, (hi - lo) * 0.05);
        p.setXRange(lo - pad, hi + pad);
      }
    }
  }
  // the m/z again (carrier changed) and the nearest peaks of the spectrum shown
  function recheck(s) {
    var shift = shiftOf(s), p = plotOf(s), d = data(p);
    s.check.rows.forEach(function (r) {
      r.mz = M.mzFor(r.mass, r.z, shift);
      r.nearest = d ? M.nearestPeak(d.xs, d.ys, r.mz, Math.max(r.mz * 50e-6, 0.6 / r.z * 0.5)) : null;
    });
    renderCheck(s);
    applyMarks(s);
  }
  function jumpTo(s, mz, z) {
    var p = plotOf(s);
    if (!p) return;
    var half = Math.max(3 / Math.max(1, z), mz * 200e-6);
    p.setXRange(mz - half, mz + half);
  }
  function setStatus(s, row, status) {
    row.status = row.status === status ? null : status;
    saveCheck(s, row);
  }
  function checkRecord(s, row) {
    return { kind: "check", spectrum: specRecord(s), carrier: carrierOf(s), mass: row.mass, z: row.z, mz: row.mz,
             nearest: row.nearest ? { mz: row.nearest.mz, ppm: row.nearest.ppm, rel: row.nearest.rel } : null,
             status: row.status, note: row.note || "" };
  }
  function saveCheck(s, row) {
    var S = store();
    if (!S || !S.addManual) return;
    var rec = checkRecord(s, row);
    if (row.record && S.updateManual(row.record, rec)) { /* updated */ }
    else row.record = S.addManual(rec).id;
    renderCheck(s);
    applyMarks(s);
  }
  function renderCheck(s) {
    var el = s.els.check;
    if (!el) return;
    el.innerHTML = "";
    if (!s.check.rows.length) return;
    var tbl = h("table", { class: "manual-table", id: "manual-check-" + s.id },
      h("thead", null, h("tr", null, ["z", "m/z", "最近峰", "", "结论", "备注", ""].map(function (t) { return h("th", null, t); }))));
    var tb = h("tbody");
    s.check.rows.forEach(function (r) {
      var near = r.nearest ? fmt(r.nearest.mz, 4) + "（" + (r.nearest.ppm >= 0 ? "+" : "") + fmt(r.nearest.ppm, 1) + " ppm，" +
        fmt(100 * (r.nearest.rel || 0), 1) + " %）" : "附近无峰";
      var seg = h("div", { class: "seg", role: "group", "aria-label": "z=" + r.z + " 结论" });
      [["found", "找到"], ["not_found", "未找到"]].forEach(function (x) {
        seg.appendChild(btn(x[1], { class: "v-" + (x[0] === "found" ? "confirmed" : "rejected") + (r.status === x[0] ? " on" : ""),
          "aria-pressed": r.status === x[0] ? "true" : "false", dataset: { status: x[0], z: String(r.z) } }, function () { setStatus(s, r, x[0]); }));
      });
      var note = stopKeys(h("input", { type: "text", class: "manual-note", value: r.note || "", "aria-label": "z=" + r.z + " 备注", placeholder: "备注" }));
      note.addEventListener("change", function () { r.note = note.value; if (r.record || r.note) saveCheck(s, r); });
      tb.appendChild(h("tr", { dataset: { z: String(r.z) } },
        h("td", null, String(r.z)), h("td", "num", fmt(r.mz, 4)), h("td", "num", near),
        h("td", null, btn("跳到", { class: "small", title: "把质谱缩放到该 m/z 附近" }, function () { jumpTo(s, r.mz, r.z); })),
        h("td", null, seg), h("td", null, note),
        h("td", "manual-l", r.record ? "已记录" : btn("记录", { class: "small", title: "记为一条手工计算记录（结论可稍后再填）" }, function () { saveCheck(s, r); }))));
    });
    tbl.appendChild(tb);
    el.appendChild(tbl);
  }

  // ---------------------------------------------------------------- records
  function specRecord(s) {
    var r = spectrumOf(s) || {};
    var o = { from: s.id === "review" ? "review" : "viewer", kind: r.kind || "scan", polarity: polarityOf(s) };
    ["rt", "rt0", "rt1", "species_id", "species"].forEach(function (k) { if (r[k] != null) o[k] = r[k]; });
    return o;
  }
  function recordCharge(s) {
    var S = store(), r = s.result;
    if (!S || !S.addManual || !r) return;
    var rec = { kind: "charge", mode: s.mode, spectrum: specRecord(s), carrier: carrierOf(s),
                peaks: s.peaks.map(function (p) { return { mz: p.mz, y: p.y }; }), note: s.els.recNote.value || "" };
    if (s.mode === "isotope") {
      Object.assign(rec, { z: r.z, mono_index: r.mono_index, mass_mono: r.mass_mono, mass_mean: r.mass_mean, mass_top: r.mass_top, mass: r.mass_mono });
    } else {
      Object.assign(rec, { charges: r.charges.slice(), mass: r.mass, sd: r.sd, ppm: r.ppm });
    }
    S.addManual(rec);
    s.els.recNote.value = "";
    s.recNote = "";
    if (LCMS.ui.toast) LCMS.ui.toast("已记录手工计算（共 " + S.manual().length + " 条）", "ok");
  }
  function whereText(sp) {
    if (!sp) return "";
    var p = sp.polarity < 0 ? "负" : "正";
    if (sp.kind === "species") {
      var a = sp.species || {};
      return "物种 " + (a.mass != null ? fmt(a.mass, 1) + " Da" : "#" + sp.species_id) + (sp.rt0 != null ? "，RT " + fmt(sp.rt0, 2) + "–" + fmt(sp.rt1, 2) : "") + "（" + p + "）";
    }
    if (sp.kind === "range") return "RT " + fmt(sp.rt0, 2) + "–" + fmt(sp.rt1, 2) + " min 平均（" + p + "）";
    return "RT " + fmt(sp.rt, 3) + " min 扫描（" + p + "）";
  }
  function summaryText(m) {
    var cz = m.carrier && m.carrier !== "H" ? "，载体 " + m.carrier : "";
    if (m.kind === "check") {
      return "质量 " + fmt(m.mass, 3) + " Da，z=" + m.z + " → m/z " + fmt(m.mz, 4) + cz +
        (m.nearest ? "；最近峰 " + fmt(m.nearest.mz, 4) + "（" + fmt(m.nearest.ppm, 1) + " ppm）" : "；附近无峰");
    }
    var mz = m.peaks.map(function (p) { return fmt(p.mz, 3); }).join("、");
    if (m.mode === "isotope") {
      return "同位素分辨，" + m.peaks.length + " 个峰（" + mz + "）：z=" + m.z + "，单同位素 " + fmt(m.mass_mono, 4) + " Da，加权平均 " + fmt(m.mass_mean, 4) + " Da" + cz;
    }
    return "电荷系列，" + m.peaks.length + " 个峰（" + mz + "）：z " + (m.charges || []).join("、") + "，" + fmt(m.mass, 3) + " ± " + fmt(m.sd, 3) + " Da" + cz;
  }
  function statusText(m) {
    if (m.kind !== "check") return "";
    return m.status === "found" ? "找到" : m.status === "not_found" ? "未找到" : "未判断";
  }
  function renderRecords(s) {
    var el = s.els.records;
    if (!el) return;
    var S = store();
    var list = S && S.manual ? S.manual() : [];
    el.innerHTML = "";
    if (s.els.count) s.els.count.textContent = list.length ? " · " + list.length + " 条记录" : "";
    if (s.els.csv) s.els.csv.disabled = !list.length;
    if (!list.length) { el.appendChild(h("p", "manual-msg", "还没有记录。选峰计算或质量核对后点「记录」，记录随审阅文件保存。")); return; }
    var tbl = h("table", { class: "manual-table manual-rec", id: "manual-records-" + s.id },
      h("thead", null, h("tr", null, ["时间", "谱图", "内容", "结论", "备注", ""].map(function (t) { return h("th", null, t); }))));
    var tb = h("tbody");
    list.slice().reverse().forEach(function (m) {
      var note = stopKeys(h("textarea", { rows: 1, class: "manual-note", "aria-label": "记录 " + m.id + " 的备注", placeholder: "备注" }));
      note.value = m.note || "";
      note.addEventListener("change", function () { S.updateManual(m.id, { note: note.value }); });
      var st = h("td", null, statusText(m));
      if (m.kind === "check") {
        var seg = h("div", { class: "seg", role: "group", "aria-label": "记录 " + m.id + " 结论" });
        [["found", "找到"], ["not_found", "未找到"]].forEach(function (x) {
          seg.appendChild(btn(x[1], { class: "small v-" + (x[0] === "found" ? "confirmed" : "rejected") + (m.status === x[0] ? " on" : ""),
            "aria-pressed": m.status === x[0] ? "true" : "false" }, function () {
            S.updateManual(m.id, { status: m.status === x[0] ? null : x[0] });
            syncRows(m.id, m.status === x[0] ? null : x[0]);
          }));
        });
        st = h("td", null, seg);
      }
      tb.appendChild(h("tr", { dataset: { id: m.id } },
        h("td", "manual-l", nowText(m.created_at)), h("td", null, whereText(m.spectrum)), h("td", null, summaryText(m)), st,
        h("td", null, note),
        h("td", "manual-acts", h("div", "manual-acts-in",
          btn("显示", { class: "small", title: "在本页质谱上标出并缩放到该处" }, function () { showRecord(s, m); }),
          btn("删除", { class: "small danger", title: "删除这条记录" }, function () {
            if (window.confirm && !window.confirm("删除这条手工计算记录？")) return;
            S.removeManual(m.id);
            Object.keys(hosts).forEach(function (k) { hosts[k].check.rows.forEach(function (r) { if (r.record === m.id) r.record = null; }); renderCheck(hosts[k]); });
          })))));
    });
    tbl.appendChild(tb);
    el.appendChild(tbl);
  }
  function syncRows(id, status) {
    Object.keys(hosts).forEach(function (k) {
      var s = hosts[k];
      s.check.rows.forEach(function (r) { if (r.record === id) r.status = status; });
      renderCheck(s);
      applyMarks(s);
    });
  }
  function showRecord(s, m) {
    var p = plotOf(s);
    if (m.kind === "check") {
      s.els.mass.value = String(m.mass);
      s.els.zs.value = String(m.z);
      s.check.mass = s.els.mass.value;
      s.check.charges = s.els.zs.value;
      s.check.rows = [{ mass: m.mass, z: m.z, mz: m.mz, status: m.status, note: m.note, record: m.id, nearest: null }];
      s.check.shown = true;
      recheck(s);
      jumpTo(s, m.mz, m.z);
      return;
    }
    // the peaks again, on this spectrum (they may not be its peaks: the record says where they were picked)
    sameSpectrum(s);
    s.peaks = m.peaks.map(function (q) { return { mz: q.mz, y: q.y }; });
    s.mode = m.mode;
    s.monoIndex = m.mono_index || 0;
    if (m.carrier) s.carrier = m.carrier;
    s.dropNote = "已显示记录 " + m.id + " 的峰（" + whereText(m.spectrum) + "）。";
    renderPickRow(s);
    compute(s);
    if (p && s.peaks.length) {
      var lo = s.peaks[0].mz, hi = s.peaks[s.peaks.length - 1].mz, pad = Math.max(1, (hi - lo) * 0.15);
      p.setXRange(lo - pad, hi + pad);
    }
  }
  function csvCell(v) {
    var t = v == null ? "" : String(v);
    return /[",\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  }
  function exportCsv() {
    var S = store();
    var list = S && S.manual ? S.manual() : [];
    if (!list.length) return;
    var head = ["id", "created_at", "kind", "mode", "spectrum", "polarity", "carrier", "peaks_mz", "charges", "z", "mass", "mass_mono",
                "mass_mean", "sd_da", "ppm", "check_mz", "nearest_mz", "nearest_ppm", "status", "note"];
    var rows = list.map(function (m) {
      return [m.id, m.created_at, m.kind, m.mode || "", whereText(m.spectrum), m.spectrum.polarity, m.carrier,
              (m.peaks || []).map(function (p) { return p.mz.toFixed(5); }).join(" "), (m.charges || []).join(" "), m.z != null ? m.z : "",
              m.mass, m.mass_mono, m.mass_mean, m.sd, m.ppm, m.kind === "check" ? m.mz : "", m.nearest ? m.nearest.mz : "",
              m.nearest ? m.nearest.ppm : "", m.status || "", m.note || ""].map(csvCell).join(",");
    });
    var text = "\ufeff" + head.join(",") + "\n" + rows.join("\n") + "\n";
    var name = (S.reviewFilename ? S.reviewFilename().replace(/\.review\.json$/, "") : "run") + ".manual.csv";
    if (typeof LCMS.saveFile === "function") {
      Promise.resolve(LCMS.saveFile(text, name, "text/csv")).then(function (r) {
        if (r && (r.cancelled || r.saved === false)) return;
        if (LCMS.ui.toast) LCMS.ui.toast("已导出手工计算记录：" + ((r && (r.saved_as || r.filename)) || name), "ok");
      }, function (err) {
        if (err && (err.name === "AbortError" || err.code === "E_ABORT")) return;
        if (LCMS.ui.toast) LCMS.ui.toast("导出失败：" + ((err && err.message) || err), "error", 8000);
      });
      return;
    }
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  }

  // ---------------------------------------------------------------- api
  function api(id) {
    return {
      picking: function () { return !!(hosts[id] && hosts[id].picking); },
      setPicking: function (on) { if (hosts[id]) setPicking(hosts[id], on); },
      peaks: function () { return hosts[id] ? hosts[id].peaks.map(function (p) { return { mz: p.mz, y: p.y }; }) : []; },
      result: function () { return hosts[id] ? hosts[id].result : null; },
    };
  }
  function tool(id) {
    var s = hostState(id);
    return { id: "manual-pick", label: "选峰", pressed: s.picking, help: "manual:pick",
             title: "手工选峰（M）：单击峰选中或取消，拖动框选；在下方「手工计算」中算电荷和中性质量",
             onClick: function () {
               setPicking(s, !s.picking);
               if (s.picking && s.root && !s.root.open) s.root.open = true;
             } };
  }
  function plotReady(id, plot) {
    var s = hosts[id];
    if (!s) return;
    sameSpectrum(s);
    if (plot && plot.setRangeMode) plot.setRangeMode(s.picking);
    renderPickRow(s);
    renderPeaks(s);
    if (s.check.rows.length) recheck(s); else applyMarks(s);
  }
  LCMS.ui.manual = {
    mount: mount, tool: tool, click: click, box: box, plotReady: plotReady,
    picking: function (id) { return !!(hosts[id] && hosts[id].picking); },
    api: api, _hosts: hosts,
  };

  function onRecords() { Object.keys(hosts).forEach(function (k) { renderRecords(hosts[k]); }); }
  var B = bus();
  if (B) {
    B.on("manual:changed", onRecords);
    B.on("review:changed", function (p) { if (p && (p.loaded || p.species_id === undefined)) onRecords(); });
    B.on("run:opened", function () {
      Object.keys(hosts).forEach(function (k) {
        var s = hosts[k];
        s.peaks = []; s.result = null; s.monoIndex = 0; s.specKey = null; s.check.rows = [];
        if (s.root) { renderPeaks(s); renderCheck(s); }
      });
      onRecords();
    });
  }
  // M: pick mode on the spectrum shown (the free viewer's or the review's, whichever tab is open)
  document.addEventListener("keydown", function (e) {
    if (e.key !== "m" && e.key !== "M") return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.defaultPrevented || e.isComposing) return;
    var U = LCMS.ui.util;
    if (U && U.isTyping ? U.isTyping(e) : /^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || "")) return;
    var tab = LCMS.ui.shell && LCMS.ui.shell.current;
    var s = hosts[tab === "viewer" ? "viewer" : tab === "review" ? "review" : ""];
    if (!s || !s.root || !s.host || !plotOf(s)) return;
    setPicking(s, !s.picking);
    if (s.picking && !s.root.open) s.root.open = true;
    e.preventDefault();
  });
})();

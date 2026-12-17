/*
 * lcmsdeconv web: plots of the 审阅 workspace (classic script; registers LCMS.ui.review).
 *
 * Fills #review-plots for the selected species from bundle.species[id].view:
 *   UV (aligned by the UV→MS delay, switch 对齐/原始), TIC with the species' RT window shaded,
 *   EIC of each charge state with the deconvolved EIC, and the spectrum the software judged with the
 *   charge comb, the isotope positions and, when 样品信息 is set, the theoretical isotope envelope.
 * The RT plots share one cursor and one x zoom. Notes are read from and written to LCMS.store.
 * The spectrum holds every point of the average inside the charge states' zoom ranges (view.spectrum
 * `full`, up to the engine's cap) and fewer elsewhere; zoomed in elsewhere, its points are computed
 * again from the processed run in the View worker (LCMS.view.sumSpectrum, plot detail layer; while
 * that run is still on its way to the worker, the query waits for it). Without that run, or when it
 * does not match the result, a note after the subtitle (on screen only, not in exported images)
 * says so and the result's points stay.
 * 「加入对比」 on the spectrum (where the free viewer is on the page) adds the species' RT range as a
 * pinned spectrum of the free viewer (LCMS.ui.viewer.addPin: there the display average of all
 * scans in the range, every m/z), with a notice; the tab stays.
 *
 * Listens to: species:select, sample:changed, run:opened, process:done, review:changed, note:changed,
 * note:new.
 */
(function () {
  "use strict";
  var LCMS = (window.LCMS = window.LCMS || {});
  LCMS.ui = LCMS.ui || {};

  var PROTON = 1.00727646688;
  // the ions a method may name as the charge carrier (deconvolution.charge_carrier), their masses
  // and the polarity each applies to: m/z = M / z + the carrier's (signed) mass
  var CARRIER_MASS = { NH4: 18.03382555, Na: 22.9892207, K: 38.96315791, Li: 7.01545486,
                       Cl: 34.96940126, formate: 44.99820285, acetate: 59.01385292 };
  var CARRIER_POL = { NH4: 1, Na: 1, K: 1, Li: 1, Cl: -1, formate: -1, acetate: -1 };
  function carrierOf(sp) {
    var sign = pol(sp.polarity) < 0 ? -1 : 1, c = sp.charge_carrier;
    return c && CARRIER_POL[c] === sign ? CARRIER_MASS[c] : sign * PROTON;
  }
  var SYNC = "review-rt";
  var RT_PLOTS = { tic: 1, bpc: 1, uv: 1, eic: 1, deconv: 1 };

  var st = {
    root: null, speciesId: null, plots: {}, uvAligned: true, selectedZ: null,
    lastBundle: null, sampleFromEvent: undefined, target: null, targetKey: null, targetPromise: null,
    localNotes: [], ctx: null,
  };

  function P() { return LCMS.ui.plots; }
  function store() { return LCMS.store || null; }
  function h(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function fmt(v, d) { return v == null || !isFinite(v) ? "—" : Number(v).toFixed(d); }
  // the "?" of an option: nothing on pages without the help panel (test harness pages)
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== "function") return null;
    var o = opts || {};
    return H.trigger(id, { label: label, target: o.target || null, small: !!o.small });
  }
  function pol(v) {
    if (v === 1 || v === -1) return v;
    if (typeof v === "string") return /^(neg|-)/i.test(v) ? -1 : 1;
    return v < 0 ? -1 : 1;
  }
  function polZh(p) { return pol(p) < 0 ? "负离子" : "正离子"; }

  // ---------------------------------------------------------------- data access
  // The page's store holds the result of the open run (null after another run is opened); the
  // result handed over with process:done is used only where there is no store.
  function getBundle() {
    var s = store();
    if (s && typeof s.getBundle === "function") return s.getBundle() || null;
    if (s && "bundle" in s) return s.bundle || null;
    return st.lastBundle;
  }
  function getSpecies(id) {
    var b = getBundle();
    if (!b || id == null) return null;
    return (b.species || {})[String(id)] || null;
  }
  function getSampleSpec() {
    var s = store();
    if (s && s.sample !== undefined && s.sample !== null) return s.sample;
    if (s && s.review && s.review.sample) return s.review.sample;
    return st.sampleFromEvent || null;
  }
  function allNotes() {
    var s = store();
    var notes = null;
    if (s) {
      if (typeof s.notes === "function") notes = s.notes();
      else if (s.review && Array.isArray(s.review.notes)) notes = s.review.notes;
    }
    return (notes || []).concat(st.localNotes);
  }
  function speciesNotes(id) {
    return allNotes().filter(function (n) {
      return (n.scope || "species") === "species" && String(n.species_id) === String(id);
    });
  }
  function addNote(note) {
    var s = store();
    if (s && typeof s.addNote === "function") return Promise.resolve(s.addNote(note)).then(function (r) { refreshNotes(); return r; });
    note.id = note.id || "r" + Date.now() + "-" + st.localNotes.length;
    st.localNotes.push(note);
    refreshNotes();
    return Promise.resolve(note);
  }
  function removeNote(id) {
    var s = store();
    if (s && typeof s.removeNote === "function") s.removeNote(id);
    st.localNotes = st.localNotes.filter(function (n) { return n.id !== id; });
    refreshNotes();
  }

  // ---------------------------------------------------------------- theoretical envelope
  function ensureTarget() {
    var spec = getSampleSpec();
    if (!spec) { st.target = null; st.targetKey = null; return Promise.resolve(null); }
    if (spec.pattern) { st.target = spec; st.targetKey = null; return Promise.resolve(spec); } // already a TargetResult
    var key = JSON.stringify(spec);
    if (key === st.targetKey && st.targetPromise) return st.targetPromise;
    st.targetKey = key;
    var s = store();
    var known = s && s.targetResult;
    if (known && known.pattern && known._spec && JSON.stringify(known._spec) === key) {
      st.target = known;
      st.targetPromise = Promise.resolve(known);
      return st.targetPromise;
    }
    if (!LCMS.api || typeof LCMS.api.target !== "function") { st.target = null; return Promise.resolve(null); }
    st.target = null;
    st.targetPromise = Promise.resolve(LCMS.api.target(spec)).then(function (res) {
      if (st.targetKey !== key) return st.target;
      st.target = res || null;   // kept when not ok, for its error text
      return st.target && st.target.ok !== false ? st.target : null;
    }, function (err) {
      console.warn("样品信息理论值计算失败 (target computation failed)", err);
      if (st.targetKey === key) st.target = null;
      return null;
    });
    return st.targetPromise;
  }

  /** Bars of the theoretical pattern at each listed state's m/z, scaled to that state's observed apex. */
  // Sample information given as a mass only has no isotope pattern: mark the expected m/z of each
  // listed state (monoisotopic peak for a mono mass, envelope centre for an average mass), at the
  // height of the observed apex in that state's window. Marks outside the window are left out.
  function expectedFor(sp, view, target) {
    var m = target.mono_mass != null ? target.mono_mass : target.average_mass;
    if (m == null || !isFinite(m) || !view.spectrum) return null;
    var kindZh = target.mono_mass != null ? "单同位素质量" : "平均质量";
    var carrier = carrierOf(sp);
    var mz = view.spectrum.mz || [], y = view.spectrum.y || [];
    var bars = [];
    (view.states || []).forEach(function (s) {
      if (s.status !== "listed" || s.mz_lo == null || s.mz_hi == null) return;
      var z = Math.abs(s.z), x = m / z + carrier;
      var w = s.mz_hi - s.mz_lo;
      if (x < s.mz_lo - 0.5 * w || x > s.mz_hi + 0.5 * w) return;
      var apex = 0;
      for (var k = 0; k < mz.length; k++) if (mz[k] >= s.mz_lo && mz[k] <= s.mz_hi && y[k] > apex) apex = y[k];
      if (apex > 0) bars.push({ x: x, y: apex, z: z });
    });
    if (!bars.length) return null;
    return { bars: bars, color: P().COLORS.ink, shift: 0, kind: "mass",
             label: "预期 m/z（样品信息只有" + kindZh + " " + fmt(m, 2) + " Da，无同位素分布；高度取观测峰顶）" };
  }
  // The target's mass on the species' basis and how far the species is from it. Beyond 15 % of
  // the mass the theoretical shape says nothing about the species, and no envelope is placed.
  function massGap(sp, target) {
    var tMass = sp.mass_type === "mono" ? target.mono_mass : target.average_mass;
    if (tMass == null) tMass = target.mono_mass != null ? target.mono_mass : target.average_mass;
    if (sp.mass == null || tMass == null) return { tMass: tMass, d: 0, far: false };
    var d = sp.mass - tMass;
    return { tMass: tMass, d: d, far: Math.abs(d) > 0.15 * Math.abs(tMass) };
  }
  function envelopeFor(sp, view, target) {
    var pat = target && target.pattern;
    if (target && target.ok !== false && (!pat || !pat.mass || !pat.mass.length)) return expectedFor(sp, view, target);
    if (!pat || !pat.mass || !pat.mass.length || !view.spectrum) return null;
    var ab = pat.abundance || [];
    var maxAb = 0;
    ab.forEach(function (a) { if (a > maxAb) maxAb = a; });
    if (!(maxAb > 0)) return null;
    var keep = [];
    for (var i = 0; i < pat.mass.length; i++) if (ab[i] >= maxAb * 0.005) keep.push(i);
    var gap = massGap(sp, target);
    if (gap.far) return null;
    var shift = Math.abs(gap.d) > 3 ? gap.d : 0;
    var carrier = carrierOf(sp);
    var mz = view.spectrum.mz || [], y = view.spectrum.y || [];
    var bars = [];
    (view.states || []).forEach(function (s) {
      if (s.status !== "listed") return;
      var z = Math.abs(s.z);
      var lo = s.mz_lo, hi = s.mz_hi;
      var apex = 0;
      for (var k = 0; k < mz.length; k++) if (mz[k] >= lo && mz[k] <= hi && y[k] > apex) apex = y[k];
      if (!(apex > 0)) return;
      var scale = apex / maxAb;
      keep.forEach(function (j) {
        bars.push({ x: (pat.mass[j] + shift) / z + carrier, y: ab[j] * scale, z: z });
      });
    });
    if (!bars.length) return null;
    var name = target.name || (getSampleSpec() || {}).name || "";
    var label = shift
      ? "理论同位素包络（按本物种质量平移 " + (shift > 0 ? "+" : "") + shift.toFixed(2) + " Da，仅比对形状）"
      : "理论同位素包络" + (name ? "（" + name + "）" : "（样品信息）");
    return { bars: bars, color: P().COLORS.ink, label: label, shift: shift };
  }

  // ---------------------------------------------------------------- layout
  function heights() {
    var H = st.root ? st.root.clientHeight : 0;
    var min = { uv: 92, tic: 92, eic: 140, spectrum: 190 };
    if (!(H > 420)) return min;
    // what is left after the header, the plot titles, the legends, the state strip and the notes
    var avail = H - 290;
    return {
      uv: Math.max(min.uv, Math.round(avail * 0.19)), tic: Math.max(min.tic, Math.round(avail * 0.19)),
      eic: Math.max(min.eic, Math.round(avail * 0.27)), spectrum: Math.max(min.spectrum, Math.round(avail * 0.35)),
    };
  }
  function ensureCss() {
    if (document.getElementById("lcms-review-css")) return;
    var s = document.createElement("style");
    s.id = "lcms-review-css";
    var v = P().cssVar;   // the page's colour tokens (light values where the page defines none)
    s.textContent = [
      ".rv{font-family:" + P().FONT_FAMILY + ";font-size:13px;color:" + v("--fg") + ";padding:4px 8px 12px 8px}",
      ".rv-head{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline;margin:2px 0 6px 0}",
      ".rv-head .rv-name{font-weight:600;font-size:14px}",
      ".rv-head .rv-meta{color:" + v("--muted") + "}",
      ".rv-empty{color:" + v("--muted") + ";padding:24px 8px}",
      ".rv-states{display:flex;flex-wrap:wrap;gap:3px 4px;align-items:center;margin:0 0 4px 0;font-size:12px}",
      ".rv-states .rv-sl{color:" + v("--muted") + ";margin-right:2px}",
      ".rv-chip{display:inline-flex;align-items:center;gap:4px;font:12px/1.3 " + P().FONT_FAMILY + ";padding:0 7px;border-radius:10px;border:1px solid " + v("--control-border") + ";background:" + v("--bg") + ";cursor:pointer;color:" + v("--fg") + "}",
      ".rv-chip:hover{background:" + v("--hover") + "}",
      ".rv-chip[aria-pressed=true]{border-color:" + v("--fg") + ";box-shadow:inset 0 0 0 1px " + v("--fg") + "}",
      ".rv-chip .rv-dot{display:inline-block;width:9px;height:9px;border-radius:50%;border:2px solid currentColor;box-sizing:border-box}",
      ".rv-chip .rv-dot.rv-solid{background:currentColor}",
      ".rv-chip .rv-st{color:" + v("--muted") + "}",
      ".rv-notes{margin-top:4px;font-size:12px}",
      ".rv-notes h4{font-size:12px;margin:4px 0;color:" + v("--fg") + ";font-weight:600}",
      ".rv-notes ul{list-style:none;margin:0;padding:0}",
      ".rv-notes li{display:flex;gap:8px;align-items:center;padding:2px 4px;border-radius:4px;cursor:pointer}",
      ".rv-notes li:hover{background:" + v("--panel") + "}",
      ".rv-notes .rv-nk{color:" + v("--muted") + ";white-space:nowrap}",
      ".rv-notes .rv-nt{flex:1 1 auto}",
      ".rv-notes .rv-del{font:12px " + P().FONT_FAMILY + ";border:0;background:none;color:" + v("--bad") + ";cursor:pointer;padding:0 4px}",
      ".rv-muted{color:" + v("--muted") + "}",
    ].join("\n");
    document.head.appendChild(s);
  }

  var PLOT_ZH = { uv: "UV", tic: "TIC", bpc: "BPC", eic: "EIC", deconv: "反卷积 EIC", spectrum: "质谱" };

  function destroyPlots() {
    Object.keys(st.plots).forEach(function (k) { try { st.plots[k].destroy(); } catch (e) { /* already gone */ } });
    st.plots = {};
  }

  function runName() {
    var b = getBundle();
    return (b && b.run && b.run.name) || "run";
  }
  function fileBase(sp, plotId) {
    var ex = LCMS.ui.plotexport;
    var name = runName() + "_物种" + sp.id + (sp.mass != null ? "_" + Number(sp.mass).toFixed(2) + "Da" : "") + "_" + plotId;
    return ex ? ex.sanitize(name) : name;
  }

  function rtHome(view) {
    var lo = Infinity, hi = -Infinity;
    function ext(t) { if (t && t.length) { lo = Math.min(lo, t[0]); hi = Math.max(hi, t[t.length - 1]); } }
    (view.states || []).forEach(function (s) { if (s.eic) ext(s.eic.t); });
    if (view.deconv_eic) ext(view.deconv_eic.t);
    var w = view.rt_window || [];
    if (w.length === 2 && w[1] > w[0]) return [w[0], w[1]];
    if (!(lo < hi)) return null;
    return [lo, hi];
  }

  function rtNotesFor(plotId, offset) {
    var id = st.speciesId;
    return speciesNotes(id).filter(function (n) { return RT_PLOTS[n.plot]; }).map(function (n) {
      var x = Array.isArray(n.x) ? [n.x[0] + offset, n.x[1] + offset] : n.x + offset;
      return { id: n.id, x: x, y: plotId === n.plot ? n.y : undefined, text: n.text };
    });
  }
  function specNotes() {
    return speciesNotes(st.speciesId).filter(function (n) { return n.plot === "spectrum"; })
      .map(function (n) { return { id: n.id, x: n.x, y: n.y, text: n.text }; });
  }
  function uvOffset() {
    var c = st.ctx;
    if (!c || !c.uv || st.uvAligned) return 0;
    var i = uvDelayInfo(c.uv);
    return i.known ? i.delay : 0; // raw UV time = MS time + delay
  }

  function onNoteFor(plotId) {
    return function (note) {
      var x = note.x;
      if (plotId === "uv") {
        var off = uvOffset();
        x = Array.isArray(x) ? [x[0] - off, x[1] - off] : x - off;
      }
      var n = { scope: "species", species_id: st.speciesId, plot: plotId, x: x, text: note.text };
      if (note.y != null) n.y = note.y;
      return addNote(n);
    };
  }

  // ---------------------------------------------------------------- per-plot specs
  // The view's UV trace is already on the MS time axis (UV time - delay); 原始 adds the delay back.
  function uvDelayInfo(uv) {
    var b = getBundle();
    var d = uv.delay_min != null ? uv.delay_min : b && b.uv_delay ? b.uv_delay.delay_min : null;
    var from = uv.delay_from || (b && b.uv_delay && b.uv_delay.delay_from) || null;
    var label = uv.label_zh || (b && b.uv_delay && b.uv_delay.label_zh) || "";
    var known = d != null && isFinite(d) && from !== "none";
    return { delay: known ? +d : 0, known: known, label: label };
  }
  function uvSpec(sp, view, hts, home) {
    var uv = view.uv;
    var info = uvDelayInfo(uv);
    var aligned = !info.known || st.uvAligned;
    var off = aligned ? 0 : info.delay;
    var t = off ? (uv.t || []).map(function (v) { return v + off; }) : uv.t || [];
    var b = getBundle();
    var chrom = b && (b.chromatograms || []).find(function (c) { return c.kind === "uv" && (c.name === uv.name || c.key === "uv:" + uv.name); });
    var unit = uv.unit || (chrom && chrom.unit) || "";
    var sub = !info.known ? "无延迟信息，显示原始 UV 时间"
      : aligned ? "已按 UV→MS 延迟 " + fmt(info.delay, 3) + " min 对齐" + (info.label ? "（" + info.label + "）" : "")
      : "原始 UV 时间（未对齐；延迟 " + fmt(info.delay, 3) + " min）";
    var band = speciesBand(sp, view);
    var tools = info.known ? [
      { id: "uv-aligned", label: "对齐", title: "按 UV→MS 延迟把 UV 移到 MS 时间轴", pressed: aligned, help: "plot:uv-align",
        onClick: function () { if (!st.uvAligned) { st.uvAligned = true; rebuildUv(); } } },
      { id: "uv-raw", label: "原始", title: "显示 UV 检测器的原始时间", pressed: !aligned, help: "plot:uv-align",
        onClick: function () { if (st.uvAligned) { st.uvAligned = false; rebuildUv(); } } },
    ] : [];
    var name = uv.name || "UV";
    return {
      id: "uv", title: /^uv/i.test(name) ? name : "UV " + name, subtitle: sub,
      x: { label: "保留时间", unit: "min", hideTitle: true }, y: { label: P().uvAxisLabel(unit), unit: unit, min0: false },
      height: hts.uv,
      series: [{ label: name, x: t, y: uv.y || [], color: P().COLORS.trace, width: 1.25 }],
      windows: band ? [{ x0: band[0] + off, x1: band[1] + off, color: P().COLORS.window, alpha: 0.10 }] : [],
      notes: rtNotesFor("uv", off),
      syncKey: aligned ? SYNC : null,
      home: home ? [home[0] + off, home[1] + off] : null,
      tools: tools,
      onNote: onNoteFor("uv"),
      fileBase: fileBase(sp, "uv"),
    };
  }
  // The species' RT band: its region bounds, else the apex span the spectrum averages.
  function speciesBand(sp, view) {
    if (sp.rt_start != null && sp.rt_end != null && isFinite(sp.rt_start) && isFinite(sp.rt_end)) return [sp.rt_start, sp.rt_end];
    if (view.half_height && view.half_height.length === 2) return view.half_height;
    return null;
  }
  function ticSpec(sp, view, hts, home) {
    var b = getBundle();
    var chroms = (b && b.chromatograms) || [];
    var tics = chroms.filter(function (c) { return c.kind === "tic"; });
    var tic = tics.find(function (c) { return pol(c.polarity) === pol(sp.polarity); }) || tics[0] || null;
    var band = speciesBand(sp, view);
    return {
      id: "tic", title: "TIC",
      subtitle: (tic ? polZh(tic.polarity) : "") + (band ? " · 蓝色带 = 物种 RT 范围 " + fmt(band[0], 2) + "–" + fmt(band[1], 2) + " min" : ""),
      x: { label: "保留时间", unit: "min", hideTitle: true }, y: { label: "TIC", unit: (tic && tic.unit) || "" },
      height: hts.tic,
      series: tic ? [{ label: "TIC", x: tic.t, y: tic.y, color: P().COLORS.trace, width: 1.25 }] : [],
      windows: band ? [{ x0: band[0], x1: band[1], color: P().COLORS.window, alpha: 0.12 }] : [],
      notes: rtNotesFor("tic", 0),
      syncKey: SYNC, home: home,
      emptyText: "结果中没有该极性的 TIC",
      onNote: onNoteFor("tic"),
      fileBase: fileBase(sp, "tic"),
    };
  }
  var CHECK_ZH = { reference: "参照", confirmed: "已确认", "not confirmed": "未确认", untested: "未检验" };
  function maxOf(a) { var m = 0; if (a) for (var i = 0; i < a.length; i++) if (a[i] > m) m = a[i]; return m; }
  // At most eight charge states get a bold line of their own: the run of up to eight consecutive z
  // with the largest signal (consecutive z never share a colour); the rest are drawn faint.
  function featuredStates(states) {
    var zs = states.map(function (s) { return Math.abs(s.z); });
    if (states.length <= 8) return new Set(zs);
    // many states: the six consecutive ones with the largest share stand out (legend on one line)
    var N = 6;
    var weight = {};
    states.forEach(function (s) { weight[Math.abs(s.z)] = s.share != null ? s.share : maxOf(s.eic && s.eic.y); });
    var best = null, bestW = -1;
    zs.forEach(function (z0) {
      var w = 0;
      for (var z = z0; z < z0 + N; z++) w += weight[z] || 0;
      if (w > bestW) { bestW = w; best = z0; }
    });
    var out = new Set();
    zs.forEach(function (z) { if (z >= best && z < best + N) out.add(z); });
    return out;
  }
  function eicSeries(view) {
    var ser = [];
    var plots = P();
    var states = (view.states || []).filter(function (s) { return s.eic && s.eic.t && s.eic.t.length; });
    var featured = featuredStates(states);
    var faint = 0;
    var stateMax = 0;
    states.forEach(function (s) {
      stateMax = Math.max(stateMax, maxOf(s.eic.y));
      var style = plots.stateStyle(s.z, s.status);
      var z = Math.abs(s.z);
      var sel = st.selectedZ != null && z === Math.abs(st.selectedZ);
      var main = featured.has(z) || sel;
      if (!main) faint++;
      ser.push({
        label: "z=" + z + " " + style.status_zh + (s.mz != null ? " (m/z " + fmt(s.mz, 2) + ")" : ""),
        legendLabel: "z=" + z + (s.status === "listed" ? "" : " " + style.status_zh),
        x: s.eic.t, y: s.eic.y, dash: style.dash,
        color: main ? style.color : plots.withAlpha(style.color, 0.35),
        width: sel ? style.width + 1.25 : main ? style.width : 0.75,
        legend: main, tooltip: main, z: s.z, status: s.status,
      });
    });
    st.eicFaint = faint;
    var d = view.deconv_eic;
    st.eicScale = null;
    if (d && d.t && d.t.length) {
      var dMax = maxOf(d.y);
      var ratio = stateMax > 0 && dMax > 0 ? dMax / stateMax : 1;
      var scaled = st.deconvScaled != null ? st.deconvScaled : (ratio > 5 || ratio < 0.2);
      var k = scaled && dMax > 0 && stateMax > 0 ? stateMax / dMax : 1;
      st.eicScale = { ratio: ratio, scaled: scaled && k !== 1, k: k };
      ser.push({
        label: "反卷积 EIC" + (st.eicScale.scaled ? " ×" + P().fmtNum(k, 3) + "（缩放到最强电荷态）" : ""),
        x: d.t, y: k === 1 ? d.y : d.y.map(function (v) { return v == null ? v : v * k; }),
        color: P().COLORS.trace, width: 2,
      });
    }
    return ser;
  }
  function eicSpec(sp, view, hts, home) {
    var band = speciesBand(sp, view);
    var series = eicSeries(view);
    var extra = [];
    if (st.eicFaint) extra.push({ label: "其余 " + st.eicFaint + " 个电荷态（淡色）", color: P().withAlpha(P().COLORS.ink2, 0.5), kind: "line" });
    var tools = [];
    if (st.eicScale) {
      tools.push({ id: "deconv-scale", label: st.eicScale.scaled ? "反卷积：已缩放" : "反卷积：原值",
                   title: "反卷积 EIC 按原值显示，或缩放到最强电荷态 EIC 的高度（便于比较峰形）",
                   pressed: st.eicScale.scaled, help: "plot:deconv-scale",
                   onClick: function () {
                     st.deconvScaled = !st.eicScale.scaled;
                     rebuildEic();
                   } });
    }
    return {
      id: "eic", title: "EIC", subtitle: "各电荷态（实线=已列出，虚线=未确认，灰=仅拟合）与反卷积 EIC",
      x: { label: "保留时间", unit: "min" }, y: { label: "强度", unit: "" },
      height: hts.eic,
      series: series, legendExtra: extra, tools: tools,
      windows: band ? [{ x0: band[0], x1: band[1], color: P().COLORS.window, alpha: 0.10 }] : [],
      notes: rtNotesFor("eic", 0),
      syncKey: SYNC, home: home,
      emptyText: "该物种没有电荷态 EIC",
      onNote: onNoteFor("eic"),
      fileBase: fileBase(sp, "eic"),
    };
  }
  function rebuildEic() {
    var c = st.ctx;
    if (!c || !st.plots.eic) return;
    var spec = eicSpec(c.sp, c.view, { eic: st.plots.eic.spec.height }, rtHome(c.view));
    st.plots.eic.update({ series: spec.series, legendExtra: spec.legendExtra, tools: spec.tools }, { keepZoom: true });
  }
  function scanKind() {
    var b = getBundle();
    var s = store();
    return (b && b.run && b.run.scan_kind) || (s && s.runInfo && s.runInfo.scan_kind) || null;
  }
  function combOverlays(view) {
    var plots = P();
    var sticks = [], windows = [], legend = [];
    var byZ = {};
    var states = view.states || [];
    states.forEach(function (s) { byZ[Math.abs(s.z)] = s; });
    (view.comb || []).forEach(function (c) {
      var s = byZ[Math.abs(c.z)] || { status: c.status || "listed" };
      var style = plots.stateStyle(c.z, s.status || c.status);
      var sel = st.selectedZ != null && Math.abs(c.z) === Math.abs(st.selectedZ);
      sticks.push({ x: c.mz, color: style.color, dash: style.dash, width: sel ? 2.25 : 1.25, label: "z=" + Math.abs(c.z), from: 0, to: 1, labelAt: 0.1 });
      var ab = c.abundances || [];
      (c.isotopes || []).forEach(function (m, k) {
        var a = ab[k] != null ? ab[k] : 1;
        sticks.push({ x: m, color: style.color, width: 1.25, from: 0, to: 0.012 + 0.07 * Math.max(0, Math.min(1, a)) });
      });
    });
    states.forEach(function (s) {
      var style = plots.stateStyle(s.z, s.status);
      if (s.mz_lo != null && s.mz_hi != null) windows.push({ x0: s.mz_lo, x1: s.mz_hi, color: style.color, alpha: 0.07 });
    });
    if (states.length <= 8) {
      states.forEach(function (s) {
        var style = plots.stateStyle(s.z, s.status);
        legend.push({ label: "z=" + Math.abs(s.z) + " " + style.status_zh, color: style.color, dash: style.dash, kind: "line" });
      });
    } else {
      var has = function (stt) { return states.some(function (s) { return s.status === stt; }); };
      legend.push({ label: "竖线=各电荷态 m/z（颜色随 z 固定，标签 z=…）", color: plots.chargeColor(3), kind: "line" });
      if (has("unconfirmed")) legend.push({ label: "虚线=未确认", color: plots.COLORS.ink2, dash: [5, 4], kind: "line" });
      if (has("fitted")) legend.push({ label: "灰=仅拟合", color: plots.COLORS.grey, dash: [2, 3], kind: "line" });
    }
    if ((view.comb || []).some(function (c) { return c.isotopes && c.isotopes.length; })) {
      legend.push({ label: "顶部短线=同位素峰位置（长短示丰度）", color: P().COLORS.ink2, kind: "stick" });
    }
    return { sticks: sticks, windows: windows, legend: legend };
  }
  // the processed run is in the View worker, or on its way there (a query made meanwhile waits
  // for it, bridge.js): a zoomed spectrum can be computed again from it
  function runForSpectrum() {
    var v = LCMS.view;
    return !!(v && v.sumSpectrum && v.source && v.source() === "processed");
  }
  var NOTE_NO_RUN = "未载入原始数据：放大时只显示结果中保存的点";
  // the run is open but not as processing read it (opened only)
  var NOTE_NOT_PROCESSED = "原始数据不是处理时读取的版本：放大时只显示结果中保存的点";
  var NOTE_MISMATCH = "原始数据与结果对不上：放大时只显示结果中保存的点";
  function noRunNote() {
    var v = LCMS.view;
    return v && v.ready && v.ready() ? NOTE_NOT_PROCESSED : NOTE_NO_RUN;
  }
  // The spectrum's points outside its whole ranges, computed again for the zoomed range (the same
  // scans, the same m/z range, the same sum as the result's), and the note after the subtitle when
  // they cannot be (on screen only: plot subNote).
  function spectrumDetail(sp, spec) {
    var det = { full: spec.full || [], bounds: spec.mz_range, note: "" };
    function plot() {
      var p = st.plots.spectrum;
      return p && !p.destroyed && p.spec.detail === det ? p : null;
    }
    function note(text) {
      var p = plot();
      det.note = text;
      if (p) p.setSubNote(text);
    }
    det.fetch = function (lo, hi, maxPoints) {
      if (!runForSpectrum()) return Promise.resolve(null);
      return LCMS.view.sumSpectrum({
        channel: "review-spectrum", polarity: pol(sp.polarity), rt: spec.rt, scans: spec.scans,
        mzRange: spec.mz_range, lo: lo, hi: hi, maxPoints: maxPoints,
      }).then(function (r) {
        if (det.note) note("");
        return r;
      }, function (err) {
        // the processed store did not reach the View worker (it failed to load): no run to
        // compute from
        var v = LCMS.view, code = err && err.code;
        if (code !== "E_STALE" && code !== "E_MISMATCH" && !(v && v.ready && v.ready())) return null;
        throw err;
      });
    };
    det.onUnavailable = function (reason) { note(reason === "E_MISMATCH" ? NOTE_MISMATCH : noRunNote()); };
    return det;
  }
  function spectrumSpec(sp, view, hts) {
    var spec = view.spectrum || { mz: [], y: [] };
    var ov = combOverlays(view);
    var rt = spec.rt || view.half_height || [];
    var n = spec.mz ? spec.mz.length : 0;
    var subtitle = (rt.length === 2 ? "峰顶半高范围 RT " + fmt(rt[0], 2) + "–" + fmt(rt[1], 2) + " min" : "峰顶") +
                   (spec.scans ? " 的 " + spec.scans + " 次扫描平均" : " 平均");
    // not every point of the average is in the result: more can be computed when zoomed in
    var partial = n > 0 && spec.points != null && spec.points > n && spec.mz_range && spec.scans && spec.rt;
    var detail = partial ? spectrumDetail(sp, spec) : null;
    if (detail && !runForSpectrum()) detail.note = noRunNote();
    var tools = spectrumTools(sp, view);
    return {
      id: "spectrum", title: "质谱",
      subtitle: subtitle, subNote: detail ? detail.note : "",
      detail: detail,
      x: { label: "m/z", unit: "", digits: 4 }, y: { label: "强度", unit: "" },
      height: hts.spectrum,
      series: n ? [P().spectrumSeries("质谱", spec.mz, spec.y, scanKind(), { gaps: spec.gaps, full: spec.full })] : [],
      sticks: ov.sticks, windows: ov.windows,
      envelope: st.ctx && st.ctx.envelope ? st.ctx.envelope : null,
      legendExtra: ov.legend,
      notes: specNotes(),
      tools: tools,
      emptyText: "该物种没有谱图数据",
      // 手工计算 (manual.js): a click or a drag picks peaks while 选峰 is on
      onClick: function (x, y, ev, plot) {
        if (LCMS.ui.manual && isFinite(x)) LCMS.ui.manual.click("review", x, y, plot);
      },
      onRangeSelect: function (x0, x1, ev, plot, box) {
        if (!(LCMS.ui.manual && LCMS.ui.manual.box("review", x0, x1, ev, plot, box))) plot.setXRange(x0, x1);
      },
      onNote: onNoteFor("spectrum"),
      fileBase: fileBase(sp, "spectrum"),
    };
  }
  // the spectrum's own tools: 加入对比 (where the free viewer is on the page) and 选峰 (手工计算)
  function spectrumTools(sp, view) {
    var spec = view.spectrum || { mz: [], y: [] };
    var rt = spec.rt || view.half_height || [];
    var V = LCMS.ui.viewer;
    var tools = V && typeof V.addPin === "function" && rt.length === 2 && isFinite(rt[0]) && isFinite(rt[1]) ? [{
      id: "pin-compare", label: "加入对比", help: "review:pin-compare",
      title: "把该物种平均谱的保留时间范围加入「自由浏览」的对比谱图（那里按全部 m/z 的显示用平均谱计算）",
      onClick: function () { pinToViewer(sp, spec, rt); },
    }] : [];
    if (LCMS.ui.manual) tools.push(LCMS.ui.manual.tool("review"));
    return tools;
  }
  // 「加入对比」: the species' RT range as a pinned spectrum of the free viewer; a notice says which
  // (or why not); the tab stays
  function pinToViewer(sp, spec, rt) {
    var V = LCMS.ui.viewer;
    if (!V || typeof V.addPin !== "function") return null;
    var r = V.addPin({ kind: "range", rt0: +rt[0], rt1: +rt[1], polarity: sp.polarity != null ? pol(sp.polarity) : null,
                       scans: spec.scans != null ? spec.scans : null, from: "species",
                       species: { mass: sp.mass != null ? +sp.mass : null, name: sp.name || "" } });
    var toast = LCMS.ui.toast;
    if (toast) {
      if (r && r.ok) toast("已加入自由浏览的对比谱图（谱 " + r.pin.slot + "）", "ok");
      else toast((r && r.reason_zh) || "未能加入对比谱图", "warn", 6000);
    }
    return r;
  }

  // ---------------------------------------------------------------- render
  function render() {
    if (!st.root) return;
    destroyPlots();
    st.root.innerHTML = "";
    ensureCss();
    var wrap = h("div", "rv");
    st.root.appendChild(wrap);
    var id = st.speciesId;
    var sp = getSpecies(id);
    if (id == null || !sp) {
      wrap.appendChild(h("div", "rv-empty", getBundle() ? "请在左侧列表中选择一个物种。" : "尚无结果：处理完成后在这里查看每个物种的 UV、TIC、EIC 和质谱。"));
      st.ctx = null;
      return;
    }
    var view = sp.view;
    if (!view) {
      wrap.appendChild(h("div", "rv-empty", "该物种没有可显示的数据（结果中缺少 view）。"));
      st.ctx = null;
      return;
    }
    st.ctx = { sp: sp, view: view, uv: view.uv || null, envelope: null };
    var head = h("div", "rv-head");
    head.appendChild(h("span", "rv-name", sp.name || ("物种 " + sp.id)));
    var massType = sp.mass_type === "mono" ? "单同位素" : sp.mass_type === "average" ? "平均" : (sp.mass_type || "");
    head.appendChild(h("span", "rv-meta", fmt(sp.mass, 2) + " Da" + (massType ? "（" + massType + "）" : "")));
    head.appendChild(h("span", "rv-meta", "RT " + fmt(sp.rt_apex != null ? sp.rt_apex : view.apex_rt, 2) + " min"));
    head.appendChild(h("span", "rv-meta", polZh(sp.polarity)));
    if (sp.percent_base != null) head.appendChild(h("span", "rv-meta", fmt(sp.percent_base, 2) + " %（基本形式）"));
    wrap.appendChild(head);

    var hts = heights();
    var home = rtHome(view);
    var plots = P();
    if (view.uv && view.uv.t && view.uv.t.length) {
      st.uvBox = h("div", "rv-plotbox");
      wrap.appendChild(st.uvBox);
      st.plots.uv = plots.create(st.uvBox, uvSpec(sp, view, hts, home));
    } else {
      st.uvBox = null;
    }
    st.plots.tic = plots.create(wrap, ticSpec(sp, view, hts, home));
    st.plots.eic = plots.create(wrap, eicSpec(sp, view, hts, home));
    st.statesEl = h("div", "rv-states");
    wrap.appendChild(st.statesEl);
    st.plots.spectrum = plots.create(wrap, spectrumSpec(sp, view, hts));
    renderStates();
    if (LCMS.ui.manual) LCMS.ui.manual.plotReady("review", st.plots.spectrum);
    st.notesEl = h("div", "rv-notes");
    wrap.appendChild(st.notesEl);
    renderNoteList();
    // 手工计算 on the species' spectrum
    if (LCMS.ui.manual) {
      var mbox = h("div", "rv-manual");
      wrap.appendChild(mbox);
      LCMS.ui.manual.mount(mbox, manualHost());
    }
    updateEnvelope();
  }
  // the species' spectrum as 手工计算 (manual.js) sees it
  function manualHost() {
    return {
      id: "review",
      plot: function () { return st.plots.spectrum || null; },
      polarity: function () { var c = st.ctx; return c ? pol(c.sp.polarity) : 1; },
      carrier: function () { var c = st.ctx; return (c && c.sp.charge_carrier) || "H"; },
      spectrum: function () {
        var c = st.ctx;
        if (!c) return null;
        var spec = c.view.spectrum || {};
        var rt = spec.rt || c.view.half_height || [];
        var S = store(), U = LCMS.ui.util;
        var o = { from: "review", kind: "species", polarity: pol(c.sp.polarity), species_id: c.sp.id,
                  key: "species:" + c.sp.id + "|" + (S && S.resultKey ? S.resultKey() : "") };
        if (U && U.speciesAnchor) o.species = U.speciesAnchor(c.sp);
        if (rt.length === 2) { o.rt0 = rt[0]; o.rt1 = rt[1]; }
        return o;
      },
      refreshTools: function () {
        var c = st.ctx, p = st.plots.spectrum;
        if (c && p && !p.destroyed) p.update({ tools: spectrumTools(c.sp, c.view) });
      },
    };
  }

  function rebuildUv() {
    var c = st.ctx;
    if (!c || !st.uvBox) return;
    if (st.plots.uv) st.plots.uv.destroy();
    var home = rtHome(c.view);
    st.plots.uv = P().create(st.uvBox, uvSpec(c.sp, c.view, heights(), home));
    var r = st.plots.tic && st.plots.tic.getXRange();
    if (r && st.uvAligned) st.plots.uv.setXRange(r[0], r[1], { group: false });
  }

  function stateCheck(sp, s) {
    var check = s.check, reason = s.reason;
    var cc = sp.charge_check && sp.charge_check.states;
    if (cc && !check) {
      var rec = Array.isArray(cc) ? cc.find(function (x) { return Math.abs(x.z) === Math.abs(s.z); }) : cc[String(Math.abs(s.z))];
      if (rec) { check = rec.status; reason = reason || rec.reason; }
    }
    return { check: check || null, check_zh: check ? CHECK_ZH[check] || check : null, reason: reason || "" };
  }
  function renderStates() {
    var c = st.ctx;
    var el = st.statesEl;
    if (!el || !c) return;
    el.innerHTML = "";
    el.appendChild(h("span", "rv-sl", "电荷态（单击缩放质谱）："));
    var plots = P();
    var states = c.view.states || [];
    states.forEach(function (s) {
      var style = plots.stateStyle(s.z, s.status);
      var chk = stateCheck(c.sp, s);
      var b = h("button", "rv-chip");
      b.type = "button";
      b.setAttribute("data-z", String(Math.abs(s.z)));
      b.setAttribute("data-status", s.status || "");
      b.setAttribute("aria-pressed", st.selectedZ != null && Math.abs(st.selectedZ) === Math.abs(s.z) ? "true" : "false");
      var dot = h("span", "rv-dot" + (s.status === "listed" ? " rv-solid" : ""));
      dot.style.color = style.color;
      b.appendChild(dot);
      b.appendChild(document.createTextNode("z=" + Math.abs(s.z)));
      var word = s.status !== "listed" ? style.status_zh : chk.check === "reference" ? "参照" : states.length <= 8 ? style.status_zh : "";
      if (word) b.appendChild(h("span", "rv-st", word));
      b.title = "z=" + Math.abs(s.z) + " · " + style.status_zh +
        (chk.check_zh ? " · 同位素峰检验：" + chk.check_zh : "") +
        (s.share != null ? " · 占拟合量 " + fmt(100 * s.share, 1) + " %" : "") +
        "\nm/z " + fmt(s.mz, 3) + "（窗口 " + fmt(s.mz_lo, 3) + "–" + fmt(s.mz_hi, 3) + "）" +
        (chk.reason ? "\n原文：" + chk.reason : "") + "\n单击：缩放质谱到该窗口，加粗其 EIC";
      b.addEventListener("click", function () { selectState(s.z); });
      el.appendChild(b);
    });
    var all = h("button", "rv-chip", "全谱");
    all.type = "button";
    all.title = "质谱恢复到全范围";
    all.setAttribute("data-z", "all");
    all.addEventListener("click", function () { selectState(null); });
    el.appendChild(all);
    var q = helpBtn("review:states-zoom", "电荷态（单击缩放质谱）", { small: true, target: el });
    if (q) el.appendChild(q);
    if (states.length > 8) el.appendChild(h("span", "rv-muted", "● 实心=已列出 ○ 空心=未确认"));
    if (c.envelope) {
      el.appendChild(h("span", "rv-muted rv-env", "· " + c.envelope.label + "（计算值，仅供比对）"));
    } else if (getSampleSpec()) {
      var why = !st.target ? "计算中或不可用"
        : st.target.ok === false ? "样品信息有误：" + ((st.target.errors_zh || [])[0] || "无法计算")
        : !(st.target.pattern && st.target.pattern.mass && st.target.pattern.mass.length) ? "预期 m/z 不在本物种已列出电荷态的窗口内"
        : massGap(c.sp, st.target).far ? "样品信息的质量（" + fmt(massGap(c.sp, st.target).tMass, 2) + " Da）与本物种相差 " +
          fmt(Math.abs(massGap(c.sp, st.target).d), 1) + " Da（超过 15 %），不放置"
        : "本物种没有已列出的电荷态可放置";
      el.appendChild(h("span", "rv-muted rv-env", "· 理论包络：" + why));
    }
  }

  function selectState(z) {
    var c = st.ctx;
    if (!c) return;
    st.selectedZ = z;
    var spec = st.plots.spectrum;
    if (z == null) {
      if (spec) { var r = spec.fullXRange(); spec.setXRange(r[0], r[1]); }
    } else {
      var s = (c.view.states || []).find(function (x) { return Math.abs(x.z) === Math.abs(z); });
      if (s && spec && s.mz_lo != null && s.mz_hi != null) {
        var pad = Math.max(0.3 * (s.mz_hi - s.mz_lo), 0.5 / Math.abs(s.z));
        spec.setXRange(s.mz_lo - pad, s.mz_hi + pad);
      }
    }
    if (st.plots.eic) st.plots.eic.setSeries(eicSeries(c.view), { keepZoom: true });
    if (spec) spec.setOverlays({ sticks: combOverlays(c.view).sticks });
    renderStates();
  }

  function updateEnvelope() {
    var c = st.ctx;
    if (!c) return Promise.resolve(null);
    var id = st.speciesId;
    return ensureTarget().then(function (target) {
      if (st.speciesId !== id || st.ctx !== c) return null;
      c.envelope = target ? envelopeFor(c.sp, c.view, target) : null;
      if (st.plots.spectrum) st.plots.spectrum.setOverlays({ envelope: c.envelope });
      renderStates();
      return c.envelope;
    });
  }

  // ---------------------------------------------------------------- notes
  function noteWhere(n) {
    var d = n.plot === "spectrum" ? 3 : 2;
    var unit = n.plot === "spectrum" ? "" : " min";
    var x = Array.isArray(n.x) ? fmt(Math.min(n.x[0], n.x[1]), d) + "–" + fmt(Math.max(n.x[0], n.x[1]), d) : fmt(n.x, d);
    return (n.plot === "spectrum" ? "m/z " : "RT ") + x + unit;
  }
  function renderNoteList() {
    var el = st.notesEl;
    if (!el) return;
    el.innerHTML = "";
    var notes = speciesNotes(st.speciesId);
    el.appendChild(h("h4", null, "标注（" + notes.length + "）" + (notes.length ? "" : " · 用图上方的「添加标注」或快捷键 N 添加")));
    if (!notes.length) return;
    var ul = h("ul");
    notes.forEach(function (n) {
      var li = h("li");
      li.setAttribute("data-note", n.id || "");
      li.title = "单击缩放到该标注";
      li.appendChild(h("span", "rv-nk", "[" + (PLOT_ZH[n.plot] || n.plot) + "] " + noteWhere(n)));
      li.appendChild(h("span", "rv-nt", n.text || ""));
      var del = h("button", "rv-del", "删除");
      del.type = "button";
      del.title = "删除该标注";
      del.addEventListener("click", function (e) { e.stopPropagation(); removeNote(n.id); });
      li.appendChild(del);
      li.addEventListener("click", function () { zoomToNote(n); });
      ul.appendChild(li);
    });
    el.appendChild(ul);
  }
  function zoomToNote(n) {
    var isSpec = n.plot === "spectrum";
    var plot = isSpec ? st.plots.spectrum : (st.plots[n.plot] || st.plots.eic || st.plots.tic);
    if (!plot) return;
    var off = n.plot === "uv" ? uvOffset() : 0;
    var a, b;
    if (Array.isArray(n.x)) {
      a = Math.min(n.x[0], n.x[1]); b = Math.max(n.x[0], n.x[1]);
      var pad = Math.max((b - a) * 0.6, isSpec ? 0.2 : 0.05);
      a -= pad; b += pad;
    } else {
      var full = plot.fullXRange();
      var half = Math.max((full[1] - full[0]) * 0.04, isSpec ? 1 : 0.15);
      a = n.x - half; b = n.x + half;
    }
    plot.setXRange(a + off, b + off);
    if (plot.el && plot.el.scrollIntoView) plot.el.scrollIntoView({ block: "nearest" });
  }
  function refreshNotes() {
    var c = st.ctx;
    if (!c) return;
    if (st.plots.uv) st.plots.uv.setNotes(rtNotesFor("uv", uvOffset()));
    if (st.plots.tic) st.plots.tic.setNotes(rtNotesFor("tic", 0));
    if (st.plots.eic) st.plots.eic.setNotes(rtNotesFor("eic", 0));
    if (st.plots.spectrum) st.plots.spectrum.setNotes(specNotes());
    renderNoteList();
  }

  function isShown() {
    return !!(st.root && st.root.offsetParent !== null && st.root.getClientRects().length);
  }
  // 'note:new' (shortcut N): a note at the cursor of the review plot last hovered.
  function onNoteNew(p) {
    if (!st.ctx || (p && p.scope === "viewer")) return;
    if (!(p && p.scope === "species") && !isShown()) return;
    var hv = P().hover();
    var mine = function (pl) { return Object.keys(st.plots).some(function (k) { return st.plots[k] === pl; }); };
    var plot = (p && p.plot && st.plots[p.plot]) || (hv && mine(hv.plot) ? hv.plot : null) || st.plots.eic || st.plots.tic;
    if (!plot) return;
    var x = hv && hv.plot === plot ? hv.x : null;
    var y = hv && hv.plot === plot ? hv.y : null;
    if (x == null) { var r = plot.getXRange(); x = r ? (r[0] + r[1]) / 2 : 0; }
    if (p && p.x != null) x = p.x;
    plot.promptNote(x, plot.spec.id === "spectrum" ? y : null);
  }

  // ---------------------------------------------------------------- public
  function show(id) {
    st.speciesId = id == null ? null : id;
    st.selectedZ = null;
    render();
  }
  function init(root) {
    var el = root || document.getElementById("review-plots");
    if (!el) return false;
    if (st.root === el) return true;
    st.root = el;
    var s = store();
    if (s && s.selected != null && st.speciesId == null) st.speciesId = s.selected;
    render();
    return true;
  }
  var wired = false;
  function wire() {
    if (wired || !LCMS.bus) return;
    wired = true;
    var bus = LCMS.bus;
    bus.on("species:select", function (p) {
      if (!st.root) init();
      show(p ? p.species_id : null);
    });
    bus.on("process:done", function (p) {
      if (p && p.bundle) st.lastBundle = p.bundle;
      if (!st.root) init();
      show(null);
    });
    // another run: the plots of the previous run's species go (the store has dropped its result);
    // a run opened again with its result kept stays as it is
    bus.on("run:opened", function () {
      st.lastBundle = null;
      st.target = null;
      st.targetKey = null;
      st.targetPromise = null;
      st.localNotes = [];
      if (st.speciesId != null && getSpecies(st.speciesId)) return;
      st.speciesId = null;
      st.selectedZ = null;
      if (st.root) render();
    });
    bus.on("sample:changed", function (p) {
      st.sampleFromEvent = p ? p.target || null : null;
      if (p && p.target && p.target.pattern) st.sampleFromEvent = p.target;
      st.targetKey = null;
      st.targetPromise = null;
      st.target = null;
      updateEnvelope();
    });
    bus.on("review:changed", function () { refreshNotes(); });
    bus.on("note:changed", function () { refreshNotes(); });
    bus.on("note:new", onNoteNew);
  }

  LCMS.ui.review = {
    init: init, show: show, render: render, selectState: selectState, zoomToNote: zoomToNote,
    refreshNotes: refreshNotes, updateEnvelope: updateEnvelope,
    plots: function () { return st.plots; },
    envelope: function () { return st.ctx ? st.ctx.envelope : null; },
    current: function () { return st.speciesId; },
    _envelopeFor: envelopeFor,
  };

  wire();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { wire(); init(); });
  else setTimeout(function () { wire(); init(); }, 0);
})();

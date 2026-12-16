/* lcmsdeconv web page: the run's TIC and UV on the 处理 page (classic script; LCMS.ui.runchrom).
 *
 * Shown once a run is read in (run:opened), before processing:
 *  - the TIC of one polarity and a UV trace of the file, zoomed together;
 *  - 选择处理范围: a drag on either plot sets the run's analysis window (cli.rt_window, the run
 *    switch 分析时间窗（本次运行）); start and end can also be typed. The range shown is that
 *    row's value, else the method's regions.rt_window. A drag past the first or last point
 *    leaves that end open;
 *  - 配对 UV–TIC 峰: a click on a UV peak and one on the TIC peak of the same substance (either
 *    first) make a pair; each click takes the top of the peak near it (apex()). The pairs' mean
 *    UV − TIC time is offered as saturation.uv_delay_min (UV 与 MS 的时间差: positive where the
 *    UV lags the MS, so that UV time − delay = MS time, as processing maps the UV);
 *  - the UV drawn in its own time, or moved onto the MS time with the delay processing will use
 *    (that setting, else acquisition.uv_ms_delay_ul and acquisition.flow_rate_ml_min).
 * The settings form holds the values: this card reads them back on settings:changed (a method
 * chosen again puts back the method's values). The pairs stay until another run is read in.
 */
(function () {
  'use strict';
  var LCMS = window.LCMS = window.LCMS || {};
  LCMS.ui = LCMS.ui || {};
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;

  var SYNC = 'runchrom-rt';
  var WIN_KEY = 'cli.rt_window', METHOD_WIN_KEY = 'regions.rt_window', DELAY_KEY = 'saturation.uv_delay_min';
  var VOL_KEY = 'acquisition.uv_ms_delay_ul', FLOW_KEY = 'acquisition.flow_rate_ml_min';
  var CHANNEL_KEY = 'acquisition.uv_channel';
  // pairs whose UV − TIC times differ by more than this (min) are worth a second look
  var SPREAD_WARN_MIN = 0.05;
  // a drag shorter than this (min) is taken for a click
  var MIN_WINDOW_MIN = 0.01;
  var MODES = [
    {id: 'view', label: '查看', hint: '拖动放大，双击复原；Shift + 拖动也可选出处理范围。'},
    {id: 'range', label: '选择处理范围', hint: '在 TIC 或 UV 上拖动，选出要处理的时间范围（分析时间窗，只用于本次运行）。拖过曲线的起点或终点时，该端不设限。'},
    {id: 'pair', label: '配对 UV–TIC 峰', hint: '点 UV 上的一个峰，再点 TIC 上同一物质的峰（顺序不限），选中的是点击处附近的峰顶；峰挨得近时先放大再点。可配多对，取平均。'}
  ];

  var st = {root: null, card: null, chroms: [], runKey: null, gen: 0, loading: false, error: null,
            polarity: null, uvKey: null, uvSet: null, mode: 'view', aligned: false, pairs: [], pending: null,
            pairSeq: 0, plots: {}, els: {}, msg: null, drawnKey: null};

  function P() { return LCMS.ui.plots; }
  function setts() { return LCMS.ui.settings; }
  function tok(name) { var p = P(); return p && p.cssVar ? p.cssVar(name) : 'var(' + name + ')'; }
  function num(x) { return x !== null && x !== undefined && x !== '' && typeof x !== 'boolean' && isFinite(+x) ? +x : null; }
  function round(x, d) { var f = Math.pow(10, d); return Math.round(x * f) / f; }
  function fmtMin(x) { return U.fmt(x, '.3f'); }
  function fmtSigned(x) { return U.fmt(x, '+.3f'); }
  function polZh(p) { return p == null ? '' : (p > 0 ? '正离子' : '负离子'); }
  function helpBtn(id, label) {
    var H = window.LCMS && window.LCMS.help;
    return H && typeof H.trigger === 'function' ? H.trigger(id, {label: label, small: true}) : null;
  }

  // ---------------------------------------------------------------- pure helpers
  function lowerBound(a, v) { var lo = 0, hi = a.length; while (lo < hi) { var m = (lo + hi) >> 1; if (a[m] < v) lo = m + 1; else hi = m; } return lo; }
  function upperBound(a, v) { var lo = 0, hi = a.length; while (lo < hi) { var m = (lo + hi) >> 1; if (a[m] <= v) lo = m + 1; else hi = m; } return lo; }

  /** The top of the peak at x in a trace (t ascending): the highest point within ±half of x,
   *  followed uphill past that window where it lies on a rising flank, then the vertex of the
   *  parabola through it and its two neighbours (within half a point either side).
   *  -> {t, y, i} or null where no point lies within ±half of x. */
  function apex(t, y, x, half) {
    var n = t ? t.length : 0;
    if (!n || !(half > 0) || !isFinite(x)) return null;
    var a = lowerBound(t, x - half), b = upperBound(t, x + half);
    if (b <= a) return null;
    var k = a;
    for (var i = a + 1; i < b; i++) if (y[i] > y[k]) k = i;
    for (;;) {
      if (k + 1 < n && y[k + 1] > y[k]) k++;
      else if (k > 0 && y[k - 1] > y[k]) k--;
      else break;
    }
    var top = t[k];
    if (k > 0 && k < n - 1) {
      var y0 = y[k - 1], y1 = y[k], y2 = y[k + 1], den = y0 - 2 * y1 + y2;
      if (den < 0) {
        var off = Math.max(-0.5, Math.min(0.5, 0.5 * (y0 - y2) / den));
        top = off >= 0 ? t[k] + off * (t[k + 1] - t[k]) : t[k] + off * (t[k] - t[k - 1]);
      }
    }
    return {t: top, y: y[k], i: k};
  }

  /** UV − TIC of the pairs: {n, mean, min, max, sd (null for one pair)} or null without pairs. */
  function pairStats(pairs) {
    var d = (pairs || []).map(function (p) { return p.uv - p.ms; });
    if (!d.length) return null;
    var mean = d.reduce(function (s, x) { return s + x; }, 0) / d.length;
    var sd = d.length > 1 ? Math.sqrt(d.reduce(function (s, x) { return s + (x - mean) * (x - mean); }, 0) / (d.length - 1)) : null;
    return {n: d.length, mean: mean, min: Math.min.apply(null, d), max: Math.max.apply(null, d), sd: sd};
  }

  // ---------------------------------------------------------------- the settings this card shows
  function hasRow(key) { var s = setts(); return !!(s && s.row && s.row(key)); }
  function pairOf(v) {
    if (!Array.isArray(v) || v.length !== 2) return null;
    var a = num(v[0]), b = num(v[1]);
    return a === null && b === null ? null : [a, b];
  }
  /** The analysis window processing will use: {range: [start|null, end|null] | null, from:
   *  'run' (cli.rt_window) | 'method' (regions.rt_window) | 'none'}. */
  function windowNow() {
    var s = setts();
    if (!s) return {range: null, from: 'none'};
    var r = pairOf(s.value(WIN_KEY));
    if (r) return {range: r, from: 'run'};
    r = pairOf(s.value(METHOD_WIN_KEY));
    if (r) return {range: r, from: 'method'};
    return {range: null, from: 'none'};
  }
  /** The UV-to-MS delay processing will use, as far as the page knows it: {d (min) | null, from:
   *  'setting' | 'volume' | 'none', vol, flow}. The file's flow-rate trace, where it has one,
   *  comes before acquisition.flow_rate_ml_min in processing. */
  function delayNow() {
    var s = setts();
    if (!s) return {d: null, from: 'none'};
    var d = num(s.value(DELAY_KEY));
    if (d !== null) return {d: d, from: 'setting'};
    var vol = num(s.value(VOL_KEY)), flow = num(s.value(FLOW_KEY));
    if (vol !== null && flow !== null && flow > 0) return {d: -vol / (1000 * flow), from: 'volume', vol: vol, flow: flow};
    return {d: null, from: 'none', vol: vol};
  }

  // ---------------------------------------------------------------- traces
  function polarities() {
    var out = [];
    st.chroms.forEach(function (c) { if (c.kind === 'tic' && c.polarity != null && out.indexOf(c.polarity) < 0) out.push(c.polarity); });
    return out;
  }
  function uvTraces() { return st.chroms.filter(function (c) { return c.kind === 'uv'; }); }
  function ticTrace() {
    var tics = st.chroms.filter(function (c) { return c.kind === 'tic'; });
    return tics.find(function (c) { return c.polarity === st.polarity; }) || tics[0] || null;
  }
  function uvTrace() {
    var uvs = uvTraces();
    return uvs.find(function (c) { return c.key === st.uvKey; }) || uvs[0] || null;
  }
  function fullRange() {
    var lo = Infinity, hi = -Infinity;
    [ticTrace(), uvTrace()].forEach(function (c) {
      if (c && c.t.length) { lo = Math.min(lo, c.t[0]); hi = Math.max(hi, c.t[c.t.length - 1]); }
    });
    return lo < hi ? [lo, hi] : null;
  }
  function pickDefaults() {
    var pols = polarities();
    if (st.polarity == null || pols.indexOf(st.polarity) < 0) st.polarity = pols.length ? pols[0] : null;
    var uvs = uvTraces();
    if (!uvs.some(function (c) { return c.key === st.uvKey; })) {
      // as processing picks it (Run.processing_uv): an attached UV file, else the method's
      // channel, else the first UV trace
      var s = setts(), want = s ? s.value(CHANNEL_KEY) : null;
      var att = uvs.find(function (c) { return c.attached; });
      var hit = want ? uvs.find(function (c) { return c.name === want; }) : null;
      st.uvKey = (att || hit || uvs[0] || {}).key || null;
    }
  }
  function runName() { var r = S.runInfo; return (r && r.name) || 'run'; }
  function base(id) {
    var ex = LCMS.ui.plotexport, n = runName() + '_处理范围_' + id;
    return ex && ex.sanitize ? ex.sanitize(n) : n;
  }

  // ---------------------------------------------------------------- loading
  function runKeyOf(ri) {
    if (!ri) return null;
    var fp = ri.fingerprint || {};
    return [ri.file || ri.name || '', fp.sha256 || fp.size || ''].join('|');
  }
  function show(on) { if (st.card) st.card.hidden = !on; }
  function load(info) {
    var ri = info || S.runInfo, v = LCMS.view;
    if (!ri || !v || typeof v.chromatograms !== 'function') { show(false); return Promise.resolve(false); }
    var key = runKeyOf(ri);
    if (key !== st.runKey) {
      // another run: its pairs and choices do not carry over
      st.runKey = key; st.pairs = []; st.pending = null; st.mode = 'view'; st.aligned = false;
      st.polarity = null; st.uvKey = null; st.uvSet = null; st.msg = null;
    }
    var gen = ++st.gen;
    st.loading = true; st.error = null;
    show(true);
    draw(false);
    return Promise.resolve(v.chromatograms()).then(function (list) {
      if (gen !== st.gen) return false;
      st.loading = false;
      st.chroms = (list || []).filter(function (c) { return c && c.t && c.t.length && (c.kind === 'tic' || c.kind === 'uv'); });
      // the same run read again with a UV file attached or removed: the UV choice starts over
      var uvSet = uvTraces().map(function (c) { return c.key + (c.attached ? '*' : ''); }).join('|');
      if (uvSet !== st.uvSet) { st.uvSet = uvSet; st.uvKey = null; }
      pickDefaults();
      draw(false);
      bus.emit('runchrom:loaded', {tic: !!ticTrace(), uv: uvTraces().length});
      return true;
    }, function (err) {
      if (gen !== st.gen) return false;
      st.loading = false;
      st.error = (err && (err.message_zh || err.message)) || String(err);
      draw(false);
      return false;
    });
  }

  // ---------------------------------------------------------------- drawing
  function destroyPlots() {
    Object.keys(st.plots).forEach(function (k) { if (st.plots[k]) st.plots[k].destroy(); });
    st.plots = {};
  }
  function say(text, kind) { st.msg = text ? {text: text, kind: kind || 'info'} : null; paintStatus(); }

  function seg(id, items, current, onPick, label) {
    var box = h('div', {class: 'seg', id: id, role: 'group', 'aria-label': label});
    items.forEach(function (it) {
      var b = h('button', {type: 'button', class: it.id === current ? 'on' : null, 'data-mode': it.id,
                           'aria-pressed': it.id === current ? 'true' : 'false', title: it.title || null}, it.label);
      b.disabled = !!it.disabled;
      b.addEventListener('click', function () { if (!b.disabled) onPick(it.id); });
      box.appendChild(b);
    });
    return box;
  }

  function toolbar() {
    var bar = h('div', {class: 'rc-toolbar'});
    var tic = ticTrace(), uv = uvTrace();
    var modes = MODES.map(function (m) {
      var off = m.id === 'pair' && !(tic && uv);
      return {id: m.id, label: m.label, disabled: off, title: off ? '需要 TIC 和 UV 两条曲线' : null};
    });
    bar.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '操作'),
      seg('rc-mode', modes, st.mode, setMode, '色谱上的操作'), helpBtn('runchrom', 'TIC 与 UV')));
    var pols = polarities();
    if (pols.length > 1) {
      var ps = h('select', {id: 'rc-polarity', 'aria-label': 'TIC 的极性'});
      pols.forEach(function (p) { ps.appendChild(h('option', {value: String(p)}, polZh(p))); });
      ps.value = String(st.polarity);
      ps.addEventListener('change', function () { st.polarity = Number(ps.value); draw(true); });
      bar.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, 'TIC 极性'), ps));
    }
    var uvs = uvTraces();
    if (uvs.length > 1) {
      var us = h('select', {id: 'rc-uv-channel', 'aria-label': 'UV 通道'});
      uvs.forEach(function (c) { us.appendChild(h('option', {value: c.key}, c.name || c.key)); });
      us.value = st.uvKey || '';
      us.addEventListener('change', function () { st.uvKey = us.value; draw(true); });
      bar.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, 'UV 通道'), us));
    }
    if (uv) {
      var dl = delayNow(), known = dl.d !== null;
      bar.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, 'UV 时间'),
        seg('rc-uv-time', [
          {id: 'raw', label: '原始'},
          {id: 'aligned', label: '对齐到 MS', disabled: !known,
           title: known ? '按 UV 与 MS 的时间差 ' + fmtSigned(dl.d) + ' min 把 UV 移到 MS 时间轴' : '尚无 UV 与 MS 的时间差：配对后应用，或在设置中给出'}
        ], known && st.aligned ? 'aligned' : 'raw', function (id) { setAligned(id === 'aligned'); }, 'UV 的时间轴'),
        helpBtn('runchrom-align', 'UV 时间')));
    }
    return bar;
  }

  // what the plots and the toolbar were drawn with: the UV's shift and whether a delay is known
  function drawnKey() { var dl = delayNow(); return [uvShift(), dl.d !== null].join('|'); }
  function draw(keepZoom) {
    var root = st.root;
    if (!root) return;
    st.drawnKey = drawnKey();
    var keep = keepZoom && st.plots.tic ? st.plots.tic.getXRange() : keepZoom && st.plots.uv ? st.plots.uv.getXRange() : null;
    destroyPlots();
    U.clear(root);
    st.els = {};
    if (st.loading) { root.appendChild(h('p', {class: 'muted'}, '正在读取色谱…')); return; }
    if (st.error) { root.appendChild(h('div', {class: 'notice bad'}, '读取色谱失败：' + st.error)); return; }
    var tic = ticTrace(), uv = uvTrace();
    if (!tic && !uv) { root.appendChild(h('p', {class: 'hint'}, '该文件没有可显示的色谱。')); return; }
    if (st.mode === 'pair' && !(tic && uv)) { st.mode = 'view'; st.pending = null; }
    root.appendChild(toolbar());
    root.appendChild(st.els.hint = h('p', {class: 'hint', id: 'rc-hint'}));
    st.els.tic = h('div', {class: 'rc-plot', id: 'rc-tic'});
    st.els.uv = h('div', {class: 'rc-plot', id: 'rc-uv'});
    root.appendChild(h('div', {class: 'rc-plots'}, st.els.tic, st.els.uv));
    root.appendChild(st.els.status = h('div', {class: 'rc-status', id: 'rc-status', role: 'status', 'aria-live': 'polite'}));
    root.appendChild(st.els.range = h('div', {class: 'rc-range', id: 'rc-range'}));
    root.appendChild(st.els.pairs = h('div', {class: 'rc-pairs', id: 'rc-pairs'}));
    makePlots(tic, uv);
    if (keep) {
      var p = st.plots.tic || st.plots.uv;
      if (p) p.setXRange(keep[0], keep[1]);
    }
    paint();
  }

  function uvShift() {
    var dl = delayNow();
    return st.aligned && dl.d !== null ? dl.d : 0;
  }
  function makePlots(tic, uv) {
    var plots = P();
    if (!plots) return;
    var home = fullRange();
    if (tic) {
      st.plots.tic = plots.create(st.els.tic, {
        id: 'tic', title: 'TIC（总离子流色谱）', subtitle: polZh(tic.polarity) + (uv ? '' : ' · 文件中没有 UV 曲线'),
        x: {label: '保留时间', unit: 'min', hideTitle: !!uv}, y: {label: 'TIC', unit: tic.unit || ''},
        height: uv ? 140 : 170, series: [{label: 'TIC', x: tic.t, y: tic.y, color: tok('--plot-trace'), width: 1.25, unit: tic.unit}],
        syncKey: SYNC, home: home, fileBase: base('tic'), emptyText: '没有 TIC',
        onClick: function (x, y, e, p) { onPlotClick('ms', x, p); },
        onRangeSelect: function (x0, x1) { onRange('ms', x0, x1); }
      });
    } else {
      st.els.tic.style.display = 'none';
    }
    if (uv) {
      var d = uvShift();
      var x = d ? Array.prototype.map.call(uv.t, function (t) { return t - d; }) : uv.t;
      st.plots.uv = plots.create(st.els.uv, {
        id: 'uv', title: 'UV', subtitle: (uv.name ? uv.name + ' · ' : '') + (d ? '已按时间差 ' + fmtSigned(d) + ' min 对齐到 MS 时间' : '原始 UV 时间'),
        x: {label: '保留时间', unit: 'min'}, y: {label: plots.uvAxisLabel ? plots.uvAxisLabel(uv.unit) : 'UV', unit: uv.unit || '', min0: false},
        height: tic ? 150 : 170, series: [{label: uv.name || 'UV', x: x, y: uv.y, color: tok('--plot-trace'), width: 1.25, unit: uv.unit}],
        syncKey: SYNC, home: home, fileBase: base('uv'), emptyText: '没有 UV',
        onClick: function (x, y, e, p) { onPlotClick('uv', x, p); },
        onRangeSelect: function (x0, x1) { onRange('uv', x0, x1); }
      });
    } else {
      st.els.uv.style.display = 'none';
    }
    applyMode();
  }
  function applyMode() {
    Object.keys(st.plots).forEach(function (k) { if (st.plots[k]) st.plots[k].setRangeMode(st.mode === 'range'); });
    if (st.root) st.root.setAttribute('data-mode', st.mode);
  }

  /** Overlays, hint, status, the range fields and the pair list from the state and the settings. */
  function paint() {
    if (!st.root || !st.els.status) return;
    paintOverlays();
    var m = MODES.find(function (x) { return x.id === st.mode; });
    if (st.els.hint) st.els.hint.textContent = m ? m.hint : '';
    paintStatus();
    paintRange();
    paintPairs();
  }

  function paintOverlays() {
    var w = windowNow(), full = fullRange(), dl = delayNow();
    var wins = [];
    if (w.range && full) {
      wins.push({x0: w.range[0] !== null ? w.range[0] : full[0], x1: w.range[1] !== null ? w.range[1] : full[1],
                 color: tok('--plot-window'), alpha: 0.12, edge: true, label: '处理范围'});
    }
    var pairColor = tok('--plot-cat-1'), pendColor = tok('--plot-cat-2');
    var ticMarks = [], uvMarks = [];
    st.pairs.forEach(function (p, i) {
      ticMarks.push({x: p.ms, label: '配对 ' + (i + 1), color: pairColor, priority: 2});
      uvMarks.push({x: p.uv, label: '配对 ' + (i + 1), color: pairColor, priority: 2});
    });
    if (st.pending && st.pending.ms != null) ticMarks.push({x: st.pending.ms, label: '待配对', color: pendColor, priority: 3});
    if (st.pending && st.pending.uv != null) uvMarks.push({x: st.pending.uv, label: '待配对', color: pendColor, priority: 3});
    if (st.plots.tic) st.plots.tic.setOverlays({windows: wins, markers: ticMarks});
    if (st.plots.uv) {
      // the UV plot's axis: MS time where aligned, else the UV's own time; the window is in MS
      // time (UV time = MS time + delay), so it moves with the delay where that is known
      var d = uvShift(), toUv = st.aligned && dl.d !== null ? 0 : (dl.d !== null ? dl.d : 0);
      st.plots.uv.setOverlays({
        windows: wins.map(function (x) { return Object.assign({}, x, {x0: x.x0 + toUv, x1: x.x1 + toUv}); }),
        markers: uvMarks.map(function (m) { return Object.assign({}, m, {x: m.x - d}); })
      });
    }
  }

  function paintStatus() {
    var el = st.els.status;
    if (!el) return;
    U.clear(el);
    if (st.msg) el.appendChild(h('div', {class: 'notice ' + st.msg.kind}, st.msg.text));
  }

  function numField(id, v, label) {
    var inp = h('input', {type: 'number', step: '0.01', id: id, class: 'num', 'aria-label': label, style: {width: '6.5em'}});
    if (v !== null && v !== undefined) inp.value = String(v);
    return inp;
  }
  function paintRange() {
    var box = st.els.range;
    if (!box) return;
    var f = st.els.rangeF;
    if (!f || f.box !== box) {
      // built once per drawing and then updated in place: rebuilding the fields would take the
      // focus from the field being tabbed to (a change event fires before the focus moves on)
      U.clear(box);
      f = st.els.rangeF = {box: box,
        a: numField('rc-win-start', null, '处理范围起点（min）'),
        b: numField('rc-win-end', null, '处理范围终点（min）'),
        clr: h('button', {type: 'button', class: 'small', id: 'rc-win-clear', title: '去掉本次运行的处理范围，改用方法的分析时间窗（regions.rt_window）'}, '清除'),
        from: h('p', {class: 'hint', id: 'rc-win-from'})};
      f.a.placeholder = '运行开始'; f.b.placeholder = '运行结束';
      var commit = function () { setWindow([num(f.a.value), num(f.b.value)], 'typed'); };
      f.a.addEventListener('change', commit);
      f.b.addEventListener('change', commit);
      f.clr.addEventListener('click', function () { var s = setts(); if (s) s.reset(WIN_KEY); say('已清除本次运行的处理范围。', 'info'); });
      box.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '处理范围'), f.a, '–', f.b, 'min', f.clr,
        helpBtn('runchrom-range', '处理范围')));
      box.appendChild(f.from);
    }
    var w = windowNow(), ok = hasRow(WIN_KEY), active = document.activeElement;
    [[f.a, 0], [f.b, 1]].forEach(function (x) {
      var v = w.range && w.range[x[1]] !== null && w.range[x[1]] !== undefined ? String(w.range[x[1]]) : '';
      if (x[0] !== active) x[0].value = v;   // not rewritten under the cursor
      x[0].disabled = !ok;
    });
    f.clr.disabled = !ok || w.from !== 'run';
    f.from.textContent = !ok ? '选择方法后可设定。'
      : w.from === 'run' ? '本次运行（设置「分析时间窗（本次运行）」）'
      : w.from === 'method' ? '方法的分析时间窗（regions.rt_window）；在此修改只用于本次运行'
      : '未设定：处理整个运行';
  }

  function paintPairs() {
    var box = st.els.pairs;
    if (!box) return;
    U.clear(box);
    var uv = uvTrace(), tic = ticTrace();
    if (!uv || !tic) {
      box.appendChild(h('p', {class: 'hint'}, uv ? '没有 TIC，不能配对。' : '这个运行没有 UV 曲线（可在上方「UV 数据（可选）」另附），不能配对 UV–TIC 峰。'));
      return;
    }
    box.appendChild(h('h3', {class: 'rc-sub'}, 'UV–TIC 峰配对', helpBtn('runchrom-pairs', 'UV–TIC 峰配对')));
    if (st.pairs.length) {
      var tb = h('tbody');
      st.pairs.forEach(function (p, i) {
        var del = h('button', {type: 'button', class: 'small', title: '删除配对 ' + (i + 1), 'aria-label': '删除配对 ' + (i + 1)}, '删除');
        del.addEventListener('click', function () { removePair(i); });
        tb.appendChild(h('tr', {'data-pair': String(i + 1)},
          h('td', null, String(i + 1)), h('td', {class: 'num'}, fmtMin(p.uv)), h('td', {class: 'num'}, fmtMin(p.ms)),
          h('td', {class: 'num'}, fmtSigned(p.uv - p.ms)), h('td', null, del)));
      });
      box.appendChild(h('table', {class: 'grid rc-pair-table', id: 'rc-pair-table'},
        h('thead', null, h('tr', null, h('th', null, '配对'), h('th', null, 'UV 峰 (min)'), h('th', null, 'TIC 峰 (min)'),
          h('th', null, 'UV − TIC (min)'), h('th', null, ''))), tb));
    } else if (!st.pending) {
      box.appendChild(h('p', {class: 'hint'}, st.mode === 'pair' ? '尚无配对：点 UV 上的一个峰，再点 TIC 上同一物质的峰。' : '尚无配对。选「配对 UV–TIC 峰」后在图上点峰。'));
    }
    if (st.pending) {
      var cancel = h('button', {type: 'button', class: 'small', id: 'rc-pending-cancel'}, '取消');
      cancel.addEventListener('click', function () { st.pending = null; say(null); paint(); });
      box.appendChild(h('p', {class: 'small', id: 'rc-pending'},
        st.pending.uv != null ? '待配对：UV 峰 ' + fmtMin(st.pending.uv) + ' min，请再点 TIC 上同一物质的峰。 '
                              : '待配对：TIC 峰 ' + fmtMin(st.pending.ms) + ' min，请再点 UV 上同一物质的峰。 ', cancel));
    }
    var s = pairStats(st.pairs), dl = delayNow();
    if (s) {
      var line = '平均 UV − TIC：' + fmtSigned(s.mean) + ' min（' + s.n + ' 对' +
        (s.n > 1 ? '，范围 ' + fmtSigned(s.min) + ' 至 ' + fmtSigned(s.max) + ' min，标准差 ' + fmtMin(s.sd) + ' min' : '') + '）。' +
        (s.mean < 0 ? 'UV 峰早于 MS 峰（UV 检测池在离子源上游时如此）。' : s.mean > 0 ? 'UV 峰晚于 MS 峰。' : '');
      box.appendChild(h('p', {class: 'small', id: 'rc-pair-mean'}, line));
      if (s.n > 1 && s.max - s.min > SPREAD_WARN_MIN) {
        box.appendChild(h('div', {class: 'notice warn', id: 'rc-pair-spread'},
          '各对的时间差相差 ' + fmtMin(s.max - s.min) + ' min：请检查是否把不同物质的峰配在了一起，或删除可疑的一对。'));
      }
    }
    var applied = s && dl.from === 'setting' && Math.abs(dl.d - round(s.mean, 4)) < 5e-5;
    var apply = h('button', {type: 'button', class: 'small primary', id: 'rc-apply-delay',
                             title: '把平均时间差写入设置「UV 与 MS 的时间差」（saturation.uv_delay_min）'}, '应用为 UV 与 MS 的时间差');
    apply.disabled = !s || !hasRow(DELAY_KEY) || applied;
    apply.addEventListener('click', applyDelay);
    var clear = h('button', {type: 'button', class: 'small', id: 'rc-clear-pairs'}, '清除配对');
    clear.disabled = !st.pairs.length && !st.pending;
    clear.addEventListener('click', function () { clearPairs(); say('已清除配对。', 'info'); });
    box.appendChild(h('div', {class: 'field'}, apply, clear));
    var now = dl.from === 'setting' ? '处理将使用的 UV 与 MS 的时间差：' + fmtSigned(dl.d) + ' min（设置「UV 与 MS 的时间差」' + (applied ? '，即上面配对的平均值' : '') + '）。'
      : dl.from === 'volume' ? '处理将使用的 UV 与 MS 的时间差：' + fmtSigned(dl.d) + ' min，由管路体积 ' + U.fmt(dl.vol, '.1f') + ' µL 与流速 ' + U.fmt(dl.flow, '.3f') + ' mL/min 算出（文件中有流速曲线时以文件的流速为准）。'
      : !hasRow(DELAY_KEY) ? '选择方法后可应用。'
      : dl.vol !== null ? 'UV 与 MS 的时间差未直接给出：处理时由管路体积与文件中的流速计算，没有流速时由运行估计（并给出警告）。'
      : 'UV 与 MS 的时间差未设定：处理时由运行估计（并给出警告）。';
    box.appendChild(h('p', {class: 'hint', id: 'rc-delay-now'}, now));
  }

  // ---------------------------------------------------------------- actions
  function setMode(id) {
    if (!MODES.some(function (m) { return m.id === id; })) return false;
    if (id === 'pair' && !(ticTrace() && uvTrace())) return false;   // needs both traces
    st.mode = id;
    if (id !== 'pair') st.pending = null;
    var segEl = st.root && st.root.querySelector('#rc-mode');
    if (segEl) Array.prototype.forEach.call(segEl.querySelectorAll('button'), function (b) {
      var on = b.getAttribute('data-mode') === id;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    applyMode();
    say(null);
    paint();
    return true;
  }
  function setAligned(on) {
    on = !!on && delayNow().d !== null;
    if (on === st.aligned) return;
    st.aligned = on;
    draw(true);
  }

  /** Set the run's analysis window (cli.rt_window) to [start, end] (min; null: open end). An end
   *  at or beyond the run's first or last point is left open; both open clears the row. */
  function setWindow(r, how) {
    var s = setts();
    if (!s || !hasRow(WIN_KEY)) { say('请先选择方法：处理范围写入方法设置中的「分析时间窗（本次运行）」。', 'warn'); return false; }
    var a = num(r && r[0]), b = num(r && r[1]);
    if (a !== null && b !== null && a > b) {
      if (how === 'typed') { say('处理范围的起点须早于终点。', 'bad'); paintRange(); return false; }
      var t = a; a = b; b = t;
    }
    var full = fullRange();
    if (how !== 'typed' && full) {
      if (a !== null && a <= full[0]) a = null;
      if (b !== null && b >= full[1]) b = null;
    }
    if (a !== null) a = round(a, 3);
    if (b !== null) b = round(b, 3);
    if (a !== null && b !== null && !(b - a >= MIN_WINDOW_MIN)) {
      say('处理范围太短（不到 ' + MIN_WINDOW_MIN + ' min），未更改。', 'warn');
      paintRange();
      return false;
    }
    if (a === null && b === null) s.reset(WIN_KEY);
    else s.set(WIN_KEY, [a, b]);
    say('处理范围：' + (a === null ? '运行开始' : fmtMin(a) + ' min') + ' 至 ' + (b === null ? '运行结束' : fmtMin(b) + ' min') + '（只用于本次运行）。', 'ok');
    return true;
  }
  function onRange(which, x0, x1) {
    // a drag on the UV plot in the UV's own time: back to MS time where the delay is known
    var dl = delayNow(), shift = which === 'uv' && !(st.aligned && dl.d !== null) && dl.d !== null ? dl.d : 0;
    setWindow([Math.min(x0, x1) - shift, Math.max(x0, x1) - shift], 'drag');
  }

  function onPlotClick(which, x, plot) {
    if (st.mode !== 'pair') return;
    var tr = which === 'uv' ? uvTrace() : ticTrace();
    if (!tr) return;
    var raw = which === 'uv' ? x + uvShift() : x;
    var r = plot && plot.getXRange ? plot.getXRange() : null;
    var half = Math.max(0.02, r ? 0.015 * Math.abs(r[1] - r[0]) : 0.1);
    var top = apex(tr.t, tr.y, raw, half);
    if (!top) { say('点击处附近没有数据点。', 'warn'); return; }
    addPoint(which, top.t);
  }
  /** One peak top of a pair: which 'uv' (UV time) or 'ms' (TIC time). */
  function addPoint(which, t) {
    var p = st.pending || {};
    p[which] = round(t, 4);
    if (p.uv != null && p.ms != null) {
      st.pairs.push({uv: p.uv, ms: p.ms, id: ++st.pairSeq});
      st.pending = null;
      say('已加入配对 ' + st.pairs.length + '：UV ' + fmtMin(p.uv) + ' min ↔ TIC ' + fmtMin(p.ms) + ' min，UV − TIC = ' + fmtSigned(p.uv - p.ms) + ' min。', 'ok');
    } else {
      st.pending = p;
      say(null);
    }
    paint();
    bus.emit('runchrom:pairs', {count: st.pairs.length});
  }
  function removePair(i) {
    st.pairs.splice(i, 1);
    say('已删除一对。', 'info');
    paint();
    bus.emit('runchrom:pairs', {count: st.pairs.length});
  }
  function clearPairs() {
    st.pairs = [];
    st.pending = null;
    paint();
    bus.emit('runchrom:pairs', {count: 0});
  }
  function applyDelay() {
    var s = pairStats(st.pairs), set = setts();
    if (!s) return false;
    if (!set || !hasRow(DELAY_KEY)) { say('请先选择方法：时间差写入方法设置中的「UV 与 MS 的时间差」。', 'warn'); return false; }
    var d = round(s.mean, 4);
    set.set(DELAY_KEY, d);
    say('已把 UV 与 MS 的时间差设为 ' + fmtSigned(d) + ' min（' + s.n + ' 对的平均值），处理时使用；设置中可改回方法的值。', 'ok');
    return true;
  }

  // ---------------------------------------------------------------- events
  bus.on('run:opened', function (p) { load(p && p.runInfo); });
  bus.on('settings:changed', function () {
    if (!st.root || st.loading || !st.chroms.length) return;
    // the delay moved under an aligned UV: draw the UV again in the new place
    if (st.aligned && delayNow().d === null) st.aligned = false;
    if (drawnKey() !== st.drawnKey) { draw(true); return; }
    paint();
  });

  function init() {
    st.card = document.getElementById('runchrom-card');
    st.root = document.getElementById('runchrom-root');
    if (S.runInfo) load();
  }

  LCMS.ui.runchrom = {
    init: init,
    state: st,
    load: load,
    apex: apex,
    pairStats: pairStats,
    windowNow: windowNow,
    delayNow: delayNow,
    setMode: setMode,
    setAligned: setAligned,
    setWindow: function (r) { return setWindow(r, 'typed'); },
    /** Add a pair from two peak tops (UV time, TIC time), as two clicks would. */
    addPair: function (uv, ms) { st.pending = null; addPoint('uv', uv); addPoint('ms', ms); return st.pairs.length; },
    pairs: function () { return st.pairs.map(function (p) { return {uv: p.uv, ms: p.ms}; }); },
    removePair: removePair,
    clearPairs: clearPairs,
    applyDelay: applyDelay,
    plots: function () { return st.plots; }
  };

})();

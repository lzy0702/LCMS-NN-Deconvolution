/* lcmsdeconv web page: the 结果对比 page. Results saved here (a slim copy of each: the species
 * as the species table lists them, the method's settings and the run's switches; src/
 * compare_core.js snapshot) are kept in the browser (localStorage lcmsdeconv.web.compare, at
 * most MAX_SETS) and in a comparison file (.compare.json) that can be loaded again. Two or more
 * of them chosen are compared: the settings that differ, how many species each has and shares,
 * and the species side by side (compare_core.js match: the same species by polarity, mass and
 * apex, as a review finds its species in another result), with the amount and mass differences
 * against a reference result; a CSV of that table.
 *
 * 「加入当前结果」 (here and on the 结果 page) adds the result shown; a result already saved (the
 * same method text, settings changed, switches, version and run) is not added twice. A species of
 * the result shown opens in 审阅 from its cell. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;
  var C = window.LCMSCompare;
  var KEY = 'lcmsdeconv.web.compare';
  var MAX_SETS = 12;
  var LABELS = 'ABCDEFGHIJKL';
  var VIEWS = ['all', 'diff', 'some'];

  var st = {
    sets: [],                      // snapshots with {id, label, name, saved_at, key, run, ...}
    chosen: {},                    // id -> false where left out of the comparison
    ref: null,                     // id of the reference result
    opts: {ppm: C.DEFAULTS.ppm, da: C.DEFAULTS.da, rt: C.DEFAULTS.rt},
    view: 'all', minDpct: 1, minDppm: 10,
    stored: true                   // the last write to the browser storage worked
  };
  var root = null;

  // -------------------------------------------------------------- keeping
  (function restore() {
    var raw = U.storage.get(KEY);
    if (!raw) return;
    try {
      var o = JSON.parse(raw);
      if (!o || o.schema !== C.SCHEMA || !Array.isArray(o.sets)) return;
      st.sets = o.sets.filter(validSet).slice(0, MAX_SETS);
      st.chosen = o.chosen && typeof o.chosen === 'object' ? o.chosen : {};
      st.ref = o.ref || null;
      if (o.opts) ['ppm', 'da', 'rt'].forEach(function (k) { if (positive(o.opts[k])) st.opts[k] = o.opts[k]; });
      if (VIEWS.indexOf(o.view) >= 0) st.view = o.view;
      if (positive(o.minDpct) || o.minDpct === 0) st.minDpct = o.minDpct;
      if (positive(o.minDppm) || o.minDppm === 0) st.minDppm = o.minDppm;
    } catch (err) { /* a broken entry: start empty */ }
  })();

  function positive(v) { return typeof v === 'number' && isFinite(v) && v > 0; }
  function validSet(s) {
    return !!s && typeof s === 'object' && typeof s.id === 'string' && Array.isArray(s.species) &&
      s.species.every(function (x) { return x && typeof x === 'object'; });
  }
  function persist() {
    var data = {schema: C.SCHEMA, sets: st.sets, chosen: st.chosen, ref: st.ref, opts: st.opts,
                view: st.view, minDpct: st.minDpct, minDppm: st.minDppm};
    st.stored = U.storage.set(KEY, JSON.stringify(data));
    return st.stored;
  }
  function changed() {
    persist();
    bus.emit('compare:changed', {n: st.sets.length});
    draw();
  }

  // -------------------------------------------------------------- the sets
  function freeLabel() {
    for (var i = 0; i < LABELS.length; i++) {
      var l = LABELS[i];
      if (!st.sets.some(function (s) { return s.label === l; })) return l;
    }
    return '?';
  }
  function byId(id) { return st.sets.find(function (s) { return s.id === id; }) || null; }
  function newId() { return 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }

  /** What tells one result from another: S.resultKey (method text, switches, version, run)
   *  and the settings changed for it (a stand-in engine leaves them out of the method text). */
  function keyOf(b) {
    if (!b) return null;
    var ov = (b.cli && b.cli.overrides) || {};
    var keys = Object.keys(ov).sort();
    return S.resultKey(b) + (keys.length ? ':' + U.hash(JSON.stringify(keys.map(function (k) { return [k, ov[k]]; }))) : '');
  }

  /** A name for the result shown: its method, how many settings were changed, the time. */
  function defaultName(b) {
    var ov = (b.cli && b.cli.overrides) || {};
    var n = Object.keys(ov).length;
    var m = (b.method && b.method.name) || '方法';
    return m + ' · ' + (n ? '改动 ' + n + ' 项设置' : '方法原设置') + ' · ' + U.clock();
  }

  /** Save the result shown; the set (or null, with a toast saying why). */
  function addCurrent(name) {
    var b = S.bundle;
    if (!b) { LCMS.ui.shell.toast('尚无结果：请先处理数据', 'warn'); return null; }
    var key = keyOf(b);
    var dup = st.sets.find(function (s) { return s.key && s.key === key; });
    if (dup) { LCMS.ui.shell.toast('这一结果已在结果对比中（' + dup.label + '：' + dup.name + '）', 'info'); return null; }
    if (st.sets.length >= MAX_SETS) {
      LCMS.ui.shell.toast('结果对比最多保存 ' + MAX_SETS + ' 组结果；请先删除不再需要的', 'warn');
      return null;
    }
    var verdicts = {};
    var dec = (S.review && S.review.decisions) || {};
    Object.keys(dec).forEach(function (id) { if (dec[id] && dec[id].verdict) verdicts[id] = dec[id].verdict; });
    var run = b.run || S.runInfo || {};
    var set = C.snapshot(b, {
      id: newId(), name: name || defaultName(b), saved_at: U.nowIso(), key: key,
      run: {name: run.name || '', file: run.file || '', fingerprint: S.fingerprint || null}, verdicts: verdicts
    });
    set.label = freeLabel();
    st.sets.push(set);
    if (!st.ref || !byId(st.ref)) st.ref = set.id;
    changed();
    LCMS.ui.shell.toast('已加入结果对比：' + set.label + '（' + set.name + '）', 'ok');
    return set;
  }

  function remove(id) {
    st.sets = st.sets.filter(function (s) { return s.id !== id; });
    delete st.chosen[id];
    if (st.ref === id) st.ref = st.sets.length ? st.sets[0].id : null;
    changed();
  }

  function chosenSets() {
    return st.sets.filter(function (s) { return st.chosen[s.id] !== false; });
  }

  /** The comparison of the chosen sets ({sets, res, ref}), or null with fewer than two. */
  function compare() {
    var sets = chosenSets();
    if (sets.length < 2) return null;
    var ref = Math.max(0, sets.findIndex(function (s) { return s.id === st.ref; }));
    var res = C.match(sets, {ppm: st.opts.ppm, da: st.opts.da, rt: st.opts.rt, ref: ref});
    return {sets: sets, res: res, ref: ref};
  }

  /** Whether a group differs: not in every set, or an amount or mass beyond the thresholds. */
  function flags(g, n) {
    var f = {some: g.present < n, pct: [], ppm: []};
    g.members.forEach(function (m, i) {
      f.pct[i] = !!m && i !== g.ref && g.dpct[i] !== null && Math.abs(g.dpct[i]) >= st.minDpct;
      f.ppm[i] = !!m && i !== g.ref && g.dmass_ppm[i] !== null && Math.abs(g.dmass_ppm[i]) >= st.minDppm;
    });
    f.any = f.some || f.pct.some(Boolean) || f.ppm.some(Boolean);
    return f;
  }

  // -------------------------------------------------------------- files
  function save(data, filename, mime) {
    var fn = typeof LCMS.saveFile === 'function' ? LCMS.saveFile : null;
    if (fn) return Promise.resolve(fn(data, filename, mime));
    var a = h('a', {href: URL.createObjectURL(new Blob([data], {type: mime})), download: filename, style: {display: 'none'}});
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
    return Promise.resolve({how: 'download'});
  }
  function baseName() {
    var run = (S.runInfo && S.runInfo.name) || (st.sets[0] && st.sets[0].run && st.sets[0].run.name) || 'results';
    return U.safeName(run);
  }
  function saveFile() {
    if (!st.sets.length) { LCMS.ui.shell.toast('尚无保存的结果', 'warn'); return Promise.resolve(null); }
    var name = baseName() + '.compare.json';
    var text = JSON.stringify({schema: C.SCHEMA, saved_at: U.nowIso(), sets: st.sets}, null, 1);
    return save(text, name, 'application/json').then(function (r) {
      if (r && (r.cancelled || r.saved === false)) return null;
      LCMS.ui.shell.toast('对比文件已保存：' + name, 'ok');
      return name;
    }, function (err) {
      if (err && err.name === 'AbortError') return null;
      LCMS.ui.shell.showError('无法保存对比文件', err);
      return null;
    });
  }

  /** Add the sets of a comparison file (its parsed content); {added, skipped, full}. */
  function importData(o) {
    if (!o || o.schema !== C.SCHEMA || !Array.isArray(o.sets)) {
      throw new Error('不是结果对比文件（应为 ' + C.SCHEMA + '）');
    }
    var out = {added: 0, skipped: 0, full: 0};
    o.sets.forEach(function (s) {
      if (!validSet(s)) { out.skipped++; return; }
      var dup = st.sets.some(function (x) { return x.id === s.id || (s.key && x.key === s.key); });
      if (dup) { out.skipped++; return; }
      if (st.sets.length >= MAX_SETS) { out.full++; return; }
      var copy = JSON.parse(JSON.stringify(s));
      copy.label = freeLabel();
      st.sets.push(copy);
      out.added++;
    });
    if (!st.ref && st.sets.length) st.ref = st.sets[0].id;
    if (out.added) changed();
    return out;
  }
  function loadFile(file) {
    return file.text().then(function (text) {
      var r = importData(JSON.parse(text));
      var msg = '已载入 ' + r.added + ' 组结果';
      if (r.skipped) msg += '；' + r.skipped + ' 组已在对比中或无法读取，未载入';
      if (r.full) msg += '；' + r.full + ' 组超出 ' + MAX_SETS + ' 组的上限，未载入';
      LCMS.ui.shell.toast(msg, r.added ? 'ok' : 'warn');
      return r;
    }).catch(function (err) {
      LCMS.ui.shell.showError('无法载入对比文件', {message_zh: '无法载入对比文件：' + U.errorText(err)});
      return null;
    });
  }

  function csvCell(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'number') return isFinite(v) ? String(Number(v.toPrecision(12))) : '';
    var s = String(v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function exportCsv() {
    var c = compare();
    if (!c) return Promise.resolve(null);
    var labels = c.sets.map(function (s) { return s.label; });
    var groups = c.res.groups.filter(function (g) { return shown(g, c.sets.length); });
    var rows = C.csvRows(c.sets, {groups: groups}, labels);
    var text = '\ufeff' + rows.map(function (r) { return r.map(csvCell).join(','); }).join('\r\n') + '\r\n';
    var name = baseName() + '_结果对比.csv';
    return save(text, name, 'text/csv;charset=utf-8').then(function (r) {
      if (r && (r.cancelled || r.saved === false)) return null;
      LCMS.ui.shell.toast('已导出：' + name + '（' + groups.length + ' 行）', 'ok');
      return name;
    });
  }

  function shown(g, n) {
    if (st.view === 'all') return true;
    var f = flags(g, n);
    return st.view === 'some' ? f.some : f.any;
  }

  // -------------------------------------------------------------- drawing
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    var o = opts || {};
    return H.trigger(id, {label: label, target: o.target || null, small: !!o.small});
  }
  function headRow(head, q) { return q ? h('div', {class: 'head-row'}, head, q) : head; }
  function when(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var two = function (x) { return (x < 10 ? '0' : '') + x; };
    return (d.getMonth() + 1) + '-' + two(d.getDate()) + ' ' + two(d.getHours()) + ':' + two(d.getMinutes());
  }
  function chip(set) { return h('span', {class: 'cmp-label'}, set.label); }

  function setsCard() {
    var add = h('button', {type: 'button', class: 'primary', id: 'cmp-add'}, '加入当前结果');
    add.disabled = !S.bundle;
    add.addEventListener('click', function () { addCurrent(); });
    var inp = h('input', {type: 'file', accept: '.json,application/json', id: 'file-compare', style: {display: 'none'}});
    inp.addEventListener('change', function () {
      var f = inp.files && inp.files[0];
      if (f) loadFile(f);
      inp.value = '';
    });
    var saveBtn = h('button', {type: 'button', id: 'cmp-save'}, '保存对比文件');
    saveBtn.disabled = !st.sets.length;
    saveBtn.addEventListener('click', saveFile);
    var loadBtn = h('button', {type: 'button', id: 'cmp-load'}, '载入对比文件…');
    loadBtn.addEventListener('click', function () { inp.click(); });
    var clear = h('button', {type: 'button', class: 'small', id: 'cmp-clear'}, '全部删除');
    clear.disabled = !st.sets.length;
    clear.addEventListener('click', function () {
      LCMS.ui.shell.ask('删除保存的结果', '从结果对比中删除全部 ' + st.sets.length + ' 组结果？已保存的对比文件不受影响。', '删除', '取消').then(function (yes) {
        if (!yes) return;
        st.sets = []; st.chosen = {}; st.ref = null;
        changed();
      });
    });
    var curKey = keyOf(S.bundle);
    var table = null;
    if (st.sets.length) {
      table = h('table', {class: 'grid cmp-grid cmp-sets', id: 'cmp-sets'},
        h('thead', null, h('tr', null, ['对比', '组', '名称', '数据文件', '方法', '物种', '保存时间', '参照', ''].map(function (t) { return h('th', null, t); }))),
        h('tbody', null, st.sets.map(function (s) {
          var use = h('input', {type: 'checkbox', class: 'cmp-use', 'aria-label': '对比 ' + s.label, dataset: {id: s.id}});
          use.checked = st.chosen[s.id] !== false;
          use.addEventListener('change', function () { st.chosen[s.id] = use.checked; changed(); });
          var name = h('input', {type: 'text', class: 'cmp-name', value: s.name, 'aria-label': s.label + ' 的名称', dataset: {id: s.id}});
          name.addEventListener('change', function () {
            var v = name.value.trim();
            s.name = v || s.name;
            name.value = s.name;
            changed();
          });
          var ref = h('input', {type: 'radio', name: 'cmp-ref', class: 'cmp-ref', 'aria-label': '以 ' + s.label + ' 为参照', dataset: {id: s.id}});
          ref.checked = st.ref === s.id;
          ref.addEventListener('change', function () { if (ref.checked) { st.ref = s.id; changed(); } });
          var del = h('button', {type: 'button', class: 'small link cmp-del', title: '从结果对比中删除 ' + s.label, dataset: {id: s.id}}, '删除');
          del.addEventListener('click', function () { remove(s.id); });
          var run = s.run || {};
          return h('tr', {dataset: {id: s.id}, class: curKey && s.key === curKey ? 'cmp-current' : ''},
            h('td', null, use), h('td', null, chip(s)), h('td', null, name),
            h('td', {title: run.file || ''}, run.name || run.file || '—'),
            h('td', null, (s.method && s.method.name) || '—'),
            h('td', {class: 'num'}, String(s.species.length)),
            h('td', null, when(s.saved_at), curKey && s.key === curKey ? h('span', {class: 'muted small'}, '（当前结果）') : null),
            h('td', null, ref), h('td', null, del));
        })));
    }
    return h('section', {class: 'card help-target', id: 'cmp-sets-card'},
      headRow(h('h2', null, '保存的结果'), helpBtn('cmp-sets', '保存的结果')),
      h('div', {class: 'row'}, add, helpBtn('cmp-add', '加入当前结果'), saveBtn, loadBtn, inp, clear, helpBtn('cmp-file', '对比文件')),
      table || h('p', {class: 'hint', id: 'cmp-empty'}, '尚无保存的结果。处理后点「加入当前结果」（或「结果」页的「加入结果对比」）保存一组；' +
        '改动设置再次处理后再加入，即可对比两组或更多组结果。'),
      st.stored ? null : h('div', {class: 'notice warn', id: 'cmp-store-note'},
        '未能保存到本机浏览器（存储已满或被禁止）：关闭页面后这些结果将不再保留，请用「保存对比文件」保存。'),
      h('p', {class: 'hint'}, '最多 ' + MAX_SETS + ' 组。只保存各物种的质量、保留时间、含量、电荷态和判别级别，以及方法设置，不含谱图和原始数据；' +
        '结果保存在本机浏览器中，也可存为对比文件。'));
  }

  function settingLabel(key) {
    var r = LCMS.ui.settings && LCMS.ui.settings.row ? LCMS.ui.settings.row(key) : null;
    return r && r.label_zh ? r.label_zh : null;
  }

  function settingsCard(c) {
    var diff = C.settingsDiff(c.sets);
    var runs = {};
    c.sets.forEach(function (s) { var r = s.run || {}; runs[r.fingerprint || r.name || ''] = r.name || r.file || '—'; });
    var nRuns = Object.keys(runs).length;
    var body;
    if (!diff.length) {
      body = h('p', {class: 'hint', id: 'cmp-settings-same'}, '所选结果的方法设置和本次运行的选项都相同' +
        (nRuns > 1 ? '（结果来自不同的数据文件）。' : '。'));
    } else {
      body = h('table', {class: 'grid cmp-grid cmp-settings', id: 'cmp-settings'},
        h('thead', null, h('tr', null, h('th', null, '设置'), c.sets.map(function (s) { return h('th', null, chip(s), ' ', s.name); }))),
        h('tbody', null, diff.map(function (d) {
          var lab = settingLabel(d.key);
          return h('tr', {dataset: {key: d.key}},
            h('td', null, lab ? h('span', null, lab, ' ') : null, h('code', {class: 'small'}, d.key)),
            d.values.map(function (v) { return h('td', {class: v === null ? 'muted' : ''}, v === null ? '（无）' : v); }));
        })));
    }
    return h('section', {class: 'card'},
      headRow(h('h2', null, '设置差异 ', h('span', {class: 'muted small'}, diff.length ? diff.length + ' 项' : '')), helpBtn('cmp-settings', '设置差异')),
      nRuns > 1 ? h('div', {class: 'notice warn', id: 'cmp-runs-note'}, '所选结果来自 ' + nRuns + ' 个不同的数据文件：' +
        Object.keys(runs).map(function (k) { return runs[k]; }).join('、') + '。物种按质量和保留时间对应，含量差异也可能来自样品本身。') : null,
      body);
  }

  function overviewCard(c) {
    var n = c.sets.length;
    var t1 = h('table', {class: 'grid cmp-grid', id: 'cmp-overview'},
      h('thead', null, h('tr', null, ['组', '名称', '物种', '各组共有', '仅此组有'].map(function (t) { return h('th', null, t); }))),
      h('tbody', null, c.sets.map(function (s, i) {
        var p = c.res.sets[i];
        return h('tr', {dataset: {id: s.id}}, h('td', null, chip(s)), h('td', null, s.name),
          h('td', {class: 'num'}, String(p.n)), h('td', {class: 'num'}, String(p.shared)), h('td', {class: 'num'}, String(p.only)));
      })));
    var t2 = n > 2 ? h('table', {class: 'grid cmp-grid cmp-overlap', id: 'cmp-overlap'},
      h('thead', null, h('tr', null, h('th', null, ''), c.sets.map(function (s) { return h('th', null, chip(s)); }))),
      h('tbody', null, c.sets.map(function (s, i) {
        return h('tr', null, h('th', null, chip(s)), c.sets.map(function (t, j) {
          return h('td', {class: 'num' + (i === j ? ' muted' : '')}, String(c.res.overlap[i][j]));
        }));
      }))) : null;
    var all = c.res.groups.filter(function (g) { return g.present === n; }).length;
    return h('section', {class: 'card'},
      headRow(h('h2', null, '概览'), helpBtn('cmp-overview', '概览')),
      h('p', {id: 'cmp-overview-text'}, '共 ' + c.res.groups.length + ' 个物种，其中 ' + all + ' 个在所选 ' + n + ' 组结果中都有。'),
      h('div', {class: 'cmp-overview-grid'}, t1, t2 ? h('div', null, h('div', {class: 'muted small'}, '两两共有的物种数（行与列的组）'), t2) : null));
  }

  function numInput(id, value, label, step, onChange) {
    var el = h('input', {type: 'number', id: id, value: String(value), min: '0', step: step, 'aria-label': label, class: 'cmp-num'});
    el.addEventListener('change', function () {
      var v = Number(el.value);
      if (!isFinite(v) || v < 0 || el.value === '') { el.value = String(value); return; }
      onChange(v);
      changed();
    });
    return el;
  }

  function speciesCard(c) {
    var n = c.sets.length;
    var mixed = c.res.groups.some(function (g) { return g.polarity > 0; }) && c.res.groups.some(function (g) { return g.polarity < 0; });
    var curKey = keyOf(S.bundle);
    var tol = h('span', {class: 'fgroup'},
      h('span', {class: 'lbl'}, '对应容差'),
      numInput('cmp-ppm', st.opts.ppm, '质量容差 ppm', 'any', function (v) { if (v > 0) st.opts.ppm = v; }), ' ppm，至少 ',
      numInput('cmp-da', st.opts.da, '质量容差下限 Da', 'any', function (v) { if (v > 0) st.opts.da = v; }), ' Da；RT ',
      numInput('cmp-rt', st.opts.rt, '保留时间容差 min', 'any', function (v) { if (v > 0) st.opts.rt = v; }), ' min',
      helpBtn('cmp-tol', '对应容差'));
    var view = h('select', {id: 'cmp-view', 'aria-label': '显示'},
      h('option', {value: 'all'}, '全部物种'), h('option', {value: 'diff'}, '只看有差异的'),
      h('option', {value: 'some'}, '只看不在全部结果中的'));
    view.value = st.view;
    view.addEventListener('change', function () { st.view = view.value; changed(); });
    var thr = h('span', {class: 'fgroup'},
      h('span', {class: 'lbl'}, '显示'), view, ' 含量差 ≥ ',
      numInput('cmp-dpct', st.minDpct, '含量差阈值（百分点）', 'any', function (v) { st.minDpct = v; }), ' 个百分点，质量差 ≥ ',
      numInput('cmp-dppm', st.minDppm, '质量差阈值 ppm', 'any', function (v) { st.minDppm = v; }), ' ppm',
      helpBtn('cmp-view', '显示与差异阈值'));
    var csv = h('button', {type: 'button', id: 'cmp-csv', class: 'small'}, '导出 CSV');
    csv.addEventListener('click', exportCsv);
    var groups = c.res.groups.filter(function (g) { return shown(g, n); });
    var head = h('tr', null, h('th', null, '#'), mixed ? h('th', null, '极性') : null,
      h('th', null, '质量 (Da)'), h('th', null, 'RT (min)'), h('th', null, '名称'), h('th', null, '出现于'),
      c.sets.map(function (s, i) {
        return h('th', {class: 'cmp-set' + (i === c.ref ? ' cmp-refcol' : ''), title: s.name},
          chip(s), i === c.ref ? h('span', {class: 'muted small'}, ' 参照') : null,
          curKey && s.key === curKey ? h('span', {class: 'muted small'}, ' 当前') : null,
          h('div', {class: 'small muted cmp-setname'}, s.name));
      }));
    var body = h('tbody', null, groups.map(function (g) {
      var gi = c.res.groups.indexOf(g);
      var f = flags(g, n);
      return h('tr', {class: f.some ? 'cmp-partial' : '', dataset: {group: String(gi)}},
        h('td', {class: 'num muted'}, String(gi + 1)),
        mixed ? h('td', null, g.polarity > 0 ? '正' : g.polarity < 0 ? '负' : '') : null,
        h('td', {class: 'num'}, U.fmt(g.mass, ',.2f')), h('td', {class: 'num'}, U.fmt(g.rt, '.2f')),
        h('td', null, g.name || ''), h('td', {class: 'num'}, g.present + '/' + n),
        g.members.map(function (m, i) {
          if (!m) return h('td', {class: 'cmp-miss', title: c.sets[i].label + ' 中没有'}, '—');
          var sub = [];
          if (i !== g.ref) {
            if (g.dpct[i] !== null) sub.push(h('span', {class: f.pct[i] ? 'cmp-chg' : ''}, (g.dpct[i] >= 0 ? '+' : '') + U.fmt(g.dpct[i], '.2f')));
            if (g.dmass_ppm[i] !== null && Math.abs(g.dmass_ppm[i]) >= 0.05) sub.push(h('span', {class: f.ppm[i] ? 'cmp-chg' : ''}, ' Δm ' + (g.dmass_ppm[i] >= 0 ? '+' : '') + U.fmt(g.dmass_ppm[i], '.1f') + ' ppm'));
          }
          var pct = m.pct !== null && m.pct !== undefined ? U.fmt(m.pct, '.2f') + '%' : '—';
          var title = c.sets[i].label + ' #' + m.id + ' · ' + U.fmt(m.mass, ',.4f') + ' Da · RT ' + U.fmt(m.rt, '.3f') +
            (m.charges ? ' · z ' + m.charges : '') + (m.level ? ' · ' + (U.LEVEL_ZH[m.level] || m.level) : '') +
            (m.verdict ? ' · ' + (U.VERDICT_ZH[m.verdict] || m.verdict) : '');
          var main = curKey && c.sets[i].key === curKey && S.species(m.id)
            ? (function () {
              var b = h('button', {type: 'button', class: 'link small cmp-open', dataset: {sid: String(m.id)}, title: '在审阅中打开 #' + m.id}, pct);
              b.addEventListener('click', function () {
                LCMS.bus.emit('species:select', {species_id: m.id});
                LCMS.ui.shell.show('review');
              });
              return b;
            })()
            : h('span', null, pct);
          return h('td', {class: 'cmp-cell' + (i === g.ref ? ' cmp-refcol' : ''), title: title, dataset: {sid: String(m.id)}},
            main, sub.length ? h('div', {class: 'small muted'}, sub) : null);
        }));
    }));
    return h('section', {class: 'card'},
      headRow(h('h2', null, '物种对比 ', h('span', {class: 'muted small', id: 'cmp-count'}, '显示 ' + groups.length + ' / ' + c.res.groups.length)),
        helpBtn('cmp-table', '物种对比')),
      h('div', {class: 'filters cmp-controls'}, tol, thr, h('span', {class: 'fgroup'}, csv, helpBtn('cmp-csv', '导出 CSV'))),
      h('div', {class: 'table-wrap'}, h('table', {class: 'grid cmp-grid cmp-table', id: 'cmp-table'}, h('thead', null, head), body)),
      groups.length ? null : h('p', {class: 'hint'}, '没有符合「显示」条件的物种。'));
  }

  function draw() {
    if (!root) return;
    var keep = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : null;
    U.clear(root);
    root.appendChild(setsCard());
    var c = compare();
    if (!c) {
      if (st.sets.length) root.appendChild(h('p', {class: 'hint', id: 'cmp-need-two'}, '勾选至少两组结果即可对比。'));
    } else {
      root.appendChild(settingsCard(c));
      root.appendChild(overviewCard(c));
      root.appendChild(speciesCard(c));
    }
    if (keep) {
      var el = document.getElementById(keep);
      if (el) el.focus({preventScroll: true});
    }
  }

  function init() {
    root = document.getElementById('compare-root');
    draw();
  }
  bus.on('tab:show', function (p) { if (p && p.name === 'compare') draw(); });
  bus.on('process:done', function () { if (LCMS.ui.shell && LCMS.ui.shell.current === 'compare') draw(); });

  LCMS.ui.compare = {
    init: init, draw: draw, addCurrent: addCurrent, remove: remove, importData: importData,
    saveFile: saveFile, exportCsv: exportCsv, compare: compare,
    sets: function () { return st.sets.slice(); },
    state: function () { return st; },
    MAX_SETS: MAX_SETS
  };
})();

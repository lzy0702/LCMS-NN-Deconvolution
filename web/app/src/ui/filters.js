/* lcmsdeconv web page: display filters of the species table and the review list (never
 * reprocessing). The filter state lives in LCMS.store.filters and is kept per browser. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;
  var root = null;

  var F = LCMS.ui.filters = {
    init: function () {
      root = document.getElementById('results-filters');
      bus.on('process:done', draw);
      bus.on('results:cleared', draw);
      bus.on('filters:changed', function (p) { if (!p || !p.fromBar) draw(); else updateCounts(); });
      bus.on('review:changed', updateCounts);
      bus.on('target:match', updateCounts);
      draw();
    },
    apply: apply,
    primaryPct: primaryPct,
    levelOf: levelOf,
    rowLevels: rowLevels,
    ownBasis: ownBasis,
    codeLevels: codeLevels,
    counts: function () { return apply().counts; },
    isInsource: isInsource,
    batch: batchDialog,
    draw: draw
  };

  // the judgement that marks a candidate in-source fragment (lcmsdeconv.features.insource)
  var INSOURCE = 'INSOURCE_CANDIDATE';
  /** Whether a species row is marked as a candidate in-source fragment (its own species'
   *  judgements, or the row's levels where the bundle gives only those); form rows never. */
  function isInsource(row) {
    if (!row || row.form_row) return false;
    var id = row.species_id;
    var sp = id !== null && id !== undefined ? S.species(id) : null;
    if (sp && (sp.judgements || []).some(function (j) { return j && j.code === INSOURCE; })) return true;
    var own = row.judgement_levels;
    return !!(own && typeof own === 'object' && own[INSOURCE]);
  }
  function anyInsource() {
    var b = S.bundle;
    return !!b && Object.keys(b.species || {}).some(function (k) {
      return (b.species[k].judgements || []).some(function (j) { return j && j.code === INSOURCE; });
    });
  }

  /** The row's primary percent: all forms where the result merged the adduct forms, else the base form. */
  function primaryPct(row) {
    if (!row) return null;
    var merged = S.isMerged();
    var v = merged ? row.percent_merged : row.percent_base;
    if (v === null || v === undefined) v = row.percent_merged !== undefined && row.percent_merged !== null ? row.percent_merged : row.percent;
    return v === undefined ? null : v;
  }

  var levelCache = {bundle: null, map: {}};
  /** code -> the highest level it has anywhere in the bundle (a summary of the run; a row's own
   *  level comes from rowLevels). */
  function codeLevels() {
    var b = S.bundle;
    if (levelCache.bundle === b) return levelCache.map;
    var map = {};
    var add = function (j) {
      if (!j || !j.code) return;
      if (!map[j.code] || (U.LEVEL_RANK[j.level] || 0) > (U.LEVEL_RANK[map[j.code]] || 0)) map[j.code] = j.level;
    };
    if (b) {
      Object.keys(b.species || {}).forEach(function (k) { (b.species[k].judgements || []).forEach(add); });
      (b.run_judgements || []).forEach(add);
    }
    levelCache = {bundle: b, map: map};
    return map;
  }
  /** Whether the table shown is the one the result was processed on (its species' judgements
   *  were read on it). */
  function ownBasis() {
    var b = S.bundle;
    if (!b || !S.basis) return true;
    return S.basis === (b.judgements_basis || (b.merged ? 'merged' : 'base'));
  }
  /** {code: level} of a row's own species, as the reports read them: on the basis processed the
   *  species' judgements (as report/final.py needs_attention), on the other basis the levels
   *  the row carries (judgement_levels, read on that basis). Never the level a code has on
   *  another species. */
  function rowLevels(row) {
    var out = {};
    if (!row) return out;
    var id = row.species_id;
    var sp = id !== null && id !== undefined ? S.species(id) : null;
    var own = row.judgement_levels && typeof row.judgement_levels === 'object' ? row.judgement_levels : null;
    if (own && (row.form_row || !ownBasis() || !sp)) {
      Object.keys(own).forEach(function (c) { out[c] = own[c]; });
      return out;
    }
    if (row.form_row && !own) return out;   // a bundle without the row levels: no level of its own
    (sp && sp.judgements || []).forEach(function (j) {
      if (!j || !j.code) return;
      if (!out[j.code] || (U.LEVEL_RANK[j.level] || 0) > (U.LEVEL_RANK[out[j.code]] || 0)) out[j.code] = j.level;
    });
    return out;
  }
  /** Highest judgement level of a row: 'problem', 'warn', 'info' or ''. */
  function levelOf(row) {
    var best = '', rank = 0;
    var lv = rowLevels(row);
    Object.keys(lv).forEach(function (c) {
      var r = U.LEVEL_RANK[lv[c]] || 0;
      if (r > rank) { rank = r; best = lv[c]; }
    });
    return best;
  }

  function num(v) { return v === null || v === undefined || v === '' ? null : Number(v); }

  function matchedIds() {
    var m = S.match;
    var out = {};
    if (m && m.matches) m.matches.forEach(function (x) { out[String(x.species_id)] = true; });
    return out;
  }

  /** Filter the bundle's rows. Returns {rows, counts}. Adduct-form rows follow their parent row. */
  function apply(rowsIn, filters) {
    var b = S.bundle;
    var rows = rowsIn || (b ? S.rows() : []);
    var f = filters || S.filters;
    var text = (f.text || '').trim().toLowerCase();
    var tnum = text && /^[#]?\d+(\.\d+)?$/.test(text) ? Number(text.replace('#', '')) : null;
    var minPct = num(f.minPct), rtMin = num(f.rtMin), rtMax = num(f.rtMax), mMin = num(f.massMin), mMax = num(f.massMax);
    var target = matchedIds();
    var counts = {rows: rows.length, species: 0, shownSpecies: 0, shownForms: 0, forms: 0,
                  warn: 0, problem: 0, reviewed: 0, warnReviewed: 0, confirmed: 0, rejected: 0, uncertain: 0, unreviewed: 0,
                  target: 0, insource: 0};
    var out = [];
    var parentShown = false;
    rows.forEach(function (row) {
      if (row.form_row) {
        counts.forms++;
        if (parentShown && !f.hideForms) { out.push(row); counts.shownForms++; }
        return;
      }
      counts.species++;
      var id = row.species_id;
      var sp = id !== null && id !== undefined ? S.species(id) : null;
      var d = id !== null && id !== undefined ? S.decision(id) : null;
      var v = d && d.verdict;
      var lvl = levelOf(row);
      if (lvl === 'warn' || lvl === 'problem') counts.warn++;
      if (lvl === 'problem') counts.problem++;
      if (v) { counts.reviewed++; counts[v]++; if (lvl === 'warn' || lvl === 'problem') counts.warnReviewed++; } else counts.unreviewed++;
      if (target[String(id)]) counts.target++;
      var ins = isInsource(row);
      if (ins) counts.insource++;

      var ok = true;
      if (text) {
        var hay = [row.name, '#' + id, String(id), row.annotation, d && d.comment, sp && sp.name].join(' ').toLowerCase();
        var hit = hay.indexOf(text) >= 0;
        if (!hit && tnum !== null) {
          var masses = [row.mass, row.mass_mono, row.mass_average].filter(function (x) { return typeof x === 'number'; });
          hit = masses.some(function (m) { return Math.abs(m - tnum) <= Math.max(1.0, Math.abs(tnum) * 20e-6); }) ||
                (tnum === id);
        }
        ok = ok && hit;
      }
      if (ok && minPct !== null) { var p = primaryPct(row); ok = p !== null && p >= minPct; }
      if (ok && rtMin !== null) ok = typeof row.rt === 'number' && row.rt >= rtMin;
      if (ok && rtMax !== null) ok = typeof row.rt === 'number' && row.rt <= rtMax;
      if (ok && mMin !== null) ok = typeof row.mass === 'number' && row.mass >= mMin;
      if (ok && mMax !== null) ok = typeof row.mass === 'number' && row.mass <= mMax;
      if (ok && f.polarity && f.polarity !== 'all') {
        var pol = sp ? sp.polarity : row.polarity;
        ok = f.polarity === 'positive' ? pol > 0 : pol < 0;
      }
      if (ok && f.level === 'warn') ok = lvl === 'warn' || lvl === 'problem';
      if (ok && f.level === 'problem') ok = lvl === 'problem';
      if (ok && f.verdict && f.verdict !== 'all') ok = f.verdict === 'none' ? !v : v === f.verdict;
      if (ok && f.hideRejected) ok = v !== 'rejected';
      if (ok && f.onlyTarget) ok = !!target[String(id)];
      if (ok && f.insource === 'only') ok = ins;
      if (ok && f.insource === 'hide') ok = !ins;
      parentShown = ok;
      if (ok) { out.push(row); counts.shownSpecies++; }
    });
    return {rows: out, counts: counts};
  }

  // -------------------------------------------------------------- the filter bar
  function setF(patch) {
    S.setFilters(patch, {fromBar: true});
  }

  function numInput(key, ph, label) {
    var el = h('input', {type: 'number', step: 'any', placeholder: ph, 'aria-label': label, id: 'flt-' + key});
    el.value = S.filters[key] === null || S.filters[key] === undefined ? '' : S.filters[key];
    el.addEventListener('input', U.debounce(function () {
      var v = el.value === '' ? null : Number(el.value);
      setF(obj(key, isFinite(v) ? v : null));
    }, 250));
    return el;
  }
  function obj(k, v) { var o = {}; o[k] = v; return o; }
  function sel(key, options, label) {
    var el = h('select', {id: 'flt-' + key, 'aria-label': label});
    options.forEach(function (o) { el.appendChild(h('option', {value: o[0]}, o[1])); });
    el.value = S.filters[key];
    el.addEventListener('change', function () { setF(obj(key, el.value)); });
    return el;
  }
  function sw(key, label, title) {
    var cb = h('input', {type: 'checkbox', id: 'flt-' + key});
    cb.checked = !!S.filters[key];
    cb.addEventListener('change', function () { setF(obj(key, cb.checked)); });
    return h('label', {class: 'switch', title: title || ''}, cb, h('span', {class: 'track'}), label);
  }
  // the "?" of an option: nothing on pages without the help panel (test harness pages)
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    var o = opts || {};
    return H.trigger(id, {label: label, target: o.target || null, small: !!o.small});
  }
  // a switch and its "?" beside it (never inside the label: a click there would toggle it), the
  // two kept on one line
  function swHelp(key, label, title) {
    var lab = sw(key, label, title);
    var q = helpBtn('flt-' + key, label, {target: lab});
    root.appendChild(q ? h('span', {class: 'fgroup'}, lab, q) : lab);
  }

  function draw() {
    if (!root) return;
    U.clear(root);
    var b = S.bundle;
    if (!b) return;
    var search = h('input', {type: 'search', id: 'flt-text', placeholder: '名称、质量、编号或备注', 'aria-label': '搜索'});
    search.value = S.filters.text || '';
    U.onText(search, function () { if (search.value !== (S.filters.text || '')) setF({text: search.value}); }, 200);
    var pols = {};
    Object.keys(b.species || {}).forEach(function (k) { pols[b.species[k].polarity] = true; });
    var bothPol = Object.keys(pols).length > 1;
    var reset = h('button', {type: 'button', class: 'small', id: 'flt-reset'}, '重置筛选');
    reset.addEventListener('click', function () { S.resetFilters(); });
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '搜索'), search, helpBtn('flt-text', '搜索')));
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '含量 ≥'), numInput('minPct', '%', '最低含量 %'), '%',
      helpBtn('flt-minPct', '含量 ≥')));
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, 'RT'), numInput('rtMin', '起', 'RT 起'), '–', numInput('rtMax', '止', 'RT 止'), 'min',
      helpBtn('flt-rt', 'RT 起–止')));
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '质量'), numInput('massMin', '起', '质量 起'), '–', numInput('massMax', '止', '质量 止'), 'Da',
      helpBtn('flt-mass', '质量 起–止')));
    if (bothPol || S.filters.polarity !== 'all') {
      root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '极性'),
        sel('polarity', [['all', '全部'], ['positive', '正离子'], ['negative', '负离子']], '极性'), helpBtn('flt-polarity', '极性')));
    }
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '判别'),
      sel('level', [['any', '全部'], ['warn', '需关注及问题'], ['problem', '仅问题']], '判别意见级别'), helpBtn('flt-level', '判别')));
    root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '审阅'),
      sel('verdict', [['all', '全部'], ['none', '未审阅'], ['confirmed', '确认'], ['rejected', '否决'], ['uncertain', '存疑']], '审阅结论'),
      helpBtn('flt-verdict', '审阅')));
    if (anyInsource() || (S.filters.insource && S.filters.insource !== 'all')) {
      root.appendChild(h('span', {class: 'fgroup'}, h('span', {class: 'lbl'}, '源内碎片'),
        sel('insource', [['all', '全部'], ['only', '只看候选'], ['hide', '隐藏候选']], '源内碎片候选'),
        helpBtn('flt-insource', '源内碎片')));
    }
    swHelp('hideForms', '隐藏加合物形式行', '不显示列在物种下方的加合物形式子行');
    swHelp('onlyTarget', '只看与样品相符', '只显示与「样品信息」理论值相符的物种（需先填写样品信息）');
    swHelp('hideRejected', '隐藏已否决');
    root.appendChild(reset);
    var batch = h('button', {type: 'button', class: 'small', id: 'flt-batch',
                             title: '对当前筛选出的全部物种设定人工结论或计入总量'}, '批量判定…');
    batch.addEventListener('click', function () { batchDialog(); });
    root.appendChild(h('span', {class: 'fgroup'}, batch, helpBtn('flt-batch', '批量判定')));
    root.appendChild(h('span', {class: 'counts', id: 'flt-counts'}));
    updateCounts();
  }

  function updateCounts() {
    var el = document.getElementById('flt-counts');
    if (!el || !S.bundle) return;
    var c = apply().counts;
    el.textContent = '显示 ' + c.shownSpecies + ' / ' + c.species + ' 个物种' +
      (c.forms ? '（另 ' + c.shownForms + ' 行加合物形式）' : '') +
      ' · 需关注 ' + c.warn + ' · 已审 ' + c.reviewed + '/' + c.species;
    var lv = document.getElementById('flt-level');
    if (lv) {
      lv.options[1].textContent = '需关注及问题（' + c.warn + '）';
      lv.options[2].textContent = '仅问题（' + c.problem + '）';
    }
    var vd = document.getElementById('flt-verdict');
    if (vd) {
      vd.options[1].textContent = '未审阅（' + c.unreviewed + '）';
      vd.options[2].textContent = '确认（' + c.confirmed + '）';
      vd.options[3].textContent = '否决（' + c.rejected + '）';
      vd.options[4].textContent = '存疑（' + c.uncertain + '）';
    }
    var tg = document.getElementById('flt-onlyTarget');
    if (tg) tg.disabled = !S.match && !S.filters.onlyTarget;
    var ins = document.getElementById('flt-insource');
    if (ins) {
      ins.options[1].textContent = '只看候选（' + c.insource + '）';
      ins.options[2].textContent = '隐藏候选（' + (c.species - c.insource) + ' 个其他物种）';
    }
    var bt = document.getElementById('flt-batch');
    if (bt) bt.disabled = !c.shownSpecies;
  }

  // -------------------------------------------------------------- batch verdicts
  /** The species ids the filters show now (species rows only, in table order). */
  function shownIds() {
    return apply().rows.filter(function (r) { return !r.form_row && r.species_id !== null && r.species_id !== undefined; })
      .map(function (r) { return r.species_id; });
  }

  /** The dialog 「批量判定」: one verdict and/or 计入总量 for every species the filters show,
   *  those with a verdict of their own skipped unless asked; resolves the count changed (0 when
   *  cancelled). The change is one step of the review: 「撤销」 in the toast puts every species
   *  back as it was. */
  function batchDialog() {
    var ids = shownIds();
    if (!ids.length) return Promise.resolve(0);
    return new Promise(function (resolve) {
      var dlg = document.getElementById('error-dialog');
      U.clear(dlg);
      var vsel = h('select', {id: 'batch-verdict', 'aria-label': '人工结论'},
        h('option', {value: 'keep'}, '不改'), h('option', {value: 'confirmed'}, '确认'),
        h('option', {value: 'rejected'}, '否决'), h('option', {value: 'uncertain'}, '存疑'),
        h('option', {value: 'clear'}, '清除结论（未审）'));
      var isel = h('select', {id: 'batch-include', 'aria-label': '计入总量'},
        h('option', {value: 'keep'}, '不改'), h('option', {value: 'true'}, '计入'),
        h('option', {value: 'false'}, '不计入'), h('option', {value: 'clear'}, '按结论（清除设定）'));
      var skip = h('input', {type: 'checkbox', id: 'batch-skip'});
      skip.checked = true;
      var decided = ids.filter(function (id) { var d = S.decision(id); return d && d.verdict; }).length;
      var go = h('button', {type: 'button', class: 'primary', id: 'batch-apply'}, '应用');
      var no = h('button', {type: 'button'}, '取消');
      var note = h('p', {class: 'muted small', id: 'batch-note'});
      function targets() { return skip.checked ? ids.filter(function (id) { var d = S.decision(id); return !(d && d.verdict); }) : ids; }
      function refresh() {
        var n = targets().length, none = vsel.value === 'keep' && isel.value === 'keep';
        go.textContent = '应用到 ' + n + ' 个物种';
        go.disabled = !n || none;
        note.textContent = none ? '请至少选择一项要设定的内容。' :
          (n ? '' : '筛选出的物种都已有结论；取消勾选「跳过已有结论的物种」才会改动它们。');
      }
      [vsel, isel, skip].forEach(function (el) { el.addEventListener('change', refresh); });
      dlg.appendChild(h('div', {class: 'dialog-body'},
        h('h3', null, '批量判定'),
        h('p', null, '对当前筛选出的 ' + ids.length + ' 个物种（不含加合物形式行）设定：'),
        h('div', {class: 'batch-grid'},
          h('label', {for: 'batch-verdict'}, '人工结论'), vsel,
          h('label', {for: 'batch-include'}, '计入总量'), isel),
        h('label', {class: 'batch-skip'}, skip, ' 跳过已有结论的物种（' + decided + ' 个）'),
        note,
        h('p', {class: 'muted small'}, '应用后可在提示中「撤销」，也可以逐个物种再改。'),
        h('div', {class: 'dialog-actions'}, no, go)));
      refresh();
      function onc() { done(0); }
      function done(n) { dlg.removeEventListener('cancel', onc); if (dlg.open) dlg.close(); resolve(n); }
      go.addEventListener('click', function () {
        var list = targets();
        var patch = {};
        if (vsel.value !== 'keep') patch.verdict = vsel.value === 'clear' ? null : vsel.value;
        if (isel.value !== 'keep') patch.include_in_total = isel.value === 'clear' ? null : isel.value === 'true';
        var undo = S.batchDecide(list, patch);
        var what = [];
        if ('verdict' in patch) what.push(patch.verdict ? U.VERDICT_ZH[patch.verdict] : '清除结论');
        if ('include_in_total' in patch) what.push(patch.include_in_total === null ? '计入总量按结论' : (patch.include_in_total ? '计入总量' : '不计入总量'));
        undoToast('已对 ' + list.length + ' 个物种设定：' + what.join('，'), undo);
        done(list.length);
      });
      no.addEventListener('click', function () { done(0); });
      dlg.addEventListener('cancel', onc);
      dlg.showModal();
      vsel.focus();
    });
  }

  /** A toast with 「撤销」 that restores the decisions a batch replaced (S.batchDecide's undo). */
  function undoToast(text, undo) {
    var box = document.getElementById('toasts');
    if (!box) return;
    var btn = h('button', {type: 'button', class: 'small', id: 'batch-undo'}, '撤销');
    var el = h('div', {class: 'toast info', role: 'status'}, h('span', null, text + '　'), btn);
    btn.addEventListener('click', function () {
      undo();
      if (el.parentNode) el.parentNode.removeChild(el);
      if (LCMS.ui.toast) LCMS.ui.toast('已撤销批量判定', 'info');
    });
    box.appendChild(el);
    setTimeout(function () { el.classList.add('leaving'); }, 11700);
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 12000);
  }
})();

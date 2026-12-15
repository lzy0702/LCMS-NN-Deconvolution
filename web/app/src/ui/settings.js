/* lcmsdeconv web page: the processing settings panel. Rows come from the engine's settings
 * registry (one per method setting, plus the three run switches cli.*); grouped, collapsible,
 * advanced rows behind a switch, each with its help text and a link to the documentation.
 * Changed values are marked and become the overrides sent with 开始处理.
 * The list of ions left out of the TIC (regions.tic_exclude, editor "tic_exclude") is a small
 * table with the row's presets, background-ion suggestions measured on the opened run
 * (LCMS.view.tic op "suggest") and its JSON text; every change of the list sets
 * LCMS.store.ticExclude (its valid entries) and emits tic:exclude-changed
 * {entries, windows(polarity), all, invalid}. Errors the engine reports for the settings
 * (E_METHOD, detail.errors) are shown on their rows, entries of the list on their own lines. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, h = U.h;

  var state = {rows: [], values: {}, invalid: {}, engine: {}, showAdvanced: false, query: '', open: {}};
  var root = null;

  function same(a, b) { return JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b); }
  function isRange(row) {
    if (row.type === 'list') return row.length === 2 && (row.item_type === 'float' || row.item_type === 'int');
    return row.key === 'cli.rt_window' || (Array.isArray(row.value) && row.value.length === 2 &&
      row.value.every(function (x) { return typeof x === 'number'; }));
  }
  // Rows shown elsewhere on the page: the polarity of unmarked scans is chosen with the data file
  // (it is needed to read the file; the engine uses the same choice when processing).
  var SHOWN_ELSEWHERE = {'cli.assume_polarity': true};
  // The run switches the page passes as process() options; any other changed cli.* key goes to
  // the engine among the overrides, where it reads them itself.
  var RUN_OPTION = {'cli.merge_adduct_forms': 1, 'cli.split_isobaric_forms': 1, 'cli.rt_window': 1};
  function changedRows() {
    return state.rows.filter(function (r) { return !same(state.values[r.key], r.value); });
  }

  var settings = LCMS.ui.settings = {
    init: function () { root = document.getElementById('settings-root'); renderEmpty(); },
    /** Show the rows of a method (from LCMS.api.settings). Values start at the method's. */
    render: function (rows) {
      state.rows = (Array.isArray(rows) ? rows : []).filter(function (r) { return !SHOWN_ELSEWHERE[r.key]; });
      state.values = {};
      state.invalid = {};
      state.engine = {};
      tx.panel = '';
      tx.clearArm = false;
      tx.jsonText = null;
      tx.jsonErr = '';
      state.rows.forEach(function (r) { state.values[r.key] = r.value === undefined ? null : r.value; });
      if (ticRow()) validateTic();
      draw();
      emit();
      publishTic(true);
    },
    /** Empty the settings; `text` replaces the default hint (e.g. while a method is read). */
    clear: function (text) {
      state.rows = []; state.values = {}; state.invalid = {}; state.engine = {};
      renderEmpty(text);
      publishTic(true);
    },
    rows: function () { return state.rows; },
    values: function () { return Object.assign({}, state.values); },
    /** Method settings that differ from the method: {"dotted.path": value}. */
    getOverrides: function () {
      var out = {};
      changedRows().forEach(function (r) {
        if (!RUN_OPTION[r.key]) out[r.key] = state.values[r.key];
      });
      return out;
    },
    /** The run switches that are command-line options, only where changed. */
    getRunOptions: function () {
      var out = {};
      changedRows().forEach(function (r) {
        var v = state.values[r.key];
        if (r.key === 'cli.merge_adduct_forms') out.mergeAdductForms = v === null ? null : !!v;
        else if (r.key === 'cli.split_isobaric_forms') out.splitIsobaricForms = v === null ? null : !!v;
        else if (r.key === 'cli.rt_window') out.rtWindow = v;
      });
      return out;
    },
    changed: function () {
      return changedRows().map(function (r) {
        return {key: r.key, label_zh: r.label_zh, group_zh: r.group_zh, from: r.value, to: state.values[r.key]};
      });
    },
    invalid: function () { return Object.keys(state.invalid); },
    /** Put back the method's values (one key, or all). */
    reset: function (key) {
      state.rows.forEach(function (r) {
        if (!key || r.key === key) {
          state.values[r.key] = r.value; delete state.invalid[r.key]; delete state.engine[r.key];
          if (isTic(r)) validateTic();
        }
      });
      draw();
      emit();
      publishTic();
    },
    set: function (key, value) {
      if (!(key in state.values)) return false;
      state.values[key] = value;
      delete state.engine[key];
      if (key === TIC_KEY) validateTic();
      draw();
      emit();
      if (key === TIC_KEY) publishTic();
      return true;
    },

    /** Show the errors of a rejected process() (E_METHOD: detail.errors [{key, message_zh,
     *  message_en}]) on their rows; regions.tic_exclude's "第 N 条" on that entry's line.
     *  Returns how many were placed on a row. */
    showEngineErrors: function (err) {
      var list = err && err.detail && Array.isArray(err.detail.errors) ? err.detail.errors : [];
      state.engine = {};
      var placed = 0, first = null;
      list.forEach(function (e) {
        var row = e && state.rows.find(function (r) { return r.key === e.key; });
        if (!row) return;
        var zh = String(e.message_zh || e.message || ''), en = String(e.message_en || e.message || '');
        var m = /第\s*(\d+)\s*条/.exec(zh);
        (state.engine[row.key] = state.engine[row.key] || []).push({zh: zh, en: en, index: m ? Number(m[1]) - 1 : null});
        state.open['group:' + (row.group_zh || '其他')] = true;
        if (row.advanced) state.showAdvanced = true;
        placed++;
        if (!first) first = row.key;
      });
      draw();
      var el = first && root && root.querySelector('.set-row[data-key="' + CSS.escape(first) + '"]');
      if (el && el.scrollIntoView) el.scrollIntoView({block: 'nearest'});
      return placed;
    },
    clearEngineErrors: function () {
      if (!Object.keys(state.engine).length) return;
      state.engine = {};
      draw();
    },
    /** The rows' errors from the engine: {key: [{zh, en, index}]}. */
    engineErrors: function () { return JSON.parse(JSON.stringify(state.engine)); },

    /** regions.tic_exclude: the list as it stands (every entry, valid or not). */
    ticExclude: function () { return ticList().map(function (e) { return Object.assign({}, e); }); },
    setTicExclude: function (list) { return settings.set(TIC_KEY, Array.isArray(list) ? list : []); },
    /** Add entries to regions.tic_exclude (presets, suggestions, the viewer's 「从 TIC 中排除此离子」).
     *  An entry is left out where the list already holds it (same m/z within 0.001, the same
     *  polarity), or with opts.covered where its m/z already lies in the list's windows.
     *  -> {ok, added, skipped, full, index (1-based, first added), reason_zh} */
    addTicExclude: function (entries, opts) { return addTic(entries, opts || {}); },
    /** Run the background-ion search on the opened run and show it under the list. */
    suggestTic: function () { tx.panel = 'suggest'; paintPanel(); return runSuggest(); },
    /** The preset of the row whose ion lies at mz (± tolDa, default 0.05) for polarity, or null. */
    ticPresetFor: function (mz, polarity, tolDa) { return presetFor(mz, polarity, tolDa); }
  };

  function emit() {
    bus.emit('settings:changed', {count: changedRows().length, invalid: Object.keys(state.invalid).length});
  }

  function renderEmpty(text) {
    if (!root) return;
    U.clear(root).appendChild(h('p', {class: 'hint'}, text || '选择方法后在此显示处理设置。'));
  }

  function display(row, v) {
    if (isTic(row)) return Array.isArray(v) && v.length ? v.length + ' 条' : '空（不排除）';
    if (v === null || v === undefined) return '（未设）';
    if (row.type === 'bool') return v ? '是' : '否';
    if (row.type === 'choice' && Array.isArray(row.choices)) {
      var c = row.choices.find(function (x) { return same(x.value, v); });
      if (c) return c.label_zh || String(c.value);
    }
    if (Array.isArray(v)) return v.map(function (x) { return x === null ? 'null' : x; }).join(isRange(row) ? '–' : ', ');
    return String(v) + (row.unit ? ' ' + row.unit : '');
  }

  function control(row) {
    var key = row.key, v = state.values[key];
    if (isTic(row)) return ticEditor(row);
    var set = function (nv, invalidText) {
      if (invalidText) state.invalid[key] = invalidText; else delete state.invalid[key];
      delete state.engine[key];
      state.values[key] = nv;
      refreshRow(key);
      emit();
    };
    var id = 'set-' + key.replace(/[^a-z0-9]+/gi, '-');
    if (row.type === 'bool') {
      var cb = h('input', {type: 'checkbox', id: id});
      cb.checked = !!v;
      cb.addEventListener('change', function () { set(cb.checked); });
      return h('label', {class: 'switch'}, cb, h('span', {class: 'track'}), h('span', null, cb.checked ? '开' : '关'));
    }
    if (row.type === 'choice') {
      var sel = h('select', {id: id});
      var choices = row.choices || [];
      var found = false;
      choices.forEach(function (c, i) {
        var o = h('option', {value: String(i)}, c.label_zh || String(c.value));
        if (same(c.value, v)) { o.selected = true; found = true; }
        sel.appendChild(o);
      });
      if (!found) {
        var o = h('option', {value: '-1'}, display(row, v));
        o.selected = true;
        sel.insertBefore(o, sel.firstChild);
      }
      sel.addEventListener('change', function () {
        var i = Number(sel.value);
        set(i >= 0 ? choices[i].value : row.value);
      });
      return sel;
    }
    if (isRange(row)) {
      var rtw = /rt_window/.test(row.key);
      var isInt = row.item_type === 'int';
      // an open end is allowed where the registry says so (the run's analysis window: "either end")
      var openEnds = row.item_nullable === true || (row.item_nullable === undefined && rtw);
      var step = isInt ? '1' : 'any';
      var a = h('input', {type: 'number', step: step, class: 'narrow', id: id, placeholder: '起', title: openEnds ? '可留空' : null});
      var b = h('input', {type: 'number', step: step, class: 'narrow', placeholder: '止', title: openEnds ? '可留空' : null, 'aria-label': row.label_zh + ' 止'});
      if (Array.isArray(v)) { a.value = v[0] === null ? '' : v[0]; b.value = v[1] === null ? '' : v[1]; }
      var onr = function () {
        var ea = a.value === '', eb = b.value === '';
        var x = ea ? null : Number(a.value), y = eb ? null : Number(b.value);
        var bad = '';
        if (ea && eb) {
          a.classList.remove('bad'); b.classList.remove('bad');
          if (row.nullable === false) return set(openEnds ? [null, null] : row.value, openEnds ? '' : '需要两个值');
          return set(row.nullable || rtw ? null : [null, null]);
        }
        if ((ea || eb) && !openEnds) bad = '两个值都要填写' + (row.nullable ? '（或都留空）' : '');
        else if ((x !== null && !isFinite(x)) || (y !== null && !isFinite(y))) bad = '不是数字';
        else if (isInt && ((x !== null && Math.round(x) !== x) || (y !== null && Math.round(y) !== y))) bad = '需要整数';
        else if (row.item_min !== undefined && row.item_min !== null && [x, y].some(function (t) { return t !== null && t < row.item_min; })) bad = '不能小于 ' + row.item_min;
        else if (row.item_max !== undefined && row.item_max !== null && [x, y].some(function (t) { return t !== null && t > row.item_max; })) bad = '不能大于 ' + row.item_max;
        else if (x !== null && y !== null && x >= y) bad = '起点须小于终点';
        a.classList.toggle('bad', !!bad); b.classList.toggle('bad', !!bad);
        set([x, y], bad);
      };
      a.addEventListener('change', onr);
      b.addEventListener('change', onr);
      return h('span', {class: 'row'}, a, '–', b, row.unit || rtw ? h('span', {class: 'muted'}, row.unit || 'min') : null,
               rtw ? h('span', {class: 'hint'}, '留空 = 整个运行；可只填一端') : openEnds ? h('span', {class: 'hint'}, '任一端可留空') : null);
    }
    if (row.type === 'int' || row.type === 'float') {
      var n = h('input', {type: 'number', id: id, step: row.type === 'int' ? '1' : 'any'});
      if (row.min !== undefined && row.min !== null) n.min = row.min;
      if (row.max !== undefined && row.max !== null) n.max = row.max;
      n.value = v === null || v === undefined ? '' : v;
      n.addEventListener('change', function () {
        if (n.value === '') {
          n.classList.toggle('bad', row.nullable === false);
          return set(null, row.nullable === false ? '需要一个值' : '');
        }
        var x = Number(n.value);
        var bad = !isFinite(x) ? '不是数字'
          : row.type === 'int' && Math.round(x) !== x ? '需要整数'
            : row.min !== undefined && row.min !== null && x < row.min ? '不能小于 ' + row.min
              : row.max !== undefined && row.max !== null && x > row.max ? '不能大于 ' + row.max : '';
        n.classList.toggle('bad', !!bad);
        n.title = bad;
        set(x, bad);
      });
      return h('span', {class: 'row'}, n, row.unit ? h('span', {class: 'muted'}, row.unit) : null);
    }
    if (row.type === 'json') {
      var ta = h('textarea', {id: id, rows: 2, class: 'mono', spellcheck: 'false', style: {width: '100%'}});
      ta.value = v === null || v === undefined ? '' : JSON.stringify(v);
      ta.addEventListener('change', function () {
        var txt = ta.value.trim();
        if (!txt) { ta.classList.remove('bad'); return set(row.nullable === false ? row.value : null); }
        try { var val = JSON.parse(txt); ta.classList.remove('bad'); set(val); }
        catch (err) { ta.classList.add('bad'); set(txt, '不是有效的 JSON：' + err.message); }
      });
      return h('span', {class: 'row', style: {flex: '1 1 auto'}}, ta);
    }
    // text (a list shows comma-separated and is read back as a list)
    var listy = row.type === 'list' || Array.isArray(row.value) || Array.isArray(v);
    var t = h('input', {type: 'text', id: id});
    t.value = v === null || v === undefined ? '' : Array.isArray(v) ? v.map(function (x) { return x === null ? 'null' : x; }).join(', ') : String(v);
    var item = function (x) {
      if (x === 'null' || x === 'None') return null;
      if (row.item_type === 'str') return x;
      var n = Number(x);
      return /^[-+]?(\d|\.\d)/.test(x) && isFinite(n) ? n : x;
    };
    t.addEventListener('change', function () {
      var s = t.value.trim();
      if (!s) return set(listy ? (row.nullable && row.value === null ? null : []) : (row.nullable === false ? '' : null));
      if (!listy) return set(s);
      var items = s.split(/\s*[,，;；]\s*/).filter(function (x) { return x !== ''; }).map(item);
      var bad = (row.item_type === 'int' || row.item_type === 'float') && items.some(function (x) {
        return x !== null && (typeof x !== 'number' || (row.item_type === 'int' && Math.round(x) !== x));
      }) ? (row.item_type === 'int' ? '每一项都须是整数' : '每一项都须是数字') : '';
      if (!bad && row.length && items.length !== row.length) bad = '需要 ' + row.length + ' 项';
      t.classList.toggle('bad', !!bad);
      set(items, bad);
    });
    return h('span', {class: 'row', style: {flex: '1 1 auto'}}, t, row.unit ? h('span', {class: 'muted'}, row.unit) : null);
  }

  function labelEl(row, changed) {
    return h('label', {class: 'set-label', for: 'set-' + row.key.replace(/[^a-z0-9]+/gi, '-'), title: row.help_zh || ''},
      changed ? h('span', {class: 'dot', title: '已修改（方法中为 ' + display(row, row.value) + '）'}, '●') : null,
      row.label_zh || row.key,
      row.advanced ? h('span', {class: 'adv'}, '高级') : null);
  }
  function metaEl(row, changed, q) {
    var resetBtn = changed ? h('button', {type: 'button', class: 'small', title: '恢复为方法中的值：' + display(row, row.value)}, '恢复') : null;
    if (resetBtn) resetBtn.addEventListener('click', function () { settings.reset(row.key); });
    return h('div', {class: 'set-meta'}, resetBtn, q,
      row.doc ? h('a', {href: '#doc:' + row.doc, dataset: {doc: row.doc}, class: 'small', title: '打开说明文档'}, '说明') : null);
  }
  // under the control: the value's own fault, then what the engine said about the row
  function notesEl(row) {
    var box = h('div', {class: 'set-notes'});
    if (state.invalid[row.key] && !isTic(row)) box.appendChild(h('span', {class: 'error-text small'}, state.invalid[row.key]));
    (state.engine[row.key] || []).forEach(function (e) {
      if (isTic(row) && e.index !== null) return;   // on the entry's own line
      box.appendChild(errLine({zh: tidy(e.zh), en: e.en, engine: true}));
    });
    return box.firstChild ? box : null;
  }
  function errLine(e) {
    return h('div', {class: 'error-text small set-err'}, (e.engine ? '处理程序：' : '') + e.zh,
      e.en && e.en !== e.zh ? h('span', {class: 'faint tx-en'}, ' (' + e.en + ')') : null);
  }
  function tidy(zh) { return String(zh || '').replace(/^[a-z_.]+[：:]\s*/i, ''); }

  function rowEl(row) {
    var changed = !same(state.values[row.key], row.value);
    var helpId = 'help-' + row.key.replace(/[^a-z0-9]+/gi, '-');
    var help = h('div', {class: 'set-help', id: helpId, hidden: !state.open[row.key]},
      row.help_zh || '（暂无说明）',
      h('div', {class: 'faint mono'}, row.key +
        (row.default !== undefined && !same(row.default, row.value) ? '  · 程序默认值 default: ' + display(row, row.default) : '')));
    var q = h('button', {type: 'button', class: 'qbtn', title: '显示/隐藏说明', 'aria-expanded': state.open[row.key] ? 'true' : 'false',
                         'aria-controls': helpId}, '?');
    q.addEventListener('click', function () {
      state.open[row.key] = !state.open[row.key];
      help.hidden = !state.open[row.key];
      q.setAttribute('aria-expanded', state.open[row.key] ? 'true' : 'false');
    });
    var el = h('div', {class: 'set-row' + (changed ? ' changed' : '') + (isTic(row) ? ' tx-row' : '') +
                         (state.engine[row.key] ? ' engine-bad' : ''), dataset: {key: row.key}},
      labelEl(row, changed),
      h('div', {class: 'set-ctl'}, control(row), notesEl(row)),
      metaEl(row, changed, q),
      help);
    el._q = q;
    return el;
  }
  // the row's marks (changed dot, 恢复, its notes) after an edit that keeps the control
  function updateRowChrome(key) {
    var el = root && root.querySelector('.set-row[data-key="' + CSS.escape(key) + '"]');
    var row = state.rows.find(function (r) { return r.key === key; });
    if (!el || !row) return;
    var changed = !same(state.values[key], row.value);
    el.classList.toggle('changed', changed);
    el.classList.toggle('engine-bad', !!state.engine[key]);
    var lab = el.querySelector(':scope > .set-label'), meta = el.querySelector(':scope > .set-meta');
    if (lab) el.replaceChild(labelEl(row, changed), lab);
    if (meta) el.replaceChild(metaEl(row, changed, el._q), meta);
    var ctl = el.querySelector(':scope > .set-ctl');
    var old = ctl && ctl.querySelector(':scope > .set-notes');
    var notes = notesEl(row);
    if (old) ctl.removeChild(old);
    if (notes && ctl) ctl.appendChild(notes);
    updateHead();
  }

  function refreshRow(key) {
    var old = root && root.querySelector('.set-row[data-key="' + CSS.escape(key) + '"]');
    var row = state.rows.find(function (r) { return r.key === key; });
    if (!old || !row) return draw();
    var focusId = document.activeElement && document.activeElement.id;
    var el = rowEl(row);
    old.parentNode.replaceChild(el, old);
    updateHead();
    if (focusId) { var f = document.getElementById(focusId); if (f) f.focus(); }
  }

  function updateHead() {
    var c = changedRows().length;
    var el = root && root.querySelector('.set-count');
    if (el) {
      el.textContent = c ? '已修改 ' + c + ' 项' : '与方法相同';
      el.className = 'set-count chip ' + (c ? 'chip-warn' : '');
    }
    var rb = root && root.querySelector('.set-reset-all');
    if (rb) rb.disabled = !c;
    var list = root && root.querySelector('.set-changed-list');
    if (list) {
      list.textContent = changedRows().map(function (r) {
        return (r.label_zh || r.key) + '：' + display(r, r.value) + ' → ' + display(r, state.values[r.key]);
      }).join('； ');
    }
  }

  // The head (count, reset, advanced switch, search box) is built once per method and kept: only
  // the rows below it are drawn again, so the search box keeps its focus and an input method's
  // composition (pinyin) is not cut off.
  var head = null;
  function buildHead() {
    var adv = h('input', {type: 'checkbox', id: 'set-show-advanced'});
    adv.addEventListener('change', function () { state.showAdvanced = adv.checked; draw(); });
    var search = h('input', {type: 'search', id: 'set-search', placeholder: '查找设置…', 'aria-label': '查找设置'});
    U.onText(search, function () {
      var q = search.value.trim();
      if (q === state.query) return;
      state.query = q;
      draw();
    }, 200);
    var resetAll = h('button', {type: 'button', class: 'small set-reset-all'}, '全部恢复为方法值');
    resetAll.addEventListener('click', function () { settings.reset(); });
    var bar = h('div', {class: 'settings-head'},
      h('span', {class: 'set-count chip'}), resetAll,
      h('label', {class: 'switch'}, adv, h('span', {class: 'track'}), '显示高级设置'),
      search);
    var list = h('div', {class: 'hint set-changed-list'});
    root.appendChild(bar);
    root.appendChild(list);
    head = {bar: bar, list: list, adv: adv, search: search};
  }

  function draw() {
    if (!root) return;
    if (!state.rows.length) { head = null; return renderEmpty(); }
    if (!head || !root.contains(head.bar)) { U.clear(root); buildHead(); }
    else { while (head.list.nextSibling) root.removeChild(head.list.nextSibling); }
    head.adv.checked = state.showAdvanced;
    if (document.activeElement !== head.search && head.search.value.trim() !== state.query) head.search.value = state.query;

    var q = state.query.toLowerCase();
    var groups = [];
    var byName = {};
    var hiddenAdv = 0;
    state.rows.forEach(function (r) {
      var matches = !q || (r.label_zh || '').toLowerCase().indexOf(q) >= 0 || r.key.toLowerCase().indexOf(q) >= 0 ||
        (r.help_zh || '').toLowerCase().indexOf(q) >= 0;
      if (!matches) return;
      var changed = !same(state.values[r.key], r.value);
      if (r.advanced && !state.showAdvanced && !changed && !q) { hiddenAdv++; return; }
      var g = r.group_zh || '其他';
      if (!byName[g]) { byName[g] = []; groups.push(g); }
      byName[g].push(r);
    });
    groups.forEach(function (g, i) {
      var det = h('details', {class: 'set-group'});
      var nChanged = byName[g].filter(function (r) { return !same(state.values[r.key], r.value); }).length;
      det.open = state.open['group:' + g] !== undefined ? state.open['group:' + g] : (i === 0 || !!q);
      det.addEventListener('toggle', function () { state.open['group:' + g] = det.open; });
      det.appendChild(h('summary', null, g, h('span', {class: 'muted small'}, byName[g].length + ' 项'),
        nChanged ? h('span', {class: 'chip chip-warn'}, '已改 ' + nChanged) : null));
      byName[g].forEach(function (r) { det.appendChild(rowEl(r)); });
      root.appendChild(det);
    });
    if (!groups.length && q) root.appendChild(h('p', {class: 'hint'}, '没有符合「' + state.query + '」的设置。'));
    else if (!groups.length) root.appendChild(h('p', {class: 'hint'}, '本方法的 ' + hiddenAdv + ' 项设置都属于高级设置；一般无需改动，打开「显示高级设置」可查看和修改。'));
    else if (hiddenAdv) root.appendChild(h('p', {class: 'hint'}, '另有 ' + hiddenAdv + ' 项高级设置未显示（打开「显示高级设置」）。'));
    updateHead();
  }
})();

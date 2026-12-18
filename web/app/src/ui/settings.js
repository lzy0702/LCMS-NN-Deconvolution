/* lcmsdeconv web page: the processing settings panel. Rows come from the engine's settings
 * registry (one per method setting, plus the three run switches cli.*); grouped, collapsible,
 * advanced rows behind a switch, each with a "?" that shows its explanation in the option help
 * panel (ui/helppanel.js: help text, key, current, method and default values, type, range,
 * documentation excerpt) and a link to the documentation.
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

  // rows: the rows shown; allRows: also those shown elsewhere on the page (their help);
  // open: the groups' open state ('group:<name>')
  var state = {rows: [], allRows: [], values: {}, invalid: {}, engine: {}, showAdvanced: false, query: '', open: {}};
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
      state.allRows = Array.isArray(rows) ? rows.slice() : [];
      state.rows = state.allRows.filter(function (r) { return !SHOWN_ELSEWHERE[r.key]; });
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
      state.rows = []; state.allRows = []; state.values = {}; state.invalid = {}; state.engine = {};
      renderEmpty(text);
      publishTic(true);
    },
    rows: function () { return state.rows; },
    /** The row of `key` (also a row shown elsewhere on the page, e.g. cli.assume_polarity), or null. */
    row: function (key) { return state.allRows.find(function (r) { return r.key === key; }) || null; },
    values: function () { return Object.assign({}, state.values); },
    /** The value of `key` as it stands (the method's for a row not in this form); undefined without the row. */
    value: function (key) {
      if (key in state.values) return state.values[key];
      var r = settings.row(key);
      return r ? r.value : undefined;
    },
    /** A value of `row` as the form shows it (choice labels, 是/否, units, ranges). */
    display: function (row, v) { return display(row, v); },
    /** The row's name for its "?" and the help panel: its label, with its group where another
     *  row has the same label (峰宽 of the UV, TIC and dEIC integration: 峰宽（积分 · TIC）). */
    helpLabel: function (row) { return helpLabel(row); },
    /** Whether `key` differs from the method's value. */
    isChanged: function (key) {
      var r = state.rows.find(function (x) { return x.key === key; });
      return !!r && !same(state.values[key], r.value);
    },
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
    // a choice may name the empty value too (e.g. 按方法 of the run switches)
    if (row.type === 'choice' && Array.isArray(row.choices)) {
      var c = row.choices.find(function (x) { return same(x.value, v === undefined ? null : v); });
      if (c) return c.label_zh || String(c.value);
    }
    if (v === null || v === undefined) return '（未设）';
    if (row.type === 'bool') return v ? '是' : '否';
    if (Array.isArray(v)) {
      if (!v.length) return '（无）';
      var none = function (x) { return x === null || x === undefined || x === ''; };
      // a range with one end left open: from or up to the other end
      if (isRange(row) && v.length === 2 && (none(v[0]) || none(v[1]))) {
        if (none(v[0]) && none(v[1])) return '（未设）';
        return none(v[1]) ? '≥ ' + v[0] : '≤ ' + v[1];
      }
      return v.map(function (x) { return none(x) ? '（空）' : x; }).join(isRange(row) ? '–' : ', ');
    }
    return String(v) + (row.unit ? ' ' + row.unit : '');
  }
  function helpLabel(row) {
    var name = row.label_zh || row.key;
    var twin = state.allRows.some(function (r) { return r !== row && r.key !== row.key && (r.label_zh || r.key) === name; });
    return twin && row.group_zh ? name + '（' + row.group_zh + '）' : name;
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
    if (row.editor === 'additives') return additivesEditor(row, v, set, id);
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
      return row.key === MODEL_KEY ? modelControl(row, sel) : sel;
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

  // deconvolution.adducts.additives: a box per additive, grouped by role, and a text field for
  // reagents of the method's own ("NAME=FORMULA", comma-separated); the value is the boxes ticked
  // (in the list's order) then the field's entries
  function additivesEditor(row, v, set, id) {
    var choices = row.additive_choices || [], roles = row.roles || {};
    var known = {};
    choices.forEach(function (c) { known[c.value] = true; });
    var cur = Array.isArray(v) ? v : [];
    var boxes = [];
    var other = h('input', {type: 'text', id: id + '-other', placeholder: '其他：名称=化学式，逗号分隔（如 TEHA=C8H19N）',
                            'aria-label': '列表以外的添加剂'});
    other.value = cur.filter(function (x) { return !known[x]; }).join(', ');
    // the row is drawn again on each change: keep the mark on a field still in error
    if (state.invalid[row.key]) { other.classList.add('bad'); other.setAttribute('aria-invalid', 'true'); }
    var read = function () {
      var picked = boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.dataset.additive; });
      var extra = other.value.trim() ? other.value.trim().split(/\s*[,，;；]\s*/).filter(function (x) { return x !== ''; }) : [];
      var bad = extra.filter(function (x) { return !/^([A-Za-z][A-Za-z0-9_.+-]{0,31}\s*=\s*)?[A-Za-z0-9()]+$/.test(x); });
      other.classList.toggle('bad', bad.length > 0);
      set(picked.concat(extra), bad.length ? '写成「名称=化学式」：' + bad.join('、') : '');
    };
    var groups = Object.keys(roles).map(function (role) {
      var mine = choices.filter(function (c) { return c.role === role; });
      if (!mine.length) return null;
      return h('div', {class: 'add-role'}, h('span', {class: 'add-role-name muted small'}, roles[role]),
        h('span', {class: 'add-boxes'}, mine.map(function (c) {
          var cb = h('input', {type: 'checkbox', id: boxes.length ? null : id, dataset: {additive: c.value}});
          cb.checked = cur.indexOf(c.value) >= 0;
          cb.addEventListener('change', read);
          boxes.push(cb);
          return h('label', {class: 'add-box', title: c.formula || ''}, cb, h('span', null, c.label_zh || c.value));
        })));
    });
    other.addEventListener('change', read);
    return h('div', {class: 'add-ed', id: id + '-ed', role: 'group', 'aria-label': row.label_zh || row.key},
      groups, h('div', {class: 'add-role'}, h('span', {class: 'add-role-name muted small'}, '其他'), other),
      h('div', {class: 'hint small'}, cur.length ? '已选 ' + cur.length + ' 种：只用所选添加剂的加合物与杂质谱。'
        : '未选：按「流动相（加合物）模式」的加合物。'));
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
      row.doc ? h('a', {href: '#doc:' + row.doc, dataset: {doc: row.doc}, class: 'small', title: '在「说明」页打开这一项所在的一节'}, '文档') : null);
  }
  // ------------------------------------------------------------------ the charge reader
  // deconvolution.model: besides its list (the comb's latest versions and the networks), a comb
  // version's profile file or a network (.onnx with its .json) loaded from files for this
  // session, and the chosen comb version's profile file saved. What was loaded is offered on the
  // list from then on (the engine keeps it; a restarted engine loads it again).
  var MODEL_KEY = 'deconvolution.model';
  var modelNote = {text: '', error: false};
  function isComb(v) {
    return v === null || v === undefined || v === '' || /^(comb|none|classical)$/i.test(String(v)) || /^comb@/i.test(String(v));
  }
  function addChoice(value, label) {
    state.allRows.forEach(function (r) {
      if (r.key !== MODEL_KEY) return;
      r.choices = (r.choices || []).filter(function (c) { return !same(c.value, value); });
      // after the last comb version for a comb, at the end for a network
      var at = r.choices.length;
      if (/^comb@/.test(value)) {
        at = 0;
        r.choices.forEach(function (c, i) { if (isComb(c.value)) at = i + 1; });
      }
      r.choices.splice(at, 0, {value: value, label_zh: label});
    });
  }
  function modelFail(e) {
    modelNote = {text: (e && (e.message_zh || e.message)) || String(e), error: true};
    refreshRow(MODEL_KEY);
  }
  function modelControl(row, sel) {
    var api = LCMS.api || {};
    var combIn = h('input', {type: 'file', accept: '.json,application/json', id: 'file-comb-profile', style: {display: 'none'}});
    var netIn = h('input', {type: 'file', accept: '.onnx,.json', multiple: true, id: 'file-network', style: {display: 'none'}});
    var bComb = h('button', {type: 'button', class: 'small', id: 'btn-load-comb',
      title: '载入一个峰梳版本的设定文件（JSON，只含参数，不含程序），用于复现旧版本的结果'}, '载入峰梳文件…');
    var bNet = h('button', {type: 'button', class: 'small', id: 'btn-load-network',
      title: '同时选中电荷网络的 .onnx 文件及其 .json 侧车文件；载入前检查两者是否相符并试运行一次'}, '载入网络…');
    var v = state.values[MODEL_KEY];
    var bSave = h('button', {type: 'button', class: 'small', id: 'btn-save-comb', disabled: !isComb(v),
      title: isComb(v) ? '保存所选峰梳版本的设定文件（JSON），以后可用「载入峰梳文件…」载入' : '所选的是网络，不是峰梳'}, '保存峰梳文件');
    bComb.addEventListener('click', function () { combIn.value = ''; combIn.click(); });
    bNet.addEventListener('click', function () { netIn.value = ''; netIn.click(); });
    combIn.addEventListener('change', function () {
      var f = combIn.files && combIn.files[0];
      if (!f || !api.loadComb) return;
      modelNote = {text: '正在载入 ' + f.name + '…', error: false};
      refreshRow(MODEL_KEY);
      api.loadComb(f).then(function (r) {
        addChoice(r.value, r.label_zh);
        var p = r.profile || {};
        modelNote = {text: '已载入峰梳 ' + p.version + (p.date ? '（' + p.date + '）' : '') + (p.summary_zh ? '：' + p.summary_zh : ''), error: false};
        settings.set(MODEL_KEY, r.value);
      }, modelFail);
    });
    netIn.addEventListener('change', function () {
      var files = Array.prototype.slice.call(netIn.files || []);
      var onnx = files.filter(function (f) { return /\.onnx$/i.test(f.name); });
      var side = files.filter(function (f) { return /\.json$/i.test(f.name); });
      if (onnx.length !== 1 || !side.length) {
        modelFail({message_zh: '请同时选中一个网络的 .onnx 文件和它的 .json 侧车文件（可按住 Ctrl 多选）。'});
        return;
      }
      var stem = onnx[0].name.replace(/\.onnx$/i, '');
      var json = side.filter(function (f) { return f.name.replace(/\.json$/i, '') === stem; })[0] || (side.length === 1 ? side[0] : null);
      if (!json) { modelFail({message_zh: '没有与 ' + onnx[0].name + ' 同名的 .json 侧车文件（应为 ' + stem + '.json）。'}); return; }
      if (!api.loadNetwork) return;
      modelNote = {text: '正在载入并检查网络 ' + onnx[0].name + '…', error: false};
      refreshRow(MODEL_KEY);
      api.loadNetwork(onnx[0], json).then(function (r) {
        addChoice(r.choice.value, r.choice.label_zh);
        modelNote = {text: '已载入网络 ' + r.name + '（' + (r.view === 'comb' ? 'comb 视图' : '窗口视图') + '，' + r.in_ch +
          ' 个输入通道，z ≤ ' + r.z_max + '，SHA-256 ' + String(r.sha256 || '').slice(0, 12) + '…）。只在本次打开的网页中有效。', error: false};
        settings.set(MODEL_KEY, r.choice.value);
      }, modelFail);
    });
    bSave.addEventListener('click', function () {
      if (!api.combProfileFile) return;
      api.combProfileFile(state.values[MODEL_KEY]).then(function (f) {
        var a = h('a', {href: URL.createObjectURL(new Blob([f.bytes], {type: f.mime})), download: f.filename, style: {display: 'none'}});
        document.body.appendChild(a);
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
      }, modelFail);
    });
    var note = modelNote.text ? h('div', {class: (modelNote.error ? 'error-text' : 'faint') + ' small model-note', id: 'model-note'}, modelNote.text) : null;
    return h('div', {class: 'model-ctl'}, sel, h('div', {class: 'model-btns'}, bComb, bNet, bSave), combIn, netIn, note);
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

  // the row's "?": its explanation in the option help panel (none on a page without the panel)
  function helpTrigger(row) {
    var H = LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    return H.trigger('setting:' + row.key, {label: helpLabel(row)});
  }
  function rowEl(row) {
    var changed = !same(state.values[row.key], row.value);
    var q = helpTrigger(row);
    var el = h('div', {class: 'set-row help-target' + (changed ? ' changed' : '') + (isTic(row) ? ' tx-row' : '') +
                         (state.engine[row.key] ? ' engine-bad' : ''), dataset: {key: row.key}},
      labelEl(row, changed),
      h('div', {class: 'set-ctl'}, control(row), notesEl(row)),
      metaEl(row, changed, q));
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
    var onQ = !!old._q && document.activeElement === old._q;
    var el = rowEl(row);
    old.parentNode.replaceChild(el, old);
    updateHead();
    if (onQ && el._q) el._q.focus({preventScroll: true});
    else if (focusId) { var f = document.getElementById(focusId); if (f) f.focus(); }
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
    var advLabel = h('label', {class: 'switch'}, adv, h('span', {class: 'track'}), '显示高级设置');
    var advHelp = LCMS.help && typeof LCMS.help.trigger === 'function'
      ? LCMS.help.trigger('set-show-advanced', {label: '显示高级设置', target: advLabel}) : null;
    resetAll.addEventListener('click', function () { settings.reset(); });
    var bar = h('div', {class: 'settings-head'},
      h('span', {class: 'set-count chip'}), resetAll,
      advLabel, advHelp,
      search);
    var list = h('div', {class: 'hint set-changed-list'});
    root.appendChild(bar);
    root.appendChild(list);
    head = {bar: bar, list: list, adv: adv, search: search};
  }

  function draw() {
    if (!root) return;
    if (!state.rows.length) { head = null; return renderEmpty(); }
    // a row's "?" that has the focus keeps it in the new rows
    var ae = document.activeElement;
    var focusHelp = ae && root.contains(ae) && ae.getAttribute ? ae.getAttribute('data-help') : null;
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
    if (focusHelp && document.activeElement !== ae) {
      var nq = root.querySelector('[data-help="' + CSS.escape(focusHelp) + '"]');
      if (nq) nq.focus({preventScroll: true});
    }
  }

  // ================================================================ regions.tic_exclude
  // The ions left out of the TIC: one ion (m/z ± tolerance, its 13C isotope peaks) or one m/z
  // range per line. Cell edits keep the table (Tab moves on); adding, deleting, presets and the
  // JSON text draw the row again. Entries are checked with LCMSTic.check (src/tic_core.js, the
  // same faults as the engine's loader), which is loaded on first use.
  var TIC_KEY = 'regions.tic_exclude';
  var ADDITIVES_KEY = 'deconvolution.adducts.additives';
  var SCRIPT_SRC = (document.currentScript && document.currentScript.src) || '';
  var NO_ROW_ZH = '尚未读取方法的设置：请先在「处理」页选择方法，再加入要排除的离子。';
  var NEW_TOL_DA = 0.05;
  var tx = {panel: '', suggest: null, clearArm: false, jsonText: null, jsonErr: '', published: null};
  var POL_ZH = {both: '两种极性', positive: '正离子', negative: '负离子'};
  var FIELDS_EN = /\bentry \d+:?\s*(mz_min|mz_max|mz|tol_unit|tol|charge|isotopes|polarity|label)\b/;

  function isTic(row) { return !!row && (row.key === TIC_KEY || row.editor === 'tic_exclude'); }
  function ticRow() { return state.rows.find(function (r) { return r.key === TIC_KEY; }) || null; }
  function ticList() { var v = state.values[TIC_KEY]; return Array.isArray(v) ? v : []; }
  function core() { return window.LCMSTic || null; }
  function maxItems() { var r = ticRow(); return (r && r.max_items) || (core() && core().MAX_ENTRIES) || 200; }
  function ticCore() {
    if (window.LCMSTic) return Promise.resolve(window.LCMSTic);
    if (!LCMS._ticCoreLoading) {
      var src = SCRIPT_SRC.replace(/ui\/settings\.js(?:[?#].*)?$/, 'tic_core.js');
      if (!SCRIPT_SRC || src === SCRIPT_SRC) return Promise.resolve(null);
      LCMS._ticCoreLoading = new Promise(function (resolve) {
        var el = document.createElement('script');
        el.src = src;
        el.onload = function () { resolve(window.LCMSTic || null); };
        el.onerror = function () { LCMS._ticCoreLoading = null; resolve(null); };
        (document.head || document.documentElement).appendChild(el);
      });
    }
    return LCMS._ticCoreLoading;
  }
  var coreWait = null;
  function whenCore() {
    if (core() || coreWait) return;
    coreWait = ticCore().then(function (c) {
      coreWait = null;
      if (!c || !ticRow()) return;
      validateTic();
      refreshRow(TIC_KEY);
      emit();
      publishTic(true);
    });
  }
  function isRangeEntry(e) { return !!e && typeof e === 'object' && ('mz_min' in e || 'mz_max' in e); }
  function polName(p) {
    if (p === 1 || p === '+' || p === 'positive') return 'positive';
    if (p === -1 || p === '-' || p === 'negative') return 'negative';
    return 'both';
  }
  function runPolarities() {
    var info = LCMS.view && typeof LCMS.view.info === 'function' ? LCMS.view.info() : null;
    var pols = info && Array.isArray(info.polarities) ? info.polarities.filter(function (p) { return p === 1 || p === -1; }) : [];
    if (!pols.length && LCMS.store && LCMS.store.runInfo && Array.isArray(LCMS.store.runInfo.polarities)) {
      pols = LCMS.store.runInfo.polarities.filter(function (p) { return p === 1 || p === -1; });
    }
    return pols;
  }
  function newPolarity() { var p = runPolarities(); return p.length === 1 ? polName(p[0]) : 'both'; }
  function sig(x, n) { return Number(Number(x).toPrecision(n)); }

  // what is wrong with the list: [{index | null, zh, en, field}]
  function ticErrors(list) {
    var c = core();
    if (!c) return [];
    return c.check(list).map(function (e) {
      var f = FIELDS_EN.exec(e.message_en || '');
      return {index: e.index, zh: tidyEntry(e.message_zh), en: e.message_en, field: f ? f[1] : null};
    });
  }
  // an entry's message without the key and its number (its line shows them)
  function tidyEntry(zh) {
    return tidy(zh).replace(/^第\s*\d+\s*条[：:]?\s*/, '').replace(/收到 None$/, '尚未填写');
  }
  function validateTic() {
    var errs = ticErrors(ticList());
    var n = {};
    errs.forEach(function (e) { n[e.index === null ? 'list' : e.index] = 1; });
    var k = Object.keys(n).length;
    if (k) state.invalid[TIC_KEY] = n.list ? '排除列表无效' : '有 ' + k + ' 条无效（见表中标出的行）';
    else delete state.invalid[TIC_KEY];
    return errs;
  }
  // the entries that can be used now: the list less its invalid entries (at most max_items)
  function validEntries(list) {
    var c = core();
    if (!c) return null;
    var bad = {};
    c.check(list).forEach(function (e) { if (e.index !== null) bad[e.index] = 1; });
    return list.filter(function (e, i) { return !bad[i]; }).slice(0, maxItems());
  }
  // LCMS.store.ticExclude and tic:exclude-changed, whenever the list differs from the last sent
  function publishTic(force) {
    if (!ticRow()) {
      if (tx.published === null) return;
      tx.published = null;
      if (LCMS.store) LCMS.store.ticExclude = null;
      bus.emit('tic:exclude-changed', {entries: null, windows: null, all: null, invalid: 0, cleared: true});
      return;
    }
    var c = core();
    if (!c) { whenCore(); return; }
    var all = ticList(), valid = validEntries(all);
    var now = JSON.stringify(all);
    if (!force && now === tx.published) return;
    tx.published = now;
    if (LCMS.store) LCMS.store.ticExclude = valid;
    var cache = {};
    bus.emit('tic:exclude-changed', {
      entries: valid,
      all: all.map(function (e) { return Object.assign({}, e); }),
      invalid: all.length - valid.length,
      // [{lo, hi}] of the valid entries for a polarity (1 | -1 | "positive" | "negative" | null)
      windows: function (polarity) {
        var k = String(polarity);
        if (!cache[k]) { try { cache[k] = c.windows(valid, polarity); } catch (err) { cache[k] = []; } }
        return cache[k].map(function (w) { return {lo: w.lo, hi: w.hi}; });
      }
    });
  }
  function setTicList(list, soft) {
    state.values[TIC_KEY] = list;
    delete state.engine[TIC_KEY];
    tx.clearArm = false;
    validateTic();
    if (soft) { paintTicErrors(); paintTicSummary(); updateRowChrome(TIC_KEY); paintPanel(); }
    else refreshRow(TIC_KEY);
    emit();
    publishTic();
  }
  function editEntry(i, patch) {
    var list = ticList().map(function (e) { return Object.assign({}, e); });
    if (!list[i]) return;
    var e = Object.assign(list[i], patch);
    Object.keys(e).forEach(function (k) { if (e[k] === undefined) delete e[k]; });
    setTicList(list, true);
  }
  function cleanEntry(e) {
    var keys = isRangeEntry(e) ? ['mz_min', 'mz_max', 'polarity', 'label'] : ['mz', 'tol', 'tol_unit', 'polarity', 'charge', 'isotopes', 'label'];
    var out = {};
    keys.forEach(function (k) { if (e[k] !== undefined && e[k] !== null && e[k] !== '') out[k] = e[k]; });
    if (!isRangeEntry(e) && out.mz === undefined) out.mz = null;
    return out;
  }
  function polMatch(a, b) { a = a || 'both'; b = b || 'both'; return a === b || a === 'both' || b === 'both'; }
  // the index of the entry of list that holds e, or -1
  function listed(list, e, covered) {
    for (var i = 0; i < list.length; i++) {
      var x = list[i];
      if (!x || typeof x !== 'object') continue;
      if (isRangeEntry(e)) {
        if (isRangeEntry(x) && x.mz_min === e.mz_min && x.mz_max === e.mz_max && polMatch(x.polarity, e.polarity)) return i;
        continue;
      }
      if (!isRangeEntry(x) && typeof x.mz === 'number' && Math.abs(x.mz - e.mz) <= 1e-3 && polMatch(x.polarity, e.polarity)) return i;
    }
    if (covered && !isRangeEntry(e) && core()) {
      for (var j = 0; j < list.length; j++) {
        var one = validEntries([list[j]]);
        if (!one || !one.length || !polMatch(list[j].polarity, e.polarity)) continue;
        var w = core().windows(one, e.polarity === 'both' ? null : e.polarity);
        if (w.some(function (q) { return e.mz >= q.lo && e.mz <= q.hi; })) return j;
      }
    }
    return -1;
  }
  function addTic(entries, opts) {
    var row = ticRow();
    if (!row) return {ok: false, added: 0, skipped: 0, full: false, index: null, reason_zh: NO_ROW_ZH};
    var list = ticList().slice(), added = 0, skipped = 0, full = false, first = null, why = '';
    (Array.isArray(entries) ? entries : [entries]).forEach(function (e) {
      if (!e || typeof e !== 'object') return;
      var hit = listed(list, e, !!opts.covered);
      if (hit >= 0) {
        skipped++;
        why = '该离子已在“从 TIC 中排除的离子”中（第 ' + (hit + 1) + ' 条' +
          (list[hit].label ? '：' + list[hit].label : '') + '）。';
        return;
      }
      if (list.length >= maxItems()) { full = true; return; }
      list.push(cleanEntry(e));
      added++;
      if (first === null) first = list.length;
    });
    if (added) {
      state.open['group:' + (row.group_zh || '其他')] = true;
      setTicList(list, false);
    }
    return {ok: added > 0 || (skipped > 0 && !full), added: added, skipped: skipped, full: full, index: first,
            reason_zh: full ? '排除列表最多 ' + maxItems() + ' 条，已满。' : added ? '' : why};
  }
  function presetFor(mz, polarity, tolDa) {
    var row = ticRow();
    var tol = tolDa > 0 ? tolDa : NEW_TOL_DA, pol = polName(polarity);
    var best = null, bestD = Infinity;
    ((row && row.presets) || []).forEach(function (p) {
      if (!polMatch(p.polarity, pol)) return;
      (p.entries && p.entries.length ? p.entries : [p.entry || p]).forEach(function (e) {
        if (typeof e.mz !== 'number') return;
        var d = Math.abs(e.mz - mz);
        if (d <= tol && d < bestD) { best = p; bestD = d; }
      });
    });
    return best;
  }
  function presetAdded(p) {
    var list = ticList();
    return (p.entries || []).every(function (e) { return listed(list, e, false) >= 0; });
  }

  // ---------------------------------------------------------------- the table
  function ensureTicCss() {
    if (document.getElementById('tx-css')) return;
    var css = [
      '.set-row.tx-row .set-ctl{grid-column:1 / -1;grid-row:2;display:block}',
      '.tx{width:100%}',
      '.tx-scroll{overflow-x:auto;max-width:100%}',
      '.tx-table{border-collapse:collapse;font-size:12.5px}',
      '.tx-table th{text-align:left;font-weight:600;color:var(--muted);padding:2px 6px;border-bottom:1px solid var(--line);white-space:nowrap}',
      '.tx-table td{padding:2px 6px;vertical-align:middle;border-bottom:1px solid var(--line-soft)}',
      '.tx-table td.tx-n{color:var(--muted);text-align:right;font-variant-numeric:tabular-nums}',
      '.tx-table tr.tx-bad td.tx-n{color:var(--bad);font-weight:600}',
      '.tx-table tr.tx-entry.tx-bad td{border-bottom:none}',
      '.tx-table tr.tx-err td{padding:0 6px 4px 2.4em}',
      '.tx-table input[type=number]{width:7.5em}',
      '.tx-table input.tx-tol{width:5.5em}',
      '.tx-table input.tx-label{width:11em}',
      '.tx-table td.num{text-align:right;font-variant-numeric:tabular-nums}',
      '.tx-table td.nw{white-space:nowrap}',
      '.tx-range{display:flex;gap:4px;align-items:center;white-space:nowrap}',
      '.tx input.bad,.tx select.bad,.tx textarea.bad{border-color:var(--bad);box-shadow:0 0 0 1px var(--bad)}',
      '.tx-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0 2px}',
      '.tx-actions button[aria-expanded=true]{background:var(--sel);border-color:var(--sel-line)}',
      '.tx-panel{border:1px solid var(--line);border-radius:6px;padding:6px 8px;margin-top:6px;background:var(--panel)}',
      '.tx-panel textarea{width:100%;min-height:8em}',
      '.tx-panel .tx-ph{display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;margin-bottom:4px}',
      '.tx-en{font-size:11px}',
      '.tx-sum{margin-top:2px}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = 'tx-css';
    st.textContent = css;
    (document.head || document.documentElement).appendChild(st);
  }
  function txId(i, f) { return 'tx-' + i + '-' + f; }
  function numIn(i, f, v, label, cls) {
    var el = h('input', {type: 'number', step: 'any', min: '0', id: txId(i, f), class: cls || null,
                         'aria-label': '第 ' + (i + 1) + ' 条 ' + label});
    el.value = typeof v === 'number' && isFinite(v) ? String(v) : '';
    return el;
  }
  function numVal(el) { if (el.value === '') return null; var x = Number(el.value); return isFinite(x) ? x : null; }
  function polSel(i, v) {
    var sel = h('select', {id: txId(i, 'polarity'), 'aria-label': '第 ' + (i + 1) + ' 条 极性'});
    var cur = v === undefined || v === null ? 'both' : v;
    var found = false;
    ['both', 'positive', 'negative'].forEach(function (p) {
      var o = h('option', {value: p}, POL_ZH[p]);
      if (p === cur) { o.selected = true; found = true; }
      sel.appendChild(o);
    });
    if (!found) { var o = h('option', {value: String(cur)}, String(cur)); o.selected = true; sel.insertBefore(o, sel.firstChild); }
    sel.addEventListener('change', function () { editEntry(i, {polarity: sel.value}); });
    return sel;
  }
  function labelIn(i, v) {
    var t = h('input', {type: 'text', id: txId(i, 'label'), class: 'tx-label', maxlength: '80', placeholder: '（可不填）',
                        'aria-label': '第 ' + (i + 1) + ' 条 名称'});
    t.value = typeof v === 'string' ? v : v == null ? '' : String(v);
    t.addEventListener('change', function () { var s = t.value.trim(); editEntry(i, {label: s ? s : undefined}); });
    return t;
  }
  function delBtn(i) {
    var b = h('button', {type: 'button', class: 'small', id: txId(i, 'del'), title: '删除这一条', 'aria-label': '删除第 ' + (i + 1) + ' 条'}, '删除');
    b.addEventListener('click', function () {
      var list = ticList().slice();
      list.splice(i, 1);
      setTicList(list, false);
      if (!document.getElementById(txId(i, 'del'))) { var a = document.getElementById('tx-add'); if (a) a.focus(); }
    });
    return b;
  }
  function entryTr(e, i) {
    var tr = h('tr', {class: 'tx-entry', dataset: {i: String(i)}});
    tr.appendChild(h('td', {class: 'tx-n'}, String(i + 1)));
    if (!e || typeof e !== 'object' || Array.isArray(e)) {
      tr.appendChild(h('td', {colspan: 5, class: 'mono small'}, JSON.stringify(e)));
    } else if (isRangeEntry(e)) {
      var a = numIn(i, 'mz_min', e.mz_min, 'm/z 下限'), b = numIn(i, 'mz_max', e.mz_max, 'm/z 上限');
      a.addEventListener('change', function () { editEntry(i, {mz_min: numVal(a)}); });
      b.addEventListener('change', function () { editEntry(i, {mz_max: numVal(b)}); });
      tr.appendChild(h('td', {colspan: 3}, h('span', {class: 'tx-range'}, h('span', {class: 'muted'}, 'm/z 范围'), a, '–', b)));
      tr.appendChild(h('td', null, polSel(i, e.polarity)));
      tr.appendChild(h('td', {class: 'muted'}, '—'));
    } else {
      var mz = numIn(i, 'mz', e.mz, 'm/z');
      mz.addEventListener('change', function () { editEntry(i, {mz: numVal(mz)}); });
      var unitNow = e.tol_unit === undefined ? 'ppm' : e.tol_unit;
      var tol = numIn(i, 'tol', e.tol === undefined ? 10 : e.tol, '容差', 'tx-tol');
      tol.addEventListener('change', function () { editEntry(i, {tol: numVal(tol)}); });
      var unit = h('select', {id: txId(i, 'tol_unit'), 'aria-label': '第 ' + (i + 1) + ' 条 容差单位'});
      ['ppm', 'Da'].forEach(function (u) { var o = h('option', {value: u}, u); if (u === unitNow) o.selected = true; unit.appendChild(o); });
      if (unitNow !== 'ppm' && unitNow !== 'Da') { var o = h('option', {value: String(unitNow)}, String(unitNow)); o.selected = true; unit.insertBefore(o, unit.firstChild); }
      // a change of unit keeps the window: the tolerance is converted at the entry's m/z
      unit.addEventListener('change', function () {
        var cur = ticList()[i] || {}, from = cur.tol_unit === undefined ? 'ppm' : cur.tol_unit, to = unit.value;
        var t = cur.tol === undefined ? 10 : cur.tol, m = cur.mz;
        var patch = {tol_unit: to};
        if (typeof t === 'number' && t > 0 && typeof m === 'number' && m > 0 && (from === 'ppm' || from === 'Da') && from !== to) {
          patch.tol = to === 'Da' ? sig(t * m * 1e-6, 3) : sig(t / m * 1e6, 3);
          tol.value = String(patch.tol);
        }
        editEntry(i, patch);
      });
      var iso = h('select', {id: txId(i, 'isotopes'), 'aria-label': '第 ' + (i + 1) + ' 条 同位素峰数'});
      var isoNow = e.isotopes === undefined ? 0 : e.isotopes;
      [0, 1, 2, 3].forEach(function (k) { var o = h('option', {value: String(k)}, String(k)); if (k === isoNow) o.selected = true; iso.appendChild(o); });
      if ([0, 1, 2, 3].indexOf(isoNow) < 0) { var o2 = h('option', {value: 'x'}, String(isoNow)); o2.selected = true; iso.insertBefore(o2, iso.firstChild); }
      iso.addEventListener('change', function () { if (iso.value !== 'x') editEntry(i, {isotopes: Number(iso.value)}); });
      tr.appendChild(h('td', null, mz));
      tr.appendChild(h('td', null, tol));
      tr.appendChild(h('td', null, unit));
      tr.appendChild(h('td', null, polSel(i, e.polarity)));
      tr.appendChild(h('td', null, iso, e.charge !== undefined && e.charge !== 1 ? h('span', {class: 'muted small', title: '电荷：同位素峰间距 1.00336 / z'}, ' z=' + e.charge) : null));
    }
    tr.appendChild(h('td', null, e && typeof e === 'object' && !Array.isArray(e) ? labelIn(i, e.label) : null));
    tr.appendChild(h('td', null, delBtn(i)));
    return tr;
  }
  function errTr(i) {
    var tr = h('tr', {class: 'tx-err', dataset: {i: String(i)}}, h('td', {colspan: 8}));
    tr.hidden = true;
    return tr;
  }
  function wrapEl() { return root && root.querySelector('.set-row[data-key="' + CSS.escape(TIC_KEY) + '"] .tx'); }
  // the faults of each entry on its own line, the list's above the table; fields marked
  function paintTicErrors() {
    var wrap = wrapEl();
    if (!wrap) return;
    var list = ticList(), by = {}, top = [];
    ticErrors(list).forEach(function (e) {
      if (e.index === null) top.push(e); else (by[e.index] = by[e.index] || []).push(e);
    });
    (state.engine[TIC_KEY] || []).forEach(function (e) {
      var f = FIELDS_EN.exec(e.en || '');
      var x = {zh: e.index !== null ? tidyEntry(e.zh) : tidy(e.zh), en: e.en, engine: true, field: f ? f[1] : null};
      if (e.index === null || e.index >= list.length) top.push(x); else (by[e.index] = by[e.index] || []).push(x);
    });
    Array.prototype.forEach.call(wrap.querySelectorAll('input, select'), function (el) {
      if (/^tx-\d+-/.test(el.id)) { el.classList.remove('bad'); el.removeAttribute('aria-invalid'); }
    });
    Array.prototype.forEach.call(wrap.querySelectorAll('tr.tx-entry'), function (tr) {
      var i = Number(tr.dataset.i), es = by[i] || [];
      tr.classList.toggle('tx-bad', es.length > 0);
      es.forEach(function (e) {
        var el = e.field && document.getElementById(txId(i, e.field));
        if (el) { el.classList.add('bad'); el.setAttribute('aria-invalid', 'true'); }
      });
    });
    Array.prototype.forEach.call(wrap.querySelectorAll('tr.tx-err'), function (tr) {
      var i = Number(tr.dataset.i), es = by[i] || [], td = tr.firstChild;
      U.clear(td);
      tr.hidden = !es.length;
      es.forEach(function (e) { td.appendChild(errLine(e)); });
    });
    var le = wrap.querySelector('.tx-listerr');
    U.clear(le);
    top.forEach(function (e) { le.appendChild(errLine(e)); });
  }
  function paintTicSummary() {
    var wrap = wrapEl(), el = wrap && wrap.querySelector('.tx-sum');
    if (!el) return;
    var list = ticList(), c = core(), valid = validEntries(list);
    var text;
    if (!list.length) text = '空：所有离子都计入 TIC（不排除）。';
    else if (!c) text = '共 ' + list.length + ' 条。';
    else {
      var parts = [];
      [['positive', '正离子'], ['negative', '负离子']].forEach(function (p) {
        var w = [];
        try { w = c.windows(valid, p[0]); } catch (err) { w = []; }
        parts.push(p[1] + ' ' + w.length + ' 个 m/z 窗口');
      });
      text = '共 ' + list.length + ' 条（最多 ' + maxItems() + ' 条）' + (valid.length < list.length ? '，其中 ' + (list.length - valid.length) + ' 条无效、暂不使用' : '') +
        '；合并后' + parts.join('、') + '。重新处理后用于 TIC、区域划分和 TIC 峰表；反卷积读取的谱图不变。';
    }
    el.textContent = text;
  }
  function ticEditor(row) {
    ensureTicCss();
    whenCore();
    var list = ticList();
    var wrap = h('div', {class: 'tx', id: 'set-' + row.key.replace(/[^a-z0-9]+/gi, '-'), role: 'group', 'aria-label': row.label_zh || row.key});
    var head = h('tr', null);
    [['#', ''], ['m/z', '离子的 m/z（单同位素峰）'], ['容差', '窗口半宽：m/z ± 容差'], ['单位', 'ppm（相对）或 Da（绝对）；改单位时按该行 m/z 换算'],
     ['极性', '只用于该极性的扫描'], ['同位素数', '再排除几个 13C 同位素峰（0–3），间距 1.00336 / 电荷'], ['名称', '自定的名称，如 TEA'], ['', '']].forEach(function (c) {
      head.appendChild(h('th', {scope: 'col', title: c[1] || null}, c[0]));
    });
    var tb = h('tbody');
    if (!list.length) tb.appendChild(h('tr', {class: 'tx-empty'}, h('td', {colspan: 8, class: 'hint'}, '（空）不从 TIC 中排除任何离子。')));
    list.forEach(function (e, i) { tb.appendChild(entryTr(e, i)); tb.appendChild(errTr(i)); });
    wrap.appendChild(h('div', {class: 'tx-listerr'}));
    wrap.appendChild(h('div', {class: 'tx-scroll'}, h('table', {class: 'tx-table tx-list'}, h('thead', null, head), tb)));

    var full = list.length >= maxItems();
    var add = h('button', {type: 'button', class: 'small', id: 'tx-add', disabled: full, title: '新的一行：m/z ± ' + NEW_TOL_DA + ' Da、1 个同位素峰'}, '+ 添加离子');
    add.addEventListener('click', function () {
      var l = ticList().slice();
      l.push({mz: null, tol: NEW_TOL_DA, tol_unit: 'Da', polarity: newPolarity(), charge: 1, isotopes: 1});
      setTicList(l, false);
      var f = document.getElementById(txId(l.length - 1, 'mz'));
      if (f) f.focus();
    });
    var addR = h('button', {type: 'button', class: 'small', id: 'tx-add-range', disabled: full, title: '排除一段 m/z 范围内的全部离子'}, '+ 添加 m/z 范围');
    addR.addEventListener('click', function () {
      var l = ticList().slice();
      l.push({mz_min: null, mz_max: null, polarity: newPolarity()});
      setTicList(l, false);
      var f = document.getElementById(txId(l.length - 1, 'mz_min'));
      if (f) f.focus();
    });
    function panelBtn(id, name, text, title) {
      var b = h('button', {type: 'button', class: 'small', id: id, 'aria-expanded': tx.panel === name ? 'true' : 'false',
                           'aria-controls': 'tx-panel', title: title}, text);
      b.addEventListener('click', function () {
        tx.panel = tx.panel === name ? '' : name;
        Array.prototype.forEach.call(wrap.querySelectorAll('.tx-actions [aria-controls=tx-panel]'), function (x) {
          x.setAttribute('aria-expanded', x === b && tx.panel ? 'true' : 'false');
        });
        if (tx.panel === 'suggest' && !tx.suggest) runSuggest(); else paintPanel();
        if (tx.panel === 'json') { var ta = document.getElementById('tx-json'); if (ta) ta.focus(); }
      });
      return b;
    }
    var clear = h('button', {type: 'button', class: 'small' + (tx.clearArm ? ' danger' : ''), id: 'tx-clear', disabled: !list.length,
                             title: '删除全部条目：不再从 TIC 中排除任何离子'}, tx.clearArm ? '确认清空？' : '清空');
    clear.addEventListener('click', function () {
      if (!tx.clearArm) {
        tx.clearArm = true;
        clear.textContent = '确认清空？';
        clear.classList.add('danger');
        setTimeout(function () { if (tx.clearArm) { tx.clearArm = false; clear.textContent = '清空'; clear.classList.remove('danger'); } }, 4000);
        return;
      }
      setTicList([], false);
      var a = document.getElementById('tx-add');
      if (a) a.focus();
    });
    wrap.appendChild(h('div', {class: 'tx-actions'}, add, addR,
      panelBtn('tx-presets', 'presets', '预设 ▾', '常见流动相添加剂和污染物离子'),
      panelBtn('tx-suggest', 'suggest', '背景离子建议', '在打开的数据中查找几乎每张扫描都有、强度平稳的离子'),
      panelBtn('tx-json-btn', 'json', 'JSON', '以 JSON 文本查看或粘贴整个列表'),
      clear));
    wrap.appendChild(h('div', {class: 'tx-panel', id: 'tx-panel', hidden: !tx.panel}));
    wrap.appendChild(h('div', {class: 'hint tx-sum'}));
    // filled once the row is in the page
    setTimeout(function () { if (wrap.isConnected) { paintTicErrors(); paintTicSummary(); paintPanel(); } }, 0);
    return wrap;
  }

  // ---------------------------------------------------------------- the panels below the table
  function paintPanel() {
    var wrap = wrapEl(), box = wrap && wrap.querySelector('.tx-panel');
    if (!box) return;
    U.clear(box);
    box.hidden = !tx.panel;
    if (tx.panel === 'presets') presetsPanel(box);
    else if (tx.panel === 'suggest') suggestPanel(box);
    else if (tx.panel === 'json') jsonPanel(box);
  }
  // a TIC preset only additives the method does not name give (where it names some): offered
  // last, and left out of the suggestions
  function presetUnused(p) {
    var chosen = state.values[ADDITIVES_KEY];
    if (!Array.isArray(chosen) || !chosen.length || !p || !p.additives || !p.additives.length) return false;
    return !p.additives.some(function (k) { return chosen.indexOf(k) >= 0; });
  }

  function presetsPanel(box) {
    var row = ticRow(), presets = (row && row.presets) || [];
    var pols = runPolarities().map(polName);
    box.appendChild(h('div', {class: 'tx-ph'}, h('strong', null, '预设离子'),
      h('span', {class: 'hint'}, '“加入”加入该离子的全部条目（如硅氧烷的 M+4 峰）；容差和同位素峰数加入后可在表中修改。' +
        (pols.length ? '本数据为' + pols.map(function (p) { return POL_ZH[p]; }).join('、') + '，其他极性的离子排在后面。' : ''))));
    if (!presets.length) { box.appendChild(h('p', {class: 'hint'}, '本方法的设置没有附带预设离子。')); return; }
    var order = presets.slice().sort(function (a, b) {
      var ka = (pols.length && !pols.some(function (p) { return polMatch(p, a.polarity); }) ? 1 : 0) + (presetUnused(a) ? 2 : 0);
      var kb = (pols.length && !pols.some(function (p) { return polMatch(p, b.polarity); }) ? 1 : 0) + (presetUnused(b) ? 2 : 0);
      return ka - kb;
    });
    var tb = h('tbody');
    order.forEach(function (p) {
      var done = presetAdded(p);
      var b = h('button', {type: 'button', class: 'small', disabled: done, dataset: {preset: p.key || p.label},
                           'aria-label': (done ? '已加入 ' : '加入 ') + (p.label || '')}, done ? '已加入' : '加入');
      b.addEventListener('click', function () {
        var r = addTic(p.entries && p.entries.length ? p.entries : [p.entry], {});
        if (r.added && LCMS.ui.toast) LCMS.ui.toast('已加入 ' + (p.label || '') + '（' + r.added + ' 条）', 'ok');
        if (!r.ok && r.reason_zh && LCMS.ui.toast) LCMS.ui.toast(r.reason_zh, 'warn');
        // the row is drawn again (its panel next): keep the focus in the list of presets
        setTimeout(function () { focusAfter('[data-preset="' + CSS.escape(p.key || p.label) + '"]'); }, 0);
      });
      var peaks = (p.entries || []).map(function (e) {
        return typeof e.mz === 'number' ? e.mz.toFixed(4) : e.mz_min + '–' + e.mz_max;
      }).join(' / ');
      var unused = presetUnused(p);
      tb.appendChild(h('tr', {class: done || unused ? 'muted' : null, dataset: unused ? {unused: '1'} : null},
        h('td', null, h('strong', null, p.label || p.key), h('div', {class: 'small muted'}, (p.name_zh || p.name || '') +
          (unused ? '（方法未选用此添加剂）' : ''))),
        h('td', {class: 'mono small nw'}, p.ion || ''),
        h('td', {class: 'num'}, peaks),
        h('td', {class: 'nw'}, POL_ZH[p.polarity] || p.polarity || ''),
        h('td', {class: 'num'}, String((p.entries || []).length)),
        h('td', null, b)));
    });
    box.appendChild(h('div', {class: 'tx-scroll'}, h('table', {class: 'tx-table tx-presets'},
      h('thead', null, h('tr', null, ['名称', '离子', 'm/z', '极性', '条目数', ''].map(function (t) { return h('th', {scope: 'col'}, t); }))), tb)));
  }
  function runSuggest() {
    var view = LCMS.view;
    var pols = runPolarities();
    var info = view && typeof view.info === 'function' ? view.info() : null;
    if (!view || typeof view.tic !== 'function' || !info) {
      tx.suggest = {busy: false, list: null, error: '请先在「处理」页打开数据文件，再查找背景离子。'};
      paintPanel();
      return Promise.resolve(tx.suggest);
    }
    if (!pols.length) pols = [null];
    var row = ticRow(), presets = (row && row.presets) || [];
    var bundle = LCMS.store && LCMS.store.bundle;
    // the result's species ({"<id>": {...}} in a bundle; a list is accepted too): their charge
    // states' m/z windows are left out of the suggestions
    var sp = bundle && bundle.species;
    var useBundle = !!(sp && typeof sp === 'object' && (Array.isArray(sp) ? sp.length : Object.keys(sp).length));
    // the button that started the search is drawn again: give it the focus back when it had it
    var refocus = isActive('tx-suggest-run');
    var mine = tx.suggest = {busy: true, list: null, error: '', withStates: useBundle};
    paintSuggest(refocus);
    var t0 = Date.now();
    return Promise.all(pols.map(function (p) {
      var opts = {presets: presets.filter(function (x) { return !presetUnused(x); }), minPresence: 0.9, maxCv: 0.5};
      if (useBundle) opts.bundle = bundle;
      return view.tic({op: 'suggest', polarity: p, opts: opts}).then(function (r) {
        return Array.prototype.slice.call(r || []).map(function (x) { return Object.assign({sign: p}, x); });
      });
    })).then(function (lists) {
      if (tx.suggest !== mine) return mine;
      mine.busy = false;
      mine.list = [].concat.apply([], lists).sort(function (a, b) { return (b.share || 0) - (a.share || 0); });
      mine.ms = Date.now() - t0;
      paintSuggest(refocus);
      return mine;
    }, function (err) {
      if (tx.suggest !== mine) return mine;
      mine.busy = false;
      mine.error = U.errorText(err);
      mine.error_en = err && err.message && err.message !== err.message_zh ? String(err.message) : '';
      paintSuggest(refocus);
      return mine;
    });
  }
  function isActive(id) { var a = document.activeElement; return !!(a && a.id === id); }
  // the panel drawn again; with refocus, 查找 / 重新查找 gets the focus back unless the user has
  // moved it elsewhere in the meantime
  function paintSuggest(refocus) {
    var a = document.activeElement;
    var keep = refocus && (!a || a === document.body || a.id === 'tx-suggest-run' || !a.isConnected);
    paintPanel();
    if (!keep) return;
    var b = document.getElementById('tx-suggest-run');
    if (b) b.focus();
  }
  // the next 加入 still open after the one just used (else that one), in the open panel
  function focusAfter(sel) {
    var w = wrapEl(), nb = w && w.querySelector('.tx-panel ' + sel);
    if (!nb) return;
    var f = null;
    for (var tr = nb.closest('tr').nextSibling; tr && !f; tr = tr.nextSibling) f = tr.querySelector('button:not([disabled])');
    (f || nb).focus();
  }
  function pct(x, d) { return x == null || !isFinite(x) ? '—' : (100 * x).toFixed(d) + ' %'; }
  function suggestPanel(box) {
    var s = tx.suggest;
    // aria-disabled (not disabled) while searching, so that the button keeps the keyboard focus
    var busy = !!(s && s.busy);
    var again = h('button', {type: 'button', class: 'small', id: 'tx-suggest-run', 'aria-disabled': busy ? 'true' : null,
                             style: busy ? {opacity: '.5', cursor: 'default'} : null},
                  s && (s.list || s.error) ? '重新查找' : '查找');
    again.addEventListener('click', function () { if (!(tx.suggest && tx.suggest.busy)) runSuggest(); });
    box.appendChild(h('div', {class: 'tx-ph'}, h('strong', null, '背景离子建议'),
      h('span', {class: 'hint'}, '在打开的数据中，列出在至少 90 % 的扫描中出现、强度变异系数不超过 0.5 的 m/z 通道（按占 TIC 的比例排列）' +
        (s && s.withStates ? '；已除去处理结果中各物种电荷态的 m/z 窗口' : '') + '。与预设离子相符的给出名称；“加入”加入该离子的全部条目。是否排除须由使用者判断。'),
      again));
    if (!s) { box.appendChild(h('p', {class: 'hint', role: 'status'}, '点“查找”在打开的数据中查找背景离子。')); return; }
    if (s.busy) { box.appendChild(h('p', {class: 'hint', role: 'status'}, '正在查找…')); return; }
    if (s.error) {
      box.appendChild(h('p', {class: 'error-text small', role: 'alert'}, s.error, s.error_en ? h('span', {class: 'faint tx-en'}, ' (' + s.error_en + ')') : null));
      return;
    }
    if (!s.list.length) { box.appendChild(h('p', {class: 'hint', role: 'status'}, '没有找到符合条件的背景离子（用时 ' + s.ms + ' ms）。')); return; }
    var tb = h('tbody');
    var list = ticList();
    s.list.forEach(function (x, k) {
      var entries = x.entries && x.entries.length ? x.entries : [x.entry];
      var done = entries.every(function (e) { return e && listed(list, e, true) >= 0; });
      var b = h('button', {type: 'button', class: 'small', disabled: done, dataset: {suggest: String(k)},
                           'aria-label': (done ? '已加入 m/z ' : '加入 m/z ') + Number(x.mz).toFixed(4)}, done ? '已加入' : '加入');
      b.addEventListener('click', function () {
        var r = addTic(entries, {});
        if (r.added && LCMS.ui.toast) LCMS.ui.toast('已加入 m/z ' + Number(x.mz).toFixed(4) + (x.label ? '（' + x.label + '）' : ''), 'ok');
        if (!r.ok && r.reason_zh && LCMS.ui.toast) LCMS.ui.toast(r.reason_zh, 'warn');
        setTimeout(function () { focusAfter('[data-suggest="' + k + '"]'); }, 0);
      });
      var first = entries[0] || {};
      tb.appendChild(h('tr', {class: done ? 'muted' : null},
        h('td', {class: 'num'}, Number(x.mz).toFixed(4)),
        h('td', {class: 'nw'}, POL_ZH[polName(x.polarity != null ? x.polarity : x.sign)] || ''),
        h('td', {class: 'num'}, pct(x.presence, 0)),
        h('td', {class: 'num'}, x.cv == null ? '—' : Number(x.cv).toFixed(2)),
        h('td', {class: 'num'}, pct(x.share, x.share >= 0.1 ? 0 : 1)),
        h('td', null, x.label ? h('strong', null, x.label) : h('span', {class: 'muted'}, '未知'),
          x.name_zh ? h('div', {class: 'small muted'}, x.name_zh) : null),
        h('td', {class: 'num'}, '± ' + sig(first.tol != null ? first.tol : x.tol, 3) + ' ' + (first.tol_unit || x.tol_unit || '') +
          (entries.length > 1 ? '（' + entries.length + ' 条）' : '')),
        h('td', null, b)));
    });
    box.appendChild(h('div', {class: 'tx-scroll'}, h('table', {class: 'tx-table tx-suggestions'},
      h('thead', null, h('tr', null, [['m/z', ''], ['极性', ''], ['出现比例', '出现该离子的扫描所占比例'], ['变异系数', '各扫描中强度的变异系数（标准差 / 平均值）'],
        ['占 TIC', '该通道占总离子流的比例'], ['名称', '与之相符的预设离子'], ['容差', '加入的条目的容差'], ['', '']].map(function (t) {
        return h('th', {scope: 'col', title: t[1] || null}, t[0]);
      }))), tb)));
    box.appendChild(h('p', {class: 'hint small'}, '共 ' + s.list.length + ' 个，用时 ' + s.ms + ' ms。'));
  }
  function jsonPanel(box) {
    var list = ticList();
    var text = tx.jsonText !== null ? tx.jsonText : list.length ? '[\n' + list.map(function (e) { return '  ' + JSON.stringify(e); }).join(',\n') + '\n]' : '[]';
    var ta = h('textarea', {id: 'tx-json', class: 'mono' + (tx.jsonErr ? ' bad' : ''), spellcheck: 'false', rows: Math.min(14, Math.max(4, list.length + 2)),
                            'aria-label': '排除列表的 JSON 文本'});
    ta.value = text;
    ta.addEventListener('input', function () { tx.jsonText = ta.value; });
    var apply = h('button', {type: 'button', class: 'small', id: 'tx-json-apply'}, '应用');
    apply.addEventListener('click', function () {
      var txt = ta.value.trim(), val;
      try { val = txt ? JSON.parse(txt) : []; } catch (err) {
        tx.jsonText = ta.value; tx.jsonErr = '不是有效的 JSON：' + err.message; paintPanel(); return;
      }
      if (!Array.isArray(val)) { tx.jsonText = ta.value; tx.jsonErr = '须为条目列表：[ {…}, {…} ]'; paintPanel(); return; }
      tx.jsonText = null; tx.jsonErr = '';
      setTicList(val, false);
      // the row (and this panel, a moment later) is drawn again: give 应用 the focus back
      setTimeout(function () { var b = document.getElementById('tx-json-apply'); if (b && !isActive('tx-json-apply')) b.focus(); }, 0);
    });
    var revert = h('button', {type: 'button', class: 'small'}, '还原为表中的列表');
    revert.addEventListener('click', function () { tx.jsonText = null; tx.jsonErr = ''; paintPanel(); });
    box.appendChild(h('div', {class: 'tx-ph'}, h('strong', null, 'JSON'),
      h('span', {class: 'hint'}, '与方法文件中的写法相同：每条 {"mz", "tol", "tol_unit", "polarity", "charge", "isotopes", "label"}，或 {"mz_min", "mz_max", "polarity", "label"}。')));
    box.appendChild(ta);
    box.appendChild(h('div', {class: 'tx-actions'}, apply, revert, tx.jsonErr ? h('span', {class: 'error-text small', role: 'alert'}, tx.jsonErr) : null));
  }

  // what was measured on another run (or before processing) is not this run's
  ['run:opened', 'run:closed', 'process:done', 'results:cleared'].forEach(function (ev) {
    bus.on(ev, function () {
      if (!tx.suggest) return;
      tx.suggest = null;
      if (tx.panel === 'suggest') paintPanel();
    });
  });
})();

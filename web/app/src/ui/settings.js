/* lcmsdeconv web page: the processing settings panel. Rows come from the engine's settings
 * registry (one per method setting, plus the three run switches cli.*); grouped, collapsible,
 * advanced rows behind a switch, each with its help text and a link to the documentation.
 * Changed values are marked and become the overrides sent with 开始处理. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, h = U.h;

  var state = {rows: [], values: {}, invalid: {}, showAdvanced: false, query: '', open: {}};
  var root = null;

  function same(a, b) { return JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b); }
  function isRange(row) {
    return row.key === 'cli.rt_window' || (Array.isArray(row.value) && row.value.length === 2 &&
      row.value.every(function (x) { return typeof x === 'number'; }));
  }
  function changedRows() {
    return state.rows.filter(function (r) { return !same(state.values[r.key], r.value); });
  }

  var settings = LCMS.ui.settings = {
    init: function () { root = document.getElementById('settings-root'); renderEmpty(); },
    /** Show the rows of a method (from LCMS.api.settings). Values start at the method's. */
    render: function (rows) {
      state.rows = Array.isArray(rows) ? rows : [];
      state.values = {};
      state.invalid = {};
      state.rows.forEach(function (r) { state.values[r.key] = r.value === undefined ? null : r.value; });
      draw();
      emit();
    },
    clear: function () { state.rows = []; state.values = {}; renderEmpty(); },
    rows: function () { return state.rows; },
    values: function () { return Object.assign({}, state.values); },
    /** Method settings that differ from the method: {"dotted.path": value}. */
    getOverrides: function () {
      var out = {};
      changedRows().forEach(function (r) {
        if (r.key.indexOf('cli.') !== 0) out[r.key] = state.values[r.key];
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
        if (!key || r.key === key) { state.values[r.key] = r.value; delete state.invalid[r.key]; }
      });
      draw();
      emit();
    },
    set: function (key, value) {
      if (!(key in state.values)) return false;
      state.values[key] = value;
      draw();
      emit();
      return true;
    }
  };

  function emit() {
    bus.emit('settings:changed', {count: changedRows().length, invalid: Object.keys(state.invalid).length});
  }

  function renderEmpty() {
    if (!root) return;
    U.clear(root).appendChild(h('p', {class: 'hint'}, '选择方法后在此显示处理设置。'));
  }

  function display(row, v) {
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
    var set = function (nv, invalidText) {
      if (invalidText) state.invalid[key] = invalidText; else delete state.invalid[key];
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
      var a = h('input', {type: 'number', step: 'any', class: 'narrow', id: id, placeholder: '起'});
      var b = h('input', {type: 'number', step: 'any', class: 'narrow', placeholder: '止', 'aria-label': row.label_zh + ' 止'});
      if (Array.isArray(v)) { a.value = v[0]; b.value = v[1]; }
      var onr = function () {
        if (a.value === '' && b.value === '') return set(null);
        var x = Number(a.value), y = Number(b.value);
        if (a.value === '' || b.value === '' || !isFinite(x) || !isFinite(y) || x >= y) {
          a.classList.add('bad'); b.classList.add('bad');
          return set([x, y], '时间窗需要起点小于终点（两个值都要填写，或都留空表示整个运行）');
        }
        a.classList.remove('bad'); b.classList.remove('bad');
        set([x, y]);
      };
      a.addEventListener('change', onr);
      b.addEventListener('change', onr);
      var rtw = /rt_window/.test(row.key);
      return h('span', {class: 'row'}, a, '–', b, row.unit || rtw ? h('span', {class: 'muted'}, row.unit || 'min') : null,
               rtw ? h('span', {class: 'hint'}, '留空 = 整个运行') : null);
    }
    if (row.type === 'int' || row.type === 'float') {
      var n = h('input', {type: 'number', id: id, step: row.type === 'int' ? '1' : 'any'});
      if (row.min !== undefined && row.min !== null) n.min = row.min;
      if (row.max !== undefined && row.max !== null) n.max = row.max;
      n.value = v === null || v === undefined ? '' : v;
      n.addEventListener('change', function () {
        if (n.value === '') return set(null);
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
    // text (a list shows comma-separated and is read back as a list)
    var listy = Array.isArray(row.value) || Array.isArray(v);
    var t = h('input', {type: 'text', id: id});
    t.value = v === null || v === undefined ? '' : Array.isArray(v) ? v.map(function (x) { return x === null ? 'null' : x; }).join(', ') : String(v);
    var item = function (x) {
      if (x === 'null' || x === 'None') return null;
      var n = Number(x);
      return /^[-+]?(\d|\.\d)/.test(x) && isFinite(n) ? n : x;
    };
    t.addEventListener('change', function () {
      var s = t.value.trim();
      if (!s) return set(listy ? [] : null);
      set(listy ? s.split(/\s*[,，;；]\s*/).filter(function (x) { return x !== ''; }).map(item) : s);
    });
    return h('span', {class: 'row', style: {flex: '1 1 auto'}}, t, row.unit ? h('span', {class: 'muted'}, row.unit) : null);
  }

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
    var resetBtn = changed ? h('button', {type: 'button', class: 'small', title: '恢复为方法中的值：' + display(row, row.value)}, '恢复') : null;
    if (resetBtn) resetBtn.addEventListener('click', function () { settings.reset(row.key); });
    var lab = h('label', {class: 'set-label', for: 'set-' + row.key.replace(/[^a-z0-9]+/gi, '-'), title: row.help_zh || ''},
      changed ? h('span', {class: 'dot', title: '已修改（方法中为 ' + display(row, row.value) + '）'}, '●') : null,
      row.label_zh || row.key,
      row.advanced ? h('span', {class: 'adv'}, '高级') : null);
    return h('div', {class: 'set-row' + (changed ? ' changed' : ''), dataset: {key: row.key}},
      lab,
      h('div', {class: 'set-ctl'}, control(row),
        state.invalid[row.key] ? h('span', {class: 'error-text small'}, state.invalid[row.key]) : null),
      h('div', {class: 'set-meta'}, resetBtn, q,
        row.doc ? h('a', {href: '#doc:' + row.doc, dataset: {doc: row.doc}, class: 'small', title: '打开说明文档'}, '说明') : null),
      help);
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

  function draw() {
    if (!root) return;
    U.clear(root);
    if (!state.rows.length) return renderEmpty();
    var adv = h('input', {type: 'checkbox'});
    adv.checked = state.showAdvanced;
    adv.addEventListener('change', function () { state.showAdvanced = adv.checked; draw(); });
    var search = h('input', {type: 'search', placeholder: '查找设置…', 'aria-label': '查找设置'});
    search.value = state.query;
    search.addEventListener('input', U.debounce(function () {
      state.query = search.value.trim();
      draw();
      var s = root.querySelector('input[type=search]');
      if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); }
    }, 200));
    var resetAll = h('button', {type: 'button', class: 'small set-reset-all'}, '全部恢复为方法值');
    resetAll.addEventListener('click', function () { settings.reset(); });
    root.appendChild(h('div', {class: 'settings-head'},
      h('span', {class: 'set-count chip'}), resetAll,
      h('label', {class: 'switch'}, adv, h('span', {class: 'track'}), '显示高级设置'),
      search));
    root.appendChild(h('div', {class: 'hint set-changed-list'}));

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
    if (!groups.length) root.appendChild(h('p', {class: 'hint'}, '没有符合「' + state.query + '」的设置。'));
    if (hiddenAdv) root.appendChild(h('p', {class: 'hint'}, '另有 ' + hiddenAdv + ' 项高级设置未显示（打开「显示高级设置」）。'));
    updateHead();
  }
})();

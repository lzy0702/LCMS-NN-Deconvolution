/* lcmsdeconv web page: report templates on the 报告与导出 page. The card 「报告模板」 (choose,
 * new, copy, delete, import, export) and the editor that takes the page's place while a template
 * is edited: the title, page header and footer, the title block's rows and rows of its own, the
 * text at the start and the end, the sections (order, shown, heading, numbering), the species
 * table's columns, the signature table, the placeholders and a preview of what the report holds.
 * Templates are kept in the browser (localStorage) and saved to and read from
 * <name>.report-template.json; the Word, PDF and HTML reports read the chosen one
 * (options.template; lcmsdeconv.report.template). The template core (src/report_template_core.js)
 * reads a template as the report does. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;
  var T = window.LCMSReportTemplate;
  var KEY = 'lcmsdeconv.web.report-templates';
  var DEFAULT_NAME = '默认模板';
  var DEFAULT_TITLE = 'LC-MS 去卷积结果与审阅报告';

  var st = {templates: [], current: ''};   // current: a template's name, '' for the default one
  var ed = null;                           // the template being edited: {orig, tpl, cols, dirty}
  var lastField = null;                    // the text field a placeholder button writes into
  var onChange = function () {};           // the export page's redraw

  (function load() {
    var raw = U.storage.get(KEY);
    if (!raw) return;
    try {
      var o = JSON.parse(raw);
      (Array.isArray(o.templates) ? o.templates : []).forEach(function (t) {
        try {
          var n = T.normalize(t).tpl;
          if (n.name && n.name !== DEFAULT_NAME && !byName(n.name)) st.templates.push(n);
        } catch (err) { /* a broken entry is left out */ }
      });
      if (typeof o.current === 'string' && byName(o.current)) st.current = o.current;
    } catch (err) { /* ignore */ }
  })();

  function keep() { U.storage.set(KEY, JSON.stringify({templates: st.templates, current: st.current})); }
  function byName(name) {
    for (var i = 0; i < st.templates.length; i++) if (st.templates[i].name === name) return st.templates[i];
    return null;
  }
  function freeName(base) {
    var name = base, i = 2;
    while (name === DEFAULT_NAME || byName(name)) name = base + '（' + (i++) + '）';
    return name;
  }
  /** The template the reports use: null for the default one. */
  function current() { return st.current ? byName(st.current) : null; }
  function currentOrDefault() { return current() || Object.assign(T.defaultTemplate(), {name: DEFAULT_NAME}); }
  function select(name) {
    st.current = name && byName(name) ? name : '';
    keep();
    bus.emit('template:changed', {name: st.current});
  }
  /** The report title shown when the export page's title box is empty. */
  function title() {
    var t = current();
    return (t && t.title) || DEFAULT_TITLE;
  }

  function helpBtn(id, label) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    return H.trigger(id, {label: label});
  }
  function headRow(head, q) { return q ? h('div', {class: 'head-row'}, head, q) : head; }
  function fileName(name) { return String(name || 'template').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 60) + '.report-template.json'; }

  // -------------------------------------------------------------- the card
  function card() {
    var sel = h('select', {id: 'tpl-select', 'aria-label': '报告模板'},
      h('option', {value: ''}, DEFAULT_NAME + '（内置）'),
      st.templates.map(function (t) { return h('option', {value: t.name}, t.name); }));
    sel.value = st.current;
    sel.addEventListener('change', function () { select(sel.value); onChange(); });
    var edit = h('button', {type: 'button', id: 'tpl-edit'}, '编辑…');
    edit.addEventListener('click', function () { openEditor(st.current || null, '我的模板'); });
    var add = h('button', {type: 'button', id: 'tpl-new'}, '新建…');
    add.addEventListener('click', function () { openEditor(null, '新模板'); });
    var dup = h('button', {type: 'button', id: 'tpl-dup', class: 'small'}, '复制');
    dup.addEventListener('click', function () {
      var src = currentOrDefault();
      var copy = Object.assign(JSON.parse(JSON.stringify(src)), {name: freeName(src.name + ' 副本')});
      st.templates.push(copy);
      select(copy.name);
      LCMS.ui.shell.toast('已复制为「' + copy.name + '」', 'ok');
      onChange();
    });
    var del = h('button', {type: 'button', id: 'tpl-del', class: 'small'}, '删除');
    del.disabled = !st.current;
    del.addEventListener('click', function () {
      var name = st.current;
      if (!name) return;
      LCMS.ui.shell.ask('删除报告模板', '删除模板「' + name + '」？之后导出的报告改用内置的默认模板。已导出的模板文件不受影响。', '删除', '取消').then(function (yes) {
        if (!yes) return;
        st.templates = st.templates.filter(function (t) { return t.name !== name; });
        select('');
        LCMS.ui.shell.toast('已删除报告模板「' + name + '」', 'ok');
        onChange();
      });
    });
    var inp = h('input', {type: 'file', accept: '.json,application/json', id: 'file-template', style: {display: 'none'}});
    inp.addEventListener('change', function () {
      var f = inp.files && inp.files[0];
      if (f) importFile(f);
      inp.value = '';
    });
    var imp = h('button', {type: 'button', id: 'tpl-import', class: 'small'}, '导入…');
    imp.addEventListener('click', function () { inp.click(); });
    var exp = h('button', {type: 'button', id: 'tpl-export', class: 'small'}, '导出…');
    exp.addEventListener('click', exportFile);
    return h('section', {class: 'card help-target', id: 'tpl-card'},
      headRow(h('h2', null, '报告模板'), helpBtn('exp-template', '报告模板')),
      h('div', {class: 'field'}, sel, edit, add),
      h('div', {class: 'row tpl-file-row'}, dup, del, imp, inp, exp),
      h('p', {class: 'hint'}, 'Word / PDF 报告的标题、页眉页脚、标题区、章节、物种表的列、开头和结尾文字及签名栏。模板保存在本机浏览器中；导出为文件后可在其他电脑导入。'),
      h('div', {id: 'tpl-msg'}));
  }

  function message(kind, text, list) {
    var box = document.getElementById('tpl-msg');
    if (!box) return;
    U.clear(box);
    box.appendChild(h('div', {class: 'notice ' + kind}, text,
      list && list.length ? h('ul', {class: 'small'}, list.map(function (w) { return h('li', null, w); })) : null));
  }

  function importFile(file) {
    return file.text().then(function (text) {
      var obj;
      try { obj = JSON.parse(text); } catch (err) {
        message('bad', '「' + file.name + '」不是有效的 JSON 文件，未导入。');
        return null;
      }
      var res;
      try { res = T.normalize(obj); } catch (err) {
        message('bad', '「' + file.name + '」不是报告模板：' + (err.message || err));
        return null;
      }
      var tpl = res.tpl;
      // a file without a name of its own takes the file's (not the default template's name)
      var own = obj && typeof obj.name === 'string' && obj.name.trim();
      var base = own ? tpl.name.trim() : String(file.name).replace(/(\.report-template)?\.json$/i, '') || '导入的模板';
      tpl.name = freeName(base);
      st.templates.push(tpl);
      select(tpl.name);
      onChange();
      message(res.warnings.length ? 'warn' : 'ok', '已导入报告模板「' + tpl.name + '」' + (tpl.name !== base ? '（已有同名模板，改名）' : '') +
        (res.warnings.length ? '；以下内容未采用：' : '。'), res.warnings);
      LCMS.ui.shell.toast('已导入报告模板「' + tpl.name + '」', 'ok');
      return tpl;
    });
  }

  function exportFile() {
    var t = currentOrDefault();
    var data = JSON.stringify(t, null, 2) + '\n';
    var name = fileName(t.name);
    var fn = typeof LCMS.saveFile === 'function' ? LCMS.saveFile : null;
    var done = function (r) {
      if (r && (r.cancelled || r.saved === false)) return null;
      LCMS.ui.shell.toast('已导出报告模板：' + name, 'ok');
      return name;
    };
    if (fn) return Promise.resolve(fn(data, name, 'application/json')).then(done, function () { return null; });
    var url = URL.createObjectURL(new Blob([data], {type: 'application/json'}));
    var a = h('a', {href: url, download: name, style: {display: 'none'}});
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 4000);
    return Promise.resolve(done({}));
  }

  // -------------------------------------------------------------- the editor
  /** Edit the template named name, or a new one (the default template's content, named after
   *  base) where there is none of that name. */
  function openEditor(name, base) {
    var src = name ? byName(name) : null;
    var tpl = JSON.parse(JSON.stringify(src || T.defaultTemplate()));
    if (!src) tpl.name = freeName(base || '新模板');
    openEditorWith(tpl, src ? src.name : null);
    var first = document.getElementById('tpl-name');
    if (first) first.focus();
  }
  function editing() { return !!ed; }

  function closeEditor(force) {
    if (!ed) return Promise.resolve(true);
    var go = ed.dirty && !force ? LCMS.ui.shell.ask('放弃修改', '放弃对模板「' + ed.tpl.name + '」的修改？', '放弃', '继续编辑') : Promise.resolve(true);
    return go.then(function (yes) {
      if (!yes) return false;
      ed = null;
      onChange();
      return true;
    });
  }

  function editedTemplate() {
    var t = JSON.parse(JSON.stringify(ed.tpl));
    t.species_columns = ed.cols.filter(function (c) { return c.on; }).map(function (c) { return c.id; });
    return t;
  }

  function save() {
    var t = editedTemplate();
    var name = String(t.name || '').trim();
    var err = !name ? '请填写模板名称。'
      : name === DEFAULT_NAME ? '「' + DEFAULT_NAME + '」是内置模板的名称，请换一个。'
      : name !== ed.orig && byName(name) ? '已有名为「' + name + '」的模板，请换一个名称。'
      : !t.species_columns.length ? '物种表至少要有一列。' : '';
    var box = document.getElementById('tpl-err');
    if (err) {
      if (box) U.clear(box).appendChild(h('div', {class: 'notice bad'}, err));
      return null;
    }
    t.name = name;
    var res = T.normalize(t);
    if (ed.orig) st.templates = st.templates.map(function (x) { return x.name === ed.orig ? res.tpl : x; });
    else st.templates.push(res.tpl);
    ed = null;
    select(name);
    onChange();
    if (res.warnings.length) message('warn', '已保存报告模板「' + name + '」；以下内容按限制处理：', res.warnings);
    LCMS.ui.shell.toast('已保存报告模板「' + name + '」', 'ok');
    return res.tpl;
  }

  var previewSoon = U.debounce(function () { drawPreview(); }, 150);
  /** The template was changed: the model is up to date, the preview follows. */
  function changed() {
    if (!ed) return;
    ed.dirty = true;
    previewSoon();
  }

  function textInput(id, key, attrs) {
    var el = h(attrs && attrs.rows ? 'textarea' : 'input', Object.assign({id: id, type: attrs && attrs.rows ? null : 'text'}, attrs || {}));
    el.value = ed.tpl[key] || '';
    var d = U.onText(el, function () { ed.tpl[key] = el.value; changed(); }, 0);
    el.addEventListener('focus', function () { lastField = {el: el, flush: d.flush}; });
    return el;
  }

  function moveBtns(list, i, cls, redraw) {
    var up = h('button', {type: 'button', class: 'small ' + cls + '-up', title: '上移', 'aria-label': '上移'}, '↑');
    var dn = h('button', {type: 'button', class: 'small ' + cls + '-down', title: '下移', 'aria-label': '下移'}, '↓');
    up.disabled = i === 0;
    dn.disabled = i === list.length - 1;
    up.addEventListener('click', function () { var x = list[i]; list[i] = list[i - 1]; list[i - 1] = x; changed(); redraw(i - 1, 'up'); });
    dn.addEventListener('click', function () { var x = list[i]; list[i] = list[i + 1]; list[i + 1] = x; changed(); redraw(i + 1, 'down'); });
    return [up, dn];
  }
  function refocus(box, i, cls, dir) {
    var rows = box.querySelectorAll('li');
    var b = rows[i] && rows[i].querySelector('.' + cls + '-' + dir);
    if (b && !b.disabled) b.focus();
    else if (rows[i]) { var o = rows[i].querySelector('button:not([disabled])'); if (o) o.focus(); }
  }

  function sectionList() {
    var box = h('ol', {id: 'tpl-sections', class: 'tpl-list'});
    var labels = {};
    T.SPEC.sections.forEach(function (s) { labels[s[0]] = s[1]; });
    var draw = function (focusAt, dir) {
      U.clear(box);
      ed.tpl.sections.forEach(function (sec, i) {
        var on = h('input', {type: 'checkbox', class: 'tpl-sec-on', 'aria-label': '包含「' + labels[sec.id] + '」'});
        on.checked = sec.include;
        on.addEventListener('change', function () { sec.include = on.checked; changed(); });
        var head = h('input', {type: 'text', class: 'tpl-sec-head', placeholder: labels[sec.id], 'aria-label': '「' + labels[sec.id] + '」的标题'});
        head.value = sec.heading || '';
        var d = U.onText(head, function () { sec.heading = head.value.trim(); changed(); }, 0);
        head.addEventListener('focus', function () { lastField = {el: head, flush: d.flush}; });
        box.appendChild(h('li', {dataset: {id: sec.id}}, h('label', {class: 'tpl-sec-name'}, on, labels[sec.id]), head,
          moveBtns(ed.tpl.sections, i, 'tpl-sec', draw)));
      });
      if (focusAt !== undefined) refocus(box, focusAt, 'tpl-sec', dir);
    };
    draw();
    return box;
  }

  function columnList() {
    var box = h('ol', {id: 'tpl-columns', class: 'tpl-list'});
    var labels = {};
    T.SPEC.species_columns.forEach(function (c) { labels[c[0]] = c[1]; });
    var draw = function (focusAt, dir) {
      U.clear(box);
      ed.cols.forEach(function (c, i) {
        var on = h('input', {type: 'checkbox', class: 'tpl-col-on'});
        on.checked = c.on;
        on.addEventListener('change', function () { c.on = on.checked; changed(); });
        box.appendChild(h('li', {dataset: {id: c.id}}, h('label', {class: 'tpl-col-name'}, on, labels[c.id] + (c.id === 'target' ? '（有样品信息时）' : '')),
          moveBtns(ed.cols, i, 'tpl-col', draw)));
      });
      if (focusAt !== undefined) refocus(box, focusAt, 'tpl-col', dir);
    };
    draw();
    return box;
  }

  function infoTable() {
    var body = h('tbody');
    var draw = function () {
      U.clear(body);
      if (!ed.tpl.info.length) body.appendChild(h('tr', null, h('td', {colspan: 3, class: 'hint'}, '没有附加信息。')));
      ed.tpl.info.forEach(function (r, i) {
        var lab = h('input', {type: 'text', class: 'tpl-info-label', placeholder: '项目，如 批号', 'aria-label': '附加信息 ' + (i + 1) + ' 的项目'});
        lab.value = r.label;
        var dl = U.onText(lab, function () { r.label = lab.value; changed(); }, 0);
        lab.addEventListener('focus', function () { lastField = {el: lab, flush: dl.flush}; });
        var val = h('input', {type: 'text', class: 'tpl-info-value', placeholder: '内容，可用占位符', 'aria-label': '附加信息 ' + (i + 1) + ' 的内容'});
        val.value = r.value;
        var dv = U.onText(val, function () { r.value = val.value; changed(); }, 0);
        val.addEventListener('focus', function () { lastField = {el: val, flush: dv.flush}; });
        var del = h('button', {type: 'button', class: 'small link tpl-info-del', 'aria-label': '删除附加信息 ' + (i + 1)}, '删除');
        del.addEventListener('click', function () { ed.tpl.info.splice(i, 1); changed(); draw(); });
        body.appendChild(h('tr', null, h('td', null, lab), h('td', null, val), h('td', null, del)));
      });
    };
    draw();
    var add = h('button', {type: 'button', class: 'small', id: 'tpl-info-add'}, '添加一行');
    add.addEventListener('click', function () {
      if (ed.tpl.info.length >= 20) { LCMS.ui.shell.toast('附加信息最多 20 行', 'warn'); return; }
      ed.tpl.info.push({label: '', value: ''});
      changed();
      draw();
      var labs = body.querySelectorAll('.tpl-info-label');
      if (labs.length) labs[labs.length - 1].focus();
    });
    return [h('table', {class: 'grid static tpl-info', id: 'tpl-info'},
      h('thead', null, h('tr', null, h('th', null, '项目'), h('th', null, '内容'), h('th', null, ''))), body), add];
  }

  function insertPlaceholder(name) {
    var t = '{' + name + '}';
    var f = lastField;
    if (!f || !document.body.contains(f.el)) {
      LCMS.ui.shell.toast('先单击要插入的文字框', 'warn');
      return;
    }
    var el = f.el, a = el.selectionStart, b = el.selectionEnd;
    if (typeof a !== 'number') { a = b = el.value.length; }
    el.value = el.value.slice(0, a) + t + el.value.slice(b);
    el.focus();
    el.setSelectionRange(a + t.length, a + t.length);
    el.dispatchEvent(new Event('input', {bubbles: true}));
    if (f.flush) f.flush();
  }

  function previewValues() {
    var sum = (LCMS.ui.exporter && LCMS.ui.exporter.lastSummary && LCMS.ui.exporter.lastSummary()) || {};
    var v = T.values(S.bundle, Object.assign({generated_at: U.nowIso(), reviewer: S.review.reviewer || ''}, sum));
    if (!S.bundle) {   // before processing: the names stand for their values
      Object.keys(T.SPEC.placeholders).forEach(function (k) { if (k !== '标题') v[k] = '〔' + k + '〕'; });
    }
    return v;
  }

  function drawPreview() {
    var box = document.getElementById('tpl-preview');
    if (!box || !ed) return;
    var o = T.outline(editedTemplate(), previewValues());
    U.clear(box);
    box.appendChild(h('div', {class: 'tpl-pv-page'},
      o.header ? h('div', {class: 'tpl-pv-header small muted'}, o.header) : null,
      h('div', {class: 'tpl-pv-title'}, o.title),
      o.fields.length || o.info.length ? h('table', {class: 'tpl-pv-kv'}, h('tbody', null,
        o.fields.map(function (f) { return h('tr', null, h('th', null, f), h('td', {class: 'muted'}, '…')); }),
        o.info.map(function (r) { return h('tr', null, h('th', null, r[0]), h('td', null, r[1])); }))) : null,
      o.intro.map(function (p) { return h('p', {class: 'tpl-pv-p'}, p); }),
      h('ol', {class: 'tpl-pv-sections'}, o.sections.map(function (s) {
        return h('li', {dataset: {id: s.id}}, s.heading,
          s.id === 'species' ? h('div', {class: 'small muted'}, '物种表的列：' + o.columns.join('｜')) : null);
      })),
      o.closing.map(function (p) { return h('p', {class: 'tpl-pv-p'}, p); }),
      o.signatures.length ? h('table', {class: 'tpl-pv-sign'}, h('tbody', null,
        h('tr', null, h('th', null, '职责'), h('th', null, '签名'), h('th', null, '日期')),
        o.signatures.map(function (r) { return h('tr', null, h('td', null, r), h('td'), h('td')); }))) : null,
      h('div', {class: 'tpl-pv-footer small muted'}, (o.footer ? o.footer + '  ' : '') + '第 1 页')));
    var warn = document.getElementById('tpl-warn');
    if (warn) {
      U.clear(warn);
      if (o.unknown.length) warn.appendChild(h('div', {class: 'notice warn'}, '未知的占位符（报告中按原文写出）：' +
        o.unknown.map(function (u) { return '{' + u + '}'; }).join('、')));
    }
  }

  function editor() {
    var t = ed.tpl;
    var numbering = h('select', {id: 'tpl-numbering'},
      h('option', {value: 'chinese'}, '一、二、三、'), h('option', {value: 'arabic'}, '1. 2. 3.'), h('option', {value: 'none'}, '不编号'));
    numbering.value = t.numbering;
    numbering.addEventListener('change', function () { t.numbering = numbering.value; changed(); });
    var fields = h('div', {class: 'tpl-fields', id: 'tpl-fields'}, T.SPEC.title_fields.map(function (f) {
      var cb = h('input', {type: 'checkbox', class: 'tpl-field', dataset: {id: f[0]}});
      cb.checked = t.title_fields.indexOf(f[0]) >= 0;
      cb.addEventListener('change', function () {
        t.title_fields = T.SPEC.title_fields.map(function (x) { return x[0]; }).filter(function (id) {
          return id === f[0] ? cb.checked : t.title_fields.indexOf(id) >= 0;
        });
        changed();
      });
      return h('label', {class: 'tpl-check'}, cb, f[1]);
    }));
    var sig = h('input', {type: 'text', id: 'tpl-signatures', placeholder: '例：编制、审核、批准（留空：没有签名栏）'});
    sig.value = t.signatures.join('、');
    var ds = U.onText(sig, function () {
      t.signatures = sig.value.split(/[、,，;；\n]+/).map(function (x) { return x.trim(); }).filter(Boolean);
      changed();
    }, 0);
    sig.addEventListener('focus', function () { lastField = {el: sig, flush: ds.flush}; });
    var cancel = h('button', {type: 'button', id: 'tpl-cancel'}, '取消');
    cancel.addEventListener('click', function () { closeEditor(false); });
    var reset = h('button', {type: 'button', id: 'tpl-reset'}, '恢复默认内容');
    reset.addEventListener('click', function () {
      LCMS.ui.shell.ask('恢复默认内容', '把正在编辑的模板恢复为内置默认模板的内容（名称不变）？', '恢复', '取消').then(function (yes) {
        if (!yes) return;
        var name = ed.tpl.name, orig = ed.orig;
        openEditorWith(Object.assign(T.defaultTemplate(), {name: name}), orig);
        ed.dirty = true;
      });
    });
    var saveBtn = h('button', {type: 'button', class: 'primary', id: 'tpl-save'}, '保存模板');
    saveBtn.addEventListener('click', function () {
      if (lastField && lastField.flush) lastField.flush();
      save();
    });
    var ph = h('div', {class: 'tpl-ph-list', id: 'tpl-ph'}, Object.keys(T.SPEC.placeholders).map(function (k) {
      var b = h('button', {type: 'button', class: 'small tpl-ph', dataset: {name: k}, title: T.SPEC.placeholders[k]}, '{' + k + '}');
      // keep the text field's caret: the button does not take the focus on a mouse press
      b.addEventListener('mousedown', function (e) { e.preventDefault(); });
      b.addEventListener('click', function () { insertPlaceholder(k); });
      return b;
    }));
    var form = h('div', {class: 'tpl-form'},
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-basic'}, h('legend', null, '名称、标题与页眉页脚', helpBtn('tpl-basic', '名称、标题与页眉页脚')),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '模板名称'), textInput('tpl-name', 'name', {maxlength: 60})),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '报告标题'), textInput('tpl-title', 'title', {placeholder: '留空：' + DEFAULT_TITLE})),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '页眉'), textInput('tpl-header', 'header_text', {placeholder: '留空：没有页眉'})),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '页脚'), textInput('tpl-footer', 'footer_text', {placeholder: '留空：只有页码'}))),
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-titleblock'}, h('legend', null, '标题区', helpBtn('tpl-titleblock', '标题区')),
        h('p', {class: 'hint'}, '显示的项目：'), fields,
        h('p', {class: 'hint'}, '附加信息（列在上述项目之后）：'), infoTable()),
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-text'}, h('legend', null, '开头、结尾与签名栏', helpBtn('tpl-text', '开头、结尾与签名栏')),
        h('label', {class: 'tpl-ta'}, h('span', {class: 'lbl'}, '开头文字（标题区之后；空一行分段）'), textInput('tpl-intro', 'intro', {rows: 3})),
        h('label', {class: 'tpl-ta'}, h('span', {class: 'lbl'}, '结尾文字（全部章节之后）'), textInput('tpl-closing', 'closing', {rows: 3})),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '签名栏'), sig)),
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-sections'}, h('legend', null, '章节', helpBtn('tpl-sections', '章节')),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '编号'), numbering),
        h('p', {class: 'hint'}, '勾选 = 写入报告；标题留空用默认标题；↑↓ 调整顺序。'), sectionList()),
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-columns'}, h('legend', null, '物种表的列', helpBtn('tpl-columns', '物种表的列')),
        h('p', {class: 'hint'}, '勾选 = 显示；↑↓ 调整顺序。用于「物种结果（最终）」一节的表格。'), columnList()));
    var side = h('div', {class: 'tpl-side'},
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-ph'}, h('legend', null, '占位符', helpBtn('tpl-placeholders', '占位符')),
        h('p', {class: 'hint'}, '先单击要写入的文字框，再单击占位符插入；导出报告时换成本次结果的值。'), ph),
      h('fieldset', {class: 'tpl-group', id: 'tpl-g-preview'}, h('legend', null, '预览（报告的结构）'),
        h('div', {id: 'tpl-warn'}),
        h('div', {id: 'tpl-preview', class: 'tpl-preview'})));
    return h('section', {class: 'card tpl-editor', id: 'tpl-editor'},
      h('div', {class: 'tpl-head'},
        headRow(h('h2', null, ed.orig ? '编辑报告模板「' + ed.orig + '」' : '新建报告模板'), helpBtn('tpl-editor', '报告模板编辑器')),
        h('div', {class: 'tpl-actions'}, cancel, reset, saveBtn)),
      ed.orig ? null : h('p', {class: 'hint'}, '内置的默认模板不能修改：从它的内容开始，保存后成为一个新模板，并选为报告使用的模板。'),
      h('div', {id: 'tpl-err'}),
      h('div', {class: 'tpl-grid'}, form, side));
  }

  function openEditorWith(tpl, orig) {
    var on = tpl.species_columns.slice();
    var cols = on.concat(T.SPEC.species_columns.map(function (c) { return c[0]; }).filter(function (c) { return on.indexOf(c) < 0; }))
      .map(function (c) { return {id: c, on: on.indexOf(c) >= 0}; });
    ed = {orig: orig, tpl: tpl, cols: cols, dirty: false};
    lastField = null;
    onChange();
  }

  /** The editor's element (the export page draws it in place of its cards), its preview drawn. */
  /** The placeholders a report written now would leave as written: the chosen template's and
   *  those of the export page's title. */
  function unknownPlaceholders(exportTitle) {
    var v = {};
    Object.keys(T.SPEC.placeholders).forEach(function (k) { if (k !== '标题') v[k] = ''; });
    var u = T.outline(currentOrDefault(), v).unknown;
    if (exportTitle) T.fill(exportTitle, v, u);
    return u;
  }

  function editorElement() {
    var el = editor();
    setTimeout(drawPreview, 0);
    return el;
  }

  LCMS.ui.reportTemplate = {
    current: current,
    title: title,
    card: card,
    editing: editing,
    editor: editorElement,
    openEditor: openEditor,
    closeEditor: closeEditor,
    save: save,
    importFile: importFile,
    exportFile: exportFile,
    select: select,
    names: function () { return st.templates.map(function (t) { return t.name; }); },
    unknownPlaceholders: unknownPlaceholders,
    onChange: function (fn) { onChange = fn; }
  };
})();

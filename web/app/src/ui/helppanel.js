/* lcmsdeconv web page: the explanation of an option in a panel at the right edge (#help-panel).
 *
 * Every option of the page has a small "?" button made by LCMS.help.trigger(id); a click shows
 * the option's entry in the panel, a second click on the same button closes it, a click on
 * another option's button changes the content in place. Entries: LCMS.helpText[id]
 * (ui/helptext.js), and for "setting:<key>" the method's settings row (LCMS.ui.settings.row: its
 * name, help text, values, type and range, from the engine's settings registry). The panel shows
 * the name, the key, what the option does, its facts (current value, method value, default, type,
 * unit, range), when to change it, and an excerpt of the documentation section that explains it
 * with a link that opens that section on the 说明 tab. The facts follow edits while it is open.
 * Where several options share a documentation section, the excerpt is the paragraph, list item or
 * table row of that section that names the option (its key or its name); none: only the link.
 *
 * Windows of DOCK_MIN px and wider: the panel is a column beside the tabs (body.help-docked) and
 * the page stays usable; the plots and the 2D map take the new width through their own
 * ResizeObservers. Layouts that follow the page's width move the options when the panel docks or
 * goes (the 处理 tab's two columns become one): the "?" that opened or closes it keeps its place
 * in the window. Narrower windows: it lies over the page (.is-overlay, aria-modal) with a scrim,
 * the rest of the page inert; a click on the scrim or a tab switch closes it.
 * Copies of one option's "?" (one per row, say) can carry an instance (opts.instance): when the
 * page draws them again, the copy of the same instance takes the place of the one that opened the
 * panel (its mark, a second click closing, the focus coming back), not the first copy.
 * Focus: over the page the panel takes it (its text, #help-body, which the arrow and page keys
 * scroll). Docked, a "?" pressed from the keyboard moves it into the panel and a mouse click
 * leaves it on the "?", so the page's keys keep working; from the panel Shift+Tab on its first
 * control goes back to the "?" and Tab on its last one to the control after the "?".
 * Keys: Esc in the panel closes it and gives the focus back to the "?" button (shell.js closes it
 * from the page; see there). Other keys pressed in the panel do not reach the page's single-key
 * shortcuts (review J/K, digits, N, T; the 2D map's Space); with Ctrl, Alt or Meta they do
 * (Alt+1..8, Ctrl+S).
 * Bus: help:changed {id, open, docked}. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, h = U.h;

  /** Window width (px) from which the panel docks beside the tabs instead of covering them. */
  var DOCK_MIN = 1200;
  /** About this many characters of the documentation section are shown in the panel. */
  var EXCERPT_MAX = 300;
  // made inert while the panel lies over the page (not the panel, the error dialog or the toasts)
  var INERT_SEL = ['header.topbar', '#notices', '#main', 'footer.statusbar'];
  var TYPE_ZH = {bool: '开关', int: '整数', float: '数值', choice: '选项', str: '文本', list: '列表', json: 'JSON'};

  var st = {
    id: null,          // the entry shown (null: closed)
    from: null,        // the element that opened it (its "?" button)
    inst: null,        // that "?"'s instance (data-help-instance) among copies of its id, or null
    docked: true,      // mode of the open panel
    tab: null,         // the tab shown when the panel last saw a tab switch
    marked: [],        // elements with .help-current
    inerted: [],       // elements made inert by the overlay
    rowSeen: null,     // whether the shown entry's settings row existed when it was drawn
    excerpts: {},      // "page#anchor|max|names" -> excerpt
    mo: null, raf: 0, factsRaf: 0
  };
  var mq = null;
  try { mq = window.matchMedia ? window.matchMedia('(min-width: ' + DOCK_MIN + 'px)') : null; } catch (err) { mq = null; }

  function byId(id) { return document.getElementById(id); }
  function texts() { return LCMS.helpText || {}; }
  function wide() { return mq ? mq.matches : (window.innerWidth || 0) >= DOCK_MIN; }
  function cssEscape(s) { return window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\\]]/g, '\\$&'); }
  function triggersOf(id) {
    return Array.prototype.slice.call(document.querySelectorAll('[data-help="' + cssEscape(id) + '"]'));
  }
  function visible(el) {
    return !!el && el.isConnected && el.getClientRects().length > 0 && !(el.closest && el.closest('[inert]'));
  }
  function isSettingId(id) { return /^setting:/.test(String(id || '')); }
  function settings() {
    var S = LCMS.ui.settings;
    return S && typeof S.row === 'function' ? S : null;
  }
  function settingRow(key) { var S = settings(); return S && key ? S.row(key) || null : null; }

  // ------------------------------------------------------------------ entries
  /** The entry of a help id: LCMS.helpText[id]; for "setting:<key>" the settings row's text
   *  (and any helpText fields for that id over it). null when there is none. */
  function entry(id) {
    if (!id) return null;
    var own = texts()[id] || null;
    if (isSettingId(id)) {
      var key = String(id).slice(8), row = settingRow(key);
      if (!row && !own) return null;
      var S = settings();
      var name = row && S && typeof S.helpLabel === 'function' ? S.helpLabel(row) : row && (row.label_zh || row.key);
      var base = row ? {title_zh: name, what_zh: row.help_zh || '', doc: row.doc || null,
                        group_zh: row.group_zh || '', advanced: !!row.advanced}
        : {title_zh: key};
      return Object.assign(base, own || {}, {setting: key, key: (own && own.key) || key});
    }
    return own ? Object.assign({}, own) : null;
  }
  function defaultLabel(id) {
    var e = entry(id);
    return (e && e.title_zh) || String(id);
  }
  /** Every help id the page knows: the help texts' keys and "setting:<key>" of the shown rows. */
  function ids() {
    var seen = {}, out = [];
    var add = function (k) { if (!seen[k]) { seen[k] = 1; out.push(k); } };
    Object.keys(texts()).forEach(add);
    var S = settings();
    if (S && typeof S.rows === 'function') S.rows().forEach(function (r) { add('setting:' + r.key); });
    return out;
  }

  // ------------------------------------------------------------------ documentation excerpt
  function docPages() {
    var D = window.LCMS_DOCS || LCMS.docs || null;
    var pages = D && D.pages ? D.pages : [];
    if (!Array.isArray(pages)) pages = Object.keys(pages).map(function (k) { return Object.assign({id: k}, pages[k]); });
    return pages.filter(function (p) { return p && p.id; });
  }
  function pageOf(id) {
    var key = String(id || '').replace(/\.md$/i, '').toLowerCase();
    return docPages().find(function (p) { return String(p.id).toLowerCase() === key; }) || null;
  }
  /** A page's html as an inert fragment: nothing in it loads or runs, and only its text is used. */
  function fragment(html) {
    var t = document.createElement('template');
    t.innerHTML = html || '';
    return t.content;
  }
  function levelOf(n) { var m = n && n.nodeType === 1 && /^H([1-6])$/.exec(n.tagName); return m ? Number(m[1]) : 0; }
  function headingText(n) { return n.textContent.replace(/\s*\{#[^}]*\}\s*$/, '').trim(); }
  function squash(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }
  // the text of one block of a section as lines: a paragraph, a list item, a table row each
  function blockLines(n, out) {
    if (n.nodeType === 3) { var t = squash(n.textContent); if (t) out.push(t); return; }
    if (n.nodeType !== 1 || /^(SCRIPT|STYLE|TEMPLATE)$/.test(n.tagName)) return;
    if (n.tagName === 'UL' || n.tagName === 'OL') {
      Array.prototype.forEach.call(n.children, function (li) { var t = squash(li.textContent); if (t) out.push('• ' + t); });
      return;
    }
    if (n.tagName === 'TABLE') {
      Array.prototype.forEach.call(n.querySelectorAll('tr'), function (tr) {
        if (tr.parentNode && tr.parentNode.tagName === 'THEAD') return;
        var cells = Array.prototype.map.call(tr.children, function (c) { return squash(c.textContent); }).filter(Boolean);
        if (cells.length) out.push(cells[0] + (cells.length > 1 ? '：' + cells.slice(1).join('，') : ''));
      });
      return;
    }
    var s = squash(n.textContent);
    if (s) out.push(s);
  }
  /** The documentation section "page#anchor" (or the opening of the page "page") as lines of
   *  text (a paragraph, a list item, a table row each), up to the next heading of the same or a
   *  higher level. -> {page, anchor, page_title, heading, lines, found}. */
  function sectionOf(target) {
    var t = String(target || '').replace(/^#?doc:/, '');
    var at = t.indexOf('#');
    var pid = at >= 0 ? t.slice(0, at) : t, anchor = at >= 0 ? t.slice(at + 1) : '';
    var out = {page: '', anchor: '', page_title: '', heading: '', lines: [], found: false};
    var page = pageOf(pid);
    if (!page) return out;
    out.page = page.id;
    out.page_title = page.title || page.id;
    var root = fragment(page.html);
    var heads = Array.prototype.slice.call(root.querySelectorAll('h1, h2, h3, h4, h5, h6'));
    var hd = null;
    if (anchor) {
      var low = anchor.toLowerCase();
      hd = heads.find(function (x) { return x.id === anchor; }) || heads.find(function (x) {
        var id = String(x.id || '').toLowerCase();
        return id === low || id === low.replace(/-/g, '_') || id === low.replace(/_/g, '-');
      }) || null;
      if (!hd) return out;
      out.anchor = hd.id;
      out.heading = headingText(hd);
    } else {
      hd = heads.find(function (x) { return levelOf(x) === 1; }) || null;
    }
    out.found = true;
    // a section: up to the next heading of its level or higher; a page: its opening paragraphs
    var lv = anchor ? levelOf(hd) : 6;
    for (var n = hd ? hd.nextSibling : root.firstChild; n; n = n.nextSibling) {
      var l = levelOf(n);
      if (l && l <= lv) break;
      blockLines(n, out.lines);
    }
    return out;
  }
  function sectionCached(target) {
    var k = 'sec|' + target;
    if (!st.excerpts[k]) st.excerpts[k] = sectionOf(target);
    return st.excerpts[k];
  }
  function reEscape(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function plain(s) { return String(s || '').replace(/[\s/、，,·・]+/g, '').toLowerCase(); }
  // a name without its closing remark in brackets: 判别（筛选） -> 判别
  function baseName(s) { return String(s || '').replace(/\s*[（(][^（()）]*[）)]\s*$/, '').trim(); }
  /** The lines of a section that name an option: its key (a.b.c also as a.<信号>.c, the docs'
   *  way of writing one key of several groups) first, else its name at the start of a line
   *  ("名称：…", a table row's first cell). */
  function namingLines(lines, names) {
    var keys = (names.keys || []).filter(Boolean).map(function (k) {
      var parts = String(k).split('.');
      var src = parts.map(reEscape).join('\\.');
      if (parts.length >= 3) src += '|' + reEscape(parts[0]) + '\\.[^.\\s]+\\.' + parts.slice(2).map(reEscape).join('\\.');
      return new RegExp('(^|[^\\w.])(' + src + ')(?![\\w])');
    });
    var byKey = lines.filter(function (ln) { return keys.some(function (re) { return re.test(ln); }); });
    if (byKey.length) return byKey;
    var labels = (names.labels || []).map(function (x) { return plain(baseName(x)); }).filter(function (x) { return x.length >= 2; });
    if (!labels.length) return [];
    return lines.filter(function (ln) {
      var m = /^(?:•\s*)?([^：]{1,40})：/.exec(ln);
      if (!m) return false;
      var stem = plain(baseName(m[1]));
      return stem.length >= 2 && labels.some(function (lab) { return stem.indexOf(lab) === 0 || lab.indexOf(stem) === 0; });
    });
  }
  /** The start of the documentation section "page#anchor" (or of the page "page"), about `max`
   *  characters ("…" where cut). With `names` ({keys, labels}: a section several options share)
   *  only the lines that name the option, none when no line does.
   *  -> {page, anchor, page_title, heading, text, found}. */
  function excerpt(target, max, names) {
    var lim = max > 0 ? max : EXCERPT_MAX;
    var sec = sectionCached(String(target || ''));
    var out = {page: sec.page, anchor: sec.anchor, page_title: sec.page_title, heading: sec.heading, text: '', found: sec.found};
    if (!sec.found) return out;
    var lines = names && sec.anchor ? namingLines(sec.lines, names) : sec.lines;
    var taken = [], more = false, len = 0;
    for (var i = 0; i < lines.length; i++) {
      if (len >= lim) { more = true; break; }
      taken.push(lines[i]);
      len += lines[i].length + 1;
    }
    var text = taken.join('\n');
    if (text.length > lim) { text = text.slice(0, lim).replace(/\s+$/, ''); more = true; }
    out.text = text + (more && text ? '…' : '');
    return out;
  }
  function excerptOf(target, max, names) {
    var k = target + '|' + (max || 0) + '|' + (names ? JSON.stringify(names) : '');
    if (!st.excerpts[k]) st.excerpts[k] = excerpt(target, max, names);
    return st.excerpts[k];
  }
  function docKey(t) { return String(t || '').replace(/^#?doc:/, '').toLowerCase().replace(/_/g, '-'); }
  /** How many options' entries point at the documentation target `t`. */
  function docShare(t) {
    var k = docKey(t), n = 0;
    ids().forEach(function (id) { var e = entry(id); if (e && e.doc && docKey(e.doc) === k) n++; });
    return n;
  }

  // ------------------------------------------------------------------ content
  function shown(v) { return v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && !v.length); }
  function numText(x) { return x === null || x === undefined || x === '' ? null : String(x); }
  function between(lo, hi, prefix) {
    if (lo !== null && hi !== null) return prefix + lo + ' – ' + hi;
    if (lo !== null) return prefix + '≥ ' + lo;
    if (hi !== null) return prefix + '≤ ' + hi;
    return '';
  }
  function typeText(row) {
    if (row.editor === 'tic_exclude') return '条目列表';
    var t = TYPE_ZH[row.type] || row.type || '';
    if (row.type === 'list' && row.item_type) t += '（' + (TYPE_ZH[row.item_type] || row.item_type) + '）';
    return t;
  }
  function rangeText(row) {
    var parts = [between(numText(row.min), numText(row.max), '')];
    if (row.type === 'list') {
      if (row.length) parts.push(row.length + ' 项');
      parts.push(between(numText(row.item_min), numText(row.item_max), '每项 '));
      if (row.item_nullable) parts.push(row.length === 2 ? '任一端可留空' : '项可留空');
    }
    if (row.max_items) parts.push('最多 ' + row.max_items + ' 条');
    return parts.filter(Boolean).join('；');
  }
  function choicesText(row) {
    if (Array.isArray(row.choices) && row.choices.length) {
      return row.choices.map(function (c) { return c.label_zh || String(c.value); }).join('、');
    }
    if (Array.isArray(row.item_choices) && row.item_choices.length) {
      return row.item_choices.map(function (c) { return c && typeof c === 'object' ? (c.label_zh || String(c.value)) : String(c); }).join('、');
    }
    return '';
  }
  /** The current value of a control of the page, as its user sees it. */
  function controlValue(id) {
    var el = byId(id);
    if (!el) return null;
    if (el.tagName === 'SELECT') {
      var o = el.options[el.selectedIndex];
      return o ? o.textContent.trim() : '';
    }
    if (el.type === 'checkbox' || el.type === 'radio') return el.checked ? '开' : '关';
    if (el.type === 'file') return el.files && el.files.length ? el.files[0].name : '（未选择）';
    if ('value' in el && el.tagName !== 'BUTTON') return el.value === '' ? '（空）' : String(el.value);
    return el.textContent.trim();
  }
  /** The choices a select of the page offers, as its user sees them; '' for any other control. */
  function controlChoices(id) {
    var el = byId(id);
    if (!el || el.tagName !== 'SELECT') return '';
    return Array.prototype.map.call(el.options, function (o) { return o.textContent.trim(); }).filter(Boolean).join('、');
  }
  function factsEl(e) {
    var items = [];
    var add = function (dt, dd) {
      if (Array.isArray(dd) ? !shown(dd[0]) : !shown(dd)) return;
      items.push(h('dt', null, dt), h('dd', null, dd));
    };
    var S = settings();
    var row = e.setting ? settingRow(e.setting) : null;
    if (row) {
      var disp = function (v) { return typeof S.display === 'function' ? S.display(row, v) : String(v); };
      if (e.value_of) {
        // a control of the page stands for the row (cli.assume_polarity: 未标极性的扫描按): its
        // value, the entry's default and the choices that control offers, not the row's
        add('当前值', controlValue(e.value_of));
        add('默认值', e.default_zh || (row.default !== undefined ? disp(row.default) : ''));
      } else {
        var changed = typeof S.isChanged === 'function' && S.isChanged(row.key);
        add('当前值', [disp(typeof S.value === 'function' ? S.value(row.key) : row.value),
                       changed ? h('span', {class: 'chip chip-warn'}, '已修改') : null]);
        add('方法中的值', disp(row.value));
        if (row.default !== undefined) add('默认值', disp(row.default));
      }
      add('类型', typeText(row));
      add('单位', row.unit || '');
      add('范围', rangeText(row));
      add('可选值', (e.value_of && controlChoices(e.value_of)) || choicesText(row));
      if (!e.value_of && (row.nullable === true || row.nullable === false)) add('可留空', row.nullable ? '是' : '否');
    } else {
      // an action (a button that does something once) has no default
      if (!e.action) add('默认值', e.default_zh);
      add('类型', e.type_zh);
      add('单位', e.unit);
      add('范围', e.range_zh);
      if (e.value_of) add('当前值', controlValue(e.value_of));
    }
    return items.length ? h('dl', {class: 'help-facts'}, items) : null;
  }
  function docLink(target, x, main) {
    var name = (x.page_title || String(target).split('#')[0]) + (x.heading ? ' › ' + x.heading : '');
    return h('a', {href: '#doc:' + target, class: main ? 'help-doclink' : null, dataset: {doc: target}},
             main ? '在「说明」页打开：' + name : name);
  }
  // what names an option in the documentation: its key(s) and its name(s)
  function namesOf(e) {
    var keys = [e.setting, e.key].filter(function (k) { return k && /^[a-z_]+(\.[a-z_*]+)+$/i.test(k); });
    var row = e.setting ? settingRow(e.setting) : null;
    var labels = [e.title_zh, row && row.label_zh].filter(Boolean);
    return {keys: keys.filter(function (k, i) { return keys.indexOf(k) === i; }), labels: labels.filter(function (k, i) { return labels.indexOf(k) === i; })};
  }
  function docEl(e) {
    var see = [].concat(e.see || []).filter(Boolean);
    if (!e.doc && !see.length) return null;
    var sec = h('section', {class: 'help-doc', 'aria-labelledby': 'help-doc-title'}, h('h3', {id: 'help-doc-title'}, '说明文档'));
    if (e.doc) {
      // a section other options point at too: only what it says about this one
      var x = excerptOf(e.doc, EXCERPT_MAX, docShare(e.doc) > 1 ? namesOf(e) : null);
      if (x.text) sec.appendChild(h('blockquote', {class: 'help-excerpt'}, x.text));
      else if (!x.found) sec.appendChild(h('p', {class: 'help-missing'}, '说明文档中没有找到这一节。'));
      sec.appendChild(h('p', null, docLink(e.doc, x, true)));
    }
    if (see.length) {
      var p = h('p', {class: 'help-see'}, '另见：');
      see.forEach(function (s) { p.appendChild(docLink(s, excerptOf(s, 1), false)); });
      sec.appendChild(p);
    }
    return sec;
  }
  function keyEl(id, e) {
    var p = h('p', {class: 'help-key'}, h('code', null, e && e.key ? e.key : (isSettingId(id) ? String(id).slice(8) : id)));
    if (e && isSettingId(id)) {
      if (e.group_zh) p.appendChild(h('span', null, e.group_zh));
      if (e.advanced) p.appendChild(h('span', {class: 'adv', title: '高级设置：一般无需改动'}, '高级'));
    }
    return p;
  }
  // whether the settings row an entry depends on exists now (null: it depends on none)
  function rowState(id, e) {
    var key = isSettingId(id) ? String(id).slice(8) : e && e.setting;
    return key ? !!settingRow(key) : null;
  }
  function render(keepScroll) {
    var body = byId('help-body'), title = byId('help-title');
    if (!body || !title || st.id === null) return;
    var id = st.id, e = entry(id);
    var top = keepScroll ? body.scrollTop : 0;
    U.clear(body);
    st.rowSeen = rowState(id, e);
    if (!e) {
      title.textContent = isSettingId(id) ? '设置' : '说明';
      body.appendChild(keyEl(id, null));
      body.appendChild(h('p', {class: 'help-missing'}, isSettingId(id) ? '当前方法没有这项设置。' : '暂无这一项的说明。'));
      body.scrollTop = 0;
      return;
    }
    title.textContent = e.title_zh || id;
    body.appendChild(keyEl(id, e));
    var what = [].concat(e.what_zh || []).filter(Boolean);
    if (what.length) body.appendChild(h('div', {class: 'help-text'}, what.map(function (t) { return h('p', null, String(t)); })));
    var facts = factsEl(e);
    if (facts) body.appendChild(facts);
    if (e.when_zh) body.appendChild(h('p', {class: 'help-when'}, h('strong', null, '何时修改：'), String(e.when_zh)));
    var doc = docEl(e);
    if (doc) body.appendChild(doc);
    body.scrollTop = top;
  }
  // the facts again (after an edit): only that block, unless the entry's row came or went
  function refreshFacts() {
    st.factsRaf = 0;
    var body = byId('help-body');
    if (st.id === null || !body) return;
    var e = entry(st.id);
    if (rowState(st.id, e) !== st.rowSeen || !e) { if (e || st.rowSeen !== false) render(true); return; }
    var old = body.querySelector('.help-facts');
    var neu = factsEl(e);
    if (old && neu) body.replaceChild(neu, old);
    else if (old || neu) render(true);
  }
  function factsSoon() {
    if (st.id === null || st.factsRaf) return;
    st.factsRaf = requestAnimationFrame(refreshFacts);
  }

  // ------------------------------------------------------------------ marks: aria-expanded, highlight
  function targetsOf(b) {
    var t = b && b._helpTarget;
    var list = t ? [].concat(t) : [b.closest('.help-target') || b.parentElement];
    return list.filter(function (x) { return x && x.nodeType === 1; });
  }
  function instOf(b) { return b && b.getAttribute ? b.getAttribute('data-help-instance') : null; }
  // after a redraw: the copy of the same id and instance (the same row's "?") takes the place of
  // the "?" that opened the panel, a visible one first
  function follow() {
    var f = st.from;
    if (st.id === null || st.inst === null || (f && f.isConnected)) return;
    var same = triggersOf(st.id).filter(function (b) { return instOf(b) === st.inst; });
    var b = same.find(visible) || same[0];
    if (b) st.from = b;
  }
  // the "?" whose option is highlighted: the one that opened the panel (or the copy that took its
  // place), else (after a redraw) the first visible one of the same id
  function markSource() {
    if (st.id === null) return null;
    follow();
    var f = st.from;
    if (f && f.isConnected && f.getAttribute && f.getAttribute('data-help') === st.id) return f;
    var all = triggersOf(st.id);
    return all.find(visible) || all[0] || null;
  }
  // only that "?" reads as expanded (copies of the same id elsewhere, e.g. one per plot, do not)
  function applyMarks() {
    st.raf = 0;
    var src = markSource();
    Array.prototype.forEach.call(document.querySelectorAll('[data-help]'), function (b) {
      var v = b === src ? 'true' : 'false';
      if (b.getAttribute('aria-expanded') !== v) b.setAttribute('aria-expanded', v);
    });
    var want = src ? targetsOf(src) : [];
    st.marked.forEach(function (x) { if (want.indexOf(x) < 0) x.classList.remove('help-current'); });
    want.forEach(function (x) { if (!x.classList.contains('help-current')) x.classList.add('help-current'); });
    st.marked = want;
  }
  function marksSoon() { if (!st.raf) st.raf = requestAnimationFrame(applyMarks); }
  // The page's modules draw their controls again often (rows, legends, panels): while the panel
  // is open, new "?" buttons get their aria-expanded and the highlight follows.
  function observe(on) {
    var panel = byId('help-panel');
    if (on && !st.mo && window.MutationObserver) {
      st.mo = new MutationObserver(function (recs) {
        for (var i = 0; i < recs.length; i++) {
          if (!panel || !panel.contains(recs[i].target)) { marksSoon(); return; }
        }
      });
      st.mo.observe(document.body, {childList: true, subtree: true});
    } else if (!on && st.mo) {
      st.mo.disconnect();
      st.mo = null;
    }
  }

  // ------------------------------------------------------------------ docked / over the page
  function setInert(on) {
    if (on) {
      if (st.inerted.length) return;
      INERT_SEL.forEach(function (sel) {
        var el = document.querySelector(sel);
        if (el && !el.inert) { el.inert = true; st.inerted.push(el); }
      });
    } else {
      st.inerted.forEach(function (el) { el.inert = false; });
      st.inerted = [];
    }
  }
  function applyMode() {
    var panel = byId('help-panel'), scrim = byId('help-scrim');
    var open = st.id !== null;
    st.docked = wide();
    var overlay = open && !st.docked;
    document.body.classList.toggle('help-open', open);
    document.body.classList.toggle('help-docked', open && st.docked);
    if (panel) {
      panel.classList.toggle('is-overlay', overlay);
      panel.setAttribute('aria-modal', overlay ? 'true' : 'false');
    }
    if (scrim) scrim.hidden = !overlay;
    setInert(overlay);
  }
  // Docking or closing the panel changes the page's width, and the layouts that follow it move
  // the options (the 处理 tab's two columns become one below 1100 px of page, and back): the
  // "?" keeps its place in the window, its scrolling box scrolling by as much as it moved (as far
  // as the box can). `reveal`: one still outside the box (or the window) is brought just inside.
  function scrollBoxOf(el) {
    for (var p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      var oy = getComputedStyle(p).overflowY;
      if ((oy === 'auto' || oy === 'scroll') && p.scrollHeight > p.clientHeight) return p;
    }
    return null;
  }
  function topOf(el) { return visible(el) ? el.getBoundingClientRect().top : null; }
  function holdPlace(el, top, reveal) {
    if (!visible(el)) return;
    var box = scrollBoxOf(el);
    if (box && top !== null) {
      var moved = el.getBoundingClientRect().top - top;
      if (Math.abs(moved) >= 1) box.scrollTop += moved;
    }
    if (!reveal) return;
    var r = el.getBoundingClientRect(), vh = window.innerHeight || document.documentElement.clientHeight;
    var b = box ? box.getBoundingClientRect() : {top: 0, bottom: vh};
    if (r.top < Math.max(b.top, 0) || r.bottom > Math.min(b.bottom, vh)) el.scrollIntoView({block: 'nearest', inline: 'nearest'});
  }
  function isDockedNow() { return document.body.classList.contains('help-docked'); }

  function onWidth() {
    var was = st.docked;
    applyMode();
    if (st.id === null || was === st.docked) return;
    var panel = byId('help-panel');
    // now over the page: the focus cannot stay in the (inert) page
    if (!st.docked && panel && !panel.contains(document.activeElement)) focusPanel();
    bus.emit('help:changed', {id: st.id, open: true, docked: st.docked});
  }

  // ------------------------------------------------------------------ open, close
  // the focus into the panel: its text, a region the arrow and page keys scroll
  function focusPanel() {
    var b = byId('help-body') || byId('help-title');
    if (b) b.focus({preventScroll: true});
  }
  /** Show the entry of `id`. opts.from: the "?" that opened it; opts.focus: false keeps the focus
   *  where it is while the panel is docked (over the page the panel always takes it). */
  function open(id, opts) {
    var panel = byId('help-panel');
    if (!panel || !id) return false;
    var o = opts || {};
    var wasDocked = isDockedNow(), top = topOf(o.from);
    st.id = String(id);
    st.from = o.from || null;
    st.inst = instOf(st.from);
    st.tab = LCMS.ui.shell ? LCMS.ui.shell.current : null;
    render(false);
    panel.hidden = false;
    applyMode();
    // docked now: the page narrowed, its "?" stays where it was clicked
    if (st.docked && !wasDocked && st.from && !panel.contains(st.from)) holdPlace(st.from, top, true);
    observe(true);
    applyMarks();
    if (o.focus !== false || !st.docked || !st.from) focusPanel();
    bus.emit('help:changed', {id: st.id, open: true, docked: st.docked});
    return !!entry(st.id);
  }
  function restoreFocus(id, from) {
    var t = visible(from) ? from : triggersOf(id).find(visible);
    if (!t) {
      var cur = LCMS.ui.shell && LCMS.ui.shell.current;
      t = cur ? byId('tab-' + cur) : null;
    }
    if (t) t.focus({preventScroll: true});
  }
  /** Close the panel; the focus goes back to the "?" that opened it (else one of the same
   *  option, else the current tab) unless opts.restoreFocus is false. */
  function close(opts) {
    if (st.id === null) return false;
    follow();
    var id = st.id, from = st.from;
    var panel = byId('help-panel');
    var wasDocked = isDockedNow(), top = from && panel && !panel.contains(from) ? topOf(from) : null;
    st.id = null;
    st.from = null;
    st.inst = null;
    if (st.factsRaf) { cancelAnimationFrame(st.factsRaf); st.factsRaf = 0; }
    if (panel) panel.hidden = true;
    observe(false);
    applyMode();
    // the page widened again: the "?" stays where it was
    if (wasDocked && top !== null) holdPlace(from, top, false);
    applyMarks();
    if (!opts || opts.restoreFocus !== false) restoreFocus(id, from);
    bus.emit('help:changed', {id: id, open: false, docked: st.docked});
    return true;
  }
  /** What a "?" does: the same button again (or the copy that took its place after a redraw, or
   *  its option's, once the one that opened the panel is gone and no copy took its place: of
   *  copies with instances, only one of the same instance) closes; any other shows its entry in
   *  place. `keyboard`: pressed with Enter or Space (the focus then moves into the panel, docked
   *  too). */
  function toggle(id, from, keyboard) {
    follow();
    var gone = !(st.from && st.from.isConnected);
    if (st.id !== null && st.id === String(id) &&
        (st.from === from || (gone && (st.inst === null || instOf(from) === null || instOf(from) === st.inst)))) {
      close();
      return false;
    }
    return open(id, {from: from || null, focus: keyboard !== false});
  }

  /** The "?" button of option `id`, named after the panel's title for it (the entry's title;
   *  opts.label where there is no entry): opts.target (Element or Element[] highlighted while
   *  shown; default the button's .help-target ancestor, else its parent), opts.small (dense bars),
   *  opts.instance (which of several copies of the id this is, kept when the page draws it again:
   *  data-help-instance). */
  function trigger(id, opts) {
    var o = opts || {};
    var e = entry(id);
    var label = (e && e.title_zh) || o.label || defaultLabel(id);
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'qbtn help-q' + (o.small ? ' help-q-sm' : '');
    b.setAttribute('data-help', id);
    if (o.instance !== undefined && o.instance !== null && o.instance !== '') b.setAttribute('data-help-instance', String(o.instance));
    b.setAttribute('aria-controls', 'help-panel');
    // expanded only as the shown option's own "?" (applyMarks decides once it is in the page)
    b.setAttribute('aria-expanded', 'false');
    b.setAttribute('aria-label', '说明：' + label);
    b.title = '说明：' + label;
    b.textContent = '?';
    if (o.target) b._helpTarget = o.target;
    // rows, legends and plot heads have click handlers of their own; ev.detail is 0 for Enter or
    // Space (and for a click() from a script)
    b.addEventListener('click', function (ev) { ev.stopPropagation(); toggle(id, b, !ev.detail); });
    if (st.id !== null && st.id === String(id)) marksSoon();
    return b;
  }

  LCMS.help = {
    DOCK_MIN: DOCK_MIN,
    trigger: trigger,
    open: open,
    toggle: toggle,
    close: close,
    isOpen: function () { return st.id !== null; },
    current: function () { return st.id; },
    docked: function () { return st.id !== null ? st.docked : wide(); },
    entry: entry,
    excerpt: function (target, max) { return Object.assign({}, excerptOf(String(target || ''), max || EXCERPT_MAX)); },
    ids: ids
  };

  // ------------------------------------------------------------------ keyboard paths
  var TABBABLE = 'a[href], button, input, select, textarea, summary, [tabindex]';
  function tabbables(root) {
    return Array.prototype.filter.call(root.querySelectorAll(TABBABLE), function (el) {
      return el.tabIndex >= 0 && !el.disabled && visible(el);
    });
  }
  /** Docked, Tab and Shift+Tab at the panel's ends: back to the "?" that opened it, or on to the
   *  control after that "?", as if the panel stood right after it. True when handled. */
  function tabOut(e, panel) {
    if (e.key !== 'Tab' || e.ctrlKey || e.altKey || e.metaKey || !st.docked) return false;
    follow();
    var from = st.from;
    if (!visible(from) || panel.contains(from)) return false;
    var own = tabbables(panel);
    var a = document.activeElement;
    if (!own.length) return false;
    if (e.shiftKey) {
      if (a !== own[0] && a !== byId('help-title')) return false;
      from.focus();
      return true;
    }
    if (a !== own[own.length - 1]) return false;
    var page = tabbables(document.body).filter(function (el) { return !panel.contains(el); });
    var i = page.indexOf(from);
    if (i < 0 || i + 1 >= page.length) return false;
    page[i + 1].focus();
    return true;
  }
  // after a documentation link over the page: the focus to the section the 说明 tab opened
  function focusDoc(target) {
    var art = byId('docs-article');
    if (!art || !visible(art)) { var tab = byId('tab-docs'); if (tab) tab.focus({preventScroll: true}); return; }
    var t = String(target || '').replace(/^#?doc:/, '');
    var anchor = t.indexOf('#') >= 0 ? t.slice(t.indexOf('#') + 1).toLowerCase() : '';
    var el = anchor ? Array.prototype.find.call(art.querySelectorAll('[id]'), function (x) {
      var id = x.id.toLowerCase();
      return id === anchor || id === anchor.replace(/-/g, '_') || id === anchor.replace(/_/g, '-');
    }) : null;
    el = el || art.querySelector('h1') || art;
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
    el.focus({preventScroll: true});
  }
  // the toasts' height over the bottom of the panel (#help-body keeps its end clear of them)
  function watchToasts() {
    var box = document.querySelector('.toasts');
    if (!box || !window.ResizeObserver) return;
    var set = function () {
      var r = box.getBoundingClientRect();
      var over = box.children.length && r.height > 0 ? Math.max(0, Math.round((window.innerHeight || 0) - r.top)) : 0;
      document.body.style.setProperty('--help-toast-h', over + 'px');
    };
    new ResizeObserver(set).observe(box);
    window.addEventListener('resize', set);
    set();
  }

  // ------------------------------------------------------------------ wiring
  function start() {
    var panel = byId('help-panel');
    if (!panel) return;
    var x = byId('help-close');
    if (x) x.addEventListener('click', function () { close(); });
    var scrim = byId('help-scrim');
    if (scrim) scrim.addEventListener('click', function () { close(); });
    panel.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' || e.key === 'Esc') {
        e.preventDefault();
        e.stopPropagation();
        close();
        return;
      }
      if (tabOut(e, panel)) { e.preventDefault(); e.stopPropagation(); return; }
      if (!e.ctrlKey && !e.altKey && !e.metaKey) e.stopPropagation();
    });
    // a documentation link over the page: the panel steps aside first (shell.js opens the page),
    // then the focus goes to the section it opened
    panel.addEventListener('click', function (e) {
      var a = e.target && e.target.closest ? e.target.closest('a[data-doc]') : null;
      if (a && st.id !== null && !st.docked) {
        var target = a.getAttribute('data-doc');
        close({restoreFocus: false});
        setTimeout(function () { focusDoc(target); }, 0);
      }
    });
    watchToasts();
    if (mq && mq.addEventListener) mq.addEventListener('change', onWidth);
    else if (mq && mq.addListener) mq.addListener(onWidth);
    else window.addEventListener('resize', onWidth);
    // over the page a tab switch closes the panel; docked it stays (the highlight goes and comes
    // back with its tab)
    bus.on('tab:show', function (p) {
      var name = p && p.name;
      if (st.id !== null && !st.docked && name && name !== st.tab) close();
      if (name) st.tab = name;
    });
    bus.on('settings:changed', factsSoon);
    var onEdit = function (ev) {
      if (st.id === null || panel.contains(ev.target)) return;
      var e = entry(st.id);
      if (e && (e.setting || e.value_of)) factsSoon();
    };
    document.addEventListener('change', onEdit, true);
    document.addEventListener('input', onEdit, true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else setTimeout(start, 0);
})();

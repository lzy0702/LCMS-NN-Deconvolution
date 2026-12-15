/* lcmsdeconv web page: the 说明 page. Renders the documentation built into docs.js
 * (window.LCMS_DOCS = {pages: [{id, title, html}]}) with a table of contents, a plain substring
 * search, and deep links "page#anchor" used by the settings help and the judgement notes. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, h = U.h;

  var st = {pages: [], cur: null, query: '', sections: null, codes: null};
  var els = {};

  var docs = LCMS.ui.docs = {
    init: init,
    open: open,
    pages: function () { return st.pages; },
    search: search,
    anchorForCode: anchorForCode,
    titleForCode: titleForCode
  };

  function loadPages() {
    var D = window.LCMS_DOCS || LCMS.docs || null;
    if (!D) return [];
    LCMS.docs = D;
    var pages = D.pages || [];
    if (!Array.isArray(pages)) {
      pages = Object.keys(pages).map(function (id) { return Object.assign({id: id}, pages[id]); });
    }
    return pages.filter(function (p) { return p && p.id; });
  }
  function pageById(id) {
    if (!id) return null;
    var key = String(id).replace(/\.md$/i, '').toLowerCase();
    return st.pages.find(function (p) { return String(p.id).toLowerCase() === key; }) || null;
  }
  function slug(text) {
    return String(text || '').trim().toLowerCase().replace(/[\s]+/g, '-').replace(/[^\w\-一-鿿]/g, '').slice(0, 60) || 'section';
  }

  /** A page's html as an inert fragment (nothing in it loads or runs). */
  function fragment(html) {
    var t = document.createElement('template');
    t.innerHTML = html || '';
    return t.content;
  }

  /** "page#anchor" of the section that documents a judgement or error code: the heading above
   *  the line "代码 `CODE`" (else above the code's first mention); null when no page has it. */
  function anchorForCode(code) {
    if (!code) return null;
    if (!st.pages.length) st.pages = loadPages();
    if (!st.codes) {
      var first = {}, named = {};
      st.pages.forEach(function (p) {
        var lastId = '';
        Array.from(fragment(p.html).querySelectorAll('h1, h2, h3, h4, code')).forEach(function (n) {
          if (n.tagName !== 'CODE') { if (n.id) lastId = n.id; return; }
          var c = n.textContent.trim();
          if (!/^[A-Z][A-Z0-9_]{2,}$/.test(c)) return;
          var where = p.id + (lastId ? '#' + lastId : '');
          var line = n.parentNode && n.parentNode.textContent ? n.parentNode.textContent.trim() : '';
          if (/^代码/.test(line) && !named[c]) named[c] = where;
          if (!first[c]) first[c] = where;
        });
      });
      st.codes = Object.assign({}, first, named);
    }
    return st.codes[String(code).toUpperCase()] || null;
  }

  /** The Chinese name of a judgement or error code: the text of the heading of its section
   *  (anchorForCode), without a trailing "{#anchor}"; null when no page documents it. */
  function titleForCode(code) {
    var where = anchorForCode(code);
    if (!where) return null;
    if (!st.codeTitles) st.codeTitles = {};
    if (where in st.codeTitles) return st.codeTitles[where];
    var parts = where.split('#');
    var page = pageById(parts[0]);
    var title = null;
    if (page && parts[1]) {
      var hd = Array.from(fragment(page.html).querySelectorAll('h1, h2, h3, h4')).find(function (x) { return x.id === parts[1]; });
      if (hd) title = hd.textContent.replace(/\s*\{#[^}]*\}\s*$/, '').trim() || null;
    }
    st.codeTitles[where] = title;
    return title;
  }

  /** Split a page's html into sections by heading, for the search (cached). */
  function sections() {
    if (st.sections) return st.sections;
    var out = [];
    st.pages.forEach(function (p) {
      var tmp = fragment(p.html);
      var cur = {page: p.id, title: p.title, anchor: '', heading: p.title || p.id, text: ''};
      out.push(cur);
      Array.from(tmp.childNodes).forEach(function (n) {
        if (n.nodeType === 1 && /^H[1-4]$/.test(n.tagName)) {
          cur = {page: p.id, title: p.title, anchor: n.id || slug(n.textContent), heading: n.textContent.trim(), text: ''};
          out.push(cur);
        } else {
          cur.text += ' ' + (n.textContent || '');
        }
      });
    });
    st.sections = out;
    return out;
  }

  function search(q) {
    q = String(q || '').trim().toLowerCase();
    if (!q) return [];
    var res = [];
    sections().forEach(function (s) {
      var text = s.text.replace(/\s+/g, ' ');
      var inHead = s.heading.toLowerCase().indexOf(q) >= 0;
      var i = text.toLowerCase().indexOf(q);
      if (!inHead && i < 0) return;
      var snip = i >= 0 ? text.slice(Math.max(0, i - 30), i + q.length + 50) : text.slice(0, 80);
      res.push({page: s.page, title: s.title, anchor: s.anchor, heading: s.heading, snippet: snip, score: inHead ? 0 : 1});
    });
    res.sort(function (a, b) { return a.score - b.score; });
    return res.slice(0, 60);
  }

  /** Open "page#anchor", "page", "#anchor" (current page) or "page.md#anchor". */
  function open(target) {
    if (!els.content) init();
    var t = String(target || '').replace(/^#?doc:/, '');
    var hashAt = t.indexOf('#');
    var pid = hashAt >= 0 ? t.slice(0, hashAt) : t;
    var anchor = hashAt >= 0 ? t.slice(hashAt + 1) : '';
    var page = pid ? pageById(pid) : st.cur;
    if (!page && anchor) {
      // a known anchor on some other page
      page = st.pages.find(function (p) { return (p.html || '').indexOf('id="' + anchor + '"') >= 0; }) || null;
    }
    LCMS.ui.shell.show('docs');
    if (!page) {
      renderNotFound(t);
      return false;
    }
    render(page);
    try { history.replaceState(null, '', '#doc:' + page.id + (anchor ? '#' + anchor : '')); } catch (err) { /* ignore */ }
    if (anchor) scrollTo(anchor);
    else els.content.scrollTop = 0;
    return true;
  }

  function scrollTo(anchor) {
    var art = els.content.querySelector('article');
    if (!art) return false;
    var el = null;
    try { el = art.querySelector('#' + CSS.escape(anchor)); } catch (err) { el = null; }
    if (!el) {
      var low = anchor.toLowerCase();
      el = Array.from(art.querySelectorAll('[id]')).find(function (x) {
        var id = x.id.toLowerCase();
        return id === low || id === low.replace(/-/g, '_') || id === low.replace(/_/g, '-');
      }) || null;
    }
    if (!el) {
      els.content.insertBefore(h('div', {class: 'notice warn', id: 'docs-missing'}, '本页没有找到「' + anchor + '」一节，已打开整页。'), els.content.firstChild);
      return false;
    }
    el.scrollIntoView({block: 'start'});
    el.classList.remove('flash');
    void el.offsetWidth;
    el.classList.add('flash');
    return true;
  }

  function renderNotFound(t) {
    U.clear(els.content);
    els.content.appendChild(h('div', {class: 'notice warn'}, '没有找到说明「' + t + '」。', st.pages.length ? '' : '（说明文档未加载：docs.js 缺失）'));
    drawNav();
  }

  function render(page) {
    st.cur = page;
    U.clear(els.content);
    var art = h('article', {id: 'docs-article', dataset: {page: page.id}});
    art.innerHTML = page.html || '';
    // headings without an id get one, so that they can be linked
    Array.from(art.querySelectorAll('h1, h2, h3, h4')).forEach(function (x) { if (!x.id) x.id = slug(x.textContent); });
    // links: other pages open here; outside links cannot be followed offline
    Array.from(art.querySelectorAll('a[href]')).forEach(function (a) {
      var href = a.getAttribute('href');
      if (/^https?:/i.test(href)) {
        a.title = '外部链接（本页离线，无法打开）：' + href;
        a.addEventListener('click', function (e) { e.preventDefault(); });
      } else if (/^#/.test(href) && !/^#doc:/.test(href)) {
        a.dataset.doc = page.id + href;
      } else if (/\.md(#|$)/i.test(href) || /^#doc:/.test(href)) {
        var parts = href.replace(/^#doc:/, '').split('#');
        a.dataset.doc = parts[0].split('/').pop().replace(/\.md$/i, '') + (parts[1] ? '#' + parts[1] : '');
      }
    });
    if (!art.querySelector('h1') && page.title) art.insertBefore(h('h1', null, page.title), art.firstChild);
    els.content.appendChild(art);
    drawNav();
  }

  function drawNav() {
    var nav = els.nav;
    var list = nav.querySelector('#docs-pages');
    U.clear(list);
    st.pages.forEach(function (p) {
      var a = h('a', {href: '#doc:' + p.id, dataset: {doc: p.id}, class: st.cur === p ? 'cur' : ''}, p.title || p.id);
      var li = h('li', null, a);
      if (st.cur === p) {
        var art = els.content.querySelector('article');
        var heads = art ? Array.from(art.querySelectorAll('h2, h3')) : [];
        if (heads.length) {
          li.appendChild(h('ul', {class: 'toc-sub', id: 'docs-toc'}, heads.map(function (x) {
            return h('li', {class: 'toc-' + x.tagName.toLowerCase()}, h('a', {href: '#doc:' + p.id + '#' + x.id, dataset: {doc: p.id + '#' + x.id}}, x.textContent));
          })));
        }
      }
      list.appendChild(li);
    });
    if (!st.pages.length) list.appendChild(h('li', {class: 'hint'}, '说明文档未加载。'));
    drawSearch();
  }

  function drawSearch() {
    var box = els.nav.querySelector('#docs-results');
    U.clear(box);
    if (!st.query) { box.hidden = true; return; }
    box.hidden = false;
    var res = search(st.query);
    box.appendChild(h('div', {class: 'small muted'}, '搜索「' + st.query + '」：' + res.length + ' 处'));
    box.appendChild(h('ul', {class: 'docs-search-results'}, res.map(function (r) {
      var snip = h('div', {class: 'snip'});
      var low = r.snippet.toLowerCase(), q = st.query.toLowerCase(), i = low.indexOf(q);
      if (i >= 0) {
        snip.appendChild(document.createTextNode('…' + r.snippet.slice(0, i)));
        snip.appendChild(h('mark', null, r.snippet.slice(i, i + q.length)));
        snip.appendChild(document.createTextNode(r.snippet.slice(i + q.length) + '…'));
      } else snip.textContent = r.snippet;
      var target = r.page + (r.anchor ? '#' + r.anchor : '');
      return h('li', null, h('a', {href: '#doc:' + target, dataset: {doc: target}}, (r.title || r.page) + (r.anchor ? ' › ' + r.heading : '')), snip);
    })));
  }

  function init() {
    if (els.content) return;
    var root = document.getElementById('docs-root');
    if (!root) return;
    st.pages = loadPages();
    var q = h('input', {type: 'search', id: 'docs-search', placeholder: '搜索说明…', 'aria-label': '搜索说明'});
    U.onText(q, function () { st.query = q.value.trim(); drawSearch(); }, 200);
    els.nav = h('nav', {class: 'docs-nav', 'aria-label': '说明目录'}, q, h('div', {id: 'docs-results', hidden: true}),
      h('div', {class: 'small muted', style: {margin: '8px 0 4px'}}, '目录'), h('ul', {id: 'docs-pages'}));
    els.content = h('div', {class: 'docs-content', id: 'docs-content'});
    U.clear(root);
    root.appendChild(els.nav);
    root.appendChild(els.content);
    if (st.pages.length) render(st.pages[0]);
    else renderNotFound('');
    bus.on('tab:show', function (p) {
      if (p && p.name === 'docs' && !st.cur && st.pages.length) render(st.pages[0]);
    });
  }
})();

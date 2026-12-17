/* lcmsdeconv web page: the operation guide overlay (操作说明, LCMS.tour).
 *
 * The 「操作说明」 button of the top bar (#tour-open, made by shell.js), ? or F1 dims the current
 * tab and cuts a lit, ringed, numbered spotlight around every control or plot area that has a
 * gesture; next to each spotlight a card says in 1-4 lines "gesture = effect". The texts and the
 * anchors are data (LCMS.tourText, ui/tourtext.js); this module resolves the anchors, lays out
 * and draws, and owns the keys and the focus while the overlay is open.
 *
 * Resolution, per entry of the current tab: feature() false -> absent (not shown, not listed);
 * shown_when() false or no rendered anchor element -> pending (listed under
 * 「完成以下操作后出现」 with the step to take first); a target scrolled (mostly) out of its scroll
 * containers -> offscreen (listed with 「滚动到此处」); else shown, the spotlight on its visible
 * part. Targets are never scrolled to on opening: the overlay sits over the user's working state.
 *
 * Layout: a target of several elements far apart (an `all` entry whose elements wrap onto rows
 * of their own) gets one ring per element, or per group of nearby elements, wherever one ring
 * around all of them would also take in other targets. Badges first, at a ring corner; then the
 * cards of the 'callout' entries, those marked `priority` first: beside their target (sides in
 * the entry's preferred order, centred, start, end aligned), else anywhere in the dimmed room on
 * a 24 px grid with a straight leader line that ends inside its target and crosses no other lit
 * target, number, card or leader line; else with a leader line with bends that runs around them
 * on a 12 px grid. The other entries take the places beside their own targets before a
 * `priority` card takes a line with bends or a spot over a large target. When the targets fill
 * the page (a table, a plot, the 2D map), the same steps run again allowing a card over the lit
 * spotlight of a large target (one the card fits in with room to spare; cards cover at most
 * ROOM_SHARE of it; the spot that covers least of the other targets first), and a large
 * target's own card may sit inside its spotlight; then all of it once more with the short card
 * (title and first line). Only where no such spot is left does a short card take a straight
 * leader that crosses other lit targets (as few as it can). Where entries are left without room,
 * the cards are laid out again with those entries first (in their group, then before all others)
 * and the layout that leaves the fewest without room is kept. The cards are then put in the
 * order of their numbers. An entry still without room keeps its spotlight and number and is
 * marked in the list; its number (like that of a short card or a 'badge' entry) takes the focus
 * and shows the full card while pointed at or focused (a peek), placed like the other cards.
 * On wide windows the list then opens and the cards are laid out once more beside it, unless the
 * list would cover a lit target; the list also opens by itself when none of the tab's own entries
 * is on the page. An open list docks on the side that hides less of the lit targets (the shares
 * hidden summed, a `priority` target's three times), and a target mostly under it is left to its
 * row. Below BREAKPOINT there are no cards: badges and the list as a bottom sheet; 「滚动到此处」
 * closes the sheet when it would cover the target and gives the focus to the target's number. A
 * target that no scrolling brings into view at the window's size is marked so in its row.
 * Messages (#toasts) move to a free spot off the rings, the cards, the numbers, the bar and the list;
 * with none free and the list open, over the list's foot, whose rows then scroll clear of them.
 * The layout is a pure function of the target rectangles and the entry order; it runs again on
 * resize, on scrolling, on changes of the tab's content (observers, debounced) and on the bus
 * events below, and redraws only when the target rectangles or states changed. The wheel over the
 * overlay scrolls the page under the pointer (never a plot's own zoom).
 *
 * Keys (one window capture listener pair, installed at load): closed, only ? (not while typing,
 * composing, repeating, with Ctrl/Alt/Meta or with a modal dialog open) and F1 (also while
 * typing; its browser help is cancelled) open it. Open: with a dialog open nothing is touched;
 * Esc, ? and F1 close; Tab stays inside the overlay; Ctrl/Meta/Alt combinations pass (Alt+1..8
 * switches tabs and the overlay follows to the new tab's guide; Ctrl+S saves) except
 * Ctrl/Cmd+Enter; every other key is kept from the page (no page shortcut fires) while its default
 * action inside the overlay still happens, except the release of a key held since before opening.
 * The overlay never sets inert.
 *
 * The option help panel: a panel open over the page is closed on opening (and when it comes
 * back over the page while the overlay is open); a docked one stays behind the scrim.
 * 「详细说明」 closes the overlay and opens the entry's help (LCMS.help; the entry's "?" on the page,
 * one in its own target first, counts as the one that opened it) or documentation page.
 *
 * Bus: listens to ui:ready (the one-time pointer), tab:show, help:changed, theme:changed and the
 * content events below; emits tour:changed {open, tab}. Storage: 'lcms.tour.hinted' (the
 * one-time pointer next to the button has been shown). */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, h = U.h;
  var SVGNS = 'http://www.w3.org/2000/svg';

  /** Windows narrower than this (px): no cards; badges and the list as a bottom sheet. */
  var BREAKPOINT = 900;
  var BAR_H = 40;              // the bar at the bottom edge
  var INSET = 8;               // the usable box: the viewport inset by this
  var GAP = 12;                // card to ring
  var ADJ_GAP = 16;            // a card this close to its ring, overlapping it by ADJ_OVERLAP along
  var ADJ_OVERLAP = 16;        //   the other axis, is adjacent: a notch instead of a leader line
  var GRID = 24;               // free placement grid
  var ROOM_SHARE = 0.35;       // the largest share of a target's spotlight that cards may cover
  var COVERED = 0.5;           // a target with more than this share under the open list is left to its row
  var LEAD_IN = 8;             // a leader line ends this far inside its ring (never on a shared border)
  var BADGE = 20;
  var PAD = 4;                 // ring padding around a target
  var SLOW_MS = 150;           // content changes: at most one pass per this
  var WIDE_MIN = 1200;
  var HINT_KEY = 'lcms.tour.hinted';
  var HINT_DELAY = 1500, HINT_LIFE = 8000;
  var SIDES = ['bottom', 'right', 'top', 'left'];
  var ALIGNS = ['center', 'start', 'end'];
  var OVER_PX = 240;           // a card over large targets: a point of overlapScore weighs as this much further off
  var CELL = 12;               // leader lines with bends: the grid they run on,
  var BEND = 6;                //   a bend costs as much as this many cells of line,
  var MAX_BENDS = 3;           //   at most this many bends
  var ROUTE_MAX = 900;         //   and at most this long (px, a bend counted as BEND cells)
  // card placement, in this order for the entries marked `priority` first, then for the rest:
  // the full card in the dimmed room with a straight line, then with a line with bends, the full
  // card also over a large target's spotlight; then the short card (title and first line) the
  // same way, last over a large target with a line with bends
  var TRIES = [{small: false, soft: false}, {small: false, soft: false, route: true}, {small: false, soft: true},
               {small: true, soft: false}, {small: true, soft: false, route: true}, {small: true, soft: true},
               {small: true, soft: true, route: true}];
  var CONTENT_EVENTS = ['species:select', 'run:opened', 'process:started', 'process:done', 'results:cleared',
                        'filters:changed', 'viewer:goto', 'heatmap:show'];

  var st = {
    open: false,
    tab: null,
    from: null,          // the element to give the focus back to
    sig: '',             // signature of the last drawn layout
    force: false, raf: 0, slow: 0, later: [],
    listUser: null,      // the list toggled by the user while open (null: not touched)
    autoList: false,     // the list opened by itself (a card had no room)
    last: null,          // the last layout: {W, H, narrow, listOpen, V, obstacles, rows}
    ro: null, mo: null, onScroll: null,
    peek: null, peekTimer: 0,
    stuck: {}, stuckAt: '', // entries no scrolling brought into view (at this window size)
    toastMo: null,
    down: {},            // key codes pressed while the overlay was closed and not yet released
    warned: {}
  };
  var els = {};

  // ------------------------------------------------------------------ geometry
  function R(x, y, w, hh) { return {x: x, y: y, w: Math.max(0, w), h: Math.max(0, hh)}; }
  function fromDom(r) { return R(r.left, r.top, r.width, r.height); }
  function grow(a, d) { return R(a.x - d, a.y - d, a.w + 2 * d, a.h + 2 * d); }
  function inter(a, b) {
    if (!a || !b) return null;
    var x = Math.max(a.x, b.x), y = Math.max(a.y, b.y);
    var x2 = Math.min(a.x + a.w, b.x + b.w), y2 = Math.min(a.y + a.h, b.y + b.h);
    return x2 > x && y2 > y ? R(x, y, x2 - x, y2 - y) : null;
  }
  function hits(a, b) { return !!inter(a, b); }
  function union(a, b) {
    if (!a) return b;
    if (!b) return a;
    var x = Math.min(a.x, b.x), y = Math.min(a.y, b.y);
    return R(x, y, Math.max(a.x + a.w, b.x + b.w) - x, Math.max(a.y + a.h, b.y + b.h) - y);
  }
  function area(a) { return a ? a.w * a.h : 0; }
  function clamp(v, lo, hi) { return hi < lo ? lo : v < lo ? lo : v > hi ? hi : v; }
  function r1(v) { return Math.round(v * 10) / 10; }
  function rounded(a) { return a ? {x: r1(a.x), y: r1(a.y), w: r1(a.w), h: r1(a.h)} : null; }
  function centre(a) { return {x: a.x + a.w / 2, y: a.y + a.h / 2}; }
  function boxGap(a, b) {
    var dx = Math.max(0, b.x - (a.x + a.w), a.x - (b.x + b.w));
    var dy = Math.max(0, b.y - (a.y + a.h), a.y - (b.y + b.h));
    return Math.sqrt(dx * dx + dy * dy);
  }
  /** Does the segment {x1, y1, x2, y2} pass through the inside of rectangle r (Liang-Barsky)? */
  function segHits(l, r) {
    if (!l || !r) return false;
    var t0 = 0, t1 = 1, dx = l.x2 - l.x1, dy = l.y2 - l.y1;
    var p = [-dx, dx, -dy, dy], q = [l.x1 - r.x, r.x + r.w - l.x1, l.y1 - r.y, r.y + r.h - l.y1];
    for (var i = 0; i < 4; i++) {
      if (p[i] === 0) {
        if (q[i] <= 0) return false;
      } else {
        var t = q[i] / p[i];
        if (p[i] < 0) { if (t > t1) return false; if (t > t0) t0 = t; }
        else { if (t < t0) return false; if (t < t1) t1 = t; }
      }
    }
    return t1 - t0 > 1e-6;
  }
  function overlap1(a1, a2, b1, b2) {
    return Math.min(Math.max(a1, a2), Math.max(b1, b2)) - Math.max(Math.min(a1, a2), Math.min(b1, b2)) > 1;
  }
  /** Do two segments cross (touching ends do not count)? Two segments along the same row or column
   *  (lines with bends) count where they run over each other. */
  function segCross(a, b) {
    var d = function (px, py, qx, qy, rx, ry) { return (qx - px) * (ry - py) - (qy - py) * (rx - px); };
    var d1 = d(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1), d2 = d(a.x1, a.y1, a.x2, a.y2, b.x2, b.y2);
    var d3 = d(b.x1, b.y1, b.x2, b.y2, a.x1, a.y1), d4 = d(b.x1, b.y1, b.x2, b.y2, a.x2, a.y2);
    if (d1 * d2 < 0 && d3 * d4 < 0) return true;
    var flat = function (s) { return Math.abs(s.y1 - s.y2) < 0.5; }, upright = function (s) { return Math.abs(s.x1 - s.x2) < 0.5; };
    if (flat(a) && flat(b) && Math.abs(a.y1 - b.y1) < 3) return overlap1(a.x1, a.x2, b.x1, b.x2);
    if (upright(a) && upright(b) && Math.abs(a.x1 - b.x1) < 3) return overlap1(a.y1, a.y2, b.y1, b.y2);
    return false;
  }
  /** The segments of a leader line: the line itself, or for a line with bends those between its
   *  points (`pts`). */
  function segsOf(ln) {
    if (!ln.pts) return [ln];
    if (!ln.segs) {
      ln.segs = [];
      for (var i = 1; i < ln.pts.length; i++) {
        ln.segs.push({x1: ln.pts[i - 1].x, y1: ln.pts[i - 1].y, x2: ln.pts[i].x, y2: ln.pts[i].y});
      }
    }
    return ln.segs;
  }
  /** Does a leader line pass through the inside of rectangle r? */
  function lnHits(ln, r) {
    if (!ln || !r) return false;
    var s = segsOf(ln);
    for (var i = 0; i < s.length; i++) if (segHits(s[i], r)) return true;
    return false;
  }
  /** Do two leader lines cross? */
  function lnCross(a, b) {
    var sa = segsOf(a), sb = segsOf(b);
    for (var i = 0; i < sa.length; i++) for (var j = 0; j < sb.length; j++) if (segCross(sa[i], sb[j])) return true;
    return false;
  }
  /** Does ring a enclose ring b (a container of the target: a line to b has to cross its edge)? */
  function encloses(a, b) {
    return a.x <= b.x + 1 && a.y <= b.y + 1 && a.x + a.w >= b.x + b.w - 1 && a.y + a.h >= b.y + b.h - 1;
  }

  function vw() { return window.innerWidth || document.documentElement.clientWidth || 0; }
  function vh() { return window.innerHeight || document.documentElement.clientHeight || 0; }
  function isNarrow() { return vw() < BREAKPOINT; }
  /** The viewport without the bar at the bottom (the overlay's bar covers the page there). */
  function viewBox() { return R(0, 0, vw(), Math.max(0, vh() - BAR_H)); }

  function warnOnce(key, what) {
    if (st.warned[key]) return;
    st.warned[key] = true;
    console.warn('[tour] ' + what);
  }

  // ------------------------------------------------------------------ anchors
  // A <details> that is closed shows its own <summary> only.
  function inClosedDetails(el) {
    for (var p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS' && !p.open) {
        var s = el.closest('summary');
        if (!(s && s.parentElement === p)) return true;
      }
    }
    return false;
  }
  /** Laid out, not hidden and at least 4 x 4 px. */
  function rendered(el) {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    if (!el.getClientRects().length) return false;
    if (typeof el.checkVisibility === 'function') {
      try { if (!el.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})) return false; } catch (err) { /* older browsers */ }
    }
    var cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.visibility === 'collapse') return false;
    if (inClosedDetails(el)) return false;
    var r = el.getBoundingClientRect();
    return r.width >= 4 && r.height >= 4;
  }
  function ours(el) { return !!(el && ((els.root && els.root.contains(el)) || (hint.el && hint.el.contains(el)))); }
  function query(sel) {
    try { return Array.prototype.slice.call(document.querySelectorAll(sel)); } catch (err) {
      warnOnce('sel:' + sel, 'not a selector: ' + sel);
      return [];
    }
  }
  // within: the first rendered descendant matching it; up: the closest ancestor matching it
  function refine(el, e) {
    if (e.within) {
      var found = null;
      var list = [];
      try { list = el.querySelectorAll(e.within); } catch (err) { warnOnce('within:' + e.within, 'not a selector: ' + e.within); }
      for (var i = 0; i < list.length; i++) if (rendered(list[i])) { found = list[i]; break; }
      if (!found) return null;
      el = found;
    }
    if (e.up) {
      var u = null;
      try { u = el.closest(e.up); } catch (err) { warnOnce('up:' + e.up, 'not a selector: ' + e.up); }
      el = u || el;
    }
    return el;
  }
  function collect(list, e, all) {
    var out = [];
    for (var i = 0; i < list.length; i++) {
      var x = list[i] && list[i].nodeType === 1 && !ours(list[i]) ? refine(list[i], e) : null;
      if (x && out.indexOf(x) < 0 && rendered(x)) {
        out.push(x);
        if (!all) break;
      }
    }
    return out;
  }
  /** The rendered elements of an entry's anchor (after within and up), without duplicates. */
  function findEls(e, ctx) {
    var a = e.anchor;
    if (typeof a === 'function') {
      var got = null;
      try { got = a(ctx); } catch (err) { warnOnce('anchor:' + e.id, 'anchor of ' + e.id + ': ' + err); }
      return collect(got ? [].concat(got) : [], e, true);
    }
    var alts = Array.isArray(a) ? a : typeof a === 'string' ? [a] : [];
    for (var i = 0; i < alts.length; i++) {
      var found = collect(query(alts[i]), e, !!e.all);
      if (found.length) return found;
    }
    return [];
  }
  /** The visible area of an element: the viewport (without the bar) cut by every ancestor that
   *  clips its content (scrolling panes, lists, table wraps). */
  function clipOf(el) {
    var c = viewBox();
    if (getComputedStyle(el).position === 'fixed') return c;
    for (var p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      var cs = getComputedStyle(p);
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
        var r = p.getBoundingClientRect();
        var box = cs.display === 'inline' ? fromDom(r)
          : R(r.left + p.clientLeft, r.top + p.clientTop, p.clientWidth, p.clientHeight);
        c = inter(c, box) || R(c.x, c.y, 0, 0);
      }
      if (cs.position === 'fixed') break;
    }
    return c;
  }
  function callBool(fn, ctx, onError, id) {
    try { return !!fn(ctx); } catch (err) {
      warnOnce('fn:' + id, 'condition of ' + id + ': ' + err);
      return onError;
    }
  }
  function makeCtx(tab) {
    var S = LCMS.store || {};
    var W = vw();
    return {tab: tab, store: S, hasRun: !!S.runInfo, hasBundle: !!S.bundle, selected: S.selected,
            narrow: W < BREAKPOINT, wide: W >= WIDE_MIN,
            q: function (sel) { try { return document.querySelector(sel); } catch (err) { return null; } }};
  }
  /** Section 8 of the design for one entry: {state, els, box, visible, clip, parts}; parts: the
   *  visible part and clip of each element of an entry with several. */
  function resolveEntry(e, ctx) {
    var out = {state: 'pending', els: [], box: null, visible: null, clip: null, parts: null};
    if (!e) { out.state = 'absent'; return out; }
    if (typeof e.feature === 'function' && !callBool(e.feature, ctx, true, e.id)) { out.state = 'absent'; return out; }
    if (typeof e.shown_when === 'function' && !callBool(e.shown_when, ctx, false, e.id)) return out;
    var list = findEls(e, ctx);
    if (!list.length) return out;
    var box = null, vis = null, clip = null, a = 0, va = 0, parts = [];
    list.forEach(function (el) {
      var r = fromDom(el.getBoundingClientRect());
      var c = clipOf(el);
      var v = inter(r, c);
      box = union(box, r);
      clip = union(clip, c);
      a += area(r);
      if (v) { vis = union(vis, v); va += area(v); parts.push({visible: v, clip: c}); }
    });
    out.els = list;
    out.box = box;
    out.visible = vis;
    out.clip = clip;
    out.parts = parts.length > 1 ? parts : null;
    var small = !vis || vis.w < 120 || vis.h < 48;
    out.state = !vis || (va < a / 2 && small) ? 'offscreen' : 'shown';
    return out;
  }

  // ------------------------------------------------------------------ entries
  function textMod() {
    var T = LCMS.tourText;
    return T && typeof T.forPage === 'function' ? T : null;
  }
  function entriesFor(tab) {
    var T = textMod();
    if (!T || !tab) return [];
    try {
      return (T.forPage(tab) || []).filter(function (e) { return e && e.id; });
    } catch (err) {
      warnOnce('forPage:' + tab, 'entries of ' + tab + ': ' + err);
      return [];
    }
  }
  function entryOf(x) {
    if (x && typeof x === 'object') return x;
    var T = LCMS.tourText;
    return T && typeof T.byId === 'function' ? T.byId(String(x)) : null;
  }
  function padOf(e) { return typeof e.pad === 'number' && e.pad >= 0 ? e.pad : PAD; }
  function tabZh(tab) {
    var tabs = (LCMS.ui.shell && LCMS.ui.shell.tabs) || [];
    var t = tabs.find(function (x) { return x.name === tab; });
    return t ? t.zh : String(tab || '');
  }
  /** A line of text with <kbd>…</kbd> marks as text nodes and kbd elements (never as markup). */
  function lineNodes(s) {
    var parts = String(s === null || s === undefined ? '' : s).split(/<kbd>(.*?)<\/kbd>/);
    return parts.map(function (p, i) {
      return i % 2 ? h('kbd', null, p) : document.createTextNode(p);
    }).filter(function (n) { return n.nodeType !== 3 || n.nodeValue !== ''; });
  }
  function plainLine(s) { return String(s || '').replace(/<\/?kbd>/g, ''); }
  function linesOf(e) { return Array.isArray(e.lines_zh) ? e.lines_zh : e.lines_zh ? [e.lines_zh] : []; }

  // ------------------------------------------------------------------ 「详细说明」
  function moreKind(e) {
    if (e.help && LCMS.help && typeof LCMS.help.entry === 'function' && LCMS.help.entry(e.help)) return 'help';
    if (e.doc && LCMS.ui.docs && typeof LCMS.ui.docs.open === 'function') return 'doc';
    return null;
  }
  function focusDoc(target) {
    var art = document.getElementById('docs-article');
    if (!art || !rendered(art)) return;
    var t = String(target || '');
    var anchor = t.indexOf('#') >= 0 ? t.slice(t.indexOf('#') + 1).toLowerCase() : '';
    var el = anchor ? Array.prototype.find.call(art.querySelectorAll('[id]'), function (x) {
      var id = x.id.toLowerCase();
      return id === anchor || id === anchor.replace(/-/g, '_') || id === anchor.replace(/_/g, '-');
    }) : null;
    el = el || art.querySelector('h1') || art;
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
    el.focus({preventScroll: true});
  }
  /** A "?" on the page that opens the entry's help: one inside the entry's own target first, else
   *  the first one drawn; null where none is drawn. */
  function helpButtonOf(e) {
    var all = Array.prototype.filter.call(document.querySelectorAll('[data-help="' + cssEsc(e.help) + '"]'), rendered);
    var own = resolveEntry(e, makeCtx(st.tab)).els;
    return all.filter(function (b) { return own.some(function (t) { return t.contains(b); }); })[0] || all[0] || null;
  }
  function goMore(e) {
    var kind = moreKind(e);
    // looked up before closing: as the "?" that opened the panel, it keeps its place in the window
    // when the docked panel narrows the page, and takes the focus back when the panel closes
    var from = kind === 'help' ? helpButtonOf(e) : null;
    close({restoreFocus: false});
    if (kind === 'help') {
      LCMS.help.open(e.help, {from: from, focus: true});
    } else if (kind === 'doc') {
      LCMS.ui.shell.show('docs');
      LCMS.ui.docs.open(e.doc);
      setTimeout(function () { focusDoc(e.doc); }, 0);
    }
  }
  function moreButton(e) {
    var kind = moreKind(e);
    if (!kind) return null;
    var b = h('button', {type: 'button', class: 'tour-more link',
                         title: kind === 'help' ? '关闭操作说明，在右侧说明栏中查看这一项' : '关闭操作说明，在「说明」页中查看'}, '详细说明');
    b.addEventListener('click', function (ev) { ev.stopPropagation(); goMore(e); });
    return b;
  }

  // ------------------------------------------------------------------ the overlay's elements
  function svg(tag, attrs) {
    var el = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { el.setAttribute(k, attrs[k]); });
    return el;
  }
  function build() {
    if (els.root) return els.root;
    els.catcher = h('div', {class: 'tour-catch'});
    els.catcher.addEventListener('click', function () { close(); });
    els.scrim = svg('svg', {class: 'tour-scrim', 'aria-hidden': 'true', focusable: 'false'});
    els.scrimPath = svg('path', {'fill-rule': 'evenodd'});
    els.scrim.appendChild(els.scrimPath);
    els.rings = h('div', {class: 'tour-rings', 'aria-hidden': 'true'});
    els.lines = svg('svg', {class: 'tour-lines', 'aria-hidden': 'true', focusable: 'false'});
    els.cards = h('div', {class: 'tour-cards'});
    els.badges = h('div', {class: 'tour-badges'});
    // the text of every numbered item whose full card is not on the page, for screen readers (the
    // badges point at it with aria-describedby)
    els.srItems = h('div', {class: 'tour-sr'});
    els.titleTab = h('span', {class: 'tour-title-tab'});
    els.title = h('h2', {id: 'tour-title', tabindex: '-1'}, h('span', {class: 'tour-title-pre'}, '操作说明 · '), els.titleTab);
    els.sum = h('span', {class: 'tour-bar-sum'});
    els.desc = h('p', {id: 'tour-desc', class: 'tour-sr'});
    els.live = h('p', {class: 'tour-sr', 'aria-live': 'polite'});
    els.keys = h('span', {class: 'tour-bar-keys'}, 'Esc 关闭 · Alt+1…8 查看其他页');
    els.toggle = h('button', {type: 'button', class: 'small tour-list-toggle', 'aria-expanded': 'false',
                              'aria-controls': 'tour-list', title: '各项的文字说明，也列出当前看不到的项'}, '列表');
    els.toggle.addEventListener('click', function () {
      st.listUser = els.list.hidden;
      relayout();
    });
    els.close = h('button', {type: 'button', class: 'small tour-close', title: '关闭（Esc）'}, '关闭');
    els.close.addEventListener('click', function () { close(); });
    els.bar = h('div', {class: 'tour-bar'}, els.title, els.sum, els.desc, els.live, h('span', {class: 'grow'}), els.keys, els.toggle, els.close);
    els.list = h('div', {id: 'tour-list', class: 'tour-list', role: 'region', 'aria-label': '操作说明列表', hidden: true});
    // the bar first: reading on from the focused title gives the cards, the numbers and the list;
    // tabindex -1: a click on the text of a card or the bar keeps the focus inside the dialog
    els.root = h('div', {id: 'tour', class: 'tour', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tour-title',
                         'aria-describedby': 'tour-desc', tabindex: '-1', hidden: true},
      els.catcher, els.scrim, els.rings, els.lines, els.bar, els.cards, els.badges, els.srItems, els.list);
    // a click on a card, the bar or the list stays there (the catcher under them closes); the wheel
    // scrolls the page under the pointer
    els.root.addEventListener('wheel', onWheel, {passive: false});
    document.body.appendChild(els.root);
    return els.root;
  }

  /** A card: 'full' (every line and 「详细说明」), 'small' (the title and the first line, for a
   *  crowded page) or 'peek' (the full card while its number is pointed at or focused). */
  function cardEl(x, kind) {
    var e = x.e;
    var lines = linesOf(e);
    var small = kind === 'small', peek = kind === 'peek';
    var card = h('section', {class: 'tour-card' + (peek ? ' is-peek' : '') + (small ? ' is-compact' : ''), tabindex: '-1',
                             dataset: {tourId: e.id}, 'aria-label': '第 ' + x.number + ' 项：' + (e.title_zh || '')},
      h('span', {class: 'tour-card-num', 'aria-hidden': 'true'}, String(x.number)),
      h('h3', {class: 'tour-card-title'}, e.title_zh || ''),
      h('ul', {class: 'tour-card-lines'}, (small ? lines.slice(0, 1) : lines).map(function (ln) { return h('li', null, lineNodes(ln)); })),
      small && lines.length > 1 ? h('p', {class: 'tour-card-rest'}, '另有 ' + (lines.length - 1) + ' 条：指向编号 ' + x.number + ' 或见「列表」') : null,
      small ? null : moreButton(e));
    if (peek) {
      card.addEventListener('mouseenter', function () { clearTimeout(st.peekTimer); });
      card.addEventListener('mouseleave', function () { hidePeekSoon(); });
      card.addEventListener('focusout', function () { hidePeekSoon(); });
    }
    return card;
  }
  /** Put a card into the overlay unseen and measure it. */
  function measured(el) {
    el.style.visibility = 'hidden';
    els.cards.appendChild(el);
    return {el: el, w: el.offsetWidth, h: el.offsetHeight};
  }

  function hotRing(id, on) {
    Array.prototype.forEach.call(els.rings.querySelectorAll('.tour-ring[data-tour-id="' + cssEsc(id) + '"]'), function (r) {
      r.classList.toggle('is-hot', on);
    });
  }
  function cssEsc(s) { return window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\\]]/g, '\\$&'); }

  // the mark of a list row whose target is lit but whose card is not on the page
  var MARK = {overflow: '页面上放不下卡片：指向或用 Tab 选中编号也可查看', covered: '在列表下面：关闭列表即可看到它',
              stuck: '在当前窗口中滚动也看不到：加宽或加高窗口后再试'};
  /** Mark a row after the layout found that its card had no room (or the list covers it). */
  function markRow(x) {
    var li = els.list.querySelector('.tour-li[data-tour-id="' + cssEsc(x.e.id) + '"]');
    if (!li || !MARK[x.state]) return;
    li.setAttribute('data-state', x.state);
    li.insertBefore(h('p', {class: 'tour-li-mark'}, MARK[x.state]), li.querySelector('button'));
  }
  function listRow(x) {
    var e = x.e, state = x.state;
    var li = h('li', {class: 'tour-li', tabindex: '-1', dataset: {tourId: e.id, state: state}},
      h('span', {class: 'tour-li-num', 'aria-hidden': x.number ? null : 'true'}, x.number ? String(x.number) : '·'),
      h('span', {class: 'tour-li-title'}, e.title_zh || ''),
      h('ul', {class: 'tour-li-lines'}, linesOf(e).map(function (ln) { return h('li', null, lineNodes(ln)); })));
    if (state === 'pending') li.appendChild(h('p', {class: 'tour-li-pre'}, e.pre_zh || '当前状态下不显示'));
    if (MARK[state]) li.appendChild(h('p', {class: 'tour-li-mark'}, MARK[state]));
    if (state === 'offscreen') {
      if (st.stuck[e.id]) li.appendChild(h('p', {class: 'tour-li-mark'}, MARK.stuck));
      var sb = h('button', {type: 'button', class: 'small tour-li-scroll', title: '把这一项滚动到可见处'}, '滚动到此处');
      sb.addEventListener('click', function (ev) { ev.stopPropagation(); scrollToEntry(e.id); });
      li.appendChild(sb);
    }
    var more = moreButton(e);
    if (more) li.appendChild(more);
    if (x.number) {
      li.addEventListener('mouseenter', function () { hotRing(e.id, true); });
      li.addEventListener('mouseleave', function () { hotRing(e.id, false); });
      li.addEventListener('focusin', function () { hotRing(e.id, true); });
      li.addEventListener('focusout', function () { hotRing(e.id, false); });
    }
    return li;
  }
  function renderList(rows) {
    U.clear(els.list);
    var groups = [
      ['tour-sec-shown', '本页', rows.filter(function (x) { return x.number; })],
      ['tour-sec-offscreen', '当前不在视野内', rows.filter(function (x) { return x.state === 'offscreen'; })],
      ['tour-sec-pending', '完成以下操作后出现', rows.filter(function (x) { return x.state === 'pending'; })]
    ];
    groups.forEach(function (g) {
      if (!g[2].length) return;
      els.list.appendChild(h('section', {class: 'tour-list-sec ' + g[0]},
        h('h3', {class: 'tour-list-h'}, g[1] + '（' + g[2].length + '）'),
        h('ol', {class: 'tour-list-ol'}, g[2].map(listRow))));
    });
    if (!els.list.firstChild) els.list.appendChild(h('p', {class: 'tour-list-empty'}, '本页没有可说明的项。'));
  }

  // ------------------------------------------------------------------ layout
  function sideOrder(e) {
    var out = [];
    if (e.place && e.place !== 'auto' && SIDES.indexOf(e.place) >= 0) out.push(e.place);
    SIDES.forEach(function (s) { if (out.indexOf(s) < 0) out.push(s); });
    return out;
  }
  function beside(ring, side, align, cw, ch) {
    var x, y;
    if (side === 'bottom' || side === 'top') {
      y = side === 'bottom' ? ring.y + ring.h + GAP : ring.y - GAP - ch;
      x = align === 'center' ? ring.x + ring.w / 2 - cw / 2 : align === 'start' ? ring.x : ring.x + ring.w - cw;
    } else {
      x = side === 'right' ? ring.x + ring.w + GAP : ring.x - GAP - cw;
      y = align === 'center' ? ring.y + ring.h / 2 - ch / 2 : align === 'start' ? ring.y : ring.y + ring.h - ch;
    }
    return R(x, y, cw, ch);
  }
  function clampInto(b, V) {
    return R(Math.round(clamp(b.x, V.x, V.x + V.w - b.w)), Math.round(clamp(b.y, V.y, V.y + V.h - b.h)), b.w, b.h);
  }
  function blocked(b, ring, obstacles, cards) {
    if (hits(b, grow(ring, 4))) return true;
    for (var i = 0; i < obstacles.length; i++) if (hits(b, obstacles[i])) return true;
    for (var j = 0; j < cards.length; j++) {
      if (hits(b, grow(cards[j].box, 8))) return true;
      if (cards[j].line && lnHits(cards[j].line, b)) return true;
    }
    return false;
  }
  /** The side a card is adjacent on (gap at most ADJ_GAP, overlap at least ADJ_OVERLAP), or null. */
  function adjacentSide(b, ring) {
    var gx = Math.max(b.x - (ring.x + ring.w), ring.x - (b.x + b.w));
    var gy = Math.max(b.y - (ring.y + ring.h), ring.y - (b.y + b.h));
    var ox = Math.min(b.x + b.w, ring.x + ring.w) - Math.max(b.x, ring.x);
    var oy = Math.min(b.y + b.h, ring.y + ring.h) - Math.max(b.y, ring.y);
    if (gy >= 0 && gy <= ADJ_GAP && ox >= ADJ_OVERLAP) return b.y >= ring.y + ring.h ? 'bottom' : 'top';
    if (gx >= 0 && gx <= ADJ_GAP && oy >= ADJ_OVERLAP) return b.x >= ring.x + ring.w ? 'right' : 'left';
    return null;
  }
  /** A large target (a table, a plot, the 2D map) may carry cards over its lit spotlight when
   *  nothing else has room: a ring is roomy for a card that fits inside it with GAP to spare and
   *  covers at most ROOM_SHARE of it; all the cards on a ring together cover at most that share. */
  function roomy(ring, cw, ch) {
    return ring.w >= cw + 2 * GAP && ring.h >= ch + 2 * GAP && cw * ch <= ROOM_SHARE * area(ring);
  }
  /** From the middle of the card's edge nearest the ring to the nearest point LEAD_IN inside the
   *  ring, so the dot sits in its own target and never on a border two rings share. */
  function leaderOf(b, ring) {
    var ix = Math.min(LEAD_IN, ring.w / 2), iy = Math.min(LEAD_IN, ring.h / 2);
    var mids = [{x: b.x + b.w / 2, y: b.y}, {x: b.x + b.w / 2, y: b.y + b.h}, {x: b.x, y: b.y + b.h / 2}, {x: b.x + b.w, y: b.y + b.h / 2}];
    var best = null;
    mids.forEach(function (m) {
      var p = {x: clamp(m.x, ring.x + ix, ring.x + ring.w - ix), y: clamp(m.y, ring.y + iy, ring.y + ring.h - iy)};
      var d = (p.x - m.x) * (p.x - m.x) + (p.y - m.y) * (p.y - m.y);
      if (!best || d < best.d) best = {d: d, x1: m.x, y1: m.y, x2: p.x, y2: p.y};
    });
    return {x1: best.x1, y1: best.y1, x2: best.x2, y2: best.y2};
  }
  function lineClear(ln, b, cards) {
    for (var i = 0; i < cards.length; i++) {
      if (lnHits(ln, cards[i].box)) return false;
      if (cards[i].line && lnHits(cards[i].line, b)) return false;
    }
    return true;
  }
  /** A lit target that a leader line of x keeps out of: not one of its own and not one enclosing
   *  its target (the line has to enter that one). */
  function foreign(r, x) { return r.owner !== x && !(x.ring && encloses(r, x.ring)); }
  /** How many other lit targets a leader line crosses. */
  function ringsCrossed(ln, x, cross) {
    var n = 0;
    for (var i = 0; i < cross.rings.length; i++) if (foreign(cross.rings[i], x) && lnHits(ln, grow(cross.rings[i], -1))) n++;
    return n;
  }
  /** Does a leader line cross a number or another leader line, or (unless `cross.lax`) another lit
   *  target? `cross`: {rings, badges, cards, lax} of the layout; null: not checked. */
  function crosses(ln, x, cross) {
    if (!cross) return false;
    var i;
    if (!cross.lax && ringsCrossed(ln, x, cross)) return true;
    for (i = 0; i < cross.badges.length; i++) if (cross.badges[i] !== x.badge && lnHits(ln, cross.badges[i])) return true;
    for (i = 0; i < cross.cards.length; i++) if (cross.cards[i].line && lnCross(ln, cross.cards[i].line)) return true;
    return false;
  }
  /** How much of the other lit targets a card at b covers: a point for each one it covers and
   *  four more for all of one (cards over large targets: fewer of them and less of each first). */
  function overlapScore(b, x, rings) {
    var s = 0;
    for (var i = 0; i < (rings || []).length; i++) {
      if (rings[i].owner === x) continue;
      var a = area(inter(b, rings[i]));
      if (a > 0) s += 1 + 4 * a / Math.max(1, area(rings[i]));
    }
    return s;
  }
  /** Beside the ring, sides in the entry's order. `ok`: a further test of the box (room over
   *  large targets; then the spot that covers the least of other targets, the entry's order
   *  among equals); a card that is not adjacent gets a leader line, which must cross nothing. */
  function placeBeside(x, V, obstacles, cards, cross, ok) {
    var sides = sideOrder(x.e), best = null;
    for (var i = 0; i < sides.length; i++) {
      for (var j = 0; j < ALIGNS.length; j++) {
        var b = beside(x.ring, sides[i], ALIGNS[j], x.cw, x.ch);
        if (b.w > V.w || b.h > V.h) return null;
        b = clampInto(b, V);
        if (blocked(b, x.ring, obstacles, cards) || (ok && !ok(b))) continue;
        var adj = adjacentSide(b, x.ring);
        var ln = adj ? null : leaderOf(b, x.ring);
        if (ln && (!lineClear(ln, b, cards) || crosses(ln, x, cross))) continue;
        var p = {box: b, side: adj || sides[i], adjacent: !!adj, line: ln};
        var s = ok && cross ? overlapScore(b, x, cross.rings) : 0;
        if (!s) return p;
        if (!best || s < best.s) best = {s: s, p: p};
      }
    }
    return best ? best.p : null;
  }
  /** Pass 3, for a large target: inside its own spotlight, in a corner (top right first). */
  function placeInside(x, V, obstacles, cards, ok) {
    var r = x.ring, cw = x.cw, ch = x.ch;
    if (!roomy(r, cw, ch)) return null;
    var xs = [r.x + r.w - GAP - cw, r.x + GAP], ys = [r.y + GAP, r.y + r.h - GAP - ch];
    var corners = [[xs[0], ys[0]], [xs[0], ys[1]], [xs[1], ys[0]], [xs[1], ys[1]]];
    for (var i = 0; i < corners.length; i++) {
      var b = clampInto(R(corners[i][0], corners[i][1], cw, ch), V);
      if (b.x < r.x || b.y < r.y || b.x + cw > r.x + r.w || b.y + ch > r.y + r.h) continue;
      var bad = obstacles.some(function (o) { return hits(b, o); }) ||
        cards.some(function (c) { return hits(b, grow(c.box, 8)) || (c.line && lnHits(c.line, b)); }) || (ok && !ok(b));
      if (!bad) return {box: b, side: 'inside', adjacent: true, line: null};
    }
    return null;
  }
  /** The spots of a cw x ch card in the room V on a GRID px grid, off the ring and the obstacles,
   *  each with its distance to the ring: nearest first. */
  function freeSpots(x, V, obstacles, cw, ch) {
    var ring = x.ring, rc = centre(ring), near = grow(ring, 4);
    var cands = [];
    var xs = [], ys = [], v;
    for (v = V.x; v + cw <= V.x + V.w; v += GRID) xs.push(v);
    if (!xs.length || xs[xs.length - 1] + cw < V.x + V.w - 1) xs.push(Math.floor(V.x + V.w - cw));
    for (v = V.y; v + ch <= V.y + V.h; v += GRID) ys.push(v);
    if (!ys.length || ys[ys.length - 1] + ch < V.y + V.h - 1) ys.push(Math.floor(V.y + V.h - ch));
    var all = obstacles.concat([near]);
    ys.forEach(function (yy) {
      // the obstacles across this row, then only their extent across
      var row = all.filter(function (o) { return o.w > 0 && o.h > 0 && o.y < yy + ch && o.y + o.h > yy; });
      xs.forEach(function (xx) {
        for (var i = 0; i < row.length; i++) if (row[i].x < xx + cw && row[i].x + row[i].w > xx) return;
        var b = R(xx, yy, cw, ch), c = centre(b);
        cands.push({b: b, d: boxGap(b, ring), dc: (c.x - rc.x) * (c.x - rc.x) + (c.y - rc.y) * (c.y - rc.y)});
      });
    });
    cands.sort(function (a, b) { return a.d - b.d || a.dc - b.dc || a.b.y - b.b.y || a.b.x - b.b.x; });
    return cands;
  }
  /** Anywhere in the free room (24 px grid, nearest first), with a leader line that crosses no
   *  card, no other lit target, no number and no other leader line. With `ok` (over large
   *  targets) a spot that covers less of other targets may lie further off (OVER_PX a point of
   *  overlapScore). With `cross.lax` (the last try, when no such spot is left) the line may cross
   *  other lit targets, as few as it can. */
  function placeFree(x, V, obstacles, cards, cross, ok) {
    var ring = x.ring;
    if (x.cw > V.w || x.ch > V.h) return null;
    var cands = freeSpots(x, V, obstacles, x.cw, x.ch);
    var best = null;
    for (var k = 0; k < cands.length; k++) {
      var b = cands[k].b;
      if (best && !best.n && cands[k].d >= best.s) break;
      if (blocked(b, ring, obstacles, cards) || (ok && !ok(b))) continue;
      var ln = leaderOf(b, ring);
      if (!lineClear(ln, b, cards) || crosses(ln, x, cross)) continue;
      var n = cross && cross.lax ? ringsCrossed(ln, x, cross) : 0;
      var s = cands[k].d + (ok && cross ? OVER_PX * overlapScore(b, x, cross.rings) : 0);
      if (!best || n < best.n || (n === best.n && s < best.s)) best = {n: n, s: s, box: b, line: ln};
    }
    return best ? {box: best.box, side: 'free', adjacent: false, line: best.line} : null;
  }

  // Leader lines with bends. Where no spot is left whose straight line reaches the target without
  // crossing another lit target, a card in the free room may take a line along a CELL px grid,
  // around the other lit targets, the numbers, the cards and their lines (at most MAX_BENDS bends,
  // each costing BEND cells of line). The grid is laid with a cell centre on the target's centre;
  // the cost of a line to the target is searched once from the target outwards for every cell and
  // the direction a line arrives in (Dijkstra), and each spot reads its cost off that field.
  var DX = [1, 0, -1, 0], DY = [0, 1, 0, -1];
  /** The field of x's target, or null when no cell of the target is free. keepOut: rectangles no
   *  line goes through (the bar, the list). */
  function routeField(x, cross, cards, keepOut, W, H) {
    var ring = x.ring, C = CELL;
    var ox = ((ring.x + ring.w / 2) % C + C) % C, oy = ((ring.y + ring.h / 2) % C + C) % C;
    var cols = Math.max(0, Math.ceil((W - ox) / C)), rows = Math.max(0, Math.ceil((H - BAR_H - oy) / C));
    var n = cols * rows;
    if (!n) return null;
    var stop = new Uint8Array(n);
    var span = function (lo, hi, o, m) { return [Math.max(0, Math.ceil((lo - o) / C)), Math.min(m - 1, Math.floor((hi - o) / C))]; };
    var mark = function (r) {
      var a = span(r.x, r.x + r.w, ox, cols), b = span(r.y, r.y + r.h, oy, rows);
      for (var j = b[0]; j <= b[1]; j++) for (var i = a[0]; i <= a[1]; i++) stop[j * cols + i] = 1;
    };
    // a line: the cell nearest to each point every half cell along it (a chain no path slips through)
    var markLine = function (ln) {
      segsOf(ln).forEach(function (s) {
        var len = Math.sqrt((s.x2 - s.x1) * (s.x2 - s.x1) + (s.y2 - s.y1) * (s.y2 - s.y1));
        var k = Math.max(1, Math.ceil(len / (C / 2)));
        for (var t = 0; t <= k; t++) {
          var i = Math.round((s.x1 + (s.x2 - s.x1) * t / k - ox) / C), j = Math.round((s.y1 + (s.y2 - s.y1) * t / k - oy) / C);
          if (i >= 0 && j >= 0 && i < cols && j < rows) stop[j * cols + i] = 1;
        }
      });
    };
    keepOut.forEach(function (r) { if (r) mark(r); });
    cross.rings.forEach(function (r) { if (foreign(r, x)) mark(grow(r, 3)); });
    cross.badges.forEach(function (b) { mark(grow(b, 3)); });
    cards.forEach(function (c) {
      mark(grow(c.box, 4));
      if (c.line) markLine(c.line);
    });
    var INF = 1e9, dist = new Int32Array(n * 4), bk = [], s, d, q;
    for (s = 0; s < n * 4; s++) dist[s] = INF;
    var push = function (cost, state) { (bk[cost] || (bk[cost] = [])).push(state); };
    // the target: the free cells LEAD_IN inside its ring
    var ix = Math.min(LEAD_IN, ring.w / 2), iy = Math.min(LEAD_IN, ring.h / 2);
    var ti = span(ring.x + ix - 0.01, ring.x + ring.w - ix + 0.01, ox, cols), tj = span(ring.y + iy - 0.01, ring.y + ring.h - iy + 0.01, oy, rows);
    var any = false;
    for (var j = tj[0]; j <= tj[1]; j++) {
      for (var i = ti[0]; i <= ti[1]; i++) {
        q = j * cols + i;
        if (stop[q]) continue;
        any = true;
        for (d = 0; d < 4; d++) { dist[q * 4 + d] = 0; push(0, q * 4 + d); }
      }
    }
    if (!any) return null;
    // state q * 4 + e: in cell q, having come in direction e; its cost: that of the rest of the line
    for (var c = 0; c < bk.length; c++) {
      var list = bk[c];
      if (!list) continue;
      for (var k = 0; k < list.length; k++) {
        s = list[k];
        if (dist[s] !== c) continue;
        q = s >> 2;
        var e = s & 3, qi = q % cols, qj = (q - qi) / cols, pi = qi - DX[e], pj = qj - DY[e];
        if (pi < 0 || pj < 0 || pi >= cols || pj >= rows) continue;
        var p = pj * cols + pi;
        if (stop[p]) continue;
        for (d = 0; d < 4; d++) {
          if (d === (e + 2) % 4) continue;
          var nc = c + 1 + (d !== e ? BEND : 0);
          if (nc < dist[p * 4 + d]) { dist[p * 4 + d] = nc; push(nc, p * 4 + d); }
        }
      }
      bk[c] = null;
    }
    return {ox: ox, oy: oy, cols: cols, rows: rows, stop: stop, dist: dist};
  }
  /** The cheapest start of a line from a card at b (on the middle of an edge, first straight out
   *  of the card): {cost, q, d, sx, sy}, or null. */
  function routeStart(F, b) {
    var C = CELL, best = null, M = 16;
    var mx = b.x + b.w / 2, my = b.y + b.h / 2;
    var cell = function (i, j, d, sx, sy, off) {
      if (i < 0 || j < 0 || i >= F.cols || j >= F.rows) return;
      var q = j * F.cols + i;
      if (F.stop[q] || F.dist[q * 4 + d] >= 1e9) return;
      var cost = F.dist[q * 4 + d] + off / C / 4;
      if (!best || cost < best.cost) best = {cost: cost, q: q, d: d, sx: sx, sy: sy};
    };
    var i, j;
    var jb = Math.ceil((b.y + b.h + 2 - F.oy) / C), jt = Math.floor((b.y - 2 - F.oy) / C);
    for (i = Math.ceil((b.x + M - F.ox) / C); i <= Math.floor((b.x + b.w - M - F.ox) / C); i++) {
      var X = F.ox + i * C;
      cell(i, jb, 1, X, b.y + b.h, Math.abs(X - mx));
      cell(i, jt, 3, X, b.y, Math.abs(X - mx));
    }
    var ir = Math.ceil((b.x + b.w + 2 - F.ox) / C), il = Math.floor((b.x - 2 - F.ox) / C);
    for (j = Math.ceil((b.y + M - F.oy) / C); j <= Math.floor((b.y + b.h - M - F.oy) / C); j++) {
      var Y = F.oy + j * C;
      cell(ir, j, 0, b.x + b.w, Y, Math.abs(Y - my));
      cell(il, j, 2, b.x, Y, Math.abs(Y - my));
    }
    return best;
  }
  /** The line from a start (routeStart) down the field: straight on wherever that costs no more;
   *  null with more than MAX_BENDS bends. */
  function routeLine(F, from) {
    var C = CELL, cols = F.cols, q = from.q, d = from.d, pts = [{x: from.sx, y: from.sy}];
    var at = function (cell) { var i = cell % cols; return {x: F.ox + i * C, y: F.oy + (cell - i) / cols * C}; };
    var c = F.dist[q * 4 + d];
    for (var guard = 0; c > 0; guard++) {
      if (guard > cols * F.rows) return null;
      var i = q % cols, j = (q - i) / cols, next = -1, ne = -1, nc = 1e9;
      for (var k = 0; k < 4; k++) {
        var e = (d + k) % 4;
        if (k === 2) continue;
        var ni = i + DX[e], nj = j + DY[e];
        if (ni < 0 || nj < 0 || ni >= cols || nj >= F.rows) continue;
        var nq = nj * cols + ni;
        if (F.stop[nq]) continue;
        var cc = 1 + (e !== d ? BEND : 0) + F.dist[nq * 4 + e];
        if (cc < nc) { nc = cc; next = nq; ne = e; }
      }
      if (next < 0 || nc > c) return null;
      if (ne !== d) pts.push(at(q));
      q = next;
      d = ne;
      c = F.dist[q * 4 + d];
    }
    pts.push(at(q));
    if (pts.length - 2 > MAX_BENDS) return null;
    return {x1: pts[0].x, y1: pts[0].y, x2: pts[pts.length - 1].x, y2: pts[pts.length - 1].y, pts: pts};
  }
  /** Anywhere in the free room with a line with bends (field F): the cheapest line first (with
   *  `ok`, also the spot that covers less of other targets), at most ROUTE_MAX px of line. */
  function placeRouted(x, V, obstacles, cards, cross, ok, F) {
    if (!F || x.cw > V.w || x.ch > V.h) return null;
    var cands = [];
    freeSpots(x, V, obstacles, x.cw, x.ch).forEach(function (c) {
      if (blocked(c.b, x.ring, obstacles, cards) || (ok && !ok(c.b))) return;
      var from = routeStart(F, c.b);
      if (!from || from.cost * CELL > ROUTE_MAX) return;
      cands.push({b: c.b, from: from, s: from.cost * CELL + (ok ? OVER_PX * overlapScore(c.b, x, cross.rings) : 0)});
    });
    cands.sort(function (a, b) { return a.s - b.s; });
    for (var k = 0; k < cands.length && k < 24; k++) {
      var b = cands[k].b, ln = routeLine(F, cands[k].from);
      if (!ln || lnHits(ln, b) || !lineClear(ln, b, cards) || crosses(ln, x, cross)) continue;
      return {box: b, side: 'free', adjacent: false, line: ln};
    }
    return null;
  }
  /** A number at a corner of its ring (else along the top edge), apart from the others and, where
   *  it can be, off the open list (`avoid`); one that can only be under the list is hidden. */
  function placeBadges(shown, W, H, avoid) {
    var placed = [];
    var maxX = W - BADGE - 2, maxY = H - BAR_H - BADGE - 2, o = BADGE / 2;
    shown.forEach(function (x) {
      var r = x.ring;
      var cands = [[r.x - o, r.y - o], [r.x + r.w - o, r.y - o], [r.x - o, r.y + r.h - o], [r.x + r.w - o, r.y + r.h - o]];
      for (var k = 1; k * 22 <= r.w; k++) cands.push([r.x - o + k * 22, r.y - o]);
      var box = function (c) { return R(Math.round(clamp(c[0], 2, maxX)), Math.round(clamp(c[1], 2, maxY)), BADGE, BADGE); };
      var pick = null;
      for (var i = 0; i < cands.length && !pick; i++) {
        var b = box(cands[i]);
        if (avoid && hits(b, avoid)) continue;
        if (!placed.some(function (p) { return hits(grow(p, 2), b); })) pick = b;
      }
      x.badge = pick || box(cands[0]);
      x.badgeHidden = !!(avoid && hits(x.badge, avoid));
      placed.push(x.badge);
    });
  }
  // Overlapping holes become one: an even-odd fill would fill their overlap again.
  function holes(rings) {
    var list = rings.map(function (r) { return R(r.x, r.y, r.w, r.h); });
    var merged = true;
    while (merged) {
      merged = false;
      for (var i = 0; i < list.length && !merged; i++) {
        for (var j = i + 1; j < list.length; j++) {
          if (hits(list[i], list[j])) {
            list[i] = union(list[i], list[j]);
            list.splice(j, 1);
            merged = true;
            break;
          }
        }
      }
    }
    return list;
  }
  function f1(v) { return String(Math.round(v * 10) / 10); }
  function roundRect(r, rad) {
    rad = Math.max(0, Math.min(rad, r.w / 2, r.h / 2));
    var x = r.x, y = r.y, x2 = r.x + r.w, y2 = r.y + r.h, a = ' A' + f1(rad) + ' ' + f1(rad) + ' 0 0 1 ';
    return 'M' + f1(x + rad) + ' ' + f1(y) + ' H' + f1(x2 - rad) + a + f1(x2) + ' ' + f1(y + rad) +
      ' V' + f1(y2 - rad) + a + f1(x2 - rad) + ' ' + f1(y2) + ' H' + f1(x + rad) + a + f1(x) + ' ' + f1(y2 - rad) +
      ' V' + f1(y + rad) + a + f1(x + rad) + ' ' + f1(y) + ' Z';
  }
  function place(el, b) {
    el.style.left = Math.round(b.x) + 'px';
    el.style.top = Math.round(b.y) + 'px';
    if (b.w !== undefined && el.classList.contains('tour-ring')) {
      el.style.width = Math.round(b.w) + 'px';
      el.style.height = Math.round(b.h) + 'px';
    }
  }
  // the line in the ring colour under the leader keeps it visible where it crosses a lit target
  function drawLine(ln, id, peek) {
    var g = svg('g', {class: 'tour-leader-g' + (peek ? ' is-peek' : '')});
    var shape = function (attrs) {
      if (!ln.pts) return svg('line', Object.assign({x1: f1(ln.x1), y1: f1(ln.y1), x2: f1(ln.x2), y2: f1(ln.y2)}, attrs));
      return svg('polyline', Object.assign({points: ln.pts.map(function (p) { return f1(p.x) + ',' + f1(p.y); }).join(' ')}, attrs));
    };
    g.appendChild(shape({class: 'tour-leader-case'}));
    g.appendChild(svg('circle', {class: 'tour-leader-case', cx: f1(ln.x2), cy: f1(ln.y2), r: '4.5'}));
    g.appendChild(shape({class: 'tour-leader', 'data-tour-id': id}));
    g.appendChild(svg('circle', {class: 'tour-leader-dot', cx: f1(ln.x2), cy: f1(ln.y2), r: '3'}));
    els.lines.appendChild(g);
    return g;
  }
  function notch(el, side, b, ring) {
    if (side === 'top' || side === 'bottom') {
      var nx = clamp(ring.x + ring.w / 2 - b.x, 14, b.w - 14);
      el.style.setProperty('--tour-notch-x', Math.round(nx) + 'px');
    } else {
      var ny = clamp(ring.y + ring.h / 2 - b.y, 14, b.h - 14);
      el.style.setProperty('--tour-notch-y', Math.round(ny) + 'px');
    }
  }

  function stateOf(x) {
    if (x.r.state !== 'shown') return x.r.state;
    if (x.covered) return 'covered';
    if (x.mode === 'badge') return 'badge';
    return x.overflow ? 'overflow' : 'shown';
  }
  /** The text of an item is not all on the page (a 'badge' entry, a card without room or a short
   *  card): its number takes the focus and shows the full card while pointed at or focused. */
  function solo(x) { return x.mode === 'badge' || !x.card || x.compact; }

  /** The rings of an entry of several elements: one ring round all of them, or, where that ring
   *  would take in other lit targets (a toolbar that wraps), a ring round each element, joined
   *  where no other target lies between them (row by row). The first one carries the number. */
  function splitRing(x, shown) {
    var parts = x.r.parts;
    if (!parts) return [x.ring];
    var pad = padOf(x.e);
    var others = shown.filter(function (y) { return y !== x; }).map(function (y) { return y.ring; });
    var pieces = parts.map(function (p) { return inter(grow(p.visible, pad), p.clip) || p.visible; });
    var reaches = function (u, a, b) {
      return others.some(function (o) { return hits(u, o) && !hits(a, o) && !hits(b, o); });
    };
    for (var merged = true; merged && pieces.length > 1;) {
      merged = false;
      for (var i = 0; i < pieces.length && !merged; i++) {
        for (var j = i + 1; j < pieces.length; j++) {
          var u = union(pieces[i], pieces[j]);
          if (!reaches(u, pieces[i], pieces[j])) {
            pieces[i] = u;
            pieces.splice(j, 1);
            merged = true;
            break;
          }
        }
      }
    }
    return pieces.length > 1 ? pieces : [x.ring];
  }
  /** The share of an entry's rings under the box b. */
  function shareUnder(x, b) {
    var a = 0, all = 0;
    x.parts.forEach(function (r) { a += area(inter(r, b)); all += area(r); });
    return all ? a / all : 0;
  }

  /** Lay out and draw every row (resolved entry) of the tab; returns {overflow: n, hides}. */
  function draw(rows, W, H, narrow, listOpen) {
    hidePeek();
    els.root.classList.toggle('is-narrow', narrow);
    var n = 0;
    rows.forEach(function (x) {
      x.mode = x.e.mode === 'badge' ? 'badge' : 'callout';
      x.number = x.r.state === 'shown' ? ++n : null;
      x.ring = x.badge = x.card = x.line = x.cardEl = x.full = x.small = null;
      x.parts = [];
      x.side = x.field = null;
      x.adjacent = x.overflow = x.badgeHidden = x.covered = x.compact = false;
      if (x.number) {
        var g = grow(x.r.visible, padOf(x.e));
        x.ring = inter(g, x.r.clip) || x.r.visible;
      }
      x.state = stateOf(x);
    });
    var shown = rows.filter(function (x) { return x.number; });
    var splits = shown.map(function (x) { return splitRing(x, shown); });
    shown.forEach(function (x, i) {
      x.parts = splits[i];
      x.ring = x.parts[0];
      x.parts.forEach(function (r) { r.owner = x; });
    });

    // the list first: its box limits the room of the cards. On wide windows it docks on the side
    // that hides less of the lit targets (the shares hidden summed, a main working area's three
    // times); a target mostly under it is left to its row there
    renderList(rows);
    els.list.hidden = !listOpen;
    els.list.classList.remove('is-left');
    els.toggle.setAttribute('aria-expanded', listOpen ? 'true' : 'false');
    var listBox = listOpen ? fromDom(els.list.getBoundingClientRect()) : null;
    if (listBox && !narrow) {
      var under = function (b) {
        return shown.reduce(function (a, x) { return a + shareUnder(x, b) * (x.e.priority ? 3 : 1); }, 0);
      };
      if (under(R(INSET, listBox.y, listBox.w, listBox.h)) < under(listBox) - 1e-9) {
        els.list.classList.add('is-left');
        listBox = fromDom(els.list.getBoundingClientRect());
      }
      shown.forEach(function (x) {
        if (shareUnder(x, listBox) > COVERED) {
          x.covered = true;
          x.state = stateOf(x);
        }
      });
    }
    var listRight = !!listBox && !narrow && listBox.x > W / 2;
    var lit = shown.filter(function (x) { return !x.covered; });
    var bar = R(0, H - BAR_H, W, BAR_H);
    var V = R(INSET, INSET, W - 2 * INSET, H - BAR_H - 2 * INSET);
    if (listBox && !narrow) {
      var lx = listBox.x + listBox.w + INSET;
      V = listRight ? R(V.x, V.y, listBox.x - INSET - V.x, V.h) : R(lx, V.y, V.x + V.w - lx, V.h);
    }
    if (listBox && narrow) V = R(V.x, V.y, V.w, listBox.y - INSET - V.y);
    var rings = [];
    lit.forEach(function (x) { rings = rings.concat(x.parts); });
    placeBadges(lit, W, H, listBox);
    var badgeBoxes = lit.filter(function (x) { return !x.badgeHidden; }).map(function (x) { return x.badge; });
    var fixed = badgeBoxes.map(function (b) { return grow(b, 2); }).concat([bar], listBox ? [listBox] : []);
    var obstacles = rings.map(function (r) { return grow(r, 4); }).concat(fixed);
    var keepOut = [bar].concat(listBox ? [listBox] : []);
    // over the spotlight of a large target (a table, a plot, the 2D map): a card that fits in it
    // with room to spare, all the cards on it together (cover: the area each ring has under cards)
    // covering at most ROOM_SHARE of it
    var softObs = function (x) {
      return fixed.concat(rings.filter(function (r) { return r !== x.ring && !roomy(r, x.cw, x.ch); })
        .map(function (r) { return grow(r, 4); }));
    };
    var roomFor = function (x, cover) {
      return function (b) {
        for (var i = 0; i < rings.length; i++) {
          var a = area(inter(b, rings[i]));
          if (a && (!roomy(rings[i], x.cw, x.ch) || cover[i] + a > ROOM_SHARE * area(rings[i]))) return false;
        }
        return true;
      };
    };
    /** One spot for a card of x (x.cw x x.ch) by try t; cards: those placed. */
    var spot = function (x, t, step, cards, cover) {
      var cross = {rings: rings, badges: badgeBoxes, cards: cards, lax: !!t.lax};
      var o = t.soft ? softObs(x) : obstacles, ok = t.soft ? roomFor(x, cover) : null;
      if (step === 'beside') return placeBeside(x, V, o, cards, cross, ok) || (t.soft ? placeInside(x, V, o, cards, ok) : null);
      if (step === 'route') {
        // the field depends only on what is placed so far: one for the tries of an entry in a row
        var f = x.field;
        if (!f || f.cards !== cards || f.n !== cards.length) f = x.field = {cards: cards, n: cards.length, F: routeField(x, cross, cards, keepOut, W, H)};
        return placeRouted(x, V, o, cards, cross, ok, f.F);
      }
      return placeFree(x, V, o, cards, cross, ok);
    };

    // cards
    U.clear(els.cards);
    U.clear(els.lines);
    U.clear(els.srItems);
    var overflow = 0;
    var placed = [];
    var cover = rings.map(function () { return 0; });
    if (!narrow) {
      var callouts = lit.filter(function (x) { return x.mode === 'callout'; });
      callouts.forEach(function (x) { x.full = measured(cardEl(x, 'full')); });
      /** One layout of the cards, the entries in this order (those in `ahead` before all others);
       *  returns how many are left without one. */
      var layout = function (order, ahead) {
        var cards = [];
        var used = rings.map(function () { return 0; });
        var attempt = function (x, t, step) {
          if (x.card) return;
          if (t.small && !x.small) x.small = measured(cardEl(x, 'small'));
          var v = t.small ? x.small : x.full;
          x.cw = v.w;
          x.ch = v.h;
          var p = spot(x, t, step, cards, used);
          if (!p) return;
          x.card = p.box;
          x.side = p.side;
          x.adjacent = p.adjacent;
          x.line = p.line;
          x.compact = t.small;
          rings.forEach(function (r, i) { used[i] += area(inter(p.box, r)); });
          cards.push(p);
        };
        order.forEach(function (x) { x.card = x.side = x.line = null; x.adjacent = x.compact = false; });
        // each try beside the targets first, then anywhere: an entry's free spot never takes the
        // place beside its own target from a later entry
        var rest = order.filter(function (x) { return ahead.indexOf(x) < 0; });
        var groups = [ahead, rest.filter(function (x) { return !!x.e.priority; }), rest.filter(function (x) { return !x.e.priority; })];
        var run = function (group, tries) {
          tries.forEach(function (t) {
            if (t.route) {
              group.forEach(function (x) { attempt(x, t, 'route'); });
              return;
            }
            group.forEach(function (x) { attempt(x, t, 'beside'); });
            group.forEach(function (x) { attempt(x, t, 'free'); });
          });
        };
        // the main working area's cards with a straight line first, then the other cards beside
        // their targets, before a card of the main working area takes a line with bends or a spot
        // over a large target, which might be the place beside another target
        run(groups[0], TRIES);
        run(groups[1], TRIES.slice(0, 1));
        groups[2].forEach(function (x) { attempt(x, TRIES[0], 'beside'); });
        run(groups[1], TRIES.slice(1));
        run(groups[2], TRIES);
        // last, where no spot is left whose leader line crosses no other lit target: the short card
        // whose line crosses as few of them as it can (never a number or another line)
        groups.forEach(function (group) {
          group.forEach(function (x) { attempt(x, {small: true, soft: true, lax: true}, 'free'); });
        });
        return order.filter(function (x) { return !x.card; }).length;
      };
      var KEYS = ['card', 'side', 'adjacent', 'line', 'compact'];
      var keep1 = function (x) { var o = {}; KEYS.forEach(function (k) { o[k] = x[k]; }); return o; };
      var left = layout(callouts, []);
      if (left) {
        // again with the entries left without a card first, each in its group (the main working
        // area still before the rest), then before all others; the layout that leaves the fewest
        // without one is kept
        var out = callouts.filter(function (x) { return !x.card; });
        var best = callouts.map(keep1);
        [function () { return layout(out.concat(callouts.filter(function (x) { return out.indexOf(x) < 0; })), []); },
         function () { return layout(callouts, out); }].forEach(function (again) {
          if (!left) return;
          var n = again();
          if (n < left) {
            left = n;
            best = callouts.map(keep1);
          }
        });
        callouts.forEach(function (x, i) { KEYS.forEach(function (k) { x[k] = best[i][k]; }); });
      }
      callouts.forEach(function (x) {
        var keep = x.card ? (x.compact ? x.small : x.full) : null;
        [x.full, x.small].forEach(function (v) { if (v && v !== keep && v.el.parentNode) v.el.parentNode.removeChild(v.el); });
        if (keep) {
          var el = x.cardEl = keep.el;
          place(el, x.card);
          el.setAttribute('data-side', x.side);
          el.classList.toggle('is-adjacent', x.adjacent);
          if (x.adjacent && x.side !== 'inside') notch(el, x.side, x.card, x.ring);
          el.style.visibility = '';
          if (x.line) drawLine(x.line, x.e.id, false);
          placed.push({box: x.card, line: x.line});
          rings.forEach(function (r, i) { cover[i] += area(inter(x.card, r)); });
        } else {
          x.overflow = true;
          overflow++;
        }
        x.state = stateOf(x);
      });
      // the cards in the order of their numbers, as screen readers go through them
      callouts.filter(function (x) { return x.cardEl; }).sort(function (a, b) { return a.number - b.number; })
        .forEach(function (x) { els.cards.appendChild(x.cardEl); });
    }
    shown.forEach(markRow);

    // scrim, rings, numbers; the text of the numbers without a full card for screen readers (in
    // the narrow layout while the list is closed, every number)
    var d = 'M0 0 H' + W + ' V' + H + ' H0 Z';
    holes(rings).forEach(function (r) { d += ' ' + roundRect(r, 6); });
    els.scrim.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    els.lines.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    els.scrimPath.setAttribute('d', d);
    U.clear(els.rings);
    U.clear(els.badges);
    lit.forEach(function (x) {
      x.parts.forEach(function (r, i) {
        var ring = h('div', {class: 'tour-ring' + (i ? ' is-part' : ''), dataset: {tourId: x.e.id}});
        place(ring, r);
        els.rings.appendChild(ring);
      });
      var alone = solo(x) && (!narrow || !listOpen);
      var srId = 'tour-sr-' + x.number;
      if (alone) {
        els.srItems.appendChild(h('p', {id: srId}, '第 ' + x.number + ' 项：' + (x.e.title_zh || '') + '。' +
          linesOf(x.e).map(plainLine).join('；') + '。'));
      }
      var b = h('button', {type: 'button', class: 'tour-badge', tabindex: alone && !x.badgeHidden ? '0' : '-1', dataset: {tourId: x.e.id},
                           'aria-label': '第 ' + x.number + ' 项：' + (x.e.title_zh || ''), 'aria-describedby': alone ? srId : null,
                           hidden: x.badgeHidden},
        String(x.number));
      place(b, x.badge);
      wireBadge(b, x);
      els.badges.appendChild(b);
    });

    // the bar and the dialog's description
    var on = shown.length;
    var cov = shown.filter(function (x) { return x.covered; }).length;
    var off = rows.filter(function (x) { return x.state === 'offscreen'; }).length;
    var pend = rows.filter(function (x) { return x.state === 'pending'; }).length;
    var parts = ['已标出 ' + on + ' 项'];
    if (overflow) parts.push(overflow + ' 项只标编号');
    if (cov) parts.push(cov + ' 项在列表下');
    if (off) parts.push(off + ' 项不在视野内');
    if (pend) parts.push(pend + ' 项需先操作');
    els.sum.textContent = parts.join(' · ');
    els.desc.textContent = '本页已标出 ' + on + ' 项' + (off + pend ? '，另有 ' + (off + pend) + ' 项当前看不到' : '') +
      '。卡片写出各项的操作；只标编号的项，用 Tab 选中编号或指向编号即显示说明。「列表」按编号列出全部说明。';

    // the transient card of a number: beside its target like the others, clear of the cards
    // placed, else over a large target, else with a line that crosses other targets
    var peekSpot = function (x, cw, ch) {
      var keep = [x.cw, x.ch];
      x.cw = cw;
      x.ch = ch;
      var p = null;
      var steps = [[{}, 'beside'], [{}, 'free'], [{}, 'route'], [{soft: true}, 'beside'], [{soft: true}, 'free'],
                   [{soft: true}, 'route'], [{soft: true, lax: true}, 'free']];
      for (var i = 0; i < steps.length && !p; i++) p = spot(x, steps[i][0], steps[i][1], placed, cover);
      x.cw = keep[0];
      x.ch = keep[1];
      return p;
    };
    st.last = {W: W, H: H, narrow: narrow, listOpen: listOpen, V: V, rings: rings, badges: badgeBoxes, cards: placed,
               bar: bar, listBox: listBox, listRight: listRight, rows: rows, peekSpot: peekSpot};
    placeToasts();
    var hides = !!listBox && !narrow && shown.some(function (x) { return x.parts.some(function (r) { return hits(r, listBox); }); });
    return {overflow: overflow, hides: hides};
  }

  function wireBadge(b, x) {
    b.addEventListener('click', function (ev) {
      ev.stopPropagation();
      showRow(x.e.id);
    });
    var peekable = function () { return st.last && (st.last.narrow || solo(x)); };
    b.addEventListener('mouseenter', function () { if (peekable()) showPeek(x.e.id); });
    b.addEventListener('mouseleave', function () { if (peekable()) hidePeekSoon(); });
    b.addEventListener('focus', function () { if (peekable()) showPeek(x.e.id); });
    b.addEventListener('blur', function () { if (peekable()) hidePeekSoon(); });
  }
  function rowOf(id) {
    var rows = st.last ? st.last.rows : [];
    return rows.find(function (x) { return x.e.id === id; }) || null;
  }
  /** Open the list (if needed) and bring the entry's row into view with the focus on it. */
  function showRow(id) {
    if (els.list.hidden) {
      st.listUser = true;
      relayout();
    }
    var li = els.list.querySelector('.tour-li[data-tour-id="' + cssEsc(id) + '"]');
    if (!li) return;
    li.scrollIntoView({block: 'nearest', inline: 'nearest'});
    li.focus({preventScroll: true});
  }
  /** Scroll the element into its scroll containers and on until it is clear of the bar (and of the
   *  bottom sheet), as far as they can scroll; its top stays in view. Sideways, a container that
   *  scrolls brings the element's start edge into view (a plot wider than its column). */
  function reveal(el) {
    el.scrollIntoView({block: 'nearest', inline: 'nearest'});
    var r = el.getBoundingClientRect();
    var bottom = vh() - BAR_H - INSET;
    if (isNarrow() && !els.list.hidden) bottom = Math.min(bottom, els.list.getBoundingClientRect().top - INSET);
    var dy = Math.min(r.bottom - bottom, r.top - clipOf(el).y - INSET);
    var p;
    for (p = el.parentElement; p && dy > 0.5; p = p.parentElement) {
      if (!/auto|scroll/.test(getComputedStyle(p).overflowY)) continue;
      var room = p.scrollHeight - p.clientHeight - p.scrollTop;
      if (room < 1) continue;
      var s = Math.min(room, dy);
      p.scrollTop += s;
      dy -= s;
    }
    for (p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      if (!/auto|scroll/.test(getComputedStyle(p).overflowX) || p.scrollWidth <= p.clientWidth + 1) continue;
      var box = p.getBoundingClientRect(), left = box.left + p.clientLeft, right = left + p.clientWidth;
      var e = el.getBoundingClientRect();
      if (e.left < left - 0.5 || (e.right > right + 0.5 && e.left > left + INSET)) p.scrollLeft += e.left - left - Math.min(INSET, Math.max(0, p.clientWidth - e.width));
    }
  }
  /** Does the narrow layout's bottom sheet hide (most of) the entry's target, or its number? */
  function underSheet(x) {
    var L = st.last;
    if (!L || !L.narrow || !L.listBox || !x || !x.ring) return false;
    return x.badgeHidden || shareUnder(x, L.listBox) > COVERED;
  }
  /** 「滚动到此处」: bring the target into view, lay out, and once more after the page settled. The
   *  focus goes to its row, or, when the list (the bottom sheet of a narrow window) would cover the
   *  target, the list closes and the focus goes to its card or number (which shows its card). A
   *  target that no scrolling brings into view is marked in its row. */
  function scrollToEntry(id) {
    var e = entryOf(id);
    if (!e) return;
    var tab = st.tab;
    var go = function () {
      var r = resolveEntry(e, makeCtx(st.tab));
      if (r.els[0]) reveal(r.els[0]);
      relayout();
      var x = rowOf(id);
      if (x && (x.covered || underSheet(x))) {
        st.listUser = false;
        relayout();
        x = rowOf(id);
      }
      focusEntry(id, x);
      return x;
    };
    go();
    var t = setTimeout(function () {
      st.later = st.later.filter(function (y) { return y !== t; });
      if (!st.open || st.tab !== tab) return;
      var x = rowOf(id);
      if (!x || x.state === 'offscreen') x = go();
      if (x && x.state === 'offscreen' && !st.stuck[id]) {
        st.stuck[id] = true;
        relayout();
        focusEntry(id, rowOf(id));
      }
    }, SLOW_MS);
    st.later.push(t);
  }
  function focusEntry(id, x) {
    var li = els.list.hidden ? null : els.list.querySelector('.tour-li[data-tour-id="' + cssEsc(id) + '"]');
    var badge = els.badges.querySelector('.tour-badge[data-tour-id="' + cssEsc(id) + '"]');
    var t = li || (x && x.cardEl) || (badge && badge.tabIndex >= 0 && !badge.hidden ? badge : null) || els.title;
    if (li) li.scrollIntoView({block: 'nearest', inline: 'nearest'});
    t.focus({preventScroll: true});
  }

  // the card of a number, shown while the number is pointed at or focused: placed like the other
  // cards and clear of them (peekSpot of the layout); where no spot is left, over the other cards
  // beside its number (never over the number), with its own leader line
  function showPeek(id) {
    clearTimeout(st.peekTimer);
    var x = rowOf(id);
    if (!st.open || !x || !x.ring || !st.last) return;
    if (st.peek && st.peek.id === id) return;
    hidePeek();
    var el = measured(cardEl(x, 'peek')).el;
    var cw = el.offsetWidth, ch = el.offsetHeight, L = st.last;
    var p = L.peekSpot(x, cw, ch);
    if (!p) {
      var bx = x.badge, best = null;
      [R(bx.x + BADGE + 6, bx.y, cw, ch), R(bx.x - 6 - cw, bx.y, cw, ch), R(bx.x, bx.y + BADGE + 6, cw, ch), R(bx.x, bx.y - 6 - ch, cw, ch)]
        .forEach(function (c, i) {
          var b = clampInto(c, L.V);
          var s = (hits(b, grow(bx, 4)) ? 4 : 0) + (hits(b, grow(x.ring, 4)) ? 2 : 0) + i / 10;
          if (!best || s < best.s) best = {s: s, b: b};
        });
      var adj = adjacentSide(best.b, x.ring);
      p = {box: best.b, side: adj || 'free', adjacent: !!adj, line: adj ? null : leaderOf(best.b, x.ring)};
    }
    place(el, p.box);
    el.setAttribute('data-side', p.side);
    el.classList.toggle('is-adjacent', p.adjacent);
    if (p.adjacent && p.side !== 'inside') notch(el, p.side, p.box, x.ring);
    el.style.visibility = '';
    st.peek = {id: id, el: el, box: p.box, line: p.line ? drawLine(p.line, id, true) : null};
    placeToasts();
  }
  function hidePeek() {
    clearTimeout(st.peekTimer);
    if (!st.peek) return;
    var p = st.peek;
    st.peek = null;
    if (p.el && p.el.parentNode) {
      if (p.el.contains(document.activeElement) && els.title) els.title.focus({preventScroll: true});
      p.el.parentNode.removeChild(p.el);
    }
    if (p.line && p.line.parentNode) p.line.parentNode.removeChild(p.line);
  }
  function hidePeekSoon() {
    clearTimeout(st.peekTimer);
    st.peekTimer = setTimeout(function () {
      var p = st.peek;
      if (!p) return;
      if (p.el.matches(':hover') || p.el.contains(document.activeElement)) return;
      var badge = els.badges.querySelector('.tour-badge[data-tour-id="' + cssEsc(p.id) + '"]');
      if (badge && (badge.matches(':hover') || badge === document.activeElement)) return;
      hidePeek();
    }, 250);
  }

  // the focus inside the overlay survives a redraw (cards, badges and rows are made again)
  function focusKey() {
    var a = document.activeElement;
    if (!a || !els.root.contains(a)) return null;
    if (a === els.title || a === els.toggle || a === els.close) return {el: a};
    var holder = a.closest('[data-tour-id]');
    var cls = ['tour-more', 'tour-li-scroll', 'tour-badge', 'tour-li'].find(function (c) { return a.classList.contains(c); }) || null;
    return {id: holder ? holder.getAttribute('data-tour-id') : null, inList: els.list.contains(a), cls: cls};
  }
  function restoreKey(k) {
    if (!k || !st.open) return;
    var a = document.activeElement;
    if (a && a !== document.body && els.root.contains(a)) return;
    var t = null;
    if (k.el) t = k.el;
    else if (k.id) {
      var scope = k.inList ? els.list : k.cls === 'tour-badge' ? els.badges : els.cards;
      var holder = scope.querySelector('[data-tour-id="' + cssEsc(k.id) + '"]');
      t = holder && k.cls && !holder.classList.contains(k.cls) ? holder.querySelector('.' + k.cls) : holder;
    }
    (t && t.isConnected && rendered(t) ? t : els.title).focus({preventScroll: true});
  }

  function rowsOf(tab) {
    var ctx = makeCtx(tab);
    return entriesFor(tab).map(function (e) { return {e: e, r: resolveEntry(e, ctx)}; });
  }
  // the list is open on narrow windows, after a card found no room, and while nothing of the
  // tab's own is on the page (only entries that need a step first: the list says which)
  function wantList(narrow, rows) {
    if (st.listUser !== null) return st.listUser;
    if (narrow || st.autoList) return true;
    var own = (rows || []).filter(function (x) { return x.e.page !== '*' && x.r.state !== 'absent'; });
    return own.length > 0 && !own.some(function (x) { return x.r.state === 'shown'; });
  }
  function signature(rows, W, H, narrow, listOpen) {
    var q = function (b) { return b ? [b.x, b.y, b.w, b.h].map(Math.round).join(',') : '-'; };
    return [st.tab, W, H, narrow ? 1 : 0, listOpen ? 1 : 0].concat(rows.map(function (x) {
      return x.e.id + ':' + x.r.state + ':' + q(x.r.visible) + ':' + q(x.r.clip);
    })).join('|');
  }
  /** One resolve and, when anything changed (or forced), one layout and drawing pass. */
  function pass(force) {
    if (!st.open) return false;
    var W = vw(), H = vh(), narrow = W < BREAKPOINT;
    if (st.stuckAt !== W + 'x' + H) {
      st.stuck = {};
      st.stuckAt = W + 'x' + H;
    }
    var rows = rowsOf(st.tab);
    var listOpen = wantList(narrow, rows);
    var sig = signature(rows, W, H, narrow, listOpen);
    if (!force && sig === st.sig) return false;
    var key = focusKey();
    var res = draw(rows, W, H, narrow, listOpen);
    if (!narrow && st.listUser === null) {
      if (res.overflow && !listOpen) {
        st.autoList = true;
        listOpen = true;
        res = draw(rows, W, H, narrow, true);
      }
      if (listOpen && st.autoList && res.hides) {
        // the list would cover a lit target: keep it closed (the bar counts the entries without
        // room; their numbers show their cards, and 「列表」 opens it)
        st.autoList = false;
        listOpen = false;
        res = draw(rows, W, H, narrow, false);
      }
    }
    st.sig = signature(rows, W, H, narrow, listOpen);
    restoreKey(key);
    return true;
  }
  function schedule(force) {
    if (!st.open) return;
    if (force) st.force = true;
    if (st.raf) return;
    st.raf = requestAnimationFrame(function () {
      st.raf = 0;
      var f = st.force;
      st.force = false;
      pass(f);
    });
  }
  // content changes: at most one pass per SLOW_MS
  function slow() {
    if (!st.open || st.slow) return;
    st.slow = setTimeout(function () { st.slow = 0; schedule(); }, SLOW_MS);
  }
  function later(ms) {
    var t = setTimeout(function () {
      st.later = st.later.filter(function (x) { return x !== t; });
      schedule(true);
    }, ms);
    st.later.push(t);
  }
  function stopTimers() {
    if (st.raf) cancelAnimationFrame(st.raf);
    st.raf = 0;
    clearTimeout(st.slow);
    st.slow = 0;
    st.later.forEach(clearTimeout);
    st.later = [];
  }

  // ------------------------------------------------------------------ observers
  function observe() {
    unobserve();
    var pane = document.getElementById('pane-' + st.tab);
    var main = document.getElementById('main');
    if (window.ResizeObserver) {
      st.ro = new ResizeObserver(function () { schedule(); });
      [pane, main].forEach(function (x) { if (x) st.ro.observe(x); });
    }
    // the page scrolled (the wheel over the overlay, 「滚动到此处」, a list of the page)
    st.onScroll = function (ev) { if (!ours(ev.target)) schedule(); };
    document.addEventListener('scroll', st.onScroll, true);
    var toasts = document.getElementById('toasts');
    if (window.MutationObserver && toasts) {
      st.toastMo = new MutationObserver(placeToasts);
      st.toastMo.observe(toasts, {childList: true});
    }
    if (window.MutationObserver) {
      st.mo = new MutationObserver(slow);
      if (pane) st.mo.observe(pane, {childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'class', 'open']});
      var top = document.querySelector('header.topbar');
      if (top) st.mo.observe(top, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'class']});
    }
  }
  function unobserve() {
    if (st.ro) { st.ro.disconnect(); st.ro = null; }
    if (st.mo) { st.mo.disconnect(); st.mo = null; }
    if (st.toastMo) { st.toastMo.disconnect(); st.toastMo = null; }
    if (st.onScroll) { document.removeEventListener('scroll', st.onScroll, true); st.onScroll = null; }
  }

  // ------------------------------------------------------------------ messages
  /** While the overlay is open, the messages (toasts, drawn over it) go to a free spot: off the lit
   *  targets, the cards and the numbers, never over the bar or the list. Bottom right (above the
   *  bar or the bottom sheet, left of a list docked on the right) where there is room, else the
   *  nearest free spot. With no free spot and the list open (lit targets tile the page), over the
   *  list's foot, as wide as its inside, and the list's rows scroll clear of them; else where they
   *  cover the least. Again on every drawing and message. */
  function placeToasts() {
    var box = document.getElementById('toasts');
    var L = st.last;
    if (!st.open || !L || !box) return;
    var bs = document.body.style, W = L.W, H = L.H;
    var set = function (b, r) {
      bs.setProperty('--tour-toast-b', Math.round(b) + 'px');
      bs.setProperty('--tour-toast-r', Math.round(r) + 'px');
    };
    bs.removeProperty('--tour-toast-w');
    els.list.style.removeProperty('--tour-toast-h');
    var b0 = (L.narrow && L.listBox ? H - L.listBox.y : BAR_H) + 8, r0 = L.listRight ? W - L.listBox.x + 8 : 14;
    var hard = [L.bar].concat(L.listBox ? [L.listBox] : []);
    var avoid = L.rings.concat(L.badges, L.cards.map(function (c) { return c.box; }), st.peek ? [st.peek.box] : [])
      .map(function (a) { return grow(a, 4); });
    // twice at most: moved to the left, a long message may wrap and grow taller
    if (!box.children.length) { set(b0, r0); return; }
    for (var round = 0; round < 2; round++) {
      var now = box.getBoundingClientRect();
      if (now.width < 1 || now.height < 1) { set(b0, r0); return; }
      var w = now.width, hh = now.height, x0 = W - r0 - w, y0 = H - b0 - hh, best = null, v;
      var xs = [], ys = [];
      for (v = x0; v >= INSET - 0.5; v -= GRID) xs.push(v);
      for (v = y0; v >= INSET - 0.5; v -= GRID) ys.push(v);
      // and right beside every box to keep clear of: a free band narrower than the grid step
      // (the strip between the tab ring and the header's rings) is found too
      hard.concat(avoid).forEach(function (o) {
        [o.x + o.w, o.x - w].forEach(function (u) { if (u >= INSET - 0.5 && u <= x0 + 0.5) xs.push(u); });
        [o.y + o.h, o.y - hh].forEach(function (u) { if (u >= INSET - 0.5 && u <= y0 + 0.5) ys.push(u); });
      });
      if (!xs.length) xs.push(Math.max(0, x0));
      if (!ys.length) ys.push(Math.max(0, y0));
      for (var j = 0; j < ys.length; j++) {
        for (var i = 0; i < xs.length; i++) {
          var b = R(xs[i], ys[j], w, hh);
          if (hard.some(function (o) { return hits(b, o); })) continue;
          var over = 0;
          for (var k = 0; k < avoid.length; k++) over += area(inter(b, avoid[k]));
          var d = (x0 - b.x) * (x0 - b.x) + (y0 - b.y) * (y0 - b.y);
          if (!best || over < best.over || (over === best.over && d < best.d)) best = {over: over, d: d, b: b};
        }
      }
      if (!best) { set(b0, r0); return; }
      if (best.over > 0 && L.listBox) {
        var lb = L.listBox;
        bs.setProperty('--tour-toast-w', Math.max(120, Math.round(lb.w - 2 * INSET)) + 'px');
        set(H - (lb.y + lb.h) + INSET, W - (lb.x + lb.w) + INSET);
        els.list.style.setProperty('--tour-toast-h', Math.ceil(box.getBoundingClientRect().height + INSET) + 'px');
        return;
      }
      set(H - best.b.y - hh, W - best.b.x - w);
      var after = box.getBoundingClientRect();
      if (Math.abs(after.width - w) < 1 && Math.abs(after.height - hh) < 1) return;
    }
  }

  // ------------------------------------------------------------------ the wheel
  // The overlay takes every pointer event; the wheel still scrolls the page under the pointer (the
  // nearest scroll container that can move that way), never a plot's or the map's own zoom.
  function pageAt(px, py) {
    var all = document.elementsFromPoint ? document.elementsFromPoint(px, py) : [];
    for (var i = 0; i < all.length; i++) {
      if (!ours(all[i]) && all[i] !== document.documentElement && all[i] !== document.body) return all[i];
    }
    return null;
  }
  function scrollerFor(el, dx, dy) {
    for (var p = el; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      var cs = getComputedStyle(p);
      if (dy && /auto|scroll/.test(cs.overflowY) &&
          (dy > 0 ? p.scrollTop + p.clientHeight < p.scrollHeight - 1 : p.scrollTop > 0)) return p;
      if (dx && /auto|scroll/.test(cs.overflowX) &&
          (dx > 0 ? p.scrollLeft + p.clientWidth < p.scrollWidth - 1 : p.scrollLeft > 0)) return p;
    }
    return null;
  }
  function onWheel(ev) {
    if (!st.open || ev.ctrlKey || els.list.contains(ev.target)) return;
    var k = ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? vh() * 0.9 : 1;
    var dx = ev.deltaX * k, dy = ev.deltaY * k;
    if (ev.shiftKey && !dx) { dx = dy; dy = 0; }
    ev.preventDefault();
    var under = pageAt(ev.clientX, ev.clientY);
    var sc = under && scrollerFor(under, dx, dy);
    if (sc) sc.scrollBy(dx, dy);
  }

  // ------------------------------------------------------------------ open, close
  function syncButton() {
    var b = document.getElementById('tour-open');
    if (b) b.setAttribute('aria-expanded', st.open ? 'true' : 'false');
  }
  function setTitle() {
    els.titleTab.textContent = tabZh(st.tab);
  }
  /** Say something through the bar's polite live region (a tab switch while open). */
  function announce(text) {
    els.live.textContent = '';
    setTimeout(function () { if (st.open) els.live.textContent = text; }, 60);
  }
  function validTab(t) {
    var tabs = (LCMS.ui.shell && LCMS.ui.shell.tabs) || [];
    return tabs.some(function (x) { return x.name === t; });
  }
  /** Show the guide of a tab (default: the current one) over it. opts.from: the element the focus
   *  goes back to on closing (default: the one focused now). */
  function open(opts) {
    var o = opts || {};
    var shell = LCMS.ui.shell || {};
    var tab = o.tab && validTab(o.tab) ? o.tab : shell.current;
    if (!tab) return false;
    if (st.open) {
      if (tab !== st.tab && typeof shell.show === 'function') shell.show(tab);
      return true;
    }
    hint.dismiss();
    if (tab !== shell.current && typeof shell.show === 'function') shell.show(tab);
    var H = LCMS.help;
    if (H && typeof H.isOpen === 'function' && H.isOpen() && !H.docked()) H.close({restoreFocus: false});
    build();
    var a = document.activeElement;
    st.from = o.from || (a && a !== document.body && a !== document.documentElement && !ours(a) ? a : null);
    st.open = true;
    st.tab = tab;
    st.sig = '';
    st.listUser = null;
    st.autoList = false;
    st.stuck = {};
    setTitle();
    els.root.hidden = false;
    document.body.classList.add('tour-active');
    pass(true);
    els.title.focus({preventScroll: true});
    observe();
    later(SLOW_MS);
    syncButton();
    bus.emit('tour:changed', {open: true, tab: tab});
    return true;
  }
  /** Close; the focus goes back to where it was (else to the 「操作说明」 button) unless
   *  opts.restoreFocus is false. */
  function close(opts) {
    if (!st.open) return false;
    var o = opts || {};
    var tab = st.tab, from = st.from;
    st.open = false;
    st.from = null;
    stopTimers();
    unobserve();
    hidePeek();
    els.root.hidden = true;
    document.body.classList.remove('tour-active');
    document.body.style.removeProperty('--tour-toast-b');
    document.body.style.removeProperty('--tour-toast-r');
    document.body.style.removeProperty('--tour-toast-w');
    if (els.list) els.list.style.removeProperty('--tour-toast-h');
    // nothing of the last drawing stays (its rows hold the page's elements)
    [els.rings, els.badges, els.cards, els.lines, els.srItems, els.list].forEach(function (el) { U.clear(el); });
    els.scrimPath.setAttribute('d', '');
    els.sum.textContent = els.desc.textContent = els.live.textContent = '';
    st.last = null;
    st.tab = null;
    st.sig = '';
    syncButton();
    if (o.restoreFocus !== false) {
      var t = from && rendered(from) && !(from.closest && from.closest('[inert]')) ? from : document.getElementById('tour-open');
      if (t) t.focus({preventScroll: true});
    }
    bus.emit('tour:changed', {open: false, tab: tab});
    return true;
  }
  function toggle(opts) { return st.open ? close(opts) : open(opts); }
  /** Force a resolve and layout pass now. */
  function relayout() { return pass(true); }

  function report() {
    var L = st.last;
    if (!st.open || !L) {
      var tab = LCMS.ui.shell ? LCMS.ui.shell.current : null;
      return {open: false, tab: null, narrow: isNarrow(), listOpen: false, entries: rowsOf(tab).map(function (x) {
        return {id: x.e.id, state: x.r.state === 'shown' && x.e.mode === 'badge' ? 'badge' : x.r.state, number: null, ring: null,
                rings: null, card: null, compact: false, side: null, adjacent: false, leader: false, badge: null, pre_zh: x.e.pre_zh || null};
      })};
    }
    return {open: true, tab: st.tab, narrow: L.narrow, listOpen: !els.list.hidden,
            entries: L.rows.map(function (x) {
              return {id: x.e.id, state: x.state, number: x.number || null, ring: x.covered ? null : rounded(x.ring),
                      rings: !x.covered && x.parts && x.parts.length > 1 ? x.parts.map(rounded) : null,
                      card: rounded(x.card), compact: !!(x.card && x.compact), side: x.card ? x.side : null,
                      adjacent: !!(x.card && x.adjacent), leader: !!(x.card && x.line),
                      badge: x.number && x.badge && !x.badgeHidden ? rounded(x.badge) : null, pre_zh: x.e.pre_zh || null};
            })};
  }
  function resolvePublic(idOrEntry) {
    var e = entryOf(idOrEntry);
    var r = resolveEntry(e, makeCtx(st.open ? st.tab : (LCMS.ui.shell && LCMS.ui.shell.current)));
    return {state: r.state, els: r.els, box: rounded(r.box), visible: rounded(r.visible)};
  }

  // ------------------------------------------------------------------ keys
  function dialogOpen() { return !!document.querySelector('dialog[open]'); }
  function isQ(e) { return e.key === '?' && !e.ctrlKey && !e.altKey && !e.metaKey; }
  function isF1(e) { return e.key === 'F1' && !e.ctrlKey && !e.altKey && !e.metaKey; }
  /** The Tab order: the bar's buttons, then by number each card's buttons or the number itself (an
   *  item without its full card on the page; its card shows while it has the focus), then the list. */
  function focusables() {
    var SEL = 'button:not([disabled]), a[href], [tabindex="0"]';
    var all = function (root) { return root ? Array.prototype.slice.call(root.querySelectorAll(SEL)) : []; };
    var order = [els.toggle, els.close];
    var rows = st.last ? st.last.rows.filter(function (x) { return x.number && !x.covered; }) : [];
    rows.forEach(function (x) {
      var q = '[data-tour-id="' + cssEsc(x.e.id) + '"]';
      order = order.concat(all(els.cards.querySelector('.tour-card:not(.is-peek)' + q)));
      var b = els.badges.querySelector('.tour-badge' + q);
      if (b && b.tabIndex >= 0) order.push(b);
      if (st.peek && st.peek.id === x.e.id) order = order.concat(all(st.peek.el));
    });
    order = order.concat(all(els.list));
    return order.filter(function (el, i) { return order.indexOf(el) === i && rendered(el); });
  }
  function cycle(dir) {
    var list = focusables();
    if (!list.length) { els.title.focus({preventScroll: true}); return; }
    var i = list.indexOf(document.activeElement);
    var j = i < 0 ? (dir > 0 ? 0 : list.length - 1) : (i + dir + list.length) % list.length;
    list[j].focus({preventScroll: true});
  }
  function onKeyDown(e) {
    if (!st.open) {
      if (e.code) st.down[e.code] = true;
      if (hint.el && (e.key === 'Escape' || e.key === 'Esc')) hint.dismiss();
      if (isF1(e)) {
        e.preventDefault();
        if (e.repeat || dialogOpen()) return;
        e.stopPropagation();
        open({});
      } else if (isQ(e) && !e.repeat && !e.isComposing && e.keyCode !== 229 && !U.isTyping(e) && !dialogOpen()) {
        e.preventDefault();
        e.stopPropagation();
        open({});
      }
      return;
    }
    if (dialogOpen()) return;
    var k = e.key;
    if (k === 'Escape' || k === 'Esc') {
      e.preventDefault();
      e.stopPropagation();
      close();
      return;
    }
    if (isQ(e) || isF1(e)) {
      e.preventDefault();
      e.stopPropagation();
      if (!e.repeat) close();
      return;
    }
    if (k === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault();
      e.stopPropagation();
      cycle(e.shiftKey ? -1 : 1);
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) {
      // Ctrl/Cmd+Enter would start processing; other combinations (Alt+1..8, Ctrl+S) go on
      if (k === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); }
      return;
    }
    e.stopPropagation();
  }
  function onKeyUp(e) {
    var held = !!(e.code && st.down[e.code]);
    if (e.code) delete st.down[e.code];
    if (!st.open || dialogOpen()) return;
    // the release of a key pressed before the overlay opened reaches the page (Space held over the
    // 2D map must end its panning); a key pressed while open is kept from it, as its keydown was
    if (!held) e.stopPropagation();
  }
  window.addEventListener('keydown', onKeyDown, true);
  window.addEventListener('keyup', onKeyUp, true);
  window.addEventListener('blur', function () { st.down = {}; });

  // ------------------------------------------------------------------ bus
  function onTab(p) {
    var name = p && p.name;
    if (!st.open || !name) return;
    if (name !== st.tab) {
      st.tab = name;
      st.sig = '';
      hidePeek();
      setTitle();
      observe();
      pass(true);
      // the title keeps the focus with its new text; the live region says that the page changed
      if (document.activeElement === els.title) els.title.blur();
      els.title.focus({preventScroll: true});
      announce('已切换到「' + tabZh(name) + '」页的操作说明。' + els.sum.textContent + '。');
      bus.emit('tour:changed', {open: true, tab: name});
    }
    // the tab's modules draw on the same event (selection, the map's first mount): once more
    // after the next frame and after they settled
    schedule(true);
    later(SLOW_MS);
  }
  function onHelp(p) {
    if (!st.open) return;
    var H = LCMS.help;
    if (p && p.open && !p.docked && H && H.isOpen()) {
      H.close({restoreFocus: false});
      els.title.focus({preventScroll: true});
    }
    schedule();
  }
  bus.on('tab:show', onTab);
  bus.on('help:changed', onHelp);
  bus.on('theme:changed', function () { schedule(); });
  CONTENT_EVENTS.forEach(function (n) { bus.on(n, slow); });
  window.addEventListener('resize', function () {
    if (st.open) schedule();
    if (hint.el) hint.place();
  });

  // ------------------------------------------------------------------ one-time pointer
  var hint = {
    el: null,
    timer: 0,
    /** Show the pointer under the 「操作说明」 button (and remember that it was shown). */
    show: function () {
      var btn = document.getElementById('tour-open');
      if (hint.el || st.open || !btn || !rendered(btn)) return false;
      U.storage.set(HINT_KEY, '1');
      var ok = h('button', {type: 'button', class: 'small tour-hint-ok'}, '知道了');
      ok.addEventListener('click', function () { hint.dismiss(); });
      hint.el = h('div', {class: 'tour-hint', role: 'status'},
        h('p', {class: 'tour-hint-text'}, lineNodes('新：单击这里或按 <kbd>?</kbd> 查看本页各控件和图的操作说明。')), ok);
      document.body.appendChild(hint.el);
      hint.place();
      // it lies over the page's own status chips: it goes after HINT_LIFE or at the first click elsewhere
      hint.timer = setTimeout(hint.dismiss, HINT_LIFE);
      document.addEventListener('pointerdown', hint.away, true);
      return true;
    },
    away: function (ev) {
      if (hint.el && !hint.el.contains(ev.target)) hint.dismiss();
    },
    dismiss: function () {
      clearTimeout(hint.timer);
      hint.timer = 0;
      document.removeEventListener('pointerdown', hint.away, true);
      var had = !!(hint.el && hint.el.contains(document.activeElement));
      if (hint.el && hint.el.parentNode) hint.el.parentNode.removeChild(hint.el);
      hint.el = null;
      // 「知道了」 had the focus: it goes to the button the pointer was about
      var btn = document.getElementById('tour-open');
      if (had && btn && !st.open) btn.focus({preventScroll: true});
    },
    place: function () {
      var btn = document.getElementById('tour-open');
      if (!hint.el) return;
      if (!btn || !rendered(btn) || vw() < BREAKPOINT) { hint.dismiss(); return; }
      var b = btn.getBoundingClientRect();
      var w = hint.el.offsetWidth;
      var left = clamp(b.left + b.width / 2 - 28, 8, vw() - w - 8);
      hint.el.style.left = Math.round(left) + 'px';
      hint.el.style.top = Math.round(b.bottom + 10) + 'px';
      hint.el.style.setProperty('--tour-hint-x', Math.round(clamp(b.left + b.width / 2 - left, 14, w - 14)) + 'px');
    }
  };
  function hintWanted() {
    if (LCMS.mock && !/[?&]tourhint=1(?:&|$)/.test(location.search)) return false;
    if (vw() < BREAKPOINT || U.storage.ok === false) return false;
    return !U.storage.get(HINT_KEY);
  }
  bus.on('ui:ready', function () {
    syncButton();
    setTimeout(function () { if (!st.open && hintWanted()) hint.show(); }, HINT_DELAY);
  });

  build();

  LCMS.tour = {
    BREAKPOINT: BREAKPOINT,
    open: open,
    close: close,
    toggle: toggle,
    isOpen: function () { return st.open; },
    current: function () { return st.open ? st.tab : null; },
    relayout: relayout,
    resolve: resolvePublic,
    report: report,
    hint: {show: function () { return hint.show(); }, dismiss: function () { hint.dismiss(); }}
  };
})();

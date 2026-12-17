/* lcmsdeconv web page: the 结果 page (run notes, the species table with judgements and review
 * marks, the UV / TIC peak tables) and the two side columns of the 审阅 page: the species list
 * (#review-list) and the verdict panel (#review-panel), with the review keyboard. The panel's
 * 「在二维图中查看」 emits 'heatmap:show' {species_id, kind}. A 'species:select' from any source
 * (the table, the list, the 2D map's marks and legend) selects the species here. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;

  var FORMATS = {mass: ',.2f', mass_mono: ',.4f', mass_average: ',.2f', delta_vs_main: '+.3f', rt: '.3f',
                 rt_apex: '.3f', area: ',.0f', area_all_forms: ',.0f', area_merged: ',.0f', percent: '.4f',
                 percent_base: '.4f', percent_merged: '.4f', mass_spread_ppm: '.1f', unconfirmed_charge_share: '.3f'};
  var PEAK_FORMATS = {rt: '.3f', start: '.3f', end: '.3f', area: ',.1f', height: ',.1f', width_half: '.4f',
                      area_pct: '.3f', tailing: '.2f', reading_pct: '.3f'};
  var STATUS_ZH = {listed: '已列出', unconfirmed: '未确认', fitted: '仅拟合'};
  var CHECK_ZH = {reference: '参照态', confirmed: '已确认', 'not confirmed': '未确认', untested: '未检验'};

  var R = LCMS.ui.results = {
    sort: {key: null, desc: false, queue: false},
    autoAdvance: true,
    heatmapKind: 'mz',    // map type of 「在二维图中查看」 ('mz' | 'neutral'), kept while the page is open
    init: init,
    orderedRows: orderedRows,
    reviewIds: reviewIds,
    select: select,
    next: function () { step(1); },
    prev: function () { step(-1); },
    judgementDocLink: docLinkFor
  };

  // -------------------------------------------------------------- helpers
  function primaryKey() { return S.isMerged() ? 'percent_merged' : 'percent_base'; }
  function speciesOfRow(row, prevParent) {
    if (row.species_id !== null && row.species_id !== undefined) return row.species_id;
    return prevParent;
  }
  /** Where the documentation explains a judgement code (its section of the judgements page). */
  function docLinkFor(code) {
    var d = LCMS.ui.docs && LCMS.ui.docs.anchorForCode ? LCMS.ui.docs.anchorForCode(code) : null;
    return d || 'judgements#' + String(code || '').toLowerCase().replace(/_/g, '-');
  }

  function cellText(key, v, row) {
    if (v === null || v === undefined || v === '') return '—';
    if (key === 'adducts' && typeof v === 'object' && !Array.isArray(v)) {
      var items = Object.keys(v).filter(function (k) { return k !== 'base' && v[k] > 0; })
        .sort(function (a, b) { return v[b] - v[a]; });
      if (!items.length) return '—';
      return items.map(function (k) { return k + ' ' + U.fmt(100 * v[k], '.1f') + '%'; }).join('，');
    }
    if (key === 'name' && typeof v === 'string') return v.trim();
    if (Array.isArray(v)) return v.join(', ');
    if (typeof v === 'boolean') return v ? '是' : '否';
    if (typeof v === 'object') return JSON.stringify(v);
    if (typeof v === 'number') return U.fmt(v, FORMATS[key] || (Number.isInteger(v) ? ',.0f' : '.4f'));
    return String(v);
  }
  function isNumKey(key, rows) {
    if (FORMATS[key]) return true;
    var r = (rows || []).find(function (x) { return x[key] !== null && x[key] !== undefined && x[key] !== ''; });
    return !!r && typeof r[key] === 'number';
  }

  var RUNJ_KEY = 'lcmsdeconv.web.run-notices-open';
  function badge(j, short) {
    var t = j.text_zh || j.text_en || j.code;
    var shown = short && t.length > 16 ? t.slice(0, 15) + '…' : t;
    var el = h('span', {class: 'jb l-' + (j.level || 'info'), title: (U.LEVEL_ZH[j.level] || '') + '：' + t + (j.text_en ? '\n原文：' + j.text_en : '') + '\n代码：' + j.code}, shown);
    return el;
  }
  /** The Chinese name of a judgement code: its heading in the documentation, else the start of
   *  a note with that code in the result, else the code itself. */
  function codeTitle(code) {
    var t = LCMS.ui.docs && LCMS.ui.docs.titleForCode ? LCMS.ui.docs.titleForCode(code) : null;
    if (t) return t;
    var b = S.bundle, found = null;
    if (b) {
      Object.keys(b.species || {}).some(function (k) {
        found = (b.species[k].judgements || []).find(function (j) { return j.code === code && j.text_zh; }) || null;
        return !!found;
      });
      if (!found) found = (b.run_judgements || []).find(function (j) { return j.code === code && j.text_zh; }) || null;
    }
    if (found) return String(found.text_zh).split(/[：:（(]/)[0] || found.text_zh;
    return code;
  }
  R.codeTitle = codeTitle;
  /** The judgements of a row's cell, at the row's own levels (filters.rowLevels): the species'
   *  notes on the basis processed; on the other basis and on an adduct-form row one per code the
   *  row carries, with its species' text of that code where it has one. */
  function rowJudgements(row, sp) {
    var F = LCMS.ui.filters;
    if (!row.form_row && sp && (F.ownBasis() || !row.judgement_levels)) return sp.judgements || [];
    var lv = F.rowLevels(row);
    var src = sp || (row.species_id !== null && row.species_id !== undefined ? S.species(row.species_id) : null);
    var own = (src && src.judgements) || [];
    return Object.keys(lv).map(function (code) {
      var j = own.find(function (x) { return x.code === code; });
      return j ? Object.assign({}, j, {level: lv[code]}) : {code: code, level: lv[code] || 'info', text_zh: codeTitle(code)};
    });
  }
  R.rowJudgements = rowJudgements;

  // -------------------------------------------------------------- review entries and species
  /** One line describing a review entry no species matches (review.unmatched[i]). */
  function unmatchedText(u) {
    var a = u.species || {};
    var d = u.decision || {};
    var parts = ['原 #' + u.former_id];
    if (a.mass !== null && a.mass !== undefined) parts.push(U.fmt(a.mass, ',.2f') + ' Da');
    if (a.rt_apex !== null && a.rt_apex !== undefined) parts.push('RT ' + U.fmt(a.rt_apex, '.2f'));
    var nm = String(a.name || '').trim();
    if (nm && !/^[\d.,\s]+$/.test(nm)) parts.push(nm);
    var what = [];
    if (d.verdict) what.push('结论「' + U.VERDICT_ZH[d.verdict] + '」');
    if (Object.keys(d.charges || {}).length) what.push(Object.keys(d.charges).length + ' 个电荷态结论');
    var nn = Object.keys(d.charge_notes || {}).length + Object.keys(d.judgement_notes || {}).length;
    if (nn) what.push(nn + ' 条标记备注');
    if (d.comment) what.push('备注「' + (d.comment.length > 24 ? d.comment.slice(0, 24) + '…' : d.comment) + '」');
    if (d.include_in_total === true || d.include_in_total === false) what.push(d.include_in_total ? '计入总量' : '不计入总量');
    if ((u.notes || []).length) what.push(u.notes.length + ' 条标注');
    return parts.join(' · ') + '：' + (what.join('、') || '—');
  }
  /** Give review.unmatched[i] to species sid, after asking (it replaces the species' own decision). */
  function assignUnmatched(i, sid) {
    var u = (S.review.unmatched || [])[i];
    var sp = S.species(sid);
    if (!u || !sp) return;
    var cur = S.decision(sid);
    var msg = '把「' + unmatchedText(u) + '」对应到 #' + sid + '（' + U.fmt(sp.mass, ',.2f') + ' Da，RT ' + U.fmt(sp.rt_apex, '.2f') + '）？' +
      (cur && U.hasDecision(cur) && u.decision ? '该物种已有的结论会被替换。' : '');
    LCMS.ui.shell.ask('对应到物种', msg, '对应', '取消').then(function (yes) {
      if (yes) S.assignUnmatched(i, sid);
    });
  }
  function dropUnmatched(i) {
    var u = (S.review.unmatched || [])[i];
    if (!u) return;
    LCMS.ui.shell.ask('删除审阅记录', '删除「' + unmatchedText(u) + '」？删除后不能恢复（已保存的审阅文件不受影响）。', '删除', '取消').then(function (yes) {
      if (yes) S.dropUnmatched(i);
    });
  }
  /** The notices on how the review's entries were matched to this result's species: the
   *  entries no species matches (each with 「对应到 #id」 for the species selected, or for
   *  forId, and 「删除」), entries matched by id only, and entries whose species id changed
   *  since they were made. Null where there is nothing to say. */
  function reviewMatchNotice(opts) {
    opts = opts || {};
    if (!S.bundle) return null;
    var un = S.review.unmatched || [];
    var rm = S.rematch;
    var box = h('div', {class: 'review-match', id: opts.id || null});
    var target = opts.forId !== undefined && opts.forId !== null ? opts.forId : S.selected;
    if (!S.species(target)) target = null;
    if (un.length) {
      var list = h('ul', {class: 'um-list'});
      un.forEach(function (u, i) {
        var go = null;
        if (target !== null) {
          go = h('button', {type: 'button', class: 'small', dataset: {um: String(i)}}, '对应到 #' + target);
          go.addEventListener('click', function () { assignUnmatched(i, target); });
        }
        var del = h('button', {type: 'button', class: 'small link'}, '删除');
        del.addEventListener('click', function () { dropUnmatched(i); });
        list.appendChild(h('li', null, h('span', null, unmatchedText(u)), ' ',
          u.reason_zh ? h('span', {class: 'small'}, '（' + u.reason_zh + '）') : null, ' ', go, del));
      });
      box.appendChild(h('div', {class: 'notice warn', id: (opts.id || 'review-match') + '-unmatched'},
        h('strong', null, un.length + ' 项审阅结论或标注未能对应到本次结果中的物种'),
        '：结果中没有质量和保留时间与审阅时相符的物种。它们保留在审阅文件中，不计入任何物种，导出的报告会单独列出。' +
          (target !== null ? '可把它们对应到当前选中的物种 #' + target + '，或删除。' : '在「审阅」页选中正确的物种后，可把它们对应过去。'),
        list));
    }
    if (rm && rm.byId) {
      box.appendChild(h('div', {class: 'notice warn small'}, rm.byId + ' 项结论或标注没有记录审阅时物种的质量和保留时间（较早的审阅文件），已按物种编号对应，请核对。'));
    }
    if (rm && rm.moved && rm.moved.length && !opts.compact) {
      var shown = rm.moved.slice(0, 8).map(function (m) {
        return '#' + m.from + ' → #' + m.to + (m.mass !== null && m.mass !== undefined ? '（' + U.fmt(m.mass, ',.2f') + ' Da）' : '');
      }).join('，');
      box.appendChild(h('div', {class: 'notice info small'},
        rm.moved.length + ' 项审阅结论或标注所属物种的编号与审阅时不同，已按质量和保留时间对应到当前编号：' + shown +
        (rm.moved.length > 8 ? ' 等' : '') + '。物种编号按检出顺序给出，重新处理后可能改变。'));
    }
    return box.childNodes.length ? box : null;
  }
  R.reviewMatchNotice = reviewMatchNotice;
  R.unmatchedText = unmatchedText;
  function vmark(verdict) {
    return h('span', {class: 'vmark' + (verdict ? ' v-' + verdict : ''), title: verdict ? U.VERDICT_ZH[verdict] : '未审阅',
                      'aria-label': verdict ? U.VERDICT_ZH[verdict] : '未审阅'}, verdict ? U.VERDICT_ICON[verdict] : '');
  }
  function matchFor(id) {
    var m = S.match;
    if (!m || !m.matches) return null;
    return m.matches.find(function (x) { return String(x.species_id) === String(id); }) || null;
  }
  function tmark(id) {
    var x = matchFor(id);
    if (!x) return null;
    return h('span', {class: 'tmark', title: '与样品信息相符：' + (x.label_zh || '') + '，Δ ' + U.fmt(x.delta_da, '+.3f') + ' Da（' + U.fmt(x.delta_ppm, '+.1f') + ' ppm）'},
             S.match.best !== null && String(S.match.best) === String(id) ? '样品' : '相关');
  }

  // -------------------------------------------------------------- ordering
  /** The rows after the filters, in the table's order (form rows stay under their parent). */
  function orderedRows() {
    var res = LCMS.ui.filters.apply();
    var rows = res.rows;
    var sort = R.sort;
    if (!sort.key && !sort.queue) return rows;
    var groups = [];
    rows.forEach(function (r) {
      if (r.form_row && groups.length) groups[groups.length - 1].push(r);
      else groups.push([r]);
    });
    var pk = primaryKey();
    var keyf;
    if (sort.queue) {
      keyf = function (r) {
        var l = LCMS.ui.filters.levelOf(r);
        var p = r[pk] === null || r[pk] === undefined ? -1 : r[pk];
        return [(l === 'warn' || l === 'problem') ? 0 : 1, -p];
      };
    } else {
      var k = sort.key;
      keyf = function (r) {
        if (k === '_verdict') { var d = S.decision(r.species_id); return [d && d.verdict ? U.VERDICTS.indexOf(d.verdict) : 9]; }
        if (k === '_judge') return [-(U.LEVEL_RANK[LCMS.ui.filters.levelOf(r)] || 0)];
        if (k === '_target') return [matchFor(r.species_id) ? 0 : 1];
        var v = k === '_id' ? r.species_id : r[k];
        if (v && typeof v === 'object') v = JSON.stringify(v);
        return [v === null || v === undefined || v === '' ? null : v];
      };
    }
    var idx = groups.map(function (g, i) { return {g: g, i: i, k: keyf(g[0])}; });
    idx.sort(function (a, b) {
      for (var j = 0; j < a.k.length; j++) {
        var x = a.k[j], y = b.k[j];
        if (x === y) continue;
        if (x === null) return 1;
        if (y === null) return -1;
        var c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'zh');
        if (c) return sort.desc && !sort.queue ? -c : c;
      }
      return a.i - b.i;
    });
    var out = [];
    idx.forEach(function (x) { out.push.apply(out, x.g); });
    return out;
  }
  /** Species ids of the review list: the ordered rows without the form rows. */
  function reviewIds() {
    var ids = [];
    orderedRows().forEach(function (r) {
      if (!r.form_row && r.species_id !== null && r.species_id !== undefined) ids.push(r.species_id);
    });
    return ids;
  }

  // -------------------------------------------------------------- results page
  function drawSummary() {
    var box = document.getElementById('results-summary');
    var b = S.bundle;
    U.clear(box);
    if (!b) return;
    var run = b.run || S.runInfo || {};
    var sw = b.software || {};
    var cols = columnPicker();
    box.appendChild(h('div', {class: 'summary-head'},
      h('span', {class: 'title'}, run.name || run.file || '运行'),
      h('span', null, '方法 ', h('strong', null, (b.method && b.method.name) || '—')),
      h('span', {id: 'results-count', title: '表中列出的物种数；「未单独列出」的是单独标出的加合物形式或低于列表下限的物种'}, S.speciesText(b)),
      basisControl(b),
      sw.version || sw.lcmsdeconv ? h('span', {class: 'muted'}, 'lcmsdeconv ' + (sw.version || sw.lcmsdeconv)) : null,
      b._elapsed_ms ? h('span', {class: 'muted'}, '处理用时 ' + U.fmtTime(b._elapsed_ms)) : null,
      LCMS.ui.compare ? h('span', {class: 'q-keep'}, (function () {
        var add = h('button', {type: 'button', class: 'small', id: 'results-add-compare',
                               title: '把这一结果保存到「结果对比」页，与其他设置处理的结果对比'}, '加入结果对比');
        add.addEventListener('click', function () { LCMS.ui.compare.addCurrent(); });
        return add;
      })(), helpBtn('cmp-add', '加入结果对比')) : null,
      // the column menu and its "?" together at the right end of the row
      h('span', {class: 'colpick-wrap'}, cols, helpBtn('col-picker', '列', {target: cols}))));
    box.appendChild(h('div', {id: 'results-review-match-wrap'}));
    drawMatch();
    var rj = b.run_judgements || [];
    if (rj.length) {
      // what needs attention stays open; the plain notices fold into one line (remembered)
      var item = function (j) {
        return h('li', {class: 'l-' + (j.level || 'info')},
          h('span', {class: 'jb l-' + (j.level || 'info')}, U.LEVEL_ZH[j.level] || j.level), ' ', j.text_zh || j.text_en,
          ' ', h('a', {href: '#doc:' + docLinkFor(j.code), dataset: {doc: docLinkFor(j.code)}, class: 'small'}, '说明'),
          ' ', markNote(S.runNote(j.code), function (t) { S.setRunNote(j.code, t); }, '判别意见 ' + j.code, j.code),
          j.text_en && j.text_en !== j.text_zh ? h('div', {class: 'en'}, j.text_en) : null);
      };
      var serious = rj.filter(function (j) { return j.level === 'warn' || j.level === 'problem'; });
      var plain = rj.filter(function (j) { return j.level !== 'warn' && j.level !== 'problem'; });
      var wrap = h('div', {id: 'run-judgements', class: 'help-target'},
        headRow(h('h4', {class: 'runj-head'}, '运行判别意见'), helpBtn('mark-notes', '给判别意见写备注', {small: true})));
      if (serious.length) wrap.appendChild(h('ul', {class: 'runj judgements'}, serious.map(item)));
      if (plain.length) {
        var det = h('details', {class: 'runj-info'},
          h('summary', null, '软件提示 ' + plain.length + ' 条',
            h('span', {class: 'muted small'}, '　' + plain.map(function (j) { return (j.text_zh || j.text_en || '').split(/[：:]/)[0]; }).join(' · '))),
          h('ul', {class: 'runj judgements'}, plain.map(item)));
        det.open = U.storage.get(RUNJ_KEY) === '1';
        det.addEventListener('toggle', function () { U.storage.set(RUNJ_KEY, det.open ? '1' : '0'); });
        wrap.appendChild(det);
      }
      box.appendChild(wrap);
    }
    var cov = coveragePanel(b);
    if (cov) box.appendChild(cov);
    var poly = polymerPanel(b);
    if (poly) box.appendChild(poly);
    var wz = b.warnings_zh || [], we = b.warnings || [];
    var nw = Math.max(wz.length, we.length);
    if (nw) {
      var list = h('ul', {class: 'runj'});
      for (var i = 0; i < nw; i++) {
        list.appendChild(h('li', null, wz[i] || we[i], we[i] && wz[i] && we[i] !== wz[i] ? h('div', {class: 'en'}, '原文：' + we[i]) : null));
      }
      box.appendChild(h('details', {class: 'warnings'}, h('summary', null, '运行警告 ' + nw + ' 条（点击展开）'), list));
    }
  }

  // -------------------------------------------------------------- 谱图解释率
  var COV_KEY = 'lcmsdeconv.web.coverage-open';
  var KIND_ZH = {unreported: ['无对应物种', 'chip chip-warn', '读出了质量，与本区域已报告的物种都不同：可能是漏检的物种，请在谱图上核对'],
                 unread: ['未读出电荷', 'chip', '孤立的峰，读不出电荷：单电荷背景离子、碎片或噪声'],
                 on_fit: ['在已拟合包络上', 'chip', '该处一半以上的信号已被拟合解释：是已拟合包络留下的残差，电荷读数不可靠'],
                 reported: ['已报告物种', 'chip chip-info', '质量与已报告的物种相同：是该物种拟合留下的部分；很强时说明它的包络拟合得不好，含量可能偏低']};
  var FROM_ZH = {isotopes: '同位素间距', series: '电荷态系列'};
  var KIND_ORDER = ['unreported', 'reported', 'unread', 'on_fit'];

  /** 谱图解释率: how much of each region's spectrum the reported species explain, and the
   *  strongest signals left (bundle.spectrum_coverage, features.coverage); folded into one line,
   *  open where a signal has no reported species (remembered). Display only. */
  function coveragePanel(b) {
    var c = b.spectrum_coverage;
    if (!c || c.explained_pct === null || c.explained_pct === undefined) return null;
    var regs = c.regions || [];
    var nUn = c.n_unreported || 0;
    var pct = function (v) { return v === null || v === undefined ? '—' : U.fmt(v, '.1f') + ' %'; };
    var low = c.explained_pct < 50;
    var sum = h('summary', null, '谱图解释率 ',
      h('strong', {class: low ? 'm-warn' : ''}, pct(c.explained_pct)),
      h('span', {class: 'muted small'}, '　' + (c.n_regions || regs.length) + ' 个区域（按信号加权）· 未解释信号 ' + (c.n_signals || 0) + ' 条' +
        (c.dropped_pct ? ' · 拟合后剔除的读数约 ' + pct(c.dropped_pct) : '')),
      nUn ? h('span', {class: 'chip chip-warn', title: '读出了质量、与所在区域已报告的物种都不同的未解释信号'}, '无对应物种 ' + nUn + ' 条') : null);
    var regRows = regs.map(function (r) {
      return h('tr', null,
        h('td', {class: 'num'}, U.fmt(r.start, '.2f') + '–' + U.fmt(r.end, '.2f')),
        h('td', null, r.polarity > 0 ? '正' : r.polarity < 0 ? '负' : '—'),
        h('td', {class: 'num'}, pct(r.explained_pct)),
        h('td', {class: 'num'}, pct(r.dropped_pct)),
        h('td', {class: 'num'}, String((r.signals || []).length)));
    });
    var regTable = h('table', {class: 'grid cov-regions', id: 'coverage-regions'},
      h('thead', null, h('tr', null, h('th', {class: 'num'}, '区域 (min)'), h('th', null, '极性'),
        h('th', {class: 'num', title: '高于 10 倍噪声的信号中，已报告物种的包络解释的比例'}, '解释率'),
        h('th', {class: 'num', title: '解释的信号中，由拟合后剔除的读数（谐波、多聚体等）解释的比例'}, '剔除读数'),
        h('th', {class: 'num'}, '未解释信号'))),
      h('tbody', null, regRows));
    // the informative kinds first (a mass no species has, then a reported species' remainder),
    // each by its share; the region stays in the first column
    var pairs = [];
    regs.forEach(function (r) { (r.signals || []).forEach(function (sg) { pairs.push([r, sg]); }); });
    pairs.sort(function (x, y) {
      var kx = KIND_ORDER.indexOf(x[1].kind), ky = KIND_ORDER.indexOf(y[1].kind);
      if (kx < 0) kx = KIND_ORDER.length;
      if (ky < 0) ky = KIND_ORDER.length;
      return kx - ky || (y[1].pct || 0) - (x[1].pct || 0);
    });
    var sigRows = [];
    pairs.forEach(function (pr) {
      var r = pr[0], sg = pr[1];
      var k = KIND_ZH[sg.kind] || [sg.kind || '—', 'chip', ''];
      var near = sg.nearest;
      var nearCell = near ? h('span', null, (function () {
        var a = h('button', {type: 'button', class: 'link', title: '选中该物种', dataset: {sid: String(near.id)}}, '#' + near.id);
        a.addEventListener('click', function (ev) { ev.preventDefault(); select(near.id); });
        return a;
      })(), ' Δ ' + U.fmt(near.delta, '+,.2f') + ' Da') : '—';
      var zs = (sg.charges && sg.charges.length) ? sg.charges.join(',') : (sg.z !== null && sg.z !== undefined ? String(sg.z) : '—');
      sigRows.push(h('tr', {class: 'cov-' + (sg.kind || 'x')},
        h('td', {class: 'num'}, U.fmt(r.rt, '.2f')),
        h('td', {class: 'num'}, U.fmt(sg.mz, '.4f')),
        h('td', {class: 'num'}, U.fmt(sg.pct, '.2f')),
        h('td', null, zs),
        h('td', {class: 'num'}, sg.mass === null || sg.mass === undefined ? '—' : U.fmt(sg.mass, ',.2f')),
        h('td', null, FROM_ZH[sg.mass_from] || '—'),
        h('td', {class: 'num'}, sg.fitted_share === null || sg.fitted_share === undefined ? '—' : U.fmt(100 * sg.fitted_share, '.0f') + ' %'),
        h('td', null, nearCell),
        h('td', null, h('span', {class: k[1], title: k[2]}, k[0]))));
    });
    var sigTable = sigRows.length ? h('table', {class: 'grid cov-signals', id: 'coverage-signals'},
      h('thead', null, h('tr', null, h('th', {class: 'num'}, '区域 RT'), h('th', {class: 'num'}, 'm/z'),
        h('th', {class: 'num', title: '占所在区域信号的比例'}, '占比 %'), h('th', null, '电荷'),
        h('th', {class: 'num', title: '由电荷读出的中性质量：同位素读法为最轻一齿（包络完整时即单同位素质量），电荷态系列读法为峰顶质量'}, '质量 (Da)'),
        h('th', null, '读法'),
        h('th', {class: 'num', title: '该信号所在位置上，拟合已解释的比例'}, '该处已解释'),
        h('th', null, '最接近的已报告物种'), h('th', null, '类别'))),
      h('tbody', null, sigRows)) : h('div', {class: 'muted small'}, '没有超过列出下限的未解释信号。');
    var det = h('details', {class: 'coverage', id: 'results-coverage'}, sum,
      h('div', {class: 'cov-body'},
        headRow(h('div', {class: 'muted small'}, '只读取拟合留下的残差，不改变任何物种或含量。'), helpBtn('coverage', '谱图解释率')),
        regTable, sigTable));
    det.open = U.storage.get(COV_KEY) === '1';
    det.addEventListener('toggle', function () { U.storage.set(COV_KEY, det.open ? '1' : '0'); });
    return det;
  }

  // -------------------------------------------------------------- 聚合物系列
  var POLY_KEY = 'lcmsdeconv.web.polymer-open';

  /** 聚合物系列: the oligomer series found among the species (bundle.polymer,
   *  features.polymer): one row each with its unit, end group, chain lengths, Mn, Mw,
   *  dispersity and share of the signal; a member's id selects it. Display only. */
  function polymerPanel(b) {
    var p = b.polymer;
    if (!p || !p.series || !p.series.length) return null;
    var f = function (v, spec) { return v === null || v === undefined ? '—' : U.fmt(v, spec); };
    var head = p.scan ? '未指定聚合物，扫描常见单元' : (p.polymer_zh || '聚合物');
    var main = p.series.filter(function (s) { return s.form_of === null || s.form_of === undefined; });
    var sum = h('summary', null, '聚合物系列 ',
      h('strong', {class: p.scan ? 'm-warn' : ''}, String(main.length)),
      h('span', {class: 'muted small'}, '　' + head + (main[0] && main[0].mn ? ' · 最强系列 Mn ' + f(main[0].mn, ',.1f') + '，分散度 ' + f(main[0].dispersity, '.3f') : '')));
    var rows = p.series.map(function (s) {
      var eg = s.end_group || {};
      var n = s.n_min !== undefined && s.n_min !== null ? s.n_min + '–' + s.n_max : (s.n_lengths || 0) + ' 个';
      var note = [];
      if (s.ion_form_zh) note.push(s.ion_form_zh + (s.form_of !== null && s.form_of !== undefined ? '（系列 ' + s.form_of + ' 的离子形式）' : ''));
      if (s.mean_composition) note.push('平均组成 ' + s.mean_composition.map(function (c) { return U.fmt(c, '.1f'); }).join(' : '));
      if (!s.end_group) note.push('端基未知：余数 ' + f(s.end_mass_mod_unit, '.3f') + ' Da');
      if (s.with_forms) note.push('含离子形式 Mn ' + f(s.with_forms.mn, ',.1f'));
      var first = (s.members && s.members[0] && s.members[0].species) ? s.members[0].species[0] : null;
      var idCell = first === null ? String(s.id) : (function () {
        var a = h('button', {type: 'button', class: 'link', title: '选中该系列最轻的成员', dataset: {sid: String(first)}}, String(s.id));
        a.addEventListener('click', function (ev) { ev.preventDefault(); select(first); });
        return a;
      })();
      return h('tr', null,
        h('td', {class: 'num'}, idCell),
        h('td', null, s.unit || '—'),
        h('td', null, eg.name_zh || '—'),
        h('td', {class: 'num'}, n),
        h('td', {class: 'num'}, f(s.mn, ',.1f')),
        h('td', {class: 'num'}, f(s.mw, ',.1f')),
        h('td', {class: 'num'}, f(s.dispersity, '.3f')),
        h('td', {class: 'num'}, f(s.share_pct, '.1f')),
        h('td', null, note.join('；') || '—'));
    });
    var table = h('table', {class: 'grid poly-series', id: 'polymer-series'},
      h('thead', null, h('tr', null, h('th', {class: 'num'}, '系列'), h('th', null, '单元'), h('th', null, '端基'),
        h('th', {class: 'num'}, '聚合度'), h('th', {class: 'num', title: '数均分子量，按质谱信号加权'}, 'Mn'),
        h('th', {class: 'num', title: '重均分子量，按质谱信号加权'}, 'Mw'), h('th', {class: 'num'}, '分散度'),
        h('th', {class: 'num', title: '占全部物种信号的比例'}, '占信号 %'), h('th', null, '备注'))),
      h('tbody', null, rows));
    var det = h('details', {class: 'polymer', id: 'results-polymer'}, sum,
      h('div', {class: 'poly-body'},
        h('div', {class: 'muted small'}, '只读取物种，不改变任何物种或含量。Mn、Mw 按质谱信号加权，适合批间比较，不等于 SEC 或光散射的结果。' + (p.note_zh ? p.note_zh : '')),
        table));
    det.open = U.storage.get(POLY_KEY) === '1';
    det.addEventListener('toggle', function () { U.storage.set(POLY_KEY, det.open ? '1' : '0'); });
    return det;
  }

  /** The review-match notices on the 结果 page (reviewMatchNotice), redrawn on review changes. */
  function drawMatch() {
    var wrap = document.getElementById('results-review-match-wrap');
    if (!wrap) return;
    U.clear(wrap);
    var n = reviewMatchNotice({id: 'results-review-match'});
    if (n) wrap.appendChild(n);
  }

  // the "?" of an option: nothing on pages without the help panel (test harness pages)
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    var o = opts || {};
    return H.trigger(id, {label: label, target: o.target || null, small: !!o.small});
  }
  // a heading and its "?" beside it (not inside: the heading's name stays its own)
  function headRow(head, q) {
    return q ? h('div', {class: 'head-row'}, head, q) : head;
  }

  /** 含量基准: the switch between the base-form and the all-forms (merged) table, where the
   *  bundle holds both; display only, nothing is processed again. */
  function basisControl(b) {
    var merged = S.isMerged();
    if (!b.rows_by_basis || !b.rows_by_basis.base || !b.rows_by_basis.merged) {
      return h('span', null, '含量基准：', merged ? '全部形式（加合物形式已合并）' : '基本形式');
    }
    var seg = h('div', {class: 'seg', role: 'group', 'aria-label': '含量基准', id: 'basis-switch'});
    [['base', '基本形式'], ['merged', '全部形式（合并）']].forEach(function (x) {
      var on = (x[0] === 'merged') === merged;
      var btn = h('button', {type: 'button', class: on ? 'on' : '', dataset: {basis: x[0]},
                             title: x[0] === 'merged' ? '加合物形式并入其物种后的含量（只改变显示，不重新处理）' : '各物种基本形式的含量'}, x[1]);
      btn.addEventListener('click', function () { S.setBasis(x[0]); });
      seg.appendChild(btn);
    });
    return h('span', {class: 'row'}, '含量基准', seg, (b.merged ? 'merged' : 'base') !== (merged ? 'merged' : 'base') ? h('span', {class: 'chip chip-info'}, '与处理时不同，仅显示') : null,
      helpBtn('basis-switch', '含量基准'));
  }

  // Columns: what an analyst reads first (mass, RT, amount, the judgements) comes first; the
  // area columns start hidden (column picker 「列」, kept per browser) so that the table fits a
  // 1366 px screen.
  var COLS_KEY = 'lcmsdeconv.web.columns-hidden';
  var LEAD = ['name', 'mass', 'mass_mono', 'delta_vs_main', 'rt', 'rt_apex'];
  var DEFAULT_HIDDEN = ['area', 'area_all_forms', 'area_merged'];
  var hiddenCols = (function () {
    try {
      var v = JSON.parse(U.storage.get(COLS_KEY) || 'null');
      if (Array.isArray(v)) return v.filter(function (x) { return typeof x === 'string'; });
    } catch (err) { /* default */ }
    return DEFAULT_HIDDEN.slice();
  })();
  function setHidden(key, hide) {
    var i = hiddenCols.indexOf(key);
    if (hide && i < 0) hiddenCols.push(key);
    if (!hide && i >= 0) hiddenCols.splice(i, 1);
    U.storage.set(COLS_KEY, JSON.stringify(hiddenCols));
  }
  /** Every column the table can show, in display order (hidden ones included). */
  function allColumns() {
    var rowsNow = S.rows();
    var pk = primaryKey();
    var src = S.columns().map(function (c) { return {key: c.key, zh: c.zh || c.en, en: c.en, num: isNumKey(c.key, rowsNow)}; });
    var byKey = {};
    src.forEach(function (c) { byKey[c.key] = c; });
    var cols = [{key: '_verdict', zh: '审阅', en: 'Review', fixed: true}, {key: '_id', zh: '编号', en: 'ID', num: true, fixed: true}];
    var used = {};
    LEAD.concat([pk]).forEach(function (k) { if (byKey[k] && !used[k]) { cols.push(byKey[k]); used[k] = true; } });
    cols.push({key: '_judge', zh: '判别意见', en: 'Judgements', fixed: true});
    if (S.match) cols.push({key: '_target', zh: '样品', en: 'Target'});
    src.forEach(function (c) { if (!used[c.key]) cols.push(c); });
    cols.push({key: '_include', zh: '计入总量', en: 'Counted'});
    cols.push({key: '_comment', zh: '审阅备注', en: 'Comment'});
    return cols;
  }
  function tableColumns() {
    return allColumns().filter(function (c) { return c.fixed || hiddenCols.indexOf(c.key) < 0; });
  }
  function columnPicker() {
    var cols = allColumns().filter(function (c) { return !c.fixed; });
    var nHidden = cols.filter(function (c) { return hiddenCols.indexOf(c.key) >= 0; }).length;
    var det = h('details', {class: 'colpick', id: 'col-picker'},
      h('summary', {title: '选择表中显示的列'}, '列' + (nHidden ? '（隐藏 ' + nHidden + '）' : '')));
    var list = h('div', {class: 'colpick-list'});
    cols.forEach(function (c) {
      var cb = h('input', {type: 'checkbox', dataset: {col: c.key}});
      cb.checked = hiddenCols.indexOf(c.key) < 0;
      cb.addEventListener('change', function () {
        setHidden(c.key, !cb.checked);
        var n = cols.filter(function (x) { return hiddenCols.indexOf(x.key) >= 0; }).length;
        det.querySelector('summary').textContent = '列' + (n ? '（隐藏 ' + n + '）' : '');
        drawTable();
      });
      list.appendChild(h('label', {title: c.en || ''}, cb, ' ', c.zh));
    });
    var reset = h('button', {type: 'button', class: 'small link'}, '恢复默认');
    reset.addEventListener('click', function () {
      hiddenCols = DEFAULT_HIDDEN.slice();
      U.storage.remove(COLS_KEY);
      drawSummary();
      drawTable();
    });
    list.appendChild(reset);
    det.appendChild(list);
    return det;
  }

  function drawTable() {
    var wrap = document.getElementById('results-table-wrap');
    var b = S.bundle;
    if (!wrap) return;
    if (!b) { U.clear(wrap); return; }
    var scrollTop = wrap.scrollTop;
    var focusedId = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.rowkey;
    var cols = tableColumns();
    var thead = h('thead', null, h('tr', null, cols.map(function (c) {
      var sortable = ['_comment', '_include'].indexOf(c.key) < 0;
      var th = h('th', {class: (c.num ? 'num ' : '') + (R.sort.key === c.key ? 'sorted' + (R.sort.desc ? ' desc' : '') : ''),
                        title: (c.en || '') + (sortable ? '\n点击排序' : ''), dataset: {key: c.key}, scope: 'col'}, c.zh);
      if (sortable) {
        th.addEventListener('click', function () {
          if (R.sort.key !== c.key) R.sort = {key: c.key, desc: false, queue: false};
          else if (!R.sort.desc) R.sort.desc = true;
          else R.sort = {key: null, desc: false, queue: false};
          bus.emit('results:sorted', {sort: R.sort});
        });
      }
      return th;
    })));
    var rows = orderedRows();
    var tbody = h('tbody');
    var parent = null;
    rows.forEach(function (row, i) {
      if (!row.form_row) parent = row.species_id;
      var sid = speciesOfRow(row, parent);
      var d = !row.form_row && row.species_id !== null && row.species_id !== undefined ? S.decision(row.species_id) : null;
      var sp = !row.form_row ? S.species(row.species_id) : null;
      var tr = h('tr', {class: (row.form_row ? 'form-row ' : '') + (d && d.verdict === 'rejected' ? 'rejected ' : '') +
                        (!row.form_row && String(S.selected) === String(row.species_id) ? 'sel' : ''),
                        tabindex: '-1', dataset: {sid: sid === null || sid === undefined ? '' : String(sid), rowkey: 'r' + i}});
      cols.forEach(function (c) {
        var td;
        if (c.key === '_verdict') td = h('td', {class: 'c-verdict'}, row.form_row ? null : vmark(d && d.verdict));
        else if (c.key === '_id') td = h('td', {class: 'num'}, row.form_row ? (row.species_id !== null && row.species_id !== undefined ? '(' + row.species_id + ')' : '') : String(row.species_id === null || row.species_id === undefined ? '' : row.species_id));
        else if (c.key === '_judge') {
          td = h('td', {class: 'c-judge'});
          var js = rowJudgements(row, sp);
          // one line per row: the most serious judgement, then "+N" (all of them in its tooltip)
          var sorted = js.slice().sort(function (a, b2) { return (U.LEVEL_RANK[b2.level] || 0) - (U.LEVEL_RANK[a.level] || 0); });
          if (sorted.length) td.appendChild(badge(sorted[0], true));
          if (sorted.length > 1) {
            td.appendChild(h('span', {class: 'jmore', title: sorted.map(function (j) {
              var t = j.text_zh || j.text_en || j.code;
              return (U.LEVEL_ZH[j.level] || j.level || '') + '：' + t + (j.text_en && j.text_en !== t ? '\n    ' + j.text_en : '');
            }).join('\n')}, '+' + (sorted.length - 1)));
          }
        } else if (c.key === '_target') td = h('td', null, row.form_row ? null : tmark(row.species_id));
        else if (c.key === '_include') {
          var expl = d && d.include_in_total !== null && d.include_in_total !== undefined;
          td = h('td', {class: expl ? '' : 'faint', title: expl ? '审阅设定' : '默认（否决的不计入）'},
                 row.form_row ? null : (S.effectiveInclude(row.species_id) ? '计入' : '不计入'));
        } else if (c.key === '_comment') td = h('td', {class: 'c-annotation', title: d && d.comment && d.comment.length > 24 ? d.comment : null}, d && d.comment ? d.comment : '');
        else {
          var v = row[c.key];
          td = h('td', {class: (c.num ? 'num ' : '') + 'c-' + c.key}, cellText(c.key, v, row));
          if (c.key === 'mass_mono' && (v === null || v === undefined) && row.mass_mono_reason) td.title = row.mass_mono_reason;
          if ((c.key === 'adducts' || c.key === 'annotation' || c.key === 'name') && td.textContent.length > 24) td.title = td.textContent;
          if (c.key === 'name' && !row.form_row) {
            var tm = !S.match ? null : tmark(row.species_id);
            if (tm) { td.appendChild(document.createTextNode(' ')); td.appendChild(tm); }
          }
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    var table = h('table', {class: 'grid', id: 'species-table', 'aria-label': '物种表'}, thead, tbody);
    if (!rows.length) {
      tbody.appendChild(h('tr', null, h('td', {colspan: cols.length, class: 'muted', style: {textAlign: 'center', padding: '20px'}},
        '没有符合筛选条件的物种。')));
    }
    U.clear(wrap).appendChild(table);
    wrap.scrollTop = scrollTop;
    var first = tbody.querySelector('tr.sel') || tbody.querySelector('tr[data-sid]');
    if (first) first.tabIndex = 0;
    if (focusedId) { var f = tbody.querySelector('tr[data-rowkey="' + focusedId + '"]'); if (f) { f.tabIndex = 0; f.focus(); } }

    tbody.addEventListener('click', function (e) {
      var tr = e.target.closest('tr[data-sid]');
      if (!tr || !tr.dataset.sid || e.target.closest('a')) return;
      openReview(tr.dataset.sid);
    });
    tbody.addEventListener('keydown', function (e) {
      var tr = e.target.closest('tr');
      if (!tr) return;
      if (e.key === 'Enter') { if (tr.dataset.sid) openReview(tr.dataset.sid); e.preventDefault(); return; }
      var nx = e.key === 'ArrowDown' ? tr.nextElementSibling : e.key === 'ArrowUp' ? tr.previousElementSibling : null;
      if (e.key === 'Home') nx = tbody.firstElementChild;
      if (e.key === 'End') nx = tbody.lastElementChild;
      if (nx) { tr.tabIndex = -1; nx.tabIndex = 0; nx.focus(); e.preventDefault(); }
    });
  }

  function openReview(sid) {
    var id = Number(sid);
    select(isFinite(id) && String(id) === String(sid) ? id : sid);
    LCMS.ui.shell.show('review');
  }

  function drawPeakTables() {
    var box = document.getElementById('peak-tables');
    var b = S.bundle;
    U.clear(box);
    if (!b || !b.peak_tables || !b.peak_tables.length) return;
    box.className = 'peak-tables';
    box.appendChild(h('h3', null, '色谱峰表'));
    b.peak_tables.forEach(function (t, i) {
      var cols = t.columns || [];
      var table = h('table', {class: 'grid static'},
        h('thead', null, h('tr', null, cols.map(function (c) {
          return h('th', {class: PEAK_FORMATS[c.key] || c.key === 'id' ? 'num' : '', title: c.en || ''}, c.zh || c.en);
        }))),
        h('tbody', null, (t.rows || []).map(function (r) {
          return h('tr', null, cols.map(function (c) {
            var v = r[c.key];
            var num = typeof v === 'number';
            return h('td', {class: num ? 'num' : ''}, v === null || v === undefined || v === '' ? '—'
              : num ? U.fmt(v, PEAK_FORMATS[c.key] || (Number.isInteger(v) ? ',.0f' : '.3f')) : Array.isArray(v) ? v.join('; ') : String(v));
          }));
        })));
      var det = h('details', {open: i === 0},
        h('summary', null, (t.name || t.kind || '峰表') + ' · ' + (t.rows || []).length + ' 个峰' + (t.kind ? '（' + t.kind + '）' : '')),
        h('div', {class: 'table-wrap'}, table));
      box.appendChild(det);
    });
  }

  /** What the empty result pages say: nothing processed yet, or the result was cleared. */
  function emptyNote(cls) {
    if (S.stale) {
      // after run:closed the run has to be read in again before it can be processed
      var go = h('button', {type: 'button', class: 'small primary'}, S.runClosed ? '去「处理」页重新读入数据' : '去「处理」页重新处理');
      go.addEventListener('click', function () { LCMS.ui.shell.show('process'); });
      return h('div', {class: 'notice warn stale-note ' + (cls || '')}, S.stale.reason_zh, ' ', go);
    }
    return null;
  }
  R.emptyNote = emptyNote;
  function drawResults() {
    var has = !!S.bundle;
    var empty = document.getElementById('results-empty');
    empty.hidden = has;
    document.getElementById('results-body').hidden = !has;
    if (!has) {
      U.clear(empty);
      empty.appendChild(emptyNote() || document.createTextNode('尚无结果。请先在「处理」页选择数据文件和方法，然后开始处理。'));
      return;
    }
    drawSummary();
    drawTable();
    drawPeakTables();
  }

  // -------------------------------------------------------------- review list
  function drawList() {
    var box = document.getElementById('review-list');
    if (!box) return;
    var keepScroll = box.querySelector('.rl-items') ? box.querySelector('.rl-items').scrollTop : 0;
    var hadFocus = document.activeElement && document.activeElement.id === 'rl-items';
    // a focused "?" in the list head comes back after the redraw
    var helpFocus = document.activeElement && box.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.help : null;
    U.clear(box);
    if (!S.bundle) {
      box.appendChild(S.stale ? emptyNote('small') : h('div', {class: 'empty small'}, '处理完成后在此列出物种。'));
      return;
    }
    var res = LCMS.ui.filters.apply();
    var c = res.counts;
    var ids = reviewIds();
    var unrev = h('input', {type: 'checkbox', id: 'rl-unreviewed'});
    unrev.checked = S.filters.verdict === 'none';
    unrev.addEventListener('change', function () { S.setFilters({verdict: unrev.checked ? 'none' : 'all'}); });
    var pct = c.species ? Math.round(100 * c.reviewed / c.species) : 0;
    var unrevLab = h('label', {class: 'switch small', title: '只列出尚未给出结论的物种'}, unrev, h('span', {class: 'track'}), '只看未审');
    box.appendChild(h('div', {class: 'rl-head'},
      h('div', {class: 'row', style: {justifyContent: 'space-between'}},
        h('strong', null, '物种 ', h('span', {id: 'rl-count'}, ids.length + ' / ' + c.species)),
        h('span', {class: 'row'}, unrevLab, helpBtn('rl-unreviewed', '只看未审', {target: unrevLab}))),
      h('div', {class: 'small muted', id: 'rl-progress-text'}, '已审 ' + c.reviewed + '/' + c.species + ' · 需关注已审 ' + c.warnReviewed + '/' + c.warn),
      h('div', {class: 'rl-progress'}, h('div', {style: {width: pct + '%'}})),
      h('div', {class: 'small faint'}, '列表跟随「结果」页的筛选与排序'),
      (S.review.unmatched || []).length ? h('div', {class: 'notice warn small', id: 'rl-unmatched'},
        S.review.unmatched.length + ' 项审阅记录未对应到物种：选中正确的物种后在右侧对应，或在「结果」页删除。') : null));
    var list = h('div', {class: 'rl-items', id: 'rl-items', role: 'listbox', tabindex: '0', 'aria-label': '物种'});
    var pk = primaryKey();
    var rowById = {};
    S.rows().forEach(function (r) { if (!r.form_row && r.species_id !== null && r.species_id !== undefined) rowById[String(r.species_id)] = r; });
    ids.forEach(function (id) {
      var r = rowById[String(id)] || {};
      var sp = S.species(id) || {};
      var d = S.decision(id);
      var lvl = LCMS.ui.filters.levelOf(r);
      var item = h('div', {class: 'rl-item' + (String(S.selected) === String(id) ? ' sel' : ''), role: 'option',
                           'aria-selected': String(S.selected) === String(id) ? 'true' : 'false', dataset: {sid: String(id)}},
        vmark(d && d.verdict),
        h('span', {class: 'm'}, '#' + id + ' ', U.fmt(r.mass !== undefined ? r.mass : sp.mass, ',.2f')),
        h('span', {class: 'pct'}, U.fmt(r[pk], '.2f') + ' %'),
        h('span', {class: 'sub'}, h('span', {class: 'lvl-dot l-' + (lvl || 'none'), title: U.LEVEL_ZH[lvl] || '无判别意见'}), ' ',
          'RT ' + U.fmt(r.rt !== undefined ? r.rt : sp.rt_apex, '.2f') + ' · z ' + (r.charges || (sp.charges_listed || []).join(',') || '—'),
          d && d.comment ? ' · ✎' : '', ' ', tmark(id)));
      list.appendChild(item);
    });
    if (!ids.length) list.appendChild(h('div', {class: 'empty small'}, '没有符合筛选条件的物种。'));
    list.addEventListener('click', function (e) {
      var it = e.target.closest('.rl-item');
      if (it) select(it.dataset.sid);
    });
    box.appendChild(list);
    list.scrollTop = keepScroll;
    if (hadFocus) list.focus({preventScroll: true});
    else if (helpFocus) {
      var q = box.querySelector('[data-help="' + CSS.escape(helpFocus) + '"]');
      if (q) q.focus({preventScroll: true});
    }
    scrollSelIntoView();
  }
  function scrollSelIntoView() {
    var it = document.querySelector('#rl-items .rl-item.sel');
    if (it && it.scrollIntoView) it.scrollIntoView({block: 'nearest'});
  }

  /** Buttons that open the species a judgement names: the parent of a candidate in-source
   *  fragment (「转到母体 #n」), the candidates of a parent (「#n」 each). */
  // A note on one of the software's marks (a charge state's reading, a judgement): 「✎ 备注」
  // opens a one-line box, saved on Enter or on leaving it (Escape keeps the note as it was); a
  // note written shows beside the mark. save(text) writes it ('' removes it). opts.bare: nothing
  // shown without a note (the box's edit() opens it from a button elsewhere); opts.onShow(shown)
  // says whether the box shows anything (a note or the open input).
  function markNote(text, save, label, key, opts) {
    var o = opts || {};
    var cur = text || '';
    var box = h('span', {class: 'mark-note-box', dataset: {note: key || ''}});
    function show() {
      U.clear(box);
      if (o.onShow) o.onShow(!!cur || !o.bare);
      if (!cur && o.bare) return;
      if (cur) box.appendChild(h('span', {class: 'mark-note', title: cur}, '备注：' + cur));
      var b = h('button', {type: 'button', class: 'link small mark-note-btn', title: '给' + label + '写备注（随审阅文件保存）',
                           'aria-label': label + '：' + (cur ? '修改备注' : '写备注')}, cur ? '✎' : '✎ 备注');
      b.addEventListener('click', edit);
      box.appendChild(b);
    }
    function edit() {
      var inp = h('input', {type: 'text', class: 'mark-note-input', 'aria-label': label + ' 的备注', placeholder: '备注（Enter 保存，Esc 取消）'});
      inp.value = cur;
      var done = false;
      var commit = function (keep) {
        if (done) return;
        done = true;
        var t = inp.value.trim();
        if (keep && t !== cur) { cur = t; save(t); }
        show();
      };
      inp.addEventListener('keydown', function (e) {
        e.stopPropagation();
        if (e.isComposing) return;
        if (e.key === 'Enter') { e.preventDefault(); commit(true); }
        else if (e.key === 'Escape') { e.preventDefault(); commit(false); }
      });
      inp.addEventListener('blur', function () { commit(true); });
      U.clear(box);
      if (o.onShow) o.onShow(true);
      box.appendChild(inp);
      inp.focus();
    }
    box.edit = edit;
    show();
    return box;
  }
  function relatedLinks(j) {
    var p = j && j.params || {};
    var ids = j.code === 'INSOURCE_CANDIDATE' && p.parent !== null && p.parent !== undefined ? [p.parent] :
      j.code === 'INSOURCE_FRAGMENTS' ? (p.ids || []) : [];
    ids = ids.filter(function (x) { return S.species(x); });
    if (!ids.length) return null;
    return h('span', {class: 'jrel'}, ids.map(function (x) {
      var b = h('button', {type: 'button', class: 'small link', dataset: {goto: String(x)},
                           title: '在审阅中打开 #' + x},
                (j.code === 'INSOURCE_CANDIDATE' ? '转到母体 #' : '#') + x);
      b.addEventListener('click', function () { select(x); });
      return b;
    }));
  }

  function select(sid) {
    if (sid === null || sid === undefined || sid === '') return;
    var n = Number(sid);
    var id = isFinite(n) && String(n) === String(sid) ? n : sid;
    bus.emit('species:select', {species_id: id});
  }
  function step(dir) {
    var ids = reviewIds();
    if (!ids.length) return;
    var i = ids.findIndex(function (x) { return String(x) === String(S.selected); });
    var j = i < 0 ? (dir > 0 ? 0 : ids.length - 1) : Math.max(0, Math.min(ids.length - 1, i + dir));
    if (j !== i) select(ids[j]);
  }
  /** After a verdict on `cur`: the next species without a verdict below it in the list as it was
   *  before the verdict (`before`; a verdict can take `cur` out of the list, e.g. with 只看未审),
   *  never wrapping round to the top. None below: the next species, or where `cur` left the list
   *  the one now at its place (the last one at the end). */
  function nextUnreviewed(before, cur) {
    var ids = reviewIds();
    var same = function (a) { return function (x) { return String(x) === String(a); }; };
    var old = before || ids;
    var c = cur === undefined ? S.selected : cur;
    var i = old.findIndex(same(c));
    for (var k = i + 1; i >= 0 && k < old.length; k++) {
      var id = old[k];
      if (ids.findIndex(same(id)) < 0) continue;
      var d = S.decision(id);
      if (!d || !d.verdict) return select(id);
    }
    if (ids.findIndex(same(c)) >= 0 || i < 0 || !ids.length) { step(1); return; }
    // `cur` left the list: the species that now stands where it stood
    var j = -1;
    for (var m = i + 1; m < old.length && j < 0; m++) j = ids.findIndex(same(old[m]));
    select(ids[j >= 0 ? j : ids.length - 1]);
  }

  // -------------------------------------------------------------- review panel
  function states(sp) {
    var st = (sp.view && sp.view.states) || [];
    if (st.length) return st;
    var out = [];
    (sp.charges_listed || []).forEach(function (z) { out.push({z: z, status: 'listed'}); });
    (sp.charges_unconfirmed || []).forEach(function (z) { out.push({z: z, status: 'unconfirmed'}); });
    return out;
  }

  function verdictButtons(id, d) {
    var cur = d && d.verdict;
    var defs = [['confirmed', '1', '确认'], ['rejected', '2', '否决'], ['uncertain', '3', '存疑'], [null, '0', '清除']];
    return h('div', {class: 'verdict-btns', dataset: {tour: 'review-verdict'}}, defs.map(function (x) {
      var b = h('button', {type: 'button', class: (x[0] ? 'v-' + x[0] : '') + (x[0] && cur === x[0] ? ' on' : ''),
                           id: 'verdict-' + (x[0] || 'clear'), 'aria-pressed': x[0] && cur === x[0] ? 'true' : 'false',
                           title: x[2] + '（按 ' + x[1] + '）'}, h('kbd', null, x[1]), x[2]);
      b.addEventListener('click', function () { decide(id, x[0]); });
      return b;
    }));
  }
  function decide(id, verdict) {
    var before = verdict && R.autoAdvance ? reviewIds() : null;
    S.setDecision(id, verdict);
    if (before) nextUnreviewed(before, id);
  }
  function toggleInclude(id) {
    S.setInclude(id, !S.effectiveInclude(id));
  }

  // The comment box being edited: kept in place while the panel is redrawn for the same species
  // (an input method's composition must not be cut off), and flushed before saves and exports.
  var comment = {sid: null, ta: null, saver: null};
  function flushComment() { if (comment.saver) comment.saver.flush(); }
  R.flushComment = flushComment;

  function commentSection(id, d) {
    var ta = h('textarea', {id: 'review-comment', rows: 3, dataset: {sid: String(id)},
                            placeholder: '写下审阅备注（Enter 进入，Esc 退出）'});
    ta.value = (d && d.comment) || '';
    var saver = U.onText(ta, function () {
      if (!S.species(id)) return;
      var cur = S.decision(id);
      if (((cur && cur.comment) || '') !== ta.value) S.setComment(id, ta.value);
    }, 400);
    ta.addEventListener('blur', function () { saver.flush(); });
    ta.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !e.isComposing && !saver.composing()) {
        saver.flush(); ta.blur();
        var l = document.getElementById('rl-items');
        if (l) l.focus();
        e.preventDefault();
      }
    });
    comment = {sid: String(id), ta: ta, saver: saver};
    return h('section', {class: 'comment-section help-target'}, headRow(h('h4', null, '备注 ', h('kbd', null, 'Enter')), helpBtn('review-comment', '备注')), ta);
  }

  function drawPanel() {
    var box = document.getElementById('review-panel');
    if (!box) return;
    var id = S.selected;
    var sp = S.species(id);
    // the focused control comes back after the redraw (keyboard users keep their place)
    var active = document.activeElement;
    var focusSel = null;
    if (active && active !== document.body && box.contains(active) && active.id !== 'review-comment') {
      if (active.id) focusSel = '#' + CSS.escape(active.id);
      else if (active.dataset && active.dataset.z) focusSel = '.states-table button[data-z="' + CSS.escape(active.dataset.z) + '"][data-v="' + CSS.escape(active.dataset.v || '') + '"]';
      else if (active.dataset && active.dataset.help) focusSel = '[data-help="' + CSS.escape(active.dataset.help) + '"]';
    }
    // the comment box of the same species stays where it is
    var oldTa = comment.ta && box.contains(comment.ta) ? comment.ta : null;
    var keep = oldTa && sp && comment.sid === String(id) ? oldTa.closest('section') : null;
    if (oldTa && !keep) flushComment();
    Array.from(box.childNodes).forEach(function (n) { if (n !== keep) box.removeChild(n); });
    if (!keep) comment = {sid: null, ta: null, saver: null};
    var placed = false;
    var add = function (node) {
      if (!node) return;
      if (keep && !placed) box.insertBefore(node, keep); else box.appendChild(node);
    };
    if (!S.bundle) {
      add(S.stale ? emptyNote('small') : h('div', {class: 'empty small'}, '尚无结果。'));
      return;
    }
    if (!sp) {
      add(h('div', {class: 'empty small'}, '从左侧列表选择一个物种（', h('kbd', null, 'J'), ' / ', h('kbd', null, 'K'), ' 或 ↑ / ↓）。'));
      add(keysHelp());
      return;
    }
    var d = S.decision(id);
    var row = S.rows().find(function (r) { return !r.form_row && String(r.species_id) === String(id); }) || {};
    var massType = sp.mass_type === 'mono' ? '单同位素' : '平均';
    var nm = (sp.name || '').trim();
    var title = '#' + id + ' · ' + U.fmt(sp.mass, ',.2f') + ' Da';
    add(h('p', {class: 'sp-title', id: 'review-title'}, title, ' ', h('span', {class: 'muted small'}, '（' + massType + '）')));
    if (nm && !/^[\d.,\s]+$/.test(nm)) add(h('div', {class: 'sp-sub'}, nm));
    var pcts = [];
    if (sp.percent_base !== null && sp.percent_base !== undefined) pcts.push(U.fmt(sp.percent_base, '.3f') + ' %（基本形式）');
    if (sp.percent_merged !== null && sp.percent_merged !== undefined) pcts.push(U.fmt(sp.percent_merged, '.3f') + ' %（全部形式）');
    add(h('div', {class: 'sp-sub num'}, 'RT ' + U.fmt(sp.rt_apex, '.2f') + '（' + U.fmt(sp.rt_start, '.2f') + '–' + U.fmt(sp.rt_end, '.2f') + ' min）'));
    if (pcts.length) add(h('div', {class: 'sp-sub num'}, pcts.join(' / ')));
    var others = [];
    if (sp.mass_mono && sp.mass_type !== 'mono') others.push('单同位素 ' + U.fmt(sp.mass_mono, ',.4f'));
    if (sp.mass_average && sp.mass_type === 'mono') others.push('平均 ' + U.fmt(sp.mass_average, ',.2f'));
    if (row.delta_vs_main !== undefined && row.delta_vs_main !== null) others.push('Δ主峰 ' + U.fmt(row.delta_vs_main, '+.3f'));
    others.push('极性 ' + (sp.polarity > 0 ? '正' : sp.polarity < 0 ? '负' : '—'));
    add(h('div', {class: 'sp-sub num'}, others.join(' · ')));
    if (d && d.result && d.result !== S.resultKey()) {
      add(h('div', {class: 'notice info small', id: 'review-other-result'},
        '这条结论是在另一次处理的结果上作出的，已按质量和保留时间对应到本物种；如设置已改变，请核对。'));
    }
    var um = (S.review.unmatched || []).length ? reviewMatchNotice({id: 'review-panel-match', forId: id, compact: true}) : null;
    if (um) add(um);
    var mt = matchFor(id);
    if (mt) add(h('div', {class: 'notice info small'}, '与样品信息相符：' + (mt.label_zh || '') + '，Δ ' + U.fmt(mt.delta_da, '+.3f') + ' Da（' + U.fmt(mt.delta_ppm, '+.1f') + ' ppm，' + (mt.basis === 'mono' ? '单同位素' : '平均质量') + '）'));

    var prev = h('button', {type: 'button', id: 'review-prev', title: '上一个（K 或 ↑）'}, '← 上一个');
    var next = h('button', {type: 'button', id: 'review-next', title: '下一个（J 或 ↓）'}, '下一个 →');
    prev.addEventListener('click', function () { step(-1); });
    next.addEventListener('click', function () { step(1); });
    add(h('div', {class: 'prevnext', style: {marginTop: '6px'}, dataset: {tour: 'review-nav'}}, prev, next));

    // 「在二维图中查看」: the 二维图 tab, zoomed to this species on the map type chosen beside it
    var hmKind = h('select', {id: 'review-heatmap-kind', 'aria-label': '二维图类型', title: '在二维图中查看时使用的图类型'},
      h('option', {value: 'mz'}, 'm/z × 时间'), h('option', {value: 'neutral'}, '中性质量 × 时间'));
    hmKind.value = R.heatmapKind === 'neutral' ? 'neutral' : 'mz';
    hmKind.addEventListener('change', function () { R.heatmapKind = hmKind.value; });
    var hmBtn = h('button', {type: 'button', id: 'review-heatmap',
                             title: '在「二维图」页放大到该物种：m/z 图上是各电荷态，中性质量图上是物种的质量'}, '在二维图中查看');
    hmBtn.addEventListener('click', function () { bus.emit('heatmap:show', {species_id: id, kind: hmKind.value}); });
    add(h('div', {class: 'hm-goto', dataset: {tour: 'review-nav'}}, hmBtn, hmKind, helpBtn('review-heatmap', '在二维图中查看')));

    // verdict
    var auto = h('input', {type: 'checkbox', id: 'review-auto'});
    auto.checked = R.autoAdvance;
    auto.addEventListener('change', function () { R.autoAdvance = auto.checked; });
    var autoLab = h('label', {class: 'switch small', style: {marginTop: '6px'}}, auto, h('span', {class: 'track'}), '给出结论后跳到下一个未审物种');
    add(h('section', {class: 'help-target'},
      headRow(h('h4', null, '人工结论', d && d.verdict ? h('span', {class: 'chip ' + (d.verdict === 'confirmed' ? 'chip-ok' : d.verdict === 'rejected' ? 'chip-bad' : 'chip-info'), id: 'review-verdict'}, U.VERDICT_ZH[d.verdict]) : h('span', {class: 'chip', id: 'review-verdict'}, '未审阅')),
        helpBtn('review-verdict', '人工结论')),
      verdictButtons(id, d),
      h('div', {class: 'row', dataset: {tour: 'review-verdict'}}, autoLab, helpBtn('review-auto', '给出结论后跳到下一个未审物种', {target: autoLab}))));

    // include in total
    var inc = d && d.include_in_total !== null && d.include_in_total !== undefined ? d.include_in_total : null;
    var segInc = h('div', {class: 'seg', role: 'group', 'aria-label': '计入总量'});
    [[null, '默认'], [true, '计入'], [false, '不计入']].forEach(function (x) {
      var b = h('button', {type: 'button', class: inc === x[0] ? 'on' : '', id: 'include-' + String(x[0]),
                           'aria-pressed': inc === x[0] ? 'true' : 'false'}, x[1]);
      b.addEventListener('click', function () { S.setInclude(id, x[0]); });
      segInc.appendChild(b);
    });
    add(h('section', {class: 'help-target'}, headRow(h('h4', null, '计入总量 ', h('kbd', null, 'T')), helpBtn('review-include', '计入总量')),
      h('div', {class: 'row', dataset: {tour: 'review-include'}}, segInc, h('span', {class: 'small ' + (S.effectiveInclude(id) ? 'okline' : 'error-text'), id: 'include-effective'},
        S.effectiveInclude(id) ? '当前：计入' : '当前：不计入')),
      h('div', {class: 'hint'}, '默认：否决的物种不计入，其余计入。只用于「按审阅结果重算」的百分比，软件原始结果不变。')));

    // charge states
    var sts = states(sp);
    if (sts.length) {
      var tbl = h('table', {class: 'states-table'});
      sts.forEach(function (st) {
        var cv = d && d.charges ? d.charges[String(st.z)] : null;
        // the state's note: 「✎」 at the end of its row, the note (or its box) on a row below
        var noteRow = h('tr', {class: 'state-note-row'});
        var note = markNote(d && d.charge_notes ? d.charge_notes[String(st.z)] : '', function (t) { S.setChargeNote(id, st.z, t); },
                            '电荷态 z=' + st.z, String(st.z), {bare: true, onShow: function (on) { noteRow.hidden = !on; }});
        noteRow.appendChild(h('td', {colspan: 5}, note));
        var pen = h('button', {type: 'button', class: 'link small mark-note-btn', title: '给电荷态 z=' + st.z + ' 写备注（随审阅文件保存）',
                               'aria-label': '电荷态 z=' + st.z + '：备注'}, '✎');
        pen.addEventListener('click', function () { note.edit(); });
        var seg = h('div', {class: 'seg'});
        [['confirmed', '✔', '确认'], ['rejected', '✘', '否决'], ['uncertain', '?', '存疑']].forEach(function (x) {
          var b = h('button', {type: 'button', class: 'v-' + x[0] + (cv === x[0] ? ' on' : ''), title: 'z=' + st.z + ' ' + x[2] + (cv === x[0] ? '（再点一次取消）' : ''),
                               'aria-pressed': cv === x[0] ? 'true' : 'false', 'aria-label': 'z=' + st.z + ' ' + x[2],
                               dataset: {z: String(st.z), v: x[0]}}, x[1]);
          b.addEventListener('click', function () { S.setStateVerdict(id, st.z, cv === x[0] ? null : x[0]); });
          seg.appendChild(b);
        });
        tbl.appendChild(h('tr', null,
          h('td', null, h('strong', null, 'z=' + st.z)),
          h('td', {class: 'num'}, st.mz ? U.fmt(st.mz, '.3f') : ''),
          h('td', {class: 'st-' + (st.status || ''), title: st.reason || ''}, (STATUS_ZH[st.status] || st.status || '') +
            (st.check ? ' · ' + (CHECK_ZH[st.check] || st.check) : '')),
          h('td', {style: {textAlign: 'right'}}, seg),
          h('td', {class: 'st-note'}, pen)));
        tbl.appendChild(noteRow);
      });
      add(h('section', {class: 'help-target'}, headRow(h('h4', null, '电荷态结论'), helpBtn('review-charge-verdicts', '电荷态结论')), tbl));
    }

    // judgements
    var js = (sp.judgements || []).slice().sort(function (a, b) { return (U.LEVEL_RANK[b.level] || 0) - (U.LEVEL_RANK[a.level] || 0); });
    add(h('section', {class: 'help-target'}, headRow(h('h4', null, '软件判别意见'), js.length ? helpBtn('mark-notes', '给判别意见写备注') : null),
      js.length ? h('ul', {class: 'judgements', id: 'review-judgements'}, js.map(function (j) {
        return h('li', {class: 'l-' + (j.level || 'info')},
          h('span', {class: 'jb l-' + (j.level || 'info'), title: '代码 ' + j.code}, U.LEVEL_ZH[j.level] || j.level), ' ', j.text_zh || j.text_en, ' ',
          h('a', {href: '#doc:' + docLinkFor(j.code), dataset: {doc: docLinkFor(j.code)}, class: 'small'}, '说明'),
          relatedLinks(j), ' ',
          markNote(d && d.judgement_notes ? d.judgement_notes[j.code] : '', function (t) { S.setJudgementNote(id, j.code, t); },
                   '判别意见 ' + j.code, j.code),
          j.text_en && j.text_en !== j.text_zh ? h('div', {class: 'en'}, j.text_en) : null);
      })) : h('p', {class: 'hint'}, '没有判别意见。')));

    // comment (kept in place when it is the same species' box)
    if (keep) {
      placed = true;
      var want = (d && d.comment) || '';
      if (document.activeElement !== oldTa && !comment.saver.composing() && oldTa.value !== want) oldTa.value = want;
    } else {
      add(commentSection(id, d));
    }

    // notes
    var notes = S.notesFor(id);
    var addNote = h('button', {type: 'button', class: 'small', id: 'review-add-note', title: '在图上添加标注（N）'}, '添加标注');
    addNote.addEventListener('click', function () { newNote(id); });
    var nl = h('ul', {class: 'notes-list', id: 'review-notes'}, notes.map(function (n) {
      var del = h('button', {type: 'button', class: 'small link', title: '删除这条标注'}, '删除');
      del.addEventListener('click', function () { S.removeNote(n.id); });
      var where = (n.plot || '') + (Array.isArray(n.x) ? ' ' + U.fmt(n.x[0], '.3f') + '–' + U.fmt(n.x[1], '.3f') : n.x !== undefined && n.x !== null ? ' ' + U.fmt(n.x, '.3f') : '');
      return h('li', null, h('span', {class: 't'}, n.text || '（无文字）'), h('span', {class: 'faint small'}, where), del);
    }));
    add(h('section', {class: 'help-target'}, headRow(h('h4', null, '标注 ' + notes.length + ' 条 ', addNote), helpBtn('review-notes', '标注')), notes.length ? nl : h('p', {class: 'hint'}, '按 N 在图上添加标注。'),
      h('div', {id: 'review-note-form'})));
    add(keysHelp());

    if (focusSel) {
      var f = box.querySelector(focusSel);
      if (f && document.activeElement !== f) f.focus({preventScroll: true});
    }
  }

  function keysHelp() {
    return h('section', {class: 'keys-help'},
      h('kbd', null, 'J'), '/', h('kbd', null, '↓'), ' 下一个  ', h('kbd', null, 'K'), '/', h('kbd', null, '↑'), ' 上一个  ',
      h('kbd', null, '1'), ' 确认  ', h('kbd', null, '2'), ' 否决  ', h('kbd', null, '3'), ' 存疑  ', h('kbd', null, '0'), ' 清除  ',
      h('kbd', null, 'N'), ' 加标注  ', h('kbd', null, 'T'), ' 计入总量  ', h('kbd', null, 'Enter'), ' 写备注  ',
      h('kbd', null, 'Ctrl'), '+', h('kbd', null, 'S'), ' 保存审阅文件');
  }

  /** N: ask the plot code for a note on the current plot; without plots, a text note on the species. */
  function newNote(id) {
    if (bus.has('note:new')) { bus.emit('note:new', {scope: 'species', species_id: id}); return; }
    var box = document.getElementById('review-note-form');
    if (!box) return;
    U.clear(box);
    var inp = h('input', {type: 'text', id: 'review-note-text', placeholder: '标注文字，Enter 保存', style: {width: '100%'}});
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && inp.value.trim()) {
        var sp = S.species(id) || {};
        S.addNote({scope: 'species', species_id: id, plot: 'eic', x: [sp.rt_start, sp.rt_end], text: inp.value.trim()});
        e.preventDefault();
      } else if (e.key === 'Escape') { U.clear(box); e.preventDefault(); }
    });
    box.appendChild(inp);
    inp.focus();
  }

  // -------------------------------------------------------------- keyboard on the review page
  // Letter and digit keys work wherever the focus is (except in text fields); Enter, Space and the
  // arrow keys keep their own meaning on a focused control (buttons, links, menus, switches) and
  // anywhere in the plots, so that a keyboard user can press any button (also the plots'
  // 「保存图片」 menu). On the page itself and in the species list they move and open the comment.
  var CONTROL_SEL = 'button, a[href], select, summary, input, textarea, [contenteditable=""], [contenteditable="true"], ' +
    '[role=button], [role=menu], [role=menuitem], [role=checkbox], [role=switch], [role=radio], [role=tab], [role=slider], .lp-menu, .lp-tools';
  document.addEventListener('keydown', function (e) {
    if (!LCMS.ui.shell || LCMS.ui.shell.current !== 'review' || !S.bundle) return;
    if (e.defaultPrevented || e.isComposing) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (U.isTyping(e)) return;
    var dlg = document.getElementById('error-dialog');
    if (dlg && dlg.open) return;
    var t = e.target && e.target.closest ? e.target : null;
    var k = e.key, code = e.code;
    var nav = k === 'Enter' || k === ' ' || k === 'Spacebar' || /^Arrow/.test(k) || k === 'Home' || k === 'End' || k === 'PageUp' || k === 'PageDown';
    if (nav && t && (t.closest(CONTROL_SEL) || t.closest('#review-plots'))) return;
    var id = S.selected;
    var digit = /^(Digit|Numpad)[0-3]$/.test(code) ? Number(code.slice(-1)) : null;
    var handled = true;
    if (k === 'j' || k === 'J' || k === 'ArrowDown') step(1);
    else if (k === 'k' || k === 'K' || k === 'ArrowUp') step(-1);
    else if (digit !== null && !e.shiftKey && id !== null && id !== undefined && S.species(id)) decide(id, [null, 'confirmed', 'rejected', 'uncertain'][digit]);
    else if ((k === 'n' || k === 'N') && S.species(id)) newNote(id);
    else if ((k === 't' || k === 'T') && S.species(id)) toggleInclude(id);
    else if (k === 'Enter' && S.species(id)) { var ta = document.getElementById('review-comment'); if (ta) ta.focus(); }
    else handled = false;
    if (handled) e.preventDefault();
  });

  // -------------------------------------------------------------- wiring
  var redrawSoon = U.debounce(function () { drawTable(); drawList(); drawPanel(); }, 30);
  var drawMatchSoon = U.debounce(drawMatch, 30);
  function init() {
    bus.on('process:done', function () { drawResults(); drawList(); drawPanel(); });
    bus.on('run:opened', function () { drawResults(); drawList(); drawPanel(); });
    bus.on('filters:changed', function () { drawTable(); drawList(); });
    bus.on('results:sorted', function () { drawTable(); drawList(); });
    bus.on('basis:changed', function () { drawResults(); drawList(); drawPanel(); });
    bus.on('review:changed', redrawSoon);
    bus.on('review:changed', function () { drawMatchSoon(); });
    bus.on('review:rematched', function () { drawMatchSoon(); });
    bus.on('species:select', function () { drawMatchSoon(); });
    bus.on('target:match', function () { drawResults(); drawList(); drawPanel(); });
    bus.on('note:changed', function () { drawPanel(); });
    bus.on('review:flush', flushComment);
    bus.on('results:cleared', function () { drawResults(); drawList(); drawPanel(); });
    bus.on('species:select', function () {
      U.$$('#species-table tbody tr.sel').forEach(function (tr) { tr.classList.remove('sel'); });
      var tr = document.querySelector('#species-table tbody tr[data-sid="' + CSS.escape(String(S.selected)) + '"]:not(.form-row)');
      if (tr) tr.classList.add('sel');
      drawList();
      drawPanel();
    });
    bus.on('tab:show', function (p) {
      if (p && p.name === 'review' && S.bundle && (S.selected === null || S.selected === undefined)) {
        var ids = reviewIds();
        if (ids.length) select(ids[0]);
      }
      if (p && p.name === 'review') setTimeout(scrollSelIntoView, 0);
    });
    drawResults();
    drawList();
    drawPanel();
  }
})();

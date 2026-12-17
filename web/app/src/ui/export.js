/* lcmsdeconv web page: the 报告与导出 page. Report options, a preview of the final results (the
 * software's values with the review, and the percent recomputed over the included species), the
 * review file (save / load), and every export (CSV, JSON, xlsx, Word, PDF, the native files). */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;
  var OPT_KEY = 'lcmsdeconv.web.export';

  // title: '' takes the report template's title (LCMS.ui.reportTemplate.title())
  var opts = {title: '', analyst: '', species: 'default', figures: true};
  var OLD_DEFAULT_TITLE = 'LC-MS 去卷积结果与审阅报告';
  var SPECIES_SEL = ['default', 'all', 'confirmed', 'included', 'none'];
  (function () {
    var raw = U.storage.get(OPT_KEY);
    if (!raw) return;
    try {
      var o = JSON.parse(raw);
      // the old built-in title was stored as typed: it now comes from the template
      if (o.title && o.title !== OLD_DEFAULT_TITLE) opts.title = String(o.title);
      if (SPECIES_SEL.indexOf(o.species) >= 0) opts.species = o.species;
      if (typeof o.figures === 'boolean') opts.figures = o.figures;
    } catch (err) { /* ignore */ }
  })();

  var EXPORTS = [
    {kind: 'final_csv', zh: '最终结果 CSV', sub: '软件结果 + 审阅结论，UTF-8，中文表头', primary: false},
    {kind: 'xlsx', zh: 'Excel 表格（.xlsx）', sub: '物种结果、原始结果、电荷态、峰表、样品信息、标注、设置', primary: false},
    {kind: 'docx', zh: 'Word 报告（.docx）', sub: '结果、判别意见、审阅结论和标注', primary: true},
    {kind: 'pdf', zh: 'PDF 报告', sub: '内容同 Word 报告', primary: true},
    {kind: 'final_json', zh: '最终结果 JSON', sub: '供其他程序读取', primary: false},
    {kind: 'results_json', zh: '原始结果 results.json', sub: '与本机程序输出同格式', primary: false},
    {kind: 'species_csv', zh: '物种表 species.csv', sub: '与本机程序输出同格式', primary: false}
  ];

  var root = null, previewSeq = 0, last = null, titleEd = null, analystEd = null;
  var exporter = LCMS.ui.exporter = {
    init: init,
    options: currentOptions,
    saveReview: saveReview,
    loadReviewFile: loadReviewFile,
    exportKind: exportKind,
    refresh: function () { return preview(); },
    /** The last final-results summary (counts, purity, basis…): the template editor's preview. */
    lastSummary: function () { return last && last.summary; }
  };
  var TPL = LCMS.ui.reportTemplate || null;

  /** Options for the final results and the documents. species_pages: "default" (reviewed, needing
   *  attention and the 20 largest), "all", "none" or a list of species ids. */
  function currentOptions() {
    var pages = opts.species;
    if (pages === 'confirmed' || pages === 'included') {
      pages = Object.keys((S.bundle && S.bundle.species) || {}).filter(function (k) {
        var d = S.decision(k);
        return pages === 'confirmed' ? !!(d && d.verdict === 'confirmed') : S.effectiveInclude(k);
      }).map(function (k) { var n = Number(k); return isFinite(n) ? n : k; });
    }
    var o = {title: opts.title, reviewer: opts.analyst || S.review.reviewer || '', species_pages: pages,
             species_selection: opts.species, figures: !!opts.figures};
    if (S.basis) o.basis = S.basis;
    var tpl = TPL && TPL.current();
    if (tpl) o.template = tpl;
    var tol = S.sampleTolerance && S.sampleTolerance();
    if (tol) Object.assign(o, tol);
    if (S.match) o.match = S.match;
    return o;
  }
  function keepOptions() {
    U.storage.set(OPT_KEY, JSON.stringify({title: opts.title, species: opts.species, figures: opts.figures}));
  }

  // -------------------------------------------------------------- saving
  function download(data, filename, mime) {
    var blob = data instanceof Blob ? data : new Blob([data], {type: mime || 'application/octet-stream'});
    var url = URL.createObjectURL(blob);
    var a = h('a', {href: url, download: filename, style: {display: 'none'}});
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 4000);
    return Promise.resolve({how: 'download', filename: filename});
  }
  function save(data, filename, mime) {
    var fn = typeof LCMS.saveFile === 'function' ? LCMS.saveFile : download;
    return Promise.resolve(fn(data, filename, mime));
  }
  function isAbort(err) { return err && (err.name === 'AbortError' || err.code === 'E_ABORT'); }
  function wasCancelled(r) { return !!(r && (r.cancelled || r.saved === false)); }

  function saveReview() {
    if (!S.runInfo && !Object.keys(S.review.decisions).length && !S.review.notes.length && !(S.review.manual || []).length) {
      LCMS.ui.shell.toast('尚无审阅内容可保存', 'warn');
      return Promise.resolve(null);
    }
    S.flushAutosave();
    var name = S.reviewFilename();
    return save(S.serialise(), name, 'application/json').then(function (r) {
      if (wasCancelled(r)) return null;
      S.markSaved();
      LCMS.ui.shell.toast('审阅文件已保存：' + name, 'ok');
      return name;
    }, function (err) {
      if (isAbort(err)) return null;
      LCMS.ui.shell.showError('无法保存审阅文件', err);
      return null;
    });
  }

  function loadReviewFile(file) {
    return file.text().then(function (text) {
      var n = Object.keys(S.review.decisions).length + S.review.notes.length;
      var pins = typeof S.pins === 'function' ? S.pins().length : 0;   // the free viewer's pinned spectra
      var go = n || pins ? LCMS.ui.shell.ask('载入审阅文件', '当前已有 ' + n + ' 条结论或标注' + (pins ? '、' + pins + ' 张对比谱图' : '') +
                                             '。载入「' + file.name + '」会替换它们（本机草稿也会被替换）。继续吗？', '载入', '取消')
        : Promise.resolve(true);
      return go.then(function (yes) {
        if (!yes) return null;
        var obj;
        try { obj = JSON.parse(text); } catch (err) {
          // the browser's own JSON message is English: say it in Chinese, keep it as a detail
          var m = /position (\d+)/.exec(String(err && err.message));
          LCMS.ui.shell.showError('无法载入审阅文件', {
            message_zh: '「' + file.name + '」不是有效的审阅文件（JSON 格式错误' + (m ? '，位置 ' + m[1] : '') +
              '）。请选择本程序「保存审阅文件」保存的 .review.json 文件。',
            message: String(err && err.message || err), detail: '文件 file: ' + file.name,
            doc: 'export#review-file', doc_label_zh: '审阅文件的说明'});
          return null;
        }
        var res;
        try { res = S.loadReview(obj); } catch (err) {
          LCMS.ui.shell.showError('无法载入审阅文件', {message_zh: err.message || String(err), detail: '文件 file: ' + file.name,
                                                     doc: 'export#review-file', doc_label_zh: '审阅文件的说明'});
          return null;
        }
        var box = document.getElementById('review-file-msg');
        if (box) {
          U.clear(box);
          box.appendChild(h('div', {class: 'notice ok'}, '已载入「' + file.name + '」：' + res.decisions + ' 条结论、' + res.notes + ' 条标注' +
            (res.pins ? '、' + res.pins + ' 张对比谱图' : '') +
            (res.unmatched ? '，另有 ' + res.unmatched + ' 项未对应到物种' : '') + '。'));
          res.warnings_zh.forEach(function (w) { box.appendChild(h('div', {class: 'notice warn'}, w)); });
        }
        LCMS.ui.shell.toast('已载入审阅文件：' + res.decisions + ' 条结论', 'ok');
        return res;
      });
    });
  }

  function exportKind(kind, btn) {
    if (!LCMS.api || !LCMS.api.exportFile) return Promise.resolve(null);
    if (!S.bundle) { LCMS.ui.shell.toast('请先处理数据', 'warn'); return Promise.resolve(null); }
    if (btn) { btn.classList.add('busy'); btn.disabled = true; }
    var msg = document.getElementById('export-msg');
    if (msg) U.clear(msg);
    S.flushAutosave();
    var t0 = Date.now();
    return LCMS.api.exportFile(kind, {review: JSON.parse(S.serialise()), options: currentOptions()}).then(function (f) {
      if (!f || !f.bytes) throw {code: 'E_PY', message_zh: '导出没有返回文件'};
      return save(f.bytes, f.filename, f.mime).then(function (r) {
        if (wasCancelled(r)) return null;
        if (msg) msg.appendChild(h('div', {class: 'notice ok'}, '已导出「' + f.filename + '」（' + sizeText(f.bytes.length || f.bytes.size || 0) + '，' + U.fmt((Date.now() - t0) / 1000, '.1f') + ' 秒）'));
        var unk = (kind === 'docx' || kind === 'pdf') && TPL ? TPL.unknownPlaceholders(opts.title) : [];
        if (msg && unk.length) {
          msg.appendChild(h('div', {class: 'notice warn', id: 'export-tpl-unknown'}, '报告中有未知的占位符，按原文写出：' +
            unk.map(function (u) { return '{' + u + '}'; }).join('、') + '。请检查报告模板或报告标题。'));
        }
        LCMS.ui.shell.toast('已导出：' + f.filename, 'ok');
        return f.filename;
      });
    }).catch(function (err) {
      if (isAbort(err)) return null;
      if (msg) {
        var detail = U.errorDetail(err);
        msg.appendChild(h('div', {class: 'notice bad'}, h('strong', null, '导出失败：'), U.errorText(err),
          detail ? h('details', null, h('summary', {class: 'small'}, '详细信息（Details）'), h('pre', {class: 'mono small'}, detail)) : null));
      }
      return null;
    }).then(function (r) {
      if (btn) { btn.classList.remove('busy'); btn.disabled = false; }
      return r;
    });
  }
  function sizeText(b) {
    if (b >= 1048576) return U.fmt(b / 1048576, '.1f') + ' MB';
    return Math.max(1, Math.round(b / 1024)) + ' KB';
  }

  // -------------------------------------------------------------- preview
  var VERDICT_COUNT_ZH = {confirmed: '确认', rejected: '否决', uncertain: '存疑', unreviewed: '未审', none: '未审'};
  function preview() {
    var box = document.getElementById('export-preview');
    if (!box) return Promise.resolve(null);
    if (!S.bundle) {
      U.clear(box).appendChild(S.stale && LCMS.ui.results ? LCMS.ui.results.emptyNote() : h('p', {class: 'hint'}, '处理完成后在此预览最终结果。'));
      return Promise.resolve(null);
    }
    if (!LCMS.api || !LCMS.api.finalResults) return Promise.resolve(null);
    if (LCMS.ui.process && LCMS.ui.process.busy) { U.clear(box).appendChild(h('p', {class: 'hint'}, '正在处理，完成后预览。')); return Promise.resolve(null); }
    S.flushAutosave();   // a comment still being typed goes in first
    var my = ++previewSeq;
    var status = document.getElementById('export-preview-status');
    if (status) status.textContent = '正在计算…';
    return LCMS.api.finalResults(JSON.parse(S.serialise()), currentOptions()).then(function (res) {
      if (my !== previewSeq) return null;
      last = res;
      drawPreview(res);
      if (status) status.textContent = '已更新 ' + U.clock();
      return res;
    }, function (err) {
      if (my !== previewSeq) return null;
      U.clear(box);
      box.appendChild(h('div', {class: 'notice bad'}, '无法计算最终结果：' + U.errorText(err)));
      if (status) status.textContent = '';
      return null;
    });
  }
  var previewSoon = U.debounce(function () {
    if (LCMS.ui.shell.current === 'export') preview();
  }, 500);

  function fmtCell(key, v) {
    if (v === null || v === undefined || v === '') return '—';
    if (typeof v === 'boolean') return v ? '是' : '否';
    if (typeof v === 'number') {
      if (/percent|pct/.test(key)) return U.fmt(v, '.3f');
      if (/^mass|delta/.test(key)) return U.fmt(v, key === 'mass_mono' ? ',.4f' : /delta/.test(key) ? '+.3f' : ',.2f');
      if (/^rt/.test(key)) return U.fmt(v, '.3f');
      if (/area/.test(key)) return U.fmt(v, ',.0f');
      return Number.isInteger(v) ? String(v) : U.fmt(v, '.4f');
    }
    if (typeof v === 'object') {
      if (!Array.isArray(v)) {
        return Object.keys(v).filter(function (k) { return k !== 'base'; }).map(function (k) { return k + ' ' + (typeof v[k] === 'number' ? U.fmt(100 * v[k], '.1f') + '%' : v[k]); }).join('，');
      }
      return v.join(', ');
    }
    return String(v);
  }

  var PREVIEW_KEYS = ['species_id', 'name', 'mass', 'rt', 'percent_software', 'verdict_zh', 'charge_verdicts_zh',
                      'include_in_total_zh', 'include_source_zh', 'percent_final', 'comment', 'mark_notes_zh', 'target_match'];
  var PREVIEW_ZH = {species_id: '编号', name: '物种', mass: '质量 (Da)', rt: 'RT (min)', percent_software: '软件 %',
                    verdict_zh: '审阅结论', charge_verdicts_zh: '电荷态结论', include_in_total_zh: '计入总量',
                    include_source_zh: '计入依据', percent_final: '最终 %（按审阅结果重算）', comment: '备注',
                    mark_notes_zh: '标记备注',
                    target_match: '样品比对'};

  function drawPreview(res) {
    var box = document.getElementById('export-preview');
    if (!box) return;   // the template editor holds the page: drawn when it closes
    U.clear(box);
    if (!res) return;
    var sum = res.summary || {};
    var counts = sum.counts || {};
    var chips = h('div', {class: 'final-summary', id: 'final-summary'});
    ['confirmed', 'rejected', 'uncertain', 'unreviewed'].forEach(function (k) {
      if (counts[k] === undefined) return;
      chips.appendChild(h('span', {class: 'chip ' + (k === 'confirmed' ? 'chip-ok' : k === 'rejected' ? 'chip-bad' : k === 'uncertain' ? 'chip-info' : ''),
                               dataset: {verdict: k}}, (VERDICT_COUNT_ZH[k] || k) + ' ' + counts[k]));
    });
    if (sum.n_included !== undefined) chips.appendChild(h('span', {class: 'chip'}, '计入总量 ' + sum.n_included + ' / ' + sum.n_species));
    if (sum.sum_percent_software_included !== undefined) chips.appendChild(h('span', {class: 'chip', title: '计入总量的物种的软件原始 % 之和'}, '计入物种的软件 % 之和 ' + U.fmt(sum.sum_percent_software_included, '.2f')));
    if (sum.basis_zh) chips.appendChild(h('span', {class: 'chip'}, '含量基准：' + sum.basis_zh));
    if (sum.reviewer) chips.appendChild(h('span', {class: 'chip'}, '审阅人：' + sum.reviewer));
    box.appendChild(chips);
    var rows = res.rows || [];
    var labels = {};
    (res.columns || []).concat(res.final_columns || []).forEach(function (c) { labels[c.key] = c.zh || c.en; });
    var keys = PREVIEW_KEYS.filter(function (k) {
      if (k === 'mark_notes_zh') return rows.some(function (r) { return !!r.mark_notes_zh; });
      return k !== 'target_match' || rows.some(function (r) { return 'target_match' in r; });
    });
    var table = h('table', {class: 'grid static', id: 'final-table'},
      h('thead', null, h('tr', null, keys.map(function (k) {
        var zh = k === 'percent_final' ? (res.percent_label || PREVIEW_ZH[k]) : PREVIEW_ZH[k] || labels[k] || k;
        return h('th', {class: (k === 'percent_final' ? 'derived ' : '') + (/percent|mass|^rt$|species_id/.test(k) ? 'num' : ''),
                        title: (labels[k] || k) + (k === 'percent_final' && res.percent_rule_zh ? '\n' + res.percent_rule_zh : '')}, zh);
      }))),
      h('tbody', null, rows.map(function (r) {
        var form = r.row_kind === 'form' || r.form_row;
        return h('tr', {class: (r.verdict === 'rejected' ? 'rejected ' : '') + (form ? 'form-row' : ''), dataset: {sid: String(r.species_id)}},
          keys.map(function (k) {
            var v = r[k];
            if (k === 'species_id' && form) v = v === null || v === undefined ? '' : '(' + v + ')';
            if (k === 'name' && typeof v === 'string') v = v.trim();
            if (k === 'verdict_zh' && !form && !v) v = '未审';
            var isNum = typeof v === 'number';
            return h('td', {class: (isNum ? 'num ' : '') + (k === 'percent_final' ? 'derived' : '') + (k === 'comment' || k === 'mark_notes_zh' || k === 'name' ? ' c-name' : '')}, fmtCell(k, v));
          }));
      })));
    box.appendChild(h('div', {class: 'table-wrap', style: {maxHeight: 'calc(100vh - 330px)'}}, table));
    box.appendChild(h('p', {class: 'hint'}, h('span', {class: 'derived'}, '「' + (res.percent_label || '按审阅结果重算') + '」'),
      '：', res.percent_rule_zh || '只在计入总量的物种之间重新归一化的百分比（派生值）。软件原始百分比不变，也一并导出。'));
  }

  function unreviewedNote() {
    var el = document.getElementById('export-unreviewed');
    if (!el) return;
    U.clear(el);
    if (!S.bundle) return;
    var c = LCMS.ui.filters.apply(null, S.defaultFilters()).counts;
    if (!c.species) {
      el.appendChild(h('div', {class: 'notice info'}, '本次处理未报告任何物种。'));
    } else if (c.unreviewed) {
      var warnUn = c.warn - c.warnReviewed;
      el.appendChild(h('div', {class: 'notice warn'}, '未审 ' + c.unreviewed + ' 个物种' + (warnUn ? '（其中需关注 ' + warnUn + ' 个）' : '') + '。报告会把它们标为「未审」，不会隐藏。'));
    } else {
      el.appendChild(h('div', {class: 'notice ok'}, '全部 ' + c.species + ' 个物种都已审阅。'));
    }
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

  // -------------------------------------------------------------- drawing
  function draw() {
    if (!root) return;
    U.clear(root);
    if (TPL && TPL.editing()) {   // the template editor takes the page while it is open
      titleEd = analystEd = null;
      root.appendChild(TPL.editor());
      return;
    }
    var title = h('input', {type: 'text', id: 'exp-title', style: {width: '100%'},
                            placeholder: TPL ? TPL.title() : OLD_DEFAULT_TITLE});
    title.value = opts.title;
    titleEd = U.onText(title, function () { opts.title = title.value; keepOptions(); }, 300);
    var analyst = h('input', {type: 'text', id: 'exp-analyst', placeholder: '姓名或缩写', style: {width: '12em'}});
    analyst.value = opts.analyst || S.review.reviewer || '';
    analystEd = U.onText(analyst, function () {
      opts.analyst = analyst.value;
      if (analyst.value !== (S.review.reviewer || '')) S.setAnalyst(analyst.value);
    }, 400);
    var which = h('select', {id: 'exp-species'},
      h('option', {value: 'default'}, '已审、需关注和含量前 20 的物种（默认）'), h('option', {value: 'all'}, '全部物种'),
      h('option', {value: 'confirmed'}, '只含已确认的物种'), h('option', {value: 'included'}, '只含计入总量的物种'),
      h('option', {value: 'none'}, '不要逐物种页'));
    which.value = opts.species;
    which.addEventListener('change', function () { opts.species = which.value; keepOptions(); previewSoon(); });
    var figs = h('input', {type: 'checkbox', id: 'exp-figures'});
    figs.checked = opts.figures;
    figs.addEventListener('change', function () { opts.figures = figs.checked; keepOptions(); });

    var left = h('div', null,
      h('section', {class: 'card'}, h('h2', null, '报告选项'),
        // the title box takes the whole width: its "?" stays beside the label
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '报告标题', helpBtn('exp-title', '报告标题', {target: title})), title),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '分析人员'), analyst, helpBtn('exp-analyst', '分析人员')),
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '逐物种页'), which, helpBtn('exp-species', '逐物种页')),
        // the switch and its "?" stay on one line where the field wraps
        h('div', {class: 'field'}, h('span', {class: 'lbl'}, '图'), h('span', {class: 'q-keep'},
          h('label', {class: 'switch'}, figs, h('span', {class: 'track'}), '在 Word / PDF 报告中包含图'),
          helpBtn('exp-figures', '在 Word / PDF 报告中包含图'))),
        h('div', {id: 'export-unreviewed'})),
      TPL ? TPL.card() : null,
      h('section', {class: 'card help-target'}, headRow(h('h2', null, '导出文件'), helpBtn('export-files', '导出文件')),
        h('div', {class: 'export-buttons', id: 'export-buttons'}, EXPORTS.map(function (x) {
          var b = h('button', {type: 'button', class: x.primary ? 'primary' : '', id: 'exp-' + x.kind, dataset: {kind: x.kind}}, x.zh, h('span', {class: 'sub'}, x.sub));
          b.disabled = !S.bundle;
          b.addEventListener('click', function () { exportKind(x.kind, b); });
          return b;
        })),
        S.stale ? h('div', {class: 'notice warn', id: 'export-stale'}, S.stale.reason_zh) : null,
        h('div', {id: 'export-msg'}),
        h('p', {class: 'hint'}, '图片：「审阅」和「自由浏览」中的每张图都有「保存图片」（SVG 或 PNG）和「导出数据」（CSV）。')),
      reviewCard());

    var right = h('section', {class: 'card'},
      h('h2', null, '最终结果预览 ', h('span', {class: 'muted small', id: 'export-preview-status'})),
      h('div', {class: 'row', style: {marginBottom: '6px'}}, (function () {
        var b = h('button', {type: 'button', class: 'small', id: 'exp-refresh'}, '刷新预览');
        b.addEventListener('click', preview);
        return b;
      })(), h('span', {class: 'hint'}, '软件数值不变；审阅结论、备注和「计入总量」随审阅更新。')),
      h('div', {id: 'export-preview'}, h('p', {class: 'hint'}, S.bundle ? '正在准备…' : '处理完成后在此预览最终结果。')));

    root.appendChild(h('div', {class: 'export-grid'}, left, right));
    unreviewedNote();
  }

  /** Review entries no species of the result matches (review.unmatched): they are kept in the
   *  review file and listed apart in the reports, never exported with a species. */
  function matchNote() {
    var n = (S.review.unmatched || []).length;
    if (!S.bundle || !n) return null;
    return h('div', {class: 'notice warn'}, n + ' 项审阅结论或标注未能对应到本次结果中的物种（结果中没有质量和保留时间与审阅时相符的物种）。' +
      '导出的报告会单独列出它们，不计入任何物种；可在「结果」页把它们对应到正确的物种或删除。');
  }
  function redrawMatchNote() {
    var el = document.getElementById('export-review-match');
    if (!el) return;
    U.clear(el);
    var n = matchNote();
    if (n) el.appendChild(n);
  }

  function reviewCard() {
    var saveBtn = h('button', {type: 'button', class: 'primary', id: 'btn-save-review', title: 'Ctrl+S'}, '保存审阅文件');
    saveBtn.addEventListener('click', saveReview);
    var inp = h('input', {type: 'file', accept: '.json,application/json', id: 'file-review', style: {display: 'none'}});
    inp.addEventListener('change', function () {
      var f = inp.files && inp.files[0];
      if (f) loadReviewFile(f);
      inp.value = '';
    });
    var loadBtn = h('button', {type: 'button', id: 'btn-load-review'}, '载入审阅文件…');
    loadBtn.addEventListener('click', function () { inp.click(); });
    var drafts = S.drafts();
    var draftBytes = drafts.reduce(function (a, d) { return a + d.bytes; }, 0);
    var clearDrafts = h('button', {type: 'button', class: 'small link'}, '全部清除');
    clearDrafts.addEventListener('click', function () {
      LCMS.ui.shell.ask('清除本机草稿', '删除本浏览器中保存的全部 ' + drafts.length + ' 份审阅草稿？已保存的审阅文件不受影响。', '清除', '取消').then(function (yes) {
        if (!yes) return;
        S.clearDrafts();
        draw();
      });
    });
    var newBtn = h('button', {type: 'button', class: 'small'}, '新建空白审阅');
    newBtn.addEventListener('click', function () {
      LCMS.ui.shell.ask('新建空白审阅', '清除当前运行的全部结论、标注和对比谱图（样品信息保留）？', '清除', '取消').then(function (yes) { if (yes) S.clearReview(); });
    });
    return h('section', {class: 'card help-target'}, headRow(h('h2', null, '审阅文件'), helpBtn('review-file', '审阅文件')),
      h('div', {class: 'row'}, saveBtn, loadBtn, inp, newBtn),
      h('p', {class: 'hint'}, '文件名：' + S.reviewFilename() + '。审阅文件记录结论、电荷态结论、备注、计入总量、标注、自由浏览中固定的对比谱图和样品信息，可在之后载入继续审阅。'),
      h('div', {id: 'review-file-msg'}),
      h('div', {id: 'export-review-match'}, matchNote()),
      h('p', {class: 'hint'}, U.storage.ok === false ? '浏览器存储不可用：审阅不会自动保存，请记得手动保存审阅文件。'
        : '本机草稿：' + drafts.length + ' 份（约 ' + Math.max(1, Math.round(draftBytes / 1024)) + ' KB）。同一台电脑上的其他本地网页也可能读取浏览器存储。', drafts.length ? clearDrafts : null));
  }

  function init() {
    root = document.getElementById('export-root');
    if (TPL) TPL.onChange(function () {
      if (titleEd) titleEd.flush();   // text still being typed is kept before the page is drawn again
      if (analystEd) analystEd.flush();
      draw();
      if (!TPL.editing() && last) drawPreview(last);
    });
    draw();
    bus.on('process:done', function () { draw(); previewSoon(); });
    bus.on('run:opened', draw);
    bus.on('results:cleared', function () { draw(); preview(); });
    bus.on('review:flush', function () {
      if (titleEd) titleEd.flush();
      if (analystEd) analystEd.flush();
    });
    bus.on('review:changed', function (p) {
      unreviewedNote();
      redrawMatchNote();
      if (p && (p.loaded || p.restored)) draw();
      previewSoon();
    });
    bus.on('target:match', previewSoon);
    bus.on('template:changed', function () {
      var t = document.getElementById('exp-title');
      if (t && TPL) t.placeholder = TPL.title();
    });
    bus.on('tab:show', function (p) {
      if (p && p.name === 'export') {
        var a = document.getElementById('exp-analyst');
        if (a && !a.value && S.review.reviewer) a.value = S.review.reviewer;
        unreviewedNote();
        preview();
      }
    });
  }
})();

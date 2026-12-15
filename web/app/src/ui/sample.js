/* lcmsdeconv web page: 样品信息 (the target molecule). A form for every kind of target
 * (formula; nucleic acid by sequence or base composition; peptide by sequence or amino-acid
 * composition; an expected mass). The engine computes the theoretical masses as the form is
 * filled in, and matches them against the species once a result exists. The target never changes
 * processing; it is kept in the review file and the reports. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;

  var KINDS = [
    {value: 'formula', zh: '分子式'},
    {value: 'oligo_sequence', zh: '核酸：序列'},
    {value: 'oligo_composition', zh: '核酸：碱基组成'},
    {value: 'peptide_sequence', zh: '肽段：序列'},
    {value: 'peptide_composition', zh: '肽段：氨基酸组成'},
    {value: 'mass', zh: '期望质量'}
  ];
  var AA = ['A', 'R', 'N', 'D', 'C', 'E', 'Q', 'G', 'H', 'I', 'L', 'K', 'M', 'F', 'P', 'S', 'T', 'W', 'Y', 'V'];
  var AA3 = {A: 'Ala', R: 'Arg', N: 'Asn', D: 'Asp', C: 'Cys', E: 'Glu', Q: 'Gln', G: 'Gly', H: 'His', I: 'Ile',
             L: 'Leu', K: 'Lys', M: 'Met', F: 'Phe', P: 'Pro', S: 'Ser', T: 'Thr', W: 'Trp', Y: 'Tyr', V: 'Val'};

  // ps_count '' = not given (a sequence then counts its '*'); extra_formula: a composition added
  // to the formula, oligo or peptide (a conjugate, protecting group or modification; '-' parts
  // remove atoms), sent only when filled in.
  var form = {
    kind: 'formula', name: '', formula: '', sequence: '', backbone: 'dna', composition: {}, ps_count: '',
    five_prime: 'OH', three_prime: 'OH', n_term: 'H', c_term: 'OH', disulfides: 0, mass: '', mass_kind: 'average',
    extra_formula: '', tol: '', tolUnit: 'Da'
  };
  var root = null, out = null, seq = 0, pending = false;

  /** The match tolerance of the form, as final-results options ({tol_da} or {tol_ppm}), or null. */
  S.sampleTolerance = function () {
    var tol = Number(form.tol);
    if (form.tol === '' || !isFinite(tol) || tol <= 0) return null;
    return form.tolUnit === 'ppm' ? {tol_ppm: tol} : {tol_da: tol};
  };

  var sample = LCMS.ui.sample = {
    init: function () {
      root = document.getElementById('sample-root');
      if (!root) return;
      draw();
      fromSpec(S.sample);
    },
    /** The TargetSpec of the form, or null when nothing is entered. */
    spec: function () { return toSpec(); },
    compute: function () { return compute(); }
  };

  function psGiven() {
    var t = String(form.ps_count === null || form.ps_count === undefined ? '' : form.ps_count).trim();
    if (t === '') return null;
    var n = Number(t);
    return isFinite(n) ? n : t;   // a bad entry goes to the engine, which says what is wrong
  }

  /** The form as a TargetSpec. Sequences go to the engine as typed (trimmed): its parsers read
   *  separators, three-letter codes, end groups and position numbers (ASP-ARG-VAL,
   *  H-DRVYIHPF-OH, Ac-DRVYIHPF-NH2, "1 DRVYIHPF 8", d(ACGT), A*C*G). */
  function toSpec() {
    var f = form, spec = {kind: f.kind};
    if (f.name.trim()) spec.name = f.name.trim();
    if (f.kind === 'formula') {
      if (!f.formula.trim()) return null;
      spec.formula = f.formula.replace(/\s+/g, '');
    } else if (f.kind === 'oligo_sequence' || f.kind === 'peptide_sequence') {
      var s = f.sequence.trim();
      if (!s) return null;
      spec.sequence = s;
    } else if (f.kind === 'oligo_composition' || f.kind === 'peptide_composition') {
      var letters = f.kind === 'oligo_composition' ? (f.backbone === 'rna' ? ['A', 'C', 'G', 'U'] : ['A', 'C', 'G', 'T']) : AA;
      var comp = {}, any = false;
      letters.forEach(function (k) {
        var n = Number(f.composition[k] || 0);
        if (n > 0) { comp[k] = n; any = true; }
      });
      if (!any) return null;
      spec.composition = comp;
    } else if (f.kind === 'mass') {
      if (f.mass === '' || !isFinite(Number(f.mass))) return null;
      spec.mass = Number(f.mass);
      spec.mass_kind = f.mass_kind;
    }
    if (f.kind === 'oligo_sequence' || f.kind === 'oligo_composition') {
      spec.backbone = f.backbone;
      spec.five_prime = f.five_prime;
      spec.three_prime = f.three_prime;
      var ps = psGiven();
      if (f.kind === 'oligo_composition') spec.ps_count = ps === null ? 0 : ps;
      else if (ps !== null) spec.ps_count = ps;   // checked by the engine against the '*' count
    }
    if (f.kind === 'peptide_sequence' || f.kind === 'peptide_composition') {
      spec.n_term = f.n_term;
      spec.c_term = f.c_term;
      spec.disulfides = Number(f.disulfides) || 0;
    }
    if (f.kind !== 'mass' && String(f.extra_formula || '').trim()) spec.extra_formula = String(f.extra_formula).trim();
    return spec;
  }

  function fromSpec(spec) {
    if (!spec) return;
    if (JSON.stringify(spec) === JSON.stringify(toSpec())) return;
    form.kind = spec.kind || 'formula';
    form.name = spec.name || '';
    form.formula = spec.formula || '';
    form.sequence = spec.sequence || '';
    form.backbone = spec.backbone || 'dna';
    form.composition = Object.assign({}, spec.composition || {});
    form.ps_count = spec.ps_count === undefined || spec.ps_count === null ? '' : String(spec.ps_count);
    form.five_prime = spec.five_prime || 'OH';
    form.three_prime = spec.three_prime || 'OH';
    form.n_term = spec.n_term || 'H';
    form.c_term = spec.c_term || 'OH';
    form.disulfides = spec.disulfides || 0;
    form.mass = spec.mass === undefined || spec.mass === null ? '' : String(spec.mass);
    form.mass_kind = spec.mass_kind || 'average';
    form.extra_formula = spec.extra_formula || '';
    draw();
    compute();
  }

  bus.on('sample:changed', function (p) {
    if (!root) return;
    var spec = p && p.target;
    if (!spec) {
      if (toSpec()) { resetForm(); draw(); showResult(null); }
      return;
    }
    fromSpec(spec);
  });
  bus.on('process:done', function () { if (root && toSpec()) compute(); });
  // the result was dropped (input changed): its matches go with it
  bus.on('results:cleared', function () {
    if (!root || !out) return;
    showResult(S.targetResult && JSON.stringify(S.targetResult._spec) === JSON.stringify(toSpec()) ? S.targetResult : null);
  });
  bus.on('process:error', function () { if (pending) compute(); });

  function resetForm() {
    form.name = ''; form.formula = ''; form.sequence = ''; form.composition = {}; form.ps_count = '';
    form.mass = ''; form.disulfides = 0; form.extra_formula = '';
  }

  // -------------------------------------------------------------- form
  function onEdit() {
    var spec = toSpec();
    var cur = S.sample;
    if (JSON.stringify(spec) !== JSON.stringify(cur || null)) S.setSample(spec);
    compute();
  }
  var onEditSoon = U.debounce(onEdit, 350);

  // text fields wait for an input method (pinyin) to commit before anything is computed
  function input(key, attrs) {
    var el = h('input', Object.assign({type: 'text'}, attrs || {}));
    el.value = form[key] === undefined || form[key] === null ? '' : form[key];
    U.onText(el, function () { form[key] = el.value; onEditSoon(); }, 0);
    return el;
  }
  function seqBox(attrs) {
    var ta = h('textarea', attrs);
    ta.value = form.sequence;
    U.onText(ta, function () { form.sequence = ta.value; onEditSoon(); seqInfo(); }, 0);
    return ta;
  }
  function select(key, options, attrs) {
    var el = h('select', attrs || null);
    options.forEach(function (o) { el.appendChild(h('option', {value: o[0]}, o[1])); });
    el.value = form[key];
    el.addEventListener('change', function () { form[key] = el.value; draw(); onEdit(); });
    return el;
  }
  function field(label, ctl, hint) {
    return h('div', {class: 'field'}, h('span', {class: 'lbl'}, label), ctl, hint ? h('span', {class: 'hint'}, hint) : null);
  }

  function draw() {
    if (!root) return;
    var focusId = document.activeElement && document.activeElement.id;
    U.clear(root);
    var kinds = h('select', {id: 'sample-kind', 'aria-label': '样品信息类型'});
    KINDS.forEach(function (k) { kinds.appendChild(h('option', {value: k.value}, k.zh)); });
    kinds.value = form.kind;
    kinds.addEventListener('change', function () { form.kind = kinds.value; draw(); onEdit(); });
    var clearBtn = h('button', {type: 'button', class: 'small'}, '清除');
    clearBtn.addEventListener('click', function () { resetForm(); draw(); S.setSample(null); showResult(null); });
    root.appendChild(h('div', {class: 'row'}, h('span', {class: 'lbl muted'}, '类型'), kinds,
      h('span', {class: 'lbl muted'}, '名称'), input('name', {id: 'sample-name', placeholder: '可选，例如 主成分', style: {width: '12em'}}),
      clearBtn));

    var k = form.kind;
    if (k === 'formula') {
      root.appendChild(field('分子式', input('formula', {id: 'sample-formula', placeholder: '例如 C10H13N5O4', class: 'seq-input', style: {maxWidth: '24em'}}),
        '中性分子的元素组成'));
    }
    if (k === 'oligo_sequence' || k === 'oligo_composition') {
      root.appendChild(h('div', {class: 'row'},
        field('骨架', select('backbone', [['dna', 'DNA'], ['rna', 'RNA']], {id: 'sample-backbone'})),
        field('5′ 端', select('five_prime', [['OH', '羟基 OH'], ['phosphate', '磷酸 phosphate']], {id: 'sample-5p'})),
        field('3′ 端', select('three_prime', [['OH', '羟基 OH'], ['phosphate', '磷酸 phosphate']], {id: 'sample-3p'}))));
    }
    if (k === 'oligo_sequence') {
      var ta = seqBox({id: 'sample-sequence', class: 'seq-input', rows: 2, placeholder: form.backbone === 'rna' ? '例如 ACGU*U*A…' : '例如 A*C*G*T*TGCA…'});
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 5′→3′'), ta));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
      var psq = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ps', class: 'narrow', placeholder: '按 *'});
      psq.value = form.ps_count;
      psq.addEventListener('input', function () { form.ps_count = psq.value; onEditSoon(); });
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, 'PS 连接数'), psq,
        h('span', {class: 'hint'}, '序列未用 * 标出硫代位置时填写；留空则按序列中的 * 计数')));
      root.appendChild(h('p', {class: 'hint'}, '两个碱基之间的 * 表示硫代磷酸酯（PS）连接；空格、连字符和下划线忽略；也可写 d(ACGT) 或 dAdCdGdT。'));
    }
    if (k === 'oligo_composition') {
      var letters = form.backbone === 'rna' ? ['A', 'C', 'G', 'U'] : ['A', 'C', 'G', 'T'];
      var grid = h('div', {class: 'sample-grid'});
      letters.forEach(function (L) { grid.appendChild(compInput(L, L)); });
      var ps = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ps', class: 'narrow'});
      ps.value = form.ps_count === '' ? 0 : form.ps_count;
      ps.addEventListener('input', function () { form.ps_count = ps.value; onEditSoon(); });
      grid.appendChild(h('label', {title: '硫代磷酸酯连接数'}, 'PS', ps));
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '碱基数'), grid));
      root.appendChild(h('p', {class: 'hint'}, 'PS = 硫代磷酸酯连接的个数（其余为磷酸二酯 PO）。'));
    }
    if (k === 'peptide_sequence' || k === 'peptide_composition') {
      root.appendChild(h('div', {class: 'row'},
        field('N 端', select('n_term', [['H', '游离 H'], ['acetyl', '乙酰化 acetyl']], {id: 'sample-nterm'})),
        field('C 端', select('c_term', [['OH', '游离酸 OH'], ['amide', '酰胺 amide']], {id: 'sample-cterm'})),
        field('二硫键', (function () {
          var d = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ss', class: 'narrow'});
          d.value = form.disulfides || 0;
          d.addEventListener('input', function () { form.disulfides = d.value; onEditSoon(); });
          return d;
        })())));
    }
    if (k === 'peptide_sequence') {
      var pt = seqBox({id: 'sample-sequence', class: 'seq-input', rows: 2, placeholder: '例如 GIVEQCCTSICSLYQLENYCN、H-Asp-Arg-Val-OH 或 Ac-DRVYIHPF-NH2'});
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 N→C'), pt));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
      root.appendChild(h('p', {class: 'hint'}, '单字母或三字母代码（三字母用连字符或空格分隔，或首字母大写连写）；序列中写出的端基 H-/Ac- 和 -OH/-NH2 会被识别；位置编号忽略。'));
    }
    if (k === 'peptide_composition') {
      var g2 = h('div', {class: 'sample-grid'});
      AA.forEach(function (L) { g2.appendChild(compInput(L, L, AA3[L])); });
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '氨基酸个数'), g2));
    }
    if (k === 'mass') {
      var m = input('mass', {id: 'sample-mass', type: 'number', step: 'any', placeholder: '例如 7012.35', style: {width: '10em'}});
      root.appendChild(h('div', {class: 'row'}, field('期望质量', h('span', {class: 'row'}, m, 'Da')),
        field('质量类型', select('mass_kind', [['average', '平均质量'], ['mono', '单同位素质量']], {id: 'sample-masskind'}))));
    }

    // extra composition (formula, nucleic acid, peptide)
    if (k !== 'mass') {
      root.appendChild(field('附加组成', input('extra_formula', {id: 'sample-extra', class: 'seq-input', placeholder: '可选，例如 C2H4O 或 -H2O', style: {maxWidth: '16em'}}),
        '可选：缀合物、保护基或序列写法表示不了的修饰，加到组成上（以 - 开头的部分减去）'));
    }

    // match tolerance
    var tol = h('input', {type: 'number', step: 'any', min: 0, id: 'sample-tol', class: 'narrow', placeholder: '默认'});
    tol.value = form.tol;
    tol.addEventListener('input', function () { form.tol = tol.value; matchSoon(); });
    var unit = h('select', {id: 'sample-tolunit', 'aria-label': '容差单位'}, h('option', {value: 'Da'}, 'Da'), h('option', {value: 'ppm'}, 'ppm'));
    unit.value = form.tolUnit;
    unit.addEventListener('change', function () { form.tolUnit = unit.value; matchSoon(); });
    root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '比对容差'), tol, unit,
      h('span', {class: 'hint'}, '与结果中物种质量比对时使用；留空用程序默认值')));

    out = h('div', {id: 'sample-result', class: 'target-result', 'aria-live': 'polite'});
    root.appendChild(out);
    showResult(S.targetResult && JSON.stringify(S.targetResult._spec) === JSON.stringify(toSpec()) ? S.targetResult : null);
    seqInfo();
    if (focusId) { var f = document.getElementById(focusId); if (f && f !== document.activeElement) f.focus(); }
  }

  function compInput(letter, label, title) {
    var el = h('input', {type: 'number', min: 0, step: 1, id: 'sample-comp-' + letter, 'aria-label': letter + ' 个数'});
    el.value = form.composition[letter] || '';
    el.addEventListener('input', function () { form.composition[letter] = el.value === '' ? 0 : Number(el.value); onEditSoon(); });
    return h('label', {title: title || ''}, h('span', {class: 'mono'}, label), el);
  }

  /** A line under the sequence: residues and PS linkages. The engine's reading where it has
   *  one for this spec, else a quick count for plain one-letter text; other notations
   *  (three-letter codes, end groups, d(…)) wait for the engine. */
  function seqInfo() {
    var el = document.getElementById('sample-seqinfo');
    if (!el) return;
    var raw = form.sequence.trim();
    if (!raw) { el.textContent = ''; return; }
    var res = S.targetResult;
    var det = res && res.ok !== false && res._spec && JSON.stringify(res._spec) === JSON.stringify(toSpec()) ? res.details || null : null;
    if (form.kind === 'oligo_sequence') {
      if (det && det.n_residues) { el.textContent = det.n_residues + ' nt · PS ' + (det.ps_count || 0) + ' 个'; return; }
      var s = raw.replace(/[\s\-_]+/g, '');
      if (!/^[A-Za-z*]+$/.test(s) || /^[dD]/.test(s)) { el.textContent = '（由引擎解析）'; return; }
      var bases = s.replace(/\*/g, '');
      var ps = (s.match(/\*/g) || []).length;
      var bad = bases.replace(form.backbone === 'rna' ? /[ACGU]/gi : /[ACGT]/gi, '');
      el.textContent = bases.length + ' nt · PS ' + ps + ' 个' + (bad ? ' · 无法识别的字符：' + Array.from(new Set(bad.split(''))).join(' ') : '');
    } else {
      if (det && det.n_residues) { el.textContent = det.n_residues + ' 个氨基酸（' + (det.sequence || '') + '）'; return; }
      var p = raw.replace(/\s+/g, '');
      if (/^[ACDEFGHIKLMNPQRSTVWYU]+$/.test(p)) el.textContent = p.length + ' 个氨基酸';
      else el.textContent = '（由引擎解析）';
    }
  }

  // -------------------------------------------------------------- engine calls
  function engineBusy() {
    return !LCMS.api || (LCMS.ui.process && LCMS.ui.process.busy);
  }
  function compute() {
    var spec = toSpec();
    if (!spec) { showResult(null); S.targetResult = null; return Promise.resolve(null); }
    if (engineBusy()) {
      pending = true;
      showMessage(LCMS.api ? '正在处理数据，处理结束后计算理论值。' : '处理引擎未加载，无法计算。');
      return Promise.resolve(null);
    }
    pending = false;
    var my = ++seq;
    showMessage('正在计算…');
    return LCMS.api.target(spec).then(function (res) {
      if (my !== seq) return null;
      if (res) res._spec = spec;
      S.targetResult = res;
      showResult(res);
      seqInfo();
      bus.emit('target:result', {spec: spec, result: res});
      if (res && res.ok !== false && S.bundle) return match(spec);
      return res;
    }, function (err) {
      if (my !== seq) return null;
      S.targetResult = null;
      showMessage(null, err);
      return null;
    });
  }
  var matchSoon = U.debounce(function () { var s = toSpec(); if (s && S.bundle) match(s); }, 350);

  function match(spec) {
    if (!S.bundle || !LCMS.api || !LCMS.api.matchTarget || engineBusy()) return Promise.resolve(null);
    var tol = Number(form.tol);
    var opts = {};
    if (form.tol !== '' && isFinite(tol) && tol > 0) opts[form.tolUnit === 'ppm' ? 'tolPpm' : 'tolDa'] = tol;
    var my = seq;
    return LCMS.api.matchTarget(spec, opts).then(function (m) {
      if (my !== seq) return null;
      S.match = m;
      showMatches(m);
      bus.emit('target:match', {match: m});
      return m;
    }, function (err) {
      showMatches(null, err);
    });
  }

  // -------------------------------------------------------------- display
  function showMessage(text, err) {
    if (!out) return;
    U.clear(out);
    out.hidden = false;
    if (err) {
      out.appendChild(h('p', {class: 'error-text'}, '无法计算：' + U.errorText(err)));
      var d = U.errorDetail(err);
      if (d) out.appendChild(h('details', null, h('summary', {class: 'small'}, '详细信息'), h('pre', {class: 'mono small'}, d)));
    } else out.appendChild(h('p', {class: 'muted'}, text));
  }

  function patternSvg(p) {
    if (!p || !p.mass || !p.mass.length) return null;
    var NS = 'http://www.w3.org/2000/svg', W = 300, H = 54;
    var lo = Math.min.apply(null, p.mass), hi = Math.max.apply(null, p.mass);
    var top = Math.max.apply(null, p.abundance) || 1;
    var pad = Math.max(0.5, (hi - lo) * 0.08);
    lo -= pad; hi += pad;
    var svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('width', W); svg.setAttribute('height', H); svg.setAttribute('class', 'pattern-svg');
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', '理论同位素分布');
    var base = document.createElementNS(NS, 'line');
    base.setAttribute('x1', 0); base.setAttribute('x2', W); base.setAttribute('y1', H - 10); base.setAttribute('y2', H - 10);
    base.setAttribute('class', 'pt-base');   // colours: app.css (.pattern-svg)
    svg.appendChild(base);
    p.mass.forEach(function (m, i) {
      var x = (m - lo) / (hi - lo) * W, y = (H - 12) * (1 - p.abundance[i] / top) + 1;
      var l = document.createElementNS(NS, 'line');
      l.setAttribute('x1', x); l.setAttribute('x2', x); l.setAttribute('y1', H - 10); l.setAttribute('y2', y);
      l.setAttribute('class', 'pt-bar'); l.setAttribute('stroke-width', 2);
      var t = document.createElementNS(NS, 'title');
      t.textContent = U.fmt(m, ',.4f') + ' Da · ' + U.fmt(100 * p.abundance[i] / top, '.1f') + ' %';
      l.appendChild(t);
      svg.appendChild(l);
    });
    [lo + pad, hi - pad].forEach(function (m, j) {
      var t = document.createElementNS(NS, 'text');
      t.setAttribute('x', j ? W - 2 : 2); t.setAttribute('y', H - 1); t.setAttribute('font-size', 9.5);
      t.setAttribute('class', 'pt-lbl'); t.setAttribute('text-anchor', j ? 'end' : 'start');
      t.textContent = U.fmt(m, ',.2f');
      svg.appendChild(t);
    });
    return svg;
  }

  function showResult(res) {
    if (!out) return;
    U.clear(out);
    if (!res) { out.hidden = true; return; }
    out.hidden = false;
    if (res.ok === false) {
      out.appendChild(h('p', {class: 'error-text'}, '无法计算理论值：'));
      out.appendChild(h('ul', {class: 'error-text'}, (res.errors_zh && res.errors_zh.length ? res.errors_zh : ['输入有误']).map(function (e) { return h('li', null, e); })));
      if (res.warnings_zh && res.warnings_zh.length) {
        out.appendChild(h('ul', {class: 'notice warn'}, res.warnings_zh.map(function (e) { return h('li', null, e); })));
      }
      return;
    }
    out.appendChild(h('div', {class: 'masses'},
      h('div', null, h('div', {class: 'k'}, '单同位素质量 mono'), h('div', {class: 'v', id: 'sample-mono'}, U.fmt(res.mono_mass, ',.4f'))),
      h('div', null, h('div', {class: 'k'}, '平均质量 average'), h('div', {class: 'v', id: 'sample-average'}, U.fmt(res.average_mass, ',.2f'))),
      h('div', null, h('div', {class: 'k'}, '最高同位素峰 most abundant'), h('div', {class: 'v'}, U.fmt(res.most_abundant_mass, ',.4f')))));
    out.appendChild(h('div', {class: 'row'},
      res.formula ? h('span', null, '分子式 ', h('span', {class: 'mono', id: 'sample-formula-out'}, res.formula)) : null,
      res.description_zh ? h('span', {class: 'muted'}, res.description_zh) : null));
    var svg = patternSvg(res.pattern);
    if (svg) out.appendChild(svg);
    var notes = (res.errors_zh || []).concat(res.warnings_zh || []);
    if (notes.length) {
      out.appendChild(h('ul', {class: 'notice warn', id: 'sample-warnings'}, notes.map(function (e) { return h('li', null, e); })));
    }
    if (res.related && res.related.length) {
      var t = h('table', {class: 'grid static related'},
        h('thead', null, h('tr', null, h('th', null, '相关形式'), h('th', {class: 'num'}, 'Δ (Da)'), h('th', {class: 'num'}, '单同位素'), h('th', {class: 'num'}, '平均'))),
        h('tbody', null, res.related.map(function (r) {
          return h('tr', null, h('td', null, r.label_zh), h('td', {class: 'num'}, U.fmt(r.delta, '+.4f')),
                   h('td', {class: 'num'}, U.fmt(r.mono_mass, ',.4f')), h('td', {class: 'num'}, U.fmt(r.average_mass, ',.2f')));
        })));
      out.appendChild(h('details', null, h('summary', {class: 'small'}, '相关形式 ' + res.related.length + ' 个（计算值，仅供比对）'), t));
    }
    out.appendChild(h('div', {id: 'sample-matches'}));
    out.appendChild(h('p', {class: 'calc-note'}, '以上为计算值，仅供比对；样品信息不改变处理结果。'));
    if (S.match && S.match.target && JSON.stringify(S.match.target.formula) === JSON.stringify(res.formula)) showMatches(S.match);
    else if (!S.bundle) {
      var mm = out.querySelector('#sample-matches');
      if (mm) mm.appendChild(h('p', {class: 'hint'}, '处理完成后，在此列出与理论值相符的物种。'));
    }
  }

  function showMatches(m, err) {
    var box = out && out.querySelector('#sample-matches');
    if (!box) return;
    U.clear(box);
    if (err) { box.appendChild(h('p', {class: 'error-text'}, '比对失败：' + U.errorText(err))); return; }
    if (!m) return;
    var list = m.matches || [];
    if (!list.length) {
      box.appendChild(h('p', {class: 'notice info'}, '结果中没有与理论值相符的物种（在所设容差内）。'));
      return;
    }
    box.appendChild(h('h4', null, '与结果比对：' + list.length + ' 个相符'));
    box.appendChild(h('ul', {class: 'matches'}, list.map(function (x) {
      var sp = S.species(x.species_id);
      var a = h('a', {href: '#review'}, '#' + x.species_id + ' ' + (sp ? U.fmt(sp.mass, ',.2f') + ' Da' : ''));
      a.addEventListener('click', function (e) {
        e.preventDefault();
        bus.emit('species:select', {species_id: x.species_id});
        LCMS.ui.shell.show('review');
      });
      return h('li', null, x.species_id === m.best ? h('span', {class: 'tmark', title: '最佳相符'}, '最佳') : null, ' ', a, ' · ',
        x.label_zh || '', ' · Δ ', U.fmt(x.delta_da, '+.3f'), ' Da (', U.fmt(x.delta_ppm, '+.1f'), ' ppm) · ',
        x.basis === 'mono' ? '单同位素' : '平均质量');
    })));
  }
})();

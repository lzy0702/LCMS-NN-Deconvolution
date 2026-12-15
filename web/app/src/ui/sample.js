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

  var form = {
    kind: 'formula', name: '', formula: '', sequence: '', backbone: 'dna', composition: {}, ps_count: 0,
    five_prime: 'OH', three_prime: 'OH', n_term: 'H', c_term: 'OH', disulfides: 0, mass: '', mass_kind: 'average',
    tol: '', tolUnit: 'Da'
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

  function toSpec() {
    var f = form, spec = {kind: f.kind};
    if (f.name.trim()) spec.name = f.name.trim();
    if (f.kind === 'formula') {
      if (!f.formula.trim()) return null;
      spec.formula = f.formula.replace(/\s+/g, '');
    } else if (f.kind === 'oligo_sequence' || f.kind === 'peptide_sequence') {
      var s = f.sequence.replace(/[\s\-]+/g, '');
      if (!s) return null;
      spec.sequence = f.kind === 'oligo_sequence' ? s.toUpperCase() : s;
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
      if (f.kind === 'oligo_composition') spec.ps_count = Number(f.ps_count) || 0;
    }
    if (f.kind === 'peptide_sequence' || f.kind === 'peptide_composition') {
      spec.n_term = f.n_term;
      spec.c_term = f.c_term;
      spec.disulfides = Number(f.disulfides) || 0;
    }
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
    form.ps_count = spec.ps_count || 0;
    form.five_prime = spec.five_prime || 'OH';
    form.three_prime = spec.three_prime || 'OH';
    form.n_term = spec.n_term || 'H';
    form.c_term = spec.c_term || 'OH';
    form.disulfides = spec.disulfides || 0;
    form.mass = spec.mass === undefined || spec.mass === null ? '' : String(spec.mass);
    form.mass_kind = spec.mass_kind || 'average';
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
  bus.on('process:error', function () { if (pending) compute(); });

  function resetForm() {
    form.name = ''; form.formula = ''; form.sequence = ''; form.composition = {}; form.ps_count = 0;
    form.mass = ''; form.disulfides = 0;
  }

  // -------------------------------------------------------------- form
  function onEdit() {
    var spec = toSpec();
    var cur = S.sample;
    if (JSON.stringify(spec) !== JSON.stringify(cur || null)) S.setSample(spec);
    compute();
  }
  var onEditSoon = U.debounce(onEdit, 350);

  function input(key, attrs) {
    var el = h('input', Object.assign({type: 'text'}, attrs || {}));
    el.value = form[key] === undefined || form[key] === null ? '' : form[key];
    el.addEventListener('input', function () { form[key] = el.value; onEditSoon(); });
    return el;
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
      var ta = h('textarea', {id: 'sample-sequence', class: 'seq-input', rows: 2, placeholder: form.backbone === 'rna' ? '例如 ACGU*U*A…' : '例如 A*C*G*T*TGCA…'});
      ta.value = form.sequence;
      ta.addEventListener('input', function () { form.sequence = ta.value; onEditSoon(); seqInfo(); });
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 5′→3′'), ta));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
      root.appendChild(h('p', {class: 'hint'}, '两个碱基之间的 * 表示硫代磷酸酯（PS）连接；空格和连字符忽略。'));
    }
    if (k === 'oligo_composition') {
      var letters = form.backbone === 'rna' ? ['A', 'C', 'G', 'U'] : ['A', 'C', 'G', 'T'];
      var grid = h('div', {class: 'sample-grid'});
      letters.forEach(function (L) { grid.appendChild(compInput(L, L)); });
      var ps = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ps', class: 'narrow'});
      ps.value = form.ps_count || 0;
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
      var pt = h('textarea', {id: 'sample-sequence', class: 'seq-input', rows: 2, placeholder: '单字母序列，例如 GIVEQCCTSICSLYQLENYCN'});
      pt.value = form.sequence;
      pt.addEventListener('input', function () { form.sequence = pt.value; onEditSoon(); seqInfo(); });
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 N→C'), pt));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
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

  function seqInfo() {
    var el = document.getElementById('sample-seqinfo');
    if (!el) return;
    var s = form.sequence.replace(/[\s\-]+/g, '');
    if (!s) { el.textContent = ''; return; }
    if (form.kind === 'oligo_sequence') {
      var bases = s.replace(/\*/g, '');
      var ps = (s.match(/\*/g) || []).length;
      var bad = bases.replace(form.backbone === 'rna' ? /[ACGU]/gi : /[ACGT]/gi, '');
      el.textContent = bases.length + ' nt · PS ' + ps + ' 个' + (bad ? ' · 无法识别的字符：' + Array.from(new Set(bad.split(''))).join(' ') : '');
    } else {
      var bad2 = s.replace(/[ACDEFGHIKLMNPQRSTVWY]/g, '');
      el.textContent = s.length + ' 个氨基酸' + (bad2 ? ' · 无法识别的字符：' + Array.from(new Set(bad2.split(''))).join(' ') : '');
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
    base.setAttribute('stroke', '#c3cad1');
    svg.appendChild(base);
    p.mass.forEach(function (m, i) {
      var x = (m - lo) / (hi - lo) * W, y = (H - 12) * (1 - p.abundance[i] / top) + 1;
      var l = document.createElementNS(NS, 'line');
      l.setAttribute('x1', x); l.setAttribute('x2', x); l.setAttribute('y1', H - 10); l.setAttribute('y2', y);
      l.setAttribute('stroke', '#0a7f88'); l.setAttribute('stroke-width', 2);
      var t = document.createElementNS(NS, 'title');
      t.textContent = U.fmt(m, ',.4f') + ' Da · ' + U.fmt(100 * p.abundance[i] / top, '.1f') + ' %';
      l.appendChild(t);
      svg.appendChild(l);
    });
    [lo + pad, hi - pad].forEach(function (m, j) {
      var t = document.createElementNS(NS, 'text');
      t.setAttribute('x', j ? W - 2 : 2); t.setAttribute('y', H - 1); t.setAttribute('font-size', 9.5);
      t.setAttribute('fill', '#5b6670'); t.setAttribute('text-anchor', j ? 'end' : 'start');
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
      out.appendChild(h('ul', {class: 'error-text'}, (res.errors_zh || ['输入有误']).map(function (e) { return h('li', null, e); })));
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
    if (res.errors_zh && res.errors_zh.length) {
      out.appendChild(h('ul', {class: 'notice warn'}, res.errors_zh.map(function (e) { return h('li', null, e); })));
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

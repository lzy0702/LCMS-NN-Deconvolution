/* lcmsdeconv web page: 样品信息 (the target molecule). A form for every kind of target
 * (formula; nucleic acid by sequence or base composition; peptide by sequence or amino-acid
 * composition; an expected mass). The engine computes the theoretical masses as the form is
 * filled in, and matches them against the species once a result exists. The target never changes
 * processing; it is kept in the review file and the reports.
 *
 * Nucleic acids: the sequence is read by the engine, either as one-letter text (A*C*G*T) or as
 * tokens (mA* fC* dMeC, GalNAc dG …). The form adds what that reading needs: what '*' stands for
 * (linkage_convention), the user's end groups (end_groups: SMILES with '*' for the oligo's terminal
 * oxygen, the formula of R, a net change, a library name, or a mass alone), the paper's mass to
 * compare with (reference_mass), and a box that reads pasted table rows (name, sequence, mass).
 * Under the sequence the engine's reading is shown: a chip per residue, the PS/PO linkage between
 * them, the end groups and a legend of the codes. The engine's messages are shown under the field
 * they concern. */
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
    {value: 'protein', zh: '蛋白：多条链（单抗、ADC）'},
    {value: 'mass', zh: '期望质量'}
  ];
  var AA = ['A', 'R', 'N', 'D', 'C', 'E', 'Q', 'G', 'H', 'I', 'L', 'K', 'M', 'F', 'P', 'S', 'T', 'W', 'Y', 'V'];
  var AA3 = {A: 'Ala', R: 'Arg', N: 'Asn', D: 'Asp', C: 'Cys', E: 'Glu', Q: 'Gln', G: 'Gly', H: 'His', I: 'Ile',
             L: 'Leu', K: 'Lys', M: 'Met', F: 'Phe', P: 'Pro', S: 'Ser', T: 'Thr', W: 'Trp', Y: 'Tyr', V: 'Val'};

  var LINKAGE = [['star_ps', '* = 硫代（PS），未标出的为磷酸二酯（PO）'],
                 ['star_po', '* = 磷酸二酯（PO），未标出的为硫代（PS）']];
  var LINK_ZH = {star_ps: '* = 硫代（PS）', star_po: '* = 磷酸二酯（PO）'};
  var MASS_KIND_ZH = {average: '平均', mono: '单同位素'};
  // the ways a user end group is defined: the engine's end_groups keys (exactly one per group)
  var END_TYPES = [
    {value: 'smiles', zh: 'SMILES', ph: '例如 *P(=O)(O)OCCCCCCN',
     hint: 'SMILES 中的 * = 寡核苷酸末端的氧（O），端基取代该羟基上的 H。例：5′-氨基 C6 写作 *P(=O)(O)OCCCCCCN。'},
    {value: 'r_formula', zh: 'R 的分子式', ph: '例如 C6H15NO3P',
     hint: 'R = 取代末端羟基上 H 的基团（R–O–寡核苷酸）的分子式。例：磷酸 H2O3P，5′-氨基 C6 为 C6H15NO3P。'},
    {value: 'net_formula', zh: '净增组成', ph: '例如 C6H14NO3P',
     hint: '端基使分子增加的组成（相对于末端为 OH），可写以 - 开头的部分表示减去。例：磷酸 HO3P。'},
    {value: 'name', zh: '库中端基', ph: '例如 amino_c6、Amino-C6、5AmMC6',
     hint: '库中端基的名称、别名或合成单代码。'},
    {value: 'mass', zh: '只给质量', ph: '例如 1631.70',
     hint: '只知道端基使分子增加的质量（Da）时填写：结果只有这一种质量，没有分子式和同位素分布。'}
  ];
  var END_TYPE = {};
  END_TYPES.forEach(function (t) { END_TYPE[t.value] = t; });
  var END_KEYS = END_TYPES.map(function (t) { return t.value; });
  var END_POS = [['five_prime', "5'", '5′'], ['three_prime', "3'", '3′']];
  var BUILTIN_END = {phosphate: {name_zh: '磷酸', net_formula: 'HO3P'}};
  // the protein kind: the engine's own defaults (chem/glycan_library.py), so that the form sends
  // only what differs from them
  var DEFAULT_GLYCAN = 'G0F';
  var GLYCO_STATES = [['glycosylated', '糖基化（按主糖型计）'], ['pngase', 'PNGase F 脱糖（Asn→Asp）'], ['none', '无糖基']];
  var PAYLOAD_KINDS = [['formula', '分子式'], ['mass', '质量 (Da)'], ['peptide', '多肽序列'], ['oligo', '核酸序列']];
  var PAYLOAD_PH = {formula: '例如 C47H62N4O13S', mass: '例如 1023.45', peptide: '例如 GFLG', oligo: '例如 dA dC dG dT'};
  var PREVIEW_MAX = 200;   // residues drawn in the preview; the legend counts them all
  var PREVIEW_HEAD = 100, PREVIEW_TAIL = 20;   // drawn of a longer sequence

  // backbone '' = not given: a sequence goes without it (the engine reads the backbone from the
  // notation), a composition counts as DNA; comp_other: residue codes and counts of a composition
  // beyond the four letters ('dMeC 4, mA 2').
  // synthesis: the peptide's protecting-group scheme ('fmoc' default, 'boc', 'unknown' = guess it
  // from the impurities found); protecting_groups: ids of further groups a process uses, beyond
  // the scheme's own (lib.protecting_groups). Both are sent for peptide kinds only.
  // transformations: list a formula target's common transformation products (+O, -2H, ...;
  // the engine's default, so only `false` is sent, as 'none'); sm_groups: ids of the protecting
  // or activating groups the target carries (lib.small_molecule_groups), sent for a formula.
  // ps_count '' = not given (a sequence then counts its '*'); extra_formula: a composition added
  // to the formula, oligo or peptide (a conjugate, protecting group or modification; '-' parts
  // remove atoms), sent only when filled in. conjugates: rows {key, id, count} of the library's
  // conjugate and linker groups (lib.conjugate_groups), sent only when a row names one.
  // end_groups: rows {key, name, type, value, mass_kind}
  // (key and an `implied` mass from a pasted table are the page's own); reference_mass '' = none.
  // chains: rows {key, name, sequence, copies, sites} of a protein target (the page's own key);
  // glycan_state glycosylated (default) | pngase | none, glycan: the glycan at every site
  // (DEFAULT_GLYCAN, the engine's own default, is not sent), glycans: the glycoforms listed
  // beside it (null = the engine's default list). payload_*: an ADC's payload, sent as
  // `payload` when its value is filled in (PAYLOAD_KINDS: a formula, a mass, or the payload's
  // own sequence); max_dar '' = the engine's default (8).
  var form = {
    kind: 'formula', name: '', formula: '', sequence: '', backbone: '', composition: {}, comp_other: '', ps_count: '',
    five_prime: 'OH', three_prime: 'OH', n_term: 'H', c_term: 'OH', disulfides: 0, mass: '', mass_kind: 'average',
    synthesis: 'fmoc', protecting_groups: [], transformations: true, sm_groups: [],
    extra_formula: '', tol: '', tolUnit: 'Da',
    chains: [], glycan_state: 'glycosylated', glycan: 'G0F', glycans: null,
    payload_kind: 'formula', payload_value: '', payload_mass_kind: 'average', payload_attach: 'cys', max_dar: '',
    linkage_convention: 'star_ps', end_groups: [], conjugates: [], reference_mass: '', reference_mass_kind: 'average'
  };
  var root = null, out = null, seq = 0, pending = false, egSeq = 0, cjSeq = 0, chSeq = 0;
  var lib = null, libState = '';          // the engine's residue and end-group library ('' | loading | ok | failed)
  var legendOpen = true;
  var pgOpen = false;                     // the box of further protecting groups, across redraws
  var glycanOpen = false, payloadOpen = false;   // the protein kind's boxes, across redraws
  // the pasted table: kept while the page is open, not saved
  var paste = {open: false, text: '', res: null, conv: null, detected: null, switched: null, used: -1, busy: false,
               err: null, msg: null, seq: 0, convSel: '', kindSel: ''};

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

  function isOligo(k) { return k === 'oligo_sequence' || k === 'oligo_composition'; }
  function starPo() { return form.kind === 'oligo_sequence' && form.linkage_convention === 'star_po'; }

  function psGiven() {
    var t = String(form.ps_count === null || form.ps_count === undefined ? '' : form.ps_count).trim();
    if (t === '') return null;
    var n = Number(t);
    return isFinite(n) ? n : t;   // a bad entry goes to the engine, which says what is wrong
  }
  /** A number typed in a text field, read as the engine and the table reader read it
   *  ('2,601.80', '1631,73', '1631.73 Da', a minus sign '−'): a number when it reads as one,
   *  else the text (the engine says what is wrong), null when empty. */
  function numberGiven(v) {
    var t = String(v === null || v === undefined ? '' : v);
    if (t.normalize) t = t.normalize('NFKC');
    t = t.replace(/[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]/g, '-').trim();
    if (t === '') return null;
    var s = t.replace(/\s*(?:Da|g\/mol)\.?$/, '').replace(/ /g, '');
    if (/^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(s)) s = s.replace(/,/g, '');
    else if (/^[+-]?\d+,\d+$/.test(s)) s = s.replace(',', '.');
    if (!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(s)) return t;
    var n = Number(s);
    return isFinite(n) ? n : t;
  }
  /** The residue codes and counts typed beyond the four letters ({code: count}); null when the
   *  text does not read as code-count pairs (it then goes to the engine as text). */
  function otherResidues(text) {
    var t = String(text || '').trim(), o = {};
    if (!t) return o;
    var rest = t.replace(/([^\s,;:=，；：、]+?)\s*[:=：]?\s*(\d+)(?=[\s,;，；、]|$)/g, function (m, code, n) {
      o[code] = (o[code] || 0) + Number(n);
      return ' ';
    });
    return /[^\s,;，；、]/.test(rest) ? null : o;
  }

  // -------------------------------------------------------------- end-group rows
  function endName(r) { return String(r.name === null || r.name === undefined ? '' : r.name).trim(); }
  function rowByName(name) {
    var lo = String(name || '').trim().toLowerCase();
    if (!lo) return null;
    for (var i = 0; i < form.end_groups.length; i++) if (endName(form.end_groups[i]).toLowerCase() === lo) return form.end_groups[i];
    return null;
  }
  /** The row a name stands for: the first row of that exact name (a later one is not sent). */
  function firstOfName(r) {
    var n = endName(r);
    for (var i = 0; i < form.end_groups.length; i++) if (endName(form.end_groups[i]) === n) return form.end_groups[i];
    return null;
  }
  function userNames() {
    var seen = {}, outNames = [];
    form.end_groups.forEach(function (r) {
      var n = endName(r);
      if (n && !seen[n]) { seen[n] = true; outNames.push(n); }
    });
    return outNames;
  }
  function addEndRow(name, type) {
    var r = {key: 'k' + (++egSeq), name: name || '', type: type || 'smiles', value: '', mass_kind: 'average'};
    form.end_groups.push(r);
    return r;
  }
  function uniqueName(base) {
    if (!rowByName(base)) return base;
    for (var i = 2; ; i++) if (!rowByName(base + '_' + i)) return base + '_' + i;
  }
  /** The end a row is chosen for in the 5′/3′ lists ('five_prime', 'three_prime') or ''. */
  function boundEnd(r) {
    var n = endName(r);
    if (!n || firstOfName(r) !== r) return '';
    if (form.kind !== 'oligo_sequence' && form.kind !== 'oligo_composition') return '';
    if (form.five_prime === n) return 'five_prime';
    if (form.three_prime === n) return 'three_prime';
    return '';
  }
  function defOf(r) {
    var d = {}, type = END_TYPE[r.type] ? r.type : 'smiles';
    if (type === 'mass') {
      var n = numberGiven(r.value);
      d.mass = n === null ? '' : n;
      d.mass_kind = r.mass_kind === 'mono' ? 'mono' : 'average';
    } else d[type] = String(r.value === null || r.value === undefined ? '' : r.value).trim();
    return d;
  }
  /** The end-group definitions as the engine's end_groups ({name: {smiles | r_formula |
   *  net_formula | name | mass (+ mass_kind)}}), or null. A row without a name, and a second row
   *  of the same name, is not sent (the form says so under the row). */
  function endGroupsSpec() {
    var o = {}, any = false;
    form.end_groups.forEach(function (r) {
      var n = endName(r);
      if (!n || Object.prototype.hasOwnProperty.call(o, n)) return;
      o[n] = defOf(r);
      any = true;
    });
    return any ? o : null;
  }
  // ------------------------------------------- the synthesis scheme and its protecting groups
  // the three schemes the engine takes, as a fallback while the library is loading
  var SCHEMES = [['fmoc', 'Fmoc/tBu（默认）'], ['boc', 'Boc/Bzl'], ['unknown', '未知（由杂质推测）']];
  /** The scheme options of the selector: the library's names where it has loaded. */
  function schemeOptions() {
    var got = (lib && lib.synthesis_schemes || []);
    if (!got.length) return SCHEMES;
    return got.map(function (s) {
      return [s.id, s.name_zh + (s.default ? '（默认）' : '')];
    });
  }
  function schemeHint() {
    var got = (lib && lib.synthesis_schemes || []).filter(function (s) { return s.id === form.synthesis; })[0];
    if (got && got.note_zh) return got.note_zh + '。';
    return form.synthesis === 'unknown'
      ? '同时列出两种工艺的保护基与特征副产物，比对后按命中情况推测工艺。'
      : '决定「相关产物」里列出哪一套保护基残留。';
  }
  /** The protecting groups the scheme does not list by itself, for a process that uses one. */
  function optionalGroups() {
    var want = form.synthesis === 'unknown' ? ['fmoc', 'boc'] : [form.synthesis];
    return (lib && lib.protecting_groups || []).filter(function (g) {
      return !(g.default && (want.indexOf(g.scheme) >= 0 || g.scheme === 'any'));
    });
  }
  /** The scheme selector, its hint and the protecting-group box, redrawn once the library has
   *  loaded (its names and groups replace the fallbacks). */
  function refreshPeptideBoxes() {
    if (!root || !(form.kind === 'peptide_sequence' || form.kind === 'peptide_composition')) return;
    var sel = U.$('#sample-synthesis', root);
    if (sel) {
      U.clear(sel);
      schemeOptions().forEach(function (o) { sel.appendChild(h('option', {value: o[0]}, o[1])); });
      sel.value = form.synthesis;
    }
    var hint = U.$('#sample-synthesis-hint', root);
    if (hint) U.append(U.clear(hint), schemeHint());
    var box = U.$('#sample-pg', root);
    if (box && box.parentNode) box.parentNode.replaceChild(pgBox(), box);
  }
  /** The protein's glycan selector, glycoform box and payload attachment, once the library has
   *  loaded (its glycans and attachment chemistries replace the fallbacks). */
  function refreshProteinBoxes() {
    if (!root || form.kind !== 'protein') return;
    var sel = U.$('#sample-glycan', root);
    if (sel && sel.parentNode) sel.parentNode.replaceChild(glycanSelect(), sel);
    var box = U.$('#sample-glycans', root);
    if (box && box.parentNode) {
      var fresh = glycanBox();
      fresh.open = box.open;
      box.parentNode.replaceChild(fresh, box);
    }
    var at = U.$('#sample-payload-attach', root);
    if (at) {
      U.clear(at);
      ((lib && lib.payload_attachments) || []).forEach(function (x) {
        at.appendChild(h('option', {value: x.id}, x.name_zh));
      });
      at.value = form.payload_attach;
      if (!at.value && at.options.length) at.value = at.options[0].value;
    }
  }
  /** The formula's group box once the library has arrived. */
  function refreshSmGroupBox() {
    if (!root || form.kind !== 'formula') return;
    var box = U.$('#sample-smg', root);
    if (box && box.parentNode) box.parentNode.replaceChild(smGroupBox(), box);
  }
  var smOpen = false;                     // the box of a formula's groups, across redraws
  /** A tick per protecting or activating group a formula target can carry (form.sm_groups). */
  function smGroupBox() {
    var groups = (lib && lib.small_molecule_groups) || [];
    var box = h('details', {class: 'pg-box', id: 'sample-smg'});
    box.open = smOpen;
    box.addEventListener('toggle', function () { smOpen = box.open; });
    var picked = (form.sm_groups || []).length;
    box.appendChild(h('summary', {}, '保护或活化基团' + (picked ? '（已选 ' + picked + ' 个）' : ''),
      helpBtn('sample:sm-groups', '保护或活化基团', {target: box, instance: 'list'})));
    if (!groups.length) {
      box.appendChild(h('p', {class: 'hint'}, lib ? '没有可选的基团。' : '基团列表加载中…'));
      return box;
    }
    box.appendChild(h('p', {class: 'hint'}, '目标分子带有的保护或活化基团（中间体常见）。勾选后，脱去或转化该基团的产物也列入「相关产物」；未勾选的不列出，以免仅凭质量差给出结构里没有的基团。'));
    var list = h('div', {class: 'pg-list'});
    groups.forEach(function (g) {
      var cb = h('input', {type: 'checkbox', id: 'sample-smg-' + g.id});
      cb.checked = (form.sm_groups || []).indexOf(g.id) >= 0;
      cb.addEventListener('change', function () {
        var ids = (form.sm_groups || []).filter(function (x) { return x !== g.id; });
        if (cb.checked) ids.push(g.id);
        form.sm_groups = ids;
        draw();
        onEdit();
      });
      var what = (g.products || []).map(function (x) { return x.label_zh; }).join('；');
      list.appendChild(h('label', {class: 'pg-item', title: what}, cb, h('span', {}, g.name_zh)));
    });
    box.appendChild(list);
    return box;
  }
  /** A tick per optional protecting group (ids in form.protecting_groups), in a closed box. */
  function pgBox() {
    var groups = optionalGroups();
    var box = h('details', {class: 'pg-box', id: 'sample-pg'});
    box.open = pgOpen;   // a tick redraws the form: the box stays as the reader left it
    box.addEventListener('toggle', function () { pgOpen = box.open; });
    var picked = (form.protecting_groups || []).length;
    box.appendChild(h('summary', {}, '其它保护基' + (picked ? '（已选 ' + picked + ' 个）' : ''),
      helpBtn('sample:protecting-groups', '其它保护基', {target: box, instance: 'list'})));
    if (!groups.length) {
      box.appendChild(h('p', {class: 'hint'}, lib ? '该工艺的保护基都已默认列出。' : '保护基列表加载中…'));
      return box;
    }
    box.appendChild(h('p', {class: 'hint'}, '工艺中用到、但不属于默认列表的保护基（正交保护、较早的工艺）。勾选后，它未脱尽的产物也会列入「相关产物」。'));
    var list = h('div', {class: 'pg-list'});
    groups.forEach(function (g) {
      var on = (form.protecting_groups || []).indexOf(g.id) >= 0;
      var cb = h('input', {type: 'checkbox', id: 'sample-pg-' + g.id});
      cb.checked = on;
      cb.addEventListener('change', function () {
        var ids = (form.protecting_groups || []).filter(function (x) { return x !== g.id; });
        if (cb.checked) ids.push(g.id);
        form.protecting_groups = ids;
        draw();
        onEdit();
      });
      var sites = (g.residues || '').split('').map(function (c) { return AA3[c] || c; }).join('/');
      var where = [g.backbone ? '主链酰胺' : sites, g.n_term ? 'N 端' : ''].filter(Boolean).join('、');
      list.appendChild(h('label', {class: 'pg-item', title: g.basis_zh || ''}, cb,
        h('span', {}, g.name_zh + '（' + where + '，+' + U.fmt(g.delta_mono, '.4f') + ' Da）')));
    });
    box.appendChild(list);
    return box;
  }

  // ------------------------------------------------- conjugate and linker groups (conjugates)
  /** The compound classes of the current kind, to pick the conjugate groups it may carry. */
  function conjClasses(kind) {
    if (kind === 'peptide_sequence' || kind === 'peptide_composition' || kind === 'protein') return ['peptide'];
    if (isOligo(kind)) return ['dna', 'rna', 'ps_dna', 'ps_rna'];
    return [];
  }
  function hasConj(kind) { return conjClasses(kind).length > 0; }
  /** The library's conjugate groups this kind may carry (empty while the library is loading). */
  function libGroups() {
    var cls = conjClasses(form.kind);
    return (lib && lib.conjugate_groups || []).filter(function (g) {
      return (g.classes || []).some(function (c) { return cls.indexOf(c) >= 0; });
    });
  }
  function libGroup(id) {
    return (lib && lib.conjugate_groups || []).filter(function (g) { return g.id === id; })[0] || null;
  }
  /** The conjugates as the engine reads them ([{id, count}]), or null where no row names one. */
  function conjSpec() {
    var out = [];
    form.conjugates.forEach(function (r) {
      var n = Math.max(1, Math.round(Number(r.count) || 1));
      if (r.id) out.push({id: r.id, count: n});
    });
    return out.length ? out : null;
  }
  function conjRowsFromSpec(cj) {
    // the engine also takes one group on its own ('mc' or {id: 'mc'}), as a spec from a file may
    if (typeof cj === 'string' || (cj && typeof cj === 'object' && !Array.isArray(cj))) cj = [cj];
    if (!Array.isArray(cj)) return [];
    return cj.map(function (c) {
      var o = c && typeof c === 'object' ? c : {id: c};
      return {key: 'c' + (++cjSeq), id: String(o.id || ''),
              count: o.count === undefined || o.count === null ? 1 : Number(o.count) || 1};
    }).filter(function (r) { return r.id; });
  }
  function addConjRow(id) {
    var r = {key: 'c' + (++cjSeq), id: id || '', count: 1};
    form.conjugates.push(r);
    return r;
  }
  /** One row: which group, how many of it, and a button that drops the row. */
  function conjRow(r) {
    var id = 'sample-cj-' + r.key;
    var sel = h('select', {id: id, 'aria-label': '缀合物或连接臂', 'data-cj': r.key});
    fillConjSelect(sel, r);
    sel.addEventListener('change', function () { r.id = sel.value; draw(); onEdit(); });
    var n = h('input', {type: 'number', min: 1, step: 1, class: 'narrow', id: id + '-n', 'aria-label': '个数'});
    n.value = String(r.count);
    n.addEventListener('input', function () { r.count = n.value === '' ? 1 : Number(n.value); onEditSoon(); });
    var del = h('button', {type: 'button', class: 'small', 'aria-label': '删除这一行'}, '删除');
    del.addEventListener('click', function () {
      form.conjugates = form.conjugates.filter(function (x) { return x !== r; });
      draw();
      onEdit();
    });
    var g = libGroup(r.id);
    return h('div', {class: 'eg-row', 'data-cj-row': r.key},
             h('div', {class: 'row'}, sel, h('span', {class: 'muted'}, '×'), n, del),
             g ? h('div', {class: 'hint'}, g.delta_formula + '，单同位素 ' + U.fmt(g.delta_mono, ',.4f') + ' Da'
                            + (g.note_zh ? '；' + g.note_zh : '')) : null);
  }
  function fillConjSelect(sel, r) {
    U.clear(sel);
    sel.appendChild(h('option', {value: ''}, libGroups().length ? '请选择…' : '（修饰库未载入）'));
    libGroups().forEach(function (g) { sel.appendChild(h('option', {value: g.id}, g.name_zh)); });
    if (r.id && !libGroup(r.id)) sel.appendChild(h('option', {value: r.id}, r.id));
    sel.value = r.id || '';
  }
  /** After the library arrived: the rows' options, without rebuilding the form. */
  function refreshConjSelects() {
    if (!root) return;
    form.conjugates.forEach(function (r) {
      var sel = U.$('select[data-cj="' + r.key + '"]', root);
      if (sel) fillConjSelect(sel, r);
    });
  }

  // ----------------------------------------------------------- protein: chains and payload
  function addChainRow(name) {
    var r = {key: 'c' + (++chSeq), name: name || '', sequence: '', copies: '', sites: ''};
    form.chains.push(r);
    return r;
  }

  /** The chains as the engine takes them, or null when no chain has a sequence. */
  function chainsSpec() {
    var out = [];
    form.chains.forEach(function (r) {
      var seq = String(r.sequence || '').trim();
      if (!seq) return;
      var c = {sequence: seq};
      var name = String(r.name || '').trim();
      if (name) c.name = name;
      var copies = Number(r.copies);
      if (r.copies !== '' && isFinite(copies) && copies > 1) c.copies = Math.round(copies);
      var sites = Number(r.sites);
      if (r.sites !== '' && isFinite(sites) && sites > 0) c.glycan_sites = Math.round(sites);
      out.push(c);
    });
    return out.length ? out : null;
  }

  function chainRowsFromSpec(chains) {
    if (!Array.isArray(chains)) return form.kind === 'protein' ? form.chains : [];
    return chains.map(function (c) {
      var o = typeof c === 'string' ? {sequence: c} : (c || {});
      return {key: 'c' + (++chSeq), name: o.name === undefined || o.name === null ? '' : String(o.name),
              sequence: o.sequence === undefined || o.sequence === null ? '' : String(o.sequence),
              copies: o.copies === undefined || o.copies === null ? '' : String(o.copies),
              sites: o.glycan_sites === undefined || o.glycan_sites === null ? '' : String(o.glycan_sites)};
    });
  }

  /** The ADC payload as the engine takes it, or null when nothing is filled in. */
  function payloadSpec() {
    var f = form, v = String(f.payload_value || '').trim();
    if (!v) return null;
    var p = {};
    if (f.payload_kind === 'mass') {
      var m = Number(v);
      if (!isFinite(m)) return null;
      p.mass = m;
      p.mass_kind = f.payload_mass_kind === 'mono' ? 'mono' : 'average';
    } else if (f.payload_kind === 'peptide') {
      p.spec = {kind: 'peptide_sequence', sequence: v};
    } else if (f.payload_kind === 'oligo') {
      p.spec = {kind: 'oligo_sequence', sequence: v};
    } else {
      p.formula = v.replace(/\s+/g, '');
    }
    p.attach = f.payload_attach || 'cys';
    var n = Number(f.max_dar);
    if (f.max_dar !== '' && isFinite(n) && n > 0) p.max_dar = Math.round(n);
    return p;
  }

  function payloadFromSpec(p) {
    if (!p || typeof p !== 'object') { form.payload_value = ''; return; }
    form.payload_attach = p.attach ? String(p.attach) : 'cys';
    form.max_dar = p.max_dar === undefined || p.max_dar === null ? '' : String(p.max_dar);
    if (p.formula) { form.payload_kind = 'formula'; form.payload_value = String(p.formula); return; }
    if (p.mass !== undefined && p.mass !== null && p.mass !== '') {
      form.payload_kind = 'mass';
      form.payload_value = String(p.mass);
      form.payload_mass_kind = p.mass_kind === 'mono' ? 'mono' : 'average';
      return;
    }
    var sub = p.spec;
    if (sub && typeof sub === 'object' && sub.sequence) {
      form.payload_kind = String(sub.kind || '').indexOf('oligo') === 0 ? 'oligo' : 'peptide';
      form.payload_value = String(sub.sequence);
      return;
    }
    form.payload_value = '';
  }

  /** The glycans the library lists, grouped by class, as the selects and the box show them. */
  function glycanList() { return (lib && lib.glycans) || []; }
  function glycanDefaults() {
    var d = (lib && lib.glycan_defaults) || {};
    return Array.isArray(d.glycans) && d.glycans.length ? d.glycans
      : glycanList().filter(function (g) { return g['default']; }).map(function (g) { return g.id; });
  }
  /** The glycoforms listed beside the target: the user's choice, else the library's default. */
  function glycansChosen() { return form.glycans || glycanDefaults(); }

  function chainRow(r) {
    var id = 'sample-ch-' + r.key;
    var name = h('input', {type: 'text', id: id + '-name', class: 'ch-name', 'aria-label': '链名称',
                           placeholder: '名称，如 重链', spellcheck: 'false', autocomplete: 'off'});
    name.value = r.name;
    U.onText(name, function () { r.name = name.value; onEditSoon(); }, 0);
    var copies = h('input', {type: 'number', min: 1, step: 1, id: id + '-copies', class: 'narrow ch-copies',
                             'aria-label': '份数', placeholder: '1'});
    copies.value = r.copies;
    copies.addEventListener('input', function () { r.copies = copies.value; onEditSoon(); });
    var sites = h('input', {type: 'number', min: 0, step: 1, id: id + '-sites', class: 'narrow ch-sites',
                            'aria-label': '糖基化位点数', placeholder: '0'});
    sites.value = r.sites;
    sites.addEventListener('input', function () { r.sites = sites.value; onEditSoon(); });
    var seq = h('textarea', {id: id + '-seq', class: 'ch-seq seq-input', rows: 2, spellcheck: 'false',
                             'aria-label': '链序列 N→C', placeholder: '例如 EVQLVESGGGLVQPGG…'});
    seq.value = r.sequence;
    U.onText(seq, function () { r.sequence = seq.value; onEditSoon(); }, 0);
    var del = h('button', {type: 'button', class: 'link small', id: id + '-del'}, '删除');
    del.addEventListener('click', function () {
      form.chains = form.chains.filter(function (x) { return x !== r; });
      draw();
      onEdit();
    });
    return h('div', {class: 'ch-row', 'data-key': r.key},
      h('div', {class: 'row'}, h('span', {class: 'lbl muted'}, '名称'), name,
        h('span', {class: 'lbl muted'}, '份数'), copies,
        h('span', {class: 'lbl muted'}, '糖基化位点'), sites, del),
      seq);
  }

  function glycanSelect() {
    var sel = h('select', {id: 'sample-glycan', 'aria-label': '主糖型'});
    var kinds = (lib && lib.glycan_kinds) || [];
    var list = glycanList();
    if (!list.length) sel.appendChild(h('option', {value: form.glycan}, form.glycan));
    kinds.forEach(function (kd) {
      var own = list.filter(function (g) { return g.kind === kd.id; });
      if (!own.length) return;
      var grp = h('optgroup', {label: kd.name_zh});
      own.forEach(function (g) { grp.appendChild(h('option', {value: g.id}, g.name_zh)); });
      sel.appendChild(grp);
    });
    sel.value = form.glycan;
    if (!sel.value && list.length) sel.value = list[0].id;
    sel.addEventListener('change', function () { form.glycan = sel.value; draw(); onEdit(); });
    return sel;
  }

  function glycanBox() {
    var box = h('details', {id: 'sample-glycans', class: 'paste-box'});
    if (glycanOpen) box.open = true;
    box.addEventListener('toggle', function () { glycanOpen = box.open; });
    var chosen = glycansChosen();
    box.appendChild(h('summary', null, '列出的糖型（' + chosen.length + ' 种）'));
    var list = glycanList();
    if (!list.length) {
      box.appendChild(h('p', {class: 'hint'}, libState === 'failed' ? '糖型库未能载入。' : '正在载入糖型库…'));
      return box;
    }
    box.appendChild(h('p', {class: 'hint'}, '勾选的糖型两两组合后列在「相关形式」中（位点多于 4 个时只列同一糖型的组合）。'));
    var grid = h('div', {class: 'pg-list'});
    list.forEach(function (g) {
      var cb = h('input', {type: 'checkbox', id: 'sample-gl-' + g.id});
      cb.checked = chosen.indexOf(g.id) >= 0;
      cb.addEventListener('change', function () {
        var ids = glycansChosen().filter(function (x) { return x !== g.id; });
        if (cb.checked) ids = ids.concat([g.id]);
        form.glycans = ids;
        draw();
        onEdit();
      });
      grid.appendChild(h('label', {class: 'pg-item'}, cb,
        h('span', {}, g.name_zh + '（平均 +' + U.fmt(g.average, ',.2f') + ' Da）'),
        g.note_zh ? h('span', {class: 'hint'}, g.note_zh) : null));
    });
    box.appendChild(grid);
    return box;
  }

  function payloadBox() {
    var box = h('details', {id: 'sample-payload', class: 'paste-box'});
    if (payloadOpen || String(form.payload_value || '').trim()) box.open = true;
    box.addEventListener('toggle', function () { payloadOpen = box.open; });
    box.appendChild(h('summary', null, '载荷（抗体偶联药物，ADC）'));
    var kindSel = select('payload_kind', PAYLOAD_KINDS, {id: 'sample-payload-kind', 'aria-label': '载荷的给出方式'});
    var value = input('payload_value', {id: 'sample-payload-value', class: 'seq-input',
                                        'aria-label': '载荷', placeholder: PAYLOAD_PH[form.payload_kind] || '',
                                        inputmode: form.payload_kind === 'mass' ? 'decimal' : null,
                                        style: {maxWidth: '22em'}});
    var row = h('div', {class: 'row'}, h('span', {class: 'lbl muted'}, '载荷'), kindSel, value);
    if (form.payload_kind === 'mass') {
      row.appendChild(select('payload_mass_kind', [['average', '平均质量'], ['mono', '单同位素质量']],
        {id: 'sample-payload-masskind', 'aria-label': '载荷质量类型'}));
    }
    box.appendChild(row);
    var attach = h('select', {id: 'sample-payload-attach', 'aria-label': '连接方式'});
    ((lib && lib.payload_attachments) || [{id: 'cys', name_zh: '半胱氨酸'}]).forEach(function (at) {
      attach.appendChild(h('option', {value: at.id}, at.name_zh));
    });
    attach.value = form.payload_attach;
    attach.addEventListener('change', function () { form.payload_attach = attach.value; draw(); onEdit(); });
    var dar = h('input', {type: 'number', min: 1, step: 1, id: 'sample-maxdar', class: 'narrow',
                          'aria-label': '最大载荷数', placeholder: '8'});
    dar.value = form.max_dar;
    dar.addEventListener('input', function () { form.max_dar = dar.value; onEditSoon(); });
    box.appendChild(h('div', {class: 'row'}, h('span', {class: 'lbl muted'}, '连接方式'), attach,
      h('span', {class: 'lbl muted'}, '最大载荷数'), dar,
      h('span', {class: 'hint'}, '目标分子为未偶联形式（DAR 0），相关形式中列出 DAR 1…n；比对后按峰面积给出平均 DAR。')));
    box.appendChild(msgBox('payload'));
    return box;
  }

  function rowsFromSpec(eg) {
    if (!eg || typeof eg !== 'object' || Array.isArray(eg)) return [];
    return Object.keys(eg).map(function (name) {
      var d = eg[name] && typeof eg[name] === 'object' ? eg[name] : {};
      var type = END_KEYS.filter(function (k) { return d[k] !== undefined && d[k] !== null; })[0] || 'smiles';
      return {key: 'k' + (++egSeq), name: name, type: type,
              value: d[type] === undefined || d[type] === null ? '' : String(d[type]),
              mass_kind: d.mass_kind === 'mono' ? 'mono' : 'average'};
    });
  }

  /** The form as a TargetSpec. Sequences go to the engine as typed (trimmed): its parsers read
   *  separators, three-letter codes, end groups and position numbers (ASP-ARG-VAL,
   *  H-DRVYIHPF-OH, Ac-DRVYIHPF-NH2, "1 DRVYIHPF 8", d(ACGT), A*C*G, mA* fC* dMeC). Keys added
   *  for nucleic acids (linkage_convention, end_groups, reference_mass) are sent only when set,
   *  so a sample saved before they existed comes back unchanged. */
  function toSpec() {
    var f = form, spec = {kind: f.kind};
    if (f.name.trim()) spec.name = f.name.trim();
    if (f.kind === 'formula') {
      if (!f.formula.trim()) return null;
      spec.formula = f.formula.replace(/\s+/g, '');
      if (!f.transformations) spec.transformations = 'none';
      var smg = (f.sm_groups || []).filter(function (id) { return !!id; });
      if (smg.length) spec.groups = smg.slice();
    } else if (f.kind === 'oligo_sequence' || f.kind === 'peptide_sequence') {
      var s = f.sequence.trim();
      if (!s) return null;
      spec.sequence = s;
    } else if (f.kind === 'oligo_composition' || f.kind === 'peptide_composition') {
      var letters = f.kind === 'oligo_composition' ? compLetters() : AA;
      var comp = {}, any = false;
      letters.forEach(function (k) {
        var n = Number(f.composition[k] || 0);
        if (n > 0) { comp[k] = n; any = true; }
      });
      var other = f.kind === 'oligo_composition' ? otherResidues(f.comp_other) : {};
      if (other === null) {
        // text the page cannot split: the engine reads it (and says what is wrong)
        spec.composition = Object.keys(comp).map(function (k) { return k + ' ' + comp[k]; })
          .concat([String(f.comp_other).trim()]).join(' ');
      } else {
        Object.keys(other).forEach(function (k) {
          if (other[k] > 0) { comp[k] = (comp[k] || 0) + other[k]; any = true; }
        });
        if (!any) return null;
        spec.composition = comp;
      }
    } else if (f.kind === 'protein') {
      var chains = chainsSpec();
      if (!chains) return null;
      spec.chains = chains;
      spec.disulfides = Number(f.disulfides) || 0;
      if (f.glycan_state !== 'glycosylated') spec.glycan_state = f.glycan_state;
      if (f.glycan && f.glycan !== DEFAULT_GLYCAN) spec.glycan = f.glycan;
      if (f.glycans && f.glycans.length) spec.glycans = f.glycans.slice();
      var pl = payloadSpec();
      if (pl) spec.payload = pl;
    } else if (f.kind === 'mass') {
      if (f.mass === '' || !isFinite(Number(f.mass))) return null;
      spec.mass = Number(f.mass);
      spec.mass_kind = f.mass_kind;
    }
    if (isOligo(f.kind)) {
      // a sequence without a chosen backbone goes without one (the engine reads the notation)
      if (f.kind === 'oligo_composition') spec.backbone = f.backbone || 'dna';
      else if (f.backbone) spec.backbone = f.backbone;
      spec.five_prime = f.five_prime;
      spec.three_prime = f.three_prime;
      var ps = psGiven();
      if (f.kind === 'oligo_composition') spec.ps_count = ps === null ? 0 : ps;
      else if (ps !== null && !starPo()) spec.ps_count = ps;   // checked by the engine against the '*' count
      if (starPo()) spec.linkage_convention = 'star_po';
      var defs = endGroupsSpec();
      if (defs) spec.end_groups = defs;
    }
    if (f.kind === 'peptide_sequence' || f.kind === 'peptide_composition') {
      spec.n_term = f.n_term;
      spec.c_term = f.c_term;
      spec.disulfides = Number(f.disulfides) || 0;
      if (f.synthesis && f.synthesis !== 'fmoc') spec.synthesis = f.synthesis;   // 'fmoc' is the engine's default
      var pgs = (f.protecting_groups || []).filter(function (id) { return !!id; });
      if (pgs.length) spec.protecting_groups = pgs.slice();
    }
    var cj = hasConj(f.kind) ? conjSpec() : null;   // the rows of a kind that cannot carry one are kept, not sent
    if (cj) spec.conjugates = cj;
    if (f.kind !== 'mass' && String(f.extra_formula || '').trim()) spec.extra_formula = String(f.extra_formula).trim();
    if (f.kind !== 'mass') {
      var ref = numberGiven(f.reference_mass);
      if (ref !== null) {
        spec.reference_mass = ref;
        spec.reference_mass_kind = f.reference_mass_kind === 'mono' ? 'mono' : 'average';
      }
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
    form.backbone = spec.backbone === 'dna' || spec.backbone === 'rna' ? spec.backbone
      : spec.kind === 'oligo_composition' ? 'dna' : '';
    form.composition = {};
    form.comp_other = '';
    if (spec.kind === 'oligo_composition' && typeof spec.composition === 'string') {
      form.comp_other = spec.composition;
    } else if (spec.kind === 'oligo_composition') {
      // the four letters in their boxes, every other code (dMeC, mA, …) in the text field
      var lt = compLetters(), others = [];
      Object.keys(spec.composition || {}).forEach(function (c) {
        if (lt.indexOf(c) >= 0) form.composition[c] = spec.composition[c];
        else others.push(c + ' ' + spec.composition[c]);
      });
      form.comp_other = others.join(', ');
    } else form.composition = Object.assign({}, spec.composition || {});
    form.ps_count = spec.ps_count === undefined || spec.ps_count === null ? '' : String(spec.ps_count);
    form.five_prime = spec.five_prime || 'OH';
    form.three_prime = spec.three_prime || 'OH';
    form.n_term = spec.n_term || 'H';
    form.c_term = spec.c_term || 'OH';
    form.disulfides = spec.disulfides || 0;
    form.synthesis = spec.synthesis === 'boc' || spec.synthesis === 'unknown' ? spec.synthesis : 'fmoc';
    form.protecting_groups = Array.isArray(spec.protecting_groups)
      ? spec.protecting_groups.map(function (id) { return String(id); }) : [];
    form.transformations = spec.transformations !== 'none';
    form.sm_groups = Array.isArray(spec.groups)
      ? spec.groups.map(function (id) { return String(id); }) : [];
    form.mass = spec.mass === undefined || spec.mass === null ? '' : String(spec.mass);
    form.mass_kind = spec.mass_kind || 'average';
    form.chains = chainRowsFromSpec(spec.chains);
    form.glycan_state = GLYCO_STATES.filter(function (o) { return o[0] === spec.glycan_state; }).length
      ? spec.glycan_state : 'glycosylated';
    form.glycan = spec.glycan ? String(spec.glycan) : DEFAULT_GLYCAN;
    form.glycans = Array.isArray(spec.glycans) && spec.glycans.length
      ? spec.glycans.map(function (g) { return String(g); }) : null;
    payloadFromSpec(spec.payload);
    form.extra_formula = spec.extra_formula || '';
    form.linkage_convention = String(spec.linkage_convention || '').toLowerCase() === 'star_po' ? 'star_po' : 'star_ps';
    form.end_groups = rowsFromSpec(spec.end_groups);
    form.conjugates = conjRowsFromSpec(spec.conjugates);
    form.reference_mass = spec.reference_mass === undefined || spec.reference_mass === null ? '' : String(spec.reference_mass);
    form.reference_mass_kind = spec.reference_mass_kind === 'mono' ? 'mono' : 'average';
    draw();
    compute();
    // a PS count beside '*' = PO is not used (the '*' give it): the stored sample says the same
    // as the form, so that exports describe what was computed
    if (form.kind === 'oligo_sequence' && form.linkage_convention === 'star_po' &&
        spec.ps_count !== undefined && spec.ps_count !== null) {
      var norm = toSpec();
      if (norm) S.setSample(norm);
    }
  }
  function compLetters() { return form.backbone === 'rna' ? ['A', 'C', 'G', 'U'] : ['A', 'C', 'G', 'T']; }

  bus.on('sample:changed', function (p) {
    if (!root) return;
    var spec = p && p.target;
    if (!spec) {
      if (toSpec()) { resetForm(); draw(); showResult(null); }
      return;
    }
    fromSpec(spec);
  });
  // process:done and process:error come while the run is still marked busy (the processing
  // view clears its flag right after): wait for that, or compute() would only say "busy"
  function whenIdle(fn) {
    if (!root) return;
    if (!engineBusy() || !LCMS.api) { fn(); return; }
    setTimeout(function () { whenIdle(fn); }, 50);
  }
  bus.on('process:done', function () {
    whenIdle(function () {
      if (isOligo(form.kind) || hasConj(form.kind)) loadLibrary();
      if (toSpec()) compute();
    });
  });
  bus.on('boot:ready', function () { if (root && (isOligo(form.kind) || hasConj(form.kind))) loadLibrary(); });
  // the result was dropped (input changed): its matches go with it
  bus.on('results:cleared', function () {
    if (!root || !out) return;
    showResult(currentResult());
  });
  bus.on('process:error', function () { whenIdle(function () { if (pending) compute(); }); });

  function resetForm() {
    form.name = ''; form.formula = ''; form.sequence = ''; form.composition = {}; form.comp_other = ''; form.ps_count = '';
    form.mass = ''; form.disulfides = 0; form.extra_formula = '';
    form.synthesis = 'fmoc'; form.protecting_groups = [];
    form.transformations = true; form.sm_groups = [];
    END_POS.forEach(function (p) { if (rowByName(form[p[0]])) form[p[0]] = 'OH'; });
    form.end_groups = []; form.conjugates = []; form.reference_mass = '';
    form.chains = []; form.glycans = null; form.payload_value = '';
  }

  /** The engine's last result when it belongs to the form as it is now, else null. */
  function currentResult() {
    var r = S.targetResult;
    return r && r._spec && JSON.stringify(r._spec) === JSON.stringify(toSpec()) ? r : null;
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
    U.onText(ta, function () {
      form.sequence = ta.value;
      if (paste.used >= 0) { paste.used = -1; renderPaste(); }
      onEditSoon();
      seqInfo();
    }, 0);
    return ta;
  }
  function select(key, options, attrs) {
    var el = h('select', attrs || null);
    options.forEach(function (o) { el.appendChild(h('option', {value: o[0]}, o[1])); });
    el.value = form[key];
    el.addEventListener('change', function () { form[key] = el.value; draw(); onEdit(); });
    return el;
  }
  /** A labelled control; `q`: its "?" (after the control, before the hint). */
  function field(label, ctl, hint, q) {
    return h('div', {class: 'field'}, h('span', {class: 'lbl'}, label), ctl, q || null, hint ? h('span', {class: 'hint'}, hint) : null);
  }
  /** Where the engine's messages about one field are shown (filled by renderMessages). */
  function msgBox(key) { return h('div', {class: 'field-msg', 'data-msg': key}); }
  function docLink(target, text) { return h('a', {href: '#', 'data-doc': target}, text); }
  // the "?" of an option (ui/helppanel.js; texts in ui/helptext.js): nothing on pages without the
  // help panel (test harness pages). opts.target: what is outlined while its text is shown
  // (default: the button's parent). opts.instance: which of several copies of one id this is
  // (an end's own row, the list, a definition row), so that after draw() the copy in the same
  // place keeps the mark and the panel. The buttons have no id, so draw() keeps the focus where
  // the form put it.
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    var o = opts || {};
    return H.trigger(id, {label: label, target: o.target || null, small: !!o.small, instance: o.instance});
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
      clearBtn, helpBtn('sample:kind', '类型、名称与清除')));

    var k = form.kind;
    if (k === 'formula') {
      root.appendChild(field('分子式', input('formula', {id: 'sample-formula', placeholder: '例如 C10H13N5O4', class: 'seq-input', style: {maxWidth: '24em'}}),
        '中性分子的元素组成', helpBtn('sample:formula', '分子式')));
      root.appendChild(msgBox('formula'));
      loadLibrary();
      var tr = h('input', {type: 'checkbox', id: 'sample-transformations'});
      tr.checked = form.transformations !== false;
      tr.addEventListener('change', function () { form.transformations = tr.checked; draw(); onEdit(); });
      root.appendChild(h('div', {class: 'row'}, h('label', {class: 'pg-item'}, tr,
        h('span', {}, '列出常见转化产物（目标分子 +O、−2H、+H2O、脱甲基、脱卤等）')),
        helpBtn('sample:transformations', '常见转化产物')));
      if (form.transformations !== false) root.appendChild(smGroupBox());
    }
    if (isOligo(k)) {
      loadLibrary();
      var bbOpts = k === 'oligo_sequence' ? [['', '自动（按序列）'], ['dna', 'DNA'], ['rna', 'RNA']] : [['dna', 'DNA'], ['rna', 'RNA']];
      var bbSel = select('backbone', bbOpts, {id: 'sample-backbone', 'aria-label': '骨架'});
      if (k !== 'oligo_sequence' && !form.backbone) bbSel.value = 'dna';
      var f5 = field('5′ 端', h('span', {class: 'row end-pick'}, endSelect('five_prime', "5'", 'sample-5p'), endNewBtn('five_prime', "5'", 'sample-5p')));
      var pick3 = h('span', {class: 'row end-pick'}, endSelect('three_prime', "3'", 'sample-3p'), endNewBtn('three_prime', "3'", 'sample-3p'));
      var f3 = field('3′ 端', pick3);
      // one "?" for both ends, right after 3′ 端's 新建… (the pick keeps room for its list's
      // longest name, which would put the "?" apart from the button after it)
      var endsQ = helpBtn('sample:ends', '5′ 端、3′ 端', {target: [f5, f3]});
      if (endsQ) pick3.appendChild(endsQ);
      root.appendChild(h('div', {class: 'row'}, field('骨架', bbSel, null, helpBtn('sample:backbone', '骨架')), f5, f3));
      if (k === 'oligo_sequence' && !form.backbone) {
        root.appendChild(h('p', {class: 'hint', id: 'sample-backbone-auto'}, '骨架“自动”：普通字母（A、C、G、T/U）的糖按序列判断，序列中有 U、Ψ、帽子、5′-三磷酸等 RNA 记号时按 RNA，否则按 DNA；需要时请明确选择。'));
      }
      END_POS.forEach(function (p) {
        var r = form.end_groups.filter(function (x) { return boundEnd(x) === p[0]; })[0];
        if (r) {
          var bound = h('div', {class: 'eg-bound'});
          bound.appendChild(h('div', {class: 'eg-bound-lbl'}, p[2] + ' 端自定义端基', helpBtn('sample:endgroups', '端基定义', {target: bound, instance: p[0]})));
          bound.appendChild(egRow(r));
          root.appendChild(bound);
        }
        root.appendChild(msgBox(p[0] === 'five_prime' ? '5p' : '3p'));
      });
      root.appendChild(endDatalist());
    }
    if (k === 'oligo_sequence') {
      root.appendChild(field('* 的含义', select('linkage_convention', LINKAGE, {id: 'sample-linkage', 'aria-label': '* 的含义'}), null,
        helpBtn('sample:linkage', '* 的含义')));
      root.appendChild(h('p', {class: 'hint'}, '多数序列写法中 * 标出硫代（PS）连接；全硫代的寡核苷酸有时只用 * 标出少数磷酸二酯（PO）连接，' +
        '表注会说明（例如一项关于模型 PS 寡核苷酸的 IP-HILIC 研究的 Table S1）。请按来源选择。'));
      root.appendChild(msgBox('linkage'));
      var ta = seqBox({id: 'sample-sequence', class: 'seq-input', rows: 2, spellcheck: 'false', 'aria-label': '序列 5′→3′',
        placeholder: form.backbone === 'rna' ? '例如 ACGU*U*A…，或 mA* fC* mG rU…' : '例如 A*C*G*T*TGCA…，或 dG dMeC dA dT…、mA* fC* dMeC…'});
      // the "?" of a full-width box sits in its label (the box takes the line below)
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 5′→3′', helpBtn('sample:sequence', '序列 5′→3′', {target: ta})), ta));
      root.appendChild(msgBox('sequence'));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
      root.appendChild(h('div', {id: 'sample-seqhints'}));
      root.appendChild(h('div', {id: 'sample-seqpreview', class: 'sq-preview'}));
      if (starPo()) {
        root.appendChild(h('p', {class: 'hint', id: 'sample-ps-note'}, 'PS 连接数由序列得出：未标 * 的连接为硫代（PS）。'));
      } else {
        var psq = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ps', class: 'narrow', placeholder: '按 *', 'aria-label': 'PS 连接数'});
        psq.value = form.ps_count;
        psq.addEventListener('input', function () { form.ps_count = psq.value; onEditSoon(); });
        root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, 'PS 连接数'), psq, helpBtn('sample:ps', 'PS 连接数'),
          h('span', {class: 'hint'}, '序列未用 * 标出硫代位置时填写；留空则按序列中的 * 计数')));
        root.appendChild(msgBox('ps'));
      }
      root.appendChild(h('p', {class: 'hint'}, '可写单字母（A*C*G*T、d(ACGT)）或记号（dA dC、mA*fC、dMeC、+T、/5Phos/ 等，见',
        docLink('sample#oligo-tokens', '可用的记号'), '）；空格、连字符和下划线忽略。序列开头或末尾的端基可写名称，在下面的“端基定义”中说明。'));
    }
    if (k === 'oligo_composition') {
      var letters = compLetters();
      var grid = h('div', {class: 'sample-grid', id: 'sample-bases'});
      letters.forEach(function (L) { grid.appendChild(compInput(L, L)); });
      var ps = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ps', class: 'narrow', 'aria-label': 'PS 连接数'});
      ps.value = form.ps_count === '' ? 0 : form.ps_count;
      ps.addEventListener('input', function () { form.ps_count = ps.value; onEditSoon(); });
      grid.appendChild(h('label', {title: '硫代磷酸酯连接数'}, 'PS', ps));
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '碱基数', helpBtn('sample:composition', '碱基数', {target: grid})), grid));
      root.appendChild(field('其他残基', input('comp_other', {id: 'sample-comp-other', class: 'seq-input', spellcheck: 'false',
        placeholder: '可选，例如 dMeC 4, mA 2', 'aria-label': '其他残基及个数', style: {maxWidth: '24em'}}),
        '修饰核苷酸等，写记号和个数（记号见“可用的记号”）', helpBtn('sample:comp-other', '其他残基')));
      root.appendChild(msgBox('composition'));
      root.appendChild(msgBox('ps'));
      root.appendChild(h('p', {class: 'hint'}, 'PS = 硫代磷酸酯连接的个数（其余为磷酸二酯 PO）。'));
    }
    if (isOligo(k)) {
      var unbound = form.end_groups.filter(function (r) { return !boundEnd(r); });
      if (k === 'oligo_sequence' || unbound.length) {
        var addBtn = h('button', {type: 'button', class: 'small', id: 'sample-eg-add'}, '添加端基定义');
        addBtn.addEventListener('click', function () {
          var r = addEndRow('', 'smiles');
          draw();
          focusEg(r, 'name');
        });
        var egField = h('div', {class: 'field eg-field'});
        egField.appendChild(h('span', {class: 'lbl'}, '端基定义', helpBtn('sample:endgroups', '端基定义', {target: egField, instance: 'list'})));
        egField.appendChild(h('div', {class: 'grow'},
          h('div', {class: 'eg-list', id: 'sample-endgroups'}, unbound.map(function (r) { return egRow(r); })),
          h('div', {class: 'row'}, addBtn,
            h('span', {class: 'hint'}, '为序列中以名称写出的端基（如 GalNAc）给出结构、组成或质量；也可在“5′ 端”“3′ 端”中新建。'))));
        root.appendChild(egField);
      }
    }
    if (k === 'oligo_sequence') {
      // the box's "?" beside it (not in its summary): shown whether the box is open or not
      var pbox = pasteBox();
      root.appendChild(h('div', {class: 'paste-head'}, pbox, helpBtn('sample:paste', '从论文表格粘贴', {target: pbox})));
    }
    if (k === 'peptide_sequence' || k === 'peptide_composition') {
      var fN = field('N 端', select('n_term', [['H', '游离 H'], ['acetyl', '乙酰化 acetyl']], {id: 'sample-nterm'}));
      var fC = field('C 端', select('c_term', [['OH', '游离酸 OH'], ['amide', '酰胺 amide']], {id: 'sample-cterm'}));
      var termQ = helpBtn('sample:peptide-ends', 'N 端、C 端', {target: [fN, fC]});   // one "?" for both ends
      if (termQ) fC.appendChild(termQ);
      root.appendChild(h('div', {class: 'row'}, fN, fC,
        ssField()));
      loadLibrary();
      var fS = field('合成工艺', select('synthesis', schemeOptions(), {id: 'sample-synthesis'}));
      fS.appendChild(helpBtn('sample:synthesis', '合成工艺'));
      root.appendChild(h('div', {class: 'row'}, fS,
        h('span', {class: 'hint', id: 'sample-synthesis-hint'}, schemeHint())));
      root.appendChild(pgBox());
    }
    if (k === 'peptide_sequence') {
      var pt = seqBox({id: 'sample-sequence', class: 'seq-input', rows: 2, 'aria-label': '序列 N→C', placeholder: '例如 GIVEQCCTSICSLYQLENYCN、H-Asp-Arg-Val-OH 或 Ac-DRVYIHPF-NH2'});
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '序列 N→C', helpBtn('sample:peptide-sequence', '序列 N→C', {target: pt})), pt));
      root.appendChild(msgBox('sequence'));
      root.appendChild(h('p', {class: 'hint', id: 'sample-seqinfo'}));
      root.appendChild(h('p', {class: 'hint'}, '单字母或三字母代码（三字母用连字符或空格分隔，或首字母大写连写）；序列中写出的端基 H-/Ac- 和 -OH/-NH2 会被识别；位置编号忽略。'));
    }
    if (k === 'peptide_composition') {
      var g2 = h('div', {class: 'sample-grid', id: 'sample-aa'});
      AA.forEach(function (L) { g2.appendChild(compInput(L, L, AA3[L])); });
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '氨基酸个数', helpBtn('sample:aa-composition', '氨基酸个数', {target: g2})), g2));
      root.appendChild(msgBox('composition'));
    }
    if (k === 'protein') {
      loadLibrary();
      if (!form.chains.length) addChainRow('');
      var chAdd = h('button', {type: 'button', class: 'small', id: 'sample-chain-add'}, '添加链');
      chAdd.addEventListener('click', function () {
        var r = addChainRow('');
        draw();
        focusEl('sample-ch-' + r.key + '-seq');
        onEdit();
      });
      var chField = h('div', {class: 'field ch-field'});
      chField.appendChild(h('span', {class: 'lbl'}, '链', helpBtn('sample:chains', '链', {target: chField})));
      chField.appendChild(h('div', {class: 'grow'},
        h('div', {class: 'eg-list', id: 'sample-chains'}, form.chains.map(function (r) { return chainRow(r); })),
        h('div', {class: 'row'}, chAdd,
          h('span', {class: 'hint'}, '每种链一行：序列按 N→C，「份数」= 分子中有几条这样的链，「糖基化位点」= 每条链上的 N-糖基化位点数。完整 IgG：重链 2 份、每份 1 个位点，轻链 2 份。'))));
      root.appendChild(chField);
      root.appendChild(msgBox('chains'));
      var fGs = field('糖基化', select('glycan_state', GLYCO_STATES, {id: 'sample-glycostate', 'aria-label': '糖基化状态'}));
      var fGm = form.glycan_state === 'glycosylated' ? field('主糖型', glycanSelect()) : null;
      var glyQ = helpBtn('sample:glycan', '糖基化与主糖型', {target: fGm ? [fGs, fGm] : [fGs]});
      if (glyQ) (fGm || fGs).appendChild(glyQ);
      root.appendChild(h('div', {class: 'row'}, ssField(), fGs, fGm));
      if (form.glycan_state === 'glycosylated') {
        var gbox = glycanBox();
        root.appendChild(h('div', {class: 'paste-head'}, gbox,
          helpBtn('sample:glycan-list', '列出的糖型', {target: gbox})));
      }
      var pbox2 = payloadBox();
      root.appendChild(h('div', {class: 'paste-head'}, pbox2, helpBtn('sample:payload', '载荷（ADC）', {target: pbox2})));
    }
    if (k === 'mass') {
      var m = input('mass', {id: 'sample-mass', type: 'number', step: 'any', placeholder: '例如 7012.35', style: {width: '10em'}});
      var fm = field('期望质量', h('span', {class: 'row'}, m, 'Da'));
      var fk = field('质量类型', select('mass_kind', [['average', '平均质量'], ['mono', '单同位素质量']], {id: 'sample-masskind'}));
      var massQ = helpBtn('sample:mass', '期望质量与质量类型', {target: [fm, fk]});
      if (massQ) fk.appendChild(massQ);
      root.appendChild(h('div', {class: 'row'}, fm, fk));
      root.appendChild(msgBox('mass'));
    }

    // conjugate and linker groups (peptide, nucleic acid)
    if (hasConj(k)) {
      loadLibrary();
      var cjAdd = h('button', {type: 'button', class: 'small', id: 'sample-cj-add'}, '添加缀合物/连接臂');
      cjAdd.addEventListener('click', function () {
        var r = addConjRow('');
        draw();
        var sel = U.$('#sample-cj-' + r.key, root);
        if (sel) sel.focus();
        onEdit();
      });
      var cjField = h('div', {class: 'field cj-field'});
      cjField.appendChild(h('span', {class: 'lbl'}, '缀合物/连接臂',
        helpBtn('sample:conjugates', '缀合物/连接臂', {target: cjField})));
      cjField.appendChild(h('div', {class: 'grow'},
        h('div', {class: 'eg-list', id: 'sample-conjugates'}, form.conjugates.map(function (r) { return conjRow(r); })),
        h('div', {class: 'row'}, cjAdd,
          h('span', {class: 'hint'}, '可选：脂肪酸支链、AEEA/γ-Glu 间隔臂、马来酰亚胺连接臂、螯合剂、GalNAc 等；计入组成，并列出偶联不完全等相关物质。'))));
      root.appendChild(cjField);
      root.appendChild(msgBox('conjugates'));
    }

    // extra composition (formula, nucleic acid, peptide)
    if (k !== 'mass') {
      root.appendChild(field('附加组成', input('extra_formula', {id: 'sample-extra', class: 'seq-input', placeholder: '可选，例如 C2H4O 或 -H2O', style: {maxWidth: '16em'}}),
        '可选：缀合物、保护基或序列写法表示不了的修饰，加到组成上（以 - 开头的部分减去）', helpBtn('sample:extra', '附加组成')));
      root.appendChild(msgBox('extra'));
      // the paper's mass, compared with the computed one
      var rm = input('reference_mass', {id: 'sample-refmass', inputmode: 'decimal', placeholder: '可选', 'aria-label': '文献质量（Da）', style: {width: '8em'}});
      root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '文献质量'), rm, 'Da',
        select('reference_mass_kind', [['average', '平均质量'], ['mono', '单同位素质量']], {id: 'sample-refkind', 'aria-label': '文献质量类型'}),
        helpBtn('sample:refmass', '文献质量'), h('span', {class: 'hint'}, '可选：论文或合成单给出的质量，与计算值比较')));
      root.appendChild(msgBox('ref'));
    }

    // match tolerance
    var tol = h('input', {type: 'number', step: 'any', min: 0, id: 'sample-tol', class: 'narrow', placeholder: '默认'});
    tol.value = form.tol;
    tol.addEventListener('input', function () { form.tol = tol.value; matchSoon(); });
    var unit = h('select', {id: 'sample-tolunit', 'aria-label': '容差单位'}, h('option', {value: 'Da'}, 'Da'), h('option', {value: 'ppm'}, 'ppm'));
    unit.value = form.tolUnit;
    unit.addEventListener('change', function () { form.tolUnit = unit.value; matchSoon(); });
    root.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '比对容差'), tol, unit, helpBtn('sample:tol', '比对容差'),
      h('span', {class: 'hint'}, '与结果中物种质量比对时使用；留空用程序默认值')));

    out = h('div', {id: 'sample-result', class: 'target-result', 'aria-live': 'polite'});
    root.appendChild(out);
    showResult(currentResult());
    seqInfo();
    renderPaste();
    if (focusId) { var f = document.getElementById(focusId); if (f && f !== document.activeElement) f.focus(); }
  }
  /** Moves the focus to the element of that id (after draw() rebuilt the form). */
  function focusEl(id) {
    var el = id && document.getElementById(id);
    if (el) el.focus();
    return !!el;
  }

  /** The 二硫键 field: the whole molecule's disulfide count (peptides and proteins). */
  function ssField() {
    var d = h('input', {type: 'number', min: 0, step: 1, id: 'sample-ss', class: 'narrow'});
    d.value = form.disulfides || 0;
    d.addEventListener('input', function () { form.disulfides = d.value; onEditSoon(); });
    return field('二硫键', d, null, helpBtn('sample:disulfides', '二硫键'));
  }

  function compInput(letter, label, title) {
    var el = h('input', {type: 'number', min: 0, step: 1, id: 'sample-comp-' + letter, 'aria-label': letter + ' 个数'});
    el.value = form.composition[letter] || '';
    el.addEventListener('input', function () { form.composition[letter] = el.value === '' ? 0 : Number(el.value); onEditSoon(); });
    return h('label', {title: title || ''}, h('span', {class: 'mono'}, label), el);
  }

  // -------------------------------------------------------------- 5′/3′ ends and definitions
  /** The 5′ or 3′ list: OH, phosphate, the library's end groups for that end and the user's
   *  definitions (a new definition has its own button, so that browsing the list with the
   *  arrow keys only chooses). */
  function endSelect(key, end, id) {
    var el = h('select', {id: id, class: 'end-select', 'aria-label': (end === "5'" ? '5′' : '3′') + ' 端'});
    fillEndSelect(el, key, end);
    el.addEventListener('change', function () {
      form[key] = el.value;
      draw();
      onEdit();
    });
    return el;
  }
  function endNewBtn(key, end, id) {
    var b = h('button', {type: 'button', class: 'small end-new', id: id + '-new',
                         'aria-label': '新建' + (end === "5'" ? '5′' : '3′') + ' 端自定义端基（SMILES、分子式…）'}, '新建…');
    b.addEventListener('click', function () {
      var r = addEndRow(uniqueName(end === "5'" ? 'Mod5' : 'Mod3'), 'smiles');
      form[key] = r.name;
      draw();
      focusEg(r, 'value');
      onEdit();
    });
    return b;
  }
  function fillEndSelect(el, key, end) {
    U.clear(el);
    var cur = form[key], seen = {};
    var opt = function (parent, v, label) { seen[v] = true; parent.appendChild(h('option', {value: v}, label)); };
    opt(el, 'OH', '羟基 OH');
    opt(el, 'phosphate', '磷酸 phosphate');
    var libEnds = (lib && lib.end_groups || []).filter(function (e) {
      return e && e.id && e.id !== 'phosphate' && (e.ends || []).indexOf(end) >= 0;
    });
    if (libEnds.length) {
      var g = h('optgroup', {label: '库中端基'});
      libEnds.forEach(function (e) { opt(g, e.id, e.name_zh || e.id); });
      el.appendChild(g);
    }
    var names = userNames().filter(function (n) { return !seen[n]; });
    if (names.length) {
      var g2 = h('optgroup', {label: '自定义端基'});
      names.forEach(function (n) { opt(g2, n, n); });
      el.appendChild(g2);
    }
    // a library end typed by an alias or vendor code ('Amino-C6', '/5Phos/'): shown as its entry
    var shown = cur && !seen[cur] ? libEndOf(cur) : null;
    if (shown && seen[shown.id]) { el.value = shown.id; return; }
    if (cur && !seen[cur]) opt(el, cur, cur);   // a name the library (not loaded yet) or a saved sample gives
    el.value = cur;
  }
  function refreshEndSelects() {
    END_POS.forEach(function (p) {
      var el = document.getElementById(p[0] === 'five_prime' ? 'sample-5p' : 'sample-3p');
      if (el && el !== document.activeElement) fillEndSelect(el, p[0], p[1]);
    });
  }
  function endDatalist() {
    var dl = h('datalist', {id: 'sample-eg-lib'});
    fillDatalist(dl);
    return dl;
  }
  function fillDatalist(dl) {
    dl = dl || document.getElementById('sample-eg-lib');
    if (!dl) return;
    U.clear(dl);
    var seen = {};
    (lib && lib.end_groups || []).forEach(function (e) {
      [e.id].concat(e.aliases || [], e.vendor_codes || []).forEach(function (a) {
        if (!a || seen[a]) return;
        seen[a] = true;
        dl.appendChild(h('option', {value: a}, e.name_zh || ''));
      });
    });
  }
  function focusEg(r, part) {
    var el = document.getElementById('sample-eg-' + r.key + '-' + part);
    if (el) el.focus();
  }

  /** One end-group definition: name, how it is given, the value (and the mass kind for a mass),
   *  a hint for that way, and the engine's reading of it. */
  function egRow(r) {
    var id = 'sample-eg-' + r.key;
    var row = h('div', {class: 'eg-row', 'data-key': r.key, 'data-name': endName(r)});
    var name = h('input', {type: 'text', id: id + '-name', class: 'eg-name', 'aria-label': '端基名称', placeholder: '名称，如 GalNAc',
                           spellcheck: 'false', autocomplete: 'off'});
    name.value = r.name;
    // a rename follows into the 5′/3′ choice; an emptied name waits for the new one
    U.onText(name, function () { rename(r, name.value); row.setAttribute('data-name', endName(r)); onEditSoon(); }, 0);
    name.addEventListener('change', function () {
      rename(r, name.value);
      name.value = r.name;
      r.badName = null;
      badNameNote(r);
      row.setAttribute('data-name', endName(r));
    });
    var type = h('select', {id: id + '-type', class: 'eg-type', 'aria-label': '定义方式'});
    END_TYPES.forEach(function (t) { type.appendChild(h('option', {value: t.value}, t.zh)); });
    type.value = END_TYPE[r.type] ? r.type : 'smiles';
    type.addEventListener('change', function () { r.type = type.value; draw(); onEdit(); });
    var t = END_TYPE[type.value];
    var value = h('input', {type: 'text', id: id + '-value', class: 'eg-value' + (t.value === 'smiles' || /formula/.test(t.value) ? ' seq-input' : ''),
                            'aria-label': '端基定义（' + t.zh + '）', placeholder: t.ph, spellcheck: 'false', autocomplete: 'off',
                            inputmode: t.value === 'mass' ? 'decimal' : null, list: t.value === 'name' ? 'sample-eg-lib' : null});
    value.value = r.value;
    U.onText(value, function () { r.value = value.value; onEditSoon(); }, 0);
    var kindSel = null;
    if (t.value === 'mass') {
      kindSel = h('select', {id: id + '-kind', class: 'eg-kind', 'aria-label': '质量类型'},
        h('option', {value: 'average'}, '平均'), h('option', {value: 'mono'}, '单同位素'));
      kindSel.value = r.mass_kind === 'mono' ? 'mono' : 'average';
      kindSel.addEventListener('change', function () { r.mass_kind = kindSel.value; onEdit(); });
    }
    var del = h('button', {type: 'button', class: 'small eg-del', id: id + '-del', 'aria-label': '删除端基定义'}, '删除');
    del.addEventListener('click', function () { removeRow(r); });
    row.appendChild(h('div', {class: 'eg-line'}, name, type, value, kindSel, del));
    row.appendChild(h('div', {class: 'hint eg-hint'}, t.hint));
    var im = r.implied;
    if (im && isFinite(im.net) && (r.type === 'mass' || !String(r.value === null || r.value === undefined ? '' : r.value).trim())) {
      var kz = MASS_KIND_ZH[im.kind] || '平均';
      var use = h('button', {type: 'button', class: 'small eg-implied'},
        '采用表中推得的质量 ' + U.fmt(im.net, '.2f') + ' Da（' + kz + '，按“' + LINK_ZH[im.conv || 'star_ps'] + '”读取）');
      use.addEventListener('click', function () {
        r.type = 'mass'; r.value = im.net.toFixed(2); r.mass_kind = im.kind === 'mono' ? 'mono' : 'average';
        r.implied_used = {value: r.value, source: im.source, ref: String(form.reference_mass)};
        delete r.implied;
        draw();
        onEdit();
      });
      row.appendChild(h('div', {class: 'row'}, use, helpBtn('sample:eg-implied', '采用表中推得的质量', {instance: r.key}),
        h('span', {class: 'hint'}, im.source === 'pair'
          ? '表中第 ' + im.line + ' 行与第 ' + im.pair + ' 行的质量差（两行只差这一端基）；文献没有给出结构时可用。'
          : '由表中这一行的质量减去其余部分的计算值推得：采用后，这一行文献质量的比较不再是独立的检验。' +
            (im.zeroPs ? '这一行按当前读法没有 PS 连接，推得的值取决于 * 的含义。' : ''))));
    }
    var mb = msgBox('eg:' + r.key);
    row.appendChild(mb);
    return row;
  }
  function rename(r, text) {
    var old = endName(r), now = String(text || '').trim();
    // an emptied name is not taken (the 5′/3′ choice keeps the row); once the field is left,
    // it shows the old name again. Nor is a builtin name (OH, phosphate, p): the end would turn
    // into the builtin one without a word
    r.badName = builtinName(now) ? now : null;
    badNameNote(r);
    if (!now || r.badName) return;
    if (now === old) { r.name = text; return; }
    var wasBound = firstOfName(r) === r;
    r.name = now;
    if (old && wasBound) END_POS.forEach(function (p) { if (form[p[0]] === old) form[p[0]] = now; });
    refreshEndSelects();
  }
  function removeRow(r) {
    var n = endName(r), bound = boundEnd(r);
    var rest = form.end_groups.filter(function (x) { return x !== r && !boundEnd(x); });
    var after = rest.filter(function (x) { return form.end_groups.indexOf(x) > form.end_groups.indexOf(r); })[0] || null;
    form.end_groups = form.end_groups.filter(function (x) { return x !== r; });
    if (n && !rowByName(n)) END_POS.forEach(function (p) { if (form[p[0]] === n) form[p[0]] = 'OH'; });
    draw();
    // the focus stays in the list: the next definition, else the add button (or the end's list)
    if (bound) focusEl(bound === 'five_prime' ? 'sample-5p' : 'sample-3p');
    else if (!(after && focusEl('sample-eg-' + after.key + '-name'))) focusEl('sample-eg-add') || focusEl('sample-kind');
    onEdit();
  }
  /** The builtin end a name stands for (OH, phosphate, p), which a definition cannot take. */
  function builtinName(n) {
    var lo = String(n || '').trim().toLowerCase();
    return lo === 'oh' ? '羟基 OH' : lo === 'phosphate' || lo === 'p' ? '磷酸' : null;
  }
  /** The note under a row whose name field holds a builtin name (the rename was not taken). */
  function badNameNote(r) {
    var box = root && root.querySelector('[data-msg="eg:' + r.key + '"]');
    if (!box) return;
    var old = box.querySelector('.eg-badname');
    if (old) old.remove();
    if (r.badName) {
      box.insertBefore(h('div', {class: 'm-warn eg-badname'}, '名称 \'' + r.badName + '\' 是内置端基（' + builtinName(r.badName) +
        '）的写法，不能用作自定义端基的名称：未改名，请换一个名称。'), box.firstChild);
    }
  }
  /** A definition for a word the engine did not know (or the row of that name). */
  function defineEnd(name) {
    var r = rowByName(name) || addEndRow(name, 'smiles');
    draw();
    focusEg(r, 'value');
    onEdit();
  }

  // -------------------------------------------------------------- the engine's library
  function loadLibrary() {
    if (lib || libState === 'loading' || !LCMS.api || !LCMS.api.targetLibrary || engineBusy()) return;
    libState = 'loading';
    LCMS.api.targetLibrary().then(function (L) {
      lib = L && typeof L === 'object' && Array.isArray(L.end_groups) ? L : null;
      libState = lib ? 'ok' : 'failed';
      if (!root) return;
      refreshConjSelects();
      refreshPeptideBoxes();
      refreshProteinBoxes();
      refreshSmGroupBox();
      if (!isOligo(form.kind)) return;
      refreshEndSelects();
      fillDatalist();
      renderPreview(currentResult());
    }, function () { libState = 'failed'; });
  }
  function libResidue(letter, backbone) {
    var list = lib && lib.residues || [];
    for (var i = 0; i < list.length; i++) {
      var r = list[i];
      if (r.group === backbone && (r.backbone_aliases || []).indexOf(letter) >= 0) return r;
    }
    return null;
  }
  function libEnd(id) {
    var list = lib && lib.end_groups || [];
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }
  /** The library end group a text names (id, alias or vendor code, any case, slashes dropped). */
  function libEndOf(text) {
    var t = String(text || '').trim().replace(/^\/|\/$/g, '').toLowerCase();
    if (!t) return null;
    if (t === 'p') t = 'phosphate';
    var list = lib && lib.end_groups || [];
    for (var i = 0; i < list.length; i++) {
      var e = list[i];
      var names = [e.id].concat(e.aliases || [], e.vendor_codes || []);
      for (var j = 0; j < names.length; j++) if (String(names[j]).toLowerCase() === t) return e;
    }
    return t === 'phosphate' ? {id: 'phosphate', name_zh: BUILTIN_END.phosphate.name_zh} : null;
  }
  /** A name to type for a residue code: its first alias that reads the same in DNA and RNA
   *  ('mC' is 2'-OMe-C or 5-Me-dC, so 'oC' is shown). */
  function typeable(code) {
    var list = lib && lib.residues || [], hit = null, count = {};
    list.forEach(function (r) {
      (r.aliases || []).concat(r.backbone_aliases || []).forEach(function (a) { count[a] = (count[a] || 0) + 1; });
      if (r.code === code) hit = r;
    });
    if (!hit) return code;
    var ok = (hit.aliases || []).filter(function (a) { return a !== 'mC' && count[a] === 1; });
    return ok[0] || code;
  }

  /** A line under the sequence: residues and PS linkages. The engine's reading where it has
   *  one for this spec, else a quick count for plain one-letter text; other notations
   *  (tokens, three-letter codes, end groups, d(…)) wait for the engine. */
  function seqInfo() {
    var el = document.getElementById('sample-seqinfo');
    if (!el) return;
    var raw = form.sequence.trim();
    seqHints();
    if (!raw) { el.textContent = ''; return; }
    var res = currentResult();
    var det = res && res.ok !== false ? res.details || null : null;
    if (form.kind === 'oligo_sequence') {
      if (det && det.n_residues) { el.textContent = oligoCount(det); return; }
      var s = raw.replace(/[\s\-_]+/g, '');
      var plain = /^[A-Za-z*]+$/.test(s) && !/^[dD]/.test(s) && (s === s.toUpperCase() || /^[ACGTUacgtu*]+$/.test(s));
      if (!plain || starPo()) { el.textContent = '（由引擎解析）'; return; }
      var bases = s.replace(/\*/g, '');
      var ps = (s.match(/\*/g) || []).length;
      var bad = bases.replace(form.backbone === 'rna' ? /[ACGU]/gi : form.backbone === 'dna' ? /[ACGT]/gi : /[ACGTU]/gi, '');
      el.textContent = bases.length + ' nt · PS ' + ps + ' 个' + (bad ? ' · 无法识别的字符：' + Array.from(new Set(bad.split(''))).join(' ') : '');
    } else {
      if (det && det.n_residues) { el.textContent = det.n_residues + ' 个氨基酸（' + (det.sequence || '') + '）'; return; }
      var p = raw.replace(/\s+/g, '');
      if (/^[ACDEFGHIKLMNPQRSTVWYU]+$/.test(p)) el.textContent = p.length + ' 个氨基酸';
      else el.textContent = '（由引擎解析）';
    }
  }
  /** Hints under the sequence the engine does not give: mixed case in plain letters, and a few
   *  '*' among many linkages under '* = PS'. */
  function seqHints() {
    var box = document.getElementById('sample-seqhints');
    if (!box) return;
    U.clear(box);
    var raw = form.sequence.trim();
    if (!raw || form.kind !== 'oligo_sequence') return;
    var words = raw.split(/[\s\-_]+/).filter(Boolean);
    if (words.length && words.every(function (w) { return /^[ACGTUIacgtui*]+$/.test(w); }) && /[a-z]/.test(raw) && /[A-Z]/.test(raw)) {
      box.appendChild(h('p', {class: 'm-warn', id: 'sample-casehint'}, '序列中大小写混用：单字母写法不区分大小写，按普通核苷酸计算。' +
        '有些写法用大小写表示修饰（siRNA 中小写常表示 2′-OMe，LNA 缺口体中大写常表示 LNA）；如是这样，请把修饰核苷酸写成记号，例如 mU 或 oU（2′-OMe-U）、+A（LNA）。'));
    }
    var res = currentResult();
    var det = res && res.ok !== false ? res.details || null : null;
    var stars = (raw.match(/\*/g) || []).length;
    if (!starPo() && det && det.n_residues >= 4 && typeof det.n_linkages === 'number' && stars >= 1 && stars <= 2 &&
        psGiven() === null && det.n_linkages - (det.ps_count || 0) >= 2) {
      var b = h('button', {type: 'button', class: 'small', id: 'sample-to-starpo'}, '改为 * = 磷酸二酯（PO）');
      b.addEventListener('click', function () { form.linkage_convention = 'star_po'; draw(); onEdit(); focusEl('sample-linkage'); });
      box.appendChild(h('p', {class: 'notice info', id: 'sample-convhint'}, '序列中只有 ' + stars + ' 个 \'*\'：按当前的“* 的含义”（* = 硫代 PS），其余 ' +
        (det.n_linkages - (det.ps_count || 0)) + ' 个连接按磷酸二酯（PO）计算。如来源中 * 标出的是 PO（未标出的为 PS，表注常这样说明），请改选。 ', b));
    }
  }
  function oligoCount(det) {
    var sp = det.n_spacers || 0, ps = det.ps_count || 0;
    var t = (det.n_residues - sp) + ' nt · PS ' + ps + ' 个';
    if (typeof det.n_linkages === 'number') t += ' · PO ' + Math.max(0, det.n_linkages - ps) + ' 个';
    if (sp) t += ' · 间隔臂 ' + sp + ' 个';
    if (det.ps_positions_known === false) t += '（PS 位置未知，只给了个数）';
    return t;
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
      renderMessages(null);
      renderPreview(null);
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

  // -------------------------------------------------------------- messages by field
  /** The field an engine message is about: a key of a [data-msg] box ('sequence', '5p',
   *  'eg:<row>', 'ref', …), or '' for the list under the result. */
  function msgPlace(text) {
    var t = String(text || '');
    if (/文献质量/.test(t)) return 'ref';
    if (/（five_prime）/.test(t)) return '5p';
    if (/（three_prime）/.test(t)) return '3p';
    var m = /^(?:端基定义有误（未使用）：)?(?:自定义)?端基(?:名称)? '([^']+)'/.exec(t);
    if (m) {
      var exact = form.end_groups.filter(function (x) { return endName(x) === m[1]; })[0];
      var r = exact || rowByName(m[1]);
      if (r) return 'eg:' + (firstOfName(r) || r).key;
      if (sameEnd(form.five_prime, m[1])) return '5p';
      if (sameEnd(form.three_prime, m[1])) return '3p';
    }
    if (/相关产物|端基都只给出质量|端基定义（end_groups）|端基定义最多/.test(t)) return '';
    if (/ps_count|硫代连接数|未用 '\*' 标出硫代位置/.test(t)) return starPo() ? 'linkage' : 'ps';
    if (/连接约定/.test(t)) return 'linkage';
    if (/缀合物/.test(t)) return hasConj(form.kind) ? 'conjugates' : '';
    // a protein: the payload's own messages under its box, the glycans' among the general ones
    // (they name no field of the form), everything else (the chains and their residues) under
    // the chain rows
    if (form.kind === 'protein') {
      if (/载荷/.test(t)) return 'payload';
      if (/糖型|糖基化状态/.test(t)) return '';
      return 'chains';
    }
    if (/附加组成/.test(t)) return 'extra';
    if (/碱基组成|组成文字/.test(t)) return 'composition';
    var k = form.kind;
    if (k === 'formula') return 'formula';
    if (k === 'mass') return 'mass';
    return /_sequence$/.test(k) ? 'sequence' : 'composition';
  }
  /** Whether a 5′/3′ field value and a name in a message are the same end group (the same
   *  text, or one library entry by its id, alias or vendor code). */
  function sameEnd(v, name) {
    if (!v || v === 'OH') return false;
    if (v === name || String(v).toLowerCase() === String(name).toLowerCase()) return true;
    var a = libEndOf(v), b = libEndOf(name);
    return !!(a && b && a.id === b.id);
  }
  /** Puts the result's errors and warnings under their fields and each definition's reading
   *  under its row; returns those that belong to no field shown ({text, level}). */
  function renderMessages(res) {
    var boxes = {}, general = [];
    if (!root) return general;
    U.$$('[data-msg]', root).forEach(function (b) { U.clear(b); boxes[b.getAttribute('data-msg')] = b; });
    form.end_groups.forEach(badNameNote);
    if (!res) return general;
    var seen = {};
    var put = function (text, level) {
      var key = msgPlace(text);
      if (seen[level + '|' + text]) return;
      seen[level + '|' + text] = true;
      if (key && boxes[key]) boxes[key].appendChild(h('div', {class: 'm-' + level}, text));
      else general.push({text: text, level: level});
    };
    (res.errors_zh || []).forEach(function (t) { put(t, 'error'); });
    (res.warnings_zh || []).forEach(function (t) { put(t, 'warn'); });
    var d = res.details || {};
    var defs = d.end_group_defs || {};
    form.end_groups.forEach(function (r) {
      var box = boxes['eg:' + r.key];
      if (!box) return;
      var n = endName(r);
      if (!n) { box.appendChild(h('div', {class: 'm-warn'}, '请填写名称：序列中或“5′ 端”“3′ 端”中用这个名称引用端基。')); return; }
      if (firstOfName(r) !== r) { box.appendChild(h('div', {class: 'm-warn'}, '名称与上面的端基定义重复：此条未使用。')); return; }
      var def = defs[n];
      if (!def) return;
      var has = function (t) { return box.textContent.indexOf(t) >= 0; };
      (def.errors_zh || []).forEach(function (t) { if (!has(t)) box.appendChild(h('div', {class: 'm-error'}, t)); });
      (def.warnings_zh || []).forEach(function (t) { if (!has(t)) box.appendChild(h('div', {class: 'm-warn'}, t)); });
      if (def.ok) box.insertBefore(h('div', {class: 'm-ok'}, defText(def)), box.firstChild);
    });
    // a word the engine did not know at an end: offer to define it
    if (boxes.sequence) (d.unknown_tokens || []).forEach(function (u) {
      if ((u.where !== "5'" && u.where !== "3'") || rowByName(u.text)) return;
      var b = h('button', {type: 'button', class: 'small eg-define', 'data-name': u.text}, '定义端基 \'' + u.text + '\'…');
      b.addEventListener('click', function () { defineEnd(u.text); });
      boxes.sequence.appendChild(h('div', {class: 'm-act'}, b));
    });
    return general;
  }
  function defText(def) {
    var t;
    if (def.mass_only) {
      var mk = def.mass_kind === 'mono' ? 'mono' : 'average';
      var v = mk === 'mono' ? def.net_mono : def.net_average;
      t = '只给出质量：' + U.fmt(v === null || v === undefined ? def.definition : v, '+.4f') + ' Da（' + MASS_KIND_ZH[mk] + '），没有组成';
    } else {
      t = '净增 ' + (def.net_formula || '—') + '（单同位素 ' + U.fmt(def.net_mono, '+.4f') + ' Da，平均 ' + U.fmt(def.net_average, '+.4f') + ' Da）';
      if (def.r_formula && def.type !== 'r_formula') t += ' · R = ' + def.r_formula;
    }
    if (def.used === false) t += ' · 序列中未用到';
    return t;
  }

  // -------------------------------------------------------------- the sequence as read
  function chip(u) {
    var title = [u.name, u.formula].filter(Boolean).join(' · ');
    return h('span', {class: 'sq-chip g-' + String(u.group || 'other').replace(/[^a-z0-9_-]/gi, ''), title: title || null},
      h('span', {class: 'sq-code'}, u.text),
      u.label && u.label !== u.text ? h('span', {class: 'sq-lbl'}, u.label) : null);
  }
  function endChip(e, pos) {
    var sub = e.net_formula ? '+' + e.net_formula
      : (e.mass_only ? U.fmt(e.mass_kind === 'mono' ? e.net_mono : e.net_average, '+.2f') + ' Da' : '');
    var title = pos + ' 端：' + (e.name_zh || e.name) + (e.net_formula ? ' · 净增 ' + e.net_formula : '');
    return h('span', {class: 'sq-chip sq-end', title: title}, h('span', {class: 'sq-code'}, endLabel(e)), sub ? h('span', {class: 'sq-lbl'}, sub) : null);
  }
  /** How an end group is shown: as typed in the 5′/3′ field, else the library's first alias. */
  function endLabel(e) {
    if (e.source !== 'library' && !libEnd(e.name)) return e.name;
    var id = e.id || e.name;
    var typed = END_POS.map(function (p) { return form[p[0]]; }).filter(function (v) {
      return v && v !== id && libEndOf(v) && libEndOf(v).id === id;
    })[0];
    if (typed) return typed;
    var le = libEnd(id);
    return le && le.aliases && le.aliases.length ? le.aliases[0] : e.name;
  }
  /** The ends of a result: {five_prime, three_prime} as {name, name_zh, net_formula, …} or null. */
  function endsOf(d) {
    var o = {};
    END_POS.forEach(function (p) {
      var e = d.end_groups && d.end_groups[p[0]];
      if (e) { o[p[0]] = e; return; }
      var n = d[p[0]];
      if (!n || n === 'OH') { o[p[0]] = null; return; }
      var b = BUILTIN_END[n] || libEnd(n) || {};
      o[p[0]] = {name: n, name_zh: b.name_zh || null, net_formula: b.net_formula || null};
    });
    return o;
  }
  /** The residues of a result as {text, code, label, name, formula, group}. */
  function unitsOf(d) {
    if (Array.isArray(d.residues)) {
      return d.residues.map(function (r) {
        return {text: r.text || r.code, code: r.code, label: r.label_en, name: r.name_zh, formula: r.formula, group: r.group};
      });
    }
    if (typeof d.sequence !== 'string') return [];
    var bb = d.backbone === 'rna' ? 'rna' : 'dna';
    return d.sequence.replace(/[^A-Za-z]/g, '').split('').map(function (L) {
      var e = libResidue(L.toUpperCase(), bb);
      return e ? {text: L, code: e.code, label: e.label_en, name: e.name_zh, formula: e.formula, group: e.group}
               : {text: L, code: L, group: bb};
    });
  }
  function renderPreview(res) {
    var box = document.getElementById('sample-seqpreview');
    if (!box) return;
    U.clear(box);
    if (!res || !res.details) return;
    var d = res.details;
    if (res.ok === false) {
      if (Array.isArray(d.tokens) && d.tokens.length) box.appendChild(tokenLine(d));
      return;
    }
    var units = unitsOf(d);
    if (!units.length) return;
    var ends = endsOf(d), links = Array.isArray(d.linkages) ? d.linkages : [];
    var known = d.ps_positions_known !== false;
    var line = h('div', {class: 'sq-line', id: 'sample-seqchips', role: 'group', 'aria-label': '序列的读法'});
    if (ends.five_prime) line.appendChild(endChip(ends.five_prime, '5′'));
    // a long sequence: its first PREVIEW_HEAD and last PREVIEW_TAIL units, so both ends show
    var cut = units.length > PREVIEW_MAX;
    var shown = [];
    for (var i = 0; i < units.length; i++) if (!cut || i < PREVIEW_HEAD || i >= units.length - PREVIEW_TAIL) shown.push(i);
    shown.forEach(function (i, j) {
      line.appendChild(chip(units[i]));
      if (i === units.length - 1) return;
      if (cut && shown[j + 1] !== i + 1) {
        line.appendChild(h('span', {class: 'sq-more'}, '…（中间 ' + (units.length - PREVIEW_HEAD - PREVIEW_TAIL) + ' 个未画出，共 ' + units.length + ' 个）'));
        return;
      }
      var lk = links[i];
      var cls = !known ? 'unk' : lk === 'PS' ? 'ps' : lk === 'PO' ? 'po' : 'unk';
      line.appendChild(h('span', {class: 'sq-link ' + cls,
        title: cls === 'unk' ? 'PS 位置未知（只给了个数）' : lk === 'PS' ? '硫代磷酸酯（PS）连接' : '磷酸二酯（PO）连接'},
        cls === 'unk' ? '?' : lk));
    });
    if (ends.three_prime) line.appendChild(endChip(ends.three_prime, '3′'));
    box.appendChild(line);
    box.appendChild(legend(units, ends));
  }
  /** Each code once: how it was written, what it is read as, its residue formula and count;
   *  then the end groups with what they add. */
  function legend(units, ends) {
    var byCode = {}, order = [];
    units.forEach(function (u) {
      var c = u.code || u.text;
      if (!byCode[c]) { byCode[c] = {u: u, texts: [], n: 0}; order.push(c); }
      var b = byCode[c];
      b.n++;
      if (b.texts.indexOf(u.text) < 0) b.texts.push(u.text);
    });
    var rows = order.map(function (c) {
      var b = byCode[c], u = b.u;
      var read = [u.name, u.label && u.label !== u.name && u.label !== c && b.texts.indexOf(u.label) < 0 ? u.label : null]
        .filter(Boolean).join(' · ') || '—';
      var ty = typeable(c);   // a name that can be typed for it ('dMeC', 'oC'; not the ambiguous 'mC')
      return h('tr', null, h('td', {class: 'mono'}, b.texts.join('、') + (b.texts.indexOf(ty) < 0 ? '（' + ty + '）' : '')),
        h('td', null, read), h('td', {class: 'mono'}, u.formula || '—'), h('td', {class: 'num'}, b.n));
    });
    END_POS.forEach(function (p) {
      var e = ends[p[0]];
      if (!e) return;
      var add = e.net_formula ? '净增 ' + e.net_formula
        : e.mass_only ? '只给出质量 ' + U.fmt(e.mass_kind === 'mono' ? e.net_mono : e.net_average, '+.2f') + ' Da' : '—';
      rows.push(h('tr', {class: 'sq-endrow'}, h('td', {class: 'mono'}, p[2] + ' 端 ' + endLabel(e)),
        h('td', null, e.name_zh || (e.source === 'user' ? '自定义端基' : '端基')), h('td', {class: 'mono'}, add), h('td', {class: 'num'}, 1)));
    });
    var t = h('table', {class: 'grid static sq-legend', id: 'sample-residues'},
      h('thead', null, h('tr', null, h('th', null, '记号'), h('th', null, '读作'), h('th', null, '残基组成'), h('th', {class: 'num'}, '个数'))),
      h('tbody', null, rows));
    var det = h('details', {class: 'sq-legend-box'}, h('summary', {class: 'small'}, '记号对照（' + order.length + ' 种残基）'), t);
    det.open = legendOpen;
    det.addEventListener('toggle', function () { legendOpen = det.open; });
    return det;
  }
  /** A sequence the engine could not read: its words, the unknown ones marked (those at an end
   *  can be defined with a click). */
  function tokenLine(d) {
    var unknown = {};
    (d.unknown_tokens || []).forEach(function (u) { unknown[u.start] = u; });
    var line = h('div', {class: 'sq-line sq-failed', role: 'group', 'aria-label': '序列中的记号'});
    var bad = d.bad_ends || [];
    var endTok = {end5: false, end3: false};
    d.tokens.forEach(function (tk) { if (tk.role === 'end5' || tk.role === 'end3') endTok[tk.role] = true; });
    var badField = function (key, pos) {   // an end group given in the 5′/3′ field that failed
      return h('span', {class: 'sq-unknown sq-badend', title: pos + ' 端的端基有误（见“' + pos + ' 端”下的说明）'}, form[key]);
    };
    if (bad.indexOf('five_prime') >= 0 && !endTok.end5 && form.five_prime && form.five_prime !== 'OH') line.appendChild(badField('five_prime', '5′'));
    d.tokens.slice(0, PREVIEW_MAX * 2).forEach(function (tk) {
      var u = unknown[tk.start];
      if (tk.role === 'unknown' || u) {
        var atEnd = u && (u.where === "5'" || u.where === "3'");
        var title = u && u.hint_zh || '无法识别';
        if (atEnd) {
          var b = h('button', {type: 'button', class: 'sq-unknown', title: title, 'data-name': tk.text}, tk.text);
          b.addEventListener('click', function () { defineEnd(tk.text); });
          line.appendChild(b);
        } else line.appendChild(h('span', {class: 'sq-unknown', title: title}, tk.text));
      } else if (tk.role === 'residue') line.appendChild(h('span', {class: 'sq-chip g-other'}, h('span', {class: 'sq-code'}, tk.text)));
      else if (tk.role === 'end5' || tk.role === 'end3') {
        var isBad = bad.indexOf(tk.role === 'end5' ? 'five_prime' : 'three_prime') >= 0;
        line.appendChild(h('span', {class: 'sq-chip sq-end' + (isBad ? ' sq-badend' : ''), title: isBad ? '这个端基有误（见序列下的说明）' : null},
          h('span', {class: 'sq-code'}, tk.text)));
      } else line.appendChild(h('span', {class: 'sq-tok'}, tk.text));
    });
    if (bad.indexOf('three_prime') >= 0 && !endTok.end3 && form.three_prime && form.three_prime !== 'OH') line.appendChild(badField('three_prime', '3′'));
    return line;
  }

  // -------------------------------------------------------------- pasted table rows
  function pasteBox() {
    var det = h('details', {id: 'sample-paste', class: 'paste-box'});
    det.open = paste.open;
    det.addEventListener('toggle', function () { paste.open = det.open; });
    det.appendChild(h('summary', null, '从论文表格粘贴（名称、序列、质量）'));
    var ta = h('textarea', {id: 'sample-paste-text', class: 'seq-input', rows: 4, spellcheck: 'false', 'aria-label': '粘贴的表格行',
      placeholder: '把表格的若干行粘贴到这里，表头和表注也可一并粘贴，例如：\nNC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25'});
    ta.value = paste.text;
    ta.addEventListener('input', function () { paste.text = ta.value; });
    var btn = h('button', {type: 'button', id: 'sample-paste-parse'}, '读取表格行');
    btn.addEventListener('click', parsePaste);
    // how the table is read: automatic (footnote, header, masses) or as chosen here
    var conv = h('select', {id: 'sample-paste-convsel', 'aria-label': '表中 * 的含义'},
      h('option', {value: ''}, '自动（按表注或表中质量）'), h('option', {value: 'star_ps'}, LINK_ZH.star_ps),
      h('option', {value: 'star_po'}, LINK_ZH.star_po));
    conv.value = paste.convSel;
    conv.addEventListener('change', function () { paste.convSel = conv.value; if (paste.res || paste.err) parsePaste(); });
    var kind = h('select', {id: 'sample-paste-kind', 'aria-label': '表中质量的类型'},
      h('option', {value: ''}, '自动（按表头，否则平均）'), h('option', {value: 'average'}, '平均质量'),
      h('option', {value: 'mono'}, '单同位素质量'));
    kind.value = paste.kindSel;
    kind.addEventListener('change', function () { paste.kindSel = kind.value; if (paste.res || paste.err) parsePaste(); });
    det.appendChild(h('div', {class: 'paste-body'},
      h('p', {class: 'hint'}, '每行读出名称、序列和质量；选“使用此行”填入上方（名称、序列、文献质量和 * 的含义）。按上方的骨架和端基定义读取；* 的含义和质量类型可在下面指定，选“自动”时按表注、表头和表中质量判断，读取结果上方写明用了哪一种。见',
        docLink('sample#oligo-paste', '粘贴论文中的序列'), '。'),
      ta, h('div', {class: 'row'}, btn, h('span', {class: 'lbl muted'}, '* 的含义'), conv, h('span', {class: 'lbl muted'}, '表中质量'), kind,
        helpBtn('sample:paste-reading', '表中 * 的含义与质量类型', {target: [conv, kind]})),
      h('div', {id: 'sample-paste-out', 'aria-live': 'polite'})));
    return det;
  }
  /** The convention the table shows reliably: a footnote, or the rows whose mass only one
   *  convention reproduces, with nothing pointing the other way; else null. */
  function detectConvention(res) {
    if (!res || !res.ok) return null;
    var hint = res.convention_hint && res.convention_hint.value, chk = res.convention_check || {};
    var c = ['star_ps', 'star_po'].filter(function (v) {
      var o = v === 'star_ps' ? 'star_po' : 'star_ps';
      return (hint === v || (chk[v] || 0) > 0) && !((chk[o] || 0) > 0) && hint !== o;
    });
    return c.length === 1 ? c[0] : null;
  }
  function readRows(text, conv) {
    return LCMS.api.targetRows(text, {backbone: form.backbone || null, linkageConvention: conv, endGroups: endGroupsSpec(),
                                      massKind: paste.kindSel || null});
  }
  function parsePaste() {
    var text = paste.text;
    paste.res = null; paste.err = null; paste.msg = null; paste.used = -1;
    if (!text.trim()) paste.err = '请先把表格行粘贴到上面的文本框中。';
    else if (!LCMS.api || !LCMS.api.targetRows) paste.err = '处理引擎未加载，无法读取。';
    else if (engineBusy()) paste.err = '正在处理数据，处理结束后再读取。';
    if (paste.err) { renderPaste(); return; }
    paste.busy = true;
    renderPaste();
    var my = ++paste.seq, conv = paste.convSel || form.linkage_convention;
    var done = function (res, used, detected, switched) {
      if (my !== paste.seq) return;
      paste.busy = false; paste.res = res; paste.conv = used; paste.detected = detected; paste.switched = switched;
      renderPaste();
    };
    readRows(text, conv).then(function (res) {
      if (my !== paste.seq) return null;
      if (paste.convSel) { done(res, conv, null, null); return null; }   // as chosen: nothing detected
      var det = detectConvention(res);
      if (det && det !== conv) {
        // the table says otherwise: read it again so that its masses and implied end groups fit
        return readRows(text, det).then(function (res2) { done(res2, det, det, conv); });
      }
      done(res, conv, det, null);
      return null;
    }).catch(function (err) {
      if (my !== paste.seq) return;
      paste.busy = false; paste.res = null; paste.err = '读取失败：' + U.errorText(err);
      renderPaste();
    });
  }
  function convNote() {
    var res = paste.res, hint = res.convention_hint, chk = res.convention_check || {};
    var t;
    if (paste.convSel) {
      t = '按所选的“' + LINK_ZH[paste.conv] + '”读取';
      if (hint && hint.value !== paste.conv) t += '（表注说明的是“' + LINK_ZH[hint.value] + '”）';
      else if (chk[paste.conv === 'star_ps' ? 'star_po' : 'star_ps'] && !chk[paste.conv]) t += '（表中质量更符合另一种）';
      t += '。';
    } else if (paste.detected) {
      var v = paste.detected, parts = [];
      if (hint && hint.value === v) parts.push('表注（第 ' + hint.line + ' 行）说明 ' + LINK_ZH[v]);
      if (chk[v]) parts.push('表中 ' + chk[v] + ' 行的质量只在“' + LINK_ZH[v] + '”下与计算值相符');
      t = parts.join('；') + '：按此读取' + (paste.switched ? '（上方原选择为“' + LINK_ZH[paste.switched] + '”，使用某行时一并改过来）' : '') + '。';
    } else if (hint || chk.star_ps || chk.star_po) {
      t = '表注与表中质量对 * 的含义说法不一，按上方的选择（' + LINK_ZH[paste.conv] + '）读取，请核对。';
    } else {
      t = '表格没有说明 * 的含义，表中质量也不能区分：按上方的选择（' + LINK_ZH[paste.conv] + '）读取，请核对。';
    }
    return t;
  }
  function renderPaste() {
    var box = document.getElementById('sample-paste-out');
    if (!box) return;
    U.clear(box);
    if (paste.busy) { box.appendChild(h('p', {class: 'muted'}, '正在读取…')); return; }
    if (paste.err) { box.appendChild(h('p', {class: 'error-text'}, paste.err)); return; }
    var res = paste.res;
    if (!res) return;
    if (!res.ok) {
      box.appendChild(h('ul', {class: 'error-text'}, (res.errors_zh && res.errors_zh.length ? res.errors_zh : ['无法读取表格行。']).map(function (e) { return h('li', null, e); })));
      return;
    }
    var kind = (res.rows[0] && res.rows[0].mass_kind) === 'mono' ? 'mono' : 'average';
    var kindWhy = paste.kindSel ? '所选' : res.mass_kind_hint ? '表头中有 \'' + res.mass_kind_hint.word + '\'' : '表头没有说明，默认';
    box.appendChild(h('p', {class: 'paste-conv ' + (paste.detected || paste.convSel ? 'muted' : 'm-warn'), id: 'sample-paste-conv'}, convNote()));
    box.appendChild(h('p', {class: 'paste-conv ' + (paste.kindSel || res.mass_kind_hint ? 'muted' : 'm-warn'), id: 'sample-paste-kindnote'},
      '表中质量按' + MASS_KIND_ZH[kind] + '质量比较（' + kindWhy + '）' + (paste.kindSel || res.mass_kind_hint ? '。' : '；如是单同位素质量，请在上面选择。')));
    var tbody = h('tbody', null, res.rows.map(function (r, i) {
      var c = r.result || {};
      var got = kind === 'mono' ? c.mono_mass : c.average_mass;
      var diff;
      if (c.unknown_end) {
        var x = c.unknown_end.implied_net;
        diff = h('td', {class: 'pr-warn', title: '序列中的 \'' + c.unknown_end.text + '\' 未定义'},
          '缺 \'' + c.unknown_end.text + '\'' + (x === null || x === undefined ? '' : '（推得 ' + U.fmt(x, '+.2f') + ' Da）'));
      } else if (c.errors_zh && c.errors_zh.length) {
        diff = h('td', {class: 'pr-bad', title: c.errors_zh.join('\n')}, '有误：' + c.errors_zh[0].slice(0, 30) + (c.errors_zh[0].length > 30 ? '…' : ''));
      } else if (c.delta_da !== null && c.delta_da !== undefined && r.mass) {
        var tol = kind === 'mono' ? Math.max(0.05, 10e-6 * r.mass) : Math.max(0.5, 50e-6 * r.mass);
        diff = h('td', {class: 'num ' + (Math.abs(c.delta_da) <= tol ? 'pr-ok' : 'pr-warn')}, U.fmt(c.delta_da, '+.2f'));
      } else diff = h('td', {class: 'num'}, '—');
      var use = h('button', {type: 'button', class: 'small paste-use', 'data-i': String(i), id: 'sample-paste-use-' + i,
                             'aria-label': (paste.used === i ? '已填入' : '使用') + '第 ' + r.line + ' 行' + (r.name ? ' ' + r.name : '')},
        paste.used === i ? '已填入' : '使用此行');
      use.addEventListener('click', function () { useRow(i); });
      var s = String(r.sequence || '');
      return h('tr', {class: paste.used === i ? 'used' : null}, h('td', null, use),
        h('td', {class: 'num'}, r.line), h('td', null, r.name || '—'),
        h('td', {class: 'paste-seq', title: s}, s.length > 48 ? s.slice(0, 46) + '…' : s),
        h('td', {class: 'num'}, r.mass === null || r.mass === undefined ? '—' : U.fmt(r.mass, ',.2f')),
        h('td', {class: 'num'}, c.ok === false && !c.unknown_end ? '—' : U.fmt(got, ',.2f')),
        diff);
    }));
    box.appendChild(h('div', {class: 'paste-wrap'}, h('table', {class: 'grid static paste-rows', id: 'sample-paste-rows'},
      h('thead', null, h('tr', null, h('th', null, ''), h('th', {class: 'num'}, '行'), h('th', null, '名称'), h('th', null, '序列'),
        h('th', {class: 'num'}, '表中质量'), h('th', {class: 'num'}, '计算值（' + MASS_KIND_ZH[kind] + '）'),
        h('th', null, '计算 − 表中 (Da)'))),
      tbody)));
    if (res.skipped_lines && res.skipped_lines.length) {
      box.appendChild(h('p', {class: 'hint'}, '未作为序列行读取：' + res.skipped_lines.map(function (s) {
        return '第 ' + s.line + ' 行（' + s.reason_zh + '）';
      }).join('、')));
    }
    if (res.warnings_zh && res.warnings_zh.length) {
      box.appendChild(h('details', {class: 'paste-notes'}, h('summary', {class: 'small'}, '读取说明（' + res.warnings_zh.length + ' 条）'),
        h('ul', {class: 'small'}, res.warnings_zh.map(function (e) { return h('li', null, e); }))));
    }
    if (paste.msg) box.appendChild(h('p', {class: 'notice info', id: 'sample-paste-msg'}, paste.msg));
  }
  /** Fills the form from a table row: name, sequence, the table's mass as the paper's mass, and
   *  the '*' convention when the table shows it; an undefined end word gets a definition row
   *  (with the mass the table implies for it). */
  function useRow(i) {
    var r = paste.res && paste.res.rows && paste.res.rows[i];
    if (!r) return;
    var msg = ['已填入第 ' + r.line + ' 行' + (r.name ? '（' + r.name + '）' : '') + '。'];
    form.kind = 'oligo_sequence';
    form.name = r.name || '';
    form.sequence = r.sequence || '';
    form.ps_count = '';
    form.reference_mass = r.mass === null || r.mass === undefined ? '' : String(r.mass);
    form.reference_mass_kind = r.mass_kind === 'mono' ? 'mono' : 'average';
    // the row's sequence carries its own ends (the table's masses were computed so)
    END_POS.forEach(function (p) {
      if (form[p[0]] !== 'OH') msg.push(p[2] + ' 端改为羟基 OH（原为 ' + form[p[0]] + '），表中这一行的端基写在序列中。');
      form[p[0]] = 'OH';
    });
    if (String(form.extra_formula || '').trim()) msg.push('附加组成 ' + String(form.extra_formula).trim() + ' 仍加在组成上，表中质量不含它。');
    if (form.conjugates.length) msg.push('缀合物/连接臂仍加在组成上，表中这一行的质量不一定含它，请核对。');
    if (paste.convSel || paste.detected) {
      var to = paste.convSel ? paste.conv : paste.detected;
      if (form.linkage_convention !== to) msg.push('“* 的含义”已按' + (paste.convSel ? '所选' : '表格') + '改为：' + LINK_ZH[to] + '。');
      form.linkage_convention = to;
    } else {
      msg.push('表格没有可靠地说明 * 的含义，保留当前选择（' + LINK_ZH[form.linkage_convention] + '），请核对。');
    }
    var u = r.result && r.result.unknown_end;
    if (u && u.text) {
      var had = rowByName(u.text);
      var row = had || addEndRow(u.text, 'smiles');
      var filled = had && String(had.value === null || had.value === undefined ? '' : had.value).trim();
      var pair = pairRow(r, u);
      var zeroPs = paste.conv === 'star_ps' && String(r.sequence || '').indexOf('*') < 0;
      if (pair) {
        row.implied = {net: r.mass - pair.mass, kind: form.reference_mass_kind, conv: paste.conv, source: 'pair', line: r.line, pair: pair.line};
      } else if (u.implied_net !== null && u.implied_net !== undefined && isFinite(u.implied_net)) {
        row.implied = {net: Number(u.implied_net), kind: u.kind === 'mono' ? 'mono' : form.reference_mass_kind, conv: paste.conv,
                       source: 'row', line: r.line, zeroPs: zeroPs};
      }
      if (filled) msg.push('序列中的 \'' + u.text + '\' 已在“端基定义”中定义（' + (END_TYPE[had.type] || END_TYPE.smiles).zh + '），按该定义计算。');
      else if (had) msg.push('序列中的 \'' + u.text + '\' 在“端基定义”中已有一条，但还没有填写：请填写其结构、组成或质量。');
      else msg.push('序列中的 \'' + u.text + '\' 需要定义：已在“端基定义”中加了一条，请填写其结构、组成或质量。');
      if (zeroPs && row.implied && row.implied.source === 'row') {
        msg.push('注意：按“' + LINK_ZH.star_ps + '”这一行没有 PS 连接（全部按 PO 计算），表中推得的端基质量取决于这一读法；如表中 * 表示 PO，请在粘贴框中选择后再读取。');
      }
    }
    paste.used = i;
    paste.msg = msg.join('');
    draw();
    focusEl('sample-sequence');
    onEdit();
  }
  /** Another row of the table that differs from row r only by its undefined end word u (the
   *  same sequence without it, a mass of the same kind): their mass difference is the end
   *  group's, independent of the computed sequence. */
  function pairRow(r, u) {
    var norm = function (t) { return String(t || '').replace(/\s+/g, ' ').trim(); };
    var seqT = norm(r.sequence), w = u.text, rest = null;
    if (u.where === "5'" && seqT.indexOf(w) === 0) rest = seqT.slice(w.length);
    else if (u.where === "3'" && seqT.slice(-w.length) === w) rest = seqT.slice(0, seqT.length - w.length);
    if (rest === null || typeof r.mass !== 'number') return null;
    rest = norm(rest.replace(/^[\s\-_]+|[\s\-_]+$/g, ''));
    var rows = paste.res && paste.res.rows || [];
    for (var k = 0; k < rows.length; k++) {
      var o = rows[k];
      if (o !== r && typeof o.mass === 'number' && o.mass_kind === r.mass_kind && norm(o.sequence) === rest) return o;
    }
    return null;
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

  /** The paper's mass beside the computed ones: the difference, within the engine's tolerance
   *  (average: 0.5 Da or 50 ppm, mono: 0.05 Da or 10 ppm, the larger) or not. */
  function refCell(res) {
    var r = res.details && res.details.reference;
    if (!r || r.mass === null || r.mass === undefined) return null;
    var mono = r.kind === 'mono', dd = r.delta_da;
    var tol = mono ? Math.max(0.05, 10e-6 * r.mass) : Math.max(0.5, 50e-6 * r.mass);
    var has = dd !== null && dd !== undefined && isFinite(dd);
    var ok = has && Math.abs(dd) <= tol;
    // an end-group mass derived from this very paper mass: the comparison checks nothing
    var dep = form.end_groups.filter(function (x) {
      var u = x.implied_used, n = endName(x);
      return u && u.source === 'row' && x.type === 'mass' && String(x.value).trim() === u.value &&
        String(form.reference_mass) === u.ref && n && (boundEnd(x) || form.sequence.indexOf(n) >= 0);
    })[0];
    return h('div', {id: 'sample-refcmp', class: 'refcmp ' + (!has || dep ? '' : ok ? 'ref-ok' : 'ref-warn')},
      h('div', {class: 'k'}, '文献质量（' + MASS_KIND_ZH[mono ? 'mono' : 'average'] + '）'),
      h('div', {class: 'v'}, U.fmt(r.mass, mono ? ',.4f' : ',.2f')),
      h('div', {class: 'd'}, !has ? '无法比较（目标没有这种质量）'
        : '计算 − 文献 = ' + U.fmt(dd, mono ? '+.4f' : '+.2f') + ' Da（' + U.fmt(r.delta_ppm, '+.1f') + ' ppm）' +
          (dep ? '：端基 \'' + endName(dep) + '\' 的质量由这一文献质量推得，不是独立的比较' : ok ? '，相符' : '，超出容差')));
  }

  function showResult(res) {
    if (!out) return;
    U.clear(out);
    var general = renderMessages(res);
    renderPreview(res);
    if (!res) { out.hidden = true; return; }
    out.hidden = false;
    var genErr = general.filter(function (g) { return g.level === 'error'; });
    var genWarn = general.filter(function (g) { return g.level !== 'error'; });
    if (res.ok === false) {
      out.appendChild(h('p', {class: 'error-text'}, '无法计算理论值：'));
      if (genErr.length) out.appendChild(h('ul', {class: 'error-text'}, genErr.map(function (e) { return h('li', null, e.text); })));
      else if (!(res.errors_zh && res.errors_zh.length)) out.appendChild(h('ul', {class: 'error-text'}, h('li', null, '输入有误')));
      if ((res.errors_zh || []).length > genErr.length) {
        out.appendChild(h('p', {class: 'hint'}, '输入有误之处已在上方相应各栏下说明。'));
      }
      if (genWarn.length) out.appendChild(h('ul', {class: 'notice warn'}, genWarn.map(function (e) { return h('li', null, e.text); })));
      return;
    }
    var ref = refCell(res);
    out.appendChild(h('div', {class: 'masses' + (ref ? ' with-ref' : '')},
      h('div', null, h('div', {class: 'k'}, '单同位素质量 mono'), h('div', {class: 'v', id: 'sample-mono'}, U.fmt(res.mono_mass, ',.4f'))),
      h('div', null, h('div', {class: 'k'}, '平均质量 average'), h('div', {class: 'v', id: 'sample-average'}, U.fmt(res.average_mass, ',.2f'))),
      h('div', null, h('div', {class: 'k'}, '最高同位素峰 most abundant'), h('div', {class: 'v'}, U.fmt(res.most_abundant_mass, ',.4f'))),
      ref));
    out.appendChild(h('div', {class: 'row'},
      res.formula ? h('span', null, '分子式 ', h('span', {class: 'mono', id: 'sample-formula-out'}, res.formula)) : null,
      res.description_zh ? h('span', {class: 'muted'}, res.description_zh) : null));
    var svg = patternSvg(res.pattern);
    if (svg) out.appendChild(svg);
    if (general.length) {
      out.appendChild(h('ul', {class: 'notice warn', id: 'sample-warnings'}, general.map(function (e) { return h('li', null, e.text); })));
    }
    if (res.related && res.related.length) {
      var t = h('table', {class: 'grid static related'},
        h('thead', null, h('tr', null, h('th', null, '相关形式'), h('th', {class: 'num'}, 'Δ (Da)'), h('th', {class: 'num'}, '单同位素'), h('th', {class: 'num'}, '平均'))),
        h('tbody', null, res.related.map(function (r) {
          // a related product of a target with a mass-only end group has an average difference only
          var dlt = r.delta === null || r.delta === undefined
            ? (r.delta_average === null || r.delta_average === undefined ? '—' : U.fmt(r.delta_average, '+.4f') + '（平均）')
            : U.fmt(r.delta, '+.4f');
          // an impurity says why it is expected (basis_zh) and what MS1 cannot tell it apart
          // from (isobaric_zh)
          var lab = [r.label_zh];
          if (r.basis_zh) lab.push(h('div', {class: 'small muted'}, r.basis_zh));
          if (r.isobaric_zh) lab.push(h('div', {class: 'small m-warn'}, '⚠ ' + r.isobaric_zh));
          return h('tr', {'data-kind': r.kind || null}, h('td', null, lab), h('td', {class: 'num'}, dlt),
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
      schemeGuessNote(box, m);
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
    distributionNotes(box, m);
    schemeGuessNote(box, m);
  }

  /** The payload (DAR) and glycoform distributions of a protein target's match: the share of each
      form among the species matched, by peak area, and the average DAR. */
  function distributionNotes(box, m) {
    var d = m && m.dar;
    if (d && d.distribution && d.distribution.length) {
      box.appendChild(h('h4', null, '载荷分布（DAR）：平均 ' + U.fmt(d.average, ',.2f')));
      box.appendChild(h('table', {class: 'grid static dist-table', id: 'sample-dar'},
        h('thead', null, h('tr', null, h('th', {class: 'num'}, '载荷数 n'), h('th', {class: 'num'}, '相对量'), h('th', {class: 'num'}, '占比 %'))),
        h('tbody', null, d.distribution.map(function (x) {
          return h('tr', null, h('td', {class: 'num'}, String(x.n)),
            h('td', {class: 'num'}, U.fmt(x.amount, ',.1f')),
            h('td', {class: 'num'}, U.fmt(x.percent, ',.1f')));
        }))));
      box.appendChild(h('p', {class: 'hint'}, d.basis_zh + '。还原后分别测轻重链时，整体 DAR 为各链平均值之和（IgG：2×轻链 + 2×重链）。'));
    }
    var g = m && m.glycoforms;
    if (g && g.distribution && g.distribution.length) {
      box.appendChild(h('h4', null, '糖型分布'));
      box.appendChild(h('table', {class: 'grid static dist-table', id: 'sample-glycodist'},
        h('thead', null, h('tr', null, h('th', null, '糖型'), h('th', {class: 'num'}, '相对量'), h('th', {class: 'num'}, '占比 %'))),
        h('tbody', null, g.distribution.map(function (x) {
          return h('tr', null, h('td', null, x.label),
            h('td', {class: 'num'}, U.fmt(x.amount, ',.1f')),
            h('td', {class: 'num'}, U.fmt(x.percent, ',.1f')));
        }))));
      box.appendChild(h('p', {class: 'hint'}, g.basis_zh + '。'));
    }
  }

  /** The guessed synthesis scheme (only for a peptide whose scheme was given as unknown). */
  function schemeGuessNote(box, m) {
    var g = m && m.scheme_guess;
    if (!g || !g.note_zh) return;
    box.appendChild(h('div', {class: 'notice info', id: 'sample-scheme-guess'}, g.note_zh));
  }
})();

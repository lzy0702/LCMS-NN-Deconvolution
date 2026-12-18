/* lcmsdeconv web page, development mode (?mock=1): a stand-in for the engine. LCMS.api and
 * LCMS.view answer from the synthetic sample data in tests/fixtures/mock_data.js (made from real
 * lcmsdeconv results), with delays that imitate the engine's progress. Nothing here processes
 * data; the theoretical masses are a rough stand-in for the real calculation. Files are always
 * saved by download ({saved: true, method: 'download', name}, the name made as bridge.js makes
 * it: characters Windows refuses replaced, the type's extension added to a name without one).
 *
 * As with the real engine (bridge.js): LCMS.view.heatmap(req) and LCMS.view.tic(req) answer from
 * heatmap_core.js / tic_core.js (loaded from this file's folder when the page has not loaded them)
 * on LCMS.heatmapStore where a test page sets one, else on the open run; LCMS.view.sumSpectrum(req)
 * answers from spectrum_core.js on the open run (the newest request of a channel wins: an older one
 * still waiting rejects with E_STALE; LCMS.mockSumDelayMs, default 30, is its wait);
 * LCMS.view.spectrum(rtLo, rtHi, o) bins the scans of the time range, within o.mzRange where it is
 * given, and cuts them down to o.maxPoints as the View worker does (each group's lowest and highest
 * point; `points` is the number of bins before the cut; `rt`: [first, last] RT of the scans
 * averaged; `nearest`: true where no scan of the polarity lies in the range and the nearest one is
 * shown; with o.channel the newest request of the channel wins, as for sumSpectrum); scanAt
 * rejects with E_INPUT where the run has no scan of the polarity; after processing the
 * view holds the processed run (LCMS.view.info().source 'processed') before process:done is
 * emitted; process:done / process:error are emitted by LCMS.api.process. LCMS.view.ready() and
 * info() are synchronous, true / the info from run:opened on (the run's arrays are in at once
 * here; the real View worker confirms them before run:opened); whenLoaded() is their Promise.
 * File names that start the engine's rarer events (development only):
 *   ...oom...       processing fails with E_MEM: results:dropped, then the engine restarts
 *   ...stall...     processing goes quiet: engine:stalled, then engine:resumed
 *   ...noreopen...  a cancel cannot open the run again: boot:warning and run:closed
 * (and, as before, ...broken... E_READ, ...nopol... E_POLARITY, .raw/.d/.wiff E_INPUT). */
(function () {
  'use strict';

  var LCMS = window.LCMS = window.LCMS || {};
  var bus = LCMS.bus;
  var D = window.LCMS_MOCK_DATA;
  if (!D) {
    console.error('?mock=1: tests/fixtures/mock_data.js is missing');
    return;
  }
  LCMS.mock = true;
  if (window.LCMS_MOCK_DOCS && !window.LCMS_DOCS) window.LCMS_DOCS = window.LCMS_MOCK_DOCS;

  var cur = null;          // {key, runInfo, store, name, engineOpen}
  var procToken = 0;
  var speed = /[?&]fast=1(?:&|$)/.test(location.search) ? 0.15 : 1;

  function delay(ms) { return new Promise(function (r) { setTimeout(r, Math.round(ms * speed)); }); }
  function fail(code, zh, en, detail) { return {code: code, message: en || zh, message_zh: zh, detail: detail || ''}; }
  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function methodName(yaml) {
    var m = /^name:\s*["']?([\w.\-]+)/m.exec(yaml || '');
    return m ? m[1] : null;
  }

  // -------------------------------------------------------------- run data as typed arrays
  // One object per store (opened, processed), as the View worker holds it: the 2D map and TIC
  // modules keep their tables per store object.
  function storeOf(key, source) {
    var r = D.runs[key];
    if (!r._arrays) {
      var v = r.viewstore;
      r._arrays = {
        rt: Float64Array.from(v.rt), pol: Int8Array.from(v.pol), off: Uint32Array.from(v.off),
        mz: Float64Array.from(v.mz), inten: Float32Array.from(v.inten),
        kind: v.kind === 'profile' || v.kind === 'centroid' ? v.kind : undefined,
        prof: v.prof && v.prof.length === v.rt.length ? Uint8Array.from(v.prof) : undefined,
        chrom: v.chrom.map(function (c) {
          return {key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity,
                  t: Float64Array.from(c.t), y: Float64Array.from(c.y)};
        })
      };
    }
    return Object.assign({source: source}, r._arrays);
  }
  // A UV file attached to the run (opts.uvCsv), as io/mzml.py attach_uv_csv adds it: here the
  // run's first UV trace at half height, named "UV" ("UV (CSV)" where the run has a "UV"),
  // marked attached and put before the run's own UV traces.
  function attachedName(chrom) {
    return chrom.some(function (c) { return c.name === 'UV'; }) ? 'UV (CSV)' : 'UV';
  }
  function withAttachedUv(store) {
    var i = store.chrom.findIndex(function (c) { return c.kind === 'uv'; });
    if (i < 0) return store;
    var u = store.chrom[i], name = attachedName(store.chrom);
    var att = {key: 'uv:' + name, name: name, kind: 'uv', unit: 'AU', polarity: null, attached: true,
               t: Float64Array.from(u.t), y: Float64Array.from(u.y, function (v) { return 0.5 * v; })};
    return Object.assign({}, store, {chrom: store.chrom.slice(0, i).concat([att], store.chrom.slice(i))});
  }
  function pickRun(file) {
    var keys = Object.keys(D.runs);
    var n = (file && file.name || '').toLowerCase();
    var k = keys.find(function (x) { return n.indexOf(x) >= 0; });
    return k || (keys.indexOf('oligo') >= 0 ? 'oligo' : keys[0]);
  }

  // -------------------------------------------------------------- judgements for the demo data
  // The sample bundles were made before the judgement texts existed; give them a few, from the
  // same fields the software's judgements read, so that the page has something to show.
  var REASON_ZH = {'no signal in its window': '窗口内无信号'};
  function demoJudgements(bundle) {
    if (bundle.judgements_available !== false) return bundle;
    var codesById = {};
    Object.keys(bundle.species || {}).forEach(function (k) {
      var sp = bundle.species[k];
      var js = [];
      var cc = sp.charge_check && typeof sp.charge_check === 'object' ? sp.charge_check : null;
      (sp.charges_unconfirmed || []).forEach(function (z) {
        var st = cc && cc.states && cc.states[String(z)] || {};
        var reason = st.reason || 'not confirmed by its isotope peaks';
        var share = 100 * (sp.unconfirmed_charge_share || 0);
        js.push({code: 'CHARGE_NOT_CONFIRMED', level: 'warn', params: {z: z, reason: reason, share: share},
                 text_en: 'z=' + z + ' not confirmed: ' + reason + ' (' + share.toFixed(2) + ' % of the fitted amount)',
                 text_zh: 'z=' + z + ' 未确认：' + (REASON_ZH[reason] || reason) + '（占拟合量 ' + share.toFixed(2) + ' %）'});
      });
      if ((sp.charges_listed || []).length === 1) {
        js.push({code: 'NO_SECOND_CHARGE_STATE', level: 'warn', params: {}, text_en: 'only one charge state', text_zh: '仅有一个电荷态'});
      }
      if (cc && cc.atypical_envelope) {
        js.push({code: 'ATYPICAL_ENVELOPE', level: 'warn', params: {}, text_en: 'atypical envelope', text_zh: '包络形状不典型'});
      }
      (sp.flags || []).forEach(function (f) {
        var m = /^adduct forms reported apart counted with it: (.*)$/.exec(f);
        if (m) js.push({code: 'FORMS_LISTED_COUNTED', level: 'info', params: {forms: m[1]}, text_en: f, text_zh: '加合物形式单独列出，计入全部形式含量：' + m[1]});
        else js.push({code: 'UNCLASSIFIED', level: 'info', params: {}, text_en: f, text_zh: f + '（未翻译）'});
      });
      if (sp.percent !== undefined && sp.percent < 0.5 && !js.length) {
        js.push({code: 'MASS_TRACE_ONLY', level: 'problem', params: {},
                 text_en: 'found from a mass trace only (no TIC peak); whether it counts in the total is the analyst\'s decision',
                 text_zh: '仅由质量迹发现（TIC 上无峰）；是否计入总量由分析人员决定'});
      }
      sp.judgements = js;
      codesById[k] = js.map(function (j) { return j.code; });
    });
    var fix = function (rows) {
      (rows || []).forEach(function (r) {
        if (!r.form_row && r.species_id !== null && r.species_id !== undefined) r.judgement_codes = codesById[String(r.species_id)] || [];
      });
    };
    fix(bundle.rows);
    if (bundle.rows_by_basis) Object.keys(bundle.rows_by_basis).forEach(function (b) { fix(bundle.rows_by_basis[b]); });
    bundle.run_judgements = (bundle.warnings || []).map(function (w, i) {
      var zh = (bundle.warnings_zh || [])[i] || w;
      return {code: /isotope peaks are .* wide/.test(w) ? 'RESOLUTION_MISMATCH' : 'RUN_WARNING', level: 'warn', params: {},
              text_en: w, text_zh: zh};
    }).slice(0, 2);
    return bundle;
  }

  // -------------------------------------------------------------- theoretical masses (rough)
  var EL = {  // mono, average
    H: [1.00782503207, 1.00794], C: [12, 12.0107], N: [14.0030740048, 14.0067], O: [15.99491461956, 15.9994],
    P: [30.97376163, 30.973762], S: [31.972071, 32.065], Na: [22.9897692809, 22.98976928], K: [38.96370668, 39.0983],
    Cl: [34.96885268, 35.453], F: [18.99840322, 18.9984032], Br: [78.9183371, 79.904], I: [126.904473, 126.90447],
    Se: [79.9165213, 78.96], Fe: [55.9349375, 55.845],
    B: [11.0093054, 10.811], Si: [27.9769265325, 28.0855]   // B: 11B, the most abundant
  };
  // heavier isotopes: [nominal offset, abundance relative to the lightest]
  var ISO = {C: [[1, 0.0108]], H: [[1, 0.000115]], N: [[1, 0.00366]], O: [[1, 0.00038], [2, 0.00205]],
             S: [[1, 0.0079], [2, 0.0447]], Cl: [[2, 0.3199]], K: [[2, 0.0722]], Br: [[2, 0.9728]],
             Si: [[1, 0.0508], [2, 0.0335]]};
  var NUC = {
    dna: {A: 'C10H12N5O5P', C: 'C9H12N3O6P', G: 'C10H12N5O6P', T: 'C10H13N2O7P'},
    rna: {A: 'C10H12N5O6P', C: 'C9H12N3O7P', G: 'C10H12N5O7P', U: 'C9H11N2O8P'}
  };
  var AA = {G: 'C2H3NO', A: 'C3H5NO', S: 'C3H5NO2', P: 'C5H7NO', V: 'C5H9NO', T: 'C4H7NO2', C: 'C3H5NOS', L: 'C6H11NO',
            I: 'C6H11NO', N: 'C4H6N2O2', D: 'C4H5NO3', Q: 'C5H8N2O2', K: 'C6H12N2O', E: 'C5H7NO3', M: 'C5H9NOS',
            H: 'C6H7N3O', F: 'C9H9NO', R: 'C6H12N4O', Y: 'C9H9NO2', W: 'C11H10N2O'};

  // N-glycans and ADC payload attachments (mirrors chem/glycan_library.py): a glycan adds the sum
  // of its monosaccharide residues (the anhydro forms), G0F = HexNAc4Hex3Fuc1 = +1444.53 Da
  var SUGAR = {HexNAc: 'C8H13NO5', Hex: 'C6H10O5', Fuc: 'C6H10O4', NeuAc: 'C11H17NO8', NeuGc: 'C11H17NO9'};
  var GLYCAN_KINDS = [['complex', '复合型（双触角）'], ['high_mannose', '高甘露糖型'],
                      ['sialylated', '唾液酸化'], ['none', '无糖基']];
  // [id, name_zh, composition, kind, listed by default, note_zh]
  var GLYCAN_LIB = [
    ['G0F', 'G0F（HexNAc4Hex3Fuc1）', {HexNAc: 4, Hex: 3, Fuc: 1}, 'complex', 1, 'CHO 表达 IgG 的主要糖型，常作为主峰'],
    ['G1F', 'G1F（HexNAc4Hex4Fuc1）', {HexNAc: 4, Hex: 4, Fuc: 1}, 'complex', 1, '一个半乳糖，常为第二主峰'],
    ['G2F', 'G2F（HexNAc4Hex5Fuc1）', {HexNAc: 4, Hex: 5, Fuc: 1}, 'complex', 1, '两个半乳糖'],
    ['G0', 'G0（HexNAc4Hex3）', {HexNAc: 4, Hex: 3}, 'complex', 1, '去岩藻糖型（afucosylation）'],
    ['G1', 'G1（HexNAc4Hex4）', {HexNAc: 4, Hex: 4}, 'complex', 0, null],
    ['G2', 'G2（HexNAc4Hex5）', {HexNAc: 4, Hex: 5}, 'complex', 0, null],
    ['G0F-GlcNAc', 'G0F−GlcNAc（HexNAc3Hex3Fuc1）', {HexNAc: 3, Hex: 3, Fuc: 1}, 'complex', 1, '少一个触角端 GlcNAc 的截短型'],
    ['G0-GlcNAc', 'G0−GlcNAc（HexNAc3Hex3）', {HexNAc: 3, Hex: 3}, 'complex', 0, null],
    ['Man5', 'Man5（HexNAc2Hex5）', {HexNAc: 2, Hex: 5}, 'high_mannose', 1, '高甘露糖型，影响清除速率'],
    ['Man6', 'Man6（HexNAc2Hex6）', {HexNAc: 2, Hex: 6}, 'high_mannose', 0, null],
    ['Man7', 'Man7（HexNAc2Hex7）', {HexNAc: 2, Hex: 7}, 'high_mannose', 0, null],
    ['Man8', 'Man8（HexNAc2Hex8）', {HexNAc: 2, Hex: 8}, 'high_mannose', 0, null],
    ['Man9', 'Man9（HexNAc2Hex9）', {HexNAc: 2, Hex: 9}, 'high_mannose', 0, null],
    ['G1FS1', 'G1FS1（HexNAc4Hex4Fuc1NeuAc1）', {HexNAc: 4, Hex: 4, Fuc: 1, NeuAc: 1}, 'sialylated', 0, null],
    ['G2FS1', 'G2FS1（HexNAc4Hex5Fuc1NeuAc1）', {HexNAc: 4, Hex: 5, Fuc: 1, NeuAc: 1}, 'sialylated', 0, null],
    ['G2FS2', 'G2FS2（HexNAc4Hex5Fuc1NeuAc2）', {HexNAc: 4, Hex: 5, Fuc: 1, NeuAc: 2}, 'sialylated', 0, null],
    ['G2FS1g', 'G2FS1（Neu5Gc，HexNAc4Hex5Fuc1NeuGc1）', {HexNAc: 4, Hex: 5, Fuc: 1, NeuGc: 1}, 'sialylated', 0, '鼠源细胞系表达时出现'],
    ['none', '无糖基（aglycosylated）', {}, 'none', 1, '该位点未被糖基化']
  ];
  var GLYCAN_BY_ID = {};
  GLYCAN_LIB.forEach(function (g) { GLYCAN_BY_ID[g[0]] = g; });
  // [id, name_zh, name_en, the formula one bond adds, default]
  var ATTACH_LIB = [
    ['cys', '半胱氨酸（链间二硫键还原后的巯基，马来酰亚胺加成）', 'cysteine', 'H', 1,
     '每个载荷占用一个巯基：相对于完整抗体，每个载荷使质量增加「载荷 + H」'],
    ['lys', '赖氨酸（活化酯成酰胺，载荷按酸计）', 'lysine', '-H2O', 0, '成酰胺脱去一分子水'],
    ['none', '直接按净增组成计（不另加减原子）', 'as given', '', 0, '载荷已按净增加的组成给出时选此项']
  ];
  var DEFAULT_GLYCAN = 'G0F', DEFAULT_MAX_DAR = 8, MAX_COMBO_SITES = 4, MAX_GLYCAN_COMBOS = 200;

  /** What a glycan adds to a protein: the sum of its monosaccharide residues. */
  function glycanFormula(id) {
    var g = GLYCAN_BY_ID[id], out = {};
    if (!g) throw '未知的糖型 ' + id;
    Object.keys(g[2]).forEach(function (r) { add(out, parseFormula(SUGAR[r]), g[2][r]); });
    return out;
  }
  function glycanLabel(combo) {
    return combo.map(function (i) { return i === 'none' ? '—' : i; }).join('/');
  }
  function glycanComboFormula(combo) {
    var out = {};
    combo.forEach(function (i) { add(out, glycanFormula(i)); });
    return out;
  }
  /** The unordered combinations of the chosen glycans over the sites, in the library's order. */
  function glycanCombos(ids, sites) {
    if (sites <= 0 || !ids.length) return [];
    var order = {};
    GLYCAN_LIB.forEach(function (g, i) { order[g[0]] = i; });
    var got = ids.slice().sort(function (a, b) { return order[a] - order[b]; });
    var out = [];
    var walk = function (start, combo) {
      if (combo.length === sites) { out.push(combo.slice()); return; }
      for (var i = start; i < got.length; i++) walk(i, combo.concat([got[i]]));
    };
    walk(0, []);
    out.sort(function (a, b) {
      var sa = a.reduce(function (t, i) { return t + order[i]; }, 0);
      var sb = b.reduce(function (t, i) { return t + order[i]; }, 0);
      if (sa !== sb) return sa - sb;
      for (var i = 0; i < a.length; i++) if (order[a[i]] !== order[b[i]]) return order[a[i]] - order[b[i]];
      return 0;
    });
    return out.slice(0, MAX_GLYCAN_COMBOS);
  }

  function parseFormula(f) {
    var out = {}, re = /([A-Z][a-z]?)(\d*)/g, m, seen = '';
    f = String(f || '').replace(/\s+/g, '');
    while ((m = re.exec(f))) {
      if (!m[0]) break;
      if (!EL[m[1]]) throw '未知元素：' + m[1];
      out[m[1]] = (out[m[1]] || 0) + (m[2] ? Number(m[2]) : 1);
      seen += m[0];
    }
    if (seen !== f || !f) throw '分子式无法识别：' + f;
    return out;
  }
  function add(a, b, k) {
    k = k === undefined ? 1 : k;
    Object.keys(b).forEach(function (e) { a[e] = (a[e] || 0) + k * b[e]; if (!a[e]) delete a[e]; });
    return a;
  }
  function formulaText(c) {
    var order = ['C', 'H'].concat(Object.keys(c).filter(function (e) { return e !== 'C' && e !== 'H'; }).sort());
    return order.filter(function (e) { return c[e]; }).map(function (e) { return e + (c[e] === 1 ? '' : c[e]); }).join('');
  }
  function masses(c) {
    var mono = 0, avg = 0;
    Object.keys(c).forEach(function (e) { mono += EL[e][0] * c[e]; avg += EL[e][1] * c[e]; });
    return [mono, avg];
  }
  function pattern(c, mono) {
    var dist = [1];
    Object.keys(c).forEach(function (e) {
      var iso = ISO[e];
      if (!iso) return;
      for (var n = 0; n < c[e]; n++) {
        var next = dist.slice();
        iso.forEach(function (x) {
          for (var i = 0; i < dist.length; i++) {
            var j = i + x[0];
            while (next.length <= j) next.push(0);
            next[j] += dist[i] * x[1];
          }
        });
        var top = Math.max.apply(null, next);
        dist = next.map(function (v) { return v / top; });
        while (dist.length > 1 && dist[dist.length - 1] < 1e-4) dist.pop();
      }
    });
    var m = [], a = [];
    dist.forEach(function (v, i) { if (v >= 0.005) { m.push(mono + i * 1.003355); a.push(v); } });
    return {mass: m, abundance: a};
  }

  var AA3 = {ALA: 'A', ARG: 'R', ASN: 'N', ASP: 'D', CYS: 'C', GLN: 'Q', GLU: 'E', GLY: 'G', HIS: 'H', ILE: 'I',
             LEU: 'L', LYS: 'K', MET: 'M', PHE: 'F', PRO: 'P', SER: 'S', THR: 'T', TRP: 'W', TYR: 'Y', VAL: 'V'};
  /** A peptide sequence as the engine reads it (simplified): end groups H-/Ac- and -OH/-NH2,
   *  position numbers, three-letter codes separated by '-', '_' or spaces, else one-letter codes. */
  function peptideText(text) {
    var s = String(text || '').replace(/(^|[^A-Za-z0-9])\d+(?=$|[^A-Za-z0-9])/g, '$1 ').trim();
    s = s.replace(/\s*([-_])\s*/g, '$1');
    var nTerm = null, cTerm = null, m;
    if ((m = /^(H|Ac)[-_]/i.exec(s))) { nTerm = m[1].toLowerCase() === 'ac' ? 'acetyl' : 'H'; s = s.slice(m[0].length); }
    if ((m = /[-_](OH|NH2)$/i.exec(s))) { cTerm = m[1].toLowerCase() === 'nh2' ? 'amide' : 'OH'; s = s.slice(0, m.index); }
    var tokens = s.split(/[\s\-_]+/).filter(Boolean);
    var res = [];
    if (tokens.length >= 2 && tokens.every(function (t) { return t.length === 3 && AA3[t.toUpperCase()]; })) {
      res = tokens.map(function (t) { return AA3[t.toUpperCase()]; });
    } else {
      var joined = tokens.join('');
      if (/^[A-Z]{6,}$/.test(joined) && joined.length % 3 === 0 && joined.match(/.{3}/g).every(function (t) { return AA3[t]; })) {
        throw '序列 \'' + joined + '\' 整段可以读作三字母代码，无法确定是单字母还是三字母代码：三字母代码请用连字符分隔';
      }
      res = joined.toUpperCase().split('');
    }
    return {residues: res, n_term: nTerm, c_term: cTerm};
  }
  /** "C2H4O", "-H2O" or "C2H4O-H2O": a composition to add (parts after '-' are removed). */
  function extraFormula(text) {
    var out = {};
    String(text || '').replace(/\s+/g, '').split('-').forEach(function (part, i) {
      if (!part) return;
      add(out, parseFormula(part), i === 0 ? 1 : -1);
    });
    return out;
  }

  // -------------------------------------------------------------- nucleic acids: notation (stand-in)
  // A compact stand-in for the engine's token notation (lcmsdeconv.chem.oligo_tokens, target and
  // oligo_table): space-separated residue tokens of a small library, '*' in both conventions,
  // end groups (OH, phosphate, a few library groups, user definitions by SMILES without aromatic
  // atoms, R formula, net formula, library name or mass), a reference mass and pasted table rows.
  // Only what the page tests need, with the engine's messages; the engine's own rules are tested
  // on the Python side.
  var RES = {}, RES_ALIAS = {}, RES_PLAIN = {dna: {}, rna: {}};
  [ // id, group, formula, aliases, plain letter (backbone:letter), label_en, name_zh
    ['dA', 'dna', 'C10H12N5O5P', 'dA DNA-A', 'dna:A', 'dA', "2'-脱氧腺苷（DNA A）"],
    ['dC', 'dna', 'C9H12N3O6P', 'dC DNA-C', 'dna:C', 'dC', "2'-脱氧胞苷（DNA C）"],
    ['dG', 'dna', 'C10H12N5O6P', 'dG DNA-G', 'dna:G', 'dG', "2'-脱氧鸟苷（DNA G）"],
    ['dT', 'dna', 'C10H13N2O7P', 'dT DNA-T', 'dna:T', 'dT', '胸苷（DNA T）'],
    ['dU', 'dna', 'C9H11N2O7P', 'dU', '', 'dU', "2'-脱氧尿苷"],
    ['d5mC', 'dna', 'C10H14N3O6P', 'dMeC d5mC 5-Me-dC', 'dna:MeC', '5-Me-dC', "5-甲基-2'-脱氧胞苷"],
    ['rA', 'rna', 'C10H12N5O6P', 'rA', 'rna:A', 'A', '腺苷（RNA A）'],
    ['rC', 'rna', 'C9H12N3O7P', 'rC', 'rna:C', 'C', '胞苷（RNA C）'],
    ['rG', 'rna', 'C10H12N5O7P', 'rG', 'rna:G', 'G', '鸟苷（RNA G）'],
    ['rU', 'rna', 'C9H11N2O8P', 'rU', 'rna:U', 'U', '尿苷（RNA U）'],
    ['mA', 'ome', 'C11H14N5O6P', 'mA oA', '', "2'-OMe A", "2'-O-甲基腺苷"],
    ['mC', 'ome', 'C10H14N3O7P', 'mC oC', '', "2'-OMe C", "2'-O-甲基胞苷"],
    ['mG', 'ome', 'C11H14N5O7P', 'mG oG', '', "2'-OMe G", "2'-O-甲基鸟苷"],
    ['mU', 'ome', 'C10H13N2O8P', 'mU oU', '', "2'-OMe U", "2'-O-甲基尿苷"],
    ['fA', 'f', 'C10H11FN5O5P', 'fA', '', "2'-F A", "2'-氟-2'-脱氧腺苷"],
    ['fC', 'f', 'C9H11FN3O6P', 'fC', '', "2'-F C", "2'-氟-2'-脱氧胞苷"],
    ['fG', 'f', 'C10H11FN5O6P', 'fG', '', "2'-F G", "2'-氟-2'-脱氧鸟苷"],
    ['fU', 'f', 'C9H10FN2O7P', 'fU', '', "2'-F U", "2'-氟-2'-脱氧尿苷"],
    ['lA', 'lna', 'C11H12N5O6P', '+A lA', '', 'LNA A', 'LNA 腺苷（锁核酸）'],
    ['lG', 'lna', 'C11H12N5O7P', '+G lG', '', 'LNA G', 'LNA 鸟苷（锁核酸）'],
    ['l5mC', 'lna', 'C11H14N3O7P', '+MeC lMeC', '', 'LNA 5-Me-C', 'LNA 5-甲基胞苷（锁核酸）'],
    ['lT', 'lna', 'C11H13N2O8P', '+T lT', '', 'LNA T', 'LNA 胸苷（锁核酸）'],
    ['SpC3', 'spacer', 'C3H7O4P', 'SpC3', '', 'SpC3', 'C3 间隔臂（1,3-丙二醇磷酸酯）']
  ].forEach(function (r) {
    RES[r[0]] = {id: r[0], code: r[0], group: r[1], base_mod: false, formula: r[2], aliases: r[3].split(' '),
                 backbone_aliases: r[4] ? [r[4].split(':')[1]] : [], label_en: r[5], name_zh: r[6], name_en: '',
                 vendor_codes: [], style_aliases: {}};
    RES[r[0]].aliases.forEach(function (a) { RES_ALIAS[a] = r[0]; });
    RES_ALIAS[r[0]] = r[0];
    if (r[4]) RES_PLAIN[r[4].split(':')[0]][r[4].split(':')[1]] = r[0];
  });
  var END_LIB = {};
  [ // id, ends, net formula, SMILES, aliases, name_zh
    ['phosphate', "5' 3'", 'HO3P', '*P(=O)(O)O', 'p phosphate Phos', "磷酸（5'-p / 3'-p）"],
    ['thiophosphate', "5' 3'", 'HO2PS', '*P(=S)(O)O', 'thiophosphate', '硫代磷酸'],
    ['triphosphate', "5'", 'H3O9P3', '*P(=O)(O)OP(=O)(O)OP(=O)(O)O', 'ppp', "5'-三磷酸"],
    ['amino_c6', "5'", 'C6H14NO3P', '*P(=O)(O)OCCCCCCN', 'Amino-C6 NH2-C6', "5'-氨基修饰 C6（6-氨基己基磷酸酯）"],
    ['thiol_c6', "5'", 'C6H13O3PS', '*P(=O)(O)OCCCCCCS', 'Thiol-C6', '巯基修饰 C6（还原后的游离巯基）'],
    ['spacer_c3', "3' 5'", 'C3H7O4P', '*P(=O)(O)OCCCO', '', 'C3 间隔臂末端（3-羟丙基磷酸酯）'],
    ['inverted_dt', "3'", 'C10H13N2O7P', 'OCC1OC(N2C=C(C)C(=O)NC2=O)CC1OP(*)(=O)O', 'inv-dT invdT', "3'-反向 dT（3'-3' 连接）"]
  ].forEach(function (e) {
    END_LIB[e[0]] = {id: e[0], ends: e[1].split(' '), net_formula: e[2], smiles: e[3], aliases: e[4] ? e[4].split(' ') : [],
                     name_zh: e[5], name_en: '', vendor_codes: [], certainty: 'certain'};
  });
  // the conjugate and linker groups a peptide or nucleic-acid target can carry
  // (lcmsdeconv.chem.peptide_library.CONJUGATE_GROUPS; the same ids, formulas and names)
  var CONJ_LIB = {};
  [ // id, delta formula, classes, name_zh, note_zh
    ['gamma_glu', 'C5H7NO3', 'peptide', 'γ-谷氨酸间隔臂（γGlu）', '脂肪酸修饰肽（利拉鲁肽、司美格鲁肽等）连接臂的组成单元'],
    ['aeea', 'C6H11NO3', 'peptide', 'AEEA（OEG）间隔臂', '8-氨基-3,6-二氧杂辛酸，司美格鲁肽等的连接臂单元（常为两个）'],
    ['palmitoyl', 'C16H30O', 'peptide', '棕榈酰基（C16 脂肪酸）', '利拉鲁肽型脂肪酸修饰'],
    ['myristoyl', 'C14H26O', 'peptide', '肉豆蔻酰基（C14 脂肪酸）', '脂肪酸修饰肽'],
    ['stearoyl', 'C18H34O', 'peptide', '硬脂酰基（C18 脂肪酸）', '脂肪酸修饰肽'],
    ['diacid_c16', 'C16H28O3', 'peptide', 'C16 二元酸酰基', '白蛋白结合型脂肪二酸修饰'],
    ['diacid_c18', 'C18H32O3', 'peptide', 'C18 二元酸酰基', '司美格鲁肽型脂肪二酸修饰'],
    ['diacid_c20', 'C20H36O3', 'peptide', 'C20 二元酸酰基', '替尔泊肽型脂肪二酸修饰'],
    ['aeea2_gglu_c18', 'C35H61N3O12', 'peptide', 'AEEA-AEEA-γGlu-C18 二元酸支链',
     '司美格鲁肽型完整支链；缺少整条支链是该类药物的主要相关物质'],
    ['mc', 'C10H11NO3', 'peptide', '马来酰亚胺己酰基（MC）', '抗体/多肽偶联常用的马来酰亚胺连接臂'],
    ['biotin', 'C10H14N2O2S', 'peptide', '生物素（酰胺连接）', ''],
    ['fitc', 'C21H11NO5S', 'peptide', 'FITC（硫脲连接）', '荧光标记肽'],
    ['dota', 'C16H26N4O7', 'peptide', 'DOTA（酰胺连接）', '放射性核素螯合剂'],
    ['nota', 'C12H19N3O5', 'peptide', 'NOTA（酰胺连接）', '放射性核素螯合剂'],
    ['dtpa', 'C14H21N3O9', 'peptide', 'DTPA（酰胺连接）', '放射性核素螯合剂'],
    ['galnac', 'C8H13NO5', 'dna rna ps_dna ps_rna', 'GalNAc（N-乙酰半乳糖胺）',
     'siRNA 肝靶向配体，常为三价；少一个糖是常见相关物质']
  ].forEach(function (c) {
    CONJ_LIB[c[0]] = {id: c[0], delta: c[1], classes: c[2].split(' '), name_zh: c[3], name_en: '',
                      note_zh: c[4] || null};
  });
  // the peptide synthesis schemes and protecting groups (lcmsdeconv.chem.peptide_library:
  // SYNTHESIS_SCHEMES, PROTECTING_GROUPS; the same ids, deltas and names)
  var SCHEME_LIB = [
    ['fmoc', 'Fmoc/tBu', 1, '固相合成的主流路线，哌啶脱 Fmoc、TFA 裂解与脱支链保护，肽类药物多用此工艺'],
    ['boc', 'Boc/Bzl', 0, 'TFA 脱 Boc、HF 裂解与脱苄型保护，多见于早期工艺、难合成序列与部分硫酯片段'],
    ['unknown', '未知（由杂质推测）', 0, '来源不明的样品：同时列出两种工艺的保护基与特征副产物，再按命中情况推测工艺']
  ];
  var PG_LIB = [
    // id, delta, residues, scheme, default, n_term, backbone, name_zh
    ['tbu', 'C4H8', 'STYDE', 'fmoc', 1, 0, 0, '叔丁基（tBu / OtBu）'],
    ['boc', 'C5H8O2', 'KW', 'any', 1, 1, 0, '叔丁氧羰基（Boc）'],
    ['trt', 'C19H14', 'NQCH', 'fmoc', 1, 0, 0, '三苯甲基（Trt）'],
    ['pbf', 'C13H16O3S', 'R', 'fmoc', 1, 0, 0, 'Pbf（五甲基二氢苯并呋喃磺酰）'],
    ['fmoc', 'C15H10O2', '', 'fmoc', 1, 1, 0, 'Fmoc（芴甲氧羰基）'],
    ['acm', 'C3H5NO', 'C', 'any', 1, 0, 0, '乙酰氨基甲基（Acm）'],
    ['mtt', 'C20H16', 'K', 'fmoc', 0, 0, 0, '4-甲基三苯甲基（Mtt）'],
    ['mmt', 'C20H16O', 'KC', 'fmoc', 0, 0, 0, '4-甲氧基三苯甲基（Mmt）'],
    ['ivdde', 'C13H18O2', 'K', 'fmoc', 0, 0, 0, 'ivDde'],
    ['dde', 'C10H12O2', 'K', 'fmoc', 0, 0, 0, 'Dde'],
    ['alloc', 'C4H4O2', 'K', 'fmoc', 0, 1, 0, '烯丙氧羰基（Alloc）'],
    ['oall', 'C3H4', 'DE', 'fmoc', 0, 0, 0, '烯丙酯（OAll）'],
    ['stbu', 'C4H8S', 'C', 'fmoc', 0, 0, 0, '叔丁硫基（StBu）'],
    ['mob', 'C8H8O', 'C', 'fmoc', 0, 0, 0, '4-甲氧基苄基（Mob）'],
    ['hmb', 'C8H8O2', '', 'fmoc', 0, 0, 1, 'Hmb（主链酰胺保护）'],
    ['dmb', 'C9H10O2', '', 'fmoc', 0, 0, 1, 'Dmb（主链酰胺保护）'],
    ['psi_pro', 'C3H4', 'ST', 'fmoc', 0, 0, 0, '假脯氨酸（ΨMe,Me 噁唑烷）'],
    ['pmc', 'C14H18O3S', 'R', 'fmoc', 0, 0, 0, 'Pmc（五甲基色满磺酰）'],
    ['mtr', 'C10H12O3S', 'R', 'fmoc', 0, 0, 0, 'Mtr（甲氧基三甲基苯磺酰）'],
    ['bzl', 'C7H6', 'STYDEC', 'boc', 1, 0, 0, '苄基（Bzl / OBzl）'],
    ['cbz', 'C8H6O2', 'K', 'boc', 1, 1, 0, '苄氧羰基（Z / Cbz）'],
    ['cl_z', 'C8H5ClO2', 'K', 'boc', 1, 0, 0, '2-氯苄氧羰基（2-Cl-Z）'],
    ['br_z', 'C8H5BrO2', 'Y', 'boc', 1, 0, 0, '2-溴苄氧羰基（2-Br-Z）'],
    ['tos', 'C7H6O2S', 'RH', 'boc', 1, 0, 0, '对甲苯磺酰（Tos）'],
    ['ochex', 'C6H10', 'D', 'boc', 1, 0, 0, '环己酯（OcHex）'],
    ['mebzl', 'C8H8', 'C', 'boc', 1, 0, 0, '4-甲基苄基（4-MeBzl）'],
    ['formyl', 'CO', 'W', 'boc', 1, 0, 0, '甲酰基（For）'],
    ['bom', 'C8H8O', 'H', 'boc', 1, 0, 0, '苄氧甲基（Bom）'],
    ['dnp', 'C6H2N2O4', 'H', 'boc', 0, 0, 0, '2,4-二硝基苯基（Dnp）'],
    ['mts', 'C9H10O2S', 'R', 'boc', 0, 0, 0, '均三甲苯磺酰（Mts）'],
    ['xan', 'C13H8O', 'NQ', 'boc', 0, 0, 0, '呫吨基（Xan）']
  ];
  var POS_ZH = {five_prime: "5' 端（five_prime）", three_prime: "3' 端（three_prime）"};
  var KIND_ZH = {average: '平均', mono: '单同位素'};

  function residueEntry(r) {
    var mm = masses(parseFormula(r.formula));
    return Object.assign({}, r, {mono: mm[0], average: mm[1]});
  }
  // a formula target's common transformation products and its groups' products (the engine's
  // chem/small_molecule_library; a shortened copy): [id, label, gain, loss]
  var SM_TRANSFORMS = [
    ['oxidation', '+O（氧化、羟基化或 N-氧化）', 'O', ''], ['dioxidation', '+2O（两次氧化）', 'O2', ''],
    ['dehydrogenation', '−2H（脱氢、芳构化）', '', 'H2'], ['hydrogenation', '+2H（加氢、还原）', 'H2', ''],
    ['hydrolysis', '+H2O（水解开环或加水）', 'H2O', ''], ['dehydration', '−H2O（脱水、环化）', '', 'H2O'],
    ['demethylation', '−CH2（脱甲基、甲酯水解）', '', 'CH2'], ['methylation', '+CH2（甲基化、甲酯）', 'CH2', ''],
    ['decarboxylation', '−CO2（脱羧）', '', 'CO2'], ['dechlorination', 'Cl→H（脱氯）', 'H', 'Cl'],
    ['debromination', 'Br→H（脱溴）', 'H', 'Br'], ['chloro_hydrolysis', 'Cl→OH（氯被羟基取代）', 'HO', 'Cl']
  ];
  var SM_GROUP_LIB = [
    ['Boc', 'Boc（叔丁氧羰基）', [['脱 Boc（−C5H8O2）', 'C5H8O2'], ['Boc 失去叔丁基（−C4H8，成氨基甲酸）', 'C4H8']]],
    ['tBu', '叔丁酯或叔丁醚（tBu）', [['脱叔丁基（−C4H8）', 'C4H8']]],
    ['Cbz', 'Cbz（苄氧羰基）', [['脱 Cbz（−C8H6O2）', 'C8H6O2']]],
    ['Fmoc', 'Fmoc', [['脱 Fmoc（−C15H10O2）', 'C15H10O2']]],
    ['Bn', '苄基（Bn）', [['脱苄基（−C7H6）', 'C7H6']]],
    ['Ac', '乙酰基（Ac）', [['脱乙酰基（−C2H2O）', 'C2H2O']]],
    ['TMS', 'TMS（三甲基硅基）', [['脱 TMS（−C3H8Si）', 'C3H8Si']]],
    ['TBS', 'TBS/TBDMS（叔丁基二甲基硅基）', [['脱 TBS（−C6H14Si）', 'C6H14Si']]],
    ['Bpin', 'Bpin（硼酸频哪醇酯）', [['Bpin→B(OH)2（频哪醇酯水解，−C6H10）', 'C6H10'],
                                   ['Bpin→H（质子化脱硼，−C6H11BO2）', 'C6H11BO2']]]
  ];
  /** The related forms of a formula target: transformations the formula allows, then groups. */
  function smallMoleculeRelated(comp, spec) {
    var out = [];
    function parse(f) { return f ? parseFormula(f) : {}; }
    function has(loss) {
      var l = parse(loss);
      return Object.keys(l).every(function (el) { return (comp[el] || 0) >= l[el]; });
    }
    function push(id, label, gain, loss) {
      if (!has(loss)) return;
      var g = masses(parse(gain)), l = masses(parse(loss));
      out.push({kind: 'sm_' + id, label_zh: '目标分子 ' + label, delta: g[0] - l[0],
                delta_average: g[1] - l[1]});
    }
    if (spec.transformations === 'none') return out;
    SM_TRANSFORMS.forEach(function (x) { push(x[0], x[1], x[2], x[3]); });
    (spec.groups || []).forEach(function (id) {
      var g = SM_GROUP_LIB.find(function (e) { return e[0].toLowerCase() === String(id).toLowerCase(); });
      if (g) g[2].forEach(function (p, i) { push(g[0] + '_' + i, p[0], '', p[1]); });
    });
    return out;
  }
  function library() {
    var all = Object.keys(RES).map(function (k) { return residueEntry(RES[k]); });
    return {
      residues: all.filter(function (r) { return r.group !== 'spacer'; }),
      spacers: all.filter(function (r) { return r.group === 'spacer'; }),
      end_groups: Object.keys(END_LIB).map(function (k) {
        var e = END_LIB[k], net = parseFormula(e.net_formula), mm = masses(net);
        return Object.assign({}, e, {r_formula: formulaText(add(clone(net), {H: 1})), net_mono: mm[0], net_average: mm[1]});
      }),
      conjugate_groups: Object.keys(CONJ_LIB).map(function (k) {
        var c = CONJ_LIB[k], d = parseFormula(c.delta), dm = masses(d);
        return {id: c.id, name_zh: c.name_zh, name_en: c.name_en, classes: c.classes.slice(),
                note_zh: c.note_zh, delta_formula: formulaText(d), delta_mono: dm[0],
                delta_average: dm[1], impurities: []};
      }),
      synthesis_schemes: SCHEME_LIB.map(function (s) {
        return {id: s[0], name_zh: s[1], name_en: s[1], default: !!s[2], note_zh: s[3]};
      }),
      protecting_groups: PG_LIB.map(function (g) {
        var d = parseFormula(g[1]), dm = masses(d);
        return {id: g[0], name_zh: g[7], name_en: g[0], scheme: g[3], residues: g[2],
                n_term: !!g[5], backbone: !!g[6], default: !!g[4], basis_zh: null,
                delta_formula: formulaText(d), delta_mono: dm[0], delta_average: dm[1]};
      }),
      glycans: GLYCAN_LIB.map(function (g) {
        var f = glycanFormula(g[0]), mm = masses(f);
        return {id: g[0], name_zh: g[1], kind: g[3], kind_zh: (GLYCAN_KINDS.filter(function (k) { return k[0] === g[3]; })[0] || [])[1],
                composition: Object.assign({}, g[2]), formula: Object.keys(f).length ? formulaText(f) : '',
                mono: mm[0], average: mm[1], 'default': !!g[4], note_zh: g[5]};
      }),
      glycan_kinds: GLYCAN_KINDS.map(function (k) { return {id: k[0], name_zh: k[1]}; }),
      payload_attachments: ATTACH_LIB.map(function (a) {
        var d = a[3] ? extraFormula(a[3]) : {}, dm = masses(d);
        return {id: a[0], name_zh: a[1], name_en: a[2], delta_formula: a[3] || '',
                delta_mono: dm[0], delta_average: dm[1], 'default': !!a[4], note_zh: a[5]};
      }),
      glycan_defaults: {glycan: DEFAULT_GLYCAN,
                        glycans: GLYCAN_LIB.filter(function (g) { return g[4]; }).map(function (g) { return g[0]; }),
                        max_dar: DEFAULT_MAX_DAR, max_dar_limit: 32, max_sites: 12, combo_sites: MAX_COMBO_SITES},
      small_molecule_groups: SM_GROUP_LIB.map(function (g) {
        return {id: g[0], name_zh: g[1], products: g[2].map(function (p) {
          return {label_zh: p[0], delta_formula: '-' + p[1]};
        })};
      }),
      styles: []
    };
  }
  function libEnd(name) {
    var v = String(name || '').trim(), lo = v.toLowerCase();
    if (END_LIB[v]) return END_LIB[v];
    return Object.keys(END_LIB).map(function (k) { return END_LIB[k]; }).find(function (e) {
      return e.aliases.some(function (a) { return a.length >= 3 ? a.toLowerCase() === lo : a === v; });
    }) || null;
  }
  /** Gains in Hill order, then '-' and the losses ('C6H14NO3P', 'C2H4-H2O'). */
  function netText(c) {
    var plus = {}, minus = {};
    Object.keys(c).forEach(function (e) { if (c[e] > 0) plus[e] = c[e]; else if (c[e] < 0) minus[e] = -c[e]; });
    var t = formulaText(plus);
    return Object.keys(minus).length ? t + '-' + formulaText(minus) : (t || '0');
  }

  // A SMILES of an end group without aromatic atoms: atoms (organic subset, brackets with H and
  // charge), bonds, branches, ring closures and '.'; '*' is the oligo's terminal oxygen.
  var SMI_VAL = {B: [3], C: [4], N: [3, 5], O: [2], P: [3, 5], S: [2, 4, 6], F: [1], Cl: [1], Br: [1], I: [1]};
  function smilesEndGroup(text) {
    var s = String(text || '').normalize('NFKC').trim();
    if (!s) throw 'SMILES 为空。';
    if (/\s/.test(s)) throw 'SMILES 中间不能有空格或换行（一个 SMILES 须连续书写）。';
    var atoms = [], bonds = [], stack = [], prev = -1, bond = 1, rings = {}, part = 0, i = 0;
    function at(pos) { return 'SMILES 第 ' + (pos + 1) + ' 个字符：'; }
    function addAtom(a, pos) {
      a.part = part; a.bonds = 0;
      atoms.push(a);
      var k = atoms.length - 1;
      if (prev >= 0) bonds.push([prev, k, bond]);
      else if (bond !== 1) throw at(pos) + '键符号前面没有原子。';
      prev = k; bond = 1;
      return k;
    }
    while (i < s.length) {
      var c = s[i];
      if (c === '(') { if (prev < 0) throw at(i) + "'(' 前面须是原子。"; stack.push(prev); i++; continue; }
      if (c === ')') { if (!stack.length) throw at(i) + "多余的 ')'。"; prev = stack.pop(); i++; continue; }
      if (c === '=' || c === '#' || c === '-' || c === '/' || c === '\\') { bond = c === '=' ? 2 : c === '#' ? 3 : 1; i++; continue; }
      if (c === '.') { if (prev < 0) throw at(i) + "'.' 前面须是原子。"; prev = -1; part++; i++; continue; }
      if (/[0-9%]/.test(c)) {
        var num = c;
        if (c === '%') { num = s.substr(i + 1, 2); if (!/^\d\d$/.test(num)) throw at(i) + "'%' 后须是两位数字（%10–%99）。"; i += 3; } else i++;
        if (prev < 0) throw at(i - 1) + '环闭合编号前面须是原子。';
        if (rings[num]) { bonds.push([rings[num][0], prev, Math.max(rings[num][1], bond)]); delete rings[num]; }
        else rings[num] = [prev, bond];
        bond = 1;
        continue;
      }
      if (c === '*') { addAtom({el: '*', h: 0, q: 0, bracket: true}, i); i++; continue; }
      if (c === '[') {
        var j = s.indexOf(']', i);
        if (j < 0) throw at(i) + "'[' 没有对应的 ']'。";
        var m = /^(\d*)(\*|[A-Z][a-z]?)(@*(?:TH|AL|SP|TB|OH)?\d*)?(?:H(\d?))?(\+\d*|-\d*|\++|-+)?(?::\d+)?$/.exec(s.slice(i + 1, j));
        if (!m) throw at(i) + "方括号原子 '[" + s.slice(i + 1, j) + "]' 的写法无效。";
        if (m[2] !== '*' && !EL[m[2]]) throw at(i) + "方括号内无法识别的元素符号 '" + m[2] + "'。";
        var q = 0, qs = m[5] || '';
        if (qs) q = /\d/.test(qs) ? (qs[0] === '+' ? 1 : -1) * Number(qs.slice(1)) : (qs[0] === '+' ? qs.length : -qs.length);
        addAtom({el: m[2], h: m[4] === undefined ? 0 : (m[4] === '' ? 1 : Number(m[4])), q: q, bracket: true}, i);
        i = j + 1;
        continue;
      }
      var two = s.substr(i, 2);
      if (two === 'Cl' || two === 'Br') { addAtom({el: two, bracket: false}, i); i += 2; continue; }
      if (/[BCNOPSFI]/.test(c)) { addAtom({el: c, bracket: false}, i); i++; continue; }
      if (/[bcnops]/.test(c)) throw at(i) + '示例引擎不读芳香（小写）原子：请写成单双键交替的形式。';
      throw at(i) + "无法识别的字符 '" + c + "'。";
    }
    if (stack.length) throw "SMILES 括号不配对：缺少 ')'。";
    var open = Object.keys(rings);
    if (open.length) throw 'SMILES 环闭合编号 ' + open[0] + ' 没有闭合。';
    bonds.forEach(function (b) { atoms[b[0]].bonds += b[2]; atoms[b[1]].bonds += b[2]; });
    var stars = [];
    atoms.forEach(function (a, k) {
      if (a.el === '*') { stars.push(k); return; }
      if (a.bracket) return;
      var vs = SMI_VAL[a.el], v = vs.find(function (x) { return x >= a.bonds; });
      if (v === undefined) throw 'SMILES 原子 ' + a.el + ' 连了 ' + a.bonds + ' 个键，超过允许的化合价（' + vs[vs.length - 1] + '）。';
      a.h = v - a.bonds;
    });
    if (stars.length !== 1) throw 'SMILES 端基须恰好有一个连接点 *（这里有 ' + stars.length + ' 个）。';
    var star = stars[0], link = bonds.filter(function (b) { return b[0] === star || b[1] === star; });
    if (link.length !== 1) throw 'SMILES 连接点 * 须恰好连一个原子（这里连了 ' + link.length + ' 个）。';
    if (link[0][2] !== 1) throw 'SMILES 连接点 * 只能以单键相连。';
    var attach = atoms[link[0][0] === star ? link[0][1] : link[0][0]];
    var r = {}, charge = 0, parts = {};
    atoms.forEach(function (a, k) {
      parts[a.part] = true;
      if (k === star || a.part !== atoms[star].part) return;
      r[a.el] = (r[a.el] || 0) + 1;
      if (a.h) r.H = (r.H || 0) + a.h;
      charge += a.q || 0;
    });
    return {r: r, charge: charge, attach: attach.el, dropped: Object.keys(parts).length - 1};
  }

  /** One end_groups entry as the engine's details.end_group_defs gives it (plus _net). */
  function evalDef(name, def) {
    var out = {type: null, definition: null, r_formula: null, charge: null, net_formula: null, net_mono: null,
               net_average: null, attach_atom: null, mass_only: false, mass_kind: null, ok: false, errors_zh: [],
               warnings_zh: [], used: false};
    var shown = "端基 '" + name + "'";
    if (!/^[A-Za-z][A-Za-z0-9_+.()-]{0,39}$/.test(name)) {
      out.errors_zh.push('端基名称 \'' + name + '\' 无效：须为 1–40 个字符，以字母开头，只含字母、数字和 _ + . ( ) -。');
      return out;
    }
    def = def && typeof def === 'object' ? def : {};
    var keys = ['smiles', 'r_formula', 'net_formula', 'name', 'mass'].filter(function (k) {
      return def[k] !== undefined && def[k] !== null && String(def[k]).trim() !== '';
    });
    var present = ['smiles', 'r_formula', 'net_formula', 'name', 'mass'].filter(function (k) { return def[k] !== undefined && def[k] !== null; });
    if (!keys.length && present.length === 1) {   // one way chosen and left empty: as the engine says it
      var FZ = {smiles: ' SMILES ', r_formula: ' R 分子式', net_formula: '净增组成', name: '库中名称', mass: '质量'};
      out.errors_zh.push(shown + ' 的' + FZ[present[0]] + '为空：请填写' + (present[0] === 'mass' ? '（Da）' : '') + '。');
      return out;
    }
    if (keys.length !== 1) {
      out.errors_zh.push(shown + ' 须用以下一种方式定义（只填一项）：SMILES、R 的分子式、净增组成、库中名称或质量。');
      return out;
    }
    var k = keys[0], v = def[k], net = null;
    out.type = k;
    out.definition = v;
    try {
      if (k === 'smiles') {
        var g = smilesEndGroup(v);
        out.r_formula = formulaText(g.r); out.charge = g.charge; out.attach_atom = g.attach;
        net = add(clone(g.r), {H: -1 - g.charge});
        if (g.attach === 'O') out.warnings_zh.push(shown + ' 中与 * 相连的是氧原子：* 已代表寡核苷酸末端的氧，这样会多算一个 O（形成 O–O 键）。例如 5\'-磷酸应写成 *P(=O)(O)O。');
        if (g.charge) out.warnings_zh.push(shown + ' 带 ' + (g.charge > 0 ? '+' : '') + g.charge + ' 电荷：按' + (g.charge > 0 ? '失去' : '得到') + ' ' + Math.abs(g.charge) + ' 个质子后的中性形式计算（净增 ' + netText(net) + '）。SMILES 中不要写反离子。');
        if (g.dropped) out.warnings_zh.push(shown + ' 的 SMILES 中有 ' + g.dropped + ' 个不含连接点 * 的部分（如反离子），已忽略。');
      } else if (k === 'r_formula') {
        var rf = parseFormula(v);
        out.r_formula = formulaText(rf); out.charge = 0;
        net = add(clone(rf), {H: -1});
      } else if (k === 'net_formula') {
        net = extraFormula(v);
      } else if (k === 'name') {
        var lib = libEnd(v);
        if (!lib) throw shown + ' 引用的库中名称 \'' + v + '\' 不存在。';
        net = parseFormula(lib.net_formula);
        out.r_formula = formulaText(add(clone(net), {H: 1})); out.charge = 0;
      } else {
        var n = Number(v), mk = def.mass_kind === 'mono' ? 'mono' : 'average';
        if (!isFinite(n) || Math.abs(n) > 1e5) throw shown + ' 的质量须是 −100000 到 100000 之间的数（Da）。';
        out.mass_only = true; out.mass_kind = mk; out.ok = true;
        out[mk === 'mono' ? 'net_mono' : 'net_average'] = n;
        return out;
      }
    } catch (e) {
      var msg = typeof e === 'string' ? e : String(e && e.message || e);
      out.errors_zh.push(msg.indexOf(shown) === 0 ? msg : shown + '：' + msg);
      return out;
    }
    var mm = masses(net);
    out.net_formula = netText(net); out.net_mono = mm[0]; out.net_average = mm[1]; out.ok = true;
    Object.defineProperty(out, '_net', {value: net, enumerable: false});
    return out;
  }

  function normSeq(text) {
    var t = String(text === null || text === undefined ? '' : text).normalize('NFKC');
    t = t.replace(/[’′‘´`]/g, "'").replace(/[‐-―−]/g, '-').replace(/[∗⁎✱]/g, '*');
    return t.replace(/[​-‍⁠﻿­]/g, '').replace(/\s+/g, ' ').trim();
  }
  /** An end-group word: a user name (any case) or a library group (ids; aliases of three or more
   *  characters in any case, shorter ones exactly). */
  function endWord(word, users) {
    var lo = word.toLowerCase();
    var u = (users || []).find(function (n) { return n.toLowerCase() === lo; });
    if (u) return {user: u};
    var lib = libEnd(word);
    return lib ? {lib: lib.id} : null;
  }

  /** The token reading of a sequence: {ok, errors, normalized, tokens, units, marks, end5, end3,
   *  unknown_tokens}. */
  function oligoRead(text, bb, users) {
    var t = normSeq(text), errs = [], items = [], m;
    var lo = 0, hi = t.length;
    if ((m = /^5'-?/.exec(t))) lo = m[0].length;
    if ((m = /-?3'$/.exec(t)) && m.index >= lo) hi = m.index;
    // '*' separates words as a space does (dG*dA*dC reads as dG, *, dA, *, dC)
    var re = /\*|[^\s*]+/g, w, seg = t.slice(0, hi);
    re.lastIndex = lo;
    function star(p) { items.push({role: 'star', text: '*', start: p, end: p + 1}); }
    while ((w = re.exec(seg))) {
      if (w[0] === '*') { star(w.index); continue; }
      var core = w[0], it = {text: core, start: w.index, end: w.index + core.length};
      var id = RES_ALIAS[core] || RES_PLAIN[bb || 'dna'][core] || (!bb && RES_PLAIN.rna[core]);
      var eg = id ? null : endWord(core, users);
      it.role = id ? 'residue' : eg ? 'end' : 'unknown';
      if (id) it.id = id;
      if (eg) it.eg = eg;
      items.push(it);
    }
    var words = items.filter(function (x) { return x.role !== 'star'; });
    var first = -1, last = -1;
    words.forEach(function (x, k) { if (x.role === 'residue') { if (first < 0) first = k; last = k; } });
    var end5 = null, end3 = null, unknown = [];
    words.forEach(function (x, k) {
      if (x.role === 'residue') return;
      var where = first >= 0 && k < first ? "5'" : first >= 0 && k > last ? "3'" : 'internal';
      if (where !== 'internal' && k !== (where === "5'" ? 0 : words.length - 1)) {
        var other = where === "5'" ? words[0] : words[words.length - 1];
        errs.push(where + ' 端写了两个端基（\'' + (where === "5'" ? other.text : x.text) + '\' 和 \'' + (where === "5'" ? x.text : other.text) +
                  '\'）：每端只能有一个端基；组合结构请定义为一个端基。');
        return;
      }
      if (x.role === 'unknown') {
        var hint = where === 'internal'
          ? '无法识别的记号 \'' + x.text + '\'（第 ' + (x.start + 1) + ' 个字符起）。修饰核苷酸可写成 dMeC（5-甲基-dC）、mA 或 oA（2\'-OMe）、fA（2\'-F）、+A（LNA）、eA（MOE）等，见“可用的记号”。'
          : '序列' + (where === "5'" ? '开头' : '末尾') + '的 \'' + x.text + '\' 不是库中的核苷酸或端基：如为端基（偶联物），请在“端基定义”中以名称 \'' + x.text + '\' 定义（SMILES、R 的分子式、净增组成或质量）。';
        errs.push(hint);
        unknown.push({text: x.text, start: x.start, end: x.end, where: where, hint_zh: hint});
      } else if (where === 'internal') {
        errs.push('链中间的 \'' + x.text + '\' 不是核苷酸或间隔臂：端基只能写在 5\' 端或 3\' 端；链中间只接受库中的核苷酸和间隔臂（SpC3、Sp9、Sp18、dSpacer）。');
      } else {
        x.role = where === "5'" ? 'end5' : 'end3';
        x.ref = where === "5'" ? 'five_prime' : 'three_prime';
        if (where === "5'") end5 = x; else end3 = x;
      }
    });
    var units = [], marks = [], stars = 0, prev = null;
    function starEnd(e) {
      return '\'*\' 位于端基 \'' + e.text + '\' 与核苷酸之间：端基与链之间的连接属于端基本身（例如 5\'-硫代磷酸请选端基“硫代磷酸”），不能用 \'*\' 标记。';
    }
    items.forEach(function (x) {
      if (x.role === 'star') { stars++; x.ref = null; return; }
      if (x.role === 'residue') {
        if (stars && !units.length) errs.push(prev && prev.role === 'end5' ? starEnd(prev) : '第一个核苷酸前的 \'*\' 没有对应的连接（\'*\' 标记它前后两个核苷酸之间的连接）。');
        else if (stars > 1) errs.push('同一个连接标了两个 \'*\'（第 ' + units.length + ' 个连接）。');
        if (units.length) marks.push(stars > 0);
        x.ref = units.length;
        units.push(x);
      } else if (stars && units.length) {
        errs.push(x.role === 'end3' ? starEnd(x) : '最后一个核苷酸后的 \'*\' 没有对应的连接。');
      }
      if (x.role !== 'residue' && x.ref === undefined) x.ref = null;
      stars = 0;
      prev = x;
    });
    if (stars && units.length) errs.push('最后一个核苷酸后的 \'*\' 没有对应的连接。');
    if (!units.length && !unknown.length) errs.push('序列中没有核苷酸。');
    var tokens = items.map(function (x) { return {text: x.text, start: x.start, end: x.end, ref: x.ref === undefined ? null : x.ref, role: x.role === 'end' ? 'unknown' : x.role}; });
    return {ok: !errs.length, errors: errs, normalized: t, tokens: tokens, units: units, marks: marks, end5: end5, end3: end3,
            unknown_tokens: unknown};
  }

  /** The words of plain one-letter text, as the token reader gives them. */
  function letterTokens(text) {
    var out = [];
    String(text || '').replace(/\S/g, function (c, i) {
      if (c === '*') out.push({role: 'star', text: c, start: i, end: i + 1});
      else if (/[A-Za-z]/.test(c)) out.push({role: 'residue', text: c, start: i, end: i + 1});
      return c;
    });
    return out;
  }
  /** The end group at one end: null (OH) or {builtin|lib|user, name}. */
  function resolveEnd(pos, value, token, defs, errs) {
    var v = String(value === null || value === undefined ? '' : value).trim(), field = null;
    if (v && !/^(OH|hydroxyl|none|羟基|无)$/i.test(v)) {
      if (/^(phosphate|p|po4|phos|磷酸)$/i.test(v)) field = {builtin: 'phosphate'};
      else field = endWord(v, Object.keys(defs));
      if (!field) errs.push(POS_ZH[pos] + '填写的 \'' + v + '\' 不是库中的端基，也未在“端基定义”中定义。');
    }
    var tok = token ? token.eg : null;
    if (field && tok && JSON.stringify(field) !== JSON.stringify(tok) && !(field.builtin && tok.lib === 'phosphate')) {
      errs.push('序列' + (pos === 'five_prime' ? '开头' : '末尾') + '写了 ' + (pos === 'five_prime' ? "5'" : "3'") + ' 端基 \'' + token.text +
                '\'，而 ' + POS_ZH[pos] + '选的是 \'' + v + '\'：只保留一处。');
    }
    var g = tok || field;
    if (g && g.lib === 'phosphate') g = {builtin: 'phosphate'};
    if (g && g.lib) {
      var e = END_LIB[g.lib], end = pos === 'five_prime' ? "5'" : "3'";
      // named as the engine names a library entry: the text in the sequence, else its first alias
      if (e.ends.indexOf(end) < 0) errs.push('端基 \'' + (token ? token.text : e.aliases[0] || v) + '\' 只能用于 ' + e.ends[0] + ' 端。');
    }
    if (g) g.given_in = tok ? 'sequence' : 'field';
    return g || null;
  }

  /** The nucleic-acid part of compute(): {comp, massOnly, desc, details, related}; throws a
   *  string, or {errors, details} for a reading that failed. */
  function oligoTarget(spec, warns) {
    var bb = spec.backbone === 'rna' ? 'rna' : 'dna';
    var conv = spec.linkage_convention || 'star_ps';
    if (conv !== 'star_ps' && conv !== 'star_po') throw '连接约定（linkage_convention）只能是 star_ps 或 star_po。';
    var defsIn = spec.end_groups && typeof spec.end_groups === 'object' ? spec.end_groups : {};
    var defs = {}, anyDefs = Object.keys(defsIn).length > 0;
    Object.keys(defsIn).forEach(function (n) { defs[n] = evalDef(n, defsIn[n]); });
    var given = spec.ps_count === undefined || spec.ps_count === null || spec.ps_count === '' ? null : Number(spec.ps_count);
    var counts = {}, codeCounts = {}, n = 0, ps = 0, known = true, links = [], det = {}, comp = {}, tokenPath = false, read = null;
    var seqText = String(spec.sequence || '');
    if (spec.kind === 'oligo_sequence') {
      tokenPath = conv === 'star_po' || !/^[ACGTUacgtu*\s\-_]*$/.test(seqText);
      if (!tokenPath) {
        var s = seqText.toUpperCase().replace(/[\s\-_]+/g, '');
        var stars = (s.match(/\*/g) || []).length;
        if (stars && given && given !== stars) throw '硫代连接数（ps_count = ' + given + '）与序列中 \'*\' 的个数（' + stars + '）不一致';
        if (stars && given === 0) warns.push('序列中有 ' + stars + ' 个 \'*\'：按序列计硫代连接数（未采用填写的 0）。');
        ps = stars || given || 0;
        var letters = s.replace(/\*/g, '');
        letters.split('').forEach(function (L) {
          if (!NUC[bb][L]) throw '序列中有无法识别的碱基：' + L;
          counts[L] = (counts[L] || 0) + 1;
          n++;
        });
        // the linkage before each letter after the first: PS where a '*' stands before it
        var ls = s.replace(/[^*A-Z]/g, ''), seen = 0, cur = false;
        for (var q = 0; q < ls.length; q++) {
          if (ls[q] === '*') { cur = true; continue; }
          if (seen) links.push(cur ? 'PS' : 'PO');
          seen++;
          cur = false;
        }
        known = stars > 0 || ps === 0 || ps === n - 1;
        if (!stars && ps === n - 1) links = links.map(function () { return 'PS'; });
        if (!known) warns.push('序列中未用 \'*\' 标出硫代位置：质量按硫代连接数计算，但无法确定 5\'/3\' 端缺一个核苷酸的产物含几个硫代，这两项未列出。');
      } else {
        read = oligoRead(seqText, spec.backbone ? bb : null, Object.keys(defs));
        var fail = function (errors) {
          var d = {notation: 'tokens', normalized: read.normalized, tokens: read.tokens, unknown_tokens: read.unknown_tokens};
          if (anyDefs) d.end_group_defs = defs;
          return {errors: errors, details: d};
        };
        if (!read.ok) throw fail(read.errors);
        n = read.units.length;
        read.units.forEach(function (u) { counts[u.id] = (counts[u.id] || 0) + 1; });
        var marked = read.marks.filter(Boolean).length;
        if (conv === 'star_po') {
          ps = read.marks.length - marked;
          if (given !== null && given !== ps) throw fail(['连接约定为 \'*\' = PO 时，硫代连接数由序列确定（' + ps + '），不能另填 ' + given + '。']);
          links = read.marks.map(function (x) { return x ? 'PO' : 'PS'; });
        } else if (marked) {
          if (given && given !== marked) throw fail(['硫代连接数（ps_count = ' + given + '）与序列中 \'*\' 的个数（' + marked + '）不一致']);
          if (given === 0) warns.push('序列中有 ' + marked + ' 个 \'*\'：按序列计硫代连接数（未采用填写的 0）。');
          ps = marked;
          links = read.marks.map(function (x) { return x ? 'PS' : 'PO'; });
        } else {
          ps = given || 0;
          known = ps === 0 || ps === n - 1;
          links = read.marks.map(function () { return ps === n - 1 && n > 1 ? 'PS' : 'PO'; });
          if (!known) warns.push('序列中未用 \'*\' 标出硫代位置：质量按硫代连接数计算，但无法确定 5\'/3\' 端缺一个核苷酸的产物含几个硫代，这两项未列出。');
        }
      }
    } else {
      // letters of the backbone, or residue codes of the library (dMeC, mA, …), as the engine reads them
      Object.keys(spec.composition || {}).forEach(function (L) {
        var c = Number(spec.composition[L]) || 0;
        if (NUC[bb][L]) counts[L] = (counts[L] || 0) + c;
        else if (RES_ALIAS[L]) codeCounts[RES_ALIAS[L]] = (codeCounts[RES_ALIAS[L]] || 0) + c;
        else throw (bb === 'rna' ? 'RNA' : 'DNA') + ' 中没有碱基 ' + L;
        n += c;
      });
      ps = Number(spec.ps_count) || 0;
    }
    if (n < 1) throw '至少需要一个碱基';
    if (ps > n - 1) throw 'PS 个数（' + ps + '）不能多于连接数（' + (n - 1) + '）';
    Object.keys(counts).forEach(function (k) { add(comp, parseFormula(tokenPath ? RES[k].formula : NUC[bb][k]), counts[k]); });
    Object.keys(codeCounts).forEach(function (k) { add(comp, parseFormula(RES[k].formula), codeCounts[k]); counts[k] = codeCounts[k]; });
    add(comp, {H: 2, O: 1});
    add(comp, {H: 1, P: 1, O: 3}, -1);
    add(comp, {O: -ps, S: ps});

    // end groups
    var errs = [], ends = {}, massOnly = null, badEnds = [];
    var e0 = errs.length;
    ends.five_prime = resolveEnd('five_prime', spec.five_prime, read && read.end5, defs, errs);
    if (errs.length > e0) badEnds.push('five_prime');
    e0 = errs.length;
    ends.three_prime = resolveEnd('three_prime', spec.three_prime, read && read.end3, defs, errs);
    if (errs.length > e0) badEnds.push('three_prime');
    var egOut = {};
    ['five_prime', 'three_prime'].forEach(function (pos) {
      var g = ends[pos];
      if (!g) return;
      if (g.builtin) { add(comp, {H: 1, P: 1, O: 3}); return; }
      if (g.lib) {
        var e = END_LIB[g.lib], net = parseFormula(e.net_formula), mm = masses(net);
        add(comp, net);
        egOut[pos] = {name: e.id, source: 'library', id: e.id, name_zh: e.name_zh, given_in: g.given_in, definition: e.smiles,
                      type: 'library', r_formula: formulaText(add(clone(net), {H: 1})), charge: 0, attach_atom: 'P',
                      mass_only: false, mass_kind: null, net_formula: e.net_formula, net_mono: mm[0], net_average: mm[1]};
        return;
      }
      var d = defs[g.user];
      d.used = true;
      if (!d.ok) { d.errors_zh.forEach(function (x) { errs.push(x); }); if (badEnds.indexOf(pos) < 0) badEnds.push(pos); return; }
      d.warnings_zh.forEach(function (x) { warns.push(x); });
      if (d.mass_only) {
        if (massOnly && massOnly.kind !== d.mass_kind) errs.push('5\' 端和 3\' 端的端基都只给出质量，且质量类型不同（平均/单同位素）：无法合并计算。');
        massOnly = {kind: d.mass_kind, value: (massOnly ? massOnly.value : 0) + (d.mass_kind === 'mono' ? d.net_mono : d.net_average)};
        warns.push('端基 \'' + g.user + '\' 只给出质量：没有组成，因此只有' + KIND_ZH[d.mass_kind] + '质量，没有同位素分布。');
      } else add(comp, d._net);
      egOut[pos] = Object.assign({name: g.user, source: 'user', id: null, name_zh: null, given_in: g.given_in}, {
        definition: d.definition, type: d.type, r_formula: d.r_formula, charge: d.charge, attach_atom: d.attach_atom,
        mass_only: d.mass_only, mass_kind: d.mass_kind, net_formula: d.net_formula, net_mono: d.net_mono, net_average: d.net_average});
    });
    Object.keys(defs).forEach(function (name) {
      var d = defs[name];
      if (!d.used && !d.ok) warns.push('端基定义有误（未使用）：' + d.errors_zh[0]);
    });
    if (errs.length) {
      // as the engine: the sequence's words stay readable, the failed ends are named
      var dd = read ? {notation: 'tokens', normalized: read.normalized, tokens: read.tokens, unknown_tokens: []}
        : spec.kind === 'oligo_sequence' ? {notation: 'tokens', normalized: seqText.trim(), tokens: letterTokens(seqText), unknown_tokens: []} : {};
      if (badEnds.length) dd.bad_ends = badEnds.slice().sort();
      if (anyDefs) dd.end_group_defs = defs;
      throw {errors: errs, details: dd};
    }

    var endName = function (pos) {
      var g = ends[pos], p = pos === 'five_prime' ? "5'" : "3'";
      if (!g) return p + '-OH';
      if (g.builtin) return p + '-磷酸';
      if (g.lib) return p + '-' + END_LIB[g.lib].name_zh;
      var d = defs[g.user];
      return p + '-' + g.user + (d.mass_only ? '（仅给出质量：净增 ' + (d.mass_kind === 'mono' ? d.net_mono : d.net_average).toFixed(2) + ' Da，' + KIND_ZH[d.mass_kind] + '）' : '');
    };
    var fieldOf = function (pos) {
      var g = ends[pos];
      return !g ? 'OH' : g.builtin ? 'phosphate' : g.lib ? g.lib : g.user;
    };
    det = {backbone: bb, n_residues: n, n_linkages: Math.max(n - 1, 0), ps_count: ps, five_prime: fieldOf('five_prime'),
           three_prime: fieldOf('three_prime'), composition: counts};
    if (spec.kind === 'oligo_sequence') {
      det.ps_positions_known = known;
      det.linkages = links;
      if (tokenPath) {
        det.sequence = read.units.map(function (u, k) { return (k ? (links[k - 1] === 'PS' ? '*' : ' ') : '') + u.id; }).join('');
        det.notation = 'tokens';
        det.linkage_convention = conv;
        det.normalized = read.normalized;
        det.residues = read.units.map(function (u, k) {
          var r = RES[u.id];
          return {pos: k + 1, code: r.id, id: r.id, group: r.group, base_mod: false, name_zh: r.name_zh, label_en: r.label_en,
                  formula: r.formula, text: u.text, start: u.start, end: u.end};
        });
        det.tokens = read.tokens;
      } else det.sequence = seqText.toUpperCase().replace(/[\s\-_]+/g, '');
    }
    if (Object.keys(egOut).length) det.end_groups = egOut;
    if (anyDefs) det.end_group_defs = defs;
    var groups = tokenPath ? read.units.map(function (u) { return RES[u.id].group; }) : [bb];
    var prefix = groups.every(function (g) { return g === 'dna'; }) ? 'DNA ' : groups.every(function (g) { return g === 'rna'; }) ? 'RNA ' : '修饰';
    var desc = tokenPath
      ? prefix + '寡核苷酸，' + n + ' nt（序列给定），硫代（PS）连接 ' + ps + '/' + Math.max(n - 1, 0) + '，' + endName('five_prime') + '，' + endName('three_prime')
      : n + ' nt ' + (bb === 'rna' ? 'RNA' : 'DNA') + (ps ? '，PS ' + ps + ' 个' : '') +
        (ends.five_prime && !ends.five_prime.builtin ? '，' + endName('five_prime') : '') + (ends.three_prime && !ends.three_prime.builtin ? '，' + endName('three_prime') : '');
    var related = [];
    for (var k2 = 1; k2 <= Math.min(2, ps); k2++) related.push({label_zh: 'PS→PO ×' + k2, delta: -k2 * (EL.S[0] - EL.O[0]), delta_average: -k2 * (EL.S[1] - EL.O[1])});
    return {comp: comp, massOnly: massOnly, desc: desc, details: det, related: related};
  }

  /** details.reference and its warning, as the engine gives them. */
  function referenceCheck(spec, res, warns) {
    if (spec.reference_mass === undefined || spec.reference_mass === null || spec.reference_mass === '') return null;
    var r = Number(spec.reference_mass);
    if (typeof spec.reference_mass === 'boolean' || !isFinite(r) || r <= 0) throw '文献质量（reference_mass）须是正数（收到 \'' + spec.reference_mass + '\'）。';
    var kind = spec.reference_mass_kind === 'mono' ? 'mono' : 'average';
    var other = kind === 'mono' ? 'average' : 'mono';
    var got = kind === 'mono' ? res.mono_mass : res.average_mass;
    var ref = {mass: r, kind: kind, computed: got, delta_da: null, delta_ppm: null};
    if (got === null || got === undefined) {
      warns.push('无法与文献质量比较：目标只有' + KIND_ZH[other] + '质量。');
      return ref;
    }
    var d = got - r, tol = kind === 'mono' ? Math.max(0.05, 10e-6 * r) : Math.max(0.5, 50e-6 * r);
    ref.delta_da = d; ref.delta_ppm = 1e6 * d / r;
    if (Math.abs(d) > tol) {
      var sgn = function (x, dg) { return (x >= 0 ? '+' : '-') + Math.abs(x).toFixed(dg); };
      var msg = '计算的' + KIND_ZH[kind] + '质量与文献质量相差 ' + sgn(d, 2) + ' Da（' + sgn(ref.delta_ppm, 0) + ' ppm）。';
      var step = kind === 'mono' ? EL.S[0] - EL.O[0] : EL.S[1] - EL.O[1], k = Math.round(d / step);
      var nl = (res.details && res.details.n_linkages) || 0;
      var o = kind === 'mono' ? res.average_mass : res.mono_mass;
      if (k && Math.abs(k) <= nl && Math.abs(d - k * step) <= tol) msg += '差值约为 ' + Math.abs(k) + ' 个 PS↔PO 之差：请检查 \'*\' 表示 PS 还是 PO（连接约定）以及骨架默认的连接。';
      else if (o !== null && o !== undefined && Math.abs(o - r) <= tol) msg += '文献质量与计算的' + KIND_ZH[other] + '质量相符：文献质量类型是否应为' + KIND_ZH[other] + '？';
      warns.push(msg);
    }
    return ref;
  }

  // -------------------------------------------------------------- pasted table rows (stand-in)
  var TBL_HEADER = /\b(?:name|sequences?|mass|mw|avg|average|mono|monoisotopic|calc(?:ulated)?|found|observed|exact|molecular\s+weight)\b|序列|分子量|名称|质量|平均|单同位素/i;
  var TBL_AVG = /\bavg\b\.?|\baverage\b|\bmw\b|molecular\s+weight|平均|分子量/i;
  var TBL_MONO = /\bmono(?:isotopic)?\b|\bexact\b|单同位素|精确质量/i;
  function tableNumber(w) {
    w = String(w || '').trim();
    if (!/^[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)$/.test(w)) return null;
    w = /^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$/.test(w) ? w.replace(/,/g, '') : w.replace(',', '.');
    return Number(w);
  }
  function tableSequence(text, names, bb) {
    if (!String(text).trim()) return null;
    var r = oligoRead(text, bb, names);
    if (r.ok && r.units.length) return [r.normalized, null];
    var unk = r.unknown_tokens;
    if (unk.length === 1 && unk[0].where !== 'internal') {
      var t = r.normalized, rest = (t.slice(0, unk[0].start) + t.slice(unk[0].end)).trim();
      var r2 = rest ? oligoRead(rest, bb, names) : null;
      if (r2 && r2.ok && r2.units.length) return [t, {text: unk[0].text, where: unk[0].where, rest: r2.normalized}];
    }
    return null;
  }
  function tableRows(text, o) {
    o = o || {};
    var out = {ok: false, errors_zh: [], warnings_zh: [], rows: [], convention_hint: null, convention_check: {star_ps: 0, star_po: 0},
               mass_kind_hint: null, skipped_lines: []};
    var conv = o.linkage_convention || 'star_ps', bb = o.backbone || null;
    var defs = o.end_groups && typeof o.end_groups === 'object' ? o.end_groups : {}, names = Object.keys(defs);
    var kind = o.mass_kind === 'mono' ? 'mono' : o.mass_kind === 'average' ? 'average' : null;
    var base = {kind: 'oligo_sequence', linkage_convention: conv};
    if (bb) base.backbone = bb;
    if (names.length) base.end_groups = defs;
    var parsed = [];
    String(text || '').split(/\r?\n|\r/).forEach(function (raw, i) {
      var no = i + 1, shown = normSeq(raw).slice(0, 120);
      if (!shown) return;
      var got = null;
      if (raw.indexOf('\t') >= 0) {
        var cols = raw.split('\t').map(normSeq);
        for (var c = 0; c < cols.length && !got; c++) {
          if (!cols[c] || tableNumber(cols[c]) !== null) continue;
          var sq = tableSequence(cols[c], names, bb);
          if (!sq) continue;
          var nums = cols.slice(c + 1).map(function (x) { return tableNumber(x.replace(/\(?(?:Da|kDa|g\/mol)\)?\.?/, '').trim()); }).filter(function (x) { return x !== null; });
          got = [c > 0 && tableNumber(cols[0]) === null ? cols[0] : '', sq[0], sq[1], nums.length ? nums[0] : null];
        }
      } else {
        var words = shown.split(' ').filter(function (x) { return !/^\(?(?:Da|kDa|g\/mol)\)?\.?$/.test(x); });
        var body = words.slice(), k = body.findIndex(function (x) { return tableNumber(x) !== null; });
        while (k === 0) { body.shift(); k = body.findIndex(function (x) { return tableNumber(x) !== null; }); }
        if (k < 0) k = body.length;
        var head = body.slice(0, k), tail = body.slice(k);
        for (var j = 0; j < Math.min(head.length, 9) && !got; j++) {
          var s2 = tableSequence(head.slice(j).join(' '), names, bb);
          if (!s2 || (s2[1] && s2[1].where === "5'" && j === 0)) continue;
          var ns = tail.map(tableNumber).filter(function (x) { return x !== null; });
          got = [head.slice(0, j).join(' '), s2[0], s2[1], ns.length ? ns[0] : null];
        }
      }
      if (got) { parsed.push([no].concat(got)); return; }
      var po = /\bPO\b|phosphodiester|磷酸二酯/i.exec(shown), ps = /\bPS\b|phosphorothioate|硫代/i.exec(shown);
      if (shown.indexOf('*') >= 0 && (po || ps)) {
        var st = shown.indexOf('*');
        var pick = po && ps ? (Math.abs(po.index - st) <= Math.abs(ps.index - st) ? 'star_po' : 'star_ps') : po ? 'star_po' : 'star_ps';
        if (!out.convention_hint) out.convention_hint = {value: pick, line: no, text: shown};
        out.skipped_lines.push({line: no, text: shown, reason_zh: '表注'});
        return;
      }
      if (TBL_HEADER.test(shown)) {
        var a = TBL_AVG.exec(shown), m = TBL_MONO.exec(shown), hit = a && m ? (a.index <= m.index ? a : m) : a || m;
        if (hit && !out.mass_kind_hint) out.mass_kind_hint = {value: hit === a ? 'average' : 'mono', word: hit[0]};
        out.skipped_lines.push({line: no, text: shown, reason_zh: '表头'});
        return;
      }
      out.skipped_lines.push({line: no, text: shown, reason_zh: '无法解析'});
    });
    var given = kind !== null;
    if (!given) kind = out.mass_kind_hint ? out.mass_kind_hint.value : 'average';
    var massOf = function (r) { return r && r.ok ? (kind === 'mono' ? r.mono_mass : r.average_mass) : null; };
    parsed.forEach(function (p) {
      var no = p[0], name = p[1], seq = p[2], unknown = p[3], mass = p[4];
      var spec = Object.assign({}, base, {name: name || null, sequence: seq});
      if (!unknown && mass !== null) { spec.reference_mass = mass; spec.reference_mass_kind = kind; }
      var r = compute(unknown ? Object.assign({}, spec, {sequence: unknown.rest}) : spec), det = r.details || {};
      var links = det.linkages || [];
      var res = {ok: !!r.ok, errors_zh: r.errors_zh || [], warnings_zh: r.warnings_zh || [], average_mass: r.average_mass,
                 mono_mass: r.mono_mass, formula: r.formula, n_residues: det.n_residues, ps_count: det.ps_count,
                 po_count: links.length ? links.filter(function (x) { return x === 'PO'; }).length : null,
                 delta_da: (det.reference || {}).delta_da === undefined ? null : det.reference.delta_da, unknown_end: null};
      if (unknown) {
        var mu = massOf(r);
        res.unknown_end = {text: unknown.text, where: unknown.where, implied_net: mass !== null && mu !== null ? mass - mu : null, kind: kind};
        out.warnings_zh.push('第 ' + no + ' 行的 \'' + unknown.text + '\' 未定义：只计算了寡核苷酸部分' +
          (res.unknown_end.implied_net !== null ? '；按表中质量推得该端基净增约 ' + res.unknown_end.implied_net.toFixed(2) + ' Da（' + KIND_ZH[kind] + '）。' : '。'));
      } else if (mass !== null) {
        ['star_ps', 'star_po'].forEach(function (c) {
          var rc = c === conv ? r : compute(Object.assign({}, spec, {linkage_convention: c}));
          var mc = massOf(rc), tol = kind === 'mono' ? Math.max(0.05, 10e-6 * mass) : Math.max(0.5, 50e-6 * mass);
          if (mc !== null && Math.abs(mc - mass) <= tol) out.convention_check[c]++;
        });
      }
      if (res.errors_zh.length) out.warnings_zh.push('第 ' + no + ' 行：' + res.errors_zh[0]);
      out.rows.push({line: no, name: name || null, sequence: seq, mass: mass, mass_kind: kind, other_numbers: [], spec: spec, result: res});
    });
    if (out.convention_hint) {
      out.warnings_zh.push('表注（第 ' + out.convention_hint.line + ' 行：\'' + out.convention_hint.text + '\'）说明 \'*\' 表示 ' +
                           (out.convention_hint.value === 'star_po' ? 'PO（磷酸二酯）' : 'PS（硫代）') + '连接。');
    }
    if (out.mass_kind_hint && !given) out.warnings_zh.push('表头中有 \'' + out.mass_kind_hint.word + '\'：表中质量按' + KIND_ZH[out.mass_kind_hint.value] + '质量比较。');
    if (!out.rows.length) { out.errors_zh.push('没有找到序列行：每行应包含名称（可选）、序列和质量（可选）。'); return out; }
    out.ok = true;
    return out;
  }

  /** A protein target (kind 'protein'): its chains, disulfides, glycosylation and ADC payload,
   *  with the forms expected beside it (glycoforms, the DAR series, the terminal variants). */
  function proteinTarget(spec, warns) {
    var raw = spec.chains;
    if ((raw === undefined || raw === null || raw === '' || (Array.isArray(raw) && !raw.length)) && spec.sequence) {
      raw = [{name: '链 1', sequence: spec.sequence}];
    }
    if (typeof raw === 'string' || (raw && typeof raw === 'object' && !Array.isArray(raw))) raw = [raw];
    if (!Array.isArray(raw) || !raw.length) throw '请输入蛋白的链（chains）：每条链一段序列，并给出拷贝数与糖基化位点数。';
    var chains = [], comp = {}, cys = 0, sites = 0, nRes = 0, nChains = 0;
    raw.forEach(function (c, i) {
      var o = typeof c === 'string' ? {sequence: c} : (c || {});
      var name = String(o.name || ('链 ' + (i + 1)));
      var pt = peptideText(o.sequence);
      var own = {}, n = 0;
      pt.residues.forEach(function (L) {
        if (!AA[L]) throw name + '：序列中有无法识别的氨基酸：' + L;
        own[L] = (own[L] || 0) + 1; n++;
      });
      if (!n) throw name + '：请输入序列。';
      var copies = o.copies === undefined || o.copies === null || o.copies === '' ? 1 : Number(o.copies);
      if (!isFinite(copies) || copies < 1 || copies !== Math.round(copies)) throw name + ' 的拷贝数（copies）须是正整数。';
      var gs = o.glycan_sites === undefined || o.glycan_sites === null || o.glycan_sites === '' ? 0 : Number(o.glycan_sites);
      if (!isFinite(gs) || gs < 0 || gs !== Math.round(gs)) throw name + ' 的糖基化位点数（glycan_sites）须是不小于 0 的整数。';
      var f = {};
      Object.keys(own).forEach(function (L) { add(f, parseFormula(AA[L]), own[L]); });
      add(f, {H: 2, O: 1});
      add(comp, f, copies);
      cys += (own.C || 0) * copies;
      sites += gs * copies;
      nRes += n * copies;
      nChains += copies;
      chains.push({name: name, sequence: pt.residues.join(''), n_residues: n, copies: copies,
                   glycan_sites: gs, composition: own});
    });
    var ss = Number(spec.disulfides) || 0;
    if (ss * 2 > cys) throw '二硫键数（' + ss + '）需要 ' + (ss * 2) + ' 个半胱氨酸（C），所有链合计只有 ' + cys + ' 个。';
    add(comp, {H: -2 * ss});
    var state = spec.glycan_state ? String(spec.glycan_state) : 'glycosylated';
    if (['glycosylated', 'pngase', 'none'].indexOf(state) < 0) throw '糖基化状态（glycan_state）只能是 glycosylated、pngase 或 none。';
    var main = spec.glycan ? String(spec.glycan) : DEFAULT_GLYCAN;
    if (!GLYCAN_BY_ID[main]) throw '未知的糖型 ' + main + '。';
    var listed = [];
    if (Array.isArray(spec.glycans) && spec.glycans.length) {
      spec.glycans.forEach(function (g) {
        if (!GLYCAN_BY_ID[String(g)]) warns.push('未知的糖型已忽略：' + String(g) + '。');
        else if (listed.indexOf(String(g)) < 0) listed.push(String(g));
      });
    } else {
      listed = GLYCAN_LIB.filter(function (g) { return g[4]; }).map(function (g) { return g[0]; });
    }
    if (listed.indexOf(main) < 0) listed.unshift(main);
    if (state === 'glycosylated' && !sites) warns.push('没有给出糖基化位点数，按无糖基计算；如需列出糖型，请在链上填写位点数。');
    var baseCombo = [];
    if (sites && state === 'glycosylated') {
      for (var i = 0; i < sites; i++) baseCombo.push(main);
      add(comp, glycanComboFormula(baseCombo));
    } else if (sites && state === 'pngase') {
      add(comp, {O: sites, N: -sites, H: -sites});
    }
    var payload = proteinPayload(spec, warns);
    var related = proteinRelated(chains, sites, state, main, listed, baseCombo, payload, warns);
    var desc = '蛋白，' + chains.length + ' 种链（' + chains.map(function (c) {
      return c.copies > 1 ? c.name + '×' + c.copies : c.name;
    }).join('、') + '），共 ' + nChains + ' 条、' + nRes + ' 个残基，二硫键 ' + ss + ' 个';
    if (sites) {
      desc += state === 'glycosylated' ? '，' + sites + ' 个糖基化位点（每个位点按 ' + main + ' 计）'
        : '，' + sites + ' 个糖基化位点（' + (state === 'pngase' ? 'PNGase F 脱糖（位点 Asn→Asp）' : '无糖基') + '）';
    }
    if (payload) desc += '，载荷 ' + payload.what + '（' + payload.attach_zh + '，目标为未偶联形式 DAR 0）';
    var details = {chains: chains.map(function (c) {
      return {name: c.name, sequence: c.sequence, n_residues: c.n_residues, copies: c.copies,
              glycan_sites: c.glycan_sites, composition: c.composition};
    }), n_chains: nChains, n_residues: nRes, disulfides: ss, glycan_sites: sites,
    glycan_state: state, glycan: sites && state === 'glycosylated' ? main : null, glycans: listed};
    if (payload) details.payload = {attach: payload.attach, max_dar: payload.max_dar, formula: payload.formula || null};
    return {comp: comp, desc: desc, details: details, related: related, massOnly: null};
  }

  /** The ADC payload of a protein target: what one payload adds, and how many to list. */
  function proteinPayload(spec, warns) {
    var p = spec.payload;
    if (p === undefined || p === null || p === '') return null;
    if (typeof p === 'string') p = {formula: p};
    else if (typeof p === 'number') p = {mass: p};
    if (typeof p !== 'object') throw '载荷（payload）的格式不正确（应为一个对象）。';
    var at = ATTACH_LIB.filter(function (x) { return x[0] === String(p.attach || 'cys'); })[0];
    if (!at) throw '载荷的连接方式（attach）只能是 ' + ATTACH_LIB.map(function (x) { return x[0]; }).join('、') + '。';
    var maxDar = p.max_dar === undefined || p.max_dar === null || p.max_dar === '' ? DEFAULT_MAX_DAR : Number(p.max_dar);
    if (!isFinite(maxDar) || maxDar < 1 || maxDar !== Math.round(maxDar)) throw '最大载荷数（max_dar）须是正整数。';
    var bond = at[3] ? extraFormula(at[3]) : {};
    var given = ['formula', 'mass', 'spec'].filter(function (k) {
      return p[k] !== undefined && p[k] !== null && p[k] !== '';
    });
    if (given.length > 1) throw '载荷只能用一种方式给出：分子式（formula）、质量（mass）或样品信息（spec）。';
    if (!given.length) throw '请给出载荷的分子式、质量，或它自身的样品信息。';
    var out = {attach: at[0], attach_zh: at[1], max_dar: maxDar};
    if (given[0] === 'spec') {
      var sub = Object.assign({}, p.spec);
      delete sub.payload;
      var r = compute(sub);
      if (!r.ok) throw '载荷：' + (r.errors_zh[0] || '样品信息有误。');
      var f = Object.assign({}, parseFormula(r.formula || ''));
      add(f, bond);
      out.formula = formulaText(f);
      out.mono = masses(f)[0];
      out.average = masses(f)[1];
      out.what = out.formula;
    } else if (given[0] === 'formula') {
      var pf = parseFormula(p.formula);
      add(pf, bond);
      out.formula = formulaText(pf);
      out.mono = masses(pf)[0];
      out.average = masses(pf)[1];
      out.what = out.formula;
    } else {
      var m = Number(p.mass);
      if (!isFinite(m) || m <= 0) throw '载荷的质量必须是正数。';
      var bm = masses(bond);
      // the stand-in uses one value for both mass kinds (the engine keeps the kind given)
      out.formula = null;
      out.mono = m + bm[0];
      out.average = m + bm[1];
      out.what = m.toFixed(2) + ' Da';
      if (String(p.mass_kind || 'average') !== 'mono') warns.push('载荷只给了平均质量：载荷数（DAR）系列只有平均质量，没有单同位素质量。');
    }
    return out;
  }

  /** The forms expected beside a protein target: its glycoforms, the payload (DAR) series, the
   *  C-terminal lysine and pyroglutamate variants, glycation, deamidation and oxidation. */
  function proteinRelated(chains, sites, state, main, listed, baseCombo, payload, warns) {
    var out = [], deltas = [];
    var combos = [];
    if (sites && state === 'glycosylated') {
      if (sites > MAX_COMBO_SITES) {
        warns.push('糖基化位点有 ' + sites + ' 个，组合过多：只列出每个位点糖型相同的组合。');
        combos = listed.map(function (g) {
          var c = [];
          for (var i = 0; i < sites; i++) c.push(g);
          return c;
        });
      } else combos = glycanCombos(listed, sites);
    }
    var baseGlyco = baseCombo.length ? glycanComboFormula(baseCombo) : {};
    var mainLabel = baseCombo.length ? glycanLabel(baseCombo) : null;
    combos.forEach(function (combo) {
      if (glycanLabel(combo) === mainLabel) return;
      var d = Object.assign({}, glycanComboFormula(combo));
      add(d, baseGlyco, -1);
      var dm = masses(d);
      deltas.push([glycanLabel(combo), dm]);
      out.push({kind: 'glycoform', label_zh: '糖型 ' + glycanLabel(combo), delta: dm[0], delta_average: dm[1],
                basis_zh: 'N-糖基化的糖型分布（同一位点可带不同糖链，位点之间组合）',
                glycoform: glycanLabel(combo), payload_count: payload ? 0 : undefined});
    });
    if (payload) {
      for (var n = 1; n <= payload.max_dar; n++) {
        out.push({kind: 'dar_' + n, label_zh: 'DAR ' + n + '：偶联 ' + n + ' 个载荷' + (mainLabel ? '（主糖型 ' + mainLabel + '）' : ''),
                  delta: payload.mono * n, delta_average: payload.average * n,
                  basis_zh: '抗体偶联药物的载荷分布（DAR），由偶联反应的随机性产生',
                  payload_count: n, glycoform: mainLabel || undefined});
        deltas.slice(0, 6).forEach(function (g) {
          out.push({kind: 'dar_' + n + '_glycoform', label_zh: 'DAR ' + n + '，糖型 ' + g[0],
                    delta: payload.mono * n + g[1][0], delta_average: payload.average * n + g[1][1],
                    payload_count: n, glycoform: g[0]});
        });
      }
    }
    var lysCopies = chains.reduce(function (t, c) { return t + (/K$/.test(c.sequence) ? c.copies : 0); }, 0);
    var lys = masses(parseFormula(AA.K));
    for (var k = 1; k <= Math.min(lysCopies, 2); k++) {
      out.push({kind: 'c_term_lys_' + k, label_zh: 'C 端赖氨酸切除 ' + k + ' 处（−Lys）',
                delta: -lys[0] * k, delta_average: -lys[1] * k,
                basis_zh: '表达过程中羧肽酶切去重链 C 端赖氨酸，常以 K0 为主'});
    }
    [['Q', 'NH3', '谷氨酰胺环化为焦谷氨酸（−NH3）'], ['E', 'H2O', '谷氨酸环化为焦谷氨酸（−H2O）']].forEach(function (x) {
      var copies = chains.reduce(function (t, c) { return t + (c.sequence.charAt(0) === x[0] ? c.copies : 0); }, 0);
      var lost = masses(parseFormula(x[1]));
      for (var i = 1; i <= Math.min(copies, 2); i++) {
        out.push({kind: 'pyroglu_' + x[0] + '_' + i, label_zh: 'N 端焦谷氨酸 ' + i + ' 处（' + x[2] + '）',
                  delta: -lost[0] * i, delta_average: -lost[1] * i,
                  basis_zh: 'N 端 Gln/Glu 自发环化，常在表达与贮存过程中产生'});
      }
    });
    var hex = masses(parseFormula(SUGAR.Hex));
    [1, 2].forEach(function (k) {
      out.push({kind: 'glycation_' + k, label_zh: '糖化 ' + k + ' 处（+Hex，赖氨酸的美拉德加成）',
                delta: hex[0] * k, delta_average: hex[1] * k,
                basis_zh: '培养基中的还原糖与赖氨酸加成（糖化），与糖基化不同'});
      out.push({kind: 'deamidation_' + k, label_zh: '脱酰胺 ' + k + ' 处（+0.98 Da）',
                delta: 0.984016 * k, delta_average: 0.9847 * k,
                basis_zh: 'Asn/Gln 水解为 Asp/Glu，碱性条件与贮存过程中常见'});
    });
    if (chains.some(function (c) { return c.composition.M; })) {
      out.push({kind: 'oxidation_1', label_zh: '氧化 1 处（+O，甲硫氨酸亚砜）', delta: EL.O[0],
                delta_average: EL.O[1], basis_zh: 'Met 氧化为亚砜，光照与氧化性杂质下常见'});
    }
    return out;
  }

  function compute(spec) {
    var errs = [];
    var warns = [];
    var details = {};
    var comp = {}, desc = '', related = [], massOnly = null;
    try {
      if (!spec || !spec.kind) throw '没有样品信息';
      if (spec.kind === 'formula') {
        comp = parseFormula(spec.formula);
        desc = '分子式';
        related = smallMoleculeRelated(comp, spec);
      } else if (spec.kind === 'oligo_sequence' || spec.kind === 'oligo_composition') {
        var ot = oligoTarget(spec, warns);
        comp = ot.comp; massOnly = ot.massOnly; desc = ot.desc; details = ot.details; related = ot.related;
      } else if (spec.kind === 'peptide_sequence' || spec.kind === 'peptide_composition') {
        var aa = {}, na = 0, pt = null;
        if (spec.kind === 'peptide_sequence') {
          pt = peptideText(spec.sequence);
          pt.residues.forEach(function (L) {
            if (!AA[L]) throw '序列中有无法识别的氨基酸：' + L;
            aa[L] = (aa[L] || 0) + 1; na++;
          });
          if (pt.n_term === 'H' && !pt.c_term) warns.push('开头的 \'H-\' 按 N 端游离氨基处理（不计为组氨酸）。');
        } else {
          Object.keys(spec.composition || {}).forEach(function (L) {
            if (!AA[L]) throw '没有氨基酸 ' + L;
            aa[L] = Number(spec.composition[L]) || 0; na += aa[L];
          });
        }
        if (na < 1) throw '至少需要一个氨基酸';
        Object.keys(aa).forEach(function (L) { add(comp, parseFormula(AA[L]), aa[L]); });
        add(comp, {H: 2, O: 1});
        var nT = spec.n_term === 'acetyl' || (pt && pt.n_term === 'acetyl') ? 'acetyl' : 'H';
        var cT = spec.c_term === 'amide' || (pt && pt.c_term === 'amide') ? 'amide' : 'OH';
        if (nT === 'acetyl') add(comp, {C: 2, H: 2, O: 1});
        if (cT === 'amide') add(comp, {N: 1, H: 1, O: -1});
        details = {n_residues: na, n_term: nT, c_term: cT, sequence: pt ? pt.residues.join('') : undefined};
        var ss = Number(spec.disulfides) || 0;
        if (ss * 2 > (aa.C || 0)) throw '二硫键数（' + ss + '）超过半胱氨酸数的一半';
        add(comp, {H: -2 * ss});
        desc = na + ' 个氨基酸';
        if (aa.M) related.push({label_zh: '+O（氧化）', delta: EL.O[0]});
        if (aa.N || aa.Q) related.push({label_zh: '脱酰胺 +0.984', delta: 0.984016});
      } else if (spec.kind === 'protein') {
        var pr = proteinTarget(spec, warns);
        comp = pr.comp; desc = pr.desc; details = pr.details; related = pr.related;
      } else if (spec.kind === 'mass') {
        var m = Number(spec.mass);
        if (!isFinite(m) || m <= 0) throw '期望质量须为正数';
        var isMono = spec.mass_kind === 'mono';
        return {ok: true, errors_zh: [], formula: '', mono_mass: isMono ? m : null, average_mass: isMono ? null : m,
                most_abundant_mass: null, pattern: {mass: [], abundance: []},
                description_zh: '期望' + (isMono ? '单同位素' : '平均') + '质量（无分子式，不计算同位素分布）', related: []};
      } else throw '未知类型：' + spec.kind;
      if (spec.conjugates !== undefined && spec.conjugates !== null && spec.conjugates !== '') {
        var cjIn = spec.conjugates;
        if (typeof cjIn === 'string' || (cjIn && typeof cjIn === 'object' && !Array.isArray(cjIn))) cjIn = [cjIn];
        if (!Array.isArray(cjIn)) throw '缀合物（conjugates）应为一个列表，每项是库中缀合物的 id，或 {id, count}。';
        var cjCls = /^peptide_/.test(spec.kind) || spec.kind === 'protein' ? ['peptide'] : ['dna', 'rna', 'ps_dna', 'ps_rna'];
        if (spec.kind === 'formula') throw '分子式不能指定缀合物（conjugates）：只有多肽和核酸类型可以。';
        cjIn.forEach(function (c) {
          var o = c && typeof c === 'object' ? c : {id: c};
          var g = CONJ_LIB[String(o.id || '')];
          if (!g || !g.classes.some(function (x) { return cjCls.indexOf(x) >= 0; })) {
            throw "缀合物 '" + String(o.id || '') + "' 不在库中（该类型可用："
              + Object.keys(CONJ_LIB).filter(function (k) {
                return CONJ_LIB[k].classes.some(function (x) { return cjCls.indexOf(x) >= 0; });
              }).join('、') + '）。';
          }
          var cn = o.count === undefined || o.count === null ? 1 : Number(o.count);
          if (!isFinite(cn) || cn !== Math.round(cn)) throw '缀合物 ' + g.id + ' 的个数（count）须是整数。';
          if (cn < 1) throw '缀合物 ' + g.id + ' 的个数需要至少为 1。';
          add(comp, parseFormula(g.delta), cn);
          (details.conjugates || (details.conjugates = [])).push({id: g.id, name_zh: g.name_zh, count: cn});
          related.push({label_zh: '缺 ' + g.name_zh + (cn > 1 ? ' ×' + cn : '') + '（未偶联）',
                        delta: -masses(parseFormula(g.delta))[0] * cn,
                        delta_average: -masses(parseFormula(g.delta))[1] * cn});
        });
        if (details.conjugates) desc += '，缀合 ' + details.conjugates.map(function (c) {
          return c.name_zh + (c.count > 1 ? ' ×' + c.count : '');
        }).join('、');
      }
      if (spec.extra_formula) {
        add(comp, extraFormula(spec.extra_formula));
        if (Object.keys(comp).some(function (e) { return comp[e] < 0; })) throw '加上附加组成后有元素的原子数为负：请检查附加组成。';
        details.extra_formula = String(spec.extra_formula);
        desc += '，另加组成 ' + spec.extra_formula;
      }
    } catch (e) {
      return failed(e, warns);
    }
    var res;
    if (massOnly) {
      // an end group given by its mass alone: one mass kind, no formula and no isotope pattern
      var part = masses(comp), mono = massOnly.kind === 'mono';
      details.part_formula = formulaText(comp);
      res = {ok: true, errors_zh: [], warnings_zh: warns, formula: null, mono_mass: mono ? part[0] + massOnly.value : null,
             average_mass: mono ? null : part[1] + massOnly.value, most_abundant_mass: null, pattern: {mass: [], abundance: []},
             description_zh: desc + '（示例计算，近似值；端基只给出质量，没有分子式和同位素分布）', related: [], details: details};
    } else {
      var mm = masses(comp);
      var pat = pattern(comp, mm[0]);
      var mostI = pat.abundance.indexOf(Math.max.apply(null, pat.abundance.length ? pat.abundance : [1]));
      related.forEach(function (r) {
        r.mono_mass = mm[0] + r.delta;
        r.average_mass = mm[1] + (r.delta_average === undefined ? r.delta : r.delta_average);
        r.label_zh += '（计算值，仅供比对）';
      });
      res = {ok: true, errors_zh: [], warnings_zh: warns, formula: formulaText(comp), mono_mass: mm[0], average_mass: mm[1],
             most_abundant_mass: pat.mass[mostI] || mm[0], pattern: pat, description_zh: desc + '（示例计算，近似值）',
             related: related, details: details};
    }
    // the paper's mass, for every kind with a composition (the engine does the same)
    try {
      var ref = referenceCheck(spec, res, warns);
      if (ref) details.reference = ref;
    } catch (e2) {
      return failed(e2, warns);
    }
    return res;
  }
  /** A failed computation: e is a message, or {errors, details} from the nucleic-acid reading. */
  function failed(e, warns) {
    var errs = e && Array.isArray(e.errors) ? e.errors : [typeof e === 'string' ? e : String(e && e.message || e)];
    return {ok: false, errors_zh: errs, warnings_zh: warns, formula: '', mono_mass: null, average_mass: null, most_abundant_mass: null,
            pattern: {mass: [], abundance: []}, description_zh: '', related: [], details: (e && e.details) || {}};
  }

  function matchTarget(spec, tol) {
    var t = compute(spec);
    var out = {target: t, matches: [], best: null};
    if (!t.ok || !lastBundle) return out;
    var tolDa = tol && tol.tolDa, tolPpm = tol && tol.tolPpm;
    var det = t.details || {};
    var mainGlyco = det.glycan && det.glycan_sites
      ? glycanLabel(new Array(det.glycan_sites).fill(det.glycan)) : null;
    var cands = [{label_zh: spec.name || '目标分子', mono: t.mono_mass, average: t.average_mass,
                  payload_count: det.payload ? 0 : undefined, glycoform: mainGlyco || undefined}];
    (t.related || []).forEach(function (r) {
      cands.push({label_zh: r.label_zh, mono: r.mono_mass, average: r.average_mass,
                  payload_count: r.payload_count, glycoform: r.glycoform});
    });
    Object.keys(lastBundle.species).forEach(function (k) {
      var sp = lastBundle.species[k];
      cands.forEach(function (c, ci) {
        var basis = sp.mass_type === 'mono' && c.mono !== null ? 'mono' : 'average';
        var ref = basis === 'mono' ? c.mono : (c.average !== null ? c.average : c.mono);
        if (ref === null || ref === undefined) return;
        var d = sp.mass - ref, ppm = 1e6 * d / ref;
        var ok = tolPpm ? Math.abs(ppm) <= tolPpm : Math.abs(d) <= (tolDa || (basis === 'mono' ? 0.02 : 2.0));
        if (ok) {
          out.matches.push({species_id: sp.id, label_zh: c.label_zh, delta_da: d, delta_ppm: ppm, basis: basis,
                            _rank: ci, _amount: sp.area_all_forms || sp.area || 0,
                            _n: c.payload_count, _glyco: c.glycoform});
        }
      });
    });
    out.matches.sort(function (a, b) { return a._rank - b._rank || Math.abs(a.delta_da) - Math.abs(b.delta_da); });
    // the payload (DAR) and glycoform distributions: the share of each form among the species
    // matched, weighted by their peak areas (the engine does the same)
    var dist = function (field, label) {
      var got = {}, total = 0, byCount = out.matches.some(function (m) { return !m._amount; });
      var done = {};
      out.matches.forEach(function (m) {
        var v = m[field];
        // a species counts once, under the form it fits best (the stand-in lists every form
        // within the tolerance; the engine keeps only the best one)
        if (v === undefined || v === null || done[m.species_id]) return;
        done[m.species_id] = true;
        var a = byCount ? 1 : m._amount;
        got[v] = (got[v] || 0) + a;
        total += a;
      });
      var keys = Object.keys(got);
      if (!keys.length || total <= 0) return null;
      var basis = byCount ? '物种个数（没有峰面积可用）' : '峰面积';
      return {rows: keys.map(function (k) {
        return {key: k, amount: got[k], percent: got[k] / total * 100};
      }), total: total, basis_zh: '按匹配物种的' + basis + '加权' + label};
    };
    if (det.payload) {
      var d1 = dist('_n', '（' + '载荷数' + '）；仅统计容差内匹配上的物种，未匹配的信号不计入');
      if (d1) {
        var rows = d1.rows.map(function (r) { return {n: Number(r.key), amount: r.amount, percent: r.percent}; })
          .sort(function (a, b) { return a.n - b.n; });
        out.dar = {average: rows.reduce(function (t, r) { return t + r.n * r.amount; }, 0) / d1.total,
                   distribution: rows, basis: d1.basis_zh.indexOf('峰面积') >= 0 ? 'area' : 'count',
                   max_dar: det.payload.max_dar, basis_zh: d1.basis_zh};
      }
    }
    if (det.glycan) {
      var d2 = dist('_glyco', '；同质量的糖型组合（例如 G0F/G2F 与 G1F/G1F）无法区分，按列在前的一组计');
      if (d2) {
        out.glycoforms = {distribution: d2.rows.map(function (r) {
          return {label: r.key, amount: r.amount, percent: r.percent};
        }).sort(function (a, b) { return b.percent - a.percent; }),
        basis: d2.basis_zh.indexOf('峰面积') >= 0 ? 'area' : 'count', basis_zh: d2.basis_zh};
      }
    }
    out.matches.forEach(function (m) { delete m._rank; delete m._amount; delete m._n; delete m._glyco; });
    out.best = out.matches.length ? out.matches[0].species_id : null;
    return out;
  }

  // -------------------------------------------------------------- final results (simplified)
  var VZ = {confirmed: '确认', rejected: '否决', uncertain: '存疑'};
  function finalResults(review, options) {
    var b = lastBundle;
    options = options || {};
    var basis = options.basis || (b.merged ? 'merged' : 'base');
    var rows = (b.rows_by_basis && b.rows_by_basis[basis]) || b.rows;
    var areaKey = basis === 'merged' ? 'area_merged' : 'area';
    var pctKey = basis === 'merged' ? 'percent_merged' : 'percent_base';
    var dec = (review && review.decisions) || {};
    var out = rows.map(function (r) {
      var form = !!r.form_row;
      var sid = r.species_id;
      var d = form ? {} : (dec[String(sid)] || {});
      var v = d.verdict || null;
      var inc = form ? null : (d.include_in_total === true || d.include_in_total === false ? d.include_in_total : v !== 'rejected');
      return Object.assign({}, r, {
        row_kind: form ? 'form' : 'species', verdict: v, verdict_zh: form ? '' : (VZ[v] || '未审'),
        charge_verdicts: d.charges || {},
        charge_verdicts_zh: Object.keys(d.charges || {}).map(function (z) { return 'z' + z + ' ' + VZ[d.charges[z]]; }).join('，'),
        comment: d.comment || '', include_in_total: inc,
        include_in_total_zh: inc === null ? '' : inc ? '是' : '否',
        include_source_zh: form ? '' : (d.include_in_total === true || d.include_in_total === false ? '审阅设定' : '默认规则'),
        area_basis: form ? null : r[areaKey], percent_software: form ? null : r[pctKey], percent_final: null
      });
    });
    var counted = out.filter(function (r) { return r.include_in_total && typeof r.area_basis === 'number'; });
    var total = counted.reduce(function (a, r) { return a + r.area_basis; }, 0);
    counted.forEach(function (r) { r.percent_final = total > 0 ? 100 * r.area_basis / total : null; });
    var sp = out.filter(function (r) { return r.row_kind === 'species'; });
    var counts = {confirmed: 0, rejected: 0, uncertain: 0, unreviewed: 0};
    sp.forEach(function (r) { counts[r.verdict || 'unreviewed']++; });
    var inc = sp.filter(function (r) { return r.include_in_total; });
    return {
      schema: 'lcmsdeconv.web.final/1', rows: out, columns: (b.columns_by_basis && b.columns_by_basis[basis]) || b.columns,
      final_columns: [], percent_label: '最终 %（按审阅结果重算）',
      percent_rule_zh: '最终 % = 该物种面积 ÷ 计入总量的各物种面积之和 × 100（示例计算）。',
      summary: {n_species: sp.length, counts: counts, n_reviewed: sp.length - counts.unreviewed, n_included: inc.length,
                sum_percent_software_included: inc.reduce(function (a, r) { return a + (r.percent_software || 0); }, 0),
                sum_percent_final: 100, basis_zh: basis === 'merged' ? '全部形式（加合物形式已合并）' : '基本形式',
                reviewer: options.reviewer || (review && review.reviewer) || ''}
    };
  }

  function bytesOf(text) { return new TextEncoder().encode(text); }
  function csvCell(v) {
    if (v === null || v === undefined) return '';
    var s = typeof v === 'object' ? JSON.stringify(v) : String(v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  // -------------------------------------------------------------- the API
  var lastBundle = null;

  // engine events of the rarer kinds, started by the file name (see the head of this file)
  function nameHas(word) { return !!(cur && cur.name && cur.name.toLowerCase().indexOf(word) >= 0); }
  function restartEngine() {
    return delay(100).then(function () {
      bus.emit('boot:progress', {stage: '重新启动', done: 1, total: 1});
      return delay(150);
    }).then(function () {
      if (cur && nameHas('noreopen')) {
        cur.engineOpen = false;
        var zh = '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。';
        bus.emit('boot:warning', {message_zh: zh, detail: 'development data: the run is not opened again'});
        bus.emit('run:closed', {reason: 'reopen_failed', after: 'cancel', message_zh: zh, detail: 'development data'});
      }
      bus.emit('boot:ready', {versions: Object.assign({mock: true}, D.versions || {})});
    });
  }

  function processRun(opts, onProgress) {
    if (!cur || !cur.engineOpen) return Promise.reject(fail('E_INPUT', '请先选择数据文件', 'no run open'));
    opts = opts || {};
    var my = ++procToken;
    var t0 = Date.now();
    var quiet = 0;
    health.busy = true;
    health.op = 'process';
    // the texts the engine sends (lcmsdeconv.process and the web session)
    var steps = [];
    for (var i = 0; i < 7; i++) {
      var a = (0.45 + 0.43 * i).toFixed(2), b = (0.45 + 0.43 * (i + 1)).toFixed(2);
      steps.push('reading adduct evidence in region ' + i, 'deconvolving region ' + i + ' (' + a + '-' + b + ' min)');
    }
    steps.push('building the review views');
    var p = Promise.resolve();
    steps.forEach(function (s, i) {
      p = p.then(function () {
        if (my !== procToken) throw fail('E_CANCELLED', '已取消', 'cancelled');
        if (i === 4 && nameHas('oom')) {
          lastBundle = null;
          var zh = '内存不足，处理引擎已重新启动。之前的处理结果已清除，请关闭其他标签页或设置分析时间窗后重新处理。';
          bus.emit('results:dropped', {reason: 'E_MEM', code: 'E_MEM', op: 'process', message_zh: zh});
          restartEngine();
          throw fail('E_MEM', zh, 'engine restarted after E_MEM', 'MemoryError (development data)');
        }
        if (i === 3 && nameHas('stall')) {
          // a long quiet step: the stall notice, then the engine answers again
          quiet = 1500;
          health.stalled = true;
          bus.emit('engine:stalled', {op: 'process', quiet_ms: 330000, counted_ms: 330000, threshold_ms: 300000,
                                      last_text: steps[i - 1],
                                      message_zh: '处理引擎已有约 6 分钟没有回应，可能已停止响应。可以继续等待，或取消后重新开始。'});
          return delay(quiet).then(function () {
            if (my !== procToken) throw fail('E_CANCELLED', '已取消', 'cancelled');
            health.stalled = false;
            bus.emit('engine:resumed', {op: 'process', quiet_ms: 330000 + quiet});
          });
        }
        var pr = {text: s, stage: /^deconvolving/.test(s) ? 'region' : /adduct evidence/.test(s) ? 'adducts' : 'views',
                  i: i + 1, n: steps.length, t_ms: Date.now() - t0};
        health.last_text = s;
        if (onProgress) onProgress(pr);
        bus.emit('process:progress', pr);
        return delay(110);
      });
    });
    return p.then(function () {
      if (my !== procToken) throw fail('E_CANCELLED', '已取消', 'cancelled');
      var b = demoJudgements(clone(D.runs[cur.key].bundle));
      b.run = clone(cur.runInfo);
      var ov = opts.overrides || {};
      var merge = opts.mergeAdductForms === true || ov['quant.merge_adduct_forms'] === true;
      if (merge && b.rows_by_basis && b.rows_by_basis.merged) {
        b.merged = true;
        b.rows = b.rows_by_basis.merged;
        b.columns = b.columns_by_basis.merged;
      }
      b.cli = {overrides: ov, mergeAdductForms: opts.mergeAdductForms, splitIsobaricForms: opts.splitIsobaricForms, rtWindow: opts.rtWindow};
      lastBundle = b;
      return b;
    }).then(function (b) { health.busy = false; health.op = null; return b; },
            function (e) { health.busy = false; health.op = null; health.stalled = false; throw e; });
  }

  // the stall watch's state, as LCMS.api.health() of bridge.js gives it
  var health = {busy: false, op: null, visible: true, stalled: false, quiet_ms: 0, counted_ms: 0,
                threshold_ms: 300000, longest_gap_ms: 0, beats: 0, last_text: '', heartbeat: null};
  var api = LCMS.api = {
    _mock: true,
    boot: function () {
      var stages = ['Pyodide 核心', 'numpy', 'scipy', 'lcmsdeconv'];
      var p = Promise.resolve();
      stages.forEach(function (s, i) {
        p = p.then(function () { bus.emit('boot:progress', {stage: s, done: i + 1, total: stages.length}); return delay(90); });
      });
      return p.then(function () {
        var v = Object.assign({mock: true}, D.versions || {});
        bus.emit('boot:ready', {versions: v});
        return {versions: v};
      });
    },
    methods: function () { return delay(40).then(function () { return clone(D.methods); }); },
    settings: function (yaml) {
      return delay(60).then(function () {
        var name = methodName(yaml);
        var rows = D.settings[name];
        if (!rows) throw fail('E_METHOD', '方法文件无法读取：找不到方法名', 'method file has no name');
        return clone(rows);
      });
    },
    // the charge readers (a stand-in: the real checks are the engine's, lcmsdeconv.web.api)
    chargeReaders: function () { return delay(20).then(function () { return {choices: [], combs: [], latest: 'v2', listed: 4}; }); },
    loadComb: function (file) {
      return Promise.resolve(file.text()).then(function (text) {
        var d;
        try { d = JSON.parse(text); } catch (e) { throw fail('E_INPUT', '不是峰梳文件（JSON 无法读取）', 'not JSON'); }
        if (!d || d.format !== 'lcmsdeconv-comb' || !d.version || !d.settings) throw fail('E_INPUT', '不是峰梳文件（format 不是 lcmsdeconv-comb）。', 'not a comb profile');
        return delay(30).then(function () {
          return {value: 'comb@' + d.version, label_zh: '峰梳估计器 ' + d.version + '（载入的峰梳文件）',
            profile: {version: d.version, date: d.date || null, summary_zh: d.summary_zh || '', settings: d.settings}};
        });
      });
    },
    combProfileFile: function (model) {
      var v = /^comb@/.test(String(model || '')) ? String(model).slice(5) : 'v2';
      var text = JSON.stringify({format: 'lcmsdeconv-comb', format_version: 1, version: v, settings: {}}, null, 2) + '\n';
      return delay(20).then(function () { return {filename: 'lcmsdeconv_comb_' + v + '.json', mime: 'application/json', bytes: new TextEncoder().encode(text)}; });
    },
    loadNetwork: function (onnx, sidecar) {
      return Promise.resolve(sidecar.text()).then(function (text) {
        var info;
        try { info = JSON.parse(text); } catch (e) { throw fail('E_INPUT', '侧车文件不是 JSON', 'sidecar not JSON'); }
        var name = onnx.name.replace(/\.onnx$/i, '');
        return delay(60).then(function () {
          return {choice: {value: name, label_zh: name + '（载入的网络 · ' + (info.view === 'comb' ? 'comb 视图' : '窗口视图') + '）'},
            name: name, sha256: '0'.repeat(64), view: info.view, z_max: info.z_max, in_ch: info.in_ch, size: onnx.size};
        });
      });
    },
    openRun: function (file, opts) {
      opts = opts || {};
      cur = null;
      return delay(250).then(function () {
        if (!file) throw fail('E_INPUT', '没有选择数据文件', 'no file');
        var name = file.name || 'run.mzML';
        if (/\.(raw|d|wiff)$/i.test(name)) throw fail('E_INPUT', '不支持这种文件。请先用 msconvert 转换为 mzML 或 mzMLb。', 'unsupported file type: ' + name);
        if (/broken/i.test(name)) throw fail('E_READ', '文件无法读取：内容不是有效的 mzML', 'not a valid mzML file', 'XML parse error at line 1 (development data)');
        if (/nopol/i.test(name) && !opts.assumePolarity) throw fail('E_POLARITY', '扫描没有极性标注，请选择按正离子或负离子解读', 'scans carry no polarity tag');
        var key = pickRun(file);
        var ri = clone(D.runs[key].runinfo);
        ri.name = name.replace(/\.(mzml|mzmlb)$/i, '');
        ri.file = name;
        ri.fingerprint = {size: file.size, sha256: 'mock-' + key + '-' + file.size + '-' + name.length};
        if (opts.aliases) ri.notes_zh = (ri.notes_zh || []).concat(['已应用名称别名（不保存）']);
        var store = storeOf(key, 'opened');
        if (opts.uvCsv) {
          ri.notes_zh = (ri.notes_zh || []).concat(['UV 来自另附的 CSV：' + opts.uvCsv.name]);
          store = withAttachedUv(store);
          var at = (ri.chromatograms || []).findIndex(function (c) { return c.kind === 'uv'; });
          if (at >= 0) {
            var nm = attachedName(ri.chromatograms);
            ri.chromatograms.splice(at, 0, {key: 'uv:' + nm, name: nm, kind: 'uv', unit: 'AU', polarity: null,
                                            source_kind: 'uv', attached: true});
            ri.uv_traces = [nm].concat(ri.uv_traces || []);
          }
        }
        cur = {key: key, runInfo: ri, store: store, name: name, engineOpen: true, uvCsv: !!opts.uvCsv};
        lastBundle = null;
        bus.emit('run:opened', {runInfo: ri});
        return ri;
      });
    },
    process: function (opts, onProgress) {
      return processRun(opts, onProgress).then(function (b) {
        // the processed run is in the view before process:done, as with the View worker
        cur.store = storeOf(cur.key, 'processed');
        if (cur.uvCsv) cur.store = withAttachedUv(cur.store);
        bus.emit('process:done', {bundle: b});
        return b;
      }, function (e) {
        bus.emit('process:error', {code: e && e.code, message_zh: e && e.message_zh, detail: (e && e.detail) || ''});
        throw e;
      });
    },
    target: function (spec) { return delay(60).then(function () { return compute(spec); }); },
    targetLibrary: function () { return delay(30).then(function () { return library(); }); },
    targetRows: function (text, o) {
      o = o || {};
      return delay(80).then(function () {
        return tableRows(text, {backbone: o.backbone || null, linkage_convention: o.linkageConvention || null,
                                end_groups: o.endGroups || null, mass_kind: o.massKind || null});
      });
    },
    matchTarget: function (spec, tol) {
      return delay(60).then(function () {
        if (!lastBundle) throw fail('E_INPUT', '尚无处理结果', 'no result');
        return matchTarget(spec, tol);
      });
    },
    finalResults: function (review, options) {
      return delay(80).then(function () {
        if (!lastBundle) throw fail('E_INPUT', '尚无处理结果', 'no result');
        return finalResults(review, options);
      });
    },
    exportFile: function (kind, args) {
      args = args || {};
      return delay(300).then(function () {
        if (!lastBundle) throw fail('E_INPUT', '尚无处理结果', 'no result');
        var base = (lastBundle.run && lastBundle.run.name || 'run').replace(/[^\w\-.]+/g, '_');
        var fr = finalResults(args.review, args.options);
        if (kind === 'review_json') return {filename: base + '.review.json', mime: 'application/json', bytes: bytesOf(JSON.stringify(args.review, null, 2))};
        if (kind === 'final_json') return {filename: base + '.final.json', mime: 'application/json', bytes: bytesOf(JSON.stringify(fr, null, 2))};
        if (kind === 'final_csv') {
          var keys = ['species_id', 'name', 'mass', 'rt', 'percent_software', 'verdict_zh', 'include_in_total_zh', 'percent_final', 'comment'];
          var head = ['物种编号', '物种', '质量 (Da)', '保留时间 (min)', '软件 %', '审阅结论', '计入总量', '最终 %（按审阅结果重算）', '备注'];
          var lines = [head.join(',')].concat(fr.rows.map(function (r) { return keys.map(function (k) { return csvCell(r[k]); }).join(','); }));
          return {filename: base + '.final.csv', mime: 'text/csv;charset=utf-8', bytes: bytesOf('﻿' + lines.join('\r\n') + '\r\n')};
        }
        if (kind === 'xlsx') return {filename: base + '.final.xlsx', mime: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', bytes: bytesOf('PK\u0003\u0004 development stand-in, not a spreadsheet')};
        if (kind === 'docx') return {filename: base + '.report.docx', mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', bytes: bytesOf('PK\u0003\u0004 development stand-in, not a Word file')};
        if (kind === 'pdf') return {filename: base + '.report.pdf', mime: 'application/pdf', bytes: bytesOf('%PDF-1.4\n% development stand-in\n%%EOF\n')};
        if (kind === 'results_json') return {filename: 'results.json', mime: 'application/json', bytes: bytesOf(lastBundle.files['results.json'] || '{}')};
        if (kind === 'species_csv') return {filename: 'species.csv', mime: 'text/csv;charset=utf-8', bytes: bytesOf(lastBundle.files['species.csv'] || '')};
        throw fail('E_INPUT', '未知的导出类型：' + kind, 'unknown export kind ' + kind);
      });
    },
    cancel: function () {
      procToken++;
      return restartEngine().then(function () { return {cancelled: true}; });
    },
    health: function () { return Object.assign({}, health); },
    keepWaiting: function () { health.stalled = false; return Object.assign({}, health); },
    stats: function () { return {route: 'mock', boot_ms: 0, heap_bytes: null, versions: D.versions || {}, busy: health.busy ? 1 : 0,
                                 route_errors: [], assets: null, view: LCMS.view.info(), health: api.health()}; },
    logs: function () { return []; }
  };

  // -------------------------------------------------------------- raw data views
  function lowerBound(arr, x, lo, hi) {
    while (lo < hi) { var m = (lo + hi) >> 1; if (arr[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }
  function scansIn(st, rtLo, rtHi, pol) {
    var out = [];
    for (var i = 0; i < st.rt.length; i++) {
      if (st.rt[i] < rtLo || st.rt[i] > rtHi) continue;
      if (pol && st.pol[i] && st.pol[i] !== pol) continue;
      out.push(i);
    }
    return out;
  }
  // heatmap_core.js / tic_core.js / spectrum_core.js: the page's, else loaded from this file's folder
  var HERE = ((document.currentScript && document.currentScript.src) || '').replace(/[^\/]*$/, '');
  var loading = {};
  function needScript(globalName, file) {
    if (window[globalName]) return Promise.resolve(window[globalName]);
    if (!loading[file]) {
      loading[file] = new Promise(function (resolve, reject) {
        var el = document.createElement('script');
        el.src = HERE + file;
        el.onload = function () {
          if (window[globalName]) resolve(window[globalName]);
          else { delete loading[file]; reject(fail('E_PY', '查询模块未能载入：' + file, file + ' did not load')); }
        };
        el.onerror = function () { delete loading[file]; reject(fail('E_PY', '查询模块未能载入：' + file, file + ' did not load')); };
        document.head.appendChild(el);
      });
    }
    return loading[file];
  }
  function noRun() { return fail('E_INPUT', '尚未打开数据文件', 'no run open'); }
  function coreError(e) {
    if (e && e.code && e.message_zh) return e;
    if (e && e.message_zh) return fail('E_INPUT', e.message_zh, e.message || e.message_zh);
    var text = String((e && (e.stack || e.message)) || e);
    return fail('E_PY', '查询失败', text.split('\n')[0], text);
  }
  function viewInfo(st) {
    if (!st) return null;
    var pols = {}, mzMin = Infinity, mzMax = -Infinity;
    for (var i = 0; i < st.pol.length; i++) {
      pols[st.pol[i]] = (pols[st.pol[i]] || 0) + 1;
      var a = st.off[i], b = st.off[i + 1];
      if (b > a) { if (st.mz[a] < mzMin) mzMin = st.mz[a]; if (st.mz[b - 1] > mzMax) mzMax = st.mz[b - 1]; }
    }
    return {scans: st.rt.length, points: st.mz.length,
            polarities: Object.keys(pols).map(Number).sort(function (a, b) { return pols[b] - pols[a]; }),
            scans_by_polarity: pols, rt_range: st.rt.length ? [st.rt[0], st.rt[st.rt.length - 1]] : null,
            mz_range: isFinite(mzMin) ? [mzMin, mzMax] : null,
            kind: st.kind || null, source: st.source || null, modules: {heatmap: !!window.LCMSHeatmap, tic: !!window.LCMSTic, spectrum: !!window.LCMSSpectrum},
            chromatograms: st.chrom.map(function (c) { return {key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity, points: c.t.length}; })};
  }
  function mapStore() { return LCMS.heatmapStore || (cur && cur.store) || null; }
  var sumChannels = {};
  // LCMS.view.spectrum's answer: the scans of the time range binned (see the header)
  function binnedSpectrum(rtLo, rtHi, o) {
    var st = cur.store;
    var idx = scansIn(st, rtLo, rtHi, o.polarity), nearest = false;
    if (!idx.length) {
      var near = LCMS.view._nearest(rtLo + (rtHi - rtLo) / 2, o.polarity);
      if (near >= 0) idx = [near];
      nearest = true;
    }
    var bins = new Map(), step = 0.002;
    idx.forEach(function (i) {
      for (var j = st.off[i]; j < st.off[i + 1]; j++) {
        var m = st.mz[j];
        if (o.mzRange && (m < o.mzRange[0] || m > o.mzRange[1])) continue;
        var k = Math.round(m / step);
        var e = bins.get(k);
        if (e) { e[0] += m * st.inten[j]; e[1] += st.inten[j]; } else bins.set(k, [m * st.inten[j], st.inten[j]]);
      }
    });
    var keys = Array.from(bins.keys()).sort(function (a, b) { return a - b; });
    var mz = [], y = [];
    keys.forEach(function (k) { var e = bins.get(k); mz.push(e[1] ? e[0] / e[1] : k * step); y.push(e[1] / idx.length); });
    var max = Math.max(16, o.maxPoints || 8000), points = mz.length;
    if (mz.length > max) {  // as the View worker: of each group its lowest and highest point
      var groups = Math.max(1, Math.floor(max / 2)), per = mz.length / groups, m2 = [], y2 = [];
      for (var g = 0; g < groups; g++) {
        var g0 = Math.floor(g * per), g1 = Math.min(mz.length, Math.floor((g + 1) * per));
        if (g1 <= g0) continue;
        var iMin = g0, iMax = g0;
        for (var q = g0 + 1; q < g1; q++) { if (y[q] < y[iMin]) iMin = q; if (y[q] > y[iMax]) iMax = q; }
        (iMin < iMax ? [iMin, iMax] : iMin > iMax ? [iMax, iMin] : [iMax]).forEach(function (k) { m2.push(mz[k]); y2.push(y[k]); });
      }
      mz = m2; y = y2;
    }
    var out = {mz: Float64Array.from(mz), y: Float64Array.from(y), scans: idx.length,
               polarity: o.polarity || null, bin_width: step, points: points};
    if (idx.length) out.rt = [st.rt[idx[0]], st.rt[idx[idx.length - 1]]];
    if (nearest) out.nearest = true;
    return out;
  }

  LCMS.view = {
    _mock: true,
    ready: function () { return !!cur; },
    info: function () { return cur ? viewInfo(cur.store) : null; },
    source: function () { return cur ? cur.store.source : null; },
    whenLoaded: function () { return cur ? Promise.resolve(viewInfo(cur.store)) : Promise.reject(noRun()); },
    heatmap: function (req) {
      req = Object.assign({}, req || {});
      var id = req.id;
      delete req.channel;
      var st = mapStore();
      if (!st) return Promise.reject(noRun());
      return needScript('LCMSHeatmap', 'heatmap_core.js').then(function (H) {
        var map;
        try { map = H.handle(st, req); } catch (e) { throw coreError(e); }
        if (id != null) map.id = id;
        return map;
      });
    },
    tic: function (req) {
      var st = mapStore();
      if (!st) return Promise.reject(noRun());
      if (['windows', 'trace', 'suggest'].indexOf(req && req.op) < 0) {
        return Promise.reject(fail('E_INPUT', '未知的 TIC 查询：' + String(req && req.op), 'unknown TIC query ' + (req && req.op)));
      }
      return needScript('LCMSTic', 'tic_core.js').then(function (T) {
        try { return T.handle(st, Object.assign({}, req || {})); } catch (e) { throw coreError(e); }
      });
    },
    // a species' averaged spectrum for the m/z range in view (bridge.js: LCMS.view.sumSpectrum)
    sumSpectrum: function (req) {
      req = Object.assign({}, req || {});
      var channel = req.channel || 'sumSpectrum';
      delete req.channel;
      if (!cur) return Promise.reject(noRun());
      var st = cur.store;
      var c = sumChannels[channel] || (sumChannels[channel] = {seq: 0});
      var my = ++c.seq;
      var wait = LCMS.mockSumDelayMs != null ? LCMS.mockSumDelayMs : 30;
      return needScript('LCMSSpectrum', 'spectrum_core.js').then(function (Sp) {
        return delay(wait).then(function () {
          if (c.seq !== my) throw fail('E_STALE', '已被更新的请求取代', 'replaced by a newer request');
          try { return Sp.handle(st, req); } catch (e) { throw coreError(e); }
        });
      });
    },
    chromatograms: function () {
      if (!cur) return Promise.resolve([]);
      return Promise.resolve(cur.store.chrom.map(function (c) { return Object.assign({}, c, {t: c.t.slice(), y: c.y.slice()}); }));
    },
    eic: function (mzLo, mzHi, o) {
      o = o || {};
      if (!cur) return Promise.reject(fail('E_INPUT', '尚未读入数据', 'no run'));
      var st = cur.store, n = st.rt.length;
      var lo = o.rtRange ? o.rtRange[0] : -Infinity, hi = o.rtRange ? o.rtRange[1] : Infinity;
      var t = [], y = [];
      for (var i = 0; i < n; i++) {
        if (st.rt[i] < lo || st.rt[i] > hi) continue;
        if (o.polarity && st.pol[i] && st.pol[i] !== o.polarity) continue;
        var a = st.off[i], b = st.off[i + 1];
        var j = lowerBound(st.mz, mzLo, a, b), s = 0;
        for (; j < b && st.mz[j] <= mzHi; j++) s += st.inten[j];
        t.push(st.rt[i]); y.push(s);
      }
      return Promise.resolve({t: Float64Array.from(t), y: Float64Array.from(y)});
    },
    spectrum: function (rtLo, rtHi, o) {
      o = o || {};
      if (!cur) return Promise.reject(fail('E_INPUT', '尚未读入数据', 'no run'));
      if (!o.channel) return Promise.resolve(binnedSpectrum(rtLo, rtHi, o));
      // the newest request of the channel wins, as VIEW.channelQ
      var c = sumChannels['spectrum:' + o.channel] || (sumChannels['spectrum:' + o.channel] = {seq: 0});
      var my = ++c.seq;
      return delay(LCMS.mockSumDelayMs != null ? LCMS.mockSumDelayMs : 30).then(function () {
        if (c.seq !== my) throw fail('E_STALE', '已被更新的请求取代', 'replaced by a newer request');
        if (!cur) throw fail('E_INPUT', '尚未读入数据', 'no run');
        return binnedSpectrum(rtLo, rtHi, o);
      });
    },
    scanAt: function (rt, o) {
      o = o || {};
      if (!cur) return Promise.reject(fail('E_INPUT', '尚未读入数据', 'no run'));
      var st = cur.store, i = LCMS.view._nearest(rt, o.polarity);
      if (i < 0) return Promise.reject(fail('E_INPUT', '没有扫描', 'no scan'));
      var a = st.off[i], b = st.off[i + 1];
      return Promise.resolve({index: i, rt: st.rt[i], polarity: st.pol[i] || o.polarity || null, mz: st.mz.slice(a, b),
                              y: Float64Array.from(st.inten.slice(a, b))});
    },
    _nearest: function (rt, pol) {
      var st = cur.store, best = -1, bd = Infinity;
      for (var i = 0; i < st.rt.length; i++) {
        if (pol && st.pol[i] && st.pol[i] !== pol) continue;
        var d = Math.abs(st.rt[i] - rt);
        if (d < bd) { bd = d; best = i; }
      }
      return best;
    }
  };

  // -------------------------------------------------------------- saving: always a download here
  // the name as bridge.js makes it (its LCMS.saveFile.fileName where the page has it)
  var EXT = {'image/png': '.png', 'image/svg+xml': '.svg', 'text/csv': '.csv', 'application/json': '.json',
             'application/pdf': '.pdf', 'text/plain': '.txt', 'text/html': '.html',
             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx'};
  var bridgeName = LCMS.saveFile && LCMS.saveFile.fileName;
  function fileName(filename, type) {
    if (bridgeName) return bridgeName(filename, type);
    var name = String(filename || '').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '_').replace(/^[\s.]+|[\s.]+$/g, '');
    if (!name) name = 'lcmsdeconv-export';
    if (EXT[type] && !/\.[A-Za-z0-9]{1,5}$/.test(name)) name += EXT[type];
    return name;
  }
  LCMS.saveFile = function (data, filename, mime) {
    var base = String(mime || '').split(';')[0].trim().toLowerCase();
    var blob = data instanceof Blob ? (mime && !data.type ? new Blob([data], {type: mime}) : data)
      : typeof data === 'string' ? new Blob([data], {type: mime || 'text/plain;charset=utf-8'})
        : new Blob([data], {type: mime || 'application/octet-stream'});
    base = base || String(blob.type || '').split(';')[0].trim().toLowerCase();
    var name = fileName(filename, base);
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = name;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 4000);
    return Promise.resolve({saved: true, method: 'download', name: name});
  };
  LCMS.saveFile.fileName = fileName;
})();

/* lcmsdeconv web page, development mode (?mock=1): a stand-in for the engine. LCMS.api and
 * LCMS.view answer from the synthetic sample data in tests/fixtures/mock_data.js (made from real
 * lcmsdeconv results), with delays that imitate the engine's progress. Nothing here processes
 * data; the theoretical masses are a rough stand-in for the real calculation. Files are always
 * saved by download ({saved: true, method: 'download', name}, the name made as bridge.js makes
 * it: characters Windows refuses replaced, the type's extension added to a name without one).
 *
 * As with the real engine (bridge.js): LCMS.view.heatmap(req) and LCMS.view.tic(req) answer from
 * heatmap_core.js / tic_core.js (loaded from this file's folder when the page has not loaded them)
 * on LCMS.heatmapStore where a test page sets one, else on the open run; after processing the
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
        chrom: v.chrom.map(function (c) {
          return {key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity,
                  t: Float64Array.from(c.t), y: Float64Array.from(c.y)};
        })
      };
    }
    return Object.assign({source: source}, r._arrays);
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
    Se: [79.9165213, 78.96], Fe: [55.9349375, 55.845]
  };
  // heavier isotopes: [nominal offset, abundance relative to the lightest]
  var ISO = {C: [[1, 0.0108]], H: [[1, 0.000115]], N: [[1, 0.00366]], O: [[1, 0.00038], [2, 0.00205]],
             S: [[1, 0.0079], [2, 0.0447]], Cl: [[2, 0.3199]], K: [[2, 0.0722]], Br: [[2, 0.9728]]};
  var NUC = {
    dna: {A: 'C10H12N5O5P', C: 'C9H12N3O6P', G: 'C10H12N5O6P', T: 'C10H13N2O7P'},
    rna: {A: 'C10H12N5O6P', C: 'C9H12N3O7P', G: 'C10H12N5O7P', U: 'C9H11N2O8P'}
  };
  var AA = {G: 'C2H3NO', A: 'C3H5NO', S: 'C3H5NO2', P: 'C5H7NO', V: 'C5H9NO', T: 'C4H7NO2', C: 'C3H5NOS', L: 'C6H11NO',
            I: 'C6H11NO', N: 'C4H6N2O2', D: 'C4H5NO3', Q: 'C5H8N2O2', K: 'C6H12N2O', E: 'C5H7NO3', M: 'C5H9NOS',
            H: 'C6H7N3O', F: 'C9H9NO', R: 'C6H12N4O', Y: 'C9H9NO2', W: 'C11H10N2O'};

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

  function compute(spec) {
    var errs = [];
    var warns = [];
    var details = {};
    var comp = {}, desc = '', related = [];
    try {
      if (!spec || !spec.kind) throw '没有样品信息';
      if (spec.kind === 'formula') {
        comp = parseFormula(spec.formula);
        desc = '分子式';
      } else if (spec.kind === 'oligo_sequence' || spec.kind === 'oligo_composition') {
        var bb = spec.backbone === 'rna' ? 'rna' : 'dna';
        var counts = {}, n = 0, ps = 0;
        if (spec.kind === 'oligo_sequence') {
          var s = String(spec.sequence || '').toUpperCase().replace(/[\s\-_]+/g, '');
          var stars = (s.match(/\*/g) || []).length;
          var given = spec.ps_count === undefined || spec.ps_count === null ? null : Number(spec.ps_count);
          if (stars && given && given !== stars) throw '硫代连接数（ps_count = ' + given + '）与序列中 \'*\' 的个数（' + stars + '）不一致';
          if (stars && given === 0) warns.push('序列中有 ' + stars + ' 个 \'*\'：按序列计硫代连接数（未采用填写的 0）。');
          ps = stars || given || 0;
          s.replace(/\*/g, '').split('').forEach(function (L) {
            if (!NUC[bb][L]) throw '序列中有无法识别的碱基：' + L;
            counts[L] = (counts[L] || 0) + 1;
            n++;
          });
        } else {
          Object.keys(spec.composition || {}).forEach(function (L) {
            if (!NUC[bb][L]) throw (bb === 'rna' ? 'RNA' : 'DNA') + ' 中没有碱基 ' + L;
            counts[L] = Number(spec.composition[L]) || 0;
            n += counts[L];
          });
          ps = Number(spec.ps_count) || 0;
        }
        if (n < 1) throw '至少需要一个碱基';
        if (ps > n - 1) throw 'PS 个数（' + ps + '）不能多于连接数（' + (n - 1) + '）';
        Object.keys(counts).forEach(function (L) { add(comp, parseFormula(NUC[bb][L]), counts[L]); });
        add(comp, {H: 2, O: 1});
        add(comp, {H: 1, P: 1, O: 3}, -1);
        if (spec.five_prime === 'phosphate') add(comp, {H: 1, P: 1, O: 3});
        if (spec.three_prime === 'phosphate') add(comp, {H: 1, P: 1, O: 3});
        add(comp, {O: -ps, S: ps});
        desc = n + ' nt ' + (bb === 'rna' ? 'RNA' : 'DNA') + (ps ? '，PS ' + ps + ' 个' : '');
        details = {backbone: bb, n_residues: n, ps_count: ps};
        for (var k = 1; k <= Math.min(2, ps); k++) {
          related.push({label_zh: 'PS→PO ×' + k, delta: -k * (EL.S[0] - EL.O[0])});
        }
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
      } else if (spec.kind === 'mass') {
        var m = Number(spec.mass);
        if (!isFinite(m) || m <= 0) throw '期望质量须为正数';
        var isMono = spec.mass_kind === 'mono';
        return {ok: true, errors_zh: [], formula: '', mono_mass: isMono ? m : null, average_mass: isMono ? null : m,
                most_abundant_mass: null, pattern: {mass: [], abundance: []},
                description_zh: '期望' + (isMono ? '单同位素' : '平均') + '质量（无分子式，不计算同位素分布）', related: []};
      } else throw '未知类型：' + spec.kind;
      if (spec.extra_formula) {
        add(comp, extraFormula(spec.extra_formula));
        if (Object.keys(comp).some(function (e) { return comp[e] < 0; })) throw '加上附加组成后有元素的原子数为负：请检查附加组成。';
        details.extra_formula = String(spec.extra_formula);
        desc += '，另加组成 ' + spec.extra_formula;
      }
    } catch (e) {
      errs.push(typeof e === 'string' ? e : String(e && e.message || e));
      return {ok: false, errors_zh: errs, warnings_zh: warns, formula: '', mono_mass: null, average_mass: null, most_abundant_mass: null,
              pattern: {mass: [], abundance: []}, description_zh: '', related: [], details: {}};
    }
    var mm = masses(comp);
    var pat = pattern(comp, mm[0]);
    var mostI = pat.abundance.indexOf(Math.max.apply(null, pat.abundance.length ? pat.abundance : [1]));
    related.forEach(function (r) {
      r.mono_mass = mm[0] + r.delta;
      r.average_mass = mm[1] + r.delta;
      r.label_zh += '（计算值，仅供比对）';
    });
    return {ok: true, errors_zh: [], warnings_zh: warns, formula: formulaText(comp), mono_mass: mm[0], average_mass: mm[1],
            most_abundant_mass: pat.mass[mostI] || mm[0], pattern: pat, description_zh: desc + '（示例计算，近似值）',
            related: related, details: details};
  }

  function matchTarget(spec, tol) {
    var t = compute(spec);
    var out = {target: t, matches: [], best: null};
    if (!t.ok || !lastBundle) return out;
    var tolDa = tol && tol.tolDa, tolPpm = tol && tol.tolPpm;
    var cands = [{label_zh: spec.name || '目标分子', mono: t.mono_mass, average: t.average_mass}];
    (t.related || []).forEach(function (r) { cands.push({label_zh: r.label_zh, mono: r.mono_mass, average: r.average_mass}); });
    Object.keys(lastBundle.species).forEach(function (k) {
      var sp = lastBundle.species[k];
      cands.forEach(function (c, ci) {
        var basis = sp.mass_type === 'mono' && c.mono !== null ? 'mono' : 'average';
        var ref = basis === 'mono' ? c.mono : (c.average !== null ? c.average : c.mono);
        if (ref === null || ref === undefined) return;
        var d = sp.mass - ref, ppm = 1e6 * d / ref;
        var ok = tolPpm ? Math.abs(ppm) <= tolPpm : Math.abs(d) <= (tolDa || (basis === 'mono' ? 0.02 : 2.0));
        if (ok) out.matches.push({species_id: sp.id, label_zh: c.label_zh, delta_da: d, delta_ppm: ppm, basis: basis, _rank: ci});
      });
    });
    out.matches.sort(function (a, b) { return a._rank - b._rank || Math.abs(a.delta_da) - Math.abs(b.delta_da); });
    out.matches.forEach(function (m) { delete m._rank; });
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
        if (opts.uvCsv) ri.notes_zh = (ri.notes_zh || []).concat(['UV 来自另附的 CSV：' + opts.uvCsv.name]);
        cur = {key: key, runInfo: ri, store: storeOf(key, 'opened'), name: name, engineOpen: true};
        lastBundle = null;
        bus.emit('run:opened', {runInfo: ri});
        return ri;
      });
    },
    process: function (opts, onProgress) {
      return processRun(opts, onProgress).then(function (b) {
        // the processed run is in the view before process:done, as with the View worker
        cur.store = storeOf(cur.key, 'processed');
        bus.emit('process:done', {bundle: b});
        return b;
      }, function (e) {
        bus.emit('process:error', {code: e && e.code, message_zh: e && e.message_zh, detail: (e && e.detail) || ''});
        throw e;
      });
    },
    target: function (spec) { return delay(60).then(function () { return compute(spec); }); },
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
  // heatmap_core.js / tic_core.js: the page's, else loaded from this file's folder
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
            kind: st.kind || null, source: st.source || null, modules: {heatmap: !!window.LCMSHeatmap, tic: !!window.LCMSTic},
            chromatograms: st.chrom.map(function (c) { return {key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity, points: c.t.length}; })};
  }
  function mapStore() { return LCMS.heatmapStore || (cur && cur.store) || null; }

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
      var st = cur.store;
      var idx = scansIn(st, rtLo, rtHi, o.polarity);
      if (!idx.length) {
        var near = LCMS.view._nearest(rtLo + (rtHi - rtLo) / 2, o.polarity);
        if (near >= 0) idx = [near];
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
      var max = o.maxPoints || 20000;
      if (mz.length > max) {  // keep the highest point of each chunk
        var w = Math.ceil(mz.length / max), m2 = [], y2 = [];
        for (var c = 0; c < mz.length; c += w) {
          var bi = c;
          for (var q = c; q < Math.min(mz.length, c + w); q++) if (y[q] > y[bi]) bi = q;
          m2.push(mz[bi]); y2.push(y[bi]);
        }
        mz = m2; y = y2;
      }
      return Promise.resolve({mz: Float64Array.from(mz), y: Float64Array.from(y), scans: idx.length});
    },
    scanAt: function (rt, o) {
      o = o || {};
      if (!cur) return Promise.reject(fail('E_INPUT', '尚未读入数据', 'no run'));
      var st = cur.store, i = LCMS.view._nearest(rt, o.polarity);
      if (i < 0) return Promise.reject(fail('E_INPUT', '没有扫描', 'no scan'));
      var a = st.off[i], b = st.off[i + 1];
      return Promise.resolve({index: i, rt: st.rt[i], mz: st.mz.slice(a, b), y: Float64Array.from(st.inten.slice(a, b))});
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

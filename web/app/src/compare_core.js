/*
 * lcmsdeconv web: comparison of several results (pure computation, no DOM).
 *
 * Classic script for a page (defines self.LCMSCompare) and a CommonJS module for Node
 * (module.exports); web/app/tests/compare_core.test.mjs tests it in plain Node. The page's
 * 「结果对比」 keeps a slim copy of each result saved there (snapshot) and lines the species of the
 * chosen results up (match):
 *
 *   LCMSCompare.snapshot(bundle, info) -> set
 *     The species of a result as the species table lists them (adduct forms left out), with what
 *     the comparison shows: name, masses, polarity, apex and bounds, amount (percent of the
 *     primary basis), areas, listed charges and the highest judgement level; the effective
 *     method's settings flattened (settingsMap) and the run's switches. info: {id, name, saved_at,
 *     key, run: {name, file, fingerprint}, verdicts: {species id: verdict}}.
 *
 *   LCMSCompare.settingsMap(yaml, cli) -> {"section.key": "value", ...}
 *     The block YAML the engine writes for a method, flattened (a list is one value, "[a, b]"),
 *     with cli.overrides (the settings changed for the run) on top and the run's switches as
 *     "cli.<name>" (null switches left out). Values are written one way (canon: 3.0 and 3 are
 *     "3"), so that a value written differently is not a difference.
 *
 *   LCMSCompare.settingsDiff(sets) -> [{key, values: [string|null per set]}]
 *     The keys whose values differ between the sets (a key one set lacks counts as different),
 *     in the method file's order; "lcmsdeconv_version" and "description" are left out.
 *
 *   LCMSCompare.match(sets, opts) -> {groups, sets: [{n, shared, only}], overlap: [[n]]}
 *     Species of different sets are the same species when they have the same polarity, a mass of
 *     the same kind within opts.ppm (30) ppm or opts.da (0.05) Da, whichever is wider, and apexes
 *     at most opts.rt (0.25) min apart or one apex within the other's bounds (opts.rtEdge 0.02
 *     min beyond them): the rule a review uses to find its species in another result. Sets are
 *     taken in order, the closest pairs first; each group holds at most one species of a set.
 *     opts.ref (index, default 0) is the set the differences are taken against (the first set
 *     with the species where the reference set lacks it). A group: {members: [species|null],
 *     present, polarity, mass, mass_kind, rt, name, ref, dmass_ppm: [..], dpct: [..], pct_range}.
 *     overlap[i][j]: the species of set i found in set j.
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSCompare = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  var SCHEMA = 'lcmsdeconv.web.compare/1';
  var DEFAULTS = {ppm: 30, da: 0.05, rt: 0.25, rtEdge: 0.02};
  var LEVEL_RANK = {info: 1, warn: 2, problem: 3};
  var SKIP_KEYS = {lcmsdeconv_version: 1, description: 1};

  function num(v) { return typeof v === 'number' && isFinite(v) ? v : null; }

  // ------------------------------------------------------------------ snapshot
  function maxLevel(js) {
    var best = null;
    (js || []).forEach(function (j) {
      if (j && LEVEL_RANK[j.level] && (!best || LEVEL_RANK[j.level] > LEVEL_RANK[best])) best = j.level;
    });
    return best;
  }

  function charges(sp) {
    var c = sp.charges_listed;
    if (!Array.isArray(c) || !c.length) return '';
    var z = c.slice().sort(function (a, b) { return a - b; });
    return z.length > 2 && z[z.length - 1] - z[0] === z.length - 1 ? z[0] + '–' + z[z.length - 1] : z.join(', ');
  }

  /** The amount of a species row as the species table's primary column shows it. */
  function percentOf(sp) {
    var p = num(sp.percent);
    if (p === null) p = num(sp.percent_base);
    if (p === null) p = num(sp.percent_merged);
    return p;
  }

  function snapshot(bundle, info) {
    info = info || {};
    var b = bundle || {};
    var species = b.species || {};
    var order = Array.isArray(b.species_order) && b.species_order.length ? b.species_order : Object.keys(species);
    var verdicts = info.verdicts || {};
    var list = [];
    order.forEach(function (id) {
      var sp = species[id];
      if (!sp) return;
      if (sp.adduct_form_of !== null && sp.adduct_form_of !== undefined) return;   // a form, listed under its species
      if (sp.in_table === false) return;
      list.push({
        id: sp.id, name: String(sp.name || '').trim(), mass: num(sp.mass), mass_type: sp.mass_type || null,
        mass_mono: num(sp.mass_mono), mass_average: num(sp.mass_average), polarity: num(sp.polarity),
        rt: num(sp.rt_apex), rt_start: num(sp.rt_start), rt_end: num(sp.rt_end),
        pct: percentOf(sp), area: num(sp.area), area_all_forms: num(sp.area_all_forms),
        charges: charges(sp), level: maxLevel(sp.judgements),
        verdict: verdicts[sp.id] || verdicts[String(sp.id)] || null
      });
    });
    var method = b.method || {};
    var sw = b.software || {};
    return {
      schema: SCHEMA,
      id: info.id || null,
      name: info.name || method.name || 'result',
      saved_at: info.saved_at || null,
      key: info.key || null,
      run: info.run || (b.run ? {name: b.run.name || '', file: b.run.file || '', fingerprint: null} : null),
      method: {name: method.name || ''},
      software: sw.lcmsdeconv || sw.version || '',
      settings: settingsMap(method.yaml || '', b.cli || {}),
      species: list
    };
  }

  // ------------------------------------------------------------------ settings
  function scalar(s) {
    s = String(s).trim();
    if (s.length >= 2 && ((s[0] === '"' && s[s.length - 1] === '"') || (s[0] === "'" && s[s.length - 1] === "'"))) return s.slice(1, -1);
    return s;
  }

  /** A value as text, the same however it was written: numbers as JavaScript writes them
   *  ("3.0", "3" and 3 are "3"; "2.0e-05" is "0.00002"), lists "[a, b]", mappings "{k: v}". */
  function canon(v) {
    if (v === null || v === undefined) return 'null';
    if (Array.isArray(v)) return '[' + v.map(canon).join(', ') + ']';
    if (typeof v === 'object') return '{' + Object.keys(v).map(function (k) { return k + ': ' + canon(v[k]); }).join(', ') + '}';
    if (typeof v === 'number') return isFinite(v) ? String(v) : String(v);
    if (typeof v === 'boolean') return v ? 'true' : 'false';
    var s = String(v).trim();
    if (/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(s) && isFinite(Number(s))) return String(Number(s));
    if (s === '~' || s === 'null' || s === 'Null' || s === 'NULL') return 'null';
    if (s === 'True' || s === 'TRUE') return 'true';
    if (s === 'False' || s === 'FALSE') return 'false';
    var fl = /^\[(.*)\]$/.exec(s);
    if (fl) return '[' + (fl[1].trim() ? fl[1].split(',').map(function (x) { return canon(scalar(x)); }).join(', ') : '') + ']';
    return s;
  }

  /** The engine's block YAML, flattened: nested keys joined by ".", a list one value
   *  ("[a, b]"; a list of mappings "[{k: v, k2: v2}, {...}]"). Flow values ("[1, 2]", "{}")
   *  are kept as written. */
  function settingsMap(yaml, cli) {
    var out = {};
    var stack = [];            // [{indent, key}]
    var listKey = null, listIndent = -1, list = null, item = null, itemIndent = -1;
    function flushItem() {
      if (item) list.push('{' + item.join(', ') + '}');
      item = null; itemIndent = -1;
    }
    function flushList() {
      flushItem();
      if (listKey !== null && list.length) out[listKey] = '[' + list.join(', ') + ']';
      listKey = null; list = null; listIndent = -1;
    }
    String(yaml || '').split(/\r?\n/).forEach(function (raw) {
      var line = raw.replace(/\s+#.*$/, '');
      if (!line.trim() || /^\s*#/.test(line)) return;
      var indent = line.length - line.replace(/^\s+/, '').length;
      var text = line.trim();
      var m;
      if (listKey !== null && indent >= listIndent && (text.indexOf('- ') === 0 || text === '-')) {
        flushItem();
        var body = text.slice(1).trim();
        m = /^([^:\[\]{}"']+):(?:\s+(.*))?$/.exec(body);
        if (m) { item = [m[1].trim() + ': ' + canon(scalar(m[2] === undefined ? '' : m[2]))]; itemIndent = indent + 2; }
        else list.push(canon(scalar(body)));
        return;
      }
      if (item && indent >= itemIndent && (m = /^([^:]+):(?:\s+(.*))?$/.exec(text))) {
        item.push(m[1].trim() + ': ' + canon(scalar(m[2] === undefined ? '' : m[2])));
        return;
      }
      if (listKey !== null) {
        var had = list.length || item;
        flushList();
        if (had) {
          // the list is done: the section it was read as is not one
          while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
        }
      }
      m = /^([^:]+):(?:\s+(.*))?$/.exec(text);
      if (!m) return;
      while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
      var key = stack.map(function (s) { return s.key; }).concat([m[1].trim()]).join('.');
      var val = m[2] === undefined ? '' : m[2];
      if (val === '') {
        // a section, or a list that follows on the next lines
        stack.push({indent: indent, key: m[1].trim()});
        listKey = key; list = []; listIndent = indent;
        return;
      }
      out[key] = canon(scalar(val));
    });
    if (listKey !== null) flushList();
    var c = cli || {};
    // the settings changed for the run (the engine's method text has them already; a result
    // without them in its text still shows them)
    var ov = c.overrides || {};
    Object.keys(ov).forEach(function (k) { out[k] = canon(ov[k]); });
    var camel = {merge_adduct_forms: 'mergeAdductForms', split_isobaric_forms: 'splitIsobaricForms',
                 rt_window: 'rtWindow', assume_polarity: 'assumePolarity'};
    Object.keys(camel).forEach(function (k) {
      var v = c[k] !== undefined ? c[k] : c[camel[k]];
      if (v === null || v === undefined) return;
      out['cli.' + k] = canon(v);
    });
    return out;
  }

  function settingsDiff(sets) {
    var keys = [], seen = {};
    sets.forEach(function (s) {
      Object.keys(s.settings || {}).forEach(function (k) {
        if (!seen[k] && !SKIP_KEYS[k]) { seen[k] = 1; keys.push(k); }
      });
    });
    var out = [];
    keys.forEach(function (k) {
      var vals = sets.map(function (s) {
        var v = (s.settings || {})[k];
        return v === undefined ? null : v;
      });
      for (var i = 1; i < vals.length; i++) {
        if (vals[i] !== vals[0]) { out.push({key: k, values: vals}); return; }
      }
    });
    return out;
  }

  // ------------------------------------------------------------------ matching
  /** How far species a and b are apart in tolerances (0: the same values), or null where they
   *  are not the same species (see match). */
  function score(a, b, o) {
    if (!a || !b) return null;
    if (a.polarity && b.polarity && (a.polarity > 0) !== (b.polarity > 0)) return null;
    var best = null;
    var pairs = [['mass_mono', 'mass_mono'], ['mass_average', 'mass_average']];
    if ((a.mass_type || null) === (b.mass_type || null)) pairs.push(['mass', 'mass']);
    pairs.forEach(function (k) {
      var x = num(a[k[0]]), y = num(b[k[1]]);
      if (x === null || y === null) return;
      var d = Math.abs(x - y) / Math.max(o.da, o.ppm * 1e-6 * Math.abs(x));
      if (d <= 1 && (best === null || d < best)) best = d;
    });
    if (best === null) return null;
    if (a.rt !== null && b.rt !== null && a.rt !== undefined && b.rt !== undefined) {
      var dr = Math.abs(a.rt - b.rt);
      var inside = function (t, lo, hi) {
        return lo !== null && hi !== null && lo !== undefined && hi !== undefined && t >= lo - o.rtEdge && t <= hi + o.rtEdge;
      };
      if (dr > o.rt && !inside(a.rt, b.rt_start, b.rt_end) && !inside(b.rt, a.rt_start, a.rt_end)) return null;
      best += dr / o.rt;
    }
    return best;
  }

  function options(opts) {
    var o = {};
    Object.keys(DEFAULTS).forEach(function (k) {
      var v = opts && num(opts[k]);
      o[k] = v !== null && v > 0 ? v : DEFAULTS[k];
    });
    o.ref = opts && num(opts.ref) !== null ? opts.ref : 0;
    return o;
  }

  /** The mass two species are compared on: monoisotopic where both have one, else average,
   *  else the main mass (same type). */
  function massPair(a, b) {
    if (num(a.mass_mono) !== null && num(b.mass_mono) !== null) return [a.mass_mono, b.mass_mono, 'mono'];
    if (num(a.mass_average) !== null && num(b.mass_average) !== null) return [a.mass_average, b.mass_average, 'average'];
    return [a.mass, b.mass, a.mass_type || ''];
  }

  function match(sets, opts) {
    var o = options(opts);
    var n = sets.length;
    var groups = [];
    sets.forEach(function (set, si) {
      var sp = (set && set.species) || [];
      var cand = [];
      sp.forEach(function (s, k) {
        groups.forEach(function (g, gi) {
          if (g.members[si]) return;
          var worst = null, ok = true;
          for (var j = 0; j < si; j++) {
            var m = g.members[j];
            if (!m) continue;
            var d = score(m, s, o);
            if (d === null) { ok = false; break; }
            if (worst === null || d > worst) worst = d;
          }
          if (ok && worst !== null) cand.push({d: worst, k: k, g: gi});
        });
      });
      cand.sort(function (a, b) { return a.d - b.d || a.g - b.g || a.k - b.k; });
      var taken = {}, filled = {};
      cand.forEach(function (c) {
        if (taken[c.k] || filled[c.g]) return;
        taken[c.k] = 1; filled[c.g] = 1;
        groups[c.g].members[si] = sp[c.k];
      });
      sp.forEach(function (s, k) {
        if (taken[k]) return;
        var members = new Array(n);
        for (var j = 0; j < n; j++) members[j] = null;
        members[si] = s;
        groups.push({members: members});
      });
    });
    groups.forEach(function (g) {
      for (var j = 0; j < n; j++) if (g.members[j] === undefined) g.members[j] = null;
      var ref = g.members[o.ref] ? o.ref : g.members.findIndex(function (m) { return !!m; });
      var r = g.members[ref];
      g.ref = ref;
      g.present = g.members.filter(Boolean).length;
      g.polarity = r.polarity;
      g.mass = r.mass;
      g.mass_kind = r.mass_type;
      g.rt = r.rt;
      g.name = r.name || '';
      g.dmass_da = g.members.map(function (m) {
        if (!m || m === r) return m ? 0 : null;
        var p = massPair(r, m);
        return num(p[0]) !== null && num(p[1]) !== null ? p[1] - p[0] : null;
      });
      g.dmass_ppm = g.dmass_da.map(function (d) { return d === null || !r.mass ? null : 1e6 * d / r.mass; });
      g.drt = g.members.map(function (m) { return m && num(m.rt) !== null && num(r.rt) !== null ? m.rt - r.rt : null; });
      g.dpct = g.members.map(function (m) { return m && num(m.pct) !== null && num(r.pct) !== null ? m.pct - r.pct : null; });
      var pcts = g.members.map(function (m) { return m ? num(m.pct) : null; });
      var have = pcts.filter(function (p) { return p !== null; });
      // a set without the species counts as 0 %
      var all = pcts.map(function (p, j) { return p !== null ? p : (g.members[j] ? null : 0); }).filter(function (p) { return p !== null; });
      g.pct_range = all.length ? Math.max.apply(null, all) - Math.min.apply(null, all) : null;
      g.pct_max = have.length ? Math.max.apply(null, have) : null;
    });
    // by polarity, then the reference mass
    groups.sort(function (a, b) { return (b.polarity || 0) - (a.polarity || 0) || (a.mass || 0) - (b.mass || 0); });
    var per = sets.map(function (s, i) {
      var mine = groups.filter(function (g) { return g.members[i]; });
      return {
        n: mine.length,
        shared: mine.filter(function (g) { return g.present === n; }).length,
        only: mine.filter(function (g) { return g.present === 1; }).length
      };
    });
    var overlap = sets.map(function (s, i) {
      return sets.map(function (t, j) {
        return groups.filter(function (g) { return g.members[i] && g.members[j]; }).length;
      });
    });
    return {groups: groups, sets: per, overlap: overlap, opts: o};
  }

  /** Rows of a CSV of the comparison: a header, then a row per group. */
  function csvRows(sets, res, labels) {
    var head = ['组', '极性', '质量 (Da)', '质量类型', 'RT (min)', '名称', '出现于'];
    sets.forEach(function (s, i) {
      var l = labels ? labels[i] : String(i + 1);
      head.push(l + ' 物种编号', l + ' 质量 (Da)', l + ' Δ质量 (ppm)', l + ' RT (min)', l + ' 含量 %', l + ' Δ含量（百分点）');
    });
    var rows = [head];
    res.groups.forEach(function (g, gi) {
      var row = [gi + 1, g.polarity > 0 ? '正' : g.polarity < 0 ? '负' : '', g.mass, g.mass_kind || '', g.rt, g.name, g.present + '/' + sets.length];
      g.members.forEach(function (m, i) {
        if (!m) { row.push('', '', '', '', '', ''); return; }
        row.push(m.id, m.mass, g.dmass_ppm[i], m.rt, m.pct, g.dpct[i]);
      });
      rows.push(row);
    });
    return rows;
  }

  return {
    SCHEMA: SCHEMA, DEFAULTS: DEFAULTS,
    snapshot: snapshot, settingsMap: settingsMap, settingsDiff: settingsDiff,
    score: function (a, b, opts) { return score(a, b, options(opts)); },
    match: match, csvRows: csvRows
  };
}));

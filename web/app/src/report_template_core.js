/*
 * lcmsdeconv web: report templates (pure computation, no DOM).
 *
 * Classic script for a page (defines self.LCMSReportTemplate) and a CommonJS module for Node
 * (module.exports); web/app/tests/report_template_core.test.mjs compares it with the Python side
 * (lcmsdeconv.report.template), which builds the Word, PDF and HTML reports from a template:
 *
 *   LCMSReportTemplate.SPEC
 *     What a template can hold: its schema, the sections (id, default heading), the title block's
 *     rows (id, label), the species table's columns (id, header), the placeholders (name, what it
 *     holds), the numbering styles and the default template. The block between the SPEC markers is
 *     JSON, the same as lcmsdeconv.report.template.spec().
 *
 *   LCMSReportTemplate.normalize(obj) -> {tpl, warnings}
 *     obj as the report reads it (check_template): unknown keys, sections, columns and rows left
 *     out, a section the list leaves out added at its default place, a value of the wrong kind
 *     taking the default; warnings in Chinese, the same texts. Throws on a JSON value that is not
 *     an object or names another schema.
 *
 *   LCMSReportTemplate.fill(text, values, unknown) -> string
 *     The placeholders {名称} replaced ({{ and }} write a brace); a name values lacks is left as
 *     written and added to the array unknown.
 *
 *   LCMSReportTemplate.outline(tpl, values) -> {title, header, footer, fields, info, intro,
 *     sections, columns, closing, signatures, unknown}
 *     What the report will hold, for the editor's preview (headings numbered, texts filled).
 *
 *   LCMSReportTemplate.values(bundle, summary) -> {name: value}
 *     The placeholders' values from a result and its final results' summary (the preview's; the
 *     report computes its own).
 */
(function (root) {
  'use strict';

  /* SPEC-BEGIN */
  var SPEC = {
    "schema": "lcmsdeconv.report-template/1",
    "sections": [
      [
        "sample",
        "样品信息与理论值"
      ],
      [
        "summary",
        "结果概要"
      ],
      [
        "chromatograms",
        "色谱图与峰表"
      ],
      [
        "species",
        "物种结果（最终）"
      ],
      [
        "review",
        "审阅结论与备注"
      ],
      [
        "judgements",
        "软件判别意见（逐物种）"
      ],
      [
        "species_pages",
        "逐物种详情"
      ],
      [
        "notes",
        "人工标注"
      ],
      [
        "method",
        "处理方法与版本"
      ]
    ],
    "title_fields": [
      [
        "run",
        "运行"
      ],
      [
        "file",
        "文件"
      ],
      [
        "fingerprint",
        "文件指纹 (SHA-256)"
      ],
      [
        "method",
        "方法"
      ],
      [
        "software",
        "软件"
      ],
      [
        "basis",
        "主要计量基准"
      ],
      [
        "reviewer",
        "审阅人"
      ],
      [
        "status",
        "审阅状态"
      ],
      [
        "review_updated",
        "审阅更新时间"
      ],
      [
        "generated",
        "报告生成时间"
      ]
    ],
    "species_columns": [
      [
        "id",
        "编号"
      ],
      [
        "name",
        "物种"
      ],
      [
        "mass",
        "质量 (Da)"
      ],
      [
        "rt",
        "RT (min)"
      ],
      [
        "area",
        "面积"
      ],
      [
        "percent_software",
        "软件 %"
      ],
      [
        "percent_final",
        "最终 %"
      ],
      [
        "charges",
        "电荷态"
      ],
      [
        "judgement",
        "判别"
      ],
      [
        "verdict",
        "审阅结论"
      ],
      [
        "include",
        "计入总量"
      ],
      [
        "target",
        "样品比对"
      ],
      [
        "comment",
        "备注"
      ]
    ],
    "placeholders": {
      "标题": "报告标题（标题本身不能用）",
      "运行": "运行名称",
      "文件": "数据文件名",
      "方法": "处理方法名称",
      "软件版本": "lcmsdeconv 版本",
      "审阅人": "审阅人（分析人员）",
      "报告日期": "生成报告的日期，如 2026-12-17",
      "报告时间": "生成报告的日期和时间",
      "审阅更新时间": "审阅最后更新的时间",
      "物种数": "物种总数",
      "已审数": "已审阅的物种数",
      "未审数": "未审阅的物种数",
      "确认数": "审阅确认的物种数",
      "否决数": "审阅否决的物种数",
      "存疑数": "审阅存疑的物种数",
      "计入数": "计入总量的物种数",
      "计量基准": "主要计量基准",
      "MS纯度": "MS 纯度（主成分 %），没有时为空",
      "UV纯度": "UV 纯度（主峰面积 %），没有时为空",
      "含量": "含量测定结果及单位，没有时为空",
      "分析窗口": "分析时间窗（min），没有时为空",
      "谱图解释率": "已报告物种解释的离子流比例（%），没有时为空"
    },
    "numbering": [
      "chinese",
      "arabic",
      "none"
    ],
    "default": {
      "schema": "lcmsdeconv.report-template/1",
      "name": "默认模板",
      "title": "",
      "header_text": "",
      "footer_text": "{运行} · lcmsdeconv 报告",
      "title_fields": [
        "run",
        "file",
        "fingerprint",
        "method",
        "software",
        "basis",
        "reviewer",
        "status",
        "review_updated",
        "generated"
      ],
      "info": [],
      "intro": "",
      "sections": [
        {
          "id": "sample",
          "include": true,
          "heading": ""
        },
        {
          "id": "summary",
          "include": true,
          "heading": ""
        },
        {
          "id": "chromatograms",
          "include": true,
          "heading": ""
        },
        {
          "id": "species",
          "include": true,
          "heading": ""
        },
        {
          "id": "review",
          "include": true,
          "heading": ""
        },
        {
          "id": "judgements",
          "include": true,
          "heading": ""
        },
        {
          "id": "species_pages",
          "include": true,
          "heading": ""
        },
        {
          "id": "notes",
          "include": true,
          "heading": ""
        },
        {
          "id": "method",
          "include": true,
          "heading": ""
        }
      ],
      "numbering": "chinese",
      "species_columns": [
        "id",
        "name",
        "mass",
        "rt",
        "area",
        "percent_software",
        "percent_final",
        "charges",
        "judgement",
        "verdict",
        "include",
        "target",
        "comment"
      ],
      "closing": "",
      "signatures": []
    }
  };
  /* SPEC-END */

  var MAX_TEXT = 4000, MAX_INFO = 20, MAX_SIGNATURES = 6;
  var NUMERALS = '一二三四五六七八九十';

  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function defaultTemplate() { return clone(SPEC['default']); }
  function repr(x) {
    // Python's repr of a str, int or None as the warnings write it
    if (x === null || x === undefined) return 'None';
    if (typeof x === 'string') {
      var q = x.indexOf("'") >= 0 && x.indexOf('"') < 0 ? '"' : "'";
      return q + x.replace(/\\/g, '\\\\').split(q).join('\\' + q) + q;
    }
    if (typeof x === 'boolean') return x ? 'True' : 'False';
    if (typeof x === 'number') return String(x);
    return JSON.stringify(x);
  }
  function isObj(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }

  function text(v, key, warn) {
    if (v === null || v === undefined) return '';
    if (typeof v !== 'string') { warn.push('模板的 ' + key + ' 不是文字，已忽略。'); return ''; }
    if (v.length > MAX_TEXT) {
      warn.push('模板的 ' + key + ' 超过 ' + MAX_TEXT + ' 字，只用开头 ' + MAX_TEXT + ' 字。');
      return v.slice(0, MAX_TEXT);
    }
    return v;
  }
  function ids(v, known, key, warn) {
    if (!Array.isArray(v)) { warn.push('模板的 ' + key + ' 不是列表，按默认。'); return null; }
    var out = [];
    v.forEach(function (x) {
      if (known.indexOf(x) >= 0) { if (out.indexOf(x) < 0) out.push(x); }
      else warn.push('模板的 ' + key + ' 中有未知的项 ' + repr(x) + '，已忽略。');
    });
    return out;
  }
  function strip(s) { return String(s).replace(/^\s+|\s+$/g, ''); }

  function normalize(obj) {
    var tpl = defaultTemplate(), warn = [];
    if (obj === null || obj === undefined || (isObj(obj) && !Object.keys(obj).length)) return {tpl: tpl, warnings: warn};
    if (!isObj(obj)) throw new Error('报告模板必须是一个 JSON 对象');
    if (obj.schema !== undefined && obj.schema !== null && obj.schema !== SPEC.schema) {
      throw new Error('不是本程序的报告模板（schema 为 ' + repr(obj.schema) + '，应为 ' + SPEC.schema + '）');
    }
    Object.keys(obj).forEach(function (k) { if (!(k in tpl)) warn.push('模板中有未知的项 ' + repr(k) + '，已忽略。'); });
    ['name', 'title', 'header_text', 'footer_text', 'intro', 'closing'].forEach(function (k) {
      if (k in obj) tpl[k] = text(obj[k], k, warn);
    });
    if ('title_fields' in obj) {
      var f = ids(obj.title_fields, SPEC.title_fields.map(function (x) { return x[0]; }), 'title_fields', warn);
      if (f) tpl.title_fields = f;
    }
    if ('info' in obj) {
      var rows = obj.info;
      if (!Array.isArray(rows)) { warn.push('模板的 info 不是列表，已忽略。'); rows = []; }
      var out = [];
      rows.forEach(function (r) {
        if (!isObj(r)) { warn.push('模板的 info 中有一项不是 {label, value}，已忽略。'); return; }
        var label = strip(text(r.label, 'info.label', warn)), value = text(r.value, 'info.value', warn);
        if (label || strip(value)) out.push({label: label, value: value});
      });
      if (out.length > MAX_INFO) warn.push('模板的 info 超过 ' + MAX_INFO + ' 行，只用前 ' + MAX_INFO + ' 行。');
      tpl.info = out.slice(0, MAX_INFO);
    }
    if ('sections' in obj) {
      if (!Array.isArray(obj.sections)) warn.push('模板的 sections 不是列表，按默认。');
      else {
        var all = SPEC.sections.map(function (x) { return x[0]; }), secs = [], seen = {};
        obj.sections.forEach(function (s) {
          var sid = isObj(s) ? s.id : s;
          if (all.indexOf(sid) < 0) { warn.push('模板的 sections 中有未知的章节 ' + repr(sid) + '，已忽略。'); return; }
          if (seen[sid]) return;
          seen[sid] = true;
          var inc = isObj(s) && 'include' in s ? s.include : true;
          var head = isObj(s) ? text(s.heading, 'sections.heading', warn) : '';
          secs.push({id: sid, include: inc !== false, heading: strip(head)});
        });
        all.forEach(function (sid, i) {
          if (seen[sid]) return;
          var at = secs.length;
          for (var j = 0; j < secs.length; j++) if (all.indexOf(secs[j].id) > i) { at = j; break; }
          secs.splice(at, 0, {id: sid, include: true, heading: ''});
        });
        tpl.sections = secs;
      }
    }
    if ('numbering' in obj) {
      if (SPEC.numbering.indexOf(obj.numbering) >= 0) tpl.numbering = obj.numbering;
      else warn.push('模板的 numbering ' + repr(obj.numbering) + ' 未知，按 chinese。');
    }
    if ('species_columns' in obj) {
      var c = ids(obj.species_columns, SPEC.species_columns.map(function (x) { return x[0]; }), 'species_columns', warn);
      if (c) {
        if (c.length) tpl.species_columns = c;
        else warn.push('模板的物种表没有任何列，按默认列。');
      }
    }
    if ('signatures' in obj) {
      var sig = obj.signatures;
      if (!Array.isArray(sig)) { warn.push('模板的 signatures 不是列表，已忽略。'); sig = []; }
      var roles = sig.map(function (x) { return strip(text(x, 'signatures', warn)); }).filter(Boolean);
      if (roles.length > MAX_SIGNATURES) warn.push('签名栏超过 ' + MAX_SIGNATURES + ' 项，只用前 ' + MAX_SIGNATURES + ' 项。');
      tpl.signatures = roles.slice(0, MAX_SIGNATURES);
    }
    return {tpl: tpl, warnings: warn};
  }

  function fill(t, values, unknown) {
    if (!t) return '';
    var A = '\u0000', B = '\u0001';
    return String(t).split('{{').join(A).split('}}').join(B).replace(/\{([^{}]*)\}/g, function (m, name) {
      var n = strip(name);
      if (Object.prototype.hasOwnProperty.call(values || {}, n)) {
        var v = values[n];
        return v === null || v === undefined ? '' : String(v);
      }
      if (unknown && unknown.indexOf(n) < 0) unknown.push(n);
      return m;
    }).split(A).join('{').split(B).join('}');
  }

  function paragraphs(t) {
    var out = [], cur = [];
    String(t || '').replace(/\r\n/g, '\n').split('\n').forEach(function (line) {
      if (strip(line)) cur.push(line.replace(/\s+$/, ''));
      else if (cur.length) { out.push(cur.join('\n')); cur = []; }
    });
    if (cur.length) out.push(cur.join('\n'));
    return out;
  }

  function sectionNumber(i, numbering) {
    if (numbering === 'none') return '';
    if (numbering === 'arabic') return (i + 1) + '. ';
    var n = i + 1;
    var word = n <= 10 ? NUMERALS[n - 1] : n < 20 ? '十' + NUMERALS[n - 11] : String(n);
    return word + '、';
  }

  function label(list, id) {
    for (var i = 0; i < list.length; i++) if (list[i][0] === id) return list[i][1];
    return id;
  }

  function outline(tpl, values) {
    var unknown = [], v = Object.assign({}, values || {});
    var title = fill(tpl.title || '', v, unknown) || 'LC-MS 去卷积结果与审阅报告';
    v['标题'] = title;
    var f = function (t) { return fill(t, v, unknown); };
    var shown = tpl.sections.filter(function (s) { return s.include; });
    return {
      title: title,
      header: f(tpl.header_text),
      footer: f(tpl.footer_text),
      fields: SPEC.title_fields.filter(function (x) { return tpl.title_fields.indexOf(x[0]) >= 0; }).map(function (x) { return x[1]; }),
      info: tpl.info.map(function (r) { return [f(r.label), f(r.value)]; }),
      intro: paragraphs(f(tpl.intro)),
      sections: shown.map(function (s, i) {
        return {id: s.id, heading: sectionNumber(i, tpl.numbering) + (s.heading ? f(s.heading) : label(SPEC.sections, s.id))};
      }),
      columns: tpl.species_columns.map(function (c) { return label(SPEC.species_columns, c); }),
      closing: paragraphs(f(tpl.closing)),
      signatures: tpl.signatures.map(f),
      unknown: unknown
    };
  }

  function num(x, nd) {
    var n = Number(x);
    return isFinite(n) ? n.toLocaleString('en-US', {minimumFractionDigits: nd, maximumFractionDigits: nd}) : '—';
  }
  function values(bundle, summary) {
    var b = bundle || {}, s = summary || {}, run = b.run || {}, counts = s.counts_zh || {};
    var rj = {};
    try { rj = JSON.parse(((b.files || {})['results.json']) || '{}'); } catch (err) { rj = {}; }
    var pur = rj.purity || {}, ms = (pur.ms || {}).main_percent;
    var uv = (pur.rows || []).filter(function (r) { return r.is_main; });
    var po = rj.potency || {}, gen = String(s.generated_at || '');
    var cov = b.spectrum_coverage || rj.spectrum_coverage || null;
    var nS = s.n_species, nR = s.n_reviewed;
    return {
      '运行': run.name || '', '文件': run.file || '', '方法': (b.method || {}).name || '',
      '软件版本': (b.software || {}).lcmsdeconv || '', '审阅人': s.reviewer || '',
      '报告日期': gen.slice(0, 10), '报告时间': gen.slice(0, 19).replace('T', ' '),
      '审阅更新时间': String(s.review_updated_at || '').slice(0, 19).replace('T', ' '),
      '物种数': nS === undefined ? '' : nS, '已审数': nR === undefined ? '' : nR,
      '未审数': nS === undefined || nR === undefined ? '' : nS - nR,
      '确认数': counts['确认'] || 0, '否决数': counts['否决'] || 0, '存疑数': counts['存疑'] || 0,
      '计入数': s.n_included === undefined ? '' : s.n_included, '计量基准': s.basis_zh || '',
      'MS纯度': ms === null || ms === undefined ? '' : num(ms, 3) + ' %',
      'UV纯度': uv.length ? num(uv[0].area_pct, 3) + ' %' : '',
      '含量': po.amount === null || po.amount === undefined ? '' : (num(po.amount, 4) + ' ' + (po.unit || '')).trim(),
      '分析窗口': run.rt_window ? run.rt_window.map(function (x) { return x === null ? '' : x; }).join('–') + ' min' : '',
      '谱图解释率': cov && cov.explained_pct !== null && cov.explained_pct !== undefined ? num(cov.explained_pct, 1) + ' %' : ''
    };
  }

  var api = {SPEC: SPEC, defaultTemplate: defaultTemplate, normalize: normalize, fill: fill,
             paragraphs: paragraphs, sectionNumber: sectionNumber, outline: outline, values: values};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.LCMSReportTemplate = api;
})(typeof self !== 'undefined' ? self : this);

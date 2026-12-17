"""The spreadsheet export (openpyxl): one workbook with the sheets

- 物种结果: the final results (software values, review, recomputed percent);
- 软件原始结果: the species table as the software wrote it, with its judgement notes;
- 电荷态: one row per species and charge state;
- 峰表 …: one sheet per peak table (UV, TIC);
- 样品信息与理论值: the sample information, its theoretical values, related products, matches and
  the theoretical isotope pattern;
- 标注: the review's verdicts and comments and the notes on plots;
- 未解释信号: each region's spectrum coverage and its strongest unexplained signals
  (:mod:`lcmsdeconv.features.coverage`), where the run measured them;
- 设置与版本: the run, the method, the versions and the processing settings.

Each sheet has a frozen header row, an autofilter, number formats and column widths.
"""

from __future__ import annotations

import io
import math

from .final import (
    COLUMN_ZH,
    PERCENT_RULE_EN,
    PERCENT_RULE_ZH,
    SPEC_ZH,
    VERDICT_ZH,
    adducts_text,
    basis_table,
    cell_text,
    csv_columns,
    spec_value_text,
    species_of,
    spectrum_source_zh,
    xml_text,
)

#: number formats by column key
NUMBER_FORMATS = {
    "mass": "#,##0.0000", "mass_mono": "#,##0.0000", "mass_average": "#,##0.00",
    "delta_vs_main": "+#,##0.000;-#,##0.000;0.000", "rt": "0.000", "rt_apex": "0.000",
    "rt_start": "0.000", "rt_end": "0.000", "start": "0.000", "end": "0.000",
    "pct_a": "0.0", "pct_b": "0.00", "pct_c": "0", "mz_s": "0.0000", "mass_s": "#,##0.00",
    "delta_s": "+#,##0.00;-#,##0.00;0.00",
    "area": "#,##0.0", "area_all_forms": "#,##0.0", "area_merged": "#,##0.0",
    "area_basis": "#,##0.0", "height": "#,##0.0",
    "percent": "0.0000", "percent_base": "0.0000", "percent_merged": "0.0000",
    "percent_software": "0.0000", "percent_final": "0.0000", "area_pct": "0.000",
    "reading_pct": "0.000", "mass_spread_ppm": "0.0", "unconfirmed_charge_share": "0.0000",
    "width_half": "0.0000", "tailing": "0.00", "symmetry": "0.00",
    "target_delta_da": "+0.0000;-0.0000;0.0000", "target_delta_ppm": "+0.0;-0.0;0.0",
    "mz": "0.0000", "mz_lo": "0.0000", "mz_hi": "0.0000", "delta": "+0.0000;-0.0000;0.0000",
    "mono_mass": "#,##0.0000", "average_mass": "#,##0.00", "abundance": "0.0000",
    "delta_da": "+0.0000;-0.0000;0.0000", "delta_ppm": "+0.0;-0.0;0.0",
}

_HEADER_FILL = "E9ECEF"
_INVALID = set('[]:*?/\\')


def sheet_title(name: str, taken: set) -> str:
    """A sheet name Excel takes (at most 31 characters, none of []:*?/\\), unique in ``taken``."""
    base = "".join("_" if c in _INVALID else c for c in xml_text(name)).strip("'") or "表"
    base = base[:31]
    title, k = base, 2
    while title.lower() in taken:
        tail = f" ({k})"
        title = base[: 31 - len(tail)] + tail
        k += 1
    taken.add(title.lower())
    return title


def _value(key: str, v):
    """A cell value: numbers stay numbers (non-finite ones empty), the rest as text (without
    the characters a worksheet cannot hold)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (int, float)):
        return v if (not isinstance(v, float) or math.isfinite(v)) else None
    if isinstance(v, str):
        return xml_text(v)
    return xml_text(cell_text(key, v))


#: the most characters an Excel cell holds
CELL_MAX = 32767


def _append(ws, values: list) -> None:
    """Append a row of values; text is kept as text: openpyxl would store a text starting
    with '=' (an analyst's comment such as "=存疑") as a formula. Text longer than a cell holds
    is cut (the full text stays in the JSON and the reports)."""
    ws.append([xml_text(v)[:CELL_MAX] if isinstance(v, str) else v for v in values])
    for c in ws[ws.max_row]:
        if isinstance(c.value, str) and c.data_type == "f":
            c.data_type = "s"
            c.quotePrefix = True


def _sheet(wb, taken: set, name: str, headers: list[str], keys: list[str], rows: list[list],
           widths: dict | None = None, notes: list[str] | None = None, strike_rows=None):
    """A sheet with a header row (frozen, filtered), rows of values and number formats by key;
    ``notes`` go below the table."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(sheet_title(name, taken))
    bold = Font(bold=True)
    fill = PatternFill("solid", fgColor=_HEADER_FILL)
    _append(ws, headers)
    for c in ws[1]:
        c.font, c.fill = bold, fill
        c.alignment = Alignment(wrap_text=True, vertical="top")
    strike = Font(strike=True, color="868E96")
    for i, r in enumerate(rows):
        _append(ws, [_value(k, v) for k, v in zip(keys, r)])
        if strike_rows and strike_rows[i]:
            for c in ws[ws.max_row]:
                c.font = strike
    for j, k in enumerate(keys, start=1):
        fmt = NUMBER_FORMATS.get(k)
        letter = get_column_letter(j)
        if fmt:
            for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=j, max_col=j):
                for c in row:
                    if isinstance(c.value, (int, float)):
                        c.number_format = fmt
        longest = max([len(str(headers[j - 1]))]
                      + [len(str(r[j - 1])) if j - 1 < len(r) and r[j - 1] is not None else 0
                         for r in rows[:500]])
        width = (widths or {}).get(k) or min(max(8, longest * 1.15 + 2), 60)
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    if notes:
        ws.append([])
        for n in notes:
            _append(ws, [n])
            ws.cell(ws.max_row, 1).font = Font(italic=True, color="495057")
    return ws


#: the kinds of an unexplained signal (:func:`lcmsdeconv.features.coverage.signal_kind`)
SIGNAL_KIND_ZH = {"unreported": "无对应物种", "unread": "未读出电荷",
                  "on_fit": "在已拟合包络上", "reported": "已报告物种"}
#: how a signal's charge was read
SIGNAL_FROM_ZH = {"isotopes": "同位素间距", "series": "电荷态系列"}


def _coverage_sheet(wb, taken: set, cov: dict) -> None:
    """未解释信号: one row per unexplained signal of each region, with the region's coverage."""
    rows = []
    for reg in cov.get("regions") or ():
        for sig in reg.get("signals") or ():
            near = sig.get("nearest") or {}
            rows.append([
                reg.get("region"), reg.get("start"), reg.get("end"),
                "+" if (reg.get("polarity") or 0) >= 0 else "−",
                reg.get("explained_pct"), reg.get("rt"), sig.get("mz"), sig.get("pct"),
                sig.get("z"), cell_text("", sig.get("charges")) if sig.get("charges") else "",
                sig.get("mass"), SIGNAL_FROM_ZH.get(sig.get("mass_from"), ""),
                None if sig.get("fitted_share") is None else 100.0 * sig["fitted_share"],
                near.get("id"), near.get("delta"),
                SIGNAL_KIND_ZH.get(sig.get("kind"), sig.get("kind") or "")])
    notes = [f"已报告物种解释了 {cov.get('explained_pct', 0):.1f} % 的离子流"
             f"（{cov.get('n_regions') or 0} 个区域，按信号加权）；其中拟合后剔除的读数占 "
             f"{cov.get('dropped_pct', 0):.1f} %。占比为该信号占区域总离子流的百分比。"]
    if not rows:
        notes.append("没有超过阈值的未解释信号。")
    _sheet(wb, taken, "未解释信号",
           ["区域", "起点 (min)", "终点 (min)", "极性", "区域解释率 (%)", "RT (min)", "m/z",
            "占比 (%)", "电荷 z", "电荷态", "质量 (Da)", "读法", "该处已解释 (%)",
            "最接近的已报告物种", "质量差 (Da)", "类别"],
           ["region", "start", "end", "polarity", "pct_a", "rt", "mz_s", "pct_b", "z",
            "charges", "mass_s", "from", "pct_c", "species_id", "delta_s", "kind"],
           rows, widths={"charges": 18, "kind": 14}, notes=notes)


def write_xlsx(bundle: dict, review: dict | None, final: dict, options: dict | None = None) -> bytes:
    """The workbook of ``final`` (:func:`lcmsdeconv.report.final.final_results`) as bytes."""
    from openpyxl import Workbook

    review = review or {}
    wb = Workbook()
    wb.remove(wb.active)
    taken: set = set()

    # 物种结果
    cols = csv_columns(final)
    keys = [k for k, _ in cols]
    rows = []
    for r in final["rows"]:
        line = []
        for k in keys:
            v = r.get(k)
            if k == "adducts":
                v = adducts_text(v)
            elif isinstance(v, (list, dict, tuple)):
                v = cell_text(k, v)
            line.append(v)
        rows.append(line)
    _sheet(wb, taken, "物种结果", [h for _, h in cols], keys, rows,
           widths={"name": 28, "comment": 30, "judgements_zh": 60, "judgements_en": 60,
                   "annotation": 30},
           notes=[f"主要计量基准：{final['basis']['basis_zh']}。", PERCENT_RULE_ZH,
                  PERCENT_RULE_EN],
           strike_rows=[r.get("verdict") == "rejected" for r in final["rows"]])

    # 软件原始结果
    bcols = final["columns"]
    keys = ["species_id"] + [c["key"] for c in bcols if c["key"] != "species_id"] + [
        "form_row", "judgements_zh", "judgements_en"]
    heads = [COLUMN_ZH["species_id"]] + [c["zh"] for c in bcols if c["key"] != "species_id"] + [
        COLUMN_ZH["form_row"], "判别意见", "判别意见（英文原文）"]
    rows = []
    for src in basis_table(bundle, final["basis"])[1]:
        sp = species_of(bundle, src.get("species_id")) if not src.get("form_row") else {}
        js = sp.get("judgements") or []
        line = []
        for k in keys:
            if k == "judgements_zh":
                v = "；".join(j.get("text_zh") or "" for j in js)
            elif k == "judgements_en":
                v = "; ".join(j.get("text_en") or "" for j in js)
            else:
                v = src.get(k)
                if k == "adducts":
                    v = adducts_text(v)
                elif isinstance(v, (list, dict, tuple)):
                    v = cell_text(k, v)
            line.append(v)
        rows.append(line)
    _sheet(wb, taken, "软件原始结果", heads, keys, rows,
           widths={"name": 28, "judgements_zh": 60, "judgements_en": 60, "annotation": 30},
           notes=["软件输出的原始数值，未按审阅结果改动。The software's values as written."])

    # 电荷态
    rows = []
    for r in final["rows"]:
        if r["row_kind"] != "species":
            continue
        sid = r["species_id"]
        sp = species_of(bundle, sid)
        view = sp.get("view") or {}
        check = sp.get("charge_check") if isinstance(sp.get("charge_check"), dict) else {}
        cstates = (check or {}).get("states") or {}
        ref = (check or {}).get("reference_charge")
        zv = {str(k): v for k, v in (r.get("charge_verdicts") or {}).items()}
        for st in view.get("states") or ():
            z = st.get("z")
            c = cstates.get(str(z)) or {}
            eic = (st.get("eic") or {}).get("y") or []
            rows.append([sid, r.get("name"), r.get("mass"), z, st.get("mz"), st.get("mz_lo"),
                         st.get("mz_hi"),
                         {"listed": "已列出", "unconfirmed": "未确认", "fitted": "仅拟合"}.get(
                             st.get("status"), st.get("status")),
                         ("是" if ref is not None and str(ref) == str(z) else ""),
                         c.get("status"), c.get("reason"),
                         max(eic) if eic else None,
                         VERDICT_ZH.get(zv.get(str(z))) if zv.get(str(z)) else ""])
    _sheet(wb, taken, "电荷态",
           ["物种编号", "物种", "质量 (Da)", "电荷 z", "m/z", "EIC 下限 (m/z)", "EIC 上限 (m/z)",
            "软件状态", "参照电荷态", "同位素峰检验（原文）", "原因（原文）", "EIC 最大强度", "审阅结论"],
           ["species_id", "name", "mass", "z", "mz", "mz_lo", "mz_hi", "status", "ref",
            "check", "reason", "height", "verdict"], rows,
           widths={"name": 24, "reason": 50})

    # 峰表
    for t in bundle.get("peak_tables") or ():
        tcols = t.get("columns") or []
        pairs = [(c.get("key"), c.get("zh") or c.get("en") or c.get("key")) if isinstance(c, dict)
                 else (c[0], c[1]) for c in tcols]
        trows = t.get("rows") or []
        if not pairs and trows:
            pairs = [(k, k) for k in trows[0]]
        _sheet(wb, taken, f"峰表 {t.get('name') or ''}", [h for _, h in pairs],
               [k for k, _ in pairs], [[r.get(k) for k, _ in pairs] for r in trows])
    if not bundle.get("peak_tables"):
        _sheet(wb, taken, "峰表", ["说明"], ["text"], [["本次结果中没有峰表。"]])

    # 样品信息与理论值
    _sample_sheet(wb, taken, final)

    # 标注
    rows = []
    for r in final["rows"]:
        if r["row_kind"] != "species":
            continue
        if not (r["verdict"] or r["comment"] or r["charge_verdicts"]
                or r["include_source"] == "review" or r.get("mark_notes_zh")):
            continue
        rows.append(["审阅结论", r["species_id"], r.get("name"), "", "", r["verdict_zh"],
                     r["charge_verdicts_zh"], r["include_in_total_zh"],
                     "；".join(t for t in (r["comment"], r.get("mark_notes_zh")) if t),
                     r.get("decided_at") or ""])
    for n in review.get("notes") or ():
        x = n.get("x")
        pos = (f"{x[0]}–{x[1]}" if isinstance(x, (list, tuple)) and len(x) == 2
               else "" if x is None else str(x))
        if n.get("plot") == "spectrum":
            pos += spectrum_source_zh(n)   # the spectrum a free-viewer note was made on
        sp = species_of(bundle, n.get("species_id")) if n.get("species_id") is not None else {}
        rows.append(["标注" if n.get("scope") == "species" else "自由浏览标注", n.get("species_id"),
                     sp.get("name") or "", n.get("plot") or "", pos, "", "", "",
                     n.get("text") or "", n.get("created_at") or ""])
    for u in final["summary"].get("unmatched") or ():
        mass = f"{u['mass']:,.2f} Da" if u.get("mass") is not None else ""
        rows.append(["未对应到物种", f"原 #{u.get('former_id')}", (u.get("name") or mass).strip(),
                     "", "" if u.get("rt_apex") is None else f"RT {u['rt_apex']:.2f}",
                     u.get("verdict_zh") or "", "", "",
                     "；".join(x for x in (u.get("comment") or "",
                                          f"标注 {u['n_notes']} 条" if u.get("n_notes") else "",
                                          u.get("reason_zh") or "") if x), ""])
    # notes on the run's judgements, and the analyst's own calculations (手工计算)
    for code, note in sorted((final["summary"].get("run_notes") or {}).items()):
        rows.append(["运行判别意见备注", "", code, "", "", "", "", "", note, ""])
    for m in final["summary"].get("manual") or ():
        rows.append(["手工计算：" + m["kind_zh"], "", "", "spectrum", m["spectrum_zh"],
                     m["status_zh"], "", "",
                     "；".join(t for t in (m["content_zh"], m["note"] and "备注：" + m["note"])
                              if t), m["created_at"]])
    sheet_notes = [f"审阅人：{final['summary']['reviewer'] or '—'}；审阅更新时间："
                   f"{final['summary']['review_updated_at'] or '—'}"]
    if final["summary"].get("unmatched_zh"):
        sheet_notes.append(final["summary"]["unmatched_zh"])
    _sheet(wb, taken, "标注",
           ["类型", "物种编号", "物种", "图", "位置", "审阅结论", "电荷态结论", "计入总量",
            "内容 / 备注", "时间"],
           ["kind", "species_id", "name", "plot", "pos", "verdict", "zv", "inc", "text", "at"],
           rows, widths={"name": 24, "text": 50, "zv": 24, "at": 22}, notes=sheet_notes)

    # 未解释信号
    cov = bundle.get("spectrum_coverage")
    if isinstance(cov, dict) and cov.get("regions") is not None:
        _coverage_sheet(wb, taken, cov)

    # 设置与版本
    run = bundle.get("run") or {}
    software = bundle.get("software") or {}
    rows = [["运行", "名称", run.get("name")], ["运行", "文件", run.get("file")],
            ["运行", "扫描数", run.get("n_scans")],
            ["运行", "保留时间范围 (min)", cell_text("", run.get("rt_range"))],
            ["运行", "m/z 范围", cell_text("", run.get("mz_range"))],
            ["运行", "极性", cell_text("", run.get("polarities"))],
            ["方法", "名称", (bundle.get("method") or {}).get("name")],
            ["版本", "lcmsdeconv", software.get("lcmsdeconv")],
            ["版本", "方法文件写入版本", software.get("method_written_by")]]
    for k, v in ((options or {}).get("versions") or {}).items():
        rows.append(["版本", str(k), cell_text("", v)])
    rows.append(["结果", "主要计量基准", final["basis"]["basis_zh"]])
    rows.append(["结果", "生成时间", final["summary"]["generated_at"]])
    for k, v in (bundle.get("timings") or {}).items():
        rows.append(["耗时 (s)", str(k), v])
    for k, v in (software.get("settings") or {}).items():
        rows.append(["处理设置", str(k), cell_text(k, v) if not isinstance(v, (int, float))
                     or isinstance(v, bool) else v])
    zh = bundle.get("warnings_zh") or []
    for i, w in enumerate(bundle.get("warnings") or ()):
        rows.append(["软件警告", zh[i] if i < len(zh) else "", str(w)])
    for j in bundle.get("run_judgements") or ():
        rows.append(["运行判别意见", j.get("text_zh") or "", j.get("text_en") or ""])
    _sheet(wb, taken, "设置与版本", ["类别", "项目", "值"], ["cat", "item", "value"], rows,
           widths={"cat": 14, "item": 40, "value": 80})

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sample_sheet(wb, taken: set, final: dict) -> None:
    from openpyxl.styles import Font

    spec, target, match = final.get("sample"), final.get("target"), final.get("match")
    rows: list[list] = []
    if not spec and not target:
        rows.append(["样品信息", "未填写", ""])
    for k, v in (spec or {}).items():  # the raw key and value, then a Chinese reading
        rows.append(["样品信息", k, cell_text(k, v),
                     f"{SPEC_ZH[k]}：{spec_value_text(k, v)}" if k in SPEC_ZH
                     else spec_value_text(k, v)])
    if target:
        rows.append(["理论值", "计算是否成功", "是" if target.get("ok") else "否"])
        for e in target.get("errors_zh") or ():
            rows.append(["理论值", "错误", e])
        for k, label in (("formula", "分子式"), ("mono_mass", "单同位素质量 (Da)"),
                         ("average_mass", "平均质量 (Da)"),
                         ("most_abundant_mass", "最高丰度质量 (Da)"),
                         ("description_zh", "说明")):
            if target.get(k) is not None:
                rows.append(["理论值（计算值，仅供比对）", label, target.get(k)])
        ref = (target.get("details") or {}).get("reference")
        if isinstance(ref, dict) and ref.get("mass") is not None:
            kind = {"mono": "单同位素", "average": "平均"}.get(ref.get("kind"), "")
            d = ref.get("delta_da")
            rows.append(["理论值（计算值，仅供比对）", "文献质量 (Da)",
                         f"{ref['mass']}（{kind}）；计算值减文献值 "
                         + (f"{d:+.2f}" if isinstance(d, (int, float)) else "—") + " Da"])
        for r in target.get("related") or ():
            delta = (f"Δ {r.get('delta')}" if r.get("delta") is not None else
                     f"Δ（平均）{r.get('delta_average')}")
            rows.append(["相关产物（计算值，仅供比对）", r.get("label_zh") or "",
                         f"{delta}  单同位素 {r.get('mono_mass')}  平均 "
                         f"{r.get('average_mass')}",
                         "；".join(x for x in (r.get("basis_zh"), r.get("isobaric_zh")) if x)])
    for m in (match or {}).get("matches") or ():
        d, ppm = m.get("delta_da"), m.get("delta_ppm")
        rows.append(["比对", f"#{m.get('species_id')} {m.get('species_name') or ''}",
                     f"{m.get('label_zh') or ''}；"
                     f"{ {'mono': '单同位素', 'average': '平均'}.get(m.get('basis'), '') }；"
                     + (f"Δ {d:+.4f} Da" if d is not None else "")
                     + (f"（{ppm:+.1f} ppm）" if ppm is not None else "")])
    for n in (match or {}).get("notes_zh") or ():
        rows.append(["比对", "说明", n])
    ws = _sheet(wb, taken, "样品信息与理论值", ["类别", "项目", "值", "说明"],
                ["cat", "item", "value", "note"], rows,
                widths={"cat": 26, "item": 30, "value": 70, "note": 60})
    pat = (target or {}).get("pattern") or {}
    masses, ab = pat.get("mass") or [], pat.get("abundance") or []
    if masses:
        ws.append([])
        _append(ws, ["理论同位素分布", "质量 (Da)", "相对丰度"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for m, a in zip(masses, ab):
            _append(ws, ["", m, a])
            ws.cell(ws.max_row, 2).number_format = "#,##0.0000"
            ws.cell(ws.max_row, 3).number_format = "0.0000"

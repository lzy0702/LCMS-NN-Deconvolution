"""Final results: the software's species values together with an analyst's review, and the files
they are exported to.

:func:`final_results` joins a processed run (the browser bundle, ``lcmsdeconv.web.bundle/1``) and
a review (``lcmsdeconv.web.review/1``): every species row keeps the software's values unchanged
and gains the verdict, the comment, whether the species counts toward the total, and
``percent_final``, the species' share recomputed over the species counted (labelled
「按审阅结果重算」 wherever shown). :func:`export` writes the review file, the final results
(JSON, CSV), the spreadsheet, the Word and PDF reports, and single figures (PNG, SVG).

Species ids are given by processing, in the order the species were found: processing the run
again with other settings can give the same species another id, and the id to another species.
A review entry made on a species (a decision, a note on its plots) therefore records which
species it was made on (its ``species`` record: polarity, masses, retention time;
:func:`species_anchor`), and an entry is applied to the result's species of its id only where
that species agrees with the record (:func:`checked_review`); the others are listed as not
matched (``summary.unmatched``) and never applied to another species. The page matches the
entries to each new result by the same rule before anything is exported.

The rule of the recomputed percent (:data:`PERCENT_RULE_ZH`): the species' area on the run's
primary basis (the base form's area, or with the adduct forms merged the all-forms area the
merged percent is computed from) divided by the sum of those areas over the species counted,
times 100. A rejected species is not counted unless the review says so; every other species
(confirmed, uncertain, not reviewed) is counted unless the review says not; the review's
explicit 「计入总量」 always wins. The software's own percents stay beside it, unchanged.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import unicodedata
from datetime import datetime, timezone

from ..chem import glycan_library, peptide_library

SCHEMA = "lcmsdeconv.web.final/1"
REVIEW_SCHEMA = "lcmsdeconv.web.review/1"

#: the verdicts as the documents name them (None: not reviewed)
VERDICT_ZH = {"confirmed": "确认", "rejected": "否决", "uncertain": "存疑", None: "未审"}
#: the order verdict counts are listed in
VERDICT_ORDER = ("confirmed", "rejected", "uncertain", None)
VERDICT_KEYS = {"confirmed": "confirmed", "rejected": "rejected", "uncertain": "uncertain",
                None: "unreviewed"}

#: what the percent_final column is called wherever shown
PERCENT_FINAL_LABEL = "最终 %（按审阅结果重算）"

PERCENT_RULE_ZH = (
    "「最终 %（按审阅结果重算）」= 该物种在主要计量基准上的面积 ÷ 计入总量的各物种面积之和 × 100。"
    "默认：否决的物种不计入，其余物种（确认、存疑、未审）计入；审阅中明确设定的「计入总量」优先。"
    "软件给出的原始 % 不变，列在旁边。不计入的物种没有最终 %。")
PERCENT_RULE_EN = (
    "percent_final = the species' area on the primary basis / the sum of those areas over the "
    "species counted x 100. By default a rejected species is not counted and every other "
    "species (confirmed, uncertain, not reviewed) is; an explicit include_in_total in the review "
    "wins. The software's percents are unchanged and listed beside it.")

BASIS_ZH = {"base form": "基本形式", "all forms": "全部形式（加合物形式已合并）"}

#: Chinese column labels for the species table's keys (the bundle's own ``zh`` labels win)
COLUMN_ZH = {
    "species_id": "物种编号", "id": "编号", "name": "物种", "mass": "质量 (Da)",
    "mass_type": "质量类型", "mass_mono": "单同位素质量 (Da)", "mass_average": "平均质量 (Da)",
    "mass_mono_reason": "无单同位素质量的原因", "delta_vs_main": "Δ主峰 (Da)",
    "delta_type": "Δ 类型", "rt": "保留时间 (min)", "area": "面积（基本形式）",
    "area_all_forms": "面积（全部形式）", "area_merged": "面积（合并）",
    "percent": "含量 %（主）", "percent_base": "含量 %（基本形式）",
    "percent_merged": "含量 %（全部形式）", "charges": "电荷态",
    "charges_unconfirmed": "未确认电荷态", "unconfirmed_charge_share": "未确认电荷占量",
    "charge_check": "同位素峰检验", "mass_spread_ppm": "质量偏差 (ppm)", "adducts": "加合物",
    "isobaric_with_text": "同质量（加合物形式）", "annotation": "注释（原文）", "flags": "标记（原文）",
    "n_adduct_forms": "加合物形式数", "n_forms_kept_out": "未计入合并量的形式数",
    "form_row": "加合物形式子行",
    # added by the final results
    "verdict_zh": "审阅结论", "charge_verdicts_zh": "电荷态结论", "include_in_total_zh": "计入总量",
    "include_source_zh": "计入依据", "percent_software": "软件 %（主要基准）",
    "percent_final": PERCENT_FINAL_LABEL, "area_basis": "面积（主要基准）", "comment": "备注", "mark_notes_zh": "标记备注",
    "judgements_zh": "判别意见", "judgements_en": "判别意见（英文原文）",
    "target_match": "与样品信息比对", "target_basis": "比对质量类型",
    "target_delta_da": "与理论值之差 (Da)", "target_delta_ppm": "与理论值之差 (ppm)",
}

#: the species columns used where the bundle names none
DEFAULT_KEYS = ("id", "name", "mass", "mass_mono", "mass_average", "delta_vs_main", "rt", "area",
                "area_all_forms", "area_merged", "percent_base", "percent_merged", "charges",
                "mass_spread_ppm", "adducts", "annotation")

#: the columns the final results add, in the order the CSV and the spreadsheet show them
FINAL_KEYS = ("verdict_zh", "charge_verdicts_zh", "include_in_total_zh", "include_source_zh",
              "percent_software", "percent_final", "comment", "mark_notes_zh", "judgements_zh",
              "judgements_en")
TARGET_KEYS = ("target_match", "target_basis", "target_delta_da", "target_delta_ppm")
#: the final columns holding text the analyst typed
ANALYST_TEXT_KEYS = ("comment", "mark_notes_zh")

MIME = {
    "json": "application/json",
    "csv": "text/csv;charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "png": "image/png",
    "svg": "image/svg+xml",
    "html": "text/html;charset=utf-8",
}

#: the kinds :func:`export` writes
EXPORT_KINDS = ("review_json", "final_json", "final_csv", "xlsx", "docx", "pdf", "html",
                "results_json", "species_csv", "figure_png", "figure_svg")


# ------------------------------------------------------------------ helpers
def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


#: characters an XML document (Word, Excel) cannot hold: C0 controls other than tab, line feed
#: and carriage return, lone surrogates and U+FFFE/U+FFFF
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def utf8(s: str) -> bytes:
    """``s`` as UTF-8; a lone surrogate (text cut inside a character pair in the browser) becomes
    U+FFFD instead of failing the export."""
    try:
        return s.encode("utf-8")
    except UnicodeEncodeError:
        return s.encode("utf-16", "surrogatepass").decode("utf-16", "replace").encode("utf-8")


def xml_text(s) -> str:
    """``s`` as text an XML-based file (Word, Excel) can hold: the characters XML forbids (e.g.
    control characters pasted into a comment) removed."""
    return _NOT_XML.sub("", str(s))


#: first characters that make a spreadsheet read a CSV cell as a formula
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def text_cell(s: str) -> str:
    """Free text typed by the analyst (a comment) as a CSV cell a spreadsheet shows as text: a
    leading apostrophe where the text would otherwise start a formula ("=…", "+…", "@…", "-…"
    unless it is a number such as "-5")."""
    if not s or not s.startswith(_FORMULA_START):
        return s
    if s[0] in "+-":
        try:
            float(s.split()[0].replace(",", ""))
            return s  # a signed number, not a formula
        except ValueError:
            pass
    return "'" + s


def primary_basis(bundle: dict, choice: str | None = None) -> dict:
    """The run's primary amount basis: ``merged`` (the adduct forms merged into their parents),
    ``basis`` ("base form" or "all forms"), its Chinese name, and the row keys of its area and
    of the software's percent on it. ``choice`` ("base" or "merged") takes the other basis where
    the bundle holds its rows (``rows_by_basis``); default: the bundle's own."""
    merged = bool(bundle.get("merged"))
    if choice in ("base", "merged") and choice in (bundle.get("rows_by_basis") or {}):
        merged = choice == "merged"
    basis = "all forms" if merged else "base form"
    return {"merged": merged, "basis": basis, "basis_zh": BASIS_ZH[basis],
            "area_key": "area_merged" if merged else "area",
            "percent_key": "percent_merged" if merged else "percent_base"}


def basis_table(bundle: dict, basis: dict) -> tuple[dict, list[dict]]:
    """The species table on ``basis``: (a bundle-like mapping holding its ``columns``, its
    rows). The bundle's own rows where the basis is the bundle's primary one."""
    key = "merged" if basis["merged"] else "base"
    if bool(bundle.get("merged")) != basis["merged"] and key in (bundle.get("rows_by_basis")
                                                                  or {}):
        cols = (bundle.get("columns_by_basis") or {}).get(key) or bundle.get("columns")
        return {"columns": cols}, bundle["rows_by_basis"][key]
    return bundle, bundle.get("rows") or []


def _area(row: dict, basis: dict) -> float | None:
    a = _num(row.get(basis["area_key"]))
    if a is None and basis["merged"]:
        a = _num(row.get("area_all_forms"))
    return a


def _percent_software(row: dict, basis: dict) -> float | None:
    p = _num(row.get(basis["percent_key"]))
    return _num(row.get("percent")) if p is None else p


def species_of(bundle: dict, sid) -> dict:
    """The bundle's species record for ``sid`` (an empty dict where it has none)."""
    if sid is None:
        return {}
    return (bundle.get("species") or {}).get(str(sid)) or {}


def decision_of(review: dict | None, sid) -> dict:
    """The review's decision on species ``sid`` (keys as the review file has them, strings, or
    as Python callers may give them, numbers)."""
    if not review or sid is None:
        return {}
    decisions = review.get("decisions") or {}
    return decisions.get(str(sid)) or decisions.get(sid) or {}


def needs_attention(sp: dict, levels: dict | None = None) -> bool:
    """Whether a species carries a judgement of the warn or problem level: one of its own
    judgements, or where ``levels`` is given ({code: level}, a table row's ``judgement_levels``
    on the other amount basis than the one processed) one of those."""
    if levels is not None:
        return any(v in ("warn", "problem") for v in levels.values())
    return any(j.get("level") in ("warn", "problem") for j in sp.get("judgements") or ())


# ------------------------------------------------------------------ review entries and species
#: How closely the species a review entry was made on must agree with a species of the result to
#: be taken as the same species (:func:`anchor_score`): the same polarity; a mass of the same
#: kind (monoisotopic, average, or the main mass of the same type) within ANCHOR_PPM of it, at
#: least ANCHOR_DA; and the apexes within ANCHOR_RT_MIN, or one apex inside the other's elution
#: bounds (ANCHOR_RT_EDGE outside them still counts). The page uses the same numbers (store.js).
ANCHOR_PPM = 30.0
ANCHOR_DA = 0.05
ANCHOR_RT_MIN = 0.25
ANCHOR_RT_EDGE = 0.02
ANCHOR_KEYS = ("mass", "mass_type", "mass_mono", "mass_average", "rt_apex", "rt_start", "rt_end",
               "polarity", "name")


def species_anchor(sp: dict) -> dict:
    """What identifies a species apart from its id: ``{mass, mass_type, mass_mono, mass_average,
    rt_apex, rt_start, rt_end, polarity, name}`` (the record a review entry keeps as
    ``species``)."""
    out = {k: sp.get(k) for k in ANCHOR_KEYS}
    out["name"] = str(out["name"] or "").strip()
    return out


def anchor_score(anchor: dict | None, sp: dict | None) -> float | None:
    """How far the species ``sp`` is from the species a review entry recorded (``anchor``), in
    tolerances (0: the same values); None where it is not that species (see
    :data:`ANCHOR_PPM`)."""
    if not anchor or not sp:
        return None
    pa, ps = _num(anchor.get("polarity")), _num(sp.get("polarity"))
    if pa and ps and (pa > 0) != (ps > 0):
        return None
    best = None
    pairs = [("mass_mono", "mass_mono"), ("mass_average", "mass_average")]
    if (anchor.get("mass_type") or None) == (sp.get("mass_type") or None):
        pairs.append(("mass", "mass"))
    for ka, ks in pairs:
        x, y = _num(anchor.get(ka)), _num(sp.get(ks))
        if x is None or y is None:
            continue
        d = abs(x - y) / max(ANCHOR_DA, ANCHOR_PPM * 1e-6 * abs(x))
        if d <= 1.0 and (best is None or d < best):
            best = d
    if best is None:
        return None
    ra, rs = _num(anchor.get("rt_apex")), _num(sp.get("rt_apex"))
    if ra is not None and rs is not None:
        dr = abs(ra - rs)

        def inside(t, lo, hi):
            lo, hi = _num(lo), _num(hi)
            return (lo is not None and hi is not None
                    and lo - ANCHOR_RT_EDGE <= t <= hi + ANCHOR_RT_EDGE)

        if dr > ANCHOR_RT_MIN and not (inside(ra, sp.get("rt_start"), sp.get("rt_end"))
                                       or inside(rs, anchor.get("rt_start"),
                                                 anchor.get("rt_end"))):
            return None
        best += dr / ANCHOR_RT_MIN
    return best


#: why a review entry is not applied to the species of its id
NOT_THAT_SPECIES_ZH = "本次结果中该编号的物种与审阅时的物种（质量、保留时间或极性）不符"
NO_SUCH_SPECIES_ZH = "本次结果中没有该编号的物种"


def _has_content(d: dict | None) -> bool:
    return bool(d) and bool(d.get("verdict") or d.get("charges") or d.get("comment")
                            or d.get("charge_notes") or d.get("judgement_notes")
                            or isinstance(d.get("include_in_total"), bool))


def mark_notes_text(d: dict | None) -> str:
    """The notes a decision holds on the software's marks: per charge state (``charge_notes``,
    "z=5：…") and per judgement code (``judgement_notes``, "RUN_X：…"), joined by "；"."""
    d = d or {}
    parts = []
    cn = d.get("charge_notes") or {}
    for z in sorted(cn, key=_zkey):
        if cn[z]:
            parts.append(f"z={z}：{cn[z]}")
    jn = d.get("judgement_notes") or {}
    for code in sorted(jn):
        if jn[code]:
            parts.append(f"{code}：{jn[code]}")
    return "；".join(parts)


#: 手工计算 records (the page's LCMS.ui.manual): what each kind and status is called
MANUAL_KIND_ZH = {"charge": "选峰计算", "check": "质量核对"}
MANUAL_STATUS_ZH = {"found": "找到", "not_found": "未找到", None: "未判断"}


def _fnum(v, digits: int) -> str:
    v = _num(v)
    return "—" if v is None else f"{v:.{digits}f}"


def manual_spectrum_zh(sp: dict | None) -> str:
    """Where a 手工计算 record was made: the spectrum, in words."""
    sp = sp or {}
    p = "负" if (_num(sp.get("polarity")) or 1) < 0 else "正"
    if sp.get("kind") == "species":
        a = sp.get("species") or {}
        what = (f"{_fnum(a.get('mass'), 1)} Da" if _num(a.get("mass")) is not None
                else f"#{sp.get('species_id')}")
        return f"物种 {what}（{p}）"
    if sp.get("kind") == "range":
        return f"RT {_fnum(sp.get('rt0'), 2)}–{_fnum(sp.get('rt1'), 2)} min 平均（{p}）"
    return f"RT {_fnum(sp.get('rt'), 3)} min 扫描（{p}）"


def manual_content_zh(m: dict) -> str:
    """What a 手工计算 record found, in words."""
    carrier = m.get("carrier") or "H"
    cz = "" if carrier == "H" else f"，载体 {carrier}"
    if m.get("kind") == "check":
        near = m.get("nearest") or None
        return (f"质量 {_fnum(m.get('mass'), 3)} Da，z={m.get('z')} → m/z {_fnum(m.get('mz'), 4)}"
                + cz + (f"；最近峰 {_fnum(near.get('mz'), 4)}（{_fnum(near.get('ppm'), 1)} ppm）"
                        if near else "；附近无峰"))
    peaks = m.get("peaks") or []
    mz = "、".join(_fnum(p.get("mz"), 3) for p in peaks)
    if m.get("mode") == "series":
        zs = "、".join(str(z) for z in m.get("charges") or [])
        return (f"电荷系列，{len(peaks)} 个峰（{mz}）：z {zs}，{_fnum(m.get('mass'), 3)} ± "
                f"{_fnum(m.get('sd'), 3)} Da" + cz)
    return (f"同位素分辨，{len(peaks)} 个峰（{mz}）：z={m.get('z')}，单同位素 "
            f"{_fnum(m.get('mass_mono'), 4)} Da，加权平均 {_fnum(m.get('mass_mean'), 4)} Da" + cz)


def manual_rows(review: dict | None) -> list[dict]:
    """The review's 手工计算 records as rows: ``{id, kind, kind_zh, created_at, spectrum_zh,
    content_zh, status, status_zh, note}`` (status_zh empty for a 选峰计算)."""
    out = []
    for m in (review or {}).get("manual") or []:
        if not isinstance(m, dict) or m.get("kind") not in MANUAL_KIND_ZH:
            continue
        status = m.get("status") if m.get("status") in ("found", "not_found") else None
        out.append({"id": m.get("id") or "", "kind": m["kind"],
                    "kind_zh": MANUAL_KIND_ZH[m["kind"]],
                    "created_at": str(m.get("created_at") or "")[:19].replace("T", " "),
                    "spectrum_zh": manual_spectrum_zh(m.get("spectrum")),
                    "content_zh": manual_content_zh(m),
                    "status": status,
                    "status_zh": MANUAL_STATUS_ZH[status] if m["kind"] == "check" else "",
                    "note": str(m.get("note") or "")})
    return out


def checked_review(bundle: dict, review: dict | None) -> dict:
    """``review`` as it holds for ``bundle``: a decision, or a note on a species, that records
    the species it was made on (``species``, :func:`species_anchor`) stays on the bundle's
    species of its id only where that species agrees with the record (:func:`anchor_score`);
    one whose species is not there or not the same moves to ``unmatched``, the list the page
    keeps such entries in (``{former_id, species, decision, notes, reason_zh}``), and is not
    applied to any species. Entries without a record (a review written before records were
    kept) stay by id. ``review`` itself is not changed."""
    review = dict(review or {})
    decisions = dict(review.get("decisions") or {})
    notes = list(review.get("notes") or [])
    species = bundle.get("species") or {}
    moved: dict[str, dict] = {}

    def entry(sid, anchor, reason):
        key = str(sid)
        if key not in moved:
            moved[key] = {"former_id": sid, "species": anchor, "decision": None, "notes": [],
                          "reason_zh": reason}
        return moved[key]

    def verdict_on(key, anchor):
        sp = species.get(str(key))
        if anchor is None:
            return None
        if not sp:
            return NO_SUCH_SPECIES_ZH
        return None if anchor_score(anchor, sp) is not None else NOT_THAT_SPECIES_ZH

    for key in list(decisions):
        d = decisions[key]
        if not isinstance(d, dict):
            continue
        reason = verdict_on(key, d.get("species"))
        if reason:
            entry(key, d.get("species"), reason)["decision"] = d
            del decisions[key]
    kept = []
    for n in notes:
        sid = n.get("species_id") if isinstance(n, dict) else None
        if sid is None or n.get("scope") == "viewer":
            kept.append(n)
            continue
        anchor = n.get("species") or (moved.get(str(sid)) or {}).get("species")
        reason = verdict_on(sid, anchor) if anchor is not None else (
            moved[str(sid)]["reason_zh"] if str(sid) in moved else None)
        if reason:
            entry(sid, anchor, reason)["notes"].append(n)
        else:
            kept.append(n)
    if not moved:
        return review
    review["decisions"] = decisions
    review["notes"] = kept
    review["unmatched"] = list(review.get("unmatched") or []) + [
        e for e in moved.values() if _has_content(e["decision"]) or e["notes"]]
    return review


def unmatched_summary(review: dict | None) -> list[dict]:
    """The review entries not applied to any species of the result (``review["unmatched"]``)
    as the documents list them: ``{former_id, mass, rt_apex, verdict, verdict_zh, comment,
    n_notes, reason_zh}``."""
    out = []
    for u in (review or {}).get("unmatched") or ():
        if not isinstance(u, dict):
            continue
        a = u.get("species") or {}
        d = u.get("decision") or {}
        v = d.get("verdict") if d.get("verdict") in VERDICT_ZH else None
        out.append({"former_id": u.get("former_id"), "mass": _num(a.get("mass")),
                    "rt_apex": _num(a.get("rt_apex")), "name": a.get("name") or "",
                    "verdict": v, "verdict_zh": VERDICT_ZH[v] if d else "",
                    "comment": d.get("comment") or "", "n_notes": len(u.get("notes") or ()),
                    "reason_zh": u.get("reason_zh") or ""})
    return out


def unmatched_text(items: list[dict]) -> str:
    """One Chinese sentence on the review entries not applied to any species ('' for none)."""
    if not items:
        return ""
    parts = []
    for u in items[:12]:
        bits = [f"原编号 #{u['former_id']}"]
        if u["mass"] is not None:
            bits.append(f"{u['mass']:,.2f} Da")
        if u["rt_apex"] is not None:
            bits.append(f"RT {u['rt_apex']:.2f} min")
        if u["verdict_zh"]:
            bits.append(u["verdict_zh"])
        if u["n_notes"]:
            bits.append(f"标注 {u['n_notes']} 条")
        parts.append("（" + "，".join(bits) + "）")
    more = f"等 {len(items)} 项" if len(items) > 12 else ""
    return (f"审阅文件中有 {len(items)} 项结论或标注未能对应到本次结果中的物种"
            f"（重新处理后物种的编号、质量或保留时间有变化）：{''.join(parts)}{more}。"
            "它们没有计入任何物种，也没有计入「最终 %」；请在网页中把它们对应到正确的物种后重新导出。")


def charge_verdicts_text(charges: dict | None) -> str:
    """Per-state verdicts as text: "z=12 确认；z=31 否决"."""
    if not charges:
        return ""
    items = []
    for z, v in sorted(charges.items(), key=lambda kv: _zkey(kv[0])):
        items.append(f"z={z} {VERDICT_ZH.get(v, v)}")
    return "；".join(items)


def _zkey(z):
    try:
        return (0, int(z))
    except (TypeError, ValueError):
        return (1, str(z))


def adducts_text(v) -> str:
    """A row's adduct shares as text, as species.csv writes them ("+Na 15.74%; +K 16.09%")."""
    if isinstance(v, dict):
        return "; ".join(f"{k} {100.0 * float(x):.2f}%" for k, x in v.items()
                         if _num(x) is not None)
    return "" if v is None else str(v)


def cell_text(key: str, v) -> str:
    """A value as the CSV and the documents show it (lists and dicts joined, True/False as
    是/否, None empty)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "是" if v else "否"
    if key == "adducts":
        return adducts_text(v)
    if isinstance(v, (list, tuple)):
        return "; ".join(cell_text("", x) for x in v)
    if isinstance(v, dict):
        if "status" in v and key == "charge_check":
            return str(v.get("status"))
        return "; ".join(f"{k}: {cell_text('', x)}" for k, x in v.items())
    if isinstance(v, float):
        return "" if not math.isfinite(v) else repr(v)
    return str(v)


#: the sample-information (target spec) keys as the documents and the workbook name them
SPEC_ZH = {"kind": "类型", "name": "名称", "formula": "分子式", "sequence": "序列",
           "backbone": "骨架", "composition": "组成", "ps_count": "硫代磷酸酯 (PS) 数",
           "five_prime": "5' 端", "three_prime": "3' 端", "n_term": "N 端", "c_term": "C 端",
           "disulfides": "二硫键数", "mass": "质量 (Da)", "mass_kind": "质量类型",
           "chains": "链", "glycan": "主糖型", "glycan_state": "糖基化状态",
           "glycans": "列出的糖型", "payload": "载荷（ADC）",
           "conjugates": "缀合物/连接臂", "synthesis": "合成工艺",
           "protecting_groups": "其它保护基",
           "extra_formula": "另加组成", "notation": "序列写法", "notation_styles": "写法风格",
           "linkage_convention": "连接约定", "end_groups": "端基定义",
           "reference_mass": "文献质量 (Da)", "reference_mass_kind": "文献质量类型"}
SPEC_KIND_ZH = {"formula": "分子式", "oligo_sequence": "核酸序列",
                "oligo_composition": "核酸碱基组成", "peptide_sequence": "肽序列",
                "peptide_composition": "氨基酸组成", "protein": "蛋白（多条链）",
                "mass": "已知质量"}
_SPEC_VALUE_ZH = {
    "notation": {"auto": "自动识别", "letters": "单字母", "tokens": "记号"},
    "linkage_convention": {"star_ps": "'*' = 硫代（PS），未标出的为磷酸二酯（PO）",
                           "star_po": "'*' = 磷酸二酯（PO），未标出的为硫代（PS）"},
    "mass_kind": {"average": "平均", "avg": "平均", "mono": "单同位素",
                  "monoisotopic": "单同位素"},
}
_SPEC_VALUE_ZH["reference_mass_kind"] = _SPEC_VALUE_ZH["mass_kind"]
_SPEC_VALUE_ZH["glycan_state"] = {"glycosylated": "糖基化（按主糖型计）",
                                  "pngase": "PNGase F 脱糖（位点 Asn→Asp）",
                                  "none": "无糖基"}
_SPEC_VALUE_ZH["synthesis"] = {s["id"]: s["name_zh"]
                               for s in peptide_library.SYNTHESIS_SCHEMES}
#: a protecting group's id as the sample-information table names it
_PROTECTING_ZH = {pg["id"]: pg["name_zh"] for pg in peptide_library.PROTECTING_GROUPS}
_END_DEF_ZH = (("smiles", "SMILES"), ("r_formula", "R 的分子式"), ("net_formula", "净增组成"),
               ("name", "库中端基"), ("mass", "质量"))


def _end_group_def_text(name, d) -> str:
    """One end-group definition: ``GalNAc：质量 +1631.73 Da（平均）``."""
    if not isinstance(d, dict):
        return f"{name}：{cell_text('', d)}"
    parts = []
    for key, label in _END_DEF_ZH:
        v = d.get(key)
        if v in (None, ""):
            continue
        if key == "mass":
            try:
                v = f"{float(v):+.2f} Da"
            except (TypeError, ValueError):
                v = cell_text("", v)
            kind = _SPEC_VALUE_ZH["mass_kind"].get(str(d.get("mass_kind") or "average").lower())
            if kind:
                v += f"（{kind}）"
        parts.append(f"{label} {cell_text('', v)}")
    for k, v in d.items():  # keys the engine does not know are shown as given
        if k not in dict(_END_DEF_ZH) and k != "mass_kind" and v not in (None, ""):
            parts.append(f"{k} {cell_text('', v)}")
    return f"{name}：" + ("，".join(parts) or "—")


def _conjugate_text(c) -> str:
    """One conjugate or linker group of the sample information: ``aeea ×2`` (an id, or an id
    and a count; the group's Chinese name is in the theoretical value's description)."""
    if isinstance(c, dict):
        name = cell_text("", c.get("id"))
        n = c.get("count")
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = 1
        return f"{name} ×{n}" if n > 1 else name
    return cell_text("", c)


#: how long a chain's sequence is shown in the sample-information table before it is cut
CHAIN_SEQUENCE_SHOWN = 40


def _chain_text(c, index: int) -> str:
    """One chain of a protein target: its name, length, copies, sites and sequence."""
    if not isinstance(c, dict):
        return f"链 {index}：{cell_text('', c)}"
    seq = str(c.get("sequence") or "")
    shown = seq if len(seq) <= CHAIN_SEQUENCE_SHOWN else (
        seq[:CHAIN_SEQUENCE_SHOWN] + f"…（共 {len(seq)} 个残基）")
    parts = [f"{len(seq)} 个残基" if seq else "无序列"]
    copies = c.get("copies")
    if isinstance(copies, int) and copies > 1:
        parts.append(f"{copies} 份")
    sites = c.get("glycan_sites")
    if isinstance(sites, int) and sites > 0:
        parts.append(f"{sites} 个糖基化位点")
    name = str(c.get("name") or f"链 {index}")
    return f"{name}（{'，'.join(parts)}）：{shown}" if shown else f"{name}（{'，'.join(parts)}）"


def _payload_text(p: dict) -> str:
    """An ADC payload of the sample information: what one payload is and how it is attached."""
    what = p.get("formula")
    if not what and p.get("mass") not in (None, ""):
        what = f"{cell_text('', p.get('mass'))} Da"
        kind = _SPEC_VALUE_ZH["mass_kind"].get(str(p.get("mass_kind") or "average").lower())
        if kind:
            what += f"（{kind}）"
    if not what and isinstance(p.get("spec"), dict):
        sub = p["spec"]
        what = (str(sub.get("name") or "") + " "
                + SPEC_KIND_ZH.get(str(sub.get("kind")), str(sub.get("kind") or ""))).strip()
    parts = [what or "—"]
    attach = glycan_library.ATTACHMENT_BY_ID.get(str(p.get("attach") or ""))
    if attach:
        parts.append(attach["name_zh"])
    if p.get("max_dar") not in (None, ""):
        parts.append(f"最多 {cell_text('', p.get('max_dar'))} 个")
    return "，".join(parts)


def spec_value_text(key: str, v) -> str:
    """A sample-information value as the documents and the workbook show it: the kind and
    the options in Chinese, a residue composition as ``A3 C2`` (one-letter keys) or
    ``dMeC 3, dA 3``, the end-group definitions one per entry."""
    if key == "kind":
        return SPEC_KIND_ZH.get(v, cell_text(key, v)) if isinstance(v, str) else cell_text(key, v)
    if key == "composition" and isinstance(v, dict):
        if all(isinstance(a, str) and len(a) == 1 for a in v):
            return " ".join(f"{a}{n}" for a, n in v.items())
        return ", ".join(f"{a} {cell_text('', n)}" for a, n in v.items())
    if key in _SPEC_VALUE_ZH and isinstance(v, str):
        return _SPEC_VALUE_ZH[key].get(v.strip().lower(), v)
    if key == "end_groups" and isinstance(v, dict):
        return "；".join(_end_group_def_text(n, d) for n, d in v.items())
    if key == "conjugates" and isinstance(v, list):
        return "、".join(_conjugate_text(c) for c in v) or "—"
    if key == "chains" and isinstance(v, (list, tuple)):
        return "；".join(_chain_text(c, i) for i, c in enumerate(v, 1)) or "—"
    if key == "payload" and isinstance(v, dict):
        return _payload_text(v)
    if key == "glycans" and isinstance(v, (list, tuple)):
        return "、".join(str(g) for g in v) or "—"
    if key == "protecting_groups" and isinstance(v, (list, tuple)):
        return "、".join(_PROTECTING_ZH.get(str(g), str(g)) for g in v) or "—"
    if key == "reference_mass" and isinstance(v, (int, float)) and not isinstance(v, bool) \
            and math.isfinite(v):
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return cell_text(key, v)


def bundle_columns(bundle: dict) -> list[dict]:
    """The species table's columns as ``{key, en, zh}``: the bundle's, else the defaults."""
    cols = bundle.get("columns") or [{"key": k, "en": k} for k in DEFAULT_KEYS]
    out = []
    for c in cols:
        if isinstance(c, (list, tuple)):
            c = {"key": c[0], "en": c[1] if len(c) > 1 else c[0]}
        key = c.get("key")
        out.append({"key": key, "en": c.get("en") or key,
                    "zh": c.get("zh") or COLUMN_ZH.get(key) or c.get("en") or key})
    return out


def column_zh(key: str, bundle: dict | None = None) -> str:
    if bundle is not None:
        for c in bundle_columns(bundle):
            if c["key"] == key:
                return c["zh"]
    return COLUMN_ZH.get(key, key)


# ------------------------------------------------------------------ target
def target_and_match(bundle: dict, review: dict | None, options: dict) -> tuple[dict | None,
                                                                                dict | None]:
    """The sample's theoretical values (TargetResult) and the species matching them
    (MatchResult), where the review holds sample information; ``options`` may hand both in
    (``target``, ``match``) or set the tolerances (``tol_da``, ``tol_ppm``)."""
    spec = (review or {}).get("sample")
    target = options.get("target")
    match = options.get("match")
    if not spec and not target and not match:
        return None, None
    try:
        from ..chem import target as tmod
    except ImportError:  # the module is not there: the matches are left out
        tmod = None
    if target is None and isinstance(match, dict):
        target = match.get("target")
    if target is None and spec and tmod is not None:
        target = tmod.compute(spec)
    if match is None and target and tmod is not None and target.get("ok"):
        match = tmod.match(target, bundle.get("species") or {}, tol_da=options.get("tol_da"),
                           tol_ppm=options.get("tol_ppm"))
    return target, match


def _match_by_species(match: dict | None) -> dict:
    """The closest match of each species: the target's own before a related product's."""
    out: dict = {}
    for m in (match or {}).get("matches") or ():
        sid = str(m.get("species_id"))
        if sid not in out:
            out[sid] = m
    return out


# ------------------------------------------------------------------ final results
def final_results(bundle: dict, review: dict | None = None, options: dict | None = None) -> dict:
    """The final results (``lcmsdeconv.web.final/1``) of ``bundle`` under ``review``.

    ``rows``: every row of the bundle's species table with the software's values unchanged, plus
    ``verdict`` (None: not reviewed), ``verdict_zh``, ``charge_verdicts`` and their text,
    ``comment``, ``include_in_total`` (None for an adduct-form sub-row), ``include_source``
    ("review" or "default"), ``area_basis``, ``percent_software``, ``percent_final`` (None where
    not counted), the judgement texts, and with sample information the match columns
    (``target_match``, ``target_basis``, ``target_delta_da``, ``target_delta_ppm``).
    ``summary``: counts per verdict, species counted, the sums, who reviewed and when.
    ``options``: ``now`` (the time written), ``reviewer`` (replaces the review's), ``basis``
    ("base" or "merged": the other basis, where the bundle holds its rows), ``target``,
    ``match``, ``tol_da``, ``tol_ppm``."""
    options = dict(options or {})
    review = checked_review(bundle, review)
    basis = primary_basis(bundle, options.get("basis"))
    own_basis = ("merged" if basis["merged"] else "base") == (
        bundle.get("judgements_basis") or ("merged" if bundle.get("merged") else "base"))
    target, match = target_and_match(bundle, review, options)
    by_species = _match_by_species(match)
    rows: list[dict] = []
    for src in basis_table(bundle, basis)[1]:
        row = dict(src)
        sid = row.get("species_id")
        if sid is None and not row.get("form_row"):
            sid = row.get("id")
        form = bool(row.get("form_row"))
        sp = species_of(bundle, sid)
        dec = {} if form else decision_of(review, sid)
        verdict = dec.get("verdict") if dec.get("verdict") in VERDICT_ZH else None
        explicit = dec.get("include_in_total")
        if form:
            include, source = None, ""
        elif isinstance(explicit, bool):
            include, source = explicit, "review"
        else:
            include, source = verdict != "rejected", "default"
        judg = [] if form else (sp.get("judgements") or [])
        row.update({
            "species_id": sid if not form else row.get("species_id"),
            "row_kind": "form" if form else "species",
            "verdict": verdict, "verdict_zh": "" if form else VERDICT_ZH[verdict],
            "charge_verdicts": dict(dec.get("charges") or {}),
            "charge_verdicts_zh": charge_verdicts_text(dec.get("charges")),
            "comment": dec.get("comment") or "",
            "mark_notes_zh": mark_notes_text(dec),
            "decided_at": dec.get("decided_at") or "",
            "include_in_total": include,
            "include_in_total_zh": "" if include is None else ("是" if include else "否"),
            "include_source": source,
            "include_source_zh": {"review": "审阅设定", "default": "默认规则"}.get(source, ""),
            "area_basis": None if form else _area(row, basis),
            "percent_software": None if form else _percent_software(row, basis),
            "percent_final": None,
            "needs_attention": needs_attention(
                sp, None if own_basis or not isinstance(src.get("judgement_levels"), dict)
                else src["judgement_levels"]),
            "judgements_zh": "；".join(j.get("text_zh") or "" for j in judg if j.get("text_zh")),
            "judgements_en": "; ".join(j.get("text_en") or "" for j in judg if j.get("text_en")),
        })
        if match is not None:
            m = None if form else by_species.get(str(sid))
            row.update({"target_match": (m or {}).get("label_zh") or "",
                        "target_basis": {"mono": "单同位素", "average": "平均"}.get(
                            (m or {}).get("basis"), "") if m else "",
                        "target_delta_da": (m or {}).get("delta_da"),
                        "target_delta_ppm": (m or {}).get("delta_ppm")})
        rows.append(row)
    counted = [r for r in rows if r["include_in_total"] and r["area_basis"] is not None]
    total = sum(r["area_basis"] for r in counted)
    for r in counted:
        r["percent_final"] = 100.0 * r["area_basis"] / total if total > 0 else None
    species_rows = [r for r in rows if r["row_kind"] == "species"]
    counts = {VERDICT_KEYS[v]: 0 for v in VERDICT_ORDER}
    for r in species_rows:
        counts[VERDICT_KEYS[r["verdict"]]] += 1
    attention = [r for r in species_rows if r["needs_attention"]]
    included = [r for r in species_rows if r["include_in_total"]]
    summary = {
        "n_species": len(species_rows),
        "counts": counts,
        "counts_zh": {VERDICT_ZH[v]: counts[VERDICT_KEYS[v]] for v in VERDICT_ORDER},
        "n_reviewed": len(species_rows) - counts["unreviewed"],
        "n_needs_attention": len(attention),
        "n_needs_attention_reviewed": sum(1 for r in attention if r["verdict"] is not None),
        "n_included": len(included),
        "n_excluded": len(species_rows) - len(included),
        "n_included_by_review": sum(1 for r in species_rows if r["include_source"] == "review"),
        "area_total_included": total,
        "sum_percent_software_included": sum(r["percent_software"] or 0.0 for r in included),
        "sum_percent_final": sum(r["percent_final"] or 0.0 for r in included),
        "basis": basis["basis"], "basis_zh": basis["basis_zh"],
        "reviewer": options.get("reviewer") or review.get("reviewer") or "",
        "review_created_at": review.get("created_at") or "",
        "review_updated_at": review.get("updated_at") or "",
        "generated_at": options.get("now") or now_iso(),
    }
    unmatched = unmatched_summary(review)
    summary["n_unmatched"] = len(unmatched)
    summary["unmatched"] = unmatched
    summary["unmatched_zh"] = unmatched_text(unmatched)
    # the analyst's own calculations and the notes on the run's judgements
    summary["manual"] = manual_rows(review)
    summary["run_notes"] = {str(k): str(v) for k, v in (review.get("run_notes") or {}).items()
                            if v}
    run = bundle.get("run") or {}
    columns = bundle_columns(basis_table(bundle, basis)[0])
    final_cols = [{"key": k, "en": k, "zh": COLUMN_ZH[k]} for k in
                  (*FINAL_KEYS, *(TARGET_KEYS if match is not None else ()))]
    return {
        "schema": SCHEMA,
        "run": {"name": run.get("name") or "", "file": run.get("file") or "",
                "fingerprint": ((review.get("run") or {}).get("fingerprint")
                                or run.get("fingerprint") or "")},
        "method": {"name": (bundle.get("method") or {}).get("name") or ""},
        "software": bundle.get("software") or {},
        "basis": basis,
        "columns": columns,
        "final_columns": final_cols,
        "rows": rows,
        "summary": summary,
        "sample": review.get("sample"),
        "target": target,
        "match": match,
        "percent_label": PERCENT_FINAL_LABEL,
        "percent_rule_zh": PERCENT_RULE_ZH,
        "percent_rule_en": PERCENT_RULE_EN,
    }


# ------------------------------------------------------------------ files
def final_json(final: dict) -> bytes:
    return utf8(json.dumps(final, ensure_ascii=False, indent=2, default=_json_default))


def _json_default(o):
    try:
        import numpy as np

        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:  # pragma: no cover
        pass
    if isinstance(o, (bytes, bytearray)):
        return None
    raise TypeError(f"Not JSON serializable: {type(o)}")


def csv_columns(final: dict) -> list[tuple[str, str]]:
    """The final CSV's columns: (key, Chinese header): the species table's, then the review's."""
    keys = [("species_id", COLUMN_ZH["species_id"])]
    keys += [(c["key"], c["zh"]) for c in final["columns"] if c["key"] != "species_id"]
    keys += [(c["key"], c["zh"]) for c in final["final_columns"]]
    return keys


def final_csv(final: dict) -> bytes:
    """The final results as CSV: UTF-8 with a byte order mark (Excel then reads the Chinese),
    Chinese headers, one row per species row (adduct-form sub-rows included, marked). The
    analyst's comments are written so that a spreadsheet does not read them as formulas
    (:func:`text_cell`); the final JSON keeps them as typed."""
    cols = csv_columns(final)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([h for _, h in cols])
    for r in final["rows"]:
        w.writerow([text_cell(cell_text(k, r.get(k))) if k in ANALYST_TEXT_KEYS
                    else cell_text(k, r.get(k)) for k, _ in cols])
    return utf8("\ufeff" + buf.getvalue())


def spectrum_source_zh(note: dict | None) -> str:
    """Where a spectrum note of the free viewer was made (its ``spectrum``: one scan or the
    average of a time range), as 「（扫描 RT 5.412 min）」 or 「（RT 5.100–5.300 min 平均）」;
    "" for a note without one."""
    s = note.get("spectrum") if isinstance(note, dict) else None
    if not isinstance(s, dict):
        return ""
    if s.get("kind") == "scan":
        rt = _num(s.get("rt"))
        return f"（扫描 RT {rt:.3f} min）" if rt is not None else ""
    if s.get("kind") == "range":
        a, b = _num(s.get("rt0")), _num(s.get("rt1"))
        if a is None or b is None:
            return ""
        return f"（RT {min(a, b):.3f}–{max(a, b):.3f} min 平均）"
    return ""


def review_document(review: dict | None, bundle: dict, now: str | None = None) -> dict:
    """The review as its file holds it (``lcmsdeconv.web.review/1``): the run named from the
    bundle where the review does not name it, ``updated_at`` set. Keys this does not name (for
    example ``viewer_pins``, the spectra pinned in the free viewer, and ``unmatched``) are kept
    as given."""
    review = dict(review or {})
    run = bundle.get("run") or {}
    now = now or now_iso()
    out = {"schema": REVIEW_SCHEMA,
           "run": {"name": run.get("name") or "", "file": run.get("file") or "",
                   "fingerprint": run.get("fingerprint") or ""} | dict(review.get("run") or {}),
           "method": {"name": (bundle.get("method") or {}).get("name") or ""}
           | dict(review.get("method") or {}),
           "reviewer": review.get("reviewer") or "",
           "created_at": review.get("created_at") or now,
           "updated_at": now,
           "sample": review.get("sample"),
           "decisions": dict(review.get("decisions") or {}),
           "notes": list(review.get("notes") or [])}
    for k, v in review.items():
        out.setdefault(k, v)
    return out


_BAD = set('<>:"/\\|?*')


def safe_filename(name: str, fallback: str = "run") -> str:
    """``name`` usable as a file name on Windows, macOS and Linux: characters a file name cannot
    hold made '_', no trailing dots or spaces, at most 120 bytes."""
    name = unicodedata.normalize("NFC", str(name or ""))
    out = "".join("_" if (c in _BAD or ord(c) < 32) else c for c in name).strip().rstrip(". ")
    data = out.encode("utf-8")[:120]
    out = data.decode("utf-8", "ignore").rstrip(". ")
    if not out or out.upper() in {"CON", "PRN", "AUX", "NUL"}:
        return fallback
    return out


def run_stem(bundle: dict) -> str:
    """The file name stem of the run's exports: the run's name without an mzML/mzMLb suffix."""
    run = bundle.get("run") or {}
    name = str(run.get("name") or run.get("file") or "run")
    for suffix in (".mzMLb", ".mzML", ".mzml", ".mzmlb", ".raw", ".RAW"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return safe_filename(name)


def export(kind: str, bundle: dict, review: dict | None = None,
           options: dict | None = None) -> tuple[str, str, bytes]:
    """One export of the run as ``(filename, mime, bytes)``.

    Kinds: ``review_json`` (<run>.review.json), ``final_json`` (<run>_final.json), ``final_csv``
    (<run>_final.csv), ``xlsx`` (<run>.xlsx), ``docx`` (<run>_report.docx), ``pdf``
    (<run>_report.pdf), ``html`` (<run>_report.html: the same report as one page, the preview
    and the print fallback), ``results_json`` and ``species_csv`` (the native outputs as processing
    wrote them: <run>_results.json, <run>_species.csv), ``figure_png`` and ``figure_svg`` (one
    figure: ``options["figure"]`` "overview", "eic" or "spectrum", with ``species_id`` for the
    last two; <run>_<figure>[_<id>].png/.svg).

    ``options`` (all optional): ``title``, ``reviewer``, ``now``, ``species_pages`` ("default":
    reviewed, needing attention and the 20 largest; "all"; "none"; or a list of species ids),
    ``max_species_pages``, ``figures`` (False: no figures in Word and PDF),
    ``include_method_yaml``, ``versions`` (a mapping shown in the version section), ``target``,
    ``match``, ``tol_da``, ``tol_ppm``, ``dpi``, ``template`` (a report template for docx, pdf and
    html: :mod:`lcmsdeconv.report.template`)."""
    options = dict(options or {})
    stem = run_stem(bundle)
    if kind != "review_json":
        # the writers read the decisions and notes only where they hold for this result
        review = checked_review(bundle, review)
    if kind == "review_json":
        doc = review_document(review, bundle, options.get("now"))
        data = utf8(json.dumps(doc, ensure_ascii=False, indent=2))
        return f"{stem}.review.json", MIME["json"], data
    if kind in ("results_json", "species_csv"):
        name = "results.json" if kind == "results_json" else "species.csv"
        text = (bundle.get("files") or {}).get(name)
        if text is None:
            raise ValueError(f"本次结果中没有 {name} / the bundle holds no {name}")
        data = utf8(text) if isinstance(text, str) else bytes(text)
        ext = "json" if kind == "results_json" else "csv"
        return f"{stem}_{name.split('.')[0]}.{ext}", MIME[ext], data
    if kind in ("figure_png", "figure_svg"):
        from .figures import figure_bytes

        fmt = kind.split("_")[1]
        which = options.get("figure") or "overview"
        sid = options.get("species_id")
        target, _match = target_and_match(bundle, review, options)
        data = figure_bytes(which, bundle, species_id=sid, fmt=fmt, review=review,
                            target=target, match=_match, dpi=options.get("dpi"))
        tail = f"_{which}" + (f"_{sid}" if sid is not None and which != "overview" else "")
        return f"{stem}{tail}.{fmt}", MIME[fmt], data
    final = final_results(bundle, review, options)
    if kind == "final_json":
        return f"{stem}_final.json", MIME["json"], final_json(final)
    if kind == "final_csv":
        return f"{stem}_final.csv", MIME["csv"], final_csv(final)
    if kind == "xlsx":
        from .xlsx_writer import write_xlsx

        return f"{stem}.xlsx", MIME["xlsx"], write_xlsx(bundle, review, final, options)
    if kind in ("docx", "pdf", "html"):
        from .document import build_document

        doc = build_document(bundle, review, options, final=final)
        if kind == "docx":
            from .docx_writer import write_docx

            return f"{stem}_report.docx", MIME["docx"], write_docx(doc)
        if kind == "html":
            from .document import render_html

            return f"{stem}_report.html", MIME["html"], utf8(render_html(doc))
        from .pdf_writer import write_pdf

        return f"{stem}_report.pdf", MIME["pdf"], write_pdf(doc)
    raise ValueError(f"未知的导出类型 {kind!r} / unknown export kind {kind!r}; "
                     f"one of {', '.join(EXPORT_KINDS)}")

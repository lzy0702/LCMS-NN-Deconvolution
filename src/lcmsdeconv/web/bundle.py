"""The result bundle: everything the browser page shows and saves of a processed run, as plain
data (dicts, lists, strings, numbers, booleans and None; ``json.dumps`` takes it as it is).

``build_bundle(result, run, ...)`` reads it from a :class:`lcmsdeconv.process.ProcessResult`
and the run as processing read it; nothing is processed again and the result is not changed.
The native outputs are carried as text, as :func:`lcmsdeconv.io.results.write_outputs` writes
them (``results.json`` byte for byte), so the page can save them as the command line does.

Its keys (``schema`` "lcmsdeconv.web.bundle/1"): ``run`` (RunInfo), ``method`` ({name, yaml}),
``software`` (results.json's software block), ``merged`` (whether the primary percent is the
all-forms one), ``columns`` and ``rows`` (the species table, :mod:`lcmsdeconv.tables`, with each
row's ``species_id``, ``form_row``, ``judgement_codes`` and ``judgement_levels``),
``rows_by_basis`` and ``columns_by_basis`` (the table on the base-form and on the all-forms
basis, ``base`` and ``merged``: the page switches between them without Python; each row's
``judgement_codes`` and ``judgement_levels`` ({code: level}, the highest level the code has on
that species) read on its own basis), ``species`` (by id: values, judgements on the basis processed
(``judgements_basis``), where it elutes (:func:`lcmsdeconv.views.species_bounds`) and the view
data of :func:`lcmsdeconv.views.species_views`: its spectrum ``view.spectrum`` holds ``mz``,
``y``, ``rt``, ``scans``, ``mz_range``, ``points``, ``full`` and ``gaps``, every point inside
its charge states' zoom ranges up to :data:`lcmsdeconv.views.MAX_WINDOW_POINTS` and
:data:`lcmsdeconv.views.MAX_SPECTRUM_POINTS` outside them, as the module :mod:`lcmsdeconv.views`
says), ``chromatograms``
(decimated; :func:`bundle_chromatograms`), ``peak_tables`` (UV and TIC), ``run_judgements``,
``warnings`` and ``warnings_zh``, ``uv_delay`` (the UV-to-MS delay the UV traces are drawn with:
``{delay_min, delay_from, label_zh}``, UV time - ``delay_min`` = MS time;
:func:`lcmsdeconv.views.display_uv_delay`), ``lock_mass``, ``files`` (native outputs as text)
and ``timings``; ``spectrum_coverage`` (how much of each region's spectrum the reported species
explain and the strongest signals left, :mod:`lcmsdeconv.features.coverage`) only where it was
measured; ``polymer`` (the oligomer series of a polymer among the species,
:mod:`lcmsdeconv.features.polymer`) only where series were found; and ``tic_exclude``
(:func:`tic_exclude_info`) only where the method lists
ions to leave out of the TIC (``regions.tic_exclude``), with a ``tic_excluded:<polarity>``
trace for each polarity the list leaves something out of: with the list empty the bundle has
no such key and no excluded trace, as before the setting existed.
"""

from __future__ import annotations

import dataclasses
import math
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

SCHEMA = "lcmsdeconv.web.bundle/1"

#: the levels a judgement is shown with
LEVELS = ("info", "warn", "problem")
#: shown after an English text no Chinese text is known for
UNTRANSLATED_ZH = "（未翻译）"


# ------------------------------------------------------------------ plain data
def plain(obj: Any) -> Any:
    """``obj`` as JSON-able data: numpy values and arrays as numbers and lists, tuples and sets
    as lists, dict keys as text, dataclasses as dicts, and a float that is not finite (NaN,
    infinity) as None, which JSON has no number for."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (int, np.integer)) and not isinstance(obj, np.bool_):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, dict):
        return {str(k): plain(v) for k, v in obj.items()}
    if isinstance(obj, np.ndarray):
        return plain(obj.tolist())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [plain(v) for v in obj]
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return plain(dataclasses.asdict(obj))
    return str(obj)


# ------------------------------------------------------------------ native files
def native_files(result) -> dict[str, str]:
    """What ``lcmsdeconv process --no-report`` writes for ``result`` (results.json, species.csv,
    adduct_forms.csv, the peaks_*.csv), each file's text as written (UTF-8, its line ends
    kept), by file name. Written into a temporary folder and read back."""
    from ..io.results import write_outputs

    out: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="lcmsdeconv-web-") as tmp:
        written = write_outputs(result, tmp, report=False, plots=None, provenance=False)
        for path in written:
            p = Path(path)
            out[p.relative_to(tmp).as_posix()] = p.read_bytes().decode("utf-8")
    return out


# ------------------------------------------------------------------ Chinese texts (optional)
def _zh():
    try:
        from ..i18n import zh
    except ImportError:
        return None
    return zh


def _call(module, names: tuple[str, ...], *args):
    """The first of ``names`` that ``module`` has, called with ``args``; None where it has none
    of them or the call fails."""
    if module is None:
        return None
    for name in names:
        fn = getattr(module, name, None)
        if callable(fn):
            try:
                return fn(*args)
            except Exception:
                return None
    return None


def column_zh(key: str, en: str) -> str:
    """A table column's Chinese label (:mod:`lcmsdeconv.i18n.zh`), else its English one."""
    zh = _zh()
    text = _call(zh, ("column_zh",), key, en)
    if text is None:
        text = _call(zh, ("column_zh",), key)
    if not text and zh is not None:
        table = getattr(zh, "COLUMNS_ZH", None) or getattr(zh, "COLUMN_ZH", None)
        if isinstance(table, dict):
            text = table.get(key)
    return text or en


def warning_zh(text: str) -> str:
    """A run warning in Chinese (:mod:`lcmsdeconv.i18n.zh`), else the English text marked as not
    translated."""
    zh = _zh()
    known = _call(zh, ("warning_known",), text)
    if known is False:  # no Chinese text for it: the English, marked
        return f"{text}{UNTRANSLATED_ZH}"
    out = _call(zh, ("warning_zh", "message_zh", "translate_warning", "text_zh"), text)
    if isinstance(out, dict):
        out = out.get("text_zh") or out.get("zh")
    return out if isinstance(out, str) and out and out != text else f"{text}{UNTRANSLATED_ZH}"


def _columns(cols: list[tuple[str, str]], own_zh: dict[str, str] | None = None) -> list[dict]:
    """Columns ``{key, en, zh}``; ``own_zh`` names keys whose Chinese label is the table's own
    (a key the species table also has, with another meaning there)."""
    own_zh = own_zh or {}
    return [{"key": k, "en": en, "zh": own_zh.get(k) or column_zh(k, en)} for k, en in cols]


def peak_column_zh(area_unit: str | None = None) -> dict[str, str]:
    """The Chinese labels of the peak tables' columns that the species table also has (where
    they mean something else): a peak's number and its area (with the area's unit)."""
    unit = str(area_unit or "").strip()
    return {"id": "峰号", "area": f"峰面积 ({unit})" if unit else "峰面积"}


def peak_columns(cols: list[tuple[str, str]], area_unit: str | None = None) -> list[dict]:
    """A peak table's columns ``{key, en, zh}``, each Chinese label as
    :func:`lcmsdeconv.i18n.zh.column_zh` names a peak table's column (``table="peaks"``: 峰号,
    峰面积 with the area's unit); where that module is missing, :func:`peak_column_zh` and the
    species table's labels."""
    zh = _zh()
    own = peak_column_zh(area_unit)
    out = []
    for k, en in cols:
        text = _call(zh, ("column_zh",), k, en, "peaks", area_unit)
        out.append({"key": k, "en": en,
                    "zh": text if isinstance(text, str) and text else
                    (own.get(k) or column_zh(k, en))})
    return out


# ------------------------------------------------------------------ judgements (optional)
def _judgements_module():
    """:mod:`lcmsdeconv.judgements` with the Chinese texts it renders
    (:mod:`lcmsdeconv.i18n.zh`); None where either is missing."""
    try:
        from .. import judgements
        from ..i18n import zh  # noqa: F401  (the judgements' Chinese texts)
    except ImportError:
        return None
    return judgements


def _level(value) -> str:
    v = str(value or "info").lower()
    if v in LEVELS:
        return v
    return {"note": "info", "warning": "warn", "error": "problem", "severe": "problem"}.get(v, "info")


def judgement_dict(j) -> dict:
    """A judgement as the bundle holds it: ``{code, level, params, text_en, text_zh}`` (from a
    dict or an object with those attributes, or ``severity`` and ``en``)."""
    get = (j.get if isinstance(j, dict) else (lambda k, d=None: getattr(j, k, d)))
    code = get("code") or "UNCLASSIFIED"
    params = get("params") or {}
    text_en = get("text_en") or get("en") or get("text") or ""
    text_zh = get("text_zh") or get("zh")
    if not text_zh:
        rendered = _call(_zh(), ("render",), j)
        text_zh = rendered if isinstance(rendered, str) and rendered else (
            f"{text_en}{UNTRANSLATED_ZH}" if text_en else code)
    out = {"code": str(code), "level": _level(get("level") or get("severity")),
           "params": plain(params), "text_en": str(text_en), "text_zh": str(text_zh)}
    source = get("source")
    if source:
        out["source"] = str(source)
    return out


def species_judgements(module, species, result, species_dict: dict | None = None,
                       summary: dict | None = None) -> list[dict]:
    """The judgements of one species (:func:`lcmsdeconv.judgements.species_judgements` with the
    Species and the ProcessResult), as dicts; none where the module is missing."""
    if module is None:
        return []
    fn = getattr(module, "species_judgements", None)
    if callable(fn):
        return [judgement_dict(j) for j in (fn(species, result) or ())]
    fn = getattr(module, "classify_species", None)
    if callable(fn):
        return [judgement_dict(j) for j in (fn(species_dict or {}, summary or {}) or ())]
    return []


def run_judgements(module, result, summary: dict | None = None) -> list[dict]:
    """The run-level judgements (:func:`lcmsdeconv.judgements.run_judgements`); none where the
    module is missing."""
    if module is None:
        return []
    fn = getattr(module, "run_judgements", None)
    if callable(fn):
        return [judgement_dict(j) for j in (fn(result) or ())]
    fn = getattr(module, "classify_run", None)
    if callable(fn):
        return [judgement_dict(j) for j in (fn(summary or {}) or ())]
    return []


def _failed(exc: Exception) -> dict:
    return judgement_dict({"code": "JUDGEMENT_FAILED", "level": "info",
                           "text_en": f"the notes could not be read: {exc}",
                           "text_zh": f"无法生成判断说明：{exc}"})


# ------------------------------------------------------------------ rows
def basis_rows(result, merged: bool) -> list[dict]:
    """The species table's rows on one basis (``merged``: all forms primary), as
    :func:`lcmsdeconv.process.set_primary_basis` followed by
    :func:`lcmsdeconv.tables.species_rows` give them, without changing ``result``."""
    from ..tables import species_rows

    if bool(merged) == bool(getattr(result, "adduct_forms_merged", False)):
        return species_rows(result, bool(merged))
    rows = []
    for r in result.impurities:
        if "percent_merged" in r and "percent_base" in r:
            r = dict(r, percent=r["percent_merged"] if merged else r["percent_base"])
        rows.append(r)
    view = SimpleNamespace(impurities=rows, species=result.species,
                           adduct_forms=result.adduct_forms, adduct_forms_merged=bool(merged))
    return species_rows(view, bool(merged))


class _OnBasis:
    """``result`` read on the other amount basis: its table rows those of :func:`basis_rows`
    and ``adduct_forms_merged`` that basis', everything else the result's own (what the
    judgements read of a basis; nothing is changed)."""

    def __init__(self, result, merged: bool, rows: list[dict]):
        self._result = result
        self.adduct_forms_merged = bool(merged)
        self.impurities = rows

    def __getattr__(self, name):
        return getattr(self._result, name)


def code_levels(judgements: list[dict]) -> dict[str, str]:
    """``{code: level}`` of a species' judgements: each code once, in the order of its first
    judgement, at the highest level any of its judgements has."""
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    out: dict[str, str] = {}
    for j in judgements:
        code, level = j["code"], _level(j.get("level"))
        if code not in out or rank[level] > rank[out[code]]:
            out[code] = level
    return out


def basis_levels(module, result, merged: bool, rows: list[dict],
                 processed: dict[int, dict[str, str]]) -> dict[int, dict[str, str]]:
    """The judgement codes of each species on one amount basis (``merged``) with their levels
    (:func:`code_levels`): those of the processed basis (``processed``) where it is that basis,
    else the judgements read again with the result seen on that basis (:class:`_OnBasis`), so a
    code that depends on the basis (FORMS_NOT_MERGED) holds for it, at the level it has there."""
    if module is None or bool(merged) == bool(getattr(result, "adduct_forms_merged", False)):
        return processed
    view = _OnBasis(result, merged, rows)
    out: dict[int, dict[str, str]] = {}
    for sp in result.species:
        try:
            js = species_judgements(module, sp, view)
        except Exception:  # as the processed basis read it
            out[int(sp.id)] = dict(processed.get(int(sp.id), {}))
            continue
        out[int(sp.id)] = code_levels(js)
    return out


def basis_codes(module, result, merged: bool, rows: list[dict],
                processed: dict[int, list[str]]) -> dict[int, list[str]]:
    """The judgement codes of each species on one amount basis (``merged``): those of the
    processed basis (``processed``) where it is that basis, else the codes of
    :func:`basis_levels`."""
    if module is None or bool(merged) == bool(getattr(result, "adduct_forms_merged", False)):
        return processed
    known = {sid: dict.fromkeys(codes, "info") for sid, codes in processed.items()}
    return {sid: list(levels)
            for sid, levels in basis_levels(module, result, merged, rows, known).items()}


def _table_rows(rows: list[dict], levels: dict[int, dict[str, str]]) -> list[dict]:
    """The table rows as the bundle holds them: each with its ``species_id``, ``form_row``
    (``parent_id`` on a form row), and its species' ``judgement_codes`` and
    ``judgement_levels`` ({code: level}) on the rows' basis."""
    out = []
    parent = None
    for r in rows:
        r = plain(r)
        form = bool(r.get("form_row"))
        sid = r.get("id")
        if not form:
            parent = sid
        r["species_id"] = sid if isinstance(sid, int) else None
        r["form_row"] = form
        if form:
            r["parent_id"] = parent
        own = dict(levels.get(sid, {})) if isinstance(sid, int) else {}
        r["judgement_codes"] = list(own)
        r["judgement_levels"] = own
        out.append(r)
    return out


# ------------------------------------------------------------------ species
def _species_entry(sp, row: dict | None, view: dict | None, judgements: list[dict],
                   result=None) -> dict:
    from ..views import species_bounds

    bounds = species_bounds(result, sp) if np.size(sp.time) else None
    start, end = (bounds["rt_start"], bounds["rt_end"]) if bounds else (None, None)
    total = sp.total_intensity
    fractions = sp.adduct_fractions()
    return plain({
        "id": int(sp.id), "name": sp.name, "mass": sp.mass, "mass_type": sp.mass_type,
        "mass_mono": sp.mass_mono, "mass_average": sp.mass_average,
        "mass_mono_reason": sp.mass_mono_reason, "polarity": int(sp.polarity),
        "compound_class": sp.compound_class, "rt_apex": sp.rt_apex,
        "rt_start": start, "rt_end": end,
        "rt_bounds_source": bounds["source"] if bounds else None,
        "band": bounds["band"] if bounds else None,
        "trace_span": bounds["trace_span"] if bounds else None,
        "area": row.get("area") if row else sp.base_intensity,
        "area_all_forms": row.get("area_all_forms") if row else total,
        "percent": row.get("percent") if row else None,
        "percent_base": row.get("percent_base") if row else None,
        "percent_merged": row.get("percent_merged") if row else None,
        "in_table": row is not None,
        "charges_listed": sp.listed_charges(), "charges_unconfirmed": sp.unconfirmed_charges(),
        "unconfirmed_charge_share": sp.unconfirmed_charge_share(),
        "charge_check": sp.charge_check_dict(),
        "charge_check_text": row.get("charge_check") if row else None,
        "flags": list(sp.flags), "annotations": list(sp.annotations),
        "adducts": {k: v * total for k, v in fractions.items()},
        "adduct_fractions": fractions,
        "adduct_form_of": sp.adduct_form_of, "adduct_form": sp.adduct_form,
        # the ion that carried its charges, where it is not the proton (its m/z: M / z + ion)
        **({"charge_carrier": sp.charge_carrier}
           if getattr(sp, "charge_carrier", "H") not in (None, "", "H") else {}),
        "judgements": judgements, "view": view})


# ------------------------------------------------------------------ peak tables
def peak_tables(result) -> list[dict]:
    """The UV and TIC peak tables: each ``{name, kind, columns, rows}``, the purity signal's
    with its scoped reading's columns where the method scopes the UV purity (as the desktop
    application shows it)."""
    from ..tables import PEAK_COLUMNS, purity_peak_rows

    pur = result.purity or {}
    out = []
    for name, table in result.peak_tables.items():
        ch = result.chromatograms.get(name)
        kind = ch.kind if ch is not None else ("tic" if name.startswith("TIC") else "other")
        if kind not in ("uv", "tic"):
            continue
        scoped = bool(pur.get("scope")) and name == pur.get("signal")
        if scoped:
            from ..report.html import READING_NAMES

            reading = pur["scope"].get("primary") or "all"
            cols = PEAK_COLUMNS + [("reading_pct", f"% ({READING_NAMES.get(reading, reading)})"),
                                   ("counted", "Counted"), ("note", "Note")]
            rows = purity_peak_rows(result, table, reading)
        else:
            cols = list(PEAK_COLUMNS)
            rows = [p.to_dict() for p in table.peaks]
        out.append({"name": name, "kind": kind, "signal": table.signal,
                    "area_unit": table.area_unit,
                    "columns": peak_columns(cols, table.area_unit),
                    "rows": plain(rows), **({"reading": reading} if scoped else {})})
    return out


# ------------------------------------------------------------------ chromatograms
def bundle_chromatograms(result, run, max_points: int | None = None) -> list[dict]:
    """The run's traces (:func:`lcmsdeconv.views.run_chromatograms`; the UV as processing read
    it; ``tic:<polarity>`` the TIC of every ion), decimated, as plain lists; then, where the
    method leaves ions out of the TIC (``regions.tic_exclude``), each polarity's TIC with them
    left out (:func:`lcmsdeconv.chrom.tic.excluded_chromatograms`: key
    ``tic_excluded:<polarity>``, kind "tic", ``name`` and ``name_zh``, ``excluded`` true and
    ``tic_exclude`` {windows, removed_share}), the trace the TIC peak tables were integrated on,
    decimated alike. A polarity none of whose entries apply (no m/z window: the list holds only
    the other polarity's ions) has no such trace, since its TIC is the TIC of every ion. Each
    trace's ``n_points`` is its length before decimation."""
    from ..chrom.tic import excluded_chromatograms
    from ..views import MAX_CHROM_POINTS, decimate, run_chromatograms

    max_points = MAX_CHROM_POINTS if max_points is None else max_points
    uv = {k: c for k, c in result.chromatograms.items() if c.kind == "uv"}
    out = []
    for ch in run_chromatograms(run, uv):
        t, y = decimate(ch["t"], ch["y"], max_points)
        out.append({**{k: ch[k] for k in ("key", "name", "kind", "unit", "polarity")},
                    "t": plain(t), "y": plain(y), "n_points": int(np.size(ch["t"])),
                    **({"attached": True} if ch.get("attached") else {})})
    for ch in excluded_chromatograms(result):
        if not leaves_ions_out(ch.get("tic_exclude")):
            continue
        t, y = decimate(ch["t"], ch["y"], max_points)
        out.append({**{k: ch[k] for k in ("key", "name", "kind", "unit", "polarity")},
                    "t": plain(t), "y": plain(y), "n_points": int(np.size(ch["t"])),
                    "name_zh": str(ch.get("name_zh") or ch["name"]), "excluded": True,
                    "tic_exclude": plain(ch.get("tic_exclude") or {})})
    return out


def leaves_ions_out(info) -> bool:
    """Whether a polarity's record of ions left out of its TIC (``{windows, removed_share}``)
    has any m/z window; a record without a window count is taken to have some (as the report
    figures take it: :func:`lcmsdeconv.report.figures.excluded_tic`)."""
    n = info.get("windows") if isinstance(info, dict) else None
    return not isinstance(n, (int, float)) or n > 0


def tic_exclude_info(result) -> dict | None:
    """The ions the method left out of the TIC, as ``results.json`` records them
    (``result.tic_exclude``: the checked ``entries`` and, by polarity processed, "+" or "-", the
    number of merged ``windows`` and the ``removed_share`` of the ion current), each polarity
    with its merged m/z windows ``mz_windows`` ``[{lo, hi}]`` (both ends included;
    :func:`lcmsdeconv.chrom.tic.windows_json`, the windows the page's ``LCMSTic.windows``
    computes from the same entries). None where the method leaves no ion out."""
    rec = getattr(result, "tic_exclude", None)
    if not rec:
        return None
    from ..chrom.tic import windows_json

    out = plain(rec)
    entries = rec.get("entries") or []
    for sign, info in (out.get("polarities") or {}).items():
        if isinstance(info, dict):
            info["mz_windows"] = plain(windows_json(entries, -1 if sign == "-" else 1))
    return out


# ------------------------------------------------------------------ the bundle
def run_info_from(run, path: str | None = None) -> dict:
    """A RunInfo for ``run`` where the session gives none (:func:`lcmsdeconv.web.api.run_info`)."""
    from .api import run_info

    return run_info(run, path)


def build_bundle(result, run, run_info: dict | None = None, method_yaml: str | None = None,
                 timings: dict | None = None, uv_delay: dict | None = None,
                 with_views: bool = True) -> dict:
    """The bundle of ``result`` (see the module text). ``run`` is the run as processing read it
    (aliased, the polarities of untagged scans stated, the lock-mass correction applied);
    ``run_info`` the RunInfo of the run opened (made from ``run`` where not given);
    ``method_yaml`` the effective method (``result.method.to_yaml()`` where not given);
    ``timings`` added to the result's own; ``uv_delay`` the delay to draw UV traces with
    (:func:`lcmsdeconv.views.display_uv_delay` where not given)."""
    import json

    from ..tables import species_columns
    from ..views import display_uv_delay, species_views

    clock = {}
    t0 = time.perf_counter()
    files = native_files(result)
    clock["bundle_files_s"] = time.perf_counter() - t0
    summary = json.loads(files["results.json"])

    t0 = time.perf_counter()
    module = _judgements_module()
    rows_by_id = {r.get("id"): r for r in result.impurities}
    species_by_id = {s.get("id"): s for s in summary.get("species", [])}
    judged: dict[int, list[dict]] = {}
    for sp in result.species:
        sd = species_by_id.get(sp.id, {})
        try:
            judged[int(sp.id)] = species_judgements(module, sp, result, sd, summary)
        except Exception as exc:  # a judgement that fails is shown, never fails the bundle
            judged[int(sp.id)] = [_failed(exc)]
    try:
        run_level = run_judgements(module, result, summary)
    except Exception as exc:
        run_level = [_failed(exc)]
    clock["bundle_judgements_s"] = time.perf_counter() - t0
    levels = {sid: code_levels(js) for sid, js in judged.items()}

    t0 = time.perf_counter()
    uv_delay = uv_delay if uv_delay is not None else display_uv_delay(result, run)
    views = species_views(result, run, uv_delay=uv_delay) if with_views else {}
    clock["bundle_views_s"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    merged = bool(getattr(result, "adduct_forms_merged", False))
    rows_by_basis = {}
    columns_by_basis = {}
    for name, flag in (("base", False), ("merged", True)):
        rows = basis_rows(result, flag)
        t1 = time.perf_counter()
        on_basis = basis_levels(module, result, flag, rows, levels)
        clock["bundle_judgements_s"] += time.perf_counter() - t1
        rows_by_basis[name] = _table_rows(rows, on_basis)
        columns_by_basis[name] = _columns(species_columns(result.impurities, flag))
    primary = "merged" if merged else "base"
    species = {str(int(sp.id)): _species_entry(sp, rows_by_id.get(sp.id), views.get(int(sp.id)),
                                               judged.get(int(sp.id), []), result)
               for sp in result.species}
    chroms = bundle_chromatograms(result, run)
    tables = peak_tables(result)
    clock["bundle_tables_s"] = time.perf_counter() - t0

    warnings = [str(w) for w in result.warnings]
    bundle = {
        "schema": SCHEMA,
        "run": plain(run_info) if run_info is not None else run_info_from(run),
        "method": {"name": result.method.name,
                   "yaml": method_yaml if method_yaml is not None else result.method.to_yaml()},
        "software": plain(summary.get("software") or {}),
        "merged": merged,
        "columns": columns_by_basis[primary],
        "rows": rows_by_basis[primary],
        "rows_by_basis": rows_by_basis,
        "columns_by_basis": columns_by_basis,
        "species": species,
        "species_order": [int(sp.id) for sp in result.species],
        "chromatograms": chroms,
        "peak_tables": tables,
        "run_judgements": run_level,
        "warnings": warnings,
        "warnings_zh": [warning_zh(w) for w in warnings],
        "uv_delay": plain(uv_delay),
        "lock_mass": plain(getattr(result, "lock_mass", None)),
        "judgements_available": module is not None,
        # species[id].judgements and run_judgements: read on the basis processed; each
        # rows_by_basis row's judgement_codes and judgement_levels: on its own basis
        "judgements_basis": primary,
        "files": files,
        "timings": plain({**(result.timings or {}), **(timings or {}), **clock}),
    }
    excluded = tic_exclude_info(result)
    if excluded is not None:  # only where ions are left out: otherwise no key at all
        bundle["tic_exclude"] = excluded
    coverage = getattr(result, "spectrum_coverage", None)
    if coverage is not None:  # only where it was measured (deconvolution.coverage)
        bundle["spectrum_coverage"] = plain(coverage)
    polymer = getattr(result, "polymer", None)
    if polymer is not None:  # only where series were found (features/polymer.py)
        bundle["polymer"] = plain(polymer)
    return bundle

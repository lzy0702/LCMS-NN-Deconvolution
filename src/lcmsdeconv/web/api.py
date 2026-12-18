"""The browser front end's session: read a run, process it as ``lcmsdeconv process`` does, and
hand back plain data (dicts and lists; numpy arrays only in :meth:`Session.viewstore`).

The page's Python worker calls one :class:`Session`; pytest drives it natively. Processing goes
the command line's way, in its order (``lcmsdeconv.cli.process``): the method is loaded from its
file, the settings changed on the page are written into it, the analysis window set, a UV blank
read, the run read with its UV CSV, run and method aliased together, then
:func:`lcmsdeconv.process.process_run` with the polarity statement and the merge and split
switches, and the outputs written by :func:`lcmsdeconv.io.results.write_outputs`. The default
engine is the command line's default.

Errors are raised as :class:`WebError` (``code``, ``message``, ``message_zh``, ``detail``);
:func:`error_info` gives any exception in that shape (codes E_INPUT, E_POLARITY, E_METHOD,
E_READ, E_MEM, E_PY).
"""

from __future__ import annotations

import hashlib
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable

#: the bundled methods' names in Chinese (the method files' own description is kept beside)
METHOD_TITLES_ZH = {
    "hilic_glycan": "HILIC 正离子 ESI：释放的聚糖与糖肽",
    "iprp_neg_long_rna": "离子对 LC（反相或 HILIC）负离子 ESI：长链 RNA（向导 RNA、mRNA 片段，5–50 kDa，电荷 5–60）",
    "iprp_neg_oligo": "离子对反相（TEA/HFIP）负离子 ESI-ToF：寡核苷酸",
    "orbitrap_iprp_neg_oligo": "离子对 LC（反相或 HILIC）负离子 Orbitrap 140k：寡核苷酸及其偶联物",
    "orbitrap_rna_digest_map": "RNA 酶切图谱：离子对 LC 负离子 Orbitrap 140k，固定保留时间窗口",
    "orbitrap_topdown": "Orbitrap 或 FT-ICR：同位素分辨的完整蛋白",
    "polymer_nh4_pos": "反相或 SEC 正离子 ESI，铵盐流动相：以 NH4+ 携带电荷的聚合物（PEG、泊洛沙姆、聚山梨酯）",
    "polymer_pos": "反相或 SEC 正离子 ESI：合成聚合物（PEG 等）",
    "qtof_rplc_pos_peptide": "反相 LC 正离子 Q-TOF（全谱 profile）：合成多肽及其杂质",
    "rda_iprp_neg_oligo": "离子对反相（三丙胺/HFIP）负离子 Waters RDa ToF（锁定质量）：寡核苷酸及其偶联物",
    "rplc_pos_protein": "反相 LC 正离子 ESI-ToF：完整蛋白或多肽",
    "sec_native": "体积排阻 LC 天然态 ESI：蛋白复合物与聚集体",
    "small_molecule_switching": "反相 LC 正负极性切换：小分子",
}

#: the switches of ``lcmsdeconv process`` that the settings send among the method's keys
CLI_KEYS = ("cli.merge_adduct_forms", "cli.split_isobaric_forms", "cli.rt_window",
            "cli.assume_polarity")


# ------------------------------------------------------------------ errors
class WebError(Exception):
    """An error the page shows: ``code`` (E_INPUT, E_POLARITY, E_METHOD, E_READ, E_MEM, E_PY),
    the English ``message``, the Chinese ``message_zh`` and a ``detail`` (a traceback, the
    run's polarity tags, ...)."""

    def __init__(self, code: str, message: str, message_zh: str, detail: Any = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.message_zh = message_zh
        self.detail = detail

    def to_dict(self) -> dict:
        from .bundle import plain

        return {"code": self.code, "message": self.message, "message_zh": self.message_zh,
                "detail": plain(self.detail)}


def error_info(exc: BaseException) -> dict:
    """``exc`` as the page shows an error: ``{code, message, message_zh, detail}``."""
    from ..core.method import PolaritySettingError
    from ..core.polarity import PolarityError

    if isinstance(exc, WebError):
        return exc.to_dict()
    if isinstance(exc, PolaritySettingError):  # a method file's polarity setting refused
        return WebError("E_METHOD", str(exc),
                        f"方法文件的极性设置（acquisition.polarity / assume_polarity）无法使用：{exc}",
                        traceback.format_exc()).to_dict()
    if isinstance(exc, PolarityError):
        detail = {k: getattr(exc, k, None) for k in ("tags", "remedy", "remedies",
                                                     "waters_function", "structure")}
        return WebError("E_POLARITY", str(exc),
                        "无法按当前极性设置处理本运行：部分扫描未标注极性、所述极性与文件矛盾，"
                        "或方法的极性在运行中没有扫描。请在「极性」中说明未标注扫描的极性"
                        "（正、负或按切换周期）或换用合适的方法。", detail).to_dict()
    if isinstance(exc, MemoryError):
        return WebError("E_MEM", str(exc) or "out of memory",
                        "内存不足：请关闭其他标签页，或用「分析时间窗」只处理运行的一部分。",
                        traceback.format_exc()).to_dict()
    return WebError("E_PY", f"{type(exc).__name__}: {exc}",
                    f"处理出错（{type(exc).__name__}）：{exc}",
                    "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
                    ).to_dict()


# ------------------------------------------------------------------ helpers
def parse_aliases(text):
    """Name aliases from the page: an alias file's text or typed lines (one OLD=NEW per line,
    blank lines and lines starting with '#' skipped), or a list of "OLD=NEW" texts."""
    from ..aliases import AliasError, Aliases

    if not text:
        return Aliases()
    if isinstance(text, str):
        lines = [ln.strip() for ln in text.lstrip("﻿").splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith("#")]
    else:
        lines = [str(x) for x in text]
    try:
        return Aliases.parse(lines, source="alias")
    except AliasError as exc:
        raise WebError("E_INPUT", str(exc), f"名称别名无法使用：{exc}") from exc


#: files up to this size are hashed whole; larger ones by their size, head and tail
FINGERPRINT_FULL_BYTES = 64 << 20
#: the bytes read from each end of a larger file
FINGERPRINT_PART_BYTES = 8 << 20


def file_fingerprint(path, chunk: int = 1 << 22) -> dict:
    """``{size, sha256, basis}`` of a file (what a review file records of its run): the SHA-256
    of the whole file (``basis`` "full") up to :data:`FINGERPRINT_FULL_BYTES`, else of its size
    and its first and last :data:`FINGERPRINT_PART_BYTES` ("head_tail": reading a large file
    again in the page takes long)."""
    import os

    size = os.path.getsize(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if size <= FINGERPRINT_FULL_BYTES:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
            return {"size": size, "sha256": h.hexdigest(), "basis": "full"}
        h.update(str(size).encode("ascii"))
        h.update(f.read(FINGERPRINT_PART_BYTES))
        f.seek(size - FINGERPRINT_PART_BYTES)
        h.update(f.read(FINGERPRINT_PART_BYTES))
    return {"size": size, "sha256": h.hexdigest(), "basis": "head_tail"}


def run_info(run, path=None, fingerprint: dict | None = None, aliases=None,
             stated: str | None = None, notes: list[str] | None = None) -> dict:
    """The RunInfo of a run read: ``{name, file, n_scans, rt_range, mz_range, polarities,
    ms_levels, chromatograms, waters_functions?, estimated_mb, notes_zh, fingerprint,
    polarity_tags, polarity_stated, scan_kind}`` (names aliased where ``aliases`` are given).
    ``run`` is the run as shown: where a polarity is ``stated`` for its untagged scans and
    given to them (:func:`stated_run`), they carry it, and ``polarities`` and the TIC/BPC keys
    follow it; ``polarity_tags`` count the file's own tags. ``notes`` are added to
    ``notes_zh``."""
    import numpy as np

    from ..views import chromatogram_key
    from .bundle import plain

    shown = aliases.apply if aliases else (lambda x: x)
    spectra = run.spectra
    rts = [s.rt for s in spectra]
    mz_lo = [float(s.mz[0]) for s in spectra if s.mz.size]
    mz_hi = [float(s.mz[-1]) for s in spectra if s.mz.size]
    points = int(sum(s.mz.size for s in spectra))
    chroms = []
    for pol in run.polarities:
        for kind in ("tic", "bpc"):
            chroms.append({"key": chromatogram_key(kind, "", pol),
                           "name": f"{kind.upper()}{'+' if pol > 0 else '-'}", "kind": kind,
                           "unit": "counts", "polarity": int(pol)})
    for name, ch in run.chromatograms.items():
        kind = "uv" if ch.kind == "uv" else "other"
        chroms.append({"key": chromatogram_key(kind, name), "name": name, "kind": kind,
                       "unit": ch.unit, "polarity": None, "source_kind": ch.kind,
                       # the UV file attached to the run: the UV processing integrates
                       **({"attached": True} if kind == "uv" and ch.meta.get("attached")
                          else {})})
    tags = run.polarity_tags()
    notes_in = list(notes or [])
    notes = []
    if not spectra:
        notes.append("文件中没有 MS1 扫描" + ("，只能积分 UV 谱图。" if run.uv_traces() else "。"))
    given = bool(stated)
    if tags["untagged"] and given:
        notes.append(f"{tags['untagged']} 个 MS 扫描未标注极性，已按所述极性读取："
                     f"{STATED_ZH.get(stated, stated)}。")
    elif tags["untagged"]:
        notes.append(f"{tags['untagged']} 个 MS 扫描未标注极性：处理前需在「极性」中说明"
                     "（正、负或按切换周期）。")
    notes.extend(notes_in)
    if len(run.polarities) > 1:
        notes.append("正负极性切换采集。")
    meta = run.meta or {}
    info = {}
    if "waters_functions" in meta:
        counts = meta["waters_functions"]
        info["waters_functions"] = [{"function": int(k), "ms1_scans": int(v),
                                     "read": int(k) == int(meta.get("function", -1))}
                                    for k, v in counts.items()]
        notes.append(f"Waters 数据：读取功能 {meta.get('function')}（各功能 MS1 扫描数："
                     + "，".join(f"{k}: {v}" for k, v in counts.items()) + "）。")
    if meta.get("lockspray"):
        notes.append(f"保留了 {len(meta['lockspray'])} 个锁定质量（lockspray）扫描，"
                     "供方法的 acquisition.lock_mass_mz 校正使用。")
    if not run.uv_traces():
        notes.append("文件中没有 UV 谱图；如有单独导出的 UV，可另选 UV CSV 文件。")
    profile = bool(spectra) and all(s.is_profile is not False for s in spectra)
    if spectra and not profile:
        notes.append("质谱为棒图（centroid）：电荷态的同位素峰检验需要 profile 谱图，将不进行。")
    # the run's arrays, their copy for the views and the processing's working copies
    estimated_mb = round(points * 12 * 3 / 1e6 + len(spectra) * 0.002, 1)
    return plain({
        "name": run.name,
        "file": shown(Path(path).name) if path else run.name,
        "n_scans": len(spectra),
        "n_points": points,
        "rt_range": [min(rts), max(rts)] if rts else None,
        "mz_range": [min(mz_lo), max(mz_hi)] if mz_lo else None,
        "polarities": [int(p) for p in run.polarities],
        "polarity_tags": tags,
        "polarity_stated": (stated if given and tags["untagged"] else None),
        "ms_levels": sorted({int(s.ms_level) for s in spectra}) or [1],
        "scan_kind": "profile" if profile else "centroid",
        "chromatograms": chroms,
        **info,
        "estimated_mb": estimated_mb,
        "notes_zh": notes,
        "fingerprint": fingerprint,
        "uv_traces": [c.name for c in run.uv_traces()],
        "median_scan_points": int(np.median([s.mz.size for s in spectra])) if spectra else 0,
    })


def _method_from_text(text: str):
    """A method from a method file's text, read as ``--method FILE`` reads it (the file's own
    notes kept: ``load_warnings``). A bundled method's name is also taken; a single word that
    names none is refused, as ``--method`` refuses it ("Method not found"), and so is a text
    whose top level is not a mapping of settings. An empty text is the default method (the
    command line without ``--method``)."""
    import yaml

    from ..core.method import Method, PolaritySettingError, bundled_methods

    text = text or ""
    name = text.strip()
    if name and "\n" not in name and ":" not in name:  # a name, as --method NAME
        try:
            return Method.load(name)
        except FileNotFoundError as exc:
            raise WebError("E_METHOD", f"Method not found: {name}",
                           f"找不到方法「{name}」：它不是内置方法的名称（"
                           + "、".join(bundled_methods()) + "），也不是方法文件的内容。",
                           str(exc)) from exc
        except PolaritySettingError:
            raise
        except Exception as exc:
            raise WebError("E_METHOD", f"method: {exc}", f"方法文件无法使用：{exc}",
                           traceback.format_exc()) from exc
    try:
        try:
            top = yaml.safe_load(text)
        except yaml.YAMLError:
            top = None  # the file's own reading below says what is wrong
        if top is not None and not isinstance(top, dict):
            raise WebError("E_METHOD", "the method file's top level must be a mapping of "
                           f"settings (key: value), not a {type(top).__name__}",
                           "方法文件的顶层须为设置项的映射（每行“键: 值”），"
                           f"而这里是{'列表' if isinstance(top, list) else '单个值'}。")
        with tempfile.TemporaryDirectory(prefix="lcmsdeconv-method-") as tmp:
            path = Path(tmp) / "method.yaml"
            path.write_text(text, encoding="utf-8")
            return Method.load(path)
    except (PolaritySettingError, WebError):
        raise
    except Exception as exc:  # YAML or a setting refused
        raise WebError("E_METHOD", f"method: {exc}", f"方法文件无法使用：{exc}",
                       traceback.format_exc()) from exc


#: a polarity statement in Chinese
STATED_ZH = {"positive": "正", "negative": "负", "cycle": "按切换周期"}


def stated_run(run, assume_polarity: str | None, source: str = "option"):
    """``(run, given, notes_zh)``: ``run`` with the polarity stated for its untagged scans
    given to them, as processing reads it (:func:`lcmsdeconv.core.polarity.select_polarities`;
    tagged scans keep their tags), the statement given (None where none was) and notes. The run
    itself where it has no untagged scans or nothing is stated, and also where the run's tags
    refuse the statement (a note says so: processing refuses it too)."""
    from ..core.polarity import PolarityError, select_polarities

    if not assume_polarity or not run.polarity_tags()["untagged"]:
        return run, None, []
    try:
        return select_polarities(run, "auto", assume_polarity, source).run, assume_polarity, []
    except PolarityError as exc:
        said = STATED_ZH.get(str(assume_polarity), str(assume_polarity))
        return run, None, [f"所述极性（{said}）不能用于本运行的未标注扫描，显示时仍按未标注"
                           f"扫描（记为正）：{exc}"]


def _settings_meta():
    """:mod:`lcmsdeconv.settings_meta` where it can be imported, else None."""
    try:
        from .. import settings_meta
    except ImportError:
        return None
    return settings_meta


def _settings_error(exc) -> WebError:
    """A settings refusal of :mod:`lcmsdeconv.settings_meta` as the page shows it."""
    return WebError("E_METHOD", getattr(exc, "message_en", str(exc)),
                    getattr(exc, "message_zh", str(exc)),
                    {"errors": list(getattr(exc, "errors", None) or [])})


def apply_overrides(method, overrides: dict | None):
    """``method`` with the settings ``overrides`` ({"dotted.path": value}) written into its
    file content (:meth:`Method.to_dict`) and read back (:meth:`Method.from_dict`), as an edited
    method file would be; ``method`` itself is not changed. Each value is checked against its
    settings row (:func:`lcmsdeconv.settings_meta.method_with_overrides`, where that module is
    present); a key that names no setting is refused. Where there is nothing to change,
    ``method`` itself."""
    from ..core.method import Method

    if not overrides:
        return method
    meta = _settings_meta()
    if meta is not None:
        try:
            return meta.method_with_overrides(method, dict(overrides))
        except meta.SettingsError as exc:
            raise _settings_error(exc) from exc
    d = method.to_dict()
    for key, value in overrides.items():
        parts = str(key).split(".")
        node = d
        for p in parts[:-1]:
            if not isinstance(node, dict) or p not in node:
                raise WebError("E_METHOD", f"no setting {key}", f"方法中没有设置项 {key}")
            node = node[p]
        if not isinstance(node, dict) or parts[-1] not in node:
            raise WebError("E_METHOD", f"no setting {key}", f"方法中没有设置项 {key}")
        node[parts[-1]] = value
    try:
        new = Method.from_dict(d)
    except Exception as exc:
        raise WebError("E_METHOD", f"settings: {exc}", f"设置无法使用：{exc}",
                       traceback.format_exc()) from exc
    # what the file said of itself stays: the version that wrote it, its migration notes
    new.written_by = method.written_by
    new.load_warnings = list(getattr(method, "load_warnings", None) or ())
    return new


def _switch(value):
    """A run switch sent by the page: None, or true/false (also as text)."""
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("", "none", "null"):
        return None
    if text in ("true", "1", "yes", "on"):
        return True
    if text in ("false", "0", "no", "off"):
        return False
    raise WebError("E_INPUT", f"switch must be true or false, not {value!r}",
                   f"开关须为开或关（true / false），收到 {value!r}")


def cli_switches(cli: dict) -> dict:
    """The ``cli.*`` keys among the settings as ``process_run``'s arguments
    (``merge_adduct_forms``, ``split_isobaric_forms``, ``rt_window``, ``assume_polarity``; None:
    the method's), checked by :func:`lcmsdeconv.settings_meta.cli_options` where present."""
    meta = _settings_meta()
    if meta is not None:
        try:
            out = meta.cli_options(cli)
        except meta.SettingsError as exc:
            raise _settings_error(exc) from exc
        rt = out.get("rt_window")
        return {"merge_adduct_forms": out.get("merge_adduct_forms"),
                "split_isobaric_forms": out.get("split_isobaric_forms"),
                "rt_window": None if rt is None else list(rt),
                "assume_polarity": out.get("assume_polarity") or None}
    assume = cli.get("cli.assume_polarity")
    return {"merge_adduct_forms": _switch(cli.get("cli.merge_adduct_forms")),
            "split_isobaric_forms": _switch(cli.get("cli.split_isobaric_forms")),
            "rt_window": cli.get("cli.rt_window") or None,
            "assume_polarity": str(assume).lower() if assume else None}


def _safe_name(name: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if (c in bad or ord(c) < 32) else c for c in str(name)).strip(" .")
    return out or "run"


def _window_end(value):
    if value is None:
        return None
    if isinstance(value, str):
        if value.strip().lower() in ("none", "null", "open", ""):
            return None
        return float(value)
    return float(value)


# ------------------------------------------------------------------ the session
class Session:
    """One page's work: the run opened, the last result and its bundle."""

    def __init__(self):
        self._clear()

    def _clear(self) -> None:
        """No run, no result: what the session holds before a run is opened (and while one is
        being opened, so a failed open leaves nothing of the run before to process)."""
        self.path: str | None = None
        self.run = None  # as read, with its UV CSV; not aliased
        # aliased, the polarity stated for untagged scans given: what the page shows
        self.shown_run = None
        self.shown_stated: str | None = None  # the statement shown_run was made with
        self.aliases = None
        self.assume_polarity: str | None = None
        self.fingerprint: dict | None = None
        self.info: dict | None = None
        self.method = None
        self.result = None
        self.view_run = None  # as processing read it (polarities stated, lock mass corrected)
        self.bundle: dict | None = None
        self.timings: dict = {}

    def _show(self, stated: str | None, source: str = "option") -> None:
        """Make the run shown (``shown_run``, ``info``) with ``stated`` the polarity of its
        untagged scans (:func:`stated_run`)."""
        run, given, notes = stated_run(self.run, stated, source)
        self.shown_run = self.aliases.alias_run(run) if self.aliases else run
        self.shown_stated = stated
        read_s = (self.info or {}).get("read_s", round(self.timings.get("read_s", 0.0), 3))
        self.info = run_info(self.shown_run, self.path, fingerprint=self.fingerprint,
                             aliases=self.aliases, stated=given, notes=notes)
        self.info["read_s"] = read_s

    # -------------------------------------------------------------- methods and settings
    def methods(self) -> list[dict]:
        """The bundled methods: ``[{name, title, title_zh, description, yaml}]`` (the file's text,
        comments kept)."""
        from ..core.method import bundled_method_path, bundled_methods

        out = []
        for name in bundled_methods():
            path = bundled_method_path(name)
            text = path.read_text(encoding="utf-8") if path else ""
            try:
                import yaml

                desc = (yaml.safe_load(text) or {}).get("description", "") or ""
            except Exception:
                desc = ""
            desc = " ".join(str(desc).split())
            title_zh = METHOD_TITLES_ZH.get(name)
            try:  # the Chinese texts' own names for the bundled methods, where they have one
                from ..i18n.zh import title_zh as zh_title

                title_zh = zh_title(name, title_zh) or title_zh
            except Exception:
                pass
            out.append({"name": name, "title": desc or name,
                        "title_zh": title_zh or desc or name,
                        "description": desc, "yaml": text})
        return out

    def method_check(self, method_yaml: str) -> dict:
        """Whether a method file's text can be used: ``{ok, name, errors:[{message,
        message_zh}], warnings, yaml}`` (``yaml``: the method as it would be saved)."""
        try:
            m = _method_from_text(method_yaml)
        except Exception as exc:
            e = error_info(exc)
            return {"ok": False, "name": None,
                    "errors": [{"message": e["message"], "message_zh": e["message_zh"]}],
                    "warnings": [], "yaml": None}
        return {"ok": True, "name": m.name, "errors": [],
                "warnings": list(getattr(m, "load_warnings", None) or ()), "yaml": m.to_yaml()}

    def settings(self, method_yaml: str) -> list[dict]:
        """The settings rows of a method (:func:`lcmsdeconv.settings_meta.rows`); where that
        module is missing, every setting of the method file as a plain row."""
        from .bundle import plain

        method = _method_from_text(method_yaml)
        try:
            from .. import settings_meta
        except ImportError:
            return plain(_plain_settings(method))
        return plain(settings_meta.rows(method))

    # -------------------------------------------------------------- charge readers
    def charge_readers(self) -> dict:
        """The charge readers the settings list offers (``deconvolution.model``'s choices) and
        the comb versions with their dates and summaries:
        ``{"choices": [...], "combs": [{model, version, date, summary_zh, builtin}],
        "latest": "v2", "listed": 4}``."""
        from .. import settings_meta
        from ..deconv import comb_versions as cv
        from .bundle import plain

        combs = []
        for name in cv.names():
            prof = cv.profile(name)
            combs.append({"model": name, "version": prof["version"], "date": prof.get("date"),
                          "summary_zh": prof.get("summary_zh", ""),
                          "builtin": prof["version"] in cv.BUILTIN})
        return plain({"choices": settings_meta.SPEC["deconvolution.model"]["choices_fn"](),
                      "combs": combs, "latest": cv.LATEST, "listed": cv.WEB_LISTED})

    def load_comb(self, text: str) -> dict:
        """Load a comb profile file (its JSON text) for this session; returns
        ``{"value": "comb@<version>", "label_zh", "profile"}``. A file of a later format or with
        settings this program does not know is refused."""
        from ..deconv import comb_versions as cv
        from .bundle import plain

        try:
            p = cv.register_text(text)
        except cv.CombProfileError as exc:
            raise WebError("E_INPUT", str(exc), exc.message_zh) from exc
        return plain({"value": p["model"], "label_zh": p["label_zh"], "profile": p})

    def comb_profile_file(self, model: str | None = None) -> dict:
        """A comb version's profile file to save: ``{"filename", "mime", "bytes"}`` (the latest
        for an empty ``model``)."""
        from ..deconv import comb_versions as cv

        try:
            version = cv.profile(model)["version"]
            text = cv.profile_json(version)
        except cv.CombProfileError as exc:
            raise WebError("E_INPUT", str(exc), exc.message_zh) from exc
        return {"filename": f"lcmsdeconv_comb_{version}.json", "mime": "application/json",
                "bytes": text.encode("utf-8")}

    def check_network(self, name: str, info_text: str) -> dict:
        """A network file's name and its sidecar's text checked before the page opens the
        network (:func:`lcmsdeconv.web.networks.check_sidecar`)."""
        from . import networks

        return networks.check_sidecar(name, info_text)

    def add_network(self, name: str, info: dict, sha256: str | None = None,
                    file: str | None = None) -> dict:
        """Make a network the page has loaded, checked and dry-run available for this session;
        returns its settings choice."""
        import json

        from . import networks

        checked = networks.check_sidecar(name, json.dumps(info))
        return networks.add_loaded(checked["name"], checked["info"], sha256, file)

    # -------------------------------------------------------------- the run
    def open_run(self, path, uv_csv=None, aliases=None, assume_polarity=None) -> dict:
        """Read a run (mzML, mzMLb; Thermo .raw where the reader is installed) as ``process``
        reads it, with a UV trace from ``uv_csv`` (two-column CSV/TXT), and the name aliases
        (:func:`parse_aliases`). Returns its RunInfo; the scans stay in the session for
        :meth:`viewstore` and :meth:`process`. ``assume_polarity`` (positive, negative,
        cycle) is the polarity of the scans the file gives no polarity tag: the run is shown
        with it (RunInfo, :meth:`viewstore`) and processed with it unless :meth:`process` is
        told otherwise. Nothing of a run opened before stays, also where this one fails."""
        t0 = time.perf_counter()
        self._clear()
        aliases = parse_aliases(aliases)
        assume = str(assume_polarity).strip().lower() if assume_polarity else None
        if assume not in (None, "positive", "negative", "cycle"):
            raise WebError("E_INPUT", f"assume_polarity {assume_polarity!r}",
                           "极性说明只能是 positive、negative 或 cycle")
        path = str(path)
        try:
            if path.lower().endswith(".raw"):
                from ..io.thermo import read_thermo_raw

                run = read_thermo_raw(path)
            else:
                from ..io.mzml import read_mzml

                # the MS2 and higher scans are read with the MS1 ones (the method decides at
                # processing time whether they are linked to the species: ms2.read)
                run = read_mzml(path, with_ms2=True)
        except MemoryError:
            raise
        except Exception as exc:
            shown = aliases.apply(str(exc)) if aliases else str(exc)
            low = shown.lower()
            code = "E_INPUT" if ("blosc" in low or "filter" in low or "mzmlb" in low) else "E_READ"
            raise WebError(code, shown, f"无法读取运行文件：{shown}",
                           aliases.apply(traceback.format_exc()) if aliases
                           else traceback.format_exc()) from exc
        if uv_csv:  # the UV processing integrates, over the file's own (attach_uv_csv)
            try:
                from ..io.mzml import attach_uv_csv

                attach_uv_csv(run, uv_csv)
            except Exception as exc:
                raise WebError("E_READ", f"UV CSV: {exc}", f"无法读取 UV CSV 文件：{exc}",
                               traceback.format_exc()) from exc
        fp = None
        try:
            fp = file_fingerprint(path)
        except OSError:
            pass
        # the run read: only now does the session hold it
        self.path, self.run, self.aliases, self.assume_polarity = path, run, aliases, assume
        self.fingerprint = fp
        self.timings = {"read_s": time.perf_counter() - t0}
        self._show(assume)
        return self.info

    def viewstore(self) -> dict:
        """The run's scans and traces as arrays (:func:`lcmsdeconv.views.view_store`): ``rt``
        float64, ``pol`` int8, ``off`` uint32, ``mz`` float64, ``inten`` float32, ``prof``
        uint8 (1 for a scan read as a profile), ``kind`` and ``chrom`` (each trace's ``t`` and
        ``y`` float64). Before processing, the run opened
        (the polarity stated at :meth:`open_run` given to its untagged scans); once processed,
        the run as processing read it (the polarity it was processed with given to them, the
        lock-mass correction applied), as the bundle's views and traces are read from it.
        ``source`` says which ("opened" or "processed")."""
        from ..views import view_store

        self._need_run()
        if self.view_run is not None and self.result is not None:
            return {**view_store(self.view_run), "source": "processed"}
        return {**view_store(self.shown_run), "source": "opened"}

    def _need_run(self):
        if self.run is None:
            raise WebError("E_INPUT", "no run opened", "请先打开运行文件")

    # -------------------------------------------------------------- processing
    def process(self, method_yaml: str, overrides: dict | None = None,
                merge_adduct_forms: bool | None = None,
                split_isobaric_forms: bool | None = None, rt_window=None,
                progress: Callable[[str], Any] | None = None) -> dict:
        """Process the opened run as ``lcmsdeconv process`` does (see the module text) and
        return the bundle (:func:`lcmsdeconv.web.bundle.build_bundle`). ``overrides``: settings
        by dotted path into the method file ({"deconvolution.charge_range": [2, 60]}), the
        command line's switches as ``cli.*`` keys among them; ``merge_adduct_forms``
        (--merge-adduct-forms / --no-merge-adduct-forms), ``split_isobaric_forms`` (False:
        --no-isobaric-split; True: on, whatever the method sets), ``rt_window`` ([start, end]
        minutes, None for an open end: --rt-window). ``progress(text)`` receives processing's
        progress texts.

        Besides the keys every bundle has (see :mod:`lcmsdeconv.web.bundle`): ``uv_delay``
        ``{delay_min, delay_from, label_zh}``, the UV-to-MS delay the UV traces are drawn with
        (UV time - ``delay_min`` = MS time); ``tic_exclude`` only where the method leaves ions
        out of the TIC (:func:`lcmsdeconv.web.bundle.tic_exclude_info`), with each polarity's
        ``tic_excluded:<polarity>`` trace among the ``chromatograms``; and ``cli``, the switches
        processed with (``merge_adduct_forms``, ``split_isobaric_forms``, ``rt_window``,
        ``assume_polarity``, ``overrides``)."""
        from ..core.method import rt_window_setting
        from ..process import process_run
        from .bundle import build_bundle

        self._need_run()
        t_all = time.perf_counter()
        overrides = dict(overrides or {})
        cli = cli_switches({k: overrides.pop(k) for k in list(overrides) if k in CLI_KEYS})
        merge_adduct_forms = _switch(merge_adduct_forms)
        split_isobaric_forms = _switch(split_isobaric_forms)
        if merge_adduct_forms is None:
            merge_adduct_forms = cli["merge_adduct_forms"]
        if split_isobaric_forms is None:
            split_isobaric_forms = cli["split_isobaric_forms"]
        if rt_window is None:
            rt_window = cli["rt_window"]
        assume = cli["assume_polarity"] or self.assume_polarity

        meth = _method_from_text(method_yaml)
        meth = apply_overrides(meth, overrides)
        if rt_window is not None:
            try:
                ends = list(rt_window)
                if len(ends) != 2:
                    raise ValueError("give a start and an end")
                meth.regions.rt_window = rt_window_setting([_window_end(v) for v in ends])
            except (TypeError, ValueError) as exc:
                raise WebError("E_INPUT", f"rt_window: {exc}", f"分析时间窗无法使用：{exc}") from exc
        blank_path = getattr(meth.acquisition, "uv_blank", None)
        blank = None
        if blank_path:
            from ..io.mzml import read_uv_blank

            try:
                blank = read_uv_blank(blank_path)
            except Exception as exc:
                raise WebError("E_INPUT", f"UV blank {Path(str(blank_path)).name}: {exc}",
                               "方法设定了 UV 空白运行（acquisition.uv_blank），但无法读取该文件；"
                               "网页版请在设置中清除此项。", traceback.format_exc()) from exc
        aliases = self.aliases
        run = self.run
        if aliases:
            run, meth = aliases.alias_run(run), aliases.alias_method(meth, run)
            if blank is not None:
                blank = aliases.alias_run(blank)

        # the charge reader: the comb estimator, or a network the page packs
        # (deconvolution.model names it; lcmsdeconv.web.networks)
        from . import networks

        model = getattr(meth.deconvolution, "model", None)
        predictor = networks.predictor(model) if networks.is_network(model) else None

        t0 = time.perf_counter()
        result = process_run(run, meth, predictor=predictor, model_path=None, progress=progress,
                             provenance=False,
                             assume_polarity=assume,
                             merge_adduct_forms=(None if merge_adduct_forms is None
                                                 else bool(merge_adduct_forms)),
                             split_isobaric_forms=(None if split_isobaric_forms is None
                                                   else bool(split_isobaric_forms)),
                             uv_blank=blank)
        result.alias_pairs = len(aliases) if aliases else 0
        process_s = time.perf_counter() - t0
        self.method, self.result = meth, result
        if progress is not None:
            progress("building the review views")
        t0 = time.perf_counter()
        self.view_run = analysed_run(run, meth, assume, result)
        # the run shown follows the polarity processing read its untagged scans with
        stated = assume if assume is not None else getattr(meth.acquisition, "assume_polarity",
                                                           None)
        if stated != self.shown_stated:
            self._show(stated, "option" if assume is not None else "method")
        info = dict(self.info or run_info(run, self.path, aliases=aliases))
        self.bundle = build_bundle(result, self.view_run, run_info=info,
                                   method_yaml=meth.to_yaml(),
                                   timings={**self.timings, "process_s": process_s})
        self.bundle["timings"]["bundle_s"] = time.perf_counter() - t0
        self.bundle["timings"]["session_process_s"] = time.perf_counter() - t_all
        self.bundle["cli"] = {"merge_adduct_forms": merge_adduct_forms,
                              "split_isobaric_forms": split_isobaric_forms,
                              "rt_window": (None if rt_window is None
                                            else [_window_end(v) for v in rt_window]),
                              "assume_polarity": assume,
                              "overrides": {k: v for k, v in (overrides or {}).items()}}
        from .bundle import plain

        self.bundle["cli"] = plain(self.bundle["cli"])
        return self.bundle

    def set_bundle(self, bundle: dict) -> None:
        """Use a bundle made elsewhere (another worker, a saved session) for
        :meth:`match_target`, :meth:`final_results` and :meth:`export`."""
        self.bundle = bundle

    def _need_bundle(self) -> dict:
        if self.bundle is None:
            raise WebError("E_INPUT", "no result: process the run first", "请先处理运行")
        return self.bundle

    # -------------------------------------------------------------- sample information
    def target(self, spec: dict) -> dict:
        """The target molecule's masses and pattern (:func:`lcmsdeconv.chem.target.compute`)."""
        from ..chem.target import compute
        from .bundle import plain

        return plain(compute(spec))

    def target_library(self) -> dict:
        """The oligonucleotide residue, spacer and end-group library the sequence notation
        reads (:func:`lcmsdeconv.chem.target.library`); static, fetched once by the page."""
        from ..chem.target import library
        from .bundle import plain

        return plain(library())

    def target_rows(self, text: str, backbone: str | None = None,
                    linkage_convention: str | None = None, end_groups: dict | None = None,
                    mass_kind: str | None = None) -> dict:
        """The rows of a pasted table of oligonucleotides (name, sequence, mass), each computed
        (:func:`lcmsdeconv.chem.oligo_table.rows`)."""
        from ..chem.oligo_table import rows
        from .bundle import plain

        return plain(rows(text, backbone=backbone, linkage_convention=linkage_convention,
                          end_groups=end_groups, mass_kind=mass_kind))

    def match_target(self, spec: dict, tol_da: float | None = None,
                     tol_ppm: float | None = None) -> dict:
        """The species of the last result that match the target or a related product
        (:func:`lcmsdeconv.chem.target.match`)."""
        from ..chem.target import match
        from .bundle import plain

        bundle = self._need_bundle()
        return plain(match(spec, bundle["species"], tol_da=tol_da, tol_ppm=tol_ppm))

    # -------------------------------------------------------------- results and exports
    def final_results(self, review: dict | None, options: dict | None = None) -> dict:
        """The final results: the software's values with the review's verdicts
        (:func:`lcmsdeconv.report.final.final_results`)."""
        from ..report.final import final_results
        from .bundle import plain

        return plain(final_results(self._need_bundle(), review or {}, options or {}))

    def export(self, kind: str, review: dict | None = None,
               options: dict | None = None) -> tuple[str, str, bytes]:
        """A file to save: ``(filename, mime, bytes)``. ``results_json`` and ``species_csv`` are
        the native files as ``process`` writes them; the others (review_json, final_json,
        final_csv, xlsx, docx, pdf) come from :func:`lcmsdeconv.report.final.export`."""
        bundle = self._need_bundle()
        try:  # the stem every export of the run is named with
            from ..report.final import run_stem

            stem = run_stem(bundle)
        except ImportError:
            stem = _safe_name((bundle.get("run") or {}).get("name") or "run")
        files = bundle.get("files") or {}
        if kind == "results_json":
            return f"{stem}_results.json", "application/json", files["results.json"].encode("utf-8")
        if kind == "species_csv":
            if "species.csv" not in files:
                raise WebError("E_INPUT", "the run has no species table", "本运行没有物种表")
            return f"{stem}_species.csv", "text/csv", files["species.csv"].encode("utf-8")
        from ..report.final import export

        name, mime, data = export(kind, bundle, review or {}, options or {})
        if isinstance(data, str):
            data = data.encode("utf-8")
        return name, mime, bytes(data)


def analysed_run(run, method, assume_polarity, result):
    """The run as :func:`lcmsdeconv.process.process_run` analysed it: the polarity stated for
    its untagged scans given to them and, where the method sets a lock mass and the result
    records a correction, its m/z corrected (:func:`lcmsdeconv.io.lockmass.lock_mass_corrected`).
    Read again, never changing ``run``."""
    from ..core.method import analysis_window
    from ..core.polarity import select_polarities

    stated = (assume_polarity, "option") if assume_polarity is not None else (
        getattr(method.acquisition, "assume_polarity", None), "method")
    try:
        out = select_polarities(run, method.acquisition.polarity, *stated).run
    except Exception:
        out = run
    lock = getattr(method.acquisition, "lock_mass_mz", None)
    if lock is not None and getattr(result, "lock_mass", None):
        from ..io.lockmass import lock_mass_corrected

        try:
            out, _rec, _w = lock_mass_corrected(out, float(lock), rt_range=analysis_window(method))
        except Exception:
            pass
    return out


def _plain_settings(method) -> list[dict]:
    """Every setting of a method file as a row (where the settings registry is missing)."""
    from ..core.method import Method

    values = method.to_dict()
    defaults = Method().to_dict()
    rows = []

    def walk(node, dflt, prefix):
        for k, v in node.items():
            key = f"{prefix}{k}"
            d = dflt.get(k) if isinstance(dflt, dict) else None
            if isinstance(v, dict):
                walk(v, d if isinstance(d, dict) else {}, key + ".")
                continue
            if key == "lcmsdeconv_version":
                continue
            kind = ("bool" if isinstance(v, bool) else "int" if isinstance(v, int)
                    else "float" if isinstance(v, float) else "str")
            rows.append({"key": key, "group_zh": key.split(".")[0], "label_zh": key,
                         "help_zh": "", "type": kind, "value": v, "default": d,
                         "doc": "", "advanced": True})

    walk(values, defaults, "")
    return rows

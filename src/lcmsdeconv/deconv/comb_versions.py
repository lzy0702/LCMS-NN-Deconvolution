"""Versions of the comb charge estimator: each one's settings, frozen when it was released.

:class:`lcmsdeconv.deconv.classical.CombPredictor` has changed between releases; every version
the package has shipped is kept here as a *profile*, its settings as they were released, and the
estimator keeps every setting a profile can hold working, so that a result can be reproduced
with the version it was made with. A method names the version with ``deconvolution.model``:

* ``comb`` (or ``none``, ``classical``; empty where no network is installed) - the latest;
* ``comb@v1``, ``comb@v2``, ... - that version;
* natively also the path of a profile file (``*.json``), which is loaded and registered.

A profile written to a file (:func:`profile_json`) is loaded again with :func:`load_profile`:
the web page lists the latest :data:`WEB_LISTED` versions and loads older ones from their
files. A profile holds settings only, never code; a file of a later format, or with settings
this package does not know, is refused (it needs a later lcmsdeconv).
"""

from __future__ import annotations

import json
from typing import Any

#: what a profile file says it is
FORMAT = "lcmsdeconv-comb"
#: the profile format this package reads and writes
FORMAT_VERSION = 1
#: how many of the latest versions the web page lists (older ones it loads from their files)
WEB_LISTED = 4
#: the names a method uses for the latest comb (a None model is the comb too where no network
#: is installed, as :func:`lcmsdeconv.deconv.classical.make_predictor` decides)
LATEST_NAMES = ("comb", "none", "classical")

#: every setting a profile holds: (kind, lowest, highest); kinds "int", "float", "bool",
#: "int_or_none", "ints"
SETTINGS: dict[str, tuple] = {
    # the charge ladder: charges up to min(the method's upper charge, ladder_z_cap)
    "ladder_z_cap": ("int", 2, 200),
    # the neighbouring charge states z +/- k read for every charge
    "neighbours": ("ints", 1, 30),
    # with a divisor, charge z reads z +/- 1 .. K, K = min(ladder_span_max,
    # max(len(neighbours), z // ladder_span_div)); None: the neighbours only
    "ladder_span_div": ("int_or_none", 1, 100),
    "ladder_span_max": ("int", 1, 50),
    # gaps between a coarsely sampled profile's points bridged for the neighbour lookups
    # (classical.gap_filled), where the median spacing exceeds bridge_median_gap bins and the
    # gap is at most bridge_max_gaps median spacings
    "bridge_gaps": ("bool",),
    "bridge_median_gap": ("float", 0.0, 1000.0),
    "bridge_max_gaps": ("float", 1.0, 1000.0),
    # bins read: above min_snr times the noise
    "min_snr": ("float", 0.0, 1000.0),
    # resolved isotope spacing (Orbitrap, FT-ICR, or a method that asks for it)
    "isotope_z_cap": ("int", 1, 200),
    "isotope_resolution_factor": ("float", 0.1, 100.0),
    "isotope_agreement": ("float", 0.0, 1.0),
}

_V1 = {"ladder_z_cap": 60, "neighbours": [1, 2, 3], "ladder_span_div": None,
       "ladder_span_max": 10, "bridge_gaps": False, "bridge_median_gap": 1.5,
       "bridge_max_gaps": 4.0, "min_snr": 3.0, "isotope_z_cap": 60,
       "isotope_resolution_factor": 2.5, "isotope_agreement": 0.6}

#: the versions this package ships, oldest first: version -> {date, summary_zh, settings}
BUILTIN: dict[str, dict[str, Any]] = {
    "v1": {"date": "2026-12-18",
           "summary_zh": "0.1.3-dev 及以前的峰梳：电荷梯读到 60，每个电荷读 ±1–3 个相邻电荷态。",
           "settings": dict(_V1)},
    "v2": {"date": "2026-12-18",
           "summary_zh": "电荷梯读到 100（按方法的电荷范围）；高电荷读更多相邻电荷态（z/4 个，最多 10）；"
                         "低分辨率谱图采样点之间的空档在查相邻电荷态时桥接。",
           "settings": {**_V1, "ladder_z_cap": 100, "ladder_span_div": 4, "bridge_gaps": True}},
}
#: the latest version: what ``comb`` means
LATEST = next(reversed(BUILTIN))

#: profiles loaded from files in this session that are not built in, by version
LOADED: dict[str, dict[str, Any]] = {}
#: the versions loaded from files in this session (built in or not), in the order loaded: the
#: settings list shows them beside the latest built-in ones
SHOWN: list[str] = []


class CombProfileError(ValueError):
    """A profile file or a comb name that cannot be used; ``message_zh`` says why in Chinese."""

    def __init__(self, message: str, message_zh: str):
        super().__init__(message)
        self.message_zh = message_zh


def is_comb(model) -> bool:
    """Whether a method's ``deconvolution.model`` names the comb estimator (any version, or a
    profile file) rather than a network. None counts as the comb (the page has no bundled
    network)."""
    if model is None:
        return True
    m = str(model).strip()
    return (m == "" or m.lower() in LATEST_NAMES or m.lower().startswith("comb@")
            or m.lower().endswith(".json"))


def names(listed: int | None = None) -> list[str]:
    """The model names of the comb versions, newest first: the built-in ones (the newest
    ``listed`` of them, all with None) and then those loaded from files in this session."""
    built = [f"comb@{v}" for v in reversed(BUILTIN)]
    if listed is not None:
        built = built[:listed]
    return built + [f"comb@{v}" for v in SHOWN if f"comb@{v}" not in built]


def label_zh(model) -> str:
    """A comb version's name as the settings list shows it."""
    p = profile(model)
    v = p["version"]
    if v in BUILTIN:
        latest = "，最新" if v == LATEST else ""
        return f"峰梳估计器 {v}（{p.get('date') or '-'}{latest}）"
    return f"峰梳估计器 {v}（载入的峰梳文件）"


def profile(model) -> dict[str, Any]:
    """The profile ``{version, date, summary_zh, settings}`` a comb model name stands for:
    the latest for ``comb`` and the like, ``comb@vN`` a built-in or loaded version, natively a
    profile file's path (loaded and registered). Raises :class:`CombProfileError` for a version
    neither built in nor loaded."""
    m = "" if model is None else str(model).strip()
    if m == "" or m.lower() in LATEST_NAMES:
        return _with_version(LATEST, BUILTIN[LATEST])
    if m.lower().endswith(".json") and not m.lower().startswith("comb@"):
        from pathlib import Path

        try:
            text = Path(m).read_text(encoding="utf-8")
        except OSError as exc:
            raise CombProfileError(f"comb profile {m}: {exc}", f"无法读取峰梳文件 {m}：{exc}") from exc
        return _with_version(*_register(load_profile(text)))
    version = m.split("@", 1)[1] if "@" in m else m
    if version in BUILTIN:
        return _with_version(version, BUILTIN[version])
    if version in LOADED:
        return _with_version(version, LOADED[version])
    known = "、".join(names()) or "无"
    raise CombProfileError(
        f"deconvolution.model: no comb version {version!r} (built in: {', '.join(BUILTIN)}; "
        f"load an older one from its profile file)",
        f"没有峰梳版本 {version}（可用：{known}）。较旧的版本请先载入它的峰梳文件。")


def _with_version(version: str, p: dict[str, Any]) -> dict[str, Any]:
    return {"version": version, "date": p.get("date"), "summary_zh": p.get("summary_zh", ""),
            "settings": dict(p["settings"])}


def profile_json(version: str) -> str:
    """The profile file of a built-in or loaded version (JSON text)."""
    p = profile(f"comb@{version}")
    return json.dumps({"format": FORMAT, "format_version": FORMAT_VERSION, **p},
                      ensure_ascii=False, indent=2) + "\n"


def load_profile(text: str) -> tuple[str, dict[str, Any]]:
    """``(version, {date, summary_zh, settings})`` of a profile file's text, checked: its
    format, every setting known and within its range, none missing. Raises
    :class:`CombProfileError`."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise CombProfileError(f"not a comb profile: {exc}", f"不是峰梳文件（JSON 无法读取：{exc}）") from exc
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise CombProfileError("not a comb profile (format is not lcmsdeconv-comb)",
                               "不是峰梳文件（format 不是 lcmsdeconv-comb）。")
    fv = d.get("format_version")
    if not isinstance(fv, int) or fv > FORMAT_VERSION or fv < 1:
        raise CombProfileError(f"comb profile format {fv!r}: this lcmsdeconv reads format "
                               f"{FORMAT_VERSION}; it needs a later lcmsdeconv",
                               f"峰梳文件的格式版本为 {fv}，本程序只能读第 {FORMAT_VERSION} 版，"
                               "需要更新的程序。")
    version = str(d.get("version") or "").strip()
    if not version or "@" in version or len(version) > 40 or not version.isprintable():
        raise CombProfileError(f"comb profile version {version!r} is not a usable name",
                               f"峰梳文件的版本名 {version!r} 无法使用。")
    settings = d.get("settings")
    if not isinstance(settings, dict):
        raise CombProfileError("comb profile without settings", "峰梳文件缺少 settings。")
    unknown = sorted(set(settings) - set(SETTINGS))
    if unknown:
        raise CombProfileError(f"comb profile {version}: settings this lcmsdeconv does not know "
                               f"({', '.join(unknown)}); it needs a later lcmsdeconv",
                               f"峰梳文件 {version} 含本程序不认识的设定（{'、'.join(unknown)}），"
                               "需要更新的程序。")
    missing = sorted(set(SETTINGS) - set(settings))
    if missing:
        raise CombProfileError(f"comb profile {version}: settings missing ({', '.join(missing)})",
                               f"峰梳文件 {version} 缺少设定：{'、'.join(missing)}。")
    checked = {k: _check(version, k, settings[k]) for k in SETTINGS}
    return version, {"date": d.get("date"), "summary_zh": str(d.get("summary_zh") or ""),
                     "settings": checked}


def _check(version: str, key: str, value):
    kind, *bounds = SETTINGS[key]

    def bad(why: str):
        return CombProfileError(f"comb profile {version}: {key} {why}",
                                f"峰梳文件 {version} 的 {key} {why}")

    if kind == "bool":
        if not isinstance(value, bool):
            raise bad("must be true or false")
        return value
    if kind == "int_or_none" and value is None:
        return None
    if kind == "ints":
        if (not isinstance(value, list) or not value
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)):
            raise bad("must be a list of whole numbers")
        if any(not bounds[0] <= v <= bounds[1] for v in value):
            raise bad(f"must lie in {bounds[0]}-{bounds[1]}")
        return [int(v) for v in value]
    if kind in ("int", "int_or_none") and (not isinstance(value, int) or isinstance(value, bool)):
        raise bad("must be a whole number")
    if kind == "float" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
        raise bad("must be a number")
    if not bounds[0] <= value <= bounds[1]:
        raise bad(f"must lie in {bounds[0]}-{bounds[1]}")
    return int(value) if kind != "float" else float(value)


def _register(parsed: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    version, p = parsed
    if version in BUILTIN:
        if p["settings"] != BUILTIN[version]["settings"]:
            raise CombProfileError(
                f"comb profile {version}: its settings differ from the built-in {version}",
                f"峰梳文件 {version} 的设定与内置的 {version} 不同，无法载入（请改用其它版本名）。")
        p = BUILTIN[version]
    elif version in LOADED and LOADED[version]["settings"] != p["settings"]:
        raise CombProfileError(
            f"comb profile {version}: another file of this version with other settings was "
            f"loaded in this session",
            f"本次会话已载入过设定不同的峰梳 {version}，无法再载入同名的这一份（请改用其它版本名，"
            "或重新打开网页）。")
    else:
        LOADED[version] = p
    if version not in SHOWN:
        SHOWN.append(version)
    return version, p


def register_text(text: str) -> dict[str, Any]:
    """Load and register a profile file's text (the web page's side-loading); returns the
    profile with its model name (``comb@<version>``)."""
    version, p = _register(load_profile(text))
    return {**_with_version(version, p), "model": f"comb@{version}",
            "label_zh": label_zh(f"comb@{version}")}

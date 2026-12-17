"""Figures of the exported documents, drawn with matplotlib (Agg) from the bundle's view data.

- :func:`overview_figure`: the run's UV, TIC and BPC traces, the peak tables' peaks shaded and
  the analyst's notes on them (UV on the UV detector's own time axis, as its peak table); where
  the method leaves background ions out of the TIC (the bundle's ``tic_excluded:<polarity>``
  traces), the TIC panel draws the TIC with them left out, on which its peak table was
  integrated, over the TIC of every ion, with a legend;
- :func:`species_eic_figure`: one species on one retention-time axis: UV, TIC (with the
  background left out beside it where the method leaves ions out), each charge state's EIC
  (line style by status: listed solid, unconfirmed dashed, only fitted dotted) and the
  deconvolved EIC, the integration window shaded;
- :func:`species_spectrum_figure`: the spectrum summed over the species' window with its charge
  comb, and zooms on the strongest states with the comb's isotope positions and, where the
  sample information matches the species, the theoretical isotope envelope.

Figures are returned as matplotlib Figures; :func:`render` turns one into PNG or SVG bytes (SVG
text drawn as paths, so it shows the same without the font). Chinese labels use the CJK font of
:mod:`lcmsdeconv.report.fonts`.
"""

from __future__ import annotations

import io
import math
from contextlib import contextmanager

import numpy as np

#: a proton's mass (Da), for the theoretical envelope's m/z
PROTON = 1.007276466812

CM = 1 / 2.54
WIDTH_CM = 16.0
DPI = 200

STATUS_ZH = {"listed": "已列出", "unconfirmed": "未确认", "fitted": "仅拟合"}
STATUS_STYLE = {"listed": "-", "unconfirmed": "--", "fitted": ":"}
PLOT_ZH = {"tic": "TIC", "bpc": "BPC", "uv": "UV", "eic": "EIC", "spectrum": "质谱",
           "deconv": "去卷积 EIC"}

_COLORS = ["#1b6ec2", "#d9480f", "#2b8a3e", "#862e9c", "#c2255c", "#0b7285", "#5c940d",
           "#e67700", "#364fc7", "#a61e4d"]
_BAND = "#868e96"
_NOTE = "#e8590c"
_ENVELOPE = "#f08c00"
#: the TIC of every ion where a TIC with the background left out is drawn over it
_ALL_IONS = "#adb5bd"
ALL_IONS_ZH = "全部离子"
EXCLUDED_ZH = "已排除背景离子"


@contextmanager
def _style():
    import logging

    import matplotlib

    from .fonts import matplotlib_family

    family = matplotlib_family()
    fams = ["DejaVu Sans"] + ([family] if family else [])
    # a CJK font with one weight only (WenQuanYi's is 500) makes font_manager log a fallback for
    # every text drawn: quiet while drawing
    log = logging.getLogger("matplotlib.font_manager")
    level = log.level
    log.setLevel(logging.ERROR)
    try:
        with _rc(matplotlib, fams):
            yield
    finally:
        log.setLevel(level)


@contextmanager
def _rc(matplotlib, fams):
    with matplotlib.rc_context({"font.family": fams, "font.size": 7.5,
                                "axes.titlesize": 8.5, "axes.labelsize": 7.5,
                                "xtick.labelsize": 7, "ytick.labelsize": 7,
                                "legend.fontsize": 6.5, "axes.linewidth": 0.6,
                                "svg.fonttype": "path", "axes.unicode_minus": False,
                                "axes.spines.top": False, "axes.spines.right": False}):
        yield


def _figure(height_cm: float, width_cm: float = WIDTH_CM):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(width_cm * CM, height_cm * CM), dpi=DPI)
    FigureCanvasAgg(fig)
    return fig


def render(fig, fmt: str = "png", dpi: int | None = None) -> bytes:
    """``fig`` as PNG (at ``dpi``, default 200) or SVG bytes. Texts lose the characters an SVG
    (XML) cannot hold or the font renderer refuses (control characters, lone surrogates)."""
    from matplotlib.text import Text

    from .final import xml_text

    buf = io.BytesIO()
    fmt = fmt.lower()
    if fmt not in ("png", "svg"):
        raise ValueError(f"figure format must be png or svg, not {fmt!r}")
    for t in fig.findobj(Text):
        s = t.get_text()
        if isinstance(s, str):
            clean = xml_text(s)
            if clean != s:
                t.set_text(clean)
    with _style():
        fig.savefig(buf, format=fmt, dpi=dpi or DPI, bbox_inches="tight", pad_inches=0.05,
                    metadata={"Software": None} if fmt == "png" else {"Date": None})
    return buf.getvalue()


def _arr(d: dict | None, key: str) -> np.ndarray:
    if not d:
        return np.zeros(0)
    v = d.get(key)
    if v is None:
        return np.zeros(0)
    return np.asarray(v, dtype=float)


def _crop(t: np.ndarray, y: np.ndarray, lo: float, hi: float):
    if t.size == 0:
        return t, y
    m = (t >= lo) & (t <= hi)
    return t[m], y[m]


def _text(ax, s: str, **kw):
    """A text drawn as written ('$' not read as mathtext)."""
    return ax.text(*kw.pop("xy", (0.5, 0.5)), s, parse_math=False, **kw)


def _empty(ax, msg: str = "无数据"):
    _text(ax, msg, xy=(0.5, 0.5), transform=ax.transAxes, ha="center", va="center",
          color="#868e96")
    ax.set_xticks([])
    ax.set_yticks([])


def _sci(ax):
    ax.ticklabel_format(axis="y", style="sci", scilimits=(-3, 4), useMathText=False)
    ax.yaxis.get_offset_text().set_fontsize(6)


def _note_marks(ax, notes: list[dict], transform_y=True):
    for n in notes:
        x = n.get("x")
        text = str(n.get("text") or "")
        try:  # a note whose position is not a number (a hand-edited review file) is skipped
            if isinstance(x, (list, tuple)) and len(x) == 2:
                a, b = sorted((float(x[0]), float(x[1])))
                span = True
            elif x is not None:
                a = b = float(x)
                span = False
            else:
                continue
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(a) and math.isfinite(b)):
            continue
        if span:
            ax.axvspan(a, b, color=_NOTE, alpha=0.12, lw=0)
            xt = (a + b) / 2
        else:
            xt = a
            ax.axvline(xt, color=_NOTE, lw=0.8, ls="--")
        if text:
            short = text if len(text) <= 24 else text[:23] + "…"
            ax.annotate(short, (xt, 0.98), xycoords=("data", "axes fraction"), fontsize=6,
                        color=_NOTE, ha="center", va="top", annotation_clip=False,
                        bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none",
                              "alpha": 0.8})


def _notes_for(review: dict | None, *, species_id=None, plot=None, scope=None) -> list[dict]:
    out = []
    for n in (review or {}).get("notes") or ():
        if scope and n.get("scope") != scope:
            continue
        if species_id is not None and str(n.get("species_id")) != str(species_id):
            continue
        if plot and n.get("plot") != plot:
            continue
        out.append(n)
    return out


# ------------------------------------------------------------------ TIC with ions left out
def is_excluded(ch: dict) -> bool:
    """Whether a bundle trace is a TIC with background ions left out (``tic_excluded:<pol>``)."""
    return bool(ch.get("excluded")) or str(ch.get("key") or "").startswith("tic_excluded:")


def excluded_tic(bundle: dict, polarity=None) -> dict | None:
    """The bundle's TIC of ``polarity`` with the method's background ions left out; None where
    the method leaves none out of it, also where the trace records no m/z window
    (``tic_exclude.windows`` 0: the list holds only the other polarity's ions, and the trace is
    the TIC of every ion)."""
    for c in bundle.get("chromatograms") or ():
        if c.get("kind") == "tic" and is_excluded(c) and (
                polarity is None or c.get("polarity") in (None, polarity)):
            n = (c.get("tic_exclude") or {}).get("windows")
            if isinstance(n, (int, float)) and n <= 0:
                continue
            return c
    return None


def excluded_legend_title(ch: dict) -> str:
    """What the legend says of a TIC with ions left out: the windows and the share of the ion
    current they removed."""
    info = ch.get("tic_exclude") or {}
    parts = []
    n = info.get("windows")
    if isinstance(n, (int, float)):
        parts.append(f"排除 {int(n)} 个 m/z 窗口")
    share = info.get("removed_share")
    if isinstance(share, (int, float)) and math.isfinite(share):
        parts.append(f"去除离子流 {100.0 * float(share):.1f} %")
    return "，".join(parts)


def _legend(ax, title: str | None = None, **kw):
    """The legend of the TIC panels: on a white ground, so the shaded peaks do not cover it."""
    leg = ax.legend(frameon=True, facecolor="white", edgecolor="none", framealpha=0.85,
                    fontsize=6, handlelength=2.0, title=title or None, title_fontsize=5.5,
                    **kw)
    for txt in leg.get_texts():
        txt.set_parse_math(False)
    return leg


# ------------------------------------------------------------------ overview
def overview_traces(bundle: dict, max_traces: int = 4) -> list[dict]:
    """The traces of the overview (UV, then TIC, then BPC; at most ``max_traces``); a TIC with
    background ions left out is drawn in its TIC's panel (:func:`excluded_tic`), not on its own."""
    chroms = [c for c in bundle.get("chromatograms") or ()
              if c.get("kind") in ("uv", "tic", "bpc") and not is_excluded(c)]
    order = {"uv": 0, "tic": 1, "bpc": 2}
    chroms.sort(key=lambda c: order.get(c.get("kind"), 3))
    return chroms[:max_traces]


def uv_delay_min(bundle: dict) -> float | None:
    """The UV-to-MS delay (min; UV time - delay = MS time) the bundle draws UV traces with, as
    the viewer reads it: the run's ``uv_delay``, else a species view's; None where unknown."""
    cands = [bundle.get("uv_delay")]
    cands += [((sp or {}).get("view") or {}).get("uv")
              for sp in (bundle.get("species") or {}).values()]
    for d in cands:
        if not isinstance(d, dict) or d.get("delay_from") == "none":
            continue
        try:
            v = float(d.get("delay_min"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            return v
    return None


def _shift_notes(notes: list[dict], dx: float) -> list[dict]:
    out = []
    for n in notes:
        x = n.get("x")
        try:
            if isinstance(x, (list, tuple)) and len(x) == 2:
                x = [float(x[0]) + dx, float(x[1]) + dx]
            elif x is not None:
                x = float(x) + dx
        except (TypeError, ValueError):
            continue
        out.append({**n, "x": x})
    return out


def overview_figure(bundle: dict, review: dict | None = None):
    """The run's UV, TIC and BPC traces stacked on one time axis, with the peak tables' peaks
    shaded and the free viewer's notes. UV is drawn on its detector's own time (the time its
    peak table lists); notes made on UV are kept in MS time and are moved by the UV-to-MS delay
    to match. Where the method leaves background ions out of the TIC, the TIC panel draws that
    TIC (its peak table was integrated on it) over the TIC of every ion, with a legend."""
    traces = overview_traces(bundle)
    delay = uv_delay_min(bundle)
    tables = {t.get("name"): t for t in bundle.get("peak_tables") or ()}
    window = (bundle.get("run") or {}).get("rt_window")
    with _style():
        n = max(1, len(traces))
        fig = _figure(3.2 * n + 1.0)
        axes = fig.subplots(n, 1, sharex=True, squeeze=False)[:, 0]
        if not traces:
            _empty(axes[0], "本次结果中没有色谱图")
            return fig
        used_kind: set = set()
        for ax, ch in zip(axes, traces):
            t, y = _arr(ch, "t"), _arr(ch, "y")
            ex = excluded_tic(bundle, ch.get("polarity")) if ch.get("kind") == "tic" else None
            if ex is not None:
                ax.plot(t, y, lw=0.6, color=_ALL_IONS, label=ALL_IONS_ZH)
                # the peak table was integrated on the TIC with the ions left out
                t, y = _arr(ex, "t"), _arr(ex, "y")
                ax.plot(t, y, lw=0.7, color=_COLORS[0], label=EXCLUDED_ZH)
            else:
                ax.plot(t, y, lw=0.7, color=_COLORS[0])
            table = tables.get(ch.get("name"))
            for p in (table or {}).get("rows") or ():
                a, b = p.get("start"), p.get("end")
                if a is None or b is None:
                    continue
                ax.axvspan(float(a), float(b), color=_COLORS[0], alpha=0.10, lw=0)
                rt = p.get("rt")
                if rt is not None and t.size:
                    i = int(np.clip(np.searchsorted(t, float(rt)), 0, t.size - 1))
                    ax.annotate(f"{float(rt):.2f}", (float(rt), y[i]), fontsize=5.5,
                                ha="center", va="bottom", color="#495057")
            if window and t.size:
                lo, hi = window if isinstance(window, (list, tuple)) else (None, None)
                if lo is not None and lo > t[0]:
                    ax.axvspan(t[0], lo, color=_BAND, alpha=0.15, lw=0)
                if hi is not None and hi < t[-1]:
                    ax.axvspan(hi, t[-1], color=_BAND, alpha=0.15, lw=0)
            kind = ch.get("kind")
            if kind not in used_kind:
                notes = _notes_for(review, plot=kind, scope="viewer")
                if kind == "uv" and delay:
                    notes = _shift_notes(notes, delay)
                _note_marks(ax, notes)
                used_kind.add(kind)
            if kind == "uv" and delay is not None:
                _text(ax, f"UV 原始时间（UV→MS 延迟 {delay:+.3f} min）", xy=(0.99, 0.95),
                      transform=ax.transAxes, ha="right", va="top", fontsize=6, color="#495057")
            if ex is not None:
                _legend(ax, excluded_legend_title(ex), loc="best")
            unit = ch.get("unit") or ""
            label = f"{ch.get('name') or kind}" + (f" ({unit})" if unit else "")
            ax.set_ylabel(label, parse_math=False)
            _sci(ax)
        axes[-1].set_xlabel("保留时间 (min)")
        fig.align_ylabels(axes)
        return fig


# ------------------------------------------------------------------ species EIC
def _tic_for(bundle: dict, polarity) -> dict | None:
    """The TIC of every ion of ``polarity`` (else the first TIC)."""
    tics = [c for c in bundle.get("chromatograms") or ()
            if c.get("kind") == "tic" and not is_excluded(c)]
    for c in tics:
        if polarity is None or c.get("polarity") in (None, polarity):
            return c
    return tics[0] if tics else None


def species_eic_figure(bundle: dict, species_id, review: dict | None = None):
    """UV, TIC, each charge state's EIC and the deconvolved EIC of one species on one time axis;
    the integration window shaded, the apex marked, the analyst's notes drawn."""
    from .final import VERDICT_ZH, decision_of, species_of

    sp = species_of(bundle, species_id)
    view = sp.get("view") or {}
    win = view.get("rt_window") or [sp.get("rt_start"), sp.get("rt_end")]
    lo = float(win[0]) if win and win[0] is not None else -math.inf
    hi = float(win[1]) if win and win[1] is not None else math.inf
    panels = []
    if view.get("uv"):
        panels.append("uv")
    tic = _tic_for(bundle, sp.get("polarity"))
    if tic is not None:
        panels.append("tic")
    panels.append("eic")
    if view.get("deconv_eic"):
        panels.append("deconv")
    heights = {"uv": 1.0, "tic": 1.0, "eic": 2.0, "deconv": 1.0}
    dec = decision_of(review, species_id)
    zverdict = {str(k): v for k, v in (dec.get("charges") or {}).items()}
    with _style():
        fig = _figure(sum(3.0 * heights[p] for p in panels) + 1.2)
        axes = fig.subplots(len(panels), 1, sharex=True, squeeze=False,
                            gridspec_kw={"height_ratios": [heights[p] for p in panels]})[:, 0]
        a0, a1 = sp.get("rt_start"), sp.get("rt_end")
        apex = view.get("apex_rt", sp.get("rt_apex"))
        for ax, p in zip(axes, panels):
            if p == "uv":
                uv = view["uv"]
                t, y = _crop(_arr(uv, "t"), _arr(uv, "y"), lo, hi)
                ax.plot(t, y, lw=0.8, color="#5f3dc4")
                d = uv.get("delay_min")
                label = f"{uv.get('name') or 'UV'}"
                ax.set_ylabel(label, parse_math=False)
                if d is not None:
                    _text(ax, f"UV→MS 延迟 {float(d):+.3f} min", xy=(0.99, 0.95),
                          transform=ax.transAxes, ha="right", va="top", fontsize=6,
                          color="#495057")
            elif p == "tic":
                t, y = _crop(_arr(tic, "t"), _arr(tic, "y"), lo, hi)
                ex = excluded_tic(bundle, tic.get("polarity"))
                if ex is not None:
                    ax.plot(t, y, lw=0.7, color=_ALL_IONS, label=ALL_IONS_ZH)
                    t, y = _crop(_arr(ex, "t"), _arr(ex, "y"), lo, hi)
                    ax.plot(t, y, lw=0.8, color="#495057", label=EXCLUDED_ZH)
                    _legend(ax, loc="upper right")
                else:
                    ax.plot(t, y, lw=0.8, color="#495057")
                ax.set_ylabel(tic.get("name") or "TIC", parse_math=False)
            elif p == "eic":
                states = view.get("states") or []
                if not states:
                    _empty(ax, "没有电荷态 EIC")
                strongest = sorted(range(len(states)), key=lambda i: -float(
                    np.max(_arr(states[i].get("eic"), "y"), initial=0.0)))
                shown = set(strongest[:12])
                for i, st in enumerate(states):
                    t, y = _crop(_arr(st.get("eic"), "t"), _arr(st.get("eic"), "y"), lo, hi)
                    status = st.get("status") or "listed"
                    z = st.get("z")
                    v = zverdict.get(str(z))
                    label = (f"z={z} {STATUS_ZH.get(status, status)}"
                             + (f"·{VERDICT_ZH.get(v, v)}" if v else ""))
                    ax.plot(t, y, lw=0.9 if status == "listed" else 0.7,
                            ls=STATUS_STYLE.get(status, "-"),
                            color=_COLORS[i % len(_COLORS)],
                            label=label if i in shown else None)
                if states:
                    top = max(float(np.max(_arr(st.get("eic"), "y"), initial=0.0))
                              for st in states)
                    rows_needed = math.ceil(len(shown) / 4)
                    if top > 0:
                        ax.set_ylim(0, top * (1.12 + 0.13 * rows_needed))
                    title = (f"最强的 {len(shown)} 个电荷态（共 {len(states)} 个）"
                             if len(states) > len(shown) else None)
                    leg = ax.legend(ncol=4, frameon=False, loc="upper right", fontsize=6,
                                    handlelength=2.2, columnspacing=1.0, title=title,
                                    title_fontsize=5.5)
                    for txt in leg.get_texts():
                        txt.set_parse_math(False)
                ax.set_ylabel("EIC 强度")
            else:
                de = view["deconv_eic"]
                t, y = _crop(_arr(de, "t"), _arr(de, "y"), lo, hi)
                ax.plot(t, y, lw=0.9, color="#2b8a3e")
                ax.set_ylabel("去卷积 EIC")
            if a0 is not None and a1 is not None:
                ax.axvspan(float(a0), float(a1), color=_BAND, alpha=0.12, lw=0)
            if apex is not None:
                ax.axvline(float(apex), color=_BAND, lw=0.6, ls=":")
            _note_marks(ax, _notes_for(review, species_id=species_id, plot=p))
            _sci(ax)
        axes[-1].set_xlabel("保留时间 (min)")
        mass = sp.get("mass")
        title = (f"#{sp.get('id', species_id)} {sp.get('name') or ''}  "
                 + (f"{float(mass):,.2f} Da" if mass is not None else ""))
        axes[0].set_title(title, loc="left", parse_math=False)
        fig.align_ylabels(axes)
        return fig


# ------------------------------------------------------------------ species spectrum
def envelope_for(species: dict, target: dict | None, match: dict | None):
    """The theoretical isotope envelope to draw on a species' spectrum: (neutral masses,
    relative abundances, label) where the sample information matches the species (the target
    itself, or a related product with the pattern shifted to its mass); None otherwise."""
    if not target or not target.get("ok"):
        return None
    pat = target.get("pattern") or {}
    masses, ab = np.asarray(pat.get("mass") or [], float), np.asarray(pat.get("abundance") or [],
                                                                        float)
    if masses.size == 0 or masses.size != ab.size:
        return None
    sid = str(species.get("id"))
    hits = [m for m in (match or {}).get("matches") or () if str(m.get("species_id")) == sid]
    if not hits:
        return None
    m = hits[0]
    ref = target.get("mono_mass") if m.get("basis") == "mono" else target.get("average_mass")
    shift = 0.0
    if m.get("related_index") is not None and ref is not None and m.get("theoretical_mass"):
        shift = float(m["theoretical_mass"]) - float(ref)
    label = "理论同位素包络" + ("" if m.get("related_index") is None
                               else f"（{m.get('label_zh') or '相关产物'}）")
    return masses + shift, ab / (ab.max() or 1.0), label


def species_spectrum_figure(bundle: dict, species_id, review: dict | None = None,
                            target: dict | None = None, match: dict | None = None,
                            zooms: int = 3):
    """The species' spectrum (summed over its window) with its charge comb, and zooms on the
    strongest charge states with the comb's isotope positions and the theoretical envelope."""
    from matplotlib.ticker import MaxNLocator

    from .final import species_of

    sp = species_of(bundle, species_id)
    view = sp.get("view") or {}
    spec = view.get("spectrum") or {}
    mz, y = _arr(spec, "mz"), _arr(spec, "y")
    states = {str(s.get("z")): s for s in view.get("states") or ()}
    comb = view.get("comb") or []
    pol = sp.get("polarity") or 1
    env = envelope_for(sp, target, match)

    def strength(c):
        st = states.get(str(c.get("z"))) or {}
        e = _arr(st.get("eic"), "y")
        if e.size:
            return float(e.max())
        if mz.size:
            j = int(np.clip(np.searchsorted(mz, float(c.get("mz") or 0.0)), 0, mz.size - 1))
            return float(y[max(0, j - 3): j + 4].max(initial=0.0))
        return 0.0

    best = sorted(comb, key=lambda c: -strength(c))[:zooms] if mz.size else []
    best.sort(key=lambda c: float(c.get("mz") or 0.0))
    with _style():
        fig = _figure(6.5 + (5.0 if best else 0.0))
        if best:
            gs = fig.add_gridspec(2, len(best), height_ratios=[1.25, 1.0], hspace=0.45,
                                  wspace=0.3)
            top = fig.add_subplot(gs[0, :])
            zaxes = [fig.add_subplot(gs[1, i]) for i in range(len(best))]
        else:
            top = fig.add_subplot(1, 1, 1)
            zaxes = []
        if not mz.size:
            _empty(top, "没有质谱数据")
        else:
            top.plot(mz, y, lw=0.6, color="#343a40")
            ymax = float(y.max()) if y.size else 1.0
            span = float(mz[-1] - mz[0]) or 1.0
            last = -math.inf
            for c in sorted(comb, key=lambda c: float(c.get("mz") or 0.0)):
                z, cm = c.get("z"), c.get("mz")
                if cm is None:
                    continue
                st = states.get(str(z)) or {}
                status = st.get("status") or c.get("status") or "listed"
                col = _COLORS[0] if status == "listed" else "#adb5bd" if status == "fitted" \
                    else _COLORS[1]
                top.axvline(float(cm), ymin=0.0, ymax=0.9, color=col, lw=0.5,
                            ls=STATUS_STYLE.get(status, "-"), alpha=0.45)
                if float(cm) - last >= 0.028 * span:  # labels that would overlap are left out
                    top.annotate(f"{z}", (float(cm), ymax * 1.0), fontsize=5.5, color=col,
                                 ha="center", va="bottom", annotation_clip=False)
                    last = float(cm)
            top.set_ylim(0, ymax * 1.12 if ymax > 0 else 1)
            _note_marks(top, _notes_for(review, species_id=species_id, plot="spectrum"))
        rt = spec.get("rt")
        title = (f"#{sp.get('id', species_id)} {sp.get('name') or ''}  质谱"
                 + (f"（{float(rt[0]):.2f}–{float(rt[1]):.2f} min 求和）" if rt else ""))
        top.set_title(title, loc="left", parse_math=False)
        top.set_xlabel("m/z")
        top.set_ylabel("强度")
        _sci(top)
        for ax, c in zip(zaxes, best):
            z = int(c.get("z") or 1)
            iso = [float(v) for v in c.get("isotopes") or () if v is not None]
            cm = float(c.get("mz") or (iso[0] if iso else 0.0))
            st = states.get(str(z)) or {}
            if iso:
                a, b = min(iso), max(iso)
                pad = max((b - a) * 0.3, 2.0 / z)
            else:
                a = b = cm
                pad = max(6.0 / z, cm * 0.002)
            if st.get("mz_lo") is not None and st.get("mz_hi") is not None:
                a, b = min(a, float(st["mz_lo"])), max(b, float(st["mz_hi"]))
            xlo, xhi = a - pad, b + pad
            m = (mz >= xlo) & (mz <= xhi)
            ax.plot(mz[m], y[m], lw=0.7, color="#343a40", label="实测")
            local = float(y[m].max()) if m.any() else 1.0
            ab = [float(a) for a in c.get("abundances") or () if a is not None]
            if ab and len(ab) == len(iso) and max(ab) > 0:  # the comb's isotope sticks
                top_ab = max(ab)
                ax.vlines(iso, 0, [local * a / top_ab for a in ab], color=_COLORS[0], lw=0.8,
                          alpha=0.55, label="电荷梳同位素位置")
            else:
                for v in iso:
                    ax.axvline(v, color=_COLORS[0], lw=0.5, alpha=0.4)
            if env is not None:
                masses, ab, label = env
                emz = (masses + pol * z * PROTON) / z
                keep = (emz >= xlo) & (emz <= xhi)
                if keep.any():
                    ax.plot(emz[keep], ab[keep] * local, "o-", ms=1.8, lw=0.6,
                            color=_ENVELOPE, label=label)
            ax.set_xlim(xlo, xhi)
            ax.set_ylim(0, local * 1.45 if local > 0 else 1)
            ax.xaxis.set_major_locator(MaxNLocator(4))
            if len(ax.get_legend_handles_labels()[0]) > 1:
                leg = ax.legend(frameon=False, loc="upper right", fontsize=5.0,
                                handlelength=1.5)
                for txt in leg.get_texts():
                    txt.set_parse_math(False)
            status = STATUS_ZH.get(st.get("status") or "listed", "")
            ax.set_title(f"z={z} {status}  m/z {cm:.3f}", fontsize=7, loc="left")
            ax.set_xlabel("m/z")
            ax.tick_params(labelsize=6)
            _sci(ax)
        if zaxes:
            zaxes[0].set_ylabel("强度")
        foot = "竖线：电荷梳（实线=已列出，虚线=未确认，点线=仅拟合），数字为电荷 z"
        if target and target.get("ok") and env is None:
            if not (target.get("pattern") or {}).get("mass"):
                foot += "；样品信息没有组成，无理论同位素分布"
            else:
                foot += "；该物种未与样品信息匹配，未绘制理论同位素包络"
        elif env is not None:
            foot += "；橙色：理论同位素包络（计算值，仅供比对）"
        fig.text(0.01, 0.0, foot, ha="left", va="top", fontsize=5.5, color="#868e96",
                 parse_math=False)
        return fig


# ------------------------------------------------------------------ dispatch
def polymer_figure(block: dict, max_series: int = 6):
    """The polymer series (results.json ``polymer``): each series' chain-length distribution
    (its signal by n, or by k where its end group is unknown; with its ion forms counted in where
    they were), and the Kendrick mass defect of every species on the first unit's scale, the
    series' members coloured as their series."""
    with _style():
        series = [s for s in block.get("series") or [] if s.get("form_of") is None][:max_series]
        fig = _figure(6.5)
        ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1.3, 1.0], "wspace": 0.3})
        colour = {}
        if not series:
            _empty(ax1)
        for i, s in enumerate(series):
            c = _COLORS[i % len(_COLORS)]
            colour[s.get("id")] = c
            wf = s.get("with_forms") or {}
            rows = wf.get("members") or s.get("members") or []
            x = [r.get("n") if r.get("n") is not None else r.get("k", 0) for r in rows]
            if s.get("units") and rows and rows[0].get("composition") is not None:
                x = [r.get("n") for r in rows]
            y = np.array([r.get("amount") or 0.0 for r in rows], float)
            tot = float(y.sum()) or 1.0
            eg = (s.get("end_group") or {}).get("id") or "?"
            ax1.plot(x, 100.0 * y / tot, "o-", color=c, ms=2.5, lw=0.9,
                     label=f"{s.get('id')} {s.get('unit')} {eg}")
        ax1.set_xlabel("聚合度 n")
        ax1.set_ylabel("信号 %（系列内）")
        if series:
            _legend(ax1, "系列")
        for s in block.get("series") or []:  # a series' ion forms in its colour
            if s.get("form_of") in colour:
                colour[s.get("id")] = colour[s["form_of"]]
        kmd = block.get("kmd") or {}
        pts = kmd.get("points") or []
        if pts:
            arr = np.array([[p[1], p[2], p[3]] for p in pts], float)
            own = [p[4] for p in pts]
            size = 4 + 30 * np.sqrt(arr[:, 2] / max(float(arr[:, 2].max()), 1e-12))
            cols = [colour.get(o, _ALL_IONS) for o in own]
            ax2.scatter(arr[:, 0], arr[:, 1], s=size, c=cols, linewidths=0)
            ax2.set_xlabel("质量 (Da)")
            ax2.set_ylabel(f"Kendrick 质量亏损（{kmd.get('unit')}）")
        else:
            _empty(ax2)
        return fig


FIGURES = ("overview", "eic", "spectrum")


def figure_bytes(which: str, bundle: dict, species_id=None, fmt: str = "png",
                 review: dict | None = None, target: dict | None = None,
                 match: dict | None = None, dpi: int | None = None) -> bytes:
    """One figure as PNG or SVG bytes: ``which`` "overview", "eic" or "spectrum" (the last two
    of species ``species_id``)."""
    if which == "overview":
        fig = overview_figure(bundle, review)
    elif which in ("eic", "spectrum"):
        if species_id is None or not (bundle.get("species") or {}).get(str(species_id)):
            raise ValueError(f"没有物种 {species_id!r} / no species {species_id!r}")
        fig = (species_eic_figure(bundle, species_id, review) if which == "eic"
               else species_spectrum_figure(bundle, species_id, review, target, match))
    else:
        raise ValueError(f"未知的图 {which!r} / unknown figure {which!r}; one of "
                         + ", ".join(FIGURES))
    return render(fig, fmt, dpi)

"""Example spectra and chromatograms for the web guide's page of judgements
(web/app/docs/judgements.md): for each judgement with something to see, a typical case (正例)
beside a look-alike that does not warrant it or calls for another reading (反例).

The traces are made here from the package's isotope patterns, proton and adduct masses and simple
peak shapes; no run data is read. Masses are a 20-mer DNA (about 6795 Da, negative ions) unless a
panel says otherwise.

    python scripts/plot_judgement_examples.py web/app/docs/figures             # every figure
    python scripts/plot_judgement_examples.py web/app/docs/figures delta-named # some of them

Each figure is written as judge_<anchor>.png, <anchor> being the heading's anchor on the page.
The Chinese labels need the WenQuanYi Zen Hei font (fonts-wqy-zenhei).
"""
import io
import logging
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

from lcmsdeconv.chem.classes import class_isotope_pattern  # noqa: E402

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

# the guide's chart colours (light surface): series in fixed order, text in ink
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, MUTED, GRID, SURF, BAND = "#0b0b0b", "#52514e", "#8a8985", "#e4e3df", "#fcfcfb", "#ecebe7"
plt.rcParams.update({
    "font.family": "WenQuanYi Zen Hei", "axes.unicode_minus": False, "font.size": 9,
    "axes.edgecolor": INK2, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.facecolor": SURF,
    "figure.facecolor": SURF, "savefig.facecolor": SURF, "axes.titlesize": 9.5,
    "axes.titlecolor": INK, "legend.frameon": False, "legend.fontsize": 8,
})
DPI = 100
WIDTH = 10.4

PROTON = 1.007276
NEUTRON = 1.003355
NA, K, TEA, NH4, OX = 21.98194, 37.95588, 101.19, 17.02655, 15.99491
M = 6795.42          # the main species (average mass)
N1 = M - 304.20      # n-1 (dT)
CHARGES = {4: 0.42, 5: 0.75, 6: 1.0, 7: 0.92, 8: 0.62, 9: 0.36, 10: 0.18}
RNG = np.random.default_rng(20261216)


# ---------------------------------------------------------------------------- traces
def pattern(mass, cls="dna", floor=0.01):
    """Isotope peaks of a species of average mass ``mass``: (masses, heights, max 1)."""
    p = class_isotope_pattern(mass, cls)
    a = p.abundances / p.abundances.max()
    m = p.masses - p.average_mass + mass
    keep = a >= floor
    return m[keep], a[keep]


def mz(mass, z):
    """m/z of a negative ion [M - zH]z-."""
    return (mass - z * PROTON) / z


def gauss(x, centres, heights, fwhm):
    s = np.asarray(fwhm, float) / 2.3548
    y = np.zeros_like(x, dtype=float)
    for c, h, w in np.broadcast(centres, heights, s):
        y += h * np.exp(-0.5 * ((x - c) / w) ** 2)
    return y


def state(x, mass, z, amp=1.0, resolved=True, cls="dna", R=25000.0, width_da=1.6):
    """One charge state, its highest point ``amp``: resolved isotope peaks (resolving power R)
    or an unresolved envelope."""
    m, a = pattern(mass, cls)
    c = mz(m, z)
    fwhm = c.mean() / R if resolved else width_da / z
    fine = np.linspace(c.min() - 2 * fwhm, c.max() + 2 * fwhm, 4000)
    top = gauss(fine, c, a, fwhm).max()
    return gauss(x, c, amp * a / top, fwhm)


def ladder(x, mass, amp=1.0, charges=None, resolved=False, **kw):
    y = np.zeros_like(x, dtype=float)
    for z, f in (CHARGES if charges is None else charges).items():
        y += state(x, mass, z, amp * f, resolved=resolved, **kw)
    return y


def noise(x, level=0.01, seed=None):
    r = np.random.default_rng(seed) if seed is not None else RNG
    return np.abs(r.normal(0, level, len(x)))


def peak(t, rt, sigma=0.03, amp=1.0, tail=1.0):
    """A chromatographic peak: Gaussian, its trailing side ``tail`` times wider."""
    s = np.where(t < rt, sigma, sigma * tail)
    return amp * np.exp(-0.5 * ((t - rt) / s) ** 2)


def teeth(mass, z, cls="dna"):
    m, a = pattern(mass, cls, floor=0.05)
    return mz(m, z), a


# ---------------------------------------------------------------------------- layout
def figure(rows=1, heights=None, wspace=0.16, hspace=0.5):
    heights = heights or [2.3] * rows
    h = sum(heights) + 0.62 + 0.45 * (rows - 1)
    fig = plt.figure(figsize=(WIDTH, h), dpi=DPI)
    gs = fig.add_gridspec(rows, 2, height_ratios=heights, wspace=wspace, hspace=hspace,
                          left=0.055, right=0.99, top=1 - 0.36 / h, bottom=0.5 / h)
    return fig, gs


def subaxes(fig, cell, n, wspace=0.16, sharey=True):
    sg = cell.subgridspec(1, n, wspace=wspace)
    axs = [fig.add_subplot(sg[0, i]) for i in range(n)]
    if sharey:
        for ax in axs[1:]:
            ax.sharey(axs[0])
    return axs


def heading(ax, kind, text):
    """Column title: 正例 or 反例 and what the panel shows."""
    ax.set_title(f"{kind}：{text}", loc="left", fontweight="bold", pad=7)


def style(ax, xlabel=None, ylabel="强度", ylim=None, yticks=False, grid=True):
    if xlabel:
        ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel or "")
    if not yticks:
        ax.set_yticks([])
    if ylim is not None:
        ax.set_ylim(*ylim)
    if grid:
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
    ax.tick_params(length=3, labelsize=8)


def note(ax, x, y, text, ha="left", va="bottom", color=INK2, size=8, **kw):
    ax.text(x, y, text, ha=ha, va=va, color=color, fontsize=size, **kw)


def comb(ax, xs, color=BLUE, top=1.0, ls=(0, (3, 2)), lw=0.8, alpha=0.8):
    for x in np.atleast_1d(xs):
        ax.axvline(x, ymax=top, color=color, ls=ls, lw=lw, alpha=alpha, zorder=0)


def trace(ax, x, y, color=INK2, lw=1.2, label=None, fill=False, **kw):
    ax.plot(x, y, color=color, lw=lw, label=label, **kw)
    if fill:
        ax.fill_between(x, y, color=color, alpha=0.12, lw=0)


def legend(ax, loc="upper right", **kw):
    ax.legend(loc=loc, handlelength=1.6, borderaxespad=0.2, **kw)


def save(fig, path: Path):
    """PNG with a 256-colour palette (the guide carries its pictures inline)."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=DPI)
    plt.close(fig)
    buf.seek(0)
    im = Image.open(buf).convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    im.save(path, optimize=True)


FIGS = {}


def fig_(anchor):
    def reg(fn):
        FIGS[anchor] = fn
        return fn
    return reg


# ---------------------------------------------------------------------------- 物种是什么
def mass_axis(ax, lo, hi, items, theory=None, width=1.4):
    x = np.linspace(lo, hi, 4000)
    y = gauss(x, [m for m, _, _ in items], [h for _, h, _ in items], width) + noise(x, 0.006)
    trace(ax, x, y, INK2, fill=True)
    for m, h, label in items:
        if label:
            note(ax, m, h + 0.03, label, ha="center")
    if theory is not None:
        ax.axvline(theory, color=BLUE, ls=(0, (4, 2)), lw=1.0)
        note(ax, theory + 6, 1.13, f"理论值 {theory:.1f}", color=BLUE)
    style(ax, "中性质量 (Da)", ylim=(0, 1.25))


@fig_("main-component")
def _main_component():
    fig, gs = figure(1)
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    mass_axis(a, 6420, 7160, [(M, 1.0, "主成分"), (N1, 0.12, "n-1"), (M + NA, 0.16, "+Na"),
                              (M + 313.2, 0.05, "n+1")], theory=M)
    heading(a, "正例", "最强物种的质量与理论值相符")
    other = 7023.6
    mass_axis(b, 6420, 7160, [(other, 1.0, "软件所取的主成分（最强）"), (M, 0.42, ""),
                              (N1, 0.06, "")], theory=M)
    heading(b, "反例", "最强的是另一个分子，样品分子反而较弱")
    return fig


def spectrum(ax, x, parts, level=0.008, xlabel="m/z", ylim=None, ylabel="强度"):
    """The summed spectrum (grey) with each part drawn in its colour: parts [(y, colour)]."""
    total = sum(p[0] for p in parts) + noise(x, level)
    trace(ax, x, total, MUTED, lw=0.9)
    for y, color in parts:
        if color:
            trace(ax, x, y, color, lw=1.0)
    style(ax, xlabel, ylabel=ylabel, ylim=ylim if ylim else (0, max(1.0, total.max()) * 1.2))
    return total


def eic_row(ax, t, traces, xlabel="保留时间 (min)", norm=True):
    for y, color, label in traces:
        trace(ax, t, y / (y.max() if norm else 1), color, label=label, lw=1.4)
    style(ax, xlabel, "各自归一化" if norm else "强度", ylim=(0, 1.2))
    legend(ax)


@fig_("delta-named")
def _delta_named():
    fig, gs = figure(2, [2.2, 1.7])
    x = np.linspace(640, 1760, 9000)
    t = np.linspace(3.4, 4.6, 600)
    main = ladder(x, M)
    a = fig.add_subplot(gs[0, 0])
    spectrum(a, x, [(main, BLUE), (ladder(x, N1, 0.15), ORANGE)])
    note(a, mz(N1, 6), 0.22, "n-1", ha="center", color=ORANGE)
    heading(a, "正例", "n-1 在各电荷态都出现，并在主峰前洗脱")
    e = fig.add_subplot(gs[1, 0])
    eic_row(e, t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "主成分"),
                   (peak(t, 3.86, 0.035, tail=1.3), ORANGE, "n-1")])
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(main, BLUE), (state(x, N1, 6, 0.22, resolved=False), ORANGE)])
    note(b, mz(N1, 6), 0.27, "只在 z = 6 有", ha="center", color=ORANGE)
    heading(b, "反例", "只在一个电荷态出现，与主成分完全同步")
    f = fig.add_subplot(gs[1, 1])
    eic_row(f, t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "主成分"),
                   (peak(t, 4.0, 0.035, tail=1.3) * 0.98, ORANGE, "“n-1”")])
    return fig


@fig_("delta-unknown")
def _delta_unknown():
    fig, gs = figure(2, [2.2, 1.7])
    x = np.linspace(1110, 1170, 6000)
    t = np.linspace(3.4, 4.8, 600)
    a = fig.add_subplot(gs[0, 0])
    other = M + 57.02
    spectrum(a, x, [(state(x, M, 6, resolved=False), BLUE),
                    (state(x, other, 6, 0.22, resolved=False), ORANGE)])
    note(a, mz(other, 6), 0.28, "+57.0 Da", ha="center", color=ORANGE)
    heading(a, "正例", "自己的包络、单独洗脱：另一分子或工艺杂质")
    e = fig.add_subplot(gs[1, 0])
    eic_row(e, t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "主成分"),
                   (peak(t, 4.32, 0.04, tail=1.3), ORANGE, "+57.0 Da")])
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(state(x, M, 6, resolved=False), BLUE),
                    (state(x, M + TEA, 6, 0.25, resolved=False), ORANGE)])
    note(b, mz(M + TEA, 6), 0.31, "+101.2 Da（≈ TEA）", ha="center", color=ORANGE)
    heading(b, "反例", "紧随母体、完全同步：方法未列出的加合物")
    f = fig.add_subplot(gs[1, 1])
    eic_row(f, t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "主成分"),
                   (peak(t, 4.0, 0.035, tail=1.3), ORANGE, "+101.2 Da")])
    return fig


def dimer_panel(ax, odd):
    x = np.linspace(640, 1760, 9000)
    D = 2 * M
    dz = {9: 0.10, 11: 0.12, 13: 0.10, 15: 0.06} if odd else {}
    spectrum(ax, x, [(ladder(x, M), BLUE), (ladder(x, D, 1.0, dz), ORANGE)], ylim=(0, 1.32))
    for z in range(9, 17):
        p = mz(D, z)
        if z % 2 == 0:
            ax.plot(p, 1.2, "v", color=MUTED, ms=6)
        else:
            ax.plot(p, 1.2, "v", color=ORANGE, ms=7, mfc=ORANGE if odd else "none")
    note(ax, 650, 1.25, "▼ 二倍质量各电荷态的位置（灰：与主成分重合；空心：此处无信号）", size=7.5)


@fig_("dimer-of-main")
def _dimer():
    fig, gs = figure(1, [2.5])
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    dimer_panel(a, True)
    heading(a, "正例", "奇数电荷态落在主成分各峰之间：真二聚体")
    dimer_panel(b, False)
    heading(b, "反例", "只在与主成分重合处有信号：谐波读数")
    return fig


def zooms(fig, cell, zs, centre_mass, half_da, build, ylim=(0, 1.3)):
    """Small multiples around the m/z of ``centre_mass`` at charges ``zs``; ``build(ax, x, z)``."""
    axs = subaxes(fig, cell, len(zs))
    for ax, z in zip(axs, zs):
        c = mz(centre_mass, z)
        x = np.linspace(c - half_da / z, c + half_da / z, 2500)
        build(ax, x, z)
        style(ax, "m/z", ylabel="强度" if ax is axs[0] else None, ylim=ylim)
        ax.text(0.03, 0.95, f"z = {z}", transform=ax.transAxes, va="top", color=INK, fontsize=8.5)
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(3, prune="both"))
    return axs


@fig_("adduct-form-of")
def _adduct_form():
    fig, gs = figure(2, [2.1, 1.6])
    t = np.linspace(3.4, 4.8, 600)

    def good(ax, x, z):
        spectrum(ax, x, [(state(x, M, z, resolved=False), BLUE),
                         (state(x, M + NA, z, 0.2, resolved=False), ORANGE)], 0.006, ylim=(0, 1.3))
        note(ax, mz(M + NA, z), 0.27, "+Na", ha="center", color=ORANGE)

    axs = zooms(fig, gs[0, 0], (5, 6, 7), M + 10, 40, good)
    heading(axs[0], "正例", "每个电荷态旁都有 +Na，且同步洗脱")
    eic_row(fig.add_subplot(gs[1, 0]), t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "母体"),
                                           (peak(t, 4.0, 0.035, tail=1.3), ORANGE, "+Na 形式")])

    def bad(ax, x, z):
        parts = [(state(x, M, z, resolved=False), BLUE)]
        if z == 6:
            parts.append((state(x, M + NA, z, 0.35, resolved=False), ORANGE))
            note(ax, mz(M + NA, z), 0.42, "只此一处", ha="center", color=ORANGE)
        spectrum(ax, x, parts, 0.006, ylim=(0, 1.3))

    axs = zooms(fig, gs[0, 1], (5, 6, 7), M + 10, 40, bad)
    heading(axs[0], "反例", "只在一个电荷态出现、洗脱不同：不是加合物形式")
    eic_row(fig.add_subplot(gs[1, 1]), t, [(peak(t, 4.0, 0.035, tail=1.3), BLUE, "母体"),
                                           (peak(t, 4.3, 0.04, tail=1.2), ORANGE, "该峰")])
    return fig


# ---------------------------------------------------------------------------- 电荷态
def resolved_state(ax, x, mass, z, amp=1.0, color=BLUE):
    y = state(x, mass, z, amp)
    return y, color


def comb_teeth(ax, mass, z, color=BLUE, top=0.86):
    c, _ = teeth(mass, z)
    comb(ax, c, color, top=top)


@fig_("charges-confirmed")
def _charges_confirmed():
    fig, gs = figure(1, [2.5])

    def good(ax, x, z):
        spectrum(ax, x, [(state(x, M, z, 1.0 if z == 5 else 0.8), BLUE)], 0.008, ylim=(0, 1.3))
        comb_teeth(ax, M, z)

    axs = zooms(fig, gs[0, 0], (5, 6), M, 7, good)
    heading(axs[0], "正例", "两个电荷态的同位素峰都落在梳齿上，峰高相似")
    note(axs[0], 0.97, 0.95, "参照态", ha="right", va="top", transform=axs[0].transAxes)

    def bad(ax, x, z):
        if z == 5:
            parts = [(state(x, M, z), BLUE)]
        else:
            parts = [(state(x, M + 2.5, z, 0.7), ORANGE)]
        spectrum(ax, x, parts, 0.008, ylim=(0, 1.3))
        comb_teeth(ax, M, z)

    axs = zooms(fig, gs[0, 1], (5, 6), M, 7, bad)
    heading(axs[0], "反例", "z = 6 处的峰落在梳齿之间：是另一个物种")
    note(axs[0], 0.97, 0.95, "参照态", ha="right", va="top", transform=axs[0].transAxes)
    return fig


@fig_("charge-unconfirmed")
def _charge_unconfirmed():
    fig, gs = figure(1, [2.5])
    other = 8 * mz(M, 7) + 8 * PROTON - 0.4      # a co-eluting species whose z = 8 lands there

    def good(ax, x, z):
        if z == 5:
            parts = [(state(x, M, z), BLUE)]
        else:
            parts = [(state(x, M, z, 0.12), BLUE), (state(x, other, 8, 0.6), ORANGE)]
        spectrum(ax, x, parts, 0.008, ylim=(0, 1.3))
        comb_teeth(ax, M, z)

    axs = zooms(fig, gs[0, 0], (5, 7), M, 7, good)
    heading(axs[0], "正例", "z = 7 的峰间距更密：是共洗脱物种的 z = 8")
    note(axs[0], 0.97, 0.95, "参照态", ha="right", va="top", transform=axs[0].transAxes)

    def bad(ax, x, z):
        parts = [(state(x, M, z, 1.0 if z == 5 else 0.55), BLUE)]
        if z == 7:
            c, _ = teeth(M, z)
            parts.append((gauss(x, [c[4]], [0.22], c[4] / 25000), ORANGE))
        spectrum(ax, x, parts, 0.008, ylim=(0, 1.3))
        comb_teeth(ax, M, z)

    axs = zooms(fig, gs[0, 1], (5, 7), M, 7, bad)
    heading(axs[0], "反例", "峰都在梳齿上，只有一个峰被叠高：审阅时可确认")
    note(axs[0], 0.97, 0.95, "参照态", ha="right", va="top", transform=axs[0].transAxes)
    return fig


def scan_range(ax, lo, hi, xlo, xhi):
    for a, b in ((xlo, lo), (hi, xhi)):
        if b > a:
            ax.axvspan(a, b, color=BAND, lw=0, zorder=0)
    note(ax, hi + 8, 1.12, "扫描范围外", size=7.5)


@fig_("charge-untested")
def _charge_untested():
    fig, gs = figure(1, [2.4])
    x = np.linspace(560, 2320, 12000)
    a = fig.add_subplot(gs[0, 0])
    y = ladder(x, M)
    y[x > 2000] = 0
    spectrum(a, x, [(y, BLUE)], ylim=(0, 1.3))
    scan_range(a, 600, 2000, 560, 2320)
    a.plot(mz(M, 3), 0.15, "v", color=BLUE, mfc="none", ms=8)
    note(a, mz(M, 3), 0.2, "z = 3 应在此\n（无数据，未检验）", ha="center")
    heading(a, "正例", "未检验的电荷态在扫描范围外，份额为零")
    b = fig.add_subplot(gs[0, 1])
    big = 4 * 1999.6 + 4 * PROTON
    share = {4: 1.0, 5: 0.55, 6: 0.3, 7: 0.15}
    y = ladder(x, big, 1.0, share)
    y[x > 2000] = 0
    spectrum(b, x, [(y, BLUE)], ylim=(0, 1.3))
    scan_range(b, 600, 2000, 560, 2320)
    ins = b.inset_axes([0.42, 0.45, 0.3, 0.42])
    xi = np.linspace(1996, 2004, 1500)
    yi = state(xi, big, 4, resolved=False)
    ins.axvspan(2000, 2004, color=BAND, lw=0)
    trace(ins, xi[xi <= 2000], yi[xi <= 2000], BLUE)
    trace(ins, xi[xi > 2000], yi[xi > 2000], BLUE, ls=(0, (2, 2)), lw=0.9)
    style(ins, None, None, ylim=(0, 1.15), grid=False)
    ins.set_xticks([1997, 2000, 2003])
    note(ins, 0.03, 0.95, "z = 4：一半落在范围外", va="top", transform=ins.transAxes, size=7.5)
    heading(b, "反例", "份额大的电荷态被扫描上限截断：未检验但应查看")
    return fig


@fig_("charge-check-not-made")
def _check_not_made():
    fig, gs = figure(1, [2.3])
    z = 6
    c = mz(M, z)
    x = np.linspace(c - 1.3, c + 1.3, 3000)
    a = fig.add_subplot(gs[0, 0])
    m, h = pattern(M)
    cc = mz(m, z)
    sel = (cc > x[0]) & (cc < x[-1])
    a.vlines(cc[sel], 0, h[sel], color=BLUE, lw=1.6)
    style(a, "m/z", ylim=(0, 1.3))
    note(a, 0.03, 0.95, "质心数据：每个峰只剩一根竖线", va="top", transform=a.transAxes)
    heading(a, "正例", "质心数据，无法比对同位素峰形")
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(state(x, M, z), BLUE)], 0.006, ylim=(0, 1.3))
    comb_teeth(b, M, z)
    note(b, 0.03, 0.95, "剖面数据，同位素已分开", va="top", transform=b.transAxes)
    heading(b, "反例", "剖面数据：可以检验；未做时多因只有一个电荷态")
    return fig


@fig_("atypical-envelope")
def _atypical():
    fig, gs = figure(1, [2.4])
    z = 6
    c = mz(M, z)
    x = np.linspace(c - 1.6, c + 1.6, 3000)
    m, h = pattern(M)
    cc = mz(m, z)
    for col, extra in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        parts = [(state(x, M, z), BLUE)]
        if extra:
            parts.append((state(x, M + 3.5, z, 0.75), ORANGE))
        spectrum(ax, x, parts, 0.006, ylim=(0, 1.55))
        comb_teeth(ax, M, z)
        sel = (cc > x[0]) & (cc < x[-1])
        ax.plot(cc[sel], h[sel], "o", mfc="none", mec=INK, ms=5, label="理论包络（峰顶）")
        legend(ax)
    axs = fig.axes
    heading(axs[0], "正例", "两个峰顶、梳齿间也有峰：另一物种与之重叠")
    heading(axs[1], "反例", "峰顶与理论包络一致：包络典型")
    return fig


@fig_("no-second-charge-state")
def _no_second():
    fig, gs = figure(2, [2.2, 1.6])
    x = np.linspace(640, 1760, 9000)
    t = np.linspace(3.6, 4.4, 400)
    lone = 6220.3
    a = fig.add_subplot(gs[0, 0])
    spectrum(a, x, [(ladder(x, M), BLUE), (state(x, lone, 5, 0.3, resolved=False), ORANGE)],
             ylim=(0, 1.3))
    for z in (4, 6, 7, 8):
        a.plot(mz(lone, z), 0.16, "v", color=ORANGE, mfc="none", ms=7)
    note(a, mz(lone, 5), 0.34, "只有这一个", ha="center", color=ORANGE)
    heading(a, "正例", "其他电荷态位置（空心）都没有信号，色谱只是尖刺")
    e = fig.add_subplot(gs[1, 0])
    spike = peak(t, 4.02, 0.006) + noise(t, 0.05, 3)
    eic_row(e, t, [(spike, ORANGE, "该物种")])
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(ladder(x, M), BLUE),
                    (ladder(x, lone, 0.3, {4: 0.25, 5: 1.0, 6: 0.6, 7: 0.3}, resolved=False), ORANGE)],
             ylim=(0, 1.3))
    for z in (4, 6, 7):
        b.plot(mz(lone, z), 0.3 * {4: 0.25, 6: 0.6, 7: 0.3}[z] + 0.08, "v", color=ORANGE, ms=7)
    heading(b, "反例", "其他电荷态处有弱信号、色谱峰形完整：多为真实物种")
    f = fig.add_subplot(gs[1, 1])
    eic_row(f, t, [(peak(t, 4.05, 0.03, tail=1.3) + noise(t, 0.02, 4), ORANGE, "该物种")])
    return fig


@fig_("one-state-isotope-charge")
def _one_state():
    fig, gs = figure(1, [2.3])
    z = 5
    c = mz(M, z)
    x = np.linspace(c - 1.9, c + 2.3, 3000)
    a = fig.add_subplot(gs[0, 0])
    spectrum(a, x, [(state(x, M, z), BLUE)], 0.006, ylim=(0, 1.3))
    comb_teeth(a, M, z)
    note(a, 0.03, 0.95, f"间距 {NEUTRON / 5:.4f} = 1.00336 / 5", va="top", transform=a.transAxes)
    heading(a, "正例", "峰间距与所读电荷（z = 5）一致")
    b = fig.add_subplot(gs[0, 1])
    m4 = 4 * c + 4 * PROTON
    spectrum(b, x, [(state(x, m4, 4), ORANGE)], 0.006, ylim=(0, 1.3))
    cz, _ = teeth(M, z)
    comb(b, cz, BLUE, top=0.86)
    note(b, 0.03, 0.95, f"实际间距 {NEUTRON / 4:.4f}：是 z = 4", va="top", transform=b.transAxes)
    heading(b, "反例", "梳齿（z = 5）越走越偏：电荷读错")
    return fig


@fig_("mass-spread")
def _mass_spread():
    fig, gs = figure(1, [2.3])
    zs = np.array([4, 5, 6, 7, 8, 9])
    for col, dev in ((0, [2.1, -3.0, 1.4, 46.0, -2.2, 3.5]), (1, [2.1, -3.0, 1.4, -1.0, -2.2, 3.5])):
        ax = fig.add_subplot(gs[0, col])
        ax.axhspan(-20, 20, color=BAND, lw=0)
        ax.axhline(0, color=MUTED, lw=0.8)
        ax.plot(zs, dev, "o", color=BLUE, ms=8, mec=SURF, mew=1.5)
        style(ax, "电荷态 z", "与物种质量之差 (ppm)", ylim=(-30, 55), yticks=True)
        ax.set_xticks(zs)
        note(ax, 3.75, 21, "±20 ppm")
    axs = fig.axes
    note(axs[0], 7.15, 46, "z = 7 有重叠", va="center")
    heading(axs[0], "正例", "偏差集中在一个电荷态（该处有别的离子重叠）")
    heading(axs[1], "反例", "各电荷态一致，相差都小于 20 ppm：不作标记")
    return fig


# ---------------------------------------------------------------------------- 加合物形式
T = np.linspace(3.4, 4.8, 600)


def lc(rt=4.0, amp=1.0, sigma=0.035):
    return peak(T, rt, sigma, amp, tail=1.3)


def zx(lo, hi, z=6, pad=12.0, n=5000):
    """m/z axis at charge ``z`` covering neutral masses lo..hi with ``pad`` Da either side."""
    return np.linspace(mz(lo - pad, z), mz(hi + pad, z), n)


def spec_eic(fig, gs, col, top, eics, kind, title):
    """A spectrum panel (drawn by ``top(ax)``) above the chromatograms of what it shows."""
    a = fig.add_subplot(gs[0, col])
    top(a)
    heading(a, kind, title)
    eic_row(fig.add_subplot(gs[1, col]), T, eics)
    return a


def base_and(x, z, mass, amp, color=ORANGE, label=None, at=None, name="本物种"):
    def draw(ax):
        spectrum(ax, x, [(state(x, M, z, resolved=False), BLUE),
                         (state(x, mass, z, amp, resolved=False), color)], 0.006, ylim=(0, 1.3))
        if label:
            note(ax, mz(mass, z) if at is None else at, amp + 0.06, label, ha="center", color=color)
        note(ax, mz(M, z), 1.05, name, ha="center", color=BLUE)
    return draw


@fig_("forms-folded")
def _forms_folded():
    fig, gs = figure(2, [2.0, 1.6])
    x = zx(M, M + NA)
    spec_eic(fig, gs, 0, base_and(x, 6, M + NA, 0.25, label="+Na（曾另行报告）"),
             [(lc(), BLUE, "本物种"), (lc(amp=0.25), ORANGE, "+Na 形式")],
             "正例", "并入的 +Na 形式与本物种同步洗脱")
    spec_eic(fig, gs, 1, base_and(x, 6, M + NA, 0.25, label="+Na 位置的峰"),
             [(lc(), BLUE, "本物种"), (lc(4.2, 0.25, 0.04), ORANGE, "该峰")],
             "反例", "该峰晚 0.2 min 洗脱：不是加合物形式，不应并入")
    return fig


@fig_("forms-read-off")
def _forms_read_off():
    fig, gs = figure(1, [2.5])
    z = 6
    form = M + K
    c = mz(form, z)
    x = np.linspace(c - 1.5, c + 1.7, 4000)
    m, h = pattern(form)
    cc = mz(m, z)
    sel = (cc > x[0]) & (cc < x[-1])
    for col, shift in ((0, NEUTRON), (1, 1.45)):
        ax = fig.add_subplot(gs[0, col])
        spectrum(ax, x, [(state(x, form + shift, z, 0.8), ORANGE)], 0.006, ylim=(0, 1.3))
        comb_teeth(ax, form, z)
        ax.plot(cc[sel], 0.8 * h[sel], "o", mfc="none", mec=INK, ms=5, label="+K 应有的包络")
        legend(ax)
        note(ax, 0.03, 0.95, f"读数 +{shift:.2f} Da", va="top", transform=ax.transAxes, color=ORANGE)
    axs = fig.axes
    heading(axs[0], "正例", "峰仍在 +K 的梳齿上，整体右移一齿：同一形式读偏")
    heading(axs[1], "反例", "峰落在梳齿之间：不是 +K，是另一杂质")
    return fig


def ladder_bars(ax, items, predicted=None, top=0.34):
    """Deconvolved neutral-mass peaks relative to the base form: items [(mass, height, colour,
    label)]; ``predicted`` (mass, height) is drawn hollow."""
    x = np.linspace(M - 10, M + 78, 4000)
    for m, hgt, color, label in items:
        y = gauss(x, [m], [hgt], 1.3)
        trace(ax, x, np.minimum(y, top * 0.97), color, fill=True)
        if label and hgt > top:
            note(ax, m + 2.5, top * 0.9, label, color=INK2)
        elif label:
            note(ax, m, hgt + 0.012, label, ha="center", color=INK2)
    if predicted is not None:
        pm, ph = predicted
        ax.plot([pm - 1.6, pm + 1.6], [ph, ph], color=INK, lw=1.2, ls=(0, (2, 1.5)))
        note(ax, pm + 2, ph - 0.004, "预测", va="center", color=INK)
    style(ax, "中性质量 (Da)", "相对基础形式", ylim=(0, top), yticks=True)
    ax.set_xticks([M, M + NA, M + 2 * NA], ["M", "+Na", "+2Na"])


@fig_("forms-kept-out")
def _forms_kept_out():
    fig, gs = figure(1, [2.5])
    p = 0.2 ** 2
    for col, obs in ((0, 0.18), (1, 0.05)):
        ax = fig.add_subplot(gs[0, col])
        ladder_bars(ax, [(M, 1.0, BLUE, "基础形式 1.00（截断）"), (M + NA, 0.2, BLUE, "+Na 0.20"),
                         (M + 2 * NA, obs, ORANGE, f"+2Na 实测 {obs:.2f}")],
                    predicted=(M + 2 * NA, p))
    axs = fig.axes
    note(axs[0], 0.99, 0.95, "预测 = 0.20² = 0.04\n实测 / 预测 = 4.5 > 3", ha="right", va="top",
         transform=axs[0].transAxes)
    note(axs[1], 0.99, 0.95, "预测 = 0.20² = 0.04\n实测 / 预测 = 1.25", ha="right", va="top",
         transform=axs[1].transAxes)
    heading(axs[0], "正例", "+2Na 远超按 +Na 推算的量：不计入合并量")
    heading(axs[1], "反例", "+2Na 与推算相近：计入合并量")
    return fig


@fig_("form-ambiguous")
def _form_ambiguous():
    fig, gs = figure(2, [2.0, 1.6])
    x = zx(M, M + 17)
    obs = M + 16.0

    def top(ax):
        base_and(x, 6, obs, 0.3, name="母体")(ax)
        for d, label, dy in ((OX, "+O 15.99", 0.62), (NH4 - NEUTRON, "+NH4 错一个同位素 16.02", 0.48)):
            ax.axvline(mz(M + d, 6), ymax=dy / 1.3, color=INK2, lw=0.8, ls=(0, (3, 2)))
            note(ax, mz(M + d, 6) + 0.25, dy - 0.05, label, size=7.5)

    spec_eic(fig, gs, 0, top, [(lc(), BLUE, "母体"), (lc(4.07, 0.3, 0.04), ORANGE, "该物种")],
             "正例", "与母体稍有分离：是氧化杂质")
    spec_eic(fig, gs, 1, top, [(lc(), BLUE, "母体"), (lc(amp=0.3), ORANGE, "该物种")],
             "反例", "与母体完全同步：是 +NH4 加合物形式")
    return fig


@fig_("form-too-strong")
def _form_too_strong():
    fig, gs = figure(2, [2.0, 1.6])
    x = zx(M, M + TEA)
    spec_eic(fig, gs, 0, base_and(x, 6, M + TEA, 0.7, label="+TEA 位置，0.70 倍", name="“母体”"),
             [(lc(), BLUE, "“母体”"), (lc(4.28, 0.7, 0.04), ORANGE, "该物种")],
             "正例", "强度为“母体”的 0.7 倍、单独洗脱：独立物种")
    spec_eic(fig, gs, 1, base_and(x, 6, M + TEA, 0.12, label="0.12 倍", name="母体"),
             [(lc(), BLUE, "母体"), (lc(amp=0.12), ORANGE, "+TEA 形式")],
             "反例", "只有 0.12 倍且同步：是加合物形式（不会有此标记）")
    return fig


@fig_("shared-adducts-out")
def _shared_adducts_out():
    fig, gs = figure(1, [2.5])
    z = 6
    for col, weak in ((0, M - NA + 0.4), (1, M - 64.0)):
        ax = fig.add_subplot(gs[0, col])
        x = zx(M - 70, M + 8, z)
        parts = [(state(x, M, z, resolved=False), BLUE),
                 (state(x, weak, z, 0.3, resolved=False), ORANGE)]
        if col == 1:
            parts.append((state(x, weak + NA, z, 0.05, resolved=False), ORANGE))
        spectrum(ax, x, parts, 0.006, ylim=(0, 1.3))
        note(ax, mz(M, z) + 0.5, 0.8, "强物种", color=BLUE)
        note(ax, mz(weak, z), 0.36, "弱物种", ha="center", color=ORANGE)
        p = mz(weak + NA, z)
        ax.plot(p, 1.17 if col == 0 else 0.13, "v", color=ORANGE, mfc="none", ms=8)
        note(ax, p, 1.2 if col == 0 else 0.16, "弱物种的 +Na 列", ha="center", color=ORANGE,
             size=7.5)
    axs = fig.axes
    heading(axs[0], "正例", "弱物种的 +Na 列落在强物种包络上：已剔除")
    heading(axs[1], "反例", "+Na 列处没有别的包络：保留")
    return fig


@fig_("adduct-bound")
def _adduct_bound():
    fig, gs = figure(2, [2.0, 1.6])

    def top(ax):
        x = np.linspace(M - 10, M + 50, 4000)
        trace(ax, x, np.minimum(gauss(x, [M], [1.0], 1.3), 0.4 * 0.97), BLUE, fill=True)
        kx = M + K
        yk = gauss(x, [kx], [0.3], 1.3)
        trace(ax, x, np.minimum(yk, 0.1), BLUE, fill=True)
        ax.fill_between(x, 0.1, yk, where=yk > 0.1, color=ORANGE, alpha=0.35, lw=0)
        trace(ax, x, yk, ORANGE, lw=1.0)
        ax.axhline(0.1, color=INK, lw=0.9, ls=(0, (4, 2)))
        note(ax, M + 49, 0.105, "区域上限 0.10", ha="right", color=INK)
        note(ax, kx + 2, 0.22, "超出部分 0.20：\n按独立物种计", color=ORANGE)
        note(ax, M + 2.5, 0.36, "基础形式（截断）")
        style(ax, "中性质量 (Da)", "相对基础形式", ylim=(0, 0.4), yticks=True)
        ax.set_xticks([M, kx], ["M", "+K"])

    spec_eic(fig, gs, 0, top,
             [(lc(), BLUE, "本物种"), (lc(amp=0.1) + lc(4.3, 0.2, 0.04), ORANGE, "+K 位置")],
             "正例", "+K 位置另有一个峰（4.3 min）：分出的物种真实存在")
    spec_eic(fig, gs, 1, top, [(lc(), BLUE, "本物种"), (lc(amp=0.3), ORANGE, "+K 位置")],
             "反例", "+K 位置完全同步：只是加合物多，上限设得过低")
    return fig


@fig_("adduct-near-modification")
def _adduct_near_mod():
    fig, gs = figure(2, [2.0, 1.6])
    z = 6
    form = M + NH4
    c = mz(form, z)
    x = np.linspace(c - 0.75, c + 0.95, 4000)

    def top(ax):
        spectrum(ax, x, [(state(x, form, z, 0.8), ORANGE)], 0.006, ylim=(0, 1.3))
        comb_teeth(ax, form, z, ORANGE)
        comb_teeth(ax, M + OX + NEUTRON, z, INK2)
        note(ax, 0.03, 0.95, "橙色虚线 +NH4，灰色虚线 +O（+1 同位素）：几乎重合",
             va="top", transform=ax.transAxes)

    spec_eic(fig, gs, 0, top, [(lc(), BLUE, "母体"), (lc(4.08, 0.3, 0.04), ORANGE, "+17 Da 列")],
             "正例", "列的洗脱与母体分离：是氧化杂质，不是 +NH4")
    spec_eic(fig, gs, 1, top, [(lc(), BLUE, "母体"), (lc(amp=0.3), ORANGE, "+17 Da 列")],
             "反例", "与母体完全同步：按 +NH4 加合物计无误")
    return fig


@fig_("unattributed-adduct")
def _unattributed():
    fig, gs = figure(1, [2.5])

    def good(ax, x, z):
        spectrum(ax, x, [(state(x, M, z, resolved=False), BLUE),
                         (state(x, M + NA, z, 0.12, resolved=False), ORANGE)], 0.006, ylim=(0, 1.3))
        note(ax, mz(M + NA, z), 0.18, "+Na", ha="center", color=ORANGE)

    axs = zooms(fig, gs[0, 0], (4, 5, 6), M + 10, 40, good)
    heading(axs[0], "正例", "各电荷态的 +Na 处都有同样比例的峰：漏列的加合物")

    def bad(ax, x, z):
        parts = [(state(x, M, z, resolved=False), BLUE)]
        if z == 5:
            parts.append((state(x, M + NA, z, 0.12, resolved=False), ORANGE))
            note(ax, mz(M + NA, z), 0.18, "只此一处", ha="center", color=ORANGE)
        spectrum(ax, x, parts, 0.006, ylim=(0, 1.3))

    axs = zooms(fig, gs[0, 1], (4, 5, 6), M + 10, 40, bad)
    heading(axs[0], "反例", "只在一个电荷态有：多为别的离子，不是加合物")
    return fig


# ---------------------------------------------------------------------------- 同量物种
def ratio_panel(ax, parent, form, floor=0.08, threshold=None, seed=None):
    """The form column's height over the parent's across the peak (where the parent is not
    too weak to divide by)."""
    keep = parent > floor * parent.max()
    r = form[keep] / parent[keep]
    if seed is not None:
        r = r + np.random.default_rng(seed).normal(0, 0.004, r.size) / parent[keep] ** 0.5 * 0.2
    trace(ax, T[keep], r, ORANGE, lw=1.4)
    if threshold is not None:
        ax.axhline(threshold, color=INK, lw=0.9, ls=(0, (4, 2)))
    style(ax, "保留时间 (min)", "形式 / 母体", ylim=(0, 0.6), yticks=True)
    ax.set_xlim(3.7, 4.5)


def iso_column(fig, gs, col, share, kind, title, rt=4.12, label="+TPAO 列"):
    parent = lc()
    own = 0.1 * parent
    other = lc(rt, share * own.max() / (1 - share) if share < 1 else 0.1, 0.035)
    form = own + other
    a = fig.add_subplot(gs[0, col])
    eic_row(a, T, [(parent, BLUE, "母体"), (form, ORANGE, label)])
    a.set_xlim(3.7, 4.5)
    heading(a, kind, title)
    b = fig.add_subplot(gs[1, col])
    ratio_panel(b, parent, form)
    return a, b


@fig_("isobaric-split")
def _isobaric_split():
    fig, gs = figure(2, [1.9, 1.6])
    a, b = iso_column(fig, gs, 0, 0.41, "正例", "该列在后翼多出一个峰：同量的另一物种")
    note(b, 4.13, 0.45, "后翼比例明显上升（超出图外）", color=ORANGE)
    c, d = iso_column(fig, gs, 1, 0.0, "反例", "该列与母体同步：全是加合物形式")
    note(d, 4.15, 0.14, "比例不随时间变化", color=ORANGE)
    return fig


@fig_("isobaric-candidate")
def _isobaric_candidate():
    fig, gs = figure(2, [1.9, 1.6])
    a, b = iso_column(fig, gs, 0, 0.06, "正例", "后翼比例略有上升，份额低于拆分下限")
    note(b, 4.15, 0.22, "略升：占该形式约 6 %，未拆分", color=ORANGE)
    parent = lc()
    form = 0.1 * parent + noise(T, 0.0025, 7)
    c = fig.add_subplot(gs[0, 1])
    eic_row(c, T, [(parent, BLUE, "母体"), (form, ORANGE, "+TPAO 列")])
    c.set_xlim(3.7, 4.5)
    heading(c, "反例", "两翼的比例只是噪声：不是候选")
    d = fig.add_subplot(gs[1, 1])
    ratio_panel(d, parent, form, floor=0.02)
    note(d, 4.15, 0.3, "峰翼信号弱，比例两侧都跳动", color=ORANGE)
    return fig


@fig_("form-explained")
def _form_explained():
    fig, gs = figure(1, [2.4])
    parent, other = lc(), lc(4.22, 0.6, 0.04)
    a = fig.add_subplot(gs[0, 0])
    eic_row(a, T, [(parent, BLUE, "本物种"), (0.08 * parent + 0.1 * other, ORANGE, "+Na 列"),
                   (other, AQUA, "另一物种")])
    heading(a, "正例", "+Na 列的后半跟着另一物种走")
    b = fig.add_subplot(gs[0, 1])
    eic_row(b, T, [(parent, BLUE, "本物种"), (0.08 * parent, ORANGE, "+Na 列"),
                   (other, AQUA, "另一物种")])
    heading(b, "反例", "+Na 列与本物种同步：未被占用")
    return fig


@fig_("form-of-unlisted")
def _form_of_unlisted():
    fig, gs = figure(1, [2.5])
    u = M + TEA - NA
    for col, present in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        x = np.linspace(M - 10, M + 125, 5000)
        items = [(M, 1.0, BLUE), (M + NA, 0.15, BLUE), (M + TEA, 0.12, BLUE)]
        if present:
            items.append((u, 0.08, ORANGE))
        for m, h, color in items:
            trace(ax, x, np.minimum(gauss(x, [m], [h], 1.3), 0.3 * 0.97), color, fill=True)
        trace(ax, x, noise(x, 0.002, 5), MUTED, lw=0.6)
        note(ax, M + 2.5, 0.27, "基础形式（截断）")
        note(ax, M + TEA, 0.135, "+TEA 列", ha="center", color=BLUE)
        if present:
            note(ax, u, 0.095, "未报告物种 U", ha="center", color=ORANGE)
            ax.annotate("", xy=(M + TEA - 1.5, 0.06), xytext=(u + 1.5, 0.06),
                        arrowprops=dict(arrowstyle="->", color=ORANGE, lw=1.0))
            note(ax, (u + M + TEA) / 2, 0.035, "U + Na", ha="center", color=ORANGE, size=7.5)
        else:
            ax.plot(u, 0.03, "v", color=ORANGE, mfc="none", ms=8)
            note(ax, u, 0.045, "U 应在此：无信号", ha="center", color=ORANGE, size=7.5)
        style(ax, "中性质量 (Da)", "相对基础形式", ylim=(0, 0.3), yticks=True)
        ax.set_xticks([M, M + NA, u, M + TEA], ["M", "+Na", "M+79.2", "+TEA"])
    axs = fig.axes
    heading(axs[0], "正例", "U 本身也可见：+TEA 列里有 U 的 +Na 形式")
    heading(axs[1], "反例", "U 的位置没有信号：+TEA 列是本物种自己的")
    return fig


@fig_("form-trimmed")
def _form_trimmed():
    fig, gs = figure(1, [2.4])
    parent = lc()
    neighbour = peak(T, 3.72, 0.03, 1.0, tail=3.0)
    for col, tail in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        form = 0.12 * parent + (0.05 * neighbour if tail else 0)
        if tail:
            ax.axvspan(3.6, 3.9, color=BAND, lw=0, zorder=0)
            note(ax, 3.75, 1.1, "剔除的读数", ha="center", color=INK)
        trace(ax, T, parent / parent.max(), BLUE, lw=1.4, label="本物种")
        trace(ax, T, form / form.max(), ORANGE, lw=1.4, label="+Na 列")
        trace(ax, T, neighbour / neighbour.max(), AQUA, lw=1.0, label="附近的强物种")
        style(ax, "保留时间 (min)", "各自归一化", ylim=(0, 1.2))
        legend(ax)
    axs = fig.axes
    heading(axs[0], "正例", "+Na 列前段是强物种的拖尾：该段已剔除")
    heading(axs[1], "反例", "+Na 列只随本物种：无须剔除")
    return fig


# ---------------------------------------------------------------------------- 其他物种说明
@fig_("mass-trace-only")
def _mass_trace_only():
    fig, gs = figure(2, [1.5, 1.6])
    t = np.linspace(5.6, 7.0, 700)
    tic = 1.0 + 0.04 * np.sin(t * 7) + noise(t, 0.015, 11)
    for col in (0, 1):
        a = fig.add_subplot(gs[0, col])
        trace(a, t, tic, INK2, lw=1.0, label="TIC")
        style(a, None, "强度", ylim=(0, 1.3))
        legend(a)
        e = fig.add_subplot(gs[1, col])
        if col == 0:
            y = peak(t, 6.3, 0.035, tail=1.3) + noise(t, 0.03, 12)
        else:
            y = noise(t, 0.05, 13)
            y[np.argmin(abs(t - 6.3))] = 1.0
        trace(e, t, y / y.max(), ORANGE, lw=1.2, label="该物种的质量迹线")
        style(e, "保留时间 (min)", "归一化", ylim=(0, 1.25))
        legend(e)
    heading(fig.axes[0], "正例", "TIC 高背景上看不出峰，质量迹线峰形清楚")
    heading(fig.axes[2], "反例", "质量迹线只有一个扫描的尖刺：多为噪声")
    return fig


@fig_("later-elution")
def _later_elution():
    fig, gs = figure(1, [2.4])
    t = np.linspace(0, 12, 2400)
    for col, (rt, w, amp) in ((0, (9.6, 0.06, 0.05)), (1, (5.2, 0.04, 0.12))):
        ax = fig.add_subplot(gs[0, col])
        ax.axvspan(9.3, 10.5, color=BAND, lw=0, zorder=0)
        note(ax, 9.9, 1.12, "柱冲洗段", ha="center", color=INK)
        y = peak(t, 4.0, 0.04, tail=1.3) + peak(t, rt, w, amp, tail=1.5) + noise(t, 0.003, 21)
        trace(ax, t, y, ORANGE, lw=1.2, label="该分子质量的提取离子")
        style(ax, "保留时间 (min)", ylim=(0, 1.25))
        note(ax, rt, amp + 0.04, f"{rt:.1f} min，{amp * 100 / (1 + amp):.0f} %", ha="center", color=ORANGE)
        note(ax, 4.15, 0.9, "主峰", color=ORANGE)
        legend(ax, loc="upper left")
    heading(fig.axes[0], "正例", "冲洗时同一分子再次流出：写入说明，不另报")
    heading(fig.axes[1], "反例", "梯度中段的独立峰：可能是异构体，应单独报告")
    return fig


@fig_("insource-candidate")
def _insource_candidate():
    """A lower mass that follows its parent scan by scan (left) beside one at the same mass
    difference that elutes on its own (right); the weak trace drawn 12 times taller as well."""
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.7, 4.3, 1200)
    parent = peak(t, 4.0, 0.035, 1.0, tail=1.3)
    for col, (rt, sigma, tail) in ((0, (4.0, 0.035, 1.3)), (1, (3.96, 0.05, 1.0))):
        ax = fig.add_subplot(gs[0, col])
        frag = peak(t, rt, sigma, 1 / 12, tail=tail)
        trace(ax, t, parent + noise(t, 0.003, 61), BLUE, lw=1.3, label=f"母体 {M:.0f} Da")
        trace(ax, t, frag + noise(t, 0.001, 62 + col), ORANGE, lw=1.2,
              label=f"{M - 135.13:.0f} Da（低 135 Da）")
        trace(ax, t, 12 * frag, ORANGE, lw=0.9, ls=(0, (3, 2)), label="同一曲线 × 12")
        style(ax, "保留时间 (min)", "强度（母体峰顶 = 1）", ylim=(0, 1.3))
        legend(ax, loc="upper left")
        band = frag >= 0.05 * frag.max()  # the band the software compares the traces over
        r = float(np.corrcoef(frag[band], parent[band])[0, 1])
        note(ax, rt + 0.06, 0.62, f"r = {r:.2f}", color=ORANGE)
    heading(fig.axes[0], "正例", "与母体同步、峰形相同：多为源内碎片")
    heading(fig.axes[1], "反例", "峰顶提前、峰形更宽：更可能是独立杂质")
    return fig


@fig_("mono-not-read")
def _mono_not_read():
    fig, gs = figure(1, [2.4])
    z = 6
    m, h = pattern(M)
    c = mz(m, z)
    x = np.linspace(c.min() - 0.25, c.max() + 0.2, 4000)
    a = fig.add_subplot(gs[0, 0])
    spectrum(a, x, [(state(x, M, z, resolved=False), BLUE)], 0.006, ylim=(0, 1.3))
    note(a, 0.03, 0.95, "同位素峰连成一个包络：只能报告平均质量", va="top", transform=a.transAxes)
    heading(a, "正例", "同位素未分开：未读出单同位素质量")
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(state(x, M, z), BLUE)], 0.004, ylim=(0, 1.3))
    i = int(np.argmin(m))
    b.annotate("单同位素峰", xy=(c[i], h[i] + 0.03), xytext=(c[i] + 0.15, 0.45), color=INK2,
               fontsize=8, arrowprops=dict(arrowstyle="->", color=INK2, lw=0.9))
    heading(b, "反例", "同位素分开、最轻的峰可见：能读出")
    return fig


@fig_("mono-pieces")
def _mono_pieces():
    fig, gs = figure(1, [2.5])
    m, h = pattern(M)
    order = np.argsort(m)
    m, h = m[order], h[order]

    def build(off):
        def draw(ax, x, z):
            y = state(x, M, z, 0.9)
            if z == 6 and off:
                cc = mz(m[0], z)
                y = y * (1 - 0.95 * np.exp(-0.5 * ((x - cc) / 0.03) ** 2))
            spectrum(ax, x, [(y, BLUE)], 0.004, ylim=(0, 1.3))
            k = off if z == 6 else 0
            p = mz(m[k], z)
            ax.plot(p, h[k] * 0.9 + 0.1, "v", color=ORANGE, ms=7)
        return draw

    for col, off in ((0, 1), (1, 0)):
        c = mz(m[3], 5)
        axs = zooms(fig, gs[0, col], (5, 6), m[3], 7, build(off))
        for ax in axs:
            ax.set_xlim(mz(m[0] - 0.8, int(ax.texts[-1].get_text()[-1])),
                        mz(m[0] + 6, int(ax.texts[-1].get_text()[-1])))
        note(axs[0], 0.97, 0.95, "▼ 读出的单同位素峰", ha="right", va="top",
             transform=axs[0].transAxes, color=ORANGE)
        del c
    heading(fig.axes[0], "正例", "z = 6 的最轻峰太弱，读到了下一个峰：两处不一致")
    heading(fig.axes[2], "反例", "两个电荷态读到同一个峰：一致")
    return fig


@fig_("possible-harmonic")
def _possible_harmonic():
    fig, gs = figure(1, [2.4])
    for col, real in ((0, False), (1, True)):
        ax = fig.add_subplot(gs[0, col])
        c = mz(M, 4)
        x = np.linspace(c - 0.9, c + 1.1, 4000)
        y = state(x, 2 * M + 8 * PROTON - 8 * PROTON, 8, 0.8) if real else state(x, M, 4, 0.8)
        spectrum(ax, x, [(y, ORANGE if real else BLUE)], 0.004, ylim=(0, 1.3))
        comb_teeth(ax, 2 * M, 8, ORANGE, top=0.8)
        note(ax, 0.03, 0.95, "橙色虚线：按 z = 8（二倍质量）应有的峰，间距 0.125",
             va="top", transform=ax.transAxes)
    heading(fig.axes[0], "正例", "只有隔一个梳齿的峰：是 z = 4 的单倍质量")
    heading(fig.axes[1], "反例", "每个梳齿都有峰：真的 z = 8")
    return fig


@fig_("uv-peak-not-counted")
def _uv_peak_not_counted():
    fig, gs = figure(1, [2.4])
    t = np.linspace(0, 12, 2400)
    for col in (0, 1):
        ax = fig.add_subplot(gs[0, col])
        ax.axvspan(2.5, 8.0, color=BAND, lw=0, zorder=0)
        note(ax, 5.25, 1.12, "UV 纯度计入范围", ha="center", color=INK)
        y = peak(t, 4.0, 0.05, tail=1.3) + peak(t, 4.8, 0.05, 0.08) + noise(t, 0.003, 31)
        if col == 0:
            y = y + 0.18 * np.exp(-0.5 * ((t - 1.0) / 0.35) ** 2)
            note(ax, 1.0, 0.22, "死体积处的宽鼓包", ha="center", color=ORANGE)
            ax.plot(1.0, 0.205, "v", color=ORANGE, ms=6)
        else:
            y = y + peak(t, 8.35, 0.05, 0.12, tail=1.3)
            note(ax, 8.4, 0.17, "样品峰，在范围之外", color=ORANGE)
            ax.plot(8.35, 0.145, "v", color=ORANGE, ms=6)
        trace(ax, t, y, BLUE, lw=1.1, label="UV 260 nm")
        style(ax, "保留时间 (min)", "吸光度", ylim=(0, 1.25))
        legend(ax)
    heading(fig.axes[0], "正例", "范围外的宽鼓包：不计入纯度是对的")
    heading(fig.axes[1], "反例", "真的样品峰落在范围外：应调整计入范围")
    return fig


def edge_panel(ax, span, label, rt, outside=False):
    t = np.linspace(3.2, 4.8, 800)
    y = peak(t, rt, 0.04, tail=1.3) + noise(t, 0.01, 41)
    if outside:
        ax.axvspan(t[0], span[0], color=BAND, lw=0, zorder=0)
        note(ax, (t[0] + span[0]) / 2, 1.12, label, ha="center", color=INK)
    else:
        ax.axvspan(*span, color=BAND, lw=0, zorder=0)
        note(ax, sum(span) / 2, 1.12, label, ha="center", color=INK)
    trace(ax, t, y, ORANGE, lw=1.3, label="该物种")
    keep = (t >= span[0]) & (t <= span[1])
    ax.fill_between(t[keep], y[keep], color=ORANGE, alpha=0.18, lw=0)
    style(ax, "保留时间 (min)", ylim=(0, 1.25))
    legend(ax)


@fig_("region-edge")
def _region_edge():
    fig, gs = figure(1, [2.3])
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    edge_panel(a, (3.65, 4.0), "色谱区域", 4.0)
    heading(a, "正例", "区域终点正在峰顶：后半个峰不在积分内")
    edge_panel(b, (3.75, 4.35), "色谱区域", 4.0)
    heading(b, "反例", "区域完整包住峰：无此说明")
    return fig


@fig_("window-edge")
def _window_edge():
    fig, gs = figure(1, [2.3])
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    edge_panel(a, (3.97, 4.8), "时间窗外", 4.0, outside=True)
    heading(a, "正例", "时间窗起点紧贴峰顶：前半个峰被截去")
    edge_panel(b, (3.6, 4.8), "时间窗外", 4.0, outside=True)
    heading(b, "反例", "峰离时间窗起点有余量：无此说明")
    return fig


@fig_("low-abundance")
def _low_abundance():
    fig, gs = figure(1, [2.5])
    low = 6412.8

    def build(level, amp, zs_seen):
        def draw(ax, x, z):
            y = state(x, low, z, amp if z in zs_seen else amp * 0.3, resolved=False)
            spectrum(ax, x, [(y, ORANGE)], level, ylim=(0, 0.05))
        return draw

    axs = zooms(fig, gs[0, 0], (5, 6, 7), low, 25, build(0.005, 0.012, (6,)), ylim=(0, 0.05))
    heading(axs[0], "正例", "信噪比约 2，只在 z = 6 勉强可见：读数不可靠")
    axs = zooms(fig, gs[0, 1], (5, 6, 7), low, 25, build(0.0025, 0.02, (5, 6, 7)), ylim=(0, 0.05))
    heading(axs[0], "反例", "虽然含量低，三个电荷态都清楚：可以报告")
    return fig


# ---------------------------------------------------------------------------- 整个运行、色谱峰
TR = np.linspace(2.8, 5.4, 1300)


def uv_tic(ax, uv, tic, labels=("UV 260 nm", "TIC")):
    trace(ax, TR, uv / uv.max(), BLUE, lw=1.3, label=labels[0])
    trace(ax, TR, tic / tic.max(), INK2, lw=1.1, label=labels[1])
    style(ax, "保留时间 (min)", "各自归一化", ylim=(0, 1.25))
    legend(ax)


def run_peaks(t0=0.0, n1=0.25):
    return (peak(TR, 3.6 + t0, 0.04, 0.2, tail=1.3) + peak(TR, 4.0 + t0, 0.045, 1.0, tail=1.3)
            + peak(TR, 4.5 + t0, 0.04, n1, tail=1.3))


@fig_("run-unreported-signals")
def _run_unreported():
    """What the fit leaves of a spectrum: a species it did not fit leaves its whole envelope
    (left); an envelope fitted a little off leaves bumps on its own teeth (right)."""
    fig, gs = figure(1, [2.5])
    z = 6
    ax = fig.add_subplot(gs[0, 0])
    x = np.linspace(1074.0, 1138.0, 9000)
    missed = state(x, N1, z, 0.35)
    fitted = state(x, M, z, 0.98)
    obs = state(x, M, z, 1.0) + missed + noise(x, 0.004, 71)
    trace(ax, x, obs, MUTED, lw=0.9, label="实测")
    trace(ax, x, fitted, BLUE, lw=1.0, label=f"已拟合：{M:.0f} Da")
    trace(ax, x, np.clip(obs - fitted, 0, None) - 0.32, ORANGE, lw=1.0, label="残差（下移）")
    note(ax, mz(N1, z) + 2.5, 0.12, f"未解释：z = {z}，约 {N1:.0f} Da\n没有对应的已报告物种",
         color=ORANGE)
    style(ax, "m/z", ylim=(-0.36, 1.3))
    legend(ax, loc="upper left")
    ax = fig.add_subplot(gs[0, 1])
    c = mz(M, z)
    x = np.linspace(c - 0.9, c + 2.1, 6000)
    obs = state(x, M, z, 1.0) + noise(x, 0.004, 72)
    fitted = state(x, M + 0.1, z, 0.93)
    trace(ax, x, obs, MUTED, lw=0.9, label="实测")
    trace(ax, x, fitted, BLUE, lw=1.0, label=f"已拟合：{M:.0f} Da")
    trace(ax, x, np.clip(obs - fitted, 0, None) - 0.32, ORANGE, lw=1.0, label="残差（下移）")
    note(ax, c + 1.2, 0.62, "残差落在已拟合包络的齿上：\n是拟合留下的部分，不是漏检", color=ORANGE)
    style(ax, "m/z", ylim=(-0.36, 1.3))
    legend(ax, loc="upper left")
    heading(fig.axes[0], "正例", "漏拟合的物种把整个包络留在残差中")
    heading(fig.axes[1], "反例", "包络拟得略偏：残差在已拟合的峰上")
    return fig


@fig_("run-uv-delay")
def _run_uv_delay():
    fig, gs = figure(1, [2.4])
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    uv_tic(a, run_peaks(), run_peaks(n1=0.35) + noise(TR, 0.004, 51))
    heading(a, "正例", "扣除时间差后各峰顶对齐")
    uv_tic(b, run_peaks(-0.13), run_peaks(n1=0.35) + noise(TR, 0.004, 51))
    for rt in (3.6, 4.0, 4.5):
        b.annotate("", xy=(rt, 1.08), xytext=(rt - 0.13, 1.08),
                   arrowprops=dict(arrowstyle="->", color=ORANGE, lw=1.0))
    note(b, 2.85, 1.12, "UV 早 0.13 min", color=ORANGE)
    heading(b, "反例", "时间差未扣除（或设错）：UV 峰整体提前")
    return fig


@fig_("run-uv-blank")
def _run_uv_blank():
    fig, gs = figure(1, [2.4])
    drift = 0.06 + 0.05 * (TR - TR[0]) + 0.03 * np.sin(TR * 2.2)
    sample = run_peaks() + noise(TR, 0.002, 52)
    for col, sub in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        y = sample if sub else sample + drift
        trace(ax, TR, y, BLUE, lw=1.2, label="样品 UV")
        if not sub:
            trace(ax, TR, drift, MUTED, lw=1.0, ls=(0, (3, 2)), label="空白（未扣除）")
            note(ax, 4.5, 0.25 + drift[np.argmin(abs(TR - 4.5))] + 0.06, "小峰坐在漂移的基线上",
                 ha="center", color=ORANGE)
        else:
            note(ax, 4.5, 0.31, "基线平，小峰面积可靠", ha="center", color=ORANGE)
        style(ax, "保留时间 (min)", "吸光度", ylim=(0, 1.35))
        legend(ax)
    heading(fig.axes[0], "正例", "扣除空白后基线平直")
    heading(fig.axes[1], "反例", "未扣除：基线漂移抬高小峰的面积")
    return fig


@fig_("run-purity")
def _run_purity():
    fig, gs = figure(2, [1.9, 1.5])
    for col, swap in ((0, False), (1, True)):
        uv = (peak(TR, 4.0, 0.045, 1.0 if not swap else 0.55, tail=1.3)
              + peak(TR, 4.5, 0.045, 0.3 if not swap else 1.0, tail=1.3))
        a = fig.add_subplot(gs[0, col])
        trace(a, TR, uv, BLUE, lw=1.3, label="UV 260 nm")
        style(a, None, "吸光度", ylim=(0, 1.25))
        legend(a)
        note(a, 4.5 if swap else 4.0, 1.07, "UV 主峰", ha="center", color=BLUE)
        e = fig.add_subplot(gs[1, col])
        main = peak(TR, 4.0, 0.045, tail=1.3)
        eic_row(e, TR, [(main, ORANGE, "MS 主成分")])
    heading(fig.axes[0], "正例", "UV 主峰就是 MS 主成分所在的峰")
    heading(fig.axes[2], "反例", "UV 最大的峰不是主成分：纯度读数要核对")
    return fig


@fig_("run-no-species")
def _run_no_species():
    fig, gs = figure(1, [2.4])
    t = np.linspace(0, 12, 2400)
    base = 0.25 + 0.02 * np.sin(t) + noise(t, 0.01, 53)
    for col in (0, 1):
        ax = fig.add_subplot(gs[0, col])
        ax.axvspan(0, 2.0, color=BAND, lw=0, zorder=0)
        ax.axvspan(7.0, 12, color=BAND, lw=0, zorder=0)
        note(ax, 4.5, 1.12, "分析时间窗", ha="center", color=INK)
        y = base + (0 if col == 0 else peak(t, 8.2, 0.06, 0.8, tail=1.3))
        trace(ax, t, y, INK2, lw=1.1, label="TIC")
        style(ax, "保留时间 (min)", ylim=(0, 1.25))
        legend(ax)
    note(fig.axes[1], 8.4, 0.95, "样品峰在时间窗外", color=ORANGE)
    heading(fig.axes[0], "正例", "空白进样：整段没有样品峰")
    heading(fig.axes[1], "反例", "样品峰在分析时间窗之外：应放宽时间窗")
    return fig


def integrate(ax, t, y, segs, colors=None):
    """Shade integrated areas: segs [(t0, t1, baseline_fn or None)]."""
    for i, (a, b, base) in enumerate(segs):
        k = (t >= a) & (t <= b)
        bl = base(t[k]) if base else np.zeros(k.sum())
        c = (colors or [BLUE, ORANGE, AQUA])[i % 3]
        ax.fill_between(t[k], bl, y[k], color=c, alpha=0.28, lw=0)
        ax.plot(t[k], bl, color=c, lw=1.1)
        ax.plot([a, a], [bl[0], y[k][0]], color=c, lw=0.9)
        ax.plot([b, b], [bl[-1], y[k][-1]], color=c, lw=0.9)


@fig_("peak-solvent")
def _peak_solvent():
    fig, gs = figure(1, [2.4])
    t = np.linspace(0, 6, 1800)
    for col, real in ((0, False), (1, True)):
        ax = fig.add_subplot(gs[0, col])
        y = peak(t, 0.9, 0.08, 0.7, tail=2.0) + peak(t, 3.5, 0.05, 1.0, tail=1.3)
        if real:
            y = y + peak(t, 1.35, 0.04, 0.3)
        y = y + noise(t, 0.003, 54)
        ax.axvspan(0.5, 1.6, color=BAND, lw=0, zorder=0)
        note(ax, 1.05, 1.12, "溶剂事件", ha="center", color=INK)
        trace(ax, t, y, BLUE, lw=1.2, label="UV 260 nm")
        style(ax, "保留时间 (min)", "吸光度", ylim=(0, 1.25))
        legend(ax)
    note(fig.axes[1], 1.42, 0.36, "样品峰", color=ORANGE)
    heading(fig.axes[0], "正例", "死体积处的溶剂扰动：不计入纯度")
    heading(fig.axes[1], "反例", "溶剂事件范围里还有真样品峰：应缩小事件范围")
    return fig


def doublet(t):
    return peak(t, 4.0, 0.04, 1.0, tail=1.2) + peak(t, 4.16, 0.04, 0.6, tail=1.2)


@fig_("peak-split")
def _peak_split():
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.7, 4.5, 800)
    y = doublet(t)
    valley = t[np.argmin(np.where((t > 4.0) & (t < 4.16), y, 9))]
    for col, cut in ((0, valley), (1, 4.04)):
        ax = fig.add_subplot(gs[0, col])
        integrate(ax, t, y, [(3.86, cut, None), (cut, 4.36, None)])
        trace(ax, t, y, INK2, lw=1.2)
        style(ax, "保留时间 (min)", ylim=(0, 1.2))
    heading(fig.axes[0], "正例", "在两峰之间的谷底分割")
    heading(fig.axes[1], "反例", "分割点落在前峰的下坡上：两个面积都不对")
    return fig


def rider(t, rear):
    """A large peak with a long tail (rear) or a long front, and a small peak riding on it."""
    if rear:
        big = peak(t, 4.0, 0.04, 1.0, tail=3.5)
    else:
        big = peak(t, 4.6, 0.14, 1.0, tail=0.04 / 0.14)
    return big, big + peak(t, 4.3, 0.025, 0.18)


def skim(rear):
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.7, 4.9, 1200)
    big, y = rider(t, rear)
    a0, a1 = 4.22, 4.38
    i0, i1 = np.argmin(abs(t - a0)), np.argmin(abs(t - a1))

    def tangent(tt):
        return np.interp(tt, [t[i0], t[i1]], [big[i0], big[i1]])

    def zero(tt):
        return np.zeros_like(tt)

    side = "拖尾" if rear else "前沿"
    for col, bl in ((0, tangent), (1, zero)):
        ax = fig.add_subplot(gs[0, col])
        integrate(ax, t, y, [(a0, a1, bl)], [ORANGE])
        trace(ax, t, y, INK2, lw=1.2)
        trace(ax, t, big, MUTED, lw=0.9, ls=(0, (3, 2)), label=f"大峰的{side}")
        style(ax, "保留时间 (min)", ylim=(0, 0.5))
        legend(ax, loc="upper right" if rear else "upper left")
    heading(fig.axes[0], "正例", f"切线贴着大峰的{side}：小峰只取自己的面积")
    heading(fig.axes[1], "反例", f"垂到零基线：把大峰的{side}也算进了小峰")
    return fig


@fig_("peak-skim-rear")
def _skim_rear():
    return skim(True)


@fig_("peak-skim-front")
def _skim_front():
    return skim(False)


@fig_("peak-shoulder")
def _peak_shoulder():
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.7, 4.5, 800)
    y = peak(t, 4.0, 0.035, 1.0) + peak(t, 4.09, 0.03, 0.35)
    slope = -np.gradient(y, t)
    w = (t > 4.02) & (t < 4.09)
    sh = t[w][np.argmin(slope[w])]
    for col, cut in ((0, sh), (1, 4.03)):
        ax = fig.add_subplot(gs[0, col])
        integrate(ax, t, y, [(3.86, cut, None), (cut, 4.3, None)])
        trace(ax, t, y, INK2, lw=1.2)
        style(ax, "保留时间 (min)", ylim=(0, 1.2))
    heading(fig.axes[0], "正例", "在下坡变平处（肩峰起点）垂直切下")
    heading(fig.axes[1], "反例", "切在主峰的下坡上：主峰的一部分算进了肩峰")
    return fig


@fig_("uv-peak-class-check")
def _uv_class_check():
    fig, gs = figure(1, [2.4])
    x = np.linspace(150, 2000, 9000)
    a = fig.add_subplot(gs[0, 0])
    small = gauss(x, [185.1, 279.2, 391.3, 413.3, 663.5], [0.5, 1.0, 0.4, 0.3, 0.2], 0.3)
    spectrum(a, x, [(small, ORANGE)], 0.004, ylim=(0, 1.3))
    note(a, 0.97, 0.95, "全是单电荷小离子（增塑剂、表面活性剂一类）", ha="right", va="top",
         transform=a.transAxes)
    heading(a, "正例", "UV 峰下只有单电荷小离子：多半不是样品")
    b = fig.add_subplot(gs[0, 1])
    spectrum(b, x, [(ladder(x, 5480.6, 0.8, {4: 0.5, 5: 0.9, 6: 1.0, 7: 0.6, 8: 0.3}), BLUE)],
             0.004, ylim=(0, 1.3))
    note(b, 0.97, 0.95, "多电荷离子序列：是寡核苷酸，只是没被识别", ha="right", va="top",
         transform=b.transAxes)
    heading(b, "反例", "有多电荷离子序列：属于样品，应查原因")
    return fig


@fig_("saturation-flat-top")
def _flat_top():
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.6, 4.4, 800)
    for col, flat in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        y = peak(t, 4.0, 0.05, 1.3 if flat else 1.0, tail=1.3)
        if flat:
            y = np.minimum(y, 1.0)
            ax.axhline(1.0, color=ORANGE, lw=0.9, ls=(0, (3, 2)))
            note(ax, 4.12, 1.03, "检测器上限", color=ORANGE)
        trace(ax, t, y + noise(t, 0.003, 55), INK2, lw=1.3, label="TIC")
        style(ax, "保留时间 (min)", ylim=(0, 1.25))
        legend(ax, loc="upper left")
    heading(fig.axes[0], "正例", "峰顶被削平：检测器饱和，MS 面积偏低")
    heading(fig.axes[1], "反例", "峰顶圆滑：未饱和")
    return fig


@fig_("saturation-esi-drop")
def _esi_drop():
    fig, gs = figure(1, [2.4])
    t = np.linspace(3.6, 4.4, 800)
    uv = peak(t, 4.0, 0.05, tail=1.3)
    for col, drop in ((0, True), (1, False)):
        ax = fig.add_subplot(gs[0, col])
        ms = uv * (1 - 0.45 * uv ** 2) if drop else uv
        trace(ax, t, uv / uv.max(), BLUE, lw=1.3, label="UV")
        trace(ax, t, ms / ms.max(), INK2, lw=1.3, label="TIC")
        style(ax, "保留时间 (min)", "各自归一化", ylim=(0, 1.25))
        legend(ax, loc="upper left")
    note(fig.axes[0], 4.06, 0.95, "MS 在峰顶相对 UV 下凹", color=ORANGE)
    heading(fig.axes[0], "正例", "峰顶处 MS 比 UV 低、峰形变宽：ESI 饱和")
    heading(fig.axes[1], "反例", "MS 与 UV 峰形一致：未饱和")
    return fig


# ---------------------------------------------------------------------------- main
def main(argv):
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    names = argv[1:] or list(FIGS)
    for name in names:
        if name not in FIGS:
            raise SystemExit(f"no figure {name!r}; known: {', '.join(FIGS)}")
        save(FIGS[name](), out / f"judge_{name}.png")
        print(name)


if __name__ == "__main__":
    main(sys.argv[1:])

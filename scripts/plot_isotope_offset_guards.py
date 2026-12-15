"""The figure of docs/isotope_offset_guards.md (and, with --zh, of its Chinese version), in neutral
mass.

(a) A stronger species' adduct form and a weak species one isotope below it: their isotope peaks
coincide, only the envelope centres differ. (b) The adduct walk from the weak species lands one
isotope below the stronger species' base envelope centre: inside the walk's own window, outside
the walk guard's (refine.ISOTOPE_WALK_OFFSET).

    python scripts/plot_isotope_offset_guards.py docs/figures/isotope_offset_guards.png
    python scripts/plot_isotope_offset_guards.py docs/figures/isotope_offset_guards_zh.png --zh

The Chinese labels need the WenQuanYi Zen Hei font (fonts-wqy-zenhei).
"""
import logging
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from lcmsdeconv.chem.classes import class_isotope_pattern  # noqa: E402
from lcmsdeconv.deconv.decode import envelope_geometry  # noqa: E402
from lcmsdeconv.deconv.refine import ISOTOPE_DA, ISOTOPE_WALK_OFFSET  # noqa: E402

BLUE, ORANGE, INK, INK2, GRID, SURF = "#2a78d6", "#eb6834", "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
SP = ISOTOPE_DA
M_S, ADD = 6851.36, 129.243         # stronger species, its +DIPEA shift (average mass)
M_F = M_S + ADD                     # the stronger species' +DIPEA form
M_W = M_F - SP                      # a weak species one isotope below that form
FWHM = 0.08                         # resolved isotope peaks (Da)
ZH = "--zh" in sys.argv[2:]
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # the font's weight note


def envelope(x, mass, height):
    pat = class_isotope_pattern(mass, "ps_rna")
    a = pat.abundances / pat.abundances.max()
    m = pat.masses - pat.average_mass + mass
    s = FWHM / 2.3548
    y = np.zeros_like(x)
    for mi, ai in zip(m, a):
        y += height * ai * np.exp(-0.5 * ((x - mi) / s) ** 2)
    return y


def centre(mass):
    pat = class_isotope_pattern(mass, "ps_rna")
    return float(np.sum((pat.masses - pat.average_mass + mass) * pat.abundances) / pat.abundances.sum())


sigma = envelope_geometry(M_S, "ps_rna")[0]
land = M_W - ADD
if ZH:  # plain "-" throughout: the font has no Unicode minus
    T = {
        "sum": "加和谱",
        "form": f"较强物种的 +DIPEA 加合物形式（{M_F:.1f} Da）",
        "weak": f"比它低一个同位素的弱物种（{M_W:.1f} Da）",
        "apart": "两个包络中心相差 1.003 Da",
        "window": f"共享证据窗口：该加合物形式两侧各两个包络 σ（{2 * sigma:.1f} Da）",
        "xlabel": "中性质量（Da）",
        "title_a": "(a) 弱物种的每个同位素峰都落在该加合物形式的某个峰上",
        "base": f"较强物种的基础包络（{M_S:.1f} Da）",
        "landing": f"落点：{M_W:.1f} - DIPEA = {land:.1f} Da，\n比中心低 1.003 Da：在游走窗口内，\n"
                   "超出守卫允许的距离：拒绝游走",
        "walk": f"游走窗口（灰带）：\n距中心半个包络 σ\n即 {0.5 * sigma:.1f} Da 以内",
        "guard": f"游走守卫（蓝带）：\n距中心不到 {ISOTOPE_WALK_OFFSET:g} 个间距\n"
                 f"即 {ISOTOPE_WALK_OFFSET * SP:.2f} Da",
        "title_b": "(b) 向下游走一个 DIPEA 后，弱物种落在离基础包络中心一个同位素处",
    }
    family, walk_x = "WenQuanYi Zen Hei", 4.2
else:
    T = {
        "sum": "summed spectrum",
        "form": f"stronger species' +DIPEA form ({M_F:.1f} Da)",
        "weak": f"weak species one isotope below ({M_W:.1f} Da)",
        "apart": "envelope centres 1.003 Da apart",
        "window": f"shared-evidence window: two envelope sigmas ({2 * sigma:.1f} Da) about the form",
        "xlabel": "neutral mass (Da)",
        "title_a": "(a) Every isotope peak of the weak species falls on one of the form's",
        "base": f"stronger species' base envelope ({M_S:.1f} Da)",
        "landing": f"landing: {M_W:.1f} - DIPEA = {land:.1f} Da,\n1.003 Da below the centre: inside the\n"
                   "walk window, outside the guard: refused",
        "walk": f"walk window (grey band):\nwithin half an envelope sigma\n({0.5 * sigma:.1f} Da) of the centre",
        "guard": f"walk guard (blue band):\nunder {ISOTOPE_WALK_OFFSET:g} spacings\n"
                 f"({ISOTOPE_WALK_OFFSET * SP:.2f} Da)",
        "title_b": "(b) Walked one DIPEA down, the weak species lands one isotope off the base centre",
    }
    family, walk_x = "DejaVu Sans", 4.4
plt.rcParams.update({"font.family": family, "font.size": 9, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "text.color": INK, "axes.unicode_minus": False})
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.2, 6.2), dpi=150, facecolor=SURF)
for ax in (ax1, ax2):
    ax.set_facecolor(SURF)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.set_yticks([])

# (a) the candidate's envelopes
x = np.linspace(M_F - 9, M_F + 9, 6000)
yf, yw = envelope(x, M_F, 1.0), envelope(x, M_W, 0.35)
ax1.plot(x, yf + yw, color=INK2, lw=1.0, label=T["sum"])
ax1.plot(x, yf, color=BLUE, lw=1.6, label=T["form"])
ax1.plot(x, yw, color=ORANGE, lw=1.6, label=T["weak"])
cf, cw = centre(M_F), centre(M_W)
top = (yf + yw).max()
for c, col in ((cf, BLUE), (cw, ORANGE)):
    ax1.vlines(c, 0, 1.12 * top, color=col, lw=1.2, ls=(0, (4, 3)))
ax1.annotate("", xy=(cw, 1.08 * top), xytext=(cf, 1.08 * top),
             arrowprops=dict(arrowstyle="<->", color=INK, lw=1.0))
ax1.text(cf + 0.25, 1.08 * top, T["apart"], ha="left", va="center")
ax1.annotate("", xy=(cf - 2 * sigma, -0.07 * top), xytext=(cf + 2 * sigma, -0.07 * top),
             arrowprops=dict(arrowstyle="|-|", color=INK2, lw=1.0, mutation_scale=4),
             annotation_clip=False)
ax1.text(cf, -0.11 * top, T["window"], va="top", ha="center", color=INK2, fontsize=8)
ax1.set_ylim(-0.22 * top, 1.25 * top)
ax1.set_xlabel(T["xlabel"])
ax1.set_title(T["title_a"], loc="left", fontsize=9.5)
ax1.legend(loc="upper left", frameon=False, fontsize=8)

# (b) where the walk lands
x = np.linspace(M_S - 9, M_S + 9, 6000)
ys = envelope(x, M_S, 1.0)
cs = centre(M_S)
ax2.axvspan(cs - 0.5 * sigma, cs + 0.5 * sigma, color=GRID, lw=0)
ax2.axvspan(cs - ISOTOPE_WALK_OFFSET * SP, cs + ISOTOPE_WALK_OFFSET * SP, color="#cfd9e6", lw=0)
ax2.plot(x, ys, color=BLUE, lw=1.6, label=T["base"])
ax2.axvline(cs, color=BLUE, lw=1.2, ls=(0, (4, 3)))
ax2.axvline(land, color=ORANGE, lw=1.6)
ytop = ys.max()
ax2.text(land - 0.15, 1.05 * ytop, T["landing"], ha="right", va="bottom", color=INK, fontsize=8)
ax2.text(cs + walk_x, 0.32 * ytop, T["walk"], ha="left", va="bottom", color=INK2, fontsize=8)
ax2.text(cs + 0.1, 1.08 * ytop, T["guard"], ha="left", va="bottom", color=INK2, fontsize=8)
ax2.annotate("", xy=(land, 1.02 * ytop), xytext=(cs, 1.02 * ytop),
             arrowprops=dict(arrowstyle="<->", color=INK, lw=1.0))
ax2.set_ylim(0, 1.5 * ytop)
ax2.set_xlabel(T["xlabel"])
ax2.set_title(T["title_b"], loc="left", fontsize=9.5)
ax2.legend(loc="upper right", frameon=False, fontsize=8)
fig.tight_layout()
fig.savefig(sys.argv[1], facecolor=SURF)

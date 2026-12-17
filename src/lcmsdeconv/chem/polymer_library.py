"""Repeat units, end groups and polymers for the polymer series analysis.

A polymer chain of one repeat unit has the mass ``E + n * U``: ``U`` the unit's mass, ``E`` the
mass of everything else, its end groups (H2O for a dihydroxy PEG, H-O-...-H). A series of
oligomers therefore shares the remainder of its masses modulo ``U``, from which
:mod:`lcmsdeconv.features.polymer` finds the series and reads ``E``; this module names the units
and the end groups that ``E`` is compared with.

The end groups are those of the chemistry (initiator and terminator); a few polymers' are not
fixed by it (radical polymerisations such as povidone's, whose ends depend on the initiator and
chain transfer), and those have none listed: the analysis reports the end mass it measured.
Several units share a formula (vinyl alcohol and ethylene oxide, C2H4O; lactic and acrylic acid,
C3H4O2; glycolic acid and a carboxymethyl group, C2H2O2; propylene oxide and a hydroxypropyl
group, C3H6O): mass alone does not tell them apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations_with_replacement

from .formula import Formula

#: repeat units: id -> (formula, Chinese name)
UNITS: dict[str, tuple[str, str]] = {
    "EO": ("C2H4O", "环氧乙烷（EO，聚乙二醇的单元）"),
    "PO": ("C3H6O", "环氧丙烷（PO，聚丙二醇的单元）"),
    "VP": ("C6H9NO", "N-乙烯基吡咯烷酮（聚维酮的单元）"),
    "LA": ("C3H4O2", "乳酸（聚乳酸的单元）"),
    "GA": ("C2H2O2", "乙醇酸（聚乙醇酸的单元）"),
    "CL": ("C6H10O2", "ε-己内酯（聚己内酯的单元）"),
    "Glc": ("C6H10O5", "脱水葡萄糖（淀粉、糊精、葡聚糖、环糊精的单元）"),
    "DMS": ("C2H6OSi", "二甲基硅氧烷（聚二甲基硅氧烷、二甲硅油的单元）"),
    "VAc": ("C4H6O2", "醋酸乙烯酯（部分醇解聚乙烯醇中的单元）"),
    "HP": ("C3H6O", "羟丙基（羟丙基环糊精、羟丙甲纤维素的取代基）"),
    "HE": ("C2H4O", "羟乙基（羟乙基淀粉的取代基）"),
    "Me": ("CH2", "甲基（甲基化环糊精、甲基纤维素的取代基）"),
    "SBE": ("C4H8O3S", "磺丁醚基（磺丁基倍他环糊精的取代基，以酸计）"),
    "rA": ("C10H12N5O6P", "腺苷酸残基（poly(A) 尾）"),
}

#: fatty acids of the polysorbates' esters: id -> (formula, Chinese name)
FATTY_ACIDS: dict[str, tuple[str, str]] = {
    "C8:0": ("C8H16O2", "辛酸"),
    "C10:0": ("C10H20O2", "癸酸"),
    "C12:0": ("C12H24O2", "月桂酸"),
    "C14:0": ("C14H28O2", "肉豆蔻酸"),
    "C16:0": ("C16H32O2", "棕榈酸"),
    "C16:1": ("C16H30O2", "棕榈油酸"),
    "C18:0": ("C18H36O2", "硬脂酸"),
    "C18:1": ("C18H34O2", "油酸"),
    "C18:2": ("C18H32O2", "亚油酸"),
    "C18:3": ("C18H30O2", "亚麻酸"),
}

#: the polyol cores of the polysorbates' subclasses: id -> (formula, hydroxyls, Chinese name).
#: A polysorbate is a mixture of polyoxyethylene (POE) chains on these cores, esterified with
#: fatty acids: E = core + sum(fatty acid - H2O); the EO units are counted as the series' n
POLYSORBATE_CORES: dict[str, tuple[str, int, str]] = {
    "sorbitan": ("C6H12O5", 4, "POE 山梨坦"),
    "isosorbide": ("C6H10O4", 2, "POE 异山梨醇"),
    "sorbitol": ("C6H14O6", 6, "POE 山梨醇"),
    "peg": ("H2O", 2, "POE（游离聚乙二醇链）"),
}


@dataclass(frozen=True)
class EndGroup:
    """An end group: what a chain holds besides its repeat units, as a formula (possibly with
    negative counts: a 5'-OH, 3'-OH RNA's ends are H2O less HPO3)."""

    id: str
    formula: str
    name_zh: str
    #: plausibility rank among end groups of one mass (0: the polymer's usual one)
    rank: int = 0

    @property
    def mono_mass(self) -> float:
        return end_masses(self)[0]

    @property
    def avg_mass(self) -> float:
        return end_masses(self)[1]


@dataclass(frozen=True)
class Polymer:
    """A polymer: its repeat units (one, or two for a copolymer or a substituted chain) and its
    end groups."""

    id: str
    name_zh: str
    units: tuple[str, ...]
    ends: tuple[EndGroup, ...] = ()
    note_zh: str = ""
    aliases: tuple[str, ...] = field(default=())


def _e(id_: str, formula: str, name_zh: str, rank: int = 0) -> EndGroup:
    return EndGroup(id_, formula, name_zh, rank)


_DIOL = _e("HO/H", "H2O", "HO–/–H（两端羟基）")
_CYCLIC = _e("cyclic", "", "环状（无端基）", 2)
_ACID_ALCOHOL = _e("HO/H", "H2O", "HO–/–H（羧基端/羟基端）")

#: β-cyclodextrin, γ-cyclodextrin and α-cyclodextrin: the cores of the substituted
#: cyclodextrins (cyclic glucose heptamer, octamer and hexamer)
CYCLODEXTRINS = {"alpha": "C36H60O30", "beta": "C42H70O35", "gamma": "C48H80O40"}


def polysorbate_ends(main: str, acids: tuple[str, ...], max_mixed: int = 2) -> tuple[EndGroup, ...]:
    """The end groups of a polysorbate's subclasses: each core (POE sorbitan, isosorbide,
    sorbitol, free POE) with no ester up to as many esters as it has hydroxyls, of ``acids``:
    every mix of up to ``max_mixed`` esters, more esters of the main acid only. Ranked: the
    sorbitan monoester of the main acid first."""
    out: list[EndGroup] = []
    for core, (cf, oh, czh) in POLYSORBATE_CORES.items():
        base = Formula(cf)
        out.append(EndGroup(f"{core}", cf, f"{czh}（未酯化）", 1 if core != "sorbitan" else 0))
        for k in range(1, oh + 1):
            combos = (combinations_with_replacement(acids, k) if k <= max_mixed
                      else [(main,) * k])
            for combo in combos:
                f = base
                for a in combo:
                    f = f + Formula(FATTY_ACIDS[a][0]) - Formula("H2O")
                names = "、".join(f"{FATTY_ACIDS[a][1]}" for a in combo)
                word = {1: "单", 2: "双", 3: "三", 4: "四", 5: "五", 6: "六"}[k]
                rank = 0 if (core == "sorbitan" and combo == (main,)) else (
                    1 if all(a == main for a in combo) else 2)
                out.append(EndGroup(f"{core}+{'+'.join(combo)}", f.hill(),
                                    f"{czh}{word}酯（{names}）", rank))
    return tuple(out)


_PS20_ACIDS = ("C12:0", "C14:0", "C16:0", "C18:0", "C18:1", "C10:0", "C8:0", "C18:2")
_PS80_ACIDS = ("C18:1", "C18:2", "C16:0", "C18:0", "C16:1", "C18:3", "C14:0")

POLYMERS: dict[str, Polymer] = {p.id: p for p in [
    Polymer("peg", "聚乙二醇（PEG、聚氧乙烯）", ("EO",),
            (_DIOL, _e("MeO/H", "CH4O", "CH3O–/–H（甲氧基聚乙二醇，mPEG）"),
             _e("MeO/Me", "C2H6O", "CH3O–/–CH3（二甲醚）", 1),
             _e("stearate", "C18H36O2", "单硬脂酸酯（聚乙二醇硬脂酸酯）", 1),
             _e("distearate", "C36H70O3", "双硬脂酸酯", 2),
             _e("cyclic", "", "环状（无端基）", 3)),
            aliases=("PEG", "mpeg", "mPEG", "macrogol")),
    Polymer("ppg", "聚丙二醇（PPG）", ("PO",),
            (_DIOL, _e("BuO/H", "C4H10O", "C4H9O–/–H（丁醇引发）", 1)), aliases=("PPG",)),
    Polymer("poloxamer", "泊洛沙姆（EO-PO-EO 嵌段共聚物）", ("EO", "PO"), (_DIOL,),
            note_zh="两种单元的组成由质量求解；完整分子的电荷态拥挤，适合读低聚物或酶解/降解片段。",
            aliases=("pluronic",)),
    Polymer("pvp", "聚维酮（PVP）", ("VP",), (),
            note_zh="端基随引发与链转移体系而不同，库中不列，结果给出实测端基质量。",
            aliases=("PVP", "povidone")),
    Polymer("pla", "聚乳酸（PLA）", ("LA",), (_ACID_ALCOHOL, _CYCLIC), aliases=("PLA",)),
    Polymer("plga", "聚乳酸-羟基乙酸（PLGA）", ("LA", "GA"), (_ACID_ALCOHOL, _CYCLIC),
            aliases=("PLGA",)),
    Polymer("pcl", "聚己内酯（PCL）", ("CL",), (_ACID_ALCOHOL, _CYCLIC), aliases=("PCL",)),
    Polymer("polysorbate20", "聚山梨酯 20（吐温 20）", ("EO",),
            polysorbate_ends("C12:0", _PS20_ACIDS), aliases=("PS20", "tween20")),
    Polymer("polysorbate80", "聚山梨酯 80（吐温 80）", ("EO",),
            polysorbate_ends("C18:1", _PS80_ACIDS), aliases=("PS80", "tween80")),
    Polymer("maltodextrin", "麦芽糊精、糊精、葡聚糖（葡萄糖低聚物）", ("Glc",),
            (_e("HO/H", "H2O", "线性（还原端）"), _e("cyclic", "", "环状（环糊精）", 1)),
            aliases=("dextrin", "dextran", "starch")),
    Polymer("hes", "羟乙基淀粉（HES）", ("Glc", "HE"), (_e("HO/H", "H2O", "线性（还原端）"),),
            note_zh="第二个单元为羟乙基取代：组成给出聚合度与摩尔取代度。", aliases=("HES",)),
    Polymer("hp_beta_cd", "羟丙基倍他环糊精（HP-β-CD）", ("HP",),
            (_e("beta-CD", CYCLODEXTRINS["beta"], "β-环糊精母核"),),
            note_zh="系列的 n 即取代数，数均 n 为平均取代度。", aliases=("HPBCD",)),
    Polymer("hp_gamma_cd", "羟丙基γ环糊精（HP-γ-CD）", ("HP",),
            (_e("gamma-CD", CYCLODEXTRINS["gamma"], "γ-环糊精母核"),)),
    Polymer("sbe_beta_cd", "磺丁基倍他环糊精（SBE-β-CD）", ("SBE",),
            (_e("beta-CD", CYCLODEXTRINS["beta"], "β-环糊精母核"),),
            note_zh="以酸的形式计；钠盐在负离子模式下失去质子读出。", aliases=("SBECD",)),
    Polymer("me_beta_cd", "甲基化倍他环糊精（RAMEB 等）", ("Me",),
            (_e("beta-CD", CYCLODEXTRINS["beta"], "β-环糊精母核"),)),
    Polymer("pdms", "聚二甲基硅氧烷（二甲硅油）", ("DMS",),
            (_e("TMS/TMS", "C6H18OSi2", "三甲基硅基封端"),
             _e("HO/H", "H2O", "硅醇封端（HO–/–H）", 1),
             _e("cyclic", "", "环状硅氧烷（D4、D5、D6…）", 1)),
            aliases=("simethicone", "dimethicone")),
    Polymer("poly_a", "poly(A) 尾（RNA）", ("rA",),
            (_e("5OH/3OH", "H2O-HPO3", "5'-OH、3'-OH（RNase T1 切下的 3' 端尾）"),
             _e("5p/3OH", "H2O", "5'-磷酸、3'-OH，或 5'-OH、3'-磷酸"),
             _e("cyclic-p", "", "5'-OH、2',3'-环磷酸", 1)),
            note_zh="负离子模式；n 为尾长（腺苷酸个数）。", aliases=("polyA", "polya")),
]}


def unit_formula(spec: str) -> Formula:
    """A repeat unit by id ("EO") or formula ("C2H4O")."""
    s = str(spec).strip()
    if s in UNITS:
        return Formula(UNITS[s][0])
    return Formula(s)


def unit_label(spec: str) -> str:
    s = str(spec).strip()
    return s if s in UNITS else Formula(s).hill()


def polymer(spec: str | None) -> Polymer | None:
    """A polymer by id or alias (case-insensitive); None for None or "" or an unknown one."""
    if not spec:
        return None
    s = str(spec).strip()
    if s in POLYMERS:
        return POLYMERS[s]
    low = s.lower()
    for p in POLYMERS.values():
        if p.id.lower() == low or any(a.lower() == low for a in p.aliases):
            return p
    return None


def end_group(spec: str) -> EndGroup:
    """An end group given as a formula ("CH4O", "H2O-HPO3") or a mass in Da ("31.018")."""
    s = str(spec).strip()
    try:
        float(s)
    except ValueError:
        _signed_formula(s)  # refuses one that is no formula
        return EndGroup(s, s, s)
    return EndGroup(s, f"mass:{float(s)}", f"{float(s):.4f} Da")


def _signed_formula(text: str) -> Formula:
    """A formula with an optional "-" part ("H2O-HPO3": H2O less HPO3)."""
    if not text:
        return Formula({})
    if "-" in text and not text.startswith("-"):
        a, b = text.split("-", 1)
        return Formula(a) - Formula(b)
    return Formula(text)


def end_masses(e: EndGroup) -> tuple[float, float]:
    """(monoisotopic, average) mass of an end group (a mass given as such for both)."""
    if e.formula.startswith("mass:"):
        m = float(e.formula[5:])
        return m, m
    f = _signed_formula(e.formula) if e.formula else Formula({})
    return float(f.mono_mass), float(f.avg_mass)


def scan_units() -> tuple[str, ...]:
    """The units the analysis looks for when no polymer is named: the common excipients' and
    contaminants' (substituents and the RNA residue only where a polymer names them)."""
    return ("EO", "PO", "VP", "LA", "GA", "CL", "Glc", "DMS")

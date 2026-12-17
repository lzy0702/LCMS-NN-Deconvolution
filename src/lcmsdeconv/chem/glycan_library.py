"""N-glycans of therapeutic antibodies, and the payload attachment chemistries of conjugates.

An N-glycan is carried on an Asn side chain, so the mass it adds to a protein is the sum of its
monosaccharide *residues* (the anhydro forms: every glycosidic bond, the one to the Asn amide
included, loses a water). G0F is therefore HexNAc4Hex3Fuc1 = 1444.53 Da, a value computed from
the residue formulas here, never recalled.

The glycoforms listed are those an IgG expressed in CHO or NS0 cells shows: the fucosylated
complex biantennary forms (G0F/G1F/G2F) with their afucosylated counterparts, the forms that
lost a terminal GlcNAc, the high-mannose forms (Man5-Man9) and the sialylated forms. Their
*relative* amounts depend on the cell line and the process, so no amounts are given: the library
says only which masses to expect.

A molecule carries one glycan per site, so a molecule with two sites (an intact IgG, whose two
heavy chains each carry one) shows the *pairs* of glycoforms: G0F/G0F, G0F/G1F, G1F/G1F, ... .
:func:`combinations` builds those unordered pairs (or triples, ...) and
:func:`combination_label` names them the way a glycan report does.
"""

from __future__ import annotations

from itertools import combinations_with_replacement
from typing import Iterable

from .formula import Formula

#: monosaccharide residues (anhydro): id -> (formula, Chinese name)
RESIDUES: dict[str, tuple[str, str]] = {
    "HexNAc": ("C8H13NO5", "N-乙酰己糖胺（GlcNAc/GalNAc）"),
    "Hex": ("C6H10O5", "己糖（Man/Gal/Glc）"),
    "Fuc": ("C6H10O4", "岩藻糖（脱氧己糖）"),
    "NeuAc": ("C11H17NO8", "唾液酸（Neu5Ac）"),
    "NeuGc": ("C11H17NO9", "N-羟乙酰神经氨酸（Neu5Gc）"),
}

#: the Asn -> Asp change PNGase F leaves at a deglycosylated site (+0.984 Da)
PNGASE_DELTA = "O-HN"


def residue_formula(composition: dict[str, int]) -> Formula:
    """The formula a glycan adds to a protein: the sum of its monosaccharide residues."""
    f = Formula()
    for res, n in composition.items():
        f = f + Formula(RESIDUES[res][0]) * int(n)
    return f


def _g(id_: str, name_zh: str, comp: dict[str, int], kind: str, default: bool = False,
       note_zh: str | None = None) -> dict:
    return {"id": id_, "name_zh": name_zh, "composition": dict(comp), "kind": kind,
            "default": default, "note_zh": note_zh}


#: the glycan classes, for the page's grouping: id -> Chinese name
KINDS: dict[str, str] = {
    "complex": "复合型（双触角）",
    "high_mannose": "高甘露糖型",
    "sialylated": "唾液酸化",
    "none": "无糖基",
}

#: The N-glycans a target can name. ``composition`` is in monosaccharide residues, ``kind`` the
#: class, ``default`` whether the glycoform is listed without being asked for (the forms an IgG
#: shows in quantity). "none" is the aglycosylated site, which has no sugar at all.
GLYCANS: tuple[dict, ...] = (
    _g("G0F", "G0F（HexNAc4Hex3Fuc1）", {"HexNAc": 4, "Hex": 3, "Fuc": 1}, "complex", True,
       "CHO 表达 IgG 的主要糖型，常作为主峰"),
    _g("G1F", "G1F（HexNAc4Hex4Fuc1）", {"HexNAc": 4, "Hex": 4, "Fuc": 1}, "complex", True,
       "一个半乳糖，常为第二主峰；两条触角上的位置异构体同质量"),
    _g("G2F", "G2F（HexNAc4Hex5Fuc1）", {"HexNAc": 4, "Hex": 5, "Fuc": 1}, "complex", True,
       "两个半乳糖"),
    _g("G0", "G0（HexNAc4Hex3）", {"HexNAc": 4, "Hex": 3}, "complex", True,
       "去岩藻糖型（afucosylation），与 ADCC 活性相关"),
    _g("G1", "G1（HexNAc4Hex4）", {"HexNAc": 4, "Hex": 4}, "complex"),
    _g("G2", "G2（HexNAc4Hex5）", {"HexNAc": 4, "Hex": 5}, "complex"),
    _g("G0F-GlcNAc", "G0F−GlcNAc（HexNAc3Hex3Fuc1）", {"HexNAc": 3, "Hex": 3, "Fuc": 1},
       "complex", True, "少一个触角端 GlcNAc 的截短型"),
    _g("G0-GlcNAc", "G0−GlcNAc（HexNAc3Hex3）", {"HexNAc": 3, "Hex": 3}, "complex"),
    _g("Man5", "Man5（HexNAc2Hex5）", {"HexNAc": 2, "Hex": 5}, "high_mannose", True,
       "高甘露糖型，影响清除速率，常作为关键质量属性"),
    _g("Man6", "Man6（HexNAc2Hex6）", {"HexNAc": 2, "Hex": 6}, "high_mannose"),
    _g("Man7", "Man7（HexNAc2Hex7）", {"HexNAc": 2, "Hex": 7}, "high_mannose"),
    _g("Man8", "Man8（HexNAc2Hex8）", {"HexNAc": 2, "Hex": 8}, "high_mannose"),
    _g("Man9", "Man9（HexNAc2Hex9）", {"HexNAc": 2, "Hex": 9}, "high_mannose"),
    _g("G1FS1", "G1FS1（HexNAc4Hex4Fuc1NeuAc1）",
       {"HexNAc": 4, "Hex": 4, "Fuc": 1, "NeuAc": 1}, "sialylated"),
    _g("G2FS1", "G2FS1（HexNAc4Hex5Fuc1NeuAc1）",
       {"HexNAc": 4, "Hex": 5, "Fuc": 1, "NeuAc": 1}, "sialylated"),
    _g("G2FS2", "G2FS2（HexNAc4Hex5Fuc1NeuAc2）",
       {"HexNAc": 4, "Hex": 5, "Fuc": 1, "NeuAc": 2}, "sialylated"),
    _g("G2FS1g", "G2FS1（Neu5Gc，HexNAc4Hex5Fuc1NeuGc1）",
       {"HexNAc": 4, "Hex": 5, "Fuc": 1, "NeuGc": 1}, "sialylated",
       note_zh="NS0、SP2/0 等鼠源细胞系表达时出现的非人源唾液酸"),
    _g("none", "无糖基（aglycosylated）", {}, "none", True,
       note_zh="该位点未被糖基化（需与 PNGase F 处理区分：后者使 Asn 变为 Asp，+0.98 Da）"),
)

GLYCAN_BY_ID: dict[str, dict] = {g["id"]: g for g in GLYCANS}

#: the glycan a target carries at every site unless another is chosen
DEFAULT_GLYCAN = "G0F"

#: the glycoforms listed beside the target unless the user chooses the list
DEFAULT_LIST: tuple[str, ...] = tuple(g["id"] for g in GLYCANS if g["default"])

#: at most this many glycoform combinations are listed (a molecule with several sites)
MAX_COMBINATIONS = 200


def glycan(spec: str | None) -> dict | None:
    """A glycan by id, case-insensitively and ignoring spaces, or None."""
    if spec is None:
        return None
    key = str(spec).strip().lower().replace(" ", "").replace("–", "-").replace("−", "-")
    for g in GLYCANS:
        if g["id"].lower() == key:
            return g
    return None


def formula(id_: str) -> Formula:
    """What the glycan of this id adds to a protein."""
    return residue_formula(GLYCAN_BY_ID[id_]["composition"])


def masses(id_: str) -> tuple[float, float]:
    """``(mono, average)`` of what the glycan adds."""
    f = formula(id_)
    return float(f.mono_mass), float(f.avg_mass)


def combinations(ids: Iterable[str], sites: int,
                 limit: int = MAX_COMBINATIONS) -> list[tuple[str, ...]]:
    """The unordered combinations of ``ids`` over ``sites`` glycosylation sites, in the order of
    the library (so that the first is the combination of the first glycan at every site), cut to
    ``limit``. A molecule cannot tell its sites apart in MS1, so G0F/G1F and G1F/G0F are one."""
    order = {g["id"]: i for i, g in enumerate(GLYCANS)}
    got = [i for i in ids if i in GLYCAN_BY_ID]
    got.sort(key=lambda i: order[i])
    if sites <= 0 or not got:
        return []
    out = [tuple(c) for c in combinations_with_replacement(got, sites)]
    out.sort(key=lambda c: (sum(order[i] for i in c), [order[i] for i in c]))
    return out[:limit]


def combination_label(combo: Iterable[str]) -> str:
    """How a glycan report names a combination: ``G0F/G1F``, the aglycosylated site a dash."""
    return "/".join("—" if i == "none" else i for i in combo)


def combination_formula(combo: Iterable[str]) -> Formula:
    """What a combination of glycans adds to a protein."""
    f = Formula()
    for i in combo:
        f = f + formula(i)
    return f


#: How a payload is attached, and what the bond does to the mass. ``delta`` is the signed formula
#: added once per payload *beyond* the payload's own composition: a maleimide payload adds itself
#: to a thiol freed by reducing an interchain disulfide (so +H per payload), an NHS ester given
#: as its acid loses water in forming the amide, and "none" is for a payload given as the net
#: addition already.
ATTACHMENTS: tuple[dict, ...] = (
    {"id": "cys", "name_zh": "半胱氨酸（链间二硫键还原后的巯基，马来酰亚胺加成）",
     "name_en": "cysteine (maleimide onto a reduced interchain thiol)", "delta": "H",
     "default": True,
     "note_zh": "每个载荷占用一个巯基：相对于完整抗体，每个载荷使质量增加「载荷 + H」"},
    {"id": "lys", "name_zh": "赖氨酸（活化酯成酰胺，载荷按酸计）",
     "name_en": "lysine (amide from an activated ester; payload given as the acid)",
     "delta": "-H2O",
     "note_zh": "载荷以羧酸形式给出时，成酰胺脱去一分子水"},
    {"id": "none", "name_zh": "直接按净增组成计（不另加减原子）",
     "name_en": "as given (net addition)", "delta": "",
     "note_zh": "载荷已按「连接后净增加的组成」给出时选此项"},
)

ATTACHMENT_BY_ID: dict[str, dict] = {a["id"]: a for a in ATTACHMENTS}

#: the attachment chemistry assumed unless another is chosen
DEFAULT_ATTACHMENT = "cys"

#: the highest payload count a target lists by default (a cysteine-linked ADC has at most 8)
DEFAULT_MAX_DAR = 8

#: the highest payload count a target may ask for
MAX_DAR = 32

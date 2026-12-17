"""Protecting groups, side reactions and conjugate (linker) groups of synthetic peptides.

The tables here describe what a solid-phase synthesis (SPPS) and the conjugation chemistry of a
peptide drug leave behind, so that a target given by its sequence or its amino-acid composition
can list the products that are expected beside it (:func:`lcmsdeconv.chem.target.related`) and
so that a difference of two deconvolved masses can be named
(:mod:`lcmsdeconv.chem.modifications`).

Every ``delta`` is a signed formula ("what is gained" then "-what is lost", as
:func:`lcmsdeconv.chem.formula.parse_formula` with ``allow_negative``) of the *whole product*
against the target: ``C4H8`` is one tert-butyl group left on, ``-H2O`` the loss of water.
Deltas are derived from the group's structure; the masses are therefore computed, never recalled
(``+Pbf`` is C13H16O3S = 252.0820 Da, not a remembered 252.09).

The tables hold no quantities: how likely an impurity is depends on the sequence, the resin and
the cleavage cocktail, which the software cannot know. What is listed is only what is
chemically possible for the residues the target holds.
"""

from __future__ import annotations

#: Side-chain and terminal protecting groups, by the synthesis scheme that uses them. ``delta``
#: is the group left on one site (the protected form less the free form); ``residues`` the
#: one-letter codes it protects; ``n_term`` whether it also sits on the N-terminal a-amine;
#: ``scheme`` "fmoc" (Fmoc/tBu, the default of peptide-drug manufacture), "boc" (Boc/Bzl) or
#: "any"; ``default`` whether a target lists it without being told the group was used (an
#: orthogonal group such as Mtt or Mmt is used only for a selective modification, so it is kept
#: out of the default list but still names a mass difference).
PROTECTING_GROUPS: tuple[dict, ...] = (
    {"id": "tbu", "name_zh": "叔丁基（tBu / OtBu）", "name_en": "tBu / OtBu", "delta": "C4H8",
     "residues": "STYDE", "n_term": False, "scheme": "fmoc", "default": True,
     "basis_zh": "Fmoc/tBu 路线中 Ser/Thr/Tyr 的羟基、Asp/Glu 的羧基以叔丁基保护，TFA 裂解不完全时残留"},
    {"id": "boc", "name_zh": "叔丁氧羰基（Boc）", "name_en": "Boc", "delta": "C5H8O2",
     "residues": "KW", "n_term": False, "scheme": "fmoc", "default": True,
     "basis_zh": "Fmoc/tBu 路线中 Lys 的 ε-氨基、Trp 的吲哚氮以 Boc 保护，裂解不完全时残留"},
    {"id": "trt", "name_zh": "三苯甲基（Trt）", "name_en": "Trt (trityl)", "delta": "C19H14",
     "residues": "NQCH", "n_term": False, "scheme": "fmoc", "default": True,
     "basis_zh": "Asn/Gln 的酰胺、Cys 的巯基、His 的咪唑以三苯甲基保护，裂解不完全时残留"},
    {"id": "pbf", "name_zh": "Pbf（五甲基二氢苯并呋喃磺酰）", "name_en": "Pbf",
     "delta": "C13H16O3S", "residues": "R", "n_term": False, "scheme": "fmoc", "default": True,
     "basis_zh": "Arg 的胍基以 Pbf 保护，是最难脱除的保护基之一，长肽中常见残留"},
    {"id": "fmoc", "name_zh": "Fmoc（芴甲氧羰基）", "name_en": "Fmoc", "delta": "C15H10O2",
     "residues": "", "n_term": True, "scheme": "fmoc", "default": True,
     "basis_zh": "最后一个残基的 Fmoc 未脱除（脱保护不完全），N 端仍带 Fmoc"},
    {"id": "acm", "name_zh": "乙酰氨基甲基（Acm）", "name_en": "Acm", "delta": "C3H5NO",
     "residues": "C", "n_term": False, "scheme": "any", "default": True,
     "basis_zh": "多对二硫键的肽常用 Acm 保护部分 Cys，碘氧化或银盐脱除不完全时残留"},
    {"id": "mtt", "name_zh": "4-甲基三苯甲基（Mtt）", "name_en": "Mtt", "delta": "C20H16",
     "residues": "K", "n_term": False, "scheme": "fmoc", "default": False,
     "basis_zh": "需要选择性修饰 Lys 时用 Mtt 临时保护，稀 TFA 脱除不完全时残留"},
    {"id": "mmt", "name_zh": "4-甲氧基三苯甲基（Mmt）", "name_en": "Mmt", "delta": "C20H16O",
     "residues": "KC", "n_term": False, "scheme": "fmoc", "default": False,
     "basis_zh": "Lys 或 Cys 的临时保护基，稀 TFA 脱除不完全时残留"},
    {"id": "ivdde", "name_zh": "ivDde", "name_en": "ivDde", "delta": "C13H18O2",
     "residues": "K", "n_term": False, "scheme": "fmoc", "default": False,
     "basis_zh": "Lys 支链修饰（脂肪酸、连接臂）常用 ivDde 保护，肼解不完全时残留"},
    {"id": "bzl", "name_zh": "苄基（Bzl / OBzl）", "name_en": "Bzl / OBzl", "delta": "C7H6",
     "residues": "STYDEC", "n_term": False, "scheme": "boc", "default": True,
     "basis_zh": "Boc/Bzl 路线的支链保护基，HF 裂解不完全时残留"},
    {"id": "cbz", "name_zh": "苄氧羰基（Z / Cbz）", "name_en": "Z (Cbz)", "delta": "C8H6O2",
     "residues": "K", "n_term": True, "scheme": "boc", "default": True,
     "basis_zh": "Boc/Bzl 路线中 Lys 的 ε-氨基保护基，裂解不完全时残留"},
)

#: Side reactions and degradation products a sequence makes possible. ``requires`` says when one
#: applies: ``residues`` (any of these one-letter codes is present), ``first`` / ``last`` (the
#: N- or C-terminal residue, sequence targets only), ``n_term`` / ``c_term`` (the terminus is
#: this), ``free_thiol`` (a cysteine that no disulfide uses), ``basic`` (an arginine, lysine,
#: histidine or a free N-terminal amine). ``dimer`` marks a product of two molecules (2M, then
#: the delta). ``adduct`` marks what is not a covalent change of the molecule but travels with
#: it (a counter-ion), so that a report can tell the two apart.
SIDE_REACTIONS: tuple[dict, ...] = (
    {"id": "aspartimide", "synthesis": True, "label_zh": "天冬酰亚胺（−H2O，Asp 的环化）",
     "label_en": "aspartimide (-H2O)", "delta": "-H2O", "requires": {"residues": "D"},
     "basis_zh": "Asp 在哌啶脱保护中环化成天冬酰亚胺，Asp-Gly、Asp-Ser 等序列尤其容易"},
    {"id": "piperidide", "synthesis": True, "label_zh": "哌啶加成物（+67.0786，天冬酰亚胺开环）",
     "label_en": "aspartimide piperidide", "delta": "C5H9N-O", "requires": {"residues": "D"},
     "basis_zh": "天冬酰亚胺被哌啶开环，是 Fmoc 合成中 Asp 序列的典型杂质"},
    {"id": "pyroglu_q", "label_zh": "N 端焦谷氨酸（−NH3，由 N 端 Gln 生成）",
     "label_en": "N-terminal pyro-Glu from Gln (-NH3)", "delta": "-NH3",
     "requires": {"first": "Q", "n_term": "H"},
     "basis_zh": "N 端谷氨酰胺易环化失氨成焦谷氨酸，是肽药物的常见降解物"},
    {"id": "pyroglu_e", "label_zh": "N 端焦谷氨酸（−H2O，由 N 端 Glu 生成）",
     "label_en": "N-terminal pyro-Glu from Glu (-H2O)", "delta": "-H2O",
     "requires": {"first": "E", "n_term": "H"},
     "basis_zh": "N 端谷氨酸环化失水成焦谷氨酸"},
    {"id": "trp_kyn", "label_zh": "Trp 氧化成犬尿氨酸（+3.9949）",
     "label_en": "Trp -> kynurenine (+O -C)", "delta": "O-C", "requires": {"residues": "W"},
     "basis_zh": "色氨酸的氧化降解产物之一（先成 N-甲酰犬尿氨酸再失去甲酰基）"},
    {"id": "dehydroalanine", "label_zh": "脱氢丙氨酸（−H2S，Cys 的 β-消除）",
     "label_en": "dehydroalanine (-H2S)", "delta": "-H2S", "requires": {"residues": "C"},
     "basis_zh": "碱性条件下 Cys 或二硫键发生 β-消除，失去 H2S"},
    {"id": "amide_hydrolysis", "label_zh": "C 端酰胺水解为游离羧基（+0.984）",
     "label_en": "C-terminal amide hydrolysed to the acid", "delta": "O-NH",
     "requires": {"c_term": "amide"},
     "basis_zh": "C 端酰胺水解；与脱酰胺（Asn/Gln）质量变化相同"},
    {"id": "disulfide_dimer", "label_zh": "二硫键二聚体（2M−2H）",
     "label_en": "disulfide dimer (2M-2H)", "delta": "-H2", "dimer": True,
     "requires": {"free_thiol": True},
     "basis_zh": "游离巯基在空气中氧化，两分子之间成二硫键"},
    {"id": "disulfide_reduced", "label_zh": "二硫键被还原（+H2，1 对）",
     "label_en": "one disulfide reduced (+H2)", "delta": "H2", "requires": {"disulfides": True},
     "basis_zh": "二硫键氧化成环不完全，或样品被还原；多对二硫键时还会出现错配异构体（质量相同）"},
    {"id": "tfa_adduct", "synthesis": True, "label_zh": "三氟乙酸加合（+113.9929）", "label_en": "TFA adduct",
     "delta": "C2HF3O2", "adduct": True, "requires": {"basic": True},
     "basis_zh": "合成与纯化残留的三氟乙酸与碱性基团成盐，常随样品进入质谱（非共价）"},
)

#: Conjugate and linker groups of peptide, oligonucleotide and protein drugs: what the group adds
#: to the molecule (``delta``), which compound classes it belongs to, and the impurities it
#: brings (``items``: the same shape, each a change of the whole conjugate). Used to name a
#: difference of two deconvolved masses; the conjugate itself is part of the target's own
#: composition, so it is not listed as a related product of the target.
CONJUGATE_GROUPS: tuple[dict, ...] = (
    {"id": "gamma_glu", "name_zh": "γ-谷氨酸间隔臂（γGlu）", "name_en": "gamma-Glu spacer",
     "delta": "C5H7NO3", "classes": ("peptide",),
     "note_zh": "脂肪酸修饰肽（利拉鲁肽、司美格鲁肽等）连接臂的组成单元"},
    {"id": "aeea", "name_zh": "AEEA（OEG）间隔臂", "name_en": "AEEA / OEG spacer",
     "delta": "C6H11NO3", "classes": ("peptide",),
     "note_zh": "8-氨基-3,6-二氧杂辛酸，司美格鲁肽等的连接臂单元（常为两个）"},
    {"id": "palmitoyl", "name_zh": "棕榈酰基（C16 脂肪酸）", "name_en": "palmitoyl (C16)",
     "delta": "C16H30O", "classes": ("peptide",), "note_zh": "利拉鲁肽型脂肪酸修饰"},
    {"id": "myristoyl", "name_zh": "肉豆蔻酰基（C14 脂肪酸）", "name_en": "myristoyl (C14)",
     "delta": "C14H26O", "classes": ("peptide",), "note_zh": "脂肪酸修饰肽"},
    {"id": "stearoyl", "name_zh": "硬脂酰基（C18 脂肪酸）", "name_en": "stearoyl (C18)",
     "delta": "C18H34O", "classes": ("peptide",), "note_zh": "脂肪酸修饰肽"},
    {"id": "diacid_c16", "name_zh": "C16 二元酸酰基", "name_en": "C16 diacid",
     "delta": "C16H28O3", "classes": ("peptide",), "note_zh": "白蛋白结合型脂肪二酸修饰"},
    {"id": "diacid_c18", "name_zh": "C18 二元酸酰基", "name_en": "C18 diacid",
     "delta": "C18H32O3", "classes": ("peptide",), "note_zh": "司美格鲁肽型脂肪二酸修饰"},
    {"id": "diacid_c20", "name_zh": "C20 二元酸酰基", "name_en": "C20 diacid",
     "delta": "C20H36O3", "classes": ("peptide",), "note_zh": "替尔泊肽型脂肪二酸修饰"},
    {"id": "aeea2_gglu_c18", "name_zh": "AEEA-AEEA-γGlu-C18 二元酸支链",
     "name_en": "AEEA2-gamma-Glu-C18 diacid side chain", "delta": "C35H61N3O12",
     "classes": ("peptide",),
     "note_zh": "司美格鲁肽型完整支链；缺少整条支链是该类药物的主要相关物质"},
    {"id": "mc", "name_zh": "马来酰亚胺己酰基（MC）", "name_en": "maleimidocaproyl (MC)",
     "delta": "C10H11NO3", "classes": ("peptide",),
     "note_zh": "抗体/多肽偶联常用的马来酰亚胺连接臂",
     "items": ({"id": "ring_opened", "delta": "H2O", "label_zh": "马来酰亚胺环水解开环（+H2O）",
                "label_en": "maleimide ring hydrolysed (+H2O)",
                "basis_zh": "马来酰亚胺或硫醚琥珀酰亚胺环在水中开环"},)},
    {"id": "biotin", "name_zh": "生物素（酰胺连接）", "name_en": "biotin (amide)",
     "delta": "C10H14N2O2S", "classes": ("peptide",),
     "items": ({"id": "sulfoxide", "delta": "O", "label_zh": "生物素亚砜（+O）",
                "label_en": "biotin sulfoxide",
                "basis_zh": "生物素的硫醚易被氧化"},)},
    {"id": "fitc", "name_zh": "FITC（硫脲连接）", "name_en": "FITC (thiourea)",
     "delta": "C21H11NO5S", "classes": ("peptide",), "note_zh": "荧光标记肽"},
    {"id": "dota", "name_zh": "DOTA（酰胺连接）", "name_en": "DOTA (amide)",
     "delta": "C16H26N4O7", "classes": ("peptide",), "note_zh": "放射性核素螯合剂"},
    {"id": "nota", "name_zh": "NOTA（酰胺连接）", "name_en": "NOTA (amide)",
     "delta": "C12H19N3O5", "classes": ("peptide",), "note_zh": "放射性核素螯合剂"},
    {"id": "dtpa", "name_zh": "DTPA（酰胺连接）", "name_en": "DTPA (amide)",
     "delta": "C14H21N3O9", "classes": ("peptide",), "note_zh": "放射性核素螯合剂"},
    {"id": "galnac", "name_zh": "GalNAc（N-乙酰半乳糖胺）", "name_en": "GalNAc",
     "delta": "C8H13NO5", "classes": ("dna", "rna", "ps_dna", "ps_rna"),
     "note_zh": "siRNA 肝靶向配体，常为三价；少一个糖是常见相关物质",
     "items": ({"id": "acetyl_on", "delta": "C2H2O", "label_zh": "多 1 个乙酰基（+C2H2O）",
                "label_en": "one acetyl group left on",
                "basis_zh": "糖羟基的 O-乙酰保护未脱尽"},)},
)

#: one-letter code -> three-letter code, for the labels of the products a sequence makes possible
THREE_LETTER_BY_CODE: dict[str, str] = {
    "A": "Ala", "R": "Arg", "N": "Asn", "D": "Asp", "C": "Cys", "Q": "Gln", "E": "Glu",
    "G": "Gly", "H": "His", "I": "Ile", "L": "Leu", "K": "Lys", "M": "Met", "F": "Phe",
    "P": "Pro", "S": "Ser", "T": "Thr", "W": "Trp", "Y": "Tyr", "V": "Val", "U": "Sec",
    "O": "Pyl",
}

#: residues an impurity may be placed on: the basic side chains (with the free N-terminal amine)
BASIC_RESIDUES = "RKH"


def residue_name(code: str) -> str:
    """The three-letter name of a one-letter code ("G" -> "Gly"), or the code itself."""
    return THREE_LETTER_BY_CODE.get(code, code)


def residue_names(codes: str) -> str:
    """The three-letter names of several codes, in the order given ("STY" -> "Ser/Thr/Tyr")."""
    return "/".join(residue_name(c) for c in codes)

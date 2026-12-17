"""Sample information: theoretical values of a target molecule and its match to species."""

import json
import random
import re
import time

import pytest

from lcmsdeconv.chem import glycan_library
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.modifications import MODIFICATIONS
from lcmsdeconv.chem.target import (
    DNA_RESIDUES,
    ISOTOPE_STEP,
    RNA_RESIDUES,
    compute,
    library,
    match,
    parse_formula,
    related,
)
from lcmsdeconv.synth.compounds import AA_FORMULA, peptide_formula

S_FOR_O_MONO = 15.97716  # 31.97207 - 15.99491
HPO3_MONO = Formula("HPO3").mono_mass
CJK = re.compile(r"[一-鿿]")


def ok(spec):
    r = compute(spec)
    assert r["ok"], r["errors_zh"]
    return r


def err(spec):
    r = compute(spec)
    assert not r["ok"]
    assert r["errors_zh"] and all(CJK.search(m) for m in r["errors_zh"])
    assert r["mono_mass"] is None and r["average_mass"] is None and r["related"] == []
    return " ".join(r["errors_zh"])


# ----------------------------------------------------------------------------- formula, masses
def test_glucose_masses_and_pattern():
    r = ok({"kind": "formula", "formula": "C6H12O6", "name": "葡萄糖"})
    assert r["formula"] == "C6H12O6"
    assert r["mono_mass"] == pytest.approx(180.06339, abs=1e-4)
    assert r["average_mass"] == pytest.approx(180.156, abs=1e-3)
    assert r["most_abundant_mass"] == pytest.approx(r["mono_mass"], abs=1e-6)
    pat = r["pattern"]
    assert pat["mass"][0] == pytest.approx(r["mono_mass"], abs=1e-6)
    assert max(pat["abundance"]) == pytest.approx(1.0)
    assert min(pat["abundance"]) >= 1e-3
    assert len(pat["mass"]) == len(pat["abundance"]) >= 2
    assert "葡萄糖" in r["description_zh"] and "C6H12O6" in r["description_zh"]
    # common transformation products the formula allows: no halogen or boron products here
    kinds = [x["kind"] for x in r["related"]]
    assert "sm_oxidation" in kinds and "sm_dehydration" in kinds
    assert not [k for k in kinds if k in ("sm_dechlorination", "sm_deboronation_boh2")]
    assert ok({"kind": "formula", "formula": "C6H12O6", "transformations": "none"})["related"] == []


def test_formula_notation():
    assert parse_formula("Ca(OH)2") == Formula("CaH2O2")
    assert parse_formula("C2H4O-H2O") == Formula("C2H2")
    assert parse_formula("2H2O") == Formula("H4O2")
    assert parse_formula("-H2O", allow_negative=True) == Formula("H-2O-1")
    assert parse_formula("C6H12O6·H2O") == Formula("C6H14O7")
    # full-width characters typed with a Chinese input method
    assert ok({"kind": "formula", "formula": "Ｃ６Ｈ１２Ｏ６"})["formula"] == "C6H12O6"
    # Hill order: C, H, then alphabetical; without C alphabetical
    assert ok({"kind": "formula", "formula": "O4SH2"})["formula"] == "H2O4S"


def test_large_target_most_abundant_mass_is_not_mono():
    r = ok({"kind": "peptide_composition",
            "composition": {"A": 80, "G": 60, "L": 70, "K": 50, "E": 60, "S": 40}})
    assert r["most_abundant_mass"] > r["mono_mass"] + 5
    assert r["average_mass"] > r["mono_mass"] + 10
    assert max(r["pattern"]["abundance"]) == pytest.approx(1.0)


# ----------------------------------------------------------------------------- oligonucleotides
# nucleoside formulas (textbook values) and the residue they give in a phosphodiester chain:
# nucleoside + H3PO4 - 2 H2O
NUCLEOSIDES = {
    ("dna", "A"): "C10H13N5O3",  # 2'-deoxyadenosine
    ("dna", "C"): "C9H13N3O4",  # 2'-deoxycytidine
    ("dna", "G"): "C10H13N5O4",  # 2'-deoxyguanosine
    ("dna", "T"): "C10H14N2O5",  # thymidine
    ("rna", "A"): "C10H13N5O4",  # adenosine
    ("rna", "C"): "C9H13N3O5",  # cytidine
    ("rna", "G"): "C10H13N5O5",  # guanosine
    ("rna", "U"): "C9H12N2O6",  # uridine
}


def test_residue_tables_from_nucleosides():
    for (bb, b), nuc in NUCLEOSIDES.items():
        table = DNA_RESIDUES if bb == "dna" else RNA_RESIDUES
        assert Formula(table[b]) == Formula(nuc) + Formula("H3PO4") - Formula("H2O") * 2, (bb, b)


def test_residue_tables_agree_with_named_residue_losses():
    deltas = {m.name: m.delta for m in MODIFICATIONS}
    for b, f in DNA_RESIDUES.items():
        assert deltas[f"n-1 (d{b})"] == pytest.approx(-Formula(f).mono_mass, abs=1e-9)
    for b, f in RNA_RESIDUES.items():
        assert deltas[f"n-1 ({b})"] == pytest.approx(-Formula(f).mono_mass, abs=1e-9)


def test_dinucleotides_and_mononucleotides():
    # d(ApA): 2 deoxyadenosine + H3PO4 - 2 H2O = C20H25N10O8P (MW 564.4)
    r = ok({"kind": "oligo_sequence", "sequence": "AA", "backbone": "dna"})
    assert r["formula"] == "C20H25N10O8P"
    assert r["average_mass"] == pytest.approx(564.45, abs=0.02)
    # d(TpT): C20H27N4O12P (MW 546.4)
    r = ok({"kind": "oligo_sequence", "sequence": "TT"})
    assert r["formula"] == "C20H27N4O12P"
    assert r["average_mass"] == pytest.approx(546.42, abs=0.02)
    # thymidine 5'-monophosphate C10H15N2O8P, monoisotopic 322.0566
    r = ok({"kind": "oligo_sequence", "sequence": "T", "five_prime": "phosphate"})
    assert r["formula"] == "C10H15N2O8P"
    assert r["mono_mass"] == pytest.approx(322.0566, abs=1e-4)
    # RNA: ApA C20H25N10O10P, UpU C18H23N4O14P, UMP C9H13N2O9P (monoisotopic 324.0359)
    assert ok({"kind": "oligo_sequence", "sequence": "AA", "backbone": "rna"})["formula"] \
        == "C20H25N10O10P"
    assert ok({"kind": "oligo_sequence", "sequence": "UU"})["formula"] == "C18H23N4O14P"
    r = ok({"kind": "oligo_sequence", "sequence": "U", "five_prime": "phosphate"})
    assert r["formula"] == "C9H13N2O9P"
    assert r["mono_mass"] == pytest.approx(324.0359, abs=1e-4)
    # 3'-phosphate: the same composition as a 5'-phosphate
    assert ok({"kind": "oligo_sequence", "sequence": "T", "three_prime": "phosphate"})[
        "formula"] == "C10H15N2O8P"


def test_dna_average_mass_matches_published_formula():
    # the common oligonucleotide calculator formula (no 5'-phosphate):
    # MW = 313.21 A + 304.2 T + 289.18 C + 329.21 G - 61.96
    rng = random.Random(3)
    seq = "".join(rng.choice("ACGT") for _ in range(25))
    r = ok({"kind": "oligo_sequence", "sequence": seq, "backbone": "dna"})
    n = {b: seq.count(b) for b in "ACGT"}
    published = 313.21 * n["A"] + 304.2 * n["T"] + 289.18 * n["C"] + 329.21 * n["G"] - 61.96
    assert r["average_mass"] == pytest.approx(published, abs=0.15)


def test_terminal_phosphates_and_phosphorothioates():
    base = ok({"kind": "oligo_sequence", "sequence": "ACGTACGT"})
    p5 = ok({"kind": "oligo_sequence", "sequence": "ACGTACGT", "five_prime": "phosphate"})
    p53 = ok({"kind": "oligo_sequence", "sequence": "ACGTACGT", "five_prime": "phosphate",
              "three_prime": "phosphate"})
    assert p5["mono_mass"] - base["mono_mass"] == pytest.approx(HPO3_MONO, abs=1e-6)
    assert p53["mono_mass"] - base["mono_mass"] == pytest.approx(2 * HPO3_MONO, abs=1e-6)
    stars = ok({"kind": "oligo_sequence", "sequence": "A*C*G*TACGT"})
    assert stars["mono_mass"] - base["mono_mass"] == pytest.approx(3 * S_FOR_O_MONO, abs=1e-4)
    alone = ok({"kind": "oligo_sequence", "sequence": "ACGTACGT", "ps_count": 3})
    agree = ok({"kind": "oligo_sequence", "sequence": "A*C*G*TACGT", "ps_count": 3})
    assert alone["formula"] == stars["formula"] == agree["formula"]
    assert stars["details"]["sequence"] == "A*C*G*TACGT"
    assert stars["details"]["ps_count"] == 3


def test_sequence_notations():
    ref = ok({"kind": "oligo_sequence", "sequence": "A*C*GT", "backbone": "dna"})
    for text in ("a*c*gt", "5'-A*C*G-T-3'", "A * C * G T", "dA*dC*dGdT", "d(A*C*GT)",
                 "5′-A*C*GT-3′", "DA*DC*DGDT", "D(A*C*GT)", "5'DA*DC*DGDT3'"):
        r = ok({"kind": "oligo_sequence", "sequence": text})
        assert r["formula"] == ref["formula"], text
    # the backbone follows from T or U when not given
    assert ok({"kind": "oligo_sequence", "sequence": "ACGU"})["details"]["backbone"] == "rna"
    assert ok({"kind": "oligo_sequence", "sequence": "ACGT"})["details"]["backbone"] == "dna"
    r = ok({"kind": "oligo_sequence", "sequence": "ACG"})
    assert r["details"]["backbone"] == "dna" and r["warnings_zh"]
    # ps_count 0 (a form's default) with a starred sequence: the stars count
    r = ok({"kind": "oligo_sequence", "sequence": "A*C*GT", "ps_count": 0})
    assert r["formula"] == ref["formula"] and r["warnings_zh"]


def test_oligo_composition_equals_sequence():
    seq = "ACGUUGCAAG"
    a = ok({"kind": "oligo_sequence", "sequence": seq, "backbone": "rna", "ps_count": 4})
    counts = {b: seq.count(b) for b in "ACGU"}
    b = ok({"kind": "oligo_composition", "composition": counts, "backbone": "rna",
            "ps_count": 4})
    c = ok({"kind": "oligo_composition", "composition": "A3 C2 G3 U2", "backbone": "rna",
            "ps_count": "4"})
    assert a["formula"] == b["formula"] == c["formula"]
    d = ok({"kind": "oligo_composition", "composition": {"dA": 2, "t": 1}})
    assert d["formula"] == ok({"kind": "oligo_sequence", "sequence": "AAT"})["formula"]


def test_oligo_errors_in_chinese():
    assert "不允许的字母" in err({"kind": "oligo_sequence", "sequence": "ACGX",
                                  "backbone": "dna"})
    assert "U" in err({"kind": "oligo_sequence", "sequence": "ACGU", "backbone": "dna"})
    assert "T" in err({"kind": "oligo_sequence", "sequence": "ACGT", "backbone": "rna"})
    assert "大于连接数" in err({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 4})
    assert "不一致" in err({"kind": "oligo_sequence", "sequence": "A*CGT", "ps_count": 2})
    assert "请输入核酸序列" in err({"kind": "oligo_sequence", "sequence": "  "})
    assert "开头" in err({"kind": "oligo_sequence", "sequence": "*ACGT"})
    assert "结尾" in err({"kind": "oligo_sequence", "sequence": "ACGT*"})
    assert "连续" in err({"kind": "oligo_sequence", "sequence": "AC**GT"})
    assert "无法识别" in err({"kind": "oligo_sequence", "sequence": "AC@GT"})
    assert "整数" in err({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 1.5})
    assert "整数" in err({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": -1})
    assert "大于连接数" in err({"kind": "oligo_composition", "composition": {"A": 3},
                                 "ps_count": 3})
    assert "不允许的字母" in err({"kind": "oligo_composition",
                                  "composition": {"A": 3, "T": 2}, "backbone": "rna"})
    assert "总数为 0" in err({"kind": "oligo_composition", "composition": {"A": 0}})
    assert "请输入" in err({"kind": "oligo_composition", "composition": {}})
    assert "5' 端" in err({"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": "x"})
    assert "骨架" in err({"kind": "oligo_sequence", "sequence": "ACG", "backbone": "pna"})


# ----------------------------------------------------------------------------- peptides
def test_peptide_known_masses():
    r = ok({"kind": "peptide_sequence", "sequence": "GGG"})
    assert r["formula"] == "C6H11N3O4"
    assert r["mono_mass"] == pytest.approx(189.07496, abs=1e-4)
    # angiotensin II (DRVYIHPF): C50H71N13O12, monoisotopic 1045.5345
    r = ok({"kind": "peptide_sequence", "sequence": "DRVYIHPF"})
    assert r["formula"] == "C50H71N13O12"
    assert r["mono_mass"] == pytest.approx(1045.5345, abs=1e-3)
    assert r["average_mass"] == pytest.approx(1046.18, abs=0.02)
    for text in ("H-DRVYIHPF-OH", "drvyihpf", "H-Asp-Arg-Val-Tyr-Ile-His-Pro-Phe-OH",
                 ">sp|test\nDRVY IHPF\n", "1 DRVYIHPF 8",
                 # three-letter codes in any case when separated; capitalized when together
                 # (a form may drop the dashes: H-Asp-...-OH arrives as HAsp...PheOH)
                 "ASP-ARG-VAL-TYR-ILE-HIS-PRO-PHE", "asp-arg-val-tyr-ile-his-pro-phe",
                 "Asp Arg Val Tyr Ile His Pro Phe", "HAspArgValTyrIleHisProPheOH",
                 "AspArgValTyrIleHisProPhe", "h-asp_arg_val_tyr_ile_his_pro_phe-oh"):
        assert ok({"kind": "peptide_sequence", "sequence": text})["formula"] == r["formula"], text


def test_peptide_three_letter_notation():
    asp_arg_val = ok({"kind": "peptide_sequence", "sequence": "DRV"})
    assert asp_arg_val["formula"] == "C15H28N6O6"
    for text in ("ASP-ARG-VAL", "asp-arg-val", "Asp-Arg-Val", "H-Asp-Arg-Val-OH", "HAspArgValOH",
                 "L-Asp-D-Arg-Val"):
        r = ok({"kind": "peptide_sequence", "sequence": text})
        assert r["formula"] == "C15H28N6O6", text
        assert r["details"]["sequence"] == "DRV"
    # undashed end groups with capitalized codes: Ac-Asp-Arg-NH2
    r = ok({"kind": "peptide_sequence", "sequence": "AcAspArgNH2"})
    assert r["details"]["n_term"] == "acetyl" and r["details"]["c_term"] == "amide"
    assert r["formula"] == ok({"kind": "peptide_sequence", "sequence": "DR", "n_term": "acetyl",
                               "c_term": "amide"})["formula"]
    # D-amino acids: a configuration prefix or lower case does not change the composition
    assert ok({"kind": "peptide_sequence", "sequence": "D-Ala-Gly"})["formula"] == ok(
        {"kind": "peptide_sequence", "sequence": "AG"})["formula"]
    rgd = ok({"kind": "peptide_sequence", "sequence": "RGDfK"})
    assert rgd["formula"] == ok({"kind": "peptide_sequence", "sequence": "RGDFK"})["formula"]
    assert rgd["warnings_zh"]
    # Sec and Pyl: U as a one-letter code, pyrrolysine as Pyl only
    sec = ok({"kind": "peptide_sequence", "sequence": "GUG"})
    assert "Se" in Formula(sec["formula"])
    pyl = ok({"kind": "peptide_sequence", "sequence": "Gly-Pyl-Gly"})
    gg = Formula(ok({"kind": "peptide_sequence", "sequence": "GG"})["formula"])
    assert Formula(pyl["formula"]) - gg == Formula("C12H19N3O2")  # the pyrrolysine residue
    assert pyl["details"]["sequence"] == "GOG"
    # one three-letter word alone in one case stays one-letter, with a warning
    ala = ok({"kind": "peptide_sequence", "sequence": "ALA"})
    assert ala["details"]["sequence"] == "ALA" and ala["warnings_zh"]
    assert ok({"kind": "peptide_sequence", "sequence": "Ala"})["details"]["sequence"] == "A"
    # a one-letter tripeptide with end groups stays one-letter
    assert ok({"kind": "peptide_sequence", "sequence": "H-GGG-OH"})["details"]["sequence"] \
        == "GGG"


def test_peptide_ambiguous_notation_is_an_error():
    # codes the software lacks are named
    e = err({"kind": "peptide_sequence", "sequence": "Ac-Ser-Tyr-Ser-Nle-NH2"})
    assert "Nle" in e and "三字母代码" in e
    assert "Orn" in err({"kind": "peptide_sequence", "sequence": "HSerOrnGlyOH"})
    # one case, undashed, wholly readable as three-letter codes: no guess
    e = err({"kind": "peptide_sequence", "sequence": "ASPARGVAL"})
    assert "三字母代码" in e and "Asp-Arg-Val" in e
    assert "三字母代码" in err({"kind": "peptide_sequence", "sequence": "aspargval"})
    # mixed case that looks like a word, an undashed acetyl
    assert "大小写混用" in err({"kind": "peptide_sequence", "sequence": "pyroGlu-AA"})
    assert "Ac" in err({"kind": "peptide_sequence", "sequence": "AcDRVYIHPF"})
    # end groups typed without their dash: the O of OH is no residue
    e = err({"kind": "peptide_sequence", "sequence": "HDRVYIHPFOH"})
    assert "O" in e and "C 端" in e and "N 端" in e
    assert "C 端" in err({"kind": "peptide_sequence", "sequence": "DRVYIHPFNH2"})
    # dashed triplets that are no codes
    assert "分隔符" in err({"kind": "peptide_sequence", "sequence": "AAA-GGG"})
    # lower-case u is no selenocysteine; o is no pyrrolysine
    assert "大写 U" in err({"kind": "peptide_sequence", "sequence": "gug"})
    assert "Pyl" in err({"kind": "peptide_sequence", "sequence": "GOG"})


def test_peptide_matches_synthetic_peptide_formula():
    rng = random.Random(7)
    for _ in range(5):
        seq = "".join(rng.choice(sorted(AA_FORMULA)) for _ in range(rng.randint(3, 40)))
        for amide in (False, True):
            r = ok({"kind": "peptide_sequence", "sequence": seq,
                    "c_term": "amide" if amide else "OH"})
            assert Formula(r["formula"]) == peptide_formula(seq, amide=amide)


def test_peptide_termini_and_disulfides():
    acid = ok({"kind": "peptide_sequence", "sequence": "CAYCK"})
    amide = ok({"kind": "peptide_sequence", "sequence": "CAYCK", "c_term": "amide"})
    acetyl = ok({"kind": "peptide_sequence", "sequence": "CAYCK", "n_term": "acetyl"})
    ss = ok({"kind": "peptide_sequence", "sequence": "CAYCK", "disulfides": 1})
    assert amide["mono_mass"] - acid["mono_mass"] == pytest.approx(-0.98402, abs=1e-4)
    assert acetyl["mono_mass"] - acid["mono_mass"] == pytest.approx(42.01057, abs=1e-4)
    assert ss["mono_mass"] - acid["mono_mass"] == pytest.approx(-2.01565, abs=1e-4)
    noted = ok({"kind": "peptide_sequence", "sequence": "Ac-CAYCK-NH2"})
    assert noted["details"]["n_term"] == "acetyl" and noted["details"]["c_term"] == "amide"
    # the notation wins over the form's defaults
    noted2 = ok({"kind": "peptide_sequence", "sequence": "Ac-CAYCK-NH2", "n_term": "H",
                 "c_term": "OH"})
    assert noted2["formula"] == noted["formula"]
    comp = ok({"kind": "peptide_composition", "composition": {"C": 2, "A": 1, "Y": 1, "K": 1}})
    assert comp["formula"] == acid["formula"]
    comp3 = ok({"kind": "peptide_composition", "composition": {"Cys": 2, "ala": 1, "Y": 1,
                                                               "K": 1}})
    assert comp3["formula"] == acid["formula"]


def test_peptide_errors_in_chinese():
    assert "不允许的字母" in err({"kind": "peptide_sequence", "sequence": "PEPTIXDE"})
    assert "半胱氨酸" in err({"kind": "peptide_sequence", "sequence": "CAK", "disulfides": 1})
    assert "请输入多肽序列" in err({"kind": "peptide_sequence", "sequence": ""})
    assert "N 端" in err({"kind": "peptide_sequence", "sequence": "GG", "n_term": "formyl"})
    assert "不一致" in err({"kind": "peptide_sequence", "sequence": "H-GGG-OH",
                             "c_term": "amide"})
    assert "不允许的字母" in err({"kind": "peptide_composition", "composition": {"B": 2}})


# ----------------------------------------------------------------------------- other kinds
def test_formula_and_kind_errors_in_chinese():
    assert "首字母须大写" in err({"kind": "formula", "formula": "c6h12o6"})
    assert "未知的元素符号" in err({"kind": "formula", "formula": "C6Xx2"})
    # a real element the element table lacks is named as such, with the supported list
    e = err({"kind": "formula", "formula": "Cs"})
    assert "不含元素 Cs" in e and "支持的元素" in e and "'CS'" in e
    assert "不含元素 Ge" in err({"kind": "formula", "formula": "GeCl4"})
    e = err({"kind": "formula", "formula": {"Hg": 1, "Qq": 2}})
    assert "Hg" in e and "Qq" in e and "支持的元素" in e
    assert ok({"kind": "formula", "formula": "CS2"})["formula"] == "CS2"
    assert "请输入分子式" in err({"kind": "formula", "formula": ""})
    assert "括号" in err({"kind": "formula", "formula": "Ca(OH2"})
    assert "为负" in err({"kind": "formula", "formula": "C6H-2"})
    assert "类型" in err({"kind": "virus"})
    assert "类型" in err({})
    assert err("C6H12O6")  # not a mapping


def test_bad_numbers_never_raise():
    for bad in (float("nan"), float("inf"), -float("inf")):
        assert "有限" in err({"kind": "formula", "formula": "C6H12O6",
                              "extra_formula": {"N": bad}})
        assert "有限" in err({"kind": "formula", "formula": {"C": bad}})
    assert "整数" in err({"kind": "formula", "formula": {"C": True}})
    assert err({"kind": "peptide_composition", "composition": {"G": 10 ** 400}})
    assert err({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 10 ** 400})
    assert err({"kind": "oligo_composition", "composition": "A" + "9" * 5000})
    assert "数字过大" in err({"kind": "formula", "formula": "C" + "9" * 5000})
    assert "括号" in err({"kind": "formula", "formula": "(" * 3000 + "C" + ")" * 3000})
    rng = random.Random(11)
    alphabet = "ACGTUacgtu*-()+0123456789 HNOPSdD'"
    for _ in range(300):
        spec = {"kind": rng.choice(["formula", "oligo_sequence", "peptide_sequence",
                                    "oligo_composition", "peptide_composition", "mass"])}
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
        for key in ("formula", "sequence", "composition", "mass"):
            spec[key] = text
        spec["extra_formula"] = rng.choice([None, "H2O", {"N": float("nan")}, "-C9999999999"])
        r = compute(spec)
        json.dumps(r, allow_nan=False)
        assert r["ok"] or r["errors_zh"]


def test_size_limits_keep_compute_fast():
    cases = [
        ({"kind": "oligo_composition", "composition": {"A": 1_000_000}}, "组成过大"),
        ({"kind": "oligo_composition", "composition": {"A": 20_000_000}}, "过大"),
        ({"kind": "formula", "formula": "C100000000"}, "过大"),
        ({"kind": "formula", "formula": "C6H12O6", "extra_formula": {"N": 1e300}}, "过大"),
        ({"kind": "formula", "formula": "Fe178000"}, "同位素分布过宽"),
        ({"kind": "formula", "formula": "Pt51000"}, "同位素分布过宽"),
        ({"kind": "mass", "mass": 1e300, "mass_kind": "average"}, "过大"),
    ]
    for spec, word in cases:
        t0 = time.perf_counter()
        assert word in err(spec), spec
        assert time.perf_counter() - t0 < 1.0, spec
    # a 3 MDa nucleic acid is still computed, quickly
    t0 = time.perf_counter()
    r = ok({"kind": "oligo_composition", "composition": {"A": 2500, "C": 2500, "G": 2500,
                                                          "U": 2500}})
    assert r["mono_mass"] > 3e6 and time.perf_counter() - t0 < 2.0


def test_mass_kind():
    r = ok({"kind": "mass", "mass": 7012.3, "mass_kind": "average", "name": "主峰"})
    assert r["average_mass"] == 7012.3 and r["mono_mass"] is None and r["formula"] is None
    assert r["pattern"] == {"mass": [], "abundance": []} and r["related"] == []
    r = ok({"kind": "mass", "mass": "1045.5345", "mass_kind": "mono"})
    assert r["mono_mass"] == pytest.approx(1045.5345) and r["average_mass"] is None
    r = ok({"kind": "mass", "mass": 500})
    assert r["average_mass"] == 500 and r["warnings_zh"]
    assert "正数" in err({"kind": "mass", "mass": 0, "mass_kind": "mono"})
    assert "预期质量" in err({"kind": "mass", "mass_kind": "mono"})
    assert "mass_kind" in err({"kind": "mass", "mass": 10, "mass_kind": "median"})


def test_extra_formula():
    base = ok({"kind": "oligo_sequence", "sequence": "ACGT"})
    conj = ok({"kind": "oligo_sequence", "sequence": "ACGT", "extra_formula": "C2H4O-H2O"})
    assert Formula(conj["formula"]) - Formula(base["formula"]) == Formula("C2H2")
    assert "C2H2" in conj["details"]["extra_formula"]
    neg = ok({"kind": "formula", "formula": "C6H12O6", "extra_formula": "-H2O"})
    assert neg["formula"] == "C6H10O5"
    assert ok({"kind": "formula", "formula": "C6H12O6", "extra_formula": {"Na": 1, "H": -1}})[
        "formula"] == "C6H11NaO6"
    assert "附加组成" in err({"kind": "formula", "formula": "C6H12O6", "extra_formula": "q"})
    assert "为负" in err({"kind": "formula", "formula": "CH4", "extra_formula": "-O"})


# ----------------------------------------------------------------------------- related
def test_related_oligo():
    r = ok({"kind": "oligo_sequence", "sequence": "G*A*C*TT"})
    rel = {x["kind"]: x for x in r["related"]}
    assert set(rel) == {"ps_to_po_1", "ps_to_po_2", "n_minus_1_5p", "n_minus_1_3p",
                        "n_minus_1_5p_capped"}
    assert rel["ps_to_po_1"]["delta"] == pytest.approx(-S_FOR_O_MONO, abs=1e-4)
    assert rel["ps_to_po_2"]["delta"] == pytest.approx(-2 * S_FOR_O_MONO, abs=1e-4)
    assert rel["ps_to_po_1"]["delta_average"] == pytest.approx(-16.0654, abs=1e-3)
    # the 5' product lacks G and a PS linkage; the 3' product lacks T and a PO linkage
    assert rel["n_minus_1_5p"]["formula"] == ok({"kind": "oligo_sequence",
                                                  "sequence": "A*C*TT"})["formula"]
    assert rel["n_minus_1_3p"]["formula"] == ok({"kind": "oligo_sequence",
                                                  "sequence": "G*A*C*T"})["formula"]
    assert "dG" in rel["n_minus_1_5p"]["label_zh"] and "dT" in rel["n_minus_1_3p"]["label_zh"]
    for x in r["related"]:
        assert x["note_zh"] == "计算值，仅供比对"
        assert x["mono_mass"] == pytest.approx(r["mono_mass"] + x["delta"], abs=1e-6)
        assert CJK.search(x["label_zh"])
    # one PS linkage: one PS -> PO only; a composition: no n-1 (which residue is unknown)
    one = ok({"kind": "oligo_composition", "composition": {"A": 2, "C": 2}, "ps_count": 1})
    assert [x["kind"] for x in one["related"]] == ["ps_to_po_1"]
    # no PS: n-1 only
    po = ok({"kind": "oligo_sequence", "sequence": "ACGT"})
    assert [x["kind"] for x in po["related"]] == ["n_minus_1_5p", "n_minus_1_3p",
                                                  "n_minus_1_5p_capped"]
    # PS positions unknown (ps_count alone, partial): the n-1 products are left out
    part = ok({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 1})
    assert [x["kind"] for x in part["related"]] == ["ps_to_po_1"] and part["warnings_zh"]
    full = ok({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 3})
    n1_3p = next(x for x in full["related"] if x["kind"] == "n_minus_1_3p")
    assert n1_3p["formula"] == ok({"kind": "oligo_sequence", "sequence": "A*C*G"})["formula"]


def test_related_peptide_and_others():
    r = ok({"kind": "peptide_sequence", "sequence": "MKNQ"})
    rel = {x["kind"]: x for x in r["related"]}
    assert rel["oxidation"]["delta"] == pytest.approx(15.99491, abs=1e-4)
    assert rel["deamidation"]["delta"] == pytest.approx(0.98402, abs=1e-4)
    # no residue to modify, but a short peptide still carries the products of its synthesis
    kinds = [x["kind"] for x in ok({"kind": "peptide_sequence", "sequence": "GGG"})["related"]]
    assert "deletion_G" in kinds and "insertion_G" in kinds
    assert not [k for k in kinds if k.startswith(("oxidation", "deamidation"))]
    assert ok({"kind": "peptide_sequence", "sequence": "GQG"})["related"][0]["kind"] \
        == "deamidation"
    assert related(compute({"kind": "formula", "formula": "C6H12O6",
                            "transformations": "none"})) == []
    assert related({"ok": False}) == []


def test_related_oligo_capped_failure_sequence():
    rel = {x["kind"]: x for x in ok({"kind": "oligo_sequence", "sequence": "A*C*G*T"})["related"]}
    capped, n1 = rel["n_minus_1_5p_capped"], rel["n_minus_1_5p"]
    assert capped["delta"] - n1["delta"] == pytest.approx(42.0106, abs=1e-3)
    assert "乙酰封端" in capped["label_zh"]
    # an end group is added after the synthesis: an n-1 that keeps it was not capped
    with_p = ok({"kind": "oligo_sequence", "sequence": "A*C*G*T", "five_prime": "phosphate"})
    assert "n_minus_1_5p_capped" not in {x["kind"] for x in with_p["related"]}


def test_related_peptide_synthesis_impurities():
    r = ok({"kind": "peptide_sequence", "sequence": "CYIQNCPLG-NH2", "disulfides": 1})
    rel = {x["kind"]: x for x in r["related"]}
    # the protecting groups of the residues the peptide holds, and no others
    assert rel["protecting_trt"]["delta"] == pytest.approx(242.1096, abs=1e-3)
    assert rel["protecting_tbu"]["delta"] == pytest.approx(56.0626, abs=1e-3)
    assert rel["protecting_acm"]["delta"] == pytest.approx(71.0371, abs=1e-3)
    assert "protecting_pbf" not in rel  # no arginine, so no Pbf
    assert "protecting_mtt" not in rel  # an orthogonal group is not listed by default
    # a deletion names the positions the missing residue could sit at
    assert rel["deletion_G"]["delta"] == pytest.approx(-57.0215, abs=1e-3)
    assert "可能位置 9" in rel["deletion_G"]["label_zh"]
    assert rel["insertion_G"]["delta"] == pytest.approx(57.0215, abs=1e-3)
    # +0.984 Da twice over: the deamidation of Asn/Gln and the hydrolysis of the C-terminal amide
    assert "无法区分" in rel["deamidation"]["isobaric_zh"]
    assert "无法区分" in rel["side_amide_hydrolysis"]["isobaric_zh"]
    # Leu and Ile weigh the same
    assert "Ile" in rel["deletion_L"]["isobaric_zh"]
    # the disulfide keeps des-Cys out (the partner's thiol would be free), with a warning
    assert "deletion_C" not in rel and any("Cys" in w for w in r["warnings_zh"])
    assert rel["side_disulfide_reduced"]["delta"] == pytest.approx(2.0157, abs=1e-3)
    assert "truncation_n_1" not in rel  # the first residue is the cysteine
    assert rel["truncation_c_2"]["label_zh"].endswith("（Leu-Gly）")
    # a protein-sized target is not a solid-phase synthesis: only its degradation products
    big = ok({"kind": "peptide_sequence", "sequence": "G" * 120 + "M"})
    assert [x["kind"] for x in big["related"]] == ["oxidation"]


def test_peptide_synthesis_schemes():
    """Which protecting groups and scheme-specific side products a scheme lists."""
    seq = {"kind": "peptide_sequence", "sequence": "DRVYIHPFC"}
    # the default is Fmoc/tBu: its groups and its piperidine chemistry, and no Boc/Bzl group
    f = {x["kind"]: x for x in ok(seq)["related"]}
    assert f["protecting_tbu"]["scheme"] == "fmoc" and "protecting_bzl" not in f
    assert "side_piperidide" in f and "side_dbf_adduct" in f
    assert "〔" not in f["protecting_tbu"]["label_zh"]  # one scheme: no need to name it
    # Boc/Bzl lists its own groups; the piperidine products belong to the other scheme
    b = {x["kind"]: x for x in ok(dict(seq, synthesis="boc"))["related"]}
    assert b["protecting_bzl"]["delta"] == pytest.approx(90.0470, abs=1e-3)
    assert b["protecting_tos"]["scheme"] == "boc" and "protecting_tbu" not in b
    assert "protecting_cl_z" not in b  # no lysine, so no 2-Cl-Z
    assert "side_piperidide" not in b and "side_dbf_adduct" not in b
    assert b["protecting_boc"]["scheme"] == "any"  # the N-terminal Boc: either scheme
    assert "合成工艺 Boc/Bzl" in ok(dict(seq, synthesis="boc"))["description_zh"]
    # an unknown scheme lists both, each product saying which scheme it belongs to
    u = {x["kind"]: x for x in ok(dict(seq, synthesis="unknown"))["related"]}
    assert "protecting_tbu" in u and "protecting_bzl" in u and "side_piperidide" in u
    assert "〔Fmoc/tBu 工艺〕" in u["protecting_tbu"]["label_zh"]
    assert "〔Boc/Bzl 工艺〕" in u["protecting_bzl"]["label_zh"]
    assert "〔" not in u["protecting_acm"]["label_zh"]  # "any": it belongs to neither
    # a group asked for by id is listed beside the scheme's own, on the residues it protects
    e = {x["kind"]: x for x in ok(dict(seq, protecting_groups=["mtt", "hmb"]))["related"]}
    assert e["protecting_hmb"]["delta"] == pytest.approx(136.0524, abs=1e-3)
    assert "主链酰胺" in e["protecting_hmb"]["label_zh"]
    assert "protecting_mtt" not in e  # no lysine: the group has no site here
    k = {x["kind"]: x for x in ok({"kind": "peptide_composition", "composition": {"K": 2},
                                   "protecting_groups": ["mtt"]})["related"]}
    assert k["protecting_mtt"]["delta"] == pytest.approx(256.1252, abs=1e-3)
    assert "无法识别" in err(dict(seq, synthesis="fmoc/tbu"))
    assert "不在保护基表中" in err(dict(seq, protecting_groups=["mtt", "nope"]))


def test_match_guesses_the_synthesis_scheme():
    """A peptide of unknown origin: which scheme the matched impurities point to."""
    spec = {"kind": "peptide_sequence", "sequence": "DRVYIHPFC", "synthesis": "unknown"}
    r = ok(spec)
    m0 = r["mono_mass"]

    def guess(*deltas):
        species = [{"id": i + 1, "mass": m0 + d, "mass_type": "mono", "mass_mono": m0 + d,
                    "mass_average": None} for i, d in enumerate((0.0, *deltas))]
        out = match(r, species)
        g = out["scheme_guess"]
        assert g["note_zh"] in out["notes_zh"]
        return g

    # a tert-butyl and a Pbf left on: the Fmoc/tBu scheme
    g = guess(56.0626, 252.0820)
    assert g["scheme"] == "fmoc" and len(g["evidence"]["fmoc"]) == 2
    assert g["evidence"]["boc"] == [] and g["ambiguous"] == []
    assert "Fmoc/tBu" in g["note_zh"] and "二级质谱" in g["note_zh"]
    # a benzyl and a 2-Cl-Z: the Boc/Bzl scheme
    g = guess(90.0470, 167.9978)
    assert g["scheme"] == "boc" and g["scheme_zh"] == "Boc/Bzl"
    # one of each: no conclusion
    g = guess(56.0626, 90.0470)
    assert g["scheme"] is None and "无法判断" in g["note_zh"]
    # a residual Boc fits either scheme, and nothing else points to one
    g = guess(100.0524)
    assert g["scheme"] is None and "未命中" in g["note_zh"]
    # Mob (Cys, Fmoc) and Bom (His, Boc) weigh the same: evidence of neither
    both = ok(dict(spec, protecting_groups=["mob"]))
    m0 = both["mono_mass"]
    r = both
    g = guess(120.0575)
    assert g["scheme"] is None and len(g["ambiguous"]) == 1
    assert "同时符合两种工艺" in g["note_zh"]
    # a target whose scheme is known gets no guess at all
    known = ok({"kind": "peptide_sequence", "sequence": "DRVYIHPFC"})
    assert "scheme_guess" not in match(known, [{"id": 1, "mass": known["mono_mass"],
                                               "mass_type": "mono",
                                               "mass_mono": known["mono_mass"]}])


def test_related_peptide_truncations_and_composition():
    r = ok({"kind": "peptide_sequence", "sequence": "DRVYIHPF"})
    rel = {x["kind"]: x for x in r["related"]}
    assert rel["truncation_n_1"]["delta"] == pytest.approx(-115.0269, abs=1e-3)
    assert rel["truncation_n_ac_1"]["delta"] == pytest.approx(-115.0269 + 42.0106, abs=1e-3)
    assert "DKP" in rel["truncation_n_2"]["basis_zh"] or "二酮哌嗪" in rel["truncation_n_2"]["basis_zh"]
    assert rel["side_aspartimide"]["delta"] == pytest.approx(-18.0106, abs=1e-3)
    assert rel["side_piperidide"]["delta"] == pytest.approx(67.0786, abs=1e-3)
    assert rel["protecting_pbf"]["delta"] == pytest.approx(252.0820, abs=1e-3)
    # a composition target has no positions and no truncations, but the same chemistry
    c = ok({"kind": "peptide_composition", "composition": {"D": 1, "R": 1, "V": 1}})
    kinds = [x["kind"] for x in c["related"]]
    assert "side_aspartimide" in kinds and "deletion_D" in kinds
    assert not [k for k in kinds if k.startswith("truncation")]
    assert "（" not in dict((x["kind"], x) for x in c["related"])["deletion_D"]["label_zh"]


def test_conjugate_groups_on_a_peptide():
    """A fatty-acid side chain built from the library's groups, as semaglutide carries it."""
    seq = ("HAEGTFTSDVSSYLEGQAAKEFIAWLVRGRG")      # a GLP-1-like backbone (Aib written as Ala)
    plain = ok({"kind": "peptide_sequence", "sequence": seq})
    r = ok({"kind": "peptide_sequence", "sequence": seq,
            "conjugates": [{"id": "aeea", "count": 2}, "gamma_glu", "diacid_c18"]})
    # the groups are condensed onto the peptide: the net change is their formulas, added once each
    delta = sum(Formula(f).mono_mass * n for f, n in
                (("C6H11NO3", 2), ("C5H7NO3", 1), ("C18H32O3", 1)))
    assert r["mono_mass"] == pytest.approx(plain["mono_mass"] + delta, abs=1e-3)
    # the whole AEEA-AEEA-gamma-Glu-C18 side chain is one group as well, and weighs the same
    whole = ok({"kind": "peptide_sequence", "sequence": seq,
                "conjugates": ["aeea2_gglu_c18"]})
    assert whole["mono_mass"] == pytest.approx(r["mono_mass"], abs=1e-3)
    assert [c["id"] for c in whole["details"]["conjugates"]] == ["aeea2_gglu_c18"]
    assert "缀合" in r["description_zh"] and "AEEA" in r["description_zh"]
    rel = {x["kind"]: x for x in r["related"]}
    # not conjugated at all, and one spacer short of the two
    assert rel["conjugate_missing_aeea"]["delta"] == pytest.approx(-2 * Formula("C6H11NO3").mono_mass, abs=1e-3)
    assert rel["conjugate_short_aeea"]["delta"] == pytest.approx(-Formula("C6H11NO3").mono_mass, abs=1e-3)
    assert "偶联" in rel["conjugate_missing_diacid_c18"]["basis_zh"]
    assert "conjugate_short_gamma_glu" not in rel        # only one of it, so nothing to be short of
    # a group's own impurity: the maleimide ring hydrolyses
    mc = ok({"kind": "peptide_sequence", "sequence": "ACDE", "conjugates": ["mc"]})
    imp = {x["kind"]: x for x in mc["related"]}["conjugate_imp_mc_ring_opened"]
    assert imp["delta"] == pytest.approx(Formula("H2O").mono_mass, abs=1e-3)


def test_conjugate_groups_on_a_nucleic_acid_and_their_errors():
    r = ok({"kind": "oligo_sequence", "sequence": "A*C*G*T", "conjugates": [{"id": "galnac", "count": 3}]})
    plain = ok({"kind": "oligo_sequence", "sequence": "A*C*G*T"})
    assert r["mono_mass"] == pytest.approx(plain["mono_mass"] + 3 * Formula("C8H13NO5").mono_mass, abs=1e-3)
    rel = {x["kind"]: x for x in r["related"]}
    assert rel["conjugate_short_galnac"]["delta"] == pytest.approx(-Formula("C8H13NO5").mono_mass, abs=1e-3)
    assert rel["conjugate_imp_galnac_acetyl_on"]["delta"] == pytest.approx(Formula("C2H2O").mono_mass, abs=1e-3)
    # a group of the wrong compound class, an unknown one, a bad count and the wrong kind
    assert "不在库中" in err({"kind": "oligo_sequence", "sequence": "ACGT", "conjugates": ["dota"]})
    assert "galnac" in err({"kind": "oligo_sequence", "sequence": "ACGT", "conjugates": ["dota"]})
    assert "不在库中" in err({"kind": "peptide_sequence", "sequence": "ACDE", "conjugates": ["galnac"]})
    assert "个数" in err({"kind": "peptide_sequence", "sequence": "ACDE",
                         "conjugates": [{"id": "mc", "count": 0}]})
    assert "只有多肽和核酸" in err({"kind": "formula", "formula": "C6H12O6", "conjugates": ["mc"]})
    assert "列表" in err({"kind": "peptide_sequence", "sequence": "ACDE", "conjugates": 3})
    # one group may be named on its own, without a list
    assert ok({"kind": "peptide_sequence", "sequence": "ACDE", "conjugates": "mc"})["mono_mass"] \
        == pytest.approx(ok({"kind": "peptide_sequence", "sequence": "ACDE",
                             "conjugates": [{"id": "mc", "count": 1}]})["mono_mass"], abs=1e-6)


# ----------------------------------------------------------------------------- match
def _sp(i, mono=None, avg=None, mass_type="average", name=""):
    mass = mono if mass_type == "mono" else avg
    return {"id": i, "name": name, "mass": mass, "mass_type": mass_type, "mass_mono": mono,
            "mass_average": avg}


def test_match_mono_and_average():
    t = ok({"kind": "oligo_sequence", "sequence": "A*C*G*T*T*G*C*A*T*G"})
    mono, avg = t["mono_mass"], t["average_mass"]
    species = {
        "1": _sp(1, mono=mono * (1 + 10e-6), avg=avg + 0.3, mass_type="mono", name="main"),
        "2": _sp(2, avg=avg - 0.2),  # average only
        "3": _sp(3, avg=avg + 5.0),  # nothing
        "4": _sp(4, mono=mono + 1.00336, avg=avg + 0.1),  # mono read one isotope heavy
        "5": _sp(5, avg=t["related"][0]["average_mass"] + 0.1),  # PS -> PO
        # mono 5 Da off (no whole isotope step): ruled out, although the average is close
        "6": _sp(6, mono=mono + 5.0, avg=avg + 0.1),
        "7": _sp(7, mono=mono - 2 * ISOTOPE_STEP, avg=avg - 0.2),  # two isotopes light
    }
    m = match(t, species)
    own = {x["species_id"]: x for x in m["matches"] if x["related_index"] is None}
    assert set(own) == {1, 2, 4, 7}
    assert own[1]["basis"] == "mono" and own[1]["delta_ppm"] == pytest.approx(10.0, abs=1e-3)
    assert own[1]["isotope_offset"] is None
    assert own[2]["basis"] == "average" and own[2]["delta_da"] == pytest.approx(-0.2)
    assert own[2]["isotope_offset"] is None
    # the mono reading is a whole isotope step off: the average one holds
    assert own[4]["basis"] == "average" and own[4]["isotope_offset"] == 1
    assert own[7]["basis"] == "average" and own[7]["isotope_offset"] == -2
    assert 6 not in {x["species_id"] for x in m["matches"]}
    assert len(m["matches"]) == len({x["species_id"] for x in m["matches"]})  # once each
    assert m["best"] == 1
    rel = [x for x in m["matches"] if x["related_index"] is not None]
    assert [(x["species_id"], x["related_index"]) for x in rel] == [(5, 0)]
    assert rel[0]["label_en"] == "PS -> PO (desulfurization)"
    # the target's matches first
    assert m["matches"][0]["related_index"] is None
    json.dumps(m, allow_nan=False, ensure_ascii=False)


def test_match_direct_mono_beats_average_fallback():
    # 26 kDa: the average tolerance (~1.3 Da) spans the deamidation shift (+0.984 Da)
    t = ok({"kind": "peptide_composition",
            "composition": {"A": 120, "G": 60, "N": 30, "K": 40, "L": 50}})
    dea = next(x for x in t["related"] if x["kind"] == "deamidation")
    sp = [_sp(1, mono=dea["mono_mass"], avg=dea["average_mass"], mass_type="mono")]
    m = match(t, sp)
    assert len(m["matches"]) == 1
    hit = m["matches"][0]
    assert hit["label_zh"].startswith("脱酰胺") and hit["basis"] == "mono"
    assert hit["delta_da"] == pytest.approx(0.0, abs=1e-6)
    # the target is within the average tolerance: kept as an alternative, not the label
    assert [a["related_index"] for a in hit["alternatives"]] == [None]
    assert hit["alternatives"][0]["basis"] == "average"
    assert m["best"] is None and any("备选" in n for n in m["notes_zh"])
    # average masses only: the closer reference is the label
    avg_only = [_sp(2, avg=t["average_mass"] + 0.9)]
    hit = match(t, avg_only)["matches"][0]
    assert hit["label_zh"].startswith("脱酰胺") and hit["alternatives"][0]["label_zh"] == "目标分子"
    near = [_sp(3, avg=t["average_mass"] + 0.2)]
    m = match(t, near)
    assert m["best"] == 3 and m["matches"][0]["alternatives"][0]["label_zh"].startswith("脱酰胺")


def test_match_tolerances():
    t = ok({"kind": "formula", "formula": "C50H71N13O12"})
    mono = t["mono_mass"]
    sp = [_sp(7, mono=mono * (1 + 30e-6), avg=t["average_mass"] + 3.0, mass_type="mono")]
    assert match(t, sp)["best"] is None  # 30 ppm > 20 ppm, average 3 Da off
    assert match(t, sp, tol_ppm=40)["best"] == 7
    assert match(t, sp, tol_da=0.01)["best"] is None
    assert match(t, sp, tol_da=0.05)["best"] == 7
    # average: max(0.5 Da, 50 ppm)
    small = ok({"kind": "peptide_composition", "composition": {"A": 20, "G": 10, "K": 10}})
    a = small["average_mass"]
    assert a < 10000  # 50 ppm < 0.5 Da: the floor holds
    assert match(small, [_sp(1, avg=a + 0.45)])["best"] == 1
    assert match(small, [_sp(1, avg=a - 0.55)])["best"] is None
    big = ok({"kind": "peptide_composition", "composition": {"A": 300, "G": 200, "K": 100}})
    a = big["average_mass"]
    assert a > 20000  # 50 ppm of it is more than 1 Da
    assert match(big, [_sp(1, avg=a + a * 45e-6)])["best"] == 1
    assert match(big, [_sp(1, avg=a + a * 55e-6)])["best"] is None
    # a bad tolerance is noted and the defaults are used
    m = match(t, sp, tol_da="x")
    assert m["best"] is None and any("容差" in n for n in m["notes_zh"])
    assert match(t, sp, tol_ppm=float("nan"), tol_da=0.05)["best"] == 7


def test_match_mass_targets_and_spec_input():
    avg_t = ok({"kind": "mass", "mass": 6000.0, "mass_kind": "average"})
    m = match(avg_t, [_sp(1, mono=5996.2, avg=6000.3, mass_type="mono")])
    assert m["best"] == 1 and m["matches"][0]["basis"] == "average"
    mono_t = ok({"kind": "mass", "mass": 1045.5345, "mass_kind": "mono"})
    m = match(mono_t, [_sp(1, avg=1046.2), _sp(2, mono=1045.535, avg=1046.2,
                                                    mass_type="mono")])
    assert m["best"] == 2 and m["notes_zh"]  # species 1 has no monoisotopic mass
    # a spec is computed first; a bad spec gives no matches
    m = match({"kind": "peptide_sequence", "sequence": "DRVYIHPF"},
              [_sp(3, mono=1045.5349, avg=1046.2, mass_type="mono")])
    assert m["best"] == 3 and m["target"]["ok"]
    bad = match({"kind": "peptide_sequence", "sequence": "?"}, [_sp(3, avg=1.0)])
    assert bad["best"] is None and bad["matches"] == [] and not bad["target"]["ok"]
    assert match(ok({"kind": "formula", "formula": "CH4"}), None)["matches"] == []


def test_results_are_json():
    specs = [
        {"kind": "formula", "formula": "C6H12O6"},
        {"kind": "oligo_sequence", "sequence": "A*C*G*U", "five_prime": "phosphate"},
        {"kind": "oligo_composition", "composition": {"A": 4, "C": 5, "G": 6, "T": 5},
         "ps_count": 19},
        {"kind": "peptide_sequence", "sequence": "MNQCC", "disulfides": 1},
        {"kind": "mass", "mass": 1000, "mass_kind": "mono"},
        {"kind": "oligo_sequence", "sequence": "X"},
    ]
    for spec in specs:
        r = compute(spec)
        text = json.dumps(r, allow_nan=False, ensure_ascii=False)
        assert json.loads(text) == r
        for key in ("ok", "errors_zh", "formula", "mono_mass", "average_mass",
                    "most_abundant_mass", "pattern", "description_zh", "related"):
            assert key in r


# ------------------------------------------------- modified residues, end groups, conventions
# Table S1 of an IP-HILIC study of model PS oligonucleotides: name, sequence as printed (backbone
# PS; '*' before a residue marks a PO linkage), average mass, PS and PO linkages
TABLE_S1 = [
    ("FLP", "GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 6793.98, 15, 0),
    ("DA", "GalNAc dG dT dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 6794.96, 15, 0),
    ("PO", "GalNAc dG dMeC dA dT dT dMeC dT dA *dA dT dA dG dMeC dA dG dMeC", 6777.92, 14, 1),
    ("N+1", "GalNAc dG dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 7139.25, 16, 0),
    ("N-1", "GalNAc dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 6448.71, 14, 0),
    ("Switch (dT/dG)", "GalNAc dT dMeC dA dG dG dMeC dG dA dA dG dA dT dMeC dA dT dMeC", 6819.00,
     15, 0),
    ("NC", "dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 5162.25, 15, 0),
    ("DA-NC", "dG dT dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC", 5163.23, 15, 0),
    ("8-mer", "oC fA oA *oG *oU *fC *fG *dT", 2601.80, 2, 5),
]
TABLE = {name: (seq, mass, ps, po) for name, seq, mass, ps, po in TABLE_S1}
# the conjugate's structure is not given: its net change is FLP less NC (average masses)
GALNAC = {"GalNAc": {"mass": round(6793.98 - 5162.25, 2), "mass_kind": "average"}}


def _s1(name, **kw):
    seq = TABLE[name][0]
    spec = {"kind": "oligo_sequence", "name": name, "sequence": seq,
            "linkage_convention": "star_po", "reference_mass": TABLE[name][1]}
    if "GalNAc" in seq:
        spec["end_groups"] = GALNAC
    spec.update(kw)
    return ok(spec)


@pytest.mark.parametrize("name", list(TABLE))
def test_table_s1_rows(name):
    seq, mass, ps, po = TABLE[name]
    r = _s1(name)
    assert abs(r["average_mass"] - mass) < 0.06
    det = r["details"]
    assert det["ps_count"] == ps and det["linkages"].count("PO") == po
    assert det["notation"] == "tokens" and det["linkage_convention"] == "star_po"
    assert abs(det["reference"]["delta_da"]) < 0.06
    assert not any("文献质量" in w for w in r["warnings_zh"])
    if "GalNAc" in seq:  # a mass-only end group: average mass only, no formula or pattern
        assert r["formula"] is None and r["mono_mass"] is None and r["pattern"]["mass"] == []
        eg = det["end_groups"]["five_prime"]
        assert eg["source"] == "user" and eg["mass_only"] and eg["given_in"] == "sequence"
        assert any("只给出质量" in w for w in r["warnings_zh"])
        assert "GalNAc" in r["description_zh"]
    else:
        assert r["formula"] and len(r["pattern"]["mass"]) > 3


def test_table_s1_differences_to_flp():
    flp = _s1("FLP")["average_mass"]
    for name in ("DA", "PO", "N+1", "N-1", "Switch (dT/dG)"):
        d = _s1(name)["average_mass"] - flp
        assert abs(d - (TABLE[name][1] - TABLE["FLP"][1])) < 0.06, name
    nc = _s1("NC")
    assert nc["formula"] == "C160H205N60O78P15S15"
    assert _s1("8-mer")["formula"] == "C81H102F3N30O48P7S2"


def test_table_s1_related_products_and_matches():
    flp = _s1("FLP")
    rel = {x["kind"]: x for x in flp["related"]}
    assert set(rel) == {"ps_to_po_1", "ps_to_po_2", "n_minus_1_5p", "n_minus_1_3p",
                        "end_group_lost_5p", "end_impurity_5p_galnac_lost_1",
                        "end_impurity_5p_acetyl_on"}  # named GalNAc: one arm, so no "two lost"
    assert rel["end_impurity_5p_galnac_lost_1"]["delta_average"] == pytest.approx(
        -Formula("C8H13NO5").avg_mass, abs=1e-9)
    # the products keep the conjugate: average masses only, so average deltas only
    assert rel["ps_to_po_1"]["delta"] is None
    assert rel["ps_to_po_1"]["delta_average"] == pytest.approx(
        Formula("O").avg_mass - Formula("S").avg_mass, abs=1e-4)
    assert rel["ps_to_po_1"]["formula"] is None and rel["ps_to_po_1"]["mono_mass"] is None
    assert abs(rel["ps_to_po_1"]["average_mass"] - TABLE["PO"][1]) < 0.06  # the PO row
    assert abs(rel["n_minus_1_5p"]["average_mass"] - TABLE["N-1"][1]) < 0.06  # the N-1 row
    assert "dG" in rel["n_minus_1_5p"]["label_zh"] and "5-Me-dC" in rel["n_minus_1_3p"]["label_en"]
    lost = rel["end_group_lost_5p"]  # the conjugate lost: NC, with its full composition
    assert lost["formula"] == "C160H205N60O78P15S15" and abs(lost["average_mass"] - 5162.25) < 0.06
    assert lost["delta"] is None and lost["delta_average"] == pytest.approx(-1631.73)
    m = match(flp, [_sp(1, avg=6794.0), _sp(2, avg=5162.3), _sp(3, avg=6448.7)])
    labels = {h["species_id"]: h["label_en"] for h in m["matches"]}
    assert m["best"] == 1 and "lost" in labels[2] and labels[3].startswith("n-1")


def test_table_s1_without_its_convention_or_conjugate():
    nc = {"kind": "oligo_sequence", "sequence": TABLE["NC"][0], "reference_mass": 5162.25}
    r = ok(nc)  # '*' = PS (the default) reads no PS linkage: 15 x (S - O) less
    assert r["details"]["ps_count"] == 0
    assert any("15 个 PS↔PO" in w for w in r["warnings_zh"])
    # the paper's mass given as the wrong kind
    r = ok(dict(nc, linkage_convention="star_po", reference_mass=5158.58))
    assert any("单同位素" in w and "相符" in w for w in r["warnings_zh"])
    # GalNAc not defined: an error naming it, and the unknown token for the page
    r = compute({"kind": "oligo_sequence", "sequence": TABLE["FLP"][0],
                 "linkage_convention": "star_po"})
    assert not r["ok"] and "'GalNAc'" in r["errors_zh"][0] and "端基定义" in r["errors_zh"][0]
    unk = r["details"]["unknown_tokens"]
    assert unk[0]["text"] == "GalNAc" and unk[0]["where"] == "5'"
    # run together as in a PDF copy
    r = compute({"kind": "oligo_sequence", "sequence": "GalNAcdMeC dA"})
    assert not r["ok"] and r["details"]["unknown_tokens"][0]["text"] == "GalNAc"
    assert ok({"kind": "oligo_sequence", "sequence": "GalNAcdMeC dA", "end_groups": GALNAC})


def test_token_notation_equals_letters():
    acgt = ok({"kind": "oligo_sequence", "sequence": "ACGT"})["formula"]
    for text in ("dA dC dG dT", "dAdCdGdT", "5'-dA-dC-dG-dT-3'", "5′–dA–dC–dG–dT–3′",
                 "d(ACGT)", "dA C G dT", "[dA] dC dG dT"):
        assert ok({"kind": "oligo_sequence", "sequence": text})["formula"] == acgt, text
    ps = ok({"kind": "oligo_sequence", "sequence": "A*C*GT"})["formula"]
    for text in ("dA*dC*dG dT", "dA* dC *dG-dT", "dA * dC * dG dT"):
        assert ok({"kind": "oligo_sequence", "sequence": text})["formula"] == ps, text
    p5 = ok({"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": "phosphate"})
    for text in ("pACGT", "p dA dC dG dT", "/5Phos/dAdCdGdT", "5'-p-ACGT"):
        r = ok({"kind": "oligo_sequence", "sequence": text})
        assert r["formula"] == p5["formula"] and r["details"]["five_prime"] == "phosphate", text
    assert ok({"kind": "oligo_sequence", "sequence": "ACGTp"})["details"]["three_prime"] == \
        "phosphate"
    # a legacy spec keeps its legacy details (no token keys)
    assert "notation" not in ok({"kind": "oligo_sequence", "sequence": "A*CGT"})["details"]


def test_modified_residues():
    r = ok({"kind": "oligo_sequence", "sequence": "mA*mC*rG*+T*dA"})
    det = r["details"]
    assert [x["code"] for x in det["residues"]] == ["mA", "mC", "rG", "lT", "dA"]
    assert [x["label_en"] for x in det["residues"]][:2] == ["2'-OMe A", "2'-OMe C"]
    assert det["ps_count"] == 4 and det["sequence"] == "mA*mC*rG*lT*dA"
    assert r["description_zh"].startswith("修饰寡核苷酸")
    # the canonical text reads back to the same molecule
    assert ok({"kind": "oligo_sequence", "sequence": det["sequence"]})["formula"] == r["formula"]
    # the residue formulas are the library's: 2'-OMe A = rA + CH2
    rna = Formula(ok({"kind": "oligo_sequence", "sequence": "rA rA"})["formula"])
    ome = Formula(ok({"kind": "oligo_sequence", "sequence": "mA mA"})["formula"])
    assert ome - rna == Formula("C2H4")
    # names, vendor codes, spacers, base modifications
    same = [ok({"kind": "oligo_sequence", "sequence": t})["formula"]
            for t in ("dA dMeC dG", "dA d5mC dG", "dA /iMe-dC/ dG", "dA 5-Me-dC dG")]
    assert len(set(same)) == 1
    sp = ok({"kind": "oligo_sequence", "sequence": "dA SpC3 dC"})
    assert sp["details"]["n_spacers"] == 1 and "间隔臂" in sp["description_zh"]
    assert ok({"kind": "oligo_sequence", "sequence": "ΨΨU", "backbone": "rna"})["details"][
        "composition"] == {"rU": 1, "rPsi": 2}
    w = ok({"kind": "oligo_sequence", "sequence": "+A +C"})["warnings_zh"]
    assert any("+MeC" in x for x in w)


def test_both_linkage_conventions():
    ps = ok({"kind": "oligo_sequence", "sequence": "dA*dC dG"})["details"]
    po = ok({"kind": "oligo_sequence", "sequence": "dA*dC dG",
             "linkage_convention": "star_po"})["details"]
    assert ps["linkages"] == ["PS", "PO"] and po["linkages"] == ["PO", "PS"]
    assert ps["ps_count"] == po["ps_count"] == 1
    # under star_po the count comes from the sequence alone
    assert ok({"kind": "oligo_sequence", "sequence": "dA*dC dG", "ps_count": 1,
               "linkage_convention": "star_po"})
    assert "不能另填" in err({"kind": "oligo_sequence", "sequence": "dA*dC dG", "ps_count": 2,
                               "linkage_convention": "star_po"})
    # a plain letter text under star_po is read by the token reader: unmarked = PS
    r = ok({"kind": "oligo_sequence", "sequence": "ACGT", "linkage_convention": "star_po"})
    assert r["details"]["ps_count"] == 3
    assert "linkage_convention" in err({"kind": "oligo_sequence", "sequence": "ACGT",
                                        "linkage_convention": "ps"})
    # star_ps with a count and no stars: as for letters, the count is used as given
    r = ok({"kind": "oligo_sequence", "sequence": "dA dC dG", "ps_count": 2})
    assert r["details"]["ps_count"] == 2 and r["details"]["ps_positions_known"]
    assert r["formula"] == ok({"kind": "oligo_sequence", "sequence": "A*C*G"})["formula"]


def test_end_groups_by_library_smiles_and_formula():
    amino = ok({"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": "amino_c6"})
    defs = {"Amino6": {"smiles": "*P(=O)(O)OCCCCCCN"}, "AmR": {"r_formula": "C6H15NO3P"},
            "AmN": {"net_formula": "C6H14NO3P"}, "AmL": {"name": "Amino-C6"}}
    for name in defs:
        r = ok({"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": name,
                "end_groups": defs})
        assert r["formula"] == amino["formula"], name
        assert r["details"]["end_group_defs"][name]["used"]
        assert r["details"]["end_group_defs"][name]["net_formula"] == "C6H14NO3P"
    for text in ("Amino-C6 ACGT", "/5AmMC6/ACGT", "amino-c6 dA dC dG dT"):
        assert ok({"kind": "oligo_sequence", "sequence": text})["formula"] == amino["formula"]
    r = ok({"kind": "oligo_sequence", "sequence": "Amino6 dA dC dG dT", "end_groups": defs})
    assert r["formula"] == amino["formula"]
    assert r["details"]["end_groups"]["five_prime"]["given_in"] == "sequence"
    # both ends; 3' by a vendor code, by the field and by an R formula
    c3 = ok({"kind": "oligo_sequence", "sequence": "ACGT /3SpC3/", "five_prime": "Amino6",
             "end_groups": defs})
    assert c3["formula"] == ok({"kind": "oligo_sequence", "sequence": "ACGT",
                                "five_prime": "amino_c6", "three_prime": "spacer_c3"})["formula"]
    assert c3["formula"] == ok({"kind": "oligo_sequence", "sequence": "ACGT",
                                "five_prime": "amino_c6", "three_prime": "C3",
                                "end_groups": {"C3": {"r_formula": "C3H8O4P"}}})["formula"]
    kinds = [x["kind"] for x in c3["related"]]
    assert "end_group_lost_5p" in kinds and "end_group_lost_3p" in kinds
    # the builtin phosphate: no lost-group product (as before)
    p = ok({"kind": "oligo_sequence", "sequence": "pACGT"})
    assert not [x for x in p["related"] if x["kind"].startswith("end_group")]
    # a library group at the wrong end; a field and a token that disagree
    assert "只能用于 5' 端" in err({"kind": "oligo_sequence", "sequence": "ACGT",
                                    "three_prime": "ppp"})
    assert "只保留一处" in err({"kind": "oligo_sequence", "sequence": "pACGT",
                                 "five_prime": "amino_c6"})
    assert ok({"kind": "oligo_sequence", "sequence": "pACGT", "five_prime": "phosphate"})[
        "formula"] == p["formula"]
    assert "未在“端基定义”中定义" in err({"kind": "oligo_sequence", "sequence": "ACGT",
                                          "five_prime": "Chol"})


def test_end_group_smiles_checks():
    base = {"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": "Q"}
    r = ok(dict(base, end_groups={"Q": {"smiles": "*CCC[N+](C)(C)C.[Cl-]"}}))
    eg = r["details"]["end_groups"]["five_prime"]
    assert eg["charge"] == 1 and eg["net_formula"] == "C6H13N"
    assert any("+1 电荷" in w for w in r["warnings_zh"]) and any("反离子" in w
                                                                for w in r["warnings_zh"])
    r = ok(dict(base, end_groups={"Q": {"smiles": "*OP(=O)(O)O"}}))
    assert any("O–O" in w for w in r["warnings_zh"])
    assert "SMILES" in err(dict(base, end_groups={"Q": {"smiles": "*C(C"}}))
    assert "Hg" in err(dict(base, end_groups={"Q": {"smiles": "*[Hg]"}}))
    assert "只填一项" in err(dict(base, end_groups={"Q": {"smiles": "*C", "mass": 15}}))
    assert "无法读成数字" in err(dict(base, end_groups={"Q": {"mass": "x"}}))
    # a broken definition stops the calculation only where it is used
    r = ok({"kind": "oligo_sequence", "sequence": "ACGT", "end_groups": {"Q": {"smiles": "*C("}}})
    assert any("未使用" in w for w in r["warnings_zh"])
    assert not r["details"]["end_group_defs"]["Q"]["ok"]
    # names: invalid, read as a sequence, builtin
    for name in ("1abc", "ACG", "phos", "a b"):
        r = ok({"kind": "oligo_sequence", "sequence": "ACGT", "end_groups": {name: {"mass": 5}}})
        assert not r["details"]["end_group_defs"][name]["ok"], name
    assert "最多 20 条" in err({"kind": "oligo_sequence", "sequence": "ACGT",
                                "end_groups": {f"G{i}": {"mass": i} for i in range(21)}})


def test_token_errors_in_chinese():
    e = err({"kind": "oligo_sequence", "sequence": "dA dX dC"})
    assert "'dX'" in e
    assert "dMeC" in err({"kind": "oligo_sequence", "sequence": "dA dMEC"})  # case hint
    assert "两种可能" in err({"kind": "oligo_sequence", "sequence": "dA mC dG"})
    assert "多种读法" in err({"kind": "oligo_sequence", "sequence": "GalNAcdAdC",
                              "end_groups": {"GalNAc": {"mass": 1}, "GalNAcd": {"mass": 2}}})
    assert "两个 '*'" in err({"kind": "oligo_sequence", "sequence": "dA* *dC"})
    assert "第一个核苷酸前" in err({"kind": "oligo_sequence", "sequence": "* dA dC",
                                    "linkage_convention": "star_po"})
    assert "最后一个核苷酸后" in err({"kind": "oligo_sequence", "sequence": "dA dC *",
                                      "linkage_convention": "star_po"})
    assert "端基" in err({"kind": "oligo_sequence", "sequence": "p *dA dC"})
    assert "简并" in err({"kind": "oligo_sequence", "sequence": "dA N dC"})
    assert "3'→5'" in err({"kind": "oligo_sequence", "sequence": "3'-dA dC-5'"})
    assert "链中间" in err({"kind": "oligo_sequence", "sequence": "dA Q dC",
                            "end_groups": {"Q": {"mass": 1}}})
    r = compute({"kind": "oligo_sequence", "sequence": "dA dX dC"})
    assert r["details"]["tokens"] and r["details"]["normalized"] == "dA dX dC"
    # texts in the letter notation keep their messages
    assert "不允许的字母" in err({"kind": "oligo_sequence", "sequence": "ACGX"})
    assert "连续" in err({"kind": "oligo_sequence", "sequence": "AC**GT"})
    assert "notation_styles" in err({"kind": "oligo_sequence", "sequence": "ACGT",
                                     "notation_styles": ["ionis_suffix"]})


def test_related_of_modified_sequence():
    r = ok({"kind": "oligo_sequence", "sequence": "mA*fC*dG dT"})
    rel = {x["kind"]: x for x in r["related"]}
    n5, n3 = rel["n_minus_1_5p"], rel["n_minus_1_3p"]
    assert n5["label_en"] == "n-1 (2'-OMe A), 5' end" and "含一个 PS 连接" in n5["label_zh"]
    assert n5["formula"] == ok({"kind": "oligo_sequence", "sequence": "fC*dG dT"})["formula"]
    assert n3["formula"] == ok({"kind": "oligo_sequence", "sequence": "mA*fC*dG"})["formula"]
    assert rel["ps_to_po_2"]["delta"] == pytest.approx(-2 * S_FOR_O_MONO, abs=1e-4)
    sp = ok({"kind": "oligo_sequence", "sequence": "SpC3 dA dC"})["related"]
    assert "少一个单元" in sp[0]["label_zh"]


def test_composition_with_modified_residues():
    seq = ok({"kind": "oligo_sequence", "sequence": "dMeC dA dMeC dA dA dMeC", "ps_count": 5})
    for comp in ({"dMeC": 3, "dA": 3}, "dMeC 3, dA 3", "dMeC:3 dA×3", {"d5mC": 3, "A": 3}):
        r = ok({"kind": "oligo_composition", "composition": comp, "ps_count": 5})
        assert r["formula"] == seq["formula"], comp
        assert r["details"]["composition"] == {"dA": 3, "d5mC": 3}
        assert r["details"]["residues_table"]["d5mC"]["formula"]
    r = ok({"kind": "oligo_composition", "composition": {"mA": 2, "fU": 1, "Sp18": 1}})
    assert r["details"]["n_spacers"] == 1 and [x["kind"] for x in r["related"]] == []
    assert "不是库中的残基记号" in err({"kind": "oligo_composition",
                                        "composition": {"dMeC": 2, "Xyz": 1}})
    assert "以数字结尾" in err({"kind": "oligo_composition", "composition": "Sp182"})
    # the letter compositions are read as before
    assert ok({"kind": "oligo_composition", "composition": "A3C2"})["details"][
        "composition"] == {"A": 3, "C": 2}


def test_token_results_are_json_and_fast():
    specs = [_s1("FLP"), _s1("8-mer"),
             compute({"kind": "oligo_sequence", "sequence": "GalNAc dA"}),
             compute({"kind": "oligo_sequence", "sequence": "ACGT", "five_prime": "Q",
                      "end_groups": {"Q": {"smiles": "*CCN"}, "B": {"smiles": "*C("}}})]
    for r in specs:
        text = json.dumps(r, allow_nan=False, ensure_ascii=False)
        assert json.loads(text) == r
    t0 = time.perf_counter()
    long = " ".join(["mA", "*fC", "dG", "*dMeC"] * 2500)  # 10000 residues
    r = ok({"kind": "oligo_sequence", "sequence": long})
    assert r["details"]["n_residues"] == 10000
    bad = compute({"kind": "oligo_sequence", "sequence": "Q" * 100_000 + " dA"})
    assert not bad["ok"]
    assert time.perf_counter() - t0 < 20


def test_library_listing_matches_the_targets():
    from lcmsdeconv.chem.target import library

    lib = library()
    ids = [r["id"] for r in lib["residues"] + lib["spacers"]]
    assert len(ids) == len(set(ids)) == 45 and len(lib["end_groups"]) == 20
    by = {r["id"]: r for r in lib["residues"] + lib["spacers"]}
    assert by["d5mC"]["vendor_codes"] == ["iMe-dC"] and "dMeC" in by["d5mC"]["aliases"]
    assert "MeC" in by["d5mC"]["backbone_aliases"] and "MeC" not in by["d5mC"]["aliases"]
    assert by["eA"]["style_aliases"] == {"suffix_ionis": ["Ae"]}
    # a dimer's mass is the two residues' less HPO3 plus H2O, as the target computes it
    two = ok({"kind": "oligo_sequence", "sequence": "mA fC"})
    hpo3_h2o = Formula("H2O").mono_mass - Formula("HPO3").mono_mass
    assert two["mono_mass"] == pytest.approx(by["mA"]["mono"] + by["fC"]["mono"] + hpo3_h2o)
    amino = next(e for e in lib["end_groups"] if e["id"] == "amino_c6")
    assert amino["vendor_codes"] == ["5AmMC6"] and amino["ends"] == ["5'"]
    acgt = ok({"kind": "oligo_sequence", "sequence": "ACGT"})["mono_mass"]
    assert ok({"kind": "oligo_sequence", "sequence": "/5AmMC6/ACGT"})["mono_mass"] == \
        pytest.approx(acgt + amino["net_mono"])
    json.dumps(lib, allow_nan=False)


# ----------------------------------------------------------------------------- notation edge cases
def seq(text, **kw):
    return dict(kind="oligo_sequence", sequence=text, **kw)


def test_methylated_residues_follow_the_backbone():
    # m5C in a DNA chain is 5-methyl-dC, as 5mC and dMeC are; in an RNA chain it is 5-methyl-C
    dna = {ok(seq(t, backbone="dna"))["formula"] for t in ("A m5C G T", "A 5mC G T", "dA dMeC dG dT")}
    assert len(dna) == 1
    rna = Formula(ok(seq("rA m5C rG", backbone="rna"))["formula"])
    assert rna - Formula(ok(seq("rA rC rG"))["formula"]) == Formula("CH2")
    assert ok(seq("dA m5U dG", backbone="dna"))["formula"] == ok(seq("dA dT dG"))["formula"]
    assert ok(seq("A m6A G", backbone="rna"))["formula"] == ok(seq("rA rm6A rG"))["formula"]
    assert "rm6A" in err(seq("dA m6A dG", backbone="dna"))


def test_rna_only_units_and_the_backbone():
    assert "RNA 特有" in err(seq("G G A m1Ψ A G C", backbone="dna"))
    r = ok(seq("G G A m1Ψ A G C"))
    assert any("未指定骨架" in w and "按 RNA" in w for w in r["warnings_zh"])
    assert r["formula"] == ok(seq("G G A m1Ψ A G C", backbone="rna"))["formula"]


def test_rna_only_end_groups_in_the_fields_weigh_as_in_the_sequence():
    for five in ("cap0", "triphosphate"):
        in_field = ok(seq("A C G", five_prime=five))
        assert in_field["details"]["backbone"] == "rna", five
        assert any("未指定骨架" in w and "按 RNA" in w for w in in_field["warnings_zh"])
        assert in_field["formula"] == ok(seq("A C G", five_prime=five, backbone="rna"))["formula"]
        assert "RNA 特有" in err(seq("A C G", five_prime=five, backbone="dna"))
    assert ok(seq("ACG", five_prime="cap0"))["formula"] == ok(seq("cap0 A C G"))["formula"]
    assert ok(seq("dA dC", five_prime="triphosphate"))["details"]["backbone"] == "dna"
    comp = ok({"kind": "oligo_composition", "composition": {"A": 3, "C": 2}, "five_prime": "cap0"})
    assert comp["formula"] == ok({"kind": "oligo_composition", "composition": {"A": 3, "C": 2},
                                  "five_prime": "cap0", "backbone": "rna"})["formula"]
    assert "RNA 特有" in err({"kind": "oligo_composition", "composition": {"A": 3, "C": 2},
                              "five_prime": "cap0", "backbone": "dna"})


def test_mC_is_ambiguous_in_every_form():
    assert "两种可能" in err({"kind": "oligo_composition", "composition": {"mC": 2, "dA": 3}})
    assert "两种可能" in err(seq("dA [mC] dG", backbone="dna"))
    assert "两种可能" in err(seq("dA dC SpC3 mC", backbone="dna"))


def test_mixed_case_letters():
    # a text that read before reads the same; a failing one says how to write the modifications
    assert ok(seq("ACGtacgtacgtGCA"))["formula"] == ok(seq("ACGTACGTACGTGCA"))["formula"]
    e = err(seq("AUGGAAuACUCUUGGUUdTdT", backbone="rna"))
    assert "大小写混用" in e and "mU" in e and "dT" in e


def test_vendor_end_codes_and_free_termini():
    assert ok(seq("/52FU/*mA*fC*/32FG/"))["formula"] == ok(seq("fU*mA*fC*fG"))["formula"]
    assert ok(seq("/5SpC3/dA dC"))["formula"] == ok(seq("SpC3 dA dC"))["formula"]
    assert ok(seq("dA", five_prime="/5Phos/"))["formula"] == \
        ok(seq("dA", five_prime="phosphate"))["formula"]
    assert ok(seq("HO-dA-dC-OH"))["formula"] == ok(seq("dA dC"))["formula"]
    assert ok(seq("2'-O-Me-A"))["formula"] == ok(seq("mA"))["formula"]
    assert "写在序列末尾" in err(seq("dA dC 5'-p"))


def test_run_together_prefixes_are_reported():
    r = ok(seq("AmCmG", backbone="rna"))
    assert any("也可读作 Am Cm G" in w for w in r["warnings_zh"])


def test_star_po_reads_lowercase_letters():
    po = ok(seq("acgt", linkage_convention="star_po"))
    assert po["formula"] == ok(seq("ACGT", ps_count=3))["formula"]


def test_letter_typos_keep_the_letter_message():
    for text, letter, pos in (("TCANGTAT  T", "N", 4), ("ACGT AXGT", "X", 6),
                              ("ACG TTT GGN", "N", 9), ("T*\nTX", "X", 3)):
        e = err(seq(text))
        assert f"'{letter}'（第 {pos} 位）" in e and "端基" not in e, text


def test_token_messages_are_capped():
    r = compute(seq("/a/ " * 50))
    assert sum("/a/" in m for m in r["errors_zh"]) == 1
    r = compute(seq(" ".join(f"/x{i}/" for i in range(60))))
    assert len(r["errors_zh"]) == 21 and r["errors_zh"][-1] == "另有 1 条提示未列出。"
    for text in ("/a/" * 33333, "Amino-C6 " * 10000, "dA*" * 33333, "p " * 60):
        r = compute(seq(text))
        assert not r["ok"] and len(r["errors_zh"]) <= 21
        assert len(json.dumps(r["details"])) < 400_000
    d = compute(seq("dA*" * 33333))["details"]
    assert len(d["tokens"]) == 1000 and d["tokens_truncated"]


def test_independent_errors_are_listed_together():
    e = err(seq("I*C*TT*CTTCA*GII*GT*IIICGGCC*T*TCA", backbone="RNA", ps_count=-1))
    assert "ps_count" in e and "dT" in e
    e = err(seq("t*cc*ct", ps_count=1, three_prime="triphosphate"))
    assert "只能用于 5' 端" in e and "不一致" in e


def test_end_group_values_are_checked_by_type():
    r = ok(seq("dG dA", end_groups={"Chol": {"r_formula": float("inf")}}))
    assert any("须是文字" in w for w in r["warnings_zh"])
    json.dumps(r, allow_nan=False)
    r = compute(seq("GalNAc dG dA", end_groups={"GalNAc": {"smiles": float("nan")}}))
    assert not r["ok"] and "SMILES 须是文字" in r["errors_zh"][0]
    json.dumps(r, allow_nan=False)
    assert "无法读成数字" in err(seq("Q dA", end_groups={"Q": {"mass": "12 kDa"}}))
    assert "为空" in err(seq("Q dA", end_groups={"Q": {"smiles": " "}}))


def test_failure_details_for_the_preview():
    # a text the token reader read keeps its reading for the page; a letter text keeps {}
    d = compute(seq("dGdG*dA", backbone="xna"))["details"]
    assert d["notation"] == "tokens" and [t["text"] for t in d["tokens"]] == ["dG", "dG", "*", "dA"]
    assert compute(seq("ACGX"))["details"] == {}
    d = compute(seq("Mod dA dC", end_groups={"Mod": {"smiles": ""}}))["details"]
    assert d["bad_ends"] == ["five_prime"] and d["tokens"][0]["text"] == "Mod"


def test_related_of_a_mass_only_target_have_one_kind_of_delta():
    r = ok(seq("GalNAc dG*dA dC", end_groups={"GalNAc": {"mass": 1631.73}}))
    assert r["mono_mass"] is None and r["related"]
    for x in r["related"]:
        assert x["delta"] is None and x["delta_average"] is not None, x["kind"]
    ps = next(x for x in r["related"] if x["kind"].startswith("ps_to_po"))
    assert ps["delta_average"] == pytest.approx(-16.065, abs=1e-3)


# ------------------------------------------------------------- typical impurities of end groups
def _rel(r):
    return {x["kind"]: x for x in r["related"]}


def test_end_group_impurities_are_the_products_they_name():
    cap = ok(seq("m7Gppp rA rC rG rU"))
    rel = _rel(cap)
    # replaced by another library group: the very composition of that product
    assert rel["end_impurity_5p_uncapped_ppp"]["formula"] == ok(seq("ppp rA rC rG rU"))["formula"]
    assert rel["end_impurity_5p_uncapped_pp"]["formula"] == ok(seq("pp rA rC rG rU"))["formula"]
    assert rel["end_impurity_5p_cap_unmethylated"]["delta"] == pytest.approx(
        -Formula("CH2").mono_mass, abs=1e-9)
    assert rel["end_impurity_5p_uncapped_ppp"]["delta"] == pytest.approx(-279.0968, abs=1e-3)
    assert rel["end_impurity_5p_uncapped_ppp"]["basis_zh"]
    ppp = _rel(ok(seq("ppp rA rC rG rU")))
    assert ppp["end_impurity_5p_to_monophosphate"]["formula"] == ok(seq("p rA rC rG rU"))["formula"]
    amino = _rel(ok(seq("Amino-C6 dA dC dG dT")))
    assert amino["end_impurity_5p_mmt_on"]["delta"] == pytest.approx(272.1201, abs=1e-3)
    assert amino["end_impurity_5p_n_acetyl"]["delta"] == pytest.approx(42.0106, abs=1e-3)
    ss = ok(seq("dA dC dG dT", three_prime="thiol_c3_ss"))
    assert _rel(ss)["end_impurity_3p_reduced"]["formula"] == ok(
        seq("dA dC dG dT", three_prime="thiol_c3"))["formula"]
    bio = _rel(ok(seq("Biotin-C6 dA dC")))
    assert bio["end_impurity_5p_unconjugated"]["formula"] == ok(seq("Amino-C6 dA dC"))["formula"]
    # every impurity is listed after the products listed before (n-1, the lost group)
    kinds = [x["kind"] for x in cap["related"]]
    assert kinds[:3] == ["n_minus_1_5p", "n_minus_1_3p", "end_group_lost_5p"]


def test_thiol_dimer_holds_the_molecule_twice():
    r = ok(seq("Thiol-C6 dA dC dG dT"))
    dim = _rel(r)["end_impurity_5p_disulfide_dimer"]
    assert dim["mono_mass"] == pytest.approx(2 * r["mono_mass"] - Formula("H2").mono_mass, abs=1e-6)
    assert dim["formula"] == (Formula(r["formula"]) * 2 - Formula("H2")).hill()
    # the other end given by its mass alone: the dimer holds that mass twice too
    m = ok(seq("dA dC dG dT", five_prime="Thiol-C6", three_prime="L96",
               end_groups={"L96": {"mass": 1631.73, "mass_kind": "average"}}))
    dim = _rel(m)["end_impurity_5p_disulfide_dimer"]
    assert dim["formula"] is None and dim["delta"] is None
    assert dim["average_mass"] == pytest.approx(2 * m["average_mass"] - 2.01588, abs=2e-3)
    assert dim["delta_average"] == pytest.approx(dim["average_mass"] - m["average_mass"], abs=1e-6)


def test_cyclic_phosphate_only_on_an_rna_3_end():
    for spec in (seq("ACGU", backbone="rna", three_prime="phosphate"), seq("rA rC rG rU p"),
                 seq("mA mC rU", three_prime="phosphate")):
        cyc = _rel(ok(spec))["end_impurity_3p_cyclic_phosphate"]
        assert cyc["delta"] == pytest.approx(-Formula("H2O").mono_mass, abs=1e-9)
    for spec in (seq("ACGT", three_prime="phosphate"), seq("rA rC rG mU", three_prime="phosphate"),
                 seq("pACGU", backbone="rna"), seq("ACGU", backbone="rna")):
        assert not [k for k in _rel(ok(spec)) if k.startswith("end_impurity")], spec


def test_conjugates_known_by_name():
    one = _rel(ok(seq("dA dC dG dT", three_prime="GalNAc",
                      end_groups={"GalNAc": {"mass": 1631.73, "mass_kind": "average"}})))
    assert one["end_impurity_3p_galnac_lost_1"]["delta_average"] == pytest.approx(-203.19, abs=0.01)
    assert one["end_impurity_3p_acetyl_on"]["delta_average"] == pytest.approx(42.037, abs=0.001)
    assert "end_impurity_3p_galnac_lost_2" not in one
    assert one["end_impurity_3p_galnac_lost_1"]["label_zh"].startswith("3' 端 GalNAc：")
    for name in ("L96", "GalNAc3", "NAG37", "tri-GalNAc"):
        r = _rel(ok(seq("dA dC dG dT", three_prime=name, end_groups={name: {"mass": 1600.0}})))
        assert "end_impurity_3p_galnac_lost_2" in r, name
    mal = _rel(ok(seq("dA dC dG dT", five_prime="Mal-C6",
                      end_groups={"Mal-C6": {"smiles": "*P(=O)(O)OCCCCCCN1C(=O)C=CC1=O"}})))
    assert mal["end_impurity_5p_ring_opened"]["delta"] == pytest.approx(
        Formula("H2O").mono_mass, abs=1e-9)
    for name in ("Malonyl", "Chol", "NAcetyl"):
        r = _rel(ok(seq("dA dC dG dT", five_prime=name, end_groups={name: {"net_formula": "C2H2O"}})))
        assert not [k for k in r if k.startswith("end_impurity")], name
    # a user name for a library entry has that entry's impurities, under the user's name; a
    # structure of the user's own has none (the same formula is not the same reagent)
    am = _rel(ok(seq("dA dC dG dT", five_prime="NH2", end_groups={"NH2": {"name": "Amino-C6"}})))
    assert am["end_impurity_5p_mmt_on"]["label_zh"].startswith("5' 端 NH2：")
    own = _rel(ok(seq("dA dC dG dT", five_prime="NH2",
                      end_groups={"NH2": {"smiles": "*P(=O)(O)OCCCCCCN"}})))
    assert "end_group_lost_5p" in own and not [k for k in own if k.startswith("end_impurity")]


def test_new_library_end_groups():
    base = ok(seq("dA dC dG dT"))
    for text, net in (("DMT dA dC dG dT", "C21H18O2"), ("/5AmMC12/dAdCdGdT", "C12H26NO3P"),
                      ("5'-Hexynyl dA dC dG dT", "C6H9O3P"), ("/56-FAM/dAdCdGdT", "C27H24NO9P")):
        r = ok(seq(text))
        assert Formula(r["formula"]) - Formula(base["formula"]) == Formula(net), text
        assert "end_group_lost_5p" in _rel(r), text
    fam = ok(seq("6-FAM dA dC dG dT"))
    assert fam["average_mass"] - base["average_mass"] == pytest.approx(537.46, abs=0.01)


def test_library_lists_the_impurities():
    from lcmsdeconv.chem import oligo_library as L
    from lcmsdeconv.chem.target import library
    lib = library()
    json.dumps(lib)
    by_id = {e["id"]: e for e in L.END_GROUPS}
    for eid, items in L.END_GROUP_IMPURITIES.items():
        assert eid in by_id, eid
        assert len({i["id"] for i in items}) == len(items), eid
        for i in items:
            assert ("to" in i) != ("delta" in i), (eid, i["id"])
            assert i["label_zh"] and i["label_en"] and i["basis_zh"], (eid, i["id"])
            if "to" in i:  # the replacement fits the same ends
                assert set(by_id[eid]["ends"]) <= set(by_id[i["to"]]["ends"]), (eid, i["id"])
            else:
                parse_formula(i["delta"], allow_negative=True)
    for c in L.CONJUGATE_IMPURITIES:
        for i in c["items"]:
            assert "delta" in i and i["basis_zh"]
            parse_formula(i["delta"], allow_negative=True)
    ends = {e["id"]: e for e in lib["end_groups"]}
    cap = {i["id"]: i for i in ends["cap0"]["impurities"]}
    assert cap["uncapped_ppp"]["delta_formula"] == "-C11H13N5O4"
    assert ends["thiol_c6"]["impurities"][-1]["dimer"]
    assert [c["id"] for c in lib["conjugates"]] == ["galnac", "maleimide"]
    assert all(e["impurities"] == [] for e in lib["end_groups"] if e["id"] in ("dmt", "fam6"))
    # the conjugate and linker groups a target can name, by compound class
    groups = {g["id"]: g for g in lib["conjugate_groups"]}
    assert groups["aeea"]["classes"] == ["peptide"]
    assert groups["aeea"]["delta_formula"] == "C6H11NO3"
    assert groups["aeea"]["delta_mono"] == pytest.approx(145.0739, abs=1e-3)
    assert groups["galnac"]["classes"] == ["dna", "rna", "ps_dna", "ps_rna"]
    assert [i["id"] for i in groups["mc"]["impurities"]] == ["ring_opened"]
    assert groups["mc"]["impurities"][0]["delta_formula"] == "H2O"
    for g in lib["conjugate_groups"]:
        assert g["name_zh"] and g["name_en"] and g["classes"]
        assert g["delta_mono"] > 0 and g["delta_average"] > 0
    # the peptide synthesis schemes and the protecting groups a target can ask for by id
    schemes = {s["id"]: s for s in lib["synthesis_schemes"]}
    assert [s["id"] for s in lib["synthesis_schemes"]] == ["fmoc", "boc", "unknown"]
    assert schemes["fmoc"]["default"] and not schemes["boc"]["default"]
    assert all(s["name_zh"] and s["note_zh"] for s in lib["synthesis_schemes"])
    pgs = {g["id"]: g for g in lib["protecting_groups"]}
    assert pgs["pbf"]["scheme"] == "fmoc" and pgs["pbf"]["residues"] == "R"
    assert pgs["pbf"]["delta_formula"] == "C13H16O3S"
    assert pgs["pbf"]["delta_mono"] == pytest.approx(252.0820, abs=1e-3)
    assert pgs["fmoc"]["n_term"] and not pgs["fmoc"]["residues"]
    assert pgs["hmb"]["backbone"] and not pgs["hmb"]["default"]
    assert pgs["mob"]["delta_mono"] == pytest.approx(pgs["bom"]["delta_mono"], abs=1e-6)
    for g in lib["protecting_groups"]:
        assert g["name_zh"] and g["name_en"] and g["basis_zh"]
        assert g["scheme"] in ("fmoc", "boc", "any")
        assert g["residues"] or g["n_term"] or g["backbone"]
        assert g["delta_mono"] > 0 and g["delta_average"] > 0


def test_formula_transformations_and_groups():
    """A formula target lists its common transformation products and its groups' products."""
    r = ok({"kind": "formula", "formula": "C17H19ClN2S"})
    rel = {x["kind"]: x for x in r["related"]}
    assert rel["sm_oxidation"]["formula"] == "C17H19ClN2OS"
    assert rel["sm_oxidation"]["delta"] == pytest.approx(15.99491, abs=1e-4)
    assert rel["sm_dechlorination"]["formula"] == "C17H20N2S"
    assert "sm_debromination" not in rel and "sm_deboronation_boh2" not in rel
    assert rel["sm_oxidation"]["label_zh"].startswith("目标分子 +O")
    # a Bpin and TBS intermediate: the groups' products are listed only when named
    base = {"kind": "formula", "formula": "C18H31BO3Si"}
    assert not [x for x in ok(base)["related"] if x.get("group")]
    g = ok(dict(base, groups=["Bpin", "tbdms", "foo"]))
    grouped = [x for x in g["related"] if x.get("group")]
    assert {x["group"] for x in grouped} == {"Bpin", "TBS"}
    boh2 = next(x for x in grouped if "B(OH)2" in x["label_zh"])
    assert boh2["formula"] == "C12H21BO3Si"
    assert any("foo" in w for w in g["warnings_zh"])
    assert ok(dict(base, groups=["Bpin"], transformations="none"))["related"] == []


def test_formula_transformation_named_in_the_match():
    """A species at the target's +O mass is named as the target's oxidation product."""
    t = compute({"kind": "formula", "formula": "C17H19ClN2S"})
    ox = next(x for x in t["related"] if x["kind"] == "sm_oxidation")
    species = [{"id": 1, "mass": t["mono_mass"], "mass_type": "monoisotopic",
                "mass_mono": t["mono_mass"]},
               {"id": 2, "mass": ox["mono_mass"] + 1e-4, "mass_type": "monoisotopic",
                "mass_mono": ox["mono_mass"] + 1e-4}]
    m = match(t, species)
    labels = {x["species_id"]: x["label_zh"] for x in m["matches"]}
    assert labels[2].startswith("目标分子 +O")


# --------------------------------------------------------------------------------- proteins
HC = ("EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNS"
      "LRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSSASTKGPSVFPLAPSSKSTSGGTAALGCLVKDYFPEPVTVSWNSGALTSGV"
      "HTFPAVLQSSGLYSLSSVVTVPSSSLGTQTYICNVNHKPSNTKVDKKVEPKSCDKTHTCPPCPAPELLGGPSVFLFPPKPKDTLM"
      "ISRTPEVTCVVVDVSHEDPEVKFNWYVDGVEVHNAKTKPREEQYNSTYRVVSVLTVLHQDWLNGKEYKCKVSNKALPAPIEKTIS"
      "KAKGQPREPQVYTLPPSRDELTKNQVSLTCLVKGFYPSDIAVEWESNGQPENNYKTTPPVLDSDGSFFLYSKLTVDKSRWQQGNV"
      "FSCSVMHEALHNHYTQKSLSLSPGK")
LC = ("DIQMTQSPSSLSASVGDRVTITCRASQDVNTAVAWYQQKPGKAPKLLIYSASFLYSGVPSRFSGSRSGTDFTLTISSLQPEDFAT"
      "YYCQQHYTTPPTFGQGTKVEIKRTVAAPSVFIFPPSDEQLKSGTASVVCLLNNFYPREAKVQWKVDNALQSGNSQESVTEQDSKD"
      "STYSLSSTLTLSKADYEKHKVYACEVTHQGLSSPVTKSFNRGEC")
MAB = {"kind": "protein", "name": "单抗",
       "chains": [{"name": "重链", "sequence": HC, "copies": 2, "glycan_sites": 1},
                  {"name": "轻链", "sequence": LC, "copies": 2}],
       "disulfides": 16}


def test_protein_mass_is_the_chains_plus_the_glycans():
    """An IgG's mass: its four chains, less two H per disulfide, plus one glycan per site."""
    r = ok(MAB)
    chains = Formula(peptide_formula(HC)) * 2 + Formula(peptide_formula(LC)) * 2
    glycans = Formula(glycan_library.formula("G0F")) * 2
    want = chains - Formula("H2") * 16 + glycans
    assert r["average_mass"] == pytest.approx(float(want.avg_mass), abs=1e-6)
    assert r["mono_mass"] == pytest.approx(float(want.mono_mass), abs=1e-6)
    assert r["details"]["n_chains"] == 4 and r["details"]["glycan_sites"] == 2
    assert r["details"]["glycan"] == "G0F"
    assert "2 个糖基化位点" in r["description_zh"]
    # a reduced, deglycosylated light chain: no glycan, no disulfide
    one = ok({"kind": "protein", "chains": [{"name": "轻链", "sequence": LC}]})
    assert one["average_mass"] == pytest.approx(float(Formula(peptide_formula(LC)).avg_mass),
                                                abs=1e-6)


def test_protein_glycoforms_are_the_combinations_of_its_sites():
    """Two sites give the pairs of glycoforms, and the pairs of equal mass are noted."""
    r = ok(MAB)
    glyco = {x["label_zh"]: x for x in r["related"] if x["kind"] == "glycoform"}
    assert "糖型 G0F/G1F" in glyco and "糖型 G1F/G1F" in glyco
    assert "糖型 G0F/G0F" not in glyco  # that is the target itself
    g1 = glyco["糖型 G0F/G1F"]
    assert g1["delta_average"] == pytest.approx(
        float((glycan_library.formula("G1F") - glycan_library.formula("G0F")).avg_mass), abs=1e-6)
    assert g1["glycoform"] == "G0F/G1F"
    # G0F/G2F and G1F/G1F hold the same sugars: MS1 cannot tell them apart
    assert "G1F/G1F" in glyco["糖型 G0F/G2F"]["isobaric_zh"]
    # one site: the plain glycoforms, no pairs
    one = ok(dict(MAB, chains=[{"name": "重链", "sequence": HC, "glycan_sites": 1}],
                  disulfides=0))
    labels = {x["label_zh"] for x in one["related"] if x["kind"] == "glycoform"}
    assert "糖型 G1F" in labels and "糖型 —" in labels


def test_protein_terminal_variants_and_modifications():
    """The C-terminal Lys and N-terminal pyroGlu variants of the chains, glycation and more."""
    rel = {x["kind"]: x for x in ok(MAB)["related"]}
    assert rel["c_term_lys_1"]["delta_average"] == pytest.approx(-128.17, abs=0.02)
    assert "c_term_lys_2" in rel and "c_term_lys_3" not in rel   # two heavy chains
    assert rel["pyroglu_E_1"]["delta_average"] == pytest.approx(-18.015, abs=0.01)
    assert "pyroglu_E_2" in rel and "pyroglu_Q_1" not in rel     # only the heavy chain starts E
    assert rel["glycation_1"]["delta_average"] == pytest.approx(162.14, abs=0.02)
    assert rel["deamidation_1"]["delta_average"] == pytest.approx(0.985, abs=0.01)
    assert rel["oxidation_1"]["delta_average"] == pytest.approx(16.0, abs=0.01)
    # a chain that does not end in K and does not start with Q/E has neither variant
    plain = ok({"kind": "protein", "chains": [{"sequence": "ASTKGPSVFPLAP"}]})
    kinds = {x["kind"] for x in plain["related"]}
    assert not [k for k in kinds if k.startswith(("c_term_lys", "pyroglu"))]


def test_protein_deglycosylation_and_aglycosylation():
    """PNGase F leaves Asp at every site (+0.98 Da); "none" leaves the sites bare."""
    bare = ok(dict(MAB, glycan_state="none"))
    png = ok(dict(MAB, glycan_state="pngase"))
    assert png["average_mass"] - bare["average_mass"] == pytest.approx(2 * 0.984, abs=0.01)
    assert not [x for x in png["related"] if x["kind"] == "glycoform"]
    assert "PNGase" in png["description_zh"]
    # a site-less target says so and computes without glycans
    none = compute({"kind": "protein", "chains": [{"sequence": LC}], "glycan_state": "glycosylated"})
    assert none["ok"] and any("没有给出糖基化位点数" in w for w in none["warnings_zh"])


def test_adc_payload_series_and_average_dar():
    """An ADC lists its payload series, and the matched species give the average DAR."""
    payload = {"formula": "C47H62N4O13S", "attach": "cys", "max_dar": 8}
    t = compute(dict(MAB, name="ADC", disulfides=12, payload=payload))
    assert t["ok"], t["errors_zh"]
    dar = [x for x in t["related"] if x["kind"] == "dar_2"]
    assert len(dar) == 1
    step = float((Formula("C47H62N4O13S") + Formula("H")).avg_mass)
    assert dar[0]["delta_average"] == pytest.approx(2 * step, abs=1e-6)
    assert dar[0]["payload_count"] == 2 and dar[0]["glycoform"] == "G0F/G0F"
    assert any(x["kind"] == "dar_2_glycoform" and x["glycoform"] == "G0F/G1F"
               for x in t["related"])
    assert "dar_9" not in {x["kind"] for x in t["related"]}
    # species at DAR 0, 2, 4, 6, 8 with areas: the weighted average DAR
    areas = {0: 5.0, 2: 30.0, 4: 40.0, 6: 20.0, 8: 5.0}
    species = [{"id": i, "name": f"D{n}", "mass": t["average_mass"] + n * step,
                "mass_type": "average", "mass_average": t["average_mass"] + n * step, "area": a}
               for i, (n, a) in enumerate(areas.items())]
    m = match(t, species)
    assert m["dar"]["average"] == pytest.approx(3.8, abs=1e-6)
    assert [d["n"] for d in m["dar"]["distribution"]] == [0, 2, 4, 6, 8]
    assert m["dar"]["distribution"][2]["percent"] == pytest.approx(40.0, abs=1e-6)
    assert m["dar"]["basis"] == "area"
    assert any("平均 3.80" in n for n in m["notes_zh"])
    # the glycoform distribution counts the target itself as the main glycoform
    assert m["glycoforms"]["distribution"][0]["label"] == "G0F/G0F"
    assert m["glycoforms"]["distribution"][0]["percent"] == pytest.approx(100.0, abs=1e-6)


def test_adc_payload_given_by_its_own_spec_or_mass():
    """A payload may be a peptide, an oligonucleotide or a mass; a mass gives one mass kind."""
    base = dict(MAB, disulfides=12)
    pep = compute(dict(base, payload={"spec": {"kind": "peptide_sequence", "sequence": "GFLG"},
                                      "attach": "lys", "max_dar": 2}))
    assert pep["ok"], pep["errors_zh"]
    one = next(x for x in pep["related"] if x["kind"] == "dar_1")
    want = float((Formula(peptide_formula("GFLG")) - Formula("H2O")).avg_mass)
    assert one["delta_average"] == pytest.approx(want, abs=1e-6)
    by_mass = compute(dict(base, payload={"mass": 1000.0, "mass_kind": "average", "max_dar": 2}))
    assert by_mass["ok"], by_mass["errors_zh"]
    m1 = next(x for x in by_mass["related"] if x["kind"] == "dar_1")
    assert m1["delta_average"] == pytest.approx(1000.0 + 1.008, abs=0.01)
    assert m1["delta"] is None and m1["mono_mass"] is None and m1["formula"] is None
    assert any("只给了平均质量" in w for w in by_mass["warnings_zh"])
    # a payload without any composition, and two ways at once, are errors
    assert not compute(dict(base, payload={"attach": "cys"}))["ok"]
    two = compute(dict(base, payload={"formula": "CH4", "mass": 16.0}))
    assert not two["ok"] and any("只能用一种方式" in e for e in two["errors_zh"])


def test_protein_input_errors():
    """A protein target says what is wrong: no chains, a bad letter, too many disulfides."""
    assert any("请输入蛋白的链" in e for e in compute({"kind": "protein"})["errors_zh"])
    bad = compute({"kind": "protein", "chains": [{"name": "甲链", "sequence": "ACDXGK"}]})
    assert not bad["ok"] and any(e.startswith("甲链：") for e in bad["errors_zh"])
    ss = compute({"kind": "protein", "chains": [{"sequence": "ACDGK"}], "disulfides": 2})
    assert not ss["ok"] and any("半胱氨酸" in e for e in ss["errors_zh"])
    unknown = compute(dict(MAB, glycan="G7F"))
    assert not unknown["ok"] and any("未知的糖型" in e for e in unknown["errors_zh"])
    listed = compute(dict(MAB, glycans=["G0F", "Man5", "nope"]))
    assert listed["ok"] and any("nope" in w for w in listed["warnings_zh"])
    assert {x["glycoform"] for x in listed["related"] if x["kind"] == "glycoform"} == {
        "G0F/Man5", "Man5/Man5"}


def test_glycan_library_masses():
    """The glycans' masses are the sums of their monosaccharide residues."""
    assert glycan_library.masses("G0F")[0] == pytest.approx(1444.5339, abs=1e-3)
    assert glycan_library.masses("G1F")[0] == pytest.approx(1606.5867, abs=1e-3)
    assert glycan_library.masses("G2F")[0] == pytest.approx(1768.6395, abs=1e-3)
    assert glycan_library.masses("Man5")[0] == pytest.approx(1216.4229, abs=1e-3)
    assert glycan_library.masses("G0F-GlcNAc")[0] == pytest.approx(1241.4545, abs=1e-3)
    assert glycan_library.masses("none") == (0.0, 0.0)
    assert glycan_library.combination_label(("G0F", "none")) == "G0F/—"
    lib = library()
    ids = [g["id"] for g in lib["glycans"]]
    assert ids[0] == "G0F" and "Man9" in ids
    assert [a["id"] for a in lib["payload_attachments"]] == ["cys", "lys", "none"]

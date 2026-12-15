"""Sample information: theoretical values of a target molecule and its match to species."""

import json
import random
import re
import time

import pytest

from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.modifications import MODIFICATIONS
from lcmsdeconv.chem.target import (
    DNA_RESIDUES,
    ISOTOPE_STEP,
    RNA_RESIDUES,
    compute,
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
    assert r["related"] == []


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
    assert "无法识别" in err({"kind": "oligo_sequence", "sequence": "AC+GT"})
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
    assert "不含元素 Sn" in err({"kind": "formula", "formula": "SnCl4"})
    e = err({"kind": "formula", "formula": {"Hg": 1, "Qq": 2}})
    assert "Hg" in e and "Qq" in e and "支持的元素" in e
    assert ok({"kind": "formula", "formula": "CS2"})["formula"] == "CS2"
    assert "请输入分子式" in err({"kind": "formula", "formula": ""})
    assert "括号" in err({"kind": "formula", "formula": "Ca(OH2"})
    assert "为负" in err({"kind": "formula", "formula": "C6H-2"})
    assert "类型" in err({"kind": "protein"})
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
    assert set(rel) == {"ps_to_po_1", "ps_to_po_2", "n_minus_1_5p", "n_minus_1_3p"}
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
    assert [x["kind"] for x in po["related"]] == ["n_minus_1_5p", "n_minus_1_3p"]
    # PS positions unknown (ps_count alone, partial): the n-1 products are left out
    part = ok({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 1})
    assert [x["kind"] for x in part["related"]] == ["ps_to_po_1"] and part["warnings_zh"]
    full = ok({"kind": "oligo_sequence", "sequence": "ACGT", "ps_count": 3})
    assert full["related"][-1]["formula"] == ok({"kind": "oligo_sequence",
                                                 "sequence": "A*C*G"})["formula"]


def test_related_peptide_and_others():
    r = ok({"kind": "peptide_sequence", "sequence": "MKNQ"})
    rel = {x["kind"]: x for x in r["related"]}
    assert rel["oxidation"]["delta"] == pytest.approx(15.99491, abs=1e-4)
    assert rel["deamidation"]["delta"] == pytest.approx(0.98402, abs=1e-4)
    assert ok({"kind": "peptide_sequence", "sequence": "GGG"})["related"] == []
    assert [x["kind"] for x in ok({"kind": "peptide_sequence", "sequence": "GQG"})[
        "related"]] == ["deamidation"]
    assert related(compute({"kind": "formula", "formula": "C6H12O6"})) == []
    assert related({"ok": False}) == []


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

"""The SMILES subset for oligonucleotide end groups (lcmsdeconv.chem.smiles) and the residue
and end-group library it checks (lcmsdeconv.chem.oligo_library)."""

import json
import re
import time
from pathlib import Path

import pytest

from lcmsdeconv.chem import smiles as S
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.oligo_library import END_GROUPS, RESIDUES, SPACERS

DATA = json.loads((Path(__file__).parent / "data" / "smiles_vectors.json").read_text("utf-8"))
CJK = re.compile(r"[一-鿿]")


def _hill(counts: dict) -> str:
    keys = sorted(counts)
    order = (["C"] + (["H"] if "H" in counts else []) + [k for k in keys if k not in ("C", "H")]
             if "C" in counts else keys)
    return "".join(k if counts[k] == 1 else f"{k}{counts[k]}" for k in order if counts[k])


def _outcome(text: str) -> dict:
    try:
        r = S.parse(text)
    except S.SmilesError as e:
        return {"valid": False, "error": e.code, "pos": e.pos}
    return {"valid": True, "formula": _hill(r["counts"]), "charge": r["charge"],
            "attachments": r["attachments"], "parts": r["parts"],
            "elements_supported": not r["unsupported"]}


@pytest.mark.parametrize("vec", DATA["vectors"], ids=lambda v: str(v["id"]))
def test_vectors(vec):
    got = _outcome(vec["smiles"])
    exp = {k: vec.get(k) for k in got}
    assert got == exp


def test_vector_counts():
    vecs = DATA["vectors"]
    assert len(vecs) == 709
    assert sum(v["valid"] for v in vecs) == 654
    assert len(DATA["end_groups"]) == 33 and len(DATA["end_groups_invalid"]) == 8


@pytest.mark.parametrize("eg", DATA["end_groups"], ids=lambda e: e["name"])
def test_end_groups(eg):
    r = S.end_group(eg["smiles"])
    for k in ("r_formula", "charge", "net_formula", "attach_atom", "dropped_parts"):
        assert r[k] == eg[k], k
    assert sorted(r["warnings"]) == sorted(eg["warnings"])
    if r["net"] is not None:  # net = R - H - charge x H
        assert r["net"] == r["r"] - Formula({"H": 1.0 + r["charge"]})


@pytest.mark.parametrize("eg", DATA["end_groups_invalid"], ids=lambda e: e["name"])
def test_end_groups_invalid(eg):
    with pytest.raises(S.SmilesError) as ei:
        S.end_group(eg["smiles"])
    assert ei.value.code == eg["error"]
    assert CJK.search(ei.value.msg_zh)


@pytest.mark.parametrize("d", DATA["differences"], ids=lambda d: d["smiles"])
def test_documented_differences(d):
    got = _outcome(d["smiles"])
    pk = d["package"]
    if pk["valid"]:
        assert got["valid"] and got["formula"] == pk["formula"]
    else:
        assert got == {"valid": False, "error": pk["error"], "pos": pk.get("pos")}


def test_errors_are_chinese_with_positions():
    for text, code, pos in [("C(C", "branch_unclosed", None), ("CC)", "branch_unbalanced", 3),
                            ("C==C", "bond_position", 3), ("C1CC", "ring_unclosed", None),
                            ("[Xx]", "unknown_element", None), ("C C", "space", 2),
                            ("Zn", "bracket_needed", 1), ("c1cccc1", "kekulize", None)]:
        with pytest.raises(S.SmilesError) as ei:
            S.parse(text)
        e = ei.value
        assert e.code == code, text
        if pos is not None:
            assert e.pos == pos and f"第 {pos} 个字符" in e.msg_zh
        assert e.msg_zh.startswith("SMILES") and CJK.search(e.msg_zh)


def test_never_raises_anything_else():
    """Every malformed string gives a SmilesError, never another exception."""
    pieces = ["C", "c", "N", "n", "O", "(", ")", "[", "]", "=", "#", "1", "2", "%", "%1", "*",
              ".", "+", "-", "@", "H", "/", "\\", ":", "Cl", "[nH]", "[O-]", "[N+]", "Br", " "]
    import random
    rng = random.Random(7)
    for _ in range(3000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 12)))
        try:
            S.parse(text)
        except S.SmilesError as e:
            assert CJK.search(e.msg_zh)


def test_limits_are_fast():
    t0 = time.perf_counter()
    for text, code in [("C" * 100_000, "too_long"), ("C" * 4000, "too_many_atoms"),
                       ("C(" * 101 + "C" + ")" * 101, "too_deep")]:
        with pytest.raises(S.SmilesError) as ei:
            S.parse(text)
        assert ei.value.code == code
    assert S.parse("C(" * 100 + "C" + ")" * 100)["counts"]["C"] == 101
    assert S.parse("C" * 1000)["counts"]["C"] == 1000
    # many aromatic atoms that need a double bond: refused beyond MAX_PI, quickly
    with pytest.raises(S.SmilesError) as ei:
        S.parse("c1ccccc1" * 120)
    assert ei.value.code == "too_many_aromatic"
    ring = "c1" + "c" * 398 + "c1"  # 400 aromatic atoms in one even ring
    assert S.parse(ring)["counts"] == {"C": 400, "H": 400}
    assert time.perf_counter() - t0 < 2.0


def test_end_group_rules():
    r = S.end_group("*P(=O)(O)O")  # 5'-phosphate: R = H2O3P, net HO3P (the builtin)
    assert r["r_formula"] == "H2O3P" and r["net_formula"] == "HO3P" and r["warnings"] == []
    r = S.end_group("*OP(=O)(O)O")  # the oligo's own O written again
    assert "attach_oxygen" in r["warnings"]
    r = S.end_group("*CCC[N+](C)(C)C.[Cl-]")  # charged: proton-neutral form, counter-ion dropped
    assert r["charge"] == 1 and r["net_formula"] == "C6H13N" and r["dropped_parts"] == 1
    assert sorted(r["warnings"]) == ["charged", "dropped_parts"]
    assert S.end_group("*C([2H])([2H])[2H]")["net_formula"] == "CD3-H"
    assert S.end_group("*[Hg]")["unsupported"] == ["Hg"]
    for text, code in [("CCO", "attachments"), ("*CC*", "attachments"), ("*=C", "attach_bond"),
                       ("*", "dummy_bonds")]:
        with pytest.raises(S.SmilesError) as ei:
            S.end_group(text)
        assert ei.value.code == code, text


# ----------------------------------------------------------------------------- the library
@pytest.mark.parametrize("res", RESIDUES + SPACERS, ids=lambda r: r["id"])
def test_library_residue_formula_from_smiles(res):
    """Each residue (or spacer unit) is its 5'-monophosphate less water."""
    nmp = S.parse(res["smiles"])["formula"]
    assert nmp - Formula("H2O") == Formula(res["formula"])


@pytest.mark.parametrize("eg", END_GROUPS, ids=lambda e: e["id"])
def test_library_end_group_from_smiles(eg):
    if not eg.get("smiles"):  # given by formula only: both formulas and a note saying why
        assert Formula(eg["r_formula"]) - Formula("H") == Formula(eg["net_formula"])
        assert eg.get("note_zh")
        return
    r = S.end_group(eg["smiles"])
    assert r["r_formula"] == eg["r_formula"]
    assert r["net_formula"] == eg["net_formula"]
    assert r["charge"] == 0 and not r["warnings"]


def test_library_ids_unique():
    ids = [r["id"] for r in RESIDUES + SPACERS] + [e["id"] for e in END_GROUPS]
    assert len(ids) == len(set(ids))
    assert len(RESIDUES) == 41 and len(SPACERS) == 4 and len(END_GROUPS) == 20


# Valence checks, as a cheminformatics toolkit makes them (checked when written): too many bonds
# on an aromatic atom, a charge that moves a bracket atom out of its row, an aromatic atom of an
# element that has no aromatic form here, and the ring label 0.
@pytest.mark.parametrize("text", [
    "n1(C)(C)cccc1", "c1c#c(c(cc1)O)C(=O)O", "Cn1(=O)n(c2ncn(C)c2c1=O)C",
    "C([O-2])(C)=O.[Na+]", "O=[N+]([F-])c1ccccc1", "[O-][N+5](c1ccccc1)=O", "[as]1cccc1",
    "C%00CC%00", "C%01CC%01", "Cs1cccc1"])
def test_valence_rejects(text):
    assert _outcome(text)["valid"] is False, text


@pytest.mark.parametrize("text, formula", [
    ("O=n1ccccc1", "C5H5NO"), ("O=s1cccc1", "C4H4OS"), ("C[n+]1ccccc1", "C6H8N"),
    ("[I-].[I+2]", "I2"), ("[O-][N+](=O)c1ccccc1", "C6H5NO2"), ("C%10CC%10", "C3H6")])
def test_valence_accepts(text, formula):
    got = _outcome(text)
    assert got["valid"] and got["formula"] == formula, got

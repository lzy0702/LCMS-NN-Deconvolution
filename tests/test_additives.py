"""Mobile-phase additives (deconvolution.adducts.additives): the registry, how they change the
adduct library and the identify-only states, the method setting, the settings row, the TIC
presets and a processed run."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from lcmsdeconv.chem import additives as A
from lcmsdeconv.chem.adducts import ADDUCTS, AdductLibrary, AdductState
from lcmsdeconv.core.method import Method


def _settings(mode="iprp", additives=(), include=(), exclude=(), identify_only=()):
    return SimpleNamespace(mode=mode, additives=list(additives), include=list(include),
                           exclude=list(exclude), identify_only=list(identify_only))


# ---------------------------------------------------------------------------- the registry
def test_every_additive_names_known_adducts_states_and_ions():
    from lcmsdeconv.chrom.tic import ADDITIVE_IONS

    ions = {a.key for a in ADDITIVE_IONS}
    for a in A.ADDITIVES.values():
        assert a.role in A.ROLES
        assert all(n in ADDUCTS for n in a.adducts), a.key
        for s in a.identify_only:
            assert AdductState.from_label(s).counts, (a.key, s)
        assert set(a.background) <= ions, a.key
        assert all(p in A.ADDITIVES for p in a.parts), a.key
        if a.formula:  # an additive's formula is its adduct's, where it gives one of its own
            own = [n for n in a.adducts if ADDUCTS[n].formula is not None
                   and str(ADDUCTS[n].formula) == str(ADDUCTS[a.adducts[0]].formula)]
            assert own


@pytest.mark.parametrize("key, formula, mass", [
    ("TEA", "C6H15N", 101.1204), ("HA", "C6H15N", 101.1204), ("DMBA", "C6H15N", 101.1204),
    ("DIPEA", "C8H19N", 129.1517), ("DBA", "C8H19N", 129.1517), ("TPAO", "C9H21NO", 159.1623),
    ("DBMA", "C9H21N", 143.1674), ("TBA", "C12H27N", 185.2143), ("DMCHA", "C8H17N", 127.1361),
    ("DHMA", "C13H29N", 199.2300), ("HFIP", "C3H2F6O", 168.0010), ("HClO4", "HClO4", 99.9563),
    ("DFA", "C2H2F2O2", 96.0023), ("HFBA", "C4HF7O2", 213.9865)])
def test_reagents_are_adducts_of_their_own_with_their_masses(key, formula, mass):
    a = ADDUCTS[key]
    assert a.name == key and a.mass == pytest.approx(mass, abs=5e-4)
    assert a.formula is not None


def test_isomeric_amines_are_named_apart():
    """Hexylamine and N,N-dimethylbutylamine are no longer other names of TEA, nor dibutylamine
    of DIPEA: the forms are labelled by the reagent a method names."""
    assert ADDUCTS["hexylamine"].name == "HA" and ADDUCTS["dibutylamine"].name == "DBA"
    assert ADDUCTS["HA"].mass == pytest.approx(ADDUCTS["TEA"].mass, abs=1e-9)
    # two of one mass in a library are one column, named by the first
    assert AdductLibrary.from_mode("iprp", -1, include=["HA"]).names() == [
        "TEA", "DIPEA", "HFIP", "Na", "K"]


# ---------------------------------------------------------------------------- resolution
def test_no_additives_leaves_the_settings_as_written():
    r = A.resolve(_settings(include=["TPAO"], exclude=["K"], identify_only=["+177.16"]))
    assert (r.include, r.exclude, r.identify_only, r.additives) == (
        ("TPAO",), ("K",), ("+177.16",), ())


def test_tpa_hfip_replaces_the_modes_amines_and_loads_the_tpa_profile():
    r = A.resolve(_settings(additives=["TPA", "HFIP"]))
    assert r.include == ("TPAO", "HFIP")
    assert r.exclude == ("TEA", "DIPEA")
    assert r.identify_only == ("+TPA", "+DPA", "+177.16", "+177.16+H2O", "+TPAO+177.16",
                               "+2×177.16")
    names = AdductLibrary.from_mode("iprp", -1, include=r.include, exclude=r.exclude).names()
    assert names == ["HFIP", "Na", "K", "TPAO"]
    assert r.background == ("tpa", "hfip", "hfip2", "hfip3")


def test_a_salt_gives_what_its_parts_give():
    r = A.resolve(_settings(additives=["TEAA"]))
    assert r.include == ("TEA", "acetate") and r.exclude == ("DIPEA", "HFIP")
    assert r.identify_only == ("+TEAO", "+DEA")
    assert r.additives[0] == {"additive": "TEAA", "adducts": ["TEA", "acetate"],
                              "identify_only": ["+TEAO", "+DEA"],
                              "background": ["tea", "tea_dimer", "acetate", "acetate2"]}
    amm = A.resolve(_settings(mode="hilic", additives=["ammonium_acetate"]))
    assert amm.include == ("NH4", "acetate") and amm.exclude == ("formate",)


def test_cations_stay_and_include_exclude_apply_after_the_additives():
    r = A.resolve(_settings(mode="rplc", additives=["TFA", "perchloric"]))
    assert r.include == ("TFA", "HClO4") and r.exclude == ()
    assert AdductLibrary.from_mode("rplc", 1, include=r.include, exclude=r.exclude).names() == [
        "Na", "K", "NH4", "TFA", "HClO4"]
    r = A.resolve(_settings(mode="rplc_tfa", additives=["formic"]))
    assert r.exclude == ("TFA",)
    r = A.resolve(_settings(additives=["TEA", "HFIP"], include=["TPAO"], exclude=["HFIP"]))
    assert r.include == ("TEA", "HFIP", "TPAO") and r.exclude == ("DIPEA", "HFIP")
    assert AdductLibrary.from_mode("iprp", -1, include=r.include, exclude=r.exclude).names() == [
        "TEA", "Na", "K", "TPAO"]


def test_a_profile_state_the_fit_reads_is_left_out():
    """TPA's dipropylamine (C6H15N) is TEA's mass: with TEA fitted it is not identified apart;
    the method's own identify-only states come first."""
    r = A.resolve(_settings(additives=["TEA", "TPA"], identify_only=["+TBAO"]))
    assert "+DPA" not in r.identify_only and r.identify_only[0] == "+TBAO"
    assert "+TEAO" in r.identify_only and "+TPA" in r.identify_only


def test_custom_reagents_by_formula():
    r = A.resolve(_settings(additives=["TEHA=C8H19N", "C7H17N"]))
    assert r.include == ("TEHA", "C7H17N") and r.exclude == ("TEA", "DIPEA", "HFIP")
    assert ADDUCTS["TEHA"].mass == pytest.approx(129.1517, abs=5e-4)
    assert ADDUCTS["TEHA"].category == "amine"


@pytest.mark.parametrize("value, zh", [
    ("TEA", "须为添加剂的列表"),
    (["TEA", "triethylamine"], "同一种添加剂"),
    (["X=Q9"], "不是化学式"),
    (["TEA=C8H19N"], "已是另一化学式的加合物"),
    (["not an additive!"], "既不是列表中的添加剂"),
    ([""], "不是添加剂名称")])
def test_bad_entries_are_refused_in_both_languages(value, zh):
    with pytest.raises(A.AdditiveError) as err:
        A.additives_setting(value)
    assert zh in err.value.message_zh and "deconvolution.adducts.additives" in str(err.value)


# ---------------------------------------------------------------------------- the method
def test_the_method_setting_reads_names_as_keys_and_is_left_out_while_empty():
    m = Method.load("iprp_neg_oligo")
    d = m.to_dict()
    assert "additives" not in d["deconvolution"]["adducts"]
    d["deconvolution"]["adducts"]["additives"] = ["triethylamine", "hfip", "TEHA=C8H19N"]
    m2 = Method.from_dict(d)
    assert m2.deconvolution.adducts.additives == ["TEA", "HFIP", "TEHA=C8H19N"]
    assert m2.to_dict()["deconvolution"]["adducts"]["additives"] == [
        "TEA", "HFIP", "TEHA=C8H19N"]
    d["deconvolution"]["adducts"]["additives"] = ["TEA", "TEA"]
    with pytest.raises(ValueError, match="listed twice"):
        Method.from_dict(d)


def test_bundled_methods_name_no_additives():
    from lcmsdeconv.core.method import bundled_methods

    for name in bundled_methods():
        assert Method.load(name).deconvolution.adducts.additives == [], name


def test_the_settings_row_offers_the_additives_and_checks_entries():
    from lcmsdeconv import settings_meta as S

    row = next(r for r in S.rows("iprp_neg_oligo") if r["key"] == S.ADDITIVES_KEY)
    assert row["editor"] == "additives" and row["value"] == []
    values = [c["value"] for c in row["additive_choices"]]
    assert {"TEA", "TPA", "TBA", "HA", "DMCHA", "DIPEA", "DHMA", "DBA", "DBMA", "HFIP",
            "acetic", "formic", "TFA", "perchloric", "TEAA"} <= set(values)
    assert list(row["roles"]) == list(A.ROLES)
    assert all(c["role"] in A.ROLES for c in row["additive_choices"])
    errors = []
    S.check_content(S.ADDITIVES_KEY, ["TEA", "X=Q9"], errors)
    assert len(errors) == 1 and "不是化学式" in str(errors[0])
    errors = []
    S.check_content(S.ADDITIVES_KEY, ["TEA", "HFIP", "TEHA=C8H19N"], errors)
    assert errors == []


def test_tic_presets_name_the_additives_that_give_them():
    from lcmsdeconv.chrom.tic import additive_ions

    by = {p["key"]: p["additives"] for p in additive_ions()}
    assert by["tea"][:3] == ["TEA", "HA", "DMBA"] and "TEAA" in by["tea"]
    assert by["tpa"] == ["TPA", "DBMA"] and by["dhma"] == ["DHMA"]
    assert by["hfip"] == ["HFIP"] and by["d5"] == [] and "ammonium_acetate" in by["acetate"]


# ---------------------------------------------------------------------------- a run
@pytest.fixture(scope="module")
def oligo_run(tmp_path_factory):
    import numpy as np

    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("rna", (4000.0, 12000.0))], mode="iprp", polarity=-1)
    run, _truth = generate_run(cfg, np.random.default_rng(4), n_peaks=1, rt_range=(0.5, 1.3),
                               scan_rate_hz=1.0)
    return run


def _forms(summary):
    return {k for s in summary["species"] for k in (s.get("adduct_fractions") or {})} - {"base"}


def test_a_run_labels_the_amine_forms_by_the_reagent_named(oligo_run):
    from lcmsdeconv.process import process_run

    plain = Method.load("iprp_neg_oligo")
    s0 = process_run(oligo_run, plain).summary()
    assert any("TEA" in f for f in _forms(s0))
    assert "additives" not in s0["software"]["settings"]
    # the synthetic run carries TEA and DIPEA forms (the iprp mode's): named as hexylamine with
    # DIPEA and HFIP, the library holds the same masses and the forms are labelled "+HA"
    named = Method.load("iprp_neg_oligo")
    named.deconvolution.adducts.additives = ["HA", "DIPEA", "HFIP"]
    s1 = process_run(oligo_run, named).summary()
    forms = _forms(s1)
    assert any("HA" in f for f in forms) and not any("TEA" in f for f in forms)
    assert [round(s["mass"], 3) for s in s1["species"]] == [round(s["mass"], 3)
                                                            for s in s0["species"]]
    settings = s1["software"]["settings"]
    assert [a["additive"] for a in settings["additives"]] == ["HA", "DIPEA", "HFIP"]
    assert settings["adducts_left_out"] == ["TEA"]
    # without DIPEA its forms are fitted to nothing: what they leave is read apart
    named.deconvolution.adducts.additives = ["HA", "HFIP"]
    s2 = process_run(oligo_run, named).summary()
    assert s2["software"]["settings"]["adducts_left_out"] == ["TEA", "DIPEA"]
    assert not any("DIPEA" in f for f in _forms(s2))

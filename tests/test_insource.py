"""Candidate in-source fragments: lower masses eluting with a much stronger species."""

from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv import judgements as J
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.core.method import LinkSettings
from lcmsdeconv.features.insource import insource_candidates, named_loss, profile_r

T = np.linspace(3.7, 4.3, 241)
ADENINE_AVG = Formula.parse("C5H5N5").avg_mass


def peak(rt, sigma=0.035, amp=1.0):
    return amp * np.exp(-0.5 * ((T - rt) / sigma) ** 2)


def sp(sid, mass, rt=4.0, amp=1.0, sigma=0.035, polarity=-1, cls="dna", **kw):
    y = peak(rt, sigma, amp)
    d = dict(id=sid, mass=mass, mass_type="average", mass_mono=None, mass_average=mass,
             polarity=polarity, rt_apex=rt, total_intensity=float(y.sum()), time=T,
             intensity=y, adduct_form_of=None, compound_class=cls, flags=[])
    d.update(kw)
    return SimpleNamespace(**d)


def test_a_base_loss_that_follows_its_parent_is_a_candidate():
    parent = sp(0, 6795.42)
    frag = sp(1, 6795.42 - ADENINE_AVG, amp=1 / 12)
    out = insource_candidates([parent, frag])
    assert out["min_ratio"] == 5.0 and out["rt_tol"] == 0.05 and out["min_r"] == 0.7
    (rec,) = out["candidates"]
    assert rec["id"] == 1 and rec["parent"] == 0 and rec["mass_kind"] == "average"
    assert rec["ratio"] == pytest.approx(12.0, rel=1e-3)
    assert rec["delta"] == pytest.approx(-ADENINE_AVG, abs=1e-3)
    assert rec["profile_r"] == pytest.approx(1.0, abs=1e-3)
    assert rec["loss"] == "A"


@pytest.mark.parametrize("why, frag", [
    ("too strong", dict(amp=1 / 3)),
    ("apex too far", dict(rt=4.08)),
    ("own elution", dict(rt=3.96, sigma=0.05)),
    ("an isotope off", dict(mass_shift=1.0)),
    ("heavier", dict(mass_shift=-80.0)),
    ("other polarity", dict(polarity=1)),
    ("an adduct form", dict(adduct_form_of=0)),
    ("a harmonic", dict(flags=["possible_harmonic"])),
])
def test_what_is_not_a_candidate(why, frag):
    shift = frag.pop("mass_shift", 304.2)
    frag.setdefault("amp", 1 / 12)
    out = insource_candidates([sp(0, 6795.42), sp(1, 6795.42 - shift, **frag)])
    assert out["candidates"] == [], why


def test_the_strongest_parent_is_named_and_settings_apply():
    a, b = sp(0, 7000.0), sp(2, 7100.0, amp=2.0)
    frag = sp(1, 6500.0, amp=0.1)
    (rec,) = insource_candidates([a, b, frag])["candidates"]
    assert rec["parent"] == 2 and rec["loss"] is None
    assert insource_candidates([a, b, frag], min_ratio=25.0)["candidates"] == []
    assert insource_candidates([a, sp(1, 6500.0, rt=4.03, amp=0.1)], rt_tol=0.02)["candidates"] == []


def test_traces_too_short_to_compare_leave_the_apex_test_alone():
    parent = sp(0, 2267.02)
    short = sp(1, 2249.01, amp=0.05, time=T[:3], intensity=np.array([0.0, 0.05, 0.0]))
    assert profile_r(short, parent) is None
    (rec,) = insource_candidates([parent, short])["candidates"]
    assert rec["profile_r"] is None


def test_named_losses_by_class_and_mass_kind():
    water = Formula.parse("H2O")
    assert named_loss(water.mono_mass, 1500.0, "mono", "peptide") == "H2O"
    assert named_loss(Formula.parse("NH3").mono_mass, 1500.0, "mono", "peptide") == "NH3"
    assert named_loss(Formula.parse("NH3").mono_mass, 1500.0, "mono", "rna") is None
    assert named_loss(Formula.parse("C4H4N2O2").avg_mass, 6000.0, "average", "rna") == "U"
    # 20 ppm of the parent, at least 0.02 Da: 0.03 Da at 1500 Da, 0.12 Da at 6000 Da
    assert named_loss(Formula.parse("C4H4N2O2").mono_mass + 0.05, 1500.0, "mono", "rna") is None
    assert named_loss(Formula.parse("C4H4N2O2").mono_mass + 0.05, 6000.0, "mono", "rna") == "U"


def test_judgements_read_the_results_block():
    block = insource_candidates([sp(0, 6795.42), sp(1, 6795.42 - ADENINE_AVG, amp=1 / 12)])
    species = [{"id": 0, "mass": 6795.42, "flags": [], "annotations": [], "charges": {}},
               {"id": 1, "mass": 6660.3, "flags": [], "annotations": [], "charges": {}}]
    result = {"species": species, "impurities": [], "insource_candidates": block}
    kid = J.species_judgements(species[1], result)
    (j,) = [x for x in kid if x["code"] == "INSOURCE_CANDIDATE"]
    assert j["level"] == "info" and j["params"]["parent"] == 0 and j["params"]["loss"] == "A"
    assert "源内碎片" in j["text_zh"] and "腺嘌呤" in j["text_zh"]
    (p,) = [x for x in J.species_judgements(species[0], result)
            if x["code"] == "INSOURCE_FRAGMENTS"]
    assert p["params"] == {"n": 1, "ids": [1]} and "#1" in p["text_zh"]
    (r,) = [x for x in J.run_judgements(result) if x["code"] == "RUN_INSOURCE"]
    assert r["params"]["n"] == 1
    # without the block (the setting off, or an older results.json) nothing is said
    del result["insource_candidates"]
    assert not any(x["code"].startswith("INSOURCE") for x in J.species_judgements(species[1], result))
    assert not any(x["code"] == "RUN_INSOURCE" for x in J.run_judgements(result))


def test_the_setting_defaults():
    s = LinkSettings()
    assert s.insource_candidates is True and s.insource_min_ratio == 5.0
    assert s.insource_rt_tol == 0.05 and s.insource_min_r == 0.7

"""A co-eluting form one dalton heavier read off a species' isotope teeth, and the run's peak
width weighted by the species' amounts."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv import judgements as J
from lcmsdeconv.deconv.mono import PLUS1_MIN_SHARE, plus1_blend, plus1_rows
from lcmsdeconv.process import run_peak_width

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "coelution_quant.py"


def _script():
    spec = importlib.util.spec_from_file_location("_coelution_quant", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_blend_share_of_ideal_teeth():
    L, mi = 10, 3
    P = np.zeros(L)
    P[mi:mi + 5] = [0.83, 1.0, 0.68, 0.33, 0.12]
    Q = np.zeros(L)
    Q[1:] = P[:-1]
    var = np.full(L, 1e-8)
    for f in (0.0, 0.05, 0.2, 0.5):
        f_hat, se = plus1_blend(1e4 * ((1 - f) * P + f * Q), var, P, mi)
        assert f_hat == pytest.approx(f, abs=1e-6) and se < 0.01
    # too few teeth: no reading
    P2 = np.zeros(L)
    P2[mi] = 1.0
    assert plus1_blend(P2, var, P2, mi) is None


def test_blend_rows_keep_significant_shares_only():
    def sp(i, f, se, decision="mono"):
        return SimpleNamespace(id=i, mass_mono=1000.0 + i, mono={
            "decision": decision, "mass": 1000.0 + i, "plus1_share": f, "plus1_se": se})
    rows = plus1_rows([sp(1, 0.12, 0.02), sp(2, 0.03, 0.005), sp(3, 0.08, 0.04),
                       sp(4, 0.5, 0.01, "absent"), sp(5, 0.3, 0.01, "weak"),
                       sp(6, None, None)])
    assert [r["id"] for r in rows] == [1, 4]
    assert all(r["share"] >= PLUS1_MIN_SHARE for r in rows)


def test_run_width_is_not_decided_by_a_trace_species():
    def sp(w, a):
        return SimpleNamespace(mono={"width": w}, charges={1: a})
    # a trace species read on another's isotope peaks reads wide; it must not decide
    assert run_peak_width([sp(1.0, 1e6), sp(3.0, 500.0)]) == pytest.approx(1.0)
    # equal species: the plain median, as before
    assert run_peak_width([sp(1.0, 1e6), sp(3.0, 1e6)]) == pytest.approx(2.0)
    assert run_peak_width([sp(1.0, 1e6), sp(1.2, 1e6), sp(3.0, 1e6)]) == pytest.approx(1.2)
    # a saturated main still counts once
    assert run_peak_width([sp(1.7, 1e8), sp(1.0, 1e6), sp(1.1, 1e6)]) == pytest.approx(1.1)
    assert run_peak_width([SimpleNamespace(mono={}, charges={})]) is None


def test_a_coeluting_deamidated_form_is_reported_with_its_share():
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import process_run

    q = _script()
    method = Method.load(q.METHOD)
    base = q.peptide_formula(q.SEQUENCE)
    main = q._compound(base, "main")
    deam = q._compound(q._formula(base, "O", "NH"), "deamidated")
    run = q.render(main, deam, 0.25, 0.0, method.instrument, np.random.default_rng(11))
    res = process_run(run, method, model_path="comb")
    share = q.blend_share(res, main)
    assert share == pytest.approx(0.2, abs=0.04)
    # the XIC of the deamidated form is swamped by the parent's isotopes
    x_main, x_deam = q.xic_area(run, main, 10.0), q.xic_area(run, deam, 10.0)
    assert x_deam / (x_main + x_deam) > 0.35
    sp = next(s for s in res.species if s.id == res.isotope_blends[0]["id"])
    codes = [j["code"] for j in J.species_judgements(sp, res)]
    assert "ISOTOPE_PLUS1" in codes
    assert "isotope_blends" in res.summary()

    # an oxidised form 16 Da up is a species of its own, and no blend is reported
    ox = q._compound(q._formula(base, "O", ""), "oxidised")
    run = q.render(main, ox, 0.25, 0.0, method.instrument, np.random.default_rng(11))
    res = process_run(run, method, model_path="comb")
    assert not res.isotope_blends
    a_main, a_ox = q.chain_areas(res, main, ox)
    assert a_ox / (a_main + a_ox) == pytest.approx(0.2, abs=0.01)

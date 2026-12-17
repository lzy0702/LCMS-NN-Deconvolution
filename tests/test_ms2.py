"""MS2 data layer: precursor records read from mzML, and each scan linked to the species its
isolation window held while that species eluted."""

import copy

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductState, mz_from_mass
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.features import ms2 as M2
from lcmsdeconv.io.mzml import _activation, activation_terms, read_mzml
from lcmsdeconv.io.mzml_writer import write_mzml

T = np.linspace(4.0, 6.0, 201)


def species(sid, mass, rt=5.0, amp=1.0, sigma=0.05, polarity=1, charges=(2, 3), mono=None,
            forms=None):
    y = amp * np.exp(-0.5 * ((T - rt) / sigma) ** 2)
    sp = Species(id=sid, mass=mass, mass_type="average", polarity=polarity,
                 compound_class="peptide", time=T, intensity=y,
                 charges={z: 1.0 for z in charges})
    sp.mass_average, sp.mass_mono = mass, mono
    if forms:
        sp.adduct_intensity = {"base": y * 0.7} | {k: y * f for k, f in forms.items()}
    return sp


def scan(rt, mz=None, window=None, charge=None, activation="HCD", energy=27.0, level=2,
         polarity=1, index=0, peaks=10, intensity=1.0):
    pre = None
    if mz is not None or window is not None:
        pre = {"mz": mz, "charge": charge, "intensity": None,
               "isolation": None if window is None else list(window),
               "activation": activation, "energy": energy, "energy_percent": False,
               "scan_id": None}
    xs = np.linspace(100.0, 900.0, peaks)
    return Spectrum(xs, np.full(peaks, intensity, dtype=np.float32), rt=rt, polarity=polarity,
                    ms_level=level, scan_id=f"scan={index + 1}", index=index, is_profile=False,
                    meta={} if pre is None else {"precursor": pre})


# ------------------------------------------------------------------ reading
def test_activation_names_are_read_from_the_cv_terms():
    assert _activation({"beam-type collision-induced dissociation": "",
                        "collision energy": 30.0}) == ("HCD", 30.0, False)
    assert _activation({"collision-induced dissociation": "",
                        "percent collision energy": 35}) == ("CID", 35.0, True)
    # electron transfer with supplemental HCD is EThcD, with supplemental CID ETciD
    assert _activation({"electron transfer dissociation": "",
                        "beam-type collision-induced dissociation": ""})[0] == "EThcD"
    assert _activation({"electron transfer dissociation": "",
                        "collision-induced dissociation": ""})[0] == "ETciD"
    assert _activation({"ultraviolet photodissociation": ""})[0] == "UVPD"
    assert _activation({}) == ("unknown", None, False)
    # and back again, for the writer
    assert activation_terms("EThcD") == ("electron transfer dissociation",
                                         "beam-type collision-induced dissociation")
    assert activation_terms("HCD") == ("beam-type collision-induced dissociation",)
    assert activation_terms("unknown") == () and activation_terms(None) == ()


def _mixed_run():
    """Two MS1 scans and three higher scans: HCD with a window, ETD with only the selected
    ion, and an MS3 (EThcD, a normalized energy) taken from the HCD scan."""
    xs = np.linspace(400.0, 1200.0, 200)
    ms1 = [Spectrum(xs, np.ones(200, dtype=np.float32), rt=1.0 + 0.1 * i, index=2 * i,
                    is_profile=True) for i in range(2)]
    hcd = scan(1.01, mz=500.25, window=(499.55, 500.95), charge=2, index=1)
    hcd.meta["precursor"] |= {"intensity": 1.5e5, "scan_id": "scan=1"}
    etd = scan(1.11, mz=700.4, charge=3, activation="ETD", energy=None, index=3)
    ms3 = scan(1.12, mz=300.1, charge=1, activation="EThcD", energy=25.0, level=3, index=4)
    ms3.meta["precursor"] |= {"energy_percent": True, "scan_id": "scan=2"}
    return Run([ms1[0], hcd, ms1[1], etd, ms3], name="mixed")


def test_higher_scans_are_read_apart_with_their_precursors(tmp_path):
    path = write_mzml(_mixed_run(), tmp_path / "mixed.mzML")
    run = read_mzml(path, with_ms2=True)
    assert [s.ms_level for s in run.spectra] == [1, 1]  # the run itself holds MS1 only
    hcd, etd, ms3 = run.meta["ms2"]
    assert [s.ms_level for s in (hcd, etd, ms3)] == [2, 2, 3]
    p = hcd.meta["precursor"]
    assert p["mz"] == pytest.approx(500.25) and p["charge"] == 2
    assert p["intensity"] == pytest.approx(1.5e5)
    assert p["isolation"] == pytest.approx([499.55, 500.95])
    assert (p["activation"], p["energy"], p["energy_percent"]) == ("HCD", 27.0, False)
    assert p["scan_id"] == "scan=1"
    p = etd.meta["precursor"]
    assert p["isolation"] is None and p["activation"] == "ETD" and p["energy"] is None
    p = ms3.meta["precursor"]
    assert (p["activation"], p["energy"], p["energy_percent"]) == ("EThcD", 25.0, True)
    assert p["scan_id"] == "scan=2"
    # without asking, nothing of them is kept; MS2 can still be read as the run's own level
    assert "ms2" not in read_mzml(path).meta
    assert [s.ms_level for s in read_mzml(path, ms_level=2).spectra] == [2, 2]


# ------------------------------------------------------------------ linking
def test_ion_span_covers_the_isotope_envelope():
    small = M2.ion_span(1000.0, 999.4, 1, 1)
    big = M2.ion_span(20000.0, 19988.0, 10, 1)
    # the monoisotopic ion is inside, and a large molecule's envelope is wider per charge
    assert small[0] <= mz_from_mass(999.4, 1) <= small[1]
    assert big[0] <= mz_from_mass(19988.0, 10) <= big[1]
    assert big[0] < mz_from_mass(20000.0, 10) < big[1]
    assert (big[1] - big[0]) > (small[1] - small[0]) / 10 * 2


def test_a_scan_goes_to_the_species_eluting_in_its_window():
    early = species(0, 1500.0, rt=4.5)
    late = species(1, 1500.3, rt=5.5)
    other = species(2, 2400.0, rt=5.5)
    z2 = mz_from_mass(1500.3, 2)
    scans = [scan(5.5, mz=z2, window=(z2 - 0.7, z2 + 0.7), index=0),
             scan(5.5, mz=900.0, window=(899.3, 900.7), index=1),  # nothing there
             scan(5.0, index=2)]                                   # no precursor stated
    a, b, c = M2.link_scans(scans, [early, late, other])
    assert a["species"] == 1 and a["species_charge"] == 2 and a["form"] == "base"
    assert a["how"] == "isolation window" and "alternatives" not in a
    assert a["elution_fraction"] == pytest.approx(1.0)
    assert b["species"] is None and b["how"] == "no species isolated"
    assert c["species"] is None and c["how"] == "no precursor stated" and c["isolation"] is None


def test_a_window_taken_from_the_selected_ion_says_so():
    sp = species(0, 1500.0)
    z3 = mz_from_mass(1500.0, 3)
    (row,) = M2.link_scans([scan(5.0, mz=z3, index=0)], [sp], isolation_half_width_mz=0.5)
    assert row["species"] == 0 and row["species_charge"] == 3 and row["how"] == "precursor m/z"
    assert row["isolation"] == pytest.approx([z3 - 0.5, z3 + 0.5])


def test_polarity_and_elution_must_agree():
    neg = species(0, 1500.0, polarity=-1)
    z2 = mz_from_mass(1500.0, 2)  # the positive ion's m/z
    (row,) = M2.link_scans([scan(5.0, mz=z2, index=0)], [neg])
    assert row["species"] is None
    sp = species(1, 1500.0, rt=5.0, sigma=0.03)
    (far,) = M2.link_scans([scan(5.4, mz=z2, index=0)], [sp])  # well past its band
    (near,) = M2.link_scans([scan(5.05, mz=z2, index=0)], [sp])
    assert far["species"] is None and near["species"] == 1
    # a stricter share of the apex leaves the scan on the band's flank unlinked
    (strict,) = M2.link_scans([scan(5.08, mz=z2, index=0)], [sp], min_elution_fraction=0.5)
    assert strict["species"] is None


def test_co_isolated_species_are_listed_as_alternatives():
    strong = species(0, 1500.0, amp=10.0)
    weak = species(1, 1500.8, amp=1.0)
    z2 = mz_from_mass(1500.4, 2)
    (row,) = M2.link_scans([scan(5.0, mz=z2, window=(z2 - 1.0, z2 + 1.0), index=0)],
                           [weak, strong])
    assert row["species"] == 0
    assert [a["species"] for a in row["alternatives"]] == [1] and row["n_alternatives"] == 1


def test_an_adduct_form_is_linked_by_its_own_ion():
    sp = species(0, 1500.0, charges=(2,), forms={"+Na": 0.3})
    na = AdductState.from_label("+Na").avg_mass
    zna = mz_from_mass(1500.0, 2, adduct_mass=na)
    (row,) = M2.link_scans([scan(5.0, mz=zna, window=(zna - 0.3, zna + 0.3), index=0)], [sp])
    assert row["species"] == 0 and row["form"] == "+Na"


def test_the_record_counts_every_scan_and_caps_its_lists():
    sp = species(7, 1500.0)
    z2 = mz_from_mass(1500.0, 2)
    scans = [scan(5.0 + 0.01 * i, mz=z2, window=(z2 - 0.7, z2 + 0.7), index=i, intensity=1 + i)
             for i in range(5)]
    scans += [scan(5.0, mz=950.0, window=(949.3, 950.7), index=10, activation="CID"),
              scan(5.0, index=11, level=2)]
    rec = M2.record(scans, [sp], max_scans_listed=2)
    assert rec["n_scans"] == 7 and rec["n_linked"] == 5 and rec["n_unlinked"] == 1
    assert rec["n_without_precursor"] == 1 and rec["n_species_with_scans"] == 1
    assert rec["levels"] == {"2": 7}
    assert rec["activations"] == {"HCD": 5, "CID": 1, "unknown": 1}
    assert rec["isolation_width_mz"] == pytest.approx(1.4)
    (g,) = rec["species"]
    assert g["species"] == 7 and g["n_scans"] == 5 and g["charges"] == {"2": 5}
    assert len(g["scans"]) == 2 and g["scans"][0]["tic"] > g["scans"][1]["tic"]
    assert [r["precursor_mz"] for r in rec["unlinked_strongest"]] == [950.0]
    assert any("5 张关联到 1 个组分" in n for n in rec["notes_zh"])
    assert any("没有给出前体信息" in n for n in rec["notes_zh"])
    assert any("不是碎片层面的确证" in n for n in rec["notes_zh"])


def test_the_settings_round_trip_through_a_method_file(tmp_path):
    from lcmsdeconv.core.method import Method, Ms2Settings
    from lcmsdeconv.settings_meta import rows

    m = Method()
    m.ms2.read, m.ms2.rt_tolerance_min = False, 0.25
    m.to_yaml(tmp_path / "m.yaml")
    back = Method.from_yaml(tmp_path / "m.yaml")
    assert isinstance(back.ms2, Ms2Settings) and back == m
    assert back.ms2.read is False and back.ms2.rt_tolerance_min == 0.25
    # a file without the block reads the defaults
    assert Method.from_dict({"lcmsdeconv_version": "0.1.3"}).ms2 == Ms2Settings()
    keys = {r["key"]: r for r in rows(m) if r["group"] == "ms2"}
    assert set(keys) == {f"ms2.{k}" for k in ("read", "isolation_half_width_mz",
                                               "rt_tolerance_min", "min_elution_fraction",
                                               "max_scans_listed")}
    assert keys["ms2.read"]["value"] is False and keys["ms2.read"]["default"] is True
    assert all(r["doc"] == "settings#ms2" for r in keys.values())


# ------------------------------------------------------------------ a processed run
@pytest.fixture(scope="module")
def protein_run():
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    method = Method.load("rplc_pos_protein")
    res = float(method.instrument.resolution)
    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03, resolution_range=(res, res))
    run, _truth = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.6),
                               scan_rate_hz=1.0)
    for k in method.integration:
        method.integration[k].slope_sensitivity = 1.0
    return run, method


def test_a_processed_run_links_the_files_ms2_scans(protein_run, tmp_path):
    from lcmsdeconv.process import process_run

    run, method = protein_run
    first = process_run(run, method, model_path="comb")
    assert first.ms2 is None and "ms2" not in first.summary()
    top = max((s for s in first.species if s.adduct_form_of is None),
              key=lambda s: s.total_intensity)
    z = max(top.charges, key=top.charges.get)
    mz = mz_from_mass(top.mass_average or top.mass, z)
    n = len(run.spectra)
    extra = [scan(top.rt_apex, mz=mz, window=(mz - 1.0, mz + 1.0), charge=z, index=n),
             scan(top.rt_apex, mz=150.0, window=(149.0, 151.0), index=n + 1)]
    with_ms2 = Run(list(run.spectra) + extra, run.chromatograms, run.name)
    back = read_mzml(write_mzml(with_ms2, tmp_path / "ms2.mzML"), with_ms2=True)
    assert len(back.meta["ms2"]) == 2 and len(back.spectra) == n
    result = process_run(back, method, model_path="comb")
    rec = result.ms2
    assert rec["n_scans"] == 2 and rec["n_linked"] == 1 and rec["n_unlinked"] == 1
    (g,) = rec["species"]
    linked = next(s for s in result.species if s.id == g["species"])
    assert abs((linked.mass_average or linked.mass) - (top.mass_average or top.mass)) < 2.0
    assert g["charges"] == {str(z): 1}
    assert result.summary()["ms2"] is rec
    from lcmsdeconv import judgements as J

    j = {x["code"]: x for x in J.run_judgements(result)}["RUN_MS2"]
    assert j["level"] == "info" and j["params"]["n_linked"] == 1
    assert j["params"]["n_scans"] == 2 and j["params"]["activations"] == "HCD 2"
    # off in the method: the scans stay unread into the result
    off = copy.deepcopy(method)
    off.ms2.read = False
    assert process_run(back, off, model_path="comb").ms2 is None

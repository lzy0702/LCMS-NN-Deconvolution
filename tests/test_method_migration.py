"""Method files across versions: a file written by lcmsdeconv 0.1.3 or later carries
``lcmsdeconv_version``; one without it was written before 0.1.3 and is read as 0.1.2 read it
(docs/changes.md, "Migrating from 0.1.2"). results.json names the version that processed the
run and the effective values of the settings 0.1.3 added."""

import json

import numpy as np
import pytest
import yaml
from click.testing import CliRunner

import lcmsdeconv
from lcmsdeconv.core.method import (
    CHANGED_IN_0_1_3,
    MONO_MIGRATION_WARNING,
    UV_DEFAULTS,
    VERSION_KEY,
    IntegrationSettings,
    Method,
    bundled_method_path,
    bundled_methods,
    missing_bundled_settings,
)
from lcmsdeconv.process import AUTO_WARNING, process_run


def _as_saved_by_0_1_2(name: str, **deconvolution) -> dict:
    """A bundled method as lcmsdeconv 0.1.2's Method.to_yaml wrote it: every 0.1.2 setting, no
    version, none of the keys 0.1.3 added."""
    d = Method.load(name).to_dict()
    d.pop(VERSION_KEY)
    d["acquisition"].pop("assume_polarity")
    d["deconvolution"].pop("mono_min_spacing_fwhm")
    d["deconvolution"]["adducts"].pop("identify_only")
    d["quant"].pop("merge_adduct_forms")
    for key in ("identify_read_off", "mark_evidenced_only", "split_isobaric_forms",
                "isobaric_min_percent"):
        d["linking"].pop(key)
    d["deconvolution"].pop("harmonic_comb_test")
    for key in ("uv_ms_delay_ul", "flow_rate_ml_min", "uv_blank"):
        d["acquisition"].pop(key)
    for settings in d["integration"].values():
        for key in ("peak_end", "height_snr_reject", "slope_noise", "derivative"):
            settings.pop(key)
    for key in ("uv_purity_scope", "uv_ms_min_response", "uv_hump_width", "uv_zone_margin"):
        d["quant"].pop(key)
    # the values 0.1.2's bundled file held where 0.1.3 changed them
    for dotted, (methods, old) in CHANGED_IN_0_1_3.items():
        if name in methods:
            block, signal, key = dotted.split(".")
            d[block][signal][key] = old
    d["deconvolution"].update(deconvolution)
    return d


def test_every_bundled_method_carries_the_version_that_writes_it():
    assert lcmsdeconv.__version__ == "0.1.3"
    for name in bundled_methods():
        text = bundled_method_path(name).read_text(encoding="utf-8")
        assert yaml.safe_load(text)[VERSION_KEY] == "0.1.3", name
        m = Method.load(name)
        assert (m.written_by, m.load_warnings) == ("0.1.3", []), name


def test_a_method_saved_by_0_1_3_round_trips_with_its_version(tmp_path):
    method = Method.load("orbitrap_topdown")
    method.deconvolution.mass_type = "mono"
    method.deconvolution.mono_min_spacing_fwhm = 1.5
    path = tmp_path / "mine.yaml"
    text = method.to_yaml(path)
    assert text.startswith(f"{VERSION_KEY}: {lcmsdeconv.__version__}\n")
    back = Method.from_yaml(path)
    # mono takes effect in a file 0.1.3 wrote, and nothing is warned of
    assert back.deconvolution.mass_type == "mono" and back.load_warnings == []
    assert back.deconvolution.mono_min_spacing_fwhm == 1.5
    assert back.written_by == lcmsdeconv.__version__ and back == method
    # the version is not a setting: to_dict writes it once, first
    assert list(back.to_dict())[0] == VERSION_KEY and "written_by" not in back.to_dict()


def test_a_0_1_2_orbitrap_topdown_keeps_its_average_primary_masses_and_warns(tmp_path):
    """0.1.2's orbitrap_topdown said mass_type: mono, which nothing read: every copy a user saved
    says it too, and reading it as mono would change its primary masses."""
    d = _as_saved_by_0_1_2("orbitrap_topdown", mass_type="mono")
    path = tmp_path / "old_topdown.yaml"
    path.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    m = Method.load(str(path))
    assert m.written_by is None
    assert m.deconvolution.mass_type == "average"
    assert m.load_warnings == [MONO_MIGRATION_WARNING]
    # a file without mono_min_spacing_fwhm reads with the default
    assert m.deconvolution.mono_min_spacing_fwhm == 2.0
    # saved again it is a 0.1.3 file that says average (mono is set again to make it primary)
    m.to_yaml(tmp_path / "again.yaml")
    again = Method.from_yaml(tmp_path / "again.yaml")
    assert again.written_by == lcmsdeconv.__version__ and again.deconvolution.mass_type == "average"


def test_a_0_1_2_copy_of_a_bundled_method_lists_the_settings_it_lacks():
    m = Method.from_dict(_as_saved_by_0_1_2("rda_iprp_neg_oligo"))
    assert len(m.load_warnings) == 1
    text = m.load_warnings[0]
    assert "lacks settings the bundled rda_iprp_neg_oligo now has" in text
    assert "deconvolution.mono_min_spacing_fwhm" in text
    assert "deconvolution.adducts.identify_only" in text  # the +177.16 unit's states
    assert "linking.split_isobaric_forms" in text  # species isobaric with an adduct form
    assert m.deconvolution.adducts.identify_only == []
    # assume_polarity: null is the default, so its absence changes nothing and is not listed; nor
    # are merge_adduct_forms, identify_read_off and mark_evidenced_only (false),
    # harmonic_comb_test (true) and isobaric_min_percent (0.5)
    for key in ("assume_polarity", "merge_adduct_forms", "identify_read_off", "mark_evidenced_only",
                "harmonic_comb_test", "isobaric_min_percent"):
        assert key not in text
    assert m.deconvolution.mono_min_spacing_fwhm == 2.0  # the file's: its default, not 1.5
    # the UV's new settings it lacks, and the 0.1.2 values it holds of those 0.1.3 changed
    for key in ("integration.uv.slope_noise", "integration.uv.peak_end",
                "integration.uv.height_snr_reject", "quant.uv_purity_scope",
                "quant.uv_hump_width",
                "holds the 0.1.2 value of settings the bundled rda_iprp_neg_oligo changed in 0.1.3",
                "integration.uv.slope_sensitivity 1.0 (now 0.0)",
                "integration.uv.peak_width 0.2 (now 0.1)",
                "integration.uv.shoulders off (now drop)"):
        assert key in text, key
    # at their defaults: not listed
    for key in ("uv_ms_min_response", "uv_zone_margin", "uv_ms_delay_ul", "uv_blank"):
        assert key not in text
    # a copy of a method whose new keys are all at their defaults, and whose values 0.1.3 left
    # as they were, is not warned of; one whose UV slope threshold 0.1.3 reads from the noise is
    assert Method.from_dict(_as_saved_by_0_1_2("polymer_pos")).load_warnings == []
    w = Method.from_dict(_as_saved_by_0_1_2("iprp_neg_oligo")).load_warnings
    assert len(w) == 1 and "integration.uv.slope_sensitivity 1.0 (now 0.0)" in w[0]
    # a method of another name is not compared with the bundled ones
    d = _as_saved_by_0_1_2("rda_iprp_neg_oligo")
    d["name"] = "my_rda_method"
    assert Method.from_dict(d).load_warnings == []


def test_missing_settings_name_whole_blocks_and_skip_defaults():
    bundled = {"lcmsdeconv_version": "0.1.3", "name": "x",
               "deconvolution": {"mass_type": "average", "mono_min_spacing_fwhm": 1.5,
                                 "adducts": {"include": ["TPAO"], "max_total": 4}},
               "saturation": {"uv_delay_min": None, "esi_ratio_drop": 0.3}}
    old = {"name": "x", "deconvolution": {"mass_type": "average"}}
    # the defaults (mass_type average, max_total 4, uv_delay_min null) are not listed
    assert missing_bundled_settings(old, bundled) == [
        "deconvolution.mono_min_spacing_fwhm", "deconvolution.adducts", "saturation"]


def _uv(method):
    s = method.integration_for("uv")
    return s.slope_sensitivity, s.slope_noise


def test_the_uv_reads_its_slope_threshold_from_the_noise_where_a_method_leaves_it_out():
    """The UV's slope threshold a method leaves out is read from the trace's noise, per block: in
    a method made in code, in a method file written by 0.1.3 or later whose uv block leaves it out,
    and in one without an integration block. A file written before 0.1.3 reads 0.1.2's: 1.0 by
    hand where its uv block leaves it out, the noise over the whole trace where it has no
    integration block."""
    assert UV_DEFAULTS == {"slope_sensitivity": 0.0, "slope_noise": "blocks"}
    assert _uv(Method()) == (0.0, "blocks")
    d = Method.load("rplc_pos_protein").to_dict()
    for key in ("slope_sensitivity", "slope_noise"):
        d["integration"]["uv"].pop(key)
    assert _uv(Method.from_dict(d)) == (0.0, "blocks")
    d["integration"]["uv"]["slope_sensitivity"] = 2.0  # a threshold set by hand is kept
    d["integration"]["uv"]["slope_noise"] = "trace"
    assert _uv(Method.from_dict(d)) == (2.0, "trace")
    d.pop("integration")
    assert _uv(Method.from_dict(d)) == (0.0, "blocks")
    # the TIC's and the deconvolved traces' blocks keep IntegrationSettings' defaults
    d = Method.load("rplc_pos_protein").to_dict()
    d["integration"]["tic"].pop("slope_sensitivity")
    tic = Method.from_dict(d).integration_for("tic")
    assert (tic.slope_sensitivity, tic.slope_noise) == (IntegrationSettings().slope_sensitivity,
                                                        "trace") == (1.0, "trace")
    # written before 0.1.3: read as 0.1.2 read it
    old = Method.load("rplc_pos_protein").to_dict()
    old.pop(VERSION_KEY)
    for key in ("slope_sensitivity", "slope_noise"):
        old["integration"]["uv"].pop(key)
    m = Method.from_dict(old)
    assert _uv(m) == (1.0, "trace")
    assert "integration.uv.slope_sensitivity" in m.load_warnings[0]  # the bundled method's 0.0
    old.pop("integration")
    assert _uv(Method.from_dict(old)) == (0.0, "trace")
    # saved again by 0.1.3 the file says what it reads
    again = Method.from_dict(Method.from_dict(old).to_dict())
    assert _uv(again) == (0.0, "trace") and again.load_warnings == []


@pytest.mark.parametrize("integration", [{}, {"tic": {"peak_width": 0.2}}, None])
def test_an_integration_block_without_a_uv_block_gives_the_uv_the_default_method_s(integration):
    """In a file written by 0.1.3 or later, an integration block without a uv block (empty, or a
    tic block only) gives the UV the default method's uv block: its threshold read from the noise,
    per block, at a peak width of 0.1 min, not the tic block's settings. A file written before
    0.1.3 reads it as 0.1.2 did: the UV falls back to the tic block (1.0 by hand where that block,
    or the file, leaves the threshold out)."""
    d = {VERSION_KEY: "0.1.3", "integration": integration}
    m = Method.from_dict(d)
    assert _uv(m) == (0.0, "blocks") and m.integration_for("uv").peak_width == 0.1
    assert m.load_warnings == []
    assert _uv(Method.from_dict(m.to_dict())) == (0.0, "blocks")  # saved again: the same
    del d[VERSION_KEY]
    old = Method.from_dict(d).integration_for("uv")
    assert (old.slope_sensitivity, old.slope_noise) == (1.0, "trace")
    assert old.peak_width == (integration or {}).get("tic", {}).get("peak_width", 0.1)


def test_missing_settings_of_a_signal_s_block_are_its_defaults():
    """Within a signal's block a file written before 0.1.3 has, a setting it lacks is read with
    IntegrationSettings' default (the UV's threshold 1.0), not the default method's."""
    bundled = {"integration": {"uv": {"slope_sensitivity": 0.0, "peak_width": 0.1,
                                      "slope_noise": "trace"}}}
    assert missing_bundled_settings({"integration": {"uv": {"peak_width": 0.1}}}, bundled) == [
        "integration.uv.slope_sensitivity"]
    bundled["integration"]["uv"]["slope_noise"] = "blocks"
    assert missing_bundled_settings({"integration": {"uv": {"peak_width": 0.1}}}, bundled) == [
        "integration.uv.slope_sensitivity", "integration.uv.slope_noise"]
    assert missing_bundled_settings({}, bundled) == ["integration"]


def _run():
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03)
    run, _ = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.3),
                          scan_rate_hz=1.0)
    return run


@pytest.fixture(scope="module")
def run():
    return _run()


def _method(**deconvolution):
    m = Method.load("rplc_pos_protein")
    m.deconvolution.max_components = 8
    m.deconvolution.model = "comb"
    for k, v in deconvolution.items():
        setattr(m.deconvolution, k, v)
    return m


def test_results_json_names_the_version_and_the_effective_new_settings(run):
    from lcmsdeconv.deconv import comb_versions

    summary = process_run(run, _method(), assume_polarity="positive").summary()
    assert list(summary)[:3] == ["run", "method", "software"]
    # what read the charges: the latest comb, with its version and settings
    reader = summary["software"].pop("charge_reader")
    assert reader == {"kind": "comb", "z_max": 80, "isotope_charges": False,
                      "version": comb_versions.LATEST,
                      "settings": comb_versions.BUILTIN[comb_versions.LATEST]["settings"]}
    assert summary["software"] == {
        "lcmsdeconv": lcmsdeconv.__version__, "method_written_by": "0.1.3",
        "settings": {"mass_type": "average", "mono_min_spacing_fwhm": 2.0,
                     "assume_polarity": "positive", "identify_only": [],
                     "merge_adduct_forms": False, "identify_read_off": False,
                     "mark_evidenced_only": False, "harmonic_comb_test": True,
                     "split_isobaric_forms": False, "isobaric_min_percent": 0.5,
                     "isobaric_min_form_percent": 10.0,
                     "isobaric_decoder_evidence": False, "restrain_network_votes": False,
                     "shared_evidence_own_columns": False,
                     "shared_evidence_elution": True, "isotope_offset_walk": True,
                     "isotope_offset_shared": False,
                     "regions_mass_traces": False,
                     "coelution_subset": False,
                     "adduct_ratio_bound": 0.0, "adduct_ratio_floor": 1.0,
                     "adduct_evidence_from_run": False, "adduct_evidence_scope": "all",
                     "coincident_by_evidence": False,
                     "unattributed_check": False,
                     "trim_untracked_forms": False,
                     "quantify_max_components": 20,
                     "targeted_charge_search": False,
                     "charge_isotope_check": True, "charge_isotope_ppm": 10.0,
                     "second_charge_state_flag": True, "second_charge_state_min_mass": 2000.0,
                     "isotope_neighbour_share": False, "subtract_baseline": False,
                     "uv_purity_scope": "all"}}
    assert not [w for w in summary["warnings"] if "mass_type" in w]


def test_a_0_1_2_file_s_mono_and_auto_are_read_as_average_with_one_warning(run):
    old = Method.from_dict(_as_saved_by_0_1_2("rplc_pos_protein", mass_type="mono",
                                              max_components=8, model="comb"))
    result = process_run(run, old)
    assert result.warnings.count(MONO_MIGRATION_WARNING) == 1
    assert result.summary()["software"]["method_written_by"] is None
    assert all(s.mass_type == "average" and s.mass == s.mass_average for s in result.species)
    # auto, which every 0.1.2 default and bundled method said, is average, warned once a run
    auto = process_run(run, _method(mass_type="auto"))
    assert auto.warnings.count(AUTO_WARNING) == 1
    assert auto.summary()["software"]["settings"]["mass_type"] == "average"
    assert [s.mass for s in auto.species] == [s.mass for s in result.species]


def test_a_mass_type_other_than_the_three_is_refused_in_a_0_1_3_file_only(run):
    """A value outside average, mono and auto is refused where a method file written by 0.1.3 is
    loaded; a file written before 0.1.3 loads it, as 0.1.2 did (nothing read the setting), and
    processing reads it as average, with a warning."""
    d = Method.load("rplc_pos_protein").to_dict()
    for bad in ("monoisotopic", "Mono", None, 1):
        d["deconvolution"]["mass_type"] = bad
        with pytest.raises(ValueError, match="mass_type must be average, mono or auto"):
            Method.from_dict(d)
    m = Method.from_dict(_as_saved_by_0_1_2("rplc_pos_protein", mass_type="monoisotopic",
                                            max_components=8, model="comb"))
    # (its UV slope threshold, which 0.1.3 changed, is warned of; its mass_type is not)
    assert m.deconvolution.mass_type == "monoisotopic"
    assert not [w for w in m.load_warnings if "mass_type" in w]
    result = process_run(run, m)
    assert any("'monoisotopic' is not average, mono or auto" in w for w in result.warnings)
    assert all(s.mass_type == "average" and s.mass == s.mass_average for s in result.species)
    assert result.summary()["software"]["settings"]["mass_type"] == "average"


@pytest.mark.parametrize("bad", [0, -1.5, "2", True, None, float("inf")])
def test_a_resolving_threshold_that_is_no_positive_number_is_refused(bad):
    with pytest.raises(ValueError, match="mono_min_spacing_fwhm must be a number of peak widths"):
        Method.from_dict({"deconvolution": {"mono_min_spacing_fwhm": bad}})


def test_the_command_line_sets_the_resolving_threshold(tmp_path):
    from lcmsdeconv.cli import main
    from lcmsdeconv.io.mzml_writer import write_mzml

    path = write_mzml(_run(), tmp_path / "run.mzML")
    method = _method()
    method.to_yaml(tmp_path / "m.yaml")
    runner = CliRunner()
    out = tmp_path / "out"
    res = runner.invoke(main, ["process", str(path), "--method", str(tmp_path / "m.yaml"),
                               "--out", str(out), "--no-report", "--quiet",
                               "--mono-min-spacing-fwhm", "1.5"])
    assert res.exit_code == 0, res.output
    summary = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert summary["software"]["settings"]["mono_min_spacing_fwhm"] == 1.5
    res = runner.invoke(main, ["process", str(path), "--method", str(tmp_path / "m.yaml"),
                               "--out", str(out), "--mono-min-spacing-fwhm", "0"])
    assert res.exit_code == 2 and "--mono-min-spacing-fwhm" in res.output
    bad = yaml.safe_load((tmp_path / "m.yaml").read_text(encoding="utf-8"))
    bad["deconvolution"]["mono_min_spacing_fwhm"] = -1
    (tmp_path / "bad.yaml").write_text(yaml.safe_dump(bad), encoding="utf-8")
    res = runner.invoke(main, ["process", str(path), "--method", str(tmp_path / "bad.yaml"),
                               "--out", str(out)])
    assert res.exit_code == 1 and "mono_min_spacing_fwhm must be a number" in res.output

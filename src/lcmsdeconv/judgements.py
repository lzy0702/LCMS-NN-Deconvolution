"""What the software says about each species and about the run, as structured judgements.

A judgement is a plain dict, JSON-able::

    {"code": "NO_SECOND_CHARGE_STATE", "level": "warn", "params": {...},
     "text_en": "<the software's own English text>", "text_zh": "<its Chinese rendering>"}

``level`` is one of :data:`LEVELS`: ``problem`` (an amount of the species or of the run is likely
off: look before using it), ``warn`` (a reading the analyst should check in the plots) and
``info`` (how the software decided; nothing to check unless the plots disagree).

Everything here is read from what a result already holds (the species' ``flags``,
``annotations``, ``charge_check`` record, charge states, the impurity rows, the run's blocks); no
chemistry is decided anew. Every flag text the processing writes maps to a code
(:func:`flag_judgement`); a text no rule knows is kept as code ``flag`` with its English text, so
nothing the software says is lost. The Chinese texts come from :mod:`lcmsdeconv.i18n.zh`; the
English original is always kept beside them (``text_en``).

The functions take either the objects of a processing run (:class:`lcmsdeconv.core.model.Species`,
:class:`lcmsdeconv.process.ProcessResult`) or their results.json form (a species dict, the
summary dict).
"""

from __future__ import annotations

import math
import re
import statistics
from functools import lru_cache
from typing import Any

#: the levels, most severe first
LEVELS = ("problem", "warn", "info")

#: below this share of the listed species' base forms (%) a species is noted as low in abundance
LOW_PERCENT = 0.1
#: a species whose charge states read masses this many ppm apart (or more) is noted, and from
#: :data:`SPREAD_WARN_PPM` warned (the annotation no longer widens its tolerance beyond 40 ppm:
#: :data:`lcmsdeconv.features.annotate.SPREAD_CAP_PPM`)
SPREAD_NOTE_PPM = 20.0
SPREAD_WARN_PPM = 40.0
#: unconfirmed charge states holding this share of a species' fitted amount (%) or more are a
#: warning, from :data:`UNCONFIRMED_PROBLEM_PCT` a problem
UNCONFIRMED_WARN_PCT = 5.0
UNCONFIRMED_PROBLEM_PCT = 25.0
#: a species' apex this close to the analysis window's bounds (min) is noted
WINDOW_EDGE_MIN = 0.05
#: the run's spectra explained below this share (%, signal-weighted over the regions) is a
#: warning (features.coverage)
COVERAGE_WARN_PCT = 50.0
#: an unexplained signal of a mass no reported species has, holding this share (%) of its
#: region's signal or more, is a warning: a species the result may have missed
UNREPORTED_WARN_PCT = 1.0

#: every code: where it applies ("species", "run" or "peak"), its level (where the level depends
#: on the reading, the usual one, with ``levels`` the others it can take), where it comes from,
#: and example parameters (the tests render each; the documentation shows each)
CODES: dict[str, dict[str, Any]] = {
    # --- what the species is, next to the main species
    "MAIN_COMPONENT": {"scope": "species", "level": "info", "source": "annotations",
                       "example": {}},
    "DELTA_NAMED": {"scope": "species", "level": "info", "source": "annotations",
                    "example": {"delta": -304.21, "mono": False, "names": ["n-1 (dT)"]}},
    "DELTA_UNKNOWN": {"scope": "species", "level": "info", "source": "annotations",
                      "example": {"delta": 57.3, "mono": False}},
    "DIMER_OF_MAIN": {"scope": "species", "level": "info", "source": "annotations",
                      "example": {"delta": 6812.4, "mono": False}},
    "ADDUCT_FORM_OF": {"scope": "species", "level": "info", "source": "adduct_form_of",
                       "example": {"parent_id": 3, "parent_name": "main",
                                   "parent_mass": 6812.4, "adduct": "+Na"}},
    # --- charge states: the isotope-peak test (features/charge_check.py)
    "CHARGES_CONFIRMED": {"scope": "species", "level": "info", "source": "charge_check",
                          "example": {"method": "isotope peaks", "reference_charge": 4,
                                      "confirmed": [3, 5], "targeted": []}},
    "CHARGE_UNCONFIRMED": {"scope": "species", "level": "info", "levels": ["warn", "problem"],
                           "source": "charge_check",
                           "example": {"charges": [6], "share_pct": 2.9,
                                       "states": [{"z": 6, "status": "not confirmed",
                                                   "reason": "signal at fewer than 60 % "
                                                   "of the strong isotope peaks",
                                                   "share_pct": 2.9}]}},
    "CHARGE_UNTESTED": {"scope": "species", "level": "info", "source": "charge_check",
                        "example": {"states": [{"z": 9, "reason": "outside the scan range"}]}},
    "CHARGE_CHECK_NOT_MADE": {"scope": "species", "level": "info", "source": "charge_check",
                              "example": {"reason": "centroided scans"}},
    "ATYPICAL_ENVELOPE": {"scope": "species", "level": "warn", "source": "ATYPICAL_FLAG",
                          "example": {"detail": "tops", "tops": 2}},
    "NO_SECOND_CHARGE_STATE": {"scope": "species", "level": "warn", "source": "NO_SECOND_FLAG",
                               "example": {"confirmed": 1, "min_mass": 2000.0}},
    "ONE_STATE_ISOTOPE_CHARGE": {"scope": "species", "level": "info",
                                 "source": "link.py (one charge state)", "example": {}},
    "MASS_SPREAD": {"scope": "species", "level": "info", "levels": ["warn"],
                    "source": "mass_spread_ppm", "example": {"ppm": 24.6}},
    # --- adduct forms
    "FORMS_FOLDED": {"scope": "species", "level": "info", "source": "FOLD_FLAG",
                     "example": {"items": [{"adduct": "+Na", "mass": 6834.38}]}},
    "FORMS_READ_OFF": {"scope": "species", "level": "warn", "source": "READ_OFF_FORMS_FLAG",
                       "example": {"items": [{"adduct": "+K", "mass": 6849.5,
                                              "extra": "+1.00 Da"}]}},
    "FORMS_LISTED": {"scope": "species", "level": "info", "source": "ADDUCT_FORMS_FLAG",
                     "example": {"items": [{"adduct": "+2Na", "mass": 6856.37}]}},
    # each item: the form's adduct and why ("contested", "ambiguous"), with the reason the
    # result records for it where the result is given (:func:`kept_out_reason`: kind "ladder",
    # "envelope" or "ambiguous" and its numbers)
    "FORMS_KEPT_OUT": {"scope": "species", "level": "warn", "source": "KEPT_OUT_FLAG",
                       "example": {"items": [
                           {"adduct": "+2Na", "why": "contested", "kind": "ladder",
                            "ratio": 32.9, "steps": ["+Na"]},
                           {"adduct": "+Na", "why": "contested", "kind": "envelope",
                            "other_id": 4, "other_mass": 25427.85, "sigmas": 2.5}]}},
    "FORMS_NOT_MERGED": {"scope": "species", "level": "info", "source": "impurity row",
                         "example": {"n_forms": 2, "percent_base": 3.72,
                                     "percent_merged": 5.09}},
    "FORM_READ_OFF": {"scope": "species", "level": "warn", "source": "READ_OFF_FLAG",
                      "example": {"offset": "+1.00 Da"}},
    "FORM_AMBIGUOUS": {"scope": "species", "level": "warn", "source": "identify.py (ambiguous)",
                       "example": {"adduct": "+NH4", "parent_mass": 7392.8, "read_off": True,
                                   "modification": "oxidation"}},
    "FORM_TOO_STRONG": {"scope": "species", "level": "info", "source": "identify.bound_text",
                        "example": {"adduct": "+177.16", "parent_mass": 7092.4, "share": 0.81,
                                    "columns": ""}},
    "SHARED_ADDUCTS_OUT": {"scope": "species", "level": "info", "source": "SHARED_ADDUCTS_FLAG",
                           "example": {}},
    "ADDUCT_BOUND": {"scope": "species", "level": "info", "source": "ADDUCT_BOUND_FLAG",
                     "example": {}},
    "ADDUCT_BOUND_RECEIVED": {"scope": "species", "level": "info", "source": "ADDUCT_BOUND_FLAG",
                              "example": {"adduct": "+K", "mass": 6812.4}},
    "ADDUCT_NEAR_MODIFICATION": {"scope": "species", "level": "warn",
                                 "source": "refine.py (adduct within)",
                                 "example": {"adduct": "+K", "tolerance": 0.05,
                                             "modification": "+HexNAc"}},
    "UNATTRIBUTED_ADDUCT": {"scope": "species", "level": "info",
                            "source": "unattributed_adduct_signal",
                            "example": {"adduct": "+Na", "share": 0.042, "charges": [4, 5]}},
    # --- lower masses eluting with a much stronger species (features/insource.py)
    "INSOURCE_CANDIDATE": {"scope": "species", "level": "info", "source": "insource_candidates",
                           "example": {"parent": 3, "parent_mass": 6795.42, "delta": -135.13,
                                       "ratio": 12.4, "profile_r": 0.96, "loss": "A",
                                       "mass_kind": "average", "parent_rt": 4.02}},
    "INSOURCE_FRAGMENTS": {"scope": "species", "level": "info", "source": "insource_candidates",
                           "example": {"n": 2, "ids": [7, 9]}},
    # --- small molecules: candidate formulas, element hints, clusters, dimers and adduct ions
    # (features/small_molecule.py); hints only
    "SM_FORMULA": {"scope": "species", "level": "info", "source": "small_molecule",
                   "example": {"formula": "C17H19ClN2S", "ppm": 0.4, "isotope_match": 0.996,
                               "n_candidates": 67, "others": ["C11H18ClF3N2O3", "C8H21ClFN6PS"],
                               "hints": "Cl×1", "mass": 318.0957, "mass_source": "species"}},
    "SM_NO_FORMULA": {"scope": "species", "level": "info", "source": "small_molecule",
                      "example": {"reason_code": "none_within", "mass": 612.2001,
                                  "tol_ppm": 5.0}},
    "SM_ELEMENT_NOT_SEARCHED": {"scope": "species", "level": "warn", "source": "small_molecule",
                                "example": {"elements": "B×1", "mass": 203.1357}},
    "SM_CLUSTER_MEMBER": {"scope": "species", "level": "info", "source": "small_molecule",
                          "example": {"of": 0}},
    "SM_DIMER": {"scope": "species", "level": "info", "source": "small_molecule",
                 "example": {"of": 2, "form": "[2M+H]+", "ppm": 1.2}},
    "SM_ADDUCT_ION": {"scope": "species", "level": "info", "source": "small_molecule",
                      "example": {"of": 8, "form": "[M+NH4]+", "ppm": 0.3}},
    # --- oligomer series of a polymer among the species (features/polymer.py); read only
    "POLYMER_MEMBER": {"scope": "species", "level": "info", "source": "polymer",
                       "example": {"series": 0, "unit": "EO", "end": "HO–/–H（两端羟基）",
                                   "end_id": "HO/H", "n": 23, "form": "", "form_zh": "",
                                   "composition": None, "units": None}},
    # --- a co-eluting form one dalton heavier in the isotope pattern (deconv/mono.py)
    "ISOTOPE_PLUS1": {"scope": "species", "level": "warn", "source": "isotope_blends",
                      "example": {"share": 0.12, "se": 0.02, "decision": "mono",
                                  "mass": 2193.079}},
    # --- species isobaric with an adduct form (features/isobaric.py)
    "ISOBARIC_SPLIT": {"scope": "species", "level": "warn", "source": "ISOBARIC_FLAG",
                       "example": {"adduct": "+TPAO", "parent_mass": 6812.4, "z": 3.4,
                                   "apex": 12.95, "parent_apex": 12.83, "share_pct": 41.0,
                                   "ratio": 2.3, "template_mass": 6933.6}},
    "FORM_SPLIT": {"scope": "species", "level": "info", "source": "SPLIT_FLAG",
                   "example": {"adduct": "+TPAO", "mass": 6933.6, "rt": 12.95}},
    "FORM_EXPLAINED": {"scope": "species", "level": "info", "source": "EXPLAINED_FLAG",
                       "example": {"adduct": "+Na", "sources": [{"mass": 6798.2, "rt": 12.7}]}},
    "FORM_OF_UNLISTED": {"scope": "species", "level": "warn", "source": "UNLISTED_FLAG",
                         "example": {"adduct": "+2K", "other": "+K", "mass": 6835.1, "rt": 12.9,
                                     "ratio": 1.8}},
    "ISOBARIC_CANDIDATE": {"scope": "species", "level": "warn", "source": "CANDIDATE_FLAG",
                           "example": {"adduct": "+TPAO", "mass": 6933.6, "rt": 12.95,
                                       "percent_run": 0.21, "percent_form": 6, "z": 2.1,
                                       "reasons": ["below 10 % of the form",
                                                   "below 0.5 % of the run"]}},
    "FORM_TRIMMED": {"scope": "species", "level": "info", "source": "TRIM_FLAG",
                     "example": {"adduct": "+Na", "percent": 35, "where": "12.60-12.70 min"}},
    # --- other species flags
    "MASS_TRACE_ONLY": {"scope": "species", "level": "warn", "source": "MASS_TRACE_ONLY_FLAG",
                        "example": {}},
    "LATER_ELUTION": {"scope": "species", "level": "info", "source": "LATER_FLAG",
                      "example": {"items": [{"mass": 6812.6, "rt": 25.4, "percent": 1.3}]}},
    "OTHER_POLARITY": {"scope": "species", "level": "info", "source": "link.py (also seen)",
                       "example": {"polarity": "positive"}},
    "MONO_NOT_READ": {"scope": "species", "level": "info", "source": "MONO_FLAG",
                      "example": {"reason": "the isotopes are not resolved at its charge states",
                                  "reason_code": "unresolved"}},
    "MONO_PIECES": {"scope": "species", "level": "warn", "source": "PIECES_FLAG",
                    "example": {"ppm": 14}},
    "CLASS_AUTO": {"scope": "species", "level": "info", "source": "pipeline.py (class)",
                   "example": {"compound_class": "peptide"}},
    "POSSIBLE_HARMONIC": {"scope": "species", "level": "warn", "source": "refine.py (harmonic)",
                          "example": {}},
    "SATURATION": {"scope": "species", "level": "problem", "source": "saturation.peak_flags",
                   "example": {"peak_id": 2, "start": 12.6, "end": 13.1,
                               "notes": ["flat-topped TIC over 30 % of the peak"]}},
    "UV_PEAK_NOT_COUNTED": {"scope": "species", "level": "info", "source": "purity scope",
                            "example": {"peak_id": 5, "rt": 21.4, "reading": "sample",
                                        "reason": "outside the sample's elution (void, wash or "
                                                  "system peak)"}},
    # read from the run's regions: a ProcessResult's, or a summary dict's "regions" where the
    # caller added them (:func:`region_records`; results.json itself does not hold them)
    "REGION_EDGE": {"scope": "species", "level": "info", "source": "regions",
                    "example": {"edge": "end", "start": 12.1, "end": 12.9}},
    "WINDOW_EDGE": {"scope": "species", "level": "info", "source": "rt_window",
                    "example": {"edge": "start", "bound": 2.0}},
    "LOW_ABUNDANCE": {"scope": "species", "level": "info", "source": "impurity row",
                      "example": {"percent": 0.04, "threshold": LOW_PERCENT}},
    "BELOW_FLOOR": {"scope": "species", "level": "info", "source": "impurity table",
                    "example": {"floor": 0.01}},
    # --- the run
    "RUN_NO_SPECIES": {"scope": "run", "level": "warn", "source": "species", "example": {}},
    "RUN_CHARGE_CHECK": {"scope": "run", "level": "info", "source": "charge_check",
                         "example": {"tested": 7, "tested_by_envelopes": 4, "untested": 0,
                                     "states_confirmed": 47, "states_not_confirmed": 14,
                                     "states_untested": 8, "atypical_envelopes": 2,
                                     "tolerance_ppm": 10.0}},
    "RUN_NO_SECOND": {"scope": "run", "level": "warn", "levels": ["info"],
                      "source": "no_second_charge_state",
                      "example": {"species": 1, "share_pct": 0.0085, "min_mass": 2000.0}},
    "RUN_FORMS_LISTED": {"scope": "run", "level": "info", "source": "adduct_forms",
                         "example": {"n": 17, "fitted": 17, "folded": 0, "marked": 0}},
    "RUN_FORMS_MERGED": {"scope": "run", "level": "info", "source": "adduct_forms",
                         "example": {"n": 17, "set_by": "option"}},
    "RUN_IDENTIFY_ONLY": {"scope": "run", "level": "info", "source": "adduct_forms",
                          "example": {"states": ["+177.16", "+TPAO+177.16"]}},
    "RUN_MASS_TRACE_ONLY": {"scope": "run", "level": "warn", "source": "species flags",
                            "example": {"n": 1, "ids": [12]}},
    "RUN_SATURATION": {"scope": "run", "level": "problem", "source": "saturation",
                       "example": {"n_peaks": 1, "n_frames": 0}},
    "RUN_UNATTRIBUTED": {"scope": "run", "level": "info", "source": "unattributed_adduct_signal",
                         "example": {"n": 3}},
    "RUN_INSOURCE": {"scope": "run", "level": "info", "source": "insource_candidates",
                     "example": {"n": 4, "min_ratio": 5.0}},
    # --- how much of the spectra the reported species explain (features/coverage.py)
    "RUN_COVERAGE": {"scope": "run", "level": "info", "levels": ["warn"],
                     "source": "spectrum_coverage",
                     "example": {"explained_pct": 93.4, "dropped_pct": 2.1, "n_regions": 3,
                                 "worst_rt": 12.84, "worst_unexplained_pct": 14.2,
                                 "n_signals": 12, "threshold": COVERAGE_WARN_PCT}},
    # --- the signal decoy estimate of false species (features/fdr.py; experimental, off by default)
    "RUN_DECOY_FDR": {"scope": "run", "level": "info", "source": "decoy_fdr",
                      "example": {"fdr_estimate": 0.12, "n_species": 25, "n_decoys": 3,
                                  "n_q_below_0_05": 18}},
    # --- the file's MS2 scans linked to the species their isolation window held (features/ms2.py)
    "RUN_SMALL_MOLECULE": {"scope": "run", "level": "info", "source": "small_molecule",
                           "example": {"n_species": 6, "n_with_candidates": 5, "n_dimers": 1,
                                       "n_adduct_ions": 1, "n_members": 3,
                                       "suggested": [{"element": "B", "ids": [4]}]}},
    "RUN_POLYMER": {"scope": "run", "level": "info", "source": "polymer",
                    "example": {"polymer_zh": "聚乙二醇（PEG、聚氧乙烯）", "n_series": 2,
                                "items": [{"id": 0, "unit": "EO", "end": "HO–/–H（两端羟基）",
                                           "end_id": "HO/H", "n_min": 8, "n_max": 36,
                                           "mn": 898.4, "mw": 940.4, "dispersity": 1.047,
                                           "share": 64.1, "form_of": None,
                                           "composition": None},
                                          {"id": 1, "unit": "EO",
                                           "end": "CH3O–/–H（甲氧基聚乙二醇，mPEG）",
                                           "end_id": "MeO/H", "n_min": 7, "n_max": 27,
                                           "mn": 654.3, "mw": 686.7, "dispersity": 1.050,
                                           "share": 24.5, "form_of": None,
                                           "composition": None}]}},
    "RUN_POLYMER_SCAN": {"scope": "run", "level": "warn", "source": "polymer",
                         "example": {"n_series": 1,
                                     "items": [{"id": 0, "unit": "EO", "polymer_zh": "聚乙二醇",
                                                "end": "HO–/–H（两端羟基）", "end_id": "HO/H",
                                                "n_min": 5, "n_max": 14, "mn": 450.3,
                                                "share": 3.2}]}},
    "RUN_POLYMER_END_UNKNOWN": {"scope": "run", "level": "info", "source": "polymer",
                                "example": {"items": [{"id": 2, "unit": "VP", "end_mod": 45.03,
                                                       "n_lengths": 12, "mn": 2311.6}]}},
    "RUN_MS2": {"scope": "run", "level": "info", "source": "ms2",
                "example": {"n_scans": 118, "n_linked": 96, "n_species": 12, "n_unlinked": 20,
                            "n_without_precursor": 2, "activations": "HCD 116、ETD 2"}},
    "RUN_UNREPORTED_SIGNALS": {"scope": "run", "level": "info", "levels": ["warn"],
                               "source": "spectrum_coverage",
                               "example": {"n": 2, "threshold": UNREPORTED_WARN_PCT,
                                           "items": [{"rt": 12.84, "mz": 1132.47, "z": 6,
                                                      "charges": [5, 6, 7], "mass": 6789.4,
                                                      "pct": 1.8, "nearest_id": 3,
                                                      "delta": -6.0}]}},
    "RUN_LOCK_MASS": {"scope": "run", "level": "info", "source": "lock_mass",
                      "example": {"reference_mz": 554.2615, "applied_ppm": -3.2,
                                  "drift_ppm": 1.1, "scans": 40}},
    "RUN_UV_DELAY": {"scope": "run", "level": "info", "source": "purity.scope",
                     "example": {"delay_min": 0.05, "delay_from": "method"}},
    "RUN_UV_SCOPE": {"scope": "run", "level": "info", "source": "purity.scope",
                     "example": {"primary": "sample", "readings": {"all": 92.1, "sample": 94.0,
                                                                   "ms": 95.2}}},
    "RUN_PURITY": {"scope": "run", "level": "info", "source": "purity",
                   "example": {"signal": "UV 260 nm", "main_percent": 92.4,
                               "ms_main_percent": 56.1, "ms_basis": "base form"}},
    "RUN_POTENCY": {"scope": "run", "level": "info", "source": "potency",
                    "example": {"amount": 1.02, "unit": "mg/mL", "percent_of_nominal": 101.5}},
    "RUN_ISOBARIC_SPLIT": {"scope": "run", "level": "info", "source": "isobaric_split",
                           "example": {"on": True, "set_by": "method", "n_split": 1,
                                       "n_candidates": 2, "view": "split"}},
    "RUN_FORM_TRIM": {"scope": "run", "level": "info", "source": "form_trim",
                      "example": {"n_tested": 12, "n_trimmed": 2}},
    "RUN_WINDOW": {"scope": "run", "level": "info", "source": "rt_window",
                   "example": {"start": 2.0, "end": 30.0}},
    "RUN_UV_BLANK": {"scope": "run", "level": "info", "levels": ["warn"], "source": "uv_blank",
                     "example": {"subtracted": False, "reason": "too few baseline segments"}},
    "RUN_POLARITY": {"scope": "run", "level": "info", "source": "polarity",
                     "example": {"untagged": 120, "stated": "negative"}},
    # --- chromatographic peaks (peak tables)
    "PEAK_SOLVENT": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "PEAK_SPLIT": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "PEAK_SKIM_REAR": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "PEAK_SKIM_FRONT": {"scope": "peak", "level": "info", "source": "integrate.py",
                        "example": {}},
    "PEAK_SUM_SLICE": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "PEAK_MANUAL": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "PEAK_SHOULDER": {"scope": "peak", "level": "info", "source": "integrate.py", "example": {}},
    "UV_PEAK_CLASS_CHECK": {"scope": "peak", "level": "warn", "source": "CHECK_FLAG",
                            "example": {}},
    "SATURATION_FLAT_TOP": {"scope": "peak", "level": "problem", "source": "saturation.py",
                            "example": {"percent": 30}},
    "SATURATION_ESI_DROP": {"scope": "peak", "level": "problem", "source": "saturation.py",
                            "example": {"percent": 35}},
    # --- a flag text no rule knows
    "flag": {"scope": "species", "level": "info", "source": "any flag",
             "example": {"text": "some new note"}},
}

#: the order codes are listed in within a level (the order of :data:`CODES`)
_ORDER = {code: i for i, code in enumerate(CODES)}

#: the charge-check reasons under which the decoder's listing counts (the test could not be made)
_GATE_COUNTS = ("centroided scans", "no scans of its polarity", "outside the scan range")


# ------------------------------------------------------------------ building one judgement
def make(code: str, params: dict | None = None, text_en: str | None = None,
         level: str | None = None) -> dict[str, Any]:
    """One judgement: ``code`` with ``params``, its English text (``text_en``, the software's own
    where it wrote one; else rendered) and its Chinese text."""
    from .i18n import zh

    params = _plain(params or {})
    info = CODES.get(code, CODES["flag"])
    return {"code": code, "level": level or info["level"], "params": params,
            "text_en": text_en if text_en is not None else render_en(code, params),
            "text_zh": zh.render(code, params)}


def _plain(value):
    """``value`` with numpy scalars and tuples made plain JSON values (non-finite floats None)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if type(value).__name__ == "bool_":  # numpy's
        return bool(value)
    if isinstance(value, int):
        return int(value)
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(f):
        return None
    if float(f).is_integer() and type(value).__name__.startswith(("int", "uint")):
        return int(f)
    return f


# ------------------------------------------------------------------ flags
def _items(text: str, pattern: str) -> list[dict]:
    out = []
    for m in re.finditer(pattern, text):
        d = {k: v for k, v in m.groupdict().items() if v is not None}
        for key in ("mass", "rt", "percent"):
            if key in d:
                d[key] = float(d[key])
        out.append(d)
    return out


_FORM_ITEM = r"(?P<adduct>[^\s,()]+) \((?P<mass>-?\d+(?:\.\d+)?) Da(?:, (?P<extra>[^)]*))?\)"
_KEPT_ITEM = r"(?P<adduct>[^\s,()]+) \((?P<why>contested|ambiguous)\)"
_LATER_ITEM = (r"(?P<mass>\d+(?:\.\d+)?) Da at (?P<rt>-?\d+(?:\.\d+)?) min "
               r"\((?P<percent>\d+(?:\.\d+)?) %\)")
_SOURCE_ITEM = r"(?P<mass>\d+(?:\.\d+)?) Da at (?P<rt>-?\d+(?:\.\d+)?) min"

# the reasons the merged-amount guards record for a form they leave out
# (:func:`lcmsdeconv.features.annotate.form_accounts`)
_LADDER_RATIO = re.compile(r"beyond its ladder \((?P<adduct>\S+) (?P<ratio>[\d.]+(?:e[+-]?\d+)?|inf)"
                           r" x what (?P<steps>.+) predict\)")
_LADDER_MISSING = re.compile(r"beyond its ladder \((?P<adduct>\S+) without a (?P<missing>\S+) "
                             r"column\)")
_ON_ENVELOPE = re.compile(r"on the envelope of (?P<id>-?\d+) \((?P<mass>-?[\d.]+) Da, "
                          r"(?P<sigmas>[\d.]+) envelope sigmas\)")
_AMBIGUOUS_FORM = re.compile(r"(?P<adduct>\S+) form or (?P<mod>.+?) impurity"
                             r"(?P<off> read one isotope off)?")


def kept_out_reason(text: str) -> dict[str, Any]:
    """Why the merged-amount guards leave an adduct form out of its species' merged amount, read
    from the reason the result records (``adduct_forms.forms[].kept_out``, or the species'
    ``kept_out``): "contested: beyond its ladder (+2Na 32.9 x what +Na predict)", "contested:
    beyond its ladder (+2Na+K without a +K column)", "contested: on the envelope of 4 (25427.85
    Da, 2.5 envelope sigmas)" or "ambiguous: +NH4 form or oxidation impurity read one isotope
    off". Returns ``{"kind", "reason"}`` and the numbers: ``kind`` "ladder" (``ratio``: the form's
    amount over what independent attachment of the species' own single adduct steps predicts,
    with ``steps``; or ``missing``: the single step that has no column), "envelope"
    (``other_id``, ``other_mass``, ``sigmas``: the stronger co-eluting species on whose envelope
    the form sits), "ambiguous" (``modification``, ``read_off``) or "" where the text has none of
    these forms; ``reason`` is the text after its "contested: " / "ambiguous: "."""
    text = str(text or "")
    why, _, rest = text.partition(": ")
    if why not in ("contested", "ambiguous"):
        why, rest = "", text
    out: dict[str, Any] = {"kind": "", "reason": rest}
    m = _LADDER_RATIO.fullmatch(rest)
    if m:
        return out | {"kind": "ladder", "ratio": float(m["ratio"]),
                      "steps": [x.strip() for x in m["steps"].split(" and ") if x.strip()]}
    m = _LADDER_MISSING.fullmatch(rest)
    if m:
        return out | {"kind": "ladder", "missing": m["missing"]}
    m = _ON_ENVELOPE.fullmatch(rest)
    if m:
        return out | {"kind": "envelope", "other_id": int(m["id"]),
                      "other_mass": float(m["mass"]), "sigmas": float(m["sigmas"])}
    m = _AMBIGUOUS_FORM.fullmatch(rest)
    if m:
        return out | {"kind": "ambiguous", "modification": m["mod"],
                      "read_off": bool(m["off"])}
    return out


@lru_cache(maxsize=1)
def _constants() -> dict[str, str]:
    """The flag texts the processing writes, from the modules that write them."""
    from .core.model import ADDUCT_BOUND_FLAG, SHARED_ADDUCTS_FLAG
    from .deconv.mono import PIECES_FLAG
    from .features.annotate import ADDUCT_FORMS_FLAG, KEPT_OUT_FLAG
    from .features.charge_check import ATYPICAL_FLAG, NO_SECOND_FLAG
    from .features.identify import READ_OFF_FLAG
    from .features.isobaric import (
        CANDIDATE_FLAG,
        EXPLAINED_FLAG,
        ISOBARIC_FLAG,
        SPLIT_FLAG,
        TRIM_FLAG,
        UNLISTED_FLAG,
    )
    from .features.link import FOLD_FLAG, LATER_FLAG, READ_OFF_FORMS_FLAG
    from .features.regions import MASS_TRACE_ONLY_FLAG
    from .process import MONO_FLAG
    from .quant.purity import CHECK_FLAG

    return {"ADDUCT_BOUND_FLAG": ADDUCT_BOUND_FLAG, "SHARED_ADDUCTS_FLAG": SHARED_ADDUCTS_FLAG,
            "PIECES_FLAG": PIECES_FLAG, "ADDUCT_FORMS_FLAG": ADDUCT_FORMS_FLAG,
            "KEPT_OUT_FLAG": KEPT_OUT_FLAG, "ATYPICAL_FLAG": ATYPICAL_FLAG,
            "NO_SECOND_FLAG": NO_SECOND_FLAG, "READ_OFF_FLAG": READ_OFF_FLAG,
            "CANDIDATE_FLAG": CANDIDATE_FLAG, "EXPLAINED_FLAG": EXPLAINED_FLAG,
            "ISOBARIC_FLAG": ISOBARIC_FLAG, "SPLIT_FLAG": SPLIT_FLAG, "TRIM_FLAG": TRIM_FLAG,
            "UNLISTED_FLAG": UNLISTED_FLAG, "FOLD_FLAG": FOLD_FLAG, "LATER_FLAG": LATER_FLAG,
            "READ_OFF_FORMS_FLAG": READ_OFF_FORMS_FLAG,
            "MASS_TRACE_ONLY_FLAG": MASS_TRACE_ONLY_FLAG, "MONO_FLAG": MONO_FLAG,
            "CHECK_FLAG": CHECK_FLAG}


#: monoisotopic reading's reasons (:func:`lcmsdeconv.deconv.mono.reason_text`), by code
MONO_REASON_CODES = ("unresolved", "no_signal", "share", "weak", "one_state", "ambiguous",
                     "overlap", "disagree", "absent", "ratio", "below", "pieces_disagree",
                     "offset", "below2", "incoherent", "resolution", "inconsistent",
                     "form_coincides", "isotope_family", "isotopologue", "not_read", "split")


@lru_cache(maxsize=1)
def _mono_reasons() -> dict[str, str]:
    from .deconv.mono import reason_text

    return {reason_text(code): code for code in MONO_REASON_CODES}


def mono_reason_code(text: str) -> str:
    """The code of a monoisotopic reading's reason text (``mass_mono_reason``); "" where none
    matches."""
    return _mono_reasons().get(text or "", "")


_FIXED_PEAK_FLAGS = {"solvent": "PEAK_SOLVENT", "split": "PEAK_SPLIT",
                     "tangent skim (rear)": "PEAK_SKIM_REAR",
                     "tangent skim (front)": "PEAK_SKIM_FRONT",
                     "peak sum slice": "PEAK_SUM_SLICE", "manual": "PEAK_MANUAL",
                     "shoulder": "PEAK_SHOULDER"}


def flag_judgement(flag: str, record: dict | None = None) -> dict[str, Any]:
    """The judgement of one flag text the processing wrote (species, component or peak flags);
    code ``flag`` with the text where no rule knows it. ``record``: the species' ``charge_check``
    record, which details an atypical envelope."""
    code, params = classify_flag(flag, record)
    return make(code, params, text_en=flag)


def classify_flag(flag: str, record: dict | None = None) -> tuple[str, dict]:
    """(code, params) of one flag text (see :func:`flag_judgement`)."""
    c = _constants()
    f = str(flag)
    if f == c["NO_SECOND_FLAG"]:
        return "NO_SECOND_CHARGE_STATE", {}
    if f == c["ATYPICAL_FLAG"]:
        return "ATYPICAL_ENVELOPE", atypical_detail(record)
    if f == "one charge state: charge read from isotope spacing":
        return "ONE_STATE_ISOTOPE_CHARGE", {}
    if f == c["SHARED_ADDUCTS_FLAG"]:
        return "SHARED_ADDUCTS_OUT", {}
    if f.startswith(c["ADDUCT_BOUND_FLAG"]):
        m = re.fullmatch(re.escape(c["ADDUCT_BOUND_FLAG"])
                         + r": (?P<adduct>\S+) of (?P<mass>\d+(?:\.\d+)?) Da", f)
        if m:
            return "ADDUCT_BOUND_RECEIVED", {"adduct": m["adduct"], "mass": float(m["mass"])}
        return "ADDUCT_BOUND", {}
    if f == c["MASS_TRACE_ONLY_FLAG"]:
        return "MASS_TRACE_ONLY", {}
    m = re.fullmatch(r"also seen in (?P<pol>positive|negative) mode", f)
    if m:
        return "OTHER_POLARITY", {"polarity": m["pol"]}
    if f.startswith("ambiguous: "):
        m = re.fullmatch(r"ambiguous: (?P<adduct>\S+) form of (?P<pm>\d+(?:\.\d+)?) Da"
                         r"(?P<off> read one isotope off, or its | or )(?P<mod>.+) impurity", f)
        if m:
            return "FORM_AMBIGUOUS", {"adduct": m["adduct"], "parent_mass": float(m["pm"]),
                                      "read_off": "isotope" in m["off"], "modification": m["mod"]}
    m = re.fullmatch(r"at the (?P<adduct>\S+) position of (?P<pm>\d+(?:\.\d+)?) Da "
                     r"\((?P<share>\d+(?:\.\d+)?) of its base form(?:, counting the parent's "
                     r"(?P<cols>.+) beyond its ladder)?\): too strong for an adduct form", f)
    if m:
        return "FORM_TOO_STRONG", {"adduct": m["adduct"], "parent_mass": float(m["pm"]),
                                   "share": float(m["share"]), "columns": m["cols"] or ""}
    if f.startswith(c["READ_OFF_FLAG"]):
        m = re.search(r"\((?P<off>[-+]\d+(?:\.\d+)? Da)\)", f)
        return "FORM_READ_OFF", {"offset": m["off"] if m else ""}
    for key, code, pattern in (("FOLD_FLAG", "FORMS_FOLDED", _FORM_ITEM),
                               ("READ_OFF_FORMS_FLAG", "FORMS_READ_OFF", _FORM_ITEM),
                               ("ADDUCT_FORMS_FLAG", "FORMS_LISTED", _FORM_ITEM),
                               ("KEPT_OUT_FLAG", "FORMS_KEPT_OUT", _KEPT_ITEM),
                               ("LATER_FLAG", "LATER_ELUTION", _LATER_ITEM)):
        if f.startswith(c[key]):
            rest = f[len(c[key]):]
            return code, {"items": _items(rest, pattern), "text": rest}
    if f.startswith(c["ISOBARIC_FLAG"]):
        m = re.match(re.escape(c["ISOBARIC_FLAG"])
                     + r"the (?P<adduct>\S+) form of (?P<pm>\d+(?:\.\d+)?) Da: split from it by "
                     r"its elution profile \(z (?P<z>-?\d+(?:\.\d+)?), apex (?P<apex>-?[\d.]+) "
                     r"min, parent (?P<papex>-?[\d.]+) min, (?P<share>\d+(?:\.\d+)?) % of the "
                     r"form, (?P<ratio>[\d.]+) x what its share of the parent predicts; template"
                     r" mass (?P<tm>[\d.]+) Da\)(?:; (?P<dec>.*))?$", f)
        if m:
            return "ISOBARIC_SPLIT", {
                "adduct": m["adduct"], "parent_mass": float(m["pm"]), "z": float(m["z"]),
                "apex": float(m["apex"]), "parent_apex": float(m["papex"]),
                "share_pct": float(m["share"]), "ratio": float(m["ratio"]),
                "template_mass": float(m["tm"]), "decoder": m["dec"] or ""}
        return "ISOBARIC_SPLIT", {"text": f[len(c["ISOBARIC_FLAG"]):]}
    if f.startswith(c["SPLIT_FLAG"]):
        m = re.fullmatch(re.escape(c["SPLIT_FLAG"]) + r"(?:(?P<adduct>\S+) -> )?"
                         r"(?P<mass>\d+(?:\.\d+)?) Da at (?P<rt>-?[\d.]+) min", f)
        if m:
            return "FORM_SPLIT", {"adduct": m["adduct"] or "", "mass": float(m["mass"]),
                                  "rt": float(m["rt"])}
        return "FORM_SPLIT", {"text": f[len(c["SPLIT_FLAG"]):]}
    if f.startswith(c["EXPLAINED_FLAG"]):
        rest = f[len(c["EXPLAINED_FLAG"]):]
        m = re.match(r"(?P<adduct>\S+) \((?P<src>.*)\)$", rest)
        return "FORM_EXPLAINED", {"adduct": m["adduct"] if m else "",
                                  "sources": _items(m["src"] if m else rest, _SOURCE_ITEM)}
    if f.startswith(c["UNLISTED_FLAG"]):
        m = re.fullmatch(re.escape(c["UNLISTED_FLAG"])
                         + r"(?P<adduct>\S+) holds the (?P<other>\S+) form of a species at "
                         r"(?P<mass>\d+(?:\.\d+)?) Da \((?P<rt>-?[\d.]+) min, (?P<ratio>[\d.]+) "
                         r"times as tall\), not reported", f)
        if m:
            return "FORM_OF_UNLISTED", {"adduct": m["adduct"], "other": m["other"],
                                        "mass": float(m["mass"]), "rt": float(m["rt"]),
                                        "ratio": float(m["ratio"])}
        return "FORM_OF_UNLISTED", {"text": f[len(c["UNLISTED_FLAG"]):]}
    if f.startswith(c["CANDIDATE_FLAG"]):
        m = re.fullmatch(re.escape(c["CANDIDATE_FLAG"])
                         + r"(?P<adduct>\S+) form at (?P<mass>\d+(?:\.\d+)?) Da, (?P<rt>-?[\d.]+)"
                         r" min \(candidate: (?P<pr>[\d.]+) % of the run, (?P<pf>[\d.]+) % of the"
                         r" form, z (?P<z>-?[\d.]+); (?P<why>.*)\)", f)
        if m:
            return "ISOBARIC_CANDIDATE", {
                "adduct": m["adduct"], "mass": float(m["mass"]), "rt": float(m["rt"]),
                "percent_run": float(m["pr"]), "percent_form": float(m["pf"]),
                "z": float(m["z"]), "reasons": [x for x in m["why"].split("; ") if x]}
        return "ISOBARIC_CANDIDATE", {"text": f[len(c["CANDIDATE_FLAG"]):]}
    if f.startswith(c["TRIM_FLAG"]):
        m = re.fullmatch(re.escape(c["TRIM_FLAG"]) + r"(?P<adduct>\S+), (?P<pct>\d+(?:\.\d+)?) "
                         r"% of it \((?P<where>.*)\)", f)
        if m:
            return "FORM_TRIMMED", {"adduct": m["adduct"], "percent": float(m["pct"]),
                                    "where": m["where"]}
        return "FORM_TRIMMED", {"text": f[len(c["TRIM_FLAG"]):]}
    if f.startswith(c["MONO_FLAG"]):
        reason = f[len(c["MONO_FLAG"]):]
        return "MONO_NOT_READ", {"reason": reason, "reason_code": mono_reason_code(reason)}
    pieces = c["PIECES_FLAG"].split("{")[0]
    if f.startswith(pieces):
        m = re.search(r"(?P<ppm>\d+(?:\.\d+)?) ppm apart", f)
        return "MONO_PIECES", {"ppm": float(m["ppm"]) if m else None}
    if f == c["CHECK_FLAG"]:
        return "UV_PEAK_CLASS_CHECK", {}
    m = re.fullmatch(r"compound class (?P<cls>\S+) chosen automatically", f)
    if m:
        return "CLASS_AUTO", {"compound_class": m["cls"]}
    if f == "possible_harmonic":
        return "POSSIBLE_HARMONIC", {}
    m = re.fullmatch(r"adduct (?P<adduct>\S+) within (?P<tol>[\d.]+) Da of (?P<mod>.+)", f)
    if m:
        return "ADDUCT_NEAR_MODIFICATION", {"adduct": m["adduct"], "tolerance": float(m["tol"]),
                                            "modification": m["mod"]}
    if f in _FIXED_PEAK_FLAGS:
        return _FIXED_PEAK_FLAGS[f], {}
    m = re.fullmatch(r"flat-topped TIC over (?P<pct>\d+(?:\.\d+)?) % of the peak", f)
    if m:
        return "SATURATION_FLAT_TOP", {"percent": float(m["pct"])}
    m = re.fullmatch(r"MS response (?P<pct>\d+(?:\.\d+)?) % lower at the apex than on the flanks "
                     r"relative to UV \(ESI saturation\)", f)
    if m:
        return "SATURATION_ESI_DROP", {"percent": float(m["pct"])}
    return "flag", {"text": f}


def atypical_detail(record: dict | None) -> dict:
    """What made a species' reference envelope atypical, from its ``charge_check`` record:
    ``detail`` "tops" (two tops or more), "off_comb" (peaks off its comb), "theory_heights"
    (heights unlike the class's pattern), "theory_envelope" (the envelope unlike the theoretical
    one) or "" where the record does not say."""
    if not record or record.get("status") != "tested":
        return {"detail": ""}
    from .features.charge_check import ENVELOPES, PURITY_MIN, THEORY_MIN

    if record.get("method") == ENVELOPES:
        return {"detail": "theory_envelope"}
    tops = int(record.get("envelope_tops") or 1)
    if tops >= 2:
        return {"detail": "tops", "tops": tops}
    if float(record.get("template_purity", 1.0) or 0.0) < PURITY_MIN:
        return {"detail": "off_comb", "purity": record.get("template_purity")}
    theory = record.get("reference_theory")
    if isinstance(theory, (int, float)) and theory < THEORY_MIN:
        return {"detail": "theory_heights", "r": float(theory)}
    return {"detail": ""}


# ------------------------------------------------------------------ reading a result
class _Result:
    """A processing result read the same way whether it is a ProcessResult or its summary."""

    def __init__(self, result):
        self.obj = result
        self.is_dict = isinstance(result, dict)

    def get(self, name: str, default=None):
        if self.obj is None:
            return default
        if self.is_dict:
            return self.obj.get(name, default)
        return getattr(self.obj, name, default)

    def impurities(self) -> list[dict]:
        return list(self.get("impurities") or [])

    def row(self, sid) -> dict | None:
        for r in self.impurities():
            if r.get("id") == sid:
                return r
        return None

    def species(self) -> list:
        return list(self.get("species") or [])

    def species_by_id(self, sid):
        for s in self.species():
            if _sget(s, "id") == sid:
                return s
        return None

    def merged(self) -> bool:
        if self.is_dict:
            block = self.obj.get("adduct_forms")
            return bool(block.get("merged")) if isinstance(block, dict) else False
        return bool(getattr(self.obj, "adduct_forms_merged", False))

    def forms(self) -> list[dict]:
        forms = self.get("adduct_forms")
        if isinstance(forms, dict):
            return list(forms.get("forms") or [])
        return list(forms or [])

    def merge_set_by(self) -> str:
        if self.is_dict:
            block = self.obj.get("adduct_forms")
            return block.get("set_by", "method") if isinstance(block, dict) else "method"
        return getattr(self.obj, "adduct_forms_merge_from", "method")

    def identify_only_active(self) -> list[str]:
        if self.is_dict:
            block = self.obj.get("adduct_forms")
            return list(block.get("identify_only_active") or []) if isinstance(block, dict) else []
        return list(getattr(self.obj, "identify_only_active", []) or [])

    def saturation(self) -> dict | None:
        sat = self.get("saturation")
        if sat is None:
            return None
        return sat if isinstance(sat, dict) else sat.to_dict()

    def peak_tables(self) -> dict[str, list[dict]]:
        tabs = self.get("peak_tables") or {}
        out = {}
        for name, tab in tabs.items():
            peaks = tab if isinstance(tab, list) else getattr(tab, "peaks", [])
            out[name] = [p if isinstance(p, dict) else p.to_dict() for p in peaks]
        return out

    def setting(self, section: str, key: str, default):
        method = None if self.is_dict else getattr(self.obj, "method", None)
        if method is not None:
            return getattr(getattr(method, section, None), key, default)
        settings = ((self.get("software") or {}).get("settings") or {})
        return settings.get(key, default)


def _sget(s, name: str, default=None):
    if isinstance(s, dict):
        return s.get(name, default)
    return getattr(s, name, default)


def _species_dict(species) -> dict:
    """A species as a results.json dict (the object's ``to_dict``) with the record of its region
    kept where the object has one."""
    if isinstance(species, dict):
        return species
    d = species.to_dict()
    d["_object"] = species
    return d


def _charges(d: dict) -> dict[int, float]:
    out = {}
    for z, v in (d.get("charges") or {}).items():
        try:
            out[int(z)] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def _states(record: dict | None) -> dict[int, dict]:
    if not record:
        return {}
    return {int(z): st for z, st in (record.get("states") or {}).items()}


def _confirmed_count(d: dict, record: dict | None) -> int:
    """How many charge states of the species are confirmed as its own (as
    :func:`lcmsdeconv.features.charge_check.confirmed_states` counts them)."""
    if record and record.get("status") == "tested":
        return 1 + sum(1 for st in _states(record).values() if st.get("status") == "confirmed")
    if record and record.get("reason") == "one charge state":
        return 1
    if record and record.get("reason") not in _GATE_COUNTS:
        return 0
    return len(d.get("charges_confirmed") or [])


# ------------------------------------------------------------------ species
def species_judgements(species, result=None) -> list[dict[str, Any]]:
    """The judgements on one species: ``species`` a :class:`~lcmsdeconv.core.model.Species` or
    its results.json dict, ``result`` the run's :class:`~lcmsdeconv.process.ProcessResult` or
    summary dict (without it, only what the species itself holds is read). Most severe first.

    The object and the dict forms give the same judgements, except ``REGION_EDGE``: the regions
    are on the ProcessResult only, so a summary dict gives it only where the caller added the
    run's :func:`region_records` as its ``"regions"``."""
    d = _species_dict(species)
    res = _Result(result)
    sid = d.get("id")
    record = d.get("charge_check")
    out: list[dict] = []
    flags = list(d.get("flags") or [])

    # what the species is, next to the main species
    out += _annotation_judgements(d, res)

    # charge states
    out += _charge_judgements(d, record)

    # every flag the processing wrote
    for f in flags:
        code, params = classify_flag(f, record)
        if code == "NO_SECOND_CHARGE_STATE":
            params = {"confirmed": _confirmed_count(d, record),
                      "min_mass": float(res.setting("deconvolution", "second_charge_state_min_mass",
                                                    2000.0) or 0.0)}
        elif code == "FORMS_KEPT_OUT":
            reasons = _kept_out_reasons(d, res)
            params = dict(params, items=[
                dict(reasons.get((i.get("adduct"), i.get("why")), {}), **i)
                for i in params.get("items") or []])
        out.append(make(code, params, text_en=f))

    # large mass spread between the charge states
    spread = d.get("mass_spread_ppm")
    if isinstance(spread, (int, float)) and math.isfinite(spread) and spread >= SPREAD_NOTE_PPM:
        out.append(make("MASS_SPREAD", {"ppm": round(float(spread), 1)},
                        level="warn" if spread >= SPREAD_WARN_PPM else "info"))

    row = res.row(sid) if result is not None else None
    if result is not None:
        # amounts: forms listed, not merged; low abundance; below the table's floor
        if row is not None:
            n_forms = int(row.get("n_adduct_forms") or 0)
            if n_forms and not res.merged():
                out.append(make("FORMS_NOT_MERGED", {
                    "n_forms": n_forms, "percent_base": row.get("percent_base"),
                    "percent_merged": row.get("percent_merged")}))
            pct = row.get("percent_base", row.get("percent"))
            if isinstance(pct, (int, float)) and pct < LOW_PERCENT:
                out.append(make("LOW_ABUNDANCE", {"percent": float(pct),
                                                  "threshold": LOW_PERCENT}))
        elif d.get("adduct_form_of") is None and res.impurities():
            out.append(make("BELOW_FLOOR", {"floor": float(res.setting(
                "quant", "impurity_floor_pct", 0.01) or 0.0)}))
        out += _saturation_judgements(d, res)
        for rec in res.get("unattributed_adduct_signal") or []:
            if rec.get("id") == sid:
                out.append(make("UNATTRIBUTED_ADDUCT", {
                    "adduct": rec.get("adduct"), "share": rec.get("share"),
                    "charges": [st.get("z") for st in rec.get("states") or []]}))
        out += _uv_scope_judgements(d, res)
        out += _edge_judgements(d, res)
        out += _insource_judgements(sid, res)
        out += _small_molecule_judgements(sid, res)
        out += _polymer_judgements(sid, res)
        for rec in res.get("isotope_blends") or []:
            if rec.get("id") == sid:
                out.append(make("ISOTOPE_PLUS1", {
                    "share": rec.get("share"), "se": rec.get("se"),
                    "decision": rec.get("decision"),
                    "mass": rec.get("mass_mono") or rec.get("mass_read")}))
    return sort_judgements(out)


def _insource_candidates(res: _Result) -> list[dict]:
    block = res.get("insource_candidates")
    return list(block.get("candidates") or []) if isinstance(block, dict) else []


def _insource_judgements(sid, res: _Result) -> list[dict]:
    """The species as a candidate in-source fragment of a stronger co-eluting species, and as
    the parent of such candidates (results.json ``insource_candidates``)."""
    out = []
    recs = _insource_candidates(res)
    for rec in recs:
        if rec.get("id") == sid:
            out.append(make("INSOURCE_CANDIDATE", {k: rec.get(k) for k in (
                "parent", "parent_mass", "delta", "ratio", "profile_r", "loss", "mass_kind",
                "parent_rt")}))
    kids = [rec.get("id") for rec in recs if rec.get("parent") == sid]
    if kids:
        out.append(make("INSOURCE_FRAGMENTS", {"n": len(kids), "ids": kids}))
    return out


def _hint_text(hints) -> str:
    return "、".join(f"{h.get('element')}×{h.get('count')}" for h in hints or [])


def _small_molecule_judgements(sid, res: _Result) -> list[dict]:
    """The species' candidate formulas, the elements its isotope pattern points to, and its
    marks as an isotope-cluster member, a dimer or an adduct ion (results.json
    ``small_molecule``)."""
    block = res.get("small_molecule")
    if not isinstance(block, dict):
        return []
    out = []
    leader = (block.get("cluster_members") or {}).get(str(sid))
    if leader is not None:
        out.append(make("SM_CLUSTER_MEMBER", {"of": leader}))
    for e in block.get("species") or []:
        if e.get("id") != sid:
            continue
        cands = e.get("candidates") or []
        if cands:
            best = cands[0]
            out.append(make("SM_FORMULA", {
                "formula": best.get("formula"), "ppm": best.get("ppm"),
                "isotope_match": best.get("isotope_match"), "n_candidates": e.get("n_candidates"),
                "others": [c.get("formula") or "" for c in cands[1:3]],
                "hints": _hint_text(e.get("hints")), "mass": e.get("mass_mono"),
                "mass_source": e.get("mass_source")}))
        elif e.get("reason_code") in ("none_within", "low_resolution", "too_many"):
            out.append(make("SM_NO_FORMULA", {"reason_code": e.get("reason_code"),
                                              "mass": e.get("mass_mono"),
                                              "tol_ppm": block.get("tol_ppm")}))
        missing = [h for h in e.get("hints") or [] if h.get("element") in
                   (e.get("not_searched") or [])]
        if missing:
            out.append(make("SM_ELEMENT_NOT_SEARCHED", {"elements": _hint_text(missing),
                                                        "mass": e.get("mass_mono")}))
        for key, code in (("dimer_of", "SM_DIMER"), ("adduct_of", "SM_ADDUCT_ION")):
            rel = e.get(key)
            if rel:
                out.append(make(code, {"of": rel.get("id"), "form": rel.get("form"),
                                       "ppm": rel.get("ppm")}))
    return out


def _polymer_item(s: dict) -> dict:
    eg = s.get("end_group") or {}
    return {"id": s.get("id"), "unit": s.get("unit"), "end": eg.get("name_zh"),
            "end_id": eg.get("formula") if eg.get("polymer") is None else eg.get("id"),
            "n_min": s.get("n_min"), "n_max": s.get("n_max"), "mn": s.get("mn"),
            "mw": s.get("mw"), "dispersity": s.get("dispersity"), "share": s.get("share_pct"),
            "form_of": s.get("form_of"), "composition": s.get("mean_composition")}


def _polymer_run_judgements(res: _Result) -> list[dict]:
    """The polymer series found (results.json ``polymer``): those of the polymer named, or
    those the scan of the common units found (a warning: an excipient or a contamination), and
    the series whose end group matches none."""
    block = res.get("polymer")
    if not isinstance(block, dict) or not block.get("series"):
        return []
    series = block["series"]
    known = [s for s in series if s.get("end_group")]
    out = []
    if block.get("scan"):
        from .chem.polymer_library import POLYMERS

        items = []
        for s in known[:5]:
            pid = (s.get("end_group") or {}).get("polymer")
            items.append({k: v for k, v in _polymer_item(s).items()
                          if k in ("id", "unit", "end", "end_id", "n_min", "n_max", "mn",
                                   "share")}
                         | {"polymer_zh": POLYMERS[pid].name_zh if pid in POLYMERS else ""})
        if items:
            out.append(make("RUN_POLYMER_SCAN", {"n_series": len(known), "items": items}))
    elif known:
        out.append(make("RUN_POLYMER", {"polymer_zh": block.get("polymer_zh") or "",
                                        "n_series": len(known),
                                        "items": [_polymer_item(s) for s in known[:6]]}))
    unknown = [s for s in series if not s.get("end_group")]
    if unknown:
        out.append(make("RUN_POLYMER_END_UNKNOWN", {"items": [
            {"id": s.get("id"), "unit": s.get("unit"), "end_mod": s.get("end_mass_mod_unit"),
             "n_lengths": s.get("n_lengths"), "mn": s.get("mn")} for s in unknown[:6]]}))
    return out


def _polymer_judgements(sid, res: _Result) -> list[dict]:
    """The species as an oligomer of a polymer series (results.json ``polymer``)."""
    block = res.get("polymer")
    if not isinstance(block, dict):
        return []
    for s in block.get("series") or []:
        for r in s.get("members") or []:
            if sid not in (r.get("species") or []):
                continue
            eg = s.get("end_group") or {}
            return [make("POLYMER_MEMBER", {
                "series": s.get("id"), "unit": s.get("unit"), "end": eg.get("name_zh"),
                "end_id": eg.get("formula") if eg.get("polymer") is None else eg.get("id"),
                "n": r.get("n"), "form": s.get("ion_form") or "",
                "form_zh": s.get("ion_form_zh") or "", "composition": r.get("composition"),
                "units": s.get("units")})]
    return []


def _kept_out_reasons(d: dict, res: _Result) -> dict[tuple[str, str], dict]:
    """The recorded reason of each adduct form the species' merged amount leaves out, by
    (adduct, "contested" | "ambiguous") (:func:`kept_out_reason`; the first where a form is
    recorded more than once): from the run's form records where the result is given, else from
    the species' own ``kept_out``."""
    sid = d.get("id")
    texts = [(f.get("adduct"), f.get("kept_out")) for f in res.forms()
             if f.get("parent") == sid and f.get("kept_out")]
    if not texts:
        obj = d.get("_object")
        kept = d.get("kept_out") or (getattr(obj, "kept_out", None) if obj is not None else None)
        for key, text in (kept or {}).items():
            parts = str(key).split()  # "<how> <adduct>[ <id>]"
            if len(parts) >= 2 and text:
                texts.append((parts[1], text))
    out: dict[tuple[str, str], dict] = {}
    for adduct, text in texts:
        why = str(text).partition(":")[0]
        out.setdefault((str(adduct), why), kept_out_reason(text))
    return out


def _annotation_judgements(d: dict, res: _Result) -> list[dict]:
    out = []
    notes = list(d.get("annotations") or [])
    i = 0
    while i < len(notes):
        a = notes[i]
        if a == "main component":
            out.append(make("MAIN_COMPONENT", {}, text_en=a))
            i += 1
            continue
        m = re.fullmatch(r"(?P<delta>[-+]\d+(?:\.\d+)?) Da vs main(?P<mono> \(monoisotopic\))?", a)
        if m:
            delta, mono = float(m["delta"]), bool(m["mono"])
            nxt = notes[i + 1] if i + 1 < len(notes) else None
            if nxt == "dimer of main":
                out.append(make("DIMER_OF_MAIN", {"delta": delta, "mono": mono},
                                text_en=f"{a}; {nxt}"))
                i += 2
                continue
            if nxt is not None and not nxt.startswith("adduct form of ") and not re.fullmatch(
                    r"[-+]\d+(?:\.\d+)? Da vs main.*", nxt) and nxt != "main component":
                out.append(make("DELTA_NAMED", {"delta": delta, "mono": mono,
                                                "names": nxt.split(" or ")},
                                text_en=f"{a}: {nxt}"))
                i += 2
                continue
            if d.get("adduct_form_of") is None:
                out.append(make("DELTA_UNKNOWN", {"delta": delta, "mono": mono}, text_en=a))
            i += 1
            continue
        if a.startswith("adduct form of "):
            i += 1
            continue  # the ADDUCT_FORM_OF judgement below says it
        out.append(make("flag", {"text": a}, text_en=a))
        i += 1
    parent = d.get("adduct_form_of")
    if parent is not None:
        p = res.species_by_id(parent)
        text = next((a for a in notes if a.startswith("adduct form of ")), None)
        out.append(make("ADDUCT_FORM_OF", {
            "parent_id": parent, "parent_name": _sget(p, "name", "") if p is not None else "",
            "parent_mass": _sget(p, "mass") if p is not None else None,
            "adduct": d.get("adduct_form") or ""}, text_en=text))
    return out


def _charge_judgements(d: dict, record: dict | None) -> list[dict]:
    out = []
    charges = _charges(d)
    total = sum(v for v in charges.values() if v > 0)
    states = _states(record)
    if record and record.get("status") == "tested":
        confirmed = sorted(z for z, st in states.items() if st.get("status") == "confirmed")
        targeted = sorted(z for z, st in states.items() if st.get("by") == "targeted search")
        out.append(make("CHARGES_CONFIRMED", {
            "method": record.get("method", ""), "reference_charge": record.get("reference_charge"),
            "confirmed": confirmed, "targeted": targeted}))
        untested = [{"z": z, "reason": st.get("reason", "")} for z, st in sorted(states.items())
                    if st.get("status") == "untested"]
        if untested:
            out.append(make("CHARGE_UNTESTED", {"states": untested}))
    elif record and record.get("status") == "untested":
        out.append(make("CHARGE_CHECK_NOT_MADE", {"reason": record.get("reason", "")}))
    unconfirmed = [int(z) for z in d.get("charges_unconfirmed") or []]
    if unconfirmed:
        rows = []
        for z in unconfirmed:
            st = states.get(z) or {}
            rows.append({"z": z, "status": st.get("status") or "", "reason": st.get("reason") or "",
                         "share_pct": round(100.0 * charges.get(z, 0.0) / total, 2)
                         if total > 0 else 0.0})
        share = d.get("unconfirmed_charge_share")
        share_pct = (100.0 * float(share) if isinstance(share, (int, float))
                     else sum(r["share_pct"] for r in rows))
        level = ("problem" if share_pct >= UNCONFIRMED_PROBLEM_PCT
                 else "warn" if share_pct >= UNCONFIRMED_WARN_PCT else "info")
        out.append(make("CHARGE_UNCONFIRMED", {"charges": unconfirmed,
                                               "share_pct": round(share_pct, 2),
                                               "states": rows}, level=level))
    return out


def _saturation_judgements(d: dict, res: _Result) -> list[dict]:
    sat = res.saturation()
    flags = (sat or {}).get("peak_flags") or {}
    rt = d.get("rt_apex")
    if not flags or not isinstance(rt, (int, float)):
        return []
    tables = res.peak_tables()
    tic = next((k for k in tables if str(k).startswith("TIC")), None)
    if tic is None:
        return []
    out = []
    for p in tables[tic]:
        notes = flags.get(p.get("id"), flags.get(str(p.get("id"))))
        if notes and p.get("start", math.inf) <= rt <= p.get("end", -math.inf):
            out.append(make("SATURATION", {"peak_id": p.get("id"), "start": p.get("start"),
                                           "end": p.get("end"), "notes": list(notes)}))
    return out


def _uv_scope_judgements(d: dict, res: _Result) -> list[dict]:
    scope = res.get("uv_scope")
    rt = d.get("rt_apex")
    if not scope or not isinstance(rt, (int, float)):
        return []
    primary = scope.get("primary")
    per = scope.get("peaks") or {}
    signal = (res.get("purity") or {}).get("signal")
    peaks = res.peak_tables().get(signal) or []
    delay = float((res.get("uv_delay") or {}).get("delay_min") or 0.0)
    t_uv = float(rt) + delay  # the MS axis is UV time - delay
    for p in peaks:
        if not p.get("start", math.inf) <= t_uv <= p.get("end", -math.inf):
            continue
        e = per.get(p.get("id")) or per.get(str(p.get("id")))
        if e and primary not in (e.get("counted_in") or ()):
            return [make("UV_PEAK_NOT_COUNTED", {
                "peak_id": p.get("id"), "rt": p.get("rt"), "reading": primary,
                "reason": ((e.get("reasons") or {}).get(primary)) or ""})]
    return []


#: the scan spacing (min) the region-edge test assumes where a region's frames are not known
REGION_STEP_MIN = 0.02


def _region_record(r) -> dict[str, Any]:
    """One region as :func:`region_records` gives it (a Region or such a dict)."""
    step = _sget(r, "step")
    if step is None:
        frames = _sget(r, "frames") or []
        times = sorted(float(getattr(f, "rt", f)) for f in frames) if frames else []
        step = (statistics.median(b - a for a, b in zip(times, times[1:]))
                if len(times) > 2 else REGION_STEP_MIN)
    pol = _sget(r, "polarity")
    return {"id": _sget(r, "id"), "polarity": None if pol is None else int(pol),
            "start": _sget(r, "start"), "end": _sget(r, "end"), "step": float(step)}


def region_records(result) -> list[dict[str, Any]]:
    """The run's regions as the region-edge judgement reads them: ``{id, polarity, start, end,
    step}`` (``step``: the median spacing of the region's frames, min). results.json does not hold
    the regions: a caller that judges a summary dict instead of the ProcessResult adds these to
    it as ``summary["regions"]`` to get the same ``REGION_EDGE`` judgements (without them a
    summary gives none)."""
    return [_region_record(r) for r in (_Result(result).get("regions") or [])]


def _edge_judgements(d: dict, res: _Result) -> list[dict]:
    out = []
    rt = d.get("rt_apex")
    if not isinstance(rt, (int, float)) or not math.isfinite(rt):
        return out
    regions = res.get("regions") or []
    rid = d.get("region_id")
    for r in regions:
        if _sget(r, "id") != rid or _sget(r, "polarity") not in (None, d.get("polarity")):
            continue
        rec = _region_record(r)
        start, end = rec["start"], rec["end"]
        tol = max(1.5 * rec["step"], 1e-6)
        if start is not None and rt - float(start) <= tol:
            out.append(make("REGION_EDGE", {"edge": "start", "start": start, "end": end}))
        elif end is not None and float(end) - rt <= tol:
            out.append(make("REGION_EDGE", {"edge": "end", "start": start, "end": end}))
        break
    window = res.get("rt_window")
    if isinstance(window, (list, tuple)) and len(window) == 2:
        for edge, bound in (("start", window[0]), ("end", window[1])):
            if bound is not None and abs(rt - float(bound)) <= WINDOW_EDGE_MIN:
                out.append(make("WINDOW_EDGE", {"edge": edge, "bound": float(bound)}))
    return out


# ------------------------------------------------------------------ the run
def run_judgements(result) -> list[dict[str, Any]]:
    """The judgements on the run as a whole (``result`` a ProcessResult or its summary dict),
    most severe first. The run's warnings are not repeated here: they are translated as they
    stand (:func:`lcmsdeconv.i18n.zh.warning_zh`)."""
    res = _Result(result)
    out: list[dict] = []
    species = res.species()
    if not species:
        out.append(make("RUN_NO_SPECIES", {}))
    purity = res.get("purity") or {}
    if purity:
        ms = purity.get("ms") or {}
        main = next((r for r in purity.get("rows") or [] if r.get("is_main")), None)
        out.append(make("RUN_PURITY", {
            "signal": purity.get("signal"),
            "main_percent": None if main is None else main.get("area_pct"),
            "ms_main_percent": ms.get("main_percent"), "ms_basis": ms.get("basis")}))
        scope = purity.get("scope")
        if scope:
            readings = {k: (v.get("main_percent") if isinstance(v, dict) else v)
                        for k, v in (scope.get("readings") or {}).items()}
            out.append(make("RUN_UV_SCOPE", {"primary": scope.get("primary"),
                                             "readings": readings}))
            if scope.get("delay_min") is not None:
                out.append(make("RUN_UV_DELAY", {"delay_min": scope.get("delay_min"),
                                                 "delay_from": scope.get("delay_from")}))
    potency = res.get("potency") or {}
    if potency:
        out.append(make("RUN_POTENCY", {
            "amount": potency.get("amount"), "unit": potency.get("unit", ""),
            "percent_of_nominal": potency.get("percent_of_nominal")}))
    cc = res.get("charge_check")
    if cc:
        keys = ("tested", "tested_by_envelopes", "untested", "states_confirmed",
                "states_not_confirmed", "states_untested", "atypical_envelopes",
                "tolerance_ppm", "states_by_targeted_search")
        out.append(make("RUN_CHARGE_CHECK", {k: cc.get(k) for k in keys if k in cc}))
    ns = res.get("no_second_charge_state")
    if ns:
        out.append(make("RUN_NO_SECOND", {"species": ns.get("species"),
                                          "share_pct": ns.get("share_percent"),
                                          "min_mass": ns.get("min_mass")},
                        level="warn" if ns.get("species") else "info"))
    forms = res.forms()
    if forms:
        n = {how: sum(1 for f in forms if f.get("how") == how)
             for how in ("fitted", "folded", "marked")}
        if res.merged():
            out.append(make("RUN_FORMS_MERGED", {"n": len(forms), "set_by": res.merge_set_by()}))
        else:
            out.append(make("RUN_FORMS_LISTED", {"n": len(forms), **n}))
    active = res.identify_only_active()
    if active:
        out.append(make("RUN_IDENTIFY_ONLY", {"states": active}))
    from_traces = [_sget(s, "id") for s in species
                   if _constants()["MASS_TRACE_ONLY_FLAG"] in (_sget(s, "flags") or [])]
    if from_traces:
        out.append(make("RUN_MASS_TRACE_ONLY", {"n": len(from_traces), "ids": from_traces}))
    sat = res.saturation()
    if sat and (sat.get("peak_flags") or sat.get("n_detector_frames")):
        out.append(make("RUN_SATURATION", {"n_peaks": len(sat.get("peak_flags") or {}),
                                           "n_frames": int(sat.get("n_detector_frames") or 0)}))
    un = res.get("unattributed_adduct_signal")
    if un:
        out.append(make("RUN_UNATTRIBUTED", {"n": len(un)}))
    ins = _insource_candidates(res)
    if ins:
        out.append(make("RUN_INSOURCE", {"n": len(ins), "min_ratio": (
            res.get("insource_candidates") or {}).get("min_ratio")}))
    cov = res.get("spectrum_coverage")
    if cov and cov.get("explained_pct") is not None:
        worst = cov.get("worst") or {}
        out.append(make("RUN_COVERAGE", {
            "explained_pct": cov.get("explained_pct"), "dropped_pct": cov.get("dropped_pct"),
            "n_regions": cov.get("n_regions"), "worst_rt": worst.get("rt"),
            "worst_unexplained_pct": worst.get("unexplained_pct"),
            "n_signals": cov.get("n_signals"), "threshold": COVERAGE_WARN_PCT},
            level="warn" if cov["explained_pct"] < COVERAGE_WARN_PCT else "info"))
        if cov.get("n_unreported"):
            items = [{"rt": u.get("rt"), "mz": u.get("mz"), "z": u.get("z"),
                      "charges": list(u.get("charges") or []), "mass": u.get("mass"),
                      "pct": u.get("pct"),
                      "nearest_id": (u.get("nearest") or {}).get("id"),
                      "delta": (u.get("nearest") or {}).get("delta")}
                     for u in cov.get("unreported") or []]
            strongest = max((i.get("pct") or 0.0 for i in items), default=0.0)
            out.append(make("RUN_UNREPORTED_SIGNALS", {
                "n": cov.get("n_unreported"), "threshold": UNREPORTED_WARN_PCT,
                "items": items},
                level="warn" if strongest >= UNREPORTED_WARN_PCT else "info"))
    sm = res.get("small_molecule")
    if isinstance(sm, dict) and sm.get("n_species"):
        sugg = sm.get("suggested_elements") or {}
        out.append(make("RUN_SMALL_MOLECULE", {
            "n_species": sm.get("n_species"), "n_with_candidates": sm.get("n_with_candidates"),
            "n_dimers": len(sm.get("dimers") or []),
            "n_adduct_ions": len(sm.get("adduct_ions") or []),
            "n_members": len(sm.get("cluster_members") or {}),
            "suggested": [{"element": el, "ids": list(ids)} for el, ids in sugg.items()]}))
    out += _polymer_run_judgements(res)
    m2 = res.get("ms2")
    if m2 and m2.get("n_scans"):
        out.append(make("RUN_MS2", {
            "n_scans": m2.get("n_scans"), "n_linked": m2.get("n_linked"),
            "n_species": m2.get("n_species_with_scans"), "n_unlinked": m2.get("n_unlinked"),
            "n_without_precursor": m2.get("n_without_precursor"),
            "activations": "、".join(f"{k} {v}" for k, v in
                                    (m2.get("activations") or {}).items())}))
    fdr = res.get("decoy_fdr")
    if fdr and fdr.get("fdr_estimate") is not None:
        out.append(make("RUN_DECOY_FDR", {k: fdr.get(k) for k in (
            "fdr_estimate", "n_species", "n_decoys", "n_q_below_0_05")}))
    lock = res.get("lock_mass")
    if lock:
        out.append(make("RUN_LOCK_MASS", {k: lock.get(k) for k in (
            "reference_mz", "applied_ppm", "drift_ppm", "scans")}))
    split = res.get("isobaric_split")
    if split:
        n_split = sum(1 for s in species if _sget(s, "isobaric_with") is not None)
        n_cand = sum(1 for s in species for f in (_sget(s, "flags") or [])
                     if f.startswith(_constants()["CANDIDATE_FLAG"]))
        out.append(make("RUN_ISOBARIC_SPLIT", {
            "on": bool(split.get("on")), "set_by": split.get("set_by"), "n_split": n_split,
            "n_candidates": n_cand, "view": split.get("view")}))
    trim = res.get("form_trim")
    if trim:
        out.append(make("RUN_FORM_TRIM", {"n_tested": trim.get("n_tested"),
                                          "n_trimmed": trim.get("n_trimmed")}))
    window = res.get("rt_window")
    if isinstance(window, (list, tuple)) and len(window) == 2:
        out.append(make("RUN_WINDOW", {"start": window[0], "end": window[1]}))
    blank = res.get("uv_blank")
    if blank:
        out.append(make("RUN_UV_BLANK", {"subtracted": bool(blank.get("subtracted")),
                                         "reason": blank.get("reason") or ""},
                        level="info" if blank.get("subtracted") else "warn"))
    pol = res.get("polarity")
    if pol:
        out.append(make("RUN_POLARITY", {"untagged": pol.get("untagged"),
                                         "stated": pol.get("stated")}))
    return sort_judgements(out)


def peak_judgements(peak) -> list[dict[str, Any]]:
    """The judgements of one chromatographic peak's flags (a Peak or its dict)."""
    flags = _sget(peak, "flags") or []
    return sort_judgements([flag_judgement(f) for f in flags])


def sort_judgements(items: list[dict]) -> list[dict]:
    """Most severe first, then in the order of :data:`CODES`; repeats (same code and text) once."""
    seen = set()
    out = []
    for j in items:
        key = (j["code"], j["text_en"], j["level"])
        if key in seen:
            continue
        seen.add(key)
        out.append(j)
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    return sorted(out, key=lambda j: (rank.get(j["level"], len(LEVELS)),
                                      _ORDER.get(j["code"], len(_ORDER))))


def codes_of(items: list[dict]) -> list[str]:
    """The codes of judgements, each once, in order (a table row's ``judgement_codes``)."""
    return list(dict.fromkeys(j["code"] for j in items))


# ------------------------------------------------------------------ English texts
def _hundred(x):
    """A share as a percentage (None stays None)."""
    try:
        return 100.0 * float(x)
    except (TypeError, ValueError):
        return None


def _num(x, nd: int = 2) -> str:
    if x is None:
        return "-"
    try:
        return f"{float(x):.{nd}f}"
    except (TypeError, ValueError):
        return str(x)


def _zs(zs) -> str:
    return ", ".join(str(z) for z in zs or [])


def _forms_en(items) -> str:
    return ", ".join(f"{i.get('adduct', '')} ({_num(i.get('mass'))} Da"
                     + (f", {i['extra']}" if i.get("extra") else "") + ")"
                     if "mass" in i else f"{i.get('adduct', '')} ({i.get('why', '')})"
                     for i in items or [])


def render_en(code: str, p: dict) -> str:
    """An English sentence for a judgement that has no text of the software's own (derived
    judgements, and the examples)."""
    if "text" in p and code != "flag" and len(p) == 1:
        return str(p["text"])
    t = {
        "MAIN_COMPONENT": lambda: "main component",
        "DELTA_NAMED": lambda: f"{p.get('delta', 0):+.3f} Da vs main: "
                               + " or ".join(p.get("names") or []),
        "DELTA_UNKNOWN": lambda: f"{p.get('delta', 0):+.3f} Da vs main",
        "DIMER_OF_MAIN": lambda: "dimer of main",
        "ADDUCT_FORM_OF": lambda: f"adduct form of {p.get('parent_name') or 'species'} "
                                  f"({_num(p.get('parent_mass'))} Da): {p.get('adduct', '')}",
        "CHARGES_CONFIRMED": lambda: f"charge states confirmed by {p.get('method', '')}: "
                                     f"reference z = {p.get('reference_charge')}, confirmed "
                                     f"{_zs(p.get('confirmed')) or 'none'}",
        "CHARGE_UNCONFIRMED": lambda: "charge states not confirmed: " + "; ".join(
            f"z={s.get('z')} ({'not tested: ' if s.get('status') == 'untested' else ''}"
            f"{s.get('reason') or 'not confirmed'}, "
            f"{_num(s.get('share_pct'), 1)} % of the fit)" for s in p.get("states") or [])
            + f"; {_num(p.get('share_pct'), 1)} % of the fitted amount",
        "CHARGE_UNTESTED": lambda: "charge states not tested: " + "; ".join(
            f"z={s.get('z')} ({s.get('reason', '')})" for s in p.get("states") or []),
        "CHARGE_CHECK_NOT_MADE": lambda: f"not tested: {p.get('reason', '')}",
        "ATYPICAL_ENVELOPE": lambda: "atypical_envelope",
        "NO_SECOND_CHARGE_STATE": lambda: "no_second_charge_state",
        "ONE_STATE_ISOTOPE_CHARGE": lambda: "one charge state: charge read from isotope spacing",
        "MASS_SPREAD": lambda: f"its charge states' masses spread {_num(p.get('ppm'), 1)} ppm",
        "FORMS_FOLDED": lambda: "adduct forms reported apart counted with it: "
                                + _forms_en(p.get("items")),
        "FORMS_READ_OFF": lambda: "adduct forms identified one isotope off their state: "
                                  + _forms_en(p.get("items")),
        "FORMS_LISTED": lambda: "adduct forms listed apart, counted in its all-forms amount: "
                                + _forms_en(p.get("items")),
        "FORMS_KEPT_OUT": lambda: "adduct forms not counted in its merged amount: "
                                  + _forms_en(p.get("items")),
        "FORMS_NOT_MERGED": lambda: f"{p.get('n_forms')} adduct forms listed beside it, not "
                                    f"merged: base form {_num(p.get('percent_base'), 3)} %, all "
                                    f"forms {_num(p.get('percent_merged'), 3)} %",
        "FORM_READ_OFF": lambda: f"form read one isotope off ({p.get('offset', '')})",
        "FORM_AMBIGUOUS": lambda: f"ambiguous: {p.get('adduct')} form of "
                                  f"{_num(p.get('parent_mass'))} Da"
                                  + (" read one isotope off, or its " if p.get("read_off")
                                     else " or ") + f"{p.get('modification')} impurity",
        "FORM_TOO_STRONG": lambda: f"at the {p.get('adduct')} position of "
                                   f"{_num(p.get('parent_mass'))} Da ({_num(p.get('share'))} of "
                                   "its base form): too strong for an adduct form",
        "SHARED_ADDUCTS_OUT": lambda: "adduct columns on a stronger species' envelopes left out",
        "ADDUCT_BOUND": lambda: "adduct columns above the region's adduct ratio counted as a "
                                "species",
        "ADDUCT_BOUND_RECEIVED": lambda: "adduct columns above the region's adduct ratio counted "
                                         f"as a species: {p.get('adduct')} of "
                                         f"{_num(p.get('mass'))} Da",
        "ADDUCT_NEAR_MODIFICATION": lambda: f"adduct {p.get('adduct')} within "
                                            f"{p.get('tolerance')} Da of {p.get('modification')}",
        "UNATTRIBUTED_ADDUCT": lambda: f"unattributed {p.get('adduct')} signal at z "
                                       f"{_zs(p.get('charges'))} ({_num(p.get('share'), 3)} of "
                                       "the base signal)",
        "INSOURCE_CANDIDATE": lambda: f"lower mass co-eluting with {_num(p.get('parent_mass'))} "
                                      f"Da (species {p.get('parent')}, {_num(p.get('ratio'), 1)} x "
                                      f"stronger, delta {_num(p.get('delta'))} Da"
                                      + (f", -{p.get('loss')}" if p.get("loss") else "")
                                      + "): candidate in-source fragment",
        "SM_FORMULA": lambda: f"formula candidate {p.get('formula')} ({_num(p.get('ppm'), 1)} ppm"
                              + (f", isotope match {_num(p.get('isotope_match'), 3)}"
                                 if p.get("isotope_match") is not None else "")
                              + f"; {p.get('n_candidates')} within the tolerance"
                              + ("; next " + ", ".join(p.get("others") or [])
                                 if p.get("others") else "")
                              + ")" + (f"; isotope pattern points to {p.get('hints')}"
                                       if p.get("hints") else ""),
        "SM_NO_FORMULA": lambda: {"none_within": "no formula of the elements searched within "
                                                 f"{_num(p.get('tol_ppm'), 1)} ppm",
                                  "low_resolution": "resolving power too low for a formula",
                                  "too_many": "the element limits are too wide to search"}.get(
                                      p.get("reason_code"), "no formula"),
        "SM_ELEMENT_NOT_SEARCHED": lambda: f"isotope pattern points to {p.get('elements')}, "
                                           "which the formula search leaves out",
        "SM_CLUSTER_MEMBER": lambda: f"read in the isotope cluster of species {p.get('of')} "
                                     "(a heavier isotopologue of it?)",
        "POLYMER_MEMBER": lambda: (
            f"oligomer of polymer series {p.get('series')} ({p.get('unit')}"
            + (f", end group {p.get('end_id')}" if p.get("end_id") else ", end group unknown")
            + ")"
            + (f": n = {p.get('n')}" if p.get("n") is not None else "")
            + (": " + " + ".join(f"{c} {u}" for c, u in zip(p.get("composition") or [],
                                                             p.get("units") or []))
               if p.get("composition") else "")
            + (f"; one charge carried by {p.get('form')}" if p.get("form") else "")),
        "SM_DIMER": lambda: f"{p.get('form')} dimer of species {p.get('of')} "
                            f"({_num(p.get('ppm'), 1)} ppm): an ESI cluster ion",
        "ISOTOPE_PLUS1": lambda: f"about {_num(_hundred(p.get('share')), 0)} % "
                                 f"(+/- {_num(_hundred(p.get('se')), 0)} %) of its isotope pattern is a "
                                 "co-eluting form one dalton heavier (deamidation +0.984, a "
                                 "C-terminal acid beside the amide, a deaminated cytidine): its "
                                 "area is counted with this species"
                                 + ("; the lighter form's monoisotopic peak falls short of the "
                                    "pattern, so no monoisotopic mass is given"
                                    if p.get("decision") != "mono" else ""),
        "SM_ADDUCT_ION": lambda: f"{p.get('form')} ion of species {p.get('of')} "
                                 f"({_num(p.get('ppm'), 1)} ppm) read as a molecule",
        "INSOURCE_FRAGMENTS": lambda: f"{p.get('n')} lower masses co-elute with it: candidate "
                                      "in-source fragments (species "
                                      + ", ".join(str(i) for i in p.get("ids") or []) + ")",
        "ISOBARIC_SPLIT": lambda: f"isobaric with the {p.get('adduct')} form of "
                                  f"{_num(p.get('parent_mass'))} Da: split from it by its "
                                  "elution profile",
        "FORM_SPLIT": lambda: "adduct form split by elution profile: "
                              + (f"{p['adduct']} -> " if p.get("adduct") else "")
                              + f"{_num(p.get('mass'))} Da at {_num(p.get('rt'))} min",
        "FORM_EXPLAINED": lambda: "adduct form holds ions following another species' profile: "
                                  f"{p.get('adduct')}",
        "FORM_OF_UNLISTED": lambda: f"adduct form column: {p.get('adduct')} holds the "
                                    f"{p.get('other')} form of a species at "
                                    f"{_num(p.get('mass'))} Da, not reported",
        "ISOBARIC_CANDIDATE": lambda: f"possible species isobaric with its {p.get('adduct')} "
                                      f"form at {_num(p.get('mass'))} Da",
        "FORM_TRIMMED": lambda: "adduct form reading not following this species' elution, left "
                                f"out: {p.get('adduct')}, {_num(p.get('percent'), 0)} % of it",
        "MASS_TRACE_ONLY": lambda: _constants()["MASS_TRACE_ONLY_FLAG"],
        "LATER_ELUTION": lambda: "the same molecule found later in the run: " + ", ".join(
            f"{_num(i.get('mass'))} Da at {_num(i.get('rt'))} min" for i in p.get("items") or []),
        "OTHER_POLARITY": lambda: f"also seen in {p.get('polarity')} mode",
        "MONO_NOT_READ": lambda: "monoisotopic mass not read, average mass reported: "
                                 f"{p.get('reason', '')}",
        "MONO_PIECES": lambda: f"its pieces read the monoisotopic peak {_num(p.get('ppm'), 0)} "
                               "ppm apart",
        "CLASS_AUTO": lambda: f"compound class {p.get('compound_class')} chosen automatically",
        "POSSIBLE_HARMONIC": lambda: "possible_harmonic",
        "SATURATION": lambda: f"in saturated TIC peak {p.get('peak_id')} "
                              f"({_num(p.get('start'))}-{_num(p.get('end'))} min): "
                              + "; ".join(p.get("notes") or []),
        "UV_PEAK_NOT_COUNTED": lambda: f"its UV peak #{p.get('peak_id')} is not counted in the "
                                       f"UV purity's {p.get('reading')} reading: "
                                       f"{p.get('reason', '')}",
        "REGION_EDGE": lambda: f"apex at the {p.get('edge')} of its region "
                               f"({_num(p.get('start'))}-{_num(p.get('end'))} min)",
        "WINDOW_EDGE": lambda: f"apex at the {p.get('edge')} of the analysis window "
                               f"({_num(p.get('bound'))} min)",
        "LOW_ABUNDANCE": lambda: f"{_num(p.get('percent'), 3)} % of the listed species, below "
                                 f"{_num(p.get('threshold'), 1)} %",
        "BELOW_FLOOR": lambda: f"below the impurity table's floor ({p.get('floor')} %)",
        "RUN_NO_SPECIES": lambda: "no species found",
        "RUN_CHARGE_CHECK": lambda: f"isotope-peak test: {p.get('tested')} species tested "
                                    f"({p.get('tested_by_envelopes')} by envelopes), "
                                    f"{p.get('states_confirmed')} states confirmed, "
                                    f"{p.get('states_not_confirmed')} not confirmed, "
                                    f"{p.get('states_untested')} untested, "
                                    f"{p.get('atypical_envelopes')} atypical envelopes",
        "RUN_NO_SECOND": lambda: f"{p.get('species')} species without a second confirmed charge "
                                 f"state ({_num(p.get('share_pct'), 4)} % of the signal)",
        "RUN_FORMS_LISTED": lambda: f"{p.get('n')} adduct forms identified and listed beside "
                                    "their parents, not merged",
        "RUN_FORMS_MERGED": lambda: f"{p.get('n')} adduct forms merged into their parents",
        "RUN_IDENTIFY_ONLY": lambda: "identify-only states used: " + ", ".join(
            p.get("states") or []),
        "RUN_MASS_TRACE_ONLY": lambda: f"{p.get('n')} species found from mass traces only",
        "RUN_SATURATION": lambda: f"saturation: {p.get('n_peaks')} TIC peaks flagged, "
                                  f"{p.get('n_frames')} clipped MS frames",
        "RUN_UNATTRIBUTED": lambda: f"{p.get('n')} unattributed adduct signals listed",
        "RUN_INSOURCE": lambda: f"{p.get('n')} species are lower masses co-eluting with a species "
                                f"at least {_num(p.get('min_ratio'), 1)} x stronger: candidate "
                                "in-source fragments",
        "RUN_COVERAGE": lambda: f"the reported species explain {_num(p.get('explained_pct'), 1)} % "
                                f"of the ion current in {p.get('n_regions')} regions "
                                f"({_num(p.get('dropped_pct'), 1)} % by readings dropped after "
                                f"the fit); least explained at {_num(p.get('worst_rt'))} min "
                                f"({_num(p.get('worst_unexplained_pct'), 1)} % left)",
        "RUN_UNREPORTED_SIGNALS": lambda: f"{p.get('n')} unexplained signals at masses no "
                                          "reported species of their region has: " + "; ".join(
            f"{_num(i.get('mass'))} Da (m/z {_num(i.get('mz'), 3)}, z {i.get('z')}) at "
            f"{_num(i.get('rt'))} min, {_num(i.get('pct'), 1)} % of its region"
            for i in p.get("items") or []),
        "RUN_POLYMER": lambda: f"{p.get('n_series')} polymer series: " + "; ".join(
            f"series {i.get('id')} {i.get('unit')} {i.get('end_id')}"
            + (f" n {i.get('n_min')}-{i.get('n_max')}" if i.get("n_min") is not None else "")
            + f", Mn {_num(i.get('mn'), 1)}, Mw {_num(i.get('mw'), 1)}, "
            f"PDI {_num(i.get('dispersity'), 3)}, {_num(i.get('share'), 1)} % of the signal"
            + (f" (an ion form of series {i.get('form_of')})"
               if i.get("form_of") is not None else "")
            for i in p.get("items") or [])
        + ("; a copolymer has many compositions per chain length whose peaks overlap, and only "
           "the more abundant ones are resolved: Mn and Mw are those of the compositions "
           "resolved, biased to the middle of the distribution (3-9 % low or high on synthetic "
           "runs)" if any(i.get("composition") for i in p.get("items") or []) else ""),
        "RUN_POLYMER_SCAN": lambda: (
            f"{p.get('n_series')} oligomer series of a common polymer unit found without one "
            "being named (an excipient or a contamination): " + "; ".join(
                f"{i.get('unit')} {i.get('end_id')} n {i.get('n_min')}-{i.get('n_max')}, "
                f"Mn {_num(i.get('mn'), 1)}, {_num(i.get('share'), 1)} % of the signal"
                for i in p.get("items") or [])),
        "RUN_POLYMER_END_UNKNOWN": lambda: (
            "polymer series whose end group matches none listed: " + "; ".join(
                f"series {i.get('id')} ({i.get('unit')}, {i.get('n_lengths')} lengths), end "
                f"mass {_num(i.get('end_mod'), 3)} Da modulo the unit"
                for i in p.get("items") or [])),
        "RUN_SMALL_MOLECULE": lambda: f"small molecules: formulas proposed for "
                                      f"{p.get('n_with_candidates')} of {p.get('n_species')} "
                                      f"isotope clusters; {p.get('n_dimers')} dimers and "
                                      f"{p.get('n_adduct_ions')} adduct ions marked"
                                      + ("; elements to add: " + "; ".join(
                                          f"{x.get('element')} (species "
                                          + ", ".join(str(i) for i in x.get("ids") or []) + ")"
                                          for x in p.get("suggested") or [])
                                         if p.get("suggested") else ""),
        "RUN_MS2": lambda: f"{p.get('n_linked')} of {p.get('n_scans')} MSn scans linked to "
                           f"{p.get('n_species')} species by their isolation windows "
                           f"({p.get('activations')}); {p.get('n_unlinked')} unlinked, "
                           f"{p.get('n_without_precursor')} without a precursor; fragments "
                           "not annotated",
        "RUN_DECOY_FDR": lambda: f"signal decoys: an estimated "
                                 f"{_num(100 * (p.get('fdr_estimate') or 0), 0)} % of the "
                                 f"{p.get('n_species')} species may be readings of other species' "
                                 f"ions ({p.get('n_decoys')} decoys); {p.get('n_q_below_0_05')} "
                                 "species at q <= 0.05 (experimental)",
        "RUN_LOCK_MASS": lambda: f"lock mass {p.get('reference_mz')}: m/z corrected by "
                                 f"{p.get('applied_ppm')} ppm",
        "RUN_UV_DELAY": lambda: f"UV-to-MS delay {p.get('delay_min')} min "
                                f"({p.get('delay_from')})",
        "RUN_UV_SCOPE": lambda: f"UV purity scope: {p.get('primary')}",
        "RUN_PURITY": lambda: f"purity ({p.get('signal')}): main peak "
                              f"{_num(p.get('main_percent'))} %; MS main species "
                              f"{_num(p.get('ms_main_percent'))} % ({p.get('ms_basis')})",
        "RUN_POTENCY": lambda: f"potency: {p.get('amount')} {p.get('unit', '')}",
        "RUN_ISOBARIC_SPLIT": lambda: f"isobaric split {'on' if p.get('on') else 'off'}: "
                                      f"{p.get('n_split')} split, {p.get('n_candidates')} "
                                      "candidates",
        "RUN_FORM_TRIM": lambda: f"{p.get('n_trimmed')} of {p.get('n_tested')} adduct columns "
                                 "trimmed",
        "RUN_WINDOW": lambda: f"analysis window {p.get('start')} to {p.get('end')} min",
        "RUN_UV_BLANK": lambda: "UV blank " + ("subtracted" if p.get("subtracted")
                                               else f"not subtracted: {p.get('reason', '')}"),
        "RUN_POLARITY": lambda: f"{p.get('untagged')} untagged scans read as "
                                f"{p.get('stated')}",
        "PEAK_SOLVENT": lambda: "solvent",
        "PEAK_SPLIT": lambda: "split",
        "PEAK_SKIM_REAR": lambda: "tangent skim (rear)",
        "PEAK_SKIM_FRONT": lambda: "tangent skim (front)",
        "PEAK_SUM_SLICE": lambda: "peak sum slice",
        "PEAK_MANUAL": lambda: "manual",
        "PEAK_SHOULDER": lambda: "shoulder",
        "UV_PEAK_CLASS_CHECK": lambda: _constants()["CHECK_FLAG"],
        "SATURATION_FLAT_TOP": lambda: f"flat-topped TIC over {_num(p.get('percent'), 0)} % of "
                                       "the peak",
        "SATURATION_ESI_DROP": lambda: f"MS response {_num(p.get('percent'), 0)} % lower at the "
                                       "apex than on the flanks relative to UV (ESI saturation)",
        "flag": lambda: str(p.get("text", "")),
    }.get(code)
    return t() if t is not None else str(p.get("text", code))


def examples() -> list[dict[str, Any]]:
    """Every code rendered with its example parameters (the documentation's list)."""
    return [make(code, info["example"]) | {"scope": info["scope"]} for code, info in CODES.items()]

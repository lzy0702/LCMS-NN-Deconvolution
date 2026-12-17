"""An estimate of the false discoveries in a run's species list, from signal decoys.

The run is read a second time with every species' mass excluded
(:attr:`lcmsdeconv.deconv.pipeline.DeconvParams.exclude_masses`): no component may take an
excluded mass, one of its adduct forms or one of its harmonics, in any pass, so what the second
reading reports are other readings of the same ions - the species a wrong charge, isotope or
adduct assignment makes. These are the signal decoys of FLASHDeconv's false discovery estimate
(Feroz et al., Proteomics 2026, doi:10.1002/pmic.70209). Both lists are ranked by the same score,
the species' deconvolution score, and a reported species' q-value is the least, over the scores
at or below its own, of the number of decoys at or above that score over the number of reported
species at or above it. The run's estimate is the number of decoys over the number of species.

Experimental, and off unless ``deconvolution.decoy_fdr`` is set: on synthetic runs of the
bundled methods the run-level estimate differed from the true proportion of false species by
0.1-0.3 on average (below it for proteins, resin-made peptides and phosphorothioate RNA, above
it for DNA; docs/validation.md), and a false species that is an adduct form or a second reading
of a strong species has no decoy counterpart, since the decoy run excludes those masses. The
estimate is a hint of how many of the weak species may be readings of other species' ions, not
a figure to report; nothing in the species list or its amounts changes.
"""

from __future__ import annotations

import numpy as np

#: what the record says of its own standing (results.json, the judgement)
EXPERIMENTAL_NOTE = ("experimental: on synthetic runs within about 0.1-0.3 of the true false "
                     "species proportion, and blind to adduct forms and second readings")


def excluded_masses(species) -> tuple[float, ...]:
    """Every mass a species of the run was reported at (its mass, average and monoisotopic
    masses, adduct forms listed apart included): what the decoy run may not report again."""
    out: set[float] = set()
    for s in species:
        for key in ("mass", "mass_average", "mass_mono"):
            v = getattr(s, key, None)
            if v is not None and np.isfinite(float(v)) and float(v) > 0:
                out.add(round(float(v), 4))
    return tuple(sorted(out))


def q_values(target_scores, decoy_scores) -> list[float]:
    """Each target's q-value, in the order given: over the targets ranked by score (highest
    first), the decoys at or above a target's score over the targets at or above it, made
    monotone by taking at each target the least such ratio at its own or a lower score."""
    t = np.asarray(list(target_scores), dtype=float)
    if t.size == 0:
        return []
    d = np.sort(np.asarray(list(decoy_scores), dtype=float))
    order = np.argsort(-t, kind="stable")
    ranked = t[order]
    n_t = np.empty(len(ranked))
    # ties count together: the targets at or above a score include every target at that score
    for i, v in enumerate(ranked):
        n_t[i] = np.count_nonzero(ranked >= v)
    n_d = len(d) - np.searchsorted(d, ranked, side="left")
    ratio = np.minimum(1.0, n_d / np.maximum(n_t, 1.0))
    q_ranked = np.minimum.accumulate(ratio[::-1])[::-1]
    q = np.empty(len(t))
    q[order] = q_ranked
    return [float(x) for x in q]


def decoy_record(targets, decoys, seconds: float | None = None,
                 max_listed: int = 20) -> dict:
    """``decoy_fdr`` of the results: the run's estimate, each reported species' q-value (by
    species id) and the strongest decoys (mass, score, apex time, charges).

    ``targets`` and ``decoys`` are the species of the run and of its decoy run, those another
    species' adduct form is listed under excluded (:func:`lcmsdeconv.diagnostics.reported_species`
    reads them the same way)."""
    tgt = [s for s in targets if getattr(s, "adduct_form_of", None) is None]
    dec = [s for s in decoys if getattr(s, "adduct_form_of", None) is None]
    t_scores = [float(s.score) for s in tgt]
    d_scores = [float(s.score) for s in dec]
    qs = q_values(t_scores, d_scores)
    n_t, n_d = len(tgt), len(dec)
    estimate = min(1.0, n_d / n_t) if n_t else None
    listed = sorted(dec, key=lambda s: -float(s.score))[:max_listed]
    rec = {
        "method": "signal decoys",
        "n_species": n_t,
        "n_decoys": n_d,
        "fdr_estimate": None if estimate is None else round(float(estimate), 4),
        "q_values": {str(int(s.id)): round(q, 4) for s, q in zip(tgt, qs)},
        "n_q_below_0_05": int(sum(1 for q in qs if q <= 0.05)),
        "decoys": [{"mass": round(float(s.mass), 4), "score": round(float(s.score), 3),
                    "rt": _apex(s), "charges": sorted(int(z) for z, v in s.charges.items()
                                                      if v > 0)}
                   for s in listed],
        "note": EXPERIMENTAL_NOTE,
    }
    if seconds is not None:
        rec["seconds"] = round(float(seconds), 3)
    return rec


def _apex(species) -> float | None:
    t = np.asarray(getattr(species, "time", ()), dtype=float)
    y = np.asarray(getattr(species, "intensity", ()), dtype=float)
    if t.size == 0 or y.size != t.size:
        return None
    return round(float(t[int(np.argmax(y))]), 4)

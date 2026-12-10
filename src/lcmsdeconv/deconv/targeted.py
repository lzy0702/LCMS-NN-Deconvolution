"""Looking for a further charge state of a species from one state that is certain.

A state whose charge resolved isotope spacing fixes gives the species' isotope masses and its
elution: the scans in which it is seen and how strongly. Every other charge state of the same
molecules then has its isotope peaks at known m/z in those same scans. Where such a state is
weak, near the level below which the instrument records nothing, a summed spectrum shows a few
single-scan points of it and no envelope to compare; what can still be asked is whether the
scans hold recorded points at the predicted m/z more often than they hold points anywhere
nearby. That is a count:

* the slots are the predicted isotope positions (half a peak width either side) in the scans
  where the certain state stands at ``IN_REL`` of its height or more;
* how often a slot holds a point by chance is read from control positions half an isotope
  spacing off the predicted ones, out to ``CONTROL_REACH`` spacings either side, in the same
  scans; where the same positions hold points in the scans in which the species is not seen,
  that rate counts if it is the larger;
* the state is found where the slots hold at least ``MIN_HITS`` points on at least
  ``MIN_POSITIONS`` isotope positions, the binomial probability of that many by chance is
  ``ALPHA`` or less, and the points lie in the scans where the certain state is strong
  (``APEX_MIN``).

The count is of recorded points, so it reads thresholded scans only: where more than
``MAX_OCCUPANCY`` of the control slots hold a point (a full profile holds one everywhere) the
search abstains. It also needs the isotope peaks resolved at the charge searched, so that the
control positions lie between them.

The numbers come from the 3206.4 Da species of the public IP-HILIC NC run: beside z = 3 at
12-20 thousand counts, its z = 2 holds 5 points in 50 slots (0.06-0.18 expected by chance)
and is found; its z = 4 holds 2, and the same positions hold 2 in the 12 scans after the peak,
so it is not.
"""

from __future__ import annotations

import numpy as np

from .coelution import MIN_SCANS

ISOTOPE_SPACING = 1.0033548

#: the chance probability of the count at or below which a state is found
ALPHA = 1e-4
#: recorded points the slots must hold, and on how many isotope positions
MIN_HITS = 3
MIN_POSITIONS = 2
#: the scans of the species: where the certain state stands at this share of its height or more
IN_REL = 0.2
#: the scans without it: where the certain state is at this share of its height or less
QUIET_REL = 0.02
#: slots of the scans without the species needed before their rate is read
QUIET_MIN_SLOTS = 20
#: control positions reach this many isotope spacings beyond the predicted ones, either side
CONTROL_REACH = 10
#: above this share of control slots holding a point the scans are no thresholded scans (or
#: the neighbourhood is another species' envelope): the search abstains
MAX_OCCUPANCY = 0.2
#: the certain state's mean height over the scans that hold the points, against its mean over
#: all the species' scans: chance points fall anywhere, the species' own where it is strong
APEX_MIN = 0.9


def state_evidence(frames, neutral: np.ndarray, z: int, carrier: float, fwhm_at,
                   ref_trace: np.ndarray) -> dict | None:
    """The count for charge ``z`` of the species whose isotope peaks have the neutral masses
    ``neutral``: ``{"charge", "hits", "slots", "positions", "expected", "p", "apex", "found"}``.
    ``frames`` is a :class:`~lcmsdeconv.deconv.coelution.FrameStack`, ``ref_trace`` the certain
    state's trace over its scans, ``fwhm_at(mz)`` the peak width. None where the count cannot
    be made: too few scans of the species, isotope peaks not resolved at ``z``, or scans that
    are not thresholded."""
    ref = np.asarray(ref_trace, dtype=float)
    top = float(ref.max()) if ref.size else 0.0
    if top <= 0:
        return None
    inside = ref >= IN_REL * top
    if int(inside.sum()) < MIN_SCANS:
        return None
    p = (np.asarray(neutral, dtype=float) + z * carrier) / z
    half = 0.5 * np.asarray(fwhm_at(p), dtype=float)
    d = ISOTOPE_SPACING / z
    if d < 6.0 * float(half.max()):
        return None  # a control position, half a spacing off, would lie on a peak's flank
    occupied = frames.traces(p, half) > 0
    hits = occupied[:, inside]
    n_hits, n_slots = int(hits.sum()), int(hits.size)
    k = np.round((p - p[0]) / d)
    offsets = np.arange(k.min() - CONTROL_REACH, k.max() + CONTROL_REACH + 1) + 0.5
    cp = p[0] + offsets * d
    control = frames.traces(cp, 0.5 * np.asarray(fwhm_at(cp), dtype=float))[:, inside] > 0
    if control.mean() > MAX_OCCUPANCY:
        return None
    rate = (float(control.sum()) + 1.0) / (control.size + 2.0)
    quiet = occupied[:, ref <= QUIET_REL * top]
    if quiet.size >= QUIET_MIN_SLOTS and quiet.any():
        rate = max(rate, float(quiet.mean()))
    from scipy.stats import binom

    prob = float(binom.sf(n_hits - 1, n_slots, rate)) if n_hits else 1.0
    per_scan = hits.sum(0)
    ref_in = ref[inside]
    apex = float((per_scan * ref_in).sum() / per_scan.sum() / ref_in.mean()) if n_hits else 0.0
    positions = int((hits.sum(1) > 0).sum())
    found = (n_hits >= MIN_HITS and positions >= MIN_POSITIONS and prob <= ALPHA
             and apex >= APEX_MIN)
    return {"charge": int(z), "hits": n_hits, "slots": n_slots, "positions": positions,
            "expected": round(n_slots * rate, 3), "p": prob, "apex": round(apex, 3),
            "found": bool(found)}


def reference_trace(frames, neutral: np.ndarray, z_ref: int, carrier: float, fwhm_at) -> np.ndarray:
    """The certain state's trace: its isotope peaks summed, scan by scan."""
    p = (np.asarray(neutral, dtype=float) + z_ref * carrier) / z_ref
    return frames.traces(p, 0.5 * np.asarray(fwhm_at(p), dtype=float)).sum(0)


def further_states(frames, neutral: np.ndarray, z_ref: int, carrier: float, fwhm_at,
                   mz_range: tuple[float, float], skip=(), z_min: int = 2,
                   z_cap: int = 150) -> dict[int, dict]:
    """The charge states found beside the certain state ``z_ref``, searched outward from it one
    charge at a time, each way until a state is not found, lies outside ``mz_range``, is in
    ``skip`` or cannot be counted: charge -> its record (:func:`state_evidence`)."""
    neutral = np.asarray(neutral, dtype=float)
    ref = reference_trace(frames, neutral, z_ref, carrier, fwhm_at)
    out: dict[int, dict] = {}
    for direction in (-1, 1):
        z = z_ref + direction
        while z_min <= z <= z_cap and z not in skip:
            p = (neutral + z * carrier) / z
            if p.min() < mz_range[0] or p.max() > mz_range[1]:
                break
            rec = state_evidence(frames, neutral, z, carrier, fwhm_at, ref)
            if rec is None or not rec["found"]:
                break
            out[z] = rec
            z += direction
    return out

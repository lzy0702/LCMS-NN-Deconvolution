"""A deterministic charge estimator used as a fallback and as a baseline for the network.

The same charge-evidence comb that feeds the network as an input channel can be used on its own:
for each hypothesised charge z, the spectrum is shifted onto the positions where that charge's
neighbouring charge states would lie, and the charge whose neighbours line up best wins. This
needs no training, runs in about a second over a full grid, and gives the decoder something
sensible to work with on a machine where no model has been trained yet.

It is weaker than a trained network on overlapping envelopes and on low charge states whose
neighbours fall outside the analysis window, which is why the network exists; but it makes the
package useful out of the box and provides the baseline any model must beat.
"""

from __future__ import annotations

import numpy as np

from ..nn.features import ISOTOPE_Z_MAX, isotope_reading, shifted
from ..nn.grid import LogMzGrid
from ..nn.infer import ChargePrediction

#: a spectrum's samples are taken to leave gaps on the grid where the median spacing of its
#: non-zero bins exceeds this many bins (coarsely sampled low-resolution profiles)
SPARSE_MEDIAN_GAP = 1.5
#: gaps up to this many median spacings are bridged for the neighbour lookups; longer ones (a
#: vendor's thresholding between peaks) stay empty
BRIDGE_GAPS = 4.0


def gap_filled(s: np.ndarray, median_gap: float = SPARSE_MEDIAN_GAP,
               max_gaps: float = BRIDGE_GAPS) -> np.ndarray:
    """``s`` with the gaps between its samples bridged, for reading neighbour charge states.

    A profile sampled more coarsely than the grid lands on isolated bins
    (:meth:`lcmsdeconv.nn.grid.LogMzGrid.resample_profile` leaves the bins between samples at
    zero), so the exact position of a neighbouring charge state usually falls between two of
    its samples and reads nothing. Where the median spacing of the non-zero bins exceeds
    ``median_gap``, each gap of up to ``max_gaps`` median spacings is filled by linear
    interpolation between the samples either side; elsewhere, and for a densely sampled
    spectrum, ``s`` is returned as it is.
    """
    nz = np.flatnonzero(s > 0)
    if nz.size < 3:
        return s
    gaps = np.diff(nz)
    med = float(np.median(gaps))
    if med <= median_gap:
        return s
    out = s.copy()
    bridge = np.flatnonzero((gaps > 1) & (gaps <= max_gaps * med))
    for i in bridge:
        a, b = nz[i], nz[i + 1]
        out[a + 1:b] = np.interp(np.arange(a + 1, b), (a, b), (s[a], s[b]))
    return out


class CombPredictor:
    """Charge assignment by neighbour-spacing coincidence, with no neural network."""

    def __init__(self, z_max: int = 60, neighbours: tuple[int, ...] = (1, 2, 3),
                 window: int = 65536, min_snr: float = 3.0, instrument=None,
                 isotope_resolution_factor: float = 2.5, isotope_agreement: float = 0.6,
                 isotope_neighbour_share: bool = False, isotope_z_max: int = ISOTOPE_Z_MAX,
                 ladder_span_div: int | None = None, ladder_span_max: int = 10,
                 bridge_gaps: bool = False, bridge_median_gap: float = SPARSE_MEDIAN_GAP,
                 bridge_max_gaps: float = BRIDGE_GAPS, version: str | None = None):
        self.z_max = z_max
        #: bridge the gaps between a coarsely sampled profile's points for the neighbour lookups
        #: (:func:`gap_filled`)
        self.bridge_gaps = bridge_gaps
        self.bridge_median_gap = bridge_median_gap
        self.bridge_max_gaps = bridge_max_gaps
        #: the comb version this estimator was built from (:mod:`.comb_versions`), None when it
        #: was built with explicit settings
        self.version = version
        #: with ``ladder_span_div``, a charge z reads its neighbours z +/- 1 .. K with
        #: K = min(``ladder_span_max``, max(len(neighbours), z // ladder_span_div))
        self.ladder_span_div = ladder_span_div
        self.ladder_span_max = ladder_span_max
        self.neighbours = neighbours
        self.window = window
        self.min_snr = min_snr
        self.backend = "comb"
        self.model_path = None
        #: with an instrument model, charges are read from resolved isotope spacing wherever the
        #: instrument resolves 1.00336/z at that m/z (see :meth:`isotope_charges`)
        self.instrument = instrument
        self.isotope_resolution_factor = isotope_resolution_factor
        self.isotope_agreement = isotope_agreement
        #: an isotope reading also needs the neighbour to hold an isotope peak's share of the
        #: bin's height (:func:`lcmsdeconv.nn.features.isotope_reading`, ``intensity``)
        self.isotope_neighbour_share = isotope_neighbour_share
        #: the highest charge read from isotope spacing (the ladder comb reads up to ``z_max``)
        self.isotope_z_max = isotope_z_max

    @classmethod
    def from_profile(cls, prof: dict, z_max: int, instrument=None,
                     isotope_neighbour_share: bool = False) -> CombPredictor:
        """The estimator of a comb version's profile (:func:`.comb_versions.profile`), reading
        charges up to ``z_max`` (the method's upper charge) and the profile's ladder cap."""
        s = prof["settings"]
        comb = cls(z_max=max(1, min(int(z_max), int(s["ladder_z_cap"]))),
                   neighbours=tuple(s["neighbours"]), min_snr=float(s["min_snr"]),
                   instrument=instrument,
                   isotope_resolution_factor=float(s["isotope_resolution_factor"]),
                   isotope_agreement=float(s["isotope_agreement"]),
                   isotope_neighbour_share=isotope_neighbour_share,
                   isotope_z_max=int(s["isotope_z_cap"]),
                   ladder_span_div=s["ladder_span_div"], ladder_span_max=int(s["ladder_span_max"]),
                   bridge_gaps=bool(s["bridge_gaps"]),
                   bridge_median_gap=float(s["bridge_median_gap"]),
                   bridge_max_gaps=float(s["bridge_max_gaps"]), version=prof.get("version"))
        comb.ladder_z_cap = int(s["ladder_z_cap"])
        return comb

    def settings(self) -> dict:
        """This estimator's settings as a profile holds them (:mod:`.comb_versions`)."""
        return {"ladder_z_cap": int(getattr(self, "ladder_z_cap", self.z_max)),
                "neighbours": [int(k) for k in self.neighbours],
                "ladder_span_div": self.ladder_span_div,
                "ladder_span_max": int(self.ladder_span_max),
                "bridge_gaps": bool(self.bridge_gaps),
                "bridge_median_gap": float(self.bridge_median_gap),
                "bridge_max_gaps": float(self.bridge_max_gaps), "min_snr": float(self.min_snr),
                "isotope_z_cap": int(self.isotope_z_max),
                "isotope_resolution_factor": float(self.isotope_resolution_factor),
                "isotope_agreement": float(self.isotope_agreement)}

    def predict_grid(self, grid: LogMzGrid, intensity: np.ndarray, noise_sigma: float) -> ChargePrediction:
        B = intensity.size
        top1_z = np.zeros(B, dtype=np.int16)
        top1_p = np.zeros(B, dtype=np.float32)
        top2_z = np.zeros(B, dtype=np.int16)
        top2_p = np.zeros(B, dtype=np.float32)
        apex = np.zeros(B, dtype=np.float32)

        ns = max(noise_sigma, 1e-9)
        s = np.clip(np.log10(1.0 + np.clip(intensity, 0, None) / ns), 0.0, 5.0)
        active = intensity > self.min_snr * ns
        if not active.any():
            return ChargePrediction(top1_z, top1_p, top2_z, top2_p, apex, noise_sigma)

        # neighbours are read on the spectrum with the gaps between its samples bridged
        sn = (gap_filled(s, self.bridge_median_gap, self.bridge_max_gaps) if self.bridge_gaps
              else s)
        best = np.zeros(B)
        second = np.zeros(B)
        for z in range(1, self.z_max + 1):
            acc = np.zeros(B)
            n = 0
            ks = self.neighbours
            if self.ladder_span_div:
                kmax = min(self.ladder_span_max, max(len(ks), z // self.ladder_span_div))
                ks = tuple(range(1, kmax + 1))
            for k in ks:
                for zz in (z + k, z - k):
                    if zz < 1:
                        continue
                    shift = int(round(np.log(z / zz) / grid.step))
                    if shift == 0 or abs(shift) >= B:
                        continue
                    acc += shifted(sn, shift)
                    n += 1
            if n == 0:
                continue
            ev = s * (acc / n)
            better = ev > best
            second[better] = best[better]
            top2_z[better] = top1_z[better]
            best[better] = ev[better]
            top1_z[better] = z
            between = (~better) & (ev > second)
            second[between] = ev[between]
            top2_z[between] = z

        total = best + second + 1e-12
        top1_p = (best / total).astype(np.float32)
        top2_p = (second / total).astype(np.float32)
        top1_z[~active] = 0
        top1_p[~active] = 0.0
        top2_z[~active] = 0
        top2_p[~active] = 0.0

        if self.instrument is not None:
            zi, conf = self.isotope_charges(grid, s, active, intensity)
            use = zi > 0
            # resolved isotope spacing is direct evidence of the charge; it overrides the ladder
            # comb, whose evidence is weakest exactly where isotopes are easiest to resolve (low
            # charge states, few neighbours in the window)
            top2_z[use] = np.where(top1_z[use] != zi[use], top1_z[use], top2_z[use])
            top2_p[use] = np.where(top1_z[use] != zi[use], 1.0 - conf[use], top2_p[use])
            top1_z[use] = zi[use]
            top1_p[use] = conf[use]

        # apex map: local maxima of the measured signal
        mid = intensity[1:-1]
        ismax = (mid >= intensity[:-2]) & (mid > intensity[2:]) & (mid > self.min_snr * ns)
        apex[1:-1] = ismax.astype(np.float32)
        return ChargePrediction(top1_z, top1_p, top2_z, top2_p, apex, noise_sigma)


    def isotope_charges(self, grid: LogMzGrid, s: np.ndarray, active: np.ndarray,
                        intensity: np.ndarray | None = None):
        """Charge per bin from resolved isotope spacing: (charge or 0, confidence).

        For each charge z whose isotope spacing 1.00336/z the instrument resolves at a bin's m/z,
        the evidence is the bin's log-SNR times the mean log-SNR one spacing either side. A z
        envelope also scores at the divisors of z (two or more isotopes away) but not at 2z,
        whose half-spacing positions fall between its peaks; the largest charge scoring within
        ``isotope_agreement`` of the best is therefore the answer
        (:func:`lcmsdeconv.nn.features.isotope_reading`, which the charge network's isotope
        channels share). It counts only where the neighbours carry a real share of the bin's
        signal (best evidence at least a quarter of the bin's own log-SNR squared), and, with
        ``isotope_neighbour_share`` and the signal on its linear scale (``intensity``), an
        isotope peak's share of its height.
        """
        B = s.size
        zout = np.zeros(B, dtype=np.int16)
        conf = np.zeros(B, dtype=np.float32)
        idx = np.nonzero(active)[0]
        if idx.size == 0:
            return zout, conf
        zraw, best_all = isotope_reading(grid, s, active, self.instrument,
                                         min(self.z_max, self.isotope_z_max),
                                         self.isotope_resolution_factor, self.isotope_agreement,
                                         intensity if self.isotope_neighbour_share else None)
        chosen = zraw[idx]
        best = best_all[idx]
        strong = best >= 0.25 * s[idx] ** 2  # neighbours carry a real share of the bin's signal
        chosen[~strong] = 0
        zout[idx] = chosen
        conf[idx] = np.where(chosen > 0, 0.9, 0.0)
        return zout, conf


def make_predictor(model_path: str | None, providers=None, z_max: int = 60, instrument=None,
                   isotope_neighbour_share: bool = False):
    """Return a network predictor, or the comb estimator when the model names it.

    ``model_path`` of ``"comb"`` (or ``"none"``, ``"classical"``) is the latest comb version,
    ``"comb@v1"`` and the like a given one, a ``.json`` path a comb profile file
    (:mod:`.comb_versions`); ``None`` uses the bundled model and falls back to the latest comb
    if no model is installed. ``z_max`` is the method's upper charge (the comb reads up to it and
    its version's cap). ``instrument`` turns on the comb's isotope-spacing charges and is handed
    to a network too, whose isotope-charge input channels (if it has them) need its resolving
    power.
    """
    from ..nn.infer import ChargePredictor, bundled_model_path
    from . import comb_versions

    if model_path is None and bundled_model_path() is not None:
        return ChargePredictor(model_path, providers=providers, instrument=instrument)
    if comb_versions.is_comb(model_path):
        return CombPredictor.from_profile(comb_versions.profile(model_path), z_max,
                                          instrument=instrument,
                                          isotope_neighbour_share=isotope_neighbour_share)
    return ChargePredictor(model_path, providers=providers, instrument=instrument)

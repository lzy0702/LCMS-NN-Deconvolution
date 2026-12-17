"""Core data model shared by all stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ._compat import trapezoid


@dataclass
class Spectrum:
    """One MS frame."""

    mz: np.ndarray
    #: the file readers give single precision (what the vendors' files and mzML's 32-bit arrays
    #: hold), whatever the file format; every sum over a frame's intensities is taken in double
    #: precision, so a run reads the same from a vendor file and from a converted copy of it
    intensity: np.ndarray
    rt: float  # minutes
    polarity: int = 1  # +1 / -1
    ms_level: int = 1
    scan_id: str = ""
    index: int = -1
    is_profile: bool | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    #: False where the file stated no polarity for the scan (no polarity tag): a reader gives such
    #: a scan polarity +1, as the readers always have, and :func:`lcmsdeconv.process.process_run`
    #: gives it the polarity stated for untagged scans (``assume_polarity``), refusing the run
    #: where none is stated (:mod:`lcmsdeconv.core.polarity`). True for every scan whose polarity
    #: the file states, and for every Spectrum made otherwise
    polarity_tagged: bool = True

    @property
    def tic(self) -> float:
        return float(np.sum(self.intensity, dtype=np.float64))

    @property
    def base_peak(self) -> float:
        return float(np.max(self.intensity)) if self.intensity.size else 0.0

    def sliced(self, mz_min: float | None, mz_max: float | None) -> Spectrum:
        lo = 0 if mz_min is None else int(np.searchsorted(self.mz, mz_min))
        hi = self.mz.size if mz_max is None else int(np.searchsorted(self.mz, mz_max, side="right"))
        return Spectrum(
            self.mz[lo:hi], self.intensity[lo:hi], self.rt, self.polarity, self.ms_level,
            self.scan_id, self.index, self.is_profile, dict(self.meta), self.polarity_tagged,
        )


@dataclass
class Chromatogram:
    time: np.ndarray  # minutes
    intensity: np.ndarray
    name: str = "TIC"
    # tic | bpc | uv | eic | deic | other, or the LC's sensors, never a detector trace:
    # pressure | flow | temperature
    kind: str = "tic"
    unit: str = "counts"
    meta: dict[str, Any] = field(default_factory=dict)

    def sliced(self, t0: float, t1: float) -> Chromatogram:
        m = (self.time >= t0) & (self.time <= t1)
        return Chromatogram(self.time[m], self.intensity[m], self.name, self.kind, self.unit, dict(self.meta))

    def value_at(self, t: float) -> float:
        return float(np.interp(t, self.time, self.intensity))


def pick_uv(traces: list[Chromatogram], channel: str | None = None) -> int | None:
    """The index, in ``traces``, of the UV trace processing integrates: the first one attached
    to the run as a file of its own (``meta["attached"]``: the user named it for this run, so
    it holds over the method's channel), else the first named ``channel``, else the first UV
    trace; None without a UV trace."""
    uvs = [i for i, c in enumerate(traces) if c.kind == "uv"]
    if not uvs:
        return None
    attached = next((i for i in uvs if traces[i].meta.get("attached")), None)
    if attached is not None:
        return attached
    return next((i for i in uvs if traces[i].name == channel), uvs[0])


@dataclass
class Run:
    """An LC-MS run: MS1 frames plus detector chromatograms (UV etc.)."""

    spectra: list[Spectrum]
    chromatograms: dict[str, Chromatogram] = field(default_factory=dict)
    name: str = ""
    source: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------- properties
    @property
    def rts(self) -> np.ndarray:
        return np.array([s.rt for s in self.spectra], dtype=float)

    @property
    def polarities(self) -> list[int]:
        return sorted({s.polarity for s in self.spectra})

    def polarity_tags(self) -> dict[str, int]:
        """The run's scans by polarity tag: those the file tags positive, those it tags negative,
        and those it states no polarity for (``Spectrum.polarity_tagged`` False)."""
        out = {"positive": 0, "negative": 0, "untagged": 0}
        for s in self.spectra:
            key = ("untagged" if not s.polarity_tagged
                   else "positive" if s.polarity > 0 else "negative")
            out[key] += 1
        return out

    def windowed(self, start: float, end: float) -> Run:
        """The run within [start, end] minutes: the scans in it (the same Spectrum objects) and
        every chromatogram cut to it; ``meta`` is shared."""
        return Run([s for s in self.spectra if start <= s.rt <= end],
                   {k: c.sliced(start, end) for k, c in self.chromatograms.items()},
                   self.name, self.source, self.meta)

    def frames(self, polarity: int | None = None, rt_range: tuple[float, float] | None = None) -> list[Spectrum]:
        out = self.spectra
        if polarity is not None:
            out = [s for s in out if s.polarity == polarity]
        if rt_range is not None:
            out = [s for s in out if rt_range[0] <= s.rt <= rt_range[1]]
        return out

    def tic(self, polarity: int | None = None) -> Chromatogram:
        fr = self.frames(polarity)
        t = np.array([s.rt for s in fr])
        y = np.array([s.tic for s in fr])
        return Chromatogram(t, y, "TIC", "tic")

    def bpc(self, polarity: int | None = None) -> Chromatogram:
        fr = self.frames(polarity)
        t = np.array([s.rt for s in fr])
        y = np.array([s.base_peak for s in fr])
        return Chromatogram(t, y, "BPC", "bpc")

    def uv_traces(self) -> list[Chromatogram]:
        return [c for c in self.chromatograms.values() if c.kind == "uv"]

    def processing_uv(self, channel: str | None = None) -> Chromatogram | None:
        """The UV trace processing integrates (:func:`pick_uv`): a UV file attached to the run
        (``meta["attached"]``, :func:`lcmsdeconv.io.mzml.attach_uv_csv`), else the one named
        ``channel`` (``acquisition.uv_channel``), else the first; None without a UV trace."""
        traces = list(self.chromatograms.values())
        i = pick_uv(traces, channel)
        return None if i is None else traces[i]

    def eic(self, mz_lo: float, mz_hi: float, polarity: int | None = None) -> Chromatogram:
        fr = self.frames(polarity)
        t = np.array([s.rt for s in fr])
        y = np.empty(len(fr))
        for i, s in enumerate(fr):
            lo = np.searchsorted(s.mz, mz_lo)
            hi = np.searchsorted(s.mz, mz_hi, side="right")
            y[i] = float(np.sum(s.intensity[lo:hi], dtype=np.float64))
        return Chromatogram(t, y, f"EIC {mz_lo:.3f}-{mz_hi:.3f}", "eic")

    def sum_frames(self, frames: list[Spectrum]) -> Spectrum:
        """Sum spectra onto a common m/z axis.

        Frames that share one axis are added point by point. Otherwise the sum lives on the
        union of all frames' m/z points, where each profile frame is read by linear
        interpolation within its own segments and contributes nothing inside its gaps
        (:func:`lcmsdeconv.core.profile.profile_on_axis`): vendor-thresholded scans hold no
        signal there, and every point any frame measured is kept. Centroided frames add their
        peaks at their own positions. When the scans are calibrated one by one, their points
        do not coincide and the union holds several points per scan spacing, more where more
        scans measured; anything reading spacings off it must take them from the scans
        (``envelope_discontinuous`` does). The frames themselves are kept in ``meta["frames"]``: a
        grid view is built by resampling each of them (``spectrum_to_grid(..., frames=...)``),
        because the union of many scans' axes is too irregular to tell its gaps apart, and the
        decoder reads from them whether a species' charge states co-elute
        (:mod:`lcmsdeconv.deconv.coelution`).

        The browser's View worker repeats this sum (``web/app/src/spectrum_core.js``) when a
        species' spectrum (:func:`lcmsdeconv.views.average_spectrum`) is zoomed: the two change
        together, held by its parity test against this one
        (``web/app/tests/spectrum_core.test.mjs``).
        """
        from .profile import profiles_on_union

        if not frames:
            raise ValueError("No frames to sum")
        ref = frames[0]
        # the very same points: axes calibrated a few ppm apart are not one axis (allclose's
        # default 10 ppm would add them index by index and move every peak)
        same_axis = all(f.mz.size == ref.mz.size and np.array_equal(f.mz, ref.mz)
                        for f in frames[1:])
        if same_axis:
            total = np.sum([f.intensity for f in frames], axis=0, dtype=np.float64)
            mz = ref.mz.copy()
        else:
            ref = max(frames, key=lambda f: f.mz.size)
            mz = np.unique(np.concatenate([np.asarray(f.mz, dtype=float) for f in frames]))
            total = profiles_on_union([(f.mz, f.intensity) for f in frames
                                       if f.is_profile is not False], mz)
            for f in frames:
                if f.is_profile is False:
                    idx = np.clip(np.searchsorted(mz, f.mz), 0, mz.size - 1)
                    np.add.at(total, idx, f.intensity)
        rt = float(np.mean([f.rt for f in frames]))
        meta = {"n_frames": len(frames), "rt_range": (frames[0].rt, frames[-1].rt),
                "frames": list(frames)}
        return Spectrum(mz, total.astype(np.float32), rt, ref.polarity, 1, "sum", -1, ref.is_profile,
                        meta)


# ---------------------------------------------------------------- deconvolution results
def join_confirmed(a: set[int] | None, a_charges, b: set[int] | None, b_charges) -> set[int] | None:
    """The confirmed charge states (``confirmed_charges``) of two pieces of one species joined:
    the union, a piece without a record counting every state it has (``a_charges``,
    ``b_charges``); None where neither has a record."""
    if a is None and b is None:
        return None
    return ({int(z) for z in a_charges} if a is None else set(a)) | (
        {int(z) for z in b_charges} if b is None else set(b))


#: the flag of a component kept on its own base envelopes, its adduct columns on a stronger
#: species' envelopes left out (:func:`lcmsdeconv.deconv.refine.drop_shared_evidence` with
#: ``own_states``); carried from the region's fit to the species
SHARED_ADDUCTS_FLAG = "adduct columns on a stronger species' envelopes left out"


#: the flag of a component whose adduct columns held more than its base form can carry and of
#: the species those columns were counted as (:func:`lcmsdeconv.deconv.refine.bound_adduct_columns`,
#: where the species' flag goes on with the state and the mass it was taken from); carried from
#: the region's fit to the species
ADDUCT_BOUND_FLAG = "adduct columns above the region's adduct ratio counted as a species"


def charge_text(charges) -> str:
    """Charge states as tables show them: runs as ranges ("3-6"), gaps kept ("2-3, 5")."""
    zs = sorted({int(z) for z in charges})
    runs: list[list[int]] = []
    for z in zs:
        if runs and z == runs[-1][1] + 1:
            runs[-1][1] = z
        else:
            runs.append([z, z])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


@dataclass
class Component:
    """One deconvolved species in one spectrum (base + adduct states aggregated)."""

    mass: float
    intensity: float
    mass_type: str = "average"  # average | mono
    charges: dict[int, float] = field(default_factory=dict)
    adducts: dict[str, float] = field(default_factory=dict)  # state label -> intensity
    score: float = 0.0
    mass_spread_ppm: float = 0.0
    compound_class: str = "peptide"
    flags: list[str] = field(default_factory=list)
    id: int = -1
    #: fitted coefficient of every (charge, adduct-state label) envelope; used to decide whether
    #: a weaker component's envelopes are already explained by a stronger one
    columns: dict[tuple[int, str], float] = field(default_factory=dict, repr=False)
    #: the shift (ln mass) that aligns the class's isotope pattern with this species' resolved
    #: isotopologues; its templates are built at mass * exp(template_shift)
    template_shift: float = 0.0
    #: whether :func:`lcmsdeconv.deconv.refine.align_candidate` placed the templates on a tooth
    #: of the species' own isotope comb (:func:`lcmsdeconv.deconv.refine.report_comb_masses`)
    comb_placed: bool = False
    #: the monoisotopic reading of the component (:func:`lcmsdeconv.deconv.mono.decide`; set by
    #: :func:`lcmsdeconv.deconv.mono.read_components`, shared by its per-scan copies)
    mono: dict | None = field(default=None, repr=False)
    #: the standard error of each adduct state's amount in ``adducts`` (a per-scan template fit's:
    #: :meth:`lcmsdeconv.features.quantify.TemplateBank.quantify`), every column of the component,
    #: read or not; empty where not measured
    adduct_sigma: dict[str, float] = field(default_factory=dict, repr=False)
    #: the charge states measured as this species' own envelopes (the decoder's gate passed them
    #: or :func:`lcmsdeconv.deconv.refine.observed_charges` added them;
    #: :func:`lcmsdeconv.deconv.refine.own_charges`), as opposed to every state in ``charges``:
    #: a voted state the gate rejected stays in the fit, so that its signal is not left over for
    #: a false species, and may hold another species' ions. None where there is no gate record
    #: (every fitted state then counts)
    confirmed_charges: set[int] | None = field(default=None, repr=False)
    #: fitted from a candidate that passed the decoder's gate only by one of its relaxed tests
    #: (``lcmsdeconv.deconv.decode.Candidate.relaxed``): the steps after the fit leave it no
    #: adduct column on another component's envelopes
    #: (:func:`lcmsdeconv.deconv.refine.drop_coincident_adducts`)
    relaxed: bool = field(default=False, repr=False)

    @property
    def charge_range(self) -> tuple[int, int]:
        if not self.charges:
            return (0, 0)
        return (min(self.charges), max(self.charges))

    def adduct_fractions(self) -> dict[str, float]:
        tot = sum(self.adducts.values())
        if tot <= 0:
            return {}
        return {k: v / tot for k, v in self.adducts.items()}

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mass": self.mass,
            "mass_type": self.mass_type,
            "intensity": self.intensity,
            "charges": {int(k): float(v) for k, v in self.charges.items()},
            "adducts": {k: float(v) for k, v in self.adducts.items()},
            "score": self.score,
            "mass_spread_ppm": self.mass_spread_ppm,
            "compound_class": self.compound_class,
            "flags": list(self.flags),
        }


@dataclass
class FrameResult:
    rt: float
    polarity: int
    components: list[Component]
    noise_sigma: float = 0.0
    residual_fraction: float = 0.0
    saturation_flags: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rt": self.rt,
            "polarity": self.polarity,
            "noise_sigma": self.noise_sigma,
            "residual_fraction": self.residual_fraction,
            "saturation_flags": list(self.saturation_flags),
            "components": [c.to_dict() for c in self.components],
        }


@dataclass
class AdductFormRecord:
    """An adduct form a run identified, recorded with its parent
    (:func:`lcmsdeconv.features.annotate.identified_adduct_forms` lists a run's): ``how`` is
    "fitted" (one of the parent's own adduct columns), "folded" (a species reported apart whose
    traces were counted with the parent's, :func:`lcmsdeconv.features.link.fold_adduct_forms`) or
    "marked" (a species listed apart as the parent's form,
    :func:`lcmsdeconv.features.annotate.mark_adduct_forms`). ``amount`` is the form's total over
    its own columns and ``amount_base`` its own base column, integrated as
    :attr:`Species.total_intensity` is; ``labels`` the amount it brought under each of the
    parent's adduct labels (a folded form's own adduct columns count as the combined state).
    ``id`` is the form species' id (None for a fitted column); ``pieces`` the ids of the forms
    joined into it where the parent's pieces were merged. ``read_off`` is the offset (Da) of a form
    identified one isotope off its state ("+1.00 Da"), ``ambiguous`` / ``contested`` say why it
    is left out of the parent's merged amount, where it is."""

    parent: int
    adduct: str
    how: str
    id: int | None = None
    mass: float | None = None
    mass_type: str = "average"
    mass_average: float | None = None
    mass_mono: float | None = None
    rt_apex: float | None = None
    amount: float = 0.0
    amount_base: float = 0.0
    labels: dict[str, float] = field(default_factory=dict)
    charges: dict[int, float] = field(default_factory=dict)
    region_id: int = -1
    flags: list[str] = field(default_factory=list)
    pieces: list[int] = field(default_factory=list)
    #: the identification: the mass difference matched, the tolerance it was matched within (Da),
    #: whether that was the tolerance of a form read apart (an identify-only state)
    delta: float | None = None
    tolerance: float | None = None
    read_apart: bool = False
    read_off: str | None = None
    ambiguous: str | None = None
    contested: str | None = None
    #: the form's monoisotopic readings, as :attr:`Species.mono_readings` (its masses are set from
    #: them where the parent's are, :func:`lcmsdeconv.process.apply_mass_type`)
    mono_readings: list = field(default_factory=list, repr=False)
    #: the parts of it split off as species isobaric with the form
    #: (:func:`lcmsdeconv.features.isobaric.split_isobaric_forms`): [{"species", "label",
    #: "amount"}]; its ``amount`` and ``labels`` are what is left
    split_off: list = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = self._to_dict()
        if self.split_off:  # only where a split took part of it
            d["split_off"] = [dict(x) for x in self.split_off]
        return d

    def _to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "parent": self.parent, "adduct": self.adduct, "how": self.how,
                "mass": self.mass, "mass_type": self.mass_type,
                "mass_average": self.mass_average, "mass_mono": self.mass_mono,
                "rt_apex": self.rt_apex, "amount": self.amount, "amount_base": self.amount_base,
                "charges": {int(k): float(v) for k, v in self.charges.items()},
                "region_id": self.region_id, "pieces": list(self.pieces),
                "delta": self.delta, "tolerance": self.tolerance, "read_apart": self.read_apart,
                "read_off": self.read_off, "ambiguous": self.ambiguous,
                "contested": self.contested, "flags": list(self.flags)}


@dataclass
class Species:
    """A deconvolved neutral species traced across retention time."""

    id: int
    mass: float
    mass_type: str
    polarity: int
    compound_class: str
    time: np.ndarray
    intensity: np.ndarray  # deconvolved EIC
    adduct_intensity: dict[str, np.ndarray] = field(default_factory=dict)
    charges: dict[int, float] = field(default_factory=dict)
    score: float = 0.0
    mass_spread_ppm: float = 0.0
    flags: list[str] = field(default_factory=list)
    region_id: int = -1
    annotations: list[str] = field(default_factory=list)
    name: str = ""
    #: the charge states confirmed as the species' own (:attr:`Component.confirmed_charges`,
    #: joined over its scans, pieces and folded adduct forms by :func:`join_confirmed`); None
    #: where there is no record
    confirmed_charges: set[int] | None = field(default=None, repr=False)
    #: the record of the isotope-peak test of its charge states
    #: (:func:`lcmsdeconv.features.charge_check.check_species`); None where it was not run
    charge_check: dict | None = field(default=None, repr=False)
    #: the id of the stronger co-eluting species this one is an adduct form of, and the adduct
    #: state that separates them ("+2TPAO")
    #: (:func:`lcmsdeconv.features.annotate.mark_adduct_forms`)
    adduct_form_of: int | None = None
    adduct_form: str = ""
    #: the monoisotopic reading of the species (:func:`lcmsdeconv.deconv.mono.combine` of its
    #: pieces' readings, set by :func:`lcmsdeconv.process.apply_mass_type`; before that, its
    #: strongest component's)
    mono: dict | None = field(default=None, repr=False)
    #: every piece's reading with its amount and polarity, [(reading, amount, polarity)]: the
    #: components linked into it and those of the pieces merged with it (the same molecule read
    #: in another region or polarity; not its adduct forms)
    mono_readings: list = field(default_factory=list, repr=False)
    #: its average mass (always) and its monoisotopic mass (where it is read reliably, else None
    #: with ``mass_mono_reason``), set by :func:`lcmsdeconv.process.apply_mass_type`; ``mass`` is
    #: the one ``mass_type`` names
    mass_average: float | None = None
    mass_mono: float | None = None
    mass_mono_reason: str | None = None
    #: the adduct forms reported apart and folded into this species
    #: (:func:`lcmsdeconv.features.link.fold_adduct_forms`), one record each; their traces are
    #: in ``intensity`` and ``adduct_intensity``
    folded_forms: list[AdductFormRecord] = field(default_factory=list, repr=False)
    #: how :func:`lcmsdeconv.features.annotate.mark_adduct_forms` identified this species as
    #: another's form (tolerance, read apart, delta, read one isotope off), where it did
    form_match: dict | None = field(default=None, repr=False)
    #: the adduct forms left out of its merged amount and why
    #: (:func:`lcmsdeconv.features.annotate.merged_amount_guards`): {label or form id: reason}
    kept_out: dict = field(default_factory=dict, repr=False)
    #: the flags the last :func:`lcmsdeconv.features.annotate.mark_adduct_forms` added (a mark
    #: made again replaces them)
    mark_flags: list = field(default_factory=list, repr=False)
    #: per scan, the standard error of each form's reading in ``adduct_intensity`` (the per-scan
    #: template fit's noise model, :func:`lcmsdeconv.features.quantify.column_sigma`); 0 at a scan
    #: without a reading; empty where the fit did not measure it. Not written
    adduct_sigma: dict[str, np.ndarray] = field(default_factory=dict, repr=False)
    #: (the parent's id, the adduct form's label) this species was split from: a species isobaric
    #: with that form of the parent, told apart by its elution profile
    #: (:func:`lcmsdeconv.features.isobaric.split_isobaric_forms`); None for every other species
    isobaric_with: tuple[int, str] | None = None
    #: the split's record where ``isobaric_with`` is set: the form's amount before and after the
    #: split (``form_amount_before``, ``form_amount_after``) and the test that split it
    isobaric_record: dict = field(default_factory=dict, repr=False)
    #: the ion that carried its charges (``deconvolution.charge_carrier`` for its polarity; H,
    #: the proton, unless the method names another): its ions' m/z are M / z plus that ion's
    #: mass (:func:`lcmsdeconv.chem.adducts.carrier_mass`). Written where it is not H
    charge_carrier: str = "H"

    @property
    def total_intensity(self) -> float:
        return float(trapezoid(self.intensity, self.time)) if self.time.size > 1 else float(np.sum(self.intensity))

    @property
    def base_intensity(self) -> float:
        """The base form's part of ``total_intensity``, integrated the same way: all of it when
        no adduct forms were resolved, none when only adducted forms were."""
        if not self.adduct_intensity:
            return self.total_intensity
        y = self.adduct_intensity.get("base")
        if y is None:
            return 0.0
        return float(trapezoid(y, self.time)) if self.time.size > 1 else float(np.sum(y))

    @property
    def rt_apex(self) -> float:
        """Retention time of the highest scan, read on the base form when adduct forms were
        resolved and the base form carries a tenth of the species or more: which adduct forms a
        region resolves differs from region to region, so a species split over two regions can
        carry its adducts on one side only. A species that is nearly all adduct columns (an
        adducted form reported apart) is read on all its forms: a stray base reading would set
        its apex."""
        if not self.time.size:
            return float("nan")
        y = self.adduct_intensity.get("base")
        if (y is None or np.shape(y) != self.time.shape
                or self.base_intensity < 0.1 * self.total_intensity):
            y = self.intensity
        return float(self.time[int(np.argmax(y))])

    @property
    def max_intensity(self) -> float:
        return float(np.max(self.intensity)) if self.intensity.size else 0.0

    def adduct_fractions(self) -> dict[str, float]:
        """Each form's share of the species, integrated as ``total_intensity`` is."""
        if self.time.size > 1:
            tot = {k: float(trapezoid(v, self.time)) for k, v in self.adduct_intensity.items()}
        else:
            tot = {k: float(np.sum(v)) for k, v in self.adduct_intensity.items()}
        s = sum(tot.values())
        return {k: v / s for k, v in tot.items()} if s > 0 else {}

    def listed_charges(self) -> list[int]:
        """The charge states tables list for the species: those with a fitted amount that were
        confirmed as its own. Where the isotope-peak test was made (``charge_check``), its
        reference state and the states that passed it; a state it could not test, and every
        state where it was not made, by the decoder's record (``confirmed_charges``: its own
        envelope; every state where there is no record). Every state with a fitted amount where
        none of them is left."""
        fitted = sorted(int(z) for z, v in self.charges.items() if v > 0)
        gate = self.confirmed_charges
        states = None
        if self.charge_check and self.charge_check.get("status") == "tested":
            states = {int(z): st.get("status") for z, st in self.charge_check["states"].items()}
        own = []
        for z in fitted:
            status = states.get(z) if states is not None else None
            if status in ("reference", "confirmed"):
                own.append(z)
            elif status != "not confirmed" and (gate is None or z in gate):
                own.append(z)
        return own or fitted

    def charge_check_dict(self) -> dict | None:
        """``charge_check`` as results.json writes it (charge states as text keys)."""
        if self.charge_check is None:
            return None
        d = dict(self.charge_check)
        d["states"] = {str(int(z)): dict(st) for z, st in sorted(d.get("states", {}).items())}
        return d

    def unconfirmed_charges(self) -> list[int]:
        """The charge states the fit gave an amount that are not listed
        (:meth:`listed_charges`): fitted so that their signal is not left over, not measured as
        the species' own."""
        listed = set(self.listed_charges())
        return sorted(int(z) for z, v in self.charges.items() if v > 0 and int(z) not in listed)

    def unconfirmed_charge_share(self) -> float:
        """The share of the fitted amount (over charge states) on :meth:`unconfirmed_charges`."""
        tot = sum(v for v in self.charges.values() if v > 0)
        if tot <= 0:
            return 0.0
        rest = set(self.unconfirmed_charges())
        return float(sum(v for z, v in self.charges.items() if v > 0 and int(z) in rest) / tot)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "mass": self.mass,
            "mass_type": self.mass_type,
            "polarity": self.polarity,
            "compound_class": self.compound_class,
            "rt_apex": self.rt_apex,
            "max_intensity": self.max_intensity,
            "total_intensity": self.total_intensity,
            "base_intensity": self.base_intensity,
            "adduct_fractions": self.adduct_fractions(),
            "charges": {int(k): float(v) for k, v in self.charges.items()},
            "score": self.score,
            "mass_spread_ppm": self.mass_spread_ppm,
            "flags": list(self.flags),
            "annotations": list(self.annotations),
            "region_id": self.region_id,
            "adduct_form_of": self.adduct_form_of,
            "adduct_form": self.adduct_form,
            "mass_average": self.mass_average,
            "mass_mono": self.mass_mono,
            "mass_mono_reason": self.mass_mono_reason,
            # of ``charges`` (every state the fit gave an amount): those confirmed as the
            # species' own envelopes, the rest, and the rest's share of the fitted amount
            "charges_confirmed": self.listed_charges(),
            "charges_unconfirmed": self.unconfirmed_charges(),
            "unconfirmed_charge_share": self.unconfirmed_charge_share(),
            # the isotope-peak test of the charge states, where it was run
            **({"charge_check": self.charge_check_dict()} if self.charge_check is not None
               else {}),
            # only where it applies: outputs without a split are as before
            **({"isobaric_with": self.isobaric_with_dict()} if self.isobaric_with is not None
               else {}),
            **({"charge_carrier": self.charge_carrier}
               if self.charge_carrier and self.charge_carrier != "H" else {}),
        }

    def isobaric_with_dict(self) -> dict | None:
        """``isobaric_with`` as results.json writes it: the parent's id, the adduct form's label
        and the form's amount before and after the split (None where the species was not
        split from a form)."""
        if self.isobaric_with is None:
            return None
        rec = self.isobaric_record or {}
        return {"species": int(self.isobaric_with[0]), "adduct_form": self.isobaric_with[1],
                "form_amount_before": rec.get("form_amount_before"),
                "form_amount_after": rec.get("form_amount_after")}


# ---------------------------------------------------------------- chromatographic peaks
@dataclass
class Peak:
    rt: float
    start: float
    end: float
    area: float
    height: float
    width_half: float = 0.0
    symmetry: float = 0.0
    tailing: float = 0.0
    area_pct: float = 0.0
    code: str = "BB"
    baseline_start: float = 0.0
    baseline_end: float = 0.0
    id: int = -1
    name: str = ""
    flags: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def baseline_at(self, t: float) -> float:
        if self.end <= self.start:
            return self.baseline_start
        return self.baseline_start + (self.baseline_end - self.baseline_start) * (t - self.start) / (self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "id": self.id,
            "name": self.name,
            "rt": self.rt,
            "start": self.start,
            "end": self.end,
            "area": self.area,
            "height": self.height,
            "width_half": self.width_half,
            "symmetry": self.symmetry,
            "tailing": self.tailing,
            "area_pct": self.area_pct,
            "code": self.code,
            "flags": list(self.flags),
        }
        return d


@dataclass
class PeakTable:
    peaks: list[Peak]
    signal: str = ""
    area_unit: str = "signal*s"

    def __len__(self) -> int:
        return len(self.peaks)

    def __iter__(self):
        return iter(self.peaks)

    def total_area(self) -> float:
        return float(sum(p.area for p in self.peaks))

    def update_area_pct(self) -> None:
        tot = self.total_area()
        for p in self.peaks:
            p.area_pct = 100.0 * p.area / tot if tot > 0 else 0.0

    def to_dataframe(self) -> pd.DataFrame:
        rows = [p.to_dict() for p in self.peaks]
        cols = ["id", "name", "rt", "start", "end", "area", "height", "width_half", "symmetry", "tailing", "area_pct", "code", "flags"]
        return pd.DataFrame(rows, columns=cols)

    def peak_at(self, t: float) -> Peak | None:
        for p in self.peaks:
            if p.start <= t <= p.end:
                return p
        return None

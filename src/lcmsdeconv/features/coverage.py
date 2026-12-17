"""How much of a spectrum the reported components explain, and what is left unexplained.

A deconvolution reports the species it could fit; nothing in the result says how much of the
spectrum those species account for. This module measures that, per deconvolved region, from what
the fit already computes: the grid view of the region's summed spectrum (``observed``) and what
the fit left of it (``residual``, the view less every fitted envelope, clipped at zero).

* **Explained share** (``explained_pct``): over the bins carrying signal (above
  :data:`SIGNAL_SNR` times the noise level, the basis
  :attr:`lcmsdeconv.core.model.FrameResult.residual_fraction` uses), the share of the intensity
  the fit took away. It is the completeness figure a reader asks for ("the fit explains 93 % of
  this spectrum"), and it is 100 % minus the residual share.
* **Dropped share** (``dropped_pct``): of that explained signal, roughly how much was fitted by
  components the judgement then threw away (harmonic readings, multimers, adduct columns bounded
  or dropped). Those ions are real and belong to a species that is reported, read at another
  charge or under another label, so they are explained; the number is a hint that the fit needed
  readings it did not keep. It is approximate: the fitted envelopes cover bins below the signal
  threshold as well.
* **Unexplained signals** (``signals``): the strongest peak clusters of the residual
  (:func:`unexplained_signals`), each with its m/z, its share of the region's signal, the charge
  its resolved isotope spacing reads (where the instrument resolves them) and the neutral mass
  that charge implies. This is the list to read when an impurity is missing from the result: a
  species the fit did not find leaves its envelope here.

Nothing here changes a fit, an amount or a species: it reads the arrays the fit leaves behind and
reports. The run-level figure (:func:`run_coverage`) is the signal-weighted mean over the
regions, so a region holding most of the ion current decides it.
"""

from __future__ import annotations

import numpy as np

#: a bin carries signal where it stands this many noise levels above zero (as
#: :func:`lcmsdeconv.deconv.refine.refine_frame` judges the residual share)
SIGNAL_SNR = 10.0
#: the spacing of neighbouring isotopologues (Da), as the charge reader uses it
ISOTOPE_SPACING = 1.00235
#: peaks this many bins apart or less are one peak (the residual of a split envelope)
MERGE_BINS = 2
#: at most this many residual peaks are grouped (the strongest; the rest are noise)
MAX_PEAKS = 400
#: a cluster's charge is read where at least this many of its peaks follow one spacing
MIN_ISOTOPE_PEAKS = 2
#: the isotope spacing is matched within this share of itself, and within
#: :data:`TOOTH_TOL_FWHM` peak widths where the instrument's peak width is known
SPACING_TOL = 0.25
TOOTH_TOL_FWHM = 0.5
#: isotope teeth are read only where they stand this many peak widths apart: closer, the residual
#: of a fitted envelope has bumps at any spacing, and a charge read from them means nothing
MIN_SPACING_FWHM = 2.5
#: between two neighbouring teeth the residual must fall below this share of the weaker one: a
#: lattice that picks every n-th tooth of a finer, unresolved comb has signal in between
VALLEY_SHARE = 0.5
#: charges tried when a cluster's isotope spacing is read
MAX_CHARGE_READ = 50
#: a cluster reaches at most this many isotope teeth either side of its strongest peak
MAX_TEETH = 12
#: and breaks off after this many teeth in a row carry nothing
MAX_TOOTH_GAP = 2
#: and at least this share of the positions its teeth span must carry one: the lattice of twice
#: the charge catches every tooth of a cluster with an empty position between each two, and with
#: a stray peak or two it would catch more
MIN_TOOTH_SHARE = 0.7
#: where the isotopes are not resolved, a charge is read from the charge-state series: at least
#: this many consecutive states (one may be missing) whose apexes read one mass within
#: :data:`SERIES_TOL_PPM` (an unresolved apex wanders by an isotope at high charge)
MIN_SERIES_STATES = 4
SERIES_TOL_PPM = 150.0
#: and at least this share of its charge as states: an electrospray envelope spans a fifth of its
#: apex charge or more, while four peaks a few per mille apart in a crowded stretch of m/z read
#: as states near charge 140 by chance
SERIES_MIN_WIDTH = 0.15
#: the charges and the heaviest mass a series is read at, and how far it reaches either side
MAX_SERIES_CHARGE = 150
MAX_SERIES_MASS = 250_000.0
MAX_SERIES_SPAN = 40
#: clusters whose masses agree within this (Da, plus ppm of the mass) are listed as one signal:
#: one species' charge states, read each from its own lightest tooth
SAME_MASS_DA = 2.5
SAME_MASS_PPM = 100.0
#: a mass read from a charge-state series is an apex: on what a fit left of an unresolved envelope
#: it can sit anywhere under it, so it is compared within this (ppm, beside SAME_MASS_DA)
SERIES_SAME_PPM = 400.0
#: a signal on bins where the fit explained at least this share of the intensity stands on an
#: envelope the fit did fit: what is left of it there (a template a little too narrow, an apex a
#: little off), whose charge reading is not to be trusted
ON_FIT_SHARE = 0.5
#: the kinds of signal (:func:`signal_kind`), in the order they are listed
KINDS = ("unreported", "reported", "unread", "on_fit")


def _peaks(residual: np.ndarray, threshold: float) -> tuple[np.ndarray, np.ndarray]:
    """The residual's strongest peaks above ``threshold``: apex bins and integrated intensity.

    A peak is a run of bins above the threshold; runs within :data:`MERGE_BINS` of each other are
    one peak, so that a tooth split by the subtraction is not counted twice. A noisy residual can
    hold tens of thousands of such runs, so only the :data:`MAX_PEAKS` strongest are returned (in
    bin order); the rest carry no cluster worth naming.
    """
    above = residual > threshold
    if not above.any():
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=float)
    idx = np.flatnonzero(above)
    vals = residual[idx]
    cut = np.flatnonzero(np.diff(idx) > MERGE_BINS + 1)
    starts = np.concatenate(([0], cut + 1))
    ends = np.concatenate((cut, [idx.size - 1]))
    sums = np.add.reduceat(vals, starts) if starts.size else np.zeros(0)
    pick = np.arange(starts.size)
    if pick.size > MAX_PEAKS:
        pick = np.sort(np.argsort(sums)[-MAX_PEAKS:])
    apex = np.empty(pick.size, dtype=np.int64)
    for j, k in enumerate(pick):
        bins = idx[starts[k] : ends[k] + 1]
        apex[j] = int(bins[int(np.argmax(residual[bins]))])
    return apex, sums[pick].astype(float)


def _width_u(grid, mz_less_carrier: float, fwhm) -> float | None:
    """The instrument's peak width at a position, in the grid's u (``None`` where not given)."""
    if fwhm is None:
        return None
    mz = mz_less_carrier + grid.carrier
    if mz <= 0 or mz_less_carrier <= 0:
        return None
    return float(np.asarray(fwhm(mz), dtype=float)) / mz_less_carrier


def _read_isotopes(apex: np.ndarray, total: np.ndarray, k: int, grid, used: np.ndarray,
                   fwhm=None, residual: np.ndarray | None = None) -> tuple[int | None, list[int]]:
    """The charge the peaks around peak ``k`` read from their isotope spacing, and the peaks it
    takes.

    Tries every charge up to :data:`MAX_CHARGE_READ` whose isotope spacing the grid holds as
    separate peaks and (where ``fwhm``, the instrument's peak width at an m/z, is given) the
    instrument resolves (:data:`MIN_SPACING_FWHM`), and keeps the one whose teeth catch the most
    intensity; ``None`` where no neighbour sits at an isotope's distance (an envelope the
    instrument does not resolve, or a lone peak). Where the ``residual`` is given, a charge whose
    neighbouring teeth have signal between them is not read (:func:`_valleys`).
    """
    free = np.flatnonzero(~used)
    if free.size < 2:
        return None, [int(k)]
    u = grid.bin_to_u(apex[free])            # ln(m/z - carrier): isotope spacing is 1.00235 / mass
    u0 = float(grid.bin_to_u(apex[k]))
    mz0 = float(np.exp(u0))                  # m/z less the carrier, so z * mz0 is the mass
    width = _width_u(grid, mz0, fwhm)
    best: tuple[float, int, list[int]] | None = None
    for z in range(1, MAX_CHARGE_READ + 1):
        step = ISOTOPE_SPACING / (z * mz0)   # in u, close enough over a few isotopes
        if step < (MERGE_BINS + 2) * grid.step:  # the teeth would merge into one peak
            break
        if width is not None and step < MIN_SPACING_FWHM * width:
            break                            # the instrument does not resolve these teeth
        tol = SPACING_TOL * step
        if width is not None:
            tol = min(tol, max(TOOTH_TOL_FWHM * width, 1.5 * grid.step))
        order = np.round((u - u0) / step)
        near = (np.abs(u - u0 - order * step) <= tol) & (np.abs(order) <= MAX_TEETH)
        take = _connected(free[near], order[near], MAX_TEETH, MAX_TOOTH_GAP)
        if len(take) < MIN_ISOTOPE_PEAKS:
            continue
        kept = set(take)
        orders = [int(o) for o, f in zip(order[near], free[near]) if int(f) in kept]
        if len(take) < MIN_TOOTH_SHARE * (max(orders) - min(orders) + 1):
            continue
        if residual is not None and not _valleys(residual, grid, apex, take, step,
                                                 order[near], free[near], width):
            continue
        got = float(total[take].sum())
        # a charge of 2 z fits every tooth of z as well: it is read only where the teeth
        # between them carry signal too, so a higher charge must catch strictly more
        if best is None or got > best[0] * (1.0 + 1e-6):
            best = (got, z, take)
    if best is None:
        return None, [int(k)]
    return best[1], best[2]


def _valleys(residual: np.ndarray, grid, apex: np.ndarray, take: list[int],
             step: float, orders: np.ndarray, peaks: np.ndarray, width: float | None) -> bool:
    """Whether the residual falls between each two neighbouring teeth of a cluster.

    Between the apexes of teeth ``o`` and ``o + 1``, more than a peak width from either (a
    quarter spacing where the width is not known, and at least two bins: an apex sits anywhere in
    its bin, so the lattice's own positions are a bin off), the residual must stay below
    :data:`VALLEY_SHARE` of the weaker tooth's height. A charge of 2 read on the residual of an
    unresolved envelope at charge 16 catches every eighth tooth of it, with the other seven in
    between.
    """
    by_order = {int(o): int(p) for o, p in zip(orders, peaks) if int(p) in set(take)}
    reach = width if width is not None else 0.25 * step
    margin = max(int(np.ceil(reach / grid.step)), 2)
    for o in sorted(by_order):
        if o + 1 not in by_order:
            continue
        a, b = sorted((int(apex[by_order[o]]), int(apex[by_order[o + 1]])))
        lo, hi = a + margin + 1, b - margin
        if hi <= lo:
            continue                         # nothing between the teeth to look at
        ref = min(float(residual[a]), float(residual[b]))
        if float(residual[lo:hi].max()) > VALLEY_SHARE * ref:
            return False
    return True


def _connected(peaks: np.ndarray, order: np.ndarray, reach: int, max_gap: int) -> list[int]:
    """The peaks whose positions run on from the cluster's strongest (order 0) up to ``reach``
    either side, allowing at most ``max_gap`` missing positions in a row: a lattice that happens
    to catch a far-off peak does not take it into the cluster."""
    by_order = {int(o): int(p) for o, p in sorted(zip(order, peaks), key=lambda t: t[0])}
    if 0 not in by_order:
        return []
    take = [by_order[0]]
    for direction in (1, -1):
        o, gap = direction, 0
        while gap <= max_gap and abs(o) <= reach:
            if o in by_order:
                take.append(by_order[o])
                gap = 0
            else:
                gap += 1
            o += direction
    return take


def _read_series(apex: np.ndarray, total: np.ndarray, k: int, grid,
                 free: np.ndarray) -> tuple[int | None, list[int], list[int], float | None]:
    """The charge-state series peak ``k`` stands in, where its isotopes are not resolved.

    Among the ``free`` peaks (indices), every charge ``z`` up to :data:`MAX_SERIES_CHARGE` (and
    mass :data:`MAX_SERIES_MASS`) is tried: the peaks at ``z * mz / (z + j)`` for the
    neighbouring states ``j``, within :data:`SERIES_TOL_PPM`, connected to ``k`` with at most one
    state missing in a row. The reading with the most states less half its missing ones wins (the
    series of twice the mass at twice the charge catches the same peaks with a gap between each),
    the lower charge on a tie; at least :data:`MIN_SERIES_STATES` states are needed, and
    :data:`SERIES_MIN_WIDTH` of the charge. Returns ``(z, peaks, charges, mass)``: ``k``'s
    charge, the series' peaks and their charges, and the intensity-weighted mass they read;
    ``(None, [k], [], None)`` where no series is found.
    """
    none = (None, [int(k)], [], None)
    if free.size < MIN_SERIES_STATES:
        return none
    u_all = grid.bin_to_u(apex[free])
    order = np.argsort(u_all)
    u_sorted, idx_sorted = u_all[order], free[order]
    u0 = float(grid.bin_to_u(apex[k]))
    mz0 = float(np.exp(u0))
    tol = np.log1p(SERIES_TOL_PPM * 1e-6)
    zs = np.arange(1, MAX_SERIES_CHARGE + 1)
    zs = zs[zs * mz0 <= MAX_SERIES_MASS]
    if zs.size == 0:
        return none
    js = np.arange(-MAX_SERIES_SPAN, MAX_SERIES_SPAN + 1)
    zz = zs[:, None] + js[None, :]           # the neighbouring states' charges
    ok = zz >= 1
    target = np.where(ok, u0 + np.log(zs[:, None] / np.where(ok, zz, 1)), np.inf)
    pos = np.clip(np.searchsorted(u_sorted, target), 1, u_sorted.size - 1)
    left, right = u_sorted[pos - 1], u_sorted[pos]
    nearest = np.where(np.abs(target - left) <= np.abs(right - target), pos - 1, pos)
    hit = ok & (np.abs(u_sorted[nearest] - target) <= tol)
    best = None
    for row, z in enumerate(zs):
        cols = np.flatnonzero(hit[row])
        if cols.size < MIN_SERIES_STATES:
            continue
        peaks = idx_sorted[nearest[row, cols]]
        take = _connected(peaks, js[cols], MAX_SERIES_SPAN, 1)
        if len(take) < MIN_SERIES_STATES or take[0] != int(k):
            continue
        kept = set(take)
        states = {int(p): int(z + j) for p, j in zip(peaks, js[cols]) if int(p) in kept}
        if len(states) < SERIES_MIN_WIDTH * z:
            continue
        span = max(states.values()) - min(states.values()) + 1
        score = len(states) - 0.5 * (span - len(states))
        if best is None or score > best[0] + 1e-9:
            best = (score, int(z), states)
    if best is None:
        return none
    _, z, states = best
    take = list(states)
    w = total[take]
    masses = np.array([states[p] * np.exp(grid.bin_to_u(apex[p])) for p in take])
    mass = float(np.sum(w * masses) / np.sum(w)) if np.sum(w) > 0 else float(masses.mean())
    return z, take, sorted(states.values()), mass


def _same_mass(a: float, b: float, series: bool = False) -> bool:
    ppm = SERIES_SAME_PPM if series else SAME_MASS_PPM
    return abs(a - b) <= SAME_MASS_DA + ppm * 1e-6 * max(abs(a), abs(b))


def unexplained_signals(residual: np.ndarray, grid, noise_sigma: float, denominator: float,
                        max_signals: int = 10, min_share_pct: float = 0.2,
                        snr: float = SIGNAL_SNR, model: np.ndarray | None = None,
                        fwhm=None) -> list[dict]:
    """The strongest clusters of the residual, as the result lists them.

    ``denominator`` is the region's signal the shares are taken of (the observed intensity over
    its signal-bearing bins); ``fwhm`` is the instrument's peak width at an m/z
    (:meth:`lcmsdeconv.chem.instrument.InstrumentModel.fwhm`), which decides where isotopes can
    be read. A peak's charge is read from its resolved isotope spacing
    (:func:`_read_isotopes`, the mass then from the cluster's lightest tooth: with the whole
    envelope there, the monoisotopic mass), else from the charge-state series it stands in
    (:func:`_read_series`, an apex mass); clusters reading one mass (:data:`SAME_MASS_DA`) are
    one signal, the charge states of one species.

    Each record is ``{mz, intensity, pct, z, charges, mass, mass_from, peaks, fitted_share}``:
    the m/z and charge of the signal's strongest cluster, the intensity of all its peaks and
    their share of the region's signal, every charge it was seen at, the neutral mass (``None``,
    with ``z`` and ``mass_from``, where no charge is read), how it was read (``"isotopes"`` or
    ``"series"``), how many peaks it holds, and -- where ``model`` (the fitted envelopes,
    observed less residual) is given -- how much of the signal standing on its own bins the fit
    did explain. A signal whose ``fitted_share`` is high is what the fit left of an envelope it
    did fit; one near zero is signal no fitted envelope stands on.
    """
    thr = max(snr * float(noise_sigma), 0.0)
    residual = np.asarray(residual, dtype=float)
    apex, total = _peaks(residual, thr)
    if apex.size == 0 or denominator <= 0:
        return []
    used = np.zeros(apex.size, dtype=bool)
    clusters: list[dict] = []
    floor = 0.25 * min_share_pct / 100.0 * denominator   # a seed too weak to make the list
    lone: list[int] = []
    for k in np.argsort(total)[::-1]:
        if used[k]:
            continue
        z, take = _read_isotopes(apex, total, int(k), grid, used, fwhm, residual)
        if z is None:
            lone.append(int(k))
            continue
        used[take] = True
        clusters.append({"take": take, "z": int(z), "charges": [int(z)], "from": "isotopes",
                         "mass": z * float(np.exp(grid.bin_to_u(int(min(apex[i]
                                                                         for i in take)))))})
    # the peaks no isotope spacing reads, strongest first: a charge-state series, else alone
    # (a seed no spacing read may be a tooth of a cluster read from a later seed: it is taken)
    lone = [k for k in lone if not used[k]]
    in_series = np.zeros(apex.size, dtype=bool)
    lone_set = np.array(sorted(lone), dtype=np.int64)
    for k in lone:
        if in_series[k]:
            continue
        z = None
        if total[k] >= floor:
            free = lone_set[~in_series[lone_set]]
            z, take, charges, mass = _read_series(apex, total, k, grid, free)
        if z is None:
            in_series[k] = True
            clusters.append({"take": [k], "z": None, "charges": [], "from": None, "mass": None})
            continue
        in_series[take] = True
        clusters.append({"take": take, "z": int(z), "charges": charges, "from": "series",
                         "mass": mass})
    for c in clusters:
        c["amount"] = float(total[c["take"]].sum())
    clusters.sort(key=lambda c: -c["amount"])
    # one species' charge states, each read apart: one signal
    signals: list[dict] = []
    for c in clusters:
        home = None
        if c["mass"] is not None:
            home = next((s for s in signals
                         if s["mass"] is not None and _same_mass(
                             s["mass"], c["mass"], "series" in (s["from"], c["from"]))), None)
        if home is None:
            signals.append(dict(c, take=list(c["take"]), charges=list(c["charges"]),
                                strongest=c["take"][int(np.argmax(total[c["take"]]))]))
        else:
            home["take"].extend(c["take"])
            home["charges"] = sorted(set(home["charges"]) | set(c["charges"]))
            home["amount"] += c["amount"]
    out: list[dict] = []
    for s in signals:
        top = int(apex[s["strongest"]])
        mz_less_carrier = float(np.exp(grid.bin_to_u(top)))
        rec = {"mz": mz_less_carrier + grid.carrier, "intensity": s["amount"],
               "pct": 100.0 * s["amount"] / denominator,
               "z": s["z"], "charges": sorted(s["charges"]),
               "mass": None if s["mass"] is None else float(s["mass"]),
               "mass_from": s["from"], "peaks": len(s["take"])}
        if model is not None:
            fitted = 0.0
            for i in s["take"]:
                b = int(apex[i])
                lo, hi = max(0, b - MERGE_BINS - 2), min(len(model), b + MERGE_BINS + 3)
                fitted += float(np.clip(model[lo:hi], 0.0, None).sum())
            rec["fitted_share"] = (fitted / (fitted + s["amount"])
                                   if fitted + s["amount"] > 0 else 0.0)
        out.append(rec)
    out.sort(key=lambda r: -r["intensity"])
    return [r for r in out if r["pct"] >= min_share_pct][:max_signals]


def coverage_record(observed: np.ndarray, residual: np.ndarray, grid, noise_sigma: float,
                    dropped_intensity: float = 0.0, max_signals: int = 10,
                    min_share_pct: float = 0.2, fwhm=None) -> dict:
    """What one deconvolved spectrum's fit explained, and the signals it left.

    ``{observed, explained_pct, unexplained_pct, dropped_pct, n_signals, signals}``, all over the
    bins carrying signal (see :data:`SIGNAL_SNR`). An empty spectrum gives an empty record
    (``observed`` 0 and no shares), so that a region with nothing in it does not count as
    unexplained.
    """
    obs = np.asarray(observed, dtype=float)
    res = np.asarray(residual, dtype=float)
    sig = obs > SIGNAL_SNR * float(noise_sigma)
    denom = float(obs[sig].sum())
    if not sig.any() or denom <= 0:
        return {"observed": 0.0, "explained_pct": None, "unexplained_pct": None,
                "dropped_pct": None, "n_signals": 0, "signals": []}
    left = float(np.clip(res[sig], 0.0, None).sum())
    unexplained = 100.0 * min(left / denom, 1.0)
    signals = unexplained_signals(res, grid, noise_sigma, denom, max_signals=max_signals,
                                  min_share_pct=min_share_pct,
                                  model=np.clip(obs - res, 0.0, None), fwhm=fwhm)
    return {"observed": denom,
            "explained_pct": 100.0 - unexplained,
            "unexplained_pct": unexplained,
            "dropped_pct": min(100.0, max(0.0, 100.0 * float(dropped_intensity) / denom)),
            "n_signals": len(signals), "signals": signals}


def _species_mass(sp, mass_from: str | None) -> float:
    """The reading of a species to compare a signal's mass with: a series reads an apex (near the
    average mass), an isotope cluster its lightest tooth (the monoisotopic mass where whole)."""
    if mass_from == "series" and getattr(sp, "mass_average", None):
        return float(sp.mass_average)
    if mass_from == "isotopes" and getattr(sp, "mass_mono", None):
        return float(sp.mass_mono)
    return float(sp.mass)


def attach_species(regions: list[dict], species) -> None:
    """Name, for each listed signal with a mass, the nearest reported species of its region.

    A region's species are those of its polarity linked from it or with their apex inside it.
    Each signal gets ``nearest`` (``{id, mass, delta, same}``, the species' id and mass compared,
    the signal's mass less it, and whether they are one mass within :data:`SAME_MASS_DA` and
    :data:`SAME_MASS_PPM`, or :data:`SERIES_SAME_PPM` for a mass a series read; ``None`` where the
    signal has no mass or the region no species) and ``kind`` (:func:`signal_kind`).
    """
    for reg in regions:
        pol, lo, hi = reg.get("polarity"), reg.get("start"), reg.get("end")
        pool = []
        for sp in species or ():
            if getattr(sp, "polarity", None) not in (pol, 0):
                continue
            rt = getattr(sp, "rt_apex", None)
            inside = (lo is not None and hi is not None and rt is not None
                      and lo - 0.05 <= float(rt) <= hi + 0.05)
            if inside or getattr(sp, "region_id", None) == reg.get("region"):
                pool.append(sp)
        for sig in reg.get("signals") or ():
            sig["nearest"] = None
            if sig.get("mass") is not None and pool:
                m = float(sig["mass"])
                best = min(pool, key=lambda sp: abs(_species_mass(sp, sig.get("mass_from")) - m))
                ref = _species_mass(best, sig.get("mass_from"))
                sig["nearest"] = {"id": int(best.id), "mass": ref, "delta": m - ref,
                                  "same": _same_mass(m, ref, sig.get("mass_from") == "series")}
            sig["kind"] = signal_kind(sig)


def signal_kind(sig: dict) -> str:
    """What a listed signal is, as the result says it (one of :data:`KINDS`):

    ``reported``, its mass is a reported species' (what the fit left of it); ``on_fit``, it
    stands on an envelope the fit fitted (:data:`ON_FIT_SHARE`); ``unread``, no charge is read
    for it (a lone peak); ``unreported``, a mass no reported species of its region has -- a
    species the result may have missed.
    """
    near = sig.get("nearest") or {}
    if near.get("same"):
        return "reported"
    if (sig.get("fitted_share") or 0.0) >= ON_FIT_SHARE:
        return "on_fit"
    if sig.get("mass") is None:
        return "unread"
    return "unreported"


def run_coverage(regions: list[dict]) -> dict | None:
    """The run's figure over its regions' records (:func:`coverage_record`, each with its region).

    ``{n_regions, observed, explained_pct, unexplained_pct, dropped_pct, worst, n_signals,
    n_unreported, unreported}``: the shares are weighted by each region's signal, so the regions
    holding the ion current decide them; ``worst`` names the region that left the most
    unexplained (its id, polarity and share); ``unreported`` lists the five strongest signals of
    kind ``unreported`` over all regions (:func:`signal_kind`; read after
    :func:`attach_species`), each with its region, and ``n_unreported`` counts them all. ``None``
    where no region carried signal.
    """
    rows = [r for r in regions if r.get("observed") and r.get("explained_pct") is not None]
    if not rows:
        return None
    total = float(sum(r["observed"] for r in rows))
    if total <= 0:
        return None

    def share(key: str) -> float:
        return float(sum(r["observed"] * (r.get(key) or 0.0) for r in rows) / total)

    worst = max(rows, key=lambda r: r["unexplained_pct"])
    unreported = []
    for r in rows:
        for sig in r.get("signals") or ():
            if (sig.get("kind") or signal_kind(sig)) == "unreported":
                unreported.append({"region": r.get("region"), "polarity": r.get("polarity"),
                                   "rt": r.get("rt"), **{k: sig.get(k) for k in (
                                       "mz", "z", "charges", "mass", "pct", "nearest")}})
    unreported.sort(key=lambda u: -(u.get("pct") or 0.0))
    return {"n_regions": len(rows), "observed": total,
            "explained_pct": share("explained_pct"),
            "unexplained_pct": share("unexplained_pct"),
            "dropped_pct": share("dropped_pct"),
            "worst": {"region": worst.get("region"), "polarity": worst.get("polarity"),
                      "rt": worst.get("rt"), "unexplained_pct": worst["unexplained_pct"]},
            "n_signals": int(sum(len(r.get("signals") or ()) for r in rows)),
            "n_unreported": len(unreported), "unreported": unreported[:5]}

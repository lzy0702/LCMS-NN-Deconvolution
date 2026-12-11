"""iso_dilution.py RESULT_JSON RUN_FILE [N_SPECIES]: the dilution series of iso_dilution_floor.py read scan by scan.
In each scan the reference state is the gauge; a weaker state's isotope peaks are expected at
gauge x (its share of the gauge in the apex scans) x the reference pattern, and set against the scan's
own threshold (the 5th percentile of the peak tops stored within 100 Th). Prints how often a peak is stored,
by expected height over that threshold, and the scatter of the stored heights."""
import json
import sys

import numpy as np

from lcmsdeconv.chem.adducts import carrier_mass
from lcmsdeconv.features import charge_check as cc

res, path = sys.argv[1], sys.argv[2]
n_species = int(sys.argv[3]) if len(sys.argv) > 3 else 12
d = json.load(open(res))
if path.lower().endswith(".raw"):
    from lcmsdeconv.io.thermo import read_thermo_raw

    run = read_thermo_raw(path)
else:
    from lcmsdeconv.io.mzml import read_mzml

    run = read_mzml(path)
if "scores" in d:
    pol = d["polarity"]
    lit = {r["species_index"] for r in d["scores"]["windowed"]["rows"] if r.get("found")}
    eic = d.get("eic_cache", {})
    known = [i in lit or bool(eic.get(f"{s['mass']}|{s['rt_apex']}")) for i, s in enumerate(d["species"])]
else:  # a results.json of the package with the score.json of the peptide scoring beside it
    from pathlib import Path

    pol = d["species"][0]["polarity"]
    sc = json.loads((Path(res).parent / "score.json").read_text())
    ok = {(round(r["mass_average"], 3), round(r["rt"], 4)) for r in sc["rows"] if r["class"] != "unexplained"}
    known = [(round(s.get("mass_average") or s["mass"], 3), round(s["rt_apex"], 4)) in ok for s in d["species"]]
scans = cc._Scans(run, pol)
carrier = carrier_mass(pol)
tol = 10e-6 if "scores" in d else 20e-6
f0 = scans.frames[len(scans.frames) // 2]
thr = np.array([np.percentile(cc._maxima(f.mz, f.intensity)[1], 5) for f in scans.frames[::10] if f.mz.size > 200])
print(f"scan thresholds over the run (every 10th scan): min {thr.min():.0f}, median {np.median(thr):.0f}, max {thr.max():.0f}")
tops = cc._maxima(f0.mz, f0.intensity)[1]
print(f"scans {len(scans.frames)}, sigma {scans.sigma:.1f}, counts {scans.counts}; middle scan: {f0.mz.size} points, "
      f"{(f0.intensity > 0).mean():.2f} above zero, {tops.size} peak tops: "
      f"smallest {tops.min():.0f}, 5th percentile {np.percentile(tops, 5):.0f}, median {np.median(tops):.0f}")
pick = []
for i, s in enumerate(d["species"]):
    c = s.get("charge_check") or {}
    if c.get("method") != "isotope peaks" or c.get("status") != "tested" or not known[i]:
        continue
    conf = [int(z) for z, st in c["states"].items() if st["status"] == "confirmed"]
    if conf:
        pick.append((s["base_intensity"], s, int(c["reference_charge"]), conf))
pick.sort(key=lambda t: -t[0])
pick = pick[:n_species]


def spectrum(idx, mass, z):
    c, w = mass / z + carrier, cc._half_window(mass) / z
    pad = w + 0.35 / z + 2.0 * tol * c
    return scans.window(idx, c - pad, c + pad)


def scale(o, h):
    return float((o * h).sum() / (h * h).sum())


def threshold(f, c):
    """The scan's threshold near the m/z ``c``: the 5th percentile of the peak tops stored within 100 Th
    (of the whole scan where fewer than 30 are): the instrument stores a peak whose top passes its
    threshold, with its flanks down to zero."""
    a, b = np.searchsorted(f.mz, [c - 100.0, c + 100.0])
    py = cc._maxima(f.mz[a:b], f.intensity[a:b])[1]
    if py.size < 30:
        py = cc._maxima(f.mz, f.intensity)[1]
    return float(np.percentile(py, 5)) if py.size >= 30 else None


rows = []    # expected / threshold, stored, observed / expected
own = []     # the gauge's own peaks: expected / threshold, observed / expected
ratio = []   # threshold over the test's floor per summed scan
for _b, s, ref, conf in pick:
    mass = float(s.get("mass_average") or s["mass"])
    rt0 = float(s["rt_apex"])
    idx0 = scans.around(rt0)
    tpl = cc._template(*spectrum(idx0, mass, ref), mass, ref, carrier)
    if tpl is None:
        continue
    masses, h = tpl[0], tpl[1]
    s0 = {z: scale(cc._heights(*spectrum(idx0, mass, z), masses / z + carrier, tol), h) for z in [ref] + conf}
    if s0[ref] <= 0:
        continue
    strong = h >= cc.STRONG_REL
    for i in np.flatnonzero((scans.t >= rt0 - 1.5) & (scans.t <= rt0 + 3.0)):
        f = scans.frames[i]
        t_ref = threshold(f, mass / ref + carrier)
        if t_ref is None:
            continue
        o_ref = cc._heights(f.mz, f.intensity, masses / ref + carrier, tol)
        g = scale(o_ref, h)
        if g < 30 * t_ref or not np.all(o_ref[strong] > 0):
            continue
        e_ref = g * h
        own += [(e_ref[k] / t_ref, o_ref[k] / e_ref[k]) for k in range(h.size) if e_ref[k] >= 3 * t_ref]
        for z in conf:
            share = s0[z] / s0[ref]
            if share <= 0 or share > 0.5:
                continue
            t_z = threshold(f, mass / z + carrier)
            if t_z is None:
                continue
            ratio.append(t_z / (3.0 * scans.sigma) if scans.sigma > 0 else float("nan"))
            e = g * share * h
            o = cc._heights(f.mz, f.intensity, masses / z + carrier, tol)
            rows += [(e[k] / t_z, float(o[k] > 0), o[k] / e[k]) for k in range(h.size)]
rows = np.array(rows)
x, st = rows[:, 0], rows[:, 1] > 0
print(f"species {len(pick)}, peaks of weaker states in scans with a valid gauge: {len(rows)}; "
      f"scan threshold / (3 sigma): median {np.nanmedian(ratio):.2f}")
# a logistic in ln(x): stored = 1 / (1 + exp(-k ln(x / x50)))
best = None
lx = np.log(np.maximum(x, 1e-6))
for x50 in np.arange(0.4, 4.01, 0.1):
    for k in np.arange(1.0, 8.01, 0.5):
        p = np.clip(1.0 / (1.0 + np.exp(-k * (lx - np.log(x50)))), 1e-4, 1 - 1e-4)
        ll = float(np.where(st, np.log(p), np.log(1 - p)).sum())
        if best is None or ll > best[0]:
            best = (ll, x50, k)
print(f"logistic fit: half stored at {best[1]:.1f} thresholds, steepness {best[2]:.1f} (log-likelihood {best[0]:.0f})")
print("\n| expected height / scan threshold | peaks | stored | stored height / expected: median, sd of the log |")
print("| --- | --- | --- | --- |")
for lo, hi in [(0.1, 0.3), (0.3, 0.6), (0.6, 1), (1, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 10), (10, 30), (30, 1e9)]:
    m = (x >= lo) & (x < hi)
    if m.sum() < 5:
        continue
    r = rows[m & st, 2]
    sd = f"{np.median(r):.2f}, {np.std(np.log(r)):.2f}" if r.size >= 5 else "-"
    print(f"| {lo:g} to {hi:g} | {int(m.sum())} | {st[m].mean():.2f} | {sd} |")
w = np.array(own)
print("\nthe gauge state's own peaks in one scan (expected at 3 thresholds or more):")
print("| expected height / scan threshold | peaks | height / expected: sd, robust sd | not stored |")
print("| --- | --- | --- | --- |")
for lo, hi in [(3, 5), (5, 10), (10, 30), (30, 100), (100, 1000), (1000, 1e12)]:
    m = (w[:, 0] >= lo) & (w[:, 0] < hi)
    if m.sum() >= 5:
        v = w[m, 1]
        print(f"| {lo:g} to {hi:g} | {int(m.sum())} | {np.std(v):.2f}, {1.4826 * np.median(np.abs(v - np.median(v))):.2f} | {int((v == 0).sum())} |")

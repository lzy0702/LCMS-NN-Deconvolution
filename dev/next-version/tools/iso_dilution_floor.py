"""iso_dilution_floor.py RESULT_JSON RUN_FILE [N_SPECIES]: isotope peaks of known species along their elution,
a dilution series within the run. The reference state is the gauge: a weaker state's peaks are expected
at gauge(rt) x (the state's share of the gauge at the apex) x the reference pattern. Prints, by expected
height over the floor: how often a peak is seen (measured, and the reading's model), and the scatter of
the heights seen."""
import json
import sys

import numpy as np
from scipy.special import ndtr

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
pol = d["polarity"]
scans = cc._Scans(run, pol)
carrier = carrier_mass(pol)
tol = 10e-6
print(f"scans {len(scans.frames)}, sigma {scans.sigma:.1f}, profile {scans.profile}")
lit = {r["species_index"] for r in d["scores"]["windowed"]["rows"] if r.get("found")}
eic = d.get("eic_cache", {})
pick = []
for i, s in enumerate(d["species"]):
    c = s.get("charge_check") or {}
    if c.get("method") != "isotope peaks" or c.get("status") != "tested":
        continue
    if not (i in lit or eic.get(f"{s['mass']}|{s['rt_apex']}")):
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


rows = []      # expected / floor, seen, observed / expected, species mass, z, offset
within = []    # own-fit: expected / floor, observed / expected
gauge_min = 30.0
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
    for off in np.arange(-1.5, 3.01, 0.1):
        if abs(off) < 0.05:
            continue
        rt = rt0 + off
        if rt < scans.t[0] or rt > scans.t[-1]:
            continue
        idx = scans.around(rt)
        floor = 3.0 * scans.sigma * float(np.sqrt(idx.size))
        o_ref = cc._heights(*spectrum(idx, mass, ref), masses / ref + carrier, tol)
        g = scale(o_ref, h)
        # the gauge: the reference state well above the floor with every strong peak seen
        if g / floor < gauge_min or not np.all(o_ref[h >= cc.STRONG_REL] > floor):
            continue
        e_ref = g * h
        m = e_ref >= 10 * floor
        within += [(e_ref[k] / floor, o_ref[k] / e_ref[k]) for k in np.flatnonzero(m)]
        for z in conf:
            share = s0[z] / s0[ref]
            if share <= 0 or share > 0.5:
                continue
            e = g * share * h
            o = cc._heights(*spectrum(idx, mass, z), masses / z + carrier, tol)
            for k in range(h.size):
                rows.append((e[k] / floor, bool(o[k] > floor), o[k] / e[k], mass, z, off))
            if (g * share) / floor >= 10:
                so = scale(o, h)
                if so > 0:
                    within += [(so * h[k] / floor, o[k] / (so * h[k])) for k in range(h.size)
                               if so * h[k] >= 3 * floor]
rows = np.array([(r[0], r[1], r[2]) for r in rows], dtype=float)
print(f"species {len(pick)}, peaks of weaker states under a valid gauge: {len(rows)}")


def model(x, a=1.0, b=cc.EVIDENCE_REL_SD):
    return ndtr((x - a) / np.sqrt((a / 3.0) ** 2 + (b * x) ** 2))


bands = [(0.1, 0.3), (0.3, 0.6), (0.6, 1), (1, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 10), (10, 30), (30, 1e9)]
best = None
x, seen = rows[:, 0], rows[:, 1] > 0
for a in np.arange(0.6, 6.01, 0.2):
    for b in (0.1, 0.25, 0.4, 0.6, 0.8, 1.0, 1.5):
        p = np.clip(model(x, a, b), 1e-4, 1 - 1e-4)
        ll = float(np.where(seen, np.log(p), np.log(1 - p)).sum())
        if best is None or ll > best[0]:
            best = (ll, a, b)
p0 = np.clip(model(x), 1e-4, 1 - 1e-4)
print(f"log-likelihood of the reading's model {float(np.where(seen, np.log(p0), np.log(1 - p0)).sum()):.0f}; "
      f"best fit {best[0]:.0f} at floor x {best[1]:.1f}, relative sd {best[2]:.2f}")
print("\n| expected height / floor | peaks | seen | model (floor x 1, sd 0.25) | best fit | height seen / expected: median, sd of the log |")
print("| --- | --- | --- | --- | --- | --- |")
for lo, hi in bands:
    m = (x >= lo) & (x < hi)
    if m.sum() < 5:
        continue
    r = rows[m & seen, 2]
    sd = f"{np.median(r):.2f}, {np.std(np.log(r)):.2f}" if r.size >= 5 else "-"
    print(f"| {lo:g} to {hi:g} | {int(m.sum())} | {seen[m].mean():.2f} | {model(x[m]).mean():.2f} | "
          f"{model(x[m], best[1], best[2]).mean():.2f} | {sd} |")
w = np.array(within)
print("\nwithin one state, its own scale fitted (peaks expected at 3 floors or more):")
print("| expected height / floor | peaks | height / expected: sd | missing |")
print("| --- | --- | --- | --- |")
for lo, hi in [(3, 5), (5, 10), (10, 30), (30, 100), (100, 1000), (1000, 1e12)]:
    m = (w[:, 0] >= lo) & (w[:, 0] < hi)
    if m.sum() >= 5:
        print(f"| {lo:g} to {hi:g} | {int(m.sum())} | {np.std(w[m, 1]):.2f} | {int((w[m, 1] == 0).sum())} |")

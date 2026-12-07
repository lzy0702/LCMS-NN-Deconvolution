"""rawev.py K [--rt 13.5 14.5]: raw-data evidence for the 8130 Da row on RDa run K of 保密项目1 (pre014 item 7).

Read straight from the scans (private src's reader, no deconvolution): for the charge states z = 8-12
(negative mode, m/z = (M - z * 1.00728) / z), summed over the states, per 0.05 min of retention time:
  P    ions of the neighbouring species, 8086.7 +- 1.5 Da
  Na1  its +Na ions, 8108.7 +- 1.5 Da (a pure adduct follows P: constant ratio to P across the band)
  X    the ions in question, 8128.5-8132.5 Da; lo = 8128.5-8130.2 (the reviewed row's mass 8129.7-8130.0
       lies here), hi = 8130.2-8132.5 (the +2Na form of 8086.7 Da is 8130.68)
  Na3  8152.65 +- 1.5 Da (+3Na of 8086.7 = +Na of 8130.7)
and the intensity-weighted mean mass of X. A flat local baseline (the median of the two flanking
1.5 Da windows 6-7.5 Da below and above each window, per scan and state) is subtracted.
Output: stdout table and out/trace/rawev_runK.json; no file or sample name.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

SP = Path("$SP")
D = SP / "sw086/pre014"
ap = argparse.ArgumentParser()
ap.add_argument("k", type=int)
ap.add_argument("--rt", type=float, nargs=2, default=[13.5, 14.5])
ap.add_argument("--parent", type=float, default=8086.71)
args = ap.parse_args()
sys.path.insert(0, str(D / "src"))
import lcmsdeconv  # noqa: E402

assert str(Path(lcmsdeconv.__file__).resolve()).startswith(str((D / "src").resolve()) + "/")
from lcmsdeconv.io.mzml import read_mzml  # noqa: E402

raw = sorted((SP / "waters/raw").glob("*.mzMLb"))[args.k - 1]
run = read_mzml(raw)
MP = 1.00727646688
ZS = range(8, 13)
Pm = args.parent
WIN = {"P": (Pm - 1.5, Pm + 1.5), "Na1": (Pm + 21.98 - 1.5, Pm + 21.98 + 1.5), "X": (8128.5, 8132.5), "lo": (8128.5, 8130.2),
       "hi": (8130.2, 8132.5), "Na3": (Pm + 65.95 - 1.5, Pm + 65.95 + 1.5)}


def band(mz, y, z, lo, hi):
    a, b = np.searchsorted(mz, [(lo - z * MP) / z, (hi - z * MP) / z])
    return mz[a:b], y[a:b]


rows = []
for sp in run.spectra:
    if not (args.rt[0] <= sp.rt <= args.rt[1]):
        continue
    o = np.argsort(sp.mz)
    mz, y = np.asarray(sp.mz)[o], np.asarray(sp.intensity, dtype=float)[o]
    rec = {"rt": float(sp.rt)}
    num = den = 0.0
    for name, (lo, hi) in WIN.items():
        tot = 0.0
        for z in ZS:
            m, v = band(mz, y, z, lo, hi)
            fl = np.concatenate([band(mz, y, z, lo - 7.5, lo - 6.0)[1], band(mz, y, z, hi + 6.0, hi + 7.5)[1]])
            base = float(np.median(fl)) if fl.size else 0.0
            v = np.clip(v - base, 0.0, None)
            tot += float(v.sum())
            if name == "X" and v.size:
                num += float(np.sum(v * (z * m + z * MP)))
                den += float(v.sum())
        rec[name] = tot
    rec["mX"] = num / den if den > 0 else None
    rows.append(rec)
rows.sort(key=lambda r: r["rt"])
edges = np.arange(args.rt[0], args.rt[1] + 1e-9, 0.05)
tab = []
for a, b in zip(edges[:-1], edges[1:]):
    sel = [r for r in rows if a <= r["rt"] < b]
    if not sel:
        continue
    s = {k: float(np.sum([r[k] for r in sel])) for k in WIN}
    wm = [(r["mX"], r["X"]) for r in sel if r["mX"] is not None and r["X"] > 0]
    s["mX"] = float(np.average([m for m, _ in wm], weights=[w for _, w in wm])) if wm else None
    s["rt"] = round(float(a) + 0.025, 3)
    s["n"] = len(sel)
    tab.append(s)
peak = max(t["P"] for t in tab) or 1.0
apex = {k: max(tab, key=lambda t: t[k])["rt"] for k in WIN}


def cm(k):  # centre of mass in time of a trace
    w = np.array([t[k] for t in tab])
    return float(np.sum(w * np.array([t["rt"] for t in tab])) / max(w.sum(), 1e-300))


print(f"run {args.k}: scans {len(rows)}; apex rt per trace {apex}; centre of time {dict((k, round(cm(k), 3)) for k in WIN)}")
print("| rt | P (% of its apex) | Na1/P | X/P | lo/P | hi/P | lo/hi | Na3/P | mean mass of X |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for t in tab:
    if t["P"] < 0.03 * peak:
        continue
    f = lambda k: f"{t[k] / t['P']:.3f}"  # noqa: E731
    print(f"| {t['rt']:.3f} | {100 * t['P'] / peak:.0f} | {f('Na1')} | {f('X')} | {f('lo')} | {f('hi')} | "
          f"{(format(t['lo'] / t['hi'], '.2f') if t['hi'] > 0 else '-')} | {f('Na3')} | {'-' if t['mX'] is None else format(t['mX'], '.2f')} |")
(D / "out/trace").mkdir(parents=True, exist_ok=True)
(D / f"out/trace/rawev_run{args.k}.json").write_text(json.dumps({"run": args.k, "windows": WIN, "apex": apex, "table": tab}))

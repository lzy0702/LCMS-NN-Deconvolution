"""rtrace.py K EST CFG --mass M [M...] [--rt LO HI] [--tol 3.0]: which votes build the charge states of
a species on RDa run K of 保密项目1 (pre014 item 7).

The run is processed as rda1.sh does (private src, the run's method_bundled_window.yaml, the model,
CFG's options through PRE014_SETS), in process, with two taps:
  - decode.accumulate_mass_histogram as the pipeline calls it: for every call (one per detection pass
    of a region) the votes whose mass z * exp(u) lies within --tol Da of a target mass are recomputed
    from the same inputs (the function's own masks) and kept one record per vote: charge, first or
    second choice, the bin's m/z, intensity over noise, vote weight, first choice and its
    probability, second choice and its probability, background probability; and whether the vote
    is cast under CFG (the function's mask with CFG's options) or would be cast with no option;
  - process_run's trace: the candidates near the target after each stage of each pass.
Calls are matched to regions by order (one "votes" stage per call in the region's trace).
Output: out/trace/runK_EST_CFG.json (no file or sample name), a summary on stdout.
"""
import argparse
import inspect
import json
import os
import sys
from pathlib import Path

import numpy as np

SP = Path("$SP")
D = SP / "sw086/pre014"
NET = {"gw5": SP / "recipe4/eval_gpu5/models/ladder_gw5.onnx", "gc5": SP / "recipe4/eval_gpu5/models/ladder_gc5.onnx"}
ap = argparse.ArgumentParser()
ap.add_argument("k", type=int)
ap.add_argument("est")
ap.add_argument("cfg")
ap.add_argument("--mass", type=float, nargs="+", required=True)
ap.add_argument("--rt", type=float, nargs=2, default=None)
ap.add_argument("--tol", type=float, default=3.0)
args = ap.parse_args()
sets = json.loads((D / "tools/configs.json").read_text())[args.cfg]
if sets:
    os.environ["PRE014_SETS"] = json.dumps(sets)
else:
    os.environ.pop("PRE014_SETS", None)
sys.path.insert(0, str(D / "src"))
import lcmsdeconv  # noqa: E402

assert str(Path(lcmsdeconv.__file__).resolve()).startswith(str((D / "src").resolve()) + "/"), lcmsdeconv.__file__
import lcmsdeconv.deconv.pipeline as PL  # noqa: E402
from lcmsdeconv.core.method import Method  # noqa: E402
from lcmsdeconv.io.mzml import read_mzml  # noqa: E402
from lcmsdeconv.process import process_run  # noqa: E402

raw = sorted((SP / "waters/raw").glob("*.mzMLb"))[args.k - 1]
meth_path = D / f"out/rda/{args.est}_A/run{args.k}/method_bundled_window.yaml"   # the same file for every configuration
method = Method.load(meth_path)
orig = PL.accumulate_mass_histogram
DEF = {k: v.default for k, v in inspect.signature(orig).parameters.items() if v.default is not inspect.Parameter.empty}
calls = []


def tap(grid, intensity, prediction, noise_sigma, **kw):
    p = {**DEF, **kw}
    u = grid.u
    mz = grid.mz
    inten = np.asarray(intensity, dtype=float)
    thr = p["snr"] * noise_sigma
    bg = getattr(prediction, "bg", None)
    t1z, t1p = np.asarray(prediction.top1_z), np.asarray(prediction.top1_p)
    t2z, t2p = np.asarray(prediction.top2_z), np.asarray(prediction.top2_p)
    apex = np.asarray(prediction.apex, dtype=float)
    votes = []
    for which, (zarr, parr) in enumerate(((t1z, t1p), (t2z, t2p))):
        plain = (inten > thr) & (zarr >= p["z_min"]) & (zarr <= p["z_max"]) & (parr >= p["prob_min"])
        cast = plain.copy()
        if which == 1 and p["top2_after_z1"] is not None:
            cast &= ~((t1z == 1) & (t1p >= p["top2_after_z1"]))
        if p["bg_max"] is not None and bg is not None:
            cast &= np.asarray(bg) < p["bg_max"]
        mass = zarr.astype(float) * np.exp(u)
        for M in args.mass:
            idx = np.flatnonzero(plain & (np.abs(mass - M) <= args.tol))
            for i in idx:
                w = inten[i] * parr[i] * (p["apex_floor"] + (1.0 - p["apex_floor"]) * apex[i])
                votes.append({"target": M, "z": int(zarr[i]), "choice": which + 1, "mz": round(float(mz[i]), 3),
                              "mass": round(float(mass[i]), 2), "sn": round(float(inten[i] / max(noise_sigma, 1e-12)), 1),
                              "w": float(w), "top1_z": int(t1z[i]), "top1_p": round(float(t1p[i]), 3),
                              "top2_z": int(t2z[i]), "top2_p": round(float(t2p[i]), 3),
                              "bg": None if bg is None else round(float(np.asarray(bg)[i]), 3), "cast": bool(cast[i])})
    calls.append({"noise_sigma": float(noise_sigma), "votes": votes,
                  "opts": {k: p[k] for k in ("top2_after_z1", "bg_max", "prob_min", "snr")}})
    return orig(grid, intensity, prediction, noise_sigma, **kw)


PL.accumulate_mass_histogram = tap
import lcmsdeconv.features.link as LK  # noqa: E402
import lcmsdeconv.process as PR  # noqa: E402

folds = []
_fold = PR.fold_adduct_forms


def fold_tap(species, libraries, *a, **kw):
    """Before the fold: every species near a target, against every other species 20-70 Da lighter
    within 0.3 min: mass difference, apex difference, trace correlation, the fold's own co-elution
    verdict, the adduct columns of both; and the library's state labels."""
    lib = libraries if not isinstance(libraries, dict) else next(iter(libraries.values()))
    labels = [x.label for x in lib.states() if x.counts] if lib is not None else []
    rec = {"library_states": labels, "pairs": []}
    for sp in species:
        if not any(abs(float(sp.mass) - M) <= args.tol for M in args.mass):
            continue
        for k in species:
            d = float(sp.mass - k.mass)
            if k is sp or not (20.0 < d < 70.0) or abs(float(k.rt_apex) - float(sp.rt_apex)) > 0.3:
                continue
            times = np.union1d(k.time, sp.time)
            ya, yb = LK._on(times, k.time, k.intensity), LK._on(times, sp.time, sp.intensity)
            car = (ya > 0) | (yb > 0)
            ok = car.sum() >= 4 and ya[car].std() > 0 and yb[car].std() > 0
            r = float(np.corrcoef(ya[car], yb[car])[0, 1]) if ok else None
            rec["pairs"].append({
                "species": round(float(sp.mass), 3), "rt": round(float(sp.rt_apex), 3), "base_intensity": float(sp.base_intensity),
                "columns": {lab: float(np.sum(y)) for lab, y in (sp.adduct_intensity or {}).items()},
                "parent": round(float(k.mass), 3), "parent_rt": round(float(k.rt_apex), 3),
                "parent_base_intensity": float(k.base_intensity),
                "parent_columns": {lab: float(np.sum(y)) for lab, y in (k.adduct_intensity or {}).items()},
                "d": round(d, 3),
                "apex_diff": round(float(abs(times[int(np.argmax(ya))] - times[int(np.argmax(yb))])), 3),
                "r": None if r is None else round(r, 3), "n_scans": int(car.sum()),
                "coelute": bool(LK._coelute(k, sp, kw.get("min_r", 0.8), kw.get("max_apex_min", 0.1)))})
    folds.append(rec)
    return _fold(species, libraries, *a, **kw)


PR.fold_adduct_forms = fold_tap
run = read_mzml(raw)
trace = []
result = process_run(run, method, model_path=str(NET[args.est]), trace=trace)
out = {"run": args.k, "est": args.est, "cfg": args.cfg, "sets": sets, "targets": args.mass, "tol": args.tol, "regions": []}
ci = 0
for reg in trace:
    n = sum(1 for s in reg["stages"] if s.get("stage") == "votes")
    mine = calls[ci:ci + n]
    ci += n
    if args.rt and (reg["end"] < args.rt[0] or reg["start"] > args.rt[1]):
        continue
    rec = {"region": reg["region"], "start": round(reg["start"], 3), "end": round(reg["end"], 3), "passes": []}
    for it, c in enumerate(mine):
        stages = {}
        for s in reg["stages"]:
            if s.get("pass") == it and "masses" in s:
                ms = s["masses"]
                near = [(round(m, 2), ch, sc if sc is None else round(sc, 1))
                        for m, ch, sc in zip(ms, s.get("charges") or [None] * len(ms), s.get("scores") or [None] * len(ms))
                        if any(abs(m - M) <= args.tol for M in args.mass)]
                stages[s["stage"]] = near
        # the template fit's decision on each candidate near a target (refine.refine_frame: "fit" records)
        fits = [{"candidate": round(s["candidate"], 2), "outcome": s.get("outcome"), "mass": None if s.get("mass") is None else round(s["mass"], 2)}
                for s in reg["stages"] if s.get("stage") == "fit" and s.get("pass") == it
                and any(abs(s["candidate"] - M) <= args.tol or (s.get("mass") is not None and abs(s["mass"] - M) <= args.tol) for M in args.mass)]
        rec["passes"].append({"pass": it, "noise_sigma": c["noise_sigma"], "opts": c["opts"], "votes": c["votes"], "stages": stages, "fits": fits})
    out["regions"].append(rec)
out["calls_matched"] = [ci, len(calls)]
out["folds"] = folds
out["adducts_kept"] = {str(reg["region"]): [s_.get("kept") for s_ in reg["stages"] if s_.get("stage") == "adducts"]
                       for reg in trace if not args.rt or not (reg["end"] < args.rt[0] or reg["start"] > args.rt[1])}
out["species"] = [{"mass": round(float(getattr(s, "mass_average", None) or s.mass), 3), "rt": round(float(s.rt_apex), 3),
                   "charges": {int(z): round(float(x), 1) for z, x in sorted(s.charges.items())},
                   "form_of": getattr(s, "adduct_form_of", None) is not None}
                  for s in result.species if any(abs(float(s.mass) - M) <= args.tol + 2 for M in args.mass)]
dst = D / "out/trace"
dst.mkdir(parents=True, exist_ok=True)
(dst / f"run{args.k}_{args.est}_{args.cfg}.json").write_text(json.dumps(out))
print(f"run {args.k} {args.est} {args.cfg}: calls {len(calls)} matched {ci}; species near target: {out['species']}")
for rec in out["regions"]:
    for ps in rec["passes"]:
        if not ps["votes"] and not any(ps["stages"].values()):
            continue
        by = {}
        for v in ps["votes"]:
            b = by.setdefault((v["target"], v["z"], v["choice"]), [0, 0.0, 0, 0.0])
            b[0] += 1
            b[1] += v["w"]
            if v["cast"]:
                b[2] += 1
                b[3] += v["w"]
        print(f"  region {rec['region']} {rec['start']}-{rec['end']} pass {ps['pass']}: "
              + "; ".join(f"M{k[0]:.0f} z{k[1]} c{k[2]}: {b[0]} votes w {b[1]:.3g} (cast {b[2]}, w {b[3]:.3g})" for k, b in sorted(by.items())))
        for st, near in ps["stages"].items():
            if near:
                print(f"      {st}: {near}")

print("adducts kept per region:", out["adducts_kept"])
for f_ in folds:
    print("fold: library", len(f_["library_states"]), "states:", ", ".join(f_["library_states"][:40]))
    for q in f_["pairs"]:
        print("   ", {k_: (round(v_, 1) if isinstance(v_, float) and k_.endswith("intensity") else v_)
                      for k_, v_ in q.items() if "columns" not in k_})
        tot = sum(q["columns"].values()) or 1.0
        print("       columns:", {k_: round(v_ / tot, 3) for k_, v_ in q["columns"].items()})

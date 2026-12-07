from pathlib import Path
p = Path("$SP/sw086/pre014/tools/rtrace.py")
s = p.read_text()
a = "PL.accumulate_mass_histogram = tap\n"
b = '''PL.accumulate_mass_histogram = tap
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
'''
assert a in s and "fold_tap" not in s
s = s.replace(a, b)
a = 'out["calls_matched"] = [ci, len(calls)]\n'
b = '''out["calls_matched"] = [ci, len(calls)]
out["folds"] = folds
out["adducts_kept"] = {str(reg["region"]): [s_.get("kept") for s_ in reg["stages"] if s_.get("stage") == "adducts"]
                       for reg in trace if not args.rt or not (reg["end"] < args.rt[0] or reg["start"] > args.rt[1])}
'''
assert a in s
s = s.replace(a, b)
s += '''
print("adducts kept per region:", out["adducts_kept"])
for f_ in folds:
    print("fold: library", len(f_["library_states"]), "states:", ", ".join(f_["library_states"][:40]))
    for q in f_["pairs"]:
        print("   ", {k_: (round(v_, 1) if isinstance(v_, float) and k_.endswith("intensity") else v_)
                      for k_, v_ in q.items() if "columns" not in k_})
        tot = sum(q["columns"].values()) or 1.0
        print("       columns:", {k_: round(v_ / tot, 3) for k_, v_ in q["columns"].items()})
'''
tmp = p.with_suffix(".py.new"); tmp.write_text(s); tmp.replace(p)

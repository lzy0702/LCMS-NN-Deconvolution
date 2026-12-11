"""iso_reread.py RESULT_JSON RUN_FILE: the reading of each tested state made again with the package's
own functions (the scan-by-scan reading where the scans are thresholded), beside the one the result
lists. Prints the rows as JSON."""
import json
import sys
from pathlib import Path

import numpy as np

from lcmsdeconv.chem.adducts import carrier_mass
from lcmsdeconv.features import charge_check as cc

res, path = sys.argv[1], sys.argv[2]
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

    def klass(i, s):
        key = f"{s['mass']}|{s['rt_apex']}"
        return ("literature" if i in lit else "adduct form" if s.get("adduct_form_of") is not None
                else ("EIC confirmed" if eic[key] else "EIC not confirmed") if key in eic else "not scored")
else:
    pol = d["species"][0]["polarity"]
    sc = json.loads((Path(res).parent / "score.json").read_text())
    rows_ = {(round(r["mass_average"], 3), round(r["rt"], 4)): r["class"] for r in sc["rows"]}

    def klass(i, s):
        c = rows_.get((round(s.get("mass_average") or s["mass"], 3), round(s["rt_apex"], 4)))
        return "not scored" if c is None else "unexplained" if c == "unexplained" else "explained"
scans = cc._Scans(run, pol)
carrier = carrier_mass(pol)
print(f"thresholded {scans.thresholded}, sigma {scans.sigma:.1f}, counts {scans.counts}", file=sys.stderr)
out = []
for i, s in enumerate(d["species"]):
    c = s.get("charge_check") or {}
    if c.get("method") != "isotope peaks" or c.get("status") != "tested":
        continue
    mass = float(s.get("mass_average") or s["mass"])
    rt = float(s["rt_apex"])
    ref = int(c["reference_charge"])
    tol = float(c.get("tolerance_ppm", 10.0)) * 1e-6
    idx = scans.around(rt)
    floor = 3.0 * scans.sigma * float(np.sqrt(idx.size))

    def spectrum(z):
        cz, w = mass / z + carrier, cc._half_window(mass) / z
        pad = w + 0.35 / z + 2.0 * tol * cz
        return scans.window(idx, cz - pad, cz + pad)

    tpl = cc._template(*spectrum(ref), mass, ref, carrier)
    if tpl is None:
        continue
    masses, h = tpl[0], tpl[1]
    shares = np.array([cc._heights(scans.frames[j].mz, scans.frames[j].intensity, masses / ref + carrier, tol).sum()
                       for j in idx], dtype=float)
    if shares.sum() <= 0:
        continue
    shares /= shares.sum()
    for z, st in c["states"].items():
        if st["status"] not in ("confirmed", "not confirmed") or st.get("by"):
            continue
        z = int(z)
        p = masses / z + carrier
        x, y = spectrum(z)
        o = cc._heights(x, y, p, tol)
        limits = [scans.threshold(int(j), mass / z + carrier) for j in idx]
        per = None if any(v is None or not v > 0 for v in limits) else (shares, np.array(limits))
        ev = cc._evidence(x, y, floor, p, o, h, z, tol, per)
        if not ev:
            continue
        why = ("confirmed" if st["status"] == "confirmed" else "share" if "60 %" in st["reason"]
               else "heights" if "heights" in st["reason"] else "no signal" if "no signal" in st["reason"] else "trace")
        strong = h >= cc.STRONG_REL
        out.append({"cls": klass(i, s), "why": why, "follows": bool(st.get("apex")) and (st.get("trace_r") or 0) >= 0.7,
                    "found": float((o[strong] > 0).mean()), "expected": ev["expected_found"], "reading": ev["reading"],
                    "evidence": ev["evidence"], "sure_missing": ev["sure_missing"], "chance": ev["chance"],
                    "old_evidence": st.get("evidence"), "old_sure": st.get("sure_missing"),
                    "strength": ev["strength"], "mass": round(mass, 2), "z": z})
print("ROWS " + json.dumps(out))

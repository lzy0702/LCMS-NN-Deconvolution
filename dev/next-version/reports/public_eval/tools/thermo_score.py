"""thermo_score.py RESROOT [--forms merged|separate]: score the four Thermo runs' results.json
against the paper/SI truth of scripts/validate_oligo_runs.py, without the raw files.

RESROOT holds <run>/out/results.json (run = the TRUTH keys). The extracted-ion confirmation of
an unmatched report needs the raw signal, so it is not run here: such reports are counted as
'not classified by mass' instead of EIC-confirmed / unconfirmed.
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace




def _repo() -> Path:
    """The lcmsdeconv checkout: LCMSDECONV_REPO if set, else the first parent of this file or of
    the working directory that holds scripts/validate_oligo_runs.py."""
    import os
    if os.environ.get("LCMSDECONV_REPO"):
        return Path(os.environ["LCMSDECONV_REPO"])
    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        for p in (start, *start.parents):
            if (p / "scripts" / "validate_oligo_runs.py").is_file():
                return p
    raise SystemExit("set LCMSDECONV_REPO to the lcmsdeconv checkout")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("resroot", type=Path)
    ap.add_argument("--repo", type=Path, default=None)
    ap.add_argument("--forms", choices=("merged", "separate"), default="merged")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    if a.repo is None:
        a.repo = _repo()
    sys.path.insert(0, str(a.repo / "scripts"))
    import validate_oligo_runs as V

    totals = {"paper": [0, 0], "si": [0, 0]}
    kinds, out_rows = {}, {}
    n_reported = n_forms = 0
    dirs = {V.run_key(d): d for d in sorted(a.resroot.iterdir()) if d.is_dir()}
    for key in V.TRUTH:
        p = (dirs.get(key, a.resroot / key)) / "out" / "results.json"
        if not p.exists():
            print(f"== {key}: missing {p}")
            continue
        d = json.loads(p.read_text())
        listed = [SimpleNamespace(mass=s.get("mass"), mass_average=s.get("mass_average"),
                                  mass_mono=s.get("mass_mono"), rt_apex=s.get("rt_apex"),
                                  base_intensity=s.get("base_intensity") or 0.0,
                                  total_intensity=s.get("total_intensity") or 0.0,
                                  adduct_form_of=s.get("adduct_form_of"),
                                  charges=sorted(int(z) for z in (s.get("charges") or {})))
                  for s in d["species"]]
        species = (listed if a.forms == "separate"
                   else [s for s in listed if s.adduct_form_of is None])
        n_forms += len(listed) - len(species)
        n_reported += len(species)
        top = max(species, key=lambda s: s.base_intensity, default=None)
        base0 = top.base_intensity if top is not None else 1.0
        all0 = top.total_intensity if top is not None else 1.0
        sc = V.score(key, species, lambda m, t: False)
        print(f"== {key}: {len(species)} species reported")
        rows = []
        for name, mass, rt, kind, s in sc["rows"]:
            if kind in totals:
                totals[kind][1] += 1
                totals[kind][0] += s is not None
            got = "-" if s is None else (
                f"{V._avg(s):.2f} ({V._avg(s) - mass:+.2f} Da) at {s.rt_apex:.2f} min, "
                f"{100 * s.base_intensity / base0:.2f} % (all forms "
                f"{100 * s.total_intensity / all0:.2f} %)")
            print(f"   {kind:8s} {name:26s} {mass:9.2f} @ {rt:5.2f}: {got}")
            rows.append({"name": name, "mass": mass, "rt": rt, "kind": kind,
                         "found": s is not None,
                         "pct": None if s is None else 100 * s.base_intensity / base0,
                         "pct_all_forms": None if s is None else 100 * s.total_intensity / all0,
                         "obs_mass": None if s is None else V._avg(s),
                         "obs_rt": None if s is None else s.rt_apex})
        per = {}
        for s, why in sc["others"]:
            k = (why.split(" form")[0] if " form" in why
                 else "harmonic" if why.startswith("harmonic")
                 else "same molecule" if why.startswith("same molecule")
                 else "not classified by mass")
            kinds[k] = kinds.get(k, 0) + 1
            per[k] = per.get(k, 0) + 1
        print("   others: " + ", ".join(f"{k} {v}" for k, v in sorted(per.items(),
                                                                     key=lambda kv: -kv[1])))
        out_rows[key] = {"n_reported": len(species), "n_adduct_forms": len(listed) - len(species),
                         "rows": rows, "others": per}
    print(f"\npaper species found {totals['paper'][0]}/{totals['paper'][1]}, SI-listed species "
          f"{totals['si'][0]}/{totals['si'][1]}; {n_reported} reported "
          f"({n_forms} adduct forms counted with their parents), of the others: "
          + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"totals": totals, "runs": out_rows, "others": kinds,
                                     "n_reported": n_reported, "n_forms": n_forms}, indent=1))


main()

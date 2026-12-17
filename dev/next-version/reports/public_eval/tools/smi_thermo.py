"""smi_thermo.py SMI.tsv RUN_KEY [--tol-da 0.6] [--rt-margin 1.5]

Score a simulated-manual-interpretation TSV of one public Thermo run against the
truth table of scripts/validate_oligo_runs.py (paper Table 1 + SI Figs S19-S21).
The SMI rows carry average masses, so the match is on average mass; a truth
species is "reached" when some SMI row is within --tol-da of it and (when both
times are known) within --rt-margin of its retention time.
"""
import argparse
import csv
import importlib.util
import sys
from pathlib import Path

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


REPO = _repo()


def load_validate():
    p = REPO / "scripts" / "validate_oligo_runs.py"
    spec = importlib.util.spec_from_file_location("validate_oligo_runs", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["validate_oligo_runs"] = mod
    spec.loader.exec_module(mod)
    return mod


def smi_rows(path):
    rows = []
    with open(path) as f:
        lines = [ln for ln in f if not ln.startswith("#")]
    for r in csv.DictReader(lines, delimiter="\t"):
        def num(k):
            v = (r.get(k) or "").strip()
            try:
                return float(v)
            except ValueError:
                return None
        rt = (r.get("rt") or "").strip()
        rts = []
        for part in rt.replace("(", " ").replace(")", " ").split():
            for piece in part.split("-"):
                try:
                    rts.append(float(piece))
                except ValueError:
                    pass
        rows.append({"mono": num("mono"), "avg": num("avg"), "rts": rts,
                     "name": (r.get("name") or "").strip()})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tsv")
    ap.add_argument("run_key")
    ap.add_argument("--tol-da", type=float, default=0.6)
    ap.add_argument("--rt-margin", type=float, default=1.5)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    V = load_validate()
    truth = V.TRUTH[a.run_key]
    rows = smi_rows(a.tsv)
    # rows the analyst recorded with a monoisotopic mass only (a lone charge state, no
    # isotope fit) still name a molecule: estimate their average mass from the mono/avg
    # ratio of the rows of the same file that carry both.
    both = [(r["mono"], r["avg"]) for r in rows if r["mono"] and r["avg"]]
    k = sum((v - m) / m for m, v in both) / len(both) if both else 0.0
    for r in rows:
        if r["avg"] is None and r["mono"]:
            r["avg"] = r["mono"] * (1.0 + k)
            r["name"] = r["name"] + " [avg estimated]"
    tot = {"paper": [0, 0], "si": [0, 0], "unscored": [0, 0]}
    lines = []
    for name, mass, rt, kind in truth:
        tot.setdefault(kind, [0, 0])[1] += 1
        cands = mass if isinstance(mass, tuple) else (mass,)
        hit = None
        for r in rows:
            m = r["avg"]
            if m is None:
                continue
            if min(abs(m - c) for c in cands) > a.tol_da:
                continue
            if r["rts"] and rt is not None:
                if min(abs(x - rt) for x in r["rts"]) > a.rt_margin:
                    continue
            hit = r
            break
        if hit:
            tot[kind][0] += 1
        lines.append((kind, name, mass, rt, hit))
    if not a.quiet:
        for kind, name, mass, rt, hit in lines:
            tag = "found " if hit else "missed"
            extra = f" <- SMI {hit['avg']} {hit['name'][:46]}" if hit else ""
            shown = mass[0] if isinstance(mass, tuple) else mass
            print(f"   {tag} [{kind}] {name[:34]:34s} {shown:9.2f} @{rt}{extra}")
    print(f"{a.run_key}: paper {tot['paper'][0]}/{tot['paper'][1]}, "
          f"SI-listed {tot['si'][0]}/{tot['si'][1]}, "
          f"unscored {tot['unscored'][0]}/{tot['unscored'][1]} "
          f"({len(rows)} SMI rows)")


main()

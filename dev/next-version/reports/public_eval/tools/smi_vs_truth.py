"""smi_vs_truth.py TSV TRUTH.csv --run RUN [--mode TAG] [--tol-ppm P] [--rt-margin M] [--windows A-B ...]

How many truth compositions of a run the simulated manual interpretation (SMI) reached.
The TSV holds the SMI rows (columns 'mono' or 'M_mono', 'rt' or 'rt_window', 'name'/'assignment').
A truth row counts as reached when an SMI row lies within --tol-ppm of its monoisotopic mass (or
--tol-avg-da of its average mass where the SMI row has no monoisotopic value) and its RT window,
widened by --rt-margin, holds the SMI row's time. With --windows, only truth rows whose window
overlaps one of the given RT windows are counted (what the analyst actually looked at).
"""
import argparse
import csv
import re
import sys


def smi_rows(path):
    out = []
    with open(path) as f:
        lines = [l for l in f if l.strip() and not l.startswith("#")]
    rd = csv.DictReader(lines, delimiter="\t")
    for r in rd:
        k = {c.lower(): (v or "").strip() for c, v in r.items() if c}
        mono = k.get("mono") or k.get("m_mono") or ""
        avg = k.get("avg") or ""
        rt = k.get("rt") or ""
        if not rt and k.get("rt_window"):
            m = re.match(r"([\d.]+)-([\d.]+)", k["rt_window"])
            if m:
                rt = (float(m.group(1)) + float(m.group(2))) / 2
        try:
            rt = float(rt)
        except (TypeError, ValueError):
            continue
        try:
            mono = float(mono)
        except ValueError:
            mono = None
        try:
            avg = float(avg)
        except ValueError:
            avg = None
        if mono is None and avg is None:
            continue
        out.append({"mono": mono, "avg": avg, "rt": rt,
                    "name": k.get("name") or k.get("assignment") or "",
                    "window": k.get("rt_window") or ""})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tsv")
    ap.add_argument("truth")
    ap.add_argument("--run", required=True)
    ap.add_argument("--mode", action="append", default=[])
    ap.add_argument("--tol-ppm", type=float, default=10.0)
    ap.add_argument("--tol-avg-da", type=float, default=0.5)
    ap.add_argument("--rt-margin", type=float, default=0.5)
    ap.add_argument("--windows", nargs="*", default=[])
    ap.add_argument("--tiers", default="A,B")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--keys", default=None, help="write the reached truth keys to this file")
    ap.add_argument("--forms", action="store_true",
                    help="also count a truth row the SMI holds only as an adduct, end-group or "
                         "dimer form (+Na-H, +K-H, +HPO3 for a 5'-p, -H2O for a 3'-cP, 2M)")
    a = ap.parse_args()
    wins = []
    for w in a.windows:
        lo, hi = w.split("-")
        wins.append((float(lo), float(hi)))
    runs = {a.run, "*", *a.mode}
    tiers = set(a.tiers.split(","))
    rows = smi_rows(a.tsv)
    truth = []
    with open(a.truth) as f:
        for t in csv.DictReader(f):
            if t["run"] not in runs or (t.get("tier") and t["tier"] not in tiers):
                continue
            try:
                lo, hi = float(t["rt_min"]), float(t["rt_max"])
            except (TypeError, ValueError):
                lo = hi = None
            if wins and lo is not None and not any(lo - a.rt_margin <= b and hi + a.rt_margin >= x
                                                   for x, b in wins):
                continue
            truth.append((t, lo, hi))
    # one truth composition can have several rows (isomeric loci): group by mono mass
    seen, groups = {}, []
    for t, lo, hi in truth:
        key = round(float(t["mono_mass"]), 3) if t.get("mono_mass") else t["truth_id"]
        if key not in seen:
            seen[key] = len(groups)
            groups.append({"key": key, "ids": [], "rows": []})
        groups[seen[key]]["ids"].append(t["truth_id"])
        groups[seen[key]]["rows"].append((t, lo, hi))
    found, missed = [], []
    for g in groups:
        hit = None
        for t, lo, hi in g["rows"]:
            tm = float(t["mono_mass"]) if t.get("mono_mass") else None
            ta = float(t["avg_mass"]) if t.get("avg_mass") else None
            for r in rows:
                if lo is not None and not (lo - a.rt_margin <= r["rt"] <= hi + a.rt_margin):
                    continue
                ok = via = False
                cands = [(0.0, 1.0, "")]
                if a.forms:
                    cands += [(21.981944, 1.0, "+Na-H"), (37.955882, 1.0, "+K-H"),
                              (79.966331, 1.0, "+HPO3 (5'-p)"), (-18.010565, 1.0, "-H2O (3'-cP)"),
                              (0.0, 2.0, "2M")]
                for d, k, label in cands:
                    if r["mono"] is not None and tm:
                        if abs((r["mono"] - d) / k - tm) / tm * 1e6 <= a.tol_ppm:
                            ok, via = True, label
                            break
                    elif r["avg"] is not None and ta:
                        if abs((r["avg"] - d) / k - ta) <= a.tol_avg_da:
                            ok, via = True, label
                            break
                if ok:
                    hit = (r, t, via)
                    break
            if hit:
                break
        (found if hit else missed).append((g, hit))
    if a.keys:
        with open(a.keys, "w") as f:
            for g, _ in found:
                f.write(f"{g['key']}\n")
    via_form = sum(1 for _, h in found if h[2])
    print(f"{a.run}: SMI reached {len(found)}/{len(groups)} truth compositions "
          f"({len(rows)} SMI rows"
          + (f", {via_form} only as another form" if via_form else "") + ")")
    if not a.quiet:
        for g, hit in found:
            r, t, via = hit
            print(f"   found  {g['key']} {t['name'][:40]:40s} <- SMI {r['name'][:50]}"
                  + (f" [as {via}]" if via else ""))
        for g, _ in missed:
            t = g["rows"][0][0]
            print(f"   missed {g['key']} {t['name'][:60]} (rt {t['rt_min']}-{t['rt_max']})")


main()

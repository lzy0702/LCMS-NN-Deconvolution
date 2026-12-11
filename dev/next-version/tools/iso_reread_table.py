"""iso_reread_table.py OUTPUT_OF_ISO_REREAD: the states read again, tabulated against what is known of the species."""
import collections
import json
import sys

import numpy as np

rows = []
for line in open(sys.argv[1]):
    if line.startswith("ROWS "):
        rows += json.loads(line[5:])
print(f"states read scan by scan: {len(rows)}")
known = ("literature", "EIC confirmed")
grp = lambda r: "known" if r["cls"] in known else "EIC not confirmed" if r["cls"] == "EIC not confirmed" else "other"
print("| species | verdict now | states | evidence listed: median | scan by scan: median | sure peak missing: listed | scan by scan | passes at 3, listed | scan by scan | trace follows and passes, scan by scan |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for g in ("known", "EIC not confirmed", "other"):
    for why in ("confirmed", "share", "heights", "trace"):
        v = [r for r in rows if grp(r) == g and r["why"] == why]
        if not v:
            continue
        old = sum(r["old_evidence"] >= 3 and r["old_sure"] == 0 for r in v)
        new = sum(r["evidence"] >= 3 and r["sure_missing"] == 0 for r in v)
        fol = [r for r in v if r["follows"]]
        newf = sum(r["evidence"] >= 3 and r["sure_missing"] == 0 for r in fol)
        print(f"| {g} | {why} | {len(v)} | {np.median([r['old_evidence'] for r in v]):.1f} | {np.median([r['evidence'] for r in v]):.1f} | "
              f"{sum(r['old_sure'] > 0 for r in v)} | {sum(r['sure_missing'] > 0 for r in v)} | {old} | {new} | {newf} of {len(fol)} |")
print("\nfound against expected (known species, trace follows): strength = tallest expected peak in the best scan / its threshold")
for lo, hi in [(0, 1), (1, 2), (2, 4), (4, 10), (10, 30), (30, 1e9)]:
    v = [r for r in rows if grp(r) == "known" and r["follows"] and lo <= r["strength"] < hi]
    if v:
        print(f"  {lo:g} to {hi:g}: n {len(v)}, found {np.mean([r['found'] for r in v]):.2f}, expected {np.mean([r['expected'] for r in v]):.2f}")
print("\nconfirmed states with a sure peak missing, scan by scan:")
for r in rows:
    if r["why"] == "confirmed" and r["sure_missing"]:
        print("  ", r["cls"], r["mass"], r["z"], f"strength {r['strength']:.1f} found {r['found']:.2f} sure_missing {r['sure_missing']}")

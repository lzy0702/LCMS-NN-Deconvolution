"""item7tab.py: the trace tables of item 7 from out/trace/*.json: votes of the 8130 Da row's states under
base, the fold tests, the raw-data profile.   python -I -B item7tab.py > out/item7_tables.md"""
import json
from pathlib import Path

D = Path("$SP/sw086/pre014/out/trace")
med = lambda v: sorted(v)[len(v) // 2] if v else None  # noqa: E731
print("### 7.2b Votes that build the row's charge states under base (first detection pass of its region)\n")
print("| net, run (region) | z | first-choice votes | their weight | first-choice p (median) | second-choice votes | their weight | "
      "first choice on those bins | of them z = 1 | background p (median; max) | cast under A |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for name, reg, M, lab in (("run7_gw5_base", 6, 8130.1, "GW5, run 7"), ("run6_gc5_base", 4, 8130.8, "GC5, run 6"), ("run7_gc5_base", 6, 8130.1, "GC5, run 7")):
    t = json.loads((D / f"{name}.json").read_text())
    r = next(x for x in t["regions"] if x["region"] == reg)
    v = [x for x in r["passes"][0]["votes"] if abs(x["target"] - M) < 0.01]
    w1, w2 = sum(x["w"] for x in v if x["choice"] == 1), sum(x["w"] for x in v if x["choice"] == 2)
    for z in sorted({x["z"] for x in v}):
        a = [x for x in v if x["z"] == z and x["choice"] == 1]
        b = [x for x in v if x["z"] == z and x["choice"] == 2]
        bg = [x["bg"] for x in a + b if x["bg"] is not None]
        # rule A in TOF mode removes a second-choice vote only on a bin whose first choice is z = 1
        castA = len(a) + sum(1 for x in b if x["top1_z"] != 1)
        print(f"| {lab} ({r['start']:.2f}-{r['end']:.2f} min) | {z} | {len(a)} | {sum(x['w'] for x in a):.3g} | {med([x['top1_p'] for x in a])} | "
              f"{len(b)} | {sum(x['w'] for x in b):.3g} | {', '.join(str(q) for q in sorted({x['top1_z'] for x in b})) or '-'} | "
              f"{sum(1 for x in b if x['top1_z'] == 1)} | {med(bg)}; {max(bg) if bg else '-'} | {castA} of {len(a) + len(b)} |")
    sn = [x["sn"] for x in v]
    wb = sum(x["w"] for x in v if x["bg"] is not None and x["bg"] >= 0.5)
    print(f"| {lab}, all states | {min(x['z'] for x in v)}-{max(x['z'] for x in v)} | {sum(1 for x in v if x['choice'] == 1)} | {w1:.3g} "
          f"(**{100 * w1 / (w1 + w2):.1f} %** of the weight) | | {sum(1 for x in v if x['choice'] == 2)} | {w2:.3g} | | 0 | "
          f"weight on bins with p >= 0.5: {100 * wb / (w1 + w2):.0f} % | all; bin S/N median {med(sn)}, max {max(sn)} |")
print("\n<!-- fold -->\nThe fold test on the row (`features.link.fold_adduct_forms`: apexes within 0.1 min and trace correlation r >= 0.80; from `tools/rtrace.py`):\n")
print("| net, run | configuration | species before the fold | its base-form amount | lighter species | its base-form amount | mass difference (+2Na: 43.96) | "
      "apex difference, min | r | verdict | columns of the species (base / +Na / +2Na / +2Na+TPAO) |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for name, lab, cfg in (("run7_gw5_base", "GW5, run 7", "base"), ("run7_gw5_t0", "GW5, run 7", "second-choice part alone (t0)"),
                       ("run7_gw5_s1", "GW5, run 7", "state part alone (s1)"), ("run7_gw5_A", "GW5, run 7", "A"),
                       ("run7_gc5_h", "GC5, run 7", "h"), ("run6_gc5_base", "GC5, run 6", "base"),
                       ("run6_gc5_s1", "GC5, run 6", "state part alone (s1)"), ("run6_gc5_A", "GC5, run 6", "A")):
    p = D / f"{name}.json"
    if not p.exists():
        continue
    t = json.loads(p.read_text())
    pairs = [q for f in t.get("folds", []) for q in f["pairs"] if abs(q["parent"] - 8086.76) < 1.0 and abs(q["species"] - 8130.2) < 1.5]
    if not pairs:
        print(f"| {lab} | {cfg} | none within 1.5 Da of the row at the fold (the fit takes the candidate as a form of 8086.81 Da; the row comes from the isobaric split of the +2Na column afterwards) | | | | | | | | |")
    for q in pairs:
        tot = sum(q["columns"].values()) or 1.0
        c = q["columns"]
        print(f"| {lab} | {cfg} | {q['species']:.2f} Da at {q['rt']:.2f} min | {q['base_intensity']:.0f} | {q['parent']:.2f} Da at {q['parent_rt']:.2f} min | "
              f"{q['parent_base_intensity']:.0f} | {q['d']:.2f} | {q['apex_diff']:.3f} | **{q['r']:.3f}** | "
              f"{'folded (+2Na form)' if q['coelute'] else 'kept apart: reported'} | "
              + " / ".join(f"{c.get(k, 0.0) / tot:.2f}" for k in ("base", "+Na", "+2Na", "+2Na+TPAO")) + " |")
print("\n<!-- raw -->")
for k in (7, 6):
    t = json.loads((D / f"rawev_run{k}.json").read_text())
    tab = t["table"]
    peak = max(x["P"] for x in tab)
    print(f"Run {k}: apex of the 8086.7 Da ions {t['apex']['P']:.3f} min, of its +Na ions {t['apex']['Na1']:.3f} min, of the 8128.5-8132.5 Da ions "
          f"{t['apex']['X']:.3f} min, of the 8152.65 Da ions {t['apex']['Na3']:.3f} min.\n")
    print("| rt, min | 8086.7 Da ions, % of their apex | +Na ions / 8086.7 | 8128.5-8132.5 Da ions / 8086.7 | 8152.65 Da ions / 8086.7 | mean mass in 8128.5-8132.5 |")
    print("| --- | --- | --- | --- | --- | --- |")
    for x in tab:
        if x["P"] < 0.2 * peak:
            continue
        print(f"| {x['rt']:.3f} | {100 * x['P'] / peak:.0f} | {x['Na1'] / x['P']:.3f} | {x['X'] / x['P']:.3f} | {x['Na3'] / x['P']:.3f} | {x['mX']:.2f} |")
    print()

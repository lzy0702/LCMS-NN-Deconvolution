"""Recall test on digitally spiked runs: do species of known composition, written into a real
run at known amounts, come back, and what else changes?

    python dev/digital-spike/recall.py CONFIG.json --out DIR [--jobs 2] [--keep]

CONFIG (JSON; paths relative to the file):

    {"base": "run.mzML",                    the unspiked profile run
     "spikegen": {...},                     spikegen's settings for the run: polarity, analyzer,
                                            rt_window, main {formula, charges}, level_basis, ...
                                            (everything but "input" and "runs"; see SPIKEGEN.md)
     "impurities": [{"name": "D1", "delta": "C-9H-12N-3O-5P-1S-1", "rt_shift": -1.2}, ...],
     "levels": [0.002, 0.001],              of the main species, as spikegen's "level"
     "seeds": [1, 2, 3],                    one spiked file per level and seed
     "arms": {"default": {"method": "a.yaml"},
              "elution": {"method": "a.yaml",
                          "set": {"deconvolution.shared_evidence_elution": true}}},
     "model": "ladder.onnx",                optional: a charge network for every arm
     "match": {"mass_da": 1.5, "rt_min": 0.3}}

Each arm processes the unspiked run once and every spiked file. A spike counts as found when a
reported species lies within ``match`` of its average mass and of the main species' retention
time plus its shift; its recovery is the species' base-form amount over the main species',
divided by the level the truth table says was realised. A report of a spiked run that is no
spike and has no species of the arm's unspiked run within 0.6 Da and 0.15 min is a new
report; a species of the unspiked run with no such partner in the spiked run is a lost one;
a lost one and a new one within ``match["mass_da"]`` and 0.15 min of each other are one
report whose mass moved, and count as that.
Writes DIR/recall.json and DIR/recall.md. Spiked files are deleted once processed unless
``--keep`` is given.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAME = (0.6, 0.15)  # Da, min: the same species in two runs of one arm


def _method(arm: dict, cfg_dir: Path, out: Path) -> Path:
    """The arm's method file: the one named, with the arm's ``set`` values written in."""
    import yaml

    src = (cfg_dir / arm["method"]).resolve()
    if not arm.get("set"):
        return src
    m = yaml.safe_load(src.read_text())
    for key, value in arm["set"].items():
        node = m
        *path, last = key.split(".")
        for part in path:
            node = node.setdefault(part, {})
        node[last] = value
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(m, sort_keys=False))
    return out


def _process(run: Path, method: Path, out: Path, model: Path | None) -> list[dict]:
    """The species ``lcmsdeconv process`` reports for ``run`` (cached in ``out``)."""
    res = out / "results.json"
    if not res.exists():
        cmd = [sys.executable, "-c", "import sys; from lcmsdeconv.cli import main; sys.exit(main())",
               "process", str(run), "--method", str(method), "--out", str(out), "--no-report",
               "--quiet"]
        if model is not None:
            cmd += ["--model", str(model)]
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "log.txt", "w") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
    return json.loads(res.read_text())["species"]


def _truth(path: Path) -> list[dict]:
    rows = [line for line in path.read_text().splitlines() if line and not line.startswith("#")]
    return list(csv.DictReader(rows))


def _near(s: dict, others: list[dict], tol=SAME) -> bool:
    return any(abs(o["mass_average"] - s["mass_average"]) <= tol[0]
               and abs(o["rt_apex"] - s["rt_apex"]) <= tol[1] for o in others)


def _score(species: list[dict], base: list[dict], truth: list[dict], match: dict) -> dict:
    main = max(species, key=lambda s: s["base_intensity"])
    spikes, taken = {}, []
    for row in truth:
        mass, rt = float(row["neutral_avg_da"]), main["rt_apex"] + float(row["rt_shift_min"])
        hits = [s for s in species if abs(s["mass_average"] - mass) <= match["mass_da"]
                and abs(s["rt_apex"] - rt) <= match["rt_min"] and s is not main]
        rec = {"mass": mass, "rt": round(rt, 3), "level": float(row["level_realised"]),
               "found": bool(hits)}
        if hits:
            s = max(hits, key=lambda s: s["base_intensity"])
            taken.append(s)
            rec.update(mass_read=s["mass_average"], rt_read=s["rt_apex"],
                       amount=s["base_intensity"] / main["base_intensity"],
                       charges=sorted(int(z) for z in s["charges"]))
            rec["recovery"] = rec["amount"] / rec["level"] if rec["level"] > 0 else None
        spikes[row["name"]] = rec
    rest = [s for s in species if not any(s is t for t in taken)]
    new = [s for s in rest if not _near(s, base) and not _near(s, taken)]
    lost = [s for s in base if not _near(s, species)]
    moved = []
    for b in list(lost):
        partner = [s for s in new if _near(s, [b], (match["mass_da"], SAME[1]))]
        if partner:
            moved.append((b, partner[0]))
            lost.remove(b)
            new.remove(partner[0])
    brief = lambda s: {"mass": round(s["mass_average"], 2), "rt": round(s["rt_apex"], 2),  # noqa: E731
                       "amount": s["base_intensity"] / main["base_intensity"]}
    return {"n_species": len(species), "spikes": spikes, "new": [brief(s) for s in new],
            "lost": [brief(s) for s in lost],
            "moved": [{"from": brief(b), "to": brief(s)} for b, s in moved]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1, help="lcmsdeconv runs at a time")
    ap.add_argument("--keep", action="store_true", help="keep the spiked files")
    args = ap.parse_args(argv)
    cfg_path = Path(args.config).resolve()
    cfg, out = json.loads(cfg_path.read_text()), Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    base = (cfg_path.parent / cfg["base"]).resolve()
    model = (cfg_path.parent / cfg["model"]).resolve() if cfg.get("model") else None
    match = {"mass_da": 1.5, "rt_min": 0.3, **cfg.get("match", {})}
    methods = {name: _method(arm, cfg_path.parent, out / "methods" / f"{name}.yaml")
               for name, arm in cfg["arms"].items()}

    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        unspiked = dict(zip(methods, pool.map(
            lambda name: _process(base, methods[name], out / "base" / name, model), methods)))
        records = []
        for level in cfg["levels"]:
            for seed in cfg["seeds"]:
                tag = f"L{level:g}_s{seed}"
                spiked, truth = out / f"{tag}.mzML", out / f"{tag}.truth.csv"
                done = all((out / tag / name / "results.json").exists() for name in methods)
                if not (done and truth.exists()):
                    gen = dict(cfg["spikegen"], input=str(base), runs=[{
                        "output": str(spiked), "truth": str(truth), "seed": seed,
                        "impurities": [dict(i, level=level) for i in cfg["impurities"]]}])
                    (out / f"{tag}.spikegen.json").write_text(json.dumps(gen, indent=1))
                    with open(out / f"{tag}.spikegen.log", "w") as log:
                        subprocess.run([sys.executable, "-I", str(HERE / "spikegen.py"),
                                        str(out / f"{tag}.spikegen.json")],
                                       stdout=log, stderr=subprocess.STDOUT, check=True)
                species = dict(zip(methods, pool.map(
                    lambda name, spiked=spiked, tag=tag: _process(
                        spiked, methods[name], out / tag / name, model), methods)))
                if not args.keep:
                    spiked.unlink(missing_ok=True)
                rows = _truth(truth)
                for name in methods:
                    records.append({"arm": name, "level": level, "seed": seed,
                                    **_score(species[name], unspiked[name], rows, match)})
                print(tag, "done", flush=True)

    (out / "recall.json").write_text(json.dumps(
        {"base": base.name, "arms": cfg["arms"], "match": match,
         "unspiked_species": {k: len(v) for k, v in unspiked.items()}, "runs": records}, indent=1))
    names = [i["name"] for i in cfg["impurities"]]
    lines = [f"Recall on {base.name}: {len(cfg['seeds'])} seed(s) per level; a cell is "
             "found/files (median recovery).", "",
             "| arm | level | " + " | ".join(names)
             + " | new reports | lost species | mass moved |",
             "|---|---|" + "---|" * (len(names) + 3)]
    for arm in methods:
        for level in cfg["levels"]:
            rs = [r for r in records if r["arm"] == arm and r["level"] == level]
            cells = []
            for n in names:
                got = [r["spikes"][n] for r in rs if r["spikes"][n]["found"]]
                rec = [g["recovery"] for g in got if g.get("recovery") is not None]
                cells.append(f"{len(got)}/{len(rs)}"
                             + (f" ({statistics.median(rec):.2f})" if rec else ""))
            lines.append(f"| {arm} | {100 * level:g} % | " + " | ".join(cells)
                         + f" | {sum(len(r['new']) for r in rs)}"
                         + f" | {sum(len(r['lost']) for r in rs)}"
                         + f" | {sum(len(r['moved']) for r in rs)} |")
    (out / "recall.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

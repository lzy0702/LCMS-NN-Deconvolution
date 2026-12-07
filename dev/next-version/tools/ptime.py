"""ptime.py: run time of process_run under base / rule A / mode h with nothing cached (pre014 item 6).

    python -I -B ptime.py RAW --est MODEL.onnx --label LABEL --out OUTDIR [--reps 3] [--threads 2]

One public Thermo run, method orbitrap_iprp_neg_oligo (single_charge False, no window), the private
src of pre014. The run is read once; one warm-up process_run with the comb (numba, file cache);
then --reps rounds, each timing process_run once per configuration (order rotated between rounds),
every measurement with a new ChargePredictor (new onnxruntime session) and no prediction cache.
Reported: wall seconds of process_run per measurement, medians, and the number of species of
1000-10000 Da (a check that the configurations are the ones meant). No file name of the raw file
is written.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

SP = Path("$SP")
D = SP / "sw086/pre014"
E0 = SP / "sw086/eval_cc41c38"
CONFIGS = json.loads((D / "tools/configs.json").read_text())
ORDER = ["base", "A", "h"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("--est", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--threads", type=int, default=2)
    args = ap.parse_args()
    sys.path.insert(0, str(SP / "sw086/measure/tools"))
    import mrun

    lcmsdeconv = mrun.setup(D / "src", E0 / "scripts", args.threads)
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.deconv.classical import make_predictor
    from lcmsdeconv.io.thermo import read_thermo_raw
    from lcmsdeconv.nn.infer import ChargePredictor
    from lcmsdeconv.process import _isotope_mode, process_run
    import validate_oligo_runs as v

    t0 = time.perf_counter()
    run = read_thermo_raw(args.raw)
    key = v.run_key(args.raw)
    load_s = time.perf_counter() - t0

    def method_for(sets):
        m = Method.load("orbitrap_iprp_neg_oligo")
        m.deconvolution.single_charge = False
        for k, val in sets.items():
            setattr(m.deconvolution, k, val)
        return m

    m0 = method_for({})
    comb = make_predictor("comb", z_max=min(int(m0.deconvolution.charge_range[1]), 60),
                          instrument=m0.instrument if _isotope_mode(m0) else None)
    t0 = time.perf_counter()
    process_run(run, m0, predictor=comb, trace=None, provenance=False)
    warm_s = time.perf_counter() - t0
    out = {"key": key, "label": args.label, "est": Path(args.est).name, "lcmsdeconv": lcmsdeconv.__version__,
           "load_s": round(load_s, 1), "warmup_comb_s": round(warm_s, 1), "threads": args.threads,
           "measurements": [], "order": []}
    args.out.mkdir(parents=True, exist_ok=True)
    fn = args.out / f"time_{key}_{args.label}.json"
    for rep in range(args.reps):
        order = ORDER[rep % 3:] + ORDER[:rep % 3]
        out["order"].append(order)
        for name in order:
            method = method_for(CONFIGS[name])
            pred = ChargePredictor(args.est, instrument=method.instrument)
            t0 = time.perf_counter()
            result = process_run(run, method, predictor=pred, trace=None, provenance=False)
            dt = time.perf_counter() - t0
            n = sum(1 for s in result.species if 1000.0 <= s.mass <= 10000.0 and s.adduct_form_of is None)
            out["measurements"].append({"rep": rep, "config": name, "seconds": round(dt, 2), "n_species": n,
                                        "timings": {k: round(float(x), 2) for k, x in result.timings.items()
                                                    if isinstance(x, (int, float))}})
            print(f"{key} {args.label} rep {rep} {name}: {dt:.1f} s, {n} species", flush=True)
            del pred, result
            fn.write_text(json.dumps(out, indent=1))
    med = {c: statistics.median(m["seconds"] for m in out["measurements"] if m["config"] == c) for c in ORDER}
    out["median_s"] = {c: round(x, 2) for c, x in med.items()}
    out["ratio_to_base"] = {c: round(med[c] / med["base"], 3) for c in ORDER}
    fn.write_text(json.dumps(out, indent=1))
    print(f"{key} {args.label} medians {out['median_s']} ratios {out['ratio_to_base']}", flush=True)


if __name__ == "__main__":
    main()

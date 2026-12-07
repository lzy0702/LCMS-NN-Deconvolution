"""psynth.py: dx-decoder/tools/dxsynth.py with the private src of pre014 as default, and the
zero-signal prototype (process.no_signal_species at snr 0 and 3) counted per configuration: the
reports it would drop and the true species among them ("nosig0", "nosig3": dropped, matched lost).

    python -I dxsynth.py --preset oligo_iprp --seeds 1000,1001,1002,1003 --est comb|MODEL.onnx
                         --label LABEL --configs CONFIGS.json [--only NAME,...] --out OUTDIR
                         [--src SRC] [--threads 2]

Each seed's run is built and scored as benchmark_synth.run_one builds and scores it (make_run with
2 peaks, 3 minutes, 1 scan/s, the default generator; the preset's method; process_run; score_species
"merged" with "separate" beside it), the predictor made as process_run makes it from a model path
(make_predictor with the method's providers, z_max and isotope-mode instrument; a network with
isotope channels gets the method's instrument), with the private src (asserted). Each configuration
sets dx-decoder options on method.deconvolution (see dxrun.py). Predictions are cached per input
(pass 0 of every configuration reads the same grid).

Writes OUTDIR/synth_{PRESET}_{LABEL}.json, rewritten after every run.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

SP = Path("$SP")
D = SP / "sw086/pre014"
E0 = SP / "sw086/eval_cc41c38"
STAT = collections.Counter()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", required=True)
    ap.add_argument("--seeds", default="1000,1001,1002,1003")
    ap.add_argument("--est", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--configs", required=True, type=Path)
    ap.add_argument("--only", default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--src", type=Path, default=D / "src")
    ap.add_argument("--threads", type=int, default=2)
    args = ap.parse_args()

    sys.path[:0] = [str(args.src), str(E0 / "scripts")]
    import lcmsdeconv

    got = str(Path(lcmsdeconv.__file__).resolve())
    assert got.startswith(str(args.src.resolve()) + "/"), got
    import onnxruntime as ort

    orig_sess = ort.InferenceSession

    def session(p, sess_options=None, providers=None, provider_options=None, **kw):
        so = sess_options if sess_options is not None else ort.SessionOptions()
        so.intra_op_num_threads = int(args.threads)
        so.inter_op_num_threads = 1
        return orig_sess(p, sess_options=so, providers=providers, provider_options=provider_options, **kw)

    ort.InferenceSession = session
    import benchmark_synth as bs
    from lcmsdeconv.deconv.classical import make_predictor
    from lcmsdeconv.process import _isotope_mode, process_run
    import lcmsdeconv.process as PRm

    configs = json.loads(args.configs.read_text())
    if args.only:
        configs = {k: configs[k] for k in args.only.split(",")}
    seeds = [int(x) for x in args.seeds.split(",")]
    fn = args.out / f"synth_{args.preset}_{args.label}.json"
    out = {"preset": args.preset, "est": Path(args.est).name, "label": args.label, "src": str(args.src),
           "lcmsdeconv": lcmsdeconv.__version__, "runs": {}}
    if fn.exists():
        out["runs"].update(json.loads(fn.read_text()).get("runs", {}))
    args.out.mkdir(parents=True, exist_ok=True)
    for seed in seeds:
        run, truth, method0, cfg = bs.make_run(args.preset, seed, n_peaks=2, rt_range=(0.5, 3.5),
                                               scan_rate_hz=1.0, generator="default")
        truth_d = truth.to_dict()
        d0 = method0.deconvolution
        pred = make_predictor(args.est, providers=list(d0.providers),
                              z_max=min(int(d0.charge_range[1]), 60),
                              instrument=method0.instrument if _isotope_mode(method0) else None)
        if getattr(pred, "iso_channels", False) and getattr(pred, "instrument", None) is None:
            pred.instrument = method0.instrument
        cache: dict = {}
        orig_pg = pred.predict_grid

        def predict_grid(grid, intensity, noise_sigma, cache=cache, orig_pg=orig_pg):
            a = np.ascontiguousarray(intensity)
            k = (grid.mz_min, grid.mz_max, grid.step, grid.polarity, float(noise_sigma), a.dtype.str,
                 a.size, hashlib.sha1(a.view(np.uint8)).hexdigest())
            hit = cache.get(k)
            if hit is None:
                hit = cache[k] = orig_pg(grid, intensity, noise_sigma)
                STAT["predict_calls"] += 1
            else:
                STAT["cache_hits"] += 1
            return hit

        pred.predict_grid = predict_grid
        per = out["runs"].setdefault(str(seed), {})
        for name, sets in configs.items():
            method = bs.preset_method(bs.PRESET_BUILDS.get(args.preset, {}).get("centroid", {}).get(
                "base_preset", args.preset))
            for k_, val in sets.items():
                setattr(method.deconvolution, k_, val)
            t0 = time.perf_counter()
            result = process_run(run, method, predictor=pred, trace=None)
            dt = time.perf_counter() - t0
            listed = [s.to_dict() for s in result.species]
            merged = bs._score(listed, truth_d, "merged")
            separate = bs._score(listed, truth_d, "separate")
            ns = {}
            for snr_ in (0.0, 3.0):
                fl = PRm.no_signal_species(result.species, run, snr=snr_)
                kept_ = [s.to_dict() for s, f in zip(result.species, fl) if not f.get("drop")]
                mk = bs._score(kept_, truth_d, "merged")
                ns[f"nosig{int(snr_)}"] = {"dropped": len(listed) - len(kept_),
                                           "n_predicted": mk.get("n_predicted", 0),
                                           "n_matched": mk.get("n_matched", 0),
                                           "matched_lost": merged.get("n_matched", 0) - mk.get("n_matched", 0)}
            # item 8: the profile splits made on decoder evidence (PRE014_U), each with the nearest true
            # species (same scoring tolerances: 100 ppm or 0.5 Da, 0.5 min); one that matches none is an adduct
            # form of its parent reported apart
            from lcmsdeconv.evaluate import _truth_components
            tcs = _truth_components(truth_d)
            dsp = []
            by_id = {s_["id"]: s_ for s_ in listed}
            for o in (getattr(result, "adduct_profile_checks", None) or []):
                if not o.get("decoder_evidence"):
                    continue
                sp_ = by_id.get(o.get("species")) if o.get("species") is not None else None
                m_ = float(sp_["mass"]) if sp_ else float(o.get("mass") or 0.0)
                rt_ = float(sp_["rt_apex"]) if sp_ else float(o.get("excess_apex") or 0.0)
                near_ = [abs(m_ - t_["mass"]) for t_ in tcs
                         if t_.get("rt") is None or abs(float(t_["rt"]) - rt_) <= 0.5]
                dm_ = min(near_) if near_ else None
                dsp.append({"outcome": o.get("outcome"), "rule": o["decoder_evidence"]["rule"],
                            "caps": bool(o.get("decoder_caps")), "parent_mass": o.get("parent_mass"),
                            "form": o.get("form"), "mass": round(m_, 2), "rt": round(rt_, 3),
                            "percent_of_run": o.get("percent_of_run"), "share_of_form": o.get("share_of_form"),
                            "z": o.get("z_remainder"), "n_confirm": (o.get("confirmation") or {}).get("n"),
                            "nearest_truth_dmass": None if dm_ is None else round(dm_, 2),
                            "true_species": bool(dm_ is not None and dm_ <= max(0.5, 100e-6 * m_)),
                            "why": o.get("candidate_reason")})
            per[name] = {"sets": sets, "seconds": round(dt, 1), "n_species": len(listed), **ns,
                         "decoder_splits": dsp, "u": __import__("os").environ.get("PRE014_U", ""),
                         "n_predicted": merged.get("n_predicted", 0), "n_matched": merged.get("n_matched", 0),
                         "tiers": merged.get("tiers", {}),
                         "separate": {"n_predicted": separate.get("n_predicted", 0),
                                      "n_matched": separate.get("n_matched", 0)},
                         "masses": sorted(round(float(s["mass"]), 2) for s in bs._reports(listed, "merged"))}
            fn.write_text(json.dumps(out, separators=(",", ":"), default=float))
            r = per[name]
            det = {t: (round(x["recall_detectable"], 3) if x["recall_detectable"] is not None else None)
                   for t, x in r["tiers"].items()}
            print(f"{args.preset} {seed} {args.label} {name}: predicted {r['n_predicted']} matched "
                  f"{r['n_matched']} detectable recall {det}; {dt:.0f}s", flush=True)
        del cache
    print(f"done {dict(STAT)}", flush=True)


if __name__ == "__main__":
    main()

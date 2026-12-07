
## Commands

All paths are relative to this directory (`SP/sw086/pre014`) unless they start with `SP/`;
`PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python`, always `-I -B`; every tool asserts that
`lcmsdeconv` is imported from `src/`. Jobs ran with `OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
MKL_NUM_THREADS=2 NUMBA_NUM_THREADS=2 NUMBA_CACHE_DIR=numba`, `nice -n 10`, one lane each.

| item | command | output |
| --- | --- | --- |
| 1, 5 | `tools/p1.sh RUN gw5 gw5 --configs tools/configs.json` (RUN = HNC, RNC, RGA, HGA; also `gc5 gc5`, and `comb comb ... --only base,A`); it runs `$PY -B -I tools/prun.py RAW --est MODEL --label L --targets T --out out/pub --threads 2 --comb-ref SP/sw086/measure/out/RUN_comb.json` | `out/pub/RUN_{gw5,gc5,comb}.json`, `logs/pub_*.log` |
| 1, 5 | `$PY -I -B tools/pubsum.py > out/pubsum.md` | tables of items 1 and 5, `out/pubsum.json` |
| 1 | `$PY -I -B tools/mkreports.py`; `tools/ev1.sh RUN` (dx-class `evid.py`, unchanged); `$PY -I -B tools/pclass.py > out/class/pclass.md` | `out/class/` |
| 2, 5 | `tools/ps1.sh PRESET gw5 gw5` (PRESET = oligo_orbitrap, oligo_iprp, oligo_iprp_centroid, oligo_rda; also `gc5 gc5`, `comb comb --only base,A`); it runs `$PY -B -I tools/psynth.py --preset PRESET --est MODEL --label L --out out/synth --threads 2 --configs tools/configs.json` | `out/synth/synth_PRESET_L.json` |
| 2, 5 | `$PY -I -B tools/synsum.py > out/synsum.md` | tables, `out/synsum.json` |
| 3 | `tools/cap1.sh real`, `tools/cap1.sh lone` (`tools/caprun.py` around `SP/recipe4/eval_gpu5/tools/real_env.py` and `blindspot.py`); `$PY -I -B tools/capsum.py > out/cap/capsum.md` | `out/cap/` |
| 4 | `tools/rda1.sh K gw5 A` (K = 1..11; `gc5`; `h`; `base` for K = 1, 2); `$PY -I -B tools/rdascore.py gw5_A out/rda/gw5_A gw5` (and gw5_h, gc5_A, gc5_h; base: `out/rda_ref/...`); `$PY -I -B tools/rdasum.py > out/rdasum.md`; `tools/rdadiff.py gw5_base_g8 gw5_A`; `tools/rdacmp.py` | `out/rda/EST_CFG/runK/results.json`, `out/rda_score/*.json` |
| 6 | `tools/tm1.sh gw5 RGA HGA`, `tools/tm1.sh gc5 RGA HGA` (all three lanes held; `tools/ptime.py RAW --est MODEL --label L --out out/time --reps 3 --threads 2`); `$PY -I -B tools/timesum.py` | `out/time/time_*.json`, `logs/time_*.log` |
| queue | `tools/batch4.sh` (workers `tools/qrun.sh` on `logs/queue4.txt`, groups `tools/groups/g*.sh` through `tools/chain.sh`) | `logs/batch1.txt`, `logs/batch3.txt`, `logs/batch4.txt` |

The uploaded raw files are found by pattern in `tools/rawpaths.sh`; their names are in no output.

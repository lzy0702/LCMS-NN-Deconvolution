# Public-data evaluation: analyst tables and scoring scripts

Material behind `../public_eval_interim.md` and `../public_eval_full.md`.
Chinese translations: `../public_eval_interim.zh.md` and `../public_eval_full.zh.md` (the English reports are authoritative).

`smi/` - the simulated manual interpretation (SMI), one table per read file:

| file | run(s) |
|---|---|
| `rpnc.tsv`, `rpga.tsv`, `hinc.tsv`, `higa.tsv` | Thermo IPRPLC_NC, IPRPLC_GalNAc, IPHILIC_NC, IPHILIC_GalNAc |
| `aso.tsv`, `sirna.tsv` | Zenodo 2D-LC ASO and siRNA_AS |
| `let7.tsv` | D2 Synthetic_let7 |
| `d3wrm.tsv` | D3 oligo map 20220525_WRMnew_B (five windows) |
| `d5cluc.tsv`, `d5epo.tsv`, `d5bnt.tsv` | D5 (PXD033334) Cluc, Epo and BNT162b2 digests |
| `d6.tsv` | D6 (PXD070755), three runs, one window each |
| `pbar.tsv`, `pglp.tsv`, `pmyc.tsv` | peptides 053 (barstar), 017 (GLP-1), 027 (MYC) |

`smi/timing.md` is the wall-clock log of the readings and what the analyst was allowed to know.

`tools/` - the scorers (plain Python 3, run with `python -I`):

* `smi_vs_truth.py` - SMI rows against a harness truth CSV (monoisotopic, grouped by composition;
  `--windows` for in-window recall, `--forms` for rows recorded only as an adduct/end-group form).
* `win_recall.py` - the software's `matches.csv`/`missed_truth.csv` regrouped the same way.
* `smi_thermo.py`, `thermo_score.py` - the Thermo paper's Table 1 / Fig. S19-S21 species, from
  `scripts/validate_oligo_runs.py` (they find the checkout themselves, or set `LCMSDECONV_REPO`).
* `smi_zenodo.py` - the 2D-LC paper's figure species.
* `smi_vs_software.py` - analyst rows against a software `results.json`, no truth needed.
* `pepscore.py` with `peptide_truth.json` - a crude peptide run against its sequence's synthesis
  by-products, with a decoy estimate of chance matches; `smi2res.py` turns an analyst peptide
  table into input for it, `sw_only.py` classifies the software species the analyst lacks.
* `pep_all.py` - runs `pepscore.py` over a directory of peptide results and writes one table
  row per run with the job's wall clock and peak memory from the batch logs; `pep_summary.py`
  aggregates that table by peptide family (the numbers of the full report's peptide section).

The harness truth CSVs and their scorer are built from the public deposits listed in
`dev/next-version/public_oligonucleotide_data.md`; they are not in the repository.

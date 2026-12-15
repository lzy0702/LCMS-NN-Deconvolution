# Detecting more: a plan in four phases (proposed 2026-12-14)

**Status: a plan; nothing in it is built beyond the phase 1 benchmark.** It was written in a
separate working session and passed on by the user on 2026-12-14, together with the phase 1
baseline measured there the same day. The user asked for the notes of this branch to be
written in too: they are the paragraphs headed **Note (this branch)** and the last section.
Numbers are measurements only where the text says so; every acceptance figure is a target.

The ruler comes before the changes to detection. Phase 1 turns the existing spike recall test
into a standing benchmark; phase 2 adds a candidate test on the two-dimensional traces; phase 3
replaces the fixed gates by a calibrated score; phase 4 trains a transformer judge with a
feature FFN. Each phase has acceptance numbers, and one that fails them stops the work at the
phase before. The first three reuse functions already on this branch and need no new
dependency; phase 4 needs a new data tool and training code, and whether to do it is decided
after the first three are accepted. In the assessment this plan answers these were proposals 2,
3 and 4; the order here is 4, 2, 3, because without a benchmark the later changes cannot be
judged. The evidence and the acceptance numbers come from Orbitrap oligonucleotide data; what
other sample types need is in "Scope by sample type".

## The phases at a glance

| phase | content | main places of change | acceptance | size |
| --- | --- | --- | --- | --- |
| 1 | standing spike benchmark | `dev/digital-spike/recall.py` | recall by recorded signal, detection probabilities and side-effect counts; baseline of the defaults archived | small |
| 2 | candidate test on 2D traces | new module `deconv/trace_test.py`, `decode.refine_candidate_masses`, `features/regions.py`, method files | recall of spikes with half or more of their signal recorded reaches 85 %; no literature species and no found review row lost | large |
| 3 | calibrated score | new module `deconv/score.py`, report layer | recall not below phase 2 at the same number of false reports; decoy-estimated false rate matches the measured one on synthetic data | medium |
| 4 | trained feature FFN and judge | new candidate-patch data tool and training code, `deconv/score.py` | on held-out base files, recall above phase 3 at the same number of false reports, else not adopted | large, optional |

## Scope by sample type

The framework holds for every sample type, but the choice of evidence and the acceptance
numbers hold only for Orbitrap oligonucleotide data. For another type, phase 1 first rebuilds
the baseline on that type's data, phase 2 adjusts its evidence as below, and phase 3 is
calibrated per type.

| sample type | data in the repository | usable as is | must change |
| --- | --- | --- | --- |
| oligonucleotides, Orbitrap, stored threshold | 4 public runs, 11 confidential runs, spike tests | all | nothing; the reference case of this plan |
| peptides, Q-TOF, full spectra | 36 public crude SPPS runs without impurity truth; a synthetic set | per-scan traces, co-elution correlation, isotope agreement, own-elution share | the stored-point count test says nothing on full spectra: an intensity-over-local-noise test instead; misses grouped by signal-to-noise, not by recorded share; charges 1 to 8 only, so two charge states cannot be required |
| intact proteins, ToF, isotopes unresolved | synthetic only | co-elution of charge states, own-elution share | no isotope-direction evidence: envelope windows instead; forms 1 Da from the main component cannot be separated and are not targets |
| polymers (PEG and the like) | synthetic only | co-elution and charge-ladder evidence | neighbouring degrees of polymerisation and two sodium exchanges differ by 0.06 Da: the repeat-unit series is a prior, and decoy offsets avoid the repeat unit |
| glycans, native SEC, small molecules | method files exist; results not checked this time | not checked | not checked |

Changes per phase for other types:

- **Phase 1.** One baseline per sample type, with acceptance numbers of its own. Peptides use
  the 36 public runs as bases, with the generator set not to cut low points (the option
  exists). Spike lists per type; for peptides missing residues, protecting-group remnants and
  oxidation. Proteins and polymers have only synthetic data until real data come.
- **Phase 2.** `candidate_evidence` picks its evidence by data kind: the count test for data
  with a stored threshold, the intensity ratio of predicted to control positions on full
  spectra, no isotope-direction items where isotopes are unresolved. Peptides are judged
  mainly by the isotope chain, the number of charge states second. The target list's series
  change with the type; for peptides missing and repeated residues, protecting-group remnants,
  oxidation, dehydration and deamidation.
- **Two confusions particular to peptides.** Loss of NH3 and an ammonium adduct are both a
  17.03 Da ladder; the development record has a target peptide's amount given to another
  species, and the setting that splits signal by each species' own base peaks is available. A
  form that co-elutes with the main component and differs by 0.98 Da cannot be separated by
  elution or by m/z and is not reported as a species of its own.
- **Phase 3.** Scores are fitted and calibrated per sample type and instrument kind, with no
  shared coefficients. Decoy offsets avoid the type's modification mass differences.
- **Phase 4.** Self-supervised pre-training of the feature FFN on real runs is done per sample
  type and instrument kind (peak shapes, resolving power and noise differ); pre-training on
  synthetic data can be shared. By the count of real runs the 36 public peptide runs serve
  better than the 4 public oligonucleotide runs; oligonucleotides need the confidential runs
  or new ones.

**Note (this branch, measured 2026-12-11 and 2026-12-14), on the two peptide confusions.**

- On the public peptide runs the 17.03 Da ladder is the peptide's in-source loss of NH3, not
  an ammonium adduct: the M-NH3 trace follows the peptide's (r 0.99-1.00, same apex scan, no
  peak of its own), and the peptide's own +NH4 trace does not (README, "Planned: in-source
  losses of peptides and the NH4 type").
- The setting meant above, `deconvolution.shared_evidence_own_columns`, was measured on the 36
  peptide runs: it changes 12 of about 2490 species and no target. It does not undo the case
  of run 028, which the default makes (the peptide 2.6 % of the run, its loss of NH3 34.6 %
  with 84 % in "+NH4"). The bound on adduct columns (`deconvolution.adduct_ratio_bound`, 10)
  is being measured on 24 peptide runs, with and without `adducts.evidence_from_run`. The mend
  planned in the README: no NH4 in the peptide method by default, and an envelope at -17.03 or
  -18.01 Da whose trace follows a species' is that species' in-source loss, in the order of
  readings the user set (quoted there).
- The +0.98 Da form that co-elutes: not a species of its own, agreed. But where something
  appears it is reported for a person to decide (the user, 2026-12-14, on weak forms far from
  the main peak: "它既然出现了就应该汇报出来，由人类裁决它是否计入总含量计算"), so it is marked
  on the main species' row where the isotope check finds excess at +1, not dropped silently.
  The same holds for deamidation and for any difference near a whole number of isotope
  spacings (README, in-source losses item 4).

## Phase 1: a standing spike benchmark

`recall.py` already makes spiked files per level, seed and combination of settings and counts
found spikes, recovery, new reports, lost reports and moved masses. Six things are added:

1. **Grouping by recorded signal.** The generator's truth table states how much of each spike's
   signal stays above the stored threshold. Scoring reads this share and splits the spikes
   into half or more and less than half, with a recall for each. The first group is what the
   software should find; the second is the acquisition's limit.
2. **Detection probability.** Per spike position and level, the number of times found over the
   number of seeds, and the lowest level found more than half the time. A single seed's yes or
   no no longer stands for a detection limit.
3. **Coverage.** Three public runs (RP conjugate, HILIC unconjugated, HILIC conjugate), three
   positions each (before, after and with the main peak), seven levels from 2 % to 0.01 %.
   First one seed per level, then five seeds at the two or three levels at the edge.
4. **One spike per file.** The three spikes are now written into one file, and the record shows
   them interfering: the spike before the main peak joins two ion-current peaks into one
   region, and the co-eluting spike moves a nearby weak species' candidate by one isotope
   spacing. At the edge levels a version with one spike per file is made.
5. **Scoreboard.** Each run writes one line: recall of the recorded group, recall of the
   unrecorded group, new reports that are not spikes, lost reports, moved masses, run time. A
   comparison script compares two results and fails on any lost literature species.
6. **Confidential data.** The same script runs on the machine that holds them and keeps only
   the counts.

**Acceptance.** The comb and the window network each give a baseline with the defaults,
archived (measured below).

**A point for the user to decide.** The generator writes base forms only. Real impurities carry
the main component's adduct forms, so their ion current is higher and they are more readily
put into a region. Whether the generator gets an option to write adduct forms at the main
component's measured ratios is the user's decision, as the generator is the user's tool. (The
same item is in the README's spike-in section, "For the generator", item 4.)

**Note (this branch, 2026-12-15): the option exists.** The user passed on the code of spikegen
0.2.0 and 0.3.0 (0.1.0 and 0.1.2 are lost; 0.2.0 is byte for byte the copy in
`dev/digital-spike/`). 0.3.0, dated 2026-12-13 and used for the baseline below, writes adduct
forms when a configuration asks for them: scheme `synthetic` (forms and ratios to the spike's
base form given; each form copies the spike's elution and charges) or `measured` (the main
species' own forms measured on the base file, per scan and charge, and copied only where they
pass its checks: at least 0.3 % of the main's base form, trace r >= 0.8 with the main's, 60 %
of the isotope peaks found with cosine >= 0.9, m/z within 5 ppm). Each species has its own
random stream, so a file with adducts and one without, same seed, differ only by the adduct
signal. The sentence above was written against 0.2.0. Whether adduct forms become the
benchmark's default stays the user's decision.

**Scoring spikes written with adduct forms (agreed by the user 2026-12-14).** Where the
generator writes a spike's adduct forms, some forms will be too weak to be measured. A form
that cannot be measured and is not found is the acquisition's limit, not a miss; a form of any
strength that is read wrongly is an error. Five rules:

1. **Detection is per species.** The adduct forms are not targets of their own. The spike's
   group (recorded or not, item 1) stays set by its base form's recorded share, since the
   species is reported at its mass through its base form.
2. **Forms are scored apart, each by whether it can be measured.** The truth table gives each
   written form its own recorded share (`height_kept_fraction`, the field spikebench groups
   spikes by); a form with less than half its signal recorded is
   counted as "not measurable" and apart, not as missed, and a form with half or more that is
   not linked to its species is a miss. On full spectra with no stored threshold (Q-TOF) the
   limit is the form's expected peak height over the local noise, as the generator computes
   it, at a value fixed before the runs (three, say), not set after the results are seen. At
   low levels nearly every form is unmeasurable (a +K form at 5 % of the base form of a 0.1 %
   spike is 0.005 % of the main species), so the form scores mean most at 2 % to 0.5 %; at low
   levels the forms matter by the ion current they add to the spike's elution band.
3. **Unmeasurable excuses absence only.** A form of any strength, measurable or not, that is
   reported as a species of its own, takes signal from another species, or moves the spike's
   mass or its monoisotopic pick, is counted as an error. (On the synthetic presets
   `adducts.evidence_from_run` over all species moved a cyanoethyl impurity by 4.4 Da through
   a +K column: that kind.)
4. **Two recoveries.** The main recovery stays on the base form, as the report's amounts are
   (adduct forms are not merged by default, decided by the user). A second line gives the
   recovery with the forms, against two truths: the measurable forms only, and every form
   written. Their difference is what the threshold took, the acquisition's share, not the
   software's error.
5. **A base-form-only arm stays** as a control, so that results remain comparable with the
   phase 1 baseline below.

**How spikegen 0.3.0 marks the forms that must be found (read from its code, 2026-12-15).**
Every form has a truth row (`kind` adduct). `detect_required` is true where the form's
strongest expected isotope peak (no counting noise) at its apex reaches the stored threshold on
its second charge state (`detect_rule: two_charges`, the default, "as a deconvolution needs
two"; `one_charge` uses the strongest), and the form is not "confounded" (the base file
already has signal at its position above 0.3 of its level). A form not required is scored for
interference only. That is rules 2 and 3 in kind, with two differences:

- **The limit.** 0.3.0 asks one point, the top of one isotope peak at the apex, to reach the
  threshold; rule 2 asks half the form's signal to be recorded. A form just past 0.3.0's limit
  keeps far less than half (the other isotope peaks, the flanks and the other scans fall
  below the threshold), so it is required there and unmeasurable here; part of the missed
  forms in the adduct table below may be such (scheme meas, 76 required forms: comb 56 missed
  on 2026-12-13 and 51 with the new defaults, v6w 53 and 48; both runs scored by spikebench
  0.1.0 on files of spikegen 0.3.0). The truth row carries
  both measures (`apex_over_threshold_2nd_charge`; `level_area_kept` against
  `level_area_injected`, and `height_kept_fraction`), so the adduct table can be scored both
  ways from the same files.
- **Forms on signal already there.** 0.3.0's "confounded" class is a third case rule 2 did not
  name: a form whose position holds signal of the base file cannot be judged found or missed.
  Taken into rule 2: such forms are counted apart, and scored for interference only.

Its second-charge-state condition agrees with the user's rule for species seen in one charge
state; for a form linked to its species it matters less, since the fit gives the form the
species' charge states.

**How spikebench 0.1.0 scores them (read from its code, passed on by the user 2026-12-15).**
Spikes are grouped as "recorded" (`height_kept_fraction` >= 0.5), "not recorded", and "on base
signal" (`base_signal_at_position_rel_level` > 0.3), the last scored apart. An injected adduct
form is "linked" when its parent spike was found and the parent species carries the form (any
adduct fraction above zero under the form's label, an entry in `adduct_forms`, or a species
marked as the parent's form), "separate" when an unaccounted new species lies at the form's
mass and the parent's time, else "missed". The adduct table of the baseline counts every
`detect_required` form; forms not required count only when found. Its scoreboard also splits
the required forms by whether the parent was found and by the form's ratio to the parent
(< 3 %, 3-10 %, >= 10 %), and pairs each adduct file with the same file without adducts
(spikes lost or gained, base species lost, new reports, literature species, split by whether
a form sits on base signal). Against rules 1-5:

- **A form of a missed parent is counted as a missed form.** Nothing can link to a parent that
  was not reported, and a parent may be "not recorded" while its forms are `detect_required`
  (one point at the threshold suffices for the form, half the height for the parent). Rule 1
  scores such forms under "parent not found", apart from the form misses. The scoreboard's
  split by parent gives this count directly.
- **One measure for spikes and forms.** spikebench groups spikes by `height_kept_fraction`;
  rule 2 uses the same field for each form (it is in every truth row), so that a form and its
  spike are judged alike.
- **"Linked" asks only for a fraction above zero.** The fit gives every species columns for
  the run's adduct types, so a form can count as linked with a fraction far from the one
  written. Rule 3 in amounts: the fitted fraction is compared with `adduct_rel_realised` and the
  ratio is reported; a form linked at a fraction several times off is counted apart.
- **"Separate" is counted as found.** Under rule 3 a form read as a species of its own, not
  marked as its parent's form, is an error (the report names a species that is not there),
  though better than a silent miss; it is counted apart from both found and missed.
- **What rule 3 adds to the pairing.** The pairing counts spikes and base species lost and new
  reports; rule 3 also asks for the spike's mass (and monoisotopic pick) in the file with
  adducts against the file without, so a move like the 4.4 Da one above is seen.
- **Recovery.** spikebench's recovery is the base form's, as rule 4's main line; the second
  line with the forms is to be added.

The scorer imports a `literature.py` that was not passed on. Re-scoring needs only the
results directory of a run (`runs/<arm>/<dataset>/*.json.gz` and `truth/<dataset>/*.truth.csv`),
no spiked files.

**Note (this branch).** For peptide spikes: a spike at -17.03 or -18.01 Da (or their sum) from
the main species that co-elutes with it is what the planned in-source rule claims as the main
species' own loss. Such spikes are written eluting apart, or scored as "read as an in-source
loss", not as misses; the same for +0.98 Da co-eluting. Data placement follows the user's
ruling (verbatim): "保密数据只在本地跑，公开数据在colab跑" (confidential data are processed
only on the local machine; public data may run on Colab).

### Phase 1 baseline, measured 2026-12-14 (outside this branch)

All figures from that session's `results/*/scoreboard.md`, read back there; the 2026-12-13
baseline from its earlier scoreboard.

What ran:

- Code: this branch at 3f139a6, installed from source (reports 0.1.3). The 2026-12-13 baseline
  used the test kit's wheel 0.1.3+e914257.
- The two defaults of 6895bc8: `deconvolution.shared_evidence_elution: true`, and
  `regions.mass_traces: true` in `orbitrap_iprp_neg_oligo`; both read back as true after
  installing.
- spikebench 0.1.0, spikegen 0.3.0; runs RGA, HNC and HGA (the IP-RPLC conjugate, IP-HILIC NC
  and IP-HILIC conjugate runs); spike positions D1, D2, D3 (before, after, with the main
  species); seven levels. Spike inputs equal the baseline's line by line.
- Arms: comb, and v6w (window network `ladder_v6_window.onnx`).
- Control: the same branch with both new defaults false, main table only.
- RGA's edge levels taken by hand as the union of the baseline's and the new ones (0.5, 0.2,
  0.1, 0.05, 0.02 %); HNC's and HGA's by vote, the same as the baseline's.
- Not run: confidential data (not available there).

Main table (one seed; recorded group, 41 cases):

| arm | baseline 2026-12-13 | new defaults | new defaults switched off |
| --- | --- | --- | --- |
| comb | 21/41 | 25/41 | 21/41 |
| v6w | 24/41 | 28/41 | 24/41 |

- The unrecorded group stays at 0/20. No literature species lost (RGA 5/5, HNC 20/20, HGA 6/6).
- The control equals the baseline in every entry of the main table (new, lost, moved,
  recovery, base species, detection grid): the branch's other ~40 commits do not change the
  main table, and the gain is all from the two new defaults.
- Side effects: new reports comb 18 -> 19, v6w 27 -> 28; lost comb 14 unchanged, v6w 18 -> 19;
  moved unchanged (3 / 4). Base species comb 66/65/13 -> 66/66/13, v6w 89/87/17 -> 89/89/18.
- Recovery: RGA median 1.016 -> 0.998, lower end of the range 0.961 -> 0.92; HGA range
  0.821-1.024.
- Time (s per file, one machine): comb 57.5 (on) against 64.8 (off), v6w 253.4 against 263.5;
  no measurable cost. The baseline's 53.9 / 219.7 are from another machine.

Detection probability (seeds pooled; changes from the baseline, the same for both arms):

- RGA D1: 0.2 % 0/5 -> 5/5, 0.1 % 0/5 -> 5/5, 0.05 % still 0/5. Lowest level found more than
  half the time 0.5 % -> 0.1 %.
- HGA D1 and D2: 2 % 0/5 -> 5/5; the lowest level from "not reached" to 2 %. HGA D3 still 2 %
  (0.5 % 0/5).
- HNC unchanged: comb D1 0.2 %, D2 0.1 %, D3 0.5 %; v6w D1/D2 0.05 %, D3 0.5 % (0.5 % 4/5).
- RGA D3 0.1 % 3/5, as the baseline.

Misses left in the recorded group:

- comb 16: HGA 8 (D1 0.5-0.05 % four, D2 0.5-0.1 % three, D3 0.5 % one), HNC 3 (D1 0.1 and
  0.05 %; D2 0.05 %), RGA 5 (D1 0.05/0.02/0.01 %, D3 0.05/0.02 %).
- v6w 13: the same less HNC's three.
- HGA holds 8 in both arms. The cause was not traced again; the report of 2026-12-11 put it on
  regions taken from the whole run's ion current.

Adducts (required forms: linked / apart / missed; the schemes as spikebench names them):

| arm, scheme | baseline | new defaults |
| --- | --- | --- |
| comb meas | 19/1/56 | 24/1/51 |
| comb syn | 21/0/27 | 22/0/26 |
| v6w meas | 22/1/53 | 27/1/48 |
| v6w syn | 21/1/26 | 24/1/23 |

- Base species lost in adduct pairs: comb meas 13, syn 24 (unchanged); v6w meas 31 -> 30,
  syn 24.
- New reports: comb meas +14 -> +15; v6w meas +15 -> +18, syn +14 -> +13.
- One new spike loss: D1 of `RGA_meas_all_L0.1_s1` (both arms). No literature species lost in
  the adduct part.

One spike per file against three together: 30 cases, none differ (baseline 24, none differ).

**The adduct misses of the new defaults, re-scored by rules 1-3 (this branch, 2026-12-15).**
Read from the results directory of 2026-12-14 (`runs/` and `truth/`; no run repeated) with a
scorer of this branch that matches spikes and forms as spikebench 0.1.0 does; it gives
spikebench's counts in all four rows of the table above. Each required form is put in the
first class that applies:

- A, parent not found: the form's spike was not reported (rule 1);
- B, on base signal: spikegen's `confounded`;
- C, type not fitted: the method does not fit the form's label. `orbitrap_iprp_neg_oligo`
  fits TEA, DIPEA, HFIP, Na and K, at most two of a type, four in all, two types together;
  +TBAO is identified only, +TBA is not in the list;
- D, not measurable: `height_kept_fraction` < 0.5 (rule 2);
- E, measurable.

Required forms, linked / apart / missed:

| arm, scheme | A | C | D | E | spikebench |
| --- | --- | --- | --- | --- | --- |
| comb meas | 0/0/17 | 2/1/16 | 0/0/2 | 22/0/16 | 24/1/51 |
| comb syn | 0/0/10 | - | 0/0/3 | 22/0/13 | 22/0/26 |
| v6w meas | 0/0/14 | 3/1/15 | 2/0/2 | 22/0/17 | 27/1/48 |
| v6w syn | 0/0/9 | - | 1/0/3 | 23/1/11 | 24/1/23 |

No required form is in class B; every class-A parent is in the recorded group, i.e. among
the main table's misses.

- Class C, comb meas: RGA +TBAO 8 missed and 2 linked (identified, not fitted), RGA +TBA 4
  missed and 1 apart, HNC +3Na 4 missed. These are misses of the method's scope, not of
  detection: whether the IP-RPLC list should hold TBA, and whether three of a type should be
  fitted, is the user's decision. They are scored apart.
- Class E misses, comb meas 16: RGA D1 +Na, +K, +DIPEA at three levels (9) and RGA D3 +Na, +K
  at 2 % (2), all with written ratios of 1.6-2.2 %; HNC D2 +Na (33 %, 0.2 % level) and HGA D1
  +Na, +K, +Na+K, +2K (17-37 %, 0.5 % level). In the last five the parent was found as a plain
  species with no adduct fraction and no species lies within 5 Da and 0.4 min of the form.
  v6w meas adds RGA D2 +DIPEA.
- Class E misses, comb syn 13: all with written ratios of 5-20 %, parent found, no species
  within 5 Da and 0.4 min of the form: RGA D1 +Na and +Na+K (levels 0.1 and 0.2 %), RGA D2 +K
  and D3 +Na+K (2 %), HNC D1 +K and +Na+K, D2 +K (0.5 %), D2 +Na (0.2 %), HGA D1 +Na (0.5 %),
  +K and +Na+K (2 %).
- So of comb meas' 51 missed forms 17 belong to spikes not found, 16 to types the method does
  not fit, 2 are not measurable and 16 are misses of detection; of comb syn's 26, 10, 0, 3 and
  13. Why the fit takes no column for the larger forms of a found spike is traced in the next
  section.
- Linked forms against what was written (rule 3, measurable forms): fitted over base fraction
  divided by `adduct_rel_realised`, median 0.98 (range 0.68-3.67) for comb meas, 0.97
  (0.78-2.08) for comb syn; one of 27 off by more than three times (comb meas), none in syn.
  v6w the same within 0.03.
- No spike's mass moved by more than 0.5 Da between a file with adducts and its pair without,
  in any arm.

### Traced re-runs and the method's scope (2026-12-14, this branch)

The nine files with the larger missed forms were run again with region traces and provenance,
and the arms below on all 63 spiked files (3 data sets x meas/syn/off x 7 levels), the four
public runs and the two synthetic oligonucleotide presets. Arms: cur = the method as is; N = TBA
in `include` and `max_per_type: 3` (three in all as before); T = TBA only; P = three of a type
only; NVX = N with `evidence_from_run`, `coincident_by_evidence` and the unattributed check on.

Why the fit takes no column for a found spike's larger forms (cur, the nine traced files):

- 14 forms: the region's own fit evidences only some types, and the evidenced library drops the
  others' columns; run-level evidence (`evidence_from_run`) is what restores them.
- 4 forms of RGA D1: the form's column coincides within 0.5 Da with a sample species' form
  (6472.69 Da +K) and `drop_coincident_adducts` drops it; only `coincident_by_evidence` keeps
  it.
- 1 form (HNC D1 +3Na): beyond the two-of-a-type limit. With three allowed (N) the +3Na column is
  fitted (z = 4) and then dropped as coincident with 5313.18 Da +HFIP+2K (0.04 Da apart, types
  the region did not evidence); NVX keeps it (fitted over written 0.76).

All 63 files, required forms linked / apart / missed:

| arm | A | C | D | E |
| --- | --- | --- | --- | --- |
| bench (cur) | 0/0/27 | 2/1/16 | 0/0/5 | 44/0/29 |
| N | 0/0/27 | 9/0/10 | 0/0/5 | 44/0/29 |
| NVX | 4/0/23 | 9/1/9 | 5/0/0 | 61/0/12 |

- N links 7 more class C forms. +3Na: HNC D1 at 0.5 % and 2 %, D2 at 2 % (fitted over written
  0.90-1.05); at 0.2 % only NVX. +TBA: RGA D1 and D2 at 2 % (0.88, 1.18; D1 was apart). The two
  +TBA links at 0.2 % and 0.5 % (6.40, 2.82) are false: D1's +TBA column (6673.97 Da) takes the
  sample species at 6673.28 Da (0.034 %, apex 18.71 min against the spike's 18.01), which
  disappears. +TBAO stays identified only (8 missed, 2 linked).
- N finds the same spikes as bench in every file; NVX finds one more in the HNC files at 0.05 %
  and 0.1 % (6 files) and RGA meas at 0.1 %, and loses one in the RGA files at 0.02 % (3 files).
- Species N loses against bench at 0.05 % or more: HGA 6970.74 Da (2.44 %, every file),
  HNC 4907.02 Da (0.23 %, 18 files) and 3273.95 Da (0.094 %, every file) - these three come from
  three of a type (P, below); RGA 7324.5 Da (0.062 %), which is n+1 + TBA and is now a form of
  n+1; the rest move by under 0.2 min or occur in one or two files.

Public runs (literature found, reports; species gone at 0.05 % or more):

| run | cur | T | P | N | NVX |
| --- | --- | --- | --- | --- | --- |
| IPHILIC_GalNAc | 6/6, 13 | 6/6, 13 | 6/6, 12 | 6/6, 12 | 12 |
| IPHILIC_NC | 20/20, 66 | 20/20, 66 | 20/20, 65 | 20/20, 66 | 62 |
| IPRPLC_GalNAc | 5/5, 64 | 5/5, 62 | 5/5, 64 | 5/5, 63 | 60 |
| IPRPLC_NC | 18/18, 93 | 18/18, 93 | 18/18, 91 | 18/18, 94 | 89 |

- P drops 6970.74 Da on IPHILIC_GalNAc whole (`drop_shared_evidence`: its envelopes lie on the new
  +3K and other columns of 6951.21 and 6854.23 Da) and loses 4907.02 and 3273.95 Da on
  IPHILIC_NC. NVX loses IPHILIC_NC 5279.76 (2.74 %), 5167.57 (1.15 %) and 5232.61 Da (0.45 %).
- T changes nothing on the two IP-HILIC runs (no TBA form is fitted there). On IPRPLC_GalNAc
  7324.51 Da (n+1 + TBA, same apex, extracted-ion r 0.95 with n+1) becomes a form of n+1, the
  merge TBA was added for; 6672.93 Da (0.03 %, the sample species the spike's false link takes)
  disappears, cause not traced. IPRPLC_NC: one 0.02 % report gone, one 0.03 % new.

Synthetic (precision, recall at 0.1-1 %, unmatched reports not explained):

| preset | cur | T | P | N |
| --- | --- | --- | --- | --- |
| oligo_orbitrap | 62 %, 5/9, 14 | 62 %, 5/9, 14 | 65 %, 4/9, 11 | 65 %, 4/9, 11 |
| oligo_orbitrap_lowres | 45 %, 4/9, 25 | 44 %, 4/9, 26 | 42 %, 4/9, 30 | 41 %, 4/9, 32 |

P and N lose a true species on oligo_orbitrap: 6140.67 Da (+cyanoethyl, 0.17 %), dropped by
`drop_shared_evidence` attributed to 6071.68 Da (whose +3Na lies 3 Da away) and 6039.61 Da;
`shared_evidence_own_columns: true` does not keep it.

Do the fitted forms elute with their species? Each form holding at least 3 % of a species on the
two IP-RP runs, its summed extracted-ion trace (all charge states, +-1.2 Da) against the
species' own within +-0.6 min: it follows when r >= 0.7 and the apexes are within 0.1 min.

| run, arm | TBA forms follow / not | other forms follow / not |
| --- | --- | --- |
| IPRPLC_GalNAc, cur | - | 24 / 38 |
| IPRPLC_GalNAc, T | 4 / 20 | 21 / 33 |
| IPRPLC_NC, cur | - | 22 / 46 |
| IPRPLC_NC, T | 2 / 9 | 19 / 42 |

- Every +TBAO form of the strong species follows (r 0.91-1.00), so the test reads strong
  species right. For weak species in crowded regions it is coarse: a raw trace cannot separate
  overlapping envelopes.
- Most TBA forms that do not follow peak at the main product's apex (19.21 min), not their
  species': 6590.77 Da's +TBA and +Na+TBA (39 % together; r -0.3 with the species, 0.93-1.00
  with the main product and PO) take the main product's isotope tail (+4 Da) and PO's envelope
  (-1.8 Da). The same holds for forms the method fits now: 6590.77 Da's +DIPEA+2Na (39 % in cur,
  r 0.98 with the main product). Forms are listed as hints by default and not folded into
  amounts, but a reader is misled.

Conclusion, put to the user: three of a type alone is not workable (a true species lost, the
target form recovered only with `coincident_by_evidence`); TBA alone loses no true species and
makes the one true TBA form a form, but most TBA forms it fits are not the species'. The method
stays as it is. Proposed next: a form is kept only when its per-scan amounts follow its
species' (from the fit's own per-scan profiles), as a setting off by default and measured on all
sets, then TBA alone measured again with it on.

A note on the table above: a raw extracted-ion trace cannot separate overlapping envelopes, so it
overstates "not following" for weak species in crowded regions. Read from the fit's own per-scan
amounts (below), only 12 to 14 forms per IP-RP run depart from their species by more than the
bound.

### Forms that do not follow their species (2026-12-14, this branch)

Setting `linking.trim_untracked_forms` (off in every bundled method; usage.md "Adduct forms that
do not follow their species"). A form's share of its species is read on the species' core
(smoothed base form at least half its top); per scan the column keeps at most 4 x share x base
plus 3 x the fit's error of the column; the excess, where it is at least 10 % of the form, is
taken out of the form and the species' total and given to no species. Size, not significance:
the split's profile test (z >= 6.5) cannot see such columns, because a column holding a
neighbour's ions scatters and its errors grow with it (pooled rho about 0.9).

Arms: C1 = the setting; T0 = TBA in `include`; T1 = both. Window-view v6 network.

| set | without | C1 |
| --- | --- | --- |
| Confidential sample 1 (11 runs, 92 rows) | 66 found, 101 reports, 40 outside, F1 0.656 | the same; 32 of 417 forms trimmed |
| share vs reviewed, median abs. difference (points) | 1.93 (folded 2.01) | 1.88 (1.99) |
| rows of 5 % or more (31) | 4.76 (folded 4.27) | 4.77 (4.25) |
| public Orbitrap, 4 runs | lit. 6/6, 20/20, 5/5, 18/18; reports 13, 66, 64, 93 | the same; trimmed 0/50, 1/130, 12/178, 13/116 |
| synthetic, 5 presets x 6 runs | scores as before | the same; 10 of 992 trimmed |
| spiked set, 63 files | A 0/0/27, C 2/1/16, D 0/0/5, E 44/0/29 | the same |

- Synthetic: the trimmed forms are mostly of `oligo_rda`'s main species beside designed
  isobaric impurities or conjugates (8795.22 Da +TPAO 13 %, +2TPAO 26 %; 7172.86 Da forms) and
  one +TEA+2HFIP form of `oligo_iprp` already under its true amount (0.31 % of the species
  against 0.76 % true; 0.30 % with C1). No matched species' amount relative to its main moves
  by more than 5 %.
- Spiked set: two linked forms change, RGA syn 0.5 % D1 +Na+K (fitted over written 2.08 to
  1.32, towards) and RGA meas 2 % D3 +DIPEA (1.02 to 0.74, away; the spike elutes with the main
  product, 28 % taken out at 19.71-20.00 min; not traced).
- TBA again, with C1 (T1 against T0): C linked 6 / missed 13 in both (from 2 / 16); the false
  +TBA links of RGA D1 corrected, 6.36 to 1.06 at 0.2 % (spike 6488.80 Da at 18.01 min, its
  +TBA column 83 % trimmed at 18.52-18.89 min) and 2.82 to 0.77 at 0.5 %. Species lost in the
  RGA files against C1 are lost in T1 as in T0 (about 3 per file): 7324.5 Da at 20.34 min is a
  right merge (the TBA form of 7139.30 Da); 6672.93 Da (0.03 %) and 6979.79 Da (0.013 %), both
  at 18.71 min, are lost in the region's decoding (traced below; an earlier reading here, that
  +TBA columns of species 0.2 to 0.7 min away take them, was wrong); at 0.5 % also 7299.63 and
  6509.23 Da. HNC: one more species in two files with TBA.
- Public runs with T1: lit. found and reports as T; trimmed 14/215, 13/126, 1/125, 0/49.

Conclusion: C1 alone changes no detection and moves amounts slightly towards the reviewed
table; with TBA it fixes the TBA forms' amounts but does not give back the two weak species TBA
removes. TBA alone stays out of the list. Public peptide runs (the 37 Q-TOF files, method
`qtof_rplc_pos_peptide`, window-view v6 network): with C1 every file reports what it reports
without, species for species (2566 in all; 36 targets found, 1126 rows explained, the same
expected chance matches).

### Where the two weak species go with TBA (2026-12-15, this branch)

Traced on the unspiked IP-RPLC conjugate run (the spiked set's RGA base), the method as is
against TBA in `include` (63 entries against 66, 62 and 64 species, the rest forms reported
apart; lost: 6672.93, 6979.79 and 7324.51 Da, the last the right merge above; 6979.79 Da is
listed as a form reported apart). Both weak species are candidates and are fitted in region 11
(17.75-18.89 min); they are lost before the per-scan fit, to species that peak in the same scan:

- 6979.72 Da (decoder mass) walks one DIPEA step down (`_recenter_base`) onto 6851.36 Da
  (18.71 min) and merges with it. The step lands 0.9 Da from the lighter envelope's centre
  (allowed: half the envelope's sigma, 1.3 Da here); the re-fit at the lighter centre explains
  0.97 of the candidate's fit without TBA (refused) and 1.22 with it (taken): TBA's
  combinations at the lighter centre fit more of the region's residual. Without TBA the species
  is reported but marked as the +2TEA form of 6777.31 Da.
- 6673.05 Da walks by TBA + K onto 6448.71 Da (18.71 min), landing 0.9 Da off (re-fit 4.9 to 5.7
  times the candidate's). Without TBA no such step exists.
- The walks that are right land 0.08 to 0.12 Da from the lighter centre (3625.92 to 3527.75 Da,
  6923.26 to 6794.02 Da).
- 1 Da is one isotope spacing: the walked template's isotope peaks fall on the candidate's own,
  and only the envelope's shape (its centre) tells them apart.

Probe (scratch copy, not in the package): the walk's landing held to 0.5 Da. Without TBA the run
is unchanged (66 entries, the same). With TBA 6979.79 Da comes back (64 entries); 6672.93 Da is
then accepted at 6673.03 Da and dropped by `drop_shared_evidence`, its envelopes attributed to
6448.71 Da's +TBA+K column (again about one isotope off), 6547.43 and 6752.34 Da.

So no bound on elution, in the fit or after it, can keep these two: they peak with the species
that take them. What separates them is the mass offset of about one isotope between a weak
species' envelope centre and a form column's. In base 6792.99 Da's +TBA share is 0.124 (0.315
in the spiked file read before); 6851.36 Da gains 0.011 % of the run and 6448.71 Da 0.055 %.

### The isotope offset guards (2026-12-15, this branch)

From the trace above: where the instrument resolves the isotopes an envelope one isotope spacing
from another lies on its isotope comb peak for peak, and only where each is centred tells them
apart. Two settings (docs/isotope_offset_guards.md describes both in full); measured below with
both off by default, then W turned on by default and S kept off by the user's decision
(2026-12-15, at the end of this section):

- W, `deconvolution.isotope_offset_walk`: the adduct walk takes no landing 0.8 spacings or more
  from the lighter envelope's measured centre. The two walks traced above land 0.90 Da off.
  Every walk taken on the four public runs lands within 0.72 Da of it (as is, no TBA; 18
  distinct walks, two of them recorded twice, by a probe around the walk; the
  farthest 6870.89 Da onto 6793.99 Da, the IP-HILIC conjugate run's main species, two
  potassium steps, landing at 6794.71 Da, 0.718 spacings off): the margin is 0.08 spacings.
- S, `deconvolution.isotope_offset_shared`: a stronger species' adduct column at the same
  charge, placed at its average mass 0.5 to 1.5 spacings from where a weaker species' envelopes
  are centred, holds none of the weaker species' base columns at its measured, resolved charge
  states (the guard abstains where those envelopes are not centred within half a spacing of its
  mass). It matters most where the weak species co-elutes with the stronger one, which
  `shared_evidence_elution` (on by default) cannot free; it acts before that test, so it can
  also free a column the test leaves held although its ions elute apart (one whose window the
  stronger species fills many times over).

Both act only where the isotopes are resolved (spacing at least two peak widths, fixed in both
guards whatever `mono_min_spacing_fwhm` is): with the Orbitrap method (140 000 at m/z 200) a
charge state is resolved where the mass times the square root of its m/z is under about
993 000, so every charge state up to about 20 kDa on the public runs' scans (m/z 400-2500;
16 kDa for a scan to m/z 4000), only the higher ones above that; the walk guard reads at most
the candidate's 12 lowest charge states and stops where fewer than half of them are resolved
(from about 26 kDa, 23 kDa to m/z 4000, if every charge in the scan is seen), the shared guard
judges each charge state. With the RDa method (time-of-flight,
15 000, `mono_min_spacing_fwhm` 1.5) up to about 7.5 kDa. Arms: C = as is, W, G = W and S;
T0 = TBA in `include`, WT and GT the same with TBA. Window-view v6 network. Spiked set: spike
forms linked / separate / missed per class, as above.

| set | C | W | G |
| --- | --- | --- | --- |
| public Orbitrap, 4 runs | lit. 6/6, 20/20, 5/5, 18/18; reports 13, 66, 64, 93 | the same, species for species | IP-RP GalNAc 65 (3749.72 Da added) |
| synthetic, 5 presets x 6 runs, matched / reports | 27/44, 24/41, 39/55, 32/52, 28/62 | 27/42, 24/41, 39/55, 32/47, 28/61 | 27/44, 24/43, 39/55, 32/48, 28/62 |
| spiked set, 63 files: spikes found | 79 | 81 | 81 |
| spike forms | A 0/0/27, C 2/1/16, D 0/0/5, E 44/0/29 | A 1/0/26, rest the same | A 1/0/26, E 45/1/27 |
| entries listed, forms reported apart included (HGA, HNC, RGA) | 289, 1431, 1415 | 289, 1432, 1420 | 289, 1432, 1443 |
| Confidential sample 1 (11 runs, 92 rows) | 66 found, 101 reports, F1 0.656 | the same; run 6's 4875.09 Da 0.079 to 0.082 % of the run | as W, species for species |
| public peptide Q-TOF, 37 files | 2566 species, 36 targets, 1126 explained | the same, species for species | 2565; 1125 explained |

Synthetic presets in the order `oligo_iprp`, `oligo_iprp_centroid`, `oligo_rda`,
`oligo_orbitrap`, `oligo_orbitrap_lowres`; recall in every abundance band is the same in C, W
and G, and in T0, WT and GT (run on the first three presets).

- W: 8 false reports fewer on the synthetic presets (2 on `oligo_iprp`, 5 on `oligo_orbitrap`,
  1 on `oligo_orbitrap_lowres`) and none more; nothing changes on the public runs or the
  peptide files. On the spiked set the D1 spike at the 0.05 % level (6488.0 Da, 18.0 min) is
  found in the RGA off and syn files where it was missed; 6979.8 Da (the weak species above,
  0.013 %; C lists it in 18 RGA files, in 11 as the +2TEA form of 6777.31 Da reported apart,
  as on the public run, and in 7 as a species) is listed as a species in 3 more; 5185.7,
  5526.9 and 6547.6 Da appear once each, 5164.4 and 7181.2 Da go once each.
- S, on top of W: 6 false reports more on four synthetic presets (2 on `oligo_iprp`, 2 on
  `oligo_iprp_centroid`, 1 each on the two Orbitrap presets; none on `oligo_rda`). Five lie
  0.5 to 1.8 Da from a stronger rendered species' form or between two such forms
  (`oligo_orbitrap_lowres` seed 1000: 6291.45 Da between 6087.64 Da's +2TEA at 6290.02 and
  +HFIP+K at 6293.77); the sixth (`oligo_iprp_centroid` seed 1003, 11382.37 Da, its envelope
  centred at 11382.22 Da) lies 2.78 Da (centre 2.63 Da) above 11211.55 Da's +HFIP form and is freed from the +HFIP column of the decoder's reading of
  that species 1.38 Da heavy (11212.93 Da, itself an unmatched report), 1.24 spacings off.
  On real data: 3749.72 Da at 15.2 min (0.003-0.004 %, one charge state,
  so listed apart; its extracted-ion trace peaks there, the literature does not list it) in the
  public IP-RP GalNAc run and in all 21 RGA spiked files, and nothing in the other three public
  runs, the HGA and HNC files or Confidential sample 1. In two RGA files one entry more: in
  syn 0.2 % the D1 spike's +Na form is reported as a species of its own (6510.04 Da at
  18.01 min, scored separate), and in syn 0.5 % 6432.55 Da's +TBAO form (6633.99 Da) is listed
  apart where W counts it with that species. In syn 0.1 % the D1 +Na form is linked (0.34 of
  written) where W misses it: E 45/1/27 against 44/0/29. In
  peptide file 020, 2868.10 Da (6.99 min, 1.45 % of the top species, atypical envelope) is no
  longer reported and 2866.82 Da (7.01 min), 1.28 Da from it and co-eluting, rises from 0.88 to
  1.38 %; the scorer had matched the two to different deletion products.
- TBA (T0 against WT and GT): on the spiked set WT lists 6979.8 Da in 18 of the 21 RGA files
  (15 as a species, 3 as the +2TEA form) against 2 with TBA alone (in 5 of the 18 at an apex
  0.18 to 0.81 min from 18.71 min); RGA entries T0 1364, WT 1379, GT 1406 against C 1415,
  W 1420, G 1443 without TBA; spikes 81 as without TBA. 6673 Da (C, W and G: 17 of 21 RGA
  files) is in none with T0 or WT and in 2 with GT (off and syn 0.2 %, 6673.05 Da; none at
  0.01 %). On the public IP-RP GalNAc run (the RGA base of the spiked set; re-run with every entry
  listed) TBA loses 6672.93 Da, 7324.51 Da (the right merge) and 6979.79 Da, which C, W and G
  list as the +2TEA form of 6777.31 Da reported apart; WT lists it again as that form
  (6979.83 Da); GT does too and reports 6673.03 Da (0.023 %, no extracted-ion confirmation;
  0.04 Da from 6448.71 Da's +2TEA+Na form, which that region does not fit, so it may be that
  form). Traced on the unspiked RGA base of the spiked set (an mzML copy of that run) with TBA
  and W:
  both walks are refused (6979.72 onto 6851.36 Da, landing 0.90 Da off; 6673.05 onto
  6448.71 Da, 0.90 Da off), 6979.83 Da is listed, and 6673.03 Da is then dropped by
  `drop_shared_evidence`, its evidence given to 8 other candidates (6 of them reported
  species). With S the spiked files keep it dropped in all but 2.

Reading: W removes false reports and gives back a spike and a weak species, and loses no
species that can be scored (two unscored ones go once each), so it is proposed as a default.
S adds one weak species (3749.72 Da, unscored, with one charge state and so listed apart) to
every run of the IP-RP GalNAc sample (the public run and its 21 spiked files) and nothing to
the other oligonucleotide runs; it links one more spike form, reports one as a species of its
own and lists one identified form apart, adds 6 synthetic false reports and drops one of a
pair of co-eluting peptide species, so it is proposed to stay off. The defaults are the user's
decision.

Decided (2026-12-15): W on by default in every method, S off. Before the switch W was also run
on the synthetic `protein_tof`, `peptide_qtof` and `polymer` presets (6 runs each, the bundled
methods of each): the same species on all 18 runs. On `polymer` seed 1002 one walk is refused:
candidate 7829.61 Da (a reading of the main species' +2K form, 0.85 Da light) walked two
potassium steps to 7753.43 Da, 0.83 Da below the main species' centre (7754.26 Da). Without W
the walk is taken and the fit accepts the main species from it; with W the candidate is fitted
at its own mass and dropped by `drop_shared_evidence`, and the main species is accepted from
another candidate (7754.2761 against 7754.2753 Da; the run's median mass error 0.66 to 0.72 ppm,
matches, precision and recall the same). So W also refuses a right walk where the candidate's
own reading is about one isotope off its form; here nothing is lost. A method file that does
not name the setting takes it on without a warning, every copy saved by 0.1.3 (which had
neither setting) included; only a copy saved with `Method.to_yaml` by a development build
between ad305b5 and the switch names `isotope_offset_walk: false` and keeps it off.
`DeconvParams` keeps both off (the lower-level `deconvolve_spectrum`); `process_run` sets them
from the method.

## Phase 2: testing candidates on the 2D traces

The aim: whether a mass is a real species is judged on its per-scan extracted-ion traces, not
on the region's summed spectrum alone.

### Code to reuse

| function | what it does | use in the new test |
| --- | --- | --- |
| `coelution.FrameStack.traces` | intensity of a set of m/z windows in each scan | the candidate's line x time patch |
| `coelution.correlation`, `coeluting` | correlation and co-elution of two traces | whether the lines rise and fall together |
| `targeted.state_evidence` | counts stored points at predicted positions against control positions, binomial test | the verdict where the signal is near the stored threshold |
| `refine.own_elution_share` | what is left as a peak of its own after a stronger species' profile is taken out | telling it from a strong neighbour |
| `regions.mass_trace_chromatogram` | a chromatogram from mass traces | elution bands the ion current does not show |

### New function `candidate_evidence`

Input: the scans of a region or of the run, a candidate mass, a charge range, and windows of the
stronger species in the region as references. Output: evidence values, no verdict.

1. From the compound class's isotope distribution take the isotope peaks that hold 80 % of the
   intensity, their m/z for each charge, windows half a peak width wide. Where isotopes are not
   resolved, the envelope kernel window, as the present gate does.
2. Take the patch: charge x isotope x scan.
3. Find the common elution profile: the patch approximated as "amplitude per line x one time
   profile", by non-negative least squares.
4. Evidence:
   - the number of charge states correlating with the common profile above a limit
   - the median correlation of the lines with the common profile
   - the agreement of the amplitudes along the isotope direction with the theoretical
     distribution
   - the own-elution share left after taking out the references
   - the binomial probability of the stored-point count
   - the number of consecutive scans of the common profile above half height
   - the signal ratio against control positions half an isotope spacing away
   - the spread of the masses the charge states give

Phase 2 judges with fixed rules first: two or more charge states rising and falling together
with an elution band of their own pass; one charge state with resolved isotopes and a passed
count test is marked as one charge state. Phase 3 replaces the rules by a score.

### Three sources of candidates

1. **A second look at the rejected.** Candidates the gate rejected, and those the
   shared-evidence rule dropped after the fit, are judged again with `candidate_evidence`. The
   smallest change; it answers 11 of the 13 rows traced on Confidential sample 1.
2. **Votes in time slices.** Within a region, sliding windows of about twice the peak's half
   height width, step half that, each summed, voted on and giving candidates. A weak species
   is no longer diluted by the whole region. Comb only: the window network is about 7 times
   slower.
3. **A target list.** The method file gains a target entry: the main component's sequence or
   formula, from which the n-1, n+1, PO, depurination and adduct series are generated, or a
   table of masses. Each target is tested over the whole run, not in a region: the traces of
   the isotopes of its strongest expected charge state summed into one extracted-ion trace,
   the existing integrator finds a peak, and the evidence is taken on that peak's scans.
   Species in no region are found again this way.

One parameter besides: the relative floor of the mass-trace chromatogram shares the ion
current's 0.1 %. A 0.5 % spike peaks at 0.07 % on that chromatogram, with three times the
noise at 0.026 %. Proposed: a floor of its own, the larger of three times the noise and 0.03 %,
on in the oligonucleotide methods only, and measured on the peptide runs before anything there.

**Note (this branch), on the target list.** The rules for a stated composition (README,
"Planned: in-source losses of peptides and the NH4 type", item 4) apply to it: the composition
checks the main species and breaks ties between readings that explain the same ions; it moves
no measured mass, pick, charge, fold or split; the series are offsets from the main species
as measured; where no species lies at the expected mass the report says "expected main
component not found" with the differences and their possible explanations, and renames
nothing; a difference near a whole number of isotope spacings is not used.

**Note (this branch), on the floor and on overlaps.** The floor is the open point the README
records for the mass-trace regions ("Whether the relative floor should be its own, lower value
for this chromatogram is left for the measurement on all sets"); one measurement settles both.
The peptide method keeps `regions.mass_traces` off until it is measured there (decided by the
user 2026-12-11). Two more open points meet this phase: whether the gate tries a candidate one
isotope spacing either side of its pick before rejecting it (the co-eluting spike that moved a
weak neighbour's pick), which `candidate_evidence` would answer for the rejected; and the
per-scan fit's limit of 20 components per region (`quantify_max_components`), which made the
weakest species lose its amount when one more was kept: a phase that keeps more candidates
needs the limit measured with it.

### Hooks and guards

- The second look sits at the end of `refine_candidate_masses` and inside the shared-evidence
  rule, which already has an elution test.
- The target list runs as one more pass after `process_run`'s region loop; its results state
  that they come from the target test.
- Candidates passed by the second look carry the existing relaxed mark and must not take a
  candidate that passed normally as their own adduct form (the record has a weak candidate
  swallowing a stronger species).
- Quantitation stays the template fit. Only where the target test passes and the fit gives no
  amount, the trace area against the main component's at the same charge gives an estimate,
  marked as estimated.
- Everything phase 2 adds goes into the one-charge-state or weak-evidence layer, not the main
  table. The earlier targeted search added 26 reports on the public data, most not confirmed
  by their traces.

**Note (this branch).** The layering agrees with the user's rule (verbatim): "注：通常人工判读时不会将仅有一个电荷态的物种纳入最终结果（对于多电荷物种，小分子除外）"
(a species seen in one charge state is not put into the final results, for multiply charged
species; small molecules excepted). A peptide seen in one charge state is listed apart, as
the peptide method's mark already does, not dropped. Zero true species lost stays a hard gate
(agreed 2026-12-07).

### Acceptance

| measure | requirement |
| --- | --- |
| spikes of the recorded group | of 41: comb >= 33, window network >= 35 (about 80-85 %); HGA's lowest level found more than half the time <= 0.5 % |
| new reports that are not spikes | none more in the main table; the weak-evidence layer counted apart |
| 49 literature species of the public data | none lost |
| 92 rows of Confidential sample 1 | not below 73; no found row lost |
| run time, comb | at most twice the present |

These are targets set from the 2026-12-14 measurement, not measurements. Most must come from
HGA: its recorded group from 3/11 to at least 8/11 per arm, the rest from RGA's low levels and
HNC, keeping the literature species, no more main-table reports, and the unrecorded group
reported apart.

## Phase 3: a calibrated score

### Method

1. **Features.** The eight values of `candidate_evidence`, whether the candidate passed by the
   second look, and whether its mass difference from the main component lies on a known
   impurity series.
2. **Positives.** All spikes of the phase 1 benchmark, every level and seed; the 49 literature
   species of the public data and the found review rows of Confidential sample 1 as additions,
   the latter on the local machine only.
3. **Mass decoys.** Each real candidate mass plus an offset that matches no chemistry, as many
   decoys as candidates. Offsets avoid reported species and their isotopes, known adducts and
   impurity series, by at least an envelope width; charge range and retention time unchanged.
   The same `candidate_evidence` runs on the decoys; those that pass do so by chance.
4. **Time decoys.** The same mass with the charge states' traces shifted against each other
   by some scans: the chance rate of the co-elution evidence alone.
5. **Model.** Logistic regression first, about ten coefficients, each explicable;
   cross-validation leaves out whole data files, not candidates.
6. **Thresholds.** Each data file sets its lines from its own decoys: strict at 1 % of decoys
   passing, wide at 10 %. Each species gets a score and an estimated false rate.
7. **Report layers.** Confirmed: past the strict line with two or more charge states. One
   charge state: past the strict line with one. Weak evidence: between the wide and the
   strict line. The impurity % of the main table counts the confirmed layer only.
8. **Switching.** The fixed gates stay as a switch, defaults unchanged. The score is first a
   parallel output; after comparison on all data sets the user decides the default.

### Acceptance

| measure | requirement |
| --- | --- |
| spike recall | at the same number of non-spike new reports, not below phase 2's rules |
| estimated false rate | on synthetic data with full truth, at most 3 % false among species estimated within 1 % |
| 92 rows of Confidential sample 1 | not below phase 2 |

## Phase 4: a trained feature FFN and judge

A transformer judge of a feature FFN and attention replaces phase 3's logistic regression,
and is not adopted unless it beats phase 3 on held-out data. The first three phases do not
depend on it.

### No feature FFN exists to use

| in the repository | what it is | why it is not a ready feature FFN |
| --- | --- | --- |
| charge networks | trained, 9,500 to 22,000 parameters, on synthetic spectra only | input is a region's summed 1D spectrum, output charge per point, no time axis. Of the 92 rows of Confidential sample 1 it finds 64-66, the comb 63 |
| the transformer of the design document | weights written by hand, never trained | version 0 reproduces the comb numerically and has not run as a network; the species circuit that would use the time axis is design only. Hand weights may guide initialisation, not serve as a start |
| phase 2's eight values | hand-written calculation, not a network | expresses only criteria already thought of; here the baseline and the control |

### Structure, and what is trained

| part | content | source |
| --- | --- | --- |
| input | the candidate's charge x isotope x scan patch, with control-position traces and the region's stronger species' traces; charge and theoretical isotope distribution as channels | computed, with phase 2's patch code; it tells the network where to look and is not a feature |
| feature FFN | turns each trace and its neighbourhood into a feature vector | trained |
| attention | compares charge states and isotope peaks of one candidate, and candidates with each other | trained |
| output head | combines the features into a score | trained |
| hand-written bypass | phase 2's eight values straight to the head | fixed; can be switched off as a control |

Start at a few tens of thousands of parameters, the size of the present charge networks, and
adjust by the results on held-out bases.

### Training data

| data | labels | amount | use in this phase | known defects |
| --- | --- | --- | --- | --- |
| real runs without labels | none needed | public Orbitrap oligonucleotides 4, confidential 11, public peptides 36 | self-supervised pre-training of the feature FFN | few runs, oligonucleotides especially; confidential runs only on the machine that holds them |
| whole synthetic runs (the repository's synthetic benchmark) | full truth: each species' mass, charge distribution, elution profile, adducts, amount | as needed | self-supervised and supervised pre-training; checking false-rate estimates | a gap to real data: the charge network trained only on synthetic data reports 15-20 more on real samples and finds only 1-3 more rows |
| digital spikes in real data | spike mass, level and kept share exactly known; background unlabelled | as needed | the judge's positives | base forms only; elution profile and charge distribution copied from the main peak; not compared with physical spikes |
| mass decoys | negative by construction | as many as candidates | the judge's negatives; per-file thresholds | an offset that hits a real species is a mislabelled negative |
| time decoys | negative by construction | as many as candidates | phase 3's chance rate of co-elution only; not training negatives | shifted traces bear marks of their making that features learn to see |
| real labels: 49 literature species, the 92 reviewed rows, the targets of the public peptide data | partial; what is not listed is unknown | a little over a hundred | calibration checks and held-out acceptance, not training | incomplete, biased towards high amounts |

**What the feature FFN lacks is distinct real runs, not labels.** Self-supervised pre-training
needs no labels; what limits it is that real runs number in the tens and runs of one batch of
samples resemble each other. More unlabelled real runs are the cheapest improvement; they stay
on the machines that hold them. Held-out sets are base files, never seen in any training step.

### Training steps

1. **A data tool for candidate patches.** Patches with labels from whole synthetic runs, real
   runs and spiked runs; candidates are the species the present pipeline reports, rejected
   candidates and random masses. The whole-run generator exists, but its labels are per-point
   charge shares for the charge network; the patch labels are new. Depends on phase 2's
   candidate flow.
2. **Self-supervised pre-training of the feature FFN.** One charge state's or one isotope line's
   trace in the patch is hidden and predicted from the others. A real species' traces rise
   and fall together; noise and chance peaks cannot be predicted, so this teaches co-elution
   and isotope regularities from real peak shapes, adducts and noise. Data: whole synthetic
   runs and real runs without labels or spikes; it never sees a spike and cannot learn the
   spikes' marks.
3. **Supervised training on synthetic data.** With full truth: is this candidate a real
   species; is it an adduct, harmonic or isotope-shifted alias of a stronger one; what is its
   order of amount. This teaches the known confusions.
4. **Accepting the features before the judge.** The feature FFN frozen, a linear read-out on
   its output, two comparisons: can it reproduce phase 2's eight hand-written values; does a
   logistic regression on the learned features alone do no worse than phase 3 on held-out
   bases. Both must pass, else stop at phase 3.
5. **Training spikes.** Mass differences partly from the impurity table and partly off it, so
   that the model does not learn particular differences; levels log-uniform from 2 % to
   0.01 %; retention offsets from co-eluting to fully apart; charge offsets -1, 0, +1. Training
   spikes and phase 1 benchmark spikes use different mass differences and seeds; the benchmark
   takes no part in training.
6. **Training the judge.** Spike positives and mass decoys train attention and head with the
   feature FFN frozen. Only after the anti-bias checks pass is the feature FFN released at a
   small learning rate, since then it is most apt to learn the spikes' marks. Unlabelled
   candidates of the bases take no part.
7. **Calibration.** The held-out files' mass decoys turn scores into estimated false rates, as
   in phase 3.

### Acceptance

| measure | requirement |
| --- | --- |
| features | the linear read-out reproduces the eight values; learned features alone no worse than phase 3 on held-out bases |
| spike recall | above phase 3's logistic regression at the same non-spike new reports, on held-out bases and on a sealed set never used in training or tuning |
| controls | hand-written values only, learned features only, both: one line each; no gain from the learned features, no adoption |
| scores on real labels | known literature species and review rows in held-out files score no lower than in phase 3 |
| spikes against real | in one range of amounts, spikes' and known real species' score distributions show no clear gap |
| other generator settings | spikes made with another generator setting lose no clear recall |
| false-rate estimate | as phase 3 |
| 92 rows of Confidential sample 1 | not below phase 3 |

### Preconditions and points for the user

- **Spikes more like real impurities are a precondition here.** Learned features memorise how
  spikes are made more readily than a score of a few coefficients. Before step 6 the generator
  must write adduct forms and vary peak width, tailing and charge distribution. The generator
  is the user's tool, and how it changes is the user's decision.
- **Confidential data.** Self-supervised pre-training, spiking and training on them happen only
  on the machine that holds them. Whether weights trained on them may leave that machine is
  for the user to judge by the company's rules; until then, a model that leaves is trained on
  public data only.
- **Whether to do this phase.** New data tool and training code, no smaller than phase 2,
  uncertain gain. Proposed: decide after the first three phases are accepted.

**Note (this branch).** Training on a hosted runtime uses public data only, by the ruling quoted
under phase 1; models come back as ONNX.

### Possible gain and what does not change

Learned features may catch regularities the hand-written evidence does not cover, such as the
asymmetry of real peaks and the joint rise and fall of an adduct series; how much is not known.
Signal the instrument did not store stays lost. Fit, quantitation and adduct folding keep their
fixed logic.

**End to end is outside this plan.** A model that outputs the species table and amounts needs
complete real truth to train and accept it, and the real labels are a little over a hundred and
incomplete. A feasible order: the judge first, then the same structure proposing candidates
(recall only; the judge filters), with fit and quantitation fixed. True end to end needs batches
of physical spikes: known impurities mixed into real samples at known levels and measured.

## Not in this plan

- Template fit, quantitation and adduct folding unchanged.
- Co-eluting near-isobaric species need exact-formula fitting; a separate matter.
- Changes to acquisition.
- Retraining the charge networks.

## Basis and what is not verified

- Function names, fields and the test tools' abilities were read from this branch's code and
  documents of 2026-12-11; the plan's author did not run the code, and the interfaces are as the
  code has them when built.
- The acceptance numbers are targets. The phase 1 baseline was measured on 2026-12-14 and the
  phase 2 recall target set from it; the other numbers were not revisited.
- The mass decoys carry the target-decoy idea of proteomics over; whether it holds here is what
  phase 3's false-rate acceptance tests.
- How much the time slices and the target list recover rests on single cases of the record: the
  spike before the main peak is visible on its extracted-ion trace down to 0.01 %, and the
  elution test moved its detection from 0.5 % to 0.1 %.
- The sample-type section was read from the repository's benchmark documents, method files and
  the record of 2026-12-11. Peptides, proteins and polymers have had no spike test; proteins and
  polymers have synthetic data only. Whether the generator treats noise rightly on full-spectrum
  ToF data was not checked.
- The intensity-over-local-noise test for full spectra is a proposal; the repository has none.
- Phase 4's structure, steps and acceptance are judgements without experiments behind them;
  whether learned features beat the hand-written evidence is not known. The transformer design
  in the repository is not built, and its measurements predate the input fixes.
- Phase 4's starting size, the self-supervised task and the order of extension are judgements.
  Whether digital spikes are detected like physical spikes of the same level has not been
  compared, as the generator's notes state.
- Whether self-supervised pre-training closes the gap between synthetic and real data is not
  verified; 4 public oligonucleotide runs cannot show whether learned features generalise to
  new samples.
- That phase 4 needs a GPU is inferred. The present training flow and labels serve the charge
  network; the patch data tool and the training code are new.

## Notes from this branch (2026-12-14)

The notes above in one list, for the user's review:

1. **A stated composition checks and breaks ties only** (README, "Planned: in-source losses of
   peptides and the NH4 type", item 4; applies to phase 2's target list).
2. **Peptide confusions measured**: the 17.03 Da ladder on the public peptide runs is in-source
   loss of NH3; `shared_evidence_own_columns` does not resolve it (no target changed on 36 runs);
   the adduct bound is being measured; the planned mend is in the README.
3. **A co-eluting +0.98 Da form** is not a species of its own but is marked on the main species'
   row for a person to decide, not dropped.
4. **Peptide spikes at -17.03 / -18.01 Da co-eluting** with the main species are claimed by the
   in-source rule by design: written apart, or scored as such.
5. **Overlaps with open points**: the mass-trace chromatogram's floor; the gate's try one
   isotope spacing either side; the per-scan component limit.
6. **Data placement and layers**: confidential data local only, public data on Colab; single
   charge state listed apart, per the user's rule; zero true species lost stays a hard gate.

# Usage

## Command line

```bash
lcmsdeconv methods                       # list the bundled method templates
lcmsdeconv process run.mzML --method rplc_pos_protein --out results/
lcmsdeconv report results/ --open
lcmsdeconv gui                           # desktop application
```

`process` writes `results.json`, `species.csv`, one `peaks_<signal>.csv` per integrated signal,
and `report.html`. Pass `--uv-csv trace.csv` when the UV trace is exported separately rather than
stored in the mzML. That trace is the UV processing integrates (UV peaks, area purity, potency,
regions when `regions.source` is `uv`) even where the mzML holds UV traces of its own, whatever
`acquisition.uv_channel` names; it is called `UV`, or `UV (CSV)` where the mzML holds a trace named
`UV`, which is kept. Without it, processing takes the trace `acquisition.uv_channel` names, else
the first UV trace. A CSV file is named after its signal, in Unicode's composed form (NFC), with
any character but letters, digits, `-`, `_` and `.` made `_`, and a name of over 100 bytes cut
short and ended with 8 hex digits of its hash; where two signals' names come out the same that way
(also apart from case), the later ones get `_2`, `_3`, ... added, so no table overwrites another.
The report escapes run, method and trace names, so characters such as `&`, `<`, quotes and `$`
show as written in its text and are drawn as written in its plots (where a trace or species name
holds characters the plot fonts lack, Chinese say, the plots fall back to a CJK font if one is
installed: Microsoft YaHei or SimHei on Windows). Names that hold a project number can be shown
as another text everywhere, `--alias 123456=保密项目1` (see "Name aliases" below). With
`--provenance` it also writes `provenance.json`, `provenance.html` and an evidence figure per
species: where each mass was read from (see "Provenance" below). `--rt-window START END` analyses
the run within that window only (see "Analysis window" below), and `--uv-blank FILE` subtracts a
blank run's UV trace where it coincides with the run's baseline (see "UV blank" below).
`--assume-polarity` states the
polarity of scans the file gives no polarity tag (see "Polarity" below). Every species is given
with its average mass and, where the isotopes are resolved and its monoisotopic peak is read
reliably, its monoisotopic mass; `--mono-min-spacing-fwhm K` sets how far apart (in peak widths)
isotopes must be to be read (see "Monoisotopic and average masses" below).

Runs can be mzML or mzMLb (mzML in HDF5, `msconvert --mzMLb`). They are read, and `lcmsdeconv
synth` writes mzML, with the PSI-MS and Units of Measurement Ontology vocabularies saved in the
package (`src/lcmsdeconv/data/cv/`), which pyteomics (5 and later) would otherwise fetch from
purl.obolibrary.org for every file it reads, and psims for the first file a process writes. A
term the saved PSI-MS lacks is read with a warning, as pyteomics reads any term it has no type
for, instead of failing the file. An mzMLb file that holds no chromatogram index (a converter may
leave it out when it writes no chromatograms) is read all the same. Intensities are kept in
single precision whatever the file, as the vendors' files and mzML's 32-bit arrays hold them, and
every sum over them (the TIC, extracted-ion traces, summed scans) is taken in double precision,
so a run gives the same numbers from a Thermo raw file and from an mzML copy of it. A Waters
run's scan IDs carry
its function numbers (`function=N process=P scan=S`); one function is read, the one with the
most MS1 scans (on a tie the lowest number, the low-energy function of MSE data), so the
lockspray reference scans interleaved with it stay out, and `--waters-function N` reads another.
The scans of a function not read whose scan window is narrow (at most 100 m/z: the lockspray) are
kept apart for the lock-mass correction (below).
Chromatograms stored in the file are read with their type: UV traces (electromagnetic radiation
or absorption chromatograms) serve as the UV signal, while pressure, flow-rate and temperature
traces of the LC are kept apart and never taken for a detector trace.

### Exit codes

`process` and `evaluate` exit with:

| Code | When |
| --- | --- |
| 0 | the run was processed |
| 1 | any other error: a file that cannot be read or processed (a Waters function the run lacks, an mzMLb file refused), a method file that cannot be loaded (a malformed setting other than `acquisition.assume_polarity`) |
| 2 | a usage error: an unknown option or value, a missing argument |
| 3 | a polarity error: an MS scan whose polarity is neither tagged in the file nor stated, a stated polarity the run's tags refuse, a method polarity with no scans in the run or not one of its values, a polarity statement (`acquisition.assume_polarity`) not one of its values, a run with neither MS scans nor a UV trace ("Polarity" below); nothing is written |

## Methods

A method is a YAML file describing the instrument, the deconvolution settings, the adduct
library, the integration events for each signal, and the quantitation setup. Start from a
bundled template:

```bash
python -c "from lcmsdeconv.core.method import Method; Method.load('iprp_neg_oligo').to_yaml('my_method.yaml')"
lcmsdeconv process run.mzML -m my_method.yaml -o results/
```

| Template | For |
| --- | --- |
| `rplc_pos_protein` | reversed-phase, positive, intact protein or peptide |
| `qtof_rplc_pos_peptide` | Q-TOF (resolving power about 45 000), reversed-phase, positive, synthetic peptides of 0.5-12 kDa and their synthesis impurities (z 1-8; charges read from the isotope spacing with the neighbour's share, the floor of full-profile spectra taken off: see "Full-profile spectra" below) |
| `iprp_neg_oligo` | ion-pairing reversed-phase (triethylamine/hexafluoroisopropanol), negative, oligonucleotides |
| `iprp_neg_long_rna` | long RNA (a guide RNA of about 100 nt is 32 kDa, mRNA fragments): `iprp_neg_oligo` with RNA as the compound class, 5 000-50 000 Da, z 5-60 and a 1 Da linking floor (30 ppm of 32 kDa); the average mass stays the primary mass. For an isotopically resolved run use `orbitrap_iprp_neg_oligo` with this mass and charge range |
| `orbitrap_rna_digest_map` | the RNase digest map of an RNA (mRNA, tRNA, a long guide RNA): `orbitrap_iprp_neg_oligo` with RNA as the compound class and fixed retention-time regions over the whole run (see "Digest maps: fixed regions" below) |
| `orbitrap_iprp_neg_oligo` | Orbitrap, ion-pairing reversed phase or HILIC, negative, oligonucleotides and conjugates (800-60 000 Da, z 1-40, singly charged species off; a +201.35 Da form (tributylamine N-oxide, `+TBAO`) identified at the run level, `deconvolution.adducts.identify_only`; set it to `[]` for a mobile phase without tributylamine) |
| `rda_iprp_neg_oligo` | Waters RDa (BioAccord) time-of-flight, resolving power 15 000, lockspray correction on Leu-enkephalin [M-H]-, ion-pairing reversed phase with tripropylamine/HFIP (TPAO adducts, and the forms of a +177.16 Da unit of unknown composition identified at the run level, `deconvolution.adducts.identify_only`; for TEA/HFIP remove TPAO from `deconvolution.adducts.include`, and the unit's states then go unused), negative, oligonucleotides and conjugates |
| `sec_native` | size exclusion, native electrospray, complexes and aggregates |
| `hilic_glycan` | HILIC, positive, released glycans |
| `polymer_pos` | synthetic polymers, charges carried by protons; name the polymer in `polymer.polymer` (below) |
| `polymer_nh4_pos` | polymers in an ammonium buffer, every charge carried by NH4+ (`deconvolution.charge_carrier: NH4`): PEG, poloxamer, polysorbate |
| `small_molecule_switching` | small molecules with polarity switching |
| `orbitrap_topdown` | Orbitrap or FT-ICR, isotopically resolved |

With either polymer method, name the polymer to read its oligomer series, end groups, Mn, Mw
and dispersity (results.json's `polymer`; a table and figure in the report):

```yaml
polymer:
  polymer: peg             # peg, ppg, poloxamer, pvp, pla, plga, pcl, polysorbate20,
                           # polysorbate80, maltodextrin, hes, hp_beta_cd, hp_gamma_cd,
                           # sbe_beta_cd, me_beta_cd, pdms, poly_a; null: none named
  units: ""                # or units by code or formula, one or two ("EO PO")
  end_groups: ""           # more end groups to compare, by formula or mass ("CH4O 57.07")
  scan: true               # with none named, look for the common units anyway
```

Any method scans for the common units (EO, PO, VP, LA, GA, CL, Glc, DMS) while no polymer is
named, and a series found is reported as a possible excipient or contamination.

A method file written by lcmsdeconv 0.1.3 or later starts with the version that wrote it,
`lcmsdeconv_version: 0.1.3` (`Method.to_yaml` writes it; every bundled method carries it), and
`results.json` names it (`software.method_written_by`) beside the version that processed the run.
A file without it was written before 0.1.3 and is read as 0.1.2 read it: a setting it lacks takes
its default, `deconvolution.mass_type: mono` (which had no effect then) is read as average, and a
copy of a bundled method that lacks settings the bundled method now has is warned of, the settings
named (`docs/changes.md`, "Migrating from 0.1.2").

### Settings worth knowing

```yaml
instrument:
  kind: tof                # tof | orbitrap | fticr
  resolution: 30000        # FWHM resolving power at mz_ref
acquisition:
  polarity: auto           # the scans processed: auto | positive | negative | both (null: auto)
  assume_polarity: null    # scans the file gives no polarity tag: null (the run stops, exit
                           # code 3) | positive | negative | cycle (see "Polarity" below)
  lock_mass_mz: null       # the lockspray reference, e.g. 554.2615 (Waters runs; see below)
  uv_ms_delay_ul: null     # the volume from the UV flow cell to the ion source (uL): with the
                           # flow rate, the UV-to-MS delay (see "UV-to-MS delay" below)
  flow_rate_ml_min: null   # the flow rate, where the file carries no flow-rate trace
  uv_blank: null           # a blank run, its UV trace subtracted where it coincides with the
                           # run's baseline; a relative path is read from this file's folder
                           # (see "UV blank" below; --uv-blank)
deconvolution:
  mass_range: [2000.0, 200000.0]
  charge_range: [3, 80]
  compound_class: peptide  # or auto, dna, rna, ps_dna, ps_rna, glycan, peg, small_molecule
  mass_type: average       # the primary `mass`; or mono: the monoisotopic mass where it is read
                           # (both are always reported); auto is read as average
  mono_min_spacing_fwhm: 2.0  # isotopes read for the monoisotopic mass where at least this many
                              # peak widths apart (1.5 in rda_iprp_neg_oligo)
  min_relative_abundance: 0.0001   # 0.01 % detection floor
  min_charge_support: 2    # charge states a species must show; set 1 for small molecules
  singly_charged_species: true   # z = 1 alone makes a species; false: z = 1 makes none alone,
                                 # and the gate counts it only where its envelope is singly charged
  suppress_multimers: true       # drop a weaker co-eluting species at n x M (false: native, SEC)
  harmonic_comb_test: true       # with suppress_multimers: a heavy component on the resolved
                                 # isotope combs of lighter species goes (false: as 0.1.2)
  coelution_r: 0.5         # charge states of a region must co-elute (Pearson r); 0 = no test
                           # (multimers then go only as harmonic readings)
  isotope_charges: null    # read charges from resolved isotope spacing: null (on for Orbitrap and
                           # FT-ICR instruments), true, false (true in qtof_rplc_pos_peptide)
  isotope_neighbour_share: false  # with isotope charges: a charge counts at a point only where
                                  # an isotope neighbour holds the share of its height that an
                                  # isotope peak would (qtof_rplc_pos_peptide; see below)
  subtract_baseline: false  # take the floor under a spectrum off before it is read, and set
                            # the noise level by what is left of it (qtof_rplc_pos_peptide; see
                            # "Full-profile spectra" below)
  restrain_network_votes: false  # a charge network's votes, restrained (see "Charge networks:
                                 # restrained votes" below; never the comb estimator's)
  shared_evidence_own_columns: false  # keep a species whose adduct envelopes fall on a stronger
                                      # species' when its own base envelopes span two measured
                                      # charge states (see "Finding more of what is there")
  shared_evidence_elution: true   # keep a species whose envelopes lie on a stronger species'
                                  # when its ions elute apart from every stronger species
  isotope_offset_walk: true      # resolved isotopes: the adduct walk takes no landing about
                                 # one isotope spacing off the lighter envelope's centre
  isotope_offset_shared: false   # resolved isotopes: a stronger species' adduct form about one
                                 # spacing off a weaker species' envelope does not hold it
  coelution_subset: false        # a group of charge states that co-elute with one another is
                                 # enough when the strongest state's window follows a neighbour
  targeted_charge_search: false  # from one charge state fixed by resolved isotope spacing, look
                                 # for the states next to it at the predicted isotope positions
  adduct_ratio_bound: 0.0        # > 0: an adduct form may hold at most this many times the
                                 # share it has in the region's strongest species; what is
                                 # above becomes a species at the form's mass (0 = off)
  adduct_ratio_floor: 1.0        # ... and never less than this many times the base form
  quantify_max_components: 20    # species of one region that get columns in the per-scan fit
  charge_isotope_check: true  # test each species' charge states by its isotope peaks (by its
                              # envelopes where they are not resolved); decides what is listed
                              # and marked, never an amount (see "Charge states: the
                              # isotope-peak test" below)
  charge_isotope_ppm: 10.0    # how near the predicted m/z an isotope peak must lie
  second_charge_state_flag: true        # mark a species of which no second charge state is
                                        # confirmed and list it in a table of its own;
                                        # nothing is dropped
  second_charge_state_min_mass: 2000.0  # Da: lighter species are not marked
  adducts:
    mode: rplc             # rplc | rplc_tfa | iprp | hilic | ip-hilic | sec | native | polymer
    include: []            # extra adducts, e.g. ["TEA"], ["TPAO", "TPA"] or a formula "C7H17N"
    exclude: []
    max_total: 3           # adducts per ion
    identify_only: []      # adduct states identified at the run level only, never fitted as
                           # columns, e.g. ['+177.16', '+TPAO+177.16'] (rda_iprp_neg_oligo)
    evidence_from_run: false       # fit in every region the adduct types any region of the run
                                   # shows (see "Adduct evidence across the run")
    evidence_scope: all            # all: any region's types; main: the types of the region of
                                   # the run's strongest species
    coincident_by_evidence: false  # the coincident-adduct rule counts only the fitted types and
                                   # keeps a column whose ions elute with its own species
    unattributed_check: false      # list adduct signal of a fitted type that no reported species,
                                   # column or folded form accounts for
regions:
  min_snr: 10.0            # a TIC peak this many times the trace's noise makes a region
  min_rel_height: 0.002    # ... and at least this share of the tallest TIC peak's height
  mass_traces: false       # also make regions where a species rises in its own mass channels
                           # and the ion current shows no peak (see "Regions from mass traces";
                           # true in the bundled oligonucleotide methods)
  max_mass_trace_regions: 10  # at most this many such regions in a run, the tallest first
  rt_window: null          # analyse only [start, end] minutes, e.g. [2, 30]; null: the whole run
  window_trace: run        # with a window, find its regions on the whole run's trace (run) or
                           # on the trace cut to the window (window); left out while run
integration:
  uv:                      # also tic and deic (slope_noise default there: trace); see
                           # "UV integration" below
    slope_sensitivity: 0.0 # 0: the slope threshold is read from the trace's noise (every bundled
                           # method's UV); above 0: set by hand, in the trace's units per minute
    slope_noise: blocks    # where the noise is read: per one-minute block (blocks) or over the
                           # whole trace (trace, as 0.1.2)
    peak_width: 0.1        # minutes at half height
    peak_end: slope        # settled: touching peaks share one straight baseline, split by drop
                           # lines (baseline_all_valleys: true for valley to valley)
    shoulders: off         # drop: a shoulder is cut off its peak by a vertical drop line (code S)
    height_snr_reject: 0.0 # peaks under this many times the trace's point noise are dropped
    derivative: bunched    # or savgol: a Savitzky-Golay slope over half a peak width
    baseline_penetration: keep  # or redraw: where a drop-line cluster's straight baseline runs
                           # above a whole peak (a slope threshold the noise dwarfs), redraw it
                           # through the valleys it cuts through (integration_events.md)
linking:
  set_aside_later_elutions: false  # name the main species' later elutions in its flags
  identify_read_off: false  # true: identify an adduct form whose mass reads one isotope off its
                            # state (off in every bundled method, see below)
  mark_evidenced_only: false  # true: mark forms listed apart with the adducts the run evidences
                              # only (off in every bundled method, see below)
  split_isobaric_forms: false  # true: a species isobaric with an identified adduct form of a
                               # co-eluting species is split from that form by its elution
                               # profile (rda_iprp_neg_oligo; --no-isobaric-split, see below)
  isobaric_min_percent: 0.5    # ... a split below this % of the run stays a candidate
  isobaric_min_form_percent: 10  # ... and so does one below this % of what its form's column
                               # holds; 0 leaves the run's share as the only floor (see below)
  isobaric_decoder_evidence: false  # true: with split_isobaric_forms, a species the decoder
                                    # found on charge states of its own is split out of the
                                    # form it was folded into (rda_iprp_neg_oligo; see "Species
                                    # isobaric with an adduct form" below)
  trim_untracked_forms: false  # true: an adduct form's amount is kept only where it follows
                               # its species' elution (off in every bundled method; see
                               # "Adduct forms that do not follow their species" below)
quant:
  purity_signal: uv        # uv | tic
  impurity_floor_pct: 0.01
  merge_adduct_forms: false  # false: identified adduct forms listed beside their parents, the
                             # primary % the base form's; true: counted into their parents
                             # (both percents are always written; --merge-adduct-forms)
  uv_purity_scope: all     # the UV peaks the area-% purity counts: all | sample | ms (sample in
                           # rda_iprp_neg_oligo; see "UV purity: which peaks count" below)
  uv_ms_min_response: 0.02 # the species-signal floor, relative to the UV peak holding the most
  uv_hump_width: 0.0       # runs of touching peaks wider than this many peak widths, without the
                           # sample's species or outside its elution, are humps, not peaks (6 in
                           # rda_iprp_neg_oligo; 0: off)
  uv_zone_margin: 13.0     # the sample's elution: its species' apexes widened by this many peak
                           # widths each side
saturation:
  esi_ratio_drop: 0.25     # apex-versus-flank response drop that raises a warning
```

The oligonucleotide methods (`iprp_neg_oligo`, `orbitrap_iprp_neg_oligo` and `rda_iprp_neg_oligo`)
change several of these. Their regions need a TIC peak only three times the trace's noise and 0.1 %
of the tallest peak's height (`min_snr: 3.0`, `min_rel_height: 0.001`): a 2 % impurity eluting on
its own makes a TIC peak about four times the noise, and at 0.2 % the height floor deleted the
region holding a 0.04 % shortmer, whose TIC peak (mostly a co-eluting 3198.6 Da shortmer's) stood
3.47 times above the noise. `orbitrap_iprp_neg_oligo` reads masses from 800 Da and charges from 1,
with `singly_charged_species: false`: its species of 0.8-2.5 kDa show z = 1 beside z = 2. A z = 1
ion alone makes no species there, as singly charged background, or an envelope of any charge read at
z = 1, would make one; the gate counts z = 1 as one of a species' charge states only where its
envelope has no peaks between its isotopologues, while the candidate pick counts every z = 1 vote
beside another charge state and the fit still covers a voted z = 1 the gate rejected
(`architecture.md`, section 3). All three, and `orbitrap_rna_digest_map`, set
`set_aside_later_elutions: true`: a species at the
main species' mass, at most a twentieth of it, starting more than 0.2 min after the main species'
band and the same molecule by its resolved isotopes - its tail past its band and its re-elution when
the column is washed - is named in the main species' flags instead of being reported, and so are the
forms that leave the column with such a wash peak. The setting is off by default because an isomer
eluting later at that share (an isoAsp or disulfide-scrambled protein variant, a branched polymer
beside a linear one) would be set aside the same way.

With `suppress_multimers` a weaker species at n times a stronger one's mass is dropped as a harmonic
reading of the stronger one's ions where its own charge states carry under a quarter of its fit, and
otherwise only where its elution follows the stronger one's over four scans or more (with
`coelution_r: 0` only as a harmonic reading); methods for native and size-exclusion work, where
oligomers are the point, turn it off. A component whose fit lies mostly on other species' ions read
at other charges goes too (`architecture.md`, section 4: rational multiples, multiples of adduct
forms, patchworks of several species' ions). Since 0.1.3 this also reads the isotope combs of
lighter species, where the instrument resolves them but not the component's own isotopes (heavy
species on a time-of-flight instrument: an 8 kDa oligonucleotide's comb is partly resolved at a
resolving power of 15 000, a 16 kDa species is a hump): a column on such a comb is that lighter
species' ion, and a component is judged so even where no stronger component pairs with it.
Centroided data are drawn with the instrument model's line shape for this.
`harmonic_comb_test: false` keeps 0.1.2's judgement; a value other than true or false is refused
(exit code 1). Method files written before a setting existed load with its default.

### Analysis window

`regions.rt_window: [start, end]` (minutes) restricts the analysis to that part of the run, and is
the way to leave out an injection front and a column wash, which would otherwise make regions,
species and TIC and UV peaks of their own and count in purity and content:

```yaml
regions:
  rt_window: [2, 30]       # from 2 to 30 min; [2, null]: from 2 min to the end
```

On the command line `--rt-window 2 30` (or `--rt-window 2 none` for an open end) sets the window
for one run, as a copy of the method with `regions.rt_window` would; a start after the end is a
usage error.

Set a window whenever the dead time (void, injection front) and the column wash can be identified
from the chromatogram (TIC/UV, the LC method). No bundled method sets one because windows differ
between chromatographic experiments; without one the void and the wash are analysed too.

Regions are found and deconvolved only within the window (a region's bounds are cut to it), the TIC
and UV traces are integrated only within it, and the area-% purity, the MS purity, the impurity
table and the saturation checks see only its peaks and species. The regions' relative floors
(`min_rel_height` of the tallest TIC peak, and the shares of the total area and ion current) are
taken within the window, so a window can add regions that a tall injection front suppressed; the
noise their `min_snr` multiplies is read on the whole run's trace, since a window crowded with peaks
reads a higher noise on its own and would lose weak bands near the floor. The peaks themselves are
read on the whole run's trace too (`regions.window_trace: run`, the default): the whole trace is
integrated and its peaks whose apex lies within the window become the regions, so a peak is found
within a window as it is without one. With `regions.window_trace: window` (the way before the
setting) the trace cut to the window is integrated; where the trace's slope never settles (a counts
TIC with a slope threshold set by hand far below its noise) one straight baseline then runs from
the window's first point to its last, and a window that starts where the ion current stands higher
lowers every peak in it: in the public IP-RPLC NC run, with the window [1.85, 24.9], the TIC peak of
the SI's 3206.4 Da shortmer fell from about 0.2 % of the tallest peak to 0.08 %, below the 0.1 %
floor, and the shortmer was not found. The mass-trace regions (`regions.mass_traces`) and the TIC
and UV peak tables are read within the window either way. The window applies to
every trace on its own time axis, the UV trace included: its times are the UV detector's for the
UV trace, not moved by the UV-to-MS delay, so a band that elutes at an end of the window can lie
inside it on one axis and outside on the other. `null` (the default) analyses the whole
run; a window covering the whole run gives the same results. `results.json` records the window
(`rt_window`), and the report names it and shades what lies outside it on the whole traces it plots.
Whether a species' trace falls away, as chemical background's does not, is judged with the run's
scans either side of its region, beyond the window too. Re-integrating a trace in the desktop
application keeps to the window the result was processed with, and the area-% purity follows the
purity signal's new peak table. A window that holds no MS scans raises a warning, and so does one
that holds no scans of a polarity processed, saying where that polarity's scans are.

### Digest maps: fixed regions

`orbitrap_rna_digest_map` is `orbitrap_iprp_neg_oligo` for the RNase digest map of an RNA (an
mRNA, a tRNA, a long guide RNA) with two changes: RNA as the compound class (`ps_rna` stays a
candidate for `compound_class: auto`), and `regions.source: fixed`. The run, or its analysis
window, is cut into windows of `regions.window_min` (0.5 min), and every window is deconvolved
whatever the ion current shows; a window that holds less than 0.1 % of the strongest window's
ion current is skipped. `regions.mass_traces` is off, as the windows cover the whole run.

A digest's products elute over the whole gradient, many of them far weaker than the strongest, and
the regions found on the ion current leave stretches of the run uncovered. On the 32 public RNase 4
and RNase T1 digest maps of PRIDE PXD033334 (Fluc, Cluc, Epo and BNT162b2-sequence mRNA, Q
Exactive; Nucleic Acids Res. 2022, doi 10.1093/nar/gkac632), one method with fixed regions instead
of ion-current regions found more of the published digest products on every run: 2358 of 2941
against 1873. 589 products were found only with fixed regions and 104 only with ion-current
regions. For 242 of the 589 the ion-current method reported nothing within half a minute; the
other 347 lay near species it did report, where the different windows changed what the fit saw (a
part not yet measured apart). The cost is a third more species listed (15 695 against 11 818) and
longer processing (a median of 274 s a run against 185 s).

For one oligonucleotide and its impurities, use `orbitrap_iprp_neg_oligo`: with a few
chromatographic peaks, fixed windows have nothing more to cover and only take longer and list more
species. For another instrument, set `regions.source: fixed` in a copy of its method (in the
browser, 「区域来源」 to 「固定宽度的窗口」); fixed regions have not been measured on peptide maps.

### Background ions left out of the TIC

Mobile-phase additives and system contaminants give ions in every scan: protonated
triethylamine and other ion-pairing amines, HFIP and its clusters, TFA, formate and acetate
clusters, cyclic siloxanes, phthalates. They raise the TIC's baseline and, with the spray's
scan-to-scan wobble, its noise, and a small chromatographic peak can drown in them.
`regions.tic_exclude` lists m/z windows whose ions are left out of the TIC:

```yaml
regions:
  tic_exclude:
    - {mz: 102.12773, tol: 0.05, tol_unit: Da, polarity: positive, isotopes: 1, label: TEA}
    - {mz: 166.99371, tol: 10, polarity: negative, isotopes: 1, label: HFIP}
    - {mz_min: 40.0, mz_max: 60.0, label: low m/z}   # a range, both polarities
```

An entry is either a point, `mz` ± `tol` (`tol_unit` `ppm`, the default, or `Da`; `tol` at
most 1000 ppm or 5 Da; default 10 ppm) and one window for each of its first `isotopes` (0-3)
isotope peaks at `mz + k × 1.0033548 / charge` (`charge` 1-10, default 1), each ± the same
tolerance; or a range, `mz_min` to `mz_max`. `polarity` (`both`, the default, `positive` or
`negative`) says which scans an entry applies to, and `label` names it in the outputs. The
isotope peaks sit at the 13C spacing: ions with Si, S, Cl or Br have their M+2 and later peaks
up to some 10 mDa lower (a siloxane's M+2 and M+3: 8 and 11 mDa, 22 and 31 ppm at m/z 371), so
give such ions a tolerance in Da, not a few ppm. Windows include both ends; at most 200
entries. A method file is refused, with the entry and the fault
named, where an entry has an unknown key, a non-positive m/z or tolerance, `mz_min` not below
`mz_max`, or a charge or isotope count out of range. The list is empty in every bundled method
and is left out of a method file while empty: such a method processes exactly as before.

With entries, processing reads the TIC without the windows' ions wherever it reads the TIC: the
TIC chromatograms of the result (`TIC+`, `TIC-`) and their peak tables, the regions found on
the TIC (and on the BPC with `regions.source: bpc`, whose base peak is then taken outside the
windows), the relative floors of the regions (`min_rel_tic`), the ion trace the UV purity
compares with the UV, and the saturation check. The trace of every ion is kept beside it
(`TIC+ (all ions)`), and the report draws it in grey under the TIC and states under the
plots which ions were left out and how much of the ion current they held. The mass traces
(`regions.mass_traces`) skip the windows too: on a synthetic oligonucleotide run with HFIP and
acetate clusters, reading them changed nothing while the background stayed constant, and added
two empty regions where it drifted threefold over the run. The spectra the deconvolution reads
are never changed: an ion left out of the TIC is still fitted where it lies under a species.

`results.json` records the list and, per polarity processed, the number of windows and the
share of the ion current they left out (`tic_exclude`); it is absent when the list is empty.
A run warning says when the windows leave out more than half of a polarity's ion current, since
a window over the sample's own ions would hide them.

`lcmsdeconv.chrom.tic.ADDITIVE_IONS` lists 20 common background ions (11 positive, 9 negative),
their m/z computed from their formulas; `lcmsdeconv.chrom.tic.additive_ions()` gives them as
JSON with ready entries (± 0.05 Da, which covers a profile peak at a resolving power of about
10 000 up to m/z 600, and every isotope peak above 1 % of the monoisotopic one). An entry holds
at most three isotope peaks, and the cyclic siloxanes D5-D8 have their M+4 (2-8 %) and, from D7
on, M+5 above 1 % too, so each gets a second entry at its M+4 peak (`siloxane D5 M+4`); add
both. They are suggestions: no method gets them unless you add them. In the browser version the
setting is a JSON list of the same entries in the settings table; its documentation page lists
every suggested entry ready to copy.

Measured on synthetic runs (`rplc_pos_protein`, two proteins, 4 min at 1 Hz; a background of
triethylamine, siloxanes D5-D7, dibutyl and bis(2-ethylhexyl) phthalate at half the main
peak's apex ion current with a 2 % wobble, each ion's isotope peaks above 1 %): without the list
the TIC's noise was 126 075 and its median 4.74e6, one region was found and the impurity at
1.2 min (12 582 Da, about 1 % of the TIC) was missed; with the six ions' nine suggested entries
the noise was 42, the median 40, 87 % of the ion current was left out, two regions were found
and the impurity was reported. With only the first entry of each ion (the siloxanes' M+4 left
in) the noise was 2 165 and the median 43 400: the impurity was still found on the TIC, but with
`regions.source: bpc` the siloxanes' M+4 peaks became the base peak between the peaks and the
impurity was missed, while all nine entries found it. The synthetic background holds nothing
but the listed ions; real runs keep other chemical noise. A peptide run
(`qtof_rplc_pos_peptide`) and an oligonucleotide run with HFIP and acetate clusters
(`iprp_neg_oligo`) behaved alike. On synthetic runs without a background (the protein, peptide
and oligo presets under five bundled methods, an oligonucleotide run, and polarity-switching
small-molecule and protein runs), every suggested entry of the run's polarities changed no
region, species, amount or warning; only the TIC peaks' areas and heights moved, by at most
4e-5 of their value on the presets and 5e-4 on the switching protein run, where the windows held
0.05 % of the ion current.

### UV integration

Every bundled method reads the UV trace's slope threshold from the trace's noise
(`integration.uv.slope_sensitivity: 0`): five robust standard deviations of the trace's derivative,
read per one-minute block and the median block taken (`slope_noise: blocks`), so that the void,
a column wash or a crowded cluster of peaks does not raise it (`polymer_pos` and
`orbitrap_topdown`, whose UV read its threshold from the noise in 0.1.2 already, keep reading it
over the whole trace: `slope_noise: trace`). A method that leaves either setting out of its `uv`
block reads 0 and `blocks`, and so do a method without an `integration` block and one made in code
(the default method, which a run processed without `--method` uses). In a method file written by
0.1.3, an `integration` block without a `uv` block gives the UV the default method's settings
(these two and a peak width of 0.1 min), not its `tic` block's. A method file written before 0.1.3
(without `lcmsdeconv_version`) reads them as 0.1.2 did: a `uv` block without `slope_sensitivity`
sets 1.0 by hand, an `integration` block without a `uv` block integrates the UV with its `tic`
block's settings, and the noise is read over the whole trace. The TIC's and the deconvolved traces'
blocks keep 0.1.2's defaults (1.0 where a block leaves the threshold out). Write both keys in a
method to be sure of them. A threshold set by hand is still allowed: a number above 0, in the
trace's units per minute (AU/min for an AU trace). 0.1.2's bundled methods set 1.0, which on an AU
trace starts only peaks taller than about 0.07 AU at a peak width of 0.1 min and left most
impurities out. The integration warns where the
threshold in use is more than ten times what the trace's noise needs (a threshold meant for another
unit or scale), and where it found no peak, or one, although the trace holds more resolved maxima that
a threshold read from its noise integrates (taller than ten times its point noise and than twice the
smallest peak such a threshold integrates at the method's peak width; a maximum under that is missed
by any noise-based threshold, and no warning is given for it): the automatic threshold needs some
baseline in the trace, and a trace that is all peak (a short excerpt, a synthetic band) reads its
"noise" off the peak; set a threshold by hand there. A threshold read from the noise that integrates
no peak at all on a trace that is one band (its highest maximum more than ten times its point noise
above its sides, and at least a fifth of the trace's span wide at half that height: a short excerpt
sampled coarsely, whose band also raises the point noise the warning above compares with) is warned
of too.

A broad column wash whose rise stays under the block threshold may not be integrated (with
`peak_end: settled` its start can also be walked back onto its top), so the `all` reading can leave
it out: on the synthetic `oligo_rda` preset's runs the wash went uncounted on 6 of 8 seeds. Check
the UV table where a wash matters, or set a window that ends before it.

Four settings describe how a crowded trace is cut (all off by default; `rda_iprp_neg_oligo` sets
them):

- `peak_end: settled`: a peak ends only where the slope stays within the threshold for one peak
  width. On a noisy trace 0.1.2's rule (`slope`) ended each peak where its descent first flattened,
  just before the valley, and started the next on a baseline of its own; with `settled` touching
  peaks form one cluster under one straight baseline from the first start to the last end, split by
  vertical drop lines at the valleys (Agilent's default, `integration_events.md`).
  `baseline_all_valleys: true` draws valley-to-valley baselines instead.
  `baseline_penetration: redraw` keeps the drop lines but redraws the baseline through the valleys
  where the straight line would run above a whole peak; on a UV trace whose threshold is read from
  its noise this is rare (the slope settles between peaks). It is meant for counts traces (a TIC
  integrated with a slope threshold set by hand) and is off (`keep`) in every bundled method.
- `shoulders: drop`: a shoulder (the flank's slope eases by at least the threshold and steepens
  again by as much, without a valley) is cut off its peak by a vertical drop line, code `S` and flag
  `shoulder`; its apex is the point of strongest downward curvature. `tangent` is read as `drop`.
- `height_snr_reject`: peaks lower than this many times the trace's point noise are not reported
  (10 in `rda_iprp_neg_oligo`: a step of the baseline starts a "peak" a few times the noise high).
- `derivative: savgol`: the slope is read as a Savitzky-Golay derivative (order 2, over half a peak
  width) instead of the bunched trace's point-to-point gradient (`bunched`, the default); apexes,
  valleys and starts are read on the bunched trace either way. On synthetic traces with the noise
  of an RDa UV detector (a band with resolved impurities, a shoulder and small peaks, with and
  without drift, 30 traces per condition) the two found the same shoulders and as few false peaks;
  the Savitzky-Golay slope found 3-9 % more of the small peaks (5-40 times the noise) and read the
  resolved impurities' areas closer (median error 0.7-2.4 % against 1.2-3.4 %); on real IP-RP runs
  both agreed equally well with a manual reference integration of their UV traces. Over a whole
  peak width it missed twice as many close shoulders. Being no better on both, it is a setting, not
  the default; it suits evenly sampled traces (a UV detector's).

The UV trace is integrated within the analysis window, on its own time axis (above).

### UV purity: which peaks count

With `quant.purity_signal: uv` the purity is the area % of the main UV peak. A UV trace holds more
than the sample: the void, a column wash, system peaks of the gradient, a detector's baseline step,
reagents. `quant.uv_purity_scope` says which UV peaks count:

- `all` (every bundled method but `rda_iprp_neg_oligo`): every peak of the UV table except a solvent
  peak (the `solvent_peak` event, code `F`), as 0.1.2 counted; the rows and keys are 0.1.2's.
- `sample` (`rda_iprp_neg_oligo`): every peak except those shown not to be the sample's.
- `ms`: only the peaks that carry the sample's species.

With `sample` or `ms` all three readings are computed and written, the chosen one primary. Each UV
peak is set against the MS over its span on the MS time axis (its start and end moved by the
UV-to-MS delay, below, and widened by half a peak width each side): the deconvolved species signal
there, as signal per unit of UV area relative to the UV peak holding the most
(`ms_relative_response`), and the ion current above its local baseline, in noise units
(`ion_excess_z`: the TIC, or the ion trace over `deconvolution.mz_range`, over a rolling 10th
percentile). A broad run is a run of touching peaks wider at half height than `uv_hump_width`
reference widths (the UV peak width; the main TIC peak's width where no UV peak holds species
signal) that does not hold the peak with the most species signal. The sample's elution (its zone)
runs from the first to the last apex of the species of at least 0.1 %, moved onto the UV axis and
widened by `uv_zone_margin` peak widths each side; a species whose apex lies in a broad run does
not set it (a column wash elutes what the column kept, so the species it carries would stretch
the zone over it), unless no other species is left. The first rule that holds decides a peak:

| Rule | A peak that | Counted in |
| --- | --- | --- |
| solvent | is a solvent peak | none |
| outside | lies wholly outside the zone, its species signal below the floor | all |
| hump | belongs to a broad run whose peaks are all below the floor, or which lies wholly outside the zone | all |
| no_ions | shows no ions over its span (`ion_excess_z` under 3), its species signal below the floor | all |
| sample | anything else | all, sample; ms where its species signal reaches the floor |

The floor is `uv_ms_min_response` (0.02). A broad run that carries the sample's species but lies
wholly outside the zone the other species set is taken for a column wash: a genuine broad elution
that far from every other species would be left out of `sample` and `ms` too (the `all` reading
counts it). The run warns where a peak ruled a hump carries the sample's species at the floor or
above ("UV peaks at 18.50-22.50 min carry the sample's species but lie in a broad run outside its
elution ..."): set a window that leaves the wash out, or check them. A peak the sample reading
counts with ions but below the
floor (no species of the method's class: a reagent, a small molecule) is flagged "ions but no
species of the method's class: counted; check". Where the UV peak with the most species signal is
not counted in the primary reading, the run warns. Pieces of a cluster (drop lines at valleys or
shoulders) whose species are their neighbour's are marked `same_species_as` that neighbour (towards
the cluster's tallest piece); `main_percent_same_species` gives the main peak's % with those pieces
joined to it, for a shoulder that is the main species' own. A run without MS scans, or an analysis
window that holds none, has no evidence to sort by: every UV peak counts, with a warning.

`results.json`'s `purity` then holds every UV peak's row with `counted`, `counted_in`, `excluded`
(the primary reading's reason, null where it counts), `area_pct` (the primary reading's, null where
not counted), `area_pct_all`, `ms_relative_response`, `ion_excess_z` and `same_species_as`, and a
`scope` block: `primary`, each reading's main % and count (`readings`), `main_percent_same_species`,
the delay used and where it came from, the zone (UV minutes), `zone_margin`,
`min_relative_response`, `hump_width` and its reference. The report's purity table gives each
reading's % (the primary first), whether the peak is counted and why not, and the readings' main %
beside the delay and the zone; the desktop application's purity table switches between the readings;
the provenance (`--provenance`) records every peak's rule, spans and evidence (`uv_purity`).
`results.json`'s `software.settings` names the scope in use.

### UV-to-MS delay

The UV detector sits upstream of the ion source, so a band reaches the MS later than the UV; the
delay is positive where the UV lags the MS (an MS time is the UV time minus the delay; a usual
plumbing gives a negative delay). It is taken, in this order, from:

1. `saturation.uv_delay_min` (minutes), where set;
2. `acquisition.uv_ms_delay_ul`, the volume between the UV flow cell and the ion source (a constant
   of the instrument's plumbing, in microlitres), over the flow rate: a flow-rate trace in the file
   (its median over the analysed span; mzML's "flow rate array"), else
   `acquisition.flow_rate_ml_min`. delay (min) = -volume (uL) / (1000 x flow (mL/min)), so one
   volume serves every flow rate. A file's flow that differs from the method's by more than 5 %
   raises a warning (the file's is used);
3. otherwise, the run's own estimate (the lag that best aligns the species' traces with the UV
   trace), with a warning that names the settings above; where it cannot be estimated, 0, with a
   warning.

To set the volume, measure the delay once (the MS apex of a sharp peak minus its UV apex, in minutes,
at a known flow) and write delay x flow x 1000 (e.g. 0.1 min at 0.4 mL/min: 40 uL). With a constant
delay the run's estimate is still read, and a difference of more than half a UV peak width raises a
warning: check the setting. The bundled methods set no volume: it belongs to an instrument. The
delay moves the UV peaks onto the MS axis for the purity's scope and,
where it comes from the volume, aligns the UV with the MS for the saturation check; the window
(above) cuts each trace on its own axis.

### UV blank

A blank injection (the same LC method, no sample) carries the gradient's own absorbance: the
baseline's drift and the system peaks the sample's trace carries too. `acquisition.uv_blank: FILE`
(or `--uv-blank FILE` for a run) names one: an mzML or mzMLb file holding a UV trace of the same
name as the run's, or a two-column CSV/TXT trace (time in minutes, absorbance). A relative path in
a method file is read from the method file's folder, whatever the working directory (one given
with `--uv-blank`, from the working directory); the outputs name the blank by its file name only.
It is subtracted only where it is the sample's baseline:

1. the blank's trace must have been recorded over the analysed span (the window, or the sample's
   whole trace without one), to within one peak width at either end: a blank recorded over part of
   it cannot show that it coincides with the rest of the sample's baseline, and is not subtracted
   (the reason gives both spans). Record the blank with the sample's LC method, or set a window it
   covers;
2. the sample's UV trace is integrated as without a blank (within the window); its baseline segments
   are the stretches between its peaks, half a peak width clear of each, at least one peak width
   long;
3. the blank is moved by the retention-time shift (within 0.5 min either way) that makes the
   residual sample - blank vary least over the segments, and by the residual's median there (the
   detector's zero differs between injections). Each shift is judged on the parts of the segments
   the moved blank covers: a blank run by the same LC method spans the sample's time, and moved it
   leaves an end of the sample's trace uncovered (only the shift may, by step 1); a shift that
   leaves fewer than two segments, or less than three peak widths of them, is not tried;
4. it coincides where that residual, averaged over one peak width, stays within 5 times the trace's
   noise on every segment the chosen shift covers (the noise: the robust spread about a quadratic
   per half-minute block of the segments). A segment that follows a peak starts on its tail, which
   the blank has no peak to match: its leading stretch above the tolerance is left out where it
   ends within the segment or falls throughout to half its height. At least two segments and three
   peak widths of them must remain.

Where the blank coincides, the trace integrated is the sample's less the moved blank and the
offset, over the whole run; where the moved blank does not reach (at an end of the analysed span,
no more than the shift and one peak width; outside a window, wherever the blank was not recorded),
its level at its nearer end (the median over half a peak width) is subtracted instead, so that the
trace stays continuous, and the record, the report and the command line say how many minutes of
the analysed span that is; the record's reason also says on how many of the sample's baseline
segments the blank was compared. The peak tables, the purity and the report's UV plot are that
trace's, and the desktop application draws it beside the raw trace ("... (blank subtracted)").
Otherwise the sample's UV is integrated as without a blank (on the straight common baseline, or
valley to valley where the method says so), with a warning saying why. `results.json`'s `uv_blank` records the decision either way: `subtracted`,
`reason`, `file` (the blank's file name), `trace`, `shift_min`, `offset`, the segments compared
(`segments`, `segments_min`, `tails_min`), `uncovered_min` (the minutes of the analysed span the
moved blank does not reach), `noise`, `max_deviation_noise` and where (`at_min`), and
`tolerance_noise`. A baseline that drifts faster than the slope threshold leaves no baseline
segments, and so no subtraction: the blank is subtracted only where the sample's own baseline shows
it to be the same.

### Lock-mass correction (Waters)

A Waters run sprays a reference compound apart (the lockspray) and records a few scans of it in a
function of their own, at the start and the end of the run on the RDa. With
`acquisition.lock_mass_mz` set (`rda_iprp_neg_oligo` sets Leu-enkephalin [M-H]-, 554.2615; its
[M+H]+ is 556.2766 for positive mode), the reference peak is located in each lockspray scan within
0.5 m/z of the lock mass, at the centroid of its part above its half-height points (a scan that does
not show it is skipped). A reading more than 100 ppm from the lock mass is not the reference but
another ion - a background ion in the window while the lockspray is off, a stray point of a
thresholded scan - and is skipped too, named in a warning; an instrument in calibration reads the
reference within a few tens of ppm. Readings at one time are taken at their median, with a warning
where they spread more than 5 ppm. The ratio of the reference's observed to its true m/z is
interpolated over time (held constant before the first reading and after the last) to one time, the
TIC-weighted mean retention time of the run's MS scans (of those within the analysis window where
`regions.rt_window` is set, so that an injection front or a column wash outside it does not pull
the time away from the species analysed). Every MS scan's m/z is divided by that one
ratio: a one-point lock-mass correction, with one ratio for the whole run rather than one per scan.
The scans of a region must share one m/z axis to be summed into the spectrum that is deconvolved
(they are added point by point); scans scaled each by its own ratio no longer share one, and their
sum spreads every peak over the scans' several axes. On the RDa runs of Confidential sample 1
(`training.md`) that cost more than the drift it removed: scaled scan by scan, the comb left more of
a run's signal in species re-read at other charges than with no correction at all, and one ratio
left as little as none (`architecture.md`, section 5). The drift over the run stays in the masses: a
scan keeps the drift between its own time and the time the ratio is read at, up to the whole spread
of the readings (`drift_ppm`) at the end of the run farthest from that time; where the lockspray
reads +30 ppm at the start and +20 ppm at the end and the ion current is centred in the run, the
scans at its ends keep about 5 ppm.

`process` applies the correction once, before anything else (the run read is left as it was; a run
corrected already is not corrected again), and prints the scaling applied, how far the readings
spread over the run and how many lockspray scans were read ("lock mass 554.2615: m/z scaled by X ppm
(readings spread Y ppm over the run; n of m lockspray scans read)"); the report's header says the
same. `results.json` records it (`lock_mass`: each scan's reading, the scans read and skipped,
`tic_weighted_rt`, the time the ratio is read at, `applied_ppm`, the scaling applied to every scan,
negative where the instrument read high, and `drift_ppm`, the spread of the readings' ppm over the
run). With `lock_mass_mz` set but no lockspray scans in the run (or none showing the reference
within 100 ppm), nothing is corrected and a warning says so. Species masses can still differ from
theory by a few ppm where the instrument's error depends on m/z or drifts over the run.

### Polarity

Each MS scan's polarity is read from the file. In mzML and mzMLb it comes from the PSI-MS terms
*positive scan* or *negative scan* on the spectrum or its scan element, else from a *scan
polarity* or obsolete *polarity* parameter valued positive, negative, + or -, else from the sign
of a Thermo filter string. In a Thermo .raw file it comes from the scan's polarity, else from its
filter string's sign. Some converters leave the tag out, and the polarity of every MS scan must be
tagged or stated: none is assumed. A run whose file gives some of its MS scans no polarity tag is
not processed until their polarity is stated, whatever the method's polarity and whether every
scan or only some lack the tag: `process` stops with exit code 3, writes nothing, and says how many
scans are tagged each way, how many are not, and what to state.

State their polarity with `--assume-polarity negative` (or `positive`), with
`acquisition.assume_polarity` in the method, or with "Untagged scans" in the desktop application;
the option overrides the method. A method file whose `acquisition.assume_polarity` is not one of
null, positive, negative or cycle is refused with exit code 3 as well, and nothing is written. A
stated polarity applies only to scans without a tag: scans the file tags keep their polarity, and
where every scan is tagged a statement is not used (`process` says so). For a polarity-switching
run whose converter lost some of the tags, `--assume-polarity cycle` gives each untagged scan the
polarity of its position in the run's switching cycle, as the tagged scans give it: a cycle of 2
to 8 scans at each of whose positions the tagged scans all carry one polarity, over at least four
whole cycles. Nothing is read from the cycle unless `cycle` is stated.

A statement is refused, with exit code 3, where the run's tags contradict it:

- `positive` or `negative`, where the untagged scans sit at positions of the switching cycle that
  the other polarity holds, or that both hold (one stated polarity would mislabel some of them:
  state `cycle`), and where they lie scattered among tagged scans that all have the other polarity
  (`--assume-polarity positive` on a file whose tagged scans are all negative);
- `cycle`, where no switching cycle gives the untagged scans their polarity: the tagged scans have
  one polarity or follow no fixed cycle, or an untagged scan sits at a position of the cycle that
  fewer than two tagged scans give a polarity.

A polarity is accepted, even where no tagged scan has it, for untagged scans that alternate with
the tagged ones at positions no tagged scan holds (a switching run whose scans of one polarity all
lost their tags), and for untagged scans that form one or two blocks of at least ten consecutive
scans (a segment of the run acquired, or converted, without tags). The error names the statement
where the run's tags point to one: `cycle` for untagged scans at the positions of both polarities
in the switching cycle, the other polarity for alternating ones, the method's polarity where no
scan is tagged; otherwise it asks for their polarity. The desktop application offers each such
statement as a button that processes the run with it.

`acquisition.polarity` picks the scans processed: `positive` and `negative` those of that
polarity, `auto` and `both` every polarity the run has (the two are the same; `both` names the
polarity-switching methods). Left empty (null) it is `auto`; any other value is refused. Where the
method's polarity has no scans in the run, a negative method on a run tagged positive say,
`process` stops with exit code 3 and names the remedy: the polarity to state, a method of the
other polarity, or, for a Waters run that keeps each polarity in a function of its own, the
function to read (`--waters-function`). Under `auto` and `both`, a warning says where such a run's
other polarity is. A run with no MS1 scans stops in the same way, unless it has a UV trace, which
is then integrated alone, with a warning.

A Thermo .raw file is read with opentfraw. opentfraw misreads the polarity of some Orbitrap Fusion
Lumos, Ascend and Eclipse files and reads SRM scans as positive. If such a run stops with a
polarity error but was acquired in the method's mode, convert it to mzML with msconvert or
ThermoRawFileParser (they use Thermo's own reader) and process that.

`results.json` (`polarity`, after `lock_mass`), the report's header, `provenance.json` and
`provenance.html` record the scans without a tag where a run has any: the tagged scans by polarity
(`tagged`), the number of untagged scans (`untagged`), what they were read as
(`untagged_read_as`: the polarity stated, or with `cycle` the counts read from the cycle,
`{"positive": n, "negative": m}`), where it was stated (`stated`: `option` for `--assume-polarity`
or the desktop application's choice, `method` for the method), and how the untagged scans lie
among the tagged ones (`structure`: `all`, `alternating`, `cyclic`, `blocks` or `scattered`). A
run whose scans are all tagged gives the same outputs as before. `acquisition.assume_polarity`
needs lcmsdeconv 0.1.3 or later: 0.1.2 and earlier ignore the key and read untagged scans as
positive.

### Full-profile spectra

Most profile files are thresholded by the instrument or the converter: between the peaks they
hold nothing, or zeros. Some hold a value at every point (Agilent Q-TOF profile data converted
without a threshold): a floor of a few hundred counts under the whole spectrum, and "grass" that
rises and falls with the strongest peak (about 1e-4 of it). Read as it stands, such a spectrum
misleads the pipeline in two ways. Its noise level is taken from the quiet points and comes out
several times under the floor, so that most of the grid counts as signal (70 % of the points
above three sigma on the run measured here). And the reader of isotope spacing works on a
logarithmic scale, on which the tail of a strong peak - 1 to 3 % of its height a third of an
m/z unit away, still thousands of times the noise - stands in for the isotope peak of every
charge the instrument resolves, and the largest of them is read: a peptide's 2+ and 3+ ions
were read as 8+, and the peptide itself was not reported.

Two settings, both off by default and on in `qtof_rplc_pos_peptide`, read such spectra:

- `deconvolution.subtract_baseline` takes the floor off each summed spectrum before it is read:
  a rolling median over 1 001 grid points, which follows the floor and the grass and stays under
  the peaks. The noise level is then the larger of the usual estimate and the spread of what is
  left of the floor, and the floor is taken off the spectrum's own points too, for the mass and
  the monoisotopic readings. A thresholded spectrum has a floor of zero and is read exactly as
  without the setting.
- `deconvolution.isotope_neighbour_share` has the isotope reader count a charge at a point only
  where the larger of the two neighbours one isotope spacing away holds at least the share of
  the point's height that an isotope peak of that mass holds (0.02 % per dalton of the mass the
  charge implies, at most 30 %). A tail fails this at every charge but the true one. On the
  four public Orbitrap runs, whose spectra are thresholded, the setting changes little and not
  clearly for the better (0 to 3 reports under 0.12 % differ per run, and on one run the
  amounts of seven species move by up to 28 %), so the Orbitrap methods leave it off.

`qtof_rplc_pos_peptide` reads isotope charges (`isotope_charges: true`; on a Q-TOF of 45 000
resolving power every charge state of a peptide up to 12 kDa is resolved), masses of 500 to
12 000 Da and charges 1 to 8. What it reports on public runs of crude synthetic peptides is in
`docs/benchmarks.md` ("Synthetic peptides on a Q-TOF"). Two things to know when reading its
results:

- A species with a monoisotopic mass is the firmer report. On those runs nearly every species
  whose monoisotopic mass was read is explained by the peptide's sequence (a deletion, a
  truncation, a protecting group left on), while most species without one are not; both are
  reported, the second kind for review.
- The charge list of a species (`charges`) can name charge states that hold almost none of its
  signal (z up to 9 for a 1.8 kDa peptide, at under 0.5 % of its amount): the grass co-elutes
  with the main peak and passes the co-elution test. The mass and the amount are not affected
  (the fit weights a state by its signal, and the monoisotopic reading leaves out states under
  2 % of the strongest), but the list is not evidence that the species was seen at those
  charges.

A full-profile run takes several times the memory of a thresholded one: runs of 1.5 GB (mzMLb,
708 scans of 450 000 points) took 7 to 13 GB (median 8.2 GB) and 2.5 to 9 minutes each with two
threads when a region's scans were summed in one sweep. The sum of a large region is now made one
slice of the m/z axis at a time (regions of more than 8 million profile points; smaller ones are
summed as before, to the bit): the one run measured again took 6.0 GB in place of 8.4 GB, of
which 4.3 GB is the run's spectra themselves.

### Charge networks: restrained votes

A charge network gives every m/z bin a first and a second choice of charge, and the decoder
counts both as votes for a mass. The comb estimator's second choices are part of how it works;
a network's are where most of its reports that look like species and are not come from (singly
charged background read as a ladder, harmonics of a real species, noise). With
`deconvolution.restrain_network_votes: true` a network's votes are restrained in three ways,
never the comb's:

- a bin whose first choice is z = 1 casts no second-choice vote;
- a charge counts as one of a candidate's charge states only if a first-choice vote names it;
- where charges are read from resolved isotopes (`isotope_charges`), a vote for a charge other
  than the isotope reader's is dropped.

Measured with the two v5 networks on the four public Orbitrap runs: reports that no extracted-ion
check confirms fall from 96 to 78 (window view) and from 89 to 82 (comb view), the species of the
paper and its supporting information are found as before (20 of 20 and 28 of 29), and the runs
are faster (the fit has fewer candidates). On the 11 runs of Confidential sample 1 no reviewed
row is lost and the reports fall by two (window view) and three (comb view). The known cost is in
isotope mode: 8 to 9 % of the intensity of real multiply charged envelopes gets no vote (27 % on
the IP-RPLC GalNAc run), which a weak species seen on few charge states may not survive. The
setting is off by default; it has no effect with the comb estimator.

### Finding more of what is there

Settings under `deconvolution`, each off by default (or at the value that leaves results as
they were) and so in every bundled method, but for `shared_evidence_elution`, which is on.
Each answers one way in which a species that is in the data was lost or listed under another
on the reviewed runs; none becomes a default until it has been measured on every data set
(the numbers are in [changes.md](changes.md)). `shared_evidence_elution` has been: on the
confidential, public Orbitrap, synthetic and peptide runs it changes nothing but the kind of
species it was built for.

**`shared_evidence_own_columns`.** After the fit, a component of which 80 % or more of the fitted
intensity lies on envelopes a stronger component already holds is dropped as a charge
misreading. The share counts adduct envelopes, and an adduct ladder can fall on a neighbour:
the n-1 impurity of an oligonucleotide with two ion-pairing adducts lies 0.15 to 0.19 m/z from
the base envelopes of a co-eluting species 320 Da heavier. With the setting on, a component whose
own base envelopes, which no stronger envelope holds, span two measured charge states is kept;
the adduct envelopes it shares are taken out of it, and the species carries the flag
`adduct columns on a stronger species' envelopes left out`. A charge misreading has no base
envelope of its own at two measured states and is dropped as before.

**`shared_evidence_elution`** (on by default; `false` restores the rule as it was). The same rule judges on the summed spectrum of a region, and two
species that elute apart within one region can lie on one envelope there: a deletion impurity
2 Da above the potassium form of another impurity has that form's isotope comb, two spacings
on, and nothing in the summed spectrum tells it from a reading of the stronger species. The
scans do. With the setting, a component the rule would drop is first tested on the region's
scans: for each of its envelopes that a stronger envelope holds, the elution profiles of the
stronger species of the region (each shown by the trace of its strongest base envelope, all
scaled together to fit best) are taken out of the trace of the envelope's m/z window, and
where half or more of the trace is left as an elution band of its own, the envelope counts as
the component's own. A band of its own is

- three or more scans in a row at half its apex or more, none of them the region's first or
  last scan (that would be the flank of something eluting outside the region);
- no more than twice as wide as the widest of the stronger species, and at a tenth of its
  apex no more than three times as wide as at half of it (a bump on a background that lasts
  is neither);
- apart from every stronger species of the region: its apex lies where none of them stands
  at a tenth of its own apex or more. A signal that rides on a stronger species' peak cannot
  be told from an ion form of that species the adduct list does not hold, whether or not the
  stronger species has an envelope at that m/z.

Where the envelopes of a component show different bands, only the largest set that shows one
band counts: the ions of one species elute together. A charge misreading is made of the
stronger species' ions, elutes with it, and is dropped as before; so is a species that
co-elutes with a stronger one (the profile split of `linking.split_isobaric_forms` is the
test for that case), and one whose window the stronger species fills many times over. The
component is kept whole, as fitted, and carries no flag; the provenance record of the region
does not list it among the dropped. The test can only keep what the rule would drop, and only
a species that elutes alone: on data with a broad main peak and a heavy adduct load it finds
little to keep (see dev/next-version for the measurements).

**`isotope_offset_walk` (on by default) and `isotope_offset_shared` (off).** Where the
instrument resolves the isotopes, an envelope one isotope spacing (1.003 Da) from another lies on
its isotope comb peak for peak; only where each envelope is centred tells the two apart. Two
steps of the region's decoding compare masses with windows wider than that, and a weak species
one spacing from a stronger species' adduct form is read as that form in both. Each step has
its own guard; [isotope_offset_guards.md](isotope_offset_guards.md) describes both in full, with
a figure, the measurements and the trace records:

- `isotope_offset_walk`: the adduct walk (a candidate whose envelopes are another species'
  adduct form moves down the adduct ladder to that species) accepts a landing up to half an
  envelope sigma from the lighter envelope's measured centre, 1.3 Da at 6.8 kDa. With the guard,
  where the isotopes are resolved (isotope spacing at least two peak widths) at half or more of
  the charge states the walk reads (at most the candidate's 12 lowest), a landing 0.8 spacings
  or more from that centre is not taken: the candidate is fitted at its own mass. With the
  bundled method every walk taken on the four public runs lands within 0.72 Da of the centre
  (18 walks); the two wrong walks traced, with tributylamine added to the IP-RPLC conjugate
  run's adducts, landed 0.9 Da off. On by default: on every data set measured it takes away no
  species that can be scored (two unscored entries of the spiked files go once each) and takes
  8 false reports away on the synthetic oligonucleotide runs. A method file that does not name
  it takes it on (every copy saved by 0.1.3 does not); only a copy saved by a development build
  before the switch names `isotope_offset_walk: false` and keeps it off.
- `isotope_offset_shared`: the shared-evidence rule (above) counts a component's envelope as
  explained by a stronger component's column anywhere within two envelope sigmas, about 5 Da at
  6.5 kDa. With the guard, a base envelope of the component at one of its measured, resolved
  charge states is not held by a stronger species' adduct column at the same charge whose form,
  placed at its average mass, lies 0.5 to 1.5 spacings from where the component's envelopes are
  measured to be centred. It abstains for a component whose envelopes are not centred within
  half a spacing of its mass. Off: what it frees is as often a stronger species' form as a
  species of its own (6 false reports more on the synthetic oligonucleotide runs).

Neither guard does anything where the isotopes are not resolved (fixed at two peak widths in both,
whatever `mono_min_spacing_fwhm` is): on a time-of-flight instrument above about half the
resolving power in daltons (15 kDa with `iprp_neg_oligo`, 7.5 kDa with `rda_iprp_neg_oligo`);
with `orbitrap_iprp_neg_oligo` every charge state is resolved up to about 20 kDa in a scan to
m/z 2500 (16 kDa to m/z 4000), only the higher ones above that, and the walk guard, which reads
the 12 lowest, stops from about 26 kDa (23 kDa). In the decoding trace
(`process_run(..., trace=[])`) each walk the first refuses that the refit would have taken is
recorded (stage `walk`, outcome `isotope_offset`), and so is each component whose outcome the
second changes (outcome `isotope_offset`, with what the rule would have made of it otherwise,
the elution test as it came out, not run again on the freed columns).

**Regions from mass traces (`regions.mass_traces`).** On in the bundled oligonucleotide
methods (`iprp_neg_oligo`, `orbitrap_iprp_neg_oligo`, `rda_iprp_neg_oligo`; off in
`orbitrap_rna_digest_map`, whose fixed regions cover the whole run), off elsewhere and
in a method that does not name it: on oligonucleotide runs it adds next to nothing that is not
there, on full-profile peptide runs two thirds of what it adds is unexplained (numbers in
[changes.md](changes.md)). A region is made where the ion current has
a peak. The ion current sums every ion, and on a high background a species can rise a
hundredfold in its own mass channels while it raises the sum by a tenth, which opens no peak:
then no region holds it and nothing downstream can find it. With the setting on, the scans are
also read channel by channel (1 m/z wide): each channel's background (the median of its trace
over one-minute blocks, the lowest of a block and its neighbours) and five times its noise are
taken off, single scans are left out, and what remains is summed into one chromatogram, in
which an ion that is there throughout the run counts for nothing however strong. Peaks of that
chromatogram whose apex lies in no region become regions too, under the same floors
(`min_snr` times its noise and `min_rel_height` of its tallest peak), the tallest first up to
`max_mass_trace_regions`; each reaches two widths at half height either side of its apex and
ends where the region beside it begins. `provenance.json` names what found each region
(`found_by`: `trace`, `mass traces` or `fixed`). The regions the ion current finds are not
changed. A region more is a summed spectrum more for the decoder to read: where it holds
nothing the decoder can make a species of, it costs run time only.

**`coelution_subset`.** The charge states of a candidate must co-elute with its strongest one
(`coelution_r`). Beside a much stronger neighbour the strongest state's window can be the one
that carries the neighbour's tail, and every other state then fails against it. With the setting
on, when the test leaves fewer states than the method asks for, each other state that shows a
peak is tried as the reference, and the group that holds most intensity among those that
co-elute with their reference decides; the states left out no longer count against it. A fit
that holds more species moves the amounts in the adduct columns: with `split_isobaric_forms`
on, a species split from an adduct form can fall under the split's share of the form
(`linking.isobaric_min_form_percent`, 10) and stay a candidate; setting that floor to 0 leaves
the run's share as the only one (measured: one reviewed species kept, nothing else changed).
A candidate that passes only by this relaxed test is weak evidence of a species at its own mass,
and none that a stronger species an adduct ladder above it is its adduct form. It is therefore
fitted after the candidates that passed without it, a candidate that passed without it is never
made its adduct form, it keeps no adduct column on another species' envelopes, and it is dropped
when the fit leaves its base form under 2 % of its forms. (Before this rule, in one peptide run of
36 such a candidate held the main peak in an adduct column and the main species kept 7 % of its
amount.) The same holds for a candidate the targeted search below admits.

**`targeted_charge_search`.** For thresholded scans with resolved isotope peaks (an Orbitrap
run). A species whose weaker charge states lie just under what the instrument records leaves
single points in single scans, which no blind reading takes for an envelope. From one charge
state that isotope spacing fixes, the positions of the next state's isotope peaks are known,
and so are the scans in which they would appear. The recorded points there (within half a peak
width) are counted in the scans where the known state stands at 20 % of its height or more, and
set against two chance rates: control positions half an isotope spacing off, and the same
positions in scans where the species is absent. A state is found with three points or more on
two isotope positions or more, a chance probability of 1e-4 or less, and its trace peaking with
the known state. The search then goes on to the next charge, outward, until one is not found.
It makes no statement where control positions are occupied in more than a fifth of the cases
(scans recorded without a cut) or where isotope peaks are less than three peak widths apart at
that charge. Two places use it:

**`adduct_ratio_bound`, `adduct_ratio_floor`.** A candidate mass that is a species of its own
and one that is another species' adduct form are fitted with the same columns: when the lighter
of two candidates one adduct apart is taken as the base, the heavier species is listed under it
as "+NH4" (or another adduct) holding several times its base form. The fit cannot tell the two
readings apart by m/z or by elution profile; the amounts can. Adduct formation is a property of
the source and the mobile phase, so within one region every species carries an adduct in a
similar proportion, and the region's strongest species measures it. With `adduct_ratio_bound`
above 0, after the fit each adduct form of a component (summed over its charge states) may hold
at most `adduct_ratio_bound` times the share that form has in the region's strongest species,
and never less than `adduct_ratio_floor` times the component's own base form. What a form holds
beyond that is not this component's adduct, and it is one of three things:

- a species the fit already holds at the form's mass: the columns are counted with it;
- a species of its own, where the form's columns stand on signal of their own at two charge
  states whose isotope peaks the instrument resolves (the isotope spacing at least four peak
  widths): they become its base form, the forms that contain it follow under the adducts that
  remain, and both carry the flag
  `adduct columns above the region's adduct ratio counted as a species`, the new species naming
  the form and the mass it was taken from. Where isotope peaks are not resolved (an
  oligonucleotide of 8 kDa on a time-of-flight instrument of 10 000) a mass a few daltons from
  a stronger species cannot be told from the flank of its envelope, and no species is made;
- no species, where they do not: the columns that lie on a stronger species' envelopes (a
  column of another species holds at least as much within two envelope sigmas, or ten times
  as much within four: the flank of an envelope) are left out of the component and counted
  with nothing (flag `adduct columns on a stronger species' envelopes left out`), the others
  stay its adduct form. An n-1 impurity whose "+2 ion-pair" columns held the main species'
  base form keeps its own base form this way and is reported.

The step moves fitted columns between species and solves nothing again: the run time does not
change. Measured with the bound at 10 (see [changes.md](changes.md)); 0 (the default) leaves
the step out.

**`quantify_max_components`.** The fit of each scan builds columns for the strongest species of
a region only, 20 as before. A region with more species (a crude peptide's main peak holds over
30) leaves the weaker ones without a per-scan amount, and they are not reported although the
region's fit found them. A larger value lets them through at the cost of a larger per-scan fit
(measured on such a region: 197 columns against 128, 3.6 s against 3.2 s for 53 scans).

- the candidate gate: a candidate left with one charge state passes with the states found, where
  it would otherwise be removed by the two-state rule (a state the gate measured and rejected is
  never taken);
- the isotope-peak test: a state that fails the peak-by-peak comparison because it is sparse
  (fewer than half of its positions hold a point) is confirmed when the count finds it;
  `results.json` then names it with `"by": "targeted search"` and the counts.

On runs without resolved isotope peaks (an oligonucleotide on a time-of-flight instrument) the
setting changes nothing.

### Charge states: the isotope-peak test

The fit gives an amount to every charge state at which signal lies in a species' window, and the
decoder confirms a state by its envelope as a whole; either can take in another compound's ions.
With `deconvolution.charge_isotope_check: true` (the default) each species with two fitted
charge states or more is tested peak by peak. Its strongest listed state is the reference: the
isotope peaks there that lie on one comb of spacing 1/z give the species' own isotope masses and
their heights. Another state is the species' own where

- signal lies within `deconvolution.charge_isotope_ppm` (10 ppm) of the predicted m/z of at
  least 60 % of the strong reference peaks,
- the heights at the predicted m/z correlate with the reference's (r >= 0.7; with three peaks,
  cosine >= 0.9), and
- the trace summed over the predicted m/z alone peaks within 0.12 min of the species' apex and
  follows the reference's trace (r >= 0.7 over 0.3 min either side).

The test decides what is listed and marked and nothing else: amounts, masses and the species
list do not change, with the setting on or off.

| Outcome | Where it shows |
|---|---|
| a state passes | listed in `charges`, also one the decoder had not confirmed |
| a state fails | named in `charges_unconfirmed`, its amount in `unconfirmed_charge_share`; the reason is in `results.json` |
| a state cannot be tested (outside the scan range, isotopes not resolved at that charge, too weak to compare envelopes) | listed as the decoder left it |
| the reference envelope has two tops or more, or peaks off its comb, or is unlike the theoretical one | the flag `atypical_envelope`: more than one compound within a dalton or two may be reported as this species (a chlorine or bromine pattern has two tops as well) |
| the test is not made | `charge_check` says why: "centroided scans", "one charge state", "no reference state with three isotope peaks on one comb", "the strongest state is too weak to compare envelopes"; states are listed as the decoder left them |

In the HTML report a species with the flag `atypical_envelope` has " *" after its charge states
and a footnote under the table.

**Where isotope peaks are not resolved** (at no charge state of the species is their spacing
four peak widths or more by the method's `instrument`: an oligonucleotide or a protein on a
time-of-flight instrument) there are no single peaks to read, and the states' envelopes are
compared instead. Each state's summed apex spectrum is moved to the neutral-mass domain, where
the envelopes of one species lie on each other, brought to the widest peak width any of its
states has, and smoothed (0.6 Da) so that half-resolved isotope peaks leave no ripple. Against
the strongest listed state (the reference), a state is the species' own where

- its profile correlates with the reference's over the envelope (r >= 0.9),
- its centroid lies within 1 Da of the reference's and its width within a factor of 1.5 (an ion
  of another charge has another width), and
- the trace of a 2.5 Da window either side of the mass peaks with the species and follows the
  reference's trace (r >= 0.7).

The window and the centroid limit are those of an 8 kDa species and grow with the width of the
envelope for heavier ones. A state whose top is too noisy to compare (under 500 counts of the
summed scans on a counting detector; under 22 times the noise of a point where the scans have a
noise floor) is not tested and stays as the decoder left it; a species whose strongest state is
that weak is not tested at all. `charge_check` then reads "envelopes, reference z = 9".

This reading is coarser than the isotope peaks. Two compounds within a few daltons of each other
(under about 6 Da at 8 kDa) have one envelope between them. On six runs with resolved isotope
peaks, blurred to unresolved ones, it passed 79 % of the states the isotope peaks confirm, and
13 % of the states it passed were ones the isotope peaks reject. Its limits were set on 11
time-of-flight runs of oligonucleotides near 8 kDa and are not measured on proteins.

**The reference against theory.** Both readings set the reference state against the
theoretical isotope pattern of the method's `compound_class` at the species' mass: the heights
of the reference peaks (correlation under 0.8, the isotope index of the tallest peak fitted
within two), or the reference envelope's profile, centroid and width (the limits above). A
reference that does not agree sets the flag `atypical_envelope` too, and `charge_check` says so
("reference heights unlike the theoretical pattern", "reference envelope unlike the theoretical
one"). Theory is a check of the reference, not the reference: on runs with resolved peaks a
clean measured state fits the other states better than the class pattern does.

**Species without a second confirmed charge state.** In a manual reading of multiply charged
analytes a species seen at one charge state is usually not taken into the result. With
`deconvolution.second_charge_state_flag: true` (the default) a species of which fewer than two
charge states are confirmed gets the flag `no_second_charge_state`, and the HTML report lists it
in a second table, "Species without a second confirmed charge state", under the main one. What
counts as confirmed:

| The species | Confirmed states |
|---|---|
| was tested | the reference state and those that passed; a state that could not be tested (too weak, outside the scan range) does not count, though `charges` still lists it as the decoder left it |
| was not tested because its strongest state is too weak to compare envelopes, or shows no isotope peaks on a comb | none |
| has one fitted charge state | one |
| could not be tested for the scans (centroided), or the test is off | the states the decoder listed |

Species lighter than `deconvolution.second_charge_state_min_mass` (2000 Da) and those of the
class `small_molecule` are not marked. The bundled peptide method (`qtof_rplc_pos_peptide`) sets
the limit to 0: a peptide of any mass is marked. Nothing is dropped: the species stay in `species.csv` and
`results.json` and are counted in every percentage, because a real species can be left with one
state (its other states under a larger co-eluting compound within a dalton or two; seven of the
species the papers list in six public runs). `results.json` gives their number and share
(`no_second_charge_state`).

Each species' record is in `results.json` (`species[].charge_check`: the reading made
(`method`: "isotope peaks" or "envelopes"), the reference charge, the reference against theory
(`reference_theory`), for the isotope peaks the number of reference peaks and the envelope's
tops, and per state its status, reason and measures) and in the provenance record. A state that fails is not thereby another compound: a
weak real state can miss the limits, which were set on six public oligonucleotide runs against a
reading of six cases by eye. For that case each state tested by its isotope peaks also carries
a reading that moves with its strength, listed only (no verdict uses it):

- `reading`: how it was made. `"scan thresholds"` where the instrument thresholded the scans (it
  stores a peak whose top passes a threshold and nothing between the peaks, as an Orbitrap
  does): each of the summed scans is read against its own threshold, taken off the smallest
  peaks that scan stores near the state's m/z. `"noise floor"` where the scans have a noise
  floor, or store too few peaks to tell their threshold: the summed scans are read against
  three noise sigmas;
- `strength`: the state's tallest expected isotope peak over the threshold of the scan that
  shows it best (over the floor);
- `expected_found`: the share of the strong peaks a real state of that strength would show, to
  set against `found`. In known species of four public Orbitrap runs a state at 1 to 2
  thresholds is expected to show 0.72 of them and shows 0.64, at 2 to 4 thresholds 0.92 and
  0.89, above 4 thresholds all of them;
- `chance`: how often a peak lies at decoy positions between the predicted peaks;
- `evidence`: the natural log of the likelihood ratio of the peaks seen and missing, "a state
  of this strength" against "chance";
- `sure_missing`: missing peaks that a state of this strength would have shown with a
  probability of 0.99 or more.

Scans of a counting detector with no noise value carry no reading: there (the public Q-TOF
peptide runs) nearly every position of a scan holds a few counts, and whether a point lies at a
predicted m/z says nothing without its height. The output is meant to be reviewed ("Review after processing"
below).

### Compound class

Set `compound_class` to the class you are running: it selects the average composition used to
build isotope envelopes. `auto` compares how well each candidate class explains the strongest
envelope, but at time-of-flight resolving power the envelopes of a peptide, an oligonucleotide
and a polymer of the same mass differ by less than the peak width, so the choice is unreliable:
in a three-way test it picked the right class once. Components carry a flag when the class was
chosen automatically. Every bundled method names its class explicitly, and so should yours.

The class affects envelope shape and therefore the fit quality and the impurity annotations; it
has only a small effect on the reported mass, which came out within 65 parts per million even
when the wrong class was chosen.

### Adducts

The adduct library decides which mass differences are merged into a base species rather than
reported as separate compounds. It is chromatography-mode specific: sodium, potassium and
ammonium under normal reversed-phase; triethylamine, di-isopropylethylamine and
hexafluoroisopropanol under ion pairing; trifluoroacetate, formate or acetate where those are
in the mobile phase.

`adducts.include` adds library adducts by name, or any adduct by formula ("C7H17N"). A formula
must add mass: an exchange is written with a negative count ("MgH-2" for magnesium in place of two
protons; "Mg-H2" reads as Mg^-1 H^2 and is refused). A formula with the mass of an adduct already
listed is that adduct ("NH3" where NH4 is listed), since two columns of one mass trade intensity.

Ion pairing with tripropylamine (with HFIP) is not among the defaults: name its adducts,
`include: [TPAO]` (as `rda_iprp_neg_oligo` does). Tripropylamine N-oxide (TPAO, C9H21NO,
159.16 Da monoisotopic, 159.27 Da on average masses) can decorate a species with a ladder of
several. TPA is the amine itself (C9H21N, 143.27 Da on average masses), whose adducts are
usually weak: add it (`include: [TPAO, TPA]`) where its forms are seen, since a listed adduct
also lets the fit read a species that lies within a dalton or two of a neighbour's adduct form
as that form, which a time-of-flight's resolving power cannot tell apart. Named, they label
adduct columns "+TPAO" and "+TPA"; given as formulas ("C9H21NO"), the formula labels them.

Every reported species carries its adduct fractions, so the contribution of each adduct type is
visible rather than folded silently into the total. A region's decoder fits an adduct as columns
of a species only where it sees that adduct next to the region's strongest species, and up to
`max_per_type` of a kind, so some adduct forms come out as species of their own. A species one
to four adducts of one kind of the method's library (the mode's adducts and `include`) above a
stronger species of its polarity - within the tolerance of a mass difference below - that
co-elutes with it (apexes within 0.05 min, or in one region each apex inside the other's band at
half height, which reaches 1.5 scan steps beyond the scans at half height) is that species'
adduct form, unless a modification of its class explains the difference as well: it is
annotated "adduct form of main (... Da): +2TPAO", has no row in the
impurity table and no share of the base-form signal, and its amount counts in its parent's
all-forms area and adduct fractions. The parent's flags name its forms.

One caveat is worth stating plainly. Ammonium (+17.027) and oxidation (+15.995) differ by about
1 Da; at modest resolving power on a large molecule these are not separable, and an oxidation
impurity can be reported as an ammonium adduct. Such a pair is ambiguous (below): an ammonium
column of a class that lists an oxidation is left out of its species' merged amount and flagged,
and a species reported apart one isotope off an ammonium form is not identified as one. Excluding
adducts that the mobile phase cannot produce removes the ambiguity.

### Adduct evidence across the run

A region's decoder fits only the adduct types it sees beside the region's two strongest
candidates. A weak species far from the main peak, alone in a region of its own, may then show
an adduct form too weak to be seen as evidence there, although the main peak shows the same
adduct plainly: the form is left out of its species' amount, or is fitted as a species of its
own. Three settings under `deconvolution.adducts`, all off by default, deal with this:

- `evidence_from_run: true` reads the adduct types in every region first and fits, in every
  region, the types any region of the run shows (per polarity). The first reading's candidates
  are kept, so the second pass does not detect again and the run takes little longer.
  `results.json` lists the types read (`adduct_evidence_run`, by polarity) and the region traces
  name the types added from the run (`from_run`).
  `evidence_scope: main` takes only the types the region of the run's strongest species shows (the
  main peak's adducts), so that a type one small region reads, a solvent cluster such as HFIP for
  example, is not fitted in every other region; `all` (the default) takes any region's.
- `coincident_by_evidence: true` makes the coincident-adduct rule (a column whose window lies on a
  stronger species' adduct column) count only the types the region fits, and keeps a column
  whose ions elute with its own species: at least half of the column's signal follows its own
  species' base-form trace and peaks inside that species' band at half height. Without it, a
  weak species' adduct column that falls within a peak width of a stronger species' column of an
  unfitted type is dropped.
- `unattributed_check: true` lists adduct signal no reported species accounts for: for each
  reported species and each fitted adduct type, one adduct of that type in the species' charge
  states, where it reaches at least 5 % of the base form's signal, follows the base form in time
  (Pearson r at least 0.7) and is not the window of another reported species, of a fitted column
  or of a folded form. The list (`unattributed_adduct_signal` in `results.json`, a table in the
  report) is for review; nothing is merged or moved.

A species of a region found from mass traces only, where the region trace (TIC) shows no peak,
carries the flag "found from mass traces only ... whether it counts toward the total is for the
analyst to decide", and the report marks its name with "†". Such species are often far from the
main peak and easily taken for noise by eye; the software reports them and leaves the decision
on the total to the analyst. Their amounts count in every percentage as before.

### Adduct forms: identified, merged on request

Every adduct form a run identifies is listed with its parent, its adduct state and its amount, in
three ways:

| How | What | Where its signal is counted |
| --- | --- | --- |
| fitted | one of the species' own adduct columns: the region fitted the adduct as a template of the species | the species' `area_all_forms` and `adducts` |
| folded (reported apart, counted with it) | a weaker species reported apart at the parent's mass plus an adduct state of the run's library (cations, and the adducts some region evidenced), within the tolerance of a form read apart (0.6 Da, or 2.5 x the mass over the resolving power: 1.35 Da at 8 kDa and 15 000), its apex within 0.1 min of the parent's and its trace correlating at 0.8 or better | its traces join the parent's under the combined labels; it is no species of its own; the parent's flag "adduct forms reported apart counted with it: ..." |
| marked (listed apart) | a weaker species one to four adducts of one kind above a stronger co-eluting species (0.15 Da or 15 ppm), as "Adducts" above | it stays in `species[]` with `adduct_form_of`, has no row in the impurity table; the parent's flag "adduct forms listed apart, ..." |

Every species carries two amounts and two percents: its base form (`area`, `percent_base`, the
percent of 0.1.2) and its merged amount (`area_merged`, `percent_merged`): every form above counted
in but those the guards below leave out (`area_all_forms`, unchanged from 0.1.2, keeps them all).
`quant.merge_adduct_forms` chooses which percent is the primary `percent` (and
`purity.ms.main_percent`): `false` in every bundled method, the forms listed beside their parents
and the base form's share primary; `true` counts them into their parents. The command line's
`--merge-adduct-forms` / `--no-merge-adduct-forms` overrides it for a run, and the desktop
application's "Merge adduct forms into their parents" box switches a processed run without
reprocessing it; the report written afterwards follows the box. The choice changes no processing
step: the same species are identified, listed and integrated either way, and the rows kept
(`impurity_floor_pct`, applied to the base percent) and the main species (the largest base form) do
not depend on it. Where the forms are listed unmerged, a run warning (console, report, `results.json`
`warnings`) says how many the run identified and how to merge them.

Guards keep doubtful forms out of the merged amount; they change no species, base amount or
all-forms amount, and the species is flagged "adduct forms not counted in its merged amount: +Na+K
(contested), +NH4 (ambiguous)":

- **contested** fitted columns: a column of two or more adducts holding more than 3 times what
  independent attachment of the species' own single steps predicts (the base amount times the
  product of each adduct's step; a missing single step contests it), and any adduct column lying
  within 3 isotope-envelope sigmas (8.6 Da at 8 kDa, about 3.5 Da at 3 kDa) of the base form of a
  stronger species whose apex is within 0.1 min: such a column can hold that species' isotope
  tail (a weak impurity's multi-adduct columns 3-4 Da above the main species took its tail and read
  1.3-2.3 times their amount);
- **ambiguous** states: an adduct state that a modification of the species' class matches as read
  or one isotope off (|shift - delta - k x 1.00336| within the tolerance in use, k = -1, 0, +1): an
  ammonium column (+17.03) and an oxidation (+15.99) read one isotope heavy lie 0.03 Da apart, and
  a fit cannot tell them apart. A fitted column, or a form folded or marked as read, at such a state
  is listed but left out of the merged amount; a species reported apart at a parent's mass plus a
  state's shift that a modification of its class explains as well is not identified and is flagged
  "ambiguous: +2NH4 form of 73928.00 Da or formylation impurity".

The ambiguous states of the bundled methods (`lcmsdeconv.features.annotate.ambiguous_states`; the
fitted columns' tolerance below 10 kDa, the forms read apart at 8 kDa):

| Method | Class | State: modification (k) |
| --- | --- | --- |
| `iprp_neg_oligo`, `orbitrap_iprp_neg_oligo`, `orbitrap_rna_digest_map`, `rda_iprp_neg_oligo` | ps_rna | +2HFIP+K: n+1 (2'-OMe G, PS) (-1) |
| `rda_iprp_neg_oligo` (read apart) | ps_rna | +TPAO+177.16: n+1 (2'-OMe U, PS) (0); n+1 (2'-OMe C, PS) lies within it one isotope off too |
| `rplc_pos_protein`, `orbitrap_topdown`, `sec_native`, `hilic_glycan`, `small_molecule_switching` | peptide | +NH4: oxidation (+1); +K+NH4 (`hilic_glycan` writes +NH4+K): 2x formylation (-1); `small_molecule_switching` no more; the others +2Na: carbamylation (+1); `rplc_pos_protein` and `sec_native` +Na+2NH4: 2x formylation (0); `sec_native` +3Na+NH4: 3x formylation (-1); `hilic_glycan` +K+formate: 2x acetylation (0), +NH4+formate: 2x dioxidation (-1) |
| `small_molecule_switching` | small_molecule | +NH4: oxidation (+1) |
| `polymer_pos`, `rplc_pos_protein`, `orbitrap_topdown`, `sec_native` | peg | +2Na: +PEG unit (0); `sec_native` +K+3NH4: 2x +PEG unit (+1), +3K+NH4: 3x +PEG unit (-1) |
| `hilic_glycan`, `sec_native` | glycan | `hilic_glycan` +K+formate: 2x acetylation (0); `sec_native` +3Na+NH4: 2x acetylation (-1) |
| `sec_native` | dna, rna | +3Na+K: +benzoyl (0) |

**Forms read one isotope off** (`linking.identify_read_off`, off in every bundled method): a weak
form's envelope blends with its neighbours', and its average mass can read about a dalton off
(sodium forms of peptides 0.6-1.3 Da off were listed as unknown impurities). With the setting on,
where a species reported apart matches no state of any co-eluting parent as read, its mass
difference is also tested one isotope step (1.00336 Da) up and down, within the state's tolerance
but at most half a step (where the tolerance is wider, the match as read covers a form one isotope
off already). A match identifies the form, flagged "form read one isotope off (-1.00 Da)"
(`read_off` in its record), unless the state is ambiguous or a modification of the class explains
the difference itself. It is off because the checks it was held to did not all hold: on the
synthetic benchmark it took a true impurity of an orbitrap oligonucleotide run for an amine form
of a stronger species one isotope off, and on synthetic peptide runs it identified seven of nine
such forms, where the check asked for eight (the other two lie near +Na+K+NH4, a state of three
adduct kinds the method's library does not hold). A species it would identify is listed as 0.1.2
listed it.

**Marking with the evidenced adducts** (`linking.mark_evidenced_only`, off in every bundled
method): with the setting on, the marking takes the adducts the run evidences (cations, the adducts
some region fitted, the identify-only states), as the fold does, not every adduct of the mode, so
that an amine the mobile phase does not hold names no real species as a form. It is off because
on the synthetic benchmark it left weak amine forms unmarked where the mobile phase held the amine
but no region evidenced it, which lowered precision; the bundled methods mark with the method's
mode adducts and `include`, as 0.1.2 did.

**Identify-only states** (`deconvolution.adducts.identify_only`): adduct states never fitted as
adduct columns, identified at the run level only, as forms reported apart (folded, or marked within
the tolerance of a form read apart, whole states, not combined with others). A state is used only
in a run where every adduct it holds is evidenced (a cation, or an adduct some region fitted) or,
not fitted, has its requirements evidenced; `results.json` lists those used
(`adduct_forms.identify_only_active`). A species is identified at one only up to an amount bound:
its base form at most half its parent's for one unit, three times what the parent's own steps
predict for a combination; above it, it stays a species, flagged "at the +177.16 position of ...
(0.81 of its base form): too strong for an adduct form". The bound counts with the species the
parent's adduct columns within one isotope-envelope sigma of it that the parent's own ladder does
not explain (the contested rule below): a conjugate co-eluting with its parent two daltons below
one of the parent's adduct states (+195.23 Da beside +K+TPAO at +197.36 Da) is fitted partly as
that column, and what is reported apart reads a fraction of its amount; the flag then names the
column ("..., counting the parent's +K+TPAO beyond its ladder)").

`rda_iprp_neg_oligo` lists the four states of a unit of +177.16 Da that a tripropylamine-HFIP
mobile phase can put on a species beside its N-oxide ladder: `+177.16`, `+177.16+H2O`,
`+TPAO+177.16` and `+2×177.16` (write `+2x177.16` alike; quote a state that starts with + and a
digit in YAML). The unit's composition is unknown: its monoisotopic shift was measured at
177.159 ± 0.006 Da (standard error over five parent species), which more than one composition fits,
and its average shift is taken as 177.31 ± 0.05 Da (the monoisotopic shift plus the
average-minus-monoisotopic offset, 0.11-0.20 Da, of the compositions that fit; eleven forms of one
unit read apart on the same runs averaged 177.24 Da above their parents, standard error 0.15 Da,
standard deviation 0.49 Da). These numbers, and the amount bound, come from the runs of one sample,
one LC method and one instrument. Its forms are labelled by mass ("+177.16 (composition
unknown)" where the outputs show a reader a label). They are not fitted because such a column
would take a co-eluting neighbour's N-oxide
ladder (a column 18.01 Da above an N-oxide one), and a region fit would merge a real species one
unit above its parent (a conjugate at +177.22 Da) into it as its form. A species one unit above
a stronger species is identified as its form only where the two co-elute; one that elutes on its
own stays a species. The states require TPAO: run with TEA/HFIP and TPAO removed from `include`,
they go unused.

`orbitrap_iprp_neg_oligo` (and `orbitrap_rna_digest_map`, made from it) lists `+TBAO`, a form 201.35 Da above a species that co-elutes with
every major species of the public IP-RPLC runs (tributylammonium acetate; `docs/benchmarks.md`).
Its mass matches tributylamine N-oxide (C12H27NO, the adduct `TBAO`), which nothing but the mass
supports. It requires nothing, so every run of the method uses it; for a mobile phase without
tributylamine set `identify_only: []`. As for the unit above, a species 201.35 Da above a
stronger one is identified as its form only where the two co-elute, up to half the parent's base
form. TBAO is 16.00 Da heavier than tributylamine (`TBA`, not listed), as a phosphorothioate is
16.07 Da heavier than its PS-to-PO form, so a species' +TBA form can be identified as its
co-eluting PS-to-PO form's +TBAO.

Outputs:

- `results.json`: `adduct_forms` after `impurities`: `merged`, `set_by` ("method", "option" or
  "desktop application"), `basis` ("base form" or "all forms"), `identify_only_active`, `n_forms`
  and `forms[]`, one record per form: `parent`, `parent_mass`, `id` (the form species' id; null for
  a fitted column), `adduct`, `how`, `mass`, `mass_type`, `mass_average`, `mass_mono`, `rt_apex`,
  `amount` (its total over its own columns), `amount_base`, `share_of_parent` (of the parent's
  all-forms amount), `percent_merged` (the points it adds to its parent's merged percent; 0 for one
  left out), `kept_out` (empty, "contested: ..." or "ambiguous: ..."), `contested`, `ambiguous`,
  `read_off`, `delta` and `tolerance` (the difference matched and its tolerance), `read_apart`,
  `pieces`, `charges`, `region_id`, `flags`; each impurity row adds `area_merged`, `percent_base`,
  `percent_merged`, `n_adduct_forms` (folded and marked) and `n_forms_kept_out`; `purity.ms` adds
  `main_percent_base`, `main_percent_merged` and `basis`; `software.settings` names
  `identify_only`, `merge_adduct_forms`, `identify_read_off` and `mark_evidenced_only`.
- `species.csv`: those five row fields, then `amount_basis` ("base form" or "all forms": which
  percent `percent` is), after the columns of earlier versions.
- `adduct_forms.csv` (where the run identified any): `parent_id`, `parent_mass`, `form_id`,
  `adduct`, `mass`, `mass_mono`, `rt`, `how`, `amount`, `amount_base`, `share_of_parent`,
  `percent_merged`, `kept_out`, `read_off`, `flags`.
- The report: "% (base form)" and "% (all forms)", the primary first and marked, a sentence saying
  which, and an "Adduct forms" section (per species: adduct, mass, RT, how, amount, % of the
  species, % of the run; forms under 0.1 % of the run summed in one line per species). The desktop
  application: both percent columns, and, unmerged, each species' forms reported apart as indented
  rows under it.

The package's scorers (`lcmsdeconv.evaluate.score_species`, `scripts/benchmark_synth.py`,
`scripts/validate_oligo_runs.py`) count a species marked as another's form with its parent, not as
a report; `score_species(..., forms="separate")` (and `--forms separate`) score as 0.1.2 did.

### Species isobaric with an adduct form

A species whose mass lies within an isotope envelope's width of an adduct form of a co-eluting
species - an impurity within a dalton or two of its parent's sodium or amine form, a species one
+177.16 unit above it - is read by the region's fit as that
form: the two have one m/z pattern, and the stronger species' adduct column takes the ions. Mass
cannot tell them apart; elution can, where they do not co-elute exactly. With
`linking.split_isobaric_forms: true` (`rda_iprp_neg_oligo`; off in the other bundled methods; it
needs `deconvolution.quantify_frames`), every identified adduct form - a species' fitted or folded
adduct column, or a species marked as its form - is tested against its parent's elution profile:

- the form's share of its parent is fitted as a smooth function of the parent's height, the same on
  both flanks at equal height (a flat amine share, a share lower at a strong apex), from the flank
  with the smaller predicted amount, leaving out scans that exceed the fit by 2.5 standard errors;
- each scan's error is the template fit's own (shot noise through the weighted fit) times the run's
  detector gain, plus a jitter in proportion to the reading, both read from the scan-to-scan
  scatter of the forms' shares (second differences), with the scans' correlation;
- an excess of 6.5 standard errors or more over 3 scans or more, within the scans tested (the parent's
  band, and beyond it where the form itself is seen), that is also at least 1.5 times what the
  parent's share predicts over it (pure forms differ between the flanks by up to 1.3 times), is
  fitted to its likely sources: co-eluting species whose ions reach the column (their envelope or a
  fitted form within three envelope sigmas, another adduct state of the run within one; a species
  split from another parent before it among them) and a species split from the same parent at a
  form with fewer adducts (the column then holds its adduct form);
- what no source explains is read again on the scans where it dominates. If an envelope one or two
  adduct steps lighter and at least as tall stands there, and no listed species explains it (a
  co-eluting species, one of its adduct columns or a species marked as its form, within three
  envelope sigmas), the excess is that unlisted species' form: the parent is flagged, nothing is
  split. Otherwise the excess becomes a species of its own if its ions stand above what the
  parent's form predicts on three charge states or more - on each, by the charge state's chance
  level and by half the prediction - and on two thirds or more of the charge states on which the
  form's prediction itself stands above that level (a species shows its ions on all its charge
  states, another envelope overlapping one or two states does not), it holds
  `linking.isobaric_min_form_percent` (10) % of its form's amount or more and
  `linking.isobaric_min_percent` (0.5) % or more of the run's listed species (base forms). The
  form's amount is what its column holds - the parent's form, the excess itself and what
  co-eluting species put there - so one species' share of it moves with what else the fit holds;
  setting `isobaric_min_form_percent` to 0 leaves the run's share as the only floor. A charge state's reading is the tallest point of the envelope's window above the
  median of its surroundings; its chance level is 1.3 times the 99th percentile of the same reading
  at positions of the scans' sum away from the envelopes the species list holds there (the
  parent's and its forms', and each co-eluting species' and its forms' at their own charge states),
  which pure noise passes on about one charge state in 1000 (ions no list holds raise it on a
  crowded spectrum). A charge state whose window a co-eluting species' listed envelope overlaps
  (2.5 envelope sigmas either side) is not counted: those ions are that species'. Otherwise it is
  a candidate: it stays in the form, and the
  parent's flags ("possible species isobaric with its +X form at ... (candidate: ...)") and the
  checks name it with its mass, apex, amount and why.

A split species has its mass read again on its band (the average mass; no monoisotopic reading is
made for it), the excess as its trace, `isobaric_with` (`species`: the parent's id, `adduct_form`,
`form_amount_before`, `form_amount_after`) and the flag "isobaric with the +X form of ... : split
from it by its elution profile (z, apex, % of the form, ...)"; the parent is flagged "adduct form
split by elution profile: ...", and forms folded into the parent that brought the column give their
share of the split (`split_off` in their records of `adduct_forms`). A split species takes its own
adduct forms from the parent's other columns where its profile's part there stands 2 standard
errors. It is never marked as that parent's form again (it can be another species' form) and it is
no adduct form: `merge_adduct_forms` leaves it a species. `--no-isobaric-split` turns the split off
for one run (`results.json`: `isobaric_split: {"on": false, "set_by": "option", ...}`); the desktop
application's box "Show split species as part of their parent's form" shows the reading without the
split, nothing reprocessed (recorded as `isobaric_split.view`, "as forms", in a `results.json` the
application writes).

A ladder step that departs from independent attachment - a form's step (the n+1 form over the n
form) more than 3 times the step below and 3 standard errors above what that allows (+2Na far above
+Na) - is recorded in the checks (outcome `ladder`, "ladder step departs from independent
attachment: ..."; no factor where the step below is within its noise). It is no flag: how often
such a step means another species in the column is not measured.

Outputs, where the method turns the split on:

- `results.json`: after `adduct_forms`, `adduct_profile_checks` (every test whose outcome is not
  "below", and the ladder steps: `parent`, `parent_mass`, `form`, `read` ("column" or "apart": a
  species marked as the form), `z` and `z_remainder` (the excess in standard errors, before and
  after its sources), `ratio` (the form over the parent's share over the excess band), `outcome`
  (`below_ratio`, `short`, `edge`, `explained`, `joined`, `form_of_unlisted`, `candidate`,
  `split`, `ladder`) and its `meaning`, `band`, `excess_band`, `excess_apex`, `excess_amount`,
  `form_amount`, and where they apply `mass` and `template_mass`, `percent_of_run`,
  `share_of_form`, `candidate_reason`, `confirmation` (`charge_states` confirmed, `n`, `expected`:
  the charge states on which the form's prediction stands above the chance level, `level`: each
  charge state's reading less the prediction over its chance level (1 or more passes the chance
  level; the state counts where its reading also stands half the prediction above it),
  `overlapped`: the charge states whose window a co-eluting species' listed envelope overlaps, not
  counted), `species`,
  `as_form`, `lighter`, `sources`); `noise` (the run's `gain` and `scan_correlation` the tests
  read, over `n_forms` forms and `n_scans` scans); `isobaric_split` (`on`, `set_by`, `min_percent`,
  `min_form_percent`, `view`, `n_tests`, `n_split`, `n_candidates`); a split species' `isobaric_with`, and, where the
  run split a species, on every impurity row `isobaric_with` (null for the others);
  `software.settings` names `split_isobaric_forms`, `isobaric_min_percent` and
  `isobaric_min_form_percent`.
- `species.csv`, where the run split a species: `isobaric_with` ("+TPAO form of species 3"),
  `isobaric_form_amount_before` and `isobaric_form_amount_after` (the form's amount before and after
  the split; empty for the other rows), after the columns above.
- The report: "Species isobaric with an adduct form", each split species and each candidate under
  its parent. The desktop application: an "Isobaric with" column.
- `provenance.json`: per species `profile_tests` (per test the outcome and, per scan, the form's
  reading, the share model, the residual and the error), `eic.sigma` (each form's per-scan error)
  and, for a split species, `isobaric_with` with the test; the parent's `merges` name the split
  (`isobaric_split`).

The test's thresholds come from synthetic runs of pure forms (a share that differs between the
flanks by up to 1.3 times at equal height, same-mass isomers linked as one species whose shares
differ up to 1.3 times; gain 1-16, jitter 0-0.15, scan correlation 0-0.3): at 6.5 standard errors
and 1.5 times, at most 0.7 forms in 1000 pass in any of them. Another envelope overlapping one
charge state of the form is stopped by the confirmation, which asks for three charge states above
their chance level: on synthetic spectra at the test's signal, at a tenth and at 3 % of it, and at
ten times its noise, none of 3000 such excesses was split in any of the four, nor any of 3000
adduct forms of an unlisted species (the lighter envelope flagged all but one of those that passed
the profile statistics, a candidate), while a species isobaric with the form was split in 1356,
1026, 168 and 1206 of 3000 trials (88, 82, 46 and 78 % of those that passed the profile
statistics). The synthetic spectra held no other species; on a spectrum crowded with other species'
ions the chance level is set by those ions, and a species isobaric with a form can stay a candidate.
Where the species list holds those ions, the level is read off their envelopes and the charge states
they overlap are not counted: on the same spectra crowded with 30 co-eluting species, rendered and
listed (each with a +Na and a +TPAO form, 2 to 50 % of the parent's height), at a tenth and at 3 %
of the test's signal, none of 3000 such excesses nor of 3000 unlisted species' forms was split at
either, and a species' charge states that were read stood as far above their chance level as on the
uncrowded spectra (medians within 10 %), but three or more of the form's charge states lay clear of
the listed envelopes in only one test in six that passed the profile statistics (16-18 %), and a
species isobaric with the form was split in 125 and 12 of 3000 trials (9.3 and 2.6 % of those that
passed). The chance level is set for light-tailed noise: Gaussian, half-normal and correlated noise
pass it on 0.2 to 1.1 charge states in 1000 (windows of 4 to 36 points); sparse counts (Poisson
noise of mean 0.5 in windows of 4 to 8 points) and spiky noise (Student's t with three degrees of
freedom) on 3 to 6 in 1000. The cases that motivated the test come from the runs of one sample, one
LC method and one instrument. Its limits: a species co-eluting with its parent within about half a
peak width cannot be told apart by its profile; a species whose ions stand out on fewer than three
charge states, or on fewer than two thirds of those where the form itself stands out, stays a
candidate; and an adduct form of an unlisted species that lies on the column on all its charge
states looks like a species isobaric with the form - it is split at the form's mass unless the band
shows that species' taller envelope an adduct step or two lighter (the split species' flags and
`isobaric_with` then say what it was split from).

**The decoder's own evidence** (`linking.isobaric_decoder_evidence: true`; on in
`rda_iprp_neg_oligo`, off elsewhere). The confirmation above reads the ions of an excess off the
band's spectrum, after the form's own ions are taken off; where the species lies within a dalton
or two of a strong form, few charge states stand clear and the species stays a candidate. With
this setting the decoder's own finding confirms in their place, where the reader counts fewer than
three charge states: a species the decoder found on three charge states or more that the adduct
fold then counted into that form, or a decoder candidate with as many voted charge states that the
region's fit took as that form. The profile statistics, the 1.5 times rule and the floors (0.5 %
of the run, 10 % of the form) are as without it, and the co-eluting species an excess could come
from take no more of it than their forms can hold. The split species' record in
`adduct_profile_checks` carries the evidence (`decoder_evidence`: the folded species or the
fitted candidate, its mass and its charge-state count). Measured on the 11 runs of Confidential
sample 1 (frozen analysis windows, 92 reviewed rows): no reviewed row found without it is lost,
with the comb or with either v5 network, and each estimator finds one more (the comb and the
window-view network a depurination product of 0.8 and 1.3 % lying at its parent's +2Na position,
the comb-view network the phosphodiester form of the product, 2.0 %, lying at the parent's +TPAO
position); each also splits one more species in one run, at 8248.47 Da, 13.77 min (0.7 to 1.3 %
of the run). That species is the phosphodiester form again, which the reviewed table lists in
that run at 8246.49 Da and in the neighbouring run at 8247.85 Da; it scores as a report outside
the table because the masses differ by more than the scorer's tolerance. The mass of a species that lies between a form of its parent
and its own position is read to no better than that: the band holds both. On the synthetic
`oligo_rda` preset (8 runs) every score is the same with and without the setting.

**Adduct forms that do not follow their species** (`linking.trim_untracked_forms: true`; off in
every bundled method). The per-scan fit gives each adduct column of a species an amount in every
scan of the region. Where a neighbour elutes a little earlier or later and has ions at the
form's m/z (an impurity at the form's mass, the tail of a stronger peak, a form of the
neighbour's own), the column can take them, and the form's amount, and with it the species'
total, then grows by signal that does not elute with the species. With this setting the form's
share of its species is read on the species' core (the scans where its smoothed base form is
at least half its top), and in each scan the column keeps at most four times that share of the
base form plus three times the fit's error of the column there; what lies above is taken out of
the form and out of the species' total where it comes to at least 10 % of the form. The signal
taken out is given to no species: the fit has already given the neighbour what it explains. The
bound is on size, not on significance. A column that holds a neighbour's ions scatters from
scan to scan, and the fit's errors grow with it, so the profile test of the split (an excess of
6.5 standard deviations) misses such a column even where it follows another peak by a factor
of ten; on the public IP-RP GalNAc run the 6590.77 Da species' +TBA column peaks at 19.2 min,
with the main product, while the species' own base form peaks at 19.8 min. A form folded into the
species from a species of its own is not tested, nor is a form whose species has fewer than three
core scans. The species' flags name each trimmed form, the part taken out and its bands
("adduct form reading not following this species' elution, left out: +TBA, 78 % of it
(18.89-19.67 min, 20.05-20.30 min, 20.42-20.78 min)", the 6590.77 Da species above with
tributylamine fitted), and `form_trim` in `results.json` lists the trimmed columns. It needs
`deconvolution.quantify_frames` (on in every bundled method); without it the run's warnings
say that no form was tested.

Measured with and without the setting (the window-view v6 network, the bundled methods). The
setting changes no species on any set; it changes amounts only. Confidential sample 1 (11 runs,
92 reviewed rows): 66 rows found, 101 reports, 40 of them outside the table, as without; 32 of
417 tested forms trimmed; each species' share of its run against the reviewed share, median
difference 1.93 to 1.88 percentage points (2.01 to 1.99 with forms folded; rows of 5 % or more
4.76 to 4.77 and 4.27 to 4.25). The four public Orbitrap runs: the same species found and
reported; forms trimmed 12 of 178 and 13 of 116 on the IP-RPLC runs, 1 of 130 and 0 of 50 on
the IP-HILIC runs. The synthetic oligonucleotide presets (`oligo_iprp`, `oligo_iprp_centroid`,
`oligo_orbitrap`, `oligo_orbitrap_lowres`, `oligo_rda`, six runs each): the same scores; 10 of
992 forms trimmed, mostly of main species beside a designed impurity or conjugate
(`oligo_rda`); no matched species' amount relative to its main species moves by more than 5 %.
The 63 files of the spiked recall set in dev/next-version (three base runs, spikes at 0.01 to
2 %): the same species and the same spikes found; two of the spikes' linked forms change, one
towards its written amount (fitted over written 2.08 to 1.32, a +Na+K form at 0.5 %) and one
away from it (1.02 to 0.74, a +DIPEA form at 2 % of a spike eluting with the main product, 28 %
taken out of its late tail). With tributylamine fitted (`+TBA` in `adducts.include`) the
setting corrects the two false +TBA links in one base run's spiked files (fitted over written
6.36 to 1.06 at 0.2 % and 2.82 to 0.77 at 0.5 %), but two weak species of that base run that
tributylamine's forms remove stay unreported (6672.93 Da, 0.03 %, and 6979.79 Da, 0.013 %, which
without tributylamine is marked as the +2TEA form of another species). They are lost in the
region's decoding, before the per-scan fit, to species that peak in the same scan, so no bound
on elution can keep them (dev/next-version/detection_plan.md). Tributylamine is not in the
bundled list. The public peptide runs are not yet measured.

### Monoisotopic and average masses

Every species is reported with its average mass (`mass_average`) and, where the isotopes are
resolved and its monoisotopic peak is read reliably, its monoisotopic mass (`mass_mono`; otherwise
null, and `mass_mono_reason` says why), in `results.json`, `species.csv`, the report, the
provenance and the desktop application. The monoisotopic mass is IUPAC's: the molecule built from
the most abundant isotope of each element, which is the pattern's lowest peak for CHNOPS, the
halogens and most metals, but not for boron (11B), iron (56Fe), selenium (80Se) or platinum
(195Pt).

`deconvolution.mass_type` chooses which of the two is the primary `mass` (the one differences,
sorting and the report's first mass column use): `average` in every bundled method, or `mono`,
the monoisotopic mass where it is read and the average mass, flagged "monoisotopic mass not read,
average mass reported: <reason>", elsewhere. `auto`, which every method file saved before 0.1.3
says, is read as average, with a run warning. Any other value is refused where a method file
written by 0.1.3 is loaded (exit code 1), and read as average, with a warning, in a file written
before 0.1.3, which loads whatever it says, as 0.1.2 did.

A component is read where at least one of its charge states is resolved: its isotope spacing,
1.00336 / z, is at least `mono_min_spacing_fwhm` peak widths (FWHM) of the method's instrument
model (2.0 in the bundled methods: a tooth's window then holds 98 % of its peak; 1.5 in
`rda_iprp_neg_oligo`, which on the RDa's resolving power of 15 000 reads species to 10 kDa rather
than 7.5; `--mono-min-spacing-fwhm` sets it for a run). On a time-of-flight instrument that is a
mass limit, 1.00336 x resolution / k; on an Orbitrap the higher charge states of a mass are the
better resolved. The class pattern is fitted to the component's own isotope peaks at offsets of
up to three peaks either way, and the reading is refused, with its reason, where the pattern
cannot settle which peak is the monoisotopic one. `mass_mono_reason` (`results.json`,
`species.csv`) gives the reason as a sentence, what the table's Meaning says; the code in the
first column is the provenance's (`mono.reading.decision`):

| Reason | Meaning |
| --- | --- |
| `unresolved`, `no_signal` | no resolved charge state; no signal of its own there |
| `share`, `weak` | the class's monoisotopic peak under 1 % of its tallest isotopologue (proteins from about 11 kDa, phosphorothioates from 12.5 kDa); under 5 noise sigmas |
| `resolution`, `incoherent` | its peaks are more than 1.4 times as wide as the model says; its signal is not on the isotope comb of its charge (a wrong charge, a resolving power the method overstates). Where the run's peaks as a whole are wider than that, no reading of the run stands and the run warns, naming `instrument.resolution` |
| `one_state` | one resolved charge state, and the monoisotopic peak is not among the tallest |
| `ambiguous`, `disagree` | the pattern fits a neighbouring peak almost as well; the charge states disagree |
| `offset`, `overlap` | it fits two or more peaks away (or one lower under the phosphorothioate classes, which no oligonucleotide is heavier in isotopes than); a stronger species' isotopes coincide with the peak |
| `absent`, `ratio`, `below`, `below2` | the peak holds too little or too much; the first two peaks are not in the class's ratio (two species a dalton apart); the peak below, or two or three below, holds signal (a halogen or selenium pattern the class does not describe) |
| `isotopologue`, `isotope_family` | below 3 kDa: the summed spectrum holds a peak one or two isotope steps of the elements (0.996-1.003 Da a step) below the monoisotopic one; another co-eluting species' reading lies one or two such steps away. The class (a CHNOPS average) does not describe a molecule with chlorine, bromine, much sulfur or a metal, and the fit reports its heavier (or lighter) isotopologues as species of their own; their readings are refused, and the molecule's own too unless its partner carries less than 0.4 of its amount |
| `pieces_disagree`, `inconsistent` | the species' pieces put the peak on different isotopes; the reading contradicts the species' own average mass (heavier than it, or more than 1.2 Da off it less the class's offset) |

The mass is the monoisotopic peak's own centroid on the summed spectrum where it is a strong peak,
else the comb's position for it. A species combines the readings of its pieces (its components in
each region, and the pieces merged with it as the same molecule; not its adduct forms). Accuracy,
on synthetic runs with known compositions (comb, `mono_min_spacing_fwhm` 2.0, seeds no rule was
chosen on) and the public Orbitrap runs:

| | Monoisotopic mass read | Its error (median) | Average mass error (median) |
| --- | --- | --- | --- |
| peptides 0.6-8 kDa | 79-100 % of the species per mass bin | 0.02-1.0 ppm | 4.5-38 ppm |
| proteins | 70-80 % at 8-10 kDa, 14-44 % at 10-12.5 kDa, none above | under 0.6 ppm | 1-7 ppm |
| phosphorothioate oligonucleotides (Orbitrap, ToF 30 000) | 86-100 % at 2-6 kDa, 42-80 % at 6-10 kDa, 28-50 % at 10-12.5 kDa | 0.01-1.2 ppm | 2.7-16 ppm |
| the same on ToF 15 000 | as above to 7.5 kDa; 40-50 % at 8-10 kDa with 1.5 | 0.2-1.3 ppm | 3.7-14 ppm |
| a class that does not describe the molecule (phosphodiester DNA, siRNA under `ps_rna`) | 5-18 %, the rest refused | | 17-157 ppm |
| small molecules (`small_molecule_switching`'s settings, 55 compounds with halogens, sulfur, silicon, boron, lithium and metals) | CHNO, F, P, S (to S4), Si, I, one or two Cl, one Br, Li, B, Fe, Co, Mn, Ni, Cu, Ca and Mg read; three Cl or more, two Br or more, Br with Cl, Zn, Se, Pt and Gd refused | 0.05 ppm (95 % within 1.9 ppm) | |
| public IP-RPLC and IP-HILIC Orbitrap runs | the 19 species of known composition read | -0.2 to +3.8 ppm | |

No reading of a matched species lay a whole isotope off on these sets; on the small molecules'
(171 runs through the whole pipeline, comb and the bundled network, ToF 30 000 and Orbitrap 120
000, both polarities) none of the 404 readings of the species the impurity table lists lay off a
true ion's monoisotopic mass by an isotope step. Where the class does not describe the molecule
the average mass carries the class's composition error, and the monoisotopic mass, where read, is
often the better of the two (small peptides: under 1 ppm against 10-35 ppm). A halogen- or
metal-containing compound needs its own formula for both masses to be exact; patterns rising in
two-dalton steps are refused, not read.

## Reading the output

`species.csv` and the report's species table give, per species: mass (the method's primary mass,
`mass_type`), its monoisotopic mass where it is read (else a dash, and the reason: `species.csv`'s
`mass_mono_reason`, the report's footnote, the desktop application's tooltip), its average mass
(a column of its own where some primary mass is monoisotopic), difference from the main
species, retention time, area of its base form (`area`) and of every adduct form resolved with it
(`area_all_forms`), its merged amount (`area_merged`, "Area (merged)": the area the "% (all forms)"
is computed from, its forms counted in but those the guards leave out), percentage of the
deconvolved base-form signal ("% (base form)") and of the merged amounts ("% (all forms)", the
primary one marked, "Adduct forms: identified, merged on request" above), charge states
(`charges`: those measured as the species' own, by its isotope peaks where that test was made
and else by the decoder's envelope test, gaps kept, "2-3, 5"; the states the fit gave an amount
without that evidence are in `charges_unconfirmed`, with their share of the fitted amount in
`unconfirmed_charge_share`: another ion's signal may lie there, and the amount counts it;
`charge_check` says how the listing was decided, "Charge states: the isotope-peak test" above),
mass spread across charge states (a quality measure — a real species agrees to a few parts per
million), adduct fractions, and the modification that matches the mass difference. `species.csv`
and the report list the impurity table's species (those at or above `quant.impurity_floor_pct`,
adduct forms counted in their parents' rows); `results.json` lists every species with both masses.
Differences compare like with like: monoisotopic masses where both species report one as `mass`,
with the modifications' monoisotopic deltas, else average masses, with their average-mass deltas
(PS to PO is -16.07 Da on average masses, -15.98 Da monoisotopic), never one of each
(`delta_type` says which), within 0.15 Da or 15 ppm of the main species' mass, whichever is larger
(0.05 Da or 12 ppm for monoisotopic masses): the difference of two species of one run carries
little of its calibration error. A species whose charge states disagree is read less exactly, and
the tolerance of a difference of average masses grows to the two species' combined mass spread,
up to 40 ppm (a PS-to-PO impurity whose envelope overlaps its parent's at time-of-flight
resolving power can read a few tenths of a dalton off); a monoisotopic mass is read on the
isotope comb and keeps its own tolerance. Where several modifications
match, each is named, the closest first ("n+1 (A, PS) or n+1 (G)": a phosphorothioate A and a
phosphodiester G residue differ by 0.07 Da). Twice or three times a modification is read only for
those one molecule carries at several sites (oxidation and dioxidation, deamidation, nucleobase
deamination, PS to PO, PEG units, phosphorylation, sulfation, acetylation, formylation,
carbamylation, the glycan units, C-terminal lysine loss, disulfide reduction), within half the
tolerance; cyanoethyl, protecting groups, end groups, depurination and n-1 / n+1 residues are
read once. Adduct forms that were reported apart and belong to a co-eluting species are counted
with it and listed in its flags (above). Percentages compare base forms because which adduct
forms are resolved depends on the chromatographic region (`architecture.md`, section 5); where
the adduct load differs between species - heavy ion pairing with acetate, the main species at its
apex - they understate impurities by the ratio of the loads, which the adduct fractions of the
two species show.

`peaks_<signal>.csv` is a chromatographic peak table with retention time, boundaries, area,
height, width at half height, area percentage, tailing factor and the baseline code.

### What each file holds

`results.json` holds these keys, in this order (those in brackets only where they apply):

| Key | Holds |
| --- | --- |
| `run`, `method` | the run's and the method's names |
| `software` | `lcmsdeconv` (the version that processed the run), `method_written_by` (the version the method file names; null for a file written before 0.1.3 or a method made in code) and `settings`, the effective values of the settings 0.1.3 added, as the method, a command-line option or the desktop application set them: `mass_type`, `mono_min_spacing_fwhm`, `assume_polarity`, `identify_only`, `merge_adduct_forms`, `identify_read_off`, `mark_evidenced_only`, `harmonic_comb_test`, `split_isobaric_forms`, `isobaric_min_percent`, `uv_purity_scope`, `adduct_evidence_from_run`, `adduct_evidence_scope`, `coincident_by_evidence`, `unattributed_check`, `trim_untracked_forms`, and `window_trace` where the method sets an analysis window |
| [`alias_pairs`] | the number of name-alias pairs applied ("Name aliases" below) |
| `n_species`, `n_regions` | the counts of species and of regions deconvolved |
| `rt_window`, `lock_mass` | the analysis window (null: the whole run) and the lock-mass correction's record (null: none) |
| [`polarity`] | where scans carry no polarity tag: the scans by tag (`tagged`, `untagged`), the polarity they were read as (`untagged_read_as`), what stated it (`stated`: "option" or "method") and how they lie among the tagged scans (`structure`) ("Polarity" above) |
| `species` | every species: its masses (`mass`, `mass_type`, `mass_average`, `mass_mono`, `mass_mono_reason`), retention time, amounts, adduct fractions, charges (`charges`: the fitted amount per state; `charges_confirmed`: the states measured as its own envelopes; `charges_unconfirmed`: the other fitted states; `unconfirmed_charge_share`: their share of the fitted amount), score, mass spread, flags and annotations, `adduct_form_of` and `adduct_form` for a species identified as another's adduct form, and `isobaric_with` for one split from an adduct form |
| `impurities` | the impurity table's rows, as `species.csv` (below) |
| `adduct_forms` | the merge choice and what set it (`merged`, `set_by`), the primary amounts' `basis`, the identify-only states the run used and every adduct form identified (`forms`; "Adduct forms: identified, merged on request" above) |
| [`adduct_profile_checks`], [`noise`], [`isobaric_split`] | where the method splits species isobaric with an adduct form: the profile tests whose outcome is not "below" and the ladder steps, the run's noise the tests read, and the split's record (`isobaric_split` also where an option turned it off; "Species isobaric with an adduct form" above) |
| [`uv_blank`] | where a blank was given: whether its UV trace was subtracted and why not ("UV blank" above) |
| [`charge_check`] | where the test of charge states ran: the species tested (`tested`; `tested_by_envelopes` of them by their envelopes) and not tested, the states confirmed, not confirmed and not testable, the species flagged `atypical_envelope` and the tolerance ("Charge states: the isotope-peak test" above); each species carries its own record in `species[].charge_check` |
| [`no_second_charge_state`] | where `deconvolution.second_charge_state_flag` is on: how many species have fewer than two confirmed charge states (flag `no_second_charge_state`), their share of the base-form signal (`share_percent`) and the mass below which none is flagged |
| [`adduct_evidence_run`] | where `adducts.evidence_from_run` is on: the adduct types the run shows, by polarity ("+", "-"), which every region fits ("Adduct evidence across the run" above) |
| [`unattributed_adduct_signal`] | where `adducts.unattributed_check` is on: one record per species and adduct type with signal no reported species accounts for (`id`, `mass`, `rt_apex`, `adduct`, `adduct_mass`, `share` of the base form, `states` [{`z`, `mz`, `share`, `r`}]) |
| [`form_trim`] | where `linking.trim_untracked_forms` is on: `n_tested` (adduct columns tested), `n_trimmed` and one record per trimmed column (`species` id, `mass`, `form`, `share` of the base form on the species' core, `amount_before`, `amount_removed`, `bands` [{`start`, `end`, `amount`}]) |
| `review` | the stages after processing: `status` "not reviewed" and each stage (`software` "done", `model`, `human`); "Review after processing" below |
| `purity` | the purity signal, its main peak, its rows (with a UV purity scope: `counted`, `counted_in`, `excluded`, `area_pct_all`, `ms_relative_response`, `ion_excess_z`, `same_species_as`), the `scope` (the readings and the delay) and the MS purity (`ms`: both percents and the primary `basis`) |
| `potency`, `saturation` | the potency and the saturation checks |
| `peak_tables` | every integrated signal's peaks |
| `warnings`, `timings` | the run's warnings and the time each step took |

`species.csv` writes the impurity table's rows with these columns, in this order: `id`, `name`,
`mass`, `delta_vs_main`, `rt`, `area`, `area_all_forms`, `percent`, `annotation`, `charges`,
`mass_spread_ppm`, `adducts`, `flags` (the columns of 0.1.2, in their places); then both masses,
`mass_type`, `mass_average`, `mass_mono`, `mass_mono_reason`, `delta_type`; then both amounts and
the forms counted in each, `area_merged`, `percent_base`, `percent_merged`, `n_adduct_forms`,
`n_forms_kept_out`, and `amount_basis` (which of the two `percent` is: "base form" or "all
forms"); then `charges_unconfirmed`, `unconfirmed_charge_share` (the fitted charge states
that `charges` does not list, and their share of the fitted amount) and `charge_check` (how the
listing was decided: "isotope peaks, reference z = 5", with a note where the reference envelope
is not typical, or "not tested: ..." with the reason); and last, where the run split a species from an adduct form, `isobaric_with` ("+TPAO form
of species 3"), `isobaric_form_amount_before` and `isobaric_form_amount_after`.

`adduct_forms.csv` (where the run identified any adduct form) writes one row per form: `parent_id`,
`parent_mass`, `form_id`, `adduct`, `mass`, `mass_mono`, `rt`, `how`, `amount`, `amount_base`,
`share_of_parent`, `percent_merged`, `kept_out`, `read_off`, `flags`.

Merging the adduct forms (`--merge-adduct-forms`, or the desktop application's box) changes only
which percent is primary: `percent` and `amount_basis` in `species.csv`; in `results.json` also
each row's `percent`, the merge record (`adduct_forms.merged`, `set_by`, `basis`),
`software.settings.merge_adduct_forms`, the MS purity's `main_percent` and `basis`, and the
warning that the forms are listed unmerged. Species, masses, amounts and flags stay as they are.

## Provenance

Every reported mass can be traced to the retention-time range, the scans and the m/z signals it
was read from:

```bash
lcmsdeconv process run.mzML -m rplc_pos_protein -o results/ --provenance
```

```python
result = process_run(run, method, provenance=True)       # result.provenance
write_outputs(result, "results/")                         # lcmsdeconv.io.results
```

Beside the usual outputs this writes `provenance.json`, `provenance.html` (an index of the
species: mass, RT range, regions, charge states, pieces, each linked to its figure) and one
evidence figure per species under `evidence/` (`species-<id>-<mass>.png`, the 300 largest
species by base-form amount; `provenance.json` says which were drawn).
`write_outputs(..., provenance=False)` leaves them out, `True` requires them; by default they are
written where the result holds provenance. Without `--provenance` (in Python, without
`provenance=True`) nothing is collected or written for it; with it, every other output is the
same, byte for byte, apart from the processing time in `results.json` (`timings.total_s`) and in
`report.html`.

`provenance.json` names the `results.json` it was written with by its SHA-256 (`results.sha256`,
shown in `provenance.html` too). A folder written to again without `--provenance` keeps the
provenance files of the earlier run, which then describe other results: check that the hash is
that of the `results.json` beside them (`sha256sum results.json`, `Get-FileHash results.json` in
PowerShell). Writing the provenance again removes the evidence figures it does not draw.

**What is recorded, and where it comes from.** A run is split into regions around the peaks of
its total ion current; each region's scans are summed, and the summed spectrum is deconvolved on
the ln(m/z) grid: the charge estimator assigns charges bin by bin, the votes give candidate
masses, and each candidate's isotope-envelope templates (one per charge state and adduct form)
are fitted by weighted non-negative least squares, giving *components*. After the fit, what a
stronger component explains is dropped: multimers of it, its ions read at other charges,
envelopes its columns already hold, adduct columns that coincide with its adduct ladder. Each
component is then quantified in every scan of the region (the trace), and a species is a
component's trace linked across the scans. Species found in pieces are then joined: an adduct
form reported apart is folded into its parent, readings of one mass whose traces touch as one
elution band are joined (a neighbouring region's piece of the band, or a reading of the same
region that linking kept apart at a gap in its trace), a piece a region boundary cut off is
joined where its isotopes say it is the same molecule, and the main species' later elutions
(and, in polarity-switching runs, the other polarity's reading) are named in its flags without
being counted. `provenance.json` follows that chain backwards:

- per region: its retention-time span, its scans (number and IDs), whether its start or end is a
  boundary it shares with a neighbour, and its deconvolution (number of components and fit
  passes, compound class, the adducts it evidenced, noise level, the share of its signal the fit
  left, the grid, and what was dropped after the fit: each component or adduct column with its
  step, its fitted columns and the stronger components it was attributed to);
- per species: id, mass, mass type, its average and monoisotopic masses (or the reason there is
  no monoisotopic mass), polarity, apex and charges (as `results.json` gives them, each marked
  `confirmed` or not), its
  monoisotopic reading (`mono`: the reading combined from its pieces', each piece's with its weight
  and polarity, and the teeth its strongest piece's reading was decided on), its retention range, the region(s) it came from (each with the species' pieces from it and
  whether any of them is counted), its *pieces* (each as linked in its region: region, the id it
  was linked with, its mass, amount and charges then, and whether it is counted in the species'
  amount), the *merge steps* that joined them (in the order taken, with what each joined), which
  piece the reported mass is from and how that mass was obtained, and its trace per scan (scan
  ID, RT, intensity, and each adduct form's part);
- per component of a piece (the component of the region-summed spectrum it was read from): its
  id and the fit pass that found it (`pass`; the two name it), its mass, the shift of its
  isotope templates (`template_shift`, ln mass; the templates sit at `template_mass` = mass ×
  exp(shift)), whether its own isotope comb placed them (`comb_placed`; the mass is then their
  position where that lies within half an isotope spacing of the mass measured, which stands
  otherwise: `template_mass` shows where they sit), its score, the spread of its charge states'
  masses, its fitted intensity, its monoisotopic reading (`mono`: the decision, the mass or the
  mass a refused reading named, and the measures it was decided on), and, for a component the
  region's fit merged from parts, where each part's templates sit (`fitted_parts`, below);
- per charge state z of a component: the theoretical m/z of its envelope (centroid, and
  `mz_mono`: where the class pattern's monoisotopic peak would sit at the reported average mass,
  not measured, given where that peak holds at least 1 % of the tallest isotopologue; and
  `mz_mono_read`: the monoisotopic peak the component's reading names), whether the
  instrument resolves its isotopes, the envelope's m/z window (`window_mz`, the span of the grid
  bins holding 99.5 % of the area of its base-form template as fitted, a merged component's
  parts' added up; the fit of the summed spectrum read the template's whole support,
  `support_mz`), what the region's scans measured in that window, the
  fitted intensity of its base-form template and of all its forms, its share of the component,
  and on the grid, summed over the window's bins: the signal, the fitted templates of every
  reported component and of this one, the signal they leave unexplained and how far they
  overshoot it, what the fit itself left there, and the templates of what was dropped after the
  fit;
- per adduct-form column (z, adduct state) with a fitted intensity: the same window record;
- the charge estimator: `comb` (with whether it reads isotope spacing), or the network's file
  name and SHA-256 (with its backend and view); and per charge state, the estimator's reading
  on the envelope's bins above the vote threshold, weighted by their signal: the probability of
  the assigned charge (`p_assigned`), the share of signal on bins whose first choice it is
  (`top1_share`) and the strongest other charge (`alternative`). The decoder keeps each bin's
  two most likely charges only, so a charge that is neither counts 0: a low `p_assigned` says the
  estimator did not read that charge there (a charge state the envelope search added beyond the
  voted ones, say). For the comb the values are its evidence shares, not probabilities;
- run-level: the region list, the lock-mass correction and the analysis window (as
  `results.json` gives them), the instrument model, the SHA-256 of `results.json`, and what each
  merge step and each drop step means.

**Units.** Masses in Da (`mass` is the method's primary mass, `mass_type`: the average mass unless
it says mono; `mass_average` and `mass_mono` are the two kinds), times in minutes. Every
m/z is read on the scans as they were analysed: where the method corrects the lock mass, after
the correction (`units.mz` then says so), and the m/z the file holds is m/z / (1 +
`lock_mass.applied_ppm` × 1e-6). `observed` adds up the region's scans' own points in the
window, all scans together: the instrument's counts (`sum`), the number of those points
(`points`) and of the scans with signal there (`scans`), and their intensity-weighted mean m/z
(`centroid_mz`, and the neutral mass it implies, `centroid_mass`); `max` is the tallest point of
their sum, the
region-summed spectrum (which, for profile scans each on an m/z axis of its own, reads every scan
on the union of their points). `observed` and `centroid_mass` hold every signal in the window, a
neighbour's or an adduct form's envelope as well as the species': `grid.component_model` against
`grid.model` gives the species' own share of it. The fit reads the summed spectrum resampled on
the ln(m/z) grid (intensity integrated over each bin and divided by its width); `fitted`, `grid`
and a component's `intensity` are in those units (a template's area on the grid), which differ
from the points' by the points' spacing. Compare them with each other, not with `observed`.

In `grid`, `model` adds up the fitted templates of every component the region reports
(`component_model`: this component's); `unexplained` sums, bin by bin, the signal above them and
`overshoot` what they put above the signal (`unexplained` − `overshoot` = `observed` − `model`).
`fit_residual` is what the fit itself left in the window: its residual once every pass had
subtracted its components, clipped at zero after each as the fit clips it, before the steps that
drop components after the fit. Where a dropped component explained the signal, it stays in
`unexplained` but not in `fit_residual`, and `dropped_model` holds the dropped templates; a
region's `deconvolution.residual_fraction` is the fit's residual over the grid bins holding
signal (above ten noise levels), as a share of their signal. Every template is read where the
fit placed and subtracted it, so `model` and `dropped_model` add up to what the fit subtracted.

**Components merged by the fit.** Within a fit pass, components found at almost one mass
(duplicate candidates, within the larger of 150 ppm and 0.4 Da) are merged into the strongest,
and a weaker component one, two or three adduct masses above a stronger one (within 0.5 Da) into
it as its adduct form; the merged component reports the parts' columns added up. The fit had subtracted each part's templates where the
part's own fit placed them, which can lie a dalton or more apart: `fitted_parts` lists each
part, its template mass and its columns (`adduct`: the merged component's column it is counted
in; `template_adduct`: the adduct state its own template carries; `fitted`), and the windows, the
`grid` sums and the figures read each part's templates where they sit. It is null for a
component fitted as one, whose templates all sit at `template_mass`. A component dropped after
the fit (`dropped[]`) says the same of itself.

**Naming a component.** A fit pass numbers its components on from the number the earlier
passes kept, after the merges, so an id can recur in a region: the fit pass and the id name a
component (`pass` and `id` of its record, of `dropped[]` and of `attributed_to[]`), and
`mass_from.how` gives both ("component 17 (fit pass 1) of region 19's summed spectrum").

**Schema** (`schema` "lcmsdeconv.provenance", `version` 1):

| Key | Contents |
| --- | --- |
| `schema`, `version`, `lcmsdeconv` | what the file is, the version of its layout, the version that wrote it |
| `run`, `method`, `alias_pairs` | as `results.json` |
| `results` | `file` ("results.json"), `sha256`: the `results.json` it was written with |
| `units`, `merge_steps`, `drop_steps` | what the numbers are in; what each merge step and each drop step name means |
| `estimator` | `{"kind": "comb", "z_max", "isotope_charges"}` or `{"kind": "network", "backend", "file", "sha256", "view", "isotope_channels", "z_max"}` |
| `instrument`, `rt_window`, `lock_mass` | the method's instrument model; the analysis window and the lock-mass correction as `results.json` gives them |
| `polarity` | where the run has scans without a polarity tag: as `results.json` gives it ("Polarity" above) |
| `regions[]` | `id`, `polarity`, `start`, `end`, `scans` {`n`, `ids`, `rt`: first and last}, `shared_boundaries` {`start`, `end`}, `found_by` (`trace`: a peak of the method's trace; `mass traces`: `regions.mass_traces`; `fixed`: fixed windows), `species` (ids of the reported species with a counted piece from it), `deconvolution` {`engine`, `components`, `passes`, `compound_class`, `adducts`, `noise_sigma`, `residual_fraction`, `dropped[]`, `grid`} |
| `dropped[]` | `step` (`multimer`, `harmonic_reading`, `shared_evidence`, `coincident_adducts`), `id`, `pass`, `mass`, `template_mass`, `component_dropped` (false: adduct columns taken from a component the region reports), `attributed_to` [{`id`, `pass`, `mass`}] (the stronger components, the largest share first; empty for a harmonic reading judged without a stronger partner, by the isotope combs of lighter species), `columns` [{`z`, `adduct`, `fitted`}], `fitted_parts` (as a component's, for the columns dropped) |
| `figures` | `directory`, `max`, `drawn`, `species`, `rule` |
| `timings` | `collect_s` (while processing), `figures_s` (drawing the figures and making the records, before the two files are written) |
| `species[]` | in `results.json`'s order: `id`, `name`, `mass`, `mass_type`, `mass_average`, `mass_mono`, `mass_mono_reason`, `mono` {`reading`, `pieces` (each with `weight`, `polarity`), `teeth` [{`tooth`, `mass`, `area`, `predicted`, `offset`}]}, `polarity`, `compound_class`, `rt_apex`, `rt_range` (its trace's first and last scan), `rt_signal` (first and last scan above zero), `amount` {`base`, `all_forms`, `max`}, `adduct_fractions`, `charges` [{`z`, `share`, `value`}], `adduct_form_of`, `adduct_form`, `form_match`, `kept_out`, `flags`, `annotations`, `regions` [{`id`, `polarity`, `start`, `end`, `scans` (their number), `first_scan`, `last_scan`, `shared_boundaries`, `pieces` (the species' pieces from it), `counted`}], `mass_from` {`piece`, `how`}, `pieces[]`, `merges[]`, `eic` {`per_scan`, `scan_ids`, `rt`, `intensity`, `forms`}, `figure` (its path, or null) |
| `pieces[]` | the species' own first: `region`, `species_id`, `mass`, `rt_apex`, `rt_range`, `scans`, `amount` {`base`, `all_forms`}, `charges` [{`z`, `value`}], `counted`, `joined_by` (null for its own), `evidence` |
| `evidence` | `kind` `"grid_components"`: `mass_rule`, `components[]` {`id`, `mass`, `mass_type`, `mono`, `template_shift`, `template_mass`, `comb_placed`, `score`, `mass_spread_ppm`, `compound_class`, `intensity`, `pass`, `flags`, `fitted_parts`, `charge_states[]`, `adduct_columns[]`} |
| `fitted_parts` | null for a component fitted as one; for one the fit merged from parts, each part: `template_mass`, `columns` [{`z`, `adduct`, `template_adduct`, `fitted`}] |
| `charge_states[]` | `z`, `mz_centroid`, `mz_mono`, `mz_mono_read`, `isotopes_resolved`, `fitted`, `fitted_all_forms`, `share`, `window_mz` [low, high], `support_mz` [low, high], `observed` {`points`, `sum`, `max`, `scans`, `centroid_mz`}, `centroid_mass`, `grid` {`bins` [first, last], `observed`, `model`, `component_model`, `unexplained`, `overshoot`, `fit_residual`, `dropped_model`}, `charge_map` {`pass`, `bins`, `p_assigned`, `top1_share`, `alternative` {`z`, `p`}} |
| `adduct_columns[]` | `z`, `adduct`, `fitted`, `mz_centroid`, `window_mz`, `support_mz`, `observed`, `centroid_mass`, `grid` |
| `merges[]` | `step` (`adduct_fold`, `adjacent_pieces`, `boundary_piece`, `set_aside`, `other_polarity`), `kept_piece` (the kept species' own piece), `joined_pieces` (the pieces the step brought in: the joined species' own first, then those it had joined before, each also under the step that joined it), `joined` {`species_id`, `mass`, `rt_apex`, `amount`} (as it was when joined), `counted`; `adduct_state`, `delta`, `tolerance_da`, `read_apart`, `read_off`, `ambiguous` (a fold: the state, the difference matched, its tolerance, whether it was an identify-only state's, a form read one isotope off, why the state is ambiguous), `boundary_rt` and `mass_from_piece` (a boundary piece) |
| `form_match`, `kept_out` (per species) | how the marking identified it as a form {`parent`, `state`, `delta`, `tolerance_da`, `read_apart`, `read_off`, `ambiguous`}, or null; the forms its merged amount leaves out, {"<how> <adduct>[ <id>]": "contested: ..." or "ambiguous: ..."} |
| `adduct_forms` | `merged`, `set_by`, `identify_only_active`: as `results.json` gives them |

A reader should check `version`, and `evidence.kind`: a decoder that reports whole regions rather
than grid components (a maximum-entropy engine, say) describes its species with
`"region_report"` and fields of its own, and names itself in the region's
`deconvolution.engine`. The pieces' amounts are as they were linked: a joined species counts a
scan two pieces share once (the larger reading), and pieces that are not `counted` add nothing,
so they need not add up to the species' amount; their charges do: a species' charges
(`results.json`'s) are those of its counted pieces added up. A piece joined as a reading of the
same region can be a reading of the very component another piece holds, whose record its
`evidence` then repeats. A method that quantifies the summed spectra only
(`deconvolution.quantify_frames: false`) reads each species once per region, at the mean time of
the region's scans: its trace's points have no scan ID (`eic.per_scan` false).

**Reading a figure.** The title names the run, the species (id, name, mass) and its mass type,
polarity, apex, charge range and number of pieces. The top panel is the summed spectrum of the
region the reported mass comes from (grey, as the fit reads it, on the grid; in a polarity-switching
run, whose region ids restart in each polarity, the id carries its + or -), over the m/z span of the
species' charge states: each charge state's window is shaded, and numbered with its z along the top
where the number has room. The species' fitted templates (all its forms) are blue, each where the
fit placed it (for a component the fit merged from parts, the legend says how many); those of its
other pieces counted from the same region (an adduct form folded in, a reading joined; the legend
numbers them) purple, their windows shaded and numbered in purple; the other components' orange. A
window where grey stands well above blue, purple and orange holds signal no fitted component
explains. The middle row shows the strongest charge states close up (up to four), titled, as shares
of the window's signal on the grid, with what the fit left there (fit residual), the signal the
reported templates leave unexplained and how far they overshoot it, and what the templates fitted
and then dropped hold there (from 1 %; they are drawn red, dotted); the orange dashes are every
reported component's templates added up. The bottom panel is the species' trace over the scans
(black, a dot per scan; blue, the base form where adduct forms were resolved), its regions shaded
with their bounds dotted, its apex red, and, for a species joined from pieces, each piece's trace as
it was linked, labelled with the id it was linked as, its region, mass, apex and how it was joined
(dash-dot: not counted); of a species of more than seven pieces the first six are so labelled and
the others drawn grey under one entry (`provenance.json` lists them all). The figure's title, the
only text it draws that holds names (the run's and the species'), is also kept as text in the PNG
file, where the leak check of name aliases reads it.

**Cost.** Collecting the provenance (per region, the templates of every fitted column added up once
and the windows measured, each window over all the region's scans' points at once; each region's
grid view and fitted models are then kept, in single precision, until the species are final, for
their figures) took from 0.06 s to about 1 s per run on the runs measured: 0.3 s on the Thermo runs
of the validation, 1.0 s on the synthetic oligonucleotide preset (`lcmsdeconv synth --preset oligo`:
3,003 charge states and adduct columns, rich in adduct forms and in components its fit merged from
parts); drawing the figures takes about 0.2 s each, so 300 of them about a minute. On the IP-RPLC NC
run of the validation (Thermo, 692 scans, 31 regions, comb estimator) `process` took 46 s with
`--provenance` against 27 s without (101 species: 0.3 s collecting, 20 s drawing), and its peak
memory rose from 324 to 351 MB: a region's scans, summed spectrum, the fit's residual and the
estimator's output are kept only while the region is processed. `provenance.json` holds every charge
state and adduct column of every component and every species' trace: about 2-2.7 kB per charge state
or adduct column recorded (0.6 MB for the 234 of a synthetic run of 7 species, 2.5 MB for the 1,000
of the NC run's 101, 7.4 MB for the 3,003 of the oligonucleotide preset); a figure is about 90-190
kB.

**Name aliases.** The run's, its traces' and the method's names in the provenance files come
aliased with the run and the method (`--alias`, `process_run(..., aliases=...)`), and so do the
scan IDs. The network's file name, taken from the command line or the method, is aliased by
`process`, and by `process_run(..., aliases=...)`; for a run and a method aliased already,
processed without `aliases=`, pass the pairs to `write_outputs(..., aliases=...)` (or
`write_provenance`, or call `result.provenance.alias_texts(aliases)`), or the file name stays as
given. `process`'s check of its outputs covers `provenance.json` and `provenance.html` by their
text and the figures by their names and the title each holds as text (what they draw comes from
the aliased names). A figure an earlier run drew shows that run's names: the check finds the
OLD in its title, among what else `--out` holds.

## Review after processing

The software's output is meant as the first of three stages: it lists and marks (the charge
states it could not confirm, `atypical_envelope`, the other flags); a model that can read figures
then goes over each species' evidence figure and record; an analyst re-checks, and what is
confirmed makes the confirmation report. Only the first stage exists. `lcmsdeconv.review` fixes
the interface of the others so that they can be built without changing what processing writes:

```python
from lcmsdeconv.review import review_items

for item in review_items(result, "results/"):   # strongest species first
    print(item.species_id, item.charges_listed, item.charges_unconfirmed, item.flags, item.figure)
```

`review_items` gives per species its masses and time, the listed and unlisted charge states, the
isotope-peak test's record, its flags and, where the run was processed with `--provenance`, its
evidence figure. A reviewer is anything with a `stage` ("model" or "human") and a
`review(items, outdir)` method returning `ReviewDecision`s (a verdict per species and per charge
state: "confirmed", "rejected" or "uncertain", with a comment). `ModelReviewer`,
`apply_decisions` and `confirmation_report` are placeholders that raise NotImplementedError, and
`results.json` records `review.status` as "not reviewed".

## Saturation warnings

Two independent checks run on every processed file:

- **Detector saturation** — flat-topped MS frames clipped at a common ceiling. Intensities and
  isotope ratios in those frames are unreliable.
- **Ionisation saturation** — the MS response falls at a peak's apex relative to its own flanks
  when compared with the UV trace. The column is delivering more analyte than the source can
  ionise, so the MS area under-reports the amount while the UV area does not.

Both name the affected peaks in the report. Quantify flagged peaks from UV, or dilute and
re-inject.

## Name aliases

Run files, traces and methods are often named after a project number that must not leave the lab.
A pair OLD=NEW makes lcmsdeconv show NEW wherever such a name holds OLD, in everything it writes
and prints, while the files keep their names on disk:

```bash
lcmsdeconv process LC-123456-S.mzMLb -m rplc_pos_protein -o results/ --alias 123456=保密项目1
lcmsdeconv process run.mzML -o results/ --alias-file aliases.txt
LCMSDECONV_ALIAS_FILE=~/aliases.txt lcmsdeconv gui
```

**Giving pairs.** `--alias OLD=NEW` and `--alias-file FILE` (both repeatable) are taken by
`process`, `gui`, `report`, `evaluate` and `synth`, and the environment variable
`LCMSDECONV_ALIAS_FILE` names a file every one of them reads, as does the desktop application
however it is started. Its value may be in double quotes, as Windows' "Copy as path" gives a path,
and may start with `~` or hold environment variables (`%USERPROFILE%` on Windows, which sets no
`HOME`; `$HOME` elsewhere); give an absolute path, as a relative one is read from whatever folder
lcmsdeconv starts in (an error then shows the folder it was looked for in). A variable named
`LCMSDECONV_ALIAS_FILE` with a space after the name, as cmd's `set LCMSDECONV_ALIAS_FILE = ...`
makes, stops the command with an error. The pairs
of `LCMSDECONV_ALIAS_FILE` come first, then those of each `--alias-file` in turn, then each
`--alias`; a later pair for one OLD replaces an earlier one. No pair is built into lcmsdeconv, and
no output records an OLD or a pair: `results.json` records only how many pairs were in effect
(`alias_pairs`, absent without any). To see that pairs are in effect, `process` prints `name
aliases: 2 pairs` first (unless `--quiet`), and the desktop application shows the same in its
status bar; neither shows anything without pairs. An alias file holding no pair (only comments,
say) aliases nothing, and a warning says so (in a dialog in the desktop application). Keep the
alias file itself where the outputs do not go. `train`, `export-onnx` and `methods` handle no run,
trace or method names: they take no pairs, ignore `LCMSDECONV_ALIAS_FILE` and print their paths as
given.

**The file.** UTF-8 (a byte order mark is accepted, and one between pairs or comments within a
line starts a pair there, as where two files were joined with `cat` or cmd's `copy a.txt+b.txt`,
and so are end-of-file marks, Ctrl-Z, at its end, as `copy` adds), LF, CRLF or CR line ends, one
pair per line:

```text
# project numbers: OLD=NEW
123456=保密项目1
PRJ-7 = Project seven
```

Each line is split at its first `=` (so NEW may hold `=`, OLD cannot), and the whitespace around OLD
and NEW is stripped. Notepad puts no line end after the last line: press Enter at its end before
you join the file to another or add a line to it otherwise, or the next pair lands on that line,
in the NEW of its pair, which then shows the next OLD wherever the first OLD is. A NEW holding `=`
is therefore warned of (`WARNING: alias file aliases.txt, line 3: NEW holds '=': where the line
holds two pairs ...`), and `process` prints the number of pairs in effect, which should be that of
the pairs in your files. Blank lines and lines whose first non-blank character is `#` are skipped
(an OLD starting with `#` is given with `--alias`); there are no comments at the end of a line. A
file that is missing or cannot be read, is not UTF-8 (a file saved as UTF-16 or in an ANSI code
page included: the error says how to save it as UTF-8; for lines added to a UTF-8 file in another
encoding, it says to type the pairs into a new file), or has a line without `=` (the error names a
full-width `＝` typed with an input method), with an empty OLD or NEW, with an invisible or control
character in OLD (a zero-width space or direction mark pasted with the number, a tab, NUL), with
U+FFFD in OLD or NEW (which an editor puts for a character it could not read), or with a
full-width or compatibility character in OLD (`１２３４５６` typed with an input method in
full-width mode, a no-break or ideographic space pasted from a document, a Roman numeral, a radical
pasted from a PDF file for the Chinese character it looks like) stops the command with an error
naming the file and the line, never quoting the line, which holds the text being hidden; the
desktop application shows the error in a dialog and does not start, as it may run without a
console. Such an OLD would not match the plain characters names are written in (where the names
hold such a character themselves, give an OLD without it). A NEW may hold format characters
(Persian's zero-width non-joiner, an emoji's zero-width joiner, a soft hyphen), but no control
character, line break or byte order mark. The errors read `Error: alias file aliases.txt, line 3: no '='
(expected OLD=NEW)`, `Error: alias file aliases.txt, line 2: OLD holds U+200B, an invisible or
control character` or `Error: alias file aliases.txt, line 1: OLD holds U+FF11, a full-width or
compatibility form of a character, which does not match the plain one: type it half-width (the
input method in English or half-width mode)`. The `--alias` pairs are checked the same way
(`Error: --alias #1: ...`). The file's path in such an error is shown with the pairs read before
it and those of `--alias`.

**Matching.** Case-sensitive, with the pairs and the names compared in Unicode's composed form
(NFC). At each position the longest OLD wins, in a single pass, so a NEW is never matched again. An
OLD that begins with a digit does not match where a digit comes right before it, and one that ends
with a digit does not match where a digit comes right after it: 123456 matches in `LC-123456-S`,
`LC123456`, `123456_2` and `123456.2`, but not in `1234567` or `0123456`.

**Where they apply.** To every name, path and text lcmsdeconv takes from the run, the method or the
command line and then writes or prints: the run's name and source path; the traces' names (the
UV trace of `--uv-csv` too), units and metadata; the run's metadata strings (Waters function
information, source files, instrument text, the lock-mass record); the method's name and
description, `report.title`, `instrument.kind`, `quant.calibration.amount_unit` and `weighting`,
each integration setting's `area_unit`, and the names and text values of its timed events; the
input and output paths in the console messages; the warnings and errors printed (Python warnings,
log records, the traceback of an unexpected error). So the report's text, titles, tables and
plots, `results.json`'s keys and values, the CSV files' names, headers and cells, and the desktop
application's status bar, legends, tables (the integration events' too), dialogs and the reports
it exports all show NEW. The aliases are applied at the source, to the run as it is read and the
method as it is loaded, never to formatted output: an area of 1234560 or a mass of 123456.7 stays
as it is. Text that only exists as text, a warning or an error quoting a file's path, is aliased
as text; a number in such a message that equals an OLD in full (a count of 123456 scans) is
replaced with it. Where aliasing makes two names equal (two traces named `UV 123456` and
`UV 654321` with both numbers aliased to one NEW, or a trace named `UV 保密项目1` already), no data
is lost: the later ones get ` (2)`, ` (3)`, ... (the peak-table CSV files' names are made unique
besides, as always). The method's references to the run's traces (`acquisition.uv_channel`, a
`quant.purity_signal` naming a trace) are resolved against the run as read, so they name the same
trace as without the pairs (`UV 保密项目1 (2)`, say), and one naming no trace still names none:
the numbers are those of a run processed without pairs.

**What is not renamed.** The files and directories you name (the run, `--out`, `--uv-csv`, the
method file) keep their names on disk; lcmsdeconv only shows them aliased. The method's settings
(keywords, adduct names and formulas, numbers, the model's path) are left as they are; so is a
setting that takes keywords (`instrument.kind`, `weighting`, a timed event's name or switch) where
its value is one (`tof`, `1/x`, `baseline_now`, `on`) or would become one, and a timed event's value
that is a number. Outputs written without the pairs are not rewritten: `lcmsdeconv report DIR`
shows the report's path aliased and warns where the report still holds an OLD, and processing again
with the pairs writes it aliased. The operating system's own file dialogs in the desktop
application show your folders as they are.

**The leak check.** After `process` has written its outputs with pairs set, it reads every file it
wrote, its name relative to `--out` and its text (`results.json`'s strings decoded, the report's
text with its entities decoded and its embedded images left out), for each OLD. An occurrence that
is part of a number, with a digit, or a `.` or `,` and a digit, right before or after it
(`0.123456`, `123456.7`), is not counted. For each file holding any, it prints one warning on
stderr naming the file, each OLD in the name shown as `***`, and the count, never the text found
(`WARNING: report.html still holds 2 occurrences of an alias's OLD text`). It then checks what else
`--out` holds, at any depth (an earlier run's outputs, there or in a folder in it), which it does
not rewrite or delete: the name of every file and folder, and the text of those named as outputs
are (`results.json`, `species.csv`, `report.html`, `peaks_*.csv`, `provenance.json`,
`provenance.html`): `WARNING: run1/peaks_UV_***.csv, which this run did not write, holds 2
occurrences of an alias's OLD text` (at most 10,000 entries are looked at, and no text above 50 MB
is read). An evidence figure (`evidence/species-*.png`, written with `--provenance`) is checked by
its name and by the title it holds as text in the PNG file (the run's and the species' names, as
drawn; its pixels are not read), among the files written and the others alike: a figure an
earlier run drew without the pairs shows that run's names in its title, and is flagged. Give
`--out` a fresh folder, or delete such files (an earlier run's `evidence/` with its provenance
files), before handing it on. The check never fails the command. A NEW that holds its OLD outside
a number trips it.

**Chinese names in the plots.** A NEW in Chinese (`保密项目1`) is drawn in the report's plots
through the same CJK font fallback as any trace or species name in Chinese: Microsoft YaHei or
SimHei on Windows, PingFang SC or Hiragino Sans GB on macOS, Noto Sans CJK SC, Source Han Sans SC
or WenQuanYi Zen Hei on Linux, the first of them installed; for a run processed with pairs, Noto
Sans CJK's TC, HK, JP and KR faces, each of which holds simplified Chinese, are tried after those
(a run without pairs is drawn as before). A Linux machine with none of these draws each Chinese
character in the plots as an empty box (`UV □□□□1`), and matplotlib warns
`Glyph 20445 (\N{CJK UNIFIED IDEOGRAPH-4FDD}) missing from font(s) DejaVu Sans`; the report's text
is unaffected (the browser draws it with its own fonts). Install a CJK font (`sudo apt install
fonts-noto-cjk` or `fonts-wqy-zenhei` on Debian or Ubuntu, `sudo dnf install
google-noto-sans-cjk-fonts` on Fedora), delete matplotlib's font cache (`rm -rf
~/.cache/matplotlib`) so that it finds the new font, and process the run again. (matplotlib before
3.11 reads only the first face of a font collection, Noto Sans CJK JP in Debian's and Ubuntu's
`fonts-noto-cjk`; that face draws simplified Chinese too.)

**On Windows.** The commands below are for cmd or Windows PowerShell 5.1 (the PowerShell of
Windows 10 and 11), as noted; type or paste each one as a single line.

1. Make the alias file as UTF-8, at an absolute path outside the folders you hand on or
   synchronise. In PowerShell (`Set-Content` does not make a missing folder, hence `New-Item`):

   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\lcmsdeconv" | Out-Null
   Set-Content -Encoding UTF8 -Path "$env:USERPROFILE\lcmsdeconv\aliases.txt" -Value '123456=保密项目1'
   ```

   To add a pair later:

   ```powershell
   Add-Content -Encoding UTF8 -Path "$env:USERPROFILE\lcmsdeconv\aliases.txt" -Value '654321=保密项目2'
   ```

   Both end the line they write with a line end. In Notepad, use File > Save as (文件 > 另存为),
   make the folder with New folder (新建文件夹) where it is not there yet, and pick Encoding UTF-8
   (编码 UTF-8); Notepad puts no line end after the last line, so press Enter at its end before
   you add a pair in any other way. With file name extensions shown in
   Explorer, check that the file is not `aliases.txt.txt`. PowerShell's `>` and `Out-File`,
   `Set-Content` and `Add-Content` without `-Encoding UTF8`, and cmd's `echo ... >>` write UTF-16
   or code page 936: such a file is refused as a rule (one whose text also happens to be valid
   UTF-8 is read with its Chinese garbled: check the names `process` prints), and so is a UTF-8
   file a line was added to that way (type its pairs into a new file).
2. Set the variable for your account, which needs no administrator: in cmd,
   `setx LCMSDECONV_ALIAS_FILE "%USERPROFILE%\lcmsdeconv\aliases.txt"`; in PowerShell,
   `setx LCMSDECONV_ALIAS_FILE "$env:USERPROFILE\lcmsdeconv\aliases.txt"`. Or search the Start menu
   for 环境变量 (environment), open Edit environment variables for your account (编辑帐户的环境变量;
   `rundll32 sysdm.cpl,EditEnvironmentVariables` opens it too), and under User variables (用户变量)
   click New (新建): name `LCMSDECONV_ALIAS_FILE`, value the file's full path, without quotes. Not
   through Advanced system settings > Environment Variables (高级系统设置 > 环境变量): on a
   standard account it asks for an administrator's password and then edits that administrator's
   variables, not yours.
3. For every user of the computer, as an administrator (in a console opened with Run as
   administrator, 以管理员身份运行): make the folder (`mkdir C:\ProgramData\lcmsdeconv` in cmd,
   `New-Item -ItemType Directory -Force C:\ProgramData\lcmsdeconv` in PowerShell), save the file
   there as in step 1 (users can read it there), and set the variable for the computer with
   `setx /M LCMSDECONV_ALIAS_FILE "C:\ProgramData\lcmsdeconv\aliases.txt"` or under System
   Properties > Advanced > Environment Variables > System variables (系统属性 > 高级 > 环境变量 >
   系统变量). Give that path itself: `%USERPROFILE%` in an administrator's console is the
   administrator's folder, which other users cannot read. A user variable of the same name (set
   earlier without `/M`) takes precedence for that user: delete it, in Edit environment variables
   for your account.
4. Programs started afterwards from the Start menu, the taskbar or Explorer see the variable, and
   so does a console opened from there. A console or terminal opened from a program that was
   already running (an editor, an AI assistant, a terminal window opened earlier) does not:
   restart that program, or sign out and in. To use the variable at once in one console, set it
   there too, for that console and the programs started from it: in cmd,
   `set "LCMSDECONV_ALIAS_FILE=%USERPROFILE%\lcmsdeconv\aliases.txt"`; in PowerShell,
   `$env:LCMSDECONV_ALIAS_FILE = "$env:USERPROFILE\lcmsdeconv\aliases.txt"`. Check it with
   `echo %LCMSDECONV_ALIAS_FILE%` (cmd) or `$env:LCMSDECONV_ALIAS_FILE` (PowerShell). The desktop
   application reads the file when it starts: restart it after editing the file.
5. Check that the pairs are in effect: `process` prints `name aliases: 1 pair`, the number of
   pairs in your files, and paths showing NEW; `results.json` holds `alias_pairs`; the desktop
   application's status bar shows the same count.
6. In a batch file or a Windows PowerShell 5.1 script (`.ps1`), give a NEW in Chinese in the alias
   file, made in Notepad or with the commands of step 1 typed or pasted in a console, rather than
   in the script (`--alias`, `Set-Content -Value`): cmd and Windows PowerShell 5.1 read a script
   saved without a byte order mark in code page 936, which garbles it. Alternatively, save the
   `.ps1` as UTF-8 with BOM (Notepad's 带有 BOM 的 UTF-8).

**Python.** `lcmsdeconv.aliases.Aliases` holds the pairs (without any it changes nothing), and
`lcmsdeconv.io.results.write_outputs` writes what `process` writes:

```python
from lcmsdeconv.aliases import Aliases
from lcmsdeconv.core.method import Method
from lcmsdeconv.io.mzml import attach_uv_csv, read_mzml
from lcmsdeconv.io.results import write_outputs
from lcmsdeconv.process import process_run

aliases = Aliases.from_env() | Aliases.parse(["123456=保密项目1"])  # or .from_file(alias_path)
with aliases.console():  # warnings, log records and tracebacks printed aliased
    run = read_mzml(path)
    attach_uv_csv(run, uv_path)  # where the UV trace comes as a CSV file (--uv-csv)
    result = process_run(run, Method.load("rplc_pos_protein"), aliases=aliases)
    written = write_outputs(result, "results")  # results.json, species.csv, peaks_*.csv, report
print(aliases.apply("results/results.json"))
# the files written, then what else the folder holds (best a fresh one), as process checks them
for name, n in aliases.leaks(written, "results") + aliases.leaks_in("results", exclude=written):
    print(f"WARNING: {name} holds {n} occurrences of an alias's OLD text")
```

`Aliases.collect(files, pairs)` puts pairs together as the command line does (the file
`LCMSDECONV_ALIAS_FILE` names, then `files`, then `pairs`), `merged` or `|` combine two sets (the
later wins), `apply(text)` aliases a text, `leaks(files, folder)` and `leaks_in(folder, exclude)`
check files and what else a folder holds at any depth, and `alias_run(run)` and
`alias_method(method, run)` return aliased copies (the objects passed in are not changed), which
is what `process_run(..., aliases=...)` processes; it records the number of pairs in
`result.alias_pairs`. Give `alias_method` the run as read, before `alias_run`: it resolves the
method's trace references against it (without it, they are aliased as text, which names another
trace where aliasing made two trace names equal). Pass a run and a method aliased already to
`process_run` without `aliases=`: aliasing twice can differ from aliasing once. The network's file
name, which `process_run(..., provenance=True)` records, comes with neither: for such a run pass
the pairs to `write_outputs(..., aliases=aliases)` too, which applies them to the provenance's
texts only (or call `result.provenance.alias_texts(aliases)`); `process` does so itself.

Within `aliases.console()`, what Python prints as text is aliased. A warning is passed on, aliased,
to the warnings hook in effect, so `warnings.catch_warnings`, `pytest.warns` and
`logging.captureWarnings` still get it. A log record has its message, exception and stack text
and its other text fields (file, module, function and thread names, `extra` fields) aliased as it
is made and as a handler takes it; a record holding no OLD is left as it is. The traceback of an
exception no one catches, in any thread, an exception Python ignores (one raised in `__del__`, say)
and the message of `sys.exit("...")` are aliased too. An exception leaving the block is printed
aliased where nothing catches it, even after the block, and so is a group of such exceptions:
`sys.excepthook` and `threading.excepthook` keep a hook for this until it has printed every such
exception, for good where one is caught. Blocks open at once, nested or in other threads (one for
each worker of a pool, say), share the hooks, which apply the pairs of all of them and are put
back when the last block closes. Join a thread started within a block before the block ends: one
that fails after it is printed as Python prints it.

## Python

```python
from lcmsdeconv.core.method import Method
from lcmsdeconv.io.mzml import read_mzml
from lcmsdeconv.process import process_run

run = read_mzml("run.mzML")
result = process_run(run, Method.load("rplc_pos_protein"))

for s in result.species[:5]:
    print(f"{s.mass:10.2f} Da  RT {s.rt_apex:.2f}  {s.adduct_fractions()}")
```

`process_run(run, method, assume_polarity="negative")` states the polarity of the scans the file
gives no polarity tag (`positive`, `negative` or `cycle`; the method's `acquisition.assume_polarity`
otherwise). Where a scan's polarity is undetermined or does not fit the method,
`lcmsdeconv.core.polarity.PolarityError` (a `ValueError`) is raised before anything is processed;
its `tags` count the run's scans by tag, `remedies` lists the statements that let the method
process the run (`remedy` where there is one to offer), and `waters_function` names a Waters
function that holds the method's polarity. `run.polarity_tags()` counts the scans by tag
beforehand, and `lcmsdeconv.core.polarity.select_polarities` makes the decision without
processing. `read_text_spectrum(path, rt, polarity=None)` gives an untagged scan unless `polarity`
(+1 or -1) states it.

`process_run` takes the other run-level choices of the command line too:
`merge_adduct_forms=True` (or `False`; None, the default, follows the method's
`quant.merge_adduct_forms`), `split_isobaric_forms=False` (no split from adduct forms for this run)
and `uv_blank=` (a blank run's file, as `--uv-blank`). Without processing again,
`lcmsdeconv.process.set_primary_basis(result, merged)` makes the all-forms (or the base-form)
percents the primary ones and `set_split_view(result, as_forms)` shows the split species as part of
their parent's form (or as species again), as the desktop application's boxes do; then
`write_outputs(result, folder)` (`lcmsdeconv.io.results`) writes the files as `process` does.

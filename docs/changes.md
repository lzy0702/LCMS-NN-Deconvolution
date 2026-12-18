# Changes

## In development: the next version

In the source of this branch, not released: the version string is still 0.1.3. The numbers were
measured on a processor with the bundled methods; real runs with their analysis windows where
the method sets none.

- **Mobile-phase additives** (`deconvolution.adducts.additives`, `chem.additives`; the web page's
  settings doc, 「流动相添加剂」). A method names the ion-pairing amines, acids, fluoro-alcohols
  and salts its separation used (TEA, TPA, TBA, HA, DMBA, DEA, DIPEA, DBA, DBMA, DMCHA, DHMA;
  HFIP, HFMIP; formic, acetic, propionic, TFA, DFA, PFPA, HFBA, perchloric and phosphoric acid;
  TEAA, TEAB, HAA, TBAA and the ammonium salts), or one of its own as "NAME=FORMULA". Named,
  the mode's reagent adducts none of them gives are left out of the fit and theirs are added
  (the mode's cations stay; include and exclude apply after them), and each brings its impurity
  profile as identify-only states: a tertiary amine's N-oxide, a trialkylamine's dealkylated
  secondary amine (TEA: diethylamine, TPA: dipropylamine, TBA: dibutylamine) and for TPA the
  +177.16 Da unit's forms; a state of a fitted adduct's mass is left out. Isomeric reagents are
  adducts of their own (hexylamine and N,N-dimethylbutylamine are no longer other names of TEA,
  nor dibutylamine of DIPEA), so forms are labelled by the reagent named. results.json's
  `software.settings` records `additives` and `adducts_left_out` where a method names some; with
  none, the outputs are as before. The web page edits the list with a box per additive; its TIC
  background presets of additives the method does not use are listed last and left out of the
  suggestions (new presets: TPA, DMCHA, DHMA).
- **Comb v2, and versioned combs** (`deconv.comb_versions`; the web page's settings doc,
  「峰梳的版本与载入的网络」). Every comb version is kept as a frozen profile of settings, and the
  estimator keeps every branch a profile can ask for, so a result is reproduced with the version
  it was made with: `deconvolution.model: comb` (or empty) is the latest, `comb@v1` and
  `comb@v2` a given one, and natively the path of a profile file (`.json`; the package ships
  `lcmsdeconv/configs/comb/comb_v1.json` and `comb_v2.json`). results.json's
  `software.charge_reader` records what read the charges: the comb's version and all its
  settings, or the network's SHA-256 (its file name only in provenance.json, where an alias
  reaches it). v1 is the comb as it was (5 runs of the nine
  synthetic presets give the same species, matches and false reports as before, run for run).
  v2 reads the charge ladder up to 100 (still at most the method's upper charge; v1 stopped at
  60, and some 70 % of a synthetic 148 kDa ADC's signal is above it), reads more neighbouring
  charge states at high charge (z +/- 1 .. z/4, at most 10), and bridges the gaps between a
  coarsely sampled spectrum's points before it looks a neighbour up (a unit-resolution profile
  lands several grid bins apart). Over 5 runs: ADC main forms 4/12 -> 11/12 and precision
  0.25 -> 0.98 (the v6 comb-view network 0.95), mAb on a ToF 21/31 -> 27/31 and precision
  0.31 -> 0.46 (network 0.70), unit-resolution peptides 5/10 -> 10/10 (network 9/10), long RNA
  precision 0.34 -> 0.39; native mAb 0.66 -> 0.62 (10 harmonic reports over 5 runs, v1 3);
  proteins, Q-TOF peptides, oligonucleotides and polymers as before, the polymer series check
  unchanged. On the four real Thermo oligonucleotide runs of the bench, v2 finds what v1 finds
  (paper 20/20, SI 29/29, traced species 8/8; real envelopes read right 0.90, each column as
  v1's), reads 31 of the species at more charge states, mostly higher ones, and reports 61
  unconfirmed species (v1 59; the bar is 67): of the reports besides the targets, four come and
  two go in one run, two come in another, two trade places in a third. v2 is what `comb` now means.
- **The web page loads comb profile files and other charge networks.** The charge reader's
  list holds the comb's latest four versions; 「载入峰梳文件…」 loads an older or another
  profile (settings only, never code: a file of a later format or with settings this program
  does not know is refused, as is one that reuses a built-in version's name with other
  settings), 「保存峰梳文件」 saves the chosen version's file, and 「载入网络…」 loads a
  network's `.onnx` with its `.json` sidecar: the sidecar is checked (ladder, view, input
  channels for the view and isotope channels, z_max, window, grid step), the model must read
  `features` and give `charge_logits` and `apex_logit`, and it is run once on zeros of the
  sidecar's shape, its logits holding z_max + 1 classes, before it is offered under its file's
  name with its SHA-256. What was loaded lasts for the open page; a restarted engine loads it
  again.
- **Recipe v7 for the charge networks: low resolving power and polymer series**
  (`--recipe v7`, what `gpu_training` now trains; docs/training.md, "Recipe v7"). v6's spectra
  keep 78 % of the training; the rest are spectra at a resolving power of 1 000-5 000 (peptides
  with the isotope channels as the peptide method reads them, proteins and small molecules,
  oligonucleotides) and polymer series (`SynthConfig.polymer_prob`,
  `synth.polymer.sample_training_series`: PEG and its ethers, PPG, poloxamer, PLA, PCL,
  polyglycerol, polysorbates, carried by ammonium, protons, sodium or potassium; PLGA left out
  so that the polymer check keeps a series no network has seen). Earlier recipes' spectra and
  resume fingerprints are unchanged.
- **The web page reads charges with the comb or a v6 network** (`deconvolution.model`, shown
  in the settings as 「电荷读取（电荷网络模型）」, no longer an advanced setting). The build
  packs onnxruntime-web 1.31.1 (WebAssembly, one thread) and the GPU package's two v6 networks
  (`ladder_v6_window`, `ladder_v6_comb`, about 4.4 MB stored with onnxruntime) when it is given
  `--ort` and `--networks`; both are pinned by SHA-256 in `web/app/wheels.json`. A method naming
  a network is processed with it: the features, windows and votes are lcmsdeconv's own Python
  (`nn.infer.ChargePredictor.external`), the network runs in the Python worker's JavaScript and
  Python waits for it with JSPI (Chrome and Edge 137 or later; an older browser is told so and
  can go back to the comb). The comb stays the default. Natively, a method may name the same
  networks: `deconvolution.model: ladder_v6_comb` reads `lcmsdeconv/models/ladder_v6_comb.onnx`
  (with its `.json`), and a missing one is reported with where to copy it. On a synthetic
  protein run the page's species are the native program's with the same network (count and
  masses); the page's onnxruntime sums in another order, so the window view's logits differ in
  their last digits and a bin whose two likeliest charges nearly tie may swap them.
- **Antibodies and antibody-drug conjugates: a target of several chains, its glycoforms and the
  payload (DAR) distribution** (`chem.target`'s new `protein` kind, `chem.glycan_library`). The
  sample is given as chains (sequence N->C, how many copies of each, how many N-glycosylation
  sites each carries), a glycosylation state (glycosylated by a main glycoform, PNGase F
  deglycosylated with Asn->Asp, or no glycan), the glycoforms to list, and one payload - a
  formula, a mass, or a sample spec of its own, so the payload can be a small molecule, a
  peptide, an oligonucleotide or another protein - with its attachment (cysteine +H, lysine
  -H2O, none) and the highest payload count to list. The glycoform library holds 18 entries
  (G0F, G1F, G2F, G0, G1, G2, the GlcNAc-trimmed pair, Man5-Man9, the mono- and disialylated
  forms and NeuGc), each a sum of anhydro monosaccharide residues. The related forms hold the
  glycoform combinations over the sites (unordered, written `G0F/G1F`, equal-mass combinations
  marked on each other), DAR 1..n and each with the first six glycoforms, C-terminal lysine,
  N-terminal pyroglutamate, glycation, deamidation and methionine oxidation. After a comparison,
  the payload (DAR) and glycoform distributions are reported with the average DAR, weighted by
  the matched species' peak areas (results.json's `match`, the report, the web page's sample
  panel; a reduced antibody's chains are not added up for the user). An IgG of 148 kDa computes
  in about 0.2 s with 36 related forms, an ADC on top of it with 92.
- **A method and a synthetic preset for long RNA** (`iprp_neg_long_rna`,
  `synth --preset long_rna`): the ion-pairing oligonucleotide method with RNA as the compound
  class, 5 000-50 000 Da, z 5-60 (a 48 kDa fragment carries up to 60 charges over m/z 800-2500)
  and a 1 Da linking floor, the average mass primary. The preset renders an 88-111 nt RNA
  (28-36 kDa) with its n-1, n+1, cyanoethyl, PS->PO and 2'-O-methyl family. On its runs the main
  species are found to 1.0-2.4 ppm, against 4.1-7.2 ppm with the oligonucleotide method, and
  nothing below 1 % is found at this size (docs/validation.md, "Long RNA").
- **An oligonucleotide's length drawn inside its class's mass range, when asked**
  (`ClassConfig.extra["lengths_in_range"]`): `sample_oligo` drew the length from the range's
  upper mass only, so the long-RNA preset rendered species from a few kDa up instead of
  28-36 kDa. The flag is set by the long-RNA presets (`synth --preset long_rna`,
  `scripts/benchmark_synth.py --presets long_rna`); without it the draw is unchanged, so the
  training recipes and the other presets give the same runs as before.
- **The 5' cap of an mRNA or guide RNA**: `cap1` (Cap1, m7GpppNm, the net C12H18N5O13P3 including
  the first nucleotide's 2'-O-methyl) among the nucleic-acid end groups, with its uncapped (ppp,
  pp), Cap0 (-CH2) and unmethylated-cap impurities, the last marked as having the same mass as
  Cap0. Cap0, ARCA, ppp, pp and p were already there.
- **Manual calculations on the web page's spectra, kept with the review** (`web/app/src/manual_core.js`,
  `ui/manual.js`). A 手工计算 panel under the spectrum of the free viewer and of the review: in
  pick mode (the spectrum's 「选峰」 tool or M) a click picks or drops a peak (apex, half-height
  centroid) and a drag boxes peaks in, out (also Alt) or inverts them; the picked peaks give the
  charge and the neutral mass, isotope-resolved (the smallest z whose 1.00235/z step fits every
  spacing; monoisotopic, intensity-weighted average and top-peak masses) or as a charge series
  (the charges that put every peak on one mass, fewest missing states first), with the charge
  carrier of the result. A neutral mass and charges give each state's m/z, marked on the spectrum
  with the nearest peak, to be judged found or not found. Each calculation is a record with a
  note, saved in the review file and the draft, listed in the report and the Excel 标注 sheet, and
  exported as `<run>.manual.csv`.
- **Notes on the software's marks.** Each judgement (the run's on 结果, a species' on 审阅) and each
  charge state's reading takes a note of its own (「✎ 备注」), saved in the review file
  (`run_notes`; a decision's `judgement_notes` and `charge_notes`), shown in the final results'
  new column 标记备注 (`mark_notes_zh`), the report and the Excel 标注 sheet.
- **Oligomer series of a polymer are found among the species, with their end groups and
  distributions** (`features.polymer`, `chem.polymer_library`, the method's `polymer` settings).
  The species are grouped by the remainder of their average masses modulo a repeat unit, and
  ladders of consecutive chain lengths are kept and compared at n = 0 with the end groups of the
  polymer named: PEG (diol, mPEG, dimethyl ether, stearates, cyclic), PPG, poloxamer, povidone
  (end group measured, not listed), PLA, PLGA, PCL, polysorbate 20 and 80 (POE sorbitan,
  isosorbide, sorbitol and free POE with their fatty acid esters), maltodextrin, hydroxyethyl
  starch, the hydroxypropyl, sulfobutyl ether and methyl cyclodextrins (substituents counted on
  the cyclodextrin core), PDMS and poly(A) tails; or units and end groups written in. Each series
  gets its chain-length distribution, Mn, Mw, dispersity, average chain lengths and its retention
  slope; a two-unit polymer (poloxamer, PLGA, hydroxyethyl starch) is read species by species as
  unit counts, with its mean composition. With no polymer named, a scan of the common units
  (EO, PO, VP, LA, GA, CL, Glc, DMS) below 20 kDa reports excipients and contaminations
  (`RUN_POLYMER_SCAN`). results.json's `polymer`, judgements `RUN_POLYMER`,
  `RUN_POLYMER_END_UNKNOWN` and `POLYMER_MEMBER`, a table and a distribution and Kendrick mass
  defect figure in the report, a panel on the web page's results. An oligomer beside a stronger
  co-eluting oligomer is no longer an in-source fragment candidate. `scripts/polymer_series_check.py`
  measures it on synthetic runs (docs/validation.md, "Polymer series").
- **The ion that carries the charges can be other than a proton** (`deconvolution.charge_carrier`:
  H, NH4, Na, K, Li; Cl, formate, acetate). Polyethers in an ammonium buffer are [M+zNH4]z+: read
  with protons, each charge state gives another mass (z x 17.03 Da off) and the species split or
  vanish. With a carrier named, m/z = M/z + the carrier ion's mass for that polarity, the cation
  adducts are no longer fitted under a cation carrier, and each species records its carrier
  (`charge_carrier`, written where it is not H); the review page and the heat map draw its ions
  with it. A new bundled method, `polymer_nh4_pos`, sets NH4; both polymer methods fit up to 150
  components per scan (`quantify_max_components`), for broad distributions of dozens of
  oligomers.
- **A co-eluting form one dalton heavier is read off a species' isotope pattern**
  (`deconv.mono.plus1_blend`). A deamidated form (+0.984 Da), a C-terminal acid beside its amide
  or a deaminated cytidine puts its isotope peaks 0.02 Da from the parent's, which no method
  here resolves: the two are one species, and extracted ions overstate the heavier one many
  times over. The monoisotopic reading now fits its tooth areas as the class pattern plus the
  same pattern one tooth up; where the heavier form's share is at least 5 % and three standard
  errors, results.json's `isotope_blends` lists it with its share and a species judgement
  (`ISOTOPE_PLUS1`) says so. `scripts/coelution_quant.py` compares the template fit, this share
  and extracted-ion quantitation on synthetic co-eluting peptide impurities (docs/validation.md,
  "Co-eluting impurities"). The run's isotope peak width (`process.run_peak_width`) now counts a
  species below 1 % of the strongest in proportion to its amount: a trace species read on
  another's isotope peaks could withhold every monoisotopic mass of a run of two species.
- **Small molecules get candidate formulas, the elements their isotope pattern points to, and
  marks for isotope clusters, dimers and adduct ions** (`chem.formula_search`,
  `features.small_molecule`, `chem.small_molecule_library`). Processing reads each small-molecule
  species' isotope peaks from the scans round its apex (the lightest peak where the species has
  no monoisotopic mass, as with chlorine, bromine and boron compounds whose isotopologues the
  deconvolution splits) and enumerates the formulas within the method's tolerance: C, H, N, O,
  P, S, F, Cl, Br and I by default, B, Si, Se and metals (Li, Na, K, Mg, Ca, Al, Ti, Cr, Mn, Fe,
  Co, Ni, Cu, Zn, Mo, Ru, Rh, Pd, Ag, Sn, Os, Ir, Pt, Au, Gd; one atom of a metal) when the
  method names them, under
  Kind and Fiehn's rules (valence and ring-plus-double-bond parity, element ratios, the
  multi-element limits; BMC Bioinformatics 2007, 8:105), ranked by how well the predicted
  isotope pattern matches the measured one and then by the mass error. A boronate read on its
  10B peak is matched as such. The pattern also names the elements it shows (Cl, Br, S, B, Si,
  Se; a metal only when named) with their count; one the search leaves out is reported with the
  species and the run suggests adding it. Prior knowledge goes in the new `small_molecule`
  block: `extra_elements` ("B Si Pd") and `element_limits` ("Cl:2, B:1-1", most atoms or an
  exact range). The species of one compound's isotope cluster are grouped and read once;
  [2M+H]+, [2M+Na]+ and the like, and [M+NH4]+, [M+Na]+ and the like read as a molecule of
  their own, are marked against the co-eluting monomer. results.json's `small_molecule` holds
  it all; species judgements (`SM_FORMULA`, `SM_NO_FORMULA`, `SM_ELEMENT_NOT_SEARCHED`,
  `SM_CLUSTER_MEMBER`, `SM_DIMER`, `SM_ADDUCT_ION`) and a run judgement
  (`RUN_SMALL_MOLECULE`) carry it to reports and the page. The search takes well under a second
  per species. The isotope table gains Al, Ti, Cr, Mo, Ru, Rh, Pd, Ag, Sn, Os, Ir and Au.
- **A formula target lists its common transformation products, and those of the protecting or
  activating groups it carries** (`chem.target`). The related forms of a formula are now +O,
  +2O, -2H, +2H, +H2O, -H2O, -CH2, +CH2, -C2H4, +C2H4, +C2H2O, -CO2, the dehalogenations, a
  halogen replaced by OH, one halogen more, and a boronic acid's protodeboronation and oxidation
  to the phenol, each where the formula holds the atoms it removes; a species at such a mass is
  named "目标分子 +O（氧化、羟基化或 N-氧化）" and the like. `groups` names the groups the target
  carries (Boc, tBu, Cbz, Fmoc, Bn, Ac, TMS, TES, TBS, TIPS, TBDPS, Bpin) and adds their
  products (Boc off, Boc losing its tert-butyl, TBS off, Bpin to the boronic acid, to H or to
  OH ...). `"transformations": "none"` turns the list off. The sample form in the page has both.
- **MS2 and higher scans are read and each is linked to the species its isolation window held**
  (`io.mzml`, `features.ms2`; the data layer of the MS2 work, nothing is done to the fragments
  yet). `read_mzml(..., with_ms2=True)` reads them in the same pass as the MS1 scans into
  `run.meta["ms2"]`, each with what the file states about its precursor
  (`io.mzml.precursor_record`: selected ion m/z, charge and intensity, isolation window,
  activation by its PSI-MS term as CID, HCD, ETD, EThcD, ETciD, ECD, UVPD, IRMPD and the like,
  collision energy in eV or percent, precursor scan). The command line, the desktop application
  and the browser all read them. Processing links each scan to a species where their polarities
  agree, the window overlaps one of the species' charge states (its isotope envelope, three
  sigma round the average mass and down to the monoisotopic mass; adduct forms by their own
  ions) and the species elutes at the scan's time; the strongest such species is the scan's and
  the others are listed as alternatives. results.json's `ms2` holds the counts by level and
  activation, the linked scans by species, the strongest unlinked ones and Chinese notes; a run
  judgement (`RUN_MS2`) says the same in reports and in the page. The method's new `ms2` block
  sets it (on by default; a run without MS2 scans costs nothing). Scans that state no precursor
  (Waters MSE's high-energy function) are counted, not linked. `write_mzml` writes a scan's
  precursor where it carries one, so a run round-trips. The Thermo reader still reads one level.
- **A peptide target names the synthesis scheme its protecting groups come from, and an unknown
  one is guessed from the impurities found** (`chem.peptide_library`, `chem.target`). The spec's
  `synthesis` takes "fmoc" (Fmoc/tBu, the default, as before), "boc" (Boc/Bzl) or "unknown", and
  `protecting_groups` adds groups by id beyond the scheme's own. The table now holds the Boc/Bzl
  groups (Bzl, Z, 2-Cl-Z, 2-Br-Z, Tos, OcHex, 4-MeBzl, For, Bom, and Dnp, Mts, Xan by id) and the
  orthogonal and aggregation-breaking groups of Fmoc chemistry (Dde, Alloc, OAll, StBu, Mob, Hmb,
  Dmb, pseudoproline, Pmc, Mtr, beside Mtt, Mmt and ivDde), each with the residues it protects and
  a computed delta; residual Boc now also covers the N terminus and counts as either scheme's. Two
  side reactions of the piperidine chemistry were added for the Fmoc scheme (a dibenzofulvene
  adduct +178.0783, a C-terminal Cys turned into 3-(1-piperidinyl)alanine +51.1014) and the
  aspartimide piperidide is listed for that scheme only. With "unknown" both schemes are listed,
  each product saying which it belongs to, and `match()` returns `scheme_guess`: the scheme whose
  own products the run matched, the products that say so, and the ones that fit both schemes
  equally (a residual Boc; Mob and Bom, which weigh the same) and are therefore evidence of
  neither. The guess rests on masses alone and says so, and no conclusion is given when both
  schemes match as much. The page gains a 合成工艺 selector and a box of further groups, the
  library listing gains `synthesis_schemes` and `protecting_groups`, and reports print the guess
  with the other notes of the comparison.
- **An experimental estimate of the false species in a run** (`features.fdr`, new;
  `deconvolution.decoy_fdr`, off by default). The run is processed a second time with every
  reported species' mass excluded (`DeconvParams.exclude_masses`: no candidate or component on an
  excluded mass, one of its adduct forms or one of its harmonics, in any pass), and what that
  reading reports in their place - other readings of the same ions - are counted against the
  species at or above each deconvolution score, as FLASHDeconv's signal decoys are. The results
  get a `decoy_fdr` block (the estimate, each species' q-value and the strongest decoys) and a
  run judgement, `RUN_DECOY_FDR`; reports do not. On synthetic runs of the bundled methods
  (`scripts/decoy_fdr_check.py`, validation.md) the estimate differs from the true proportion by
  0.1-0.3 per run on average: low for proteins (0.40 against 0.56), resin-made peptides (0.05
  against 0.15) and phosphorothioate RNA (0.23 against 0.31), high for DNA (0.36 against 0.19). The false species it misses are adduct forms reported apart and second readings of a
  strong species, which the decoy reading excludes. Processing takes about twice as long with it.
- **Each run says how much of its spectrum the reported species explain, and lists what is
  left** (`features.coverage`, new; `deconvolution.coverage`, on by default). Every deconvolved
  region records the share of its signal-bearing ion current the fitted components took away,
  how much of that went to readings the judgement then dropped (harmonics, multimers), and the
  strongest peak clusters of the residual. A cluster's charge is read from its resolved isotope
  spacing (the mass then from its lightest tooth) or, where the instrument does not resolve the
  isotopes, from the charge-state series it stands in (an apex mass); the charge states of one
  mass are one signal. Each signal is compared with the region's reported species and called
  one of four kinds: a mass no reported species has (无对应物种, the list to read for a missed
  impurity), no charge read, standing on an envelope the fit did fit, or a reported species'
  mass (what the fit left of it). The run's figure is weighted by each region's signal; two run
  judgements carry it (`RUN_COVERAGE`, a warning below 50 %, and `RUN_UNREPORTED_SIGNALS`, a
  warning when such a signal holds 1 % or more). The results page has a 谱图解释率 panel with a
  table per region and per signal, the report's summary a row, the spreadsheet a 未解释信号 sheet
  and the template a `{谱图解释率}` placeholder. On a synthetic 12 kDa protein deconvolved with one
  component per spectrum, the two impurities it left out (−438 and −324 Da, about 4 % each) are
  the strongest unreported signals, within 1 Da; with the bundled method the fit explains 94 %
  of the same spectrum. The record takes 0.06–0.2 s a region.
- **A target can name the conjugate or linker group it carries** (`conjugates` in the sample
  information; `chem.peptide_library.CONJUGATE_GROUPS`, `chem.target`). A peptide or nucleic-acid
  target now lists the groups conjugated to it, each with a count: the γGlu and AEEA (OEG)
  spacers, palmitoyl, myristoyl and stearoyl, the C16/C18/C20 diacids, the whole
  AEEA-AEEA-γGlu-C18-diacid side chain as one unit (a GLP-1-like 31-mer carrying it comes to
  semaglutide's mass once Aib stands in for the second residue, +14.016 Da in 附加组成), the
  maleimidocaproyl linker, biotin, FITC and the DOTA/NOTA/DTPA
  chelators for a peptide, and GalNAc for a nucleic acid. Each adds the group's own composition
  (the condensed, water-free one) and brings its related products: the unconjugated molecule, one
  repeat unit short where the count is more than one, and the group's own impurities (a
  hydrolysed maleimide ring +H2O, a biotin sulfoxide +O, an acetyl left on a GalNAc +C2H2O). The
  browser has a row per group under the sequence, the library serves the groups
  (`conjugate_groups`), and the report's sample-information table names them. A formula or an
  expected mass cannot carry one; a group the library does not know goes in 附加组成 as a formula.
- **A peptide target lists the products of its synthesis** (`chem.peptide_library`, new;
  `chem.target.related`). A target given by its sequence or its amino-acid composition now carries,
  beside the oxidation and deamidation of before, what its own residues and termini make possible:
  one residue of each kind missing (des-X, with the positions in the sequence it could sit at) or
  one too many, the truncation sequences of the first three residues at either end and the
  acetyl-capped ones, each protecting group of the Fmoc/tBu scheme left on a residue the target
  holds (tBu, Boc, Trt, Pbf, Acm, an N-terminal Fmoc; the masses are computed from the groups'
  structures, so Pbf is +252.0820 Da, not a remembered 252.09), the aspartimide of an Asp residue
  and its piperidide, pyro-Glu from an N-terminal Gln or Glu, Trp to kynurenine, the
  beta-elimination of a Cys, a reduced or dimerised disulfide, the hydrolysis of a C-terminal
  amide, and a TFA adduct. Each says why it is expected. A target of more than 100 residues is
  taken for a recombinant protein: only the degradation products are listed, not the by-products
  of a solid-phase synthesis. Deletion products that would open a disulfide are left out, with a
  warning. The products of a 30-residue peptide number about 50; the report and the spreadsheet
  carry the reason beside each.
- **A capped failure sequence is listed for an oligonucleotide** (`chem.target.related`). A
  nucleic acid grows 3' to 5', so a chain whose coupling failed is capped at the 5'-OH it stopped
  at: the n-1 product of a sequence whose 5' end is a free OH now comes with its 5'-O-acetyl
  (+42.011 Da) beside it. A 5' phosphate, cap or other end group is added after the synthesis, so
  an n-1 that keeps one was not a capped failure sequence and no acetyl is listed. The
  modifications table also knows the protecting groups an RNA synthesis leaves on a 2'-OH (TBDMS
  +114.087, TOM +186.144 Da), a levulinyl, and the capping acetyl.
- **Related products that MS1 cannot tell apart say so** (`isobaric_zh`, every kind of target).
  Where two related products, or a product and the target itself, have the same mass (within
  0.5 mDa) or one within 50 mDa of it, each names the others and says that a monoisotopic mass
  cannot separate them (des-Leu and des-Ile; deamidation and the hydrolysis of a C-terminal amide,
  both +0.984 Da; the aspartimide of an Asp and pyro-Glu from an N-terminal Glu, both -18.011 Da).
  The browser shows the note under the product's name, the report and the spreadsheet in the
  reason column.
- **The modifications table knows the groups of synthetic drug molecules**
  (`chem.modifications.MODIFICATIONS`, 99 entries before, 180 now). A difference of two
  deconvolved masses can now be named as a peptide protecting group of the Fmoc/tBu scheme, a
  deletion or insertion sequence (one residue of each formula, Leu and Ile named together), an
  aspartimide piperidide, Trp to kynurenine, a dehydroalanine, a TFA adduct, a protecting group
  an RNA synthesis left on a 2'-OH (TBDMS, TOM), the acetyl of a capped failure sequence, or one
  of the conjugate and linker groups of a peptide drug, present or missing: the gamma-Glu and
  AEEA spacers, a C14-C18 acyl or a C16-C20 diacid, the whole AEEA-AEEA-gamma-Glu-C18 diacid
  side chain (+715.4255 Da), maleimidocaproyl, biotin, FITC, DOTA, NOTA and DTPA.

  What a bigger table costs is a wider adduct-form guard: an adduct state a modification could
  also explain is left out of the merged amount (`features.annotate.ambiguous_states`). Of the
  bundled methods, the peptide ones gain `+K+NH4` (a tBu left on), `+K+2NH4` (an Acm),
  `+Na+2K` and `+K+acetate` (a Val inserted) and `+Na+formate` (an aspartimide piperidide), and
  `sec_native` a few more three- and four-ion states; the amounts of a peptide run that fits
  one of those states can therefore differ from before. The nucleic-acid methods are untouched:
  the ligands of an oligonucleotide (GalNAc) and a levulinyl group were deliberately left out of
  the table, because at the mass of an oligonucleotide their deltas also fit an adduct state of
  the ion-pairing methods, and a conjugate is listed from the sample information instead, which
  says whether the molecule carries one at all.
- **Candidate in-source fragments are marked, never dropped** (`linking.insource_candidates`, on
  in every method; `insource_min_ratio` 5, `insource_rt_tol` 0.05 min, `insource_min_r` 0.7). A
  species of the same polarity whose apex lies within the tolerance of a species at least 5 times
  its amount and more than 1.5 Da heavier, and whose trace follows that species' (Pearson r over
  the points of its own peak above 5 % of its apex, where there are at least four), gets the
  judgement `INSOURCE_CANDIDATE` naming the strongest such parent, the mass difference and, where
  it matches one, the loss (H2O, NH3, CO2 for peptides; a base, base + H2O, HPO3 or H3PO4 for
  nucleic acids; a sugar residue for glycans); the parent gets `INSOURCE_FRAGMENTS` and the run
  `RUN_INSOURCE`, and `results.json`'s summary lists them under `insource_candidates`. Adduct forms,
  species without an amount and possible harmonics are not tested. Elution alone does not tell an
  in-source fragment from a co-eluting impurity (the n-1 shortmer under the main peak of a
  synthetic oligonucleotide run is marked too), so nothing is merged, dropped or left out of the
  total: amounts and every other output are as before. The page can show only the candidates or
  hide them, and sets one verdict for every species its filters show (「批量判定…」, with undo).
- **A method for RNA digest maps** (`orbitrap_rna_digest_map`, new): `orbitrap_iprp_neg_oligo`
  with RNA as the compound class and fixed retention-time regions (`regions.source: fixed`, 0.5
  min windows over the whole run or its analysis window; `regions.mass_traces` off). On the 32
  public RNase 4 and T1 digest maps of PXD033334, one method with fixed regions instead of
  ion-current regions found more of the published digest products on every run (2358 of 2941
  against 1873), listing a third more species at a median of 274 s a run against 185 s. Every
  other method is as before. See "Digest maps: fixed regions" in docs/usage.md.
- **Results compared on their own page** (the browser's 「结果对比」, a new tab before 「说明」;
  Alt+7 opens it and Alt+8 now opens 「说明」). 「加入结果对比」 on the results page keeps the
  current result's species list (adduct forms and species left out of the table are not kept)
  with the method's settings and the processing options, up to 12 results in the browser, named
  A to L; the list can be saved to a file and loaded again on another computer. Any number of the
  kept results are compared: the settings that differ between them, how many species each has,
  how many all of them share and how many only it has (with a table of shared species for each
  pair from three results on), and one row per species matched across the results, by the
  review's rule (same polarity, same kind of mass within the larger of 30 ppm and 0.05 Da, apex
  within 0.25 min or inside the other's peak; the closest pair first, each species in one row
  only, and a row's members all matching each other). Each row gives the mass, retention time and
  amount in every result, the mass and amount difference against a reference result, and can be
  limited to species not found in every result or to those whose amount or mass changed by more
  than a set amount; the rows shown are exported to CSV. Processing and every result file are as
  before.
- **Report templates** (`lcmsdeconv.report.template`, new; the browser's 「报告模板」 on the
  报告与导出 page). A template (JSON, `lcmsdeconv.report-template/1`) sets what the Word, PDF and
  HTML reports hold and how: the title, a page header and footer, which rows the title block
  shows and rows of its own after them, text after the title block and at the end, which of the
  nine sections are written, in what order, under what heading and with what numbering (一、,
  1. or none), the species table's columns and their order, and a signature table (编制, 审核,
  批准…). Texts take placeholders such as `{运行}`, `{物种数}` or `{报告日期}`; one the program does
  not know is written as typed and named. The browser keeps templates of its own, edits them
  with a preview of the report's outline, saves them to `<name>.report-template.json` and reads
  them back; in Python the template is the `template` option of
  `lcmsdeconv.report.final.export`. Without a template (or with the built-in 默认模板) the report
  is the one written before, block for block; the export page's title box is now empty by
  default and shows the template's title. Values, the CSV, Excel and JSON files are unchanged.
- **A run with an analysis window finds its regions on the whole run's trace**
  (`regions.window_trace`: `run`, the default for every method and left out of a method file while
  it holds; `window` integrates the trace cut to the window, as before). The whole run's TIC (or UV)
  is integrated and its peaks whose apex lies within the window become the regions; their relative
  floors are still taken on the window's peaks and the noise on the whole run's trace, the regions
  still end at the window's ends, and the mass-trace regions and the TIC and UV peak tables are
  still read within the window. Cut to the window, a trace whose slope never settles (a counts TIC
  with a slope threshold set by hand far below its noise, as in the bundled oligonucleotide
  methods) is one cluster under one straight baseline from the window's first point to its last,
  so the window's start decided every height in it: in the public IP-RPLC NC run with the window
  [1.85, 24.9] the TIC peak of the SI's 3206.4 Da shortmer fell from about 0.2 % of the tallest
  peak to 0.08 %, below the 0.1 % floor, and the shortmer was not found (13 of 14 SI species; now
  14 of 14). Of the species the whole run reports within that window, the NC run now reports 91 of
  93 (77 before; at 12.14 min the window's own relative floor splits a region) and the GalNAc
  conjugate run all 64 with the same amounts (45 before). On the 11 runs of Confidential sample 1
  with their frozen windows the same 64 of 92 reviewed rows are found (in every run the same
  number), reports 83 to 82 with 61 matching, unexplained 11 to 10, strict F1 0.715 to 0.719; the
  species listed go from 1001 to 1235, the added ones almost all below 0.1 % of their run's
  largest species (14 of 471 at 0.1 % or more). Without a window nothing
  changes, and `results.json`'s `software.settings` names the setting only for a run with a
  window, so the outputs of a run without one are as they were.
- **A drop-line cluster's baseline can be redrawn where it runs above a whole peak**
  (`integration.<signal>.baseline_penetration`: `keep`, the default in every bundled method and
  for a method file without the key, integrates exactly as before and is left out of a method file
  while it holds, so such a method is written as before; `redraw` is the alternative).
  With a slope threshold set by hand far below a counts trace's noise (1.0 on a TIC of some 1e8
  counts) the slope never settles: a whole analysis window becomes one cluster under one straight
  baseline, the peaks lying under it get negative heights and are dropped, and the other areas
  change with the window. `redraw` acts only on a cluster whose line lies more than the trace's
  point noise above every point of some piece: the baseline is redrawn through the valleys the line
  cuts through (code `P` there), the other valleys keep their drop lines, shoulder drops are never
  baseline points, and a piece of such a cluster standing less than three times the point noise
  above its own valley-to-valley line (a shoulder piece excepted) is not reported. Detection is
  not changed. Over ten analysis windows of a 255-min oligonucleotide map TIC, 2 pieces were
  dropped for a negative height instead of 784, 385 peaks instead of 276 passed the region floors,
  and a peak read in four windows had areas of 1.47e8 to 1.51e8 (1.0e6 to 2.8e7 with `keep`); on
  four public Orbitrap runs 5 pieces were dropped instead of 304. With the bundled UV settings the
  UV traces measured were integrated the same either way. End to end on public test runs,
  `redraw` on the TIC found more listed species (383 instead of 344) but added up to 89 unexplained
  reports in a run and lost more than two species in three runs, so the bundled methods stay
  with `keep`. `integration_events.md` describes it.
- **An attached UV file is the UV processing reads** (`--uv-csv`, the browser's 「UV 数据」).
  In 0.1.3 the file's trace was added to the run as "UV", replacing a trace of that name, and
  processing still took the trace `acquisition.uv_channel` named, else the first UV trace: on a
  run whose mzML held a UV trace of its own, the attached file was shown but not integrated
  unless the method named "UV". Now the attached trace is integrated (UV peaks, area purity,
  potency, and the regions where `regions.source` is `uv`) whatever the run holds and the
  method names; `acquisition.uv_channel` picks among the run's own traces when no file is
  attached, as before. A run trace named "UV" is kept, the attached one then named "UV (CSV)".
  The browser's TIC and UV card shows the trace processing reads by default and still lets the
  run's own traces be chosen; `lcmsdeconv.io.mzml.attach_uv_csv` attaches a file in code. A run
  without an attached file processes as before. With name aliases, a `quant.purity_signal`
  naming a UV trace that is not integrated (no table) now names none, as one naming no trace
  did, instead of keeping its text unaliased.
- **Background ions can be left out of the TIC** (`regions.tic_exclude`, empty in every bundled
  method and left out of a method file while empty, so such a method processes exactly as
  before). The setting lists m/z windows (an ion's m/z with a tolerance in ppm or Da and up to
  three isotope peaks, or an m/z range, per polarity) whose ions the TIC leaves out: mobile-phase
  additives and contaminants that are in every scan and raise the TIC's baseline and noise.
  Processing then reads the TIC without them for the regions, the TIC peak tables, the UV
  purity's ion trace and the saturation check, and the mass traces skip the windows; the spectra
  the deconvolution reads are not changed. The trace of every ion is kept as `TIC+ (all ions)`,
  `results.json` records the entries and the share of the ion current they left out
  (`tic_exclude`), the report states the exclusion under the TIC plot, and a run warning says
  when more than half of a polarity's ion current is left out. `lcmsdeconv.chrom.tic` lists 20
  common additive and contaminant ions of both polarities as suggestions, their m/z computed from
  their formulas, each with the entries that cover its isotope peaks above 1 % (the siloxanes
  D5-D8 a second entry for their M+4 and M+5). On a synthetic protein run with a triethylamine,
  siloxane and phthalate background at half the main peak's height, the TIC's noise fell from
  126 075 to 42 and the impurity at 1.2 min (about 1 % of the TIC) was found, which was missed
  without the list; a synthetic peptide run and an oligonucleotide run with HFIP clusters behaved
  alike. On the standard synthetic presets without a background, the suggested ions changed no
  region, species or amount. In the browser version the result holds the TIC with the
  background left out (`tic_excluded:<polarity>`) after the TIC of every ion, with the entries
  and their merged m/z windows, and the Word and PDF reports draw both TICs in the TIC panel with
  a legend; without entries, and on a polarity none of the entries applies to (a list of
  negative ions on a positive run), the traces and the figures are as before. See "Background
  ions left out of the TIC" in docs/usage.md.
- **A species folded into a stronger neighbour's adduct form is reported apart**
  (`linking.isobaric_decoder_evidence`, on in `rda_iprp_neg_oligo`, off elsewhere and in method
  files that do not name it). In 0.1.3 a species at the mass of an adduct form of a much stronger
  species eluting within 0.1 min (its +2Na position, for example) could be counted into that
  species: the fold takes it when the two traces correlate with r >= 0.80, and the profile split
  that should then report it apart asked for three charge states read off the band. The
  correlation limit is not moved (0.90 would keep the species that showed the problem, but its
  r is 0.893 in one run and true adduct forms have 0.90-0.95). Where the profile test finds a
  significant excess in the form's column and the reader counts fewer than three charge states,
  the decoder's own finding now confirms in their place: a species it found on three charge
  states or more that the fold counted into the form, or a candidate with as many voted charge
  states that the fit took as the form; the co-eluting species the excess could come from take
  no more of it than their forms can hold. On the 11 runs of Confidential sample 1 (92 reviewed
  rows) no reviewed row found before is lost and each estimator finds one more: comb 63 to 64,
  window-view network 64 to 65, comb-view network 65 to 66. Each also reports one more species
  in one run (8248.47 Da at 13.77 min, 0.7 to 1.3 %): the phosphodiester form of the product,
  which the reviewed table lists in that run at 8246.49 Da and in the neighbouring run at
  8247.85 Da, so it scores as outside the table. Reports: comb 81 to 83, networks 97 to 99 and
  100 to 102. The synthetic `oligo_rda` preset (8 runs) scores the same with and without it.
- **A species is listed with the charge states measured as its own.** The fit covers every
  charge state the decoder voted for a species, also those its gate measured and rejected (an
  envelope that moved off, contradicted the charge by its isotopes, or did not co-elute):
  left out, their signal stays in the residual and is explained as a false species. Until now
  every state the fit gave an amount was also listed as a charge state of the species, and an
  adduct form folded into a species brought its whole list along. On six public
  oligonucleotide runs (four Orbitrap runs and two 2D-LC runs, comb estimator) the 309 species
  a check against the raw scans confirmed were listed with 1586 charge states, of which 819
  (52 %) have an extracted-ion peak at the reported time. The `charges` column of
  `species.csv`, the report and the desktop application now gives the states confirmed as the
  species' own (those the gate passed or the outward extension added, for the species and for
  each form folded into it; `refine.own_charges`), written with their gaps ("2-3, 5"): 799
  states, 700 of them (88 %) with a peak. The other fitted states are named in
  `charges_unconfirmed` with their share of the fitted amount (`unconfirmed_charge_share`;
  above one half for 7 of the 366 reports); 119 states that do have a peak are among them (the
  gate rejects a real state that another ion overlaps). Species, masses and amounts are
  unchanged: `results.json` keeps `charges` as the fitted amount per state and adds
  `charges_confirmed`, `charges_unconfirmed` and `unconfirmed_charge_share` per species; the
  provenance record marks each state `confirmed` or not. A species without a gate record is
  listed with every fitted state, as before. The outward extension itself was left as it is:
  it added 7 charge states in 578 fits on these runs with the comb and 8 in 704 with the v5
  window-view network, so a stricter co-elution limit or a continuity rule there would change
  nothing that can be measured.
- **The listed charge states are tested isotope peak by isotope peak**
  (`deconvolution.charge_isotope_check`, on by default; `features.charge_check`). The gate
  judges a charge state by its envelope as a whole, and a reading of six cases by eye showed
  that this lists states whose window holds another compound's ions. The test takes the
  isotope peaks of a species' strongest listed state (the reference: the peaks of its summed
  apex spectrum on one comb of spacing 1/z) as the species' neutral isotope masses and
  heights, and counts another fitted state as the species' own where signal lies within
  `deconvolution.charge_isotope_ppm` (10 ppm) of at least 60 % of the strong peaks, the heights
  there correlate with the reference's (r >= 0.7), and the trace of those positions peaks with
  the species and follows the reference's trace (r >= 0.7). **It decides only what is listed
  and marked**: no amount, mass or species changes, and the fit still covers every state. A
  state that fails moves from `charges` to `charges_unconfirmed`; a fitted-only state that
  passes is listed; a state that cannot be tested (outside the scan range, isotopes not
  resolved) keeps the gate's reading. A species whose reference envelope has two tops or more,
  or peaks off its comb, is flagged `atypical_envelope` (several compounds a dalton or two
  apart reported as one; a chlorine or bromine pattern has two tops too). `species.csv` gains a
  last charge column, `charge_check` ("isotope peaks, reference z = 5", or why the test was not
  made), `results.json` a `charge_check` record per species (each state's status, reason and
  measures) and the run's counts, and the provenance record the same per species. On the six
  public oligonucleotide runs (366 reports, comb estimator) 361 were tested; the states listed
  fall from 924 to 703 (234 fail, 13 fitted-only states pass), the listing of 181 reports
  changes, 130 of them keep one state, and 52 are flagged. Among the species a check against
  the raw scans had confirmed, 301 of 487 listed states other than the reference pass (62 %)
  and 12 of 823 fitted-only ones; at decoy masses none of 4738 passed in the measurement the
  thresholds were set on. Fitted amount on states not listed is above one half for 13 reports
  (7 before) and above one fifth for 84 (21). Where isotope peaks are not baseline-resolved
  (spacing under four peak widths by the method's instrument model) the envelopes are compared
  instead (next item). The test is not made on centroided scans, for a species with one charge
  state, or where no reference shows three peaks on a comb. It takes under a second per run. The thresholds were set by hand on these
  runs against six readings; the states that fail were not read one by one, and weak real
  states may fail by strictness. Whether amounts should count only what passes is not decided.
- **Where isotope peaks are not resolved, the charge states are tested by their envelopes**
  (same setting and module). There are no single peaks to read on a time-of-flight run of an
  8 kDa oligonucleotide, and until now such species were not tested. Each state's summed apex
  spectrum is moved to the neutral-mass domain, where the envelopes of one species lie on each
  other, brought to one peak width and smoothed with a 0.6 Da Gaussian; a state is the species'
  own where its profile correlates with the strongest listed state's (r >= 0.9), its centroid
  lies within 1 Da and its width within a factor of 1.5 of that state's, and the trace of a
  window around the mass peaks with the species and follows the reference's trace (r >= 0.7).
  A state too weak to compare (under 500 counts of the summed scans on a counting detector) is
  not tested and keeps the gate's reading; a species whose strongest state is that weak is not
  tested. As with the isotope peaks, only the listing and the marks change. On the 11 runs of
  Confidential sample 1 (979 reports, comb estimator): 129 species are tested by their
  envelopes and 3 by isotope peaks, together 97.8 % of the signal; 846 are too weak to test
  (2.2 %). Of the states, 296 are confirmed, 169 fail (141 on the profile, 3 on place or width,
  25 on the trace), 138 have no signal in their window and 506 are too weak. It takes 0.2 s per
  run. Two measurements stand behind the limits (`dev/next-version/charge_state_checks.md`): on
  these runs 74 % of the strong gate-listed states pass, 6 of 100 strong fitted-only states
  and, of 487 strong decoy windows, only five that lie on a run's main component; on the six public Orbitrap runs
  blurred to unresolved peaks, where the isotope-peak test gives a truth the comparison does
  not see, it passes 263 of 334 confirmed states (79 %) and 40 of 1041 rejected ones, so 13 %
  of what it passes the isotope peaks reject. That is the floor of this reading: two compounds
  within a few daltons (under about 6 Da at 8 kDa) share one envelope. The limits scale with
  the width of the envelope for other masses; that scaling, and the rule for scans with a noise
  floor (a top under 22 sd of a point is too weak), are not measured: no run of a protein
  without resolved isotope peaks was at hand.
- **The reference state is checked against theory.** Both readings set the reference against
  the theoretical isotope pattern of the method's compound class at the species' mass: the
  heights of the reference peaks (the isotope index of the tallest peak fitted within two; a
  correlation under 0.8 marks the species), or the reference envelope's profile, centroid and
  width. A reference that disagrees sets `atypical_envelope`, `charge_check` names the reason,
  and the record holds the measure (`reference_theory`). On the six public runs the flagged
  species rise from 52 to 55; on the 11 time-of-flight runs 41 of 129 references (1.7 % of the
  signal) are unlike theory; on a peptide run 14 become 16. Theory is a check and not the
  reference: with resolved peaks a clean measured state fits the other states better than the
  class pattern (even the main components reach 0.96 to 0.97 against theory, 0.97 to 1.00
  among their own states), and where a strong reference disagreed with theory, testing the
  states against theory instead changed 3 of 48 verdicts. A fallback to a theoretical
  reference is therefore recorded and not built.
- **A species without a second confirmed charge state is marked and listed apart**
  (`deconvolution.second_charge_state_flag`, on by default; flag `no_second_charge_state`). In
  a manual reading of multiply charged analytes a species seen at one charge state is usually
  not taken into the result. The package does not drop such a species: seven of the species
  the papers list in the six public runs are left with one confirmed state (most of them
  within a dalton or two of a larger co-eluting compound). It flags every species of which
  fewer than two states are confirmed (the reference and the states that passed where the test
  was made; none where the strongest state was too weak to test; the decoder's listing where
  the scans are centroided or the test is off), and the HTML report lists those in a second
  table under the main one. They stay in `species.csv` and `results.json` and in every
  percentage. Species under `deconvolution.second_charge_state_min_mass` (2000 Da) and of the
  class `small_molecule` are not flagged; the bundled peptide method sets the limit to 0. `results.json` gains `no_second_charge_state` (the
  number, the share of the base-form signal, the mass limit). On the six public runs 127 of
  366 reports are listed apart (0.8 to 6.9 % of a run's signal): 39 of the 57 reports an
  earlier check had not found real, 88 of the 309 it had, and the 7 literature species named
  above. On the 11 time-of-flight runs 914 of 979 reports are listed apart (1.2 to 12.8 % of a
  run's signal, 6.1 % on average), and the main table keeps 65 reports with 93.9 % of the
  signal, six per run.
- **An interface for review after processing** (`lcmsdeconv.review`), not an implementation.
  The intended workflow is: the software lists and marks, a model that reads figures goes over
  each species' evidence figure and record, and an analyst re-checks before a confirmation
  report is formed. `review_items(result, outdir)` hands each species on with its listed and
  unlisted charge states, the test's record, its flags and its evidence figure;
  `ReviewDecision` and the `Reviewer` protocol fix the shape of what a reviewer returns.
  `ModelReviewer`, `apply_decisions` and `confirmation_report` raise NotImplementedError.
  `results.json` carries `review` with status "not reviewed".
- **A charge network's votes can be restrained** (`deconvolution.restrain_network_votes`, off by
  default, never the comb's): no second-choice vote on a bin whose first choice is z = 1; a
  charge counts as one of a candidate's states only if a first-choice vote names it; where
  charges are read from resolved isotopes, no vote for a charge other than the isotope reader's.
  With the v5 networks on the four public runs the reports not confirmed fall from 96 to 78
  (window view) and from 89 to 82 (comb view), with the paper's and the SI's species found as
  before (20 of 20, 28 of 29) and shorter run times; on Confidential sample 1, together with the
  setting above, no reviewed row is lost (65 and 66 of 92) and the reports fall to 97 and 99.
  Known cost in isotope mode: 8-9 % of the intensity of real multiply charged envelopes gets no
  vote (27 % on the IP-RPLC GalNAc run). Whether it becomes the default is decided with the
  retrained networks: of the reports that look like species and are not, the window-view v5
  network keeps 12 (limit 14) and the comb-view network 13 (limit 11).
- **Defaults moved (2026-12-11)**, each after its measurement on every data set (the numbers
  are in the entries below): `deconvolution.shared_evidence_elution` is on by default, and
  `regions.mass_traces` is on in the three bundled oligonucleotide methods (`iprp_neg_oligo`,
  `orbitrap_iprp_neg_oligo`, `rda_iprp_neg_oligo`) and stays off elsewhere, the peptide
  method included. What a user sees: a low-level species that elutes apart from a stronger
  one whose envelope it lies on is kept, and one that rises in its own mass channels where
  the ion current shows no peak gets a region; with the window-view v6 network the four
  public Orbitrap runs go from 298 to 300 reports, and Confidential sample 1 and the
  synthetic profile sets stay as they were. `shared_evidence_elution: false` and
  `mass_traces: false` in a method restore the earlier behaviour. The two together, against
  the package just before (whole runs, no analysis window): the four public Orbitrap runs
  keep every species at its amount and gain one report with the comb (237 to 238: 4541.64 Da
  at 11.39 min, 0.014 %, two charge states) and three with the window-view v6 network (306
  to 309: the same one, 1607.20 Da at 1.95 min and 868.03 Da at 3.25 min, 0.002 % and
  0.003 %, one charge state each), in five regions more; the synthetic oligonucleotide sets
  (four presets, six seeds each) are the same, 212 reports and 132 matched. Confidential
  sample 1 (11 runs): no species gone and no amount moved by a tenth with either estimator,
  and the score against the reviewed table is the same (network 66 of 92 rows, comb 63 of
  92). The network goes from 177 to 179 species, the two rows named below under
  `regions.mass_traces`; the comb from 979 to 999, those two and 18 others at 0.03 % of the
  main species or less (17 of them of 25 kDa and more, the comb's high-mass readings of
  lighter ions, under the impurity table's 0.1 % floor). Run time for the 11 runs: 30 to
  34 min with the network, 3.0 to 3.3 min with the comb.
- **Default moved (2026-12-15)**: `deconvolution.isotope_offset_walk` is on by default, in
  every method; `deconvolution.isotope_offset_shared` stays off. Where the isotopes are
  resolved, the adduct walk no longer moves a weak species onto a stronger species whose
  envelope is centred about one isotope from where the walk lands. What a user sees: on the
  synthetic oligonucleotide sets 8 false reports fewer and none more; on the public runs, the
  peptide files, the synthetic protein, peptide and polymer sets and Confidential sample 1 the
  same species (numbers in the entry below and in
  [isotope_offset_guards.md](isotope_offset_guards.md), in Chinese
  [isotope_offset_guards.zh.md](isotope_offset_guards.zh.md)). `isotope_offset_walk: false` in a
  method restores the earlier behaviour.
- **Three settings for species that are in the data and were not reported**, each off by
  default and in every bundled method (see "Finding more of what is there" in
  [usage.md](usage.md)); measured with the window-view v6 network unless said otherwise.
  - `deconvolution.shared_evidence_own_columns`: a fitted species whose adduct envelopes fall on
    a stronger species' envelopes stays when its own base envelopes span two measured charge
    states; the shared adduct envelopes are left out of it and it is flagged. Confidential
    sample 1 (11 runs, 92 reviewed rows): 66 to 69 rows found, none lost; the three are the n-1
    impurity in three runs (reported at 0.35 %, 1.5 % and 1.0 % against 1.3 %, 3.4 % and 1.9 %
    in the table, its shared adduct forms being left out); reports 101 to 103, those outside
    the table 22 to 24. Four public Orbitrap runs: 49 of 49 literature species as before,
    reports 298 to 300, both new ones confirmed by their extracted-ion traces.
  - `deconvolution.shared_evidence_elution` (added after the three; on by default since
    2026-12-11): a species
    the same rule would drop is tested on the region's scans first, and an envelope whose
    ions elute as a band of their own, apart from every stronger species of the region, is its
    own. From the digital spike-in set (see dev/next-version): the spike 1.2 min before the
    main species of the IP-RPLC conjugate run, 2 Da above the potassium form of another
    impurity in the same region, was found at 2 % and 0.5 % and lost at 0.2 % and below; with
    the setting it is found at 0.2 % and at 0.1 % (read at 0.92 and 0.99 of what was written
    in), not at 0.05 %. As first built, the test judged a window against the stronger species
    with an envelope there only, and on Confidential sample 1 it kept flanks, background bumps,
    second readings and unlisted ion forms of the main species (65 of 92 reviewed rows against
    66, 104 reports against 101). It now takes every stronger species of the region as a
    reference and asks for a compact band where none of them elutes; the 11 runs are then the
    same as without the setting, and the spike is found as before. The four public Orbitrap
    runs are the same with it as well (298 reports, none new or gone), and so are the 84
    synthetic sets (620 reports, 360 matched, every tier) and the 37 public peptide runs
    (2566 species, each at the same amount). On every set measured it changes nothing but
    the spike.
  - `regions.mass_traces` (added after the three; on in the bundled oligonucleotide methods
    since 2026-12-11, off elsewhere; at most
    `regions.max_mass_trace_regions`, 10): regions are also made from peaks of a chromatogram
    of what rises above each 1 m/z channel's own background, where the ion current shows no
    peak. From the same spike-in set: the 2 % spikes 1.2 min before and 1.1 min after the main
    species of the IP-HILIC conjugate run, which lie in no region, are found (read as 2.04 %
    and 1.66 % of the main species for 1.99 % and 2.00 % written in; the second one's region
    begins where the region before it ends, inside its band), with one further report in
    the first one's region (0.21 %, one charge state); the 0.5 % spikes are not (their peak in
    that chromatogram is 0.07 % of the tallest, under the 0.1 % floor). The unspiked run gets
    three regions more and no species more or fewer, in 14 s against 11 s. `provenance.json`
    names what found each region (`found_by`). Confidential sample 1: the 11 runs score the
    same against the reviewed table with it (66 of 92 rows), every species stays at its
    amount, and one run gains two impurity rows where its sample begins to elute (0.33 % and
    0.23 %, two and three confirmed charge states; an earlier form of this entry called the
    runs the same, by the score alone). Four public Orbitrap runs: the 49 literature species as before, 298 to 300
    reports (4541.64 Da at 11.39 min, 0.023 %, confirmed by its extracted-ion trace;
    1607.20 Da at 1.95 min, 0.005 %), nothing gone. Synthetic sets (84): 620 to 624 reports,
    360 to 361 matched, no tier lower; six of the seven presets are the same, the centroided
    IP-RP set gains four reports, one of them a true species of 10 % or more. Public peptide
    runs (37): 286 to 346 regions and 2566 to 2985 species. 2564 of the 2566 stay where they
    were; the other two (0.3 % and 0.07 % of their run's strongest species) are read from a
    new region 0.1 to 0.2 min earlier and 0.2 Da away. The target peptide is found in every
    run and is first in the same 33 of the 36 scored. Of the 421 new species, 51 are 1 % or
    more of their run's strongest (the largest 15 %, with four confirmed charge states, in
    one of two regions the setting adds to its run) and 162 have two or more confirmed
    charge states. In the scored runs the species with a monoisotopic mass go from 483
    explained of 554 to 536 of 631, those without from 643 of 1934 to 715 of 2257 (212 and
    235 expected by chance): the setting finds more of both kinds there, the unexplained
    faster than the explained, and is not a default for full-profile peptide data as it
    stands.
  - `deconvolution.coelution_subset`: where the charge states of a candidate do not co-elute
    with the strongest one, a group that co-elutes with another of them is enough. Confidential
    sample 1: four rows more (the phosphodiester form in two runs, 2.2 % against 3.5 % in the
    table and 10.1 % against 2.7 %, where its sodium forms hold ions that follow the main
    species' profile, which a flag says, and its base form alone is 3.0 %; the API + H2S form,
    1.5 %; an early eluter of 0.9 %, reported at 0.3 %), and two rows found before
    no longer score: one is still reported but now listed as the +177.16 form of the newly
    found species beside it, the other was split from an adduct form of the main species and
    its share of that form falls from 14 % to 9 %, under the split's 10 % limit, once the fit
    holds more species. 68 of 92, reports 101 as before. Public runs: 49 of 49, reports 298 to
    300, neither new one confirmed (both seen at one charge state). Both settings together:
    71 of 92 on Confidential sample 1 (seven rows more, the same two no longer scoring), 103
    reports. With the split's form floor at 0 (`linking.isobaric_min_form_percent`, below) the
    second of the two rows is split again: 69 of 92, and 72 with both settings. The first
    row is counted in a second score, listed beside the first: rows that a species listed
    apart under an identify-only form answers (70 of 92, and 73 with both settings; 69 and
    72 with the floor at 10; without `coelution_subset` the two scores are equal).
  - `deconvolution.targeted_charge_search`: from one charge state fixed by resolved isotope
    spacing, the next states are looked for at the predicted isotope positions, scan by scan,
    against control positions (thresholded scans with resolved isotopes only; nothing changes
    on a time-of-flight oligonucleotide run). In the isotope-peak test it confirms sparse
    states: on the four public runs 103 states of 99 species (median 12 recorded points where
    0.3 are expected by chance), and the species marked as having no second charge state fall
    from 102 to 57 (comb estimator: 68 to 31). At the candidate gate it lets a candidate with
    one isotope-fixed state pass with a state found so: reports 298 to 318 (comb 232 to 240),
    49 of 49 as before; in the analysis windows 26 reports are added and 6 go, and of the 26
    one is confirmed by its extracted-ion trace and 21 are not, seven of them still at one
    charge state. Classified: 16 of the 26 have a further state the search itself confirmed in
    the isotope-peak test (two or more isotope-resolved charge states; among them main - 32.1
    Da, 0.38 %, beside the main - 16 Da species of 3.7 %: a second sulfur-to-oxygen exchange),
    two more have two states by the ordinary test, seven end at one charge state and are
    listed apart with the other one-state species, and one is a report that moved by 0.07 min.
    Of the 6 that go, two are such moved reports, and two were confirmed by their traces: one
    (0.03 %) became the adduct columns of a newly admitted, weaker species 258 Da below it. No
    further gate rule or table follows from this; a species admitted on a weak state taking a
    stronger report as its adduct form is the defect to mend. With `restrain_network_votes` the 3206.4 Da species of the IP-HILIC NC run, which the
    restraint alone loses, is found again (49 of 49; restraint alone 48 of 49), but the reports
    go from 271 to 308 and those not confirmed from 79 to 106, so the pair does not reach what
    the restraint was meant for.
  On the synthetic presets (84 runs) `shared_evidence_own_columns` finds six more of the 144
  detectable species of 0.1-1 % and adds 30 reports of which 7 are species of the truth
  (precision 0.581 to 0.565); `coelution_subset` changes one report; the targeted search
  changes two to five. The species `shared_evidence_own_columns` adds there (44; 10 are species
  of the truth) are not told apart by anything the results record: 23 of the 44 end at one
  charge state and are listed apart (3 of the 10 true ones among them); the base form's share
  of the species' own forms is 0.49 or more for the 10 true ones and under 0.4 for 12 of the
  34 others, but 0.45 for one of the three rows the setting gains on Confidential sample 1, so
  a limit there would have no margin. On the 36 peptide runs `shared_evidence_own_columns`
  changes 12 of about 2490 species and no target; the targeted search makes no statement
  there (scans recorded without a cut); `coelution_subset` brings 179 species and takes 126
  (13 more explained, chance gives 3), and in one run it admits a candidate with an empty
  base form whose +2NH4 column lies on the target: the target keeps 7 % of its amount, loses
  its monoisotopic reading and falls from rank 1 to rank 4. None of the three is a default.
- **A candidate that only a relaxed gate test admits takes no other species as its adduct
  form.** This mends the fault above, and the one the targeted search showed on the Orbitrap
  runs (a 6414.9 Da candidate it admitted took a confirmed 6672.9 Da species as its form with
  two amines). The fault had two steps. Among the candidates, the lighter of two an adduct
  ladder apart is taken for the base form of both, and a weak candidate that
  `coelution_subset` admitted (an in-source loss of two ammonia from the peptide, 0.6 % of its
  height) became the base form of a candidate eight times its score (the loss of one ammonia)
  and carried a second ammonium column on the peptide itself. After the fit, an adduct column
  on a stronger species' envelopes is taken away when the two masses agree within 0.5 Da; the
  weak candidate's mass was measured 0.26 Da below where its templates sat and the two lay
  0.54 Da apart, although the templates sat 0.01 Da apart, and in the per-scan fit that column
  took 93 % of the peptide's amount. Now a candidate that passed the gate only on a co-eluting subset of its charge
  states, or on one state and the targeted search, is marked, and for marked candidates: an
  unmarked candidate an adduct ladder above one is not made its adduct form (both stay
  candidates); they are fitted after the unmarked ones, on what those leave; their adduct
  columns are compared with stronger species where the templates sit as well as by the masses
  measured, and one on the base form of an unmarked species is taken away whichever of the
  two the fit made stronger; and one whose base form is left with less than 2 % of its fitted
  forms is dropped (the per-scan fit builds no column for such a form). Nothing changes
  without the two settings: no candidate is marked. Measured so far on the peptide run of
  the fault: with `coelution_subset` the target is back at rank 1 with its amount (1.88e6, as
  without the setting), its monoisotopic reading and charge states 1 to 7. On Confidential
  sample 1 (11 runs, 92 reviewed rows; found counted by mass alone, and in brackets with rows
  the software lists as identify-only forms): `coelution_subset` 68 before the mend, 70 (71)
  with it, reports 101 to 100; with `shared_evidence_own_columns` as well 71 to 73 (74),
  reports 103 to 105. On the four public Orbitrap runs nothing changes without a setting or
  with `coelution_subset` (49 of 49 literature species each); with the targeted search the
  confirmed 6672.9 Da species is reported again, the 6414.9 Da candidate and three other
  unconfirmed reports are gone (unconfirmed 36 to 33, species 318 to 317). On the 36
  peptide runs the target is first in 33 with `coelution_subset` and with all three settings,
  as without a setting (32 before the mend), species 2541 to 2540; on the 84 synthetic sets
  the matched species are unchanged (360 and 368) and the reports are 621 to 622 and 660 as
  before.
- **An adduct form held to the adduct ratio of the region's strongest species**
  (`deconvolution.adduct_ratio_bound`, 0 = off as in every bundled method;
  `adduct_ratio_floor`, 1). The fit gives every adduct state of a component a column of its
  own and nothing ties that column to the base form, so a weak component can hold several
  times its base form as "+NH4" or "+2 ion-pair": a species of its own listed under the mass
  of a form below it, or the signal of a stronger neighbour. Neither m/z nor the elution
  profile tells the readings apart; the amounts do, because adducts form in the source in a
  similar proportion for every species of a region. With the bound above 0, after the region's
  fit an adduct form of a component may hold at most `adduct_ratio_bound` times the share the
  same form has in the region's strongest species, and never less than `adduct_ratio_floor`
  times the component's own base form. What a form holds beyond that is counted with the
  species the fit already holds at the form's mass; or, where the form stands on signal of
  its own at two charge states with resolved isotope peaks, it is a species there (flag
  `adduct columns above the region's adduct ratio counted as a species`); or its columns that
  lie on a stronger species' envelopes are left out and counted with nothing (flag
  `adduct columns on a stronger species' envelopes left out`), the rest staying the
  component's form. The step re-owns fitted columns after the fit: no row or column of the
  fit's matrix is tied or combined and nothing is solved again, so the run time does not
  change. Provenance records it as the drop step `adduct_bound`. Measured with the bound at
  10:
  - the saved region of the peptide fault (per-scan limit lifted): 19 species against 11; the
    peptide 1.76e6 with 98 % in its base form; the 2632.02 Da species is listed at its own
    mass (base form 7.1e4) and no longer under the 2615.24 Da form below it; the loss of
    ammonia at 2672.06 Da holds 8.0 % of the peptide's base form (the spectra show 8.9 %);
  - Confidential sample 1 (time-of-flight, isotope peaks not resolved, heavy ion-pair load;
    the bound makes no species there, it moves and leaves out columns only): the n-1 impurity
    is found in three more runs (reviewed at 1.3, 3.4 and 1.9 %), because its "+2 ion-pair"
    columns, which held the main species' base form, are left out and it keeps its own base
    form; one reviewed row falls from a species to a candidate (a depurination product of
    1.3 % that the isobaric split reported at 0.97 %: a neighbouring component the bound keeps
    takes part of the form, and the split's excess, 0.42 %, is under its 0.5 % floor). Rows
    found 66 to 68 of 92, reports 101 to 108 (not explained 22 to 28). There
    `shared_evidence_own_columns` with `coelution_subset` finds 73 with 105 reports and loses
    none, so the bound is not the setting for such data;
  - the public runs, measured with the limit below at 200 (and the limit alone beside it).
    Four Orbitrap runs: the 49 literature species as before; reports 298 to 311, with moves
    among the percent-level reports of the IP-HILIC runs (conjugate run: new reports of up to
    4.8 %, one species from 1.5 to 3.5 %, two reports of 0.6 and 1.0 % gone;
    unconjugated run: the sodium ladder is reported at other members). Synthetic sets (84):
    620 to 644 reports, 360 to 367 matched; one species of 1 to 10 % of the RDa preset is
    lost. Peptide runs (36 scored): the target found in 36 and first in 33, as without it;
    species 2488 to 4665, most of them the limit's (below). The bound stays a setting for the
    case it was built on.
- **Adduct evidence across the run, and two related settings**, each off by default and in
  every bundled method (see "Adduct evidence across the run" in [usage.md](usage.md)). In run 6
  of Confidential sample 1 two weak species far from the main peak (4226.54 Da at 9.25 min and
  4437.57 Da at 9.53 min, regions found from mass traces) had their +TPAO forms reported as
  species of their own: each region's decoder fits the adduct types it sees beside its two
  strongest candidates, and there the forms were too weak to be seen, although the main peak
  shows TPAO plainly. Measured with the window-view v6 network unless said otherwise; arms are
  named by the settings on: V = `adducts.evidence_from_run` (scope "all"), MV = the same with
  `adducts.evidence_scope: main`, X = `adducts.coincident_by_evidence`, L =
  `adducts.unattributed_check` (L alone changes no species).
  - Confidential sample 1 (11 runs, 92 reviewed rows): 66 rows found in every arm and no reviewed
    row lost. Reports 101 (L) to 103 (X), 103 (V), 108 (VX), 104 (MV), 107 (MVX); reports
    outside the table 40 to 43, 41, 46, 42, 45; F1 0.656 to 0.643, 0.655, 0.638, 0.651, 0.641.
    V and MV fold the +TPAO form of 4226.54 Da; only with X as well is that of 4437.57 Da
    folded (its +TPAO column lies on the main species' column of an unfitted type). The types
    read over each run: TPAO in all, Na in most, HFIP in run 1, TEA in run 5, K in run 11;
    "main" differs from "all" in run 1 only (no HFIP). With the comb: reports 81 to 79 (VX) and
    82 (MVX), outside the table 21 to 19 and 22, rows found 63 in each.
  - Four public Orbitrap runs: paper and SI species 20/20 and 29/29 in every arm. Other reports
    (comb / v6 network): 189 / 248 without the settings, X 190 / 251, V 177 / 232, VX 177 / 231,
    MV 181 / 236, MVX 181 / 235. Of them, reports at the mass of a Na or K form of another
    report: 4 / 8, X 4 / 7, V 1 / 3, VX 1 / 2, MV 3 / 7, MVX 3 / 6; reports with an
    extracted-ion peak at their time: 122 / 143, V 118 / 136, MV 115 / 133 (an adduct form has
    one too). The IP-RPLC conjugate run moves most (network: 113 reports, V 103, MV 105).
  - Synthetic oligonucleotide presets (`oligo_iprp`, `oligo_iprp_centroid`, `oligo_orbitrap`,
    `oligo_rda`, six runs each): X alone scores the same. V and VX lose one true species
    (`oligo_rda` seed 1000, the 0.7 % +cyanoethyl impurity of the main species at 7869.46 Da,
    reported 4.4 Da off): the run's other peak shows K, the main peak's region then fits a +K
    column (7854.4 Da) whose envelopes overlap the impurity's at this resolving power and take
    part of its signal. MV and MVX lose nothing; precision `oligo_orbitrap` 82 % to 85 %, the
    others as before (V also `oligo_iprp_centroid` 59 % to 65 % and `oligo_rda` 53 % to 51 %).
  - Public peptide runs (36 scored Q-TOF runs, `qtof_rplc_pos_peptide`): V harms them. The run's
    types are K, NH4 and Na in every run, and fitted in every region they let weak species hold
    most of their amount in adduct combinations: species whose base form is under half of their
    amount 20 % to 70 %, the impurities' amount in adduct forms 25 % to 60 % (the target's own
    4 % to 5 %), species 2463 to 2102. The target is found in every run with and without, its
    share of the run falls by more than 5 points in 20 runs (median 41.7 % to 27.4 %), and it
    is rank 1 in 31 runs instead of 33. NH4 adds a second fault: -NH3 and +NH4 cancel, and a
    peptide's in-source ammonia loss, which elutes exactly with it, takes the peptide as its
    +NH4 form (runs with such a species: 5 to 18; the target from 44.6 % to 5.1 % and from
    41.7 % to 2.1 % in two runs). The planned fix for that is in dev/next-version.
    On 24 of these runs, each arm with L on (L changes no species): MVX keeps the target where
    it was (median share 42.5 % against 43.5 %, no run down by more than 5 points, first in 22
    runs as without; VX 27.9 %, 15 runs down, first in 20); species 1374 against 1488 (VX
    1275), of them explained by an expected impurity class 683 against 729 (about 160 by chance
    in each); adduct forms hold 26.7 % of all amount against 21.0 % (VX 50.0 %). Read over the
    main peak only, the run's types are none in 5 runs, Na or K or both in 15, NH4 with one of
    them in 4. With `adduct_ratio_bound: 10` as well: without V the target's share holds
    (median 43.7 %), species 1586 (not explained 850 against 766), forms 16.9 % of all amount;
    with VX the target loses more than 5 points in 9 runs instead of 15 and forms hold 39.7 %,
    so the bound narrows VX's fault without removing it.
  - L lists 21 records over Confidential sample 1 with the network (6 with V, 2 with VX) and 57
    with the comb; several hold more than the base form's signal and are other species' ions
    rather than missed adducts, so the list is a review aid and its precision is not measured.
  - Run time: V reuses the first reading's candidates; with the network the 11 runs took 2099 s
    (V) and 2201 s (without), with the comb 416 s (VX) against 281 s.
  - Every arm marks the species of regions found from mass traces only with "†" (2 in
    Confidential sample 1 with the network, both run 6's rows above; 9 to 11 with the comb).
- **An adduct form's amount kept only where it follows its species**
  (`linking.trim_untracked_forms`, off in every bundled method; see "Adduct forms that do not
  follow their species" in [usage.md](usage.md)). A species' adduct column can take ions of a
  neighbour that elutes a little apart (its isotope tail, an impurity at the form's mass, its
  own forms); on the public IP-RPLC conjugate run the 6590.77 Da species' +TBA column, with
  tributylamine fitted, peaks with the main product 0.6 min before the species. With the
  setting each form's share is read on the species' core, and per scan the column keeps at most
  four times that share of the base form plus three times its fit error; the excess, where it
  is 10 % of the form or more, leaves the form and the species' total and goes to no species.
  The species' flags and `form_trim` in `results.json` name the trimmed forms and their bands.
  - No species changes on any set (Confidential sample 1, the four public Orbitrap runs, five
    synthetic oligonucleotide presets, the 63 spiked files, the 37 public peptide Q-TOF files,
    where every file reports exactly what it reports without). Confidential sample 1: 32 of 417
    forms trimmed; shares against the reviewed table, median difference 1.93 to 1.88 percentage
    points. Public runs: 12, 13, 1 and 0 forms trimmed. Synthetic: 10 of 992, no matched
    species' amount moving by more than 5 %. Spiked files: of the spikes' linked forms one moves
    towards its written amount (fitted over written 2.08 to 1.32) and one away (1.02 to 0.74).
  - With `+TBA` in `adducts.include` the setting corrects two false +TBA links in one base
    run's spiked files (6.36 to 1.06, 2.82 to 0.77), but two weak species of that base run that
    tributylamine's forms remove (6672.93 and 6979.79 Da, 0.03 % and 0.013 %) stay unreported:
    they are lost in the region's decoding, to species peaking in the same scan, before the
    per-scan fit. Tributylamine is not in the bundled list. Not yet measured on the public
    peptide runs.
- **Guards against reading a species one isotope off another's adduct form as that form**
  (`deconvolution.isotope_offset_walk`, **on by default**, and
  `deconvolution.isotope_offset_shared`, off; described in full in
  [isotope_offset_guards.md](isotope_offset_guards.md)). Where the isotopes are resolved, a weak
  species about
  one isotope spacing from a stronger species' adduct form has its isotope peaks on that
  form's, and two steps of the decoding read it as the form: the adduct walk moves it onto the
  stronger species, and the shared-evidence rule gives its evidence to that species' form
  column. The first setting refuses a walk landing 0.8 spacings or more from the lighter
  envelope's measured centre; the second frees a weak species' base envelopes from a stronger
  species' adduct column whose form, at the same charge, lies 0.5 to 1.5 spacings from where
  those envelopes are centred.
  - `isotope_offset_walk`: 8 false reports fewer over five synthetic oligonucleotide presets
    (6 runs each; 2, 5 and 1 on three of them; recall the same in every band), none more. The
    synthetic protein, peptide and polymer presets (6 runs each) report the same species (on one
    polymer run the guard refuses a walk of a candidate read 0.85 Da off the main species' +2K
    form; the main species is found all the same, its mass 0.0008 Da apart). The four public
    Orbitrap runs and the 37 public peptide Q-TOF files report what they report without,
    species for species; with the bundled method every walk taken on the public runs
    lands within 0.72 Da of the lighter envelope's centre. On the 63 spiked files (three public
    runs as base) two spikes more are found (81 against 79: a 6488.0 Da spike at 0.05 % in two
    spiked files of the IP-RPLC conjugate run) and a weak species of that run (6979.8 Da,
    0.013 %, which the run lists as the +2TEA form of 6777.31 Da reported apart) is listed as
    a species in 3 more of its spiked files; three other species appear once each and two go
    once each. Confidential sample 1: the same reviewed rows found, reports and F1; one
    species' share moves from 0.079 to 0.082 % of its run. On by default for these
    measurements: a method file that does not name it, any copy saved by 0.1.3 included, takes
    it on without a warning; only a copy saved by a development build before the switch names
    `isotope_offset_walk: false` and keeps it off.
  - `isotope_offset_shared`, with the first: 6 false reports more on four synthetic presets
    (1 or 2 each), five of them 0.5 to 1.8 Da from a stronger rendered species' form (the
    sixth one isotope off such a form as placed from a misread mass of its species); one weak
    species more in the public IP-RPLC conjugate run and in each of
    its 21 spiked files (3749.72 Da, 0.003-0.004 %, with one charge state and so listed apart,
    which its extracted-ion trace confirms and the literature does not list). In one of those
    files the 6488.0 Da spike's +Na form is reported as a species of its own, in another it is
    linked, and in a third 6432.55 Da's +TBAO form is listed apart where the first setting
    alone counts it with that species; nothing more on the other runs. In one peptide file one
    of two co-eluting species 1.28 Da apart is no longer reported. Confidential sample 1:
    nothing more. Off by default.
  - With `+TBA` in `adducts.include`: the first lists 6979.8 Da again on the public IP-RPLC
    conjugate run (as the +2TEA form of 6777.31 Da) and in 18 of its 21 spiked files, 16 more
    than tributylamine alone. 6672.93 Da, which
    tributylamine's forms also remove, comes back with the second as well only on the public
    run (at 6673.03 Da, 0.023 %, without extracted-ion confirmation: it lies 0.04 Da from
    6448.71 Da's +2TEA+Na form and may be that form) and in 2 of the 21 spiked files.
    Tributylamine stays out of the bundled list.
- **The per-scan fit's species limit is a method value** (`deconvolution.quantify_max_components`,
  20 as before). The fit of each scan builds columns for the 20 strongest species of a region
  and the others get no amount, so a region with more (the main peak of a crude peptide: 32)
  loses weaker species that the region's fit found. On that region a limit of 200 gives 197
  columns against 128 and a per-scan fit of 3.6 s against 3.2 s for 53 scans (the region's
  own fit takes 70.6 s either way). On Confidential sample 1 no region holds more than 20
  species: the 11 runs are identical with the limit at 200. On the public runs at 200: four
  Orbitrap runs 298 to 301 reports (three new ones of 0.0005 to 0.005 %, nothing gone); seven
  peptide runs 556 to 933 species with the target first in all seven as before. The limit of
  20 is what keeps a crowded peptide run's list short, so it stays the default.
- **The isotope-peak test lists a reading by the strength of each state** (no verdict uses
  it). The test's two limits (signal at 60 % of the strong isotope peaks, heights correlating
  at 0.7) do not move with the signal, although a weak cluster misses peaks by chance and a
  strong one cannot. Each tested state now carries `reading`, `strength`, `expected_found`,
  `chance`, `evidence` and `sure_missing` (see usage.md, "Charge states: the isotope-peak
  test"): the share of the strong peaks a real state of its strength would show, how often a
  peak lies at decoy positions between the predicted ones, the log-likelihood ratio of the
  pattern seen between "a state of this strength" and "chance", and the missing peaks that
  could not have been missed.
  As first built the reading set the summed scans against one noise value of the run. Measured
  on the four public Orbitrap runs (the reference state of a known species as the gauge of its
  weaker states along its elution, a dilution series within the run) that form was too sure of
  a peak: at 2 to 3 times its floor it expected 0.98 of the peaks and 0.13 to 0.69 were there,
  and it named a peak that "could not have been missed" in 18 of the 170 confirmed states of
  literature and EIC-confirmed species. The instrument thresholds each scan, and the threshold
  moves a hundredfold within a run (143 to 14 648 in one, with the injection time). Read scan
  by scan against the scan's own threshold (the 5th percentile of the peak tops it stores
  nearby), the four runs follow one curve: a peak is stored half the time at 1.1 to 1.4
  thresholds, 0.82 to 0.87 of the time at 2 to 3, always above 5. The reading is now made so
  where the scans are thresholded, and its scale takes into account that a scan stores a peak
  whole or not at all. On the same runs it expects 0.72, 0.92 and 0.99 of the strong peaks at 1
  to 2, 2 to 4 and 4 to 10 thresholds where 0.64, 0.89 and 0.99 are found, and names a missing
  peak in 2 of the 170 states.
  What it does not do is tell real weak states from others: of the states the fixed share
  rejects whose trace follows the reference state's, the reading (evidence of 3 or more, no
  sure peak missing) would pass 16 of 24 in literature and EIC-confirmed species and 11 of 14
  in species the EIC check does not confirm. It stays a listing. On the Q-TOF peptide runs it
  is not made: nearly every position of those scans holds counts.
- **The isobaric split's form floor is a setting** (`linking.isobaric_min_form_percent`, 10 as
  before). A split stays a candidate below this share of what its form's column holds; that
  amount counts the split itself and what co-eluting species put into the column, so one
  species' share moves with what else the fit holds (the phosphodiester row above: 14 % and
  9 %). Over Confidential sample 1 (four settings each) and the synthetic `oligo_rda` runs the
  floor alone stopped that row and nothing else: every other excess under 10 % of its form was
  under 0.5 % of the run as well. At 0 the run's share (`isobaric_min_percent`) is the only
  floor: the row is split again, the other ten runs are unchanged, and nothing changes without
  `coelution_subset`. `results.json` names the setting (`software.settings`,
  `isobaric_split.min_form_percent`).
- **How a charge network is judged.** "Reports not confirmed <= 64" on the four public runs is
  dropped: 53-54 of a network's are real envelopes too weak to confirm (the comb has 43), so no
  network can meet it and it counts weak real signal as error. In its place:
  1. no true species lost (paper, SI and traced species; the reviewed rows of Confidential sample 1
     that the pipeline finds without the change): a hard requirement;
  2. reports that look like species and are not (singly charged background, harmonics, noise or
     artifacts) are counted on their own, each carrying its class in the report, and are at most
     half of the v5 networks' count without the restraint (28 and 22, so 14 and 11; the comb
     has 1);
  3. real envelopes that cannot be confirmed are listed apart and are not counted as false
     positives.
- **Synthetic peptides on a Q-TOF** (`qtof_rplc_pos_peptide`, a new bundled method, and
  `lcmsdeconv synth --preset peptide`). Full-profile spectra of resin-made peptides of 0.8 to
  6 kDa: charges read from resolved isotopes on a time-of-flight instrument
  (`isotope_charges: true`), a peak's reading shared with its neighbour
  (`isotope_neighbour_share`), the floor under a full-profile spectrum taken off before it is
  read (`subtract_baseline`), and a monoisotopic mass reported where the isotope pattern is
  resolved. The synthetic generator makes what a solid-phase synthesis leaves beside the
  product (deletions, truncations, double incorporations, and modifications of the full chain:
  oxidation, water and ammonia loss, tBu, Pbf, acetyl, trifluoroacetyl, piperidide). See `docs/usage.md`, "Full-profile spectra", and `docs/benchmarks.md`,
  "Synthetic peptides on a Q-TOF".
- **Training recipe v6**: v5 with a sixth component, resin-made peptides on a Q-TOF, whose
  frames carry the isotope channels whatever the instrument; a network trained so records it
  (`iso_by_method`) and reads the channels by the method's `isotope_charges` setting. Earlier
  networks read as before. The GPU training package trains v6. See `docs/training.md`.
- **A candidate renamed onto its lighter adduct partner takes that partner's gate verdicts.**
  Where a species' adduct form (+Na, for example) outscores the species itself, the adduct
  dedupe keeps the stronger candidate and moves it down to the species' mass. 0.1.3 then cleared
  the candidate's gate record, because its gate had measured the heavier form. Without accepted
  charge states the templates are placed by the overlap search alone, which stops at the edge of
  its window; on an Orbitrap frame at this mass that is one grid bin short of the isotope peaks,
  so the first fit held about 8 % of the envelope, a real species 20 Da lighter took most of the
  rest as its +Na form in the second pass, and the product itself was dropped as evidence shared
  with that column. In the second-dimension peak of the siRNA antisense strand of Zenodo
  18592075 the product was so reported at 7644.67 Da in place of 7663.48 Da (theoretical
  7662.90). The moved candidate now takes the gate verdicts of the partner it was moved onto
  when that partner has at least half its score (`hold_ratio`); under that it has none, as
  before, since a much weaker partner may be a species of its own that would take the stronger
  one as its adduct form. Measured with the comb, before and after: the siRNA run reports the
  product at 36.81 min at 7663.48 Da (rows of the paper's Table S4 found: 6 to 7 of 9), with
  changes only inside that peak; the antisense oligonucleotide run of the same record is
  unchanged (52 species); of the four public runs three are unchanged and IP-RPLC GalNAc gains
  one report (3012.88 Da at 14.46 min, 0.007 %, EIC-confirmed), paper and SI species 20/20 and
  29/29 as before; the 11 runs of Confidential sample 1 are unchanged species by species; the
  synthetic presets (`protein_tof`, `oligo_iprp`, `polymer`, `oligo_rda`, three runs each) score
  the same. With the networks the public runs change by one weak unconfirmed report each on
  two of them.
- **One intensity type for the Thermo and mzML readers.** The Thermo reader gave single-precision
  intensities and the mzML reader double precision, so a run read from the raw file and from an
  mzML copy differed in the TIC peak table and the purities by up to 9e-6 relative (species and
  masses the same). Both now keep the file's intensities and sum in double precision; the TIC
  and purity numbers of raw runs change in the sixth or seventh significant figure.
- **mzMLb files without a chromatogram index are read** (files written with the spectra only).
- **Small mzMLb files open on Python 3.14.** pyteomics' mzMLb reader moves its place in the mzML
  document by the bytes it asked for, not by those it got, so a buffered read that reaches the
  end of the document leaves the buffer believing it is further on than it is. When the whole
  document fits in one buffer and the parser goes back to its start, it reads from the middle
  and the file fails to open ("Start tag expected, '<' not found"). Python 3.14 reads in 128 KiB
  blocks (Python 3.13 in 8 KiB ones), so a file whose document is some 40 to 128 KiB long (ten
  to a few dozen scans) could not be read there, nor in the browser version, whose Python reads
  alike. lcmsdeconv now opens mzMLb files through pyteomics' stream with its read repaired to
  move by the bytes read (`lcmsdeconv.io.mzmlb`); pyteomics itself is not changed, and a file
  that was read before reads the same, scan for scan.
- **Less memory on full-profile runs.** A region's scans are summed on the union of their m/z
  axes in one sweep, which holds about twenty arrays as long as the region's points: 4 GB for a
  region of 25 million points. Regions of more than 8 million points are now swept one slice of
  the axis at a time (`core/profile.py`, `profiles_on_union`). Smaller regions are summed exactly as before, to the bit (a
  95-scan region of a thresholded time-of-flight run holds 1.3 million); in the sliced sum the
  values differ from a single sweep's in the rounding (results within 3e-7 relative on the run
  measured, the same species). A 1.5 GB full-profile peptide run went from 8.4 to 6.0 GB.
- **Oligonucleotide sample information with modified residues and end groups**
  (`lcmsdeconv.chem.target`; the notation is described in Chinese in `web/app/docs/sample.md`).
  A sequence can be written residue by residue as papers and order forms print it
  (`mA*fC*dG dMeC`, `/5AmMC6/dAdC`, `5'-dA-dC-3'`), from a library of 41 residues, 4 spacers
  and 15 end groups (`lcmsdeconv.chem.oligo_library`; formulas as nucleoside monophosphates
  less water). Codes that name a base modification without the sugar (`m5C`, `5mC`, `MeC`,
  `m5U`) follow the backbone (`m6A`, an RNA residue of the library, is an error in a DNA
  chain); a sequence with RNA-only units or ends (`Ψ`, `m1Ψ`, `rm6A`, a cap, a 5'-triphosphate,
  in the sequence or in the 5'/3' field) and no backbone is read as RNA with a warning, and with
  backbone `dna` it is an error. Further
  spec keys: `linkage_convention` (`star_ps`, the default: `*` marks a PS
  linkage; `star_po`: `*` marks a PO linkage and the rest are PS, as in Table S1 of an
  IP-HILIC study of model PS oligonucleotides), `end_groups` (named end groups given by a
  SMILES whose `*` is the terminal oxygen, the formula of R, the net change, a library name or a
  mass alone), `reference_mass` and `reference_mass_kind` (a published mass, compared with the
  computed one, with a hint at a PS/PO or mass-kind mix-up), and `notation`. SMILES are read by
  a small reader of the package's own (`lcmsdeconv.chem.smiles`, standard library only).
  A target whose end group is given by its mass alone has that kind of mass only (no formula,
  no isotope pattern). Residue compositions take residue codes (`{"dMeC": 4, "dA": 3}` or
  `"dMeC 4, dA 3"`). Related products: n-1 of a modified sequence with the lost residue's own
  composition, and the product without each end group other than phosphate. A spec that uses
  none of this (letters, OH or phosphate ends, no new keys) gives exactly the result it gave
  before; specs that failed before may now succeed (`AC+GT`, `ACGI`, `pACGT`, `ACGTp`, codes
  such as `dMeC`) or fail with a different message. The Word and PDF reports print the sample in
  Chinese (keys, values and mass kinds; a mass that is not given reads `—`, not `— Da`). The
  spreadsheet's `样品信息与理论值` sheet keeps each key and value of the sample as before (columns
  `项目` and `值`, so a script that reads them by key still works) and adds the Chinese reading
  in a fourth column `说明`.
  Two engine operations for the browser page: `target_library` (the library with masses) and
  `target_rows` (`lcmsdeconv.chem.oligo_table`: a pasted table split into name, sequence and
  mass per row, each row computed with the table's mass as its reference; rows copied with a
  cell per residue, a cell per line, a wrapped line that starts with `*` or a mass on a line of
  its own are read as one row each; a footnote saying
  what `*` marks and a header naming the mass kind are reported as hints, and a row with one
  undefined end-group name gets the net mass the table implies for it).
- **Where each method can read a monoisotopic mass is now measured and documented**
  (validation.md; no code change). Sweeping each shipped method over 0.5-80 kDa with its own
  charge range and threshold gives the mass up to which at least one charge state resolves its
  isotopes: 22.5 kDa for the peptide method (so its whole 0.5-12 kDa range), 15.0 kDa for the
  protein and the two 30 000-resolution oligonucleotide methods, 10.0 kDa for the RDa method at
  its threshold of 1.5 peak widths (7.5 kDa at 2.0, which is why it keeps 1.5) and 35.0 kDa for
  the Orbitrap top-down method.

## Changes in 0.1.3

0.1.3 lists every adduct form it identifies beside its parent and merges the forms into their
parents on request; identifies the forms of a +177.16 Da unit (`rda_iprp_neg_oligo`) and a +201.35
Da form (`orbitrap_iprp_neg_oligo`) at the run level; judges heavy readings of lighter species by
their isotope combs; splits species isobaric with an adduct form from it by their elution profile
(`rda_iprp_neg_oligo`); integrates UV traces by events and reads which UV peaks count in the UV
purity from the run's MS evidence; requires every MS scan's polarity to be tagged in the file or
stated (exit code 3); reports monoisotopic masses beside average masses; and stamps method files and
results with the version. "Migrating from 0.1.2" (below) says what changes for existing method
files, scripts and results.

**Real-data numbers.** The numbers these notes give from real runs for the identify-only states of
the +177.16 Da unit, for the split of species isobaric with an adduct form and for the UV purity's
scope come from the runs of one sample, one LC method and one instrument; those for the +201.35 Da
form come from the two public IP-RPLC runs of `docs/benchmarks.md`. Each can be switched off
on its own: `deconvolution.adducts.identify_only: []`, `linking.split_isobaric_forms: false` (or
`--no-isobaric-split` for a run) and `quant.uv_purity_scope: all`.

### UV integration and the UV purity's scope

- Every bundled method's UV slope threshold is read from the trace's noise
  (`integration.uv.slope_sensitivity: 0`), per one-minute block (`slope_noise: blocks`) but in
  `orbitrap_topdown` and `polymer_pos`, which read it from the noise in 0.1.2 already and keep
  reading it over the whole trace (`slope_noise: trace`). The six that set 1.0 in 0.1.2
  (`hilic_glycan`, `iprp_neg_oligo`, `orbitrap_iprp_neg_oligo`, `rplc_pos_protein`, `sec_native`,
  `small_molecule_switching`; and `rda_iprp_neg_oligo`) integrated only UV peaks taller than about
  0.07 AU at a peak width of 0.1 min: their UV tables now hold the smaller peaks too, and the UV
  purity counts them. On a trace in larger units (counts; the synthetic presets' UV) 1.0 per min lay
  below the noise, and the tables held the noise's maxima: those are left out now. A threshold set
  by hand (a number above 0) is still allowed; the integration warns where it is more than ten times
  what the trace's noise needs, where it found one peak or none in a trace that holds more resolved
  maxima tall enough for a threshold read from its noise to integrate, and where a threshold read
  from the noise found no peak in a trace that is one band (a trace without baseline, which a
  noise-based threshold cannot read). A method that leaves the UV's `slope_sensitivity` or
  `slope_noise` out (a `uv` block without them, no `integration` block or one without a `uv` block,
  a method made in code, and so a run processed without a method) reads 0 and `blocks`; a method
  file written before 0.1.3 reads 0.1.2's values.
- New integration settings, per signal, off by default (`docs/usage.md`, "UV integration"):
  `peak_end` (`settled`: touching peaks share one straight baseline with drop lines),
  `shoulders: drop` now cuts shoulders off with a drop line (code `S`; 0.1.2 read the setting but
  never split a shoulder; `tangent` is read as `drop`), `slope_noise`, `height_snr_reject` and
  `derivative` (`savgol`: a Savitzky-Golay slope; compared with the bunched derivative on real and
  synthetic UV traces it was no better on both, so it is a setting).
- `quant.uv_purity_scope` (`all`, the default and 0.1.2's reading; `sample`; `ms`): which UV peaks
  count in the area-% purity, from the run's MS evidence - the sample's elution zone, the species
  signal over each peak's span, the ion current, broad humps (`docs/usage.md`, "UV purity: which
  peaks count"). With `sample` or `ms` every reading is written, the chosen one primary; each row
  says whether and why it counts, and `purity.scope` holds the readings' main % and the evidence's
  settings. New: `uv_ms_min_response`, `uv_hump_width`, `uv_zone_margin` (13 peak widths). The
  species a broad hump carries (a column wash elutes what the column kept) do not stretch the
  zone over it, and such a hump wholly outside the zone is not counted in `sample`; the run warns
  where a hump carries the sample's species.
- The UV-to-MS delay is a volume (`acquisition.uv_ms_delay_ul`) over the flow rate (a flow-rate
  trace in the file, else `acquisition.flow_rate_ml_min`); without one it is estimated from the run,
  with a warning (`docs/usage.md`, "UV-to-MS delay").
- A blank run's UV trace is subtracted where it coincides with the run's baseline
  (`acquisition.uv_blank`, a relative path read from the method file's folder; `--uv-blank FILE`;
  `results.json`'s `uv_blank` records the decision and why; `docs/usage.md`, "UV blank"). It must
  have been recorded over the analysed span (the window, or the whole run without one; to within
  one peak width at either end), else it is not subtracted. It is aligned in retention time within
  0.5 min, each shift judged on the baseline it covers, so a blank recorded over the sample's own
  span is aligned too; only its shift can leave an end of the span uncovered, and there its level
  at its end is subtracted (`uncovered_min`).
- `--rt-window START END` sets the analysis window for a run; the window cuts the UV trace on its own
  time axis.
- `rda_iprp_neg_oligo`: the `sample` reading primary, `peak_end: settled`, `shoulders: drop`,
  `peak_width` 0.1 min (0.2 before), `height_snr_reject` 10, `uv_hump_width` 6 and
  `uv_zone_margin` 13.
- The report's purity table, the desktop application's (a reading chooser) and the provenance
  (`uv_purity`) show the readings and each peak's decision.
- Known issue: a broad column wash whose rise stays under the block threshold may not be integrated
  (or, with `peak_end: settled`, only over its top), so the `all` reading can leave it out (on the
  synthetic `oligo_rda` preset, 6 of 8 seeds); set a window that ends before the wash, or check the
  UV table.
- The scope's rules and `rda_iprp_neg_oligo`'s UV settings were set on the runs of one sample, one
  LC method and one instrument (above).

### Adduct forms identified, merged on request

- Every adduct form a run identifies is listed with its parent, adduct and amount: the species'
  own adduct columns ("fitted"), forms reported apart and counted with it ("folded"; 0.1.2 dropped
  these from every list) and species listed apart as its forms ("marked"). `results.json` has an
  `adduct_forms` block after `impurities`; `adduct_forms.csv` (new) lists them.
- Every species carries its base-form amount and its merged amount (its forms counted in):
  impurity rows add `area_merged`, `percent_base`, `percent_merged`, `n_adduct_forms`,
  `n_forms_kept_out`; `purity.ms` adds `main_percent_base`, `main_percent_merged`, `basis`;
  `species.csv` adds those columns and `amount_basis`; the report's and the desktop application's
  species tables show the merged amount ("Area (merged)") beside the two areas of 0.1.2.
- `quant.merge_adduct_forms` (false in every bundled method), `--merge-adduct-forms` /
  `--no-merge-adduct-forms` and the desktop application's "Merge adduct forms into their parents"
  box choose which percent is the primary `percent`. With the default every value of 0.1.2
  (`percent`, `area`, `area_all_forms`, `main_percent`) is unchanged; a run warning says how many
  forms were identified and how to merge them.
- The merged amount leaves out forms a guard doubts, flagging the species: a fitted column beyond
  its species' own adduct ladder or on a stronger co-eluting species' isotope envelope
  ("contested"), and an adduct state a modification of the class matches as read or one isotope
  off ("ambiguous": an ammonium form and an oxidised impurity). A species reported apart that
  0.1.2's modification check kept from being identified is now flagged "ambiguous: <state> form of
  <parent> or <modification> impurity".
- Two identification changes are new settings, off in every bundled method, so a run identifies
  forms as 0.1.2 did: `linking.identify_read_off` identifies a form whose mass reads one isotope
  off its state, flagged "form read one isotope off"; `linking.mark_evidenced_only` marks forms
  listed apart with the adducts the run evidences only, as the fold folds them, not with every
  adduct of the mode. Neither passed the checks it was held to: on the synthetic benchmark the
  first took a true impurity for an amine form of a stronger species read one isotope off (and on
  synthetic peptide runs it left two of nine such forms unidentified, where one was allowed), the
  second left weak amine forms unmarked where no region evidenced the amine, which lowered
  precision.
- The marking's band test (in one region, each species' apex inside the other's band at half
  height) reads the band from a species' first to its last scan at half height or more, widened by
  1.5 scan steps on each side: the trace crosses half height within a step beyond those scans, and a
  sampled apex lies within half a step of the true one. At a scan a second, a form whose share of its
  parent rises on the parent's flanks can peak one scan beyond the parent's last scan at half
  height; 0.1.2 left such a form a species of its own. The synthetic benchmark's scores and the
  results of the four public Orbitrap runs are unchanged.
- The package's scorers count a species marked as another's adduct form with its parent, not as a
  report (`score_species(..., forms="separate")` and `--forms separate` score as 0.1.2 did);
  `scripts/benchmark_synth.py` prints both.

### Identify-only adduct states: the +177.16 Da unit and the +201.35 Da form

- `deconvolution.adducts.identify_only` lists adduct states never fitted as adduct columns,
  identified at the run level only (folded, or marked within the tolerance of a form read apart),
  only where the run evidences what their adducts require, and only up to an amount bound (half the
  parent's base form for one unit, counting with the species the parent's adduct columns at its
  mass that the parent's own ladder does not explain). `results.json` names those a run used
  (`adduct_forms.identify_only_active`).
- `rda_iprp_neg_oligo` lists the forms of a +177.16 Da unit (composition unknown; monoisotopic
  shift 177.159 ± 0.006 Da measured, average shift 177.31 ± 0.05 Da) that a tripropylamine-HFIP
  mobile phase can put on a species: `+177.16`, `+177.16+H2O`, `+TPAO+177.16`, `+2×177.16`. 0.1.2
  reported them as species of their own (0.4-17 % of a run each); they are now identified as their
  parents' forms and listed with them. Under the method's `ps_rna` class a species at
  `+TPAO+177.16` above its parent stays a species, flagged ambiguous with two 2'-OMe
  phosphorothioate n+1 impurities. The unit's shifts and the amount bound come from the runs of one
  sample, one LC method and one instrument.
- `orbitrap_iprp_neg_oligo` lists `+TBAO`: a form 201.35 Da above a species, which co-elutes with
  every major species of the public IP-RPLC runs and which 0.1.2 reported as a species of its own
  (the "+201.4 Da form" of `docs/benchmarks.md`). Its mass matches tributylamine N-oxide
  (C12H27NO, registered as the adduct `TBAO`), an oxidation product of the ion-pairing amine
  there; nothing but the mass supports it. It requires nothing, so every run of the method uses
  it; remove it (`identify_only: []`) for a mobile phase without tributylamine. On the four public
  runs (`scripts/validate_oligo_runs.py`, comb, no analysis window) the two IP-RPLC runs report 156
  species instead of 174: the nine "+201.4 (unassigned)" reports are identified as forms, as are
  seven reports that were EIC-confirmed and three unconfirmed ones (and one unconfirmed report of
  0.025 % appears); the 20 paper species and the 29 SI-listed ones are all still found, and the
  IP-HILIC runs are unchanged. With the GPU-trained v5 networks the +201.4 Da reports go likewise
  and no truth species is lost. Tributylamine itself (`TBA`, 185.35 Da) is not listed: TBAO is
  16.00 Da heavier, as a phosphorothioate is 16.07 Da heavier than its PS-to-PO form, so a
  species' +TBA form can be read as its co-eluting PS-to-PO form's +TBAO (three of the forms
  identified on the public runs read both ways).

### Heavy readings of lighter species, judged by their isotope combs

- The harmonic-reading rule (`refine.drop_harmonic_readings`) also reads the isotope combs of
  lighter species. Where the instrument resolves a lighter species' isotopes but not a heavier
  component's (heavy species on a time-of-flight instrument: at a resolving power of 15 000 an
  8 kDa oligonucleotide's isotopologues are 1.9 peak widths apart, a 16 kDa species' 0.9), a fitted
  column of the heavier component whose window shows the comb of a charge at most 1 / 1.25 of the
  column's (`decode.isotope_comb_charge`) is that lighter species' ion read at another charge, not
  the component's own. A component whose fit lies mostly on such columns and on stronger
  components' ions is dropped as a harmonic reading, now also where no stronger component of
  another mass pairs with it (0.1.2 judged only components with such a partner), and the ions of a
  reading dropped beside a stronger partner stay that partner's for the weaker components judged
  after it. The comb's
  readings of co-eluting species at higher charges that 0.1.2 reported as heavy species (rational
  multiples, multiples of adduct forms, patchworks over the ions of several species) go; a genuine
  heavy species, whose envelopes are humps of its own, and a dimer, whose odd charge states are its
  own, stay. The remaining species' amounts rise by the share the readings held.
- Known issue: a reading at a multiple of the mass of a species that elutes in a region of its own
  can still be reported. Judged against that species alone, its columns at multiples of the
  species' charges are read as the species' ions, but its fit on the charges in between, where no
  species has ions, counts as its own. On the cross-item test's synthetic time-of-flight run with
  the later species two elution widths after the main species, a reading at three times the later
  species' mass was reported on 3 of 4 noise draws, at 0.6 % of the run, and another heavy reading
  in its region, at 0.4-0.5 %, on two of them (`tests/test_v013_outputs.py`, the strict xfail).
- Centroided spectra are drawn as Gaussian peaks of the instrument model's width for this test
  (read as a profile, a union of centroided scans' sticks shows no comb).
- It judges only columns whose isotopes the instrument does not resolve (spacing under two peak
  widths): species above 1.00336 R / 2 on time-of-flight methods (7.5 kDa at 15 000, 15 kDa at
  30 000) and heavy species on Orbitrap methods (`orbitrap_topdown`'s model: above about 19-30
  kDa). Methods that keep multimers (`sec_native`, `suppress_multimers: false`) and species whose
  isotopes the instrument resolves (Orbitrap oligonucleotides, small molecules) are untouched; the
  four public Orbitrap runs give the same results with the comb test as without it.
- On the synthetic benchmark (comb, `scripts/benchmark_synth.py`, the comb test off against on)
  precision rises on the time-of-flight presets (seeds 1000-1039: protein_tof 0.424 to 0.426,
  oligo_iprp 0.512 to 0.535; polymer, 1000-1079, 0.755 to 0.760), false reports fall from 54 to 39
  on the flat 15 000 time-of-flight oligo_rda preset (its 8 fresh seeds) and from 44 to 37 on
  centroided scans (oligo_iprp_centroid, 12 seeds, two true species more), and no true species is
  lost (one match goes that the scorer's retention-time tolerance alone made, of a reading in
  another species' region). The GPU-trained v5 networks' results change on a few time-of-flight
  oligonucleotide runs only, none for the worse.
- New: `deconvolution.harmonic_comb_test` (default true; false keeps 0.1.2's judgement), written
  to `results.json`'s `software.settings`. In the provenance a harmonic reading dropped without a
  stronger partner has an empty `attributed_to`.

### Species isobaric with an adduct form, split by elution profile

- `linking.split_isobaric_forms` (on in `rda_iprp_neg_oligo`, off in every other bundled method and
  by default): every identified adduct form (a fitted or folded column, a species marked as a form)
  is tested against its parent's elution profile, and a species isobaric with it that elutes apart
  from the parent is split from it into a species of its own, flagged and named in `isobaric_with`
  (the parent, the form, the form's amount before and after). An excess that is small (below
  `linking.isobaric_min_percent`, 0.5 % of the run, or 10 % of its form) or whose ions do not stand
  above their chance level (read off the envelopes the species list holds there) on three charge
  states that no co-eluting species' listed envelope overlaps (and on two thirds of those where its
  form stands out) stays in the form, a candidate named in the parent's flags and the checks.
  `--no-isobaric-split` turns it off for a run; the desktop application shows the reading without
  the split ("Show split species as part of their parent's form").
- New `results.json` blocks where the split is on: `adduct_profile_checks` (every test that found
  an excess, with its outcome, and ladder steps that depart from independent attachment), `noise`
  and `isobaric_split`; `isobaric_with` on split species and, where the run split one, on every
  impurity row; `species.csv`'s `isobaric_with` and the form's amounts before and after the split;
  a report section; provenance `profile_tests`, `eic.sigma` and the merge kind `isobaric_split`.
  Methods with the split off write none of them.
- The per-scan template fit records each column's standard error (not written; the fit's amounts
  are unchanged).
- The cases that motivated the split come from the runs of one sample, one LC method and one
  instrument; its thresholds from synthetic runs. The synthetic spectra held no other species; on a
  spectrum crowded with other species' ions the chance level is set by those ions, and a species
  isobaric with a form can stay a candidate. Where the species list holds those ions, the level is
  read off their envelopes and the charge states they overlap are not counted (on synthetic spectra
  crowded with 30 listed co-eluting species, at a tenth and at 3 % of the test's signal, a species
  isobaric with the form was split in 9.3 and 2.6 % of the tests that passed the profile
  statistics, against 82 and 46 % uncrowded, and none of the other envelopes' excesses or unlisted
  species' forms was split).
- Known issue: a species isobaric with an identified form that co-elutes with its parent within
  about half a peak width stays in the form: on the synthetic `oligo_rda` preset one such species of
  eight seeds, which 0.1.2 reported, is reported by no predictor. Where the split moves amounts
  between a form and a species, the GPU-trained v5 networks' merged amounts on that preset are
  slightly further from the truth than 0.1.2's (median |log2(reported / true)| 0.544 -> 0.556 and
  0.555 -> 0.623); the comb's are closer (0.454 -> 0.438).

### Every MS scan's polarity tagged or stated

- A run whose MS scans carry no polarity tag (some converters leave it out) and whose polarity
  nobody states is not processed: the command line stops with exit code 3 and names the remedy
  (`--assume-polarity positive`, `negative` or, for a polarity-switching run, `cycle`). 0.1.2 read
  such scans as positive, silently. So is a stated polarity the run's tags contradict, and a method
  polarity (`acquisition.polarity`) with no scans in the run, which 0.1.2 processed to an empty
  result.
- New: `--assume-polarity` and the method setting `acquisition.assume_polarity` (null, positive,
  negative, cycle); the desktop application's "Untagged scans" choice. A statement is used only for
  scans without a tag; scans the file tags keep their polarity.
- `results.json` holds a `polarity` record (after `lock_mass`) where untagged scans were read with a
  stated polarity; the report's header and the provenance page name it.
- Exit codes: 0 processed, 1 any other error (a method file with a malformed setting: "Error:
  method ..."), 2 usage, 3 polarity, a malformed `acquisition.assume_polarity` in a method file
  included (`docs/usage.md`, "Exit codes").
- The mzML and mzMLb readers read a scan's polarity from its PSI-MS polarity term, from a `scan
  polarity` or `polarity` parameter (positive, negative, + or -) or, failing those, from the sign of
  a Thermo filter string; a scan with none of them is untagged (`Spectrum.polarity_tagged`), where
  0.1.2 read it as positive. The mzML writer writes such a scan without a polarity, and
  `read_text_spectrum` gives an untagged scan unless its `polarity` argument states one.
- `acquisition.polarity` is checked where a run is processed: a value other than auto, positive,
  negative, both or null is a polarity error (0.1.2 processed it as auto). A run with no MS scans
  but a UV trace has the trace integrated alone, with a warning (and no empty TIC table); one with
  neither is a polarity error. The run warns where the analysis window holds no MS scans, or none
  of a polarity processed, and, under `auto` or `both`, where another function of a Waters run
  holds a polarity the function read has no tagged scan of (`--waters-function`).

### Monoisotopic and average masses

- Every species carries its average mass (`mass_average`) and, where the isotopes are resolved and
  the monoisotopic peak is read reliably, its monoisotopic mass (`mass_mono`; otherwise null, with
  `mass_mono_reason` saying why), in `results.json` (`species[]`, `impurities[]`), `species.csv`,
  the report, the provenance and the desktop application (`docs/usage.md`, "Monoisotopic and
  average masses").
- `deconvolution.mass_type` chooses which of the two is the primary `mass`: `average` (every
  bundled method), or `mono` (the monoisotopic mass where it is read, the average mass, flagged,
  elsewhere). `auto`, which every bundled method and every method file saved by 0.1.2 said, is
  read as average, as it always was, with a run warning. The setting was read nowhere before
  0.1.3, so no primary mass of a bundled method changes. Another value is refused where a method
  file written by 0.1.3 is loaded; a file written before 0.1.3 loads it and reads it as average,
  with a warning.
- New: `deconvolution.mono_min_spacing_fwhm` (default 2.0; 1.5 in `rda_iprp_neg_oligo`, which then
  reads species to 10 kDa) and `--mono-min-spacing-fwhm`.
- Where a run's isotope peaks are, at the median of its species, more than 1.4 times as wide as the
  method's instrument model says (an `instrument.resolution` above the data's), no monoisotopic
  mass of the run is reported and the run warns once, naming `instrument.resolution`; nothing else
  of the run changes. `lcmsdeconv synth` runs (time-of-flight, at a resolving power drawn per run)
  processed with a method of a higher one show it.
- Differences between species (annotation, adduct forms, the impurity table's `delta_vs_main`)
  compare like with like: monoisotopic masses where both species report one as `mass`, else
  average masses (with `delta_type`), never one of each.
- `species.csv` writes the columns of 0.1.2 in their places and then `mass_type`, `mass_average`,
  `mass_mono`, `mass_mono_reason` and `delta_type`.
- Known issue: the monoisotopic decision sums the fits of every resolved charge state unweighted,
  so a weak state can make it refuse a mass (the reason it gives in `mass_mono_reason` is right);
  weighting the states is planned.

### Method files and results carry the version

- `Method.to_yaml` writes `lcmsdeconv_version` as a method file's first key, and every bundled
  method carries it.
- `results.json` has a `software` block after `method`: the version that processed the run
  (`lcmsdeconv`), the version that wrote the method file (`method_written_by`, null for a file
  written before 0.1.3) and the effective values of the settings 0.1.3 added (`settings`).
- The package's version is 0.1.3.

## Migrating from 0.1.2

- **Method files.** A file without `lcmsdeconv_version` was written before 0.1.3 and is read as
  0.1.2 read it. Every setting it lacks takes its default, as before; in particular:
  - `deconvolution.mass_type: mono` had no effect in 0.1.2 (the bundled `orbitrap_topdown` said it,
    so every copy saved from it says it too): it is read as average, with a warning, so that the
    file's primary masses stay those 0.1.2 reported. To make monoisotopic masses primary, add
    `lcmsdeconv_version: 0.1.3` to the file (or save it with 0.1.3's `Method.to_yaml`) and keep
    `mass_type: mono`;
  - `auto` is read as average in every file, with a run warning ("set mono for monoisotopic primary
    masses");
  - a file named like a bundled method that lacks settings the bundled method now sets to other
    than their defaults gets a warning listing them (for `rda_iprp_neg_oligo`:
    `deconvolution.mono_min_spacing_fwhm`, `deconvolution.adducts.identify_only`,
    `linking.split_isobaric_forms`, the UV's `peak_end`, `slope_noise`, `height_snr_reject` and
    `quant.uv_purity_scope`, `uv_hump_width`; for the six methods above, `slope_noise`, and for
    `orbitrap_iprp_neg_oligo` also `deconvolution.adducts.identify_only` (`+TBAO`)), and so does
    one that holds a value the bundled method changed in 0.1.3 (the UV's `slope_sensitivity` 1.0, now
    0; `rda_iprp_neg_oligo`'s UV `peak_width` 0.2, now 0.1, and `shoulders` off, now drop): copy them
    from the bundled method to use 0.1.3's changes.
  - a keyword setting outside its values (`peak_end`, `slope_noise`, `shoulders`, `derivative`,
    `quant.uv_purity_scope`) is refused in a file written by 0.1.3 and read as its default in a file
    written before;
  - the UV's `slope_sensitivity` and `slope_noise` where the file leaves them out are 0.1.2's: 1.0
    by hand where its `uv` block lacks the threshold (from the noise where it has no `integration`
    block), the noise read over the whole trace (`trace`); an `integration` block without a `uv`
    block integrates the UV with its `tic` block's settings. A file written by 0.1.3 reads 0 and
    `blocks` there, and an `integration` block without a `uv` block gives the UV the default
    method's.
- **0.1.2 reading a 0.1.3 file** ignores the keys it does not know (`lcmsdeconv_version`,
  `assume_polarity`, `mono_min_spacing_fwhm`, `identify_only`, `merge_adduct_forms`,
  `harmonic_comb_test`, `split_isobaric_forms`, ...) and reads untagged scans as positive.
- **Scores.** The package's scorers count an identified adduct form with its parent; pass
  `forms="separate"` (`--forms separate`) for 0.1.2's numbers.
- **Runs whose scans lost their polarity tags** stop with exit code 3 where 0.1.2 processed them:
  state their polarity (`--assume-polarity`, or `acquisition.assume_polarity`).
- **Species isobaric with an adduct form** (`rda_iprp_neg_oligo`): a species split from a form is
  listed with `isobaric_with`, and its parent's form amount (and all-forms amount) is lower by what
  it took; `--no-isobaric-split` (or `linking.split_isobaric_forms: false`) gives the reading without
  the split.
- **UV tables and UV purity.** The bundled methods' UV integrations find the peaks 0.1.2's slope
  threshold of 1.0 left out on an AU trace, so their UV purities count more impurities (on a
  trace in counts they leave out the noise's maxima it integrated); `slope_sensitivity: 1.0`
  with `slope_noise: trace` gives 0.1.2's tables. Runs processed without a method (the command
  line without `--method`, `process_run` without one) also read the UV's noise per one-minute
  block (0.1.2: over the whole trace), so their UV tables and UV purity can change; a method with
  `slope_noise: trace` (and the default method's other settings) gives 0.1.2's.
  `rda_iprp_neg_oligo`'s UV purity follows the `sample` reading (`quant.uv_purity_scope: all`
  counts every peak, as 0.1.2 did, with the new integration), and its `purity.rows` list every UV
  peak, those not counted with `area_pct` null. A copy saved by 0.1.2 keeps 0.1.2's settings, with
  the warning above.
- **Heavy species on time-of-flight runs.** Heavy components that are readings of lighter species'
  ions at other charges are no longer reported, and the other species' percents rise by what they
  held; `deconvolution.harmonic_comb_test: false` reports them as 0.1.2 did.
- **Results.** The added fields are additive: `results.json`'s `software` block and each species'
  `mass_average`, `mass_mono` and `mass_mono_reason`; the impurity rows' `mass_type`,
  `mass_average`, `mass_mono`, `mass_mono_reason` and `delta_type`; `purity.ms.main_mass_type`;
  five columns at the end of `species.csv` (then those of the adduct forms: `area_merged`,
  `percent_base`, `percent_merged`, `n_adduct_forms`, `n_forms_kept_out`, `amount_basis`; and,
  where the run split a species from an adduct form, `isobaric_with`,
  `isobaric_form_amount_before` and `isobaric_form_amount_after`), the `adduct_forms` block and
  `adduct_forms.csv`; with the split on, `adduct_profile_checks`, `noise`, `isobaric_split` and
  `isobaric_with`; `polarity` where untagged scans were read with a stated polarity; with a UV
  purity scope, `purity.scope` and each purity row's `counted`, `counted_in`, `excluded`,
  `area_pct_all`, `ms_relative_response`, `ion_excess_z`, `same_species_as`; `uv_blank` where a
  blank was given; the run warnings above (`auto`, a 0.1.2 file's `mono`, settings a bundled
  method's copy lacks or holds at 0.1.2's value, isotope peaks wider than the method's model, the
  UV slope threshold, the UV-to-MS delay, the UV blank). `docs/usage.md`, "What each file holds",
  lists the keys and columns in their order. The masses 0.1.2 reported are unchanged for every
  species both report (the primary `mass` of a method saying `average` or `auto` is the average
  mass); which species are reported, and their amounts, change only as the bullets above say (heavy
  readings on time-of-flight runs, the identify-only forms, the isobaric split, the UV integration
  and its scope). A script
  that compares species masses with known average masses should read `mass_average` where present
  (`mass` is the monoisotopic mass of a species a `mono` method reads one for); the package's
  scorers do.

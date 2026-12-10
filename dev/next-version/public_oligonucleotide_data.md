# Public raw LC-MS data of oligonucleotides (searched 2026-12-07)

Found by keyword searches of the Zenodo, PRIDE and MassIVE listings, and by looking through the
other records of the authors of the data already in use. Read from the repositories' metadata
unless a line says a file was opened. Keyword searches are not exhaustive; MetaboLights and
figshare were not searched. The four runs the package is validated on (Zenodo 14927266, IP-RPLC
and IP-HILIC of two oligonucleotide mixes) are not repeated here.

Formats: Thermo `.raw` is read by the package as it is. mzXML is not read; Agilent `.d`, Waters
`.raw` and Bruker data have to be converted to mzML first (ProteoWizard msconvert with the vendor
libraries, on Windows).

## A. Impurity profiling of therapeutic oligonucleotides, intact

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| Zenodo 18592075, "2DLC-UV-MS data oligonucleotides" (Tutiš, Taglioni, Somsen, Gargano; the authors of the four runs in use). Paper: Anal. Chem. 2026, doi 10.1021/acs.analchem.6c04162 | heart-cut 2D-LC (IP-RPLC, then IP-HILIC of the cut) of an antisense oligonucleotide and of an siRNA antisense strand, MS and UV of both dimensions in one run each | Q Exactive Plus, Thermo `.raw`, negative, profile MS1, m/z 400-2500; UV at 260 nm as ChemStation AIA `.cdf` | 2 raw files (54 and 81 MB), 2 `.cdf`; CC BY 4.0. **Downloaded and read, see below** |
| Zenodo 21958692, "OligoDistiller V2: An Integrated LC-MS Ecosystem for Deep Impurity Profiling of Oligonucleotide Therapeutics" (Liu) | LC-MS of two synthetic strands (A about 6176 Da, B about 6275 Da, sequences in the record) and a list of 70 impurity mass shifts (`Transformation_synONIM.txt`: shortmers, depurination, PO conversion, adducts and others, with formulas) | Bruker timsTOF, as mzXML, negative, MS1, **centroided** by the converter; 2000 scans over 34 min in the demo files | `Demo A VIP.mzXML` 26 MB, `Demo B VIP.mzXML` 27 MB, `M1b VIP.mzXML` 225 MB; CC BY 4.0. Demo files downloaded, headers read; not processed (format) |
| Zenodo 17079927, MIND4OLIGOS data set (Prostko et al., Anal. Chem. 2024, doi 10.1021/acs.analchem.3c04351) | processed isotope envelopes of oligonucleotides for monoisotopic mass determination | one `.xlsx` of processed data, no raw files | 0.2 MB, CC BY 4.0 |

## B. Synthetic oligonucleotides, other experiments

| record | what | instrument, format | size |
| --- | --- | --- | --- |
| MassIVE MSV000098979 | synthetic 49-nt RNA oligonucleotides (a MALAT1 segment with A or m6A at one position), LC-MS/MS | Orbitrap Fusion Lumos, Thermo `.raw` | 7 files, 0.22 GB |
| MassIVE MSV000096119 | five synthetic single-stranded oligonucleotides, ion mobility | Agilent 6560 IM-QTOF `.d` | 149 GB |
| Zenodo 24746229 | native HDX and ion mobility MS of DNA oligonucleotides, direct infusion | not opened | 30 GB |

## C. RNA digests (oligonucleotide mapping; short products, MS/MS)

| record | what | instrument |
| --- | --- | --- |
| Zenodo 7516718 | mRNA oligonucleotide mapping, 5 Thermo raw files | Thermo |
| PRIDE PXD033334 | RNase 4 digests of mRNA | Q Exactive |
| PRIDE PXD075396 | E. coli total RNA, RNase T1 and A digests | Orbitrap Fusion Lumos |
| PRIDE PXD070755 | RNases and nano-flow HILIC for shotgun RNomics | Q Exactive |
| PRIDE PXD071470 | tRNA modification profiles of S. aureus | Synapt G2-S |
| PRIDE PXD076675 | tRNA-Phe digest | Agilent 6520 Q-TOF |
| PRIDE PXD082484 | nucleosides and oligonucleotides in mouse liver | Orbitrap Fusion Lumos, Q Exactive HF |

Not oligonucleotide LC-MS, although the titles suggest it: Zenodo 22099572 (NMR), MassIVE
MSV000099416 (digestion to nucleosides).

## What was opened: Zenodo 18592075

Both raw files and both `.cdf` files were downloaded (checksums match the record) and read with
the package's Thermo reader.

| | `ASO_sample_MS.raw` | `siRNA_AS_sample_MS.raw` |
| --- | --- | --- |
| MS1 scans, run length | 963, 39.0 min | 946, 41.0 min |
| scan filter | `FTMS - p ESI sid=20.00 Full ms [400-2500]`, profile | the same |
| scan interval | 2.4 s | 2.5 s |
| main product, first dimension | 6794.0 Da (monoisotopic 6789.33) at 14.2 min, z = 3-6 | 7663.5 Da at 18.8 min, z = 4-12 |
| main product, second dimension | 6794.1 Da at 31.2 min | at 36.8 min |
| UV trace | 48.0 min at 10 Hz, 260 nm, 12 integrated peaks | 41.5 min at 10 Hz, 260 nm, 13 integrated peaks |
| UV main peaks (area %) | 14.06 min (71.1), 31.18 min (23.5) | 18.58 min (65.0), 36.71 min (29.9) |

The `.cdf` files hold, besides the trace, the peak table of the acquisition software (retention
time, start, end, area, height, baseline start and stop values, detection codes), which can serve
as a reference for the package's integration. The package does not read AIA `.cdf`; `scipy.io`
does, and the trace can be handed over as a two-column file (`--uv-csv`).

Package 0.1.3 with the bundled `orbitrap_iprp_neg_oligo` method and default settings processed
both runs to the end (52 and 98 species, a saturation warning in both). The results were not
reviewed.

The record has no table of assigned impurities, but the paper's supporting information has
(Tables S1, S2 and S4: sequences, theoretical average masses and the masses the authors read with
UniDec; Tables S6 and S8: UV areas of every peak in each dimension; Tables S7 and S9: MS areas).
Comparison of the output with Tables S2 and S4, a row counted as found when a species within
2.0 Da of the reference mass (theoretical where given, else the authors' reading) has its apex
within 0.45 min of the peak. 0.1.3 found 7 of 9 rows in the antisense oligonucleotide (ASO) run
and 6 of 9 in the siRNA run; with the fix described below (in the source since 2026-12-09) the
siRNA run has 7:

| run | rows | found | not found |
| --- | --- | --- | --- |
| ASO | 9 | 7 (mass differences -0.92 to +0.43 Da) | PO form inside the first-dimension main peak (16 Da below the product, co-eluting); the 6590.3 Da species in the second dimension (0.3 % of the UV area there) |
| siRNA antisense strand | 9 | 7 (+0.26 to +1.51 Da) | peak XI, the product's second first-dimension peak at 19.4 min (see below); peak XII (7852.28 Da, 0.15 % of the UV area) |

The comparison is by one script; the tolerances were not tuned.

#### The four rows not reported, read by hand (2026-12-10)

Each row was looked up in the raw file: the extracted-ion chromatogram of every charge state
(window 2.5 Da on the mass scale) and the spectrum summed over three scans at the apex. All four
are visible.

| row | what the raw data show | why the package does not report it |
| --- | --- | --- |
| ASO, PO form, first dimension (theory 6777.92 Da) | z = 4 (m/z 1693.47) peaks at 14.23 min at about 1 % of the product's z = 4 trace (0.4-2.2 % from scan to scan across the main peak); isotope peaks 1.0 Da apart on the mass scale, the tallest at 6776.35 Da (the authors read 6776.36); z = 3 is weak, z = 5 and above absent | co-elutes with the product 16 Da above it and stands on the low-mass side of the product's envelope; not looked into further |
| ASO, 6590.3 Da, second dimension | every charge state (z = 3-6) peaks at 30.23 min, z = 4 at 9.0e5 counts; isotopes resolved, z = 4 centroid 6590.28 Da (the authors: 6590.27); 7.5 % of the height of the 30.94 min peak | region finding: the TIC peak at 30.23 min is integrated, but holds 0.032 % of the area of all TIC peaks, under the region floor of 0.05 % (`min_rel_area`, not a method setting). Processed with `--rt-window 29.7 30.6` the package reports 6590.79 Da at 30.23 min |
| siRNA, peak XI (product mass, 19.4 min) | the product's trace has a step on the tail of the main peak (apex 18.75 min, 6.4e8): 2.7-2.9e7 from 19.25 to 19.52 min with a local maximum at 19.41 min, 4.5 % of the apex; the spectrum there is the product's envelope (z = 4 centroid 7662.84 Da) | the same mass in the next region is counted with the main species; at 19.37 min only the 7643.61 Da companion is reported, which follows the product at about 4 % through the whole peak |
| siRNA, peak XII (7852.28 Da, second dimension) | z = 4 (m/z 1962.06) peaks at 34.75 min at 1.3e5 counts, z = 5 at 4.0e4, z = 6 at 1.9e4; isotopes resolved, the tallest at 7852.27 Da | two steps: the TIC has no peak there (the species is 0.8 % of the TIC background), so no region is made; with a fixed region from 34.5 to 35.0 min the candidate is picked (7853.28 Da, z = 4-7) and then rejected by the evidence gate, as is every other candidate of that region. Which test rejects it was not determined |

So none of the four is beyond what the data hold: two are lost before deconvolution (region
finding), one in the evidence gate of a region that holds only weak ions, and one is a same-mass
shoulder that the package does not report apart.

#### Reports the papers do not list, checked against the raw scans (2026-12-10)

The other direction: the species the package reports that neither paper lists. The two runs of
this deposit and the four public Thermo runs (Anal. Chem. 2025, 97, 15717) were processed with the
bundled method and the default estimator (366 species; 64 match a listed species, 302 do not), and
every species was checked without the package's deconvolution, from the scans alone:

1. the extracted-ion trace of each charge state the package gives (mass window of 2 to 2.5 Da
   either side) must peak within 0.12 min of the reported time: a local maximum, standing out by
   at least 30 % of its height, above the trace's own background, at least two scans wide;
2. the isotope spacing in the summed spectrum at the apex must give the same charge;
3. the species is compared with stronger species eluting within 0.05 min: mass difference against
   the adduct states (Na, K and the ion-pairing amines, 0.8 Da) and the correlation of the two
   chromatographic profiles.

The 64 listed species are the control: 61 pass (the other three are two shoulders not separated
from a stronger peak of the same mass and one species with a single charge state), so the check
errs on the side of not confirming. For the 302 others:

| Run | not listed | confirmed | adduct form of a co-eluting species | no peak of its own | cannot be confirmed | mass misread |
|---|---:|---:|---:|---:|---:|---:|
| IP-RPLC, NC mix | 76 | 65 | 3 | 3 | 5 | 0 |
| IP-RPLC, GalNAc mix | 40 | 31 | 8 | 0 | 0 | 1 |
| IP-HILIC, NC mix | 45 | 35 | 6 | 0 | 3 | 1 |
| IP-HILIC, GalNAc mix | 7 | 6 | 1 | 0 | 0 | 0 |
| ASO (2D-LC) | 44 | 38 | 2 | 1 | 3 | 0 |
| siRNA antisense (2D-LC) | 90 | 73 | 5 | 5 | 5 | 2 |
| all | 302 | 248 | 25 | 9 | 16 | 4 |

- **Confirmed (248)** means the ions are there with the charge and mass reported and peak at the
  reported time; in 235 of them the isotope spacing gives the charge. It does not name the species
  and does not show it to be a compound of its own: 159 have a peak of their own, 9 are another
  chromatographic peak of a mass also reported nearby, 1 is twice the mass of a co-eluting species
  with its charge confirmed, and 79 elute with a species at least five times stronger at a mass
  difference no adduct state explains (54 of these follow its profile with r of 0.9 or more).
  Differences that recur among the 79: +106 to +108 Da (about a dozen, on the shortmers of the
  three IP-RPLC runs), +56 to +57 Da (five, among them 7719.6 Da at 8.7 % beside the siRNA product
  and 5219.1 Da at 2.3 % beside NC), -16 Da (six; one sulfur exchanged for oxygen). Whether such a
  species is an unrecognised adduct, a product formed in the source or a co-eluting impurity the
  mass spectrum alone does not tell.
- **Adduct forms (25)**: real ions at an adduct state above a stronger co-eluting species, listed
  apart by the package.
- **No peak of their own (9)**: the ions are real but lie on the slope or tail of a stronger peak
  of the same mass (7), or follow a stronger species at a constant ratio (2; 7611.3 Da stays at
  0.2 to 0.4 % of the siRNA product through its whole peak).
- **Cannot be confirmed (16)**: one charge state peaks and the isotopes cannot be read (8), or
  weak ions on a plateau (8); together under 0.1 % in any run.
- **Mass misread (4)**: the isotope spacing gives another charge. 3171.8 Da at 6.35 min in the
  IP-HILIC NC run (0.13 %) is twice the sodium form of the 1564.3 Da shortmer; 9631.8 and 9099.7 Da
  in the siRNA run are 4/3 and 6/5 of species eluting at the same times; 6245.6 Da in the IP-RPLC
  GalNAc run reads charge 11 where 13 was given. Their amounts are 0.13 % and three under 0.005 %.

So on these six runs the reports beyond the papers' lists are, almost all, ions that exist as
reported; outright misreads are 4 of 302. What the list overstates is the number of components:
about a third of the confirmed reports elute with a stronger species and may be forms of it.

Two of the recurring differences were then assigned from exact masses, measured as the distance
between the parent's and the form's isotope peaks inside one apex spectrum:

- **+107 Da is silver in place of a proton.** Beside the 1234.21 Da shortmer of the IP-RPLC NC run
  (z = 2) the form's first peak lies 105.8979 Da above the parent's monoisotopic peak (107Ag - H:
  105.8973) with a second peak of nearly the same height 2 Da higher (107.8977; 109Ag - H:
  107.8969). The five peak heights the parent's isotope pattern and 107Ag:109Ag = 51.8:48.2
  predict are 1.5 / 0.77 / 1.83 / 0.83 / 0.40; measured 1.5 / 0.7 / 1.8 / 0.9 / 0.3. The same
  doublet stands beside the 2228.30 Da shortmer of that run, 2651.27 Da of the IP-RPLC GalNAc run
  and 2996.34 Da of the ASO run (105.896 to 105.898 Da), at 1.5 to 5 % of the parent. Average
  difference 106.86 Da.
- **+56 Da is nickel in place of two protons.** Beside the siRNA product (z = 4, 5) and NC
  (z = 3, 4) the form's first isotope peak lies 55.900 to 55.923 Da above the parent's (58Ni - 2H:
  55.9197), which rules out K + H2O (55.967), C4H8 (56.063) and C3H4O (56.026). The envelope
  starts there (iron would start at +53.9, cobalt at +56.9) and is wider towards high mass than
  the parent's, as 58Ni:60Ni = 68:26 makes it: fitted with nickel's isotopes the relative residual
  is 5 to 7 % on the siRNA product and 12 to 13 % on NC, against 14 to 20 % and 21 to 23 % for an
  element of one isotope. Average difference 56.68 Da. On shortmers of 1.2 to 3 kDa the form is at
  most 0.3 % of the parent and was not confirmed there.

Both are seen only in the four IP-RPLC runs (the first dimension of the 2D-LC runs included), not
in the two IP-HILIC runs; where the metal ions come from was not looked into. They account for 17
of the 79 unassigned co-eluting reports (12 silver, 5 nickel, among them the 8.7 % and 2.3 % ones)
and probably an eighteenth (7776.4 Da beside the siRNA product, two nickel). The method does not
know either state, so the package lists these forms as species.

#### The charge states listed with a species (2026-12-10)

For the 309 confirmed species (61 the papers list, 248 they do not) the package listed 1586
charge states; by the check above (an extracted-ion peak of that state within 0.12 min of the
reported time) 819 have one. Where the others came from, by the fit records of the same runs:

| Charge state, as the species' candidate carried it | With a peak | Without |
| --- | ---: | ---: |
| passed the decoder's gate (the species' own envelope) | 661 | 65 |
| voted, measured by the gate and rejected (kept in the fit) | 77 | 187 |
| voted, not measurable (kept in the fit) | 5 | 30 |
| not the candidate's: came with a component merged into the species | 63 | 471 |
| no fit record matched | 13 | 14 |

The outward extension of the fit (`refine.observed_charges`), first suspected, added 7 states
in 578 fits (8 in 704 with the v5 window-view network): its conditions are not what fills the
lists. Every report with a gate record (362 of the 366), confirmed or not, already has two or
more gate-passed states, so a stricter count of supporting states would remove none of the 32
reports the check did not confirm. What changed is the listing (`docs/changes.md`): `charges` names the states confirmed
as the species' own, for itself and for the forms folded into it, 799 states of which 700
(88 %) have a peak; the fit and the amounts are as before, and the other fitted states are
named apart with their share of the fitted amount (median 0.9 % per species; above 20 % for
22 of 305 confirmed species with a record, above 50 % for 6).

Where the fitted-only states that do peak sit (the 119 of the comparison, in 93 species): 11
fill a gap inside the listed range, 52 are next to a listed state, 5 are further out but joined
to the listed states by an unbroken run of peaking states, and 51 are isolated (two or more
charges away with a state that does not peak in between; 30 of them four or more away). A decoy
test puts a number on chance: the same peak test at the same charge and time for masses shifted
by ±9, ±29 and ±47 Da (4777 decoy traces) finds a peak 6.8 % of the time.

| fitted-only states of confirmed species | n | peak at the species' time | of these, trace correlation with the strongest listed state ≥ 0.5 | peaks expected by chance |
|---|---|---|---|---|
| inside the listed range | 23 | 11 (48 %) | 10 | 1.7 |
| next to a listed state | 245 | 52 (21 %) | 39 | 15.7 |
| further out, joined by peaking states | 33 | 5 (15 %) | 3 | 2.3 |
| isolated | 497 | 50 (10 %) | 15 | 34.8 |

(Counts differ by one from the 119 because the apex is compared with the strongest listed state
here.) The isolated ones peak barely more often than a decoy and their traces follow the species
no better (median correlation 0.27, decoys 0.17): most are another compound's signal in the
window, and at most about 15 could be the species' own. The states that are real are, with few
exceptions, contiguous with the listed ones. Isolated fitted-only states still take part of the
fitted amount: above 5 % for 45 of the 309 confirmed species, above 20 % for 11, above 50 % for
4, all low-level species; the contiguous ones take above 5 % for 19 and above 20 % for 3.

A reading of six of these states by eye (figures of the traces and of the spectrum around both
m/z) set a stricter standard than a peak in a ±2 to 2.5 Da window: the isotope peaks have to be
the species' own, peak by peak, with the envelope and the trace of the listed state; peaks in the
window that do not fit the spacing are another compound's. Only one of the six held (a state
inside the listed range). The same standard as a test: the isotope peaks of the strongest listed
state that lie on one comb of spacing 1/z give the species' neutral isotope masses and heights;
another charge state counts as the species' own when at least 60 % of the strong template peaks
are found within 10 ppm of the predicted m/z, the heights correlate with the template (r ≥ 0.7),
and the trace summed over the predicted positions alone has its apex with the reference and
follows it (r ≥ 0.7). It agrees with the six readings, and no decoy mass passes (0 of 4738).

| charge states of 302 confirmed species with a template | n | the species' own by the peak-level test |
|---|---|---|
| listed, other than the reference state | 470 | 293 (62 %) |
| fitted only, inside the listed range | 21 | 3 |
| fitted only, next to a listed state | 242 | 9 |
| fitted only, further out, joined by peaking states | 32 | 0 |
| fitted only, isolated | 496 | 0 |

So of the 114 fitted-only states that peak in the wide window, 10 pass; every one that passes is
inside or next to the listed states, and no isolated state does. The listed states that fail:
97 have the peaks but heights unlike the reference, 47 show fewer than 60 % of the strong peaks,
21 have a trace that does not follow, 12 have no peak at the predicted m/z. For 36 of the 302
species the reference envelope itself is not that of one species (two or more tops, or peaks off
the comb): several species a dalton or two apart reported as one. The thresholds were set by
hand on these runs and the failures of listed states have not been read one by one.

The test is in the package since (`features.charge_check`, `deconvolution.charge_isotope_check`),
for listing and marking only: amounts, masses and species are untouched, and the later stages of
the intended workflow (review of the figures by a model that reads them, then an analyst's
re-check and a confirmation report) have an interface without an implementation
(`lcmsdeconv.review`). The package takes the reference among the three strongest states the gate
listed, reads its spectrum at the species' apex, and leaves a state untested where its isotope
peaks fall outside the scan range. On the same six runs (366 reports):

| | n |
|---|---|
| reports tested / not (no reference with three peaks on a comb) | 361 / 5 |
| charge states listed by the gate / by the test | 924 / 703 |
| listed states that fail / fitted-only states that pass | 234 / 13 |
| reports whose listing changes / left with one state | 181 / 130 |
| reports flagged `atypical_envelope` (two tops or more 49, peaks off the comb 4) | 52 |
| fitted amount on states not listed above one half / one fifth (gate: 7 / 21) | 13 / 84 |
| confirmed species: listed states other than the reference that pass | 301 of 487 (62 %) |
| confirmed species: fitted-only states that pass | 12 of 823 |

Outside these runs: on a time-of-flight run of Confidential sample 1 (resolving power 15 000) a
guard of two peak widths between isotope peaks let one 7 kDa species be tested, and its four
other states failed on a reference of 61 % comb purity; at four peak widths (baseline-resolved)
all 127 species are left as the gate listed them. On a one-minute cut of a public peptide run
(time-of-flight, full profile) all 38 species were tested: 46 states pass (z = 1 to 3, height
correlation above 0.9) and 177 fail, nearly all at z >= 4 of 1.2 to 1.8 kDa peptides. Summing
only the m/z windows read took that cut from 18 s to 1.1 s.

### The product reported 19 Da low in the second dimension: cause and fix

In 0.1.3 the siRNA run's second-dimension product (36.8 min) was reported at 7644.67 Da; the
theoretical average mass is 7662.90 Da and the first-dimension peak was reported at 7663.47 Da.
Traced stage by stage:

1. In that peak the product carries a heavy sodium and potassium load, and its +Na form outscored
   the product itself (85 167 against 59 491). The adduct dedupe kept the stronger candidate and
   moved it down to the product's mass, and cleared its gate record (a guard added earlier: the
   kept candidate's gate measured the heavier form).
2. A candidate with no accepted charge states is placed by the overlap search alone. The search
   stopped at the edge of its window (1.75 grid bins, 0.27 Da) while the isotope comb sat 0.42 to
   0.46 Da up. At m/z 1914 one grid bin is about one peak width, so the templates lay beside the
   isotope peaks and the first fit took about 8 % of the envelope.
3. In the second pass a candidate at 7644.6 Da was accepted (a real minor species 20 Da below
   the product, also seen in the first dimension), and its +Na column (7666.66 Da) took most of
   the product's remaining signal.
4. The product, now mostly explained by a stronger column, was dropped as shared evidence.

In the first dimension the product's own candidate was the stronger one, kept its gate and was
placed on the comb. The fix: the moved candidate takes the gate verdicts of the partner it was
moved onto when that partner has at least half its score; a much weaker partner gives none, as
before (the case that guard was written for, the product of a GalNAc conjugate run, has a
ratio of 0.09 and is unchanged). After
it the product is reported at 36.81 min at 7663.48 Da, the 7644.67 Da species stays as a species
of its own (0.5 % of the strongest), and nothing outside that peak changes; the ASO run is
unchanged. `docs/changes.md` has the regression measurements.

Peak XI (19.4 min) was first read as the same defect; it is not. The frame of that region
holds the product at 7663.47 Da. In the MS trace the product has no peak of its own there: its
extracted-ion chromatogram falls from the 18.79 min apex to a shoulder (1.70e6 at 19.33 min,
1.81e6 at 19.41 min, 4 % of the apex), and the package counts that shoulder with the main peak's
species, as one species with one apex. The UV table integrates it as a peak of its own (188.6
against 7605.2 for the main peak). The species reported at 19.37 min, 7643.61 Da, is the minor
species 20 Da below the product. (A loss of HF, 20.01 Da, from a 2'-fluoro nucleotide would fit;
that is a guess, not checked against the sequence.)

Other things seen in these runs, not followed up:

- Two separations in one file. Each dimension needs its own analysis window, and the same product
  appears twice.
- The siRNA rows read 0.26 to 0.58 Da above the theoretical masses, the more the heavier the
  species (the ASO rows +0.04 to +0.12 Da, the N+1 row -0.92 Da). The authors' own readings lie
  0.3 to 0.9 Da below the theoretical values (one 1.6 Da).
- A same-mass shoulder on the tail of a main peak is not reported as a species of its own
  (peak XI above).
- The ASO's PO form co-eluting inside the first-dimension main peak is not reported.

### Do the paper and the deposit correspond?

Checked on 2026-12-09 against the paper (Anal. Chem. 2026, doi 10.1021/acs.analchem.6c04162) and
its supporting information. They do; the differences are listed.

- **UV peak areas.** The peak tables stored in the two `.cdf` files carry the same areas as
  Tables S6 and S8. siRNA run: nine peaks identical to the printed figure (12.1, 35.7, 41.0, 69.4,
  7605.2, 188.6 in the first dimension; 53.6, 119.1, 3502.3 in the second). ASO run, first
  dimension: five of six identical (21.3, 29.7, 87.5, 4818.5, 86.4); the 9.6 min peak is 49.7 in
  the file and 48.7 in the table.
- **Differences.** The ASO run's second dimension was integrated again for the paper: the file
  has 53.2, 1590.5 and 17.8 (30.86, 31.18, 31.64 min), the table 57.3, 1642.1 and 45.1 and a
  fourth peak at 30.1 min (5.7) that the file does not hold. Table S8 lists six small peaks the
  file's table does not (9.0, 11.6, 13.4, 14.6, 15.2 and 34.6 min, areas 5.3 to 9.3), and the
  files list peaks the tables leave out (the 1.9 min front; 18.1 and 40.0 min in the ASO run;
  three between 22.1 and 22.3 min in the siRNA run). The percentages differ throughout because
  the paper gives them per dimension and the file over the whole trace.
- **Acquisition.** Every MS scan's filter is `FTMS - p ESI sid=20.00 Full ms [400-2500]`:
  negative mode, m/z 400-2500 and 20 eV in-source dissociation as in the experimental section.
  The peak width of the strongest signal gives a resolution of 156 000 to 157 000 referred to
  m/z 200 (setting in the paper: 140 000). The file header names a Q Exactive Plus; the paper
  says Q Exactive.
- **Retention times.** The MS apexes agree with Tables S7 and S9: 14.19 and 31.21 min for the
  ASO product (14.27 and 31.21), 18.75 and 36.81 min for the siRNA strand (18.75 and 36.81),
  36.01 min for its PO form (36.01), 35.65 min for peak XIII (35.65).
- **Masses.** Against the theoretical average masses of Table S1 the package reads the ASO
  product at 6794.02 and 6794.07 Da (6793.98) and the siRNA strand at 7663.47 and 7663.48 Da
  (7662.90). The theoretical masses were taken from the table, not recomputed from the
  sequences.

## Converted copies of Zenodo 21958692

The three mzXML files were also converted to mzMLb. The package's reader stops on them (the files
have no chromatogram index, which the mzMLb reader expects), and the spectra are centroided, so
they were not processed.

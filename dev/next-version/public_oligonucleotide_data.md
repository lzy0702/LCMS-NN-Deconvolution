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

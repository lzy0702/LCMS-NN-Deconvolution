# Public raw LC-MS data of peptides (searched 2026-12-07)

Found by keyword searches of the Zenodo, PRIDE and MassIVE listings and one Mendeley Data record.
Read from the repositories' metadata unless a line says a file was opened. Keyword searches are
not exhaustive; MetaboLights and figshare were not searched. No public deposit of impurity
profiling of a therapeutic peptide (GLP-1 analogues, insulin analogues, teriparatide) was found;
the one semaglutide LC-MS/MS record on Zenodo (22345485) is restricted.

Formats: Thermo `.raw` is read by the package as it is. Waters `.raw`, Agilent `.d` and Bruker
`.baf` have to be converted to mzML first (ProteoWizard msconvert with the vendor libraries, on
Windows).

## A. Crude synthetic peptides of known sequence (closest to peptide QC)

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| Zenodo 15198131, "Amino Acid Composition drives Peptide Aggregation" (Hartrampf group, UZH) | crude products of solid-phase syntheses of 16-30 residue peptides (shuffled GLP-1, hGH, GHRH, MYC, NBDY, PCP-4 and barstar sequences, pseudoproline variants); the sequences are in `labbook.xlsx`; no impurity assignments | opened `MYC_Cterm.zip`: Waters Synapt G2 `.raw` (TOF MS, ES+, resolution 18 000, m/z 100-2000, 1 s scans, lock spray, an analog channel), about 55 MB a run, and Agilent `.d` LC runs with UV (about 8 MB) | 12.7 GB in 10 archives (0.12-1.9 GB each), CC BY 4.0 |
| Zenodo 21640334, 17277091, 10005723, 11173990, 19653949, 14760986, 22960803 (same group) | raw analytical data of other synthesis papers (flow synthesis, synthesis tags, post-translationally modified MYC peptides, polyphosphorylated peptides) | not opened; expected as above | 0.24-17 GB each, CC BY 4.0 |
| Mendeley Data 10.17632/7tdzb2s9zf.1, "Peptide library purity by mass spectrometry" (Coassolo et al., 2023) | six crude C-terminally amidated peptides, identity and purity runs | Agilent Q-TOF `.d`, MS1 | size not given by the listing, CC BY 4.0 |
| Zenodo 14224121, PNA-peptide conjugates | LC-MS and HRMS of peptide and PNA-peptide conjugate syntheses | not opened | `HRMS.zip` 1.3 GB, `LCMS-*.zip` 0.5-1.2 GB, CC BY 4.0 |

## B. Intact peptides in natural mixtures

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| PRIDE PXD011498 (also PXD011455, PXD009796) | peptidomics of human jejunum (murine gut): intact gut hormones, among them proglucagon-derived peptides, PYY, GIP, somatostatin; reduced and alkylated | Q Exactive Plus, Thermo `.raw`, MS1 and MS2 | 19 raw files of about 1.1 GB, CC0 |
| PRIDE PXD024723 | intact peptides released from wine haze proteins | Q Exactive HF, Thermo `.raw` | 5 raw files of about 0.65 GB, CC0 |
| PRIDE PXD053107, PXD052869 | cone snail venom fractions with insulin and somatostatin mimetics | Orbitrap Fusion Lumos / Fusion, Thermo `.raw` | 2 raw files of about 0.26 GB in the first, CC0 |
| PRIDE PXD012899 | Conus monile venom peptides (conophysin, conopressin) | Bruker maXis `.baf` | 3 files of about 0.36 GB, CC0 |

## C. Defined mixtures of synthetic peptides

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| PRIDE PXD004732 (MassIVE MSV000080544), ProteomeTools | pools of about 1000 individually synthesised tryptic peptides | Orbitrap Fusion, Thermo `.raw`, MS1 and MS2 | about 0.8 GB a file, many files, EBI terms of use |
| MassIVE MSV000092738 | nine standard peptides (kemptide, angiotensin I and II, bradykinin, neurotensin, renin substrate, melittin, substance P, fibrinopeptide A), MS1 only | Q Exactive Plus behind an ion-mobility device (SLIM), Thermo `.raw`; not an LC run | 4 files, 133 MB |

## D. Not peptides, of use to the package

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| MassIVE MSV000097766 (PXD063511), "Intact Mass Deconvolution Benchmarking" | single spectra of proteins from 10 kDa to antibodies and AAVs, made to compare deconvolution programs | Orbitrap Eclipse, Agilent 6545 Q-TOF, Bruker maXis II, ZenoTOF 7600 | 13 files, 26 MB |
| Zenodo 7516718, oligonucleotide mapping of mRNA | LC-MS/MS of digested mRNA (oligonucleotides) | Thermo `.raw` | 5 files of about 1.4 GB, CC0 |

## Converted files received (2026-12-07)

Zenodo 15198131 (nine of its folders) and the Mendeley record were converted to mzMLb with
msconvert: 136 mzMLb files, 58 GB. All files up to 100 MB (117 files, 1.9 GB) and one of the 37
large ones were fetched and compared with the listing by size; one file of each kind was read
with the package's reader.

| kind | files | what the reader finds |
| --- | --- | --- |
| `MAA-01-NNN_<date>` (Agilent Q-TOF) | 14-19 MB each | positive, profile with the baseline left out (about 3000 points a scan), 900 scans in 15 min, m/z 100-3200, with the 214 nm UV trace and the pump traces |
| `MAA-01-NNN_MS_<date>` (Agilent Q-TOF) | 37 files of 1.5-1.6 GB | positive, full profile (about 450 000 points a scan), 708 scans from 1.3 to 13.0 min, m/z 100-3200, with the 214 nm UV trace; read in 30 s |
| `hrSYN_MAA-01-NNN_polarposi_<date>` (Waters Synapt) | 12-33 MB each | positive, **centroided** as acquired or converted (about 13 000-16 000 sticks a scan), 540 scans in 10 min, m/z 100-2000; the lock-spray function (68 scans) is recognised and left out |
| Mendeley, six peptides (Agilent Q-TOF) | 8-10 MB each | positive, **centroided**, 2408 scans in 40 min, m/z 100-1700, no UV trace |

`GHRH/analytics/MAA-01-036_20241212` holds 7 scans (0.13 min): an aborted injection, not a
transfer fault. `labbook.xlsx`, `uzh_data_clean.csv`, `readme.md` and `Synthesis_data.zip` came
with the files.

One run (`Barstar/analytics/MAA-01-053_20241115`) was processed with the bundled
`rplc_pos_protein` method to see what the package does with a peptide today: it finishes, and the
result is of no use (656 species, the largest at 70-100 kDa with 25-60 charges). The protein
method's mass and charge ranges do not fit a peptide of a few kDa; a peptide method does not
exist yet.

## Scored (2026-12-09)

34 of the 37 full-profile `MAA-01-NNN_MS` runs were processed with the bundled
`qtof_rplc_pos_peptide` method and scored against their sequences: `docs/benchmarks.md`,
"Synthetic peptides on a Q-TOF". The other three (060 to 062, the hGH peptide) could not be
fetched that day (the share's download quota). The small `MAA-01-NNN_<date>` files of the same
injections hold the profile with the baseline left out and were not scored.

One of the small files was tried on 2026-12-10 (`MAA-01-053_<date>`, same method): 289 species
and the target is not among them, against 59 species with the target first from the
full-profile file of the same injection. The small files are no stand-in for the full-profile
ones with the method as it is; the cause was not looked into.


# Architecture

The package turns an LC-ESI-MS run into a table of neutral-mass species with their
chromatographic peaks, adduct composition, impurity percentages and quantitation.

```
mzML ──> regions ──> summed spectrum ──> charge network ──> mass histogram ──> candidates
                                                                                   │
                     per-frame NNLS quantification <── template bank <── NNLS refinement
                                   │
                     species (deconvolved EICs) ──> integration ──> purity / potency / report
```

`process.process_run` runs the steps in this order:

1. the polarity of every MS scan, tagged or stated: a run with a scan of undetermined polarity, or
   whose tags refuse the statement, is refused before anything is processed (section 5);
2. the lock-mass correction, then the analysis window (`regions.rt_window`);
3. per polarity, the regions; per region, the summed spectrum deconvolved (charge network or comb,
   candidates, NNLS refinement; readings of a species' ions at other charges judged by their
   isotope combs and dropped, sections 3 and 4), the frames quantified on the region's templates
   and the species linked across the frames;
4. across regions: adduct forms reported apart folded into their parents (with the method's
   identify-only states, up to their amount bound), each species' monoisotopic mass read beside its
   average mass and the primary mass chosen (`deconvolution.mass_type`), adduct forms marked, and,
   where `linking.split_isobaric_forms` is on, species isobaric with an identified form split from
   it by their elution profile and the forms marked again; then the guards on the merged amounts;
5. integration: the species' traces, the UV trace (a blank's trace subtracted first, where one is
   given) and the TIC;
6. the purity: the UV area % (with a scope, its three readings, read against the species over each
   UV peak's span moved by the UV-to-MS delay, section 6) and the MS purity, and the potency;
7. annotation, the impurity table with both amounts (the base form's and all forms'; the method or
   `--merge-adduct-forms` makes one primary) and the list of identified adduct forms; then
   saturation;
8. with `provenance=True`, where each species was read from.

`results.json` names the version that processed the run and the effective values of the settings
0.1.3 added (`software`, section 7).

## 1. The logarithmic m/z grid

Every spectrum is resampled onto a grid whose coordinate is

    u = ln(m/z − carrier),   carrier = +m_proton (positive mode), −m_proton (negative mode)

Under this transform a proton-charged ion of neutral mass `M` at charge `z` sits at

    u = ln(M) − ln(z)

so the distance between adjacent charge states, `ln((z+1)/z)`, depends only on `z` and not on
the mass. A charge envelope therefore has the same shape wherever it appears, which is what
lets a convolutional network recognise charge states without having seen that particular mass.
An adduct adding mass `d` at constant charge is simply a proton-charged ion of mass `M + d`,
so adducts need no special encoding in the network at all.

The default grid spans m/z 50 to 10 000 with a step of 2e-5 (about 266 000 bins, equivalent to
a constant resolving power near 50 000). In practice the grid is narrowed to the measured m/z
range of each spectrum, which cuts inference time without changing results.

Resampling preserves peak shape and area: each raw sample stands for its own slice of the axis,
so where the raw axis is denser than the grid a bin is the mean of its samples. Vendor software
writes profile scans thresholded, as short segments around peaks separated by gaps of up to
thousands of bins; a segment's edge sample stands for its own spacing, never for half of the gap
beside it, and nothing is written into the gaps (`core.profile.sample_widths`). A gap is a
spacing more than three times the scan's own spacing there, which is the 20th percentile of the
spacings in blocks of 65, interpolated between block centres and capped at three times the
typical block's: where noise or weak ions leave many short segments most spacings are gaps, and
a median would take them for the spacing. (It still does where isolated points make up more than
four fifths of a block - point-by-point thresholding, which vendor software does not do - and
on scans whose own spacing changes more than threefold over their range, as an FT-ICR scan over
m/z 150-3000 does.) A region's spectrum is the sum of its scans resampled one by one, because on
the union of many scans' axes a gap can no longer be told from the spacing; its raw-point view,
which the gates below read, is the scans interpolated within their own segments onto that union
and added in one sweep over all scans' segments (`Run.sum_frames`). Centroided input takes a
different path and is placed on the grid with the instrument line shape.

The noise level is estimated from the grid spectrum (median absolute deviation of first
differences over its lower intensities). Thresholded data hold almost no noise: what is written
is signal, most of it real low-level ions. Above that noise level the decoder therefore asks
more than "is there signal here" - whether isotopes have the right sizes and whether charge
states co-elute (section 3). An earlier resampling let every segment's edge point stand for half
the gap beside it and interpolated each scan onto another scan's axis, ramping across its own
gaps; that raised the noise estimate of real Orbitrap regions 40-180-fold, and the decoder's
thresholds had been tuned on it (`benchmarks.md`).

## 2. The charge network

Until a trained network has beaten it on the real runs, charges are assigned by the
deterministic **comb estimator** (`CombPredictor`): for every bin and candidate charge z it
multiplies the bin's log-SNR by the mean log-SNR at the positions of the same species' charge
states z ± 1..3 on the grid, takes the best charge, and on isotope-resolved spectra (Orbitrap,
FT-ICR) overrides it with the charge read from the isotopologue spacing 1.00336/z where that
spacing is resolved. It reads the whole spectrum at once. Its settings are versioned
(`deconv.comb_versions`): v1 is the estimator as described, with charges up to 60; v2 (the
default since its release) reads charges up to 100, a charge z's neighbours z ± 1..max(3, z/4)
(at most 10), and bridges the gaps between a coarsely sampled spectrum's points on the grid
before it looks a neighbour up (`classical.gap_filled`). A method names a version with
`deconvolution.model: comb@v1`, and results.json records the version and its settings.

The network meant to replace it is **LadderNet** (`build_model(..., arch="ladder")`,
`training.md`). For each candidate charge it reads a learned four-layer dilated-convolution
description of the spectrum (peak shape, isotope spacing) at the bin, at the bin's z ± 1..3
neighbours (fixed offsets ln(z/(z ± k))) and at the two positions only a reading at 2z would
fill; a small network shared by all charges, with a learned bias per charge, scores the
reading, and the comb's own score is added with a learnable weight. Its learned part starts at
zero, so the untrained network is the comb (a test checks it), and training learns
corrections. It has 9 500 (`proof`) to 22 000 (`full`) parameters, works on 32 768-bin windows
(a factor 1.93 in m/z, too narrow to hold a doubly charged ion's z = 1 and z = 3 neighbours),
and is exported to ONNX with static shifts. It was trained in two stages - singly charged ions
first without weight in the loss, then with them and dense singly charged background - on
synthetic spectra rendered along the inference path. The GPU package (`gpu_training/README.md`)
now trains the whole-spectrum recipe of `training.md`: a region's whole grid in one 131 072-bin
window, or in the comb view, which reads a grid of any length whole, both with isotope-charge
channels.

The first network, `ChargeUNet`, is a 1D U-Net with six stride-2 levels, 7-wide kernels and a
dilated residual bottleneck, giving a receptive field of roughly 50 000 bins (about a factor
2.7 in charge). Both networks read the same four channels over a 32 768-bin window:

| Channel | Content |
| --- | --- |
| 0 | `clip(log10(1 + I / noise_sigma), 0, 5)` — referenced to noise, not to the base peak, so a 0.01 % impurity looks the same regardless of what else is in the spectrum |
| 1 | intensity divided by a local rolling maximum |
| 2 | charge-evidence comb: for each hypothesised `z`, the spectrum shifted onto that charge's neighbours, reduced to its maximum |
| 3 | the charge that maximised the comb, scaled to [0, 1] |

Each predicts two things per bin: a softmax over 101 classes (0 = non-ion, 1…100 = charge) and
an apex heatmap. The charge head is trained on *soft* targets — the fraction of the bin's intensity
belonging to each charge — because two charge states can coincide exactly (a dimer at `2z` lies
on the monomer at `z`) and a hard label could not represent that.

Deployment runs on ONNX Runtime; the decoder takes the most probable charge among the ion
classes (whether a bin is signal is decided by its intensity). PyTorch is only needed for
training.

## 3. From charge maps to candidate masses

Each bin above the noise threshold votes for a neutral mass `M = z · exp(u)`, weighted by its
intensity, the network's probability and the apex map. Votes accumulate in a logarithmic mass
histogram, which is smoothed over a fixed 1.2 Da in the mass domain (three passes of a box, close
to a Gaussian of 0.6 Da): when isotopes are resolved every isotopologue votes for its own mass,
and without that smoothing each tooth of the resulting one-dalton comb became a candidate. The
histogram's peaks are the candidate masses, refined to sub-bin precision by parabolic
interpolation.

Two gates remove the artefacts this produces. For each charge state a candidate claims, a
Gaussian-kernel mean shift as wide as the isotope envelope starts at the predicted m/z and climbs
to the nearest envelope; the mass it lands on, corrected for the envelope's skew, is that charge
state's estimate. The estimates are clustered, and the cluster holding most of the intensity
must contain at least two charge states that agree within 150 ppm. Starting at the prediction
keeps an impurity on its own envelope instead of jumping to the main component's apex nearby,
and clustering stops one charge state that lies on another species from vetoing the rest.
Candidates generated from the wings of a stronger envelope converge onto it and are merged away.

Two physical checks decide whether a charge state can count as support at all. Where the instrument
resolves the isotope spacing 1.00336/z at that m/z, the positions of the species' major
isotopologues must hold observed peaks (the comb may slide by up to half a spacing to absorb a
small mass offset); singly charged background read at z = 30 populates one or two of thirty
positions per dalton, and a z = 3 envelope read as its own dimer at z = 6 populates half of them. A
species has three major isotopologues at 1.2-1.9 kDa and five at 2.5-3.4 kDa, and an ion of half
the charge fills two or three of them, every other position - enough to pass: a placement whose
filled positions all lie on one such sub-comb does not count while the pattern has major
isotopologues off it (the singly and doubly charged ions of a 915 Da species were otherwise read
as charges 2 and 4 of an 1831 Da one, 1.2 % of the main species under IP-HILIC; the Orbitrap
oligonucleotide method now reaches down to 800 Da and reports that species from its own z = 1 and
z = 2, below. At 3.2 kDa the rule takes the charge-2 state, the 1580 Da shortmer's ions, from a
candidate built on that shortmer's non-covalent dimer, which it had kept out; the dimer is now
dropped as a weaker component at 2M that co-elutes with the shortmer, section 4). Where the spacing
is not resolved, an envelope much wider than one peak must appear as a continuous hump in profile
data rather than as a few narrow peaks of a low-charge species.

On vendor-thresholded data some ion stands above the noise near almost every position, so a comb
position counts as populated only by a peak of at least a third of the height the isotope pattern
predicts there, given the envelope's height where the mean shift found it. A charge ladder assembled
from one strong low-charge ion and whatever weak signal lies at the other positions - the column
wash of the real runs produced dozens of 9-22 kDa "species" that way - fails it. And when the
spectrum is a region's sum, the charge states of the deciding cluster must co-elute (`coelution_r`,
`deconv.coelution`): the scan-by-scan intensity in each one's envelope core must correlate with the
strongest one's at Pearson r >= 0.5. A state that does not is another ion under this species'
window - unless the species' own isotopologues in it co-elute: narrow windows, half a peak width
either side, on the major isotopologues of the comb the strongest state's envelope sets, kept at
r >= 0.9 (`coelution.COMB_RESCUE_R`), and only where the strongest state's comb positions inside its
own window carry at least a quarter of the share the class pattern predicts there (a shortmer's
z = 1 ion, paired with its dimer's z = 3 at a window between the shortmer's isotopologues, fails
that). On the four runs the states that pass on their windows correlate on their isotopologues at a
median 0.96; of those that fail, a third reach 0.5, most of them adduct forms of the main species
beside other forms' peaks, and 4 % reach 0.9. 1883.3 under IP-HILIC, whose z = 3 window also holds
the 1234.2 Da 4-mer's +Na ion (r 0.36 on the window, 0.97 on its isotopologues), is kept this way;
so are NC + K and NC + DIPEA of the IP-RPLC conjugate run (r 0.98 and 0.903): the first now folds
into NC, the second is removed by the adduct dedupe and, found again in the next pass, by the
shared-evidence test. The adduct-evidence test (section 4) still reads the windows only
(`own_comb=False`): on the isotopologues it would evidence DIPEA in NC's region of that run. A state
that fails both leaves the cluster, which must still hold two charge states. The test abstains when
the strongest state carries signal in fewer than four scans. The charge states of one molecule are
the same molecules at different m/z; a ladder of unrelated ions follows as many elution profiles as
it has members. A further step drops candidates separated from a stronger one by an adduct delta,
because the stronger candidate's adduct columns will account for them; a weaker candidate one adduct
ladder below a stronger one is taken for its base form, and the stronger candidate moves down to its
mass. The first pass's two strongest candidates, whose adduct forms decide the region's adduct types
(section 4), keep their mass against a partner with less than half their score: under any realistic
adduct load the base form is the strongest member of its ladder, and moved onto an impurity whose
mass lies within the dedupe's 0.5 Da of one adduct below (`tests/test_harmonic_readings.py`: 3 % of
a synthetic oligonucleotide, 0.4 Da off one tripropylamine N-oxide below it), the strongest
candidate's adduct trials read that impurity's forms, find none, and the region fits no adduct
columns: its species' adduct ladders are then reported as species. Other candidates still move
(requiring half the score of every partner loses a 2.9 % EIC-confirmed species of the IP-RPLC NC
run on a knife-edge of the shared-evidence test).

On isotope-resolved data (Orbitrap and FT-ICR methods, or `isotope_charges: true`) the comb
estimator also reads charges from isotope spacing: for each bin, the largest charge whose
neighbours one spacing away carry a real share of its signal. A true z envelope also scores at
the divisors of z but not at 2z, whose half-spacing positions fall between its peaks. This is
what finds low-charge species, whose charge ladders are too short for the comb.

Two consequences for the gate in that mode. An intense unrelated peak that sits where an
envelope's isotope ladder would continue inherits the ladder's charge and can pull the mass
histogram's peak several daltons off a small molecule, so the envelope search may travel up to
2.5 envelope widths instead of 400 ppm. And under ion pairing an oligonucleotide may show only
one charge state above the noise; with `single_charge: true` such a candidate is kept when the
peaks of its envelope form a ladder whose measured spacing is 1.00336/z for its charge rather
than z - 1 or z + 1, and its isotopologue comb is filled. It is flagged "one charge state:
charge read from isotope spacing". The option is off by default (see `benchmarks.md` for what
it gains and costs on real runs).

The Orbitrap oligonucleotide method reads masses from 800 Da and charges from 1: below about
1.2 kDa z = 1 and z = 2 are a species' only charge states within m/z 400-2500, and below about
802 Da z = 2 leaves that range too. There z = 1 never makes a species on its own
(`singly_charged_species: false`): the candidate pick, the gate and the fit's charge support each
need another charge state. In the gate, among the charges added for the fit and, through the gate,
in the adduct-evidence test, a z = 1 state counts only where its envelope has no peak of a third
of its height between its isotopologues (`decode.singly_charged_contradicted`): any charge c >= 2
puts peaks at k/c of a spacing, and every envelope fills a z = 1 comb (NC's non-covalent dimer
[2M-5H]5-, read at z = 1, was otherwise a 2065-2079 Da species at 0.6-1.6 % of NC). The candidate
pick counts every z = 1 vote beside another charge state without that test, and a voted z = 1
that the gate rejected is still fitted, as every state a candidate carries is (section 4), and
counts in the fit's charge support. The other methods keep singly charged species, and the
time-of-flight oligonucleotide method still starts at 1 kDa and z = 2. Peaks voted for by z = 1
beside another charge state also enter the decoder's list of 200 candidates, and on one synthetic
Orbitrap run they pushed a weak main species out of it (`benchmarks.md`).

## 4. Refinement and quantitation

Candidates are fitted greedily, strongest first, against the residual. For one candidate the
design matrix has a column per (charge, adduct state); the fit is non-negative least squares
weighted by `1/sqrt(I + sigma^2)`, which is the Poisson-appropriate weighting and is what makes
components at 0.01 % of the total ion current visible next to a saturating main peak. `I` is the
largest observed value within one peak width (at least two bins) of the bin, not the bin's own
value: weighting each bin by its own value (Neyman's chi-square) lets a template that sits a
fraction of a bin off its peaks be scaled far down, because the flank bins it over-predicts are
small and weigh a lot. On the real runs that fitted the main species to a fifth of its envelope
while impurities kept 60-80 % of theirs.

On isotope-resolved data a compound class's average composition places the isotopologues of a
particular molecule up to 0.1-0.2 Da from where they are (0.11 Da for the non-conjugated product of
the real runs under the `ps_rna` class): a grid bin at charge four. Before each candidate is fitted,
its templates are slid together by up to 1.5 bins, or 0.3 Da where that is wider, onto the spectrum
and the shift with the largest normalized overlap is kept (`refine.align_template`; only where the
instrument resolves the isotopes of the candidate's central charge). The offsets to absorb are in
daltons: 1.5 bins is 0.04 Da at 1.2 kDa, and with that window half the alignments of the IP-HILIC NC
run were pinned to its edge, a 1235 Da shortmer quantified at a four-hundredth of its amount. Where
the overlap's best is still the window's edge, or lies inside it between the teeth of the
candidate's own isotope comb, that comb decides (`refine.align_candidate`,
`refine.comb_phase_shift`): the residual's bins in each window of a charge state that passed the
gate, folded onto one isotope spacing, give the shift that puts the template's isotopologues on
them, modulo a spacing. A weak species' average mass can be read several tenths of a dalton off - a
co-eluting envelope 2 Da lighter on the same comb, or a neighbour 6 Da away, pulls the mean shift -
and its templates then need more than the window allows: the 1.9 kDa shortmer 1883.3 of the IP-RPLC
NC run, read 0.34 Da light, needs +0.36 Da and at the edge, 0.07 Da beside its isotopologues and off
their narrow peaks, was fitted 300 times low; n-2 of the NC product needs +0.49 Da under IP-RPLC and
-0.37 Da under IP-HILIC. The comb is consulted where the overlap's optimum is the window's edge, and
where it lies inside the window but off the comb: more than 0.15 Da from a tooth (`off_comb_da`) and
holding under a quarter (`between_ratio`) of the larger of the two teeth's overlaps. A mass read
about half a spacing off has both teeth beyond the window, and the optimum then sits between them on
noise (1908.3 and 2887.4 of the IP-RPLC NC run, read 0.54 and 0.53 Da light, 115 and 2000 times
below the better tooth, were missed that way; on the four runs optima on the comb lie within
0.093 Da of a tooth, those between the teeth 0.19-0.48 Da from it, holding at most 15 % of it). At
the edge the comb is consulted where its nearest tooth lies beyond the window, or where the edge
lies within 0.15 Da of a tooth of the comb inside it, the distance wrapped to the nearest tooth as
for an optimum inside the window (above about 17 kDa the window can hold the teeth either side of
the measured mass): that is the tooth cut short by the window, the overlap peaking past the midpoint
of the last step, where no parabola is fitted, and that tooth takes the templates (on the four runs
four alignments end so, 0.0005-0.024 Da from their tooth; 3207.4 of the IP-RPLC NC run, its tooth
0.005 Da inside the 0.289 Da window, was otherwise left at the edge and reported 0.30 Da light). An
edge further from the comb, pulled there by a state the gate did not pass, is kept. The comb is
taken only where at least two gate-passed charge states agree on it, each within 0.1 Da of the
combined phase - a state with less than a tenth of the weight cannot veto, its phase being the less
certain, but counts towards the two only where it agrees (1883.3's comb is its z = 2's, 97 % of the
weight, z = 3 agreeing to 0.02 Da) - and half the windows' intensity lines up on it. Elsewhere, of
its two teeth either side of the measured mass the one that carries more of the spectrum is taken,
in a weighted fit of both teeth's templates together with templates of the same comb two to seven
spacings beyond the pair (`refine._better_tooth`): a mass read more than half a spacing off has its
nearest tooth on the wrong side, the edge between them fits neither, and compared alone by their
overlaps the two teeth differ by 0.03-26 %, right and wrong picks sharing that range (FLP + K of the
IP-RPLC conjugate run went one spacing light under a species 3-4 Da lighter on its comb; fitted with
it, its own tooth carries four times the other's). At the edge that fit is not asked: it can prefer
the tooth a spacing beyond the window's other edge, which the overlap search never reached, and did
so for a 13.2 kDa synthetic impurity, a spacing from its truth, where the edge's tooth lay 0.003 Da
from it. An optimum inside the window on the comb is kept even on the wrong tooth, for a mass read
0.7-1.3 Da off (2558.3 of the IP-RPLC NC run, `benchmarks.md`): the two
teeth's overlaps do not tell that apart. A candidate whose gate measured another mass's envelopes
(one the adduct dedupe renamed to a lighter partner measured the stronger form's) is left where the
overlap put it, and so is an adduct form of an accepted species - within 1 Da of its mass, or of a
mass the adduct walk moved a candidate from (itself a form of the species it joined), plus an adduct
state, up to three of a type - whose mass its neighbouring forms pull by up to three quarters of a
dalton and whose two teeth fit alike (NC + 3Na of the IP-HILIC NC run, to 1.0 %). Placed on its comb
such a form is fitted whole: NC's +5Na and +3Na+K forms, beyond the two of a type the fit allows and
the three the exemption covers, were reported as a 3.3 % impurity until the mass NC + 3Na was walked
from anchored them. Sodium and potassium forms deeper still, four to eight in all, are recognised by
their comb instead where the region evidences sodium (`refine._on_cation_ladder`): such a form
shares its parent's isotope comb exactly, moved by the ladder's monoisotopic shift, so a candidate
whose comb falls within 0.03 Da of an accepted species' comb so moved, its mass within 1 Da of that
species plus the ladder, keeps the overlap's place as well (2887.4 + 3Na + K, 2991.98 Da of the
IP-HILIC NC run, at an optimum inside the window). Placed on their combs DA-NC + 4Na and NC + 6Na +
K of the IP-HILIC NC run were fitted whole (1.15 % and 0.44 % of NC, 0.79 % and 0.14 % at the edge),
the first taking part of DA-NC's own sodium ladder with it. A species of another composition near
such a mass lies on that comb by chance about one time in sixteen - a 4949 Da candidate of the
IP-RPLC NC run, where no sodium is evidenced, lies on NC - dG's comb moved by six sodium to 0.003 Da
(its report, 4949.38 Da, now merges with a 4948.78 Da piece into 4948.97 Da, `benchmarks.md`).
Searching the overlap itself past the edge instead lets a candidate slide onto whatever lies there:
one the adduct dedupe had renamed to a weak partner 43.5 Da (two sodium) lighter took the IP-RPLC
main species' peaks as its +2Na form, and the main species was lost. The overlap is computed in
quarter-bin steps and the optimum placed between them by a parabola through the best step and its
neighbours, around no shift too unless a step does clearly better: at 140 000 (m/z 200) an Orbitrap
peak at m/z 1700 is narrower than a 2e-5 bin, and the main species of the IP-RPLC conjugate run is
fitted 2 % low with its templates an eighth of a bin off its peaks, 9 % a quarter bin off and 28 %
half a bin off. The shift moves the templates; the reported mass is measured from the raw envelopes
as below, except that a species whose templates its own comb placed is reported at the templates'
position where that lies within half a spacing of the measured mass (`refine.report_comb_masses`),
once per frame after the adduct steps, so that detection and every adduct decision within the frame
read the measured mass (the adduct folds and region merges across the run read the reported one);
when the mass changes afterwards (that measurement, or two copies of one species merged) the shift
is adjusted so that the templates stay where the alignment put them, and a candidate re-centred from
an adducted form onto its base form is aligned afresh. Before this, re-measuring the mass moved the
templates with it, and a re-centred candidate kept the shift found for its adducted form; on that
main species, re-centred from an adducted form, the two cost 5 % of its amount (with only the first
corrected, 20 %).

The overlap search and the adduct walk read only the candidate's own charge states
(`refine.own_charges`): those the gate passed, with those it passed for a duplicate merged in by
mass, and those added outward for the fit (below), each checked by its isotopes and co-elution at
this mass. A voted state the gate measured and rejected - an envelope that moved off, contradicted
its charge by its isotopes, was discontinuous, belonged to another mass or did not co-elute - holds
another species' signal, and one it could not measure (no envelope above the noise there) may hold
anything. Read by the overlap search, an isotope comb of the wrong charge under one rejected state
pulled a 6752 Da species' templates to the far edge of the window, and the species was dropped;
read by the walk, a peak under one walked n-2 onto a phantom (below) before its templates were
placed by its comb. A candidate without a gate record - renamed by the adduct dedupe, or kept
without one - reads every state it carries but those a merged duplicate's gate rejected. The fit
itself still covers every state the candidate carries: restricted to the gate-passed ones it loses
EIC-confirmed species.

Each candidate is fitted over every charge state the spectrum shows for it, not only over the
charges that voted for it: starting from that band, charges are added outward while an envelope is
observed where the species would put it - above the noise, with its isotope comb filled in
proportion where the isotopes are resolved, and co-eluting with the starting band. A charge map that
misreads part of a species' envelope otherwise leaves those charge states in the residual, where
they are later explained as separate, false species.

Fitted is not the same as seen. A component records which of its fitted states are its own
envelopes (`Component.confirmed_charges`: `refine.own_charges` of its candidate, None without a
gate record); merged duplicates, the per-scan copies, linked species, joined pieces and folded
adduct forms join their records (`core.model.join_confirmed`: a piece without a record counts
every state it has). Tables list the confirmed states that kept an amount
(`Species.listed_charges`) and name the rest apart with their share of the fitted amount. On six
public oligonucleotide runs, of the 767 charge states listed without an extracted-ion peak at the
species' time, 187 were voted states the gate had rejected and 471 were not carried by the
species' own candidate at all (they came with the components merged into it); the extension added
7 states in 578 fits. The amounts still count every fitted state: 29 % of the rejected states do
have a peak (a real state under another ion's signal), and the fit already shares a state's signal
among the species modelled there.

The gate judges an envelope as a whole. After the species are final, `features.charge_check`
tests their charge states isotope peak by isotope peak (`deconvolution.charge_isotope_check`): the
peaks of the strongest listed state that lie on one comb of spacing 1/z, read on the scans within
0.05 min of the species' apex summed, give the species' neutral isotope masses and heights; every
other fitted state is read only at the m/z those masses predict (within
`deconvolution.charge_isotope_ppm`) and is the species' own where at least 60 % of the strong
peaks show, the heights correlate with the reference's and the trace of those positions peaks
with the species and follows the reference's trace. The record (`Species.charge_check`) decides
`Species.listed_charges` where the test was made: its reference and the states that passed; a
state it could not test, and every state where it was not made (centroided scans, one charge
state, no reference with three peaks on a comb), by the gate's record. A reference envelope with several tops or with peaks off its comb
sets the flag `atypical_envelope`. Nothing else reads the record: amounts, masses and the species
list are as the fit left them. Only the m/z windows it reads are summed, so that a full-profile
run costs about a second.

Where no state of a species has baseline-resolved isotope peaks the same module compares the
states' envelopes (`_check_envelopes`): each state's summed apex spectrum in the neutral-mass
domain, x = (m/z - carrier) z - M, where the envelopes of one species coincide; blurred to the
widest peak width any of the states has by the instrument model (nothing to do on a
time-of-flight instrument, whose peak is M/R wide at every charge) and smoothed with a 0.6 Da
Gaussian. A state passes on the correlation of its smoothed profile with the reference state's
over the envelope's core, the difference of the centroids, the ratio of the widths, and the
trace of a window around the mass. The core, the centroid limit and the trace window scale with
the sd of the smoothed envelope (isotope distribution of the class pattern, instrument peak and
smoothing), anchored at the 8 kDa oligonucleotides they were set on. A top too noisy to compare
is not tested: under 500 counts on a counting detector (recognized by whole-number
intensities), under 22.4 sd of a point of the summed scans where the scans have a noise floor;
thresholded scans that are no counts give no measure of their noise and nothing is too weak
there. Both readings set the reference against the class's theoretical pattern at the species'
mass (peak heights, or the envelope) and flag a reference that disagrees; theory never serves
as the reference. `flag_no_second_charge_state` then marks every species of which fewer than
two charge states are confirmed (`confirmed_states`: the reference and the states that passed
where the test was made, none where the strongest state was too weak to test, the decoder's
listing where the scans do not allow the test; `deconvolution.second_charge_state_flag`; not
below `deconvolution.second_charge_state_min_mass`, not the class `small_molecule`): the report
lists those in a table of their own and every output keeps them.

`lcmsdeconv.review` is the interface of the stages meant to follow processing: review of each
species' evidence figure by a model that reads figures, then an analyst's re-check and a
confirmation report. It holds what processing hands on (`review_items`, the `review` block of
`results.json` with status "not reviewed") and the shapes of a reviewer and its decisions
(`Reviewer`, `ReviewDecision`); the stages themselves raise NotImplementedError.

Detection uses only the base state — an adducted envelope still shows its base envelope — and the
full adduct combination set is fitted only for components that pass the gates. Only adduct types
the spectrum evidences are in that set: a type is kept when an envelope at M + delta of one of the
strongest candidates passes the gate a species would, read on its charge windows only
(`own_comb=False`, `require_evidence`), its mass measured as detection measures it and compared with
the candidate's average mass plus the adduct's average-mass shift (K - H is 0.13 Da heavier than its
monoisotopic shift, as potassium is 6.7 % 41K); a library of five ion-pairing adduct types otherwise
gives each charge state about fifty columns, and neighbouring species and adduct columns trade
intensity. A component centred on an
adducted form is moved down the adduct ladder (by average-mass shifts, as its mass is an average
mass) when the lighter form is present on most of the candidate's own charge states (above: an
unrelated peak 30 times taller under n-2's z = 9 window, a state that failed the gate, walked n-2
down a sodium onto a phantom) with at least half the height, an envelope is centred within half an
envelope width (at least 0.5 Da) of where the step lands (the median of the per-charge mean shifts
that stay within an envelope width of it - on the flank of a stronger species' envelope they all
run off toward its centre), and the same adduct model then explains more of the spectrum. The
lighter trial is placed by the same rule as the candidate it is compared with, on the candidate's
charge states and with the adduct-form exemption: against a trial pinned at the window's edge a
candidate placed by its comb always won. A trial at an accepted species' own mass is no adduct form
of it; placed on that species' comb it fits what the species' fit left, and the candidate joins
that species (NC + 3Na of the IP-HILIC NC run, kept at its window's edge as a form of NC, is joined
to NC this way and no longer reported apart). Accepted components are subtracted from the residual
before the next candidate is fitted.

After all passes, where `suppress_multimers` is on, a component at n times the mass of a stronger
component (n = 2-6, within the multimer tolerance of 500 ppm, at least 2 Da and n x 0.5 Da, with
less than 0.6 of its amount) is dropped first (`refine.drop_multimers`): with resolved isotopes a
multimer's candidate scores like its monomer's in the mass histogram and passes the harmonic test
(the 1580 Da shortmer's [2M-3H]3- dimer scored 0.74 of the shortmer). It goes as a harmonic
reading of the monomer's ions where its own charge states (not multiples of n) carry under a
quarter of its fit, and otherwise only where its strongest own state co-elutes with the monomer's
strongest over the region's scans. Where that cannot be judged - no frames, fewer than four scans,
no profile in the monomer's trace, or no base-form state to read - it is kept: regions may be two
scans long (`regions.min_frames` is 2 in every bundled method), and a species at n x M eluting apart
from its monomer would otherwise go without evidence (with `coelution_r: 0` only harmonic readings
go). Readings of other ratios go next (`refine.drop_harmonic_readings`). Where a species'
isotopologues are barely resolved at the instrument's resolving power, as a large oligonucleotide's
can be on a time-of-flight instrument, the comb also reads its ions at higher charges, and the fit
makes heavier species of them: rational multiples (p/q M, its z = q read as z = p), multiples of
one of its adduct forms or of a co-eluting impurity, multiples whose base mass its own
adduct columns shift (3 M - 2 (Na - H), fitted as +2Na forms on its ions), which can hold a large
share of a region's fit. Neither the exact-multiple tests nor the shared-evidence test below
catches them: their columns sit on the stronger species' ions at other charges. A component at
least 1.25 times heavier than a stronger one (or at most 0.8 times as heavy) with less than 0.6 of
its amount is judged one fitted column at a time on the raw spectrum: where the profile shows a
resolved isotope ladder there (`decode.isotope_ladder_spacing`), the column is its own when the
ladder reads the column's charge (within max(1.5, 10 %)) - a species' ions read at three times
their charge show the ladder of their own charge. Without a readable ladder, where the
instrument would not resolve the column's isotopes, it is not its own when it lies within three
envelope sigmas (at least one peak width) of an ion a stronger component fitted; where it would,
the column holds overlapping ions no ladder attributes, three envelope sigmas span several
isotope spacings, and it is not judged (an Orbitrap's singly charged ion beside a stronger
species' weak adduct column at z = 3 stays a species where singly charged species count).

Since 0.1.3 the rule also reads the isotope combs of lighter species, which the instrument can
resolve where it does not resolve the judged component's: a time-of-flight instrument of resolving
power R puts the isotopologues of a species of mass M 1.00336 R / M peak widths apart at every
charge, so at 15 000 an 8 kDa oligonucleotide's are 1.9 widths apart (a partly resolved comb) and a
16 kDa species' 0.9 (a hump). A column whose window shows the resolved comb of a charge at most z /
1.25 holds that lighter species' ion and is not the component's own, whether the lighter species is
a stronger component, a weaker one (a reading fitted before the form it reads takes the form's ions)
or no component at all (forms beyond the adduct library's limits). `decode.isotope_comb_charge`
reads the comb: the profile in the window, on an axis of a sixth of a peak width, is autocorrelated,
and each charge whose half spacing is at least one step of that axis scores its autocorrelation at
one spacing less that at half a spacing, over its power; the best charge (or an odd multiple of it
scoring within 0.6 of it, since a comb also scores at its odd divisors) is the answer where its
spacing is at least 1.5 peak widths (two equal peaks that far apart leave a valley of 42 % of their
height; 1.0 width apart, 94 %) and its score at least 0.1. A comb scores 0.38-0.50 at 1.9 widths (a
rendered 8 kDa oligonucleotide at 15 000), a hump about zero (rendered 16-36 kDa oligonucleotides
and 19-78 kDa proteins there: -0.09 to 0.00). A genuine species' own partly resolved comb reads its
own charge, one or two below it or nothing, never z / 1.25 or below (none of 1460 charge states of
rendered 8-33 kDa species at 15 000-40 000), so it does not count against it. Charges the instrument
model says it cannot resolve are scored too, so that data more resolved than the model read a
species' own comb at its own charge, which is no answer: read only at spacings of a peak width or
more, such a comb scores best at an odd divisor of its charge and passes for a lighter species' comb
(a 19 kDa species rendered at 50 000 and judged with a 15 000 model would go, alone in its region).
A component without a stronger partner is judged by these combs alone, on its columns that the
instrument would not resolve: a reading fitted in a weak region on its own, or stronger than the
form it reads, goes too. The four-peak ladder test is not used there: it reads ripples off a smooth
hump (z / 2 on every charge state of a synthetic 33 kDa protein). The ions of a reading dropped
beside a stronger partner stay that partner's for the weaker components judged after it: a weaker
reading of the same ions sits on them as well. Centroided spectra (the union of a region's
centroided scans) are drawn for the comb as Gaussian peaks of the instrument model's width, as the
grid view draws them: read as a profile, a union of sticks loses its combs or shows false ones. What
the instrument resolves is never judged this way, so the comb test reaches heavy species on
time-of-flight methods (above 1.00336 R / 2: 7.5 kDa at 15 000, 15 kDa at 30 000) and, on the
Orbitrap, species above about 19-30 kDa (`orbitrap_topdown`'s model at m/z 2000-800); Orbitrap
oligonucleotides and small molecules are untouched, and `sec_native`, which keeps multimers
(`suppress_multimers: false`), runs none of this. `deconvolution.harmonic_comb_test: false` keeps
0.1.2's judgement: no comb test, no component judged without a partner.

With less than a quarter of the judged fit on its own columns a component goes. A genuine heavier
or lighter species has envelopes of its own between the stronger ones' ions, humps where the
instrument does not resolve its isotopes, and a non-covalent dimer its odd charge states. The
passes after the first drop candidates at n x M and M / n of the species found so far, the
readings among them excepted: a reading at three times a co-eluting impurity's mass would
otherwise remove the impurity, found again on the residual, as its third.
Then a component is dropped when at least 80 % of its fitted intensity lies within two envelope
widths of a stronger column of a stronger component (explaining away by shared evidence).
An adduct column of a weaker component whose mass (species plus adduct) lies within 0.5 Da of a
stronger component plus any adduct state of the method's list, evidenced or not, is removed from it:
the PS-to-PO impurity plus potassium is the main species plus sodium to within 0.07 Da, and fitted
to the impurity that column carried the main species' sodium adduct into the impurity's amount. A
charge misassignment reads a strong envelope as another mass whose envelopes sit on the strong
one's; a genuine weak species sits between them, and a real dimer keeps its odd charge states -
which the shared-evidence test respects, while the multimer rule drops a dimer that co-elutes with
its monomer.

The mass is then measured from the raw spectrum rather than the grid, which quantizes at about
20 ppm. Each fitted charge state's envelope is located by the same envelope-wide mean shift and
corrected for the skew of the class's isotope pattern, which gives the average mass directly and
does not hop between resolved isotopologues; the per-charge masses are clustered and the cluster
carrying most of the fitted intensity gives the mass and its spread. A comb-placed species is then
reported at its templates' position (above): its comb puts the templates within the class pattern's
composition error of the truth (-0.12 to +0.17 Da on the four runs, the same for one molecule in
both chromatographies; 0.06 Da for both n-2s), where a neighbour on the same comb pulls the mean
shift several tenths of a dalton off (n-2 0.49 Da light under IP-RPLC, by a 4497 Da species six
spacings below it). The template position is taken only within half a spacing of the measured mass,
as the comb is read modulo one spacing: three species of the IP-RPLC NC run whose templates lie
0.52-0.60 Da from their measured mass keep it (`benchmarks.md`). The summed spectrum's axis also
weights points by count, which pulls a mean shift towards the side more scans cover
(`benchmarks.md`).

## 5. Across retention time

Two settings act on the run before anything else. With `acquisition.lock_mass_mz` set, every scan's
m/z is divided by one ratio, the lockspray reference's observed over its true m/z, read in the run's
lockspray scans (a Waters function of its own, which the reader keeps apart; a reading more than 100
ppm off is another ion and is skipped, and readings at one time are taken at their median) and
interpolated over time to the TIC-weighted mean retention time of the run's MS scans (those
within the analysis window, where one is set; `io/lockmass.py`); processing applies it once and
leaves the run read as it was. One ratio for the whole run, because a region's scans are summed
point by point where they share one m/z axis (the region sums below): scaled each by the ratio at
its own time, they no longer share one, and their sum spreads every peak over the scans' several
axes. On Confidential sample 1 (eleven RDa runs, `training.md`) the comb then left a median of 16 %
of a run's deconvolved signal in species at 1.25 times or more (or 0.8 times or less) the mass of a
stronger co-eluting species that is not itself one (judged strongest first), re-readings of its
ions, against 12 % with no correction and 12 % with one ratio. The drift between the
readings is left in the masses: a scan keeps the drift between its time and the ratio's, at most
the record's `drift_ppm`. With `regions.rt_window` set, the run is cut to that window:
regions are found within it (on the whole run's trace, whose peaks with an apex in the window are
read, so that the window's ends do not move the baseline under them; `regions.window_trace:
window` integrates the trace cut to the window instead; their relative floors taken within it, the
noise their `min_snr` multiplies on the whole run's trace, as a window crowded with peaks reads a
higher noise on its own), the TIC and UV traces integrated within it, and purity, content and saturation judged on what
lies in it, which leaves out an injection front and a column wash; the whole traces are kept for
display.

Deconvolution runs on the summed spectrum of each chromatographic region, where the signal-to-noise
ratio is highest. Regions are built around peaks of the TIC that stand ten times above the trace's
noise - three times with the oligonucleotide methods, as a 2 % impurity eluting on its own makes a
TIC peak about four times the noise (relative floors of 0.2 % of the tallest peak's height and 0.05
% of the total area only remove ripple; the oligonucleotide methods lower the height floor to 0.1 %,
`regions.min_rel_height`, as 0.2 % deleted the region holding a 0.04 % shortmer, whose TIC peak -
mostly a 3198.6 Da shortmer's, at 11.66 min against 11.48 - stood 3.47 times above the noise at
0.197 % of the tallest - on the real runs the noise floor then decides on three of four, at
0.17-0.49 % of the tallest peak, and 0.1 % binds on the IP-RPLC conjugate run, whose noise floor
lies at 0.076 %); neighbouring peaks are split at their valley, and only peaks whose apexes are
closer than their widths share a region. The components it finds define a template
bank — one column per component and adduct state, with the charge distribution baked in — and every
frame in the region is then quantified by a small non-negative least-squares solve against that
bank. This gives a deconvolved extracted-ion chromatogram per species at full time resolution, and
shows how each adduct's share changes across the peak, without paying for a full deconvolution per
frame.

Components are then linked across frames by mass, giving species. A species whose trace stays within
a third of its maximum at both ends - judged with one region width of quantified frames on either
side, since a broad band can fill its own region, from the whole run's scans (beyond an analysis
window too) - is chemical background and is dropped, and so is a species whose profile peaks in the
outer tenth of its region (unless it is the region's strongest): a region is built around an elution
band, so such a trace is a template absorbing a neighbour's tail. That last test is not made at a
boundary the region shares with the next one: a boundary drawn at the valley between two bands is
where a species eluting between them peaks, and the neighbouring region holds the rest of it. A
species found in adjacent regions of one broad band is merged into one; the scan on their shared
boundary is counted once, with the larger of its two readings, and the merge is repeated until
nothing more joins (pieces are taken strongest first, and the last piece of a tail over three
regions was left apart: 2653.32 and 2998.45 Da of the IP-RPLC conjugate run). Pieces of comparable
height (each at least a tenth of the other) whose joined trace falls below half the lower apex
between them are two bands of one mass - isomers either side of a boundary - and stay apart; a scan
where neither piece has a reading (a gap the linking bridged, a frame whose fit gave the species
nothing; three scans at most) is read across from its neighbours, not as a valley, while a longer
stretch without a reading is a valley. A piece that a shared boundary cut off and its region read up
to 1.5 Da off its band, beyond the linking tolerance, is joined to the band where both read the same
tooth of the isotope comb in the scans themselves (`features.link.merge_boundary_pieces`,
`refine.tooth_position`: the class pattern matched against each scan's own points), and the joined
species keeps the mass its own isotopes support (n-1 of the IP-HILIC NC run: one report at 2.35 %
instead of 1.9 % and 0.5 %); a deaminated form lies one tooth away and stays apart. With
`linking.set_aside_later_elutions` (on in the two oligonucleotide methods, off by default) the run's
main species' later elutions - its tail past its band and its column-wash peak: the same molecule by
its isotopes, at most a twentieth of it, starting more than 0.2 min after its band ends - are named
in its flags instead of being reported, and a species peaking within 0.1 min of such a wash peak (a
later elution that rises and falls, its highest reading twice its first and last) is set aside the
same way under an earlier species of its own mass at least twenty times stronger (NC's +201.4 Da
form at 25.4 min). An isomer eluting later at under a twentieth of the main species is set aside as
well, since its isotopes cannot tell it apart - an isoAsp or disulfide-scrambled protein variant, a
branched polymer beside a linear one - which is why the other methods leave the step off. In a
polarity-switching run each polarity is processed separately and species are matched by neutral mass
and apex (within 0.2 min) afterwards. Which scans are processed is settled before anything else
(`core/polarity.py`): every MS scan's polarity must be tagged in the file or stated, a run with a
scan of undetermined polarity is refused, and a statement applies to untagged scans only - one
polarity for all of them, or `cycle`, each the polarity of its position in the run's switching
cycle (`usage.md`, "Polarity").

A species' amount is its base form, integrated over its trace (`Species.base_intensity`); its total
over every adduct form resolved (`total_intensity`) is reported beside it. Which adduct forms are
resolved depends on the region: a region attaches an adduct type to its species only where it shows
that adduct next to its strongest species, and doing so everywhere makes near-coincident forms of
co-eluting species trade signal (with sodium and potassium forced into every region, the IP-HILIC
NC run lost its PS-to-PO impurity and NC - dG). Where a region does not attach an adduct, the same
forms come out as species of their own; they are folded into the species they belong to. A species
whose mass is a stronger (base form), co-eluting species' plus an adduct state of cation adducts or
of adduct types some region of the run evidenced (the mobile phase's amines, acids and solvents,
whose clusters can lie within a dalton of an oligonucleotide's n+1; average-mass shifts, within 0.6
Da or 2.5 peak widths M/R, whichever is larger; apexes within 0.1 min and traces correlating at
r >= 0.8, both on all forms) is counted as that species' adduct form, unless a known modification of
its class explains the difference as well (peptide oxidation lies 1.04 Da from an ammonium adduct,
an oligonucleotide's n+1 can lie within a dalton of amine and HFIP clusters): a report too many is
the lesser error. Forms are folded before the pieces of a species split over two regions are
merged, so that a form is judged against its parent's piece from the same region. Base forms are
measured for every species alike, and the retention-time apex is read on the base trace for the
same reason, unless the base form is less than a tenth of the species (an adducted form reported
apart).

What the fold leaves - forms of an adduct no region evidenced, a ladder longer than the decoder's
`max_per_type`, a pair whose traces correlate less - is marked rather than folded
(`features.annotate.mark_adduct_forms`, after the merges): a species one to four adducts of one
kind of the method's whole library (the mode's adducts and `include`, evidenced or not) above a
stronger species (base form) of its polarity, within the tolerance of a mass difference below,
co-eluting with it (apexes within 0.05 min, or in one region each apex inside the other's band at
half height; overlapping bands alone admitted a 4522 Da species peaking 0.26 min before a 4264 Da
one of the IP-RPLC NC run, two DIPEA above it), is that species' adduct form unless a modification
of its class explains the difference as well (under tripropylamine-HFIP ion pairing a species can
carry a ladder of tripropylamine N-oxides, 159.27 Da each, longer than the two of a kind the
oligonucleotide methods fit). The band runs from a species' first to its last scan at half height
or more and, since 0.1.3, reaches 1.5 scan steps beyond them: the trace crosses half height within a
step beyond those scans, and the apex compared with the band, the highest scan, lies within half a
step of the true one, so sampling alone does not decide the test (at a scan a second, a form whose
share of its parent rises on the parent's flanks can peak one scan beyond the parent's last scan at
half height). `linking.mark_evidenced_only`, off in every bundled method, restricts
the marking to the adducts the run evidences, as the fold's library is: the whole library can name
a real species a form of an amine the mobile phase does not hold, but on the synthetic benchmark
the restricted one left weak amine forms unmarked where no region evidenced the amine, and
precision fell. A form stays in the species list with its parent's id
(`Species.adduct_form_of`) and annotation; the impurity table and the MS purity give it no row and
no share of the base-form signal and count its amount in its parent's all-forms total and adduct
fractions. The step marks nothing on the four Orbitrap runs. Its tolerance is the annotation's (0.15
Da or 15 ppm), tighter than the fold's, and so is the modification check it makes: under
tripropylamine-HFIP ion pairing a species' tripropylamine N-oxide (TPAO) form is folded where a
region evidenced TPAO and the traces correlate, marked otherwise where it lies within 0.15 Da of one
to four TPAO above a stronger co-eluting species, and reported apart only where neither applies. The
fold declines a form two TPAO above a species (318.54 Da) wherever an n+1 (2'-OMe C, 319.21 Da) lies
within its tolerance - from 4 kDa on at the RDa's resolving power - and the marking takes it.

Both steps share their rules for what makes a species a form (`features.identify`). A mass
difference that matches no state of any co-eluting parent as read can also be tested one isotope
step (1.00336 Da) up and down (`linking.identify_read_off`, off in every bundled method: on the
synthetic benchmark it folded a true impurity), within the state's tolerance but at most half a
step: a weak form's envelope blends with its neighbours', and its average mass can read a
dalton off; a match as read, to any parent, comes first. A state that a modification of the class
matches as read or one isotope off is ambiguous (ammonium against an oxidation read one isotope
heavy): a form identified as read at it is kept but left out of the merged amount (below), a match
one isotope off at it identifies nothing, and a species a modification explains as well is flagged
"ambiguous: ...". A method's identify-only states (`deconvolution.adducts.identify_only`) are
never fitted as region columns - a column's template can take a co-eluting neighbour's ladder, and
`refine._merge_adduct_components` merges a component one library adduct above another into it
with no co-elution test - and are identified at the run level only, as whole states, within the
fold's tolerance in both steps, where the run evidences what their adducts require
(`Adduct.requires`), and up to an amount bound (half the parent's base form for one unit; three
times the parent's own steps for a combination; `identify.unexplained_columns` counts with the
species the parent's columns within one isotope-envelope sigma of it that the parent's own ladder
does not explain, since a co-eluting conjugate two daltons below a parent's adduct state is fitted
partly as that column). `rda_iprp_neg_oligo` lists the four states of a
+177.16 Da unit of unknown composition (`chem/adducts.py`: an adduct known by its shifts only, no
formula).

A method's mobile-phase additives (`deconvolution.adducts.additives`, `chem/additives.py`) are
applied before any of this, by `chem.additives.resolve`: the include, exclude and identify-only
lists every reader of the adduct settings uses (the region fit's parameters, the run-level
identify-only states, `annotate.ambiguous_states`). The mode's reagent adducts that no named
additive gives are excluded, the additives' own included, and their impurity profiles appended
to the identify-only states (less a single-adduct state of a fitted adduct's mass); the method's
own include and exclude apply after them. With no additives the lists are the method's as
written.

Every form identified is recorded with its parent: a fold leaves an `AdductFormRecord` in the
parent's `folded_forms` (joined where the parent's pieces are merged, `link._absorb`), and
`features.annotate.form_accounts` lists, per listed species, its fitted columns (less what its
folded forms brought under the same labels), its folded forms and the species marked as its forms.
Each species then has two amounts: its base form, and its merged amount, all its forms but those
the guards leave out (`merged_amount_guards`: a fitted column of two or more adducts beyond 3 x
what independent attachment of its own single steps predicts, any adduct column within 3
isotope-envelope sigmas of a stronger co-eluting species' base form, and the ambiguous ones).
`quant.merge_adduct_forms` chooses which percent is primary; it changes no step of the processing,
so `process.set_primary_basis` switches a result afterwards (the desktop application's box).

### Species isobaric with an adduct form

Identification uses masses and co-elution only, and the region's fit settles two templates of one
m/z pattern in favour of the stronger species' adduct column before any time information is used: a
species whose mass lies within an envelope's width of a co-eluting species' adduct form ends up in
that column. With `linking.split_isobaric_forms` (`features/isobaric.py`, run after the marking:
mark, split, mark again) every identified form is tested against its parent's elution profile.
`TemplateBank.quantify` records each column's per-scan standard error from the weighted fit's
covariance (`features.quantify.column_sigma`: the inverse Gram matrix over the columns the fit used,
`1/sqrt(G_jj)` for a column left at zero; shot noise and the noise floor only), carried through
linking (quadrature), the fold (quadrature under the combined label) and piece merges (the kept
piece's per scan) as `Species.adduct_sigma`. `profile_test` fits the form as a share of the
parent's base form that is a cubic Bernstein polynomial of the parent's smoothed height (non-negative
coefficients: flat, lower at the top or higher there, the same on both flanks), weighted, from the
flank that predicts less, scans beyond 2.5 standard errors left out; the errors are the fit's times
the run's gain plus a jitter in proportion to the reading (`noise_model`, maximum likelihood on the
second differences of the forms' shares, which neither a share nor an excess changing over several
scans enters); the gain is the median form's, the scans' correlation is read from the second
differences of the forms whose gain is at most 4 times it (a form holding an excess where its
parent fades reads a curvature as correlation, and would set every test's errors), and inflates the
gain and the sums' variance (`(1 + rho) / (1 - rho)`). The statistic is the largest sum of
standardised residuals over contiguous scans; 6.5 standard errors over 3 scans, at least 1.5 times
the parent's share over the excess band (the ratio guard) and an apex inside the scans tested make
an excess, which is fitted jointly to co-eluting species whose ions reach the column (each as a
smooth share of its own height) and to species split from the same parent at a form with fewer
adducts; the remainder is tested again. `process._band_reader` sums the scans where the remainder
dominates (each band once), reads the mass again (`refine._refine_mass`), walks one or two adduct
steps down for a taller envelope no listed species explains (the excess is then that species'
form), and confirms the species: at the mass read, its ions stand above the parent's form predicted
there (the base form's height on that charge state times the share) by the charge state's chance
level and half the prediction, on three charge states or more and on two thirds of those where the
prediction itself stands above the level. A height is the window's tallest point above its
surroundings' median; the chance level (`_height_null`) is 1.3 times the 99th percentile of the same
statistic, with the state's window, at positions of the summed spectrum off the envelopes the
species list holds where the excess dominates (the parent's at its charge states; each co-eluting
species', its adduct columns' and its marked forms' at their own; those within three envelope sigmas
of the mass asked or read are the test's own), and a charge state whose window a co-eluting listed
envelope overlaps is not counted (its ions are that species'): the statistic is a maximum: its
99.9th percentile lies 1.2-7 noise standard deviations up with the
window's points and the noise's correlation and sparseness, but stays 1.1-1.35 times its 99th
percentile for light-tailed noise. Confirmed, at least `linking.isobaric_min_form_percent`
(10 %) of its form's column and `linking.isobaric_min_percent` of the run, the remainder is a species (`isobaric_with`); else a
candidate, left in the form. A split species takes its own forms from the parent's other columns
where a joint fit of the parent's share and its profile gives it 2 standard errors
(`join_split_forms`). Then the masses of the split species are set (`process.apply_mass_type`: the
average mass read; no monoisotopic reading), the forms are marked again (never a split species as
the form it came from), and the merged-amount guards run on the final species.

Species are annotated against the main species by their mass difference, like with like: the
modifications' average-mass deltas for average masses (a residue of an oligonucleotide weighs
0.13-0.25 Da more on average masses than monoisotopically, and PS to PO is -16.07 against -15.98
Da), their monoisotopic deltas where both species report a monoisotopic mass as their primary one
(below), never one of each, within 0.15 Da or 15 ppm of the main species' mass, whichever is larger
(0.05 Da or 12 ppm monoisotopic). The difference
of two species of one run carries little of its calibration error, and the floor keeps the
deaminated form of the IP-HILIC conjugate run, read 0.12 Da light; a species whose charge states
disagree gets the two species' combined mass spread, up to the 40 ppm of before (a PS-to-PO
impurity overlapping its parent at time-of-flight resolving power can read a few tenths of a dalton
off, its charge states disagreeing as much). Twice and three times a modification are read only for
those one molecule carries at several sites (`chem.modifications.REPEATING`), within half the
tolerance (the adduct fold and the adduct-form check, which ask whether a modification could
explain a difference, take the whole tolerance): with every modification's multiples and 40 ppm, a
tripropylamine N-oxide adduct of an oligonucleotide (159.27 Da) read as three cyanoethyl groups
(159.19 Da), and the fold kept it apart. Where several modifications match, each is named, the
closest first. On the Orbitrap runs n+1 and n-1 of the conjugate read as an A phosphorothioate or a
G phosphodiester residue (345.27 and 345.21 Da on average masses; the truth's difference is 345.27
Da), and n-1 of NC as an A (or dG) phosphodiester, which the monoisotopic comparison missed.

Base-form shares are exact only where co-eluting species carry the same adduct load: under ion
pairing with acetate the main species' load falls at its own apex, and base-form shares there
understate impurities by up to the ratio of the loads (1.05-1.2 on the IP-HILIC conjugate run,
up to 1.7-1.9 on the IP-HILIC NC run; `benchmarks.md`).

### Monoisotopic masses

Every species is reported with its average mass and, where the data allow, its monoisotopic mass
(`deconv/mono.py`; `deconvolution.mass_type` picks which is the primary `mass`, the average one in
every bundled method). The monoisotopic mass is IUPAC's: the most abundant isotope of each
element, the lowest peak of the pattern for CHNOPS and most elements.

After a region's fit and every drop step, each component is read on its own base-form signal (the
grid view less every fitted template but its own base-form ones), at the charge states whose isotope
spacing, 1.00336 / z, is at least `mono_min_spacing_fwhm` peak widths of the method's instrument
model: the comb's phase and coherence on that signal, each tooth's area, noise and centroid, and the
width of the comb's tallest peak on the profile. The class pattern is fitted to the tooth areas at
offsets of -3 to +3 teeth from the template's own monoisotopic tooth (chi-square, with a model error
of 25 % of each tooth and 2 % of the apex: the class is an average composition), and the best offset
names the monoisotopic tooth. Guards refuse what that cannot settle, the first that fails giving the
reason: no resolved charge state, a monoisotopic peak under 1 % of the tallest isotopologue or under
5 noise sigmas, peaks wider than the model allows or a signal off the comb (a resolving power the
method overstates, a wrong charge), a lone charge state whose monoisotopic peak is not among the
tallest, an offset fit that cannot tell neighbouring teeth apart, charge states that disagree, an
offset fit that names a tooth two or more off (one lower under the phosphorothioate classes, which
no oligonucleotide is heavier in isotopes than), another component's templates on the tooth, a tooth
holding too little or too much, first two teeth out of the class's ratio (two species a dalton
apart), signal on the tooth below or two or three below (a halogen or selenium pattern), and, below
3 kDa, a peak in the summed spectrum one or two isotope steps of the elements (0.996-1.003 Da a
step) below the monoisotopic one (the species is then a heavier isotopologue of another molecule;
above 3 kDa the carbon-13 envelope outweighs one heavy atom's isotopes, and a deamidated form's
peak, a few ppm off a step, could fall in the band). The mass is the monoisotopic peak's own
centroid on the summed spectrum where it is a strong peak, else the comb's position for it.

A species combines its pieces' readings (its components in each region, and the pieces merged with
it as the same molecule; not adduct forms): pieces under a tenth of the strongest of their polarity
change nothing, and a counted piece on another tooth leaves the species without one. The reading
must agree with the species' own average mass (lighter than it, within 1.2 Da of it less the class's
average-minus-monoisotopic offset), the run's peaks must not be wider than the model allows (else no
reading of the run stands, and the run warns), and two co-eluting species below 3 kDa whose readings
lie one or two isotope steps of the elements apart are one molecule's isotopologues, which the fit
reported apart because the class (a CHNOPS average) does not describe the molecule's isotopes
(chlorine, bromine, sulfur, metals): the heavier one's reading is refused, and the lighter one's too
unless the heavier carries less than 0.4 of its amount (the lighter is then the molecule: for every
element whose monoisotopic isotope is not its lightest, the monoisotopic member is the stronger).
Everything inside the processing compares average masses; the primary mass is set at the end.

## 6. Integration, purity and saturation

Chromatographic integration follows the Agilent CDS model: initial events (slope sensitivity,
peak width, area and height reject, shoulders) plus a timed event table. Valley-separated peaks
share one baseline and are split by a drop line, which conserves the cluster's total area.
See `integration_events.md`. The UV slope threshold of every bundled method is read from the
trace's noise, per one-minute block (`chrom/integrate.py`).

Where a slope threshold set by hand is far below a counts trace's noise, the slope never settles,
a whole analysis window becomes one cluster, and its straight baseline runs above the smaller
peaks: they get negative heights and are dropped, and the other areas depend on the window.
`integration.<signal>.baseline_penetration: redraw` (`keep`, the straight line, is the default
everywhere) changes only the clusters where that line lies more than the trace's point noise above
every point of some piece: the baseline is redrawn through the valleys the line cuts through,
deepest first, until none lies more than the point noise below it (a shoulder drop or a valley in a
`baseline_hold` is never a baseline point; code `P` at the redrawn valleys); the other valleys keep
their drop lines, and a piece of such a cluster that stands less than three times the point noise
above its own valley-to-valley line, unless it is a shoulder, is not reported. Detection is not
changed (`_build_peaks`, `_redrawn_cluster`; vectorised over the cluster's pieces).

The UV area-% purity can be restricted to the sample's peaks (`quant.uv_purity_scope`,
`quant/purity.py: uv_scope`). Each UV peak's span is moved onto the MS axis by the UV-to-MS delay
(a plumbing volume over the flow rate, or the run's own estimate: `process.py:
uv_delay_setting`) and set against the deconvolved species' traces (the species signal per unit
of UV area, relative to the peak holding the most), the ion current above its local baseline, and
the sample's elution zone (the species' apexes widened by a margin, those of a broad run of
touching peaks left out: a column wash carries some of the sample's species); a solvent peak, a
peak outside the zone, a broad hump (without species, or wholly outside the zone) and a peak
without ions are left out by rules in that order, and the
`all`, `sample` and `ms` readings are written side by side. A blank run's UV trace, recorded over
the analysed span, is subtracted first where it coincides with the sample's baseline segments
within the trace's noise after a shift and an offset (`chrom/blank.py`); otherwise the record says
why.

Saturation is reported at two levels. A clipped, flat-topped MS frame is detector saturation. A
peak whose MS response falls at the apex relative to its own flanks, measured against the UV
trace after cross-correlation alignment, is ionisation-limited: the column is delivering more
analyte than the source can ionise. Both raise warnings that name the affected peaks.

## 7. Method versions and migration

A method file written by `Method.to_yaml` starts with `lcmsdeconv_version` (every bundled method
carries 0.1.3); `Method.from_dict` keeps it as `Method.written_by`, not as a setting. A file
without it was written before 0.1.3 and is read as 0.1.2 read it: settings it lacks take their
defaults, its `deconvolution.mass_type: mono` (which 0.1.2 did not apply) is read as average with
a warning, keyword settings outside their values are read as their defaults, and the UV
integration keeps 0.1.2's slope threshold; a file named like a bundled method that lacks settings
the bundled method sets, or holds a value 0.1.3 changed, is warned of, the settings named
(`core/method.py`). Every result carries `software` (`process.software_block`): the version that
processed the run, the version that wrote the method file, and the effective values of the
settings 0.1.3 added, as the method, a command-line option or the desktop application set them, so
results of 0.1.2 and 0.1.3, and of a bundled method and a saved copy, can be told apart.
`docs/changes.md` says what changed and how to migrate.

## Module map

| Path | Responsibility |
| --- | --- |
| `chem/` | elements, formulas, isotope patterns, compound classes, adducts, modifications, instrument response |
| `synth/` | synthetic compounds, impurities, charge and adduct distributions, rendering, labels, whole runs; `synth/fast.py` holds compiled equivalents of the training-frame steps that are equal bit for bit to the shared functions they stand for (`tests/test_synth_fast.py`), which inference never calls |
| `nn/` | grid, featurization, model, losses, training, ONNX export, inference |
| `core/` | data model (spectra, runs, results), methods, vendor-thresholded profiles (`profile.py`) |
| `deconv/` | templates, mass-histogram decoding, co-elution of charge states, NNLS refinement, per-spectrum pipeline, monoisotopic reading (`mono.py`) |
| `diagnostics.py` | charge oracles, one-to-one scoring, loss and false-species attribution |
| `provenance.py` | where each reported species was read from (`process_run(..., provenance=True)`): regions, scans, pieces and merge steps, components, charge-state windows with the signal the scans measured and what the fit left in them, what each region's fit dropped, evidence figures |
| `features/` | regions, per-frame quantification, retention-time linking, annotation |
| `chrom/` | integration events and the integrator, the UV blank (`blank.py`) |
| `io/` | mzML, mzMLb and Thermo readers (Waters functions, the lockspray kept apart), the mzML writer, the PSI-MS and UO vocabularies they use, saved with the package and never fetched (`vocabularies.py`, `data/cv/`), the lock-mass correction (`lockmass.py`), result files |
| `quant/` | purity (the UV purity's scope: `uv_scope`), calibration, potency, saturation |
| `report/`, `gui/`, `cli.py` | HTML reports (every name and text from the run, method or processing escaped), desktop application, command line |

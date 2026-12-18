"""Train a charge network (LadderNet by default) on synthetic frames, on a CPU or a GPU.

Frames are rendered along the inference path (summed, vendor-thresholded profile scans
resampled onto the logarithmic grid) from a mixture of positive-mode proteins and polymers,
negative-mode ion-pairing oligonucleotides on time-of-flight and on Orbitrap instruments (35 000
to 280 000 resolving power at m/z 200) and a general positive-mode mix. Every epoch prints
the charge accuracy on ion bins next to that of the comb estimator as the pipeline runs it (over
the whole spectrum, isotope-spacing charges on Orbitrap spectra) on the same validation frames,
by kind of spectrum and weighted by log-SNR and by intensity: the bar a network has to clear
before it is worth using. The best checkpoint is saved as soon as it improves, so an
interrupted run still leaves a model.

Singly charged ions (chemical background, small molecules) dominate the bins and are learned
first; ``--singly-charged`` controls them:

    drop     generate none: the network never sees a z = 1 ion
    ignore   generate them, but give their bins no weight in the loss
    keep     train on everything (a later fine-tuning stage)

Examples:

    # quick check that everything works (a few minutes)
    python scripts/train_charge_net.py --smoke

    # a stage-1 run on the GPU, singly charged ions ignored, within 16 GB of RAM
    python scripts/train_charge_net.py --singly-charged ignore --epochs 40 --train-len 6000 \\
        --batch-size 8 --max-ram-gb 16 --max-gpu-memory-gb 14 --out runs/ladder_stage1.pt

    # stage 2: continue from stage 1 with singly charged ions included
    python scripts/train_charge_net.py --device cuda --singly-charged keep \\
        --init runs/ladder_stage1.pt --epochs 10 --lr 3e-4 --out runs/ladder_stage2.pt

    # the whole-spectrum recipe (experimental): one 131 072-bin window, z = 1 labelled in one
    # stage, instrument scan ranges, strong background in a quarter of the spectra, real-like
    # ion-pairing oligonucleotides; --iso-channels adds the isotope-charge input channels, and
    # --view comb trains the ladder that reads a grid of any length whole (the same frames)
    python scripts/train_charge_net.py --recipe v3 --iso-channels --out runs/ladder_v3_iso.pt
    python scripts/train_charge_net.py --recipe v3 --iso-channels --view comb \
        --out runs/ladder_v3_comb.pt
    # v4: v3 with lone multiply charged oligonucleotides in the real-like Orbitrap spectra
    python scripts/train_charge_net.py --recipe v4 --iso-channels --out runs/ladder_v4_iso.pt

    # GPU speedups that change only the rounding of the computation (gpu_training/probe.py
    # measures which are faster on a GPU with the same loss and gradients; train_all.py passes
    # those): cudnn_benchmark, tf32, index_select, fused_adamw
    python scripts/train_charge_net.py --recipe v4 --iso-channels \\
        --gpu-speedups tf32,index_select --out runs/ladder_v4_iso.pt

    # where the data workers run and how their spectra reach the training (setup measures
    # which delivers the most on this computer; train_all.py passes it): the ordered loader
    # hands single spectra to whichever worker is free, each worker bound to a core of its own,
    # opted out of Windows' power throttling (EcoQoS)
    python scripts/train_charge_net.py --recipe v4 --iso-channels --loader ordered \\
        --cpu-binding core --worker-qos high --out runs/ladder_v4_iso.pt

    # both views in one process, on one stream of spectra (each spectrum made once, a step of
    # each network per batch; each keeps its own checkpoint, resume state, log and status).
    # Per-view values of --head-chunk, --expected-step-seconds and --gpu-speedups are separated
    # by '/', the outputs by ','; --max-hours stops the run cleanly at a wall-clock limit
    python scripts/train_charge_net.py --recipe v5 --iso-channels --view window,comb \
        --head-chunk 16/none --gpu-speedups index_select/none --max-hours 3.5 \
        --out runs/ladder_v5_window.pt,runs/ladder_v5_comb.pt

    # v7: v6 with spectra at a resolving power of 1 000-5 000 and polymer series (what the GPU
    # package trains, gpu_training/train_all.py)
    python scripts/train_charge_net.py --recipe v7 --iso-channels --view window,comb \
        --out runs/ladder_v7_window.pt,runs/ladder_v7_comb.pt

    # export for inference (ONNX + JSON sidecar next to it)
    lcmsdeconv export-onnx runs/ladder_stage1.pt -o runs/ladder_stage1.onnx

Pausing and resuming: press Ctrl+C once (or create an empty file named PAUSE, or PAUSE.txt, in
the output's folder); the current step finishes, the whole training state is saved to
``<out>.resume.pt`` and the run ends. Run the same command again with ``--resume`` to continue exactly where it
stopped, inside an epoch if need be; it refuses to resume with settings that would change the
run. The state is also saved every ``--save-every`` minutes and after every epoch, so a crash or
a power cut loses at most that much work. A new run will not start over a paused one's state
unless ``--restart`` says to discard it.

On a GPU, a LadderNet run that scores all charges at once (no ``--head-chunk``) stops the same
way, with exit code 5, when its steps slow to seconds with the GPU memory near the cap, which
raises no error (the crawl guard, ``lcmsdeconv.nn.train.crawling``): continue it with
``--resume --head-chunk 16``. gpu_training/train_all.py does so by itself. With ``--max-hours``
the run stops the same way at that wall-clock limit, with exit code 6 and the stop reason
"time_limit" in ``<out>.status.json``; the checkpoint holds the best of the epochs completed.

While it waits for the GPU (LadderNet's active bins, the log steps, validation) the training
process sleeps on a blocking CUDA event (``--gpu-wait blocking``, the default) instead of
spinning a processor core, which the data workers then have; ``--gpu-wait spin`` waits as CUDA
does by default.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from lcmsdeconv.nn.machine import auto_workers, single_threaded_workers
from lcmsdeconv.nn.train import (
    GPU_SPEEDUPS,
    GPU_WAITS,
    TrainConfig,
    parse_gpu_speedups,
    train,
    train_views,
)
from lcmsdeconv.synth.compounds import DEFAULT_CLASSES, ClassConfig
from lcmsdeconv.synth.config import SynthConfig
from lcmsdeconv.synth.pool import LOADERS, choose_loader


def mixture(crop: int = 32768, background_ions: int | None = None) -> list[tuple[float, SynthConfig]]:
    proteins = SynthConfig(classes=[ClassConfig("peptide", (2000.0, 90000.0), 3.0),
                                    ClassConfig("peg", (1000.0, 15000.0), 1.0)],
                           mode="rplc", polarity=1, crop_size=crop)
    oligos = SynthConfig(classes=[ClassConfig("dna", (2000.0, 25000.0)),
                                  ClassConfig("rna", (2000.0, 25000.0)),
                                  ClassConfig("ps_dna", (2000.0, 25000.0)),
                                  ClassConfig("ps_rna", (2000.0, 25000.0))],
                         mode="iprp", polarity=-1, crop_size=crop)
    # resolving power at m/z 200 from 35 000 to 280 000, the common Orbitrap settings: the real
    # Q Exactive Plus runs of docs/benchmarks.md were recorded at 140 000 (155 000 measured)
    orbitrap_oligos = SynthConfig(classes=[ClassConfig("ps_dna", (1500.0, 12000.0)),
                                           ClassConfig("ps_rna", (1500.0, 12000.0))],
                                  mode="iprp", polarity=-1, crop_size=crop,
                                  instrument_kind="orbitrap",
                                  resolution_range=(35000.0, 280000.0))
    general = SynthConfig(classes=list(DEFAULT_CLASSES), mode="rplc", polarity=1, crop_size=crop)
    mix = [(0.3, proteins), (0.25, oligos), (0.25, orbitrap_oligos), (0.2, general)]
    if background_ions is not None:
        # real column-wash regions carry far more singly charged background than the default
        # 0-40 ions per spectrum; a network that must learn to reject it has to see it
        for _w, cfg in mix:
            cfg.background_ions_range = (0, int(background_ions))
    return mix


#: the whole-spectrum recipe's window: a region's whole grid (400-2 500 m/z is about 91 600
#: bins) and the ladder's far rungs (z = 1 <-> 4 is 69 315 bins) in one window
V3_WINDOW = 131072


def mixture_v3(window: int = V3_WINDOW, background_ions: int | None = None
               ) -> list[tuple[float, SynthConfig]]:
    """The whole-spectrum recipe (experimental): :func:`mixture`'s four kinds of spectra with the
    same weights, each read whole in one ``window``-bin crop, measured over an instrument's scan
    range (so that missing charge states lie inside the grid), with 0-200 singly charged
    background ions that are 10-100 times stronger in a quarter of the spectra; the Orbitrap
    oligonucleotides span dna, rna, ps_dna and ps_rna from 1 to 12 kDa, half the spectra with
    the charge states of real ion-pairing runs (one to three).

    The Orbitrap spectra are thresholded as Thermo profile spectra are (3-6 electronic noise
    sigmas: most bins zero), and half of them are recorded at the resolving power of the real
    runs (130 000-185 000 at m/z 200), the other half over the whole 35 000-280 000. Measured on
    real-like synthetic envelopes as on the real runs (zero bins near an envelope, peak width,
    isotope-reader accuracy at z >= 2): 0.93, 1.21 bins and 0.89 at that resolving power and
    0.90, 1.36 and 0.78 over the whole range, against 0.86, 1.13 and 0.90 on the real runs; the
    default 0-3 sigmas give 0.15, 1.36 and 0.59. Without the threshold the isotope-charge
    channels fire mostly on noise bins, which real spectra hardly have.

    The result has five components: the Orbitrap one is split into those two halves, each at
    half its weight (``mix[2]`` the whole range, ``mix[3]`` the real runs' resolving power)."""
    mix = mixture(crop=window, background_ions=200 if background_ions is None else background_ions)
    for _w, cfg in mix:
        cfg.scan_range = "instrument"
        cfg.background_strong_prob = 0.25
    weight, orbitrap = mix[2]
    assert orbitrap.instrument_kind == "orbitrap"
    orbitrap.classes = [ClassConfig(c, (1000.0, 12000.0)) for c in ("dna", "rna", "ps_dna", "ps_rna")]
    orbitrap.oligo_real_like_prob = 0.5
    orbitrap.threshold_sigmas_range = (3.0, 6.0)
    at_real = replace(orbitrap, classes=list(orbitrap.classes),
                      resolution_range=V3_REAL_RESOLUTION)
    mix[2] = (weight / 2, orbitrap)
    mix.insert(3, (weight / 2, at_real))
    return mix


#: resolving power (at m/z 200) of half the v3 Orbitrap spectra: the real Q Exactive Plus runs
#: were recorded at 140 000 and measure about 155 000
V3_REAL_RESOLUTION = (130000.0, 185000.0)


def mixture_v4(window: int = V3_WINDOW, background_ions: int | None = None
               ) -> list[tuple[float, SynthConfig]]:
    """Recipe v4 (experimental): :func:`mixture_v3` with lone multiply charged
    oligonucleotides. In the real-like Orbitrap spectra (half of them), a share
    :data:`V4_SINGLE_STATE` of the oligonucleotide main compounds show one charge state only
    (``SynthConfig.oligo_single_state_prob``), their impurities with them.

    In v3's spectra 99.8 % of the envelopes with no other charge state of their species in view
    are singly charged background ions, and where the isotope reader reads a charge of 2 or more
    on such a lone peak the label is z = 1 for 97.6 % of the signal. A network trained on them
    learns that a charge without ladder rungs is z = 1 and overrides a right isotope reading on
    every lone multiply charged envelope (docs/training.md, recipe v4). Only Orbitrap spectra get
    them: a lone envelope's charge is in its absolute m/z, which only the isotope-charge channels
    carry, and those are read on Orbitrap and FT-ICR spectra only."""
    mix = mixture_v3(window, background_ions)
    for _w, cfg in mix:
        if cfg.instrument_kind == "orbitrap":
            cfg.oligo_single_state_prob = V4_SINGLE_STATE
    return mix


#: recipe v4: share of the real-like Orbitrap spectra's oligonucleotide main compounds that show
#: a single charge state
V4_SINGLE_STATE = 0.4


def mixture_v5(window: int = V3_WINDOW, background_ions: int | None = None
               ) -> list[tuple[float, SynthConfig]]:
    """Recipe v5 (experimental): :func:`mixture_v4` with clean lone envelopes. Every real-like
    oligonucleotide main compound of 0.9 to :data:`V5_SINGLE_STATE_MAX_MASS` Da shows a single
    charge state, and three quarters of the Orbitrap spectra are real-like.

    In v4 most single-state oligonucleotides were heavier than the isotope reader resolves
    reliably: on lone envelopes of z >= 2 it read the charge right on 0.83-0.96 of the signal
    below 5 kDa, 0.40-0.67 at 5-8 kDa and 0.01-0.52 above 8 kDa (z + 1 or a divisor), so at lone
    peaks the reader read as k >= 2 the label was k for 0.20 of the signal, another charge for
    0.33 and z = 1 for 0.47, and a network keeps reading lone envelopes as z = 1 (arm A1V4).
    Here, at those peaks: k 0.36, another charge 0.07, z = 1 0.57 (in the real-like spectra k
    0.47, z = 1 0.44)."""
    mix = mixture_v4(window, background_ions)
    for _w, cfg in mix:
        if cfg.instrument_kind == "orbitrap":
            cfg.oligo_single_state_prob = 1.0
            cfg.oligo_single_state_max_mass = V5_SINGLE_STATE_MAX_MASS
            cfg.oligo_real_like_prob = V5_REAL_LIKE
    return mix


#: recipe v5: the heaviest single-state oligonucleotide (Da) and the share of real-like Orbitrap
#: spectra
V5_SINGLE_STATE_MAX_MASS = 5000.0
V5_REAL_LIKE = 0.75


def mixture_v6(window: int = V3_WINDOW, background_ions: int | None = None
               ) -> list[tuple[float, SynthConfig]]:
    """Recipe v6 (experimental): :func:`mixture_v5` with resin-made peptides on a Q-TOF.

    A sixth component, :data:`V6_PEPTIDE_WEIGHT` of the spectra (the five of v5 keep their
    proportions in the rest): peptides of 0.8-6 kDa made on a resin, with the impurities of that
    synthesis (deletions, truncations, doubled residues, protecting groups left on), charging by
    their basic sites (``synth.charge.peptide_charge_shape``: one to four charges, often a single
    state), recorded in positive mode on a time-of-flight instrument of 40 000-55 000 resolving
    power, over an instrument's scan range and with v3's background.

    Its frames carry the isotope-charge channels although the instrument is a time-of-flight
    one (``SynthConfig.iso_any_instrument``): every charge state of such a peptide is resolved
    there, the bundled peptide method reads isotope charges (with the neighbour's share, as
    these frames' channels are read: ``SynthConfig.iso_neighbour_share``), and a peptide that
    shows one charge state has no ladder to be read from (the lesson of v4 for lone
    oligonucleotide envelopes). The other time-of-flight components stay without them, as in v5, so a network
    trained with this recipe reads the channels wherever the method reads isotope charges and
    not by the instrument's kind (``TrainConfig.iso_by_method``, recorded with the network)."""
    mix = [(w * (1.0 - V6_PEPTIDE_WEIGHT), cfg) for w, cfg in mixture_v5(window, background_ions)]
    like = mix[0][1]  # a time-of-flight component of v3: its scan range and background
    peptides = SynthConfig(
        classes=[ClassConfig("peptide", V6_PEPTIDE_MASS, extra={"synthesis": "spps"})],
        mode="rplc", polarity=1, crop_size=window, instrument_kind="tof",
        resolution_range=V6_PEPTIDE_RESOLUTION, scan_range=like.scan_range,
        background_ions_range=like.background_ions_range,
        background_strong_prob=like.background_strong_prob, iso_any_instrument=True,
        iso_neighbour_share=True)
    mix.append((V6_PEPTIDE_WEIGHT, peptides))
    return mix


#: recipe v6: the share of resin-made peptide spectra, their mass range (Da) and the resolving
#: power they are recorded at (the public Agilent Q-TOF runs of docs/benchmarks.md measure
#: about 45 000)
V6_PEPTIDE_WEIGHT = 0.15
V6_PEPTIDE_MASS = (800.0, 6000.0)
V6_PEPTIDE_RESOLUTION = (40000.0, 55000.0)

def mixture_v7(window: int = V3_WINDOW, background_ions: int | None = None
               ) -> list[tuple[float, SynthConfig]]:
    """Recipe v7 (experimental): :func:`mixture_v6` with low resolving power and polymer series.

    v6's networks list extra species where its spectra stop short (docs/training.md, "v6 on
    spectra outside its recipe"): at a resolving power of 1 000-5 000, where no isotope is
    resolved, and on dense polymer series. Four components take :data:`V7_WEIGHTS` of the spectra
    (the six of v6 keep their proportions in the rest), all on a time-of-flight instrument over
    an instrument's scan range and with v3's background:

    - ``low_peptide``: v6's resin-made peptides at :data:`V7_LOW_RESOLUTION`, with the
      isotope-charge channels as the bundled peptide method reads them (its reader reads little
      there, and the channels' isotope limit says so);
    - ``low_general``: peptides and proteins of 0.6-40 kDa, small molecules and PEG at that
      resolving power, without the channels, positive mode;
    - ``low_oligo``: oligonucleotides of 1.5-15 kDa at that resolving power in negative
      ion-pairing mode, half the frames charged as real ion-pairing runs are;
    - ``polymer``: one to three polymer series (``SynthConfig.polymer_prob``,
      ``synth.polymer.sample_training_series``: PEG and its ethers, PPG, poloxamer, PLA, PCL,
      polyglycerol, polysorbates; PLGA left out) with up to one protein or small molecule
      beside them, at 2 000-40 000, without the channels (the polymer methods do not read
      isotope charges)."""
    v6 = mixture_v6(window, background_ions)
    rest = 1.0 - sum(V7_WEIGHTS.values())
    mix = [(w * rest, cfg) for w, cfg in v6]
    proteins, oligos, peptides = v6[0][1], v6[1][1], v6[-1][1]
    assert proteins.instrument_kind == "tof" and oligos.polarity == -1
    assert peptides.iso_any_instrument
    low = V7_LOW_RESOLUTION
    parts = {
        "low_peptide": replace(peptides, classes=list(peptides.classes), resolution_range=low),
        "low_general": replace(proteins, resolution_range=low, classes=[
            ClassConfig("peptide", (600.0, 40000.0), 1.5),
            ClassConfig("small_molecule", (150.0, 1500.0), 0.8),
            ClassConfig("peg", (500.0, 8000.0), 0.5)]),
        "low_oligo": replace(oligos, resolution_range=low, oligo_real_like_prob=0.5,
                             classes=[ClassConfig(c, (1500.0, 15000.0))
                                      for c in ("dna", "rna", "ps_dna", "ps_rna")]),
        "polymer": replace(proteins, resolution_range=V7_POLYMER_RESOLUTION,
                           n_main_range=(0, 1), polymer_prob=1.0, classes=[
                               ClassConfig("peptide", (2000.0, 60000.0)),
                               ClassConfig("small_molecule", (150.0, 1500.0))]),
    }
    mix += [(V7_WEIGHTS[name], parts[name]) for name in V7_WEIGHTS]
    return mix


#: recipe v7: the share of each new component, the low resolving power and the polymer frames'
#: resolving power
V7_WEIGHTS = {"low_peptide": 0.06, "low_general": 0.04, "low_oligo": 0.03, "polymer": 0.09}
V7_LOW_RESOLUTION = (1000.0, 5000.0)
V7_POLYMER_RESOLUTION = (2000.0, 40000.0)

#: the whole-spectrum recipes, by name
RECIPES = {"v3": mixture_v3, "v4": mixture_v4, "v5": mixture_v5, "v6": mixture_v6,
           "v7": mixture_v7}

#: the recipes whose networks read the isotope-charge channels by the method
ISO_BY_METHOD = ("v6", "v7")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--recipe", default="default", choices=["default", *RECIPES],
                    help="training spectra and settings: 'default' (the mixture above, "
                         "32 768-bin crops), 'v3', the whole-spectrum recipe (experimental: "
                         "one 131 072-bin window, singly charged ions kept, instrument scan "
                         "ranges, strong background, real-like ion-pairing oligonucleotides), "
                         "'v4', v3 with lone multiply charged oligonucleotides in the "
                         "real-like Orbitrap spectra, 'v5', v4 with those limited to 5 kDa "
                         "(where the isotope reader reads them right), 'v6', v5 with "
                         "resin-made peptides on a Q-TOF, whose spectra carry the isotope-charge "
                         "channels, or 'v7', v6 with spectra at a resolving power of 1 000-5 000 "
                         "and polymer series")
    ap.add_argument("--window", type=int, default=None,
                    help="LadderNet window in grid bins (default 32 768; 131 072 with --recipe "
                         "v3 to v7)")
    ap.add_argument("--iso-channels", action="store_true",
                    help="add the isotope-charge input channels: charge, strength and isotope "
                         "limit (LadderNet only)")
    ap.add_argument("--view", default="window", metavar="VIEW[,VIEW]",
                    help="LadderNet: 'window' reads a fixed window (inference cuts the grid into "
                         "windows of the training length); 'comb' reads any length, the whole "
                         "grid in one pass at inference (the frames add the measured channel); "
                         "'window,comb' trains both in this process on one stream of spectra, "
                         "a step of each per batch (one --out per view, comma-separated, or one "
                         "path to which _window and _comb are added)")
    ap.add_argument("--head-chunk", default=None, metavar="N[/N]",
                    help="LadderNet: score this many charges at a time and recompute them in "
                         "the backward pass (the same outputs in less GPU memory); none: all "
                         "at once. One value, or one per view separated by '/' (16/none)")
    ap.add_argument("--expected-step-seconds", default=None, metavar="S[/S]",
                    help="the training step setup measured on this GPU for this view and head "
                         "chunking with every spectrum at the active-bin cap: the pace against "
                         "which the GPU memory crawl guard judges the steps "
                         "(gpu_training/train_all.py passes it; default: the run's own steps "
                         "5 to 20). One value, or one per view separated by '/'")
    ap.add_argument("--arch", default="ladder", choices=["ladder", "unet"])
    ap.add_argument("--model-size", default="proof", choices=["small", "proof", "full"])
    ap.add_argument("--singly-charged", default=None, choices=["drop", "ignore", "keep"],
                    help="default: ignore (keep with --recipe v3 to v7)")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--train-len", type=int, default=2000, help="frames per epoch")
    ap.add_argument("--val-len", type=int, default=64)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--workers", type=int, default=None,
                    help="processes generating spectra, the bottleneck on a GPU (default: as "
                         "many as the cores and --max-ram-gb allow; each needs about 1 GB)")
    ap.add_argument("--max-ram-gb", type=float, default=None,
                    help="memory budget of the training process and its workers together: "
                         "sets the default --workers, and the run pauses if it is exceeded")
    ap.add_argument("--max-gpu-memory-gb", type=float, default=None,
                    help="cap on this process's GPU memory, CUDA context included")
    ap.add_argument("--gpu-speedups", default="none", metavar="LIST[/LIST]",
                    help=f"comma-separated GPU speedups, each changing only the rounding of the "
                         f"computation: {', '.join(GPU_SPEEDUPS)}, or none (the default). "
                         f"gpu_training/train_all.py passes those setup measured faster on this "
                         f"GPU with the same loss and gradients; ignored on the processor; a "
                         f"run may resume with others. One list, or one per view separated by "
                         f"'/' (tf32,index_select/none)")
    ap.add_argument("--gpu-wait", default="blocking", choices=list(GPU_WAITS),
                    help="how this process waits for the GPU: blocking (the default: asleep on a "
                         "CUDA event, the processor left to the data workers) or spin (CUDA's "
                         "own wait, a core at full load); the same results either way")
    ap.add_argument("--max-hours", type=float, default=None, metavar="H",
                    help="wall-clock limit of this session: past it the run stops after the "
                         "current step (or the validation of an epoch just completed), its "
                         "state saved, with exit code 6; --resume continues")
    ap.add_argument("--loader", default=None, choices=list(LOADERS),
                    help="how the data workers' spectra reach the training: 'dataloader' "
                         "(the default: torch's DataLoader, whole batches to the workers in "
                         "turn, so that the slowest sets the pace) or 'ordered' (single spectra "
                         "to whichever worker is free; the same batches). The environment "
                         "variable LCMSDECONV_LOADER overrides it")
    ap.add_argument("--loader-window", type=int, default=None, metavar="N",
                    help="the ordered loader's window: spectra in work or waiting at most "
                         "(default: five per worker)")
    ap.add_argument("--cpu-binding", default="none", choices=["none", "pool", "core"],
                    help="where the data workers run: not bound (none, the default), all on "
                         "the cores this process does not keep (pool), or each on its own core "
                         "(core; with --loader ordered only, the DataLoader gets pool)")
    ap.add_argument("--worker-priority", default="below_normal",
                    choices=["below_normal", "normal"],
                    help="the data workers' priority: below_normal (the default: the "
                         "computer's other programs come first) or normal")
    ap.add_argument("--worker-qos", default="system", choices=["system", "high"],
                    help="Windows: power throttling of the data workers and this process left "
                         "to Windows (system, the default) or opted out of (high: full speed "
                         "whatever the window state)")
    ap.add_argument("--device", default="cuda",
                    help="cuda (default: the network trains on the GPU only), cpu, or auto")
    ap.add_argument("--threads", type=int, default=None, help="CPU threads for torch")
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--minutes", type=float, default=None, help="stop after this long")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--repeat-frames", action="store_true",
                    help="reuse the same frames every epoch (and cache them in memory, one "
                         "process) instead of drawing new ones")
    ap.add_argument("--background-ions", type=int, default=None,
                    help="up to this many singly charged background ions per spectrum "
                         "(default 40, 200 with --recipe v3 to v7; more teaches the network to "
                         "reject dense background)")
    ap.add_argument("--init", default=None, help="checkpoint to start from")
    ap.add_argument("--resume", action="store_true",
                    help="continue a paused or interrupted run from <out>.resume.pt")
    ap.add_argument("--restart", action="store_true",
                    help="discard a paused run's saved state and start again")
    ap.add_argument("--keep-pause-files", action="store_true",
                    help="do not remove PAUSE files found at the start (gpu_training/train_all.py "
                         "clears them itself)")
    ap.add_argument("--save-every", type=float, default=10.0,
                    help="minutes between saves of the resumable training state")
    ap.add_argument("--out", default="runs/ladder.pt")
    ap.add_argument("--smoke", action="store_true", help="tiny run to check the installation")
    args = ap.parse_args()
    views = [v.strip() for v in args.view.split(",") if v.strip()]
    if not views or any(v not in ("window", "comb") for v in views) or len(set(views)) < len(
            views):
        ap.error(f"--view: window, comb or window,comb, not {args.view!r}")
    try:
        speedups = per_view(args.gpu_speedups, views, parse_gpu_speedups, "--gpu-speedups")
        chunks = per_view(args.head_chunk, views, _chunk, "--head-chunk")
        expected = per_view(args.expected_step_seconds, views, _seconds,
                            "--expected-step-seconds")
    except ValueError as exc:
        ap.error(str(exc))
    if args.max_hours is not None and args.max_hours <= 0:
        ap.error("--max-hours must be positive")
    try:
        import numba  # noqa: F401
    except ImportError:
        print("WARNING: numba is not installed, so spectra are generated about 20 times slower. "
              "Install it with: pip install numba", flush=True)
    restart = args.restart
    v3 = args.recipe in RECIPES  # v4 to v7 are v3 with other spectra
    if args.singly_charged is None:
        args.singly_charged = "keep" if v3 else "ignore"
    if args.window is None:
        args.window = V3_WINDOW if v3 else 32768
    try:
        loader = choose_loader(args.loader)
    except ValueError as exc:
        ap.error(f"LCMSDECONV_LOADER: {exc}")
    if args.workers is None:
        args.workers = auto_workers(args.max_ram_gb, loader=loader)
    if args.workers > 0:
        single_threaded_workers()
    if args.smoke:
        args.epochs, args.train_len, args.val_len, args.batch_size = 1, 16, 8, 2
        args.out = "runs/smoke.pt"
        restart = not args.resume  # a smoke run is a throwaway: it may overwrite the last one
    try:
        outs = view_outs(args.out, views)
    except ValueError as exc:
        ap.error(str(exc))
    cfg = TrainConfig(model_size=args.model_size, epochs=args.epochs, train_len=args.train_len,
                      val_len=args.val_len, batch_size=args.batch_size,
                      num_workers=args.workers, lr=args.lr, base_seed=args.seed,
                      max_seconds=args.minutes * 60.0 if args.minutes else None,
                      threads=args.threads, device=args.device, arch=args.arch,
                      singly_charged=args.singly_charged,
                      fresh_each_epoch=not args.repeat_frames, cache_frames=args.repeat_frames,
                      init=args.init, resume=args.resume, restart=restart,
                      save_every_minutes=args.save_every, max_ram_gb=args.max_ram_gb,
                      clear_pause_files=not args.keep_pause_files,
                      max_gpu_memory_gb=args.max_gpu_memory_gb,
                      window=args.window, iso_channels=args.iso_channels,
                      iso_by_method=args.recipe in ISO_BY_METHOD and args.iso_channels, view=views[0],
                      head_chunk=chunks[0], expected_step_seconds=expected[0],
                      gpu_speedups=speedups[0], loader=loader,
                      loader_window=args.loader_window, cpu_binding=args.cpu_binding,
                      worker_priority=args.worker_priority, worker_qos=args.worker_qos,
                      gpu_wait=args.gpu_wait, max_hours=args.max_hours, out=outs[0])
    cfgs = [replace(cfg, view=v, out=o, head_chunk=c, expected_step_seconds=e, gpu_speedups=g)
            for v, o, c, e, g in zip(views, outs, chunks, expected, speedups)]
    nets = "networks train" if len(views) > 1 else "network trains"
    print(f"{args.workers} data workers; spectra are generated on the processor, the {nets} "
          f"on {args.device}", flush=True)
    if v3:
        print(f"recipe {args.recipe} (experimental): {args.window}-bin window, "
              f"{' and '.join(views)} view{'s' if len(views) > 1 else ''}, singly charged ions "
              f"{args.singly_charged}" + (", isotope-charge channels" if args.iso_channels else ""),
              flush=True)
        synth = RECIPES[args.recipe](args.window, background_ions=args.background_ions)
        if not args.iso_channels:
            for _w, sc in synth:  # no channels at all: nothing to read by the method
                sc.iso_any_instrument = sc.iso_neighbour_share = False
    else:
        synth = mixture(crop=args.window, background_ions=args.background_ions)
    if len(cfgs) == 1:
        train(cfgs[0], synth_config=synth)
    else:
        train_views(cfgs, synth_config=synth)
    raise SystemExit(run_exit_code([Path(c.out) for c in cfgs]))


def per_view(text: str | None, views: list, convert, option: str) -> list:
    """``text``, one value or one per view of ``views`` separated by '/', as a value per view
    (``convert`` applied to each); ValueError naming ``option`` otherwise."""
    parts = [None] if text is None else [t.strip() for t in str(text).split("/")]
    if len(parts) == 1:
        parts = parts * len(views)
    if len(parts) != len(views):
        raise ValueError(f"{option}: one value, or one per view ({', '.join(views)}) separated "
                         f"by '/', not {text!r}")
    return [convert(p) for p in parts]


def _chunk(text: str | None) -> int | None:
    if text in (None, "", "none"):
        return None
    try:
        value = int(text)
    except ValueError:
        raise ValueError(f"--head-chunk: a number of charges or none, not {text!r}") from None
    if value < 1:
        raise ValueError("--head-chunk: at least 1 charge at a time")
    return value


def _seconds(text: str | None) -> float | None:
    if text in (None, "", "none"):
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"--expected-step-seconds: seconds or none, not {text!r}") from None


def view_outs(out: str, views: list) -> list[str]:
    """The checkpoint of each view: ``out`` holds one path per view, comma-separated, or one
    path, to which the views' names are added (runs/ladder.pt: runs/ladder_window.pt and
    runs/ladder_comb.pt) when there are several."""
    parts = [p.strip() for p in out.split(",") if p.strip()]
    if len(parts) == 1 and len(views) > 1:
        p = Path(parts[0])
        return [str(p.with_name(f"{p.stem}_{v}{p.suffix or '.pt'}")) for v in views]
    if len(parts) != len(views):
        raise ValueError(f"--out: one path, or one per view ({', '.join(views)}) "
                         f"comma-separated, not {out!r}")
    return parts


#: exit codes: the run finished; it was paused (Ctrl+C, a PAUSE file, --minutes); it stopped at
#: the memory budget (resume it with fewer workers); its GPU steps slowed to seconds with the
#: GPU memory near the cap, the head scoring all charges at once (the crawl guard,
#: lcmsdeconv.nn.train.crawling: resume it with --head-chunk); it stopped at the wall-clock
#: limit (--max-hours: resume it to continue)
FINISHED, PAUSED, MEMORY, GPU_CRAWL, TIME_LIMIT = 0, 3, 4, 5, 6


def exit_code(out: Path) -> int:
    """How the run whose checkpoint is ``out`` ended, from the state it left."""
    import torch

    resume = out.with_suffix(".resume.pt")
    if not resume.exists():
        return FINISHED
    reason = torch.load(resume, map_location="cpu", weights_only=False).get("stop_reason")
    return {"paused": PAUSED, "time": PAUSED, "memory": MEMORY,
            "gpu_memory_crawl": GPU_CRAWL, "time_limit": TIME_LIMIT}.get(reason, FINISHED)


def run_exit_code(outs: list) -> int:
    """How a run of one or several views (checkpoints ``outs``) ended: a crawl first (the view
    that crawled continues in chunks), then the memory budget, the wall-clock limit and a
    pause; FINISHED once every view finished."""
    codes = {exit_code(Path(o)) for o in outs}
    for code in (GPU_CRAWL, MEMORY, TIME_LIMIT, PAUSED):
        if code in codes:
            return code
    return FINISHED


if __name__ == "__main__":
    main()

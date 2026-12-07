"""caprun.py TOOL ARGS...: run a capacity tool (recipe4/eval_gpu5/tools: real_env.py, blindspot.py,
synth_env.py; unmodified, read only) against the private src of pre014, with "rule" estimators.

The capacity tools score an estimator's first-choice charge per bin, estimator.predict_grid(...).top1_z:
the network alone, before any decoder rule. A decoder rule cannot change that number. To see what
a rule does to the reading the decoder is given, a model path of the form RULE::PATH.onnx makes an
estimator whose top1_z is the strongest vote that survives the rule on each bin (0 = no vote, which
the tools count as wrong):

  A::   rule A (c_t0_top1_iso; isotope mode): the network's first choice where the comb's isotope
        reader reads nothing or the same charge; else its second choice where that one is allowed
        (p >= 0.05, first choice not z = 1, and the reader reads that charge); else no vote;
  h::   mode h: the reader's charge where it reads one, else the network's first choice;
  iso:: the comb's isotope reader alone (CombPredictor.isotope_charges; 0 where it abstains).

The reader is built as the pipeline builds it (z_max min(charge_range[1], 60), the method's
instrument, orbitrap_iprp_neg_oligo). One network session per model file is shared by its rule
estimators (last prediction cached).

    python -I -B caprun.py .../real_env.py --threads 2 --model GW5=PATH --model "GW5 A=A::PATH" ... --out X RAW...
"""
import hashlib
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

SP = Path("$SP")
SRC = SP / "sw086/pre014/src"
E0 = SP / "sw086/eval_cc41c38"
sys.path[:0] = [str(SRC), str(E0 / "scripts")]
import lcmsdeconv  # noqa: E402

assert str(Path(lcmsdeconv.__file__).resolve()).startswith(str(SRC.resolve()) + "/"), lcmsdeconv.__file__
import validate_oligo_runs  # noqa: E402,F401  (E0's truth table, before the tool adds its own scripts path)
import lcmsdeconv.nn.infer as INF  # noqa: E402
from lcmsdeconv.core.method import Method  # noqa: E402
from lcmsdeconv.deconv.classical import CombPredictor  # noqa: E402

_Real = INF.ChargePredictor
_method = Method.load("orbitrap_iprp_neg_oligo")
_reader = CombPredictor(z_max=min(int(_method.deconvolution.charge_range[1]), 60), instrument=_method.instrument)
_shared: dict = {}
PROB_MIN = float(_method.deconvolution.nn_probability_min)


class _Cached:
    def __init__(self, net):
        self.net, self.key, self.val = net, None, None

    def predict(self, grid, y, sigma):
        a = np.ascontiguousarray(y)
        k = (grid.mz_min, grid.mz_max, grid.step, float(sigma), a.size, hashlib.sha1(a.view(np.uint8)).hexdigest())
        if k != self.key:
            p = self.net.predict_grid(grid, y, sigma)
            ns = max(sigma, 1e-9)
            s = np.clip(np.log10(1.0 + np.clip(np.asarray(y, float), 0, None) / ns), 0.0, 5.0)
            zi, _c = _reader.isotope_charges(grid, s, np.asarray(y) > _reader.min_snr * ns)
            self.key, self.val = k, (p, np.asarray(zi).astype(np.int16))
        return self.val


class RuleEst:
    def __init__(self, cached, rule):
        self.c, self.rule = cached, rule

    def predict_grid(self, grid, y, sigma):
        p, zi = self.c.predict(grid, y, sigma)
        z1, z2, p2 = np.asarray(p.top1_z), np.asarray(p.top2_z), np.asarray(p.top2_p)
        if self.rule == "A":
            ok1 = (zi <= 0) | (zi == z1)
            ok2 = (z1 != 1) & (p2 >= PROB_MIN) & ((zi <= 0) | (zi == z2))
            top = np.where(ok1, z1, np.where(ok2, z2, 0)).astype(np.int16)
        elif self.rule == "h":
            top = np.where(zi > 0, zi, z1).astype(np.int16)
        elif self.rule == "iso":
            top = zi.copy()
        elif self.rule == "base":
            return p
        else:
            raise ValueError(self.rule)
        return SimpleNamespace(top1_z=top)


def factory(path, *a, **kw):
    path = str(path)
    rule = None
    if "::" in path:
        rule, path = path.split("::", 1)
    if path not in _shared:
        kw.setdefault("instrument", _method.instrument)
        _shared[path] = _Cached(_Real(path, *a, **kw))
    return RuleEst(_shared[path], rule or "base")


INF.ChargePredictor = factory
tool = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(tool, run_name="__main__")

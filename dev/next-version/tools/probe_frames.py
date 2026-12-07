import sys
from pathlib import Path
import numpy as np
src = Path(sys.argv[1]); sys.path.insert(0, str(src))
import lcmsdeconv
assert str(Path(lcmsdeconv.__file__).resolve()).startswith(str(src.resolve()) + "/")
from lcmsdeconv.io.thermo import read_thermo_raw
from lcmsdeconv.chem.instrument import estimate_noise_sigma
run = read_thermo_raw(Path(sys.argv[2]))
fr = run.frames()
print(len(fr), "frames; rt", fr[0].rt, fr[-1].rt, "polarity", fr[0].polarity)
for i in (0, len(fr)//2, len(fr)-1):
    f = fr[i]; y = np.asarray(f.intensity, float); mz = np.asarray(f.mz, float)
    print(i, "n", y.size, "is_profile", f.is_profile, "zeros", int((y <= 0).sum()), "min>0", float(y[y > 0].min()),
          "median", float(np.median(y)), "max", float(y.max()), "noise_est", estimate_noise_sigma(y),
          "mz", mz.min(), mz.max(), "median dmz", float(np.median(np.diff(mz))))

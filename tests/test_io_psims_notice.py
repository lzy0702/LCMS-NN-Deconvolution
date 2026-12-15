"""psims' import-time notice that hdf5plugin is missing is not shown by lcmsdeconv's readers.

psims warns on import, where hdf5plugin is not installed, that only GZIP compression is available
for writing mzMLb. lcmsdeconv writes no Blosc-compressed mzMLb, so the notice only cluttered every
run (``--quiet`` included); ``lcmsdeconv.io.quiet_psims`` imports psims once without it. Each
check runs in a fresh interpreter, since the notice is given only on the first import.
"""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import textwrap

import pytest

from .test_io_mzmlb import _scans, _write


def _run(code: str) -> subprocess.CompletedProcess:
    # psims' mzMLb writer may still hold its HDF5 file in this process: no HDF5 file lock there
    env = dict(os.environ, HDF5_USE_FILE_LOCKING="FALSE")
    return subprocess.run([sys.executable, "-W", "always", "-c", textwrap.dedent(code)],
                          capture_output=True, text=True, timeout=300, env=env)


@pytest.mark.parametrize("suffix", [".mzML", ".mzMLb"])
def test_reading_a_run_gives_no_hdf5plugin_notice(tmp_path, suffix):
    path = tmp_path / f"run{suffix}"
    _write(path, _scans(6))
    gc.collect()
    res = _run(f"""
        from lcmsdeconv.io.mzml import read_mzml
        run = read_mzml({str(path)!r})
        print(len(run.spectra))
    """)
    assert res.returncode == 0, res.stderr
    assert int(res.stdout.split()[-1]) > 0
    assert "hdf5plugin" not in res.stderr, res.stderr


def test_other_warnings_are_still_shown():
    res = _run("""
        import warnings
        from lcmsdeconv.io import quiet_psims
        assert quiet_psims() and quiet_psims()
        import psims.mzmlb, pyteomics.mzml  # already imported: no notice
        warnings.warn("another notice")
    """)
    assert res.returncode == 0, res.stderr
    assert "hdf5plugin" not in res.stderr, res.stderr
    assert "another notice" in res.stderr

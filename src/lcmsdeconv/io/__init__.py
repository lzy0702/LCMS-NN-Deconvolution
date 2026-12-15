"""Readers and writers of mzML and mzMLb runs, and the vocabularies they use."""

from __future__ import annotations

import warnings
from functools import cache


@cache
def quiet_psims() -> bool:
    """Import psims (which pyteomics' mzML and mzMLb readers import too) once, without the
    notice it gives on import where hdf5plugin is not installed ("hdf5plugin is missing! Only
    the slower GZIP compression scheme will be available!"): that is about writing mzMLb with
    Blosc compression, which lcmsdeconv does not do, and it would otherwise show on every run,
    ``--quiet`` included. Other warnings are shown as before. Returns whether psims imports."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="hdf5plugin is missing", category=UserWarning)
        try:
            import psims  # noqa: F401
            import psims.mzmlb  # noqa: F401
        except ImportError:
            return False
    return True

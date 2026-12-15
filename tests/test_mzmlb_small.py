"""Small mzMLb files read through a 128 KiB buffer (lcmsdeconv.io.mzmlb).

pyteomics' mzMLb byte stream moves its offset by the bytes asked for, not by those returned. When
the whole mzML document fits in one buffered read and the parser has read past the overshoot
before it goes back to the start, the buffered reader seeks into the wrong place and the parser
fails ("Start tag expected"). Python 3.14 and Pyodide read in 128 KiB blocks (Python 3.13 in
8 KiB ones), so a file with a few dozen scans fails there. ``XML_BUFFER_SIZE`` makes the reader
read as they do, on any Python.
"""

from __future__ import annotations

import h5py
import numpy as np
import pytest

from lcmsdeconv.io import mzmlb
from lcmsdeconv.io.mzml import read_chromatograms, read_mzml

from .test_io_mzmlb import _scans, _write

BLOCK = 128 * 1024  # Python 3.14's and Pyodide's io.DEFAULT_BUFFER_SIZE


def _xml_size(path) -> int:
    with h5py.File(path, "r") as h5:
        return int(h5["mzML"].shape[0])


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """A small Waters-like run (25 scans and 3 lockspray scans) and a larger one (60 scans), each
    as mzMLb and as mzML."""
    d = tmp_path_factory.mktemp("mzmlb_small")
    out = {}
    for name, scans in (("small", _scans(25)), ("large", _scans(60))):
        for suffix in (".mzMLb", ".mzML"):
            p = d / f"{name}{suffix}"
            _write(p, scans)
            out[name + suffix] = p
    return out


def _same_run(a, b) -> None:
    assert [s.scan_id for s in a.spectra] == [s.scan_id for s in b.spectra]
    for x, y in zip(a.spectra, b.spectra):
        assert x.rt == y.rt and x.polarity == y.polarity and x.ms_level == y.ms_level
        np.testing.assert_array_equal(x.mz, y.mz)
        np.testing.assert_array_equal(x.intensity, y.intensity)
    _same_chromatograms(a.chromatograms, b.chromatograms)
    assert a.meta.keys() == b.meta.keys()
    assert a.meta.get("waters_functions") == b.meta.get("waters_functions")
    assert a.meta.get("function") == b.meta.get("function")
    la, lb = a.meta.get("lockspray") or [], b.meta.get("lockspray") or []
    assert len(la) == len(lb)
    for (ta, ma, ia), (tb, mb, ib) in zip(la, lb):
        assert ta == tb
        np.testing.assert_array_equal(ma, mb)
        np.testing.assert_array_equal(ia, ib)


def _same_chromatograms(a: dict, b: dict) -> None:
    assert sorted(a) == sorted(b)
    for k in a:
        assert (a[k].kind, a[k].unit) == (b[k].kind, b[k].unit)
        np.testing.assert_array_equal(a[k].time, b[k].time)
        np.testing.assert_array_equal(a[k].intensity, b[k].intensity)


def test_the_cases_are_on_either_side_of_one_block(files):
    # the failing range: the document fits in one block, and is long enough for the parser to
    # have read past the overshoot when it goes back
    assert BLOCK // 3 < _xml_size(files["small.mzMLb"]) < BLOCK
    assert _xml_size(files["large.mzMLb"]) > BLOCK


def test_a_small_file_reads_through_a_128_kib_buffer(files, monkeypatch):
    monkeypatch.setattr(mzmlb, "XML_BUFFER_SIZE", BLOCK)
    run = read_mzml(files["small.mzMLb"])
    assert len(run.spectra) == 25 and run.meta["function"] == 1 and len(run.meta["lockspray"]) == 3
    _same_run(run, read_mzml(files["small.mzML"]))
    _same_chromatograms(read_chromatograms(files["small.mzMLb"]),
                        read_chromatograms(files["small.mzML"]))


def test_pyteomics_own_stream_fails_on_it(files, monkeypatch):
    """The case meets the fault: read through pyteomics' own stream, the 128 KiB buffer
    misreads the small file (so the test above fails without the repair)."""
    if not mzmlb.pyteomics_stream_overshoots():
        pytest.skip("this pyteomics moves its stream by the bytes it returned")
    from pyteomics.mzmlb import HDF5ByteBuffer

    monkeypatch.setattr(mzmlb, "stream_class", lambda: HDF5ByteBuffer)
    monkeypatch.setattr(mzmlb, "XML_BUFFER_SIZE", BLOCK)
    with pytest.raises(Exception, match="Start tag expected|no element found"):
        read_mzml(files["small.mzMLb"])


@pytest.mark.parametrize("size", [None, 4096, 8192, 65536, BLOCK, 1 << 20])
@pytest.mark.parametrize("name", ["small", "large"])
def test_every_buffer_size_reads_the_same(files, monkeypatch, name, size):
    monkeypatch.setattr(mzmlb, "XML_BUFFER_SIZE", size)
    _same_run(read_mzml(files[f"{name}.mzMLb"]), read_mzml(files[f"{name}.mzML"]))


def test_a_large_file_reads_as_pyteomics_own_stream_reads_it(files, monkeypatch):
    """Where pyteomics' stream reads correctly (a document longer than a buffer, at Python's own
    buffer size), the repaired stream reads the same."""
    from pyteomics.mzmlb import HDF5ByteBuffer

    repaired = read_mzml(files["large.mzMLb"])
    monkeypatch.setattr(mzmlb, "stream_class", lambda: HDF5ByteBuffer)
    own = read_mzml(files["large.mzMLb"])
    _same_run(repaired, own)


def test_the_stream_stays_where_it_read_to():
    stream = mzmlb.stream_class()(np.frombuffer(b"0123456789abcdef", dtype=np.uint8))
    assert stream.read(64) == b"0123456789abcdef" and stream.tell() == 16
    stream.seek(4)
    assert stream.read(3) == b"456" and stream.tell() == 7
    assert stream.read() == b"789abcdef" and stream.tell() == 16
    assert stream.read(8) == b"" and stream.tell() == 16


def test_reader_fixes_name_the_stream_repair_while_pyteomics_needs_it():
    import json

    from pyteomics.mzmlb import HDF5ByteBuffer, MzMLb

    from lcmsdeconv.web import worker_entry

    own_read = HDF5ByteBuffer._read
    expected = [mzmlb.STREAM_FIX] if mzmlb.pyteomics_stream_overshoots() else []
    assert mzmlb.reader_fixes() == expected
    assert worker_entry.reader_fixes() == expected
    assert worker_entry.boot(json.dumps({"speedups": False}))["reader_fixes"] == expected
    # pyteomics itself is left as it is: the repair is a subclass lcmsdeconv opens files with
    assert HDF5ByteBuffer._read is own_read
    assert issubclass(mzmlb.stream_class(), HDF5ByteBuffer)
    assert issubclass(mzmlb.reader_class(), MzMLb)

"""pyteomics' mzMLb reader as lcmsdeconv opens it, with two repairs.

An mzMLb file is an HDF5 file holding an mzML document (the byte dataset ``mzML``), its data
arrays and the byte offsets of its spectra and chromatograms. pyteomics reads the document
through ``HDF5ByteBuffer``, a raw byte stream over the dataset, wrapped in an
``io.BufferedReader``. :func:`reader_class` gives pyteomics' ``MzMLb`` with:

- **a stream that moves by the bytes it returned.** pyteomics' ``HDF5ByteBuffer._read`` moves
  its offset by the number of bytes asked for, also when the document ends sooner. The buffered
  reader takes the raw stream's ``tell()`` as true, so once a buffered read runs past the end
  of the document its idea of where its buffer starts is off by the overshoot, and a parser sent
  back to the start reads from the middle of the document ("Start tag expected, '<' not
  found"). It shows when the whole document fits in one buffer and the parser had read past the
  overshoot before it went back: an mzML document between about a third of a buffer and one
  buffer long. Python's buffer is 8 KiB up to Python 3.13 and 128 KiB from Python 3.14 (and in
  Pyodide, where the browser version runs), so a small mzMLb file (a few dozen scans, under
  128 KiB of XML) fails to open there. :func:`stream_class` moves the offset by the bytes read;
  nothing else of pyteomics' stream changes, and a document that reads correctly reads the same.
- **offset indexes that may be missing.** A file written without chromatograms may hold no
  chromatogram index, and pyteomics 5 then fails with a KeyError on the dataset's name before
  any scan is read. lcmsdeconv reads the spectra in file order and the chromatograms by
  searching the document, so neither needs its index: a list whose index is absent or
  incomplete simply has no entries in it.

Both are subclasses used only where lcmsdeconv opens an mzMLb file
(:func:`lcmsdeconv.io.mzml.read_mzml` and :func:`lcmsdeconv.io.mzml.read_chromatograms`);
pyteomics itself is not changed. :func:`reader_fixes` names the repairs that change what
pyteomics' own reader would do (the browser's Python worker reports them at start-up).
"""

from __future__ import annotations

import io
from functools import cache
from pathlib import Path

import numpy as np

from . import quiet_psims

#: the size of the buffer the mzML document is read through; None: Python's own
#: (``io.DEFAULT_BUFFER_SIZE``: 8 KiB up to Python 3.13, 128 KiB from 3.14 and in Pyodide)
XML_BUFFER_SIZE: int | None = None

#: the name :func:`reader_fixes` gives the stream repair
STREAM_FIX = "HDF5ByteBuffer._read"


@cache
def stream_class():
    """pyteomics' ``HDF5ByteBuffer`` whose reads move the offset by the bytes they return."""
    quiet_psims()
    from pyteomics.mzmlb import HDF5ByteBuffer

    class XMLByteStream(HDF5ByteBuffer):
        """The mzML document of an mzMLb file as a raw byte stream; ``tell()`` is where the
        next read starts, also after a read that met the end of the document."""

        def _read(self, n=-1):
            if n is None or n < 0:
                n = self.size + 1
            data = bytearray(np.array(self.buffer[self.offset:self.offset + n]))
            self.offset += len(data)
            return data

    return XMLByteStream


@cache
def reader_class():
    """pyteomics' ``MzMLb`` reading its document through :func:`stream_class` (buffered by
    :data:`XML_BUFFER_SIZE`) and tolerating a missing offset index (see the module text)."""
    quiet_psims()
    from pyteomics.auxiliary.file_helpers import HierarchicalOffsetIndex
    from pyteomics.mzmlb import MzMLb

    class MzMLbReader(MzMLb):
        def _make_mzml_parser(self, kwargs):
            # MzMLb.__init__ wraps pyteomics' own stream; the parser reads this one instead
            raw = stream_class()(self.handle["mzML"])
            self._xml_buffer = io.BufferedReader(raw, XML_BUFFER_SIZE or io.DEFAULT_BUFFER_SIZE)
            super()._make_mzml_parser(kwargs)

        def build_byte_index(self):
            index = HierarchicalOffsetIndex()
            for label in ("spectrum", "chromatogram"):
                sub = index[label]
                ids = self.handle.get(f"mzML_{label}Index_idRef")
                offsets = self.handle.get(f"mzML_{label}Index")
                if ids is None or offsets is None:
                    continue
                names = bytearray(np.array(ids)).split(b"\x00")
                for name, offset in zip(names, offsets[:-1]):
                    sub[name.decode("utf8")] = offset
            return index

    return MzMLbReader


def open_reader(path: str | Path, **kwargs):
    """The reader of the mzMLb file ``path`` (:func:`reader_class`); ``kwargs`` go to pyteomics'
    ``MzMLb`` (and on to its mzML parser)."""
    return reader_class()(str(path), **kwargs)


def pyteomics_stream_overshoots() -> bool | None:
    """Whether pyteomics' own ``HDF5ByteBuffer`` moves its offset past the bytes a read returned
    (the fault :func:`stream_class` repairs), tried on a 16-byte array; None without pyteomics."""
    try:
        quiet_psims()
        from pyteomics.mzmlb import HDF5ByteBuffer
    except Exception:  # noqa: BLE001 - no mzMLb support at all
        return None
    try:
        stream = HDF5ByteBuffer(np.frombuffer(b"0123456789abcdef", dtype=np.uint8))
        data = stream.read(64)
        return stream.tell() != len(data)
    except Exception:  # noqa: BLE001 - a stream that cannot be tried this way is left alone
        return None


def reader_fixes() -> list[str]:
    """The repairs of :func:`reader_class` that change what pyteomics' own reader does with the
    installed pyteomics: ``["HDF5ByteBuffer._read"]`` while its stream overshoots, else none."""
    return [STREAM_FIX] if pyteomics_stream_overshoots() else []

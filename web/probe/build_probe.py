"""Build the browser environment probe folder (web/probe/dist by default).

The folder opens from file:// (double-click index.html) and from a local or intranet server that
sends the cross-origin isolation headers. Every binary asset is packed into classic <script>
chunks (gzip + base64) that call a global loader, so nothing is fetched at run time:

    LCMS_ASSET("<build id>", "<asset id>", <part>, <parts>, <gz 0|1>, "<base64>");

assets/manifest.js lists the build ID and, per asset, the SHA-256 of the stored and of the raw
bytes and of each part's stored bytes; the page checks them with crypto.subtle and names the part
file that is damaged. Deterministic filler chunks bring the total chunk
load to about 25 MB, the ORT files and the test model included.

onnxruntime-web comes from the npm registry tarball (checked against the registry's
dist.integrity and the value pinned below) or from a local copy of its dist/ folder
(--ort-dist). Either way each file must match its pinned SHA-256.

Run with the project's interpreter in isolated mode:

    .venv/bin/python -I web/probe/build_probe.py [--out DIR] [--ort-dist DIR] [--cache DIR]
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PROBE_VERSION = "1.0.0"

ORT_VERSION = "1.31.1"
NPM_METADATA_URL = f"https://registry.npmjs.org/onnxruntime-web/{ORT_VERSION}"
NPM_TARBALL_URL = f"https://registry.npmjs.org/onnxruntime-web/-/onnxruntime-web-{ORT_VERSION}.tgz"
NPM_INTEGRITY = ("sha512-5GeH+bWQ+HxM10z7erGlsWqryrwMbSvm/1tkIsKTT48g0fI19VXVVC435t4t7VsPdSQe"
                 "S7NmuZPXrQ73k82URw==")
NPM_MAX_BYTES = 200 * 1024 * 1024
ORT_FILES = {
    "ort.wasm.min.mjs": "c21d9c326d453a4a61398270c804d5979e118540597cb0c07f7b3d64e6098234",
    "ort-wasm-simd-threaded.mjs": "30ed0b5cd1182ede931fea448afb567d4dc705ec957af09f108a2be5f770dac3",
    "ort-wasm-simd-threaded.wasm": "4b884c203b0fa48d057be3332c65513ff85aa3c5bddd6946acc0fab7ecda001d",
}

# the in-repository proof model: input "features" [batch, 4, length] with a dynamic length axis.
# The probe runs it at 131072 grid points, the window the full-size window network reads in one
# call (gpu_training/README.md), so one call takes long enough (about 0.75 s single threaded on a
# 4-vCPU test machine) for the thread-scaling numbers to show more than thread-pool overhead.
MODEL_PATH = REPO / "src" / "lcmsdeconv" / "models" / "charge_unet_proof.onnx"
MODEL_INPUT = {"name": "features", "shape": [1, 4, 131072]}
MODEL_OUTPUTS = ["charge_logits", "apex_logit"]

TARGET_TOTAL_BYTES = 25 * 1024 * 1024
PART_BYTES = 4 * 1024 * 1024
FILLER_SEED = b"lcmsdeconv-probe-filler-v1"
BUILD_ID_LEN = 12

# source files copied into the folder: name -> (text conversion for Windows tools)
PAGE_FILES = ("index.html", "probe.js")
WINDOWS_TEXT_FILES = ("README.txt", "serve.ps1")
KNOWN_OUTPUT = {"index.html", "probe.js", "README.txt", "serve.ps1", "THIRD_PARTY.txt", "assets"}

THIRD_PARTY = """\
onnxruntime-web {version} (files ort.wasm.min.mjs, ort-wasm-simd-threaded.mjs,
ort-wasm-simd-threaded.wasm, packed in assets/ort-*.js)

MIT License

Copyright (c) Microsoft Corporation.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(msg: str) -> None:
    print(f"build_probe: {msg}", file=sys.stderr)
    raise SystemExit(2)


# ------------------------------------------------------------------ onnxruntime-web
def _http_get(url: str, limit: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "lcmsdeconv-probe-build"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        fail(f"{url}: response larger than {limit} bytes")
    return data


def _npm_integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def ort_from_npm(cache: Path | None) -> dict[str, bytes]:
    """Download the npm tarball, check it, and read the needed files from it in memory."""
    meta = json.loads(_http_get(NPM_METADATA_URL, 16 * 1024 * 1024))
    dist = meta.get("dist", {})
    if dist.get("integrity") != NPM_INTEGRITY:
        fail(f"registry integrity {dist.get('integrity')!r} differs from the pinned value")
    if dist.get("tarball") != NPM_TARBALL_URL:
        fail(f"registry tarball URL {dist.get('tarball')!r} is not the expected one")
    tgz = None
    cached = cache / f"onnxruntime-web-{ORT_VERSION}.tgz" if cache else None
    if cached is not None and cached.is_file():
        data = cached.read_bytes()
        if _npm_integrity(data) == NPM_INTEGRITY:
            tgz = data
    if tgz is None:
        tgz = _http_get(NPM_TARBALL_URL, NPM_MAX_BYTES)
        if _npm_integrity(tgz) != NPM_INTEGRITY:
            fail("downloaded tarball does not match the pinned sha512 integrity")
        if cached is not None:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(tgz)
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tf:
        for name in ORT_FILES:
            try:
                member = tf.getmember(f"package/dist/{name}")
            except KeyError:
                fail(f"package/dist/{name} missing from the tarball")
            if not member.isreg():
                fail(f"package/dist/{name} is not a regular file")
            fh = tf.extractfile(member)
            if fh is None:
                fail(f"cannot read package/dist/{name}")
            out[name] = fh.read()
    return out


def ort_from_dir(path: Path) -> dict[str, bytes]:
    out = {}
    for name in ORT_FILES:
        f = path / name
        if not f.is_file():
            fail(f"{f} not found (--ort-dist must be onnxruntime-web's dist/ folder)")
        out[name] = f.read_bytes()
    return out


def check_ort(files: dict[str, bytes]) -> None:
    for name, want in ORT_FILES.items():
        got = sha256(files[name])
        if got != want:
            fail(f"{name}: SHA-256 {got} differs from the pinned {want}")


# ------------------------------------------------------------------ packing
def filler_bytes(n: int) -> bytes:
    """Deterministic incompressible bytes, as large wheels or packed archives would be."""
    return hashlib.shake_256(FILLER_SEED).digest(n)


def chunk_text(build: str, asset_id: str, part: int, parts: int, gz: bool, data: bytes) -> bytes:
    b64 = base64.b64encode(data).decode("ascii")
    return (f'LCMS_ASSET("{build}","{asset_id}",{part},{parts},{1 if gz else 0},"{b64}");\n'
            ).encode("ascii")


def split(data: bytes) -> list[bytes]:
    return [data[i:i + PART_BYTES] for i in range(0, len(data), PART_BYTES)] or [b""]


def chunk_size(asset_id: str, stored: bytes) -> int:
    parts = split(stored)
    return sum(len(chunk_text("x" * BUILD_ID_LEN, asset_id, i, len(parts), True, p))
               for i, p in enumerate(parts))


def filler_size_for(budget: int) -> int:
    """Raw filler length whose chunk files come to about ``budget`` bytes."""
    if budget <= 0:
        return 0
    n = budget * 3 // 4
    for _ in range(8):  # the chunk wrappers make the size slightly non-linear
        over = chunk_size("filler", b"\0" * n) - budget
        if abs(over) < 64:
            break
        n -= over * 3 // 4
    return max(n, 0)


def to_windows_text(data: bytes) -> bytes:
    """UTF-8 with BOM and CRLF line ends: Windows PowerShell 5.1 reads a script without a BOM
    in the ANSI code page, and older Notepad shows LF-only text on one line."""
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\n", "\r\n")
    return b"\xef\xbb\xbf" + text.encode("utf-8")


def prepare_out(out: Path) -> None:
    if out.exists():
        if not out.is_dir():
            fail(f"{out} exists and is not a folder")
        names = {p.name for p in out.iterdir()}
        unknown = names - KNOWN_OUTPUT
        if unknown:
            fail(f"{out} holds files this script did not write ({', '.join(sorted(unknown))}); "
                 "choose an empty or new folder")
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)


def build(out: Path, ort_files: dict[str, bytes], total_bytes: int) -> dict:
    model = MODEL_PATH.read_bytes()
    raw_assets = [
        ("ort-mjs", "ort.wasm.min.mjs", ort_files["ort.wasm.min.mjs"], True),
        ("ort-glue", "ort-wasm-simd-threaded.mjs", ort_files["ort-wasm-simd-threaded.mjs"], True),
        ("ort-wasm", "ort-wasm-simd-threaded.wasm", ort_files["ort-wasm-simd-threaded.wasm"], True),
        ("model", "model.onnx", model, True),
    ]
    stored = [(aid, key, raw, gzip.compress(raw, compresslevel=9, mtime=0) if gz else raw, gz)
              for aid, key, raw, gz in raw_assets]
    fixed = sum(chunk_size(aid, st) for aid, _key, _raw, st, _gz in stored)
    filler = filler_bytes(filler_size_for(total_bytes - fixed))
    stored.append(("filler", "filler.bin", filler, filler, False))

    sources = {name: (HERE / name).read_bytes() for name in PAGE_FILES + WINDOWS_TEXT_FILES}
    h = hashlib.sha256(f"lcms-probe {PROBE_VERSION} ort {ORT_VERSION}\n".encode())
    for aid, key, raw, _st, gz in stored:
        h.update(f"{aid} {key} {sha256(raw)} {int(gz)}\n".encode())
    for name in sorted(sources):
        h.update(f"{name} {sha256(sources[name])}\n".encode())
    build_id = h.hexdigest()[:BUILD_ID_LEN]

    prepare_out(out)
    assets = {}
    files_total = 0
    for aid, key, raw, st, gz in stored:
        parts = split(st)
        files = []
        for i, p in enumerate(parts):
            rel = f"assets/{aid}-{i:02d}.js"
            text = chunk_text(build_id, aid, i, len(parts), gz, p)
            (out / rel).write_bytes(text)
            files.append({"file": rel, "bytes": len(text), "sha256": sha256(p)})
            files_total += len(text)
        assets[aid] = {"key": key, "gz": gz, "size": len(raw), "sha256": sha256(raw),
                       "stored_size": len(st), "stored_sha256": sha256(st), "parts": files}
    manifest = {
        "schema": 1,
        "build": build_id,
        "version": PROBE_VERSION,
        "ort_version": ORT_VERSION,
        "model": {"asset": "model", "name": MODEL_PATH.name, "sha256": sha256(model),
                  "input": MODEL_INPUT, "outputs": MODEL_OUTPUTS},
        "chunk_bytes_total": files_total,
        "assets": assets,
    }
    (out / "assets" / "manifest.js").write_bytes(
        ("window.LCMS_PROBE_MANIFEST = " + json.dumps(manifest, sort_keys=True, indent=1)
         + ";\n").encode("ascii"))
    for name in PAGE_FILES:
        (out / name).write_bytes(sources[name])
    for name in WINDOWS_TEXT_FILES:
        (out / name).write_bytes(to_windows_text(sources[name]))
    (out / "THIRD_PARTY.txt").write_bytes(to_windows_text(
        THIRD_PARTY.format(version=ORT_VERSION).encode("utf-8")))
    return manifest


def folder_size(path: Path) -> tuple[int, int]:
    files = [p for p in path.rglob("*") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=HERE / "dist",
                    help="output folder (default: web/probe/dist); replaced if it is a probe build")
    ap.add_argument("--ort-dist", type=Path, default=None,
                    help="local copy of onnxruntime-web's dist/ folder instead of the npm download")
    ap.add_argument("--cache", type=Path, default=None,
                    help="folder to keep the downloaded npm tarball in (default: memory only)")
    ap.add_argument("--total-mb", type=float, default=TARGET_TOTAL_BYTES / 2**20,
                    help="total size of the packed chunks in MiB (default 25)")
    args = ap.parse_args(argv)

    ort_files = ort_from_dir(args.ort_dist) if args.ort_dist else ort_from_npm(args.cache)
    check_ort(ort_files)
    out = args.out.resolve()
    manifest = build(out, ort_files, int(args.total_mb * 2**20))
    n, size = folder_size(out)
    print(f"build {manifest['build']}  ->  {out}")
    print(f"chunks: {manifest['chunk_bytes_total'] / 1e6:.2f} MB in "
          f"{sum(len(a['parts']) for a in manifest['assets'].values())} files")
    print(f"folder: {n} files, {size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

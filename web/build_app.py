"""Build the offline browser version of lcmsdeconv (web/app/dist by default).

The folder opens from file:// (double-click index.html). Every binary piece (the Pyodide core,
the Python wheels, lcmsdeconv itself, the CJK font and the worker sources) is packed into classic
<script> chunks that call a global loader, so nothing is fetched at run time:

    LCMS_ASSET("<build id>", "<asset id>", <part>, <parts>, <gz 0|1>, "<base64>");

assets/manifest.js lists the build ID, the boot plan (which assets start Python, which packages
and wheels to install) and, per asset, the SHA-256 of the raw bytes, of the stored bytes and of
each part; src/boot.js checks every part with crypto.subtle before anything runs.

Inputs (nothing is downloaded except a missing pinned PyPI wheel, and only with --download):

* the Pyodide 314.0.8 npm package folder (--pyodide), checked against web/app/wheels.json;
* folders holding Pyodide's own wheels and the pinned PyPI wheels (--wheels, repeatable),
  checked against the pinned pyodide-lock.json and wheels.json;
* the working tree's src/lcmsdeconv, packed as a pure-Python wheel without the network models;
* web/app/src, web/app/vendor, web/app/docs and docs/isotope_offset_guards.zh.md;
* optionally, for the charge networks: the onnxruntime-web 1.31.1 npm package folder (--ort) and
  a folder holding the v6 networks with their sidecar JSON (--networks), both checked against
  wheels.json; the licence texts of onnxruntime come from web/app/third_party/onnxruntime-web.
  Without them the page reads charges with the comb only.

The View worker's packed source is heatmap_core.js, tic_core.js and spectrum_core.js followed by
viewworker.js (the worker answers 2D-map, TIC and zoomed-spectrum queries with them); they stay
in src/ for the page as well. The Python worker's is net_core.js (the two likeliest charges of a
network's output) followed by pyworker.js.
Every link between documentation pages must name a page and heading that exist; a relative link
that is not a page (a file of the source tree, shown as plain text) must name a file that exists,
and an image (embedded as a data: URL) must be there; the build lists those that are not.

Run with the project's interpreter in isolated mode:

    .venv/bin/python -I web/build_app.py --pyodide DIR --wheels DIR [--wheels DIR ...]
        [--cache DIR --download] [--font FILE | --no-font] [--ort DIR --networks DIR] [--out DIR]

The output is deterministic: the same inputs give the same bytes.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
APP = HERE / "app"
SRC = REPO / "src" / "lcmsdeconv"
PINS = APP / "wheels.json"
PROBE = HERE / "probe"

PART_BYTES = 4 * 1024 * 1024
BUILD_ID_LEN = 12
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
FONT_NAME = "lcms-cjk.ttf"
FONT_CANDIDATES = ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",)
FONT_EPOCH = "315532800"  # 1980-01-01, the font subset's fixed time stamp
WORKER_SOURCES = ("pyworker.js", "viewworker.js")
# scripts packed in front of a worker's own source (classic scripts that set a global)
WORKER_MODULES = {"viewworker.js": ("heatmap_core.js", "tic_core.js", "spectrum_core.js"),
                  "pyworker.js": ("net_core.js",)}
# modules only a worker uses (not copied to the page's src/)
WORKER_ONLY = {"net_core.js"}
ORT_LICENCES = APP / "third_party" / "onnxruntime-web"
PYPI_HOSTS = ("files.pythonhosted.org",)
# files and folders the build writes into the output folder (anything else there stops it)
KNOWN_OUTPUT = {"index.html", "app.css", "src", "vendor", "assets", "docs.js", "serve.ps1",
                "README.txt", "THIRD_PARTY.txt", "BUILD_INFO.json", "_harness.html"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(msg: str) -> None:
    print(f"build_app: {msg}", file=sys.stderr)
    raise SystemExit(2)


def warn(msg: str) -> None:
    print(f"build_app: warning: {msg}", file=sys.stderr)


# ------------------------------------------------------------------ deterministic zips
def write_zip(entries: list[tuple[str, bytes]]) -> bytes:
    """A zip with sorted entries, a fixed date and fixed permissions."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def _record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def wheel_with_record(entries: list[tuple[str, bytes]], dist_info: str) -> bytes:
    """Entries plus a RECORD listing each with its hash and size."""
    entries = [(n, d) for n, d in entries if n != f"{dist_info}/RECORD"]
    lines = [f"{n},{_record_hash(d)},{len(d)}" for n, d in sorted(entries)]
    lines.append(f"{dist_info}/RECORD,,")
    record = ("\n".join(lines) + "\n").encode()
    return write_zip(entries + [(f"{dist_info}/RECORD", record)])


# ------------------------------------------------------------------ inputs
def load_pins() -> dict:
    return json.loads(PINS.read_text(encoding="utf-8"))


def pyodide_core(pdir: Path, pins: dict) -> dict[str, bytes]:
    out = {}
    for name, want in pins["pyodide"]["files"].items():
        f = pdir / name
        if not f.is_file():
            fail(f"{f} not found (--pyodide must be the Pyodide {pins['pyodide']['version']} "
                 "npm package folder)")
        data = f.read_bytes()
        if sha256(data) != want:
            fail(f"{name}: SHA-256 {sha256(data)} differs from the pinned {want}")
        out[name] = data
    return out


def ort_files(odir: Path, pins: dict) -> dict[str, bytes]:
    """onnxruntime-web's ES module (its Emscripten glue bundled) and WebAssembly binary."""
    pin = pins["onnxruntime_web"]
    out = {}
    for name, want in pin["files"].items():
        f = next((c for c in (odir / "dist" / name, odir / name) if c.is_file()), None)
        if f is None:
            fail(f"{odir}/dist/{name} not found (--ort must be the onnxruntime-web "
                 f"{pin['version']} npm package folder)")
        data = f.read_bytes()
        if sha256(data) != want:
            fail(f"{name}: SHA-256 {sha256(data)} differs from the pinned {want}")
        out[name] = data
    for name, want in pin["licence_files"].items():
        f = ORT_LICENCES / name
        if not f.is_file() or sha256(f.read_bytes()) != want:
            fail(f"web/app/third_party/onnxruntime-web/{name} missing or changed")
    return out


def network_files(ndir: Path, pins: dict) -> list[dict]:
    """The pinned charge networks: [{name, onnx: bytes, info: sidecar dict}]."""
    out = []
    for m in pins["networks"]["models"]:
        got = {}
        for ext in ("onnx", "json"):
            f = ndir / f"{m['name']}.{ext}"
            if not f.is_file():
                fail(f"{f} not found (--networks must hold {m['name']}.onnx and .json)")
            data = f.read_bytes()
            if sha256(data) != m[ext]:
                fail(f"{f.name}: SHA-256 {sha256(data)} differs from the pinned {m[ext]}")
            got[ext] = data
        info = json.loads(got["json"])
        if not isinstance(info, dict) or info.get("view") not in ("window", "comb"):
            fail(f"{m['name']}.json: not a charge network's sidecar (no view)")
        out.append({"name": m["name"], "onnx": got["onnx"], "info": info, "sha256": m["onnx"]})
    return out


def find_file(name: str, dirs: list[Path]) -> Path | None:
    for d in dirs:
        f = d / name
        if f.is_file():
            return f
        for sub in sorted(d.glob(f"*/{name}")):  # a folder per download
            if sub.is_file():
                return sub
    return None


def lock_closure(lock: dict, names: list[str]) -> list[str]:
    pk = lock["packages"]
    seen: list[str] = []
    todo = list(names)
    while todo:
        n = todo.pop(0).lower()
        if n in seen:
            continue
        if n not in pk:
            fail(f"package {n} is not in pyodide-lock.json")
        seen.append(n)
        todo.extend(pk[n].get("depends", []))
    return sorted(seen)


def pyodide_wheels(lock: dict, names: list[str], dirs: list[Path]) -> dict[str, bytes]:
    out = {}
    for n in names:
        entry = lock["packages"][n]
        fname = entry["file_name"]
        f = find_file(fname, dirs)
        if f is None:
            fail(f"{fname} not found in the --wheels folders (Pyodide's own wheel for {n}; "
                 "from the Pyodide release, as pinned by its pyodide-lock.json)")
        data = f.read_bytes()
        if sha256(data) != entry["sha256"]:
            fail(f"{fname}: SHA-256 {sha256(data)} differs from pyodide-lock.json's {entry['sha256']}")
        out[fname] = data
    return out


def _download(url: str, dest: Path, limit: int) -> bytes:
    host = url.split("/")[2]
    if not url.startswith("https://") or host not in PYPI_HOSTS:
        fail(f"{url}: only PyPI downloads are allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "lcmsdeconv-web-build"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        fail(f"{url}: larger than {limit} bytes")
    return data


def pypi_wheels(pins: dict, dirs: list[Path], cache: Path | None,
                download: bool) -> dict[str, bytes]:
    out = {}
    for p in pins["pypi"]:
        f = find_file(p["file"], dirs + ([cache] if cache else []))
        data = f.read_bytes() if f else None
        if data is None:
            if not (download and cache):
                fail(f"{p['file']} not found; give its folder with --wheels, or --cache DIR "
                     "--download to fetch it from PyPI")
            d = cache / f"wheels-{p['name']}"
            d.mkdir(parents=True, exist_ok=True)
            data = _download(p["url"], d / p["file"], int(p["size"]) + 1024)
            if sha256(data) != p["sha256"]:
                fail(f"downloaded {p['file']} does not match its pinned SHA-256")
            (d / p["file"]).write_bytes(data)
        if sha256(data) != p["sha256"]:
            fail(f"{p['file']}: SHA-256 {sha256(data)} differs from the pinned {p['sha256']}")
        if p.get("drop"):
            data = slim_wheel(data, p)
        out[p["file"]] = data
    return out


def slim_wheel(data: bytes, pin: dict) -> bytes:
    """The wheel without the listed members (vocabularies lcmsdeconv never reads), with a note
    of what was taken out and a rewritten RECORD."""
    drop = set(pin["drop"])
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    missing = drop - set(names)
    if missing:
        fail(f"{pin['file']}: {sorted(missing)} not in the wheel")
    dist_info = next(n.split("/")[0] for n in names if n.split("/")[0].endswith(".dist-info"))
    entries = [(n, z.read(n)) for n in names if n not in drop and not n.endswith("/")]
    note = ("This wheel is " + pin["file"] + " from PyPI (SHA-256 " + pin["sha256"] + ") with\n"
            "these files removed for the offline lcmsdeconv web page, which does not read them:\n"
            + "".join(f"  {n}\n" for n in sorted(drop)) +
            "Nothing else was changed. The licence (Apache-2.0) and notices are kept.\n")
    entries.append((f"{dist_info}/SLIMMED.txt", note.encode()))
    return wheel_with_record(entries, dist_info)


def lcmsdeconv_version() -> str:
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', (SRC / "__init__.py").read_text(), re.M)
    if not m:
        fail("no __version__ in src/lcmsdeconv/__init__.py")
    return m.group(1)


def lcmsdeconv_wheel() -> tuple[str, bytes]:
    """The working tree's lcmsdeconv as a pure-Python wheel: every file under src/lcmsdeconv
    except caches and the network models (the comb engine needs none)."""
    version = lcmsdeconv_version()
    entries = []
    for f in sorted(SRC.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(SRC.parent).as_posix()
        parts = rel.split("/")
        if "__pycache__" in parts or f.suffix in (".pyc", ".pyo", ".onnx", ".pt"):
            continue
        entries.append((rel, f.read_bytes()))
    dist_info = f"lcmsdeconv-{version}.dist-info"
    meta = (f"Metadata-Version: 2.1\nName: lcmsdeconv\nVersion: {version}\n"
            "Summary: lcmsdeconv packed for the offline web page (no network models)\n"
            "License: MIT AND CC-BY-4.0\n")
    wheel = ("Wheel-Version: 1.0\nGenerator: lcmsdeconv-web-build\nRoot-Is-Purelib: true\n"
             "Tag: py3-none-any\n")
    entries += [(f"{dist_info}/METADATA", meta.encode()), (f"{dist_info}/WHEEL", wheel.encode()),
                (f"{dist_info}/top_level.txt", b"lcmsdeconv\n")]
    lic = REPO / "LICENSE"
    if lic.is_file():
        entries.append((f"{dist_info}/licenses/LICENSE", lic.read_bytes()))
    return f"lcmsdeconv-{version}-py3-none-any.whl", wheel_with_record(entries, dist_info)


def cjk_font(font: Path | None, no_font: bool, work: Path) -> bytes | None:
    """The CJK font for the Word/PDF exports: a subset made by web/tools/font_subset.py when it
    is present, else nothing (the exports then fall back to their own font handling)."""
    if no_font:
        return None
    src = font or next((Path(c) for c in FONT_CANDIDATES if Path(c).is_file()), None)
    if src is None or not src.is_file():
        warn("no CJK font found (--font FILE); the page is built without one")
        return None
    tool = HERE / "tools" / "font_subset.py"
    if not tool.is_file():
        warn("web/tools/font_subset.py not present; the page is built without a CJK font")
        return None
    out = work / FONT_NAME
    cmd = [sys.executable, "-I", str(tool), str(src), str(out)]
    # fontTools stamps head.modified with the current time unless SOURCE_DATE_EPOCH is set; a
    # fixed value keeps the font, and so every chunk and the build id, the same between builds
    env = {**os.environ, "SOURCE_DATE_EPOCH": FONT_EPOCH}
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0 or not out.is_file():
        warn("font_subset.py failed; the page is built without a CJK font:\n"
             + (r.stderr or r.stdout)[-2000:])
        return None
    return out.read_bytes()


# ------------------------------------------------------------------ packing
def asset_id(name: str) -> str:
    fixed = {"pyodide.mjs": "pyodide-mjs", "pyodide.asm.mjs": "pyodide-asm-mjs",
             "pyodide.asm.wasm": "pyodide-asm-wasm", "python_stdlib.zip": "python-stdlib",
             "pyodide-lock.json": "pyodide-lock", FONT_NAME: "font-cjk",
             "pyworker.js": "worker-py", "viewworker.js": "worker-view",
             "ort.wasm.bundle.min.mjs": "ort-mjs", "ort-wasm-simd-threaded.wasm": "ort-wasm"}
    if name in fixed:
        return fixed[name]
    if name.endswith(".whl"):
        return "whl-" + re.sub(r"[^a-z0-9]+", "-", name.split("-")[0].lower()).strip("-")
    if name.endswith(".onnx"):
        return "net-" + re.sub(r"[^a-z0-9]+", "-", name[:-5].lower()).strip("-")
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def stored_form(data: bytes) -> tuple[bytes, bool]:
    """gzip (level 9, no time stamp) where it saves at least 5 %."""
    gz = gzip.compress(data, compresslevel=9, mtime=0)
    return (gz, True) if len(gz) < 0.95 * len(data) else (data, False)


def chunk_text(build: str, aid: str, part: int, parts: int, gz: bool, data: bytes) -> bytes:
    b64 = base64.b64encode(data).decode("ascii")
    return f'LCMS_ASSET("{build}","{aid}",{part},{parts},{1 if gz else 0},"{b64}");\n'.encode()


def split(data: bytes) -> list[bytes]:
    return [data[i:i + PART_BYTES] for i in range(0, len(data), PART_BYTES)] or [b""]


# ------------------------------------------------------------------ Markdown
_INLINE_CODE = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
_EXTERNAL = re.compile(r"^(?:[a-zA-Z][\w+.-]*:|//)")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".svg": "image/svg+xml", ".webp": "image/webp"}
MAX_DOC_IMAGE = 2 * 1024 * 1024
_STRONG = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_EM = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])")
_HEAD_ANCHOR = re.compile(r"\s*\{#([A-Za-z0-9_.:-]+)\}\s*$")


def slug(text: str) -> str:
    s = re.sub(r"<[^>]+>", "", text).strip().lower()
    s = re.sub(r"[^\w一-鿿-]+", "-", s).strip("-")
    return s or "section"


def link_target(url: str, pages: set[str]) -> tuple[str, dict]:
    """(href, data attributes) for a link: doc:page#anchor, page.md#anchor and #anchor are links
    inside the documentation; anything else is shown as given."""
    if url.startswith("doc:"):
        page, _, anchor = url[4:].partition("#")
        return f"#doc:{page}" + (f"#{anchor}" if anchor else ""), {"doc": page, "anchor": anchor}
    m = re.match(r"^([\w.-]+)\.md(?:#(.*))?$", url)
    if m and m.group(1) in pages:
        page, anchor = m.group(1), m.group(2) or ""
        return f"#doc:{page}" + (f"#{anchor}" if anchor else ""), {"doc": page, "anchor": anchor}
    if url.startswith("#"):
        return url, {"anchor": url[1:]}
    return url, {}


def _keep(links: list[str], text: str) -> str:
    links.append(text)
    return f"\x01{len(links) - 1}\x01"


def inline(text: str, pages: set[str]) -> str:
    """Inline Markdown: code, links, strong and emphasis; everything else escaped."""
    codes: list[str] = []

    def keep_code(m: re.Match) -> str:
        codes.append(f"<code>{html.escape(m.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = _INLINE_CODE.sub(keep_code, text)
    links: list[str] = []

    def keep_image(m: re.Match) -> str:
        # build_docs puts the picture in as a data: URL (the page carries no other files)
        alt, url = m.group(1), m.group(2)
        return _keep(links, f'<img class="doc-figure" data-src="{html.escape(url)}" '
                     f'alt="{html.escape(alt)}">')

    def keep_link(m: re.Match) -> str:
        label, url = m.group(1), m.group(2)
        href, data = link_target(url, pages)
        if not data and not _EXTERNAL.match(url):
            # not a documentation page: a file of the source tree, which the offline page does
            # not carry, shown as text (doc_link_problems lists it when the file does not exist)
            return _keep(links, f'<span class="doc-source" data-source="{html.escape(url)}">'
                         f'{inline(label, pages)}</span>')
        attrs = f' href="{html.escape(href)}"'
        for k, v in data.items():
            attrs += f' data-{k}="{html.escape(v)}"'
        if not data and re.match(r"^[a-z]+:", url):
            attrs += ' target="_blank" rel="noopener noreferrer"'
        return _keep(links, f"<a{attrs}>{inline(label, pages)}</a>")

    text = _IMAGE.sub(keep_image, text)
    text = _LINK.sub(keep_link, text)
    text = html.escape(text, quote=False)
    text = _STRONG.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", text)
    text = _EM.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", text)
    text = re.sub(r"\x01(\d+)\x01", lambda m: links[int(m.group(1))], text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)
    text = re.sub(r"  $", "<br>", text)
    return text


def _table_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip().replace("\\|", "|") for c in cells]


def markdown_to_html(md: str, pages: set[str]) -> tuple[str, str, list[dict]]:
    """(title, html, headings) of one Markdown page. Headings take an explicit anchor with a
    trailing {#anchor}, else one made from their text."""
    lines = md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    headings: list[dict] = []
    used: set[str] = set()
    title = ""
    i = 0
    para: list[str] = []

    def flush_para() -> None:
        if para:
            out.append("<p>" + inline(" ".join(s.strip() for s in para), pages) + "</p>")
            para.clear()

    def is_block_start(s: str) -> bool:
        return bool(re.match(r"^(#{1,6}\s|```|~~~|>|\s*([-*+]|\d+[.)])\s|\|)", s)) or \
            bool(re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", s))

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            flush_para()
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            flush_para()
            level = len(m.group(1))
            text = m.group(2)
            am = _HEAD_ANCHOR.search(text)
            anchor = am.group(1) if am else slug(text)
            if am:
                text = text[:am.start()]
            base, k = anchor, 2
            while anchor in used:
                anchor = f"{base}-{k}"
                k += 1
            used.add(anchor)
            if level == 1 and not title:
                title = re.sub(r"[`*_]", "", text).strip()
            headings.append({"id": anchor, "title": re.sub(r"[`*_]", "", text).strip(),
                             "level": level})
            out.append(f'<h{level} id="{html.escape(anchor)}">{inline(text, pages)}</h{level}>')
            i += 1
            continue
        m = re.match(r"^(```|~~~)\s*([\w+-]*)", line)
        if m:
            flush_para()
            fence = m.group(1)
            lang = m.group(2)
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith(fence):
                body.append(lines[i])
                i += 1
            i += 1
            cls = f' class="lang-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>" + html.escape("\n".join(body), quote=False)
                       + "</code></pre>")
            continue
        if re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", line):
            flush_para()
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            flush_para()
            head = _table_row(line)
            aligns = []
            for c in _table_row(lines[i + 1]):
                c = c.strip()
                aligns.append("center" if c.startswith(":") and c.endswith(":") else
                              "right" if c.endswith(":") else "left" if c.startswith(":") else "")
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_table_row(lines[i]))
                i += 1

            def cell(tag: str, text: str, k: int, aligns: list[str] = aligns) -> str:
                a = aligns[k] if k < len(aligns) else ""
                st = f' style="text-align:{a}"' if a else ""
                return f"<{tag}{st}>{inline(text, pages)}</{tag}>"

            t = ["<table>", "<thead><tr>" + "".join(cell("th", c, k) for k, c in enumerate(head))
                 + "</tr></thead>", "<tbody>"]
            for r in rows:
                r = (r + [""] * len(head))[:max(len(head), 1)]
                t.append("<tr>" + "".join(cell("td", c, k) for k, c in enumerate(r)) + "</tr>")
            t.append("</tbody></table>")
            out.append("\n".join(t))
            continue
        if line.startswith(">"):
            flush_para()
            body = []
            while i < len(lines) and lines[i].startswith(">"):
                body.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            _t, inner, inner_heads = markdown_to_html("\n".join(body), pages)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if m:
            flush_para()
            html_list, i = _list(lines, i, pages)
            out.append(html_list)
            continue
        if para and is_block_start(line):
            flush_para()
            continue
        para.append(line)
        i += 1
    flush_para()
    return title, "\n".join(out), headings


def _list(lines: list[str], i: int, pages: set[str]) -> tuple[str, int]:
    """A (possibly nested) list starting at line i."""
    first = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", lines[i])
    indent = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start = int(re.match(r"\d+", first.group(2)).group()) if ordered else 1
    items: list[list[str]] = []
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if m and len(m.group(1)) == indent and m.group(2)[0].isdigit() == ordered:
            items.append([m.group(3)])
            i += 1
            continue
        if m and len(m.group(1)) > indent and items:
            sub, i = _list(lines, i, pages)
            items[-1].append("\x02" + sub)
            continue
        if line.strip() and items and (len(line) - len(line.lstrip())) > indent and not m:
            items[-1].append(line.strip())
            i += 1
            continue
        if not line.strip() and i + 1 < len(lines):
            nxt = lines[i + 1]
            mn = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", nxt)
            if (mn and len(mn.group(1)) >= indent) or \
                    (nxt.strip() and len(nxt) - len(nxt.lstrip()) > indent):
                i += 1
                continue
        break
    tag = "ol" if ordered else "ul"
    attrs = f' start="{start}"' if ordered and start != 1 else ""
    parts = [f"<{tag}{attrs}>"]
    for it in items:
        text = " ".join(x for x in it if not x.startswith("\x02"))
        subs = "".join(x[1:] for x in it if x.startswith("\x02"))
        parts.append(f"<li>{inline(text, pages)}{subs}</li>")
    parts.append(f"</{tag}>")
    return "".join(parts), i


_DOC_LINK = re.compile(r"<a\b([^>]*)>")
_ATTR = re.compile(r'\b(href|data-doc|data-anchor)="([^"]*)"')
_DOC_SOURCE = re.compile(r'<span class="doc-source" data-source="([^"]*)">')
_DOC_IMAGE = re.compile(r'<img class="doc-figure" data-src="([^"]*)"')


def repo_file(url: str, base: Path) -> Path | None:
    """The file of the repository a relative link names (from the folder of the page that has
    it), or None when there is no such file inside the repository."""
    rel = urllib.parse.unquote(re.split(r"[#?]", url, maxsplit=1)[0])
    if not rel:
        return None
    f = (base / rel).resolve()
    try:
        f.relative_to(REPO)
    except ValueError:
        return None
    return f if f.is_file() else None


def embed_images(body: str, base: Path) -> str:
    """The page's pictures as data: URLs (the folder carries no other files); a picture that is
    missing, of another type or too large keeps its data-src and is listed by doc_link_problems."""
    def put(m: re.Match) -> str:
        f = repo_file(html.unescape(m.group(1)), base)
        mime = IMAGE_TYPES.get(f.suffix.lower()) if f else None
        if not mime or f.stat().st_size > MAX_DOC_IMAGE:
            return m.group(0)
        data = base64.b64encode(f.read_bytes()).decode("ascii")
        return f'<img class="doc-figure" src="data:{mime};base64,{data}" style="max-width:100%;height:auto"'
    return _DOC_IMAGE.sub(put, body)


def doc_link_problems(pages: list[dict]) -> list[str]:
    """Links that lead nowhere: an unknown page, a heading the page does not have, a relative
    link that is neither a page nor a file of the repository (those that are files are shown as
    plain text), and a picture that could not be put in."""
    heads = {p["id"]: {h["id"] for h in p["headings"]} for p in pages}
    problems = []
    for p in pages:
        base = (REPO / p["source"]).parent
        for m in _DOC_LINK.finditer(p["html"]):
            a = {k: html.unescape(v) for k, v in _ATTR.findall(m.group(1))}
            href = a.get("href", "")
            if "data-doc" in a:
                page, anchor = a["data-doc"], a.get("data-anchor", "")
                if page not in heads:
                    problems.append(f"{p['source']}: link to unknown page {page!r}")
                elif anchor and anchor not in heads[page]:
                    problems.append(f"{p['source']}: page {page!r} has no heading #{anchor}")
            elif "data-anchor" in a:
                if a["data-anchor"] and a["data-anchor"] not in heads[p["id"]]:
                    problems.append(f"{p['source']}: no heading #{a['data-anchor']} on this page")
            elif not _EXTERNAL.match(href):
                problems.append(f"{p['source']}: link to {href!r}, which is not a documentation page")
        for m in _DOC_SOURCE.finditer(p["html"]):
            url = html.unescape(m.group(1))
            if repo_file(url, base) is None:
                problems.append(f"{p['source']}: link to {url!r}, which is neither a documentation "
                                "page nor a file of the repository")
        for m in _DOC_IMAGE.finditer(p["html"]):
            url = html.unescape(m.group(1))
            problems.append(f"{p['source']}: picture {url!r} not found (or not a PNG, JPEG, GIF, "
                            f"SVG or WebP file of at most {MAX_DOC_IMAGE // (1024 * 1024)} MB)")
    return problems


def worker_source(name: str) -> bytes:
    """A worker's packed source: the scripts it needs, then its own file."""
    parts = []
    for dep in WORKER_MODULES.get(name, ()) + (name,):
        f = APP / "src" / dep
        if not f.is_file():
            fail(f"web/app/src/{dep} missing")
        text = f.read_text(encoding="utf-8")
        parts.append(f"/* ---- {dep} ---- */\n" + text.rstrip("\n") + "\n")
    if len(parts) == 1:
        return (APP / "src" / name).read_bytes()
    return ";\n".join(parts).encode("utf-8")


# Pages taken from the repository's docs/ folder link to files the page does not carry (the
# English original, the change log, development notes): those links are replaced here, by page,
# with what the page does carry. A replacement whose text is no longer in the source is reported.
_USAGE_FINDING_MORE = "（见 [usage.md](usage.md) 中“Finding more of what is there”一节）"
DOC_REWRITES = {
    "isotope_offset_guards": [
        ("[English](isotope_offset_guards.md)\n", ""),
        ("；变更条目见 [changes.md](changes.md)（英文），完整记录见 "
         "[dev/next-version/detection_plan.md](../dev/next-version/detection_plan.md)（英文）。", "。"),
        (_USAGE_FINDING_MORE, "（见[设置：反卷积](settings.md#deconvolution)中的“共享证据”两行）"),
    ],
}


def rewrite_doc(pid: str, text: str) -> str:
    """``text`` of page ``pid`` with its DOC_REWRITES applied (every occurrence of each)."""
    for old, new in DOC_REWRITES.get(pid, ()):
        if old not in text:
            warn(f"documentation page {pid}: text to replace not found: {old[:60]!r}")
            continue
        text = text.replace(old, new)
    return text


def build_docs() -> tuple[bytes, list[dict]]:
    docs = sorted((APP / "docs").glob("*.md")) if (APP / "docs").is_dir() else []
    extra = REPO / "docs" / "isotope_offset_guards.zh.md"
    files = [(p.stem, p) for p in docs]
    if extra.is_file():
        files.append(("isotope_offset_guards", extra))
    if not files:
        warn("no documentation pages in web/app/docs")
    # an index page first, the rest in file-name order
    files.sort(key=lambda t: (t[0] not in ("index", "00-index", "readme"), t[0]))
    ids = {pid for pid, _ in files}
    pages = []
    for pid, p in files:
        text = rewrite_doc(pid, p.read_text(encoding="utf-8-sig"))
        title, body, heads = markdown_to_html(text, ids)
        body = embed_images(body, p.parent)
        pages.append({"id": pid, "title": title or pid, "html": body, "headings": heads,
                      "source": p.relative_to(REPO).as_posix()})
    text = ("window.LCMS_DOCS = " + json.dumps({"pages": pages}, ensure_ascii=False,
                                                 sort_keys=True, indent=0) + ";\n")
    return text.encode("utf-8"), pages


# ------------------------------------------------------------------ text files
def windows_text(text: str) -> bytes:
    """UTF-8 with BOM and CRLF line ends, for Notepad and Windows PowerShell 5.1."""
    t = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return b"\xef\xbb\xbf" + t.encode("utf-8")


README = """\
lcmsdeconv 离线网页版（原型） {version}
==========================================

打开方式
--------
1. 先把收到的压缩包完整解压到一个文件夹（不要在压缩包查看器里直接打开）。
2. 双击文件夹中的 index.html，用 Microsoft Edge 或 Google Chrome 打开
   （建议 137 或更高版本）。不需要安装任何程序，也不需要管理员权限。
3. 页面首次打开时会加载并校验 assets 文件夹中的全部资源（约 {size_mb} MB），
   随后在浏览器内启动 Python 处理引擎，通常需要十几秒到半分钟。

离线与数据安全
--------------
- 全部处理都在本机浏览器内完成，不连接任何网络地址；页面本身封锁了一切外部连接。
- 您选择的数据文件只在本机读取，不会被上传或复制到其他地方。
- 处理结果、审阅文件和报告只在您点击“保存”时写入您选择的位置。

文件夹必须保持完整
------------------
- 请勿删除、改名或移动 assets、src、vendor 等子文件夹及其中的文件。
- 如果页面提示“缺少文件”“文件已损坏”或“混有不同版本的文件”，
  请删除整个文件夹，重新完整解压一次。
- 更新版本时，请用新文件夹整体替换旧文件夹，不要把新旧文件混在一起。

可选：本机服务器方式
--------------------
serve.ps1 可在本机启动一个只供本机访问的小型服务器（见其中的说明）。
一般情况下直接双击 index.html 即可，无需使用。

许可
----
本文件夹包含的第三方软件及其许可见 THIRD_PARTY.txt。

----------------------------------------------------------------------
English summary: unzip the whole folder, then double-click index.html in Edge or Chrome
(137 or later recommended). Everything runs locally in the browser; the page blocks all
outside connections. Keep the folder complete; replace it as a whole to update.
"""


THIRD_PARTY_HEAD = """\
第三方软件及许可 / Third-party software and licences
=====================================================

本文件夹打包了下列软件，均按其各自的许可证再分发。各许可证全文附在本文件后部
（取自各软件包自带的许可文件）；未随软件包提供全文的，给出许可证名称和出处。
This folder redistributes the software below under its own licence. The licence texts shipped
with each package follow the table; where a package ships none, the licence is named with its source.

{table}

lcmsdeconv itself: MIT; the PSI-MS and UO vocabularies it carries (data/cv) are CC BY 4.0.
Pyodide (MPL-2.0): https://github.com/pyodide/pyodide (source of the WebAssembly build).
CPython and its standard library (PSF License 2.0): https://docs.python.org/3/license.html
Libraries compiled into Pyodide's wheels (OpenBLAS, HDF5, libxml2, libxslt, zlib, libjpeg,
libpng, freetype and others) keep their own licences; see the licence texts in each wheel below
and https://github.com/pyodide/pyodide for the build recipes.
"""


def third_party(components: list[dict], wheels: dict[str, bytes], extra: list[tuple[str, str]]
                ) -> bytes:
    rows = [f"  {c['name']:<22} {c['version']:<14} {c['licence']}" for c in components]
    parts = [THIRD_PARTY_HEAD.format(table="\n".join(rows))]
    for fname in sorted(wheels):
        z = zipfile.ZipFile(io.BytesIO(wheels[fname]))
        lic = [n for n in sorted(z.namelist())
               if ".dist-info/" in n and re.search(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$",
                                                    n.split(".dist-info/", 1)[1], re.I)]
        for n in lic:
            text = z.read(n).decode("utf-8", "replace").strip()
            parts.append(f"\n{'=' * 78}\n{fname}: {n.split('/', 1)[1]}\n{'=' * 78}\n{text}\n")
    for title, text in extra:
        parts.append(f"\n{'=' * 78}\n{title}\n{'=' * 78}\n{text.strip()}\n")
    return windows_text("".join(parts))


WQY_LICENCE = """\
WenQuanYi Zen Hei (文泉驿正黑), subset for the Word and PDF exports.
Copyright (C) 2005-2010 WenQuanYi Board of Trustees and contributors.
Licensed under the GNU General Public License version 2 (or later), with the font embedding
exception: "As a special exception, if you create a document which uses this font, and embed this
font or unaltered portions of this font into the document, this font does not by itself cause the
resulting document to be covered by the GNU General Public License." The full GPL text:
https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt ; the font's sources:
http://wenq.org/ (also packaged by Linux distributions as fonts-wqy-zenhei).
"""


# ------------------------------------------------------------------ output
def prepare_out(out: Path) -> None:
    if out.exists():
        if not out.is_dir():
            fail(f"{out} exists and is not a folder")
        unknown = {p.name for p in out.iterdir()} - KNOWN_OUTPUT
        if unknown:
            fail(f"{out} holds files this script did not write ({', '.join(sorted(unknown))}); "
                 "choose an empty or new folder")
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)


def copy_ui(out: Path) -> list[str]:
    """index.html, app.css, src/**/*.js (not the worker sources, which are packed, nor tests),
    vendor/**. Returns the copied paths."""
    src = APP / "src"
    copied = []
    for name in ("index.html", "app.css"):
        f = src / name
        if f.is_file():
            (out / name).write_bytes(f.read_bytes())
            copied.append(name)
        else:
            warn(f"web/app/src/{name} not present yet")
    for f in sorted(src.rglob("*.js")):
        rel = f.relative_to(src)
        if (rel.as_posix() in WORKER_SOURCES or rel.as_posix() in WORKER_ONLY
                or "tests" in rel.parts or f.name.endswith(".spec.js")):
            continue
        dst = out / "src" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes())
        copied.append(f"src/{rel.as_posix()}")
    for f in sorted(src.rglob("*.css")):
        rel = f.relative_to(src)
        if rel.as_posix() == "app.css":
            continue
        dst = out / "src" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes())
        copied.append(f"src/{rel.as_posix()}")
    vendor = APP / "vendor"
    if vendor.is_dir():
        for f in sorted(vendor.rglob("*")):
            if f.is_file():
                dst = out / "vendor" / f.relative_to(vendor)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(f.read_bytes())
                copied.append(f"vendor/{f.relative_to(vendor).as_posix()}")
    else:
        warn("web/app/vendor not present yet (uPlot)")
    return copied


def folder_size(path: Path) -> tuple[int, int]:
    files = [p for p in path.rglob("*") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def build(args: argparse.Namespace) -> dict:
    pins = load_pins()
    core = pyodide_core(args.pyodide, pins)
    lock = json.loads(core["pyodide-lock.json"])
    names = lock_closure(lock, pins["pyodide"]["packages"])
    dirs = [Path(d) for d in args.wheels]
    pyo_whl = pyodide_wheels(lock, names, dirs)
    pypi_whl = pypi_wheels(pins, dirs, args.cache, args.download)
    lcms_name, lcms_whl = lcmsdeconv_wheel()
    if (args.ort is None) != (args.networks is None):
        fail("--ort and --networks go together (onnxruntime-web runs the networks)")
    ort = ort_files(args.ort, pins) if args.ort is not None else None
    nets = network_files(args.networks, pins) if args.networks is not None else []
    if ort is None:
        warn("built without --ort/--networks: the page reads charges with the comb only")
    with tempfile.TemporaryDirectory() as tmp:
        font = cjk_font(args.font, args.no_font, Path(tmp))

    # the lock subset: only the packages packed here
    sub = {"info": lock["info"], "packages": {n: lock["packages"][n] for n in names}}
    lock_sub = json.dumps(sub, sort_keys=True, separators=(",", ":")).encode()

    raw: list[tuple[str, str, bytes]] = []  # (name, kind, bytes)
    raw += [("pyodide.mjs", "core", core["pyodide.mjs"]),
            ("pyodide.asm.mjs", "core", core["pyodide.asm.mjs"]),
            ("pyodide.asm.wasm", "core", core["pyodide.asm.wasm"]),
            ("python_stdlib.zip", "core", core["python_stdlib.zip"]),
            ("pyodide-lock.json", "core", lock_sub)]
    raw += [(n, "pyodide-wheel", pyo_whl[n]) for n in sorted(pyo_whl)]
    order = [p["file"] for p in pins["pypi"]]
    raw += [(n, "wheel", pypi_whl[n]) for n in order]
    raw.append((lcms_name, "wheel", lcms_whl))
    if font is not None:
        raw.append((FONT_NAME, "font", font))
    for w in WORKER_SOURCES:
        raw.append((w, "worker", worker_source(w)))
    if ort is not None:
        raw += [(n, "ort", ort[n]) for n in pins["onnxruntime_web"]["files"]]
        raw += [(n["name"] + ".onnx", "network", n["onnx"]) for n in nets]

    ids = [asset_id(n) for n, _k, _d in raw]
    if len(set(ids)) != len(ids):
        fail(f"asset ids collide: {ids}")

    stored = [(asset_id(n), n, k, d) + stored_form(d) for n, k, d in raw]
    docs_js, pages = build_docs()
    link_problems = doc_link_problems(pages)
    for msg in link_problems:
        warn("documentation " + msg)
    h = hashlib.sha256(b"lcmsdeconv-web 1\n")
    for aid, n, _k, d, _st, gz in stored:
        h.update(f"{aid} {n} {sha256(d)} {int(gz)}\n".encode())
    h.update(sha256(docs_js).encode())
    for p in sorted((APP / "src").rglob("*")):
        if p.is_file():
            h.update(f"{p.relative_to(APP).as_posix()} {sha256(p.read_bytes())}\n".encode())
    build_id = h.hexdigest()[:BUILD_ID_LEN]

    out = args.out.resolve()
    prepare_out(out)
    assets = {}
    total = 0
    for aid, n, kind, d, st, gz in stored:
        parts = split(st)
        files = []
        for i, p in enumerate(parts):
            rel = f"assets/{aid}-{i:02d}.js"
            text = chunk_text(build_id, aid, i, len(parts), gz, p)
            (out / rel).write_bytes(text)
            files.append({"file": rel, "bytes": len(text), "sha256": sha256(p)})
            total += len(text)
        assets[aid] = {"name": n, "kind": kind, "gz": gz, "size": len(d), "sha256": sha256(d),
                       "stored_size": len(st), "stored_sha256": sha256(st), "parts": files}
    version = lcmsdeconv_version()
    manifest = {
        "schema": 1,
        "build": build_id,
        "version": version,
        "pyodide": {"version": pins["pyodide"]["version"], "python": pins["pyodide"]["python"]},
        "boot": {
            "pyodide": {"mjs": "pyodide-mjs", "asm_mjs": "pyodide-asm-mjs",
                        "wasm": "pyodide-asm-wasm", "stdlib": "python-stdlib",
                        "lock": "pyodide-lock"},
            "packages": names,
            "wheels": [asset_id(n) for n in order] + [asset_id(lcms_name)],
            "font": "font-cjk" if font is not None else None,
            "font_path": "/fonts/" + FONT_NAME,
            "workers": {"python": "worker-py", "view": "worker-view"},
            "ort": ({"mjs": "ort-mjs", "wasm": "ort-wasm",
                     "version": pins["onnxruntime_web"]["version"]} if ort is not None else None),
            "networks": [{"name": n["name"], "model": asset_id(n["name"] + ".onnx"),
                          "info": n["info"], "sha256": n["sha256"]} for n in nets],
        },
        "chunk_bytes_total": total,
        "assets": assets,
    }
    (out / "assets" / "manifest.js").write_bytes(
        ("window.LCMS_MANIFEST = " + json.dumps(manifest, sort_keys=True, indent=1) + ";\n")
        .encode("ascii"))
    copied = copy_ui(out)
    (out / "docs.js").write_bytes(docs_js)
    if (PROBE / "serve.ps1").is_file():
        (out / "serve.ps1").write_bytes(windows_text(
            (PROBE / "serve.ps1").read_text(encoding="utf-8-sig")))

    pyo_ver = {n: lock["packages"][n]["version"] for n in names}
    lic_of = {"numpy": "BSD-3-Clause", "scipy": "BSD-3-Clause", "pandas": "BSD-3-Clause",
              "lxml": "BSD-3-Clause", "h5py": "BSD-3-Clause", "pyyaml": "MIT",
              "sqlalchemy": "MIT", "six": "MIT", "click": "BSD-3-Clause", "jinja2": "BSD-3-Clause",
              "markupsafe": "BSD-3-Clause", "matplotlib": "PSF-based (matplotlib licence)",
              "pillow": "MIT-CMU", "kiwisolver": "BSD-3-Clause", "contourpy": "BSD-3-Clause",
              "cycler": "BSD-3-Clause", "pyparsing": "MIT", "fonttools": "MIT",
              "packaging": "Apache-2.0 or BSD-2-Clause", "python-dateutil": "Apache-2.0 and BSD-3-Clause",
              "pytz": "MIT", "pkgconfig": "MIT", "typing-extensions": "PSF-2.0"}
    comps = [{"name": "Pyodide", "version": pins["pyodide"]["version"], "licence": "MPL-2.0"},
             {"name": "CPython", "version": pins["pyodide"]["python"], "licence": "PSF-2.0"}]
    comps += [{"name": n, "version": pyo_ver[n], "licence": lic_of.get(n, "see below")}
              for n in names]
    comps += [{"name": p["name"], "version": p["version"], "licence": p["licence"]}
              for p in pins["pypi"]]
    comps.append({"name": "lcmsdeconv", "version": version, "licence": "MIT; vocabularies CC BY 4.0"})
    for p in pins.get("npm", []):
        comps.append({"name": p["name"], "version": p["version"], "licence": p["licence"]})
    if ort is not None:
        comps.append({"name": "onnxruntime-web", "version": pins["onnxruntime_web"]["version"],
                      "licence": "MIT"})
    if font is not None:
        comps.append({"name": "WenQuanYi Zen Hei", "version": "subset",
                      "licence": "GPL-2.0+ with font embedding exception"})
    extra = []
    for lic in sorted((APP / "vendor").rglob("LICENSE*")) if (APP / "vendor").is_dir() else []:
        extra.append((f"vendor/{lic.relative_to(APP / 'vendor').as_posix()}",
                      lic.read_text(encoding="utf-8", errors="replace")))
    if (REPO / "LICENSE").is_file():
        extra.append(("lcmsdeconv: LICENSE", (REPO / "LICENSE").read_text(encoding="utf-8")))
    if ort is not None:
        src = pins["onnxruntime_web"]["licence_source"].split(" ")[0]
        for name in pins["onnxruntime_web"]["licence_files"]:
            extra.append((f"onnxruntime-web {pins['onnxruntime_web']['version']}: {name} ({src})",
                          (ORT_LICENCES / name).read_text(encoding="utf-8")))
    if font is not None:
        extra.append(("CJK font", WQY_LICENCE))
    all_wheels = dict(pyo_whl)
    all_wheels.update(pypi_whl)
    (out / "THIRD_PARTY.txt").write_bytes(third_party(comps, all_wheels, extra))
    n_files, size = folder_size(out)
    (out / "README.txt").write_bytes(windows_text(README.format(
        version=version, size_mb=round(total / 1e6))))
    info = {"build": build_id, "lcmsdeconv": version, "pyodide": pins["pyodide"]["version"],
            "onnxruntime_web": pins["onnxruntime_web"]["version"] if ort is not None else None,
            "networks": [n["name"] for n in nets],
            "assets": {aid: {"name": a["name"], "sha256": a["sha256"], "size": a["size"]}
                       for aid, a in assets.items()},
            "docs": [p["id"] for p in pages], "doc_link_problems": link_problems,
            "copied": copied}
    (out / "BUILD_INFO.json").write_bytes(
        (json.dumps(info, sort_keys=True, indent=1) + "\n").encode())
    return {"manifest": manifest, "out": out, "stored": stored}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=APP / "dist",
                    help="output folder (default web/app/dist); replaced if it is a build")
    ap.add_argument("--pyodide", type=Path, default=os.environ.get("LCMS_PYODIDE_DIR"),
                    help="the Pyodide npm package folder (or LCMS_PYODIDE_DIR)")
    ap.add_argument("--wheels", action="append", default=[],
                    help="folder holding wheels (repeatable; also LCMS_WHEEL_DIRS, os.pathsep-separated)")
    ap.add_argument("--cache", type=Path, default=None,
                    help="folder for PyPI downloads (a new sub-folder per wheel)")
    ap.add_argument("--download", action="store_true",
                    help="download a missing pinned PyPI wheel into --cache")
    ap.add_argument("--font", type=Path, default=None, help="CJK font to subset")
    ap.add_argument("--no-font", action="store_true", help="build without a CJK font")
    ap.add_argument("--ort", type=Path, default=os.environ.get("LCMS_ORT_DIR"),
                    help="the onnxruntime-web npm package folder (or LCMS_ORT_DIR)")
    ap.add_argument("--networks", type=Path, default=os.environ.get("LCMS_NETWORK_DIR"),
                    help="folder holding the pinned charge networks, .onnx with .json "
                         "(or LCMS_NETWORK_DIR)")
    args = ap.parse_args(argv)
    if args.pyodide is None:
        ap.error("--pyodide is required (the Pyodide npm package folder)")
    env_dirs = os.environ.get("LCMS_WHEEL_DIRS")
    if env_dirs:
        args.wheels += [d for d in env_dirs.split(os.pathsep) if d]
    r = build(args)
    m = r["manifest"]
    out = r["out"]
    print(f"build {m['build']}  ->  {out}")
    width = max(len(a["name"]) for a in m["assets"].values())
    for _aid, a in sorted(m["assets"].items(), key=lambda t: -t[1]["stored_size"]):
        print(f"  {a['name']:<{width}}  raw {a['size'] / 1e6:7.2f} MB  stored "
              f"{a['stored_size'] / 1e6:7.2f} MB{'  gz' if a['gz'] else ''}")
    n_parts = sum(len(a["parts"]) for a in m["assets"].values())
    print(f"chunks: {m['chunk_bytes_total'] / 1e6:.2f} MB in {n_parts} files")
    n, size = folder_size(out)
    print(f"folder: {n} files, {size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

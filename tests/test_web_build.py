"""The browser build's documentation pages and worker packing (web/build_app.py), without
building the folder (that needs the Pyodide files)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

BUILD_APP = Path(__file__).resolve().parents[1] / "web" / "build_app.py"


@pytest.fixture(scope="module")
def ba():
    spec = importlib.util.spec_from_file_location("build_app_under_test", BUILD_APP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def docs(ba):
    return ba.build_docs()


def _page(ba, md: str, ids: set[str], source: str = "web/app/docs/zz.md") -> dict:
    title, body, heads = ba.markdown_to_html(md, ids)
    body = ba.embed_images(body, (ba.REPO / source).parent)
    return {"id": "zz", "title": title, "html": body, "headings": heads, "source": source}


def test_every_page_is_built_and_every_link_resolves(ba, docs):
    data, pages = docs
    ids = [p["id"] for p in pages]
    assert ids[0] == "index"
    for md in sorted((ba.APP / "docs").glob("*.md")):
        assert md.stem in ids
    assert {"heatmap", "tic_exclude", "isotope_offset_guards"} <= set(ids)
    assert ba.doc_link_problems(pages) == []
    assert data.startswith(b"window.LCMS_DOCS = ")


def test_pictures_are_embedded(docs):
    _data, pages = docs
    iso = next(p for p in pages if p["id"] == "isotope_offset_guards")
    assert re.search(r'<img class="doc-figure" src="data:image/png;base64,', iso["html"])
    assert "!<a" not in iso["html"] and "data-src=" not in iso["html"]


def test_links_that_lead_nowhere_are_listed(ba, docs):
    _data, pages = docs
    ids = {p["id"] for p in pages}
    md = ("# T\n\n## Here {#here}\n\n[a](heatmpa.md) [b](settings.md#no-such-heading) [c](doc:nope) "
          "[d](#missing) [e](#here) [f](heatmap.md) [g](../../../src/lcmsdeconv/cli.py) "
          "[h](../../../src/nothing.py) [i](https://example.org/x.md)\n\n![p](figures/none.png)\n")
    page = _page(ba, md, ids)
    problems = ba.doc_link_problems(pages + [page])
    text = "\n".join(problems)
    assert "'heatmpa.md', which is neither a documentation page nor a file" in text
    assert "page 'settings' has no heading #no-such-heading" in text
    assert "unknown page 'nope'" in text
    assert "no heading #missing on this page" in text
    assert "'../../../src/nothing.py'" in text
    assert "picture 'figures/none.png' not found" in text
    assert len(problems) == 6, problems
    # a page link, a file of the repository (as text) and an outside link are fine
    assert 'data-doc="heatmap"' in page["html"]
    assert 'class="doc-source" data-source="../../../src/lcmsdeconv/cli.py"' in page["html"]
    assert 'href="https://example.org/x.md"' in page["html"]


def test_view_worker_carries_the_map_tic_and_spectrum_modules(ba):
    src = ba.worker_source("viewworker.js").decode("utf-8")
    heads = re.findall(r"^/\* ---- (\S+) ---- \*/$", src, flags=re.M)
    assert heads == ["heatmap_core.js", "tic_core.js", "spectrum_core.js", "viewworker.js"]
    py = ba.worker_source("pyworker.js").decode("utf-8")
    assert re.findall(r"^/\* ---- (\S+) ---- \*/$", py, flags=re.M) == ["net_core.js", "pyworker.js"]


def test_network_inputs_are_checked_against_the_pins(ba, tmp_path):
    pins = ba.load_pins()
    names = [m["name"] for m in pins["networks"]["models"]]
    assert names == ["ladder_v6_window", "ladder_v6_comb"]
    assert set(pins["onnxruntime_web"]["files"]) == {"ort.wasm.bundle.min.mjs",
                                                       "ort-wasm-simd-threaded.wasm"}
    for name, want in pins["onnxruntime_web"]["licence_files"].items():
        assert ba.sha256((ba.ORT_LICENCES / name).read_bytes()) == want, name
    with pytest.raises(SystemExit):
        ba.network_files(tmp_path, pins)  # missing
    for n in names:
        (tmp_path / f"{n}.onnx").write_bytes(b"not the network")
        (tmp_path / f"{n}.json").write_text("{}")
    with pytest.raises(SystemExit):
        ba.network_files(tmp_path, pins)  # changed
    with pytest.raises(SystemExit):
        ba.ort_files(tmp_path, pins)
    assert ba.asset_id("ladder_v6_comb.onnx") == "net-ladder-v6-comb"
    assert ba.asset_id("ort-wasm-simd-threaded.wasm") == "ort-wasm"

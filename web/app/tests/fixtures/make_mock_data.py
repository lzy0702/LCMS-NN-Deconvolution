"""Write mock_data.js, the development data of the page's ?mock=1 mode, from two small synthetic
runs processed by ``lcmsdeconv.web.api.Session`` (bundle_<name>.json, runinfo_<name>.json,
viewstore_<name>.json in SAMPLE_DIR).

    python -I web/app/tests/fixtures/make_mock_data.py [SAMPLE_DIR] [--out web/app/tests/fixtures/mock_data.js]

The page tests make the file themselves when it is missing (fixtures/ensure_fixtures.mjs).
Without SAMPLE_DIR the sample files are made in a temporary folder, removed afterwards.
Where SAMPLE_DIR holds no bundle_*.json (or with --remake), the sample files are made first:

    lcmsdeconv synth --preset protein --peaks 3 --minutes 3 --rate 1 --seed 3 --out SAMPLE_DIR/protein
    lcmsdeconv synth --preset oligo   --peaks 3 --minutes 3 --rate 1 --seed 3 --out SAMPLE_DIR/oligo

each opened and processed with the bundled method (rplc_pos_protein, iprp_neg_oligo; no overrides),
as ``lcmsdeconv process run.mzML --method <name>`` does; the view store is taken after processing.
This takes about half a minute. SAMPLE_DIR is any scratch folder outside the repository.
The package is imported from this working tree's src/ (also when another copy is installed), with
at most two threads for numpy and the network. The output is byte-for-byte the same on every run:
the timing fields of the results are left out.

The raw scans are thinned to keep the file small: in each scan the points above a fraction of the
scan's highest point and their direct neighbours are kept, m/z rounded to 4 decimals, intensity
to whole counts. The bundled methods and their settings rows come from the package (the settings
registry where it exists, else a short list of the common switches made here). docs_fixture.js
holds the documentation as web/build_app.py builds it (a small stand-in where it cannot be built);
--no-docs leaves it as it is.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
THREADS = "2"
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_k, THREADS)
if (REPO / "src" / "lcmsdeconv").is_dir() and str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))   # this working tree's package, not another installed one
# the synthetic runs are made by the package's command line, in a child process of this Python
SYNTH_CODE = ("import sys; sys.path.insert(0, {src!r}); from lcmsdeconv.cli import main; main()"
              .format(src=str(REPO / "src")))

# the synthetic runs of the development data: (name, synth preset, bundled method)
SAMPLES = (("protein", "protein", "rplc_pos_protein"), ("oligo", "oligo", "iprp_neg_oligo"))
SYNTH_ARGS = ("--peaks", "3", "--minutes", "3", "--rate", "1", "--seed", "3")

# the common switches, for when the package has no settings registry yet
COMMON = [
    ("cli.merge_adduct_forms", "运行开关", "合并加合物形式（--merge-adduct-forms）", "bool",
     "把加合物形式并入其物种后报告含量（全部形式 %）。不选时按方法文件。", None),
    ("cli.split_isobaric_forms", "运行开关", "同质量物种按洗脱曲线拆分", "bool",
     "从加合物形式中拆出洗脱曲线不同的同质量物种。不选时按方法文件。", None),
    ("cli.rt_window", "运行开关", "分析时间窗（--rt-window）", "str",
     "只处理这段保留时间内的数据（分钟）。留空处理整个运行。", "min"),
    ("regions.min_snr", "检测", "区域最低信噪比", "float", "低于此信噪比的色谱区域不处理。", None),
    ("regions.mass_traces", "检测", "由质量迹补充区域", "bool",
     "在 TIC 上没有峰、但有清晰质量迹的位置补充处理区域。", None),
    ("deconvolution.harmonic_comb_test", "检测", "倍频梳检验", "bool",
     "检验一个电荷梳是否只是另一物种的倍频。", None),
    ("deconvolution.targeted_charge_search", "检测", "定向搜索更多电荷态", "bool",
     "从同位素峰确认的电荷态出发，寻找更多电荷态。", None),
    ("deconvolution.isotope_offset_walk", "检测", "同位素偏移游走保护", "bool",
     "防止单同位素峰读错一个或多个同位素。", None),
    ("deconvolution.charge_isotope_check", "判别", "同位素峰电荷检验", "bool",
     "用同位素峰间距检验每个电荷态。只标记，不改变含量。", None),
    ("deconvolution.charge_isotope_ppm", "判别", "同位素峰检验容差", "float",
     "同位素峰位置的容差。", "ppm"),
    ("deconvolution.second_charge_state_flag", "判别", "标记仅一个电荷态的物种", "bool",
     "只有一个电荷态的物种单独列出并标记。", None),
    ("deconvolution.second_charge_state_min_mass", "判别", "仅一个电荷态标记的最低质量", "float",
     "低于此质量的物种不做此标记。", "Da"),
    ("deconvolution.mass_type", "判别", "报告质量类型", "choice",
     "报告平均质量或单同位素质量。", None),
    ("quant.impurity_floor_pct", "定量与积分", "杂质下限", "float",
     "含量低于此值的物种不列入杂质表。", "%"),
    ("quant.uv_purity_scope", "定量与积分", "UV 纯度范围", "choice",
     "UV 纯度计入哪些峰：全部、样品峰或有质谱信号的峰。", None),
    ("instrument.resolution", "仪器", "分辨率", "float", "仪器在参考 m/z 处的分辨率。", None),
    ("deconvolution.mass_range", "仪器", "质量范围", "str", "去卷积搜索的中性质量范围。", "Da"),
    ("deconvolution.charge_range", "仪器", "电荷范围", "str", "去卷积搜索的电荷态范围。", None),
]
CHOICES = {
    "deconvolution.mass_type": [{"value": "average", "label_zh": "平均质量"},
                                {"value": "mono", "label_zh": "单同位素质量"},
                                {"value": "auto", "label_zh": "自动"}],
    "quant.uv_purity_scope": [{"value": "all", "label_zh": "全部峰"},
                              {"value": "sample", "label_zh": "样品峰"},
                              {"value": "ms", "label_zh": "有质谱信号的峰"}],
}
ADVANCED = {"instrument.resolution", "deconvolution.mass_range", "deconvolution.charge_range"}


def settings_rows(session, yaml_text):
    rows = session.settings(yaml_text)
    try:
        import lcmsdeconv.settings_meta  # noqa: F401  (the registry exists: use its rows)
        return rows
    except ImportError:
        pass
    values = {r["key"]: r.get("value") for r in rows}
    defaults = {r["key"]: r.get("default") for r in rows}
    out = []
    for key, group, label, typ, help_zh, unit in COMMON:
        if not key.startswith("cli.") and key not in values:
            continue
        value = values.get(key)
        if key == "cli.merge_adduct_forms":
            value = values.get("quant.merge_adduct_forms", False)
        if key == "cli.split_isobaric_forms":
            value = values.get("linking.split_isobaric_forms", False)
        if key == "cli.rt_window":
            value = values.get("regions.rt_window")
        row = {"key": key, "group_zh": group, "label_zh": label, "help_zh": help_zh, "type": typ,
               "value": value, "default": defaults.get(key, value),
               "doc": "settings#" + key.replace(".", "-").replace("_", "-"),
               "advanced": key in ADVANCED}
        if unit:
            row["unit"] = unit
        if key in CHOICES:
            row["choices"] = CHOICES[key]
        if typ == "float" and key.endswith("_ppm"):
            row["min"] = 0
        out.append(row)
    return out


JUDGEMENT_DOCS = [
    ("CHARGE_NOT_CONFIRMED", "z={z} 未确认：{原因}（占拟合量 {share} %）",
     "该电荷态没有通过同位素峰检验。它仍在拟合中，但请在质谱中核对它的同位素峰。"),
    ("NO_SECOND_CHARGE_STATE", "仅有一个电荷态",
     "物种只有一个电荷态，质量没有第二个电荷态佐证，单独列出。"),
    ("ATYPICAL_ENVELOPE", "包络形状不典型", "电荷态包络的形状与预期不同。"),
    ("FORMS_LISTED_COUNTED", "加合物形式单独列出，计入全部形式含量：{forms}",
     "这些加合物形式在表中单独列出，计入本物种的全部形式含量。"),
    ("MASS_TRACE_ONLY", "仅由质量迹发现（TIC 上无峰）；是否计入总量由分析人员决定",
     "在 TIC 上没有峰，只由质量迹发现。请在审阅中决定是否计入总量。"),
    ("RESOLUTION_MISMATCH", "同位素峰宽度与方法的仪器模型不符",
     "运行中的同位素峰比方法设定的分辨率所预期的宽，因此不报告单同位素质量。"),
    ("RUN_WARNING", "运行警告", "处理时给出的警告，原文附后。"),
    ("UNCLASSIFIED", "（未翻译）", "尚无中文说明的软件注释，以英文原文显示。"),
]
ERROR_DOCS = [
    ("E_INPUT", "输入有误", "所选文件或设置不能使用。"),
    ("E_POLARITY", "极性", "扫描没有极性标注，或与方法的极性不符。"),
    ("E_METHOD", "方法文件", "方法文件无法读取或有无效设置。"),
    ("E_READ", "读取失败", "数据文件损坏或格式不受支持。"),
    ("E_MEM", "内存不足", "浏览器内存不够处理这份数据。"),
    ("E_PY", "程序错误", "处理代码出错，请把详细信息发给开发人员。"),
    ("E_CANCELLED", "已取消", "处理被取消。"),
]


def esc(t: str) -> str:
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def built_docs() -> dict | None:
    """The page's documentation as web/build_app.py builds it (web/app/docs/*.md), or None."""
    script = HERE.parents[2] / "build_app.py"
    if not script.is_file():
        return None
    import importlib.util

    spec = importlib.util.spec_from_file_location("lcms_build_app", script)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
        data, _pages = mod.build_docs()
    except Exception as exc:  # the small set below stands in
        print(f"documentation not built ({exc}); writing the small stand-in")
        return None
    text = data.decode("utf-8")
    start = text.index("{")
    return json.loads(text[start:text.rindex("}") + 1])


def docs_fixture(settings: dict) -> dict:
    """A small documentation set for ?mock=1 when the real one cannot be built."""
    guide = ("<h1>快速入门</h1><p>示例说明（开发用）。</p>"
             "<h2 id=\"open\">打开数据</h2><p>在「处理」页选择 mzML 或 mzMLb 文件，可选 UV CSV 和名称别名。</p>"
             "<h2 id=\"process\">处理</h2><p>选择方法，按需修改设置，点击「开始处理」。处理期间请保持本页在前台。</p>"
             "<h2 id=\"review\">审阅</h2><p>在「审阅」页逐个查看物种并给出结论。</p>"
             "<table><thead><tr><th>按键</th><th>作用</th></tr></thead><tbody>"
             "<tr><td>J / K</td><td>下一个 / 上一个</td></tr><tr><td>1 2 3 0</td><td>确认 否决 存疑 清除</td></tr>"
             "<tr><td>N</td><td>加标注</td></tr><tr><td>T</td><td>计入总量</td></tr></tbody></table>"
             "<h2 id=\"export\">报告与导出</h2><p>保存审阅文件，导出最终结果、Excel、Word 和 PDF。"
             "详见 <a href=\"judgements.md#charge-not-confirmed\">判别意见说明</a>。</p>")
    rows = {}
    for rs in settings.values():
        for r in rs:
            if r.get("doc", "").startswith("settings#"):
                rows.setdefault(r["doc"].split("#", 1)[1], r)
    sett = "<h1>设置说明</h1><p>每个处理设置的说明（示例）。</p>" + "".join(
        f"<h2 id=\"{a}\">{esc(r['label_zh'])}</h2><p>{esc(r.get('help_zh') or '')}</p>"
        f"<p><code>{esc(r['key'])}</code></p>" for a, r in rows.items())
    judg = "<h1>判别意见说明</h1><p>软件判别意见的代码、中文与含义（示例）。</p>" + "".join(
        f"<h2 id=\"{c.lower().replace('_', '-')}\">{esc(t)}</h2><p>代码 <code>{c}</code>。{esc(h)}</p>"
        for c, t, h in JUDGEMENT_DOCS)
    trouble = "<h1>故障排除</h1><p>错误代码（示例）。</p>" + "".join(
        f"<h2 id=\"{c.lower()}\">{c}：{esc(t)}</h2><p>{esc(h)}</p>" for c, t, h in ERROR_DOCS)
    return {"pages": [{"id": "guide", "title": "快速入门", "html": guide},
                      {"id": "settings", "title": "设置说明", "html": sett},
                      {"id": "judgements", "title": "判别意见说明", "html": judg},
                      {"id": "troubleshooting", "title": "故障排除", "html": trouble}]}


def thin(vs: dict, frac: float) -> dict:
    rt, off, mz, inten = vs["rt"], vs["off"], vs["mz"], vs["inten"]
    nmz, nin, noff = [], [], [0]
    for i in range(len(rt)):
        a, b = off[i], off[i + 1]
        seg = inten[a:b]
        top = max(seg) if seg else 0.0
        keep = [False] * len(seg)
        for j, y in enumerate(seg):
            if y > top * frac:
                keep[j] = True
                if j:
                    keep[j - 1] = True
                if j + 1 < len(seg):
                    keep[j + 1] = True
        for j, k in enumerate(keep):
            if k:
                nmz.append(round(mz[a + j], 4))
                nin.append(round(seg[j]))
        noff.append(len(nmz))
    chrom = [dict(c, t=[round(x, 5) for x in c["t"]], y=[round(x, 2) for x in c["y"]])
             for c in vs["chrom"]]
    return {"rt": [round(x, 6) for x in rt], "pol": vs["pol"], "off": noff, "mz": nmz,
            "inten": nin, "kind": vs.get("kind"), "source": vs.get("source"), "chrom": chrom,
            "thinned": frac}


def limit_threads() -> None:
    """At most THREADS threads in onnxruntime too (its sessions take no environment variable)."""
    try:
        import onnxruntime as ort
    except ImportError:
        return
    if getattr(ort.InferenceSession, "_fixture_limited", False):
        return
    base = ort.InferenceSession

    class Limited(base):
        _fixture_limited = True

        def __init__(self, path_or_bytes, sess_options=None, *args, **kwargs):
            if sess_options is None:
                sess_options = ort.SessionOptions()
                sess_options.intra_op_num_threads = int(THREADS)
                sess_options.inter_op_num_threads = 1
            super().__init__(path_or_bytes, sess_options, *args, **kwargs)

    ort.InferenceSession = Limited


TIMING_KEYS = ("timing", "timings", "elapsed")


def without_timings(d: dict) -> dict:
    """``d`` without its timing fields (read_s and the like), which change from run to run."""
    return {k: v for k, v in d.items()
            if not (k.endswith("_s") or k.endswith("_ms") or k in TIMING_KEYS)}


def steady_bundle(bundle: dict) -> dict:
    """The bundle without what changes from run to run: its timings, the run's read time and the
    timings block of the results.json text."""
    out = without_timings(bundle)
    out["run"] = without_timings(bundle.get("run") or {})
    files = dict(bundle.get("files") or {})
    text = files.get("results.json")
    if isinstance(text, str) and '"timings"' in text:
        cut = re.sub(r',\s*"timings"\s*:\s*\{[^{}]*\}', "", text)
        try:
            json.loads(cut)
        except ValueError:
            obj = json.loads(text)
            obj.pop("timings", None)
            cut = json.dumps(obj, indent=2, ensure_ascii=False)
        files["results.json"] = cut
        out["files"] = files
    return out


def _plain(value):
    """``value`` with numpy arrays and numbers made plain lists and numbers (for json)."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def make_samples(sample_dir: Path) -> None:
    """Make the two synthetic runs in ``sample_dir`` (``lcmsdeconv synth``), open and process each
    with its bundled method (``Session``) and write bundle_, runinfo_ and viewstore_<name>.json."""
    from lcmsdeconv.web.api import Session

    limit_threads()
    sample_dir.mkdir(parents=True, exist_ok=True)
    session = Session()
    yaml_of = {m["name"]: m["yaml"] for m in session.methods()}
    for name, preset, method in SAMPLES:
        run_dir = sample_dir / name
        mzml = run_dir / "run.mzML"
        if not mzml.is_file():
            subprocess.run([sys.executable, "-I", "-c", SYNTH_CODE,
                            "synth", "--preset", preset, *SYNTH_ARGS, "--out", str(run_dir)],
                           check=True)
        print(f"processing {name} with {method}")
        info = session.open_run(str(mzml))
        bundle = session.process(yaml_of[method])
        vs = session.viewstore()
        store = {"rt": vs["rt"].tolist(), "pol": vs["pol"].tolist(), "off": vs["off"].tolist(),
                 "mz": [round(x, 5) for x in vs["mz"].tolist()],
                 "inten": [round(x, 1) for x in vs["inten"].tolist()],
                 "kind": vs["kind"], "source": vs.get("source"), "chrom": _plain(vs["chrom"])}
        for stem, data in (("bundle", bundle), ("runinfo", info), ("viewstore", store)):
            (sample_dir / f"{stem}_{name}.json").write_text(
                json.dumps(_plain(data), ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sample_dir", type=Path, nargs="?", default=None,
                    help="folder of the sample files; they are made there when it holds none "
                         "(default: a temporary folder)")
    ap.add_argument("--remake", action="store_true",
                    help="make the sample files again even where SAMPLE_DIR holds them")
    ap.add_argument("--out", type=Path, default=HERE / "mock_data.js")
    ap.add_argument("--frac", type=float, default=0.015,
                    help="keep the points above this fraction of each scan's highest point")
    ap.add_argument("--small-docs", action="store_true",
                    help="write the small stand-in documentation instead of the built pages")
    ap.add_argument("--no-docs", action="store_true",
                    help="leave docs_fixture.js as it is")
    args = ap.parse_args(argv)
    if args.sample_dir is None:
        with tempfile.TemporaryDirectory(prefix="lcms-mock-") as tmp:
            args.sample_dir = Path(tmp)
            return write(args)
    return write(args)


def write(args) -> int:
    if args.remake or not any(args.sample_dir.glob("bundle_*.json")):
        make_samples(args.sample_dir)
    runs = {}
    for b in sorted(args.sample_dir.glob("bundle_*.json")):
        name = b.stem[len("bundle_"):]
        ri = args.sample_dir / f"runinfo_{name}.json"
        vs = args.sample_dir / f"viewstore_{name}.json"
        if not (ri.exists() and vs.exists()):
            continue
        bundle = steady_bundle(json.loads(b.read_text(encoding="utf-8")))
        runs[name] = {
            "bundle": bundle,
            "runinfo": without_timings(json.loads(ri.read_text(encoding="utf-8"))),
            "viewstore": thin(json.loads(vs.read_text(encoding="utf-8")), args.frac),
            "method": (bundle.get("method") or {}).get("name"),
        }
    if not runs:
        sys.exit(f"no bundle_*.json with runinfo_ and viewstore_ in {args.sample_dir}")

    from lcmsdeconv.web.api import Session

    session = Session()
    methods = session.methods()
    settings = {m["name"]: settings_rows(session, m["yaml"]) for m in methods}
    data = {"runs": runs, "methods": methods, "settings": settings,
            "versions": {"lcmsdeconv": next(iter(runs.values()))["bundle"]["software"].get("lcmsdeconv", ""),
                         "engine": "开发示例（不运行 Python）"}}
    text = ("/* Development data of the page's ?mock=1 mode: synthetic runs only. Written by\n"
            " * make_mock_data.py; do not edit by hand. */\n"
            "window.LCMS_MOCK_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            + ";\n")
    args.out.write_text(text, encoding="utf-8")
    if not args.no_docs:
        docs = None if args.small_docs else built_docs()
        if docs is None:
            docs = docs_fixture(settings)
        (args.out.parent / "docs_fixture.js").write_text(
            "/* Documentation stand-in for ?mock=1 (development only). Written by make_mock_data.py. */\n"
            "window.LCMS_DOCS = " + json.dumps(docs, ensure_ascii=False, indent=1) + ";\n",
            encoding="utf-8")
    sizes = {n: len(json.dumps(r["viewstore"], separators=(",", ":"))) for n, r in runs.items()}
    print(f"wrote {args.out.name}: {len(text.encode('utf-8')) / 1e6:.1f} MB; runs {list(runs)}; "
          f"viewstore sizes {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

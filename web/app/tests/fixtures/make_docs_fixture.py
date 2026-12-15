"""Write docs_fixture.js, the page's documentation for the page tests, as web/build_app.py
builds docs.js: the pages of web/app/docs/*.md (and docs/isotope_offset_guards.zh.md) with the
build's link rewriting, headings and pictures, byte for byte what the build writes.

    python -I web/app/tests/fixtures/make_docs_fixture.py [--out web/app/tests/fixtures/docs_fixture.js]

The page tests make the file themselves (fixtures/ensure_fixtures.mjs, once per test process, so
that it always follows the pages as they are now); it is not kept in the repository. Only the
standard library is needed (well under a second). Links that lead nowhere are listed as the build
lists them; --strict makes them an error.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[2] / "build_app.py"


def load_build():
    spec = importlib.util.spec_from_file_location("lcms_build_app", BUILD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=HERE / "docs_fixture.js")
    ap.add_argument("--strict", action="store_true", help="fail on links that lead nowhere")
    args = ap.parse_args(argv)
    if not BUILD.is_file():
        sys.exit(f"{BUILD} not found")
    build = load_build()
    data, pages = build.build_docs()
    problems = build.doc_link_problems(pages)
    for msg in problems:
        print(f"documentation {msg}", file=sys.stderr)
    if problems and args.strict:
        return 1
    args.out.write_bytes(data)
    print(f"wrote {args.out.name}: {len(pages)} pages, {len(data) / 1e3:.0f} kB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

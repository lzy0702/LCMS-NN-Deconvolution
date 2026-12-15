"""Make the CJK font of the browser build: a subset of a TrueType font (or of one face of a
TrueType collection) holding the characters the reports and figures need.

    python font_subset.py SOURCE OUT [--index N] [--text-file FILE ...] [--chars TEXT]
                          [--no-gb2312] [--no-repo-text]

SOURCE is a .ttf or .ttc file (``path#index`` names a face of a collection, as --index does);
OUT is the TrueType file written. The subset holds:

- ASCII, Latin-1, Greek, and the symbols the reports use (µ ± Δ ° – — … × → ≤ ≥ ‰ ℃ and the
  box-drawing corner └);
- CJK symbols and punctuation, full-width forms;
- every character of GB2312 (its symbols and the 6763 hanzi of levels 1 and 2), unless
  --no-gb2312;
- every non-ASCII character of this repository's Chinese texts (the package's Python sources and
  the page's documentation, web/app/docs/*.md, and scripts), unless --no-repo-text, and of the
  files and text given.

A variable font is first pinned at its default instance (weight 400 where it has a weight axis).
The outlines must be TrueType (glyf): reportlab embeds only those in a PDF; a CFF font (.otf)
is refused. Hinting is dropped (smaller; the PDF and the figures do not use it). The size and
the glyph count are printed.

Licence: the subset is the original font's work and stays under its licence (for example
WenQuanYi Zen Hei: GPL v2 or later with the font embedding exception; Noto Sans SC: SIL Open
Font License 1.1). Ship the original licence text with any copy; the licence and copyright
strings the font carries are printed and kept in the subset's name table.

Needs fontTools (``pip install fonttools``).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

#: code point ranges always kept
RANGES = [
    (0x0020, 0x007E),  # ASCII
    (0x00A0, 0x00FF),  # Latin-1 (° ± µ × ÷ ·)
    (0x0370, 0x03FF),  # Greek (Δ α β ...)
    (0x2010, 0x2027),  # dashes, quotes, bullet, ellipsis
    (0x2030, 0x203B),  # per mille, primes, reference mark
    (0x2103, 0x2103),  # ℃
    (0x2116, 0x2116),  # №
    (0x2160, 0x216B),  # Roman numerals
    (0x2190, 0x2199),  # arrows
    (0x2208, 0x221E),  # ∈ ∑ − √ ∞
    (0x2248, 0x2248),  # ≈
    (0x2260, 0x2265),  # ≠ ≤ ≥
    (0x2500, 0x257F),  # box drawing (└ ─ │)
    (0x25A0, 0x25CF),  # ■ □ ▲ △ ○ ●
    (0x2605, 0x2606),  # ★ ☆
    (0x3000, 0x303F),  # CJK symbols and punctuation
    (0xFF01, 0xFF5E),  # full-width forms
    (0xFFE0, 0xFFE6),  # full-width signs
]

#: the repository's texts whose characters are kept (globs under the repository root)
REPO_TEXT = ["src/lcmsdeconv/**/*.py", "web/app/docs/*.md", "web/app/src/**/*.js",
             "web/app/src/*.html"]


def gb2312_chars(symbols: bool = True, hanzi: bool = True) -> set[str]:
    """The characters of GB2312: rows 1-9 (symbols) and 16-87 (hanzi, levels 1 and 2)."""
    out = set()
    rows = []
    if symbols:
        rows += range(0xA1, 0xAA)
    if hanzi:
        rows += range(0xB0, 0xF8)
    for hi in rows:
        for lo in range(0xA1, 0xFF):
            try:
                out.add(bytes([hi, lo]).decode("gb2312"))
            except UnicodeDecodeError:
                continue
    return out


def text_chars(paths) -> set[str]:
    """The non-ASCII characters of the given text files (UTF-8; unreadable files skipped)."""
    out = set()
    for p in paths:
        try:
            text = Path(p).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out.update(c for c in text if ord(c) > 0x7E and c.isprintable())
    return out


def repo_text_files(root: Path = REPO) -> list[Path]:
    files: list[Path] = []
    for pattern in REPO_TEXT:
        files += sorted(root.glob(pattern))
    return [f for f in files if "node_modules" not in f.parts and "dist" not in f.parts]


def wanted_chars(gb2312: bool = True, repo_text: bool = True, text_files=(),
                 chars: str = "") -> set[str]:
    out = {chr(c) for a, b in RANGES for c in range(a, b + 1)}
    if gb2312:
        out |= gb2312_chars()
    if repo_text:
        out |= text_chars(repo_text_files())
    out |= text_chars(text_files)
    out.update(chars)
    return {c for c in out if c.isprintable() or c == " "}


def _name(font, name_id: int) -> str:
    rec = font["name"].getDebugName(name_id) if "name" in font else None
    return rec or ""


def subset_font(source: str | Path, out: str | Path, index: int = 0,
                chars: set[str] | None = None) -> dict:
    """Write the subset of face ``index`` of ``source`` holding ``chars`` (default:
    :func:`wanted_chars`) to ``out``; returns {size, glyphs, chars, missing, family,
    license, copyright}."""
    from fontTools import subset
    from fontTools.ttLib import TTFont

    source = str(source)
    font = TTFont(source, fontNumber=index, lazy=False)
    if "glyf" not in font:
        raise SystemExit(f"{source}: CFF 轮廓（.otf）；PDF 需要 TrueType（glyf）字体 / "
                         "CFF outlines; a TrueType (glyf) font is needed")
    if "fvar" in font:
        from fontTools.varLib import instancer

        axes = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
        if "wght" in axes:
            axes["wght"] = 400
        font = instancer.instantiateVariableFont(font, axes)
    chars = wanted_chars() if chars is None else chars
    cmap = font.getBestCmap() or {}
    have = {c for c in chars if ord(c) in cmap}
    missing = sorted(c for c in chars - have if ord(c) > 0x7E)
    opts = subset.Options()
    opts.hinting = False
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.name_legacy = True
    opts.notdef_outline = True
    opts.glyph_names = False
    opts.layout_features = ["*"]
    opts.drop_tables += ["DSIG"]
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=[ord(c) for c in have])
    sub.subset(font)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    font.save(str(out))
    info = {"size": Path(out).stat().st_size, "glyphs": len(font.getGlyphOrder()),
            "chars": len(have), "missing": missing, "family": _name(font, 1),
            "license": _name(font, 13), "license_url": _name(font, 14),
            "copyright": _name(font, 0)}
    font.close()
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("source", help="TrueType font (.ttf/.ttc); path#index for a face")
    ap.add_argument("out", help="the subset TrueType file to write")
    ap.add_argument("--index", type=int, default=None, help="face of a collection (default 0)")
    ap.add_argument("--text-file", action="append", default=[],
                    help="keep every character of this UTF-8 file (repeatable)")
    ap.add_argument("--chars", default="", help="keep these characters too")
    ap.add_argument("--no-gb2312", action="store_true", help="leave GB2312 out")
    ap.add_argument("--no-repo-text", action="store_true",
                    help="leave out the characters of the repository's texts")
    args = ap.parse_args(argv)
    source, index = args.source, args.index
    if index is None:
        index = 0
        head, sep, tail = source.rpartition("#")
        if sep and tail.isdigit():
            source, index = head, int(tail)
    chars = wanted_chars(gb2312=not args.no_gb2312, repo_text=not args.no_repo_text,
                         text_files=args.text_file, chars=args.chars)
    info = subset_font(source, args.out, index, chars)
    mb = info["size"] / 1e6
    print(f"wrote {args.out}: {mb:.2f} MB, {info['glyphs']} glyphs, {info['chars']} characters "
          f"(family {info['family']!r})")
    print(f"已写出 {args.out}：{mb:.2f} MB，字形 {info['glyphs']} 个，字符 {info['chars']} 个")
    if info["missing"]:
        sample = "".join(info["missing"][:40])
        print(f"{len(info['missing'])} characters asked for are not in the font "
              f"(字体中没有的字符 {len(info['missing'])} 个), e.g. {sample}")
    print("licence / 许可：the subset stays under the original font's licence; ship its licence "
          "text with every copy. 子集字体仍受原字体许可约束，分发时请附上原字体的许可文本。")
    for label, key in (("copyright", "copyright"), ("license", "license"),
                       ("license URL", "license_url")):
        if info[key]:
            print(f"  {label}: {info[key][:300]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

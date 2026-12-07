"""_patch3.py (item 7, one-off): adds to the private src the share-limited state rule (env PRE014_S1_SHARE;
unset or 0 = unchanged) and to rda1.sh the CFG suffix @sNN. Atomic replaces: running jobs keep their files."""
import os
from pathlib import Path

D = Path("$SP/sw086/pre014")


def patch(p, old, new):
    s = p.read_text()
    assert s.count(old) == 1, (p, s.count(old))
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(s.replace(old, new))
    os.chmod(t, p.stat().st_mode)
    os.replace(t, p)


patch(D / "src/lcmsdeconv/deconv/decode.py",
      "            keep &= (w1 > 0) & (w1 >= min_top1 * wz)\n",
      "            ok1 = (w1 > 0) & (w1 >= min_top1 * wz)\n"
      "            # pre014 item 7: with PRE014_S1_SHARE = s > 0 the first-choice requirement applies only to\n"
      "            # states holding at least s of the window's vote weight (smaller states count as under base)\n"
      "            s1_share = float(__import__(\"os\").environ.get(\"PRE014_S1_SHARE\", \"0\") or 0.0)\n"
      "            if s1_share > 0:\n"
      "                ok1 |= wz < s1_share * float(wz.sum())\n"
      "            keep &= ok1\n")
patch(D / "tools/rda1.sh",
      'unset PRE014_FOLD_R\ncase "$CFG" in *@r*) export PRE014_FOLD_R=0.${CFG##*@r}; CKEY=${CFG%%@*};; *) CKEY=$CFG;; esac\n',
      '# and/or a share for the state rule: "A@s05" = A with PRE014_S1_SHARE=0.05\n'
      'unset PRE014_FOLD_R PRE014_S1_SHARE\n'
      'case "$CFG" in *@r*) export PRE014_FOLD_R=0.${CFG##*@r}; CKEY=${CFG%%@*};; *@s*) export PRE014_S1_SHARE=0.${CFG##*@s}; CKEY=${CFG%%@*};; *) CKEY=$CFG;; esac\n')
patch(D / "tools/rda1.sh", 'fold_r=${PRE014_FOLD_R:-0.8}"', 'fold_r=${PRE014_FOLD_R:-0.8} s1_share=${PRE014_S1_SHARE:-0}"')
print("ok")

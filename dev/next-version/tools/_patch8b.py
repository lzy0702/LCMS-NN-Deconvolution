"""_patch8b.py (item 8, one-off): prototype U3 ("3" in PRE014_U): where the decoder gives evidence of a species at a
column's mass (U1 or U2), the co-eluting sources the excess is attributed to are bounded by what their forms can
put into the column (the existing features.isobaric.source_cap, the code's own bound_sources option, off by
default). Atomic replaces."""
import os
from pathlib import Path

S = Path("$SP/sw086/pre014/src/lcmsdeconv")


def patch(rel, reps):
    p = S / rel
    s = p.read_text()
    for old, new in reps:
        assert s.count(old) == 1, (rel, old[:70], s.count(old))
        s = s.replace(old, new)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(s)
    os.replace(t, p)


patch("features/isobaric.py", [
("""        caps = ([source_cap(t, q, col_mass, names, library_states) for q in others]
                if bound_sources else None)
""",
 """        # pre014 item 8 (U3): with the decoder's evidence of a species at this column's mass, a
        # source takes no more than its form can put into the column (the bound_sources bound)
        pre014_cap = (decoder is not None and decoder.get("u3") and bool(others)
                      and _decoder_evidence(decoder, p, lab, apart, float(t[k]), names)
                      is not None)
        if pre014_cap:
            rec["decoder_caps"] = True
        caps = ([source_cap(t, q, col_mass, names, library_states) for q in others]
                if bound_sources or pre014_cap else None)
"""),
("""        if r.get("decoder"):  # pre014 item 8
            row["decoder_evidence"] = r["decoder"]
""",
 """        if r.get("decoder"):  # pre014 item 8
            row["decoder_evidence"] = r["decoder"]
        if r.get("decoder_caps"):
            row["decoder_caps"] = True
"""),
])
patch("process.py", [
("""                                      decoder=({"u1": "1" in pre014_u, "u2": "2" in pre014_u,
                                                "walks": pre014_walks} if pre014_u else None))
""",
 """                                      decoder=({"u1": "1" in pre014_u, "u2": "2" in pre014_u,
                                                "u3": "3" in pre014_u,
                                                "walks": pre014_walks} if pre014_u else None))
"""),
])
print("patched")

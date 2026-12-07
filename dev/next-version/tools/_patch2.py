from pathlib import Path
D = Path("$SP/sw086/pre014")
p = D / "src/lcmsdeconv/process.py"
s = p.read_text()
a = """        all_species, fold_libraries, tolerance_da=0.6, tolerance_ppm=apart_ppm, log=merges,
        read_apart_states=read_apart, read_off=read_off)"""
b = """        all_species, fold_libraries, tolerance_da=0.6, tolerance_ppm=apart_ppm, log=merges,
        read_apart_states=read_apart, read_off=read_off,
        # pre014 item 7 (measurement knob, default unchanged): the trace correlation a form must
        # reach to be counted with its parent
        min_r=float(__import__("os").environ.get("PRE014_FOLD_R", "0.8")))"""
assert a in s and "PRE014_FOLD_R" not in s
t = p.with_suffix(".py.new"); t.write_text(s.replace(a, b)); t.replace(p)
p = D / "tools/rda1.sh"
s = p.read_text()
a = 'K=$1; EST=$2; CFG=$3\n'
b = '''K=$1; EST=$2; CFG=$3
# CFG may carry a fold correlation: "A@r90" = configuration A with PRE014_FOLD_R=0.90 (item 7)
unset PRE014_FOLD_R
case "$CFG" in *@r*) export PRE014_FOLD_R=0.${CFG##*@r}; CKEY=${CFG%%@*};; *) CKEY=$CFG;; esac
'''
assert a in s
s = s.replace(a, b).replace("json.load(open('$T/configs.json'))['$CFG']", "json.load(open('$T/configs.json'))['$CKEY']")
s = s.replace('sets=${PRE014_SETS:-none}"', 'sets=${PRE014_SETS:-none} fold_r=${PRE014_FOLD_R:-0.8}"')
t = p.with_suffix(".sh.new"); t.write_text(s); t.chmod(0o755); t.replace(p)

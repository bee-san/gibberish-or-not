"""One variant: tmp-it/exp.py 'name|key=value key=value'. Results in /tmp/out/<name>, summary on stdout."""
import json, os, re, subprocess, sys, unicodedata
name, opts = sys.argv[1].split("|", 1)
TOPK = re.search(r"TOPK=(\d)", opts); opts = re.sub(r"TOPK=\d", "", opts)
out = f"/tmp/out/{name}"; os.makedirs(out, exist_ok=True)
B = "target/release/gib-bench"
def sh(cmd, to=None, inp=None, ok=False):
    r = subprocess.run(cmd, shell=True, input=inp, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT if inp is None else subprocess.PIPE)
    if to: open(f"{out}/{to}", "w").write(r.stdout)
    if r.returncode and not ok: print(r.stdout[-3000:], r.stderr); sys.exit(f"{cmd}: {r.returncode}")
    return r.stdout
LINE = '    #[cfg(feature = "it")]\n    builtin!(v, "it");\n'
s = open("src/registry.rs").read().replace(LINE, "")
open("src/registry.rs", "w").write(s)
sh("cargo build --locked --release -p gib-bench")
sh(f"{B} --corpus v1 --split dev --no-latency --tsv {out}/dev_without.tsv", "dev_without.txt")
sh(f"cp {B} /tmp/gib-main")
sh("python3 languages/it/build.py --cache /tmp/data --counts /tmp/counts " + " ".join(f"--opt {o}" for o in opts.split()), "build.txt")
sh(f"{B} fit --lang it", "fit.txt")
if TOPK: t = open("src/lib.rs").read(); open("src/lib.rs", "w").write(t.replace("const TOP_K: usize = 3;", f"const TOP_K: usize = {TOPK[1]};"))
open("src/registry.rs", "w").write(s.replace("    // --- it ---\n", "    // --- it ---\n" + LINE))
sh("cargo build --locked --release -p gib-bench")
sh(f"{B} --corpus v1 --split dev --no-latency --examples 60 --tsv {out}/dev.tsv", "dev_all.txt")
sh(f"cp languages/it/model.bin languages/it/build.json languages/it/calibration.txt {out}/")
gate = sh(f"{B} gate", "gate.txt", ok=True)
tests = sh("cargo test --locked --workspace --no-fail-fast 2>&1", "tests.txt", ok=True)
T = [l.rstrip("\n").split("\t", 5) for l in open("bench/corpus/v1/dev.tsv", encoding="utf-8") if l.split("\t")[1:3] == ["it", "pos"]]
A = [t[5] for t in T if re.search("[àèéìòù]", t[5], re.I)]
bare = lambda t: "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c))
apo = lambda t: re.sub("([àèéìòù])", lambda m: bare(m[0]) + "'", t, flags=re.I)
def probe(texts):
    r = [l for l in sh(f"{B} check", None, "\n".join(texts) + "\n").split("\n") if re.match(r"[01]\.\d{3} ", l)]
    if len(r) != len(texts): return f"probe: {len(r)} lines for {len(texts)}"
    return f"n={len(r)} " + " / ".join(f"{100*sum(float(l[:5]) >= x for l in r)/len(texts):.1f}" for x in (.9, .75, .5))
def grab(f, pat): return re.findall(pat, open(f"{out}/{f}").read(), re.M)
bj = json.load(open(f"{out}/build.json"))["model"]
P = lambda *a: print("RESULT", name, *a)
P("|", opts, "|", bj)
P("accented", probe(A), "| bare", probe([bare(t) for t in A]), "| perche'", probe([apo(t) for t in A]))
for l in grab("dev_all.txt", r"^\| it \| .*"): P(l)
for l, a, b in zip("LMH", grab("dev_without.txt", r"^\| gon6 \| .*?\| (\d+) / 70882"), grab("dev_all.txt", r"^\| gon6 \| .*?\| (\d+) / 70882")): P("FP", l, a, "->", b)
def recalls(f):
    return {(p[3], p[2]): float(p[5]) for p in (l.rstrip("\n").split("\t") for l in open(f"{out}/{f}", encoding="utf-8")) if p[0] == "lang" and p[4] == "recall"}
npos = {}
for l in open("bench/corpus/v1/dev.tsv", encoding="utf-8"):
    p = l.split("\t")
    if p[2:3] == ["pos"]: npos[p[1]] = npos.get(p[1], 0) + 1
ra, rb = recalls("dev_without.tsv"), recalls("dev.tsv")
P("texts gained", {l: "/".join(f"{round((rb[l, k] - ra[l, k]) * npos[l]):+d}" for k in ("Low", "Medium", "High")) for l in ("en", "es", "de", "fr", "pt", "nl", "tr")})
for l in ("en", "es", "de", "fr", "pt", "nl", "tr"):
    for f in ("dev_all.txt",):
        for x in grab(f, rf"^\| {l} \| \d+ \| .*"): P(f[4:-4], x)
P("gate", "GATE_OK" if "GATE_OK" in gate else gate[-600:])
for l in re.findall(r"^test .*FAILED$|^test result: .*[1-9]\d* failed.*|^error.*|^.* scored .*", tests, re.M): P(l)

for l in sh(f"python3 tmp-it/perlang.py /tmp/gib-main {B} en es de fr").splitlines():
    if "LOST" in l: P(l)
for l in gate.splitlines():
    if "REGR" in l or "FPR" in l[:4]: P(l.replace("\t", " "))

for i in range(3):
    for b in ("/tmp/gib-main", B):
        t = sh(f"{b} latency --check 2>&1", ok=True); P("LAT", b[-8:], " ; ".join(l for l in t.splitlines() if "packs: p50" in l))

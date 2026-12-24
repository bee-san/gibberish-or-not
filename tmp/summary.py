"""summary.py NAME BASE.tsv WITH.tsv ACCENTLESS.txt [details]: one pack against the detector without it."""
import collections
import sys

name, base, new, acc = sys.argv[1:5]
ME = "pt"
SHIPPED = ("en", "es", "fr", "de")
T = (.9, .75, .5)


def load(p):
    out = {}
    with open(p, encoding="utf-8", newline="\n") as f:
        next(f)
        for line in f:
            x = line.rstrip("\n").split("\t")
            out[x[0]] = (x[1], x[2], x[3], int(x[4]), float(x[5]), x[6], x[-1])
    return out


b, n = load(base), load(new)


def rec(d, f):
    s = [v[4] for v in d.values() if v[1] == "pos" and f(v)]
    return "/".join(f"{100 * sum(x >= t for x in s) / max(1, len(s)):.1f}" for t in T)


def fp(d, f=lambda v: True):
    s = [v[4] for v in d.values() if v[1] == "neg" and f(v)]
    return [sum(x >= t for x in s) for t in T], len(s)


a = [x.split(None, 2) for x in open(acc, encoding="utf-8") if not x.startswith("      ")]
a = [float(x[0]) for x in a if x]
(fb, m), (fn, _) = fp(b), fp(n)
own, k = fp(n, lambda v: v[0] == ME)
line = [name, "R", rec(n, lambda v: v[0] == ME), "acc", "/".join(f"{100 * sum(x >= t for x in a) / len(a):.1f}" for t in T),
        "FP", str([y - x for x, y in zip(fb, fn)]), "own", str(own)]
stolen = []
for lang in SHIPPED:
    d = [sum(v[4] >= t for v in n.values() if v[0] == lang and v[1] == "pos")
         - sum(v[4] >= t for v in b.values() if v[0] == lang and v[1] == "pos") for t in T]
    pos = [v for v in n.values() if v[0] == lang and v[1] == "pos"]
    stolen.append(f"{lang}{d} {100 * sum(v[4] >= .5 and v[5] == ME for v in pos) / len(pos):.2f}%")
mine = collections.Counter(v[5] for v in n.values() if v[1] == "pos" and v[0] == ME and v[4] >= .5)
line += ["G4", "; ".join(stolen), "as-pt", f"{100 * mine[ME] / sum(mine.values()):.1f}%"]
print("  ".join(line))
if len(sys.argv) > 5:
    print("without", rec(b, lambda v: v[0] == ME), "| FP", fb, "->", fn, "of", m, "| own of", k, "|", dict(mine))
    for c in ("sentence", "caps", "nospace", "phrase", "mixed", "paragraph", "short", "word"):
        print(f"   {c:12}", rec(n, lambda v: v[0] == ME and v[2] == c), sum(v[0] == ME and v[2] == c and v[1] == "pos" for v in n.values()))
    for lo, hi in ((1, 9), (10, 19), (20, 49), (50, 199), (200, 1 << 30)):
        print(f"   {lo}-{hi:<9}", rec(n, lambda v: v[0] == ME and lo <= v[3] <= hi))
    for lang in ("en", "es", "fr", "de", "it", "nl", "tr", "pl"):
        c = collections.Counter(v[5] for v in n.values() if v[1] == "pos" and v[0] == lang and v[4] >= .5)
        tot = sum(v[1] == "pos" and v[0] == lang for v in n.values())
        print(f"   {lang}: {rec(b, lambda v: v[0] == lang)} -> {rec(n, lambda v: v[0] == lang)}; as", " ".join(f"{x}={100 * y / tot:.2f}%" for x, y in c.most_common()))
if len(sys.argv) > 5 and sys.argv[5] == "2":
    print("-- pt misses at Medium")
    for v in n.values():
        if v[1] == "pos" and v[0] == ME and v[4] < .75:
            print(f"   {v[4]:.2f} {v[5]} {v[2]} {v[6][:90]}")
    print("-- shipped languages: lost, or reported as pt")
    for i, v in n.items():
        if v[1] == "pos" and v[0] in SHIPPED and any(b[i][4] >= t > v[4] for t in T):
            print(f"   LOST {b[i][4]:.2f} {b[i][5]} -> {v[4]:.2f} {v[5]} {v[0]} {v[2]} {v[6][:90]}")
    for i, v in n.items():
        if v[1] == "pos" and v[0] in SHIPPED and v[4] >= .5 and v[5] == ME:
            print(f"   AS PT {v[4]:.2f} {v[0]} {v[2]} {v[6][:90]}")
    print("-- pt reported as another")
    for i, v in n.items():
        if v[1] == "pos" and v[0] == ME and v[4] >= .5 and v[5] != ME:
            print(f"   {v[5]} {v[4]:.2f} {v[2]} {v[6][:90]}")
    print("-- new false positives at Medium")
    for i, v in n.items():
        if v[1] == "neg" and v[4] >= .75 and b[i][4] < .75:
            print(f"   {v[4]:.2f} {v[5]} {v[0]} {v[2]} {v[6][:90]}")

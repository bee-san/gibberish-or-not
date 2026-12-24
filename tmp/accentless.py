import unicodedata
for l in open("bench/corpus/v1/dev.tsv", encoding="utf-8", newline="\n"):
    p = l.rstrip("\n").split("\t", 5)
    if len(p) == 6 and p[1] == "pt" and p[2] == "pos":
        v = "".join(c for c in unicodedata.normalize("NFD", p[5]) if not unicodedata.combining(c))
        if v != p[5]:
            print(v)

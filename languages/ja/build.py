#!/usr/bin/env python3
"""Builds languages/ja/model.bin from the data cache. Deterministic.

    python3 languages/ja/build.py --fetch [--cache DIR]   # once: download the sources
    python3 languages/ja/build.py [--cache DIR]           # model.bin, build.json

Training sources (train split only; URLs, licences and sha256 in README.md here), each one
kind of text with its own weight:

* tatoeba: Japanese sentences of the contributors in the train split (CC BY 2.0 FR);
* spoken: Common Voice prompts (CC0) and the requests of MASSIVE (CC BY 4.0);
* gv: the Japanese side of Global Voices (OPUS v2018q4, CC BY 3.0);
* news: the articles of Japanese Wikinews (CC BY 4.0);
* books, old, verse: a passage of every Aozora Bunko work whose authors and translators all
  died before 1968 (public domain): in modern spelling, in pre-war spelling, and poems in
  pre-war spelling, which are mostly in classical Japanese;
* facts: names and descriptions of things from Wikidata (CC0), one sentence each;
* names: Japanese names with their readings from SudachiDict (Apache-2.0).

No text of the benchmark is counted, nor any Aozora work that is one of its dev or test
books (`Heldout`). A part of the sources is counted by neither table: `fit.tsv` is made from
it, the examples `gib-bench fit` adds to the train split for the classifier's weights.

The model holds evidence, not probabilities. Most junk made from Japanese is the same
characters in another order, so what a table stores for a character after its context is
how much likelier it is there than in junk: than anywhere (shuffled text) or than in the
text read backwards. The word table holds the character sequences that Japanese is best
split into (found from the text itself, no dictionary), scored the same way.

`--counts-cache DIR` keeps the cleaned texts and the counts between experiments, `--opt
name=value` changes one of OPTIONS, `--out DIR` writes elsewhere. Standard library only,
Python 3.11 or newer; a build takes 10 to 20 minutes and 4 GB of memory.
"""

import argparse
import bz2
import collections
import csv
import difflib
import functools
import gzip
import hashlib
import io
import json
import math
import multiprocessing
import os
import random
import re
import struct
import sys
import tarfile
import tempfile
import unicodedata
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

COMMON_VOICE = ("https://raw.githubusercontent.com/common-voice/common-voice/"
                "a6851911d16d6b9c24454058dc5ce62ab32cbb0c/server/data/ja/")
SOURCES = {
    "tatoeba-ja/jpn_sentences_detailed.tsv.bz2":
        "https://downloads.tatoeba.org/exports/per_language/jpn/jpn_sentences_detailed.tsv.bz2",
    "commonvoice-ja/sentence-collector.txt": COMMON_VOICE + "sentence-collector.txt",
    "commonvoice-ja/yumie-text-1.txt": COMMON_VOICE + "yumie-text-1.txt",
    "massive/amazon-massive-dataset-1.1.tar.gz":
        "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
    "globalvoices-ja/jp.txt.gz":
        "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/jp.txt.gz",
    "wikinews-ja/jawikinews-20261201-pages-articles.xml.bz2":
        "https://dumps.wikimedia.org/jawikinews/20261201/jawikinews-20261201-pages-articles.xml.bz2",
    "aozora/list.zip":
        "https://www.aozora.gr.jp/index_pages/list_person_all_extended_utf8.zip",
    "aozora/aozorabunko_text-0984f7dc.tar.gz":
        "https://github.com/aozorahack/aozorabunko_text/archive/0984f7dc18a2270bdfd2ff99bf14fd1b3ebb4f65.tar.gz",
    "wikidata-ja/descriptions.tsv.gz": "https://qlever.dev/api/wikidata",
    "sudachidict/core_lex.zip":
        "https://d2ej7fkh96fzlu.cloudfront.net/sudachidict-raw/20260428/core_lex.zip",
}
TATOEBA, VOICE_1, VOICE_2, MASSIVE, GV, WIKINEWS, AOZORA_LIST, AOZORA, WIKIDATA, SUDACHI = SOURCES
WIKIDATA_QUERY = """PREFIX schema: <http://schema.org/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?label ?description WHERE {
  ?item schema:description ?description . FILTER(LANG(?description) = "ja")
  ?item rdfs:label ?label . FILTER(LANG(?label) = "ja")
}"""

KINDS = ("tatoeba", "spoken", "gv", "news", "books", "old", "verse", "facts", "names")
# One in this many sentences, articles, works or facts goes to fit.tsv, and another one is
# kept out for README.md's "Model choices"
SET_ASIDE = {"tatoeba": 15, "spoken": 30, "news": 30, "books": 30, "old": 30, "verse": 10, "facts": 900}
FIT_TEXTS = {"tatoeba": 900, "spoken": 300, "news": 600, "books": 500, "old": 500, "verse": 500, "facts": 900}
# What `--opt` can change (README.md, "Model choices")
OPTIONS = {
    # Weight of each kind of text in the counts
    "w_tatoeba": 6.0, "w_spoken": 4.0, "w_gv": 1.5, "w_news": 2.0, "w_books": 0.5, "w_old": 1.0,
    "w_verse": 4.0, "w_facts": 1.0, "w_names": 0.125,
    "bits1": 13, "bits2": 16, "bits3": 14,  # n-gram table sizes, log2 of the slots
    "backward": 0.4,  # share of the text read backwards in what the n-grams are compared with
    "miss1": -1.0, "miss2": -1.0, "miss3": 0.0,  # log10, added when an n-gram has no slot
    "top": 4.0,  # the score that is stored as 0
    "max_words": 51_500,
    "candidates": 160_000,  # sequences the word list is picked from
    "word_chars": 5,
    "unknown": 3.0,  # log10 cost of a character outside known words (`lambda`)
    "rank_offset": 4.5,
}
OFFER = 3  # n-grams offered per slot, best first: most slots get one
BOOK_CHARS = {"books": 1_800, "old": 1_200, "verse": 20_000}  # taken from one work, at most
MIN_COUNT = 3
FACTS_SHARE = 2  # one Wikidata row in this many is used

LETTER = ("\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fc-\u30ff\u31f0-\u31ff\uff66-\uff9d"
          "\u3005-\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f")
RUN = re.compile(f"[{LETTER}]+")
KANA = re.compile("[\u3041-\u30ff]")
SENTENCE_END = re.compile("(?<=[。！？!?])")


def log(message):
    print(message, file=sys.stderr, flush=True)


# -------------------------------------------------------------------------------- texts --


def fetch(cache):
    for name, url in SOURCES.items():
        path = packlib.inside(cache, name)
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        headers = {"User-Agent": "gibberish-or-not-ja-pack/1.0 (github@skerritt.blog)"}
        query = None
        opened = open
        if name == WIKIDATA:
            headers["Accept"] = "text/tab-separated-values"
            query = urllib.parse.urlencode({"query": WIKIDATA_QUERY}).encode()
            opened = functools.partial(gzip.GzipFile, mtime=0)
        request = urllib.request.Request(url, data=query, headers=headers)
        with urllib.request.urlopen(request, timeout=900) as reply, opened(path + ".part", "wb") as f:
            while block := reply.read(1 << 20):
                f.write(block)
        os.replace(path + ".part", path)
        log(f"fetched {name}")


def part_of(kind, name):
    """`kind`, or `aside-<kind>` or `fit-<kind>` for the texts kept out of the counts."""
    part = packlib.mix(packlib.fnv1a(name.encode("utf-8"))) % SET_ASIDE[kind]
    return {0: "aside-", 1: "fit-"}.get(part, "") + kind


def letters(text):
    """What the library's n-gram pass sees of a Japanese text."""
    return "".join(RUN.findall(text))


class Heldout:
    """The Japanese texts of the benchmark, whole and by sentence. The train split's are left
    out of the counts too: a text the tables have seen scores better than a new one, and
    `gib-bench fit` would take that for the rule."""

    # The Japanese Gutenberg books of dev and test, and their titles in modern spelling
    TITLES = {"火星の記憶", "羹", "裁判", "惡魔", "悪魔", "續惡魔", "続悪魔", "殉情詩集", "苦悶の欄", "幽霊書店"}
    POET = "佐藤"  # Haruo Sato wrote 殉情詩集, and his poems are in several collections
    PROBE = 10

    def __init__(self):
        self.keys = {letters(k) for k in packlib.heldout_keys(ROOT, "ja")}
        for split in ("train", "dev", "test"):
            with open(os.path.join(ROOT, "bench", "corpus", "v1", split + ".tsv"), encoding="utf-8") as f:
                rows = [line.rstrip("\n").split("\t", 5) for line in f if "\tja\tpos\t" in line]
            for row in rows:
                self.keys.update(map(letters, [row[5], *SENTENCE_END.split(row[5])]))
        self.keys = {k for k in self.keys if len(k) >= 6}
        self.probes = {k[:self.PROBE] for k in self.keys if len(k) >= self.PROBE}
        self.dropped = collections.Counter()

    def clean(self, text, kind):
        """The runs of letters of a text without its held-out sentences."""
        whole = letters(text)
        if whole in self.keys or self.count(whole):
            self.dropped[kind] += 1
            return []
        runs = []
        for sentence in SENTENCE_END.split(text):
            if letters(sentence) in self.keys:
                self.dropped[kind] += 1
            else:
                runs += RUN.findall(sentence)
        return runs

    def count(self, s):
        """How many held-out sentences start somewhere in these letters."""
        return sum(s[i:i + self.PROBE] in self.probes for i in range(len(s) - self.PROBE + 1))


def read_tatoeba(cache):
    seen = set()
    with bz2.open(packlib.inside(cache, TATOEBA), "rt", encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            user = "-" if row[3] == "\\N" else row[3]
            if packlib.tatoeba_split(user) == "train" and row[2] not in seen:
                seen.add(row[2])
                yield row[2]


def read_spoken(cache):
    for name in (VOICE_1, VOICE_2):
        with open(packlib.inside(cache, name), encoding="utf-8") as f:
            yield from f
    with tarfile.open(packlib.inside(cache, MASSIVE)) as tar:
        for line in tar.extractfile("1.1/data/ja-JP.jsonl"):
            yield json.loads(line)["utt"]


def read_gv(cache):
    with gzip.open(packlib.inside(cache, GV), "rt", encoding="utf-8") as f:
        yield from dict.fromkeys(f)


WIKI_CUTS = [re.compile(p, re.S) for p in (
    r"<!--.*?-->", r"<ref[^>]*/>", r"<ref.*?</ref>", r"<gallery.*?</gallery>", r"\{\|.*?\|\}", r"<[^>]*>",
    r"\{\{[^{}]*\}\}", r"\{\{[^{}]*\}\}", r"\{\{[^{}]*\}\}",
    r"\[\[(?:File|Image|Category|ファイル|画像|カテゴリ):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]")]
WIKI_LINK = re.compile(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]")
WIKI_END = re.compile(r"^==+ *(?:出典|情報源|関連|外部|参考|脚注|ソース)", re.M)


def read_news(cache):
    """The prose of the Wikinews articles, up to their sources."""
    with bz2.open(packlib.inside(cache, WIKINEWS), "rt", encoding="utf-8") as f:
        pages = f.read().split("<page>")[1:]
    for page in pages:
        body = re.search(r"<text[^>]*>(.*?)</text>", page, re.S)
        if "<ns>0</ns>" not in page or "<redirect" in page or not body:
            continue
        text = body.group(1).replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&")
        for cut in WIKI_CUTS:
            text = cut.sub("", text)
        text = WIKI_LINK.sub(r"\1", WIKI_END.split(text)[0])
        kind = part_of("news", re.search(r"<title>(.*?)</title>", page).group(1))
        for line in text.split("\n"):
            line = line.lstrip("*#: ")
            if len(line) >= 15 and line[0] not in "=|{}!_":
                yield kind, re.sub(r"\[?https?://\S*", " ", line)


def aozora_works(cache):
    """{zip file name: kind} of the works in the public domain in Japan whose authors and
    translators all died before 1968."""
    with zipfile.ZipFile(packlib.inside(cache, AOZORA_LIST)) as z:
        rows = list(csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8-sig"))))
    people = collections.defaultdict(list)
    for r in rows:
        people[r["作品ID"]].append(r["没年月日"][:4])
    works = {}
    for r in rows:
        died = people[r["作品ID"]]
        name = r["テキストファイルURL"].rsplit("/", 1)[-1].removesuffix(".zip")
        if r["作品著作権フラグ"] != "なし" or not name or r["作品名"] in Heldout.TITLES:
            continue
        if all(y.isdigit() and int(y) < 1968 for y in died):
            verse = "911" in r["分類番号"]
            if r["文字遣い種別"] == "新字新仮名":
                works[name] = "books"
            elif not verse:
                works[name] = "old"
            elif r["姓"] != Heldout.POET:
                works[name] = "verse"
    return works


AOZORA_NOTE = re.compile(r"《[^》]*》|［＃[^］]*］|〔[^〕]*〕|｜")


def read_aozora(cache, heldout):
    """(kind, a passage) of each work: from a paragraph picked by the file's name on."""
    works = aozora_works(cache)
    with tarfile.open(packlib.inside(cache, AOZORA)) as tar:
        for member in tar:
            name = member.name.rsplit("/", 1)[-1]
            kind = works.pop(member.name.split("/")[-2], None) if name.endswith(".txt") else None
            if kind is None:
                continue
            text = tar.extractfile(member).read().decode("cp932", "replace").replace("\r", "")
            text = re.split(r"^-{20,}$", text, flags=re.M)[-1]
            text = AOZORA_NOTE.sub("", re.split(r"^底本：", text, flags=re.M)[0])
            if heldout.count(letters(text)) >= 3:
                heldout.dropped["aozora works"] += 1
                continue
            # A stanza is one text: its lines are short
            paragraphs = text.split("\n\n" if kind == "verse" else "\n")
            paragraphs = [p.replace("\n", " ") for p in paragraphs if len(p) >= 10]
            if not paragraphs:
                continue
            start = random.Random(name).randrange(len(paragraphs))  # NOSONAR - a fixed choice, not security
            left = BOOK_CHARS[kind]
            for p in paragraphs[start:] + paragraphs[:start]:
                yield part_of(kind, name), p[:left]
                left -= len(p)
                if left <= 0:
                    break


def read_facts(cache):
    """`<name>は、<description>。`, at most three things with the same description."""
    used = collections.Counter()
    with gzip.open(packlib.inside(cache, WIKIDATA), "rt", encoding="utf-8") as f:
        rows = sorted(set(f))  # the server's order isn't fixed
    for row in rows:
        parts = [p.removesuffix("@ja").strip('"') for p in row.rstrip("\n").split("\t")]
        if len(parts) != 2 or not RUN.search(parts[0]):
            continue
        name, description = parts
        # The three are picked by hash, or all would be names that start with a digit or 一
        if used[description] < 3 and packlib.fnv1a(row.encode("utf-8")) % FACTS_SHARE == 0:
            used[description] += 1
            yield part_of("facts", row), f"{name}は、{description.rstrip('。')}。"


HIRAGANA = {c: c - 0x60 for c in range(0x30A1, 0x30F7)}


def read_names(cache):
    """Family names, given names and places with their readings in hiragana."""
    with zipfile.ZipFile(packlib.inside(cache, SUDACHI)) as z, z.open("core_lex.csv") as f:
        for row in csv.reader(io.TextIOWrapper(f, encoding="utf-8")):
            name = row[6] == "固有名詞" and row[7] in ("人名", "地名")
            if name and len(row[4]) <= 5 and RUN.fullmatch(row[4]):
                yield f"{row[4]} {row[11].translate(HIRAGANA)}"


def write_texts(cache, work):
    """One file per kind: a line per paragraph, its runs of letters separated by spaces."""
    heldout = Heldout()
    names = [*KINDS, *(part + k for part in ("aside-", "fit-") for k in SET_ASIDE)]
    out = {k: open(os.path.join(work, k + ".txt"), "w", encoding="utf-8") for k in names}
    sizes = collections.Counter()

    def add(kind, text):
        if "-" in kind:
            text = " ".join(text.split())
            if not heldout.count(letters(text)) and letters(text) not in heldout.keys:
                out[kind].write(text + "\n")
            return
        runs = heldout.clean(unicodedata.normalize("NFC", text), kind)
        size = sum(map(len, runs))
        if size >= 2 and (KANA.search("".join(runs)) or kind in ("tatoeba", "names")):
            out[kind].write(" ".join(runs) + "\n")
            sizes[kind] += size

    readers = {"tatoeba": read_tatoeba, "spoken": read_spoken, "gv": read_gv, "names": read_names}
    for kind, reader in readers.items():
        for text in reader(cache):
            add(part_of(kind, text) if kind in SET_ASIDE else kind, text)
    for reader in (read_news(cache), read_aozora(cache, heldout), read_facts(cache)):
        for kind, text in reader:
            add(kind, text)
    for f in out.values():
        f.close()
    stats = {"letters": dict(sizes), "heldout_dropped": dict(sorted(heldout.dropped.items()))}
    with open(os.path.join(work, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f)
    log(stats)


# ------------------------------------------------------------------------------ fit.tsv --


def shuffled(text, rng):
    """(category, junk): the text as a wrong key or a wrong decoder leaves it."""
    way = rng.choice(("reversed", "reversed", "columnar", "railfence", "unicode_shift"))
    if way == "reversed":
        return way, text[::-1]
    if way == "columnar":
        columns = list(range(rng.randint(2, 8)))
        rng.shuffle(columns)
        return way, "".join(text[c::len(columns)] for c in columns)
    if way == "railfence":
        rails = rng.randint(2, 6)
        turn = 2 * rails - 2
        return way, "".join(c for r in range(rails) for i, c in enumerate(text) if r in (i % turn, turn - i % turn))
    step = rng.choice((-1, 1)) * rng.randint(1, 40)
    return way, "".join(chr(ord(c) + step) if RUN.fullmatch(c) else c for c in text)


def write_fit(work, path):
    """Sentences, short cuts and passages of the texts set aside for it, each with junk made
    from it, in the corpus's format."""
    rows = []
    for kind, wanted in FIT_TEXTS.items():
        rng = random.Random("gon-ja-fit-" + kind)  # NOSONAR - a fixed choice, not security
        with open(os.path.join(work, f"fit-{kind}.txt"), encoding="utf-8") as f:
            lines = f.read().split("\n")[:-1]
        rng.shuffle(lines)
        for line in lines[:wanted]:
            pieces = line.split(" ") if kind == "verse" else SENTENCE_END.split(line)
            pieces = [p.strip() for p in pieces if len(letters(p)) >= 2]
            if not pieces:
                continue
            first = rng.randrange(len(pieces))
            form = rng.choice(("sentence", "sentence", "sentence", "phrase", "paragraph"))
            if form == "paragraph" or kind == "verse":
                text = rng.choice(("", " ")).join(pieces[first:first + rng.randint(1, 6)])
            else:
                text = pieces[first]
            if form == "phrase":
                run = max(RUN.findall(text), key=len)
                size = rng.randint(2, 12)
                start = rng.randrange(max(1, len(run) - size + 1))
                text = run[start:start + size]
            text = text[:400]
            if len(letters(text)) * 2 < len(text) or len(text) < 2:
                continue
            rows.append(("pos", form, kind, text))
            way, junk = shuffled(text, rng)
            same = difflib.SequenceMatcher(None, text, junk, autojunk=False).find_longest_match()
            if same.size * 2 < len(text):
                rows.append(("neg", way, kind, junk))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# written by build.py: id, language, label, category, source, text\n")
        for i, (label, category, kind, text) in enumerate(rows):
            text = text.replace("\\", "\\\\")
            f.write(f"ja-fit-{i}\tja\t{label}\t{category}\t{kind}\t{text}\n")
    log(f"fit.tsv: {len(rows)} texts")
    return len(rows)


# ------------------------------------------------------------------------------- counts --


def count_kind(job):
    """Character n-grams of orders 1 to 3 over the letters of each paragraph, and the
    sequences of 2 to `word_chars` characters inside its runs."""
    path, longest = job
    grams = [collections.Counter() for _ in range(3)]
    pieces = collections.Counter()
    block = []

    def flush():
        # Paragraphs are joined by a break, which no kept n-gram contains
        s = "\n".join(b.replace(" ", "") for b in block)
        grams[0].update(s)
        grams[1].update(map("".join, zip(s, s[1:])))
        grams[2].update(map("".join, zip(s, s[1:], s[2:])))
        t = "\n".join(block)
        for n in range(2, longest + 1):
            pieces.update(t[i:i + n] for i in range(len(t) - n + 1))
        block.clear()

    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            block.append(line.rstrip("\n"))
            if i % 2000 == 0:
                flush()
            if len(pieces) > 6_000_000:
                for k in [k for k, n in pieces.items() if n < 2]:
                    del pieces[k]
    flush()
    for c in grams:
        for k in [k for k in c if "\n" in k]:
            del c[k]
    return grams, {k: n for k, n in pieces.items() if n >= 2 and " " not in k and "\n" not in k}


def load_counts(work, opt):
    total = [collections.Counter() for _ in range(3)]
    pieces = collections.Counter()
    for kind in KINDS:
        weight = opt["w_" + kind]
        if not weight:
            continue
        grams, found = cached(work, f"counts-{kind}-{opt['word_chars']}", count_kind,
                              (os.path.join(work, kind + ".txt"), opt["word_chars"]))
        for into, c in zip([*total, pieces], [*grams, found]):
            for k, n in c.items():
                into[k] += n * weight
    return total, pieces


def cached(work, name, function, job):
    import marshal  # only between runs of one Python

    path = os.path.join(work, name + ".cache")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return marshal.load(f)
    result = function(job)
    with open(path, "wb") as f:
        marshal.dump(tuple([dict(c) for c in x] if isinstance(x, list) else x for x in result), f)
    return result


# ------------------------------------------------------------------------------- tables --


class Evidence:
    """Smoothed log10 ratios of a character after its context: in Japanese against junk."""

    def __init__(self, grams, backward):
        self.grams = grams
        self.backward = backward
        self.total = sum(grams[0].values())
        self.p1 = {c: n / self.total for c, n in grams[0].items()}
        self.context = [None, collections.Counter(), collections.Counter()]
        self.types = [None, collections.Counter(), collections.Counter()]
        for k in (1, 2):
            for g, n in grams[k].items():
                self.context[k][g[:-1]] += n
                self.types[k][g[:-1]] += 1

    def forward(self, g, discount=0.75):
        if len(g) == 1:
            return self.p1[g]
        k = len(g) - 1
        tot = self.context[k].get(g[:-1], 0)
        lower = self.forward(g[1:])
        if not tot:
            return lower
        n = self.grams[k].get(g, 0)
        return max(n - discount, 0) / tot + min(1.0, discount * self.types[k][g[:-1]] / tot) * lower

    def junk(self, g):
        """P of the last character after the others in shuffled and reversed text."""
        own, share = self.p1[g[-1]], self.backward
        k = len(g) - 1
        behind = self.grams[k - 1].get(g[-2::-1], 0)
        if not behind:
            return own
        turned = max(self.grams[k].get(g[::-1], 0) - 0.75, 0) / behind
        return (1 - share) * own + share * min(1.0, turned)

    def score(self, g):
        return math.log10(self.forward(g) / self.junk(g))


def slot_of(gram, bits):
    """Where Pack::hashed looks an n-gram up: slot and fingerprint."""
    h = packlib.FNV_OFFSET
    for c in gram:
        h = packlib.fnv1a(struct.pack("<I", ord(c)), h)
    h = packlib.mix((h + len(gram)) & packlib.MASK64)
    return h & ((1 << bits) - 1), h >> 56


def ngram_tables(evidence, opt, scale=0.04):
    """Hashed tables in packlib.hashed_tables' layout. A slot goes to the n-gram whose
    presence in the table separates Japanese from junk the most."""
    grams, top = evidence.grams, opt["top"]
    miss = [0.0, opt["miss1"], opt["miss2"], opt["miss3"]]
    floor = -top
    kept = [{}, {}, {}, {}]

    def without(g):
        """What the reader makes of an n-gram that has no slot."""
        penalty = miss[len(g)]
        for i in range(1, len(g)):
            hit = kept[len(g) - i].get(g[i:])
            if hit is not None:
                return penalty + hit
            penalty += miss[len(g) - i]
        return penalty

    frequent = sorted(grams[0], key=lambda c: (-grams[0][c], c))[:200]
    tables, stats = [], []
    for k in (1, 2, 3):
        ranked = []
        if k == 1:
            ranked = [(-n, c, 0.0) for c, n in grams[0].items() if n >= MIN_COUNT]
        else:
            least = 1 if k == 2 else MIN_COUNT
            names = {g for g, n in grams[k - 1].items() if n >= least}
            if k == 2:
                names.update(a + b for a in frequent for b in frequent)
            for g in names:
                score = min(top, evidence.score(g))
                before = grams[k - 2].get(g[:-1], 0)
                surplus = grams[k - 1].get(g, 0) - before * evidence.junk(g)
                gain = surplus * (score - without(g))
                if gain > 0:
                    ranked.append((-gain, g, score))
        ranked.sort()
        bits = opt[f"bits{k}"]
        slots = [0] * (1 << bits)
        for _, g, score in ranked[:OFFER << bits]:
            slot, fingerprint = slot_of(g, bits)
            if not slots[slot]:
                q = min(255, max(1, round((top - score) / scale)))
                slots[slot] = fingerprint << 8 | q
                kept[k][g] = top - q * scale
        tables.append((bits, miss[k], struct.pack(f"<{len(slots)}H", *slots)))
        stats.append({"order": k, "wanted": len(ranked), "kept": len(kept[k])})
    log(stats)
    return (tables, floor), stats


# -------------------------------------------------------------------------------- words --

_split = {}


def split_lines(lines):
    """How often each word is used in the best split of the lines' runs."""
    table, longest, unknown = _split["table"], _split["longest"], -_split["unknown"]
    used = collections.Counter()
    for line in lines:
        for run in line.split():
            n = len(run)
            best, back = [0.0] + [-1e9] * n, [0] * (n + 1)
            for i in range(n):
                here = best[i]
                if here + unknown > best[i + 1]:
                    best[i + 1], back[i + 1] = here + unknown, i
                for j in range(i + 2, min(n, i + longest) + 1):
                    cost = table.get(run[i:j])
                    if cost is not None and here + cost > best[j]:
                        best[j], back[j] = here + cost, i
            while n:
                if n - back[n] > 1:
                    used[run[back[n]:n]] += 1
                n = back[n]
    return used


def word_list(work, pieces, evidence, opt, jobs):
    """{sequence: class}: starts from the frequent sequences and keeps the ones the best
    split of the training texts uses."""
    total, unknown = evidence.total, opt["unknown"]
    share = opt["backward"]

    def value(w, n):
        chance = 1.0
        for c in w:
            chance *= evidence.p1[c]
        turned = pieces.get(w[::-1], 0) / total
        return math.log10(n / total) - math.log10((1 - share) * chance + share * turned)

    def cost(w, score):
        return min(-1.0, max(-8.0, round((score - unknown * len(w)) * 2) / 2))

    scores = {w: value(w, n) for w, n in pieces.items() if n >= MIN_COUNT * 2 and not packlib.is_letter_run(w)}
    order = sorted((w for w in scores if scores[w] > 0.5), key=lambda w: (-pieces[w] * scores[w], w))
    table = {w: cost(w, scores[w]) for w in order[:opt["candidates"]]}
    lines = []
    for kind in KINDS:
        weight = opt["w_" + kind]
        with open(os.path.join(work, kind + ".txt"), encoding="utf-8") as f:
            text = f.read().split("\n")
        part = max(1, round(3 / weight)) if weight else 0
        lines += text[::part] if part else []
    _split.update(table=table, longest=opt["word_chars"], unknown=unknown)
    used = collections.Counter()
    with multiprocessing.get_context("fork").Pool(jobs) as pool:
        for c in pool.imap(split_lines, [lines[i:i + 4000] for i in range(0, len(lines), 4000)]):
            used.update(c)
    kept = sorted(used, key=lambda w: (-used[w] * scores[w], w))[:opt["max_words"]]
    log(f"words: {len(used)} used, {len(kept)} kept")
    return {w: round((-1.0 - c) * 2) + 1 for w, c in ((w, table[w]) for w in kept)}


# -------------------------------------------------------------------------------- build --


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(args, opt, work):
    if not os.path.exists(os.path.join(work, "stats.json")):
        write_texts(args.cache, work)
    examples = write_fit(work, os.path.join(args.out, "fit.tsv"))
    grams, pieces = load_counts(work, opt)
    evidence = Evidence(grams, opt["backward"])
    hashed, stats = ngram_tables(evidence, opt)
    words = word_list(work, pieces, evidence, opt, args.jobs)
    params = {"lambda": -opt["unknown"], "max_word_chars": opt["word_chars"], "seg_min_letters": 2,
              "rank_offset": opt["rank_offset"]}
    model = os.path.join(args.out, "model.bin")
    size = packlib.write_model(model, "ja", ["han", "kana"], params, hashed=hashed, words=words)
    with open(os.path.join(work, "stats.json"), encoding="utf-8") as f:
        texts = json.load(f)
    inputs = {} if args.counts_cache else {n: sha256(packlib.inside(args.cache, n)) for n in SOURCES}
    info = {"inputs": inputs, "options": opt, "texts": texts, "fit_examples": examples, "ngrams": stats,
            "words": len(words), "model_bytes": size, "model_sha256": sha256(model)}
    with open(os.path.join(args.out, "build.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    log(f"{model}: {size} bytes")


def main():
    parser = argparse.ArgumentParser(description="Builds the Japanese pack")
    parser.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", "data"))
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", default=HERE)
    parser.add_argument("--counts-cache")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--opt", action="append", default=[])
    args = parser.parse_args()
    if args.fetch:
        return fetch(args.cache)
    opt = dict(OPTIONS)
    for name, value in (o.split("=") for o in args.opt):
        opt[name] = type(opt[name])(value)
    if args.counts_cache:
        os.makedirs(args.counts_cache, exist_ok=True)
        return build(args, opt, args.counts_cache)
    with tempfile.TemporaryDirectory() as work:
        return build(args, opt, work)


if __name__ == "__main__":
    main()

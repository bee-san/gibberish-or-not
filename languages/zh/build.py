#!/usr/bin/env python3
"""Builds languages/zh/model.bin from the data cache. Deterministic.

    python3 languages/zh/build.py --fetch            # once: the sources into the data cache
    python3 languages/zh/build.py --fit-set          # fit.tsv (only when its rules change)
    python3 languages/zh/build.py [--cache DIR]      # model.bin, build.json
    python3 languages/zh/build.py --out DIR --counts-cache DIR --opt k=v ...   # experiments

Training sources (licences and versions in README.md here; train split only):

* Tatoeba Mandarin sentences of the contributors in the train split (CC BY 2.0 FR);
* everyday sentences and dialogues: Common Voice's own sentences (CC0), MASSIVE (CC BY 4.0),
  KdConv and CrossWOZ (Apache-2.0);
* Global Voices in Simplified and Traditional Chinese, from OPUS (CC BY 3.0);
* the articles of Chinese Wikinews (CC BY), without its lists of newspaper headlines;
* Chinese Project Gutenberg books (public domain in the USA), mostly classical and early
  vernacular prose, none of them a book of the corpus or one that shares text with a dev or
  test book.

Everything is counted in Simplified characters. The pack's FOLD section, from OpenCC's
dictionary (Apache-2.0), makes the reader do the same with a text in Traditional ones.

Model: hashed character n-grams (code points, Han only) and a word table, from segmenting the
texts with the dictionary of jieba (MIT). An n-gram's value isn't its log10 P but how much
likelier the character is after its context than anywhere, so rare characters don't count
against a text; it gets a slot when that says more than the shorter context does, over the
whole training text, rather than when it is merely frequent.
"""

import argparse
import bz2
import collections
import csv
import gzip
import hashlib
import heapq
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
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

DEFAULT_CACHE = "/local/home/skerraut/herd-synth3/shared/ciphey/data"
USER_AGENT = "gibberish-or-not-bench/1.0 (https://github.com/bee-san/gibberish-or-not; github@skerritt.blog)"

TATOEBA = "tatoeba-zh/cmn_sentences_detailed.tsv.bz2"
GV = {"s": "globalvoices-zh/zhs.txt.gz", "t": "globalvoices-zh/zht.txt.gz"}
WIKINEWS = "wikinews-zh/zhwikinews-20261201-pages-articles.xml.bz2"
JIEBA = "jieba-zh/dict.txt.big"
# Everyday sentences and dialogues, all written for the collection by its contributors
CROSSWOZ = "crosswoz-zh/train.json.zip"
KDCONV = [f"kdconv-zh/{d}.json" for d in ("film", "music", "travel")]
MASSIVE = ["massive-zh/zh-CN.jsonl", "massive-zh/zh-TW.jsonl"]
COMMONVOICE = [f"commonvoice-zh/{n}.txt" for n in (
    "zh-CN-cn", "zh-CN-sentence-collector", "zh-TW-chatlogs", "zh-TW-lms", "zh-TW-sentence-collector",
    "zh-TW-setences", "zh-TW-taipei_city_gov")]  # not wiki.zh-cn.txt: Wikipedia is a test source
GITHUB = "https://raw.githubusercontent.com"
OPENCC = "opencc-zh/TSCharacters.txt"
MASSIVE_URL = "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz"
CATALOG = "gutenberg-zh/pg_catalog.csv"
URLS = {
    TATOEBA: "https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences_detailed.tsv.bz2",
    GV["s"]: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/zhs.txt.gz",
    GV["t"]: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/zht.txt.gz",
    WIKINEWS: "https://dumps.wikimedia.org/zhwikinews/20261201/zhwikinews-20261201-pages-articles.xml.bz2",
    JIEBA: f"{GITHUB}/fxsjy/jieba/v0.42.1/extra_dict/dict.txt.big",
    CATALOG: "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv",
    CROSSWOZ: f"{GITHUB}/thu-coai/CrossWOZ/df82c9fdff91b9b130f2d6b89110d3870ba6260e/data/crosswoz/train.json.zip",
    **{rel: f"{GITHUB}/thu-coai/KdConv/653db76432de09a004ba708a68f8bbd5500e6bec/data/{d}/train.json"
       for rel, d in zip(KDCONV, ("film", "music", "travel"))},
    **{rel: f"{GITHUB}/common-voice/common-voice/913cb7a6eedc177d07eeef9b3ea3191072d5baaf/server/data/"
            + rel.split("/")[1].replace("-", "#", 1).replace("-", "/", 1).replace("#", "-")
       for rel in COMMONVOICE},
    OPENCC: f"{GITHUB}/BYVoid/OpenCC/ver.1.4.2/data/dictionary/TSCharacters.txt",
}
BOOK_URL = "https://www.gutenberg.org/cache/epub/{n}/pg{n}.txt"

# What `--opt` can change (README.md, "Model choices")
OPTIONS = {
    "bits1": 12, "bits2": 17, "bits3": 12,  # n-gram table sizes, log2 of the slots
    "load": 3.0,  # n-grams offered per slot, best first
    "discount": 0.75,
    "beta": 1.15,  # how much of a character's own log10 P is taken off its score
    "top": 4.0,  # the score (log10) that is stored as 0
    "miss2": -1.5, "miss3": 0.0,  # log10, added when a 2-gram or 3-gram has no slot
    "max_words": 24_000,
    "word_top": 4.0,  # log10 cost of a character outside known words (`lambda`)
    "max_word_chars": 4, "seg_min_letters": 2, "rank_offset": 5.5,
    "w_tatoeba": 8.0, "w_talk": 2.0, "w_gv": 1.0, "w_wikinews": 1.0, "w_books": 1.0,
}
KINDS = ("tatoeba", "talk", "gv", "wikinews", "books")
BOOK_CHARS = 1_500_000  # Han characters taken from one book, at most
SHARD_CHARS = 3_000_000
MIN_COUNT = 3

HAN = ("\u2e80-\u2fdf\u3005-\u3007\u3021-\u3029\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
       "\U00020000-\U0003134f")  # src/lang.rs, script::of
BMP_HAN = re.compile("[\u4e00-\u9fff]+")
HAN_RUN = re.compile(f"[{HAN}]+")
NOT_HAN = re.compile(f"[^{HAN}]+")
KANA_RE = re.compile("[\u3040-\u30fb\u30fd-\u30ff]")
SENTENCE = re.compile("(?<=[。！？!?；])")


def log(msg):
    sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")


# ------------------------------------------------------------------------------ sources --


def http_get(url, tries=5):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - network flakes: retry with backoff
            if i == tries - 1 or (isinstance(e, urllib.error.HTTPError) and e.code == 404):
                raise
            time.sleep(5 * (i + 1))


def fetch(cache):
    """Every source into the cache; a file that is there is kept."""
    def get(rel, url):
        path = packlib.inside(cache, rel)
        if os.path.exists(path):
            return
        data = http_get(url)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "wb") as f:  # NOSONAR - inside the cache
            f.write(data)
        os.rename(path + ".tmp", path)
        time.sleep(0.3)  # be polite to the servers

    for rel, url in URLS.items():
        get(rel, url)
    if not all(os.path.exists(packlib.inside(cache, rel)) for rel in MASSIVE):
        with tarfile.open(fileobj=io.BytesIO(http_get(MASSIVE_URL)), mode="r:gz") as tar:
            for rel in MASSIVE:
                path = packlib.inside(cache, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:  # NOSONAR - inside the cache
                    f.write(tar.extractfile(f"1.1/data/{os.path.basename(rel)}").read())
    for n in book_ids(cache) + book_ids(cache, fit=True):
        try:
            get(f"gutenberg-zh/pg{n}.txt", BOOK_URL.format(n=n))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            log(f"book {n}: no plain-text file")


def corpus_books():
    """The corpus's Chinese books by split, as book_split in bench/scripts/make_corpus.py."""
    with open(os.path.join(ROOT, "bench", "sources", "sources.json"), encoding="utf-8") as f:
        books = json.load(f)["gutenberg_books"]["zh"]
    k = len(books)
    n_dev, n_test = max(1, round(k * 0.2)), max(1, round(k * 0.2))
    return books[:k - n_dev - n_test], books[k - n_dev - n_test:]


def book_ids(cache, fit=False):
    """The Chinese `Text`s of the catalog that aren't in the corpus; `fit`: the corpus's train
    books, whose sentences are in fit.tsv and in the train split."""
    train, heldout = corpus_books()
    if fit:
        return train
    ids = set()
    with open(packlib.inside(cache, CATALOG), newline="", encoding="utf-8") as f:  # NOSONAR - inside the cache
        for r in csv.DictReader(f):
            if r["Type"] == "Text" and r["Language"].strip() == "zh":
                ids.add(int(r["Text#"]))
    return sorted(ids - set(heldout) - set(train))


# ---------------------------------------------------------- Traditional to Simplified --


def read_opencc(path):
    out = {}
    with open(path, encoding="utf-8") as f:  # NOSONAR - inside the cache
        for line in f:
            if line.startswith("#") or "\t" not in line:
                continue
            a, b = line.rstrip("\n").split("\t", 1)
            out[a] = b.split(" ")[0]
    return out


class Scripts:
    """`fold`: {code point: Simplified character}, one character at a time."""

    def __init__(self, cache):
        chars = read_opencc(packlib.inside(cache, OPENCC))
        self.table = {ord(k): v for k, v in chars.items() if len(k) == 1}
        # What the reader does with a character (packlib's `fold`), with the few chains
        # (A -> B -> C) followed to their end
        one = {k: v for k, v in chars.items() if k != v and len(v) == 1 and BMP_HAN.fullmatch(k + v)}
        for k in one:
            seen = {k}
            while one[k] in one and one[one[k]] not in seen:
                seen.add(one[k])
                one[k] = one[one[k]]
        self.fold = {ord(k): v for k, v in sorted(one.items()) if k != v}

    def key(self, text):
        """Leakage key: the letters, Simplified, so that a held-out text is found in both."""
        return packlib.letters_key(text).translate(self.table)


def han(text):
    return NOT_HAN.sub("", text)


def corpus_positives(splits):
    """The Chinese positives of the benchmark corpus's splits."""
    for split in splits:
        with open(os.path.join(ROOT, "bench", "corpus", "v1", f"{split}.tsv"), encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t", 5)
                if len(p) == 6 and p[1] == "zh" and p[2] == "pos":
                    yield p[5]


EVALUATION = ("dev", "test")


class Cleaner:
    """Drops the sentences of the corpus and of fit.tsv, foreign paragraphs and repeated lines.

    The train split's sentences are left out as well as dev's and test's: `gib-bench fit`
    learns the classifier's weights from them, and text that the n-grams have seen scores
    better than new text does."""

    def __init__(self, scripts, fit_texts=()):
        self.scripts = scripts
        self.heldout, self.evaluation = set(), set()
        for splits, extra, keys in ((EVALUATION, (), self.evaluation), (("train",), fit_texts, self.heldout)):
            for text in (*corpus_positives(splits), *extra):
                for s in (text, *SENTENCE.split(text)):
                    k = scripts.key(s)
                    if len(k) >= 8:
                        keys.add(k)
        self.heldout |= self.evaluation
        self.dropped = collections.Counter()

    def paragraph(self, text, kind):
        """The text without held-out sentences, or "" when it isn't Chinese."""
        n = len(han(text))
        if n < 2 or KANA_RE.search(text) or n * 2 < sum(c.isalpha() for c in text):
            self.dropped[f"{kind}: not Chinese or too short"] += 1
            return ""
        parts = []
        for s in SENTENCE.split(text):
            if self.scripts.key(s) in self.heldout:
                self.dropped[f"{kind}: sentence of the corpus or fit.tsv"] += 1
            else:
                parts.append(s)
        return "".join(parts)


def for_fit(user):
    """Whether a train contributor's sentences are for fit.tsv instead of the counts."""
    return hashlib.sha256(f"gon-zh-fit|{user}".encode()).digest()[0] < 26  # one in ten


def load_tatoeba(cache, fit=False):
    seen = set()
    with bz2.open(packlib.inside(cache, TATOEBA), "rt", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 4:
                continue
            user = p[3] if p[3] != "\\N" else "-"
            if packlib.tatoeba_split(user) == "train" and for_fit(user) == fit and p[2] not in seen:
                seen.add(p[2])
                yield p[2]


def load_talk(cache):
    """Each different line of Common Voice's own sentences, MASSIVE, KdConv and CrossWOZ."""
    def lines():
        for rel in COMMONVOICE:
            with open(packlib.inside(cache, rel), encoding="utf-8") as f:  # NOSONAR - inside the cache
                yield from f
        for rel in MASSIVE:
            with open(packlib.inside(cache, rel), encoding="utf-8") as f:  # NOSONAR - inside the cache
                for line in f:
                    yield json.loads(line)["utt"]
        for rel in KDCONV:
            with open(packlib.inside(cache, rel), encoding="utf-8") as f:  # NOSONAR - inside the cache
                for talk in json.load(f):
                    yield from (m["message"] for m in talk["messages"])
        with zipfile.ZipFile(packlib.inside(cache, CROSSWOZ)) as z:
            for talk in json.loads(z.read("train.json")).values():
                yield from (m["content"] for m in talk["messages"])

    seen = set()
    for line in lines():
        line = line.strip()
        if line not in seen:
            seen.add(line)
            yield line


def load_gv(cache, script):
    """Lines (sentences or clauses) of one script, repeated ones once, 8 to a paragraph."""
    seen, block = set(), []
    with gzip.open(packlib.inside(cache, GV[script]), "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line in seen:
                continue
            seen.add(line)
            block.append(line)
            if len(block) == 8:
                yield "\n".join(block)
                block = []
    if block:
        yield "\n".join(block)


WIKI_JUNK = re.compile(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>|<gallery.*?</gallery>|<table.*?</table>|\{\|.*?\|\}|<[^>]+>",
                       re.S)
WIKI_LINK = re.compile(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]")
WIKI_FILE = re.compile(r"\[\[(?:File|Image|Category|文件|檔案|档案|圖像|图像|分類|分类)\s*:[^\[\]]*(?:\[\[[^\[\]]*\]\][^\[\]]*)*\]\]", re.I)
WIKI_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
# -{zh-hans:X;zh-hant:Y}-: the first version of a word written differently by region
WIKI_VARIANT = re.compile(r"-\{(?:[^{};:]*:)?([^{};]*)[^{}]*\}-")
WIKI_SOURCES = re.compile(r"^=+\s*(?:消息[來来]源|[資资]料[來来]源|[來来]源|外部[連链鏈][結结接]|相[關关]新[聞闻]|[參参][考見见].*?)\s*=+\s*$", re.M)


def load_wikinews(cache):
    """The prose of the articles, without templates, sources and lists of headlines."""
    def unescape(s):
        return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&")

    page, on = [], False
    with bz2.open(packlib.inside(cache, WIKINEWS), "rt", encoding="utf-8") as f:
        for line in f:
            if "<page>" in line:
                page, on = [], True
            elif "</page>" in line and on:
                on = False
                xml = "".join(page)
                title = re.search(r"<title>(.*?)</title>", xml)
                body = re.search(r"<text[^>]*>(.*?)</text>", xml, re.S)
                if "<ns>0</ns>" not in xml or "<redirect" in xml or not body or not title:
                    continue
                if re.search("[報报][紙纸][頭头][條条]|[頭头][條条]新[聞闻]", title.group(1)):
                    continue
                t = unescape(unescape(body.group(1)))
                t = WIKI_JUNK.sub("", t)
                t = WIKI_SOURCES.split(t)[0]
                for _ in range(4):
                    t = WIKI_TEMPLATE.sub("", t)
                t = WIKI_LINK.sub(r"\1", WIKI_FILE.sub("", t))
                t = WIKI_VARIANT.sub(r"\1", t)
                t = re.sub(r"\[https?://\S*\s*([^\]]*)\]|https?://\S+|'{2,}", r"\1", t)
                for para in t.split("\n"):
                    para = para.strip()
                    if len(para) >= 15 and para[0] not in "=*#|{}!:;":
                        yield para
            elif on:
                page.append(line)


def load_books(cache, cleaner, info, part=0, fit=False):
    """Up to BOOK_CHARS characters of each book, from a fixed-seed run of paragraphs."""
    held = sorted(k for k in cleaner.evaluation if len(k) >= 10)
    for n in book_ids(cache, fit)[part::1 if fit else PARTS["books"]]:
        rel = f"gutenberg-zh/pg{n}.txt"
        path = packlib.inside(cache, rel)
        if not os.path.exists(path):
            info["skipped"].append([n, "no plain-text file"])
            continue
        with open(path, "rb") as f:  # NOSONAR - inside the cache
            if b"COPYRIGHTED Project Gutenberg" in f.read(8000):
                info["skipped"].append([n, "copyrighted"])
                continue
        body = packlib.gutenberg_body(path)
        whole = cleaner.scripts.key(han(body))
        if len(whole) < 500 or len(KANA_RE.findall(body)) > 0.01 * len(whole):
            info["skipped"].append([n, "not Chinese or too short"])
            continue
        shared = sum(k in whole for k in held)
        if shared >= 3:
            info["skipped"].append([n, f"shares {shared} sentences with dev or test"])
            continue
        paras = ["".join(b.split()) for b in re.split(r"\n\s*\n", body)]
        paras = [p for p in paras if len(p) >= 15]
        if not paras:
            info["skipped"].append([n, "no paragraphs"])
            continue
        rng = random.Random(f"gon-zh-book-{n}")  # NOSONAR - fixed seed for a reproducible sample, not security
        start, taken = rng.randrange(len(paras)), 0
        for i in range(len(paras)):
            p = paras[(start + i) % len(paras)]
            p = p[:BOOK_CHARS - taken]
            taken += len(p)
            yield p
            if taken >= BOOK_CHARS:
                break
        info["used"].append(n)


# ----------------------------------------------------------------------------- counting --


class Segmenter:
    """The most probable split into words of jieba's dictionary (unknown characters alone)."""

    def __init__(self, cache, fold):
        freq = {}
        with open(packlib.inside(cache, JIEBA), encoding="utf-8") as f:  # NOSONAR - inside the cache
            for line in f:
                p = line.split(" ")
                w = p[0].translate(fold)
                if len(p) >= 2 and len(w) <= 8 and HAN_RUN.fullmatch(w):
                    freq[w] = max(freq.get(w, 1), int(p[1]))
        total = sum(freq.values())
        self.logp = {w: math.log(n / total) for w, n in freq.items()}
        self.floor = math.log(0.1 / total)
        # Longest word starting with each two characters
        self.reach = {}
        for w in freq:
            if len(w) >= 2:
                k = w[:2]
                self.reach[k] = max(self.reach.get(k, 0), len(w))

    def __call__(self, run, out):
        n = len(run)
        best, back = [0.0] * (n + 1), [0] * (n + 1)
        logp, reach, floor = self.logp, self.reach, self.floor
        for i in range(n - 1, -1, -1):
            b, e = logp.get(run[i], floor) + best[i + 1], i + 1
            for j in range(i + 2, min(n, i + reach.get(run[i:i + 2], 0)) + 1):
                lp = logp.get(run[i:j])
                if lp is not None and lp + best[j] > b:
                    b, e = lp + best[j], j
            best[i], back[i] = b, e
        i = 0
        while i < n:
            out[run[i:back[i]]] += 1
            i = back[i]


FIT_SIZES = {"tatoeba": 1300, "books": 800, "wikinews": 250, "gv": 150}
# Longer texts (60 to 400 characters), and as many of them with Latin names in them: the
# corpus's train split has few of either
FIT_LONG = {"wikinews": 200, "gv": 200}
LATIN_RUN = re.compile("[A-Za-z]{4}")


def fit_texts():
    """The positives of fit.tsv."""
    with open(os.path.join(HERE, "fit.tsv"), encoding="utf-8") as f:
        return [p[5] for p in (line.rstrip("\n").split("\t", 5) for line in f) if len(p) == 6 and p[2] == "pos"]


def write_fit_set(cache):
    """fit.tsv: texts of the training sources that the counts leave out (the corpus's train
    books, one train contributor in ten, sentences and paragraphs of the news), with the junk
    the corpus's generators make of them, for the classifier's weights."""
    sys.path.insert(0, os.path.join(ROOT, "bench", "scripts"))
    import make_corpus

    scripts = Scripts(cache)
    cleaner = Cleaner(scripts)
    books = {"used": [], "skipped": []}
    sources = {"tatoeba": lambda: load_tatoeba(cache, fit=True), "wikinews": lambda: load_wikinews(cache),
               "books": lambda: load_books(cache, cleaner, books, fit=True),
               "gv": lambda: (t for script in "st" for t in load_gv(cache, script))}
    rows, seen = [], set()

    def add(category, kind, text, rng):
        rows.append(("pos", category, kind, text))
        for cat, make in make_corpus.junk_generators("zh", text, rng):
            junk = make_corpus.norm_ws(make(text))
            label, cat = make_corpus.junk_label(text, junk, cat)
            if cat in ("reversed", "railfence", "columnar") and label == "neg" and junk != text:
                rows.append((label, cat, kind, junk))

    for kind, size in FIT_SIZES.items():
        rng = random.Random(f"gon-zh-fit-{kind}")  # NOSONAR - fixed seed for a reproducible sample, not security
        pool, long = [], []
        for t in sources[kind]():
            t = cleaner.paragraph(unicodedata.normalize("NFC", t), kind)
            joined = make_corpus.norm_ws(t)
            if 60 <= len(joined) <= 400:
                long.append(joined)
            pool.extend(s for s in map(make_corpus.norm_ws, SENTENCE.split(t)) if make_corpus.good_sentence(s, "zh"))
        rng.shuffle(pool)
        taken = 0
        for latin in (False, True):
            texts = [t for t in long if bool(LATIN_RUN.search(t)) == latin]
            for t in rng.sample(texts, min(len(texts), FIT_LONG.get(kind, 0))):
                seen.update(scripts.key(s) for s in SENTENCE.split(t))
                add("paragraph", kind, t, rng)
        for s in pool:
            if taken == size:
                break
            if scripts.key(s) in seen:
                continue
            seen.add(scripts.key(s))
            taken += 1
            texts = [("sentence", s)]
            runs = re.findall(f"[{HAN}]{{2,}}", s)
            if runs and rng.random() < 0.35:
                run = rng.choice(runs)
                n = min(len(run), rng.randint(2, 8))
                i = rng.randint(0, len(run) - n)
                texts.append(("phrase", run[i:i + n]))
            for category, text in texts:
                add(category, kind, text, rng)
    with open(os.path.join(HERE, "fit.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# written by build.py --fit-set: id<TAB>lang<TAB>label<TAB>category<TAB>source<TAB>text\n")
        for i, (label, category, kind, text) in enumerate(rows):
            f.write(f"zh-fit-{i}\tzh\t{label}\t{category}\t{kind}\t{make_corpus.escape(text)}\n")
    log(f"fit.tsv: {len(rows)} texts")


PARTS = {"tatoeba": 1, "talk": 1, "gv": 2, "wikinews": 1, "books": 8}
_state = {}


def count_part(job):
    """Counts one part of one source kind into `work`: words, and n-grams of order 1-3 as
    sorted shards."""
    cache, work, kind, part = job
    if not _state:
        scripts = Scripts(cache)
        _state.update(scripts=scripts, cleaner=Cleaner(scripts, fit_texts()), segment=Segmenter(cache, scripts.fold))
    scripts, cleaner, segment = _state["scripts"], _state["cleaner"], _state["segment"]
    cleaner.dropped = collections.Counter()
    books = {"used": [], "skipped": []}

    def texts():
        source = {"tatoeba": lambda: load_tatoeba(cache), "talk": lambda: load_talk(cache),
                  "gv": lambda: load_gv(cache, "st"[part]), "wikinews": lambda: load_wikinews(cache),
                  "books": lambda: load_books(cache, cleaner, books, part)}[kind]
        for t in source():
            t = cleaner.paragraph(unicodedata.normalize("NFC", t), kind)
            if t:
                yield t

    words, chars, shards = collections.Counter(), 0, 0
    grams, size = [collections.Counter() for _ in range(3)], 0

    def flush():
        for k, c in enumerate(grams, 1):
            with open(os.path.join(work, f"{kind}-{part}-{shards}-{k}.tsv"), "w", encoding="utf-8") as f:
                for g in sorted(c):
                    f.write(f"{g}\t{c[g]}\n")
            c.clear()

    for t in texts():
        t = t.translate(scripts.fold)
        for run in HAN_RUN.findall(t):
            segment(run, words)
        s = han(t)
        grams[0].update(s)
        grams[1].update(map("".join, zip(s, s[1:])))
        grams[2].update(map("".join, zip(s, s[1:], s[2:])))
        size += len(s)
        chars += len(s)
        if size >= SHARD_CHARS:
            flush()
            shards, size = shards + 1, 0
    flush()
    with open(os.path.join(work, f"words-{kind}-{part}.tsv"), "w", encoding="utf-8") as f:
        for w in sorted(words):
            f.write(f"{w}\t{words[w]}\n")
    log(f"{kind} {part}: {chars} characters, {shards + 1} shards")
    return {"kind": kind, "part": part, "han_characters": chars, "tokens": sum(words.values()),
            "shards": shards + 1, "dropped": dict(sorted(cleaner.dropped.items())), "books": books}


def count_all(cache, work, jobs):
    todo = [(cache, work, kind, part) for kind in KINDS for part in range(PARTS[kind])]
    with multiprocessing.Pool(jobs) as pool:
        parts = pool.map(count_part, todo, chunksize=1)
    info = {"han_characters": collections.Counter(), "tokens": collections.Counter(), "dropped": collections.Counter(),
            "books": {k: sorted(b for p in parts for b in p["books"][k]) for k in ("used", "skipped")},
            "shards": [[p["kind"], p["part"], i] for p in parts for i in range(p["shards"])]}
    for p in parts:
        info["han_characters"][p["kind"]] += p["han_characters"]
        info["tokens"][p["kind"]] += p["tokens"]
        info["dropped"].update(p["dropped"])
    with open(os.path.join(work, "info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f)


def merged(work, info, order, opt):
    """(n-gram, weighted count, count of its context, distinct n-grams of its context), in
    code point order, for every n-gram seen MIN_COUNT times (weighted) or more."""
    def lines(kind, part, shard):
        w = opt[f"w_{kind}"]
        with open(os.path.join(work, f"{kind}-{part}-{shard}-{order}.tsv"), encoding="utf-8") as f:
            for line in f:
                g, n = line.rstrip("\n").split("\t")
                yield g, int(n) * w

    streams = [lines(*shard) for shard in info["shards"] if opt[f"w_{shard[0]}"]]
    group, ctx, tot, types = [], None, 0, 0
    last, acc = None, 0

    def close():
        return [(g, n, tot, types) for g, n in group if n >= MIN_COUNT]

    for g, n in heapq.merge(*streams):
        if g == last:
            acc += n
            continue
        if last is not None:
            group.append((last, acc))
            tot += acc
            types += 1
        if g[:-1] != ctx:
            yield from close()
            group, ctx, tot, types = [], g[:-1], 0, 0
        last, acc = g, n
    if last is not None:
        group.append((last, acc))
        tot += acc
        types += 1
    yield from close()


# -------------------------------------------------------------------------------- model --


def slot_of(gram, bits):
    """The slot and fingerprint the reader (Pack::hashed) looks an n-gram up by."""
    h = packlib.FNV_OFFSET
    for c in gram:
        h = packlib.fnv1a(struct.pack("<I", ord(c)), h)
    h = packlib.mix((h + len(gram)) & packlib.MASK64)
    return h & ((1 << bits) - 1), h >> 56


def ngram_tables(work, info, opt, scale=0.04):
    """The hashed tables, as packlib.hashed_tables lays them out, but with other values: how
    much likelier the character is after its context than anywhere (`beta` = 1: pointwise
    mutual information), and with a slot for the n-grams that tell text from shuffled text
    best. Returns them, their statistics and the characters' log10 P."""
    tables, stats, unigram = [], [], {}
    kept = [{}]  # per order: the score the tables give for the n-grams that got a slot
    below = {}  # the smoothed log10 P of the order below
    miss = [0.0, 0.0, opt["miss2"], opt["miss3"]]
    beta, top, discount = opt["beta"], opt["top"], opt["discount"]
    floor = 0.0

    def quantise(score):
        return min(255, max(1, round((top - score) / scale)))

    def reader(g):
        """The score the reader gives an n-gram: its slot's, or a shorter context's."""
        penalty = 0.0
        while g:
            hit = kept[len(g)].get(g) if len(g) < len(kept) else None
            if hit is not None:
                return hit + penalty
            penalty += miss[len(g)]
            g = g[1:]
        return floor + penalty

    for k in (1, 2, 3):
        bits = opt[f"bits{k}"]
        cand, probs = [], {}
        for g, n, tot, types in merged(work, info, k, opt):
            if k == 1:
                floor = (1 - beta) * math.log10(0.5 / tot) + opt["miss2"]
                probs[g] = unigram[g] = lp = math.log10(n / tot)
                cand.append((-n, g, (1 - beta) * lp))
                continue
            own = unigram.get(g[-1])
            if own is None:
                continue
            lower = below.get(g[1:], own)
            p = max(n - discount, 0) / tot + discount * types / tot * 10 ** lower
            probs[g] = lp = math.log10(p)
            score = lp - beta * own
            # How often more than in shuffled text it is seen, times what its slot changes
            gain = n * (1 - 10 ** min(0.0, lower - lp)) * (min(score, top) - reader(g[1:]) - miss[k])
            if gain > 0:
                cand.append((-gain, g, score))
        cand.sort()
        slots, got = [0] * (1 << bits), {}
        for _, g, score in cand[:int((1 << bits) * opt["load"])]:
            slot, fp = slot_of(g, bits)
            if slots[slot] == 0:
                q = quantise(score)
                slots[slot] = (fp << 8) | q
                got[g] = top - q * scale
        kept.append(got)
        below = probs
        tables.append((bits, miss[k], b"".join(struct.pack("<H", v) for v in slots)))
        stats.append({"order": k, "candidates": len(cand), "kept": len(got)})
        log(f"order {k}: {stats[-1]}")
    return (tables, floor - top), stats, unigram


def word_list(work, info, unigram, opt):
    """{word: class}: the words that are the best evidence, each with a class that says how
    much likelier it is than its characters side by side by chance."""
    counts, tokens = collections.Counter(), 0
    for kind, part in sorted({(k, p) for k, p, _ in info["shards"]}):
        w = opt[f"w_{kind}"]
        if not w:
            continue
        with open(os.path.join(work, f"words-{kind}-{part}.tsv"), encoding="utf-8") as f:
            for line in f:
                word, n = line.rstrip("\n").split("\t")
                counts[word] += int(n) * w
                tokens += int(n) * w
    ranked = []
    for w, n in counts.items():
        if not 2 <= len(w) <= opt["max_word_chars"]:
            continue
        if n < MIN_COUNT or packlib.is_letter_run(w) or any(c not in unigram for c in w):
            continue
        score = math.log10(n / tokens) - sum(unigram[c] for c in w)
        if score > 0:
            ranked.append((-n * score, w, score - opt["word_top"] * len(w)))
    ranked.sort()
    # packlib.CLASS_LOGP: class c stands for -1.0 - 0.5 * (c - 1)
    return {w: min(15, max(1, round((-1.0 - v) / 0.5) + 1)) for _, w, v in ranked[:opt["max_words"]]}, len(counts)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - inside the cache
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", DEFAULT_CACHE))
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--fit-set", action="store_true", help="write fit.tsv (before the counts)")
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--counts-cache", help="keep the counts here between runs (default: a temporary directory)")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--opt", action="append", default=[], metavar="NAME=VALUE")
    args = ap.parse_args()
    if args.fetch:
        fetch(args.cache)
        return
    if args.fit_set:
        write_fit_set(args.cache)
        return
    opt = dict(OPTIONS)
    for o in args.opt:
        k, v = o.split("=", 1)
        opt[k] = type(OPTIONS[k])(v)

    if args.counts_cache:
        work = args.counts_cache
        os.makedirs(work, exist_ok=True)
        build(args, opt, work)
    else:
        import tempfile

        with tempfile.TemporaryDirectory() as work:
            build(args, opt, work)


def build(args, opt, work):
    if not os.path.exists(os.path.join(work, "info.json")):
        count_all(args.cache, work, args.jobs)
    with open(os.path.join(work, "info.json"), encoding="utf-8") as f:
        info = json.load(f)
    hashed, stats, unigram = ngram_tables(work, info, opt)
    classes, distinct = word_list(work, info, unigram, opt)
    params = {"lambda": -opt["word_top"], "max_word_chars": opt["max_word_chars"],
              "seg_min_letters": opt["seg_min_letters"], "rank_offset": opt["rank_offset"]}
    out = os.path.join(args.out, "model.bin")
    # Kana is in the scripts so that Japanese counts as foreign letters
    size = packlib.write_model(out, "zh", ["han", "kana"], params, hashed=hashed, words=classes,
                               fold={chr(k): v for k, v in Scripts(args.cache).fold.items()})
    rels = sorted([*URLS, *MASSIVE]) + [f"gutenberg-zh/pg{n}.txt" for n in info["books"]["used"]]
    result = {
        "inputs": [[rel, sha256_file(packlib.inside(args.cache, rel))] for rel in rels],
        "options": opt,
        "stats": {k: v for k, v in info.items() if k != "books"},
        "books_skipped": info["books"]["skipped"],
        "ngrams": stats,
        "distinct_words": distinct,
        "words_kept": len(classes),
        "model_bytes": size,
        "model_sha256": sha256_file(out),
    }
    with open(os.path.join(args.out, "build.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("inputs", "books_skipped")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

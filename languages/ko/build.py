#!/usr/bin/env python3
"""Builds languages/ko/model.bin and fit.tsv from the data cache. Deterministic.

    python3 languages/ko/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/ko/build.py [--cache DIR]          # model.bin, build.json, fit.tsv

Sources (README.md here has URLs, licences and what was used): Tatoeba sentences of the
contributors in the train split, Voice of America's Korean news (Multilingual Open Text),
Global Voices, Korean Wikinews, public-domain books on Korean Wikisource, Common Voice's
sentences, MASSIVE, the names in Wikidata, and two sets of everyday Korean, songys/Chatbot_data and the NSMC film
reviews. Left out are the sentences of the Korean dev and test texts of the benchmark
corpus (`packlib.heldout_keys`), the Tatoeba sentences its train samples were made from
(`corpus_ids`), and one in eight Wikinews articles and Global Voices lines (`held_back`),
which README.md measures the pack on.

Model (the choices compared on dev are in README.md; `--opt key=value` overrides them):

* hashed 2-grams over Hangul syllables, over the letters of each text with everything else
  removed, as the library scores them. The tables hold the n-grams that change the score
  most (`tables_of`), not simply the most frequent ones;
* words: runs of Hangul letters (an eojeol, or the part of one beside a number or a Latin
  word), the most frequent of a weighted mixture of the sources that fit the size budget;
* suffixes: the particles and endings of `PARTICLES`. A word that is a listed one and a
  particle (`눈보라` + `가`) isn't listed itself, unless it is more frequent than that.

fit.tsv has more examples for the weights of the classifier (`gib-bench fit`): sentences of
every source, set aside before counting, whole and in pieces (`examples_of`).

`--counts-cache DIR` keeps the counts between experiments. Standard library only.
"""

import argparse
import bz2
import collections
import csv
import gzip
import hashlib
import html
import io
import json
import math
import os
import pickle
import random
import re
import struct
import sys
import tarfile
import time
import unicodedata
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

DEFAULT_CACHE = os.environ.get("GON_DATA_DIR", os.path.join(ROOT, "data"))
USER_AGENT = "gibberish-or-not-ko-pack/1.0 (https://github.com/bee-san/gibberish-or-not; github@skerritt.blog)"

CV_COMMIT = "5c3af468d1480b984b585c29069efae1315c387c"
CHATBOT_COMMIT = "4cf20d13fc46f5037fd1c531cd566e2dd9f72974"
NSMC_COMMIT = "cc0670e872d4ac27bfe36c87456783004b39ef6c"

# kind -> (file in the cache, URL, sha256, licence)
# All Korean labels in Wikidata. The service answers with the labels of the day, so only the
# file in the cache has the sha256 below.
NAMES_QUERY = """PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> SELECT ?s ?l WHERE { ?s rdfs:label ?l . FILTER(LANG(?l) = "ko") }"""

SOURCES = {
    "tatoeba": (
        "tatoeba-20261219/kor_sentences_detailed.tsv.bz2",
        "https://downloads.tatoeba.org/exports/per_language/kor/kor_sentences_detailed.tsv.bz2",
        "f1700103f9d787734540cee195c8debf23cf56e6d7ad172c11f040770db0ce65",
        "CC BY 2.0 FR"),
    "voa": (
        "mot-ko/kor_voakorea-v1.11.tgz",
        "https://github.com/bltlab/mot/releases/download/v1.11/kor_voakorea.tgz",
        "4b1ba8d20a46e491dbc21daee8951b6868391994c16d4cee2a5f4d6fe0d569a0",
        "public domain (Voice of America); collection CC BY 4.0"),
    "globalvoices": (
        "globalvoices-ko/GlobalVoices-v2018q4-mono-ko.txt.gz",
        "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/ko.txt.gz",
        "a3e62ef37dc98927ec3d8330d3529b9fe4dacd2ddd4d5efb461f4420ebc28c0d",
        "CC BY 3.0"),
    "wikinews": (
        "wikinews-ko/kowikinews-20261201-pages-articles.xml.bz2",
        "https://dumps.wikimedia.org/kowikinews/20261201/kowikinews-20261201-pages-articles.xml.bz2",
        "fc7d159f1e938e466ff7af5902a5a67417b51a35ba0dcf17d54193b72c72bdc9",
        "CC BY 2.5"),
    "books": (
        "wikisource-ko/kowikisource-20261201-pages-articles.xml.bz2",
        "https://dumps.wikimedia.org/kowikisource/20261201/kowikisource-20261201-pages-articles.xml.bz2",
        "a86933b109a409c7ce254f8fa64482b466837b7306bfc0e7c6e958ba0dbfcb0b",
        "public domain: authors who died 50 or 70 years ago (Wikisource's PD-old-50, PD-old-70)"),
    "names": (
        "wikidata-ko/labels-20261225.tsv",
        "https://qlever.dev/api/wikidata?" + urllib.parse.urlencode({"query": NAMES_QUERY, "action": "tsv_export"}),
        "9bc553779840fab9fe8d0be9d5aba6ea9df72aa554b634823fd03d4f855d53d6",
        "CC0"),
    "commonvoice": (
        f"commonvoice-ko/sentence-collector-{CV_COMMIT}.txt",
        f"https://raw.githubusercontent.com/common-voice/common-voice/{CV_COMMIT}/server/data/ko/sentence-collector.txt",
        "75be2666283aa11750903644eb0dfae9994ffe1ecbac20fc4e0d607aed5ffd1d",
        "CC0"),
    "massive": (
        "massive-ko/amazon-massive-dataset-1.1.tar.gz",
        "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
        "4cba5faa11c71437928e17cb1b9b3d8b8e727e7ea363a3a9a8045e19c0491577",
        "CC BY 4.0"),
    "chatbot": (
        f"chatbot-ko/ChatbotData-{CHATBOT_COMMIT}.csv",
        f"https://raw.githubusercontent.com/songys/Chatbot_data/{CHATBOT_COMMIT}/ChatbotData.csv",
        "287eb129695b577321c80ad397bb3c2279164d4ca577874d129fd3db5b30afe2",
        "MIT"),
    "nsmc": (
        f"nsmc-ko/ratings-{NSMC_COMMIT}.txt",
        f"https://raw.githubusercontent.com/e9t/nsmc/{NSMC_COMMIT}/ratings.txt",
        "7d1d8e66323eb5a64feb2e299178f58827d8302111c434195dfeef48506e1256",
        "CC0"),
}

# One sentence in so many of each source is for fit.tsv: some 250 of each. None of the names:
# with them, dev recall of single words fell from 87 to 78% at Medium
SET_ASIDE = {"tatoeba": 47, "voa": 2600, "globalvoices": 43, "wikinews": 36, "books": 2200, "commonvoice": 26,
             "massive": 44, "chatbot": 79, "nsmc": 1060}

# The shipped model's choices (README.md, "Model choices")
DEFAULTS = {
    # Each source's share of the n-gram and word statistics
    "w_tatoeba": 3.0,
    "w_voa": 3.0,
    "w_globalvoices": 1.0,
    "w_wikinews": 1.0,
    "w_books": 1.0,
    "w_names": 1.0,
    "w_commonvoice": 2.0,
    "w_massive": 1.0,
    "w_chatbot": 4.0,
    "w_nsmc": 2.0,
    # Every n-th document of Voice of America
    "voa_every": 4,
    # Slots per n-gram order: 2^bits, 2 bytes each; how full they may be
    "bits": "12,15",
    "load": 0.9,
    "discount": 0.75,
    "backoff": -0.8,
    "min_count": 3,
    "rank_offset": 3.0,
    # Words: 0 is as many as fit the size budget
    "max_words": 0,
    "min_word_count": 4,
    "lambda": -3.2,
    "max_word_chars": 10,
    "seg_min_letters": 4,
    # A particle's cost (log10), the shortest word before one, and how much worse (log10)
    # word + particle may be than the word they make for that one not to be listed
    "suffix_cost": -0.7,
    "stem_min": 2,
    "prune": 0.5,
}
PARAMS = ("lambda", "max_word_chars", "seg_min_letters", "rank_offset")
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~3.5 KB
MODEL_BUDGET = 409_600 - 3_900
SCALE = 0.04
COUNT_ORDER = 2

HANGUL = "\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af"
HANGUL_RUN = re.compile(f"[{HANGUL}]+")
SYLLABLE = re.compile("[\uac00-\ud7a3]")
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")


# ------------------------------------------------------------------------- sources --

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - callers pass packlib.inside(cache, ...) paths
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(cache):
    """Downloads the sources that aren't in the cache (it is write-once)."""
    for kind, (rel, url, sha, _) in SOURCES.items():
        path = packlib.inside(cache, rel)
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - inside the cache
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            tmp = path + f".tmp{os.getpid()}"
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:  # NOSONAR - as above
                for chunk in iter(lambda: r.read(1 << 20), b""):
                    f.write(chunk)
            os.rename(tmp, path)  # NOSONAR - inside the cache
            time.sleep(1.0)
        got = sha256_file(path)
        print(f"{kind}: {rel} {'ok' if got == sha else 'DIFFERS: ' + got}")


def corpus_ids():
    """The Tatoeba sentences that the train split's Korean samples were made from."""
    with open(os.path.join(ROOT, "bench", "corpus", "v1", "train.tsv"), encoding="utf-8", newline="\n") as f:
        rows = [line.split("\t", 5) for line in f if "\tko\t" in line]
    return {row[4].split(":")[1] for row in rows if row[4].startswith("tatoeba:")}


def tatoeba(path, _opt):
    """The contributors in the train split, without the sentences the classifier is fitted
    on: a model that has counted those knows all their words, and the classifier would
    expect as much of every text."""
    fitted_on = corpus_ids()
    with bz2.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 4 and parts[0] not in fitted_on \
                    and packlib.tatoeba_split(parts[3] if parts[3] != "\\N" else "-") == "train":
                yield parts[2]


def voa(path, opt):
    """Title and paragraphs of every n-th document, in the archive's order; the paragraphs
    of a document only once (VOA repeats captions and leads)."""
    with tarfile.open(path) as tar:
        n = 0
        for member in tar:
            if not member.name.endswith(".json"):
                continue
            n += 1
            if n % opt["voa_every"]:
                continue
            doc = json.load(tar.extractfile(member))
            yield from dict.fromkeys([doc.get("title") or ""] + (doc.get("paragraphs") or []))


def held_back(key):
    """One in eight Wikinews articles and Global Voices lines isn't trained on: README.md
    measures the pack on them."""
    return hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()[-1] % 8 == 0


def globalvoices(path, _opt):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if not held_back(line):
                yield line


WIKI_MARKUP = [
    (re.compile(r"<ref[^>/]*>.*?</ref>|<!--.*?-->", re.S), " "),
    (re.compile(r"\{\|.*?\|\}", re.S), " "),
    (re.compile(r"\{\{[^{}]*\}\}"), " "),
    (re.compile(r"\{\{[^{}]*\}\}"), " "),
    (re.compile(r"\[\[(?:[^\[\]|:]*:)[^\[\]]*\]\]"), " "),
    (re.compile(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]"), r"\1"),
    (re.compile(r"\[https?://\S+ ?([^\]]*)\]|https?://\S+"), r"\1"),
    (re.compile(r"<[^>]+>"), " "),
    (re.compile(r"'{2,}|^[=*#:;| ]+|=+ *$", re.M), ""),
]


def wiki_pages(path):
    """(title, wikitext) of the articles (namespace 0) of a dump, one at a time."""
    title, buf = "", None
    with bz2.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if buf is None:
                if "<title>" in line:
                    title = html.unescape(line.split("<title>")[1].split("</title>")[0])
                elif "<ns>" in line:
                    article = "<ns>0</ns>" in line
                if "<text" not in line:
                    continue
                line = line[line.index("<text"):]
                buf = [line[line.index(">") + 1:]]
            else:
                buf.append(line)
            if "</text>" in line or "/>" in line and len(buf) == 1 and not buf[0].strip():
                if article:
                    yield title, html.unescape("".join(buf).split("</text>")[0])
                buf = None


def plain(text):
    """Wikitext's lines without the markup."""
    for pattern, by in WIKI_MARKUP:
        text = pattern.sub(by, text)
    return text.split("\n")


def wikinews(path, _opt):
    for title, text in wiki_pages(path):
        if not held_back(title):
            yield from plain(text)


DATE = re.compile(r"[\d\s년월일기원전대세의]+")
PUBLIC_DOMAIN = re.compile(r"\{\{\s*PD-old-[57]0\s*[|}]")
SHARE_ALIKE = re.compile(r"\{\{\s*(?:GFDL|CC|글로벌)", re.I)
OLD_LETTERS = re.compile("[\u1100-\u11ff\ua960-\ua97f\ud7b0-\ud7ff]")


def books(path, _opt):
    """The lines of the works whose authors died 50 or 70 years ago (`PD-old-50`, `-70`),
    without the pages that also have a share-alike licence and the lines in the letters of
    before 1933."""
    for _, text in wiki_pages(path):
        if PUBLIC_DOMAIN.search(text) and not SHARE_ALIKE.search(text):
            for line in plain(text):
                if not OLD_LETTERS.search(line):
                    yield line


def names(path, _opt):
    """Wikidata's Korean labels: people, places, species, works. Without those of category,
    template and other project pages (`분류:1925년 한국`) and of days and years."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            subject, _, label = line.rstrip("\n").partition("\t")
            label = label.removeprefix('"').removesuffix('"@ko')
            if "/entity/Q" in subject and ":" not in label and not DATE.fullmatch(label):
                yield label


def commonvoice(path, _opt):
    with open(path, encoding="utf-8") as f:  # NOSONAR - inside the cache
        yield from f


def massive(path, _opt):
    """The utterances of the train partition."""
    with tarfile.open(path) as tar:
        for line in io.TextIOWrapper(tar.extractfile("1.1/data/ko-KR.jsonl"), encoding="utf-8"):
            row = json.loads(line)
            if row["partition"] == "train":
                yield row["utt"]


def chatbot(path, _opt):
    with open(path, encoding="utf-8", newline="") as f:  # NOSONAR - inside the cache
        for row in csv.DictReader(f):
            yield row["Q"]
            yield row["A"]


def nsmc(path, _opt):
    with open(path, encoding="utf-8") as f:  # NOSONAR - inside the cache
        next(f)
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 3:
                yield parts[1]


READERS = {"tatoeba": tatoeba, "voa": voa, "globalvoices": globalvoices, "wikinews": wikinews, "books": books, "names": names,
           "commonvoice": commonvoice, "massive": massive, "chatbot": chatbot, "nsmc": nsmc}


# ------------------------------------------------------------------------ counting --

def runs_of(text):
    """The Hangul letters the library scores in one go: those of the chunks that have some,
    run together, up to a chunk without any (`model::ngram_pass`)."""
    runs, cur = [], []
    for chunk in text.split():
        letters = "".join(HANGUL_RUN.findall(chunk))
        if letters:
            cur.append(letters)
        elif cur:
            runs.append("".join(cur))
            cur = []
    if cur:
        runs.append("".join(cur))
    return runs


def evaluation_keys():
    """`packlib.letters_key` of the Korean dev and test texts, and of each sentence of them
    (`packlib.heldout_keys` has the whole texts)."""
    keys = packlib.heldout_keys(ROOT, "ko")
    for split in ("dev", "test"):
        with open(os.path.join(ROOT, "bench", "corpus", "v1", split + ".tsv"), encoding="utf-8", newline="\n") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t", 5)
                if parts[1:3] == ["ko", "pos"]:
                    sentences = map(packlib.letters_key, SENTENCE_END.split(parts[5]))
                    keys.update(k for k in sentences if len(k) >= 8)
    return keys


def count_source(kind, path, opt, held):
    """N-gram counts (strings, orders 1..COUNT_ORDER), word counts and statistics of one
    source, over its distinct sentences without the held-out ones, and the sentences set
    aside for fit.tsv."""
    ngrams = [collections.Counter() for _ in range(COUNT_ORDER + 1)]
    words = collections.Counter()
    stats = collections.Counter()
    seen, aside = set(), []
    for text in READERS[kind](path, opt):
        for sentence in SENTENCE_END.split(unicodedata.normalize("NFC", text)):
            # Mostly Hangul (not a quoted headline, a credit line in Latin letters ...)
            letters = sum(map(str.isalpha, sentence))
            if 2 * len(SYLLABLE.findall(sentence)) <= letters:
                continue
            key = hashlib.blake2b(sentence.encode("utf-8"), digest_size=8).digest()
            if key in seen:
                stats["repeated"] += 1
                continue
            seen.add(key)
            if packlib.letters_key(sentence) in held:
                stats["held_out"] += 1
                continue
            if kind in SET_ASIDE and int.from_bytes(key, "big") % SET_ASIDE[kind] == 0:
                aside.append(sentence)
                continue
            stats["sentences"] += 1
            words.update(HANGUL_RUN.findall(sentence))
            for run in runs_of(sentence):
                stats["letters"] += len(run)
                for k in range(1, COUNT_ORDER + 1):
                    ngrams[k].update([run[i:i + k] for i in range(len(run) - k + 1)])
    stats["words"] = sum(words.values())
    stats["set_aside"] = len(aside)
    return ngrams, words, dict(sorted(stats.items())), aside


def all_counts(args, opt):
    """{kind: count_source(...)}, from `--counts-cache` where it has them."""
    held = evaluation_keys()
    out = {}
    for kind in SOURCES:
        name = f"{kind}-{opt['voa_every']}" if kind == "voa" else kind
        saved = os.path.join(args.counts_cache, name + ".pickle") if args.counts_cache else None
        if saved and os.path.exists(saved):
            with open(saved, "rb") as f:  # NOSONAR - this script's own cache
                out[kind] = pickle.load(f)  # NOSONAR - as above
            continue
        out[kind] = count_source(kind, packlib.inside(args.cache, SOURCES[kind][0]), opt, held)
        sys.stderr.write(f"counted {kind}: {out[kind][2]}\n")
        if saved:
            with open(saved, "wb") as f:  # NOSONAR - as above
                pickle.dump(out[kind], f)
    return out


def mixture(counts, weights, totals, scale):
    """Sum of the sources' counts, each scaled so that its total is its weight's share of
    `scale`: fractional counts, in sorted order."""
    whole = sum(weights.values())
    out = collections.defaultdict(float)
    for kind in sorted(counts):
        factor = weights[kind] / whole * scale / max(1, totals[kind])
        for g, n in counts[kind].items():
            out[g] += n * factor
    return out


# ------------------------------------------------------------------------- n-grams --

def estimates(by_order, discount):
    """Interpolated absolute-discounting log10 P(last unit | the units before it) of every
    n-gram seen, per order."""
    logp = [None]
    lower = None
    for k in range(1, COUNT_ORDER + 1):
        counts = by_order[k]
        total, types = collections.defaultdict(float), collections.Counter()
        for g, n in counts.items():
            total[g[:-1]] += n
            types[g[:-1]] += 1
        cur = {}
        for g, n in counts.items():
            ctx = g[:-1]
            if k == 1:
                cur[g] = n / total[ctx]
            else:
                # Fractional counts can be under the discount: take at most half of them
                d = min(discount, 0.5 * n)
                rest = discount * types[ctx] / total[ctx]
                cur[g] = (n - d) / total[ctx] + min(1.0, rest) * lower[g[1:]]
        logp.append({g: math.log10(p) for g, p in cur.items()})
        lower = cur
    return logp


def slot_of(gram, bits):
    """Slot and fingerprint of an n-gram: `Pack::hashed` in src/pack.rs."""
    h = packlib.FNV_OFFSET
    for u in gram:
        h = packlib.fnv1a(struct.pack("<I", ord(u)), h)
    h = packlib.mix((h + len(gram)) & packlib.MASK64)
    return h & ((1 << bits) - 1), h >> 56


def tables_of(by_order, opt):
    """The hashed tables and the floor, as `packlib.hashed_tables` lays them out. Of the
    2-grams, the ones kept are those whose own estimate is furthest from what the reader
    makes of the second syllable alone, times their count."""
    backoff = opt["backoff"]
    bits = [int(b) for b in opt["bits"].split(",")]
    logp = estimates(by_order, opt["discount"])
    floor = math.log10(0.5 / (sum(by_order[1].values()) + len(by_order[1]) + 1))
    found, tables = {}, []
    for k in range(1, COUNT_ORDER + 1):
        counts, lp = by_order[k], logp[k]
        if k == 1:
            worth = dict(counts)
        else:
            worth = {g: n * abs(lp[g] - backoff - found.get(g[1:], floor + backoff)) for g, n in counts.items()}
        ranked = sorted((g for g, n in counts.items() if n >= opt["min_count"]), key=lambda g: (-worth[g], g))
        size = 1 << bits[k - 1]
        slots, kept = [0] * size, {}
        # Two in one slot: the one worth more has it
        room = int(size * opt["load"])
        for g in ranked:
            if len(kept) >= room:
                break
            slot, fingerprint = slot_of(g, bits[k - 1])
            if slots[slot]:
                continue
            q = min(255, max(1, round(-lp[g] / SCALE)))
            slots[slot] = (fingerprint << 8) | q
            kept[g] = -q * SCALE
        found.update(kept)
        tables.append((bits[k - 1], backoff, struct.pack(f"<{size}H", *slots)))
        sys.stderr.write(f"order {k}: {len(kept)} of {len(ranked)} n-grams\n")
    return tables, floor


# --------------------------------------------------------------------------- words --

# What follows a word in the same eojeol: particles, plural, the copula, and the endings of
# -하다, -되다 and the like after a noun.
PARTICLES = """
은 는 이 가 을 를 의 에 도 만 과 와 로 으로 에서 에게 한테 께 께서 까지 부터 처럼 보다 마다 조차 밖에 이나 나 이란 란 뿐 뿐만 이라 라 이라고
라고 이라는 라는 이라며 라며 이라면서 라면서 이며 며 이고 고 이자 자 든지 이든 이든지 에는 에도 에만 에서는 에서도 에서의 에서만 에서부터 에게는 에게서
에게도 에게로 에까지 으로는 로는 으로도 로도 으로만 로만 으로서 로서 으로써 로써 으로의 로의 으로부터 로부터 으로까지 로까지 까지의 까지는 까지도 부터는
부터의 만이 만을 만의 만은 만으로 만도 과의 와의 과는 와는 과도 와도 보다는 보다도 이라도 라도 이야 야 이여 이랑 랑 하고 들 들이 들은 들을 들의
들에게 들에 들도 들과 들로 들만 들이다 들이며 이다 다 입니다 입니까 이었다 였다 이었던 였던 이었고 였고 이었으며 였으며 이었지만 였지만 이었습니다
였습니다 인 일 이지만 지만 이기 이라면 라면 이라서 라서 이어서 여서 이어야 여야 이거나 거나 인데 이니 이니까 이에요 예요 이죠 이지 이군요 이네요 이잖아
인가 인가요 인지 인지는 인지도 이냐 일까 일까요 이래 쯤 간 간의 별 별로 등 등의 등이 등을 님 님이 님은 님의 님을 씨 씨가 씨는 씨의 적 적인 적으로
적이다 적이고 적이며 적이지 화 화를 화된 화하는 하다 한다 했다 하는 한 할 하여 해 하기 하기에 하기도 하기로 하며 하던 하였다 했던 했고 하지 하면 해서
했으며 하였으며 하였고 하였지만 했지만 하지만 했으나 하였으나 하게 하도록 하려고 하려는 하려면 하자 하자고 하면서 하더라도 해야 해요 해라 했어 했어요 했지
했는데 하는데 하는지 한다고 한다는 한다면 했다고 했다는 했을 합니다 합니까 했습니다 하십시오 하세요 하시는 하겠다 하겠습니다 할까 할지 할게요 함 함을
함으로써 해주는 해서는 되다 된다 됐다 된 될 되는 되어 돼 되고 되며 되었다 되었으며 되었고 되었지만 되었던 되었으나 됐던 됐고 됐지만 됐으며 되지 되지만
되면 되면서 되기 되기도 되도록 되던 되어야 된다고 된다는 된다면 됐다고 됐다는 됩니다 되었습니다 됐습니다 됨 시키는 시켰다 시킨 시킬 시켜 시키고 시키기
시킨다 시킵니다 당한 당했다 받은 받는 받고 받았다 스러운 스럽게 스럽다 로운 롭게 없는 없이 있는
""".split()


def word_classes(counts, weights, opt, budget_bytes):
    """The word list with its frequency classes: runs of Hangul syllables seen often enough
    in the sources together, by their share in the weighted mixture, without those that the
    library puts together from a listed word and a particle as well."""
    raw = collections.Counter()
    for kind in sorted(counts):
        raw.update(counts[kind][1])
    totals = {kind: c[2]["words"] for kind, c in counts.items()}
    mixed = mixture({kind: c[1] for kind, c in counts.items()}, weights, totals, 1.0)
    # A single letter of the keyboard (ㅋ, ㅠ) or a run of one letter is no evidence
    good = {w: p for w, p in mixed.items()
            if raw[w] >= opt["min_word_count"] and len(w) <= opt["max_word_chars"]
            and all("\uac00" <= c <= "\ud7a3" for c in w) and not packlib.is_letter_run(w)}
    known, composed = set(PARTICLES), []
    for w in good:
        split = max((good[w[:-n]] for n in range(1, len(w) - opt["stem_min"] + 1)
                     if w[-n:] in known and w[:-n] in good), default=0.0)
        if split and math.log10(split) + opt["suffix_cost"] >= math.log10(good[w]) - opt["prune"]:
            composed.append(w)
    # A word can go for one that goes as well (학교에서는 for 학교에서, that for 학교): the
    # longer particles are in the list too
    for w in composed:
        del good[w]
    # 32 bytes for a bucket of 8 words at 92% load
    room = int((budget_bytes - 200) / 32 * 8 * 0.92) - 8
    return packlib.word_classes(good, 1.0, min(room, opt["max_words"] or room))


# ------------------------------------------------------------------------- fit.tsv --

def pieces(sentence, rng):
    """The category and text of one example made from a sentence: as in the corpus, whole or
    1 to 4 of its words."""
    words = HANGUL_RUN.findall(sentence)
    category, length = rng.choice([("sentence", 0)] * 5 + [("phrase", 4), ("phrase", 3), ("short", 2), ("short", 1), ("word", 1)])
    if not length or len(words) < length:
        return "sentence", " ".join(sentence.split())
    at = rng.randrange(len(words) - length + 1)
    return category, " ".join(words[at:at + length])


def examples_of(counts):
    """fit.tsv: one example of every sentence set aside, and paragraphs of 2 to 6 of them."""
    rows = {}
    for kind in sorted(counts):
        # Not for security: the same file every time
        rng = random.Random(f"ko-fit-{kind}")  # NOSONAR
        aside = counts[kind][3]
        made = [pieces(sentence, rng) for sentence in aside]
        for _ in range(len(aside) // 8):
            made.append(("paragraph", " ".join(" ".join(x.split()) for x in rng.sample(aside, rng.randint(2, 6)))))
        for category, text in made:
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
            escaped = text.replace("\\", "\\\\").replace("\t", "\\t")
            rows[digest] = f"{digest}\tko\tpos\t{category}\t{kind}\t{escaped}\n"
    return "".join(rows[digest] for digest in sorted(rows))


# --------------------------------------------------------------------------- build --

def build_model(counts, opt, out):
    """Writes model.bin from the sources' counts; returns the number of words in it."""
    weights = {kind: opt[f"w_{kind}"] for kind in counts}
    letters = {kind: c[2]["letters"] for kind, c in counts.items()}
    by_order = [None] + [
        mixture({kind: c[0][k] for kind, c in counts.items()}, weights, letters, sum(letters.values()))
        for k in range(1, COUNT_ORDER + 1)]
    hashed = tables_of(by_order, opt)
    table_bytes = sum(len(data) for _, _, data in hashed[0])
    suffix_bytes = sum(len(x.encode("utf-8")) + 1 for x in PARTICLES)
    classes = word_classes(counts, weights, opt, MODEL_BUDGET - table_bytes - suffix_bytes - 300)
    params = {k: opt[k] for k in PARAMS}
    packlib.write_model(out, "ko", ["hangul"], params, hashed=hashed, words=classes,
                        suffixes=(opt["suffix_cost"], opt["stem_min"], PARTICLES))
    return len(classes)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--counts-cache")
    ap.add_argument("--out", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--fit-out", help="default: fit.tsv beside --out")
    ap.add_argument("--info", help="default: build.json beside --out")
    ap.add_argument("--opt", action="append", default=[], metavar="KEY=VALUE")
    args = ap.parse_args()
    if args.fetch:
        fetch(args.cache)
        return
    opt = dict(DEFAULTS)
    for kv in args.opt:
        k, v = kv.split("=", 1)
        opt[k] = type(DEFAULTS[k])(v)

    counts = all_counts(args, opt)
    kept = build_model(counts, opt, args.out)
    size = os.path.getsize(args.out)
    info = {
        "inputs": [{"file": rel, "url": url, "licence": licence, "source": kind,
                    "bytes": os.path.getsize(packlib.inside(args.cache, rel)), "sha256": sha}
                   for kind, (rel, url, sha, licence) in SOURCES.items()],
        "options": opt,
        "stats": {kind: c[2] for kind, c in counts.items()},
        "words_kept": kept,
        "model_bytes": size,
        "model_sha256": sha256_file(args.out),
        "params": {k: opt[k] for k in PARAMS},
    }
    for row in info["inputs"]:
        if not args.counts_cache and sha256_file(packlib.inside(args.cache, row["file"])) != row["sha256"]:
            raise SystemExit(f"{row['file']} is not the file this pack was built from")
    with open(args.fit_out or os.path.join(os.path.dirname(os.path.abspath(args.out)), "fit.tsv"), "w",
              encoding="utf-8", newline="\n") as f:  # NOSONAR - the build's own output
        f.write(examples_of(counts))
    info_path = args.info or os.path.join(os.path.dirname(os.path.abspath(args.out)), "build.json")
    with open(info_path, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{args.out}: {size} bytes, {kept} words, sha256 {info['model_sha256']}")


if __name__ == "__main__":
    main()

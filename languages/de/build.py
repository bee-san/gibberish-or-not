#!/usr/bin/env python3
"""Builds languages/de/model.bin from the data cache. Deterministic.

    python3 languages/de/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/de/build.py [--cache DIR]          # model.bin, build.json

Training sources (train split only; README.md here has URLs, licences and sha256):

* the Tatoeba German sentences of the contributors in the train split (CC BY 2.0 FR);
* the corpus's 14 German Gutenberg train books (`gutenberg_books.de`, the first 14 in id
  order: bench/scripts/make_corpus.py's book_split);
* more German Project Gutenberg books (public domain in the USA), picked from the catalog by
  fixed rules (`extra_books`): German only, first author born in 1840 or later (the spelling
  of older books is further from today's), not a dictionary, grammar or reader, no author of
  a dev or test book, not copyrighted, mostly German;
* news: the articles of the German Wikinews (CC BY 2.5) and Global Voices auf Deutsch (OPUS
  GlobalVoices v2018q4, CC BY 3.0).

No evaluation text is trained on: sentences whose letters are those of a German dev or test
text of the benchmark corpus (`packlib.heldout_keys`) are left out, and so are books that share
running text with one of the corpus's dev or test books (`SHINGLE` words in a row, at least
`MAX_SHARED` times), whatever their title says. Paragraphs of 6+ words with more common English
words than common German ones are left out too.

Model (the choices compared on dev are in README.md; `--opt key=value` overrides them):

* letters a-z, ä, ö, ü, ß; dense 3-gram tables of interpolated absolute-discounting estimates
  over the letters of each text with everything else removed (word boundaries too, so
  space-less text scores like spaced text);
* words: lower case, frequencies mixed in equal parts from the three kinds of source; the most
  frequent up to the size budget, with the spellings German has without its own letters: `ss`
  for ß (upper case, Switzerland), `ae oe ue` (`fuer`) and the bare vowels (`fur`).

`--counts-cache DIR` keeps the counts (JSON) between experiments; `--out`, `--info` write
elsewhere. Standard library only. Python 3.9+.
"""

import argparse
import bz2
import collections
import csv
import gzip
import hashlib
import html
import json
import math
import multiprocessing
import os
import re
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

DEFAULT_CACHE = "/local/home/skerraut/herd-synth3/shared/ciphey/data"
USER_AGENT = "gibberish-or-not-de-pack/1.0 (https://github.com/bee-san/gibberish-or-not; github@skerritt.blog)"

# The corpus was made from the exports of 2026-10-31 and 2026-11-01; neither can be downloaded
# any more (Tatoeba keeps the latest week only), so the pack uses the next ones it could get.
# The split goes by contributor and by book, not by export.
TATOEBA = "tatoeba-de/deu_sentences_detailed-20261219.tsv.bz2"
TATOEBA_URL = "https://downloads.tatoeba.org/exports/per_language/deu/deu_sentences_detailed.tsv.bz2"
CATALOG = "gutenberg-de/pg_catalog-20261220.csv"
CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
BOOKS_DIR = "gutenberg-de"
# Project Gutenberg asks robots to use a mirror
BOOK_URL = "https://gutenberg.pglaf.org/cache/epub/{n}/pg{n}.txt"
WIKINEWS = "wikinews-de/dewikinews-20261201-pages-articles.xml.bz2"
WIKINEWS_URL = "https://dumps.wikimedia.org/dewikinews/20261201/dewikinews-20261201-pages-articles.xml.bz2"
GLOBAL_VOICES = "globalvoices-de/GlobalVoices-v2018q4-mono-de.txt.gz"
GLOBAL_VOICES_URL = "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/de.txt.gz"

MIN_BIRTH = 1840
SHINGLE = 8
MAX_SHARED = 20

# The shipped model's choices (README.md, "Model choices", has the dev numbers behind them)
DEFAULTS = {
    # Alphabet: "full" (a-z ä ö ü ß), "accents" (the same 30 symbols, with é è ê à ç ... of
    # loan words folded into their base letter) or "noß" (ß left out: foreign)
    "alphabet": "full",
    "discount": 0.75,
    "max_words": 0,  # 0: as many as fit the size budget
    "min_count": 3,
    "min_count_one_source": 10,
    # Mixture weights of the three kinds of source in the word frequencies
    "w_books": 1.0,
    "w_tatoeba": 1.0,
    "w_news": 1.0,
    # Spellings without German's own letters, in the class of their word plus (value - 1);
    # 0: off. `ss`: ß only; `digraph`: ae oe ue ss; `bare`: a o u ss
    "ss": 1,
    "digraph": 3,
    "bare": 3,
    # `digraph` and `bare` only for words up to this class (15: every word)
    "variant_max_class": 15,
    # Single letters that count as words, besides none: "s" is `'s` and the linking s
    "single": "",
    "lambda": -2.0,
    "max_word_chars": 16,
    "seg_min_letters": 6,
}
ORDER = 3
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~3.7 KB
MODEL_BUDGET = 409_600 - 5_000

TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.U)
NEUTRAL_CHUNK = re.compile(r"\S*(?:\d|://|@)\S*")
ROMAN = re.compile(r"^[ivxlcdm]{2,}$")
SPACE = re.compile(r"\s+")
WEB_LINK = re.compile(r"\[https?://\S+")
END = set(".!?…;:")
LETTERS = "abcdefghijklmnopqrstuvwxyzäöüß"
LETTER_SET = set(LETTERS)
ALPHABETS = {
    "full": list(LETTERS),
    "accents": [c + {"a": "àáâ", "c": "ç", "e": "éèêë", "i": "íìîï", "n": "ñ", "o": "óòô",
                     "u": "úùû"}.get(c, "") for c in LETTERS],
    "noß": list(LETTERS[:-1]),
}
# Very common German words: a book whose tokens are less than 25% these is not German
COMMON = set("der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als "
             "auch es an werden aus er hat daß dass sie nach wird bei einer um am sind noch wie "
             "einem über einen so zum war haben nur oder aber vor zur bis mehr durch man sein "
             "wurde sei hatte kann gegen vom können schon wenn habe seine ihre dann unter wir "
             "soll ich eines du mir mich ihm ihn ihr uns was wo da nun doch wieder".split())
# Very common English words that aren't common German ones
COMMON_EN = set("the of and to is that it for with his they be at have this from by but what "
                "some we can out other were there when up your how said an each she which do "
                "their time if about many then them would like these her make him two look "
                "more day could did people my over know than who been now you not had".split())
STATS = {}


# ------------------------------------------------------------------------- sources --

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - callers pass inside(cache, ...) paths
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(cache, rel, url, pause=0.3, tries=5):
    """Downloads url to cache/rel unless it is there (the cache is write-once)."""
    path = packlib.inside(cache, rel)
    if os.path.exists(path):
        return
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
            break
        except Exception as e:  # noqa: BLE001 - network flakes: retry with backoff
            if i == tries - 1 or getattr(e, "code", None) == 404:
                raise
            sys.stderr.write(f"retry {i + 1} {url}: {e}\n")
            time.sleep(5 * (i + 1))
    os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - path = inside(cache, rel)
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "wb") as f:  # NOSONAR - inside the cache, see above
        f.write(data)
    os.rename(tmp, path)  # NOSONAR - inside the cache, see above
    time.sleep(pause)


def book_split(sources):
    """The corpus's German books: (train, dev + test), as book_split in make_corpus.py."""
    books = sources["gutenberg_books"]["de"]
    held = 2 * max(1, round(len(books) * 0.2))
    return books[:-held], books[-held:]


def authors_of(field):
    """Author names of a catalog row without dates or roles."""
    out = set()
    for a in field.split(";"):
        a = " ".join(re.sub(r"\[[^\]]*\]", "", a).split())
        a = re.sub(r",? ?-?\d{3,4}\??(-(\d{3,4}\??)?)?$", "", a).strip().rstrip(",")
        if a:
            out.add(a)
    return out


def extra_books(cache, sources):
    """The extra German Gutenberg books, in id order (see the module's docstring)."""
    # Every book of the corpus's manifest, the copyrighted ones it leaves out included
    taken = {int(m.group(1)) for m in (re.match(r"gutenberg/pg(\d+)\.txt$", rel)
                                       for rel in sources["files"]) if m}
    with open(packlib.inside(cache, CATALOG), newline="", encoding="utf-8") as f:  # NOSONAR - inside the cache
        rows = {int(r["Text#"]): r for r in csv.DictReader(f)}
    banned = set()
    for n in book_split(sources)[1]:
        banned |= authors_of(rows[n]["Authors"])
    out = []
    for n in sorted(rows):
        r = rows[n]
        if r["Type"] != "Text" or r["Language"].strip() != "de" or n in taken:
            continue
        subjects = (r["Subjects"] + " " + r["Bookshelves"]).lower()
        if any(w in subjects for w in ("dictionar", "language and languages", "grammar",
                                       "phrase books", "readers")):
            continue
        born = re.search(r"(\d{4})\??-", r["Authors"].split(";")[0])
        if not born or int(born.group(1)) < MIN_BIRTH or authors_of(r["Authors"]) & banned:
            continue
        out.append(n)
    return out


def sentences(text):
    """`text` split after . ! ? … ; : and at blank lines."""
    out, start = [], 0
    for m in SPACE.finditer(text):
        if text[max(0, m.start() - 1)] in END or m.group().count("\n") > 1:
            out.append(text[start:m.start()])
            start = m.end()
    out.append(text[start:])
    return out


def drop_heldout(text, held):
    """`text` without its sentences whose letters are those of a dev or test text, and how
    many were dropped (a sentence: up to . ! ? … ; : or a blank line)."""
    parts = sentences(text)
    kept = [x for x in parts if packlib.letters_key(x) not in held]
    if len(kept) == len(parts):
        return text, 0
    return "\n".join(kept), len(parts) - len(kept)


def drop_english(text):
    """`text` without its paragraphs of 6+ words with more common English words than common
    German ones, and how many words were dropped."""
    kept, dropped = [], 0
    for part in re.split(r"\n\s*\n", text):
        toks = [t.lower() for t in TOKEN.findall(part)]
        if len(toks) >= 6 and (sum(t in COMMON_EN for t in toks) > sum(t in COMMON for t in toks)):
            dropped += len(toks)
        else:
            kept.append(part)
    return ("\n\n".join(kept), dropped) if dropped else (text, 0)


def shingles(text):
    toks = [t.lower() for t in TOKEN.findall(text)]
    return (" ".join(toks[i:i + SHINGLE]) for i in range(len(toks) - SHINGLE + 1))


def wikitext_to_text(s):
    """The running text of a Wikinews article: no templates, tables, files, references, link
    targets or source lists."""
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = re.sub(r"<(ref|math|gallery|timeline|nowiki|pre)\b[^>/]*>.*?</\1>", " ", s, flags=re.S | re.I)
    # The sections after the article: sources, related articles
    s = re.split(r"^==+\s*(?:Quellen?|Weblinks?|Einzelnachweise|(?:Themenverwandter?|Verwandter?|"
                 r"Weitere) (?:Artikel|Themen))\b", s, maxsplit=1, flags=re.M)[0]
    for _ in range(8):  # innermost first
        t = re.sub(r"\{\{[^{}]*\}\}", " ", s)
        t = re.sub(r"\{\|[^{}]*\|\}", " ", t)
        if t == s:
            break
        s = t
    for _ in range(4):
        t = re.sub(r"\[\[([^\[\]]*)\]\]", link_text, s)
        if t == s:
            break
        s = t
    s = web_links_to_text(s)
    s = html.unescape(re.sub(r"<[^>]*>", " ", s))
    s = re.sub(r"'{2,}|__[A-Z]+__", "", s)
    lines = (x.lstrip("=*#:; \t\xa0").rstrip("= \t\xa0") for x in s.split("\n"))
    return "\n\n".join(x for x in lines if x and "|" not in x and "{" not in x)


def web_links_to_text(s):
    """`s` with the label of each [https://... label] in its place. What is glued to the address
    belongs to it, a bracket too: the label then goes on to the next one."""
    out, pos = [], 0
    for m in WEB_LINK.finditer(s):
        if m.start() < pos:
            continue
        end = s.find("]", m.end())
        label = s[m.end():end].lstrip()
        if end < 0:  # no more brackets: the link ends at the last one in the address
            end, label = s.rfind("]", m.start(), m.end()), ""
        if end >= 0:
            out += [s[pos:m.start()], label]
            pos = end + 1
    return "".join(out) + s[pos:]


def link_text(m):
    """What a [[prefix:target|label]] link shows."""
    parts = m.group(1).split("|")
    prefix, colon, target = parts[0].rpartition(":")
    if colon and prefix.lower() not in ("w", ":w", "wikipedia", ":wikipedia"):
        return " "  # files, categories, other languages
    return parts[-1] if len(parts) > 1 else target


def wikinews_articles(path):
    """The text of the articles (namespace 0, no redirects), in dump order."""
    with bz2.open(path) as f:  # NOSONAR - inside the cache
        ns = redirect = None
        for _, el in ElementTree.iterparse(f):  # NOSONAR - Wikimedia's own dump, sha256 recorded
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "ns":
                ns = el.text
            elif tag == "redirect":
                redirect = True
            elif tag == "text" and ns == "0" and not redirect:
                yield unicodedata.normalize("NFC", wikitext_to_text(el.text or ""))
            elif tag == "page":
                ns = redirect = None
                el.clear()


def blocks(rows, name, size=10_000):
    """Distinct lines as pseudo-sources of `size` lines."""
    seen = set()
    buf, n = [], 0
    for row in rows:
        t = unicodedata.normalize("NFC", row.strip())
        if not t or t in seen:
            continue
        seen.add(t)
        buf.append(t)
        if len(buf) == size:
            yield f"{name}:{n}", "\n\n".join(buf)
            buf, n = [], n + 1
    if buf:
        yield f"{name}:{n}", "\n\n".join(buf)


def tatoeba_rows(path):
    with bz2.open(path, "rt", encoding="utf-8") as f:  # NOSONAR - inside the cache
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 4 and packlib.tatoeba_split(parts[3] if parts[3] != "\\N" else "-") == "train":
                yield parts[2]


# ------------------------------------------------------------------------ counting --

class Letters(dict):
    """str.translate table: German letters (any case) to the letter, other letters to '|'
    (they break the n-gram context), everything else but '|' deleted."""

    def __missing__(self, code):
        c = chr(code)
        lo = (c.lower() or c)[0]
        v = "|" if c.isalpha() or c == "|" else None
        if lo in LETTER_SET:
            v = lo
        self[code] = v
        return v


TABLE = Letters()


class Counts:
    """N-gram counts (as strings) and word counts of one kind of source."""

    def __init__(self):
        self.ngrams = [collections.Counter() for _ in range(ORDER + 1)]
        self.words = collections.Counter()
        self.upper = collections.Counter()  # occurrences written in capitals only
        self.sources = collections.Counter()  # pseudo-sources a word is in

    def update(self, other):
        for mine, theirs in zip(self.ngrams, other.ngrams):
            mine.update(theirs)
        self.words.update(other.words)
        self.upper.update(other.upper)
        self.sources.update(other.sources)

    def to_json(self):
        return [[dict(c) for c in self.ngrams], dict(self.words), dict(self.upper), dict(self.sources)]

    @classmethod
    def from_json(cls, d):
        c = cls()
        c.ngrams = [collections.Counter(x) for x in d[0]]
        c.words, c.upper, c.sources = (collections.Counter(x) for x in d[1:])
        return c


def count_text(text):
    c = Counts()
    text = NEUTRAL_CHUNK.sub("|", text)
    s = text.translate(TABLE)
    for k in range(1, ORDER + 1):
        grams = collections.Counter(map("".join, zip(*(s[i:] for i in range(k)))))
        c.ngrams[k] = collections.Counter({g: n for g, n in grams.items() if "|" not in g})
    for raw, n in collections.Counter(TOKEN.findall(text)).items():
        w = packlib.normalise_word(raw)
        c.words[w] += n
        if raw.isupper():
            c.upper[w] += n
    c.sources.update(c.words.keys())
    return c


_WORKER = {}


def init_worker(cache, held, held_shingles):
    _WORKER.update(cache=cache, held=held, shingles=held_shingles)


def clean_and_count(text):
    text, heldout = drop_heldout(text, _WORKER["held"])
    text, english = drop_english(text)
    return count_text(text), {"heldout_sentences_dropped": heldout, "english_words_dropped": english}


def count_block(item):
    return item[0], *clean_and_count(item[1]), None


def count_book(rel):
    path = packlib.inside(_WORKER["cache"], rel)
    if not os.path.exists(path):
        return rel, None, {}, "no plain-text file"
    with open(path, encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
        if "copyrighted project gutenberg" in f.read(20_000).lower():
            return rel, None, {}, "copyrighted"
    text = packlib.gutenberg_body(path)
    toks = [t.lower() for t in TOKEN.findall(text[:200_000])]
    share = sum(t in COMMON for t in toks) / max(1, len(toks))
    if share < 0.25:
        return rel, None, {}, f"not mostly German ({share:.2f} common words)"
    shared = sum(x in _WORKER["shingles"] for x in shingles(text))
    if shared >= MAX_SHARED:
        return rel, None, {}, f"shares text with a dev or test book ({shared} runs of {SHINGLE} words)"
    return rel, *clean_and_count(text), None


def count_kind(kind, results):
    total, stats = Counts(), collections.Counter()
    used, skipped = 0, []
    for name, counts, st, why in results:
        if counts is None:
            skipped.append([name, why])
            continue
        used += 1
        total.update(counts)
        stats.update(st)
    STATS[kind] = {"texts": used, "skipped": skipped, **{k: stats[k] for k in sorted(stats)}}
    return total


def count_all(args, sources):
    """{kind: Counts}, the inputs read, from --counts-cache when they are there."""
    cache = args.cache
    train, held_books = book_split(sources)
    train = [f"gutenberg/pg{n}.txt" for n in train]
    extra = [f"{BOOKS_DIR}/pg{n}.txt" for n in extra_books(cache, sources)]
    held_rel = [f"gutenberg/pg{n}.txt" for n in held_books]
    inputs = [rel for rel in [CATALOG, TATOEBA, WIKINEWS, GLOBAL_VOICES] + train + extra
              if os.path.exists(packlib.inside(cache, rel))]
    rows = [(rel, sha256_file(packlib.inside(cache, rel))) for rel in sorted(inputs)]
    held = packlib.heldout_keys(ROOT, "de")
    key = None
    if args.counts_cache:
        with open(os.path.abspath(__file__), encoding="utf-8") as f:
            code = f.read().split("# --------------------------------------------------------------------------- model --")[0]
        # The code above the model part, without its options, decides the counts
        code = re.sub(r"^DEFAULTS = \{.*?^\}", "", code, flags=re.S | re.M)
        ident = json.dumps([rows, code, sorted(held)])
        key = os.path.join(args.counts_cache, hashlib.sha256(ident.encode()).hexdigest()[:16] + ".json")
        if os.path.exists(key):
            with open(key, encoding="utf-8") as f:  # NOSONAR - the user's own scratch dir
                d = json.load(f)
            STATS.update(d["stats"])
            return {k: Counts.from_json(c) for k, c in d["counts"].items()}, rows
    held_shingles = set()
    for rel in held_rel:
        held_shingles.update(shingles(packlib.gutenberg_body(packlib.inside(cache, rel))))
    by_kind = {}
    with multiprocessing.Pool(args.jobs, init_worker, (cache, held, held_shingles)) as pool:
        # imap keeps the order, so the result doesn't depend on the number of jobs
        by_kind["books"] = count_kind("books", pool.imap(count_book, train + extra))
        rows_t = tatoeba_rows(packlib.inside(cache, TATOEBA))
        by_kind["tatoeba"] = count_kind("tatoeba", pool.imap(count_block, blocks(rows_t, "tatoeba")))
        news = [blocks(wikinews_articles(packlib.inside(cache, WIKINEWS)), "wikinews", 500)]
        with gzip.open(packlib.inside(cache, GLOBAL_VOICES), "rt", encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
            news.append(blocks(f, "globalvoices"))
            by_kind["news"] = count_kind("news", pool.imap(count_block, (b for x in news for b in x)))
    if key:
        os.makedirs(args.counts_cache, exist_ok=True)  # NOSONAR - the user's own scratch dir
        with open(key + ".tmp", "w", encoding="utf-8") as f:  # NOSONAR - see above
            json.dump({"stats": STATS, "counts": {k: c.to_json() for k, c in by_kind.items()}}, f, ensure_ascii=False)
        os.rename(key + ".tmp", key)  # NOSONAR - see above
    return by_kind, rows


# --------------------------------------------------------------------------- model --

def ngram_tables(by_kind, opt):
    groups = ALPHABETS[opt["alphabet"]]
    alphabet = packlib.Alphabet(groups)
    counts = [collections.Counter() for _ in range(ORDER + 1)]
    for c in by_kind.values():
        for k in range(1, ORDER + 1):
            for g, n in c.ngrams[k].items():
                if all(x in alphabet.map for x in g):
                    counts[k][tuple(alphabet.map[x] for x in g)] += n
    return alphabet, packlib.dense_tables(counts, alphabet.size, ORDER, discount=opt["discount"])


def candidates(by_kind, opt):
    """{word: mixed probability} of every word good enough for the list."""
    weights = {k: opt[f"w_{k}"] for k in by_kind}
    tokens = {k: sum(c.words.values()) for k, c in by_kind.items()}
    count, upper, in_sources = collections.Counter(), collections.Counter(), collections.Counter()
    for c in by_kind.values():
        count.update(c.words)
        upper.update(c.upper)
        in_sources.update(c.sources)
    allowed = set("".join(ALPHABETS[opt["alphabet"]])) | {"'"}
    out = {}
    for w, n in count.items():
        if n < (opt["min_count"] if in_sources[w] >= 2 else opt["min_count_one_source"]):
            continue
        if (len(w) == 1 and w not in opt["single"]) or packlib.is_letter_run(w) or not set(w) <= allowed:
            continue
        # Roman numerals and abbreviations made of their letters: written in capitals
        if ROMAN.match(w) and upper[w] > 0.5 * n:
            continue
        p = sum(weights[k] * c.words.get(w, 0) / max(1, tokens[k]) for k, c in by_kind.items())
        if p > 0.0:
            out[w] = p / sum(weights.values())
    return out


VARIANTS = {
    "ss": str.maketrans({"ß": "ss"}),
    "digraph": str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}),
    "bare": str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"}),
}


def with_variants(classes, opt):
    """The spellings without ä ö ü ß of the words in `classes`; a spelling that is a word
    itself keeps its own class."""
    out = {}
    for kind, table in VARIANTS.items():
        if not opt[kind]:
            continue
        for w, c in classes.items():
            v = w.translate(table)
            if v == w or v in classes or (kind != "ss" and c > opt["variant_max_class"]):
                continue
            cls = min(15, c + opt[kind] - 1)
            out[v] = min(cls, out.get(v, 15))
    return out


def word_list(probs, opt, budget):
    """{word: class}: the most frequent words that leave room for their other spellings."""
    scale = 1e12
    pseudo = {w: int(round(p * scale)) for w, p in probs.items()}
    pseudo = {w: n for w, n in pseudo.items() if n > 0}
    classes = packlib.word_classes(pseudo, scale, len(pseudo))  # most frequent first
    ranked = list(classes)
    lo, hi = 1, min(budget, len(ranked))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        base = {w: classes[w] for w in ranked[:mid]}
        if mid + len(with_variants(base, opt)) <= budget:
            lo = mid
        else:
            hi = mid - 1
    base = {w: classes[w] for w in ranked[:lo]}
    return {**base, **with_variants(base, opt)}, lo


def words_that_fit(alphabet, dense):
    """How many words fit the budget (the layout of packlib.write_model and word_table)."""
    def pad(n):
        return n + (-n) % 8
    fixed = 64 + 8 + pad(4 + 8 * len(alphabet.map)) + pad(12 + sum(map(len, dense))) + 72
    return int((MODEL_BUDGET - fixed) // 32 * 8 * 0.92)


def write_info(path, info):
    """build.json, and a summary on stdout."""
    text = json.dumps(info, indent=1, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        f.write(text)
    for k in sorted(info.keys() - {"inputs", "stats"}):
        print(k, info[k])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", DEFAULT_CACHE))
    ap.add_argument("--fetch", action="store_true", help="download the sources into the cache")
    ap.add_argument("--out", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--info", default=None, help="where to write build.json (default: next to --out)")
    ap.add_argument("--counts-cache", default=None, help="scratch dir for counts (experiments)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--opt", action="append", default=[], help="key=value: a model option (DEFAULTS)")
    args = ap.parse_args()
    opt = dict(DEFAULTS)
    for kv in args.opt:
        k, v = kv.split("=", 1)
        if k not in opt:
            sys.exit(f"unknown option {k}")
        opt[k] = type(DEFAULTS[k])(v)
    with open(os.path.join(ROOT, "bench", "sources", "sources.json"), encoding="utf-8") as f:  # NOSONAR - the repository's manifest
        sources = json.load(f)

    if args.fetch:
        for rel, url in ((CATALOG, CATALOG_URL), (TATOEBA, TATOEBA_URL), (WIKINEWS, WIKINEWS_URL),
                         (GLOBAL_VOICES, GLOBAL_VOICES_URL)):
            fetch(args.cache, rel, url)
        books = [(f"gutenberg/pg{n}.txt", n) for n in sources["gutenberg_books"]["de"]]
        books += [(f"{BOOKS_DIR}/pg{n}.txt", n) for n in extra_books(args.cache, sources)]
        for rel, n in books:
            try:
                fetch(args.cache, rel, BOOK_URL.format(n=n))
            except Exception as e:  # noqa: BLE001 - a book without a plain-text file
                sys.stderr.write(f"pg{n}: {e}\n")
        return

    by_kind, rows = count_all(args, sources)
    alphabet, dense = ngram_tables(by_kind, opt)
    probs = candidates(by_kind, opt)
    classes, base_words = word_list(probs, opt, opt["max_words"] or words_that_fit(alphabet, dense))
    params = {k: opt[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    size = packlib.write_model(args.out, "de", ["latin"], params, alphabet=alphabet, dense=dense,
                               words=classes)
    info = {
        "inputs": rows,
        "options": opt,
        "stats": STATS,
        "letters": {k: sum(c.ngrams[1].values()) for k, c in sorted(by_kind.items())},
        "tokens": {k: sum(c.words.values()) for k, c in sorted(by_kind.items())},
        "distinct_words": len(set().union(*(c.words for c in by_kind.values()))),
        "word_candidates": len(probs),
        "words_kept": len(classes),
        "words_without_variants": base_words,
        "model_bytes": size,
        "model_sha256": sha256_file(args.out),
        "params": params,
    }
    write_info(args.info or os.path.join(os.path.dirname(os.path.abspath(args.out)), "build.json"), info)


if __name__ == "__main__":
    main()

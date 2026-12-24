#!/usr/bin/env python3
"""Builds languages/fr/model.bin from the data cache. Deterministic.

    python3 languages/fr/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/fr/build.py [--cache DIR]          # model.bin, build.json
    python3 languages/fr/build.py --audit [--cache DIR]  # is evaluation text in the sources?
    python3 languages/fr/build.py --select-books CATALOG # writes books.txt (already done)

Training sources (train split only; README.md here has URLs, licences and sha256):

* the Tatoeba French sentences of the contributors in the train split (CC BY 2.0 FR);
* the corpus's 14 French Gutenberg train books (`gutenberg_books.fr`, the first 14 in id
  order: bench/scripts/make_corpus.py's book_split);
* the French Project Gutenberg books in books.txt (public domain in the USA), picked from the
  catalog by fixed rules (`select_books`);
* the French side of Global Voices (OPUS GlobalVoices v2018q4, monolingual, CC BY 3.0);
* the English sentences of Tatoeba's train contributors (CC BY 2.0 FR), only to find the
  English words quoted in the others: none of them is counted as French.

Training sentences (of every source) whose letters are those of a French dev or test text of
the benchmark corpus (`packlib.heldout_keys`) are left out, and so are paragraphs (books) and
lines (Tatoeba, Global Voices) of 6+ words with more common English words than French ones.

Model (the choices compared on dev are in README.md; `--opt key=value` overrides them):

* dense 3-gram letter tables over the letters of each text with everything else removed (word
  boundaries too, so space-less text scores like spaced text);
* words: lower case, accents kept, frequencies mixed from the three kinds of source. A token
  with apostrophes counts as its parts (`l'aube`: `l` and `aube`), the way the library looks
  it up, and the most frequent ones are kept whole too (`c'est`, `aujourd'hui`);
* the accentless spelling of words with accents or ligatures (`etait`, `coeur`), rarer than
  the word itself, for text typed or deciphered without them;
* no word that is 50 times as frequent in English (`computer`, `the`), from quotations, names
  and titles, or as an accentless spelling (`thé`).

`--counts-cache DIR` keeps the counts between experiments; `--out`, `--info` write elsewhere.
Standard library only. Python 3.9+.
"""

import argparse
import bz2
import collections
import csv
import gzip
import hashlib
import http.client
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

USER_AGENT = "gibberish-or-not-fr-pack/1.0 (https://github.com/bee-san/gibberish-or-not)"

# Project Gutenberg's own mirror for automated downloads (the same files as www.gutenberg.org)
GUTENBERG_URL = "https://gutenberg.pglaf.org/cache/epub/{n}/pg{n}.txt"
BOOKS_LIST = os.path.join(HERE, "books.txt")
BOOKS_WANTED = 800
BOOKS_DIR = "gutenberg-fr"
# The weekly export replaces the one before it under the same URL: build.json has the sha256
TATOEBA = "tatoeba-20261219-fr/fra_sentences_detailed.tsv.bz2"
TATOEBA_EN = "tatoeba-20261219-fr/eng_sentences_detailed.tsv.bz2"
TATOEBA_URL = "https://downloads.tatoeba.org/exports/per_language/{0:.3}/{0}"
GV = "globalvoices-fr/GlobalVoices-v2018q4-mono-fr.txt.gz"
GV_URL = "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/fr.txt.gz"

# The shipped model's choices (README.md, "Model choices", has the dev numbers behind them)
DEFAULTS = {
    "alphabet": "folded",  # a key of ALPHABETS
    "order": 3,
    "discount": 0.75,
    "max_words": 0,  # 0: as many as fit the size budget
    "min_count": 3,
    "min_count_one_source": 10,
    # Mixture weights of the three kinds of source in the word frequencies
    "w_books": 1.0,
    "w_tatoeba": 2.0,
    "w_gv": 1.0,
    # Accentless spellings, this many classes minus one rarer than their word (0: none)
    "accentless": 2,
    # The most frequent tokens with an apostrophe kept whole
    "elided": 1000,
    # Words this many times as frequent in English as in French are left out (0: none)
    "english": 50.0,
    # Parameters of the word model
    "lambda": -1.75,
    "max_word_chars": 16,
    "seg_min_letters": 5,
    # Added to the n-gram rank (0: the library's default, log10 of the alphabet's 29 symbols,
    # which puts French before English on short English text, whose scoring it then stops)
    "rank_offset": 1.38,
}
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~3.7 KB
MODEL_BUDGET = 409_600 - 5_000
# a, à, y and ô are words; the others are what an elision leaves (l'aube, d'or, j'ai, c'est)
SINGLE_LETTER_WORDS = set("aàyôcdjlmnst")
ROMAN = re.compile(r"^[ivxlcdm]+$")
TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.U)
NEUTRAL = re.compile(r"\d|://|@")
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s+|\n\s*\n")
# Very common French words: a book whose tokens are less than 25% these is not French
COMMON = set("de la le et les des en un une du dans est que qui par pour au il sur pas plus ne "
             "ce se sont avec son ou mais nous vous ont cette comme aux elle été sa être ces "
             "leur fait si tout même ses deux bien aussi où je lui sans peut tous lorsque on "
             "leurs entre encore autres très avait dont après ils temps faire était quand "
             "alors donc rien moi me mon ma mes tu te toi votre notre cela à y l d qu n s c j m"
             .split())
# Very common English words that aren't French words
COMMON_EN = set("the of and to is that it was for are with his they be at have this from by but "
                "what some we can out were all there when up your how said each she which do "
                "their time if will way about many then them would like so these her make him "
                "look more day could go people my over know than who been now you not had in no"
                .split())
LATIN = list("abcdefghijklmnopqrstuvwxyz")
ALPHABETS = {
    # Every letter of French spelling: 42 symbols
    "full": LATIN + list("éèêëàâîïôûùüÿçœæ"),
    # The rare ones folded into their neighbours: 36 symbols
    "common": ["yÿ" if c == "y" else "uù" if c == "u" else c for c in LATIN]
              + ["é", "è", "êë", "à", "â", "îï", "ô", "ûü", "ç", "œæ"],
    # The same without ë ï ü ÿ æ, which French shares with German, Dutch and Danish
    "strict": LATIN + list("éèêàâîôûùçœ"),
    # Accents folded into their vowel, é kept: 29 symbols
    "folded": ["aàâ", "b", "c", "d", "eèêë", "f", "g", "h", "iîï", "j", "k", "l", "m", "n", "oô",
               "p", "q", "r", "s", "t", "uùûü", "v", "w", "x", "yÿ", "z", "é", "ç", "œæ"],
}
FULL_SET = set(ALPHABETS["full"])
ACCENTLESS = str.maketrans(dict(zip("éèêëàâîïôûùüÿçœæ",
                                    "e e e e a a i i o u u u y c oe ae".split())))
STATS = {}


# ------------------------------------------------------------------------- sources --

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - callers pass inside(cache, ...) paths
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url):
    """The bytes at url; network errors are tried again, a missing file (404) isn't."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for wait in (5, 10, 20, 40, None):
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                return response.read()
        except (OSError, http.client.HTTPException) as e:
            if wait is None or getattr(e, "code", None) == 404:
                raise
            print(f"{url}: {e}, again in {wait} s", file=sys.stderr)
            time.sleep(wait)


def fetch(cache, rel, url):
    """Downloads url to cache/rel unless it is there (the cache is write-once)."""
    path = packlib.inside(cache, rel)
    if not os.path.exists(path):
        data = download(url)
        os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - path = inside(cache, rel)
        with open(path + ".part", "wb") as f:  # NOSONAR - inside the cache, see above
            f.write(data)
        os.replace(path + ".part", path)  # NOSONAR - inside the cache, see above
        time.sleep(0.5)  # be polite to the servers


def corpus_books(sources):
    """The corpus's French books: (train, dev and test), as book_split in
    bench/scripts/make_corpus.py has them."""
    books = sources["gutenberg_books"]["fr"]
    k = len(books) - 2 * max(1, round(len(books) * 0.2))
    return books[:k], books[k:]


def authors_of(field):
    """Author names of a catalog row (`Hugo, Victor, 1802-1885 [Editor]; ...`) without their
    dates and roles."""
    out = set()
    for author in field.split(";"):
        parts = [x.strip() for x in author.split("[")[0].split(",")]
        while parts and (not parts[-1] or any(c.isdigit() for c in parts[-1])):
            parts.pop()
        if parts:
            out.add(", ".join(parts))
    return out


def select_books(catalog, sources):
    """BOOKS_WANTED Gutenberg books: texts whose only language is French, that aren't in the
    corpus's manifest, about language (dictionaries, grammars, readers, dialects), or by an
    author, editor or translator of a dev or test book; the first ones by the hash of their
    number, so that the choice doesn't follow the order they were added in."""
    taken = {int(m.group(1)) for m in (re.match(r"gutenberg/pg(\d+)\.txt$", rel)
                                       for rel in sources["files"]) if m}
    with open(catalog, newline="", encoding="utf-8") as f:  # NOSONAR - the user's own file
        rows = {int(r["Text#"]): r for r in csv.DictReader(f)}
    banned = set()
    for n in corpus_books(sources)[1]:
        banned.update(authors_of(rows[n]["Authors"]))
    out = []
    for n, r in rows.items():
        if r["Type"] != "Text" or r["Language"].strip() != "fr" or n in taken:
            continue
        about = (r["Subjects"] + " " + r["Bookshelves"]).lower()
        if r["LoCC"].startswith("PC") or any(w in about for w in (
                "dictionar", "language and languages", "french language", "grammar",
                "phrase books", "readers", "dialect")):
            continue
        if not authors_of(r["Authors"]) & banned:
            out.append(n)
    out.sort(key=lambda n: hashlib.sha256(f"gon-fr-pack|{n}".encode()).digest())
    return sorted(out[:BOOKS_WANTED])


def listed_books():
    with open(BOOKS_LIST, encoding="ascii") as f:
        return [int(n) for line in f if not line.startswith("#") for n in line.split()]


def tatoeba_texts(cache, export=TATOEBA):
    """packlib.tatoeba_train_texts for this pack's exports."""
    with bz2.open(packlib.inside(cache, export), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            user = parts[3] if parts[3] != "\\N" else "-"
            if packlib.tatoeba_split(user) == "train":
                yield unicodedata.normalize("NFC", parts[2])


def gv_texts(cache):
    with gzip.open(packlib.inside(cache, GV), "rt", encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
        for line in f:
            yield unicodedata.normalize("NFC", line.strip())


def drop_heldout(text, held):
    """`text` without its sentences whose letters are those of a dev or test text, and how
    many were dropped (a sentence: up to . ! ? … ; : or a blank line). A held-out text can be
    several sentences, so `text` as a whole is looked up too."""
    if packlib.letters_key(text) in held:
        return "", 1
    parts = SENTENCE_END.split(text)
    kept = [x for x in parts if packlib.letters_key(x) not in held]
    if len(kept) == len(parts):
        return text, 0
    return "\n".join(kept), len(parts) - len(kept)


def drop_english(text):
    """`text` without its paragraphs of 6+ words with more common English words than common
    French ones, and how many words were dropped."""
    kept, dropped = [], 0
    for part in re.split(r"\n\s*\n", text):
        toks = [p for t in TOKEN.findall(part) for p in re.split("['’]", t.lower())]
        if len(toks) >= 6 and (sum(t in COMMON_EN for t in toks)
                               > sum(t in COMMON for t in toks)):
            dropped += len(toks)
        else:
            kept.append(part)
    return ("\n\n".join(kept), dropped) if dropped else (text, 0)


def french_share(text):
    toks = [p for t in TOKEN.findall(text[:200000]) for p in re.split("['’]", t.lower())]
    return sum(t in COMMON for t in toks) / max(1, len(toks))


def book_paths(sources):
    return ([(n, f"gutenberg/pg{n}.txt") for n in corpus_books(sources)[0]]
            + [(n, f"{BOOKS_DIR}/pg{n}.txt") for n in listed_books()])


def book_texts(cache, sources):
    """(book, text) of every usable book; the others go to STATS."""
    used, skipped = [], []
    for n, rel in book_paths(sources):
        path = packlib.inside(cache, rel)
        if not os.path.exists(path):
            skipped.append([n, "no plain-text file"])
            continue
        with open(path, encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
            if "copyrighted project gutenberg" in f.read(20000).lower():
                skipped.append([n, "copyrighted"])
                continue
        text = packlib.gutenberg_body(path)
        share = french_share(text)
        if share < 0.25:
            skipped.append([n, f"not mostly French ({share:.2f} common words)"])
            continue
        used.append(n)
        yield n, text
    STATS["books_used"], STATS["books_skipped"] = used, skipped


def clean_texts(kind, cache, sources):
    """(pseudo-source, text) of one kind of source, without held-out and English text."""
    held = packlib.heldout_keys(ROOT, "fr")
    if kind == "books":
        rows = ((f"book:{n}", t) for n, t in book_texts(cache, sources))
    else:
        texts = tatoeba_texts(cache) if kind == "tatoeba" else gv_texts(cache)
        distinct = dict.fromkeys(t for t in texts if t)
        rows = ((f"{kind}:{i // 10_000}", t) for i, t in enumerate(distinct))
    kept = dropped = english = 0
    for source, text in rows:
        text, d = drop_heldout(text, held)
        text, e = drop_english(text)
        dropped += d
        english += e
        if text.strip():
            kept += 1
            yield source, text
    STATS[f"{kind}_texts"] = kept
    STATS[f"{kind}_heldout_sentences_dropped"] = dropped
    STATS[f"{kind}_english_words_dropped"] = english


def audit(cache, sources):
    """Prints which dev and test texts of 40+ letters occur anywhere in the training text."""
    size = 40
    wanted = {}
    for split in ("dev", "test"):
        path = os.path.join(ROOT, "bench", "corpus", "v1", f"{split}.tsv")
        with open(path, encoding="utf-8", newline="\n") as f:
            for line in f:
                p = line.rstrip("\n").split("\t", 5)
                if not line.startswith("#") and p[1] == "fr" and p[2] == "pos":
                    k = packlib.letters_key(p[5])
                    if len(k) >= size:
                        wanted.setdefault(k[:size], []).append((k, split, p[4], p[5][:80]))
    print(f"audit: {sum(map(len, wanted.values()))} dev and test texts of {size}+ letters")
    for kind in ("tatoeba", "books", "gv"):
        found = collections.Counter()
        for source, text in clean_texts(kind, cache, sources):
            s = packlib.letters_key(text)
            for i in range(len(s) - size + 1):
                for k, split, origin, shown in wanted.get(s[i:i + size], ()):
                    if s.startswith(k, i):
                        found[split] += 1
                        print(f"audit: {source} has {split} {origin}: {shown}")
        print(f"audit: {kind}: {dict(found)}")


# ------------------------------------------------------------------------ counting --

class Counts:
    """Counts of one kind of source: letter n-grams over the full alphabet, words (tokens
    with apostrophes as their parts) and whole tokens with apostrophes."""

    def __init__(self, order):
        self.ngrams = [collections.Counter() for _ in range(order + 1)]
        self.words = collections.Counter()
        self.lower = collections.Counter()  # as written in lower case
        self.elided = collections.Counter()
        self.sources = {}  # word -> the one pseudo-source it is in, None: in several
        self.letters = 0
        self.tokens = 0


class Translator(dict):
    """str.translate table for the full alphabet: its letters (any case) to the letter,
    other letters to '|' (they break the n-gram context), everything else deleted."""

    def __missing__(self, code):
        c = chr(code)
        if c.isalpha():
            lower = c.lower()[0]
            self[code] = lower if lower in FULL_SET else "|"
        else:
            self[code] = None
        return self[code]


def count_text(counts, text, source, translator, normal):
    runs, cur = [], []
    for chunk in text.split():
        if NEUTRAL.search(chunk):
            runs.append("".join(cur))
            cur = []
            continue
        cur.append(chunk.translate(translator))
        for raw in TOKEN.findall(chunk):
            parts = normal.get(raw)
            if parts is None:
                w = packlib.normalise_word(raw)
                rawparts = raw.replace("’", "'").split("'")
                parts = normal[raw] = (w if "'" in w else None,
                                       [(p, p == r) for p, r in zip(w.split("'"), rawparts)])
            if parts[0]:
                counts.elided[parts[0]] += 1
            for w, is_lower in parts[1]:
                counts.words[w] += 1
                counts.tokens += 1
                counts.lower[w] += is_lower
                if counts.sources.setdefault(w, source) != source:
                    counts.sources[w] = None
    runs.append("".join(cur))
    for run in runs:
        for s in run.split("|"):
            counts.letters += len(s)
            for k in range(1, len(counts.ngrams)):
                counts.ngrams[k].update(s[i:i + k] for i in range(len(s) - k + 1))


def count_kind(kind, args, sources, order):
    """Counts of one kind of source, kept in --counts-cache when given (for experiments: they
    don't depend on the model options)."""
    cached = args.counts_cache and os.path.join(args.counts_cache, f"{kind}.json")
    if cached and os.path.exists(cached):
        with open(cached, encoding="utf-8") as f:  # NOSONAR - the user's own scratch dir
            d = json.load(f)
        STATS.update(d.pop("stats"))
        c = Counts(order)
        c.ngrams = [collections.Counter(x) for x in d.pop("ngrams")]
        for k in ("words", "lower", "elided"):
            setattr(c, k, collections.Counter(d.pop(k)))
        c.__dict__.update(d)
        return c
    c = Counts(order)
    before = set(STATS)
    translator, normal = Translator(), {}
    for source, text in clean_texts(kind, args.cache, sources):
        count_text(c, text, source, translator, normal)
    if cached:
        os.makedirs(args.counts_cache, exist_ok=True)  # NOSONAR - the user's own scratch dir
        with open(cached, "w", encoding="utf-8") as f:  # NOSONAR - see above
            json.dump({**c.__dict__, "stats": {k: STATS[k] for k in STATS if k not in before}},
                      f, ensure_ascii=False)
    return c


# --------------------------------------------------------------------------- model --

def ngram_tables(kinds, opt):
    groups = ALPHABETS[opt["alphabet"]]
    symbols = {c: i for i, g in enumerate(groups) for c in g}
    tuples = [collections.Counter()]
    for k in range(1, opt["order"] + 1):
        t = collections.Counter()
        for c in kinds:
            for g, n in c.ngrams[k].items():
                if all(x in symbols for x in g):
                    t[tuple(symbols[x] for x in g)] += n
        tuples.append(t)
    tables = packlib.dense_tables(tuples, len(groups), opt["order"], discount=opt["discount"])
    return packlib.Alphabet(groups), tables


def english_words(cache):
    """{word: its share of the words of English text}."""
    count = collections.Counter()
    for text in tatoeba_texts(cache, TATOEBA_EN):
        for raw in TOKEN.findall(text):
            count.update(packlib.normalise_word(raw).split("'"))
    total = sum(count.values())
    return {w: n / total for w, n in count.items()}


def add_accentless(classes, step, dropped):
    """`classes` with the accentless spelling of every word that has one of its own."""
    out = dict(classes)
    for w in sorted(classes, key=lambda x: (classes[x], x)):
        v = w.translate(ACCENTLESS)
        if v not in out and v not in dropped:
            out[v] = min(15, classes[w] + step - 1)
    return out


def word_list(by_kind, opt, budget_words, english):
    """{word: class}: the kept words of every kind, frequencies mixed by the weights."""
    weights = {k: opt[f"w_{k}"] for k in by_kind}
    total = sum(weights.values())

    def share(tables, w):
        return sum(weights[k] * tables[k].get(w, 0) / max(1, by_kind[k].tokens)
                   for k in by_kind) / total

    count, lower, elided = (collections.Counter() for _ in range(3))
    for c in by_kind.values():
        count.update(c.words)
        lower.update(c.lower)
        elided.update(c.elided)
    words = {k: c.words for k, c in by_kind.items()}
    dropped = {w for w, p in english.items() if p >= opt["english"] * share(words, w)}
    STATS["english_words_left_out"] = sum(w in count for w in dropped)
    keep = {}
    for w, n in count.items():
        if w in dropped:
            continue
        several = (sum(w in t for t in words.values()) >= 2
                   or any(c.sources.get(w, "") is None for c in by_kind.values()))
        if n < opt["min_count" if several else "min_count_one_source"]:
            continue
        if len(w) == 1 and w not in SINGLE_LETTER_WORDS or packlib.is_letter_run(w):
            continue
        if len(w) >= 2 and ROMAN.match(w) and lower[w] < 0.3 * n:
            continue
        if all(ch in FULL_SET for ch in w):
            keep[w] = share(words, w)
    whole = {k: c.elided for k, c in by_kind.items()}
    good = [w for w in elided if all(ch in FULL_SET or ch == "'" for ch in w)]
    for w in sorted(good, key=lambda w: (-share(whole, w), w))[:opt["elided"]]:
        keep[w] = share(whole, w)
    # word_classes ranks by count: use the mixed probability as a pseudo-count
    scale = 1e12
    pseudo = {w: int(round(p * scale)) for w, p in keep.items() if p * scale >= 1}
    if not opt["accentless"]:
        return packlib.word_classes(pseudo, scale, budget_words), len(keep)
    # The most words whose accentless spellings fit the budget too
    lo, hi = 1, min(budget_words, len(pseudo))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        size = len(add_accentless(packlib.word_classes(pseudo, scale, mid), opt["accentless"], dropped))
        lo, hi = (mid, hi) if size <= budget_words else (lo, mid - 1)
    return (add_accentless(packlib.word_classes(pseudo, scale, lo), opt["accentless"], dropped),
            len(keep))


def model_size(alphabet, tables, n_words):
    """Bytes of model.bin with n_words words (packlib.write_model's layout)."""
    def pad(n):
        return n + (-n) % 8
    n_buckets = max(1, math.ceil(n_words / (8 * 0.92)))
    return (pad(16 + 12 * 4) + 8 + pad(4 + 8 * len(alphabet.map))
            + pad(12 + sum(len(t) for t in tables)) + pad(8 + 4 * 16 + 32 * n_buckets))


def build(args, opt, sources):
    by_kind = {k: count_kind(k, args, sources, opt["order"])
               for k in ("tatoeba", "books", "gv") if opt[f"w_{k}"]}
    alphabet, tables = ngram_tables(by_kind.values(), opt)
    budget_words = opt["max_words"]
    if not budget_words:
        budget_words = 200_000
        while model_size(alphabet, tables, budget_words) > MODEL_BUDGET:
            budget_words -= 1
    english = english_words(args.cache) if opt["english"] else {}
    classes, candidates = word_list(by_kind, opt, budget_words, english)
    params = {k: opt[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    if opt["rank_offset"]:
        params["rank_offset"] = opt["rank_offset"]
    size = packlib.write_model(args.out, "fr", ["latin"], params, alphabet=alphabet,
                               dense=tables, words=classes)
    rels = [TATOEBA, TATOEBA_EN, GV] + [rel for _, rel in book_paths(sources)]
    paths = {rel: packlib.inside(args.cache, rel) for rel in sorted(rels)}
    info = {
        "inputs": [[rel, sha256_file(p)] for rel, p in paths.items() if os.path.exists(p)],
        "options": opt,
        "stats": STATS,
        "letters_by_kind": {k: c.letters for k, c in by_kind.items()},
        "tokens_by_kind": {k: c.tokens for k, c in by_kind.items()},
        "word_candidates": candidates,
        "words_kept": len(classes),
        "model_bytes": size,
        "model_sha256": sha256_file(args.out),
    }
    info_path = args.info or os.path.join(os.path.dirname(os.path.abspath(args.out)), "build.json")
    with open(info_path, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(json.dumps({k: v for k, v in info.items() if k != "inputs"}, ensure_ascii=False))


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    todo = ap.add_mutually_exclusive_group()
    todo.add_argument("--fetch", action="store_true", help="download the sources")
    todo.add_argument("--audit", action="store_true", help="look for evaluation text in the sources")
    todo.add_argument("--select-books", metavar="CATALOG", help="write books.txt from pg_catalog.csv")
    ap.add_argument("--cache", metavar="DIR", default=os.environ.get("GON_DATA_DIR", "data"))
    ap.add_argument("--counts-cache", metavar="DIR", help="keep the counts here (experiments)")
    ap.add_argument("--out", metavar="FILE", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--info", metavar="FILE", help="default: build.json next to --out")
    ap.add_argument("--opt", metavar="KEY=VALUE", action="append", default=[], help="see DEFAULTS")
    args = ap.parse_args()
    opt = dict(DEFAULTS)
    for key, _, value in (x.partition("=") for x in args.opt):
        if key not in DEFAULTS:
            ap.error(f"unknown option {key}")
        opt[key] = type(DEFAULTS[key])(value)
    return args, opt


def write_books_list(books):
    with open(BOOKS_LIST, "w", encoding="ascii") as f:
        f.write("# Project Gutenberg books this pack is trained on, besides the corpus's train\n"
                f"# books: written by build.py --select-books pg_catalog.csv ({len(books)} books)\n")
        for i in range(0, len(books), 12):
            f.write(" ".join(map(str, books[i:i + 12])) + "\n")


def fetch_all(cache, sources):
    for rel in (TATOEBA, TATOEBA_EN):
        fetch(cache, rel, TATOEBA_URL.format(os.path.basename(rel)))
    fetch(cache, GV, GV_URL)
    for n, rel in book_paths(sources):
        try:
            fetch(cache, rel, GUTENBERG_URL.format(n=n))
        except (OSError, http.client.HTTPException) as e:  # a book without a plain-text file: the build skips it
            print(f"pg{n}: {e}", file=sys.stderr)


def main():
    args, opt = parse_args()
    manifest = os.path.join(ROOT, "bench", "sources", "sources.json")
    with open(manifest, encoding="utf-8") as f:
        sources = json.load(f)
    if args.select_books:
        write_books_list(select_books(args.select_books, sources))
    elif args.fetch:
        fetch_all(args.cache, sources)
    elif args.audit:
        audit(args.cache, sources)
    else:
        build(args, opt, sources)


if __name__ == "__main__":
    main()

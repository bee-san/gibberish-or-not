#!/usr/bin/env python3
"""Italian pack: sources -> languages/it/model.bin and build.json, byte for byte reproducible.

    build.py fetch   --cache DIR     downloads the sources into DIR (once)
    build.py model   --cache DIR     writes model.bin and build.json (the default command)
    build.py audit   --cache DIR     searches the training text for dev and test texts
    build.py choose  CATALOG         writes books.txt from Project Gutenberg's pg_catalog.csv

What it trains on (README.md has URLs, versions, licences and sha256):

* books: the corpus's Italian Gutenberg train books and those listed in books.txt;
* tatoeba: Italian sentences of the contributors in the train split;
* news: Global Voices in Italian (OPUS, v2018q4).

English Tatoeba sentences are read only to recognise English words quoted in the others.

Sentences whose letters are those of an Italian dev or test text of the benchmark corpus are left
out, and so are paragraphs of 8+ words with hardly any common Italian word: quotations in other
languages, indexes, lists of names.

The model is a dense letter 3-gram table and a word list with frequency classes. Accents stay in
the words, and the spelling without them (`perche`, `citta`) is a rarer word. `--opt KEY=VALUE`
changes an entry of OPTIONS; README.md compares the choices. Standard library only, Python 3.10+.
"""

import argparse
import bz2
import csv
import gzip
import hashlib
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from collections import Counter

PACK = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(PACK, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "languages", "common"))
import packlib  # noqa: E402

OPTIONS = {
    "letters": "plain",  # which of LETTER_SETS
    "order": 4,  # of the letter model
    "discount": 0.75,
    "words": 0,  # how many; 0 fills the size budget
    "mixed": 0,  # 1: the letter model weighs the kinds of source as the words do; 0: by size
    "books": 1.0,  # weights of the three kinds of source in the frequencies
    "tatoeba": 1.0,
    "news": 1.0,
    "bare": 0.3,  # frequency of a spelling without accents, relative to its word's
    "elided": 1000,  # tokens with an apostrophe kept whole (c'è, dell'altro)
    "english": 50.0,  # leave out words this many times as frequent in English
    "lambda": -2.0,
    "max_word_chars": 16,
    "seg_min_letters": 6,
    "rank_offset": 0.0,  # 0: the library's default, log10 of the number of letters
}
KINDS = ("books", "tatoeba", "news")
# A word needs this many occurrences, or MIN_ONE_BLOCK if one book (or block of lines) has them all
MIN_COUNT, MIN_ONE_BLOCK = 3, 10
BLOCK_LINES = 10_000
START = 40  # letters: a text that starts like an evaluation text counts as one
MODEL_BYTES = 409_600 - 5_000  # the budget less calibration.txt, which is under 4 KB

EXPORT = "tatoeba-20261219-it"
SOURCES = {
    # Tatoeba replaces its export every week: build.json has the sha256 of the ones used
    f"{EXPORT}/ita.tsv.bz2":
        "https://downloads.tatoeba.org/exports/per_language/ita/ita_sentences_detailed.tsv.bz2",
    f"{EXPORT}/eng.tsv.bz2":
        "https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_detailed.tsv.bz2",
    "globalvoices-it/mono-v2018q4.txt.gz":
        "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/it.txt.gz",
}
ITALIAN, ENGLISH, NEWS = SOURCES
MIRROR = "https://gutenberg.pglaf.org/cache/epub/{0}/pg{0}.txt"  # Gutenberg's, for scripts
BOOK_LIST = os.path.join(PACK, "books.txt")
BOOK_COUNT = 600

ACCENTED = {"a": "à", "e": "èé", "i": "ìíî", "o": "òó", "u": "ùú"}
BASIC = "abcdefghijklmnopqrstuvwxyz"
LETTER_SETS = {
    # Accents folded into their vowel: 26 symbols
    "plain": [c + ACCENTED.get(c, "") for c in BASIC],
    # One symbol for each accented vowel: 31
    "accents": list(BASIC) + list(ACCENTED.values()),
    # One symbol for all of them: 27
    "accent": list(BASIC) + ["".join(ACCENTED.values())],
    # The 21 letters of the Italian alphabet, and one symbol for the letters of loan words: 22
    "short": [c + ACCENTED.get(c, "") for c in BASIC if c not in "jkwxy"] + ["jkwxy"],
    # The loan letters as the Italian ones they sound like: 21
    "sounds": [c + ACCENTED.get(c, "") + {"i": "jy", "c": "k", "v": "w", "s": "x"}.get(c, "")
               for c in BASIC if c not in "jkwxy"],
    # The loan letters foreign: 21
    "native": [c + ACCENTED.get(c, "") for c in BASIC if c not in "jkwxy"],
}
KNOWN = set(BASIC).union(*ACCENTED.values())
WITHOUT_ACCENTS = {ord(x): c for c, xs in ACCENTED.items() for x in xs}
# Words of one letter: a, e, è, i, o, and what elision leaves (l'alba, d'oro, c'è, s'intende)
ONE_LETTER = set("aeèiolcdmnstv")
ROMAN_NUMERAL = re.compile("[ivxlcdm]{2,}")
NEUTRAL = re.compile(r"\d|://|@")  # chunks the library doesn't read as words
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s|\n\n")
COMMON = frozenset(
    "a ad al alla alle allo ai agli anche ancora aveva avere bene c che chi ci come con così cosa "
    "cui d da dal dalla dei del della delle dello degli dell di dove due e è ed era erano essere "
    "fatto fu gli ha hanno ho i il in io l la le lei lo loro lui ma mai me mi mia mio molto n ne "
    "nei nel nella nell no noi non nostro o ogni ora per perché però più poi prima può qua quale "
    "quando quanto quella quello questa questo qui s se sempre senza si sia sono sta stato su sua "
    "sul sulla suo t te ti tu tua tuo tutti tutto un una uno v vi voi".split())


class LetterMap(dict):
    """For str.translate: known letters in lower case, `|` for others, the rest removed."""

    def __missing__(self, code):
        low = chr(code).lower()[:1]
        self[code] = None if not low.isalpha() else low if low in KNOWN else "|"
        return self[code]


# ------------------------------------------------------------------------------ sources --

def corpus_books():
    """The corpus's Italian books: those of its train split, and those of dev and test."""
    with open(os.path.join(REPO, "bench", "sources", "sources.json"), encoding="utf-8") as f:
        ids = json.load(f)["gutenberg_books"]["it"]
    held_out = 2 * max(1, round(len(ids) / 5))  # book_split in bench/scripts/make_corpus.py
    return ids[:-held_out], ids[-held_out:]


def book_files():
    """{path in the cache: book number} of every book to train on."""
    with open(BOOK_LIST, encoding="ascii") as f:
        chosen = re.sub("#.*", "", f.read()).split()
    files = {f"gutenberg/pg{n}.txt": n for n in corpus_books()[0]}
    files.update((f"gutenberg-it/pg{n}.txt", int(n)) for n in chosen)
    return files


def people(row):
    """The authors, editors and translators of a catalog row, without dates and roles."""
    names = (re.sub(r"\[.*|\d.*", "", person) for person in row["Authors"].split(";"))
    return {name.strip(" ,") for name in names} - {"", "Various", "Anonymous", "Unknown"}


def choose_books(catalog):
    """Writes books.txt: BOOK_COUNT texts in Italian alone, not in the corpus, not about language
    or in dialect, and not by anyone who worked on a dev or test book. A hash of the number picks
    them, so that they come from the whole catalog."""
    train, held_out = corpus_books()
    with open(catalog, newline="", encoding="utf-8") as f:  # NOSONAR - the caller's own file
        rows = {int(row["Text#"]): row for row in csv.DictReader(f)}
    avoid = set().union(*(people(rows[n]) for n in held_out))
    unwanted = re.compile("dictionar|language|grammar|phrase|readers|dialect")
    found = [n for n, row in rows.items()
             if row["Type"] == "Text" and row["Language"] == "it" and n not in train + held_out
             and not row["LoCC"].startswith("PC") and not people(row) & avoid
             and not unwanted.search((row["Subjects"] + row["Bookshelves"]).lower())]
    found.sort(key=lambda n: hashlib.sha256(b"it pack, book %d" % n).hexdigest())
    print(f"{len(found)} books to choose from", file=sys.stderr)
    lines = ["# Project Gutenberg books to train on besides the corpus's own (build.py choose)"]
    chosen = [str(n) for n in sorted(found[:BOOK_COUNT])]
    lines += [" ".join(chosen[i:i + 14]) for i in range(0, len(chosen), 14)]
    with open(BOOK_LIST, "w", encoding="ascii") as f:
        f.write("\n".join(lines) + "\n")


def download(url):
    """The file at `url`, or None if there is none."""
    ask = urllib.request.Request(url, headers={
        "User-Agent": "gibberish-or-not Italian pack (github.com/bee-san/gibberish-or-not)"})
    for pause in (5, 20, 60, 120, 0):
        try:
            with urllib.request.urlopen(ask, timeout=120) as reply:
                return reply.read()
        except (OSError, http.client.HTTPException) as e:
            print(f"{url}: {e}", file=sys.stderr)
            if getattr(e, "code", 0) == 404:
                return None
        time.sleep(pause)
    sys.exit(f"{url}: gave up")


def fetch_sources(cache):
    """Downloads what the cache doesn't have yet. A book without a plain-text file is skipped."""
    wanted = dict(SOURCES)
    wanted.update((rel, MIRROR.format(n)) for rel, n in book_files().items())
    for rel, url in wanted.items():
        target = packlib.inside(cache, rel)
        body = None if os.path.exists(target) else download(url)
        if body is not None:
            os.makedirs(os.path.dirname(target), exist_ok=True)  # NOSONAR - inside(cache)
            with open(target, "wb") as f:  # NOSONAR - inside(cache)
                f.write(body)
            time.sleep(0.3)


def train_sentences(cache, rel):
    """The sentences of a Tatoeba export by contributors in the train split."""
    with bz2.open(packlib.inside(cache, rel), "rt", encoding="utf-8") as f:
        rows = (line.rstrip("\n").split("\t") for line in f)
        return [unicodedata.normalize("NFC", row[2]) for row in rows
                if len(row) > 3 and packlib.tatoeba_split(row[3].replace("\\N", "-")) == "train"]


def italian_share(text):
    words = packlib.WORD_RE.findall(text.lower())
    parts = [p for w in words for p in re.split("['’]", w)]
    return len(parts), sum(p in COMMON for p in parts) / max(1, len(parts))


def raw_blocks(kind, cache, notes):
    """The text of one kind of source, in blocks: a book, or BLOCK_LINES different lines."""
    if kind == "books":
        for rel, n in book_files().items():
            path = packlib.inside(cache, rel)
            if not os.path.exists(path):
                notes["books_skipped"].append([n, "no plain-text file"])
                continue
            with open(path, encoding="utf-8", errors="replace") as f:  # NOSONAR - inside(cache)
                header = f.read(20_000).lower()
            text = packlib.gutenberg_body(path)
            share = italian_share(text)[1]
            if "copyrighted project gutenberg" in header:
                notes["books_skipped"].append([n, "copyrighted"])
            elif share < 0.25:
                notes["books_skipped"].append([n, f"{share:.0%} common Italian words"])
            else:
                notes["books_used"].append(n)
                yield text
        return
    if kind == "tatoeba":
        lines = train_sentences(cache, ITALIAN)
    else:
        with gzip.open(packlib.inside(cache, NEWS), "rt", encoding="utf-8") as f:  # NOSONAR
            lines = [unicodedata.normalize("NFC", line.strip()) for line in f]
    lines = list(dict.fromkeys(lines))
    for i in range(0, len(lines), BLOCK_LINES):
        yield "\n\n".join(lines[i:i + BLOCK_LINES])


def evaluation_texts():
    """The letters of the Italian dev and test texts, and {their first START letters: text}."""
    starts = {}
    for split in ("dev", "test"):
        with open(os.path.join(REPO, "bench", "corpus", "v1", split + ".tsv"), encoding="utf-8",
                  newline="\n") as f:
            for row in (line.rstrip("\n").split("\t", 5) for line in f if line[0] != "#"):
                key = packlib.letters_key(row[5])
                if row[1:3] == ["it", "pos"] and len(key) >= START:
                    starts[key[:START]] = f"{split} {row[4]}: {row[5][:80]}"
    return packlib.heldout_keys(REPO, "it"), starts


def clean_blocks(kind, cache, notes):
    """raw_blocks without evaluation text (or what starts like it) and without paragraphs in
    other languages."""
    keys, starts = evaluation_texts()

    def held_out(text):
        key = packlib.letters_key(text)
        return key in keys or key[:START] in starts

    dropped = Counter()
    for block in raw_blocks(kind, cache, notes):
        kept = []
        for paragraph in re.split(r"\n\s*\n", block):
            if held_out(paragraph):
                dropped["heldout"] += 1
                continue
            size, share = italian_share(paragraph)
            if size >= 8 and share < 0.1:
                dropped["foreign_words"] += size
                continue
            for sentence in SENTENCE_END.split(paragraph):
                if held_out(sentence):
                    dropped["heldout"] += 1
                else:
                    kept.append(sentence)
        yield "\n".join(kept)
    notes["dropped"][kind] = dict(sorted(dropped.items()))


# ----------------------------------------------------------------------------- counting --

def count(kind, cache):
    """{"ngrams", "words", "blocks", "lower", "elided", "notes"} of one kind of source.

    Every letter starts one 4-gram, with `|` after the end of a run, so the 4-grams have the
    shorter ones in them. `blocks` is in how many blocks a word is (book or lines), `lower`
    how often it is written in lower case."""
    notes = {"books_used": [], "books_skipped": [], "dropped": {}}
    out = {k: Counter() for k in ("ngrams", "words", "blocks", "lower", "elided")}
    letters, forms = LetterMap(), {}
    for text in clean_blocks(kind, cache, notes):
        chunks = ["\n" if NEUTRAL.search(c) else c for c in text.split()]
        run = "".join("|" if c == "\n" else c.translate(letters) for c in chunks) + "|||"
        out["ngrams"].update(zip(run, run[1:], run[2:], run[3:]))
        here = set()
        for token, n in Counter(packlib.WORD_RE.findall(" ".join(chunks))).items():
            if token not in forms:
                forms[token] = packlib.normalise_word(token)
            whole = forms[token]
            if "'" in whole:
                out["elided"][whole] += n
            # The library looks the parts of l'alba up when it doesn't know the whole
            for part, written in zip(whole.split("'"), re.split("['’]", token)):
                out["words"][part] += n
                out["lower"][part] += n * (part == written)
                here.add(part)
        out["blocks"].update(here)
    out["ngrams"] = Counter({"".join(g): n for g, n in out["ngrams"].items()})
    out["notes"] = notes
    return out


def counts_of(kind, args):
    """count(), or what an earlier run with the same --counts directory kept of it."""
    kept = args.counts and os.path.join(args.counts, kind + ".json")
    if kept and os.path.exists(kept):
        with open(kept, encoding="utf-8") as f:  # NOSONAR - the caller's own directory
            return {k: v if k == "notes" else Counter(v) for k, v in json.load(f).items()}
    counts = count(kind, args.cache)
    if kept:
        os.makedirs(args.counts, exist_ok=True)
        with open(kept, "w", encoding="utf-8") as f:  # NOSONAR - the caller's own directory
            json.dump(counts, f)
    return counts


def audit(cache):
    """Prints the dev and test texts whose first letters occur anywhere in the training text."""
    starts = evaluation_texts()[1]
    print(f"{len(starts)} starts of dev and test texts")
    for kind in KINDS:
        notes = {"books_used": [], "books_skipped": [], "dropped": {}}
        for i, text in enumerate(clean_blocks(kind, cache, notes)):
            run = packlib.letters_key(text)
            for hit in sorted({run[j:j + START] for j in range(len(run))} & starts.keys()):
                print(f"{kind}, book {notes['books_used'][i]}" if kind == "books"
                      else f"{kind}, block {i}", "has", starts[hit])
        print(f"{kind}: searched, {notes['dropped']}")


# -------------------------------------------------------------------------------- model --

def letter_model(counts, options):
    groups = LETTER_SETS[options["letters"]]
    known = set("".join(groups)) | {"|"}
    symbol = {c: i for i, group in enumerate(groups) for c in group}
    ngrams = [Counter() for _ in range(options["order"] + 1)]
    weight = {k: options[k] / counts[k]["ngrams"].total() if options["mixed"] else 1.0
              for k in KINDS}
    for kind in KINDS:
        # Scaled up, never down: rounding and the discount hardly change the statistics
        scale = weight[kind] / min(weight.values())
        for letters, count_here in counts[kind]["ngrams"].items():
            letters = "".join(c if c in known else "|" for c in letters)
            run, n = letters.split("|")[0], round(count_here * scale)
            for k in range(1, min(len(run), options["order"]) + 1):
                ngrams[k][tuple(symbol[c] for c in run[:k])] += n
    return packlib.Alphabet(groups), packlib.dense_tables(
        ngrams, len(groups), options["order"], discount=options["discount"])


def frequencies(counts, field, options):
    """{word: frequency}, the weighted mean over the kinds of source."""
    weight = sum(options[kind] for kind in KINDS)
    mean = Counter()
    for kind in KINDS:
        per_word = options[kind] / weight / counts[kind]["words"].total()
        for word, n in counts[kind][field].items():
            mean[word] += n * per_word
    return mean


def is_word(word, seen, blocks, lower):
    if not KNOWN.issuperset(word) or packlib.is_letter_run(word):
        return False
    if len(word) == 1:
        return word in ONE_LETTER
    if ROMAN_NUMERAL.fullmatch(word) and lower < 0.3 * seen:
        return False
    return seen >= (MIN_COUNT if blocks > 1 else MIN_ONE_BLOCK)


def word_frequencies(counts, options, cache):
    """The words to choose from, with the spellings without accents and without English."""
    seen, blocks, lower = (sum((counts[kind][field] for kind in KINDS), Counter())
                           for field in ("words", "blocks", "lower"))
    mean = frequencies(counts, "words", options)
    found = {w: mean[w] for w in seen if is_word(w, seen[w], blocks[w], lower[w])}
    whole = frequencies(counts, "elided", options)
    known = [w for w in whole if KNOWN.issuperset(w.replace("'", ""))]
    for word in sorted(known, key=lambda w: (-whole[w], w))[:options["elided"]]:
        found[word] = whole[word]
    for word in sorted(found):
        bare = word.translate(WITHOUT_ACCENTS)
        if bare != word and options["bare"]:
            found[bare] = max(found.get(bare, 0), found[word] * options["bare"])
    if options["english"]:
        english = Counter(part for text in train_sentences(cache, ENGLISH)
                          for w in packlib.WORD_RE.findall(text)
                          for part in packlib.normalise_word(w).split("'"))
        most = options["english"] * english.total()
        found = {w: f for w, f in found.items() if english[w] < most * f}
    return found


def digest(path):
    with open(path, "rb") as f:  # NOSONAR - inside(cache), or the build's own output
        return hashlib.sha256(f.read()).hexdigest()


def make_model(args, options):
    counts = {kind: counts_of(kind, args) for kind in KINDS}
    alphabet, tables = letter_model(counts, options)
    found = word_frequencies(counts, options, args.cache)
    # What the words leave of the budget: letters, headers, and buckets of 8 words 92% full
    fixed = 200 + 8 * len(alphabet.map) + sum(map(len, tables))
    most = options["words"] or int((MODEL_BYTES - fixed) // 32 * 8 * 0.92)
    # word_classes takes counts: frequencies in units of 1e-12
    words = packlib.word_classes({w: round(f * 1e12) for w, f in found.items()}, 1e12, most)
    params = {k: options[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    if options["rank_offset"]:
        params["rank_offset"] = options["rank_offset"]
    size = packlib.write_model(args.out, "it", ["latin"], params, alphabet, tables, words=words)
    inputs = sorted([*SOURCES, *book_files()])
    present = {rel: packlib.inside(args.cache, rel) for rel in inputs}
    report = {
        "model": {"bytes": size, "sha256": digest(args.out), "words": len(words),
                  "words_to_choose_from": len(found)},
        "options": options,
        "words_counted": {kind: counts[kind]["words"].total() for kind in KINDS},
        "letters_counted": {kind: sum(n for g, n in counts[kind]["ngrams"].items()
                                      if g[0] != "|") for kind in KINDS},
        "books_used": len(counts["books"]["notes"]["books_used"]),
        "books_skipped": counts["books"]["notes"]["books_skipped"],
        "dropped": {k: v for kind in KINDS for k, v in counts[kind]["notes"]["dropped"].items()},
        "inputs": {rel: digest(p) for rel, p in present.items() if os.path.exists(p)},
    }
    text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    with open(os.path.join(os.path.dirname(args.out), "build.json"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text[:text.index('"inputs"')])


def main():
    cli = argparse.ArgumentParser(description="Builds the Italian pack.")
    cli.add_argument("command", nargs="?", default="model",
                     choices=("model", "fetch", "audit", "choose"))
    cli.add_argument("catalog", nargs="?", help="pg_catalog.csv, for choose")
    cli.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", "data"))
    cli.add_argument("--counts", help="directory to keep the counts in, for experiments")
    cli.add_argument("--out", default=os.path.join(PACK, "model.bin"), type=os.path.abspath)
    cli.add_argument("--opt", action="append", default=[], metavar="KEY=VALUE")
    args = cli.parse_args()
    options = dict(OPTIONS)
    for key, value in (o.split("=") for o in args.opt):
        options[key] = type(OPTIONS[key])(value)
    if args.command == "choose":
        choose_books(args.catalog)
    elif args.command == "fetch":
        fetch_sources(args.cache)
    elif args.command == "audit":
        audit(args.cache)
    else:
        make_model(args, options)


if __name__ == "__main__":
    main()

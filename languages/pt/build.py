#!/usr/bin/env python3
"""Builds the Portuguese pack's model.bin and build.json from the data cache. Deterministic.

    build.py fetch  [--cache DIR]           download the sources into the cache
    build.py build  [--cache DIR]           write model.bin and build.json
    build.py choose CATALOG                 write books.txt from pg_catalog.csv (already done)

What it is trained on (README.md has the URLs, licences and sha256):

* `tatoeba`: the Portuguese sentences of Tatoeba's train contributors;
* `books`: the corpus's 14 Portuguese train books and the Project Gutenberg books of books.txt;
* `news`: the articles of the Portuguese Wikinews, and Global Voices em Português.

Paragraphs that hold a dev or test text of the benchmark corpus are left out, and so are those
in another language. The English, Spanish and French sentences of Tatoeba's train contributors
are only read to find the words that are theirs and not Portuguese.

The model: dense letter 3-grams over the letters of a text with everything else removed, and
the most frequent words with their spellings without accents. OPTIONS has the choices, README.md
the dev numbers behind them; `--set name=value` tries another one, and `--counts FILE` keeps the
counts, which don't depend on them. Standard library only, Python 3.9+.
"""

import argparse
import bz2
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
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

OPTIONS = {
    "alphabet": "full",  # a key of ALPHABETS
    "discount": 0.75,
    # How much each kind of source counts in the frequency of a word, and with mix=1 in that of
    # a letter 3-gram too (0: every letter counts once, and more than half are from old books)
    "tatoeba": 2.0,
    "books": 0.5,
    "news": 1.0,
    "mix": 1,
    # A word has to occur this often, or `rare_alone` times when only one block of text has it
    "rare": 3,
    "rare_alone": 10,
    # Classes (half a power of ten) a spelling without accents is rarer than its word; -1: none
    "accentless": 1,
    # Left out: words this many times as frequent in English, Spanish or French (0: none)
    "foreign": 50.0,
    "words": 0,  # 0: as many as the size budget has room for
    "lambda": -1.75,
    "max_word_chars": 16,
    "seg_min_letters": 6,
    # Lower than the library's own, log10 of the 37 symbols (1.57), with which Portuguese comes
    # before Spanish and French on their own short texts; 0: the library's
    "rank_offset": 1.44,
}
ALPHABETS = {
    # Every letter of Portuguese spelling, of before 1911 too
    "full": [*"abcdefghijklmnopqrstuvwxyzãõç", "áà", "â", "éè", "ê", "íì", "óò", "ô", "úùü"],
    # The accents that only mark stress folded into their vowel
    "nasal": ["aáàâ", *"bcd", "eéèê", *"fgh", "iíì", *"jklmn", "oóòô", *"pqrst", "uúùü",
              *"vwxyzãõç"],
    # The same, with è ì ò ù as foreign letters: French and Italian have them, Portuguese only
    # had them in a few old spellings
    "strict": ["aáàâ", *"bcd", "eéê", *"fgh", "ií", *"jklmn", "oóô", *"pqrst", "uúü",
               *"vwxyzãõç"],
    # The nasal vowels folded too
    "cedilla": ["aáàâã", *"bcd", "eéèê", *"fgh", "iíì", *"jklmn", "oóòôõ", *"pqrst", "uúùü",
                *"vwxyzç"],
}
LETTERS = frozenset("".join(ALPHABETS["full"]))
PLAIN = str.maketrans("ãõçáàâéèêíìóòôúùü", "aocaaaeeeiiooouuu")
ORDER = 3
BUDGET = 409_600 - 5_000  # docs/languages.md; calibration.txt takes the rest

WORD = re.compile(r"[^\W\d_]+")
# In a chunk that the library takes for an identifier: not scored, and it breaks the letters
# around it
IDENTIFIER = re.compile(r"\d|://|@")
SENTENCE = re.compile(r"(?<=[.!?…:;])\s+")
WINDOW = 40  # letters of a dev or test text that no training paragraph may have in a row
ONE_LETTER = frozenset("aeoàáéód")  # d: d'água
ROMAN = re.compile(r"[ivxlcdm]{2,}")
# Frequent words by which to tell the language of a paragraph
MARKS = {
    "pt": "o os as um uma uns do dos da das no na nos nas ao aos à às á ás pelo pela e é em não "
          "com por mais mas foi são está ser ter tem seu sua eu você ele ela elle isso isto que "
          "de para se me te lhe esse essa este esta muito já só até também nós era",
    "en": "the of and to is that it for was are with his they be at have this from by not but "
          "what all were we when your can there an which their will would she he him her you my",
    "es": "el los las un una unos del al y es en no con por más pero fue son está ser su sus yo "
          "usted él ella eso esto lo le les muy hay la que como hasta donde de para se me te",
    "fr": "le les la un une des du au aux et est en ne pas avec par plus mais sont être son sa ses "
          "je vous il elle ce cette dans que qui nous sur pour de se me te",
    "it": "il lo la gli le i di del della e è in non con per più ma era sono essere suo sua io "
          "che un una al alla dei nel si ha questo quello come anche",
    "la": "et in est non ad cum sed ut ex ab per quod qui quae sunt esse ejus eius nec enim autem",
}
MARKS = {code: frozenset(words.split()) for code, words in MARKS.items()}

TATOEBA = "tatoeba-20261219-pt/{0}_sentences_detailed.tsv.bz2"
WIKINEWS = "wikinews-pt/ptwikinews-20261201-pages-articles.xml.bz2"
GLOBAL_VOICES = "globalvoices-pt/GlobalVoices-v2018q4-mono-pt.txt.gz"
# Tatoeba replaces its export every week and Wikimedia drops old dumps: build.json has the sha256
FILES = {
    WIKINEWS: "https://dumps.wikimedia.org/ptwikinews/20261201/" + os.path.basename(WIKINEWS),
    GLOBAL_VOICES: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/pt.txt.gz",
}
FILES.update((TATOEBA.format(x), "https://downloads.tatoeba.org/exports/per_language/"
              f"{x}/{x}_sentences_detailed.tsv.bz2") for x in ("por", "eng", "spa", "fra"))
BOOK_URL = "https://gutenberg.pglaf.org/cache/epub/{0}/pg{0}.txt"  # the mirror for robots
BOOKS_TXT = os.path.join(HERE, "books.txt")


# ------------------------------------------------------------------------------ files --

def corpus_books():
    """The benchmark corpus's Portuguese books: those in train, those in dev or test
    (bench/scripts/make_corpus.py, book_split), and every book number of its manifest."""
    with open(os.path.join(ROOT, "bench", "sources", "sources.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    books = manifest["gutenberg_books"]["pt"]
    in_train = len(books) - 2 * round(len(books) / 5)
    known = {int(x) for x in re.findall(r"gutenberg/pg(\d+)\.txt", " ".join(manifest["files"]))}
    return books[:in_train], books[in_train:], known


def book_files():
    with open(BOOKS_TXT, encoding="ascii") as f:
        chosen = " ".join(line for line in f if line[0] != "#").split()
    return ([f"gutenberg/pg{n}.txt" for n in corpus_books()[0]]
            + [f"gutenberg-pt/pg{n}.txt" for n in chosen])


def get(url):
    agent = "gibberish-or-not-pt-pack/1.0 (https://github.com/bee-san/gibberish-or-not)"
    for attempt in range(5):
        time.sleep(0.3 + 10 * attempt)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}),
                                        timeout=300) as reply:
                return reply.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print(url, e, file=sys.stderr)
        except OSError as e:
            print(url, e, file=sys.stderr)
    sys.exit(f"can't download {url}")


def fetch(cache):
    wanted = dict(FILES)
    for rel in book_files():
        wanted[rel] = BOOK_URL.format(re.search(r"\d+", os.path.basename(rel))[0])

    def one(item):
        path = packlib.inside(cache, item[0])
        if os.path.exists(path):
            return
        data = get(item[1])
        if data is None:
            print("no file:", item[1], file=sys.stderr)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - inside the cache
        with open(path + ".new", "wb") as f:  # NOSONAR - inside the cache
            f.write(data)
        os.replace(path + ".new", path)  # NOSONAR - inside the cache

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, wanted.items()))


def people(field):
    """The names in a catalog row's Authors, without dates and roles."""
    names = set()
    for person in field.split(";"):
        parts = (part.strip() for part in person.partition("[")[0].split(","))
        names.add(", ".join(part for part in parts if part and not re.search(r"\d", part)))
    return names - {"", "Anonymous", "Unknown", "Various"}


def choose_books(catalog):
    """Writes books.txt: the Portuguese texts of the catalog that aren't in the corpus's
    manifest, about language, or by somebody who worked on a dev or test book."""
    with open(catalog, newline="", encoding="utf-8") as f:  # NOSONAR - the user's own file
        rows = {int(row["Text#"]): row for row in csv.DictReader(f)}
    _, held, known = corpus_books()
    avoid = set().union(*(people(rows[n]["Authors"]) for n in held))
    about_language = re.compile("dictionar|grammar|language|phrase book|readers", re.I)
    chosen = [n for n, row in sorted(rows.items())
              if (row["Type"], row["Language"].strip()) == ("Text", "pt") and n not in known
              and not row["LoCC"].startswith("PC")
              and not about_language.search(row["Subjects"] + row["Bookshelves"])
              and avoid.isdisjoint(people(row["Authors"]))]
    with open(BOOKS_TXT, "w", encoding="ascii") as f:
        f.write(f"# The {len(chosen)} Project Gutenberg books `build.py choose` picked\n")
        for i in range(0, len(chosen), 15):
            print(*chosen[i:i + 15], file=f)


# ------------------------------------------------------------------------- paragraphs --

def tatoeba(cache, language):
    """The sentences of the contributors in the corpus's train split."""
    path = packlib.inside(cache, TATOEBA.format(language))
    with bz2.open(path, "rt", encoding="utf-8") as f:  # NOSONAR - inside the cache
        for _, _, text, user, *_ in (line.split("\t") for line in f):
            if packlib.tatoeba_split("-" if user == "\\N" else user) == "train":
                yield text


def global_voices(cache):
    path = packlib.inside(cache, GLOBAL_VOICES)
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:  # NOSONAR - as above
        yield from f


def wikinews(cache):
    """The prose of the articles: lines of wikitext that end like a sentence, with the markup
    taken out."""
    with bz2.open(packlib.inside(cache, WIKINEWS)) as f:  # NOSONAR - inside the cache
        for _, page in ElementTree.iterparse(f):  # NOSONAR - Wikimedia's own dump
            if not page.tag.endswith("}page"):
                continue
            ns = page.tag[:-len("page")]
            if page.findtext(ns + "ns") == "0" and page.find(ns + "redirect") is None:
                yield from prose(page.findtext(f"{ns}revision/{ns}text") or "")
            page.clear()


def prose(wikitext):
    text = re.sub(r"<!--.*?-->|<ref[^>]*/>|<(ref|gallery|math)\b.*?</\1>", "", wikitext, flags=re.S)
    before = None
    while before != text:  # templates and tables, the innermost first
        before, text = text, re.sub(r"\{\{[^{}]*\}\}|\{\|[^{}]*\|\}", "", text)
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]", r"\1", text)
    text = re.sub(r"\[\w+://([^\]]*)\]", lambda link: link[1].partition(" ")[2], text)
    text = html.unescape(re.sub(r"<[^<>]*>|'{2,}", "", text))
    for line in map(str.strip, text.split("\n")):
        if (line[:1].isalpha() or line[:1] in tuple("\"“«—")) and line.rstrip("\"”»")[-1:] in tuple(".!?"):
            # Not the links to other languages, `es:Acusado de ...`, or what is left of a table
            if not re.match(r"[a-z]{2,3}:", line) and not re.search(r"[|{}\[\]=]", line):
                yield line


def documents(kind, cache):
    """(name, paragraphs) of one kind of source: a book, or 10,000 different lines."""
    if kind == "books":
        for rel in book_files():
            yield rel, None  # the worker reads it
        return
    for name in {"tatoeba": ["tatoeba"], "news": ["wikinews", "global_voices"]}[kind]:
        rows = tatoeba(cache, "por") if name == "tatoeba" else globals()[name](cache)
        lines = list(dict.fromkeys(unicodedata.normalize("NFC", x.strip()) for x in rows))
        for i in range(0, len(lines), 10_000):
            yield f"{name} {i // 10_000}", lines[i:i + 10_000]


def read_book(path):
    """The paragraphs of a book, or why it isn't used."""
    if not os.path.exists(path):
        return "no plain-text file"
    with open(path, encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
        if "copyrighted project gutenberg" in f.read(20_000).lower():
            return "copyrighted"
    text = packlib.gutenberg_body(path)
    tokens = WORD.findall(text.lower())
    share = sum(t in MARKS["pt"] for t in tokens) / max(1, len(tokens))
    return re.split(r"\n\s*\n", text) if share >= 0.2 else f"not Portuguese ({share:.2f})"


def is_foreign(paragraph):
    tokens = WORD.findall(paragraph.lower())
    marks = {code: sum(t in words for t in tokens) for code, words in MARKS.items()}
    return len(tokens) >= 6 and max(marks, key=marks.get) != "pt"


class Letters(dict):
    """For str.translate: `choose(letter)` for a letter, in lower case, and nothing for any
    other character but `|`."""

    def __init__(self, choose):
        super().__init__({ord("|"): "|"})
        self.choose = choose

    def __missing__(self, code):
        char = chr(code)
        self[code] = value = self.choose(char.lower()) if char.isalpha() else None
        return value


LOWER = Letters(str)
# `|` for a letter that isn't Portuguese: the n-grams stop there
SYMBOLS = Letters(lambda lower: lower[0] if lower[0] in LETTERS else "|")


def evaluation_texts():
    """The letters of the dev and test texts, and {piece: windows}: the first WINDOW letters of
    the long ones, by every piece of half that length in them."""
    held = packlib.heldout_keys(ROOT, "pt")
    pieces = {}
    for window in sorted({key[:WINDOW] for key in held if len(key) >= WINDOW}):
        for i in range(WINDOW // 2 + 1):
            pieces.setdefault(window[i:i + WINDOW // 2], []).append(window)
    return held, pieces


def holds_evaluation_text(paragraph, held, pieces):
    """Is it, or one of its sentences, a dev or test text, or does a long one start inside it?
    Wherever a window is, one of its pieces starts at a multiple of the piece's length."""
    letters = paragraph.translate(LOWER)
    half = WINDOW // 2
    return (letters in held
            or any(window in letters for i in range(0, len(letters) - half + 1, half)
                   for window in pieces.get(letters[i:i + half], ()))
            or any(sentence.translate(LOWER) in held for sentence in SENTENCE.split(paragraph)))


# --------------------------------------------------------------------------- counting --

def tally(document):
    """The counts of one document. JSON-friendly: {"3": {"ção": 12, ...}, "words": ...}."""
    name, paragraphs, cache, held, pieces = document
    if paragraphs is None:
        paragraphs = read_book(packlib.inside(cache, name))
        if isinstance(paragraphs, str):
            return {"skipped": {f"{name}: {paragraphs}": 1}}
    kept, stats = [], Counter()
    for p in paragraphs:
        if holds_evaluation_text(p, held, pieces):
            stats["evaluation"] += 1
        elif is_foreign(p):
            stats["foreign"] += 1
        else:
            stats["paragraphs"] += 1
            kept += ("|" if IDENTIFIER.search(chunk) else chunk for chunk in p.split())
            kept.append("|")
    text = " ".join(kept)
    letters = text.translate(SYMBOLS)
    out = {"stats": stats}
    for n in range(1, ORDER + 1):
        grams = Counter(letters[i:i + n] for i in range(len(letters) - n + 1))
        out[str(n)] = {g: c for g, c in grams.items() if "|" not in g}
    words, capitals = Counter(), Counter()
    for token, c in Counter(WORD.findall(text)).items():
        word = packlib.normalise_word(token)
        words[word] += c
        capitals[word] += c * token.isupper()
    return {**out, "words": words, "capitals": capitals, "documents": dict.fromkeys(words, 1)}


def count(cache, jobs):
    """{kind: counts} of the Portuguese sources, and the other languages' word frequencies."""
    evaluation = evaluation_texts()
    result = {}
    with multiprocessing.Pool(jobs) as pool:
        for kind in ("tatoeba", "books", "news"):
            total = result[kind] = {}
            work = ((*d, cache, *evaluation) for d in documents(kind, cache))
            for counts in pool.imap(tally, work):
                for table, rows in counts.items():
                    total.setdefault(table, Counter()).update(rows)
            print(kind, dict(total["stats"]), file=sys.stderr)
    for language in ("eng", "spa", "fra"):
        words = Counter()
        for text in tatoeba(cache, language):
            words.update(map(packlib.normalise_word, WORD.findall(text)))
        result[language] = words
    return result


# ------------------------------------------------------------------------------ model --

def letter_model(counts, options):
    """The alphabet and the n-gram tables."""
    alphabet = packlib.Alphabet(ALPHABETS[options["alphabet"]])
    kinds = [(counts[k], options[k]) for k in ("tatoeba", "books", "news") if options[k]]
    everything = sum(sum(c["1"].values()) for c, _ in kinds)
    weights = sum(weight for _, weight in kinds)
    grams = [Counter() for _ in range(ORDER + 1)]
    for c, weight in kinds:
        times = weight / weights * everything / sum(c["1"].values()) if options["mix"] else 1
        for n in range(1, ORDER + 1):
            for gram, seen in c[str(n)].items():
                if alphabet.map.keys() >= set(gram):
                    grams[n][tuple(alphabet.map[x] for x in gram)] += math.ceil(seen * times)
    return alphabet, packlib.dense_tables(grams, alphabet.size, ORDER, options["discount"])


def is_word(word, letters, mostly_capitals):
    """Not a stray letter, a run of one letter or a Roman numeral, and all Portuguese letters."""
    if packlib.is_letter_run(word) or (mostly_capitals and ROMAN.fullmatch(word)):
        return False
    return letters.issuperset(word) and (len(word) > 1 or word in ONE_LETTER)


def frequencies(counts, options):
    """{word: share of the text} of every word that is good enough for the list, and the
    words left out because they are another language's."""
    kinds = [(counts[k], options[k]) for k in ("tatoeba", "books", "news") if options[k]]
    weights = sum(weight for _, weight in kinds)
    sizes = [weight / weights / sum(c["words"].values()) for c, weight in kinds]
    others = [(counts[x], sum(counts[x].values())) for x in ("eng", "spa", "fra")]
    good, foreign = {}, set()
    letters = set("".join(ALPHABETS[options["alphabet"]]))
    for word in sorted(set().union(*(c["words"] for c, _ in kinds))):
        n, capitals, places = (sum(c[table].get(word, 0) for c, _ in kinds)
                               for table in ("words", "capitals", "documents"))
        if (n < options["rare" if places > 1 else "rare_alone"]
                or not is_word(word, letters, 2 * capitals > n)):
            continue
        share = sum(c["words"].get(word, 0) * size for (c, _), size in zip(kinds, sizes))
        elsewhere = max(c.get(word, 0) / total for c, total in others)
        if options["foreign"] and elsewhere >= options["foreign"] * share:
            foreign.add(word)
        else:
            good[word] = share
    return good, foreign


def word_model(shares, foreign, options, room):
    """{word: class} of the most frequent words that have room with their accentless forms."""
    scale = 10 ** 12
    classes = packlib.word_classes({w: round(p * scale) for w, p in shares.items()}, scale, len(shares))
    chosen = {}
    for word, c in classes.items():  # the most frequent first
        entries = {word: c}
        plain = word.translate(PLAIN)
        if options["accentless"] >= 0 and plain not in classes and plain not in foreign:
            entries.setdefault(plain, min(15, c + options["accentless"]))
        new = entries.keys() - chosen.keys()
        if len(chosen) + len(new) > room:
            break
        chosen.update((w, entries[w]) for w in sorted(new))
    return chosen


def room_for_words(alphabet, tables):
    """How many words fit the budget next to the letters (packlib.write_model's layout)."""
    fixed = 200 + 8 * len(alphabet.map) + sum(map(len, tables))
    return math.floor((BUDGET - fixed) // 32 * 8 * 0.92)


def sha256(path):
    with open(path, "rb") as f:  # NOSONAR - our own output, or a file inside the cache
        return hashlib.sha256(f.read()).hexdigest()


def build(args, options):
    if args.counts and os.path.exists(args.counts):
        with open(args.counts, encoding="utf-8") as f:  # NOSONAR - the user's own file
            counts = json.load(f)
    else:
        counts = count(args.cache, args.jobs)
        if args.counts:
            with open(args.counts, "w", encoding="utf-8") as f:  # NOSONAR - as above
                json.dump(counts, f, ensure_ascii=False)
    alphabet, tables = letter_model(counts, options)
    shares, foreign = frequencies(counts, options)
    words = word_model(shares, foreign, options, options["words"] or room_for_words(alphabet, tables))
    parameters = {k: options[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    if options["rank_offset"]:
        parameters["rank_offset"] = options["rank_offset"]
    model = os.path.join(args.out, "model.bin")
    size = packlib.write_model(model, "pt", ["latin"], parameters, alphabet=alphabet, dense=tables,
                               words=words)
    if size > BUDGET:
        sys.exit(f"model.bin has {size} bytes, over {BUDGET}")
    inputs = {rel: packlib.inside(args.cache, rel) for rel in sorted([*FILES, *book_files()])}
    kinds = {k: counts[k] for k in ("tatoeba", "books", "news")}
    info = {
        "options": options,
        "words": {"kept": len(words), "candidates": len(shares), "left_out_as_foreign": len(foreign)},
        "counted": {k: {"letters": sum(c["1"].values()), "words": sum(c["words"].values()),
                        **dict(sorted(c["stats"].items()))} for k, c in kinds.items()},
        "skipped": sorted(counts["books"].get("skipped", ())),
        "model": {"bytes": size, "sha256": sha256(model)},
        "inputs": {rel: sha256(path) for rel, path in inputs.items() if os.path.exists(path)},
    }
    with open(os.path.join(args.out, "build.json"), "w", encoding="utf-8") as f:  # NOSONAR
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(json.dumps({**info, "inputs": len(info["inputs"])}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("command", choices=["fetch", "build", "choose"])
    parser.add_argument("catalog", nargs="?", help="pg_catalog.csv, for choose")
    parser.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", "data"))
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("--counts", metavar="FILE")
    parser.add_argument("--out", metavar="DIR", default=HERE)
    parser.add_argument("--set", metavar="NAME=VALUE", action="append", default=[])
    args = parser.parse_args()
    options = dict(OPTIONS)
    for name, value in (item.split("=", 1) for item in args.set):
        options[name] = type(OPTIONS[name])(value)
    if args.command == "choose":
        choose_books(args.catalog)
    elif args.command == "fetch":
        fetch(args.cache)
    else:
        build(args, options)


if __name__ == "__main__":
    main()

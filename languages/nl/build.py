#!/usr/bin/env python3
"""Builds languages/nl/model.bin, the Dutch pack, from the data cache. Deterministic.

    python3 languages/nl/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/nl/build.py [--cache DIR]          # model.bin, build.json

Four kinds of text are counted (README.md here has URLs, licences and sha256):

* books: the corpus's 14 Dutch Gutenberg train books, and the other Dutch Project Gutenberg
  books (public domain in the USA) that `more_books` picks from the catalog;
* tatoeba: Dutch sentences of the contributors in the train split (CC BY 2.0 FR);
* voices: Global Voices in het Nederlands (OPUS GlobalVoices v2018q4, CC BY 3.0);
* gov: a fixed sample of the news, questions and answers, theme pages, weblogs and speeches of
  rijksoverheid.nl, the Dutch government's site (CC0 1.0). Most of the books are in the
  spelling before 1934 or 1947 (`zoo`, `menschen`); this is modern written Dutch.

The English Tatoeba sentences of the train split (CC BY 2.0 FR) only show which words are
English.

`count` leaves out every paragraph with a dev or test text of the benchmark corpus in it, and
paragraphs in English, German or French. The model is a dense 3-gram table over the letters
without spaces, so that space-less text scores like spaced text, and the most frequent words,
each with its spelling without accents (`financiele`), as many as fit the size budget.

Every key of OPTIONS is a command-line option; README.md has the dev numbers behind the
defaults. `--counts FILE` keeps the counts between such experiments (delete it after changing
the code above "the model"). Standard library only, Python 3.9+.
"""

import argparse
import bz2
import collections
import csv
import gzip
import hashlib
import html
import http.client
import itertools
import json
import multiprocessing.pool
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

OPTIONS = {
    # strict: a-z é ë ï è ö ü, other letters are foreign, which keeps French text French; full:
    # rarer accents belong to their letter; small: a-z é ë ï ö; folded: a-z, with every accent
    "alphabet": "strict",
    "discount": 0.75,
    # How many times the n-grams of the modern sources count (the books: once)
    "modern": 1,
    # Weights of the kinds of source in the word frequencies
    "books": 1.0,
    "tatoeba": 2.0,
    "voices": 0.5,
    "gov": 1.0,
    # A word needs this many occurrences, or `min_single` when only one book or block has it
    "min_count": 3,
    "min_single": 10,
    # How many classes rarer a spelling without accents is than its word (-1: not in the list)
    "accentless": 1,
    # Words this many times as frequent in English as in Dutch are left out
    "english": 50.0,
    # Single letters that are words: `u`, `'t`, `'s`
    "single": "uts",
    # Parameters of the pack (rank_offset 0: the library's default, 1.51 for 32 letters, which
    # puts Dutch before the other languages on some of their short texts)
    "lambda": -1.5,
    "max_word_chars": 16,
    "seg_min_letters": 5,
    "rank_offset": 1.42,
}
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~3.7 KB
MODEL_BUDGET = 409_600 - 5_000

CATALOG = "gutenberg-nl/pg_catalog-20261224.csv"
TATOEBA = "tatoeba-nl/nld_sentences_detailed-20261219.tsv.bz2"
ENGLISH = "tatoeba-nl/eng_sentences_detailed-20261219.tsv.bz2"
VOICES = "globalvoices-nl/GlobalVoices-v2018q4-mono-nl.txt.gz"
GOV = "rijksoverheid-nl/pages-20261224.jsonl.gz"
# Catalog and Tatoeba are replaced every day and week: build.json has the sha256 of ours
DOWNLOADS = {
    CATALOG: "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv",
    TATOEBA: "https://downloads.tatoeba.org/exports/per_language/nld/nld_sentences_detailed.tsv.bz2",
    ENGLISH: "https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_detailed.tsv.bz2",
    VOICES: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/nl.txt.gz",
}
# Project Gutenberg asks robots to use a mirror
BOOK_URL = "https://gutenberg.pglaf.org/cache/epub/{0}/pg{0}.txt"
GOV_SITEMAP = "https://www.rijksoverheid.nl/sitemap.xml"
# The pages with running text (the rest are documents' cover pages, agendas and contacts)
GOV_PAGES = re.compile(r"/actueel/(nieuws|weblogs)/|/documenten/vraag-en-antwoord/|\.nl/themas/"
                       r"|/documenten/[\d/]+/[^/]*toespraak")
GOV_WANTED = 6000
USER_AGENT = "gibberish-or-not-nl-pack/1.0 (https://github.com/bee-san/gibberish-or-not)"

# Dev and test texts of this many letters and more are looked for anywhere in a paragraph, the
# others as whole paragraphs and sentences. A book with MAX_SHARED paragraphs that have a long
# one is left out.
LONG = 40
MAX_SHARED = 3
BLOCK = 10_000  # lines of a source without documents that are counted as one

ACCENTS = "éëïèöü"
RARE = {"a": "áàâä", "c": "ç", "e": "ê", "i": "íî", "n": "ñ", "o": "óòô", "u": "úùû"}
AZ = "abcdefghijklmnopqrstuvwxyz"
ALPHABETS = {
    "full": [c + RARE.get(c, "") for c in AZ] + list(ACCENTS),
    "strict": list(AZ + ACCENTS),
    "small": list(AZ + "éëïö"),
    "folded": [c + RARE.get(c, "") + {"e": "éëè", "i": "ï", "o": "ö", "u": "ü"}.get(c, "") for c in AZ],
}
LETTERS = "".join(ALPHABETS["full"])
WITHOUT_ACCENTS = {ord(c): group[0] for group in ALPHABETS["folded"] for c in group}

TOKEN = packlib.WORD_RE
NEUTRAL = re.compile(r"[\d@]|://")
NOT_A_LETTER = re.compile(r"(?!\|)[\W\d_]")
FOREIGN_LETTER = re.compile(f"[^{LETTERS}]")
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s")
ROMAN = re.compile(r"[ivxlcdm]{2,}")
# Words that tell the languages apart: a paragraph goes to the language with the most of them
COMMON = {name: frozenset(words.split()) for name, words in {
    "nl": """de en van het een in is dat op te zijn met voor niet die aan er om ook als dan maar bij of
        uit nog naar heeft hij ik je ze zij we wij u was worden wordt door over tot hebben kan geen
        meer had wel al zich haar hem deze dit zou kunnen moet mijn wat werd waren na nu zoo zo hun
        daar toen onder tegen veel men mij deed omdat want hier alle eene den der des waar wil goed
        zal moeten heb bent jij jullie ons onze""",
    "en": """the and to that it for with his they be at have this from by but some we can out other were
        there when up your how said an each she which do their time if about many then them would
        like these make him two look could did people my know than who been now you not""",
    "de": """und ist nicht ich sie das mit den dem auf für von zu ein eine einen sich auch wie wird sind
        war aber oder wenn nur noch nach bei aus um hat werden kann mein sein wir uns zum zur durch
        über vor daß dass der die des im""",
    "fr": """le la les et est un une que qui dans pour pas sur ce il elle vous nous je ne se au aux avec
        sont par plus mais ou du des son sa ses tout cette comme être fait leur""",
}.items()}


# ------------------------------------------------------------------------- downloads --

def get(url):
    """The bytes at `url`. Tries again after a network error, but not when refused (403)."""
    for wait in (5, 15, 45, 0):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as r:
                return r.read()
        except (OSError, http.client.HTTPException) as e:
            if not wait or getattr(e, "code", None) in (403, 404, 410):
                raise
            time.sleep(wait)


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - path comes from inside(cache, ...)
    with open(path + ".part", "wb") as f:  # NOSONAR - see above
        f.write(data)
    os.replace(path + ".part", path)  # NOSONAR - see above


def gov_page(url):
    """The running text of a page of rijksoverheid.nl, None unless its metadata says CC0."""
    time.sleep(0.5)  # be polite to the server
    try:
        page = get(url).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return None
        raise
    _, main, rest = page.partition("<main")
    if not main or 'DCTERMS.rights" content="CC0 1.0' not in page:
        return None
    text = rest.partition("</main>")[0].partition(">")[2]
    text = re.sub(r"<(script|style|nav)\b.*?</\1>", " ", text, flags=re.S)
    text = re.sub(r"</?(?:p|li|ul|ol|h\d|div|td|th|tr|table|section|br|dt|dd)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    return "\n".join(filter(None, (" ".join(line.split()) for line in text.split("\n"))))


def fetch_gov(path):
    """The GOV_WANTED first pages by the hash of their address, as JSON lines [url, text]."""
    def locations(xml):
        return re.findall(r"<loc>([^<]*)</loc>", xml.decode())
    with multiprocessing.pool.ThreadPool(3) as pool:
        urls = set(itertools.chain(*map(locations, pool.imap(get, locations(get(GOV_SITEMAP))))))
        urls = sorted(filter(GOV_PAGES.search, urls), key=lambda u: hashlib.sha256(u.encode()).digest())
        urls = sorted(urls[:GOV_WANTED])
        rows = [json.dumps(row, ensure_ascii=False) + "\n" for row in zip(urls, pool.imap(gov_page, urls)) if row[1]]
    print(f"rijksoverheid.nl: {len(rows)} of {len(urls)} pages kept", file=sys.stderr)
    save(path, gzip.compress("".join(rows).encode(), mtime=0))


def fetch(cache, sources):
    """Downloads what isn't in the cache yet."""
    for rel, url in DOWNLOADS.items():
        if not os.path.exists(packlib.inside(cache, rel)):
            save(packlib.inside(cache, rel), get(url))
    for rel in books(cache, sources):
        path = packlib.inside(cache, rel)
        if not os.path.exists(path):
            try:
                save(path, get(BOOK_URL.format(rel.split("pg")[1][:-len(".txt")])))
            except urllib.error.HTTPError as e:  # no plain-text file: the build leaves it out
                print(rel, e, file=sys.stderr)
            time.sleep(0.3)
    if not os.path.exists(packlib.inside(cache, GOV)):
        fetch_gov(packlib.inside(cache, GOV))


# ------------------------------------------------------------------------------ texts --

def corpus_books(sources):
    """The corpus's Dutch books in train, and in dev and test (book_split, make_corpus.py)."""
    ids = sources["gutenberg_books"]["nl"]
    train = len(ids) - 2 * max(1, round(len(ids) * 0.2))
    return ids[:train], ids[train:]


def people(row):
    """The authors, translators and editors of a catalog row, without dates and roles."""
    return {re.sub(r"[\d\[].*", "", name).strip(" ,-") for name in row["Authors"].split(";")} - {""}


def more_books(cache, sources):
    """The other Dutch Gutenberg books: in Dutch only, not in the corpus's manifest, not about
    language (dictionaries, grammars, readers), by nobody who made a dev or test book."""
    with open(packlib.inside(cache, CATALOG), newline="", encoding="utf-8") as f:  # NOSONAR - inside the cache
        rows = {row["Text#"]: row for row in csv.DictReader(f)}
    held = set().union(*(people(rows[str(n)]) for n in corpus_books(sources)[1]))
    about = re.compile("dictionar|language and languages|grammar|phrase books|readers", re.I)
    return sorted(int(n) for n, row in rows.items()
                  if (row["Type"], row["Language"].strip()) == ("Text", "nl")
                  and f"gutenberg/pg{n}.txt" not in sources["files"]
                  and not about.search(row["Subjects"] + row["Bookshelves"]) and not people(row) & held)


def books(cache, sources):
    return ([f"gutenberg/pg{n}.txt" for n in corpus_books(sources)[0]]
            + [f"gutenberg-nl/pg{n}.txt" for n in more_books(cache, sources)])


def tatoeba(path):
    """The sentences of the contributors in the train split."""
    with bz2.open(path, "rt", encoding="utf-8") as f:  # NOSONAR - inside the cache
        for _, _, text, user, *_ in (line.rstrip("\n").split("\t") for line in f):
            if packlib.tatoeba_split("-" if user == "\\N" else user) == "train":
                yield text


def lines_of(kind, cache):
    path = packlib.inside(cache, {"tatoeba": TATOEBA, "voices": VOICES, "gov": GOV}[kind])
    if kind == "tatoeba":
        yield from tatoeba(path)
        return
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
        for line in f:
            yield from json.loads(line)[1].split("\n") if kind == "gov" else [line.strip()]


def documents(kind, cache, sources):
    """(name, paragraphs) of one kind of source: a book (read later, by the worker), or BLOCK
    different lines."""
    if kind == "books":
        yield from ((rel, None) for rel in books(cache, sources))
        return
    lines = iter(dict.fromkeys(unicodedata.normalize("NFC", x) for x in lines_of(kind, cache) if x))
    for n in itertools.count():
        block = list(itertools.islice(lines, BLOCK))
        if not block:
            return
        yield f"{kind}:{n}", block


def held_out(paragraph, keys, starts):
    """Which kind of dev or test text a paragraph has in it: "long", "short" or None."""
    key = packlib.letters_key(paragraph)
    if any(key.startswith(text, i) for i in range(len(key) - LONG + 1)
           for text in starts.get(key[i:i + LONG], ())):
        return "long"
    if key in keys or any(packlib.letters_key(s) in keys for s in SENTENCE_END.split(paragraph)):
        return "short"
    return None


def language(paragraph):
    """The language with the most common words in a paragraph of 6+ words, else Dutch."""
    tokens = [t.lower() for t in TOKEN.findall(paragraph)]
    if len(tokens) < 6:
        return "nl"
    return max(COMMON, key=lambda name: sum(t in COMMON[name] for t in tokens))  # nl wins ties


WORKER = {}


def start_worker(cache):
    keys = packlib.heldout_keys(ROOT, "nl")
    starts = collections.defaultdict(list)
    for key in keys:
        if len(key) >= LONG:
            starts[key[:LONG]].append(key)
    WORKER.update(cache=cache, keys=keys, starts=dict(starts))


def read_book(name):
    """The paragraphs of a book, or None and why it is left out."""
    path = packlib.inside(WORKER["cache"], name)
    if not os.path.exists(path):
        return None, "no plain-text file"
    with open(path, encoding="utf-8", errors="replace") as f:  # NOSONAR - inside the cache
        if "copyrighted project gutenberg" in f.read(20_000).lower():
            return None, "copyrighted"
    return packlib.gutenberg_body(path).split("\n\n"), None


def why_not(kept, dropped):
    """Why a book is left out after cleaning, or None."""
    if dropped["held_out_long"] >= MAX_SHARED:
        return f"has {dropped['held_out_long']} dev or test texts"
    tokens = [t.lower() for t in TOKEN.findall("\n".join(kept)[:200_000])]
    common = sum(t in COMMON["nl"] for t in tokens) / max(1, len(tokens))
    return f"not mostly Dutch ({common:.2f} common words)" if common < 0.25 else None


def count(document):
    """What `documents` yields -> (name, why it is left out or None, counts, dropped)."""
    name, paragraphs = document
    is_book, why = paragraphs is None, None
    if is_book:
        paragraphs, why = read_book(name)
    kept, dropped = [], collections.Counter()
    for p in paragraphs or ():
        held = held_out(p, WORKER["keys"], WORKER["starts"])
        if held:
            dropped["held_out_" + held] += 1
        elif language(p) != "nl":
            dropped["other_language"] += 1
        else:
            kept.append(p)
    if is_book:
        why = why or why_not(kept, dropped)
    return name, why, None if why else count_paragraphs(kept), dropped


def count_paragraphs(paragraphs):
    """Letter 3-grams (`|`: a break), words and words written in capitals only."""
    text = " ".join("|" if NEUTRAL.search(chunk) else chunk for p in paragraphs for chunk in p.split())
    text = text.replace("ĳ", "ij").replace("Ĳ", "IJ")
    letters = FOREIGN_LETTER.sub("|", NOT_A_LETTER.sub("", text.lower())) + "||"
    words, capitals = collections.Counter(), collections.Counter()
    for token, n in collections.Counter(TOKEN.findall(text)).items():
        word = packlib.normalise_word(token)
        words[word] += n
        capitals[word] += n * token.isupper()
    return {"grams": collections.Counter(map("".join, zip(letters, letters[1:], letters[2:]))),
            "words": words, "capitals": capitals, "places": collections.Counter(words.keys())}


def count_all(args, sources):
    """{kind: counts}, the English words and what was read, from --counts when it is there."""
    if args.counts and os.path.exists(args.counts):
        with gzip.open(args.counts, "rt", encoding="utf-8") as f:  # NOSONAR - the user's own file
            return json.load(f)
    result = {"counts": {}, "read": {}}
    with multiprocessing.Pool(args.jobs, start_worker, (args.cache,)) as pool:
        for kind in ("books", "tatoeba", "voices", "gov"):
            total = {name: collections.Counter() for name in ("grams", "words", "capitals", "places")}
            read = {"used": 0, "left_out": {}, "paragraphs_dropped": collections.Counter()}
            # imap keeps the order: the result doesn't depend on the number of workers
            for name, why, counts, dropped in pool.imap(count, documents(kind, args.cache, sources)):
                if why:
                    read["left_out"][name] = why
                    continue
                read["used"] += 1
                read["paragraphs_dropped"].update(dropped)
                for key, counter in total.items():
                    counter.update(counts[key])
            read["paragraphs_dropped"] = dict(sorted(read["paragraphs_dropped"].items()))
            read["words"] = sum(total["words"].values())
            read["letters"] = sum(n for g, n in total["grams"].items() if g[0] != "|")
            result["counts"][kind], result["read"][kind] = total, read
    result["english"] = count_paragraphs(list(tatoeba(packlib.inside(args.cache, ENGLISH))))["words"]
    if args.counts:
        with gzip.open(args.counts, "wt", encoding="utf-8") as f:  # NOSONAR - see above
            json.dump(result, f, ensure_ascii=False)
    return result


# -------------------------------------------------------------------------- the model --

def ngram_tables(counts, opt):
    alphabet = packlib.Alphabet(ALPHABETS[opt["alphabet"]])
    grams = [collections.Counter() for _ in range(4)]
    for kind, c in counts.items():
        for text, n in c["grams"].items():
            symbols = tuple(alphabet.map.get(x) for x in text)
            # Every letter starts one 3-gram, so its first letters are the shorter n-grams
            for k in range(1, 4):
                if None not in symbols[:k]:
                    grams[k][symbols[:k]] += n * (1 if kind == "books" else opt["modern"])
    return alphabet, packlib.dense_tables(grams, alphabet.size, 3, discount=opt["discount"])


def is_word(word, n, capitals, places, opt):
    """Whether a token seen `n` times, `capitals` of them in capitals only, in `places` books or
    blocks, is good enough for the word list."""
    if n < (opt["min_count"] if places > 1 else opt["min_single"]) or packlib.is_letter_run(word):
        return False
    if len(word) == 1:
        return word in opt["single"]
    return not (ROMAN.fullmatch(word) and 2 * capitals > n)


def word_shares(counts, english, opt):
    """{word: its share of Dutch text} of the words good enough for the list, and the ones
    left out as English."""
    sizes = {kind: sum(c["words"].values()) for kind, c in counts.items()}
    weights = sum(opt[kind] for kind in counts)
    english_size = sum(english.values())
    letters = set("'").union(*ALPHABETS[opt["alphabet"]])
    shares, foreign = {}, set()
    for word in set().union(*(c["words"] for c in counts.values())):
        seen = [sum(c[key].get(word, 0) for c in counts.values()) for key in ("words", "capitals", "places")]
        if not letters.issuperset(word) or not is_word(word, *seen, opt):
            continue
        share = sum(opt[kind] * c["words"].get(word, 0) / sizes[kind] for kind, c in counts.items()) / weights
        if english.get(word, 0) / english_size > opt["english"] * share:
            foreign.add(word)
        elif share:
            shares[word] = share
    return shares, foreign


def word_list(shares, foreign, opt, room):
    """{word: class}: the most frequent words and their spellings without accents, `room` in
    all. A spelling that is a word too has the more frequent of its two classes."""
    out = {}
    for word, cls in packlib.word_classes(shares, 1.0, len(shares)).items():  # most frequent first
        new = {word: min(cls, out.get(word, cls))}
        plain = word.translate(WITHOUT_ACCENTS)
        if opt["accentless"] >= 0 and plain not in foreign and plain not in out and plain != word:
            new[plain] = min(15, cls + opt["accentless"])
        if len(out) + sum(w not in out for w in new) > room:
            break
        out.update(new)
    return out


def sha256(path):
    with open(path, "rb") as f:  # NOSONAR - a file of the cache or the one just written
        return hashlib.sha256(f.read()).hexdigest()


def build(args, opt, sources):
    data = count_all(args, sources)
    alphabet, tables = ngram_tables(data["counts"], opt)
    shares, foreign = word_shares(data["counts"], data["english"], opt)
    params = {k: opt[k] for k in ("lambda", "max_word_chars", "seg_min_letters", "rank_offset") if opt[k]}

    def write(words):
        return packlib.write_model(args.out, "nl", ["latin"], params, alphabet=alphabet, dense=tables, words=words)

    # The word table has 32-byte buckets of 8 words, filled to 92%
    room = int((MODEL_BUDGET - write({"de": 1})) // 32 * 8 * 0.92)
    words = word_list(shares, foreign, opt, room)
    info = {"options": opt, "model_bytes": write(words), "model_sha256": sha256(args.out), "words": len(words),
            "word_candidates": len(shares), "english_words_left_out": len(foreign), "read": data["read"]}
    print(json.dumps({k: v for k, v in info.items() if k != "read"}))
    if not args.counts:
        files = [*DOWNLOADS, GOV, *books(args.cache, sources)]
        info["inputs"] = {rel: sha256(packlib.inside(args.cache, rel)) for rel in sorted(files)
                          if os.path.exists(packlib.inside(args.cache, rel))}
    path = os.path.join(os.path.dirname(os.path.abspath(args.out)), "build.json")
    with open(path, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        f.write(json.dumps(info, indent=1, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Builds the Dutch pack.")
    ap.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", "data"))
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--counts")
    ap.add_argument("--out", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--jobs", type=int)
    for key, value in OPTIONS.items():
        ap.add_argument("--" + key, type=type(value), default=value)
    args = ap.parse_args()
    with open(os.path.join(ROOT, "bench", "sources", "sources.json"), encoding="utf-8") as f:
        sources = json.load(f)
    if args.fetch:
        fetch(args.cache, sources)
    else:
        build(args, {key: getattr(args, key) for key in OPTIONS}, sources)


if __name__ == "__main__":
    main()

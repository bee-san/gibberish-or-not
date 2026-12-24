#!/usr/bin/env python3
"""The Polish pack's build: training text in, languages/pl/model.bin and build.json out.

    python3 languages/pl/build.py --cache DIR --step works   # chooses works.txt (done once)
    python3 languages/pl/build.py --cache DIR --step fetch   # downloads the sources
    python3 languages/pl/build.py --cache DIR                # builds; the same bytes every time
    python3 languages/pl/build.py --cache DIR --step leaks   # looks for dev and test texts

The training text (README.md lists URLs, versions, licences and what was left out):

books    works.txt: Polish prose in the public domain from Wolne Lektury, and the corpus's own
         Polish Gutenberg books of the train split
tatoeba  sentences by the contributors of the train split
news     articles of the Polish Wikinews, and Global Voices in Polish

A paragraph is counted once, whatever number of works have it. Sentences that are a dev or test
text of the benchmark corpus are left out, and so are paragraphs that aren't Polish.

The model has letter 3-grams and a list of words with frequency classes. Polish is often typed
without its nine letters ą ć ę ł ń ó ś ź ż, so the list has such spellings (`zolty`) too, as
rarer words. SETTINGS are the choices README.md compares; `--set name=value` changes one.

Standard library only, Python 3.10 or newer.
"""

import argparse
import bz2
import gzip
import hashlib
import itertools
import json
import pathlib
import pickle
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree
from collections import Counter

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "languages" / "common"))
import packlib  # noqa: E402

SETTINGS = {
    "alphabet": "own",  # one of ALPHABETS
    "tatoeba": 1.0,  # the weights of the kinds of text in a word's frequency
    "books": 1.0,
    "news": 1.0,
    "plain": 0.2,  # frequency of the spelling without ą ć ę ..., as a part of the word's own
    "foreign": 50.0,  # leaves out words so many times more frequent in English (0: none)
    "words": 0,  # 0: as many as the budget has room for
    "lambda": -2.0,
    "max_word_chars": 16,
    "seg_min_letters": 6,
    "rank_offset": 0.0,  # 0: the library's own, log10 of the alphabet's size
}
KINDS = ["tatoeba", "books", "news"]
MODEL_LIMIT = 409_600 - 5_000  # calibration.txt needs up to 4 KB of the 400 KB
SEEN_AT_LEAST = 3  # a word's occurrences; SEEN_IN_ONE if they are all in one work
SEEN_IN_ONE = 10

TATOEBA = "tatoeba-pl/pol_sentences_detailed-20261219.tsv.bz2"
TATOEBA_EN = "tatoeba-pl/eng_sentences_detailed-20261219.tsv.bz2"
WIKINEWS = "news-pl/plwikinews-20261201-pages-articles.xml.bz2"
GLOBAL_VOICES = "news-pl/GlobalVoices-v2018q4-pl.txt.gz"
CATALOG = "wolnelektury-pl/catalog-20261224.json"
EXPORTS = "https://downloads.tatoeba.org/exports/per_language"
URLS = {
    TATOEBA: f"{EXPORTS}/pol/pol_sentences_detailed.tsv.bz2",
    TATOEBA_EN: f"{EXPORTS}/eng/eng_sentences_detailed.tsv.bz2",
    WIKINEWS: "https://dumps.wikimedia.org/plwikinews/20261201/"
              "plwikinews-20261201-pages-articles.xml.bz2",
    GLOBAL_VOICES: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/pl.txt.gz",
}
LIBRARY = "https://wolnelektury.pl"
AGENT = "gibberish-or-not-pl-pack/1.0 (https://github.com/bee-san/gibberish-or-not)"

# Wolne Lektury's names of the periods since about 1820
PERIODS = ("Romantyzm", "Pozytywizm", "Modernizm", "Młoda Polska", "Dwudziestolecie",
           "Współczesność")
# Who wrote, collected or edited the corpus's dev and test books
HELD_OUT_PEOPLE = ("Mickiewicz", "Słowacki", "Prus", "Zapolska", "Leśmian", "Niewiadomska",
                   "Maciejowski", "Nitsch", "Rozwadowski")
PUBLIC_DOMAIN = "Ten utwór jest w domenie publicznej"
WORKS = HERE / "works.txt"

LATIN = "abcdefghijklmnopqrstuvwxyz"
NATIVE = dict(zip("ąćęłńóśźż", "acelnoszz"))
LETTERS = frozenset(LATIN) | NATIVE.keys()
PLAIN = str.maketrans(NATIVE)
FOLDED = [c + "".join(p for p, base in NATIVE.items() if base == c) for c in LATIN]
ALPHABETS = {  # the letters each symbol of the 3-grams stands for; the words keep every letter
    "own": [group for group in FOLDED if group not in "qvx"],  # Polish has no q, v, x: 23
    "folded": FOLDED,  # ą as a, ć as c ...: 26
    "polish": [*LATIN, *NATIVE],  # 35
    "native": [*(c for c in LATIN if c not in "qvx"), "qvx", *NATIVE],  # 33
}
ONE_LETTER_WORDS = frozenset("aiouwz")
ROMAN = re.compile("[ivxlcdm]+")
NOT_WORDS = re.compile(r"\d|://|@")  # the library takes such chunks for identifiers
IDENTIFIER = "\0"  # what is counted in their place: it ends a run of letters
PARAGRAPH_END = re.compile(r"\n[ \t]*\n")
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s|\n")
FREQUENT = frozenset(
    "a aby ale ani bardzo bez bo by być był była było były bym ci cię co coś czy dla do go gdy "
    "gdzie i ich im ja jak jako jakby je jednak jego jej jest jestem jeszcze jeśli już każdy "
    "kiedy kto która które którego której który których lub ma mam mi mnie może można mu my na "
    "nad nas nawet nic nich nie nim niż no o od on ona one oni oraz pan pani po pod pana potem "
    "przed przez przy sam są się sobie swoje ta tak taki także tam te tego tej ten to tu tych "
    "tylko tym u w we więc wszystko z za ze że żeby".split())


# ------------------------------------------------------------------------------- sources --

def gutenberg_numbers():
    """The corpus's Polish Gutenberg books of the train split: all but the last two fifths,
    as book_split in bench/scripts/make_corpus.py has it."""
    manifest = json.loads((ROOT / "bench/sources/sources.json").read_text(encoding="utf-8"))
    numbers = manifest["gutenberg_books"]["pl"]
    return numbers[:len(numbers) - 2 * round(len(numbers) * 0.2)]


def input_urls():
    """{path in the cache: URL} of everything the model is counted from."""
    slugs = [s for s in WORKS.read_text(encoding="ascii").split("\n") if s and s[0] != "#"]
    books = {f"gutenberg/pg{n}.txt": f"https://gutenberg.pglaf.org/cache/epub/{n}/pg{n}.txt"
             for n in gutenberg_numbers()}
    works = {f"wolnelektury-pl/{s}.txt": f"{LIBRARY}/media/book/txt/{s}.txt" for s in slugs}
    return URLS | books | works


def get(url):
    """The bytes at `url`; None if the server has no such file."""
    pauses = [3, 10, 30, 90]
    while True:
        try:
            query = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(query, timeout=180) as answer:
                return answer.read()
        except OSError as problem:
            if isinstance(problem, urllib.error.HTTPError) and problem.code == 404:
                return None
            if not pauses:
                raise
            time.sleep(pauses.pop(0))


def fetch(cache, urls):
    """Downloads the files the cache lacks. It never replaces one."""
    for name, url in urls.items():
        path = pathlib.Path(packlib.inside(cache, name))
        if path.exists():
            continue
        content = get(url)
        if content is None:
            print("not there:", url)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        time.sleep(0.3)


def choose_works(cache):
    """works.txt: every prose work of Wolne Lektury's catalog from the periods in PERIODS that
    isn't by one of HELD_OUT_PEOPLE. Whether it is in the public domain is in its text."""
    fetch(cache, {CATALOG: f"{LIBRARY}/api/books/"})
    with open(packlib.inside(cache, CATALOG), encoding="utf-8") as f:
        catalog = json.load(f)
    slugs = {work["slug"] for work in catalog
             if work["kind"] == "Epika" and any(p in work["epoch"] for p in PERIODS)
             and not any(name in work["author"] for name in HELD_OUT_PEOPLE)}
    head = "# Works of wolnelektury.pl to train on, written by build.py --step works\n"
    WORKS.write_text(head + "\n".join(sorted(slugs)) + "\n", encoding="ascii")
    print(len(slugs), "works")


def tatoeba(cache, export):
    """The sentences of an export that contributors of the train split wrote."""
    with bz2.open(packlib.inside(cache, export), "rt", encoding="utf-8") as lines:
        for line in lines:
            _, _, sentence, user, *_ = line.split("\t")
            if packlib.tatoeba_split("-" if user == "\\N" else user) == "train":
                yield sentence


def strip_nested(text, opening, closing):
    """`text` without what is between the two-character marks, which may be nested."""
    kept, depth, at = [], 0, 0
    for mark in re.finditer(f"{re.escape(opening)}|{re.escape(closing)}", text):
        if depth == 0:
            kept.append(text[at:mark.start()])
        depth = depth + 1 if mark.group() == opening else max(0, depth - 1)
        at = mark.end()
    return "".join(kept) + (text[at:] if depth == 0 else "")


def link_label(link):
    """What a reader sees of [[target|label]]: nothing for files and categories."""
    target, _, label = link.group(1).partition("|")
    if ":" in target.lstrip(":")[:12] and not target.startswith((":w:", "w:")):
        return ""
    return label.rpartition("|")[2] or target.rpartition(":")[2]


def article_text(markup):
    """The sentences of a Wikinews article: no templates, tables, links' targets, headings,
    lists or sources."""
    text = re.split("\n==+ *(?:Źródł|Zobacz|Linki|Przypis)", markup)[0]
    text = re.sub("<!--.*?-->|<ref[^>/]*>.*?</ref>|<gallery.*?</gallery>", "", text, flags=re.S)
    text = strip_nested(strip_nested(text, "{{", "}}"), "{|", "|}")
    for _ in range(2):  # a link in the caption of a picture
        text = re.sub(r"\[\[([^\[\]]*)\]\]", link_label, text)
    text = re.sub(r"\[[a-z]+:[^\s\]]*([^\]]*)\]", r"\1", text)
    text = re.sub("<[^>]*>|'{2,}|__[A-Z]+__|&[a-z]+;", " ", text)
    return "\n\n".join(line for line in text.split("\n") if line[:1] not in "=*#:;|!{" and line)


def wikinews(cache):
    """The text of every article (namespace 0) that isn't a redirect."""
    with bz2.open(packlib.inside(cache, WIKINEWS)) as dump:
        for _, element in xml.etree.ElementTree.iterparse(dump):  # NOSONAR - Wikimedia's dump
            if element.tag.rpartition("}")[2] != "page":
                continue
            fields = {e.tag.rpartition("}")[2]: e.text or "" for e in element.iter()}
            if fields["ns"] == "0" and "redirect" not in fields:
                yield article_text(fields["text"])
            element.clear()


def global_voices(cache):
    with gzip.open(packlib.inside(cache, GLOBAL_VOICES), "rt", encoding="utf-8") as lines:
        yield from lines


def in_batches(texts, size):
    """`texts` joined as paragraphs, `size` at a time: what counts as one work."""
    batch = []
    for text in texts:
        batch.append(text.strip())
        if len(batch) == size:
            yield "\n\n".join(batch)
            batch = []
    yield "\n\n".join(batch)


def library_work(cache, name):
    """The text of a work of Wolne Lektury without the imprint; None if the imprint doesn't say
    that it is in the public domain."""
    raw = pathlib.Path(packlib.inside(cache, name)).read_text(encoding="utf-8")
    text, _, imprint = raw.replace("\r\n", "\n").rpartition("\n-----\n")
    return text if PUBLIC_DOMAIN in imprint else None


def books(cache, report):
    for name in input_urls():
        if name in URLS:
            continue
        path = packlib.inside(cache, name)
        if not pathlib.Path(path).exists():
            report["skipped"].append([name, "no text file"])
            continue
        text = packlib.gutenberg_body(path) if name.startswith("gutenberg/") \
            else library_work(cache, name)
        if text is None:
            report["skipped"].append([name, "not marked as public domain"])
            continue
        report["books"] += 1
        yield text


def works_of(kind, cache, report):
    """The training text of one kind as a series of works."""
    if kind == "books":
        yield from books(cache, report)
    elif kind == "tatoeba":
        yield from in_batches(tatoeba(cache, TATOEBA), 5_000)
    else:
        yield from in_batches(wikinews(cache), 200)
        yield from in_batches(global_voices(cache), 5_000)


# ------------------------------------------------------------------------------ cleaning --

def is_polish(paragraph):
    """False for 8 or more words of which fewer than one in seven are frequent in Polish or
    have a Polish letter: quotations in other languages, lists of names."""
    words = packlib.WORD_RE.findall(paragraph.lower())
    known = sum(w in FREQUENT or not NATIVE.keys().isdisjoint(w) for w in words)
    return len(words) < 8 or known * 7 >= len(words)


class Cleaner:
    """Lets every paragraph through once, without evaluation text and other languages."""

    def __init__(self):
        self.held_out = packlib.heldout_keys(str(ROOT), "pl")
        self.seen = set()
        self.dropped = Counter()

    def sentences(self, paragraph):
        """The sentences of a paragraph that may be counted."""
        key = packlib.letters_key(paragraph)
        mark = hashlib.blake2b(key.encode(), digest_size=8).digest()
        if key in self.held_out:
            reason = "evaluation texts"
        elif mark in self.seen:
            reason = "repeated paragraphs"
        elif not is_polish(paragraph):
            reason = "paragraphs in other languages"
        else:
            self.seen.add(mark)
            every = SENTENCE_END.split(paragraph)
            kept = [s for s in every if packlib.letters_key(s) not in self.held_out]
            self.dropped["evaluation texts"] += len(every) - len(kept)
            return kept
        self.dropped[reason] += bool(key)
        return []

    def clean(self, work):
        work = unicodedata.normalize("NFC", work)
        return "\n".join(s for p in PARAGRAPH_END.split(work) for s in self.sentences(p))


def clean_works(cache, report):
    """(kind, clean text) of every work."""
    cleaner = Cleaner()
    for kind in KINDS:
        for work in works_of(kind, cache, report):
            yield kind, cleaner.clean(work)
        report["dropped"][kind] = dict(sorted(cleaner.dropped.items()))
        cleaner.dropped.clear()


def look_for_leaks(cache):
    """Searches the clean training text for the first 40 letters of every longer dev or test
    text, at any position."""
    wanted = {}
    for split in ("dev", "test"):
        corpus = ROOT / "bench/corpus/v1" / f"{split}.tsv"
        for row in corpus.read_text(encoding="utf-8").split("\n"):
            _, language, label, *_, text = [*row.split("\t", 5), "", "", ""][:6]
            key = packlib.letters_key(text)
            if (language, label) == ("pl", "pos") and len(key) >= 40:
                wanted[key[:40]] = f"{split}: {text[:90]}"
    found = Counter()
    for kind, text in clean_works(cache, new_report()):
        key = packlib.letters_key(text)
        windows = {key[i:i + 40] for i in range(len(key) - 39)}
        for start in sorted(windows & wanted.keys()):
            found[kind] += 1
            print(kind, "has", wanted[start])
    print(f"{len(wanted)} texts looked for, found: {dict(found)}")


# ------------------------------------------------------------------------------ counting --

class Letters(dict):
    """A str.translate table: Polish and Latin letters in lower case, a space for letters of
    other languages (they end an n-gram), nothing for the rest."""

    def __init__(self):
        super().__init__({ord(IDENTIFIER): "  "})

    def __missing__(self, code):
        letter = chr(code).lower()[0]
        self[code] = letter if letter in LETTERS else " " if letter.isalpha() else None
        return self[code]


def new_report():
    return {"books": 0, "skipped": [], "dropped": {}}


def count_everything(cache):
    """Per kind the 3-grams (a run of letters ends in two spaces, so they have the 1-grams and
    2-grams in them) and the words; over all kinds, how often a word is written in lower case
    and in how many works it is. English words are counted to find them in the others."""
    report, table, forms = new_report(), Letters(), {}
    grams, words = ({kind: Counter() for kind in KINDS} for _ in range(2))
    lower, works = Counter(), Counter()
    for kind, text in clean_works(cache, report):
        text = " ".join(IDENTIFIER if NOT_WORDS.search(c) else c for c in text.split())
        run = text.translate(table) + "  "
        grams[kind].update(map("".join, zip(run, run[1:], run[2:])))
        here = Counter()
        # The library looks up the parts of a word with an apostrophe (Baskerville'ów)
        for written, n in Counter(re.findall(r"[^\W\d_]+", text)).items():
            if written not in forms:
                forms[written] = packlib.normalise_word(written)
            word = forms[written]
            here[word] += n
            lower[word] += n * (word == written)
        words[kind].update(here)
        works.update(here.keys())
    english = Counter(w for s in tatoeba(cache, TATOEBA_EN) for w in packlib.words_of(s))
    return {"grams": grams, "words": words, "lower": lower, "works": works, "english": english,
            "report": report}


def counts(args):
    """count_everything, kept in the file --counts between experiments."""
    kept = args.counts
    if kept and kept.exists():
        return pickle.loads(kept.read_bytes())  # NOSONAR - this script wrote it
    found = count_everything(args.cache)
    if kept:
        kept.write_bytes(pickle.dumps(found))
    return found


# --------------------------------------------------------------------------------- model --

def letter_tables(grams, groups):
    symbol = {letter: i for i, group in enumerate(groups) for letter in group}
    by_length = [Counter() for _ in range(4)]
    for table in grams.values():
        for gram, n in table.items():
            run = tuple(symbol[c] for c in itertools.takewhile(symbol.__contains__, gram))
            for length in range(1, len(run) + 1):
                by_length[length][run[:length]] += n
    return packlib.dense_tables(by_length, len(groups), 3)


def is_word(word, total, lower, works):
    if len(word) == 1:
        return word in ONE_LETTER_WORDS
    if packlib.is_letter_run(word) or not LETTERS.issuperset(word):
        return False
    if ROMAN.fullmatch(word) and lower * 3 < total:
        return False
    return total >= (SEEN_AT_LEAST if works > 1 else SEEN_IN_ONE)


def word_frequencies(found, settings):
    """{word: frequency}: the words to pick from, with the spellings in plain Latin letters."""
    share = {}
    for kind in KINDS:
        read = found["words"][kind]
        weight = settings[kind] / sum(settings[k] for k in KINDS) / read.total()
        for word, n in read.items():
            share[word] = share.get(word, 0) + weight * n
    total = sum(found["words"].values(), Counter())
    frequency = {w: p for w, p in share.items()
                 if p > 0 and is_word(w, total[w], found["lower"][w], found["works"][w])}
    if settings["plain"]:
        for word, p in sorted(frequency.items()):
            plain = word.translate(PLAIN)
            if plain != word:
                frequency[plain] = max(frequency.get(plain, 0), p * settings["plain"])
    if settings["foreign"]:
        english = found["english"]
        limit = settings["foreign"] * english.total()
        frequency = {w: p for w, p in frequency.items() if english[w] < p * limit}
    return frequency


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def build(args, settings):
    found = counts(args)
    groups = ALPHABETS[settings["alphabet"]]
    alphabet, tables = packlib.Alphabet(groups), letter_tables(found["grams"], groups)
    frequency = word_frequencies(found, settings)
    # Beside the word table: the 3-grams, 8 bytes per letter, and under 200 bytes of headers
    room = MODEL_LIMIT - sum(map(len, tables)) - 8 * len(alphabet.map) - 200
    size = settings["words"] or int(room / 32 * 8 * 0.92)
    unit = 10 ** 12  # word_classes takes counts
    words = packlib.word_classes({w: round(p * unit) for w, p in frequency.items()}, unit, size)
    names = ["lambda", "max_word_chars", "seg_min_letters"]
    names += ["rank_offset"] if settings["rank_offset"] else []
    packlib.write_model(str(args.out), "pl", ["latin"], {n: settings[n] for n in names},
                        alphabet=alphabet, dense=tables, words=words)
    files = {name: packlib.inside(args.cache, name) for name in sorted(input_urls())}
    summary = {
        "model_sha256": sha256(args.out),
        "model_bytes": args.out.stat().st_size,
        "settings": settings,
        "words": len(words),
        "words_to_pick_from": len(frequency),
        "words_without_polish_letters_added": sum(
            1 for w in words if w not in found["works"]),
        "words_read": {kind: found["words"][kind].total() for kind in KINDS},
        "letters_read": {kind: sum(n for g, n in found["grams"][kind].items() if g[0] != " ")
                         for kind in KINDS},
        **found["report"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    summary["inputs"] = {n: sha256(p) for n, p in files.items() if pathlib.Path(p).exists()}
    args.out.with_name("build.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Builds the Polish language pack.")
    parser.add_argument("--cache", required=True, help="the directory of the downloaded sources")
    parser.add_argument("--step", choices=["works", "fetch", "build", "leaks"], default="build")
    parser.add_argument("--set", nargs="*", default=[], metavar="NAME=VALUE", dest="changes")
    parser.add_argument("--out", type=pathlib.Path, default=HERE / "model.bin")
    parser.add_argument("--counts", type=pathlib.Path, help="keep the counts in this file")
    args = parser.parse_args()
    settings = dict(SETTINGS)
    for change in args.changes:
        name, value = change.split("=")
        settings[name] = type(SETTINGS[name])(value)
    if args.step == "works":
        choose_works(args.cache)
    elif args.step == "fetch":
        fetch(args.cache, input_urls())
    elif args.step == "leaks":
        look_for_leaks(args.cache)
    else:
        build(args, settings)


if __name__ == "__main__":
    main()

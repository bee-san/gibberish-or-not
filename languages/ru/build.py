#!/usr/bin/env python3
"""Builds languages/ru/model.bin from the data cache. Deterministic.

    python3 languages/ru/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/ru/build.py [--cache DIR]          # model.bin, build.json

Training sources (train split only; README.md here has URLs, licences and sha256). Each is
one kind of text, and the word frequencies are a weighted mixture of the kinds:

* tatoeba: the Russian sentences of the contributors in the train split (CC BY 2.0 FR);
* gv: the Russian side of Global Voices (OPUS v2018q4, CC BY 3.0), news and blog posts;
* news: a fixed sample of the articles of Russian Wikinews (CC BY 4.0);
* books: works on Russian Wikisource whose page names an author who died before 1925
  (AUTHORS: public domain) and no translator, and the corpus's Russian Gutenberg train
  books;
* enc: the articles of the Brockhaus and Efron encyclopedias (1890-1909, public domain) on
  Russian Wikisource: for the letters, not for the word frequencies;
* old: every paragraph of the sources above in the spelling of before 1918 (`трудъ`,
  `дѣло`): counted apart, so that its words don't crowd out the modern ones.

Texts whose letters are those of a Russian dev or test text of the benchmark corpus
(`packlib.heldout_keys`) are left out, as whole paragraphs and sentence by sentence.

Model (the choices compared on dev are in README.md; `--opt key=value` overrides them):

* 32 letters: а-я, with ё as е, and the letters dropped in 1918 as the ones that replaced
  them (і and ѵ as и, ѣ as е, ѳ as ф); dense 3-gram tables over the letters of each text
  with everything else removed, so that space-less text scores like spaced text;
* words: lower case, the most frequent of the mixture up to the size budget, plus the most
  frequent words of the old spelling; a word with ё is also listed with е, as most people
  write it.

`--counts-cache DIR` keeps the counts between experiments; `--out`, `--info` write
elsewhere. Standard library only. Python 3.9+.
"""

import argparse
import bz2
import collections
import gzip
import hashlib
import html
import json
import math
import multiprocessing
import os
import pickle
import re
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

DEFAULT_CACHE = "/local/home/skerraut/herd-synth3/shared/ciphey/data"
USER_AGENT = "gibberish-or-not-ru-pack/1.0 (https://github.com/bee-san/gibberish-or-not; github@skerritt.blog)"

TATOEBA = "tatoeba-ru-20261219/rus_sentences_detailed.tsv.bz2"
GV = "globalvoices-ru/GlobalVoices-v2018q4-mono-ru.txt.gz"
WIKISOURCE = "wikisource-ru-20261201/pages.jsonl.gz"
WIKINEWS = "wikinews-ru-20261201/pages.jsonl.gz"
DOWNLOADS = {
    TATOEBA: "https://downloads.tatoeba.org/exports/per_language/rus/rus_sentences_detailed.tsv.bz2",
    GV: "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/ru.txt.gz",
}
# Wikimedia dumps: only the pages picked by wikisource_kind and wikinews_kind are kept
DUMPS = {
    WIKISOURCE: "https://dumps.wikimedia.org/ruwikisource/20261201/ruwikisource-20261201-pages-articles.xml.bz2",
    WIKINEWS: "https://dumps.wikimedia.org/ruwikinews/20261201/ruwikinews-20261201-pages-articles.xml.bz2",
}
GUTENBERG_URL = "https://www.gutenberg.org/cache/epub/{n}/pg{n}.txt"

# Authors and the year they died, all before 1925: their works are in the public domain
# everywhere. A title on Wikisource has only the surname, which others share (A. N. Tolstoy
# died in 1945), so the page's header has to have the full name.
AUTHORS = {
    "Иван Сергеевич Аксаков": 1886, "Константин Сергеевич Аксаков": 1860,
    "Сергей Тимофеевич Аксаков": 1859, "Леонид Николаевич Андреев": 1919,
    "Виссарион Григорьевич Белинский": 1848, "Николай Георгиевич Гарин-Михайловский": 1906,
    "Всеволод Михайлович Гаршин": 1888, "Александр Иванович Герцен": 1870,
    "Николай Васильевич Гоголь": 1852, "Иван Александрович Гончаров": 1891,
    "Дмитрий Васильевич Григорович": 1899, "Николай Александрович Добролюбов": 1861,
    "Фёдор Михайлович Достоевский": 1881, "Михаил Николаевич Загоскин": 1852,
    "Николай Николаевич Златовратский": 1911, "Николай Михайлович Карамзин": 1826,
    "Василий Осипович Ключевский": 1911, "Владимир Галактионович Короленко": 1921,
    "Иван Иванович Лажечников": 1869, "Михаил Юрьевич Лермонтов": 1841,
    "Николай Семёнович Лесков": 1895, "Дмитрий Наркисович Мамин-Сибиряк": 1912,
    "Павел Иванович Мельников-Печерский": 1883, "Владимир Фёдорович Одоевский": 1869,
    "Александр Николаевич Островский": 1886, "Дмитрий Иванович Писарев": 1868,
    "Алексей Феофилактович Писемский": 1881, "Николай Герасимович Помяловский": 1863,
    "Александр Сергеевич Пушкин": 1837, "Фёдор Михайлович Решетников": 1871,
    "Михаил Евграфович Салтыков-Щедрин": 1889, "Константин Михайлович Станюкович": 1903,
    "Алексей Константинович Толстой": 1875, "Лев Николаевич Толстой": 1910,
    "Иван Сергеевич Тургенев": 1883, "Глеб Иванович Успенский": 1902,
    "Николай Гаврилович Чернышевский": 1889, "Антон Павлович Чехов": 1904,
    "Александр Иванович Эртель": 1908,
}
AUTHOR_NAMES = {name.replace("ё", "е") for name in AUTHORS}
SURNAMES = {name.split()[-1] for name in AUTHORS}
ENCYCLOPEDIAS = ("ЭСБЕ/", "МЭСБЕ/")
NEWS_SHARE = 0.08  # of the Wikinews articles, by the hash of the title

# The shipped model's choices (README.md, "Model choices", has the dev numbers behind them)
DEFAULTS = {
    # "folded" (32 symbols, see above), "modern" (32: ё as е, the old letters foreign),
    # "full" (33: ё apart, the old letters foreign)
    "alphabet": "folded",
    "order": 3,
    "discount": 0.75,
    # Mixture weights of the kinds of text in the word frequencies
    "w_tatoeba": 3.0,
    "w_gv": 1.0,
    "w_news": 2.0,
    "w_books": 1.0,
    "w_enc": 0.0,
    "w_old": 0.1,
    # Share of the old-spelling text in the n-gram counts
    "ngram_old": 0.05,
    "max_words": 0,  # 0: as many as fit the size budget
    "max_old_words": 3000,  # of them, words only the old spelling has
    "min_count": 3,
    # Parameters of the word model
    "lambda": -2.0,
    "max_word_chars": 16,
    "seg_min_letters": 5,
}
MODERN = ("tatoeba", "gv", "news", "books", "enc")
MAX_ORDER = 3
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~4 KB
MODEL_BUDGET = 409_600 - 5_000
SINGLE_LETTER_WORDS = set("аивксоуя")
LETTERS = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
OLD_LETTERS = "іѣѳѵ"
ALPHABETS = {
    "full": list(LETTERS),
    "modern": [{"е": "её"}.get(c, c) for c in LETTERS if c != "ё"],
    "folded": [{"е": "еёѣ", "и": "иіѵ", "ф": "фѳ"}.get(c, c) for c in LETTERS if c != "ё"],
}
ALLOWED = set(LETTERS)
ALLOWED_OLD = ALLOWED | set(OLD_LETTERS)
# Letters of other Cyrillic alphabets that Russian never had
OTHER_CYRILLIC = set("їєґўјљњћђџѓќқғүұһәөңҷӣӯ")
TOKEN = packlib.WORD_RE
NEUTRAL = re.compile(r"\d|://|@")
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s+|\n+")


# ------------------------------------------------------------------------- fetching --

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - callers pass inside(cache, ...) paths
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, path):
    """Downloads url to path (through a temporary name), with retries."""
    os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - inside(cache, ...)
    tmp = f"{path}.tmp{os.getpid()}"
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:  # NOSONAR - see above
                for chunk in iter(lambda: r.read(1 << 20), b""):
                    f.write(chunk)
                expected = r.headers.get("Content-Length")
            if expected and os.path.getsize(tmp) != int(expected):
                raise OSError("truncated download")
            os.rename(tmp, path)  # NOSONAR - see above
            return
        except OSError as e:
            sys.stderr.write(f"retry {attempt + 1} {url}: {e}\n")
            time.sleep(10 * (attempt + 1))
    raise SystemExit(f"could not download {url}")


def header_field(wikitext, name):
    """A field of the header of a Wikisource page (`| АВТОР = ...`), without comments."""
    m = re.search(r"\|[ \t]*" + name + r"[ \t]*=([^\n]*)", wikitext)
    return re.sub(r"<!--.*?(-->|$)", "", m.group(1)).strip() if m else ""


def page_authors(wikitext):
    """The names in the АВТОР field: the targets of its links, or its text up to a year."""
    field = header_field(wikitext, "АВТОР").replace("\u0301", "")
    names = re.findall(r"\[\[([^\]|]*)", field) or [re.split(r"[(\[|{]", field)[0]]
    return [n.replace("Автор:", "").replace("ё", "е").strip() for n in names]


def wikisource_kind(title, wikitext):
    """"enc", "books" or None (not used) for a page of Russian Wikisource."""
    if title.startswith(ENCYCLOPEDIAS):
        return "enc"
    m = re.match(r"[^/(]+\(([^();,]+)", title)
    if not m or m.group(1).strip() not in SURNAMES or header_field(wikitext, "ПЕРЕВОДЧИК"):
        return None
    return "books" if AUTHOR_NAMES.issuperset(page_authors(wikitext)) else None


def wikinews_kind(title, _wikitext):
    u = int.from_bytes(hashlib.sha256(("ru-pack|" + title).encode("utf-8")).digest()[:8], "big") / 2.0 ** 64
    return "news" if u < NEWS_SHARE else None


def extract_dump(dump, out, kind_of):
    """Writes the pages of a Wikimedia dump that `kind_of` picks to `out`, one JSON list
    [kind, title, wikitext] per line, and returns how many."""
    n = 0
    with bz2.open(dump, "rb") as f, open(out, "wb") as raw, \
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as z:  # NOSONAR - inside(cache, ...)
        root = None
        for event, el in ET.iterparse(f, events=("start", "end")):
            if event == "start":
                root = el if root is None else root
                continue
            if el.tag.rsplit("}", 1)[-1] != "page":
                continue
            fields = {x.tag.rsplit("}", 1)[-1]: x for x in el.iter()}
            title, text = fields["title"].text, fields["text"].text
            if fields["ns"].text == "0" and "redirect" not in fields and text:
                kind = kind_of(title, text)
                if kind:
                    z.write((json.dumps([kind, title, text], ensure_ascii=False) + "\n").encode("utf-8"))
                    n += 1
            root.clear()
    return n


def fetch_all(cache, books):
    for rel, url in DOWNLOADS.items():
        path = packlib.inside(cache, rel)
        if not os.path.exists(path):
            download(url, path)
    for n in books:
        path = packlib.inside(cache, f"gutenberg/pg{n}.txt")
        if not os.path.exists(path):
            download(GUTENBERG_URL.format(n=n), path)
    for rel, url in DUMPS.items():
        path = packlib.inside(cache, rel)
        if os.path.exists(path):
            continue
        dump = path + ".dump.bz2"
        download(url, dump)
        n = extract_dump(dump, path + ".part", wikisource_kind if rel == WIKISOURCE else wikinews_kind)
        about = {"url": url, "bytes": os.path.getsize(dump), "sha256": sha256_file(dump), "pages": n}
        with open(dump_info(cache, rel), "w", encoding="utf-8") as f:  # NOSONAR - inside the cache
            json.dump(about, f)
        os.rename(path + ".part", path)  # NOSONAR - inside(cache, ...)
        os.remove(dump)  # NOSONAR - inside(cache, ...)
        sys.stderr.write(f"{rel}: {n} pages\n")


def dump_info(cache, rel):
    return packlib.inside(cache, os.path.dirname(rel) + "/dump.json")


# ------------------------------------------------------------------------- wikitext --

DROPPED = re.compile(
    r"<!--.*?-->|<ref[^>/]*/>|<(ref|math|gallery|timeline|score|syntaxhighlight|pre|table)\b.*?</\1\s*>",
    re.S | re.I)
# From the first section that isn't running text to the end
BOILERPLATE = re.compile(
    r"^=+[ ]*(?:Источник|Ссылк|Примечани|См\. также|Комментари|Литература|Оглавление).*", re.S | re.M)
TEMPLATE = re.compile(r"\{\{([^{}]*)\}\}")
TABLE = re.compile(r"\{\|.*?\|\}", re.S)
LINK = re.compile(r"\[\[([^\[\]]*)\]\]")
EXTERNAL = re.compile(r"\[(?:https?:)?//\S+\s*([^\]]*)\]")
SECTION = re.compile(r"^=+\s*(.*?)\s*=+\s*$", re.M)
# Templates whose last argument is running text
TEXT_TEMPLATES = {"poem", "poemx", "razr", "razr2", "разрядка", "sc", "nowrap", "nobr", "центр",
                  "center", "опечатка", "опечатка2", "bold", "smaller", "larger"}


def _template(m):
    parts = m.group(1).split("|")
    name = parts[0].strip().lower()
    if name == "акут":  # a stress mark
        return "\u0301"
    return parts[-1] if name in TEXT_TEMPLATES and len(parts) > 1 else " "


def _link(m):
    parts = m.group(1).split("|")
    if ":" in parts[0]:  # files, categories; links to other projects have a text
        return parts[-1] if len(parts) == 2 and parts[0].startswith((":", "w:", "s:")) else " "
    return parts[-1]


def _until_stable(pattern, replacement, text):
    for _ in range(8):  # nesting
        new = pattern.sub(replacement, text)
        if new == text:
            break
        text = new
    return text


def plain_text(wikitext):
    """The running text of a page: no templates, tables, references, files or markup."""
    t = BOILERPLATE.sub("", DROPPED.sub(" ", wikitext))
    t = _until_stable(TEMPLATE, _template, t)
    t = _until_stable(LINK, _link, TABLE.sub(" ", t))
    t = re.sub(r"<[^<>]*>|__[A-Z]+__", " ", EXTERNAL.sub(r"\1", t))
    t = html.unescape(SECTION.sub(r"\1", t)).replace("'''", "").replace("''", "")
    lines = (line.strip(" \t*#:;") for line in t.split("\n"))
    # What is left of broken templates and tables goes
    return "\n".join(x for x in lines if x and not re.search(r"\||\{\{|\}\}|\[\[", x))


# -------------------------------------------------------------------------- sources --

def corpus_train_books(sources):
    """The corpus's Russian train books (book_split in bench/scripts/make_corpus.py)."""
    books = sources["gutenberg_books"]["ru"]
    k = len(books)
    n_dev = max(1, round(k * 0.2))
    n_test = max(1, round(k * 0.2))
    return books[:k - n_dev - n_test]


def texts(cache, source, books):
    """(kind, pseudo-source, text) of a source; a pseudo-source is a book, an article or a
    block of sentences."""
    if source == "tatoeba":
        seen = set()
        with bz2.open(packlib.inside(cache, TATOEBA), "rt", encoding="utf-8") as f:
            for i, line in enumerate(f):
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 4 or parts[2] in seen:
                    continue
                if packlib.tatoeba_split(parts[3] if parts[3] != "\\N" else "-") == "train":
                    seen.add(parts[2])
                    yield "tatoeba", f"t{i // 10_000}", parts[2]
    elif source == "gv":
        seen = set()
        with gzip.open(packlib.inside(cache, GV), "rt", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if line not in seen:
                    seen.add(line)
                    yield "gv", f"g{i // 1_000}", line
    elif source == "gutenberg":
        for n in books:
            text = packlib.gutenberg_body(packlib.inside(cache, f"gutenberg/pg{n}.txt"))
            # Lines are wrapped: one paragraph a line, as in the other sources
            yield "books", f"pg{n}", re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    else:
        with gzip.open(packlib.inside(cache, source), "rt", encoding="utf-8") as f:
            for line in f:
                kind, title, text = json.loads(line)
                yield kind, title.split("/")[0] if kind == "books" else title, plain_text(text)


# ------------------------------------------------------------------------- counting --

class Counts:
    """N-gram and word counts of one kind of text."""

    def __init__(self):
        self.ngrams = [collections.Counter() for _ in range(MAX_ORDER + 1)]
        self.words = collections.Counter()
        self.sources = {}  # word -> the pseudo-source it was seen in, None once in two
        self.stats = collections.Counter()

    def add(self, tokens, runs, pseudo):
        self.stats["texts"] += 1
        self.stats["tokens"] += len(tokens)
        self.words.update(tokens)
        for w in tokens:
            if self.sources.setdefault(w, pseudo) != pseudo:
                self.sources[w] = None
        for s in runs:
            self.stats["letters"] += len(s)
            for k in range(1, MAX_ORDER + 1):
                self.ngrams[k].update(s[i:i + k] for i in range(len(s) - k + 1))

    def merge(self, other):
        for a, b in zip(self.ngrams, other.ngrams):
            a.update(b)
        self.words.update(other.words)
        for w, s in other.sources.items():
            if self.sources.setdefault(w, s) != s:
                self.sources[w] = None
        self.stats.update(other.stats)


class Letters(dict):
    """str.translate table: letters of the alphabet (any case) to lower case, other letters
    to '|' (they break the n-gram context), everything else deleted."""

    def __missing__(self, code):
        c = chr(code)
        v = None
        if c.isalpha():
            v = c.lower() if c.lower() in ALLOWED_OLD else "|"
        self[code] = v
        return v


def is_old(tokens):
    """Whether lower-case tokens are in the spelling of before 1918: ъ at the end of words,
    or ѣ."""
    n = sum(1 for w in tokens if w.endswith("ъ") or "ѣ" in w)
    return n * 12 >= len(tokens)


def is_russian(tokens):
    """Whether at least half of the tokens are in Russian letters, and under one in twenty in
    letters of other Cyrillic alphabets: text in other languages is left out."""
    russian = sum(1 for w in tokens if ALLOWED_OLD.issuperset(w))
    other = sum(1 for w in tokens if not OTHER_CYRILLIC.isdisjoint(w))
    return russian * 2 >= len(tokens) and other * 20 <= russian


def tokenise(text, table, norm):
    """The word tokens of `text` as the library looks them up, and its runs of letters."""
    tokens, runs, cur = [], [], []
    for chunk in text.split():
        if NEUTRAL.search(chunk):
            runs.append("".join(cur))
            cur = []
            continue
        cur.append(chunk.translate(table))
        for raw in TOKEN.findall(chunk):
            if raw not in norm:
                norm[raw] = packlib.normalise_word(raw)
            tokens.append(norm[raw])
    runs.append("".join(cur))
    return tokens, [s for run in runs for s in run.split("|") if s]


def text_key(text):
    """packlib.letters_key, with ё as е: many texts exist in both spellings."""
    return packlib.letters_key(text).replace("ё", "е")


def kept_sentences(paragraph, held):
    """The sentences of a paragraph that aren't dev or test texts, and how many are."""
    sentences = SENTENCE_END.split(paragraph)
    if text_key(paragraph) in held:
        return [], len(sentences)
    kept = [s for s in sentences if text_key(s) not in held]
    return kept, len(sentences) - len(kept)


def count_source(job):
    """{kind: Counts} of one source."""
    cache, source, books = job
    held = {k.replace("ё", "е") for k in packlib.heldout_keys(ROOT, "ru")}
    table, norm, out = Letters(), {}, {}
    for kind, pseudo, text in texts(cache, source, books):
        # Stress marks aren't letters
        for paragraph in unicodedata.normalize("NFC", text).replace("\u0301", "").split("\n"):
            kept, dropped = kept_sentences(paragraph, held)
            tokens, runs = tokenise(" ".join(kept), table, norm)
            if not tokens:
                continue
            c = out.setdefault("old" if is_old(tokens) else kind, Counts())
            c.stats["heldout_sentences_dropped"] += dropped
            if is_russian(tokens):
                c.add(tokens, runs, pseudo)
            else:
                c.stats["other_language_words_dropped"] += len(tokens)
    return out


def count_all(cache, books, counts_cache):
    """{kind: Counts} over every source (one process per source)."""
    path = os.path.join(counts_cache, "counts.pickle") if counts_cache else None
    if path and os.path.exists(path):
        with open(path, "rb") as f:  # NOSONAR - the user's own scratch dir
            return pickle.load(f)  # NOSONAR - written below, by this script
    jobs = [(cache, s, books) for s in (WIKINEWS, WIKISOURCE, "gv", "tatoeba", "gutenberg")]
    result = {}
    with multiprocessing.Pool(min(4, os.cpu_count() or 1)) as pool:
        for part in pool.imap(count_source, jobs):
            for kind, c in part.items():
                if kind in result:
                    result[kind].merge(c)
                else:
                    result[kind] = c
    if path:
        os.makedirs(counts_cache, exist_ok=True)  # NOSONAR - see above
        with open(path, "wb") as f:  # NOSONAR - see above
            pickle.dump(result, f)
    return result


# ---------------------------------------------------------------------------- model --

def ngram_tables(counts, opt):
    alphabet = packlib.Alphabet(ALPHABETS[opt["alphabet"]])
    order = opt["order"]
    modern = sum(counts[k].stats["letters"] for k in MODERN)
    old_weight = opt["ngram_old"] * modern / counts["old"].stats["letters"]
    tables = [collections.Counter() for _ in range(order + 1)]
    for kind in sorted(counts):
        weight = old_weight if kind == "old" else 1.0
        for k in range(1, order + 1):
            for g, n in counts[kind].ngrams[k].items():
                key = tuple(alphabet.map.get(c, -1) for c in g)
                n = round(n * weight)
                if n and -1 not in key:
                    tables[k][key] += n
    return alphabet, packlib.dense_tables(tables, alphabet.size, order, discount=opt["discount"])


def usable(word, count, source, opt, letters):
    """Whether a word seen `count` times (in one pseudo-source, or None: in two or more) can
    be in the list."""
    if count < opt["min_count"] or (source is not None and count < 4 * opt["min_count"]):
        return False
    if len(word) == 1:
        return word in SINGLE_LETTER_WORDS
    return letters.issuperset(word) and not packlib.is_letter_run(word)


def word_list(counts, opt, budget):
    """{word: class} (at most `budget` words), how many words there were to pick from, and
    how many of the kept ones only the old spelling has."""
    total, where = collections.Counter(), {}
    for kind in MODERN:
        total.update(counts[kind].words)
        for w, s in counts[kind].sources.items():
            if where.setdefault(w, s) != s:
                where[w] = None
    weights = {k: opt["w_" + k] for k in MODERN}
    norm = sum(weights.values())
    p = {}
    for w, n in total.items():
        if usable(w, n, where[w], opt, ALLOWED):
            x = sum(weights[k] * counts[k].words.get(w, 0) / counts[k].stats["tokens"] for k in MODERN)
            if x > 0:
                p[w] = x / norm
    candidates = len(p)
    c = counts["old"]
    old = {w: opt["w_old"] * n / c.stats["tokens"] for w, n in c.words.items()
           if w not in p and usable(w, n, c.sources[w], opt, ALLOWED_OLD)}
    old = {w: old[w] for w in sorted(old, key=lambda w: (-old[w], w))[:opt["max_old_words"]]}
    # A word with ё is listed with е too, at the frequency of both spellings together
    for w in sorted(w for w in p if "ё" in w):
        e = w.replace("ё", "е")
        p[e] = p.get(e, 0.0) + p[w]
    kept = {w: p[w] for w in sorted(p, key=lambda w: (-p[w], w))[:budget - len(old)]}
    for w, x in old.items():
        kept.setdefault(w, x)
    scale = 1e12
    pseudo = {w: max(1, round(x * scale)) for w, x in kept.items()}
    return packlib.word_classes(pseudo, scale, budget), candidates, len(old)


def model_size(alphabet, dense, n_words):
    """Bytes of model.bin with n_words words (packlib.write_model's layout)."""
    def pad(n):
        return n + (-n) % 8
    n_buckets = max(1, math.ceil(n_words / (8 * 0.92)))
    return (pad(16 + 12 * 4) + pad(8) + pad(4 + 8 * len(alphabet.map))
            + pad(12 + sum(len(t) for t in dense)) + pad(72 + 32 * n_buckets))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.environ.get("GON_DATA_DIR", DEFAULT_CACHE))
    ap.add_argument("--fetch", action="store_true", help="download the sources into the cache")
    ap.add_argument("--out", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--info", default=None, help="where to write build.json (default: next to --out)")
    ap.add_argument("--counts-cache", default=None, help="scratch dir for counts (experiments)")
    ap.add_argument("--opt", action="append", default=[], help="key=value: a model option (DEFAULTS)")
    args = ap.parse_args()
    opt = dict(DEFAULTS)
    for kv in args.opt:
        k, v = kv.split("=", 1)
        if k not in opt:
            sys.exit(f"unknown option {k}")
        opt[k] = type(DEFAULTS[k])(v)
    with open(os.path.join(ROOT, "bench", "sources", "sources.json"), encoding="utf-8") as f:
        books = corpus_train_books(json.load(f))
    if args.fetch:
        fetch_all(args.cache, books)
        return

    counts = count_all(args.cache, books, args.counts_cache)
    alphabet, dense = ngram_tables(counts, opt)
    budget = opt["max_words"]
    if not budget:
        while model_size(alphabet, dense, budget + 1) <= MODEL_BUDGET:
            budget += 1
    classes, candidates, n_old = word_list(counts, opt, budget)
    params = {k: opt[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    size = packlib.write_model(args.out, "ru", ["cyrillic"], params, alphabet=alphabet,
                               dense=dense, words=classes)
    dumps = {}
    for rel in (WIKISOURCE, WIKINEWS):
        with open(dump_info(args.cache, rel), encoding="utf-8") as f:
            dumps[rel] = json.load(f)
    inputs = [TATOEBA, GV, WIKISOURCE, WIKINEWS] + [f"gutenberg/pg{n}.txt" for n in books]
    info = {
        "inputs": [[rel, sha256_file(packlib.inside(args.cache, rel))] for rel in sorted(inputs)],
        "dumps": dumps,
        "options": opt,
        "counts": {k: dict(sorted(counts[k].stats.items())) for k in sorted(counts)},
        "word_candidates": candidates,
        "words_kept": len(classes),
        "old_spelling_words": n_old,
        "model_bytes": size,
        "model_sha256": sha256_file(args.out),
        "params": params,
    }
    info_path = args.info or os.path.join(os.path.dirname(os.path.abspath(args.out)), "build.json")
    with open(info_path, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(json.dumps({k: v for k, v in info.items() if k != "inputs"}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()

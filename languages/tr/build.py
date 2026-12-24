#!/usr/bin/env python3
"""Builds languages/tr/model.bin from the data cache. Deterministic.

    python3 languages/tr/build.py --fetch [--cache DIR]  # first: download the sources
    python3 languages/tr/build.py [--cache DIR]          # model.bin, build.json

Training sources (README.md here has URLs, licences and sha256):

* tatoeba: the Turkish Tatoeba sentences of the contributors in the train split
  (CC BY 2.0 FR);
* news: Voice of America's Turkish service, from Multilingual Open Text v1.11 (public
  domain text, collection CC BY 4.0);
* web: Global Voices in Turkish (OPUS GlobalVoices v2018q4, CC BY 3.0);
* speech: Common Voice's collected Turkish sentences (CC0) and the Turkish utterances of
  Amazon's MASSIVE 1.1 (CC BY 4.0).

English Tatoeba sentences of train contributors only tell which words of the Turkish sources are
English (names of films, quotations); they are not counted.

Sentences whose letters are those of a Turkish dev or test text of the benchmark corpus are
left out of every source, and so are paragraphs with more common English words than common
Turkish ones.

Turkish is often written without its own letters: most software upper-cases i to I (which is
the capital of ı), and text typed on other keyboards or deciphered with a-z only has `cocuk`
for `çocuk`. So:

* the words are listed and looked up without Turkish letters (the CASE overrides map ç, ğ, ı,
  ö, ş, ü and their capitals to c, g, i, o, s, u);
* the n-grams keep ç, ğ, ö, ş, ü apart from their base letters, so Turkish spelling still
  counts as evidence, but have one symbol for i and ı; a quarter of the counts is the
  same text without Turkish letters.

The model choices compared on dev are in README.md; `--opt key=value` overrides them.
`--counts-cache DIR` keeps the counts between experiments; `--out`, `--info` write elsewhere.
Standard library only, Python 3.9+.
"""

import argparse
import bz2
import collections
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tarfile
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "languages", "common"))
import packlib  # noqa: E402

USER_AGENT = "gibberish-or-not-tr-pack/1.0 (https://github.com/bee-san/gibberish-or-not)"

# cache path: (URL, sha256)
TATOEBA = "tatoeba-20261219/tur_sentences_detailed.tsv.bz2"
TATOEBA_EN = "tatoeba-20261219/eng_sentences_detailed.tsv.bz2"
MOT = ["mot-tr/tur_amerikaninsesi-v1.11.tgz", "mot-tr/tur_voaturkce-v1.11.tgz"]
GLOBAL_VOICES = "globalvoices-tr/GlobalVoices-v2018q4-mono-tr.txt.gz"
COMMON_VOICE = "commonvoice-tr/sentence-collector-a6851911.txt"
MASSIVE = "massive-tr/amazon-massive-dataset-1.1.tar.gz"
SOURCES = {
    TATOEBA: (
        "https://downloads.tatoeba.org/exports/per_language/tur/tur_sentences_detailed.tsv.bz2",
        "d5d26ee5f29b97c1b457cb7637b838096d8f0bbcb9028005baa4eaf18e948d12"),
    TATOEBA_EN: (
        "https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_detailed.tsv.bz2",
        "78882e1309849bc7e58f3a5e3528588a64d51eb868f670a0ad04e11cf4b4fc62"),
    MOT[0]: (
        "https://github.com/bltlab/mot/releases/download/v1.11/tur_amerikaninsesi.tgz",
        "0ff9502b055f0f4f4daf622989f05240d4d199fa76f27a07d4e9703d20701c68"),
    MOT[1]: (
        "https://github.com/bltlab/mot/releases/download/v1.11/tur_voaturkce.tgz",
        "58338f473a807b8693d4674f39894871a7577bce7f707633fcdb55674d017b62"),
    GLOBAL_VOICES: (
        "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/tr.txt.gz",
        "364125f773c5b47d06ef1c874f671152362039997a411187e559c40117c175fa"),
    COMMON_VOICE: (
        "https://raw.githubusercontent.com/common-voice/common-voice/"
        "a6851911d16d6b9c24454058dc5ce62ab32cbb0c/server/data/tr/sentence-collector.txt",
        "28e2d0955f640d001dd90c6205c1e55cde18528a2bed45cc99389bc0d4058ece"),
    MASSIVE: (
        "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
        "4cba5faa11c71437928e17cb1b9b3d8b8e727e7ea363a3a9a8045e19c0491577"),
}
KINDS = {"tatoeba": [TATOEBA], "news": MOT, "web": [GLOBAL_VOICES],
         "speech": [COMMON_VOICE, MASSIVE]}

DEFAULTS = {
    # Letters that share a symbol: "full" (none), "dot" (i and ı), "ascii" (every Turkish
    # letter with its base letter)
    "alphabet": "dot",
    # Spellings the word list reads as one: "std" (Turkish case rules only: I is ı), "dot"
    # (ı, I, İ, i are i), "ascii" (every Turkish letter is its base letter)
    "words": "ascii",
    # Letters Turkish uses only in foreign names: no symbol, they count against the text
    "foreign": "",
    "order": 3,
    "discount": 0.75,
    # Share of the n-gram counts that is the same text without Turkish letters
    "ascii_ngrams": 0.25,
    "max_words": 0,  # 0: as many as fit the size budget
    "min_count": 3,
    # Words this many times as frequent in English Tatoeba as in the Turkish sources are left
    # out (0: none)
    "english": 50.0,
    "w_tatoeba": 2.0,
    "w_news": 1.0,
    "w_web": 0.5,
    "w_speech": 0.5,
    # Spellings without Turkish letters (`cocuk` for `çocuk`) added this many classes rarer
    # than their word (0: off); no effect with words=ascii, where they are the same word
    "accentless": 2,
    "lambda": -2.0,
    "max_word_chars": 16,
    "seg_min_letters": 5,
    # Added to the mean n-gram log10 P in the ranking (0: log10 of the alphabet size)
    "rank_offset": 1.4,
}
COUNT_ORDER = 3
# model.bin + calibration.txt <= 400 KB (docs/languages.md); calibration.txt is ~4 KB
MODEL_BUDGET = 409_600 - 5_000

LETTERS = "abcdefghijklmnopqrstuvwxyzçğıöşü"
TURKISH_CASE = {"I": "ı", "İ": "i"}
CIRCUMFLEX = {"â": "a", "î": "i", "û": "u"}
ASCII = str.maketrans("çğıöşü", "cgiosu")
DOT = str.maketrans("ı", "i")
# `o` is a word (he, she, it); the others are the suffixes after an apostrophe (Tom'a,
# Ankara'yı has yı)
SINGLE_LETTER_WORDS = set("oaeıiuün")
ROMAN = re.compile(r"^[ıivxlcdm]+$")
TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.U)
NEUTRAL = re.compile(r"\d|://|@")
SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s+|\n+")
COMMON = set("ve bir bu da de için çok ile ne o gibi daha var ama en kadar olarak olan sonra "
             "mi mı ben sen biz siz onlar değil her şey yok ya ki ise iki dedi oldu olduğunu "
             "tarafından veya büyük yeni ilk göre arasında şu beni onu bana ona nasıl".split())
COMMON_EN = set("the of and to is that it was for with his they be at have this from by but "
                "what some we can out were all there when your how said an each she which "
                "their time will about many then them would like these her make him has more "
                "could my than who been now you not are as or if in on".split())


# ------------------------------------------------------------------------- sources --

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:  # NOSONAR - callers pass inside(cache, ...) paths
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(cache):
    """Downloads the sources the cache doesn't have (it is write-once)."""
    for rel, (url, digest) in SOURCES.items():
        path = packlib.inside(cache, rel)
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)  # NOSONAR - path = inside(cache, rel)
        tmp = f"{path}.tmp{os.getpid()}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:  # NOSONAR
            shutil.copyfileobj(r, f)
        got = sha256_file(tmp)
        if got != digest:
            os.remove(tmp)  # NOSONAR - inside the cache
            sys.exit(f"{url}: sha256 {got}, expected {digest}")
        os.rename(tmp, path)  # NOSONAR - inside the cache
        sys.stderr.write(f"fetched {rel}\n")


def tatoeba_texts(cache, export=TATOEBA):
    """(pseudo-source, sentence) of the contributors in the train split."""
    n = 0
    with bz2.open(packlib.inside(cache, export), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            user = parts[3] if parts[3] != "\\N" else "-"
            if packlib.tatoeba_split(user) == "train":
                yield f"tatoeba:{n // 10_000}", parts[2]
                n += 1


def news_texts(cache):
    """(pseudo-source, title or paragraph) of every article detected as Turkish."""
    n = 0
    for rel in MOT:
        with tarfile.open(packlib.inside(cache, rel), "r|gz") as tar:  # NOSONAR - read, not extracted
            for member in tar:
                if not member.isfile() or not member.name.endswith(".json"):
                    continue
                doc = json.load(tar.extractfile(member))
                if doc.get("predicted_language") != "tur":
                    continue
                for text in [doc.get("title") or ""] + doc["paragraphs"]:
                    yield f"news:{n // 1000}", text
                n += 1


def web_texts(cache):
    with gzip.open(packlib.inside(cache, GLOBAL_VOICES), "rt", encoding="utf-8") as f:
        for n, line in enumerate(f):
            yield f"gv:{n // 1000}", line


def speech_texts(cache):
    with open(packlib.inside(cache, COMMON_VOICE), encoding="utf-8") as f:  # NOSONAR
        for n, line in enumerate(f):
            yield f"cv:{n // 5000}", line
    with tarfile.open(packlib.inside(cache, MASSIVE), "r|gz") as tar:  # NOSONAR - read, not extracted
        for member in tar:
            if member.name == "1.1/data/tr-TR.jsonl":
                for n, line in enumerate(tar.extractfile(member)):
                    yield f"massive:{n // 5000}", json.loads(line)["utt"]


READERS = {"tatoeba": tatoeba_texts, "news": news_texts, "web": web_texts, "speech": speech_texts}


def heldout_key(text):
    """packlib.letters_key, the same for every way of writing i (`İ`, `I`, `ı`)."""
    return packlib.letters_key(text.replace("İ", "i")).translate(DOT)


def is_english(text):
    toks = [t.lower() for t in TOKEN.findall(text)]
    return len(toks) >= 6 and (sum(t in COMMON_EN for t in toks) > sum(t in COMMON for t in toks))


# ------------------------------------------------------------------------ counting --

class Letters(dict):
    """str.translate table: letters of the full alphabet (any case) to the letter, other
    letters to '|' (they break the n-gram context), everything else deleted."""

    def __missing__(self, code):
        c = chr(code)
        v = None
        if c.isalpha():
            v = TURKISH_CASE.get(c) or c.lower()[0]
            v = CIRCUMFLEX.get(v, v)
            if v not in LETTERS:
                v = "|"
        self[code] = v
        return v


def word_parts(raw):
    """The normalised parts of a token: `Ankara'nın` is looked up as `ankara` and `nın`."""
    word = packlib.normalise_word(raw, TURKISH_CASE)
    return ["".join(CIRCUMFLEX.get(c, c) for c in p) for p in word.split("'") if p]


def training_texts(cache, kind, held, stats):
    """(pseudo-source, text) as it is counted: each text once, no English, nothing held out."""
    seen = set()
    for source, text in READERS[kind](cache):
        text = unicodedata.normalize("NFC", text).strip()
        digest = hashlib.sha256(text.encode("utf-8")).digest()[:12]
        if not text or digest in seen:
            continue
        seen.add(digest)
        if is_english(text):
            stats["english_texts_dropped"] += 1
            continue
        sentences = [s for s in SENTENCE_END.split(text) if s]
        kept = [s for s in sentences if heldout_key(s) not in held]
        stats["heldout_sentences_dropped"] += len(sentences) - len(kept)
        if heldout_key(text) in held or not kept:
            stats["heldout_texts_dropped"] += 1
            continue
        stats["texts"] += 1
        yield source, " ".join(kept)


def audit(cache, held):
    """Looks for the first 40 letters of every held-out text anywhere in the training text."""
    starts = {k[:40] for k in held if len(k) >= 40}
    found = set()
    for kind in KINDS:
        for _, text in training_texts(cache, kind, held, collections.Counter()):
            key = heldout_key(text)
            found.update(k for i in range(len(key) - 39) if (k := key[i:i + 40]) in starts)
    print(f"{len(starts)} held-out texts of 40+ letters, {len(found)} found in the training text")
    for k in sorted(found):
        print(k)


def count_kind(cache, kind, held):
    """Counts of one kind of source, JSON-able."""
    ngrams = [collections.Counter() for _ in range(COUNT_ORDER + 1)]
    words, lower = collections.Counter(), collections.Counter()
    first = {}  # word -> the pseudo-source it was seen in, None once seen in 2+
    stats = collections.Counter()
    table, parts_of = Letters(), {}
    for source, text in training_texts(cache, kind, held, stats):
        run = []
        runs = [run]
        for chunk in text.split():
            if NEUTRAL.search(chunk):
                run = []
                runs.append(run)
                continue
            run.append(chunk.translate(table))
            for raw in TOKEN.findall(chunk):
                if raw not in parts_of:
                    parts_of[raw] = word_parts(raw)
                is_lower = raw.islower()
                for w in parts_of[raw]:
                    words[w] += 1
                    lower[w] += is_lower
                    if first.setdefault(w, source) != source:
                        first[w] = None
        for r in runs:
            for s in "".join(r).split("|"):
                stats["letters"] += len(s)
                for k in range(1, COUNT_ORDER + 1):
                    ngrams[k].update([s[i:i + k] for i in range(len(s) - k + 1)])
    stats["tokens"] = sum(words.values())
    return {"ngrams": [dict(c) for c in ngrams],
            "words": {w: [n, lower[w], first[w] is None] for w, n in words.items()},
            "stats": dict(sorted(stats.items()))}


def count_english(cache):
    """Counts of the words of English Tatoeba, as the Turkish word list spells them."""
    words = collections.Counter()
    for _, text in tatoeba_texts(cache, TATOEBA_EN):
        words.update(w.lower().translate(ASCII) for w in TOKEN.findall(text))
    return dict(words)


def heldout():
    return {k.replace("i\u0307", "i").translate(DOT) for k in packlib.heldout_keys(ROOT, "tr")}


def count_all(args):
    held = heldout()
    out = {}
    for kind in [*KINDS, "english"]:
        cached = args.counts_cache and os.path.join(args.counts_cache, f"{kind}.json")
        if cached and os.path.exists(cached):
            with open(cached, encoding="utf-8") as f:  # NOSONAR - the user's own scratch dir
                out[kind] = json.load(f)
            continue
        if kind == "english":
            out[kind] = count_english(args.cache)
        else:
            out[kind] = count_kind(args.cache, kind, held)
        if cached:
            os.makedirs(args.counts_cache, exist_ok=True)  # NOSONAR - see above
            with open(cached, "w", encoding="utf-8") as f:  # NOSONAR - see above
                json.dump(out[kind], f, ensure_ascii=False)
    return out


# --------------------------------------------------------------------------- model --

def alphabet_groups(mode, foreign):
    """The characters of each symbol. The n-gram model looks characters up as they are
    before it lower-cases them, so capitals that the CASE overrides change are listed."""
    fold = {"full": {}, "dot": DOT, "ascii": ASCII}[mode]
    groups = {}
    for c in LETTERS:
        if c in foreign:
            continue
        groups.setdefault(c.translate(fold), []).append(c)
    for c, base in CIRCUMFLEX.items():
        groups[base] += [c, c.upper()]
    for c, capital in zip("çğiöşü", "ÇĞİÖŞÜ"):
        groups[c.translate(fold)].append(capital)
    return [groups[c] for c in sorted(groups)]


def case_overrides(mode):
    if mode == "std":
        return dict(TURKISH_CASE)
    out = {"ı": "i", "İ": "i", "â": "a", "Â": "a", "î": "i", "Î": "i"}
    if mode == "dot":
        out.update({"û": "u", "Û": "u"})
    else:  # at most 16 overrides: û is left out
        for c in "çğöşü":
            out[c] = out[c.upper()] = c.translate(ASCII)
    return out


def ngram_tables(counts, opt):
    alphabet = packlib.Alphabet(alphabet_groups(opt["alphabet"], opt["foreign"]))
    order = opt["order"]
    share = opt["ascii_ngrams"]
    grams = [collections.Counter() for _ in range(order + 1)]
    for c in counts.values():
        for k in range(1, order + 1):
            for g, n in c["ngrams"][k].items():
                if any(x in opt["foreign"] for x in g):
                    continue
                grams[k][tuple(alphabet.map[x] for x in g)] += n * (1 - share)
                if share:
                    grams[k][tuple(alphabet.map[x] for x in g.translate(ASCII))] += n * share
    return alphabet, packlib.dense_tables(grams, alphabet.size, order, discount=opt["discount"])


def word_list(counts, english, opt, budget):
    """{word: class} for the most frequent words, and how many candidates there were."""
    fold = {"std": {}, "dot": DOT, "ascii": ASCII}[opt["words"]]
    weights = {k: opt[f"w_{k}"] for k in counts}
    total = sum(weights.values())
    freq, count, lower = collections.Counter(), collections.Counter(), collections.Counter()
    two = set()
    for kind, c in counts.items():
        tokens = c["stats"]["tokens"]
        for w, (n, low, several) in c["words"].items():
            if any(ch not in LETTERS for ch in w) or (len(w) == 1 and w not in SINGLE_LETTER_WORDS):
                continue
            f = w.translate(fold)
            if several or f in count:
                two.add(f)
            count[f] += n
            lower[f] += low
            freq[f] += weights[kind] * n / tokens / total
    keep = {}
    all_english = sum(english.values())
    for w, n in count.items():
        if opt["english"] and english.get(w, 0) / all_english > opt["english"] * freq[w]:
            continue
        if n < opt["min_count"] or (w not in two and n < 10) or freq[w] <= 0:
            continue
        if packlib.is_letter_run(w) or (len(w) > 1 and ROMAN.match(w) and lower[w] < 0.3 * n):
            continue
        keep[w] = round(freq[w] * 1e12)
    ranked = sorted(keep, key=lambda w: (-keep[w], w))

    def variants(words, classes):
        """Spellings that other rules of writing give, each in the class of its most
        frequent word plus the option's distance."""
        extra = {}
        for w in words:
            forms = [w.translate(ASCII)] if opt["accentless"] else []
            if opt["words"] == "std" and opt["accentless"]:
                forms += [w.replace("i", "ı"), w.translate(ASCII).replace("i", "ı")]
            for v in forms:
                if v not in classes and v not in extra:
                    extra[v] = min(15, classes[w] + opt["accentless"] - 1)
        return extra

    # The most words that fit together with their variants
    lo, hi = 1, min(budget, len(ranked))
    classes = packlib.word_classes(keep, 1e12, hi)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        some = {w: classes[w] for w in ranked[:mid]}
        if mid + len(variants(ranked[:mid], some)) <= budget:
            lo = mid
        else:
            hi = mid - 1
    out = {w: classes[w] for w in ranked[:lo]}
    out.update(variants(ranked[:lo], out))
    return out, len(keep)


def words_that_fit(alphabet, dense, overrides):
    """How many words fit the size budget (packlib.write_model's layout)."""
    fixed = 16 + 12 * 5 + 8 * 6 + 8 * len(overrides) + 4 + 8 * len(alphabet.map)
    fixed += 12 + sum(len(t) for t in dense) + 72
    return int((MODEL_BUDGET - fixed) // 32 * 8 * 0.92)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.environ.get("GON_DATA_DIR"))
    ap.add_argument("--fetch", action="store_true", help="download the sources into the cache")
    ap.add_argument("--audit", action="store_true", help="look for evaluation text in the sources")
    ap.add_argument("--out", default=os.path.join(HERE, "model.bin"))
    ap.add_argument("--info", default=os.path.join(HERE, "build.json"))
    ap.add_argument("--counts-cache", help="scratch dir for counts (experiments)")
    ap.add_argument("--opt", action="append", default=[], help="key=value: a model option (DEFAULTS)")
    args = ap.parse_args()
    if not args.cache:
        sys.exit("--cache or GON_DATA_DIR: where the sources are")
    opt = dict(DEFAULTS)
    for kv in args.opt:
        k, v = kv.split("=", 1)
        opt[k] = type(DEFAULTS[k])(v)
    if args.fetch:
        fetch(args.cache)
        return
    if args.audit:
        audit(args.cache, heldout())
        return

    inputs = []
    for rel, (_, digest) in sorted(SOURCES.items()):
        if sha256_file(packlib.inside(args.cache, rel)) != digest:
            sys.exit(f"{rel}: not the file this pack was built from")
        inputs.append([rel, digest])
    counts = count_all(args)
    english = counts.pop("english")
    alphabet, dense = ngram_tables(counts, opt)
    overrides = case_overrides(opt["words"])
    budget = opt["max_words"] or words_that_fit(alphabet, dense, overrides)
    classes, candidates = word_list(counts, english, opt, budget)
    params = {k: opt[k] for k in ("lambda", "max_word_chars", "seg_min_letters")}
    if opt["rank_offset"]:
        params["rank_offset"] = opt["rank_offset"]
    size = packlib.write_model(args.out, "tr", ["latin"], params, alphabet=alphabet, dense=dense,
                               words=classes, case_overrides=overrides)
    info = {
        "inputs": inputs,
        "options": opt,
        "stats": {k: c["stats"] for k, c in counts.items()},
        "alphabet_size": alphabet.size,
        "word_candidates": candidates,
        "words_kept": len(classes),
        "model_bytes": size,
        "model_sha256": sha256_file(args.out),
    }
    with open(args.info, "w", encoding="utf-8") as f:  # NOSONAR - the build's own output
        json.dump(info, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(json.dumps(info, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()

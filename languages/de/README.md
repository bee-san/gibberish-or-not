# German (de)

The German pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 30 letters (a–z ä ö ü ß; 27 KB) and 86,538 words in 15 frequency classes | 404,592 bytes |
| `calibration.txt` | n-gram gate and pre-gate, and per length bucket the classifier's weights, score anchors and n-gram gate (`gib-bench fit --lang de`, budget mode, `--fpr-scale` 1) | 3,742 bytes |
| `build.py` | builds `model.bin` from the data cache, deterministically | |
| `build.json` | the build's inputs (1,329 files with sha256), options, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,334 bytes.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| [Tatoeba](https://tatoeba.org) German sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export fetched as `tatoeba-de/deu_sentences_detailed-20261219.tsv.bz2`, `08289262…605d` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 3.8 M words |
| The corpus's 14 German Project Gutenberg train books (`gutenberg_books.de`, the first 14 in id order, as `book_split` in `bench/scripts/make_corpus.py` has it) | sha256 per file in `build.json` | public domain in the USA | all 14 |
| More German Project Gutenberg books (`gutenberg-de/`), picked by fixed rules (`extra_books` in `build.py`): every `Text` of the catalog whose language is `de` alone and whose first author was born in 1840 or later, that isn't in the corpus's manifest, a dictionary, grammar, phrase book or reader, or by an author of a corpus dev or test book | fetched 2026-12-24 from the mirror `https://gutenberg.pglaf.org/cache/epub/<n>/pg<n>.txt`; sha256 per file in `build.json` | public domain in the USA | 1,082 books. Skipped (`build.json`, `stats.books.skipped`): 219 that share text with a dev or test book, 16 without a plain-text file, 6 whose header says "COPYRIGHTED", 4 that are under 25% common German words |
| [Wikinews](https://de.wikinews.org) auf Deutsch, articles only | dump of 2026-12-01, `dewikinews-20261201-pages-articles.xml.bz2`, `603c1842…7f9a` | CC BY 2.5, credited to de.wikinews.org | running text, without templates, tables and source lists |
| [Global Voices](https://de.globalvoices.org) auf Deutsch, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/de.txt.gz`, Last-Modified 2020-11-13, 4,224,964 bytes, `b5fd1816…ea72` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | with Wikinews, 4.7 M words |
| Project Gutenberg catalog, `pg_catalog-20261220.csv` | `585d9527…2841` | public domain (catalog data) | which books to fetch (not counted) |

No text of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed
word table (28-bit fingerprints and frequency classes). The NOTICE section for German, to add
at release:

> German (languages/de): Project Gutenberg books (public domain in the USA; the book numbers
> are in languages/de/build.json). Tatoeba (https://tatoeba.org), German sentences, export of
> 2026-12-19: CC BY 2.0 FR, by the Tatoeba contributors. Wikinews (https://de.wikinews.org),
> dump of 2026-12-01: CC BY 2.5, by the Wikinews contributors. Global Voices
> (https://globalvoices.org) auf Deutsch, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the
> Global Voices authors and translators.

Cleaning, before counting:

- **No evaluation text.** Every sentence whose letters are those of a German dev or test text
  of corpus v1 (`packlib.heldout_keys`) is dropped: 493 in books, 317 in Tatoeba, 12 in the news.
  Books that share 20 or more runs of 8 words with a dev or test book are left out whole. That
  rule is strict (a few common phrases in a long book are enough), and there are plenty of books.
- **No English.** Paragraphs of 6 or more words with more common English words than common
  German ones are dropped: 53,909 words in books, 1,473 in the news.
- Duplicate Tatoeba sentences and news lines are counted once.

In all, 328 million letters and 61.2 million words were counted (books 52.7 M).

## Model

- **Letters**: a–z, ä, ö, ü, ß, 30 symbols; any other letter is foreign and counts against the
  text. Upper case is found by lower-casing (`Ä` → `ä`, `ẞ` → `ß`), so no case overrides.
- **N-grams**: dense 3-gram tables of interpolated absolute-discounting estimates over the
  letters of each text with everything else removed, so space-less text scores like spaced text.
- **Words**: lower case; every word seen 3+ times in 2+ blocks of text (or 10+ times in one), no
  single letters, no runs of one letter, no Roman numerals written mostly in upper case. The
  frequencies are an equal mixture of books, Tatoeba and news. The 65,147 most frequent words, and
  21,391 spellings without German's own letters: `ss` for ß in the word's own class (`STRASSE`,
  Switzerland), and `fuer` and `fur` one class rarer than `für`. A spelling that is a word
  itself keeps its own class.
- **Parameters**: `lambda` -2.0, `max_word_chars` 16, `seg_min_letters` 6: English's.

## Model choices (dev split)

Every row: `build.py --opt …`, then `gib-bench fit` in budget mode at `--fpr-scale` 1, measured on
corpus v1 dev with en + es + de against en + es. `ae oe ue` and `a o u` are the recall of the 625
dev German positives that have ä, ö, ü or ß, respelt that way: a check for text typed or
deciphered without umlauts, not part of the corpus. One dev sample is 0.07 points of recall, so
differences under about 0.3 points are noise. B = `w_tatoeba=2 seg_min_letters=5`.

| variant (`--opt`) | words | de recall L/M/H | `ae oe ue` L/M/H | `a o u` L/M/H | shared false positives L/M/H | own junk M/H |
|---|---:|---|---|---|---|---|
| **shipped** (`w_tatoeba=1 seg_min_letters=6`) | 86,538 | 97.8 / 98.6 / 99.5 | 98.1 / 98.4 / 98.9 | 98.1 / 98.4 / 98.9 | 48 / 130 / 253 | 0.048% / 0.26% |
| B | 86,538 | 96.7 / 98.4 / 99.4 | 97.9 / 98.4 / 98.6 | 97.8 / 98.6 / 99.2 | 48 / 130 / 254 | 0.096% / 0.34% |
| B + `seg_min_letters=6` | 86,538 | 97.6 / 98.7 / 99.4 | 98.1 / 98.9 / 98.9 | 98.1 / 99.0 / 99.5 | 51 / 132 / 256 | 0.072% / 0.34% |
| B + `seg_min_letters=8` | 86,538 | 97.3 / 98.5 / 99.4 | 97.8 / 98.9 / 98.9 | 98.1 / 99.0 / 99.5 | 50 / 132 / 256 | 0.072% / 0.34% |
| B + `w_tatoeba=1` | 86,538 | 97.1 / 98.6 / 99.3 | 98.1 / 98.2 / 98.6 | 98.1 / 98.4 / 98.9 | 47 / 130 / 252 | 0.072% / 0.26% |
| B + `w_tatoeba=3` | 86,538 | 96.8 / 98.4 / 99.3 | 97.9 / 98.2 / 98.4 | 97.8 / 98.2 / 98.9 | 47 / 129 / 257 | 0.072% / 0.36% |
| B + `w_news=2` | 86,538 | 97.1 / 98.5 / 99.3 | 97.6 / 98.2 / 98.6 | 97.6 / 98.2 / 98.6 | 47 / 129 / 247 | 0.096% / 0.26% |
| B without other spellings (`ss=0 digraph=0 bare=0`) | 86,538 | 97.8 / 98.7 / 99.3 | 89.0 / 92.5 / 92.6 | 93.4 / 95.8 / 96.0 | 48 / 131 / 247 | 0.072% / 0.29% |
| B, only `ss` (`digraph=0 bare=0`) | 86,538 | 97.8 / 98.8 / 99.3 | 89.1 / 92.5 / 92.6 | 93.6 / 95.8 / 96.0 | 48 / 131 / 247 | 0.072% / 0.29% |
| B, `ss` and `ae oe ue` (`bare=0`) | 86,538 | 97.3 / 98.9 / 99.4 | 97.9 / 98.6 / 98.6 | 93.9 / 95.8 / 96.2 | 48 / 130 / 257 | 0.072% / 0.34% |
| B, other spellings only of common words (`variant_max_class=8`) | 86,538 | 97.9 / 98.7 / 99.1 | 94.6 / 95.2 / 96.5 | 96.2 / 96.5 / 97.3 | 49 / 130 / 246 | 0.072% / 0.29% |
| B, other spellings half a class rarer (`digraph=2 bare=2`) | 86,538 | 96.7 / 98.4 / 99.3 | 97.9 / 98.4 / 98.6 | 98.1 / 98.9 / 99.5 | 48 / 130 / 254 | 0.096% / 0.34% |
| B + `max_words=60000` | 59,998 | 96.3 / 98.1 / 98.9 | 96.5 / 97.1 / 97.3 | 96.6 / 97.6 / 98.1 | 48 / 130 / 255 | 0.096% / 0.34% |
| B + `alphabet=accents` (é, à, ç … folded into their base letter) | 86,502 | 96.8 / 98.6 / 99.4 | 97.9 / 98.6 / 98.6 | 97.8 / 98.7 / 99.2 | 49 / 127 / 251 | 0.096% / 0.34% |
| B + `alphabet=noß` (ß foreign) | 87,157 | 96.6 / 98.3 / 98.9 | 97.6 / 98.6 / 99.0 | 97.8 / 98.1 / 98.9 | 49 / 132 / 254 | 0.072% / 0.29% |
| B + `lambda=-2.5` | 86,538 | 96.6 / 98.7 / 99.3 | 97.8 / 97.9 / 98.6 | 98.2 / 98.4 / 99.2 | 47 / 132 / 250 | 0.096% / 0.29% |
| B + `lambda=-1.5` | 86,538 | 97.5 / 98.7 / 99.3 | 98.2 / 98.7 / 98.7 | 98.6 / 99.0 / 99.5 | 49 / 133 / 257 | 0.048% / 0.31% |
| B + `discount=0.5` | 86,538 | 96.8 / 98.6 / 99.4 | 97.9 / 98.4 / 98.6 | 97.8 / 98.6 / 99.2 | 48 / 130 / 254 | 0.096% / 0.34% |

en + es alone make 50 / 131 / 255 shared false positives.

What decided it:

- **Spellings without umlauts** are worth their room: at Medium they raise recall of `ae oe ue`
  text from 92.5% to 98.4% and of `a o u` text from 95.8% to 98.6%, for about a quarter of the
  word list. On B they cost ordinary German about a point of recall at Low (97.8 → 96.7%) and
  nothing beyond noise at Medium and High; the shipped row has that point back.
- The other options are within noise at Medium and High. The shipped row uses equal weights and
  English's segmentation, has 97.8% at Low and the best High recall, and no row accepts less
  German junk.
- 60,000 words lose 0.3–0.5 points against 86,538. ß has to be a letter (`STRAẞE` fails otherwise).

## Numbers

Framework 0d41d2f, on a GitHub runner, 2026-12-24. `build.py` ran twice, on two runners with
other hash seeds and numbers of processes, and gave the same `model.bin` and `build.json`.
`fit`: 24 / 10 / 3 new dev false positives at High / Medium / Low for a budget of 35.4 / 14.2 /
7.1.

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,647 positives) | Low 95.6%, Medium 96.5%, High 97.0%; sentences at Medium 98.1% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 50 → 48, Medium 131 → 130, High 255 → 253; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (4,175 negatives) | 0.048% (Low 0.048%, High 0.26%) | ≤ 1% | pass |
| 4. confusion, dev | de positives accepted at High reported as de: 99.1%; en reported as de 0.41%, es 0.00%; recall of en 0.0 / 0.0 / +0.1 points, of es unchanged | ≥ 90%; ≤ 3%; ≥ -0.2 | pass |
| 5. latency, dev, three runs alternating with main | p50 0.87–0.91 µs, p99 12.3–17.1 µs (main: 0.81–0.82 / 11.2–12.2 µs), all LATENCY_OK | ≤ 3 µs, ≤ 30 µs | pass |
| 6. size | 408,334 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| de recall (1,396 positives) | 97.8% | 98.6% | 99.5% |
| de sentences (426) | 99.3% | 99.5% | 100% |
| en + es without this pack, on German | 28.4% | 40.1% | 50.2% |
| 5.0.7 / Ciphey's English checker (frozen baselines), sentences | 11.0% / 4.7% | 49.8% / 26.3% | 95.5% / 45.5% |

- By category (Low / Medium / High): caps 99.4 / 100 / 100%, nospace 99.3 / 99.3 / 99.7%, phrase
  97.1 / 99.0 / 100%, mixed and paragraph 100%, short 93.5 / 96.3 / 97.2%, word 85.4 / 89.6 /
  96.9%.
- By length: 1–9 characters 90.3 / 93.7 / 97.5%, 10–19 96.9 / 98.7 / 99.6%, 20–49 99.8 / 99.8 /
  100%, 50 and more 100%.

### Test (corpus v1, run once: 2026-12-24 09:38Z, `model.bin` sha256 `41edad9b…0271`, `calibration.txt` `a2afe025…cf55`)

| | Low | Medium | High |
|---|---|---|---|
| de recall (1,647 positives) | 95.6% | 96.5% | 97.0% |
| de sentences (575) | 97.7% | 98.1% | 98.1% |
| shared junk false positives (90,764 negatives), en + es → en + es + de | 100 → 98 | 183 → 166 | 357 → 318 |
| own junk FPR (4,877) | 0.041% | 0.16% | 0.27% |

- de positives accepted at High reported as de: 97.0%; en reported as de 0.38%, es 0.24%. Recall of
  en 97.0 / 98.5 / 98.8% (without de 97.0 / 98.5 / 98.9%), of es 93.3 / 95.7 / 96.5% (93.3 /
  95.6 / 96.4%).
- By category (Low / Medium / High): caps 96.6 / 97.4 / 97.7%, nospace 96.9 / 97.2 / 97.4%, phrase
  91.2 / 92.9 / 94.7%, mixed and paragraph 100%, short 87.8 / 89.0 / 91.5%, word 79.5 / 87.2 /
  89.7%.

### Limits

- Single words of 4 or 5 letters are the weak spot: 73 / 80 / 95% of the dev texts of that length
  at Low / Medium / High. `Köln` (0.42) and `FUER` (0.45) alone are rejected at High; `FÜR` (0.94)
  and `FUER DIE SCHULE` (0.98) are accepted at Low.
- `Ue` in a word in capitals (`FUeR`) is odd case, which every pack rejects.
- Languages without a pack yet: de claims 11.3% of Dutch, 4.9% of French, 1.3% of Portuguese,
  1.3% of Italian and 1.2% of Turkish dev positives, and their recall changes where de ranks first and
  rejects (at Medium: French 64.6 → 62.3%, Italian 54.4 → 53.3%, Dutch 24.2 → 23.1%, Turkish
  10.3 → 8.9%). Gate 4 counts only packs on main; those packs win their text back in their PRs.

## Rebuild

```sh
python3 languages/de/build.py --fetch       # once: the sources into the cache (about 1.5 h, 540 MB)
python3 languages/de/build.py               # model.bin, build.json (about 3 min on 4 cores)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang de
cargo build --release -p gib-bench          # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export and Wikimedia only its latest dumps, so a later
`--fetch` gets other files than these (or none) and `model.bin` will differ; `build.json` has the
sha256 of the ones used.

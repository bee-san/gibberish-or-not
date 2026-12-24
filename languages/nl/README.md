# Dutch (nl)

The Dutch pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 32 letters (a–z é ë ï è ö ü; 34 KB) and 85,169 words in 15 frequency classes | 404,560 bytes |
| `calibration.txt` | written by `gib-bench fit --lang nl` (budget mode, `--fpr-scale` 1) | 3,719 bytes |
| `build.py` | builds `model.bin` from the data cache, deterministically | |
| `build.json` | options, what was read, model size and sha256, and the sha256 of the 955 input files | |

`model.bin` and `calibration.txt` are 408,279 bytes together; the budget is 409,600.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| The corpus's 14 Dutch Project Gutenberg train books (`gutenberg_books.nl`, the first 14 in id order, as `book_split` in `bench/scripts/make_corpus.py` has it) | sha256 per file in `build.json` | public domain in the USA | all 14 |
| The other Dutch Project Gutenberg books, picked from `pg_catalog-20261224.csv` (`585d9527…2841`) by fixed rules (`more_books` in `build.py`): Dutch only, not in the corpus's manifest, not about language, not by an author, editor or translator of a dev or test book | fetched 2026-12-24 from the mirror `https://gutenberg.pglaf.org/cache/epub/<n>/pg<n>.txt`; sha256 per file in `build.json` | public domain in the USA | 932 books. Left out: 1 whose header says "COPYRIGHTED", 3 that are under 25% common Dutch words |
| [Tatoeba](https://tatoeba.org) Dutch sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export of 2026-12-19, `nld_sentences_detailed.tsv.bz2`, `ec7937f1…c0cc` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 1.2 M words |
| Tatoeba English sentences, train contributors | the same export, `eng_sentences_detailed.tsv.bz2`, `78882e13…fc62` | CC BY 2.0 FR, as above | only to find English words in the Dutch sources; not counted |
| [Global Voices](https://nl.globalvoices.org) in het Nederlands, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/nl.txt.gz`, 2,008,850 bytes, `6e4e2b12…570b` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 0.8 M words |
| [rijksoverheid.nl](https://www.rijksoverheid.nl), the Dutch government's site: news, questions and answers, theme pages, weblogs and speeches | 6,000 of the 10,115 such pages in the sitemap (the first by the hash of their address), fetched 2026-12-24, `646c2c54…a1e5` | CC0 1.0, as each page's `DCTERMS.rights` says; 162 pages that don't say so, or were gone, are left out | 5,838 pages, 2.3 M words |

No text of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed
word table (28-bit fingerprints and frequency classes). The NOTICE section for Dutch, to add at
release:

> Dutch (languages/nl): Project Gutenberg books (public domain in the USA; the book numbers are
> in languages/nl/build.json). Tatoeba (https://tatoeba.org), Dutch and English sentences, export
> of 2026-12-19: CC BY 2.0 FR, by the Tatoeba contributors. Global Voices
> (https://globalvoices.org) in het Nederlands, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the
> Global Voices authors and translators. rijksoverheid.nl: CC0 1.0.

Left out before counting:

- **Evaluation text.** A paragraph (or line) goes if it, or one of its sentences, has the letters
  of a Dutch dev or test text of corpus v1 (`packlib.heldout_keys`), or if such a text of 40 or
  more letters is anywhere in it: 708 paragraphs of books, 575 Tatoeba sentences, 16 Global Voices
  lines and 23 of rijksoverheid.nl. No book has one of the long texts.
- **Other languages.** Paragraphs of 6 or more words with more common English, German or French
  words than Dutch ones: 5,202 in books, 3,221 in the other sources.
- Lines that occur twice in Tatoeba, Global Voices or rijksoverheid.nl count once.

In all, 283 million letters and 58.4 million words were counted (books 54.0 M). Nearly all the
books are in the spelling before 1934 or 1947 (`zoo`, `menschen`, `den`), so the pack accepts both
spellings; the other three sources are modern Dutch.

## Model

- **Letters**: a–z, é, ë, ï, è, ö, ü. Any other letter is foreign and counts against the text.
  `ij` is two letters.
- **N-grams**: dense 3-gram tables of interpolated absolute-discounting estimates over the
  letters of each text with everything else removed, so space-less text scores like spaced text.
- **Words**: lower case; every word seen 3+ times in 2+ books or blocks of lines (or 10+ times in
  one), no runs of one letter, no Roman numerals written mostly in upper case, no single letters
  but `u`, `t` and `s` (`'t`, `'s avonds`). The frequencies are a mixture of books 1, Tatoeba 2,
  rijksoverheid.nl 1 and Global Voices 0.5.
- **Spellings without accents** (`financiele`), half a class rarer than the word.
- **No English words**: 2,243 words more than 50 times as frequent in English Tatoeba sentences as
  in the Dutch sources (`the`, `with`) are left out.
- **Parameters**: `lambda` -1.5, `max_word_chars` 16, `seg_min_letters` 5, `rank_offset` 1.4.

## Model choices (dev split)

Every row: `build.py` with the options given, then `gib-bench fit` in budget mode, measured on
corpus v1 dev with en + es + fr + de + nl against the same without nl. "New FPs" is the change in
shared false positives, "as nl" the share of accepted Dutch reported as Dutch. The CI gate also
fails when a shipped language loses more than 0.2 points of recall in one length bucket, which is
one or two texts. One dev sample is 0.07 points of recall, so differences under about 0.3 points
are noise.

The alphabet and the rank offset, with `lambda` -2 and the single letters `u t s n k m`:

| `alphabet`, `rank_offset` | nl recall L/M/H | new FPs L/M/H | as nl | CI gate |
|---|---|---|---:|---|
| full (rarer accents belong to their letter), default | 94.5 / 97.1 / 99.1 | -2 / -6 / -7 | 97.8% | de and fr lose texts in 9 buckets |
| strict (é ë ï è ö ü only), default | 94.7 / 97.2 / 99.0 | -2 / -5 / -3 | 97.9% | 7 buckets |
| strict, 1.42 | 94.8 / 97.1 / 99.2 | -2 / -1 / +7 | 95.7% | 4 buckets |
| strict, 1.38 | 95.1 / 96.9 / 99.1 | 0 / +3 / +13 | 94.4% | 1 bucket |
| strict, 1.36 | 95.1 / 96.9 / 99.1 | +1 / +8 / +18 | 94.0% | 1 bucket |
| strict, 1.34 | 94.9 / 96.7 / 98.8 | +1 / +8 / +19 | 93.5% | ok |
| small (é ë ï ö only), 1.36 | 94.8 / 96.9 / 99.1 | +1 / +7 / +17 | 93.8% | 1 bucket |
| folded (a–z with every accent), 1.38 | 94.6 / 97.3 / 98.6 | 0 / 0 / +7 | 94.3% | 4 buckets |

The other options, changed one at a time from strict, 1.36:

| variant | nl recall L/M/H | single words L/M/H | new FPs L/M/H |
|---|---|---|---|
| (none) | 95.1 / 96.9 / 99.1 | 68.2 / 78.8 / 94.1 | +1 / +8 / +18 |
| `tatoeba` 1 | 94.6 / 96.7 / 99.1 | 67.1 / 77.6 / 92.9 | +1 / +6 / +18 |
| `tatoeba` 4 | 95.3 / 96.4 / 98.8 | 69.4 / 75.3 / 91.8 | +2 / +8 / +19 |
| `gov` 2 | 95.1 / 96.8 / 98.6 | 67.1 / 75.3 / 89.4 | +1 / +5 / +15 |
| `books` 0.5 | 95.1 / 96.8 / 98.8 | 68.2 / 75.3 / 91.8 | +1 / +6 / +18 |
| `modern` 5 | 95.1 / 96.9 / 98.9 | 67.1 / 80.0 / 92.9 | -2 / +3 / +9 |
| `seg_min_letters` 6 | 95.1 / 96.9 / 99.1 | 69.4 / 78.8 / 94.1 | +1 / +7 / +18 |
| `max_word_chars` 20 | 95.1 / 96.9 / 99.1 | 68.2 / 78.8 / 94.1 | +1 / +8 / +18 |
| `accentless` 2, or -1 (none) | 95.0, 95.1 / 96.9 / 99.1 | 68.2 / 78.8 / 94.1 | +1 / +8 / +18 |
| English words kept (`english` 1e9) | 95.0 / 96.7 / 98.8 | 70.6 / 78.8 / 94.1 | +1 / +7 / +16 |
| `lambda` -2.5 | 92.7 / 96.9 / 99.0 | 48.2 / 78.8 / 94.1 | +1 / +7 / +13 |
| `lambda` -1.5 | 95.9 / 97.5 / 99.1 | 74.1 / 80.0 / 91.8 | +2 / +6 / +16 |
| **`single` u** | 96.5 / 98.2 / 99.4 | 78.8 / 89.4 / 97.6 | +3 / +8 / +15 |

Both together, with strict:

| `lambda`, `single`, `rank_offset` | nl recall L/M/H | new FPs L/M/H | as nl | CI gate |
|---|---|---|---:|---|
| -2, u, 1.34 | 96.3 / 97.7 / 99.3 | +3 / +8 / +21 | 93.8% | ok |
| -1.75, u, 1.38 | 96.5 / 98.6 / 99.6 | +1 / +2 / +15 | 94.9% | ok |
| -1.5, u, 1.38 | 96.4 / 98.5 / 99.6 | 0 / +4 / +14 | 94.8% | ok |
| -1.5, u, 1.40 | 96.4 / 98.4 / 99.4 | -1 / +2 / +12 | 95.6% | ok |
| -1.5, u, 1.42 | 96.4 / 98.3 / 99.4 | 0 / +1 / +11 | 96.1% | de loses texts in 3 buckets |
| -1.5, none, 1.40 | 96.4 / 98.5 / 99.5 | -1 / +2 / +12 | 95.6% | ok |
| -1.5, u t, 1.40 | 96.4 / 98.4 / 99.5 | 0 / +2 / +11 | 95.6% | ok |
| **-1.5, u t s, 1.40** (shipped) | 96.5 / 98.7 / 99.6 | -1 / +2 / +11 | 95.6% | ok |

What decided it:

- **Single letters.** With `n`, `k` and `m` as words, junk splits into words too easily, and the
  calibration then has to be stricter with short texts. Without them, single words gain 10 points
  at Low and Medium. `u`, `t` and `s` cost nothing.
- **The rank offset.** With the default (1.51), Dutch ranks first on some short German and French
  texts, rejects them and ends the scoring. Lower offsets lose Dutch texts to German.
- **The alphabet.** With à, ê, ô and ç as letters, a long French text without spaces is lost.
- The word weights are within noise. `accentless` hardly shows on dev, which has 40 Dutch texts with
  accents; it is kept for deciphered text, and costs little.

## Numbers

Framework f4e6d17, 2026-12-24. `build.py` ran twice, with other hash seeds and numbers of
processes, and gave the same `model.bin` and `build.json`. `fit`: 31 / 11 / 2 new dev false
positives at High / Medium / Low for a budget of 35.4 / 14.2 / 7.1.

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,666 positives) | Low 95.0%, Medium 96.4%, High 97.7%; sentences at Medium 98.6% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 42 → 41, Medium 116 → 118, High 234 → 245; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (4,237 negatives) | 0.12% (Low 0.02%, High 0.38%) | ≤ 1% | pass |
| 4. confusion, dev | nl positives accepted at High reported as nl: 95.6%; reported as nl: en 0.12%, es 0.21%, de 0.21%, fr 0.63%; no recall lost in any of them | ≥ 90%; ≤ 3%; ≥ -0.2 points | pass |
| 5. latency, dev, three runs alternating with main | p50 1.4 µs, p99 14.1 µs in all three (main: 1.2–1.3 / 13.7–13.9 µs), all LATENCY_OK | ≤ 3 µs, ≤ 30 µs | pass |
| 6. size | 408,279 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| nl recall (1,377 positives) | 96.5% | 98.7% | 99.6% |
| nl sentences (426) | 99.8% | 99.8% | 100% |
| en + es + fr + de without this pack, on Dutch | 16.3% | 20.5% | 26.7% |

- By category (Low / Medium / High): caps 97.1 / 99.4 / 99.7%, nospace 98.9 / 99.3 / 100%, phrase
  94.5 / 99.1 / 100%, mixed 97.5% (39 of 40), paragraph 100%, short 90.2 / 96.4 / 98.2%, word
  80.0 / 91.8 / 97.6%.
- By length: 1–9 characters 84.5 / 94.6 / 98.4%, 10–19 97.7 / 99.2 / 99.6%, 20–49 99.6 / 99.6 /
  99.8%, 50 and more 100%.

### Test (corpus v1, run once: 2026-12-24 17:31Z, `model.bin` sha256 `bfa57028…3b0b`, `calibration.txt` `46f19ae4…9191`)

| | Low | Medium | High |
|---|---|---|---|
| nl recall (1,666 positives) | 95.0% | 96.4% | 97.7% |
| nl sentences (576) | 98.6% | 98.6% | 98.8% |
| shared junk false positives (90,764 negatives), without → with nl | 95 → 98 | 159 → 161 | 290 → 294 |
| own junk FPR (5,004) | 0.12% | 0.18% | 0.32% |

- nl positives accepted at High reported as nl: 95.1%; reported as nl: en 0.18%, es 0.12%, de
  0.55%, fr 0.29%. Accepted texts of en +6 / +4 / +4, es +1 / +1 / 0, de +3 / +1 / +2, fr -2 / -2 /
  -1 (of 1,699).
- By category (Low / Medium / High): caps 95.4 / 96.7 / 98.0%, nospace 93.6 / 95.0 / 96.7%, phrase
  91.0 / 91.0 / 93.0%, mixed and paragraph 100%, short 84.5 / 93.2 / 97.1%, word 86.1 / 93.1 /
  97.2%.

### Limits

- Very short texts: `hoi` (0.22), `nu` (0.35) and `foto's` (0.35) alone are rejected at High.
- The ligature `ĳ` (one character, rare) is a foreign letter: `ĳsbeer` alone is rejected.
- Two or three words that several languages could have written can be reported as another one:
  `financiele crisis` is accepted as English.
- Languages without a pack yet lose little: at Medium on dev, Italian 49.3 → 48.8%, Portuguese 36.9
  → 36.5%, Turkish 7.7 → 7.1%.

## Rebuild

```sh
python3 languages/nl/build.py --fetch       # once: the sources into the cache (about 1 h, 410 MB)
python3 languages/nl/build.py               # model.bin, build.json (about 5 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang nl
cargo build --release -p gib-bench          # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export, and the catalog and rijksoverheid.nl change every
day, so a later `--fetch` gets other files than these and `model.bin` will differ; `build.json` has
the sha256 of the ones used. rijksoverheid.nl refuses requests from GitHub's runners (403), so
`--fetch` stops there on a runner.

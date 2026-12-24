# Italian (it)

The Italian pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 4-gram letter model over 22 symbols (245 KB) and 36,498 words in 15 frequency classes | 404,560 bytes |
| `calibration.txt` | written by `gib-bench fit --lang it` (budget mode, `--fpr-scale` 1) | under 4 KB |
| `build.py` | builds `model.bin` from the data cache, deterministically | |
| `books.txt` | the Project Gutenberg books to train on, picked once by `build.py choose` | |
| `build.json` | the inputs with sha256, options, counts, model size and sha256 | |

Budget: 409,600 bytes for `model.bin` and `calibration.txt` together.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| [Tatoeba](https://tatoeba.org) Italian sentences by contributors in the train split | weekly export of 2026-12-19, `56cd050c…f3a9` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 0.5 M words |
| Tatoeba English sentences, train contributors | the same export, `78882e13…fc62` | CC BY 2.0 FR, as above | only to find English words in the other sources; not counted |
| The corpus's 14 Italian Project Gutenberg train books | sha256 per file in `build.json` | public domain in the USA | all 14 |
| 600 more Italian Project Gutenberg books (`books.txt`), picked by a hash from the 984 in `pg_catalog.csv` (`585d9527…2841`) that are in Italian only, not in the corpus, not about language or in dialect, and not by anyone who worked on a dev or test book | fetched 2026-12-24 from `https://gutenberg.pglaf.org/cache/epub/<n>/pg<n>.txt`; sha256 per file in `build.json` | public domain in the USA | 597. Skipped: 1010 and 1011 (no plain-text file), 33982 (9% common Italian words) |
| [Global Voices](https://it.globalvoices.org) in Italiano, from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/it.txt.gz`, 7,187,997 bytes, `a8438778…4d5f` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 2.9 M words |

No text of the sources is shipped: `model.bin` holds letter 4-gram probabilities and a hashed word
table (28-bit fingerprints and frequency classes). The NOTICE section for Italian, to add at
release:

> Italian (languages/it): Project Gutenberg books (public domain in the USA; the book numbers are
> in languages/it/build.json). Tatoeba (https://tatoeba.org), Italian and English sentences, export
> of 2026-12-19: CC BY 2.0 FR, by the Tatoeba contributors. Global Voices
> (https://globalvoices.org) in Italiano, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the Global
> Voices authors and translators.

Cleaning, before counting:

- **No evaluation text.** A sentence or paragraph is dropped if its letters are those of an Italian
  dev or test text, or if it starts with the same 40 letters: 351 in books, 349 in Tatoeba, 18 in
  Global Voices. `build.py audit` looks for those 40 letters anywhere in the training text and
  finds none of the 604.
- **No other languages.** Paragraphs of 8 or more words with under 10% common Italian words are
  dropped: 286,115 words in books, 9,865 in Global Voices, 86 in Tatoeba.

In all, 219.5 million letters and 45.2 million words were counted (books 41.7 M).

## Model

- **Letters**: the 21 letters of the Italian alphabet with accents folded into their vowel, and one
  symbol for j, k, w, x and y. Any other letter is foreign and counts against the text.
- **N-grams**: dense 4-gram tables over the letters of each text with everything else removed, so
  text without spaces scores like text with them.
- **Words**: every word seen 3 or more times in 2 or more books or blocks of 10,000 lines (or 10
  times in one). Books, Tatoeba and news weigh the same. `dell'alba` counts as `dell` and `alba`,
  as the library looks it up; the 1,000 most frequent such tokens are kept whole too.
- **Spellings without accents** (`perche`, `citta`) are as frequent as the word itself.
- **No English words**: words 50 or more times as frequent in English Tatoeba are left out.
- **Parameters**: `lambda` -2.0, `max_word_chars` 16, `seg_min_letters` 6, `rank_offset` 1.40.

## Model choices (dev split)

Every row: `build.py --opt …`, then `gib-bench fit`, against en + es + fr + de, before Portuguese
landed. "No accents" is the recall of the 448 dev positives that have an accent, written without
it; it isn't part of the corpus. "As it" is the share of all Italian positives reported as Italian.
One sample is 0.07 points, so differences under about 0.3 points are noise.

| letters, order, other options | words | recall L/M/H | no accents L/M/H | as it | false positives L/M/H | French texts gained L/M/H |
|---|---:|---|---|---:|---|---|
| none (main) | | 39.5 / 49.3 / 55.8 | | | 42 / 116 / 234 | |
| 26 symbols, 3-grams, `bare=0.3` | 88,739 | 96.8 / 98.6 / 99.2 | 96.2 / 97.8 / 97.8 | 93.5% | 40 / 106 / 241 | **-3 / -3 / 0** |
| the same, `rank_offset=1.33` | 88,739 | 96.4 / 98.4 / 98.8 | 96.2 / 97.8 / 97.8 | 89.4% | 41 / 114 / 252 | -1 / -2 / 0 |
| 31 symbols (accented vowels apart), 3-grams, `bare=0.3` | 85,861 | 97.1 / 98.9 / 99.3 | 96.7 / 97.8 / 97.8 | 95.7% | 39 / 106 / 236 | **-2 / -4 / -1** |
| 21 symbols (j as i, k as c, …), 4-grams, `bare=1`, `rank_offset=1.38` | 45,977 | 96.0 / 98.3 / 99.3 | 97.1 / 98.0 / 98.7 | 95.0% | 42 / 118 / 254 | +1 / 0 / 0 |
| 22 symbols, 4-grams, `bare=0`, `rank_offset=1.38` | 36,498 | 96.2 / 97.9 / 98.9 | 95.3 / 96.2 / 97.3 | 94.2% | 42 / 118 / 250 | 0 / +1 / +1 |
| 22 symbols, 4-grams, `bare=0.3`, `rank_offset=1.38` | 36,498 | 96.0 / 97.8 / 98.9 | 96.4 / 97.8 / 98.2 | 94.1% | 42 / 118 / 253 | 0 / 0 / 0 |
| **22 symbols, 4-grams, `bare=1`, `rank_offset=1.40`** | 36,498 | 96.0 / 97.8 / 98.9 | 97.1 / 98.0 / 98.4 | 95.0% | 42 / 117 / 252 | +3 / 0 / 0 |
| the same with `tatoeba=2` | 36,498 | 96.1 / 97.8 / 99.3 | 96.9 / 98.0 / 98.7 | 95.4% | 42 / 115 / 250 | +1 / 0 / 0 |

What decided it:

- **4-grams over few letters**, although they leave room for only 36,498 words. The library scores
  the three best-ranked packs of a long text. With 3-grams, Italian ranked above French on French
  texts such as `aller te promener`, French came fourth and was never scored. 4-grams tell the two
  apart. The 3-gram packs have 0.3 to 0.8 points more Italian recall, but fail the gate on French.
- **`bare=1`** has the best recall without accents and costs accented text nothing measurable.
- Weights, `lambda`, the kept elisions and `seg_min_letters` were within noise or worse.

## Numbers

Measured on 2026-12-24 against en + es + fr + de (f4e6d17), on a GitHub runner. **Portuguese landed
during that run, so the calibration has been fitted again since and these have to be measured again
before this pack lands.** `build.py` ran twice with other hash seeds and gave the same `model.bin`
and `build.json`.

| gate | measured | needed |
|---|---|---|
| 1. recall, test (1,668 positives) | Low 95.1%, Medium 97.4%, High 98.0%; sentences at Medium 99.3% | 80 / 90 / 92%; 95% |
| 2. shared junk false positives, dev (70,882 negatives) | Low 42 → 42, Medium 116 → 117, High 234 → 252 | at most +7 / +14 / +35 |
| 3. own junk FPR at Medium, dev (4,171 negatives) | 0.34% | ≤ 1% |
| 4. confusion, dev | 96.1% of the Italian accepted at High reported as it; reported as it: en 0.24%, es 1.13%, fr 0.78%, de 0.21%; no shipped language loses a text overall | ≥ 90%; ≤ 3%; ≥ -0.2 points |
| 5. latency, dev, four runs alternating with main | p50 2.1 µs, p99 15.7–16.4 µs (main: 1.4 / 15.3–15.9 µs) | ≤ 3 µs, ≤ 30 µs |
| 6. size | 408,312 bytes | ≤ 409,600 bytes |

On the test split 3.14% of Spanish is reported as Italian, and at Low German loses 4 of 1,647 texts
and at High French 4 of 1,699 (0.24 points each). Gate 4 is measured on dev, so this passes, but it
would miss on test.

### Limits

- Very short texts: `ciao`, `sì`, `è` and `È lì.` alone are rejected at High.
- The language of an accepted text can be wrong: `precipitevolissimevolmente` is reported as
  Spanish, and since Portuguese landed `Mia nonna preparava sempre le lasagne la domenica.` as
  Portuguese (rank 0.43 against 0.41).

## Rebuild

```sh
python3 languages/it/build.py fetch --cache DIR   # once: the sources (330 MB, about 40 min)
python3 languages/it/build.py --cache DIR         # model.bin, build.json (about 5 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang it
cargo build --release -p gib-bench                # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Needs Python 3.10 or newer. Tatoeba keeps only its latest weekly export, so a later `fetch` gets
other sentences than these and `model.bin` will differ; `build.json` has the sha256 of the ones
used.

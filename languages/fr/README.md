# French (fr)

The French pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 29 symbols (24 KB) and 87,127 words in 15 frequency classes | 404,584 bytes |
| `calibration.txt` | n-gram gate and pre-gate, and per length bucket the classifier's weights, score anchors and n-gram gate (`gib-bench fit --lang fr`, budget mode, `--fpr-scale` 1) | 3,817 bytes |
| `build.py` | builds `model.bin` from the data cache, deterministically | |
| `books.txt` | the Project Gutenberg books to train on, picked once by `build.py --select-books` | |
| `build.json` | the build's inputs (811 files with sha256), options, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,401 bytes.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| [Tatoeba](https://tatoeba.org) French sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export of 2026-12-19, `fra_sentences_detailed.tsv.bz2`, `d353c3f1…7558` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 318,960 sentences, 2.5 M words |
| Tatoeba English sentences, train contributors | the same export, `eng_sentences_detailed.tsv.bz2`, `78882e13…fc62` | CC BY 2.0 FR, as above | only to find English words in the French sources ("Model"); not counted |
| The corpus's 14 French Project Gutenberg train books (`gutenberg_books.fr`, the first 14 in id order, as `book_split` in `bench/scripts/make_corpus.py` has it) | sha256 per file in `build.json` | public domain in the USA | all 14 |
| 800 more French Project Gutenberg books (`books.txt`), picked from `pg_catalog-20261220.csv` (`585d9527…2841`) by fixed rules (`select_books` in `build.py`): French only, not in the corpus's manifest, not about language, not by an author, editor or translator of a dev or test book; the first 800 by the hash of their number | fetched 2026-12-24 from the mirror `https://gutenberg.pglaf.org/cache/epub/<n>/pg<n>.txt`; sha256 per file in `build.json` | public domain in the USA | 785. Skipped: 9 whose header says "COPYRIGHTED", 6 without a plain-text file |
| [Global Voices](https://fr.globalvoices.org) en Français, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/fr.txt.gz`, Last-Modified 2020-11-13, 22,609,605 bytes, `f8e37696…3542` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 456,213 distinct lines, 9.7 M words |

No text of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed
word table (28-bit fingerprints and frequency classes). The NOTICE section for French, to add
at release:

> French (languages/fr): Project Gutenberg books (public domain in the USA; the book numbers
> are in languages/fr/build.json). Tatoeba (https://tatoeba.org), French and English
> sentences, export of 2026-12-19: CC BY 2.0 FR, by the Tatoeba contributors. Global Voices
> (https://globalvoices.org) en Français, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the
> Global Voices authors and translators.

Cleaning, before counting:

- **No evaluation text.** Every sentence, and every Tatoeba text or news line as a whole, whose
  letters are those of a French dev or test text of corpus v1 (`packlib.heldout_keys`) is
  dropped: 1,985 in books, 334 in Tatoeba, 83 in Global Voices. `build.py --audit` then looks for
  the first 40 letters of the 1,078 dev and test texts that have so many, anywhere in the
  training text, and finds none.
- **No English.** Paragraphs and lines of 6 or more words with more common English words than
  French ones are dropped: 72,423 words in books, 12,872 in Global Voices.
- Duplicate Tatoeba sentences and Global Voices lines are counted once.

In all, 297 million letters and 66.6 million words were counted (books 54.5 M).

## Model

- **Letters**: a–z, é, ç and œ (with æ): 29 symbols. The other accents are folded into their
  vowel (è ê ë into e, à â into a, î ï, ô, ù û ü, ÿ). Any other letter is foreign and counts
  against the text. Upper case is found by lower-casing, so no case overrides.
- **N-grams**: dense 3-gram tables of interpolated absolute-discounting estimates over the
  letters of each text with everything else removed, so space-less text scores like spaced text.
- **Words**: lower case, with all their accents; every word seen 3+ times in 2+ blocks of text (or
  10+ times in one), no runs of one letter, no Roman numerals written mostly in upper case. A
  token with an apostrophe counts as its parts (`l'aube`: `l` and `aube`), as the library looks it
  up; the 1,000 most frequent are kept whole too (`c'est`, `aujourd'hui`). The frequencies are a
  mixture of books 1, Global Voices 1 and Tatoeba 2.
- **Accentless spellings** (`etait`, `coeur`), half a class rarer than the word, for text typed or
  deciphered without accents.
- **No English words**: 6,327 words that are 50 or more times as frequent in English Tatoeba
  sentences as in the French sources (`computer`, `the`, `house`) are left out. They come from
  quotations, names and titles. `but`, `four`, `or` and `on` stay, they are French too.
- **Parameters**: `lambda` -1.75, `max_word_chars` 16, `seg_min_letters` 5, `rank_offset` 1.38.

## Model choices (dev split)

Every row: `build.py --opt …`, then `gib-bench fit` in budget mode at `--fpr-scale` 1, measured on
corpus v1 dev against en + es, before German landed. "Accentless" is the recall of the 744 dev
French positives with an accent or ligature, written without them; it isn't part of the corpus.
"en" is the change in accepted English texts (gate 4 allows -6). One dev sample is 0.07 points of
recall, so differences under about 0.3 points are noise.

The alphabet, with `lambda` -2, all English words and the default rank offset:

| alphabet | fr recall L/M/H | accentless L/M/H | en L/M/H | en / es reported as fr |
|---|---|---|---|---|
| all 42 letters of French spelling | 95.8 / 97.2 / 98.0 | 96.0 / 97.4 / 98.3 | **-0.2 / -0.3 / -0.3 points** | 2.5% / 2.6% |
| 36 symbols (rare accents folded) | 95.8 / 97.4 / 98.2 | 95.4 / 97.2 / 98.4 | +0.1 / -0.2 / -0.1 points | 1.6% / 1.6% |
| 38 letters, without ë ï ü ÿ æ | 95.9 / 97.3 / 98.2 | 96.0 / 97.3 / 98.4 | +0.1 / -0.2 / -0.1 points | 1.9% / 1.9% |
| **29 symbols** (é ç œ) | 96.0 / 97.6 / 98.2 | 95.3 / 97.2 / 98.0 | +7 / 0 / +1 texts | 1.1% / 0.4% |

Changes to the 29-symbol row, one at a time:

| variant (`--opt`) | fr recall L/M/H | accentless L/M/H | shared false positives L/M/H | en L/M/H |
|---|---|---|---|---|
| (none) | 96.0 / 97.6 / 98.2 | 95.3 / 97.2 / 98.0 | -7 / -11 / -20 | +7 / 0 / +1 |
| `lambda=-1.75` | 96.4 / 97.9 / 98.4 | 96.1 / 97.7 / 98.5 | -7 / -14 / -29 | +5 / 0 / +1 |
| `lambda=-2.5` | 96.0 / 97.5 / 98.0 | 95.3 / 97.3 / 97.4 | -8 / -13 / -22 | +2 / 0 / 0 |
| `accentless=0` | 96.1 / 97.4 / 97.9 | 89.5 / 91.7 / 94.0 | -6 / -12 / -22 | +7 / 0 / 0 |
| `accentless=1` | 96.3 / 97.6 / 98.2 | 95.8 / 97.2 / 98.0 | -7 / -11 / -18 | +9 / 0 / +1 |
| `w_tatoeba=1` | 96.2 / 97.6 / 98.1 | 95.8 / 97.0 / 97.8 | -7 / -12 / -21 | +6 / -2 / -2 |
| `w_tatoeba=3` | 96.3 / 97.6 / 98.2 | 94.9 / 97.2 / 98.0 | -5 / -11 / -20 | +5 / 0 / +1 |
| `w_gv=0` | 95.8 / 97.9 / 98.8 | 94.9 / 97.7 / 98.5 | -6 / -12 / -21 | +1 / -2 / -1 |
| `w_books=0.5` | 96.1 / 97.6 / 98.1 | 94.6 / 96.9 / 97.7 | -8 / -14 / -26 | +7 / -2 / -1 |
| `elided=0` | 96.3 / 97.5 / 98.2 | 95.7 / 96.8 / 97.8 | -4 / -11 / -23 | +2 / 0 / 0 |
| `elided=4000` | 96.0 / 97.7 / 98.2 | 95.2 / 97.0 / 98.0 | -7 / -11 / -19 | +7 / 0 / +1 |
| `seg_min_letters=6` | 95.8 / 97.7 / 98.4 | 96.1 / 97.4 / 98.1 | -6 / -11 / -21 | +2 / 0 / +1 |
| `max_words=50000` | 93.7 / 96.5 / 98.2 | 94.8 / 96.5 / 97.7 | -7 / -13 / -18 | +1 / 0 / +1 |

English words and the rank offset, with `lambda=-1.75`:

| `english` | `rank_offset` | fr recall L/M/H | en L/M/H | en reported as fr | repository's tests |
|---:|---:|---|---|---|---|
| 0 (keep them) | default (1.462) | 96.4 / 97.9 / 98.4 | +5 / 0 / +1 | 1.09% | `computer` is French |
| 0 | 1.415 | 96.3 / 97.7 / 98.3 | +5 / 0 / +1 | 0.71% | `computer` is French |
| 100 | default | 96.1 / 97.5 / 98.2 | **-5 / -7 / -6** | 0.74% | an English sentence is rejected |
| 100 | 1.415 | 96.3 / 97.7 / 98.2 | +1 / -1 / 0 | 0.47% | the same |
| 30 | 1.415 | 96.4 / 97.5 / 98.2 | +1 / -1 / 0 | 0.47% | the same |
| 50 | 1.44 | 96.3 / 97.5 / 98.1 | -3 / -5 / -4 | 0.68% | the same |
| 50 | 1.415 | 96.4 / 97.6 / 98.1 | +1 / -1 / 0 | 0.47% | the same |
| **50** | **1.38** | 95.7 / 97.5 / 98.1 | +2 / -1 / -1 | 0.30% | pass |

What decided it:

- **29 symbols.** The rank adds log10 of the alphabet's size, so a letter that French hardly uses
  makes French rank higher on everything. With 42 symbols it outranked English and Spanish on
  their own short texts, and gate 4 failed. `rank_offset=1.462` repairs the larger alphabets as
  well, but they cost words (75,484 against 87,127) and gain nothing.
- **No English words.** With them, French claims `computer`, because it ranks first and every pack
  knows the word.
- **`rank_offset` 1.38.** Without its English words, French rejects a few short English texts that
  it still ranks first on (`Child labor is illegal`), and a pack that ranks first and rejects ends
  the scoring. A lower offset lets English go first. It costs 0.7 points of French recall at Low
  and nothing measurable at Medium and High.
- **Accentless spellings** raise accentless recall at Medium from 91.7% to 97.2%.
- The rest is within noise. Global Voices stays for its modern vocabulary (the test split has
  Wikipedia text, dev hasn't).

## Numbers

Framework 0d41d2f with German (7da5f38), on a GitHub runner, 2026-12-24. `build.py` ran on two
runners, once from cached counts and once from the sources, and gave the same `model.bin` and
`build.json`. `fit`: 24 / 6 / 2 new dev false positives at High / Medium / Low for a budget of
35.4 / 14.2 / 7.1; with or without German it writes the same `calibration.txt`.

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,699 positives) | Low 94.3%, Medium 96.1%, High 97.0%; sentences at Medium 97.7% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 48 → 42, Medium 130 → 116, High 253 → 234; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (4,169 negatives) | 0.17% (Low 0.072%, High 0.29%) | ≤ 1% | pass |
| 4. confusion, dev | fr positives accepted at High reported as fr: 96.5%; en reported as fr 0.24%, es 0.35%, de 0.29%; accepted texts at Low / Medium / High: en +2 / -1 / -1 of 3,380, es 0 / +2 / +1 of 1,413, de 0 / +1 / 0 of 1,396 | ≥ 90%; ≤ 3%; ≥ -0.2 points | pass |
| 5. latency, dev, four runs alternating with main | p50 2.2 µs, p99 17.2–17.5 µs (main: 2.1 / 16.8–18.4 µs), all LATENCY_OK | ≤ 3 µs, ≤ 30 µs | pass |
| 6. size | 408,401 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

That runner is about twice as slow as the one the German README used. On it, 14 packs
(`--synthetic`) are over the p50 budget with and without French: 3.4–3.5 µs and 3.3–3.4 µs.

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| fr recall (1,418 positives) | 95.8% | 97.5% | 98.1% |
| fr sentences (425) | 98.8% | 98.8% | 99.3% |
| 5.0.7 / Ciphey's English checker (frozen baselines), sentences | 26.6% / 15.1% | 76.2% / 44.9% | 98.4% / 54.1% |

- By category (Low / Medium / High): caps 97.0 / 98.5 / 98.5%, nospace 97.9 / 98.2 / 99.3%, phrase
  93.7 / 96.4 / 96.4%, mixed 97.5%, paragraph 95.0% (19 of 20: the other is Old French), short
  86.0 / 93.9 / 95.6%, word 85.3 / 91.6 / 93.7%.
- By length: 1–9 characters 79.2 / 89.0 / 91.5%, 10–19 98.6 / 98.6 / 99.3%, 20–49 99.3 / 99.3 /
  99.4%, 50–199 99.4 / 99.7 / 99.7%.
- Written without accents: 96.2 / 97.0 / 98.3%.

### Test (corpus v1, run once: 2026-12-24 10:11Z, `model.bin` sha256 `20027087…29f8`, `calibration.txt` `062d118b…5d35`)

| | Low | Medium | High |
|---|---|---|---|
| fr recall (1,699 positives) | 94.3% | 96.1% | 97.0% |
| fr sentences (575) | 97.6% | 97.7% | 98.4% |
| fr recall by source: Tatoeba 879 / Wikipedia 436 / Gutenberg 382 | 95.6 / 89.2 / 97.4% | 96.7 / 92.7 / 98.4% | 98.0 / 93.6 / 98.7% |
| shared junk false positives (90,764 negatives), without → with fr | 98 → 95 | 166 → 159 | 318 → 290 |
| own junk FPR (4,927) | 0.10% | 0.22% | 0.45% |

- fr positives accepted at High reported as fr: 94.4%; en reported as fr 0.38%, es 0.59%, de 0.49%.
  Accepted texts at Low / Medium / High: en +7 / +1 / -1 of 5,026, es +3 / +1 / +3 of 1,690, de
  0 / +1 / +2 of 1,647.
- By category (Low / Medium / High): caps 95.4 / 96.6 / 97.3%, nospace 93.9 / 97.2 / 97.8%, phrase
  92.0 / 93.8 / 95.5%, mixed 90.0 / 90.0 / 97.5%, paragraph 100%, short 86.8 / 92.5 / 92.5%, word
  81.6 / 85.5 / 88.2%.
- The Wikipedia misses are mostly foreign names and phonetic spelling (`Generałowo`,
  `Wożuczyn-Cukrownia`, `Koninklijke Wijnegem`).

### Limits

- Very short texts: `été`, `n'a` and `je te` alone are rejected at High.
- The language of a short text can be wrong while the verdict is right: `RENDEZVOUSAMINUIT` is
  reported as English, `restaurant` as Spanish, `Le flag est flag{…}, bravo !` as German.
- Space-less text of more than 48 letters isn't split into words (a limit of the library), so an
  unusual one can be rejected: `SASOEURALECOEURLEGERAUJOURDHUICESTSONANNIVERSAIRE`.
- Mojibake with few accents still reads as French. All 11 French mojibake samples among dev's
  negatives are rejected, but `OÃ¹ Ãªtes-vous nÃ© ?` scores 0.80.
- Languages without a pack yet: fr claims 12.2% of Italian, 5.8% of Portuguese, 2.8% of Dutch and
  1.5% of Turkish dev positives. At Medium, recall goes from 53.3 to 49.3% for Italian, 23.1 to
  20.5% for Dutch and 8.9 to 7.7% for Turkish, where fr ranks first and rejects. Gate 4 counts
  only packs on main; those packs win their text back in their PRs.

## Rebuild

```sh
python3 languages/fr/build.py --fetch --cache DIR   # once: the sources into the cache (190 MB, about 1 h)
python3 languages/fr/build.py --cache DIR           # model.bin, build.json (about 7 min, 0.4 GB RAM)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang fr
cargo build --release -p gib-bench                  # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export, so a later `--fetch` gets other sentences than these
and `model.bin` will differ; `build.json` has the sha256 of the ones used.

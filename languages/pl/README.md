# Polish (pl)

The Polish pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 23 symbols (13 KB) and 90,027 words in 15 frequency classes | 404,568 bytes |
| `calibration.txt` | n-gram gate and pre-gate, and per length bucket the classifier's weights, score anchors and n-gram gate (`gib-bench fit --lang pl`, budget mode, `--fpr-scale` 1) | 3,723 bytes |
| `build.py` | builds `model.bin` from the downloaded sources, deterministically | |
| `works.txt` | the works of Wolne Lektury to train on, picked once by `build.py --step works` | |
| `build.json` | the build's inputs (1,497 files with sha256), settings, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,291 bytes.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| [Wolne Lektury](https://wolnelektury.pl), the Polish free library of the Wolne Lektury foundation: prose from Romanticism (about 1820) on, picked from its catalog of 2026-12-24 by fixed rules (`choose_works` in `build.py`) | fetched 2026-12-24 as `https://wolnelektury.pl/media/book/txt/<slug>.txt`; sha256 per file in `build.json` | public domain: only works whose own imprint says so (`Ten utwór jest w domenie publicznej`). The site's notes and themes (Free Art License) aren't in the text files, and the imprint is cut off | 1,368 of 1,556 works. Skipped: 112 without that sentence (new translations and recent works under CC BY-SA or the Free Art License), 76 without a text file (mostly collections whose parts are there) |
| The corpus's 13 Polish Project Gutenberg train books (`gutenberg_books.pl`, as `book_split` in `bench/scripts/make_corpus.py` has it) | sha256 per file in `build.json` | public domain in the USA | all 13; with Wolne Lektury 29.7 M words |
| [Wikinews](https://pl.wikinews.org) in Polish, articles only | dump of 2026-12-01, `plwikinews-20261201-pages-articles.xml.bz2`, `19ab71ef…21fc` | CC BY 2.5, credited to pl.wikinews.org | running text, without templates, tables, lists and sources |
| [Global Voices](https://pl.globalvoices.org) po polsku, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/pl.txt.gz`, Last-Modified 2020-11-13, 2,973,042 bytes, `994714dd…7fa1` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | with Wikinews, 4.1 M words |
| [Tatoeba](https://tatoeba.org) Polish sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export of 2026-12-19, `pol_sentences_detailed.tsv.bz2`, `9034fefe…e9f3` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 0.29 M words |
| Tatoeba English sentences, train contributors | the same export, `eng_sentences_detailed.tsv.bz2`, `78882e13…fc62` | CC BY 2.0 FR, as above | only to find English words in the Polish sources ("Model"); not counted |

No text of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed
word table (28-bit fingerprints and frequency classes). The NOTICE section for Polish, to add
at release:

> Polish (languages/pl): works in the public domain from Wolne Lektury (https://wolnelektury.pl)
> and Project Gutenberg (public domain in the USA); both are listed in languages/pl/build.json.
> Tatoeba (https://tatoeba.org), Polish and English sentences, export of 2026-12-19: CC BY 2.0
> FR, by the Tatoeba contributors. Wikinews (https://pl.wikinews.org), dump of 2026-12-01: CC BY
> 2.5, by the Wikinews contributors. Global Voices (https://globalvoices.org) po polsku, via OPUS
> GlobalVoices v2018q4: CC BY 3.0, by the Global Voices authors and translators.

Cleaning, before counting:

- **No evaluation text.** Nothing by the authors, collectors or editors of the corpus's ten dev
  and test books is taken from Wolne Lektury. Every sentence or paragraph whose letters are those
  of a Polish dev or test text of corpus v1 (`packlib.heldout_keys`) is dropped: 906 in books, 439
  in Tatoeba, 20 in the news. `build.py --step leaks` then looks for the first 40 letters of the
  479 dev and test texts that have so many, anywhere in the training text, and finds none.
- **Only Polish.** Paragraphs of 8 or more words of which fewer than one in seven are frequent
  Polish words or have a Polish letter are dropped (12.0 thousand): quotations in Latin, French,
  Russian or German, lists of names.
- Every paragraph is counted once (39.0 thousand repeated ones dropped): some works are there
  whole and in parts.

In all, 186 million letters and 34.1 million words were counted.

## Model

- **Letters**: the Polish alphabet, with ą ć ę ł ń ó ś ź ż folded into a c e l n o s z: 23 symbols.
  Any other letter, also q, v and x, is foreign: it ends the 3-gram and counts against the text.
  Upper case is found by lower-casing, so no case overrides.
- **N-grams**: dense 3-gram tables of interpolated absolute-discounting estimates over the
  letters of each text with everything else removed, so space-less text scores like spaced text.
- **Words**: lower case, with their Polish letters; every word seen 3+ times in 2+ works (or 10+
  times in one), no runs of one letter, no Roman numerals written mostly in upper case, and of
  the single letters only the words a i o u w z. The frequencies are an equal mixture of books,
  Tatoeba and news. Polish inflects a lot: 431,885 forms qualify, the 90,027 most frequent fit.
- **Spellings without Polish letters** (`zolty`, `dziekuje`), 0.2 times as frequent as the word,
  for text typed or deciphered without them: 9,926 of the words.
- **No English words**: 1,371 words that are 50 or more times as frequent in English Tatoeba
  sentences as in the Polish sources (`the`, `computer`) are left out. Words of both languages
  (`to`, `do`, `on`, `ten`, `film`) stay.
- **Parameters**: `lambda` -2.0, `max_word_chars` 16, `seg_min_letters` 6: English's.

## Model choices (dev split)

Every row: `build.py --set …`, then `gib-bench fit` in budget mode at `--fpr-scale` 1, measured on
corpus v1 dev against the same packs without pl. "Plain" is the recall of the
1,050 dev Polish positives that have a Polish letter, written without them; it isn't part of the
corpus. One dev sample is 0.07 points of recall, so differences under about 0.3 points are noise.

### Against en + es + fr + de

The alphabet of the 3-grams:

| alphabet | words | pl recall L/M/H | plain L/M/H | shared false positives L/M/H | own junk M/H | |
|---|---:|---|---|---|---|---|
| 26 symbols, Polish letters folded | 88,743 | 94.3 / 95.9 / 97.9 | 95.9 / 97.3 / 98.0 | +3 / +9 / +27 | 0.15% / 0.30% | |
| the same, `rank_offset` 1.38 | 88,743 | 94.3 / 95.8 / 97.7 | 95.9 / 97.2 / 97.9 | +4 / +8 / +22 | 0.12% / 0.27% | |
| 35 letters | 82,796 | 93.6 / 95.5 / 97.9 | 92.9 / 95.4 / 96.4 | +1 / -1 / +12 | 0.099% / 0.20% | gate fails: a French text is lost |
| 35 letters, `rank_offset` 1.5 | 82,796 | 93.8 / 95.8 / 98.1 | 92.9 / 95.2 / 96.2 | +2 / +5 / +18 | 0.099% / 0.20% | |
| 35 letters, `rank_offset` 1.4 | 82,796 | 93.5 / 95.4 / 97.4 | 92.8 / 94.7 / 95.7 | +2 / +8 / +21 | 0.099% / 0.20% | |
| 33 symbols (q, v and x as one), `rank_offset` 1.45 | 84,424 | 93.5 / 95.4 / 97.5 | 93.1 / 95.4 / 96.2 | +2 / +7 / +23 | 0.099% / 0.20% | |

Changes to the first row, one at a time:

| variant (`--set`) | pl recall L/M/H | plain L/M/H | shared false positives L/M/H | own junk M/H |
|---|---|---|---|---|
| `plain=0` | 93.5 / 95.2 / 98.0 | 65.6 / 71.2 / 82.8 | +3 / +8 / +17 | 0.15% / 0.35% |
| `plain=0.1` | 94.6 / 96.3 / 98.2 | 92.7 / 95.0 / 96.3 | +2 / +4 / +18 | 0.099% / 0.27% |
| `plain=0.3` (the first row) | 94.3 / 95.9 / 97.9 | 95.9 / 97.3 / 98.0 | +3 / +9 / +27 | 0.15% / 0.30% |
| `plain=0.6` | 94.0 / 95.3 / 97.7 | 96.1 / 97.9 / 98.4 | +3 / +9 / +21 | 0.12% / 0.32% |
| `plain=1` | 94.2 / 95.6 / 97.6 | 97.4 / 98.2 / 99.0 | +3 / +7 / +20 | 0.099% / 0.27% |
| `lambda=-1.75` | 94.1 / 95.9 / 97.6 | 95.8 / 97.2 / 98.1 | +2 / +6 / +25 | 0.12% / 0.30% |
| `lambda=-2.5` | 94.1 / 95.7 / 97.7 | 95.8 / 97.3 / 97.9 | +4 / +10 / +23 | 0.15% / 0.30% |
| `seg_min_letters=5` | 93.8 / 95.6 / 96.9 | 95.7 / 96.7 / 97.9 | +1 / +7 / +24 | 0.099% / 0.27% |
| `seg_min_letters=8` | 94.0 / 95.4 / 97.0 | 96.2 / 96.9 / 97.8 | +3 / +7 / +22 | 0.15% / 0.25% |
| `tatoeba=2` | 94.3 / 96.3 / 97.6 | 96.2 / 97.4 / 98.3 | +3 / +7 / +24 | 0.099% / 0.25% |
| `tatoeba=0.5` | 94.6 / 95.6 / 97.7 | 95.1 / 96.7 / 97.8 | +2 / +8 / +21 | 0.15% / 0.25% |
| `news=2` | 93.8 / 95.9 / 97.9 | 93.8 / 95.9 / 97.0 | +3 / +6 / +21 | 0.15% / 0.45% |
| `news=0` | 94.6 / 95.9 / 97.2 | 95.5 / 97.9 / 98.3 | +2 / +7 / +23 | 0.12% / 0.27% |
| `books=2` | 94.2 / 95.6 / 97.7 | 95.9 / 97.4 / 98.2 | +2 / +6 / +22 | 0.12% / 0.27% |
| `foreign=0` | 94.5 / 95.8 / 97.9 | 96.1 / 97.2 / 97.8 | +3 / +9 / +22 | 0.12% / 0.25% |
| `words=50000` | 94.0 / 95.5 / 97.5 | 94.0 / 95.4 / 97.4 | +2 / +7 / +20 | 0.099% / 0.25% |
| `max_word_chars=20` | 94.3 / 95.9 / 97.9 | 95.9 / 97.3 / 98.0 | +3 / +9 / +27 | 0.15% / 0.30% |

### Against en + es + fr + de + pt + nl

Portuguese and Dutch landed while this pack was made, and with Portuguese in the detector the
first row failed twice: 36 new false positives at High (35 allowed), and a Portuguese text with 36
random letters in front was lost, which `gib-bench gate` rejects. So the choice was made again:

| alphabet | `plain` | `rank_offset` | pl recall L/M/H | plain L/M/H | shared false positives L/M/H | own junk M/H | pt text |
|---|---:|---|---|---|---|---|---|
| 26 symbols | 0.3 | default (1.415) | 94.3 / 95.9 / 98.0 | 96.0 / 97.4 / 98.1 | +4 / +12 / +32 | 0.15% / 0.30% | lost |
| 26 symbols | 0.3 | 1.38 | 94.4 / 95.9 / 97.9 | 95.9 / 97.2 / 97.9 | +4 / +10 / +27 | 0.12% / 0.27% | lost |
| 26 symbols | 0.1 | 1.38 | 94.8 / 96.4 / 98.4 | 92.6 / 95.0 / 96.2 | +3 / +7 / +24 | 0.099% / 0.27% | lost |
| 35 letters | 0.3 | 1.5 | 93.8 / 95.8 / 98.3 | 92.9 / 95.2 / 96.2 | +3 / +11 / +26 | 0.099% / 0.22% | lost |
| 23 symbols (no q, v, x) | 0.3 | default (1.362) | 93.9 / 95.6 / 97.6 | 95.9 / 97.0 / 98.0 | +4 / +10 / +26 | 0.099% / 0.27% | kept |
| **23 symbols** | **0.2** | default | 94.6 / 96.1 / 98.1 | 94.5 / 97.0 / 97.9 | +4 / +9 / +30 | 0.12% / 0.27% | kept |
| 23 symbols | 0.1 | default | 94.9 / 96.2 / 98.0 | 93.0 / 95.5 / 97.0 | +3 / +9 / +30 | 0.12% / 0.27% | kept |
| 23 symbols | 0.3 | 1.4 | 94.2 / 95.7 / 97.8 | 95.8 / 97.1 / 98.0 | +4 / +10 / +28 | 0.099% / 0.25% | kept |

What decided it:

- **Folded letters.** Text without Polish letters gains 2 points at Medium over the 35-letter
  alphabet and the rest stays equal within noise. The smaller table leaves room for more words.
- **No q, v, x.** Polish has them only in names and loans, but their 2-grams from those made random
  letters look like Polish: in the pre-rank Polish came first on the 36 random letters and pushed
  Portuguese out of the candidates. Without them no text of another language is lost.
- **Spellings without Polish letters** are worth their room: without them, plain text is
  accepted at Medium in 71% of the cases, with them in 97%. 0.2 has nearly the plain recall of 0.3
  and the recall of 0.1.
- The rest is within noise. The news stay for their modern vocabulary (the test split has
  Wikipedia text, dev hasn't). Leaving out the English words changes nothing measurable here; it
  is a safeguard for words like `computer`, which every pack picks up from quotations.

## Numbers

Main at b12babd (en, es, fr, de, pt, nl), on a GitHub runner, 2026-12-24. The runner fetched every
source itself and built the same `model.bin`, `build.json` and `calibration.txt`, byte for byte, as
the machine the pack was made on (Python 3.14 and 3.13, other hash seeds). `fit`: 30 / 8 / 4 new
dev false positives at High / Medium / Low for a budget of 35.4 / 14.2 / 7.1.

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,669 positives) | Low 93.0%, Medium 94.6%, High 96.2%; sentences at Medium 97.0% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 44 → 48, Medium 122 → 131, High 265 → 295; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (4,022 negatives) | 0.12% (Low 0.050%, High 0.27%) | ≤ 1% | pass |
| 4. confusion, dev | pl positives accepted at High reported as pl: 99.2%; reported as pl: en 0.059%, es 0.14%, fr 0%, de 0.072%, pt 0.29%, nl 0.22%; none of them loses recall at any sensitivity (pt gains 3 texts at Low) | ≥ 90%; ≤ 3%; ≥ -0.2 points | pass |
| 5. latency, dev, four runs alternating with main | p50 1.6–2.0 µs, p99 14.1–16.3 µs (main: 1.4–1.8 / 13.7–14.5 µs), all LATENCY_OK | ≤ 3 µs, ≤ 30 µs | pass |
| 6. size | 408,291 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| pl recall (1,377 positives) | 94.6% | 96.1% | 98.1% |
| pl sentences (425) | 98.1% | 98.8% | 99.3% |
| the six other packs, on Polish | 1.5% | 2.1% | 2.7% |
| 5.0.7 / Ciphey's English checker (frozen baselines), sentences | 3.1% / 0.7% | 10.6% / 1.4% | 51.3% / 3.8% |

- By category (Low / Medium / High): caps 96.9 / 97.2 / 99.1%, nospace 98.2 / 98.5 / 98.5%, phrase
  95.5 / 97.3 / 99.1%, mixed 100%, paragraph 95.0% (19 of 20: the other is a table drawn with
  dashes), short 83.1 / 84.3 / 93.3%, word 70.0 / 82.0 / 92.0%.
- By length: 1–9 characters 74.0 / 81.3 / 93.2%, 10–19 97.0 / 97.3 / 97.7%, 20–49 99.1 / 99.5 /
  99.5%, 50–199 99.3 / 99.6 / 100%.
- Written without Polish letters: 94.5 / 97.0 / 97.9%.

### Test (corpus v1: 2026-12-24 18:26Z, `model.bin` sha256 `d9977c8d…9a21`, `calibration.txt` `9d4fc4be…25d4`)

| | Low | Medium | High |
|---|---|---|---|
| pl recall (1,669 positives) | 93.0% | 94.6% | 96.2% |
| pl sentences (574) | 96.3% | 97.0% | 97.2% |
| shared junk false positives (90,764 negatives), without → with pl | 109 → 120 | 181 → 195 | 331 → 365 |
| own junk FPR (4,878) | 0.14% | 0.23% | 0.27% |

- The test split was run twice. The first run (17:50Z) was of the 26-symbol model with `plain=0.3`,
  before Portuguese and Dutch landed: 92.5 / 94.3 / 96.0%, sentences 96.9 / 97.4 / 97.6%. The
  model was changed for the two dev failures above, not for anything in that run.
- pl positives accepted at High reported as pl: 98.4%; reported as pl: en 0.040%, es 0%, fr 0.24%, de
  0.24%, pt 0.18%, nl 0%. At Low / Medium / High, recall of pt changes by 0 / -0.1 / -0.1 points
  and of de by -0.1 / 0 / +0.1; fr gains 0.1 / 0.1 / 0.2, and en, es and nl stay the same.
- By category (Low / Medium / High): caps 94.0 / 94.7 / 96.2%, nospace 95.8 / 96.7 / 97.3%, phrase
  92.7 / 92.7 / 94.5%, mixed 95.0 / 97.5 / 97.5%, paragraph 100%, short 85.7 / 89.0 / 93.4%, word
  67.3 / 78.8 / 89.4%.

### Limits

- Very short texts are the weak spot, as in every pack: of the dev texts of 4 or 5 letters 40 /
  55 / 87% are accepted at Low / Medium / High. `kot`, `żółw`, `żaba` and `ja` alone are rejected at
  High; `tak`, `nie`, `dzięki` and `cześć` are accepted.
- é isn't a letter of today's Polish, so words in 19th-century spelling (`téj`, `całéj`) count as
  unknown. Whole sentences with them are accepted.
- Sentences made of rare words are rejected: `Zażółć gęślą jaźń` alone scores 0.30.
- The language of a short text can be wrong while the verdict is right: `telefon` is reported as
  German, the English `Go` as Polish.
- Languages without a pack yet: pl claims 1.1% of Italian and 1.0% of Turkish dev positives. Gate 4
  counts only packs on main; those packs win their text back in their PRs.

## Rebuild

```sh
python3 languages/pl/build.py --cache DIR --step fetch   # once: the sources (300 MB, 10 to 30 min)
python3 languages/pl/build.py --cache DIR                # model.bin, build.json (about 3 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang pl
cargo build --release -p gib-bench                       # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export, Wikimedia only its latest dumps, and Wolne Lektury
corrects its texts, so a later fetch gets other files than these and `model.bin` will differ;
`build.json` has the sha256 of the ones used.

# Russian (ru)

The Russian pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 32 symbols (33 KB) and 85,169 words in 15 frequency classes | 404,592 bytes |
| `calibration.txt` | n-gram gate and pre-gate, and per length bucket the classifier's weights, score anchors and n-gram gate (`gib-bench fit --lang ru`, budget mode, `--fpr-scale` 1) | 3,513 bytes |
| `build.py` | fetches the sources and builds `model.bin`, deterministically | |
| `build.json` | the build's inputs with sha256, options, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,105 bytes.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| [Russian Wikisource](https://ru.wikisource.org), works of the 39 authors in `AUTHORS` (`build.py`) | dump of 2026-12-01, `ruwikisource-20261201-pages-articles.xml.bz2`, `b002e8e5…3d82` | public domain: every author died before 1925, the last in 1921. Wikisource's own notes (CC BY-SA) are in templates and sections that the cleaning drops | with Gutenberg 54.4 M words |
| The same dump: the encyclopedias of Brockhaus and Efron (`ЭСБЕ/`, `МЭСБЕ/`) | as above | public domain in the USA: published 1890–1909 | 30.3 M words, for the letter model only |
| [Russian Wikinews](https://ru.wikinews.org), 8% of the articles, picked by the hash of the title | dump of 2026-12-01, `ruwikinews-20261201-pages-articles.xml.bz2`, `2807318f…da50` | CC BY 4.0, credited to ru.wikinews.org | 26.4 M words |
| [Global Voices](https://ru.globalvoices.org) in Russian, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/mono/ru.txt.gz`, Last-Modified 2020-11-13, 11,895,195 bytes, `18be22d3…17a5` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 3.1 M words |
| [Tatoeba](https://tatoeba.org) Russian sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export of 2026-12-19, `rus_sentences_detailed.tsv.bz2`, `1965eea0…03cd` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 5.9 M words |
| The corpus's 3 Russian Project Gutenberg train books (5316, 14741, 16527) | sha256 in `build.json` | public domain in the USA | all 3 |

Another 6.2 M words are in the spelling of before 1918 and counted apart ("Model"). No text
of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed word table
(28-bit fingerprints and frequency classes). The NOTICE section for Russian, to add at release:

> Russian (languages/ru): works in the public domain from Russian Wikisource
> (https://ru.wikisource.org), dump of 2026-12-01, by the authors listed in
> languages/ru/build.py, and the encyclopedias of Brockhaus and Efron (1890-1909); Project
> Gutenberg books (public domain in the USA), listed in languages/ru/build.json. Wikinews
> (https://ru.wikinews.org), dump of 2026-12-01: CC BY 4.0, by the Wikinews contributors. Global
> Voices (https://globalvoices.org) in Russian, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the
> Global Voices authors and translators. Tatoeba (https://tatoeba.org), Russian sentences, export
> of 2026-12-19: CC BY 2.0 FR, by the Tatoeba contributors.

Cleaning, before counting:

- **Only public-domain authors.** A Wikisource title has just the surname (`Старая башня
  (Толстой)`), and those are shared: Alexei N. Tolstoy died in 1945. So a page is used only if
  its header gives the full name of one of the 39 authors, and no translator. Pages without a
  name are left out. That dropped 8.5% of the works' text.
- **No evaluation text.** Every paragraph and sentence whose letters (ё as е) are those of a
  Russian dev or test text of corpus v1 (`packlib.heldout_keys`) is dropped: 1,284. A separate
  search of the training text for the first 40 letters of the 279 dev and test texts that have so
  many found three, all of them other sentences with the same start (`Вот почему так много
  студентов сегодня отсутствовало`), or a stock phrase inside a longer one.
- **Only Russian.** Paragraphs with fewer than half of their words in Russian letters, or with
  letters of other Cyrillic alphabets in more than one word of twenty, are dropped (1.0 M words).

## Model

- **Letters**: а to я, with ё as е. The letters dropped in 1918 count as the ones that replaced
  them: і and ѵ as и, ѣ as е, ѳ as ф. That makes 32 symbols. Letters of other Cyrillic alphabets
  (ї, ў, ј, қ) are foreign: they end the 3-gram and count against the text. Upper case is found by
  lower-casing, so no case overrides.
- **N-grams**: dense 3-gram tables of interpolated absolute-discounting estimates over the
  letters of each text with everything else removed, so space-less text scores like spaced text.
- **Words**: lower case; every word seen 3+ times in 2+ works, articles or blocks of sentences
  (or 12+ times in one), no runs of one letter, and of the single letters only the words а и в к с
  о у я. The frequencies are a mixture of Tatoeba (3 parts), Wikinews (2), books (1) and Global
  Voices (1). Russian inflects a lot: 561,451 forms qualify, the 82,169 most frequent fit.
- **ё as е**: a word with ё is listed with е too, because most people write it that way.
- **Old spelling**: the 3,000 most frequent words that only texts from before 1918 have (`онъ`,
  `всѣ`, `рѣку`).
- **Parameters**: `lambda` -2.0, `max_word_chars` 16 (English's), `seg_min_letters` 5.

## Model choices (dev split)

Every row: `build.py --opt …`, then `gib-bench fit` in budget mode at `--fpr-scale` 1, measured on
corpus v1 dev against main at 8007043 (en, es, fr, de, pt, nl, pl). "News" is the recall of 1,398 texts
cut from Wikinews articles outside the training sample (sentences, phrases, words, capitals
without spaces); it isn't part of the corpus. One dev text is 0.08 points of recall, so
differences under about 0.5 points are noise.

The first row has the 32 folded letters, Tatoeba 2 parts, Wikinews, books and Global Voices 1,
the encyclopedias 0.5, and 8,000 words in the old spelling.

| variant (`--opt`) | ru recall L/M/H | news L/M/H | shared false positives L/M/H | own junk M/H |
|---|---|---|---|---|
| start | 95.4 / 96.9 / 98.1 | 96.5 / 97.0 / 97.6 | +1 / +3 / +26 | 0.082% / 0.68% |
| `alphabet=modern` (old letters foreign) | 94.7 / 96.3 / 97.7 | 96.3 / 97.0 / 97.5 | +1 / +2 / +26 | 0.055% / 0.68% |
| `alphabet=full` (the same, ё apart) | 94.8 / 96.4 / 97.6 | 96.2 / 97.1 / 97.5 | +1 / +5 / +28 | 0.14% / 0.74% |
| `seg_min_letters=4` | 95.7 / 96.6 / 98.1 | 96.6 / 96.9 / 97.5 | +1 / +3 / +27 | 0.082% / 0.71% |
| `seg_min_letters=6` | 95.8 / 97.0 / 98.0 | 96.6 / 96.9 / 97.7 | +1 / +3 / +30 | 0.055% / 0.79% |
| `lambda=-1.5` | 95.9 / 96.6 / 98.2 | 96.7 / 97.1 / 97.7 | +3 / +8 / +31 | 0.22% / 0.82% |
| `lambda=-1.75` | 96.1 / 96.7 / 98.1 | 96.8 / 97.0 / 97.6 | +2 / +10 / +30 | 0.27% / 0.79% |
| `lambda=-2.5` | 95.4 / 97.0 / 98.2 | 96.1 / 96.8 / 97.4 | +1 / +3 / +31 | 0.082% / 0.82% |
| `max_word_chars=20` | 95.4 / 96.9 / 98.1 | 96.5 / 97.0 / 97.6 | +1 / +3 / +26 | 0.082% / 0.68% |
| `max_words=50000` | 93.2 / 95.8 / 97.5 | 95.0 / 96.4 / 97.3 | +1 / +8 / +30 | 0.22% / 0.79% |
| `max_old_words=0` | 95.4 / 96.5 / 97.8 | 96.9 / 97.2 / 98.0 | +1 / +1 / +30 | 0.027% / 0.79% |
| `max_old_words=3000` | 95.9 / 97.0 / 98.1 | 96.9 / 97.3 / 98.1 | +1 / +1 / +29 | 0.027% / 0.76% |
| `ngram_old=0` (no old spelling in the 3-grams) | 95.1 / 96.4 / 97.9 | 96.4 / 96.9 / 97.5 | +1 / +5 / +28 | 0.14% / 0.74% |
| `w_tatoeba=1` | 94.3 / 96.4 / 98.1 | 96.6 / 97.3 / 97.8 | +1 / +6 / +27 | 0.16% / 0.71% |
| `w_tatoeba=4` | 96.4 / 97.5 / 98.4 | 96.1 / 96.6 / 97.6 | +1 / +3 / +31 | 0.082% / 0.82% |
| `w_news=2` | 95.5 / 96.9 / 98.2 | 96.9 / 97.4 / 97.8 | +1 / +2 / +26 | 0.055% / 0.68% |
| `w_books=2` | 95.4 / 96.8 / 98.1 | 96.3 / 96.7 / 97.4 | +1 / +4 / +26 | 0.082% / 0.68% |
| `w_enc=0` | 96.2 / 97.2 / 98.4 | 96.6 / 97.0 / 98.0 | +1 / +2 / +29 | 0.055% / 0.76% |
| `w_gv=0` | 96.4 / 97.5 / 98.5 | 96.6 / 96.9 / 97.7 | +1 / +4 / +28 | 0.11% / 0.74% |
| `max_old_words=3000`, `w_enc=0` | 96.1 / 97.2 / 98.2 | 96.7 / 97.1 / 97.6 | +1 / +3 / +25 | 0.082% / 0.65% |
| … and `w_tatoeba=3` | 96.4 / 97.2 / 98.3 | 96.4 / 96.9 / 97.6 | +1 / +2 / +24 | 0.055% / 0.63% |
| **… and `w_tatoeba=3`, `w_news=2`** (shipped) | 96.2 / 97.4 / 98.4 | 97.0 / 97.6 / 98.1 | +1 / +3 / +25 | 0.082% / 0.65% |

- Most of it is noise. The size of the word list matters, and so do the kinds of text: Tatoeba
  alone helps the corpus and costs news, both together help both.
- Dev has texts in the old spelling (from Gutenberg 30774), so the old letters and words
  earn their place there; 3,000 words do as much as 8,000 and leave more room.
- With one Cyrillic pack nothing competes for the rank, so `rank_offset` is the default.

## Numbers

Main at 9a93f76 (en, es, fr, de, pt, nl, pl, tr), on a GitHub runner, 2026-12-25. The runner had
fetched every source itself, with the same sha256, and built the same `model.bin`, `build.json`
and `calibration.txt`, byte for byte, as the machine the pack was made on (another hash seed).

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,427 positives) | Low 93.3%, Medium 95.0%, High 95.9%; sentences at Medium 97.7% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 50 → 51, Medium 136 → 139, High 309 → 334; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (3,667 negatives) | 0.082% (Low 0.027%, High 0.65%) | ≤ 1% | pass |
| 4. confusion, dev | ru positives accepted at High reported as ru: 100%; no text of another language is reported as ru, and none is lost at any sensitivity | ≥ 90%; ≤ 3%; ≥ -0.2 points | pass |
| 5. latency, dev, four runs alternating with main on each of 6 runners | about 0.1 µs more than main at p50 and 0.3–1.2 µs at p99. LATENCY_OK in every run on 4 runners; on the two slowest, where main has 2.9 µs, 3.0 µs, just over or under the limit | ≤ 3 µs, ≤ 30 µs | at the limit on slow runners |
| 6. size | 408,105 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

Latency per runner, main → with ru:

| CPU | p50 | p99 |
|---|---|---|
| AMD EPYC 9V45 | 1.2 → 1.2–1.3 µs | 12.3–12.5 → 12.7–12.8 µs |
| AMD EPYC 9V74 | 2.3 → 2.4 µs | 17.2–17.7 → 18.0–18.2 µs |
| Xeon 8573C | 2.4–2.5 → 2.5 µs | 17.1–17.3 → 17.7–18.2 µs |
| AMD EPYC 7763 | 2.8 → 2.9 µs | 18.9–19.4 → 19.8–20.8 µs |
| Xeon 8573C, a slower one | 2.9 → 3.0 µs (2 of 4 checks fail) | 21.3–21.7 → 22.1–22.5 µs |
| Xeon 8370C | 2.9 → 3.0 µs (all 4 pass, one at its second try) | 22.0–22.4 → 22.7–23.4 µs |

The p50 grows because Cyrillic junk, which no pack looked at before, is scored now. A text in
Latin letters costs the same as without the pack.

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| ru recall (1,183 positives) | 96.2% | 97.4% | 98.4% |
| ru sentences (325) | 98.8% | 99.4% | 99.4% |
| 5.0.7 / Ciphey's English checker (frozen baselines), sentences | 0% / 0% | 0% / 0% | 0% / 0% |

- By category (Low / Medium / High): caps 96.3 / 98.1 / 99.3%, nospace 97.7 / 98.6 / 98.6%, phrase
  95.6 / 97.4 / 99.1%, mixed 97.5%, paragraph 100%, short 92.5 / 95.3 / 98.1%, word 88.6 / 88.6 /
  92.4%.
- By length: 1–9 characters 90.2 / 92.2 / 95.1%, 10–19 95.5 / 96.9 / 98.3%, 20–49 98.3 / 99.4 /
  99.6%, 50+ 100%.

### Test (corpus v1, run once: 2026-12-25 00:15Z, `model.bin` sha256 `e58bcb7d…a9b4`, `calibration.txt` `62d0bd6f…1860`)

| | Low | Medium | High |
|---|---|---|---|
| ru recall (1,427 positives) | 93.3% | 95.0% | 95.9% |
| ru sentences (476) | 96.6% | 97.7% | 97.9% |
| shared junk false positives (90,764 negatives), without → with ru | 124 → 129 | 203 → 213 | 367 → 392 |
| own junk FPR (4,419) | 0.18% | 0.29% | 0.61% |

- ru positives accepted at High reported as ru: 99.2%; the others are mostly in Latin letters
  (`«Take It Back» (с англ.`). No text of another language is reported as
  ru or lost.
- By category (Low / Medium / High): caps 95.4 / 96.3 / 97.2%, nospace 93.3 / 95.7 / 96.5%, phrase
  88.3 / 92.2 / 93.2%, mixed 100%, paragraph 100%, short 84.6 / 86.8 / 90.1%, word 82.2 / 84.1 /
  87.9%.
- Some of the misses aren't Russian: `ዙ — зай каэб зу`, `Йон Оге Тюллум (норв.`.

### Limits

- **Exactly 49 letters without a space are rejected**, whatever they say: 0 of 300 such Tatoeba
  sentences are accepted, and 300 of 300 at every other length from 44 to 54. The library doesn't
  split tokens over 48 characters into words (`MAX_TOKEN_CHARS` in `src/model.rs`), but the
  calibration bucket they fall in ends at 49 and expects the words. The Spanish pack rejects an
  unspaced sentence of 49 letters for the same reason. That is shared code, so it isn't changed
  here.
- Other Cyrillic languages have no pack, and part of their text passes as Russian: of 500 Tatoeba
  sentences each, at Low / Medium / High, Ukrainian 26 / 46 / 53%, Bulgarian 29 / 53 / 57%,
  Macedonian 24 / 44 / 52%, Serbian 24 / 42 / 50%, Belarusian 8 / 20 / 24%.
- Rare forms are rejected alone (`Прыгни!`) and in very short sentences (`Он - либертарианец.`),
  and so are some short words in the old spelling (`онъ`).
- Russian in Latin letters (`privet kak dela`) isn't Russian to this pack.

## Rebuild

```sh
python3 languages/ru/build.py --cache DIR --fetch    # once: the sources (3.3 GB of dumps are read, 0.5 GB kept; 40 to 60 min)
python3 languages/ru/build.py --cache DIR            # model.bin, build.json (10 to 30 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang ru
cargo build --release -p gib-bench                   # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export and Wikimedia only its latest dumps, so a later fetch
gets other files than these and `model.bin` will differ; `build.json` has the sha256 of the ones
used.

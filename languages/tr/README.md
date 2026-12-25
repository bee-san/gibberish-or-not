# Turkish (tr)

The Turkish pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | dense 3-gram letter model over 31 symbols (31 KB) and 85,817 words in 15 frequency classes | 404,576 bytes |
| `calibration.txt` | n-gram gate and pre-gate, and per length bucket the classifier's weights, score anchors and n-gram gate (`gib-bench fit --lang tr`, budget mode, `--fpr-scale` 1) | 3,688 bytes |
| `build.py` | builds `model.bin` from the downloaded sources, deterministically | |
| `build.json` | the build's inputs with sha256, options, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,264 bytes.

## Sources (train split only)

| source | version, sha256 | licence | used |
|---|---|---|---|
| Voice of America's Turkish service (voaturkce.com and amerikaninsesi.com), from [Multilingual Open Text](https://github.com/bltlab/mot) v1.11 (C. Palen-Michel, J. Kim, C. Lignos, 2022, *Multilingual Open Text Release 1: Public Domain News in 44 Languages*, LREC 2022) | `tur_amerikaninsesi.tgz` `0ff9502b…1c68`, `tur_voaturkce.tgz` `58338f47…7b62` | texts public domain, collection CC BY 4.0 | titles and paragraphs of the articles detected as Turkish: 33.7 M words |
| [Tatoeba](https://tatoeba.org) Turkish sentences, the contributors `packlib.tatoeba_split` puts in train | weekly export of 2026-12-19, `tur_sentences_detailed.tsv.bz2`, `d5d26ee5…8d12` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 2.8 M words |
| [Common Voice](https://commonvoice.mozilla.org), the Turkish sentences of its Sentence Collector | `server/data/tr/sentence-collector.txt` at commit `a6851911`, `28e2d095…8ece` | CC0 | with MASSIVE, 0.29 M words |
| [MASSIVE](https://github.com/alexa/massive) 1.1 (Amazon), the Turkish utterances | `amazon-massive-dataset-1.1.tar.gz`, `4cba5faa…1577` | CC BY 4.0 | see above |
| [Global Voices](https://tr.globalvoices.org) in Turkish, as monolingual text from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `tr.txt.gz`, `364125f7…75fa` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 0.11 M words |
| Tatoeba English sentences, train contributors | the same export, `eng_sentences_detailed.tsv.bz2`, `78882e13…fc62` | CC BY 2.0 FR, as above | only to find English words in the Turkish sources; not counted |

The URLs and full sha256 are in `build.py`. There are no Turkish Gutenberg books in the corpus.

No text of the sources is shipped: `model.bin` holds letter 3-gram probabilities and a hashed
word table (28-bit fingerprints and frequency classes). The NOTICE section for Turkish, to add
at release:

> Turkish (languages/tr): Voice of America's Turkish service (public domain), from Multilingual
> Open Text v1.11 (https://github.com/bltlab/mot), CC BY 4.0, by C. Palen-Michel, J. Kim and C.
> Lignos. Tatoeba (https://tatoeba.org), Turkish and English sentences, export of 2026-12-19:
> CC BY 2.0 FR, by the Tatoeba contributors. MASSIVE 1.1 (https://github.com/alexa/massive),
> CC BY 4.0, Copyright Amazon.com Inc. or its affiliates. Global Voices
> (https://globalvoices.org) in Turkish, via OPUS GlobalVoices v2018q4: CC BY 3.0, by the Global
> Voices authors and translators. Common Voice (https://commonvoice.mozilla.org), sentences: CC0.

Cleaning, before counting:

- **No evaluation text.** Every text or sentence whose letters are those of a Turkish dev or test
  text of corpus v1 (`packlib.heldout_keys`) is dropped, however its i's are written: 625
  sentences. `build.py --audit` then looks for the first 40 letters of the 266 dev and test texts
  that have so many, anywhere in the training text, and finds none.
- **Only Turkish.** Texts of 6 or more words with more common English than common Turkish words are
  dropped (2,550).
- Every text is counted once.

In all, 238 million letters and 36.9 million words were counted.

## Model

Turkish is often written without its own letters. Most software makes `I` out of `i`, though in
Turkish that is the capital of `ı`, and text typed on another keyboard or deciphered with a-z has
`cocuk` for `çocuk`. So:

- **Words** are listed and looked up without Turkish letters. The case overrides map ç ğ ı ö ş ü
  and their capitals to c g i o s u, and â and î to a and i, so all spellings of a word share one
  entry and cost no room.
- **Letters**: 31 symbols. ç ğ ö ş ü stay apart from their base letters, so Turkish spelling still
  counts as evidence; i and ı share a symbol. A quarter of the 3-gram counts is the same text
  without Turkish letters.
- **q, w and x** aren't Turkish letters but have symbols, because names in the news have them.
- **Word list**: every word seen 3+ times in 2+ blocks of a source (or 10+ times in one), no runs
  of one letter, no Roman numerals written mostly in upper case, and of the single letters only the
  word `o` and the suffixes that stand alone after an apostrophe (`Ankara'ya`). Tatoeba counts
  twice as much as the news, the other two half as much. 211,426 words qualify, the 85,817 most
  frequent fit.
- **No English words**: words 50 or more times as frequent in English Tatoeba sentences as in the
  Turkish sources (`the`, `of`, `computer`) are left out.
- **Parameters**: `lambda` -2.0, `max_word_chars` 16, `seg_min_letters` 5, `rank_offset` 1.4.

## Model choices (dev split)

Each row changes one thing: `build.py --opt …`, then `gib-bench fit`, on main at b9d2e2c (en, es, fr,
de, pt, nl, pl). All but the first row are against the `english=0` row. "Plain" is the recall of the dev Turkish positives that have a Turkish letter, written
without them; it isn't part of the corpus. One dev sample is 0.1 points of recall, so differences
under about 0.4 points are noise.

| variant | words | tr recall L/M/H | plain L/M/H | shared false positives L/M/H | own junk M | Italian recall L/M/H, change |
|---|---:|---|---|---|---:|---|
| **the pack** | 85,817 | 96.2 / 97.8 / 98.9 | 95.8 / 97.4 / 98.5 | +2 / +7 / +17 | 0.34% | -0.4 / -0.2 / 0.0 |
| `english=0` | 85,817 | 96.2 / 97.7 / 98.7 | 96.0 / 97.4 / 98.5 | +2 / +7 / +17 | 0.34% | -0.4 / -0.1 / 0.0 |
| `alphabet=full words=std` | 85,140 | 93.1 / 95.9 / 97.3 | 92.4 / 94.3 / 96.6 | +3 / +4 / +15 | 0.25% | -0.2 / -0.2 / -0.2 |
| `words=dot` | 85,832 | 95.4 / 97.2 / 98.9 | 94.7 / 95.7 / 97.9 | +2 / +6 / +15 | 0.31% | -0.4 / -0.4 / -0.2 |
| `alphabet=ascii rank_offset=1.35` | 88,688 | 96.2 / 97.4 / 98.9 | 96.8 / 97.9 / 99.0 | +3 / +10 / +20 | 0.44% | -0.2 / 0.0 / +0.1 |
| `foreign=qwx` | 87,664 | 96.7 / 97.9 / 98.8 | 96.2 / 97.4 / 98.5 | +2 / +7 / +15 | 0.34% | -0.4 / -0.1 / 0.0 |
| `ascii_ngrams=0` | 85,817 | 96.3 / 97.8 / 98.6 | 95.2 / 96.1 / 97.4 | +3 / +7 / +17 | 0.31% | -0.3 / -0.3 / +0.1 |
| `ascii_ngrams=0.5` | 85,817 | 95.8 / 97.5 / 98.6 | 96.5 / 97.7 / 98.6 | +2 / +8 / +15 | 0.38% | -0.3 / -0.1 / +0.1 |
| `rank_offset=0` (the default, 1.49) | 85,817 | 96.0 / 97.9 / 98.9 | 96.1 / 97.9 / 98.9 | +1 / +7 / +15 | 0.31% | -2.3 / -2.1 / -1.9 |
| `rank_offset=1.45` | 85,817 | 96.4 / 97.6 / 98.7 | 96.1 / 97.5 / 98.5 | +2 / +8 / +13 | 0.34% | -1.0 / -0.9 / -0.6 |
| `rank_offset=1.35` | 85,817 | 96.4 / 97.7 / 98.9 | 96.5 / 97.7 / 98.4 | +3 / +10 / +15 | 0.41% | -0.1 / 0.0 / +0.2 |
| `w_news=0 w_web=0 w_speech=0` | 85,817 | 96.4 / 98.2 / 99.3 | 96.8 / 98.1 / 98.6 | +1 / +7 / +15 | 0.31% | -0.4 / -0.3 / -0.1 |
| `w_tatoeba=1` | 85,817 | 96.4 / 97.8 / 98.8 | 96.0 / 97.2 / 98.4 | +2 / +7 / +13 | 0.34% | -0.3 / -0.3 / 0.0 |
| `w_tatoeba=4` | 85,817 | 95.6 / 97.6 / 99.1 | 96.0 / 97.6 / 98.6 | +1 / +10 / +19 | 0.41% | -0.2 / -0.1 / 0.0 |
| `w_speech=0` | 85,817 | 96.0 / 97.6 / 99.0 | 96.0 / 97.6 / 98.4 | +2 / +7 / +17 | 0.38% | -0.3 / -0.3 / +0.1 |
| `max_words=50000` | 50,000 | 94.0 / 96.4 / 98.2 | 94.2 / 97.1 / 98.5 | +2 / +4 / +14 | 0.28% | -0.4 / -0.4 / -0.2 |
| `seg_min_letters=6` | 85,817 | 96.0 / 97.3 / 98.6 | 96.0 / 97.6 / 98.5 | +2 / +7 / +15 | 0.31% | -0.4 / -0.1 / 0.0 |
| `seg_min_letters=8` | 85,817 | 95.4 / 97.3 / 98.6 | 95.5 / 97.1 / 98.5 | +1 / +6 / +19 | 0.34% | -0.4 / -0.1 / +0.1 |
| `lambda=-1.75` | 85,817 | 95.8 / 97.7 / 98.7 | 95.8 / 97.7 / 98.5 | +2 / +7 / +17 | 0.34% | -0.4 / -0.3 / +0.1 |
| `lambda=-2.5` | 85,817 | 96.3 / 97.7 / 98.6 | 96.1 / 97.5 / 98.4 | +3 / +7 / +16 | 0.34% | -0.4 / -0.2 / -0.1 |

What decided it:

- **One entry per word, whatever the spelling** (`words=ascii`). With Turkish case rules only, a
  word in capitals or without Turkish letters needs entries of its own, and recall drops by 1 to
  3 points.
- **`rank_offset` 1.4.** With the default, Turkish comes first on some Italian text, rejects it and
  so ends the scoring: Italian, which has no pack on main yet, would lose 2 points. The default also
  costs one German text.
- **q, w and x.** Dev shows no difference. Of 123 news sentences with such a letter, written
  without spaces, 94.3% are accepted at Medium with the symbols and 90.2% without. These sentences
  are from the training sources, so they only serve to compare the two.
- **The news stay.** Tatoeba alone scores best on dev, but dev is all Tatoeba. The test split and
  real text aren't.
- The English filter changes nothing measurable. It is a safeguard for words like `computer`.

### Thresholds of long texts

Dev has one Turkish positive of 100 or more characters. `gib-bench fit` used to put the threshold of
those buckets at the logit of that one text, and the pack then rejected three of four such texts.
The pack needs the version of `fit` that takes the thresholds of a bucket with fewer than 20 dev
positives from its weight group (`threshold_positives` in `bench/src/fit.rs`, in the pull request
before this pack's). The same model with both versions, on the introductions of 246 random Turkish
Wikipedia articles that aren't in the corpus (evaluation only, not committed), at Low / Medium / High:

| | before | with it |
|---|---|---|
| paragraphs of 100–199 characters (63) | 23.8 / 23.8 / 23.8% | 100 / 100 / 100% |
| paragraphs of 200+ characters (159) | 90.6 / 93.1 / 93.1% | 98.1 / 98.1 / 98.1% |
| first sentences (246) | 61.8 / 61.8 / 61.8% | 92.7 / 92.7 / 92.7% |

## Numbers

Main at b9d2e2c (en, es, fr, de, pt, nl, pl) plus the change to `fit`, on a GitHub runner,
2026-12-24. The runner fetched every source itself and built the same `model.bin`, `build.json` and
`calibration.txt`, byte for byte, as the machine the pack was made on (Python 3.14 and 3.13, other hash seeds).
`fit`: 30 / 10 / 3 new dev false positives at High / Medium / Low for a budget of 35.4 / 14.2 / 7.1.
The gate 2 row below is lower because the detector as a whole rejects some junk that it accepted before.

### Gates

| gate | measured | needed | |
|---|---|---|---|
| 1. recall, test (1,389 positives) | Low 94.0%, Medium 95.2%, High 97.1%; sentences at Medium 97.3% | 80 / 90 / 92%; 95% | pass |
| 2. shared junk false positives, dev (70,882 negatives) | Low 48 → 50, Medium 129 → 136, High 292 → 309; `gib-bench gate` GATE_OK | at most +7 / +14 / +35 | pass |
| 3. own junk FPR at Medium, dev (3,196 negatives) | 0.34% (Low 0.094%, High 0.78%) | ≤ 1% | pass |
| 4. confusion, dev | tr positives accepted at High reported as tr: 98.6%; reported as tr: en 0.089%, es 0%, fr 0%, de 0.072%, pt 0.15%, nl 0.36%, pl 0.22%; none of them loses recall at any sensitivity | ≥ 90%; ≤ 3%; ≥ -0.2 points | pass |
| 5. latency, dev, four runs alternating with main | p50 2.4 µs, p99 18.9–20.5 µs (main: 2.2–2.3 / 17.5–19.3 µs), all LATENCY_OK; host load 1.4 | ≤ 3 µs, ≤ 30 µs | pass |
| 6. size | 408,264 bytes; the WASM build and its budget are checked by CI | ≤ 409,600 bytes; ≤ 5.5 MB | pass |

### Dev (corpus v1)

| | Low | Medium | High |
|---|---|---|---|
| tr recall (1,051 positives) | 96.2% | 97.8% | 98.9% |
| tr sentences (300) | 99.0% | 99.3% | 100% |
| the seven other packs, on Turkish | 4.8% | 8.1% | 12.0% |
| 5.0.7 / Ciphey's English checker (frozen baselines), sentences | 9.3% / 0.3% | 25.7% / 0.3% | 85.3% / 0.7% |

- By category (Low / Medium / High): caps 96.3 / 97.7 / 99.1%, nospace 96.9 / 99.0 / 99.0%, phrase
  96.2 / 99.1 / 99.1%, mixed 95.0 / 97.5 / 97.5%, short 91.6 / 95.2 / 97.6%, word 90.7 / 92.6 /
  96.3%. There are no Turkish paragraphs.
- By length: 1–9 characters 89.1 / 91.3 / 95.1%, 10–19 94.4 / 99.2 / 99.6%, 20–49 99.2 / 99.2 /
  99.8%, 50–199 97.9 / 98.9 / 98.9%.
- Written without Turkish letters: 95.8 / 97.4 / 98.5%.

### Test (corpus v1, run once: 2026-12-24 23:10Z, `model.bin` sha256 `c5c2c9f8…c43d`, `calibration.txt` `18a12792…52df`)

| | Low | Medium | High |
|---|---|---|---|
| tr recall (1,389 positives) | 94.0% | 95.2% | 97.1% |
| tr sentences (450) | 97.1% | 97.3% | 98.4% |
| shared junk false positives (90,764 negatives), without → with tr | 119 → 124 | 192 → 203 | 352 → 367 |
| own junk FPR (4,038) | 0.17% | 0.17% | 0.35% |

- tr positives accepted at High reported as tr: 97.9%; reported as tr: en 0.040%, es 0%, fr 0.18%, de
  0.12%, pt 0.30%, nl 0.060%, pl 0.12%. At Low / Medium / High, recall of fr changes by 0 / -0.1 /
  -0.2 points and of de by -0.1 / 0 / 0; en and es stay the same, and pt, nl and pl gain up to 0.1.
- By category (Low / Medium / High): caps 95.7 / 96.9 / 98.2%, nospace 94.1 / 95.8 / 97.2%, phrase
  93.8 / 94.8 / 99.0%, mixed 95.0 / 95.0 / 97.5%, short 86.4 / 90.1 / 93.8%, word 81.5 / 84.3 / 88.9%.

### Limits

- Some short words are rejected or need a lenient setting: `ev` and `kar` alone are rejected at High,
  `şifre` is accepted only at High. `evet`, `hayır`, `selam` and `kedi` are accepted at Low.
- Long sentences full of foreign names, Latin species names or phonetic spelling can be rejected
  (`Haşhaş (Papaver somniferum), gelincikgiller familyasından …`). They are most of the 7% of
  Wikipedia sentences above that fail. Without spaces, 83.7% of the same sentences are accepted at
  Medium.
- Space-less text of exactly 49 letters is rejected at every sensitivity: the library doesn't split
  tokens of more than 48 letters into words, and up to 49 characters the classifier needs the words.
- The reported language of a short text can be wrong: `su` is reported as Spanish.

## Rebuild

```sh
python3 languages/tr/build.py --cache DIR --fetch   # once: the sources (550 MB)
python3 languages/tr/build.py --cache DIR           # model.bin, build.json (about 5 min)
python3 languages/tr/build.py --cache DIR --audit   # optional: no evaluation text (about 5 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang tr
cargo build --release -p gib-bench                  # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Tatoeba keeps only its latest weekly export, so a later fetch gets other files than these and stops
at the sha256 check.

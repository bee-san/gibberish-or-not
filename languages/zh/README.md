# Chinese (zh)

The Chinese pack of gibberish-or-not 6.x, built under `docs/languages.md`. It reads Simplified and
Traditional Chinese.

| file | what | size |
|---|---|---:|
| `model.bin` | hashed character n-grams (1 to 3 characters), 24,000 words, and the Traditional characters it reads as Simplified | 394,488 bytes |
| `calibration.txt` | written by `gib-bench fit --lang zh --spend-rest` (budget mode) | 3,682 bytes |
| `build.py` | builds `model.bin` from the data cache, deterministically | |
| `build.json` | the inputs with sha256, options, counts, model size and sha256 | |
| `fit.tsv` | more examples for the classifier's weights, written by `build.py --fit-set`; not in the crate | 2.0 MB |

Budget: 409,600 bytes for `model.bin` and `calibration.txt` together; they take 398,170.

## Sources (train split only)

sha256 of every file in `build.json`.

| source | version | licence | Han characters |
|---|---|---|---:|
| [Tatoeba](https://tatoeba.org) Mandarin sentences by contributors in the train split | weekly export, fetched 2026-12-24, `7e80ae81…3d4b` | CC BY 2.0 FR, by the Tatoeba contributors; each sentence's author is on `https://tatoeba.org/en/sentences/show/<id>` | 0.4 M |
| [Common Voice](https://github.com/common-voice/common-voice)'s sentences for zh-CN and zh-TW, without those from Wikipedia | commit `913cb7a6` | CC0 | 3.1 M with the next three |
| [MASSIVE](https://github.com/alexa/massive) 1.1, zh-CN and zh-TW (FitzGerald et al., 2022) | `amazon-massive-dataset-1.1.tar.gz` | CC BY 4.0, Amazon | |
| [KdConv](https://github.com/thu-coai/KdConv) (Zhou et al., 2020), train split | commit `653db764` | Apache-2.0 | |
| [CrossWOZ](https://github.com/thu-coai/CrossWOZ) (Zhu et al., 2020), train split | commit `df82c9fd` | Apache-2.0 | |
| [Global Voices](https://globalvoices.org) in Simplified and Traditional Chinese, from [OPUS](https://opus.nlpl.eu) GlobalVoices v2018q4 (J. Tiedemann, 2012, *Parallel Data, Tools and Interfaces in OPUS*, LREC 2012) | `zhs.txt.gz` `dca60e8f…6e8a`, `zht.txt.gz` `e97e8d01…f2fa` | CC BY 3.0, by the Global Voices authors and translators (https://globalvoices.org/about/global-voices-attribution-policy/) | 9.6 M |
| [Chinese Wikinews](https://zh.wikinews.org) articles, without its lists of newspaper headlines | dump of 2026-12-01, `70ce7a0b…ba59` | CC BY, by the Wikinews contributors | 4.5 M |
| Chinese [Project Gutenberg](https://www.gutenberg.org) books, at most 1.5 M characters of each | the `Text`s in Chinese of `pg_catalog.csv` (`585d9527…2841`) that aren't in the corpus | public domain in the USA | 39.1 M |

Tools: the dictionary of [jieba](https://github.com/fxsjy/jieba) 0.42.1 (MIT) to split the texts into
words, and `TSCharacters.txt` of [OpenCC](https://github.com/BYVoid/OpenCC) 1.4.2 (Apache-2.0) for
Traditional to Simplified.

`model.bin` ships n-gram scores, hashed words and OpenCC's character pairs, but no text. `fit.tsv` has
sentences and paragraphs from Tatoeba, Global Voices, Wikinews and the corpus's Gutenberg train
books, under the licences above; the `source` column says which. The NOTICE section for Chinese,
to add at release:

> Chinese (languages/zh): Tatoeba (https://tatoeba.org), Mandarin sentences: CC BY 2.0 FR, by the
> Tatoeba contributors. Global Voices (https://globalvoices.org) in Chinese, via OPUS GlobalVoices
> v2018q4: CC BY 3.0, by the Global Voices authors and translators. Chinese Wikinews
> (https://zh.wikinews.org), dump of 2026-12-01: CC BY, by its contributors. MASSIVE 1.1
> (https://github.com/alexa/massive): CC BY 4.0, Amazon. KdConv and CrossWOZ
> (https://github.com/thu-coai): Apache-2.0. Common Voice sentences: CC0. Project Gutenberg books
> (public domain in the USA; the numbers are in languages/zh/build.json). Word segmentation with
> the dictionary of jieba (MIT); Traditional to Simplified characters from OpenCC (Apache-2.0).

**No evaluation text.** A sentence is left out of the counts if its letters, in Simplified
characters, are those of a corpus text (train split included) or of `fit.tsv`, from 8 letters on. Five books that
share sentences with a dev or test book are left out whole. Wikipedia is a test source, so it isn't
used at all.

## Model

- **Characters**: Traditional ones are read as Simplified (the `FOLD` section), in the counts and by
  the library, so both scripts share every n-gram and word. `學校` and `学校` get the same score.
- **N-gram values** say how much likelier a character is after the ones before it than anywhere (its
  log10 P minus 1.15 times the character's own), not log10 P. Rare characters then don't count
  against a text.
- **Which n-grams**: the 131,072 slots for pairs and 4,096 for triples go to those that say most over
  the training text compared with the shorter context, not to the most frequent.
- **Words**: 24,000 of 2 to 4 characters, picked the same way.
- **Direction**: the shared features `forward` and `leading_mark` (docs/design.md) compare the text
  with itself read backwards.
- **Weights** are fitted on the train split and `fit.tsv`. The corpus has 466 Chinese train
  positives, too few for four length groups; `fit.tsv` adds 3,509, 800 of them paragraphs, half
  with Latin names in them. The thresholds come from the dev split alone.

## Model choices (dev split)

Recall at Low / Medium / High. "Dev2" is the mean recall, over the three sensitivities, of 3,000
other sentences from the dev sources (half Tatoeba, half books), and phrases cut from them, at fixed false-positive rates; it is
less noisy than the corpus, where one text is 0.2 points. New false positives are of 70,882.

| change | without phrases | phrases | new false positives | dev2 |
|---|---|---|---|---:|
| 4,096 slots for characters, 24,000 words, `rank_offset` 4.5 | 83.4 / 89.7 / 95.2 | 58.6 / 66.2 / 76.6 | 4 / 10 / 29 | 79.8 |
| `beta` 1.15, `rank_offset` 5.5 | 83.8 / 89.5 / 94.9 | 56.6 / 72.4 / 82.1 | 4 / 10 / 30 | 80.2 |
| the same, `discount` 1.5 | 83.8 / 89.5 / 94.9 | 56.6 / 73.8 / 82.8 | 4 / 11 / 28 | 80.1 |
| 32,768 slots for triples, 9,000 words | 84.4 / 89.7 / 94.1 | 60.7 / 71.7 / 81.4 | 5 / 9 / 28 | 79.4 |
| **`beta` 1.15, `rank_offset` 5.5, Tatoeba counts 8 times, dialogues twice** (with the final `fit.tsv`) | 84.4 / 90.3 / 94.9 | 60.0 / 71.0 / 84.1 | 4 / 8 / 30 | 79.9 |

Two smaller runs, against a base of 81.1 / 89.9 / 94.7 without phrases (dev2 79.2): 65,536 slots for
pairs give 74.5 / 85.7 / 92.4 (dev2 76.1), and no words 77.1 / 84.2 / 93.7 (dev2 78.2). So the pairs matter most, and they
get the space.

`fit --spend-rest` takes dev from 84.6 / 90.1 / 94.7 to 84.6 / 91.8 / 94.9 without phrases, with the
same 4 / 9 / 27 new false positives.

## Numbers

Measured on 2026-12-25 with the eleven packs on main (en, es, fr, de, it, pt, nl, pl, tr, ru, ko;
5c118a1); the test figures are from before Korean landed. Refitting with Korean gives the same
`calibration.txt`, so the model tested is the one here. `build.py` ran twice from the sources with other
hash seeds and gave the same `model.bin` and `build.json`.

| gate | measured | needed | |
|---|---|---|---|
| 1. recall without phrases, test (597) | Low 83.1%, Medium 89.4%, High 94.5% | 80 / 88 / 92% (Medium is 90% for other languages) | passes its own floor |
| 1. sentences at Medium, test (550) | 88.5% | 85% (95% for other languages) | passes its own floor |
| 1. modern sentences at Medium, dev (the 300 from Tatoeba) | 97.3% | 95% | passes |
| 1. phrases at High, test (148) | 76.4% | 60% | passes |
| 2. shared junk false positives, dev (70,882 negatives) | Low 56 → 60, Medium 154 → 163, High 383 → 410 | at most +7 / +14 / +35 | passes |
| 3. own junk at Medium, dev (2,608 negatives) | 0.38% | ≤ 1% | passes |
| 4. confusion, dev | all accepted Chinese reported as it; no other language with a pack reported as Chinese; no other language's recall changes | ≥ 90%; ≤ 3%; ≥ -0.2 points | passes |
| 5. latency, against main on the same runner | within the budget on 6 of 6 runners: p50 1.7 to 2.9 µs, at most 0.6 µs more than main; p99 12.5 to 19.7 µs | ≤ 3 µs, ≤ 30 µs | passes |
| 6. size | 398,170 bytes | ≤ 409,600 bytes | passes |

Gate 5, six GitHub runners, `gib-bench latency --check` four times on each, alternating with main
(5c118a1):

| CPU | main p50 / p99 (µs) | with Chinese p50 / p99 (µs) |
|---|---|---|
| Xeon 6973P-C | 1.4 / 12.5–12.7 | 1.7–2.0 / 12.5–12.7 |
| Xeon 6975P-C | 2.0 / 13.5–13.6 | 2.1 / 13.4–13.5 |
| Xeon 6975P-C | 2.0–2.1 / 14.1–14.5 | 2.2 / 14.1–14.4 |
| EPYC 9V74 | 2.2–2.3 / 16.9–18.1 | 2.4–2.5 / 17.0–18.3 |
| EPYC 7763 | 2.6–2.7 / 18.1–18.8 | 2.8–2.9 / 17.9–19.2 |
| EPYC 7763 | 2.6–2.7 / 17.4–19.1 | 2.8–2.9 / 17.8–19.7 |

On dev: 84.6 / 91.8 / 94.9% without phrases, sentences 83.1 / 91.1 / 94.4%, phrases 57.9 / 73.1 /
84.8%.

**The test split was run twice**, both times with this `model.bin`. The first run (82.2 / 87.8 / 94.0%
without phrases) was before `--spend-rest` existed on this branch. It was then adopted for its dev
recall (below); nothing was chosen by the test numbers. Own junk at Medium is 1.34% on test; gate 3
is measured on dev.

### Why Chinese has its own floors in gate 1

**They were set after the test result.** On test the pack got 89.4% at Medium and 88.5% of the sentences,
under the 90% and 95% that the other languages need. gib-lead then set 88% and 85% for Chinese, and added
a floor of 95% for modern sentences on dev, so that the exception covers classical text only
(docs/languages.md, gate 1). The model wasn't changed after that and the test split wasn't run again.

The reason is classical Chinese. 125 of the 427 dev sentences are from old books. At Medium, without
phrases, the pack accepts 78.8% of the book texts against 97.6% of the Tatoeba ones (sentences alone:
76.0% and 97.3%), and only 19 of the 43 book texts with 10 to 19 characters. Classical sentences are
short, use rare characters and few set words, so reversed everyday Chinese often looks as good.

A bigger model doesn't get there either. The full counts, without any size limit, with the same
features and the same false-positive rates, accept 97.3% of the Tatoeba and 81.1% of the book
sentences of dev2 at Medium: about 93% on dev's mix, under the 95% the other languages need.

### Longer texts

The corpus has few long Chinese texts, so this used 495 introductions of random Chinese Wikipedia articles
(evaluation only), as they are and reversed:

| characters | texts | accepted, Low / Medium / High | reversed, accepted |
|---|---:|---|---:|
| under 50 | 64 | 62 / 70 / 75% | 0 |
| 50 to 99 | 170 | 77 / 94 / 94% | 1 at Medium and High |
| 100 to 199 | 165 | 94 / 95 / 95% | 0 |
| 200 and more | 96 | 98 / 98 / 98% | 0 |

25 of the 36 rejected at High are about a species or genus and give its Latin name.

### Limits

- Very short texts: `谢谢`, `哈哈` and `是的` alone are rejected at every level, and `你好` is accepted
  only at High.
- Classical Chinese (above): at Medium one text in five from old books is rejected, mostly short ones.
  `天下大勢，分久必合，合久必分。` is accepted only at High.
- Short sentences with a Latin name in them, such as `他是 Taro 的弟弟。` and
  `他的iPhone坏了，要去修理。`, are rejected.
- Everyday characters in random order pass too often while the text is short. Of 20,000 random strings
  made of the characters of the ten sentences in `tests/lang_zh.rs`, Medium accepts 8.6% with 2 to 4
  characters, 23.8% with 5 to 9, and under 0.1% with 10 to 30. Characters drawn from all of CJK Unified
  Ideographs, Extension A or Extension B are accepted at most 2 times in 5,000 at every level.
- Short words that Chinese and Japanese write alike go to either language: `大丈夫`, `日本` and `時間`
  are reported as Chinese, `東京` and `中国` as Japanese, and `Detector::word_language` says Japanese
  for `学校`. Of the Japanese dev texts accepted at High, 3 of 576 are reported as Chinese.

## Rebuild

```sh
python3 languages/zh/build.py --fetch --cache DIR   # once: the sources
python3 languages/zh/build.py --cache DIR           # model.bin, build.json (about 15 min)
cargo build --release -p gib-bench
cargo run --release -p gib-bench -- fit --lang zh --spend-rest
cargo build --release -p gib-bench                  # embed the new calibration
cargo run --release -p gib-bench -- --corpus v1 --split dev
```

Needs Python 3.10 or newer. Tatoeba keeps only its latest weekly export, so a later `--fetch` gets
other sentences than these and `model.bin` will differ; `build.json` has the sha256 of the ones used.

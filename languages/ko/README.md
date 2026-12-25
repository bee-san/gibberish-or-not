# Korean (ko)

The Korean pack of gibberish-or-not 6.x, built under `docs/languages.md`.

| file | what | size |
|---|---|---:|
| `model.bin` | hashed 2-gram model over Hangul syllables, 75,616 words in frequency classes, and the particles that may follow a word | 405,360 bytes |
| `calibration.txt` | gates, weights and thresholds per length (`gib-bench fit --lang ko --spend-rest`) | 3,611 bytes |
| `fit.tsv` | 2,442 more examples for the classifier's weights; not in the crate | 300,250 bytes |
| `build.py` | builds `model.bin` and `fit.tsv` from the downloaded sources, deterministically | |
| `build.json` | the inputs with sha256, options, counts, model size and sha256 | |

Budget: 400 KB (409,600 bytes) for `model.bin` + `calibration.txt`; used 408,971.

## Sources (train split only)

| source | version, sha256 | licence | counted |
|---|---|---|---|
| Voice of America's Korean service, from [Multilingual Open Text](https://github.com/bltlab/mot) v1.11 (C. Palen-Michel, J. Kim, C. Lignos, 2022) | `kor_voakorea.tgz`, `4b1ba8d2…69a0` | texts public domain, collection CC BY 4.0 | every fourth article: 10.1 M words |
| Books on [Korean Wikisource](https://ko.wikisource.org) tagged `PD-old-50` or `PD-old-70`, without pages that also have a share-alike licence | dump of 2026-12-01, `a86933b1…cb0b` | public domain | 4.3 M words |
| The Korean labels of [Wikidata](https://www.wikidata.org), without those of project pages, days and years | answer of qlever.dev, 2026-12-25, `9bc55377…53d6` | CC0 | people, places, species, works: 1.9 M words |
| [NSMC](https://github.com/e9t/nsmc), film reviews | `ratings.txt` at `cc0670e8`, `7d1d8e66…1256` | CC0 | 1.5 M words |
| [Korean Wikinews](https://ko.wikinews.org), seven in eight articles | dump of 2026-12-01, `fc7d159f…bdc9` | CC BY 2.5 | 0.13 M words |
| [Global Voices](https://ko.globalvoices.org) in Korean, from [OPUS](https://opus.nlpl.eu) v2018q4 (J. Tiedemann, 2012), seven in eight lines | `ko.txt.gz`, `a3e62ef3…8c0d` | CC BY 3.0 | 0.12 M words |
| [songys/Chatbot_data](https://github.com/songys/Chatbot_data), everyday questions and answers | `ChatbotData.csv` at `4cf20d13`, `287eb129…afe2` | MIT | 0.07 M words |
| [MASSIVE](https://github.com/alexa/massive) 1.1 (Amazon), the Korean utterances | `amazon-massive-dataset-1.1.tar.gz`, `4cba5faa…1577` | CC BY 4.0 | 0.05 M words |
| [Tatoeba](https://tatoeba.org), the contributors `packlib.tatoeba_split` puts in train | export of 2026-12-19, `f1700103…ce65` | CC BY 2.0 FR, by the Tatoeba contributors | 0.05 M words |
| [Common Voice](https://commonvoice.mozilla.org), the sentences of its Sentence Collector | `sentence-collector.txt` at `5c3af468`, `75be2666…fd1d` | CC0 | 0.05 M words |

URLs and full sha256 are in `build.py`. Wikidata's labels come from a query service that answers
with the labels of the day: another download will differ from the file this pack was built from,
and `build.py` then stops at the sha256. The other files are fixed versions, except Tatoeba's
export, which is replaced every week.

`fit.tsv` has sentences of these sources as they are (NSMC's include rude ones). `model.bin` has
no text, only hashes. For NOTICE:

> Korean (languages/ko): Voice of America's Korean service (public domain), from Multilingual Open
> Text v1.11 (https://github.com/bltlab/mot), CC BY 4.0, by C. Palen-Michel, J. Kim and C. Lignos.
> Tatoeba (https://tatoeba.org), Korean sentences, export of 2026-12-19: CC BY 2.0 FR, by the
> Tatoeba contributors. Global Voices (https://globalvoices.org) in Korean, via OPUS GlobalVoices
> v2018q4: CC BY 3.0, by the Global Voices authors and translators. Korean Wikinews
> (https://ko.wikinews.org), dump of 2026-12-01: CC BY 2.5, by its contributors. MASSIVE 1.1
> (https://github.com/alexa/massive): CC BY 4.0, Copyright Amazon.com Inc. or its affiliates.
> songys/Chatbot_data (https://github.com/songys/Chatbot_data): MIT, Copyright (c) 2018. NSMC
> (https://github.com/e9t/nsmc), Common Voice sentences and Wikidata labels: CC0. Korean
> Wikisource: public-domain works.

**No evaluation text.** Dropped before counting: every sentence with the letters of a Korean dev or
test text of corpus v1, or of one sentence of it (`evaluation_keys`), and the Tatoeba sentences the
corpus's train samples were made from.

## Model

- **Words** are eojeol, the runs of Hangul between spaces. Korean writes particles and endings onto
  the word (`눈보라가`, `눈보라에서는`), so no list has room for all forms. The pack lists the
  particles (`PARTICLES`), and a listed word with one of them is a known word. Forms that this
  covers aren't listed, unless they are more frequent than it predicts.
- **2-grams** of syllables, those that change the score most. 3-grams cost more room than they
  were worth.
- **Names** from Wikidata are counted as words. They aren't in `fit.tsv`: with them there, single
  words lost 9 points of dev recall at Medium.

What each part is worth, changing one thing at a time. *Dev* is the corpus's Korean dev split (683
texts, all Tatoeba). *Wikipedia* is 897 sentences of Korean Wikipedia articles, none of them in the
corpus or trained on. Recall at Low / Medium / High:

| | dev, all | dev, sentences | Wikipedia, sentences |
|---|---|---|---|
| **as shipped** | 93.1 / 96.0 / 97.2 | 97.7 / 99.0 / 99.7 | 89.9 / 92.8 / 97.3 |
| without particles | 90.5 / 93.0 / 96.3 | 94.7 / 97.3 / 99.0 | 86.3 / 92.1 / 96.4 |
| without `fit.tsv` | 91.9 / 95.9 / 97.7 | 94.7 / 99.0 / 99.7 | 86.5 / 88.5 / 92.3 |
| without Wikidata's names | 93.7 / 96.3 / 98.0 | 97.3 / 99.0 / 99.7 | 87.8 / 89.9 / 95.5 |
| 2^14 slots for 2-grams, 83,153 words | 92.4 / 95.2 / 97.1 | 97.0 / 98.7 / 99.3 | 89.1 / 91.0 / 98.3 |
| 2^16 slots, 60,543 words | 93.3 / 95.6 / 96.9 | 95.7 / 98.0 / 99.3 | 89.2 / 89.9 / 98.2 |

Some 400 fits were compared on dev, so dev flatters the pack a little. The weights of the names and
the books were chosen on the Wikipedia sentences too. Wikipedia is also a source of the test
split, so the test figures for sentences aren't fully independent. Differences under a point are
noise.

## Results

Korean positives, recall at Low / Medium / High:

| | dev (683) | test (833) | gate 1 (test) |
|---|---|---|---|
| all | 93.1 / 96.0 / 97.2% | 87.9 / 91.7 / 95.2% | 80 / 90 / 92% |
| sentences | 97.7 / 99.0 / 99.7% | 94.2 / 95.6 / 98.0% | Medium 95% |
| phrases | 91.6 / 94.4 / 96.3% | 82.4 / 85.9 / 95.3% | |
| 1 or 2 words | 91.5 / 95.3 / 96.1% | 78.6 / 88.5 / 93.1% | |
| single words | 81.3 / 88.8 / 91.6% | 76.4 / 84.3 / 86.6% | |
| mixed with identifiers | 100 / 100 / 100% | 95.0 / 95.0 / 97.5% | |

**The test split was run twice.** The first model had no Wikidata names and half the weight on
books. It got 87.9 / 91.4 / 95.3% over all, but 94.4% of the sentences at Medium (425 of 450),
under the floor of 95%. The change was chosen on dev and the Wikipedia sentences above; no test
text was looked at. The second run, of the pack here, got 430 of 450, two more than the floor
needs.

Junk accepted, all languages' junk and the noise, at Low / Medium / High:

| | without ko | with ko | rise, points | gate 2 (dev) |
|---|---|---|---|---|
| dev (70,882) | 53 / 147 / 354 | 56 / 154 / 383 | 0.004 / 0.010 / 0.041 | 0.01 / 0.02 / 0.05 |
| test (90,764) | 135 / 217 / 407 | 151 / 246 / 457 | 0.018 / 0.032 / 0.055 | |

On test the rise is higher than the gate allows on dev, by 0.012 points at Medium: the thresholds
are set on dev's junk. Junk made from Korean (gate 3, Medium at most 1%): 0.17 / 0.31 / 1.11% on
dev, 0.53 / 0.89 / 1.48% on test.

Gate 4: 97.1% of the Korean dev texts are reported as Korean and one as another language. No other
language's text is reported as Korean, and no other language's recall changed.

Longer texts than dev has, 1,039 from news, Wikipedia and Global Voices, none trained on: 98.2 /
98.8 / 99.4% at 50 to 99 characters (819), 99.5% at every level at 100 to 199 (216).

## Known limits

- Rare names and technical words, mostly in encyclopedic text (`소릉은 명 목종의 능묘이다`).
- Transposed Korean without spaces sometimes keeps enough short words to pass at Medium and High
  (`a_transposition_that_only_low_rejects` in `tests/lang_ko.rs`).
- A Korean sentence whose letters are mostly Latin (`저는 Python과 JavaScript를 씁니다`) is
  language, but can be reported as English.

## Rebuilding

```sh
python3 languages/ko/build.py --cache DIR      # model.bin, fit.tsv, build.json; about 10 minutes
cargo run --release -p gib-bench -- fit --lang ko --spend-rest
cargo run --release -p gib-bench -- gate --lang ko
cargo test --test lang_ko
```

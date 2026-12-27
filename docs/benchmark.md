# Benchmark

Every accuracy, speed and size claim about gibberish-or-not comes from here, and can be
reproduced with one command.

```sh
cargo run --release -p gib-bench -- --corpus v1                  # dev split (the default)
cargo run --release -p gib-bench -- --corpus v1 --split test     # test: once per released model
cargo run --release -p gib-bench -- --corpus v1 --wasm           # + WASM size and latency
cargo run --release -p gib-bench -- --corpus v1 --langs en --examples 5   # misclassified samples
cargo run --release -p gib-bench -- gate                         # the CI accuracy gate
cargo run --release -p gib-bench -- sizes --wasm --check         # the CI size budget
cargo run --release -p gib-bench -- latency                      # latency only
echo 'Gsv jfrxp yildm ulc' | cargo run --release -p gib-bench -- check   # one text, with features
```

`--wasm` needs `wasm-bindgen` 0.2.130, `wasm-opt` (binaryen) and `wasmtime` on the PATH and
the `wasm32-unknown-unknown` and `wasm32-wasip1` targets. Rebuilding the corpus or a pack
needs the data cache (`$GON_DATA_DIR`, bench/sources/README.md).

## The corpus

[bench/corpus/v1](../bench/corpus/v1/README.md), frozen: 53,531 positives (natural-language
text in 13 languages: sentences, paragraphs, phrases, short phrases, words, upper case,
space-less, sentences with identifiers) and 232,349 negatives (classical-cipher output of
real text with wrong keys, optimised Vigenère key-search output, encodings, hashes, random
strings in many alphabets, repetitions, mojibake, and real candidates from Ciphey's
searches), split into train, dev and test **by source** (book, Tatoeba contributor, Ciphey
search).
Identifiers alone, code, JSON and passwords are reported but never counted ("info").

- **train** fits the classifier (`gib-bench fit`), **dev** sets the thresholds and is used
  for every tuning run and the CI gate, **test** is for reporting: run once per released
  model version.
- The baselines' verdicts on every sample are frozen in `bench/baselines/v1/`:
  gibberish-or-not 5.0.7's `!is_gibberish`, and Ciphey's English checker (5.0.7 plus
  everything Ciphey layers on it: quadgram scoring of space-less text, short-phrase word
  rules, decoder-output vetoes, masking of flags and secrets), from Ciphey master
  `9350174d` (bench/baselines/README.md).

## Metrics

- **Recall**: the share of the counted languages' positives accepted. **FPR**: the share
  of all negatives accepted. **Precision** and **F1** over the same counts (negatives far
  outnumber positives, as in a search).
- Per sensitivity: accepted means score ≥ 0.9 (Low), 0.75 (Medium) or 0.5 (High).
- **Length buckets** in characters: 1–9, 10–19, 20–49, 50–199, 200+.
- Per category of positive and negative; per language: recall, and which language the
  detector reports (the confusion matrix, at High).
- **Latency**: each sample of up to 256 characters timed on its own (checks under 2 µs
  repeated and averaged), quantiles over samples; with the host's load average, because
  the host is shared.
- **Sizes**: each pack's `model.bin` and `calibration.txt`; the WASM module with every
  default language before and after `wasm-opt -Oz`.

## Calibration targets

For the base pack, English, `gib-bench fit --mode targets` sets each length bucket's
thresholds at these junk false-positive rates on the dev split (bench/src/fit.rs). They
are below both baselines' dev rates in every bucket. Every other pack is fitted in budget
mode: one budget per sensitivity, gate 2's allowance of new false positives, spent over all
buckets where it buys the most recall, with these per-bucket rates as caps
(docs/languages.md, "Calibration").

| characters | High | Medium | Low |
|---|---:|---:|---:|
| 1–9 | 0.10% | 0.08% | 0.03% |
| 10–19 | 0.40% | 0.20% | 0.10% |
| 20–49 | 1.2% | 0.50% | 0.30% |
| 50–199 | 1.5% | 0.50% | 0.20% |
| 200+ | 1.5% | 0.50% | 0% (above the highest dev negative) |

- Where the target allows 25 or more dev false positives in a bucket, the threshold is the
  empirical quantile. Where it allows fewer, one or two samples would set it, which doesn't
  generalise: a split-half check on dev (thresholds from one half of the negatives,
  counted on the other) gave up to 5 times the target. There the top 25 negative logits
  are modelled as an exponential tail (peaks over threshold), and the threshold is where
  the tail reaches the target.
- The four buckets under 10 characters (1–3, 4–5, 6–7, 8–9) share the 1–9 budget, spent
  where it buys the most recall: real short words and junk that happens to be a word
  overlap most in the shortest buckets, so an equal rate per bucket would reject them
  almost all there.
- From 10 characters, Low's thresholds must also meet the target on the junk derived from
  the pack's own language alone, the hardest junk, whose share differs between splits.
- `gib-bench fit` prints the split-half FPR of every bucket next to its target.

The CI gate allows each bucket's dev FPR up to 1.5 × its target + 0.02 points, for all
languages together.

## Current numbers: gibberish-or-not 6.1.0 (13 languages)

Test split, 21,871 texts in 13 languages against all 90,764 negatives, measured on main at
13773b4 (27 December 2026). "English alone" is the same build with `--langs en`, on the 5,026
English texts.

| | sensitivity | precision | recall | F1 | false positives | FPR |
|---|---|---:|---:|---:|---:|---:|
| **6.1.0, 13 languages** | Low | 99.2% | **94.4%** | 0.967 | 173 | **0.19%** |
| | Medium | 98.6% | **96.3%** | 0.975 | 293 | **0.32%** |
| | High | 97.5% | **97.4%** | 0.975 | 538 | **0.59%** |
| **6.1.0, English alone** | Low | 97.5% | **97.0%** | 0.972 | 126 | **0.14%** |
| | Medium | 94.5% | **98.5%** | 0.965 | 286 | **0.32%** |
| | High | 87.8% | **98.9%** | 0.930 | 692 | **0.76%** |

The baselines are English checkers, so they are compared on English text: with all 13 languages
on, 97.3 / 98.6 / 99.0% of the English texts are accepted, against 70.9 / 84.1 / 92.1% for 5.0.7 and
95.3 / 97.0 / 97.3% for 5.0.7 with Ciphey's checker (tables in the 6.0.0 section below).

### By language (test)

| language | texts | recall, Low / Medium / High | sentences | right language, of those accepted at High | its own junk |
|---|---:|---|---|---:|---|
| English (`en`) | 5,026 | 97.3% / 98.6% / 99.0% | 99.5% / 99.7% / 99.7% | 98.4% | 0.18% / 0.28% / 0.53% |
| Spanish (`es`) | 1,690 | 95.8% / 97.5% / 98.2% | 98.1% / 98.1% / 98.4% | 93.8% | 0.10% / 0.18% / 0.55% |
| French (`fr`) | 1,699 | 94.7% / 96.5% / 97.1% | 97.2% / 97.7% / 97.7% | 94.5% | 0.14% / 0.22% / 0.30% |
| German (`de`) | 1,647 | 95.6% / 96.7% / 97.4% | 96.9% / 97.4% / 97.7% | 95.8% | 0.18% / 0.27% / 0.41% |
| Italian (`it`) | 1,668 | 95.9% / 97.7% / 98.3% | 98.4% / 99.3% / 99.5% | 95.2% | 0.18% / 0.33% / 0.63% |
| Portuguese (`pt`) | 1,661 | 95.4% / 97.6% / 98.3% | 98.6% / 98.8% / 99.0% | 94.6% | 0.19% / 0.29% / 0.64% |
| Dutch (`nl`) | 1,666 | 95.7% / 97.0% / 98.0% | 98.6% / 98.6% / 98.8% | 96.3% | 0.14% / 0.20% / 0.32% |
| Polish (`pl`) | 1,669 | 93.2% / 94.7% / 96.3% | 96.5% / 97.2% / 97.4% | 98.3% | 0.14% / 0.25% / 0.31% |
| Turkish (`tr`) | 1,389 | 93.7% / 95.4% / 97.4% | 96.9% / 97.3% / 98.4% | 97.7% | 0.15% / 0.17% / 0.35% |
| Russian (`ru`) | 1,427 | 93.5% / 95.1% / 96.1% | 96.6% / 97.7% / 97.9% | 99.2% | 0.16% / 0.27% / 0.59% |
| Chinese (`zh`) | 745 | 77.4% / 86.2% / 91.0% | 82.2% / 88.7% / 94.0% | 98.7% | 0.62% / 1.28% / 2.06% |
| Japanese (`ja`) | 751 | 90.1% / 92.8% / 95.1% | 93.8% / 96.7% / 98.2% | 97.1% | 0.30% / 0.72% / 1.42% |
| Korean (`ko`) | 833 | 87.9% / 91.7% / 95.2% | 94.2% / 95.6% / 98.0% | 99.8% | 0.45% / 0.81% / 1.42% |

- "Its own junk" is the junk made from that language's text (docs/languages.md, gate 3, which
  is measured on dev). Chinese is over 1% at Medium here; on dev it has 0.38%.
- The Chinese and Japanese figures include 148 cuts of 2 to 8 characters at random places
  each. Without them Chinese has 83.4 / 89.6 / 94.5% and Japanese 94.2 / 97.0 / 98.3%.
- The languages mixed up most are Spanish and Portuguese: 3.37% of the Spanish texts are reported
  as Portuguese, 2.47% the other way round. Gate 4 allows 3%, measured on dev, where they have
  1.91% and 2.41%.

### By length (test)

Recall / FPR with 13 languages, and the FPR of English alone on the same junk:

| characters | texts / junk | Low | Medium | High | English alone: Low | Medium | High |
|---|---:|---|---|---|---:|---:|---:|
| 1–9 | 3258 / 11936 | 80.7% / 0.37% | 88.0% / 0.66% | 92.0% / 1.16% | 0.034% | 0.059% | 0.092% |
| 10–19 | 3887 / 15779 | 93.3% / 0.29% | 95.3% / 0.45% | 97.0% / 0.94% | 0.11% | 0.16% | 0.21% |
| 20–49 | 7559 / 30891 | 97.4% / 0.16% | 98.0% / 0.30% | 98.5% / 0.52% | 0.19% | 0.37% | 0.81% |
| 50–199 | 6882 / 28497 | 98.2% / 0.12% | 98.9% / 0.18% | 99.0% / 0.30% | 0.16% | 0.48% | 1.35% |
| 200+ | 285 / 3661 | 96.1% / 0.00% | 97.9% / 0.00% | 97.9% / 0.14% | 0.00% | 0.027% | 0.36% |

More languages cost false positives on short text and save them on long text. Under 10
characters, a random string is far more often a word in one of 13 languages than in English. On
longer text the packs reject junk that English used to accept, because the pack that fits a text
best decides about it.

At 1–9 characters 13 languages accept more junk than both baselines, which know only English (at
Medium 0.66%, against 0.13% for 5.0.7 and 0.11% for Ciphey's checker), and at 10–19 more than
Ciphey's checker (0.45% against 0.20%) and less than 5.0.7 (2.47%). English alone still has a higher recall than both at an equal or lower
FPR in every bucket and at every sensitivity, or ties with them (200+, Low).

### Speed (dev split, 87,835 samples of up to 256 characters)

`gib-bench latency` on GitHub's runners, 22 of them with 13 languages and 8 with English alone,
two or three runs each:

| CPU | 13 languages, p50 / p99 | English alone, p50 / p99 |
|---|---|---|
| AMD EPYC 9V45 | 0.94–1.1 / 10.5–15.8 µs | 0.40–0.46 / 6.4–9.2 µs |
| Intel Xeon 6973P-C | 1.2–2.1 / 12.8–14.7 µs | |
| Intel Xeon 6975P-C | 1.3–2.0 / 12.7–14.7 µs | 0.54–0.55 / 7.7–7.8 µs |
| AMD EPYC 9V74 | 2.1–2.2 / 14.6–16.8 µs | |
| Intel Xeon Platinum 8573C | 2.4–2.7 / 16.5–19.9 µs | 0.74 / 10.3–10.4 µs |
| AMD EPYC 7763 | 2.4–2.9 / 15.6–19.5 µs | 0.78–0.89 / 9.6–11.0 µs |

The budget is 3 µs and 30 µs (docs/languages.md, gate 5). On one Xeon 8573C, native took 2.5 /
17.1 µs, `score()` from JavaScript under node 22 2.3 / 25.8 µs and wasm32-wasip1 under wasmtime
3.8 / 22.9 µs.

### Sizes

| | size | budget |
|---|---:|---:|
| `languages/en` (`model.bin` + `calibration.txt`) | 956 KB | 1 MB |
| each other language | 389–399 KB | 400 KB |
| all 13 `model.bin` | 5,724 KB | |
| WASM module with every language, after `wasm-opt -Oz` | 6,043 KB | 6,100 KB |
| the same with only `en` | 1,288 KB | |

## 6.0.0 (English)

The release before this one, kept for the comparison with the baselines.

Test split, English positives (5,026) against all negatives (90,764). Host: shared 64-core
Linux, Rust 1.99.1, release builds. Model: `languages/en/model.bin` sha256 `bf53e552…`,
`calibration.txt` `02d7a449…`.

| | sensitivity | precision | recall | F1 | false positives | FPR |
|---|---|---:|---:|---:|---:|---:|
| **gibberish-or-not 6.0** | Low | 97.6% | **97.0%** | **0.973** | 121 | **0.13%** |
| | Medium | 94.3% | **98.6%** | **0.964** | 297 | **0.33%** |
| | High | 87.2% | **98.9%** | **0.927** | 730 | **0.80%** |
| 5.0.7 | Low | 85.8% | 70.9% | 0.776 | 590 | 0.65% |
| | Medium | 60.2% | 84.1% | 0.702 | 2,798 | 3.08% |
| | High | 21.1% | 92.1% | 0.343 | 17,365 | 19.1% |
| 5.0.7 + Ciphey's English checker | Low | 94.5% | 95.3% | 0.949 | 276 | 0.30% |
| | Medium | 91.0% | 97.0% | 0.939 | 485 | 0.53% |
| | High | 80.5% | 97.3% | 0.881 | 1,182 | 1.30% |

### By length (test; recall / FPR)

| characters | positives / negatives | sensitivity | gibberish-or-not 6 | 5.0.7 | 5.0.7 + Ciphey English |
|---|---:|---|---|---|---|
| 1–9 | 643 / 11,936 | Low | 79.9% / 0.034% | 41.5% / 0.11% | 78.8% / 0.034% |
| | | Medium | 90.8% / 0.059% | 41.5% / 0.13% | 87.9% / 0.11% |
| | | High | 92.8% / 0.092% | 41.5% / 0.52% | 88.0% / 0.11% |
| 10–19 | 844 / 15,779 | Low | 98.3% / 0.11% | 71.4% / 0.74% | 96.6% / 0.11% |
| | | Medium | 98.8% / 0.16% | 88.4% / 2.47% | 97.3% / 0.20% |
| | | High | 99.2% / 0.21% | 98.9% / 19.2% | 97.4% / 0.41% |
| 20–49 | 1,779 / 30,891 | Low | 99.9% / 0.17% | 73.1% / 1.03% | 97.8% / 0.51% |
| | | Medium | 99.9% / 0.41% | 90.9% / 4.04% | 98.5% / 0.70% |
| | | High | 100.0% / 0.94% | 99.6% / 24.9% | 98.9% / 1.50% |
| 50–199 | 1,703 / 28,497 | Low | 99.9% / 0.16% | 78.5% / 0.50% | 98.2% / 0.34% |
| | | Medium | 99.9% / 0.48% | 90.6% / 3.28% | 98.7% / 0.69% |
| | | High | 100.0% / 1.35% | 99.8% / 22.2% | 99.0% / 2.04% |
| 200+ | 57 / 3,661 | Low | 96.5% / 0.00% | 96.5% / 0.00% | 96.5% / 0.00% |
| | | Medium | 100.0% / 0.027% | 96.5% / 5.74% | 100.0% / 0.74% |
| | | High | 100.0% / 0.36% | 100.0% / 7.05% | 100.0% / 1.72% |

In every bucket and at every sensitivity, 6.0 has a higher recall than both baselines at an
equal or lower FPR, or the same recall at a lower FPR where all are at 100% (200+, Medium
and High), or ties (200+, Low: all three accept 55 of 57 texts and no junk; the two misses
are one Wikipedia sentence about a Polish village with its IPA transcription, as written
and in upper case).

One cell depends on the repetition junk, which corpus v1 gained during the review of the
framework PR: at 10–19 characters and Low, 6.0 has 17 false positives against Ciphey's
checker's 18; without the 83 repetition samples of that bucket it is 17 against 15 (of
15,696), with 830 against 815 of the 844 texts accepted. Every other cell holds with and
without them.

### Positives (test; recall at Low / Medium / High)

| category | n | gibberish-or-not 6 | 5.0.7 | 5.0.7 + Ciphey English |
|---|---:|---|---|---|
| sentence | 1,297 | 99.8% / 99.9% / 100.0% | 97.1% / 98.3% / 99.8% | 98.5% / 99.2% / 99.5% |
| caps (upper case) | 1,207 | 97.6% / 98.8% / 99.2% | 88.6% / 90.1% / 91.2% | 95.7% / 97.5% / 97.8% |
| nospace | 1,083 | 98.5% / 99.4% / 99.8% | 4.9% / 61.6% / 93.9% | 96.0% / 96.6% / 96.9% |
| phrase (1–4 words) | 436 | 97.0% / 98.4% / 98.6% | 75.9% / 77.8% / 78.2% | 95.4% / 96.1% / 96.3% |
| literary (Ciphey's held-out books) | 339 | 100% / 100% / 100% | 99.7% / 100% / 100% | 99.7% / 100% / 100% |
| short (1–3 words, ≤ 12 letters) | 250 | 87.6% / 94.8% / 96.0% | 60.0% / 61.2% / 61.2% | 85.6% / 91.2% / 91.2% |
| word | 197 | 70.6% / 85.3% / 87.3% | 84.8% / 85.3% / 85.8% | 68.5% / 84.8% / 84.8% |
| mixed (with an identifier) | 120 | 100% / 100% / 100% | 82.5% / 85.0% / 99.2% | 96.7% / 97.5% / 98.3% |
| paragraph | 44 | 100% / 100% / 100% | 100% / 100% / 100% | 100% / 100% / 100% |
| chat, technical, formal, ctf_text, verse (Ciphey's) | 53 | 100% at every level | 98.1% / 100% / 100% | 98.1% / 100% / 100% |

Single words are the weak spot at Low: a lone word is junk often enough (one string of four
letters in 150 is a dictionary word) that the short buckets' thresholds reject the rarer
ones. 5.0.7, which accepts any dictionary word, keeps more of them at Low, at 13 false
positives in the 1–9 bucket against 6.0's 4.

### Negatives (test; FPR at Low / Medium / High), the categories that aren't 0 everywhere

| category | n | gibberish-or-not 6 | 5.0.7 | 5.0.7 + Ciphey English |
|---|---:|---|---|---|
| vigenere_partial (key with one letter off) | 3,238 | 0.99% / 2.1% / 4.8% | 11.6% / 39.0% / 75.3% | 6.8% / 12.2% / 28.8% |
| vigenere_opt_quadgram | 145 | 2.1% / 2.1% / 5.5% | 0% / 4.8% / 50.3% | 1.4% / 3.4% / 4.8% |
| vigenere_opt_bigram | 149 | 0.67% / 2.7% / 6.0% | 0% / 8.1% / 52.3% | 0% / 0.67% / 3.4% |
| railfence (wrong key) | 9,942 | 0.46% / 1.6% / 4.5% | 0.32% / 3.2% / 61.5% | 0.15% / 0.24% / 0.67% |
| repetition (`NO NO NO NO`, `INININ`, `zzzz`, `AAAAAAAAAAAAAAAAAAAAAQ==`) | 419 | 0% / 0% / 0% | 5.7% / 7.6% / 18.6% | 6.7% / 6.7% / 16.7% |
| reversed | 8,066 | 0.12% / 0.35% / 0.73% | 1.5% / 10.3% / 46.6% | 0.087% / 0.29% / 0.84% |
| columnar (wrong key) | 5,932 | 0.067% / 0.13% / 0.30% | 0.32% / 2.9% / 49.8% | 0.051% / 0.084% / 0.30% |
| unicode_shift (CJK, Hangul) | 1,991 | 0.40% / 0.50% / 0.55% | 0% / 0% / 0.45% | 0% / 0% / 0.15% |
| mojibake | 2,636 | 0.27% / 0.34% / 0.34% | 0.04% / 0.08% / 1.1% | 0% / 0% / 0.15% |
| search_random (Ciphey's search candidates) | 2,910 | 0.069% / 0.069% / 0.10% | 0.034% / 0.41% / 10.4% | 0% / 0% / 0% |
| substitution | 6,062 | 0.049% / 0.049% / 0.049% | 0.066% / 0.54% / 4.1% | 0% / 0.016% / 0.033% |
| vigenere (wrong key) | 4,651 | 0.043% / 0.043% / 0.043% | 0% / 0.34% / 3.4% | 0% / 0% / 0.022% |
| atbash | 6,114 | 0.033% / 0.049% / 0.049% | 0.033% / 0.18% / 0.80% | 0% / 0.016% / 0.016% |
| caesar | 15,934 | 0.006% / 0.006% / 0.006% | 0.031% / 0.28% / 2.6% | 0% / 0.013% / 0.013% |
| affine, rot47, the encodings, random strings, hashes and the other noise | | 0% everywhere | up to 50% at High | 0% |

The junk 6.0 accepts more often than Ciphey's checker is mostly of two kinds: wrong
transposition keys that leave long runs of the plaintext readable (railfence), and
mojibake or CJK code-point shifts that English-only 6.0.0 reads as English letters among
foreign ones (`屒Ishmael。`, an English sentence whose quoted Russian name was garbled).
Ciphey's English checker rejects any non-ASCII letter among ASCII ones; the language packs
of 6.x take that role.

### Other languages in 6.0.0

6.0.0 has only the English pack, and Latin-script text in other languages often reads as
English to it: on the test split, at Low / Medium / High, it accepts French 66.8% /
75.8% / 79.8%, Italian 58.0 / 69.5 / 76.5, German 37.3 / 50.3 / 63.1, Spanish 34.8 / 47.8 /
59.8, Portuguese 28.6 / 39.9 / 52.2, Dutch 23.8 / 32.2 / 43.5, Turkish 8.3 / 13.9 / 20.7 and
Polish 3.1 / 5.3 / 8.6%, every time reported as `en`. Russian, Chinese, Japanese and Korean
are rejected (under 1%). A 6.1 build with only `en` still behaves like that.

### Speed (dev split, 87,835 samples of up to 256 characters)

| | p50 | p99 | mean |
|---|---:|---:|---:|
| **gibberish-or-not 6, native** (any sensitivity: one score) | **950 ns** | **11.5 µs** | 1.9 µs |
| junk only / language only | 835 ns / 2.0 µs | 9.4 µs / 14.1 µs | 1.6 µs / 2.8 µs |
| **wasm32-unknown-unknown under node 24** (wasm-bindgen `score()`, string passing included) | 1.5 µs | 21.3 µs | 2.4 µs |
| **wasm32-wasip1 under wasmtime 50** | 2.3 µs | 17.5 µs | 3.2 µs |
| 5.0.7 `is_gibberish` @Medium (measured when the baselines were frozen) | 5.6 µs | 39.4 µs | 7.8 µs |
| Ciphey's English checker @Medium (same) | 810 ns | 19.1 µs | 1.7 µs |

The host is shared: its load average was 53–59 during these runs and about 51 when the
baselines were frozen, so absolute times can be several times lower on an idle machine.
WASM is within 2.4× of native at p50 and 1.9× at p99.

The targets for all 13 languages are p50 ≤ 3 µs and p99 ≤ 30 µs (docs/languages.md, gate
5; how many packs are scored: docs/design.md, "Many languages"). Three alternating rounds
at load 52–53, p50 / p99:

| | before (b56b0c5) | now |
|---|---|---|
| English alone | 1.0 µs / 16.4–17.9 µs | 0.94–0.98 µs / 11.1–13.0 µs |
| English + the Spanish pilot pack | 1.2–1.4 µs / 24.7–26.2 µs | 1.2 µs / 15.4–16.9 µs |
| 13 packs: en, the es and ja pilots, 10 Tatoeba stand-ins (scratch) | 4.0–4.2 µs / 43.9–47.8 µs | 2.8–3.0 µs / 17.9–20.7 µs |

`gib-bench latency --langs en --synthetic 12 --check` measures 13 packs anyone can rebuild: English
and 12 made-up languages with the 13 languages' script split (8 Latin ones, English under
a letter substitution each). At load 52 it gave 3.0–3.1 µs / 15.4–16.3 µs: the p99 holds
with room, the p50 sits at the budget. (On a GitHub runner in December 2026: 1.3 / 9.5 µs.)

### Sizes

| | size | budget |
|---|---:|---:|
| `languages/en/model.bin` + `calibration.txt` | 956 KB | 1 MB |
| WASM module with every default language, `cargo build --release` | 1,304 KB | |
| after `wasm-opt -Oz` | 1,254 KB | 6.1 MB for all 13 |

Dependencies: `phf` (the password list) and `once_cell` (`race`, no_std): 12 crates in
`cargo tree -e normal` (the proc-macro's build-time crates included), against 195 for 5.0.7.

## Other detectors (from bee-san/Ciphey#1031, not re-measured)

On Ciphey's 2,761-sample corpus of the time, thresholds set to the same false-positive count:

| English score | recall | no-space recall | time / check | size |
|---|---:|---:|---:|---:|
| gibberish-or-not 5.0.7 (+ Ciphey's punctuation fix) | 83.4% | 50.0% | 7.8 µs | in binary |
| quadgram log-probability | 96.2% | 100% | 0.14 µs | 1.8 MB |
| DistilBERT (5.x's model download, via ONNX) | 79.0% | 4.5% | 5.5 ms | 268 MB + 96 crates |
| Laya zero-shot (ONNX) | 36.3% | 4.5% | 140 ms | 1.7 GB |
| lingua 1.8 (EN/FR/DE/ES) | 39.5% | 22.7% | 87 µs | ~2.6 MB/language |
| whatlang 0.18 | 54.8% | 13.6% | 50 µs | ~83 KB |

5.x's BERT path itself can't be measured: it never loads the model it downloads (`missing
field hidden_size`, #1031), so 5.x with "enhanced detection" behaves exactly like 5.x
without it.

## In Ciphey

Ciphey's own harness (`cargo bench --bench plaintext -- --e2e=3`, master `9350174d`), before
and after switching to 6.0 the way MIGRATION.md recommends (the dependency, and
`is_dictionary_word` asking `is_word`), the two binaries run alternately, twice each:

| | before (5.0.7) | after (6.0) |
|---|---|---|
| Athena@Low, held-out: F1, false positives | 0.946, 96 | **0.972, 33** |
| Athena@Medium, held-out | 0.939, 139 | **0.971, 46** |
| Athena@High, held-out | 0.902, 263 | **0.958, 89** |
| English checker@Medium, held-out | 0.901, 133 | **0.933, 40** |
| end to end, 296 searches: correct / wrong / missed, run 1 and run 2 | 271 / 23 / 2, 268 / 27 / 1 | 271 / 24 / 1, 270 / 25 / 1 |
| Athena@Medium per check (median / p99), run 1 and run 2 | 5.0 / 21.9 µs, 4.3 / 18.3 µs | 4.7 / 19.2 µs, 4.7 / 19.1 µs |
| `cargo tree -e normal --prefix none \| sort -u \| wc -l` | 356 | **206** |

The checker numbers are deterministic. End to end the result is the same within the
run-to-run spread (268–272 correct in all the runs of either version): the cases that move
between runs are searches with no answer that time out. Per check, no difference beyond
noise (load average 44–50 during the runs).

## How often the test split was run

The test split is for reporting. Model version 6.0.0 was run on it six times; every change
between runs was made and checked on dev only, and the numbers above are from the last run.
Looking at the test split more than once makes it less of a clean held-out set: corpus v2
will have a fresh test split, and every later model version gets one test run, reported in
its PR.

1. Low 97.5% / 0.19%, Medium 97.7% / 0.33%, High 98.2% / 0.86% (recall / FPR). Errors on
   English Wikipedia sentences quoting names in other scripts (Wikipedia is in test only).
   Change: words in other scripts became neutral for a pack, as identifiers are; Low's
   thresholds also had to hold on the pack's own-language junk.
2. Low 97.8% / 0.18%, Medium 98.4% / 0.36%, High 98.5% / 0.88%. Below 10 characters the
   FPR was above Ciphey's checker's (13 against 4 false positives at Low; dev had 0 against
   8). On dev, a split-half check showed the short buckets' thresholds were set by one or
   two samples. Change: the tail model and the shared short-text budget. **The 1–9 bucket
   result below was reached after looking at the test split.**
3. Low 97.2% / 0.14%, Medium 98.7% / 0.36%, High 98.9% / 0.87%. Then the framework PR's
   review: repeated letters and words passed at Low (corpus v1 had no such junk); three
   training books and two corpus books were copyrighted ebooks; identifiers moved a text to
   a longer length bucket; numbers made Chinese and Japanese sentences unscorable. Changes:
   the copyrighted books removed (pack and corpus), repetition vetoes and features,
   repetition junk added to the corpus, dev and test texts left out of the pack's
   training sentences, and length buckets that leave identifiers out.
4. Low 97.0% / 0.13%, Medium 98.6% / 0.33%, High 98.9% / 0.81%. It showed that the corpus
   generator gave each split different kinds of repetition junk (a bug: kind and split
   both followed the sample number). Fixed in the corpus; the model was unchanged (the
   refit gave a byte-identical calibration).
5. The same model on the fixed corpus: Low 97.0% / 0.13%, Medium 98.6% / 0.33%, High
   98.9% / 0.81%. Then the second review: near-repetitions (base64 of mostly-zero
   buffers, `AAAAAAAAAAAAAAAAAAAAAQ==`) passed at Low; identifiers glued to CJK text
   (`密码hunter2`) counted as words; one odd-cased Latin name vetoed a CJK sentence. And
   the Spanish pilot pack showed that packs near the best rank segmented tokens while
   others didn't, which made their features differ from the ones `fit` calibrated on
   (English recall fell when es was added). Changes: a veto for one letter making up three
   quarters of a text, near-repetition junk in the corpus, glued identifiers neutral,
   the odd-case veto only for mostly-cased text, every scored pack computing its full
   features (and only packs within 0.3 of the best rank scored).
6. The numbers above. Later framework changes (fit's budget mode, the staged scoring of
   many packs, the word-table filter) leave every English verdict on dev and test as it
   was (compared text by text), so the test split was not run again for them.
7. Once more on 27 December 2026, with all 13 languages, for the choice of language, words of
   another script and half-width katakana (not a new model; the calibrations are the same). It
   accepts the same 20,650 / 21,067 / 21,310 of 21,871 texts at Low / Medium / High as main
   before it, and 11 / 11 / 10 fewer of 90,764 pieces of junk. Nothing was changed after this
   run. An earlier version of the change, with more identifier rules, had been run on the test
   split too; those rules were dropped because identifiers are pyWhat's job, not for its
   numbers.
8. For the release of 6.1.0, the same day and the same code: the numbers at the top, with all
   languages and with `--langs en`. Nothing was changed after it.

Each language pack was also run on it for its pull request: Spanish, French, German, Portuguese,
Turkish and Russian once, Italian, Dutch, Polish, Chinese, Japanese and Korean twice. The packs'
READMEs say what changed in between. For Korean and Japanese the first run failed gate 1 and the
model was changed, so their figures are a little less independent than the others.

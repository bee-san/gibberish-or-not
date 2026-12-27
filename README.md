<div align="center">

# gibberish-or-not

**Is this text natural language, or gibberish?**

[![Crates.io](https://img.shields.io/crates/v/gibberish-or-not.svg)](https://crates.io/crates/gibberish-or-not)
[![Documentation](https://docs.rs/gibberish-or-not/badge.svg)](https://docs.rs/gibberish-or-not)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Discord](https://img.shields.io/discord/754001738184392704?logo=discord&label=Discord)](https://characterdictionary.tokyo/discord)

</div>

gibberish-or-not tells natural-language text apart from everything else: cipher and decoder
output, encodings, hashes, random strings, mojibake. It knows 13 languages, says which one a
text is in and gives a calibrated score. It is what
[Ciphey](https://github.com/bee-san/Ciphey) asks about every candidate plaintext, thousands of
times per search, so a check takes a few microseconds, the core is `no_std` with no OS, file,
thread or network use, and it runs in the browser.

```toml
[dependencies]
gibberish-or-not = "6"
```

```rust
use gibberish_or_not::{detect, is_gibberish, Detector, Lang, Sensitivity};

assert!(!is_gibberish("The quick brown fox jumps over the lazy dog", Sensitivity::Medium));
assert!(!is_gibberish("MEETMEATTHEUSUALPLACEATTEN", Sensitivity::Medium)); // no spaces
assert!(is_gibberish("Wkh txlfn eurzq ira mxsv ryhu", Sensitivity::Medium)); // Caesar +3
assert!(is_gibberish("5f4dcc3b5aa765d61d8327deb882cf99", Sensitivity::High)); // a hash

let d = detect("Hello, my name is Bee and I like to decode things");
assert!(d.is_language);
assert_eq!(d.language, Some(Lang::En));
assert_eq!(detect("Завтра утром мы поедем к бабушке").language, Some(Lang::Ru));
println!("{:.2}", d.score); // calibrated: 0.5 High, 0.75 Medium, 0.9 Low

// The strictest level, English only
let strict = Detector::new().languages(&[Lang::En]).sensitivity(Sensitivity::Low);
assert!(strict.is_gibberish("Gsv jfrxp yildm ulc"));
```

Upgrading from 5.x: [MIGRATION.md](MIGRATION.md) (`is_gibberish`, `is_password` and
`Sensitivity` are unchanged).

## How good is it

On the frozen benchmark corpus (bench/corpus/v1, test split: 21,871 texts of every kind in 13
languages, and 90,764 pieces of junk: wrong cipher keys, near-English Vigenère key-search
output, encodings, hashes, random strings, repetitions, mojibake, real candidates from
Ciphey's searches), with every language on:

| | Low | Medium | High |
|---|---:|---:|---:|
| language accepted | 94.4% | 96.3% | 97.4% |
| junk accepted | 0.19% | 0.32% | 0.59% |

English text only, against gibberish-or-not 5.0.7 and against 5.0.7 plus everything Ciphey's
English checker added to it:

| | Low: recall / false positives | Medium | High |
|---|---|---|---|
| **6.1, all 13 languages** | **97.3% / 0.19%** | **98.6% / 0.32%** | **99.0% / 0.59%** |
| **6.1, only `en`** | **97.0% / 0.14%** | **98.5% / 0.32%** | **98.9% / 0.76%** |
| 5.0.7 | 70.9% / 0.65% | 84.1% / 3.08% | 92.1% / 19.1% |
| 5.0.7 + Ciphey's English checker | 95.3% / 0.30% | 97.0% / 0.53% | 97.3% / 1.30% |

With only `en`, it has a higher recall at an equal or lower false-positive rate than both in
every length bucket and at every sensitivity, or ties with them. With all 13 languages that
isn't so for short text: more languages have more short words, so more short junk is a word in
one of them. Under 10 characters 0.66% of the junk passes at Medium, against 0.059% with only
`en`; from 20 characters on it is less than with only `en`. If your text is in one language,
turn the others off.

Per length, kind of text and kind of junk, the speed, the sizes and how to reproduce every
number: [docs/benchmark.md](docs/benchmark.md). In short:

- **Speed**: with all 13 languages a check takes 0.9 to 2.9 µs in the median and at most 20 µs
  at the 99th percentile, depending on the CPU (GitHub's runners, inputs up to 256 characters);
  with only `en` 0.4 to 0.9 µs and 11 µs. WASM takes at most about 1.5 times as long.
- **Size**: the packs are 5.7 MB, 953 KB of it English; the whole WASM module after
  `wasm-opt -Oz` is 6.0 MB, or 1.3 MB with only `en`.
- **5.x's BERT path** never loaded a model (bee-san/Ciphey#1031) and is gone, with its 96
  crates.

## Languages

How much text of each language is accepted (test split: sentences, phrases, single words, upper
case, text without spaces), and how often an accepted text is reported as the right language:

| | texts | Low | Medium | High | sentences at Medium | right language |
|---|---:|---:|---:|---:|---:|---:|
| English (`en`) | 5,026 | 97.3% | 98.6% | 99.0% | 99.7% | 98.4% |
| Spanish (`es`) | 1,690 | 95.8% | 97.5% | 98.2% | 98.1% | 93.8% |
| French (`fr`) | 1,699 | 94.7% | 96.5% | 97.1% | 97.7% | 94.5% |
| German (`de`) | 1,647 | 95.6% | 96.7% | 97.4% | 97.4% | 95.8% |
| Italian (`it`) | 1,668 | 95.9% | 97.7% | 98.3% | 99.3% | 95.2% |
| Portuguese (`pt`) | 1,661 | 95.4% | 97.6% | 98.3% | 98.8% | 94.6% |
| Dutch (`nl`) | 1,666 | 95.7% | 97.0% | 98.0% | 98.6% | 96.3% |
| Polish (`pl`) | 1,669 | 93.2% | 94.7% | 96.3% | 97.2% | 98.3% |
| Turkish (`tr`) | 1,389 | 93.7% | 95.4% | 97.4% | 97.3% | 97.7% |
| Russian (`ru`) | 1,427 | 93.5% | 95.1% | 96.1% | 97.7% | 99.2% |
| Chinese (`zh`) | 745 | 77.4% | 86.2% | 91.0% | 88.7% | 98.7% |
| Japanese (`ja`) | 751 | 90.1% | 92.8% | 95.1% | 96.7% | 97.1% |
| Korean (`ko`) | 833 | 87.9% | 91.7% | 95.2% | 95.6% | 99.8% |

Each language is a Cargo feature, all on by default. Fewer languages make a smaller and faster
build that accepts less short junk:

```toml
gibberish-or-not = { version = "6.1", default-features = false, features = ["en"] }
```

At run time, `Detector::new().languages(&[Lang::En, Lang::Fr])` does the same without the
smaller size. Packs for other languages, or your own English, load at run time:
`Detector::new().with_pack(Pack::from_bytes(&bytes)?)`. How the packs are built, and what one has
to pass: [docs/languages.md](docs/languages.md).

What to know:

- **Very short text** is the weak spot in every language. Some everyday words are rejected on
  their own (`ciao`, `été`, `kot`, `谢谢`), and related languages share words, so the reported
  language of one or two words is a guess.
- **Spanish and Portuguese** are mixed up most: 3.4% of the Spanish texts are reported as
  Portuguese, 2.5% the other way round.
- **Chinese** has lower floors than the other languages (docs/languages.md, gate 1). Modern
  sentences are fine (97% at Medium on the dev split); of the texts from old books about one in
  five is rejected. Everyday Chinese or Japanese characters in random order can pass while there
  are fewer than 10 of them (up to a quarter of such strings at Medium).
- **Languages without a pack** are gibberish or taken for a relative: Bulgarian, Ukrainian and
  Serbian mostly for Russian, Galician for Portuguese.

## Sensitivity

`Low` is the strictest, `High` the most lenient. Each level is a fixed minimum score (0.9,
0.75, 0.5), calibrated per text length to accept a documented small share of junk (stricter
for short text; docs/benchmark.md has the targets). Ciphey checks its classical ciphers'
best keys at Low and everything else at Medium.

## What counts as language

Text in a supported language, in any case, with or without spaces between the words,
short phrases included. Identifiers (numbers, URLs, email addresses, hashes, keys, CTF
flags) are neutral: they are left out and the rest decides, so `The password is
IFukwKGsFW8MOq3IRFqrxE1hxTNEbUPR` is language and the password alone is not. Telling what
an identifier is, is [pyWhat](https://github.com/bee-san/pyWhat)'s job. Repeated letters
and repeated short words (`zzzz`, `NO NO NO NO`, `AAAAAAAAAAAAAAAAAAAAAQ==`) are not
language.

## How it works

Per language, a character n-gram model, a word list with frequencies (and word
segmentation for text without spaces) and a small logistic classifier, calibrated against
the junk false-positive rate per length; no neural network. [docs/design.md](docs/design.md)
has the architecture, the decisions and the options that lost.

## WASM, no_std, CLI

- `cargo build --target wasm32-unknown-unknown` works with default features. The `wasm`
  feature adds JavaScript bindings: `detect`, `score`, `isGibberish`, `isPassword`,
  `languages`.
- The library is `#![no_std]` with `alloc`; models are embedded with `include_bytes!`.
- `cargo install gibberish-or-not --features cli` gives `gibberish [--sensitivity
  low|medium|high] [--lang en,...] [TEXT ...]` (reads lines from stdin without TEXT).

## Passwords

`is_password(text)` is true for 10,000+ common passwords (Ciphey's password checker uses
it).

## Contributing

Issues and pull requests are welcome. Language packs follow
[docs/languages.md](docs/languages.md); every accuracy claim comes from
`cargo run --release -p gib-bench -- --corpus v1` (docs/benchmark.md).

## License

MIT ([LICENSE](LICENSE)); data sources and their licences in [NOTICE](NOTICE).

# Changelog

## Unreleased

- The language of an accepted text is chosen by its words as well as its letters: a fifth of
  the wrong languages are gone (test split: 825 → 671 of 21,300 texts). Scores and verdicts
  don't depend on it.
- Numbers, dates, URLs, email addresses, flags, long keys and other certain identifiers next
  to a sentence no longer change its score (Chinese, Japanese and Korean are as before).
- Text without spaces, or joined by punctuation, can have numbers in it:
  `meetmeat10atthestation` and `the_quick_brown_fox_1` scored 0. Junk of that form is now
  accepted as often as without the number (1.5% at Low for text without spaces, 0.3% before).
- Four or more words joined by punctuation (`the_quick_brown_fox`) count as spaced text. File
  paths and names made of words are accepted more often too.
- A key or piece of Base64 without a digit is an identifier in a sentence, and so are flags
  after other characters or with a dash (`flag:HTB{...}`, `HTB-{...}`); alone they are not
  language.
- Text that is partly in another script is rejected if a pack of that script is there and
  can't place those words (`Рлнхс ри As she did`).
- Half-width katakana (`ﾊﾟｽﾜｰﾄﾞ`) reads as the usual katakana.
- With more than 16 packs of one script, the candidates were not cut to the best 3 or 4.
- Tokens of 49 letters are split into words like shorter ones (`MAX_TOKEN_CHARS` is 49, the
  top of the 30-49 calibration bucket), so unspaced text of exactly 49 letters is accepted
  in every language; before, it counted as unknown letters and was rejected in Spanish,
  Russian, Portuguese, Turkish, Polish and French. Han and kana windows stay at 48.
  The calibrations of the packs whose 49-letter features changed (de, en, es, fr, it, nl,
  pt, tr) were refit on the train and dev splits; `bench/expected/v1/{en,it,pt}.tsv` were
  rewritten for the refit (en Low 20-49, it Medium 20-49, pt Low 10-19 and 20-49 lost two
  to three texts each; overall recall rose for en and pt).
- Chinese, Japanese and Korean text: a Han, kana or Hangul character counts 3 times when
  the text's scripts are chosen (Japanese with Latin terms gets Japanese candidates);
  Han and kana tokens in spaced text get the unspaced rules; flags, hex, URLs and emails
  glued to CJK text are identifiers; the dominant-letter veto only applies where cased
  letters are most of the text (`本当に面白い映画でしたwwwwwwwwww` is no longer vetoed).
  English's output is unchanged on every dev and test text.
- With many languages of one script, texts of 12 to 19 letters are scored in full by up to 4
  languages (3 before), and candidates are chosen from up to 7 (5 before): short
  texts no longer lose their language because related ones rank above it.
- Packs with hashed n-grams (Chinese, Japanese, Korean) also use how much better a text reads
  forwards than backwards, and whether it starts with a closing mark; they can read
  characters as others (Traditional as Simplified Chinese). The other packs' results don't change.
- `Lang::from_code` and the CLI's `--lang` also take language tags: `zh-CN`, `zh-TW` and
  `zh-Hant` are Chinese, `pt-BR` is Portuguese. They were `None` (a usage error) before.

## 6.0.0 (unreleased)

A rewrite: a calibrated, multi-language "is this natural language?" detector, `no_std` and
WASM-ready. Upgrading: MIGRATION.md.

### Breaking

- Removed the BERT path (`GibberishDetector`, `with_model`, `has_enhanced_detection`) and
  the model download API (`download_model*`, `default_model_path`, `model_exists`,
  `check_token_status`, `TokenStatus`, `ModelError`): it never loaded a model
  (bee-san/Ciphey#1031), and it brought in candle, tokenizers (with onig's C library),
  safetensors and reqwest (with openssl).
- Removed `is_string_bad_quality` and `calculate_non_printable_ratio`.
- The binaries `dictionary`, `is_gibberish`, `passwords`, `enhanced_detection` and
  `test_sensitivity` are gone; `gibberish` (feature `cli`) replaces them. The hidden
  `download_with_progress_bar` re-export is gone.
- `is_gibberish` decides differently (better: docs/benchmark.md). Space-less text, short
  phrases and text with identifiers in it are language; identifiers on their own,
  repeated letters or short words, and near-repetitions such as base64 of zero buffers,
  are not. Many Latin-script sentences of languages
  whose packs haven't shipped are accepted as English (MIGRATION.md).

### Added

- `detect`, `Detector` (languages, sensitivity, `min_score`, custom packs, `word_language`),
  `Detection { is_language, language, score }`, `Lang`, `Pack`, `PackError`, `is_word`.
- A calibrated score: 0.5, 0.75 and 0.9 are the High, Medium and Low thresholds, at
  documented junk false-positive rates in every length bucket.
- Language packs, one Cargo feature each (`en` ... `ko`, all on by default): English in
  6.0.0; the other 12 languages land in 6.x under docs/languages.md. With many packs, a
  cheap pre-rank and per-pack gates choose the few that are scored in full, in rank order
  (docs/design.md, "Many languages").
- `no_std` + `alloc` core, `wasm32-unknown-unknown` with default features, JavaScript
  bindings (feature `wasm`: `detect`, `score`, `isGibberish`, `isPassword`, `languages`).
- The benchmark: corpus v1 (bench/corpus/v1, 53,531 positives in 13 languages, 232,349
  negatives, split by source), `gib-bench` (one command for every metric, the classifier
  fit, the CI gate, latency and sizes), frozen baseline verdicts of 5.0.7 and Ciphey's
  English checker.
- `VERSION`; the JavaScript `detect` and `isGibberish` throw on an unknown sensitivity
  name.
- CI: fmt, clippy, tests, wasm32 build and wasm-bindgen tests under node, tests under
  wasmtime (32-bit), the pack writer's self-test, the accuracy gate and the size budget.
- docs/design.md, docs/benchmark.md, docs/languages.md, MIGRATION.md, NOTICE.

### Fixed

- `Sensitivity`'s docs had Low and High the wrong way round: Low is the strictest
  (from #9, by @bee-san).
- `.cargo/config.toml` forced clang and mold, which CI runners don't have: every CI run
  failed. Removed.
- The README's merge-conflict markers and unmeasured claims.

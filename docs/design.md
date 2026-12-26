# Design

gibberish-or-not answers one question: **is this text natural language, in one of the
languages compiled in?** It returns a verdict, the language and a calibrated score. It is
built for [Ciphey](https://github.com/bee-san/Ciphey), which asks it about every output of
every decoder during a search (a median of ~225 checks per search, up to ~30,000;
bee-san/Ciphey#1031), so it must reject nearly everything, accept the plaintext, and do
both in microseconds, natively and in WASM.

## The boundary with pyWhat

- **gibberish-or-not**: is the text natural language? Identifier-like tokens (numbers,
  hex and Base64 runs, URLs, email addresses, `@mentions`, `#hashtags`, CTF flags) are
  **neutral**: they are left out and the rest of the text decides. They neither make text
  language nor make it gibberish. On its own, an identifier is "not language". Identifiers
  made of words alone (`snake_case_names`, `/usr/local/bin/python`, `example.com`) are the
  exception: nothing but their joints tells them from words, so they are read as words.
- **[pyWhat](https://github.com/bee-san/pyWhat)**: is the text, or does it contain, a known
  structured identifier (email, hash, key, wallet, URL, CTF flag, ...)? It says nothing
  about natural language.
- **Ciphey (Athena)** composes them: crib → pyWhat full-input identification → JSON/code →
  password → gibberish-or-not. A pyWhat match makes the input plaintext only when it covers
  the whole input; identifiers inside a sentence don't count as words here, so nothing is
  counted twice.

## Architecture

```
text ──► analysis (one pass, language-independent)            src/text.rs
           words, neutral chunks, case, symbols, scripts
           veto: control characters, no letters, odd case ──► score 0
      ──► words of a second script that no pack of it can place ──► score 0
      ──► candidate packs: those of the text's majority script  src/lib.rs
      ──► each candidate: n-gram pass → rank; below its gate: out  src/model.rs
      ──► best 3 by rank (4 under 20 letters, all under 12): word pass,
           24 features, logistic logit, calibrated score         src/model.rs, src/pack.rs
      ──► best score wins (ties: margin); rank and words choose the language
           → Detection { is_language, language, score }
```

- **Analysis** (`text::analyze`). Whitespace splits the text into chunks; a chunk whose
  core (edge punctuation stripped) has a digit, `://`, a leading `www.`, an `@`-address, a
  flag shape (`prefix{...}`, also after other characters or with a dash: `flag:HTB{...}`,
  `HTB-{...}`) or 8+ hex letters is neutral. **Certain** identifiers (numbers, dates,
  versions, addresses, URLs, emails, mentions, tags, flags, 16+ characters of a key) count
  nowhere: a sentence scores the same with and without them. (Chinese, Japanese and Korean
  still count them: their calibrations give identifiers a positive weight, and leaving them
  out lost everyday sentences such as `请把报告发到 admin@example.com 谢谢大家`, with or without
  a refit.) **Doubtful** ones (`h4v3`,
  `K:6>=:49`), which junk has by accident, still count in the identifier, symbol and bracket
  features. Other chunks are split into word
  tokens (letters, in-word apostrophes, combining marks; split at script changes, Han and
  kana together). In Han, kana and Hangul chunks a number is skipped rather than making the
  whole chunk an identifier: a chunk there is a sentence (`他工作了6年`); a run of Latin
  letters and digits glued to such text is still an identifier (`密码hunter2`). It counts writing
  punctuation, decoder symbols (`\^[]{}|~=<>%*+` and the backtick), other symbols, control
  characters, unbalanced brackets, letter variety and repeated words, and classifies each
  token's case: lower, upper, capitals that start lower-case runs (`GitHub`), an
  acronym's plural (`URLs`), long alternating-case runs (`hiTHEREwelcome`), or odd
  (`hHeREoUtHo`). Only the first 4,096 bytes are looked at.
- **A second look** at two kinds of text that only the whole tells (`text::second_pass`).
  Text with nothing but identifiers is read as words with numbers between them if it has 10
  or more letters, 4 or more per digit, and no mark of a URL, address, flag, escape, path or
  padding (`meetmeat10atthestation`; with fewer letters it is mostly passwords and user
  names). A chunk of 12 or more letters whose case changes every three letters or more often,
  with two capitals in a row, is a key without a digit (`rtuzpDQoPgVdgOrYTrPB`) if two
  chunks with words and 8 letters remain without it. Text with half-width katakana is read
  again as the usual katakana.
- **Vetoes**: a control character other than tab and line breaks (decoder bytes, never
  writing), no letters outside identifiers, odd case in more than a third of the cased
  words (or in any of three or fewer) when cased scripts are at least half the letters,
  one letter repeated (`zzzz`, `A A A A`) or making up three quarters of 8 or more letters
  (`AAAAAAAAAAAAAAAAAAAAAQ==`), or letters
  that repeat a unit of at most 6 letters three times (`INININ`, `and the and the and
  the`), or twice when the unit is two words or more (`is the is the`): score 0. These are
  what decoders make of repeated digits or bytes, and no weight could learn them from data
  that has few of them.
- **Words of another script** (`Detector::other_script_is_junk`). They are neutral for a
  pack, as a foreign name in a sentence should be, so a Latin pack alone accepts `Рлнхс ри As
  she did` for its English half. When a second script has 6 or more letters, a fifth of the
  text and two or more words (Han and kana: any run), a pack of that script must be able to
  place them (its n-gram gate), or the text scores 0. Not asked: Latin words in other text
  (abbreviations and brand names are at home everywhere), and words with letters that the
  packs' alphabets lack (`Київ, Україна`: another language).
- **N-gram pass** (`model::ngram_pass`): over the letters of the words, with everything
  else removed (word boundaries too, so space-less text scores like spaced text), the mean
  conditional log10 P of each letter given the previous `order - 1` (English: dense 4-gram
  over a–z, interpolated absolute discounting; big alphabets: hashed tables with
  fingerprints and backoff). Letters outside the alphabet are foreign: they break the
  context and count against the text. The **rank** is that mean plus log10 of the alphabet
  size (a uniform model scores 0), foreign letters at -3: comparable across the packs of a
  script.
- **Gate**: each pack's calibration has a rank below which none of the dev split's
  positives fall (minus a margin); texts below it are rejected by that pack without the
  word pass. For English it drops 40% of the dev junk before any word lookup.
- **Word pass** (`model::features_from`): each token is looked up in the pack's word table
  (frequency classes of half a log10 step); tokens with apostrophes whole, then by parts;
  long unknown tokens (6+ letters without spaces, 10+ in spaced text) are split into words
  by Viterbi over the word table, unknown letters at `lambda` (English -2.0 per letter),
  only if their n-gram score is plausible (≥ -1.45 for a 26-letter alphabet, the same rank
  for other packs) and only within a budget of 64 letters per text. Runs of Han or kana
  (no spaces) are segmented in windows of 48 characters, with their own budget of 128; the
  characters after it don't count in the word features. Unknown or rare tokens of text that is otherwise mostly words are checked for
  being one letter off by one from a much more frequent word (`romethinf`, `shem`): the
  signature of a cipher key with one wrong letter.
- **Features** (24, in `pack::FEATURES`): bias; n-gram mean; known-letter coverage; word
  score per letter; odd-case share; decoder-symbol, other-symbol and punctuation shares;
  foreign letters (of the pack's script but not its alphabet: words in other scripts are
  neutral); spaced or not (four or more words joined by punctuation, `the_quick_brown_fox`,
  are spaced); mean token length; share of doubtful identifiers; unbalanced brackets;
  space-less text entirely covered by known words; n-gram mean, coverage and word score
  again for space-less text only; unknown-token share; unknown lower-case letters in mixed-
  case text; near-miss share; repeated words; letter variety. Two more are for packs
  with hashed n-grams, and 0 for the others (whose calibrations leave them out): how much
  better the first 64 letters fit the n-grams read forwards than backwards, and whether the
  text starts with a mark that only follows text (`。了到我`).
- **Classifier and calibration** (`pack::Bucket`): per length bucket (characters of the
  text without its identifiers: 1–3, 4–5, 6–7, 8–9, 10–14, 15–19, 20–29, 30–49, 50–99,
  100–199, 200+), a logistic-regression logit
  (weights fitted on the train split per group of buckets: 1–9, 10–19, 20–49, 50+) mapped
  piecewise-linearly through five anchors to the score: the anchors at score 0.5, 0.75 and
  0.9 are the logits at which the **dev split's junk false-positive rate** reaches the
  High, Medium and Low targets of that bucket (`bench/src/fit.rs`). So a score means a
  documented false-positive rate in each length bucket (stricter for short text), the same
  in every language, and the sensitivities are fixed score thresholds.

## Decisions, and what was rejected

**Character n-grams + word frequencies + a small linear classifier, not a neural model.**
bee-san/Ciphey#1031 measured the candidates on Ciphey's corpus (157 positives, 2,604
negatives; thresholds at the same false-positive count):

| English score | recall | no-space recall | time / check | size |
|---|---:|---:|---:|---:|
| gibberish-or-not 5.0.7 (+ Ciphey's fix 4) | 83.4% | 50.0% | 7.8 µs | in binary |
| quadgram log-probability | 96.2% | 100% | 0.14 µs | 1.8 MB |
| DistilBERT (the 5.x download, via ONNX) | 79.0% (17 FPs) | 4.5% | 5.5 ms | 268 MB + 96 crates |
| Laya zero-shot (ONNX) | 36.3% | 4.5% | 140 ms | 1.7 GB |
| lingua 1.8 (EN/FR/DE/ES) | 39.5% | 22.7% | 87 µs | ~2.6 MB/language |
| whatlang 0.18 | 54.8% | 13.6% | 50 µs | ~83 KB |

At ~30,000 checks per search, 5 ms per check is minutes; and the 5.x BERT path never
loaded at all (`missing field hidden_size`, #1031). Language identifiers (lingua, whatlang,
whichlang) answer "which language", always returning one, not "is this language". The
n-gram + word approach is what wins on the dev split here too (docs/benchmark.md), at
~1 µs.

**Letters-only n-grams** (spaces and punctuation removed), not n-grams with word
boundaries: one model then scores `MEETMEATNOON` and `meet me at noon` alike, and the
word pass carries the boundary information.

**Conditional probabilities with interpolation**, not Ciphey's joint quadgram table: a
proper per-letter likelihood, comparable across packs once offset by the alphabet size.
Dense tables when the alphabet is small (English: 26^4 bytes, collision-free, one lookup
per letter); hashed tables with fingerprints for Han, kana, Hangul and large alphabets.

**A word table of 28-bit fingerprints in two-choice 8-slot buckets** (cuckoo-filled),
parsed from bytes without copying, not `phf` (compile-time only, 16+ bytes per entry for
`&str`), an FST (not `no_std`) or a sorted list (binary search). 115,000 English words
are 500 KB; a lookup is two cache lines and a false match is ~6·10⁻⁸.

**Frequency classes, not a word set.** A lone four-letter string is a dictionary word one
time in 150 (#1031), so "is it a word" can't decide short text; how frequent the words are
can, together with the calibration of the shortest buckets.

**A per-bucket logistic regression calibrated on false-positive rates**, not Platt or
isotonic posteriors. The class balance of a benchmark is arbitrary, so a "probability of
language" would mean nothing at run time; a false-positive rate does: it is what a search
pays. Fixed score thresholds per sensitivity (0.9, 0.75, 0.5) keep `Sensitivity` and a
custom `min_score` simple. Rejected: a tree or MLP over the same features (the linear model
already separates the dev split within the targets; a tree adds size and hides the
calibration).

**Identifiers are neutral**, not evidence either way (the pyWhat boundary): `The password
is IFukwKGsFW8MOq3IRFqrxE1hxTNEbUPR` is language, `IFukwKGsFW8MOq3IRFqrxE1hxTNEbUPR` alone
is not, and pyWhat says what it is.

**`no_std` + `alloc`.** It costs little: no transcendental functions at run time (scores are
sums of table values; the calibration is piecewise linear; `log10` of alphabet sizes is a
short series), `str::parse::<f32>` and `char::to_lowercase` are in `core`, and the lazily
parsed built-in packs use `once_cell::race::OnceBox` (no locks, no `std`). It buys the
WASM build with default features, embedded targets, and no hidden OS use: no files,
threads, network, environment, process or clock. Rejected: `std` with feature-gated
pieces (easy to regress on), a `libm` dependency (not needed).

**Packs are data with a fixed reader**, not per-language code: a language adds files and
one registry line, the format has one writer (`languages/common/packlib.py`) and one
reader (`src/pack.rs`), and custom packs load at run time (`Pack::from_bytes`). Rejected:
a `build.rs` that discovers `languages/*/` (implicit, and a stray directory would ship),
per-language Rust modules (12 PRs editing shared code).

**Reading Han text backwards as well.** Chinese that `Reverse` or a wrong transposition key
leaves in another order has the same characters, no spaces and no case, so only the pairs of
characters tell it from writing, and many reversed pairs are words too (`是不`, `人国`). Rare
characters make it worse: a sentence of classical Chinese can have a lower mean log10 P than
shuffled everyday Chinese. The `forward` feature compares the text with itself, so the
characters cancel out. On 12,600 Chinese texts of the dev sources (not the corpus), at the
false-positive rates gate 2 allows, it takes recall from 79 / 48% (Tatoeba / book sentences,
Medium) to 85 / 61% with the same n-grams, and `leading_mark` to 88 / 63%. It costs a second pass
over at most 64 letters, only in packs with hashed n-grams, only for texts that pass the gate.

**Folded characters** (`FOLD`): Traditional and Simplified Chinese write the same words with
different characters. A pack that knows both needs every n-gram and word twice; one that reads
Traditional characters as Simplified needs each once.

**Many languages: a cheap first look, then full scoring of few packs, in rank order.**
Ciphey checks thousands of candidates per search, mostly junk, so the target is for all
13 languages together: p50 ≤ 3 µs and p99 ≤ 30 µs (docs/languages.md, gate 5). With 13
packs, scoring every candidate in full took 4.0–4.2 µs at p50 and 44–48 µs at p99 at load
52 (13 stand-in packs on dev: the en, es and ja pilot packs and 10 built from Tatoeba for
the measurement only). For a text of 12 or more letters:

1. **Pre-rank**: each pack's order-2 model over the text's first 32 letters, minus what
   the pack's own language scores on average (computed from its tables at load). About
   75 ns per pack. Without the centring, packs of other alphabets and orders outrank
   English on English text: among 13 packs, English Medium recall fell from 98.7% to
   89.6% when only the best 3 by the raw value were scored.
2. **Pre-gate**: a pack whose pre-rank is below its `pregate` (written by `fit` in budget
   mode: every train and dev positive's pre-rank, minus 0.3) is out before its full n-gram
   pass.
3. Only the best 2 by pre-rank, and the others within 0.4 of the best (7 at most), get the
   full n-gram pass; then the best 3 by n-gram rank (4 for a text under 20 letters) within
   0.3 of the best are candidates. (Until there were 7 Latin packs: 0.3, 5 at most, and the
   best 3 for every text. See "Seven and more
   Latin packs" below.)
4. **In rank order**, until one scores 0.9 (the text is then language at every
   sensitivity), scores under 0.01, or is under its n-gram gate (`fit` in budget mode adds
   a gate per length bucket: longer texts fit their language better than the shortest
   positives that set the one gate).

Texts under 12 letters skip steps 1–3 and the last two stops (their ranks are noisy, and
they are cheap). Every step runs per script (Han and kana together): ranks of different
scripts don't compare, and a text in two scripts (half Latin, half Han) must not have one
script's rejection stop the other's packs (`tests/many_packs.rs`). Every pack that is scored computes exactly the features `gib-bench fit`
calibrated it on: an earlier version let only near-best packs segment long tokens, and
the first pilot pack (es) showed that this broke English's calibration. The word table
also gets a fingerprint filter at load, so that most lookups of words that aren't there
(segmentation tries many) stop without reading the table: English alone went from 16–18
to 11–13 µs at p99 with the same output on every dev and test text.

On the same 13 packs, the staged scoring (with the first limits) takes 2.8–3.0 µs and 18–21 µs. No English dev
positive loses its verdict when the es or the ja pilot pack is built in (with es, 5 more
pass at Low). Options that lost (recall at Medium, replaying the 13 packs' dev scores
unless it says otherwise): an upper bound on each pack's score from the features known
before the word model (sound, but too loose: the best possible word features leave 13–18
logits of slack on junk, so almost nothing exits early); scoring only the best-ranked pack
(with es: English loses 0.7 points), or candidates within 0.05 of the best rank (0.2–0.3
points, measured by the es pilot; gate 4 allows 0.2); 3 full passes at most (Italian loses
0.35 points, Spanish 0.21); scoring at most 4 or 5 packs of a short text (English loses
0.8 or 0.2 points); a pre-rank over 16 or 24 letters (up to 0.4 or 0.15 points).

**Seven and more Latin packs: 7 full n-gram passes, and a fourth candidate under 20 letters.**
Step 3's limits were set with two or three real Latin packs. With more, the right pack is cut
on some short texts, and a text whose pack isn't scored is lost however well it fits. With
Italian as the eighth pack `Napoleon zélf` (nl) misses the full n-gram pass and `a
contrabassoon` (en) comes fourth; with Turkish too, so do `Der Laden war relativ leer.` (de) and
`Luca ha gridato` (it).

Measured on 24 December 2026 with the 7 Latin packs on main (en es fr de pt nl pl), plus the
Italian pack of PR #17 and an unfinished Turkish one, both fitted again on that main. Each cell
is the change in false positives, then in accepted positives, at Low / Medium / High. The
packs' word models and weights have seen the train split, but its junk sets no threshold, so
it is a second opinion.

| candidates, full passes, window | 7 packs (dev) | 8, with it (dev) | 9, with it and tr (dev) | 9 (train) |
|---|---|---|---|---|
| 3, 5, 0.3 (before): false positives | 48 / 131 / 295 | 50 / 137 / 313 | 51 / 142 / 324 | 89 / 167 / 278 |
| 3, 7, 0.4 | +0/-2/-4, +1/+0/+1 | +0/-3/-6, +0/+0/+1 | -1/-4/-4, +1/+0/+0 | -1/-3/-9, +4/+5/+3 |
| 4, 5, 0.3 | +5/+15/+20, +1/+1/+0 | +4/+12/+23, +5/+2/+1 | +5/+11/+19, +9/+5/+3 | +5/+13/+24, +7/+5/+7 |
| 4, 7, 0.4 | +1/+5/+4, +1/+1/+1 | +1/+3/+6, +7/+4/+4 | +2/+4/+8, +7/+3/+3 | +1/+3/+0, +11/+8/+7 |
| **4 under 20 letters, else 3; 7, 0.4** | **+0/-2/-3, +1/+0/+1** | **+0/-3/-3, +4/+4/+4** | **+1/+0/+1, +4/+3/+3** | **-1/-2/-8, +9/+8/+6** |
| 4, 9, 0.4 | +1/+5/+4, +1/+1/+1 | +1/+3/+6, +7/+4/+4 | +2/+3/+5, +7/+3/+3 | +1/+3/-3, +13/+10/+9 |
| 5, 9, 0.4 | +4/+13/+16, +1/+1/+1 | +4/+11/+15, +7/+5/+4 | +3/+7/+12, +8/+4/+3 | +1/+6/+4, +14/+10/+10 |

- **A fourth candidate alone is the wrong fix.** On main it costs 15 false positives at Medium,
  more than gate 2 allows a whole pack (14), and it doesn't bring back the texts that miss the
  full pass: with Italian, `gib-bench gate` still fails on Dutch.
- **More full passes remove junk.** Junk is rejected by the pack that ranks first, and that
  pack is found more often when more of them get the full rank.
- **The fourth candidate is worth its junk only on short texts**, where ranks are noisy. The
  limit isn't sensitive: 16 to 22 letters give the same picture, and from 25 on the false
  positives grow without a gain at Medium or High.
- Every pack on main passes gates 2 and 4 with its calibration as it is: left out one at a
  time, none adds more than 4 / 8 / 29 false positives (4 / 9 / 30 before). Adding Italian (2 /
  5 / 18) costs no other language a text overall.
- Time, median of five alternating rounds on one GitHub runner, p50 / p99: 7 packs 2.7 / 18.2 µs
  before and 2.8 / 19.5 now; with Italian 2.8 / 18.5; `--langs en --synthetic 12` 2.9 / 15.1 both
  times. On a faster runner everything takes about half as long (7 packs: 1.2 / 11.5 before). The
  p50 is near its budget of 3 µs on the slower ones, so compare with main on the same host.
- Not every text gains. A wrong pack that now gets the full pass can rank first and reject:
  with 9 packs `Zagon marchewki.` (pl) and `fall'n tip tip tap` (an English line in the German
  slice) are lost.

**Which language: rank and words together.** The verdict stops at the first candidate that
scores 0.9, in rank order, so the n-gram rank alone chose the language, and related languages
often rank level. In 70% of the errors on dev the right language's pack scored 0.9 or more too.
`language_of` therefore looks at the candidates within 0.1 of the accepting one's rank that
score 0.75 or more, and reports the best rank + 0.8 × word score. Scores and verdicts don't
change. The window and weight were chosen on the train split. Texts reported as the wrong
language, of those accepted at High (main bb09b00 → this change, 26 December 2026):

| split | before | after | right |
|---|---:|---:|---:|
| train | 434 | 298 | 96.9 → 97.9% |
| dev | 477 | 335 | 97.2 → 98.0% |
| test | 825 | 671 | 96.1 → 96.8% |

- One word is weak evidence (`computer` is in the Italian list too), so there another language
  must lead by 0.1. That keeps the languages the tests pin, and breaks 17 instead of 27 train
  texts that were right; without the lead, train has 7 and dev 13 fewer errors in all.
- Portuguese gains most (pt → es 7.5 → 4.0% of its texts on train). Spanish text reported as
  Portuguese doesn't improve everywhere: 3.1 → 3.4% on test.

**Speed: the same answers, faster.** With the Russian pack on main the p50 was 3.0 µs on the
slowest GitHub runners, at the limit of gate 5, and Italian, Chinese, Japanese and Korean
were still to come. No scoring changed; the passes were made cheaper (25 December 2026):

- `text::analyze` reads the text once instead of five times: the chunk scan, the identifier
  test and the tokenizer share what they find, and periodicity is tracked as the letters go
  by instead of in a second pass with 1.5 KB of stack buffers. ASCII punctuation, casing and
  folding have fast paths, and Cyrillic case folding is arithmetic.
- The dense n-gram pass hoists its table slices, keeps the context as a rolling base-`alpha`
  number (no division per letter) and reads ASCII tokens as bytes. A pack's rank offset is
  resolved when the pack is loaded, not for every text.
- The word pass makes its normalise buffers once per pack instead of once per token, and the
  tokenizer hands it the token's letter count.
- `best_in` allocates no pack list for a text under 12 letters.

Every dev sample's score, language, verdicts and 22 features are bit-identical to main
(89,623 samples) and `gib-bench gate` passes. Four runs alternating with main on each of six
GitHub runners, p50 / p99:

| CPU | main | this change |
|---|---|---|
| AMD EPYC 9V45 | 1.4–1.5 / 12.6–13.4 µs | 0.96–1.0 / 11.2–12.2 µs |
| Intel Xeon 6973P-C | 2.2 / 14.9–15.3 µs | 1.2 / 12.9–13.3 µs |
| Intel Xeon 6975P-C | 2.4 / 16.1–16.2 µs | 1.3–1.4 / 14.0–14.5 µs |
| Xeon Platinum 8573C | 2.9–3.0 / 19.1–20.0 µs | 2.2–2.3 / 16.4–17.2 µs |
| AMD EPYC 7763 | 3.1–3.2 / 20.8–21.9 µs | 2.5 / 18.7–20.5 µs |

That leaves about 0.5 µs at p50 on the slowest runner for the four packs still to come.

**The CLI has no dependencies** (feature `cli`), instead of clap: the library pulls in
nothing for it.

**Removed:** the BERT/candle/tokenizers/safetensors path and the HuggingFace download code
(96 of the 258 crates in Ciphey's dependency graph, and onig's C library that broke
Ciphey's CI), `.cargo/config.toml` (forced clang + mold, which CI runners don't have, so
every run failed), and the 5.x dictionary of unknown licence.

## Limits

- **Junk the corpus lacks** (found in the review of the framework PR, for corpus v2):
  pronounceable pseudo-words from a letter-trigram model, and English with look-alike
  letters of other scripts, are accepted more often than by Ciphey's English checker.
- **Short text is ambiguous.** A wrong Caesar shift of a short word is often another word
  (`Lorry` → `Fills`); the shortest buckets are calibrated strictly, so some real one- and
  two-word texts are rejected at Low.
- **Partly decrypted ciphertext** (a key with one wrong letter) is the hardest junk: it is
  mostly real words. The near-miss feature catches letters off by one; other offsets are
  only caught by coverage.
- **Names-only text** (`READ RUMI'S MATHNAWI`) has few known words.
- Junk with one number is accepted as often as the same junk without it. Before, the number
  hid it: any space-less text with a digit scored 0, language included.
- **Languages without a pack** are reported as their nearest relative: Bulgarian, Ukrainian
  and Serbian mostly as Russian, Galician as Portuguese.
- **Mixed-language text** is scored by its majority script and the best language; a
  sentence half in two languages can score lower than either half.
- **Only the first 4,096 bytes** are read.

# Identifiers and language identification: what works, what breaks, what to change

Analysis of 25 December 2026, on main at `191c601` (en es fr de it pt nl pl tr ru). Main at
`886f72e` (#23, faster) gives the same score and language on every text used here. No behaviour is
changed by this document.

**What came of it** (27 December 2026): no. 1 of list A (the choice of language) and no. 8 (words
of another script) are done, and no. 5 (49 letters) was done before. Nos. 2, 3, 4, 6 and 7 were
turned down: recognising identifiers is [pyWhat](https://github.com/bee-san/pyWhat)'s job.

## In short

- **Identifiers the code recognises are close to neutral.** A URL, hash, number, flag or email
  in a sentence costs 0.3% of long sentences and 1% of short ones at Medium. It gets worse with
  many of them: 32 numbers after a short sentence cost 13%.
- **What it recognises is narrow.** A key or a piece of Base64 *without a digit* costs 7 to 40%
  of long sentences and 74 to 99% of short ones.
- **One digit hides a whole text.** Space-less text with a number in it (`meetmeat10atthestation`)
  is one chunk with a digit, so it is an identifier and scores 0, always.
- **The language is right for 97.0% of accepted texts on dev and 95.8% on test**, 98.6% or more
  from 20 characters on dev. In 70% of the dev errors the right pack also scores 0.9 or more: the
  n-gram rank alone picks the language, and the words aren't asked. Asking them removes a third
  of the errors on dev and a quarter on test, without changing a verdict.
- **Two false-positive problems showed up on the way.** Space-less junk is accepted 13 times as
  often as the same junk with spaces at Low (1.2% against 0.09%), and the corpus hardly has any. And
  each pack brings its own false positives, so under 10 characters 0.26% of test junk passes at
  Low, where the documented target is 0.03%.
- Seven fixes were prototyped. Together they pass `gib-bench gate` without a refit, with no new false
  positive on dev.

## How it was measured

- **Corpus**: `bench/corpus/v1`. The test split was used for totals only: the shipped packs, English
  alone, and the language replay with the settings chosen on train. Examples, causes and prototypes
  come from dev.
- **Identifier probes**: 1,158 dev sentences without digits in the ten languages, 600 of 40+
  characters ("long") and 558 under 25 ("short"). Each gets 39 kinds of identifier at the start,
  middle and end, after a colon and in brackets, and is compared with itself without one. The same
  on Caesar-shifted sentences, and with identifiers alone. "Lost" is the share of the sentences
  accepted bare that are rejected with the identifier.
- **Ciphey candidates**: all 16,334 captured texts in `ciphey/captured_cases.tsv`.
- **Languages without a pack**: Tatoeba exports of 25 December 2026, up to 500 texts per language
  and length.

The corpus can't show most of what follows. Its `mixed` category inserts eight kinds of identifier,
always between spaces, and nearly all have a digit or another mark that `is_neutral` looks for. That
is why `mixed` recall on test is 95 to 100% (French 87.5%) and looks solved.

## Identifiers

### Recognised kinds

Lost at Medium, identifier as a word of its own:

| kind | long | short |
|---|---:|---:|
| URL, email, hash, UUID, flag, number, date, IP, version, `@name`, `#tag`, key or Base64 with a digit | 0.3–0.4% | 1.0% |
| phone number in four groups | 1.4% | 4.9% |

Identifiers alone, one or four of these kinds together: none of 10,200 accepted at any level.
Shifted sentences with one of them: none of 19,686 accepted. Random letter-and-digit "words"
(24,000 texts), where a few have no digit by chance: 5 accepted at High.

**They aren't quite neutral, and it adds up.** Lost at Medium by the number of identifiers after the
sentence:

| | 1 | 4 | 8 | 16 | 32 |
|---|---:|---:|---:|---:|---:|
| numbers, long | 0.3% | 1.0% | 2.0% | 2.7% | 5.3% |
| numbers, short | 1.1% | 4.1% | 8.5% | 11.0% | 12.8% |
| URLs with an unclosed `[`, short | 6.0% | 9.9% | 13.8% | 17.2% | 19.0% |

`call me` scores 0.92, and 0.35 with eight four-digit numbers after it. Three causes:

1. `identifiers` is a feature (neutral chunks over all chunks, `features_from`) with a negative
   weight: -5.7 under 10 characters in English, -2.6 to -5.2 above.
2. `analyze` counts brackets and `nonspace` over every chunk before it asks whether the chunk is an
   identifier. A bracket in a URL makes the text `unbalanced`, and a long hash dilutes the
   punctuation and symbol shares.
3. The feature can't just be dropped. It also stands for junk whose chunks have digits by
   accident (`K:6>=:49`): setting it to 0 and leaving out all of their characters let in 22 / 29 / 36
   more dev negatives. The certain
   identifiers have to be told from the doubtful ones.

### Kinds it misses

Lost at Medium, as a word of its own:

| kind | example | long | short | cause |
|---|---|---:|---:|---|
| Base64, 24, no digit | `rtuzpDQoPgVdgOrYTrPBxkLm` | 40% | 99% | no digit; case `Odd` |
| Base64, 12, no digit | | 7.5% | 74% | same |
| key of 16 letters, mixed case | | 19% | 87% | same |
| key of 16 letters, one case; Base32 without a digit | `QKZJWHXNRVTPLMDA` | 16–17% | 79–84% | no digit; an unknown word |
| MAC address without a digit | `de:ad:be:ef:ca:fe` | 19% | 85% | only runs of 8+ hex letters count |
| flag after a colon | `flag:HTB{never_trust_user}` | 11% | 29% | the prefix is taken from the chunk's start |
| flag with a dash | `HTB-{never_trust_user}` | 12% | 46% | `-` isn't allowed in a prefix |
| file name, path | `backup.tar.gz`, `~/.ssh/config` | 2–4% | 20–33% | read as words |
| `snake_case`, `camelCase`, `key=value`, domain, `root@localhost` | | 1–2% | 10–18% | read as words |

With a mixed-case key in a short text the odd-case veto decides: it applies when *any* of three or
fewer cased words is odd.

- `Tom wrote it down. rtuzpDQo7gVdgOrYTrPB` scores 0.98.
- `Tom wrote it down. rtuzpDQoPgVdgOrYTrPB` scores 0. The only difference is the `7`.

About 13% of random 12-character Base64 strings and 2.5% of 22-character ones have no digit.

**Alone, some of these are accepted as language**, which `docs/design.md` says an identifier never
is: `./configure` (0.94, en), `news.ycombinator.com` (0.92, reported as Spanish), `root@localhost`
(0.81), `flag:CTF{looking_again_this_never}` (0.93; without `flag:` it is 0). `snake_case` names of
three common words pass at Medium 64% of the time, `camelCase` ones 95%. Those *are* words, so whether
they count is a decision and not a bug.

### A digit makes the whole chunk an identifier

`is_neutral` calls any chunk with a digit an identifier unless it has Han, kana or Hangul. That is
right for `sha1` in a sentence, and wrong when the chunk is the text:

| form | example | lost, long and short |
|---|---|---:|
| space-less with a number | `meetmeat10atthestation` | 100% |
| joined, with a number | `the_quick_brown_fox_1` | 100% |
| a number glued to every word | `the1 quick2 brown3` | 100% |
| percent-encoded | `the%20quick` | 100% (right: the corpus counts it as an encoding) |
| one letter per word replaced (leet) | `h3llo w0rld` | 90% and 93% |

These score 0 before any pack looks at them (`letters == 0` in `vetoed`), so no sensitivity helps.

### Words joined by punctuation

`the_quick_brown_fox` is one chunk of several words. `features_from` calls a text spaced when two
*chunks* have words, so this gets the weights of space-less text although its word boundaries are
known. Lost at Medium, for `_`, `-`, `.`, `,` and `/`: 19% long, 10% short.

### Words of another script

Words in a script the pack doesn't have are neutral for it. The Latin packs therefore accept a text
whose Cyrillic half is junk, even though the Russian pack is there to say so:

| text | accepted at Medium | example |
|---|---:|---|
| 2 shifted Russian words + 3 English words | 81% | `Рлнхс ри As she did` (0.98, en) |
| 2 shifted Russian words + a Latin name | 73% | `Рлнхс ри Harry Potter` |
| a whole shifted Russian sentence + a Latin name | 0% | |
| for comparison: 2 shifted *English* words + 3 English words | 34% | |
| random Han + 3 English words | 97% | `礽像魋 As she did` (no Han pack yet) |

Look-alike letters have the same cause, since a token is split where the script changes: English with
20% of its `a c e o p x y` replaced by Cyrillic ones is accepted 91% of the time, with half of them 52%.

### Real Ciphey candidates

Of the 16,200 `search_random` candidates 9 / 16 / 21 are accepted at Low / Medium / High. Most are one
or two short words in a language other than English (`DI` it, `LAPTSTAL` nl, `IN` de). Two involve
identifiers: an undecoded uuencode file (`begin 644 data.txt` and its data) passes at 0.93, because
the data lines have digits and are dropped, which leaves the frame. That is the one real case found
where neutrality itself makes the false positive.

## Language identification

### Accuracy

Right language among the texts accepted at High, by the length the calibration uses:

| characters | dev | test |
|---|---:|---:|
| 1–3 | 83.7% | 82.7% |
| 4–5 | 89.4% | 80.7% |
| 6–7 | 90.6% | 89.4% |
| 8–9 | 93.4% | 88.9% |
| 10–14 | 94.9% | 92.2% |
| 15–19 | 97.8% | 94.5% |
| 20–29 | 98.6% | 98.0% |
| 30–49 | 99.1% | 98.9% |
| 50–99 | 99.9% | 97.4% |
| 100–199 | 99.5% | 97.1% |
| 200+ | 99.0% | 99.6% |
| **all** | **97.0%** | **95.8%** |

- By category, dev: sentences 99.2%, space-less 98.1%, upper case 96.9%, phrases 96.5%, short phrases
  91.4%, single words 89.8%.
- The drop on long test texts is Wikipedia, which only test has: 94.5% from 20 characters, against
  99.3% for Tatoeba and 98.8% for Gutenberg. Most go to English.
- **Other languages accepted as English is no longer the main error**: 0 to 1.7% per language on
  dev, 0.5 to 2.5% on test.
- The Romance languages are. Largest pairs, share of all texts of the first language, dev / test: pt→es
  3.1 / 4.3%, pt→it 2.2 / 1.8%, es→it 1.8 / 3.1%, es→pt 1.7 / 3.4%. Then nl→de 2.3 / 1.0%. On test three
  pairs are over gate 4's 3%, and pt→es is on dev as well.
- Russian is never confused on dev.

### Why the wrong language

The 460 dev errors:

| share | what happened |
|---:|---|
| 70% | the right pack ranks lower but would score 0.9 or more too; scoring stopped before it |
| 14% | the right pack ranks lower and scores lower, but accepts |
| 12% | the right pack ranks first and scores lower |
| 3% | the right pack rejects the text |
| 1% | the right pack ranks first or level but wasn't scored |

`best_in` walks the packs in n-gram rank order and stops at the first 0.9. That is the right rule for
the verdict and a poor one for the language, because the rank knows nothing about words:

- `gentil de m'inviter` is reported as Portuguese (0.91). French ranks the same (0.400), covers every
  letter with known words (Portuguese: half) and has the better word score (-0.84 against -1.25).
- `envelope` is reported as Dutch, `question` as Italian, `parents at` as French.

In 310 of the 460 errors both word lists cover the whole text, and 275 of those are one or two words
(`Tom`, `des`, `NO`). There the corpus label is one of several right answers, and 100% isn't
reachable.

**Replay**: keep the verdict, and among the packs that rank close to the reported one and score at least
0.75, report the best `rank + w * wordscore`. `w` was chosen on train.

| rank window | w | right on train | dev | test | extra packs scored per accepted text |
|---:|---:|---:|---:|---:|---:|
| now | | 96.7% | 97.0% | 95.8% | |
| 0.05 | 0.8 | 97.5% | 97.6% | 96.6% | 0.2 |
| **0.1** | **0.8** | **97.8%** | **98.0%** | **96.8%** | **0.3** |
| 0.2 | 0.5 | 97.9% | 98.0% | 96.8% | 0.8 |

Only accepted texts cost more, and junk sets the p50. With window 0.1 no language loses. Portuguese gains
most (93.5 to 96.6% on dev, 92.0 to 95.2% on test), then Dutch and French. es→pt doesn't improve (1.7 to 1.8% of
the accepted Spanish on dev, 3.5 to 3.7% on test). With window 0.2 it grows to 2.2 and 4.2%, and German
loses 0.2 and 0.4 points: another reason for 0.1.

### Languages without a pack

Accepted at Medium, by length, and who claims them:

| language | 10–19 | 20–49 | 50+ | reported as |
|---|---:|---:|---:|---|
| Galician | 62% | 74% | 89% | pt, es |
| Catalan | 37% | 38% | 36% | pt, es, it |
| Latin | 36% | 37% | 29% | it, en, pt |
| Danish | 25% | 10% | 7% | nl, en, de |
| Norwegian | 22% | 8% | 2% | nl, en, de |
| Indonesian | 19% | 4% | 0% | tr |
| Swedish | 18% | 7% | 2% | tr, en, de |
| Romanian | 16% | 12% | 5% | it, en, pt, fr |
| Czech, Slovak, Croatian | 11–15% | 4–6% | 1–2% | pl |
| Finnish, Hungarian, Lithuanian, Vietnamese | 3–6% | 1% | 0% | |
| Bulgarian | 15% | 64% | 48% | ru |
| Ukrainian | 19% | 55% | 27% | ru |
| Serbian (both scripts) | 14% | 35% | 16% | ru |
| Belarusian | 10% | 30% | 4% | ru |

For Ciphey an accepted Bulgarian plaintext is the right verdict with the wrong label. Russian is the
only Cyrillic pack, so nothing competes with it, just as English accepted most French when it was
alone. Chinese, Japanese and Korean are rejected (0 to 0.4%) until their packs land.

### Two languages or scripts in one text

Two sentences after each other: English with Russian, French, Spanish or German is accepted 97 to 100% of the
time, with one of the two languages reported. English with Chinese, Japanese or Korean: 74, 67
and 82%, which should rise with those packs.

## Scores and length

### The score no longer means its documented false-positive rate

`docs/design.md` says a score stands for a documented false-positive rate per length bucket. That held for
English alone. Test junk accepted at Low / Medium / High:

| characters | documented | English alone | 10 packs |
|---|---|---|---|
| 1–9 | 0.03 / 0.08 / 0.10% | 0.03 / 0.06 / 0.09% | **0.26 / 0.47 / 0.77%** |
| 10–19 | 0.10 / 0.20 / 0.40% | 0.11 / 0.16 / 0.21% | 0.18 / 0.29 / 0.62% |
| 20–49 | 0.30 / 0.50 / 1.2% | 0.17 / 0.41 / 0.94% | 0.16 / 0.28 / 0.48% |
| 50–199 | 0.20 / 0.50 / 1.5% | 0.17 / 0.48 / 1.35% | 0.10 / 0.10 / 0.23% |
| 200+ | 0 / 0.50 / 1.5% | 0 / 0.03 / 0.36% | 0 / 0 / 0.14% |

More packs make long text better, since the right pack rejects the junk. Under 10 characters every pack is asked and
each adds its own hits, spread evenly over the ten. The CI gate can't see it because its ceiling
grows with each pack, as intended by gate 2. Three more packs are coming.

### Space-less junk

20,000 dev negatives of the classical ciphers, as they are and with only the spaces and punctuation
removed. Accepted at Low / Medium / High:

| | with spaces | without |
|---|---|---|
| all | 0.09 / 0.24 / 0.42% | **1.2 / 1.6 / 2.5%** |
| Vigenère, one key letter off | 0.86 / 2.1 / 3.0% | **15.5 / 19.1 / 26.5%** |
| rail fence, wrong key | 0.15 / 0.50 / 0.80% | 1.1 / 1.7 / 3.2% |
| reversed | 0.12 / 0.41 / 0.70% | 0.58 / 1.1 / 2.3% |
| columnar, wrong key | 0.05 / 0.14 / 0.23% | 0.33 / 0.51 / 2.0% |
| Caesar, Atbash, substitution, affine, Vigenère with a wrong key | 0 / 0 / 0–0.05% | 0–0.05 / 0–0.05 / 0–0.15% |

`Icansedtheirhnusefrolhere` scores 0.93 as English; with its spaces it scores 0.41. The corpus makes
only two kinds of junk from space-less text, a wrong Caesar shift and one wrong rail key
(`make_corpus.py`, "nospace-junk"), so the space-less weights and thresholds never saw the hard ones.
The near-miss check doesn't help either: it looks at tokens, not at the words a token is split into.
Classical ciphertext is usually written without spaces, so for Ciphey this is the most important
false-positive finding here.

### 49 letters

Card t_64474380 has this one. Over all ten languages (runs of dev words with exactly that many letters,
accepted at Medium):

| letters | en | es | fr | de | it | pt | nl | pl | tr | ru |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 48 | 100 | 98 | 100 | 100 | 100 | 98 | 98 | 83 | 100 | 100 |
| **49** | **99** | **27** | **1** | **63** | **100** | **37** | **42** | **0** | **0** | **3** |
| 50 | 100 | 99 | 99 | 100 | 100 | 94 | 98 | 100 | 100 | 100 |

Space-less Polish of 40 to 49 letters is also weak (83 to 96%), and at 50 it is back at 100%.

## Proposals, ranked

"Measured" is a prototype on top of `191c601` with the shipped calibrations, so without a refit. All
seven of A together: `gib-bench gate` passes, dev recall changes by +8 / +6 / +5 texts at Low / Medium / High,
and no dev negative is gained. Latency was not measured.

### A. Ready to implement

| | change | where | measured |
|---|---|---|---|
| 1 | **Choose the language by rank and word score** among the accepting packs within 0.1 of the reported one | `best_in` | errors on dev 460 → about 305, on test 798 → about 615; no verdict changes. Offline replay, not in the seven |
| 2 | **When a text has only identifiers, read the letters between the digits** if there are 8 or more and at least 4 per digit. Not for `://`, `@`, `{`, `%`, `#`, `&`, `\`, `www.` | `analyze` | accepted at Medium, long / short: space-less with a number at the end 0 → 98 / 78%, in the middle 0 → 91 / 76%, joined with a number 0 → 80 / 90% (97 / 96% with no. 6). The same forms of junk go from 0 to the rate they have without the number |
| 3 | **Certain identifiers count nowhere**: a number, date, version, address, URL, email, mention, tag, flag, or 16+ characters of a key. No share in `identifiers`, `nonspace` or the brackets. Doubtful chunks with a digit stay as they are | `analyze`, `features_from` | short sentences lost with one number 1.0 → 0.1%, with 32 numbers 12.8 → 0%. Junk with numbers rises to the rate of the same junk without them (0.04 → 0.09% at Low) |
| 4 | **A key of 12+ letters whose case changes like no writing is an identifier**, if 8+ letters and two words remain, and at most one such key per four words | `analyze` | Base64 of 24 without a digit, accepted at Medium: long 61 → 89%, short 1 → 67%; mixed-case 16: long 81 → 93%, short 13 → 69%. Junk with such a key 0 → 0.05% at Low, 0.24% at High |
| 5 | **49 letters**: `MAX_TOKEN_CHARS` 49, Han and kana windows stay at 48 | `model.rs` | +5 / +4 / +2 dev texts, no junk. t_64474380 owns it: don't do it twice |
| 6 | **Four or more words joined by punctuation are spaced text** | `features_from` | long 81 → 98%, short 90 → 96%. Junk written that way 0.11 → 0.16% at Medium. More names and paths pass alone (`C:\Users\bee\notes.txt` goes from rejected to accepted), and `flag:CTF{...}` would without no. 7 |
| 7 | **Flags after other characters and with a dash**: take the prefix as the run before the brace | `is_neutral` | `flag:HTB{...}` and `HTB-{...}` in a short sentence 70 and 53% → 98%; alone 45 and 10% → 0 |
| 8 | **Another script's words must fit a pack of that script** (n-gram gate), if they are two or more words, 6 or more letters and a fifth of the text | `best` | 2 shifted Russian words + English 81 → 31%. No corpus text changes. Costs an n-gram pass for two-script texts only. Applies to Han, kana and Hangul once their packs land: test it with them, since short foreign quotations in Wikipedia made these words neutral in the first place |

Numbers 2, 3, 4, 6 and 7 change features, so refit all packs after them (`gib-bench fit`), once, at the end.

### B. Needs a decision or a new corpus

1. **Space-less hard junk in corpus v2**: `vigenere_partial`, `reversed`, `columnar`, more rail keys and
   key-search output made from the `nospace` positives, then a refit. Not measured; the 15.5% above is what is
   to gain. Some recall of space-less text will be the price. Worth adding too: near-miss detection inside the words
   a token is split into.
2. **A shared budget under 10 characters.** Either fit all packs' short buckets together against one target,
   or document the rate as it is. As it stands Low promises Ciphey 0.03% and gives 0.26%.
3. **Corpus v2 identifiers**: the forms above (no digit, glued, joined, space-less with a number, many in one
   text), for language and for junk. Until then the gate can't protect A from regressing: put the examples in
   `tests/` in the same PR.
4. **Say when the language is a guess**: `Detection` has no way to tell `Tom` from a sentence. A runner-up
   (`Option<Lang>`) or an `ambiguous` flag costs nothing after A1.
5. **Bulgarian, Ukrainian and Serbian as `ru`**, and Galician as `pt`: note it in the README. A pack for each is
   the only real fix.
6. **Identifiers made of words, alone** (`snake_case`, paths, domains): keep them as language and say so in
   `docs/design.md`, or leave them to pyWhat. Recommended: keep them, except domains with a known ending
   and `user@host`.

### Not worth it now

- Leet (`h3llo w0rld`): 90% lost, and no. 2 hardly helps, since the letters around the digits aren't words.
  It needs a substitution table, which is a decoder's job (Ciphey's).
- Keys in one case without a digit (`QKZJWHXNRVTPLMDA`): they look like an unknown word or like junk, and a
  rule for them would excuse junk.
- Percent-encoded text: staying at 0 is right.

## Limits of this analysis

- The probes insert identifiers by rule. They show where the code breaks, not how often real texts look like
  that.
- The captured candidates are from one Ciphey version (master `9350174d`) with an English checker; a
  search with ten languages will ask about other texts.
- The prototypes' thresholds were set by hand and looked at on dev. Check them on train's junk before
  shipping, and measure latency.

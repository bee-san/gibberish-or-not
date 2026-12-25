//! Scoring one text with one language pack: features, the classifier and its calibration.
//!
//! The features (see `docs/design.md` for why each is there):
//!
//! * character n-gram log-likelihood per letter, over the letters of the words with
//!   everything else removed, so the same model scores spaced and space-less text;
//! * word evidence: the share of letters inside known words and a word-model score per
//!   letter (known words by frequency, unknown letters at the pack's `lambda`), with
//!   Viterbi segmentation for long unknown tokens and space-less text;
//! * the text's shape: odd letter case, decoder symbols, other symbols, punctuation,
//!   letters outside the language's alphabet or script, identifiers, token length,
//!   unbalanced brackets.
//!
//! A logistic-regression logit over those features (weights per length bucket, from the
//! train split) is mapped piecewise-linearly to the calibrated score (anchors from the dev
//! split, see `pack::Bucket`).

use crate::lang::script;
use crate::pack::{fnv1a, fnv1a_lower_ascii, mix, Ngrams, Pack, FNV_OFFSET, NONE, N_FEATURES};
use crate::text::Analysis;

/// Longest token (in characters) that is looked up or segmented; longer ones count as
/// unknown letters. 49 is the top of the 30-49 calibration bucket, where the classifier
/// expects the word evidence of a split token.
const MAX_TOKEN_CHARS: usize = 49;
/// At most this many letters per text are segmented (the rest count as unknown): it
/// bounds the time per check.
const SEGMENT_BUDGET: u32 = 64;
/// Tokens whose letters score below this mean log10 P per letter in the n-gram model are
/// not split into words: they are far from the language, and splitting costs a word lookup
/// per letter and word length. The value is for an alphabet of 26 symbols; packs with
/// another rank offset (`NgramPass::rank`) shift it by the difference, so that the gate
/// sits at the same rank in every language.
const SEGMENT_MIN_NGRAM: f32 = -1.45;

/// The rank offset `SEGMENT_MIN_NGRAM` was set for (26 symbols): log10(26).
const REFERENCE_RANK_OFFSET: f32 = 1.414_973_3;

/// A run of Han or kana (no spaces between words) longer than this many characters is
/// looked up and segmented in windows of this many characters. Stays at 48: the Han and
/// kana packs were fitted with windows this long, and a window may cut a word.
const CJK_WINDOW_CHARS: usize = 48;
/// Han and kana characters segmented per text (their own budget: a run of them is a whole
/// sentence, and their words are short, so a lookup per character and word length costs
/// about what `SEGMENT_BUDGET` letters of an alphabetic script do). The characters after it
/// is spent don't count in the word features: they would make a long text look unknown.
const CJK_SEGMENT_BUDGET: u32 = 128;
/// At most this many unknown tokens per text are checked for being one letter off a word.
const NEAR_MISS_TOKENS: usize = 8;
/// ...and only when at least this share of the letters is in known words: the check is
/// for text that is almost right (a key with one wrong letter), not for junk.
const NEAR_MISS_MIN_COVERAGE: f32 = 0.25;
/// Known words at most this frequent (log10 P) are checked too: a wrong letter often makes
/// a rare word (`shem` for `them`).
const NEAR_MISS_RARE: f32 = -6.0;
/// A neighbour must be this much more frequent (log10) than the token to count.
const NEAR_MISS_GAIN: f32 = 2.0;
/// In spaced text, only tokens this long are split into words (run-together words such as
/// `passwordis`); shorter unknown tokens are typos, names or corrupted words, and a split
/// would give them credit they don't deserve (`sensence` -> `sense` + ...).
const SEGMENT_MIN_LETTERS_SPACED: u32 = 10;

/// A pack's verdict on a text.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Scored {
    /// Calibrated score in [0, 1].
    pub score: f32,
    /// The classifier's logit minus the bucket's Low anchor: for ranking languages.
    pub margin: f32,
}

/// Why a text gets score 0 before any pack looks at it: control characters, no letters
/// outside identifiers, words cased like no writing, one letter repeated (`zzzz`,
/// `A A A A`) or making up three quarters of the letters (`AAAAAAAAAAAAAAAAAAAAAQ==`), or
/// letters that repeat a short unit (`INININ`, `and the and the and the`): what decoders
/// make of repeated digits or bytes.
pub(crate) fn vetoed(a: &Analysis<'_>) -> bool {
    // Odd case only counts where cased scripts are most of the text: one odd-cased Latin
    // name (`macOS`, `TuRU`) in a Korean or Chinese sentence is the other script's business
    let mostly_cased = a.cased_letters * 2 >= a.letters;
    a.controls > 0
        || a.letters == 0
        || (mostly_cased && a.odd_case > 0 && (a.odd_case * 3 > a.cased || a.cased <= 3))
        || (a.cased_letters >= 3 && a.cased_letters == a.letters && a.distinct_cased == 1)
        || (mostly_cased
            && a.cased_letters >= DOMINANT_MIN_LETTERS
            && a.top_cased * 4 >= a.cased_letters * 3)
        || a.periodic
}

/// With at least this many letters of cased scripts, one letter making up 75% of them is a
/// near-repetition, not writing: base64 or base32 of mostly-zero buffers
/// (`AAAAAAAAAAAAAAAAAAAAAQ==`), `aaaaaaaab`.
const DOMINANT_MIN_LETTERS: u32 = 8;

/// Letter variety: different case-folded letters of cased scripts over the letters, up to
/// this many letters (longer text uses more of the alphabet anyway).
const VARIETY_LETTERS: u32 = 20;

/// What the n-gram pass found: enough to rank the languages of a script, and the first
/// features.
#[derive(Clone, Copy)]
pub(crate) struct NgramPass {
    /// Letters in the pack's scripts.
    pub letters: u32,
    /// Sum of log10 P over the scored letters, and how many were scored.
    pub ng_sum: f32,
    pub scored: u32,
    /// Letters outside the pack's alphabet or scripts.
    pub foreign: u32,
    /// Hashed packs: the same sum over the first [`DIRECTION_LETTERS`] scored letters only.
    pub lead_sum: f32,
}

/// The `forward` feature compares at most this many letters read forwards and backwards.
const DIRECTION_LETTERS: u32 = 64;

/// The pack's rank offset (see [`NgramPass::rank`]).
#[inline]
pub(crate) fn rank_offset(pack: &Pack) -> f32 {
    pack.rank_offset
}

impl NgramPass {
    pub(crate) const EMPTY: NgramPass = NgramPass {
        letters: 0,
        ng_sum: 0.0,
        scored: 0,
        foreign: 0,
        lead_sum: 0.0,
    };

    /// How well the text fits the pack's n-gram model, comparable across packs: mean
    /// log10 P per letter plus the pack's rank offset (by default log10 of the alphabet
    /// size, so that a uniform model scores 0), with each foreign letter at -3.
    pub fn rank(&self, pack: &Pack) -> f32 {
        let per = rank_offset(pack);
        let n = (self.scored + self.foreign).max(1) as f32;
        (self.ng_sum + per * self.scored as f32 - 3.0 * self.foreign as f32) / n
    }
}

/// log10 of a small integer, without libm (alphabet sizes are under 1000).
pub(crate) fn log10_int(n: u32) -> f32 {
    // log10(n) = log10(m * 2^e) with m in [1, 2): a short series is plenty here
    let (mut m, mut e) = (n.max(1) as f32, 0f32);
    while m >= 2.0 {
        m /= 2.0;
        e += 1.0;
    }
    // ln(m) for m in [1,2) by atanh series
    let y = (m - 1.0) / (m + 1.0);
    let y2 = y * y;
    let ln_m = 2.0 * y * (1.0 + y2 / 3.0 + y2 * y2 / 5.0 + y2 * y2 * y2 / 7.0);
    (ln_m + e * core::f32::consts::LN_2) / core::f32::consts::LN_10
}

/// The dense n-gram pass over the text's tokens of `scripts`, for a model of `ORDER`:
/// letters in the scripts, foreign letters, scored letters and the sum of quantised
/// log10 P. The context is the last `n` symbols, oldest first: `idx` is the base-`alpha`
/// number they make with the new symbol, with no division to drop the oldest.
fn dense_pass<const ORDER: usize>(
    pack: &Pack,
    a: &Analysis<'_>,
    scripts: u8,
) -> (u32, u32, u32, u32) {
    let Ngrams::Dense { alpha, offsets, .. } = &pack.ngrams else {
        return (0, 0, 0, 0);
    };
    let alpha = *alpha as usize;
    let b = pack.data();
    // The tables are hoisted out of the letter loop: no offset lookup or slice bounds
    // check per letter
    let empty: &[u8] = &b[0..0];
    let t1 = &b[offsets[1]..offsets[1] + alpha];
    let t2 = if ORDER >= 2 {
        &b[offsets[2]..offsets[2] + alpha * alpha]
    } else {
        empty
    };
    let t3 = if ORDER >= 3 {
        &b[offsets[3]..offsets[3] + alpha * alpha * alpha]
    } else {
        empty
    };
    let t4 = if ORDER >= 4 {
        &b[offsets[4]..offsets[4] + alpha * alpha * alpha * alpha]
    } else {
        empty
    };
    let t5 = if ORDER >= 5 {
        &b[offsets[5]..offsets[5] + alpha * alpha * alpha * alpha * alpha]
    } else {
        empty
    };
    let (mut letters, mut foreign, mut scored, mut q_sum) = (0u32, 0u32, 0u32, 0u32);
    // The context is kept in locals (oldest first) so the steady-state step is a few
    // register operations and one table read
    let (mut c0, mut c1, mut c2, mut c3) = (0usize, 0usize, 0usize, 0usize);
    let mut n = 0usize;
    let mut prev_chunk = u32::MAX;
    macro_rules! step {
        ($sym:expr) => {{
            let s = $sym as usize;
            let q = if ORDER == 1 {
                t1[s]
            } else if ORDER == 2 {
                if n == 0 {
                    c0 = s;
                    n = 1;
                    t1[s]
                } else {
                    let q = t2[c0 * alpha + s];
                    c0 = s;
                    q
                }
            } else if ORDER == 3 {
                if n == 0 {
                    c0 = s;
                    n = 1;
                    t1[s]
                } else if n == 1 {
                    c1 = s;
                    n = 2;
                    t2[c0 * alpha + s]
                } else {
                    let q = t3[(c0 * alpha + c1) * alpha + s];
                    c0 = c1;
                    c1 = s;
                    q
                }
            } else if ORDER == 4 {
                if n == 0 {
                    c0 = s;
                    n = 1;
                    t1[s]
                } else if n == 1 {
                    c1 = s;
                    n = 2;
                    t2[c0 * alpha + s]
                } else if n == 2 {
                    c2 = s;
                    n = 3;
                    t3[(c0 * alpha + c1) * alpha + s]
                } else {
                    let q = t4[((c0 * alpha + c1) * alpha + c2) * alpha + s];
                    c0 = c1;
                    c1 = c2;
                    c2 = s;
                    q
                }
            } else if n == 0 {
                c0 = s;
                n = 1;
                t1[s]
            } else if n == 1 {
                c1 = s;
                n = 2;
                t2[c0 * alpha + s]
            } else if n == 2 {
                c2 = s;
                n = 3;
                t3[(c0 * alpha + c1) * alpha + s]
            } else if n == 3 {
                c3 = s;
                n = 4;
                t4[((c0 * alpha + c1) * alpha + c2) * alpha + s]
            } else {
                let q = t5[(((c0 * alpha + c1) * alpha + c2) * alpha + c3) * alpha + s];
                c0 = c1;
                c1 = c2;
                c2 = c3;
                c3 = s;
                q
            };
            q_sum += u32::from(q);
            scored += 1;
        }};
    }
    for t in a.toks.iter().filter(|t| t.script & scripts != 0) {
        letters += u32::from(t.letters);
        if prev_chunk != u32::MAX && u32::from(t.chunk) > prev_chunk + 1 {
            n = 0;
        }
        prev_chunk = u32::from(t.chunk);
        let bytes = &a.text.as_bytes()[t.start as usize..t.end as usize];
        if bytes.is_ascii() {
            // A token's bytes are its letters and in-word apostrophes (combining marks
            // are not ASCII): without an apostrophe every byte is a letter
            let plain = !t.apostrophe;
            for &byte in bytes {
                if !plain && !byte.is_ascii_alphabetic() {
                    continue;
                }
                let sym = pack.symbol_ascii(byte);
                if sym == NONE {
                    foreign += 1;
                    n = 0;
                    continue;
                }
                step!(sym);
            }
        } else {
            // Mixed token: ASCII bytes take the byte-table path, the rest decode
            let mut i = 0usize;
            while i < bytes.len() {
                let b = bytes[i];
                if b < 0x80 {
                    if !b.is_ascii_alphabetic() {
                        i += 1;
                        continue;
                    }
                    let sym = pack.symbol_ascii(b);
                    if sym == NONE {
                        foreign += 1;
                        n = 0;
                        i += 1;
                        continue;
                    }
                    step!(sym);
                    i += 1;
                    continue;
                }
                let c = a.text[t.start as usize + i..t.end as usize]
                    .chars()
                    .next()
                    .unwrap_or('\u{fffd}');
                let clen = c.len_utf8();
                if !crate::lang::is_alpha(c) {
                    i += clen;
                    continue;
                }
                let sym = pack.symbol_raw(c);
                if sym == NONE {
                    foreign += 1;
                    n = 0;
                    i += clen;
                    continue;
                }
                step!(sym);
                i += clen;
            }
        }
    }
    (letters, foreign, scored, q_sum)
}

/// The n-gram pass of `pack` over `a`, or `None` if the text has no letters in the
/// pack's scripts.
pub(crate) fn ngram_pass(pack: &Pack, a: &Analysis<'_>) -> Option<NgramPass> {
    let scripts = pack.scripts();
    let in_script = |s: u8| s & scripts != 0;
    let text = a.text;
    let mut letters = 0u32;
    // Words in other scripts are another language's business: neutral, like identifiers
    // (`Paul (Russian: Собор Святых Апостолов) is the cathedral ...`). Only letters of the
    // pack's scripts that its alphabet lacks are foreign.
    let mut foreign = 0u32;
    let (mut ng_sum, mut scored) = (0f32, 0u32);
    let mut lead_sum = 0f32;
    match &pack.ngrams {
        Ngrams::Dense { order, scale, .. } => {
            let (l, f, s, q) = match *order {
                1 => dense_pass::<1>(pack, a, scripts),
                2 => dense_pass::<2>(pack, a, scripts),
                3 => dense_pass::<3>(pack, a, scripts),
                4 => dense_pass::<4>(pack, a, scripts),
                _ => dense_pass::<5>(pack, a, scripts),
            };
            letters = l;
            foreign = f;
            scored = s;
            ng_sum = -(q as f32) * *scale;
        }
        Ngrams::Hashed { order, .. } => {
            let order = *order as usize;
            let mut units = [0u32; 6];
            let mut n = 0usize;
            let mut prev_chunk: Option<u16> = None;
            for t in a.toks.iter().filter(|t| in_script(t.script)) {
                letters += u32::from(t.letters);
                if prev_chunk.is_some_and(|p| t.chunk > p + 1) {
                    n = 0;
                }
                prev_chunk = Some(t.chunk);
                for c in text[t.start as usize..t.end as usize].chars() {
                    if !crate::lang::is_alpha(c) {
                        continue;
                    }
                    let u = pack.lower(c) as u32;
                    if n + 1 > order {
                        units.copy_within(1..order, 0);
                        n = order - 1;
                    }
                    units[n] = u;
                    n += 1;
                    let (lp, hit) = pack.hashed(&units[..n]);
                    if hit == 0 {
                        foreign += 1;
                    }
                    ng_sum += lp;
                    if scored < DIRECTION_LETTERS {
                        lead_sum += lp;
                    }
                    scored += 1;
                }
            }
        }
    }
    if letters == 0 {
        return None;
    }
    Some(NgramPass {
        letters,
        ng_sum,
        scored,
        foreign,
        lead_sum,
    })
}

/// How much better the text's first letters fit the pack read forwards than backwards: the
/// difference of their mean log10 P. Text without spaces or case that a wrong key (or `Reverse`)
/// leaves in the opposite order has the right characters and many plausible pairs; written
/// text fits clearly better forwards. 0 for a dense pack.
fn forward(pack: &Pack, a: &Analysis<'_>, ng: &NgramPass) -> f32 {
    let Ngrams::Hashed { order, .. } = &pack.ngrams else {
        return 0.0;
    };
    let order = *order as usize;
    let scripts = pack.scripts();
    // The letters as `ngram_pass` reads them; 0 where a gap restarts the context
    const N: usize = DIRECTION_LETTERS as usize;
    let mut units = [(0u32, false); N];
    let mut n = 0usize;
    let mut prev_chunk: Option<u16> = None;
    'toks: for t in a.toks.iter().filter(|t| t.script & scripts != 0) {
        let mut gap = prev_chunk.is_some_and(|p| t.chunk > p + 1);
        prev_chunk = Some(t.chunk);
        for c in a.text[t.start as usize..t.end as usize].chars() {
            if !crate::lang::is_alpha(c) {
                continue;
            }
            if n == N {
                break 'toks;
            }
            units[n] = (pack.lower(c) as u32, gap);
            n += 1;
            gap = false;
        }
    }
    let mut sum = 0f32;
    let mut context = [0u32; 6];
    let mut have = 0usize;
    for &(u, gap) in units[..n].iter().rev() {
        if have == order {
            context.copy_within(1..order, 0);
            have -= 1;
        }
        context[have] = u;
        have += 1;
        sum += pack.hashed(&context[..have]).0;
        if gap {
            have = 0;
        }
    }
    (ng.lead_sum - sum) / n.max(1) as f32
}

/// Whether the text starts with a mark that only follows text (`。`, `，`, `?`), as reversed
/// sentences do. Only for hashed packs (0 for a dense one).
fn leading_mark(pack: &Pack, a: &Analysis<'_>) -> f32 {
    let first = a.text.trim_start().chars().next();
    let mark = first.is_some_and(|c| {
        matches!(
            c,
            '。' | '，' | '、' | '！' | '？' | '；' | '：' | '.' | ',' | '!' | '?' | ';' | ':'
        )
    });
    f32::from(u8::from(
        mark && matches!(pack.ngrams, Ngrams::Hashed { .. }),
    ))
}

/// Letters a pre-rank looks at, at most.
pub(crate) const LEAD_LETTERS: usize = 32;

/// The first [`LEAD_LETTERS`] letters of the text's word tokens, once per text, for
/// [`pre_rank`]: each with its token's script, and whether a gap (a chunk without words)
/// comes before it.
pub(crate) struct Lead {
    letters: [(char, u8, bool); LEAD_LETTERS],
    len: usize,
    /// The scripts of the letters, ORed: a pack whose scripts cover all of them needs no
    /// script test per letter.
    script_mask: u8,
    /// Whether every lead letter is ASCII (then the symbol is one byte-table read).
    ascii: bool,
}

impl Lead {
    pub(crate) fn new(a: &Analysis<'_>) -> Lead {
        let mut out = Lead {
            letters: [('\0', 0, false); LEAD_LETTERS],
            len: 0,
            script_mask: 0,
            ascii: true,
        };
        let mut prev_chunk: Option<u16> = None;
        'toks: for t in a.toks.iter() {
            let mut gap = prev_chunk.is_some_and(|p| t.chunk > p + 1);
            prev_chunk = Some(t.chunk);
            let bytes = &a.text.as_bytes()[t.start as usize..t.end as usize];
            if bytes.is_ascii() {
                for &b in bytes {
                    if !b.is_ascii_alphabetic() {
                        continue;
                    }
                    if out.len == LEAD_LETTERS {
                        break 'toks;
                    }
                    out.letters[out.len] = (b as char, t.script, gap);
                    out.len += 1;
                    out.script_mask |= t.script;
                    gap = false;
                }
            } else {
                out.ascii = false;
                for c in a.text[t.start as usize..t.end as usize].chars() {
                    if !crate::lang::is_alpha(c) {
                        continue;
                    }
                    if out.len == LEAD_LETTERS {
                        break 'toks;
                    }
                    out.letters[out.len] = (c, t.script, gap);
                    out.len += 1;
                    out.script_mask |= t.script;
                    gap = false;
                }
            }
        }
        out
    }
}

/// A cheap first look at how well the text fits a dense pack: its order-2 model (order 1
/// after a break) over the text's first [`LEAD_LETTERS`] letters, in the units of
/// [`NgramPass::rank`], minus what the pack's own language scores on average
/// ([`Pack::pre_center`]): so that packs of different alphabets and orders compare (the raw
/// value favours some models on every text). `None` for a hashed pack or no letters.
pub(crate) fn pre_rank(pack: &Pack, lead: &Lead) -> Option<f32> {
    let Ngrams::Dense {
        alpha,
        scale,
        order,
        ..
    } = &pack.ngrams
    else {
        return None;
    };
    let scripts = pack.scripts();
    let alpha = *alpha as usize;
    let unigram = pack.dense_table(1);
    let bigram = if *order >= 2 {
        pack.dense_table(2)
    } else {
        &[]
    };
    let (mut q, mut scored, mut foreign) = (0u32, 0u32, 0u32);
    let mut prev = usize::MAX;
    let letters = &lead.letters[..lead.len];
    if bigram.is_empty() {
        for &(c, script, _) in letters {
            // A letter of another script's word is a break, as in the full pass
            if script & scripts == 0 {
                continue;
            }
            let sym = pack.symbol_raw(c);
            if sym == NONE {
                foreign += 1;
                continue;
            }
            let sym = sym as usize;
            q += u32::from(unigram[sym]);
            scored += 1;
        }
    } else if lead.ascii && lead.script_mask & !scripts == 0 {
        // Every lead letter is ASCII in the pack's scripts: one byte-table read per letter
        let mut prev = usize::MAX;
        let mut prev_a = 0usize;
        for &(c, _, gap) in letters {
            if gap {
                prev = usize::MAX;
            }
            let sym = pack.symbol_ascii(c as u8);
            if sym == NONE {
                foreign += 1;
                prev = usize::MAX;
                continue;
            }
            let sym = sym as usize;
            q += u32::from(if prev != usize::MAX {
                bigram[prev_a + sym]
            } else {
                unigram[sym]
            });
            scored += 1;
            prev = sym;
            prev_a = sym * alpha;
        }
    } else if lead.script_mask & !scripts == 0 {
        // Every lead letter is in the pack's scripts: no script test per letter
        for &(c, _, gap) in letters {
            if gap {
                prev = usize::MAX;
            }
            let sym = pack.symbol_raw(c);
            if sym == NONE {
                foreign += 1;
                prev = usize::MAX;
                continue;
            }
            let sym = sym as usize;
            q += u32::from(if prev != usize::MAX {
                bigram[prev * alpha + sym]
            } else {
                unigram[sym]
            });
            scored += 1;
            prev = sym;
        }
    } else {
        for &(c, script, gap) in letters {
            if script & scripts == 0 {
                prev = usize::MAX;
                continue;
            }
            if gap {
                prev = usize::MAX;
            }
            let sym = pack.symbol_raw(c);
            if sym == NONE {
                foreign += 1;
                prev = usize::MAX;
                continue;
            }
            let sym = sym as usize;
            q += u32::from(if prev != usize::MAX {
                bigram[prev * alpha + sym]
            } else {
                unigram[sym]
            });
            scored += 1;
            prev = sym;
        }
    }
    if scored + foreign == 0 {
        return None;
    }
    let sum = -(q as f32) * scale;
    let n = (scored + foreign) as f32;
    Some((sum + rank_offset(pack) * scored as f32 - 3.0 * foreign as f32) / n - pack.pre_center)
}

/// Mean log10 P per letter of one token on its own (for the segmentation gate).
fn token_ngram(pack: &Pack, word: &str) -> f32 {
    let (mut sum, mut scored) = (0f32, 0u32);
    let ascii = word.is_ascii() && !pack.ascii_case_overrides;
    match &pack.ngrams {
        Ngrams::Dense {
            order,
            alpha,
            scale,
            offsets,
        } => {
            let (order, alpha) = (*order as usize, *alpha as usize);
            let b = pack.data();
            let (mut ctx, mut n, mut q) = ([0usize; 5], 0usize, 0u32);
            if ascii {
                for &byte in word.as_bytes() {
                    if !byte.is_ascii_alphabetic() {
                        continue;
                    }
                    let s = pack.symbol_ascii(byte);
                    if s == NONE {
                        return f32::NEG_INFINITY;
                    }
                    let s = s as usize;
                    let mut idx = 0usize;
                    for &c in &ctx[..n] {
                        idx = idx * alpha + c;
                    }
                    let idx = idx * alpha + s;
                    q += u32::from(b[offsets[n + 1] + idx]);
                    scored += 1;
                    if n + 1 < order {
                        ctx[n] = s;
                        n += 1;
                    } else {
                        ctx.copy_within(1..n, 0);
                        ctx[n - 1] = s;
                    }
                }
            } else {
                for c in word.chars().filter(|&c| crate::lang::is_alpha(c)) {
                    let Some(s) = pack.symbol(c) else {
                        return f32::NEG_INFINITY;
                    };
                    let s = s as usize;
                    let mut idx = 0usize;
                    for &c in &ctx[..n] {
                        idx = idx * alpha + c;
                    }
                    let idx = idx * alpha + s;
                    q += u32::from(b[offsets[n + 1] + idx]);
                    scored += 1;
                    if n + 1 < order {
                        ctx[n] = s;
                        n += 1;
                    } else {
                        ctx.copy_within(1..n, 0);
                        ctx[n - 1] = s;
                    }
                }
            }
            sum = -(q as f32) * scale;
        }
        Ngrams::Hashed { order, .. } => {
            let order = *order as usize;
            let (mut units, mut n) = ([0u32; 6], 0usize);
            if ascii {
                for &byte in word.as_bytes() {
                    if !byte.is_ascii_alphabetic() {
                        continue;
                    }
                    if n + 1 > order {
                        units.copy_within(1..order, 0);
                        n = order - 1;
                    }
                    units[n] = u32::from(byte.to_ascii_lowercase());
                    n += 1;
                    sum += pack.hashed(&units[..n]).0;
                    scored += 1;
                }
            } else {
                for c in word.chars().filter(|&c| crate::lang::is_alpha(c)) {
                    if n + 1 > order {
                        units.copy_within(1..order, 0);
                        n = order - 1;
                    }
                    units[n] = pack.lower(c) as u32;
                    n += 1;
                    sum += pack.hashed(&units[..n]).0;
                    scored += 1;
                }
            }
        }
    }
    if scored == 0 {
        f32::NEG_INFINITY
    } else {
        sum / scored as f32
    }
}

/// The features, given the n-gram pass, and the text's length without identifiers (what
/// the calibration buckets by). `segment`: whether long unknown tokens may be split into
/// words (only the best-ranked languages of a text do it: it is the costly part).
pub(crate) fn features_from(
    pack: &Pack,
    a: &Analysis<'_>,
    ng: &NgramPass,
    segment: bool,
    x: &mut [f32; N_FEATURES],
) -> u32 {
    let scripts = pack.scripts();
    let in_script = |s: u8| s & scripts != 0;
    let text = a.text;
    let letters = ng.letters;
    let foreign = ng.foreign;
    let ngram = if ng.scored > 0 {
        ng.ng_sum / ng.scored as f32
    } else {
        -5.0
    };

    // Words
    let (mut known, mut wsum) = (0u32, 0f32);
    let mut chunks_with_words = 0u32;
    let mut last_chunk: Option<u16> = None;
    let mut ntoks = 0u32;
    let mut budget = if segment { SEGMENT_BUDGET } else { 0 };
    let mut nbuf = [0u8; 4 * MAX_TOKEN_CHARS];
    let mut nbounds = [0u8; MAX_TOKEN_CHARS + 1];
    let mut cjk_budget = if segment { CJK_SEGMENT_BUDGET } else { 0 };
    // Han and kana the budget didn't reach: neither known nor unknown
    let (mut unread, mut unread_tokens) = (0u32, 0u32);
    let (mut unknown_tokens, mut unknown_lower) = (0u32, 0u32);
    // Tokens to check for being one letter off a word, with their own log10 P (or None)
    let mut suspects = [(0usize, f32::NEG_INFINITY); NEAR_MISS_TOKENS];
    let mut n_suspects = 0usize;
    for t in a.toks.iter().filter(|t| in_script(t.script)) {
        if last_chunk != Some(t.chunk) {
            chunks_with_words += 1;
            last_chunk = Some(t.chunk);
        }
    }
    let spaced_text = chunks_with_words >= 2;
    for (ti, t) in a
        .toks
        .iter()
        .enumerate()
        .filter(|(_, t)| in_script(t.script))
    {
        ntoks += 1;
        let letters_here = u32::from(t.letters);
        if !pack.has_words() {
            wsum += pack.lambda * letters_here as f32;
            continue;
        }
        let word = &text[t.start as usize..t.end as usize];
        // Han and kana have no spaces between words, also where a text has spaces (a name
        // `田口 翔太郎` in a sentence): their tokens get the rules and the budget of unspaced text
        let cjk = t.script & (script::HAN | script::KANA) != 0;
        let mut letters_here = letters_here;
        let w = if cjk && usize::from(t.letters) > CJK_WINDOW_CHARS {
            let (w, read) = cjk_windows(pack, word, segment, &mut cjk_budget);
            unread += letters_here - read.min(letters_here);
            letters_here = read.min(letters_here);
            if letters_here == 0 {
                unread_tokens += 1;
                continue;
            }
            w
        } else if cjk && segment && letters_here > cjk_budget {
            unread += letters_here;
            unread_tokens += 1;
            continue;
        } else if cjk {
            word_evidence(
                pack,
                word,
                t.apostrophe,
                false,
                &mut cjk_budget,
                Some(letters_here),
                &mut nbuf,
                &mut nbounds,
            )
        } else {
            word_evidence(
                pack,
                word,
                t.apostrophe,
                spaced_text,
                &mut budget,
                Some(letters_here),
                &mut nbuf,
                &mut nbounds,
            )
        };
        wsum += w.logp;
        let k = w.known.min(letters_here);
        known += k;
        // A token mostly outside known words. In text with both cases, unknown words in
        // lower case are rare in writing (unknown words are mostly names, capitalised) and
        // common in partly decrypted ciphertext (`He lookec embarrarsed`).
        if k * 2 < letters_here {
            unknown_tokens += 1;
            if t.lower {
                unknown_lower += letters_here;
            }
        }
        let rare = w.whole.is_none_or(|lp| lp <= NEAR_MISS_RARE);
        if rare && (2..=12).contains(&letters_here) && n_suspects < NEAR_MISS_TOKENS {
            suspects[n_suspects] = (ti, w.whole.unwrap_or(f32::NEG_INFINITY));
            n_suspects += 1;
        }
    }
    let read = (letters - unread.min(letters)).max(1) as f32;
    let mut near_miss = 0u32;
    if pack.has_words() && (known as f32) >= NEAR_MISS_MIN_COVERAGE * read {
        for &(ti, own) in &suspects[..n_suspects] {
            let t = &a.toks[ti];
            if is_near_miss(
                pack,
                &text[t.start as usize..t.end as usize],
                own,
                &mut nbuf,
                &mut nbounds,
            ) {
                near_miss += 1;
            }
        }
    }
    let lf = letters as f32;
    let coverage = known as f32 / read;
    let wordscore = wsum / read;
    let spaced = if chunks_with_words >= 2 { 1.0 } else { 0.0 };
    let nonspace = a.nonspace.max(1) as f32;
    let odd = if a.cased > 0 {
        a.odd_case as f32 / a.cased as f32
    } else {
        0.0
    };
    let toklen = (lf / ntoks.max(1) as f32).min(20.0) / 10.0;
    *x = [
        1.0,
        ngram,
        coverage,
        wordscore,
        odd,
        a.decoder_symbols as f32 / nonspace,
        a.symbols as f32 / nonspace,
        a.punct as f32 / nonspace,
        foreign as f32 / lf,
        spaced,
        toklen,
        a.neutral_chunks as f32 / a.chunks.max(1) as f32,
        if a.unbalanced { 1.0 } else { 0.0 },
        if spaced == 0.0 && known >= letters {
            1.0
        } else {
            0.0
        },
        ngram * (1.0 - spaced),
        coverage * (1.0 - spaced),
        wordscore * (1.0 - spaced),
        unknown_tokens as f32 / (ntoks - unread_tokens).max(1) as f32,
        if a.upper_letters > 0 && a.lower_letters > 0 {
            unknown_lower as f32 / lf
        } else {
            0.0
        },
        near_miss as f32 / ntoks.max(1) as f32,
        a.repeats as f32 / a.toks.len().max(1) as f32,
        if a.cased_letters > 0 {
            (a.distinct_cased as f32 / a.cased_letters.min(VARIETY_LETTERS) as f32).min(1.0)
        } else {
            1.0
        },
        forward(pack, a, ng),
        leading_mark(pack, a),
    ];
    a.content_chars
}

/// The pack's verdict on `a`, given its n-gram pass.
pub(crate) fn score_from(pack: &Pack, a: &Analysis<'_>, ng: &NgramPass, segment: bool) -> Scored {
    let mut x = [0f32; N_FEATURES];
    let chars = features_from(pack, a, ng, segment, &mut x);
    let bucket = pack.calibration.bucket(chars);
    let z: f32 = bucket.w.iter().zip(x.iter()).map(|(w, x)| w * x).sum();
    Scored {
        score: bucket.score(z),
        margin: z - bucket.anchors[3],
    }
}

/// Writes `word` lower-cased (the pack's way), apostrophes as `'`, without combining marks,
/// into `buf`; returns the length and the byte offset where each character starts (and
/// the end), or `None` if it doesn't fit.
fn normalise(
    pack: &Pack,
    word: &str,
    buf: &mut [u8; 4 * MAX_TOKEN_CHARS],
    bounds: &mut [u8; MAX_TOKEN_CHARS + 1],
) -> Option<(usize, usize)> {
    let mut len = 0usize;
    let mut chars = 0usize;
    if word.is_ascii() && !pack.ascii_case_overrides {
        // ASCII words (most of them): no combining marks, no apostrophe to rewrite, and
        // lower-casing is one byte operation per letter
        let n = word.len();
        if n > MAX_TOKEN_CHARS {
            return None;
        }
        for (i, &b) in word.as_bytes().iter().enumerate() {
            buf[i] = b.to_ascii_lowercase();
            bounds[i] = i as u8;
        }
        bounds[n] = n as u8;
        return Some((n, n));
    }
    let bytes = word.as_bytes();
    let mut i = 0usize;
    while i < bytes.len() {
        let b = bytes[i];
        if b < 0x80 && !pack.ascii_case_overrides {
            // An ASCII byte in a mixed word: no combining mark, no apostrophe rewrite
            if chars == MAX_TOKEN_CHARS || len + 1 > buf.len() {
                return None;
            }
            bounds[chars] = len as u8;
            buf[len] = b.to_ascii_lowercase();
            len += 1;
            chars += 1;
            i += 1;
            continue;
        }
        let c = word[i..].chars().next()?;
        i += c.len_utf8();
        if !c.is_ascii()
            && matches!(c as u32, 0x0300..=0x036F | 0x1AB0..=0x1AFF | 0x1DC0..=0x1DFF | 0x20D0..=0x20FF | 0xFE20..=0xFE2F)
        {
            continue;
        }
        let c = if c == '\u{2019}' { '\'' } else { pack.lower(c) };
        if chars == MAX_TOKEN_CHARS || len + c.len_utf8() > buf.len() {
            return None;
        }
        bounds[chars] = len as u8;
        c.encode_utf8(&mut buf[len..]);
        len += c.len_utf8();
        chars += 1;
    }
    bounds[chars] = len as u8;
    Some((len, chars))
}

/// Whether a rare or unknown token (`own`: its log10 P, or -inf) becomes a much more
/// frequent word when one of its letters moves one place in the alphabet (a-z, or а-я):
/// the signature of a cipher key with one letter off by one (`romethinf` for `something`,
/// `shem` for `them`), which the rest of the text doesn't give away.
fn is_near_miss(
    pack: &Pack,
    word: &str,
    own: f32,
    buf: &mut [u8; 4 * MAX_TOKEN_CHARS],
    bounds: &mut [u8; MAX_TOKEN_CHARS + 1],
) -> bool {
    let Some((len, chars)) = normalise(pack, word, buf, bounds) else {
        return false;
    };
    let need = own + NEAR_MISS_GAIN;
    for i in 0..chars {
        let (s, e) = (bounds[i] as usize, bounds[i + 1] as usize);
        let c = if buf[s] < 0x80 {
            buf[s] as char
        } else {
            match core::str::from_utf8(&buf[s..e])
                .ok()
                .and_then(|x| x.chars().next())
            {
                Some(c) => c,
                None => continue,
            }
        };
        for delta in [1i32, -1] {
            let shifted = match c {
                'a'..='z' => char::from_u32(
                    ((c as u32 - 'a' as u32) as i32 + delta).rem_euclid(26) as u32 + 'a' as u32,
                ),
                '\u{430}'..='\u{44F}' => char::from_u32(
                    ((c as u32 - 0x430) as i32 + delta).rem_euclid(32) as u32 + 0x430,
                ),
                _ => None,
            };
            let Some(d) = shifted else { continue };
            let mut tmp = [0u8; 4];
            let enc = d.encode_utf8(&mut tmp).as_bytes();
            if enc.len() != e - s {
                continue;
            }
            let h = fnv1a(fnv1a(fnv1a(FNV_OFFSET, &buf[..s]), enc), &buf[e..len]);
            if pack.word_logp(mix(h)).is_some_and(|lp| lp >= need) {
                return true;
            }
        }
    }
    false
}

/// log10 P of `word` (one word, any case) in the pack's word list, if it is there.
pub(crate) fn word_logp(pack: &Pack, word: &str) -> Option<f32> {
    let mut buf = [0u8; 4 * MAX_TOKEN_CHARS];
    let mut bounds = [0u8; MAX_TOKEN_CHARS + 1];
    let (len, _) = normalise(pack, word.trim(), &mut buf, &mut bounds)?;
    if len == 0 {
        return None;
    }
    pack.word_logp(mix(fnv1a(FNV_OFFSET, &buf[..len])))
}

/// Word evidence of a long run of Han or kana, window by window (a window may cut a word:
/// at most one per window).
fn cjk_windows(pack: &Pack, word: &str, segment: bool, budget: &mut u32) -> (WordEvidence, u32) {
    let mut buf = [0u8; 4 * MAX_TOKEN_CHARS];
    let mut bounds = [0u8; MAX_TOKEN_CHARS + 1];
    let mut out = WordEvidence {
        logp: 0.0,
        known: 0,
        whole: None,
    };
    let mut read = 0u32;
    let mut rest = word;
    while !rest.is_empty() {
        let end = rest
            .char_indices()
            .nth(CJK_WINDOW_CHARS)
            .map_or(rest.len(), |(i, _)| i);
        let (window, after) = rest.split_at(end);
        let letters = window.chars().filter(|&c| crate::lang::is_alpha(c)).count() as u32;
        if segment && letters > *budget {
            break;
        }
        let w = word_evidence(
            pack,
            window,
            false,
            false,
            budget,
            Some(letters),
            &mut buf,
            &mut bounds,
        );
        out.logp += w.logp;
        out.known += w.known;
        read += letters;
        rest = after;
    }
    (out, read)
}

/// What the word model says about one token.
struct WordEvidence {
    /// log10 score: the word's, or its best split's, or `lambda` per letter.
    logp: f32,
    /// Letters inside known words.
    known: u32,
    /// log10 P of the whole token, if it is a known word.
    whole: Option<f32>,
}

/// The word model's evidence for one token. In spaced text, only long tokens are split
/// into words, and only a split without unknown letters counts. `letters`: the token's
/// letters, if the caller knows them (it does for a whole token).
#[allow(clippy::too_many_arguments)]
fn word_evidence(
    pack: &Pack,
    word: &str,
    apostrophe: bool,
    spaced: bool,
    budget: &mut u32,
    letters: Option<u32>,
    buf: &mut [u8; 4 * MAX_TOKEN_CHARS],
    bounds: &mut [u8; MAX_TOKEN_CHARS + 1],
) -> WordEvidence {
    let letters = letters
        .unwrap_or_else(|| word.chars().filter(|&c| crate::lang::is_alpha(c)).count() as u32);
    let unknown = WordEvidence {
        logp: pack.lambda * letters as f32,
        known: 0,
        whole: None,
    };
    // ASCII words (most of them): hash while lower-casing, no copy; only a word that isn't
    // listed needs the normalised buffers for the suffix and segmentation paths
    let (len, chars) = if word.is_ascii() && !pack.ascii_case_overrides {
        let n = word.len();
        if n > MAX_TOKEN_CHARS {
            return unknown;
        }
        let h = fnv1a_lower_ascii(FNV_OFFSET, word.as_bytes());
        if let Some(lp) = pack.word_logp(mix(h)) {
            return WordEvidence {
                logp: lp,
                known: letters,
                whole: Some(lp),
            };
        }
        for (i, &b) in word.as_bytes().iter().enumerate() {
            buf[i] = b.to_ascii_lowercase();
            bounds[i] = i as u8;
        }
        bounds[n] = n as u8;
        (n, n)
    } else {
        let r = normalise(pack, word, buf, bounds);
        let Some((len, chars)) = r else {
            return unknown;
        };
        if let Some(lp) = pack.word_logp(mix(fnv1a(FNV_OFFSET, &buf[..len]))) {
            return WordEvidence {
                logp: lp,
                known: letters,
                whole: Some(lp),
            };
        }
        (len, chars)
    };
    let bytes = &buf[..len];
    if apostrophe {
        // `l'aube` -> `l` + `aube`, `rock'n'roll` -> `rock` + `n` + `roll`
        let (mut lp, mut k) = (0f32, 0u32);
        for part in bytes.split(|&b| b == b'\'') {
            let n = core::str::from_utf8(part)
                .map(|p| p.chars().count())
                .unwrap_or(0) as u32;
            if n == 0 {
                continue;
            }
            match pack.word_logp(mix(fnv1a(FNV_OFFSET, part))) {
                Some(p) => {
                    lp += p;
                    k += n;
                }
                None => lp += pack.lambda * n as f32,
            }
        }
        return WordEvidence {
            logp: lp,
            known: k,
            whole: None,
        };
    }
    if let Some(lp) = with_suffix(pack, bytes, &bounds[..=chars]) {
        return WordEvidence {
            logp: lp,
            known: letters,
            whole: Some(lp),
        };
    }
    let min = if spaced {
        SEGMENT_MIN_LETTERS_SPACED
    } else {
        u32::from(pack.seg_min_letters.max(2))
    };
    let gate = SEGMENT_MIN_NGRAM - (rank_offset(pack) - REFERENCE_RANK_OFFSET);
    let tn = if letters >= min && letters <= *budget {
        token_ngram(pack, word)
    } else {
        f32::NEG_INFINITY
    };
    if letters >= min && letters <= *budget && tn >= gate {
        *budget -= letters;
        let (lp, k) = segment(pack, buf, bounds, chars);
        if !spaced || k >= letters {
            return WordEvidence {
                logp: lp,
                known: k,
                whole: None,
            };
        }
    }
    unknown
}

/// The best log10 score of a normalised token as a listed word with one of the pack's
/// suffixes, if it is one. `bounds`: where each character starts, and the end.
fn with_suffix(pack: &Pack, token: &[u8], bounds: &[u8]) -> Option<f32> {
    let suffixes = pack.suffixes.as_ref()?;
    let chars = bounds.len() - 1;
    let first = suffixes
        .min_stem
        .max(chars.saturating_sub(suffixes.max_chars));
    (first..chars)
        .map(|i| token.split_at(usize::from(bounds[i])))
        .filter(|(_, suffix)| suffixes.contains(suffix))
        .filter_map(|(stem, _)| pack.word_logp(mix(fnv1a(FNV_OFFSET, stem))))
        .reduce(f32::max)
        .map(|lp| lp + suffixes.cost)
}

/// The best split of a normalised token into known words and unknown letters (each at the
/// pack's `lambda`): its log10 score and the letters inside known words.
fn segment(pack: &Pack, buf: &[u8], bounds: &[u8; MAX_TOKEN_CHARS + 1], n: usize) -> (f32, u32) {
    let mut best = [f32::NEG_INFINITY; MAX_TOKEN_CHARS + 1];
    let mut known = [0u16; MAX_TOKEN_CHARS + 1];
    best[0] = 0.0;
    let max_word = pack.max_word_chars as usize;
    for j in 0..n {
        let here = best[j];
        if here == f32::NEG_INFINITY {
            continue;
        }
        let unknown = here + pack.lambda;
        if unknown > best[j + 1] {
            best[j + 1] = unknown;
            known[j + 1] = known[j];
        }
        let mut h = FNV_OFFSET;
        for e in j + 1..=(j + max_word).min(n) {
            h = fnv1a(h, &buf[bounds[e - 1] as usize..bounds[e] as usize]);
            if let Some(lp) = pack.word_logp(mix(h)) {
                let cand = here + lp;
                if cand > best[e] {
                    best[e] = cand;
                    known[e] = known[j] + (e - j) as u16;
                }
            }
        }
    }
    (best[n], u32::from(known[n]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn log10_without_libm() {
        for n in [1u32, 2, 10, 26, 33, 100, 999] {
            let want = (n as f64).log10() as f32;
            assert!(
                (log10_int(n) - want).abs() < 1e-3,
                "{n}: {} vs {want}",
                log10_int(n)
            );
        }
    }
}

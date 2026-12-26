//! The language-independent pass over a text: where its words are, which tokens are
//! identifiers (neutral evidence), and the counts the classifier's shape features use.
//!
//! One pass over the characters, no allocation except the token list.

use alloc::string::String;
use alloc::vec::Vec;

use crate::lang::script;

/// Only the first this many bytes of a text are looked at (cut at a character boundary):
/// a longer prefix doesn't change the answer, and it bounds the time per check.
pub(crate) const MAX_BYTES: usize = 4096;

/// How the letters of a token are cased.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Case {
    /// A script without case (Han, kana, Hangul, ...).
    None,
    Lower,
    Upper,
    /// Capitals that each start a lower-case run (`Hello`, `GitHub`, `iPhone`, `McDonald`),
    /// an acronym's plural (`URLs`), or long words run together in alternating case
    /// (`hiTHEREwelcome`).
    Mixed,
    /// Cased like no written word: `hHeREoUtHo`, `baLL`, `ThE`. Ciphers that only change
    /// letters keep the random case of mixed-case input such as Base64.
    Odd,
}

/// A word token: a run of letters (with in-word apostrophes and combining marks) inside a
/// whitespace-separated chunk that isn't an identifier.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Tok {
    /// Byte range in the text.
    pub start: u32,
    pub end: u32,
    /// Letters in it.
    pub letters: u16,
    /// Script of its letters (`script::*`); Han and kana runs are one token.
    pub script: u8,
    /// Index of its whitespace-separated chunk: tokens of one chunk are written together.
    pub chunk: u16,
    /// Whether it has an in-word apostrophe (`don't`, `l'aube`).
    pub apostrophe: bool,
    /// Whether it has no upper-case letter.
    pub lower: bool,
}

impl Tok {
    const EMPTY: Tok = Tok {
        start: 0,
        end: 0,
        letters: 0,
        script: 0,
        chunk: 0,
        apostrophe: false,
        lower: false,
    };
}

/// Tokens of a text: the first [`INLINE_TOKS`] in the struct, the rest in a `Vec` (long
/// texts only), so that a check of ordinary length doesn't allocate.
pub(crate) struct Toks {
    inline: [Tok; INLINE_TOKS],
    len: usize,
    spill: Vec<Tok>,
}

/// Tokens kept without allocating: enough for a text of a few hundred characters.
const INLINE_TOKS: usize = 48;

impl Toks {
    fn new() -> Toks {
        Toks {
            inline: [Tok::EMPTY; INLINE_TOKS],
            len: 0,
            spill: Vec::new(),
        }
    }

    #[inline]
    fn push(&mut self, t: Tok) {
        if self.len < INLINE_TOKS {
            self.inline[self.len] = t;
        } else {
            if self.spill.is_empty() {
                self.spill.extend_from_slice(&self.inline);
            }
            self.spill.push(t);
        }
        self.len += 1;
    }

    #[inline]
    fn as_slice(&self) -> &[Tok] {
        if self.spill.is_empty() {
            &self.inline[..self.len]
        } else {
            &self.spill
        }
    }
}

impl core::ops::Deref for Toks {
    type Target = [Tok];
    #[inline]
    fn deref(&self) -> &[Tok] {
        self.as_slice()
    }
}

/// What the pass found.
pub(crate) struct Analysis<'a> {
    /// The text looked at (at most [`MAX_BYTES`]).
    pub text: &'a str,
    pub toks: Toks,
    /// Characters, and those that aren't whitespace.
    pub chars: u32,
    pub nonspace: u32,
    /// Letters in word tokens.
    pub letters: u32,
    /// Whitespace-separated chunks: all, identifiers (URLs, emails, numbers, hashes, CTF
    /// flags ...), the identifiers among them that can't be anything else
    /// ([`Identifier::Certain`]) and their characters, and the chunks with words.
    pub chunks: u32,
    pub neutral_chunks: u32,
    pub certain_chunks: u32,
    pub certain_chars: u32,
    pub word_chunks: u32,
    /// Outside identifiers: writing punctuation (`.,!?'"-()` ...), symbols decoders put in
    /// their output but writing hardly uses (`\^[]{}|~=<>%*+` and backtick), and any other
    /// symbol (`©`, `¤`, U+FFFD, emoji).
    pub punct: u32,
    pub decoder_symbols: u32,
    pub symbols: u32,
    /// Control characters other than tab, line feed, carriage return, vertical tab and form
    /// feed: bytes from a wrong decoding, never writing.
    pub controls: u32,
    /// Word tokens in a cased script, and how many of them are [`Case::Odd`].
    pub cased: u32,
    pub odd_case: u32,
    /// Square or curly brackets that don't balance (outside certain identifiers).
    pub unbalanced: bool,
    /// Letters in upper and in lower case, in word tokens.
    pub upper_letters: u32,
    pub lower_letters: u32,
    /// Characters of the chunks that aren't identifiers, plus one space between each two:
    /// the length the calibration buckets by, so identifiers don't move a text to another
    /// length bucket.
    pub content_chars: u32,
    /// Letters of cased scripts (Latin, Cyrillic, Greek) in word tokens, how many different
    /// ones (case-folded), and how often the most frequent one occurs.
    pub cased_letters: u32,
    pub distinct_cased: u32,
    pub top_cased: u32,
    /// Word tokens equal (case-folded) to one of the two before them: `NO NO NO NO`.
    pub repeats: u32,
    /// Whether the letters of the word tokens, case-folded and run together, repeat a unit
    /// of at most `PERIOD_MAX` letters three times or more (`INININ`, `prepreprepre`, `and
    /// the and the and the`), or twice when the unit is two words or more (`is the is
    /// the`).
    pub periodic: bool,
    /// Letters of word tokens per script (indexed by `script::index`).
    pub script_letters: [u32; script::COUNT],
    /// Chunks that look like a key without a digit ([`is_letter_key`]), and their letters.
    letter_keys: u32,
    letter_key_letters: u32,
    /// ASCII digits, in chunks without Han, kana or Hangul.
    digits: u32,
    /// Whether the text has half-width katakana or its punctuation ([`fold_half_width`]).
    pub half_width: bool,
}

impl<'a> Analysis<'a> {
    #[inline]
    fn new(text: &'a str) -> Analysis<'a> {
        Analysis {
            text,
            toks: Toks::new(),
            chars: 0,
            nonspace: 0,
            letters: 0,
            chunks: 0,
            neutral_chunks: 0,
            certain_chunks: 0,
            certain_chars: 0,
            word_chunks: 0,
            punct: 0,
            decoder_symbols: 0,
            symbols: 0,
            controls: 0,
            cased: 0,
            odd_case: 0,
            unbalanced: false,
            upper_letters: 0,
            lower_letters: 0,
            content_chars: 0,
            cased_letters: 0,
            distinct_cased: 0,
            top_cased: 0,
            repeats: 0,
            periodic: false,
            script_letters: [0; script::COUNT],
            letter_keys: 0,
            letter_key_letters: 0,
            digits: 0,
            half_width: false,
        }
    }

    /// The word tokens' letters' scripts that make up at least half of them, as flags.
    pub fn main_scripts(&self) -> u8 {
        let mut flags = 0u8;
        for (i, &n) in self.script_letters.iter().enumerate() {
            if n > 0 && n * 2 >= self.letters {
                flags |= 1 << i;
            }
        }
        // A Han, kana or Hangul character carries about as much as a short word: against the
        // other letters each counts CJK_WEIGHT times, so that Chinese, Japanese or Korean with
        // Latin names and terms in it (`ACMおよびAAAIのフェロー、Google研究本部長(Director of
        // Research)を務めている。`) still gets candidates of its script. The other scripts keep
        // the plain majority above. Japanese mixes Han and kana: together they count.
        let han = self.script_letters[script::index(script::HAN)];
        let kana = self.script_letters[script::index(script::KANA)];
        let hangul = self.script_letters[script::index(script::HANGUL)];
        let weighted = |n: u32| n > 0 && CJK_WEIGHT * n >= self.letters - n;
        if kana > 0 && weighted(han + kana) {
            flags |= script::HAN | script::KANA;
        }
        if weighted(han) {
            flags |= script::HAN;
        }
        if weighted(hangul) {
            flags |= script::HANGUL;
        }
        flags
    }

    /// The word tokens' letters in `scripts` (flags), a Han, kana or Hangul character counted
    /// CJK_WEIGHT times.
    pub fn weighted_letters(&self, scripts: u8) -> u32 {
        const CJK: u8 = script::HAN | script::KANA | script::HANGUL;
        self.script_letters
            .iter()
            .enumerate()
            .filter(|(i, _)| scripts & (1 << i) != 0)
            .map(|(i, &n)| {
                if CJK & (1 << i) != 0 {
                    CJK_WEIGHT * n
                } else {
                    n
                }
            })
            .sum()
    }
}

/// See [`Analysis::main_scripts`].
const CJK_WEIGHT: u32 = 3;

/// ASCII whitespace, as `char::is_whitespace` has it.
#[inline]
fn is_ascii_space(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | 0x0b | 0x0c | b'\r')
}

#[inline]
fn is_combining_mark(c: char) -> bool {
    !c.is_ascii()
        && matches!(c as u32, 0x0300..=0x036F | 0x1AB0..=0x1AFF | 0x1DC0..=0x1DFF | 0x20D0..=0x20FF | 0xFE20..=0xFE2F)
}

#[inline]
fn is_apostrophe(c: char) -> bool {
    c == '\'' || c == '\u{2019}'
}

/// Writing punctuation: what separates and quotes words in prose, in any of the scripts.
#[inline]
fn is_writing_punct(c: char) -> bool {
    if c.is_ascii() {
        return matches!(
            c,
            '.' | ','
                | '!'
                | '?'
                | ';'
                | ':'
                | '\''
                | '"'
                | '-'
                | '('
                | ')'
                | '/'
                | '&'
                | '_'
                | '#'
                | '@'
        );
    }
    matches!(
        c,
        '\u{2010}'..='\u{2027}' // dashes, quotes, bullets, ellipsis
            | '\u{2039}' | '\u{203A}' // ‹ ›
            | '«' | '»' | '¿' | '¡' | '·' | '§'
            | '\u{3001}'..='\u{3003}' // 、。〃
            | '\u{3008}'..='\u{3011}' // 〈〉《》「」『』【】
            | '\u{3014}'..='\u{301F}'
            | '\u{30FB}' // ・
            | '\u{FF01}'..='\u{FF0F}' // fullwidth ！＂＃...／
            | '\u{FF1A}'..='\u{FF20}'
            | '\u{FF5E}' | '\u{FF61}'..='\u{FF65}'
    )
}

#[inline]
fn is_decoder_symbol(c: char) -> bool {
    if c.is_ascii() {
        return matches!(
            c,
            '\\' | '^'
                | '['
                | ']'
                | '{'
                | '}'
                | '|'
                | '~'
                | '='
                | '<'
                | '>'
                | '%'
                | '*'
                | '+'
                | '`'
        );
    }
    false
}

/// Edge characters stripped from a chunk before asking whether it is an identifier.
#[inline]
fn is_edge(c: char) -> bool {
    if c.is_ascii() {
        return matches!(
            c,
            '"' | '\'' | '(' | ')' | '[' | ']' | '<' | '>' | ',' | '.' | ';' | ':' | '!' | '?'
        );
    }
    matches!(
        c,
        '\u{2018}'
            ..='\u{201F}'
                | '«'
                | '»'
                | '\u{3001}'
                | '\u{3002}'
                | '\u{FF0C}'
                | '\u{FF01}'
                | '\u{FF1F}'
    )
}

/// Whether a chunk is an identifier: neutral evidence, neither language nor junk
/// (docs/design.md, "The boundary with pyWhat").
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Identifier {
    No,
    /// It has a digit or another mark of one, but junk has such chunks by accident too
    /// (`K:6>=:49`): neutral, and its characters and its share of the chunks still count.
    Doubtful,
    /// A number, date, version or address, a URL, an email address, a `@mention`, a
    /// `#hashtag`, a CTF flag, or 16 or more characters of a key: it counts nowhere.
    Certain,
}

/// What a whitespace-separated chunk (edges stripped) is. An identifier is
///
/// * anything with a digit: numbers, dates, times, versions, hashes, keys, leetspeak;
/// * URLs (`://` or a leading `www.`), email addresses, `@mentions` and `#hashtags`;
/// * CTF flags, `prefix{...}`, also after other characters (`flag:HTB{...}`) and with a
///   dash (`HTB-{...}`);
/// * eight or more hex letters (`deadbeefcafe`).
///
/// `cjk`: the chunk has a Han, kana or Hangul character (the caller knows it already).
/// `digits`: the ASCII digits of a chunk that isn't `cjk` are added to it.
pub(crate) fn identifier(s: &str, cjk: bool, digits: &mut u32) -> Identifier {
    use class::{BOTH, DIGIT, HEX, HIGH, KEY, LETTER, NUMBER, OTHER};
    let b = s.as_bytes();
    let found = b.iter().fold(0, |m, &c| m | class::OF[c as usize]);
    let has = |classes: u8| found & classes != 0;
    let only = |classes: u8| found & !classes == 0;
    let hex = b.len() >= 8 && only(DIGIT | HEX);
    // Most chunks are words: every other shape has a digit, one of `.:@{#` or a character
    // outside ASCII
    if b.is_empty() || !(hex || has(DIGIT | NUMBER | OTHER | HIGH)) {
        return Identifier::No;
    }
    // Scripts without spaces between words (Han, kana) and Hangul: a chunk is a whole
    // sentence or phrase, so a number in it (`他工作了6年`, `5년`) doesn't make it an
    // identifier; the number itself is skipped as neutral when the chunk is tokenized
    let mut numeric = false;
    if !cjk {
        if has(DIGIT) {
            *digits += b.iter().filter(|c| c.is_ascii_digit()).count() as u32;
            numeric = true;
        } else {
            numeric = has(HIGH) && s.chars().any(maybe_numeric);
        }
    }
    let scheme = (has(NUMBER) && has(BOTH)).then(|| s.find("://")).flatten();
    let www = b.len() > 4 && b[..4].eq_ignore_ascii_case(b"www.");
    let (mut tag, mut email, mut flag) = (false, None, false);
    if has(OTHER) {
        tag = (b[0] == b'@' || b[0] == b'#') && b.len() > 1;
        email = b
            .iter()
            .position(|&c| c == b'@')
            .filter(|&at| at > 0 && b[at + 1..].contains(&b'.'));
        flag = b
            .iter()
            .position(|&c| c == b'{')
            .is_some_and(|open| is_flag(b, open, cjk));
    }
    if !(numeric || hex || scheme.is_some() || www || tag || email.is_some() || flag) {
        return Identifier::No;
    }
    // The certain ones: their shape is checked closer, since junk has a `#` or an `@` by
    // accident too
    let all = |b: &[u8], more: &[u8]| {
        b.iter()
            .all(|c| c.is_ascii_alphanumeric() || more.contains(c))
    };
    let number = |b: &[u8]| {
        b.iter()
            .all(|&c| class::OF[c as usize] & !(DIGIT | NUMBER | BOTH) == 0)
    };
    if (has(DIGIT) && (number(b) || (b[0] == b'v' && number(&b[1..]))))
        || (b.len() >= CERTAIN_KEY_CHARS && only(DIGIT | HEX | LETTER | BOTH | KEY))
        || www
        || flag
        || scheme.is_some_and(|i| i > 0 && all(&b[..i], b"+.-"))
        || (tag && all(&b[1..], b"_-"))
        || email.is_some_and(|at| all(&b[..at], b"._%+-") && all(&b[at + 1..], b".-"))
    {
        Identifier::Certain
    } else {
        Identifier::Doubtful
    }
}

/// Classes of bytes for [`identifier`], as bit flags.
mod class {
    pub const DIGIT: u8 = 1;
    /// `a-f`, `A-F`; the other ASCII letters are LETTER.
    pub const HEX: u8 = 2;
    pub const LETTER: u8 = 4;
    /// What numbers, dates, times and amounts have besides digits; `+-/` are BOTH.
    pub const NUMBER: u8 = 8;
    /// What keys have besides letters and digits (Base64, URL-safe Base64, UUIDs); `+-/` are
    /// BOTH.
    pub const KEY: u8 = 16;
    pub const BOTH: u8 = 32;
    /// Any other ASCII character.
    pub const OTHER: u8 = 64;
    /// A byte of a character outside ASCII.
    pub const HIGH: u8 = 128;

    pub static OF: [u8; 256] = {
        let mut of = [0u8; 256];
        let mut c = 0usize;
        while c < 256 {
            of[c] = match c as u8 {
                b'0'..=b'9' => DIGIT,
                b'a'..=b'f' | b'A'..=b'F' => HEX,
                b'g'..=b'z' | b'G'..=b'Z' => LETTER,
                b'.' | b',' | b':' | b'%' | b'$' | b'(' | b')' => NUMBER,
                b'=' | b'_' => KEY,
                b'+' | b'-' | b'/' => BOTH,
                0x80.. => HIGH,
                _ => OTHER,
            };
            c += 1;
        }
        of
    };
}

/// An identifier of this many characters, all of a key's alphabet (letters, digits and
/// `+/=_-`), is a key.
const CERTAIN_KEY_CHARS: usize = 16;

/// Whether a chunk without Han, kana or Hangul is an identifier.
fn is_identifier(s: &str) -> bool {
    identifier(s, false, &mut 0) != Identifier::No
}

/// Whether a chunk whose first `{` is at `open` is a CTF flag: it ends with `}`, and a
/// prefix of letters, digits and `_` is all there is before the brace (1 to 25 characters),
/// or stands right before it (2 to 25; a `-` may follow the prefix).
fn is_flag(b: &[u8], open: usize, cjk: bool) -> bool {
    if b[b.len() - 1] != b'}' {
        return false;
    }
    let in_prefix = |c: &u8| c.is_ascii_alphanumeric() || *c == b'_';
    let before = &b[..open];
    if (1..=25).contains(&open) && before[0].is_ascii_alphabetic() && before.iter().all(in_prefix) {
        return true;
    }
    let before = before.strip_suffix(b"-").unwrap_or(before);
    let run = before.iter().rev().take_while(|c| in_prefix(c)).count();
    // A flag glued to Han, kana or Hangul leaves the rest of its chunk to the tokenizer
    (2..=25).contains(&run)
        && !cjk
        && before[before.len() - run..]
            .iter()
            .any(u8::is_ascii_alphabetic)
        && !b[open + 1..].contains(&b'{')
}

/// Whether letters are cased like a key and not like writing: a new case run every three
/// letters or more often, and two capitals in a row somewhere (`camelCaseNames` have none).
#[derive(Default)]
struct KeyCase {
    letters: u32,
    changes: u32,
    doubled: bool,
    prev: Option<bool>,
}

impl KeyCase {
    #[inline]
    fn letter(&mut self, upper: bool) {
        self.letters += 1;
        self.changes += u32::from(self.prev.is_some_and(|p| p != upper));
        self.doubled |= upper && self.prev == Some(true);
        self.prev = Some(upper);
    }

    fn is_key(&self) -> bool {
        self.doubled && self.changes * 3 >= self.letters
    }
}

/// Whether a chunk (edges stripped) is a key or a piece of Base64 that happens to have no
/// digit (`rtuzpDQoPgVdgOrYTrPBxkLm`): 12 or more letters, cased like a key, with nothing
/// but `+/-_` between them and `=` after them.
fn is_letter_key(s: &str) -> bool {
    let b = s.trim_end_matches('=').as_bytes();
    let mut case = KeyCase::default();
    for &c in b {
        if c.is_ascii_alphabetic() {
            case.letter(c.is_ascii_uppercase());
        } else if !matches!(c, b'+' | b'/' | b'-' | b'_') {
            return false;
        }
    }
    case.letters >= LETTER_KEY_MIN && case.is_key()
}

const LETTER_KEY_MIN: u32 = 12;
/// A letter key is an identifier only in a text with this many letters and chunks with words
/// besides its keys: with less, nothing says that the key isn't the text.
const LETTER_KEY_REST: u32 = 8;
const LETTER_KEY_WORDS: u32 = 2;

/// Whether a text that has nothing but identifiers reads as words with numbers in or between
/// them (`meetmeat10atthestation`, `the_quick_brown_fox_1`): 10 letters or more, 4 or more
/// per digit, no mark of a URL, address, flag, escape, path or padding, and not cased like a key.
/// With fewer letters it is a password or a user name more often than a sentence
/// (`football1`).
fn reads_without_digits(text: &str) -> bool {
    let (mut letters, mut digits) = (0u32, 0u32);
    let mut case = KeyCase::default();
    for c in text.chars() {
        if crate::lang::is_alpha(c) {
            letters += 1;
            let (upper, lower) = crate::lang::case_of(c);
            if upper || lower {
                case.letter(upper);
            }
        } else if matches!(c, '@' | '{' | '%' | '#' | '&' | '\\' | '=') {
            return false;
        } else if c.is_numeric() {
            digits += 1;
        }
    }
    letters >= WITHOUT_DIGITS_LETTERS
        && letters >= LETTERS_PER_DIGIT * digits
        && !case.is_key()
        && !text.contains("://")
        && !text.contains("www.")
}

const WITHOUT_DIGITS_LETTERS: u32 = 10;
const LETTERS_PER_DIGIT: u32 = 4;

/// Whether `text` has a character that [`fold_half_width`] rewrites.
pub(crate) fn has_half_width(text: &str) -> bool {
    !text.is_ascii() && text.chars().any(|c| HALF_WIDTH.contains(&(c as u32)))
}

/// Half-width katakana, its punctuation and its two sound marks.
const HALF_WIDTH: core::ops::RangeInclusive<u32> = 0xFF61..=0xFF9F;

/// `text` with half-width katakana and its punctuation (U+FF61..U+FF9F) as the usual
/// full-width ones, a sound mark joined to the letter it belongs to: `ﾊﾟｽﾜｰﾄﾞ` is
/// `パスワード`.
pub(crate) fn fold_half_width(text: &str) -> String {
    /// U+FF61..U+FF9D, in order.
    const FULL: [char; 61] = [
        '。', '「', '」', '、', '・', 'ヲ', 'ァ', 'ィ', 'ゥ', 'ェ', 'ォ', 'ャ', 'ュ', 'ョ', 'ッ',
        'ー', 'ア', 'イ', 'ウ', 'エ', 'オ', 'カ', 'キ', 'ク', 'ケ', 'コ', 'サ', 'シ', 'ス', 'セ',
        'ソ', 'タ', 'チ', 'ツ', 'テ', 'ト', 'ナ', 'ニ', 'ヌ', 'ネ', 'ノ', 'ハ', 'ヒ', 'フ', 'ヘ',
        'ホ', 'マ', 'ミ', 'ム', 'メ', 'モ', 'ヤ', 'ユ', 'ヨ', 'ラ', 'リ', 'ル', 'レ', 'ロ', 'ワ',
        'ン',
    ];
    let mut out = String::with_capacity(text.len());
    // The letter before, if it was half-width and has no mark yet
    let mut before = None;
    for c in text.chars() {
        let u = c as u32;
        if (0xFF61..=0xFF9D).contains(&u) {
            let full = FULL[(u - 0xFF61) as usize];
            out.push(full);
            before = Some(full);
            continue;
        }
        let mark = match u {
            0xFF9E => 1,
            0xFF9F => 2,
            _ => {
                out.push(c);
                before = None;
                continue;
            }
        };
        // In Unicode the voiced letter follows the plain one, and the half-voiced one that
        let voiced = match before.take() {
            Some('ウ') if mark == 1 => Some('ヴ'),
            Some(k @ ('カ'..='ヂ' | 'ツ'..='ド')) if mark == 1 => char::from_u32(k as u32 + 1),
            Some(k @ 'ハ'..='ポ') => char::from_u32(k as u32 + mark),
            _ => None,
        };
        if let Some(v) = voiced {
            out.pop();
            out.push(v);
        } else {
            out.push(if mark == 1 { '゛' } else { '゜' });
        }
    }
    out
}

/// Whether `c` is a numeric character, for the identifier test: Latin-1 letters, Latin
/// Extended, Greek and Cyrillic (U+00C0..U+052F) have none, and no ASCII digit is left
/// by the time this is asked, so only the rest needs the Unicode lookup.
#[inline]
fn maybe_numeric(c: char) -> bool {
    let u = c as u32;
    if u < 0x80 || (0xC0..=0x52F).contains(&u) {
        return false;
    }
    c.is_numeric()
}

/// Case tracking for one token.
#[derive(Default)]
struct CaseState {
    upper: u16,
    lower: u16,
    /// An upper-case letter followed by another, or ending the token after lower case.
    bad_pairs: u16,
    prev_upper: bool,
    last_upper: bool,
    /// Case runs and whether one of them (other than the first) is a single letter.
    run_len: u16,
    short_run: bool,
    runs: u16,
}

impl CaseState {
    #[inline]
    fn letter(&mut self, c: char) {
        let (up, low) = crate::lang::case_of(c);
        if !up && !low {
            return;
        }
        if up {
            if self.prev_upper {
                self.bad_pairs += 1;
            }
            self.upper += 1;
        } else {
            self.lower += 1;
        }
        if self.upper + self.lower > 1 && up != self.last_upper {
            if self.run_len == 1 && self.runs > 0 {
                self.short_run = true;
            }
            self.runs += 1;
            self.run_len = 0;
        }
        self.run_len += 1;
        self.prev_upper = up;
        self.last_upper = up;
    }

    fn finish(&self, letters: u16, last_is_s: bool) -> Case {
        if self.upper == 0 && self.lower == 0 {
            return Case::None;
        }
        if self.upper == 0 {
            return Case::Lower;
        }
        if self.lower == 0 {
            return Case::Upper;
        }
        // `URLs`: an acronym's plural
        if self.lower == 1 && last_is_s && self.upper + 1 == letters {
            return Case::Upper;
        }
        let ends_upper = self.last_upper;
        if self.bad_pairs == 0 && !ends_upper {
            return Case::Mixed;
        }
        // Words run together in alternating case: every run (but the first) 2+ letters
        let last_short = self.run_len == 1 && self.runs > 0;
        if letters >= 12 && !self.short_run && !last_short {
            return Case::Mixed;
        }
        Case::Odd
    }
}

/// What a pass over a text takes for an identifier.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Pass {
    /// What [`identifier`] says.
    First,
    /// Nothing: the text is words with numbers in or between them.
    WithoutDigits,
    /// Letter keys ([`is_letter_key`]) as well.
    LetterKeys,
}

/// What `f` makes of the analysis of `text`, half-width katakana read as the usual one.
pub(crate) fn analyzed<R>(text: &str, f: impl FnOnce(&Analysis<'_>) -> R) -> R {
    let a = analyze(text);
    if a.half_width {
        return f(&analyze(&fold_half_width(a.text)));
    }
    f(&a)
}

/// Runs the pass over `text`, and a second one for the two kinds of text that only the whole
/// tells: nothing but identifiers that read as words with numbers in them, and ordinary
/// words with a key without a digit.
#[inline]
pub(crate) fn analyze(text: &str) -> Analysis<'_> {
    let mut a = Analysis::new(cut(text));
    run(&mut a, Pass::First);
    if let Some(pass) = second_pass(&a) {
        a = Analysis::new(a.text);
        run(&mut a, pass);
    }
    a
}

/// See [`analyze`].
#[inline]
fn second_pass(a: &Analysis<'_>) -> Option<Pass> {
    if a.letters == 0 {
        // The letters can't be enough: most hashes and numbers stop at the comparison
        let words = a.digits > 0
            && a.controls == 0
            && a.chars >= (LETTERS_PER_DIGIT + 1) * a.digits
            && reads_without_digits(a.text);
        return words.then_some(Pass::WithoutDigits);
    }
    let keys = a.letter_keys > 0
        && a.odd_case <= 1 + a.word_chunks / 4
        && a.letters - a.letter_key_letters >= LETTER_KEY_REST
        && a.word_chunks - a.letter_keys >= LETTER_KEY_WORDS;
    keys.then_some(Pass::LetterKeys)
}

/// The part of `text` that is looked at.
fn cut(text: &str) -> &str {
    let mut end = text.len().min(MAX_BYTES);
    while !text.is_char_boundary(end) {
        end -= 1;
    }
    &text[..end]
}

/// One pass over `a.text`; `a` is new.
fn run(a: &mut Analysis<'_>, pass: Pass) {
    let text = a.text;
    let mut variety = Variety::default();
    let mut periodic = Periodic::default();
    let (mut content_chunks, mut content_sum) = (0u32, 0u32);
    let (mut square, mut curly) = (0i32, 0i32);
    // One pass: a chunk is a run of non-whitespace characters. Its characters, brackets,
    // control characters and whether it has Han, kana or Hangul are counted as it goes by.
    let mut start = usize::MAX;
    let (mut chunk_chars, mut controls) = (0u32, 0u32);
    let (mut sq, mut cu) = (0i32, 0i32);
    let mut cjk = false;
    macro_rules! finish {
        ($end:expr) => {{
            a.chars += chunk_chars;
            a.controls += controls;
            let chunk_index = a.chunks.min(u16::MAX as u32) as u16;
            a.chunks += 1;
            let chunk = &text[start..$end];
            let core = chunk.trim_matches(is_edge);
            let mut kind = match pass {
                Pass::WithoutDigits => Identifier::No,
                _ => identifier(core, cjk, &mut a.digits),
            };
            if pass == Pass::LetterKeys && kind == Identifier::No && is_letter_key(core) {
                kind = if core.len() >= CERTAIN_KEY_CHARS {
                    Identifier::Certain
                } else {
                    Identifier::Doubtful
                };
            }
            a.nonspace += chunk_chars;
            if kind == Identifier::Certain {
                a.certain_chunks += 1;
                a.certain_chars += chunk_chars;
            } else {
                square += sq;
                curly += cu;
            }
            if kind != Identifier::No {
                a.neutral_chunks += 1;
            } else {
                content_chunks += 1;
                content_sum += chunk_chars;
                let (odd_before, letters_before) = (a.odd_case, a.letters);
                tokenize_chunk(
                    text,
                    start,
                    $end,
                    chunk_index,
                    cjk,
                    a,
                    &mut variety,
                    &mut periodic,
                );
                if a.odd_case > odd_before && is_letter_key(core) {
                    a.letter_keys += 1;
                    a.letter_key_letters += a.letters - letters_before;
                }
            }
        }};
    }
    // One pass over the bytes: ASCII (most text) is handled without decoding, and a
    // non-ASCII byte decodes the character it starts
    let bytes = text.as_bytes();
    let mut i = 0usize;
    while i < bytes.len() {
        let b = bytes[i];
        if b < 0x80 {
            if is_ascii_space(b) {
                if start != usize::MAX {
                    finish!(i);
                    start = usize::MAX;
                }
                a.chars += 1;
                i += 1;
                continue;
            }
            if start == usize::MAX {
                start = i;
                chunk_chars = 0;
                controls = 0;
                sq = 0;
                cu = 0;
                cjk = false;
            }
            chunk_chars += 1;
            match b {
                b'[' => sq += 1,
                b']' => sq -= 1,
                b'{' => cu += 1,
                b'}' => cu -= 1,
                _ => {}
            }
            if (b < 0x20 || b == 0x7f) && !matches!(b, b'\t' | b'\n' | b'\r' | 0x0b | 0x0c) {
                controls += 1;
            }
            i += 1;
            continue;
        }
        let d = text[i..].chars().next().unwrap_or('\u{fffd}');
        let u = d as u32;
        if (0x3040..=0x30FF).contains(&u)
            || (0x3400..=0x4DBF).contains(&u)
            || (0x4E00..=0x9FFF).contains(&u)
            || (0xAC00..=0xD7A3).contains(&u)
        {
            // Han, kana or Hangul: never whitespace or a control character, and the chunk
            // is a CJK one
            if start == usize::MAX {
                start = i;
                chunk_chars = 0;
                controls = 0;
                sq = 0;
                cu = 0;
            }
            chunk_chars += 1;
            cjk = true;
            i += d.len_utf8();
            continue;
        }
        if (0xC0..=0x17F).contains(&u) || (0x400..=0x45F).contains(&u) {
            // Latin-1, Latin Extended-A or Cyrillic: never whitespace or a control char
            if start == usize::MAX {
                start = i;
                chunk_chars = 0;
                controls = 0;
                sq = 0;
                cu = 0;
                cjk = false;
            }
            chunk_chars += 1;
            i += d.len_utf8();
            continue;
        }
        if d.is_whitespace() {
            if start != usize::MAX {
                finish!(i);
                start = usize::MAX;
            }
            a.chars += 1;
            i += d.len_utf8();
            continue;
        }
        if start == usize::MAX {
            start = i;
            chunk_chars = 0;
            controls = 0;
            sq = 0;
            cu = 0;
            cjk = false;
        }
        chunk_chars += 1;
        match d {
            '[' => sq += 1,
            ']' => sq -= 1,
            '{' => cu += 1,
            '}' => cu -= 1,
            _ => {}
        }
        if d.is_control() && !matches!(d, '\t' | '\n' | '\r' | '\u{b}' | '\u{c}') {
            controls += 1;
        }
        if !cjk && matches!(script::of(d), script::HAN | script::KANA | script::HANGUL) {
            cjk = true;
        }
        a.half_width |= HALF_WIDTH.contains(&u);
        i += d.len_utf8();
    }
    if start != usize::MAX {
        finish!(text.len());
    }
    a.unbalanced = square != 0 || curly != 0;
    a.content_chars = content_sum + content_chunks.saturating_sub(1);
    a.distinct_cased = variety.distinct;
    a.top_cased = variety.top;
    a.repeats = count_repeats(a);
    a.periodic = periodic.periodic();
}

/// See [`Analysis::periodic`].
pub(crate) const PERIOD_MAX: usize = 6;
/// Only the first this many letters are looked at for periodicity.
const PERIOD_LETTERS: usize = 256;

/// [`Analysis::periodic`], tracked as the letters go by: the last `PERIOD_MAX` case-folded
/// letters, which periods still match, and the token of each of the first `PERIOD_MAX`
/// letters.
struct Periodic {
    ring: [char; PERIOD_MAX + 2],
    first_tok: [u16; PERIOD_MAX],
    n: usize,
    ok: u8,
}

impl Default for Periodic {
    fn default() -> Self {
        Periodic {
            ring: ['\0'; PERIOD_MAX + 2],
            first_tok: [0; PERIOD_MAX],
            n: 0,
            ok: (1 << PERIOD_MAX) - 1,
        }
    }
}

impl Periodic {
    #[inline]
    fn letter(&mut self, folded: char, tok: u16) {
        // No period matches any more: nothing later can make one match again
        if self.ok == 0 {
            return;
        }
        let n = self.n;
        if n == PERIOD_LETTERS {
            return;
        }
        if n < PERIOD_MAX {
            self.first_tok[n] = tok;
        }
        let m = PERIOD_MAX + 2;
        self.ring[n % m] = folded;
        let mut ok = self.ok;
        let mut bits = ok;
        while bits != 0 {
            let p = bits.trailing_zeros() as usize + 1;
            bits &= bits - 1;
            if n >= p && folded != self.ring[(n - p) % m] {
                ok &= !(1 << (p - 1));
            }
        }
        self.ok = ok;
        self.n = n + 1;
    }

    fn periodic(&self) -> bool {
        let n = self.n;
        (1..=PERIOD_MAX).any(|p| {
            // Three periods, or two of a unit of two or more words (`is the is the`, not
            // `very very`)
            let enough = n >= 3 * p || (n >= 2 * p && self.first_tok[p - 1] != self.first_tok[0]);
            enough && self.ok & (1 << (p - 1)) != 0
        })
    }
}

/// The case-folded letters of cased scripts: counts for a–z and for up to 16 others, how
/// many different ones, and the count of the most frequent.
#[derive(Default)]
struct Variety {
    ascii: [u16; 26],
    other: [(u32, u16); 16],
    n_other: usize,
    distinct: u32,
    top: u32,
}

impl Variety {
    /// `c`: the letter; `folded`: it case-folded (the branch is on `c`, as it always was).
    #[inline]
    fn add(&mut self, c: char, folded: char) {
        let n = if c.is_ascii() {
            let i = (folded as u32 - 'a' as u32) as usize;
            let slot = &mut self.ascii[i];
            if *slot == 0 {
                self.distinct += 1;
            }
            *slot = slot.saturating_add(1);
            *slot
        } else {
            let u = folded as u32;
            match self.other[..self.n_other].iter_mut().find(|e| e.0 == u) {
                Some(e) => {
                    e.1 = e.1.saturating_add(1);
                    e.1
                }
                None => {
                    self.distinct += 1;
                    if self.n_other < self.other.len() {
                        self.other[self.n_other] = (u, 1);
                        self.n_other += 1;
                    }
                    1
                }
            }
        };
        self.top = self.top.max(u32::from(n));
    }
}

/// Word tokens equal, case-folded, to one of the two tokens before them.
fn count_repeats(a: &Analysis<'_>) -> u32 {
    let word = |i: usize| &a.text[a.toks[i].start as usize..a.toks[i].end as usize];
    let same = |x: &str, y: &str| {
        if x.len() != y.len() {
            return false;
        }
        let (xb, yb) = (x.as_bytes(), y.as_bytes());
        if xb.is_empty() {
            return true;
        }
        // A cheap early-out: the first letters differ in case-folded form
        if !xb[0].eq_ignore_ascii_case(&yb[0]) {
            return false;
        }
        if x.is_ascii() && y.is_ascii() {
            x.eq_ignore_ascii_case(y)
        } else {
            x.chars()
                .flat_map(char::to_lowercase)
                .eq(y.chars().flat_map(char::to_lowercase))
        }
    };
    let mut n = 0u32;
    for i in 1..a.toks.len() {
        let w = word(i);
        if same(w, word(i - 1)) || (i >= 2 && same(w, word(i - 2))) {
            n += 1;
        }
    }
    n
}

#[inline]
fn fold(c: char) -> char {
    crate::lang::lower_char(c)
}

/// The token being built by the tokenizer.
struct CurTok {
    start: usize,
    letters: u16,
    script: u8,
    case: CaseState,
    apostrophe: bool,
}

/// Adds one ASCII letter to the token being built: the ASCII fast path shared by both
/// tokenizers. Returns the new `last_letter_end` and `last_char`.
#[inline]
fn ascii_letter(
    b: u8,
    at: usize,
    cur: &mut Option<CurTok>,
    a: &mut Analysis<'_>,
    variety: &mut Variety,
    periodic: &mut Periodic,
) -> (usize, char) {
    let entry = cur.get_or_insert_with(|| CurTok {
        start: at,
        letters: 0,
        script: script::LATIN,
        case: CaseState::default(),
        apostrophe: false,
    });
    entry.letters = entry.letters.saturating_add(1);
    // `b < b'a'` is the upper-case half of the alphabet
    let up = b < b'a';
    let cs = &mut entry.case;
    if up {
        if cs.prev_upper {
            cs.bad_pairs += 1;
        }
        cs.upper += 1;
    } else {
        cs.lower += 1;
    }
    if cs.upper + cs.lower > 1 && up != cs.last_upper {
        if cs.run_len == 1 && cs.runs > 0 {
            cs.short_run = true;
        }
        cs.runs += 1;
        cs.run_len = 0;
    }
    cs.run_len += 1;
    cs.prev_upper = up;
    cs.last_upper = up;
    a.script_letters[0] += 1;
    let folded = b | 0x20;
    a.cased_letters += 1;
    let slot = &mut variety.ascii[(folded - b'a') as usize];
    if *slot == 0 {
        variety.distinct += 1;
    }
    *slot = slot.saturating_add(1);
    if u32::from(*slot) > variety.top {
        variety.top = u32::from(*slot);
    }
    periodic.letter(folded as char, a.toks.len().min(u16::MAX as usize) as u16);
    (at + 1, b as char)
}

/// Splits one non-identifier chunk into word tokens and counts its other characters.
/// `cjk`: the chunk has a Han, kana or Hangul character.
#[allow(clippy::too_many_arguments)]
fn tokenize_chunk(
    text: &str,
    start: usize,
    end: usize,
    chunk: u16,
    cjk_chunk: bool,
    a: &mut Analysis<'_>,
    variety: &mut Variety,
    periodic: &mut Periodic,
) {
    let s = &text[start..end];
    if !cjk_chunk && s.is_ascii() {
        tokenize_ascii(s, start, chunk, a, variety, periodic);
        return;
    }
    // Inside a chunk of Han, kana or Hangul (a whole sentence: `identifier`), a run of ASCII
    // that is an identifier glued to the text is skipped, like a whole identifier chunk:
    // letters with digits (`密码hunter2`, a UUID next to Hangul), flags
    // (`答案是flag{this_is_a_flag}`), hex (`哈希值deadbeefcafebabe`), URLs and emails
    // (`identifier`'s shapes). A run of digits alone (`6年`) is skipped as a number below.
    let bytes = s.as_bytes();
    let mut skip_until = 0usize;
    let mut cur: Option<CurTok> = None;
    let mut last_letter_end = start;
    let mut last_char: char = ' ';
    let mut words_here = 0u32;
    let mut i = 0usize;
    while i < bytes.len() {
        if i < skip_until {
            i += 1;
            continue;
        }
        let b = bytes[i];
        let at = start + i;
        if b < 0x80 {
            // ASCII fast path: one byte at a time, no character decoding
            let c = b as char;
            if cjk_chunk && b.is_ascii_graphic() && (i == 0 || !bytes[i - 1].is_ascii_graphic()) {
                // The whole run of ASCII glued to the CJK text
                let run = bytes[i..]
                    .iter()
                    .take_while(|&&x| x.is_ascii_graphic())
                    .count();
                let seg = s[i..i + run].trim_matches(is_edge);
                if seg.bytes().any(|x| x.is_ascii_alphabetic()) && is_identifier(seg) {
                    close(
                        &mut cur,
                        last_letter_end,
                        last_char,
                        chunk,
                        a,
                        &mut words_here,
                    );
                    skip_until = i + run;
                    i += 1;
                    continue;
                }
            }
            // A chunk that isn't an identifier has no ASCII digit outside the CJK scripts
            // (`identifier`), so this only fires in a CJK chunk
            if cjk_chunk
                && b.is_ascii_alphanumeric()
                && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric())
            {
                let run = bytes[i..]
                    .iter()
                    .take_while(|&&x| x.is_ascii_alphanumeric())
                    .count();
                let r = &bytes[i..i + run];
                if r.iter().any(u8::is_ascii_digit) && r.iter().any(u8::is_ascii_alphabetic) {
                    close(
                        &mut cur,
                        last_letter_end,
                        last_char,
                        chunk,
                        a,
                        &mut words_here,
                    );
                    skip_until = i + run;
                    i += 1;
                    continue;
                }
            }
            if b.is_ascii_alphabetic() {
                if let Some(prev) = &cur {
                    if prev.script != script::LATIN {
                        close(
                            &mut cur,
                            last_letter_end,
                            last_char,
                            chunk,
                            a,
                            &mut words_here,
                        );
                    }
                }
                (last_letter_end, last_char) = ascii_letter(b, at, &mut cur, a, variety, periodic);
                i += 1;
                continue;
            }
            if b == b'\'' && cur.is_some() && next_is_alphabetic(s, i + 1) {
                if let Some(entry) = cur.as_mut() {
                    entry.apostrophe = true;
                    // `O'Neill`, `M'Coy`: a capital may follow the apostrophe
                    entry.case.prev_upper = false;
                }
                i += 1;
                continue;
            }
            close(
                &mut cur,
                last_letter_end,
                last_char,
                chunk,
                a,
                &mut words_here,
            );
            if b.is_ascii_digit() {
                i += 1;
                continue;
            }
            if is_writing_punct(c) {
                a.punct += 1;
            } else if is_decoder_symbol(c) {
                a.decoder_symbols += 1;
            } else if !c.is_control() {
                a.symbols += 1;
            }
            i += 1;
            continue;
        }
        let c = s[i..].chars().next().unwrap_or('\u{fffd}');
        let clen = c.len_utf8();
        if crate::lang::is_alpha(c) {
            let sc = script::of(c);
            let compatible = |prev: u8| prev == sc || (prev | sc) == (script::HAN | script::KANA);
            if let Some(prev) = &cur {
                if !compatible(prev.script) {
                    close(
                        &mut cur,
                        last_letter_end,
                        last_char,
                        chunk,
                        a,
                        &mut words_here,
                    );
                }
            }
            let entry = cur.get_or_insert_with(|| CurTok {
                start: at,
                letters: 0,
                script: sc,
                case: CaseState::default(),
                apostrophe: false,
            });
            if entry.script != sc && (entry.script | sc) == (script::HAN | script::KANA) {
                entry.script = script::KANA;
            }
            entry.letters = entry.letters.saturating_add(1);
            entry.case.letter(c);
            a.script_letters[script::index(sc)] += 1;
            let folded = fold(c);
            if sc & (script::LATIN | script::CYRILLIC | script::GREEK) != 0 {
                a.cased_letters += 1;
                variety.add(c, folded);
            }
            periodic.letter(folded, a.toks.len().min(u16::MAX as usize) as u16);
            last_letter_end = at + clen;
            last_char = c;
            i += clen;
            continue;
        }
        if is_combining_mark(c) && cur.is_some() {
            last_letter_end = at + clen;
            i += clen;
            continue;
        }
        if is_apostrophe(c) && cur.is_some() && next_is_alphabetic(s, i + clen) {
            if let Some(entry) = cur.as_mut() {
                entry.apostrophe = true;
                // `O'Neill`, `M'Coy`: a capital may follow the apostrophe
                entry.case.prev_upper = false;
            }
            i += clen;
            continue;
        }
        close(
            &mut cur,
            last_letter_end,
            last_char,
            chunk,
            a,
            &mut words_here,
        );
        // Numbers inside a chunk that isn't an identifier: only in scripts without spaces
        // (`他工作了6年`, see `identifier`); neutral, like identifiers
        if c.is_numeric() {
            i += clen;
            continue;
        }
        if is_writing_punct(c) {
            a.punct += 1;
        } else if is_decoder_symbol(c) {
            a.decoder_symbols += 1;
        } else if !c.is_control() {
            a.symbols += 1;
        }
        i += clen;
    }
    close(
        &mut cur,
        last_letter_end,
        last_char,
        chunk,
        a,
        &mut words_here,
    );
    if words_here > 0 {
        a.word_chunks += 1;
    }
}

/// Whether the character starting at byte `i` of `s` is alphabetic (for the apostrophe rule).
#[inline]
fn next_is_alphabetic(s: &str, i: usize) -> bool {
    let bytes = s.as_bytes();
    match bytes.get(i) {
        None => false,
        Some(&b) if b < 0x80 => b.is_ascii_alphabetic(),
        Some(_) => s[i..].chars().next().is_some_and(crate::lang::is_alpha),
    }
}

/// [`tokenize_chunk`] for a chunk of ASCII that isn't CJK: the same rules, one byte at a
/// time (no character decoding, no combining marks, the script always Latin).
fn tokenize_ascii(
    s: &str,
    start: usize,
    chunk: u16,
    a: &mut Analysis<'_>,
    variety: &mut Variety,
    periodic: &mut Periodic,
) {
    let bytes = s.as_bytes();
    let mut cur: Option<CurTok> = None;
    let mut last_letter_end = start;
    let mut last_char: char = ' ';
    let mut words_here = 0u32;
    let mut i = 0usize;
    while i < bytes.len() {
        let b = bytes[i];
        let at = start + i;
        if b.is_ascii_alphabetic() {
            (last_letter_end, last_char) = ascii_letter(b, at, &mut cur, a, variety, periodic);
            i += 1;
            continue;
        }
        if b == b'\'' && cur.is_some() && i + 1 < bytes.len() && bytes[i + 1].is_ascii_alphabetic()
        {
            if let Some(entry) = cur.as_mut() {
                entry.apostrophe = true;
                // `O'Neill`, `M'Coy`: a capital may follow the apostrophe
                entry.case.prev_upper = false;
            }
            i += 1;
            continue;
        }
        close(
            &mut cur,
            last_letter_end,
            last_char,
            chunk,
            a,
            &mut words_here,
        );
        if b.is_ascii_digit() {
            i += 1;
            continue;
        }
        let c = b as char;
        if is_writing_punct(c) {
            a.punct += 1;
        } else if is_decoder_symbol(c) {
            a.decoder_symbols += 1;
        } else if !c.is_control() {
            a.symbols += 1;
        }
        i += 1;
    }
    close(
        &mut cur,
        last_letter_end,
        last_char,
        chunk,
        a,
        &mut words_here,
    );
    if words_here > 0 {
        a.word_chunks += 1;
    }
}

fn close(
    cur: &mut Option<CurTok>,
    end: usize,
    last_char: char,
    chunk: u16,
    a: &mut Analysis<'_>,
    words_here: &mut u32,
) {
    if let Some(CurTok {
        start,
        letters,
        script: sc,
        case,
        apostrophe,
    }) = cur.take()
    {
        a.upper_letters += u32::from(case.upper);
        a.lower_letters += u32::from(case.lower);
        let lower = case.upper == 0;
        let case = if sc & (script::LATIN | script::CYRILLIC | script::GREEK) != 0 {
            case.finish(letters, last_char == 's')
        } else {
            Case::None
        };
        if case != Case::None {
            a.cased += 1;
            if case == Case::Odd {
                a.odd_case += 1;
            }
        }
        a.letters += u32::from(letters);
        *words_here += 1;
        a.toks.push(Tok {
            start: start as u32,
            end: end as u32,
            letters,
            script: sc,
            chunk,
            apostrophe,
            lower,
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use alloc::string::String;
    use alloc::vec::Vec;

    fn words(text: &str) -> Vec<String> {
        let a = analyze(text);
        a.toks
            .iter()
            .map(|t| String::from(&text[t.start as usize..t.end as usize]))
            .collect()
    }

    fn case_of(word: &str) -> Case {
        let a = analyze(word);
        assert_eq!(a.toks.len(), 1);
        if a.cased == 0 {
            Case::None
        } else if a.odd_case == 1 {
            Case::Odd
        } else {
            // Mixed and upper/lower are all "written" cases; tests distinguish via finish()
            let mut st = CaseState::default();
            for c in word.chars() {
                st.letter(c);
            }
            st.finish(a.toks[0].letters, word.ends_with('s'))
        }
    }

    #[test]
    fn identifier_kinds() {
        use Identifier::{Certain, Doubtful, No};
        for (chunk, kind) in [
            ("", No),
            ("word", No),
            ("état", No),
            ("and/or", No),
            ("e.g", No),
            ("face", No),
            ("std::io", No),
            ("1234", Certain),
            ("2024-01-05", Certain),
            ("v1.2.3", Certain),
            ("$5.99", Certain),
            ("https://a.example/x", Certain),
            ("WWW.example.com", Certain),
            ("bee@example.com", Certain),
            ("@bee_san", Certain),
            ("#tag", Certain),
            ("flag{a_b}", Certain),
            ("flag:HTB{a_b}", Certain),
            ("HTB-{a_b}", Certain),
            ("deadbeefcafe", Doubtful),
            ("deadbeefcafebabe", Certain),
            ("q8Zr1Xk0pLm3Vb7N", Certain),
            ("h4v3", Doubtful),
            ("K:6>=:49", Doubtful),
            ("#<}7", Doubtful),
            ("~://x", Doubtful),
            ("x{a}{b}", Certain),
            (":x{a}", No),
            ("{a}", No),
            ("½", Doubtful),
        ] {
            assert_eq!(identifier(chunk, false, &mut 0), kind, "{chunk:?}");
        }
        // Digits don't make a Chinese phrase an identifier, and aren't counted there
        let mut digits = 0;
        assert_eq!(identifier("他工作了6年", true, &mut digits), No);
        assert_eq!(digits, 0);
        identifier("a1b22", false, &mut digits);
        assert_eq!(digits, 3);
    }

    #[test]
    fn letter_keys() {
        for key in ["rtuzpDQoPgVdgOrYTrPB", "aGVsbG/gdGhlcmUgQmVl=="] {
            assert!(is_letter_key(key), "{key}");
        }
        for not in [
            "rtuzpDQoPgV",          // too short
            "camelCaseNamesInCode", // no two capitals in a row
            "HTMLParserFactoryBean",
            "INTERNATIONALISATION",
            "rtuzpDQo.gVdgOrYTrPB",
        ] {
            assert!(!is_letter_key(not), "{not}");
        }
        assert_eq!(words("Tom wrote it. rtuzpDQoPgVdgOrYTrPB").len(), 3);
    }

    #[test]
    fn half_width_katakana() {
        for (half, full) in [
            ("ﾊﾟｽﾜｰﾄﾞ", "パスワード"),
            ("｢ｳﾞｧｲｵﾘﾝ｣､ﾂﾞﾋﾟ｡", "「ヴァイオリン」、ヅピ。"),
            // A mark after a letter that has none, after nothing, and a second one
            ("ｱﾞﾟ", "ア゛゜"),
            ("ﾞa", "゛a"),
            ("ｶﾞﾞ", "ガ゛"),
            ("ｶﾟ", "カ゜"),
            ("カﾞ", "カ゛"),
            ("abc 漢字", "abc 漢字"),
        ] {
            assert_eq!(fold_half_width(half), full, "{half}");
        }
        // Every one of them has a full-width form
        for u in HALF_WIDTH {
            let c = String::from(char::from_u32(u).unwrap());
            assert!(!has_half_width(&fold_half_width(&c)), "{c}");
        }
    }

    #[test]
    fn tokens_and_identifiers() {
        assert_eq!(
            words("Hello, world! How are you?"),
            ["Hello", "world", "How", "are", "you"]
        );
        assert_eq!(
            words("Don't stop: it's state-of-the-art"),
            ["Don't", "stop", "it's", "state", "of", "the", "art"]
        );
        assert_eq!(
            words("The password is IFukwKGsFW8MOq3IRFqrxE1hxTNEbUPR ok"),
            ["The", "password", "is", "ok"]
        );
        assert_eq!(
            words("Mail bee@skerritt.blog or see https://github.com/bee-san."),
            ["Mail", "or", "see"]
        );
        assert_eq!(
            words("Well done! Flag: IW{N0_0ne_can_st0p_y0u}"),
            ["Well", "done", "Flag"]
        );
        assert_eq!(words("flag{this_is_the_flag}"), Vec::<String>::new());
        assert_eq!(
            words("I paid $5.99 at 10:30 on 2024-01-05"),
            ["I", "paid", "at", "on"]
        );
        assert_eq!(words("deadbeefcafe face"), ["face"]);
        assert_eq!(words("東京タワーに行く"), ["東京タワーに行く"]);
        assert_eq!(words("Tokyo東京"), ["Tokyo", "東京"]);
        assert_eq!(words("café naïve"), ["café", "naïve"]);
    }

    #[test]
    fn numbers_in_cjk_sentences() {
        assert_eq!(
            words("他在一家律师事务所工作了6年。"),
            ["他在一家律师事务所工作了", "年"]
        );
        assert_eq!(words("這本舊書值5萬日元。"), ["這本舊書值", "萬日元"]);
        assert_eq!(words("5년 동안"), ["년", "동안"]);
        let a = analyze("他工作了6年");
        assert_eq!(a.symbols, 0);
        assert_eq!(a.neutral_chunks, 0);
        // Latin chunks with digits are still identifiers
        assert_eq!(words("abc123 hello"), ["hello"]);
        // and so are letter-and-digit runs glued to CJK text
        assert_eq!(words("密码hunter2"), ["密码"]);
        assert_eq!(words("パスワードpassword123です"), ["パスワード", "です"]);
        assert_eq!(words("我用macOS开发"), ["我用", "macOS", "开发"]);
    }

    #[test]
    fn content_length_leaves_identifiers_out() {
        assert_eq!(analyze("lunch").content_chars, 5);
        assert_eq!(analyze("x9 7k 2b 4q lunch 9z 3m").content_chars, 5);
        assert_eq!(
            analyze("The password is IFukwKGsFW8MOq3IRFqrxE1hxTNEbUPR").content_chars,
            15
        );
        assert_eq!(analyze("  hello   world \n").content_chars, 11);
    }

    #[test]
    fn variety_and_repeats() {
        let a = analyze("zzzzzzzzzzzz");
        assert_eq!((a.cased_letters, a.distinct_cased), (12, 1));
        let a = analyze("NO NO NO NO NO NO");
        assert_eq!((a.distinct_cased, a.repeats), (2, 5));
        let a = analyze("no yes no yes no");
        assert_eq!(a.repeats, 3);
        let a = analyze("The quick brown fox jumps over the lazy dog");
        assert_eq!((a.distinct_cased, a.repeats), (26, 0));
        let a = analyze("Ééé ÉÉÉ");
        assert_eq!((a.distinct_cased, a.repeats), (1, 1));
        let a = analyze("哈哈哈哈");
        assert_eq!(a.cased_letters, 0);
    }

    #[test]
    fn periodic_letters() {
        for junk in [
            "INININ",
            "prepreprepre",
            "and the and the and the",
            "to the to the to the",
            "hahaha",
            "zzz",
            "is the is the",
        ] {
            assert!(analyze(junk).periodic, "{junk}");
        }
        for text in [
            "very very",
            "bye bye",
            "mama",
            "The quick brown fox",
            "very very very good",
            "MEETMEATNOON",
            "banana",
        ] {
            assert!(!analyze(text).periodic, "{text}");
        }
    }

    #[test]
    fn counts() {
        let a = analyze("Hi!\u{0}there [x {y");
        assert_eq!(a.controls, 1);
        assert!(a.unbalanced);
        assert_eq!(a.decoder_symbols, 2);
        let a = analyze("ok (fine) [x]");
        assert!(!a.unbalanced);
        let a = analyze("a b");
        assert_eq!((a.chars, a.nonspace, a.letters, a.chunks), (3, 2, 2, 2));
    }

    #[test]
    fn cases() {
        assert_eq!(case_of("hello"), Case::Lower);
        assert_eq!(case_of("HELLO"), Case::Upper);
        assert_eq!(case_of("Hello"), Case::Mixed);
        assert_eq!(case_of("GitHub"), Case::Mixed);
        assert_eq!(case_of("iPhone"), Case::Mixed);
        assert_eq!(case_of("McDonald"), Case::Mixed);
        assert_eq!(case_of("URLs"), Case::Upper);
        assert_eq!(case_of("hiTHEREwelcomeTOlinear"), Case::Mixed);
        assert_eq!(case_of("hHeREoUtHo"), Case::Odd);
        assert_eq!(case_of("baLL"), Case::Odd);
        assert_eq!(case_of("NoNeININ"), Case::Odd);
        assert_eq!(case_of("ThE"), Case::Odd);
        assert_eq!(analyze("O'Neill").odd_case, 0);
        assert_eq!(analyze("showed M’Coy").odd_case, 0);
        assert_eq!(case_of("漢字"), Case::None);
    }

    #[test]
    fn truncates_long_text_at_a_char_boundary() {
        let long: String = "é".repeat(MAX_BYTES);
        let a = analyze(&long);
        assert!(a.text.len() <= MAX_BYTES);
        assert_eq!(a.letters as usize, a.text.chars().count());
    }

    #[test]
    fn scripts_majority() {
        let a = analyze("Привет, как дела?");
        assert_eq!(a.main_scripts(), script::CYRILLIC);
        let a = analyze("今日はいい天気ですね");
        assert_eq!(
            a.main_scripts() & (script::HAN | script::KANA),
            script::HAN | script::KANA
        );
        let a = analyze("你好世界");
        assert_eq!(a.main_scripts(), script::HAN);
    }

    #[test]
    fn cjk_with_latin_terms_keeps_its_script() {
        // Latin letters are the majority, but each Han, kana or Hangul character counts 3 times
        for (text, flag) in [
            (
                "また、ジャーナルTheologicalEducationを発行している。",
                script::KANA,
            ),
            (
                "ACMおよびAAAIのフェロー、Google研究本部長(Director of Research)を務めている。",
                script::KANA,
            ),
            ("我们使用Python和JavaScript开发", script::HAN),
            ("저는 Python과 JavaScript를 씁니다", script::HANGUL),
        ] {
            let a = analyze(text);
            assert!(
                a.script_letters[script::index(script::LATIN)] * 2 > a.letters,
                "{text}"
            );
            assert_ne!(a.main_scripts() & flag, 0, "{text}");
            // ... and Latin stays a main script where it is the majority
            assert_ne!(a.main_scripts() & script::LATIN, 0, "{text}");
        }
        // A few CJK characters in Latin text don't make the CJK script a main one
        assert_eq!(
            analyze("the meeting is tomorrow morning 明天").main_scripts(),
            script::LATIN
        );
    }

    #[test]
    fn identifiers_glued_to_cjk_text_are_skipped() {
        assert_eq!(words("答案是flag{this_is_a_flag}"), ["答案是"]);
        assert_eq!(words("答案是flag{th1s_1s_a_fl4g}"), ["答案是"]);
        assert_eq!(words("哈希值deadbeefcafebabe"), ["哈希值"]);
        assert_eq!(words("密码hunter2"), ["密码"]);
        // Latin words glued to CJK text are words
        assert_eq!(words("使用Python开发"), ["使用", "Python", "开发"]);
    }
}

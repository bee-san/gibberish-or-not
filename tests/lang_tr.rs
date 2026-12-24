//! The Turkish pack (docs/languages.md, "Tests"): Turkish text is language and reported as
//! Turkish, also without Turkish letters; Turkish run through ciphers and encodings is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Ten everyday Turkish sentences, written for this test (not from the benchmark corpus).
const SENTENCES: &[&str] = &[
    "Yarın sabah kuzenlerimle birlikte denize gideceğiz.",
    "En yakın tren istasyonu nerede, biliyor musunuz?",
    "Çocuk kimseye bir şey söylemeden bütün pastayı yedi.",
    "Bu akşamki toplantıya zamanında yetişebilir miyim bilmiyorum.",
    "Büyükannem pazar günleri hep tavuklu pilav pişirirdi.",
    "Bunca yıldan sonra seni yeniden görmek ne güzel!",
    "Sunucunun şifresi mavi defterin son sayfasında yazıyor.",
    "Akşam saat sekizde büyük meydanda buluşuyoruz.",
    "Bu kitap dağdaki küçük bir köyün hikâyesini anlatıyor.",
    "Lütfen raporu cuma gününden önce bana gönder.",
];

fn turkish() -> Detector {
    Detector::new().languages(&[Lang::Tr])
}

/// Upper case by the Turkish rules: `i` is `İ`, `ı` is `I`.
fn turkish_upper(s: &str) -> String {
    s.replace('i', "İ").to_uppercase()
}

/// The letters only, no spaces or punctuation (what classical ciphers leave).
fn spaceless(s: &str) -> String {
    s.chars().filter(|c| c.is_alphabetic()).collect()
}

/// As typed on a keyboard without Turkish letters.
fn ascii(s: &str) -> String {
    s.chars()
        .map(|c| match c {
            'ç' => 'c',
            'Ç' => 'C',
            'ğ' => 'g',
            'ı' => 'i',
            'İ' => 'I',
            'ö' => 'o',
            'ş' => 's',
            'ü' => 'u',
            'â' => 'a',
            _ => c,
        })
        .collect()
}

#[test]
fn turkish_is_turkish_at_medium() {
    for text in SENTENCES {
        for d in [turkish().detect(text), Detector::new().detect(text)] {
            assert!(d.is_language, "{text:?} scored {}", d.score);
            assert_eq!(d.language, Some(Lang::Tr), "{text:?}");
        }
    }
}

#[test]
fn other_ways_of_writing_turkish_at_high() {
    for text in SENTENCES {
        for form in [
            turkish_upper(text),
            // Rust's (and most software's) upper case: `i` and `ı` are both `I`
            text.to_uppercase(),
            spaceless(text),
            turkish_upper(&spaceless(text)),
            ascii(text),
            ascii(text).to_uppercase(),
        ] {
            for d in [turkish(), Detector::new()] {
                let d = d.sensitivity(Sensitivity::High).detect(&form);
                assert!(d.is_language, "{form:?} scored {}", d.score);
                assert_eq!(d.language, Some(Lang::Tr), "{form:?}");
            }
        }
    }
}

/// Caesar shift of every letter a-z by `k` (other letters stay, as most tools have it).
fn caesar(s: &str, k: u8) -> String {
    s.chars()
        .map(|c| match c {
            'a'..='z' => ((c as u8 - b'a' + k) % 26 + b'a') as char,
            'A'..='Z' => ((c as u8 - b'A' + k) % 26 + b'A') as char,
            _ => c,
        })
        .collect()
}

/// A columnar transposition read back with the wrong number of columns.
fn columnar(s: &str, columns: usize, wrong: usize) -> String {
    fn order(n: usize, columns: usize) -> Vec<usize> {
        (0..columns).flat_map(|c| (c..n).step_by(columns)).collect()
    }
    let chars: Vec<char> = s.chars().collect();
    let encrypted = order(chars.len(), columns).into_iter().map(|i| chars[i]);
    let mut out = vec![' '; chars.len()];
    for (c, i) in encrypted.zip(order(chars.len(), wrong)) {
        out[i] = c;
    }
    out.into_iter().collect()
}

/// UTF-8 bytes read as Latin-1 (`Ã§ocuk`).
fn mojibake(s: &str) -> String {
    s.bytes().map(char::from).collect()
}

#[test]
fn turkish_junk_is_gibberish_at_high() {
    let s = SENTENCES;
    let junk = [
        caesar(s[0], 3),
        caesar(s[2], 11),
        caesar(&ascii(s[4]), 7),
        caesar(&spaceless(&ascii(s[6])).to_uppercase(), 19),
        s[1].chars().rev().collect(),
        s[3].chars().rev().collect(),
        mojibake("Öğün çöşü için ağır güğüm"),
        mojibake("Şu küçük çığlığı düşün"),
        columnar(s[7], 5, 6),
        columnar(&spaceless(s[9]), 7, 4),
    ];
    for text in &junk {
        for d in [turkish(), Detector::new()] {
            let d = d.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {}", d.score);
        }
    }
}

#[test]
fn both_letters_i() {
    // İ/i and I/ı by the Turkish rules, and as software that doesn't know them writes them
    for word in [
        "İSTANBUL",
        "ISTANBUL",
        "istanbul",
        "IŞIK",
        "ışık",
        "KİTAP",
        "KITAP",
    ] {
        let d = turkish().sensitivity(Sensitivity::High).detect(word);
        assert!(d.is_language, "{word:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::Tr), "{word:?}");
    }
    assert_eq!(Detector::new().word_language("ÇALIŞIYOR"), Some(Lang::Tr));
}

#[test]
fn english_and_spanish_stay_themselves() {
    for (text, lang) in [
        ("The quick brown fox jumps over the lazy dog", Lang::En),
        ("Can you send me the report by the end of the day", Lang::En),
        ("Nos encontramos en la plaza mayor a las ocho", Lang::Es),
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(lang), "{text:?}");
    }
}

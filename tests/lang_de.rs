//! The German pack (docs/languages.md, "Tests"): German text is language and reported as
//! German, German run through ciphers and encodings is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Ten everyday German sentences, written for this test (not from the benchmark corpus).
const SENTENCES: &[&str] = &[
    "Morgen früh fahren wir mit dem Zug zu meinen Großeltern.",
    "Wo ist die nächste Bushaltestelle, bitte?",
    "Das Mädchen hat den ganzen Kuchen allein aufgegessen.",
    "Ich weiß nicht, ob ich heute Abend rechtzeitig komme.",
    "Meine Tante kocht jeden Sonntag eine große Suppe für alle.",
    "Schön, dich nach so vielen Jahren wiederzusehen!",
    "Das Passwort für den Server steht in dem blauen Heft.",
    "Wir treffen uns um acht Uhr abends auf dem Marktplatz.",
    "Dieses Buch erzählt die Geschichte eines kleinen Dorfes in den Bergen.",
    "Bitte schick mir den Bericht noch vor Freitag.",
];

fn german() -> Detector {
    Detector::new().languages(&[Lang::De])
}

/// The letters only, no spaces or punctuation (what classical ciphers leave).
fn spaceless(s: &str) -> String {
    s.chars().filter(|c| c.is_alphabetic()).collect()
}

/// Accepted as German at `s`, by the German pack alone and with every language.
fn assert_german(text: &str, s: Sensitivity) {
    for (detector, which) in [(german(), "de alone"), (Detector::new(), "all languages")] {
        let d = detector.sensitivity(s).detect(text);
        assert!(d.is_language, "{text:?} scored {} ({which})", d.score);
        assert_eq!(d.language, Some(Lang::De), "{text:?} ({which})");
    }
}

#[test]
fn german_is_german_at_medium() {
    for text in SENTENCES {
        assert_german(text, Sensitivity::Medium);
    }
}

#[test]
fn upper_case_and_spaceless_german_at_high() {
    for text in SENTENCES {
        // `to_uppercase` writes ß as SS, as German does
        for form in [
            text.to_uppercase(),
            spaceless(text),
            spaceless(text).to_uppercase(),
        ] {
            assert_german(&form, Sensitivity::High);
        }
    }
}

/// Without a German keyboard: `ae oe ue ss`, or the bare vowels, as classical ciphers leave.
#[test]
fn german_without_umlauts() {
    for text in [
        "Morgen frueh fahren wir mit dem Zug zu meinen Grosseltern.",
        "Morgen fruh fahren wir mit dem Zug zu meinen Grosseltern.",
        "Das Maedchen hat den ganzen Kuchen allein aufgegessen.",
        "Das Madchen hat den ganzen Kuchen allein aufgegessen.",
        "MORGENFRUEHFAHRENWIRMITDEMZUGZUMEINENGROSSELTERN",
    ] {
        assert_german(text, Sensitivity::Medium);
    }
}

#[test]
fn long_compounds() {
    for text in [
        "Die Geschwindigkeitsbegrenzung gilt auch nachts.",
        "Krankenversicherungskarte",
        "Straßenbahnhaltestelle",
    ] {
        assert_german(text, Sensitivity::High);
    }
}

/// Caesar shift of every letter a-z by `k` (accented letters stay, as the corpus's and
/// most tools' Caesar do).
fn caesar(s: &str, k: u8) -> String {
    s.chars()
        .map(|c| match c {
            'a'..='z' => ((c as u8 - b'a' + k) % 26 + b'a') as char,
            'A'..='Z' => ((c as u8 - b'A' + k) % 26 + b'A') as char,
            _ => c,
        })
        .collect()
}

/// Rail fence: encrypted with `rails`, read back as if it had `wrong` rails.
fn railfence(s: &str, rails: usize, wrong: usize) -> String {
    fn order(n: usize, rails: usize) -> Vec<usize> {
        let cycle: Vec<usize> = (0..rails - 1).chain((1..rails).rev()).collect();
        let mut idx: Vec<usize> = (0..n).collect();
        idx.sort_by_key(|&i| (cycle[i % cycle.len()], i));
        idx
    }
    let chars: Vec<char> = s.chars().collect();
    let enc: Vec<char> = order(chars.len(), rails)
        .iter()
        .map(|&i| chars[i])
        .collect();
    let mut out = vec![' '; enc.len()];
    for (c, &pos) in enc.iter().zip(&order(enc.len(), wrong)) {
        out[pos] = *c;
    }
    out.into_iter().collect()
}

/// UTF-8 bytes read as Latin-1 (`fÃ¼r`). Text with few umlauts still reads as itself that
/// way (the corpus reports it as `mojibake_light`, not junk), so the junk below uses short
/// text full of them.
fn mojibake(s: &str) -> String {
    s.bytes().map(char::from).collect()
}

#[test]
fn german_junk_is_gibberish_at_high() {
    let s = SENTENCES;
    let junk: Vec<String> = vec![
        caesar(s[0], 3),
        caesar(s[2], 11),
        caesar(&spaceless(s[4]).to_uppercase(), 7),
        s[1].chars().rev().collect(),
        s[3].chars().rev().collect(),
        mojibake("Müßte öfter üben"),
        mojibake("Größe für Füße"),
        railfence(s[7], 3, 4),
        railfence(&spaceless(s[9]), 4, 3),
        // A wrong Vigenère key (HAUS read with MAUS): every fourth letter off
        "Hargzn frpeh qahrzn wic mio dez Zup zu heiien Rroßzltecn.".to_string(),
    ];
    for text in &junk {
        for (detector, which) in [(german(), "de alone"), (Detector::new(), "all languages")] {
            let d = detector.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {} ({which})", d.score);
        }
    }
}

#[test]
fn german_case_rules() {
    // ß is SS in upper case (or, since 2017, ẞ); capital umlauts lower-case to their letters
    for word in ["STRASSE", "STRAẞE", "Straße", "MÜNCHEN", "ÄPFEL", "GRÖSSE"] {
        let d = german().sensitivity(Sensitivity::High).detect(word);
        assert!(d.is_language, "{word:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::De), "{word:?}");
    }
    assert_eq!(Detector::new().word_language("STRASSE"), Some(Lang::De));
}

#[test]
fn english_stays_english() {
    for text in [
        "The quick brown fox jumps over the lazy dog",
        "Meet me at the usual place at ten",
        "Can you send me the report by the end of the day please",
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::En), "{text:?}");
    }
}

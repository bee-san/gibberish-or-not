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

/// Pieces of `SENTENCES` as a wrong key or decoder leaves them.
const JUNK: &[&str] = &[
    // Caesar shifts of 3, 11 and 7
    "Prujhq iuük idkuhq zlu plw ghp Cxj cx phlqhq Jurßhowhuq.",
    "Old Xäonspy sle opy rlykpy Vfnspy lwwpty lfqrprpddpy.",
    "TLPULAHUALRVJOAQLKLUZVUUAHNLPULNYVZZLZBWWLMÜYHSSL",
    // Read backwards
    "?ettib ,elletsetlahsuB etshcän eid tsi oW",
    ".emmok gitiezthcer dnebA etueh hci bo ,thcin ßiew hcI",
    // UTF-8 read as Latin-1, of short text full of umlauts: text with few of them still reads as
    // itself that way (the corpus has it as `mojibake_light`, not junk)
    "MÃ¼Ã\u{9f}te Ã¶fter Ã¼ben",
    "GrÃ¶Ã\u{9f}e fÃ¼r FÃ¼Ã\u{9f}e",
    // Rail fence with one rail too many, and one too few
    "Wu  betantspfzarfiu demrufM rec t lnU t .maarkehd nash",
    "BmvrcBrritioeotFntcgrteeaickidhnsiehhc",
    // A wrong Vigenère key (HAUS read with MAUS): every fourth letter off
    "Hargzn frpeh qahrzn wic mio dez Zup zu heiien Rroßzltecn.",
];

#[test]
fn german_junk_is_gibberish_at_high() {
    for detector in [german(), Detector::new()] {
        let detector = detector.sensitivity(Sensitivity::High);
        for text in JUNK {
            let d = detector.detect(text);
            assert!(
                !d.is_language,
                "{text:?} scored {} as {:?}",
                d.score, d.language
            );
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

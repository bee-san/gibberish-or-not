//! The Polish pack (docs/languages.md, "Tests"): Polish text, also as it is typed without its
//! own letters, is language and reported as Polish; Polish that a cipher or a wrong encoding
//! garbled is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Everyday Polish, written for this test (not from the benchmark corpus).
const POLISH: [&str; 10] = [
    "Jutro rano pojedziemy z dziećmi nad jezioro.",
    "Gdzie jest najbliższy przystanek autobusowy?",
    "Pies zjadł całą kiełbasę, zanim ktokolwiek zauważył.",
    "Nie wiem, czy zdążę dzisiaj na wieczorne spotkanie.",
    "Moja babcia zawsze piekła sernik na święta.",
    "Hasło do serwera zapisałem w niebieskim zeszycie.",
    "Spotkajmy się na rynku o ósmej wieczorem.",
    "Ta książka opowiada o małej wiosce w górach.",
    "Dlaczego nikt mi wcześniej o tym nie powiedział?",
    "Zażółć gęślą jaźń to zdanie ze wszystkimi polskimi literami.",
];

/// The same ten sentences after a cipher, a wrong key or a wrong encoding (written out by a
/// script, so that the test doesn't depend on its own ciphers).
const JUNK: [(&str, &str); 10] = [
    (
        "Caesar, a to z",
        "Ozywt wfst utojienjrd e ienjćrn sfi ojentwt.",
    ),
    (
        "Caesar, the Polish alphabet",
        "Yńkź ćoęjr hęrf óńkrgęźl, ćęśńs óauóupbńkó ćęąbęecr.",
    ),
    ("Caesar in capitals", "XZULMLMNTLKLHDKPATPVWLDPCYTVYLDHTPEL"),
    (
        "Atbash",
        "mrv drvn, xab awzav warhrzq mz drvxalimv hklgpzmrv.",
    ),
    ("reversed", "?ywosubotua kenatsyzrp yzsżilbjan tsej eizdG"),
    (
        "reversed capitals",
        "ŁAIZDEIWOPEINMYTOJEINŚEZCWIMTKINOGEZCALD",
    ),
    ("columns", "Sjęy  opm nówroynksiet aumemks  ec.airojz"),
    ("rail fence", "TZWMIGAAKOIOAWOWOHKIAPAALJSERCSODECA"),
    (
        "Vigenère with a wrong key",
        "Gaepy co eibvede jzpuwkkey a xhenmorkuq jdslcmhe.",
    ),
    ("UTF-8 as Windows-1250", "ZaĹĽĂłĹ‚Ä‡ gÄ™Ĺ›lÄ… jaĹşĹ„"),
];

fn detectors(sensitivity: Sensitivity) -> [(&'static str, Detector); 2] {
    [
        ("pl alone", Detector::new().languages(&[Lang::Pl])),
        ("every language", Detector::new()),
    ]
    .map(|(name, d)| (name, d.sensitivity(sensitivity)))
}

#[track_caller]
fn is_polish(text: &str, sensitivity: Sensitivity) {
    for (name, detector) in detectors(sensitivity) {
        let found = detector.detect(text);
        assert!(found.is_language, "{text:?}, {name}: {}", found.score);
        assert_eq!(found.language, Some(Lang::Pl), "{text:?}, {name}");
    }
}

/// As typed on a keyboard without ą ć ę ł ń ó ś ź ż.
fn plain(text: &str) -> String {
    let base = |c| match c {
        'ą' => 'a',
        'ć' => 'c',
        'ę' => 'e',
        'ł' => 'l',
        'ń' => 'n',
        'ó' => 'o',
        'ś' => 's',
        'ź' | 'ż' => 'z',
        _ => c,
    };
    text.to_lowercase().chars().map(base).collect()
}

fn letters(text: &str) -> String {
    text.chars().filter(|c| c.is_alphabetic()).collect()
}

#[test]
fn sentences_at_medium() {
    for text in POLISH {
        is_polish(text, Sensitivity::Medium);
        is_polish(&plain(text), Sensitivity::Medium);
    }
}

#[test]
fn capitals_and_no_spaces_at_high() {
    for text in POLISH {
        is_polish(&text.to_uppercase(), Sensitivity::High);
        is_polish(&letters(text), Sensitivity::High);
        is_polish(&letters(text).to_uppercase(), Sensitivity::High);
        is_polish(&letters(&plain(text)).to_uppercase(), Sensitivity::High);
    }
}

#[test]
fn garbled_polish_is_gibberish_at_high() {
    for (how, text) in JUNK {
        for (name, detector) in detectors(Sensitivity::High) {
            let found = detector.detect(text);
            assert!(
                !found.is_language,
                "{how} {text:?}, {name}: {}",
                found.score
            );
        }
    }
}

#[test]
fn polish_capitals_are_the_same_words() {
    for word in ["ŻÓŁTY", "ŁÓDŹ", "ŚWIĘTO", "PIENIĄDZE", "CZEŚĆ"] {
        is_polish(word, Sensitivity::High);
        assert_eq!(
            Detector::new().word_language(word),
            Some(Lang::Pl),
            "{word}"
        );
    }
}

#[test]
fn neighbours_keep_their_text() {
    let texts = [
        ("Meet me at the station at noon", Lang::En),
        ("computer", Lang::En),
        ("Nos vemos mañana en la estación", Lang::Es),
        ("Wir treffen uns morgen am Bahnhof", Lang::De),
        ("Rendez-vous demain devant la gare", Lang::Fr),
    ];
    for (text, language) in texts {
        let found = Detector::new().detect(text);
        assert!(found.is_language, "{text:?}: {}", found.score);
        assert_eq!(found.language, Some(language), "{text:?}");
    }
}

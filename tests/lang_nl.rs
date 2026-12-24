//! The Dutch pack (docs/languages.md, "Tests").

use gibberish_or_not::{Detection, Detector, Lang, Sensitivity};

/// Everyday sentences, written for this test (not from the benchmark corpus).
const SENTENCES: &[&str] = &[
    "Morgenochtend fietsen we met de kinderen naar het strand.",
    "Waar is het dichtstbijzijnde station, alstublieft?",
    "Het jongetje heeft de hele taart opgegeten zonder iets te zeggen.",
    "Ik weet niet of ik vanmiddag op tijd bij de vergadering kan zijn.",
    "Mijn oma kookte op zondag altijd erwtensoep met roggebrood.",
    "Wat leuk om je na al die jaren weer te zien!",
    "Het wachtwoord van de server staat in het blauwe schrift.",
    "We spreken om acht uur 's avonds af op het plein voor de kerk.",
    "Dit boek vertelt het verhaal van een klein dorp achter de dijk.",
    "Zou je me het verslag vóór vrijdag willen sturen?",
];

/// The sentences above under wrong keys, and Dutch in the wrong encoding.
const JUNK: &[&str] = &[
    // Caesar
    "Prujhqrfkwhqg ilhwvhq zh phw gh nlqghuhq qddu khw vwudqg.",
    // Caesar
    "Spe uzyrpeup sppqe op spwp ellce zarprpepy kzyopc tped ep kprrpy.",
    // Caesar
    "TPQUVTHRVVRALVWGVUKHNHSAPQKLYDALUZVLWTLAYVNNLIYVVK",
    // backwards
    "?tfeilbutsla ,noitats ednjizjibtsthcid teh si raaW",
    // backwards
    ".njiz nak gniredagrev ed jib djit po gaddimnav ki fo tein teew kI",
    // UTF-8 read as Windows-1252
    "EÃ©n ruÃ¯ne, twee ideeÃ«n",
    // UTF-8 read as Windows-1252
    "ZoÃ«ven reÃ«el, hÃ¨?",
    // rail fence, 3 rails read as 4
    "Wla   prpah ektdpemsefnrhkv onuo  e sckirtou.o r 'ed  ovae nes",
    // rail fence, 4 rails read as 3
    "Zeesevsóriedóijljttrluaeuevvolggmrnrhanw",
    // Vigenère, one key letter of five wrong
    "Dic boek eerteut het eerhajl van nen klnin doap achcer de mijk.",
];

/// What the Dutch pack says by itself, and what every pack together says.
fn verdicts(text: &str, sensitivity: Sensitivity) -> [Detection; 2] {
    [Detector::new().languages(&[Lang::Nl]), Detector::new()]
        .map(|d| d.sensitivity(sensitivity).detect(text))
}

fn is_dutch(text: &str, sensitivity: Sensitivity) {
    for d in verdicts(text, sensitivity) {
        assert!(d.is_language, "{text:?}: {d:?}");
        assert_eq!(d.language, Some(Lang::Nl), "{text:?}: {d:?}");
    }
}

#[test]
fn sentences() {
    for text in SENTENCES {
        is_dutch(text, Sensitivity::Medium);
        is_dutch(&text.to_uppercase(), Sensitivity::High);
        let letters: String = text.chars().filter(|c| c.is_alphabetic()).collect();
        is_dutch(&letters, Sensitivity::High);
        is_dutch(&letters.to_uppercase(), Sensitivity::High);
    }
}

#[test]
fn junk() {
    for text in JUNK {
        for d in verdicts(text, Sensitivity::High) {
            assert!(!d.is_language, "{text:?}: {d:?}");
        }
    }
}

/// IJ is two letters, and accented capitals are the pack's letters.
#[test]
fn capitals() {
    for word in ["IJSBEER", "BELGIË", "GEÏNTERESSEERD", "Scheveningen"] {
        let [alone, _] = verdicts(word, Sensitivity::High);
        assert!(alone.is_language, "{word:?}: {alone:?}");
    }
    assert_eq!(Detector::new().word_language("IJSBEER"), Some(Lang::Nl));
}

/// The spelling before 1934 and 1947, as in public-domain books, and text without accents.
#[test]
fn other_spellings() {
    is_dutch(
        "De menschen in het dorp hadden zoo iets nog nooit gezien.",
        Sensitivity::Medium,
    );
    is_dutch(
        "Hij sprak tot den koning over den oorlog tusschen de beide steden.",
        Sensitivity::Medium,
    );
    is_dutch(
        "De financiele crisis had grote gevolgen voor Belgie.",
        Sensitivity::Medium,
    );
}

/// The languages closest to Dutch keep their text.
#[test]
fn neighbours() {
    for (text, language) in [
        (
            "Can you send me the report by the end of the day?",
            Lang::En,
        ),
        ("Meet me at the usual place at ten", Lang::En),
        ("Wir haben den ganzen Abend auf den Bus gewartet.", Lang::De),
        ("Das Wasser in der Kanne ist noch warm.", Lang::De),
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?}: {d:?}");
        assert_eq!(d.language, Some(language), "{text:?}: {d:?}");
    }
}

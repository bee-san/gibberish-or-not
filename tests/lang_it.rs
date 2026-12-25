//! The Italian pack (docs/languages.md, "Tests"): Italian text is language and reported as
//! Italian, what ciphers and encodings make of it is not.

use gibberish_or_not::Sensitivity::{High, Medium};
use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Everyday Italian, written for this test (not from the benchmark corpus).
const SENTENCES: [&str; 10] = [
    "Domani mattina andiamo al mare con i miei cugini.",
    "Dov'è la fermata dell'autobus più vicina, per favore?",
    "Il bambino ha mangiato tutta la torta senza dire niente a nessuno.",
    "Non so se riuscirò ad arrivare in tempo alla riunione di stasera.",
    "Mio nonno cucinava spesso gli gnocchi il giovedì.",
    "Che gioia rivederti dopo tutti questi anni!",
    "La password del server è scritta sul quaderno blu.",
    "Ci vediamo in piazza davanti alla chiesa alle otto di sera.",
    "Questo libro racconta la storia di un piccolo villaggio di montagna.",
    "Perché non c'è più zucchero? L'ho comprato ieri!",
];

/// What wrong keys and decoders make of `SENTENCES` and other Italian.
const JUNK: [&str; 11] = [
    // Caesar shifts of 3, 11 and 7
    "Grpdql pdwwlqd dqgldpr do pduh frq l plhl fxjlql.",
    "Tw mlxmtyz sl xlyrtlez efeel wl ezcel dpykl otcp ytpyep l ypddfyz.",
    "TPHUVUUHWYLWHYHCHZLTWYLSLSHZHNULSHKVTLUPJH",
    // Read backwards
    ".aresats id enoinuir alla opmet ni eravirra da òricsuir es os noN",
    ".angatnom id oiggalliv oloccip nu id airots al atnoccar orbil otseuQ",
    // UTF-8 read as Latin-1, of short text with many accents
    "Ã\u{88} giÃ\u{a0} cosÃ¬, perÃ² puÃ²",
    "NÃ© piÃ¹ nÃ© lÃ\u{a0}",
    // Columnar transpositions, 6 and 5 columns
    "Cinzaliltsia anleloe mp tase rvoidi a dae aa c oi.dizvahat ",
    "Covtoitihieitqieadduuagreoteniirptsn",
    // Vigenère: one letter of the key wrong in five, and the ciphertext itself
    "Ca pasjword uel seiver è strittr sul qladereo blu.",
    "Rsikjé bfv e'è dzù hwqtpgff? T'jc twodiivc zmtw!",
];

/// Italian alone, and every built-in language.
fn detectors(sensitivity: Sensitivity) -> [Detector; 2] {
    let italian = Detector::new().languages(&[Lang::It]);
    [italian, Detector::new()].map(|d| d.sensitivity(sensitivity))
}

#[track_caller]
fn assert_italian<S: AsRef<str>>(sensitivity: Sensitivity, texts: impl IntoIterator<Item = S>) {
    for text in texts {
        let found = detectors(sensitivity).map(|d| d.detect(text.as_ref()));
        for d in found {
            let verdict = (d.is_language, d.language);
            let text = text.as_ref();
            assert_eq!(verdict, (true, Some(Lang::It)), "{text:?}: {}", d.score);
        }
    }
}

fn letters(text: &str) -> String {
    text.chars().filter(|c| c.is_alphabetic()).collect()
}

/// `perché` as `perche` (mark: "") or `perche'` (mark: "'").
fn retyped(text: &str, mark: &str) -> String {
    ["àa", "èe", "ée", "ìi", "òo", "ùu"]
        .iter()
        .fold(text.to_string(), |t, pair| {
            let mut pair = pair.chars();
            let accented = pair.next().unwrap();
            t.replace(accented, &format!("{}{mark}", pair.next().unwrap()))
        })
}

#[test]
fn italian_is_italian_at_medium() {
    assert_italian(Medium, SENTENCES);
    assert_italian(Medium, SENTENCES.map(|s| s.replace('\'', "’")));
}

#[test]
fn accents_left_out_or_typed_as_apostrophes() {
    assert_italian(Medium, SENTENCES.map(|s| retyped(s, "")));
    assert_italian(Medium, SENTENCES.map(|s| retyped(s, "'")));
}

#[test]
fn upper_case_and_spaceless_at_high() {
    assert_italian(High, SENTENCES.map(str::to_uppercase));
    assert_italian(High, SENTENCES.map(letters));
    assert_italian(High, SENTENCES.map(|s| letters(s).to_uppercase()));
    assert_italian(
        High,
        SENTENCES.map(|s| retyped(&letters(s), "").to_uppercase()),
    );
}

/// Portuguese ranks just above Italian on this one (0.43 against 0.41) and accepts it: the
/// language is wrong, the verdict isn't (README.md, "Limits").
#[test]
fn italian_that_reads_like_portuguese_is_still_language() {
    let text = "Mia nonna preparava sempre le lasagne la domenica.";
    for detector in detectors(Medium) {
        assert!(detector.detect(text).is_language);
    }
}

#[test]
fn accented_capitals_and_elisions() {
    assert_italian(High, ["CITTÀ", "PERCHÉ", "LIBERTÀ", "GIOVEDÌ"]);
    // Looked up as their parts when the word list doesn't have them whole
    assert_italian(High, ["dell'alba", "un’arancia", "nell'armadio"]);
    assert_eq!(Detector::new().word_language("PERCHÉ"), Some(Lang::It));
}

#[test]
fn junk_is_gibberish_at_high() {
    for detector in detectors(High) {
        for text in JUNK {
            let d = detector.detect(text);
            assert!(!d.is_language, "{text:?}: {} as {:?}", d.score, d.language);
        }
    }
}

#[test]
fn neighbours_keep_their_text() {
    use Lang::{En, Es, Fr};
    for (lang, text) in [
        (En, "Meet me at the usual place at ten"),
        (En, "Send the pasta recipe to my casino friends in Milan"),
        (En, "computer"),
        (Es, "La casa de mi hermana está cerca de la playa"),
        (Es, "No sé si puedo llegar a tiempo a la reunión"),
        (Fr, "La maison de ma sœur est près de la plage"),
        (Fr, "Je ne sais pas si je peux arriver à temps"),
    ] {
        let d = Detector::new().detect(text);
        let verdict = (d.is_language, d.language);
        assert_eq!(verdict, (true, Some(lang)), "{text:?}: {}", d.score);
    }
}

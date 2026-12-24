//! The French pack (docs/languages.md, "Tests"): French text is language and reported as
//! French, French run through ciphers and encodings is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Ten everyday French sentences, written for this test (not from the benchmark corpus).
const SENTENCES: &[&str] = &[
    "Demain matin, nous irons à la plage avec mes cousins.",
    "Où se trouve la gare la plus proche, s'il vous plaît ?",
    "L'enfant a mangé tout le gâteau sans rien dire à personne.",
    "Je ne sais pas si j'arriverai à l'heure à la réunion de ce soir.",
    "Ma grand-mère préparait toujours un poulet rôti le dimanche.",
    "Quelle joie de te revoir après toutes ces années !",
    "Le mot de passe du serveur est écrit dans le cahier bleu.",
    "Rendez-vous sur la place du marché à huit heures du soir.",
    "Ce livre raconte l'histoire d'un petit village dans les montagnes.",
    "Sa sœur a le cœur léger, c'est son anniversaire.",
];

fn french() -> Detector {
    Detector::new().languages(&[Lang::Fr])
}

/// The letters only, no spaces or punctuation (what classical ciphers leave). The library
/// doesn't split tokens of more than 48 letters into words, so those rest on their n-grams.
fn spaceless(s: &str) -> String {
    s.chars().filter(|c| c.is_alphabetic()).collect()
}

/// Without accents, cedillas and ligatures, as text is often typed.
fn accentless(s: &str) -> String {
    s.chars()
        .map(|c| match c {
            'à' | 'â' => "a".to_string(),
            'é' | 'è' | 'ê' | 'ë' => "e".to_string(),
            'î' | 'ï' => "i".to_string(),
            'ô' => "o".to_string(),
            'ù' | 'û' => "u".to_string(),
            'ç' => "c".to_string(),
            'œ' => "oe".to_string(),
            _ => c.to_string(),
        })
        .collect()
}

fn assert_french(text: &str, sensitivity: Sensitivity) {
    for (which, detector) in [("fr", french()), ("all languages", Detector::new())] {
        let d = detector.sensitivity(sensitivity).detect(text);
        assert!(d.is_language, "{text:?} scored {} with {which}", d.score);
        assert_eq!(d.language, Some(Lang::Fr), "{text:?} with {which}");
    }
}

#[test]
fn french_is_french_at_medium() {
    for text in SENTENCES {
        assert_french(text, Sensitivity::Medium);
        assert_french(&accentless(text), Sensitivity::Medium);
        // The typographic apostrophe
        assert_french(&text.replace('\'', "’"), Sensitivity::Medium);
    }
}

#[test]
fn upper_case_and_spaceless_french_at_high() {
    for text in SENTENCES {
        for form in [
            text.to_uppercase(),
            spaceless(text),
            spaceless(text).to_uppercase(),
            spaceless(&accentless(text)).to_uppercase(),
        ] {
            assert_french(&form, Sensitivity::High);
        }
    }
}

/// `c` moved `k` places along a-z (accented letters stay, as in most tools).
fn shift(c: char, k: u8) -> char {
    match c {
        'a'..='z' => ((c as u8 - b'a' + k) % 26 + b'a') as char,
        'A'..='Z' => ((c as u8 - b'A' + k) % 26 + b'A') as char,
        _ => c,
    }
}

fn caesar(s: &str, k: u8) -> String {
    s.chars().map(|c| shift(c, k)).collect()
}

/// A Vigenère key with one wrong letter in five (CLAVE read with LLAVE).
fn wrong_vigenere(s: &str) -> String {
    let mut letters = 0;
    s.chars()
        .map(|c| {
            if !c.is_ascii_alphabetic() {
                return c;
            }
            letters += 1;
            shift(c, if letters % 5 == 1 { 17 } else { 0 })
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
    let mut out = vec![' '; chars.len()];
    for (from, to) in order(chars.len(), rails)
        .into_iter()
        .zip(order(chars.len(), wrong))
    {
        out[to] = chars[from];
    }
    out.into_iter().collect()
}

/// UTF-8 bytes read as Latin-1 (`Ã©tÃ©`). Text with few accents still reads as itself that
/// way (the corpus calls it `mojibake_light`, not junk), so the junk below is dense in them.
fn mojibake(s: &str) -> String {
    s.bytes().map(char::from).collect()
}

#[test]
fn french_junk_is_gibberish_at_high() {
    let s = SENTENCES;
    let junk = [
        caesar(s[0], 3),
        caesar(s[2], 11),
        caesar(&spaceless(s[4]).to_uppercase(), 7),
        s[1].chars().rev().collect(),
        s[3].chars().rev().collect(),
        mojibake("Ça a été très gênant"),
        mojibake("Été très gêné"),
        railfence(s[7], 3, 4),
        railfence(&spaceless(s[8]), 4, 3),
        wrong_vigenere(s[6]),
    ];
    for text in &junk {
        for (which, detector) in [("fr", french()), ("all languages", Detector::new())] {
            let d = detector.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {} with {which}", d.score);
        }
    }
}

#[test]
fn french_case_rules_and_elisions() {
    // Accented capitals, Ç and Œ lower-case to the pack's letters
    for word in ["GARÇON", "ÉLÈVE", "CŒUR", "FORÊT"] {
        assert_french(word, Sensitivity::High);
    }
    // Looked up as their parts when the list doesn't have them whole
    for text in ["l'aube", "l’orage", "qu'elle", "aujourd'hui"] {
        let d = french().sensitivity(Sensitivity::High).detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
    }
    assert_eq!(Detector::new().word_language("ÊTRE"), Some(Lang::Fr));
}

#[test]
fn other_languages_stay_theirs() {
    for (text, lang) in [
        ("The quick brown fox jumps over the lazy dog", Lang::En),
        ("Meet me at the usual place at ten", Lang::En),
        ("Can you send me the report by the end of the day", Lang::En),
        // English words that French text quotes
        ("computer", Lang::En),
        ("the attack", Lang::En),
        (
            "Mañana por la mañana vamos a la playa con mis primos",
            Lang::Es,
        ),
        ("El tren sale de la estación a las ocho", Lang::Es),
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(lang), "{text:?}");
    }
}

//! Unspaced text of exactly 49 letters: one natural sentence per language pack, with the
//! spaces removed, is accepted at the default sensitivity and reported as its language.
//! 48 and 50 letters are checked too, so a cliff on either side of 49 shows up.
//!
//! 49 letters is the longest token `MAX_TOKEN_CHARS` looks up and segments. With
//! `MAX_TOKEN_CHARS = 48` a 49-letter token counted as unknown letters (no word coverage),
//! while the 30-49 calibration bucket was fitted on text that is split into words, so
//! unspaced 49-letter text was rejected in Spanish, Russian, Portuguese, Turkish, Polish
//! and French (English, German, Italian and Dutch happened to pass). Chinese, Korean
//! and Japanese were added to the table when their packs landed; their text is unspaced by nature.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// One natural sentence per language and length, written for this test (not from the
/// benchmark corpus). Unspaced (letters only), `short` is 48 letters, `exact` is 49 and
/// `long` is 50.
struct Case {
    lang: Lang,
    /// 48 letters unspaced.
    short: &'static str,
    /// 49 letters unspaced.
    exact: &'static str,
    /// 50 letters unspaced.
    long: &'static str,
}

const CASES: &[Case] = &[
    Case {
        lang: Lang::En,
        short: "the boy ran to the station because he was late for the train",
        exact: "the boy was running to the station because he was late today",
        long: "the boy was running to the station because he was late to work",
    },
    Case {
        lang: Lang::Es,
        short: "el chico corría hacia la estación porque tenía miedo ayer",
        exact: "el chico corría hacia la estación porque tenía miedo ahora",
        long: "el chico corría hacia la estación porque tenía miedo de algo",
    },
    Case {
        lang: Lang::Ru,
        short: "мальчик бежал к станции потому что он уже опоздал на поезд",
        exact: "мальчик бежал быстро к станции потому что опоздал на поезд",
        long: "мальчик бежал к станции потому что он опоздал на поезд вчера",
    },
    Case {
        lang: Lang::De,
        short: "der junge eilte zur station weil er den zug verpasst hatte",
        exact: "der junge rannte zur station weil er den zug verpasst hatte",
        long: "der junge lief eilig zur station weil er den zug verpasst hat",
    },
    Case {
        lang: Lang::Pt,
        short: "meu irmão correu à estação porque tinha medo de se atrasar",
        exact: "o menino correu à estação porque tinha medo de chegar tarde",
        long: "o menino correu até a estação porque tinha medo de se atrasar",
    },
    Case {
        lang: Lang::Tr,
        short: "çocuk geç kaldığı için istasyona doğru koşarak gitti dün",
        exact: "çocuk geç kaldığı için istasyona doğru koşarak gitti yine",
        long: "çocuk geç kaldığı için istasyona doğru koşarak gitti bugün",
    },
    Case {
        lang: Lang::Pl,
        short: "chłopiec biegł na stację bo bał się że spóźni się na pociąg",
        exact: "chłopiec biegł na stację bo bał się że spóźni się na autobus",
        long: "chłopiec pędził na stację bo bał się że spóźni się na autobus",
    },
    Case {
        lang: Lang::It,
        short: "il ragazzo corse alla stazione perché temeva di far tardi",
        exact: "il ragazzo corse alla stazione perché temeva di fare tardi",
        long: "il ragazzo corse in stazione perché aveva paura di far tardi",
    },
    Case {
        lang: Lang::Fr,
        short: "le garçon courait à la gare parce qu il avait peur du retard",
        exact: "le garçon courait à la gare car il avait peur d être en retard",
        long: "le garçon courait vers la gare car il a peur de rater son train",
    },
    Case {
        lang: Lang::Nl,
        short: "de jongen rende naar het station omdat hij te laat zou zijn",
        exact: "de jongen rende naar het station omdat hij te laat zou komen",
        long: "de jongen rende naar het station omdat hij op tijd wilde zijn",
    },
    Case {
        lang: Lang::Zh,
        short: "那天早上那个男孩因为担心自己上学迟到所以连早饭都没吃连鞋带都来不及系好就匆匆忙忙地跑向了火车站去",
        exact: "那天早上那个男孩因为担心自己上学迟到所以连早饭都没吃连鞋带都来不及系好就匆匆忙忙地跑向了火车站去了",
        long: "那天早上那个男孩因为担心自己上学迟到所以连早饭都没吃连鞋带都来不及系好就匆匆忙忙地跑向了火车站去了吧",
    },
    Case {
        lang: Lang::Ja,
        short: "その朝男の子は学校に遅れるのではないかと心配して朝ごはんも食べずに靴ひもも結ばないまま駅へ走った",
        exact: "その朝男の子は学校に遅れるのではないかと心配になり朝ごはんも食べずに靴ひもも結ばないまま駅へ走った",
        long: "その朝男の子は学校に遅れるのではないかと心配になり朝ごはんも食べずに靴ひもも結ばないまま駅まで走った",
    },
    Case {
        lang: Lang::Ko,
        short: "그날아침에그소년은학교에늦을까봐아침도먹지않고신발끈도제대로매지못하고숨을헐떡이며역까지뛰어갔다",
        exact: "그날아침에그소년은학교에늦을까봐아침도먹지않고신발끈도제대로매지못하고숨을헐떡이며역까지뛰어갔어요",
        long: "그날아침에그소년은학교에늦을까봐아침도먹지않고신발끈도제대로매지못하고숨을헐떡이며역까지뛰어갔습니다",
    },
];

/// The letters only, no spaces or punctuation (what classical ciphers leave).
fn unspaced(s: &str) -> String {
    s.chars().filter(|c| c.is_alphabetic()).collect()
}

/// Every sentence in the table has the letter count its column claims.
#[test]
fn sentences_have_the_letter_counts_they_claim() {
    for case in CASES {
        for (text, want) in [(case.short, 48), (case.exact, 49), (case.long, 50)] {
            let u = unspaced(text);
            assert_eq!(
                u.chars().count(),
                want,
                "{}: {text:?} unspaced is {u:?} ({} letters)",
                case.lang.code(),
                u.chars().count()
            );
        }
    }
}

/// Every language pack compiled in has a case in the table (a new pack must add one).
#[test]
fn every_pack_has_a_case() {
    let mut covered: Vec<Lang> = CASES.iter().map(|c| c.lang).collect();
    covered.sort();
    let mut enabled: Vec<Lang> = Detector::new().enabled().collect();
    enabled.sort();
    assert_eq!(
        covered, enabled,
        "add a 48/49/50-letter sentence for every language pack"
    );
}

/// The unspaced sentence of `want` letters is accepted at Medium and reported as `lang`,
/// on its own pack and with every pack. Returns a description of the first check that
/// failed, if any, so a test can report every language that fails in one run.
fn check(lang: Lang, text: &str, want: usize) -> Option<String> {
    let u = unspaced(text);
    assert_eq!(u.chars().count(), want, "{text:?} unspaced is {u:?}");
    for (name, detector) in [
        ("own pack", Detector::new().languages(&[lang])),
        ("all packs", Detector::new()),
    ] {
        let d = detector.detect(&u);
        if !d.is_language {
            return Some(format!(
                "{}: unspaced {want}-letter {text:?} scored {:.3} at Medium (needs {}) with {name}",
                lang.code(),
                d.score,
                Sensitivity::Medium.min_score()
            ));
        }
        if d.language != Some(lang) {
            return Some(format!(
                "{}: unspaced {want}-letter {text:?} reported as {:?} with {name}",
                lang.code(),
                d.language.map(|l| l.code()),
            ));
        }
    }
    None
}

/// Runs `check` for every case and fails with every language that failed, not just the
/// first, so one run shows the whole set.
fn check_all(want: usize, text_of: impl Fn(&Case) -> &'static str) {
    let failures: Vec<String> = CASES
        .iter()
        .filter_map(|case| check(case.lang, text_of(case), want))
        .collect();
    assert!(
        failures.is_empty(),
        "{} of {} languages rejected an unspaced {want}-letter sentence:\n  {}",
        failures.len(),
        CASES.len(),
        failures.join("\n  ")
    );
}

#[test]
fn unspaced_49_letter_sentence_is_accepted_in_every_language() {
    check_all(49, |case| case.exact);
}

#[test]
fn unspaced_48_and_50_letter_sentences_are_accepted_in_every_language() {
    check_all(48, |case| case.short);
    check_all(50, |case| case.long);
}

//! Which language is reported, and words of another script
//! (docs/analysis/identifiers-and-language-id.md). The benchmark corpus hardly has mixed
//! scripts, and its gate only looks at verdicts, so neither protects these.

use gibberish_or_not::{detect, is_gibberish, Detector, Lang, Sensitivity};

/// The verdict at the default sensitivity, Medium.
fn accepted(text: &str) -> bool {
    detect(text).is_language
}

#[test]
fn words_of_another_script_must_fit_it() {
    for junk in [
        // Russian words with their letters shifted, then random Han
        "Рлнхс ри As she did",
        "痺嘰竑篞蟌 As she did",
    ] {
        assert!(is_gibberish(junk, Sensitivity::High), "{junk}");
    }
    // Names, quotations, abbreviations and languages without a pack
    for text in [
        "The city of 東京 (Tokyo) is big",
        "The word 食べる means to eat",
        "The term 封建 comes from China",
        "Seoul (서울특별시) is the capital of Korea",
        "The novel Война и мир is very long",
        "Kyiv (Київ, Україна) is a city",
        "The Greek word λόγος means word",
        "Компания IBM и HTC представили новый телефон",
        "SQLとHTMLとCSSを勉強中",
        "他用RSA和AES加密文件",
    ] {
        assert!(accepted(text), "{text} scored {}", detect(text).score);
    }
    // Without a pack of the script there is nobody to ask
    let en = Detector::new().languages(&[Lang::En]);
    assert!(en.detect("Рлнхс ри As she did").is_language);
}

#[test]
fn the_words_choose_between_related_languages() {
    for (text, lang) in [
        ("gentil de m'inviter", Lang::Fr),
        ("parents at", Lang::En),
        // One word fits several languages: the lists of words must tell them well apart
        ("computer", Lang::En),
        ("The quick brown fox jumps over the lazy dog", Lang::En),
        ("O menino foi para a escola com a sua mãe", Lang::Pt),
        ("El niño fue a la escuela con su madre", Lang::Es),
        ("Il ragazzo è andato a scuola con sua madre", Lang::It),
        ("De jongen ging met zijn moeder naar school", Lang::Nl),
        ("Der Junge ging mit seiner Mutter zur Schule", Lang::De),
    ] {
        let d = detect(text);
        assert!(d.is_language, "{text} scored {}", d.score);
        assert_eq!(d.language, Some(lang), "{text}");
    }
}

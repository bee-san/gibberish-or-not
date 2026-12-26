//! Identifiers in and around text, words of another script, and which language is reported
//! (docs/analysis/identifiers-and-language-id.md). The benchmark corpus hardly has these
//! forms, so its gate doesn't protect them.

use gibberish_or_not::{detect, is_gibberish, Detector, Lang, Sensitivity};

/// The verdict at the default sensitivity, Medium.
fn accepted(text: &str) -> bool {
    detect(text).is_language
}

#[test]
fn a_certain_identifier_changes_nothing() {
    // Next to a sentence it counts nowhere, so the score is the sentence's own
    for sentence in [
        "Tom wrote it down",
        "Elle est au salon",
        "Der Laden war relativ leer",
        "Я купил новый телефон вчера",
    ] {
        let alone = detect(sentence);
        for id in [
            "1234",
            "2024-01-05",
            "10:30",
            "$5.99",
            "192.168.0.1",
            "v1.2.3",
            "https://example.com/a?b=1",
            "www.example.com",
            "bee@example.com",
            "@bee_san",
            "#hashtag",
            "5f4dcc3b5aa765d61d8327deb882cf99",
            "rtuzpDQo7gVdgOrYTrPB",
            "HTB{n0t_th3_t3xt}",
            "flag:HTB{not_the_text}",
            "HTB-{not_the_text}",
        ] {
            for text in [format!("{sentence} {id}"), format!("{id} {sentence}")] {
                let d = detect(&text);
                assert_eq!(d.score, alone.score, "{text}");
                assert_eq!(d.language, alone.language, "{text}");
            }
        }
    }
}

#[test]
fn many_numbers_dont_hide_a_sentence() {
    let numbers = "1234 5678 9012 3456 7890 ".repeat(6);
    assert!(accepted(&format!("call me {numbers}")));
    assert!(!accepted(&numbers));
}

#[test]
fn a_flag_alone_is_not_language() {
    for text in [
        "flag{looking_again_this_never}",
        "flag:CTF{looking_again_this_never}",
        "CTF-{looking_again_this_never}",
        "(HTB{the_quick_brown_fox})",
    ] {
        assert!(is_gibberish(text, Sensitivity::High), "{text}");
    }
}

#[test]
fn a_key_without_a_digit_is_an_identifier_in_a_sentence() {
    let sentence = "Tom wrote it down.";
    for key in [
        "rtuzpDQoPgVdgOrYTrPB",
        "SGVsbGXgdGhlcmUgZnJpZW",
        "aGVsbG/gdGhlcmUgQmVl==",
    ] {
        assert!(!accepted(key), "{key}");
        let text = format!("{sentence} {key}");
        assert!(accepted(&text), "{text}");
        assert_eq!(detect(&text).language, Some(Lang::En), "{text}");
    }
    // It isn't one without a sentence, and names in camel case are words
    for text in [
        "hHeREoUtHo baLL NoNeININ",
        "rtuzpDQoPgVdgOrYTrPB SGVsbGXgdGhlcmUgZnJpZW",
        "word rtuzpDQoPgVdgOrYTrPB",
    ] {
        assert!(is_gibberish(text, Sensitivity::High), "{text}");
    }
}

#[test]
fn numbers_between_joined_words() {
    for text in [
        "meetmeat10atthestation",
        "attackthecastleatdawn7",
        "the_quick_brown_fox_1",
        "the-treasure-is-buried-under-tree-12",
        "the1 quick2 brown3",
    ] {
        let d = detect(text);
        assert!(d.is_language, "{text} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::En), "{text}");
    }
    // Keys, hashes, encodings, passwords, addresses and junk with a number
    for text in [
        "football1",
        "user1234",
        "5f4dcc3b5aa765d61d8327deb882cf99",
        "SGVsbG8gd29ybGQgaGVsbG8gd29ybGQ=",
        "hello%20world%20again",
        "https://example.com/the/quick/brown/fox/1",
        "meet.me.at.the.station1@example.com",
        "phhwphdw10dwwkhvwdwlrq",
        "xqzvkjwpfmhbt1",
    ] {
        assert!(is_gibberish(text, Sensitivity::High), "{text}");
    }
}

#[test]
fn words_joined_by_punctuation() {
    for text in [
        "the_quick_brown_fox_jumps",
        "meet-me-at-the-station",
        "we.have.found.the.treasure",
        "all+the+king's+horses",
    ] {
        let d = detect(text);
        assert!(d.is_language, "{text} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::En), "{text}");
    }
    for text in ["wkh_txlfn_eurzq_ira", "phhw-ph-dw-wkh-vwdwlrq"] {
        assert!(is_gibberish(text, Sensitivity::High), "{text}");
    }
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

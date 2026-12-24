//! The Russian pack (docs/languages.md, "Tests"): Russian text is language and reported as
//! Russian, Russian run through ciphers and encodings is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Ten everyday Russian sentences, written for this test (not from the benchmark corpus).
const SENTENCES: &[&str] = &[
    "Завтра утром мы с братом поедем на дачу за яблоками.",
    "Подскажите, пожалуйста, где находится ближайшая станция метро?",
    "Мальчик съел весь пирог и никому ничего не сказал.",
    "Не знаю, успею ли я сегодня вечером на собрание.",
    "Бабушка всегда варила борщ по воскресеньям.",
    "Как же я рад снова видеть тебя после стольких лет!",
    "Пароль от сервера записан в синей тетради на столе.",
    "Встречаемся на главной площади в восемь часов вечера.",
    "Эта книга рассказывает историю маленькой деревни на берегу моря.",
    "Пришлите мне отчёт до пятницы, а то начальник рассердится.",
];

fn russian() -> Detector {
    Detector::new().languages(&[Lang::Ru])
}

/// Upper case, as decoders print it.
fn upper(s: &str) -> String {
    s.to_uppercase()
}

/// The letters only, no spaces or punctuation (what classical ciphers leave).
fn spaceless(s: &str) -> String {
    s.chars().filter(|c| c.is_alphabetic()).collect()
}

#[test]
fn russian_is_russian_at_medium() {
    for text in SENTENCES {
        // On its own, and with every language
        for detector in [russian(), Detector::new()] {
            let d = detector.detect(text);
            assert!(d.is_language, "{text:?} scored {}", d.score);
            assert_eq!(d.language, Some(Lang::Ru), "{text:?}");
        }
    }
}

#[test]
fn upper_case_and_spaceless_russian_at_high() {
    for text in SENTENCES {
        for form in [upper(text), spaceless(text), upper(&spaceless(text))] {
            let d = russian().sensitivity(Sensitivity::High).detect(&form);
            assert!(d.is_language, "{form:?} scored {}", d.score);
            assert_eq!(d.language, Some(Lang::Ru), "{form:?}");
        }
    }
}

/// Most people write е for ё.
#[test]
fn yo_can_be_written_as_ye() {
    for text in [
        "Ещё идёт дождь, пойдём домой",
        "Её самолёт прилетел из Орла",
    ] {
        for form in [text.to_string(), text.replace('ё', "е")] {
            let d = russian().detect(&form);
            assert!(d.is_language, "{form:?} scored {}", d.score);
        }
    }
}

/// The spelling of before 1918: ъ at the end of words, ѣ, і, ѳ.
#[test]
fn old_spelling_is_russian() {
    for text in [
        "Онъ долго стоялъ на берегу и смотрѣлъ на рѣку.",
        "Въ этомъ домѣ жила старая княгиня съ двумя дочерьми.",
        "Послѣ обѣда всѣ пошли въ садъ, гдѣ уже цвѣли розы.",
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::Ru), "{text:?}");
    }
}

/// Russian under a cipher or in the wrong encoding, made from SENTENCES by a script.
const JUNK: &[&str] = &[
    // Caesar shift of 3
    "кгехуг цхусп пю ф дугхсп тсзжзп рг жгъц кг вдоснгпл.",
    // Caesar shift of 13
    "щмшидхч южсш осюи ьхэып х ъхчыща ъхдспы ъс ючмфмш.",
    // One step back, upper case, no spaces
    "АЯАТЧЙЯБРДВГЯБЯПЗКЯАНПШОНБНРЙПДРДМЫЮЛ",
    // Atbash
    "фяф шъ а ояы нсрэя эцыъмг мъюа прнуъ нмругфцй уъм!",
    // Reversed
    "?ортем яицнатс яашйажилб ястидохан едг ,атсйулажоп ,етижаксдоП",
    // Reversed
    ".еинарбос ан моречев яндогес я ил юепсу ,юанз еН",
    // Reversed, no spaces
    "яромугеребанинвередйокьнеламюиротситеавызакссарагинкатЭ",
    // Columnar transposition, 4 columns
    "Вемнлолд ечвч.счсаайоивма етая в щ оьсврре гнпавс оеа",
    // Columnar transposition, 7 columns, no spaces
    "Пеённиррмтиакдиндцчришеоыаатлопалсситятьсятчтоне",
    // UTF-8 read as Latin-1
    "Ð\u{93}Ð´Ðµ Ð¼ÐµÑ\u{82}Ñ\u{80}Ð¾?",
    // UTF-8 read as Windows-1251
    "РџСЂРёРІРµС‚, РєР°Рє РґРµР»Р°?",
    // "hello, how are you doing" on a Russian keyboard
    "руддщ, рщц фку нщг вщштп",
];

#[test]
fn russian_junk_is_gibberish_at_high() {
    for text in JUNK {
        for detector in [russian(), Detector::new()] {
            let d = detector.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {}", d.score);
        }
    }
}

#[test]
fn russian_case_rules() {
    // Ё and Й lower-case to the pack's letters
    for word in ["ЕЩЁ", "РОССИЙСКИЙ", "САМОЛЁТ"] {
        let d = russian().sensitivity(Sensitivity::High).detect(word);
        assert!(d.is_language, "{word:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::Ru), "{word:?}");
    }
    assert_eq!(Detector::new().word_language("ЕЩЁ"), Some(Lang::Ru));
}

#[test]
fn english_stays_english() {
    for text in [
        "The quick brown fox jumps over the lazy dog",
        "Can you send me the report by the end of the day please",
    ] {
        let d = Detector::new().detect(text);
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::En), "{text:?}");
    }
}

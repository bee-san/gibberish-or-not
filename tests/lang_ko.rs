//! The Korean pack (docs/languages.md, "Tests"): Korean text is language and reported as
//! Korean, Korean run through ciphers and encodings is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Ten everyday Korean sentences, written for this test (not from the benchmark corpus).
const KOREAN: [&str; 10] = [
    "내일 아침에 동생이랑 같이 시장에 가려고 해요.",
    "실례합니다, 가장 가까운 지하철역이 어디에 있어요?",
    "아이가 케이크를 다 먹고 아무에게도 말하지 않았다.",
    "오늘 저녁 회의에 늦지 않게 도착할 수 있을지 모르겠다.",
    "할머니는 일요일마다 맛있는 국수를 만들어 주셨다.",
    "이렇게 오랜만에 다시 만나게 되어서 정말 반갑습니다!",
    "서버 비밀번호는 책상 위에 있는 파란 공책에 적혀 있습니다.",
    "우리는 저녁 여덟 시에 중앙 광장에서 만나기로 했다.",
    "이 책은 바닷가 작은 마을의 역사를 이야기한다.",
    "금요일까지 보고서를 보내 주세요, 안 그러면 부장님이 화를 내실 거예요.",
];

/// Made from the sentences above by a script.
const SCRAMBLED: &[&str] = &[
    // Every syllable 1 code point on
    "낵읽 악칩엑 돚샞익랒 갚익 식잦엑 각력곡 핵욕.",
    // Every syllable 588 code points on: the next first consonant
    "지 캑즌 빠땃까 짝즌 바즐즤 젹싸믈 지쟈끼간따.",
    // Every syllable 5,000 code points on
    "괨꽘뾈 뛤꽘롐촄 왬 췁쁨 괨캼궴쀔음 쵘봼놤 괮괼왬.",
    // Reversed
    "?요어있 에디어 이역철하지 운까가 장가 ,다니합례실",
    // Reversed
    ".다겠르모 지을있 수 할착도 게않 지늦 에의회 녁저 늘오",
    // Reversed, no spaces
    "다셨주어들만를수국는있맛다마일요일는니머할",
    // Columnar transposition, 4 columns
    "게만시게서 니이오 만되정갑! 에   반다렇랜다나어말습",
    // Rail fence, 5 rails
    "우덟광로리여  장기 는 시앙에나했 녁에중서만다저  .",
    // UTF-8 read as Latin-1
    "ì\u{9D}´ ì±\u{85}ì\u{9D}\u{80} ë°\u{94}ë\u{8B}·ê°\u{80} ì\u{9E}\u{91}ì\u{9D}\u{80} ë§\u{88}ì\u{9D}\u{84}",
    // EUC-KR read as Latin-1
    "ÀÌ Ã¥Àº ¹Ù´å°¡ ÀÛÀº ¸¶À»ÀÇ ¿ª»ç¸¦ ÀÌ¾ß±âÇÑ´Ù.",
    // UTF-16 with its bytes swapped
    "䓅瓇¬Ï瓇泐粹\u{E4B2}㦺\u{E0AC}䓅㒻",
    // "안녕하세요 반갑습니다" typed on an English keyboard
    "dkssudgktpdy qksrkqtmqslek",
];

fn only_korean(sensitivity: Sensitivity) -> Detector {
    Detector::new()
        .languages(&[Lang::Ko])
        .sensitivity(sensitivity)
}

#[track_caller]
fn assert_korean(detector: &Detector, text: &str) {
    let found = detector.detect(text);
    assert_eq!(
        (found.is_language, found.language),
        (true, Some(Lang::Ko)),
        "{text:?} scored {}",
        found.score
    );
}

#[test]
fn sentences_at_medium() {
    for text in KOREAN {
        assert_korean(&only_korean(Sensitivity::Medium), text);
        assert_korean(&Detector::new(), text);
    }
}

/// Hangul has no upper case, so the other form is the one without spaces.
#[test]
fn sentences_without_spaces_at_high() {
    for text in KOREAN {
        let letters: String = text.chars().filter(|c| c.is_alphabetic()).collect();
        assert_korean(&only_korean(Sensitivity::High), &letters);
    }
}

#[test]
fn scrambled_korean_is_gibberish_at_high() {
    for detector in [
        only_korean(Sensitivity::High),
        Detector::new().sensitivity(Sensitivity::High),
    ] {
        for text in SCRAMBLED {
            let found = detector.detect(text);
            assert!(!found.is_language, "{text:?} scored {}", found.score);
        }
    }
}

/// A known limit: without spaces, some transpositions keep enough short Korean words to pass
/// at Medium and High (this one: 7 columns of a sentence above). Low rejects it.
#[test]
fn a_transposition_that_only_low_rejects() {
    let text = "밀에에서책란습호는혀버상공니는파있비위책다번있적";
    assert!(!only_korean(Sensitivity::Low).detect(text).is_language);
    assert!(only_korean(Sensitivity::High).detect(text).is_language);
}

/// `눈보라` is in the word list, the forms with particles needn't be.
#[test]
fn a_noun_with_its_particles() {
    for text in ["눈보라가", "눈보라를", "눈보라에서는", "눈보라처럼"] {
        assert_korean(&only_korean(Sensitivity::High), text);
    }
}

/// Latin names and what isn't language at all, glued to Korean as it is written.
#[test]
fn korean_with_latin_and_identifiers() {
    for text in [
        "저는 Python을 매일 씁니다",
        "비밀번호는 hunter2입니다",
        "정답은 flag{k0rean_1s_fun} 입니다",
        "그는 2019년 3월 5일에 서울에서 태어났다",
    ] {
        assert_korean(&Detector::new(), text);
    }
}

/// Two thirds Latin letters: language, but both packs are sure of their part, and the Latin
/// packs are asked first, so it is reported as English.
#[test]
fn mostly_latin_letters() {
    let text = "저는 Python과 JavaScript를 씁니다";
    assert_korean(&only_korean(Sensitivity::Medium), text);
    assert!(Detector::new().detect(text).is_language);
}

/// Longer than nearly every Korean text in the corpus's dev split.
#[test]
fn a_paragraph() {
    assert_korean(
        &Detector::new().sensitivity(Sensitivity::Low),
        &KOREAN.join(" "),
    );
}

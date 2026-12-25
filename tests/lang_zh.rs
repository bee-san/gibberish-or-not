//! The Chinese pack (docs/languages.md, "Tests"): Chinese in Simplified and in Traditional
//! characters is language and reported as Chinese; Chinese in the wrong order, under the
//! wrong key or in the wrong encoding is not.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Everyday sentences written for this test (not from the benchmark corpus), in Simplified
/// and in Traditional characters.
const PAIRS: [(&str, &str); 10] = [
    (
        "明天早上我们坐火车去北京看朋友。",
        "明天早上我們坐火車去北京看朋友。",
    ),
    ("请问最近的地铁站怎么走？", "請問最近的地鐵站怎麼走？"),
    (
        "他把钥匙忘在办公室里了，只好又跑回去拿。",
        "他把鑰匙忘在辦公室裡了，只好又跑回去拿。",
    ),
    (
        "这家饭馆的牛肉面又便宜又好吃。",
        "這家飯館的牛肉麵又便宜又好吃。",
    ),
    (
        "服务器的密码写在桌子上的蓝色笔记本里。",
        "伺服器的密碼寫在桌子上的藍色筆記本裡。",
    ),
    (
        "如果下雨，我们就在家里看电影。",
        "如果下雨，我們就在家裡看電影。",
    ),
    (
        "老师让我们用中文写一篇关于春节的文章。",
        "老師讓我們用中文寫一篇關於春節的文章。",
    ),
    (
        "科学家发现了一种新的方法来保存食物。",
        "科學家發現了一種新的方法來保存食物。",
    ),
    (
        "会议推迟到下星期三下午两点举行。",
        "會議推遲到下星期三下午兩點舉行。",
    ),
    (
        "孩子们在公园里一边唱歌一边跳舞。",
        "孩子們在公園裡一邊唱歌一邊跳舞。",
    ),
];

fn chinese() -> Detector {
    Detector::new().languages(&[Lang::Zh])
}

fn assert_chinese(detector: &Detector, text: &str) {
    let d = detector.detect(text);
    assert!(d.is_language, "{text:?} scored {}", d.score);
    assert_eq!(d.language, Some(Lang::Zh), "{text:?}");
}

#[test]
fn both_scripts_are_chinese_at_medium() {
    for (simplified, traditional) in PAIRS {
        for detector in [chinese(), Detector::new()] {
            assert_chinese(&detector, simplified);
            assert_chinese(&detector, traditional);
        }
    }
}

#[test]
fn sentences_without_punctuation_at_high() {
    let high = chinese().sensitivity(Sensitivity::High);
    for text in PAIRS.iter().flat_map(|p| [p.0, p.1]) {
        let letters: String = text.chars().filter(|c| c.is_alphabetic()).collect();
        assert_chinese(&high, &letters);
    }
}

#[test]
fn traditional_characters_read_as_simplified() {
    for (simplified, traditional) in [("我们明天见", "我們明天見"), ("学习汉语", "學習漢語")]
    {
        let score = |t| chinese().detect(t).score;
        assert_eq!(score(simplified), score(traditional));
    }
    for word in ["学校", "學校"] {
        assert_eq!(Detector::new().word_language(word), Some(Lang::Zh));
    }
}

/// Short classical Chinese is the pack's weak spot (languages/zh/README.md, "Limits").
#[test]
fn classical_chinese_at_high() {
    let high = chinese().sensitivity(Sensitivity::High);
    for text in [
        "学而时习之，不亦说乎？有朋自远方来，不亦乐乎？",
        "天下大勢，分久必合，合久必分。",
    ] {
        assert_chinese(&high, text);
    }
}

#[test]
fn identifiers_in_chinese_are_neutral() {
    for text in [
        "答案是flag{th1s_1s_a_fl4g}，请把它发给我",
        "他在这家公司工作了6年，现在想换工作。",
        "请把报告发到 admin@example.com 谢谢大家",
    ] {
        assert_chinese(&Detector::new(), text);
    }
}

/// Each made from one of the sentences above by a script.
const JUNK: [&str; 13] = [
    // Reversed
    "。友朋看京北去车火坐们我上早天明",
    // Reversed
    "。拿去回跑又好只，了裡室公辦在忘匙鑰把他",
    // Reversed, no punctuation
    "里本记笔色蓝的上子桌在写码密的器务服",
    // Reversed, no punctuation
    "章文的節春於關篇一寫文中用們我讓師老",
    // Rail fence with 3 rails, read with 2
    "服的密色桌记蓝里本器务写的上码笔在。子",
    // Rail fence with 4 rails, read with 3
    "他在又公辦，回好只去匙。拿鑰裡忘把室跑了",
    // Columnar transposition, the wrong key
    "文文师关让用的中一老篇春们节章写。我于",
    // Columnar transposition, the wrong key
    "方發物食新現家保的種學存來一科。法了",
    // Every code point moved by 77
    "豄阻杍逞监坽锎符恛井趽？",
    // Every code point moved by 1500
    "泟酌榄陎堌叧毻泻句叧夤坅劺蟥踨。",
    // UTF-8 read as Shift JIS
    "霑吝ｮｶ鬣ｭ鬥逧迚幄ｉ髱｢蜿井ｾｿ螳懷処螂ｽ蜷縲",
    // UTF-8 read as UTF-16
    "ꛥ\u{e682}鲞룤\u{e98b}ꢛ볯\u{e68c}醈믤\u{e5ac}놰鳥\u{e5a8}뚮蟩\u{e78c}讜铧\u{e5b5}놽胣₂",
    // UTF-8 read as GBK
    "瀛╁瓙鍊戝湪鍏鍦掕！涓閭婂敱姝屼竴閭婅烦鑸炪",
];

#[test]
fn chinese_junk_is_gibberish_at_high() {
    for text in JUNK {
        for detector in [chinese(), Detector::new()] {
            let d = detector.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {}", d.score);
        }
    }
}

#[test]
fn english_with_a_chinese_pack_stays_english() {
    let d = Detector::new().detect("Please send the signed contract back before Friday");
    assert!(d.is_language);
    assert_eq!(d.language, Some(Lang::En));
}

/// `n` texts of 2 to 30 characters drawn from `alphabet`, always the same ones.
fn random_texts(n: usize, alphabet: &[char]) -> Vec<String> {
    let mut state = 20_261_225_u64;
    let mut next = |below: usize| {
        // SplitMix64
        state = state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        ((z ^ (z >> 31)) % below as u64) as usize
    };
    (0..n)
        .map(|_| {
            let length = 2 + next(29);
            (0..length)
                .map(|_| alphabet[next(alphabet.len())])
                .collect()
        })
        .collect()
}

fn accepted(texts: &[String], detector: &Detector) -> usize {
    texts
        .iter()
        .filter(|t| detector.detect(t).is_language)
        .count()
}

#[test]
fn random_characters_are_gibberish() {
    let sets: [(&str, Vec<char>); 4] = [
        (
            "CJK Unified Ideographs",
            ('\u{4e00}'..='\u{9fff}').collect(),
        ),
        ("Extension A", ('\u{3400}'..='\u{4dbf}').collect()),
        ("Extension B", ('\u{20000}'..='\u{2a6df}').collect()),
        ("Latin", ('a'..='z').collect()),
    ];
    for (name, set) in sets {
        let texts = random_texts(1000, &set);
        let n = accepted(&texts, &chinese().sensitivity(Sensitivity::High));
        assert!(n <= 10, "{name}: {n} of 1000 accepted");
    }
}

#[test]
fn keyboard_mash_is_gibberish_at_high() {
    for text in [
        "asdfghjkl",
        "sdkfjhsdkjfh",
        "lkjasdf lkjwer oiuxcv",
        "asdf我jkl的qwer",
        "的的的的的的",
        "啊啊啊啊啊啊啊",
    ] {
        for detector in [chinese(), Detector::new()] {
            let d = detector.sensitivity(Sensitivity::High).detect(text);
            assert!(!d.is_language, "{text:?} scored {}", d.score);
        }
    }
}

#[test]
fn chinese_with_latin_words() {
    for text in [
        "我今天用Python写了一个小程序。",
        "我们在Google上搜索这个问题",
        "这个app很好用",
    ] {
        assert_chinese(&Detector::new(), text);
    }
    let d = Detector::new().detect("The word 谢谢 means thank you in Chinese");
    assert!(d.is_language);
    assert_eq!(d.language, Some(Lang::En));
}

/// Too short to tell: no panic, and not language at the default sensitivity.
#[test]
fn empty_and_one_character() {
    for text in ["", " ", "\u{3000}", "。", "？！", "我", "𠀀"] {
        for detector in [chinese(), Detector::new()] {
            assert!(!detector.detect(text).is_language, "{text:?}");
        }
    }
}

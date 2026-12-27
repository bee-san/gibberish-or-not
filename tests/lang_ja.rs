//! The Japanese pack (docs/languages.md, "Tests"): Japanese is accepted and reported as
//! Japanese; the same characters in another order or read in the wrong encoding aren't.

use gibberish_or_not::{Detector, Lang, Sensitivity};

/// Written for this test (not from the benchmark corpus or the training texts).
const SENTENCES: [&str; 10] = [
    "駅前の本屋で料理の本を二冊買いました。",
    "弟はまだ宿題が終わっていないようです。",
    "このパスワードは誰にも教えないでください。",
    "来週の土曜日、みんなで山に登りませんか？",
    "冷蔵庫の中に牛乳が残っているか見てきて。",
    "祖母は毎朝、庭の花に水をやっている。",
    "コンピューターが突然動かなくなって困っています。",
    "雪のせいで電車が一時間も遅れたらしい。",
    "もっと早く言ってくれれば手伝ったのに。",
    "彼女の新しい小説は来月出版される予定だ。",
];

/// Made from SENTENCES by a script.
const JUNK: [&str; 12] = [
    // Reversed
    "。たしまい買冊二を本の理料で屋本の前駅",
    // Reversed
    "。すでうよいないてっわ終が題宿だまは弟",
    // Rail fence, 3 rails
    "こワ誰えく。のスーはに教なでだいパドもいさ",
    // Rail fence, 4 rails
    "来、にか週日み山登ん？の曜んでりせ土なま",
    // Columnar transposition, 5 columns
    "のがるて冷にっ見中残か。蔵牛てて庫乳いき",
    // Columnar transposition, 7 columns
    "ピ然て。タなてコがなまーくいュ動困ン突っすーかっ",
    // Every code point 3 further
    "祙毐ひ毑朠、庰ぱ芴の氷ゕょてどぇゎ。",
    // Every code point 11 back
    "影奨っ斥が〹射誡つ杚曽凯爽おめむ乽宏さ。",
    // UTF-8 read as GBK
    "闆銇銇涖亜銇ч浕杌娿亴涓鏅傞枔銈傞亝銈屻仧銈夈仐銇勩",
    // UTF-8 read as Latin-1
    "ã\u{82}\u{82}ã\u{81}£ã\u{81}¨æ\u{97}©ã\u{81}\u{8f}è¨\u{80}",
    // Shift JIS read as Windows-1252
    "‚à‚Á‚Æ‘‚\u{ad}Œ¾‚Á‚Ä‚\u{ad}‚ê‚ê‚ÎŽè“`‚Á‚½‚Ì‚ÉB",
    // EUC-JP read as Shift JIS
    "･ｳ･\u{e298}ﾔ･蝪ｼ･ｿ｡ｼ､ｬﾆﾍﾁｳﾆｰ､ｫ､ﾊ､ｯ､ﾊ､ﾃ､ﾆｺ､､ﾃ､ﾆ､､､ﾞ､ｹ｡｣",
];

/// The verdict of every language's pack together, and that of the Japanese one alone.
fn assert_japanese(text: &str, sensitivity: Sensitivity) {
    let all = Detector::new().sensitivity(sensitivity);
    for detector in [all.clone(), all.languages(&[Lang::Ja])] {
        let found = detector.detect(text);
        assert_eq!(found.language, Some(Lang::Ja), "{text}: {}", found.score);
        assert!(found.is_language, "{text}: {}", found.score);
    }
}

#[test]
fn sentences_at_medium() {
    for text in SENTENCES {
        assert_japanese(text, Sensitivity::Medium);
    }
}

#[test]
fn without_punctuation_at_high() {
    for text in SENTENCES {
        let bare: String = text.chars().filter(|c| c.is_alphabetic()).collect();
        assert_japanese(&bare, Sensitivity::High);
    }
}

#[test]
fn junk_at_high() {
    let all = Detector::new().sensitivity(Sensitivity::High);
    for text in JUNK {
        for detector in [all.clone(), all.clone().languages(&[Lang::Ja])] {
            let found = detector.detect(text);
            assert!(!found.is_language, "{text}: {}", found.score);
        }
    }
}

/// Short everyday phrases, and words in each of the scripts.
#[test]
fn phrases_and_words() {
    for text in [
        "おはようございます",
        "ごめんなさい",
        "大丈夫ですか？",
        "わかりました",
        "パスワード",
        "東京タワー",
        "新幹線のホーム",
        "株式会社",
    ] {
        assert_japanese(text, Sensitivity::Medium);
    }
}

/// Words that Chinese writes with the same characters: accepted, but reported as Chinese
/// (languages/ja/README.md, "Limits").
#[test]
fn words_shared_with_chinese() {
    for text in ["大丈夫？", "新幹線"] {
        for detector in [Detector::new(), Detector::new().languages(&[Lang::Ja])] {
            let found = detector.detect(text);
            assert!(found.is_language, "{text}: {}", found.score);
        }
    }
}

#[test]
fn kana_only() {
    for text in [
        "ひらがなだけでかいたぶんしょうです",
        "きょうはとてもいいてんきですね",
        "インターネットサービス",
    ] {
        assert_japanese(text, Sensitivity::High);
    }
}

/// The kanji and the kana spelling of before 1946.
#[test]
fn old_spelling() {
    for text in [
        "私は其の晩も亦、一人で散歩に出掛けたのであつた。",
        "彼は靜かに立上つて、窓の外を眺めてゐた。",
        "さう云ふ事は學校では敎へて呉れない。",
    ] {
        assert_japanese(text, Sensitivity::Medium);
    }
}

/// Latin words, numbers and identifiers are common inside Japanese.
#[test]
fn mixed_with_latin() {
    for text in [
        "Pythonでプログラムを書くのが好きです",
        "答えはflag{k4nj1_and_k4n4}です。",
        "2024年3月15日に東京で会いましょう",
    ] {
        assert_japanese(text, Sensitivity::Medium);
    }
}

#[test]
fn other_languages_are_not_japanese() {
    for text in [
        "The train to Kyoto leaves at half past nine",
        "今天天气很好，我们一起去公园玩吧。",
        "这个问题我们明天再讨论。",
        "오늘은 날씨가 정말 좋네요",
    ] {
        let found = Detector::new().detect(text);
        assert_ne!(found.language, Some(Lang::Ja), "{text}: {}", found.score);
    }
}

/// Made by a script with a fixed seed: four of SENTENCES with their characters shuffled, and
/// 18 characters drawn at random. Shorter random strings pass more often (README, "Limits").
const RANDOM: [&str; 12] = [
    // Shuffled
    "教ないいだはスドこワでくのもさにー誰パえ",
    "でかりまん曜週山の来せ土ん日に登なみ",
    "かっる乳牛いて蔵がの中残ててき庫見冷に",
    "庭にの毎る祖花や母をは朝ていっ水",
    // Hiragana
    "げれゅろぼはづっゆべにぎだふぷつるば",
    "ぐゆぼゆぐぶゆでととよわぬゆめげぺゃ",
    // Katakana
    "メウベッンサゼデムベウバテプポフユガ",
    "ケヨノズマグウウペバシメブハジレビグ",
    // Kanji
    "沮鹿皡鲕疱斎鲐栮鸸磗罝扐鹠忒賕注錐黹",
    "緐啯呍疼盖鳇砅嘭誒帄諟潟嶍氡髕錬瑆鍕",
    // All three
    "強鼺バぜ鷮もア珛げじざ肊み韥穧げろネ",
    "齄膼穭ャ啞押コほ啞鹝曓ベね遷良あかウ",
];

/// Rows of a Japanese keyboard: the kana printed on the keys, and Latin letters typed with a
/// Japanese input method on.
const KEYBOARD: [&str; 4] = [
    "たていすかんなにらせちとしはきくまのりれ",
    "ちとしはきくまのりれけむつさそひこみもねるめ",
    "あsdfghjklあsdfghjkl",
    "くぇrちゅいおpくぇrちゅいおp",
];

fn assert_junk(texts: &[&str], sensitivity: Sensitivity) {
    let all = Detector::new().sensitivity(sensitivity);
    for text in texts {
        for detector in [all.clone(), all.clone().languages(&[Lang::Ja])] {
            let found = detector.detect(text);
            assert!(!found.is_language, "{text}: {}", found.score);
        }
    }
}

#[test]
fn random_characters_at_high() {
    assert_junk(&RANDOM, Sensitivity::High);
}

#[test]
fn keyboard_mash_at_high() {
    assert_junk(&KEYBOARD, Sensitivity::High);
}

/// Nothing to judge: punctuation alone, a single character, no text at all.
#[test]
fn punctuation_and_single_characters() {
    assert_junk(
        &[
            "",
            "　",
            "。",
            "、。！？",
            "「」『』（）",
            "・・・ーー〜〜",
            "あ",
            "ア",
            "木",
        ],
        Sensitivity::High,
    );
}

/// Full-width Latin letters and digits and half-width katakana read as the usual ones.
#[test]
fn full_width_forms() {
    let ja = Detector::new().languages(&[Lang::Ja]);
    for (usual, other) in [
        (
            "Pythonでプログラムを書くのが好きです",
            "Ｐｙｔｈｏｎでプログラムを書くのが好きです",
        ),
        (
            "Pythonでプログラムを書くのが好きです",
            "Ｐｙｔｈｏｎでﾌﾟﾛｸﾞﾗﾑを書くのが好きです",
        ),
        (
            "2024年3月15日に東京で会いましょう",
            "２０２４年３月１５日に東京で会いましょう",
        ),
        ("パスワード", "ﾊﾟｽﾜｰﾄﾞ"),
        ("インターネットサービス", "ｲﾝﾀｰﾈｯﾄｻｰﾋﾞｽ"),
        (
            "このパスワードは誰にも教えないでください。",
            "このﾊﾟｽﾜｰﾄﾞは誰にも教えないでください｡",
        ),
    ] {
        assert_japanese(other, Sensitivity::Medium);
        assert_eq!(ja.detect(usual).score, ja.detect(other).score, "{other}");
    }
    assert_eq!(ja.word_language("ﾊﾟｽﾜｰﾄﾞ"), ja.word_language("パスワード"));
}

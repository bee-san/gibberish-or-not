//! The Portuguese pack (docs/languages.md, "Tests"): Portuguese, of Brazil and of Portugal, is
//! language and reported as Portuguese; run through ciphers and encodings it is not.

use gibberish_or_not::{Detection, Detector, Lang, Sensitivity};

/// Everyday sentences written for this test (not from the benchmark corpus), and the same
/// without accents, as they are often typed.
const SENTENCES: [(&str, &str); 10] = [
    (
        "Amanhã de manhã vamos à praia com os meus primos.",
        "Amanha de manha vamos a praia com os meus primos.",
    ),
    (
        "Você sabe onde fica a estação de trem mais próxima?",
        "Voce sabe onde fica a estacao de trem mais proxima?",
    ),
    (
        "O menino comeu o bolo inteiro sem dizer nada a ninguém.",
        "O menino comeu o bolo inteiro sem dizer nada a ninguem.",
    ),
    (
        "Ainda não sei se consigo chegar a tempo da reunião.",
        "Ainda nao sei se consigo chegar a tempo da reuniao.",
    ),
    (
        "A minha avó fazia sempre feijão com arroz aos domingos.",
        "A minha avo fazia sempre feijao com arroz aos domingos.",
    ),
    (
        "Que alegria ver-te outra vez depois de tantos anos!",
        "Que alegria ver-te outra vez depois de tantos anos!",
    ),
    (
        "A senha do servidor está escrita no caderno azul.",
        "A senha do servidor esta escrita no caderno azul.",
    ),
    (
        "Encontramo-nos na praça do mercado às oito da noite.",
        "Encontramo-nos na praca do mercado as oito da noite.",
    ),
    (
        "Este livro conta a história de uma pequena aldeia nas montanhas.",
        "Este livro conta a historia de uma pequena aldeia nas montanhas.",
    ),
    (
        "Por favor, me mande o relatório antes de sexta-feira.",
        "Por favor, me mande o relatorio antes de sexta-feira.",
    ),
];

/// What the Portuguese pack alone says, and what the detector says with every language.
fn both(text: &str, sensitivity: Sensitivity) -> [Detection; 2] {
    [Detector::new().languages(&[Lang::Pt]), Detector::new()]
        .map(|detector| detector.sensitivity(sensitivity).detect(text))
}

#[track_caller]
fn portuguese(text: &str, sensitivity: Sensitivity) {
    for d in both(text, sensitivity) {
        assert!(d.is_language, "{text:?} scored {}", d.score);
        assert_eq!(d.language, Some(Lang::Pt), "{text:?}");
    }
}

#[test]
fn sentences_at_medium() {
    for (text, plain) in SENTENCES {
        portuguese(text, Sensitivity::Medium);
        portuguese(plain, Sensitivity::Medium);
    }
}

#[test]
fn capitals_and_no_spaces_at_high() {
    for text in SENTENCES.iter().flat_map(|(text, plain)| [text, plain]) {
        let letters = text.replace(|c: char| !c.is_alphabetic(), "");
        portuguese(&text.to_uppercase(), Sensitivity::High);
        portuguese(&letters, Sensitivity::High);
        portuguese(&letters.to_uppercase(), Sensitivity::High);
    }
}

/// The spelling of books printed before the reforms of 1911 and 1943.
#[test]
fn old_spelling() {
    for text in [
        "Elle foi á pharmacia buscar o remedio para a creança.",
        "Hontem á noite ouvi aquella historia do principio ao fim.",
    ] {
        portuguese(text, Sensitivity::Medium);
    }
}

/// Pieces of `SENTENCES` as a wrong key or decoder leaves them.
#[test]
fn junk_at_high() {
    for text in [
        // Caesar shifts of 3, 11 and 7
        "Dpdqkã gh pdqkã ydprv à sudld frp rv phxv sulprv.",
        "Z xpytyz nzxpf z mzwz tyeptcz dpx otkpc ylol l ytyrféx.",
        "HTPUOHHCÓMHGPHZLTWYLMLPQÃVJVTHYYVGHVZKVTPUNVZ",
        // Read backwards
        "?amixórp siam mert ed oãçatse a acif edno ebas êcoV",
        ".oãinuer ad opmet a ragehc ogisnoc es ies oãn adniA",
        // UTF-8 read as Latin-1
        "SÃ£o irmÃ£os, nÃ£o sÃ£o?",
        "NÃ£o hÃ¡ pÃ£o nem maÃ§Ã£",
        // A rail fence of four rails, and a columnar transposition of five columns
        "Aaer tco. h sro áeia an lsnd vdetsr odraueoiscnez",
        "Eiohruqaaohsvniimulnnatrtsaaedatseoatdpnesalcaóeeaimn",
        // A Vigenère key with one wrong letter in four
        "Enccntromo-ncs na draça ro mefcadc às oiho da boits.",
    ] {
        for d in both(text, Sensitivity::High) {
            assert!(!d.is_language, "{text:?} scored {}", d.score);
        }
    }
}

#[test]
fn accented_capitals() {
    for word in ["CORAÇÃO", "IRMÃOS", "LIÇÕES", "VOCÊ", "LÂMPADA", "Ótimo"] {
        portuguese(word, Sensitivity::High);
    }
    assert_eq!(Detector::new().word_language("NÃO"), Some(Lang::Pt));
}

/// The languages whose short texts look most like Portuguese, and English.
#[test]
fn neighbours_keep_their_texts() {
    for (language, texts) in [
        (
            Lang::Es,
            [
                "Mañana por la mañana vamos a la playa con mis primos.",
                "El niño se comió todo el pastel sin decir nada.",
                "La clave del servidor está en el cuaderno azul.",
            ],
        ),
        (
            Lang::Fr,
            [
                "Demain matin, nous irons à la plage avec mes cousins.",
                "J'ai vu ce film hier soir avec ma sœur.",
                "Elle a posé ses clés sur la table.",
            ],
        ),
        (
            Lang::En,
            [
                "Meet me at the usual place at ten",
                "The boy ate the whole cake without a word",
                "computer",
            ],
        ),
    ] {
        for text in texts {
            let d = Detector::new().detect(text);
            assert!(d.is_language, "{text:?} scored {}", d.score);
            assert_eq!(d.language, Some(language), "{text:?}");
        }
    }
}

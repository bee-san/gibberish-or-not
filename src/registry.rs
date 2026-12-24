//! The built-in language packs, parsed once.
//!
//! One line per language, under its marker: a language's pull request adds only its line
//! here (and files under `languages/<code>/`), so the language PRs don't conflict
//! (`docs/languages.md`). The Cargo feature of each language is declared in Cargo.toml
//! already; it is a no-op until the language's line is here.

use alloc::{boxed::Box, sync::Arc, vec::Vec};
use once_cell::race::OnceBox;

use crate::pack::Pack;


#[allow(unused_mut)]
fn load() -> Vec<Arc<Pack>> {
    extern crate std;
    let mut v = Vec::new();
    let dir = std::format!("{}/languages", std::env::var("GON_ROOT").expect("GON_ROOT"));
    let list = std::env::var("GON_LANGS").expect("GON_LANGS");
    for code in list.split(',') {
        let m = std::fs::read(std::format!("{dir}/{code}/model.bin")).unwrap();
        let c = std::fs::read_to_string(std::format!("{dir}/{code}/calibration.txt")).unwrap();
        v.push(Arc::new(Pack::from_static(Box::leak(m.into_boxed_slice()), Box::leak(c.into_boxed_str())).unwrap()));
    }
    v
}

/// The packs of every language compiled in.
pub(crate) fn builtin() -> &'static [Arc<Pack>] {
    static PACKS: OnceBox<Vec<Arc<Pack>>> = OnceBox::new();
    PACKS.get_or_init(|| Box::new(load()))
}

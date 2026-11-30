// The API of the JavaScript version: what the readings of the Python version (parity.test.js)
// do not cover.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, relative as relativePath } from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { createEiyomi, loadEiyomi } from "../src/eiyomi.js";
import { loadRules } from "../src/rules.js";
import { loadWords } from "../src/words.js";

const eiyomi = await loadEiyomi();

test("the examples of the README", () => {
  assert.equal(eiyomi.toKatakana("station"), "ステーション");
  assert.equal(eiyomi.readWord("OpenAI's"), "オープンエーアイズ");
  assert.equal(eiyomi.readWord("the", { nextWord: "apple" }), "ジ");
  assert.equal(eiyomi.readOrdinal("21st"), "トゥエンティーファースト");
  assert.deepEqual(eiyomi.splitWords("HTMLParser"), ["HTML", "Parser"]);
  assert.equal(eiyomi.isAcronym("HTML"), true);
  assert.equal(eiyomi.spellLetters("HTML"), "エイチティーエムエル");
  assert.equal(eiyomi.isTitle("Mr."), true);
  assert.equal(eiyomi.titles.mr, "ミスター");
  assert.ok(Object.isFrozen(eiyomi.titles));
});

// The same cases as test_the_before_next_word of the Python tests.
test("the article the is read by the next word", () => {
  // ジ before a vowel sound, which the reading of the next word tells (hour, FBI; not one,
  // user, URL); a word spelled with w or y begins with a consonant (year イヤー).
  const cases = {
    apple: "ジ", hour: "ジ", honest: "ジ", FBI: "ジ", X: "ジ", "8th": "ジ", "Apple's": "ジ", Ubuntu: "ジ",
    one: "ザ", user: "ザ", URL: "ザ", European: "ザ", year: "ザ", wool: "ザ", woman: "ザ", "1st": "ザ", book: "ザ",
    // Words readWord does not read.
    3: "ザ", "": "ザ", "apple.": "ザ",
  };
  for (const [next, kana] of Object.entries(cases)) {
    assert.equal(eiyomi.readWord("the", { nextWord: next }), kana, next);
    assert.equal(eiyomi.readWord("The", { nextWord: next }), kana, next);
  }
  // Without the next word, the dictionary reading.
  assert.equal(eiyomi.readWord("the"), "ザ");
  assert.equal(eiyomi.readWord("the", {}), "ザ");
  assert.equal(eiyomi.readWord("the", { nextWord: null }), "ザ");
  assert.equal(eiyomi.readWord("the", { nextWord: undefined }), "ザ");
  // THE is an acronym, and other words ignore the next word.
  assert.equal(eiyomi.readWord("THE", { nextWord: "apple" }), eiyomi.readWord("THE"));
  assert.equal(eiyomi.readWord("a", { nextWord: "apple" }), "ア");
  assert.throws(() => eiyomi.readWord("the", { nextWord: 1 }), TypeError);
  // The next word is an option, not the second argument as in the Python and C# versions.
  assert.throws(() => eiyomi.readWord("the", "apple"), TypeError);
  // readWord can be given to map, which passes the index after the word.
  assert.deepEqual(["the", "apple"].map(eiyomi.readWord, eiyomi), ["ザ", eiyomi.readWord("apple")]);
});

test("the dictionary can be skipped", () => {
  assert.equal(eiyomi.toKatakana("this"), "ディス");
  assert.equal(eiyomi.toKatakana("this", { exceptions: false }), "シス");
});

test("errors: RangeError for a string that is not a word, TypeError for a value that is not a string", () => {
  for (const bad of ["", "a b", "a.", "é", "1st", "a''b"]) {
    assert.throws(() => eiyomi.toKatakana(bad), RangeError, bad);
    assert.throws(() => eiyomi.splitWords(bad), RangeError, bad);
    assert.throws(() => eiyomi.spellLetters(bad), RangeError, bad);
    assert.throws(() => eiyomi.isAcronym(bad), RangeError, bad);
  }
  assert.throws(() => eiyomi.readWord("prize."), RangeError);
  for (const bad of [null, undefined, 3, ["a"], { toString: () => "a" }]) {
    for (const f of [(w) => eiyomi.toKatakana(w), (w) => eiyomi.readWord(w), (w) => eiyomi.splitWords(w),
      (w) => eiyomi.spellLetters(w), (w) => eiyomi.isAcronym(w), (w) => eiyomi.isTitle(w), (w) => eiyomi.readOrdinal(w)]) {
      assert.throws(() => f(bad), TypeError, String(bad));
    }
  }
  assert.equal(eiyomi.readOrdinal("first"), null);
  assert.equal(eiyomi.isTitle("constructor"), false);
});

test("an Eiyomi can be made from the texts of the files", () => {
  const root = new URL("../../src/eiyomi/", import.meta.url);
  // The files are read with any line ending (a checkout on Windows may have CRLF).
  const read = (name) => readFileSync(new URL(name, root), "utf8").replaceAll("\r\n", "\n");
  for (const newline of ["\n", "\r\n", "\r"]) {
    const made = createEiyomi({
      joint: read("joint.tsv").replaceAll("\n", newline),
      exceptions: read("exceptions.tsv").replaceAll("\n", newline),
      handRules: read("hand_rules.tsv").replaceAll("\n", newline),
      words: read("words.tsv").replaceAll("\n", newline),
    });
    assert.equal(made.readWord("OpenAI's"), "オープンエーアイズ");
    assert.equal(made.toKatakana("this"), "ディス");
    assert.equal(made.readWord("JSON's"), "ジェイソンズ");
  }
});

test("loadEiyomi takes other places of the files", async () => {
  await assert.rejects(loadEiyomi({ jointUrl: new URL("./missing.tsv", import.meta.url) }));
  // In Node, a string that is not a URL is a file path, relative to the current directory.
  const dir = fileURLToPath(new URL("../../src/eiyomi/", import.meta.url));
  const absolute = await loadEiyomi({
    jointUrl: join(dir, "joint.tsv"), exceptionsUrl: join(dir, "exceptions.tsv"),
    handRulesUrl: join(dir, "hand_rules.tsv"), wordsUrl: join(dir, "words.tsv"),
  });
  assert.equal(absolute.toKatakana("this"), "ディス");
  const relative = await loadEiyomi({
    jointUrl: relativePath(process.cwd(), join(dir, "joint.tsv")),
    exceptionsUrl: pathToFileURL(join(dir, "exceptions.tsv")).href,
    wordsUrl: relativePath(process.cwd(), join(dir, "words.tsv")),
  });
  assert.equal(relative.toKatakana("this"), "ディス");
  // Also with a window object in Node (jsdom and the like).
  globalThis.window = {};
  try {
    assert.equal((await loadEiyomi()).toKatakana("this"), "ディス");
  } finally {
    delete globalThis.window;
  }
});

// As test_invalid_rule_files_raise and test_invalid_word_files_raise in tests/test_eiyomi.py.
test("files of hand rules that are not valid throw", () => {
  const header = "chunk\tout\tleft\tright\tsrc\tflags\tnote\n";
  const broken = [
    "a\ta\n", // no column names
    header + "a\ta\t\t\tphonics\tbig\n", // unknown flags
    header + "a\ta\t\t\tsomewhere\n", // unknown source
    header + "a\tx\t\t\tphonics\n", // unknown phone
    header + "\ta\t\t\tphonics\n", // no chunk
    header + "Ation\ta\t\t\tphonics\n", // a chunk not in lowercase
    header + "a\ta\t\t\tphonics\t\tnote\textra\n", // too many columns
    header + "a\ta\t[ab\t\tphonics\n", // a context that is not a regular expression
  ];
  for (const text of broken) assert.throws(() => loadRules(text), Error, JSON.stringify(text));
  const rules = loadRules("# a comment\n" + header + "a\ta\t\t\tphonics\n" + "e\t\t#C*\t#\ttuned\toverride\n");
  assert.deepEqual(rules.map((r) => [r.chunk, r.out, r.left, r.right, r.override]),
    [["a", "a", "", "", false], ["e", "", "#C*", "#", true]]);
});

test("files of words that are not valid throw", () => {
  const text = readFileSync(new URL("../../src/eiyomi/words.tsv", import.meta.url), "utf8").replaceAll("\r\n", "\n");
  assert.equal(loadWords(text).letterNames.get("z"), "ゼット");
  const broken = [
    text.replace("letter\tz\tゼット\n", ""), // a letter missing
    text.replace("number\t7\tセブン\n", ""), // a number missing
    text + "letter\tz\tゼット\n", // a key given twice
    text + "colour\tred\tレッド\n", // unknown table
    text + "title\tmx\tミックス\tsome case\n", // unknown flags
    text + "title\tmx\n", // no kana
    text + "s_contraction\tthose\tゾーズ\n", // a kana where none is
    text + "ordinal\t21\tトゥエンティーファースト\n", // not a number word
    text + "title\tRev\tレブ\n", // a key not in lowercase
    text + "number\t1000000000000\tトリリオン\n", // a number the table does not have
    text.replace("number\t7\tセブン\n", "number\t7\tシックス\n"), // a kana given twice
    text.replace("table\tkey\tkana\tflags\n", ""), // no column names
  ];
  for (const b of broken) {
    assert.notEqual(b, text);
    assert.throws(() => loadWords(b), Error);
  }
});

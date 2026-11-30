// Japanese sound units ("phones") and their conversion to and from katakana
// (a port of src/eiyomi/phones.py).
//
// Phones: vowels a i u e o; ":" long vowel (ー), "N" moraic nasal (ン), "Q" geminate (ッ);
// consonants k g s z t d n h b p m y r w f v sh j ch ts. A consonant followed by "y" and a
// vowel is palatalized (k y a → キャ). A consonant without a following vowel gets an
// epenthetic vowel (t, d → o; ch, j → i; others → u), as in loanword spelling.

const VOWEL_LIST = ["a", "i", "u", "e", "o"];
const CONSONANT_LIST = ["k", "g", "s", "z", "t", "d", "n", "h", "b", "p", "m", "y", "r", "w", "f", "v",
  "sh", "j", "ch", "ts"];

export const VOWELS = new Set(VOWEL_LIST);
export const CONSONANTS = new Set(CONSONANT_LIST);
const PHONES = new Set([...VOWEL_LIST, ":", "N", "Q", ...CONSONANT_LIST]);

/** Epenthetic vowels other than u (t, d → o; ch, j → i). */
export const EPENTHETIC = new Map([["t", "o"], ["d", "o"], ["ch", "i"], ["j", "i"]]);

export function epenthetic(consonant) {
  return EPENTHETIC.get(consonant) ?? "u";
}

// (consonant, vowel) -> katakana, keyed "c,v" ("" is no consonant), in the order of the
// Python dict.
const CV = new Map();
const cv = (c, v) => CV.get(c + "," + v);

const ROWS = [
  ["", "アイウエオ"], ["k", "カキクケコ"], ["g", "ガギグゲゴ"], ["n", "ナニヌネノ"], ["h", "ハヒフヘホ"],
  ["b", "バビブベボ"], ["p", "パピプペポ"], ["m", "マミムメモ"], ["r", "ラリルレロ"],
];
const SPECIAL_ROWS = [
  ["s", ["サ", "シ", "ス", "セ", "ソ"]],
  ["z", ["ザ", "ジ", "ズ", "ゼ", "ゾ"]],
  ["t", ["タ", "ティ", "トゥ", "テ", "ト"]],
  ["d", ["ダ", "ディ", "ドゥ", "デ", "ド"]],
  ["y", ["ヤ", "イ", "ユ", "イェ", "ヨ"]],
  ["w", ["ワ", "ウィ", "ウ", "ウェ", "ウォ"]],
  ["f", ["ファ", "フィ", "フ", "フェ", "フォ"]],
  ["v", ["ヴァ", "ヴィ", "ヴ", "ヴェ", "ヴォ"]],
  ["sh", ["シャ", "シ", "シュ", "シェ", "ショ"]],
  ["j", ["ジャ", "ジ", "ジュ", "ジェ", "ジョ"]],
  ["ch", ["チャ", "チ", "チュ", "チェ", "チョ"]],
  ["ts", ["ツァ", "ツィ", "ツ", "ツェ", "ツォ"]],
];
for (const [c, row] of ROWS) {
  VOWEL_LIST.forEach((v, k) => CV.set(c + "," + v, row[k]));
}
for (const [c, row] of SPECIAL_ROWS) {
  VOWEL_LIST.forEach((v, k) => CV.set(c + "," + v, row[k]));
}

const SMALL_Y = new Map([["a", "ャ"], ["u", "ュ"], ["o", "ョ"]]);
const SMALL_V = new Map([["a", "ァ"], ["i", "ィ"], ["u", "ゥ"], ["e", "ェ"], ["o", "ォ"]]);
// Consonants whose i-column kana takes a small ャュョ (キャ; シャ is already in CV).
const PALATAL_I = new Map([
  ["k", "キ"], ["g", "ギ"], ["n", "ニ"], ["h", "ヒ"], ["b", "ビ"], ["p", "ピ"], ["m", "ミ"],
  ["r", "リ"], ["d", "デ"], ["f", "フ"], ["v", "ヴ"],
]);

/** Katakana for consonant + y + vowel (キャ, テュ, シャ...). */
export function palatal(consonant, vowel) {
  if (consonant === "sh" || consonant === "ch" || consonant === "j") return cv(consonant, vowel);
  if (consonant === "s") return cv("sh", vowel);
  if (consonant === "z") return cv("j", vowel);
  if (consonant === "y" || consonant === "w" || consonant === "") return cv("y", vowel);
  if (vowel === "i") return cv(consonant, "i");
  if (consonant === "ts" || consonant === "t") return cv("ch", vowel); // t y u: チュ as in チューブ
  const base = PALATAL_I.get(consonant);
  if (base === undefined) return cv(consonant, "i") + cv("y", vowel);
  if (vowel === "e") return base + "ェ";
  return base + SMALL_Y.get(vowel);
}

/** Split on runs of whitespace, without empty strings (str.split() in Python). */
export function splitWhitespace(text) {
  return text.split(/\s+/).filter((s) => s.length > 0);
}

/** Split a space-separated phone string into phones (an unknown phone throws). */
export function tokens(text) {
  const result = splitWhitespace(text);
  for (const phone of result) {
    if (!PHONES.has(phone)) throw new RangeError(`unknown phone '${phone}' in '${text}'`);
  }
  return result;
}

/**
 * Turn phones into katakana. Never throws for a list of valid phones. vAsB writes v as
 * the b row (ビデオ rather than ヴィデオ), the common spelling of established loanwords.
 */
export function compose(phones, vAsB = true) {
  const p = vAsB ? phones.map((x) => (x === "v" ? "b" : x)) : phones;
  const out = [];
  const n = p.length;
  let i = 0;
  const lastIsMoraVowel = () => out.length > 0 && !["ッ", "ン", "ー"].includes(out[out.length - 1]);
  while (i < n) {
    const ph = p[i];
    const nxt = i + 1 < n ? p[i + 1] : null;
    if (VOWELS.has(ph)) {
      out.push(cv("", ph));
      i += 1;
    } else if (ph === ":") {
      if (lastIsMoraVowel()) out.push("ー");
      i += 1;
    } else if (ph === "N") {
      out.push("ン");
      i += 1;
    } else if (ph === "Q") {
      // Only before a consonant other than n, m, y, w, r and after a vowel.
      if (nxt !== null && CONSONANTS.has(nxt) && !["n", "m", "y", "w", "r"].includes(nxt) && lastIsMoraVowel()) {
        out.push("ッ");
      }
      i += 1;
    } else if (ph === "y" && nxt !== null && VOWELS.has(nxt)) {
      out.push(cv("y", nxt));
      i += 2;
    } else if (nxt !== null && VOWELS.has(nxt)) {
      out.push(cv(ph, nxt));
      i += 2;
    } else if (nxt === "y" && i + 2 < n && VOWELS.has(p[i + 2]) && ph !== "y" && ph !== "w") {
      out.push(palatal(ph, p[i + 2]));
      i += 3;
    } else if ((ph === "k" || ph === "g") && nxt === "w" && i + 2 < n && ["a", "i", "e", "o"].includes(p[i + 2])) {
      out.push(cv(ph, "u") + SMALL_V.get(p[i + 2])); // クォ, グァ
      i += 3;
    } else if (ph === "y") {
      out.push("イ");
      i += 1;
    } else if (ph === "w") {
      out.push("ウ");
      i += 1;
    } else if (ph === "n") {
      out.push("ン");
      i += 1;
    } else {
      out.push(cv(ph, epenthetic(ph)));
      i += 1;
    }
  }
  return out.join("");
}

// Katakana -> phones, first added wins (as setdefault in phones.py).
const KANA_PHONES = new Map();

function add(kana, ...phones) {
  if (!KANA_PHONES.has(kana)) KANA_PHONES.set(kana, phones);
}

function buildReverse() {
  // Preferred readings first (the first added is kept).
  for (const c of ["sh", "j", "ch", "ts", "f", "v", "w", "t", "d"]) {
    for (const v of VOWEL_LIST) add(cv(c, v), c, v);
  }
  for (const [key, kana] of CV) {
    const [c, v] = key.split(",");
    if (c) add(kana, c, v); else add(kana, v);
  }
  for (const c of [...PALATAL_I.keys(), "sh", "j", "ch"]) {
    for (const v of ["a", "u", "o", "e"]) {
      if (c === "sh" || c === "j" || c === "ch") add(palatal(c, v), c, v);
      else add(palatal(c, v), c, "y", v);
    }
  }
  const extra = [
    ["ヂ", ["j", "i"]], ["ヅ", ["z", "u"]], ["ヲ", ["o"]], ["ヮ", ["w", "a"]],
    ["スィ", ["s", "i"]], ["ズィ", ["z", "i"]], ["ホゥ", ["h", "u"]], ["グァ", ["g", "w", "a"]],
    ["クァ", ["k", "w", "a"]], ["クィ", ["k", "w", "i"]], ["クェ", ["k", "w", "e"]],
    ["クォ", ["k", "w", "o"]], ["グィ", ["g", "w", "i"]], ["グェ", ["g", "w", "e"]],
    ["グォ", ["g", "w", "o"]], ["イェ", ["y", "e"]], ["ヴュ", ["v", "y", "u"]],
    ["テュ", ["t", "y", "u"]], ["テャ", ["t", "y", "a"]], ["テョ", ["t", "y", "o"]],
  ];
  for (const [kana, phones] of extra) add(kana, ...phones);
  for (const [v, small] of SMALL_V) add(small, v);
  for (const [v, small] of SMALL_Y) add(small, "y", v);
  add("ッ", "Q");
  add("ン", "N");
  add("ー", ":");
}

buildReverse();
const MAX_KANA = Math.max(...[...KANA_PHONES.keys()].map((k) => k.length));

/** Turn katakana into phones (longest match), or null if a character is not covered. */
export function decompose(kana) {
  const phones = [];
  let i = 0;
  while (i < kana.length) {
    let found = false;
    for (let size = Math.min(MAX_KANA, kana.length - i); size > 0; size--) {
      const p = KANA_PHONES.get(kana.slice(i, i + size));
      if (p !== undefined) {
        phones.push(...p);
        i += size;
        found = true;
        break;
      }
    }
    if (!found) return null;
  }
  return phones;
}

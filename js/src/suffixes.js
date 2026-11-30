// Regular endings on a word of the dictionary: responds = respond + s (a port of
// src/eiyomi/suffixes.py; see there for the spelling changes and the kana of the endings).

import { CONSONANTS, compose, decompose, epenthetic } from "./phones.js";

const ENDINGS = ["s", "ed", "ing", "er", "ers", "ment", "ments", "ly"];
// Endings that start with a vowel: one-syllable bases double their consonant before them.
const VOWEL_ENDINGS = ["ed", "ing", "er", "ers"];

// How the spelling of the base changes before the ending (see candidates).
export const PLAIN = "";
export const DOUBLED = "doubled";
export const Y = "y";
export const LE = "le";
export const IC = "ic";

const count = (re, s) => (s.match(re) ?? []).length;
const VOWEL_GROUP = /[aeiouy]+/g;

/**
 * One vowel group, ending in one vowel letter and one consonant other than w, x, y (not,
 * scan): such a base doubles the consonant before a vowel ending (scanned), so an
 * undoubled form is another word (noted is note + d, not not + ed).
 */
function oneSyllableCvc(base) {
  return count(VOWEL_GROUP, base) === 1 && /(?:^|[^aeiou])[aeiou][^aeiouwxy]$/.test(base);
}

/** The ways to split a lowercase word into [base, ending, change], longest base first. */
export function candidates(word) {
  const out = [];
  const vowelEnding = (stem, ending) => {
    // stem + an ending that starts with a vowel: the base is the stem with its last
    // consonant undoubled (scanned), the stem (reported) or the stem + e (saved).
    if (stem.length >= 2 && stem.at(-1) === stem.at(-2) && !"aeiouy".includes(stem.at(-1))) {
      const base = stem.slice(0, -1);
      // One vowel letter before the consonant (scan, emit; not ear in earring).
      if (/(?:^|[^aeiou])[aeiou][^aeiou]$/.test(base)) out.push([base, ending, DOUBLED]);
    }
    if (!oneSyllableCvc(stem)) out.push([stem, ending, PLAIN]);
    out.push([stem + "e", ending, PLAIN]);
  };

  if (word.endsWith("ments")) out.push([word.slice(0, -5), "ments", PLAIN]);
  else if (word.endsWith("ment")) out.push([word.slice(0, -4), "ment", PLAIN]);
  if (word.endsWith("ing")) vowelEnding(word.slice(0, -3), "ing");
  if (/[^aeiou]ied$/.test(word)) out.push([word.slice(0, -3) + "y", "ed", Y]);
  else if (word.endsWith("ed")) vowelEnding(word.slice(0, -2), "ed");
  if (word.endsWith("ers")) vowelEnding(word.slice(0, -3), "ers");
  else if (word.endsWith("er")) vowelEnding(word.slice(0, -2), "er");
  if (/[^aeiou]ies$/.test(word)) {
    out.push([word.slice(0, -3) + "y", "s", Y]);
    out.push([word.slice(0, -1), "s", PLAIN]); // underlies
  } else if (word.endsWith("s") && !word.endsWith("ss")) {
    if (/(?:s|x|z|sh|ch|[^aeiou]o)es$/.test(word)) out.push([word.slice(0, -2), "s", PLAIN]); // boxes, potatoes
    // A consonant + y takes -ies (companies), not -s.
    if (!/[^aeiou]ys$/.test(word)) out.push([word.slice(0, -1), "s", PLAIN]);
  }
  if (word.endsWith("ically")) out.push([word.slice(0, -4), "ly", IC]);
  if (/[^aeiou]ily$/.test(word)) {
    out.push([word.slice(0, -3) + "y", "ly", Y]);
  } else if (word.endsWith("ly")) {
    out.push([word.slice(0, -2), "ly", PLAIN]);
    if (/[^aeiou]ly$/.test(word)) out.push([word.slice(0, -2) + "le", "ly", LE]);
  }
  // Array.prototype.sort is stable, as sorted() in Python.
  return out.filter(([base]) => base.length > 0 && base !== word).sort((a, b) => b[0].length - a[0].length);
}

/**
 * [base, ending, reading] of a lowercase word as a word of the dictionary plus a regular
 * ending, or null. bases are the words that may take an ending; rules(word) reads a word
 * without the dictionary. A split is used only if the rules read the word as they read
 * the base plus the same ending (early is not ear + ly).
 */
export function derive(word, dictionary, bases, rules) {
  let whole = null;
  for (const [base, ending, change] of candidates(word)) {
    const reading = dictionary.get(base);
    if (!bases.has(base) || reading === undefined) continue;
    const kana = attach(base, reading, ending, change);
    if (kana === null) continue;
    if (whole === null) whole = rules(word);
    if (attach(base, rules(base), ending, change) === whole) return [base, ending, kana];
  }
  return null;
}

/** Whether the base ends in an r that the reading gives as ー or ア (refactor, desire). */
function rSpelled(base) {
  return /r(?:e|r)?$/.test(base);
}

function syllables(base) {
  return count(VOWEL_GROUP, base.endsWith("e") ? base.slice(0, -1) : base);
}

/**
 * [the phones before the last sound, the last sound]: a consonant whose epenthetic vowel
 * ends the reading while the spelling ends in a consonant (+ a silent e or ue), "N" for
 * ン, or the last phone (a vowel or ":").
 */
function split(base, phones) {
  const n = phones.length;
  if (n >= 2 && CONSONANTS.has(phones[n - 2]) && phones[n - 1] === epenthetic(phones[n - 2])
      && /(?:[^aeiouy]e?|[gq]ue)$/.test(base)) {
    return [phones.slice(0, -2), phones[n - 2]];
  }
  if (n > 0 && phones[n - 1] === "N") return [phones.slice(0, -1), "N"];
  return [[...phones], n > 0 ? phones[n - 1] : ""];
}

/**
 * The reading of base + ending from the reading of the base (kana), or null if the
 * ending has no kana after this reading (an -er after a vowel: radio + er).
 */
export function attach(base, kana, ending, change = PLAIN) {
  if (!ENDINGS.includes(ending)) throw new RangeError(`unknown ending '${ending}'`);
  const phones = decompose(kana);
  if (phones === null || phones.length === 0) return null;
  const result = join(base, phones, ending, change);
  return result === null ? null : compose(result);
}

function join(base, p, ending, change) {
  let [core, last] = split(base, p);
  // ッ before a final ト or ド drops before a vowel ending when the spelling does not
  // double the consonant (edit -> editing エディティング); a doubled one keeps it.
  if (VOWEL_ENDINGS.includes(ending) && change !== DOUBLED && (last === "t" || last === "d")
      && core.length > 0 && core.at(-1) === "Q" && syllables(base) > 1) {
    core = core.slice(0, -1);
  }
  const rFinal = rSpelled(base) && (last === ":" || last === "a");
  switch (ending) {
    case "s":
      if (base.endsWith("th")) return [...p, "s", "u"];                     // bandwidths バンドウィズス
      if (p.length >= 2 && p.at(-2) === "ts" && p.at(-1) === "u") return [...p]; // contents コンテンツ
      if (last === "t") return [...core, "ts", "u"];                        // wants ウォンツ
      if (last === "d") return [...core, "z", "u"];                         // responds レスポンズ
      if (last === "s" || last === "sh" || last === "z") return [...core, last, "i", "z", "u"]; // responses レスポンシズ
      if (last === "k" || last === "p" || last === "f") return [...p, "s", "u"]; // develops デベロップス
      if (last === "N" && base.endsWith("nt")) return [...p, "ts", "u"];    // restaurants レストランツ
      if (rFinal && last === "a") return [...p, ":", "z", "u"];             // desires デザイアーズ
      return [...p, "z", "u"];
    case "ed":
      if (last === "t" || last === "d") return [...core, last, "e", "Q", "d", "o"]; // existed イグジステッド
      if (["k", "p", "f", "s", "sh", "ch"].includes(last)) return [...p, "t", "o"]; // developed デベロップト
      if (rFinal && last === "a") return [...p, ":", "d", "o"];             // desired デザイアード
      return [...p, "d", "o"];
    case "ing":
      if (CONSONANTS.has(last)) return [...core, last, "i", "N", "g", "u"]; // existing イグジスティング
      if (last === "N") {
        if (base.endsWith("n") || base.endsWith("ne")) return [...core, "n", "i", "N", "g", "u"]; // ruining ルイニング
        return [...p, "i", "N", "g", "u"];
      }
      if (rFinal) return [...(last === ":" ? p.slice(0, -1) : p), "r", "i", "N", "g", "u"]; // wiring ワイヤリング
      if (last === "i" && /[aeo]y$/.test(base)) return [...p, "N", "g", "u"]; // destroying デストロイング
      return [...p, "i", "N", "g", "u"];                                    // retrying リトライイング
    case "er":
    case "ers": {
      const plural = ending === "ers" ? ["z", "u"] : [];
      if (CONSONANTS.has(last)) return [...core, last, "a", ":", ...plural]; // developer デベロッパー
      if (last === "N" && (base.endsWith("n") || base.endsWith("ne"))) return [...core, "n", "a", ":", ...plural]; // scanner スキャナー
      if (last === "i" && /[aeo]y$/.test(base)) return [...p, "y", "a", ":", ...plural]; // destroyer デストロイヤー
      return null;
    }
    case "ment":
      return [...p, "m", "e", "N", "t", "o"];
    case "ments":
      return [...p, "m", "e", "N", "ts", "u"];
    default:
      break;
  }
  // ly
  if (change === IC) {
    if (last !== "k") return null;
    return [...(core.length > 0 && core.at(-1) === "Q" ? core.slice(0, -1) : core), "k", "a", "r", "i", ":"]; // basically ベーシカリー
  }
  if (change === Y) return [...(p.at(-1) === ":" ? p.slice(0, -1) : p), "r", "i", ":"]; // busily ビジリー
  if (last === "r" && (base.endsWith("l") || base.endsWith("le"))) return [...core, "r", "i", ":"]; // virtually バーチャリー, comfortably
  return [...p, "r", "i", ":"];
}

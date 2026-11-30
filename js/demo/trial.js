// What the demo page shows for a text and for a word: a port of convert and explain of
// the Python trial page (src/eiyomi/ui.py), which give the same results.

import { ALONE, partPositions } from "../src/eiyomi.js";
import { compose } from "../src/phones.js";

// A word as eiyomi reads it: letters, with apostrophes inside (it's, don't).
const WORD = /[A-Za-z]+(?:['’][A-Za-z]+)*/g;
const WHOLE_WORD = /^[A-Za-z]+(?:['’][A-Za-z]+)*$/;
// A token of the text: a number with the letters right after it, taken as a whole so that
// an ordinal is read only as a whole (1st, 1,000th; not the 5th of 1.5th), or a word with
// the period after it, which is kept only for a title or abbreviation (Mr., etc.; see
// special). ASCII only, as eiyomi reads only A-Z.
const TOKEN = /(?<![0-9])[0-9](?:[0-9A-Za-z]|['’](?=[0-9A-Za-z])|(?<=[0-9])[.,](?=[0-9]))*|[A-Za-z]+(?:['’][A-Za-z]+)*\.?/g;
// What may come between a token and the next one for that to be the next word of readWord
// (the "apple", the「Apple」): spaces (str.isspace() of Python), quote marks and brackets,
// also full-width ones of Japanese text; not other text (the 日本語 API).
const NEXT_GAP = /[\t\n\v\f\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"'“”‘’()[\]（）「」『』【】［］]*/y;
// TOKEN at a given place (lastIndex) of the text.
const TOKEN_AT = new RegExp(TOKEN.source, "y");
// The article readWord reads by the next word.
const THE = ["the", "The"];
const SUFFIXES = ["st", "nd", "rd", "th"];
// str.isdigit() of Python: Nd, and the digits that are not decimal (superscripts, circled digits).
const DIGIT = /^[\p{Nd}\u{B2}-\u{B3}\u{B9}\u{1369}-\u{1371}\u{19DA}\u{2070}\u{2074}-\u{2079}\u{2080}-\u{2089}\u{2460}-\u{2468}\u{2474}-\u{247C}\u{2488}-\u{2490}\u{24EA}\u{24F5}-\u{24FD}\u{24FF}\u{2776}-\u{277E}\u{2780}-\u{2788}\u{278A}-\u{2792}\u{10A40}-\u{10A43}\u{10E60}-\u{10E68}\u{11052}-\u{1105A}\u{1F100}-\u{1F10A}]$/u;
// str.isalnum() of Python.
const ALNUM = /^[\p{L}\p{N}]$/u;
export const MAX_TEXT = 20_000;
export const MAX_WORDS = 500;
export const MAX_WORD = 200;
const READING_CACHE_SIZE = 50_000;

/** The character (code point) that ends right before index i of the text, and where it starts, or null. */
function charBefore(text, i) {
  if (i <= 0) return null;
  const low = text.charCodeAt(i - 1);
  if (i >= 2 && low >= 0xdc00 && low <= 0xdfff) {
    const high = text.charCodeAt(i - 2);
    if (high >= 0xd800 && high <= 0xdbff) return { ch: text.slice(i - 2, i), start: i - 2 };
  }
  return { ch: text[i - 1], start: i - 1 };
}

/** The first max code points of the text, and whether it was longer (Python counts code points). */
function cut(text, max) {
  let count = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c >= 0xd800 && c <= 0xdbff && i + 1 < text.length) {
      const d = text.charCodeAt(i + 1);
      if (d >= 0xdc00 && d <= 0xdfff) i++;
    }
    count++;
    if (count === max && i + 1 < text.length) return { text: text.slice(0, i + 1), cut: true };
  }
  return { text, cut: false };
}

const stripApostrophes = (s) => s.replace(/['’]+$/, "");

/**
 * Whether a word that ends at end goes on past cut, where the text was cut at MAX_TEXT
 * (whole is the text before the cut; cut is null, or the end of whole, where it was not
 * cut): it ends at the cut and the text goes on with a letter, a digit or an apostrophe,
 * or it is followed by apostrophes up to the cut and the text goes on with a letter or a
 * digit (L'|Oreal). A word with a period is whole (the apple.|com, Mr.'|s).
 */
function cutShort(whole, end, cut) {
  if (cut === null || whole.slice(end - 1, end) === ".") return false;
  let after = end;
  while (after < cut && "'’".includes(whole[after])) after++;
  if (after !== cut) return false;
  return (after === end ? /^[0-9A-Za-z'’]/ : /^[0-9A-Za-z]/).test(whole.slice(cut, cut + 1));
}

/** The demo's readings of texts and words with an Eiyomi (see eiyomi.js). */
export class Trial {
  constructor(eiyomi) {
    this.eiyomi = eiyomi;
    this.cache = new Map();
  }

  /**
   * The reading of one camel-case part, as readWord reads it (pos: where the part is in
   * its word). Cached, since the page converts the whole text again at every edit.
   */
  reading(part, exceptions, pos = ALONE) {
    const key = part + "\u0000" + exceptions + "\u0000" + pos;
    let kana = this.cache.get(key);
    if (kana === undefined) {
      kana = this.eiyomi._readPart(part, exceptions, pos);
      if (this.cache.size >= READING_CACHE_SIZE) this.cache.clear();
      this.cache.set(key, kana);
    }
    return kana;
  }

  /**
   * [kind, reading] of a token readWord reads as a whole, an ordinal or a title or
   * abbreviation (1st, Mr., etc.), or null. An ordinal longer than MAX_WORD is not one.
   */
  special(token) {
    if (token.length <= MAX_WORD) {
      const ordinal = this.eiyomi.readOrdinal(token);
      if (ordinal !== null) return ["序数", ordinal];
    }
    // A title with or without its period; one with an apostrophe ending (Dr's) is read as
    // a word of one part.
    const bare = token.endsWith(".") ? token.slice(0, -1) : token;
    if (WHOLE_WORD.test(bare) && this.eiyomi.isTitle(token)) return ["敬称・略語", this.eiyomi.readWord(token)];
    return null;
  }

  /** Whether readWord spells the part letter by letter (AI, AI's, GPUs, the A of PlanA; not HE'S, Mr). */
  spelled(part, pos = ALONE) {
    const e = this.eiyomi;
    if (e._titlePart(part, pos) !== null) return false;
    const plural = e._pluralBase(part);
    return e._letterA(part, pos) || (e.isAcronym(part) && !e._capitalsWord(part))
      || e._spelledBase(part) !== null || (plural !== null && !e._capitalsWord(plural));
  }

  /**
   * [dictionary word, reading] of the entry readWord uses for a part: the part itself
   * (don't), or the part before its apostrophe ending (does in doesn't), either of which
   * may be a dictionary word plus a regular ending ("respond + s"). Acronyms and titles
   * are read before the dictionary is looked at.
   */
  dictionary(part, pos = ALONE) {
    const e = this.eiyomi;
    if (this.spelled(part, pos) || e._titlePart(part, pos) !== null) return null;
    const plural = e._pluralBase(part);
    // The plural of a word flagged "capitals" (CUDAs): the word and s.
    if (plural !== null) return [`${plural.toLowerCase()} + s`, this.reading(part, true, pos)];
    const lower = part.toLowerCase().replaceAll("’", "'");
    const keys = [lower];
    if (lower.includes("'")) {
      const [base, ending] = this.eiyomi._splitEnding(lower);
      keys.push(ending === null ? lower.replaceAll("'", "") : ending === "t" ? base.slice(0, -1) : base);
    }
    for (const key of keys) {
      const kana = e._dict.readings.get(key);
      if (kana !== undefined) return [key, kana];
      // A dictionary word plus a regular ending (responds): shown as "respond + s".
      const derived = e._derived(key);
      if (derived !== null) return [`${derived[0]} + ${derived[1]}`, derived[2]];
    }
    return null;
  }

  /**
   * readWord's reading of a part. Without a dictionary entry it is the reading without
   * the dictionary, so the page decodes the part once for both columns.
   */
  defaultReading(part, pos = ALONE) {
    // A spelled part is read with the dictionary: without it, HTTPs (https) is the plural
    // of HTTP.
    if (this.dictionary(part, pos) === null && !this.spelled(part, pos)) return this.reading(part, false, pos);
    return this.reading(part, true, pos);
  }

  /**
   * readWord's reading of the article the before nextWord (ジ or ザ), or null for another
   * word or without a next word.
   */
  article(word, nextWord) {
    if (THE.includes(word) && nextWord !== null) return this.eiyomi.readWord(word, { nextWord });
    return null;
  }

  /**
   * The token as the next word of readWord: without the period that ends a sentence, and
   * cut to MAX_WORD as a row is (a cut can leave an apostrophe at the end).
   */
  nextWord(token) {
    if (this.special(token) !== null) return token;
    return stripApostrophes((token.endsWith(".") ? token.slice(0, -1) : token).slice(0, MAX_WORD));
  }

  /**
   * The next word of readWord after a token that ends at end (see NEXT_GAP), or null. It
   * is looked up only in the text that is converted (up to MAX_TEXT): where the next token
   * goes on past the cut (see cutShort), there is none (not the o of one, nor the L of
   * L'Oreal).
   */
  following(text, whole, end) {
    NEXT_GAP.lastIndex = end;
    NEXT_GAP.exec(text);
    TOKEN_AT.lastIndex = NEXT_GAP.lastIndex;
    const m = TOKEN_AT.exec(text);
    if (m === null || cutShort(whole, TOKEN_AT.lastIndex, text.length)) return null;
    return this.nextWord(m[0]);
  }

  /**
   * [start, end, token, next word] of the tokens of the text that get a row (words,
   * ordinals, titles and abbreviations). The next word is that of the article the (see
   * article), and null for other tokens: it is looked up only for the, as the page
   * converts the whole text at every edit. whole is the text before it was cut at
   * MAX_TEXT (see following).
   */
  spans(text, whole = text) {
    const spans = [];
    for (const m of text.matchAll(TOKEN)) {
      let token = m[0];
      const start = m.index;
      const before = charBefore(text, start);
      if (/[0-9]/.test(token[0])) {
        // A number after a period that does not follow a word is a decimal without its 0
        // (the .5th percentile), not an ordinal; after a word it is (No.1st).
        const beforeThat = before === null ? null : charBefore(text, before.start);
        const decimal = before !== null && before.ch === "." && !(beforeThat !== null && ALNUM.test(beforeThat.ch));
        if (!decimal && this.special(token) !== null) {
          spans.push([start, start + token.length, token, null]);
          continue;
        }
        // Not an ordinal (1.5th, 1st2, 3GPP's): digits are not read, and the letters in it
        // are words (the ms of 10ms, GPP's), except an ordinal suffix alone. The word at the
        // end of the token is followed by the next token (2The Apples).
        for (const w of token.matchAll(WORD)) {
          if (SUFFIXES.includes(w[0].toLowerCase())) continue;
          const end = w.index + w[0].length;
          const next = end === token.length && THE.includes(w[0]) ? this.following(text, whole, start + token.length) : null;
          spans.push([start + w.index, start + end, w[0], next]);
        }
        continue;
      }
      // An ordinal suffix after other digits (full-width ２１st) is not a word either.
      if (SUFFIXES.includes(token.replace(/\.+$/, "").toLowerCase()) && before !== null && DIGIT.test(before.ch)) continue;
      // The period stays only after a title or abbreviation (Mr.); after other words it
      // ends the sentence, and the next token is not the next word of this sentence.
      if (token.endsWith(".") && this.special(token) === null) {
        token = token.slice(0, -1);
        spans.push([start, start + token.length, token, null]);
        continue;
      }
      spans.push([start, start + token.length, token, THE.includes(token) ? this.following(text, whole, start + token.length) : null]);
    }
    return spans;
  }

  /**
   * One row per word in the text, the text with the words replaced by their default
   * readings (text), and notices of what was left out.
   */
  convert(text) {
    const e = this.eiyomi;
    const notices = [];
    // The converted text keeps what is past the limit, unconverted.
    const whole = text;
    const limited = cut(text, MAX_TEXT);
    if (limited.cut) {
      notices.push(`入力が長いので、先頭の ${MAX_TEXT.toLocaleString("en-US")} 文字だけを変換しています`);
      text = limited.text;
    }
    const spans = this.spans(text, whole);
    if (spans.length > MAX_WORDS) notices.push(`語が多いので、先頭の ${MAX_WORDS} 語だけを変換しています`);
    const rows = [];
    for (let [, , word, nextWord] of spans.slice(0, MAX_WORDS)) {
      const shortened = word.length > MAX_WORD;
      const special = this.special(word);
      if (special !== null) {
        const [kind, kana] = special;
        rows.push({ word, next: null, shortened: false, default: kana, bare: kana, dictionary: [], parts: [word], acronyms: [], special: kind });
        continue;
      }
      // The next word is kept only where it changes the reading (the), so that the rows of
      // another word are the same row for the page whatever follows them.
      const article = this.article(word, nextWord);
      if (article !== null) {
        // Read by the next word, not by the dictionary entry (ザ).
        rows.push({
          word, next: nextWord, shortened: false, default: article, bare: this.reading(word, false),
          dictionary: [], parts: [word], acronyms: [], special: "冠詞",
        });
        continue;
      }
      // A cut can leave an apostrophe at the end, which is not part of a word.
      word = stripApostrophes(word.slice(0, MAX_WORD));
      const parts = e.splitWords(word);
      const positions = partPositions(parts);
      // The column without the dictionary splits without it too (IoT: Io, T).
      const bare = e._splitWords(word, false);
      const barePositions = partPositions(bare);
      const dictionary = [];
      parts.forEach((p, k) => {
        const hit = this.dictionary(p, positions[k]);
        if (hit !== null) dictionary.push({ part: hit[0], kana: hit[1] });
      });
      rows.push({
        word,
        next: null,
        shortened,
        // The same as readWord(word), from the cached readings.
        default: parts.map((p, k) => this.defaultReading(p, positions[k])).join(""),
        bare: bare.map((p, k) => this.reading(p, false, barePositions[k])).join(""),
        dictionary,
        parts,
        acronyms: parts.filter((p, k) => this.spelled(p, positions[k])),
        special: parts.some((p, k) => e._titlePart(p, positions[k]) !== null) ? "敬称・略語" : null,
      });
    }
    if (rows.some((row) => row.shortened)) notices.push(`${MAX_WORD} 文字を超える語は、先頭の ${MAX_WORD} 文字だけを読んでいます`);
    return { rows, text: replace(whole, spans, rows, limited.cut ? text.length : null), notices };
  }

  /**
   * How the model read each camel-case part of a word, unit by unit. nextWord is the word
   * after it, by which the article the is read (see convert).
   */
  explain(word, nextWord = null) {
    const e = this.eiyomi;
    const special = this.special(word);
    if (special !== null) {
      const [kind, kana] = special;
      return {
        word, default: kana, parts: [{
          part: word, acronym: false, spelled: kana, dictionary: null, ending: null,
          rules: kana, fallback: false, steps: [], special: kind,
        }],
      };
    }
    word = stripApostrophes(word.slice(0, MAX_WORD));
    const names = e.splitWords(word);
    const positions = partPositions(names);
    const parts = names.map((part, k) => {
      const pos = positions[k];
      const lower = part.toLowerCase().replaceAll("’", "'");
      const titled = e._titlePart(part, pos);
      // The letters the model reads: the part before an apostrophe ending ('s, n't), or
      // the whole part without its apostrophes.
      let ending = null;
      let stem = lower.replaceAll("'", "");
      if (lower.includes("'")) {
        const [base, end] = this.eiyomi._splitEnding(lower);
        ending = end;
        if (ending !== null) stem = (ending === "t" ? base.slice(0, -1) : base).replaceAll("'", "");
      }
      // A title is not read by the model, so it has no units to show.
      const steps = titled !== null ? [] : e._engine.jointSteps(stem).map((step) => ({
        unit: step.unit,
        model: step.model.join(" "),
        phones: step.phones.join(" "),
        // The kana of the unit's phones alone; joined with the units around it, the
        // reading can differ (a consonant takes the next vowel, ッ and ー depend on the
        // neighbours).
        kana: compose(step.phones),
        how: step.how,
        rule: ruleInfo(step.rule),
      }));
      const hit = this.dictionary(part, pos);
      const spelled = this.spelled(part, pos);
      // The same as toKatakana(part, {exceptions: false}): the cached reading, except for a
      // spelled part, which readWord does not convert, and a title, which is read the same
      // with or without the dictionary.
      const spelledWithoutDictionary = titled === null && (
        e._letterA(part, pos) || e.isAcronym(part) || e._spelledBase(part, false) !== null
        || e._pluralBase(part, false) !== null);
      const rules = titled !== null ? titled
        : spelledWithoutDictionary ? e.toKatakana(part, { exceptions: false })
          : this.reading(part, false, pos);
      return {
        part,
        acronym: spelled,
        special: titled !== null ? "敬称・略語" : null,
        spelled: spelled ? this.reading(part, false, pos) : e.spellLetters(part),
        dictionary: hit ? { word: hit[0], kana: hit[1] } : null,
        // No ending is added when the whole part is a dictionary word (DON'T), nor shown
        // for a title, whose reading already has it (Dr's).
        ending: ending && titled === null && !(hit && hit[0] === lower) ? (ending === "t" ? "n't" : "'" + ending) : null,
        rules,
        // The phones give no katakana, so the word is spelled letter by letter.
        fallback: titled === null && !compose(steps.flatMap((s) => s.phones.split(" ").filter((p) => p))),
        steps,
      };
    });
    const article = this.article(word, nextWord);
    if (article !== null) {
      // Read by the next word, not by the dictionary entry (ザ); the units are still the
      // model's reading of the word, which the column without the dictionary shows.
      let nextKana;
      try {
        nextKana = e.readWord(nextWord);
      } catch (err) {
        if (!(err instanceof RangeError)) throw err;
        nextKana = null;
      }
      parts[0].special = "冠詞";
      parts[0].dictionary = null;
      return { word, default: article, next: { word: nextWord, kana: nextKana }, parts };
    }
    return { word, default: parts.map((p, k) => this.defaultReading(p.part, positions[k])).join(""), parts };
  }
}

function ruleInfo(rule) {
  if (rule === null) return null;
  return { chunk: rule.chunk, out: rule.out, left: rule.left, right: rule.right, src: rule.src, note: rule.note };
}

/**
 * The text with the token of each row replaced by its default reading ("this is a pen" →
 * "ディス イズ ア ペン"); the rest of the text, the words after the rows and the text past
 * MAX_TEXT are kept as they are, as are the letters past MAX_WORD of a word, which are not
 * read (the row's word is the part that is read). cut is where the text was cut at
 * MAX_TEXT: a word that goes on past it (see cutShort) is kept as it is too.
 */
function replace(text, spans, rows, cut = null) {
  let out = "";
  let last = 0;
  for (let k = 0; k < rows.length; k++) {
    const [start, end] = spans[k];
    if (cutShort(text, end, cut)) break;
    out += text.slice(last, start) + rows[k].default;
    last = start + rows[k].word.length;
  }
  return out + text.slice(last);
}

// Katakana readings of English words from their spelling (a port of the Python eiyomi,
// src/eiyomi/__init__.py, that gives the same readings).
//
// The spelling is mapped directly to Japanese sound units with a graphone n-gram model,
// hand-written rules that override it where a loanword spelling is established, and a
// dictionary of exceptions. The model, the dictionary, the hand rules and the word tables
// (letter names, titles, number words...) are the files of the Python version
// (src/eiyomi/joint.tsv, exceptions.tsv, hand_rules.tsv and words.tsv), loaded with
// loadEiyomi or given as text to createEiyomi.
//
//   const eiyomi = await loadEiyomi();
//   eiyomi.toKatakana("station");  // "ステーション"
//   eiyomi.readWord("OpenAI's");   // "オープンエーアイズ"

import { Engine, ExceptionDictionary } from "./engine.js";
import { JointModel } from "./joint.js";
import { compose } from "./phones.js";
import { loadRules } from "./rules.js";
import { derive } from "./suffixes.js";
import { loadWords } from "./words.js";

// A word: letters, with apostrophes inside (it's, don't, Anthropic's). ’ is read as '.
const WORD = /^[A-Za-z]+(?:'[A-Za-z]+)*$/;

// An ordinal in ASCII digits (1st, 22nd, 103rd, 1,000th); the suffix need not agree with
// the number. The suffix is matched in any case of ASCII letters only.
const ORDINAL = /^([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)([sS][tT]|[nN][dD]|[rR][dD]|[tT][hH])$/;
const SCALES = [1_000_000_000, 1_000_000, 1000];

// Each part keeps the apostrophe endings that follow it (OpenAI's -> Open, AI's); the
// plural of an acronym is one part (GPUs). See split_words in __init__.py.
const PARTS = /(?:[A-Z]+(?:[B-HJ-Z]s(?![a-z])|[AI]s(?![A-Za-z]))|[A-Z]+[SXZ]es(?![a-z])|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+)(?:'(?:[A-Z]?[a-z]+|[A-Z]+(?![a-z])))*/g;
// The plural of an acronym: two capitals or more and s (GPUs, IDEs), or es after S, X or Z (OSes).
const PLURAL = /^(?:([A-Z]{2,})s|([A-Z]+[SXZ])es)$/;
const TITLE_TOKEN = /^[A-Za-z]+\.?$/;
const VOWEL_LETTER = /[aeiouyAEIOUY]/;
// The article readWord reads by the next word, and the kana a vowel sound begins with.
const THE = ["the", "The"];
const VOWEL_KANA = ["ア", "イ", "ウ", "エ", "オ"];

const RULES_CACHE_SIZE = 10_000;

/** Where a part of splitWords is in its word: the whole word, the first of several parts, or a later one. */
export const ALONE = "alone";
export const FIRST = "first";
export const LATER = "later";

/** ALONE, FIRST or LATER for each part of splitWords. */
export function partPositions(parts) {
  if (parts.length === 1) return [ALONE];
  return parts.map((_, k) => (k === 0 ? FIRST : LATER));
}

function requireString(value) {
  if (typeof value !== "string") throw new TypeError(`expected a string, got ${String(value)}`);
}

// str.isupper() for a word of ASCII letters and apostrophes: a letter, and no lowercase letter.
const isUpper = (s) => /[A-Za-z]/.test(s) && !/[a-z]/.test(s);

// str.capitalize() for ASCII.
const capitalize = (s) => (s.length === 0 ? s : s[0].toUpperCase() + s.slice(1).toLowerCase());

/** The word with ’ as ', or an error if it is not a word. */
function check(word) {
  requireString(word);
  word = word.replaceAll("’", "'");
  if (!WORD.test(word)) throw new RangeError(`expected a word of letters A-Z (with ' inside), got '${word}'`);
  return word;
}

/**
 * Katakana readings of English words, with the model, the dictionary of exceptions, the
 * hand rules and the word tables. Make one with loadEiyomi or createEiyomi. The members
 * whose names start with _ are for the demo page (js/demo), not part of the API.
 */
export class Eiyomi {
  /** The texts of joint.tsv, exceptions.tsv, hand_rules.tsv and words.tsv. */
  constructor({ joint, exceptions, handRules, words }) {
    this._words = loadWords(words);
    this._engine = new Engine(JointModel.parse(joint), loadRules(handRules));
    this._dict = ExceptionDictionary.parse(exceptions);
    this._rulesCache = new Map();
    /**
     * Titles and common abbreviations that readWord reads as words (lowercase -> reading),
     * with or without a period (Mr., Dr), only as a whole word (not in MsBuild or
     * timeoutMs). Titles are read only with a capital and the rest in lowercase; those
     * flagged "any case" in words.tsv (vs, etc, ver) also in lowercase. In capitals
     * throughout, they are acronyms (MS, DR, VS, ETC, VER).
     */
    // Without a prototype, so that titles.constructor and the like are not titles.
    this.titles = Object.freeze(Object.assign(Object.create(null), Object.fromEntries(this._words.titles)));
  }

  _belowThousand(n) {
    const number = this._words.numbers;
    const words = [];
    if (n >= 100) {
      words.push(number.get(Math.floor(n / 100)), number.get(100));
      n %= 100;
    }
    if (n >= 10 && n < 20) {
      words.push(number.get(n));
    } else {
      if (n >= 20) words.push(number.get(Math.floor(n / 10) * 10));
      if (n % 10 !== 0) words.push(number.get(n % 10));
    }
    return words;
  }

  /** The English number words of n in katakana, in the American way (101: one hundred one). */
  _numberWords(n) {
    if (n === 0) return [this._words.numbers.get(0)];
    const words = [];
    for (const scale of SCALES) {
      if (n >= scale) {
        words.push(...this._numberWords(Math.floor(n / scale)), this._words.numbers.get(scale));
        n %= scale;
      }
    }
    return [...words, ...this._belowThousand(n)];
  }

  /**
   * The reading of an ordinal in digits (21st → トゥエンティーファースト), or null if the token
   * is not one. Numbers of a trillion and up are read digit by digit, then the ordinal of
   * the last digit. Throws TypeError for a token that is not a string.
   */
  readOrdinal(token) {
    requireString(token);
    const m = ORDINAL.exec(token);
    if (m === null) return null;
    const digits = m[1].replaceAll(",", "");
    const significant = digits.replace(/^0+/, "");
    const words = significant.length <= 12
      ? this._numberWords(significant.length === 0 ? 0 : Number(significant))
      : [...digits].map((d) => this._words.numbers.get(Number(d)));
    const last = words.at(-1);
    // サーティーン -> サーティーンス, トゥエンティー -> トゥエンティース
    const ordinal = this._words.ordinalOf.get(last) || last + "ス";
    return words.slice(0, -1).join("") + ordinal;
  }

  /** The reading of a title or abbreviation in titles (Mr, Mr., etc), or null. */
  _title(word) {
    const bare = word.endsWith(".") ? word.slice(0, -1) : word;
    const lower = bare.toLowerCase();
    // Mr or vs, Vs; not mr, MR, MRs (merge requests) or vS.
    if (bare !== capitalize(bare) && !(this._words.anyCase.has(lower) && bare === lower)) return null;
    return this._words.titles.get(lower) ?? null;
  }

  /**
   * Whether readWord reads the word as a title or abbreviation in titles (Mr, Mr., etc; not
   * mr, MR or MRs). Throws TypeError for a word that is not a string.
   */
  isTitle(word) {
    requireString(word);
    return TITLE_TOKEN.test(word) && this._title(word) !== null;
  }

  /**
   * [the part before the last apostrophe, the ending after it], with ending null when it is
   * not one of the endings (rock'n'roll). The part before may have apostrophes too (O'Brien's).
   */
  _splitEnding(word) {
    const endings = this._words.apostropheEndings;
    const at = word.lastIndexOf("'");
    const base = at < 0 ? "" : word.slice(0, at);
    const ending = (at < 0 ? word : word.slice(at + 1)).toLowerCase();
    if (!endings.has(ending)) return [base, null];
    // Endings one after another (wouldn't've, wouldn'tn't) are not taken apart.
    const rest = ending === "t" ? base.slice(0, -1) : base;
    if (rest.includes("'") && endings.has(rest.slice(rest.lastIndexOf("'") + 1).toLowerCase())) return [base, null];
    if (ending === "t" && !(base.replaceAll("'", "").length >= 2 && (base.at(-1) === "n" || base.at(-1) === "N"))) {
      return [base, null];
    }
    return [base, ending];
  }

  /**
   * The reading of base + 'ending from the reading of base (kana). With spelled, base was
   * read letter by letter, so 's follows the sound of the last letter's name.
   */
  _attach(kana, base, ending, spelled = false) {
    if (ending === "s") {
      if (kana.endsWith("ト") && !spelled) return kana.slice(0, -1) + "ツ"; // it's, that's (not Z's: ゼットズ)
      if (kana.endsWith("ド")) return kana.slice(0, -1) + "ズ";             // Ted's
      if (kana.endsWith("ク") || kana.endsWith("プ") || kana.endsWith("フ")) return kana + "ス"; // Anthropic's, tech's
      const lowerBase = base.toLowerCase();
      if (!spelled && ["s", "x", "z", "sh", "ch", "ce", "se", "ge", "ze"].some((e) => lowerBase.endsWith(e))) {
        return kana + "イズ";                                               // boss's, judge's
      }
      if (spelled && (kana.endsWith("ス") || kana.endsWith("チ"))) return kana + "イズ"; // AWS's, SSH's
      if (!spelled && kana.endsWith("ツ")) return kana;                     // content's (コンテンツ already ends in the s sound)
      return kana + "ズ";                                                   // John's, he's, GE's
    }
    const endingKana = this._words.apostropheEndings.get(ending);
    if (ending === "t" || !endingKana) throw new RangeError(`unknown ending '${ending}'`);
    return kana + endingKana;
  }

  /** Read a word letter by letter (HTML → エイチティーエムエル); apostrophes are skipped. */
  spellLetters(word) {
    let out = "";
    for (const ch of check(word).toLowerCase()) {
      if (ch !== "'") out += this._words.letterNames.get(ch);
    }
    return out;
  }

  /**
   * Whether to read the word letter by letter: one letter, all capitals, or no vowel letter.
   * A word with an apostrophe is not (DON'T); readWord judges the part before it. Nor is a
   * in lowercase, which as a word is the article (ア); a capital A is the letter. readWord
   * reads a word in capitals throughout that the dictionary flags "capitals" as a word all
   * the same (JSON ジェイソン).
   */
  isAcronym(word) {
    word = check(word);
    if (word.includes("'") || word === "a") return false;
    if (word.length === 1 || (isUpper(word) && word.length >= 2)) return true;
    return !VOWEL_LETTER.test(word);
  }

  /**
   * Katakana reading of a word of letters A-Z (case is ignored). The word may have
   * apostrophes inside (it's, don't, Anthropic's): a word that is not in the dictionary
   * is read as the part before the last apostrophe plus the ending after it ('s, 'll,
   * 're, 've, 'd, 'm, n't); other apostrophes are ignored. A word that is not in the
   * dictionary but is a dictionary word plus a regular ending (responds, persuading,
   * scanned) is read as that word plus the ending. ’ is read as '.
   *
   * Returns a non-empty string. Throws RangeError for a string that is not a word of that
   * form and TypeError for a value that is not a string. {exceptions: false} skips the
   * dictionary of exceptions.
   */
  toKatakana(word, { exceptions = true } = {}) {
    return this._toKatakanaLower(check(word).toLowerCase(), exceptions);
  }

  // to_katakana in __init__.py, with its recursion for n't taken as a loop (as in the C#
  // version): n't after n't (x'n't'n't...) is read as the rest plus the kana of n't for each.
  _toKatakanaLower(lower, exceptions) {
    let nt = 0;
    const reading = (kana) => kana + this._words.apostropheEndings.get("t").repeat(nt);
    for (;;) {
      if (exceptions) {
        const hit = this._dict.readings.get(lower);
        if (hit !== undefined) return reading(hit);
      }
      if (!lower.includes("'")) break;
      const [base, ending] = this._splitEnding(lower);
      if (ending === null) {
        lower = lower.replaceAll("'", "");
        continue;
      }
      if (ending === "t") {
        // n't: the n belongs to the ending (isn't = is + n't). An apostrophe left at the
        // end of the rest (x'n't) is not part of a word.
        lower = base.slice(0, -1).replace(/'+$/, "");
        nt++;
        continue;
      }
      return reading(this._attach(this._toKatakanaLower(base, exceptions), base, ending));
    }
    if (exceptions) {
      const derived = this._derived(lower);
      if (derived !== null) return reading(derived[2]);
    }
    return reading(this._rulesReading(lower));
  }

  /** The reading of a lowercase word of letters without the dictionary (cached). */
  _rulesReading(lower) {
    const cached = this._rulesCache.get(lower);
    if (cached !== undefined) return cached;
    let kana = compose(this._engine.phones(lower));
    if (kana.length === 0) kana = this.spellLetters(lower);
    if (this._rulesCache.size >= RULES_CACHE_SIZE) this._rulesCache.clear();
    this._rulesCache.set(lower, kana);
    return kana;
  }

  /**
   * [base, ending, reading] of a lowercase word that is not in the dictionary but is a
   * dictionary word plus a regular ending (responds = respond + s), or null.
   */
  _derived(lower) {
    if (lower.includes("'") || this._dict.readings.has(lower)) return null;
    return derive(lower, this._dict.readings, this._dict.bases, (w) => this._rulesReading(w));
  }

  /**
   * Whether a word in capitals throughout (two letters or more) is read from the
   * dictionary, not letter by letter: its row is flagged "capitals" (JSON; not IT).
   */
  _capitalsWord(word, exceptions = true) {
    return exceptions && word.length >= 2 && isUpper(word) && this._dict.capitals.has(word.toLowerCase());
  }

  /**
   * Split camel case: OpenAI → [Open, AI], HTMLParser → [HTML, Parser], iPhone → [i, Phone].
   * The plural of an acronym is one part (GPUs, GPUsList → [GPUs, List]). A word of several
   * parts that is a software name or technical term of the dictionary of exceptions, also
   * before an apostrophe ending, is kept whole (IoT, IoT's, GitLab). A word in capitals
   * throughout is one part already, so IT and US stay acronyms.
   */
  splitWords(word) {
    return this._splitWords(word);
  }

  /** splitWords; with exceptions false, a word in the dictionary is split as any other. */
  _splitWords(word, exceptions = true) {
    word = check(word);
    const parts = word.match(PARTS) ?? [];
    if (exceptions && parts.length > 1 && this._wholeInDictionary(word)) return [word];
    return parts;
  }

  /**
   * Whether the word, or the part before its apostrophe ending (IoT's: iot), is a row of the
   * dictionary that is read as a whole in camel case.
   */
  _wholeInDictionary(word) {
    const lower = word.toLowerCase().replaceAll("’", "'");
    const keys = [lower];
    if (lower.includes("'")) {
      const [base, ending] = this._splitEnding(lower);
      keys.push(ending === null ? lower.replaceAll("'", "") : ending === "t" ? base.slice(0, -1) : base);
    }
    return keys.some((key) => this._dict.whole.has(key));
  }

  /**
   * The base readWord spells letter by letter in a part with an apostrophe ending (AI's →
   * AI), or null. A word in the dictionary is not spelled.
   */
  _spelledBase(part, exceptions = true) {
    part = check(part);
    if (!part.includes("'") || (exceptions && this._dict.readings.has(part.toLowerCase()))) return null;
    const [base, ending] = this._splitEnding(part);
    // a before an ending is the letter (a's), not the article isAcronym reads a as.
    if (ending === null || ending === "t" || base.includes("'") || !(this.isAcronym(base) || base === "a")) return null;
    if (this._capitalsWord(base, exceptions)) return null; // JSON's: ジェイソンズ
    if (base.length >= 2 && isUpper(part)) {
      const lower = base.toLowerCase();
      if (ending !== "s" || this._words.sWords.has(lower)
          || (exceptions && (this._dict.readings.has(lower) || this._derived(lower) !== null))) {
        return null;
      }
    }
    return base;
  }

  /**
   * The acronym in a part that is its plural (GPU of GPUs, OS of OSes), or null. A part
   * that is a word of the dictionary itself is neither.
   */
  _pluralBase(part, exceptions = true) {
    const m = PLURAL.exec(check(part));
    if (m === null || (exceptions && this._dict.readings.has(part.toLowerCase()))) return null;
    return m[1] || m[2];
  }

  /** Whether a part is the letter a, not the article: a lowercase a as one of several parts of a camel-case word (aPlus). */
  _letterA(part, pos) {
    return pos !== ALONE && part === "a";
  }

  /**
   * The reading of a part that is a title or abbreviation, also with an apostrophe ending
   * (Dr's), or null. Only a whole word is one.
   */
  _titlePart(part, pos) {
    part = check(part);
    if (pos !== ALONE) return null;
    const whole = this._title(part);
    if (whole !== null || !part.includes("'")) return whole;
    const [base, ending] = this._splitEnding(part);
    if (ending === null || ending === "t" || base.includes("'")) return null;
    const baseTitle = this._title(base);
    if (baseTitle === null) return null;
    return this._attach(baseTitle, base, ending);
  }

  /** One part of splitWords, read as readWord reads it (pos: ALONE, FIRST or LATER). */
  _readPart(part, exceptions = true, pos = ALONE) {
    const titled = this._titlePart(part, pos);
    if (titled !== null) return titled;
    if (this._letterA(part, pos)) return this.spellLetters(part);
    let base = this._spelledBase(part, exceptions);
    if (base !== null) return this._attach(this.spellLetters(base), base, this._splitEnding(check(part))[1], true);
    base = this._pluralBase(part, exceptions);
    if (base !== null) {
      if (this._capitalsWord(base, exceptions)) return this._attach(this.toKatakana(base, { exceptions }), base, "s");
      return this._attach(this.spellLetters(base), base, "s", true);
    }
    if (this.isAcronym(part) && !this._capitalsWord(part, exceptions)) return this.spellLetters(part);
    return this.toKatakana(part, { exceptions });
  }

  /**
   * ジ before a word read from a vowel sound (apple, hour, FBI), ザ otherwise (one, user,
   * URL; a word readWord does not read, such as 3). The reading tells the sound, not the
   * spelling, but a word spelled with w or y begins with a consonant even where its reading
   * begins with イ or ウ (year イヤー, wool ウール).
   */
  _theReading(nextWord) {
    let kana;
    try {
      kana = this.readWord(nextWord);
    } catch (e) {
      if (e instanceof RangeError) return "ザ";
      throw e;
    }
    return VOWEL_KANA.includes(kana.slice(0, 1)) && !["w", "y"].includes(nextWord.slice(0, 1).toLowerCase()) ? "ジ" : "ザ";
  }

  /**
   * Split camel case, spell acronyms and convert the other parts. Also takes an ordinal in
   * digits (1st, 22nd, 1,000th: see readOrdinal) and a title or abbreviation in titles,
   * with or without a period (Mr., etc); a period after any other word is not accepted
   * (RangeError), as in toKatakana.
   *
   * nextWord is the word after this one in the text, which the article the (or The) is
   * read by: ジ before a word read from a vowel sound (the apple, the hour), ザ otherwise
   * and without nextWord (null or undefined). The words of other readings ignore it. It is
   * an option, as exceptions of toKatakana is, so that readWord can still be given to
   * words.map, which passes the index after the word. The next word given as the second
   * argument itself, as in the Python and C# versions, is a TypeError.
   */
  readWord(word, options = {}) {
    if (typeof options === "string") throw new TypeError("give the next word as { nextWord }");
    const { nextWord = null } = options;
    if (nextWord !== null) requireString(nextWord);
    requireString(word);
    if (THE.includes(word) && nextWord !== null) return this._theReading(nextWord);
    const ordinal = this.readOrdinal(word);
    if (ordinal !== null) return ordinal;
    if (TITLE_TOKEN.test(word)) {
      const titled = this._title(word);
      if (titled !== null) return titled;
    }
    const parts = this.splitWords(word);
    const positions = partPositions(parts);
    return parts.map((p, k) => this._readPart(p, true, positions[k])).join("");
  }
}

/** An Eiyomi from the texts of joint.tsv, exceptions.tsv, hand_rules.tsv and words.tsv. */
export function createEiyomi({ joint, exceptions, handRules, words }) {
  return new Eiyomi({ joint, exceptions, handRules, words });
}

const DATA = new URL("../../src/eiyomi/", import.meta.url);

// A URL with a scheme of two letters or more (http:, file:); a Windows drive (D:) is not one.
const SCHEME = /^[A-Za-z][A-Za-z0-9+.-]+:/;

async function readText(location) {
  const node = typeof process !== "undefined" && Boolean(process.versions?.node);
  let url;
  if (node && globalThis.location === undefined && typeof location === "string" && !SCHEME.test(location)) {
    // In Node without a page (Electron with Node in a page has one), a string that is not
    // a URL is a file path, relative to the current directory.
    const { pathToFileURL } = await import("node:url");
    url = pathToFileURL(location);
  } else {
    // In a browser, relative to the page.
    url = new URL(location, globalThis.location?.href);
  }
  if (node && url.protocol === "file:") {
    const { readFile } = await import("node:fs/promises");
    return readFile(url, "utf8");
  }
  const res = await fetch(url);
  if (!res.ok) throw new Error(`cannot load ${url}: HTTP ${res.status}`);
  return res.text();
}

/**
 * Load the model, the dictionary, the hand rules and the word tables and make an Eiyomi.
 * By default they are the files of the Python version (joint.tsv, exceptions.tsv,
 * hand_rules.tsv and words.tsv in src/eiyomi), found relative to this module: read from
 * the file system in Node, fetched over HTTP in a browser. jointUrl, exceptionsUrl,
 * handRulesUrl and wordsUrl give other places: a URL object or a URL string (relative to
 * the page in a browser, or to the worker's script in a worker), or in Node without a page
 * also a file path (relative to the current directory).
 */
export async function loadEiyomi({
  jointUrl = new URL("joint.tsv", DATA),
  exceptionsUrl = new URL("exceptions.tsv", DATA),
  handRulesUrl = new URL("hand_rules.tsv", DATA),
  wordsUrl = new URL("words.tsv", DATA),
} = {}) {
  const [joint, exceptions, handRules, words] = await Promise.all(
    [jointUrl, exceptionsUrl, handRulesUrl, wordsUrl].map(readText));
  return new Eiyomi({ joint, exceptions, handRules, words });
}

// Hand rules: a chunk of spelling read as phones when the letters before and after it
// match the contexts (a port of src/eiyomi/rules.py), and the reader of hand_rules.tsv.
//
// Contexts are regular expressions over the lowercase word padded with "#" at both ends,
// with the macros V (a vowel letter), C (a consonant letter) and E (e, i or y). The left
// context must match right before the chunk and sees at most LEFT_WINDOW characters; the
// right context must match right after it.

import { tokens } from "./phones.js";

export const LEFT_WINDOW = 32;
const SOURCES = ["phonics", "loanword", "tuned"];
// The columns of hand_rules.tsv, and the flag of an override rule.
const COLUMNS = ["chunk", "out", "left", "right", "src", "flags", "note"];
const OVERRIDE = "override";

const MACROS = { V: "[aeiou]", C: "[bcdfghjklmnpqrstvwxyz]", E: "[eiy]" };

function expand(context) {
  let out = "";
  for (const ch of context) out += MACROS[ch] ?? ch;
  return out;
}

export class Rule {
  constructor(chunk, out, left = "", right = "", override = false, src = "phonics", note = "") {
    if (!SOURCES.includes(src)) throw new RangeError(`unknown source '${src}' for rule '${chunk}'`);
    this.chunk = chunk;
    this.out = out;
    this.left = left;
    this.right = right;
    /** Whether the rule replaces the model's phones of the units it covers (Engine.jointSteps). */
    this.override = override;
    this.src = src;
    this.note = note;
    this.leftRe = left ? new RegExp("(?:" + expand(left) + ")$") : null;
    // Sticky: matched at lastIndex only, as re.match(text, pos) in Python.
    this.rightRe = right ? new RegExp(expand(right), "y") : null;
    this.phones = tokens(out);
  }

  /** Whether the rule applies at index i of the padded text. */
  matches(text, i) {
    const end = i + this.chunk.length;
    if (!text.startsWith(this.chunk, i)) return false;
    if (this.rightRe !== null) {
      this.rightRe.lastIndex = end;
      if (!this.rightRe.test(text)) return false;
    }
    if (this.leftRe !== null && !this.leftRe.test(text.slice(Math.max(0, i - LEFT_WINDOW), i))) {
      return false;
    }
    return true;
  }
}

/**
 * Rules indexed by their first letter; longer chunks are tried first, and among chunks of
 * the same length, rules in the order they were given.
 */
export class RuleSet {
  constructor(rules) {
    this.byLetter = new Map();
    rules.forEach((rule, order) => {
      const letter = rule.chunk[0];
      if (!this.byLetter.has(letter)) this.byLetter.set(letter, []);
      this.byLetter.get(letter).push([order, rule]);
    });
    for (const [letter, list] of this.byLetter) {
      list.sort((a, b) => b[1].chunk.length - a[1].chunk.length || a[0] - b[0]);
      this.byLetter.set(letter, list.map(([, rule]) => rule));
    }
  }

  match(text, i) {
    const rules = this.byLetter.get(text[i]);
    if (rules !== undefined) {
      for (const rule of rules) {
        if (rule.matches(text, i)) return rule;
      }
    }
    return null;
  }
}

/**
 * The rules of a text in the format of hand_rules.tsv, in the order of its rows (as
 * load_rules in rules.py). Lines that are empty or start with "#" are comments. The first
 * other line is the column names; each row after it is a rule, with its columns separated
 * by tabs (trailing empty columns may be left out). Throws an Error for a row that is not
 * a valid rule.
 */
export function loadRules(text) {
  const rules = [];
  let header = true;
  // Lines end in LF, CRLF or CR, as Python and .NET read them.
  for (const line of text.split(/\r\n|\r|\n/)) {
    if (line.trim().length === 0 || line.startsWith("#")) continue;
    const cols = line.split("\t");
    if (header) {
      if (cols.join("\t") !== COLUMNS.join("\t")) throw new Error(`hand_rules.tsv: the first row is not the column names: ${line}`);
      header = false;
      continue;
    }
    if (cols.length > COLUMNS.length) throw new Error(`hand_rules.tsv: too many columns: ${line}`);
    while (cols.length < COLUMNS.length) cols.push("");
    const [chunk, out, left, right, src, flags, note] = cols;
    // Rules are matched against the lowercase word.
    if (!/^[a-z]+$/.test(chunk)) throw new Error(`hand_rules.tsv: the chunk is not in lowercase letters a-z: ${line}`);
    if (flags !== "" && flags !== OVERRIDE) throw new Error(`hand_rules.tsv: unknown flags '${flags}' in ${line}`);
    try {
      rules.push(new Rule(chunk, out, left, right, flags === OVERRIDE, src, note));
    } catch (e) {
      // An unknown phone or source, or a context that is not a regular expression.
      throw new Error(`hand_rules.tsv: ${e.message} in ${line}`, { cause: e });
    }
  }
  if (header) throw new Error("hand_rules.tsv: no column names");
  return rules;
}

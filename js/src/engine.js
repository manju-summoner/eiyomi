// Conversion of a lowercase word to phones with the joint model and the hand rules (a port
// of src/eiyomi/engine.py), and the dictionary of exceptions. The model reads the word;
// then the override rules replace the phones of the units they cover, and a unit the model
// has never seen is read with the hand rules.

import { RuleSet } from "./rules.js";

export class Engine {
  /** joint: a JointModel; rules: the hand rules (loadRules). */
  constructor(joint, rules) {
    this.rules = rules;
    this.joint = joint;
    this.hand = new RuleSet(rules);
    this.override = new RuleSet(rules.filter((r) => r.override));
  }

  /** Phones for a lowercase word of letters a-z. */
  phones(word) {
    return this.jointSteps(word).flatMap((step) => step.phones);
  }

  /**
   * Phones for a lowercase word of letters a-z with the hand rules only (how the joint
   * reading reads a unit the model has never seen).
   */
  handPhones(word) {
    const text = "#" + word + "#";
    const out = [];
    let i = 1;
    const end = text.length - 1;
    while (i < end) {
      const rule = this.hand.match(text, i);
      if (rule === null) {
        // Unreachable with the default rules (every letter has a default); kept so that a
        // custom rule set cannot loop forever.
        i += 1;
        continue;
      }
      out.push(...rule.phones);
      i += rule.chunk.length;
    }
    return out;
  }

  /**
   * The reading unit by unit, for a lowercase word: what the model read and what replaced
   * it. Each step is {unit, model, phones, how, rule}: model the phones the model gave the
   * unit, phones the phones used in the output, how "model" (the model's phones),
   * "unseen" (a unit the model never saw, read with the hand rules), "override" (replaced
   * by rule, which may span the following units) or "covered" (part of the span of rule).
   */
  jointSteps(word) {
    const { units, emits } = this.joint.decode(word);
    const text = "#" + word + "#";
    const starts = [];
    const indexOf = new Map();
    let i = 1;
    units.forEach((unit, k) => {
      starts.push(i);
      indexOf.set(i, k);
      i += unit.length;
    });
    indexOf.set(text.length - 1, units.length);
    const steps = units.map((unit, k) => ({ unit, model: emits[k], phones: emits[k], how: "model", rule: null }));
    for (const step of steps) {
      if (!this.joint.hasCandidates(step.unit)) {
        step.phones = this.handPhones(step.unit);
        step.how = "unseen";
      }
    }
    // Override rules that start and end at unit boundaries replace the phones of the units
    // they cover. A rule that starts inside the span of an earlier rule is skipped, so no
    // unit is read twice.
    let covered = 0;
    for (let k = 0; k < units.length; k++) {
      if (k < covered) continue;
      const rule = this.override.match(text, starts[k]);
      if (rule === null) continue;
      const last = indexOf.get(starts[k] + rule.chunk.length);
      if (last === undefined) continue;
      steps[k].phones = rule.phones;
      steps[k].how = "override";
      steps[k].rule = rule;
      for (let j = k + 1; j < last; j++) {
        steps[j].phones = [];
        steps[j].how = "covered";
        steps[j].rule = rule;
      }
      covered = last;
    }
    return steps;
  }
}

// Rows with these notes never take a regular ending (see bases).
const NO_ENDING_NOTES = new Set(["function word", "number", "contraction"]);
// Rows with these notes are read as a whole also in camel case (IoT, GitLab; see whole).
const WHOLE_NOTES = new Set(["software name", "technical term"]);
const NO_ENDINGS = "no endings";
const CAPITALS = "capitals";
const FLAGS = new Set([NO_ENDINGS, CAPITALS]);

/** The dictionary of exceptions (exceptions.tsv), as in src/eiyomi/engine.py. */
export class ExceptionDictionary {
  /** Load the dictionary from the text of exceptions.tsv (word<TAB>kana<TAB>note<TAB>flags). */
  static parse(text) {
    const dict = new ExceptionDictionary();
    let header = true;
    for (const line of text.split(/\r\n|\r|\n/)) {
      if (line.trim().length === 0 || line.startsWith("#")) continue;
      const cols = line.split("\t");
      // Only the first line that is not a comment may be the column names, so a row for
      // the English word "word" is kept.
      if (header && cols[0] === "word" && cols.length >= 2 && cols[1] === "kana") {
        header = false;
        continue;
      }
      header = false;
      if (cols.length < 2 || cols[1].length === 0) throw new Error(`exceptions.tsv: a row without a reading: ${line}`);
      while (cols.length < 4) cols.push("");
      const flags = cols[3] ? cols[3].split(", ") : [];
      if (!flags.every((f) => FLAGS.has(f)) || new Set(flags).size !== flags.length) {
        throw new Error(`exceptions.tsv: unknown flags '${cols[3]}' in ${line}`);
      }
      const word = cols[0].toLowerCase().replaceAll("’", "'");
      const note = cols[2];
      dict.readings.set(word, cols[1]);
      if (!NO_ENDING_NOTES.has(note) && !flags.includes(NO_ENDINGS) && !word.includes("'")) dict.bases.add(word);
      if (WHOLE_NOTES.has(note)) dict.whole.add(word);
      if (flags.includes(CAPITALS)) dict.capitals.add(word);
    }
    return dict;
  }

  constructor() {
    /** word (lowercase) -> katakana. */
    this.readings = new Map();
    /**
     * The words that may take a regular ending (respond in responds): every row except
     * function words, numbers, contractions and rows flagged "no endings".
     */
    this.bases = new Set();
    /** The words read from the dictionary as a whole also in camel case: software names and technical terms. */
    this.whole = new Set();
    /** The words flagged "capitals": read from the dictionary also in capitals throughout (JSON). */
    this.capitals = new Set();
  }
}

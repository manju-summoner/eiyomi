// Joint-sequence (graphone) n-gram model of spelling units and phones (a port of
// src/eiyomi/joint.py; inference only).
//
// A word is a sequence of spelling units; each unit with the phones it is read as forms a
// graphone ("tion=sh o N"). The model gives the probability of the next graphone from the
// previous order-1 graphones with Witten-Bell interpolation, and the reading of a word is
// the graphone sequence of highest probability, found by beam search. Ties are broken as
// in the Python version (candidates by count, then phones; hypotheses by score, then
// history), so both give the same readings.

import { splitWhitespace } from "./phones.js";

export const BOS = "<s>";
export const EOS = "</s>";

// Graphone ids are packed into a history key as digits of base RADIX (see key), so a key
// stays an exact integer while RADIX ** (order - 1) * RADIX is below 2 ** 53.
const MAX_KEY = 2 ** 53;

export function graphone(unit, emit) {
  return unit + "=" + emit.join(" ");
}

/** Arrays of strings compared element by element, shorter first on a common prefix (tuples in Python). */
function compareSequences(a, b) {
  const n = Math.min(a.length, b.length);
  for (let k = 0; k < n; k++) {
    if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
  }
  return a.length - b.length;
}

/** The unit that starts at index i of the padded text (units sorted longest first). */
export function segment(text, i, units) {
  for (const unit of units) {
    if (text.startsWith(unit, i)) return unit;
  }
  return text[i];
}

export class JointModel {
  /** Load a model written by tools/eiyomi/train_joint.py, from the text of joint.tsv. */
  static parse(text, { beam = 32, maxCandidates = 12 } = {}) {
    let order = 0;
    let units = [];
    const ids = new Map();
    const names = [];
    const intern = (g) => {
      let id = ids.get(g);
      if (id === undefined) {
        id = names.length;
        ids.set(g, id);
        names.push(g);
      }
      return id;
    };
    // Histories as arrays of ids, keyed after all the graphones are known.
    const rows = [];
    let current = null;
    for (const line of text.split(/\r\n|\r|\n/)) {
      if (line.startsWith("#")) {
        if (line.startsWith("# order:")) {
          order = Number.parseInt(line.slice(line.indexOf(":") + 1).trim(), 10);
        } else if (line.startsWith("# units:")) {
          units = splitWhitespace(line.slice(line.indexOf(":") + 1));
        }
        continue;
      }
      if (line.length === 0) continue;
      const cols = line.split("\t");
      if (cols[0] === "H") {
        const hist = cols[1] ? cols[1].split("|").map(intern) : [];
        current = { hist, total: Number(cols[2]), types: Number(cols[3]), kept: 0, counts: null };
        rows.push(current);
      } else if (cols[0] === "N") {
        if (current === null) throw new Error("joint.tsv: an N line before any H line");
        const count = Number(cols[2]);
        if (current.counts === null) current.counts = new Map();
        current.counts.set(intern(cols[1]), count);
        current.kept += count;
      }
    }
    if (!(order >= 1)) throw new Error("joint.tsv: no '# order:' line");
    return new JointModel(order, units, ids, names, rows, beam, maxCandidates);
  }

  constructor(order, units, ids, names, rows, beam, maxCandidates) {
    this.order = order;
    /** The spelling units, longest first. */
    this.units = [...new Set(units)].sort((a, b) => b.length - a.length || (a < b ? -1 : a > b ? 1 : 0));
    this.ids = ids;
    // The id of a graphone that is not in the model (it has no counts in any history).
    this.unknown = names.length;
    this.names = [...names, ""];
    this.radix = names.length + 2;
    if (this.radix ** order >= MAX_KEY) throw new Error("joint.tsv: too many graphones for the order");
    this.beam = beam;
    this.eos = ids.get(EOS) ?? this.unknown;
    this.bos = ids.get(BOS) ?? this.unknown;
    this.histories = new Map();
    for (const row of rows) this.histories.set(this.key(row.hist), row);
    const root = this.histories.get(0);
    this.unigrams = root?.counts ?? new Map();
    this.unigramTotal = root?.total ?? 0;
    this.unigramTypes = this.unigrams.size;
    const byUnit = new Map();
    for (const [g, n] of this.unigrams) {
      if (g === this.eos) continue;
      const name = this.names[g];
      const eq = name.indexOf("=");
      const unit = name.slice(0, eq);
      const emit = splitWhitespace(name.slice(eq + 1));
      if (!byUnit.has(unit)) byUnit.set(unit, []);
      // The candidate is looked up by its graphone written again from unit and phones, as
      // in joint.py; the model file writes it that way already.
      byUnit.get(unit).push({ emit, count: n, id: ids.get(graphone(unit, emit)) ?? this.unknown });
    }
    /** unit -> [{emit, id}], most frequent first. */
    this.candidateMap = new Map();
    for (const [unit, list] of byUnit) {
      list.sort((a, b) => b.count - a.count || compareSequences(a.emit, b.emit));
      this.candidateMap.set(unit, list.slice(0, maxCandidates).map(({ emit, id }) => ({ emit, id })));
    }
    // The rank of each id in the order of the graphone strings, so that comparing the
    // ranks of two histories digit by digit compares them as tuples of str in Python.
    const byName = this.names.map((_, id) => id).sort((a, b) => (this.names[a] < this.names[b] ? -1 : this.names[a] > this.names[b] ? 1 : 0));
    this.rank = new Array(this.names.length);
    byName.forEach((id, r) => { this.rank[id] = r; });
    // radix ** k for k up to order - 1.
    this.powers = [1];
    for (let k = 1; k < order; k++) this.powers.push(this.powers[k - 1] * this.radix);
    this.cache = new Map();
  }

  // A history as one number: each id + 1 as a digit, so histories of different lengths
  // never share a key (the empty history is 0).
  key(hist) {
    let key = 0;
    for (const id of hist) key = key * this.radix + id + 1;
    return key;
  }

  // The same of the ranks of the graphones: for histories of the same length, the order of
  // the numbers is the order of the histories as tuples of str.
  rankKey(hist) {
    let key = 0;
    for (const id of hist) key = key * this.radix + this.rank[id] + 1;
    return key;
  }

  /** Whether the unit was seen in the data (it has candidate phones). */
  hasCandidates(unit) {
    return this.candidateMap.has(unit);
  }

  unitsOf(word) {
    const text = "#" + word + "#";
    const result = [];
    let i = 1;
    while (i < text.length - 1) {
      const unit = segment(text, i, this.units);
      result.push(unit);
      i += unit.length;
    }
    return result;
  }

  /**
   * The probability of graphone g after a history of order - 1 graphones, given as its
   * key. The keys of the shorter histories (the last graphones) are the key modulo the
   * powers of the radix; the lower orders are computed first, as in joint.py.
   */
  prob(key, g) {
    const cacheKey = key * this.radix + g;
    const cached = this.cache.get(cacheKey);
    if (cached !== undefined) return cached;
    const c0 = this.unigrams.get(g) ?? 0;
    let p = (c0 + 0.5) / (this.unigramTotal + 0.5 * (this.unigramTypes + 1));
    for (let k = 1; k < this.order; k++) {
      const h = this.histories.get(key % this.powers[k]);
      if (h === undefined) continue;
      // Witten-Bell: weight t for the lower order, plus the pruned counts.
      const n = h.total;
      const t = h.types;
      const c = h.counts === null ? 0 : (h.counts.get(g) ?? 0);
      p = (c + (t + n - h.kept) * p) / (n + t);
    }
    if (this.cache.size >= 200_000) this.cache.clear();
    this.cache.set(cacheKey, p);
    return p;
  }

  /**
   * The units of a lowercase word and the phones of each unit, of highest probability.
   * A unit never seen in the data gets no phones; the caller fills it in.
   */
  decode(word) {
    const units = this.unitsOf(word);
    const size = this.order - 1;
    // The key of the last size - 1 graphones of a history is its key modulo top.
    const top = size > 0 ? this.powers[size - 1] : 1;
    const start = new Array(size).fill(this.bos);
    // A hypothesis: the key of its history, the same of the ranks of its graphones (to
    // compare histories), score and back pointer ({prev, emit}).
    let hyps = [{ key: this.key(start), rankKey: this.rankKey(start), score: 0, back: null }];
    for (const unit of units) {
      // A unit never seen: its graphone "unit=" is not in the model.
      const cands = this.candidateMap.get(unit) ?? [{ emit: [], id: this.ids.get(unit + "=") ?? this.unknown }];
      const next = new Map();
      // hyps and cands are in a fixed order and the first of equal scores is kept, so
      // ties are broken as in joint.py.
      for (const hyp of hyps) {
        for (const cand of cands) {
          const s = hyp.score + Math.log(this.prob(hyp.key, cand.id));
          const key = size > 0 ? (hyp.key % top) * this.radix + cand.id + 1 : 0;
          const old = next.get(key);
          if (old === undefined) {
            const rankKey = size > 0 ? (hyp.rankKey % top) * this.radix + this.rank[cand.id] + 1 : 0;
            next.set(key, { key, rankKey, score: s, back: { prev: hyp.back, emit: cand.emit } });
          } else if (s > old.score) {
            old.score = s;
            old.back = { prev: hyp.back, emit: cand.emit };
          }
        }
      }
      hyps = [...next.values()].sort((a, b) => b.score - a.score || a.rankKey - b.rankKey).slice(0, this.beam);
    }
    let best = null;
    let bestScore = -Infinity;
    for (const hyp of hyps) {
      const s = hyp.score + Math.log(this.prob(hyp.key, this.eos));
      // max() in joint.py: the highest score, then the greatest history.
      if (best === null || s > bestScore || (s === bestScore && hyp.rankKey > best.rankKey)) {
        best = hyp;
        bestScore = s;
      }
    }
    const emits = [];
    for (let back = best.back; back !== null; back = back.prev) emits.push(back.emit);
    emits.reverse();
    return { units, emits };
  }
}

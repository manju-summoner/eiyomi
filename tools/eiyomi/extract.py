"""Extract the spelling-unit-to-phones table of eiyomi from kanalizer-dataset.

1. Each word is split into spelling units (eiyomi.engine.DEFAULT_UNITS) and
   each reading into phones (eiyomi.phones.decompose).
2. Units are aligned to phones with EM: each unit emits 0 to MAX_EMIT phones,
   trained on a sample and applied to every word by Viterbi. This follows the
   published description of many-to-many alignment for letter-to-phoneme
   conversion (Jiampojamarn, Kondrak and Sherif, NAACL 2007), restricted to
   one unit per step; it was written from the paper, not from an implementation.
3. For every unit, the outputs are counted under growing contexts (features in
   a fixed order, as in the IGTree decision trees of Daelemans, van den Bosch
   and Weijters, 1997; written from the paper's description). A context is
   kept if it was seen at least MIN_COUNT times and its most frequent output
   differs from the shorter context's (or a longer context below it is kept).
   A whole word appears only once in the data, so with MIN_COUNT >= 2 no entry
   is specific to a single word.

Usage: python tools/eiyomi/extract.py DATASET.jsonl [--out src/eiyomi/table.tsv]
       [--exclude WORDS.tsv]  (leave out the words in the first column, e.g. the loanword list)
       [--readings TEXT]  (where the readings come from, for the file header)
The bundled table is extracted from the same data as the bundled model (see
train_joint.py); to measure on the dev / held-out splits, extract a table from
SPLIT_DIR/train.jsonl instead.
Ties are broken by the output string, so the same input gives the same table.
"""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from eiyomi import phones as ph  # noqa: E402
from eiyomi.engine import DEFAULT_UNITS, context, segment, sort_units  # noqa: E402

MAX_EMIT = 4
FEATURES = ["R1", "L1", "R2", "L2", "R3", "L3", "R4", "L4"]
MIN_COUNT = 3
EM_SAMPLE = 20000
EM_ITERATIONS = 5
SEED = 1


def read_pairs(path: Path) -> list[tuple[str, tuple[str, ...]]]:
    pairs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            word = row["word"].lower()
            if not word.isascii() or not word.isalpha():
                continue
            phones = ph.decompose(row["kata"][0])
            if phones is None or len(phones) > MAX_EMIT * len(word):
                continue
            pairs.append((word, tuple(phones)))
    return pairs


def _initial_prob(k: int) -> float:
    return (0.3, 1.0, 0.6, 0.3, 0.1)[k]


_VOWEL_LETTERS = set("aeiouy")
_VOWEL_PHONES = set(ph.VOWELS)


def no_vowel_flags(units) -> list[bool]:
    """True for a consonant unit followed by a vowel unit: it may not emit a vowel, so the
    vowel goes to the vowel letters (an epenthetic vowel only comes before a consonant or
    at the end). This keeps the output of a span of units within those units."""
    flags = []
    for i, unit in enumerate(units):
        nxt = units[i + 1] if i + 1 < len(units) else ""
        flags.append(not (set(unit) & _VOWEL_LETTERS) and bool(nxt) and set(nxt) <= _VOWEL_LETTERS)
    return flags


class Aligner:
    def __init__(self, vowel_constraint: bool = True) -> None:
        self.prob: dict[tuple[str, tuple[str, ...]], float] = {}
        self.vowel_constraint = vowel_constraint

    def p(self, letter: str, emit: tuple[str, ...], no_vowel: bool = False) -> float:
        if no_vowel and self.vowel_constraint and _VOWEL_PHONES.intersection(emit):
            return 0.0
        if not self.prob:
            return _initial_prob(len(emit))
        return self.prob.get((letter, emit), 1e-9)

    def train(self, pairs, iterations: int) -> None:
        for _ in range(iterations):
            counts: dict[tuple[str, tuple[str, ...]], float] = defaultdict(float)
            for word, phones in pairs:
                self._expect(word, phones, counts)
            totals: dict[str, float] = defaultdict(float)
            for (letter, _), c in counts.items():
                totals[letter] += c
            self.prob = {key: c / totals[key[0]] for key, c in counts.items() if c > 0}

    def _expect(self, word, phones, counts) -> None:
        n, m = len(word), len(phones)
        flags = no_vowel_flags(word)
        alpha = [[0.0] * (m + 1) for _ in range(n + 1)]
        alpha[0][0] = 1.0
        for i in range(1, n + 1):
            letter = word[i - 1]
            row, prev = alpha[i], alpha[i - 1]
            for j in range(m + 1):
                s = 0.0
                for k in range(min(MAX_EMIT, j) + 1):
                    a = prev[j - k]
                    if a:
                        s += a * self.p(letter, phones[j - k:j], flags[i - 1])
                row[j] = s
        total = alpha[n][m]
        if total <= 0 or not math.isfinite(total):
            return
        beta = [[0.0] * (m + 1) for _ in range(n + 1)]
        beta[n][m] = 1.0
        for i in range(n - 1, -1, -1):
            letter = word[i]
            row, nxt = beta[i], beta[i + 1]
            for j in range(m + 1):
                s = 0.0
                for k in range(min(MAX_EMIT, m - j) + 1):
                    b = nxt[j + k]
                    if b:
                        s += self.p(letter, phones[j:j + k], flags[i]) * b
                row[j] = s
        for i in range(n):
            letter = word[i]
            for j in range(m + 1):
                a = alpha[i][j]
                if not a:
                    continue
                for k in range(min(MAX_EMIT, m - j) + 1):
                    b = beta[i + 1][j + k]
                    if b:
                        emit = phones[j:j + k]
                        counts[(letter, emit)] += a * self.p(letter, emit, flags[i]) * b / total

    def viterbi(self, word, phones) -> list[tuple[str, ...]] | None:
        n, m = len(word), len(phones)
        flags = no_vowel_flags(word)
        neg = -math.inf
        score = [[neg] * (m + 1) for _ in range(n + 1)]
        back = [[0] * (m + 1) for _ in range(n + 1)]
        score[0][0] = 0.0
        for i in range(1, n + 1):
            letter = word[i - 1]
            for j in range(m + 1):
                best, best_k = neg, 0
                for k in range(min(MAX_EMIT, j) + 1):
                    s = score[i - 1][j - k]
                    if s == neg:
                        continue
                    emit = phones[j - k:j]
                    if flags[i - 1] and self.vowel_constraint and _VOWEL_PHONES.intersection(emit):
                        continue
                    p = self.prob.get((letter, emit))
                    if not p:
                        continue
                    s += math.log(p)
                    if s > best:
                        best, best_k = s, k
                score[i][j], back[i][j] = best, best_k
        if score[n][m] == neg:
            return None
        emits = []
        j = m
        for i in range(n, 0, -1):
            k = back[i][j]
            emits.append(phones[j - k:j])
            j -= k
        emits.reverse()
        return emits


def units_of(word: str, units) -> tuple[str, ...]:
    text = "#" + word + "#"
    result = []
    i = 1
    while i < len(text) - 1:
        unit = segment(text, i, units)
        result.append(unit)
        i += len(unit)
    return tuple(result)


def majority(counter: dict) -> tuple:
    return min(counter.items(), key=lambda item: (-item[1], " ".join(item[0])))[0]


def build_table(aligned, features, min_count):
    counts: dict[str, dict[tuple, int]] = defaultdict(lambda: defaultdict(int))
    for word, units, emits in aligned:
        text = "#" + word + "#"
        i = 1
        for unit, emit in zip(units, emits):
            ctx = context(text, i, i + len(unit), features)
            for d in range(len(ctx) + 1):
                counts[unit + ":" + ctx[:d]][emit] += 1
            i += len(unit)
    totals = {key: sum(c.values()) for key, c in counts.items()}
    best = {key: majority(c) for key, c in counts.items()}
    keep: set[str] = set()
    # Deepest first, so that a node knows whether a child is kept.
    has_kept_child: set[str] = set()
    for key in sorted(counts, key=lambda k: -len(k)):
        unit, ctx = key.split(":", 1)
        if not ctx:
            keep.add(key)
            continue
        if totals[key] < min_count:
            continue
        parent = unit + ":" + ctx[:-1]
        if best[key] != best[parent] or key in has_kept_child:
            keep.add(key)
            has_kept_child.add(parent)
    return {key: (best[key], totals[key]) for key in keep}


def read_exclude(path: Path | None) -> set[str]:
    """Words in the first column of a TSV, without comments and the column names
    (a first non-comment line "word<TAB>kana...")."""
    words: set[str] = set()
    header = True
    if path:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line.strip() or line.startswith("#"):
                    continue
                cols = line.split("\t")
                if header and cols[0] == "word" and cols[1:2] == ["kana"]:
                    header = False
                    continue
                header = False
                words.add(cols[0].strip().lower())
    return words


def align(train: Path, units, exclude=frozenset()):
    """(aligned, pairs): aligned is a list of (word, units, emitted phones per unit)."""
    pairs = []
    for word, phones in read_pairs(train):
        if word in exclude:
            continue
        word_units = units_of(word, units)
        if len(phones) <= MAX_EMIT * len(word_units):
            pairs.append((word, word_units, phones))
    rng = random.Random(SEED)
    sample = sorted(pairs)
    rng.shuffle(sample)
    sample = sample[:EM_SAMPLE]
    aligner = Aligner()
    aligner.train([(u, p) for _, u, p in sample], EM_ITERATIONS)
    aligned = []
    for word, word_units, phones in pairs:
        emits = aligner.viterbi(word_units, phones)
        if emits is not None:
            aligned.append((word, word_units, emits))
    return aligned, pairs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("train", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "src" / "eiyomi" / "table.tsv")
    parser.add_argument("--features", default=" ".join(FEATURES))
    parser.add_argument("--min-count", type=int, default=MIN_COUNT)
    parser.add_argument("--units", default=" ".join(DEFAULT_UNITS))
    parser.add_argument("--exclude", type=Path, help="TSV whose first column lists words to leave out")
    parser.add_argument("--readings", default="the dataset's readings",
                        help="where the readings come from, for the file header")
    args = parser.parse_args()
    args.readings = " ".join(args.readings.split())  # one header line, whatever the shell passed
    features = args.features.split()
    units = sort_units(args.units.split())
    aligned, pairs = align(args.train, units, read_exclude(args.exclude))
    table = build_table(aligned, features, args.min_count)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Generated by tools/eiyomi/extract.py from {args.train.name}: words of kanalizer-dataset\n")
        f.write("# (https://huggingface.co/datasets/VOICEVOX/kanalizer-dataset, MIT License,\n")
        f.write(f"# Copyright (c) 2025 VOICEVOX) with {args.readings}. See NOTICE. Do not edit by hand:\n")
        f.write("# override entries with hand rules (override=True) or exceptions.tsv.\n")
        f.write(f"# words aligned: {len(aligned)} of {len(pairs)}; min count: {args.min_count}\n")
        f.write(f"# features: {' '.join(features)}\n")
        f.write(f"# units: {' '.join(units)}\n")
        f.write("unit\tcontext\tphones\tcount\n")
        for key in sorted(table):
            unit, ctx = key.split(":", 1)
            emit, total = table[key]
            f.write(f"{unit}\t{ctx}\t{' '.join(emit) or '-'}\t{total}\n")
    print(f"aligned {len(aligned)}/{len(pairs)} words, {len(table)} entries -> {args.out}")


if __name__ == "__main__":
    main()

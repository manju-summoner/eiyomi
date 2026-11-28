"""Joint-sequence (graphone) n-gram model of spelling units and phones.

A word is a sequence of spelling units (engine.DEFAULT_UNITS); each unit with the
phones it is read as forms a graphone ("tion=sh o N"). The model gives the
probability of the next graphone from the previous ORDER-1 graphones, and the
reading of a word is the graphone sequence of highest probability, found by beam
search over the candidate phones of each unit.

The method follows the published description of joint-sequence models for
grapheme-to-phoneme conversion (Bisani and Ney, Speech Communication 50, 2008),
restricted to fixed spelling units, with Witten-Bell interpolation of the orders
(the mass of the pruned n-grams of a history goes to the lower order, so the
probabilities of a history sum to 1, counting the unigram's share for unseen
graphones).
It was written from the paper, not from an implementation.

Ties are broken by fixed orders (the candidates of a unit by count, then phones;
the hypotheses by score, then history), so the same model gives the same output
every time.
"""
from __future__ import annotations

import math
from pathlib import Path

from .engine import segment, sort_units

BOS = "<s>"
EOS = "</s>"
_HIST_SEP = "|"


def graphone(unit: str, emit: tuple[str, ...]) -> str:
    return unit + "=" + " ".join(emit)


class JointModel:
    """Counts of graphone n-grams, pruned, with the totals and type counts of each history
    kept from before pruning (the pruned mass goes to the lower orders)."""

    def __init__(self, order: int, units, counts: dict, totals: dict, types: dict,
                 *, beam: int = 32, max_candidates: int = 12, cache_size: int = 200_000) -> None:
        self.order = order
        self.units = sort_units(units)
        self.counts = counts
        self.totals = totals
        self.types = types
        self.beam = beam
        self.max_candidates = max_candidates
        self.cache_size = cache_size
        self._cache: dict = {}
        self._kept = {h: sum(c.values()) for h, c in counts.items()}
        unigrams = counts.get((), {})
        self._unigram_total = totals.get((), 0)
        self._unigram_types = len(unigrams)
        by_unit: dict[str, dict[tuple[str, ...], int]] = {}
        for g, n in unigrams.items():
            if g == EOS:
                continue
            unit, emit = g.split("=", 1)
            by_unit.setdefault(unit, {})[tuple(emit.split())] = n
        self._candidates = {
            unit: [e for e, _ in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:max_candidates]]
            for unit, c in by_unit.items()
        }

    @classmethod
    def load(cls, path: Path, **kwargs) -> "JointModel":
        order = 0
        units: list[str] = []
        counts: dict = {}
        totals: dict = {}
        types: dict = {}
        hist: tuple[str, ...] | None = None
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if line.startswith("#"):
                    if line.startswith("# order:"):
                        order = int(line.split(":", 1)[1])
                    elif line.startswith("# units:"):
                        units = line.split(":", 1)[1].split()
                    continue
                if not line:
                    continue
                cols = line.split("\t")
                if cols[0] == "H":
                    hist = tuple(cols[1].split(_HIST_SEP)) if cols[1] else ()
                    totals[hist] = int(cols[2])
                    types[hist] = int(cols[3])
                elif cols[0] == "N":
                    if hist is None:
                        raise ValueError(f"{path}: an N line before any H line")
                    counts.setdefault(hist, {})[cols[1]] = int(cols[2])
        if order < 1:
            raise ValueError(f"{path}: no '# order:' line")
        return cls(order, units, counts, totals, types, **kwargs)

    def write(self, path: Path, header: list[str]) -> None:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for line in header:
                f.write(f"# {line}\n")
            f.write(f"# order: {self.order}\n")
            f.write(f"# units: {' '.join(self.units)}\n")
            for hist in sorted(self.totals):
                f.write(f"H\t{_HIST_SEP.join(hist)}\t{self.totals[hist]}\t{self.types[hist]}\n")
                for g, n in sorted(self.counts.get(hist, {}).items()):
                    f.write(f"N\t{g}\t{n}\n")

    def candidates(self, unit: str) -> list[tuple[str, ...]]:
        """Phones a unit was read as in the data, most frequent first (empty if never seen)."""
        return self._candidates.get(unit, [])

    def units_of(self, word: str) -> list[str]:
        text = "#" + word + "#"
        result = []
        i = 1
        while i < len(text) - 1:
            unit = segment(text, i, self.units)
            result.append(unit)
            i += len(unit)
        return result

    def prob(self, hist: tuple[str, ...], g: str) -> float:
        key = (hist, g)
        p = self._cache.get(key)
        if p is not None:
            return p
        if not hist:
            c = self.counts.get((), {}).get(g, 0)
            p = (c + 0.5) / (self._unigram_total + 0.5 * (self._unigram_types + 1))
        else:
            lower = self.prob(hist[1:], g)
            t = self.types.get(hist)
            if t is None:
                p = lower
            else:
                # Witten-Bell: weight t for the lower order, plus the pruned counts.
                n = self.totals[hist]
                c = self.counts.get(hist, {}).get(g, 0)
                p = (c + (t + n - self._kept.get(hist, 0)) * lower) / (n + t)
        if len(self._cache) >= self.cache_size:
            self._cache.clear()
        self._cache[key] = p
        return p

    def decode(self, word: str) -> tuple[list[str], list[tuple[str, ...]]]:
        """(units, phones of each unit) of highest probability for a lowercase word.
        A unit never seen in the data gets no phones; the caller fills it in."""
        units = self.units_of(word)
        # A hypothesis is (score, back pointer); a back pointer is (previous pointer, phones),
        # so a step costs the same however long the word is.
        hyps: dict[tuple[str, ...], tuple[float, tuple | None]] = {(BOS,) * (self.order - 1): (0.0, None)}
        for unit in units:
            cands = self.candidates(unit) or [()]
            new: dict[tuple[str, ...], tuple[float, tuple | None]] = {}
            # hyps and cands are in a fixed order and the first of equal scores is kept,
            # so ties are broken the same way every time.
            for hist, (score, back) in hyps.items():
                for emit in cands:
                    g = graphone(unit, emit)
                    s = score + math.log(self.prob(hist, g))
                    h2 = (hist + (g,))[1:]
                    old = new.get(h2)
                    if old is None or s > old[0]:
                        new[h2] = (s, (back, emit))
            hyps = dict(sorted(new.items(), key=lambda kv: (-kv[1][0], kv[0]))[:self.beam])
        best = max(hyps.items(), key=lambda kv: (kv[1][0] + math.log(self.prob(kv[0], EOS)), kv[0]))
        emits: list[tuple[str, ...]] = []
        back = best[1][1]
        while back is not None:
            back, emit = back
            emits.append(emit)
        emits.reverse()
        return units, emits


def build(aligned, order: int, prune: int, units) -> JointModel:
    """A model from aligned words: (word, units, phones of each unit).
    N-grams (order >= 2) seen fewer than `prune` times are dropped."""
    counts: dict = {}
    for _word, word_units, emits in aligned:
        seq = [BOS] * (order - 1) + [graphone(u, tuple(e)) for u, e in zip(word_units, emits)] + [EOS]
        for k in range(order - 1, len(seq)):
            for n in range(order):
                c = counts.setdefault(tuple(seq[k - n:k]), {})
                c[seq[k]] = c.get(seq[k], 0) + 1
    totals = {h: sum(c.values()) for h, c in counts.items()}
    types = {h: len(c) for h, c in counts.items()}
    pruned: dict = {}
    for h, c in counts.items():
        kept = c if not h else {g: n for g, n in c.items() if n >= prune}
        if kept:
            pruned[h] = kept
    return JointModel(order, units, pruned, totals, types)

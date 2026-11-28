"""Conversion of a lowercase word to phones with the hand rules and the extracted table.

Modes:
  "hand"    the hand-written rules only
  "table"   the extracted table, spelling unit by unit
  "hybrid"  hand rules marked override first, then the table, then the other hand rules
  "joint"   the graphone n-gram model (joint.py), then the hand rules marked override
            replace the phones of the units they cover; a unit the model has never
            seen is read with the hand rules
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import phones as ph
from .hand_rules import RULES
from .rules import Rule, RuleSet

MODES = ("hand", "table", "hybrid", "joint")
_DIR = Path(__file__).resolve().parent

# Spelling units of the table: chunks read as one unit, matched longest first.
# Any other letter is a unit by itself.
DEFAULT_UNITS = (
    "tch", "dge", "igh",
    "ch", "ck", "gh", "ph", "sh", "th", "wh", "qu",
    "bb", "cc", "dd", "ff", "gg", "kk", "ll", "mm", "nn", "pp", "rr", "ss", "tt", "zz",
    "ai", "ay", "au", "aw", "ea", "ee", "ei", "ey", "ie", "oa", "oi", "oo", "ou", "ow", "oy",
    "ue", "ui", "ew", "eu",
)


def sort_units(units) -> tuple[str, ...]:
    return tuple(sorted(set(units), key=lambda u: (-len(u), u)))


def segment(text: str, i: int, units) -> str:
    """The unit that starts at index i of the padded text (units sorted longest first)."""
    for unit in units:
        if text.startswith(unit, i):
            return unit
    return text[i]


def context(text: str, start: int, end: int, features) -> str:
    """Letters around text[start:end], in the order of features (R1 = the letter after)."""
    chars = []
    for f in features:
        n = int(f[1:])
        j = start - n if f[0] == "L" else end - 1 + n
        chars.append(text[j] if 0 <= j < len(text) else "#")
    return "".join(chars)


class Table:
    """Outputs of spelling units extracted from data, keyed by a growing context.

    The context of a unit is read in the order given by `features`
    (R1 L1 R2 L2...: the letter after the unit, the letter before it, ...).
    A key exists only where its output differs from the shorter context's,
    or where a longer context below it does; lookup walks down while keys exist.
    """

    def __init__(self, features, units, entries: dict[str, tuple[str, ...]]) -> None:
        self.features = list(features)
        self.units = sort_units(units)
        self.entries = entries

    @classmethod
    def load(cls, path: Path) -> "Table":
        features: list[str] = []
        units: list[str] = []
        entries: dict[str, tuple[str, ...]] = {}
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if line.startswith("#"):
                    if line.startswith("# features:"):
                        features = line.split(":", 1)[1].split()
                    elif line.startswith("# units:"):
                        units = line.split(":", 1)[1].split()
                    continue
                if not line or line.startswith("unit\t"):
                    continue
                unit, ctx, out, count = line.split("\t")[:4]
                entries[unit + ":" + ctx] = (tuple(ph.tokens("" if out == "-" else out)), int(count))
        if not features:
            raise ValueError(f"{path}: no '# features:' line")
        return cls(features, units, entries)

    def unit_at(self, text: str, i: int) -> str:
        return segment(text, i, self.units)

    def lookup(self, text: str, i: int, unit: str) -> tuple[tuple[str, ...], int] | None:
        """(phones, count of the deepest matching context), or None for an unknown unit."""
        best = self.entries.get(unit + ":")
        if best is None:
            return None
        ctx = context(text, i, i + len(unit), self.features)
        for d in range(1, len(ctx) + 1):
            hit = self.entries.get(unit + ":" + ctx[:d])
            if hit is None:
                break
            best = hit
        return best


class Engine:
    def __init__(self, rules=RULES, table: Table | None = None, joint=None) -> None:
        self.hand = RuleSet(rules)
        self.override = RuleSet([r for r in rules if r.override])
        self.table = table
        self.joint = joint

    def phones(self, word: str, mode: str = "hybrid") -> list[str]:
        """Phones for a lowercase word of letters a-z."""
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        if mode == "joint":
            if self.joint is None:
                raise ValueError("no joint model loaded")
            return self._joint_phones(word)
        if mode != "hand" and self.table is None:
            raise ValueError("no table loaded")
        text = "#" + word + "#"
        out: list[str] = []
        i = 1
        end = len(text) - 1
        while i < end:
            if mode == "hybrid":
                rule = self.override.match(text, i)
                if rule is not None:
                    out.extend(rule.phones)
                    i += len(rule.chunk)
                    continue
            if mode != "hand":
                unit = self.table.unit_at(text, i)
                hit = self.table.lookup(text, i, unit)
                if hit is not None:
                    out.extend(hit[0])
                    i += len(unit)
                    continue
            rule = self.hand.match(text, i)
            if rule is None:
                # Unreachable with the default rules (every letter has a default);
                # kept so that a custom rule set cannot loop forever.
                i += 1
                continue
            out.extend(rule.phones)
            i += len(rule.chunk)
        return out

    def _joint_phones(self, word: str) -> list[str]:
        return [p for step in self.joint_steps(word) for p in step.phones]

    def joint_steps(self, word: str) -> list["JointStep"]:
        """The joint mode unit by unit, for a lowercase word: what the model read and
        what replaced it. The phones of the steps, joined, are the joint mode's phones."""
        if self.joint is None:
            raise ValueError("no joint model loaded")
        units, emits = self.joint.decode(word)
        text = "#" + word + "#"
        starts = []
        i = 1
        for unit in units:
            starts.append(i)
            i += len(unit)
        steps = [JointStep(unit, tuple(emit), tuple(emit)) for unit, emit in zip(units, emits)]
        for step in steps:
            if not self.joint.candidates(step.unit):
                step.phones = tuple(self.phones(step.unit, "hand"))
                step.how = "unseen"
        # Override rules that start and end at unit boundaries replace the phones of the
        # units they cover. A rule that starts inside the span of an earlier rule is
        # skipped, so no unit is read twice.
        index_of = {s: k for k, s in enumerate(starts)}
        index_of[len(text) - 1] = len(units)
        covered = 0
        for k, s in enumerate(starts):
            if k < covered:
                continue
            rule = self.override.match(text, s)
            if rule is None:
                continue
            last = index_of.get(s + len(rule.chunk))
            if last is None:
                continue
            steps[k].phones = tuple(rule.phones)
            steps[k].how = "override"
            steps[k].rule = rule
            for j in range(k + 1, last):
                steps[j].phones = ()
                steps[j].how = "covered"
                steps[j].rule = rule
            covered = last
        return steps


@dataclass
class JointStep:
    """One spelling unit of the joint mode.

    model   the phones the model gave the unit
    phones  the phones used in the output
    how     "model" (the model's phones), "unseen" (a unit the model never saw,
            read with the hand rules), "override" (replaced by `rule`, which may
            span the following units) or "covered" (part of the span of `rule`)
    """
    unit: str
    model: tuple
    phones: tuple
    how: str = "model"
    rule: Rule | None = None


def default_joint_path() -> Path:
    return _DIR / "joint.tsv"


def default_table_path() -> Path:
    return _DIR / "table.tsv"


def _exception_rows(path: Path | None = None):
    """The rows of exceptions.tsv as (word, kana, note, flags), the word in lowercase with ’ as '
    and flags a frozenset of FLAGS (written "no endings, capitals" in the file)."""
    path = path or _DIR / "exceptions.tsv"
    header = True
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line.strip() or line.startswith("#"):
                continue
            cols = line.split("\t")
            # Only the first line that is not a comment may be the column names, so a
            # row for the English word "word" is kept.
            if header and cols[0] == "word" and cols[1:2] == ["kana"]:
                header = False
                continue
            header = False
            if len(cols) < 2 or not cols[1]:
                raise ValueError(f"{path}: a row without a reading: {line!r}")
            cols += [""] * (4 - len(cols))
            flags = cols[3].split(", ") if cols[3] else []
            if not set(flags) <= FLAGS or len(set(flags)) != len(flags):
                raise ValueError(f"{path}: unknown flags {cols[3]!r} in {line!r}")
            yield cols[0].lower().replace("’", "'"), cols[1], cols[2], frozenset(flags)


def load_exceptions(path: Path | None = None) -> dict[str, str]:
    """word -> katakana from exceptions.tsv (word<TAB>kana<TAB>note<TAB>flags)."""
    return {word: kana for word, kana, _, _ in _exception_rows(path)}


# Rows with these notes never take a regular ending (see load_bases).
NO_ENDING_NOTES = frozenset({"function word", "number", "contraction"})
# The flag of a row whose word takes no regular ending (desert: deserted is from the verb).
NO_ENDINGS = "no endings"
# The flag of a row whose word is read from the dictionary also in capitals throughout
# (JSON ジェイソン), where other words are acronyms read letter by letter (IT, US).
CAPITALS = "capitals"
FLAGS = frozenset({NO_ENDINGS, CAPITALS})


def load_bases(path: Path | None = None) -> frozenset[str]:
    """The words of exceptions.tsv that may take a regular ending (respond in responds):
    every row except function words, numbers, contractions and rows flagged "no endings"."""
    return frozenset(word for word, _, note, flags in _exception_rows(path)
                     if note not in NO_ENDING_NOTES and NO_ENDINGS not in flags and "'" not in word)


# Rows with these notes are read as a whole also in camel case (IoT, GitLab; see load_whole).
WHOLE_NOTES = frozenset({"software name", "technical term"})


def load_whole(path: Path | None = None) -> frozenset[str]:
    """The words of exceptions.tsv that read_word reads from the dictionary as a whole also
    in camel case (IoT, not Io + T): software names and technical terms. Other words in
    camel case are several words (NoBody is no body, not nobody)."""
    return frozenset(word for word, _, note, _ in _exception_rows(path) if note in WHOLE_NOTES)


def load_capitals(path: Path | None = None) -> frozenset[str]:
    """The words of exceptions.tsv flagged "capitals": read from the dictionary also when
    written in capitals throughout (JSON)."""
    return frozenset(word for word, _, _, flags in _exception_rows(path) if CAPITALS in flags)

"""Conversion of a lowercase word to phones with the joint model and the hand rules.

The graphone n-gram model (joint.py) reads the word; then the hand rules marked override
replace the phones of the units they cover, and a unit the model has never seen is read
with the hand rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from .hand_rules import RULES
from .rules import Rule, RuleSet

_DIR = Path(__file__).resolve().parent

# Spelling units of the model: chunks read as one unit, matched longest first.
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


class Engine:
    def __init__(self, joint, rules=RULES) -> None:
        self.joint = joint
        self.hand = RuleSet(rules)
        self.override = RuleSet([r for r in rules if r.override])

    def phones(self, word: str) -> list[str]:
        """Phones for a lowercase word of letters a-z."""
        return [p for step in self.joint_steps(word) for p in step.phones]

    def hand_phones(self, word: str) -> list[str]:
        """Phones for a lowercase word of letters a-z with the hand rules only (how the
        joint reading reads a unit the model has never seen)."""
        text = "#" + word + "#"
        out: list[str] = []
        i = 1
        end = len(text) - 1
        while i < end:
            rule = self.hand.match(text, i)
            if rule is None:
                # Unreachable with the default rules (every letter has a default);
                # kept so that a custom rule set cannot loop forever.
                i += 1
                continue
            out.extend(rule.phones)
            i += len(rule.chunk)
        return out

    def joint_steps(self, word: str) -> list["JointStep"]:
        """The reading unit by unit, for a lowercase word: what the model read and what
        replaced it. The phones of the steps, joined, are the phones of the word."""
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
                step.phones = tuple(self.hand_phones(step.unit))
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
    """One spelling unit of a reading (Engine.joint_steps).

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


# The columns of words.tsv, its tables and the flag of a title read also in lowercase.
WORD_COLUMNS = ("table", "key", "kana", "flags")
WORD_TABLES = ("letter", "title", "number", "ordinal", "s_contraction", "apostrophe")
ANY_CASE = "any case"
# The numbers of the table number, all of which read_ordinal needs: 0-19, the tens, 100
# and the scales.
NUMBERS = tuple(range(20)) + tuple(range(20, 100, 10)) + (100, 1000, 10 ** 6, 10 ** 9)

_NUMBER_KEYS = tuple(str(n) for n in NUMBERS)


def load_words(path: Path | None = None) -> dict[str, dict[str, tuple[str, str]]]:
    """table -> key -> (kana, flags) from words.tsv (table<TAB>key<TAB>kana<TAB>flags; see
    the top of the file), the rows of each table in the order of the file. The keys of
    number and ordinal are numbers of NUMBERS, the others lowercase letters a-z. Raises
    ValueError for a file that does not have the rows read_word needs."""
    path = path or _DIR / "words.tsv"
    tables: dict[str, dict[str, tuple[str, str]]] = {t: {} for t in WORD_TABLES}
    header = True
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line.strip() or line.startswith("#"):
                continue
            cols = line.split("\t")
            if header:
                if tuple(cols) != WORD_COLUMNS:
                    raise ValueError(f"{path}: the first row is not the column names: {line!r}")
                header = False
                continue
            if len(cols) > len(WORD_COLUMNS):
                raise ValueError(f"{path}: too many columns: {line!r}")
            cols += [""] * (len(WORD_COLUMNS) - len(cols))
            table, key, kana, flags = cols
            if table not in tables:
                raise ValueError(f"{path}: unknown table {table!r} in {line!r}")
            rows = tables[table]
            if not key or key in rows:
                raise ValueError(f"{path}: a row without a key or with a key given twice: {line!r}")
            # s_contraction has no kana, nor 's, whose kana follows the last sound.
            no_kana = table == "s_contraction" or (table == "apostrophe" and key == "s")
            if (not kana) != no_kana:
                raise ValueError(f"{path}: a row with a reading where none is expected, or without one: {line!r}")
            if flags and not (table == "title" and flags == ANY_CASE):
                raise ValueError(f"{path}: unknown flags {flags!r} in {line!r}")
            if table in ("number", "ordinal"):
                if key not in _NUMBER_KEYS:
                    raise ValueError(f"{path}: the key is not a number of NUMBERS: {line!r}")
            elif not re.fullmatch(r"[a-z]+", key):
                # Keys are looked up in lowercase (Mr is mr).
                raise ValueError(f"{path}: the key is not in lowercase letters a-z: {line!r}")
            rows[key] = (kana, flags)
    for table, required in (("letter", "abcdefghijklmnopqrstuvwxyz"),
                            ("number", _NUMBER_KEYS),
                            ("apostrophe", ("s", "t"))):
        missing = [key for key in required if key not in tables[table]]
        if missing:
            raise ValueError(f"{path}: {table} has no rows for {', '.join(missing)}")
    if len(tables["letter"]) != 26:
        raise ValueError(f"{path}: letter has rows other than a-z")
    # The ordinal of the last number word is looked up by its kana.
    if len({kana for kana, _ in tables["number"].values()}) != len(tables["number"]):
        raise ValueError(f"{path}: number has a kana given twice")
    return tables

"""The rule format, the rule matcher and the reader of hand_rules.tsv.

A rule maps a chunk of spelling to phones (see phones.py), on the condition
that the letters before and after the chunk match the contexts. Contexts are
regular expressions over the lowercase word padded with "#" at both ends,
with these macros:
  V  a vowel letter      [aeiou]
  C  a consonant letter  [bcdfghjklmnpqrstvwxyz]
  E  e, i or y           [eiy]
The left context must match right before the chunk (it is anchored at its end),
the right context right after it (anchored at its start). The left context sees
at most the LEFT_WINDOW characters before the chunk, the "#" of the word start
being one of them, so that matching takes the same time however long the word is;
a context such as "V[a-z]*C" therefore means "a vowel letter within the window".

Every rule records where it came from in `src`:
  "phonics"   general phonics knowledge (magic e, soft c and g, digraphs...)
  "loanword"  general conventions of Japanese loanword spelling
  "tuned"     added or changed by hand after measuring on the dev set,
              the loanword list (tools/eiyomi/loanwords.tsv) or a list of
              common English words (NGSL 1.2, not included)

The hand rules are in hand_rules.tsv (see load_rules and the top of the file), which the
C# version (csharp/Eiyomi/HandRules.cs) and the JavaScript one (js/src/rules.js) read as well.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

from . import phones as ph

SOURCES = ("phonics", "loanword", "tuned")

LEFT_WINDOW = 32

_MACROS = {"V": "[aeiou]", "C": "[bcdfghjklmnpqrstvwxyz]", "E": "[eiy]"}


def _expand(context: str) -> str:
    return "".join(_MACROS.get(ch, ch) for ch in context)


@dataclass(frozen=True)
class Rule:
    chunk: str
    out: str
    left: str = ""
    right: str = ""
    src: str = "phonics"
    # Override rules replace the model's phones of the units they cover
    # (engine.Engine.joint_steps).
    override: bool = False
    note: str = ""
    _left_re: re.Pattern = field(init=False, repr=False, compare=False)
    _right_re: re.Pattern = field(init=False, repr=False, compare=False)
    _phones: tuple = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.src not in SOURCES:
            raise ValueError(f"unknown source {self.src!r} for rule {self.chunk!r}")
        object.__setattr__(self, "_left_re", re.compile("(?:" + _expand(self.left) + ")$"))
        object.__setattr__(self, "_right_re", re.compile(_expand(self.right)))
        object.__setattr__(self, "_phones", tuple(ph.tokens(self.out)))

    @property
    def phones(self) -> tuple:
        return self._phones

    def matches(self, text: str, i: int) -> bool:
        """Whether the rule applies at index i of the padded text."""
        end = i + len(self.chunk)
        if text[i:end] != self.chunk:
            return False
        if self.right and not self._right_re.match(text, end):
            return False
        if self.left and not self._left_re.search(text, max(0, i - LEFT_WINDOW), i):
            return False
        return True


class RuleSet:
    """Rules indexed by their first letter; longer chunks are tried first,
    and among chunks of the same length, rules in the order they were given."""

    def __init__(self, rules: list[Rule]) -> None:
        self.rules = list(rules)
        self._by_letter: dict[str, list[tuple[int, Rule]]] = {}
        for order, rule in enumerate(self.rules):
            self._by_letter.setdefault(rule.chunk[0], []).append((order, rule))
        for letter, lst in self._by_letter.items():
            lst.sort(key=lambda item: (-len(item[1].chunk), item[0]))
        self._sorted = {letter: [rule for _, rule in lst] for letter, lst in self._by_letter.items()}

    def match(self, text: str, i: int) -> Rule | None:
        for rule in self._sorted.get(text[i], ()):
            if rule.matches(text, i):
                return rule
        return None


# The columns of hand_rules.tsv, and the flag of an override rule.
COLUMNS = ("chunk", "out", "left", "right", "src", "flags", "note")
OVERRIDE = "override"


def load_rules(path: Path) -> list[Rule]:
    """The rules of a file in the format of hand_rules.tsv, in the order of its rows.

    Lines that are empty or start with "#" are comments. The first other line is the
    column names (COLUMNS); each row after it is a rule, with its columns separated by
    tabs (trailing empty columns may be left out). flags is empty or "override".
    Raises ValueError for a row that is not a valid rule."""
    rules: list[Rule] = []
    header = True
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line.strip() or line.startswith("#"):
                continue
            cols = line.split("\t")
            if header:
                if tuple(cols) != COLUMNS:
                    raise ValueError(f"{path}: the first row is not the column names: {line!r}")
                header = False
                continue
            if len(cols) > len(COLUMNS):
                raise ValueError(f"{path}: too many columns: {line!r}")
            cols += [""] * (len(COLUMNS) - len(cols))
            chunk, out, left, right, src, flags, note = cols
            if not re.fullmatch(r"[a-z]+", chunk):
                # Rules are matched against the lowercase word.
                raise ValueError(f"{path}: the chunk is not in lowercase letters a-z: {line!r}")
            if flags not in ("", OVERRIDE):
                raise ValueError(f"{path}: unknown flags {flags!r} in {line!r}")
            try:
                rules.append(Rule(chunk, out, left=left, right=right, src=src,
                                  override=flags == OVERRIDE, note=note))
            except (ValueError, re.error) as e:
                # An unknown phone or source, or a context that is not a regular expression.
                raise ValueError(f"{path}: {e} in {line!r}") from e
    if header:
        raise ValueError(f"{path}: no column names")
    return rules

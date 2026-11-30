"""The hand-written rules (spelling -> phones) of hand_rules.tsv, shared with the C#
version. The format and the order in which rules are tried are described at the top of
the file and in rules.py.
"""
from __future__ import annotations

from pathlib import Path

from .rules import Rule, load_rules

RULES: list[Rule] = load_rules(Path(__file__).resolve().parent / "hand_rules.tsv")

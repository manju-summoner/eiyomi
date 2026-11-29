"""Regular endings on a word of the dictionary: responds = respond + s.

to_katakana reads a word that is not in the dictionary but is a dictionary word (the
base) plus a regular ending as the base's reading plus the ending's kana, so that the
forms of a word read like the word (respond レスポンド, responds レスポンズ; the model
alone reads リスポンズ). This module only splits the spelling and joins the kana;
which bases may take an ending and whether the split is real are decided in
to_katakana (see __init__.py).

Endings: -s/-es, -ed, -ing, -er, -ers, -ment, -ments, -ly. Spelling changes: a dropped
e (persuade -> persuading), a doubled consonant (scan -> scanned), y -> ies/ied/ily,
-le -> -ly (comfortable -> comfortably) and -ic -> -ically.

The kana follow the last sound of the base's reading, as in loanword spelling:
- s: ト -> ツ, ド -> ズ, ス・ズ・シュ -> シズ・ジズ, after ク・プ・フ or th ス, otherwise ズ
- ed: ト・ド -> テッド・デッド, after ク・プ・フ・ス・シュ・チ ト, otherwise ド
- ing, er: the vowel after the last consonant becomes イング, アー (ト -> ティング, ター)
- ment, ly: メント, リー after the reading (ル -> リー)

The spelling changes are those of English spelling in general, and the kana follow the
loanword conventions that the hand-written rows of exceptions.tsv use (developer
デベロッパー, existing イグジスティング, wants ウォンツ); they were checked against
those rows. They are hand-written: no dataset or G2P implementation was used.
"""
from __future__ import annotations

import re

from . import phones as ph

ENDINGS = ("s", "ed", "ing", "er", "ers", "ment", "ments", "ly")
# Endings that start with a vowel: one-syllable bases double their consonant before them.
_VOWEL_ENDINGS = ("ed", "ing", "er", "ers")
_LETTER_VOWELS = "aeiou"

# How the spelling of the base changes before the ending (see candidates).
PLAIN, DOUBLED, Y, LE, IC = "", "doubled", "y", "le", "ic"


def _one_syllable_cvc(base: str) -> bool:
    """One vowel group, ending in one vowel letter and one consonant other than w, x, y
    (not, scan): such a base doubles the consonant before a vowel ending (scanned), so
    an undoubled form is another word (noted is note + d, not not + ed)."""
    return (len(re.findall(r"[aeiouy]+", base)) == 1
            and re.search(r"(?:^|[^aeiou])[aeiou][^aeiouwxy]$", base) is not None)


def candidates(word: str) -> list[tuple[str, str, str]]:
    """The ways to split a lowercase word into (base, ending, change), longest base first.
    change is PLAIN, DOUBLED (scan + n + ed), Y (worry -> worries), LE (comfortable ->
    comfortably) or IC (basic -> basically)."""
    out: list[tuple[str, str, str]] = []

    def vowel_ending(stem: str, ending: str) -> None:
        # stem + an ending that starts with a vowel: the base is the stem with its last
        # consonant undoubled (scanned), the stem (reported) or the stem + e (saved).
        if len(stem) >= 2 and stem[-1] == stem[-2] and stem[-1] not in _LETTER_VOWELS + "y":
            base = stem[:-1]
            # One vowel letter before the consonant (scan, emit; not ear in earring).
            if re.search(r"(?:^|[^aeiou])[aeiou][^aeiou]$", base):
                out.append((base, ending, DOUBLED))
        if not _one_syllable_cvc(stem):
            out.append((stem, ending, PLAIN))
        out.append((stem + "e", ending, PLAIN))

    if word.endswith("ments"):
        out.append((word[:-5], "ments", PLAIN))
    elif word.endswith("ment"):
        out.append((word[:-4], "ment", PLAIN))
    if word.endswith("ing"):
        vowel_ending(word[:-3], "ing")
    if re.search(r"[^aeiou]ied$", word):
        out.append((word[:-3] + "y", "ed", Y))
    elif word.endswith("ed"):
        vowel_ending(word[:-2], "ed")
    if word.endswith("ers"):
        vowel_ending(word[:-3], "ers")
    elif word.endswith("er"):
        vowel_ending(word[:-2], "er")
    if re.search(r"[^aeiou]ies$", word):
        out.append((word[:-3] + "y", "s", Y))
        out.append((word[:-1], "s", PLAIN))  # underlies
    elif word.endswith("s") and not word.endswith("ss"):
        if re.search(r"(?:s|x|z|sh|ch|[^aeiou]o)es$", word):
            out.append((word[:-2], "s", PLAIN))  # boxes, potatoes
        # A consonant + y takes -ies (companies), not -s.
        if not re.search(r"[^aeiou]ys$", word):
            out.append((word[:-1], "s", PLAIN))
    if word.endswith("ically"):
        out.append((word[:-4], "ly", IC))
    if re.search(r"[^aeiou]ily$", word):
        out.append((word[:-3] + "y", "ly", Y))
    elif word.endswith("ly"):
        out.append((word[:-2], "ly", PLAIN))
        if re.search(r"[^aeiou]ly$", word):
            out.append((word[:-2] + "le", "ly", LE))
    out = [c for c in out if c[0] and c[0] != word]
    return sorted(out, key=lambda c: -len(c[0]))


def derive(word: str, dictionary: dict[str, str], bases, rules) -> tuple[str, str, str] | None:
    """(base, ending, reading) of a lowercase word as a word of the dictionary plus a
    regular ending, or None. bases are the words that may take an ending; rules(word)
    reads a word without the dictionary.

    A split is used only if the rules read the word as they read the base plus the same
    ending, so that a word that only looks like base + ending keeps the rules' reading:
    early is not ear + ly, government not govern + ment (ガバメント). The check depends
    on the model: listener, which the model read as a word of its own, is a row of the
    dictionary since the model read it as listen + er (リッスナー)."""
    whole = None
    for base, ending, change in candidates(word):
        if base not in bases or base not in dictionary:
            continue
        kana = attach(base, dictionary[base], ending, change)
        if kana is None:
            continue
        if whole is None:
            whole = rules(word)
        if attach(base, rules(base), ending, change) == whole:
            return base, ending, kana
    return None


def _r_spelled(base: str) -> bool:
    """Whether the base ends in an r that the reading gives as ー or ア (refactor, desire)."""
    return re.search(r"r(?:e|r)?$", base) is not None


def _syllables(base: str) -> int:
    return len(re.findall(r"[aeiouy]+", base.removesuffix("e")))


def _split(base: str, phones: list[str]) -> tuple[list[str], str]:
    """(the phones before the last sound, the last sound): a consonant whose epenthetic
    vowel ends the reading while the spelling ends in a consonant (+ a silent e or ue:
    save, tongue), "N" for ン, or the last phone (a vowel or ":")."""
    if (len(phones) >= 2 and phones[-2] in ph.CONSONANTS
            and phones[-1] == ph.EPENTHETIC.get(phones[-2], "u")
            and re.search(r"(?:[^aeiouy]e?|[gq]ue)$", base)):
        return phones[:-2], phones[-2]
    if phones and phones[-1] == "N":
        return phones[:-1], "N"
    return phones, phones[-1] if phones else ""


def attach(base: str, kana: str, ending: str, change: str = PLAIN) -> str | None:
    """The reading of base + ending from the reading of the base (kana), or None if the
    ending has no kana after this reading (an -er after a vowel: radio + er)."""
    if ending not in ENDINGS:
        raise ValueError(f"unknown ending {ending!r}")
    phones = ph.decompose(kana)
    if not phones:
        return None
    out = _join(base, phones, ending, change)
    return ph.compose(out) if out is not None else None


def _join(base: str, p: list[str], ending: str, change: str) -> list[str] | None:
    core, last = _split(base, p)
    # ッ before a final ト or ド drops before a vowel ending when the spelling does not
    # double the consonant (edit -> editing エディティング, as in limited リミテッド and
    # marketing マーケティング); a doubled one keeps it (emit -> emitted エミッテッド).
    if (ending in _VOWEL_ENDINGS and change != DOUBLED and last in ("t", "d")
            and core[-1:] == ["Q"] and _syllables(base) > 1):
        core = core[:-1]
    r_final = _r_spelled(base) and last in (":", "a")
    if ending == "s":
        if base.endswith("th"):
            return p + ["s", "u"]                       # bandwidths バンドウィズス
        if p[-2:] == ["ts", "u"]:
            return p                                    # contents コンテンツ
        if last == "t":
            return core + ["ts", "u"]                   # wants ウォンツ
        if last == "d":
            return core + ["z", "u"]                    # responds レスポンズ
        if last in ("s", "sh", "z"):
            return core + [last, "i", "z", "u"]         # responses レスポンシズ
        if last in ("k", "p", "f"):
            return p + ["s", "u"]                       # develops デベロップス
        if last == "N" and base.endswith("nt"):
            return p + ["ts", "u"]                      # restaurants レストランツ
        if r_final and last == "a":
            return p + [":", "z", "u"]                  # desires デザイアーズ
        return p + ["z", "u"]
    if ending == "ed":
        if last in ("t", "d"):
            return core + [last, "e", "Q", "d", "o"]    # existed イグジステッド
        if last in ("k", "p", "f", "s", "sh", "ch"):
            return p + ["t", "o"]                       # developed デベロップト
        if r_final and last == "a":
            return p + [":", "d", "o"]                  # desired デザイアード
        return p + ["d", "o"]
    if ending == "ing":
        if last in ph.CONSONANTS:
            return core + [last, "i", "N", "g", "u"]    # existing イグジスティング
        if last == "N":
            if base.endswith(("n", "ne")):
                return core + ["n", "i", "N", "g", "u"]  # ruining ルイニング
            return p + ["i", "N", "g", "u"]
        if r_final:
            return (p[:-1] if last == ":" else p) + ["r", "i", "N", "g", "u"]  # wiring ワイヤリング
        if last == "i" and re.search(r"[aeo]y$", base):
            return p + ["N", "g", "u"]                  # destroying デストロイング
        return p + ["i", "N", "g", "u"]                 # retrying リトライイング
    if ending in ("er", "ers"):
        plural = ["z", "u"] if ending == "ers" else []
        if last in ph.CONSONANTS:
            return core + [last, "a", ":"] + plural     # developer デベロッパー
        if last == "N" and base.endswith(("n", "ne")):
            return core + ["n", "a", ":"] + plural      # scanner スキャナー
        if last == "i" and re.search(r"[aeo]y$", base):
            return p + ["y", "a", ":"] + plural         # destroyer デストロイヤー
        return None
    if ending == "ment":
        return p + ["m", "e", "N", "t", "o"]
    if ending == "ments":
        return p + ["m", "e", "N", "ts", "u"]
    # ly
    if change == IC:
        if last != "k":
            return None
        return (core[:-1] if core[-1:] == ["Q"] else core) + ["k", "a", "r", "i", ":"]  # basically ベーシカリー
    if change == Y:
        return (p[:-1] if p[-1] == ":" else p) + ["r", "i", ":"]  # busily ビジリー
    if last == "r" and base.endswith(("l", "le")):
        return core + ["r", "i", ":"]                   # virtually バーチャリー, comfortably
    return p + ["r", "i", ":"]

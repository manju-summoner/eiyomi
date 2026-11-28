"""eiyomi: katakana readings of English words from their spelling.

Dependency-free. The spelling is mapped directly to Japanese sound units
(see phones.py) with a graphone n-gram model trained on the words of
kanalizer-dataset with rewritten readings (joint.py; see NOTICE), hand-written rules that override it where a loanword
spelling is established, and a small dictionary of exceptions.

    >>> to_katakana("station")
    'ステーション'
    >>> [spell_letters(p) if is_acronym(p) else to_katakana(p) for p in split_words("HTMLParser")]
    ['エイチティーエムエル', 'パーサー']

Splitting words and judging acronyms are separate from conversion, so the
caller decides what to spell out letter by letter. read_word does both, and
also spells an acronym before an apostrophe ending (AI's -> エーアイズ), which
is_acronym alone does not judge.

    >>> read_word("It's")
    'イッツ'
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import phones as ph
from . import suffixes
from .engine import (MODES, Engine, Table, default_joint_path, default_table_path, load_bases,
                     load_capitals, load_exceptions, load_whole)
from .joint import JointModel

__all__ = ["to_katakana", "split_words", "is_acronym", "spell_letters", "read_word", "read_ordinal",
           "is_title", "TITLES", "MODES"]

# A word: letters, with apostrophes inside (it's, don't, Anthropic's). ’ is read as '.
_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*")
# Endings after an apostrophe that are read on their own (see _attach).
_ENDINGS = ("s", "ll", "re", "ve", "d", "m", "t")
# Words that take 's as a contraction of is or has (it's), for words in capitals (IT'S).
_S_WORDS = frozenset(
    "it what that let there here where how when why who he she one this everyone everybody "
    "everything someone somebody something nobody nothing anyone anybody anything".split())

LETTER_NAMES = {
    "a": "エー", "b": "ビー", "c": "シー", "d": "ディー", "e": "イー", "f": "エフ",
    "g": "ジー", "h": "エイチ", "i": "アイ", "j": "ジェー", "k": "ケー", "l": "エル",
    "m": "エム", "n": "エヌ", "o": "オー", "p": "ピー", "q": "キュー", "r": "アール",
    "s": "エス", "t": "ティー", "u": "ユー", "v": "ブイ", "w": "ダブリュー", "x": "エックス",
    "y": "ワイ", "z": "ゼット",
}

# Titles and common abbreviations that read_word reads as words, with or without a period
# (Mr., Dr), only as a whole word (not in MsBuild or timeoutMs). Titles are read only with
# a capital and the rest in lowercase (ms in "10 ms" is milliseconds, MRs merge requests);
# vs, etc and ver (Ver.2.0, ver.1.2) also in lowercase. In capitals throughout, they are
# acronyms (MS, DR, VS, ETC, VER).
TITLES = {
    "mr": "ミスター", "mrs": "ミセス", "ms": "ミズ", "dr": "ドクター", "prof": "プロフェッサー",
    "jr": "ジュニア", "sr": "シニア", "st": "セント", "vs": "バーサス", "etc": "エトセトラ",
    "ver": "バージョン",
}
_ANY_CASE = frozenset({"vs", "etc", "ver"})

# An ordinal in ASCII digits (1st, 22nd, 103rd, 1,000th); the suffix need not agree with
# the number.
_ORDINAL = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(st|nd|rd|th)", re.IGNORECASE | re.ASCII)
_ONES = ["", "ワン", "ツー", "スリー", "フォー", "ファイブ", "シックス", "セブン", "エイト", "ナイン"]
_TEENS = ["テン", "イレブン", "トゥエルブ", "サーティーン", "フォーティーン", "フィフティーン",
          "シックスティーン", "セブンティーン", "エイティーン", "ナインティーン"]
_TENS = ["", "", "トゥエンティー", "サーティー", "フォーティー", "フィフティー", "シックスティー",
         "セブンティー", "エイティー", "ナインティー"]
_SCALES = [(10 ** 9, "ビリオン"), (10 ** 6, "ミリオン"), (1000, "サウザンド")]
# The ordinal of the last number word; teens and tens add ス (サーティーンス, トゥエンティース).
_ORDINAL_OF = {
    "ゼロ": "ゼロス", "ワン": "ファースト", "ツー": "セカンド", "スリー": "サード", "フォー": "フォース",
    "ファイブ": "フィフス", "シックス": "シックスス", "セブン": "セブンス", "エイト": "エイス",
    "ナイン": "ナインス", "テン": "テンス", "イレブン": "イレブンス", "トゥエルブ": "トゥエルフス",
    "ハンドレッド": "ハンドレッドス", "サウザンド": "サウザンドス", "ミリオン": "ミリオンス", "ビリオン": "ビリオンス",
}


def _below_thousand(n: int) -> list[str]:
    words = []
    if n >= 100:
        words += [_ONES[n // 100], "ハンドレッド"]
        n %= 100
    if 10 <= n < 20:
        words.append(_TEENS[n - 10])
    else:
        if n >= 20:
            words.append(_TENS[n // 10])
        if n % 10:
            words.append(_ONES[n % 10])
    return words


def _number_words(n: int) -> list[str]:
    """The English number words of n in katakana, in the American way (101: one hundred one)."""
    if n == 0:
        return ["ゼロ"]
    words = []
    for scale, name in _SCALES:
        if n >= scale:
            words += _number_words(n // scale) + [name]
            n %= scale
    return words + _below_thousand(n)


def read_ordinal(token: str) -> str | None:
    """The reading of an ordinal in digits (21st -> トゥエンティーファースト), or None if the
    token is not one. Numbers of a trillion and up are read digit by digit, then the
    ordinal of the last digit. Raises ValueError for a token that is not a str."""
    if not isinstance(token, str):
        raise ValueError(f"expected a str, got {token!r}")
    m = _ORDINAL.fullmatch(token)
    if m is None:
        return None
    digits = m.group(1).replace(",", "")
    if len(digits.lstrip("0")) <= 12:
        words = _number_words(int(digits.lstrip("0") or "0"))
    else:
        words = [_ONES[int(d)] or "ゼロ" for d in digits]
    last = words[-1]
    ordinal = _ORDINAL_OF.get(last) or last + "ス"  # サーティーン -> サーティーンス, トゥエンティー -> トゥエンティース
    return "".join(words[:-1]) + ordinal


def _title(word: str) -> str | None:
    """The reading of a title or abbreviation in TITLES (Mr, Mr., etc), or None."""
    bare = word[:-1] if word.endswith(".") else word
    lower = bare.lower()
    # Mr or vs, Vs; not mr, MR, MRs (merge requests) or vS.
    if bare != bare.capitalize() and not (lower in _ANY_CASE and bare == lower):
        return None
    return TITLES.get(lower)


def is_title(word: str) -> bool:
    """Whether read_word reads the word as a title or abbreviation in TITLES (Mr, Mr., etc;
    not mr, MR or MRs). Raises ValueError for a word that is not a str."""
    if not isinstance(word, str):
        raise ValueError(f"expected a str, got {word!r}")
    return _TITLE_TOKEN.fullmatch(word) is not None and _title(word) is not None


@lru_cache(maxsize=1)
def _table() -> Table | None:
    path = default_table_path()
    return Table.load(path) if path.exists() else None


@lru_cache(maxsize=1)
def _joint() -> JointModel | None:
    path = default_joint_path()
    return JointModel.load(path) if path.exists() else None


@lru_cache(maxsize=None)
def _engine(mode: str) -> tuple[Engine, str]:
    """The engine for a mode, loading only the data it uses, and the mode it runs in:
    joint falls back to hybrid without joint.tsv, table and hybrid to hand without table.tsv.
    (to_katakana with the dictionary also loads the joint engine in every mode when a word
    may be a dictionary word plus a regular ending: see _derived.)"""
    joint = _joint() if mode == "joint" else None
    if mode == "joint" and joint is None:
        mode = "hybrid"
    table = _table() if mode in ("table", "hybrid") else None
    if mode in ("table", "hybrid") and table is None:
        mode = "hand"
    return Engine(table=table, joint=joint), mode


@lru_cache(maxsize=1)
def _exceptions() -> dict[str, str]:
    return load_exceptions()


@lru_cache(maxsize=1)
def _bases() -> frozenset[str]:
    return load_bases()


@lru_cache(maxsize=1)
def _whole() -> frozenset[str]:
    return load_whole()


@lru_cache(maxsize=1)
def _capitals() -> frozenset[str]:
    return load_capitals()


def _capitals_word(word: str, exceptions: bool = True) -> bool:
    """Whether a word in capitals throughout (two letters or more) is read from the
    dictionary, not letter by letter: its row is flagged "capitals" (JSON; not IT)."""
    return exceptions and len(word) >= 2 and word.isupper() and word.lower() in _capitals()


def _derived(lower: str) -> tuple[str, str, str] | None:
    """(base, ending, reading) of a lowercase word that is not in the dictionary but is a
    dictionary word plus a regular ending (responds = respond + s: レスポンズ), or None
    (see suffixes.derive).

    Whether the split is real is judged with the joint rules in every mode (falling back
    as _engine does without joint.tsv), as the reading comes from the dictionary: the
    other modes misread both the word and the base too often to tell (be + ed as bed)."""
    if "'" in lower or lower in _exceptions():
        return None
    return suffixes.derive(lower, _exceptions(), _bases(), lambda w: _rules_reading(w, "joint"))


@lru_cache(maxsize=10_000)
def _rules_reading(lower: str, mode: str) -> str:
    """The reading of a lowercase word of letters without the dictionary. Cached, since
    _derived reads a word and its base before to_katakana falls back to the word."""
    engine, mode = _engine(mode)
    kana = ph.compose(engine.phones(lower, mode))
    return kana or spell_letters(lower)


def _check(word: str) -> str:
    """The word with ’ as ', or ValueError if it is not a word (see _WORD)."""
    if isinstance(word, str):
        word = word.replace("’", "'")
    if not isinstance(word, str) or not _WORD.fullmatch(word):
        raise ValueError(f"expected a word of letters A-Z (with ' inside), got {word!r}")
    return word


def to_katakana(word: str, *, mode: str = "joint", exceptions: bool = True) -> str:
    """Katakana reading of a word of letters A-Z (case is ignored).

    The word may have apostrophes inside (it's, don't, Anthropic's): a word that is
    not in the dictionary is read as the part before the last apostrophe plus the
    ending after it ('s, 'll, 're, 've, 'd, 'm, n't); other apostrophes are ignored.
    A word that is not in the dictionary but is a dictionary word plus a regular ending
    (responds, persuading, scanned) is read as that word plus the ending (see _derived).

    Always returns a non-empty string; raises ValueError only for a word that
    is not of that form or for an unknown mode. mode is "joint" (default),
    "hybrid", "table" or "hand" (see engine.py); exceptions=False skips the dictionary of exceptions.
    """
    lower = _check(word).lower()
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    if exceptions:
        hit = _exceptions().get(lower)
        if hit is not None:
            return hit
    if "'" in lower:
        base, ending = _split_ending(lower)
        if ending is None:
            return to_katakana(lower.replace("'", ""), mode=mode, exceptions=exceptions)
        if ending == "t":
            # n't: the n belongs to the ending (isn't = is + n't). An apostrophe left at the
            # end of the rest (x'n't) is not part of a word.
            return to_katakana(base[:-1].rstrip("'"), mode=mode, exceptions=exceptions) + "ント"
        return _attach(to_katakana(base, mode=mode, exceptions=exceptions), base, ending)
    if exceptions:
        derived = _derived(lower)
        if derived is not None:
            return derived[2]
    return _rules_reading(lower, mode)


def _split_ending(word: str) -> tuple[str, str | None]:
    """(the part before the last apostrophe, the ending after it), with ending None when
    it is not one of _ENDINGS (rock'n'roll). The part before may have apostrophes too
    (O'Brien's)."""
    base, _, ending = word.rpartition("'")
    ending = ending.lower()
    if ending not in _ENDINGS:
        return base, None
    # Endings one after another (wouldn't've, wouldn'tn't) are not taken apart.
    rest = base[:-1] if ending == "t" else base
    if "'" in rest and rest.rpartition("'")[2].lower() in _ENDINGS:
        return base, None
    if ending == "t" and not (len(base.replace("'", "")) >= 2 and base[-1] in "nN"):
        return base, None
    return base, ending


def _attach(kana: str, base: str, ending: str, *, spelled: bool = False) -> str:
    """The reading of base + 'ending from the reading of base (kana). With spelled, base
    was read letter by letter, so 's follows the sound of the last letter's name."""
    if ending == "s":
        if kana.endswith("ト") and not spelled:
            return kana[:-1] + "ツ"  # it's, that's (not Z's: ゼットズ)
        if kana.endswith("ド"):
            return kana[:-1] + "ズ"  # Ted's
        if kana.endswith(("ク", "プ", "フ")):
            return kana + "ス"       # Anthropic's, tech's (ch read as k)
        if not spelled and base.lower().endswith(("s", "x", "z", "sh", "ch", "ce", "se", "ge", "ze")):
            return kana + "イズ"     # boss's, judge's
        if spelled and kana.endswith(("ス", "チ")):
            return kana + "イズ"     # AWS's, SSH's
        if not spelled and kana.endswith("ツ"):
            return kana              # content's (コンテンツ already ends in the s sound)
        return kana + "ズ"           # John's, he's, GE's
    return kana + {"ll": "ル", "re": "ア", "ve": "ブ", "d": "ド", "m": "ム"}[ending]


def spell_letters(word: str) -> str:
    """Read a word letter by letter (HTML -> エイチティーエムエル); apostrophes are skipped."""
    return "".join(LETTER_NAMES[ch] for ch in _check(word).lower() if ch != "'")


# Each part keeps the apostrophe endings that follow it (OpenAI's -> Open, AI's). An ending
# is lowercase letters (with one capital before them, O'Brien) or capitals not followed by
# a lowercase letter (DON'T), so a capital after it starts a new part (John'sAPI).
# The plural of an acronym is one part (GPUs, GPUsList -> GPUs, List; see _PLURAL), except
# that Is and As after an acronym are words before another part (HTTPIsEnabled, URLAsString
# -> HTTP, Is, Enabled), and plurals only at the end (APIs, IDs).
_PARTS = re.compile(r"(?:[A-Z]+(?:[B-HJ-Z]s(?![a-z])|[AI]s(?![A-Za-z]))|[A-Z]+[SXZ]es(?![a-z])"
                    r"|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+)(?:'(?:[A-Z]?[a-z]+|[A-Z]+(?![a-z])))*")
# The plural of an acronym: two capitals or more and s (GPUs, IDEs), or es after S, X or Z
# (OSes). After one capital it is a word (As, Is, Us), and before a lowercase letter the
# s is not a plural (PDFsearch is split as other words are).
_PLURAL = re.compile(r"([A-Z]{2,})s|([A-Z]+[SXZ])es")


def split_words(word: str) -> list[str]:
    """Split camel case: OpenAI -> [Open, AI], HTMLParser -> [HTML, Parser], iPhone -> [i, Phone].

    The plural of an acronym is one part (GPUs, GPUsList -> [GPUs, List]). A word of
    several parts that is a software name or technical term of the dictionary of
    exceptions, also before an apostrophe ending, is kept whole (IoT, IoT's, GitLab), so
    read_word reads it from the dictionary; other words of it are several words in camel
    case (NoBody: No, Body). A word in capitals throughout is one part already, so IT and
    US stay acronyms."""
    return _split_words(word)


def _split_words(word: str, exceptions: bool = True) -> list[str]:
    """split_words; with exceptions=False, a word in the dictionary is split as any other."""
    word = _check(word)
    parts = _PARTS.findall(word)
    if exceptions and len(parts) > 1 and _whole_in_dictionary(word):
        return [word]
    return parts


def _whole_in_dictionary(word: str) -> bool:
    """Whether the word, or the part before its apostrophe ending (IoT's: iot), is a row of
    the dictionary of exceptions that is read as a whole in camel case (see load_whole)."""
    lower = word.lower().replace("’", "'")
    keys = [lower]
    if "'" in lower:
        base, ending = _split_ending(lower)
        keys.append(lower.replace("'", "") if ending is None else base[:-1] if ending == "t" else base)
    return any(key in _whole() for key in keys)


def is_acronym(word: str) -> bool:
    """Whether to read the word letter by letter: one letter, all capitals, or no vowel letter.
    A word with an apostrophe is not (DON'T); read_word judges the part before it. Nor is
    a in lowercase, which as a word is the article (ア), not the letter (エー); a capital
    A is the letter (Q&A, Plan A), and read_word still spells an a that is one part of a
    camel-case word (aPlus). read_word reads a word in capitals throughout that the
    dictionary flags "capitals" as a word all the same (JSON ジェイソン)."""
    word = _check(word)
    if "'" in word or word == "a":
        return False
    if len(word) == 1 or (word.isupper() and len(word) >= 2):
        return True
    return not re.search(r"[aeiouyAEIOUY]", word)


def _spelled_base(part: str, exceptions: bool = True) -> str | None:
    """The base read_word spells letter by letter in a part with an apostrophe ending
    (AI's -> AI), or None. A word in the dictionary is not spelled.

    In a word in capitals throughout, the base is spelled as the bare word is (NASA'S,
    BBC'S), except before an ending that follows only words ('ll, 're, 've, 'd, 'm:
    WE'VE) and before 's after a word that takes it as a contraction or a dictionary
    word (IT'S, HE'S), also one with a regular ending (DEVELOPER'S: develop + er)."""
    part = _check(part)
    if "'" not in part or (exceptions and _exceptions().get(part.lower()) is not None):
        return None
    base, ending = _split_ending(part)
    # a before an ending is the letter (a's), not the article is_acronym reads a as.
    if ending is None or ending == "t" or "'" in base or not (is_acronym(base) or base == "a"):
        return None
    if _capitals_word(base, exceptions):
        return None  # JSON's: ジェイソンズ
    if len(base) >= 2 and part.isupper():
        lower = base.lower()
        if ending != "s" or lower in _S_WORDS or (exceptions and (
                _exceptions().get(lower) is not None or _derived(lower) is not None)):
            return None
    return base


def _plural_base(part: str, exceptions: bool = True) -> str | None:
    """The acronym in a part that is its plural (GPU of GPUs, OS of OSes; see _PLURAL),
    or None. read_word spells it, or reads it from the dictionary if it is a word
    flagged "capitals" (CUDAs: クーダズ), and reads the s as in GPU's. A part that is a
    word of the dictionary itself is neither."""
    m = _PLURAL.fullmatch(_check(part))
    if m is None or (exceptions and _exceptions().get(part.lower()) is not None):
        return None
    return m.group(1) or m.group(2)


# Where a part of split_words is in its word: the whole word, the first of several parts,
# or a later one.
ALONE, FIRST, LATER = "alone", "first", "later"


def _letter_a(part: str, pos: str) -> bool:
    """Whether a part is the letter a, not the article: a lowercase a as one of several
    parts of a camel-case word (aPlus). A capital A is always the letter (is_acronym)."""
    return pos != ALONE and part == "a"


def _title_part(part: str, pos: str) -> str | None:
    """The reading of a part that is a title or abbreviation, also with an apostrophe
    ending (Dr's), or None. Only a whole word is one: in a camel-case word the capital
    only marks the part (MsBuild, StDev, timeoutMs, vsCode)."""
    part = _check(part)
    if pos != ALONE:
        return None
    title = _title(part)
    if title is not None or "'" not in part:
        return title
    base, ending = _split_ending(part)
    if ending is None or ending == "t" or "'" in base or _title(base) is None:
        return None
    return _attach(_title(base), base, ending)


def _read_part(part: str, mode: str = "joint", exceptions: bool = True, pos: str = ALONE) -> str:
    """One part of split_words: a title in TITLES as a whole word (Mr, Dr's), spelled if it is an
    acronym (AI's: the part before the apostrophe; GPUs: the acronym and s, see
    _plural_base), converted otherwise. pos is where the part is in its word (ALONE,
    FIRST or LATER; see _letter_a and _title_part)."""
    title = _title_part(part, pos)
    if title is not None:
        return title
    if _letter_a(part, pos):
        return spell_letters(part)
    base = _spelled_base(part, exceptions)
    if base is not None:
        return _attach(spell_letters(base), base, _split_ending(_check(part))[1], spelled=True)
    base = _plural_base(part, exceptions)
    if base is not None:
        if _capitals_word(base, exceptions):
            return _attach(to_katakana(base, mode=mode, exceptions=exceptions), base, "s")
        return _attach(spell_letters(base), base, "s", spelled=True)
    if is_acronym(part) and not _capitals_word(part, exceptions):
        return spell_letters(part)
    return to_katakana(part, mode=mode, exceptions=exceptions)


_TITLE_TOKEN = re.compile(r"[A-Za-z]+\.?")


def part_positions(parts: list[str]) -> list[str]:
    """ALONE, FIRST or LATER for each part of split_words."""
    if len(parts) == 1:
        return [ALONE]
    return [FIRST] + [LATER] * (len(parts) - 1)


def read_word(word: str) -> str:
    """Split camel case, spell acronyms and convert the other parts.

    Also takes an ordinal in digits (1st, 22nd, 1,000th: see read_ordinal) and a title or
    abbreviation in TITLES, with or without a period (Mr., etc); a period after any other
    word is not accepted (ValueError), as in to_katakana."""
    if isinstance(word, str):
        ordinal = read_ordinal(word)
        if ordinal is not None:
            return ordinal
        if _TITLE_TOKEN.fullmatch(word) and _title(word) is not None:
            return _title(word)
    parts = split_words(word)
    return "".join(_read_part(p, pos=q) for p, q in zip(parts, part_positions(parts)))

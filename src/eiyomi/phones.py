"""Japanese sound units ("phones") and their conversion to and from katakana.

The rules of eiyomi map spelling to a sequence of phones, and compose() turns
the sequence into katakana. The phones are Japanese units, not English
phonemes: the rules decide which Japanese vowel to write.

Phones (written space-separated in the rule files):
- vowels: a i u e o
- ":" long vowel (ー), "N" moraic nasal (ン), "Q" geminate (ッ)
- consonants: k g s z t d n h b p m y r w f v sh j ch ts
A consonant followed by "y" and a vowel is palatalized (k y a → キャ).
A consonant without a following vowel gets an epenthetic vowel
(t, d → o; ch, j → i; others → u), as in loanword spelling.
"""
from __future__ import annotations

VOWELS = ("a", "i", "u", "e", "o")
SPECIALS = (":", "N", "Q")
CONSONANTS = ("k", "g", "s", "z", "t", "d", "n", "h", "b", "p", "m", "y", "r", "w", "f", "v",
              "sh", "j", "ch", "ts")
PHONES = frozenset(VOWELS + SPECIALS + CONSONANTS)

# (consonant, vowel) -> katakana; "" is no consonant.
_ROWS = {
    "": "アイウエオ",
    "k": "カキクケコ", "g": "ガギグゲゴ", "n": "ナニヌネノ", "h": "ハヒフヘホ",
    "b": "バビブベボ", "p": "パピプペポ", "m": "マミムメモ", "r": "ラリルレロ",
}
_SPECIAL_ROWS = {
    "s": ("サ", "シ", "ス", "セ", "ソ"),
    "z": ("ザ", "ジ", "ズ", "ゼ", "ゾ"),
    "t": ("タ", "ティ", "トゥ", "テ", "ト"),
    "d": ("ダ", "ディ", "ドゥ", "デ", "ド"),
    "y": ("ヤ", "イ", "ユ", "イェ", "ヨ"),
    "w": ("ワ", "ウィ", "ウ", "ウェ", "ウォ"),
    "f": ("ファ", "フィ", "フ", "フェ", "フォ"),
    "v": ("ヴァ", "ヴィ", "ヴ", "ヴェ", "ヴォ"),
    "sh": ("シャ", "シ", "シュ", "シェ", "ショ"),
    "j": ("ジャ", "ジ", "ジュ", "ジェ", "ジョ"),
    "ch": ("チャ", "チ", "チュ", "チェ", "チョ"),
    "ts": ("ツァ", "ツィ", "ツ", "ツェ", "ツォ"),
}
CV: dict[tuple[str, str], str] = {}
for _c, _row in _ROWS.items():
    for _v, _kana in zip(VOWELS, _row):
        CV[(_c, _v)] = _kana
for _c, _row in _SPECIAL_ROWS.items():
    for _v, _kana in zip(VOWELS, _row):
        CV[(_c, _v)] = _kana

_SMALL_Y = {"a": "ャ", "u": "ュ", "o": "ョ"}
_SMALL_V = {"a": "ァ", "i": "ィ", "u": "ゥ", "e": "ェ", "o": "ォ"}
# Consonants whose i-column kana takes a small ャュョ (キャ, シャ is already in CV).
_PALATAL_I = {"k": "キ", "g": "ギ", "n": "ニ", "h": "ヒ", "b": "ビ", "p": "ピ", "m": "ミ",
              "r": "リ", "d": "デ", "f": "フ", "v": "ヴ"}

EPENTHETIC = {"t": "o", "d": "o", "ch": "i", "j": "i"}  # others: u


def palatal(consonant: str, vowel: str) -> str:
    """Katakana for consonant + y + vowel (キャ, テュ, シャ...)."""
    if consonant in ("sh", "ch", "j"):
        return CV[(consonant, vowel)]
    if consonant == "s":
        return CV[("sh", vowel)]
    if consonant == "z":
        return CV[("j", vowel)]
    if consonant in ("y", "w", ""):
        return CV[("y", vowel)]
    if vowel == "i":
        return CV[(consonant, "i")]
    if consonant in ("ts", "t"):
        return CV[("ch", vowel)]  # t y u: チュ as in チューブ
    if consonant not in _PALATAL_I:
        return CV[(consonant, "i")] + CV[("y", vowel)]
    base = _PALATAL_I[consonant]
    if vowel == "e":
        return base + "ェ"
    return base + _SMALL_Y[vowel]


def tokens(text: str) -> list[str]:
    """Split a space-separated phone string into phones (unknown phones raise ValueError)."""
    result = text.split()
    for phone in result:
        if phone not in PHONES:
            raise ValueError(f"unknown phone {phone!r} in {text!r}")
    return result


def compose(phones: list[str], *, v_as_b: bool = True) -> str:
    """Turn phones into katakana. Never raises for a list of valid phones.

    v_as_b writes v as the b row (ビデオ rather than ヴィデオ), the common
    spelling of established loanwords.
    """
    if v_as_b:
        phones = ["b" if p == "v" else p for p in phones]
    out: list[str] = []
    i = 0
    n = len(phones)

    def last_is_mora_vowel() -> bool:
        return bool(out) and out[-1] not in ("ッ", "ン", "ー")

    while i < n:
        p = phones[i]
        nxt = phones[i + 1] if i + 1 < n else None
        if p in VOWELS:
            out.append(CV[("", p)])
            i += 1
        elif p == ":":
            if last_is_mora_vowel():
                out.append("ー")
            i += 1
        elif p == "N":
            out.append("ン")
            i += 1
        elif p == "Q":
            # Only before a consonant other than n, m, y, w, r and after a vowel.
            if (nxt is not None and nxt in CONSONANTS and nxt not in ("n", "m", "y", "w", "r")
                    and last_is_mora_vowel()):
                out.append("ッ")
            i += 1
        else:  # consonant
            if p == "y" and nxt in VOWELS:
                out.append(CV[("y", nxt)])
                i += 2
            elif nxt in VOWELS:
                out.append(CV[(p, nxt)])
                i += 2
            elif nxt == "y" and i + 2 < n and phones[i + 2] in VOWELS and p not in ("y", "w"):
                out.append(palatal(p, phones[i + 2]))
                i += 3
            elif (p in ("k", "g") and nxt == "w" and i + 2 < n
                  and phones[i + 2] in ("a", "i", "e", "o")):
                out.append(CV[(p, "u")] + _SMALL_V[phones[i + 2]])  # クォ, グァ
                i += 3
            elif p == "y":
                out.append("イ")
                i += 1
            elif p == "w":
                out.append("ウ")
                i += 1
            elif p == "n":
                out.append("ン")
                i += 1
            else:
                out.append(CV[(p, EPENTHETIC.get(p, "u"))])
                i += 1
    return "".join(out)


# Katakana -> phones, for aligning the dataset. Built from the tables above.
_KANA_PHONES: dict[str, tuple[str, ...]] = {}


def _add(kana: str, phones: tuple[str, ...]) -> None:
    _KANA_PHONES.setdefault(kana, phones)


def _build_reverse() -> None:
    # Preferred readings first (setdefault keeps the first).
    for c in ("sh", "j", "ch", "ts", "f", "v", "w", "t", "d"):
        for v in VOWELS:
            _add(CV[(c, v)], (c, v) if c else (v,))
    for (c, v), kana in CV.items():
        _add(kana, (c, v) if c else (v,))
    for c in list(_PALATAL_I) + ["sh", "j", "ch"]:
        for v in ("a", "u", "o", "e"):
            _add(palatal(c, v), (c, "y", v) if c not in ("sh", "j", "ch") else (c, v))
    extra = {
        "ヂ": ("j", "i"), "ヅ": ("z", "u"), "ヲ": ("o",), "ヮ": ("w", "a"),
        "スィ": ("s", "i"), "ズィ": ("z", "i"), "ホゥ": ("h", "u"), "グァ": ("g", "w", "a"),
        "クァ": ("k", "w", "a"), "クィ": ("k", "w", "i"), "クェ": ("k", "w", "e"),
        "クォ": ("k", "w", "o"), "グィ": ("g", "w", "i"), "グェ": ("g", "w", "e"),
        "グォ": ("g", "w", "o"), "イェ": ("y", "e"), "ヴュ": ("v", "y", "u"),
        "テュ": ("t", "y", "u"), "テャ": ("t", "y", "a"), "テョ": ("t", "y", "o"),
    }
    for kana, phones in extra.items():
        _add(kana, phones)
    for v, small in _SMALL_V.items():
        _add(small, (v,))
    for v, small in _SMALL_Y.items():
        _add(small, ("y", v))
    _add("ッ", ("Q",))
    _add("ン", ("N",))
    _add("ー", (":",))


_build_reverse()
_MAX_KANA = max(len(k) for k in _KANA_PHONES)


def decompose(kana: str) -> list[str] | None:
    """Turn katakana into phones (longest match). None if a character is not covered."""
    phones: list[str] = []
    i = 0
    while i < len(kana):
        for size in range(min(_MAX_KANA, len(kana) - i), 0, -1):
            piece = kana[i:i + size]
            if piece in _KANA_PHONES:
                phones.extend(_KANA_PHONES[piece])
                i += size
                break
        else:
            return None
    return phones


_SMALL = set("ァィゥェォャュョヮ")


def moras(kana: str) -> list[str]:
    """Split katakana into moras (a small kana joins the previous one)."""
    result: list[str] = []
    for ch in kana:
        if ch in _SMALL and result and result[-1] not in ("ッ", "ン", "ー"):
            result[-1] += ch
        else:
            result.append(ch)
    return result

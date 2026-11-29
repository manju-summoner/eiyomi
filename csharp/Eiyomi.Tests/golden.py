"""Readings of the Python eiyomi (src/eiyomi) that the C# tests compare against.

    python csharp/Eiyomi.Tests/golden.py OUT.jsonl [--quick]

The first line is the hand rules ({"rules": [[chunk, out, left, right, override], ...]}),
then one line per input: the input ("w") and what each function returns for it. A
ValueError is written as "!error". --quick takes a sample of the words (for a fast run).
The words are the dataset, the evaluation lists, the string literals of
tests/test_eiyomi.py, forms of a sample of the dataset (capitals, camel case,
apostrophe endings, a period), random words, all words of up to three letters,
ordinals, titles and inputs that are not words.
"""
from __future__ import annotations

from itertools import product
from multiprocessing import Pool
from pathlib import Path
import json
import os
import random
import re
import string
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eiyomi  # noqa: E402
from eiyomi.hand_rules import RULES  # noqa: E402

ERROR = "!error"
_LETTERS = re.compile(r"[A-Za-z]+")


def _dataset() -> list[str]:
    with open(ROOT / "data" / "dataset_relabeled.jsonl", encoding="utf-8") as f:
        return [json.loads(line)["word"] for line in f if line.strip()]


def _eval_words() -> list[str]:
    words = []
    for path in sorted((ROOT / "data" / "eval").glob("*.tsv")):
        with open(path, encoding="utf-8") as f:
            next(f)
            words += [line.split("\t")[0] for line in f if line.strip()]
    return words


def _test_literals() -> list[str]:
    source = (ROOT / "tests" / "test_eiyomi.py").read_text(encoding="utf-8")
    return re.findall(r'"([^"\\\n]{1,60})"', source) + re.findall(r"'([^'\\\n]{1,60})'", source)


def _forms(sample: list[str]) -> list[str]:
    out = []
    for w in sample:
        out += [w.capitalize(), w.upper(), w + "'s", w.upper() + "'S", w + "n't", w + "'ll",
                w + "'d", w + "'re", w + "'ve", w + "'m", w + ".", w.capitalize() + "’s",
                w.upper() + "s", w.upper() + "es"]
    for a, b in zip(sample, sample[1:]):
        out += [a.capitalize() + b.capitalize(), a.upper() + b.capitalize(), a + b.upper(),
                a.upper() + "s" + b.capitalize(), a.capitalize() + "'s" + b.upper()]
    return out


def _random_words() -> list[str]:
    rng = random.Random(20261129)
    out = []
    for _ in range(3000):
        out.append("".join(rng.choice(string.ascii_letters) for _ in range(rng.randint(1, 30))))
    for _ in range(1500):
        parts = ["".join(rng.choice(string.ascii_letters) for _ in range(rng.randint(1, 6)))
                 for _ in range(rng.randint(2, 4))]
        out.append("'".join(parts))
    for _ in range(500):
        out.append("".join(rng.choice(string.ascii_lowercase + "'") for _ in range(rng.randint(1, 12))))
    return out


def _short_words() -> list[str]:
    out = []
    for size in (1, 2, 3):
        out += ["".join(p) for p in product(string.ascii_lowercase, repeat=size)]
    two = ["".join(p) for p in product(string.ascii_lowercase, repeat=2)]
    out += [w.upper() for w in two] + [w.capitalize() for w in two]
    out += list(string.ascii_uppercase)
    return out


def _ordinals() -> list[str]:
    out = [f"{n}{suffix}" for n in range(1200) for suffix in ("st", "nd", "rd", "th")]
    out += ["1ST", "2Nd", "3rD", "4TH", "1,000th", "12,345,678th", "1,00th", "0001st", "01st",
            "999999999999th", "1000000000000th", "0000000000001st", "123456789012345678901st",
            "1,000,000,000th", "1,000,000,000,000th", "100th", "101st", "111th", "1st.", "1st'",
            "1 st", "st", "１st", "1th", "11st"]
    return out


def _titles() -> list[str]:
    out = []
    for key in eiyomi.TITLES:
        for w in (key, key.capitalize(), key.upper(), key[0] + key[1:].upper()):
            out += [w, w + ".", w + "'s", w + "'S", w + "Build", "timeout" + w.capitalize()]
    return out


def _odd() -> list[str]:
    return ["a", "Z", "zzzzzzzz", "aeiouy", "qqqq", "xxxx", "hhhh", "wwww", "yyyy", "eeee",
            "bcdfghjklmnpqrstvwxz", "A" * 200, "q" * 200, "e" * 200,
            "".join(string.ascii_lowercase) * 4, "oe" * 1000, "iate" * 500, "w" * 3000,
            "", " ", "a b", "a\n", "\n", "1st\n", "a.", "'s", "a''b", "s'", "é", "Ａ", "123", "a-b",
            "Mr..", ".", "it’s", "IT’S", "rock'n'roll", "O'Brien's", "wouldn't've", "x'n't",
            "a'n't", "n't", "'t", "AI's", "a's", "A's", "aPlus", "OpenAI's", "HTMLParser", "iPhone",
            "GPUsList", "HTTPIsEnabled", "URLAsString", "PDFsearch", "OSes", "CUDAs", "JSON's",
            "NASA'S", "WE'VE", "IT'S", "DEVELOPER'S", "IoT's", "GitLab", "NoBody", "John'sAPI",
            # n't after n't (read in a loop in the C# version).
            "x'n't'n't", "isn't'n't", "don't'n't's", "Can'N'T'n't", "x" + "'n't" * 40,
            "scan'n't'n'd", "o'brien'n't'n't"]


def inputs(quick: bool) -> list[str]:
    dataset = _dataset()
    words = (dataset[::40] if quick else dataset) + _eval_words() + _test_literals()
    words += _forms(dataset[::400] if quick else dataset[::30])
    words += _random_words() + _ordinals() + _titles() + _odd()
    if not quick:
        words += _short_words()
    seen = set()
    return [w for w in words if not (w in seen or seen.add(w))]


def _call(f, *args, **kwargs):
    try:
        return f(*args, **kwargs)
    except ValueError:
        return ERROR


def row(w: str) -> str:
    out = {
        "w": w,
        "tk": _call(eiyomi.to_katakana, w),
        "tkn": _call(eiyomi.to_katakana, w, exceptions=False),
        "rw": _call(eiyomi.read_word, w),
        "sw": _call(eiyomi.split_words, w),
        "ia": _call(eiyomi.is_acronym, w),
        "it": _call(eiyomi.is_title, w),
        "ro": _call(eiyomi.read_ordinal, w),
        "sl": _call(eiyomi.spell_letters, w),
    }
    if _LETTERS.fullmatch(w):
        engine = eiyomi._engine()
        out["ph"] = " ".join(engine.phones(w.lower()))
        out["hp"] = " ".join(engine.hand_phones(w.lower()))
    return json.dumps(out, ensure_ascii=False)


def main() -> None:
    path = Path(sys.argv[1])
    quick = "--quick" in sys.argv[2:]
    words = inputs(quick)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        rules = [[r.chunk, r.out, r.left, r.right, r.override] for r in RULES]
        f.write(json.dumps({"rules": rules}, ensure_ascii=False) + "\n")
        with Pool(min(os.cpu_count() or 1, 16)) as pool:
            for line in pool.imap(row, words, chunksize=200):
                f.write(line + "\n")


if __name__ == "__main__":
    main()

"""What the Python trial page (src/eiyomi/ui.py) shows, for the JavaScript tests of the
demo page (js/test/trial.test.js) to compare against.

    python js/test/golden_trial.py OUT.json

Writes {"convert": [[text, convert(text)], ...], "explain": [[[word, next], explain(word,
next)], ...], "rules": [[chunk, out, left, right, override, src, note], ...]}: the texts are
those of the tests of ui.py, texts of random words, words with apostrophes, numbers and
characters other than ASCII, the article the before various next words, and texts at the
limits; explain is run for every word that gets a row, with the next word of the row. The
rules are the hand rules with the columns the detail shows (src/eiyomi/hand_rules.tsv, which
the JavaScript version reads as well).
"""
from __future__ import annotations

from pathlib import Path
import json
import random
import string
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from eiyomi import TITLES, ui  # noqa: E402
from eiyomi.hand_rules import RULES  # noqa: E402


def _dataset() -> list[str]:
    with open(ROOT / "data" / "dataset_relabeled.jsonl", encoding="utf-8") as f:
        return [json.loads(line)["word"] for line in f if line.strip()]


def texts() -> list[str]:
    out = [
        "this is a pen",
        "OpenAI released GPT and YouTube API for station creators",
        "I'll say 'it's Anthropic's' now",
        "OpenAI, the 3 YouTube 日本語 API",
        "Mr. Smith won the 1st prize, a cup, on the 22nd. Dr Lee etc. ends.",
        "the 1,000th, 1.5th and 10ms of 3GPP's 1st,2nd and １st 1st2 İzmir",
        "the ‘21st’ and '3rd' of the .5th, ２１st. No.1st",
        "これはpenです。Mr. Smith's 1st prize, 10ms of 3GPP's 1.5th!\n  OpenAI ２１st",
        "No.1st and .5th",
        "doesn't YOU'RE zqxstation x a I iPhone IoT's GitLab NoBody HTMLParser GPUsList CUDAs JSON's",
        "PlanA aPlus MrBean Dr's Mr.'s vs. Vs VS etc ETC. ver.2 Ver.1.2 St. Jr's MRs ms 10 ms",
        "rock'n'roll O'Brien's wouldn't've x'n't isn't'n't it’s IT’S NASA'S WE'VE DEVELOPER'S",
        "²st ³rd ①st 𝟏st 𝟏.5th a𝟏.5th 𝟏𝟐3rd ½th Ⅻth 一st a.1st 1.1st 1,00th 0001st",
        "tabs\tand\nnewlines\r\nand  spaces, “quotes” — dashes – and… ellipses",
        # The article the, read by the next word (see test_the_by_next_word of the tests).
        'the apple, The one; the "hour" the 8th the 日本語 apple the. apple the 10ms the',
        "the「Apple」2The Apples the " + "apple" + "x" * (ui.MAX_WORD - 6) + "'s",
        "the FBI the X the URL the user the year the wool the Ubuntu the European the 1st the Mr. the etc. the THE",
        "the　apple the apple the apple the\x1capple the\x85apple the﻿apple the—apple the-apple",
        "the（apple）the【apple】the『apple』the［apple］the 'apple' the ‘apple’ the “apple” the (apple) the [apple]",
        "The Apple's the apple's the apple. the Hour. the doesn't the a the I the A the 3GPP the .5th the 1.5th",
        " " * (ui.MAX_TEXT - 5) + "the one", " " * (ui.MAX_TEXT - 4) + "the apple", " " * (ui.MAX_TEXT - 3) + "theory one",
        " " * (ui.MAX_TEXT - 4) + "the. apple", " " * (ui.MAX_TEXT - 5) + "2The「Apple」",
        " " * (ui.MAX_TEXT - 4) + "the's apple", " " * (ui.MAX_TEXT - 9) + "the apple pie",
        " " * (ui.MAX_TEXT - 7) + "the 1,000th", " " * (ui.MAX_TEXT - 5) + "the「apple」",
        " " * (ui.MAX_TEXT - 10) + "the apple.com", " " * (ui.MAX_TEXT - 8) + "the end.Next",
        " " * (ui.MAX_TEXT - 6) + "the L'Oreal", " " * (ui.MAX_TEXT - 6) + "the L'Oreal is",
        " " * (ui.MAX_TEXT - 6) + "the L’Oreal is", " " * (ui.MAX_TEXT - 7) + "the L''Oreal is",
        " " * (ui.MAX_TEXT - 6) + "the L'3 is", " " * (ui.MAX_TEXT - 7) + "the 'L' is",
        " " * (ui.MAX_TEXT - 4) + "pen's pen", "the L'", " " * (ui.MAX_TEXT - 8) + "the Mr.'Jones",
        " " * (ui.MAX_TEXT - 7) + "the Mr.Jones", " " * (ui.MAX_TEXT - 9) + "the etc.'s",
        "😀" * 5 + " " * (ui.MAX_TEXT - 11) + "the L'Oreal is",
        "", " ", "日本語だけ", "1" * 50, "a" * 250 + "'s", "b" + "a" * 199 + "'s", "x" * 199 + "'s",
        "pen " * (ui.MAX_WORDS + 2),
        "a" * (ui.MAX_TEXT + 5),
        "pen " + "あ" * ui.MAX_TEXT + "。pen",
        "pen " + "あ" * (ui.MAX_TEXT - 6) + " station pen",
        "pen " + "あ" * (ui.MAX_TEXT - 8) + " pen pen",
        "x" * ui.MAX_WORD + "abc pen",
        "あ" * (ui.MAX_TEXT - 3) + " station pen",
        "𝟏" * (ui.MAX_TEXT - 3) + " pen",
    ]
    out += [" ".join([k, k.capitalize(), k.upper(), k + ".", k.capitalize() + ".", k.capitalize() + "'s"])
            for k in TITLES]
    rng = random.Random(20261130)
    words = _dataset()[::97]
    for _ in range(60):
        pieces = []
        for _ in range(rng.randint(1, 25)):
            w = rng.choice(words)
            w = rng.choice([w, w.upper(), w.capitalize(), w + "'s", w + "n't", w.capitalize() + rng.choice(words).upper(),
                            str(rng.randint(0, 2000)) + rng.choice(["st", "nd", "rd", "th", "", "ms"]),
                            "".join(rng.choice(string.ascii_letters + "'’.,1") for _ in range(rng.randint(1, 12)))])
            pieces.append(w + rng.choice([" ", " ", ", ", ". ", "\n", "、", "「", "」"]))
        out.append("".join(pieces))
    return out


def main() -> None:
    path = Path(sys.argv[1])
    converted = []
    explained = {}
    for text in texts():
        data = ui.convert(text)
        converted.append([text, data])
        for row in data["rows"]:
            key = (row["word"], row["next"])
            if key not in explained:
                explained[key] = ui.explain(*key)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        rules = [[r.chunk, r.out, r.left, r.right, r.override, r.src, r.note] for r in RULES]
        json.dump({"convert": converted, "explain": [[list(k), v] for k, v in explained.items()], "rules": rules}, f,
                  ensure_ascii=False)


if __name__ == "__main__":
    main()

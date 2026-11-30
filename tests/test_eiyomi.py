"""Tests of eiyomi (src/eiyomi), the katakana reading of English words.
Run from the repository root: python -m unittest tests.test_eiyomi"""
from itertools import product
from pathlib import Path
import os
import random
import re
import string
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eiyomi  # noqa: E402
from eiyomi import phones as ph  # noqa: E402
from eiyomi.engine import Engine, default_joint_path  # noqa: E402
from eiyomi.joint import JointModel, build  # noqa: E402
from eiyomi.hand_rules import RULES  # noqa: E402

KATAKANA = re.compile(r"[ァ-ヴー]+")


def random_words(seed: int, count: int, max_len: int = 30) -> list[str]:
    rng = random.Random(seed)
    letters = string.ascii_letters
    return ["".join(rng.choice(letters) for _ in range(rng.randint(1, max_len))) for _ in range(count)]


class TotalityTest(unittest.TestCase):
    """Any [A-Za-z]+ word gives a non-empty katakana string, the same every time."""

    def check(self, word: str, **kwargs) -> str:
        out = eiyomi.to_katakana(word, **kwargs)
        self.assertTrue(KATAKANA.fullmatch(out), (word, kwargs, out))
        self.assertEqual(out, eiyomi.to_katakana(word, **kwargs), (word, kwargs))
        return out

    def test_random_words(self):
        for word in random_words(seed=20261128, count=1500):
            for exceptions in (True, False):
                self.check(word, exceptions=exceptions)

    def test_all_words_up_to_three_letters(self):
        for size in (1, 2, 3):
            for letters in product(string.ascii_lowercase, repeat=size):
                self.check("".join(letters))

    def test_odd_words(self):
        words = ["a", "Z", "zzzzzzzz", "aeiouy", "qqqq", "xxxx", "hhhh", "wwww", "yyyy", "eeee",
                 "bcdfghjklmnpqrstvwxz", "A" * 200, "q" * 200, "e" * 200,
                 "".join(string.ascii_lowercase) * 4,
                 # Long words that were slow (quadratic or cubic in the length) in review.
                 "oe" * 1000, "iate" * 500, "w" * 3000]
        for word in words:
            self.check(word)

    def test_case_is_ignored(self):
        for word in random_words(seed=7, count=200):
            self.assertEqual(eiyomi.to_katakana(word), eiyomi.to_katakana(word.lower()))

    def test_fresh_engine_gives_the_same_output(self):
        engine = Engine(JointModel.load(default_joint_path()))
        for word in random_words(seed=11, count=300):
            self.assertEqual(ph.compose(engine.phones(word.lower())) or eiyomi.spell_letters(word),
                             eiyomi.to_katakana(word, exceptions=False))

    def test_same_output_in_fresh_processes(self):
        # Set iteration and hashing must not leak into the output.
        code = ("import sys, hashlib, random, string; sys.path.insert(0, 'src'); import eiyomi\n"
                "rng = random.Random(17)\n"
                "words = [''.join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(1, 15)))"
                " for _ in range(150)]\n"
                "out = [eiyomi.to_katakana(w, exceptions=e) for w in words for e in (True, False)]\n"
                "print(hashlib.sha256('\\n'.join(out).encode()).hexdigest())")
        digests = set()
        for seed in ("1", "999"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONIOENCODING="utf-8")
            result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                                    capture_output=True, text=True, check=True)
            digests.add(result.stdout.strip())
        self.assertEqual(len(digests), 1, digests)

    def test_invalid_input_raises_value_error(self):
        for bad in ["", "abc1", "a b", "naïve", "カナ", "a-b", None, 3]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                eiyomi.to_katakana(bad)


class PhonesTest(unittest.TestCase):
    def test_compose_never_raises(self):
        rng = random.Random(3)
        phones = sorted(ph.PHONES)
        for _ in range(5000):
            seq = [rng.choice(phones) for _ in range(rng.randint(0, 12))]
            out = ph.compose(seq)
            self.assertTrue(out == "" or KATAKANA.fullmatch(out), (seq, out))

    def test_compose(self):
        cases = {
            "k o N p y u : t a :": "コンピューター",
            "b a Q k": "バック",
            "t y u : b": "チューブ",
            "v i d e o": "ビデオ",
            "Q k a": "カ",          # no ッ at the start
            "a Q": "ア",            # nor at the end
            "N :": "ン",            # no ー after ン
            "k w o : t a :": "クォーター",
        }
        for phones, kana in cases.items():
            self.assertEqual(ph.compose(ph.tokens(phones)), kana, phones)

    def test_decompose_round_trip(self):
        for kana in ["コンピューター", "ステーション", "キャット", "フィッシュ", "ウォーター", "ジェット"]:
            self.assertEqual(ph.compose(ph.decompose(kana)), kana)

    def test_moras(self):
        self.assertEqual(ph.moras("キャッシュー"), ["キャ", "ッ", "シュ", "ー"])


class RulesTest(unittest.TestCase):
    def test_every_letter_has_a_default_rule(self):
        defaults = {r.chunk for r in RULES if len(r.chunk) == 1 and not r.left and not r.right}
        self.assertEqual(defaults, set(string.ascii_lowercase))

    def test_every_rule_has_a_source(self):
        for rule in RULES:
            self.assertIn(rule.src, ("phonics", "loanword", "tuned"), rule)

    def test_files_with_crlf_load_the_same(self):
        # A checkout with core.autocrlf turns the data files into CRLF.
        from eiyomi.engine import load_exceptions, load_words
        from eiyomi.rules import load_rules
        src = ROOT / "src" / "eiyomi"
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("exceptions.tsv", "joint.tsv", "hand_rules.tsv", "words.tsv"):
                text = (src / name).read_text(encoding="utf-8")
                (Path(tmp) / name).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
            self.assertEqual(load_exceptions(Path(tmp) / "exceptions.tsv"),
                             load_exceptions(src / "exceptions.tsv"))
            self.assertEqual(load_rules(Path(tmp) / "hand_rules.tsv"), load_rules(src / "hand_rules.tsv"))
            self.assertEqual(load_words(Path(tmp) / "words.tsv"), load_words(src / "words.tsv"))
            a, b = JointModel.load(Path(tmp) / "joint.tsv"), JointModel.load(src / "joint.tsv")
            self.assertEqual((a.order, a.units, a.counts, a.totals, a.types),
                             (b.order, b.units, b.counts, b.totals, b.types))

    def test_invalid_rule_files_raise(self):
        from eiyomi.rules import load_rules
        header = "chunk\tout\tleft\tright\tsrc\tflags\tnote\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.tsv"
            for text in ("a\ta\n",                                   # no column names
                         header + "a\ta\t\t\tphonics\tbig\n",         # unknown flags
                         header + "a\ta\t\t\tsomewhere\n",            # unknown source
                         header + "a\tx\t\t\tphonics\n",              # unknown phone
                         header + "\ta\t\t\tphonics\n",               # no chunk
                         header + "Ation\ta\t\t\tphonics\n",          # a chunk not in lowercase
                         header + "a\ta\t\t\tphonics\t\tnote\textra\n",  # too many columns
                         header + "a\ta\t[ab\t\tphonics\n"):  # a context that is not a regular expression
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError, msg=text):
                    load_rules(path)
            path.write_text("# a comment\n" + header + "a\ta\t\t\tphonics\n" + "e\t\t#C*\t#\ttuned\toverride\n",
                            encoding="utf-8")
            self.assertEqual([(r.chunk, r.out, r.left, r.right, r.override) for r in load_rules(path)],
                             [("a", "a", "", "", False), ("e", "", "#C*", "#", True)])

    def test_invalid_word_files_raise(self):
        from eiyomi.engine import load_words
        text = (ROOT / "src" / "eiyomi" / "words.tsv").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.tsv"
            for broken in (text.replace("letter\tz\tゼット\n", ""),          # a letter missing
                           text.replace("number\t7\tセブン\n", ""),          # a number missing
                           text + "letter\tz\tゼット\n",                     # a key given twice
                           text + "colour\tred\tレッド\n",                   # unknown table
                           text + "title\tmx\tミックス\tsome case\n",        # unknown flags
                           text + "title\tmx\n",                            # no kana
                           text + "s_contraction\tthose\tゾーズ\n",          # a kana where none is
                           text + "ordinal\t21\tトゥエンティーファースト\n",  # not a number word
                           text + "title\tRev\tレブ\n",                   # a key not in lowercase
                           text + "number\t1000000000000\tトリリオン\n",   # a number the table does not have
                           text.replace("number\t7\tセブン\n", "number\t7\tシックス\n"),  # a kana given twice
                           text.replace("table\tkey\tkana\tflags\n", "")):  # no column names
                self.assertNotEqual(broken, text)
                path.write_text(broken, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_words(path)

    def test_data_files_have_provenance(self):
        head = default_joint_path().read_text(encoding="utf-8").splitlines()[:6]
        self.assertTrue(any("kanalizer-dataset" in line for line in head))
        self.assertTrue(any("MIT" in line for line in head))


class JointTest(unittest.TestCase):
    def test_override_rules_replace_the_model_output(self):
        # The override rules read -ation as エーション (the readings of the original
        # kanalizer-dataset had エイション). The model alone reads station as the rules do
        # now, but still reads creation as クリエイション, so creation checks the override.
        for word, kana in {"station": "ステーション", "stations": "ステーションズ",
                           "creation": "クリエーション", "creations": "クリエーションズ"}.items():
            self.assertEqual(eiyomi.to_katakana(word, exceptions=False), kana)
        self.assertNotIn("エーション", eiyomi.to_katakana("national", exceptions=False))

    def test_override_rules_of_stage_two(self):
        cases = {
            "elevator": "エレベーター",
            "chocolate": "チョコレート",
            # The plural must not keep the model's t of 'tes' (マリネートツ).
            "marinates": "マリネーツ",
            "updates": "アップデーツ",
            "mix": "ミックス",
            "tube": "チューブ",
            # re + wr: the w is silent (the model reads リウライト); reward keeps its w.
            "rewrite": "リライト",
            "rewrap": "リラップ",
            "reward": "リワード",
            # white and its compounds are ホワイ (the model reads some of them ワイ or ウィ);
            # whit- before other letters keeps the model's ウィ.
            "white": "ホワイト",
            "whiteboard": "ホワイトボード",
            "whitelist": "ホワイトリスト",
            "whitefield": "ホワイトフィールド",
            "whitespace": "ホワイトスペース",
            "whitewater": "ホワイトウォーター",
            "whiteout": "ホワイトアウト",
            "whiteness": "ホワイトネス",
            "whiter": "ホワイター",
            "whitey": "ホワイティー",
            "whitish": "ホワイティッシュ",
            "whitney": "ウィットニー",
        }
        for word, kana in cases.items():
            self.assertEqual(eiyomi.to_katakana(word, exceptions=False), kana, word)

    def test_unseen_unit_is_read_with_hand_rules(self):
        aligned = [("ab", ("a", "b"), (("a",), ("b",)))] * 3
        model = build(aligned, order=4, prune=1, units=())
        self.assertEqual(model.candidates("x"), [])
        engine = Engine(joint=model)
        self.assertEqual(engine.phones("axb"), ["a"] + engine.hand_phones("x") + ["b"])

    def test_overlapping_override_rules_do_not_read_a_unit_twice(self):
        from eiyomi.rules import Rule
        aligned = [("ab", ("a", "b"), (("a",), ("b",)))] * 3
        model = build(aligned, order=4, prune=1, units=())
        rules = RULES + [Rule("ab", "k a", src="tuned", override=True),
                         Rule("b", "p", src="tuned", override=True)]
        self.assertEqual(Engine(rules=rules, joint=model).phones("ab"), ["k", "a"])

    def test_cache_is_bounded(self):
        model = JointModel.load(default_joint_path(), cache_size=1000)
        first = [ph.compose(Engine(joint=model).phones(w.lower())) for w in random_words(5, 50)]
        self.assertLessEqual(len(model._cache), 1000)
        again = [ph.compose(Engine(joint=model).phones(w.lower())) for w in random_words(5, 50)]
        self.assertEqual(first, again)


class EvaluateTest(unittest.TestCase):
    def test_errors_of_held_out_words_are_not_printed(self):
        sys.path.insert(0, str(ROOT / "tools" / "eiyomi"))
        import split
        words = ["".join(p) for p in product(string.ascii_lowercase, repeat=4)]
        heldout = next(w for w in words if split.bucket(w) == "heldout")
        # Upper case hashes to another bucket, but it is the same word for eiyomi.
        upper = next(w for w in words if split.bucket(w) == "heldout" and split.bucket(w.upper()) != "heldout")
        other = next(w for w in words if split.bucket(w) == "dev" and split.bucket(w.upper()) == "dev")
        with tempfile.TemporaryDirectory() as tmp:
            # Any file name: the check is on the words, not on the name.
            path = Path(tmp) / "renamed.jsonl"
            path.write_text("".join('{"word": "%s", "kata": ["ア"]}\n' % w
                                    for w in (heldout, upper.upper(), other)), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "eiyomi" / "evaluate.py"), "--jsonl", str(path),
                 "--loanwords", "none", "--errors", "5"],
                capture_output=True, text=True, encoding="utf-8", check=True)
        self.assertIn("2 errors of held-out words are not printed", result.stdout)
        self.assertNotIn(heldout + "\t", result.stdout)
        self.assertNotIn(upper.upper() + "\t", result.stdout)
        # The errors of the other words are still printed.
        self.assertIn(other + "\t", result.stdout)

    def test_word_list_keeps_a_row_for_the_word_word(self):
        sys.path.insert(0, str(ROOT / "tools" / "eiyomi"))
        import evaluate
        import align
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "list.tsv"
            path.write_bytes("# comment\r\nword\tkana\tnote\r\ncat\tキャット\t\r\nword\tワード\t\r\n".encode("utf-8"))
            self.assertEqual(align.read_exclude(path), {"cat", "word"})
            self.assertEqual([w for w, _ in evaluate.read_loanwords(path)], ["cat", "word"])


class UiTest(unittest.TestCase):
    """The local page for trying eiyomi (src/eiyomi/ui.py)."""

    def test_steps_give_the_joint_reading(self):
        engine = Engine(joint=JointModel.load(default_joint_path()))
        words = [w.lower() for w in random_words(seed=23, count=300)]
        words += ["station", "creators", "marinates", "elevator", "mix", "tube", "chocolate"]
        for word in words:
            steps = engine.joint_steps(word)
            self.assertEqual("".join(s.unit for s in steps), word)
            self.assertEqual([p for s in steps for p in s.phones], engine.phones(word), word)
            for s in steps:
                self.assertIn(s.how, ("model", "unseen", "override", "covered"))
                self.assertEqual(s.rule is not None, s.how in ("override", "covered"), (word, s))

    def test_joint_readings_are_pinned(self):
        # Readings of the bundled model and rules when joint_steps was introduced: a change
        # of the engine that changes readings fails here (rules or data changes update this).
        pinned = {
            "anthropic": "アンスロピック", "computer": "コンピューター", "released": "リリースト",
            "creators": "クリエーターズ", "ideation": "アイディエーション", "handles": "ハンドルズ",
            "water": "ウォーター", "knight": "ナイト", "phone": "フォーン", "music": "ミュージック",
            "orange": "オレンジ", "table": "タブル", "xyzzy": "ザイジー", "tests": "テスツ",
            "strength": "ストレングス",
        }
        for word, kana in pinned.items():
            self.assertEqual(eiyomi.to_katakana(word, exceptions=False), kana, word)

    def test_steps_show_the_override_rule(self):
        from eiyomi import ui
        steps = ui.explain("stations")["parts"][0]["steps"]
        overrides = [s for s in steps if s["how"] == "override"]
        self.assertEqual([s["rule"]["chunk"] for s in overrides], ["ation"])
        self.assertEqual(overrides[0]["rule"]["src"], "loanword")
        self.assertEqual(overrides[0]["phones"], "e : sh o N")
        # The units after the first one of the rule's span give no phones of their own.
        self.assertTrue(all(s["phones"] == "" for s in steps if s["how"] == "covered"))
        self.assertEqual(ui.explain("stations")["default"], "ステーションズ")

    def test_convert_rows(self):
        from eiyomi import ui
        # A word keeps its apostrophe ending; a quote mark around a word is not part of it.
        self.assertEqual([r["word"] for r in ui.convert("I'll say 'it's Anthropic's' now")["rows"]],
                         ["I'll", "say", "it's", "Anthropic's", "now"])
        data = ui.convert("OpenAI, the 3 YouTube 日本語 API")
        self.assertEqual([r["word"] for r in data["rows"]], ["OpenAI", "the", "YouTube", "API"])
        openai, the, youtube, api = data["rows"]
        self.assertEqual(openai["parts"], ["Open", "AI"])
        self.assertEqual(openai["acronyms"], ["AI"])
        self.assertEqual(openai["default"], eiyomi.read_word("OpenAI"))
        # the before 3 (not a word read_word reads) is ザ, read by the next word.
        self.assertEqual(the["next"], "3")
        self.assertEqual(the["dictionary"], [])
        self.assertEqual(the["special"], "冠詞")
        self.assertEqual(the["default"], "ザ")
        self.assertEqual(the["bare"], eiyomi.to_katakana("the", exceptions=False))
        self.assertEqual(api["bare"], "エーピーアイ")
        self.assertEqual(data["notices"], [])
        # Each limit says what was left out.
        self.assertEqual(len(ui.convert("a " * (ui.MAX_WORDS + 1))["notices"]), 1)
        self.assertEqual(len(ui.convert("a" * (ui.MAX_TEXT + 1))["notices"]), 2)
        long = ui.convert("b" + "a" * ui.MAX_WORD)
        self.assertTrue(long["rows"][0]["shortened"])
        self.assertEqual(len(long["notices"]), 1)

    def test_converted_text(self):
        from eiyomi import ui
        self.assertEqual(ui.convert("this is a pen")["text"], "ディス イズ ア ペン")
        # Each word is replaced by the reading of its row; the rest of the text is kept: the
        # period after a word other than a title, digits, and what gets no row (the th of
        # 1.5th, the st after full-width digits).
        data = ui.convert("これはpenです。Mr. Smith's 1st prize, 10ms of 3GPP's 1.5th!\n  OpenAI ２１st")
        self.assertEqual(data["text"], "これはペンです。ミスター スミスズ ファースト プライズ, 10エムエス オブ 3ジーピーピーズ 1.5th!\n"
                         "  オープンエーアイ ２１st")
        self.assertEqual(ui.convert("No.1st and .5th")["text"], "ノー.ファースト アンド .5th")
        self.assertEqual(ui.convert("")["text"], "")
        self.assertEqual(ui.convert("日本語だけ")["text"], "日本語だけ")
        # The words after the rows (MAX_WORDS) are left as they are.
        many = ui.convert("pen " * (ui.MAX_WORDS + 2))["text"]
        self.assertEqual(many, "ペン " * ui.MAX_WORDS + "pen pen ")
        # So are the text past MAX_TEXT and the letters past MAX_WORD of a word.
        long = "pen " + "あ" * ui.MAX_TEXT + "。pen"
        self.assertEqual(ui.convert(long)["text"], "ペン " + "あ" * ui.MAX_TEXT + "。pen")
        data = ui.convert("x" * ui.MAX_WORD + "abc pen")
        self.assertEqual(data["text"], data["rows"][0]["default"] + "abc ペン")
        # A word that goes on past MAX_TEXT is not converted in part.
        cut = "pen " + "あ" * (ui.MAX_TEXT - 6) + " station pen"
        self.assertEqual(ui.convert(cut)["text"], "ペン " + "あ" * (ui.MAX_TEXT - 6) + " station pen")
        ends = "pen " + "あ" * (ui.MAX_TEXT - 8) + " pen pen"
        self.assertEqual(ui.convert(ends)["text"], "ペン " + "あ" * (ui.MAX_TEXT - 8) + " ペン pen")

    def test_the_by_next_word(self):
        from eiyomi import ui
        # The next word is the next token after spaces, quote marks and brackets; not after
        # other text, nor after the end of a sentence.
        text = 'the apple, The one; the "hour" the 8th the 日本語 apple the. apple the 10ms the'
        rows = [r for r in ui.convert(text)["rows"] if r["word"].lower() == "the"]
        self.assertEqual([(r["next"], r["default"]) for r in rows],
                         [("apple", "ジ"), ("one", "ザ"), ("hour", "ジ"), ("8th", "ジ"), (None, "ザ"),
                          (None, "ザ"), ("10ms", "ザ"), (None, "ザ")])
        self.assertEqual(rows[0]["special"], "冠詞")
        # Full-width brackets of Japanese text; the word at the end of a token with digits;
        # a next word cut to MAX_WORD at an apostrophe.
        long = "apple" + "x" * (ui.MAX_WORD - 6) + "'s"
        more = [r for r in ui.convert("the「Apple」2The Apples the " + long)["rows"] if r["word"].lower() == "the"]
        self.assertEqual([r["default"] for r in more], ["ジ", "ジ", "ジ"])
        self.assertEqual(rows[4]["dictionary"], [{"part": "the", "kana": "ザ"}])
        detail = ui.explain("the", "apple")
        self.assertEqual(detail["default"], "ジ")
        self.assertEqual(detail["next"], {"word": "apple", "kana": eiyomi.read_word("apple")})
        self.assertIsNone(ui.explain("the", "3")["next"]["kana"])
        self.assertEqual(ui.explain("the")["default"], "ザ")
        # Where the text is cut at MAX_TEXT, the next word is looked up only before the cut:
        # a next word that goes on past the cut is not one (not the o of one), nor is a
        # word after the cut. A word followed by apostrophes up to the cut goes on past it
        # where a letter or a digit follows (not the L of L'Oreal); after a closing quote
        # mark and a space it does not (the 'L'), nor after a word with a period (Mr.).
        cases = [(" " * (ui.MAX_TEXT - 5) + "the one", None, "ザ", "ザ one"),
                 (" " * (ui.MAX_TEXT - 4) + "the apple", None, "ザ", "ザ apple"),
                 (" " * (ui.MAX_TEXT - 3) + "theory one", None, "ザ", "theory one"),
                 (" " * (ui.MAX_TEXT - 9) + "the apple pie", "apple", "ジ", "ジ アップル pie"),
                 (" " * (ui.MAX_TEXT - 10) + "the apple.com", "apple", "ジ", "ジ アップル.com"),
                 (" " * (ui.MAX_TEXT - 7) + "the Mr.Jones", "Mr.", "ザ", "ザ ミスターJones")]
        # The cut is right after an apostrophe in these.
        apostrophes = [(" " * (ui.MAX_TEXT - 4) + "the's apple", None, "ザ", "the's apple"),
                       (" " * (ui.MAX_TEXT - 6) + "the L'Oreal is", None, "ザ", "ザ L'Oreal is"),
                       (" " * (ui.MAX_TEXT - 6) + "the L’Oreal is", None, "ザ", "ザ L’Oreal is"),
                       (" " * (ui.MAX_TEXT - 7) + "the L''Oreal is", None, "ザ", "ザ L''Oreal is"),
                       (" " * (ui.MAX_TEXT - 6) + "the L'3 is", None, "ザ", "ザ L'3 is"),
                       (" " * (ui.MAX_TEXT - 7) + "the 'L' is", "L", "ジ", "ジ 'エル' is"),
                       (" " * (ui.MAX_TEXT - 8) + "the Mr.'Jones", "Mr.", "ザ", "ザ ミスター'Jones"),
                       (" " * (ui.MAX_TEXT - 9) + "the etc.'s", "etc.", "ジ", "ジ エトセトラ's")]
        for text, _, _, _ in apostrophes:
            self.assertIn(text[ui.MAX_TEXT - 1], "'’", text[-12:])
        for text, next_word, kana, end in cases + apostrophes:
            data = ui.convert(text)
            row = data["rows"][0]
            self.assertEqual((row["word"], row["next"], row["default"]), ("the", next_word, kana), end)
            self.assertTrue(data["text"].endswith(" " + end), end)
        # So is a word that is not the article, which the converted text keeps as it is.
        self.assertTrue(ui.convert(" " * (ui.MAX_TEXT - 4) + "pen's pen")["text"].endswith(" pen's pen"))
        # Without a cut, apostrophes at the end of the text are not part of a word.
        row = ui.convert("the L'")["rows"][0]
        self.assertEqual((row["next"], row["default"]), ("L", "ジ"))
        # The converted text reads the by the next word too.
        self.assertEqual(ui.convert("the apple, the one")["text"],
                         "ジ " + eiyomi.read_word("apple") + ", ザ " + eiyomi.read_word("one"))

    def test_default_reading_is_read_word(self):
        from eiyomi import ui
        rng = random.Random(29)
        words = random_words(seed=31, count=200, max_len=12) + ["a", "I", "OpenAI", "the", "iPhone", "YouTube",
                                                                 "I'll", "OpenAI's", "doesn't", "it’s", "AI's"]
        text = " ".join(rng.choice([w, w.upper(), w.title()]) for w in words)
        for row in ui.convert(text)["rows"]:
            self.assertEqual(row["default"], eiyomi.read_word(row["word"], row["next"]), row["word"])
            detail = ui.explain(row["word"], row["next"])
            self.assertEqual(detail["default"], row["default"], row["word"])
            for part in detail["parts"]:
                self.assertEqual(part["rules"], eiyomi.to_katakana(part["part"], exceptions=False), part["part"])
        # The dictionary entry of the part before the ending is shown as the one used.
        self.assertEqual(ui.convert("doesn't")["rows"][0]["dictionary"], [{"part": "does", "kana": "ダズ"}])
        self.assertEqual(ui.explain("doesn't")["parts"][0]["dictionary"], {"word": "does", "kana": "ダズ"})
        self.assertEqual(ui.convert("YOU'RE")["rows"][0]["acronyms"], [])
        # A new word is decoded once for the default reading and the column without the dictionary.
        engine = eiyomi._engine()
        calls = []
        decode = engine.joint.decode
        engine.joint.decode = lambda w: calls.append(w) or decode(w)
        try:
            ui.convert("zqxstation")
        finally:
            del engine.joint.decode
        self.assertEqual(calls, ["zqxstation"])
        # A one-letter word is an acronym, read letter by letter...
        self.assertEqual(ui.explain("x")["default"], "エックス")
        # ...but "a" is the article, read through its dictionary entry.
        self.assertEqual(ui.explain("a")["parts"][0]["dictionary"], {"word": "a", "kana": "ア"})
        self.assertEqual(ui.explain("a")["default"], "ア")

    def test_server(self):
        import json
        import socket
        import threading
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen
        from eiyomi import ui
        server = ui.make_server(0)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def post(text=None, body=None):
            data = body if body is not None else json.dumps({"text": text}).encode("utf-8")
            req = Request(base + "/api/convert", data=data, headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=60) as res:
                return json.loads(res.read().decode("utf-8"))

        try:
            # A connection opened and left idle (as browsers do ahead of time) must not
            # hold up the other requests.
            idle = socket.create_connection(server.server_address, timeout=5)
            with urlopen(base + "/", timeout=10) as res:
                self.assertIn("<title>eiyomi</title>", res.read().decode("utf-8"))
            rows = post("station ステーション")["rows"]
            self.assertEqual([(r["word"], r["default"]) for r in rows], [("station", "ステーション")])
            # A lone surrogate, which JSON accepts, comes back in the converted text as "?".
            self.assertEqual(post(body=b'{"text": "\\ud800 pen"}')["text"], "? ペン")
            # Longer than the request line limit of http.server (65,536 bytes) as a query string.
            rows = post("日本語" * 3000 + " station")["rows"]
            self.assertEqual([r["word"] for r in rows], ["station"])
            with urlopen(base + "/api/explain?word=OpenAI", timeout=10) as res:
                parts = json.loads(res.read().decode("utf-8"))["parts"]
            self.assertEqual([p["part"] for p in parts], ["Open", "AI"])
            # The next word of a row of the article the (a period that ends a sentence is
            # dropped, as from the token of a row).
            with urlopen(base + "/api/explain?word=the&next=apple.", timeout=10) as res:
                detail = json.loads(res.read().decode("utf-8"))
            self.assertEqual((detail["default"], detail["next"]["word"]), ("ジ", "apple"))
            for bad in ("/api/explain?word=a1", "/api/explain", "/api/explain?word=%E2%84%AA", "/nothing"):
                with self.assertRaises(HTTPError, msg=bad) as cm:
                    urlopen(base + bad, timeout=10)
                self.assertIn(cm.exception.code, (400, 404), bad)
            for body in (b"{", b'{"text": 3}', b"[]", b"[" * 100_000 + b"]" * 100_000, b"\xff\xfe"):
                with self.assertRaises(HTTPError, msg=body) as cm:
                    post(body=body)
                self.assertEqual(cm.exception.code, 400, body)
            # Request headers and sizes the server refuses.
            port = server.server_address[1]
            cases = [
                ({"Content-Type": "text/plain"}, b'{"text": "a"}', 415),
                ({"Content-Type": "application/json", "Content-Length": "1_6"}, b'{"text": "a"}', 411),
                ({"Content-Type": "application/json", "Content-Length": str(ui.MAX_BODY + 1)}, b"", 413),
            ]
            for headers, body, code in cases:
                with socket.create_connection(server.server_address, timeout=10) as conn:
                    head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
                    if "Content-Length" not in headers:
                        head += f"Content-Length: {len(body)}\r\n"
                    conn.sendall(f"POST /api/convert HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{head}\r\n".encode() + body)
                    status = conn.makefile("rb").readline().decode()
                self.assertIn(f" {code} ", status, headers)
            # The page sends at most 2 * MAX_TEXT + 2 UTF-16 units: in UTF-8 (3 bytes for a
            # unit of the BMP, 4 for a pair) that fits in MAX_BODY.
            self.assertLess(len(json.dumps({"text": "あ" * (2 * ui.MAX_TEXT + 2)}, ensure_ascii=False).encode()), ui.MAX_BODY)
            self.assertIn("2 * MAX_TEXT + 2", ui.PAGE)
            with urlopen(base + "/", timeout=10) as res:
                self.assertIn(f"const MAX_TEXT = {ui.MAX_TEXT};", res.read().decode("utf-8"))
            # A page on another site that reaches the port through DNS rebinding is refused.
            with self.assertRaises(HTTPError) as cm:
                urlopen(Request(base + "/", headers={"Host": "evil.example"}), timeout=10)
            self.assertEqual(cm.exception.code, 403)
            # The port is in use, so a second server cannot take it.
            with self.assertRaises(OSError):
                ui.make_server(server.server_address[1]).server_close()
            idle.close()
        finally:
            server.shutdown()
            server.server_close()


class ApostropheTest(unittest.TestCase):
    """Words with apostrophes inside: contractions and the possessive 's."""

    def test_readings(self):
        cases = {
            "I'll": "アイル", "It's": "イッツ", "it’s": "イッツ", "I'm": "アイム", "we've": "ウィーブ",
            "he'd": "ヒード", "don't": "ドント", "DON'T": "ドント", "doesn't": "ダズント", "isn't": "イズント",
            "that's": "ザッツ", "Anthropic's": "アンソロピックス", "John's": "ジョンズ", "boss's": "ボスイズ",
            "AI's": "エーアイズ", "OpenAI's": eiyomi.read_word("OpenAI") + "ズ", "o'clock": "オクロック",
            # A word in capitals throughout is a word, not an acronym.
            "HE'S": "ヒーズ", "WE'VE": "ウィーブ", "IT'S": "イッツ", "I'M": "アイム",
            # 's after a spelled acronym follows the last letter's name (ジー, エス, エイチ).
            "GE's": "ジーイーズ", "AWS's": "エーダブリューエスイズ", "SSH's": "エスエスエイチイズ",
            "XYZ's": "エックスワイゼットズ",
            # A before 's is the letter (straight A's), though a alone is the article ア.
            "A's": "エーズ", "A'S": "エーズ",
            # A reading that already ends in ツ takes no more for 's.
            "content's": "コンテンツ",
            # In capitals throughout, 's after an acronym is spelled as the bare word is
            # (NASA -> エヌエーエスエー); after a word that takes it as a contraction it is not.
            "BBC'S": "ビービーシーズ", "NASA'S": "エヌエーエスエーズ", "AI'S": "エーアイズ",
            # 's is read even when the part before it has an apostrophe.
            "O'Brien's": eiyomi.to_katakana("O'Brien") + "ズ",
        }
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_split_and_acronym(self):
        self.assertEqual(eiyomi.split_words("OpenAI's"), ["Open", "AI's"])
        self.assertEqual(eiyomi.split_words("It’s"), ["It's"])
        # A capital after an ending starts a new part; one before lowercase letters does not.
        self.assertEqual(eiyomi.split_words("John'sAPI"), ["John's", "API"])
        self.assertEqual(eiyomi.split_words("O'Brien"), ["O'Brien"])
        self.assertEqual(eiyomi.split_words("DON'T"), ["DON'T"])
        self.assertFalse(eiyomi.is_acronym("DON'T"))
        # An unknown ending is read with the apostrophes left out.
        self.assertEqual(eiyomi.to_katakana("rock'n'roll"), eiyomi.to_katakana("rocknroll"))
        self.assertEqual(eiyomi.spell_letters("AI's"), "エーアイエス")

    def test_endings_one_after_another(self):
        # They are read with the apostrophes left out, without recursion per ending.
        self.assertEqual(eiyomi.to_katakana("wouldn't've"), eiyomi.to_katakana("wouldntve"))
        for word in ("abc" + "'s" * 1100, "would" + "n't" * 1100):
            self.assertTrue(KATAKANA.fullmatch(eiyomi.to_katakana(word)))
            self.assertTrue(KATAKANA.fullmatch(eiyomi.read_word(word)))

    def test_invalid(self):
        for bad in ["'s", "it'", "it''s", "'", "it' s"]:
            with self.assertRaises(ValueError, msg=bad):
                eiyomi.to_katakana(bad)

    def test_random_words_with_apostrophes(self):
        rng = random.Random(41)
        endings = ["s", "ll", "re", "ve", "d", "m", "t", "n", "x"]
        for word in random_words(seed=43, count=300, max_len=10):
            for ending in rng.sample(endings, 3):
                for w in (word + "'" + ending, word.upper() + "'" + ending.upper(), word + "’" + ending,
                          word + "'" + ending + "'n't"):
                    out = eiyomi.read_word(w)
                    self.assertTrue(KATAKANA.fullmatch(out), (w, out))
                    self.assertTrue(KATAKANA.fullmatch(eiyomi.to_katakana(w, exceptions=False)), w)

    def test_endings_through_the_rules(self):
        # Words not in the dictionary, in capitals and with ch read as k.
        # x'n't: the apostrophe left before n't is dropped (it raised ValueError once).
        cases = {"WHAT'S": "ワッツ", "LET'S": "レッツ", "tech's": eiyomi.to_katakana("tech") + "ス",
                 "x'n't": eiyomi.to_katakana("x") + "ント"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)


class CommonWordTest(unittest.TestCase):
    def test_short_camel_case_parts_keep_a_short_vowel(self):
        # Short words such as be and go are in the dictionary; a rule would also make the
        # parts of product names long (プロー).
        # add is not in the dictionary: the model reads アド, as in アドオン.
        for word, kana in {"Pro": "プロ", "LeBron": "ルブロン", "CoPilot": "コパイロット", "PyTorch": "パイトーチ",
                           "AddOn": "アドオン"}.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_one_open_syllable_is_long(self):
        cases = {"try": "トライ", "sky": "スカイ", "die": "ダイ", "tie": "タイ",
                 # y after the consonants is a vowel, not part of them.
                 "style": "スタイル", "type": "タイプ",
                 # -ie is アイ after one consonant only.
                 "brie": "ブリー"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.to_katakana(word, exceptions=False), kana, word)

    def test_common_words(self):
        # me: in the dictionary.
        self.assertEqual(eiyomi.to_katakana("me"), "ミー")
        cases = {"be": "ビー", "he": "ヒー", "she": "シー", "go": "ゴー", "no": "ノー", "so": "ソー",
                 "does": "ダズ", "those": "ゾーズ", "once": "ワンス", "tuning": "チューニング", "or": "オア",
                 "would": "ウッド", "their": "ゼア", "word": "ワード"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.to_katakana(word), kana, word)

    def test_dictionary_keeps_a_row_for_the_word_word(self):
        from eiyomi.engine import load_exceptions
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exceptions.tsv"
            path.write_text("# c\nword\tkana\tnote\nword\tワード\t\ncat\tキャット\t\n", encoding="utf-8")
            self.assertEqual(load_exceptions(path), {"word": "ワード", "cat": "キャット"})


class WordsTest(unittest.TestCase):
    def test_split_words(self):
        cases = {
            "OpenAI": ["Open", "AI"],
            "HTMLParser": ["HTML", "Parser"],
            "iPhone": ["i", "Phone"],
            "YouTube": ["You", "Tube"],
            "anthropic": ["anthropic"],
            "ABC": ["ABC"],
        }
        for word, parts in cases.items():
            self.assertEqual(eiyomi.split_words(word), parts, word)

    def test_is_acronym(self):
        for word in ["AI", "HTML", "x", "Q", "nhk", "pwm"]:
            self.assertTrue(eiyomi.is_acronym(word), word)
        for word in ["Open", "anthropic", "Ai", "rhythm", "a"]:
            self.assertFalse(eiyomi.is_acronym(word), word)
        self.assertTrue(eiyomi.is_acronym("A"))
        # a in lowercase as a word is the article ア; a capital A is the letter (Q&A, Plan A),
        # and so is an a in camel case (aPlus).
        for word, kana in {"a": "ア", "A": "エー", "aPlus": "エープラス", "AStar": "エースター",
                           "PlanA": "プランエー"}.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_spell_letters(self):
        self.assertEqual(eiyomi.spell_letters("AI"), "エーアイ")
        self.assertEqual(eiyomi.spell_letters("html"), "エイチティーエムエル")

    def test_read_word(self):
        self.assertEqual(eiyomi.read_word("OpenAI"), eiyomi.to_katakana("open") + "エーアイ")

    def test_the_before_next_word(self):
        # ジ before a vowel sound, which the reading of the next word tells (hour, FBI; not
        # one, user, URL); a word spelled with w or y begins with a consonant (year イヤー).
        cases = {"apple": "ジ", "hour": "ジ", "honest": "ジ", "FBI": "ジ", "X": "ジ", "8th": "ジ",
                 "Apple's": "ジ", "Ubuntu": "ジ", "one": "ザ", "user": "ザ", "URL": "ザ", "European": "ザ",
                 "year": "ザ", "wool": "ザ", "woman": "ザ", "1st": "ザ", "book": "ザ",
                 # Words read_word does not read.
                 "3": "ザ", "": "ザ", "apple.": "ザ"}
        for next_word, kana in cases.items():
            self.assertEqual(eiyomi.read_word("the", next_word=next_word), kana, next_word)
            self.assertEqual(eiyomi.read_word("The", next_word), kana, next_word)
        # Without the next word, the dictionary reading.
        self.assertEqual(eiyomi.read_word("the"), "ザ")
        # THE is an acronym, and other words ignore the next word.
        self.assertEqual(eiyomi.read_word("THE", "apple"), eiyomi.read_word("THE"))
        self.assertEqual(eiyomi.read_word("a", "apple"), "ア")
        with self.assertRaises(TypeError):
            eiyomi.read_word("the", 1)


class OrdinalTitleTest(unittest.TestCase):
    def test_ordinals(self):
        cases = {
            "1st": "ファースト", "2nd": "セカンド", "3rd": "サード", "4th": "フォース", "5th": "フィフス",
            "8th": "エイス", "9th": "ナインス", "11th": "イレブンス", "12th": "トゥエルフス",
            "13th": "サーティーンス", "20th": "トゥエンティース", "21st": "トゥエンティーファースト",
            "22nd": "トゥエンティーセカンド", "99th": "ナインティーナインス", "100th": "ワンハンドレッドス",
            "101st": "ワンハンドレッドファースト", "1000th": "ワンサウザンドス",
            "2026th": "ツーサウザンドトゥエンティーシックスス", "1000000th": "ワンミリオンス", "0th": "ゼロス",
            # The suffix need not agree with the number, nor be in lowercase.
            "1th": "ファースト", "3RD": "サード", "007th": "セブンス",
        }
        for token, kana in cases.items():
            self.assertEqual(eiyomi.read_word(token), kana, token)
            self.assertEqual(eiyomi.read_ordinal(token), kana, token)
        # Thousands separators are part of the number.
        self.assertEqual(eiyomi.read_word("1,000th"), "ワンサウザンドス")
        self.assertEqual(eiyomi.read_word("10,000th"), "テンサウザンドス")
        # From a trillion up, digit by digit, also beyond the digits int() takes.
        self.assertEqual(eiyomi.read_ordinal("1000000000000th"), "ワン" + "ゼロ" * 11 + "ゼロス")
        self.assertTrue(eiyomi.read_ordinal("1" * 5000 + "th").endswith("ワンファースト"))
        for token in ["1", "st", "1stPlace", "1.5th", "-1st", "1,00th", "１st"]:
            self.assertIsNone(eiyomi.read_ordinal(token), token)
        with self.assertRaises(ValueError):
            eiyomi.read_ordinal(None)

    def test_titles(self):
        cases = {
            "Mr": "ミスター", "Mr.": "ミスター", "Mrs.": "ミセス", "Ms": "ミズ", "Dr.": "ドクター",
            "Prof.": "プロフェッサー", "Jr.": "ジュニア", "Sr": "シニア", "St.": "セント",
            "vs": "バーサス", "vs.": "バーサス", "etc.": "エトセトラ", "Etc": "エトセトラ",
            # A title takes 's.
            "Dr's": "ドクターズ",
            # Only a whole word is a title: in camel case, the capital only marks the part.
            "MsBuild": "エムエスビルド", "StDev": "エスティーデブ", "MrBean": "エムアールビーン",
            "timeoutMs": eiyomi.to_katakana("timeout") + "エムエス", "vsCode": "ブイエスコード",
            # A title is a capital and lowercase letters (ms is milliseconds, MRs merge
            # requests); vs and etc may be in lowercase. In capitals they are acronyms.
            "ms": "エムエス", "MRs": "エムアールズ", "vS": "ブイエス",
            "MS": "エムエス", "DR": "ディーアール", "VS": "ブイエス", "ETC": "イーティーシー",
        }
        for token, kana in cases.items():
            self.assertEqual(eiyomi.read_word(token), kana, token)
        # Only a title takes a period.
        for token in ["prize.", "MR.", "Mr..", "ms.", "MRs."]:
            with self.assertRaises(ValueError, msg=token):
                eiyomi.read_word(token)

    def test_ui(self):
        from eiyomi import ui
        rows = ui.convert("Mr. Smith won the 1st prize, a cup, on the 22nd. Dr Lee etc. ends.")["rows"]
        self.assertEqual([r["word"] for r in rows],
                         ["Mr.", "Smith", "won", "the", "1st", "prize", "a", "cup", "on", "the", "22nd",
                          "Dr", "Lee", "etc.", "ends"])
        for row in rows:
            self.assertEqual(row["default"], eiyomi.read_word(row["word"], row["next"]), row["word"])
        self.assertEqual({r["word"]: r["special"] for r in rows if r["special"]},
                         {"Mr.": "敬称・略語", "1st": "序数", "22nd": "序数", "Dr": "敬称・略語", "etc.": "敬称・略語",
                          "the": "冠詞"})
        for token in ["1st", "Mr.", "Dr's", "MrBean", "PlanA", "a"]:
            self.assertEqual(ui.explain(token)["default"], eiyomi.read_word(token), token)
        plan = ui.convert("PlanA")["rows"][0]
        self.assertEqual(plan["acronyms"], ["A"])
        # Numbers: an ordinal only as a whole, the letters after other numbers as a word.
        rows = ui.convert("the 1,000th, 1.5th and 10ms of 3GPP's 1st,2nd and １st 1st2 İzmir")["rows"]
        self.assertEqual([r["word"] for r in rows],
                         ["the", "1,000th", "and", "ms", "of", "GPP's", "1st", "2nd", "and", "zmir"])
        self.assertEqual(rows[1]["default"], "ワンサウザンドス")
        # Quotes around an ordinal; a decimal without its 0; a suffix after full-width digits.
        rows = ui.convert("the ‘21st’ and '3rd' of the .5th, ２１st. No.1st")["rows"]
        self.assertEqual([r["word"] for r in rows], ["the", "21st", "and", "3rd", "of", "the", "No", "1st"])
        self.assertEqual(ui.convert("1" * 20000)["rows"], [])
        # A title has no model units in the detail.
        self.assertEqual(ui.explain("Dr's")["parts"][0]["steps"], [])


class SuffixTest(unittest.TestCase):
    """A dictionary word plus a regular ending reads as the word plus the ending's kana."""

    # Forms whose rows were dropped from exceptions.tsv because the endings give the same
    # reading: the endings must keep giving it. (whites, absolutes, wants, debugging,
    # debugged, booleans and whiting are rows again: the model retrained on readings based
    # on the English pronunciation does not read them as the word plus the ending.)
    DROPPED_ROWS = {
        "existing": "イグジスティング", "existed": "イグジステッド", "exists": "イグジスツ",
        "developer": "デベロッパー", "developers": "デベロッパーズ", "developed": "デベロップト",
        "developing": "デベロッピング", "developments": "デベロップメンツ", "develops": "デベロップス",
        "exhibited": "エキシビテッド", "exhibiting": "エキシビティング", "exhibits": "エキシビッツ",
        "exhibitors": "エキシビターズ", "exhibitions": "エキシビションズ", "machines": "マシンズ",
        "purchased": "パーチェスト", "purchaser": "パーチェサー", "purchasers": "パーチェサーズ",
        "appreciated": "アプリシエイテッド", "appreciates": "アプリシエイツ", "appreciating": "アプリシエイティング",
        "frequencies": "フリークエンシーズ", "contains": "コンテインズ", "persuaded": "パースエーデッド",
        "persuading": "パースエーディング", "formations": "フォーメーションズ",
        "directives": "ディレクティブズ", "directions": "ディレクションズ",
        "responses": "レスポンシズ", "variously": "バリアスリー", "directed": "ダイレクテッド",
        "directing": "ダイレクティング", "directs": "ダイレクツ", "indicates": "インディケーツ",
        "indications": "インディケーションズ", "responsibilities": "レスポンシビリティーズ",
        "alternatively": "オルタナティブリー", "alternatives": "オルタナティブズ", "responds": "レスポンズ",
        "responded": "レスポンデッド", "responding": "レスポンディング", "responder": "レスポンダー",
        "responders": "レスポンダーズ", "desired": "デザイアード", "desires": "デザイアーズ",
        "desiring": "デザイアリング", "kitchens": "キッチンズ", "temperatures": "テンペラチャーズ",
        "capacities": "キャパシティーズ", "settlements": "セトルメンツ", "emergencies": "エマージェンシーズ",
        "depressions": "デプレッションズ", "evaluates": "エバリュエーツ", "evaluations": "エバリュエーションズ",
        "evaluating": "エバリュエーティング", "evaluated": "エバリュエーテッド", "resisted": "レジステッド",
        "resisting": "レジスティング", "resists": "レジスツ", "ruining": "ルイニング",
        "ruined": "ルインド", "ruins": "ルインズ", "entertains": "エンターテインズ", "exceeding": "エクシーディング",
        "exceeds": "エクシーズ", "exceeded": "エクシーデッド", "alleges": "アレッジズ", "alleged": "アレッジド",
        "storied": "ストーリード", "evenly": "イーブンリー", "averaging": "アベレージング",
        "promising": "プロミシング", "exerciser": "エクササイザー", "exercisers": "エクササイザーズ",
        "exercised": "エクササイズド", "troops": "トループス", "preferences": "プリファレンシズ",
        "strengthening": "ストレングスニング", "strengthens": "ストレングスンズ", "destroyed": "デストロイド",
        "destroys": "デストロイズ", "destroyer": "デストロイヤー", "destroyers": "デストロイヤーズ",
        "threatened": "スレッテンド", "threatens": "スレッテンズ",
        "debugger": "デバッガー", "deleted": "デリーテッド", "deployed": "デプロイド", "deployment": "デプロイメント",
        "deleting": "デリーティング",
        "deploying": "デプロイング", "deploys": "デプロイズ", "exits": "エグジッツ", "logins": "ログインズ",
        "setups": "セットアップス", "emitted": "エミッテッド", "executes": "エグゼキューツ",
        "executed": "エグゼキューテッド", "executing": "エグゼキューティング", "examples": "エグザンプルズ",
        "saved": "セーブド", "saves": "セーブズ", "daemons": "デーモンズ", "reports": "レポーツ",
        "reported": "レポーテッド", "reporting": "レポーティング", "backends": "バックエンズ",
        "decrypted": "デクリプテッド", "refactoring": "リファクタリング", "refactored": "リファクタード",
        "refactors": "リファクターズ", "disabled": "ディセーブルド", "disables": "ディセーブルズ",
        "disabling": "ディセーブリング", "debugs": "デバッグズ", "debuggers": "デバッガーズ",
        "deployments": "デプロイメンツ", "executions": "エグゼキューションズ", "enums": "イーナムズ",
        "cursors": "カーソルズ", "emitting": "エミッティング", "decrypts": "デクリプツ",
        "decrypting": "デクリプティング", "flagged": "フラグド", "flagging": "フラギング",
    }

    # Rows put back because the retrained model does not read them as the word plus the
    # ending (see the comment of DROPPED_ROWS): they must keep the reading they had.
    RESTORED_ROWS = {
        "whites": "ホワイツ", "absolutes": "アブソリューツ", "wants": "ウォンツ",
        "debugging": "デバッギング", "debugged": "デバッグド", "booleans": "ブーリアンズ",
        "whiting": "ホワイティング",
    }

    def test_restored_rows(self):
        for word, kana in self.RESTORED_ROWS.items():
            self.assertEqual(eiyomi.to_katakana(word), kana, word)
            self.assertEqual(eiyomi.read_word(word.upper() + "'S"),
                             eiyomi._attach(kana, word, "s"), word)

    def test_dropped_rows(self):
        dictionary = eiyomi._exceptions()
        for word, kana in self.DROPPED_ROWS.items():
            self.assertNotIn(word, dictionary, word)
            self.assertIsNotNone(eiyomi._derived(word), word)
            self.assertEqual(eiyomi.to_katakana(word), kana, word)
            # In capitals before 's, a form is read as a word (as the rows were), not spelled.
            self.assertEqual(eiyomi.read_word(word.upper() + "'S"),
                             eiyomi._attach(kana, word, "s"), word)

    def test_evaluate_reads_the_endings(self):
        sys.path.insert(0, str(ROOT / "tools" / "eiyomi"))
        import evaluate
        engine = Engine(JointModel.load(default_joint_path()))
        scorer = evaluate.Scorer(engine, eiyomi._exceptions())
        self.assertEqual(scorer.convert("responds", True), "レスポンズ")
        self.assertEqual(scorer.convert("responds", False), "リスポンズ")
        self.assertEqual(scorer.convert("early", True), "アーリー")

    def test_endings(self):
        cases = {
            # -s/-es after ト, ド, ス, ジ, ク・プ, th, the ン of -nt, r, and y -> ies.
            "experts": "エキスパーツ", "responds": "レスポンズ", "responses": "レスポンシズ", "alleges": "アレッジズ",
            "develops": "デベロップス", "bandwidths": "バンドウィズス", "restaurants": "レストランツ",
            "desires": "デザイアーズ", "frequencies": "フリークエンシーズ", "persuades": "パースエーズ",
            # -ed after ト・ド, a voiceless sound and r, with a dropped e and a doubled consonant.
            "evaluated": "エバリュエーテッド", "developed": "デベロップト", "desired": "デザイアード",
            "declared": "デクレアード", "scanned": "スキャンド", "popped": "ポップト",
            # -ing with a dropped e and a doubled consonant, after r, n, vowel + y and -gue.
            "persuading": "パースエーディング", "scanning": "スキャニング", "popping": "ポッピング",
            "declaring": "デクレアリング", "ruining": "ルイニング", "destroying": "デストロイング",
            "tonguing": "タンギング",
            # ッ drops before a vowel ending when the consonant is not doubled (as in
            # marketing マーケティング), and stays when it is (emitting).
            "budgeting": "バジェティング", "interpreter": "インタープリター", "emitting": "エミッティング",
            # -er(s), -ment(s), -ly (and -le -> -ly).
            "developer": "デベロッパー", "destroyer": "デストロイヤー", "scanner": "スキャナー",
            "leaders": "リーダーズ", "developments": "デベロップメンツ",
            "comfortably": "コンフォータブリー", "smoothly": "スムーズリー",
            "characteristically": "キャラクタリスティカリー",
            # The longest base: containers is container + s (コンテナー), not contain + ers.
            "containers": "コンテナーズ",
        }
        for word, kana in cases.items():
            self.assertEqual(eiyomi.to_katakana(word), kana, word)
        self.assertEqual(eiyomi._derived("containers")[:2], ("container", "s"))
        # Through an apostrophe ending and in camel case.
        self.assertEqual(eiyomi.read_word("developer's"), "デベロッパーズ")
        self.assertEqual(eiyomi.read_word("RespondsTo"), "レスポンズトゥー")

    def test_false_stems(self):
        cases = {
            # notice is in the dictionary; noticed is notice + d, not not + iced.
            "notice": "ノーティス", "noticed": "ノーティスト",
            # hanger is hang + er (ハンガー); nother is no form of another, no or not.
            "hanger": "ハンガー", "nother": "ナザー",
            # deserted is from the verb desert (ディザート), not デザート.
            "deserted": "ディザーテッド",
            # leads is from lead the verb (リード), not the metal (レッド).
            "leads": "リーズ", "leading": "リーディング",
            # The rules do not read these as base + ending, so they keep the rules' reading.
            # (listener was one of them; it is a row now: the retrained model reads it as listen + er.)
            "early": "アーリー", "government": "ガバメント",
            # A one-syllable base doubles its consonant: noted is note + d, not not + ed.
            "noted": "ノーテッド",
            # Rows flagged "no endings": content (コンテンツ), theme (テーマ), loose (ルーズ:
            # loosed is not ルーズド), his, and be (bed is not be + ed).
            "contents": "コンテンツ", "themed": "シームド", "loosed": "ルースト", "hissed": "ヒスト",
            "bed": "ベッド",
        }
        for word, kana in cases.items():
            self.assertEqual(eiyomi.to_katakana(word), kana, word)
        for word in ["nother", "deserted", "early", "government", "noted", "themed", "hissed",
                     "weed", "assed", "bed", "earring"]:
            self.assertIsNone(eiyomi._derived(word), word)
            self.assertEqual(eiyomi.to_katakana(word), eiyomi.to_katakana(word, exceptions=False), word)
        self.assertEqual(eiyomi._derived("leads")[:2], ("lead", "s"))
        self.assertEqual(eiyomi._derived("noticed")[:2], ("notice", "ed"))

    def test_candidates(self):
        from eiyomi import suffixes
        self.assertIn(("scan", "ed", suffixes.DOUBLED), suffixes.candidates("scanned"))
        self.assertNotIn(("not", "ed", suffixes.PLAIN), suffixes.candidates("noted"))
        self.assertIn(("note", "ed", suffixes.PLAIN), suffixes.candidates("noted"))
        self.assertIn(("worry", "s", suffixes.Y), suffixes.candidates("worries"))
        self.assertIn(("basic", "ly", suffixes.IC), suffixes.candidates("basically"))
        self.assertIn(("potato", "s", suffixes.PLAIN), suffixes.candidates("potatoes"))
        # A consonant + y takes -ies: companys is not company + s, boies not boy + s.
        self.assertNotIn(("company", "s", suffixes.PLAIN), suffixes.candidates("companys"))
        self.assertNotIn(("boy", "s", suffixes.Y), suffixes.candidates("boies"))
        self.assertNotIn(("deploy", "ed", suffixes.Y), suffixes.candidates("deploied"))
        # -ies is also a base in -ie + s (underlie -> underlies).
        self.assertIn(("underlie", "s", suffixes.PLAIN), suffixes.candidates("underlies"))
        # A consonant doubles after one vowel letter: earring is not ear + r + ing.
        self.assertNotIn(("ear", "ing", suffixes.DOUBLED), suffixes.candidates("earring"))
        self.assertEqual(suffixes.candidates("cat"), [])
        with self.assertRaises(ValueError):
            suffixes.attach("cat", "キャット", "ion")
        # Every ending after any reading gives katakana or None, and never raises.
        for kana in ["キャット", "ラジオ", "ン", "ワイヤー", "ア", "ッ", "ー", "ツ", "ジ"]:
            for ending in suffixes.ENDINGS:
                for change in (suffixes.PLAIN, suffixes.DOUBLED, suffixes.Y, suffixes.LE, suffixes.IC):
                    out = suffixes.attach("cat", kana, ending, change)
                    self.assertTrue(out is None or KATAKANA.fullmatch(out), (kana, ending, change, out))

    def test_not_without_the_dictionary(self):
        # The bases come from the dictionary, so exceptions=False reads with the rules alone.
        self.assertEqual(eiyomi.to_katakana("responds", exceptions=False), "リスポンズ")

    def test_bases(self):
        from eiyomi.engine import load_bases
        bases = load_bases()
        for word in ["respond", "develop", "container", "lead"]:
            self.assertIn(word, bases)
        # Function words, numbers, contractions and rows flagged "no endings".
        for word in ["a", "the", "one", "don't", "desert", "content", "his", "done", "she", "as"]:
            self.assertNotIn(word, bases)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exceptions.tsv"
            path.write_bytes("word\tkana\tnote\tflags\r\ncat\tキャット\tcommon word\r\n"
                             "dog\tドッグ\tcommon word\tno endings\r\nof\tオブ\tfunction word\r\n"
                             "bird\tバード\r\n".encode("utf-8"))
            self.assertEqual(load_bases(path), frozenset({"cat", "bird"}))
            # A row without a reading, or with flags other than "no endings", is an error.
            for bad in ["foo\n", "foo\t\tcommon word\n", "dog\tドッグ\tcommon word\tno endings \n"]:
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError, msg=bad):
                    load_bases(path)

    def test_ui(self):
        from eiyomi import ui
        row = ui.convert("responds")["rows"][0]
        self.assertEqual(row["dictionary"], [{"part": "respond + s", "kana": "レスポンズ"}])
        self.assertEqual(row["default"], "レスポンズ")
        detail = ui.explain("responds's")
        self.assertEqual(detail["parts"][0]["dictionary"], {"word": "respond + s", "kana": "レスポンズ"})
        self.assertEqual(detail["default"], eiyomi.read_word("responds's"))


class AcronymPluralTest(unittest.TestCase):
    def test_split_words(self):
        cases = {
            # Two or more capitals and s (or es after S, X, Z) are one part.
            "GPUs": ["GPUs"], "APIs": ["APIs"], "IDs": ["IDs"], "IDEs": ["IDEs"], "OSes": ["OSes"],
            "GPUsList": ["GPUs", "List"], "getURLs": ["get", "URLs"], "APIs's": ["APIs's"],
            # Is and As after an acronym before another part are words (isEnabled, asString).
            "HTTPIsEnabled": ["HTTP", "Is", "Enabled"], "URLAsString": ["URL", "As", "String"],
            # Not after one capital (As, Is and Us are words), nor before a lowercase letter
            # (split as before).
            "As": ["As"], "Is": ["Is"], "Us": ["Us"], "AIs": ["AIs"], "PDFsearch": ["PD", "Fsearch"],
            "HTMLParser": ["HTML", "Parser"],
        }
        for word, parts in cases.items():
            self.assertEqual(eiyomi.split_words(word), parts, word)

    def test_read_word(self):
        cases = {
            "GPUs": "ジーピーユーズ", "CPUs": "シーピーユーズ", "APIs": "エーピーアイズ",
            "URLs": "ユーアールエルズ", "IDs": "アイディーズ", "PCs": "ピーシーズ", "AIs": "エーアイズ",
            "IDEs": "アイディーイーズ", "SDKs": "エスディーケーズ", "OSs": "オーエスイズ", "OSes": "オーエスイズ",
            "GPUsList": "ジーピーユーズリスト", "MRs": "エムアールズ",
            "HTTPIsEnabled": "エイチティーティーピーイズ" + eiyomi.read_word("Enabled"),
            "URLAsString": "ユーアールエルアズ" + eiyomi.read_word("String"),
            # The same as 's (GPU's).
            "GPU's": "ジーピーユーズ",
            # Words, not acronyms.
            "Is": "イズ", "Us": eiyomi.to_katakana("us"), "As": eiyomi.to_katakana("as"),
        }
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_ui(self):
        from eiyomi import ui
        row = ui.convert("GPUs")["rows"][0]
        self.assertEqual((row["parts"], row["acronyms"], row["default"]), (["GPUs"], ["GPUs"], "ジーピーユーズ"))
        self.assertEqual(ui.explain("GPUsList")["default"], "ジーピーユーズリスト")


class TechnicalTermTest(unittest.TestCase):
    def test_words(self):
        cases = {"Python": "パイソン", "python": "パイソン", "Kubernetes": "クバネティス"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_a_dictionary_word_in_camel_case_is_kept_whole(self):
        cases = {"IoT": "アイオーティー", "IoT's": "アイオーティーズ", "LogIn": "ログイン", "GitLab": "ギットラボ",
                 # Only software names and technical terms: other words in camel case are
                 # several words (Go's NoBody is no body, not nobody).
                 "NoBody": "ノーボディー", "NowHere": eiyomi.read_word("Now") + eiyomi.read_word("Here"),
                 # In capitals throughout, a word is an acronym, not the dictionary word.
                 "IT": "アイティー", "US": "ユーエス", "OR": "オーアール"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)
        self.assertEqual(eiyomi.split_words("IoT"), ["IoT"])
        # Only the whole word: IoT in a longer word is split as before.
        self.assertEqual(eiyomi.split_words("IoTDevice"), ["Io", "T", "Device"])
        from eiyomi import ui
        row = ui.convert("IoT")["rows"][0]
        self.assertEqual((row["parts"], row["dictionary"], row["default"]),
                         (["IoT"], [{"part": "iot", "kana": "アイオーティー"}], "アイオーティー"))
        # The column without the dictionary splits without it (Io, T).
        self.assertEqual(row["bare"], eiyomi.to_katakana("Io", exceptions=False) + "ティー")

    def test_software_names(self):
        cases = {"Ubuntu": "ウブントゥ", "Redis": "レディス", "Nginx": "エンジンエックス", "Azure": "アジュール",
                 "Jupyter": "ジュピター", "Xcode": "エックスコード", "Nvidia": "エヌビディア",
                 # Camel case, kept whole as dictionary words.
                 "PostgreSQL": "ポストグレスキューエル", "GitLab": "ギットラボ", "TensorFlow": "テンソルフロー",
                 "OCaml": "オーキャムル", "SaaS": "サース", "OAuth": "オーオース"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)

    def test_capitals(self):
        # Rows flagged "capitals" are read from the dictionary also in capitals throughout,
        # with their endings; other words in capitals are acronyms.
        cases = {"JSON": "ジェイソン", "Json": "ジェイソン", "YAML": "ヤムル", "CUDA": "クーダ", "REST": "レスト",
                 "JSON's": "ジェイソンズ", "JSONs": "ジェイソンズ", "JSONParser": "ジェイソン" + eiyomi.read_word("Parser"),
                 # The plural is the word and s, also where the rules alone misread it.
                 "CUDAs": "クーダズ", "CRUDs": "クラッズ", "NVIDIA": "エヌビディア", "NGINX": "エンジンエックス",
                 # HTTPs is HTTPS (a dictionary word), not the plural of HTTP; RESTful is one word.
                 "HTTPs": "エイチティーティーピーエス", "HTTPsProxy": "エイチティーティーピーエス" + eiyomi.read_word("Proxy"),
                 "RESTful": "レストフル",
                 "IT": "アイティー", "US": "ユーエス", "AS": "エーエス"}
        for word, kana in cases.items():
            self.assertEqual(eiyomi.read_word(word), kana, word)
        from eiyomi import ui
        row = ui.convert("JSON")["rows"][0]
        self.assertEqual((row["acronyms"], row["dictionary"], row["default"]),
                         ([], [{"part": "json", "kana": "ジェイソン"}], "ジェイソン"))
        row = ui.convert("CUDAs")["rows"][0]
        self.assertEqual((row["acronyms"], row["dictionary"], row["default"]),
                         ([], [{"part": "cuda + s", "kana": "クーダズ"}], "クーダズ"))
        self.assertEqual(ui.explain("CUDAs")["default"], "クーダズ")
        for word in ["HTTPs", "HTTPsProxy", "FTPs"]:
            self.assertEqual(ui.convert(word)["rows"][0]["default"], eiyomi.read_word(word), word)
            self.assertEqual(ui.explain(word)["default"], eiyomi.read_word(word), word)
        self.assertEqual(ui.convert("IT")["rows"][0]["acronyms"], ["IT"])
        # Without the dictionary, JSON is an acronym.
        self.assertEqual(eiyomi._read_part("JSON", exceptions=False), "ジェーエスオーエヌ")

    def test_flags(self):
        from eiyomi.engine import load_bases, load_capitals
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exceptions.tsv"
            rows = [["json", "ジェイソン", "technical term", "capitals"],
                    ["sim", "シム", "technical term", "no endings, capitals"],
                    ["cat", "キャット", "common word"]]
            path.write_text("".join("\t".join(row) + "\n" for row in rows), encoding="utf-8")
            self.assertEqual(load_capitals(path), frozenset({"json", "sim"}))
            self.assertEqual(load_bases(path), frozenset({"json", "cat"}))
            # Flags are separated by a comma and a space, each once.
            for flags in ["capitals,no endings", "capitals, capitals", "capital"]:
                bad = "\t".join(["a", "ア", "x", flags]) + "\n"
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError, msg=bad):
                    load_capitals(path)

    def test_ver(self):
        for token in ["Ver", "Ver.", "ver", "ver."]:
            self.assertEqual(eiyomi.read_word(token), "バージョン", token)
            self.assertTrue(eiyomi.is_title(token), token)
        # In capitals it is an acronym, and in camel case the capital only marks the part.
        self.assertEqual(eiyomi.read_word("VER"), "ブイイーアール")
        self.assertFalse(eiyomi.is_title("VER."))
        self.assertEqual(eiyomi.read_word("VerUp"), eiyomi.to_katakana("Ver") + eiyomi.to_katakana("Up"))


if __name__ == "__main__":
    unittest.main()

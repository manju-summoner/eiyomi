"""A local web page for trying eiyomi: python -m eiyomi.ui [--port N] [--no-browser]

Type English text, and each word of letters, ordinal in digits (1st) or title (Mr.)
gets one row with its default reading and its reading without the dictionary; click a
row to see how the model read it, unit by unit. Standard library only; the server
listens on 127.0.0.1.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sys
from urllib.parse import parse_qs, urlparse
import webbrowser

from . import (ALONE, _THE, _capitals_word, _derived, _engine, _exceptions, _letter_a, _plural_base, _read_part,
               _spelled_base, _split_ending, _split_words, _title, _title_part, is_acronym, part_positions,
               phones as ph, read_ordinal, read_word, spell_letters, split_words, to_katakana)

# A word as eiyomi reads it: letters, with apostrophes inside (it's, don't).
_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")
# A token of the text: a number with the letters right after it, taken as a whole so that
# an ordinal is read only as a whole (1st, 1,000th; not the 5th of 1.5th), or a word with
# the period after it, which is kept only for a title or abbreviation (Mr., etc.; see
# _special). ASCII only, as eiyomi reads only A-Z.
_TOKEN = re.compile(r"(?<![0-9])[0-9](?:[0-9A-Za-z]|['’](?=[0-9A-Za-z])|(?<=[0-9])[.,](?=[0-9]))*"
                    r"|[A-Za-z]+(?:['’][A-Za-z]+)*\.?")
# What may come between a token and the next one for that to be the next word of
# read_word (the "apple", the「Apple」): spaces, quote marks and brackets, also full-width
# ones of Japanese text; not other text (the 日本語 API).
_NEXT_GAP = re.compile(r"[\s\"'“”‘’()\[\]（）「」『』【】［］]*")
_SUFFIXES = ("st", "nd", "rd", "th")
MAX_TEXT = 20_000
MAX_WORDS = 500
MAX_WORD = 200
# The largest request body accepted (MAX_TEXT characters of UTF-8 in JSON, with room to spare).
MAX_BODY = 1_000_000


@lru_cache(maxsize=50_000)
def _reading(part: str, exceptions: bool, pos: str = ALONE) -> str:
    """The reading of one camel-case part, as read_word reads it (pos: where the part is
    in its word). Cached, since the page converts the whole text again at every edit."""
    return _read_part(part, exceptions=exceptions, pos=pos)


def _special(token: str) -> tuple[str, str] | None:
    """(kind, reading) of a token read_word reads as a whole, an ordinal or a title or
    abbreviation (1st, Mr., etc.), or None. An ordinal longer than MAX_WORD is not one."""
    if len(token) <= MAX_WORD:
        ordinal = read_ordinal(token)
        if ordinal is not None:
            return "序数", ordinal
    if _WORD.fullmatch(token.removesuffix(".")) and _title(token) is not None:
        return "敬称・略語", read_word(token)
    return None


def _spelled(part: str, pos: str = ALONE) -> bool:
    """Whether read_word spells the part letter by letter (AI, AI's, GPUs, the A of PlanA;
    not HE'S, Mr)."""
    if _title_part(part, pos) is not None:
        return False
    plural = _plural_base(part)
    return (_letter_a(part, pos) or (is_acronym(part) and not _capitals_word(part))
            or _spelled_base(part) is not None or (plural is not None and not _capitals_word(plural)))


def _dictionary(part: str, pos: str = ALONE) -> tuple[str, str] | None:
    """(dictionary word, reading) of the entry read_word uses for a part: the part itself
    (don't), or the part before its apostrophe ending (does in doesn't), either of which
    may be a dictionary word plus a regular ending ("respond + s"). Acronyms and
    titles are read before the dictionary is looked at."""
    if _spelled(part, pos) or _title_part(part, pos) is not None:
        return None
    plural = _plural_base(part)
    if plural is not None:
        # The plural of a word flagged "capitals" (CUDAs): the word and s.
        return f"{plural.lower()} + s", _reading(part, True, pos)
    lower = part.lower().replace("’", "'")
    keys = [lower]
    if "'" in lower:
        base, ending = _split_ending(lower)
        keys.append(lower.replace("'", "") if ending is None else base[:-1] if ending == "t" else base)
    for key in keys:
        kana = _exceptions().get(key)
        if kana is not None:
            return key, kana
        # A dictionary word plus a regular ending (responds): shown as "respond + s".
        derived = _derived(key)
        if derived is not None:
            return f"{derived[0]} + {derived[1]}", derived[2]
    return None


def _default(part: str, pos: str = ALONE) -> str:
    """read_word's reading of a part. Without a dictionary entry it is the joint reading
    without the dictionary, so the page decodes the part once for both columns."""
    # A spelled part is read with the dictionary: without it, HTTPs (https) is the plural
    # of HTTP.
    if _dictionary(part, pos) is None and not _spelled(part, pos):
        return _reading(part, False, pos)
    return _reading(part, True, pos)


def _article(word: str, next_word: str | None) -> str | None:
    """read_word's reading of the article the before next_word (ジ or ザ), or None for
    another word or without a next word."""
    if word in _THE and next_word is not None:
        return read_word(word, next_word=next_word)
    return None


def _next_word(token: str) -> str:
    """The token as the next word of read_word: without the period that ends a sentence,
    and cut to MAX_WORD as a row is (a cut can leave an apostrophe at the end)."""
    if _special(token) is not None:
        return token
    return token.removesuffix(".")[:MAX_WORD].rstrip("'’")


def _cut_short(whole: str, end: int, cut: int | None) -> bool:
    """Whether a word that ends at end goes on past cut, where the text was cut at MAX_TEXT
    (whole is the text before the cut; cut is None, or the end of whole, where it was not
    cut): it ends at the cut and the text goes on with a letter, a digit or an
    apostrophe, or it is followed by apostrophes up to the cut and the text goes on with a
    letter or a digit (L'|Oreal). A word with a period is whole (the apple.|com, Mr.'|s)."""
    if cut is None or whole[end - 1:end] == ".":
        return False
    after = end
    while after < cut and whole[after] in "'’":
        after += 1
    if after != cut:
        return False
    return re.match(r"[0-9A-Za-z'’]" if after == end else r"[0-9A-Za-z]", whole[cut:cut + 1]) is not None


def _following(text: str, whole: str, end: int) -> str | None:
    """The next word of read_word after a token that ends at end (see _NEXT_GAP), or None.
    It is looked up only in the text that is converted (up to MAX_TEXT): where the next
    token goes on past the cut (see _cut_short), there is none (not the o of one, nor the
    L of L'Oreal)."""
    m = _TOKEN.match(text, _NEXT_GAP.match(text, end).end())
    if m is None or _cut_short(whole, m.end(), len(text)):
        return None
    return _next_word(m.group())


def _spans(text: str, whole: str | None = None) -> list[tuple[int, int, str, str | None]]:
    """(start, end, token, next word) of the tokens of the text that get a row (words,
    ordinals, titles and abbreviations). The next word is that of the article the (see
    _article), and None for other tokens: it is looked up only for the, as the page
    converts the whole text at every edit. whole is the text before it was cut at
    MAX_TEXT (see _following)."""
    if whole is None:
        whole = text
    spans = []
    for m in _TOKEN.finditer(text):
        token = m.group()
        start = m.start()
        if token[0].isdigit():
            # A number after a period that does not follow a word is a decimal without
            # its 0 (the .5th percentile), not an ordinal; after a word it is (No.1st).
            decimal = start > 0 and text[start - 1] == "." and not (start > 1 and text[start - 2].isalnum())
            if not decimal and _special(token) is not None:
                spans.append((start, m.end(), token, None))
                continue
            # Not an ordinal (1.5th, 1st2, 3GPP's): digits are not read, and the letters
            # in it are words (the ms of 10ms, GPP's), except an ordinal suffix alone. The
            # word at the end of the token is followed by the next token (2The Apples).
            spans += [(start + w.start(), start + w.end(), w.group(),
                       _following(text, whole, m.end()) if w.end() == len(token) and w.group() in _THE else None)
                      for w in _WORD.finditer(token) if w.group().lower() not in _SUFFIXES]
            continue
        # An ordinal suffix after other digits (full-width ２１st) is not a word either.
        if token.rstrip(".").lower() in _SUFFIXES and start > 0 and text[start - 1].isdigit():
            continue
        # The period stays only after a title or abbreviation (Mr.); after other words
        # it ends the sentence, and the next token is not the next word of this sentence.
        if token.endswith(".") and _special(token) is None:
            spans.append((start, m.end() - 1, token[:-1], None))
            continue
        spans.append((start, m.end(), token, _following(text, whole, m.end()) if token in _THE else None))
    return spans


def convert(text: str) -> dict:
    """One row per word in the text, the text with the words replaced by their default
    readings ("text"), and notices of what was left out."""
    notices = []
    # The converted text keeps what is past the limit, unconverted.
    whole = text
    if len(text) > MAX_TEXT:
        notices.append(f"入力が長いので、先頭の {MAX_TEXT:,} 文字だけを変換しています")
        text = text[:MAX_TEXT]
    spans = _spans(text, whole)
    if len(spans) > MAX_WORDS:
        notices.append(f"語が多いので、先頭の {MAX_WORDS} 語だけを変換しています")
    rows = []
    for _, _, word, next_word in spans[:MAX_WORDS]:
        shortened = len(word) > MAX_WORD
        special = _special(word)
        if special is not None:
            kind, kana = special
            rows.append({"word": word, "next": None, "shortened": False, "default": kana,
                         "bare": kana, "dictionary": [],
                         "parts": [word], "acronyms": [], "special": kind})
            continue
        # The next word is kept only where it changes the reading (the), so that the rows
        # of another word are the same row for the page whatever follows them.
        article = _article(word, next_word)
        if article is not None:
            # Read by the next word, not by the dictionary entry (ザ).
            rows.append({"word": word, "next": next_word, "shortened": False, "default": article,
                         "bare": _reading(word, False), "dictionary": [],
                         "parts": [word], "acronyms": [], "special": "冠詞"})
            continue
        # A cut can leave an apostrophe at the end, which is not part of a word.
        word = word[:MAX_WORD].rstrip("'’")
        parts = split_words(word)
        positions = part_positions(parts)
        both = list(zip(parts, positions))
        # The column without the dictionary splits without it too (IoT: Io, T).
        bare = _split_words(word, exceptions=False)
        bare_both = list(zip(bare, part_positions(bare)))
        dictionary = [{"part": hit[0], "kana": hit[1]} for p, q in both if (hit := _dictionary(p, q)) is not None]
        rows.append({
            "word": word,
            "next": None,
            "shortened": shortened,
            # The same as read_word(word), from the cached readings.
            "default": "".join(_default(p, q) for p, q in both),
            "bare": "".join(_reading(p, False, q) for p, q in bare_both),
            "dictionary": dictionary,
            "parts": parts,
            "acronyms": [p for p, q in both if _spelled(p, q)],
            "special": "敬称・略語" if any(_title_part(p, q) is not None for p, q in both) else None,
        })
    if any(row["shortened"] for row in rows):
        notices.append(f"{MAX_WORD} 文字を超える語は、先頭の {MAX_WORD} 文字だけを読んでいます")
    cut = len(text) if len(whole) > MAX_TEXT else None
    return {"rows": rows, "text": _replace(whole, spans, rows, cut), "notices": notices}


def _replace(text: str, spans: list[tuple[int, int, str, str | None]], rows: list[dict],
             cut: int | None = None) -> str:
    """The text with the token of each row replaced by its default reading ("this is a
    pen" -> "ディス イズ ア ペン"); the rest of the text, the words after the rows and the
    text past MAX_TEXT are kept as they are, as are the letters past MAX_WORD of a word,
    which are not read (the row's word is the part that is read). cut is where the text
    was cut at MAX_TEXT: a word that goes on past it (see _cut_short) is kept as it is too."""
    pieces = []
    last = 0
    for (start, end, _, _), row in zip(spans, rows):
        if _cut_short(text, end, cut):
            break
        pieces += [text[last:start], row["default"]]
        last = start + len(row["word"])
    pieces.append(text[last:])
    return "".join(pieces)


def _rule_info(rule) -> dict | None:
    if rule is None:
        return None
    return {"chunk": rule.chunk, "out": rule.out, "left": rule.left, "right": rule.right,
            "src": rule.src, "note": rule.note}


def explain(word: str, next_word: str | None = None) -> dict:
    """How the model read each camel-case part of a word, unit by unit. next_word is the
    word after it, by which the article the is read (see convert)."""
    engine = _engine()
    special = _special(word)
    if special is not None:
        kind, kana = special
        return {"word": word, "default": kana, "parts": [{
            "part": word, "acronym": False, "spelled": kana, "dictionary": None, "ending": None,
            "rules": kana, "fallback": False, "steps": [], "special": kind}]}
    word = word[:MAX_WORD].rstrip("'’")
    parts = []
    names = split_words(word)
    positions = part_positions(names)
    for part, pos in zip(names, positions):
        lower = part.lower().replace("’", "'")
        title = _title_part(part, pos)
        # The letters the model reads: the part before an apostrophe ending ('s, n't),
        # or the whole part without its apostrophes.
        ending = None
        stem = lower.replace("'", "")
        if "'" in lower:
            base, ending = _split_ending(lower)
            if ending is not None:
                stem = (base[:-1] if ending == "t" else base).replace("'", "")
        steps = []
        # A title is not read by the model, so it has no units to show.
        if title is None:
            for step in engine.joint_steps(stem):
                steps.append({
                    "unit": step.unit,
                    "model": " ".join(step.model),
                    "phones": " ".join(step.phones),
                    # The kana of the unit's phones alone; joined with the units around it,
                    # the reading can differ (a consonant takes the next vowel, ッ and ー
                    # depend on the neighbours).
                    "kana": ph.compose(step.phones),
                    "how": step.how, "rule": _rule_info(step.rule),
                })
        hit = _dictionary(part, pos)
        spelled = _spelled(part, pos)
        # The same as to_katakana(part, exceptions=False): the cached reading, except for
        # a spelled part, which read_word does not convert, and a title, which is read the
        # same with or without the dictionary.
        spelled_without_dictionary = title is None and (
            _letter_a(part, pos) or is_acronym(part) or _spelled_base(part, exceptions=False) is not None
            or _plural_base(part, exceptions=False) is not None)
        rules = (title if title is not None
                 else to_katakana(part, exceptions=False) if spelled_without_dictionary
                 else _reading(part, False, pos))
        parts.append({
            "part": part,
            "acronym": spelled,
            "special": "敬称・略語" if title is not None else None,
            "spelled": _reading(part, False, pos) if spelled else spell_letters(part),
            "dictionary": {"word": hit[0], "kana": hit[1]} if hit else None,
            # No ending is added when the whole part is a dictionary word (DON'T), nor
            # shown for a title, whose reading already has it (Dr's).
            "ending": (("n't" if ending == "t" else "'" + ending)
                       if ending and title is None and not (hit and hit[0] == lower) else None),
            "rules": rules,
            # The phones give no katakana, so the word is spelled letter by letter.
            "fallback": title is None and not ph.compose([p for s in steps for p in s["phones"].split()]),
            "steps": steps,
        })
    article = _article(word, next_word)
    if article is not None:
        # Read by the next word, not by the dictionary entry (ザ); the units are still the
        # model's reading of the word, which the column without the dictionary shows.
        try:
            next_kana = read_word(next_word)
        except ValueError:
            next_kana = None
        parts[0].update(special="冠詞", dictionary=None)
        return {"word": word, "default": article, "next": {"word": next_word, "kana": next_kana}, "parts": parts}
    return {"word": word,
            "default": "".join(_default(p["part"], q) for p, q in zip(parts, positions)), "parts": parts}


class Handler(BaseHTTPRequestHandler):
    # Seconds a connection may stay idle before its thread gives up on it.
    timeout = 30

    def _host_ok(self) -> bool:
        """Only requests addressed to this server by its local name are answered, so a
        page on another site cannot reach it through DNS rebinding."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            # Browsers leave out the default port.
            hosts |= {"127.0.0.1", "localhost"}
        if self.headers.get("Host", "") in hosts:
            return True
        self._send(403, "text/plain; charset=utf-8", b"forbidden host")
        return False

    def do_GET(self) -> None:  # noqa: N802 (the name is fixed by http.server)
        if not self._host_ok():
            return
        url = urlparse(self.path)
        if url.path == "/":
            page = PAGE.replace("__MAX_TEXT__", str(MAX_TEXT))
            self._send(200, "text/html; charset=utf-8", page.encode("utf-8"))
        elif url.path == "/api/explain":
            query = parse_qs(url.query)
            word = query.get("word", [""])[0]
            # The next word of the row (see convert), absent for a row without one.
            next_word = query.get("next", [None])[0]
            if not (_WORD.fullmatch(word) or _special(word) is not None):
                self._json({"error": "expected a word of letters A-Z, an ordinal (1st) or a title (Mr.)"}, 400)
            else:
                self._api(lambda w: explain(w, None if next_word is None else _next_word(next_word)), word)
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found")

    def do_POST(self) -> None:  # noqa: N802
        # The text goes in the body: in a query string, a long text exceeds the
        # request line limit of http.server.
        if not self._host_ok():
            return
        if urlparse(self.path).path != "/api/convert":
            self._send(404, "text/plain; charset=utf-8", b"not found")
            return
        # Requiring JSON makes a cross-site fetch need a preflight, which this server refuses.
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            self._json({"error": "Content-Type must be application/json"}, 415)
            return
        length_header = self.headers.get("Content-Length", "")
        if not (length_header.isascii() and length_header.isdigit()):
            self._json({"error": "Content-Length is required"}, 411)
            return
        length = int(length_header)
        if length > MAX_BODY:
            self.close_connection = True
            self._json({"error": f"the request is larger than {MAX_BODY} bytes"}, 413)
            return
        try:
            text = json.loads(self.rfile.read(length).decode("utf-8"))["text"]
            if not isinstance(text, str):
                raise TypeError("text must be a string")
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            self._json({"error": f"bad request: {e}"}, 400)
            return
        self._api(convert, text)

    def _api(self, func, arg) -> None:
        try:
            data = func(arg)
        except Exception as e:  # noqa: BLE001 (the page shows the error instead of a dropped connection)
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)
            return
        self._json(data)

    def _json(self, data: dict, status: int = 200) -> None:
        # The converted text keeps the input as it is, which may have a lone surrogate
        # (JSON accepts "\ud800"): it cannot be encoded in UTF-8, so it becomes "?".
        body = json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")
        self._send(status, "application/json; charset=utf-8", body)

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


class Server(ThreadingHTTPServer):
    # A thread per connection, so a connection the browser opens ahead and leaves idle
    # does not hold up the others.
    daemon_threads = True
    # On Windows, SO_REUSEADDR lets a second server bind a port that is in use.
    allow_reuse_address = sys.platform != "win32"


def make_server(port: int = 0) -> Server:
    """A server on 127.0.0.1 (port 0 picks a free port)."""
    return Server(("127.0.0.1", port), Handler)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="A local web page for trying eiyomi.")
    parser.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free port)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        server = make_server(args.port)
    except OSError as e:
        # On Windows, ports reserved by the system also fail here (WinError 10013).
        parser.exit(1, f"eiyomi: cannot listen on 127.0.0.1:{args.port} ({e}); "
                       "try another --port, or leave it out to use a free port\n")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"eiyomi: {url}  (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


PAGE = r"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>eiyomi</title>
<style>
:root {
  --bg: #f7f7f5; --panel: #ffffff; --text: #1d1d1f; --muted: #6b6b70; --line: #e2e2e0;
  --accent: #2f6fde; --diff: #fff1cc; --diff-text: #7a5300; --select: #e8f0fe;
  --override: #e5f4ea; --override-text: #1d6b39; --unseen: #fde8e8; --unseen-text: #9b1c1c;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #18181a; --panel: #222225; --text: #ececee; --muted: #9a9aa2; --line: #36363a;
    --accent: #7aa7ff; --diff: #4a3b12; --diff-text: #ffd779; --select: #2a3550;
    --override: #1e3b2a; --override-text: #8fe0ad; --unseen: #4a2222; --unseen-text: #ffb4b4;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 15px/1.6 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", "Yu Gothic UI", "Meiryo", sans-serif; }
main { max-width: 1480px; margin: 0 auto; padding: 20px 16px 40px; }
h1 { font-size: 20px; margin: 0 0 4px; }
.lead { color: var(--muted); margin: 0 0 14px; font-size: 13px; }
textarea { width: 100%; min-height: 84px; padding: 10px 12px; font: inherit; color: inherit;
  background: var(--panel); border: 1px solid var(--line); border-radius: 8px; resize: vertical; }
textarea:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin: 10px 0; color: var(--muted); font-size: 12px; }
.swatch { display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -2px; margin-right: 4px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { padding: 6px 10px; text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }
th { font-size: 12px; color: var(--muted); font-weight: 600; position: sticky; top: 0; background: var(--panel); }
tbody tr { cursor: pointer; }
tbody tr:hover { background: var(--select); }
tbody tr:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
tbody tr.selected { background: var(--select); box-shadow: inset 3px 0 0 var(--accent); }
td.word { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; }
td.default { font-weight: 600; }
/* A very long word (up to 200 letters) wraps instead of pushing the other columns away. */
td { max-width: 22em; white-space: normal; overflow-wrap: anywhere; }
td.tags { white-space: normal; min-width: 140px; }
td.diff { background: var(--diff); color: var(--diff-text); }
.tag { display: inline-block; font-size: 11px; padding: 0 6px; border-radius: 9px; border: 1px solid var(--line);
  color: var(--muted); margin-right: 4px; }
.empty { padding: 18px; color: var(--muted); }
#detail { margin-top: 16px; padding: 14px 16px; }
#detail h2 { font-size: 16px; margin: 0 0 8px; }
.part { margin: 12px 0 4px; }
.part h3 { font-size: 14px; margin: 0 0 6px; }
.facts { display: grid; grid-template-columns: max-content 1fr; gap: 2px 14px; font-size: 13px; margin-bottom: 8px; }
.facts dt { color: var(--muted); }
.facts dd { margin: 0; }
.units td { font-size: 13px; vertical-align: top; }
.mono { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; }
tr.override td.how { background: var(--override); color: var(--override-text); }
tr.covered td.how { background: var(--override); color: var(--override-text); opacity: .75; }
tr.unseen td.how { background: var(--unseen); color: var(--unseen-text); }
.note { color: var(--muted); font-size: 12px; white-space: normal; }
.warn { color: var(--unseen-text); font-size: 13px; }
.output { margin: 10px 0; padding: 10px 12px; }
.output-head { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  color: var(--muted); font-size: 12px; margin-bottom: 4px; }
.output-head button { font: inherit; color: inherit; background: var(--bg); border: 1px solid var(--line);
  border-radius: 6px; padding: 2px 10px; cursor: pointer; }
.output-head button:hover:enabled { border-color: var(--accent); }
.output-head button:disabled { opacity: .5; cursor: default; }
#converted { white-space: pre-wrap; overflow-wrap: anywhere; min-height: 1.6em; }
</style>
</head>
<body>
<main>
  <h1>eiyomi</h1>
  <p class="lead">英語の綴りからカタカナの読みを返します。英字の並びを 1 語として、語ごとに辞書ありと辞書なしの読みを並べます。行をクリックすると、モデルが綴りの単位ごとにどう読んだかを表示します。</p>
  <textarea id="text" spellcheck="false" placeholder="英文を入力（例: This library can convert English text into Japanese Katakana.）">This library can convert English text into Japanese Katakana.</textarea>
  <div class="card output">
    <div class="output-head"><span>変換後のテキスト（語を既定の読みに置き換えたもの）</span><button id="copy" type="button">コピー</button></div>
    <div id="converted"></div>
  </div>
  <div class="legend">
    <span><span class="swatch" style="background:var(--diff)"></span>既定の読みと違う</span>
    <span>既定の読みは辞書あり</span>
  </div>
  <div class="card"><div id="table"></div></div>
  <div id="detail" class="card" hidden></div>
</main>
<script>
const $ = (id) => document.getElementById(id);
const MAX_TEXT = __MAX_TEXT__;
const HOW_LABEL = { model: "モデル", unseen: "未知の単位（手書きのルール）", override: "上書きのルール", covered: "上書きのルールの範囲" };
const SRC_LABEL = { phonics: "phonics", loanword: "loanword", tuned: "tuned" };
let selected = null;
let timer = null;
let seq = 0;

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else e.setAttribute(k, v);
  }
  for (const c of children) e.append(c instanceof Node ? c : document.createTextNode(c ?? ""));
  return e;
}

async function getJson(url, options) {
  let res;
  try {
    res = await fetch(url, options);
  } catch (e) {
    throw new Error("サーバーに接続できません（python -m eiyomi.ui が終了していないか確かめてください）");
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (!res.ok || data === null) throw new Error((data && data.error) || ("HTTP " + res.status));
  return data;
}

async function refresh() {
  const mine = ++seq;
  const text = $("text").value;
  // Past the limit is enough for the server to say the text was cut, and keeps a huge
  // paste under the request size limit. slice counts UTF-16 units and the server counts
  // characters, so twice the limit still holds MAX_TEXT + 1 characters.
  let sent = text.slice(0, 2 * MAX_TEXT + 2);
  // Not between the two halves of a surrogate pair, which would each become "?".
  if (sent.length < text.length && /[\ud800-\udbff]$/.test(sent)) sent = sent.slice(0, -1);
  let data;
  try {
    data = await getJson("/api/convert", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: sent }),
    });
  } catch (e) {
    if (mine === seq) {
      closeDetail();
      $("converted").textContent = "";
      $("table").replaceChildren(el("div", { class: "empty warn" }, "変換できませんでした: " + e.message));
    }
    return;
  }
  if (mine !== seq) return;
  // The text that was not sent is kept unconverted, as the server keeps what is past MAX_TEXT.
  $("converted").textContent = data.text + text.slice(sent.length);
  $("copy").disabled = false;
  renderTable(data);
}

async function copyConverted() {
  const button = $("copy");
  try {
    await navigator.clipboard.writeText($("converted").textContent);
    button.textContent = "コピーしました";
  } catch (e) {
    button.textContent = "コピーできませんでした";
  }
  setTimeout(() => { button.textContent = "コピー"; }, 1500);
}

function closeDetail() {
  selected = null;
  $("detail").hidden = true;
  $("detail").replaceChildren();
}

function renderTable(data) {
  const box = $("table");
  box.replaceChildren();
  for (const n of data.notices) box.append(el("div", { class: "empty warn" }, n));
  if (selected !== null && !data.rows.some((row) => rowKey(row) === selected)) closeDetail();
  if (!data.rows.length) {
    box.append(el("div", { class: "empty" }, "英字の語がありません"));
    return;
  }
  const head = el("tr", {}, el("th", {}, "語"), el("th", {}, "既定の読み"),
    el("th", {}, "辞書なし"), el("th", {}, "辞書"), el("th", {}, "印"));
  const body = el("tbody");
  data.rows.forEach((row) => {
    const tr = el("tr", {}, el("td", { class: "word" }, row.word), el("td", { class: "default" }, row.default));
    tr.append(el("td", { class: row.bare === row.default ? "" : "diff" }, row.bare));
    tr.append(el("td", {}, row.dictionary.map((d) => (row.parts.length > 1 || d.part !== row.word.toLowerCase().replace(/’/g, "'") ? d.part + ": " : "") + d.kana).join(" / ")));
    const tags = el("td", { class: "tags" });
    if (row.parts.length > 1) tags.append(el("span", { class: "tag" }, "分割 " + row.parts.join(" | ")));
    if (row.acronyms.length) tags.append(el("span", { class: "tag" }, "頭字語 " + row.acronyms.join(" ")));
    if (row.shortened) tags.append(el("span", { class: "tag" }, "先頭だけ"));
    if (row.special) tags.append(el("span", { class: "tag" }, row.special));
    tr.append(tags);
    if (rowKey(row) === selected) tr.classList.add("selected");
    // Rows can be reached with Tab and opened with Enter or Space, as well as clicked.
    tr.tabIndex = 0;
    tr.addEventListener("click", () => select(row, tr));
    tr.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(row, tr); }
    });
    body.append(tr);
  });
  box.append(el("table", {}, el("thead", {}, head), body));
}

// A row is told apart by its word and the next word, by which the is read (the apple, the one).
function rowKey(row) {
  return JSON.stringify([row.word, row.next]);
}

async function select(row, tr) {
  const key = rowKey(row);
  selected = key;
  document.querySelectorAll("tbody tr.selected").forEach((r) => r.classList.remove("selected"));
  tr.classList.add("selected");
  let data;
  try {
    data = await getJson("/api/explain?word=" + encodeURIComponent(row.word)
      + (row.next === null ? "" : "&next=" + encodeURIComponent(row.next)));
  } catch (e) {
    if (selected === key) {
      $("detail").hidden = false;
      $("detail").replaceChildren(el("p", { class: "warn" }, "内訳を出せませんでした: " + e.message));
    }
    return;
  }
  // A later click, or an edit that removed the word, wins over this response.
  if (selected === key) renderDetail(data);
}

function renderDetail(data) {
  const box = $("detail");
  box.hidden = false;
  box.replaceChildren(el("h2", {}, "内訳: " + data.word + " → " + data.default));
  for (const part of data.parts) {
    const sec = el("div", { class: "part" });
    if (data.parts.length > 1) sec.append(el("h3", {}, part.part));
    const facts = el("dl", { class: "facts" });
    const fact = (k, v) => facts.append(el("dt", {}, k), el("dd", {}, v));
    // The article the is read by the next word; the rules give the reading of a title.
    if (part.special) fact("読み", part.special + "として読みます: " + (data.next ? data.default : part.rules));
    if (data.next) fact("次の語", data.next.word + (data.next.kana === null ? "（読めない語なので ザ）" : "（" + data.next.kana + "）"));
    if (part.acronym) fact("読み", "頭字語として 1 文字ずつ: " + part.spelled);
    if (part.ending) fact("語尾", part.ending + " を付けて読みます（下の内訳は語尾の前の部分）");
    if (part.dictionary) fact("辞書", (part.dictionary.word === part.part.toLowerCase() ? "" : part.dictionary.word + " → ") + part.dictionary.kana + "（既定の読みはこちら）");
    fact("ルールの読み", part.rules + (part.fallback ? "（音素からカナにならないので 1 文字ずつ読みました）" : ""));
    sec.append(facts);
    if (part.steps.length) {
      const head = el("tr", {}, el("th", {}, "単位"), el("th", {}, "モデルの音素"), el("th", {}, "使った音素"),
        el("th", {}, "カナ（この単位だけ）"), el("th", {}, "どこから"), el("th", {}, "ルール"));
      const body = el("tbody");
      for (const s of part.steps) {
        const rule = s.rule;
        const ruleCell = el("td");
        if (rule && s.how === "override") {
          ruleCell.append(el("span", { class: "mono" }, rule.chunk + " → " + (rule.out || "(無音)")),
            " ", el("span", { class: "tag" }, SRC_LABEL[rule.src]),
            ...(rule.left || rule.right ? [" ", el("span", { class: "note mono" }, "左 " + (rule.left || "-") + " / 右 " + (rule.right || "-"))] : []),
            ...(rule.note ? [el("div", { class: "note" }, rule.note)] : []));
        }
        body.append(el("tr", { class: s.how },
          el("td", { class: "mono" }, s.unit), el("td", { class: "mono" }, s.how === "unseen" ? "—" : (s.model || "(無音)")),
          el("td", { class: "mono" }, s.how === "covered" ? "—" : (s.phones || "(無音)")), el("td", {}, s.kana),
          el("td", { class: "how" }, HOW_LABEL[s.how]), ruleCell));
      }
      sec.append(el("div", { class: "card" }, el("table", { class: "units" }, el("thead", {}, head), body)),
        el("p", { class: "note" }, "カナは単位の音素だけから作ったものです。前後の単位とつなげると、子音が次の母音と合わさったり、ッ・ー が付いたりして、読みが変わることがあります。"));
    }
    box.append(sec);
  }
}

$("text").addEventListener("input", () => {
  // The converted text shown is of the text before the edit until the new one comes, and
  // a conversion of the text before the edit that ends meanwhile is not shown.
  seq++;
  $("copy").disabled = true;
  clearTimeout(timer);
  timer = setTimeout(refresh, 150);
});
$("copy").addEventListener("click", copyConverted);
$("copy").disabled = true;
refresh();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()

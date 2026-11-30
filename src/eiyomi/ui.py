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

from . import (ALONE, _capitals_word, _derived, _engine, _exceptions, _letter_a, _plural_base, _read_part,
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


def _spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, token) of the tokens of the text that get a row: words, ordinals,
    titles and abbreviations."""
    spans = []
    for m in _TOKEN.finditer(text):
        token = m.group()
        start = m.start()
        if token[0].isdigit():
            # A number after a period that does not follow a word is a decimal without
            # its 0 (the .5th percentile), not an ordinal; after a word it is (No.1st).
            decimal = start > 0 and text[start - 1] == "." and not (start > 1 and text[start - 2].isalnum())
            if not decimal and _special(token) is not None:
                spans.append((start, m.end(), token))
                continue
            # Not an ordinal (1.5th, 1st2, 3GPP's): digits are not read, and the letters
            # in it are words (the ms of 10ms, GPP's), except an ordinal suffix alone.
            spans += [(start + w.start(), start + w.end(), w.group()) for w in _WORD.finditer(token)
                      if w.group().lower() not in _SUFFIXES]
            continue
        # An ordinal suffix after other digits (full-width ２１st) is not a word either.
        if token.rstrip(".").lower() in _SUFFIXES and start > 0 and text[start - 1].isdigit():
            continue
        # The period stays only after a title or abbreviation (Mr.); after other words
        # it ends the sentence.
        if token.endswith(".") and _special(token) is None:
            token = token[:-1]
        spans.append((start, start + len(token), token))
    return spans


def _words(text: str) -> list[str]:
    """The tokens of the text that get a row: words, ordinals, titles and abbreviations."""
    return [token for _, _, token in _spans(text)]


def convert(text: str) -> dict:
    """One row per word in the text, the text with the words replaced by their default
    readings ("text"), and notices of what was left out."""
    notices = []
    # The converted text keeps what is past the limit, unconverted.
    whole = text
    if len(text) > MAX_TEXT:
        notices.append(f"入力が長いので、先頭の {MAX_TEXT:,} 文字だけを変換しています")
        text = text[:MAX_TEXT]
    spans = _spans(text)
    words = [token for _, _, token in spans]
    if len(words) > MAX_WORDS:
        notices.append(f"語が多いので、先頭の {MAX_WORDS} 語だけを変換しています")
    rows = []
    for word in words[:MAX_WORDS]:
        shortened = len(word) > MAX_WORD
        special = _special(word)
        if special is not None:
            kind, kana = special
            rows.append({"word": word, "shortened": False, "default": kana,
                         "bare": kana, "dictionary": [],
                         "parts": [word], "acronyms": [], "special": kind})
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


def _replace(text: str, spans: list[tuple[int, int, str]], rows: list[dict], cut: int | None = None) -> str:
    """The text with the token of each row replaced by its default reading ("this is a
    pen" -> "ディス イズ ア ペン"); the rest of the text, the words after the rows and the
    text past MAX_TEXT are kept as they are, as are the letters past MAX_WORD of a word,
    which are not read (the row's word is the part that is read). cut is where the text
    was cut at MAX_TEXT: a word that goes on past it is kept as it is too."""
    pieces = []
    last = 0
    for (start, end, _), row in zip(spans, rows):
        if end == cut and re.match(r"[0-9A-Za-z'’]", text[end:end + 1]):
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


def explain(word: str) -> dict:
    """How the model read each camel-case part of a word, unit by unit."""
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
            word = parse_qs(url.query).get("word", [""])[0]
            if not (_WORD.fullmatch(word) or _special(word) is not None):
                self._json({"error": "expected a word of letters A-Z, an ordinal (1st) or a title (Mr.)"}, 400)
            else:
                self._api(explain, word)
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
  if (selected !== null && !data.rows.some((row) => row.word === selected)) closeDetail();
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
    if (row.word === selected) tr.classList.add("selected");
    // Rows can be reached with Tab and opened with Enter or Space, as well as clicked.
    tr.tabIndex = 0;
    tr.addEventListener("click", () => select(row.word, tr));
    tr.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(row.word, tr); }
    });
    body.append(tr);
  });
  box.append(el("table", {}, el("thead", {}, head), body));
}

async function select(word, tr) {
  selected = word;
  document.querySelectorAll("tbody tr.selected").forEach((r) => r.classList.remove("selected"));
  tr.classList.add("selected");
  let data;
  try {
    data = await getJson("/api/explain?word=" + encodeURIComponent(word));
  } catch (e) {
    if (selected === word) {
      $("detail").hidden = false;
      $("detail").replaceChildren(el("p", { class: "warn" }, "内訳を出せませんでした: " + e.message));
    }
    return;
  }
  // A later click, or an edit that removed the word, wins over this response.
  if (selected === word) renderDetail(data);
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
    if (part.special) fact("読み", part.special + "として読みます: " + part.rules);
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

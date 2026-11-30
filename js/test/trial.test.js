// The demo page (js/demo/trial.js) against the Python trial page (src/eiyomi/ui.py): what
// golden_trial.py writes for convert and explain. EIYOMI_PYTHON is the Python to run
// (python by default).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { MAX_TEXT, Trial } from "../demo/trial.js";
import { loadEiyomi } from "../src/eiyomi.js";

const ROOT = fileURLToPath(new URL("../../", import.meta.url));

function golden() {
  const dir = mkdtempSync(join(tmpdir(), "eiyomi-trial-"));
  try {
    const out = join(dir, "trial.json");
    const run = spawnSync(process.env.EIYOMI_PYTHON || "python", [join(ROOT, "js", "test", "golden_trial.py"), out],
      { cwd: ROOT, encoding: "utf8" });
    if (run.error) throw run.error;
    if (run.status !== 0) throw new Error(`golden_trial.py failed (${run.status}): ${run.stderr}`);
    return JSON.parse(readFileSync(out, "utf8"));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("the demo page shows what the Python trial page shows", async () => {
  const want = golden();
  const trial = new Trial(await loadEiyomi());
  // Both read src/eiyomi/hand_rules.tsv: all the columns, also the source and note the
  // detail shows, are read the same.
  assert.deepEqual(trial.eiyomi._engine.rules.map((r) => [r.chunk, r.out, r.left, r.right, r.override, r.src, r.note]),
    want.rules);
  assert.ok(want.convert.length > 50 && want.explain.length > 500);
  for (const [text, data] of want.convert) {
    assert.deepEqual(trial.convert(text), data, `convert(${JSON.stringify(text.slice(0, 80))})`);
  }
  for (const [[word, next], data] of want.explain) {
    assert.deepEqual(trial.explain(word, next), data, `explain(${JSON.stringify(word)}, ${JSON.stringify(next)})`);
  }
  // Rows of the article the read by the next word, both ジ and ザ, are among those compared.
  const the = want.convert.flatMap(([, data]) => data.rows).filter((row) => row.next !== null);
  assert.ok(the.some((row) => row.default === "ジ") && the.some((row) => row.default === "ザ"));
});

test("the converted text replaces the words by their readings", async () => {
  const trial = new Trial(await loadEiyomi());
  assert.equal(trial.convert("this is a pen").text, "ディス イズ ア ペン");
  assert.equal(trial.convert("これはpenです。").text, "これはペンです。");
});

test("a word followed by apostrophes up to MAX_TEXT goes on past it", async () => {
  const trial = new Trial(await loadEiyomi());
  const at = (n, s) => " ".repeat(MAX_TEXT - n) + s;
  // The L of L'Oreal is not the next word of the, nor converted (| is the cut).
  const cases = [
    [at(6, "the L'Oreal is"), null, "ザ", "ザ L'Oreal is"], // the L'|Oreal is
    [at(6, "the L’Oreal is"), null, "ザ", "ザ L’Oreal is"],
    [at(7, "the L''Oreal is"), null, "ザ", "ザ L''Oreal is"],
    [at(6, "the L'3 is"), null, "ザ", "ザ L'3 is"],
    [at(4, "the's apple"), null, "ザ", "the's apple"], // the'|s apple
    // A closing quote mark and a space after the cut do not.
    [at(7, "the 'L' is"), "L", "ジ", "ジ 'エル' is"], // the 'L'| is
    // Nor a word with a period.
    [at(8, "the Mr.'Jones"), "Mr.", "ザ", "ザ ミスター'Jones"],
    [at(9, "the etc.'s"), "etc.", "ジ", "ジ エトセトラ's"],
  ];
  for (const [text, next, kana, end] of cases) {
    assert.ok("'’".includes(text[MAX_TEXT - 1]), text.slice(-12));
    const data = trial.convert(text);
    assert.deepEqual([data.rows[0].word, data.rows[0].next, data.rows[0].default], ["the", next, kana], end);
    assert.ok(data.text.endsWith(" " + end), end);
  }
  assert.ok(trial.convert(at(4, "pen's pen")).text.endsWith(" pen's pen"));
  // Without a cut, apostrophes at the end of the text are not part of a word.
  const row = trial.convert("the L'").rows[0];
  assert.deepEqual([row.next, row.default], ["L", "ジ"]);
});

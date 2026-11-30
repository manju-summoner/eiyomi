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

import { Trial } from "../demo/trial.js";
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

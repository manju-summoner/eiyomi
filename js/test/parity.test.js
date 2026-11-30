// The readings of the Python eiyomi, written by csharp/Eiyomi.Tests/golden.py (the same
// file the C# tests compare against), against the JavaScript version. golden.py takes a
// few minutes; set EIYOMI_GOLDEN_QUICK=1 for a sample, or EIYOMI_GOLDEN_FILE to a file
// golden.py wrote to use it as is. EIYOMI_PYTHON is the Python to run (python by default).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { loadEiyomi } from "../src/eiyomi.js";

const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const ERROR = "!error";
const LETTERS = /^[A-Za-z]+$/;

function goldenLines() {
  const given = process.env.EIYOMI_GOLDEN_FILE;
  if (given) return readFileSync(given, "utf8").split("\n").filter((l) => l.length > 0);
  const dir = mkdtempSync(join(tmpdir(), "eiyomi-golden-"));
  try {
    const out = join(dir, "golden.jsonl");
    const args = [join(ROOT, "csharp", "Eiyomi.Tests", "golden.py"), out];
    if (process.env.EIYOMI_GOLDEN_QUICK === "1") args.push("--quick");
    const run = spawnSync(process.env.EIYOMI_PYTHON || "python", args, { cwd: ROOT, encoding: "utf8" });
    if (run.error) throw run.error;
    if (run.status !== 0) throw new Error(`golden.py failed (${run.status}): ${run.stderr}`);
    return readFileSync(out, "utf8").split("\n").filter((l) => l.length > 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// What a function returns, or ERROR for a RangeError (ValueError in Python).
function call(f) {
  try {
    return f();
  } catch (e) {
    if (e instanceof RangeError) return ERROR;
    throw e;
  }
}

test("the readings are those of the Python version", async () => {
  const lines = goldenLines();
  const eiyomi = await loadEiyomi();
  // Both read src/eiyomi/hand_rules.tsv: when this fails, the readers of the file differ.
  assert.deepEqual(eiyomi._engine.rules.map((r) => [r.chunk, r.out, r.left, r.right, r.override]), JSON.parse(lines[0]).rules);
  const failures = [];
  for (const line of lines.slice(1)) {
    const want = JSON.parse(line);
    const w = want.w;
    const got = {
      w,
      tk: call(() => eiyomi.toKatakana(w)),
      tkn: call(() => eiyomi.toKatakana(w, { exceptions: false })),
      rw: call(() => eiyomi.readWord(w)),
      sw: call(() => eiyomi.splitWords(w)),
      ia: call(() => eiyomi.isAcronym(w)),
      it: call(() => eiyomi.isTitle(w)),
      ro: call(() => eiyomi.readOrdinal(w)),
      sl: call(() => eiyomi.spellLetters(w)),
    };
    if (LETTERS.test(w)) {
      got.ph = eiyomi._engine.phones(w.toLowerCase()).join(" ");
      got.hp = eiyomi._engine.handPhones(w.toLowerCase()).join(" ");
    }
    for (const key of Object.keys(want)) {
      try {
        assert.deepEqual(got[key], want[key]);
      } catch {
        failures.push(`${JSON.stringify(w)} ${key}: got ${JSON.stringify(got[key])}, want ${JSON.stringify(want[key])}`);
      }
    }
  }
  assert.equal(failures.length, 0, `${failures.length} mismatches of ${lines.length - 1} inputs:\n`
    + failures.slice(0, 50).join("\n"));
  assert.ok(lines.length > 1000, "golden.py wrote too few rows");
});

// The tables of src/eiyomi/words.tsv (letter names, titles, number words...), shared with
// the Python and C# versions; as load_words in src/eiyomi/engine.py.

const COLUMNS = ["table", "key", "kana", "flags"];
const TABLES = ["letter", "title", "number", "ordinal", "s_contraction", "apostrophe"];
const ANY_CASE = "any case";
// The numbers of the table number, all of which readOrdinal needs: 0-19, the tens, 100 and
// the scales.
const NUMBERS = [...Array.from({ length: 20 }, (_, n) => n), 20, 30, 40, 50, 60, 70, 80, 90, 100,
  1000, 1_000_000, 1_000_000_000];
const NUMBER_KEYS = NUMBERS.map(String);
const LETTERS = [..."abcdefghijklmnopqrstuvwxyz"];

/**
 * The tables of a text in the format of words.tsv (table<TAB>key<TAB>kana<TAB>flags; see the
 * top of the file). Throws an Error for a file that does not have the rows readWord needs.
 */
export function loadWords(text) {
  const tables = new Map(TABLES.map((t) => [t, new Map()]));
  let header = true;
  // Lines end in LF, CRLF or CR, as Python and .NET read them.
  for (const line of text.split(/\r\n|\r|\n/)) {
    if (line.trim().length === 0 || line.startsWith("#")) continue;
    const cols = line.split("\t");
    if (header) {
      if (cols.join("\t") !== COLUMNS.join("\t")) throw new Error(`words.tsv: the first row is not the column names: ${line}`);
      header = false;
      continue;
    }
    if (cols.length > COLUMNS.length) throw new Error(`words.tsv: too many columns: ${line}`);
    while (cols.length < COLUMNS.length) cols.push("");
    const [table, key, kana, flags] = cols;
    const rows = tables.get(table);
    if (rows === undefined) throw new Error(`words.tsv: unknown table '${table}' in ${line}`);
    if (!key || rows.has(key)) throw new Error(`words.tsv: a row without a key or with a key given twice: ${line}`);
    // s_contraction has no kana, nor 's, whose kana follows the last sound.
    const noKana = table === "s_contraction" || (table === "apostrophe" && key === "s");
    if ((kana === "") !== noKana) {
      throw new Error(`words.tsv: a row with a reading where none is expected, or without one: ${line}`);
    }
    if (flags && !(table === "title" && flags === ANY_CASE)) throw new Error(`words.tsv: unknown flags '${flags}' in ${line}`);
    if (table === "number" || table === "ordinal") {
      if (!NUMBER_KEYS.includes(key)) throw new Error(`words.tsv: the key is not a number of the table number: ${line}`);
    } else if (!/^[a-z]+$/.test(key)) {
      // Keys are looked up in lowercase (Mr is mr).
      throw new Error(`words.tsv: the key is not in lowercase letters a-z: ${line}`);
    }
    rows.set(key, { kana, flags });
  }
  if (header) throw new Error("words.tsv: no column names");
  for (const [table, required] of [["letter", LETTERS], ["number", NUMBER_KEYS], ["apostrophe", ["s", "t"]]]) {
    const missing = required.filter((key) => !tables.get(table).has(key));
    if (missing.length > 0) throw new Error(`words.tsv: ${table} has no rows for ${missing.join(", ")}`);
  }
  if (tables.get("letter").size !== 26) throw new Error("words.tsv: letter has rows other than a-z");
  const numberRows = [...tables.get("number").values()];
  // The ordinal of the last number word is looked up by its kana.
  if (new Set(numberRows.map((r) => r.kana)).size !== numberRows.length) throw new Error("words.tsv: number has a kana given twice");

  const kanaOf = (table) => new Map([...tables.get(table)].map(([key, row]) => [key, row.kana]));
  const numbers = new Map([...tables.get("number")].map(([key, row]) => [Number(key), row.kana]));
  const titles = kanaOf("title");
  return {
    /** a-z -> the name of the letter. */
    letterNames: kanaOf("letter"),
    /** Titles and abbreviations (lowercase) -> reading. */
    titles,
    /** The titles flagged "any case": also read in lowercase (vs, etc, ver). */
    anyCase: new Set([...tables.get("title")].filter(([, row]) => row.flags === ANY_CASE).map(([key]) => key)),
    /** Number -> English number word (0-19, the tens, 100 and the scales). */
    numbers,
    /** Number word -> its ordinal as the last word (ワン -> ファースト). */
    ordinalOf: new Map([...tables.get("ordinal")].map(([key, row]) => [numbers.get(Number(key)), row.kana])),
    /** Words that take 's as a contraction of is or has (it's). */
    sWords: new Set(tables.get("s_contraction").keys()),
    /** Apostrophe ending -> kana ("" for s, whose kana follows the last sound). */
    apostropheEndings: kanaOf("apostrophe"),
  };
}

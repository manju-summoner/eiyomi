namespace Eiyomi;

/// <summary>
/// The tables of src/eiyomi/words.tsv (letter names, titles, number words...), shared with
/// the Python version and embedded in the DLL; as load_words in src/eiyomi/engine.py.
/// </summary>
internal sealed class WordTables
{
    private static readonly string[] Columns = ["table", "key", "kana", "flags"];
    private const string AnyCaseFlag = "any case";
    private static readonly string[] TableNames = ["letter", "title", "number", "ordinal", "s_contraction", "apostrophe"];
    // The numbers of the table number, all of which read_ordinal needs: 0-19, the tens, 100
    // and the scales.
    private static readonly long[] NumberList =
    [
        .. Enumerable.Range(0, 20).Select(n => (long)n), 20, 30, 40, 50, 60, 70, 80, 90, 100,
        1000, 1_000_000, 1_000_000_000,
    ];
    private static readonly HashSet<string> NumberKeys =
        [.. NumberList.Select(n => n.ToString(System.Globalization.CultureInfo.InvariantCulture))];

    private WordTables(Dictionary<string, Dictionary<string, (string Kana, string Flags)>> tables)
    {
        LetterNames = tables["letter"].ToDictionary(x => x.Key[0], x => x.Value.Kana);
        Titles = tables["title"].ToDictionary(x => x.Key, x => x.Value.Kana);
        AnyCase = [.. tables["title"].Where(x => x.Value.Flags == AnyCaseFlag).Select(x => x.Key)];
        Numbers = tables["number"].ToDictionary(x => long.Parse(x.Key, System.Globalization.CultureInfo.InvariantCulture), x => x.Value.Kana);
        OrdinalOf = tables["ordinal"].ToDictionary(
            x => Numbers[long.Parse(x.Key, System.Globalization.CultureInfo.InvariantCulture)], x => x.Value.Kana);
        SWords = [.. tables["s_contraction"].Keys];
        ApostropheEndings = tables["apostrophe"].ToDictionary(x => x.Key, x => x.Value.Kana);
    }

    /// <summary>a-z -> the name of the letter.</summary>
    public Dictionary<char, string> LetterNames { get; }

    /// <summary>Titles and abbreviations (lowercase) -> reading.</summary>
    public Dictionary<string, string> Titles { get; }

    /// <summary>The titles flagged "any case": also read in lowercase (vs, etc, ver).</summary>
    public HashSet<string> AnyCase { get; }

    /// <summary>Number -> English number word (0-19, the tens, 100 and the scales).</summary>
    public Dictionary<long, string> Numbers { get; }

    /// <summary>Number word -> its ordinal as the last word (ワン -> ファースト).</summary>
    public Dictionary<string, string> OrdinalOf { get; }

    /// <summary>Words that take 's as a contraction of is or has (it's).</summary>
    public HashSet<string> SWords { get; }

    /// <summary>Apostrophe ending -> kana ("" for s, whose kana follows the last sound).</summary>
    public Dictionary<string, string> ApostropheEndings { get; }

    public static WordTables Load(TextReader reader)
    {
        var tables = TableNames.ToDictionary(
            t => t, _ => new Dictionary<string, (string Kana, string Flags)>(StringComparer.Ordinal));
        var header = true;
        string? line;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.StartsWith('#'))
            {
                continue;
            }
            var cols = line.Split('\t').ToList();
            if (header)
            {
                if (!cols.SequenceEqual(Columns))
                {
                    throw new InvalidDataException($"words.tsv: the first row is not the column names: {line}");
                }
                header = false;
                continue;
            }
            if (cols.Count > Columns.Length)
            {
                throw new InvalidDataException($"words.tsv: too many columns: {line}");
            }
            while (cols.Count < Columns.Length)
            {
                cols.Add("");
            }
            var (table, key, kana, flags) = (cols[0], cols[1], cols[2], cols[3]);
            if (!tables.TryGetValue(table, out var rows))
            {
                throw new InvalidDataException($"words.tsv: unknown table '{table}' in {line}");
            }
            if (key.Length == 0 || rows.ContainsKey(key))
            {
                throw new InvalidDataException($"words.tsv: a row without a key or with a key given twice: {line}");
            }
            var noKana = table == "s_contraction" || (table == "apostrophe" && key == "s");
            if ((kana.Length == 0) != noKana)
            {
                throw new InvalidDataException($"words.tsv: a row with a reading where none is expected, or without one: {line}");
            }
            if (flags.Length > 0 && !(table == "title" && flags == AnyCaseFlag))
            {
                throw new InvalidDataException($"words.tsv: unknown flags '{flags}' in {line}");
            }
            if (table is "number" or "ordinal")
            {
                if (!NumberKeys.Contains(key))
                {
                    throw new InvalidDataException($"words.tsv: the key is not a number of the table number: {line}");
                }
            }
            else if (!key.All(char.IsAsciiLetterLower))
            {
                // Keys are looked up in lowercase (Mr is mr).
                throw new InvalidDataException($"words.tsv: the key is not in lowercase letters a-z: {line}");
            }
            rows[key] = (kana, flags);
        }
        Require(tables["letter"].Keys, Enumerable.Range('a', 26).Select(c => ((char)c).ToString()), "letter");
        Require(tables["number"].Keys, NumberKeys, "number");
        Require(tables["apostrophe"].Keys, ["s", "t"], "apostrophe");
        if (tables["letter"].Count != 26)
        {
            throw new InvalidDataException("words.tsv: letter has rows other than a-z");
        }
        // The ordinal of the last number word is looked up by its kana.
        if (tables["number"].Values.Select(v => v.Kana).Distinct().Count() != tables["number"].Count)
        {
            throw new InvalidDataException("words.tsv: number has a kana given twice");
        }
        return new WordTables(tables);
    }

    private static void Require(IEnumerable<string> keys, IEnumerable<string> required, string table)
    {
        var missing = required.Except(keys).ToList();
        if (missing.Count > 0)
        {
            throw new InvalidDataException($"words.tsv: {table} has no rows for {string.Join(", ", missing)}");
        }
    }
}

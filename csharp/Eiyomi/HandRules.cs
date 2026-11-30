namespace Eiyomi;

/// <summary>
/// The hand rules of src/eiyomi/hand_rules.tsv, shared with the Python version and embedded
/// in the DLL (the format is described at the top of the file and in src/eiyomi/rules.py).
/// </summary>
internal static class HandRules
{
    private static readonly string[] Columns = ["chunk", "out", "left", "right", "src", "flags", "note"];
    private static readonly HashSet<string> Sources = ["phonics", "loanword", "tuned"];
    private const string OverrideFlag = "override";

    private static readonly Lazy<Rule[]> Instance = new(() =>
    {
        using var reader = EiyomiReader.OpenResource("Eiyomi.hand_rules.tsv");
        return Load(reader);
    });

    /// <summary>The hand rules, in the order of hand_rules.tsv (see <see cref="Rule"/>).</summary>
    public static IReadOnlyList<Rule> All => Instance.Value;

    /// <summary>Rules from text in the format of hand_rules.tsv, as load_rules in rules.py.</summary>
    public static Rule[] Load(TextReader reader)
    {
        var rules = new List<Rule>();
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
                    throw new InvalidDataException($"hand_rules.tsv: the first row is not the column names: {line}");
                }
                header = false;
                continue;
            }
            if (cols.Count > Columns.Length)
            {
                throw new InvalidDataException($"hand_rules.tsv: too many columns: {line}");
            }
            while (cols.Count < Columns.Length)
            {
                cols.Add("");
            }
            if (cols[0].Length == 0 || !cols[0].All(char.IsAsciiLetterLower))
            {
                // Rules are matched against the lowercase word.
                throw new InvalidDataException($"hand_rules.tsv: the chunk is not in lowercase letters a-z: {line}");
            }
            if (!Sources.Contains(cols[4]))
            {
                throw new InvalidDataException($"hand_rules.tsv: unknown source '{cols[4]}' in {line}");
            }
            if (cols[5].Length > 0 && cols[5] != OverrideFlag)
            {
                throw new InvalidDataException($"hand_rules.tsv: unknown flags '{cols[5]}' in {line}");
            }
            try
            {
                rules.Add(new Rule(cols[0], cols[1], cols[2], cols[3], cols[5] == OverrideFlag));
            }
            catch (ArgumentException e)
            {
                // An unknown phone or a context that is not a regular expression.
                throw new InvalidDataException($"hand_rules.tsv: {e.Message} in {line}", e);
            }
        }
        if (header)
        {
            throw new InvalidDataException("hand_rules.tsv: no column names");
        }
        return [.. rules];
    }
}

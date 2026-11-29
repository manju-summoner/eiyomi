namespace Eiyomi;

/// <summary>
/// Conversion of a lowercase word to phones with the joint model and the hand rules (a port
/// of src/eiyomi/engine.py). The model reads the word; then the override rules replace the
/// phones of the units they cover, and a unit the model has never seen is read with the
/// hand rules.
/// </summary>
internal sealed class Engine
{
    private readonly JointModel _joint;
    private readonly RuleSet _hand;
    private readonly RuleSet _override;

    public Engine(JointModel joint, IReadOnlyList<Rule>? rules = null)
    {
        rules ??= HandRules.All;
        _joint = joint;
        _hand = new RuleSet(rules);
        _override = new RuleSet(rules.Where(r => r.Override));
    }

    /// <summary>Phones for a lowercase word of letters a-z.</summary>
    public List<string> Phones(string word)
    {
        var result = new List<string>();
        foreach (var phones in JointSteps(word))
        {
            result.AddRange(phones);
        }
        return result;
    }

    /// <summary>
    /// Phones for a lowercase word of letters a-z with the hand rules only (how the joint
    /// reading reads a unit the model has never seen).
    /// </summary>
    public List<string> HandPhones(string word)
    {
        var text = "#" + word + "#";
        var result = new List<string>();
        var i = 1;
        var end = text.Length - 1;
        while (i < end)
        {
            var rule = _hand.Match(text, i);
            if (rule is null)
            {
                // Unreachable with the default rules (every letter has a default); kept so
                // that a custom rule set cannot loop forever.
                i += 1;
                continue;
            }
            result.AddRange(rule.Phones);
            i += rule.Chunk.Length;
        }
        return result;
    }

    /// <summary>The phones of each spelling unit of a lowercase word, after the hand rules.</summary>
    private string[][] JointSteps(string word)
    {
        var (units, emits) = _joint.Decode(word);
        var text = "#" + word + "#";
        var starts = new int[units.Count];
        var indexOf = new Dictionary<int, int>();
        var i = 1;
        for (var k = 0; k < units.Count; k++)
        {
            starts[k] = i;
            indexOf[i] = k;
            i += units[k].Length;
        }
        indexOf[text.Length - 1] = units.Count;
        var steps = new string[units.Count][];
        for (var k = 0; k < units.Count; k++)
        {
            steps[k] = _joint.HasCandidates(units[k]) ? emits[k] : [.. HandPhones(units[k])];
        }
        // Override rules that start and end at unit boundaries replace the phones of the
        // units they cover. A rule that starts inside the span of an earlier rule is skipped,
        // so no unit is read twice.
        var covered = 0;
        for (var k = 0; k < units.Count; k++)
        {
            if (k < covered)
            {
                continue;
            }
            var rule = _override.Match(text, starts[k]);
            if (rule is null || !indexOf.TryGetValue(starts[k] + rule.Chunk.Length, out var last))
            {
                continue;
            }
            steps[k] = rule.Phones;
            for (var j = k + 1; j < last; j++)
            {
                steps[j] = [];
            }
            covered = last;
        }
        return steps;
    }
}

/// <summary>The dictionary of exceptions (exceptions.tsv), as in src/eiyomi/engine.py.</summary>
internal sealed class ExceptionDictionary
{
    // Rows with these notes never take a regular ending (see Bases).
    private static readonly HashSet<string> NoEndingNotes = ["function word", "number", "contraction"];
    // Rows with these notes are read as a whole also in camel case (IoT, GitLab; see Whole).
    private static readonly HashSet<string> WholeNotes = ["software name", "technical term"];
    private const string NoEndings = "no endings";
    private const string Capitals = "capitals";
    private static readonly HashSet<string> Flags = [NoEndings, Capitals];

    private ExceptionDictionary(Dictionary<string, string> readings, HashSet<string> bases,
        HashSet<string> whole, HashSet<string> capitals)
    {
        Readings = readings;
        Bases = bases;
        Whole = whole;
        CapitalWords = capitals;
    }

    /// <summary>word (lowercase) -> katakana.</summary>
    public Dictionary<string, string> Readings { get; }

    /// <summary>
    /// The words that may take a regular ending (respond in responds): every row except
    /// function words, numbers, contractions and rows flagged "no endings".
    /// </summary>
    public HashSet<string> Bases { get; }

    /// <summary>The words read from the dictionary as a whole also in camel case: software names and technical terms.</summary>
    public HashSet<string> Whole { get; }

    /// <summary>The words flagged "capitals": read from the dictionary also in capitals throughout (JSON).</summary>
    public HashSet<string> CapitalWords { get; }

    public static ExceptionDictionary Load(TextReader reader)
    {
        var readings = new Dictionary<string, string>(StringComparer.Ordinal);
        var bases = new HashSet<string>(StringComparer.Ordinal);
        var whole = new HashSet<string>(StringComparer.Ordinal);
        var capitals = new HashSet<string>(StringComparer.Ordinal);
        var header = true;
        string? line;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.StartsWith('#'))
            {
                continue;
            }
            var cols = line.Split('\t').ToList();
            // Only the first line that is not a comment may be the column names, so a row for
            // the English word "word" is kept.
            if (header && cols[0] == "word" && cols.Count >= 2 && cols[1] == "kana")
            {
                header = false;
                continue;
            }
            header = false;
            if (cols.Count < 2 || cols[1].Length == 0)
            {
                throw new InvalidDataException($"exceptions.tsv: a row without a reading: {line}");
            }
            while (cols.Count < 4)
            {
                cols.Add("");
            }
            var flags = cols[3].Length > 0 ? cols[3].Split(", ") : [];
            if (!flags.All(Flags.Contains) || flags.Distinct().Count() != flags.Length)
            {
                throw new InvalidDataException($"exceptions.tsv: unknown flags '{cols[3]}' in {line}");
            }
            var word = cols[0].ToLowerInvariant().Replace('’', '\'');
            var note = cols[2];
            readings[word] = cols[1];
            if (!NoEndingNotes.Contains(note) && !flags.Contains(NoEndings) && !word.Contains('\''))
            {
                bases.Add(word);
            }
            if (WholeNotes.Contains(note))
            {
                whole.Add(word);
            }
            if (flags.Contains(Capitals))
            {
                capitals.Add(word);
            }
        }
        return new ExceptionDictionary(readings, bases, whole, capitals);
    }
}

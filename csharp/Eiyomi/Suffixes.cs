using System.Text.RegularExpressions;

namespace Eiyomi;

/// <summary>
/// Regular endings on a word of the dictionary: responds = respond + s (a port of
/// src/eiyomi/suffixes.py; see there for the spelling changes and the kana of the endings).
/// </summary>
internal static class Suffixes
{
    private static readonly string[] Endings = ["s", "ed", "ing", "er", "ers", "ment", "ments", "ly"];
    // Endings that start with a vowel: one-syllable bases double their consonant before them.
    private static readonly string[] VowelEndings = ["ed", "ing", "er", "ers"];
    private const string LetterVowels = "aeiou";

    // How the spelling of the base changes before the ending (see Candidates).
    public const string Plain = "";
    public const string Doubled = "doubled";
    public const string Y = "y";
    public const string Le = "le";
    public const string Ic = "ic";

    private static readonly Regex VowelGroup = new("[aeiouy]+", RegexOptions.CultureInvariant);
    private static readonly Regex CvcEnd = new("(?:^|[^aeiou])[aeiou][^aeiouwxy]$", RegexOptions.CultureInvariant);
    private static readonly Regex OneVowelConsonantEnd = new("(?:^|[^aeiou])[aeiou][^aeiou]$", RegexOptions.CultureInvariant);
    private static readonly Regex Ied = new("[^aeiou]ied$", RegexOptions.CultureInvariant);
    private static readonly Regex Ies = new("[^aeiou]ies$", RegexOptions.CultureInvariant);
    private static readonly Regex Es = new("(?:s|x|z|sh|ch|[^aeiou]o)es$", RegexOptions.CultureInvariant);
    private static readonly Regex Ys = new("[^aeiou]ys$", RegexOptions.CultureInvariant);
    private static readonly Regex Ily = new("[^aeiou]ily$", RegexOptions.CultureInvariant);
    private static readonly Regex ConsonantLy = new("[^aeiou]ly$", RegexOptions.CultureInvariant);
    private static readonly Regex REnd = new("r(?:e|r)?$", RegexOptions.CultureInvariant);
    private static readonly Regex SplitEnd = new("(?:[^aeiouy]e?|[gq]ue)$", RegexOptions.CultureInvariant);
    private static readonly Regex VowelY = new("[aeo]y$", RegexOptions.CultureInvariant);

    /// <summary>
    /// One vowel group, ending in one vowel letter and one consonant other than w, x, y (not,
    /// scan): such a base doubles the consonant before a vowel ending (scanned), so an
    /// undoubled form is another word (noted is note + d, not not + ed).
    /// </summary>
    private static bool OneSyllableCvc(string b) => VowelGroup.Count(b) == 1 && CvcEnd.IsMatch(b);

    /// <summary>The ways to split a lowercase word into (base, ending, change), longest base first.</summary>
    public static List<(string Base, string Ending, string Change)> Candidates(string word)
    {
        var out_ = new List<(string Base, string Ending, string Change)>();

        void VowelEnding(string stem, string ending)
        {
            // stem + an ending that starts with a vowel: the base is the stem with its last
            // consonant undoubled (scanned), the stem (reported) or the stem + e (saved).
            if (stem.Length >= 2 && stem[^1] == stem[^2] && !(LetterVowels + "y").Contains(stem[^1]))
            {
                var b = stem[..^1];
                // One vowel letter before the consonant (scan, emit; not ear in earring).
                if (OneVowelConsonantEnd.IsMatch(b))
                {
                    out_.Add((b, ending, Doubled));
                }
            }
            if (!OneSyllableCvc(stem))
            {
                out_.Add((stem, ending, Plain));
            }
            out_.Add((stem + "e", ending, Plain));
        }

        if (word.EndsWith("ments", StringComparison.Ordinal))
        {
            out_.Add((word[..^5], "ments", Plain));
        }
        else if (word.EndsWith("ment", StringComparison.Ordinal))
        {
            out_.Add((word[..^4], "ment", Plain));
        }
        if (word.EndsWith("ing", StringComparison.Ordinal))
        {
            VowelEnding(word[..^3], "ing");
        }
        if (Ied.IsMatch(word))
        {
            out_.Add((word[..^3] + "y", "ed", Y));
        }
        else if (word.EndsWith("ed", StringComparison.Ordinal))
        {
            VowelEnding(word[..^2], "ed");
        }
        if (word.EndsWith("ers", StringComparison.Ordinal))
        {
            VowelEnding(word[..^3], "ers");
        }
        else if (word.EndsWith("er", StringComparison.Ordinal))
        {
            VowelEnding(word[..^2], "er");
        }
        if (Ies.IsMatch(word))
        {
            out_.Add((word[..^3] + "y", "s", Y));
            out_.Add((word[..^1], "s", Plain)); // underlies
        }
        else if (word.EndsWith('s') && !word.EndsWith("ss", StringComparison.Ordinal))
        {
            if (Es.IsMatch(word))
            {
                out_.Add((word[..^2], "s", Plain)); // boxes, potatoes
            }
            // A consonant + y takes -ies (companies), not -s.
            if (!Ys.IsMatch(word))
            {
                out_.Add((word[..^1], "s", Plain));
            }
        }
        if (word.EndsWith("ically", StringComparison.Ordinal))
        {
            out_.Add((word[..^4], "ly", Ic));
        }
        if (Ily.IsMatch(word))
        {
            out_.Add((word[..^3] + "y", "ly", Y));
        }
        else if (word.EndsWith("ly", StringComparison.Ordinal))
        {
            out_.Add((word[..^2], "ly", Plain));
            if (ConsonantLy.IsMatch(word))
            {
                out_.Add((word[..^2] + "le", "ly", Le));
            }
        }
        // A stable sort, as sorted() in Python.
        return [.. out_.Where(c => c.Base.Length > 0 && c.Base != word).OrderBy(c => -c.Base.Length)];
    }

    /// <summary>
    /// (base, ending, reading) of a lowercase word as a word of the dictionary plus a regular
    /// ending, or null. bases are the words that may take an ending; rules(word) reads a word
    /// without the dictionary. A split is used only if the rules read the word as they read
    /// the base plus the same ending (early is not ear + ly).
    /// </summary>
    public static (string Base, string Ending, string Reading)? Derive(string word,
        IReadOnlyDictionary<string, string> dictionary, IReadOnlySet<string> bases, Func<string, string> rules)
    {
        string? whole = null;
        foreach (var (b, ending, change) in Candidates(word))
        {
            if (!bases.Contains(b) || !dictionary.TryGetValue(b, out var reading))
            {
                continue;
            }
            var kana = Attach(b, reading, ending, change);
            if (kana is null)
            {
                continue;
            }
            whole ??= rules(word);
            if (Attach(b, rules(b), ending, change) == whole)
            {
                return (b, ending, kana);
            }
        }
        return null;
    }

    /// <summary>Whether the base ends in an r that the reading gives as ー or ア (refactor, desire).</summary>
    private static bool RSpelled(string b) => REnd.IsMatch(b);

    private static int Syllables(string b) =>
        VowelGroup.Count(b.EndsWith('e') ? b[..^1] : b);

    /// <summary>
    /// (the phones before the last sound, the last sound): a consonant whose epenthetic vowel
    /// ends the reading while the spelling ends in a consonant (+ a silent e or ue), "N" for
    /// ン, or the last phone (a vowel or ":").
    /// </summary>
    private static (List<string> Core, string Last) Split(string b, List<string> phones)
    {
        if (phones.Count >= 2 && Phones.Consonants.Contains(phones[^2])
            && phones[^1] == Phones.Epenthetic.GetValueOrDefault(phones[^2], "u")
            && SplitEnd.IsMatch(b))
        {
            return (phones[..^2], phones[^2]);
        }
        if (phones.Count > 0 && phones[^1] == "N")
        {
            return (phones[..^1], "N");
        }
        return ([.. phones], phones.Count > 0 ? phones[^1] : "");
    }

    /// <summary>
    /// The reading of base + ending from the reading of the base (kana), or null if the
    /// ending has no kana after this reading (an -er after a vowel: radio + er).
    /// </summary>
    public static string? Attach(string b, string kana, string ending, string change = Plain)
    {
        if (!Endings.Contains(ending))
        {
            throw new ArgumentException($"unknown ending '{ending}'");
        }
        var phones = Phones.Decompose(kana);
        if (phones is null || phones.Count == 0)
        {
            return null;
        }
        var result = Join(b, phones, ending, change);
        return result is null ? null : Phones.Compose(result);
    }

    private static List<string> Cat(IEnumerable<string> head, params string[] tail) => [.. head, .. tail];

    private static List<string>? Join(string b, List<string> p, string ending, string change)
    {
        var (core, last) = Split(b, p);
        // ッ before a final ト or ド drops before a vowel ending when the spelling does not
        // double the consonant (edit -> editing エディティング); a doubled one keeps it.
        if (VowelEndings.Contains(ending) && change != Doubled && last is "t" or "d"
            && core.Count > 0 && core[^1] == "Q" && Syllables(b) > 1)
        {
            core = core[..^1];
        }
        var rFinal = RSpelled(b) && last is ":" or "a";
        switch (ending)
        {
            case "s":
                if (b.EndsWith("th", StringComparison.Ordinal))
                {
                    return Cat(p, "s", "u");                    // bandwidths バンドウィズス
                }
                if (p.Count >= 2 && p[^2] == "ts" && p[^1] == "u")
                {
                    return [.. p];                              // contents コンテンツ
                }
                if (last == "t")
                {
                    return Cat(core, "ts", "u");                // wants ウォンツ
                }
                if (last == "d")
                {
                    return Cat(core, "z", "u");                 // responds レスポンズ
                }
                if (last is "s" or "sh" or "z")
                {
                    return Cat(core, last, "i", "z", "u");      // responses レスポンシズ
                }
                if (last is "k" or "p" or "f")
                {
                    return Cat(p, "s", "u");                    // develops デベロップス
                }
                if (last == "N" && b.EndsWith("nt", StringComparison.Ordinal))
                {
                    return Cat(p, "ts", "u");                   // restaurants レストランツ
                }
                if (rFinal && last == "a")
                {
                    return Cat(p, ":", "z", "u");               // desires デザイアーズ
                }
                return Cat(p, "z", "u");
            case "ed":
                if (last is "t" or "d")
                {
                    return Cat(core, last, "e", "Q", "d", "o"); // existed イグジステッド
                }
                if (last is "k" or "p" or "f" or "s" or "sh" or "ch")
                {
                    return Cat(p, "t", "o");                    // developed デベロップト
                }
                if (rFinal && last == "a")
                {
                    return Cat(p, ":", "d", "o");               // desired デザイアード
                }
                return Cat(p, "d", "o");
            case "ing":
                if (Phones.Consonants.Contains(last))
                {
                    return Cat(core, last, "i", "N", "g", "u"); // existing イグジスティング
                }
                if (last == "N")
                {
                    if (b.EndsWith('n') || b.EndsWith("ne", StringComparison.Ordinal))
                    {
                        return Cat(core, "n", "i", "N", "g", "u"); // ruining ルイニング
                    }
                    return Cat(p, "i", "N", "g", "u");
                }
                if (rFinal)
                {
                    return Cat(last == ":" ? p[..^1] : p, "r", "i", "N", "g", "u"); // wiring ワイヤリング
                }
                if (last == "i" && VowelY.IsMatch(b))
                {
                    return Cat(p, "N", "g", "u");               // destroying デストロイング
                }
                return Cat(p, "i", "N", "g", "u");              // retrying リトライイング
            case "er":
            case "ers":
                string[] plural = ending == "ers" ? ["z", "u"] : [];
                if (Phones.Consonants.Contains(last))
                {
                    return [.. core, last, "a", ":", .. plural]; // developer デベロッパー
                }
                if (last == "N" && (b.EndsWith('n') || b.EndsWith("ne", StringComparison.Ordinal)))
                {
                    return [.. core, "n", "a", ":", .. plural];  // scanner スキャナー
                }
                if (last == "i" && VowelY.IsMatch(b))
                {
                    return [.. p, "y", "a", ":", .. plural];     // destroyer デストロイヤー
                }
                return null;
            case "ment":
                return Cat(p, "m", "e", "N", "t", "o");
            case "ments":
                return Cat(p, "m", "e", "N", "ts", "u");
        }
        // ly
        if (change == Ic)
        {
            if (last != "k")
            {
                return null;
            }
            return Cat(core.Count > 0 && core[^1] == "Q" ? core[..^1] : core, "k", "a", "r", "i", ":"); // basically ベーシカリー
        }
        if (change == Y)
        {
            return Cat(p[^1] == ":" ? p[..^1] : p, "r", "i", ":"); // busily ビジリー
        }
        if (last == "r" && (b.EndsWith('l') || b.EndsWith("le", StringComparison.Ordinal)))
        {
            return Cat(core, "r", "i", ":");                    // virtually バーチャリー, comfortably
        }
        return Cat(p, "r", "i", ":");
    }
}

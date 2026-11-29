using System.Collections.Concurrent;
using System.Collections.ObjectModel;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;

namespace Eiyomi;

/// <summary>
/// Katakana readings of English words from their spelling (a port of the Python eiyomi,
/// src/eiyomi/__init__.py, that gives the same readings).
/// </summary>
/// <remarks>
/// The spelling is mapped directly to Japanese sound units with a graphone n-gram model,
/// hand-written rules that override it where a loanword spelling is established, and a
/// dictionary of exceptions. The model and the dictionary are embedded in the assembly
/// and loaded at the first reading that needs them. All members are thread-safe.
/// <code>
/// EiyomiReader.ToKatakana("station");   // "ステーション"
/// EiyomiReader.ReadWord("OpenAI's");    // "オープンエーアイズ"
/// </code>
/// </remarks>
public static class EiyomiReader
{
    // A word: letters, with apostrophes inside (it's, don't, Anthropic's). ’ is read as '.
    private static readonly Regex WordPattern = new(@"\A[A-Za-z]+(?:'[A-Za-z]+)*\z", RegexOptions.CultureInvariant);
    // Endings after an apostrophe that are read on their own (see Attach).
    private static readonly string[] ApostropheEndings = ["s", "ll", "re", "ve", "d", "m", "t"];
    // Words that take 's as a contraction of is or has (it's), for words in capitals (IT'S).
    private static readonly HashSet<string> SWords =
    [
        .. ("it what that let there here where how when why who he she one this everyone everybody " +
            "everything someone somebody something nobody nothing anyone anybody anything").Split(' '),
    ];

    private static readonly Dictionary<char, string> LetterNames = new()
    {
        ['a'] = "エー", ['b'] = "ビー", ['c'] = "シー", ['d'] = "ディー", ['e'] = "イー", ['f'] = "エフ",
        ['g'] = "ジー", ['h'] = "エイチ", ['i'] = "アイ", ['j'] = "ジェー", ['k'] = "ケー", ['l'] = "エル",
        ['m'] = "エム", ['n'] = "エヌ", ['o'] = "オー", ['p'] = "ピー", ['q'] = "キュー", ['r'] = "アール",
        ['s'] = "エス", ['t'] = "ティー", ['u'] = "ユー", ['v'] = "ブイ", ['w'] = "ダブリュー", ['x'] = "エックス",
        ['y'] = "ワイ", ['z'] = "ゼット",
    };

    /// <summary>
    /// Titles and common abbreviations that <see cref="ReadWord"/> reads as words, with or
    /// without a period (Mr., Dr), only as a whole word (not in MsBuild or timeoutMs). Titles
    /// are read only with a capital and the rest in lowercase; vs, etc and ver also in
    /// lowercase. In capitals throughout, they are acronyms (MS, DR, VS, ETC, VER).
    /// </summary>
    public static IReadOnlyDictionary<string, string> Titles { get; } = new ReadOnlyDictionary<string, string>(
        new Dictionary<string, string>
        {
            ["mr"] = "ミスター", ["mrs"] = "ミセス", ["ms"] = "ミズ", ["dr"] = "ドクター", ["prof"] = "プロフェッサー",
            ["jr"] = "ジュニア", ["sr"] = "シニア", ["st"] = "セント", ["vs"] = "バーサス", ["etc"] = "エトセトラ",
            ["ver"] = "バージョン",
        });

    private static readonly HashSet<string> AnyCase = ["vs", "etc", "ver"];

    // An ordinal in ASCII digits (1st, 22nd, 103rd, 1,000th); the suffix need not agree with
    // the number. The suffix is matched in any case of ASCII letters only.
    private static readonly Regex OrdinalPattern = new(
        @"\A([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)([sS][tT]|[nN][dD]|[rR][dD]|[tT][hH])\z", RegexOptions.CultureInvariant);
    private static readonly string[] Ones = ["", "ワン", "ツー", "スリー", "フォー", "ファイブ", "シックス", "セブン", "エイト", "ナイン"];
    private static readonly string[] Teens =
    [
        "テン", "イレブン", "トゥエルブ", "サーティーン", "フォーティーン", "フィフティーン",
        "シックスティーン", "セブンティーン", "エイティーン", "ナインティーン",
    ];
    private static readonly string[] Tens =
    [
        "", "", "トゥエンティー", "サーティー", "フォーティー", "フィフティー", "シックスティー",
        "セブンティー", "エイティー", "ナインティー",
    ];
    private static readonly (long Scale, string Name)[] Scales = [(1_000_000_000, "ビリオン"), (1_000_000, "ミリオン"), (1000, "サウザンド")];
    // The ordinal of the last number word; teens and tens add ス (サーティーンス, トゥエンティース).
    private static readonly Dictionary<string, string> OrdinalOf = new()
    {
        ["ゼロ"] = "ゼロス", ["ワン"] = "ファースト", ["ツー"] = "セカンド", ["スリー"] = "サード", ["フォー"] = "フォース",
        ["ファイブ"] = "フィフス", ["シックス"] = "シックスス", ["セブン"] = "セブンス", ["エイト"] = "エイス",
        ["ナイン"] = "ナインス", ["テン"] = "テンス", ["イレブン"] = "イレブンス", ["トゥエルブ"] = "トゥエルフス",
        ["ハンドレッド"] = "ハンドレッドス", ["サウザンド"] = "サウザンドス", ["ミリオン"] = "ミリオンス", ["ビリオン"] = "ビリオンス",
    };

    // Each part keeps the apostrophe endings that follow it (OpenAI's -> Open, AI's); the
    // plural of an acronym is one part (GPUs). See split_words in __init__.py.
    private static readonly Regex Parts = new(
        @"(?:[A-Z]+(?:[B-HJ-Z]s(?![a-z])|[AI]s(?![A-Za-z]))|[A-Z]+[SXZ]es(?![a-z])"
        + @"|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+)(?:'(?:[A-Z]?[a-z]+|[A-Z]+(?![a-z])))*",
        RegexOptions.CultureInvariant);
    // The plural of an acronym: two capitals or more and s (GPUs, IDEs), or es after S, X or Z (OSes).
    private static readonly Regex Plural = new(@"\A(?:([A-Z]{2,})s|([A-Z]+[SXZ])es)\z", RegexOptions.CultureInvariant);
    private static readonly Regex TitleToken = new(@"\A[A-Za-z]+\.?\z", RegexOptions.CultureInvariant);
    private static readonly Regex VowelLetter = new("[aeiouyAEIOUY]", RegexOptions.CultureInvariant);

    private static readonly Lazy<Engine> EngineInstance = new(() =>
    {
        using var reader = OpenResource("Eiyomi.joint.tsv");
        return new Engine(JointModel.Load(reader));
    });

    private static readonly Lazy<ExceptionDictionary> DictionaryInstance = new(() =>
    {
        using var reader = OpenResource("Eiyomi.exceptions.tsv");
        return ExceptionDictionary.Load(reader);
    });

    private const int RulesCacheSize = 10_000;
    private static readonly ConcurrentDictionary<string, string> RulesCache = new(StringComparer.Ordinal);

    private enum Position
    {
        Alone,
        First,
        Later,
    }

    private static StreamReader OpenResource(string name)
    {
        var stream = typeof(EiyomiReader).Assembly.GetManifestResourceStream(name)
            ?? throw new InvalidOperationException($"the resource {name} is missing from the assembly");
        return new StreamReader(stream, new UTF8Encoding(false), detectEncodingFromByteOrderMarks: false);
    }

    private static ExceptionDictionary Dict => DictionaryInstance.Value;

    internal static Engine Engine => EngineInstance.Value;

    /// <summary>
    /// Load the model and the dictionary now, rather than at the first reading (about 0.3 s).
    /// </summary>
    public static void Preload()
    {
        _ = Engine;
        _ = Dict;
    }

    private static List<string> BelowThousand(long n)
    {
        var words = new List<string>();
        if (n >= 100)
        {
            words.Add(Ones[n / 100]);
            words.Add("ハンドレッド");
            n %= 100;
        }
        if (n is >= 10 and < 20)
        {
            words.Add(Teens[n - 10]);
        }
        else
        {
            if (n >= 20)
            {
                words.Add(Tens[n / 10]);
            }
            if (n % 10 != 0)
            {
                words.Add(Ones[n % 10]);
            }
        }
        return words;
    }

    /// <summary>The English number words of n in katakana, in the American way (101: one hundred one).</summary>
    private static List<string> NumberWords(long n)
    {
        if (n == 0)
        {
            return ["ゼロ"];
        }
        var words = new List<string>();
        foreach (var (scale, name) in Scales)
        {
            if (n >= scale)
            {
                words.AddRange(NumberWords(n / scale));
                words.Add(name);
                n %= scale;
            }
        }
        words.AddRange(BelowThousand(n));
        return words;
    }

    /// <summary>
    /// The reading of an ordinal in digits (21st → トゥエンティーファースト), or null if the token
    /// is not one. Numbers of a trillion and up are read digit by digit, then the ordinal of
    /// the last digit.
    /// </summary>
    /// <exception cref="ArgumentNullException">token is null.</exception>
    public static string? ReadOrdinal(string token)
    {
        ArgumentNullException.ThrowIfNull(token);
        var m = OrdinalPattern.Match(token);
        if (!m.Success)
        {
            return null;
        }
        var digits = m.Groups[1].Value.Replace(",", "");
        var significant = digits.TrimStart('0');
        List<string> words;
        if (significant.Length <= 12)
        {
            words = NumberWords(significant.Length == 0 ? 0 : long.Parse(significant, System.Globalization.CultureInfo.InvariantCulture));
        }
        else
        {
            words = [.. digits.Select(d => d == '0' ? "ゼロ" : Ones[d - '0'])];
        }
        var last = words[^1];
        var ordinal = OrdinalOf.TryGetValue(last, out var o) ? o : last + "ス";
        return string.Concat(words.Take(words.Count - 1)) + ordinal;
    }

    // str.isupper() for a word of ASCII letters and apostrophes: a letter, and no lowercase letter.
    private static bool IsUpper(string s) => s.Any(char.IsAsciiLetter) && !s.Any(char.IsAsciiLetterLower);

    // str.capitalize() for ASCII.
    private static string Capitalize(string s) =>
        s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..].ToLowerInvariant();

    /// <summary>The reading of a title or abbreviation in Titles (Mr, Mr., etc), or null.</summary>
    private static string? Title(string word)
    {
        var bare = word.EndsWith('.') ? word[..^1] : word;
        var lower = bare.ToLowerInvariant();
        // Mr or vs, Vs; not mr, MR, MRs (merge requests) or vS.
        if (bare != Capitalize(bare) && !(AnyCase.Contains(lower) && bare == lower))
        {
            return null;
        }
        return Titles.GetValueOrDefault(lower);
    }

    /// <summary>
    /// Whether <see cref="ReadWord"/> reads the word as a title or abbreviation in
    /// <see cref="Titles"/> (Mr, Mr., etc; not mr, MR or MRs).
    /// </summary>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static bool IsTitle(string word)
    {
        ArgumentNullException.ThrowIfNull(word);
        return TitleToken.IsMatch(word) && Title(word) is not null;
    }

    /// <summary>
    /// Whether a word in capitals throughout (two letters or more) is read from the dictionary,
    /// not letter by letter: its row is flagged "capitals" (JSON; not IT).
    /// </summary>
    private static bool CapitalsWord(string word, bool exceptions = true) =>
        exceptions && word.Length >= 2 && IsUpper(word) && Dict.CapitalWords.Contains(word.ToLowerInvariant());

    /// <summary>
    /// (base, ending, reading) of a lowercase word that is not in the dictionary but is a
    /// dictionary word plus a regular ending (responds = respond + s), or null.
    /// </summary>
    private static (string Base, string Ending, string Reading)? Derived(string lower)
    {
        if (lower.Contains('\'') || Dict.Readings.ContainsKey(lower))
        {
            return null;
        }
        return Suffixes.Derive(lower, Dict.Readings, Dict.Bases, RulesReading);
    }

    /// <summary>The reading of a lowercase word of letters without the dictionary (cached).</summary>
    private static string RulesReading(string lower)
    {
        if (RulesCache.TryGetValue(lower, out var cached))
        {
            return cached;
        }
        var kana = Phones.Compose(Engine.Phones(lower));
        if (kana.Length == 0)
        {
            kana = SpellLetters(lower);
        }
        if (RulesCache.Count >= RulesCacheSize)
        {
            RulesCache.Clear();
        }
        RulesCache[lower] = kana;
        return kana;
    }

    /// <summary>The word with ’ as ', or ArgumentException if it is not a word.</summary>
    private static string Check(string word)
    {
        ArgumentNullException.ThrowIfNull(word);
        word = word.Replace('’', '\'');
        if (!WordPattern.IsMatch(word))
        {
            throw new ArgumentException($"expected a word of letters A-Z (with ' inside), got '{word}'", nameof(word));
        }
        return word;
    }

    /// <summary>
    /// Katakana reading of a word of letters A-Z (case is ignored).
    /// </summary>
    /// <remarks>
    /// The word may have apostrophes inside (it's, don't, Anthropic's): a word that is not in
    /// the dictionary is read as the part before the last apostrophe plus the ending after it
    /// ('s, 'll, 're, 've, 'd, 'm, n't); other apostrophes are ignored. A word that is not in
    /// the dictionary but is a dictionary word plus a regular ending (responds, persuading,
    /// scanned) is read as that word plus the ending. ’ is read as '.
    /// </remarks>
    /// <param name="word">The word.</param>
    /// <param name="exceptions">false skips the dictionary of exceptions.</param>
    /// <returns>A non-empty katakana string.</returns>
    /// <exception cref="ArgumentException">word is not a word of that form.</exception>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static string ToKatakana(string word, bool exceptions = true) =>
        ToKatakanaLower(Check(word).ToLowerInvariant(), exceptions);

    // to_katakana in __init__.py, with its recursion for n't taken as a loop: n't after n't
    // (x'n't'n't...) is read as the rest plus one ント for each, without a stack frame for
    // each one.
    private static string ToKatakanaLower(string lower, bool exceptions)
    {
        var nt = 0;
        string Reading(string kana) => nt == 0 ? kana : kana + string.Concat(Enumerable.Repeat("ント", nt));

        while (true)
        {
            if (exceptions && Dict.Readings.TryGetValue(lower, out var hit))
            {
                return Reading(hit);
            }
            if (!lower.Contains('\''))
            {
                break;
            }
            var (b, ending) = SplitEnding(lower);
            if (ending is null)
            {
                lower = lower.Replace("'", "");
                continue;
            }
            if (ending == "t")
            {
                // n't: the n belongs to the ending (isn't = is + n't). An apostrophe left at
                // the end of the rest (x'n't) is not part of a word.
                lower = b[..^1].TrimEnd('\'');
                nt++;
                continue;
            }
            return Reading(Attach(ToKatakanaLower(b, exceptions), b, ending));
        }
        if (exceptions && Derived(lower) is { } derived)
        {
            return Reading(derived.Reading);
        }
        return Reading(RulesReading(lower));
    }

    /// <summary>
    /// (the part before the last apostrophe, the ending after it), with ending null when it
    /// is not one of the endings (rock'n'roll).
    /// </summary>
    private static (string Base, string? Ending) SplitEnding(string word)
    {
        var at = word.LastIndexOf('\'');
        var b = at < 0 ? "" : word[..at];
        var ending = (at < 0 ? word : word[(at + 1)..]).ToLowerInvariant();
        if (!ApostropheEndings.Contains(ending))
        {
            return (b, null);
        }
        // Endings one after another (wouldn't've, wouldn'tn't) are not taken apart.
        var rest = ending == "t" ? (b.Length > 0 ? b[..^1] : b) : b;
        if (rest.Contains('\''))
        {
            var after = rest[(rest.LastIndexOf('\'') + 1)..].ToLowerInvariant();
            if (ApostropheEndings.Contains(after))
            {
                return (b, null);
            }
        }
        if (ending == "t" && !(b.Replace("'", "").Length >= 2 && b[^1] is 'n' or 'N'))
        {
            return (b, null);
        }
        return (b, ending);
    }

    /// <summary>
    /// The reading of base + 'ending from the reading of base (kana). With spelled, base was
    /// read letter by letter, so 's follows the sound of the last letter's name.
    /// </summary>
    private static string Attach(string kana, string b, string ending, bool spelled = false)
    {
        if (ending == "s")
        {
            if (kana.EndsWith('ト') && !spelled)
            {
                return kana[..^1] + "ツ"; // it's, that's (not Z's: ゼットズ)
            }
            if (kana.EndsWith('ド'))
            {
                return kana[..^1] + "ズ"; // Ted's
            }
            if (kana.EndsWith('ク') || kana.EndsWith('プ') || kana.EndsWith('フ'))
            {
                return kana + "ス";       // Anthropic's, tech's (ch read as k)
            }
            var lowerBase = b.ToLowerInvariant();
            if (!spelled && new[] { "s", "x", "z", "sh", "ch", "ce", "se", "ge", "ze" }
                    .Any(e => lowerBase.EndsWith(e, StringComparison.Ordinal)))
            {
                return kana + "イズ";     // boss's, judge's
            }
            if (spelled && (kana.EndsWith('ス') || kana.EndsWith('チ')))
            {
                return kana + "イズ";     // AWS's, SSH's
            }
            if (!spelled && kana.EndsWith('ツ'))
            {
                return kana;              // content's (コンテンツ already ends in the s sound)
            }
            return kana + "ズ";           // John's, he's, GE's
        }
        return kana + ending switch
        {
            "ll" => "ル",
            "re" => "ア",
            "ve" => "ブ",
            "d" => "ド",
            "m" => "ム",
            _ => throw new ArgumentException($"unknown ending '{ending}'"),
        };
    }

    /// <summary>Read a word letter by letter (HTML → エイチティーエムエル); apostrophes are skipped.</summary>
    /// <exception cref="ArgumentException">word is not a word of letters A-Z (with ' inside).</exception>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static string SpellLetters(string word)
    {
        var sb = new StringBuilder();
        foreach (var ch in Check(word).ToLowerInvariant())
        {
            if (ch != '\'')
            {
                sb.Append(LetterNames[ch]);
            }
        }
        return sb.ToString();
    }

    /// <summary>
    /// Split camel case: OpenAI → [Open, AI], HTMLParser → [HTML, Parser], iPhone → [i, Phone].
    /// </summary>
    /// <remarks>
    /// The plural of an acronym is one part (GPUs, GPUsList → [GPUs, List]). A word of several
    /// parts that is a software name or technical term of the dictionary of exceptions, also
    /// before an apostrophe ending, is kept whole (IoT, IoT's, GitLab). A word in capitals
    /// throughout is one part already, so IT and US stay acronyms.
    /// </remarks>
    /// <exception cref="ArgumentException">word is not a word of letters A-Z (with ' inside).</exception>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static IReadOnlyList<string> SplitWords(string word) => SplitWordsCore(word);

    private static List<string> SplitWordsCore(string word, bool exceptions = true)
    {
        word = Check(word);
        var parts = Parts.Matches(word).Select(m => m.Value).ToList();
        if (exceptions && parts.Count > 1 && WholeInDictionary(word))
        {
            return [word];
        }
        return parts;
    }

    /// <summary>
    /// Whether the word, or the part before its apostrophe ending (IoT's: iot), is a row of the
    /// dictionary that is read as a whole in camel case.
    /// </summary>
    private static bool WholeInDictionary(string word)
    {
        var lower = word.ToLowerInvariant().Replace('’', '\'');
        var keys = new List<string> { lower };
        if (lower.Contains('\''))
        {
            var (b, ending) = SplitEnding(lower);
            keys.Add(ending is null ? lower.Replace("'", "") : ending == "t" ? b[..^1] : b);
        }
        return keys.Any(Dict.Whole.Contains);
    }

    /// <summary>
    /// Whether to read the word letter by letter: one letter, all capitals, or no vowel letter.
    /// </summary>
    /// <remarks>
    /// A word with an apostrophe is not (DON'T); <see cref="ReadWord"/> judges the part before
    /// it. Nor is a in lowercase, which as a word is the article (ア); a capital A is the
    /// letter. ReadWord reads a word in capitals throughout that the dictionary flags
    /// "capitals" as a word all the same (JSON ジェイソン).
    /// </remarks>
    /// <exception cref="ArgumentException">word is not a word of letters A-Z (with ' inside).</exception>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static bool IsAcronym(string word)
    {
        word = Check(word);
        if (word.Contains('\'') || word == "a")
        {
            return false;
        }
        if (word.Length == 1 || (IsUpper(word) && word.Length >= 2))
        {
            return true;
        }
        return !VowelLetter.IsMatch(word);
    }

    /// <summary>
    /// The base ReadWord spells letter by letter in a part with an apostrophe ending (AI's →
    /// AI), or null. A word in the dictionary is not spelled.
    /// </summary>
    private static string? SpelledBase(string part, bool exceptions = true)
    {
        part = Check(part);
        if (!part.Contains('\'') || (exceptions && Dict.Readings.ContainsKey(part.ToLowerInvariant())))
        {
            return null;
        }
        var (b, ending) = SplitEnding(part);
        // a before an ending is the letter (a's), not the article IsAcronym reads a as.
        if (ending is null || ending == "t" || b.Contains('\'') || !(IsAcronym(b) || b == "a"))
        {
            return null;
        }
        if (CapitalsWord(b, exceptions))
        {
            return null; // JSON's: ジェイソンズ
        }
        if (b.Length >= 2 && IsUpper(part))
        {
            var lower = b.ToLowerInvariant();
            if (ending != "s" || SWords.Contains(lower) || (exceptions && (
                    Dict.Readings.ContainsKey(lower) || Derived(lower) is not null)))
            {
                return null;
            }
        }
        return b;
    }

    /// <summary>
    /// The acronym in a part that is its plural (GPU of GPUs, OS of OSes), or null. A part
    /// that is a word of the dictionary itself is neither.
    /// </summary>
    private static string? PluralBase(string part, bool exceptions = true)
    {
        var m = Plural.Match(Check(part));
        if (!m.Success || (exceptions && Dict.Readings.ContainsKey(part.ToLowerInvariant())))
        {
            return null;
        }
        return m.Groups[1].Success && m.Groups[1].Length > 0 ? m.Groups[1].Value : m.Groups[2].Value;
    }

    /// <summary>
    /// Whether a part is the letter a, not the article: a lowercase a as one of several parts
    /// of a camel-case word (aPlus).
    /// </summary>
    private static bool LetterA(string part, Position pos) => pos != Position.Alone && part == "a";

    /// <summary>
    /// The reading of a part that is a title or abbreviation, also with an apostrophe ending
    /// (Dr's), or null. Only a whole word is one.
    /// </summary>
    private static string? TitlePart(string part, Position pos)
    {
        part = Check(part);
        if (pos != Position.Alone)
        {
            return null;
        }
        var title = Title(part);
        if (title is not null || !part.Contains('\''))
        {
            return title;
        }
        var (b, ending) = SplitEnding(part);
        if (ending is null || ending == "t" || b.Contains('\'') || Title(b) is not { } baseTitle)
        {
            return null;
        }
        return Attach(baseTitle, b, ending);
    }

    private static string ReadPart(string part, bool exceptions, Position pos)
    {
        if (TitlePart(part, pos) is { } title)
        {
            return title;
        }
        if (LetterA(part, pos))
        {
            return SpellLetters(part);
        }
        if (SpelledBase(part, exceptions) is { } spelled)
        {
            return Attach(SpellLetters(spelled), spelled, SplitEnding(Check(part)).Ending!, spelled: true);
        }
        if (PluralBase(part, exceptions) is { } plural)
        {
            if (CapitalsWord(plural, exceptions))
            {
                return Attach(ToKatakana(plural, exceptions), plural, "s");
            }
            return Attach(SpellLetters(plural), plural, "s", spelled: true);
        }
        if (IsAcronym(part) && !CapitalsWord(part, exceptions))
        {
            return SpellLetters(part);
        }
        return ToKatakana(part, exceptions);
    }

    /// <summary>
    /// Split camel case, spell acronyms and convert the other parts.
    /// </summary>
    /// <remarks>
    /// Also takes an ordinal in digits (1st, 22nd, 1,000th: see <see cref="ReadOrdinal"/>)
    /// and a title or abbreviation in <see cref="Titles"/>, with or without a period (Mr.,
    /// etc); a period after any other word is not accepted, as in <see cref="ToKatakana"/>.
    /// </remarks>
    /// <exception cref="ArgumentException">word is not a word of letters A-Z (with ' inside), an ordinal or a title.</exception>
    /// <exception cref="ArgumentNullException">word is null.</exception>
    public static string ReadWord(string word)
    {
        ArgumentNullException.ThrowIfNull(word);
        if (ReadOrdinal(word) is { } ordinal)
        {
            return ordinal;
        }
        if (TitleToken.IsMatch(word) && Title(word) is { } title)
        {
            return title;
        }
        var parts = SplitWords(word);
        var sb = new StringBuilder();
        for (var k = 0; k < parts.Count; k++)
        {
            var pos = parts.Count == 1 ? Position.Alone : k == 0 ? Position.First : Position.Later;
            sb.Append(ReadPart(parts[k], true, pos));
        }
        return sb.ToString();
    }
}

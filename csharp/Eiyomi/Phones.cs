namespace Eiyomi;

/// <summary>
/// Japanese sound units ("phones") and their conversion to and from katakana
/// (a port of src/eiyomi/phones.py).
/// </summary>
/// <remarks>
/// Phones: vowels a i u e o; ":" long vowel (ー), "N" moraic nasal (ン), "Q" geminate (ッ);
/// consonants k g s z t d n h b p m y r w f v sh j ch ts. A consonant followed by "y" and a
/// vowel is palatalized (k y a → キャ). A consonant without a following vowel gets an
/// epenthetic vowel (t, d → o; ch, j → i; others → u), as in loanword spelling.
/// </remarks>
internal static class Phones
{
    private static readonly string[] Vowels = ["a", "i", "u", "e", "o"];
    private static readonly string[] ConsonantList =
        ["k", "g", "s", "z", "t", "d", "n", "h", "b", "p", "m", "y", "r", "w", "f", "v", "sh", "j", "ch", "ts"];

    public static readonly HashSet<string> VowelSet = [.. Vowels];
    public static readonly HashSet<string> Consonants = [.. ConsonantList];
    public static readonly HashSet<string> All = [.. Vowels, ":", "N", "Q", .. ConsonantList];

    /// <summary>Epenthetic vowels other than u (t, d → o; ch, j → i).</summary>
    public static readonly Dictionary<string, string> Epenthetic = new()
    {
        ["t"] = "o", ["d"] = "o", ["ch"] = "i", ["j"] = "i",
    };

    private static readonly Dictionary<(string C, string V), string> CV = [];
    // The keys of CV in the order they were added (the order of the Python dict).
    private static readonly List<(string C, string V)> CVOrder = [];

    private static readonly Dictionary<string, string> SmallY = new() { ["a"] = "ャ", ["u"] = "ュ", ["o"] = "ョ" };
    private static readonly (string V, string Kana)[] SmallYOrder = [("a", "ャ"), ("u", "ュ"), ("o", "ョ")];
    private static readonly (string V, string Kana)[] SmallVOrder =
        [("a", "ァ"), ("i", "ィ"), ("u", "ゥ"), ("e", "ェ"), ("o", "ォ")];
    private static readonly Dictionary<string, string> SmallV = SmallVOrder.ToDictionary(x => x.V, x => x.Kana);
    // Consonants whose i-column kana takes a small ャュョ (キャ; シャ is already in CV).
    private static readonly (string C, string Kana)[] PalatalIOrder =
    [
        ("k", "キ"), ("g", "ギ"), ("n", "ニ"), ("h", "ヒ"), ("b", "ビ"), ("p", "ピ"), ("m", "ミ"),
        ("r", "リ"), ("d", "デ"), ("f", "フ"), ("v", "ヴ"),
    ];
    private static readonly Dictionary<string, string> PalatalI = PalatalIOrder.ToDictionary(x => x.C, x => x.Kana);

    // Katakana -> phones, first added wins (as setdefault in phones.py).
    private static readonly Dictionary<string, string[]> KanaPhones = [];
    private static readonly int MaxKana;

    static Phones()
    {
        (string, string)[] rows =
        [
            ("", "アイウエオ"), ("k", "カキクケコ"), ("g", "ガギグゲゴ"), ("n", "ナニヌネノ"), ("h", "ハヒフヘホ"),
            ("b", "バビブベボ"), ("p", "パピプペポ"), ("m", "マミムメモ"), ("r", "ラリルレロ"),
        ];
        foreach (var (c, row) in rows)
        {
            for (var k = 0; k < Vowels.Length; k++)
            {
                AddCV(c, Vowels[k], row[k].ToString());
            }
        }
        (string, string[])[] special =
        [
            ("s", ["サ", "シ", "ス", "セ", "ソ"]),
            ("z", ["ザ", "ジ", "ズ", "ゼ", "ゾ"]),
            ("t", ["タ", "ティ", "トゥ", "テ", "ト"]),
            ("d", ["ダ", "ディ", "ドゥ", "デ", "ド"]),
            ("y", ["ヤ", "イ", "ユ", "イェ", "ヨ"]),
            ("w", ["ワ", "ウィ", "ウ", "ウェ", "ウォ"]),
            ("f", ["ファ", "フィ", "フ", "フェ", "フォ"]),
            ("v", ["ヴァ", "ヴィ", "ヴ", "ヴェ", "ヴォ"]),
            ("sh", ["シャ", "シ", "シュ", "シェ", "ショ"]),
            ("j", ["ジャ", "ジ", "ジュ", "ジェ", "ジョ"]),
            ("ch", ["チャ", "チ", "チュ", "チェ", "チョ"]),
            ("ts", ["ツァ", "ツィ", "ツ", "ツェ", "ツォ"]),
        ];
        foreach (var (c, row) in special)
        {
            for (var k = 0; k < Vowels.Length; k++)
            {
                AddCV(c, Vowels[k], row[k]);
            }
        }
        BuildReverse();
        MaxKana = KanaPhones.Keys.Max(k => k.Length);
    }

    private static void AddCV(string c, string v, string kana)
    {
        if (!CV.ContainsKey((c, v)))
        {
            CVOrder.Add((c, v));
        }
        CV[(c, v)] = kana;
    }

    /// <summary>Katakana for consonant + y + vowel (キャ, テュ, シャ...).</summary>
    public static string Palatal(string consonant, string vowel)
    {
        if (consonant is "sh" or "ch" or "j")
        {
            return CV[(consonant, vowel)];
        }
        if (consonant == "s")
        {
            return CV[("sh", vowel)];
        }
        if (consonant == "z")
        {
            return CV[("j", vowel)];
        }
        if (consonant is "y" or "w" or "")
        {
            return CV[("y", vowel)];
        }
        if (vowel == "i")
        {
            return CV[(consonant, "i")];
        }
        if (consonant is "ts" or "t")
        {
            return CV[("ch", vowel)]; // t y u: チュ as in チューブ
        }
        if (!PalatalI.TryGetValue(consonant, out var b))
        {
            return CV[(consonant, "i")] + CV[("y", vowel)];
        }
        if (vowel == "e")
        {
            return b + "ェ";
        }
        return b + SmallY[vowel];
    }

    /// <summary>Split a space-separated phone string into phones (an unknown phone throws).</summary>
    public static string[] Tokens(string text)
    {
        var result = SplitWhitespace(text);
        foreach (var phone in result)
        {
            if (!All.Contains(phone))
            {
                throw new ArgumentException($"unknown phone '{phone}' in '{text}'");
            }
        }
        return result;
    }

    /// <summary>Split on runs of whitespace, without empty strings (str.split() in Python).</summary>
    public static string[] SplitWhitespace(string text) =>
        text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);

    /// <summary>
    /// Turn phones into katakana. Never throws for a list of valid phones. vAsB writes v as
    /// the b row (ビデオ rather than ヴィデオ), the common spelling of established loanwords.
    /// </summary>
    public static string Compose(IReadOnlyList<string> phones, bool vAsB = true)
    {
        var p = new string[phones.Count];
        for (var k = 0; k < p.Length; k++)
        {
            p[k] = vAsB && phones[k] == "v" ? "b" : phones[k];
        }
        var out_ = new List<string>();
        var i = 0;
        var n = p.Length;

        bool LastIsMoraVowel() => out_.Count > 0 && out_[^1] is not ("ッ" or "ン" or "ー");

        while (i < n)
        {
            var ph = p[i];
            var nxt = i + 1 < n ? p[i + 1] : null;
            if (VowelSet.Contains(ph))
            {
                out_.Add(CV[("", ph)]);
                i += 1;
            }
            else if (ph == ":")
            {
                if (LastIsMoraVowel())
                {
                    out_.Add("ー");
                }
                i += 1;
            }
            else if (ph == "N")
            {
                out_.Add("ン");
                i += 1;
            }
            else if (ph == "Q")
            {
                // Only before a consonant other than n, m, y, w, r and after a vowel.
                if (nxt is not null && Consonants.Contains(nxt) && nxt is not ("n" or "m" or "y" or "w" or "r")
                    && LastIsMoraVowel())
                {
                    out_.Add("ッ");
                }
                i += 1;
            }
            else if (ph == "y" && nxt is not null && VowelSet.Contains(nxt))
            {
                out_.Add(CV[("y", nxt)]);
                i += 2;
            }
            else if (nxt is not null && VowelSet.Contains(nxt))
            {
                out_.Add(CV[(ph, nxt)]);
                i += 2;
            }
            else if (nxt == "y" && i + 2 < n && VowelSet.Contains(p[i + 2]) && ph is not ("y" or "w"))
            {
                out_.Add(Palatal(ph, p[i + 2]));
                i += 3;
            }
            else if (ph is "k" or "g" && nxt == "w" && i + 2 < n && p[i + 2] is "a" or "i" or "e" or "o")
            {
                out_.Add(CV[(ph, "u")] + SmallV[p[i + 2]]); // クォ, グァ
                i += 3;
            }
            else if (ph == "y")
            {
                out_.Add("イ");
                i += 1;
            }
            else if (ph == "w")
            {
                out_.Add("ウ");
                i += 1;
            }
            else if (ph == "n")
            {
                out_.Add("ン");
                i += 1;
            }
            else
            {
                out_.Add(CV[(ph, Epenthetic.GetValueOrDefault(ph, "u"))]);
                i += 1;
            }
        }
        return string.Concat(out_);
    }

    private static void Add(string kana, params string[] phones) => KanaPhones.TryAdd(kana, phones);

    private static void BuildReverse()
    {
        // Preferred readings first (the first added is kept).
        foreach (var c in new[] { "sh", "j", "ch", "ts", "f", "v", "w", "t", "d" })
        {
            foreach (var v in Vowels)
            {
                Add(CV[(c, v)], c, v);
            }
        }
        foreach (var key in CVOrder)
        {
            if (key.C.Length > 0)
            {
                Add(CV[key], key.C, key.V);
            }
            else
            {
                Add(CV[key], key.V);
            }
        }
        foreach (var c in PalatalIOrder.Select(x => x.C).Concat(["sh", "j", "ch"]))
        {
            foreach (var v in new[] { "a", "u", "o", "e" })
            {
                if (c is "sh" or "j" or "ch")
                {
                    Add(Palatal(c, v), c, v);
                }
                else
                {
                    Add(Palatal(c, v), c, "y", v);
                }
            }
        }
        (string, string[])[] extra =
        [
            ("ヂ", ["j", "i"]), ("ヅ", ["z", "u"]), ("ヲ", ["o"]), ("ヮ", ["w", "a"]),
            ("スィ", ["s", "i"]), ("ズィ", ["z", "i"]), ("ホゥ", ["h", "u"]), ("グァ", ["g", "w", "a"]),
            ("クァ", ["k", "w", "a"]), ("クィ", ["k", "w", "i"]), ("クェ", ["k", "w", "e"]),
            ("クォ", ["k", "w", "o"]), ("グィ", ["g", "w", "i"]), ("グェ", ["g", "w", "e"]),
            ("グォ", ["g", "w", "o"]), ("イェ", ["y", "e"]), ("ヴュ", ["v", "y", "u"]),
            ("テュ", ["t", "y", "u"]), ("テャ", ["t", "y", "a"]), ("テョ", ["t", "y", "o"]),
        ];
        foreach (var (kana, phones) in extra)
        {
            Add(kana, phones);
        }
        foreach (var (v, small) in SmallVOrder)
        {
            Add(small, v);
        }
        foreach (var (v, small) in SmallYOrder)
        {
            Add(small, "y", v);
        }
        Add("ッ", "Q");
        Add("ン", "N");
        Add("ー", ":");
    }

    /// <summary>Turn katakana into phones (longest match), or null if a character is not covered.</summary>
    public static List<string>? Decompose(string kana)
    {
        var phones = new List<string>();
        var i = 0;
        while (i < kana.Length)
        {
            var found = false;
            for (var size = Math.Min(MaxKana, kana.Length - i); size > 0; size--)
            {
                if (KanaPhones.TryGetValue(kana.Substring(i, size), out var p))
                {
                    phones.AddRange(p);
                    i += size;
                    found = true;
                    break;
                }
            }
            if (!found)
            {
                return null;
            }
        }
        return phones;
    }
}

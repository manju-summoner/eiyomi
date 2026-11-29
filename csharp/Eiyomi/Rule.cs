using System.Text.RegularExpressions;

namespace Eiyomi;

/// <summary>
/// A hand rule: a chunk of spelling read as phones when the letters before and after it
/// match the contexts (a port of src/eiyomi/rules.py).
/// </summary>
/// <remarks>
/// Contexts are regular expressions over the lowercase word padded with "#" at both ends,
/// with the macros V (a vowel letter), C (a consonant letter) and E (e, i or y). The left
/// context must match right before the chunk and sees at most <see cref="LeftWindow"/>
/// characters; the right context must match right after it.
/// </remarks>
internal sealed class Rule
{
    public const int LeftWindow = 32;

    private readonly Regex? _left;
    private readonly Regex? _right;

    public Rule(string chunk, string @out, string left, string right, bool @override)
    {
        Chunk = chunk;
        Out = @out;
        Left = left;
        Right = right;
        Override = @override;
        if (left.Length > 0)
        {
            _left = new Regex("(?:" + Expand(left) + ")\\z", RegexOptions.CultureInvariant);
        }
        if (right.Length > 0)
        {
            _right = new Regex("\\G(?:" + Expand(right) + ")", RegexOptions.CultureInvariant);
        }
        Phones = Eiyomi.Phones.Tokens(@out);
    }

    public string Chunk { get; }
    public string Out { get; }
    public string Left { get; }
    public string Right { get; }

    /// <summary>Whether the rule replaces the model's phones of the units it covers (Engine.JointSteps).</summary>
    public bool Override { get; }

    public string[] Phones { get; }

    private static string Expand(string context)
    {
        var sb = new System.Text.StringBuilder();
        foreach (var ch in context)
        {
            sb.Append(ch switch
            {
                'V' => "[aeiou]",
                'C' => "[bcdfghjklmnpqrstvwxyz]",
                'E' => "[eiy]",
                _ => ch.ToString(),
            });
        }
        return sb.ToString();
    }

    /// <summary>Whether the rule applies at index i of the padded text.</summary>
    public bool Matches(string text, int i)
    {
        var end = i + Chunk.Length;
        if (!text.AsSpan(i).StartsWith(Chunk, StringComparison.Ordinal))
        {
            return false;
        }
        if (_right is not null && !_right.Match(text, end).Success)
        {
            return false;
        }
        if (_left is not null)
        {
            var start = Math.Max(0, i - LeftWindow);
            if (!_left.IsMatch(text.AsSpan(start, i - start)))
            {
                return false;
            }
        }
        return true;
    }
}

/// <summary>
/// Rules indexed by their first letter; longer chunks are tried first, and among chunks of
/// the same length, rules in the order they were given.
/// </summary>
internal sealed class RuleSet
{
    private readonly Dictionary<char, Rule[]> _byLetter;

    public RuleSet(IEnumerable<Rule> rules)
    {
        _byLetter = rules
            .Select((rule, order) => (rule, order))
            .GroupBy(x => x.rule.Chunk[0])
            .ToDictionary(
                g => g.Key,
                g => g.OrderBy(x => -x.rule.Chunk.Length).ThenBy(x => x.order).Select(x => x.rule).ToArray());
    }

    public Rule? Match(string text, int i)
    {
        if (_byLetter.TryGetValue(text[i], out var rules))
        {
            foreach (var rule in rules)
            {
                if (rule.Matches(text, i))
                {
                    return rule;
                }
            }
        }
        return null;
    }
}

namespace Eiyomi;

/// <summary>
/// Joint-sequence (graphone) n-gram model of spelling units and phones (a port of
/// src/eiyomi/joint.py; inference only).
/// </summary>
/// <remarks>
/// A word is a sequence of spelling units; each unit with the phones it is read as forms a
/// graphone ("tion=sh o N"). The model gives the probability of the next graphone from the
/// previous Order-1 graphones with Witten-Bell interpolation, and the reading of a word is
/// the graphone sequence of highest probability, found by beam search. Ties are broken as
/// in the Python version (candidates by count, then phones; hypotheses by score, then
/// history), so both give the same readings.
/// </remarks>
internal sealed class JointModel
{
    public const string Bos = "<s>";
    public const string Eos = "</s>";

    // Graphone ids are packed into a history key, BitsPerId bits each (see Key), so a
    // history has at most MaxHistory graphones (models up to order 7).
    private const int BitsPerId = 21;
    private const int MaxHistory = 128 / BitsPerId;

    private readonly Dictionary<string, int> _ids;
    private readonly string[] _names;
    // The id of a graphone that is not in the model (it has no counts in any history).
    private readonly int _unknown;
    private readonly int _eos;
    private readonly int _bos;
    private readonly Dictionary<Int128, History> _histories;
    private readonly Dictionary<int, int> _unigrams;
    private readonly long _unigramTotal;
    private readonly int _unigramTypes;
    private readonly Dictionary<string, Candidate[]> _candidates;
    private readonly int _beam;

    private sealed class History
    {
        public long Total;
        public long Types;
        public long Kept;
        public Dictionary<int, int>? Counts;
    }

    /// <summary>A reading of a unit: its phones and the id of its graphone.</summary>
    private readonly record struct Candidate(string[] Emit, int Id);

    private sealed record Back(Back? Previous, string[] Emit);

    private JointModel(int order, string[] units, Dictionary<string, int> ids, List<string> names,
        Dictionary<Int128, History> histories, int beam, int maxCandidates)
    {
        Order = order;
        Units = [.. units.Distinct().OrderBy(u => -u.Length).ThenBy(u => u, StringComparer.Ordinal)];
        _ids = ids;
        _unknown = names.Count;
        _names = [.. names, ""];
        _histories = histories;
        _beam = beam;
        _eos = ids.GetValueOrDefault(Eos, _unknown);
        _bos = ids.GetValueOrDefault(Bos, _unknown);
        histories.TryGetValue(0, out var root);
        _unigrams = root?.Counts ?? [];
        _unigramTotal = root?.Total ?? 0;
        _unigramTypes = _unigrams.Count;

        var byUnit = new Dictionary<string, List<(string[] Emit, int Count, int Id)>>(StringComparer.Ordinal);
        foreach (var (g, n) in _unigrams)
        {
            if (g == _eos)
            {
                continue;
            }
            var name = _names[g];
            var eq = name.IndexOf('=');
            var unit = name[..eq];
            var emit = Phones.SplitWhitespace(name[(eq + 1)..]);
            // The candidate is looked up by its graphone written again from unit and phones,
            // as in joint.py; the model file writes it that way already.
            var id = ids.GetValueOrDefault(Graphone(unit, emit), _unknown);
            if (!byUnit.TryGetValue(unit, out var list))
            {
                byUnit[unit] = list = [];
            }
            list.Add((emit, n, id));
        }
        _candidates = byUnit.ToDictionary(
            kv => kv.Key,
            kv => kv.Value
                .OrderBy(c => -c.Count)
                .ThenBy(c => c.Emit, SequenceComparer.Instance)
                .Take(maxCandidates)
                .Select(c => new Candidate(c.Emit, c.Id))
                .ToArray(),
            StringComparer.Ordinal);
    }

    public int Order { get; }

    /// <summary>The spelling units, longest first.</summary>
    public string[] Units { get; }

    public static string Graphone(string unit, IEnumerable<string> emit) => unit + "=" + string.Join(" ", emit);

    /// <summary>Load a model written by tools/eiyomi/train_joint.py (joint.tsv).</summary>
    public static JointModel Load(TextReader reader, int beam = 32, int maxCandidates = 12)
    {
        var order = 0;
        string[] units = [];
        var ids = new Dictionary<string, int>(StringComparer.Ordinal);
        var names = new List<string>();
        var histories = new Dictionary<Int128, History>();
        History? current = null;

        int Intern(string g)
        {
            if (!ids.TryGetValue(g, out var id))
            {
                id = names.Count;
                ids[g] = id;
                names.Add(g);
            }
            return id;
        }

        string? line;
        while ((line = reader.ReadLine()) is not null)
        {
            if (line.StartsWith('#'))
            {
                if (line.StartsWith("# order:", StringComparison.Ordinal))
                {
                    order = int.Parse(line[(line.IndexOf(':') + 1)..].Trim(), System.Globalization.CultureInfo.InvariantCulture);
                }
                else if (line.StartsWith("# units:", StringComparison.Ordinal))
                {
                    units = Phones.SplitWhitespace(line[(line.IndexOf(':') + 1)..]);
                }
                continue;
            }
            if (line.Length == 0)
            {
                continue;
            }
            var cols = line.Split('\t');
            if (cols[0] == "H")
            {
                var hist = cols[1].Length > 0 ? cols[1].Split('|').Select(Intern).ToArray() : [];
                if (hist.Length > MaxHistory)
                {
                    throw new InvalidDataException($"a history longer than {MaxHistory} graphones: {line}");
                }
                current = new History { Total = ParseLong(cols[2]), Types = ParseLong(cols[3]) };
                histories[Key(hist)] = current;
            }
            else if (cols[0] == "N")
            {
                if (current is null)
                {
                    throw new InvalidDataException("an N line before any H line");
                }
                var count = (int)ParseLong(cols[2]);
                current.Counts ??= [];
                current.Counts[Intern(cols[1])] = count;
                current.Kept += count;
            }
        }
        if (order < 1)
        {
            throw new InvalidDataException("no '# order:' line");
        }
        if (order - 1 > MaxHistory)
        {
            throw new InvalidDataException($"order {order} is above {MaxHistory + 1}");
        }
        if (names.Count + 1 >= (1 << BitsPerId) - 1)
        {
            throw new InvalidDataException("too many graphones");
        }
        return new JointModel(order, units, ids, names, histories, beam, maxCandidates);
    }

    private static long ParseLong(string s) => long.Parse(s, System.Globalization.CultureInfo.InvariantCulture);

    // A history as one number: each id + 1 in BitsPerId bits, so histories of different
    // lengths never share a key (the empty history is 0).
    private static Int128 Key(ReadOnlySpan<int> hist)
    {
        Int128 key = 0;
        foreach (var id in hist)
        {
            key = (key << BitsPerId) | (uint)(id + 1);
        }
        return key;
    }

    /// <summary>Whether the unit was seen in the data (it has candidate phones).</summary>
    public bool HasCandidates(string unit) => _candidates.ContainsKey(unit);

    public List<string> UnitsOf(string word)
    {
        var text = "#" + word + "#";
        var result = new List<string>();
        var i = 1;
        while (i < text.Length - 1)
        {
            var unit = Segment(text, i, Units);
            result.Add(unit);
            i += unit.Length;
        }
        return result;
    }

    /// <summary>The unit that starts at index i of the padded text (units sorted longest first).</summary>
    public static string Segment(string text, int i, string[] units)
    {
        foreach (var unit in units)
        {
            if (text.AsSpan(i).StartsWith(unit, StringComparison.Ordinal))
            {
                return unit;
            }
        }
        return text[i].ToString();
    }

    private double Prob(ReadOnlySpan<int> hist, int g)
    {
        if (hist.IsEmpty)
        {
            double c0 = _unigrams.GetValueOrDefault(g);
            return (c0 + 0.5) / (_unigramTotal + 0.5 * (_unigramTypes + 1));
        }
        var lower = Prob(hist[1..], g);
        if (!_histories.TryGetValue(Key(hist), out var h))
        {
            return lower;
        }
        // Witten-Bell: weight t for the lower order, plus the pruned counts.
        var n = h.Total;
        var t = h.Types;
        long c = h.Counts is null ? 0 : h.Counts.GetValueOrDefault(g);
        return (c + (t + n - h.Kept) * lower) / (n + t);
    }

    private sealed class Hyp(int[] hist, double score, Back? back)
    {
        public int[] Hist = hist;
        public double Score = score;
        public Back? Back = back;
    }

    /// <summary>
    /// The units of a lowercase word and the phones of each unit, of highest probability.
    /// A unit never seen in the data gets no phones; the caller fills it in.
    /// </summary>
    public (List<string> Units, List<string[]> Emits) Decode(string word)
    {
        var units = UnitsOf(word);
        var size = Order - 1;
        var start = new int[size];
        Array.Fill(start, _bos);
        var hyps = new List<Hyp> { new(start, 0.0, null) };
        var compareHist = Comparer<int[]>.Create(CompareHistory);
        foreach (var unit in units)
        {
            var cands = _candidates.TryGetValue(unit, out var cs) ? cs : null;
            if (cands is null)
            {
                // A unit never seen: its graphone "unit=" is not in the model.
                cands = [new([], _ids.GetValueOrDefault(unit + "=", _unknown))];
            }
            var next = new Dictionary<Int128, Hyp>();
            // hyps and cands are in a fixed order and the first of equal scores is kept, so
            // ties are broken as in joint.py.
            foreach (var hyp in hyps)
            {
                foreach (var cand in cands)
                {
                    var s = hyp.Score + Math.Log(Prob(hyp.Hist, cand.Id));
                    var h2 = new int[size];
                    if (size > 0)
                    {
                        Array.Copy(hyp.Hist, 1, h2, 0, size - 1);
                        h2[size - 1] = cand.Id;
                    }
                    var key = Key(h2);
                    if (!next.TryGetValue(key, out var old))
                    {
                        next[key] = new Hyp(h2, s, new Back(hyp.Back, cand.Emit));
                    }
                    else if (s > old.Score)
                    {
                        old.Score = s;
                        old.Back = new Back(hyp.Back, cand.Emit);
                    }
                }
            }
            hyps = [.. next.Values.OrderBy(x => -x.Score).ThenBy(x => x.Hist, compareHist).Take(_beam)];
        }
        Hyp? best = null;
        var bestScore = double.NegativeInfinity;
        foreach (var hyp in hyps)
        {
            var s = hyp.Score + Math.Log(Prob(hyp.Hist, _eos));
            // max() in joint.py: the highest score, then the greatest history.
            if (best is null || s > bestScore || (s == bestScore && CompareHistory(hyp.Hist, best.Hist) > 0))
            {
                best = hyp;
                bestScore = s;
            }
        }
        var emits = new List<string[]>();
        for (var back = best!.Back; back is not null; back = back.Previous)
        {
            emits.Add(back.Emit);
        }
        emits.Reverse();
        return (units, emits);
    }

    // Histories compared graphone by graphone, by the ordinal order of the graphone strings
    // (tuples of str in Python).
    private int CompareHistory(int[]? a, int[]? b)
    {
        for (var k = 0; k < a!.Length; k++)
        {
            var c = string.CompareOrdinal(_names[a[k]], _names[b![k]]);
            if (c != 0)
            {
                return c;
            }
        }
        return 0;
    }

    /// <summary>Sequences of strings compared element by element (ordinal), shorter first on a common prefix.</summary>
    private sealed class SequenceComparer : IComparer<string[]>
    {
        public static readonly SequenceComparer Instance = new();

        public int Compare(string[]? x, string[]? y)
        {
            var n = Math.Min(x!.Length, y!.Length);
            for (var k = 0; k < n; k++)
            {
                var c = string.CompareOrdinal(x[k], y[k]);
                if (c != 0)
                {
                    return c;
                }
            }
            return x.Length.CompareTo(y.Length);
        }
    }
}

using System.ComponentModel;
using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Eiyomi.Tests;

/// <summary>
/// The readings of the Python eiyomi, written by golden.py (one run for all the tests of
/// this class). golden.py takes about 5 minutes; set EIYOMI_GOLDEN_QUICK=1 for a sample, or
/// EIYOMI_GOLDEN_FILE to a file golden.py wrote to use it as is. EIYOMI_PYTHON is the
/// Python to run (python by default).
/// </summary>
public sealed class GoldenFixture
{
    public GoldenFixture()
    {
        var path = Environment.GetEnvironmentVariable("EIYOMI_GOLDEN_FILE");
        string[] lines;
        if (string.IsNullOrEmpty(path))
        {
            path = Path.Combine(Path.GetTempPath(), $"eiyomi-golden-{Guid.NewGuid():N}.jsonl");
            try
            {
                Generate(path);
                lines = File.ReadAllLines(path, Encoding.UTF8);
            }
            finally
            {
                File.Delete(path);
            }
        }
        else
        {
            lines = File.ReadAllLines(path, Encoding.UTF8);
        }
        using (var rules = JsonDocument.Parse(lines[0]))
        {
            Rules = rules.RootElement.GetProperty("rules").Clone();
        }
        // The rows are parsed one at a time when they are compared, so that the parsed
        // documents of all the rows are never in memory at once.
        Rows = lines[1..];
    }

    public JsonElement Rules { get; }

    /// <summary>The lines of the rows (JSON).</summary>
    public string[] Rows { get; }

    /// <summary>The repository root, set at build time (see Eiyomi.Tests.csproj).</summary>
    public static string RepositoryRoot() =>
        typeof(GoldenFixture).Assembly.GetCustomAttributes<AssemblyMetadataAttribute>()
            .First(a => a.Key == "RepositoryRoot").Value!;

    private static void Generate(string path)
    {
        var root = RepositoryRoot();
        var python = Environment.GetEnvironmentVariable("EIYOMI_PYTHON");
        var start = new ProcessStartInfo(string.IsNullOrEmpty(python) ? "python" : python)
        {
            WorkingDirectory = root,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        start.ArgumentList.Add(Path.Combine(root, "csharp", "Eiyomi.Tests", "golden.py"));
        start.ArgumentList.Add(path);
        if (Environment.GetEnvironmentVariable("EIYOMI_GOLDEN_QUICK") == "1")
        {
            start.ArgumentList.Add("--quick");
        }
        Process process;
        try
        {
            process = Process.Start(start)!;
        }
        catch (Win32Exception e)
        {
            throw new InvalidOperationException(
                $"could not start Python '{start.FileName}' (set EIYOMI_PYTHON to the Python to run): {e.Message}", e);
        }
        using (process)
        {
            var error = process.StandardError.ReadToEnd();
            process.WaitForExit();
            if (process.ExitCode != 0)
            {
                throw new InvalidOperationException($"golden.py failed ({process.ExitCode}):\n{error}");
            }
        }
    }
}

/// <summary>The C# version gives what the Python version gives, for every input of golden.py.</summary>
public sealed class ParityTests(GoldenFixture golden) : IClassFixture<GoldenFixture>
{
    private const string Error = "!error";
    private static readonly Regex Letters = new(@"\A[A-Za-z]+\z");

    // Only ArgumentException itself stands for Python's ValueError: a subclass
    // (ArgumentOutOfRangeException from a bad slice, say) is a bug, not a rejected input.
    private static object? Call<T>(Func<T> f)
    {
        try
        {
            return f();
        }
        catch (ArgumentException e) when (e.GetType() == typeof(ArgumentException))
        {
            return Error;
        }
    }

    private static bool Same(JsonElement expected, object? actual) => expected.ValueKind switch
    {
        JsonValueKind.Null => actual is null,
        JsonValueKind.True => actual is true,
        JsonValueKind.False => actual is false,
        JsonValueKind.String => actual is string s && s == expected.GetString(),
        JsonValueKind.Array => actual is IReadOnlyList<string> list
            && list.SequenceEqual(expected.EnumerateArray().Select(e => e.GetString()!)),
        _ => false,
    };

    private static string Show(object? value) => value switch
    {
        null => "null",
        IReadOnlyList<string> list => "[" + string.Join(", ", list) + "]",
        _ => value.ToString()!,
    };

    [Fact]
    public void HandRulesAreThoseOfPython()
    {
        var expected = golden.Rules.EnumerateArray().Select(r =>
            (r[0].GetString()!, r[1].GetString()!, r[2].GetString()!, r[3].GetString()!, r[4].GetBoolean())).ToList();
        var actual = HandRules.All.Select(r => (r.Chunk, r.Out, r.Left, r.Right, r.Override)).ToList();
        // Both read src/eiyomi/hand_rules.tsv: when this fails, the readers of the file differ.
        Assert.Equal(expected, actual);
    }

    [Fact]
    public void ReadingsAreThoseOfPython()
    {
        Assert.NotEmpty(golden.Rows);
        var results = new (int Count, List<string> Mismatches)[golden.Rows.Length];
        Parallel.For(0, golden.Rows.Length, k => results[k] = Compare(golden.Rows[k]));
        var mismatches = results.SelectMany(r => r.Mismatches).ToList();
        var count = results.Sum(r => r.Count);
        Assert.True(mismatches.Count == 0,
            $"{mismatches.Count} of {count} results differ from Python:\n" + string.Join("\n", mismatches.Take(50)));
    }

    private static (int Count, List<string> Mismatches) Compare(string line)
    {
        using var doc = JsonDocument.Parse(line);
        var row = doc.RootElement;
        var w = row.GetProperty("w").GetString()!;
        var fields = new Dictionary<string, Func<object?>>
        {
            ["tk"] = () => Call(() => EiyomiReader.ToKatakana(w)),
            ["tkn"] = () => Call(() => EiyomiReader.ToKatakana(w, exceptions: false)),
            ["rw"] = () => Call(() => EiyomiReader.ReadWord(w)),
            ["sw"] = () => Call(() => EiyomiReader.SplitWords(w)),
            ["ia"] = () => Call(() => EiyomiReader.IsAcronym(w)),
            ["it"] = () => Call(() => EiyomiReader.IsTitle(w)),
            ["ro"] = () => Call(() => EiyomiReader.ReadOrdinal(w)),
            ["sl"] = () => Call(() => EiyomiReader.SpellLetters(w)),
        };
        // The phones of the engine, for a word of letters only (as golden.py writes them).
        if (Letters.IsMatch(w))
        {
            fields["ph"] = () => string.Join(" ", EiyomiReader.Engine.Phones(w.ToLowerInvariant()));
            fields["hp"] = () => string.Join(" ", EiyomiReader.Engine.HandPhones(w.ToLowerInvariant()));
        }
        var mismatches = new List<string>();
        foreach (var (field, f) in fields)
        {
            // A field golden.py did not write is a mismatch, not a result to skip.
            if (!row.TryGetProperty(field, out var expected))
            {
                mismatches.Add($"{field}({JsonSerializer.Serialize(w)}): missing from the golden file");
                continue;
            }
            var value = f();
            if (!Same(expected, value))
            {
                mismatches.Add($"{field}({JsonSerializer.Serialize(w)}): Python {expected}, C# {Show(value)}");
            }
        }
        return (fields.Count, mismatches);
    }

    [Fact]
    public void ReadingsAreTheSameFromManyThreads()
    {
        var words = golden.Rows
            .Select(line =>
            {
                using var doc = JsonDocument.Parse(line);
                return doc.RootElement.GetProperty("w").GetString()!;
            })
            .Where(w => w.Length < 40).Take(20_000).ToArray();
        var sequential = words.Select(w => Call(() => EiyomiReader.ReadWord(w))).ToArray();
        var parallel = new object?[words.Length];
        Parallel.For(0, words.Length, k => parallel[k] = Call(() => EiyomiReader.ReadWord(words[k])));
        Assert.Equal(sequential, parallel);
    }
}

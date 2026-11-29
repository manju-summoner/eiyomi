// Speed of the C# eiyomi: loading, the time of a reading, throughput on several threads and
// the time by word length. Run in Release:
//
//     dotnet run -c Release --project csharp/Eiyomi.Benchmarks
//
// Each measurement, and each set of words, runs in a process of its own (this program
// started again with --scenario), so the cache of readings starts empty and every word is
// read for the first time (a word is measured once, whatever its case). The words are those
// of tools/eiyomi/benchmark.py (the Python version), so the figures of the two can be
// compared:
//   dataset  every 23rd word of data/dataset_relabeled.jsonl (5,116 words)
//   eval     the words of data/eval (it.tsv, tech.tsv, unseen.tsv; 1,072 words)
// The throughput on threads is measured on every 5th dataset word, without the words
// read to warm up (22,509 words).
// Before measuring, every 23rd word from the 12th (the first 1,000) is read to warm up
// the JIT; those words are not measured.
using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Eiyomi;

var root = Assembly.GetExecutingAssembly().GetCustomAttributes<AssemblyMetadataAttribute>()
    .First(a => a.Key == "RepositoryRoot").Value!;

if (args.Length >= 2 && args[0] == "--scenario")
{
    Scenario(args[1], args.Length >= 3 ? int.Parse(args[2]) : 0, args.Length >= 4 ? args[3] : "");
    return;
}

Console.WriteLine($"C# eiyomi, .NET {Environment.Version}, {Environment.ProcessorCount} logical processors, GC: {(System.Runtime.GCSettings.IsServerGC ? "server" : "workstation")}");
Console.WriteLine();
var loads = Enumerable.Range(0, 3).Select(_ => Run("load")).ToList();
Console.WriteLine("| load | ms | managed heap MB | working set MB |");
Console.WriteLine("|---|---|---|---|");
foreach (var line in loads)
{
    Console.WriteLine(line);
}
Console.WriteLine();
Console.WriteLine("| function | words | mean ms | p50 ms | p95 ms | p99 ms | max ms | KB allocated |");
Console.WriteLine("|---|---|---|---|---|---|---|---|");
// Three runs of each, as the figures of a run vary by about 20 %.
foreach (var scenario in new[] { "tk", "tkn", "rw" })
{
    foreach (var set in new[] { "dataset", "eval" })
    {
        for (var run = 0; run < 3; run++)
        {
            Console.WriteLine(Run(scenario, 0, set));
        }
    }
}
Console.WriteLine();
Console.WriteLine("| ReadWord: threads | words | words/s |");
Console.WriteLine("|---|---|---|");
foreach (var threads in new[] { 1, 2, 4, 8, 16 })
{
    Console.WriteLine(Run("par", threads));
}
Console.WriteLine();
Console.WriteLine("| ToKatakana(exceptions: false): letters | mean ms |");
Console.WriteLine("|---|---|");
Console.WriteLine(Run("len"));

string Run(string scenario, int n = 0, string set = "")
{
    var start = new ProcessStartInfo(Environment.ProcessPath!)
    {
        RedirectStandardOutput = true,
        UseShellExecute = false,
        StandardOutputEncoding = Encoding.UTF8,
    };
    // Started as "dotnet Eiyomi.Benchmarks.dll", the process is dotnet: pass the DLL to it.
    if (Path.GetFileNameWithoutExtension(Environment.ProcessPath!).Equals("dotnet", StringComparison.OrdinalIgnoreCase))
    {
        start.ArgumentList.Add(Assembly.GetExecutingAssembly().Location);
    }
    start.ArgumentList.Add("--scenario");
    start.ArgumentList.Add(scenario);
    start.ArgumentList.Add(n.ToString());
    start.ArgumentList.Add(set);
    using var process = Process.Start(start)!;
    var output = process.StandardOutput.ReadToEnd().TrimEnd();
    process.WaitForExit();
    if (process.ExitCode != 0)
    {
        throw new InvalidOperationException($"--scenario {scenario} failed ({process.ExitCode})");
    }
    return output;
}

string[] Dataset()
{
    return File.ReadLines(Path.Combine(root, "data", "dataset_relabeled.jsonl"))
        .Where(line => line.Trim().Length > 0)
        .Select(line =>
        {
            using var doc = JsonDocument.Parse(line);
            return doc.RootElement.GetProperty("word").GetString()!;
        })
        .ToArray();
}

string[] WarmUp(string[] dataset) => dataset.Where((_, k) => k % 23 == 11).Take(1000).ToArray();

// The words of a set, each once whatever its case (the readings are cached by the lowercase
// word), and not the words read to warm up, which are cached already.
string[] Measured(string set, string[] dataset)
{
    var warm = WarmUp(dataset).Select(w => w.ToLowerInvariant()).ToHashSet();
    return (set == "dataset"
            ? dataset.Where((_, k) => k % 23 == 0)
            : new[] { "it", "tech", "unseen" }
                .SelectMany(name => File.ReadLines(Path.Combine(root, "data", "eval", name + ".tsv")).Skip(1))
                .Where(line => line.Trim().Length > 0)
                .Select(line => line.Split('\t')[0]))
        .Where(w => !warm.Contains(w.ToLowerInvariant()))
        .DistinctBy(w => w.ToLowerInvariant())
        .ToArray();
}

void Scenario(string scenario, int n, string set)
{
    Console.OutputEncoding = Encoding.UTF8;
    if (scenario == "load")
    {
        var before = Process.GetCurrentProcess().WorkingSet64;
        var sw = Stopwatch.StartNew();
        EiyomiReader.Preload();
        var ms = sw.Elapsed.TotalMilliseconds;
        var heap = GC.GetTotalMemory(true);
        var proc = Process.GetCurrentProcess();
        proc.Refresh();
        Console.WriteLine($"| Preload | {ms:F0} | {heap / 1e6:F1} | +{(proc.WorkingSet64 - before) / 1e6:F0} |");
        return;
    }
    var dataset = Dataset();
    EiyomiReader.Preload();
    foreach (var w in WarmUp(dataset))
    {
        EiyomiReader.ToKatakana(w);
        EiyomiReader.ToKatakana(w, exceptions: false);
        EiyomiReader.ReadWord(w);
    }
    // The JIT compiles the hot methods again with full optimization on a background thread;
    // without this wait a short measurement runs partly on the first, slower code.
    Thread.Sleep(2000);
    if (scenario == "par")
    {
        // More words than the other measurements, so that a run takes seconds.
        var many = dataset.Where((_, k) => k % 5 == 0 && k % 23 != 11).ToArray();
        var sw = Stopwatch.StartNew();
        Parallel.ForEach(many, new ParallelOptions { MaxDegreeOfParallelism = n }, w => EiyomiReader.ReadWord(w));
        Console.WriteLine($"| {n} | {many.Length} | {many.Length / sw.Elapsed.TotalSeconds:F0} |");
        return;
    }
    if (scenario == "len")
    {
        // Words of a length made by joining dataset words in order (each one new). The first
        // round (length 20) is not reported: it warms up the code paths of long words.
        var k = 0;
        var used = new HashSet<string>(dataset.Select(w => w.ToLowerInvariant()));
        foreach (var (len, round) in new[] { 20, 5, 10, 20, 50, 100, 300, 1000 }.Select((len, round) => (len, round)))
        {
            var made = new List<string>();
            while (made.Count < (len >= 300 ? 20 : 200))
            {
                var sb = new StringBuilder();
                while (sb.Length < len)
                {
                    sb.Append(dataset[(k++ * 7919) % dataset.Length]);
                }
                // A word read before (or a dataset word, read to warm up) would be cached.
                var w = sb.ToString(0, len);
                if (used.Add(w))
                {
                    made.Add(w);
                }
            }
            var sw = Stopwatch.StartNew();
            foreach (var w in made)
            {
                EiyomiReader.ToKatakana(w, exceptions: false);
            }
            if (round > 0)
            {
                Console.WriteLine($"| {len} | {sw.Elapsed.TotalMilliseconds / made.Count:F3} |");
            }
        }
        return;
    }
    var words = Measured(set, dataset);
    var (name, f) = scenario switch
    {
        "tk" => ("ToKatakana", (Func<string, string>)(w => EiyomiReader.ToKatakana(w))),
        "tkn" => ("ToKatakana(exceptions: false)", w => EiyomiReader.ToKatakana(w, exceptions: false)),
        "rw" => ("ReadWord", EiyomiReader.ReadWord),
        _ => throw new ArgumentException(scenario),
    };
    Report(name, set, words, f);
    if (scenario == "tk")
    {
        Report("ToKatakana (the same words again)", set, words, f);
    }
}

static void Report(string name, string set, string[] words, Func<string, string> f)
{
    var times = new double[words.Length];
    var alloc = GC.GetAllocatedBytesForCurrentThread();
    var total = Stopwatch.StartNew();
    for (var k = 0; k < words.Length; k++)
    {
        var t = Stopwatch.GetTimestamp();
        f(words[k]);
        times[k] = Stopwatch.GetElapsedTime(t).TotalMilliseconds;
    }
    var all = total.Elapsed.TotalMilliseconds;
    var kb = (GC.GetAllocatedBytesForCurrentThread() - alloc) / (double)words.Length / 1000;
    Array.Sort(times);
    double P(double q) => times[(int)Math.Min(times.Length - 1, q * times.Length)];
    Console.WriteLine($"| {name} | {set} | {all / words.Length:F3} | {P(0.5):F3} | {P(0.95):F3} | {P(0.99):F3} | {times[^1]:F1} | {kb:F0} |");
}

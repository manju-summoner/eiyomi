namespace Eiyomi.Tests;

/// <summary>The examples of the README and the handling of null.</summary>
public sealed class EiyomiReaderTests
{
    [Theory]
    [InlineData("station", "ステーション")]
    [InlineData("Station", "ステーション")]
    [InlineData("responds", "レスポンズ")]
    public void ToKatakana(string word, string expected) => Assert.Equal(expected, EiyomiReader.ToKatakana(word));

    [Theory]
    [InlineData("OpenAI's", "オープンエーアイズ")]
    [InlineData("21st", "トゥエンティーファースト")]
    [InlineData("Mr.", "ミスター")]
    [InlineData("It's", "イッツ")]
    public void ReadWord(string word, string expected) => Assert.Equal(expected, EiyomiReader.ReadWord(word));

    [Fact]
    public void Examples()
    {
        Assert.Equal("トゥエンティーファースト", EiyomiReader.ReadOrdinal("21st"));
        Assert.Null(EiyomiReader.ReadOrdinal("21"));
        Assert.Equal(["HTML", "Parser"], EiyomiReader.SplitWords("HTMLParser"));
        Assert.True(EiyomiReader.IsAcronym("HTML"));
        Assert.Equal("エイチティーエムエル", EiyomiReader.SpellLetters("HTML"));
        Assert.True(EiyomiReader.IsTitle("Mr."));
        Assert.False(EiyomiReader.IsTitle("MR"));
        Assert.Equal("ミスター", EiyomiReader.Titles["mr"]);
    }

    [Fact]
    public void NotAWord()
    {
        Assert.Throws<ArgumentException>(() => EiyomiReader.ToKatakana("a b"));
        Assert.Throws<ArgumentException>(() => EiyomiReader.ToKatakana(""));
        Assert.Throws<ArgumentException>(() => EiyomiReader.ReadWord("word."));
    }

    [Fact]
    public void Null()
    {
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.ToKatakana(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.ReadWord(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.ReadOrdinal(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.SplitWords(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.IsAcronym(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.SpellLetters(null!));
        Assert.Throws<ArgumentNullException>(() => EiyomiReader.IsTitle(null!));
    }

    [Fact]
    public void ManyNotEndings()
    {
        // n't after n't is read in a loop, not with a stack frame for each: on a thread with a
        // small stack, a frame for each would overflow it (and end the process).
        const int count = 5000;
        var word = "x" + string.Concat(Enumerable.Repeat("'n't", count));
        var expected = EiyomiReader.ToKatakana("x") + string.Concat(Enumerable.Repeat("ント", count));
        string? toKatakana = null, readWord = null;
        var thread = new Thread(() =>
        {
            toKatakana = EiyomiReader.ToKatakana(word);
            readWord = EiyomiReader.ReadWord(word);
        }, maxStackSize: 128 * 1024);
        thread.Start();
        thread.Join();
        Assert.Equal(expected, toKatakana);
        Assert.Equal(expected, readWord);
    }

    [Fact]
    public void LongWordsAreFast()
    {
        // Linear in the length (these were slow in the Python version once).
        var watch = System.Diagnostics.Stopwatch.StartNew();
        EiyomiReader.Preload();
        watch.Restart();
        foreach (var word in new[] { new string('w', 3000), string.Concat(Enumerable.Repeat("oe", 1000)), string.Concat(Enumerable.Repeat("iate", 500)) })
        {
            Assert.NotEmpty(EiyomiReader.ToKatakana(word));
        }
        Assert.True(watch.Elapsed < TimeSpan.FromSeconds(10), watch.Elapsed.ToString());
    }
}

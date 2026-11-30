namespace Eiyomi.Tests;

/// <summary>The readers of the shared data files hand_rules.tsv and words.tsv.</summary>
public sealed class DataFileTests
{
    private const string RuleHeader = "chunk\tout\tleft\tright\tsrc\tflags\tnote\n";

    // The words.tsv embedded in the DLL.
    private static readonly string WordsText = ReadResource("Eiyomi.words.tsv");

    private static string ReadResource(string name)
    {
        using var reader = EiyomiReader.OpenResource(name);
        return reader.ReadToEnd().ReplaceLineEndings("\n");
    }

    [Theory]
    [InlineData("a\ta\n")]                                        // no column names
    [InlineData(RuleHeader + "a\ta\t\t\tphonics\tbig\n")]         // unknown flags
    [InlineData(RuleHeader + "a\ta\t\t\tsomewhere\n")]            // unknown source
    [InlineData(RuleHeader + "a\tx\t\t\tphonics\n")]              // unknown phone
    [InlineData(RuleHeader + "\ta\t\t\tphonics\n")]               // no chunk
    [InlineData(RuleHeader + "Ation\ta\t\t\tphonics\n")]          // a chunk not in lowercase
    [InlineData(RuleHeader + "a\ta\t\t\tphonics\t\tnote\textra\n")] // too many columns
    [InlineData(RuleHeader + "a\ta\t[ab\t\tphonics\n")]           // a context that is not a regular expression
    public void InvalidRuleFilesThrow(string text) =>
        Assert.Throws<InvalidDataException>(() => HandRules.Load(new StringReader(text)));

    [Fact]
    public void RuleFileWithCommentsAndEmptyColumns()
    {
        var rules = HandRules.Load(new StringReader(
            "# a comment\r\n" + RuleHeader.Replace("\n", "\r\n") + "a\ta\t\t\tphonics\r\ne\t\t#C*\t#\ttuned\toverride\r\n"));
        Assert.Equal(
            [("a", "a", "", "", false), ("e", "", "#C*", "#", true)],
            rules.Select(r => (r.Chunk, r.Out, r.Left, r.Right, r.Override)));
    }

    [Theory]
    [InlineData("letter\tz\tゼット\n", "")]                          // a letter missing
    [InlineData("number\t7\tセブン\n", "")]                          // a number missing
    [InlineData("table\tkey\tkana\tflags\n", "")]                   // no column names
    public void WordFilesWithoutARowThrow(string row, string replacement)
    {
        Assert.Contains(row, WordsText);
        var text = WordsText.Replace(row, replacement);
        Assert.Throws<InvalidDataException>(() => WordTables.Load(new StringReader(text)));
    }

    [Theory]
    [InlineData("letter\tz\tゼット\n")]                     // a key given twice
    [InlineData("colour\tred\tレッド\n")]                   // unknown table
    [InlineData("title\tmx\tミックス\tsome case\n")]        // unknown flags
    [InlineData("title\tmx\n")]                            // no kana
    [InlineData("s_contraction\tthose\tゾーズ\n")]          // a kana where none is
    [InlineData("ordinal\t21\tトゥエンティーファースト\n")]  // not a number word
    [InlineData("title\tRev\tレブ\n")]                    // a key not in lowercase
    [InlineData("number\t1000000000000\tトリリオン\n")]     // a number the table does not have
    public void WordFilesWithAnInvalidRowThrow(string row) =>
        Assert.Throws<InvalidDataException>(() => WordTables.Load(new StringReader(WordsText + row)));

    [Fact]
    public void NumberWordsWithTheSameKanaThrow()
    {
        var text = WordsText.Replace("number\t7\tセブン\n", "number\t7\tシックス\n");
        Assert.NotEqual(WordsText, text);
        Assert.Throws<InvalidDataException>(() => WordTables.Load(new StringReader(text)));
    }

    [Fact]
    public void WordFileWithCrlfLoadsTheSame()
    {
        var lf = WordTables.Load(new StringReader(WordsText));
        var crlf = WordTables.Load(new StringReader(WordsText.Replace("\n", "\r\n")));
        Assert.Equal(lf.LetterNames, crlf.LetterNames);
        Assert.Equal(lf.Titles, crlf.Titles);
        Assert.Equal(lf.AnyCase, crlf.AnyCase);
        Assert.Equal(lf.Numbers, crlf.Numbers);
        Assert.Equal(lf.OrdinalOf, crlf.OrdinalOf);
        Assert.Equal(lf.SWords, crlf.SWords);
        Assert.Equal(lf.ApostropheEndings, crlf.ApostropheEndings);
    }
}

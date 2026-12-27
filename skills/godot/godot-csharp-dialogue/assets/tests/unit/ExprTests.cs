using System.Collections.Generic;
using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>The language of conditions and values: just enough to decide and count.</summary>
public class ExprTests
{
    private static readonly IVariables Vars = new DictionaryVariables(new Dictionary<string, object>
    {
        ["scrap"] = 20, ["trust"] = 2.0, ["met"] = true, ["name"] = "T-7", ["empty"] = "",
    });

    [Theory]
    [InlineData("1 + 2", 3.0)]
    [InlineData("scrap - 5", 15.0)]
    [InlineData("-scrap + 1", -19.0)]
    [InlineData("2.5 + trust", 4.5)]
    [InlineData("(1 + 2) - (3 - 4)", 4.0)]
    public void Arithmetic(string text, double expected) => Assert.Equal(expected, Expr.Eval(text, Vars));

    [Theory]
    [InlineData("scrap >= 15", true)]
    [InlineData("scrap < 15", false)]
    [InlineData("trust == 2", true)]
    [InlineData("trust != 2", false)]
    [InlineData("met and scrap > 10", true)]
    [InlineData("not met or trust > 5", false)]
    [InlineData("not (met and trust > 5)", true)]
    [InlineData("name == 'T-7'", true)]
    [InlineData("name == \"T-7\"", true)]
    [InlineData("empty == ''", true)]
    [InlineData("'a' < 'b'", true)]
    public void Conditions(string text, bool expected) => Assert.Equal(expected, Expr.Eval(text, Vars));

    [Fact]
    public void AndBindsTighterThanOr() => Assert.Equal(true, Expr.Eval("true or false and false", Vars));

    [Fact]
    public void TextsJoinWithPlus() => Assert.Equal("T-7!", Expr.Eval("name + '!'", Vars));

    [Fact]
    public void ItKnowsTheNamesItReads() =>
        Assert.Equal(new[] { "met", "scrap", "trust" }, Expr.Parse("met and scrap > trust + 1").Names);

    [Theory]
    [InlineData("scrap >")]
    [InlineData("(1 + 2")]
    [InlineData("1 + * 2")]
    [InlineData("'open")]
    [InlineData("scrap >= 15 15")]
    [InlineData("")]
    public void ASyntaxErrorSaysWhere(string text)
    {
        var error = Assert.Throws<ExprException>(() => Expr.Parse(text));
        Assert.Contains(text.Length == 0 ? "empty" : "at", error.Message);
    }

    [Fact]
    public void AnUnknownNameIsARuntimeError() =>
        Assert.Throws<DialogueRuntimeException>(() => Expr.Eval("missing > 1", Vars));

    [Fact]
    public void ComparingATextWithANumberIsARuntimeError() =>
        Assert.Throws<DialogueRuntimeException>(() => Expr.Eval("name > 1", Vars));

    [Theory]
    [InlineData(3.0, "3")]
    [InlineData(2.5, "2.5")]
    [InlineData(true, "true")]
    [InlineData("hello", "hello")]
    public void ValuesPrintPlainly(object value, string text) => Assert.Equal(text, Expr.Format(value));

    [Fact]
    public void InterpolationEvaluatesEachBraceAndEscapesDoubleBraces()
    {
        Assert.Equal("You carry 20 scrap, 21 after this one. {literal}",
            TextTemplate.Interpolate("You carry {scrap} scrap, {scrap + 1} after this one. {{literal}}", Vars));
        Assert.Equal(new[] { "scrap", "scrap + 1" }, TextTemplate.Expressions("{scrap} and {scrap + 1}"));
        Assert.Throws<ExprException>(() => TextTemplate.Expressions("Open {scrap"));
    }
}

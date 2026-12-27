// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace Dialogue;

/// <summary>
/// Dialogue expressions: conditions (`if`), values (`set`) and what goes between braces in
/// a text. Numbers (double), texts ('…' or "…"), true/false, variables, `+ -`, comparisons and
/// `and or not` with parentheses. Parsed once (recursive descent into a tree) and evaluated
/// many times; a syntax error is an ExprException when parsing, a data error a
/// DialogueRuntimeException when evaluating.
/// </summary>
public abstract class Expr
{
    private static readonly ConcurrentDictionary<string, Expr> Cache = new();

    /// <summary>The variables it reads, sorted.</summary>
    public IReadOnlyList<string> Names { get; private set; } = Array.Empty<string>();

    public abstract object Evaluate(IVariables vars);

    public static Expr Parse(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
            throw new ExprException("empty expression", 0);
        var parser = new Parser(text);
        Expr expr = parser.ParseAll();
        expr.Names = parser.Names.OrderBy(n => n, StringComparer.Ordinal).ToArray();
        return expr;
    }

    /// <summary>Parses (with a cache) and evaluates.</summary>
    public static object Eval(string text, IVariables vars) => Cache.GetOrAdd(text, Parse).Evaluate(vars);

    public static bool Truthy(object value) => value switch
    {
        bool b => b,
        double d => d != 0.0,
        string s => s.Length > 0,
        _ => false,
    };

    /// <summary>A value as the player will see it: 3 and not 3.0; true; the text as is.</summary>
    public static string Format(object value) => value switch
    {
        double d => d.ToString("0.###", CultureInfo.InvariantCulture),
        bool b => b ? "true" : "false",
        null => "",
        _ => Convert.ToString(value, CultureInfo.InvariantCulture),
    };

    /// <summary>Numbers of any type become double and an enum its name; the rest stays as it is.</summary>
    public static object Normalize(object value) => value switch
    {
        int or long or float or short or byte or decimal or uint or ulong or ushort or sbyte
            => Convert.ToDouble(value, CultureInfo.InvariantCulture),
        Enum e => e.ToString(),
        _ => value,
    };

    private sealed class Literal : Expr
    {
        private readonly object _value;
        public Literal(object value) => _value = value;
        public override object Evaluate(IVariables vars) => _value;
    }

    private sealed class Variable : Expr
    {
        private readonly string _name;
        public Variable(string name) => _name = name;

        public override object Evaluate(IVariables vars) =>
            vars != null && vars.TryGet(_name, out object value) ? Normalize(value)
                : throw new DialogueRuntimeException($"unknown variable '{_name}'");
    }

    private sealed class Unary : Expr
    {
        private readonly string _op;
        private readonly Expr _operand;
        public Unary(string op, Expr operand) => (_op, _operand) = (op, operand);

        public override object Evaluate(IVariables vars)
        {
            object v = _operand.Evaluate(vars);
            return _op == "not" ? !Truthy(v) : -Number(v, "-");
        }
    }

    /// <summary>`c ? a : b`: only the chosen branch is evaluated (the other may read what does not exist yet).</summary>
    private sealed class Choice : Expr
    {
        private readonly Expr _test, _yes, _no;
        public Choice(Expr test, Expr yes, Expr no) => (_test, _yes, _no) = (test, yes, no);

        public override object Evaluate(IVariables vars) => Truthy(_test.Evaluate(vars)) ? _yes.Evaluate(vars) : _no.Evaluate(vars);
    }

    private sealed class Binary : Expr
    {
        private readonly string _op;
        private readonly Expr _left, _right;
        public Binary(string op, Expr left, Expr right) => (_op, _left, _right) = (op, left, right);

        public override object Evaluate(IVariables vars)
        {
            if (_op == "and")
                return Truthy(_left.Evaluate(vars)) && Truthy(_right.Evaluate(vars));
            if (_op == "or")
                return Truthy(_left.Evaluate(vars)) || Truthy(_right.Evaluate(vars));
            object a = _left.Evaluate(vars), b = _right.Evaluate(vars);
            switch (_op)
            {
                case "+":
                    return a is string || b is string ? Format(a) + Format(b) : Number(a, "+") + Number(b, "+");
                case "-":
                    return Number(a, "-") - Number(b, "-");
                case "==":
                    return Equals(a, b);
                case "!=":
                    return !Equals(a, b);
            }
            int order = a switch
            {
                double x when b is double y => x.CompareTo(y),
                string x when b is string y => string.CompareOrdinal(x, y),
                _ => throw new DialogueRuntimeException($"cannot compare {Format(a)} with {Format(b)} using {_op}"),
            };
            return _op switch { "<" => order < 0, "<=" => order <= 0, ">" => order > 0, _ => order >= 0 };
        }
    }

    private static double Number(object v, string op) =>
        v is double d ? d : throw new DialogueRuntimeException($"'{op}' needs a number, got {Format(v)}");

    // --- The parser ---------------------------------------------------------------------------

    private enum Kind { Number, Text, Name, Word, Symbol, End }

    private readonly record struct Token(Kind Kind, string Text, object Value, int At);

    private sealed class Parser
    {
        private static readonly HashSet<string> Words = new() { "and", "or", "not", "true", "false" };
        private static readonly string[] Symbols = { "==", "!=", "<=", ">=", "<", ">", "+", "-", "(", ")", "?", ":" };
        private readonly List<Token> _tokens = new();
        private int _pos;

        public HashSet<string> Names { get; } = new(StringComparer.Ordinal);

        public Parser(string text) => Tokenize(text);

        public Expr ParseAll()
        {
            Expr expr = Conditional();
            Token rest = Peek;
            return rest.Kind == Kind.End ? expr : throw new ExprException($"unexpected '{rest.Text}' at {rest.At}", rest.At);
        }

        private Token Peek => _tokens[_pos];

        private bool Accept(string text)
        {
            if (Peek.Kind is Kind.Word or Kind.Symbol && Peek.Text == text)
            {
                _pos++;
                return true;
            }
            return false;
        }

        // `c ? a : b`: the lowest precedence, right-associative (a ? b : c ? d : e).
        private Expr Conditional()
        {
            Expr test = Or();
            if (!Accept("?"))
                return test;
            Expr yes = Conditional();
            if (!Accept(":"))
                throw new ExprException($"missing ':' at {Peek.At}", Peek.At);
            return new Choice(test, yes, Conditional());
        }

        private Expr Or()
        {
            Expr left = And();
            while (Accept("or"))
                left = new Binary("or", left, And());
            return left;
        }

        private Expr And()
        {
            Expr left = Not();
            while (Accept("and"))
                left = new Binary("and", left, Not());
            return left;
        }

        private Expr Not() => Accept("not") ? new Unary("not", Not()) : Comparison();

        private Expr Comparison()
        {
            Expr left = Sum();
            foreach (string op in new[] { "==", "!=", "<=", ">=", "<", ">" })
                if (Accept(op))
                    return new Binary(op, left, Sum());
            return left;
        }

        private Expr Sum()
        {
            Expr left = Sign();
            while (true)
            {
                if (Accept("+"))
                    left = new Binary("+", left, Sign());
                else if (Accept("-"))
                    left = new Binary("-", left, Sign());
                else
                    return left;
            }
        }

        private Expr Sign() => Accept("-") ? new Unary("-", Sign()) : Primary();

        private Expr Primary()
        {
            Token t = Peek;
            switch (t.Kind)
            {
                case Kind.Number:
                case Kind.Text:
                    _pos++;
                    return new Literal(t.Value);
                case Kind.Name:
                    _pos++;
                    Names.Add(t.Text);
                    return new Variable(t.Text);
                case Kind.Word when t.Text is "true" or "false":
                    _pos++;
                    return new Literal(t.Text == "true");
            }
            if (Accept("("))
            {
                Expr inner = Conditional();
                return Accept(")") ? inner : throw new ExprException($"missing ')' at {Peek.At}", Peek.At);
            }
            string what = t.Kind == Kind.End ? "end of expression" : $"'{t.Text}'";
            throw new ExprException($"expected a value, found {what} at {t.At}", t.At);
        }

        private void Tokenize(string text)
        {
            int i = 0;
            while (i < text.Length)
            {
                char c = text[i];
                if (char.IsWhiteSpace(c))
                {
                    i++;
                    continue;
                }
                int start = i;
                if (char.IsDigit(c) || (c == '.' && i + 1 < text.Length && char.IsDigit(text[i + 1])))
                {
                    while (i < text.Length && (char.IsDigit(text[i]) || text[i] == '.'))
                        i++;
                    string number = text[start..i];
                    if (!double.TryParse(number, NumberStyles.Float, CultureInfo.InvariantCulture, out double value))
                        throw new ExprException($"bad number '{number}' at {start}", start);
                    _tokens.Add(new Token(Kind.Number, number, value, start));
                }
                else if (c is '\'' or '"')
                {
                    int end = text.IndexOf(c, i + 1);
                    if (end < 0)
                        throw new ExprException($"unclosed text at {start}", start);
                    _tokens.Add(new Token(Kind.Text, text[start..(end + 1)], text[(i + 1)..end], start));
                    i = end + 1;
                }
                else if (c == MachineValues.Sigil)
                {
                    int end = MachineValues.NameEnd(text, i);
                    if (end < 0)
                        throw new ExprException($"'$' at {i} needs a name ($robot.Battery)", i);
                    _tokens.Add(new Token(Kind.Name, text[start..end], null, start));
                    i = end;
                }
                else if (char.IsLetter(c) || c == '_')
                {
                    while (i < text.Length && (char.IsLetterOrDigit(text[i]) || text[i] == '_'))
                        i++;
                    string word = text[start..i];
                    _tokens.Add(new Token(Words.Contains(word) ? Kind.Word : Kind.Name, word, null, start));
                }
                else
                {
                    string symbol = Symbols.FirstOrDefault(s => string.CompareOrdinal(text, i, s, 0, s.Length) == 0)
                        ?? throw new ExprException($"unexpected '{c}' at {i}", i);
                    _tokens.Add(new Token(Kind.Symbol, symbol, null, start));
                    i += symbol.Length;
                }
            }
            _tokens.Add(new Token(Kind.End, "", null, text.Length));
        }
    }
}

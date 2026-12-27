// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Text;

namespace Dialogue;

/// <summary>
/// Text with placeholders: each `{expression}` is replaced by its value; `{{` and `}}` are literal braces.
/// (Braces do not clash with BBCode, which uses square brackets.)
/// </summary>
public static class TextTemplate
{
    public static string Interpolate(string text, IVariables vars)
    {
        if (string.IsNullOrEmpty(text) || text.IndexOf('{') < 0 && text.IndexOf('}') < 0)
            return text ?? "";
        var result = new StringBuilder(text.Length);
        Walk(text, literal => result.Append(literal), expr => result.Append(Expr.Format(Expr.Eval(expr, vars))));
        return result.ToString();
    }

    /// <summary>The expressions between braces, checked (a badly written or unclosed one throws ExprException).</summary>
    public static IReadOnlyList<string> Expressions(string text)
    {
        var found = new List<string>();
        Walk(text ?? "", _ => { }, expr =>
        {
            Expr.Parse(expr);
            found.Add(expr);
        });
        return found;
    }

    private static void Walk(string text, System.Action<string> literal, System.Action<string> expression)
    {
        int i = 0;
        while (i < text.Length)
        {
            char c = text[i];
            if (c == '{' && i + 1 < text.Length && text[i + 1] == '{' || c == '}' && i + 1 < text.Length && text[i + 1] == '}')
            {
                literal(c.ToString());
                i += 2;
            }
            else if (c == '{')
            {
                int end = text.IndexOf('}', i + 1);
                if (end < 0)
                    throw new ExprException($"unclosed brace at {i}", i);
                expression(text[(i + 1)..end].Trim());
                i = end + 1;
            }
            else
            {
                int next = text.IndexOfAny(new[] { '{', '}' }, i + 1);
                int stop = next < 0 ? text.Length : next;
                literal(text[i..stop]);
                i = stop;
            }
        }
    }
}

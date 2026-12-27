// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Text;

namespace Dialogue;

/// <summary>
/// Text with placeholders: each `{expression}` is replaced by its value; `{{` and `}}` are literal braces.
/// A name such as `$robot.Battery` is a placeholder holding only that name (a value of a machine,
/// MachineValues); `$$` is a literal `$`, and a `$` not followed by a letter (`$5`) is text. (Neither
/// braces nor `$` clash with BBCode, which uses square brackets.)
/// </summary>
public static class TextTemplate
{
    public static string Interpolate(string text, IVariables vars)
    {
        if (string.IsNullOrEmpty(text) || text.IndexOfAny(Special) < 0)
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

    private static readonly char[] Special = { '{', '}', MachineValues.Sigil };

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
            else if (c == MachineValues.Sigil)
            {
                int end = i + 1 < text.Length && text[i + 1] == MachineValues.Sigil ? -1 : MachineValues.NameEnd(text, i);
                if (end < 0)
                {
                    literal(MachineValues.Sigil.ToString());
                    i += i + 1 < text.Length && text[i + 1] == MachineValues.Sigil ? 2 : 1;
                }
                else
                {
                    expression(text[i..end]);
                    i = end;
                }
            }
            else
            {
                int next = text.IndexOfAny(Special, i + 1);
                int stop = next < 0 ? text.Length : next;
                literal(text[i..stop]);
                i = stop;
            }
        }
    }
}

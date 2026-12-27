// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace Dialogue;

/// <summary>
/// Translates a line before it is interpolated. The key is "conversation:node" (or
/// "conversation:node:choice" for the text of a choice); `source` is the original text.
/// </summary>
public interface ITranslator
{
    string Translate(string key, string source);
}

/// <summary>Translations from a dictionary; whatever is missing stays as the original.</summary>
public sealed class DictionaryTranslator : ITranslator
{
    private readonly IReadOnlyDictionary<string, string> _texts;

    public DictionaryTranslator(IReadOnlyDictionary<string, string> texts) => _texts = texts;

    public string Translate(string key, string source) => _texts.TryGetValue(key, out string text) ? text : source;
}

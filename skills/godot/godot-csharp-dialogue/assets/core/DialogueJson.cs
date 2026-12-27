// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Dialogue;

/// <summary>
/// Conversations in JSON (with comments and trailing commas). In `set`, a text is an expression
/// and a literal (true, 3) is stored as the expression that writes it ("true", "3").
/// </summary>
public static class DialogueJson
{
    private static readonly JsonSerializerOptions Options = new()
    {
        PropertyNameCaseInsensitive = true,
        ReadCommentHandling = JsonCommentHandling.Skip,
        AllowTrailingCommas = true,
        Converters = { new ExpressionConverter() },
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
    };

    public static DialogueGraph Parse(string json, string id = "")
    {
        try
        {
            DialogueGraph graph = JsonSerializer.Deserialize<DialogueGraph>(json, Options)
                ?? throw new DialogueFormatException($"dialogue '{id}': empty document");
            if (string.IsNullOrEmpty(graph.Id))
                graph.Id = id;
            return graph;
        }
        catch (JsonException e)
        {
            throw new DialogueFormatException($"dialogue '{id}': {e.Message}", e);
        }
    }

    public static string Write(DialogueGraph graph) =>
        JsonSerializer.Serialize(graph, new JsonSerializerOptions(Options)
        {
            WriteIndented = true,
            DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingDefault,
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        });

    /// <summary>The values of `set`: any JSON literal becomes the expression that writes it.</summary>
    private sealed class ExpressionConverter : JsonConverter<Dictionary<string, string>>
    {
        public override Dictionary<string, string> Read(ref Utf8JsonReader reader, Type type, JsonSerializerOptions options)
        {
            if (reader.TokenType != JsonTokenType.StartObject)
                throw new JsonException("'set' must be an object");
            var result = new Dictionary<string, string>(StringComparer.Ordinal);
            while (reader.Read() && reader.TokenType != JsonTokenType.EndObject)
            {
                string name = reader.GetString();
                reader.Read();
                result[name] = reader.TokenType switch
                {
                    JsonTokenType.String => reader.GetString(),
                    JsonTokenType.True => "true",
                    JsonTokenType.False => "false",
                    JsonTokenType.Number => reader.GetDouble().ToString("R", CultureInfo.InvariantCulture),
                    _ => throw new JsonException($"'set.{name}' must be a text, a number or true/false"),
                };
            }
            return result;
        }

        public override void Write(Utf8JsonWriter writer, Dictionary<string, string> value, JsonSerializerOptions options)
        {
            writer.WriteStartObject();
            foreach (var (name, expression) in value)
                writer.WriteString(name, expression);
            writer.WriteEndObject();
        }
    }
}

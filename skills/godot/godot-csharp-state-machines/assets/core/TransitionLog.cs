// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Text;

namespace Fsm;

/// <summary>The last N transitions of a machine, oldest first. Fixed size: adding never allocates.</summary>
public sealed class TransitionLog
{
    private readonly TransitionRecord[] _items;
    private int _start;

    public TransitionLog(int capacity)
    {
        if (capacity < 1)
            throw new ArgumentOutOfRangeException(nameof(capacity), capacity, "capacity must be at least 1");
        _items = new TransitionRecord[capacity];
    }

    public int Capacity => _items.Length;

    public int Count { get; private set; }

    /// <summary>0 is the oldest record still kept, Count - 1 the newest.</summary>
    public TransitionRecord this[int index]
    {
        get
        {
            if (index < 0 || index >= Count)
                throw new ArgumentOutOfRangeException(nameof(index), index, $"the log holds {Count} records");
            return _items[(_start + index) % _items.Length];
        }
    }

    public bool TryGetLast(out TransitionRecord record)
    {
        if (Count == 0)
        {
            record = default;
            return false;
        }
        record = this[Count - 1];
        return true;
    }

    public IEnumerable<TransitionRecord> Records
    {
        get
        {
            for (int i = 0; i < Count; i++)
                yield return this[i];
        }
    }

    public void Clear()
    {
        _start = 0;
        Count = 0;
    }

    /// <summary>
    /// The states visited, joined with '>': "move>attack>attack>move". Starts with the state the
    /// first kept record left (unless it is a Start); Blocked, LoopAborted, Stop and Removed records
    /// add nothing.
    /// </summary>
    public string Path()
    {
        var text = new StringBuilder();
        for (int i = 0; i < Count; i++)
        {
            TransitionRecord record = this[i];
            if (record.Kind is TransitionKind.Blocked or TransitionKind.LoopAborted or TransitionKind.Stop
                or TransitionKind.Removed)
                continue;
            if (text.Length == 0 && record.Kind != TransitionKind.Start && record.From.Length > 0)
                text.Append(record.From);
            if (text.Length > 0)
                text.Append('>');
            text.Append(record.To);
        }
        return text.ToString();
    }

    internal void Add(in TransitionRecord record)
    {
        if (Count < _items.Length)
        {
            _items[(_start + Count) % _items.Length] = record;
            Count++;
            return;
        }
        _items[_start] = record;
        _start = (_start + 1) % _items.Length;
    }
}

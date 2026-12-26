// Headless C# test runner for Godot 4.8 .NET.
// Copy into the project (for example res://tests/GodotTestRunner.cs), build, then run:
//   dotnet build
//   godot --headless --path . --script res://tests/GodotTestRunner.cs
//   godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter Wallet --timeout 5
// Exit code: 0 when every test passed, 1 on any failure, timeout, crash or when no test ran.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using Godot;

/// <summary>Marks a test. The method takes a <see cref="TestContext"/> and returns void or Task.</summary>
[AttributeUsage(AttributeTargets.Method)]
public sealed class GodotTestAttribute : Attribute
{
}

/// <summary>What a test gets: the tree, a fresh node to build in, checks and frame waits.</summary>
public sealed class TestContext
{
    internal readonly List<string> Failures = new();

    public TestContext(SceneTree tree, Node scratch)
    {
        Tree = tree;
        Scratch = scratch;
    }

    public SceneTree Tree { get; }

    /// <summary>Empty node inside the tree, freed after the test. Add what the test builds here.</summary>
    public Node Scratch { get; }

    public int Checks { get; private set; }

    public void Check(bool condition, string label)
    {
        Checks++;
        if (!condition)
            Failures.Add(label);
    }

    public void Equal<T>(T expected, T actual, string label) =>
        Check(EqualityComparer<T>.Default.Equals(expected, actual), $"{label}: expected {expected}, got {actual}");

    public async Task ProcessFrames(int count)
    {
        for (int i = 0; i < count; i++)
            await Tree.ToSignal(Tree, SceneTree.SignalName.ProcessFrame);
    }

    public async Task PhysicsFrames(int count)
    {
        for (int i = 0; i < count; i++)
            await Tree.ToSignal(Tree, SceneTree.SignalName.PhysicsFrame);
    }

    public async Task Seconds(double seconds) =>
        await Tree.ToSignal(Tree.CreateTimer(seconds), SceneTreeTimer.SignalName.Timeout);

    public T Load<T>(string path) where T : class => GD.Load<T>(path);
}

public partial class GodotTestRunner : SceneTree
{
    private string _filter = "";
    private double _timeout = 10.0;

    public override async void _Initialize()
    {
        int exitCode = 1;
        try
        {
            ParseArgs(OS.GetCmdlineUserArgs());
            // Root joins the tree on the first frame; autoloads are ready after it.
            await ToSignal(this, SceneTree.SignalName.ProcessFrame);
            exitCode = await RunAll();
        }
        catch (Exception e)
        {
            GD.PrintErr($"FAIL runner: {e}");
        }
        finally
        {
            // The tests made Godot objects from C# (timers, shapes, input events): let .NET finalize
            // them now, while the engine runs, not during its shutdown, where it aborts the process.
            GC.Collect();
            GC.WaitForPendingFinalizers();
            GC.Collect();
            await ToSignal(this, SceneTree.SignalName.ProcessFrame);
            // Without this a thrown exception leaves the process running until the CI timeout.
            Quit(exitCode);
        }
    }

    private void ParseArgs(string[] args)
    {
        for (int i = 0; i < args.Length - 1; i++)
        {
            if (args[i] == "--filter")
                _filter = args[i + 1];
            else if (args[i] == "--timeout" && double.TryParse(args[i + 1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out double t))
                _timeout = t;
        }
    }

    private static IEnumerable<MethodInfo> FindTests() =>
        typeof(GodotTestRunner).Assembly.GetTypes()
            .SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.Static | BindingFlags.Instance | BindingFlags.DeclaredOnly))
            .Where(m => m.GetCustomAttribute<GodotTestAttribute>() != null)
            .OrderBy(m => m.DeclaringType!.FullName).ThenBy(m => m.Name);

    private async Task<int> RunAll()
    {
        int passed = 0, failed = 0;
        foreach (MethodInfo method in FindTests())
        {
            string name = $"{method.DeclaringType!.Name}.{method.Name}";
            if (_filter != "" && !name.Contains(_filter, StringComparison.OrdinalIgnoreCase))
                continue;

            var scratch = new Node { Name = "TestScratch" };
            Root.AddChild(scratch);
            var context = new TestContext(this, scratch);
            string error = await RunOne(method, context);
            scratch.QueueFree();
            await ToSignal(this, SceneTree.SignalName.ProcessFrame);

            if (error == null && context.Failures.Count == 0 && context.Checks > 0)
            {
                passed++;
                continue;
            }
            failed++;
            if (error != null)
                GD.PrintErr($"FAIL {name}: {error}");
            else if (context.Checks == 0)
                GD.PrintErr($"FAIL {name}: made no checks");
            foreach (string failure in context.Failures)
                GD.PrintErr($"FAIL {name}: {failure}");
        }
        if (passed + failed == 0)
        {
            GD.PrintErr($"FAIL runner: no [GodotTest] methods matched '{_filter}'. Was the project rebuilt?");
            return 1;
        }
        GD.Print($"Results: {passed} passed, {failed} failed");
        return failed > 0 ? 1 : 0;
    }

    /// <summary>Returns null on success, otherwise why the test did not finish.</summary>
    private async Task<string> RunOne(MethodInfo method, TestContext context)
    {
        try
        {
            object target = method.IsStatic ? null : Activator.CreateInstance(method.DeclaringType!);
            object result = method.Invoke(target, new object[] { context });
            if (result is not Task task)
                return null;
            Task timeout = WaitSeconds(_timeout);
            if (await Task.WhenAny(task, timeout) != task)
                return $"timed out after {_timeout} s (an awaited signal never fired?)";
            await task; // Rethrows the test's exception, if any.
            return null;
        }
        catch (TargetInvocationException e) when (e.InnerException != null)
        {
            return e.InnerException.ToString();
        }
        catch (Exception e)
        {
            return e.ToString();
        }
    }

    private async Task WaitSeconds(double seconds) =>
        await ToSignal(CreateTimer(seconds, processAlways: true, processInPhysics: false, ignoreTimeScale: true), SceneTreeTimer.SignalName.Timeout);
}

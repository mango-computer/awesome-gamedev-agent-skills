---
name: godot-android-performance
description: >
  Godot 4 game that is slow, freezes or closes itself on Android devices: a repeatable process to
  measure on the device (in-game PERF log, adb logcat, simpleperf, dumpsys exit-info), classify the
  failure (GPU load, driver shader/pipeline compilation, loading, native crash, texture imports, APK
  size), isolate the cause with one discriminating test at a time and verify the fix. Use for "slow
  on my phone", a freeze when a level loads, a game that restarts or quits on Android, low FPS on
  mobile GPUs, or a large APK. Not for desktop profiling and frame budgets
  (`performance-optimization`) or export setup and signing (`godot-export`).
---

# Godot on Android: find what fails, then fix it

A process for any Android device and GPU. Use it to work out why a Godot game is slow, stalls or
dies on a phone, and which settings or code to change. Desktop and emulator runs miss the costs
that dominate on phones: GPU driver shader compilers, fill rate and memory bandwidth, and
platform memory checks that turn a harmless bug into a crash. So the device decides. Each step
produces evidence, and each change is kept or reverted on numbers from the same device and
route. Targets **Godot 4.8** (pipeline monitors need 4.4+) with the Mobile renderer, in GDScript
or C#.

## When to use

- The game is smooth on desktop but slow, jerky or frozen on one or more Android devices.
- The app closes, "restarts" or returns to the home screen, often with nothing in logcat.
- A scene takes many seconds to appear, especially on the first launch.
- The APK, or the game's memory use, is much larger than its content explains.

**Not this skill:** general frame budgets, pooling and CPU/GPU triage on any engine
(`performance-optimization`); presets, templates and signing (`godot-export`); shader maths
(`godot-shaders`); C# build errors (`godot-csharp`).

## The process

1. **Static check first.** Run the checker (path relative to this skill) and fix every
   `ERROR` and `WARNING`. These problems are common, cheap to fix and invisible on desktop:
   `python scripts/check_godot_android_perf.py path/to/project`. Exit 0 means no errors.
2. **Reproduce on the device, instrumented.** Add [perf_probe.gd](assets/perf_probe.gd) as an
   autoload, export a debug build, install it, play the same route each time and read
   `adb logcat -s godot:I`. A first launch and a later launch are different experiments
   (caches), so record which one each run was. Device setup and commands are in the reference.
3. **Classify the symptom from evidence**, not from the complaint:

   | Evidence in the log | Class |
   |---|---|
   | `PERF` fps below target, worst frame close to the average | A. Steady low frame rate |
   | `PERF stall N ms` lines | B. Freezes |
   | The process is gone; Godot logged no error | C. The process dies |
   | Large APK, high `vram=`, memory warnings | D. Size and memory |

4. **Narrow it down with discriminating tests.** Change one thing per run, and choose tests
   whose outcomes differ between the competing explanations. Halving the 3D resolution helps
   a lot if the frame is bound by pixels, and barely at all if it is bound by geometry.
   Keep a findings log: symptom, evidence, hypothesis, test, result. Write down the
   hypotheses a test disproved, too, so nobody chases them again.
5. **Fix the largest confirmed cause.** Rebuild, reinstall and re-measure the same route.
   Keep the change only if the numbers move by more than the run-to-run spread.
6. **Verify for longer than the failure took to appear.** Run at least twice as long as the
   failure needed to show up, on the busiest scene, on both a first launch and a later one.
   Then check that the OS recorded no new abnormal exit (class C).
7. **Lock it in.** Run the checker with `--strict` in CI, keep the probe in debug builds and
   commit the findings log. Report the device and GPU (the probe's `PERF start` line), the
   build type, and before and after numbers. Say what you could not test, such as other GPU
   vendors or a clean first install.

## Classify and narrow down

### A. Steady low frame rate

Compare `gpu=`, `cpu_render=` and the frame time from `fps=`:

- **`gpu=` close to the frame time** means the GPU is the limit. Find the costly part with one
  switch at a time, biggest suspect first:
  - **Pixels:** set `scaling_3d_scale` to 0.5. A large gain means fill rate or bandwidth:
    MSAA, glow and other post effects, overdraw, per-pixel lights. Keep a scale between 0.6
    and 0.8, and drop the effects that cost the most.
  - **Shadow passes:** turn the directional shadow off for one run. A large gain means fewer
    splits, a shorter distance or fewer casters.
  - **Geometry:** split triangles into the visible pass and the shadow pass (Pattern 2), then
    hide one group of nodes at a time to attribute them. Cut geometry at the source (simpler
    meshes, merged faces, LODs), and measure whether LOD actually lowers the visible count.
  - **Textures:** run the checker and watch `vram=`. 3D textures without GPU compression or
    mipmaps cost bandwidth on every frame.
- **Process time close to the frame time** means the CPU is the limit: scripts or physics.
  Time suspects with `PerfProbe.measure()` and the Godot profiler (`performance-optimization`).
- **Both small, but fps still low:** the cause is frame pacing, VSync or thermal throttling.
  Compare a ten-minute run against the first minute.

Apply the chosen settings in **every** scene, menus included (Pattern 1). A menu that keeps
the project-wide defaults can be the slowest screen in the game.

### B. Freezes

Each `PERF stall` line says how many pipelines were compiled during the stall.

- **Pipelines compiled > 0:** the GPU driver is compiling. Godot 4.4+ prepares pipelines when
  meshes load and nodes enter the tree, but each driver turns them into GPU code at its own
  speed, and on some phones that takes tens of seconds. To confirm it, profile the stall
  (simpleperf `--sort comm,dso`): CPU time in a GPU driver library under `/vendor/lib64/` on
  Godot's worker threads. Then:
  - **Make the work persist.** A later launch should no longer stall. If it still does,
    Godot's pipeline cache in `user://vulkan/` is not being saved (check its timestamp with
    `run-as`). This happens when the game dies before the next save. Lower
    `rendering/rendering_device/pipeline_cache/save_chunk_size_mb` (3.0 by default) and fix
    the crash.
  - **Do it behind a notice.** A frame blocked on compilation cannot draw, so show the notice
    *before* the heavy work (Pattern 3). Load effects that spawn later once, hidden, while
    the notice is up.
  - **Compile less.** Use fewer distinct materials and shaders, and keep settings that change
    pipelines (MSAA, render target formats) the same across scenes.
- **0 pipelines:** the time went to loading or script work. Wrap each step in
  `PerfProbe.measure("step", callable)`. Then load in the background (`ResourceLoader`
  threaded requests), spread the work over frames, or precompute it.

### C. The process dies

1. **Ask the OS why:** `adb shell dumpsys activity exit-info PKG` (Android 11+). For
   `reason=2 (SIGNALED)`, the `status` is the signal: 11 is a segmentation fault, 6 an abort,
   9 a kill (low memory or another process). `reason=1 (EXIT_SELF)` means the process called
   exit.
2. **Look for a report:** `adb logcat -b crash -d`, plus Godot's `E/godot` lines just before
   the death. A .NET build may leave none.
3. **Correlate the timing** over three or more runs. Measure from a known event (launch, scene
   start) to the death. A **constant offset** points to something with a duration, such as an
   audio stream reaching its end or loop point, a repeating timer or a scripted wave. An offset
   that moves with load or compile time points to memory or the driver.
4. **Bisect with runtime flags** (Pattern 4): turn off one feature per run with no rebuild,
   and make each run last past the usual time of death.
5. **Fix it, then run for at least twice the old time of death.** Confirm that `exit-info`
   shows no new entry.

### D. Size and memory

- **See what the APK holds:** `unzip -l game.apk` summed by top folder. `lib/<abi>/` holds
  one engine copy per architecture, a `.godot/imported/` folder holds the imported
  resources, and the .NET assemblies ship once per architecture too.
- **Architectures:** phones need `arm64-v8a`. `x86_64` is for emulators and doubles the native
  libraries.
- **Imports:** compress 3D textures for the GPU, give them mipmaps and a size limit
  (Pattern 5).
- **Unused assets:** drop them with the preset's `exclude_filter`, after grepping the code for
  paths it loads by string.
- **Build type:** compare sizes on a release export, because debug templates are larger.

## Patterns

### 1. One quality preset, applied to every scene

```gdscript
# quality.gd: call Quality.apply(self) from the _ready() of EVERY scene, menus included.
class_name Quality

static func apply(scene: Node, performance: bool = OS.has_feature("mobile")) -> void:
	var vp := scene.get_viewport()
	vp.msaa_3d = Viewport.MSAA_DISABLED if performance else Viewport.MSAA_2X
	# FSR is Forward+ only; the Mobile renderer warns and falls back, so pick bilinear there.
	if RenderingServer.get_current_rendering_method() != "forward_plus":
		vp.scaling_3d_mode = Viewport.SCALING_3D_MODE_BILINEAR
	vp.scaling_3d_scale = 0.6 if performance and OS.has_feature("mobile") else 1.0
	vp.mesh_lod_threshold = 8.0 if performance else 1.0
	for node in scene.find_children("*", "WorldEnvironment", true, false):
		var env := (node as WorldEnvironment).environment
		if env:
			env.glow_enabled = not performance
	for node in scene.find_children("*", "DirectionalLight3D", true, false):
		(node as DirectionalLight3D).directional_shadow_mode = (
			DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS if performance
			else DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS)
	# Decorative point lights cost per pixel on every surface they reach.
	scene.get_tree().call_group("decor_lights", "set_visible", not performance)
```

`find_children(..., false)` also finds nodes created from code. Only 3D is scaled; the UI
keeps full resolution. Tune each value with the class A tests instead of copying these.

### 2. Split the triangle cost: visible pass and shadow pass

```gdscript
func render_split() -> String:
	var vp := get_viewport().get_viewport_rid()
	var parts := []
	for pass_type in [RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_SHADOW]:
		parts.append("%dk tris, %d draws" % [
			RenderingServer.viewport_get_render_info(vp, pass_type, RenderingServer.VIEWPORT_RENDER_INFO_PRIMITIVES_IN_FRAME) / 1000,
			RenderingServer.viewport_get_render_info(vp, pass_type, RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME)])
	return "visible: %s | shadows: %s" % parts
```

These counts do not depend on the device, so you can measure on desktop in a window with
`--rendering-method mobile` (headless reports zeros). Hide one group at a time to attribute
the cost. Shadows can outweigh the visible pass.

### 3. Show the notice before heavy work

```gdscript
# A frame blocked on compilation or loading cannot draw: show the notice first.
func _ready() -> void:
	var notice := Label.new()
	notice.text = "Preparing graphics… (the first launch takes longer)"
	notice.set_anchors_and_offsets_preset(Control.PRESET_CENTER)
	add_child(notice)
	for i in 2:
		await get_tree().process_frame
	_build_scene()  # the meshes and materials whose pipelines compile now
	for i in 4:
		await get_tree().process_frame
	notice.queue_free()
```

The same notice also absorbs the taps a waiting player repeats, so put it on a `Control` with
`mouse_filter = MOUSE_FILTER_STOP` when it covers buttons.

### 4. Runtime flags for bisecting on the device

```gdscript
# debug_flags.gd: toggles read at run time, so each test run needs no rebuild.
class_name DebugFlags

static func has(name: String) -> bool:
	return OS.is_debug_build() and FileAccess.file_exists("user://debug_" + name)
```

Guard each suspect, for example `if not DebugFlags.has("no_particles"): _spawn_pools()`, and
print the active flags at startup. Toggle them with
`adb shell run-as PKG touch files/debug_no_particles` and remove them with `rm`. A
`user://autostart` flag that starts a game by itself is useful when the device blocks
scripted input.

### 5. Texture imports for 3D

The importer defaults are `compress/mode=0` (Lossless) and `mipmaps/generate=false`. The
"Detect 3D" step changes them only when the editor sees the texture used in 3D, so kits
imported in bulk and scenes generated by scripts keep 2D settings.

```ini
; foo.png.import, [params] section, for textures sampled by 3D materials
compress/mode=2           ; VRAM Compressed (ETC2/ASTC on Android)
compress/normal_map=1     ; only for normal maps
mipmaps/generate=true
process/size_limit=1024   ; raise it only if the camera ever shows the texture larger
detect_3d/compress_to=0
```

Reimport afterwards. With the editor open, reimport from the editor so it does not overwrite
the files. Android export also requires
`rendering/textures/vram_compression/import_etc2_astc=true`.

## Check it

- `python scripts/check_godot_android_perf.py <project> --strict` exits 0.
- On the device, the busiest route holds the target fps in the `PERF` lines for at least
  twice as long as the original failure took to appear, and every `PERF stall` happens behind
  a notice.
- `dumpsys activity exit-info` lists no new `SIGNALED` or `EXIT_SELF` entry for those runs.
- A later launch shows no stall with pipelines compiled. A true first launch was tested by
  clearing the caches (reference, section 6), or the report says it was not.

## Gotchas

- **Measured on the wrong machine.** Desktop and emulator results do not transfer, and an
  emulator GPU can fail in ways a phone does not. Base every decision on device numbers.
- **`delta` hides freezes.** Godot clamps it, so a 20-second stall shows as a normal frame.
  Time frames with `Time.get_ticks_usec()`, as the probe does.
- **One scene left out of the quality settings.** Menus and loading screens often keep the
  project defaults (MSAA, full resolution) and become the slowest screens. Apply the preset
  everywhere.
- **Renderer features that silently fall back.** FSR (Forward+ only) prints
  `FSR1 3D scaling is only available when using the Forward+ renderer` on Mobile. Check the
  log for such warnings after switching renderers.
- **Every launch freezes, not just the first.** The pipeline cache is never saved because the
  app dies first. Fix the crash and lower `save_chunk_size_mb`.
- **Silent exits blamed on loading.** Without `exit-info` and timing, a crash at a constant
  offset looks like a load failure. Example: a generated `AudioStreamWAV` with `LOOP_FORWARD`
  crashed the process at its loop point on Godot 4.8 Android. Playing it without a loop and
  restarting it on `finished` fixed that.
- **Several changes per test.** When three settings change at once and the result improves,
  nobody knows which one helped. One variable per run.
- **Hypotheses that are never closed.** An unproven cause ("it must be the fonts") gets fixed
  over and over. Record what each test disproved.
- **Platform tools that differ by vendor.** `top`, FPS logs and input injection vary between
  devices, and some need root. Rely on the in-game probe, simpleperf (debuggable builds) and
  `exit-info`, which work everywhere.
- **The device cannot be reached.** Android Studio's Wi-Fi pairing depends on mDNS, which host
  firewalls block. Pair with `adb pair IP:port`, using the SDK's `adb` rather than an old one
  from the distro.

## References

- [references/device-diagnosis.md](references/device-diagnosis.md): read when connecting a
  device, reading logcat and frame timing, profiling with simpleperf, reading exit reasons,
  inspecting `user://` with `run-as`, simulating a first launch, or testing on a device that
  blocks input injection.
- [assets/perf_probe.gd](assets/perf_probe.gd): the autoload used in step 2;
  [assets/PerfProbe.cs](assets/PerfProbe.cs) is the same probe for a C# project.
- Read [references/csharp.md](references/csharp.md) when the project uses C# (a `.csproj` next
  to `project.godot`): the patterns above in C#, how to register and use `PerfProbe.cs`, and the
  C# traps.
- [scripts/check_godot_android_perf.py](scripts/check_godot_android_perf.py): the checker
  used in step 1 (`--help` lists its codes and options).

## Related skills

- `performance-optimization`: budgets, CPU vs GPU triage and pooling on any engine.
- `godot-export`: Android presets, templates and keystores; a release export to measure.
- `godot-3d-essentials`: the environment, lights and shadows that the preset adjusts.
- `godot-shaders`: per-pixel cost and shader variants.
- `godot-audio`: buses and looping streams.
- `godot-csharp`: .NET build and export settings for Android.

## Version notes

Last verified 2026-12-18 with Godot 4.8-stable (.NET build). The process was worked out on a
mid-range phone (MediaTek SoC, PowerVR GPU, Android 16). Thresholds and example numbers vary
by device; the method does not.

- `Performance.PIPELINE_COMPILATIONS_*` are cumulative counters, new in 4.4
  (https://docs.godotengine.org/en/4.8/tutorials/performance/pipeline_compilations.html).
- `save_chunk_size_mb` defaults to 3.0, and lower values save more often (ProjectSettings 4.8).
  On the test device the cache file was `user://vulkan/pipelines.mobile.<gpu>.cache`.
- `rendering/scaling_3d/mode`: FSR works only with Forward+ and falls back to bilinear
  elsewhere (ProjectSettings 4.8).
- Android export with `import_etc2_astc=false` fails with "ETC2/ASTC texture compression is
  required for Android export" (reproduced with the 4.8 CLI).
- simpleperf `--app` works without root only for debuggable or profileable apps
  (https://android.googlesource.com/platform/system/extras/+/main/simpleperf/doc/android_application_profiling.md).
- `ApplicationExitInfo` (API 30, Android 11): for `REASON_SIGNALED`, the status is the signal
  number (https://developer.android.com/reference/android/app/ApplicationExitInfo).
- The `AudioStreamWAV` loop crash was seen on one device with Godot 4.8 and has not yet been
  reduced to an upstream report. Re-test it before relying on it.
- C#: Godot 4.8 .NET with .NET 10; `assets/PerfProbe.cs` and every block in
  `references/csharp.md` build and run in `tests/test_csharp_systems.py` (desktop, headless).
  The checker's C# cases are in `tests/test_check_godot_android_perf.py`.

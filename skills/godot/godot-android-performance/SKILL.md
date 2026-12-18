---
name: godot-android-performance
description: >
  Godot 4 game that is slow, freezes or closes itself on an Android phone: measures on the device
  (adb logcat PERF lines, simpleperf, dumpsys exit-info), decides between GPU load, driver
  shader/pipeline compilation, texture imports, loading and native crashes, and fixes them for the
  Mobile renderer. Use for "slow on my phone", a freeze when a level loads, a game that restarts
  or quits on Android, low FPS on a Mali, Adreno or PowerVR GPU, or a large APK. Not for desktop
  profiling and frame budgets (`performance-optimization`) or export setup and signing (`godot-export`).
---

# Godot on Android: performance and stability

Get a Godot 4 game running smoothly on a real Android phone, find out why it stalls or dies,
and prove the fix on the device. Targets **Godot 4.8** (pipeline monitors need 4.4+) with the
Mobile renderer (Vulkan), in GDScript or C#. Desktop runs and the emulator hide the problems
that matter here: slow driver shader compilers, phone GPU fill rate, and memory checks that
turn a harmless read into a crash.

## When to use

- The game is smooth on desktop but slow, jerky or frozen on a phone.
- The app closes, "restarts" or returns to the home screen on Android, often with nothing
  useful in logcat.
- A level or menu takes many seconds to show up the first time on the device.
- The APK is much larger than the game's content.

**Not this skill:** frame budgets, pooling and CPU/GPU triage in general
(`performance-optimization`); presets, templates and signing (`godot-export`); shader
maths (`godot-shaders`); C# build errors (`godot-csharp`).

## Core workflow

1. **Run the project checker** (path relative to this skill) and fix every `ERROR` and
   `WARNING` before measuring. It finds 3D textures left uncompressed or without mipmaps,
   x86 libraries in the APK, FSR with a renderer that lacks it, ETC2/ASTC off and the
   pipeline cache interval:
   `python scripts/check_godot_android_perf.py path/to/project` (exit 0 = no errors).
2. **Connect the phone** with `adb` (USB, or Wi-Fi pairing by IP and port when Android
   Studio finds nothing). Use the SDK's `platform-tools/adb`, not an old distro `adb`.
3. **Install a debug build with the probe.** Copy [perf_probe.gd](assets/perf_probe.gd) into
   the project as an autoload, export, `adb install -r`, launch, and read
   `adb logcat -s godot:I`. It prints a `PERF` line every 2 s and a `PERF stall` line for
   any frame over 0.5 s, with the number of pipelines compiled during it.
4. **Classify before changing anything:**

   | Evidence | Bottleneck | Go to |
   |---|---|---|
   | Steady low fps; `gpu=` close to the frame time; little CPU use | GPU: pixels, passes, triangles | Pattern 1, 2 |
   | `PERF stall` with `pipelines compiled meanwhile` > 0, mostly on first launch | Driver pipeline compilation | Pattern 3 |
   | `PERF stall` with 0 pipelines | Loading or script work | `PerfProbe.measure()` each step |
   | Process gone; logcat silent | Native crash or kill | Pattern 5 |
   | Huge VRAM, shimmering, slow even when simple | Texture imports | Pattern 4 |

   When the log cannot tell, profile the stall with simpleperf (`--sort comm,dso`): a
   vendor library such as the GPU's shader compiler at the top means compilation;
   `libgodot_android.so` or the .NET runtime means engine or script work.
5. **Fix the largest cost, then re-measure on the same device and route.** Rebuild,
   reinstall, read the same `PERF` lines, and keep or revert based on those numbers.
6. **Report** the device and GPU (the probe's `PERF start` line), the build type, and before
   and after numbers. Record what you could not test, such as a clean first install.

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
	# Decorative point lights (street lamps, signs) cost per pixel on every lit surface.
	scene.get_tree().call_group("decor_lights", "set_visible", not performance)
```

`find_children(..., false)` also finds nodes created from code. The 2D UI keeps full
resolution; only 3D is scaled. Measured on a PowerVR BXM-8-256 at 2400x1080: a menu that kept
the project's MSAA 4x setting at full resolution ran at 7-10 FPS. The preset above, plus the
texture and mesh fixes, brought it to 14-16, and the level to 29-30.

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

Run it in a window with `--rendering-method mobile` (headless reports zeros). Then hide one
group of nodes at a time to see what each costs. In the measured city, shadows (4 splits)
were 580k of 884k triangles. Two splits plus LOD cut that to 108k. Voxel models meshed one
face per voxel were the largest single group, and merging same-colored neighbouring faces
(greedy meshing) cut their triangles 3.7x with no visible change.

### 3. Driver pipeline compilation: cache it, announce it

Godot 4.4+ precompiles pipelines when meshes load and nodes enter the tree, but the
**driver** still turns each one into GPU code. A slow driver compiler (measured: PowerVR,
~20 s on 7 threads for a menu) freezes the first frames. Godot keeps its own pipeline cache in
`user://vulkan/` and saves it as it grows;
`rendering/rendering_device/pipeline_cache/save_chunk_size_mb` (3.0 by default) sets how
often, and lower means more often. A game that crashes before a save loses that work and
compiles again on every launch: on the test phone the file was never updated after the first
run. Lowering the value to 0.25 removed the menu freeze from the second launch onwards.

```gdscript
# A frame blocked on compilation cannot draw anything new: show the notice BEFORE the work.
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

Also load spawned effects once (hidden) while the notice is up, and keep the number of
distinct materials and shaders down. Each one multiplies the variants to compile.

### 4. Texture imports for 3D

The importer's defaults are `compress/mode=0` (Lossless) and `mipmaps/generate=false`. The
"Detect 3D" step changes them only after the editor sees the texture used in 3D, so kits
imported in bulk or scenes generated by a script keep 2D settings. On a phone that is a full
RGBA8 image read without mipmaps for every distant wall. In the measured kit, one 2048² normal
map went from 7.9 MB to 1.4 MB.

```ini
; foo.png.import, [params] section, for textures sampled by 3D materials
compress/mode=2           ; VRAM Compressed (ETC2/ASTC on Android)
compress/normal_map=1     ; only for normal maps
mipmaps/generate=true
process/size_limit=1024   ; enough for most phone cameras
detect_3d/compress_to=0
```

Reimport afterwards (with the editor open, reimport from the editor so it does not overwrite
the files). Android export also requires
`rendering/textures/vram_compression/import_etc2_astc=true`.

### 5. A process that dies without logs

```bash
adb shell dumpsys activity exit-info com.example.game | grep -E "timestamp|reason"
```

`reason=2 (SIGNALED) status=11` is a segfault, `status=6` an abort, `status=9` a kill
(low memory, or the user). `reason=1 (EXIT_SELF)` means the process called exit. Then line the
deaths up against the `PERF` timeline. In the measured case every death came about 19 s after
the level started, with or without a compilation stall. The level's generated music was 19.2 s
long, and the crash came when its `AudioStreamWAV` loop wrapped (`LOOP_FORWARD`,
`loop_end` = frame count). Playing it without a loop and restarting on `finished` fixed it.
Disable features one at a time with debug-only flag files read from `user://`, so you need
no rebuild. More in the reference.

## Check it

- `python scripts/check_godot_android_perf.py <project> --strict` exits 0 (use it in CI).
- On the device, the busiest route runs for two minutes or more with `PERF` lines at the
  target fps, and every `PERF stall` happens behind a loading notice.
- `dumpsys activity exit-info` shows no new `SIGNALED` or `EXIT_SELF` entries after the run.
- A second launch shows no stall with pipelines compiled. To check a true first launch,
  clear the app's caches (see the reference), and say so if you could not.

## Gotchas

- **The menu is the slowest scene.** The quality preset ran only from the level, so the menu
  kept the project-wide MSAA at native resolution. Apply the preset in every scene.
- **`FSR1 3D scaling is only available when using the Forward+ renderer`.** FSR was chosen
  for mobile. Use bilinear scaling with `scaling_3d_scale` below 1.0.
- **Every launch freezes about 20 s, not just the first.** The game dies before the
  pipeline cache is saved (look at `files/vulkan/` with `run-as`). Lower `save_chunk_size_mb`
  and fix the crash.
- **The app closes at the same point every time and logcat shows no tombstone** (seen with a
  .NET build). Check `exit-info`, then look for anything with a duration: audio loops,
  timers, waves. A generated `AudioStreamWAV` with a forward loop crashed this way on
  Godot 4.8 Android; restarting the player on `finished` avoids it.
- **Fine on desktop, slow and memory-hungry on the phone.** 3D textures were still Lossless
  without mipmaps because Detect 3D never ran. Run the checker and set the import keys.
- **Raising `mesh_lod_threshold` did not lower the visible triangles** with an orthogonal
  camera (it did lower the shadow pass). Measure it, and cut geometry at the source if needed.
- **The APK is twice the expected size.** The preset also builds `x86_64` for the emulator,
  a second copy of the engine and of the .NET runtime. Keep `arm64-v8a` only for phones.
- **The emulator crashes with `VK_ERROR_DEVICE_LOST` or crawls.** It does not represent a
  phone GPU. Measure on a device.
- **Android Studio's "Pair devices over Wi-Fi" finds nothing.** A host firewall blocks
  mDNS, or the distro's `adb` predates `adb mdns`. Pair by IP and port instead.
- **`adb shell input tap` fails with `INJECT_EVENTS`** on some vendor ROMs (MIUI/HyperOS).
  Add a debug-only autostart flag file instead of scripting touches.

## References

- [references/device-diagnosis.md](references/device-diagnosis.md): read when connecting a
  phone over Wi-Fi, reading logcat and display frame timing, profiling with simpleperf,
  reading exit reasons, inspecting `user://` with `run-as`, simulating a first launch, or
  testing on a phone that blocks input injection.
- [assets/perf_probe.gd](assets/perf_probe.gd): the autoload used in step 3.
- [scripts/check_godot_android_perf.py](scripts/check_godot_android_perf.py): the checker
  used in step 1 (`--help` for codes and options).

## Related skills

- `performance-optimization`: budgets, CPU vs GPU triage and pooling on any engine.
- `godot-export`: Android presets, templates, keystores; export a release build to measure.
- `godot-3d-essentials`: environment, lights and shadows that the preset adjusts.
- `godot-shaders`: per-pixel cost and shader variants.
- `godot-audio`: buses and looping streams.
- `godot-csharp`: .NET build and export settings for Android.

## Version notes

Last verified 2026-12-18 on Godot 4.8-stable (.NET build) and a Xiaomi phone (MediaTek
mt6855, PowerVR BXM-8-256, Android 16).

- `Performance.PIPELINE_COMPILATIONS_*` are cumulative counters, new in 4.4
  (https://docs.godotengine.org/en/4.8/tutorials/performance/pipeline_compilations.html).
- `save_chunk_size_mb` defaults to 3.0; lower values save more often (ProjectSettings 4.8).
  The cache file was `user://vulkan/pipelines.mobile.<gpu>.cache` on the test phone.
- `rendering/scaling_3d/mode`: FSR works only with Forward+ and falls back to bilinear
  elsewhere (ProjectSettings 4.8). Observed warning text from `renderer_viewport.cpp`.
- Android export with `import_etc2_astc=false` fails with "ETC2/ASTC texture compression is
  required for Android export" (4.8 CLI export, reproduced).
- simpleperf `--app` works without root only for debuggable or profileable apps
  (https://android.googlesource.com/platform/system/extras/+/main/simpleperf/doc/android_application_profiling.md).
- `ApplicationExitInfo` (API 30, Android 11): for `REASON_SIGNALED`, the status is the signal
  number (https://developer.android.com/reference/android/app/ApplicationExitInfo).
- The `AudioStreamWAV` loop crash was seen on one device with Godot 4.8 and is not yet
  reduced to an upstream bug report. Re-test before you rely on it.

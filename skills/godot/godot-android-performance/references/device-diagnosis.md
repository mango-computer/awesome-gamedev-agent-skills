# Diagnosing a Godot game on an Android device

Contents: 1. Connect · 2. Install, launch, screenshot · 3. Logs and frame timing ·
4. simpleperf · 5. Exit reasons and crashes · 6. The app's files · 7. Testing without touch
input · 8. Emulators

Commands assume the SDK's `platform-tools/adb` (for example `~/Android/Sdk/platform-tools/adb`)
and a debug build. `PKG` stands for the package name from the export preset
(`package/unique_name`).

## 1. Connect

- **USB:** enable Developer options, then USB debugging; `adb devices` must list the phone
  as `device`, not `unauthorized`.
- **Wi-Fi (Android 11+):** Developer options > Wireless debugging > *Pair device with
  pairing code*. Keep that dialog open, then run:

  ```bash
  adb pair 192.168.1.50:41234        # IP:port from the pairing dialog; asks for the 6-digit code
  adb connect 192.168.1.50:38711     # IP:port from the main Wireless debugging screen
  adb devices
  ```

  The connect port differs from the pairing port and changes each time wireless debugging is
  turned back on.
- **Android Studio's pairing finds no device.** Discovery uses mDNS, which a host firewall
  (ufw, firewalld) can block. Pair by IP as above. `adb mdns check` returning
  `unknown command` means an old distro `adb` is first on `PATH`; two `adb` versions also
  keep killing each other's server.
- **Several devices:** add `-s <serial>` (for example `-s 192.168.1.50:38711`) to every
  command.

## 2. Install, launch, screenshot

```bash
adb install -r build/android/game.apk
adb shell am start -n PKG/com.godot.game.GodotAppLauncher
adb shell am force-stop PKG
adb exec-out screencap -p > phone.png
```

`GodotAppLauncher` is the launcher activity of Godot 4.8's Android template. If `am start`
fails, read it from the manifest:
`adb shell cmd package resolve-activity --brief PKG`.

## 3. Logs and frame timing

```bash
adb logcat -c                         # clear, then reproduce
adb logcat -v time -s godot:*          # Godot's print() is I/godot, errors and warnings are E/godot
adb logcat -d -v time > run.log        # dump everything to a file and grep it
```

- The probe's `PERF` lines are the frame record: fps, worst frame, GPU ms, CPU render ms,
  triangles, draw calls, VRAM, pipelines compiled so far. A `PERF stall` line names the scene
  and the pipelines compiled during the stall.
- `PERF step <label>: N ms` lines come from `PerfProbe.measure("label", callable)` around
  loading, mesh generation or audio synthesis. On the test phone, C# work ran only two to three
  times slower than on a desktop, so a 20-second freeze was never script work.
- **Display frame rate without the probe** depends on the vendor. On MediaTek devices,
  `hwcomposer` logs `updateFps` lines with `fps:` and `dur:` (ms since the last composed frame).
  A `dur` of 20000 shows a 20-second freeze, even when the app writes nothing.
- Lines such as `avc: denied`, `Access denied finding property` or `InsetsSource` warnings
  appear for every app and are noise.

## 4. simpleperf

Works without root for debuggable (and `profileable`) apps:

```bash
adb shell simpleperf record --app PKG -e cpu-clock -f 1000 --duration 12 -o /data/local/tmp/app.data
adb shell simpleperf report -i /data/local/tmp/app.data --sort comm,dso -n | head -30
adb shell simpleperf report -i /data/local/tmp/app.data --dsos libgodot_android.so --sort symbol | head -30
```

Start recording just before the slow moment (launch, then record during the freeze). Reading
the `dso` column:

| Top library | Meaning |
|---|---|
| A vendor GPU library on `WorkerThread`s, for example `libusc.so` and `libufwriter.so` (PowerVR's shader compiler) | Driver pipeline compilation |
| `libgodot_android.so` on the main thread (`VkThread`) | Engine work: loading, physics, scene processing |
| `libmonosgen-2.0.so` or managed frames | C# code or the .NET garbage collector |
| Little CPU anywhere while frames are slow | GPU bound, or waiting on the GPU |

Add `-g` to `record` for call graphs. `top -H` is unreliable on some vendor ROMs, and
`debuggerd -b` needs root on retail phones. Use simpleperf for both jobs.

## 5. Exit reasons and crashes

```bash
adb shell dumpsys activity exit-info PKG
```

Android 11+ records the last exits with `reason`, `status` and `timestamp`:

| reason | status | Meaning |
|---|---|---|
| 1 EXIT_SELF | exit code | The process called exit. |
| 2 SIGNALED | signal number | 11 SIGSEGV and 6 SIGABRT are native crashes; 9 SIGKILL is a kill (low memory where not reported separately, or another process). |
| 3 LOW_MEMORY | | The low-memory killer. |
| 10 USER REQUESTED | | `am force-stop` or the user stopping the app. |

Native crashes normally leave a tombstone summary in `adb logcat -b crash -d`. A .NET (C#)
build left nothing there in testing, probably because the .NET runtime handles the signal
itself and prints its report to stderr, which Android discards. With no stack, find the cause
by timing:

1. Note the timestamp of each death against the `PERF` timeline and the moment play started.
2. A constant delay, such as 19 s after the level loads, points to something with a duration:
   an audio stream's length, a looping timer, the first enemy wave.
3. Turn features off one at a time with debug-only flags. Read
   `FileAccess.file_exists("user://debug_" + name)` when `OS.is_debug_build()` is true, and
   toggle them with `adb shell run-as PKG touch files/debug_no_particles` (`rm` to clear).
   This needs no rebuild between attempts.

## 6. The app's files

`user://` is the app's `files/` folder. With a debug build:

```bash
adb shell run-as PKG ls -la files
adb shell run-as PKG ls -la files/vulkan         # Godot's pipeline cache: pipelines.<renderer>.<gpu>.cache
adb shell run-as PKG du -s files/shader_cache     # compiled shader cache
adb shell run-as PKG cat files/settings.cfg       # any text file the game writes
```

If `pipelines.*.cache` keeps an old timestamp while launches keep freezing, the cache is not
being saved. Lower `rendering/rendering_device/pipeline_cache/save_chunk_size_mb`.

To **simulate a first launch** without reinstalling, remove Godot's caches:
`adb shell run-as PKG rm -rf files/vulkan files/shader_cache`. The GPU driver keeps a cache of
its own that only an app reinstall or a driver update clears. `adb shell pm clear PKG` also
deletes saves and settings, so ask before using it on someone's phone.

## 7. Testing without touch input

`adb shell input tap X Y` needs the `INJECT_EVENTS` permission on some ROMs (MIUI/HyperOS show
a `SecurityException`). Either the owner enables *USB debugging (Security settings)*, or the
game reads debug-only flag files:

```gdscript
# In the menu's _ready(): debug builds start a game by themselves when the flag file exists.
if OS.is_debug_build() and FileAccess.file_exists("user://autostart"):
	get_tree().create_timer(2.0).timeout.connect(start_new_game)
```

```bash
adb shell run-as PKG touch files/autostart
adb shell run-as PKG rm files/autostart    # always remove it afterwards
```

Command-line arguments passed with `am start --esa` did not reach the project in Godot 4.8
tests, so use flag files.

## 8. Emulators

The Android emulator is useful for checking that the APK installs and the UI fits. It does not
represent a phone GPU: with host GPU acceleration, Godot's Vulkan renderer hit
`VK_ERROR_DEVICE_LOST` on a 3D level, and with SwiftShader it was too slow to judge. Report
emulator results separately from device results.

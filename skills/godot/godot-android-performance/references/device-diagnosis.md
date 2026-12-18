# Diagnosing a Godot game on an Android device

Contents: 1. Connect · 2. Install, launch, screenshot · 3. Logs and frame timing ·
4. simpleperf · 5. Exit reasons and crashes · 6. The app's files · 7. Testing without touch
input · 8. Emulators · 9. Findings log

The commands assume the SDK's `platform-tools/adb` (for example `~/Android/Sdk/platform-tools/adb`)
and a debug build. `PKG` is the package name from the export preset (`package/unique_name`).
Vendor tools and system logs differ between manufacturers. Everything here relies on what
every device has: logcat, `run-as` for debuggable apps, simpleperf and `dumpsys`.

## 1. Connect

- **USB:** enable Developer options, then USB debugging. `adb devices` must list the device
  as `device`, not `unauthorized`.
- **Wi-Fi (Android 11+):** open Developer options > Wireless debugging > *Pair device with
  pairing code* and keep that dialog open. Then:

  ```bash
  adb pair 192.168.1.50:41234        # IP:port from the pairing dialog; asks for the 6-digit code
  adb connect 192.168.1.50:38711     # IP:port from the main Wireless debugging screen
  adb devices
  ```

  The connect port differs from the pairing port, and it changes each time wireless
  debugging is turned back on.
- **Android Studio's pairing finds no device.** Discovery uses mDNS, which host firewalls
  (ufw, firewalld) often block. Pair by IP as above. If `adb mdns check` answers
  `unknown command`, an old `adb` from the distro is first on `PATH`. Two different `adb`
  versions also keep restarting each other's server.
- **Several devices:** add `-s <serial>` to every command.

## 2. Install, launch, screenshot

```bash
adb install -r build/android/game.apk
adb shell am start -n PKG/com.godot.game.GodotAppLauncher
adb shell am force-stop PKG
adb exec-out screencap -p > device.png
```

`GodotAppLauncher` is the launcher activity of Godot 4.8's Android template. To confirm it for
another version, run `adb shell cmd package resolve-activity --brief PKG`.

## 3. Logs and frame timing

```bash
adb logcat -c                         # clear, then reproduce
adb logcat -v time -s godot:*          # print() is I/godot; errors and warnings are E/godot
adb logcat -d -v time > run.log        # dump everything to a file and grep it
```

- The probe's `PERF` lines are the frame record: fps, worst frame, GPU ms, CPU render ms,
  triangles, draw calls, VRAM, and pipelines compiled so far. A `PERF stall` line names the
  scene and counts the pipelines compiled during the stall.
- `PERF step <label>: N ms` lines come from `PerfProbe.measure("label", callable)`. Compare
  each step with the same step on desktop. A phone CPU typically runs the same work a few
  times slower. A freeze far longer than the timed steps add up to points elsewhere: the
  driver, I/O or a wait.
- Some devices log composed frames from their system compositor. MediaTek's `hwcomposer`,
  for example, prints `updateFps` lines whose `dur:` value is the time since the last frame.
  These logs help when the game cannot write anything, but their names differ by vendor.
- Every app gets lines such as `avc: denied`, `Access denied finding property` or inset
  warnings. Ignore them.

## 4. simpleperf

simpleperf works without root for debuggable (and `profileable`) apps:

```bash
adb shell simpleperf record --app PKG -e cpu-clock -f 1000 --duration 12 -o /data/local/tmp/app.data
adb shell simpleperf report -i /data/local/tmp/app.data --sort comm,dso -n | head -30
adb shell simpleperf report -i /data/local/tmp/app.data --dsos libgodot_android.so --sort symbol | head -30
```

Start recording just before the slow moment: launch, then record while it is frozen. To read
the `dso` column:

| Where the CPU time is | Meaning |
|---|---|
| A GPU driver library under `/vendor/lib64/`, on Godot's `WorkerThread`s | Driver shader/pipeline compilation (on one PowerVR device: `libusc.so`, `libufwriter.so`) |
| `libgodot_android.so` on the main render thread | Engine work: loading, physics, scene processing |
| The .NET runtime (`libmonosgen-2.0.so`) or managed code | C# code or the garbage collector |
| Little CPU anywhere while frames are slow | GPU bound, or waiting on the GPU or I/O |

Add `-g` to `record` for call graphs. `top -H` is unreliable on some vendor builds, and
`debuggerd -b` needs root on retail devices. simpleperf covers both jobs.

## 5. Exit reasons and crashes

```bash
adb shell dumpsys activity exit-info PKG
```

Android 11+ records recent exits with `reason`, `status` and `timestamp`:

| reason | status | Meaning |
|---|---|---|
| 1 EXIT_SELF | exit code | The process called exit. |
| 2 SIGNALED | signal number | 11 SIGSEGV and 6 SIGABRT are native crashes. 9 SIGKILL is a kill (low memory, where the device does not report it separately, or another process). |
| 3 LOW_MEMORY | | Killed by the low-memory killer. |
| 10 USER REQUESTED | | `am force-stop`, or the user stopped the app. |

Native crashes usually leave a summary in `adb logcat -b crash -d`. A .NET (C#) build left
nothing there in testing, probably because the .NET runtime handles the signal itself and
writes its report to stderr, which Android discards. When there is no stack:

1. Record when each death happened, measured from a known event (launch, scene start), over
   three or more runs.
2. A **constant** offset points to something with a duration: an audio stream's length or loop
   point, a repeating timer, a scripted wave. An offset that changes with load points to
   memory, the driver or a race.
3. Bisect with runtime flags (SKILL.md Pattern 4). Each run must outlast the usual time of
   death, or it proves nothing.
4. After the fix, run for at least twice that time and check `exit-info` again.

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

To **simulate a first launch** without reinstalling, remove Godot's caches with
`adb shell run-as PKG rm -rf files/vulkan files/shader_cache`. The GPU driver keeps a cache of
its own that only a reinstall or a driver update clears. `adb shell pm clear PKG` also deletes
saves and settings, so ask before running it on someone's device.

## 7. Testing without touch input

Some vendor builds refuse `adb shell input tap X Y` with a `SecurityException` about
`INJECT_EVENTS` (seen on MIUI/HyperOS) until the owner enables an extra developer toggle.
Debug-only flag files work on every device:

```gdscript
# In the menu's _ready(): debug builds start a game by themselves when the flag file exists.
if OS.is_debug_build() and FileAccess.file_exists("user://autostart"):
	get_tree().create_timer(2.0).timeout.connect(start_new_game)
```

```bash
adb shell run-as PKG touch files/autostart
adb shell run-as PKG rm files/autostart    # remove it afterwards
```

In Godot 4.8 testing, command-line arguments passed with `am start --esa` did not reach the
project, so use flag files instead.

## 8. Emulators

The Android emulator can check that the APK installs and that the UI fits. It does not
represent a device GPU: with host GPU acceleration, Godot's Vulkan renderer hit
`VK_ERROR_DEVICE_LOST` on a 3D level, and with software rendering it was too slow to judge.
Report emulator results separately from device results.

## 9. Findings log

One entry per test keeps the investigation honest and becomes the report:

```text
## <date> <device> <build>
Symptom:    menu at 7-10 fps; New game freezes ~20 s, then the app closes
Evidence:   PERF stall 22228 ms in the menu; exit-info SIGNALED status 6 and 11
Hypothesis: driver compiling pipelines (stall); crash when the music loops (exit)
Test:       simpleperf during the stall; death time vs level start, 3 runs
Result:     CONFIRMED stall = GPU driver compiler; death always 19 s after start = loop point
Discarded:  missing font glyph; x-ray stencil shader (crash persisted with them disabled)
Fix:        save_chunk_size_mb 0.25 + notice; music restarted on finished
Verified:   100 s in the level, 29 fps average; no new exit-info entry
```

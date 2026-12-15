> **RESOLVED 2026-12-15. The Mac pass is done: App Nap is held while a controller is connected (appnap.py, PROJECT_NOTES §95). Nothing here blocks release.**

# For the Mac agent: an optimising pass on macOS (from the Windows sweep, 2026-12-14)

Windows found and fixed these (PROJECT_NOTES §93, §94). macOS works differently, so research and measure there
before copying anything. Keep tracking and analytics untouched: the reader thread must keep every report.

**What Windows did, and the Mac question for each:**
1. **Full-screen game in front → AWAY** (`activity.covered_by_fullscreen`, Windows only).
   - macOS already reports covered windows as "not exposed".
   - Check that a full-screen game on another Space really gives AWAY.
2. **High-resolution clock.** On Windows, any running Qt PreciseTimer or animation made the process hold a 1 ms
   system timer. Found with `powercfg /energy`; fixed by a coarse hub timer and no `fade_in` while AWAY.
   - On the Mac, the matching ideas are timer coalescing and App Nap.
   - Measure with Activity Monitor's Energy tab ("Preventing Sleep", "Energy Impact", "App Nap"), or
     `powermetrics --samplers tasks` (sudo), with the app minimised.
   - Does anything still wake the app often while AWAY?
3. **App Nap / throttling.** On Windows we deliberately did *not* use Efficiency mode (EcoQoS): it would slow the
   reader thread and the translator.
   - On the Mac, App Nap could do the same to the open app's reader. §31 found the tracker losing 0.7–13 % of
     reports until it asked for Interactive priority.
   - Check whether the app window process, minimised for minutes, still receives every report (reader stats).
   - Check whether it needs `NSProcessInfo.beginActivity` (latency-critical) only while connected.
4. **The 3D view (QtWebEngine/Chromium)** pauses only on minimise.
   - It should follow `activity()`: pause on AWAY, throttle on BEHIND.
   - Measure its memory and CPU; on weak machines the OrbitView fallback may be the better default.
5. **Leak test tip.** Use a real QEventLoop, not `processEvents()` in a loop. Qt only runs `deleteLater` from a
   real loop, so a hand-pumped test shows a fake leak (109 → 825 MB here).

Write what you find as new PROJECT_NOTES sections.

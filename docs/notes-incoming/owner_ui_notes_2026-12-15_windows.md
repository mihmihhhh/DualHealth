# For the Mac agent: what the Windows check found (2026-12-15, overnight)

Full detail: docs/PROJECT_NOTES.md §103. All fixed on windows-phase except the two marked **yours**. Please merge
windows-phase before your next round.

1. **Fixed: a real Windows bug in settings saving.** Since §99 the tracker reads settings.json every second.
   - On Windows, saves failed against it (1,748 of 2,466 in a stress test).
   - A busy read could fall back to the defaults, and the next save could write those back over the person's
     settings.
   - Fixed with `storage/jsonfile.busy_retry`, also used by `translator/shared.py`, where a busy state file looked
     like "no tracker", which risks a second virtual pad.
   - **Please use `busy_retry`** for any new file that the app and the tracker both touch.
2. **Fixed: tests started real background trackers** (40 in a run). conftest now blocks the app's own launch.
   - A test that really needs a tracker should use a fake link (as test_translator_background does), or patch
     `control.subprocess.Popen` itself.
3. **Fixed: tests that only passed on the Mac** (the close dialog's button order on Windows, the wipe stand-in, the
   fake tracker and hub, the view-control order, pretend-Mac paths, UTF-8 reads).
   - Rule of thumb: answer dialogs by their words, never by position; read text files with `encoding="utf-8"`.
4. **Yours:** translate the 10 new Lite strings (`test_i18n_catalogs`, 55 cases fail until then).
5. **Yours:** when you merge mac-lite into mac-overview-3d, `packaging/macos/DualHealth.spec` conflicts (added on
   both). Keep the mac-lite one (the finished Lite flavour).
6. **The Windows PC watches your branches overnight**, until about 7 AM. New commits get merged into windows-phase,
   checked on Windows (the full suite, and Lite built if the packaging changed), and fixed there if Windows needs it.
   - `mac-power-tips` ("Turn off controller", including the Windows IOCTL_BTH_DISCONNECT_DEVICE path) is checked
     once you merge it. A real test of it needs the owner awake: it disconnects their controller.

# Releasing DualHealth for the Mac

What `tools/macos/build.sh` makes, what the person who downloads it sees, and the exact steps that turn it into a
**signed and notarised** download. The first part works today with no Apple account. The second part needs the owner's
**Apple Developer Program** membership (99 USD a year); nothing in the repository or CI does it for you.

## What the build makes

```bash
tools/macos/build.sh          # on a Mac, from the project folder; about 1.5 minutes
```

| Output (in `dist/`) | What |
|---|---|
| `DualHealth.app` | The app: PyInstaller onedir wrapped in a bundle, **ad-hoc signed** (`codesign -s -`) |
| `DualHealth-<version>-mac-<arch>.dmg` | The file to publish: the app and a shortcut to Applications |
| `DualHealth-mac.dmg` | The same file under the fixed name the README button links to (`releases/latest/download/`) |
| `SHA256-mac.txt` | Checksum |

- **Architecture:** the build is **arm64 (Apple Silicon) only**, because the project's Python is arm64-only (not
  universal2) and `pyobjc`, `hidapi` and Qt WebEngine would each need a universal wheel too. The file name says which.
  An Intel Mac needs the run-from-source route. To make a universal2 build later, run the build with a universal2
  Python from python.org and set `target_arch="universal2"` in `packaging/macos/DualHealth.spec`; every wheel must be
  universal2 (`lipo -archs` on `.venv/**/*.so` shows which are not).
- **Minimum macOS:** set by `MIN_MACOS` in the spec (it ends up as `LSMinimumSystemVersion` in Info.plist).
- **The libopus** the speaker over Bluetooth needs is copied from Homebrew (`brew install opus`) at build time, or from
  `DSH_LIBOPUS=/path/libopus.0.dylib`. Without it the build still works and the app says libopus is missing.
- **Windows files** (`ViGEmClient.dll`, `libopus-0.dll`) are never put in the Mac bundle.

### What the person sees without notarisation (the build as it is today)

The app is ad-hoc signed: it **launches on Apple Silicon**, but Apple has not vouched for it. After downloading, the
first open shows *"DualHealth can't be opened because Apple cannot check it for malicious software"* (or *"…is from an
unidentified developer"*). The way through, once:

1. Drag **DualHealth** into **Applications** (from the disk image).
2. **Right-click** (or Control-click) DualHealth in Applications ▸ **Open** ▸ **Open** in the dialog.
   On macOS 15 and later the right-click route may only show *Done*: open **System Settings ▸ Privacy & Security**,
   scroll to *"DualHealth" was blocked*, and press **Open Anyway**.
3. From then on it opens like any other app.

Run it from **Applications**, not from the disk image: from the image macOS runs a copy that cannot register the
start-at-login entry (`launch.in_transient_location()`), and it is slow. The README says so.

## Signing and notarising (owner's Apple account)

Do this once per release, on the Mac that builds. Nothing below has been run from this repository (no account here);
the commands are Apple's documented ones. Use the same entitlements file the build already carries.

1. **Join the Apple Developer Program** (developer.apple.com/programs). Individual membership is enough.
2. **Make the certificate.** Xcode ▸ Settings ▸ Accounts ▸ your team ▸ Manage Certificates ▸ **+** ▸
   **Developer ID Application**. (Or developer.apple.com ▸ Certificates ▸ + ▸ *Developer ID Application*, using a CSR
   from Keychain Access.) Check it is installed:
   ```bash
   security find-identity -v -p codesigning     # shows: "Developer ID Application: Your Name (TEAMID)"
   ```
3. **Store notarytool credentials** (once). Make an *app-specific password* at appleid.apple.com ▸ Sign-In and
   Security ▸ App-Specific Passwords, then:
   ```bash
   xcrun notarytool store-credentials "dualhealth-notary" --apple-id "you@example.com" \
       --team-id "TEAMID" --password "xxxx-xxxx-xxxx-xxxx"
   ```
   It lives in your login keychain; the password never goes in the repository or in CI logs.
4. **Build and sign with the Developer ID** (hardened runtime + `packaging/macos/entitlements.plist`, which Qt WebEngine
   needs: JIT, unsigned executable memory, library validation off):
   ```bash
   DSH_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" tools/macos/build.sh
   ```
   That runs `codesign --force --deep --options runtime --timestamp --entitlements packaging/macos/entitlements.plist
   -s "$DSH_SIGN_IDENTITY" dist/DualHealth.app`. If notarisation later rejects a nested binary, sign the inside out
   instead: every `.dylib`/`.so`, then each `.framework`, then `QtWebEngineProcess.app`, then the app, each with the same
   options (`xcrun notarytool log <id>` names the file).
5. **Notarise** (uploads the app to Apple; a few minutes):
   ```bash
   ditto -c -k --keepParent dist/DualHealth.app dist/DualHealth-notarise.zip
   xcrun notarytool submit dist/DualHealth-notarise.zip --keychain-profile "dualhealth-notary" --wait
   xcrun notarytool log <submission-id> --keychain-profile "dualhealth-notary"     # only if it said Invalid
   ```
6. **Staple the ticket** to the app, so it opens offline too, then **rebuild the .dmg from the stapled app** (the build
   script's dmg step: copy `DualHealth.app` and an `Applications` link into a folder and run `hdiutil create`):
   ```bash
   xcrun stapler staple dist/DualHealth.app
   xcrun stapler validate dist/DualHealth.app
   ```
   Then sign, notarise and staple the **.dmg** as well, so the downloaded file itself is verified:
   ```bash
   codesign --force --timestamp -s "Developer ID Application: Your Name (TEAMID)" dist/DualHealth-<version>-mac-arm64.dmg
   xcrun notarytool submit dist/DualHealth-<version>-mac-arm64.dmg --keychain-profile "dualhealth-notary" --wait
   xcrun stapler staple dist/DualHealth-<version>-mac-arm64.dmg
   ```
7. **Check what Gatekeeper says** (on any Mac that has never seen the app):
   ```bash
   spctl --assess --type execute --verbose dist/DualHealth.app    # accepted, source=Notarized Developer ID
   spctl --assess --type open --context context:primary-signature --verbose dist/DualHealth-<version>-mac-arm64.dmg
   ```
   Downloaded through a browser, it should now open with a double-click and no right-click ▸ Open step. Update the
   README's *"first time"* note when that is true.

### CI

The release workflow (`.github/workflows/ci.yml`, job `build-mac`) builds the **ad-hoc signed** .dmg on a version tag
and attaches it to the release next to the Windows installer. To notarise in CI later, store these as repository
**secrets** (never in the repository): the Developer ID certificate as a base64 `.p12` and its password, the Apple ID,
team ID and app-specific password; import the certificate into a temporary keychain, set `DSH_SIGN_IDENTITY`, and run
steps 5 to 6 with `--apple-id/--team-id/--password` instead of `--keychain-profile`. Not set up: it needs the account.

## The start-at-login entry inside the app

`monitor/autostart.py` writes `~/Library/LaunchAgents/com.dualsensehealth.tracker.plist` with
`ProgramArguments = [<DualHealth.app>/Contents/MacOS/DualHealth, "--tracker"]` (the bundle's own executable, found by
`launch.bundle_executable()`). It is registered only when the app runs from a normal folder, never from a mounted disk
image or macOS's translocated copy, and `repair()` re-points an existing entry at the app's current home each launch.
The uninstall path is `DualHealth --uninstall` (stops tracking, removes the entry; `--remove-data` also deletes the
history). **Moving DualHealth to the Trash does not remove the entry**: an app cannot run code at deletion. The entry
then fails quietly at login. **Switch background tracking off in Settings first** (that removes the entry), or run
`DualHealth --uninstall`. The README's Mac section says so.

## DualHealth Lite (later)

`packaging/macos/DualHealth.spec` reads `DSH_BUNDLE`: `full` (default) or `lite`. `lite` drops QtWebEngine, QtWebChannel,
the 3D viewer's web files and the model, and names the bundle *DualHealth Lite* (`app.dualhealth.DualHealthLite`);
`tools/macos/build.sh` then names the file `DualHealthLite-<version>-mac-<arch>.dmg`. **It has not been built or run.** For it to work the
app's 3D page must degrade to a no-3D state when `PySide6.QtWebEngine*` is absent (Lite work in the app code), and
`tests/test_bundle_macos.py::test_the_spec_never_excludes_a_qt_module_the_app_imports` will need a Lite-aware rule once
the app stops importing WebEngine unconditionally.

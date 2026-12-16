#!/bin/bash
# DualHealth: build DualHealth.app and the .dmg to hand out (PyInstaller onedir inside a bundle; item 16).
#
# Run from anywhere:   tools/macos/build.sh            the full app (with the 3D controller)
#                      tools/macos/build.sh --lite     DualHealth Lite: the same app without the 3D controller (item "Lite")
# Output (in dist/):   DualHealth.app
#                      DualHealth-<version>-mac-<arch>.dmg   the file to publish
#                      DualHealth-mac.dmg                    the same file under the fixed name the README links to
#                      SHA256-mac.txt
#          with --lite: "DualHealth Lite.app", DualHealth-Lite-<version>-mac-<arch>.dmg, DualHealth-Lite-mac.dmg,
#                      SHA256-mac-lite.txt (the two builds never overwrite each other; both can be installed together)
# Signing: AD-HOC by default (`codesign -s -`): enough for the app to launch on Apple Silicon, but Gatekeeper still
# asks the person to use System Settings > Privacy & Security > Open Anyway the first time. Developer ID signing and
# notarisation need the owner's Apple account and are NOT done here: docs/RELEASE_MAC.md has the exact steps. If DSH_SIGN_IDENTITY is set (a "Developer ID
# Application: ..." name) the app is signed with it, hardened runtime and entitlements, ready for notarytool.
# Never touches your data folder or your login items (the self-test uses a throwaway folder; DSH_SKIP_SMOKE=1 skips it).
# Environment: DSH_BUNDLE=lite is the same as --lite.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
for arg in "$@"; do
    case "$arg" in
        --lite) export DSH_BUNDLE=lite ;;
        *) echo "Unknown option: $arg (only --lite)" >&2; exit 1 ;;
    esac
done
LITE=0; [ "${DSH_BUNDLE:-full}" = "lite" ] && LITE=1
export DSH_BUNDLE="${DSH_BUNDLE:-full}"
SUFFIX=""; [ "$LITE" = 1 ] && SUFFIX="-lite"
LOG="${DSH_BUILD_LOG:-/tmp/dualhealth-mac-build${SUFFIX}.log}"

command -v uv >/dev/null || { echo "uv not found: install it first (https://docs.astral.sh/uv/)." >&2; exit 1; }
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/dualsense_health/__init__.py)"
APP_NAME="DualHealth"
[ "$LITE" = 1 ] && APP_NAME="DualHealth Lite"
echo "DualHealth $VERSION: building ${APP_NAME}.app in $ROOT (full log: $LOG)"

uv sync --group packaging >>"$LOG" 2>&1
[ -f packaging/macos/DualHealth.icns ] || QT_QPA_PLATFORM=offscreen uv run python tools/make_app_icon.py >>"$LOG" 2>&1

rm -rf dist/DualHealth dist/DualHealthLite "dist/${APP_NAME}.app" build/DualHealth
uv run --group packaging pyinstaller packaging/macos/DualHealth.spec --noconfirm --clean \
    --distpath dist --workpath build >"$LOG" 2>&1 || { echo "PyInstaller failed; last lines of $LOG:" >&2; tail -20 "$LOG" >&2; exit 1; }
rm -rf dist/DualHealth dist/DualHealthLite  # PyInstaller also leaves the plain onedir folder; only the .app is the product
APP="dist/${APP_NAME}.app"
[ -d "$APP" ] || { echo "No $APP after the build; see $LOG" >&2; exit 1; }
EXE="$APP/Contents/MacOS/DualHealth"
dangling="$(find "$APP" -type l ! -exec test -e {} \; -print | head -5)"
[ -z "$dangling" ] || { echo "Broken links in the bundle (a dropped library still linked?):" >&2; echo "$dangling" >&2; exit 1; }
ARCH="$(lipo -archs "$EXE")"; [ "$ARCH" = "x86_64 arm64" -o "$ARCH" = "arm64 x86_64" ] && ARCH="universal2"

# --- sign
if [ -n "${DSH_SIGN_IDENTITY:-}" ]; then
    codesign --force --deep --options runtime --timestamp --entitlements packaging/macos/entitlements.plist \
        -s "$DSH_SIGN_IDENTITY" "$APP" 2>&1 | tail -20
    SIGNING="Developer ID (not notarised yet)"
else
    codesign --force --deep -s - "$APP" 2>&1 | tail -20
    SIGNING="ad-hoc (Privacy & Security > Open Anyway the first time)"
fi
codesign --verify --deep --strict "$APP" 2>&1 | tail -5

# --- the built app checks itself on the simulator: window, 3D controller (Lite: that there is none), pages, a language,
# quit (ui/smoke.py)
if [ "${DSH_SKIP_SMOKE:-0}" != "1" ]; then
    SMOKE_DATA="$(mktemp -d /tmp/dualhealth-smoke.XXXXXX)"  # a throwaway data folder: never your real history
    if ! SMOKE_OUT="$(DSH_DATA_DIR="$SMOKE_DATA" "$EXE" --smoke-test 2>/dev/null | tail -1)" || [[ "$SMOKE_OUT" != *'"ok": true'* ]]; then
        echo "The built app failed its self-test: ${SMOKE_OUT:-no output}" >&2; rm -rf "$SMOKE_DATA"; exit 1
    fi
    rm -rf "$SMOKE_DATA"
    echo "Self-test passed: $SMOKE_OUT"
fi

# --- dmg: the app, a shortcut to Applications, nothing else
STAGE="$(mktemp -d /tmp/dualhealth-dmg.XXXXXX)"
trap 'rm -rf "$STAGE"' EXIT
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
DMG="dist/DualHealth-${VERSION}-mac-${ARCH}.dmg"
FIXED="dist/DualHealth-mac.dmg"
SUMS="SHA256-mac.txt"
[ "$LITE" = 1 ] && { DMG="dist/DualHealth-Lite-${VERSION}-mac-${ARCH}.dmg"; FIXED="dist/DualHealth-Lite-mac.dmg"; SUMS="SHA256-mac-lite.txt"; }
rm -f "$DMG"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -fs HFS+ -format ULMO -ov "$DMG" 2>&1 | tail -5
cp "$DMG" "$FIXED"  # fixed name: releases/latest/download/DualHealth-mac.dmg (Lite: DualHealth-Lite-mac.dmg)
( cd dist && shasum -a 256 "$(basename "$DMG")" > "$SUMS" )

app_mb="$(du -sm "$APP" | cut -f1)"; dmg_mb="$(du -m "$DMG" | cut -f1)"
echo "Built $APP ($app_mb MB, $ARCH) and $DMG ($dmg_mb MB). Signing: $SIGNING"
echo "Try it on the simulator:  DSH_DATA_DIR=/tmp/dsh-try $EXE --simulate offset"

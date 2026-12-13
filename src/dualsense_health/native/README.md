# Native libraries shipped with the app

`haptics/bt_audio._libopus()` looks here first.

- **libopus-0.dll** (Windows x64): the Opus codec for the speaker over Bluetooth (report 0x39, §50). Opus 1.6.1,
  unmodified, from MSYS2 `mingw-w64-x86_64-opus` 1.6.1-2 (MinGW build; needs only KERNEL32 and msvcrt, both part of
  Windows). Package SHA256 `fae981c518ed1ff2c5264eb5a0d590ec1d2ebb222defb2253ca85b2154fd8c04` (matches MSYS2's
  published hash), DLL SHA256 `e602e0f79080e988df0ab1c9ce2ec9c11325c3d808fbae3230ad1cfd4942acc4` (a test pins it).
  BSD-3-Clause: `LICENSE-opus.txt` here, and CREDITS.md. Added 2026-12-13 with the owner's OK (§74).
  To update: take a newer MSYS2 or conda-forge build, check its hash against the packager's, update both hashes.
- macOS uses Homebrew's libopus (`brew install opus`); Linux uses the system's libopus.

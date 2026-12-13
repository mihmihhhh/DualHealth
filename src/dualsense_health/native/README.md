# Native libraries shipped with the app

`haptics/bt_audio._libopus()` looks here first.

- **opus.dll** (Windows x64): the Opus codec for the speaker over Bluetooth (report 0x39, §50). Not in git yet.
  It has to be a 64-bit build of libopus 1.3 or later. Opus is BSD-licensed: list it in CREDITS.md when it's added.
  macOS uses Homebrew's libopus (`brew install opus`); Linux uses the system's libopus.

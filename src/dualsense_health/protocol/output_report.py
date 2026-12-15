"""Build DualSense output reports (USB 0x02 / Bluetooth 0x31). Layout: PROJECT_NOTES §16.4 (hid-playstation.c)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .constants import CRC_SEED_OUTPUT, OUTPUT_BT, OUTPUT_USB, Transport
from .crc import append_crc
from .trigger_effects import EFFECT_SIZE, off

COMMON_SIZE = 47
USB_SIZE = 63
BT_SIZE = 78

# valid_flag0
VF0_COMPATIBLE_VIBRATION = 0x01
VF0_HAPTICS_SELECT = 0x02
VF0_RIGHT_TRIGGER = 0x04
VF0_LEFT_TRIGGER = 0x08
VF0_HEADPHONE_VOLUME = 0x10  # community-documented, not in Sony's driver (unverified live: no headphones to test)
VF0_SPEAKER_VOLUME = 0x20  # Sony driver
VF0_MIC_VOLUME = 0x40  # Sony driver
VF0_AUDIO_CONTROL = 0x80  # Sony driver: enables the output-path byte
# valid_flag1
VF1_MIC_MUTE_LED = 0x01
VF1_POWER_SAVE = 0x02
VF1_LIGHTBAR = 0x04
VF1_RELEASE_LEDS = 0x08
VF1_PLAYER_LEDS = 0x10
VF1_AUDIO_CONTROL2 = 0x80  # Sony driver: enables the speaker pre-amp byte
# valid_flag2
VF2_LED_BRIGHTNESS = 0x01  # community-documented (unverified: needs eyes on the controller)
VF2_LIGHTBAR_SETUP = 0x02
VF2_COMPATIBLE_VIBRATION2 = 0x04

LIGHTBAR_SETUP_LIGHT_OUT = 0x02
POWER_SAVE_MIC_MUTE = 0x10  # Sony driver: power_save_control bit 4 switches the microphone off
BT_TAG = 0x10

# Audio output path (audio_control bits 4-5), from Sony's driver:  value  headphone L / headphone R / speaker
#   0: L / R / -   1: L / L / -   2: L / L / R   3: - / - / R   (L, R = left/right channel of audio ch1/2)
# So routing to the speaker (3) plays the RIGHT channel (index 1) of audio channels 1/2; the speaker is mono.
PATH_HEADPHONES = 0
PATH_SPEAKER = 3
SPEAKER_VOLUME_SONY = 0x64  # Sony driver: accepted range 0x3D..0x64
SPEAKER_PREAMP_SONY = 0x02  # +6 dB in Sony's driver (bits 0-2 of audio_control2)


@dataclass(frozen=True, slots=True)
class OutputState:
    """Everything the app wants the controller to do. Immutable: use .with_(...) to change."""

    right_trigger: bytes = field(default_factory=off)
    left_trigger: bytes = field(default_factory=off)
    rumble_left: int = 0  # large / low-frequency
    rumble_right: int = 0  # small / high-frequency
    lightbar: tuple[int, int, int] | None = None
    player_leds: int | None = None  # 5-bit mask
    mute_led: int | None = None  # 0 off, 1 on, 2 pulse
    # Audio (None = leave as it is; PROJECT_NOTES §33). Only claimed while a test needs them.
    speaker_volume: int | None = None  # 0..255 (Sony uses 0x64; accepted 0x3D..0x64)
    headphone_volume: int | None = None  # 0..0x7F
    mic_volume: int | None = None  # 0..0x40
    audio_path: int | None = None  # 0..3, see PATH_*
    speaker_preamp: int | None = None  # 0..7
    mic_mute: bool | None = None  # True = microphone switched off in the controller
    player_brightness: int | None = None  # byte 42, unverified meaning
    # Hand the lightbar (the two light strips either side of the touchpad) from the firmware to us. Sony's driver
    # sends this ONCE per connection, in its own report; it means "fade the light out", so sending it with every
    # colour (as this builder did until 2026-12-12) keeps fading the strips out. DualSense.send() handles it.
    lightbar_setup: bool = False
    vibration_v2: bool = True  # firmware with update_version >= 2.21 uses the v2 rumble flags
    # Only claim the rumble motors when rumbling (or when stopping a rumble). Verified 2026-12-12: while the
    # report sets HAPTICS_SELECT, HD haptics sent as audio on channels 3/4 are silenced.
    include_rumble: bool | None = None  # None = automatic (only if a motor value is non-zero)
    # False: leave the trigger effects as they are (a report that only carries rumble or a colour, sent by a second
    # process, must not switch off a trigger effect the app is playing). Default: both triggers set, as always.
    include_triggers: bool = True

    def with_(self, **changes) -> OutputState:
        return replace(self, **changes)


def build_common(s: OutputState) -> bytes:
    if len(s.right_trigger) != EFFECT_SIZE or len(s.left_trigger) != EFFECT_SIZE:
        raise ValueError("trigger effects must be 11 bytes")
    c = bytearray(COMMON_SIZE)
    c[0] = (VF0_RIGHT_TRIGGER | VF0_LEFT_TRIGGER) if s.include_triggers else 0
    rumble = s.include_rumble if s.include_rumble is not None else bool(s.rumble_left or s.rumble_right)
    if rumble:
        if s.vibration_v2:
            c[0] |= VF0_HAPTICS_SELECT
            c[38] |= VF2_COMPATIBLE_VIBRATION2
        else:
            c[0] |= VF0_COMPATIBLE_VIBRATION
        c[2] = s.rumble_right & 0xFF
        c[3] = s.rumble_left & 0xFF
    if s.mute_led is not None:
        c[1] |= VF1_MIC_MUTE_LED
        c[8] = s.mute_led
    c[10:21] = s.right_trigger
    c[21:32] = s.left_trigger
    if s.lightbar_setup:
        c[38] |= VF2_LIGHTBAR_SETUP
        c[41] = LIGHTBAR_SETUP_LIGHT_OUT
    if s.lightbar is not None:
        c[1] |= VF1_LIGHTBAR
        c[44:47] = bytes(v & 0xFF for v in s.lightbar)
    if s.player_leds is not None:
        c[1] |= VF1_PLAYER_LEDS
        c[43] = s.player_leds & 0x1F
    if s.player_brightness is not None:
        c[38] |= VF2_LED_BRIGHTNESS
        c[42] = s.player_brightness & 0xFF
    if s.headphone_volume is not None:
        c[0] |= VF0_HEADPHONE_VOLUME
        c[4] = min(max(s.headphone_volume, 0), 0x7F)
    if s.speaker_volume is not None:
        c[0] |= VF0_SPEAKER_VOLUME
        c[5] = min(max(s.speaker_volume, 0), 0xFF)
    if s.mic_volume is not None:
        c[0] |= VF0_MIC_VOLUME
        c[6] = min(max(s.mic_volume, 0), 0x40)
    if s.audio_path is not None:
        c[0] |= VF0_AUDIO_CONTROL
        c[7] = (s.audio_path & 0x03) << 4
    if s.speaker_preamp is not None:
        c[1] |= VF1_AUDIO_CONTROL2
        c[37] = s.speaker_preamp & 0x07
    if s.mic_mute is not None:
        c[1] |= VF1_POWER_SAVE
        c[9] = POWER_SAVE_MIC_MUTE if s.mic_mute else 0
    return bytes(c)


def plan_reports(state: OutputState, was_rumbling: bool, lightbar_claimed: bool,
                 vibration_v2: bool) -> tuple[list[OutputState], bool, OutputState]:
    """The output reports one `send` is made of, whether the light bar is claimed afterwards, and the state
    itself. One place for the app's controller (device.DualSense.send) and the background tracker's translator
    (monitor/translate.py), so the two can never drift apart: a stop report that releases the motors, the light bar
    taken over once per connection."""
    if state.include_rumble is None and was_rumbling and not (state.rumble_left or state.rumble_right):
        state = state.with_(include_rumble=True)  # send motors 0 once so the rumble actually stops
    state = state.with_(vibration_v2=vibration_v2)
    main, reports = state, [state]
    if state.lightbar is not None and not lightbar_claimed:
        # first colour on this connection: take the lightbar over from the firmware once, in its own report
        # (Sony's dualsense_reset_leds), then the colour. Sent with every colour, the setup kept the strips dark.
        reports.insert(0, state.with_(lightbar=None, lightbar_setup=True, include_rumble=False))
        lightbar_claimed = True
    if state.include_rumble and not (state.rumble_left or state.rumble_right):
        # the stop report claims the motors (HAPTICS_SELECT); release them so HD haptics work again
        reports.append(state.with_(include_rumble=False))
    return reports, lightbar_claimed, main


def build_output_report(s: OutputState, transport: Transport, seq: int = 0) -> bytes:
    common = build_common(s)
    if transport is Transport.USB:
        return bytes([OUTPUT_USB]) + common + bytes(USB_SIZE - 1 - COMMON_SIZE)
    head = bytes([OUTPUT_BT, (seq & 0x0F) << 4, BT_TAG])
    body = head + common + bytes(BT_SIZE - 4 - len(head) - COMMON_SIZE)
    return append_crc(CRC_SEED_OUTPUT, body)

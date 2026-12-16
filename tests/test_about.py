"""The welcome notice, About facts and licences (about.py, §84). The traps at the end fail if a promise the notice
makes stops being true."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dualsense_health import about

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "dualsense_health"


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))


def test_the_welcome_shows_once_then_never_again():
    assert about.welcome_due()
    about.welcome_seen()
    assert not about.welcome_due()


def test_changed_promises_show_it_again(monkeypatch):
    about.welcome_seen()
    monkeypatch.setattr(about, "WELCOME_VERSION", about.WELCOME_VERSION + 1)
    assert about.welcome_due()


def test_a_damaged_setting_shows_it_rather_than_hiding_it():
    assert about.welcome_due({"welcome_seen": "garbage"}) and about.welcome_due({"welcome_seen": None})


def test_the_notice_reads_as_plain_text():
    t = about.welcome_text()
    assert t.startswith(about.WELCOME_TITLE) and all(p.title in t and p.text in t for p in about.WELCOME_POINTS)


def test_about_facts_and_the_support_text_carry_nothing_personal():
    rows = dict(about.facts())
    assert rows["Version"] == __import__("dualsense_health").__version__
    assert "Sony" in rows["Trademarks"] and "MIT" in rows["Licence"]
    support = about.support_text()
    assert "Version" in support and not re.search(r"([0-9A-F]{2}:){5}", support, re.I)  # no controller MAC
    assert str(Path.home()) not in support  # no user name via paths


# ------------------------------------------------------------------------------------------ the promises stay true
NETWORK = re.compile(r"^\s*(import|from)\s+(urllib|requests|httpx|aiohttp|socket|http\.client|ftplib|smtplib)\b"
                     r"|QNetworkAccessManager|QTcpSocket|QUdpSocket|QWebSocket", re.M)


def test_promise_nothing_is_sent_anywhere():
    """"Nothing about you is sent anywhere": no network client in the app but the two below. (QLocalServer and
    QLocalSocket in single_instance are a same-computer pipe, not a network.) If this fails, the welcome notice must
    change before the code ships."""
    hits = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if NETWORK.search(p.read_text(encoding="utf-8"))]
    assert sorted(hits) == sorted(USER_INITIATED_DOWNLOADS)  # the two files below, and nothing else


# The two exceptions, both optional and both only when the person presses or switches something on:
# - the "High-detail textures" row downloads the 4K model from GitHub ONCE (owner's decision, 2026-12-14;
#   ui/view3d/hdmodel.py; tests/test_hd_textures.py);
# - "Check for updates" (Settings, About) makes ONE request for the latest release on GitHub and compares its tag with
#   the app's version (update_check.py; tests/test_update_check.py). It runs by itself only if the person switched on
#   "Tell me when a new version is out" (off by default, at most once a day: update_notice.py), and installs nothing.
# - v0.1.4's backup copy to the person's own iCloud Drive / OneDrive is FILES only (storage/snapshot.py): no network
#   code, so no entry here.
# README, PRIVACY.md, the welcome notice and Help name both; "Nothing is sent anywhere" stays true: neither request
# carries anything about the person or the controller.
USER_INITIATED_DOWNLOADS = {"ui/view3d/hdmodel.py", "update_check.py"}


def test_the_notice_names_both_optional_online_actions_and_says_nothing_about_you_is_sent():
    from dualsense_health import edition

    first = about.WELCOME_POINTS[0].text
    assert "Check for updates" in first and "nothing about you" in first
    assert "iCloud Drive or OneDrive" in first and "off until you do" in first  # the optional backup, said honestly
    assert edition.lite() or ("High-detail textures" in first and "Two optional" in first)


def test_promise_tracking_and_cues_are_off_until_switched_on():
    from dualsense_health.monitor import settings

    assert settings.DEFAULTS["background_tracking"] is False and settings.DEFAULTS["light_cues"] is False
    assert settings.DEFAULTS["xbox_translator"] is False and settings.DEFAULTS["xbox_translator_accepted"] == 0


def test_promise_no_drivers_installed_and_no_windows_settings_changed():
    """The Xbox translator USES ViGEmBus if it's already there; nothing in the app may ever INSTALL a driver
    (vgamepad's install step runs the driver installer by itself: never a dependency) or change Windows settings."""
    code = "\n".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.py"))
    assert not re.search(r"^\s*(import|from)\s+vgamepad|msiexec|pnputil|devcon|ViGEmBusSetup|DiInstallDriver|"
                         r"SetupDiCallClassInstaller|UpdateDriverForPlugAndPlayDevices|IPolicyConfig|"
                         r"SetDefaultAudioEndpoint", code, re.M)
    assert not list((SRC / "native").glob("*.msi"))  # no driver installer shipped
    deps = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "vgamepad" not in deps


def test_promise_permanent_saves_need_the_cable():
    from dualsense_health import device

    src = Path(device.__file__).read_text(encoding="utf-8")
    assert "def persist" in src or "nvs" in src.lower()
    assert "BT_RANGE_ON" in src  # Bluetooth only ever allows the temporary range commands


# ------------------------------------------------------------------------------------------ licences
def test_the_project_has_a_licence_and_the_notices():
    assert "MIT License" in (ROOT / "LICENSE").read_text(encoding="utf-8")
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "LGPL-3.0" in notices and "not affiliated" in notices
    lgpl = (ROOT / "licenses" / "LGPL-3.0.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in lgpl and "Version 3, 29 June 2007" in lgpl


def test_every_licence_text_is_found_for_the_build():
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import collect_licenses as cl
    finally:
        sys.path.pop(0)
    gaps = cl.missing()
    dests = {d for _, d in cl.datas()}
    if sys.platform != "win32":
        # The macOS/Linux PySide6 wheels carry no licence file in their dist-info (the Windows wheels the shipped app is
        # built from do), so on a dev machine only those four Qt-family "no licence file" gaps are tolerated. Everything
        # the repo ships (own files, the LGPL/GPL texts) and every other dependency must still be present, and the
        # Windows/CI run keeps the strict check below.
        qt = {f"{n}: no licence file in its package"
      for n in ("PySide6", "PySide6_Essentials", "PySide6_Addons", "shiboken6")}
        gaps = [g for g in gaps if g not in qt]
    else:
        assert any(d.startswith(str(Path("licenses") / "PySide6")) for d in dests)
    assert gaps == []
    shipped = {Path(src).name for src, d in cl.datas() if d == "licenses"}
    assert {"LGPL-3.0.txt", "GPL-3.0.txt"} <= shipped  # Qt's terms always come from the repo's licenses/ folder
    assert "licenses" in dests


def test_the_build_carries_the_licences_and_a_version():
    spec = (ROOT / "packaging" / "windows" / "DualHealth.spec").read_text(encoding="utf-8")
    assert "licence_files()" in spec and "version=version_info()" in spec

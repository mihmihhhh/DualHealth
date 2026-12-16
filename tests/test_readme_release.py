"""The README's download button and the release CI publishes must agree, and every picture the README shows must be in
the repo (owner, 2026-12-14: "as simple as a setup button")."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
FIXED = "DualHealth-setup.exe"
FIXED_MAC = "DualHealth-mac.dmg"
FIXED_LITE = "DualHealth-Lite-setup.exe"  # DualHealth Lite (the same app without the 3D controller), same release
FIXED_LITE_MAC = "DualHealth-Lite-mac.dmg"


def test_the_download_button_points_at_the_file_every_release_publishes():
    links = re.findall(r'href="([^"]+)"|\]\(([^)]+)\)', README)
    downloads = [a or b for a, b in links if (a or b).endswith(".exe") and "Lite" not in (a or b)]
    assert downloads and all(d == f"../../releases/latest/download/{FIXED}" for d in downloads), downloads
    assert f"dist/{FIXED}" in CI and "gh release create" in CI  # CI copies the installer to that name and publishes it
    assert "$tag -ne \"v$v\"" in CI  # a tag that doesn't match the app's version never becomes a release


def test_the_mac_button_points_at_the_dmg_the_mac_job_publishes():
    links = re.findall(r'href="([^"]+)"|\]\(([^)]+)\)', README)
    downloads = [a or b for a, b in links if (a or b).endswith(".dmg") and "Lite" not in (a or b)]
    assert downloads and all(d == f"../../releases/latest/download/{FIXED_MAC}" for d in downloads), downloads
    mac = CI[CI.index("  build-mac:"):]
    assert FIXED_MAC in mac and "gh release" in mac  # the job builds that name and attaches it to the release
    assert 'tag" = "v$v"' in mac  # a tag that doesn't match the app's version never becomes a release
    assert "tools/macos/build.sh" in mac
    for theme in ("light", "dark"):  # one button for each GitHub theme, next to the Windows pair
        assert f"docs/assets/download-mac-{theme}.svg" in README
        assert (ROOT / "docs" / "assets" / f"download-mac-{theme}.svg").is_file()
    # says what an un-notarised first open looks like: macOS 15+ (Open Anyway) is the main path, right-click only for 14
    mac_steps = README[README.index("### macOS"):README.index("### Check your download")]
    assert "System Settings ▸ Privacy & Security" in mac_steps and "Open Anyway" in mac_steps
    assert "password or Touch ID" in mac_steps and "Applications" in mac_steps
    assert mac_steps.index("Open Anyway") < mac_steps.index("Right-click")  # the right-click note comes after
    assert "macOS 14" in mac_steps[mac_steps.index("Right-click") - 200:mac_steps.index("Right-click") + 50]


def test_the_lite_buttons_point_at_the_files_the_same_release_carries():
    """Lite: a button next to each full one, one line on what it is, and CI builds and attaches both Lite files."""
    links = re.findall(r'href="([^"]+)"|\]\(([^)]+)\)', README)
    urls = {a or b for a, b in links}
    assert f"../../releases/latest/download/{FIXED_LITE}" in urls
    assert f"../../releases/latest/download/{FIXED_LITE_MAC}" in urls
    for osn in ("windows", "mac"):
        for theme in ("light", "dark"):  # one for each GitHub theme, like the full buttons
            assert f"docs/assets/download-lite-{osn}-{theme}.svg" in README
            assert (ROOT / "docs" / "assets" / f"download-lite-{osn}-{theme}.svg").is_file()
    assert "the same features, without the 3D controller" in README
    assert re.search(r"\d+ MB download instead of \d+ MB", README), "the size difference, measured"
    win = CI[CI.index("  build:"):CI.index("  build-mac:")]
    mac = CI[CI.index("  build-mac:"):]
    assert "build.ps1 -Lite" in win and FIXED_LITE in win and "/DLite=1" in win
    assert "build.sh --lite" in mac and FIXED_LITE_MAC in mac
    for job in (win, mac):  # Lite goes on the SAME release: the version tag check stays one, the upload one list
        assert job.count("gh release create") == 1 and "Lite" in job[job.index("Publish the release"):]


def test_windows_and_mac_jobs_share_one_release_whichever_finishes_first():
    win = CI[CI.index("  build:"):CI.index("  build-mac:")]
    mac = CI[CI.index("  build-mac:"):]
    for job in (win, mac):
        assert "gh release view" in job and "gh release upload" in job and "gh release create" in job


def test_only_version_tags_publish_and_only_that_job_may_write():
    assert "permissions:\n  contents: read" in CI  # everything else reads only
    for start in ("  build:", "  build-mac:"):
        build = CI[CI.index(start):]
        assert "contents: write" in build and "if: startsWith(github.ref, 'refs/tags/v')" in build
    assert CI.count("contents: write") == 2  # exactly the two release jobs


def test_every_picture_in_the_readme_is_in_the_repo():
    pics = re.findall(r'(?:src|srcset)="([^"]+)"', README)
    assert len(pics) >= 6
    for p in pics:
        assert (ROOT / p).is_file(), p


def test_the_readme_says_what_the_app_does_and_keeps_its_promises():
    for words in ("Checkup", "History", "All-in-one", "Health checker", "Calibrator", "Compatibility", "translator",
                  "Xbox", "PS4", "Nothing about you is sent anywhere",
                  "Installs no drivers", "More info ▸ Run anyway", "not affiliated"):
        assert words in README, words
    assert "PS5 controller" not in README.replace("PS5 DualSense controller", "")  # no virtual PS5 pad exists


# ------------------------------------------------------------------------------------------ install help, open source
RELEASE_NOTES = (ROOT / "packaging" / "release-notes.md").read_text(encoding="utf-8")
SHA_WIN = "certutil -hashfile DualHealth-setup.exe SHA256"
SHA_MAC = "shasum -a 256 ~/Downloads/DualHealth-mac.dmg"
DEFENDER = "https://www.microsoft.com/wdsi/filesubmission"


@pytest.mark.parametrize("name,text", [("README", README), ("release notes", RELEASE_NOTES)])
def test_install_steps_match_todays_macos_and_windows(name, text):
    """The README and every release page say the same: Open Anyway (macOS 15+) first, right-click only for 14;
    SmartScreen and Defender with the SHA-256 check; and why (unsigned, free, code public)."""
    for needle in ("Open Anyway", "Privacy & Security", "Touch ID", "Applications", "On macOS 14",
                   "More info ▸ Run anyway", "Defender", "false positive", "SHA256.txt", SHA_WIN, SHA_MAC, DEFENDER,
                   "isn't signed"):
        assert needle in text, (name, needle)
    assert text.index("Open Anyway") < text.index("On macOS 14")  # the new way is the main path, the old one a note


def test_the_docs_agree_on_the_mac_steps():
    mac = (ROOT / "docs" / "RELEASE_MAC.md").read_text(encoding="utf-8")
    lim = (ROOT / "docs" / "LIMITATIONS.md").read_text(encoding="utf-8")
    assert "Open Anyway" in mac and "macOS 14" in mac and "Touch ID" in mac
    assert "Open Anyway" in lim and "Defender" in lim


def test_the_readme_says_it_is_free_and_open_source():
    for words in ("## Free and open source", "MIT", "free forever", "Releases page", "SHA-256", "fork",
                  "only happen through the maintainer", "pull request", "GitHub Issues", "Report a problem"):
        assert words in README, words
    assert (ROOT / "LICENSE").is_file()
    assert "(../../issues)" in README and "SECURITY.md" in README and "CONTRIBUTING.md" in README


def test_security_and_contributing_exist_and_say_the_essentials():
    sec = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "private" in sec.lower() and "Report a vulnerability" in sec and "Security" in sec and "Releases" in sec
    con = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for words in ("Issues", "declined", "uv run pytest", "uv run ruff", "fork"):
        assert words in con, words


def test_no_real_names_in_the_public_files():
    """The copyright holder stays "M": no personal names in the files the public reads."""
    for f in ("README.md", "SECURITY.md", "CONTRIBUTING.md", "PRIVACY.md", "packaging/release-notes.md"):
        text = (ROOT / f).read_text(encoding="utf-8")
        assert "Copyright" not in text or "Copyright (c) 2026 M" in text
        assert not re.search(r"@(?!users)\w+\.\w+", text), f  # no e-mail addresses
    assert "Copyright (c) 2026 M" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_the_privacy_wording_names_both_optional_network_actions():
    priv = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    for text in (priv, README):
        text = " ".join(text.split())
        assert "High-detail textures" in text and "Check for updates" in text
        assert "only when you press" in text
    assert "no update check" not in priv.lower()

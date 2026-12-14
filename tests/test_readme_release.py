"""The README's download button and the release CI publishes must agree, and every picture the README shows must be in
the repo (owner, 2026-12-14: "as simple as a setup button")."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
FIXED = "DualHealth-setup.exe"
FIXED_MAC = "DualHealth-mac.dmg"


def test_the_download_button_points_at_the_file_every_release_publishes():
    links = re.findall(r'href="([^"]+)"|\]\(([^)]+)\)', README)
    downloads = [a or b for a, b in links if (a or b).endswith(".exe")]
    assert downloads and all(d == f"../../releases/latest/download/{FIXED}" for d in downloads), downloads
    assert f"dist/{FIXED}" in CI and "gh release create" in CI  # CI copies the installer to that name and publishes it
    assert "$tag -ne \"v$v\"" in CI  # a tag that doesn't match the app's version never becomes a release


def test_the_mac_button_points_at_the_dmg_the_mac_job_publishes():
    links = re.findall(r'href="([^"]+)"|\]\(([^)]+)\)', README)
    downloads = [a or b for a, b in links if (a or b).endswith(".dmg")]
    assert downloads and all(d == f"../../releases/latest/download/{FIXED_MAC}" for d in downloads), downloads
    mac = CI[CI.index("  build-mac:"):]
    assert FIXED_MAC in mac and "gh release" in mac  # the job builds that name and attaches it to the release
    assert 'tag" = "v$v"' in mac  # a tag that doesn't match the app's version never becomes a release
    assert "tools/macos/build.sh" in mac
    for theme in ("light", "dark"):  # one button for each GitHub theme, next to the Windows pair
        assert f"docs/assets/download-mac-{theme}.svg" in README
        assert (ROOT / "docs" / "assets" / f"download-mac-{theme}.svg").is_file()
    assert "Right-click" in README and "Open Anyway" in README  # says what an un-notarised first open looks like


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
    for words in ("Checkup", "History", "Controller translator", "Xbox", "PS4", "Nothing leaves your computer",
                  "Installs no drivers", "More info ▸ Run anyway", "not affiliated"):
        assert words in README, words
    assert "PS5 controller" not in README.replace("PS5 DualSense controller", "")  # no virtual PS5 pad exists

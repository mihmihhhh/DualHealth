# Final presentation pass: the GitHub page must match the finished app

**When:** last. After all the UI and polish work, after every branch is merged and every brief item in
`docs/notes-incoming/` is resolved, and after DualHealth Lite if it ships in the same release. Nothing else should
change after this pass except the release itself.

**Why:** the README, its pictures, the release notes and the repo's About box were written on 2026-12-14, before
the Mac UI pass. Anything that changed since (a page renamed, a feature reworded, a new download) must be shown and
explained the way the finished app does it. Words, pictures and links: everything a visitor sees must be current.

**Who:** whichever agent finishes last (the Mac agent, per the roadmap), with the owner for the GitHub settings
only they can change.

---

## 1. Bring everything together

- [ ] Every branch merged into one (windows-phase and mac-overview-3d); `uv run ruff check src tests` clean; the full
      test suite green, in groups.
- [x] `docs/notes-incoming/`: every brief item done, or moved to `docs/LIMITATIONS.md` as an honest limit. The folder
      is for work in flight: empty it or mark each file "resolved".

## 2. Pictures

- [x] `uv run python tools/readme_shots.py`: the README screenshots, from the finished UI. It needs a real screen.
- [x] Look at every picture. It shows the current design, with no debug overlays and no half-loaded 3D view, and
      the sample history tells a calm, realistic story.
- [x] If the pages changed, update `SHOTS` in `tools/readme_shots.py` (for example the "Compatibility" page, or
      a new page worth showing) and the README's `<img>` tags together.
- [x] `uv run python tools/social_preview.py`. The owner uploads it: repo Settings ▸ General ▸ Social preview.
- [x] `docs/assets/icon.png` matches the app icon (`tools/make_app_icon.py`), if the icon changed.

## 3. Words: check every claim against the finished app

Read README.md line by line with the app open. Each sentence must be true and use the app's own names.

- [x] **The tagline and "What it does" table:** every feature named the way the app names it. Add anything new,
      such as lighting controls, the gyro switch or the History conclusion; remove anything that's gone.
- [x] **The translator:**
  - the page's name, (renamed from "PS to Xbox" on 2026-12-14);
  - Xbox and PS4 as offered;
  - "anti-cheat is up to you";
  - "needs ViGEmBus you install yourself".
- [x] **Supported controllers:** the DualSense; the Edge "recognised but not tested", unless it has been tested
      since; PS4 and PS3 pads "says so, not supported".
- [x] **Install:**
  - the Windows steps still match the installer (button names, SmartScreen);
  - **the Mac section:** if a Mac download exists, add its button (see `docs/assets/download-windows-*.svg` for the
    pattern, one per GitHub theme) and replace "on its way";
  - **DualHealth Lite:** if it ships, give it its own button, with one line on how it differs (no 3D view, a much
    smaller download).
- [x] **"Your controller, your data":** still true. Compare with `src/dualsense_health/about.py` (the welcome) and
      `PRIVACY.md`. All three must say the same thing.
- [x] **Questions:** the answers match the app's own FAQ (`ui/pages/faq.py`) and Help pages.
- [x] **Other docs:**
  - `docs/LIMITATIONS.md` is current (anything fixed since is removed, anything new is added);
  - `docs/DEVELOPMENT.md` lists the current tools and layout;
  - `packaging/release-notes.md` is right for this release;
  - THIRD_PARTY_NOTICES.md and CREDITS.md cover every bundled part (`tools/collect_licenses.py`).
- [x] **pyproject.toml** `description`, and the installer's `AppComments` (`packaging/windows/DualHealth.iss`), say
      what the app is in the same words as the README tagline.
- [x] **Plain, short English** throughout: the owner's rule. No jargon a non-technical player wouldn't know, or
      explain it in the same sentence.

## 4. The landing page and the release (owner + agent)

The repo's landing page is the README on **main**. Nothing above is visible there until it is merged.

> **Note for the owner (2026-12-15):** sections 1 (second bullet), 2 and 3 are done on branch `mac-presentation`.
> Section 1's first bullet (every branch merged, full tests green) is the integration worker's. Still yours:
> 1. Review and merge `mac-presentation` (and the final branch) into main; nothing here is pushed.
> 2. Upload `docs/assets/social-preview.png` in Settings ▸ General ▸ Social preview, and fill the About box.
> 3. Raise the version, tag, push the tag; then press the README buttons (Windows, Mac, Lite for each) on the live page.
> 4. On Windows, check the installer's button names and the SmartScreen wording (not checkable on a Mac), and re-take
>    `docs/assets/screens/translator.png` there if you want the picture from real Windows.
> 5. Three notes stay open in `docs/notes-incoming/`: the Mac roadmap (P1, Compatibility on Mac, after launch), and the
>    Windows checks for Turn off controller and the background translator.

- [ ] **Owner:** approve the merge into main: a pull request from the final branch, merged by the owner.
- [ ] **Owner, in repo Settings:**
  - the **About** box: description (the README tagline), website (the Releases page) and topics:
    `dualsense` `ps5` `controller` `gamepad` `stick-drift` `diagnostics` `calibration` `windows` `macos`;
  - the social preview;
  - optionally the repo name (`dualhealth`): the README's links are relative, so they survive a rename.
- [ ] Raise `__version__` (`src/dualsense_health/__init__.py`), then tag `vX.Y.Z` on main and push the tag. CI
      builds, smoke-tests and publishes the Release with `DualHealth-setup.exe` (`docs/DEVELOPMENT.md` ▸ Releasing).
- [ ] **After the release:**
  - on the landing page, press the README's download button: it must download the new installer;
  - install it on a clean Windows user, open it, and check the Start-menu icon and name;
  - check the page in both GitHub themes (light and dark): the button and the Overview picture swap;
  - check that the release page shows the install steps.

## 5. Done means

A stranger who lands on the repo understands in ten seconds what DualHealth is, sees the real app, presses one
button, installs it without a terminal, and finds nothing on the page that the app doesn't do.
`tests/test_readme_release.py` must still pass. Extend it if the page gains a new download or a new picture.

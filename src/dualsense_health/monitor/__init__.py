"""Background tracking: a separate, headless process (no Qt, no drawing). Measured 2026-12-12 on the owner's
controller: batch reading 10×/s = 0.2 % of one core, ~30 MB; every report still processed (PROJECT_NOTES §31)."""

// The stick mapping, kept free of three.js so a test can run it under plain node (tests/js/stick_range.mjs).
//
// raw byte (0..255, 128 = centre) -> -1..+1 -> the cap's tilt angle. Full deflection must reach the full mechanical tilt:
//  - a raw 0 (stick hard left / up) is a REAL reading, not "no data": only a missing / non-numeric field falls back to
//    the centre (the old `|| 128` turned 0 into the centre, so the cap never tipped on the left and top of the gate);
//  - 255 reads +1.000 and 0 reads -1.008, so the ends are clamped to exactly ±1 (never short of full);
//  - the gate is round: a corner (both axes full) is brought back to radius 1, not left at 1.41.
// A real DualSense stick leans about 22-25 degrees from centre at the gate; the model file says 15 (a video's
// clamp), so the rig uses STICK_MAX_DEG instead.

export const STICK_MAX_DEG = 22;
export const STICK_CENTRE = 128;

export function rawToUnit(v) {
  const n = typeof v === "number" ? v : v == null ? NaN : +v;
  const raw = Number.isFinite(n) ? n : STICK_CENTRE;
  return Math.max(-1, Math.min(1, (raw - STICK_CENTRE) / 127));
}

export function gate(x, y) {
  const r = Math.hypot(x, y);
  return r > 1 ? [x / r, y / r] : [x, y];
}

export function stickUnit(rawX, rawY) {
  return gate(rawToUnit(rawX), rawToUnit(rawY));
}

// the tilt angle (degrees) the cap leans for a (smoothed) deflection; 1.15 only lets the spring overshoot a little
export function tiltDegrees(x, y, maxDeg = STICK_MAX_DEG) {
  return maxDeg * Math.min(1.15, Math.hypot(x, y));
}

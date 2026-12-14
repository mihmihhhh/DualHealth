// Runs the REAL web/js/stick.js under node: full deflection must reach the full mechanical lean, in every direction.
// Prints one JSON report; tests/test_view3d_stick.py asserts on it.
const { STICK_MAX_DEG, rawToUnit, stickUnit, tiltDegrees } = await import("./js/stick.js");

const lean = (rx, ry) => { const [x, y] = stickUnit(rx, ry); return tiltDegrees(x, y); };
const out = {
  max: STICK_MAX_DEG,
  unit: { zero: rawToUnit(0), c: rawToUnit(128), full: rawToUnit(255), missing: rawToUnit(undefined), nan: rawToUnit("x"),
          str: rawToUnit("255"), one: rawToUnit(1), over: rawToUnit(300), under: rawToUnit(-20) },
  lean: { left: lean(0, 128), right: lean(255, 128), up: lean(128, 0), down: lean(128, 255), centre: lean(128, 128),
          corner: lean(255, 255), corner0: lean(0, 0), half: lean(128 + 64, 128), tiny: lean(129, 128) },
  gate: stickUnit(255, 255).map((v) => +v.toFixed(6)),
  // every direction round the gate reaches the same lean (no weak side)
  ring: Array.from({ length: 72 }, (_, i) => {
    const a = (i * 5 * Math.PI) / 180;
    const [x, y] = stickUnit(128 + 127 * Math.cos(a) * 1.2, 128 + 127 * Math.sin(a) * 1.2);
    return tiltDegrees(x, y);
  }),
};
console.log(JSON.stringify(out));

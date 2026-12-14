"""Generate a procedural studio environment as a Radiance .hdr (equirect), the Qt Quick 3D stand-in for the web viewer's
code-generated PMREM room (studio.js): a soft key panel upper-left-front, a fill, two rim strips, a dim horizon.

    uv run python prototypes/qtquick3d/gen_env.py   ->  prototypes/qtquick3d/studio_env.hdr
Equirect convention in Qt: u = longitude (centre = -Z), v = latitude (top = +Y). The room is in the *model/world* frame
the QML uses (+Y up, +Z toward the camera in the front view).
"""
from pathlib import Path

import numpy as np

W, H = 1024, 512
OUT = Path(__file__).with_name("studio_env.hdr")


def dirs():
    u = (np.arange(W) + 0.5) / W
    v = (np.arange(H) + 0.5) / H
    lon = (u - 0.5) * 2 * np.pi  # 0 = -Z in Qt's convention (centre of the image)
    lat = (0.5 - v) * np.pi
    lon, lat = np.meshgrid(lon, lat)
    x = np.cos(lat) * np.sin(lon)
    y = np.sin(lat)
    z = -np.cos(lat) * np.cos(lon)
    return np.stack([x, y, z], -1)


def panel(d, az_deg, el_deg, w_deg, h_deg, soft=0.35):
    """soft-edged rectangle in angle space around a direction (az 0 = +Z, +90 = +X)"""
    az, el = np.radians(az_deg), np.radians(el_deg)
    c = np.array([np.sin(az) * np.cos(el), np.sin(el), np.cos(az) * np.cos(el)])
    right = np.cross([0, 1, 0], c)
    right /= np.linalg.norm(right)
    up = np.cross(c, right)
    facing = d @ c
    a = np.degrees(np.arctan2(d @ right, facing))
    b = np.degrees(np.arctan2(d @ up, facing))

    def edge(t, half):
        s = half * soft
        return np.clip((half - np.abs(t)) / s, 0, 1)

    m = edge(a, w_deg / 2) * edge(b, h_deg / 2)
    return (m * m * (3 - 2 * m)) * (facing > 0)


def srgb2lin(h):
    c = np.array([(h >> 16) & 255, (h >> 8) & 255, h & 255]) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def v3(a):
    return np.array(a, dtype=float)


def mdirs():
    """equirect directions in the MASTER frame (studio.js: +Y = face normal, +Z = player's side, three.js units).
    proto (x, y, z) = master (x, -z, y)  =>  master = (x_p, z_p, -y_p)"""
    d = dirs()
    # measured on a mirror sphere (Qt 6.12, Metal): the equirect direction (x, y, z) reaches the scene as world (-z, y, x),
    # so convert to the world (viewer) frame first, then to the master frame (x, z, -y)
    w = np.stack([-d[..., 2], d[..., 1], d[..., 0]], -1)
    return np.stack([w[..., 0], w[..., 2], -w[..., 1]], -1)


def light_dir(az, el):
    a, e = np.radians(az), np.radians(el)
    return v3([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)])


def rect(d, pos, w, h):
    """ray hits of a w x h plane at `pos` (faces the origin, like Mesh.lookAt) -> (t, mask)"""
    c = pos / np.linalg.norm(pos)
    right = np.cross(c, [0, 1, 0])
    if np.linalg.norm(right) < 1e-6:
        right = np.cross(c, [0, 0, 1])
    right /= np.linalg.norm(right)
    up = np.cross(-c, right)
    dn = d @ c
    safe = np.where(dn > 1e-4, dn, 1.0)
    t = np.linalg.norm(pos) / safe
    p = d * t[..., None]
    u, v = p @ right, p @ up
    m = (dn > 1e-4) & (np.abs(u) < w / 2) & (np.abs(v) < h / 2)
    return np.where(m, t, np.inf), m


def build(az=28.0, el=52.0, intensity=1.0, warmth=0.08, size=1.0, rim=1.0, fill=1.0, scrim=1.0, ss=2):
    """studio.js _layout() (dark theme, default 'studio' preset), baked at the reflected-room azimuth `az` (= light azimuth
    + ENV_OFFSET 162; the key panel sits there). Everything in the room turns with it."""
    global W, H
    W, H = 1024, 512
    d = mdirs()
    y = d[..., 1]
    top, bot = srgb2lin(0x15171b), srgb2lin(0x050506)
    tt = np.clip(y * 0.5 + 0.5, 0, 1)[..., None]
    img = bot + (top - bot) * tt
    best = np.full(d.shape[:2], np.inf)

    def put(pos, w, h, col):
        nonlocal img
        t, m = rect(d, pos, w, h)
        win = t < best
        best[win] = t[win]
        img = np.where(win[..., None], col, img)

    def at(az_, el_, r=3.4):
        return light_dir(az_ + az, el_) * r

    def warm(wv):
        cool, wm = [0.82, 0.9, 1.0], [1.0, 0.83, 0.64]
        t, c = abs(wv), (cool if wv < 0 else wm)
        return v3([1 + (c[i] - 1) * t for i in range(3)])

    s = size
    key_pos = light_dir(az, el) * 3.4
    scr_pos = at(180, 38)
    fill_pos, rimr_pos, riml_pos = at(-81 - 0, 17), at(119 - 0, 20), at(-145, 16)
    # the layout is relative to the key at az 0; absolute azimuth = relative + az
    put(key_pos, 3.0 * s, 2.0 * s, warm(warmth) * 2.6 * intensity / s ** 1.2)
    put(scr_pos, 3.4, 1.5, warm(warmth * 0.5) * 1.1 * scrim * min(1.2, intensity))
    put(fill_pos, 1.2, 2.6, srgb2lin(0xf2f4f8) * 0.6 * fill)
    put(rimr_pos, 0.5, 3.2, srgb2lin(0xdfe6f5) * 4.0 * rim)
    put(riml_pos, 0.5, 3.2, srgb2lin(0xe3e9f6) * 3.2 * rim)
    put(light_dir(168 + az, 3.4) * 3.4, 4.0, 0.35, srgb2lin(0xd6def0) * 1.6)
    put(v3([0, -3.0, 0]), 3.5, 3.5, srgb2lin(0xffffff) * 0.1)
    for k in range(6):
        a = k / 6 * 2 * np.pi
        put(v3([np.sin(a) * 3.3, -0.75, np.cos(a) * 3.3]), 3.6, 0.42, srgb2lin(0xdce4f4) * 1.35)
    return img.astype(np.float32)


def main():
    img = build()
    # soft panel edges (PMREM sigma 0.035 rad ~ 2 deg): a small separable box blur, wrapped in longitude
    k = 3
    for ax in (1, 0):
        acc = np.zeros_like(img)
        for s_ in range(-k, k + 1):
            acc += np.roll(img, s_, axis=ax) * np.exp(-0.5 * (s_ / 1.6) ** 2)
        img = acc / sum(np.exp(-0.5 * (s_ / 1.6) ** 2) for s_ in range(-k, k + 1))
    write_hdr(OUT, img.astype(np.float32))
    print("wrote", OUT, img.max())


def write_hdr(path, rgb):
    mx = rgb.max(-1)
    mant, exp = np.frexp(mx)
    scale = np.where(mx > 1e-32, mant * 256.0 / np.where(mx > 0, mx, 1), 0)
    rgbe = np.zeros(rgb.shape[:2] + (4,), np.uint8)
    rgbe[..., :3] = np.clip(rgb * scale[..., None], 0, 255).astype(np.uint8)
    rgbe[..., 3] = np.where(mx > 1e-32, exp + 128, 0).astype(np.uint8)
    with open(path, "wb") as f:
        f.write(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n")
        f.write(f"-Y {rgb.shape[0]} +X {rgb.shape[1]}\n".encode())
        f.write(rgbe.tobytes())  # flat (uncompressed) scanlines


if __name__ == "__main__":
    main()

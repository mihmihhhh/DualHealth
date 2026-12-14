"""Generate a procedural studio environment as a Radiance .hdr (equirect), the Qt Quick 3D stand-in for the web viewer's
code-generated PMREM room (studio.js): a soft key panel upper-left-front, a fill, two rim strips, a dim horizon.

    uv run python prototypes/qtquick3d/gen_env.py   ->  prototypes/qtquick3d/studio_env.hdr
Equirect convention in Qt: u = longitude (centre = -Z), v = latitude (top = +Y). The room is in the *model/world* frame
the QML uses (+Y up, +Z toward the camera in the front view).
"""
from pathlib import Path

import numpy as np

W, H = 512, 256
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


def main():
    d = dirs()
    y = d[..., 1]
    # base: dim cool room, slightly brighter toward the horizon band, dark below
    base = 0.05 + 0.05 * np.exp(-((y - 0.1) ** 2) / 0.08) + 0.03 * np.clip(y, 0, 1)
    img = np.stack([base * 0.95, base * 0.98, base * 1.05], -1)
    # key panel (upper left front: az -28 = left of the camera, el 52), warm-white
    img += panel(d, -28, 52, 60, 40)[..., None] * np.array([2.7, 2.6, 2.4]) * 1.0
    # fill from the right, low
    img += panel(d, 70, 20, 50, 30)[..., None] * np.array([0.55, 0.6, 0.7])
    # two cool rim strips from behind
    img += panel(d, 150, 25, 16, 60)[..., None] * np.array([0.9, 1.0, 1.3]) * 1.2
    img += panel(d, -150, 25, 16, 60)[..., None] * np.array([0.9, 1.0, 1.3]) * 1.2
    # scrim opposite the key (what upward faces mirror toward a 3/4 camera)
    img += panel(d, 38, 38, 70, 28)[..., None] * np.array([0.9, 0.9, 0.95])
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

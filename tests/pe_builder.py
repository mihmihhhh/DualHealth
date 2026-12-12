"""Smallest valid Windows program files (PE32+, one .idata section) with a chosen import table, so the game scanner can
be tested on realistic binaries without a Windows toolchain. They import functions but contain no code at all."""

from __future__ import annotations

import struct


def _align(n: int, a: int) -> int:
    return (n + a - 1) // a * a


def build_pe(imports: dict[str, list[str]], extra: bytes = b"", dll: bool = False) -> bytes:
    """imports: {"xinput1_4.dll": ["XInputGetState"], ...}; extra: bytes appended to the section (strings)."""
    rva = 0x1000
    names = list(imports)
    desc_size = 20 * (len(names) + 1)
    # layout inside the section: descriptors | per dll: ILT, IAT | hint/name entries | dll names | extra
    off = desc_size
    ilt, iat = {}, {}
    for d in names:
        n = (len(imports[d]) + 1) * 8
        ilt[d], off = off, off + n
        iat[d], off = off, off + n
    hint = {}
    for d in names:
        for fn in imports[d]:
            hint[(d, fn)] = off
            off += _align(2 + len(fn) + 1, 2)
    dllname = {}
    for d in names:
        dllname[d] = off
        off += len(d) + 1
    extra_at = off
    size = off + len(extra)
    sec = bytearray(size)
    for i, d in enumerate(names):
        struct.pack_into("<IIIII", sec, 20 * i, rva + ilt[d], 0, 0, rva + dllname[d], rva + iat[d])
        for k, fn in enumerate(imports[d]):
            for table in (ilt, iat):
                struct.pack_into("<Q", sec, table[d] + 8 * k, rva + hint[(d, fn)])
            struct.pack_into(f"<H{len(fn)}s", sec, hint[(d, fn)], 0, fn.encode())
        sec[dllname[d]:dllname[d] + len(d)] = d.encode()
    sec[extra_at:extra_at + len(extra)] = extra

    file_align, sect_align = 0x200, 0x1000
    raw_size = _align(size, file_align)
    image_size = rva + _align(max(size, 1), sect_align)
    dos = bytearray(64)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 64)
    coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 240, 0x2022 if dll else 0x22)
    opt = struct.pack("<HBBIIIII", 0x20B, 14, 0, 0, raw_size, 0, 0, rva)
    opt += struct.pack("<QIIHHHHHHIIIIHHQQQQII", 0x140000000, sect_align, file_align, 6, 0, 0, 0, 6, 0, 0,
                       image_size, 0x200, 0, 3, 0x8160, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    dirs = [(0, 0)] * 16
    dirs[1] = (rva, desc_size)
    opt += b"".join(struct.pack("<II", a, b) for a, b in dirs)
    assert len(opt) == 240
    section = struct.pack("<8sIIIIIIHHI", b".idata", size, rva, raw_size, 0x200, 0, 0, 0, 0, 0xC0000040)
    head = bytes(dos) + b"PE\0\0" + coff + opt + section
    head += bytes(0x200 - len(head))
    return head + bytes(sec) + bytes(raw_size - size)

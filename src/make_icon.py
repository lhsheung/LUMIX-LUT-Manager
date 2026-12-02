# -*- coding: utf-8 -*-
"""生成 app.ico：深色圆角方块 + 一条 LUT 色带（纯标准库，不依赖 Pillow）。"""
import struct
from pathlib import Path

OUT = Path(__file__).resolve().parent / "app.ico"
STOPS = [(255, 138, 61), (46, 196, 182), (61, 123, 255)]


def ramp(t):
    t = max(0.0, min(1.0, t)) * 2
    if t <= 1:
        a, b, f = STOPS[0], STOPS[1], t
    else:
        a, b, f = STOPS[1], STOPS[2], t - 1
    return tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def inside_round(x, y, w, h, r):
    cx = min(max(x, r), w - 1 - r)
    cy = min(max(y, r), h - 1 - r)
    dx, dy = x - cx, y - cy
    return dx * dx + dy * dy <= r * r + 0.5


def render(w):
    h = w
    r = max(2, round(w * 0.18))
    bgra = bytearray()
    mask_bits = []
    for y in range(h - 1, -1, -1):              # BMP 自下而上
        row = bytearray()
        for x in range(w):
            if not inside_round(x, y, w, h, r):
                row += bytes((0, 0, 0, 0))
                continue
            # 背景：深色轻微纵向渐变
            g = int(0x1c + 0x10 * (y / h))
            R = G = B = g
            # 色带区
            if h * 0.33 <= y <= h * 0.67 and w * 0.13 <= x <= w * 0.87:
                t = (x - w * 0.13) / (w * 0.74)
                R, G, B = ramp(t)
            row += bytes((B, G, R, 255))
        bgra += row
    # AND mask（1bpp，1=透明），每行 4 字节对齐
    mrow_bytes = ((w + 31) // 32) * 4
    for y in range(h - 1, -1, -1):
        bits = bytearray(mrow_bytes)
        for x in range(w):
            if not inside_round(x, y, w, h, r):
                bits[x // 8] |= (0x80 >> (x % 8))
        mask_bits.append(bytes(bits))
    mask = b"".join(mask_bits)
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, w * h * 4 + len(mask), 0, 0, 0, 0)
    return header + bytes(bgra) + mask


def main():
    sizes = [16, 32, 48, 64, 128, 256]
    images = [(s, render(s)) for s in sizes]
    count = len(images)
    out = bytearray(struct.pack("<HHH", 0, 1, count))
    offset = 6 + 16 * count
    entries = bytearray()
    for s, data in images:
        b = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", b, b, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out += entries
    for _, data in images:
        out += data
    OUT.write_bytes(bytes(out))
    print("wrote", OUT, len(out), "bytes")


if __name__ == "__main__":
    main()

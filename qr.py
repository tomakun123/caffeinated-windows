"""
Minimal QR code encoder: byte mode, error correction M, versions 1-6.
Enough for a link of up to 106 characters, without another dependency.
"""
from __future__ import annotations
from typing import Optional
from PIL import Image

# version: (error-correction bytes per block, number of blocks, data bytes per block)
_VERSIONS = {1: (10, 1, 16), 2: (16, 1, 28), 3: (26, 1, 44), 4: (18, 2, 32), 5: (24, 2, 43), 6: (16, 4, 27)}

_MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: r * c % 2 + r * c % 3 == 0,
    lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0,
]

# GF(256) tables for Reed-Solomon
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _EXP[_i + 255] = _x
    _LOG[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)


def _ec_bytes(data: list[int], n: int) -> list[int]:
    gen = [1]
    for i in range(n):                              # product of (x - 2^i)
        nxt = gen + [0]
        for j, g in enumerate(gen):
            nxt[j + 1] ^= _EXP[_LOG[g] + i]
        gen = nxt
    rem = data + [0] * n
    for i in range(len(data)):
        if rem[i]:
            f = _LOG[rem[i]]
            for j, g in enumerate(gen):
                rem[i + j] ^= _EXP[_LOG[g] + f]
    return rem[-n:]


def _codewords(data: bytes, version: int) -> list[int]:
    n_ec, n_blocks, per_block = _VERSIONS[version]
    total = n_blocks * per_block
    bits  = f"0100{len(data):08b}" + "".join(f"{b:08b}" for b in data) + "0000"
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(total - len(words))]
    blocks = [words[i:i + per_block] for i in range(0, total, per_block)]
    return [w for col in zip(*blocks) for w in col] + \
           [w for col in zip(*(_ec_bytes(b, n_ec) for b in blocks)) for w in col]


def _penalty(m: list[list[bool]]) -> int:
    """How hard the pattern is to scan: long runs, solid blocks, finder look-alikes."""
    n, score = len(m), 0
    for line in m + [list(col) for col in zip(*m)]:
        run = 1
        for a, b in zip(line, line[1:] + [None]):
            if a == b:
                run += 1
            else:
                score += run - 2 if run >= 5 else 0
                run = 1
        s = "".join("#" if v else "." for v in line)
        score += 40 * sum(s.startswith(("#.###.#....", "....#.###.#"), i) for i in range(n - 10))
    for r in range(n - 1):
        for c in range(n - 1):
            score += 3 * (m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1])
    return score + 10 * int(abs(sum(map(sum, m)) * 20 / n ** 2 - 10))


def _build(words: list[int], version: int, mask: int) -> list[list[bool]]:
    n = 17 + 4 * version
    m: list[list[Optional[bool]]] = [[None] * n for _ in range(n)]

    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):                 # finders + separators
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    ring = max(abs(r - 3), abs(c - 3))
                    m[r0 + r][c0 + c] = ring in (0, 1, 3)
    for i in range(8, n - 8):                                       # timing
        m[6][i] = m[i][6] = i % 2 == 0
    if version > 1:                                                 # alignment
        p = n - 7
        for r in range(-2, 3):
            for c in range(-2, 3):
                m[p + r][p + c] = max(abs(r), abs(c)) != 1

    fmt = rem = mask                                                # level M is 00
    for _ in range(10):
        rem = rem << 1 ^ (0x537 if rem >> 9 else 0)
    fmt = (fmt << 10 | rem) ^ 0x5412
    for i in range(15):
        bit = bool(fmt >> i & 1)
        m[i if i < 6 else i + 1 if i < 8 else n - 15 + i][8] = bit
        m[8][n - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = bit
    m[n - 8][8] = True

    bits = iter("".join(f"{w:08b}" for w in words))
    col, up = n - 1, True
    while col > 0:
        if col == 6:                                                # skip the timing column
            col -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for c in (col, col - 1):
                if m[r][c] is None:
                    m[r][c] = (next(bits, "0") == "1") ^ _MASKS[mask](r, c)
        col, up = col - 2, not up
    return m


def make_qr(text: str) -> list[list[bool]]:
    """Return the code as rows of booleans (True = dark), without a quiet zone."""
    data = text.encode()
    for version, (_, blocks, per_block) in _VERSIONS.items():
        if len(data) + 2 <= blocks * per_block:
            words = _codewords(data, version)
            return min((_build(words, version, k) for k in range(8)), key=_penalty)
    raise ValueError("text is too long for a QR code")


def qr_image(text: str, size: int) -> Image.Image:
    """Dark-on-white image of at most size x size, with the required white margin."""
    m = make_qr(text)
    n = len(m) + 8
    img = Image.new("L", (n, n), 255)
    for r, row in enumerate(m):
        for c, dark in enumerate(row):
            if dark:
                img.putpixel((c + 4, r + 4), 0)
    return img.resize((n * max(1, size // n),) * 2, Image.NEAREST)

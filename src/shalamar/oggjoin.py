"""Several recorded voice notes joined into one, for a message made of several fixed lines (a
result: what to do, why, care at home, when to come back).

Plain Python, no codec and no library: each recording's Opus packets are copied unchanged (so
nothing is decoded, re-encoded or lost); only the Ogg pages around them are written anew, as one
logical stream with one header (RFC 3533, the Ogg format; RFC 7845, Opus in Ogg; RFC 6716 for how
many samples a packet holds). Mono Opus only, which is what tools/make_audio.py writes and what
WhatsApp shows as a voice note.
"""

from __future__ import annotations

import struct
from pathlib import Path


def _table() -> list[int]:
    out = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else (r << 1)
        out.append(r & 0xFFFFFFFF)
    return out


_CRC = _table()
SERIAL = 0x5348414C  # one stream id for every note joined here
PACKETS_PER_PAGE = 50


def _crc(data: bytes) -> int:
    c = 0
    for b in data:
        c = ((c << 8) ^ _CRC[((c >> 24) & 0xFF) ^ b]) & 0xFFFFFFFF
    return c


def packets(raw: bytes) -> list[bytes]:
    """The packets of one Ogg stream, in order."""
    out, cur, i = [], b"", 0
    while i < len(raw):
        if raw[i : i + 4] != b"OggS":
            raise ValueError("not an Ogg page")
        count = raw[i + 26]
        sizes, body = raw[i + 27 : i + 27 + count], i + 27 + count
        for size in sizes:
            cur += raw[body : body + size]
            body += size
            if size < 255:
                out.append(cur)
                cur = b""
        i = body
    return out


def samples(packet: bytes) -> int:
    """How many 48 kHz samples one Opus packet holds (RFC 6716, section 3.1)."""
    toc = packet[0]
    config, code = toc >> 3, toc & 3
    if config < 12:
        size = (480, 960, 1920, 2880)[config & 3]
    elif config < 16:
        size = (480, 960)[config & 1]
    else:
        size = (120, 240, 480, 960)[config & 3]
    frames = 1 if code == 0 else 2 if code in (1, 2) else packet[1] & 0x3F
    return size * frames


def _page(seq: int, granule: int, flag: int, contents: list[bytes]) -> bytes:
    lacing, body = b"", b""
    for p in contents:
        lacing += bytes([255] * (len(p) // 255) + [len(p) % 255])
        body += p
    head = struct.pack("<4sBBqIIIB", b"OggS", 0, flag, granule, SERIAL, seq, 0, len(lacing)) + lacing
    return head[:22] + struct.pack("<I", _crc(head + body)) + head[26:] + body


def _mono_opus(stream: list[bytes], name: str) -> None:
    if len(stream) < 2 or stream[0][:8] != b"OpusHead" or stream[0][9] != 1:
        raise ValueError(f"{name}: not a mono Opus recording")


def join(files: list[Path], out: Path) -> Path:
    """These recordings, one after another, as one voice note at `out`."""
    first = packets(files[0].read_bytes())
    _mono_opus(first, files[0].name)
    pages = [_page(0, 0, 2, [first[0]]), _page(1, 0, 0, [first[1]])]
    audio: list[bytes] = []
    for f in files:
        stream = packets(f.read_bytes())
        _mono_opus(stream, f.name)
        audio += stream[2:]
    seq, granule, batch = 2, 0, []
    for i, p in enumerate(audio):
        granule += samples(p)
        batch.append(p)
        if len(batch) == PACKETS_PER_PAGE or i == len(audio) - 1:
            pages.append(_page(seq, granule, 4 if i == len(audio) - 1 else 0, batch))
            seq, batch = seq + 1, []
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"".join(pages))
    return out

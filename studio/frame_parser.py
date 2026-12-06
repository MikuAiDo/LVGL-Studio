"""Binary frame protocol parser for the headless LVGL preview."""
from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"LVP2"
HEADER = struct.Struct("<4sHHBBIII")
MAX_PAYLOAD = 128 * 1024 * 1024

# format -> (bytes per pixel, name)
FRAME_FORMATS = {
    0: (2, "RGB565"),
    1: (4, "RGB32"),
    2: (1, "L8"),
    3: (3, "BGR888"),
}


@dataclass
class Frame:
    width: int
    height: int
    bpp: int
    pixel_format: int
    seq: int
    stride: int
    data: bytes


class FrameParser:
    def __init__(self) -> None:
        self._buffer = bytearray()

    def reset(self) -> None:
        self._buffer.clear()

    def feed(self, chunk: bytes) -> list[Frame]:
        self._buffer.extend(chunk)
        frames: list[Frame] = []

        while True:
            if len(self._buffer) < HEADER.size:
                break
            if bytes(self._buffer[:4]) != MAGIC:
                index = self._buffer.find(MAGIC, 1)
                if index < 0:
                    self._buffer.clear()
                    break
                del self._buffer[:index]
                continue

            magic, width, height, bpp, fmt, seq, size, stride = HEADER.unpack_from(self._buffer)
            expected_bpp = FRAME_FORMATS.get(fmt, (0, ""))[0]
            if (width < 1 or height < 1 or stride < 1 or
                    expected_bpp == 0 or bpp != expected_bpp or
                    size != stride * height or size > MAX_PAYLOAD):
                # Corrupt/unsupported frame: drop one byte and resync.
                del self._buffer[:1]
                continue

            total = HEADER.size + size
            if len(self._buffer) < total:
                break

            payload = bytes(self._buffer[HEADER.size:total])
            del self._buffer[:total]
            frames.append(Frame(width=width, height=height, bpp=bpp,
                                pixel_format=fmt, seq=seq, stride=stride,
                                data=payload))

        return frames

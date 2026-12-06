from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import unittest

from studio.frame_parser import HEADER, FrameParser

MAGIC = b"LVP2"


def make_frame(width=4, height=3, fmt=0, seq=1, stride=None, payload=None):
    bpp = {0: 2, 1: 4, 2: 1, 3: 3}[fmt]
    if stride is None:
        stride = width * bpp
    if payload is None:
        payload = bytes([seq & 0xFF]) * (stride * height)
    header = HEADER.pack(MAGIC, width, height, bpp, fmt, seq, len(payload), stride)
    return header + payload


class FrameParserTests(unittest.TestCase):
    def test_single_frame_split_across_chunks(self) -> None:
        data = make_frame()
        parser = FrameParser()
        self.assertEqual(parser.feed(data[:7]), [])
        frames = parser.feed(data[7:])
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].width, 4)
        self.assertEqual(frames[0].height, 3)
        self.assertEqual(frames[0].bpp, 2)
        self.assertEqual(frames[0].stride, 8)
        self.assertEqual(len(frames[0].data), 24)

    def test_all_formats(self) -> None:
        parser = FrameParser()
        frames = parser.feed(make_frame(fmt=0, seq=1) + make_frame(fmt=1, seq=2) +
                             make_frame(fmt=2, seq=3) + make_frame(fmt=3, seq=4))
        self.assertEqual([f.seq for f in frames], [1, 2, 3, 4])
        self.assertEqual([f.bpp for f in frames], [2, 4, 1, 3])

    def test_bad_magic_resyncs(self) -> None:
        parser = FrameParser()
        frames = parser.feed(b"garbage" + make_frame(seq=9))
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].seq, 9)

    def test_invalid_bpp_is_dropped(self) -> None:
        parser = FrameParser()
        payload = b"x" * 12
        bad = HEADER.pack(MAGIC, 2, 2, 3, 2, 1, len(payload), 2) + payload
        good = make_frame(seq=5)
        frames = parser.feed(bad + good)
        self.assertEqual([f.seq for f in frames], [5])

    def test_stride_size_mismatch_is_dropped(self) -> None:
        parser = FrameParser()
        payload = b"x" * 8
        bad = HEADER.pack(MAGIC, 4, 2, 2, 0, 1, len(payload), 8) + payload
        good = make_frame(seq=6)
        frames = parser.feed(bad + good)
        self.assertEqual([f.seq for f in frames], [6])


if __name__ == "__main__":
    unittest.main()

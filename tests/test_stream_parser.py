# -*- coding: utf-8 -*-
"""StreamParser 格式与大批量回放测试。

重点防回归：旧实现每帧 `buf = buf[total:]`，4.7MB / 9 万帧的 .dat 会卡在
0 帧。这里用 3000 帧合成流验证解析数量、分包和耗时可接受。
"""
import struct
import time
import unittest

from src.data_source.stream_parser import StreamParser


def packet(flag, counter, values):
    payload = struct.pack("<I", counter) + struct.pack("<18h", *values)
    field = 40 | (flag << 24)
    return b"ICLH" + struct.pack("<I", field) + payload + b"ICLT"


def make_stream(n):
    out = bytearray()
    for i in range(n):
        vals = [i % 100] * 18
        out += packet(0, i, vals)
        out += packet(1, i, vals)
    return bytes(out)


class StreamParserTest(unittest.TestCase):
    def test_single_frame_pair(self):
        raw = make_stream(1)
        frames = StreamParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].index, 0)
        self.assertEqual(frames[0].counter, 0)
        self.assertEqual(frames[0].ch0.shape, (18,))

    def test_many_frames_and_chunked_feed(self):
        raw = make_stream(3000)
        parser = StreamParser()
        frames = []
        # 故意用不整除的块长，覆盖帧头跨块
        for i in range(0, len(raw), 37):
            frames.extend(parser.feed(raw[i:i + 37]))
        self.assertEqual(len(frames), 3000)
        self.assertEqual(frames[-1].index, 2999)

    def test_large_stream_is_not_quadratic(self):
        raw = make_stream(5000)
        t0 = time.monotonic()
        frames = StreamParser().feed(raw)
        elapsed = time.monotonic() - t0
        self.assertEqual(len(frames), 5000)
        self.assertLess(elapsed, 5.0, f"解析 5000 帧耗时 {elapsed:.2f}s，疑似回退成 O(n²)")


if __name__ == "__main__":
    unittest.main()

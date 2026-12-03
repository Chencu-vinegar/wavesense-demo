# -*- coding: utf-8 -*-
"""StreamParser 格式与大批量回放测试。

重点防回归：旧实现每帧 `buf = buf[total:]`，4.7MB / 9 万帧的 .dat 会卡在
0 帧。这里用 3000 帧合成流验证解析数量、分包和耗时可接受。
"""
import struct
import time
import unittest

from src.data_source.stream_parser import McuStreamParser, StreamParser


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


def mcu_packet(ch, counter, values):
    """40B 裸 MCU 帧：AA | sub1 | sub2 | 09 | 18 个 int16 小端（最后一个高字节 0x55）。"""
    sub1 = (ch << 7) | ((counter >> 8) & 0x03)
    sub2 = counter & 0xFF
    payload = list(values)
    payload[-1] = 0x5550  # 让 frame[39] == 0x55，作为帧尾校验
    return (b"\xaa" + bytes([sub1, sub2, 0x09])
            + struct.pack("<18h", *payload))


def make_mcu_stream(n):
    out = bytearray()
    for i in range(n):
        vals = [i % 100] * 18
        out += mcu_packet(0, i * 16, vals)
        out += mcu_packet(1, i * 16, vals)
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


class McuParserTest(unittest.TestCase):
    def test_single_mcu_pair(self):
        raw = make_mcu_stream(1)
        self.assertTrue(McuStreamParser._looks_like_mcu(raw))
        frames = McuStreamParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].counter, 0)
        self.assertEqual(frames[0].ch0.shape, (18,))
        self.assertEqual(int(frames[0].ch0[0]), 0)

    def test_mcu_many_and_chunked(self):
        raw = make_mcu_stream(3000)
        parser = McuStreamParser()
        frames = []
        for i in range(0, len(raw), 41):
            frames.extend(parser.feed(raw[i:i + 41]))
        self.assertEqual(len(frames), 3000)
        self.assertEqual(frames[-1].index, 2999)

    def test_mcu_energy_layout(self):
        # 前 6 槽放 3，6-7 槽放 4，验证 range/motion 分区
        vals = [0] * 18
        for i in range(6):
            vals[i] = 3
        for i in range(6, 8):
            vals[i] = 4
        raw = mcu_packet(0, 0, vals) + mcu_packet(1, 0, vals)
        frame = McuStreamParser().feed(raw)[0]
        self.assertEqual(frame.range_energy(), 2 * 6 * 9)
        self.assertEqual(frame.motion_energy(), 2 * 2 * 16)


if __name__ == "__main__":
    unittest.main()

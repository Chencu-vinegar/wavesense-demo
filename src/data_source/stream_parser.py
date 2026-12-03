"""流式二进制帧解析器（回放与实时串口共用）。

用法：不断把字节块喂给 feed()，每次返回本次能解出的 Frame 列表。
内部维护缓冲区，自动处理粘包 / 分包：
  数据帧 52 字节：ICLH + field(低16=40, 最高字节=通道0/1) + 40 + ICLT；
  控制帧 16 字节：跳过。
ch0/ch1 凑成一对产出一个逻辑帧（104 字节）。

性能注意：
  旧实现每解析一帧就 `self.buf = self.buf[total:]`，对 4.7MB / 9 万帧的
  .dat 会产生约 400GB 的字节拷贝，回放长时间停在 0 帧。这里改为
  `bytearray + 扫描位置 pos`，只在 feed 结束时裁剪一次，整体 O(n)。
"""
import struct

import numpy as np

from .frame import Frame, N_PAYLOAD

HEAD = b"ICLH"
TAIL = b"ICLT"
DATA_LEN = 40


class StreamParser:
    def __init__(self):
        self.buf = bytearray()
        self.pending = {}
        self.index = 0

    def feed(self, data):
        self.buf.extend(data)
        buf = self.buf
        pos = 0
        frames = []

        while True:
            i = buf.find(HEAD, pos)
            if i < 0:
                # 没有完整帧头：保留末尾 3 字节（可能是被截断的 "ICL"）
                pos = max(pos, len(buf) - 3)
                break
            pos = i

            if len(buf) - pos < 8:
                break
            field = struct.unpack_from("<I", buf, pos + 4)[0]
            dlen = field & 0xFFFF
            flag = (field >> 24) & 0xFF
            total = 8 + dlen + 4

            if dlen == DATA_LEN and flag in (0, 1):
                if len(buf) - pos < total:
                    break
                payload = buf[pos + 8:pos + 8 + dlen]
                tail = buf[pos + 8 + dlen:pos + 8 + dlen + 4]
                if tail != TAIL:
                    # 帧尾不对：只跳过这个帧头，继续向后找下一个 ICLH
                    pos += 4
                    continue
                counter = struct.unpack_from("<I", payload, 0)[0]
                arr = np.array(
                    struct.unpack(f"<{N_PAYLOAD}h", payload[4:4 + 2 * N_PAYLOAD]),
                    dtype=np.int16,
                )
                pos += total
                self.pending[flag] = (counter, arr)
                if 0 in self.pending and 1 in self.pending:
                    c0, p0 = self.pending[0]
                    c1, p1 = self.pending[1]
                    frames.append(Frame(index=self.index, counter=c0, ch0=p0, ch1=p1))
                    self.index += 1
                    self.pending = {}
            elif dlen == 4:
                # 控制帧 16 字节
                if len(buf) - pos < total:
                    break
                pos += total
            else:
                # 异常长度：丢弃这个帧头，重新对齐，避免死循环
                pos += 4

        # 只裁剪一次；剩余数据通常不足一帧，规模很小
        self.buf = buf[pos:]
        return frames

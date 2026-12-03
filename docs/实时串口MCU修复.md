# 实时串口 0 帧修复（2026-12-03）

## 现象

网页切到“实时输入”，选择 `COM5`，连接成功，但：

```text
运行 xx s · 帧 0 · 实时采集：COM5
```

回放文件能出帧，只有实时串口一直 0 帧。

## 原因

雷达 USB 串口直出的是 **40 字节裸 MCU 帧**：

```text
AA | sub1 | sub2 | 09 | 36B（18 个 int16，小端） | 4B（末字节 0x55）
```

而旧 `SerialSource` 只用了 `StreamParser`，它只认 **52 字节 ICLH**：

```text
ICLH | len | flag | counter + 18 个 int16 | ICLT
```

串口流里没有 `ICLH`，所以 `StreamParser` 一个帧也解不出，`MonitorEngine`
的 `for frame in source` 永远不产出，页面帧数保持 0。

另外，不能把 36B 当成“8 个复数 I/Q、大端”来解：那样会把能量量级缩小
约 10^6，即使勉强出帧，判定阈值也永远达不到。

## 修复

`src/data_source/stream_parser.py` 新增 `McuStreamParser`：

- 同步条件：`AA` + `[3]==0x09` + `[39]==0x55`；
- 36B 按 **18 个 int16 小端**解析；
- `sub1 bit7` 区分 RX0/RX1，按 `counter` 配对；
- 产出和 ICLH 完全一致的 `Frame(ch0, ch1)`，Detector 无需改动。

`SerialSource` 首次收到数据时自动识别：

- 含 `ICLH` → `StreamParser`；
- 含合法 `AA…55` → `McuStreamParser`。

`FileReplaySource` 也支持两种格式，直接录制的裸 MCU `.dat` 也能回放。

## 实测

COM5 @ 921600，1.5 秒抓包：

| 指标 | 结果 |
|---|---|
| 原始字节 | 73,728 B |
| 解析帧数 | **921 帧**（约 600 fps） |
| 首帧距离门 | 约 9.5e3（空房/弱信号） |
| 12 秒连续抓包 | **6,040 帧**，页面帧数正常递增 |

修复后，网页实时模式从 **0 帧** 变为持续递增。

## 判定阈值说明

本机桌面位置实测短窗距离门约 **2–5e8**、远门比例约 **0.03–0.06**，
原来的 `1.8e9 / 0.08` 会一直判无人。Demo 配置已调整为：

```yaml
active_threshold: 3.5e8
far_gate_ratio: 0.02
small_move_threshold: 3.0e7
large_move_threshold: 1.5e8
```

调整后，人在桌前时页面 presence=True，灯泡正常打开。

> 这些值只针对当前雷达位置/角度；换房间或挪雷达后需要重新学习空房基线
> 并重新标定。

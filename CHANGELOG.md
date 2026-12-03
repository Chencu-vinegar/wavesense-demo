# Changelog

## V1.2 — 2026-12-03

### 无人判定
- 新增 `detector.motion_gate`：进入和保持都要求短窗动作区达到门限；
- 空房距离门毛刺不再重置离开计时，修复“人在屋外 2 分钟仍判有人”；
- 用两段现场空房数据实测：
  - 空房无空调 presence 99.9% → **0.0%**；
  - 空房有空调 presence 17.8% → **0.0%**；
  - 人在桌前 96.9%；
  - 人离开后约 30 秒判无人。
- Demo 配置：`motion_gate: 4.5e7`、`enter_frames: 5`、`leave_gap_frames: 12000`。

### 测试
- 新增 2 项动作区门限测试，总计 **31 项**全部通过。

## V1.1 — 2026-12-03

### 实时串口
- 新增 `McuStreamParser`：解析 USB 串口直出的 40B 裸 MCU 帧
  （`AA | sub1 | sub2 | 09 | 18×int16 小端 | 0x55`）；
- 修复实时模式一直 0 帧：`SerialSource` 首次收数自动识别 ICLH 52B / MCU 40B；
- 修复把 36B 误按大端复数 I/Q 解析导致能量量级缩小的问题；
- `FileReplaySource` 也支持裸 MCU `.dat` 回放；
- 实时 COM5 实测 1.5 秒 921 帧、12 秒 6040 帧。

### 配置
- Demo 现场阈值调整：`active_threshold: 3.5e8`、`far_gate_ratio: 0.02`、
  `small_move_threshold: 3.0e7`、`large_move_threshold: 1.5e8`；
- 当前桌面前实测 presence=True，灯泡正常开灯。

### 测试
- 新增 3 项 MCU 解析测试，总计 **29 项**全部通过。

## V1 — 2026-12-03

首个 Demo 版本。

### 雷达与判定
- DEV202H / ICL1122 串口实时读取；
- 规则判定：短窗距离门 + 远门比例 + 基线自适应；
- 动作分级：不动 / 小动 / 大动；
- 网页“学习空房基线”。

### WiZ 灯控
- `pywizlight` UDP 局域网直连，不经云 / Home Assistant；
- 有人立即开灯，无人按 `light_off_delay_sec` 延时关灯；
- 人回来取消关灯；
- 灯泡离线时后台重试，不阻塞雷达帧循环；
- 网页填写灯泡 IP、自动控灯开关、延时、测试开/关/读取状态；
- 支持 `-32602` 提示与 `wiz.signing_key`。

### Web 与回放
- 标准库 HTTP 服务，仪表盘 + 设置卡片；
- `.dat` / `.gz` 回放与整段分析报告；
- 回放解析器修复 O(n²) 缓冲区切片问题：4.7MB / 9 万块文件约 0.35 秒解析完；
- CORS / OPTIONS 支持，跨端口前端可调用 API；
- 回放/实时共用解析器。

### 测试
- 26 项 unittest：
  - 判定器 / 基线；
  - WiZ IP 校验、降级、开关与亮度；
  - presence → 开灯 / 延时关灯 / 取消 / 重试；
  - 回放解析分包与大数据性能。

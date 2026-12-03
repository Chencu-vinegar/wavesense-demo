# WaveSense Demo (V1)

毫米波雷达人体存在检测 + WiZ 灯泡局域网直连的 **Demo 项目**。

> 版本：**V1.9**（2026-12-03）  
> 定位：课程/演示 Demo，不是生产系统。  
> 硬件：矽典微 DEV202H（ICL1122）雷达 + 飞利浦 WiZ 灯泡（同一 2.4GHz WiFi）。

## 功能

- 毫米波雷达串口实时读取，规则判定“有人 / 无人”；
- 实时串口自动识别 **ICLH 52B** 与 **裸 MCU 40B** 两种格式；
- 有人立即开灯，无人延时关灯；人回来可取消关灯；
- 进入/保持同时看动作区门限，空房距离门毛刺不会一直把状态锁在“有人”；
- WiZ 灯泡 **pywizlight UDP 直连**，不经过云 / Home Assistant；
- 主页只有**有人/无人 + 灯状态**两张大卡片，可直接点“启动实时”进入实时模式；动作分级用大号彩色标签显示；主页不再显示自动开关；距离/动作/曲线/事件在独立“数据”页；串口、灯泡、阈值、回放都在设置页；
- 灯泡卡片有开/关双状态 logo：OFF 冷灰无光，ON 暖黄发光并带光线/ON 标签；
- 设置页可调亮度（10–100%）和颜色（色温 2200–6500K / RGB 彩色），立即生效并持久化；
- 支持 `.dat` / `.gz` 文件回放和整段分析；
- 支持串口断开/灯泡离线时不阻塞采集和网页；
- 全本地运行，数据不出局域网。

## 目录

```text
wavesense-demo/
├─ src/
│  ├─ main.py                 # 入口：实时 / 回放 / 模拟 + Web
│  ├─ config.py               # config.yaml 读取
│  ├─ wiz_controller.py       # pywizlight 低层封装（IP 校验 / 超时 / 错误）
│  ├─ wiz_link.py             # presence → 开灯 / 延时关灯 / 取消 / 重试
│  ├─ detector/               # 存在判定与动作分级
│  ├─ data_source/            # 串口、文件回放、模拟、帧解析
│  └─ web/                    # 标准库 HTTP 服务 + 静态页面
├─ config/config.yaml         # 判定阈值、WiZ、MQTT 配置
├─ deploy/                    # 可选：Mosquitto / Home Assistant 旧路线
├─ docs/                      # WiZ 模块说明、回放 0 帧修复记录
├─ tests/                     # unittest（32 项）
├─ tools/                     # 标定 / 诊断 / 回归脚本
├─ requirements.txt
├─ CHANGELOG.md
└─ README.md
```

## 快速开始

要求 Python 3.10+。

```powershell
python -m pip install -r requirements.txt

# 启动网页（默认 http://localhost:8080）
python -m src.main --web
```

无雷达硬件时：

```powershell
python -m src.main --source simulated --web
```

有雷达串口时：

```powershell
python -m src.main --source serial --port COM5 --baud 921600 --web
```

默认 `config/config.yaml` 已按本机桌面前位置做过一趟 Demo 标定
（`active_threshold: 3.5e8`、`far_gate_ratio: 0.02`）。换房间/挪动雷达后，
请在网页点“学习空房基线”，并按实测重新调整这些阈值。

也可以在 Windows 下双击 `启动网页.bat`（仓库中保留同名启动脚本，工作目录为项目根目录）。

## WiZ 灯泡配置

1. 灯泡和电脑连接**同一个 2.4GHz WiFi**（WiZ 通常不支持 5GHz）；
2. 在路由器里给灯泡绑定固定 IP；
3. 打开网页“灯控联动”卡片，填入灯泡 IP（默认 UDP 端口 `38899`）；
4. 点“读取灯泡状态”确认连通；
5. 设置“无人后延时关灯（秒）”：`0` = 立即关，演示建议 `2~10`，日常可 `300`；
6. 雷达判有人自动开灯，判无人延时关灯。

如果灯泡返回 `-32602`：先在 WiZ App「设置 → 安全」允许本地控制；仍不行再从 WiZ App 导出的家庭 JSON 里取 `udp_signing_key`，填到 `config/config.yaml` 的 `wiz.signing_key`。

## 回放

网页“数据导入”支持 `.dat` / `.gz`：

- 52 字节 ICLH 数据帧，ch0/ch1 配对；
- 4.7MB / 9 万块的文件约 0.35 秒解析完；
- 按 480fps 播放，4.5 万帧约 94 秒；
- 回放结束显示总帧数、时长、有人占比、进出次数。

> 如果帧数正常但“有人占比”为 0，属于判定阈值/空房基线问题，不是解析问题；先在网页“学习空房基线”，再按现场调 `config/config.yaml` 的 `detector` 参数。

## 测试

```powershell
python -B -m unittest discover -s tests -v
```

当前 **32 项**全部通过，覆盖：

- 判定器 / 基线；
- 动作区门限：空房距离门毛刺不进入，动作区低于门限后按 `leave_gap` 离开；
- WiZ IP 校验、离线降级、开关与亮度；
- presence → 开灯 / 延时关灯 / 取消 / 重试；
- ICLH 回放解析、分包与大数据性能；
- 裸 MCU 40B 实时串口解析、配对与 range/motion 分区；
- 灯泡亮度/色温/RGB 参数与持久化。

## 数据与隐私

仓库**不包含**：

- `samples/`、`dataset/`：雷达录制样本；
- `web_data/`：上传文件、事件记录、灯泡 IP；
- `logs/`：本机运行日志；
- `_wiz_patch_backup_*`：本机备份。

这些目录已在 `.gitignore` 中排除。

## 已知限制

- DEV202H 帧格式来自设备实测/逆向，固件或接线变化可能需要重新核对；
- 判定阈值需要按现场空房重新标定；
- Web 服务默认监听 `0.0.0.0:8080`，没有登录认证，只建议在可信局域网使用；
- 单房间、单雷达、单灯泡；
- 仅用于课程/演示，未经许可请勿直接商用。

## 版本

- **V1.9**（2026-12-03）：主页删除“自动”开关，只保留开灯/关灯；自动控灯仍在设置页。
- **V1.8**（2026-12-03）：动作分级放大并移到有人/无人上方，灰/黄/橙三色，方便演示。
- **V1.7**（2026-12-03）：主页新增“启动实时”按钮和实时状态条（动作分级 + fps）。
- **V1.6**（2026-12-03）：主页精简为仅有人/无人 + 灯状态，距离/曲线/事件移到 `/data`。
- **V1.5**（2026-12-03）：新增灯泡亮度/色温/RGB 控制，设置页即时应用并持久化。
- **V1.4**（2026-12-03）：灯泡开/关双状态 logo（OFF 冷灰 / ON 暖黄发光），新增站点 favicon。
- **V1.3**（2026-12-03）：主页一屏仪表盘，串口/灯泡/阈值/回放移到独立设置页；拆分静态 CSS/JS。
- **V1.2**（2026-12-03）：新增 `motion_gate` 动作区门限，空房数据误报从 99.9%/17.8% 降到 0%；31 项测试。
- **V1.1**（2026-12-03）：实时串口支持裸 MCU 40B 帧；修复实时模式 0 帧；29 项测试。
- **V1**（2026-12-03）：首个 Demo 版本，包含雷达判定、WiZ 直连灯控、Web 设置页、回放解析性能修复。

GitHub: <https://github.com/Chencu-vinegar/wavesense-demo>

# WiZ 灯控模块（2026-11-24 接入）

## 1. 位置

```text
src/
├─ wiz_controller.py   低层：pywizlight 开/关/探测，IP 校验、超时、错误信息
├─ wiz_link.py         新模块：presence → 开灯 / 延时关灯 / 取消 / 离线重试
└─ web/
   ├─ engine.py        MonitorEngine 每帧调用 wiz.update_presence(d.presence)
   └─ server.py        /api/light、/api/light/ip、/api/light/test、/api/light/config
```

预留接入点就是 `MonitorEngine.__init__(wiz=..., wiz_path=..., wiz_enabled=...)`
和 `MonitorEngine.run()` 里的：

```python
if self.wiz is not None:
    self.wiz.update_presence(d.presence)
```

## 2. 行为

| 输入 | 动作 |
|---|---|
| presence 从 0/未知 → 1 | 立即发开灯命令 |
| presence 从 1 → 0 | 等 `light_off_delay_sec` 秒后发关灯命令 |
| 延时期间 presence 又变 1 | 取消关灯 |
| 灯泡离线/超时 | 保留目标，6 秒后重试；不阻塞雷达帧循环 |
| 网页手动测试 | 暂停当前自动待办，执行 on/off/probe |

`wiz-link` 是独立线程；`WizLightController` 的 `asyncio.run` 即使卡 6 秒，
也不会影响 480fps 的 `MonitorEngine` 和网页轮询。

## 3. 网页设置

“灯控联动”卡片：

- 灯泡 IP + 保存 IP；
- 自动控灯开关；
- 无人后延时关灯（秒，0 = 立即关）；
- 测试开灯 / 测试关灯 / 读取灯泡状态。

持久化到 `web_data/wiz.json`：

```json
{
  "ip": "192.168.0.101",
  "signing_key": "",
  "enabled": true,
  "off_delay_sec": 300,
  "brightness": 200,
  "warm_white": 255
}
```

`config/config.yaml` 的 `wiz` 段是首次启动默认值；`wiz.json` 存在时覆盖它。
`light_off_delay_sec` 是默认关灯延时，网页保存后以 `wiz.json` 为准。

## 4. 测试

```powershell
python -B -m unittest discover -s tests -v
```

新增 `tests/test_wiz_link.py`（5 项）和 `tests/fake_wiz_bulb.py`，用本地
UDP 假灯泡验证开灯、延时关灯、取消、禁用、探测；不依赖真实灯泡/网络。

## 5. “保存失败：TypeError: Failed to fetch” 排查

这是浏览器层面的请求失败，不是 IP 格式错误。依次检查：

1. **Python 窗口是否还在运行**；是不是已经关掉/崩溃了。
2. **页面地址必须是程序打印的 `http://localhost:8080/`**，不能直接双击
   `src/web/static/index.html`（`file://` 下相对路径 `/api/...` 不可用）。
3. 修改过代码后必须**重启程序**，再按 `Ctrl+F5` 强制刷新；旧进程没有
   `/api/light/config` 和 CORS 处理。
4. 如果前端是另一个端口/另一台机器的页面，确认已重启到包含 CORS 的新版
   （`OPTIONS /api/light/config` 应返回 204），并让前端请求
   `http://电脑IP:8080/api/light/config`。
5. 仍失败时看浏览器 F12 → Network 里该请求的状态；以及 Python 窗口的
   traceback。现在服务端会把未捕获异常转成 JSON 500，不再直接断连接。
6. 快速确认后端版本：浏览器打开
   `http://localhost:8080/api/health`，应返回
   `{"ok": true, "wiz_link": true, "cors": true}`。

## 6. 现场注意

- 灯泡和电脑必须在同一 2.4GHz WiFi / 同一网段；
- 路由器关闭 AP 隔离；Windows 防火墙放行 UDP 38899；
- 新固件返回 `-32602` 时，先在 WiZ App 允许本地控制，仍不行再填
  `wiz.signing_key`（从 WiZ App 导出的家庭 JSON 里取 `udp_signing_key`）；
- 建议在路由器里给灯泡绑定固定 IP，避免重启后 IP 变化；
- 一个 COM 口只能被一个程序打开，运行网页程序时不要再开别的串口工具。

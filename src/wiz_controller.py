"""WiZ 灯泡本地直连控制器（pywizlight，UDP 局域网，不走云 / Home Assistant）。

这是低层控制器：只负责“发一条开/关/探测命令”，不关心 presence、延时和重试。
自动联动策略在 `src/wiz_link.py` 里，二者通过 `WizLightLink` 组合。

设计要点：
  * pywizlight 是 asyncio 库；网页线程/引擎线程都是同步代码，这里每次命令
    单独 asyncio.run 一个事件循环，命令加锁，避免并发 UDP 请求互相干扰；
  * 每次命令结束都关闭 bulb 的 UDP transport，避免长时间运行泄漏；
  * 未安装库 / 未配置 IP / 网络不通时返回 (ok, msg) 并记录 last_result，
    不抛异常打断主流程；
  * `updateState()` 返回的是 state 列表，必须取 `bulb.state[0]` 再读，
    直接对列表 getattr 会永远得到 None（旧实现的“读取状态”bug）。
"""
import asyncio
import re
import threading
from datetime import datetime

try:
    from pywizlight import wizlight, PilotBuilder
except ImportError:  # 未安装依赖时降级，主流程不受影响
    wizlight = None
    PilotBuilder = None

IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
DEFAULT_TIMEOUT = 6.0


def normalize_ip(ip):
    """规整并校验 IPv4 字符串；非法返回 None。"""
    if not ip:
        return None
    ip = str(ip).strip()
    if not IP_RE.match(ip):
        return None
    parts = ip.split(".")
    if all(0 <= int(p) <= 255 for p in parts):
        return ip
    return None


class WizLightController:
    """单台 WiZ 灯泡的同步控制封装。"""

    def __init__(self, ip=None, brightness=200, warm_white=255,
                 signing_key=None, timeout=DEFAULT_TIMEOUT, port=38899,
                 color_mode="temp", colortemp=2700, rgb=None):
        self._lock = threading.Lock()
        self.ip = normalize_ip(ip)
        self.port = int(port or 38899)
        self.brightness = max(0, min(255, int(brightness if brightness is not None else 200)))
        self.warm_white = max(0, min(255, int(warm_white if warm_white is not None else 255)))
        self.color_mode = color_mode if color_mode in ("temp", "rgb") else "temp"
        self.colortemp = max(1000, min(10000, int(colortemp or 2700)))
        self.rgb = self._normalize_rgb(rgb)
        self.signing_key = (signing_key or "").strip() or None
        self.timeout = max(1.0, float(timeout or DEFAULT_TIMEOUT))
        self.last_result = None   # {"ok", "action", "msg", "time"}
        self.last_state = None    # 最近一次读到的灯泡开关态 True/False/None

    # ---------- 配置 ----------
    def is_configured(self):
        return self.ip is not None

    def set_ip(self, ip):
        """保存并校验 IP；返回是否合法。"""
        self.ip = normalize_ip(ip)
        if self.ip is None:
            self.last_state = None
        return self.ip is not None

    def set_signing_key(self, key):
        self.signing_key = (key or "").strip() or None

    def set_brightness(self, value):
        self.brightness = max(0, min(255, int(value)))
        return self.brightness

    def set_warm_white(self, value):
        self.warm_white = max(0, min(255, int(value)))
        return self.warm_white

    @staticmethod
    def _normalize_rgb(rgb):
        if rgb is None:
            return None
        try:
            r, g, b = [max(0, min(255, int(x))) for x in list(rgb)[:3]]
            return (r, g, b)
        except (TypeError, ValueError):
            return None

    def set_color(self, color_mode=None, colortemp=None, rgb=None):
        if color_mode in ("temp", "rgb"):
            self.color_mode = color_mode
        if colortemp is not None:
            self.colortemp = max(1000, min(10000, int(colortemp)))
        if rgb is not None:
            self.rgb = self._normalize_rgb(rgb)
        return self.color_mode, self.colortemp, self.rgb

    # ---------- 内部异步 ----------
    def _make_bulb(self):
        if self.signing_key:
            return wizlight(self.ip, port=self.port, signing_key=self.signing_key)
        return wizlight(self.ip, port=self.port)

    async def _close(self, bulb):
        try:
            await bulb.async_close()
        except Exception:
            pass

    async def _send(self, on):
        bulb = self._make_bulb()
        try:
            if on:
                if self.color_mode == "rgb" and self.rgb is not None:
                    builder = PilotBuilder(brightness=self.brightness, rgb=self.rgb)
                elif self.colortemp:
                    builder = PilotBuilder(brightness=self.brightness,
                                           colortemp=self.colortemp)
                else:
                    builder = PilotBuilder(brightness=self.brightness,
                                           warm_white=self.warm_white)
                await asyncio.wait_for(bulb.turn_on(builder), self.timeout)
            else:
                await asyncio.wait_for(bulb.turn_off(), self.timeout)
        finally:
            await self._close(bulb)

    async def _probe(self):
        bulb = self._make_bulb()
        try:
            await asyncio.wait_for(bulb.updateState(), self.timeout)
            state = bulb.state[0] if bulb.state else None
            if state is None:
                return None
            return {
                "on": state.get_state(),
                "brightness": state.get_brightness(),
                "colortemp": state.get_colortemp(),
            }
        finally:
            await self._close(bulb)

    # ---------- 对外同步命令 ----------
    def turn_on(self):
        return self._command(True)

    def turn_off(self):
        return self._command(False)

    def _command(self, on):
        action = "开灯" if on else "关灯"
        if wizlight is None:
            return self._record(False, action, "未安装 pywizlight 库（pip install pywizlight）")
        if not self.is_configured():
            return self._record(False, action, "未配置灯泡 IP")
        with self._lock:
            try:
                asyncio.run(self._send(on))
                self.last_state = bool(on)
                return self._record(True, action, "指令已发送")
            except Exception as exc:  # 网络不通 / 超时 / 灯泡拒绝
                return self._record(False, action, self._fmt_err(exc))

    def test_connection(self):
        """读取灯泡当前状态，验证连通性；不改变开关。"""
        if wizlight is None:
            return self._record(False, "测试", "未安装 pywizlight 库")
        if not self.is_configured():
            return self._record(False, "测试", "未配置灯泡 IP")
        with self._lock:
            try:
                state = asyncio.run(self._probe())
                if state is None or state.get("on") is None:
                    self.last_state = None
                    return self._record(False, "测试", "已收到响应，但没有解析到开关状态")
                self.last_state = bool(state.get("on"))
                msg = f"已连上灯泡，当前{'开' if self.last_state else '关'}"
                if state.get("brightness") is not None:
                    pct = round(state["brightness"] * 100 / 255)
                    msg += f"，亮度约 {pct}%"
                if state.get("colortemp") is not None:
                    msg += f"，色温 {state['colortemp']}K"
                return self._record(True, "测试", msg)
            except Exception as exc:
                return self._record(False, "测试", self._fmt_err(exc))

    # ---------- 状态 ----------
    def _record(self, ok, action, msg):
        self.last_result = {
            "ok": ok,
            "action": action,
            "msg": msg,
            "time": datetime.now().strftime("%H:%M:%S"),
        }
        return ok, msg

    @staticmethod
    def _fmt_err(exc):
        text = str(exc).strip()
        text = text[:240] if text else type(exc).__name__
        if "-32602" in text:
            return ("灯泡拒绝参数（-32602）：先在 WiZ App「设置 → 安全」允许本地控制；"
                    "仍不行则从 App 导出家庭 JSON，把 udp_signing_key 填到 wiz.signing_key。")
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or "Timeout" in text:
            return ("灯泡无响应：请确认电脑和灯泡在同一个 2.4GHz WiFi / 同一网段，"
                    "IP 正确、灯泡已上电，路由器没有开 AP 隔离。")
        if "1234" in text or "No route" in text or "unreachable" in text.lower():
            return ("网络不可达：电脑当前没有连到灯泡所在的 2.4GHz WiFi，"
                    "请先连接同一 WiFi 再测试。")
        return text

    def status_dict(self):
        return {
            "configured": self.is_configured(),
            "ip": self.ip or "",
            "port": self.port,
            "library_ready": wizlight is not None,
            "last_state": self.last_state,
            "last_result": self.last_result,
            "brightness": self.brightness,
            "warm_white": self.warm_white,
            "color_mode": self.color_mode,
            "colortemp": self.colortemp,
            "rgb": list(self.rgb) if self.rgb else None,
        }

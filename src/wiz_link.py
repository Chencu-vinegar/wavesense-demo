"""WiZ 自动联动模块（预留接入点）。

`MonitorEngine` 只做一件事：每帧把 `detector` 的 presence 交给
`WizLightLink.update_presence(presence)`。本模块负责：

    有人 -> 立即开灯
    无人 -> 等 light_off_delay_sec 秒后关灯；期间人回来则取消
    灯泡离线 -> 后台线程重试，不阻塞雷达帧循环

它把低层 `WizLightController`（同步、可能阻塞 6 秒）放进独立线程，
所以即使灯泡不在线，串口采集和网页刷新也不会被卡住。
"""
import threading
import time

from src.wiz_controller import WizLightController


class WizLightLink:
    RETRY_SEC = 6.0
    MANUAL_HOLD_SEC = 30.0

    def __init__(self, controller=None, off_delay_sec=300, enabled=True):
        self.controller = controller or WizLightController()
        self.enabled = bool(enabled)
        try:
            self.off_delay_sec = max(0.0, float(off_delay_sec))
        except (TypeError, ValueError):
            self.off_delay_sec = 300.0

        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._last_presence = None
        self._off_due = None
        self._desired = None
        self._manual_until = 0.0
        self._seq = 0
        self._next_attempt = 0.0
        self._reachable = None
        self._last_error = ""
        self._thread = threading.Thread(target=self._loop, name="wiz-link", daemon=True)
        self._thread.start()

    # ================= 配置 =================
    @property
    def ip(self):
        return self.controller.ip or ""

    @property
    def signing_key(self):
        return self.controller.signing_key or ""

    @property
    def brightness(self):
        return self.controller.brightness

    @property
    def warm_white(self):
        return self.controller.warm_white

    @property
    def colortemp(self):
        return self.controller.colortemp

    @property
    def rgb(self):
        return self.controller.rgb

    @property
    def color_mode(self):
        return self.controller.color_mode

    def is_configured(self):
        return self.controller.is_configured()

    @property
    def library_ready(self):
        return self.controller.status_dict().get("library_ready", False)

    def set_ip(self, ip):
        ok = self.controller.set_ip(ip)
        with self._lock:
            self._desired = None
            self._off_due = None
            self._seq += 1
            self._next_attempt = 0.0
            self._last_error = ""
            if ok:
                self.controller.last_state = None
                self.controller.last_result = None
        if ok:
            # 如果填 IP 时房间里已经有人，应立刻补发开灯，而不是等下一次 presence 变化
            self._recompute()
        self._wake.set()
        return ok

    def set_signing_key(self, key):
        self.controller.set_signing_key(key)

    def _refresh_style(self):
        """亮度/颜色变化后，如果灯当前是开的，立即重发一次 setPilot。"""
        with self._lock:
            if self.controller.last_state is True:
                self._desired = True
                self._seq += 1
                self._next_attempt = 0.0
        self._wake.set()

    def set_brightness(self, value):
        result = self.controller.set_brightness(value)
        self._refresh_style()
        return result

    def set_warm_white(self, value):
        result = self.controller.set_warm_white(value)
        self._refresh_style()
        return result

    def set_color(self, color_mode=None, colortemp=None, rgb=None):
        result = self.controller.set_color(color_mode=color_mode,
                                          colortemp=colortemp, rgb=rgb)
        self._refresh_style()
        return result

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        with self._lock:
            changed = enabled != self.enabled
            self.enabled = enabled
            if not enabled:
                self._desired = None
                self._off_due = None
                self._seq += 1
            self._next_attempt = 0.0
        if changed and enabled:
            self._recompute()
        self._wake.set()
        return self.enabled

    def set_off_delay(self, seconds):
        try:
            value = max(0.0, float(seconds))
        except (TypeError, ValueError):
            value = self.off_delay_sec
        with self._lock:
            self.off_delay_sec = value
            self._off_due = None
            self._next_attempt = 0.0
        self._recompute()
        self._wake.set()
        return value

    # ================= presence -> 灯 =================
    def update_presence(self, presence):
        """每帧调用；本方法只改内存状态，立即返回。

        注意：只有状态真的变化时才唤醒后台线程；否则 480fps 的帧循环会把
        wiz-link 线程变成忙等。
        """
        presence = bool(presence)
        now = time.monotonic()
        woke = False
        with self._lock:
            if not self.enabled:
                self._last_presence = presence
                return
            old = self._last_presence
            self._last_presence = presence
            if self._manual_until:
                if now < self._manual_until:
                    return
                # 手动测试保持结束：强制按当前 presence 重新下发一次
                self._manual_until = 0.0
                old = None

            if presence:
                self._off_due = None
                # 只在“从无人/未知变有人”或当前待办是关灯时发一次
                if old is not True or self._desired is False:
                    self._desired = True
                    self._seq += 1
                    woke = True
            else:
                if old is not False:
                    if self.off_delay_sec > 0:
                        self._off_due = now + self.off_delay_sec
                        woke = True
                    else:
                        self._off_due = None
                        self._desired = False
                        self._seq += 1
                        woke = True
        if woke:
            self._wake.set()

    def _recompute(self):
        """启用状态 / 延时修改后，按最后一次 presence 重新计算待办。"""
        with self._lock:
            if not self.enabled or self._last_presence is None:
                return
            if self._last_presence:
                self._off_due = None
                self._desired = True
                self._seq += 1
            elif self.off_delay_sec <= 0:
                self._off_due = None
                self._desired = False
                self._seq += 1
            else:
                self._off_due = time.monotonic() + self.off_delay_sec

    def reset(self, send_off=False):
        """切换数据源/停止时清掉状态，避免上一个任务的延时关灯误触发。"""
        with self._lock:
            self._last_presence = None
            self._desired = False if send_off else None
            self._off_due = None
            self._seq += 1
        self._wake.set()

    # ================= 后台执行 =================
    def _loop(self):
        while not self._stop.is_set():
            target = None
            seq = None
            with self._lock:
                now = time.monotonic()
                if (self._off_due is not None and now >= self._off_due
                        and self._last_presence is False):
                    self._off_due = None
                    self._desired = False
                    self._seq += 1

                if self._desired is not None and now >= self._next_attempt:
                    target = bool(self._desired)
                    seq = self._seq

            if target is not None:
                if target:
                    ok, msg = self.controller.turn_on()
                else:
                    ok, msg = self.controller.turn_off()
                with self._lock:
                    if seq == self._seq:
                        self._desired = None
                    self._reachable = bool(ok)
                    if ok:
                        self._last_error = ""
                        self._next_attempt = 0.0
                        self.controller.last_state = target
                    else:
                        self._last_error = msg
                        # 保持 desired，过一会儿再试；期间 presence 翻转则立即处理新目标
                        self._next_attempt = 0.0 if seq != self._seq else time.monotonic() + self.RETRY_SEC

            self._wake.wait(timeout=0.2)
            self._wake.clear()

    # ================= 网页/测试接口 =================
    def test(self, action):
        """action=on/off/probe。开/关测试会暂停自动逻辑 30 秒；probe 不影响自动。"""
        if action in ("on", "off"):
            with self._lock:
                self._desired = None
                self._off_due = None
                self._seq += 1
                self._next_attempt = 0.0
                # 测试按钮执行后先让自动逻辑停 30 秒，避免刚关灯又被下一帧打开
                self._manual_until = time.monotonic() + self.MANUAL_HOLD_SEC

        if action == "on":
            ok, msg = self.controller.turn_on()
        elif action == "off":
            ok, msg = self.controller.turn_off()
        else:
            ok, msg = self.controller.test_connection()

        with self._lock:
            self._reachable = bool(ok)
            self._last_error = "" if ok else msg
        return ok, msg

    def status_dict(self):
        base = self.controller.status_dict()
        with self._lock:
            now = time.monotonic()
            off_in = None
            if self._off_due is not None:
                off_in = max(0.0, round(self._off_due - now, 1))
            manual_in = None
            if self._manual_until > now:
                manual_in = max(0.0, round(self._manual_until - now, 1))
            base.update({
                "enabled": self.enabled,
                "auto": bool(self.enabled and self.controller.is_configured()),
                "off_delay_sec": self.off_delay_sec,
                "last_presence": self._last_presence,
                "desired": self._desired,
                "off_in": off_in,
                "manual_in": manual_in,
                "reachable": self._reachable,
                "last_error": self._last_error,
            })
        return base

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)

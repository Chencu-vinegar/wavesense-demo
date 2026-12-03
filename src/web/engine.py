"""后台采集引擎：在独立线程跑数据源 + 判定器，维护网页所需的全部状态。

支持运行时切换数据源（实时串口 / 文件回放），线程安全。
事件：presence 翻转（进入/离开）和动作分级变化，带本地时间戳，
并持久化到 JSON 文件（重启不丢，可在页面清空）。
回放结束后生成整段分析 analysis（帧数、时长、有人占比、动作分布、进出次数）。
"""
import json
import os
import threading
import time
from collections import deque
from datetime import datetime

from src.detector import Detector

SERIES_LEN = 2400          # 最近约 5s 的曲线点（480fps）
EVENTS_LIMIT = 5000        # 事件最多保留条数
FPS = 480                  # 逻辑帧率，用于把帧数换算成时长


class MonitorEngine:
    def __init__(self, source, cfg, history_path, pace=False, mode="live",
                 source_name="", baseline_path=None, wiz=None, wiz_path=None,
                 wiz_enabled=True):
        self.cfg = cfg
        self.history_path = history_path
        self.baseline_path = baseline_path
        self.wiz = wiz
        self.wiz_path = wiz_path
        self.wiz_enabled = wiz_enabled
        self.frame_interval = 1.0 / FPS

        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()

        self.source = source
        self.pace = pace
        self.mode = mode                 # "live" 实时 / "replay" 回放
        self.source_name = source_name

        self.detector = Detector(cfg)
        # 载入已保存的空房基线（若有）
        if baseline_path and os.path.exists(baseline_path):
            try:
                with open(baseline_path, "r", encoding="utf-8") as f:
                    self.detector.load_baseline(json.load(f))
            except (ValueError, OSError):
                pass
        self._baseline_saved = self.detector.baseline_range is not None

        # 载入已保存的灯泡配置（IP / 签名密钥 / 自动控灯 / 关灯延时 / 亮度）
        if self.wiz is not None and wiz_path and os.path.exists(wiz_path):
            try:
                with open(wiz_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if saved.get("ip"):
                    self.wiz.set_ip(saved["ip"])
                if saved.get("signing_key"):
                    self.wiz.set_signing_key(saved["signing_key"])
                if saved.get("brightness") is not None:
                    self.wiz.set_brightness(saved["brightness"])
                if saved.get("warm_white") is not None:
                    self.wiz.set_warm_white(saved["warm_white"])
                if any(k in saved for k in ("color_mode", "colortemp", "rgb")):
                    self.wiz.set_color(
                        color_mode=saved.get("color_mode"),
                        colortemp=saved.get("colortemp"),
                        rgb=saved.get("rgb"),
                    )
                if saved.get("off_delay_sec") is not None:
                    self.wiz.set_off_delay(saved["off_delay_sec"])
                if saved.get("enabled") is not None:
                    self.wiz.set_enabled(bool(saved["enabled"]))
            except (ValueError, OSError, TypeError):
                pass

        self.latest = None
        self.series = deque(maxlen=SERIES_LEN)
        self.events = self._load_history()
        self.frame_count = 0
        self.started_at = time.time()
        self.finished = False
        self.analysis = None

        self._prev_presence = None
        self._prev_level = None

        # 整段统计
        self._n_present = 0
        self._levels = [0, 0, 0]
        self._n_enter = 0
        self._n_leave = 0
        self._wall_start = ""

    # ---------- 持久化 ----------
    def _load_history(self):
        if self.history_path and os.path.exists(self.history_path):
            try:
                with open(self.history_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data[-EVENTS_LIMIT:]
            except (ValueError, OSError):
                pass
        return []

    def _save_history(self):
        if not self.history_path:
            return
        tmp = self.history_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.events, f, ensure_ascii=False)
            os.replace(tmp, self.history_path)
        except OSError:
            pass

    # ---------- 生命周期 ----------
    def start(self):
        self._thread = threading.Thread(target=self.run, name="monitor", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self.wiz is not None and hasattr(self.wiz, "reset"):
            self.wiz.reset()

    def close(self):
        """停止采集并关闭灯控后台线程（程序退出时调用）。"""
        self.stop()
        if self.wiz is not None and hasattr(self.wiz, "close"):
            self.wiz.close()

    def switch_source(self, source, pace, mode, source_name):
        """停止当前任务，重置状态，用新数据源重新启动。"""
        if self._thread is not None and self._thread.is_alive():
            self._stop.set()
            self._thread.join(timeout=3.0)

        with self._lock:
            self.source = source
            self.pace = pace
            self.mode = mode
            self.source_name = source_name
            self.detector = Detector(self.cfg)
            if self.baseline_path and os.path.exists(self.baseline_path):
                try:
                    with open(self.baseline_path, "r", encoding="utf-8") as f:
                        self.detector.load_baseline(json.load(f))
                except (ValueError, OSError):
                    pass
            self.latest = None
            self.series = deque(maxlen=SERIES_LEN)
            self.frame_count = 0
            self.finished = False
            self.analysis = None
            self._prev_presence = None
            self._prev_level = None
            self._n_present = 0
            self._levels = [0, 0, 0]
            self._n_enter = 0
            self._n_leave = 0
            self._wall_start = ""

        if self.wiz is not None and hasattr(self.wiz, "reset"):
            self.wiz.reset()

        self._stop = threading.Event()
        self.start()

    def run(self):
        self.started_at = time.time()
        self._wall_start = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for frame in self.source:
            if self._stop.is_set():
                break
            d = self.detector.update(frame)
            now = time.time()
            new_events = []

            with self._lock:
                self.latest = d.as_dict()
                self.latest["wall_clock"] = datetime.now().strftime("%H:%M:%S")
                self.series.append({
                    "t": now,
                    "range": d.short_range_energy,
                    "motion": d.short_motion_energy,
                    "presence": 1 if d.presence else 0,
                    "level": d.motion_level,
                })
                self.frame_count += 1
                if d.as_dict().get("baseline_ready") and not self._baseline_saved:
                    self._baseline_saved = True
                    self._save_baseline()
                if d.presence:
                    self._n_present += 1
                    self._levels[d.motion_level] += 1

                if self._prev_presence is not None and d.presence != self._prev_presence:
                    if d.presence:
                        self._n_enter += 1
                    else:
                        self._n_leave += 1
                    new_events.append(self._event(
                        "进入" if d.presence else "离开", frame.index, d))
                if d.presence and self._prev_level is not None and d.motion_level != self._prev_level:
                    new_events.append(self._event(
                        "动作·" + d.motion_label, frame.index, d))
                self._prev_presence = d.presence
                self._prev_level = d.motion_level

                if new_events:
                    self.events.extend(new_events)
                    self.events = self.events[-EVENTS_LIMIT:]

            if new_events:
                self._save_history()

            # 只把 presence 交给 WizLightLink（O(1)）；
            # 真正的开/关 UDP 命令在 wiz-link 后台线程执行，不阻塞雷达帧循环。
            if self.wiz is not None:
                self.wiz.update_presence(d.presence)

            if self.pace and self.frame_interval:
                time.sleep(self.frame_interval)

        with self._lock:
            self.finished = True
            self.analysis = self._build_analysis()
        self._save_history()

    def _build_analysis(self):
        n = self.frame_count
        if n == 0:
            return None
        present_ratio = self._n_present / n * 100
        tot_levels = sum(self._levels) or 1
        return {
            "source_name": self.source_name,
            "total_frames": n,
            "duration_sec": round(n / FPS, 1),
            "present_ratio": round(present_ratio, 1),
            "level_dist": {
                "不动": round(self._levels[0] / tot_levels * 100, 1),
                "小动": round(self._levels[1] / tot_levels * 100, 1),
                "大动": round(self._levels[2] / tot_levels * 100, 1),
            },
            "enter_count": self._n_enter,
            "leave_count": self._n_leave,
            "final_presence": bool(self.detector.presence),
            "wall_start": self._wall_start,
            "wall_end": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def _event(self, kind, frame_index, d):
        return {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "ts": round(time.time(), 3),
            "kind": kind,
            "frame": frame_index,
            "presence": 1 if d.presence else 0,
            "level": d.motion_level,
            "label": d.motion_label,
        }

    # ---------- 给 HTTP 的读取接口 ----------
    def detector_status(self):
        """当前生效的判定参数，供设置页只读展示。"""
        d = self.cfg.get("detector", {}) or {}
        return {
            "active_threshold": float(d.get("active_threshold", 0)),
            "far_gate_ratio": float(d.get("far_gate_ratio", 0)),
            "motion_gate": float(d.get("motion_gate", 0)),
            "enter_frames": int(d.get("enter_frames", 0)),
            "leave_gap_frames": int(d.get("leave_gap_frames", 0)),
            "baseline_ready": self.detector.baseline_range is not None,
            "baseline_range": self.detector.baseline_range,
        }

    def snapshot(self):
        with self._lock:
            uptime = time.time() - self.started_at
            return {
                "mode": self.mode,
                "source_name": self.source_name,
                "latest": self.latest,
                "series": list(self.series),
                "frame_count": self.frame_count,
                "uptime": round(uptime, 1),
                "finished": self.finished,
                "event_count": len(self.events),
                "analysis": self.analysis,
                "light": self.light_status(),
                "detector": self.detector_status(),
            }

    def get_events(self):
        with self._lock:
            return list(self.events)

    def clear_events(self):
        with self._lock:
            self.events = []
        self._save_history()
        return True

    # ---------- WiZ 灯控 ----------
    def light_status(self):
        if self.wiz is None:
            return {"configured": False, "ip": "", "library_ready": False,
                    "last_state": None, "last_result": None,
                    "enabled": False, "off_delay_sec": 0,
                    "off_in": None, "last_presence": None,
                    "reachable": None, "last_error": ""}
        return self.wiz.status_dict()

    def set_light_ip(self, ip):
        """保存灯泡 IP 并持久化；返回 (ok, 说明)。"""
        if self.wiz is None:
            return False, "控灯模块未初始化"
        ok = self.wiz.set_ip(ip)
        if ok:
            self._save_wiz()
            return True, self.wiz.ip
        return False, "IP 格式不合法（应为如 192.168.0.101）"

    def set_light_config(self, payload):
        """网页保存自动控灯开关 / 无人关灯延时 / 亮度等。"""
        if self.wiz is None:
            return False, "控灯模块未初始化"
        try:
            if "enabled" in payload:
                self.wiz.set_enabled(bool(payload["enabled"]))
            if "off_delay_sec" in payload:
                self.wiz.set_off_delay(float(payload["off_delay_sec"]))
            if "brightness" in payload:
                self.wiz.set_brightness(int(payload["brightness"]))
            if "warm_white" in payload:
                self.wiz.set_warm_white(int(payload["warm_white"]))
            if any(k in payload for k in ("color_mode", "colortemp", "rgb")):
                self.wiz.set_color(
                    color_mode=payload.get("color_mode"),
                    colortemp=payload.get("colortemp"),
                    rgb=payload.get("rgb"),
                )
        except (TypeError, ValueError) as exc:
            return False, "灯控参数不合法：%s" % exc
        self._save_wiz()
        return True, "灯控设置已保存"

    def test_light(self, action):
        """网页手动测试：action=on/off/probe。"""
        if self.wiz is None:
            return False, "控灯模块未初始化"
        return self.wiz.test(action)

    def _save_wiz(self):
        if not self.wiz_path:
            return
        tmp = self.wiz_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({
                    "ip": getattr(self.wiz, "ip", "") or "",
                    "signing_key": getattr(self.wiz, "signing_key", "") or "",
                    "enabled": bool(getattr(self.wiz, "enabled", True)),
                    "off_delay_sec": float(getattr(self.wiz, "off_delay_sec", 300)),
                    "brightness": int(getattr(self.wiz, "brightness", 200)),
                    "warm_white": int(getattr(self.wiz, "warm_white", 255)),
                    "color_mode": getattr(self.wiz, "color_mode", "temp"),
                    "colortemp": int(getattr(self.wiz, "colortemp", 2700)),
                    "rgb": list(getattr(self.wiz, "rgb", None) or []),
                }, f, ensure_ascii=False)
            os.replace(tmp, self.wiz_path)
        except OSError:
            pass

    # ---------- 空房基线 ----------
    def learn_baseline(self):
        """触发重新学习空房基线（调用前请确保房间无人）。"""
        self.detector.start_baseline_learn()
        return True

    def _save_baseline(self):
        if not self.baseline_path:
            return
        tmp = self.baseline_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.detector.baseline_dict(), f, ensure_ascii=False)
            os.replace(tmp, self.baseline_path)
        except OSError:
            pass

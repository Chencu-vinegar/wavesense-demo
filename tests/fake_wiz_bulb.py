# -*- coding: utf-8 -*-
"""fake_wiz_bulb.py —— 本地假 WiZ 灯泡（UDP 38899），用于无灯泡时联调。

用法：
    python wiz_radar/tools/fake_wiz_bulb.py --port 38899

然后在设置页把灯泡 IP 填 127.0.0.1、端口 38899，即可测试开/关、自动联动。
"""

from __future__ import annotations

import argparse
import json
import socketserver
import sys
import threading


class FakeBulb:
    def __init__(self):
        self.state = False
        self.dimming = 100
        self.temp = 4000
        self.lock = threading.Lock()

    def get_pilot(self):
        with self.lock:
            return {
                "state": self.state,
                "dimming": self.dimming,
                "temp": self.temp,
                "r": 255 if self.state else 0,
                "g": 255 if self.state else 0,
                "b": 255 if self.state else 0,
                "c": 0,
                "w": 0,
                "sceneId": 0,
                "speed": 100,
                "ratio": 0,
            }

    def set_pilot(self, params):
        with self.lock:
            if "state" in params:
                self.state = bool(params["state"])
            if "dimming" in params:
                self.dimming = int(params["dimming"])
            if "temp" in params:
                self.temp = int(params["temp"])
        print(
            f"[fake-wiz] setPilot -> state={'on' if self.state else 'off'} "
            f"dimming={self.dimming} temp={self.temp}",
            flush=True,
        )


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        try:
            msg = json.loads(data.decode("utf-8"))
        except Exception:
            return
        method = msg.get("method", "")
        params = msg.get("params", {}) or {}
        bulb: FakeBulb = self.server.bulb

        if method == "getPilot":
            result = bulb.get_pilot()
        elif method == "setPilot":
            bulb.set_pilot(params)
            result = {"success": True}
        elif method == "getSystemConfig":
            result = {
                "mac": "aabbccddeeff",
                "moduleName": "ESP01_SHRGB_1.0",
                "fwVersion": "1.25.0",
                "typeId": 18,
                "drvConf": [2, 3],
            }
        elif method == "getModelConfig":
            # extRange/cctRange 让 pywizlight 能识别色温范围
            result = {"nowc": 3, "wcr": 2, "minDimLevel": 10,
                      "extRange": [2200, 2700, 6500, 6500]}
        elif method == "getUserConfig":
            result = {"whiteRange": [2200, 6500], "extWhiteRange": [2200, 6500]}
        elif method == "getPower":
            result = {"power": 800}
        else:
            result = {}
        response = json.dumps({"method": method, "result": result}).encode("utf-8")
        sock.sendto(response, self.client_address)


class FakeWizServer(socketserver.ThreadingUDPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address=("127.0.0.1", 38899)):
        self.bulb = FakeBulb()
        super().__init__(address, Handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="本地假 WiZ 灯泡（UDP）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=38899)
    args = parser.parse_args()
    server = FakeWizServer((args.host, args.port))
    print(f"[fake-wiz] 监听 udp://{args.host}:{args.port}，Ctrl+C 停止", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[fake-wiz] 停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

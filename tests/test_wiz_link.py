"""WizLightLink 自动联动测试：用本地假灯泡验证开关、延时关灯、取消、禁用。"""
import threading
import time
import unittest

from src.wiz_controller import WizLightController
from src.wiz_link import WizLightLink
from tests.fake_wiz_bulb import FakeWizServer


class WizLinkTest(unittest.TestCase):
    def setUp(self):
        self.bulb = FakeWizServer(("127.0.0.1", 0))
        self.port = self.bulb.server_address[1]
        threading.Thread(target=self.bulb.serve_forever, daemon=True).start()
        self.controller = WizLightController(
            ip="127.0.0.1", port=self.port, brightness=200, warm_white=255
        )
        self.link = WizLightLink(self.controller, off_delay_sec=0.4, enabled=True)

    def tearDown(self):
        self.link.close()
        self.bulb.shutdown()
        self.bulb.server_close()

    def wait_until(self, predicate, timeout=4.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.link.status_dict()
            if predicate(last):
                return last
            time.sleep(0.05)
        self.fail(f"等待超时：{last}")

    def test_presence_on_then_delayed_off(self):
        self.link.update_presence(True)
        self.wait_until(lambda s: s["last_state"] is True)
        self.assertTrue(self.link.status_dict()["reachable"])

        self.link.update_presence(False)
        self.wait_until(lambda s: s["off_in"] is not None)
        self.wait_until(lambda s: s["last_state"] is False, timeout=3.0)

    def test_presence_back_cancels_off(self):
        self.link.update_presence(True)
        self.wait_until(lambda s: s["last_state"] is True)
        self.link.update_presence(False)
        time.sleep(0.1)
        self.link.update_presence(True)
        time.sleep(0.7)
        self.assertIs(self.link.status_dict()["last_state"], True)

    def test_disabled_does_not_control(self):
        self.link.set_enabled(False)
        self.link.update_presence(True)
        time.sleep(0.4)
        self.assertIsNone(self.link.status_dict()["last_state"])

    def test_probe_reads_state(self):
        ok, msg = self.link.test("probe")
        self.assertTrue(ok, msg)
        self.assertIsNotNone(self.link.status_dict()["last_state"])

    def test_off_delay_zero_is_immediate(self):
        self.link.set_off_delay(0)
        self.link.update_presence(True)
        self.wait_until(lambda s: s["last_state"] is True)
        self.link.update_presence(False)
        self.wait_until(lambda s: s["last_state"] is False, timeout=2.0)


if __name__ == "__main__":
    unittest.main()

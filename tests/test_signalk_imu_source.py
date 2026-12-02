"""Exercise source notifications through poll without a server or physical IMU.

Run with: python3 -m unittest discover -s tests -p test_signalk_imu_source.py
The optional native line buffer is replaced only for imports; no buffer or
transport constructor may run in these tests.
"""
from collections import deque
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'pypilot')]
try:
    from pypilot.linebuffer import linebuffer
except ImportError:
    import pypilot.linebuffer
    linebuffer = ModuleType('pypilot.linebuffer.linebuffer')

    def no_transport(*args):
        raise AssertionError('test must not create a native transport')

    linebuffer.LineBuffer = no_transport
    sys.modules[linebuffer.__name__] = linebuffer
    pypilot.linebuffer.linebuffer = linebuffer

import signalk
import json


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.messages = deque()
        self.watches = {}
        self.sent = []
        bridge = self.bridge = signalk.signalk.__new__(signalk.signalk)
        bridge.process = False
        bridge.initialized = True
        bridge.zero_conf = SimpleNamespace(poll=lambda: False)
        bridge.client = SimpleNamespace(
            poll=lambda timeout: None,
            receive_single=lambda: self.messages.popleft() if self.messages else False,
            watch=lambda name, period: self.watches.update({name: period}),
        )
        bridge.signalk_host_port = 'unused:3000'
        bridge.signalk_ws_url = 'ws://unused'
        bridge.token = 'test-only'

        def no_data():
            raise BlockingIOError()

        bridge.ws = SimpleNamespace(recv=no_data, send=self.sent.append)
        bridge.period = SimpleNamespace(value=.5)
        bridge.last_period = .5
        bridge.last_values = {}
        bridge.last_sources = {}
        bridge.subscribed = dict.fromkeys(signalk.signalk_table, False)
        bridge.subscriptions = []
        bridge.signalk_values = {}
        bridge.signalk_last_msg_time = {}

    def notify(self, sensor, source):
        self.messages.append((sensor + '.source', source))
        self.bridge.poll()

    def test_default_local_imu_keeps_output_watches(self):
        self.notify('imu', 'local')
        self.assertFalse(self.bridge.subscribed['imu'])
        self.assertEqual(self.watches['imu.heading_lowpass'], .5)
        self.assertEqual(self.watches['imu.headingrate_lowpass'], .5)
        self.assertEqual(self.bridge.last_sources['imu'], 'local')
        self.assertEqual(self.sent, [])

    def test_signalk_imu_subscribes_to_inputs(self):
        self.notify('imu', 'signalk')
        self.assertTrue(self.bridge.subscribed['imu'])
        self.assertIs(self.watches['imu.heading_lowpass'], False)
        paths = {item['path'] for item in json.loads(self.sent[-1])['subscribe']}
        self.assertEqual(paths, {'navigation.headingMagnetic', 'navigation.attitude',
                                 'navigation.rateOfTurn'})

    def test_return_to_local_removes_remote_imu_subscription(self):
        self.notify('imu', 'signalk')
        self.notify('imu', 'local')
        self.assertFalse(self.bridge.subscribed['imu'])
        self.assertEqual(self.watches['imu.heading_lowpass'], .5)
        self.assertEqual(json.loads(self.sent[-1])['subscribe'], [])
        self.assertEqual(json.loads(self.sent[-2])['unsubscribe'], [{'path': '*'}])

    def test_other_sensor_priorities_unchanged(self):
        self.notify('wind', 'serial')
        self.assertFalse(self.bridge.subscribed['wind'])
        self.assertEqual(self.watches['wind.speed'], .5)
        self.notify('wind', 'none')
        self.assertTrue(self.bridge.subscribed['wind'])
        self.assertIs(self.watches['wind.speed'], False)


if __name__ == '__main__':
    unittest.main()

"""Serial settings registered by IMU.setup must survive the server file round-trip."""
import json
from types import SimpleNamespace

import pytest

import boatimu
import server


class SettingsClient:
    def __init__(self):
        self.values = {}
        self.cwatches = {}

    def watch(self, name):
        pass

    def register(self, value):
        self.values[value.name] = value
        return value

    def write(self, message, *args):
        # In-memory owner endpoint for settings restored by ServerValues.set.
        name, data = message.strip().split('=', 1)
        self.values[name].set(json.loads(data))


@pytest.fixture
def restart_imu(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'configfilepath', str(tmp_path) + '/')
    (tmp_path / server.configfilename).write_text('')
    # Run the real settings registration without opening a device, starting a
    # reader/process or using the user's RTIMULib configuration.
    monkeypatch.setattr(boatimu, 'RTIMU', SimpleNamespace(Settings=lambda name: SimpleNamespace()))
    monkeypatch.setattr(boatimu.IMU, 'init', lambda self: None)

    def restart():
        client = SettingsClient()
        imu = boatimu.IMU.__new__(boatimu.IMU)
        imu.client = client
        imu.setup()
        store = server.ServerValues(SimpleNamespace(sockets=[]))
        metadata = {name: value.info for name, value in client.values.items()}
        store.set('values=' + json.dumps(metadata) + '\n', client)
        return client, store

    return restart


@pytest.mark.parametrize('name,chosen', [
    ('imu.serial_baud', 230400),
    ('imu.serial_sample_rate', 50),
    ('imu.serial_port', '/dev/test-imu'),
])
def test_serial_setting_survives_restart(restart_imu, name, chosen):
    client, store = restart_imu()
    client.values[name].set(chosen)
    # Deliver the owner's values via the actual server registration/update
    # path, then exercise real persistence filtering and file serialization.
    for key, value in client.values.items():
        store.values[key].set(key + '=' + value.get_msg() + '\n', client)
    store.store()

    restored, _ = restart_imu()
    assert restored.values[name].value == chosen
    assert restored.values['imu.injection'].value is False


@pytest.mark.parametrize('name,default', [
    ('imu.serial_baud', 115200),
    ('imu.serial_sample_rate', 100),
])
def test_unsupported_serial_setting_keeps_default(restart_imu, name, default):
    client, store = restart_imu()
    client.values[name].set(12345)
    assert client.values[name].value == default
    for key, value in client.values.items():
        store.values[key].set(key + '=' + value.get_msg() + '\n', client)
    store.store()
    restored, _ = restart_imu()
    assert restored.values[name].value == default

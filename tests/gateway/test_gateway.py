"""Test the gateway, MQTT bridge, and simulator."""

import asyncio
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
import httpx
import pytest
import uvicorn
from gateway.app.main import app
from gateway.app.storage import now
from gateway.app.commands import expire
from gateway.app.alerts import Alerts
from tools.uno_simulator import Simulator

ROOT = Path(__file__).resolve().parents[2]


def sample(seq=1, uptime=100):
    """Generate a sensor sample."""
    return dict(
        proto_version=2,
        node_id='uno_sensor_01',
        sequence=seq,
        sample_uptime_ms=uptime,
        temperature=25,
        humidity=60,
        light_raw=100,
        pir=False,
        tinyml_prediction='IDLE',
        tinyml_confidence=.9,
        sampling_interval_ms=2000)


def state():
    """Handle a control-node state report."""
    return dict(
        node_id='uno_control_01',
        fw_version='1.0.0',
        mode='AUTO',
        light='OFF',
        fan='OFF',
        fan_on_c=30,
        fan_off_c=28,
        light_off_timeout_s=60,
        last_command_id=None,
        data_age_ms=0,
        sensor_stale=False,
        espnow_rx=1,
        espnow_lost=0,
        ip='127.0.0.1',
        rssi=-40,
        uptime_ms=100)


def create(client, typ='set_light_state', params=None):
    """Create."""
    return client.post(
        '/api/commands',
        json={
            'type': typ,
            'params': params or {
                'state': 'ON'},
            'source': 'gateway_ui'}).json()['command_id']


def test_telemetry_protocol_version(client):
    payload = sample()
    payload['proto_version'] = 1
    assert client.post('/api/telemetry', json=payload).status_code == 422
    assert client.post('/api/telemetry', json=sample()).status_code == 200
    stored = client.get('/api/telemetry').json()['items'][0]
    assert set(stored) == set(sample()) | {'gateway_received_at'}
    assert stored['proto_version'] == 2


def test_telemetry_existing_database_extra_columns(client):
    with app.state.db.connect() as con:
        con.execute('ALTER TABLE telemetry ADD COLUMN retired_diagnostic INTEGER')
    assert client.post('/api/telemetry', json=sample()).status_code == 200
    for result in (
        client.get('/api/telemetry').json()['items'][0],
        client.get('/api/devices/latest').json()['telemetry'],
    ):
        assert set(result) == set(sample()) | {'gateway_received_at'}
    with app.state.db.connect() as con:
        assert 'retired_diagnostic' in {
            row['name'] for row in con.execute('PRAGMA table_info(telemetry)')
        }


def test_telemetry_reboot(client):
    """Test telemetry reboot."""
    assert client.post('/api/telemetry', json=sample()).json() == {'ok': True}
    assert client.post('/api/telemetry', json=sample()).json()['duplicate']
    assert client.post(
        '/api/telemetry',
        json=sample(
            0,
            10)).json() == {
        'ok': True}
    assert len(client.get('/api/telemetry').json()['items']) == 2


def test_lifecycle_and_late_ack(client):
    """Test lifecycle and late ack."""
    cid = create(client)
    assert client.get('/api/commands/' + cid).json()['status'] == 'pending'
    assert client.post('/api/state', json=state()
                       ).json()['commands'][0]['command_id'] == cid
    assert client.get('/api/commands/' + cid).json()['status'] == 'delivered'
    ack = dict(
        command_id=cid,
        status='rejected',
        reason='MODE_AUTO',
        actual_state=state(),
        ack_at_uptime_ms=100)
    assert client.post('/api/ack', json=ack).status_code == 200
    assert client.post('/api/ack', json=ack).status_code == 200
    assert client.get('/api/commands/' + cid).json()['reason'] == 'MODE_AUTO'
    cid2 = create(client, 'set_mode', {'mode': 'MANUAL'})
    with app.state.db.connect() as c:
        c.execute(
            """UPDATE commands SET issued_at='2000-01-01T00:00:00.000Z'
            WHERE command_id=?""",
            (cid2,
             ))
    expire(app.state.db)
    assert client.get('/api/commands/' + cid2).json()['status'] == 'timeout'
    ack.update(command_id=cid2, status='applied', reason=None)
    client.post('/api/ack', json=ack)
    assert client.get('/api/commands/' + cid2).json()['status'] == 'applied'


def test_redelivery_validation(client):
    """Test redelivery validation."""
    cid = create(client)
    for _ in range(3):
        assert len(
            client.post(
                '/api/state',
                json=state()).json()['commands']) == 1
        assert client.post('/api/state', json=state()).json()['commands'] == []
        with app.state.db.connect() as c:
            c.execute(
                """UPDATE commands SET last_delivered_at='2000-01-01T00:00:00.000Z'
                WHERE command_id=?""",
                (cid,
                 ))
    assert client.post('/api/state', json=state()).json()['commands'] == []
    assert client.get('/api/commands/' + cid).json()['deliveries'] == 3
    assert client.post(
        '/api/commands',
        json={
            'type': 'set_temperature_threshold',
            'params': {
                'fan_on_c': 28,
                'fan_off_c': 30},
            'source': 'gateway_ui'}).status_code == 422


def test_rpc_forbidden(client):
    """Test rpc forbidden."""
    bridge = app.state.core
    responses = []
    bridge.response = lambda rpc_id, data: responses.append((rpc_id, data))
    bridge.handle_rpc('4', json.dumps(
        {'method': 'set_fan_state', 'params': {'state': 'ON'}}).encode())
    assert responses == [('4', {'error': 'FORBIDDEN'})]


def test_alert_hysteresis(tmp_path):
    """Test alert hysteresis."""
    from gateway.app.storage import Storage

    async def run():
        sent = []

        async def sender(message):
            sent.append(message)
            return [('fake', True)]
        alerts = Alerts(Storage(tmp_path / 'alerts.db'), sender)

        def trigger(temp):
            alerts.telemetry({'temperature': temp, 'gateway_received_at': now()})
        trigger(32)
        trigger(33)
        trigger(30)
        trigger(32)
        await asyncio.gather(*alerts.tasks)
        assert len(sent) == 1
        alerts.last_high -= 601
        trigger(32)
        await asyncio.gather(*alerts.tasks)
        assert len(sent) == 2
    asyncio.run(run())


def test_simulator_smoke(tmp_path, monkeypatch):
    """Test simulator smoke."""
    monkeypatch.setenv('SQLITE_PATH', str(tmp_path / 'live.db'))
    monkeypatch.setenv('COREIOT_HOST', '')
    monkeypatch.setenv('TB_LOCAL_HOST', '')
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
    thread = threading.Thread(
        target=server.run, kwargs={
            'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        url = f'http://127.0.0.1:{port}'
        response = httpx.post(
            url + '/api/commands',
            json={
                'type': 'set_mode',
                'params': {
                    'mode': 'MANUAL'},
                'source': 'gateway_ui'})
        cid = response.json()['command_id']
        Simulator(url).run(2.5)
        assert len(httpx.get(url + '/api/telemetry').json()['items']) >= 2
        assert httpx.get(
            url +
            '/api/commands/' +
            cid).json()['status'] == 'applied'
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.fixture
def mqtt_client(monkeypatch):
    """Replace paho with a client that records MQTT traffic."""
    from gateway.app import mqtt_bridge

    class FakeClient:
        def __init__(self, *args):
            self.messages = []
            self.subscriptions = []
            self.result_code = mqtt_bridge.mqtt.MQTT_ERR_SUCCESS

        def username_pw_set(self, user):
            self.username = user

        def reconnect_delay_set(self, **kwargs):
            self.backoff = kwargs

        def connect_async(self, host, port, keepalive):
            self.connection = (host, port, keepalive)

        def loop_start(self):
            pass

        def subscribe(self, topic):
            self.subscriptions.append(topic)

        def publish(self, topic, payload):
            if self.result_code == mqtt_bridge.mqtt.MQTT_ERR_SUCCESS:
                self.messages.append((topic, json.loads(payload)))
            return SimpleNamespace(rc=self.result_code)

        def disconnect(self):
            pass

        def loop_stop(self):
            pass

    monkeypatch.setattr(mqtt_bridge.mqtt, 'Client', FakeClient)
    return FakeClient


def test_mqtt_fake_client(client, mqtt_client):
    """Test mqtt fake client."""
    from gateway.app import mqtt_bridge

    bridge = mqtt_bridge.Bridge(
        app.state.db,
        app.state.loop,
        'broker',
        1883,
        'token',
        True)
    fake = bridge.client
    assert fake.username == 'token' and fake.backoff == {
        'min_delay': 1, 'max_delay': 60}
    bridge.attributes({'fw_version': '1.0.0'})
    bridge.on_connect(
        fake, None, None, SimpleNamespace(
            is_failure=False), None)
    assert fake.subscriptions == ['v1/devices/me/rpc/request/+']
    assert fake.messages[-1] == ('v1/devices/me/attributes',
                                 {'fw_version': '1.0.0'})
    bridge.publish('v1/devices/me/telemetry', {'temperature': 30})
    bridge.handle_rpc('42', json.dumps(
        {'method': 'set_mode', 'params': {'mode': 'MANUAL'}}))
    cid = next(iter(bridge.pending))
    ack = dict(
        command_id=cid,
        status='applied',
        reason=None,
        actual_state=state(),
        ack_at_uptime_ms=100)
    client.post('/api/ack', json=ack)
    bridge.check_results()
    topic, row = fake.messages[-1]
    assert topic == 'v1/devices/me/rpc/response/42' and row['status'] == 'applied'
    assert not bridge.pending
    bridge.on_disconnect(fake, None, None, None, None)
    assert not bridge.connected
    bridge.stop()


@pytest.mark.parametrize('host,port,expected', [
    ('broker', '1883', ('broker', 1883)),
    ('broker:1885', 1884, ('broker', 1884)),
    ('https://app.coreiot.io/', '1883', ('app.coreiot.io', 1883)),
    ('mqtt://broker:1885/path?q=1', '', ('broker', 1885)),
    ('broker:1885/path/', ' ', ('broker', 1885)),
    (' https://broker/path/ ', '', ('broker', 1883)),
    ('broker', None, ('broker', 1883)),
    ('mqtt://[::1]:1885/path', '', ('::1', 1885)),
])
def test_mqtt_host_normalization(mqtt_client, host, port, expected):
    """Normalize every supported endpoint before handing it to paho."""
    from gateway.app.mqtt_bridge import Bridge

    bridge = Bridge(None, None, host, port, 'token')
    assert bridge.client.connection == (*expected, 60)


@pytest.mark.parametrize('service,port_name,default_port', [
    ('COREIOT', 'COREIOT_MQTT_PORT', 1883),
    ('TB_LOCAL', 'TB_LOCAL_PORT', 1884),
])
def test_mqtt_factory_endpoints(
        mqtt_client, monkeypatch, service, port_name, default_port):
    """Both bridge factories use the shared endpoint rules."""
    from gateway.app.mqtt_bridge import core_bridge
    from gateway.app.tb_forwarder import local_bridge

    factory = core_bridge if service == 'COREIOT' else local_bridge
    token_name = 'COREIOT_DEVICE_TOKEN' if service == 'COREIOT' else 'TB_LOCAL_TOKEN'
    monkeypatch.setenv(service + '_HOST', 'https://broker:1999/path/')
    monkeypatch.setenv(token_name, 'test-token')
    monkeypatch.delenv(port_name, raising=False)
    assert factory(None, None).client.connection == ('broker', default_port, 60)
    monkeypatch.setenv(port_name, '')
    assert factory(None, None).client.connection == ('broker', 1999, 60)


def test_mqtt_timestamp_payloads(client, monkeypatch):
    """Keep receipt timestamps and timestamp state reports on both bridges."""
    messages = [[], []]
    for bridge, captured in zip((app.state.core, app.state.local), messages):
        monkeypatch.setattr(bridge, 'publish',
                            lambda topic, data, captured=captured:
                            captured.append((topic, data)))
    assert client.post('/api/telemetry', json=sample()).status_code == 200
    stored = client.get('/api/telemetry').json()['items'][0]
    expected_ts = int(datetime.fromisoformat(
        stored['gateway_received_at'].replace('Z', '+00:00')).timestamp() * 1000)
    before = int(time.time() * 1000)
    assert client.post('/api/state', json=state()).status_code == 200
    after = int(time.time() * 1000)
    for captured in messages:
        telemetry, reported_state, attributes = captured
        assert telemetry == ('v1/devices/me/telemetry',
                             {'ts': expected_ts, 'values': stored})
        assert reported_state[0] == 'v1/devices/me/telemetry'
        assert set(reported_state[1]) == {'ts', 'values'}
        assert before <= reported_state[1]['ts'] <= after
        assert reported_state[1]['values'] == state()
        assert attributes == ('v1/devices/me/attributes', {
            key: state()[key] for key in (
                'fw_version', 'ip', 'fan_on_c', 'fan_off_c',
                'light_off_timeout_s')})


def test_mqtt_timestamp_from_historical_sample(client, monkeypatch):
    """Use a sample's time even when publication happens much later."""
    from gateway.app.main import publish

    captured = []
    monkeypatch.setattr(app.state.core, 'publish',
                        lambda topic, data: captured.append(data))
    data = {'gateway_received_at': '2000-01-01T00:00:00.123Z', 'temperature': 25}
    publish(data)
    assert captured == [{'ts': 946684800123, 'values': data}]


def test_mqtt_offline_buffer(mqtt_client):
    """Drop oldest telemetry on overflow, then flush once in arrival order."""
    from gateway.app.mqtt_bridge import Bridge, TELEMETRY_QUEUE_LIMIT

    bridge = Bridge(None, None, 'broker', 1883, 'token')
    fake = bridge.client
    topic = 'v1/devices/me/telemetry'
    first = {'ts': 1, 'values': {'sequence': -1}}
    bridge.publish(topic, first)
    first['values']['sequence'] = 9999
    bridge.on_connect(fake, None, None, SimpleNamespace(is_failure=False), None)
    assert fake.messages == [(topic, {'ts': 1, 'values': {'sequence': -1}})]
    fake.messages.clear()
    bridge.on_disconnect(fake, None, None, None, None)
    for sequence in range(TELEMETRY_QUEUE_LIMIT + 3):
        bridge.publish(topic, {'ts': sequence, 'values': {'sequence': sequence}})
    bridge.response('offline', {'ok': True})
    bridge.attributes({'fw_version': 'old'})
    bridge.attributes({'fw_version': 'latest'})
    assert not fake.messages
    bridge.on_connect(fake, None, None, SimpleNamespace(is_failure=False), None)
    assert fake.messages[0] == ('v1/devices/me/attributes', {'fw_version': 'latest'})
    assert fake.messages[1:] == [
        (topic, {'ts': seq, 'values': {'sequence': seq}})
        for seq in range(3, TELEMETRY_QUEUE_LIMIT + 3)]
    bridge.publish(topic, {'ts': 9999, 'values': {'sequence': 9999}})
    assert fake.messages[-1] == (topic, {'ts': 9999, 'values': {'sequence': 9999}})
    fake.messages.clear()
    bridge.on_connect(fake, None, None, SimpleNamespace(is_failure=False), None)
    assert fake.messages == [('v1/devices/me/attributes', {'fw_version': 'latest'})]


def test_mqtt_buffer_retains_failed_publish(mqtt_client):
    """Retain telemetry when paho detects a disconnect before the callback."""
    from gateway.app.mqtt_bridge import Bridge
    import paho.mqtt.client as mqtt

    bridge = Bridge(None, None, 'broker', 1883, 'token')
    fake = bridge.client
    connected = SimpleNamespace(is_failure=False)
    bridge.on_connect(fake, None, None, connected, None)
    fake.result_code = mqtt.MQTT_ERR_NO_CONN
    bridge.publish('v1/devices/me/telemetry', {'sequence': 1})
    bridge.publish('v1/devices/me/telemetry', {'sequence': 2})
    assert not fake.messages
    fake.result_code = mqtt.MQTT_ERR_SUCCESS
    bridge.on_connect(fake, None, None, connected, None)
    assert fake.messages == [
        ('v1/devices/me/telemetry', {'sequence': 1}),
        ('v1/devices/me/telemetry', {'sequence': 2})]


def test_mqtt_reconnect_preserves_concurrent_publish_order(mqtt_client):
    """New worker publications cannot overtake the reconnect backlog."""
    from gateway.app.mqtt_bridge import Bridge

    bridge = Bridge(None, None, 'broker', 1883, 'token')
    fake = bridge.client
    topic = 'v1/devices/me/telemetry'
    bridge.publish(topic, {'sequence': 1})
    bridge.publish(topic, {'sequence': 2})
    flushing = threading.Event()
    release = threading.Event()
    publishing = threading.Event()
    errors = []
    original_publish = fake.publish

    def blocked_publish(topic, payload):
        if json.loads(payload)['sequence'] == 1:
            flushing.set()
            if not release.wait(3):
                errors.append('flush did not resume')
        return original_publish(topic, payload)

    fake.publish = blocked_publish
    reconnect = threading.Thread(target=bridge.on_connect, args=(
        fake, None, None, SimpleNamespace(is_failure=False), None))

    def worker_publish():
        publishing.set()
        bridge.publish(topic, {'sequence': 3})

    worker = threading.Thread(target=worker_publish)
    reconnect.start()
    try:
        assert flushing.wait(3)
        worker.start()
        assert publishing.wait(3)
    finally:
        release.set()
        reconnect.join(3)
        if worker.ident is not None:
            worker.join(3)
    assert not reconnect.is_alive() and not worker.is_alive() and not errors
    assert fake.messages == [(topic, {'sequence': seq}) for seq in (1, 2, 3)]


def test_mqtt_connection_rejected(mqtt_client, caplog):
    """Report broker rejection reasons without exposing credentials."""
    from gateway.app.mqtt_bridge import Bridge

    bridge = Bridge(None, None, 'broker', 1883, 'secret-device-token', True)
    bridge.publish('v1/devices/me/telemetry', {'sequence': 1})
    bridge.on_connect(bridge.client, None, None, SimpleNamespace(
        is_failure=True, reason='Not authorized'), None)
    assert not bridge.connected
    assert not bridge.client.messages and not bridge.client.subscriptions
    assert 'Not authorized' in caplog.text
    assert 'secret-device-token' not in caplog.text
    bridge.on_connect(bridge.client, None, None,
                      SimpleNamespace(is_failure=False), None)
    assert bridge.client.messages == [('v1/devices/me/telemetry', {'sequence': 1})]


def test_health_counter_and_simulator_idempotency(client):
    """Test health counter and simulator idempotency."""
    client.post('/api/telemetry', json=sample())
    client.post('/api/telemetry', json=sample())
    assert client.get('/api/health').json()['duplicates_dropped'] == 1
    sim = Simulator('http://127.0.0.1:1')
    command = {
        'command_id': 'one',
        'type': 'set_light_state',
        'params': {
            'state': 'ON'}}
    first = sim.execute(command)
    assert first['status'] == 'rejected' and first['reason'] == 'MODE_AUTO'
    sim.state['mode'] = 'MANUAL'
    assert sim.execute(command) == first and sim.state['light'] == 'OFF'
    sim.client.close()


def test_mqtt_amqtt_broker(tmp_path):
    """Test mqtt amqtt broker."""
    import paho.mqtt.client as mqtt
    from amqtt.broker import Broker
    from gateway.app.commands import Ack, acknowledge
    from gateway.app.mqtt_bridge import Bridge
    from gateway.app.storage import Storage

    async def run():
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.close()
        broker = Broker({
            'listeners': {
                'default': {'type': 'tcp', 'bind': f'127.0.0.1:{port}'},
            },
            'plugins': {
                'amqtt.plugins.authentication.AnonymousAuthPlugin': {
                    'allow_anonymous': True,
                },
            },
        })
        await broker.start()
        db = Storage(tmp_path / 'mqtt.db')
        bridge = Bridge(
            db,
            asyncio.get_running_loop(),
            '127.0.0.1',
            port,
            'token',
            True)
        received = []
        peer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        peer.on_connect = lambda c, u, f, r, p: c.subscribe('v1/devices/me/#')
        peer.on_message = lambda c, u, m: received.append(
            (m.topic, json.loads(m.payload)))
        peer.connect_async('127.0.0.1', port)
        peer.loop_start()

        async def wait_for(predicate):
            for _ in range(100):
                if predicate():
                    return
                await asyncio.sleep(.05)
            raise AssertionError('MQTT message timed out')
        try:
            await wait_for(lambda: bridge.connected and peer.is_connected())
            await asyncio.sleep(.3)
            bridge.publish('v1/devices/me/telemetry', {'temperature': 31})
            peer.publish('v1/devices/me/rpc/request/7',
                         json.dumps({'method': 'set_mode',
                                     'params': {'mode': 'MANUAL'}}))
            await wait_for(lambda: bool(bridge.pending))
            cid = next(iter(bridge.pending))
            acknowledge(db,
                        Ack(command_id=cid,
                            status='applied',
                            reason=None,
                            actual_state=state(),
                            ack_at_uptime_ms=100))
            bridge.check_results()
            await wait_for(lambda: any(t.endswith('/response/7') for t, _ in received))
            assert ('v1/devices/me/telemetry', {'temperature': 31}) in received
            response = next(
                d for t, d in received if t.endswith('/response/7'))
            assert response['command_id'] == cid and response['status'] == 'applied'
        finally:
            peer.disconnect()
            peer.loop_stop()
            bridge.stop()
            await broker.shutdown()
    asyncio.run(run())


def test_offline_once(tmp_path):
    """Test offline once."""
    from gateway.app.storage import Storage

    async def run():
        async def sender(message):
            return [('fake', True)]
        alerts = Alerts(Storage(tmp_path / 'offline.db'), sender)
        alerts.started -= 31
        alerts.check_offline()
        alerts.check_offline()
        await asyncio.gather(*alerts.tasks)
        assert len(alerts.db.rows('alerts', 10)) == 1
        alerts.state()
        alerts.last_seen -= 31
        alerts.check_offline()
        await asyncio.gather(*alerts.tasks)
        assert len(alerts.db.rows('alerts', 10)) == 2
    asyncio.run(run())


def test_delivery_is_limited_and_oldest_first(client):
    ids = [create(client) for _ in range(10)]
    delivered = client.post('/api/state', json=state()).json()['commands']
    assert [item['command_id'] for item in delivered] == ids[:8]
    assert [client.get('/api/commands/' + cid).json()['status'] for cid in ids] == ['delivered'] * 8 + ['pending'] * 2
    assert [item['command_id'] for item in client.post('/api/state', json=state()).json()['commands']] == ids[8:]


def test_maintenance_recovers_after_exception(client, monkeypatch, caplog):
    import gateway.app.main as main
    original = main.expire
    calls = []
    def flaky(db):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError('temporary failure')
        original(db)
    monkeypatch.setattr(main, 'expire', flaky)
    cid = create(client)
    with app.state.db.connect() as con:
        con.execute("UPDATE commands SET issued_at='2000-01-01T00:00:00.000Z' WHERE command_id=?", (cid,))
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and client.get('/api/commands/' + cid).json()['status'] != 'timeout':
        time.sleep(.05)
    assert len(calls) >= 2
    assert client.get('/api/commands/' + cid).json()['status'] == 'timeout'
    assert 'Gateway maintenance failed' in caplog.text


def test_simulator_uses_sampling_interval_for_staleness():
    sim = Simulator('http://127.0.0.1:8000')
    sim.telemetry = {'sampling_interval_ms': 60000, 'temperature': 25}
    sim.last_sample = 0
    sim.clock = lambda: 149
    sim.update()
    assert not sim.state['sensor_stale']
    sim.clock = lambda: 151
    sim.update()
    assert sim.state['sensor_stale']
    sim.client.close()

"""Bridge telemetry and commands to an MQTT service."""

import json
import logging
from collections import deque
from threading import RLock
import paho.mqtt.client as mqtt
from .config import setting, configured, mqtt_endpoint
from .commands import Command, queue

log = logging.getLogger(__name__)
ALLOWED = {'set_mode', 'set_temperature_threshold', 'set_automation_policy'}
TELEMETRY_TOPIC = 'v1/devices/me/telemetry'
TELEMETRY_QUEUE_LIMIT = 1000


class Bridge:
    def __init__(self, db, loop, host, port, token, rpc=False):
        self.db, self.loop, self.rpc = db, loop, rpc
        self.pending = {}
        self.connected = False
        self.client = None
        self.last_attributes = None
        self.telemetry_queue = deque(maxlen=TELEMETRY_QUEUE_LIMIT)
        self.lock = RLock()
        if not (configured(host) and configured(token)):
            return
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.username_pw_set(token)
        self.client.reconnect_delay_set(min_delay=1, max_delay=60)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        try:
            host, port = mqtt_endpoint(host, port)
            self.client.connect_async(host, port, 60)
            self.client.loop_start()
        except Exception:
            log.exception('MQTT setup failed')

    def on_connect(self, client, userdata, flags, reason_code, properties):
        """Handle an MQTT connection."""
        with self.lock:
            self.connected = not reason_code.is_failure
            if not self.connected:
                log.warning('MQTT connection rejected: %s', reason_code)
                return
            if self.rpc:
                client.subscribe('v1/devices/me/rpc/request/+')
            if self.last_attributes is not None:
                self.publish('v1/devices/me/attributes', self.last_attributes)
            self._flush_telemetry()

    def on_disconnect(
            self,
            client,
            userdata,
            disconnect_flags,
            reason_code,
            properties):
        """Handle an MQTT disconnection."""
        with self.lock:
            self.connected = False

    def on_message(self, client, userdata, msg):
        """Hand an MQTT request to the event loop."""
        self.loop.call_soon_threadsafe(
            self.handle_rpc, msg.topic.rsplit('/', 1)[-1], msg.payload)

    def publish(self, topic, data):
        """Publish data, retaining the latest 1000 offline telemetry messages."""
        if not self.client:
            return
        payload = json.dumps(data, allow_nan=False)
        with self.lock:
            if topic == TELEMETRY_TOPIC:
                self.telemetry_queue.append(payload)
                self._flush_telemetry()
            elif self.connected:
                self.client.publish(topic, payload)

    def _flush_telemetry(self):
        """Drain telemetry in order while holding the bridge lock."""
        while self.connected and self.telemetry_queue:
            result = self.client.publish(
                TELEMETRY_TOPIC, self.telemetry_queue[0])
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                # Keep the oldest message if paho has already disconnected.
                self.connected = False
                break
            self.telemetry_queue.popleft()

    def attributes(self, data):
        """Publish client attributes when they change."""
        with self.lock:
            if data != self.last_attributes:
                self.last_attributes = dict(data)
                self.publish('v1/devices/me/attributes', data)

    def handle_rpc(self, rpc_id, payload):
        """Validate and queue an incoming RPC request."""
        try:
            request = json.loads(payload)
            if request.get('method') not in ALLOWED:
                self.response(rpc_id, {'error': 'FORBIDDEN'})
                return
            command = Command(
                type=request['method'], params=request.get(
                    'params', {}), source='coreiot')
            cid = queue(self.db, command)
            self.pending[cid] = rpc_id
        except (ValueError, TypeError, KeyError, AttributeError):
            self.response(rpc_id, {'error': 'INVALID_PARAM'})

    def response(self, rpc_id, data):
        """Publish an RPC response."""
        self.publish('v1/devices/me/rpc/response/' + rpc_id, data)

    def check_results(self):
        """Respond to RPCs whose commands have finished."""
        for cid, rpc_id in list(self.pending.items()):
            row = self.db.command(cid)
            if row and row['status'] in (
                'applied',
                'rejected',
                    'timeout') and self.connected:
                self.response(rpc_id, row)
                del self.pending[cid]

    def stop(self):
        """Stop the MQTT client."""
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()


def core_bridge(db, loop):
    """Create the CoreIOT bridge."""
    return Bridge(
        db,
        loop,
        setting('COREIOT_HOST'),
        setting(
            'COREIOT_MQTT_PORT',
            '1883'),
        setting('COREIOT_DEVICE_TOKEN'),
        True)

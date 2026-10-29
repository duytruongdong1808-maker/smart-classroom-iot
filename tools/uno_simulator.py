"""Simulate the sensor and control nodes."""

import argparse
import math
import random
import time
from collections import OrderedDict
import httpx


class Simulator:
    def __init__(self, gateway, speed=1, ack_drop_rate=0):
        self.client = httpx.Client(base_url=gateway, timeout=3)
        self.speed, self.drop = speed, ack_drop_rate
        self.started = time.monotonic()
        self.sequence = 0
        self.last_occupied = None
        self.last_sample = None
        self.cached = OrderedDict()
        self.interval = 2000
        self.telemetry = None
        self.state = dict(
            node_id='uno_control_01',
            fw_version='1.0.0',
            mode='AUTO',
            light='OFF',
            fan='OFF',
            fan_on_c=30.0,
            fan_off_c=28.0,
            light_off_timeout_s=60,
            last_command_id=None,
            data_age_ms=None,
            sensor_stale=True,
            espnow_rx=0,
            espnow_lost=0,
            ip='127.0.0.1',
            rssi=-45,
            uptime_ms=0)

    def clock(self):
        """Return elapsed simulated time."""
        return (time.monotonic() - self.started) * self.speed

    def sample(self):
        """Generate a sensor sample."""
        t = self.clock()
        occupied = int(t / 15) % 2 == 0
        self.sequence += 1
        self.telemetry = dict(
            proto_version=1, node_id='uno_sensor_01', sequence=self.sequence,
            sample_uptime_ms=int(t * 1000),
            temperature=round(30 + 3 * math.sin(t / 20), 2), humidity=60.0,
            light_raw=2200 if occupied else 500, pir=occupied,
            tinyml_prediction='ACTIVE' if occupied else 'IDLE',
            tinyml_confidence=.9, sampling_interval_ms=self.interval,
            low_power=False, battery_mv=None, wake_count=0, awake_ms=0,
        )
        self.last_sample = t
        self.state['espnow_rx'] += 1
        if occupied:
            self.last_occupied = t
        self.client.post(
            '/api/telemetry',
            json=self.telemetry).raise_for_status()

    def update(self):
        """Update the simulated control state."""
        t = self.clock()
        s = self.state
        s['uptime_ms'] = int(t * 1000)
        s['data_age_ms'] = None if self.last_sample is None else int(
            (t - self.last_sample) * 1000)
        s['sensor_stale'] = s['data_age_ms'] is None or s['data_age_ms'] > max(10000, 2.5 * self.telemetry['sampling_interval_ms'])
        if s['mode'] == 'AUTO':
            if s['sensor_stale']:
                s['fan'] = 'OFF'
            elif self.telemetry['temperature'] >= s['fan_on_c']:
                s['fan'] = 'ON'
            elif self.telemetry['temperature'] <= s['fan_off_c']:
                s['fan'] = 'OFF'
            s['light'] = 'ON' if self.last_occupied is not None and t - \
                self.last_occupied <= s['light_off_timeout_s'] else 'OFF'

    def execute(self, command):
        """Execute a command or return its cached acknowledgement."""
        cid = command['command_id']
        if cid in self.cached:
            return self.cached[cid]
        s = self.state
        typ = command['type']
        p = command['params']
        reason = None
        try:
            if typ == 'set_mode' and set(
                    p) == {'mode'} and p['mode'] in ('AUTO', 'MANUAL'):
                s['mode'] = p['mode']
            elif (typ in ('set_light_state', 'set_fan_state')
                  and set(p) == {'state'} and p['state'] in ('ON', 'OFF')):
                if s['mode'] == 'AUTO':
                    reason = 'MODE_AUTO'
                else:
                    s['light' if typ == 'set_light_state' else 'fan'] = p['state']
            elif (typ == 'set_temperature_threshold'
                  and set(p) == {'fan_on_c', 'fan_off_c'}
                  and all(type(v) in (float, int) for v in p.values())
                  and 15 <= p['fan_off_c'] < p['fan_on_c'] <= 45):
                s.update(p)
            elif (typ == 'set_automation_policy'
                  and set(p) == {'light_off_timeout_s'}
                  and type(p['light_off_timeout_s']) is int
                  and 10 <= p['light_off_timeout_s'] <= 3600):
                s.update(p)
            elif (typ == 'set_sampling_interval' and set(p) == {'interval_ms'}
                  and type(p['interval_ms']) is int
                  and 1000 <= p['interval_ms'] <= 600000):
                self.interval = p['interval_ms']
            elif typ not in (
                'set_mode', 'set_light_state', 'set_fan_state',
                'set_temperature_threshold', 'set_automation_policy',
                'set_sampling_interval',
            ):
                reason = 'UNKNOWN_TYPE'
            else:
                reason = 'INVALID_PARAM'
        except (TypeError, KeyError):
            reason = 'INVALID_PARAM'
        s['last_command_id'] = cid
        self.update()
        ack = dict(
            command_id=cid,
            status='rejected' if reason else 'applied',
            reason=reason,
            actual_state=dict(s),
            ack_at_uptime_ms=s['uptime_ms'])
        self.cached[cid] = ack
        if len(self.cached) > 16:
            self.cached.popitem(last=False)
        return ack

    def run(self, duration=0):
        """Run the simulated nodes for the requested duration."""
        next_sample = next_state = 0
        try:
            while not duration or time.monotonic() - self.started < duration:
                t = self.clock()
                try:
                    if t >= next_sample:
                        self.sample()
                        next_sample = t + self.interval / 1000
                    if t >= next_state:
                        self.update()
                        response = self.client.post(
                            '/api/state', json=self.state)
                        response.raise_for_status()
                        for command in response.json()['commands']:
                            ack = self.execute(command)
                            if random.random() >= self.drop:
                                self.client.post(
                                    '/api/ack', json=ack).raise_for_status()
                        next_state = t + 1
                except httpx.HTTPError as exc:
                    print(f'Gateway unavailable: {exc}', flush=True)
                    next_state = t + 1
                    next_sample = t + self.interval / 1000
                time.sleep(.05)
        finally:
            self.client.close()


def main():
    """Parse command-line options and run the simulator."""
    parser = argparse.ArgumentParser(description='Simulate the two UNO nodes')
    parser.add_argument('--gateway', default='http://127.0.0.1:8000')
    parser.add_argument('--speed', type=float, default=1.0)
    parser.add_argument('--duration', type=float, default=0)
    parser.add_argument('--ack-drop-rate', type=float, default=0.0)
    args = parser.parse_args()
    if args.speed <= 0 or args.duration < 0 or not 0 <= args.ack_drop_rate <= 1:
        parser.error('Invalid speed, duration, or ACK drop rate')
    Simulator(args.gateway, args.speed, args.ack_drop_rate).run(args.duration)


if __name__ == '__main__':
    main()

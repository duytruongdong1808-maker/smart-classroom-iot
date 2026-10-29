import json
import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .storage import now

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class DeviceModel(BaseModel):
    # Board payloads may gain fields in later firmware; ignore extras instead of losing data.
    model_config = ConfigDict(extra='ignore')

class Telemetry(DeviceModel):
    proto_version: Literal[1]
    node_id: str = Field(min_length=1, max_length=15)
    sequence: int = Field(ge=0)
    sample_uptime_ms: int = Field(ge=0)
    temperature: float | None = Field(ge=-40, le=85)
    humidity: float | None = Field(ge=0, le=100)
    light_raw: int | None = Field(ge=0, le=4095)
    pir: bool
    tinyml_prediction: Literal['ACTIVE','IDLE','UNCERTAIN'] | None
    tinyml_confidence: float | None = Field(ge=0, le=1)
    sampling_interval_ms: int = Field(ge=1000, le=600000)
    low_power: bool
    battery_mv: int | None = Field(ge=0)
    wake_count: int = Field(ge=0)
    awake_ms: int = Field(ge=0)

class State(DeviceModel):
    node_id: str = Field(min_length=1, max_length=32)
    fw_version: str
    mode: Literal['AUTO','MANUAL']
    light: Literal['ON','OFF']
    fan: Literal['ON','OFF']
    fan_on_c: float
    fan_off_c: float
    light_off_timeout_s: int
    last_command_id: str | None
    data_age_ms: int | None = Field(ge=0)
    sensor_stale: bool
    espnow_rx: int = Field(ge=0)
    espnow_lost: int = Field(ge=0)
    ip: str
    rssi: int
    uptime_ms: int = Field(ge=0)

class Ack(DeviceModel):
    command_id: str
    status: Literal['applied','rejected']
    reason: Literal['MODE_AUTO','INVALID_PARAM','UNKNOWN_TYPE'] | None
    actual_state: State
    ack_at_uptime_ms: int = Field(ge=0)

class Command(StrictModel):
    type: Literal['set_mode','set_light_state','set_fan_state','set_temperature_threshold','set_automation_policy','set_sampling_interval']
    params: dict
    source: Literal['gateway_ui','coreiot','local_web']

    @model_validator(mode='after')
    def validate_params(self):
        p = self.params
        def integer(x): return type(x) is int
        def number(x): return type(x) in (int, float)
        ok = False
        if self.type == 'set_mode': ok = set(p) == {'mode'} and p['mode'] in ('AUTO','MANUAL')
        elif self.type in ('set_light_state','set_fan_state'): ok = set(p) == {'state'} and p['state'] in ('ON','OFF')
        elif self.type == 'set_temperature_threshold': ok = set(p) == {'fan_on_c','fan_off_c'} and all(number(p[k]) for k in p) and 15 <= p['fan_off_c'] < p['fan_on_c'] <= 45
        elif self.type == 'set_automation_policy': ok = set(p) == {'light_off_timeout_s'} and integer(p['light_off_timeout_s']) and 10 <= p['light_off_timeout_s'] <= 3600
        elif self.type == 'set_sampling_interval': ok = set(p) == {'interval_ms'} and integer(p['interval_ms']) and 1000 <= p['interval_ms'] <= 600000
        if self.source == 'coreiot' and self.type not in ('set_mode','set_temperature_threshold','set_automation_policy'): ok = False
        if not ok: raise ValueError('INVALID_PARAM or FORBIDDEN')
        return self

def queue(db, command):
    cid = str(uuid.uuid4())
    db.insert('commands', dict(command_id=cid, type=command.type, params=json.dumps(command.params), source=command.source, issued_at=now(), status='pending', reason=None, actual_state=None, ack_at=None, deliveries=0, last_delivered_at=None))
    return cid

def deliver(db):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        rows = c.execute("SELECT * FROM commands WHERE status IN ('pending','delivered') AND deliveries < 3 AND (last_delivered_at IS NULL OR (julianday('now')-julianday(last_delivered_at))*86400 >= 1.5) AND (julianday('now')-julianday(issued_at))*86400 < 5 ORDER BY issued_at, rowid").fetchall()
        for row in rows:
            c.execute("UPDATE commands SET status='delivered', deliveries=deliveries+1, last_delivered_at=? WHERE command_id=?", (now(), row['command_id']))
    return [dict(command_id=r['command_id'], type=r['type'], params=json.loads(r['params']), source=r['source'], issued_at=r['issued_at']) for r in rows]

def expire(db):
    with db.connect() as c:
        c.execute("UPDATE commands SET status='timeout' WHERE status IN ('pending','delivered') AND (julianday('now')-julianday(issued_at))*86400 >= 5")

def acknowledge(db, ack):
    with db.connect() as c:
        c.execute("UPDATE commands SET status=?,reason=?,actual_state=?,ack_at=? WHERE command_id=? AND status NOT IN ('applied','rejected')", (ack.status, ack.reason, ack.actual_state.model_dump_json(), now(), ack.command_id))
        return c.execute('SELECT changes()').fetchone()[0]

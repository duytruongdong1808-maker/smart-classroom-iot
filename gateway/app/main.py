"""Expose the gateway HTTP API and application lifecycle."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from . import config
from .config import ONLINE_WINDOW_S
from .storage import Storage, now
from .commands import (
    Telemetry, State, Ack, Command, queue, deliver, expire, acknowledge,
)
from .alerts import Alerts
from .mqtt_bridge import core_bridge
from .tb_forwarder import local_bridge


log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    """Start and stop gateway services."""
    app.state.db = Storage()
    app.state.started = time.monotonic()
    app.state.alerts = Alerts(app.state.db)
    loop = asyncio.get_running_loop()
    app.state.loop = loop
    app.state.core = core_bridge(app.state.db, loop)
    app.state.local = local_bridge(app.state.db, loop)

    async def maintenance():
        seen_errors = set()
        while True:
            try:
                await asyncio.to_thread(expire, app.state.db)
                await asyncio.to_thread(app.state.core.check_results)
                app.state.alerts.check_offline()
            except Exception as exc:
                key = (type(exc), str(exc))
                if key not in seen_errors:
                    log.exception('Gateway maintenance failed')
                    seen_errors.add(key)
                else:
                    log.error('Gateway maintenance failed: %s', exc)
            await asyncio.sleep(.2)
    task = asyncio.create_task(maintenance())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    if app.state.alerts.tasks:
        await asyncio.gather(*app.state.alerts.tasks, return_exceptions=True)
    app.state.core.stop()
    app.state.local.stop()

app = FastAPI(lifespan=lifespan)


def publish(data):
    """Publish telemetry to configured MQTT bridges."""
    received_at = data.get('gateway_received_at')
    timestamp = (datetime.fromisoformat(received_at.replace('Z', '+00:00'))
                 if received_at else datetime.now(timezone.utc))
    payload = {'ts': int(timestamp.timestamp() * 1000), 'values': data}
    for bridge in (app.state.core, app.state.local):
        bridge.publish('v1/devices/me/telemetry', payload)


@app.post('/api/telemetry')
def telemetry(item: Telemetry):
    """Handle a telemetry sample."""
    data = app.state.db.telemetry(item.model_dump())
    if not data:
        return {'ok': True, 'duplicate': True}
    data['proto_version'] = 2
    publish(data)
    # Alert scheduling must happen on the event loop.
    app.state.loop.call_soon_threadsafe(app.state.alerts.telemetry, data)
    return {'ok': True}


@app.post('/api/state')
def state(item: State):
    """Handle a control-node state report."""
    data = item.model_dump()
    app.state.db.insert('device_state', {**data, 'reported_at': now()})
    app.state.loop.call_soon_threadsafe(app.state.alerts.state)
    publish(data)
    attrs = {
        k: data[k] for k in (
            'fw_version',
            'ip',
            'fan_on_c',
            'fan_off_c',
            'light_off_timeout_s')}
    for bridge in (app.state.core, app.state.local):
        bridge.attributes(attrs)
    expire(app.state.db)
    return {'ok': True, 'commands': deliver(app.state.db)}


@app.post('/api/ack')
def ack(item: Ack):
    """Store a control-node acknowledgement."""
    if not app.state.db.command(item.command_id):
        raise HTTPException(404, 'Command not found')
    acknowledge(app.state.db, item)
    return {'ok': True}


@app.get('/api/devices/latest')
def latest():
    """Return the most recent telemetry and control state."""
    db = app.state.db
    with db.connect() as c:
        row = c.execute(
            'SELECT * FROM device_state ORDER BY id DESC LIMIT 1').fetchone()
    seen = row['reported_at'] if row else None
    online = bool(
        seen and (
            datetime.now(timezone.utc)
            - datetime.fromisoformat(seen.replace('Z', '+00:00'))
        ).total_seconds() <= ONLINE_WINDOW_S
    )
    tele = db.rows('telemetry')
    return {
        'telemetry': tele[0] if tele else None,
        'state': db.convert(
            'device_state',
            row) if row else None,
        'online': online,
        'last_seen_at': seen}


@app.get('/api/telemetry')
def telemetry_list(limit: int = Query(60, ge=1, le=1000)):
    """Return recent telemetry samples."""
    return {'items': app.state.db.rows('telemetry', limit)}


@app.post('/api/commands', status_code=202)
def command(item: Command):
    """Handle a command."""
    return {'command_id': queue(app.state.db, item), 'status': 'pending'}


@app.get('/api/commands')
def command_list(limit: int = Query(50, ge=1, le=1000)):
    """Return recent commands."""
    return {'items': app.state.db.rows('commands', limit)}


@app.get('/api/commands/{command_id}')
def command_get(command_id: str):
    """Return a command by identifier."""
    row = app.state.db.command(command_id)
    if not row:
        raise HTTPException(404, 'Command not found')
    return row


@app.get('/api/alerts')
def alert_list(limit: int = Query(20, ge=1, le=1000)):
    """Return recent alerts."""
    return {'items': app.state.db.rows('alerts', limit)}


@app.get('/api/health')
def health():
    """Return gateway health information."""
    try:
        with app.state.db.connect() as c:
            c.execute('SELECT 1').fetchone()
        ok = True
    except Exception:
        ok = False
    return {
        'status': 'ok',
        'uptime_s': time.monotonic() - app.state.started,
        'mqtt_connected': app.state.core.connected,
        'db_ok': ok,
        'version': '1.0.0',
        'duplicates_dropped': app.state.db.duplicates}


# Mount only a complete UI, after all API routes.
ui = config.ROOT / 'gateway' / 'ui'
if (ui / 'index.html').is_file():
    app.mount('/', StaticFiles(directory=ui, html=True), name='ui')

"""Schedule and deliver gateway alerts."""

import asyncio
import logging
import smtplib
import time
from email.message import EmailMessage
import httpx
from .config import setting, configured
from .storage import now

log = logging.getLogger(__name__)


class Alerts:
    def __init__(self, db, sender=None):
        self.db = db
        self.sender = sender or self.send
        self.armed = True
        self.last_high = float('-inf')
        self.offline = False
        self.started = time.monotonic()
        self.last_seen = None
        self.tasks = set()

    def schedule(self, kind, message, received=None):
        """Schedule an alert delivery task."""
        task = asyncio.create_task(self.record(kind, message, received))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def telemetry(self, data):
        """Handle a telemetry sample."""
        temp = data['temperature']
        if temp is None:
            return
        if temp <= 30:
            self.armed = True
        if temp >= float(
            setting(
                'ALERT_TEMP_C',
                '32')) and self.armed and time.monotonic() - self.last_high >= 600:
            self.armed = False
            self.last_high = time.monotonic()
            self.schedule(
                'HIGH_TEMP',
                f'High temperature: {
                    temp:.1f} C',
                data['gateway_received_at'])

    def state(self):
        """Handle a control-node state report."""
        self.last_seen = time.monotonic()
        self.offline = False

    def check_offline(self):
        """Trigger an alert once per control-node outage."""
        if not self.offline and time.monotonic(
        ) - (self.last_seen if self.last_seen is not None else self.started) > 30:
            self.offline = True
            self.schedule(
                'NODE_OFFLINE',
                'Control node has not reported for over 30 seconds')

    async def record(self, kind, message, received):
        """Deliver an alert and store the results."""
        from datetime import datetime, timezone
        for channel, delivered in await self.sender(message):
            latency = None
            if delivered and received:
                latency = max(
                    0, int(
                        (datetime.now(
                            timezone.utc) - datetime.fromisoformat(
                            received.replace(
                                'Z', '+00:00'))).total_seconds() * 1000))
            self.db.insert(
                'alerts',
                dict(
                    ts=now(),
                    type=kind,
                    message=message,
                    channel=channel,
                    delivered=delivered,
                    latency_ms=latency))

    async def send(self, message):
        """Send an alert through each configured channel."""
        results = []
        token, chat = setting('ALERT_TELEGRAM_BOT_TOKEN'), setting(
            'ALERT_TELEGRAM_CHAT_ID')
        if configured(token) and configured(chat):
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    response = await client.post(
                        f'https://api.telegram.org/bot{token}/sendMessage',
                        json={'chat_id': chat, 'text': message},
                    )
                    response.raise_for_status()
                    if not response.json().get('ok'):
                        raise ValueError('Telegram rejected message')
                results.append(('telegram', True))
            except Exception:
                log.warning('Telegram delivery failed')
                results.append(('telegram', False))
        host, user, password, recipient = (setting(k) for k in (
            'ALERT_EMAIL_SMTP_HOST', 'ALERT_EMAIL_USER',
            'ALERT_EMAIL_PASSWORD', 'ALERT_EMAIL_TO'))
        if all(map(configured, (host, user, password, recipient))):
            def email():
                msg = EmailMessage()
                msg['Subject'] = 'Smart Classroom alert'
                msg['From'] = user
                msg['To'] = recipient
                msg.set_content(message)
                port = int(setting('ALERT_EMAIL_SMTP_PORT', '587'))
                with smtplib.SMTP(host, port, timeout=10) as smtp:
                    smtp.starttls()
                    smtp.login(user, password)
                    smtp.send_message(msg)
            try:
                await asyncio.to_thread(email)
                results.append(('email', True))
            except Exception:
                log.warning('Email delivery failed')
                results.append(('email', False))
        if not results:
            log.warning('%s', message)
            results.append(('log', True))
        return results

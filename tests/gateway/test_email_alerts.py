"""Verify email alert delivery without contacting a mail server."""

import asyncio
import smtplib
from unittest.mock import MagicMock

import pytest

from gateway.app import alerts as alerts_module
from gateway.app.alerts import Alerts
from gateway.app.storage import Storage


@pytest.mark.parametrize('delivered', [True, False])
def test_email_delivery_records_result(tmp_path, monkeypatch, delivered):
    settings = {
        'ALERT_EMAIL_SMTP_HOST': 'smtp.gmail.com',
        'ALERT_EMAIL_SMTP_PORT': '587',
        'ALERT_EMAIL_USER': 'sender@gmail.com',
        'ALERT_EMAIL_PASSWORD': 'test-app-password',
        'ALERT_EMAIL_TO': 'recipient@gmail.com',
    }
    monkeypatch.setattr(alerts_module, 'setting', settings.get)
    smtp_factory = MagicMock()
    smtp = smtp_factory.return_value.__enter__.return_value
    if not delivered:
        smtp.send_message.side_effect = smtplib.SMTPException('Delivery failed')
    monkeypatch.setattr(alerts_module.smtplib, 'SMTP', smtp_factory)
    alerts = Alerts(Storage(tmp_path / 'email.db'))

    asyncio.run(alerts.record('HIGH_TEMP', 'High temperature: 33.0 C', None))

    smtp_factory.assert_called_once_with('smtp.gmail.com', 587, timeout=10)
    smtp.starttls.assert_called_once_with()
    smtp.login.assert_called_once_with('sender@gmail.com', 'test-app-password')
    message = smtp.send_message.call_args.args[0]
    assert message['From'] == 'sender@gmail.com'
    assert message['To'] == 'recipient@gmail.com'
    assert message['Subject'] == 'Smart Classroom alert'
    assert message.get_content().strip() == 'High temperature: 33.0 C'
    row, = alerts.db.rows('alerts', 10)
    assert row['channel'] == 'email'
    assert bool(row['delivered']) is delivered
    assert row['type'] == 'HIGH_TEMP'


def test_unconfigured_email_logs_alert(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(alerts_module, 'setting', lambda *args: '')
    smtp_factory = MagicMock()
    monkeypatch.setattr(alerts_module.smtplib, 'SMTP', smtp_factory)
    alerts = Alerts(Storage(tmp_path / 'log.db'))

    result = asyncio.run(alerts.send('Control node offline'))

    assert result == [('log', True)]
    assert 'Control node offline' in caplog.text
    smtp_factory.assert_not_called()

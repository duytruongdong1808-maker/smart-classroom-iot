#pragma once
#include <Arduino.h>

static const char WEB_PAGE[] PROGMEM = R"HTML(
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Classroom control</title>
  <style>
    body { font: 16px system-ui; max-width: 600px; margin: 2rem auto; padding: 0 1rem; color: #172432; }
    button, input { font: inherit; padding: .55rem; margin: .2rem; }
    section { padding: 1rem; background: #f0f5f5; margin: .8rem 0; border-radius: .5rem; }
    pre { white-space: pre-wrap; }
  </style>
</head>
<body>
  <h1>Classroom control</h1>
  <section><pre id="status">Connecting...</pre></section>
  <section>
    <button onclick="send('set_mode', {mode: 'AUTO'})">AUTO</button>
    <button onclick="send('set_mode', {mode: 'MANUAL'})">MANUAL</button><br>
    <button onclick="send('set_light_state', {state: 'ON'})">Light on</button>
    <button onclick="send('set_light_state', {state: 'OFF'})">Light off</button><br>
    <button onclick="send('set_fan_state', {state: 'ON'})">Fan on</button>
    <button onclick="send('set_fan_state', {state: 'OFF'})">Fan off</button>
  </section>
  <section>
    <form onsubmit="setThresholds(event)">
      <label>Fan on °C <input id="on" type="number" step="0.1" value="30" required></label>
      <label>Fan off °C <input id="off" type="number" step="0.1" value="28" required></label>
      <button>Set thresholds</button>
    </form>
  </section>
  <p id="result"></p>
  <script>
    function setThresholds(event) {
      event.preventDefault();
      send('set_temperature_threshold', {
        fan_on_c: Number(document.getElementById('on').value),
        fan_off_c: Number(document.getElementById('off').value)
      });
    }
    async function refresh() {
      try {
        const response = await fetch('/api/status');
        const data = await response.json();
        document.getElementById('status').textContent = JSON.stringify(data, null, 2);
      } catch (error) {
        document.getElementById('status').textContent = 'Connection lost';
      }
    }
    async function send(type, params) {
      try {
        const response = await fetch('/api/command', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({type, params})
        });
        const ack = await response.json();
        document.getElementById('result').textContent = ack.status + (ack.reason ? ' ' + ack.reason : '');
        refresh();
      } catch (error) {
        document.getElementById('result').textContent = 'Command failed';
      }
    }
    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>
)HTML";

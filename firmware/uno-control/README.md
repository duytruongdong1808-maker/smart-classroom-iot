# firmware/uno-control (UNO #2)

- Owner: Member 1 | Tech codes: T06, T07, T14 | Status: not started
- `src/main.cpp` is an empty `setup()/loop()` placeholder; no features implemented.
- Secrets: the project reads a git-ignored `include/secrets.h`, copied from the committed `include/secrets.example.h`.
- Board definition and partition table (4 MB vs 16 MB) are TO VERIFY. OTA env in `platformio.ini` is commented out.

## Must eventually do
- Receive ESP-NOW telemetry from UNO #1 (T06); track data age and staleness
- Own final device state (mode, light, fan); apply commands and return ACKs
- Drive LCD 1602 (I2C), RGB LED, mini fan via driver circuit
- Serve on-device web server (T07); OTA updates (T14)
- Talk to the PC gateway over HTTP JSON, two-way (T08); keep local control if gateway is lost

## Pin map
| Function | Pin |
|---|---|
| LCD 1602 SDA/SCL | TBD |
| RGB LED | TBD |
| Fan driver control | TBD |

# firmware/uno-sensor (UNO #1)

- Owner: Member 1 | Tech codes: T04, T06 | Status: not started
- `src/main.cpp` is an empty `setup()/loop()` placeholder; no features implemented.
- Secrets: the project reads a git-ignored `include/secrets.h`, copied from the committed `include/secrets.example.h`.
- Board definition and partition table (4 MB vs 16 MB) are TO VERIFY.

## Must eventually do
- Read DHT20 (I2C), light sensor (analog), PIR (digital)
- Run TinyML inference (T04) and report prediction + confidence
- Send telemetry to UNO #2 over ESP-NOW (T06) with `proto_version` and `sequence`
- Optional: accept `set_sampling_interval` forwarded from UNO #2

## Pin map
| Function | Pin |
|---|---|
| DHT20 SDA/SCL | TBD |
| Light sensor (analog) | TBD |
| PIR (digital) | TBD |

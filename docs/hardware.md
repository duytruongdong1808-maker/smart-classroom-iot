# Hardware

## Inventory checklist
| Item | Have? |
|---|---|
| Yolo UNO (ESP32-S3) x2 | [ ] |
| DHT20 | [ ] |
| Light sensor | [ ] |
| PIR | [ ] |
| LCD 1602 (I2C) | [ ] |
| RGB LED module (WS2812) | [ ] |
| Mini fan module (with driver) | [ ] |
| Cables | [ ] |

## Board facts (verified from the official OhStem board package)

Source: `ohstem_esp32-2.0.11/variants/yolo_uno/pins_arduino.h` and `boards.txt` in [AITT-VN/ohstem_arduino_board](https://github.com/AITT-VN/ohstem_arduino_board), vendored in `firmware/common/variants/yolo_uno/`.

| Item | Value |
|---|---|
| MCU | ESP32-S3, 240 MHz |
| Flash in board definition | 4 MB (newer boards ship 16 MB; the 4 MB partition table works on both) |
| USB | native USB (VID 0x303A / PID 0x1001) |
| I2C | SDA = A4 = GPIO11, SCL = A5 = GPIO12 (also on the Grove I2C ports) |
| On-board LED | D13 = GPIO48 |
| On-board RGB (WS2812) | GPIO45 |
| Arduino pins | D0 44, D1 43, D2 5, D3 6, D4 7, D5 8, D6 9, D7 10, D8 17, D9 18, D10 21, D11 38, D12 47, D13 48; A0 1, A1 2, A2 3, A3 4, A4 11, A5 12 |

TO VERIFY on the real boards: flash size (`esptool.py flash_id`), module supply voltage (3.3 V vs 5 V), fan current.

Safety: never drive the fan directly from a GPIO; use the fan module's driver (or a logic-level MOSFET + flyback diode). No mains (220 V) relay in the prototype.

## Wiring

Pins are defined in `firmware/common/pins.h`. Every module also needs its GND to the board GND and its VCC to the supply printed on the module.

Grove ports as printed on the board ([OhStem pinout](https://docs.ohstem.vn/en/latest/yolo_uno/yolo_uno_khoi_lenh/gioi_thieu_yolo_uno.html)): analog A6-A3, A3-A2, A2-A1, A1-A0; digital D10-D9, D8-D7, D6-D5, D4-D3; I2C1..I2C4 (all GPIO11/12). In a port named "X - Y" the yellow wire is Y and the white wire is X. Neighbouring analog ports share a pin (A1-A0 and A2-A1 both use A1), so never use two overlapping ports together.

### UNO #1 - sensor node

| Module | Module pin | Yolo UNO pin | GPIO | Notes |
|---|---|---|---|---|
| DHT20 | SDA / SCL | Grove port A3/A6 (yellow = SCL on A3, white = SDA on A6) | 13 / 4 | own I2C bus, address 0x38; firmware also tries the swapped orientation |
| Light sensor | OUT (analog) | Grove port A0/A1 (yellow wire = A0) | 1 | ADC1, works while the radio is on |
| PIR | OUT | Grove port D3/D4 (yellow wire = D3) | 6 | motion input |

### UNO #2 - control node

| Module | Module pin | Yolo UNO pin | GPIO | Notes |
|---|---|---|---|---|
| LCD 1602 (I2C backpack) | SDA / SCL | I2C port (A4 / A5) | 11 / 12 | address auto-detected: 0x27, 0x3F or 0x21 |
| Fan module | IN / PWM | Grove port D4-D3 (yellow wire = D3) | 6 | through the module's driver; motor current comes from the port's VCC wire, not from the signal pin |
| RGB LED module ("classroom light") | DIN | Grove port D6-D5 (yellow wire = D5) | 8 | WS2812, 4 pixels (kit 4-LED RGB module) |
| Status | on-board RGB | - | 45 | green ok, blue no gateway, red stale data, purple OTA |

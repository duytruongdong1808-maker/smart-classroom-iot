# Hardware

## Inventory checklist
| Item | Have? |
|---|---|
| Yolo UNO (ESP32-S3) x2 | [ ] |
| DHT20 | [ ] |
| Light sensor | [ ] |
| PIR | [ ] |
| LCD 1602 (I2C) | [ ] |
| RGB LED | [ ] |
| Mini fan + driver circuit | [ ] |
| USB switch/relay | [ ] |
| Cables | [ ] |

## To verify
| Item | Status |
|---|---|
| Real flash size per board (4 MB vs 16 MB; OhStem docs conflict) | TO VERIFY week 11 |
| Board definition for PlatformIO | TO VERIFY |
| Module versions and voltage (3.3 / 5 V) | TO VERIFY |
| Fan voltage/current | TO VERIFY |
| Pin map | TBD |

Safety: never drive the fan directly from a GPIO; no mains (220 V) relay in the prototype.

## Pin map
| Function | Board | Pin |
|---|---|---|
| DHT20 SDA | UNO #1 | TBD |
| DHT20 SCL | UNO #1 | TBD |
| Light sensor | UNO #1 | TBD |
| PIR | UNO #1 | TBD |
| LCD SDA | UNO #2 | TBD |
| LCD SCL | UNO #2 | TBD |
| RGB LED | UNO #2 | TBD |
| Fan driver | UNO #2 | TBD |

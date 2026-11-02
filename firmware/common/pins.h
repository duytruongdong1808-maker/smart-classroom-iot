#pragma once
// Pin map for both Yolo UNO boards. Arduino labels (D*, A*) come from the
// official OhStem variant in variants/yolo_uno/pins_arduino.h; GPIO numbers in
// comments are for reference only. See docs/hardware.md for the wiring table.
#include <Arduino.h>

// ---- Shared ----
// I2C bus (Grove I2C ports, A4/A5 header): LCD 1602 on UNO #2. UNO #1 uses PIN_DHT_* below.
#define PIN_I2C_SDA SDA            // A4 = GPIO11
#define PIN_I2C_SCL SCL            // A5 = GPIO12
#define PIN_STATUS_LED LED_BUILTIN // D13 = GPIO48, on-board LED
#define PIN_ONBOARD_RGB RGB_LED    // GPIO45, on-board WS2812 (1 pixel)

// ---- UNO #1 (sensor node) ----
#define PIN_LIGHT_SENSOR A0 // GPIO1, ADC1_CH0 (ADC1 works while Wi-Fi/ESP-NOW is on)
// DHT20 sits on the A3/A6 Grove port, its own I2C bus: yellow wire = SCL, white = SDA.
#define PIN_DHT_SCL A3      // GPIO4
#define PIN_DHT_SDA A6      // GPIO13
#define PIN_PIR D3          // GPIO6, yellow wire of the D3/D4 Grove port

// ---- UNO #2 (control node) ----
#define PIN_FAN D3          // GPIO6, yellow wire of the D4-D3 Grove port, to the fan module's driver input (never drive a motor from a GPIO)
#define PIN_CLASS_LIGHT D5  // GPIO8, yellow wire of the D6-D5 Grove port, data line of the 4-LED RGB module (WS2812, "classroom light")
#define CLASS_LIGHT_PIXELS 4

// I2C addresses
#define I2C_ADDR_DHT20 0x38
// LCD 1602 backpacks ship as 0x27 or 0x3F (OhStem kit: 0x21 on some batches);
// firmware scans these and uses the first that answers.
#define I2C_ADDR_LCD_CANDIDATES {0x27, 0x3F, 0x21}

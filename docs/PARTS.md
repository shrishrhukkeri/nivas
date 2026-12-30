# Parts and cost

The sensors for a complete flat cost **₹1,875** across three nodes. Prices are in rupees, checked 30 Dec 2026. The Raspberry Pi 5 and ESP32 boards are separate.

## Living room node (ESP32-S3)

| Part | Job | Price | Store |
|---|---|---|---|
| HLK-LD2410 radar | Presence, including people sitting still | 439 | [Robu](https://robu.in/?s=LD2410&post_type=product) |
| DHT11 module | Temperature, humidity | 51 | [Robocraze](https://robocraze.com/products/dht11-humidity-temperature-sensor-module-1) |
| MQ-135 | CO2 level, calibrated to fresh air | 118 | [Robocraze](https://robocraze.com/products/mq-135-gas-sensor-module) |
| INMP441 | Loudness | 117 | [Robocraze](https://robocraze.com/products/inmp441-mems-high-precision-omnidirectional-microphone-module-i2s) |
| 5 V relay + 5 V fan | Ventilation from the app | 49 + 112 | [Relay](https://robocraze.com/products/1-channel-5v-relay-module), [fan](https://robocraze.com/products/brushless-dc-5v-4020-cooling-fan-40mm-20mm-compact-bldc-fan) |
| Active buzzer | Alarm | 27 | [Robocraze](https://robocraze.com/products/active-buzzer-module) |

## Kitchen node (ESP32-C3)

| Part | Job | Price | Store |
|---|---|---|---|
| MQ-2 | LPG. Also answers to other fuel gases, alcohol and smoke | 112 | [Robocraze](https://robocraze.com/products/mq-2-gas-sensor-module) |
| DHT11 module | Cooking heat and steam | 51 | [Robocraze](https://robocraze.com/products/dht11-humidity-temperature-sensor-module-1) |
| Active buzzer | Alarm | 27 | [Robocraze](https://robocraze.com/products/active-buzzer-module) |

## Bathroom node (ESP32-C3)

| Part | Job | Price | Store |
|---|---|---|---|
| Fermion MEMS CO sensor (5-5000 ppm) | CO | 487 | [Robocraze](https://robocraze.com/products/fermion-mems-gas-detection-sensor-carbon-monoxide-co-breakout-5-5000ppm) |
| DHT11 module | Shower humidity | 51 | [Robocraze](https://robocraze.com/products/dht11-humidity-temperature-sensor-module-1) |
| Active buzzer | Alarm | 27 | [Robocraze](https://robocraze.com/products/active-buzzer-module) |

## Shared

Three 830-point breadboards, 69 each: [Robocraze](https://robocraze.com/products/mb102-830-points-solderless-breadboard). Also jumper wires, three 10 kΩ and three 20 kΩ resistors (one of each per gas sensor), one 330 Ω resistor and one red LED. Wiring is in the [node guide](../firmware/README.md).

## Total

| Group | Cost |
|---|---|
| Living room | 913 |
| Kitchen | 190 |
| Bathroom | 565 |
| Breadboards | 207 |
| **Total** (before resistors, wires and delivery) | **1,875** |

No part costs more than 500.

## Calibration

- **Warm-up:** power the MQ sensors for 24 to 48 hours before first use.
- **CO2 level:** the MQ-135 responds to CO2 along with fumes and smoke. Setting it to 425 ppm in fresh air, with temperature and humidity correction, gives a steady room-level reading.
- **Temperature and humidity:** the DHT11 reads in whole degrees, to about ±2 °C and ±5% humidity. Compare it once with a known thermometer and store the difference.
- **LPG and CO:** the node sets its own zero in clean air on first start and keeps it. These sensors track rises and trigger alarms. Their ppm values are approximate.

## Product upgrade path

The hub reads the same message from any sensor. A commercial version can move to a true CO2 sensor and an electrochemical CO sensor, such as the Winsen ME2-CO, with no hub change.

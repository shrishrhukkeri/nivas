# NIVAS nodes

Three ESP32 nodes for one flat. Each one reads its sensors, decides its own gas and CO alarms, and sounds its own buzzer, with or without the hub or Wi-Fi. The bedroom is simulated.

| Node | Board | Senses | Acts |
|---|---|---|---|
| `living` | ESP32-S3 | CO2 level, climate, presence, loudness | Fan, buzzer |
| `kitchen` | ESP32-C3 | LPG, climate | Buzzer |
| `bathroom` | ESP32-C3 | CO, climate | Buzzer, red LED |

## 1. Wire it

Unplug USB while wiring. Join every GND. Use a 5 V 2 A supply per node, because the gas sensors have heaters.

**The two resistors on each gas sensor are required.** MQ sensors can output 5 V, and an ESP32 pin is damaged above 3.3 V.

```text
MQ-2 and MQ-135:   AO ──[20k]──┬── GPIO        CO sensor:   AO ──[10k]──┬── GPIO
                             [10k]                                    [20k]
                               │                                        │
                              GND                                      GND
```

**Living room (ESP32-S3)**

| Part | Power | Signal |
|---|---|---|
| MQ-135 | 5V | AO, through 20k and 10k, to GPIO 4 |
| DHT11 | 3V3 | DATA to GPIO 5 |
| LD2410 | 5V | OUT to GPIO 6 |
| Relay | 5V | IN to GPIO 7. Fan + goes through COM and NO to 5V, fan - to GND |
| Buzzer | 3V3 | GPIO 15 |
| INMP441 | 3V3 | WS 11, SCK 12, SD 10, L/R to GND |

**Kitchen (ESP32-C3)**

| Part | Power | Signal |
|---|---|---|
| MQ-2 | 5V | AO, through 20k and 10k, to GPIO 3 |
| DHT11 | 3V3 | DATA to GPIO 4 |
| Buzzer | 3V3 | GPIO 5 |

**Bathroom (ESP32-C3)**

| Part | Power | Signal |
|---|---|---|
| Fermion MEMS CO | 3V3 | AO, through 10k and 20k, to GPIO 3 |
| DHT11 | 3V3 | DATA to GPIO 4 |
| Buzzer | 3V3 | GPIO 5 |
| Red LED | none | GPIO 6, through 330 ohm, to GND |

If the fan runs when it should be off, or a buzzer sounds all the time, that module switches the other way round. Swap `RELAY_ON` or `BUZZER_ON` in [config.h](nivas_node/config.h).

## 2. Upload it with the Arduino IDE

**Once**
1. Boards Manager: install **esp32 by Espressif**, version 3.x.
2. Library Manager: install **DHT sensor library** by Adafruit, with its dependency.
3. In [nivas_node](nivas_node/), copy `secrets.example.h` to `secrets.h`. Fill in your 2.4 GHz Wi-Fi and the lines printed by the [Pi setup](../deploy/README.md).
4. Open `nivas_node.ino`.

**For each node**
1. At the top of the sketch, keep only that node's line active:

```cpp
#define NODE_LIVING
//#define NODE_KITCHEN
//#define NODE_BATHROOM
```

2. Set the Tools menu:

| Setting | Living room | Kitchen, bathroom |
|---|---|---|
| Board | ESP32S3 Dev Module | ESP32C3 Dev Module |
| USB CDC On Boot | Enabled | Enabled |

3. Choose the port and click **Upload**. If it fails, hold BOOT, tap RESET, release BOOT and try again.
4. Open the Serial Monitor at **115200**. The first line names the node, so you can check it is the right one.

A wrong board or a forgotten line stops the build with a message that says what to change.

## 3. First start

1. Heat new MQ sensors for 24 to 48 hours, and a new CO sensor for at least 5 minutes. Give a CO sensor that has been stored for a long time a full day.
2. Take the node to fresh air, away from cooking and exhaust, then **hold BOOT for 3 seconds** (or type `c` in the monitor). It measures clean air and saves it.
3. Wait for `clean-air calibration saved`. This takes up to 3 minutes after power on.

A brand-new node also calibrates itself on first power-up, so make sure that first start is in fresh air. The saved value survives restarts. Later starts are ready in 1 to 3 minutes, and until then the gas sensor reports nothing.

The monitor prints one line every 5 seconds:

| It shows | Meaning |
|---|---|
| `"lpg":null` with `"warm":1` | Heater warming up |
| `signal 0 mV ! no signal` | Gas sensor has no power or a loose wire |
| `signal too high in clean air` | Divider is wrong, or the air was not clean |
| `wifi no` | Wrong name or password, or a 5 GHz network |
| `hub no` | Wrong `HUB_HOST` or node password. Try the Pi's IP address |

## 4. Check the gas sensor

Do this in a ventilated place with no flame or spark nearby.

- **LPG:** release gas from an **unlit** lighter near the MQ-2 for a second or two. The buzzer should sound and the app should show the leak. It clears after 30 seconds of clean air.
- **Smoke and alcohol:** the MQ-2 also answers to these. Mount it low, near the cylinder and hose, because LPG sinks, and away from cooking smoke. It cannot say which gas it found, so treat every alarm as a leak.
- **CO:** never make carbon monoxide to test this. Use the Lab's "Geyser CO" situation for the demo, or a certified CO test gas.
- **Too sensitive or not enough:** `MQ2_AIR_FACTOR` in [config.h](nivas_node/config.h) is the datasheet's typical value. Change it only against a known gas concentration. A higher number makes the alarm later.

If a thermometer reads differently from one you trust, put the difference in `T_OFFSET` and `RH_OFFSET`.

ppm values from these sensors are approximate. Keep certified gas and CO alarms in place.

## 5. What happens next

The hub finds each node by itself. That room switches from simulated to real, the app marks it "Real node", and the Lab stops simulating that flat. Use any other flat for simulations.

| Test | Expected |
|---|---|
| Unplug a node | The app reports it offline in about 16 seconds |
| Pull a sensor wire | The app names that sensor within about 8 seconds |
| Turn off Wi-Fi, then test the MQ-2 | The kitchen buzzer still sounds |
| Alarm in one room | Every buzzer in the flat sounds: three beeps for gas, four for CO |

The node logic is tested on a computer, against the hub, with no board needed:

```bash
uv run python -m pytest tests/test_firmware.py
```

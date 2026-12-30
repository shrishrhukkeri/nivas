// Pins, wiring and calibration constants for each node. The wiring guide in README.md matches this file.
#pragma once
#if defined(NODE_LIVING) + defined(NODE_KITCHEN) + defined(NODE_BATHROOM) != 1
#error "Keep exactly one NODE_ line active at the top of nivas_node.ino"
#endif
#if defined(NODE_LIVING) && !CONFIG_IDF_TARGET_ESP32S3
#error "The living room node is an ESP32-S3: Tools > Board > ESP32S3 Dev Module"
#elif !defined(NODE_LIVING) && !CONFIG_IDF_TARGET_ESP32C3
#error "This node is an ESP32-C3: Tools > Board > ESP32C3 Dev Module"
#endif
#include "gas.h"
#include "node.h"

#if defined(NODE_LIVING)                   // ESP32-S3
constexpr Room ROOM = LIVING;
constexpr int PIN_GAS = 4, PIN_DHT = 5, PIN_RADAR = 6, PIN_RELAY = 7, PIN_BUZZER = 15, PIN_LED = -1, PIN_BUTTON = 0;
constexpr int PIN_MIC_WS = 11, PIN_MIC_SCK = 12, PIN_MIC_SD = 10;
constexpr gas::Kind GAS = gas::CO2;        // MQ-135
constexpr float GAS_VCC = 5000, GAS_DIVIDER = 3;       // 20k from AO to the pin, 10k from the pin to GND
#define MQTT_PASSWORD MQTT_PASSWORD_LIVING

#elif defined(NODE_KITCHEN)                // ESP32-C3
constexpr Room ROOM = KITCHEN;
constexpr int PIN_GAS = 3, PIN_DHT = 4, PIN_BUZZER = 5, PIN_LED = -1, PIN_BUTTON = 9;
constexpr gas::Kind GAS = gas::LPG;        // MQ-2
constexpr float GAS_VCC = 5000, GAS_DIVIDER = 3;       // 20k from AO to the pin, 10k from the pin to GND
#define MQTT_PASSWORD MQTT_PASSWORD_KITCHEN

#elif defined(NODE_BATHROOM)               // ESP32-C3
constexpr Room ROOM = BATHROOM;
constexpr int PIN_GAS = 3, PIN_DHT = 4, PIN_BUZZER = 5, PIN_LED = 6, PIN_BUTTON = 9;
constexpr gas::Kind GAS = gas::CO;         // Fermion MEMS CO
constexpr float GAS_VCC = 3300, GAS_DIVIDER = 1.5;     // 10k from AO to the pin, 20k from the pin to GND
#define MQTT_PASSWORD MQTT_PASSWORD_BATHROOM
#endif

constexpr bool RELAY_ON = LOW, BUZZER_ON = HIGH;       // most relay modules switch on LOW. Swap if yours is reversed
constexpr float T_OFFSET = 0, RH_OFFSET = 0;           // a known thermometer's reading minus this DHT11's
constexpr float MQ2_AIR_FACTOR = 9.83f;                // from the datasheet. See "Check the gas sensor" in README.md

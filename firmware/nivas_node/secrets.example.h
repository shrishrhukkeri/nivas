// Copy to secrets.h and fill in. secrets.h is never committed.
#pragma once
#define WIFI_SSID "your-wifi"            // 2.4 GHz: the ESP32 cannot join a 5 GHz network
#define WIFI_PASSWORD "your-password"
#define HUB_HOST "nivas.local"           // the Raspberry Pi's name, or its IP address
#define HUB_PORT 1883
#define UNIT "101"                       // the flat these nodes are in

// Printed by deploy/setup.sh, one per node
#define MQTT_PASSWORD_LIVING ""
#define MQTT_PASSWORD_KITCHEN ""
#define MQTT_PASSWORD_BATHROOM ""

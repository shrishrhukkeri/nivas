// NIVAS node. Senses one room, decides its own alarms, and reports to the hub over MQTT.
// The safety task never waits for Wi-Fi, the hub or a slow sensor.
//
// 1. Keep ONE of these three lines active: the node you are uploading now.
#define NODE_LIVING        // board: ESP32S3 Dev Module
//#define NODE_KITCHEN     // board: ESP32C3 Dev Module
//#define NODE_BATHROOM    // board: ESP32C3 Dev Module
//
// 2. Fill in secrets.h (Wi-Fi and hub).
// 3. Tools > USB CDC On Boot > Enabled, then Upload. Serial Monitor: 115200.
// Pins and wiring are in config.h and README.md.

#include <Arduino.h>
#include <DHT.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <mqtt_client.h>

#include "config.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy secrets.example.h to secrets.h and fill it in"
#endif
#ifdef NODE_LIVING
#include <driver/i2s_std.h>

#include "sound.h"
#endif

static Node node(ROOM);
static gas::Input input(GAS, GAS_VCC, GAS_DIVIDER, MQ6_AIR_FACTOR);
static DHT dht(PIN_DHT, DHT11);
static Preferences flash;
static Reading now;                         // guarded by `lock`, like node and input
static float raw_mv = 0;
static SemaphoreHandle_t lock;
static esp_mqtt_client_handle_t mqtt = nullptr;
static volatile bool connected = false, buzzing = false;
static String base, device;

struct Hold {                                // takes the lock for as long as it is in scope
  Hold() { xSemaphoreTake(lock, portMAX_DELAY); }
  ~Hold() { xSemaphoreGive(lock); }
};
static double seconds() { return esp_timer_get_time() / 1e6; }
#if ARDUINO_USB_CDC_ON_BOOT                  // boards differ in which USB port shows the messages, so use both
static void print(const char* s) { Serial.print(s); Serial0.print(s); }
static bool typed(char c) { return (Serial.available() && Serial.read() == c) || (Serial0.available() && Serial0.read() == c); }
#else
static void print(const char* s) { Serial.print(s); }
static bool typed(char c) { return Serial.available() && Serial.read() == c; }
#endif

// ---- Safety: gas, alarm and buzzer --------------------------------------------------------------------
static void safety_task(void*) {
  esp_task_wdt_add(nullptr);
  char msg[160];
  for (unsigned n = 0;; n++) {
    esp_task_wdt_reset();                    // a node that hangs restarts itself within 8 s
    const double t = seconds();
    bool sound, tell = false;
    if (n % 5 == 0) {
      uint32_t sum = 0;
      for (int i = 0; i < 64; i++) sum += analogReadMilliVolts(PIN_GAS);
      Hold h;
      raw_mv = sum / 64.f;
      now.gas = input.update(t, raw_mv, now.t, now.rh);
      now.warm = input.warming;
      tell = node.safety(now.gas, t);
      if (tell) node.alarm(msg, sizeof msg, now.gas);
    }
    {
      Hold h;
      sound = node.buzzer(t);
      if (PIN_LED >= 0) digitalWrite(PIN_LED, node.level() == l0::CRITICAL || sound);
    }
    buzzing = sound;
    digitalWrite(PIN_BUZZER, sound ? BUZZER_ON : !BUZZER_ON);
    if (tell && mqtt) esp_mqtt_client_enqueue(mqtt, (base + "alarm").c_str(), msg, 0, 1, 0, true);     // delivered even after a short Wi-Fi drop
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

// ---- Sound level (living room) ------------------------------------------------------------------------
#ifdef NODE_LIVING
static sound::Meter meter;
static void sound_task(void*) {
  i2s_chan_handle_t mic = nullptr;
  i2s_chan_config_t channel = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
  i2s_std_config_t c = {
      .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(sound::IN_RATE),
      .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO),       // left channel: L/R is tied to GND
      .gpio_cfg = {.mclk = I2S_GPIO_UNUSED, .bclk = gpio_num_t(PIN_MIC_SCK), .ws = gpio_num_t(PIN_MIC_WS), .dout = I2S_GPIO_UNUSED, .din = gpio_num_t(PIN_MIC_SD), .invert_flags = {}},
  };
  if (i2s_new_channel(&channel, nullptr, &mic) != ESP_OK || i2s_channel_init_std_mode(mic, &c) != ESP_OK || i2s_channel_enable(mic) != ESP_OK) {
    print("microphone could not start\n");
    vTaskDelete(nullptr);
  }
  static int32_t buf[256];
  double beeped = -1;
  int flat = 0;
  for (;;) {
    size_t got = 0;
    if (i2s_channel_read(mic, buf, sizeof buf, &got, 1000) != ESP_OK) got = 0;
    const double t = seconds();
    if (buzzing) beeped = t;
    bool same = true;                        // an unplugged microphone gives one constant value
    for (size_t i = 0; i < got / 4; i++) {
      same = same && buf[i] == buf[0];
      meter.feed(buf[i] / 65536.f, t, t - beeped < 0.25);
    }
    flat = same ? flat + 1 : 0;
    { Hold h; now.db = flat > 60 ? NAN : meter.db; }
    if (meter.ready) {
      if (connected) esp_mqtt_client_publish(mqtt, (base + "clip").c_str(), (const char*)meter.clip, sizeof meter.clip, 0, 0);
      meter.wipe();                          // nothing is kept on the node
    }
  }
}
#endif

// ---- Hub ------------------------------------------------------------------------------------------------
static void on_mqtt(void*, esp_event_base_t, int32_t id, void* data) {
  auto* e = static_cast<esp_mqtt_event_handle_t>(data);
  if (id == MQTT_EVENT_CONNECTED) {
    esp_mqtt_client_subscribe(mqtt, (base + "cmd").c_str(), 1);
    esp_mqtt_client_enqueue(mqtt, (base + "status").c_str(), "{\"online\":1}", 0, 1, 0, true);
    connected = true;
    print("hub connected\n");
  } else if (id == MQTT_EVENT_DISCONNECTED) {
    connected = false;
  } else if (id == MQTT_EVENT_DATA && e->current_data_offset == 0 && e->data_len == e->total_data_len) {
    char json[160];
    const int n = min(e->data_len, (int)sizeof json - 1);
    memcpy(json, e->data, n);
    json[n] = 0;
    Hold h;
    node.order(json, seconds());
#ifdef NODE_LIVING
    digitalWrite(PIN_RELAY, node.fan ? RELAY_ON : !RELAY_ON);
#endif
  }
}

/** Finds the hub and keeps the connection up. Called often; it never blocks for more than a moment. */
static void keep_connected(double t) {
  static double tried = -100, lost = 0;
  static String uri, will;
  if (connected) { lost = t; return; }
  if (WiFi.status() != WL_CONNECTED || t - tried < 10) return;
  tried = t;
  if (mqtt && t - lost < 30) return;         // the client is already retrying by itself
  String host = HUB_HOST;
  if (host.endsWith(".local")) {
    static bool started = MDNS.begin(device.c_str());
    const IPAddress ip = started ? MDNS.queryHost(host.substring(0, host.length() - 6), 1500) : IPAddress();
    if (ip == IPAddress()) { print("hub not found on this network yet\n"); return; }
    host = ip.toString();
  }
  uri = "mqtt://" + host + ":" + String(HUB_PORT);
  if (mqtt) { esp_mqtt_client_set_uri(mqtt, uri.c_str()); lost = t; return; }
  will = base + "status";
  esp_mqtt_client_config_t c = {};
  c.broker.address.uri = uri.c_str();
  c.credentials.client_id = device.c_str();
  c.credentials.username = device.c_str();
  c.credentials.authentication.password = MQTT_PASSWORD;
  c.session.keepalive = 10;
  c.session.last_will.topic = will.c_str();
  c.session.last_will.msg = "{\"online\":0}";
  c.session.last_will.qos = 1;
  c.network.reconnect_timeout_ms = 3000;
  c.buffer.size = 2048;
  esp_mqtt_client_handle_t made = esp_mqtt_client_init(&c);
  if (!made) return;
  esp_mqtt_client_register_event(made, MQTT_EVENT_ANY, on_mqtt, nullptr);
  mqtt = made;
  lost = t;
  esp_mqtt_client_start(made);
}

// ---- Setup and the slow jobs ------------------------------------------------------------------------------
void setup() {
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, !BUZZER_ON);
  if (PIN_LED >= 0) pinMode(PIN_LED, OUTPUT);
#ifdef NODE_LIVING
  digitalWrite(PIN_RELAY, !RELAY_ON);        // set before it becomes an output, so the fan never twitches at start
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_RADAR, INPUT_PULLDOWN);
#endif
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  Serial.begin(115200);
#if ARDUINO_USB_CDC_ON_BOOT
  Serial.setTxTimeoutMs(0);                  // never wait for a computer that is not there
  Serial0.begin(115200);
#endif
  lock = xSemaphoreCreateMutex();
  device = String("node-" UNIT "-") + room_name(ROOM);
  base = String("nivas/" UNIT "/") + room_name(ROOM) + "/";
  flash.begin("nivas");
  if (flash.getBytesLength("air") == sizeof input.base) flash.getBytes("air", &input.base, sizeof input.base);
  dht.begin();
  esp_task_wdt_config_t dog = {};
  dog.timeout_ms = 8000;
  dog.trigger_panic = true;
  if (esp_task_wdt_init(&dog) != ESP_OK) esp_task_wdt_reconfigure(&dog);   // Arduino may have started it already
  xTaskCreate(safety_task, "safety", 6144, nullptr, 10, nullptr);         // running before the network is even tried
#ifdef NODE_LIVING
  xTaskCreate(sound_task, "sound", 6144, nullptr, 4, nullptr);
#endif
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(device.c_str());
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  print(("\nNIVAS " + device + (input.base.air > 0 ? ": warming up\n" : ": first start, warming up. Keep this node in fresh air for 3 minutes\n")).c_str());
}

void loop() {
  static double tick = 0, dht_at = 0, shown = 0, pressed = 0, wifi_ok = 0;
  const double t = seconds();

  if (t - dht_at >= 2) {                     // a DHT11 needs a rest between readings
    dht_at = t;
    const float temp = dht.readTemperature(), rh = dht.readHumidity();
    Hold h;
    now.t = isnan(temp) ? NAN : temp + T_OFFSET;
    now.rh = isnan(rh) ? NAN : constrain(rh + RH_OFFSET, 1.f, 100.f);
  }

  if (WiFi.status() == WL_CONNECTED) wifi_ok = t;
  else if (t - wifi_ok > 30) { wifi_ok = t; WiFi.disconnect(); WiFi.begin(WIFI_SSID, WIFI_PASSWORD); }
  keep_connected(t);

  if (t - tick >= 1) {
    tick = t;
    char msg[240];
    gas::Baseline fresh;
    bool save;
    {
      Hold h;
#ifdef NODE_LIVING
      now.pir = digitalRead(PIN_RADAR);
#endif
      node.telemetry(msg, sizeof msg, now);
      save = input.save;
      input.save = false;
      fresh = input.base;
    }
    if (connected) esp_mqtt_client_enqueue(mqtt, (base + "telemetry").c_str(), msg, 0, 0, 0, true);
    if (save) { flash.putBytes("air", &fresh, sizeof fresh); print("clean-air calibration saved\n"); }
    if (t - shown >= 5) {
      shown = t;
      const char* trouble;
      float mv;
      { Hold h; trouble = input.trouble; mv = raw_mv; }
      char line[420];
      snprintf(line, sizeof line, "%s  signal %.0f mV  wifi %s  hub %s%s%s\n", msg, mv, WiFi.status() == WL_CONNECTED ? "ok" : "no", connected ? "ok" : "no", trouble ? "  ! " : "", trouble ? trouble : "");
      print(line);
    }
  }

  // Hold BOOT for 3 seconds, or send "c", to set clean air again. Do this only in fresh air.
  const bool down = digitalRead(PIN_BUTTON) == LOW;
  if (!down) pressed = t;
  if (typed('c') || (down && t - pressed >= 3 && t - pressed < 3.1)) {
    Hold h;
    input.recalibrate();
    print("calibrating to the air around the node now\n");
  }
  delay(20);
}

// What a node decides and says. No hardware calls here, so the same code is tested on a computer.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "l0.h"

enum Room { LIVING, KITCHEN, BATHROOM };
inline const char* room_name(Room r) { return r == LIVING ? "living" : r == KITCHEN ? "kitchen" : "bathroom"; }

struct Reading { float t = NAN, rh = NAN, gas = NAN, db = NAN; int pir = 0; bool warm = false; };

class Node {
 public:
  const Room room;
  bool fan = false, locked = false;
  uint32_t seq = 0;
  explicit Node(Room r) : room(r) {}

  l0::Level level() const { return room == KITCHEN ? lpg_.level : room == BATHROOM ? co_.level : l0::OK; }

  // Four times a second. True when the level changed and an alarm message should go out.
  bool safety(float gas, double t) {
    const l0::Level before = level();
    if (room == KITCHEN) lpg_.update(gas, t);
    if (room == BATHROOM) co_.update(gas, t);
    return level() != before;
  }

  int alarm(char* out, size_t n, float gas) const {
    return std::snprintf(out, n, "{\"hazard\":\"%s\",\"level\":\"%s\",\"value\":%.2f,\"seq\":%lu}", hazard(), l0::name(level()), std::isnan(gas) ? 0.f : gas, (unsigned long)seq);
  }

  // Once a second. A sensor that gives nothing is sent as null, so the hub can see it is missing.
  int telemetry(char* out, size_t n, const Reading& r) {
    char t[12], rh[12], gas[16], db[12];
    seq++;
    num(t, r.t, 1); num(rh, r.rh, 0); num(gas, r.gas, 2); num(db, r.db, 2);
    const char* warm = r.warm ? ",\"warm\":1" : "";
    if (room == LIVING)
      return std::snprintf(out, n, "{\"t\":%s,\"rh\":%s,\"co2\":%s,\"pir\":%d,\"db\":%s,\"seq\":%lu,\"hw\":1,\"lv\":{}%s}", t, rh, gas, r.pir, db, (unsigned long)seq, warm);
    return std::snprintf(out, n, "{\"t\":%s,\"rh\":%s,\"%s\":%s,\"seq\":%lu,\"hw\":1,\"lv\":{\"%s\":\"%s\"}%s}", t, rh, hazard(), gas, (unsigned long)seq, hazard(), l0::name(level()), warm);
  }

  // Orders from the hub. During a gas alarm the fan stays exactly as it is: no relay may click near a leak.
  void order(const char* json, double t) {
    int v;
    if (find(json, "lock", v)) locked = v;
    if (find(json, "fan", v) && !locked) fan = v;
    if (find(json, "buzz", v)) { remote_ = v; remote_until_ = t + 45; }     // the hub repeats it while the alarm lasts
  }

  // CO: four short beeps, then a pause. Gas: three long beeps. These are the standard alarm patterns.
  bool buzzer(double t) const {
    int kind = level() == l0::CRITICAL ? (room == BATHROOM ? 2 : 1) : t < remote_until_ ? remote_ : 0;
    if (kind == 2) { const double p = std::fmod(t, 5.8); return p < 0.8 && std::fmod(p, 0.2) < 0.1; }
    if (kind == 1) { const double p = std::fmod(t, 4.0); return p < 3.0 && std::fmod(p, 1.0) < 0.5; }
    return level() == l0::WARNING && std::fmod(t, 15) < 0.1;
  }

 private:
  const char* hazard() const { return room == KITCHEN ? "lpg" : "co"; }
  static void num(char* out, float v, int digits) { if (std::isnan(v)) std::strcpy(out, "null"); else std::snprintf(out, 12, "%.*f", digits, v); }
  static bool find(const char* json, const char* key, int& v) {
    char k[16];
    std::snprintf(k, sizeof k, "\"%s\"", key);
    const char* p = std::strstr(json, k);
    if (!p || !(p = std::strchr(p + std::strlen(k), ':'))) return false;
    char* end;
    const long x = std::strtol(p + 1, &end, 10);
    if (end == p + 1) return false;
    v = (int)x;
    return true;
  }

  l0::Channel co_ = l0::co(), lpg_ = l0::lpg();
  int remote_ = 0;
  double remote_until_ = -1;
};

// Hard safety limits. The same logic as nivas/l0.py: tests/test_firmware.py runs both side by side.
#pragma once
#include <cmath>
#include <cstdint>

namespace l0 {
constexpr float CO_CRITICAL = 100, CO_WARNING = 35, CO_WARNING_S = 300, CO_CLEAR = 30;
constexpr float LPG_CRITICAL = 2000, LPG_WARNING = 800, LPG_WARNING_S = 10, LPG_CLEAR = 600;
constexpr int LPG_SAMPLES = 3;
constexpr float CLEAR_S = 30;

enum Level : uint8_t { OK, WARNING, CRITICAL };
inline const char* name(Level l) { return l == CRITICAL ? "critical" : l == WARNING ? "warning" : "ok"; }

// One gas channel. Goes up at once, comes down only after CLEAR_S below the clear level.
class Channel {
 public:
  Level level = OK;
  Channel(float critical, float warning, float warning_s, float clear, int samples)
      : critical_(critical), warning_(warning), warning_s_(warning_s), clear_(clear), samples_(samples) {}

  Level update(float value, double t) {
    if (std::isnan(value)) return level;               // a silent sensor never ends an alarm
    n_ = value >= critical_ ? (n_ < 1000 ? n_ + 1 : n_) : 0;
    if (value >= warning_) { if (warn_since_ < 0) warn_since_ = t; } else warn_since_ = -1;
    if (n_ >= samples_) level = CRITICAL;
    else if (level == OK && warn_since_ >= 0 && t - warn_since_ >= warning_s_) level = WARNING;
    if (value < clear_) {
      if (clear_since_ < 0) clear_since_ = t;
      if (level != OK && t - clear_since_ >= CLEAR_S) level = OK;
    } else clear_since_ = -1;
    return level;
  }

 private:
  float critical_, warning_, warning_s_, clear_;
  int samples_, n_ = 0;
  double warn_since_ = -1, clear_since_ = -1;
};

inline Channel co() { return Channel(CO_CRITICAL, CO_WARNING, CO_WARNING_S, CO_CLEAR, 1); }
inline Channel lpg() { return Channel(LPG_CRITICAL, LPG_WARNING, LPG_WARNING_S, LPG_CLEAR, LPG_SAMPLES); }
}  // namespace l0

// Loudness, and a 1.5 s clip when something is very loud. There is no recording: the clip lives in memory,
// goes to the hub in this building once, and is wiped.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

namespace sound {
constexpr int IN_RATE = 16000, RATE = 8000, FRAME = RATE / 8, CLIP = RATE * 3 / 2, AFTER = 9;     // 125 ms frames
constexpr float OFFSET_DB = 120, LOUD_DB = 80, GAP_S = 3;       // INMP441: -26 dBFS at 94 dB SPL. LOUD_DB as in hub.py

class Meter {
 public:
  float db = NAN;                 // average over the last second
  int16_t clip[CLIP];
  bool ready = false;             // a clip is waiting. Call wipe() once it is sent

  // One 16 kHz sample, already scaled to 16 bits. mute: our own buzzer is sounding.
  void feed(float x, double t, bool mute) {
    const float y = x - last_ + 0.976f * high_;       // removes the microphone's offset and rumble below 60 Hz
    last_ = x; high_ = y;
    if (!(odd_ = !odd_)) {
      const float v = std::fmax(-32768.f, std::fmin(32767.f, (y + half_) / 2));
      ring_[at_] = (int16_t)std::lround(v);
      at_ = (at_ + 1) % CLIP;
      sum_ += v * v;
      if (mute) muted_ = true;
      if (++n_ == FRAME) frame(t);
    } else half_ = y;
  }

  void wipe() { std::memset(clip, 0, sizeof clip); ready = false; }

 private:
  void frame(double t) {
    const float power = sum_ / FRAME, level = to_db(power);
    if (!muted_) { total_ += power; good_++; }
    if (++frames_ == 8) {
      if (good_) db = to_db(total_ / good_);
      frames_ = good_ = 0; total_ = 0;
    }
    if (wait_ > 0 && --wait_ == 0 && !ready) {
      for (int i = 0; i < CLIP; i++) clip[i] = ring_[(at_ + i) % CLIP];
      ready = true;
      sent_ = t;
    }
    if (!muted_ && level >= LOUD_DB && wait_ == 0 && !ready && t - sent_ >= GAP_S) wait_ = AFTER;
    sum_ = 0; n_ = 0; muted_ = false;
  }
  static float to_db(float power) { return 10 * std::log10(power / 1073741824.f + 1e-12f) + OFFSET_DB; }

  int16_t ring_[CLIP] = {};
  float last_ = 0, high_ = 0, half_ = 0, sum_ = 0, total_ = 0;
  int at_ = 0, n_ = 0, frames_ = 0, good_ = 0, wait_ = 0;
  bool odd_ = false, muted_ = false;
  double sent_ = -1e9;
};
}  // namespace sound

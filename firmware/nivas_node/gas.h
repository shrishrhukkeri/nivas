// From millivolts to ppm: warm-up, clean-air calibration and conversion for the three gas sensors.
// Every sensor here is a heated resistor above a load resistor, so Rs/RL = (Vcc - V) / V. Dividing by the
// same figure in clean air cancels the load resistor and most of the difference between two modules.
#pragma once
#include <algorithm>
#include <cmath>

#include "l0.h"

namespace gas {
enum Kind { LPG, CO, CO2 };
constexpr float FRESH_CO2 = 425, ADC_FULL_MV = 2400;    // the ESP32-C3 reads reliably up to about 2.5 V
constexpr double WARM_MIN_S = 60, WARM_MAX_S = 180;

// MQ-2 datasheet, LPG line of Fig. 1: Rs/R0 is about 1.6 at 200 ppm, 0.78 at 1000 and 0.27 at 10000. Clean air is about 9.8.
// It answers to other fuel gases, alcohol and smoke as well, and shows them all as LPG.
inline float lpg_ppm(float ratio, float air_factor = 9.83f) { return std::min(10000.f, 574.25f * std::pow(air_factor * ratio, -2.222f)); }

// Fermion MEMS CO: the maker guarantees one point, resistance at least 3 times lower at 150 ppm. Reading that
// minimum as exact makes any error an early alarm. Below 150 ppm a straight line also errs on the early side.
inline float co_ppm(float ratio) {
  const float x = (1 / ratio - 1) / 2;
  return x <= 0 ? 0 : std::min(5000.f, 150 * (x <= 1 ? x : std::pow(x, 1.43f)));
}

// MQ-135: published CO2 curve, anchored to fresh air, corrected for temperature and humidity.
inline float climate(float t, float rh) { return 0.00035f * t * t - 0.02718f * t + 1.39538f - (rh - 33) * 0.0018f; }
inline float co2_ppm(float ratio) { return std::min(10000.f, FRESH_CO2 * std::pow(ratio, -2.769f)); }

struct Baseline { float air = 0, mv = 0, t = 25, rh = 50; };   // clean air, kept in flash. air = 0: not calibrated

class Input {
 public:
  Baseline base;
  bool warming = true, save = false;                  // save: the baseline changed and should be stored
  const char* trouble = nullptr;                      // shown on the serial monitor

  // vcc: sensor supply in mV. divider: sensor volts per ADC volt.
  Input(Kind kind, float vcc, float divider, float air_factor = 9.83f) : kind_(kind), vcc_(vcc), k_(divider), factor_(air_factor) {}

  void recalibrate() { wanted_ = true; }

  // Call four times a second. NAN means "do not trust this sensor now", and the node then sends null.
  float update(double t, float mv, float temp, float rh) {
    if (!std::isnan(temp) && !std::isnan(rh)) { t_ = temp; rh_ = rh; }
    if (mv < std::max(5.f, 0.3f * base.mv)) {         // far below clean air is impossible, so the wire is off
      start_ = -1; n_ = 0; sum_ = 0; count_ = 0; warming = false; smooth_ = NAN;
      trouble = "no signal: check the sensor's power and wiring";
      return NAN;
    }
    if (start_ < 0) { start_ = second_ = t; warming = true; trouble = nullptr; }     // power (back) on: the heater is cold
    sum_ += mv; count_++;
    if (t - second_ >= 1) {
      ring_[n_++ % 20] = sum_ / count_;
      sum_ = 0; count_ = 0; second_ = t;
    }
    const double age = t - start_;
    if (warming && base.air > 0 && ((age >= WARM_MIN_S && spread() < 0.02f) || age >= WARM_MAX_S)) warming = false;
    if ((base.air <= 0 || wanted_) && age >= WARM_MAX_S && spread() < 0.10f) calibrate();
    if (warming || base.air <= 0) return NAN;
    float ppm = convert(mv);
    if (kind_ != CO2) return ppm;
    if (ppm < 410) {                                  // outdoor air is the lowest there is, so the baseline has drifted
      base.air *= 1.0005f;
      if (base.air > saved_ * 1.02f) { saved_ = base.air; save = true; }
    }
    smooth_ = std::isnan(smooth_) ? ppm : smooth_ + 0.1f * (ppm - smooth_);
    return smooth_;
  }

  float convert(float mv) const {
    const float ratio = load(mv) / base.air;
    return kind_ == LPG ? lpg_ppm(ratio, factor_) : kind_ == CO ? co_ppm(ratio) : co2_ppm(ratio / climate(t_, rh_) * climate(base.t, base.rh));
  }

 private:
  float load(float mv) const { const float v = std::min(std::max(mv * k_, 1.f), vcc_ - 1); return (vcc_ - v) / v; }

  float mean() const { float s = 0; for (float v : ring_) s += v; return s / 20; }
  float spread() const {
    if (n_ < 20) return 1;
    return (*std::max_element(ring_, ring_ + 20) - *std::min_element(ring_, ring_ + 20)) / mean();
  }

  void calibrate() {
    const Baseline before = base;
    base = {load(mean()), mean(), t_, rh_};
    wanted_ = false;
    warming = false;
    // The highest reading this wiring can show, even with a weak supply, must be well past the alarm level,
    // or the alarm could never sound.
    const float top = convert(std::min(ADC_FULL_MV, 0.92f * vcc_ / k_)), need = 1.5f * (kind_ == LPG ? l0::LPG_CRITICAL : kind_ == CO ? l0::CO_CRITICAL : 2000);
    if (base.mv < 8 || top < need) {
      trouble = base.mv < 8 ? "clean-air signal too weak: check the sensor's supply" : "signal too high in clean air: check the divider, then recalibrate in fresh air";
      base = before;
      return;
    }
    trouble = nullptr;
    saved_ = base.air;
    save = true;
  }

  Kind kind_;
  float vcc_, k_, factor_, ring_[20] = {}, sum_ = 0, t_ = 25, rh_ = 50, smooth_ = NAN, saved_ = 1e9f;
  int count_ = 0;
  unsigned n_ = 0;
  double start_ = -1, second_ = 0;
  bool wanted_ = false;
};
}  // namespace gas

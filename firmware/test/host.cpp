// Runs the node's own code on a computer, for tests/test_firmware.py. Not part of the firmware.
#include <cstdio>
#include <cstring>
#include <memory>

#include "../nivas_node/gas.h"
#include "../nivas_node/node.h"
#include "../nivas_node/sound.h"

int main(int argc, char** argv) {
  const char* mode = argc > 1 ? argv[1] : "";
  if (!std::strcmp(mode, "l0")) {
    auto c = !std::strcmp(argv[2], "co") ? l0::co() : l0::lpg();
    double t; float v;
    while (std::scanf("%lf %f", &t, &v) == 2) std::puts(l0::name(c.update(v, t)));
  } else if (!std::strcmp(mode, "node")) {              // lines: S t mv temp rh pir db | O t json
    const Room room = !std::strcmp(argv[2], "kitchen") ? KITCHEN : !std::strcmp(argv[2], "bathroom") ? BATHROOM : LIVING;
    Node node(room);
    gas::Input in = room == KITCHEN ? gas::Input(gas::LPG, 5000, 3) : room == BATHROOM ? gas::Input(gas::CO, 3300, 1.5f) : gas::Input(gas::CO2, 5000, 3);
    char line[400], msg[400];
    double said = -1;
    while (std::fgets(line, sizeof line, stdin)) {
      double t; float mv; Reading r; int used = 0;
      if (line[0] == 'O') { std::sscanf(line, "O %lf %n", &t, &used); node.order(line + used, t); std::printf("fan %d %d\n", node.fan, node.locked); continue; }
      if (line[0] == 'C') { in.recalibrate(); continue; }
      if (line[0] == 'B') { std::sscanf(line, "B %f %f", &in.base.air, &in.base.mv); continue; }     // clean air from flash
      std::sscanf(line, "S %lf %f %f %f %d %f", &t, &mv, &r.t, &r.rh, &r.pir, &r.db);
      r.gas = in.update(t, mv, r.t, r.rh);
      r.warm = in.warming;
      if (node.safety(r.gas, t)) { node.alarm(msg, sizeof msg, r.gas); std::printf("alarm %.2f %s\n", t, msg); }
      if (t - said >= 1) { said = t; node.telemetry(msg, sizeof msg, r); std::printf("telemetry %.2f %s\n", t, msg); }
      if (node.buzzer(t)) std::printf("buzz %.2f\n", t);
    }
  } else if (!std::strcmp(mode, "sound")) {             // 16 kHz 16-bit audio in, "db ..." lines and any clip as hex out
    auto m = std::make_unique<sound::Meter>();
    int16_t s; long n = 0;
    while (std::fread(&s, 2, 1, stdin) == 1) {
      m->feed(s, n++ / double(sound::IN_RATE), argc > 2);
      if (n % sound::IN_RATE == 0) std::printf("db %.2f\n", m->db);
      if (m->ready) { std::printf("clip "); for (int16_t v : m->clip) std::printf("%04x", (uint16_t)v); std::puts(""); m->wipe(); }
    }
  }
}

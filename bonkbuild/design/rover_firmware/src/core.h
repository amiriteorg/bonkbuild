// Drive control for a two-wheeled rover. No hardware in here: the same file runs on the controller and in the simulator test.
#pragma once
#include <cstdint>

struct Config {
  float counts_per_turn;  // quadrature counts for one turn of the wheel
  float wheel_radius_m;
  float track_m;
  float full_speed;       // rad/s of the wheel at full voltage, no load
  float max_mps;          // the most we let anyone ask for
  float max_turn;         // rad/s
};

enum Fault : uint8_t { OK = 0, STALLED = 1, WRONG_WAY = 2 };

struct State {
  float left, right;      // motor drive, -1 to 1
  float x, y, heading;    // m, m, rad since the last reset
  float v, w;             // measured m/s and rad/s
  uint8_t fault;
  bool stopped;           // no fresh command, or a fault
};

class Drive {
 public:
  explicit Drive(const Config& c) : c_(c) { reset(); }
  void reset();
  void command(float v, float w, uint32_t now_ms);  // also clears a fault once it asks for zero
  void test(int side, uint32_t now_ms);             // turn one wheel slowly for a second; 0 left, 1 right
  const State& step(int32_t left_counts, int32_t right_counts, uint32_t now_ms);

 private:
  struct Wheel { float sum, speed, out; uint32_t stuck_since, wrong_since; int32_t last; };
  float drive(Wheel& w, float want, float dt, uint32_t now);
  Config c_;
  State s_;
  Wheel wheel_[2];
  float v_, w_, ramp_v_, ramp_w_;
  uint32_t last_command_, last_step_, test_until_;
  int test_side_;
  bool started_, commanded_;
};

// One step of a quadrature decoder: previous and new two-bit state (A << 1 | B). Returns -1, 0 or 1.
int8_t quadrature(uint8_t before, uint8_t after);

// "V 0.20 -0.50", "S" stop, "R" zero the odometry, "T L" or "T R" test a wheel. Anything else changes nothing.
bool obey(Drive& d, const char* line, uint32_t now_ms);

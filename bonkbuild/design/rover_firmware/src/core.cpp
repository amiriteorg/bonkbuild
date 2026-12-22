#include "core.h"

#include <cmath>
#include <cstdlib>

namespace {
const uint32_t COMMAND_LIFE_MS = 500;  // silence longer than this stops the robot
const uint32_t FAULT_AFTER_MS = 600;
const float ACCEL = 1.0f, TURN_ACCEL = 8.0f;  // m/s2, rad/s2
const float KP = 0.6f, KI = 6.0f;             // on speed as a share of full speed
const float PI_F = 3.14159265f;

float clamp(float v, float top) { return v > top ? top : v < -top ? -top : v; }
float toward(float from, float to, float most) { return from + clamp(to - from, most); }
bool number(const char*& p, float& out) {
  char* end;
  out = strtof(p, &end);
  if (end == p || !std::isfinite(out)) return false;
  p = end;
  return true;
}
}  // namespace

void Drive::reset() {
  s_ = State{};
  s_.stopped = true;
  wheel_[0] = wheel_[1] = Wheel{};
  v_ = w_ = ramp_v_ = ramp_w_ = 0;
  last_command_ = last_step_ = test_until_ = 0;
  test_side_ = 0;
  started_ = commanded_ = false;
}

void Drive::command(float v, float w, uint32_t now) {
  if (!std::isfinite(v) || !std::isfinite(w)) return;
  if (v == 0 && w == 0) s_.fault = OK;
  v_ = clamp(v, c_.max_mps);
  w_ = clamp(w, c_.max_turn);
  last_command_ = now;
  commanded_ = true;
  test_until_ = now;
}

void Drive::test(int side, uint32_t now) {
  command(0, 0, now);
  test_side_ = side;
  test_until_ = now + 1000;
}

float Drive::drive(Wheel& w, float want, float dt, uint32_t now) {
  float share = want / c_.full_speed, off = (want - w.speed) / c_.full_speed;
  if (want == 0 && std::fabs(w.speed) < 0.02f * c_.full_speed) {
    w.sum = w.out = 0;
    w.stuck_since = w.wrong_since = now;
    return 0;
  }
  float sum = w.sum + KI * off * dt, out = share + KP * off + sum;
  if (std::fabs(out) < 1 || out * off < 0) w.sum = clamp(sum, 1);  // stop adding up while the motor can't do more
  w.out = clamp(share + KP * off + w.sum, 1);
  if (std::fabs(w.out) < 0.5f || std::fabs(w.speed) > 0.03f * c_.full_speed) w.stuck_since = now;
  if (w.out * w.speed >= 0 || std::fabs(w.out) < 0.3f || std::fabs(w.speed) < 0.1f * c_.full_speed) w.wrong_since = now;
  if (now - w.stuck_since > FAULT_AFTER_MS) s_.fault = STALLED;
  if (now - w.wrong_since > FAULT_AFTER_MS / 3) s_.fault = WRONG_WAY;
  return w.out;
}

const State& Drive::step(int32_t left, int32_t right, uint32_t now) {
  int32_t counts[2] = {left, right};
  if (!started_) {
    for (int i = 0; i < 2; i++) wheel_[i].last = counts[i], wheel_[i].stuck_since = wheel_[i].wrong_since = now;
    last_step_ = now;
    started_ = true;
    return s_;
  }
  float dt = (now - last_step_) / 1000.0f;
  if (dt <= 0) return s_;
  last_step_ = now;

  float turned[2];
  for (int i = 0; i < 2; i++) {
    // Unsigned subtraction, so the counter may wrap around.
    turned[i] = (int32_t)((uint32_t)counts[i] - (uint32_t)wheel_[i].last) * 2 * PI_F / c_.counts_per_turn;
    wheel_[i].last = counts[i];
    wheel_[i].speed += (turned[i] / dt - wheel_[i].speed) * (dt / (dt + 0.02f));
  }
  float ahead = (turned[0] + turned[1]) / 2 * c_.wheel_radius_m, turn = (turned[1] - turned[0]) * c_.wheel_radius_m / c_.track_m;
  s_.x += ahead * std::cos(s_.heading + turn / 2);
  s_.y += ahead * std::sin(s_.heading + turn / 2);
  s_.heading = std::remainder(s_.heading + turn, 2 * PI_F);
  s_.v = (wheel_[0].speed + wheel_[1].speed) / 2 * c_.wheel_radius_m;
  s_.w = (wheel_[1].speed - wheel_[0].speed) * c_.wheel_radius_m / c_.track_m;

  if ((int32_t)(test_until_ - now) > 0 && !s_.fault) {
    s_.left = test_side_ == 0 ? 0.25f : 0;
    s_.right = test_side_ == 1 ? 0.25f : 0;
    s_.stopped = false;
    return s_;
  }
  bool fresh = commanded_ && now - last_command_ <= COMMAND_LIFE_MS;
  ramp_v_ = toward(ramp_v_, fresh ? v_ : 0, (fresh ? 1 : 2) * ACCEL * dt);
  ramp_w_ = toward(ramp_w_, fresh ? w_ : 0, (fresh ? 1 : 2) * TURN_ACCEL * dt);
  if (s_.fault) {
    s_.left = s_.right = ramp_v_ = ramp_w_ = 0;
    wheel_[0].sum = wheel_[1].sum = 0;
    for (auto& w : wheel_) w.stuck_since = w.wrong_since = now;
    s_.stopped = true;
    return s_;
  }
  s_.left = drive(wheel_[0], (ramp_v_ - ramp_w_ * c_.track_m / 2) / c_.wheel_radius_m, dt, now);
  s_.right = drive(wheel_[1], (ramp_v_ + ramp_w_ * c_.track_m / 2) / c_.wheel_radius_m, dt, now);
  if (s_.fault) s_.left = s_.right = 0;
  s_.stopped = !fresh || s_.fault;
  return s_;
}

int8_t quadrature(uint8_t before, uint8_t after) {
  static const int8_t table[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
  return table[(before & 3) << 2 | (after & 3)];
}

bool obey(Drive& d, const char* line, uint32_t now) {
  const char* p = line + 1;
  float v, w;
  switch (line[0]) {
    case 'V':
      if (!number(p, v) || !number(p, w)) return false;
      while (*p == ' ' || *p == '\r' || *p == '\n') p++;
      if (*p) return false;
      d.command(v, w, now);
      return true;
    case 'S': d.command(0, 0, now); return true;
    case 'R': d.reset(); return true;
    case 'T':
      if (line[1] != ' ' || (line[2] != 'L' && line[2] != 'R')) return false;
      d.test(line[2] == 'R', now);
      return true;
  }
  return false;
}

// Everything that touches a pin or the network. The driving itself is in core.cpp.
//
// Port 4210, UDP: commands in, state out to whoever spoke last ("O x y heading v w fault left_counts right_counts").
// Port 20108, TCP: the lidar's serial port, passed through byte for byte for sllidar_ros2 on a computer.
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

#include "config.h"
#include "core.h"
#include "local.h"

static Drive drive(ROVER);
static WiFiUDP udp;
static WiFiServer lidar(20108);
static WiFiClient client;
static volatile int32_t counts[2];
static volatile uint8_t before[2];

static uint8_t pins(int side) {
  return side ? digitalRead(PIN_ENC_RA) << 1 | digitalRead(PIN_ENC_RB) : digitalRead(PIN_ENC_LA) << 1 | digitalRead(PIN_ENC_LB);
}
static void edge(int side) {
  uint8_t now = pins(side);
  counts[side] += quadrature(before[side], now);
  before[side] = now;
}
static void left_edge() { edge(0); }
static void right_edge() { edge(1); }

static void motor(int in1, int in2, int pwm, float drive_share) {
  digitalWrite(in1, drive_share > 0);
  digitalWrite(in2, drive_share < 0);
  analogWrite(pwm, (int)(fabsf(drive_share) * 1023));
}

void setup() {
  for (int p : {PIN_MOTOR_AIN1, PIN_MOTOR_AIN2, PIN_MOTOR_BIN1, PIN_MOTOR_BIN2, PIN_MOTOR_PWMA, PIN_MOTOR_PWMB}) {
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  analogWriteFreq(20000);  // above hearing, well under the driver's 100 kHz
  analogWriteRange(1023);
  for (int p : {PIN_ENC_LA, PIN_ENC_LB, PIN_ENC_RA, PIN_ENC_RB}) pinMode(p, INPUT_PULLUP);
  before[0] = pins(0), before[1] = pins(1);
  for (int p : {PIN_ENC_LA, PIN_ENC_LB}) attachInterrupt(digitalPinToInterrupt(p), left_edge, CHANGE);
  for (int p : {PIN_ENC_RA, PIN_ENC_RB}) attachInterrupt(digitalPinToInterrupt(p), right_edge, CHANGE);

  Serial.begin(115200);
  Serial1.setTX(PIN_LIDAR_TX);
  Serial1.setRX(PIN_LIDAR_RX);
  Serial1.setFIFOSize(2048);
  Serial1.begin(LIDAR_BAUD);

  WiFi.mode(WIFI_STA);
  WiFi.setHostname("romi");
  WiFi.beginNoBlock(WIFI_NAME, WIFI_PASSWORD);  // drive control must not wait for the network
  udp.begin(4210);
  lidar.begin();
  rp2040.wdt_begin(1000);  // a hung program restarts, and the motors are off until a new command
}

static void lidar_bridge() {
  if (!client || !client.connected()) {
    client = lidar.accept();
    if (client) client.setNoDelay(true), client.setTimeout(100);  // a stalled computer may cost 0.1 s, not the watchdog
  }
  uint8_t buf[256];
  int n = Serial1.available();
  if (n > 0) {
    n = Serial1.readBytes(buf, min(n, (int)sizeof buf));
    if (client && client.connected()) client.write(buf, n);
  }
  while (client && client.available() && Serial1.availableForWrite()) Serial1.write(client.read());
}

void loop() {
  static uint32_t next_step, next_word;
  static char line[64];
  rp2040.wdt_reset();
  uint32_t now = millis();

  if (int n = udp.parsePacket()) {
    n = udp.read(line, sizeof line - 1);
    line[n > 0 ? n : 0] = 0;
    obey(drive, line, now);
  }
  if ((int32_t)(now - next_step) >= 0) {
    next_step = now + 10;
    noInterrupts();
    int32_t l = LEFT_ENCODER * counts[0], r = RIGHT_ENCODER * counts[1];
    interrupts();
    const State& s = drive.step(l, r, now);
    motor(PIN_MOTOR_AIN1, PIN_MOTOR_AIN2, PIN_MOTOR_PWMA, LEFT_MOTOR * s.left);
    motor(PIN_MOTOR_BIN1, PIN_MOTOR_BIN2, PIN_MOTOR_PWMB, RIGHT_MOTOR * s.right);
    if ((int32_t)(now - next_word) >= 0) {
      next_word = now + 50;
      snprintf(line, sizeof line, "O %.3f %.3f %.4f %.3f %.3f %u %ld %ld\n", s.x, s.y, s.heading, s.v, s.w, s.fault, (long)l, (long)r);
      if (udp.remotePort() && udp.beginPacket(udp.remoteIP(), udp.remotePort())) {
        udp.write((const uint8_t*)line, strlen(line));
        udp.endPacket();
      }
      Serial.print(line);
    }
  }
  lidar_bridge();
}

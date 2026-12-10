// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// brainpuppet から USB で届く命令でサーボと LED を動かす Arduino スケッチ。
//   "S<番号>:<角度>"  … サーボ(番号 0〜3 → ピン 9, 10, 11, 6)
//   "D<ピン>:<0か1>"  … そのピンをオン/オフ
//   "H"               … 生きてるよ(PC から 0.5 秒ごとに届く)
//   "STOP"            … 止まれ: サーボの力を抜き、オンにしたピンをオフにする
// PC からの命令が 1.5 秒届かなければ、自分で STOP と同じことをします(PC やケーブルが止まったとき用)。
#include <Servo.h>

const int SERVO_PINS[] = {9, 10, 11, 6};
const int N_SERVOS = sizeof(SERVO_PINS) / sizeof(SERVO_PINS[0]);
const unsigned long TIMEOUT_MS = 1500;
Servo servos[N_SERVOS];
bool attached[N_SERVOS];
bool pinOn[20];
String line;
unsigned long lastMessage = 0;
bool stopped = true;

void setup() {
  Serial.begin(115200);
  line.reserve(32);
}

void stopAll() {
  for (int i = 0; i < N_SERVOS; i++) if (attached[i]) { servos[i].detach(); attached[i] = false; }
  for (int p = 0; p < 20; p++) if (pinOn[p]) { digitalWrite(p, LOW); pinOn[p] = false; }
  stopped = true;
}

void handle(const String& cmd) {
  lastMessage = millis();
  if (cmd == "H") return;
  if (cmd == "STOP") { stopAll(); return; }
  int colon = cmd.indexOf(':');
  if (colon < 2) return;
  int target = cmd.substring(1, colon).toInt();
  int value = cmd.substring(colon + 1).toInt();
  if (cmd[0] == 'S' && target >= 0 && target < N_SERVOS) {
    if (!attached[target]) { servos[target].attach(SERVO_PINS[target]); attached[target] = true; }
    servos[target].write(constrain(value, 0, 180));
    stopped = false;
  } else if (cmd[0] == 'D' && target >= 0 && target < 20) {
    pinMode(target, OUTPUT);
    digitalWrite(target, value ? HIGH : LOW);
    pinOn[target] = value != 0;
    stopped = false;
  }
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { line.trim(); handle(line); line = ""; }
    else if (line.length() < 31) line += c;
  }
  if (!stopped && millis() - lastMessage > TIMEOUT_MS) stopAll();
}

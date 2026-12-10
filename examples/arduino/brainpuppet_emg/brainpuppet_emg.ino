// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// brainpuppet の筋電セット用 Arduino スケッチ(Arduino Uno / Nano など)。
//
// ・A0 = 左腕、A1 = 右腕 の筋電センサーを 1 秒に 500 回読み、USB で PC に送ります。
//     送る行: "E,<A0>,<A1>"(0〜1023)。起動したときに "BP EMG 2 500 raw" を 1 回送ります。
// ・同時に、PC から届く命令でサーボと LED を動かします(brainpuppet_servo と同じ命令):
//     "S<番号>:<角度>"  … サーボ(番号 0〜3 → ピン 9, 10, 11, 6)
//     "D<ピン>:<0か1>"  … そのピンをオン/オフ
//     "H"               … 生きてるよ(PC から 0.5 秒ごとに届く)
//     "STOP"            … 止まれ: サーボの力を抜き、オンにしたピンをオフにする
//   PC からの命令が 1.5 秒届かなければ、自分で STOP と同じことをします。
//   (サーボを使わず、筋電を読むだけでも動きます)
//
// 筋電センサーの出力に合わせて、下の SIGNAL を選んでください:
//   "raw" … 生の波形(MyoWare の RAW 端子など)
//   "env" … 力の大きさにならした値(MyoWare 2.0 の ENV 端子、Grove EMG Detector)
// PC 側(brainpuppet)は、起動時の知らせを見て自動で合わせます。
#include <Servo.h>

#define SIGNAL "raw"
// センサーが 1 個(左腕だけ)のときは false にする。右腕(A1)は 0 を送り、勝手に反応しないようにする
const bool RIGHT_ARM = true;
const int EMG_PINS[] = {A0, A1};
const int N_EMG = sizeof(EMG_PINS) / sizeof(EMG_PINS[0]);
const unsigned long RATE_HZ = 500;
const unsigned long PERIOD_US = 1000000UL / RATE_HZ;

const int SERVO_PINS[] = {9, 10, 11, 6};
const int N_SERVOS = sizeof(SERVO_PINS) / sizeof(SERVO_PINS[0]);
const unsigned long TIMEOUT_MS = 1500;
Servo servos[N_SERVOS];
bool attached[N_SERVOS];
bool pinOn[20];
char line[32];
int lineLen = 0;
unsigned long lastMessage = 0;
unsigned long nextSample = 0;
unsigned long lastHello = 0;
bool stopped = true;

void hello() {
  Serial.print("BP EMG ");
  Serial.print(N_EMG);
  Serial.print(' ');
  Serial.print(RATE_HZ);
  Serial.print(' ');
  Serial.println(SIGNAL);
}

void setup() {
  Serial.begin(115200);   // 500 回 × 約 10 文字 = 毎秒 5000 文字。115200 なら余裕があります
  hello();
  nextSample = micros();
}

void stopAll() {
  for (int i = 0; i < N_SERVOS; i++) if (attached[i]) { servos[i].detach(); attached[i] = false; }
  for (int p = 0; p < 20; p++) if (pinOn[p]) { digitalWrite(p, LOW); pinOn[p] = false; }
  stopped = true;
}

void handle(const char* cmd) {
  lastMessage = millis();
  if (strcmp(cmd, "H") == 0) return;
  if (strcmp(cmd, "STOP") == 0) { stopAll(); return; }
  const char* colon = strchr(cmd, ':');
  if (colon == NULL || colon - cmd < 2) return;
  int target = atoi(cmd + 1);
  int value = atoi(colon + 1);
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

void readCommands() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (lineLen > 0) { line[lineLen] = '\0'; handle(line); lineLen = 0; }
    } else if (lineLen < (int)sizeof(line) - 1) {
      line[lineLen++] = c;
    }
  }
}

void loop() {
  unsigned long now = micros();
  if ((long)(now - nextSample) >= 0) {
    nextSample += PERIOD_US;
    if ((long)(now - nextSample) > (long)(PERIOD_US * 50)) nextSample = now + PERIOD_US;  // 大きく遅れたら追いかけない
    Serial.print('E');
    for (int i = 0; i < N_EMG; i++) {
      Serial.print(',');
      Serial.print((i == 1 && !RIGHT_ARM) ? 0 : analogRead(EMG_PINS[i]));
    }
    Serial.print('\n');
  }
  readCommands();
  if (!stopped && millis() - lastMessage > TIMEOUT_MS) stopAll();
  if (millis() - lastHello > 5000) { lastHello = millis(); hello(); }   // 途中から PC がつないでもわかるように
}

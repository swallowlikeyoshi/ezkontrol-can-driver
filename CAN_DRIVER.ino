// EZkontrol MCU 제어 VCU 브리지 (Arduino Uno + Keyestudio CAN Shield / MCP2515)
// 프로토콜: EZkontrol-CANBUS-MCU-to-VCU.pdf V1.0
#include <SPI.h>
#include <mcp_can.h>

// ---- 핀/CAN 설정 ----
const int SPI_CS_PIN = 10;       // Keyestudio CAN Shield CS
MCP_CAN CAN(SPI_CS_PIN);

// ---- CAN ID (확장 프레임) ----
const unsigned long ID_VCU_TX   = 0x0C01EFD0; // VCU -> MCU (제어/핸드셰이크)
const unsigned long ID_MCU_RX1  = 0x1801D0EF; // MCU -> VCU Part I
const unsigned long ID_MCU_RX2  = 0x1802D0EF; // MCU -> VCU Part II

// ---- 안전 상수 ----
const float    MAX_CURRENT_A   = 30.0;   // UI와 동일, 펌웨어단 2차 클램프
const int      MAX_SPEED_RPM   = 3000;
const unsigned long DEADMAN_MS = 500;    // PC 명령 끊기면 HALT
const unsigned long CTRL_PERIOD_MS = 50; // 제어 프레임 주기

// ---- 상태 ----
float    targetCurrentA = 0.0;
int      targetSpeedRpm = 0;
bool     speedMode = false;   // false=토크, true=속도
bool     runEnabled = false;
bool     handshaked = false;
uint8_t  lifeCounter = 0;
unsigned long lastCtrlMs = 0;
unsigned long lastSetMs = 0;

float clampf(float v, float lim) { return v < -lim ? -lim : (v > lim ? lim : v); }
int   clampi(int v, int lim)     { return v < -lim ? -lim : (v > lim ? lim : v); }

// 핸드셰이크 요청: 0x1801D0EF로 8바이트 전부 0x55 (VCU PDF 섹션 4)
bool isHandshakeReq(uint8_t *d, uint8_t len) {
  if (len < 8) return false;
  for (int i = 0; i < 8; i++) if (d[i] != 0x55) return false;
  return true;
}

void sendHandshake() {
  uint8_t buf[8];
  for (int i = 0; i < 8; i++) buf[i] = 0xAA;
  CAN.sendMsgBuf(ID_VCU_TX, 1 /*ext*/, 8, buf);
}

void sendControlFrame() {
  // 데드맨: 마지막 SET 이후 타임아웃이면 강제 HALT
  bool run = runEnabled && (millis() - lastSetMs < DEADMAN_MS);

  uint16_t curRaw = (uint16_t)lround((clampf(targetCurrentA, MAX_CURRENT_A) + 3200.0) * 10.0);
  uint16_t spdRaw = (uint16_t)(clampi(targetSpeedRpm, MAX_SPEED_RPM) + 32000);

  uint8_t cmd = 0;
  if (run) cmd |= 0x01;          // bit0 RUNNING
  if (speedMode) cmd |= 0x02;    // bit1 Speed mode

  uint8_t buf[8];
  buf[0] = curRaw & 0xFF;
  buf[1] = (curRaw >> 8) & 0xFF;
  buf[2] = spdRaw & 0xFF;
  buf[3] = (spdRaw >> 8) & 0xFF;
  buf[4] = cmd;
  buf[5] = 0;
  buf[6] = 0;
  buf[7] = lifeCounter++;
  CAN.sendMsgBuf(ID_VCU_TX, 1, 8, buf);

  // 디버그: 0.5초마다 TX 상태 출력 ('#' 로그 라인 → 대시보드에 표시).
  // 우리가 RUN 비트(cmd bit0)를 실제로 보내는지 확인용.
  static uint8_t dbgN = 0;
  if (++dbgN >= 10) {  // 50ms * 10 = 0.5s
    dbgN = 0;
    Serial.print("# D run="); Serial.print(run);
    Serial.print(" cmd=0x"); Serial.print(cmd, HEX);
    Serial.print(" curRaw="); Serial.print(curRaw);
    Serial.print(" runEn="); Serial.print(runEnabled);
    Serial.print(" dt="); Serial.println((unsigned long)(millis() - lastSetMs));
  }
}

void parseSet(char *line) {
  // "SET <T|S> <value> <0|1>"
  // 주의: AVR sscanf는 %f(부동소수점)를 지원하지 않으므로 strtod로 직접 파싱한다.
  if (strncmp(line, "SET ", 4) != 0) return;
  char *p = line + 4;
  while (*p == ' ') p++;
  char mode = *p++;                  // 'T' 또는 'S'
  while (*p == ' ') p++;
  char *endp;
  float value = (float)strtod(p, &endp);
  if (endp == p) return;             // 숫자 없음 → 무시
  p = endp;
  while (*p == ' ') p++;
  int run = atoi(p);

  speedMode = (mode == 'S');
  if (speedMode) targetSpeedRpm = (int)value;
  else           targetCurrentA = value;
  runEnabled = (run != 0);
  lastSetMs = millis();
}

void handleSerial() {
  // "SET <T|S> <value> <0|1>"
  static char line[48];
  static uint8_t idx = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      line[idx] = '\0';
      if (idx > 0) parseSet(line);
      idx = 0;
    } else if (idx < sizeof(line) - 1) {
      line[idx++] = c;
    }
  }
}

void printHex2(uint8_t b) {
  if (b < 0x10) Serial.print('0');
  Serial.print(b, HEX);
}

void forwardTelemetry(unsigned long id, uint8_t *d) {
  if (id == ID_MCU_RX1) {
    uint16_t vRaw = d[0] | (d[1] << 8);
    uint16_t iRaw = d[2] | (d[3] << 8);
    uint16_t pRaw = d[4] | (d[5] << 8);
    uint16_t sRaw = d[6] | (d[7] << 8);
    float volt   = vRaw * 0.1;
    float busI   = iRaw * 0.1 - 3200.0;   // 부호 있는 값 (음수=회생)
    float phaseI = pRaw * 0.1 - 3200.0;
    int   spd    = (int)sRaw - 32000;
    Serial.print("T1 ");
    Serial.print(volt, 1); Serial.print(' ');
    Serial.print(busI, 1); Serial.print(' ');
    Serial.print(phaseI, 1); Serial.print(' ');
    Serial.println(spd);
  } else if (id == ID_MCU_RX2) {
    int ctrlT = (int)d[0] - 40;
    int motT  = (int)d[1] - 40;
    Serial.print("T2 ");
    Serial.print(ctrlT); Serial.print(' ');
    Serial.print(motT);  Serial.print(' ');
    printHex2(d[2]); Serial.print(' ');  // status
    printHex2(d[3]); Serial.print(' ');  // err byte3
    printHex2(d[4]); Serial.print(' ');  // err byte4
    printHex2(d[5]);                     // err byte5
    Serial.println();
  }
}

void setup() {
  Serial.begin(115200);
  while (CAN.begin(MCP_ANY, CAN_250KBPS, MCP_16MHZ) != CAN_OK) {
    Serial.println("# CAN init failed, retrying");
    delay(200);
  }
  CAN.setMode(MCP_NORMAL);
  Serial.println("# CAN init ok, waiting handshake");
}

void loop() {
  handleSerial();

  // CAN 수신: 핸드셰이크(0x55) 요청에 0xAA 응답 + 텔레메트리 전달 (VCU PDF 섹션 4)
  if (CAN.checkReceive() == CAN_MSGAVAIL) {
    unsigned long rxId;
    uint8_t len;
    uint8_t buf[8];
    CAN.readMsgBuf(&rxId, &len, buf);
    rxId &= 0x1FFFFFFF; // 확장 ID 마스크
    if (rxId == ID_MCU_RX1 && isHandshakeReq(buf, len)) {
      sendHandshake();                  // 0x55 요청마다 0xAA 응답(재핸드셰이크 대응)
      if (!handshaked) {
        handshaked = true;
        Serial.println("# handshake done");
      }
    } else {
      forwardTelemetry(rxId, buf);
    }
  }

  // 핸드셰이크 성립 후 50ms 제어 프레임 송신(라이프시그널 유지 필수).
  // RUN 명령(SET ... 1) 전까지는 cmd=HALTED라 모터는 정지 상태 유지.
  if (handshaked && millis() - lastCtrlMs >= CTRL_PERIOD_MS) {
    lastCtrlMs = millis();
    sendControlFrame();
  }
}

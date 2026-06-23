// CAN 진단 스니퍼: MCP2515가 실제로 프레임을 받는지 + 크리스탈(16/8MHz) 자동 판별
// 받은 모든 프레임을 raw로 덤프. 메인 펌웨어 디버깅용 (업로드 후 다시 CAN_DRIVER.ino로 복구).
#include <SPI.h>
#include <mcp_can.h>

const int SPI_CS_PIN = 10;
MCP_CAN CAN(SPI_CS_PIN);

uint8_t  crystal = MCP_16MHZ;     // 현재 시도 중인 크리스탈
unsigned long frameCount = 0;
unsigned long switchAtMs = 0;     // 이 시각까지 프레임 없으면 8MHz로 전환

void initCAN(uint8_t xtal) {
  uint8_t rc = CAN.begin(MCP_ANY, CAN_250KBPS, xtal);
  Serial.print("# begin xtal=");
  Serial.print(xtal == MCP_16MHZ ? "16MHz" : "8MHz");
  Serial.print(" rc=");
  Serial.print(rc);                 // 0 = CAN_OK
  Serial.println(rc == CAN_OK ? " (OK)" : " (FAIL)");
  CAN.setMode(MCP_NORMAL);          // NORMAL = 버스에 ACK 제공 (MCU가 계속 송신하도록)
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("# === CAN sniffer start ===");
  crystal = MCP_16MHZ;
  initCAN(crystal);
  switchAtMs = millis() + 4000;     // 16MHz로 4초 대기
}

void printHex2(uint8_t b) { if (b < 0x10) Serial.print('0'); Serial.print(b, HEX); }

void loop() {
  if (CAN.checkReceive() == CAN_MSGAVAIL) {
    unsigned long id;
    uint8_t ext, len, buf[8];
    CAN.readMsgBuf(&id, &ext, &len, buf);
    frameCount++;
    Serial.print("RX id=0x");
    Serial.print(id, HEX);
    Serial.print(ext ? " EXT" : " STD");
    Serial.print(" len=");
    Serial.print(len);
    Serial.print(" data=");
    for (uint8_t i = 0; i < len; i++) { printHex2(buf[i]); Serial.print(' '); }
    Serial.println();
  }

  // 16MHz에서 프레임이 안 들어오면 8MHz로 전환해 재시도
  if (crystal == MCP_16MHZ && frameCount == 0 && millis() > switchAtMs) {
    Serial.println("# no frames at 16MHz -> retrying at 8MHz");
    crystal = MCP_8MHZ;
    initCAN(crystal);
    switchAtMs = millis() + 4000;
  }
}

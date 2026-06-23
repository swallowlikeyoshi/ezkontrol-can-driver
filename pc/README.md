# EZkontrol 모터 제어 대시보드

Arduino Uno + Keyestudio CAN Shield(MCP2515)를 VCU로 사용해 EZkontrol 모터를
PC에서 제어하고 텔레메트리를 실시간 그래프로 본다.

## 하드웨어 배선
- Keyestudio CAN Shield를 Uno에 적층. CS=D10, SPI(D11/12/13).
- CAN_H / CAN_L → EZkontrol 컨트롤러 CAN. 버스 양 끝 120Ω 종단.
- 통신 속도 250kbps.

## Arduino 펌웨어
1. Arduino IDE 라이브러리 매니저에서 "CAN_BUS_Shield"(Seeed) 설치.
2. `CAN_DRIVER.ino` 열어 Uno에 업로드.
3. 시리얼 모니터(115200)에서 `# CAN init ok, waiting handshake` → `# handshake done` 확인.

## 대시보드 실행
```bash
cd pc
uv sync
uv run python -m canmotor
```
포트 선택 → 연결 → 모드/목표값 설정 → RUN. STOP은 즉시 정지.

## 안전 통합 체크리스트 (모터 첫 구동 전)
- [ ] 바퀴를 들어 무부하 상태로 첫 테스트.
- [ ] 시리얼 모니터에 `# handshake done` 떴는지 확인.
- [ ] 토크 모드, 목표 **1A**부터 시작. 배터리 전압(BUS 전압 그래프) 급강하 없는지 확인.
- [ ] RUN 해제(또는 STOP) 시 속도 0으로 떨어지는지 확인.
- [ ] 대시보드 창을 닫으면 모터가 멈추는지 확인(데드맨).
- [ ] USB 케이블을 뽑으면 500ms 내 멈추는지 확인(데드맨).
- [ ] 회생제동: 모터가 돌 때 목표 전류를 음수(-1A)로 → BUS 전류 그래프가 음수로 내려가는지 확인.
- [ ] 회생 중 Overvoltage 에러 인디케이터 점등 여부 모니터.

## 상한 조정
`canmotor/protocol.py`의 `MAX_CURRENT_A`, `MAX_SPEED_RPM`. 펌웨어 `CAN_DRIVER.ino`의
동일 상수도 함께 수정(2차 클램프).

## 시리얼 프로토콜 (Arduino ↔ PC)
- PC → Arduino: `SET <T|S> <value> <0|1>\n` (예: `SET T 1.0 1`)
- Arduino → PC:
  - `T1 <bus_V> <bus_A> <phase_A> <rpm>` — 전압/버스전류/상전류/속도
  - `T2 <ctrlT> <motT> <status_hex> <err3_hex> <err4_hex> <err5_hex>` — 온도/상태/에러
  - `# <text>` — 로그/상태 메시지

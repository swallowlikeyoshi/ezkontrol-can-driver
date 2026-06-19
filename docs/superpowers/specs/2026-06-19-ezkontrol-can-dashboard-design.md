# EZkontrol 모터 제어 + 실시간 대시보드 — 설계 문서

작성일: 2026-06-19
대상 하드웨어: Arduino Uno + Keyestudio CAN-BUS Shield (MCP2515, 16MHz, CS=D10, MCP2551 트랜시버) ↔ EZkontrol A48500 MCU

## 1. 목적

PC에서 사용자가 조작하는 대로 EZkontrol 모터 컨트롤러를 제어하고, 컨트롤러가 CAN으로 올려주는 모든 텔레메트리를 실시간 그래프 대시보드로 시각화한다.

프로토콜 출처: `EZkontrol-CANBUS-MCU-to-VCU.pdf의 사본.pdf` (V1.0 20221001).

## 2. 아키텍처

```
[PC: Python PyQtGraph 대시보드]
        │  USB 시리얼 (115200 baud, 라인 기반 텍스트 프로토콜)
        ▼
[Arduino Uno + Keyestudio CAN Shield]   ← VCU(208/0xD0) 역할
        │  CAN 2.0B Extended, 250kbps
        ▼
[EZkontrol MCU (239/0xEF)]
```

**책임 분리 원칙:** 50ms 핸드셰이크/라이프시그널은 끊기면 컨트롤러가 정지하는 실시간 안전 타이밍이다. 따라서 이 타이밍은 **Arduino가 자체 루프로 책임**진다. PC는 목표값(모드/값/RUN)만 비동기로 갱신하고 UI·그래프·로깅을 담당한다. USB 시리얼 지연이 CAN 타이밍에 영향을 주지 않는다.

## 3. 컴포넌트

### 3.1 Arduino 펌웨어 — `CAN_DRIVER.ino`

의존: MCP2515 라이브러리 (Seeed 호환 `CAN_BUS_Shield` 또는 `autowp-mcp2515`).

상태 머신:
1. **INIT** — MCP2515를 250kbps, 16MHz로 초기화.
2. **HANDSHAKE** — MCU가 보내는 `0x55`×8 (ID `0x1801D0EF`) 수신 시, `0xAA`×8 (ID `0x0C01EFD0`)로 응답.
3. **RUN** — 50ms 주기로 제어 프레임 송신 + MCU 피드백 수신·전달.

제어 프레임 송신 (ID `0x0C01EFD0`, 50ms 주기, 확장 프레임, DLC=8):
- Byte0-1: `target_phase_current` = `(목표A + 3200) × 10`, little-endian (uint16)
- Byte2-3: `target_speed` = `(목표rpm + 32000)`, little-endian (uint16)
- Byte4: command — bit0: 0=HALTED/1=RUNNING, bit1: 0=Torque/1=Speed 모드
- Byte5-6: 0 (Reserved)
- Byte7: 라이프시그널 카운터 (매 송신 시 ++)

피드백 수신:
- ID `0x1801D0EF` (Part I): BUS 전압(B0-1, 0.1V/bit), BUS 전류(B2-3, 0.1A/bit, offset -3200A), 상전류(B4-5, 0.1A/bit, offset -3200A), 속도(B6-7, 1rpm/bit, offset -32000rpm)
- ID `0x1802D0EF` (Part II): 컨트롤러온도(B0, 1℃/bit, offset -40), 모터온도(B1, 1℃/bit, offset -40), STATUS(B2), ERROR 플래그(B3/B4/B5 비트맵), 라이프시그널(B7)

**데드맨 안전장치:** PC로부터 마지막 `SET` 수신 후 500ms 경과 시 자동으로 command를 HALTED로 강제. 시리얼 끊김/대시보드 종료 시 모터 정지.

### 3.2 시리얼 프로토콜 (Arduino ↔ PC)

PC → Arduino (명령):
```
SET <mode> <value> <run>\n
   mode: T(토크) | S(속도)
   value: 토크 모드면 목표 전류(A, 실수, 음수 가능), 속도 모드면 목표 rpm
   run: 1(RUNNING) | 0(HALTED)
예) SET T 25.0 1     → 토크모드 25A로 구동
    SET S 1500 1     → 속도모드 1500rpm
    SET T 0 0        → 정지
```

Arduino → PC (텔레메트리, 실제 단위로 변환해서 전송):
```
T1 <bus_voltage_V> <bus_current_A> <phase_current_A> <speed_rpm>\n
T2 <ctrl_temp_C> <motor_temp_C> <status_hex> <err3_hex> <err4_hex> <err5_hex>\n
```
부팅/상태 메시지: `# <text>\n` (주석 라인, 대시보드는 로그로 표시).

### 3.3 Python 대시보드

`uv`로 의존성 관리. 패키지: `pyserial`, `pyqtgraph`, `PySide6`.

- **`serial_link.py`** — pyserial 백그라운드 스레드. 수신 라인 파싱 → 콜백/큐로 최신 텔레메트리 제공. 명령 전송 메서드 `send_command(mode, value, run)`. 포트 자동 탐색 + 수동 선택.
- **`protocol.py`** — 시리얼 라인 ↔ 파이썬 dict 파싱/직렬화. STATUS/ERROR 비트 디코딩(16종 에러 플래그 이름 매핑).
- **`dashboard.py`** — PyQtGraph 메인 윈도우:
  - **제어 패널**: 토크/속도 모드 토글, 목표값 슬라이더+숫자 입력, RUN/STOP 버튼, 크게 표시된 비상정지(STOP) 버튼.
  - **실시간 그래프 (롤링, ~30초 윈도우)**: BUS 전압(V), BUS 전류(A), 상전류(A), 속도(rpm), 컨트롤러 온도(℃), 모터 온도(℃).
  - **상태 패널**: HALTED/RUNNING 표시, 제어 모드, 16개 에러 플래그 인디케이터(정상=회색, 에러=빨강): 과전류/과부하/과전압/저전압/컨트롤러과열/모터과열/모터스톨/결상/모터센서/AUX센서/엔코더정렬/폭주방지/메인가속/AUX가속/프리차지/DC컨택터 등.
  - **CSV 로깅**: 토글 시 타임스탬프 + 전 텔레메트리 기록.

## 4. 데이터 흐름

1. 사용자가 대시보드에서 모드/값 조정 + RUN → `serial_link`가 `SET ...` 송신.
2. Arduino가 최신 목표값을 50ms 제어 프레임에 반영해 CAN 송신.
3. MCU가 50ms마다 `T1`/`T2` 피드백 → Arduino가 단위 변환 후 시리얼 전송.
4. `serial_link` 스레드가 파싱 → 대시보드가 Qt 타이머(예 50ms)로 그래프/상태 갱신.

## 5. 에러 처리

- **시리얼 미연결/끊김**: 대시보드에 상태 표시, 재연결 시도. Arduino는 데드맨으로 HALT.
- **CAN 핸드셰이크 실패**: Arduino가 `# handshake waiting` 로그 전송, 핸드셰이크 재시도.
- **파싱 오류 라인**: 무시하고 로그.
- **값 범위 초과**: 대시보드 입력단에서 클램프 (프로토콜 한계 전류 ±3200A, 속도 ±32000rpm). 안전 위해 UI 기본 상한은 매우 보수적으로 제한: **전류 ±10A, 속도 ±3000rpm** (현재 배터리가 5A도 의심스러운 상황이라 낮게 설정). 코드 상단 상수 `MAX_CURRENT_A`, `MAX_SPEED_RPM`로 한 곳에서 조정 가능.

### 5.1 회생제동(음수 전류) 표시

BUS Current / Phase Current 모두 `offset -3200A`로 정의되어 음수가 정상 범위다. 회생제동 시 전류가 음수로 올라온다. 음수가 깨지지 않도록 3지점에서 보장:
1. Arduino: raw → `(raw * 0.1) - 3200.0` 부호 있는 `float`로 계산해 텍스트 전송 (unsigned 처리 금지).
2. PC 파싱: `float()` — 부호 보존.
3. PyQtGraph: Y축 자동 레인지로 음수 구간까지 표시 + **y=0 기준선** 표기로 회생(음수)/역행(양수) 구분.

토크 모드 목표값도 음수 입력 허용(회생 명령): `(목표A + 3200) * 10` → 음수도 유효 uint16.

## 6. 테스트 전략

하드웨어 의존이라 단위 테스트는 순수 로직에 집중:
- `protocol.py`: 시리얼 라인 파싱/직렬화, raw↔실단위 변환(전류/속도/온도 offset·resolution), STATUS/ERROR 비트 디코딩 — 표준 테스트 케이스로 검증.
- 펌웨어 인코딩 로직(목표값→raw 바이트)은 동일 변환식을 Python 쪽 참조 구현과 대조.
- 통합: 실제 하드웨어로 핸드셰이크→구동→정지→데드맨 순서 수동 검증 (체크리스트 제공).

## 7. 범위 밖 (YAGNI)

- "3상 개별 전류"는 이 컨트롤러가 CAN으로 올리지 않음(합성 상전류 1개만 제공) → 표시 불가.
- METER 프로토콜(`MCU-to-METER`)은 이번 범위 밖. 필요 시 별도.
- 다중 컨트롤러(L/R 동시) 제어는 범위 밖. 단일 MCU(0xEF) 대상.

## 8. 파일 구성

```
CAN_DRIVER/
  CAN_DRIVER.ino          # Arduino 펌웨어
  pc/
    pyproject.toml        # uv 프로젝트
    protocol.py
    serial_link.py
    dashboard.py
    tests/test_protocol.py
    README.md             # 실행법, 핀맵, 안전 체크리스트
```

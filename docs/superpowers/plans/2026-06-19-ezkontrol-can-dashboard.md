# EZkontrol 모터 제어 + 실시간 대시보드 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PC에서 EZkontrol 모터를 토크/속도 모드로 제어하고, CAN 텔레메트리를 실시간 그래프 대시보드로 보여준다. Arduino Uno + Keyestudio CAN Shield가 VCU 역할로 50ms 타이밍을 책임진다.

**Architecture:** PC(Python/PyQtGraph) ──USB 시리얼(텍스트)──▶ Arduino(VCU, CAN 250kbps) ──▶ EZkontrol MCU. Arduino가 핸드셰이크/라이프시그널 50ms 루프를 책임지고, PC는 목표값만 비동기 전달 + 시각화. 순수 변환/파싱 로직은 `protocol.py`에 모아 TDD로 검증한다.

**Tech Stack:** Python 3.14 + uv, pyserial, pyqtgraph, PySide6, pytest. Arduino C++ + MCP2515 라이브러리(Seeed 호환).

설계 문서: `docs/superpowers/specs/2026-06-19-ezkontrol-can-dashboard-design.md`

---

## 파일 구성

```
CAN_DRIVER/
  CAN_DRIVER.ino              # Arduino 펌웨어 (Task 6)
  pc/
    pyproject.toml           # uv 프로젝트 (Task 1)
    canmotor/
      __init__.py
      protocol.py            # 순수 변환/파싱 로직 (Task 2~4)
      serial_link.py         # pyserial 스레드 (Task 5)
      dashboard.py           # PyQtGraph GUI (Task 7)
      __main__.py            # 엔트리포인트 (Task 7)
    tests/
      test_protocol.py       # protocol 단위 테스트 (Task 2~4)
    README.md                # 실행법/핀맵/안전 체크리스트 (Task 8)
```

**공통 상수 (protocol.py 상단, 모든 task에서 참조):**
- `MAX_CURRENT_A = 10.0` — UI 전류 상한 (배터리 보수적)
- `MAX_SPEED_RPM = 3000` — UI 속도 상한
- 프로토콜 한계: 전류 ±3200A, 속도 ±32000rpm

---

### Task 1: Python 프로젝트 스캐폴드

**Files:**
- Create: `pc/pyproject.toml`
- Create: `pc/canmotor/__init__.py` (빈 파일)
- Create: `pc/tests/__init__.py` (빈 파일)

- [ ] **Step 1: pyproject.toml 작성**

`pc/pyproject.toml`:
```toml
[project]
name = "canmotor"
version = "0.1.0"
description = "EZkontrol motor control + realtime dashboard"
requires-python = ">=3.11"
dependencies = [
    "pyserial>=3.5",
    "pyqtgraph>=0.13",
    "PySide6>=6.6",
]

[dependency-groups]
dev = ["pytest>=8.0"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

- [ ] **Step 2: 빈 패키지 파일 생성**

`pc/canmotor/__init__.py` 와 `pc/tests/__init__.py` 를 빈 파일로 생성.

- [ ] **Step 3: 의존성 설치 확인**

Run: `cd pc && uv sync`
Expected: `.venv` 생성, pyserial/pyqtgraph/PySide6/pytest 설치 성공.

- [ ] **Step 4: 테스트 러너 동작 확인**

Run: `cd pc && uv run pytest -q`
Expected: "no tests ran" (에러 없이 0개 수집).

- [ ] **Step 5: Commit**

```bash
git add pc/pyproject.toml pc/canmotor/__init__.py pc/tests/__init__.py pc/uv.lock
git commit -m "build: scaffold canmotor python project with uv"
```

---

### Task 2: protocol.py — raw↔실단위 변환

목표값 인코딩과 텔레메트리 디코딩의 수치 변환식. 펌웨어와 동일 식의 참조 구현.

**Files:**
- Create: `pc/canmotor/protocol.py`
- Test: `pc/tests/test_protocol.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`pc/tests/test_protocol.py`:
```python
from canmotor import protocol


def test_encode_target_current_positive():
    # (25.0 + 3200) * 10 = 32250
    assert protocol.encode_target_current(25.0) == 32250


def test_encode_target_current_negative_regen():
    # (-5.0 + 3200) * 10 = 31950  (회생제동 음수 명령)
    assert protocol.encode_target_current(-5.0) == 31950


def test_encode_target_current_zero():
    assert protocol.encode_target_current(0.0) == 32000


def test_encode_target_speed():
    # 1500 + 32000 = 33500
    assert protocol.encode_target_speed(1500) == 33500


def test_encode_target_speed_negative():
    assert protocol.encode_target_speed(-1000) == 31000


def test_decode_current_negative():
    # raw 31950 -> 31950*0.1 - 3200 = -5.0  (회생제동 표시)
    assert protocol.decode_current(31950) == -5.0


def test_decode_voltage():
    # 0.1V/bit, offset 0 -> raw 480 = 48.0V
    assert protocol.decode_voltage(480) == 48.0


def test_decode_speed_negative():
    assert protocol.decode_speed(31000) == -1000


def test_decode_temp():
    # 1C/bit, offset -40 -> raw 65 = 25C
    assert protocol.decode_temp(65) == 25
```

- [ ] **Step 2: 실패 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py -q`
Expected: FAIL — `module 'canmotor.protocol' has no attribute 'encode_target_current'`.

- [ ] **Step 3: 최소 구현**

`pc/canmotor/protocol.py`:
```python
"""EZkontrol MCU<->VCU 변환 및 시리얼 라인 파싱 (순수 로직).

프로토콜: EZkontrol-CANBUS-MCU-to-VCU.pdf V1.0
"""

# UI 안전 상한 (배터리 보수적). 코드에서 한 곳만 수정.
MAX_CURRENT_A = 10.0
MAX_SPEED_RPM = 3000

# 프로토콜 절대 한계
_CURRENT_LIMIT_A = 3200.0
_SPEED_LIMIT_RPM = 32000


def encode_target_current(amps: float) -> int:
    """목표 상전류(A, 음수=회생) -> raw uint16. raw = (A + 3200) * 10."""
    return int(round((amps + 3200.0) * 10))


def encode_target_speed(rpm: int) -> int:
    """목표 속도(rpm) -> raw uint16. raw = rpm + 32000."""
    return int(round(rpm + 32000))


def decode_current(raw: int) -> float:
    """raw uint16 -> 전류(A, 음수 가능). A = raw*0.1 - 3200."""
    return round(raw * 0.1 - 3200.0, 1)


def decode_voltage(raw: int) -> float:
    """raw uint16 -> 전압(V). V = raw*0.1."""
    return round(raw * 0.1, 1)


def decode_speed(raw: int) -> int:
    """raw uint16 -> 속도(rpm, 음수 가능). rpm = raw - 32000."""
    return raw - 32000


def decode_temp(raw: int) -> int:
    """raw uint8 -> 온도(C). C = raw - 40."""
    return raw - 40
```

- [ ] **Step 4: 통과 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py -q`
Expected: PASS (9 passed).

- [ ] **Step 5: Commit**

```bash
git add pc/canmotor/protocol.py pc/tests/test_protocol.py
git commit -m "feat: add raw<->unit conversion in protocol"
```

---

### Task 3: protocol.py — 시리얼 라인 파싱/직렬화

**Files:**
- Modify: `pc/canmotor/protocol.py`
- Test: `pc/tests/test_protocol.py`

- [ ] **Step 1: 실패하는 테스트 추가**

`pc/tests/test_protocol.py` 끝에 추가:
```python
def test_format_set_command_torque():
    assert protocol.format_set_command("T", 25.0, True) == "SET T 25.0 1"


def test_format_set_command_speed_stop():
    assert protocol.format_set_command("S", 1500, False) == "SET S 1500 0"


def test_format_set_command_clamps_current():
    # 상한 10A 초과 -> 10.0 으로 클램프
    assert protocol.format_set_command("T", 50.0, True) == "SET T 10.0 1"


def test_format_set_command_clamps_negative_current():
    assert protocol.format_set_command("T", -50.0, True) == "SET T -10.0 1"


def test_parse_t1_line():
    line = "T1 48.0 -5.0 -4.8 1200"
    assert protocol.parse_telemetry(line) == {
        "type": "T1",
        "bus_voltage": 48.0,
        "bus_current": -5.0,
        "phase_current": -4.8,
        "speed": 1200,
    }


def test_parse_t2_line():
    # status=0x01(RUNNING), err_b3=0x10 -> bit4 = Overheat_Controller
    line = "T2 35 60 01 10 00 00"
    result = protocol.parse_telemetry(line)
    assert result["type"] == "T2"
    assert result["ctrl_temp"] == 35
    assert result["motor_temp"] == 60
    assert result["running"] is True          # status bit0
    assert result["speed_mode"] is False       # status bit1
    assert result["errors"]["Overheat_Controller"] is True   # err_b3 bit4 = 0x10
    assert result["errors"]["Overcurrent"] is False


def test_parse_comment_line():
    assert protocol.parse_telemetry("# handshake waiting")["type"] == "log"


def test_parse_garbage_returns_none():
    assert protocol.parse_telemetry("xyz random") is None
```

- [ ] **Step 2: 실패 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py -q`
Expected: FAIL — `has no attribute 'format_set_command'`.

- [ ] **Step 3: 구현 추가**

`pc/canmotor/protocol.py` 끝에 추가:
```python
# ERROR 비트맵: (바이트키, 비트) -> 이름. T2 라인의 err3/err4/err5 바이트 순서.
# 펌웨어가 보내는 순서: <status> <err_b3> <err_b4> <err_b5>
ERROR_BITS = {
    "err_b3": {
        0: "Overcurrent", 1: "Overload", 2: "Overvoltage", 3: "Undervoltage",
        4: "Overheat_Controller", 5: "Overheat_Motor", 6: "Motor_Stalled",
        7: "Motor_Out_Of_Phase",
    },
    "err_b4": {
        0: "Motor_Sensor", 1: "Motor_AUX_Sensor", 2: "Encoder_Misaligned",
        3: "Anti_Runaway", 4: "Main_Accelerator", 5: "AUX_Accelerator",
        6: "Pre_Charge", 7: "DC_Contactor",
    },
    "err_b5": {
        0: "Power_Valve", 1: "Current_Sensor", 2: "Auto_Tune",
        3: "RS485", 4: "CAN", 5: "Software",
    },
}


def _clamp(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


def format_set_command(mode: str, value, run: bool) -> str:
    """대시보드 입력 -> 'SET <mode> <value> <run>' 라인. UI 상한으로 클램프."""
    if mode == "T":
        value = round(_clamp(float(value), MAX_CURRENT_A), 1)
    else:  # "S"
        value = int(_clamp(float(value), MAX_SPEED_RPM))
    return f"SET {mode} {value} {1 if run else 0}"


def _decode_error_byte(key: str, byte_val: int) -> dict:
    return {name: bool(byte_val & (1 << bit)) for bit, name in ERROR_BITS[key].items()}


def parse_telemetry(line: str):
    """시리얼 라인 -> dict. 알 수 없으면 None, 주석은 {'type':'log'}."""
    line = line.strip()
    if not line:
        return None
    if line.startswith("#"):
        return {"type": "log", "text": line[1:].strip()}
    parts = line.split()
    try:
        if parts[0] == "T1" and len(parts) == 5:
            return {
                "type": "T1",
                "bus_voltage": float(parts[1]),
                "bus_current": float(parts[2]),
                "phase_current": float(parts[3]),
                "speed": int(parts[4]),
            }
        if parts[0] == "T2" and len(parts) == 7:
            status = int(parts[3], 16)
            errors = {}
            errors.update(_decode_error_byte("err_b3", int(parts[4], 16)))
            errors.update(_decode_error_byte("err_b4", int(parts[5], 16)))
            errors.update(_decode_error_byte("err_b5", int(parts[6], 16)))
            return {
                "type": "T2",
                "ctrl_temp": int(parts[1]),
                "motor_temp": int(parts[2]),
                "running": bool(status & 0x01),
                "speed_mode": bool(status & 0x02),
                "errors": errors,
            }
    except (ValueError, IndexError):
        return None
    return None
```

- [ ] **Step 4: 통과 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py -q`
Expected: PASS (17 passed).

- [ ] **Step 5: Commit**

```bash
git add pc/canmotor/protocol.py pc/tests/test_protocol.py
git commit -m "feat: add serial line parse/format with error-bit decode"
```

---

### Task 4: protocol.py — 전체 에러 이름 리스트 헬퍼

대시보드가 에러 인디케이터를 일관된 순서로 그리기 위한 헬퍼.

**Files:**
- Modify: `pc/canmotor/protocol.py`
- Test: `pc/tests/test_protocol.py`

- [ ] **Step 1: 실패하는 테스트 추가**

```python
def test_all_error_names_order():
    names = protocol.all_error_names()
    assert names[0] == "Overcurrent"
    assert "CAN" in names
    assert len(names) == 22  # 8 + 8 + 6
```

- [ ] **Step 2: 실패 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py::test_all_error_names_order -q`
Expected: FAIL — `has no attribute 'all_error_names'`.

- [ ] **Step 3: 구현 추가**

`pc/canmotor/protocol.py` 끝에 추가:
```python
def all_error_names() -> list[str]:
    """에러 인디케이터 표시 순서 (err_b3 -> err_b4 -> err_b5)."""
    names = []
    for key in ("err_b3", "err_b4", "err_b5"):
        for bit in sorted(ERROR_BITS[key]):
            names.append(ERROR_BITS[key][bit])
    return names
```

- [ ] **Step 4: 통과 확인**

Run: `cd pc && uv run pytest tests/test_protocol.py -q`
Expected: PASS (18 passed).

- [ ] **Step 5: Commit**

```bash
git add pc/canmotor/protocol.py pc/tests/test_protocol.py
git commit -m "feat: add all_error_names helper for dashboard indicators"
```

---

### Task 5: serial_link.py — pyserial 백그라운드 스레드

하드웨어 없이 검증하려고 포트 객체를 주입 가능하게 설계 (덕타이핑). 스레드가 라인을 읽어 `protocol.parse_telemetry`로 파싱 후 콜백 호출.

**Files:**
- Create: `pc/canmotor/serial_link.py`
- Test: `pc/tests/test_serial_link.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`pc/tests/test_serial_link.py`:
```python
import time
from canmotor.serial_link import SerialLink


class FakePort:
    """pyserial Serial 흉내: readline()으로 미리 채운 라인을 하나씩 반환."""
    def __init__(self, lines):
        self._lines = [l.encode() + b"\n" for l in lines]
        self.written = []
        self.is_open = True

    def readline(self):
        if self._lines:
            return self._lines.pop(0)
        time.sleep(0.01)
        return b""

    def write(self, data):
        self.written.append(data)

    def close(self):
        self.is_open = False


def test_parses_and_invokes_callback():
    received = []
    port = FakePort(["T1 48.0 -5.0 -4.8 1200"])
    link = SerialLink(port=port, on_telemetry=received.append)
    link.start()
    time.sleep(0.1)
    link.stop()
    assert any(m["type"] == "T1" and m["bus_current"] == -5.0 for m in received)


def test_send_command_writes_line():
    port = FakePort([])
    link = SerialLink(port=port, on_telemetry=lambda m: None)
    link.send_command("T", -5.0, True)
    assert port.written == [b"SET T -5.0 1\n"]
```

- [ ] **Step 2: 실패 확인**

Run: `cd pc && uv run pytest tests/test_serial_link.py -q`
Expected: FAIL — `No module named 'canmotor.serial_link'`.

- [ ] **Step 3: 구현**

`pc/canmotor/serial_link.py`:
```python
"""pyserial 백그라운드 수신 스레드 + 명령 송신."""
import threading

import serial
from serial.tools import list_ports

from . import protocol


class SerialLink:
    def __init__(self, port, on_telemetry):
        """port: pyserial Serial 호환 객체. on_telemetry: dict 콜백."""
        self._port = port
        self._on_telemetry = on_telemetry
        self._thread = None
        self._running = False

    @classmethod
    def open(cls, port_name, on_telemetry, baudrate=115200):
        port = serial.Serial(port_name, baudrate, timeout=0.1)
        return cls(port, on_telemetry)

    @staticmethod
    def list_ports():
        return [p.device for p in list_ports.comports()]

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self):
        while self._running:
            try:
                raw = self._port.readline()
            except Exception:
                break
            if not raw:
                continue
            try:
                line = raw.decode(errors="ignore")
            except Exception:
                continue
            msg = protocol.parse_telemetry(line)
            if msg is not None:
                self._on_telemetry(msg)

    def send_command(self, mode, value, run):
        line = protocol.format_set_command(mode, value, run) + "\n"
        self._port.write(line.encode())

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=0.5)
        try:
            self._port.close()
        except Exception:
            pass
```

- [ ] **Step 4: 통과 확인**

Run: `cd pc && uv run pytest tests/test_serial_link.py -q`
Expected: PASS (2 passed).

- [ ] **Step 5: 전체 테스트 확인 + Commit**

Run: `cd pc && uv run pytest -q`
Expected: PASS (20 passed).
```bash
git add pc/canmotor/serial_link.py pc/tests/test_serial_link.py
git commit -m "feat: add serial link background reader/writer thread"
```

---

### Task 6: Arduino 펌웨어 — `CAN_DRIVER.ino`

하드웨어 의존이라 자동 테스트 불가. 완전한 펌웨어를 작성하고, 통합 체크리스트(Task 8)로 수동 검증.

**Files:**
- Modify: `CAN_DRIVER.ino`

- [ ] **Step 1: 라이브러리 설치 (수동)**

Arduino IDE → 라이브러리 매니저 → "CAN_BUS_Shield" (Seeed Studio) 설치. (Keyestudio 실드는 Seeed 호환 MCP2515.) 이 라이브러리는 `mcp_can.h`, `MCP_CAN` 클래스, `CAN.sendMsgBuf`/`readMsgBuf` API 제공.

- [ ] **Step 2: 펌웨어 전체 작성**

`CAN_DRIVER.ino` 전체를 아래로 교체:
```cpp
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
const float    MAX_CURRENT_A   = 10.0;   // UI와 동일, 펌웨어단 2차 클램프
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

void parseSet(char *line) {
  char mode;
  float value;
  int run;
  if (sscanf(line, "SET %c %f %d", &mode, &value, &run) == 3) {
    speedMode = (mode == 'S');
    if (speedMode) targetSpeedRpm = (int)value;
    else           targetCurrentA = value;
    runEnabled = (run != 0);
    lastSetMs = millis();
  }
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

void printHex2(uint8_t b) {
  if (b < 0x10) Serial.print('0');
  Serial.print(b, HEX);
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

  // CAN 수신: 핸드셰이크(0x55) 응답 + 텔레메트리 전달
  if (CAN.checkReceive() == CAN_MSGAVAIL) {
    unsigned long rxId;
    uint8_t len;
    uint8_t buf[8];
    CAN.readMsgBuf(&rxId, &len, buf);
    rxId &= 0x1FFFFFFF; // 확장 ID 마스크
    if (rxId == ID_MCU_RX1 && len >= 1 && buf[0] == 0x55 && !handshaked) {
      sendHandshake();
      handshaked = true;
      Serial.println("# handshake done");
    } else {
      forwardTelemetry(rxId, buf);
    }
  }

  // 50ms 제어 프레임
  if (handshaked && millis() - lastCtrlMs >= CTRL_PERIOD_MS) {
    lastCtrlMs = millis();
    sendControlFrame();
  }
}
```

- [ ] **Step 3: 컴파일 (수동, IDE)**

Arduino IDE에서 보드=Arduino Uno 선택 후 컴파일(✓). Expected: 컴파일 성공, 에러 없음. (`mcp_can.h` 미설치면 Step 1 재확인.)

- [ ] **Step 4: Commit**

```bash
git add CAN_DRIVER.ino
git commit -m "feat: VCU firmware - handshake, 50ms control, telemetry bridge, deadman"
```

---

### Task 7: dashboard.py — PyQtGraph GUI

제어 패널 + 실시간 그래프 + 에러 인디케이터. GUI는 자동 테스트 대신 수동 실행 검증.

**Files:**
- Create: `pc/canmotor/dashboard.py`
- Create: `pc/canmotor/__main__.py`

- [ ] **Step 1: dashboard.py 작성**

`pc/canmotor/dashboard.py`:
```python
"""PyQtGraph 실시간 모터 대시보드."""
import collections
import time

import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from . import protocol
from .serial_link import SerialLink

WINDOW_SEC = 30.0
PLOTS = [
    ("bus_voltage", "BUS 전압 (V)", "y"),
    ("bus_current", "BUS 전류 (A)", "c"),
    ("phase_current", "상전류 (A)", "m"),
    ("speed", "속도 (rpm)", "g"),
    ("ctrl_temp", "컨트롤러 온도 (℃)", "r"),
    ("motor_temp", "모터 온도 (℃)", "w"),
]


class Dashboard(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("EZkontrol 모터 대시보드")
        self.link = None
        self.t0 = time.monotonic()
        self.buffers = {key: (collections.deque(), collections.deque()) for key, _, _ in PLOTS}
        self.latest = {}
        self._build_ui()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._refresh)
        self.timer.start(50)

    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QHBoxLayout(central)

        # --- 좌: 제어 패널 ---
        ctrl = QtWidgets.QVBoxLayout()
        self.port_box = QtWidgets.QComboBox()
        self.port_box.addItems(SerialLink.list_ports())
        ctrl.addWidget(QtWidgets.QLabel("시리얼 포트"))
        ctrl.addWidget(self.port_box)
        self.connect_btn = QtWidgets.QPushButton("연결")
        self.connect_btn.clicked.connect(self._connect)
        ctrl.addWidget(self.connect_btn)

        self.mode_box = QtWidgets.QComboBox()
        self.mode_box.addItems(["토크 모드 (A)", "속도 모드 (rpm)"])
        ctrl.addWidget(self.mode_box)

        self.value_spin = QtWidgets.QDoubleSpinBox()
        self.value_spin.setRange(-protocol.MAX_CURRENT_A, protocol.MAX_CURRENT_A)
        self.value_spin.setSingleStep(0.5)
        ctrl.addWidget(QtWidgets.QLabel("목표값 (음수=회생/역방향)"))
        ctrl.addWidget(self.value_spin)
        self.mode_box.currentIndexChanged.connect(self._on_mode_change)

        self.run_btn = QtWidgets.QPushButton("RUN")
        self.run_btn.setCheckable(True)
        self.run_btn.clicked.connect(self._send)
        ctrl.addWidget(self.run_btn)

        stop_btn = QtWidgets.QPushButton("⛔ STOP")
        stop_btn.setStyleSheet("background:#c00;color:white;font-size:20px;padding:18px;")
        stop_btn.clicked.connect(self._emergency_stop)
        ctrl.addWidget(stop_btn)

        self.status_label = QtWidgets.QLabel("미연결")
        ctrl.addWidget(self.status_label)

        # 에러 인디케이터
        ctrl.addWidget(QtWidgets.QLabel("에러"))
        self.error_labels = {}
        err_grid = QtWidgets.QGridLayout()
        for i, name in enumerate(protocol.all_error_names()):
            lbl = QtWidgets.QLabel(name)
            lbl.setStyleSheet("background:#444;color:#aaa;padding:2px;font-size:10px;")
            self.error_labels[name] = lbl
            err_grid.addWidget(lbl, i // 2, i % 2)
        ctrl.addLayout(err_grid)
        ctrl.addStretch()
        root.addLayout(ctrl, 0)

        # --- 우: 그래프 ---
        self.plots = {}
        self.curves = {}
        gw = pg.GraphicsLayoutWidget()
        for i, (key, title, color) in enumerate(PLOTS):
            p = gw.addPlot(row=i // 2, col=i % 2, title=title)
            p.showGrid(x=True, y=True)
            p.addLine(y=0, pen=pg.mkPen("#888", style=QtCore.Qt.DashLine))  # 0 기준선
            self.plots[key] = p
            self.curves[key] = p.plot(pen=color)
        root.addWidget(gw, 1)

    def _on_mode_change(self, idx):
        if idx == 0:
            self.value_spin.setRange(-protocol.MAX_CURRENT_A, protocol.MAX_CURRENT_A)
        else:
            self.value_spin.setRange(-protocol.MAX_SPEED_RPM, protocol.MAX_SPEED_RPM)

    def _connect(self):
        name = self.port_box.currentText()
        if not name:
            return
        self.link = SerialLink.open(name, self._on_telemetry)
        self.link.start()
        self.status_label.setText(f"연결됨: {name}")

    def _mode_char(self):
        return "T" if self.mode_box.currentIndex() == 0 else "S"

    def _send(self):
        if not self.link:
            return
        self.link.send_command(self._mode_char(), self.value_spin.value(), self.run_btn.isChecked())

    def _emergency_stop(self):
        self.run_btn.setChecked(False)
        self.value_spin.setValue(0)
        if self.link:
            self.link.send_command(self._mode_char(), 0, False)

    def _on_telemetry(self, msg):
        # 스레드 -> GUI: 최신값만 저장, 갱신은 타이머가
        self.latest[msg["type"]] = msg

    def _refresh(self):
        now = time.monotonic() - self.t0
        t1 = self.latest.get("T1")
        if t1:
            for key in ("bus_voltage", "bus_current", "phase_current", "speed"):
                self._push(key, now, t1[key])
        t2 = self.latest.get("T2")
        if t2:
            self._push("ctrl_temp", now, t2["ctrl_temp"])
            self._push("motor_temp", now, t2["motor_temp"])
            state = "RUNNING" if t2["running"] else "HALTED"
            self.status_label.setText(f"{state} | {'속도' if t2['speed_mode'] else '토크'} 모드")
            for name, active in t2["errors"].items():
                lbl = self.error_labels.get(name)
                if lbl:
                    lbl.setStyleSheet(
                        "background:#c00;color:white;padding:2px;font-size:10px;" if active
                        else "background:#444;color:#aaa;padding:2px;font-size:10px;")
        for key, _, _ in PLOTS:
            xs, ys = self.buffers[key]
            if xs:
                self.curves[key].setData(list(xs), list(ys))

    def _push(self, key, t, value):
        xs, ys = self.buffers[key]
        xs.append(t)
        ys.append(value)
        while xs and xs[0] < t - WINDOW_SEC:
            xs.popleft()
            ys.popleft()

    def closeEvent(self, event):
        if self.link:
            self.link.send_command(self._mode_char(), 0, False)
            self.link.stop()
        super().closeEvent(event)
```

- [ ] **Step 2: __main__.py 작성**

`pc/canmotor/__main__.py`:
```python
import sys

from PySide6 import QtWidgets

from .dashboard import Dashboard


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = Dashboard()
    win.resize(1200, 720)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: import/구문 검증**

Run: `cd pc && uv run python -c "import canmotor.dashboard, canmotor.__main__; print('import ok')"`
Expected: `import ok` (GUI를 띄우지 않고 import만 — 구문/의존성 오류 검출).

- [ ] **Step 4: 전체 테스트 재확인**

Run: `cd pc && uv run pytest -q`
Expected: PASS (20 passed).

- [ ] **Step 5: Commit**

```bash
git add pc/canmotor/dashboard.py pc/canmotor/__main__.py
git commit -m "feat: PyQtGraph dashboard with control panel, realtime plots, error indicators"
```

---

### Task 8: README + 통합 검증 체크리스트

**Files:**
- Create: `pc/README.md`

- [ ] **Step 1: README 작성**

`pc/README.md`:
````markdown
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
3. 시리얼 모니터(115200)에서 `# CAN init ok` / `# handshake done` 확인.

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
````

- [ ] **Step 2: Commit**

```bash
git add pc/README.md
git commit -m "docs: add README with wiring, run steps, safety checklist"
```

---

## 통합 검증 (전체 완료 후)

1. `cd pc && uv run pytest -q` → 20 passed.
2. `cd pc && uv run python -c "import canmotor.dashboard"` → import ok.
3. Arduino IDE 컴파일 성공.
4. README의 안전 체크리스트로 하드웨어 수동 검증 (무부하 → 1A → 회생 → 데드맨).

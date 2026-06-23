"""EZkontrol MCU<->VCU 변환 및 시리얼 라인 파싱 (순수 로직).

프로토콜: EZkontrol-CANBUS-MCU-to-VCU.pdf V1.0
"""

# UI 안전 상한 (배터리 보수적). 코드에서 한 곳만 수정.
MAX_CURRENT_A = 30.0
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


def all_error_names() -> list[str]:
    """에러 인디케이터 표시 순서 (err_b3 -> err_b4 -> err_b5)."""
    names = []
    for key in ("err_b3", "err_b4", "err_b5"):
        for bit in sorted(ERROR_BITS[key]):
            names.append(ERROR_BITS[key][bit])
    return names

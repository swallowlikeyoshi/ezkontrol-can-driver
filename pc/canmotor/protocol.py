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

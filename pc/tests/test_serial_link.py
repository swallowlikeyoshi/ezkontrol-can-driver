import time
from types import SimpleNamespace

from canmotor import serial_link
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


def test_heartbeat_resends_last_command():
    """펌웨어 데드맨(500ms)을 먹여주려면 마지막 명령을 주기적으로 재전송해야 한다."""
    port = FakePort([])
    link = SerialLink(port=port, on_telemetry=lambda m: None)
    link.start()
    link.send_command("T", 1.0, True)
    time.sleep(0.35)  # 하트비트 주기(100ms)의 여러 배
    link.stop()
    sets = [w for w in port.written if w == b"SET T 1.0 1\n"]
    # 즉시 1회 + 하트비트 재전송 여러 회
    assert len(sets) >= 3


def test_list_ports_filters_to_usb_serial(monkeypatch):
    """vid 있는 실제 USB 시리얼만 남기고 Bluetooth/debug 포트는 제외."""
    fake = [
        SimpleNamespace(device="/dev/cu.debug-console", vid=None),
        SimpleNamespace(device="/dev/cu.Bluetooth-Incoming-Port", vid=None),
        SimpleNamespace(device="/dev/cu.usbserial-10", vid=6790),
    ]
    monkeypatch.setattr(serial_link.list_ports, "comports", lambda: fake)
    assert SerialLink.list_ports() == ["/dev/cu.usbserial-10"]


def test_list_ports_falls_back_when_no_usb(monkeypatch):
    """USB 시리얼이 하나도 없으면 전체 목록으로 폴백(사용자가 막히지 않게)."""
    fake = [SimpleNamespace(device="/dev/cu.debug-console", vid=None)]
    monkeypatch.setattr(serial_link.list_ports, "comports", lambda: fake)
    assert SerialLink.list_ports() == ["/dev/cu.debug-console"]


def test_no_heartbeat_before_any_command():
    """명령을 한 번도 안 보냈으면 하트비트는 아무것도 쓰지 않는다(안전: HALTED 유지)."""
    port = FakePort([])
    link = SerialLink(port=port, on_telemetry=lambda m: None)
    link.start()
    time.sleep(0.25)
    link.stop()
    assert port.written == []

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

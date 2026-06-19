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

"""pyserial 백그라운드 수신 스레드 + 명령 송신(+데드맨 하트비트)."""
import threading
import time

import serial
from serial.tools import list_ports

from . import protocol

# 펌웨어 데드맨(DEADMAN_MS=500)을 먹여주기 위한 명령 재전송 주기.
# 데드맨보다 충분히 짧아야 RUN 상태가 유지된다.
HEARTBEAT_INTERVAL_S = 0.1


class SerialLink:
    def __init__(self, port, on_telemetry):
        """port: pyserial Serial 호환 객체. on_telemetry: dict 콜백."""
        self._port = port
        self._on_telemetry = on_telemetry
        self._read_thread = None
        self._write_thread = None
        self._running = False
        self._cmd_line = None  # 최신 명령. 하트비트가 주기적으로 재전송.
        self._cmd_lock = threading.Lock()

    @classmethod
    def open(cls, port_name, on_telemetry, baudrate=115200):
        port = serial.Serial(port_name, baudrate, timeout=0.1)
        return cls(port, on_telemetry)

    @staticmethod
    def list_ports():
        # 실제 USB 시리얼(vid 있음)만 노출 — Bluetooth/debug-console 등 가짜 포트는
        # 열면 termios EINVAL을 내므로 제외. 하나도 없으면 전체로 폴백.
        ports = list_ports.comports()
        usb = [p.device for p in ports if p.vid is not None]
        return usb if usb else [p.device for p in ports]

    def start(self):
        self._running = True
        self._read_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._read_thread.start()
        self._write_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._write_thread.start()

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

    def _heartbeat_loop(self):
        # 명령이 한 번이라도 설정되면, 그 명령을 주기적으로 재전송해
        # 펌웨어 데드맨이 끊기지 않게 한다(명령 전에는 아무것도 안 보냄 → HALTED 유지).
        while self._running:
            with self._cmd_lock:
                line = self._cmd_line
            if line is not None:
                try:
                    self._port.write(line.encode())
                except Exception:
                    break
            time.sleep(HEARTBEAT_INTERVAL_S)

    def send_command(self, mode, value, run):
        line = protocol.format_set_command(mode, value, run) + "\n"
        with self._cmd_lock:
            self._cmd_line = line
        try:
            self._port.write(line.encode())  # 즉시 1회(반응성)
        except Exception:
            pass

    def stop(self):
        self._running = False
        for t in (self._read_thread, self._write_thread):
            if t:
                t.join(timeout=0.5)
        try:
            self._port.close()
        except Exception:
            pass

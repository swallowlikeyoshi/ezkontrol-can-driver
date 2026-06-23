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
        # 값 변경을 즉시 반영(RUN 중이면 새 목표값으로 갱신). 하트비트가 이후 유지.
        self.value_spin.valueChanged.connect(self._send)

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

        # 펌웨어 로그/디버그(# 라인) 표시
        self.log_label = QtWidgets.QLabel("")
        self.log_label.setWordWrap(True)
        self.log_label.setStyleSheet("color:#6cf;font-size:10px;")
        ctrl.addWidget(self.log_label)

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
        log = self.latest.get("log")
        if log:
            self.log_label.setText(log["text"])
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

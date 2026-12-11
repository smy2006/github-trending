"""MainWindow —— 暗黑主题主窗口，四大功能区。

  ① 设备连接区：SN 下拉框 + 刷新 + 连接
  ② 参数配置区：包名 / 目标文本 / 轮数 / 后端 / 三条节奏滑块
  ③ 控制面板：▶ 开始执行 / ⏹ 紧急停止
  ④ 实时监控区：彩色分级日志（INFO 绿 / WARN 黄 / ERROR 红 / DEBUG 灰）

线程约定：所有 ADB / u2 调用只发生在 AutomationWorker 线程；
UI 线程仅通过 Signal 接收数据、通过 worker.stop_event 发出停止请求。
"""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QSlider, QSpinBox, QTextEdit,
    QVBoxLayout, QWidget,
)

from core.adb_manager import AdbManager, DeviceInfo
from core.worker import (
    STATUS_ERROR, STATUS_FINISHED, STATUS_IDLE, STATUS_RUNNING,
    STATUS_STOPPING, AutomationWorker,
)

_STATUS_TEXT = {
    STATUS_IDLE: "空闲",
    STATUS_RUNNING: "运行中",
    STATUS_STOPPING: "已停止（用户中断）",
    STATUS_FINISHED: "已完成",
    STATUS_ERROR: "异常终止",
}

_LOG_COLOR = {
    "INFO": "#4ade80",    # 绿
    "WARN": "#facc15",    # 黄
    "ERROR": "#f87171",   # 红（含熔断）
    "DEBUG": "#94a3b8",   # 灰
}


class MainWindow(QMainWindow):

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Android UI 自动化测试控制台")
        self.resize(980, 780)

        self.adb = AdbManager()
        self.worker: AutomationWorker | None = None
        self.current_device: DeviceInfo | None = None

        self._build_ui()
        self._bind_signals()
        self.statusBar().showMessage("就绪：请刷新设备列表并连接")
        self.refresh_devices()

    # ==================== UI 构建 ====================
    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setSpacing(10)
        root.setContentsMargins(14, 14, 14, 10)

        root.addWidget(self._build_device_box())
        root.addWidget(self._build_config_box())
        root.addWidget(self._build_control_box())
        root.addWidget(self._build_log_box(), stretch=1)
        self.setCentralWidget(central)

    # ---- ① 设备连接区 ----
    def _build_device_box(self) -> QGroupBox:
        box = QGroupBox("① 设备连接")
        lay = QHBoxLayout(box)
        lay.addWidget(QLabel("设备:"))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(300)
        lay.addWidget(self.device_combo)
        self.refresh_btn = QPushButton("刷新设备")
        self.connect_btn = QPushButton("连接")
        lay.addWidget(self.refresh_btn)
        lay.addWidget(self.connect_btn)
        lay.addStretch(1)
        self.device_info_label = QLabel("未选择设备")
        lay.addWidget(self.device_info_label)
        return box

    # ---- ② 参数配置区 ----
    def _build_config_box(self) -> QGroupBox:
        box = QGroupBox("② 参数配置")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.pkg_edit = QLineEdit()
        self.pkg_edit.setPlaceholderText(
            "被测应用包名，如 com.example.myapp（留空=操作当前前台应用）")
        form.addRow("目标包名", self.pkg_edit)

        self.text_edit = QLineEdit()
        self.text_edit.setPlaceholderText("验证用界面元素文本，如「设置」（留空跳过）")
        form.addRow("目标文本", self.text_edit)

        self.rounds_spin = QSpinBox()
        self.rounds_spin.setRange(1, 999)
        self.rounds_spin.setValue(3)
        form.addRow("执行轮数", self.rounds_spin)

        self.backend_combo = QComboBox()
        self.backend_combo.addItems(["uiautomator2（控件级）", "adb input（免部署）"])
        form.addRow("自动化后端", self.backend_combo)

        # 三条核心调节滑块
        self.delay_slider, self.delay_value = self._slider(200, 3000, 800)
        form.addRow("步骤间隔 (ms)", self._slider_row(self.delay_slider, self.delay_value))
        self.jitter_slider, self.jitter_value = self._slider(0, 100, 40)
        form.addRow("节奏抖动 (%)", self._slider_row(self.jitter_slider, self.jitter_value))
        self.swipe_slider, self.swipe_value = self._slider(200, 1200, 600)
        form.addRow("滑动时长 (ms)", self._slider_row(self.swipe_slider, self.swipe_value))
        return box

    # ---- ③ 控制面板 ----
    def _build_control_box(self) -> QGroupBox:
        box = QGroupBox("③ 控制面板")
        lay = QHBoxLayout(box)
        self.start_btn = QPushButton("▶ 开始执行")
        self.start_btn.setObjectName("startBtn")
        self.start_btn.setMinimumHeight(42)
        self.stop_btn = QPushButton("⏹ 紧急停止 (Force Stop)")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setMinimumHeight(42)
        self.stop_btn.setEnabled(False)
        lay.addWidget(self.start_btn, stretch=1)
        lay.addWidget(self.stop_btn, stretch=1)
        return box

    # ---- ④ 实时监控区 ----
    def _build_log_box(self) -> QGroupBox:
        box = QGroupBox("④ 实时监控")
        lay = QVBoxLayout(box)
        self.log_view = QTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        lay.addWidget(self.log_view)
        return box

    # ---- 滑块辅助 ----
    @staticmethod
    def _slider(minimum: int, maximum: int, value: int) -> tuple[QSlider, QLabel]:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(minimum, maximum)
        s.setValue(value)
        v = QLabel(str(value))
        s.valueChanged.connect(v.setNum)
        return s, v

    @staticmethod
    def _slider_row(slider: QSlider, value: QLabel) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(slider, stretch=1)
        lay.addWidget(value)
        return w

    # ==================== 信号槽绑定 ====================
    def _bind_signals(self) -> None:
        self.refresh_btn.clicked.connect(self.refresh_devices)
        self.connect_btn.clicked.connect(self.connect_device)
        self.start_btn.clicked.connect(self.start_run)
        self.stop_btn.clicked.connect(self.emergency_stop)

    # ==================== ① 设备区动作 ====================
    def refresh_devices(self) -> None:
        self.device_combo.clear()
        try:
            devices = self.adb.list_devices()
        except Exception as exc:
            self.append_log("ERROR",
                            f"无法连接 adb server: {exc}（请确认 platform-tools "
                            f"已安装、adb server 已启动）")
            return
        if not devices:
            self.append_log("WARN", "未发现任何设备，请检查 USB 调试 / 无线调试连接")
            return
        for d in devices:
            label = f"{d.serial}  [{d.state}]" + (f"  {d.model}" if d.model else "")
            self.device_combo.addItem(label, d)
        self.append_log("INFO", f"发现 {len(devices)} 台设备")

    def connect_device(self) -> None:
        dev: DeviceInfo | None = self.device_combo.currentData()
        if dev is None:
            self.append_log("WARN", "设备列表为空，请先刷新")
            return
        if not dev.ready:
            self.append_log("WARN", f"设备 {dev.serial} 状态为 {dev.state}，无法连接"
                            + ("（请在手机上确认 USB 调试授权）" if dev.state == "unauthorized" else ""))
            return
        try:
            self.adb.shell(dev.serial, "echo ok")
        except Exception as exc:
            self.append_log("ERROR", f"设备 {dev.serial} 通信失败: {exc}")
            return
        self.current_device = dev
        self.device_info_label.setText(f"已连接: {dev.model}  Android {dev.version}")
        self.append_log("INFO", f"设备已连接: {dev.serial}")

    # ==================== ③ 控制区动作 ====================
    def start_run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.append_log("WARN", "已有任务在运行中")
            return
        if self.current_device is None:
            self.append_log("WARN", "请先连接设备")
            return

        backend = "u2" if self.backend_combo.currentIndex() == 0 else "adb"
        self.worker = AutomationWorker(
            serial=self.current_device.serial,
            package=self.pkg_edit.text(),
            target_text=self.text_edit.text(),
            rounds=self.rounds_spin.value(),
            pacer_ms=self.delay_slider.value(),
            jitter_ratio=self.jitter_slider.value() / 100.0,
            swipe_ms=self.swipe_slider.value(),
            backend=backend,
        )
        # Signal/Slot：子线程日志与状态跨线程投递到 UI（自动队列连接，线程安全）
        self.worker.log_signal.connect(self.append_log)
        self.worker.status_signal.connect(self.on_status_changed)
        self.worker.progress_signal.connect(self.on_progress)
        self.worker.finished.connect(self.on_worker_finished)

        self._set_running(True)
        self.append_log("INFO", "启动 AutomationWorker …")
        self.worker.start()

    def emergency_stop(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            return
        self.append_log("WARN", ">>> 紧急停止请求已发出，将在当前动作结束后安全退出 <<<")
        # 线程安全急停：只设置标志位，不 kill 线程，设备不会卡死在动作中间
        self.worker.stop_event.set()
        self.stop_btn.setEnabled(False)
        self.stop_btn.setText("停止中…")

    # ==================== Worker 回调（Slot） ====================
    def on_status_changed(self, code: int) -> None:
        self.statusBar().showMessage(f"状态: {_STATUS_TEXT.get(code, str(code))}")

    def on_progress(self, current: int, total: int) -> None:
        self.statusBar().showMessage(f"进度: 第 {current}/{total} 轮")

    def on_worker_finished(self) -> None:
        self._set_running(False)
        self.append_log("INFO", "任务结束，控制权已交还 UI")
        self.worker = None

    def _set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.stop_btn.setText("⏹ 紧急停止 (Force Stop)")
        for w in (self.pkg_edit, self.text_edit, self.rounds_spin,
                  self.backend_combo, self.device_combo,
                  self.refresh_btn, self.connect_btn):
            w.setEnabled(not running)

    # ==================== ④ 日志渲染 ====================
    def append_log(self, level: str, message: str) -> None:
        """按级别着色追加日志（INFO 绿 / WARN 黄 / ERROR 红 / DEBUG 灰）。"""
        color = _LOG_COLOR.get(level, "#cbd5e1")
        ts = time.strftime("%H:%M:%S")
        self.log_view.append(
            f'<span style="color:#64748b">{ts}</span>  '
            f'<span style="color:{color};font-weight:bold">[{level}]</span>  '
            f'<span style="color:#d7e2f2">{html.escape(str(message))}</span>'
        )
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ==================== 退出保护 ====================
    def closeEvent(self, event) -> None:  # noqa: N802
        if self.worker is not None and self.worker.isRunning():
            ret = QMessageBox.question(
                self, "任务运行中", "后台任务仍在运行，是否请求停止并退出？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if ret != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.worker.stop_event.set()
            self.worker.wait(8000)
        event.accept()

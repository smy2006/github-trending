"""AutomationWorker(QThread) —— 底层自动化的唯一宿主线程。

线程模型：
  * UI 线程绝不直接触碰 ADB / uiautomator2，保证界面永不卡死；
  * Worker 通过 Signal 把日志 / 状态 / 进度推回 UI（跨线程队列投递，线程安全）；
  * 急停：MainWindow 调 worker.stop_event.set()，Worker 与 Driver 在每个动作
    边界轮询该标志 -> 抛 DriverStopped -> finally 清理 -> 线程自然退出。
    绝不从外部 terminate/kill 线程，避免设备停在失控的中间状态。
"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from core.adb_manager import AdbManager
from core.crash_watcher import CrashWatcher
from core.driver import AndroidDriver, DriverStopped
from core.fsm import ABORTED, TaskError
from core.gesture import HumanizedPacer
from tasks.demo_task import TaskSpec, build_demo_fsm

# status_signal 使用的任务状态码
STATUS_IDLE = 0
STATUS_RUNNING = 1
STATUS_STOPPING = 2       # 用户主动停止后结束
STATUS_FINISHED = 3       # 正常跑完全部轮次
STATUS_ERROR = 4          # 断言失败 / 未预期异常


class AutomationWorker(QThread):
    """一个 Worker 实例 = 一次完整测试会话（可跑多轮）。"""

    log_signal = Signal(str, str)        # (level, message) -> 日志监控区
    status_signal = Signal(int)          # 状态码 -> 状态栏
    progress_signal = Signal(int, int)   # (当前轮, 总轮数) -> 状态栏

    def __init__(self, serial: str, package: str, target_text: str,
                 rounds: int, pacer_ms: int, jitter_ratio: float,
                 swipe_ms: int, backend: str = "u2", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AutomationWorker")
        self.serial = serial
        self.package = package.strip()
        self.target_text = target_text.strip()
        self.rounds = max(1, rounds)
        self.pacer_ms = pacer_ms
        self.jitter_ratio = jitter_ratio
        self.swipe_ms = swipe_ms
        self.backend = backend
        # 急停标志：UI 线程 set()，本线程在动作边界轮询（threading.Event 线程安全）
        self.stop_event = threading.Event()
        self._shot_dir = Path(__file__).resolve().parent.parent / "screenshots"
        self._shot_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 日志出口 ----------
    def log(self, level: str, message: str) -> None:
        self.log_signal.emit(level, message)

    # ---------- 崩溃熔断回调（由 CrashWatcher 线程调用） ----------
    def _on_crash(self, line: str) -> None:
        self.log("ERROR", f"熔断: 检测到被测应用崩溃/ANR -> {line}")
        self.stop_event.set()

    # ==================== 线程主体 ====================
    def run(self) -> None:
        final_status = STATUS_FINISHED
        driver: AndroidDriver | None = None
        watcher: CrashWatcher | None = None
        self.status_signal.emit(STATUS_RUNNING)
        try:
            adb = AdbManager()
            self._ensure_device(adb)

            driver = AndroidDriver(self.serial, self.stop_event,
                                   backend=self.backend,
                                   swipe_duration_ms=self.swipe_ms)
            driver.connect()

            pacer = HumanizedPacer(self.pacer_ms, self.jitter_ratio, self.stop_event)
            spec = TaskSpec(package=self.package, target_text=self.target_text,
                            shot_dir=self._shot_dir, log=self.log)
            fsm = build_demo_fsm(driver, pacer, spec)

            if self.package:
                watcher = CrashWatcher(self.serial, self.package,
                                       self.stop_event, self._on_crash)
                watcher.start()
                self.log("INFO", "崩溃/ANR 监听已启动 (logcat)")

            stopped = False
            for i in range(1, self.rounds + 1):
                if self.stop_event.is_set():        # 轮次边界急停检查
                    stopped = True
                    break
                self.progress_signal.emit(i, self.rounds)
                result = fsm.run(driver, ctx={"round": i})
                if result == ABORTED:               # FSM 循环内响应急停
                    stopped = True
                    break
            if stopped:
                final_status = STATUS_STOPPING
                self.log("WARN", "执行已中断，正在安全退出…")

        except DriverStopped:                       # 动作执行中途收到急停
            final_status = STATUS_STOPPING
            self.log("WARN", "执行已被紧急停止，正在安全退出…")
        except TaskError as exc:                    # 测试断言失败
            final_status = STATUS_ERROR
            self.log("ERROR", f"测试失败: {exc}")
        except Exception as exc:                    # 兜底：任何异常不允许挂死 UI
            final_status = STATUS_ERROR
            self.log("ERROR", f"未预期异常: {type(exc).__name__}: {exc}")
        finally:
            if watcher is not None:
                watcher.stop()
                watcher.join(timeout=2.0)
            if driver is not None:
                driver.close()

        self.status_signal.emit(final_status)
        self.log("INFO", "Worker 线程已退出")

    def _ensure_device(self, adb: AdbManager) -> None:
        info = {d.serial: d for d in adb.list_devices()}.get(self.serial)
        if info is None or not info.ready:
            raise TaskError(f"设备 {self.serial} 不在线或未授权 (unauthorized)")
        self.log("INFO", f"设备在线: {info.serial} "
                         f"({info.model} Android {info.version})")

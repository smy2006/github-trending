"""被测应用崩溃 / ANR 监听（fail-fast 熔断）。

设计目标：测试过程中，一旦被测应用发生 FATAL EXCEPTION、ANR 或进程死亡，
立即触发 stop_event 让整轮测试快速失败（fail-fast），避免脚本在坏状态上
继续跑导致误判。属于测试质量保障机制，与任何第三方平台无关。
"""
from __future__ import annotations

import logging
import re
import subprocess
import threading

logger = logging.getLogger(__name__)


class CrashWatcher(threading.Thread):
    """后台线程：流式读取 adb logcat，按规则匹配崩溃特征。"""

    def __init__(self, serial: str, package: str, stop_event: threading.Event,
                 on_crash) -> None:
        super().__init__(daemon=True, name=f"crash-watcher-{serial}")
        self.serial = serial
        self.package = package
        self.stop_event = stop_event        # 与 Worker 共享的全局急停标志
        self.on_crash = on_crash            # 命中时的回调（Worker 内转红色日志）
        self._proc: subprocess.Popen | None = None
        self._internal_stop = threading.Event()
        pkg = re.escape(package)
        self._patterns = [
            re.compile(rf"ANR in .*{pkg}"),                # 应用无响应
            re.compile(rf"Process {pkg}[ :].*has died"),   # 进程被系统杀死
        ]

    # ---------- 线程主体 ----------
    def run(self) -> None:
        cmd = ["adb", "-s", self.serial, "logcat", "-v", "brief"]
        try:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, errors="ignore")
        except FileNotFoundError:
            logger.warning("adb 不在 PATH 中，崩溃监听未启动")
            return

        fatal_pending = False   # AndroidRuntime 堆栈段跟踪：FATAL EXCEPTION 的下一行
        for line in self._proc.stdout:    # 阻塞式逐行读取；stop() 时随进程终止而解除
            if self._internal_stop.is_set():
                break
            text = line.strip()

            # FATAL EXCEPTION 本身不带进程名，需跟进 "Process: <pkg>, PID: xxx" 行
            if "FATAL EXCEPTION" in text:
                fatal_pending = True
                continue
            if fatal_pending:
                if "Process:" in text and self.package in text:
                    self.on_crash(text)
                    return
                if "AndroidRuntime" not in text:
                    fatal_pending = False   # 堆栈段结束，复位
                continue

            for pat in self._patterns:
                if pat.search(text):
                    self.on_crash(text)
                    return
        logger.debug("CrashWatcher 已退出")

    # ---------- 停止 ----------
    def stop(self) -> None:
        self._internal_stop.set()
        if self._proc is not None:
            self._proc.terminate()

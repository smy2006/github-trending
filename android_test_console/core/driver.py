"""AndroidDriver —— 统一的设备操作入口（触控 / 查找 / 应用控制 / 截图）。

双后端设计：
  * backend="u2"  : uiautomator2，支持控件级查找（text / xpath）、中文输入、
                    截图；首次连接会自动向设备部署 u2 server。
  * backend="adb" : 纯 adb input 命令，零部署（仅支持坐标级操作与英文输入）。

安全设计：
  * 所有动作执行前检查 stop_event -> 命中即抛 DriverStopped，
    Worker 捕获后有序退出，设备不会停留在失控的中间状态；
  * _lock 串行化触控动作，避免并发调用导致指令交错。
"""
from __future__ import annotations

import logging
import re
import subprocess
import threading
from pathlib import Path
from typing import Optional

import uiautomator2 as u2

from .gesture import sample_natural_swipe

logger = logging.getLogger(__name__)

# Android 按键码
KEY_BACK, KEY_HOME = "4", "3"


class DriverStopped(Exception):
    """急停触发时抛出，Worker 捕获后走安全退出流程。"""


class AndroidDriver:
    """对 uiautomator2 / adb input 的统一封装，向上层暴露稳定 API。"""

    def __init__(self, serial: str, stop_event: threading.Event,
                 backend: str = "u2", swipe_duration_ms: int = 600) -> None:
        self.serial = serial
        self.stop_event = stop_event
        self.backend = backend
        self.swipe_duration_ms = swipe_duration_ms
        self._d: Optional[u2.Device] = None
        self._lock = threading.Lock()

    # ==================== 生命周期 ====================
    def connect(self) -> None:
        self._check_stop()
        if self.backend == "adb":
            self._d = None
            logger.info("使用 adb input 后端（不向设备部署 u2 server）")
            return
        self._d = u2.connect(self.serial)
        self._d.implicitly_wait(8.0)     # 控件查找全局隐式等待
        w, h = self.window_size()
        logger.info("u2 已连接 %s，屏幕分辨率 %dx%d", self.serial, w, h)

    def close(self) -> None:
        self._d = None

    def _check_stop(self) -> None:
        if self.stop_event.is_set():
            raise DriverStopped("收到紧急停止信号")

    def _require_u2(self) -> u2.Device:
        if self._d is None:
            raise RuntimeError("当前后端为 adb，不支持控件级操作；请切换到 u2 后端")
        return self._d

    # ==================== adb 后端基础命令 ====================
    def _adb_input(self, args: list[str]) -> None:
        subprocess.run(["adb", "-s", self.serial, *args],
                       check=False, capture_output=True, timeout=15)

    def _adb_current_package(self) -> str:
        out = subprocess.run(
            ["adb", "-s", self.serial, "shell",
             'dumpsys activity activities | grep -E "mResumedActivity|mFocusedActivity"'],
            capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"u0 (\S+)/", out)
        return m.group(1) if m else ""

    # ==================== 应用控制 ====================
    def launch_app(self, package: str, activity: str | None = None) -> None:
        self._check_stop()
        if self._d is not None:
            self._d.app_start(package, activity)
        else:
            self._adb_input(["shell", "monkey", "-p", package,
                             "-c", "android.intent.category.LAUNCHER", "1"])
        logger.info("启动应用: %s", package)

    def stop_app(self, package: str) -> None:
        self._check_stop()
        if self._d is not None:
            self._d.app_stop(package)
        else:
            self._adb_input(["shell", "am", "force-stop", package])
        logger.info("停止应用: %s", package)

    def current_package(self) -> str:
        if self._d is not None:
            return self._d.app_current().get("package", "")
        return self._adb_current_package()

    def window_size(self) -> tuple[int, int]:
        if self._d is not None:
            w, h = self._d.window_size()
            return int(w), int(h)
        out = subprocess.run(["adb", "-s", self.serial, "shell", "wm", "size"],
                             capture_output=True, text=True, timeout=10).stdout
        for token in out.split():          # 形如 "Physical size: 1080x2400"
            if "x" in token and token[0].isdigit():
                w, h = token.strip().split("x")
                return int(w), int(h)
        return 1080, 1920                  # 兜底分辨率

    # ==================== 触控动作 ====================
    def tap(self, x: int, y: int) -> None:
        with self._lock:
            self._check_stop()
            if self._d is not None:
                self._d.click(x, y)
            else:
                self._adb_input(["shell", "input", "tap", str(x), str(y)])
        logger.debug("tap(%s, %s)", x, y)

    def swipe(self, sx: int, sy: int, ex: int, ey: int,
              duration_ms: int | None = None) -> None:
        dur = int(duration_ms or self.swipe_duration_ms)
        with self._lock:
            self._check_stop()
            if self._d is not None:
                self._d.swipe(sx, sy, ex, ey, duration=dur / 1000.0)
            else:
                self._adb_input(["shell", "input", "swipe",
                                 str(sx), str(sy), str(ex), str(ey), str(dur)])
        logger.debug("swipe (%d,%d)->(%d,%d) %dms", sx, sy, ex, ey, dur)

    def natural_swipe(self, sx: int, sy: int, ex: int, ey: int,
                      duration_ms: int | None = None) -> None:
        """带随机扰动的自然滑动（端点 ±8px、时长 ±15%），用于手势响应类测试。"""
        spec = sample_natural_swipe(sx, sy, ex, ey,
                                    duration_ms or self.swipe_duration_ms)
        self.swipe(spec.sx, spec.sy, spec.ex, spec.ey, spec.duration_ms)

    def input_text(self, text: str) -> None:
        with self._lock:
            self._check_stop()
            if self._d is not None:
                self._d.send_keys(text, clear=True)
            else:
                # adb input text 不支持中文与空格
                self._adb_input(["shell", "input", "text", text])

    def back(self) -> None:
        self._check_stop()
        if self._d is not None:
            self._d.press("back")
        else:
            self._adb_input(["shell", "input", "keyevent", KEY_BACK])

    def home(self) -> None:
        self._check_stop()
        if self._d is not None:
            self._d.press("home")
        else:
            self._adb_input(["shell", "input", "keyevent", KEY_HOME])

    # ==================== 元素查找（仅 u2 后端） ====================
    def wait_text(self, text: str, timeout: float = 8.0) -> bool:
        d = self._require_u2()
        self._check_stop()
        return bool(d(text=text).wait(timeout=timeout))

    def click_text(self, text: str, timeout: float = 8.0) -> bool:
        """按界面文本容错查找并点击；找不到返回 False 而非抛异常，便于任务降级。"""
        d = self._require_u2()
        self._check_stop()
        obj = d(text=text)
        if obj.wait(timeout=timeout):
            obj.click()
            return True
        return False

    def click_xpath(self, xpath: str, timeout: float = 8.0) -> bool:
        """XPath 容错查找：定位失败返回 False，由任务自行决定降级策略。"""
        d = self._require_u2()
        self._check_stop()
        sel = d.xpath(xpath)
        if sel.wait(timeout=timeout):
            sel.click()
            return True
        return False

    # ==================== 取证 ====================
    def screenshot(self, path: str) -> str:
        self._check_stop()
        if self._d is not None:
            self._d.screenshot().save(path)
        else:
            raw = subprocess.run(["adb", "-s", self.serial, "exec-out", "screencap", "-p"],
                                 capture_output=True, timeout=20).stdout
            Path(path).write_bytes(raw)
        logger.info("截图: %s", path)
        return path

"""手势轨迹与操作节奏 —— 通用测试真实性组件。

用途：让自动化测试中的触控行为更接近真人输入，从而验证被测应用对真实手势
（惯性滑动、非固定节奏点击等）的响应是否正确。仅此而已——本模块不包含、
也不得用于规避任何第三方平台的检测机制。
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class SwipeSpec:
    """一次滑动的完整参数（起点 / 终点 / 时长，含随机扰动）。"""

    sx: int
    sy: int
    ex: int
    ey: int
    duration_ms: int


@dataclass
class BezierSwipe:
    """三次贝塞尔轨迹采样器（扩展点保留）。

    当前 u2 / adb 后端均为「单段 swipe + 端点扰动」近似；当未来后端支持
    连续 MotionEvent 注入（如 minitouch / sendevent）时，可用 points()
    输出的轨迹逐点下发。P1/P2 为带随机扰动的控制点，采样沿 smoothstep
    包络（慢-快-慢）进行，模拟手指加速-减速的自然节奏。
    """

    start: tuple[int, int]
    end: tuple[int, int]
    jitter: float = 0.15      # 控制点扰动比例 0~1
    samples: int = 24         # 轨迹采样点数量

    def points(self) -> list[tuple[int, int]]:
        x0, y0 = self.start
        x1, y1 = self.end
        dx, dy = x1 - x0, y1 - y0
        rnd = random.uniform
        p1 = (x0 + dx * 0.25 * (1 + rnd(-self.jitter, self.jitter)),
              y0 + dy * 0.25 * (1 + rnd(-self.jitter, self.jitter)))
        p2 = (x0 + dx * 0.75 * (1 + rnd(-self.jitter, self.jitter)),
              y0 + dy * 0.75 * (1 + rnd(-self.jitter, self.jitter)))
        out: list[tuple[int, int]] = []
        for i in range(1, self.samples + 1):
            t = i / self.samples
            e = t * t * (3 - 2 * t)          # smoothstep 包络：慢-快-慢
            out.append((int(BezierSwipe._cubic(x0, p1[0], p2[0], x1, e)),
                        int(BezierSwipe._cubic(y0, p1[1], p2[1], y1, e))))
        return out

    @staticmethod
    def _cubic(a: float, b: float, c: float, d: float, t: float) -> float:
        return ((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b
                + 3 * (1 - t) * t * t * c + t * t * t * d)


class HumanizedPacer:
    """步骤间随机延迟控制器：基础延迟 × 高斯抖动。

    目的：给被测应用留出渲染 / 加载时间，防止测试脚本跑得比 UI 状态变化
    更快，同时便于验证应用在非固定节奏输入下的行为稳定性。
    等待过程每 100ms 轮询一次急停事件，保证紧急停止能在等待期立即生效。
    """

    def __init__(self, base_ms: int = 800, jitter_ratio: float = 0.4,
                 stop_event=None) -> None:
        self.base_ms = max(100, int(base_ms))
        self.jitter_ratio = min(max(jitter_ratio, 0.0), 1.0)
        self.stop_event = stop_event

    def wait(self) -> None:
        mean = self.base_ms / 1000.0
        delay = max(0.05, random.gauss(mean, mean * self.jitter_ratio))
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline:
            if self.stop_event is not None and self.stop_event.is_set():
                return
            time.sleep(min(0.1, deadline - time.monotonic()))


def sample_natural_swipe(sx: int, sy: int, ex: int, ey: int,
                         base_ms: int) -> SwipeSpec:
    """在给定起止点基础上叠加随机扰动：端点 ±8px、时长 ±15%。"""
    jx = random.randint(-8, 8)
    jy = random.randint(-8, 8)
    dur = max(120, int(base_ms * random.uniform(0.85, 1.15)))
    return SwipeSpec(sx + jx, sy + jy, ex + jx, ey + jy, dur)

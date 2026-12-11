"""极简有限状态机（FSM）：驱动测试任务的状态流转。

约定：
  * 每个状态注册一个 handler(driver, ctx) -> str；
  * 返回值是下一个状态名；STAY 表示在本状态内继续循环；
    DONE / ABORTED 表示正常结束 / 急停结束；
  * handler 内可随时抛出 DriverStopped（急停穿透）或 TaskError（断言失败），
    由 Worker 统一捕获处理。
"""
from __future__ import annotations

import logging
from typing import Callable

STAY = "__stay__"
DONE = "__done__"
ABORTED = "__aborted__"

# handler 签名：(driver, ctx) -> 下一状态名
Handler = Callable[[object, dict], str]


class TaskError(Exception):
    """任务预期失败（例如断言不通过、应用始终未就绪）。"""


class StateMachine:
    """显式状态表 + 单步驱动循环，避免回调嵌套地狱。"""

    def __init__(self, log: Callable[[str, str], None] | None = None) -> None:
        self._handlers: dict[str, Handler] = {}
        self._log = log or (lambda level, msg: logging.getLogger(__name__).info(msg))

    def register(self, name: str, handler: Handler) -> None:
        self._handlers[name] = handler

    def run(self, driver, ctx: dict, start: str = "prepare") -> str:
        """从 start 状态开始驱动，直到 DONE / ABORTED。"""
        state = start
        visits: dict[str, int] = {}
        while True:
            if driver.stop_event.is_set():          # 每轮循环先看急停标志
                return ABORTED
            handler = self._handlers.get(state)
            if handler is None:
                raise TaskError(f"FSM 未注册状态: {state}")
            visits[state] = visits.get(state, 0) + 1
            if visits[state] > 10_000:              # 防御状态死循环的兜底闸
                raise TaskError(f"状态 {state} 循环次数超限，疑似死循环")
            try:
                state = handler(driver, ctx)
            except TaskError:
                self._log("ERROR", f"FSM 在状态 {state} 触发失败")
                raise
            if state in (DONE, ABORTED):
                return state

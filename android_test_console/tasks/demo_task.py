"""示例测试任务 FSM：启动 -> 就绪等待 -> 浏览滑动 -> 可选交互 -> 验证截图 -> 报告。

状态流转图：

  prepare -> launch -> wait_ready --(前台不符且重试<=3)--> launch
                              |
                              v
                           browse --(STAY 循环 N 次)--> interact --> verify --> report --> DONE

要新增自己的测试任务：仿照 build_demo_fsm 注册一组状态即可，Worker 无需改动。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.fsm import DONE, STAY, StateMachine, TaskError


@dataclass
class TaskSpec:
    """一次演示任务的参数与回调（与 Worker 解耦，便于单独复用）。"""

    package: str                          # 被测应用包名，可为空
    target_text: str                      # 验证用界面文本，可为空
    shot_dir: Path                        # 截图输出目录
    log: Callable[[str, str], None]       # 日志回调 (level, message)
    swipe_total: int = 5                  # 每轮浏览滑动次数


def build_demo_fsm(driver, pacer, spec: TaskSpec) -> StateMachine:
    fsm = StateMachine(log=spec.log)

    # ---------- prepare：初始化本轮上下文 ----------
    def prepare(d, ctx) -> str:
        ctx["swipes"] = 0
        ctx["launch_retries"] = 0
        spec.log("INFO", f"[轮 {ctx['round']}] FSM 启动: prepare -> launch")
        return "launch"

    # ---------- launch：拉起被测应用（冷启动路径） ----------
    def launch(d, ctx) -> str:
        if spec.package:
            spec.log("INFO", f"启动被测应用: {spec.package}")
            d.launch_app(spec.package)
        else:
            spec.log("WARN", "未配置包名，直接操作当前前台应用")
        return "wait_ready"

    # ---------- wait_ready：等待应用就绪（前台包名校验，最多重试 3 次） ----------
    def wait_ready(d, ctx) -> str:
        pacer.wait()                       # 给启动/渲染留出时间（可被急停打断）
        cur = d.current_package()
        if spec.package and cur != spec.package:
            ctx["launch_retries"] += 1
            if ctx["launch_retries"] > 3:
                raise TaskError(f"应用始终未到前台: 当前为 {cur}")
            spec.log("WARN", f"前台 {cur} != 目标 {spec.package}，"
                             f"重试({ctx['launch_retries']}/3)")
            return "launch"
        spec.log("INFO", f"前台应用就绪: {cur}")
        return "browse"

    # ---------- browse：自然滑动浏览界面（STAY 循环） ----------
    def browse(d, ctx) -> str:
        if ctx["swipes"] >= spec.swipe_total:
            spec.log("INFO", "浏览完成 -> interact")
            return "interact"
        w, h = d.window_size()
        # 从屏幕中下部向上滑动，模拟列表浏览手势
        d.natural_swipe(w // 2, int(h * 0.72), w // 2, int(h * 0.26))
        ctx["swipes"] += 1
        spec.log("DEBUG", f"浏览滑动 {ctx['swipes']}/{spec.swipe_total}")
        pacer.wait()
        return STAY

    # ---------- interact：可选的目标文本点击验证 ----------
    def interact(d, ctx) -> str:
        if spec.target_text:
            if d.backend == "adb":
                spec.log("WARN", "adb 后端不支持文本定位，跳过交互验证")
            else:
                ok = d.click_text(spec.target_text, timeout=6.0)
                spec.log("INFO" if ok else "WARN",
                         f"点击目标文本 '{spec.target_text}': "
                         + ("成功" if ok else "未找到，跳过"))
                pacer.wait()
        return "verify"

    # ---------- verify：截图取证 + 前台包名断言 ----------
    def verify(d, ctx) -> str:
        shot = spec.shot_dir / f"round{ctx['round']}_{time.strftime('%H%M%S')}.png"
        d.screenshot(str(shot))
        spec.log("INFO", f"验证截图: {shot.name}")
        if spec.package:
            cur = d.current_package()
            if cur != spec.package:
                raise TaskError(f"断言失败: 前台为 {cur}，期望 {spec.package}")
            spec.log("INFO", "断言通过: 前台包名一致")
        return "report"

    # ---------- report：输出本轮摘要 ----------
    def report(d, ctx) -> str:
        spec.log("INFO", f"[轮 {ctx['round']}] 完成: 滑动 {ctx['swipes']} 次, "
                         f"截图目录 {spec.shot_dir}")
        return DONE

    for name, fn in [("prepare", prepare), ("launch", launch),
                     ("wait_ready", wait_ready), ("browse", browse),
                     ("interact", interact), ("verify", verify),
                     ("report", report)]:
        fsm.register(name, fn)
    return fsm

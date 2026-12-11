"""程序入口 —— Android UI 自动化测试控制台。

使用前提：
  1. 已安装 Android Platform-Tools，`adb devices` 能看到目标设备；
  2. 设备已开启 USB 调试（无线设备可用 adb connect <ip:port> 预先接入）；
  3. pip install -r requirements.txt

运行：
  python main.py

说明：
  * 选择 uiautomator2 后端时，首次连接会自动向设备部署 u2 server（需数秒）；
  * 仅将本工具用于自有应用 / 已授权设备的自动化测试。
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import apply_theme


def main() -> int:
    # 库日志收敛：第三方库噪音进入 stderr，避免干扰控制台
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
    logging.getLogger("uiautomator2").setLevel(logging.WARNING)

    # HiDPI：按系统缩放因子完整渲染，避免高分屏界面模糊
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    apply_theme(app)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

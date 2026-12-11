"""QSS 暗黑主题 —— 集中管理全部样式，主窗口代码零内联样式。"""

DARK_QSS = """
/* ---------- 全局 ---------- */
* {
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMainWindow { background: #0f172a; }
QWidget { color: #cbd5e1; }

/* ---------- 分组面板 ---------- */
QGroupBox {
    background: #111a2e;
    border: 1px solid #1f2c47;
    border-radius: 10px;
    margin-top: 14px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #e2e8f0;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #7dd3fc;
}

/* ---------- 输入控件 ---------- */
QLineEdit, QSpinBox, QComboBox {
    background: #0b1220;
    border: 1px solid #24344f;
    border-radius: 6px;
    padding: 6px 8px;
    color: #e2e8f0;
    selection-background-color: #2563eb;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: #38bdf8; }
QComboBox QAbstractItemView {
    background: #0b1220;
    color: #e2e8f0;
    selection-background-color: #1d4ed8;
    border: 1px solid #24344f;
}

/* ---------- 按钮 ---------- */
QPushButton {
    background: #1e293b;
    color: #e2e8f0;
    border: 1px solid #24344f;
    border-radius: 6px;
    padding: 7px 14px;
}
QPushButton:hover { background: #273449; }
QPushButton:pressed { background: #1a2436; }
QPushButton:disabled { color: #64748b; background: #141d31; border-color: #1e2a42; }

QPushButton#startBtn {
    background: #166534; border: 1px solid #22c55e; font-weight: 700; font-size: 14px;
}
QPushButton#startBtn:hover { background: #15803d; }
QPushButton#startBtn:disabled { background: #143524; border-color: #1e4a30; }

QPushButton#stopBtn {
    background: #7f1d1d; border: 1px solid #ef4444; font-weight: 700; font-size: 14px;
}
QPushButton#stopBtn:hover { background: #991b1b; }
QPushButton#stopBtn:disabled { background: #2a1416; border-color: #4a2024; }

/* ---------- 滑块 ---------- */
QSlider::groove:horizontal {
    height: 6px;
    background: #1e293b;
    border-radius: 3px;
}
QSlider::sub-page:horizontal { background: #0ea5e9; border-radius: 3px; }
QSlider::handle:horizontal {
    width: 14px;
    margin: -5px 0;
    background: #38bdf8;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover { background: #7dd3fc; }

/* ---------- 日志监控区 ---------- */
QTextEdit#logView {
    background: #080d18;
    color: #e2e8f0;
    border: 1px solid #24344f;
    border-radius: 8px;
    font-family: "JetBrains Mono", "Cascadia Mono", Consolas, monospace;
    font-size: 12px;
}

/* ---------- 滚动条 / 状态栏 ---------- */
QScrollBar:vertical { background: #0b1220; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #334155; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #475569; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QStatusBar { background: #0b1220; color: #94a3b8; }
QToolTip {
    background: #1e293b; color: #e2e8f0;
    border: 1px solid #38bdf8; padding: 4px;
}
"""


def apply_theme(app) -> None:
    """为整个应用安装暗黑主题。"""
    app.setStyleSheet(DARK_QSS)

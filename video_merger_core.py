"""
╔══════════════════════════════════════════════════════════════════════╗
║                    VideoMergerPro - UI 主程序                       ║
║             PySide6 界面层（业务逻辑在 _core_engine.pyd）            ║
╚══════════════════════════════════════════════════════════════════════╝

文件结构（拆分后）：
─────────────────────────────────────────────────────────────────────
  _core_engine.py (.pyd)   纯 Python 业务逻辑（无 Qt 依赖，可安全编译）
    ├─ 工具函数            get_unique_filename / get_app_data_path 等
    ├─ 资产状态管理        TaskLocalRandomPool / AssetStateManager
    ├─ 配置管理器          ConfigManager
    ├─ NVIDIA 加速器       NvidiaAccelerator
    ├─ FFmpeg 命令构建器   FFmpegCommandBuilder
    ├─ 智能素材拉取器      SmartAssetFetcher
    ├─ 任务数据模型        VideoMergeTask
    └─ 组合生成器          ComboGen / MathMapper

  video_merger_core.py     PySide6 UI 层（本文件）
    ├─ PySide6 兼容层      BooleanVar / messagebox / filedialog 等
    ├─ 样式表与主题        DARK/LIGHT_STYLESHEET
    ├─ UI 控件             PathEntryWithDnD / CompatTreeWidget
    ├─ 对话框              ColorPickerDialog / QueueEditDialog / NamingRegexDialog
    └─ 主窗口              VideoMergerApp (QMainWindow)
─────────────────────────────────────────────────────────────────────
"""

# ★ 从核心引擎导入所有业务逻辑（_core_engine.py 或 _core_engine.pyd）
from _core_engine import *

# ★ UI 层仍需的标准库（import * 不会导出 import 语句）
import sys
import os
import json
import time
import threading
import re
import shutil
import copy
import math
import random
import subprocess
import tempfile
import uuid
import hashlib
import datetime
import traceback
import platform
import winreg
import logging
import atexit
try:
    import winsound
except ImportError:
    winsound = None


# ========== PySide6 + 兼容层 ==========
# ========== PySide6 导入 + 兼容层 ==========
try:
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QGridLayout, QLabel, QLineEdit, QPushButton, QCheckBox, QComboBox,
        QListWidget, QListWidgetItem, QTextEdit, QProgressBar, QScrollArea,
        QSplitter, QGroupBox, QFrame, QDialog, QMenu, QSizePolicy,
        QFileDialog, QMessageBox, QInputDialog, QColorDialog, QAbstractItemView,
        QSpacerItem, QStyle, QSpinBox, QStyledItemDelegate,
        QTreeWidget, QTreeWidgetItem, QHeaderView
    )
    from PySide6.QtCore import Qt, QTimer, Signal, QObject, QMimeData, QUrl, QSize, QEvent
    from PySide6.QtGui import QIcon, QFont, QColor, QDragEnterEvent, QDropEvent, QAction, QFontMetrics, QIntValidator, QDoubleValidator
    from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
    from PySide6.QtMultimediaWidgets import QVideoWidget
except ImportError as e:
    print(f"❌ PySide6 导入失败: {e}")
    print("请运行: pip install PySide6")
    raise


# ═══════════════════════════════════════════════════════════════
#  §5.9 箭头修复 — 生成 PNG 箭头图片供 QSS image: url() 引用
#  原因：QSS 的 CSS 三角形和 SVG data URI 在部分 Qt/PySide6 版本下不渲染。
#  方案：启动时用 QPainter 画三角 → 保存 PNG → QSS 通过 image:url() 引用。
#        QStyleSheetStyle 完全接管 ComboBox/SpinBox 渲染,drawComplexControl 不被调用,
#        所以必须用 QSS 原生支持的 image 属性。
# ═══════════════════════════════════════════════════════════════
import tempfile as _tempfile

_ARROW_IMG_DIR = None  # 启动后由 _generate_arrow_pngs() 填充

def _generate_arrow_pngs():
    """生成上/下箭头 PNG (深色/浅色各一套), 返回目录路径"""
    global _ARROW_IMG_DIR
    from PySide6.QtGui import QPixmap, QPainter, QColor, QPolygon
    from PySide6.QtCore import QPoint, Qt as _Qt

    d = _tempfile.mkdtemp(prefix="merger_arrows_")
    _ARROW_IMG_DIR = d

    def _paint_arrow(path, w, h, points, color):
        pix = QPixmap(w, h)
        pix.fill(QColor(0, 0, 0, 0))  # 透明背景
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(_Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygon(points))
        p.end()
        pix.save(path, "PNG")

    # 8×5 像素三角形
    W, H = 10, 6
    # 向下三角 ▼
    down_pts = [QPoint(1, 1), QPoint(W - 1, 1), QPoint(W // 2, H - 1)]
    # 向上三角 ▲
    up_pts = [QPoint(1, H - 1), QPoint(W - 1, H - 1), QPoint(W // 2, 1)]

    for suffix, color in [("dark", "#d0d0d0"), ("light", "#555555")]:
        _paint_arrow(os.path.join(d, f"down_{suffix}.png"), W, H, down_pts, color)
        _paint_arrow(os.path.join(d, f"up_{suffix}.png"), W, H, up_pts, color)

    return d

def _get_arrow_qss(theme):
    """返回箭头 QSS 规则字符串 (追加到主样式表末尾)"""
    if not _ARROW_IMG_DIR:
        return ""
    # QSS url() 需要正斜杠路径
    d = _ARROW_IMG_DIR.replace("\\", "/")
    suffix = "dark" if theme == "dark" else "light"
    return f"""
QComboBox::down-arrow {{ image: url({d}/down_{suffix}.png); width: 10px; height: 6px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({d}/up_{suffix}.png); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({d}/down_{suffix}.png); width: 10px; height: 6px; }}
"""


DARK_STYLESHEET = """
QWidget { background-color: #2b2b2b; color: #dce4ee; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 12px; }
QMainWindow { background-color: #2b2b2b; }
QGroupBox { border: 1px solid #565b5e; border-radius: 6px; margin-top: 6px; padding-top: 14px; font-weight: bold; font-size: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #ffffff; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QLineEdit { background-color: #343638; color: #ffffff; border: 1px solid #565b5e; border-radius: 4px; padding: 2px 6px; min-height: 20px; font-size: 12px; }
QSpinBox, QDoubleSpinBox { background-color: #343638; color: #ffffff; border: 1px solid #565b5e; border-radius: 4px; padding: 2px 2px 2px 6px; min-height: 20px; font-size: 12px; }
QSpinBox:focus, QDoubleSpinBox:focus { border-color: #1f6aa5; }
QSpinBox:disabled, QDoubleSpinBox:disabled { background-color: #2b2b2b; color: #777777; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 16px; border-left: 1px solid #565b5e; border-bottom: 1px solid #4a4d50; border-top-right-radius: 4px; background-color: #3f4245; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover { background-color: #505356; }
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed { background-color: #1f6aa5; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 16px; border-left: 1px solid #565b5e; border-top: 1px solid #4a4d50; border-bottom-right-radius: 4px; background-color: #3f4245; }
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background-color: #505356; }
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed { background-color: #1f6aa5; }
QLineEdit:focus { border-color: #1f6aa5; }
QLineEdit:disabled { background-color: #252525; color: #777777; }
QPushButton { background-color: #1f6aa5; color: #ffffff; border: none; border-radius: 4px; padding: 2px 10px; min-height: 22px; font-size: 11px; }
QPushButton:hover { background-color: #144870; }
QPushButton:pressed { background-color: #0e3450; }
QPushButton:disabled { background-color: #3a3a3a; color: #666666; }
QPushButton[cssClass="danger"] { background-color: #dc3545; }
QPushButton[cssClass="danger"]:hover { background-color: #c82333; }
QPushButton[cssClass="secondary"] { background-color: #4a4d50; color: #dce4ee; }
QPushButton[cssClass="secondary"]:hover { background-color: #5a5d60; }
QPushButton[cssClass="success"] { background-color: #28a745; }
QPushButton[cssClass="success"]:hover { background-color: #218838; }
QPushButton[cssClass="warning"] { background-color: #cc6600; }
QPushButton[cssClass="warning"]:hover { background-color: #ff8800; }
QPushButton[cssClass="small"] { min-height: 20px; padding: 2px 6px; font-size: 10px; background-color: gray; }
QPushButton[cssClass="small"]:hover { background-color: #5a5d60; }
QPushButton[cssClass="color_btn"] { min-width: 28px; max-width: 28px; min-height: 20px; max-height: 20px; border: 2px solid #565b5e; border-radius: 3px; }
QCheckBox { spacing: 4px; color: #dce4ee; padding: 1px 0px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 3px; border: 1px solid #565b5e; background: #343638; }
QCheckBox::indicator:hover { border-color: #7a7d80; background: #3e4042; }
QCheckBox::indicator:checked { background: #1f6aa5; border-color: #1f6aa5; image: url(none); }
QCheckBox::indicator:checked:hover { background: #144870; }
QCheckBox:disabled { color: #666666; }
QRadioButton { spacing: 4px; color: #dce4ee; padding: 1px 0px; }
QRadioButton::indicator { width: 16px; height: 16px; border-radius: 8px; border: 1px solid #565b5e; background: #343638; }
QRadioButton::indicator:checked { background: #1f6aa5; border: 4px solid #343638; outline: 1px solid #1f6aa5; }
QRadioButton::indicator:hover { border-color: #1f6aa5; }
QRadioButton:disabled { color: #666666; }
QComboBox { background-color: #343638; color: #ffffff; border: 1px solid #565b5e; border-radius: 4px; padding: 2px 6px; min-height: 20px; font-size: 12px; }
QComboBox:focus { border-color: #1f6aa5; }
QComboBox:hover { background-color: #3d4043; border-color: #7a8088; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: #343638; color: #ffffff; selection-background-color: #1f6aa5; border: 1px solid #565b5e; outline: none; }
QComboBox QAbstractItemView::item { padding: 3px 6px; }
QComboBox QAbstractItemView::item:hover { background-color: #454850; color: #ffffff; }
QComboBox QAbstractItemView::item:selected { background-color: #1f6aa5; color: #ffffff; }
QListWidget { background-color: #2b2b2b; color: #dce4ee; border: 1px solid #565b5e; border-radius: 4px; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; padding: 2px; }
QListWidget::item { padding: 2px 4px; border-radius: 2px; }
QListWidget::item:selected { background-color: #1f6aa5; color: white; }
QListWidget::item:hover { background-color: #3a3d40; }
QTreeWidget { background-color: #2b2b2b; color: #dce4ee; border: 1px solid #565b5e; border-radius: 4px; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 12px; }
QTreeWidget::item { padding: 2px 0px; border-radius: 0px; }
QTreeWidget::item:alternate { background-color: #303030; }
QTreeWidget::item:selected { background-color: #3a5070; color: #ffffff; }
QTreeWidget::item:hover:!selected { background-color: #353535; }
QHeaderView::section { background-color: #353535; color: #dce4ee; padding: 3px 6px; border: 1px solid #4a4a4a; font-size: 11px; }
QTextEdit { background-color: #1a1a2e; color: #dce4ee; border: 1px solid #565b5e; border-radius: 6px; padding: 4px; font-family: "Microsoft YaHei UI", "Segoe UI Emoji", "Consolas", monospace; font-size: 13px; }
QProgressBar { border: 1px solid #565b5e; border-radius: 8px; background-color: #343638; text-align: center; min-height: 16px; color: white; font-size: 10px; }
QProgressBar::chunk { background-color: #1f6aa5; border-radius: 7px; }
QSplitter::handle { background-color: transparent; width: 3px; }
QSplitter::handle:hover { background-color: #1f6aa5; }
QMenu { background-color: #333333; color: white; border: 1px solid #565b5e; padding: 3px; }
QMenu::item { padding: 4px 16px; border-radius: 3px; }
QMenu::item:selected { background-color: #1f6aa5; }
QMenu::separator { height: 1px; background: #565b5e; margin: 3px 6px; }
QMenuBar { background-color: #2b2b2b; color: #dce4ee; border-bottom: 1px solid #3a3d40; font-size: 12px; }
QMenuBar::item { padding: 4px 10px; }
QMenuBar::item:selected { background-color: #1f6aa5; border-radius: 3px; }
QDialog { background-color: #2b2b2b; }
QMessageBox { background-color: #2b2b2b; }
QMessageBox QLabel { color: #dce4ee; font-size: 12px; }
QMessageBox QPushButton { min-width: 72px; }
QTabWidget::pane { border: 1px solid #565b5e; border-radius: 4px; background: #2b2b2b; }
QTabBar::tab { background: #3a3d40; color: #dce4ee; padding: 6px 14px; border: 1px solid #565b5e; border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; }
QTabBar::tab:selected { background: #2b2b2b; color: #ffffff; font-weight: bold; }
QTabBar::tab:hover { background: #4a4d50; }
QScrollBar:vertical { background: #2b2b2b; width: 10px; margin: 0; border: none; border-radius: 5px; }
QScrollBar::handle:vertical { background: #565b5e; min-height: 30px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #6a6f73; }
QScrollBar::handle:vertical:pressed { background: #1f6aa5; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QScrollBar:horizontal { background: #2b2b2b; height: 10px; margin: 0; border: none; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #565b5e; min-width: 30px; border-radius: 5px; }
QScrollBar::handle:horizontal:hover { background: #6a6f73; }
QScrollBar::handle:horizontal:pressed { background: #1f6aa5; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
"""

LIGHT_STYLESHEET = """
QWidget { background-color: #f5f5f5; color: #1a1a1a; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 12px; }
QMainWindow { background-color: #f5f5f5; }
QGroupBox { border: 1px solid #c0c0c0; border-radius: 6px; margin-top: 6px; padding-top: 14px; font-weight: bold; font-size: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #1a1a1a; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QLineEdit { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 4px; padding: 2px 6px; min-height: 20px; font-size: 12px; }
QLineEdit:focus { border-color: #2979ff; }
QLineEdit:disabled { background-color: #e8e8e8; color: #999999; }
QSpinBox, QDoubleSpinBox { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 4px; padding: 2px 2px 2px 6px; min-height: 20px; font-size: 12px; }
QSpinBox:focus, QDoubleSpinBox:focus { border-color: #2979ff; }
QSpinBox:disabled, QDoubleSpinBox:disabled { background-color: #e8e8e8; color: #999999; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 16px; border-left: 1px solid #c0c0c0; border-bottom: 1px solid #d8d8d8; border-top-right-radius: 4px; background-color: #f0f0f0; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover { background-color: #e3f2fd; }
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed { background-color: #bbdefb; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 16px; border-left: 1px solid #c0c0c0; border-top: 1px solid #d8d8d8; border-bottom-right-radius: 4px; background-color: #f0f0f0; }
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background-color: #e3f2fd; }
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed { background-color: #bbdefb; }
QPushButton { background-color: #2979ff; color: #ffffff; border: none; border-radius: 4px; padding: 2px 10px; min-height: 22px; font-size: 11px; }
QPushButton:hover { background-color: #1565c0; }
QPushButton:pressed { background-color: #0d47a1; }
QPushButton:disabled { background-color: #cccccc; color: #888888; }
QPushButton[cssClass="danger"] { background-color: #e53935; }
QPushButton[cssClass="danger"]:hover { background-color: #c62828; }
QPushButton[cssClass="secondary"] { background-color: #b0b0b0; color: #1a1a1a; }
QPushButton[cssClass="secondary"]:hover { background-color: #9e9e9e; }
QPushButton[cssClass="success"] { background-color: #43a047; }
QPushButton[cssClass="success"]:hover { background-color: #2e7d32; }
QPushButton[cssClass="warning"] { background-color: #ef6c00; }
QPushButton[cssClass="warning"]:hover { background-color: #e65100; }
QPushButton[cssClass="small"] { min-height: 20px; padding: 2px 6px; font-size: 10px; background-color: #9e9e9e; }
QPushButton[cssClass="small"]:hover { background-color: #757575; }
QPushButton[cssClass="color_btn"] { min-width: 28px; max-width: 28px; min-height: 20px; max-height: 20px; border: 2px solid #c0c0c0; border-radius: 3px; }
QCheckBox { spacing: 4px; color: #1a1a1a; padding: 1px 0px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 3px; border: 1px solid #c0c0c0; background: #ffffff; }
QCheckBox::indicator:hover { border-color: #888; background: #f5f5f5; }
QCheckBox::indicator:checked { background: #2979ff; border-color: #2979ff; }
QCheckBox::indicator:checked:hover { background: #1565c0; }
QCheckBox:disabled { color: #999999; }
QRadioButton { spacing: 4px; color: #1a1a1a; padding: 1px 0px; }
QRadioButton::indicator { width: 16px; height: 16px; border-radius: 8px; border: 1px solid #c0c0c0; background: #ffffff; }
QRadioButton::indicator:checked { background: #2979ff; border: 4px solid #ffffff; outline: 1px solid #2979ff; }
QRadioButton::indicator:hover { border-color: #2979ff; }
QRadioButton:disabled { color: #999999; }
QComboBox { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 4px; padding: 2px 6px; min-height: 20px; font-size: 12px; }
QComboBox:focus { border-color: #2979ff; }
QComboBox:hover { background-color: #f0f4ff; border-color: #90b0d0; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: #ffffff; color: #1a1a1a; selection-background-color: #2979ff; selection-color: #ffffff; border: 1px solid #c0c0c0; outline: none; }
QComboBox QAbstractItemView::item { padding: 3px 6px; }
QComboBox QAbstractItemView::item:hover { background-color: #e3f2fd; color: #1a1a1a; }
QComboBox QAbstractItemView::item:selected { background-color: #2979ff; color: #ffffff; }
QListWidget { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 4px; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; padding: 2px; }
QListWidget::item { padding: 2px 4px; border-radius: 2px; }
QListWidget::item:selected { background-color: #2979ff; color: white; }
QListWidget::item:hover { background-color: #e3f2fd; }
QTreeWidget { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 4px; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 12px; }
QTreeWidget::item { padding: 2px 0px; border-radius: 0px; }
QTreeWidget::item:alternate { background-color: #f5f5f5; }
QTreeWidget::item:selected { background-color: #dce8f5; color: #1a1a1a; }
QTreeWidget::item:hover:!selected { background-color: #f0f4f8; }
QHeaderView::section { background-color: #f0f0f0; color: #1a1a1a; padding: 3px 6px; border: 1px solid #d0d0d0; font-size: 11px; }
QTextEdit { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; border-radius: 6px; padding: 4px; font-family: "Microsoft YaHei UI", "Segoe UI Emoji", "Consolas", monospace; font-size: 13px; }
QProgressBar { border: 1px solid #c0c0c0; border-radius: 8px; background-color: #e0e0e0; text-align: center; min-height: 16px; color: #1a1a1a; font-size: 10px; }
QProgressBar::chunk { background-color: #2979ff; border-radius: 7px; }
QSplitter::handle { background-color: transparent; width: 3px; }
QSplitter::handle:hover { background-color: #2979ff; }
QMenu { background-color: #ffffff; color: #1a1a1a; border: 1px solid #c0c0c0; padding: 3px; }
QMenu::item { padding: 4px 16px; border-radius: 3px; }
QMenu::item:selected { background-color: #2979ff; color: white; }
QMenu::separator { height: 1px; background: #d0d0d0; margin: 3px 6px; }
QMainWindow::title { background-color: #f5f5f5; color: #1a1a1a; }
QMenuBar { background-color: #f5f5f5; color: #1a1a1a; border-bottom: 1px solid #d0d0d0; font-size: 12px; }
QMenuBar::item { padding: 4px 10px; }
QMenuBar::item:selected { background-color: #2979ff; color: white; border-radius: 3px; }
QDialog { background-color: #f5f5f5; }
QMessageBox { background-color: #f5f5f5; }
QMessageBox QLabel { color: #1a1a1a; font-size: 12px; }
QMessageBox QPushButton { min-width: 72px; }
QTabWidget::pane { border: 1px solid #c0c0c0; border-radius: 4px; background: #f5f5f5; }
QTabBar::tab { background: #e0e0e0; color: #1a1a1a; padding: 6px 14px; border: 1px solid #c0c0c0; border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; }
QTabBar::tab:selected { background: #f5f5f5; color: #1a1a1a; font-weight: bold; }
QTabBar::tab:hover { background: #d0d0d0; }
QScrollBar:vertical { background: #f0f0f0; width: 10px; margin: 0; border: none; border-radius: 5px; }
QScrollBar::handle:vertical { background: #c0c0c0; min-height: 30px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #a0a0a0; }
QScrollBar::handle:vertical:pressed { background: #2979ff; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QScrollBar:horizontal { background: #f0f0f0; height: 10px; margin: 0; border: none; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #c0c0c0; min-width: 30px; border-radius: 5px; }
QScrollBar::handle:horizontal:hover { background: #a0a0a0; }
QScrollBar::handle:horizontal:pressed { background: #2979ff; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
"""

def _detect_system_theme():
    """检测系统是否为深色模式 (仅 Windows 10+)"""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        )
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return "dark" if val == 0 else "light"
    except Exception:
        return "dark"

def get_stylesheet_for_theme(theme_name):
    """根据主题名称返回对应样式表。theme_name: 'dark', 'light', 'system'"""
    if theme_name == "system":
        return ""  # 跟随系统：清空样式表，使用Fusion原生风格
    base = LIGHT_STYLESHEET if theme_name == "light" else DARK_STYLESHEET
    return base + _get_arrow_qss(theme_name)

def _get_effective_theme():
    """★ 获取当前实际生效的主题名 ('dark' 或 'light')，跟随系统时检测系统主题。
    用于所有需要判断当前是深色还是浅色的场景（对话框样式、三态CSS等）。
    """
    try:
        _app_ss = QApplication.instance().styleSheet() or ""
    except Exception:
        _app_ss = ""
    if "background-color: #f5f5f5" in _app_ss or "background-color: #f0f0f0" in _app_ss:
        return "light"
    if "background-color: #2b2b2b" in _app_ss or "background-color: #343638" in _app_ss:
        return "dark"
    # 样式表为空 → 跟随系统模式，检测系统实际主题
    return _detect_system_theme()

def _fix_combo_delegates(parent_widget):
    """★ 修复指定窗口内所有 QComboBox 的下拉列表 hover 高亮丢失问题。
    原因：从「跟随系统」(Fusion) 切回自定义样式表后，QComboBox 的 delegate
    仍缓存旧的 style 对象，导致 ::item:hover 伪状态不生效。
    对所有 QComboBox 重建 delegate 并 unpolish/polish 即可修复。
    应在对话框 showEvent 或创建后调用。
    """
    try:
        app = QApplication.instance()
        if not app:
            return
        _style = app.style()
        for combo in parent_widget.findChildren(QComboBox):
            combo.setItemDelegate(QStyledItemDelegate(combo))
            _style.unpolish(combo)
            _style.polish(combo)
            combo.update()
    except Exception:
        pass

def _get_tristate_css():
    """★ 根据当前生效主题返回三态复选框样式 CSS。
    解决「跟随系统」模式下三态 CSS 为空的问题。
    """
    effective = _get_effective_theme()
    if effective == "light":
        return """
            QCheckBox::indicator { width: 16px; height: 16px; border-radius: 3px; }
            QCheckBox::indicator:indeterminate { background-color: #ff9800; border: 2px solid #e68a00; border-radius: 3px; }
            QCheckBox::indicator:unchecked { background-color: #e0e0e0; border: 2px solid #bdbdbd; border-radius: 3px; }
            QCheckBox::indicator:checked { background-color: #2979ff; border: 2px solid #1565c0; border-radius: 3px; }
        """
    else:
        return """
            QCheckBox::indicator { width: 16px; height: 16px; border-radius: 3px; }
            QCheckBox::indicator:indeterminate { background-color: #ff9800; border: 2px solid #e68a00; border-radius: 3px; }
            QCheckBox::indicator:unchecked { background-color: #3a3a3a; border: 2px solid #565b5e; border-radius: 3px; }
            QCheckBox::indicator:checked { background-color: #1f6aa5; border: 2px solid #1f6aa5; border-radius: 3px; }
        """

def _get_treewidget_hover_css():
    """★ 根据当前生效主题返回 QTreeWidget 的 hover/selected 样式 CSS。
    解决「跟随系统」模式下 NamingRegexDialog TreeWidget 样式判断错误的问题。
    """
    effective = _get_effective_theme()
    if effective == "light":
        return """
            QTreeWidget::item:hover:!selected { background-color: #e3f2fd; color: #1a1a1a; }
            QTreeWidget::item:selected { background-color: #2979ff; color: #ffffff; }
            QTreeWidget::item { padding: 3px 2px; }
        """
    else:
        return """
            QTreeWidget::item:hover:!selected { background-color: #404348; color: #ffffff; }
            QTreeWidget::item:selected { background-color: #1f6aa5; color: #ffffff; }
            QTreeWidget::item { padding: 3px 2px; }
        """

def _color_btn_ss(bg_color):
    """★ 返回颜色选择按钮的样式字符串，边框色随主题自适应。
    解决硬编码 #565b5e 边框在浅色主题下过暗的问题。
    """
    border = "#c0c0c0" if _get_effective_theme() == "light" else "#565b5e"
    return (f"QPushButton {{ background-color: {bg_color}; border: 2px solid {border}; "
            f"min-width:26px; max-width:26px; min-height:18px; max-height:18px; border-radius:4px; }}")


# ═══════════════════════════════════════════════════════════════
#  §5  PySide6 兼容层
# ═══════════════════════════════════════════════════════════════
class BooleanVar:
    def __init__(self, value=False):
        self._val = bool(value)
        self._widget = None
    def get(self):
        if self._widget and isinstance(self._widget, QCheckBox):
            return self._widget.isChecked()
        return self._val
    def set(self, val):
        self._val = bool(val)
        if self._widget and isinstance(self._widget, QCheckBox):
            self._widget.setChecked(bool(val))
    def bind_widget(self, w):
        self._widget = w
        if isinstance(w, QCheckBox):
            w.setChecked(self._val)

class StringVar:
    def __init__(self, value=""):
        self._val = str(value)
        self._widget = None
    def get(self):
        if self._widget:
            if isinstance(self._widget, QComboBox):
                # ★ 优先取 userData（用于带图标的显示文本，存储纯文本值）
                _data = self._widget.currentData()
                if _data is not None:
                    return str(_data)
                return self._widget.currentText()
            elif isinstance(self._widget, QLineEdit):
                return self._widget.text()
            elif isinstance(self._widget, QSpinBox):
                return str(self._widget.value())
            elif isinstance(self._widget, QLabel):
                return self._widget.text()
        return self._val
    def set(self, val):
        self._val = str(val)
        if self._widget:
            if isinstance(self._widget, QComboBox):
                # ★ 优先按 userData 匹配（兼容带图标的显示文本）
                _idx = -1
                for _i in range(self._widget.count()):
                    if str(self._widget.itemData(_i)) == str(val):
                        _idx = _i
                        break
                if _idx < 0:
                    _idx = self._widget.findText(str(val))
                if _idx >= 0:
                    self._widget.setCurrentIndex(_idx)
                else:
                    self._widget.setEditText(str(val))
            elif isinstance(self._widget, QLineEdit):
                self._widget.setText(str(val))
            elif isinstance(self._widget, QSpinBox):
                try: self._widget.setValue(int(val))
                except (ValueError, TypeError): pass
            elif isinstance(self._widget, QLabel):
                self._widget.setText(str(val))
    def bind_widget(self, w):
        self._widget = w
        if self._val:
            self.set(self._val)

class DoubleVar:
    def __init__(self, value=0.0):
        self._val = float(value)
    def get(self):
        return self._val
    def set(self, val):
        self._val = float(val)

# ========== messagebox 兼容模块 ==========
class _MessageBoxCompat:
    @staticmethod
    def _get_parent():
        return QApplication.activeWindow()
    def showinfo(self, title, message, parent=None):
        QMessageBox.information(parent or self._get_parent(), title, str(message))
    def showwarning(self, title, message, parent=None):
        QMessageBox.warning(parent or self._get_parent(), title, str(message))
    def showerror(self, title, message, parent=None):
        QMessageBox.critical(parent or self._get_parent(), title, str(message))
    def askyesno(self, title, message, parent=None, **kwargs):
        box = QMessageBox(parent or self._get_parent())
        box.setWindowTitle(title)
        box.setText(str(message))
        box.setIcon(QMessageBox.Question)
        yes_btn = box.addButton("是", QMessageBox.YesRole)
        no_btn = box.addButton("否", QMessageBox.NoRole)
        box.setDefaultButton(no_btn)
        box.exec()
        return box.clickedButton() == yes_btn
    def askokcancel(self, title, message, parent=None):
        box = QMessageBox(parent or self._get_parent())
        box.setWindowTitle(title)
        box.setText(str(message))
        box.setIcon(QMessageBox.Question)
        ok_btn = box.addButton("确定", QMessageBox.AcceptRole)
        cancel_btn = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(cancel_btn)
        box.exec()
        return box.clickedButton() == ok_btn

messagebox = _MessageBoxCompat()

# ========== filedialog 兼容模块 ==========
class _FileDialogCompat:
    @staticmethod
    def _get_parent():
        return QApplication.activeWindow()
    def askdirectory(self, **kwargs):
        p = QFileDialog.getExistingDirectory(self._get_parent(), "选择文件夹")
        return p if p else ""
    def asksaveasfilename(self, **kwargs):
        ext = kwargs.get('defaultextension', '')
        ftypes = kwargs.get('filetypes', [])
        filter_str = ""
        if ftypes:
            filter_str = ";;".join(f"{n} (*{e.replace('*.','.')})" if '*' not in e else f"{n} ({e})" for n, e in ftypes)
        p, _ = QFileDialog.getSaveFileName(self._get_parent(), "保存文件", "", filter_str)
        return p if p else ""
    def askopenfilename(self, **kwargs):
        ftypes = kwargs.get('filetypes', [])
        filter_str = ""
        if ftypes:
            filter_str = ";;".join(f"{n} ({e})" for n, e in ftypes)
        p, _ = QFileDialog.getOpenFileName(self._get_parent(), "打开文件", "", filter_str)
        return p if p else ""

filedialog = _FileDialogCompat()

# ========== simpledialog 兼容 ==========
class _SimpleDialogCompat:
    @staticmethod
    def askstring(title, prompt, parent=None, **kwargs):
        text, ok = QInputDialog.getText(parent or QApplication.activeWindow(), title, prompt)
        return text if ok and text else None

simpledialog = _SimpleDialogCompat()

# ========== colorchooser 兼容 ==========
class _ColorChooserCompat:
    @staticmethod
    def askcolor(color=None, title="选择颜色"):
        initial = QColor(color) if color else QColor("#FFFFFF")
        c = QColorDialog.getColor(initial, QApplication.activeWindow(), title)
        if c.isValid():
            return (c.red(), c.green(), c.blue()), c.name()
        return None, None

colorchooser = _ColorChooserCompat()

# ========== PathEntryWithDnD (QLineEdit + 拖放 + 统计) ==========
class PathEntryWithDnD(QLineEdit):
    # ✅ 使用 Signal 实现线程安全的 UI 更新 (修复拖入文件夹后数量显示0的问题)
    _count_ready = Signal(str)

    def __init__(self, parent=None, count_label=None, folder_type="video", **kwargs):
        super().__init__(parent)
        self.count_label = count_label
        self.folder_type = folder_type
        self.setAcceptDrops(True)
        self.setMinimumHeight(28)
        self.setReadOnly(False)
        # ★ 核心修复：Ignored 策略让路径框完全服从布局分配的宽度
        #   效果：路径框自动收缩，右侧固定宽度的按钮始终可见
        #   原理：和命名模块的 QComboBox 相同 — 输入框是弹性元素，按钮是固定元素
        sp = self.sizePolicy()
        sp.setHorizontalPolicy(QSizePolicy.Ignored)
        self.setSizePolicy(sp)
        # 连接信号到槽 (在主线程中更新 label)
        self._count_ready.connect(self._on_count_ready)
        # Focus out → trigger update
        self._setup_focus_handler()
        # textChanged → debounced trigger update (修复拖入/选择后数量不刷新)
        self._debounce_timer = QTimer()
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(400)
        self._debounce_timer.timeout.connect(self._trigger_update)
        self.textChanged.connect(lambda: self._debounce_timer.start())
    
    def mouseDoubleClickEvent(self, event):
        """双击路径框 → 弹出素材预览（兼容主窗口和编辑对话框）"""
        path = self.text().strip()
        if path and os.path.isdir(path):
            for target in [self.window(), getattr(self.window(), 'parent', lambda: None)()]:
                if target and hasattr(target, '_show_asset_preview'):
                    target._show_asset_preview(self)
                    return
        super().mouseDoubleClickEvent(event)

    def _on_count_ready(self, text):
        """槽函数：在主线程中安全更新 count_label"""
        if self.count_label:
            self.count_label.setText(text)

    def _setup_focus_handler(self):
        original_focus_out = self.focusOutEvent
        def on_focus_out(event):
            original_focus_out(event)
            self._trigger_update()
        self.focusOutEvent = on_focus_out

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            folders = [u.toLocalFile().strip() for u in urls if os.path.isdir(u.toLocalFile().strip())]
            if not folders:
                event.acceptProposedAction(); return
            self.setText(folders[0])
            self._trigger_update()
            # ★ 自动队列：总开关(nm_cb) + auto_queue_seg_idx 都满足才触发
            main_win = self.window()
            if main_win and hasattr(main_win, '_batch_create_queue_from_folders'):
                seg_idx = -1
                if hasattr(main_win, 'vid_entries'):
                    for i, e in enumerate(main_win.vid_entries):
                        if e is self:
                            seg_idx = i; break
                if seg_idx >= 0:
                    _nm_cbs = getattr(main_win, '_vid_naming_cbs', [])
                    _total_on = seg_idx < len(_nm_cbs) and _nm_cbs[seg_idx].isChecked()
                    _per_seg = getattr(main_win, '_auto_queue_master_enabled_per_seg', [False]*6)
                    if _total_on and seg_idx < len(_per_seg) and _per_seg[seg_idx]:
                        QTimer.singleShot(100, lambda: main_win._batch_create_queue_from_folders(folders, seg_idx))
        event.acceptProposedAction()

    def _trigger_update(self):
        path = self.text().strip()
        if not path or not self.count_label:
            if self.count_label:
                self.count_label.setText("0 个")
            return
        threading.Thread(target=self._update_count, args=(path,), daemon=True).start()

    def _update_count(self, path):
        if not os.path.isdir(path):
            self._count_ready.emit("0 个")
            return
        if self.folder_type == "image":
            exts = ('.mp4','.mov','.avi','.mkv','.png','.jpg','.jpeg','.gif','.bmp')
        else:
            exts = ('.mp4','.mov','.avi','.mkv','.flv','.wmv')
        try:
            cnt = sum(1 for e in os.scandir(path) if e.is_file() and e.name.lower().endswith(exts))
            self._count_ready.emit(f"{cnt} 个")
        except Exception as e:
            logger.error(f"Scan error: {e}")

    def contextMenuEvent(self, event):
        """#3 重写右键菜单为中文"""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        act_cut = menu.addAction("剪切")
        act_cut.triggered.connect(self.cut)
        act_copy = menu.addAction("复制")
        act_copy.triggered.connect(self.copy)
        act_paste = menu.addAction("粘贴")
        act_paste.triggered.connect(self.paste)
        menu.addSeparator()
        act_all = menu.addAction("全选")
        act_all.triggered.connect(self.selectAll)
        act_clear = menu.addAction("清空")
        act_clear.triggered.connect(self.clear)
        # 只读时禁用编辑操作
        if self.isReadOnly():
            act_cut.setEnabled(False)
            act_paste.setEnabled(False)
            act_clear.setEnabled(False)
        if not self.hasSelectedText():
            act_cut.setEnabled(False)
            act_copy.setEnabled(False)
        menu.exec(event.globalPos())

    # tkinter compat methods
    def get(self):
        return self.text()
    def delete(self, start, end=None):
        self.clear()
    def insert(self, pos, text):
        if not self.text():
            self.setText(text)
        else:
            self.setText(text)

# ========== ★ 支持拖拽文件夹的路径输入框（弹窗用） ==========
class _DnDPathLineEdit(QLineEdit):
    """支持拖拽文件夹自动填入路径的 QLineEdit（用于弹窗中的路径字段）"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile().strip()
            if os.path.isdir(path):
                self.setText(path)
            elif os.path.isfile(path):
                self.setText(os.path.dirname(path))
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def contextMenuEvent(self, event):
        """中文右键菜单"""
        menu = QMenu(self)
        a = menu.addAction("撤销"); a.triggered.connect(self.undo); a.setEnabled(self.isUndoAvailable())
        a = menu.addAction("重做"); a.triggered.connect(self.redo); a.setEnabled(self.isRedoAvailable())
        menu.addSeparator()
        a = menu.addAction("剪切"); a.triggered.connect(self.cut); a.setEnabled(self.hasSelectedText() and not self.isReadOnly())
        a = menu.addAction("复制"); a.triggered.connect(self.copy); a.setEnabled(self.hasSelectedText())
        a = menu.addAction("粘贴"); a.triggered.connect(self.paste); a.setEnabled(not self.isReadOnly())
        menu.addSeparator()
        a = menu.addAction("全选"); a.triggered.connect(self.selectAll); a.setEnabled(bool(self.text()))
        menu.exec(event.globalPos())

# ========== ★ 中文右键菜单过滤器 ==========
class _ZhLineEditMenuFilter(QObject):
    """将 QLineEdit 默认英文右键菜单替换为中文（不影响 PathEntryWithDnD / _DnDPathLineEdit 自带菜单）"""
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ContextMenu and isinstance(obj, QLineEdit) and not isinstance(obj, (PathEntryWithDnD, _DnDPathLineEdit)):
            menu = QMenu(obj)
            a = menu.addAction("撤销"); a.triggered.connect(obj.undo); a.setEnabled(obj.isUndoAvailable())
            a = menu.addAction("重做"); a.triggered.connect(obj.redo); a.setEnabled(obj.isRedoAvailable())
            menu.addSeparator()
            a = menu.addAction("剪切"); a.triggered.connect(obj.cut); a.setEnabled(obj.hasSelectedText() and not obj.isReadOnly())
            a = menu.addAction("复制"); a.triggered.connect(obj.copy); a.setEnabled(obj.hasSelectedText())
            a = menu.addAction("粘贴"); a.triggered.connect(obj.paste); a.setEnabled(not obj.isReadOnly())
            menu.addSeparator()
            a = menu.addAction("全选"); a.triggered.connect(obj.selectAll); a.setEnabled(bool(obj.text()))
            menu.exec(event.globalPos())
            return True
        return super().eventFilter(obj, event)

class _CheckBoxClickFixer(QObject):
    """★ 修复 PySide6 自定义 QCheckBox::indicator 样式导致点击文字区域不生效的问题。
    原因：Qt6 自定义 indicator 样式后，点击区域可能缩小为仅 indicator 方块（18x18），
    文字标签区域的点击不触发 toggle。
    方案：MouseButtonPress 记录状态，MouseButtonRelease 后用 singleShot(0) 延迟检查，
    如果 Qt 没有 toggle（状态未变），则手动切换。"""
    def eventFilter(self, obj, event):
        if not isinstance(obj, QCheckBox):
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.LeftButton:
            # 记录按下时的状态
            obj.setProperty("_cbf_pre", obj.isChecked())
        elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.LeftButton:
            pre = obj.property("_cbf_pre")
            if pre is not None:
                # 延迟到事件循环结束后检查，确保 Qt 内部 toggle 已完成
                def _delayed(cb=obj, prev=pre):
                    try:
                        if cb.isChecked() == prev:
                            cb.setChecked(not prev)
                    except RuntimeError:
                        pass
                QTimer.singleShot(0, _delayed)
                obj.setProperty("_cbf_pre", None)
        return super().eventFilter(obj, event)

# ========== CompatTreeWidget (QTreeWidget 替代 QListWidget - 列对齐) ==========

class _QueueItemDelegate(QStyledItemDelegate):
    """★ 自定义绘制代理：确保 setForeground/setBackground 的颜色不被 stylesheet 覆盖。"""
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        try:
            from PySide6.QtGui import QBrush, QPalette
            # 读取 item 级别的前景色（setForeground 存储为 QBrush）
            fg_data = index.data(Qt.ForegroundRole)
            if fg_data is not None:
                fg_color = fg_data.color() if isinstance(fg_data, QBrush) else (fg_data if isinstance(fg_data, QColor) else None)
                if fg_color and fg_color.isValid():
                    option.palette.setColor(QPalette.ColorRole.Text, fg_color)
                    option.palette.setColor(QPalette.ColorRole.HighlightedText, fg_color)
            # 读取 item 级别的背景色（setBackground 存储为 QBrush）
            bg_data = index.data(Qt.BackgroundRole)
            if bg_data is not None:
                bg_color = bg_data.color() if isinstance(bg_data, QBrush) else (bg_data if isinstance(bg_data, QColor) else None)
                if bg_color and bg_color.isValid():
                    option.backgroundBrush = QBrush(bg_color)
        except Exception:
            pass  # 绘制失败时静默跳过，避免异常风暴

class CompatTreeWidget(QTreeWidget):
    """任务队列树形列表 - 支持列对齐、拖拽排序、颜色标签"""
    COL_TAG=0; COL_INDEX=1; COL_STATUS=2
    COL_NAME=3; COL_COUNT=4; COL_TAGS=5; COL_COMBO=6; COL_ID=7; COL_STATE=8; COL_ETA=9
    HEADERS=["","序号","","名称","条数","参数","组合","ID","状态","预估(条)"]
    DEFAULT_WIDTHS=[28,50,28,250,45,150,70,45,60,72]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(self.HEADERS)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setRootIsDecorated(False); self.setAlternatingRowColors(True)
        self.setSortingEnabled(False); self.setIndentation(0)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self._drag_callback = None
        self._auto_resize_enabled = True  # ★ 列宽自动调整总开关
        self._suppress_resize = False     # ★ 临时抑制 resizeEvent 中的列宽调整
        for i, w in enumerate(self.DEFAULT_WIDTHS):
            self.setColumnWidth(i, w)
        self.header().setStretchLastSection(False)
        # 所有列均为 Interactive（可手动拖拽调整宽度，包括名称列）
        self.header().setSectionResizeMode(QHeaderView.Interactive)
        self.header().setMinimumSectionSize(20)
        self.header().setDefaultAlignment(Qt.AlignCenter)
        # ★ 安装自定义绘制代理：确保 setForeground 颜色不被 stylesheet 覆盖
        self.setItemDelegate(_QueueItemDelegate(self))
        # 表头右键菜单：隐藏/显示列
        self.header().setContextMenuPolicy(Qt.CustomContextMenu)
        self.header().customContextMenuRequested.connect(self._header_context_menu)
        # 初始化时自动调整名称列宽度
        QTimer.singleShot(0, self._auto_resize_name_col)

    def _header_context_menu(self, pos):
        """表头右键：勾选/取消勾选列的可见性"""
        menu = QMenu(self)
        for i, h in enumerate(self.HEADERS):
            if i == self.COL_NAME: continue  # 名称列不可隐藏
            label = h if h else ["标签","序号","状态","名称","条数","参数","组合","ID","状态"][i]
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(not self.isColumnHidden(i))
            act.triggered.connect(lambda checked, col=i: self.setColumnHidden(col, not checked))
        menu.exec(self.header().mapToGlobal(pos))

    def _auto_resize_name_col(self):
        """自动调整名称列宽度 = 总宽度 - 其他列宽度之和"""
        total = self.viewport().width()
        other = sum(self.columnWidth(i) for i in range(self.columnCount()) if i != self.COL_NAME)
        name_w = max(100, total - other - 2)
        # 新代码：让名称列只占剩余宽度的 60% (0.6)
        #name_w = max(100, int((total - other) * 0.6) - 2)
        self.setColumnWidth(self.COL_NAME, name_w)

    def reset_all_column_widths(self):
        """★ 把所有列恢复到 DEFAULT_WIDTHS，然后让名称列吃掉剩余空间"""
        for i, w in enumerate(self.DEFAULT_WIDTHS):
            if i < self.columnCount():
                self.setColumnWidth(i, w)
        self._auto_resize_name_col()

    def resizeEvent(self, event):
        """窗口大小变化时自动调整名称列宽度"""
        super().resizeEvent(event)
        if self._suppress_resize:
            return
        # ★ 修复 #2: 检查高级设置 adv_auto_resize_cols, 取消勾选时不自动重算名称列
        try:
            _mw = self.window()
            if _mw is not None and hasattr(_mw, "cfg") and hasattr(_mw.cfg, "config"):
                if not _mw.cfg.config.get("adv_auto_resize_cols", True):
                    return
        except Exception:
            pass
        self._auto_resize_name_col()

    def set_drag_callback(self, cb): self._drag_callback = cb
    def dropEvent(self, event):
        """让Qt处理拖拽，然后立即展平子节点并通过回调重建队列"""
        super().dropEvent(event)
        # 展平：将所有嵌套子节点提升为顶层项
        all_ids = []
        def collect_ids(parent_item=None):
            if parent_item is None:
                for i in range(self.topLevelItemCount()):
                    item = self.topLevelItem(i)
                    if item:
                        all_ids.append(item.text(self.COL_ID))
                        # 收集子节点ID
                        for c in range(item.childCount()):
                            child = item.child(c)
                            if child: all_ids.append(child.text(self.COL_ID))
        collect_ids()
        # 去重保序
        seen = set(); unique_ids = []
        for tid in all_ids:
            if tid and tid not in seen:
                seen.add(tid); unique_ids.append(tid)
        self._new_order_ids = unique_ids
        if self._drag_callback: self._drag_callback()
    def curselection(self):
        indices = set()
        for item in self.selectedItems():
            idx = self.indexOfTopLevelItem(item)
            if idx >= 0: indices.add(idx)
        return tuple(sorted(indices))
    def selection_clear(self, start=0, end=None): self.clearSelection()
    def selection_set(self, idx):
        item = self.topLevelItem(idx)
        if item: item.setSelected(True)
    def see(self, idx):
        item = self.topLevelItem(idx)
        if item: self.scrollToItem(item)
    def nearest(self, y):
        item = self.itemAt(0, y)
        return self.indexOfTopLevelItem(item) if item else max(0, self.topLevelItemCount()-1)
    def delete(self, start, end=None):
        if isinstance(start, int) and end is None: self.takeTopLevelItem(start)
        else: self.clear()
    def size(self): return self.topLevelItemCount()
    def count(self): return self.topLevelItemCount()
    def get(self, start, end=None):
        def row_text(idx):
            item = self.topLevelItem(idx)
            if not item: return ""
            return " | ".join(item.text(c) for c in range(self.columnCount()))
        if end is not None:
            e = self.topLevelItemCount() if end == "end" else min(end+1, self.topLevelItemCount())
            return tuple(row_text(i) for i in range(start, e))
        return row_text(start)
    def get_task_id_at(self, idx):
        item = self.topLevelItem(idx)
        return item.text(self.COL_ID) if item else ""
    def itemconfig(self, idx, **kwargs):
        """设置队列行的颜色标识 — 使用 setForeground + setBackground 双重保障
        ★ 注意：Qt stylesheet 的 QTreeWidget { color: ... } 会覆盖 setForeground，
        因此额外使用 setBackground 添加浅色底色确保可见性"""
        item = self.topLevelItem(idx)
        if item and 'fg' in kwargs:
            bg = self.palette().color(self.backgroundRole())
            is_dark = bg.lightness() < 128
            c = kwargs['fg']
            if is_dark:
                fg_map = {'red':'#ff6b6b','green':'#44ff44','blue':'#66aaff','yellow':'#ffd93d'}
                bg_map = {'red':'#3a1515','green':'#153a15','blue':'#15253a','yellow':'#3a3515'}
            else:
                fg_map = {'red':'#cc3333','green':'#1a7a1a','blue':'#2266aa','yellow':'#b8860b'}
                bg_map = {'red':'#ffe0e0','green':'#e0ffe0','blue':'#e0e8ff','yellow':'#fff8e0'}
            fg_color = QColor(fg_map.get(c, c))
            bg_color = QColor(bg_map.get(c, '')) if c in bg_map else None
            for col in range(self.columnCount()):
                item.setForeground(col, fg_color)
                if bg_color:
                    item.setBackground(col, bg_color)
    def activate(self, idx):
        item = self.topLevelItem(idx)
        if item: self.setCurrentItem(item)
    def update_idletasks(self): QApplication.processEvents()
    def save_column_widths(self): return [self.columnWidth(i) for i in range(self.columnCount())]
    def restore_column_widths(self, widths):
        if not widths: return
        for i, w in enumerate(widths):
            if i < self.columnCount() and w > 0: self.setColumnWidth(i, w)

    def save_column_visibility(self):
        """返回每列是否隐藏的列表 [bool, ...]，True=隐藏"""
        return [self.isColumnHidden(i) for i in range(self.columnCount())]

    def restore_column_visibility(self, hidden_list):
        """按保存的隐藏状态恢复列可见性"""
        if not hidden_list: return
        for i, hidden in enumerate(hidden_list):
            if i < self.columnCount() and i != self.COL_NAME:  # 名称列不可隐藏
                self.setColumnHidden(i, bool(hidden))



# ═══════════════════════════════════════════════════════════════
#  §7  UI 组件
# ═══════════════════════════════════════════════════════════════

# ========== 颜色选择对话框 (PySide6) ==========
class ColorPickerDialog(QDialog):
    def __init__(self, parent, initial_color="#FFFFFF"):
        super().__init__(parent)
        self.setWindowTitle("选择颜色")
        self.setFixedSize(480, 580)
        self.setModal(True)
        self.result = None
        self.selected_color = initial_color if initial_color.startswith("#") else "#FFFFFF"
        self._create_widgets()

    def _create_widgets(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # 预设颜色区
        main_layout.addWidget(QLabel("预设颜色"))
        preset_frame = QWidget()
        preset_grid = QGridLayout(preset_frame)
        preset_grid.setSpacing(3)
        for i, c in enumerate(PRESET_COLORS):
            btn = QPushButton()
            btn.setFixedSize(26, 18)
            btn.setStyleSheet(f"QPushButton {{ background-color: {c}; border: 1px solid #444; border-radius: 3px; }}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked, col=c: self._select_and_close(col))
            preset_grid.addWidget(btn, i // 8, i % 8)
        main_layout.addWidget(preset_frame)

        # 最近使用
        recent_colors = ConfigManager().colors
        if recent_colors:
            main_layout.addWidget(QLabel("最近使用"))
            recent_row = QHBoxLayout()
            for c in recent_colors[:12]:
                btn = QPushButton()
                btn.setFixedSize(26, 18)
                btn.setStyleSheet(f"QPushButton {{ background-color: {c}; border: 1px solid #444; border-radius: 3px; }}")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked, col=c: self._select_and_close(col))
                recent_row.addWidget(btn)
            recent_row.addStretch()
            main_layout.addLayout(recent_row)

        # 预览 + 手动输入
        preview_row = QHBoxLayout()
        self.preview_btn = QPushButton()
        self.preview_btn.setFixedSize(40, 30)
        self.preview_btn.setStyleSheet(f"QPushButton {{ background-color: {self.selected_color}; border: 2px solid #888; }}")
        preview_row.addWidget(self.preview_btn)
        self.hex_entry = QLineEdit(self.selected_color)
        self.hex_entry.setFixedWidth(150)
        preview_row.addWidget(self.hex_entry)
        sys_btn = QPushButton("自定义...")
        sys_btn.setFixedWidth(100)
        sys_btn.clicked.connect(self._open_sys_picker)
        preview_row.addWidget(sys_btn)
        preview_row.addStretch()
        main_layout.addLayout(preview_row)

        main_layout.addStretch()

        # 底部按钮
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.setProperty("cssClass", "secondary")
        cancel_btn.setFixedWidth(100)
        cancel_btn.clicked.connect(self._cancel)
        btn_row.addWidget(cancel_btn)
        ok_btn = QPushButton("确定")
        ok_btn.setFixedWidth(100)
        ok_btn.clicked.connect(self._confirm)
        btn_row.addWidget(ok_btn)
        main_layout.addLayout(btn_row)

    def _select_and_close(self, color):
        self.result = color
        self.accept()

    def _open_sys_picker(self):
        cdlg = QColorDialog(QColor(self.selected_color), self)
        cdlg.setWindowTitle("自定义颜色")
        cdlg.setOption(QColorDialog.DontUseNativeDialog, True)
        # 中文化按钮
        for btn in cdlg.findChildren(QPushButton):
            t = btn.text()
            _tr = {"OK":"确定","Cancel":"取消","&Pick Screen Color":"取色","&Add to Custom Colors":"添加到自定义",
                   "&Basic colors":"基本颜色","&Custom colors":"自定义颜色","&Define Custom Colors >>":"更多自定义颜色 >>",
                   "Hu&e:":"色相:","&Sat:":"饱和:","&Val:":"明度:","&Red:":"红:","&Green:":"绿:","Bl&ue:":"蓝:","A&lpha channel:":"透明度:","&HTML:":"HTML:"}
            if t in _tr: btn.setText(_tr[t])
        for lbl in cdlg.findChildren(QLabel):
            t = lbl.text()
            _tr = {"Hu&e:":"色相:","&Sat:":"饱和:","&Val:":"明度:","&Red:":"红:","&Green:":"绿:","Bl&ue:":"蓝:","A&lpha channel:":"透明度:","&HTML:":"HTML:",
                   "&Basic colors":"基本颜色","&Custom colors":"自定义颜色"}
            if t in _tr: lbl.setText(_tr[t])
        for gb in cdlg.findChildren(QGroupBox):
            t = gb.title()
            _tr = {"&Basic colors":"基本颜色","&Custom colors":"自定义颜色"}
            if t in _tr: gb.setTitle(_tr[t])
        if cdlg.exec() == QDialog.Accepted:
            c = cdlg.currentColor()
        else:
            c = QColor()  # invalid
        if c.isValid():
            self.selected_color = c.name().upper()
            self.hex_entry.setText(self.selected_color)
            self.preview_btn.setStyleSheet(f"QPushButton {{ background-color: {self.selected_color}; border: 2px solid #888; }}")

    def _confirm(self):
        val = self.hex_entry.text().strip()
        if not val.startswith("#"):
            val = "#" + val
        if re.match(r'^#([0-9A-Fa-f]{6})$', val):
            self.result = val.upper()
            ConfigManager().add_custom_color(self.result)
            self.accept()
        else:
            messagebox.showwarning("格式错误", "请输入正确的十六进制颜色代码 (如 #FF0000)")

    def _cancel(self):
        self.result = None
        self.reject()


# ========== 编辑队列对话框 (PySide6) ==========
class QueueEditDialog(QDialog):
    def __init__(self, parent, task):
        super().__init__(parent)
        self.task = task
        self.setWindowTitle("编辑队列任务")
        self.resize(950, 980)
        self.setModal(True)
        self.modified_task = None
        self.ui_vid_entries, self.ui_vid_vars = [], []
        self.ui_vid_open_btns = []
        self.ui_res_entries, self.ui_res_vars, self.ui_res_modes = {}, {}, {}
        self.ui_res_counts = {}
        self.ui_res_open_btns = {}
        self.color_vars = {"border": task.border_color, "grid": task.grid_color}
        self.sticker_alpha_vars = [StringVar(value=str(task.sticker_alphas[i])) for i in range(4)]
        self._create_widgets()
        self._populate()
        # Set icon
        try:
            main_module = sys.modules.get('__main__')
            icon_path = getattr(main_module, 'GLOBAL_ICON_PATH', None)
            if icon_path and os.path.exists(icon_path):
                self.setWindowIcon(QIcon(icon_path))
        except Exception: pass

    def _create_widgets(self):
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        layout = QVBoxLayout(scroll_widget)
        scroll.setWidget(scroll_widget)
        outer.addWidget(scroll)

        # ---- 视频片段 ----
        vf = QGroupBox("视频片段")
        vf_layout = QVBoxLayout(vf)
        self.ui_vid_counts = []
        for i in range(6):
            row = QHBoxLayout()
            v = BooleanVar()
            cb = QCheckBox(f"片段{i+1}")
            v.bind_widget(cb)
            row.addWidget(cb)
            cl = QLabel("0 个")
            cl.setFixedWidth(55)
            e = PathEntryWithDnD(count_label=cl, folder_type="video")
            row.addWidget(e, 1)
            row.addWidget(cl)
            sel_btn = QPushButton("选择")
            sel_btn.setFixedWidth(60)
            sel_btn.clicked.connect(lambda checked, ent=e: self._sel_folder(ent))
            row.addWidget(sel_btn)
            open_btn = QPushButton("📂")
            open_btn.setFixedWidth(35)
            open_btn.clicked.connect(lambda checked, ent=e: self._open_folder(ent))
            row.addWidget(open_btn)
            vf_layout.addLayout(row)
            self.ui_vid_entries.append(e)
            self.ui_vid_vars.append(v)
            self.ui_vid_open_btns.append(open_btn)
            self.ui_vid_counts.append(cl)
        layout.addWidget(vf)

        # ---- 资源配置 ----
        rf = QGroupBox("资源配置")
        rf_layout = QVBoxLayout(rf)
        self.ui_bgm_db = QLineEdit(); self.ui_bgm_db.setFixedWidth(40)
        for key, lbl in [("bgm", "背景音乐"), ("opening", "片头视频"), ("ending", "片尾视频")]:
            row = QHBoxLayout()
            v = BooleanVar()
            cb = QCheckBox(lbl)
            v.bind_widget(cb)
            row.addWidget(cb)
            # BGM行额外插入dB控件
            if key == "bgm":
                row.addWidget(QLabel("dB:"))
                row.addWidget(self.ui_bgm_db)
            cl = QLabel("0 个")
            cl.setFixedWidth(55)
            e = PathEntryWithDnD(count_label=cl, folder_type="video")
            row.addWidget(e, 1)
            row.addWidget(cl)
            m = QComboBox()
            m.addItems(["随机循环不重复", "顺序循环不重复", "智能均衡不重复"])
            m.setFixedWidth(120)
            row.addWidget(m)
            sel_btn = QPushButton("选择")
            sel_btn.setFixedWidth(60)
            sel_btn.clicked.connect(lambda checked, ent=e: self._sel_folder(ent))
            row.addWidget(sel_btn)
            open_btn = QPushButton("📂")
            open_btn.setFixedWidth(35)
            open_btn.clicked.connect(lambda checked, ent=e: self._open_folder(ent))
            row.addWidget(open_btn)
            rf_layout.addLayout(row)
            self.ui_res_entries[key] = e
            self.ui_res_vars[key] = v
            self.ui_res_modes[key] = m
            self.ui_res_counts[key] = cl
            self.ui_res_open_btns[key] = open_btn

        # 贴纸
        stk_group = QGroupBox("贴纸配置")
        stk_layout = QVBoxLayout(stk_group)
        for i in range(4):
            row = QHBoxLayout()
            v = BooleanVar()
            cb = QCheckBox(f"贴纸{i+1}")
            v.bind_widget(cb)
            row.addWidget(cb)
            row.addWidget(QLabel("透明度:"))
            alpha_e = QLineEdit()
            alpha_e.setFixedWidth(45)
            alpha_e.setValidator(QDoubleValidator(0.0, 1.0, 2, alpha_e))
            alpha_e.setToolTip("贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)")
            self.sticker_alpha_vars[i].bind_widget(alpha_e)
            row.addWidget(alpha_e)
            cl = QLabel("0 个")
            cl.setFixedWidth(55)
            e = PathEntryWithDnD(count_label=cl, folder_type="image")
            row.addWidget(e, 1)
            row.addWidget(cl)
            m = QComboBox()
            m.addItems(["随机循环不重复", "顺序循环不重复", "智能均衡不重复"])
            m.setFixedWidth(120)
            row.addWidget(m)
            sel_btn = QPushButton("选择")
            sel_btn.setFixedWidth(60)
            sel_btn.clicked.connect(lambda checked, ent=e: self._sel_folder(ent))
            row.addWidget(sel_btn)
            open_btn = QPushButton("📂")
            open_btn.setFixedWidth(35)
            open_btn.clicked.connect(lambda checked, ent=e: self._open_folder(ent))
            row.addWidget(open_btn)
            stk_layout.addLayout(row)
            self.ui_res_entries[f"sticker{i}"] = e
            self.ui_res_vars[f"sticker{i}"] = v
            self.ui_res_modes[f"sticker{i}"] = m
            self.ui_res_counts[f"sticker{i}"] = cl
            self.ui_res_open_btns[f"sticker{i}"] = open_btn
        rf_layout.addWidget(stk_group)
        # 背景素材行
        bg_row = QHBoxLayout()
        self.ui_bg_mat_en = BooleanVar(); bg_cb = QCheckBox("背景素材"); bg_cb.setFixedWidth(80)
        self.ui_bg_mat_en.bind_widget(bg_cb); bg_row.addWidget(bg_cb)
        bg_cl = QLabel("0 个"); bg_cl.setFixedWidth(55)
        self.ui_bg_mat_e = PathEntryWithDnD(count_label=bg_cl, folder_type="image")
        bg_row.addWidget(self.ui_bg_mat_e, 1); bg_row.addWidget(bg_cl)
        self.ui_bg_mat_mode = QComboBox()
        self.ui_bg_mat_mode.addItems(["随机循环不重复","顺序循环不重复","智能均衡不重复"])
        self.ui_bg_mat_mode.setFixedWidth(120); bg_row.addWidget(self.ui_bg_mat_mode)
        bg_sel = QPushButton("选择"); bg_sel.setFixedWidth(60)
        bg_sel.clicked.connect(lambda checked, ent=self.ui_bg_mat_e: self._sel_folder(ent)); bg_row.addWidget(bg_sel)
        bg_open = QPushButton("📂"); bg_open.setFixedWidth(35)
        bg_open.clicked.connect(lambda checked, ent=self.ui_bg_mat_e: self._open_folder(ent)); bg_row.addWidget(bg_open)
        rf_layout.addLayout(bg_row)
        layout.addWidget(rf)

        # ---- 输出配置 ----
        of = QGroupBox("输出配置")
        of_layout = QVBoxLayout(of)
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("输出目录:"))
        self.out_dir_e = PathEntryWithDnD(folder_type="video")
        r1.addWidget(self.out_dir_e, 1)
        sel_btn = QPushButton("选择")
        sel_btn.setFixedWidth(60)
        sel_btn.clicked.connect(lambda: self._sel_folder(self.out_dir_e))
        r1.addWidget(sel_btn)
        open_btn = QPushButton("📂")
        open_btn.setFixedWidth(35)
        open_btn.clicked.connect(lambda: self._open_folder(self.out_dir_e))
        r1.addWidget(open_btn)
        of_layout.addLayout(r1)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("命名:"))
        self.out_name_e = QLineEdit()
        self.out_name_e.setFixedWidth(400)
        r2.addWidget(self.out_name_e)
        r2.addWidget(QLabel("数量:"))
        self.out_cnt_e = QLineEdit()
        self.out_cnt_e.setFixedWidth(60)
        r2.addWidget(self.out_cnt_e)
        r2.addStretch()
        of_layout.addLayout(r2)
        layout.addWidget(of)

        # ---- 处理参数 ----
        pf = QGroupBox("处理参数")
        pf_layout = QVBoxLayout(pf)
        # Row 1 - Speed
        r = QHBoxLayout()
        self.sp_en = BooleanVar(); cb = QCheckBox("视频变速"); self.sp_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("范围:")); self.sp_min = QLineEdit(); self.sp_min.setFixedWidth(40); self.sp_min.setValidator(QDoubleValidator(0.5, 2.0, 3, self.sp_min)); self.sp_min.setToolTip("变速范围: 0.5 ~ 2.0 (倍速)"); r.addWidget(self.sp_min)
        r.addWidget(QLabel("-")); self.sp_max = QLineEdit(); self.sp_max.setFixedWidth(40); self.sp_max.setValidator(QDoubleValidator(0.5, 2.0, 3, self.sp_max)); self.sp_max.setToolTip("变速范围: 0.5 ~ 2.0 (倍速)"); r.addWidget(self.sp_max)
        self.sp_keep = BooleanVar(); cb2 = QCheckBox("同步变调"); self.sp_keep.bind_widget(cb2); r.addWidget(cb2)
        self.pre_en = BooleanVar(); cb3 = QCheckBox("前置编码"); self.pre_en.bind_widget(cb3); r.addWidget(cb3)
        r.addWidget(QLabel("比特率:")); self.pre_br = QLineEdit(); self.pre_br.setFixedWidth(60); r.addWidget(self.pre_br)
        r.addWidget(QLabel("k")); r.addStretch()
        pf_layout.addLayout(r)
        # Row 2 - Frame drop
        r = QHBoxLayout()
        self.dr_en = BooleanVar(); cb = QCheckBox("视频抽帧"); self.dr_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("步长:")); self.dr_min = QLineEdit(); self.dr_min.setFixedWidth(40); self.dr_min.setValidator(QIntValidator(2, 9999, self.dr_min)); self.dr_min.setToolTip("抽帧间隔下限: 2 ~ 9999\n含义: 每 N 帧抽一帧丢弃, 比如 40 表示每 40 帧抽走 1 帧\nN 越小丢得越多, N=2 几乎一半被丢"); r.addWidget(self.dr_min)
        r.addWidget(QLabel("-")); self.dr_max = QLineEdit(); self.dr_max.setFixedWidth(40); self.dr_max.setValidator(QIntValidator(2, 9999, self.dr_max)); self.dr_max.setToolTip("抽帧间隔上限: 2 ~ 9999\n含义: 每 N 帧抽一帧丢弃, 实际间隔在 [下限, 上限] 之间随机"); r.addWidget(self.dr_max)
        lbl = QLabel("抽一帧"); lbl.setStyleSheet("color: gray;"); r.addWidget(lbl); r.addStretch()
        pf_layout.addLayout(r)
        # Row 3 - FPS
        r = QHBoxLayout()
        self.fp_en = BooleanVar(); cb = QCheckBox("视频帧率"); self.fp_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("范围:")); self.fp_min = QLineEdit(); self.fp_min.setFixedWidth(40); self.fp_min.setValidator(QIntValidator(1, 240, self.fp_min)); self.fp_min.setToolTip("目标帧率: 1 ~ 240 (fps)"); r.addWidget(self.fp_min)
        r.addWidget(QLabel("-")); self.fp_max = QLineEdit(); self.fp_max.setFixedWidth(40); self.fp_max.setValidator(QIntValidator(1, 240, self.fp_max)); self.fp_max.setToolTip("目标帧率: 1 ~ 240 (fps)"); r.addWidget(self.fp_max)
        r.addStretch()
        pf_layout.addLayout(r)
        # Row 4 - Zoom + Blur + Rotation
        r = QHBoxLayout()
        self.zm_en = BooleanVar(); cb = QCheckBox("视频缩放"); self.zm_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("比例(%):")); self.zm_sc = QLineEdit(); self.zm_sc.setFixedWidth(65); self.zm_sc.setValidator(QIntValidator(10, 500, self.zm_sc)); self.zm_sc.setToolTip("缩放比例: 10 ~ 500 (%)"); r.addWidget(self.zm_sc)
        self.blur_en = BooleanVar(); cb = QCheckBox("背景模糊"); self.blur_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("模糊度:")); self.blur_str = QLineEdit(); self.blur_str.setFixedWidth(45); self.blur_str.setValidator(QIntValidator(1, 100, self.blur_str)); self.blur_str.setToolTip("模糊强度: 1 ~ 100 (越大越模糊, >50 会明显变慢)"); r.addWidget(self.blur_str)
        self.rot_en = BooleanVar(); cb = QCheckBox("旋转视频"); self.rot_en.bind_widget(cb); r.addWidget(cb)
        r.addWidget(QLabel("角度:")); self.rot_ang = QLineEdit(); self.rot_ang.setFixedWidth(50); self.rot_ang.setValidator(QDoubleValidator(-360.0, 360.0, 2, self.rot_ang)); self.rot_ang.setToolTip("旋转角度: -360 ~ 360 (度)"); r.addWidget(self.rot_ang)
        r.addStretch()
        pf_layout.addLayout(r)
        # Row 5 - Border
        r = QHBoxLayout()
        self.bd_en = BooleanVar(); cb = QCheckBox("边框"); self.bd_en.bind_widget(cb); r.addWidget(cb)
        self.bd_btn = QPushButton(); self.bd_btn.setProperty("cssClass", "color_btn")
        self.bd_btn.setStyleSheet(_color_btn_ss(self.color_vars['border']))
        self.bd_btn.clicked.connect(lambda: self._pick_color("border")); r.addWidget(self.bd_btn)
        self.bd_rand_en = BooleanVar(); _cb = QCheckBox("随机"); self.bd_rand_en.bind_widget(_cb)
        _cb.stateChanged.connect(lambda s: self.bd_btn.setEnabled(not bool(s))); r.addWidget(_cb)
        r.addWidget(QLabel("宽:")); self.bd_w = QLineEdit(); self.bd_w.setFixedWidth(45); self.bd_w.setValidator(QIntValidator(1, 500, self.bd_w)); self.bd_w.setToolTip("边框宽度: 1 ~ 500 (像素)"); r.addWidget(self.bd_w)
        r.addWidget(QLabel("透明:")); self.bd_a = QLineEdit(); self.bd_a.setFixedWidth(45); self.bd_a.setValidator(QDoubleValidator(0.0, 1.0, 2, self.bd_a)); self.bd_a.setToolTip("边框透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)"); r.addWidget(self.bd_a)
        self.bd_s = QComboBox(); self.bd_s.addItems(["四周", "上下", "左右"]); self.bd_s.setFixedWidth(80); r.addWidget(self.bd_s)
        r.addStretch()
        pf_layout.addLayout(r)
        # Row 6 - Grid
        r = QHBoxLayout()
        self.gr_en = BooleanVar(); cb = QCheckBox("网格"); self.gr_en.bind_widget(cb); r.addWidget(cb)
        self.gr_btn = QPushButton(); self.gr_btn.setProperty("cssClass", "color_btn")
        self.gr_btn.setStyleSheet(_color_btn_ss(self.color_vars['grid']))
        self.gr_btn.clicked.connect(lambda: self._pick_color("grid")); r.addWidget(self.gr_btn)
        self.gr_rand_en = BooleanVar(); _cb = QCheckBox("随机"); self.gr_rand_en.bind_widget(_cb)
        _cb.stateChanged.connect(lambda s: self.gr_btn.setEnabled(not bool(s))); r.addWidget(_cb)
        r.addWidget(QLabel("W:H:")); self.gr_w = QLineEdit(); self.gr_w.setFixedWidth(45); self.gr_w.setValidator(QIntValidator(1, 2000, self.gr_w)); self.gr_w.setToolTip("网格单元宽度: 1 ~ 2000 (像素)"); r.addWidget(self.gr_w)
        r.addWidget(QLabel(":")); self.gr_h = QLineEdit(); self.gr_h.setFixedWidth(45); self.gr_h.setValidator(QIntValidator(1, 2000, self.gr_h)); self.gr_h.setToolTip("网格单元高度: 1 ~ 2000 (像素)"); r.addWidget(self.gr_h)
        r.addWidget(QLabel("线:")); self.gr_th = QLineEdit(); self.gr_th.setFixedWidth(45); self.gr_th.setValidator(QIntValidator(1, 100, self.gr_th)); self.gr_th.setToolTip("网格线宽: 1 ~ 100 (像素)"); r.addWidget(self.gr_th)
        r.addWidget(QLabel("透明:")); self.gr_a = QLineEdit(); self.gr_a.setFixedWidth(45); self.gr_a.setValidator(QDoubleValidator(0.0, 1.0, 2, self.gr_a)); self.gr_a.setToolTip("网格透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)"); r.addWidget(self.gr_a)
        r.addStretch()
        # 🎨 变体参数按钮（与网格同一行，右侧）
        _variant_btn = QPushButton("🎨 变体参数")
        _variant_btn.setFixedSize(90, 24)
        _variant_btn.setToolTip("编辑此任务的变体增强配置")
        _variant_btn.clicked.connect(self._open_variant_for_task)
        r.addWidget(_variant_btn)
        pf_layout.addLayout(r)
        layout.addWidget(pf)

        # ---- 底部按钮 ----
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.setProperty("cssClass", "secondary")
        cancel_btn.clicked.connect(self._cancel)
        btn_row.addWidget(cancel_btn)
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self._save)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def showEvent(self, event):
        """★ 修复：对话框显示时重建所有 QComboBox 的 delegate，防止 hover 高亮丢失"""
        super().showEvent(event)
        _fix_combo_delegates(self)

    def _pick_color(self, target):
        cur = self.color_vars[target]
        dlg = ColorPickerDialog(self, cur)
        dlg.exec()
        if dlg.result:
            self.color_vars[target] = dlg.result
            btn = self.bd_btn if target == "border" else self.gr_btn
            btn.setStyleSheet(_color_btn_ss(dlg.result))

    def _sel_folder(self, e):
        p = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if p:
            e.setText(p)
            if hasattr(e, '_trigger_update'):
                e._trigger_update()

    def _open_folder(self, entry_widget):
        path = entry_widget.text().strip() if hasattr(entry_widget, 'text') else ""
        if not path or not os.path.isdir(path):
            messagebox.showwarning("提示", f"路径无效或文件夹不存在:\n{path}")
            return
        try:
            if sys.platform == 'win32': os.startfile(path)
            elif sys.platform == 'darwin': subprocess.Popen(['open', path])
            else: subprocess.Popen(['xdg-open', path])
        except Exception as e:
            messagebox.showerror("错误", f"打开文件夹失败: {e}")

    def _populate(self):
        for i in range(6):
            self.ui_vid_vars[i].set(self.task.video_enabled[i])
            self.ui_vid_entries[i].setText(self.task.video_segments[i])
            if self.task.video_segments[i] and os.path.isdir(self.task.video_segments[i]):
                self.ui_vid_entries[i]._trigger_update()

        for k, attr in {"bgm": "bgm_path", "opening": "opening_path", "ending": "ending_path"}.items():
            self.ui_res_vars[k].set(getattr(self.task, f"{k}_enabled"))
            self.ui_res_entries[k].setText(getattr(self.task, attr))
            idx = self.ui_res_modes[k].findText(getattr(self.task, f"{k}_mode"))
            if idx >= 0: self.ui_res_modes[k].setCurrentIndex(idx)
            path = getattr(self.task, attr)
            if path: self.ui_res_entries[k]._trigger_update()

        for i in range(4):
            self.ui_res_vars[f"sticker{i}"].set(self.task.sticker_enableds[i])
            self.ui_res_entries[f"sticker{i}"].setText(self.task.sticker_dirs[i])
            idx = self.ui_res_modes[f"sticker{i}"].findText(self.task.sticker_modes[i])
            if idx >= 0: self.ui_res_modes[f"sticker{i}"].setCurrentIndex(idx)
            self.sticker_alpha_vars[i].set(str(self.task.sticker_alphas[i]))
            if self.task.sticker_dirs[i]: self.ui_res_entries[f"sticker{i}"]._trigger_update()

        self.out_dir_e.setText(self.task.output_dir)
        self.out_name_e.setText(self.task.output_name)
        self.out_cnt_e.setText(str(self.task.output_count))

        self.sp_en.set(self.task.speed_enabled)
        self.sp_min.setText(str(self.task.speed_min)); self.sp_max.setText(str(self.task.speed_max))
        self.sp_keep.set(self.task.speed_pitch_keep)
        self.pre_en.set(self.task.preencode_enabled)
        self.pre_br.setText(self.task.preencode_bitrate.replace('k', ''))
        self.dr_en.set(self.task.frame_drop_enabled)
        self.dr_min.setText(str(self.task.frame_drop_min)); self.dr_max.setText(str(self.task.frame_drop_max))
        self.fp_en.set(self.task.fps_enabled)
        self.fp_min.setText(str(self.task.fps_min)); self.fp_max.setText(str(self.task.fps_max))
        self.zm_en.set(self.task.zoom_enabled); self.zm_sc.setText(str(self.task.zoom_scale))
        self.ui_bgm_db.setText(str(getattr(self.task, 'bgm_volume_db', 0)))
        self.blur_en.set(getattr(self.task, 'blur_enabled', False))
        self.blur_str.setText(str(getattr(self.task, 'blur_strength', 20)))
        self.rot_en.set(getattr(self.task, 'rotation_enabled', False))
        self.rot_ang.setText(str(getattr(self.task, 'rotation_angle', 0)))
        # 背景素材
        self.ui_bg_mat_en.set(getattr(self.task, 'bg_material_enabled', False))
        self.ui_bg_mat_e.setText(getattr(self.task, 'bg_material_path', ''))
        bg_mode_idx = self.ui_bg_mat_mode.findText(getattr(self.task, 'bg_material_mode', '随机循环不重复'))
        if bg_mode_idx >= 0: self.ui_bg_mat_mode.setCurrentIndex(bg_mode_idx)
        if getattr(self.task, 'bg_material_path', ''): self.ui_bg_mat_e._trigger_update()
        self.bd_en.set(self.task.border_enabled)
        self.bd_w.setText(str(self.task.border_width)); self.bd_a.setText(f"{self.task.border_alpha:.2f}")
        idx = self.bd_s.findText(self.task.border_style)
        if idx >= 0: self.bd_s.setCurrentIndex(idx)
        self.bd_btn.setStyleSheet(_color_btn_ss(self.task.border_color))
        self.bd_rand_en.set(getattr(self.task, 'border_random_color', False))
        self.gr_en.set(self.task.grid_enabled)
        self.gr_w.setText(str(self.task.grid_w)); self.gr_h.setText(str(self.task.grid_h))
        self.gr_th.setText(str(self.task.grid_thickness)); self.gr_a.setText(f"{self.task.grid_alpha:.2f}")
        self.gr_btn.setStyleSheet(_color_btn_ss(self.task.grid_color))
        self.gr_rand_en.set(getattr(self.task, 'grid_random_color', False))

    def _save(self):
        try:
            t = VideoMergeTask()
            if hasattr(self.task, 'task_id') and self.task.task_id and len(str(self.task.task_id)) >= 8:
                t.task_id = self.task.task_id
            else:
                t.task_id = str(uuid.uuid4())[:8]  # ★ 8字符ID：42亿可能值，2000任务碰撞率~0.0005%
            for i in range(6):
                t.video_enabled[i] = self.ui_vid_vars[i].get()
                t.video_segments[i] = self.ui_vid_entries[i].text().strip()
            for k in ["bgm", "opening", "ending"]:
                setattr(t, f"{k}_enabled", self.ui_res_vars[k].get())
                setattr(t, f"{k}_path", self.ui_res_entries[k].text().strip())
                setattr(t, f"{k}_mode", self.ui_res_modes[k].currentText())
            try: t.bgm_volume_db = float(self.ui_bgm_db.text() or 0)
            except Exception: t.bgm_volume_db = 0
            # ★ 保留原任务的 BGM 混合模式（编辑对话框不修改此设置，由高级设置控制）
            t.bgm_mix_mode = getattr(self.task, 'bgm_mix_mode', 'mix')
            for i in range(4):
                t.sticker_enableds[i] = self.ui_res_vars[f"sticker{i}"].get()
                t.sticker_dirs[i] = self.ui_res_entries[f"sticker{i}"].text().strip()
                t.sticker_modes[i] = self.ui_res_modes[f"sticker{i}"].currentText()
                try: t.sticker_alphas[i] = min(1.0, max(0.0, float(self.sticker_alpha_vars[i].get())))
                except Exception: t.sticker_alphas[i] = 1.0
            t.output_dir = self.out_dir_e.text().strip()
            t.output_name = self.out_name_e.text().strip() or "output"
            t.output_count = max(1, int(self.out_cnt_e.text() or 1))
            t.combine_mode = self.task.combine_mode
            t.output_resolution = self.task.output_resolution
            t.use_nvidia = self.task.use_nvidia
            t.gpu_mode = getattr(self.task, 'gpu_mode', 'GPU+CPU')
            t.gpu_rage_mode = getattr(self.task, 'gpu_rage_mode', False)
            t.cpu_core_count = getattr(self.task, 'cpu_core_count', 0)
            t.thread_count = self.task.thread_count
            t.speed_enabled = self.sp_en.get()
            t.speed_min = max(0.5, min(2.0, float(self.sp_min.text() or 0.95))); t.speed_max = max(0.5, min(2.0, float(self.sp_max.text() or 1.1)))  # ★ H1: 钳制 atempo 范围, 防音画不同步
            t.speed_pitch_keep = self.sp_keep.get()
            t.preencode_enabled = self.pre_en.get()
            t.preencode_bitrate = f"{self.pre_br.text().strip() or '6000'}k"
            t.frame_drop_enabled = self.dr_en.get()
            t.frame_drop_min = max(2, min(9999, int(self.dr_min.text() or 40))); t.frame_drop_max = max(2, min(9999, int(self.dr_max.text() or 50)))  # ★ 钳制 2-9999
            t.fps_enabled = self.fp_en.get()
            t.fps_min = int(self.fp_min.text() or 25); t.fps_max = int(self.fp_max.text() or 40)
            t.zoom_enabled = self.zm_en.get(); t.zoom_scale = max(10.0, min(500.0, float(self.zm_sc.text() or 100.0)))  # ★ G5: 钳制 10%-500%
            t.blur_enabled = self.blur_en.get(); t.blur_strength = min(100, max(1, int(self.blur_str.text() or 20)))
            t.rotation_enabled = self.rot_en.get(); t.rotation_angle = float(self.rot_ang.text() or 0)
            t.bg_material_enabled = self.ui_bg_mat_en.get()
            t.bg_material_path = self.ui_bg_mat_e.text().strip()
            t.bg_material_mode = self.ui_bg_mat_mode.currentText()
            t.border_enabled = self.bd_en.get(); t.border_color = self.color_vars["border"]
            t.border_random_color = self.bd_rand_en.get()
            t.border_alpha = min(1.0, max(0.0, float(self.bd_a.text() or 1.0))); t.border_width = int(self.bd_w.text() or 20)
            t.border_style = self.bd_s.currentText()
            t.grid_enabled = self.gr_en.get(); t.grid_color = self.color_vars["grid"]
            t.grid_random_color = self.gr_rand_en.get()
            t.grid_alpha = min(1.0, max(0.0, float(self.gr_a.text() or 0.5)))
            t.grid_w = int(self.gr_w.text() or 100); t.grid_h = int(self.gr_h.text() or 100)
            t.grid_thickness = int(self.gr_th.text() or 2)
            if not t.output_dir or not os.path.isdir(t.output_dir):
                messagebox.showwarning("错误", "输出目录无效"); return
            # #2 保留原任务的颜色标签
            t.color_tag = getattr(self.task, 'color_tag', '')
            # #9 保留跳过状态
            t.skipped = getattr(self.task, 'skipped', False)
            # #11 保留正则命名规则（编辑对话框不修改规则，仅保留）
            t.naming_regex_rules = getattr(self.task, 'naming_regex_rules', {})
            # 🎨 保留所有变体增强字段（编辑对话框不暴露此分组，直接从原任务继承）
            _variant_fields = (
                'variant_enabled',
                'variant_eq_enabled','variant_eq_bright_min','variant_eq_bright_max',
                'variant_eq_cont_min','variant_eq_cont_max','variant_eq_sat_min','variant_eq_sat_max',
                'variant_eq_gamma_min','variant_eq_gamma_max','variant_eq_opa_min','variant_eq_opa_max',
                'variant_hue_enabled','variant_hue_min','variant_hue_max',
                'variant_hue_opa_min','variant_hue_opa_max',
                'variant_flip_enabled','variant_flip_mode','variant_flip_random_chance',
                'variant_noise_enabled','variant_noise_min','variant_noise_max',
                'variant_noise_opa_min','variant_noise_opa_max',
                'variant_preset_enabled','variant_preset_list',
                'variant_preset_opa_min','variant_preset_opa_max',
                'variant_kenburns_enabled','variant_kenburns_scale_min','variant_kenburns_scale_max',
                'variant_kenburns_dir',
                'variant_trim_enabled','variant_trim_head_min','variant_trim_head_max',
                'variant_trim_tail_min','variant_trim_tail_max',
                'variant_randcrop_enabled','variant_randcrop_min','variant_randcrop_max',
                'variant_volume_enabled','variant_vol_min','variant_vol_max',
                'variant_pitch_enabled','variant_pitch_min','variant_pitch_max',
                'variant_nvenc_with_blend_mode',
            )
            for _vf in _variant_fields:
                if hasattr(self.task, _vf):
                    setattr(t, _vf, getattr(self.task, _vf))
            self.modified_task = t
            self.accept()
        except Exception as e:
            messagebox.showerror("错误", str(e))

    def _open_edit_naming_regex(self, seg_idx):
        pass  # 编辑对话框不提供此功能

    def _open_variant_for_task(self):
        """打开变体参数弹窗，编辑当前任务的 variant_* 字段"""
        try:
            main = self.parent()
            while main is not None and not hasattr(main, '_open_variant_dialog_for_task'):
                main = main.parent() if hasattr(main, 'parent') else None
            if main is None:
                QMessageBox.warning(self, "提示", "无法定位主窗口，变体参数编辑不可用")
                return
            main._open_variant_dialog_for_task(self.task)
        except Exception as e:
            QMessageBox.warning(self, "错误", f"打开变体参数窗口失败：{e}")

    def _cancel(self):
        self.modified_task = None
        self.reject()

#  §11 正则识别命名弹窗 + 自动队列模板 (重构版)
# ═══════════════════════════════════════════════════════════════

class AutoQueueTemplateEditor(QDialog):
    """★ 自动队列模板编辑器 — 三态复选框逻辑
    三态: Qt.PartiallyChecked=跟随主界面, Qt.Checked=强制启用, Qt.Unchecked=强制禁用
    数值输入框: 为空=不覆盖(用主界面值), 有值=覆盖
    """
    def __init__(self, template_data=None, parent=None, seg_idx=0, mode="private"):
        super().__init__(parent)
        self.setWindowTitle("✏️ 编辑自动队列模板")
        self.setMinimumWidth(704)
        self.setMinimumHeight(400)  # ★ 允许用户向下缩, 默认会自适应内容(见 __init__ 末尾)
        self.result = None
        self._seg_idx = seg_idx  # ★ 当前源片段索引（拖入的片段 N）
        self._mode = mode  # ★ "shared"=共享模板编辑(无锁定), "private"=片段私有(锁N)
        tpl = template_data or {}
        self._orig_template_data = tpl  # 给 _on_save 用,保留 id/source_id

        # ★ 三态复选框样式（橙色=跟随主界面，蓝色=启用，灰色=禁用）
        # 使用统一检测函数，解决「跟随系统」模式下三态 CSS 为空的问题
        self._tristate_css = _get_tristate_css()

        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.setContentsMargins(10, 10, 10, 10)

        # 名称
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("模板名称："))
        self._name_edit = QLineEdit(tpl.get("name", ""))
        self._name_edit.setPlaceholderText("请输入模板名称")
        name_row.addWidget(self._name_edit, 1)
        root.addLayout(name_row)

        # 追加模板名开关
        self._append_name_cb = QCheckBox("多模板时在命名后追加模板名防冲突")
        self._append_name_cb.setChecked(tpl.get("append_tpl_name", False))
        root.addWidget(self._append_name_cb)

        tip = QLabel("💡 三态复选框：🟠 橙色=跟随主界面  🔵 蓝色勾选=强制启用  ⬜ 灰色空=强制禁用\n"
                      "    数值输入框：留空=不覆盖(用主界面值)，输入数值=覆盖主界面")
        tip.setWordWrap(True)
        tip.setStyleSheet("font-size: 10px; color: #888; padding: 4px;")
        root.addWidget(tip)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_w = QWidget()
        lay = QVBoxLayout(scroll_w)
        lay.setSpacing(6)

        # ---- ★ 片段启用状态（新增）----
        g0 = QGroupBox("📂 片段启用状态")
        g0_l = QHBoxLayout(g0)
        g0_l.setSpacing(8)
        self._seg_cbs = {}
        for i in range(6):
            cb = QCheckBox(f"片段{i+1}")
            if self._mode == "private" and i == self._seg_idx:
                # 私有模式: 当前源片段强制启用、不可修改
                cb.setChecked(True)
                cb.setEnabled(False)
                cb.setToolTip(f"私有副本归属片段{i+1}，强制启用且不可修改")
            else:
                cb.setTristate(True)
                cb.setCheckState(self._str_to_state(tpl.get(f"seg{i}_enabled", "unchecked" if self._mode=="shared" else "partial")))
                cb.setToolTip("🟠 跟随主界面  🔵 强制启用  ⬜ 强制禁用")
            g0_l.addWidget(cb)
            self._seg_cbs[i] = cb
        g0_l.addStretch()
        lay.addWidget(g0)

        # ---- 资源配置 ----
        # ★ 字段元数据: vk → (validator_factory, tooltip, width)
        # validator_factory 接受 parent widget 返回 QValidator 实例
        def _v_int(lo, hi):
            return lambda p: QIntValidator(lo, hi, p)
        def _v_dbl(lo, hi, dec):
            return lambda p: QDoubleValidator(lo, hi, dec, p)
        _FIELD_META = {
            # 资源配置
            "bgm_volume_db":   (_v_dbl(-60.0, 20.0, 1), "BGM 音量调整: -60.0 ~ +20.0 (dB)", 60),
            "sticker0_alpha":  (_v_dbl(0.0, 1.0, 2),    "贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 60),
            "sticker1_alpha":  (_v_dbl(0.0, 1.0, 2),    "贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 60),
            "sticker2_alpha":  (_v_dbl(0.0, 1.0, 2),    "贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 60),
            "sticker3_alpha":  (_v_dbl(0.0, 1.0, 2),    "贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 60),
            # 视频处理参数
            "sp_min":   (_v_dbl(0.5, 2.0, 3),     "变速范围下限: 0.5 ~ 2.0 (倍速)", 50),
            "sp_max":   (_v_dbl(0.5, 2.0, 3),     "变速范围上限: 0.5 ~ 2.0 (倍速)", 50),
            "pre_br":   (_v_int(100, 100000),     "预编码码率: 100 ~ 100000 (kbps)", 70),  # ★ 加宽
            "dr_min":   (_v_int(2, 9999),         "抽帧间隔下限: 2 ~ 9999\n含义: 每 N 帧抽一帧丢弃, 比如 40 表示每 40 帧抽走 1 帧", 50),
            "dr_max":   (_v_int(2, 9999),         "抽帧间隔上限: 2 ~ 9999\n含义: 实际间隔在 [下限, 上限] 之间随机", 50),
            "fp_min":   (_v_int(1, 240),          "目标帧率下限: 1 ~ 240 (fps)", 50),
            "fp_max":   (_v_int(1, 240),          "目标帧率上限: 1 ~ 240 (fps)", 50),
            "zoom_sc":  (_v_int(10, 500),         "缩放比例: 10 ~ 500 (%)", 50),
            "blur_str": (_v_int(1, 100),          "模糊强度: 1 ~ 100 (越大越模糊, >50 会明显变慢)", 50),
            "rot_ang":  (_v_dbl(-360.0, 360.0, 2),"旋转角度: -360 ~ 360 (度)", 55),
            "bd_w":     (_v_int(1, 500),          "边框宽度: 1 ~ 500 (像素)", 50),
            "bd_a":     (_v_dbl(0.0, 1.0, 2),     "边框透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 50),
            "gr_w":     (_v_int(1, 2000),         "网格单元宽度: 1 ~ 2000 (像素)", 50),
            "gr_h":     (_v_int(1, 2000),         "网格单元高度: 1 ~ 2000 (像素)", 50),
            "gr_th":    (_v_int(1, 100),          "网格线宽: 1 ~ 100 (像素)", 50),
            "gr_a":     (_v_dbl(0.0, 1.0, 2),     "网格透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)", 50),
        }

        g1 = QGroupBox("🎵 资源配置（启用状态）")
        g1_l = QVBoxLayout(g1)
        self._res_cbs = {}
        self._res_vals = {}
        self._res_paths = {}  # ★ 新增: 路径字段 (enabled_key → QLineEdit)
        # ★ 资源项: (enabled_key, label, [(vk,vl,vd)...], path_key_or_None, folder_type)
        #   path_key=None 表示该项无路径字段(保留以备扩展); 当前 8 项都有路径
        res_items = [
            ("bgm_enabled", "BGM", [("bgm_volume_db", "dB", "-6")], "bgm_path", "video"),
            ("opening_enabled", "片头", [], "opening_path", "video"),
            ("ending_enabled", "片尾", [], "ending_path", "video"),
            ("sticker0_enabled", "贴纸1", [("sticker0_alpha", "透明度", "1.0")], "sticker0_path", "image"),
            ("sticker1_enabled", "贴纸2", [("sticker1_alpha", "透明度", "1.0")], "sticker1_path", "image"),
            ("sticker2_enabled", "贴纸3", [("sticker2_alpha", "透明度", "1.0")], "sticker2_path", "image"),
            ("sticker3_enabled", "贴纸4", [("sticker3_alpha", "透明度", "1.0")], "sticker3_path", "image"),
            ("bg_material_enabled", "背景素材", [], "bg_material_path", "image"),
        ]
        for key, label, val_fields, path_key, folder_type in res_items:
            row = QHBoxLayout()
            cb = QCheckBox(label)
            cb.setTristate(True)
            cb.setCheckState(self._str_to_state(tpl.get(key, "partial")))
            cb.setFixedWidth(75)
            row.addWidget(cb)
            self._res_cbs[key] = cb
            for vk, vl, vd in val_fields:
                row.addWidget(QLabel(f"  {vl}:"))
                ve = QLineEdit(str(tpl.get(vk, "")))
                # ★ 应用字段元数据 (validator + tooltip + 自定义宽度)
                _meta = _FIELD_META.get(vk)
                if _meta:
                    _vf, _tip, _w = _meta
                    ve.setFixedWidth(_w)
                    ve.setValidator(_vf(ve))
                    ve.setToolTip(_tip)
                else:
                    ve.setFixedWidth(60)
                ve.setPlaceholderText(vd)
                row.addWidget(ve)
                self._res_vals[vk] = ve
            # ★ 路径控件并入同一行 (留空=跟随主界面, 有值+复选框checked=覆盖)
            if path_key:
                row.addSpacing(8)
                row.addWidget(QLabel("📁"))
                pe = PathEntryWithDnD(folder_type=folder_type)
                pe.setText(str(tpl.get(path_key, "")))
                pe.setPlaceholderText("留空=跟随主界面；拖入文件夹或点「选择」(需复选框=强制启用才生效)")
                pe.setToolTip(
                    "模板路径覆盖规则：\n"
                    "  • 复选框「🔵 强制启用」 + 路径非空 → 覆盖主界面路径\n"
                    "  • 复选框「🟠 跟随主界面」或「⬜ 强制禁用」 → 即使有路径也不覆盖\n"
                    "  • 路径框为空 → 始终使用主界面路径\n"
                    "支持拖入文件夹"
                )
                pe.setMinimumWidth(220)
                row.addWidget(pe, 1)  # ★ 拉伸因子 1, 占满剩余空间
                sel_btn = QPushButton("选择")
                sel_btn.setFixedSize(40, 22)
                sel_btn.clicked.connect(lambda _=False, ent=pe: self._tpl_sel_folder(ent))
                row.addWidget(sel_btn)
                open_btn = QPushButton("📂")
                open_btn.setFixedSize(28, 22)
                open_btn.setToolTip("在文件管理器中打开此路径")
                open_btn.clicked.connect(lambda _=False, ent=pe: self._tpl_open_folder(ent))
                row.addWidget(open_btn)
                self._res_paths[path_key] = pe
            else:
                row.addStretch()
            g1_l.addLayout(row)
        lay.addWidget(g1)

        # ---- 视频处理参数 ----
        g2 = QGroupBox("🎬 视频处理参数")
        g2_l = QVBoxLayout(g2)
        self._param_cbs = {}
        self._param_vals = {}
        param_items = [
            ("speed_en", "变速", [("sp_min", "最小", "0.95"), ("sp_max", "最大", "1.1")]),
            ("sp_pitch", "恒调", []),
            ("pre_en", "预编码", [("pre_br", "码率", "6000")]),
            ("dr_en", "抽帧", [("dr_min", "每", "40"), ("dr_max", "~", "50")]),  # ★ 含义: 每 N 帧抽一帧丢弃, N 在 [min, max] 之间
            ("fp_en", "帧率", [("fp_min", "最小", "25"), ("fp_max", "最大", "40")]),
            ("zoom_en", "缩放", [("zoom_sc", "比例%", "100")]),
            ("blur_en", "模糊", [("blur_str", "强度", "20")]),
            ("rot_en", "旋转", [("rot_ang", "角度°", "0")]),
            ("bd_en", "边框", [("bd_w", "宽度", "20"), ("bd_a", "透明度", "1.0")]),
            ("bd_rand", "边框随机颜色", []),
            ("gr_en", "网格", [("gr_w", "宽", "100"), ("gr_h", "高", "100"),
                              ("gr_th", "线宽", "2"), ("gr_a", "透明度", "0.5")]),
            ("gr_rand", "网格随机颜色", []),
        ]
        for key, label, val_fields in param_items:
            row = QHBoxLayout()
            cb = QCheckBox(label)
            cb.setTristate(True)
            cb.setCheckState(self._str_to_state(tpl.get(key, "partial")))
            row.addWidget(cb)
            self._param_cbs[key] = cb
            for vk, vl, vd in val_fields:
                row.addWidget(QLabel(f"  {vl}:"))
                ve = QLineEdit(str(tpl.get(vk, "")))
                # ★ 应用字段元数据 (validator + tooltip + 自定义宽度)
                _meta = _FIELD_META.get(vk)
                if _meta:
                    _vf, _tip, _w = _meta
                    ve.setFixedWidth(_w)
                    ve.setValidator(_vf(ve))
                    ve.setToolTip(_tip)
                else:
                    ve.setFixedWidth(40)
                ve.setPlaceholderText(vd)
                row.addWidget(ve)
                self._param_vals[vk] = ve
            row.addStretch()
            g2_l.addLayout(row)
        lay.addWidget(g2)

        # ★ 把"变体参数"按钮挂在视频处理参数最后一行（网格随机颜色行）右边
        #   先构造普通参数行，然后在 gr_rand 这一行后端追加按钮
        # 注意：直接在循环中处理比较繁琐，这里循环结束后抓取最后一行的 layout 追加按钮
        if g2_l.count() > 0:
            _last_item = g2_l.itemAt(g2_l.count() - 1)
            _last_layout = _last_item.layout() if _last_item is not None else None
            if _last_layout is not None:
                # 最后一行是 gr_rand（网格随机颜色） — 在它 addStretch 之后加按钮
                _variant_btn = QPushButton("🎨 变体参数")
                _variant_btn.setFixedSize(100, 24)
                _variant_btn.setToolTip("编辑此模板的变体增强配置（三态覆盖）")
                _variant_btn.clicked.connect(self._open_variant_tpl_dialog)
                _last_layout.addWidget(_variant_btn)

        # ★ 变体模板数据 — 不再内嵌分组，改存为字符串 dict（与其他 tpl 字段一致的语义）
        #   弹窗里构造 widget 读写 self._variant_tpl_data
        self._variant_tpl_data = {}
        # 抽取 tpl 里所有 variant_* 开头的字段存下来
        for _k, _v in tpl.items():
            if isinstance(_k, str) and _k.startswith("variant_"):
                self._variant_tpl_data[_k] = _v

        # 说明
        info = QLabel("💡 路径覆盖规则：只有复选框为「🔵 强制启用」且路径框有值时才覆盖主界面\n"
                       "    「🟠 跟随主界面」或「⬜ 强制禁用」时即使路径框有值也不覆盖\n"
                       "💡 以下参数始终读取主界面：输出目录、分辨率、GPU模式、线程数、合成模式、资源选取模式")
        info.setWordWrap(True)
        info.setStyleSheet("font-size: 10px; color: #666; padding: 4px;")
        lay.addWidget(info)

        scroll.setWidget(scroll_w)
        root.addWidget(scroll, 1)

        # 按钮
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel = QPushButton("取消"); cancel.clicked.connect(self.reject)
        save = QPushButton("💾 保存"); save.clicked.connect(self._on_save)
        btn_row.addWidget(cancel); btn_row.addWidget(save)
        root.addLayout(btn_row)

        # ★ 默认尺寸: 自适应内容, 让用户初次打开时不需要滚动
        # 用 QTimer.singleShot(0) 延迟到事件循环, 确保布局已完成 sizeHint 计算
        def _fit_to_content():
            try:
                scroll_w.adjustSize()
                content_h = scroll_w.sizeHint().height()
                # scroll 框架边距 + 滚动区周围其它控件(name/tip/checkbox/buttons) 的总高度
                non_scroll_h = self.sizeHint().height() - scroll.sizeHint().height()
                if non_scroll_h < 0: non_scroll_h = 160  # 兜底
                target = content_h + non_scroll_h + 30  # +30 给一点呼吸空间
                # 别超过屏幕可用高度的 90%
                try:
                    avail_geo = QApplication.primaryScreen().availableGeometry()
                    target = min(target, int(avail_geo.height() * 0.92))
                except Exception:
                    avail_geo = None
                target = max(target, self.minimumHeight())
                self.resize(self.width(), target)
                # ★ resize 后必须重新居中 — 否则窗口下半截会掉到屏幕外
                # 优先相对顶层窗口(主界面)居中, 不用直接父(可能是 NamingRegexDialog)
                try:
                    # 找最顶层的窗口作为居中参照（跳过 NamingRegexDialog 之类的中间对话框）
                    _top = self.parentWidget()
                    while _top is not None and _top.parentWidget() is not None:
                        _top = _top.parentWidget()
                    if _top is not None and _top.isVisible():
                        _pg = _top.frameGeometry()
                        cx = _pg.center().x() - self.width() // 2
                        cy = _pg.center().y() - self.height() // 2
                    else:
                        if avail_geo is None:
                            avail_geo = QApplication.primaryScreen().availableGeometry()
                        cx = avail_geo.center().x() - self.width() // 2
                        cy = avail_geo.center().y() - self.height() // 2
                    # 钳制到屏幕可用区域内, 避免标题栏被遮挡
                    if avail_geo is None:
                        avail_geo = QApplication.primaryScreen().availableGeometry()
                    cx = max(avail_geo.left(), min(cx, avail_geo.right() - self.width()))
                    cy = max(avail_geo.top(),  min(cy, avail_geo.bottom() - self.height()))
                    self.move(cx, cy)
                except Exception as _e2:
                    try: print(f"[WARN] AutoQueueTemplateEditor 居中失败: {_e2}")
                    except Exception: pass
            except Exception as _e:
                try: print(f"[WARN] AutoQueueTemplateEditor 自适应高度失败: {_e}")
                except Exception: pass
        QTimer.singleShot(0, _fit_to_content)

    def _open_variant_tpl_dialog(self):
        """模板编辑器的变体参数弹窗 — 三态逻辑 + 枚举字段，完全对齐主界面字段"""
        # ★ 授权时长检查：半年以下套餐禁用变体功能
        try:
            _main = self.parent()
            while _main is not None and not hasattr(_main, '_original_days'):
                _main = _main.parent() if hasattr(_main, 'parent') else None
            _orig_days = getattr(_main, '_original_days', 9999) if _main else 9999
            if _orig_days < 180:
                QMessageBox.information(self, "功能升级提示",
                    f"🔒 此功能需要「半年版」或以上套餐才能使用。\n\n"
                    f"您当前的授权时长为 {_orig_days} 天，需要 180 天及以上。\n\n"
                    f"请升级套餐后重新登录即可解锁。")
                return
        except Exception:
            pass
        dlg = QDialog(self)
        dlg.setWindowTitle("🎨 变体增强（模板三态）")
        dlg.setMinimumWidth(700)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        vg = QGroupBox("🎨 变体增强（三态：跟随 / 强制启用 / 强制禁用）")
        vg.setStyleSheet("""
            QGroupBox {
                padding-top: 18px;
                margin-top: 8px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 10px;
                padding: 0 4px;
            }
        """)
        vg_l = QVBoxLayout(vg)
        vg_l.setSpacing(4)
        vg_l.setContentsMargins(8, 6, 8, 6)
        _tip = QLabel("💡 三态: 🟠跟随主界面 / 🔵强制启用 / ⬜强制禁用；数值空=不覆盖；下拉"
                      "「跟随」=不覆盖")
        _tip.setStyleSheet("color: gray; font-size: 10px;")
        _tip.setWordWrap(True)
        vg_l.addWidget(_tip)

        # 本次弹窗的 widget 集合
        cbs = {}           # tri-state 复选框
        vals = {}          # 数值输入框
        combos = {}        # 下拉（枚举）
        preset_lbl = [None]    # 预设摘要 label（用 list 才能在闭包里修改）
        local_preset_list = list(self._variant_tpl_data.get("variant_preset_list", []) or [])

        # 工具：追加 tri-state 复选框
        def _add_cb(row, key, label, width=100):
            cb = QCheckBox(label); cb.setTristate(True); cb.setFixedWidth(width)
            cb.setCheckState(self._str_to_state(self._variant_tpl_data.get(key, "partial")))
            row.addWidget(cb); cbs[key] = cb
            return cb
        # 工具：追加数值对
        def _add_val(row, key, placeholder, vtype, label=None):
            if label: row.addWidget(QLabel(label))
            ve = QLineEdit(str(self._variant_tpl_data.get(key, "")))
            ve.setPlaceholderText(placeholder); ve.setFixedWidth(52)
            if vtype == 'f':
                ve.setValidator(QDoubleValidator(-999.0, 999.0, 2, ve))
                ve.setToolTip(f"留空=跟随主界面；有值=覆盖主界面的 {key}（浮点数）")
            elif vtype == 'f3':
                ve.setValidator(QDoubleValidator(-999.0, 999.0, 3, ve))
                ve.setToolTip(f"留空=跟随主界面；有值=覆盖主界面的 {key}（浮点数，3位小数）")
            elif vtype == 'i':
                ve.setValidator(QIntValidator(-9999, 9999, ve))
                ve.setToolTip(f"留空=跟随主界面；有值=覆盖主界面的 {key}（整数）")
            row.addWidget(ve); vals[key] = ve
            return ve

        # ── 总开关行 ──
        r0 = QHBoxLayout(); r0.setSpacing(4)
        _add_cb(r0, "variant_enabled", "✨ 启用变体")
        r0.addStretch()
        vg_l.addLayout(r0)

        # ── 色彩调节（2 行）──
        r_eq1 = QHBoxLayout(); r_eq1.setSpacing(4)
        _add_cb(r_eq1, "variant_eq_enabled", "色彩")
        _add_val(r_eq1, "variant_eq_bright_min", "-0.05", "f3", "亮度小")
        _add_val(r_eq1, "variant_eq_bright_max", "0.05", "f3", "大")
        _add_val(r_eq1, "variant_eq_cont_min", "0.92", "f", "对比小")
        _add_val(r_eq1, "variant_eq_cont_max", "1.08", "f", "大")
        _add_val(r_eq1, "variant_eq_sat_min", "0.88", "f", "饱和小")
        _add_val(r_eq1, "variant_eq_sat_max", "1.15", "f", "大")
        r_eq1.addStretch()
        vg_l.addLayout(r_eq1)

        r_eq2 = QHBoxLayout(); r_eq2.setSpacing(4)
        r_eq2.addSpacing(104)  # 对齐勾选框
        _add_val(r_eq2, "variant_eq_gamma_min", "0.95", "f", "γ小")
        _add_val(r_eq2, "variant_eq_gamma_max", "1.05", "f", "大")
        _add_val(r_eq2, "variant_eq_opa_min", "0.70", "f", "透明小")
        _add_val(r_eq2, "variant_eq_opa_max", "1.00", "f", "大")
        r_eq2.addStretch()
        vg_l.addLayout(r_eq2)

        # ── 色调偏移 ──
        r_hue = QHBoxLayout(); r_hue.setSpacing(4)
        _add_cb(r_hue, "variant_hue_enabled", "色调")
        _add_val(r_hue, "variant_hue_min", "-20", "f", "角度°小")
        _add_val(r_hue, "variant_hue_max", "20", "f", "大")
        _add_val(r_hue, "variant_hue_opa_min", "0.70", "f", "透明小")
        _add_val(r_hue, "variant_hue_opa_max", "1.00", "f", "大")
        r_hue.addStretch()
        vg_l.addLayout(r_hue)

        # ── 翻转（加下拉方向 + 概率开关）──
        r_flip = QHBoxLayout(); r_flip.setSpacing(4)
        _add_cb(r_flip, "variant_flip_enabled", "翻转")
        r_flip.addWidget(QLabel("方向"))
        flip_combo = QComboBox()
        flip_combo.addItems(["(跟随)", "水平(hflip)", "垂直(vflip)", "随机"])
        flip_combo.setFixedWidth(100)
        # 初始化下拉值: 空串/缺失→跟随, 其他→具体模式
        _flip_cur = self._variant_tpl_data.get("variant_flip_mode", "")
        flip_combo.setCurrentIndex({"":0, "hflip":1, "vflip":2, "random":3}.get(_flip_cur, 0))
        combos["variant_flip_mode"] = flip_combo
        r_flip.addWidget(flip_combo)
        _add_cb(r_flip, "variant_flip_random_chance", "50%概率", width=84)
        r_flip.addStretch()
        vg_l.addLayout(r_flip)

        # ── 颗粒 ──
        r_noise = QHBoxLayout(); r_noise.setSpacing(4)
        _add_cb(r_noise, "variant_noise_enabled", "颗粒")
        _add_val(r_noise, "variant_noise_min", "3", "i", "强度小")
        _add_val(r_noise, "variant_noise_max", "10", "i", "大")
        _add_val(r_noise, "variant_noise_opa_min", "0.70", "f", "透明小")
        _add_val(r_noise, "variant_noise_opa_max", "1.00", "f", "大")
        r_noise.addStretch()
        vg_l.addLayout(r_noise)

        # ── 色彩预设（加"选预设"按钮 + 摘要）──
        r_preset = QHBoxLayout(); r_preset.setSpacing(4)
        _add_cb(r_preset, "variant_preset_enabled", "预设")
        preset_btn = QPushButton("选预设…"); preset_btn.setFixedHeight(22); preset_btn.setFixedWidth(80)
        r_preset.addWidget(preset_btn)
        _lbl = QLabel("（未选）"); _lbl.setStyleSheet("color: gray; font-size: 10px;")
        preset_lbl[0] = _lbl
        r_preset.addWidget(_lbl, 1)
        _add_val(r_preset, "variant_preset_opa_min", "0.60", "f", "透明小")
        _add_val(r_preset, "variant_preset_opa_max", "1.00", "f", "大")
        vg_l.addLayout(r_preset)

        def _refresh_preset_lbl():
            if local_preset_list:
                txt = "、".join(local_preset_list[:3])
                if len(local_preset_list) > 3: txt += f"…({len(local_preset_list)}项)"
                preset_lbl[0].setText(f"✓ {txt}")
                preset_lbl[0].setStyleSheet("color: #4caf50; font-size: 10px;")
            else:
                preset_lbl[0].setText("（未选）")
                preset_lbl[0].setStyleSheet("color: gray; font-size: 10px;")
        _refresh_preset_lbl()

        def _pick_presets():
            try:
                from video_variant_tools import COLOR_PRESETS
            except Exception as e:
                QMessageBox.warning(dlg, "提示", f"变体工具未加载：{e}")
                return
            pdlg = QDialog(dlg); pdlg.setWindowTitle("选择色彩预设（多选）"); pdlg.setMinimumWidth(320)
            play = QVBoxLayout(pdlg)
            play.addWidget(QLabel("勾选参与变体的预设（空=跟随主界面）："))
            pcbs = {}
            cur = set(local_preset_list)
            for name in [k for k in COLOR_PRESETS.keys() if k != "无"]:
                pcb = QCheckBox(name); pcb.setChecked(name in cur)
                play.addWidget(pcb); pcbs[name] = pcb
            pbr = QHBoxLayout()
            pok = QPushButton("确定"); pcancel = QPushButton("取消")
            pbr.addStretch(); pbr.addWidget(pok); pbr.addWidget(pcancel)
            play.addLayout(pbr)
            def _pok():
                local_preset_list[:] = [n for n, c in pcbs.items() if c.isChecked()]
                _refresh_preset_lbl()
                pdlg.accept()
            pok.clicked.connect(_pok); pcancel.clicked.connect(pdlg.reject)
            pdlg.exec()
        preset_btn.clicked.connect(_pick_presets)

        # ── Ken Burns（加方向下拉）──
        r_kb = QHBoxLayout(); r_kb.setSpacing(4)
        _add_cb(r_kb, "variant_kenburns_enabled", "KenBurns")
        _add_val(r_kb, "variant_kenburns_scale_min", "1.02", "f", "缩放小")
        _add_val(r_kb, "variant_kenburns_scale_max", "1.08", "f", "大")
        r_kb.addWidget(QLabel("方向"))
        kb_combo = QComboBox()
        kb_combo.addItems(["(跟随)", "推进(in)", "拉远(out)", "随机"])
        kb_combo.setFixedWidth(100)
        _kb_cur = self._variant_tpl_data.get("variant_kenburns_dir", "")
        kb_combo.setCurrentIndex({"":0, "in":1, "out":2, "random":3}.get(_kb_cur, 0))
        combos["variant_kenburns_dir"] = kb_combo
        r_kb.addWidget(kb_combo)
        r_kb.addStretch()
        vg_l.addLayout(r_kb)

        # ── 首尾裁切 ──
        r_trim = QHBoxLayout(); r_trim.setSpacing(4)
        _add_cb(r_trim, "variant_trim_enabled", "裁切")
        _add_val(r_trim, "variant_trim_head_min", "0.0", "f", "头小")
        _add_val(r_trim, "variant_trim_head_max", "1.5", "f", "大")
        _add_val(r_trim, "variant_trim_tail_min", "0.0", "f", "尾小")
        _add_val(r_trim, "variant_trim_tail_max", "1.5", "f", "大")
        r_trim.addStretch()
        vg_l.addLayout(r_trim)

        # ── 随机裁剪 ──
        r_crop = QHBoxLayout(); r_crop.setSpacing(4)
        _cb_rc = _add_cb(r_crop, "variant_randcrop_enabled", "随机裁")
        _cb_rc.setToolTip("⚠️ 与 Ken Burns 互斥：Ken Burns 启用时本项自动跳过\n三态：全勾=启用，去勾=禁用，中间=跟随主界面")
        _add_val(r_crop, "variant_randcrop_min", "0.94", "f", "保留小")
        _add_val(r_crop, "variant_randcrop_max", "0.99", "f", "大")
        r_crop.addStretch()
        vg_l.addLayout(r_crop)

        # ── 音量 + 音高 ──
        r_aud = QHBoxLayout(); r_aud.setSpacing(4)
        _add_cb(r_aud, "variant_volume_enabled", "音量dB")
        _add_val(r_aud, "variant_vol_min", "-2.0", "f", "小")
        _add_val(r_aud, "variant_vol_max", "2.0", "f", "大")
        r_aud.addSpacing(10)
        _add_cb(r_aud, "variant_pitch_enabled", "音高", width=80)
        _add_val(r_aud, "variant_pitch_min", "-1.5", "f", "小")
        _add_val(r_aud, "variant_pitch_max", "1.5", "f", "大")
        r_aud.addStretch()
        vg_l.addLayout(r_aud)

        # ── 编码策略行：NVENC + 透明度 blend 时的分支行为（三态下拉）──
        r_enc = QHBoxLayout(); r_enc.setSpacing(4)
        _enc_lbl = QLabel("NVENC+透明度时:")
        _enc_lbl.setToolTip("主任务用 NVENC 且变体有透明度 blend 时的编码器选择")
        _enc_lbl.setStyleSheet("color: gray;")
        r_enc.addWidget(_enc_lbl)
        enc_combo = QComboBox()
        enc_combo.addItems(["(跟随)", "自动降级 libx264", "强制 NVENC"])
        enc_combo.setFixedWidth(150)
        _enc_cur = self._variant_tpl_data.get("variant_nvenc_with_blend_mode", "")
        enc_combo.setCurrentIndex({"":0, "auto":1, "force":2}.get(_enc_cur, 0))
        combos["variant_nvenc_with_blend_mode"] = enc_combo
        r_enc.addWidget(enc_combo)
        r_enc.addStretch()
        vg_l.addLayout(r_enc)

        vg_l.addStretch(1)
        root.addWidget(vg)

        # ── 底部按钮行：读取参数 / 导出 / 导入 / 取消 / 应用 ──
        btn_row = QHBoxLayout()
        _load_btn = QPushButton("📥 读取主界面参数")
        _load_btn.setToolTip("从主界面变体配置读取所有值；bool=True→强制启用，=False→强制禁用")
        _load_btn.setFixedHeight(26)
        btn_row.addWidget(_load_btn)
        _export_btn = QPushButton("📤 导出")
        _export_btn.setToolTip("导出当前模板变体参数到 .variant.json 文件\n"
                               "注意：三态信息会降级为普通开关（跟随/启用/禁用 → 启用/禁用）")
        _export_btn.setFixedHeight(26)
        btn_row.addWidget(_export_btn)
        _import_btn = QPushButton("📥 导入")
        _import_btn.setToolTip("从 .variant.json 文件导入变体参数（覆盖当前配置）\n"
                               "导入后所有字段强制启用/禁用；想恢复「跟随主界面」可手动调整")
        _import_btn.setFixedHeight(26)
        btn_row.addWidget(_import_btn)
        btn_row.addStretch()
        cancel_btn = QPushButton("取消"); cancel_btn.clicked.connect(dlg.reject)
        ok_btn = QPushButton("✅ 应用"); ok_btn.setStyleSheet("font-weight: bold;")
        btn_row.addWidget(cancel_btn); btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

        # 导出: 把当前 widgets 值以"普通格式"(非三态)导出
        def _on_export_tpl():
            main = self.parent()
            while main is not None and not hasattr(main, '_variant_export_json'):
                main = main.parent() if hasattr(main, 'parent') else None
            if main is None:
                QMessageBox.warning(dlg, "提示", "无法定位主窗口")
                return
            # 构建 state: 三态→普通 bool（Checked=True，其他=False）
            # 数值字段: 有值则用，空则从 widgets validator default 填
            _flat = {}
            _enabled = cbs["variant_enabled"].checkState() == Qt.Checked
            # bool 字段（skey 不带 variant_ 前缀）
            _bool_map = [
                ("eq_enabled","variant_eq_enabled"), ("hue_enabled","variant_hue_enabled"),
                ("flip_enabled","variant_flip_enabled"),("noise_enabled","variant_noise_enabled"),
                ("preset_enabled","variant_preset_enabled"),("kenburns_enabled","variant_kenburns_enabled"),
                ("trim_enabled","variant_trim_enabled"),("randcrop_enabled","variant_randcrop_enabled"),
                ("volume_enabled","variant_volume_enabled"),("pitch_enabled","variant_pitch_enabled"),
                ("flip_random_chance","variant_flip_random_chance"),
            ]
            for sk, wk in _bool_map:
                cb = cbs.get(wk)
                _flat[sk] = (cb.checkState() == Qt.Checked) if cb is not None else False
            # 数值字段（skey 不带 variant_ 前缀，vals key 带）
            for wk, ve in vals.items():
                sk = wk[len("variant_"):] if wk.startswith("variant_") else wk
                _txt = ve.text().strip()
                if _txt:
                    try:
                        _v = float(_txt)
                        if "_min" in sk and "noise" in sk or sk == "noise_max":
                            _v = int(_v)
                        _flat[sk] = _v
                    except Exception: pass
            # 枚举
            _flip_idx = combos["variant_flip_mode"].currentIndex()
            _flat["flip_mode"] = ["hflip","hflip","vflip","random"][_flip_idx] if _flip_idx > 0 else "hflip"
            _kb_idx = combos["variant_kenburns_dir"].currentIndex()
            _flat["kenburns_dir"] = ["random","in","out","random"][_kb_idx] if _kb_idx > 0 else "random"
            if "variant_nvenc_with_blend_mode" in combos:
                _enc_idx = combos["variant_nvenc_with_blend_mode"].currentIndex()
                _flat["nvenc_with_blend_mode"] = ["auto","auto","force"][_enc_idx] if _enc_idx > 0 else "auto"
            main._variant_export_json(_flat, local_preset_list, _enabled, "variant_template")
        _export_btn.clicked.connect(_on_export_tpl)

        # 导入: 从 json 填入 widgets（三态 bool 一律变 Checked/Unchecked）
        def _on_import_tpl():
            main = self.parent()
            while main is not None and not hasattr(main, '_variant_import_json'):
                main = main.parent() if hasattr(main, 'parent') else None
            if main is None:
                QMessageBox.warning(dlg, "提示", "无法定位主窗口")
                return
            res = main._variant_import_json()
            if res is None: return
            en, st, pl = res
            # 总开关
            cbs["variant_enabled"].setCheckState(Qt.Checked if en else Qt.Unchecked)
            # bool 字段
            _bool_map = [
                ("eq_enabled","variant_eq_enabled"), ("hue_enabled","variant_hue_enabled"),
                ("flip_enabled","variant_flip_enabled"),("noise_enabled","variant_noise_enabled"),
                ("preset_enabled","variant_preset_enabled"),("kenburns_enabled","variant_kenburns_enabled"),
                ("trim_enabled","variant_trim_enabled"),("randcrop_enabled","variant_randcrop_enabled"),
                ("volume_enabled","variant_volume_enabled"),("pitch_enabled","variant_pitch_enabled"),
                ("flip_random_chance","variant_flip_random_chance"),
            ]
            for sk, wk in _bool_map:
                cb = cbs.get(wk)
                if cb is not None:
                    cb.setCheckState(Qt.Checked if bool(st.get(sk, False)) else Qt.Unchecked)
            # 数值
            for wk, ve in vals.items():
                sk = wk[len("variant_"):] if wk.startswith("variant_") else wk
                if sk in st:
                    v = st[sk]
                    if isinstance(v, float):
                        if 'bright' in sk: fmt = "%.3f"
                        elif any(x in sk for x in ['hue_min','hue_max','vol_','pitch_']): fmt = "%.1f"
                        else: fmt = "%.2f"
                        ve.setText(fmt % v)
                    elif isinstance(v, int):
                        ve.setText(str(v))
                    else:
                        ve.setText(str(v) if v is not None else "")
            # 枚举
            _flip_m = st.get("flip_mode", "hflip")
            combos["variant_flip_mode"].setCurrentIndex({"hflip":1,"vflip":2,"random":3}.get(_flip_m, 1))
            _kb_m = st.get("kenburns_dir", "random")
            combos["variant_kenburns_dir"].setCurrentIndex({"in":1,"out":2,"random":3}.get(_kb_m, 3))
            if "variant_nvenc_with_blend_mode" in combos:
                _enc_m = st.get("nvenc_with_blend_mode", "auto")
                combos["variant_nvenc_with_blend_mode"].setCurrentIndex({"auto":1,"force":2}.get(_enc_m, 1))
            # 预设列表
            local_preset_list[:] = list(pl)
            _refresh_preset_lbl()
        _import_btn.clicked.connect(_on_import_tpl)

        # 读取主界面参数
        def _load_from_main():
            main = self.parent()
            while main is not None and not hasattr(main, '_variant_saved_state'):
                main = main.parent() if hasattr(main, 'parent') else None
            if main is None:
                QMessageBox.warning(dlg, "提示", "无法定位主窗口")
                return
            saved = getattr(main, '_variant_saved_state', {}) or {}
            enabled_main = bool(getattr(main, '_variant_enabled_saved', False))
            preset_list_main = list(getattr(main, '_variant_preset_list', []) or [])
            # ★ saved_state 的 key 不带 variant_ 前缀；模板 widgets 的 key 带前缀
            #   需要转换: "variant_eq_enabled" → saved["eq_enabled"]
            def _saved(key_with_prefix, default=None):
                _k = key_with_prefix[len("variant_"):] if key_with_prefix.startswith("variant_") else key_with_prefix
                return saved.get(_k, default)
            # 总开关
            cbs["variant_enabled"].setCheckState(Qt.Checked if enabled_main else Qt.Unchecked)
            # 所有 bool 字段 → 强制启用/禁用
            _bool_keys = [
                "variant_eq_enabled","variant_hue_enabled","variant_flip_enabled",
                "variant_noise_enabled","variant_preset_enabled","variant_kenburns_enabled",
                "variant_trim_enabled","variant_randcrop_enabled",
                "variant_volume_enabled","variant_pitch_enabled","variant_flip_random_chance",
            ]
            for k in _bool_keys:
                if k in cbs:
                    cbs[k].setCheckState(Qt.Checked if bool(_saved(k, False)) else Qt.Unchecked)
            # 数值字段 → 填进输入框
            for vk, ve in vals.items():
                v = _saved(vk, None)
                if v is not None:
                    if isinstance(v, float):
                        if 'bright' in vk: fmt = "%.3f"
                        elif any(x in vk for x in ['hue_min','hue_max','vol_','pitch_']): fmt = "%.1f"
                        else: fmt = "%.2f"
                        ve.setText(fmt % v)
                    elif isinstance(v, int):
                        ve.setText(str(v))
                    else:
                        ve.setText(str(v) if v is not None else "")
            # 下拉枚举
            _flip_m = _saved("variant_flip_mode", "hflip")
            combos["variant_flip_mode"].setCurrentIndex({"hflip":1,"vflip":2,"random":3}.get(_flip_m, 1))
            _kb_m = _saved("variant_kenburns_dir", "random")
            combos["variant_kenburns_dir"].setCurrentIndex({"in":1,"out":2,"random":3}.get(_kb_m, 3))
            # 编码策略下拉
            if "variant_nvenc_with_blend_mode" in combos:
                _enc_m = _saved("variant_nvenc_with_blend_mode", "auto")
                combos["variant_nvenc_with_blend_mode"].setCurrentIndex({"auto":1,"force":2}.get(_enc_m, 1))
            # 预设列表
            local_preset_list[:] = list(preset_list_main)
            _refresh_preset_lbl()
        _load_btn.clicked.connect(_load_from_main)

        def _apply():
            # 复选框（三态）
            for k, cb in cbs.items():
                self._variant_tpl_data[k] = self._state_to_str(cb.checkState())
            # 数值
            for vk, ve in vals.items():
                txt = ve.text().strip()
                if txt:
                    _validator = ve.validator()
                    try:
                        if isinstance(_validator, QIntValidator):
                            _v = int(txt)
                            _v = max(_validator.bottom(), min(_validator.top(), _v))
                            txt = str(_v)
                        elif isinstance(_validator, QDoubleValidator):
                            _v = float(txt)
                            _v = max(_validator.bottom(), min(_validator.top(), _v))
                            _dec = _validator.decimals()
                            txt = f"{_v:.{_dec}f}"
                    except Exception:
                        pass
                self._variant_tpl_data[vk] = txt
            # 下拉枚举：选"(跟随)"时存空串
            for ck, combo in combos.items():
                idx = combo.currentIndex()
                if ck == "variant_flip_mode":
                    self._variant_tpl_data[ck] = ["", "hflip", "vflip", "random"][idx]
                elif ck == "variant_kenburns_dir":
                    self._variant_tpl_data[ck] = ["", "in", "out", "random"][idx]
                elif ck == "variant_nvenc_with_blend_mode":
                    self._variant_tpl_data[ck] = ["", "auto", "force"][idx]
            # 预设列表（空=跟随主界面；非空=覆盖）
            self._variant_tpl_data["variant_preset_list"] = list(local_preset_list)
            dlg.accept()
        ok_btn.clicked.connect(_apply)
        dlg.exec()

    def _str_to_state(self, s):
        if s == "checked": return Qt.Checked
        if s == "unchecked": return Qt.Unchecked
        return Qt.PartiallyChecked

    def _state_to_str(self, state):
        if state == Qt.Checked: return "checked"
        if state == Qt.Unchecked: return "unchecked"
        return "partial"

    # ★ 新增: 模板编辑器内的路径选择/打开 (自包含, 不依赖主窗口)
    def _tpl_sel_folder(self, entry_widget):
        """弹出文件夹选择对话框, 选中后填入路径框"""
        try:
            p = QFileDialog.getExistingDirectory(self, "选择文件夹", entry_widget.text().strip() or "")
            if p:
                entry_widget.setText(p)
                # 触发一次计数更新 (如果有 count_label)
                if hasattr(entry_widget, '_trigger_update'):
                    try: entry_widget._trigger_update()
                    except Exception: pass
        except Exception as _e:
            try: print(f"[WARN] _tpl_sel_folder 失败: {_e}")
            except Exception: pass

    def _tpl_open_folder(self, entry_widget):
        """在系统文件管理器中打开路径框指向的目录"""
        path = entry_widget.text().strip()
        if not path or not os.path.isdir(path):
            QMessageBox.warning(self, "提示", f"路径无效或文件夹不存在:\n{path or '(空)'}")
            return
        try:
            if sys.platform == 'win32':
                os.startfile(path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', path])
            else:
                subprocess.Popen(['xdg-open', path])
        except Exception as e:
            QMessageBox.critical(self, "错误", f"打开文件夹失败: {e}")

    def _on_save(self):
        # ★ A4 修复: enabled 字段从原模板数据读, 不硬编码 True
        # 否则用户在列表里取消勾选后编辑再保存, 会被强制改回启用
        _orig_enabled = True
        _orig_data = getattr(self, "_orig_template_data", None)
        if isinstance(_orig_data, dict):
            _orig_enabled = bool(_orig_data.get("enabled", True))
        self.result = {"name": self._name_edit.text().strip() or "未命名",
                        "enabled": _orig_enabled,
                        "append_tpl_name": self._append_name_cb.isChecked()}
        # ★ 保存片段启用状态
        for i, cb in self._seg_cbs.items():
            if self._mode == "private" and i == self._seg_idx:
                self.result[f"seg{i}_enabled"] = "checked"  # 私有副本归属片段恒为强制启用
            else:
                self.result[f"seg{i}_enabled"] = self._state_to_str(cb.checkState())
        # ★ 保留 id / source_id 字段(如果模板原本有)
        _orig = getattr(self, "_orig_template_data", None) or {}
        if _orig.get("id"): self.result["id"] = _orig["id"]
        if _orig.get("source_id"): self.result["source_id"] = _orig["source_id"]
        for k, cb in self._res_cbs.items():
            self.result[k] = self._state_to_str(cb.checkState())
        for k, cb in self._param_cbs.items():
            self.result[k] = self._state_to_str(cb.checkState())
        for k, ve in {**self._res_vals, **self._param_vals}.items():
            txt = ve.text().strip()
            # ★ 钳制: 非空时按字段元数据 validator 的范围裁剪
            #   保留空字符串语义 ("空=不覆盖,跟随主界面")
            if txt:
                _meta = _FIELD_META.get(k) if "_FIELD_META" in dir(self) else None
                # _FIELD_META 是 __init__ 的局部, 这里访问不到. 用 validator 实例反查范围:
                _validator = ve.validator()
                try:
                    if isinstance(_validator, QIntValidator):
                        _v = int(txt)
                        _v = max(_validator.bottom(), min(_validator.top(), _v))
                        txt = str(_v)
                    elif isinstance(_validator, QDoubleValidator):
                        _v = float(txt)
                        _v = max(_validator.bottom(), min(_validator.top(), _v))
                        # 保留小数精度
                        _dec = _validator.decimals()
                        txt = f"{_v:.{_dec}f}"
                except Exception:
                    pass  # 解析失败保留原文本
            self.result[k] = txt  # 空字符串=不覆盖
        # ★ 新增: 保存 8 个路径字段 (留空=跟随主界面, 有值=覆盖)
        for pk, pe in getattr(self, "_res_paths", {}).items():
            self.result[pk] = pe.text().strip()
        # 🎨 保存变体增强字段（来自弹窗写入的 self._variant_tpl_data）
        for k, v in getattr(self, '_variant_tpl_data', {}).items():
            self.result[k] = v
        self.accept()


class NamingRegexDialog(QDialog):
    """正则识别命名弹窗（重构版）
    ★ 固定字段 + 可增减 + 多套规则 + 预览 + 自动队列模板
    """
    def __init__(self, path, current_rules, module_names, parent=None,
                 all_rule_sets=None, auto_queue_templates=None,
                 auto_queue_enabled=False, auto_naming_enabled=False,
                 seg_idx=0, shared_templates=None, private_templates=None,
                 enabled_rule_ids=None):
        super().__init__(parent)
        self.setWindowTitle("🔤 正则识别命名 & 自动队列")
        self.setMinimumWidth(850)
        self.setMinimumHeight(560)
        try:
            if parent: self.setWindowIcon(parent.windowIcon())
        except Exception: pass

        self.path = path
        self.module_names = module_names
        self._seg_idx = seg_idx  # ★ 当前片段索引（传给 AutoQueueTemplateEditor）
        self.result_rules = None
        self._rule_sets = list(all_rule_sets) if all_rule_sets else []
        # ★ per-seg 启用集合：本片段勾选了哪些规则 ID
        #   不传入时回退到规则的旧 enabled 字段（老配置）
        if enabled_rule_ids is not None:
            try:
                self._enabled_rule_ids = set(enabled_rule_ids)
            except Exception:
                self._enabled_rule_ids = set()
        else:
            # 首次使用：从旧 enabled 字段继承
            self._enabled_rule_ids = set()
            for _rs in self._rule_sets:
                if _rs.get("enabled") and _rs.get("rule_id"):
                    self._enabled_rule_ids.add(_rs["rule_id"])
        # ★ 双层结构: 共享模板库 + 当前片段的私有池
        import copy as _copy
        self._shared_templates = _copy.deepcopy(shared_templates) if shared_templates else []
        self._private_templates = _copy.deepcopy(private_templates) if private_templates else []
        self._auto_queue_enabled = auto_queue_enabled
        self._auto_naming_enabled = auto_naming_enabled
        self.result_rule_sets = None
        self.result_shared_templates = None
        self.result_private_templates = None
        self.result_auto_queue_enabled = None
        self.result_auto_naming_enabled = None
        self.result_enabled_rule_ids = None  # ★ per-seg 启用集合回传

        from PySide6.QtWidgets import QTabWidget

        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.setContentsMargins(10, 10, 10, 10)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        # ==================== Tab 1: 命名规则 ====================
        tab1 = QWidget()
        t1 = QVBoxLayout(tab1)
        t1.setSpacing(5)

        self._auto_naming_cb = QCheckBox("✅ 启用自动命名（路径变化时自动填入命名模块）")
        self._auto_naming_cb.setChecked(self._auto_naming_enabled)
        self._auto_naming_cb.setToolTip("需要片段右侧的总开关也勾选才生效")
        t1.addWidget(self._auto_naming_cb)

        sep_row = QHBoxLayout()
        sep_row.addWidget(QLabel("分隔符:"))
        self._sep_edit = QLineEdit(r"[-_~\s·|/]")
        self._sep_edit.setFixedWidth(130)
        sep_row.addWidget(self._sep_edit)
        sep_row.addWidget(QLabel(" 来源:"))
        from PySide6.QtWidgets import QButtonGroup, QRadioButton
        self._src_folder = QRadioButton("文件夹名")
        self._src_file = QRadioButton("文件名")
        self._src_folder.setChecked(True)
        self._src_grp = QButtonGroup(self)
        self._src_grp.addButton(self._src_folder, 0)
        self._src_grp.addButton(self._src_file, 1)
        sep_row.addWidget(self._src_folder)
        sep_row.addWidget(self._src_file)
        btn_preview = QPushButton("🔄 预览")
        btn_preview.setFixedWidth(60)
        btn_preview.clicked.connect(self._refresh_preview)
        sep_row.addWidget(btn_preview)
        sep_row.addStretch()
        t1.addLayout(sep_row)

        self._preview_lbl = QLabel("（配置字段映射后点击预览查看效果）")
        self._preview_lbl.setWordWrap(True)
        self._preview_lbl.setStyleSheet("font-size: 11px; padding: 2px;")
        t1.addWidget(self._preview_lbl)

        # 固定字段区 + 增减按钮
        field_row = QHBoxLayout()
        field_scroll = QScrollArea(); field_scroll.setWidgetResizable(True); field_scroll.setFixedHeight(105)
        self._field_widget = QWidget()
        self._field_layout = QHBoxLayout(self._field_widget)
        self._field_layout.setSpacing(4)
        self._field_layout.setContentsMargins(2, 2, 2, 2)
        field_scroll.setWidget(self._field_widget)
        field_row.addWidget(field_scroll, 1)
        btn_col = QVBoxLayout()
        btn_add = QPushButton("+"); btn_add.setFixedSize(24, 24)
        btn_add.clicked.connect(lambda: self._change_field_count(1))
        btn_del = QPushButton("-"); btn_del.setFixedSize(24, 24)
        btn_del.clicked.connect(lambda: self._change_field_count(-1))
        btn_col.addWidget(btn_add); btn_col.addWidget(btn_del); btn_col.addStretch()
        field_row.addLayout(btn_col)
        t1.addLayout(field_row)
        self._field_combos = []
        self._field_count = 4

        # 多套规则列表（QTreeWidget 三列：名称 / 字段映射 / 提取源）
        t1.addWidget(QLabel("📋 已保存规则（勾选生效，可多选）："))
        self._rules_list = QTreeWidget()
        self._rules_list.setHeaderLabels(["规则名称", "字段映射", "提取源 / 分隔符"])
        self._rules_list.setColumnCount(3)
        self._rules_list.setRootIsDecorated(False)
        self._rules_list.setAlternatingRowColors(True)
        self._rules_list.setSelectionMode(QTreeWidget.SingleSelection)
        # 浅色 / 深色模式 hover 文字颜色修复（★ 使用统一检测函数，解决「跟随系统」模式盲区）
        self._rules_list.setStyleSheet(_get_treewidget_hover_css())
        _rh = self._rules_list.header()
        _rh.setStretchLastSection(True)
        _rh.resizeSection(0, 140)
        _rh.resizeSection(1, 280)
        self._rules_list.itemDoubleClicked.connect(lambda: self._edit_rule())
        t1.addWidget(self._rules_list, 1)  # stretch=1 填满剩余空间
        self._editing_rule_idx = -1  # ★ -1=新增模式, >=0=编辑模式(索引)
        rb = QHBoxLayout()
        self._save_rule_btn = QPushButton("➕ 保存当前"); self._save_rule_btn.clicked.connect(self._add_rule)
        b2 = QPushButton("✏️ 编辑"); b2.clicked.connect(self._edit_rule)
        b3 = QPushButton("🗑 删除"); b3.clicked.connect(self._del_rule)
        rb.addWidget(self._save_rule_btn); rb.addWidget(b2); rb.addWidget(b3); rb.addStretch()
        t1.addLayout(rb)
        tabs.addTab(tab1, "📝 命名规则")

        # ==================== Tab 2: 自动队列模板 (双层架构) ====================
        from PySide6.QtWidgets import QFrame
        tab2 = QWidget()
        t2 = QVBoxLayout(tab2)
        t2.setSpacing(5)
        self._auto_queue_cb = QCheckBox("✅ 启用拖入文件夹自动创建队列")
        self._auto_queue_cb.setChecked(self._auto_queue_enabled)
        self._auto_queue_cb.setToolTip("需要片段右侧的总开关也勾选才生效")
        t2.addWidget(self._auto_queue_cb)
        # ----- 上半: 共享模板库 -----
        t2.addWidget(QLabel("📚 <b>共享模板库</b>（全局原料库，不直接参与运行）"))
        self._shared_list = QTreeWidget()
        self._shared_list.setHeaderLabels(["模板名称", "已启用参数", "已关闭参数"])
        self._shared_list.setColumnCount(3)
        self._shared_list.setRootIsDecorated(False)
        self._shared_list.setAlternatingRowColors(True)
        self._shared_list.setSelectionMode(QTreeWidget.SingleSelection)
        self._shared_list.setStyleSheet(_get_treewidget_hover_css())
        _sh = self._shared_list.header()
        _sh.setStretchLastSection(True); _sh.resizeSection(0, 140); _sh.resizeSection(1, 240)
        self._shared_list.itemDoubleClicked.connect(lambda: self._edit_shared())
        t2.addWidget(self._shared_list, 1)
        sb = QHBoxLayout()
        sb1 = QPushButton("➕ 新建共享"); sb1.clicked.connect(self._new_shared)
        sb2 = QPushButton("✏ 编辑共享"); sb2.clicked.connect(self._edit_shared)
        sb3 = QPushButton("🗑 删除共享"); sb3.clicked.connect(self._delete_shared)
        sb4 = QPushButton(f"⬇️ 加入到片段{seg_idx+1}"); sb4.clicked.connect(self._add_shared_to_seg)
        sb5 = QPushButton("🔄 同步参数到所有引用"); sb5.clicked.connect(self._sync_shared_to_refs)
        sb.addWidget(sb1); sb.addWidget(sb2); sb.addWidget(sb3); sb.addWidget(sb4); sb.addWidget(sb5); sb.addStretch()
        t2.addLayout(sb)
        # 分隔线
        _line = QFrame(); _line.setFrameShape(QFrame.HLine); _line.setFrameShadow(QFrame.Sunken)
        t2.addWidget(_line)
        # ----- 下半: 当前片段的私有模板 -----
        t2.addWidget(QLabel(f"🔧 <b>片段{seg_idx+1} 的私有模板</b>（勾选生效，参与拖入自动创建）"))
        self._tpl_list = QTreeWidget()
        self._tpl_list.setHeaderLabels(["模板名称", "已启用参数", "已关闭参数"])
        self._tpl_list.setColumnCount(3)
        self._tpl_list.setRootIsDecorated(False)
        self._tpl_list.setAlternatingRowColors(True)
        self._tpl_list.setSelectionMode(QTreeWidget.SingleSelection)
        self._tpl_list.setStyleSheet(_get_treewidget_hover_css())
        header = self._tpl_list.header()
        header.setStretchLastSection(True); header.resizeSection(0, 140); header.resizeSection(1, 240)
        self._tpl_list.itemDoubleClicked.connect(lambda: self._edit_template())
        t2.addWidget(self._tpl_list, 1)
        tb = QHBoxLayout()
        bt1 = QPushButton("➕ 新建私有"); bt1.clicked.connect(self._add_template)
        bt2 = QPushButton("✏️ 编辑私有"); bt2.clicked.connect(self._edit_template)
        bt3 = QPushButton("🗑 删除私有"); bt3.clicked.connect(self._del_template)
        tb.addWidget(bt1); tb.addWidget(bt2); tb.addWidget(bt3); tb.addStretch()
        t2.addLayout(tb)
        tabs.addTab(tab2, "📦 自动队列模板")

        # 底部按钮
        bb = QHBoxLayout(); bb.addStretch()
        ok = QPushButton("✅ 确认保存"); ok.setFixedWidth(100); ok.clicked.connect(self._on_ok)
        cc = QPushButton("取消"); cc.setFixedWidth(70); cc.clicked.connect(self.reject)
        bb.addWidget(cc); bb.addWidget(ok)
        root.addLayout(bb)

        # 初始化
        self._build_fields()
        self._populate_rules()
        self._populate_shared()
        self._populate_templates()
        # 恢复旧规则
        if current_rules and not self._rule_sets and current_rules.get("mappings"):
            self._rule_sets.append({
                "name": "默认规则", "enabled": True,
                "source": current_rules.get("source", ["folder"]),
                "sep": current_rules.get("sep", r"[-_~\s·|/]"),
                "mappings": current_rules.get("mappings", []),
                "field_count": len(current_rules.get("mappings", [])),
            })
            self._populate_rules()
        if self._rule_sets:
            rs = self._rule_sets[0]
            self._sep_edit.setText(rs.get("sep", r"[-_~\s·|/]"))
            src = rs.get("source", ["folder"])
            self._src_file.setChecked("file" in src)
            self._src_folder.setChecked("file" not in src)
            fc = rs.get("field_count", 4)
            if fc != self._field_count:
                self._field_count = fc
                self._build_fields()
            if rs.get("mappings"):
                for i, c in enumerate(self._field_combos):
                    if i < len(rs["mappings"]):
                        idx = c.findText(rs["mappings"][i])
                        if idx >= 0: c.setCurrentIndex(idx)
            # ★ 同步恢复"清除"勾选框
            _clears0 = rs.get("clears", [])
            for i, clr_cb in enumerate(getattr(self, '_field_clears', [])):
                if i < len(_clears0):
                    clr_cb.setChecked(bool(_clears0[i]))

    def showEvent(self, event):
        """★ 修复：对话框显示时重建所有 QComboBox 的 delegate，防止 hover 高亮丢失"""
        super().showEvent(event)
        _fix_combo_delegates(self)

    def _build_fields(self):
        while self._field_layout.count():
            item = self._field_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        self._field_combos.clear()
        # ★ 同步清除复选框列表（保持与 _field_combos 同索引）
        if not hasattr(self, '_field_clears'):
            self._field_clears = []
        self._field_clears.clear()
        options = ["不使用"] + self.module_names
        for i in range(self._field_count):
            col = QWidget()
            cl = QVBoxLayout(col); cl.setSpacing(2); cl.setContentsMargins(1,1,1,1)
            lbl = QLabel(f"字段{i+1}"); lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("font-size: 10px; font-weight: bold;")
            cb = QComboBox(); cb.addItems(options); cb.setFixedWidth(85)
            # ★ 清除勾选框：直接清空下拉框选中的目标模块
            clr_cb = QCheckBox("清除")
            clr_cb.setFixedWidth(85)
            clr_cb.setToolTip(
                "勾选后：直接清空主界面上「下拉框选中的那个模块」的已填入字符。\n"
                "• 下拉框选 模块N + 勾清除 → 清空主界面模块 N\n"
                "• 若同时路径有对应字段，字段值会写入（写入优先于清除）\n"
                "• 下拉框选「不使用」+ 勾清除 → 无目标，清除无效")
            cl.addWidget(lbl); cl.addWidget(cb); cl.addWidget(clr_cb)
            self._field_layout.addWidget(col)
            self._field_combos.append(cb)
            self._field_clears.append(clr_cb)
        # 互斥（只作用于下拉框模块映射，"清除"勾选框独立不参与）
        def _mutex(text, changed):
            if text == "不使用": return
            for o in self._field_combos:
                if o is not changed and o.currentText() == text:
                    o.blockSignals(True); o.setCurrentIndex(0); o.blockSignals(False)
        for c in self._field_combos:
            c.currentTextChanged.connect(lambda t, cc=c: _mutex(t, cc))
        self._field_layout.addStretch()
        # ★ 修复：动态创建的 QComboBox 需要重建 delegate，防止 hover 高亮丢失
        _fix_combo_delegates(self._field_widget)

    def _change_field_count(self, delta):
        # ★ 保留现有字段的下拉选择和清除勾选状态，避免加减字段时全部重置
        _old_mappings = []
        _old_clears = []
        try:
            _old_mappings = [c.currentText() for c in self._field_combos]
            _old_clears = [cb.isChecked() for cb in getattr(self, '_field_clears', [])]
        except Exception:
            pass
        self._field_count = max(1, min(10, self._field_count + delta))
        self._build_fields()
        # 恢复可复用的前 N 个状态（delta>0 时多出来的新字段默认不使用/不清除；
        # delta<0 时被删掉的尾部字段状态自然丢失）
        for i, c in enumerate(self._field_combos):
            if i < len(_old_mappings):
                _idx = c.findText(_old_mappings[i])
                if _idx >= 0:
                    c.blockSignals(True)
                    c.setCurrentIndex(_idx)
                    c.blockSignals(False)
        for i, cb in enumerate(getattr(self, '_field_clears', [])):
            if i < len(_old_clears):
                cb.setChecked(bool(_old_clears[i]))

    def _refresh_preview(self):
        sep = self._sep_edit.text().strip() or r"[-_~\s]"
        path = self.path
        folder_name = file_name = ""
        if path and os.path.isdir(path):
            folder_name = os.path.basename(path.rstrip("/\\"))
            try:
                fs = sorted([f for f in os.listdir(path) if os.path.isfile(os.path.join(path,f)) and not f.startswith('.')])
                if fs: file_name = os.path.splitext(fs[0])[0]
            except Exception: pass
        src = folder_name if self._src_folder.isChecked() else (file_name or folder_name)
        if not src:
            self._preview_lbl.setText("⚠️ 无有效路径，可直接配置固定字段映射")
            return
        try: fields = [s.strip() for s in re.split(sep, src) if s.strip()]
        except Exception: fields = [src]
        if len(fields) != self._field_count:
            # ★ 保留现有状态再重建字段（避免预览时清掉用户已有配置）
            _old_mappings = []
            _old_clears = []
            try:
                _old_mappings = [c.currentText() for c in self._field_combos]
                _old_clears = [cb.isChecked() for cb in getattr(self, '_field_clears', [])]
            except Exception:
                pass
            self._field_count = len(fields)
            self._build_fields()
            for _i, _c in enumerate(self._field_combos):
                if _i < len(_old_mappings):
                    _idx = _c.findText(_old_mappings[_i])
                    if _idx >= 0:
                        _c.blockSignals(True); _c.setCurrentIndex(_idx); _c.blockSignals(False)
            for _i, _cb in enumerate(getattr(self, '_field_clears', [])):
                if _i < len(_old_clears):
                    _cb.setChecked(bool(_old_clears[_i]))
        # 显示映射结果
        mappings = [c.currentText() for c in self._field_combos]
        clears = [cb.isChecked() for cb in getattr(self, '_field_clears', [])]
        parts = []
        for i, f in enumerate(fields):
            m = mappings[i] if i < len(mappings) else "不使用"
            _clr = clears[i] if i < len(clears) else False
            _has_tgt = (m and m != "不使用")
            _tail = (f"→{m}" if _has_tgt else "")
            # 只有下拉框选了有效目标时，清除才显示
            if _clr and _has_tgt:
                _tail += " ⊘清"
            parts.append(f"[{i+1}]{f}{_tail}")
        # ★ 清除操作汇总：下拉框选了哪个模块，勾了清除就清哪个
        _pending_clears = []
        for i, c in enumerate(clears):
            if not c: continue
            _tgt = mappings[i] if i < len(mappings) else "不使用"
            if _tgt != "不使用" and _tgt:
                _pending_clears.append(_tgt)
        if _pending_clears:
            _suffix = f"\n⊘ 将清空：{', '.join(_pending_clears)}"
            # 提示下拉选"不使用"+勾清除 无效的情况
            _noop_count = sum(1 for i, c in enumerate(clears)
                              if c and (i >= len(mappings) or mappings[i] == "不使用"))
            if _noop_count:
                _suffix += f"（{_noop_count} 个字段勾了清除但下拉选「不使用」→ 无效）"
        else:
            _noop_count = sum(1 for i, c in enumerate(clears)
                              if c and (i >= len(mappings) or mappings[i] == "不使用"))
            _suffix = f"\n⚠️ {_noop_count} 个字段勾了清除但下拉选「不使用」→ 无效" if _noop_count else ""
        self._preview_lbl.setText(f"来源: {src}\n拆分: {' | '.join(parts)}{_suffix}")

    # ---- 规则管理 ----
    def _populate_rules(self):
        self._rules_list.clear()
        from PySide6.QtGui import QColor, QBrush
        for rs in self._rule_sets:
            name = rs.get("name", "未命名")
            mappings = rs.get("mappings", [])
            clears = rs.get("clears", [])
            # ★ 按字段合并展示：同一字段的"映射"和"清除"合并成一条
            #   字段N→模块M        → 仅映射
            #   字段N→模块M ⊘清   → 同时勾了清除（有值写入、无值清空）
            #   字段N ⊘清模块M     → 仅清除（下拉框未选模块时此条不出现，选了"不使用"就无效）
            _all_parts = []
            _n = max(len(mappings), len(clears))
            for i in range(_n):
                m = mappings[i] if i < len(mappings) else "不使用"
                c = clears[i] if i < len(clears) else False
                _has_map = bool(m) and m != "不使用"
                if _has_map and c:
                    _all_parts.append(f"字段{i+1}→{m} ⊘清")
                elif _has_map:
                    _all_parts.append(f"字段{i+1}→{m}")
                elif c:
                    # 勾了清除但下拉选"不使用" → 无目标，但仍显示以便用户知道勾过
                    _all_parts.append(f"字段{i+1}⊘清（无目标）")
            mp_text = ", ".join(_all_parts) if _all_parts else "（未配置）"
            # 提取源 + 分隔符
            src = rs.get("source", ["folder"])
            src_text = "文件名" if "file" in src else "文件夹名"
            sep = rs.get("sep", "")
            src_full = f"{src_text}  分隔符: {sep}" if sep else src_text
            # 创建 item
            item = QTreeWidgetItem([name, mp_text, src_full])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            # ★ 勾选态来源：本片段独立的启用集合（而非规则的全局 enabled 字段）
            _rid = rs.get("rule_id")
            _checked = bool(_rid and _rid in self._enabled_rule_ids)
            # 兼容老规则无 rule_id 的情形：回退到 enabled 字段
            if not _rid and rs.get("enabled"):
                _checked = True
            item.setCheckState(0, Qt.Checked if _checked else Qt.Unchecked)
            if _all_parts:
                item.setForeground(1, QBrush(QColor("#4caf50")))
            else:
                item.setForeground(1, QBrush(QColor("#999999")))
            item.setForeground(2, QBrush(QColor("#888888")))
            item.setToolTip(1, mp_text)
            item.setToolTip(2, src_full)
            self._rules_list.addTopLevelItem(item)

    def _add_rule(self):
        mappings = [c.currentText() for c in self._field_combos]
        # ★ 读取每个字段的"清除"勾选态（与 mappings 同索引）
        clears = [cb.isChecked() for cb in getattr(self, '_field_clears', [])]
        # 兼容：如果清除列表长度不匹配（比如老数据改字段数后），补齐到 mappings 长度
        while len(clears) < len(mappings):
            clears.append(False)
        # ★ 有效性校验：必须至少有一个"有效动作"
        #   有效动作 = 下拉非"不使用"（无论是否勾清除）
        #   仅勾清除但下拉为"不使用" → 无目标，清除无效，不算有效动作
        _has_mapping = any(m and m != "不使用" for m in mappings)
        _has_valid_clear = any(
            c and i < len(mappings) and mappings[i] and mappings[i] != "不使用"
            for i, c in enumerate(clears)
        )
        if not _has_mapping and not _has_valid_clear:
            # 细化提示：区分"全不使用"和"只勾了无目标的清除"
            if any(clears):
                QMessageBox.warning(
                    self, "提示",
                    "勾了「清除」但对应字段的下拉框是「不使用」→ 无目标、无效。\n"
                    "请先在下拉框里选择要清除的目标模块。")
            else:
                QMessageBox.warning(self, "提示", "请至少为一个字段选择映射模块，或选择模块后勾选「清除」")
            return
        new_data = {
            "enabled": True,
            "source": ["file"] if self._src_file.isChecked() else ["folder"],
            "sep": self._sep_edit.text().strip() or r"[-_~\s·|/]",
            "mappings": mappings, "clears": clears, "field_count": self._field_count,
        }
        # ★ 编辑模式：更新已有规则
        if self._editing_rule_idx >= 0 and self._editing_rule_idx < len(self._rule_sets):
            old = self._rule_sets[self._editing_rule_idx]
            old_name = old.get("name", "未命名")
            name, ok = QInputDialog.getText(self, "规则名称", "名称：", text=old_name)
            if not ok or not name.strip(): return
            new_data["name"] = name.strip()
            new_data["enabled"] = old.get("enabled", True)  # 保留原有启用状态（兼容旧字段）
            # ★ 保留原有稳定 ID，供 per-seg 启用集合引用
            if old.get("rule_id"):
                new_data["rule_id"] = old["rule_id"]
            else:
                try:
                    import uuid as _uuid
                    new_data["rule_id"] = str(_uuid.uuid4())[:12]
                except Exception:
                    new_data["rule_id"] = f"rule_{int(time.time()*1000)}_{self._editing_rule_idx}"
            self._rule_sets[self._editing_rule_idx] = new_data
            self._editing_rule_idx = -1
            self._save_rule_btn.setText("➕ 保存当前")
            self._populate_rules()
            return
        # ★ 新增模式
        name, ok = QInputDialog.getText(self, "规则名称", "名称：", text=f"规则{len(self._rule_sets)+1}")
        if not ok or not name.strip(): return
        new_data["name"] = name.strip()
        # ★ 给新规则分配稳定 ID（供 per-seg 启用集合引用）
        try:
            import uuid as _uuid
            new_data["rule_id"] = str(_uuid.uuid4())[:12]
        except Exception:
            new_data["rule_id"] = f"rule_{int(time.time()*1000)}_{len(self._rule_sets)}"
        # ★ 新规则默认进入 enabled_rule_ids（供当前片段立即生效，其他片段保持独立）
        try:
            self._enabled_rule_ids.add(new_data["rule_id"])
        except Exception:
            pass
        self._rule_sets.append(new_data)
        self._populate_rules()

    def _edit_rule(self):
        item = self._rules_list.currentItem()
        if item is None:
            QMessageBox.information(self, "提示", "请先在上方列表中选中一条规则")
            return
        row = self._rules_list.indexOfTopLevelItem(item)
        if row < 0 or row >= len(self._rule_sets): return
        rs = self._rule_sets[row]
        # ★ 进入编辑模式
        self._editing_rule_idx = row
        self._save_rule_btn.setText(f"💾 更新「{rs.get('name', '未命名')}」")
        # 加载规则数据到表单
        self._sep_edit.setText(rs.get("sep", r"[-_~\s·|/]"))
        src = rs.get("source", ["folder"])
        self._src_file.setChecked("file" in src)
        self._src_folder.setChecked("file" not in src)
        fc = rs.get("field_count", 4)
        self._field_count = fc
        self._build_fields()
        for i, c in enumerate(self._field_combos):
            if i < len(rs.get("mappings", [])):
                idx = c.findText(rs["mappings"][i])
                if idx >= 0: c.setCurrentIndex(idx)
        # ★ 恢复"清除"勾选框状态
        _clears = rs.get("clears", [])
        for i, clr_cb in enumerate(getattr(self, '_field_clears', [])):
            if i < len(_clears):
                clr_cb.setChecked(bool(_clears[i]))
            else:
                clr_cb.setChecked(False)

    def _del_rule(self):
        item = self._rules_list.currentItem()
        if item is None: return
        row = self._rules_list.indexOfTopLevelItem(item)
        if 0 <= row < len(self._rule_sets):
            del self._rule_sets[row]
            # ★ 删除的是正在编辑的规则或其前面的规则时，退出编辑模式
            if self._editing_rule_idx >= 0:
                if row == self._editing_rule_idx:
                    self._editing_rule_idx = -1
                    self._save_rule_btn.setText("➕ 保存当前")
                elif row < self._editing_rule_idx:
                    self._editing_rule_idx -= 1  # 索引前移
            self._populate_rules()

    # ---- 模板管理 (双层架构) ----
    @staticmethod
    def _gen_id():
        import uuid
        return uuid.uuid4().hex[:12]

    def _format_tpl_row(self, tpl):
        """生成 (on_text, off_text) 给列表显示用"""
        _RES_LABELS = {"bgm_enabled": "BGM", "opening_enabled": "片头", "ending_enabled": "片尾",
                        "sticker0_enabled": "贴纸1", "sticker1_enabled": "贴纸2",
                        "sticker2_enabled": "贴纸3", "sticker3_enabled": "贴纸4",
                        "bg_material_enabled": "背景素材"}
        _PARAM_LABELS = {"speed_en": "变速", "sp_pitch": "恒调", "pre_en": "预编码",
                          "dr_en": "抽帧", "fp_en": "帧率", "zoom_en": "缩放",
                          "blur_en": "模糊", "rot_en": "旋转", "bd_en": "边框",
                          "bd_rand": "边框随机色", "gr_en": "网格", "gr_rand": "网格随机色"}
        _VAL_LABELS = {"bgm_volume_db": "dB", "sticker0_alpha": "α", "sticker1_alpha": "α",
                        "sticker2_alpha": "α", "sticker3_alpha": "α",
                        "sp_min": "速", "sp_max": "速", "pre_br": "码率",
                        "dr_min": "每", "dr_max": "每", "fp_min": "帧", "fp_max": "帧",  # ★ 抽帧含义: 每 N 帧丢一帧
                        "zoom_sc": "%", "blur_str": "模糊", "rot_ang": "°",
                        "bd_w": "宽", "bd_a": "α", "gr_w": "宽", "gr_h": "高",
                        "gr_th": "线宽", "gr_a": "α"}
        _EN_TO_VALS = {"bgm_enabled": ["bgm_volume_db"], "sticker0_enabled": ["sticker0_alpha"],
                        "sticker1_enabled": ["sticker1_alpha"], "sticker2_enabled": ["sticker2_alpha"],
                        "sticker3_enabled": ["sticker3_alpha"],
                        "speed_en": ["sp_min", "sp_max"], "pre_en": ["pre_br"],
                        "dr_en": ["dr_min", "dr_max"], "fp_en": ["fp_min", "fp_max"],
                        "zoom_en": ["zoom_sc"], "blur_en": ["blur_str"], "rot_en": ["rot_ang"],
                        "bd_en": ["bd_w", "bd_a"], "gr_en": ["gr_w", "gr_h", "gr_th", "gr_a"]}
        on_parts, off_parts = [], []
        all_keys = {**_RES_LABELS, **_PARAM_LABELS}
        for key, label in all_keys.items():
            state = tpl.get(key, "partial")
            if state == "checked":
                vals = []
                for vk in _EN_TO_VALS.get(key, []):
                    v = str(tpl.get(vk, "")).strip()
                    if v: vals.append(f"{_VAL_LABELS.get(vk, vk)}={v}")
                suffix = f"({','.join(vals)})" if vals else ""
                on_parts.append(f"{label}{suffix}")
            elif state == "unchecked":
                off_parts.append(label)
        return (", ".join(on_parts) if on_parts else "—",
                ", ".join(off_parts) if off_parts else "—")

    def _populate_shared(self):
        self._shared_list.clear()
        from PySide6.QtGui import QBrush
        for tpl in self._shared_templates:
            on_text, off_text = self._format_tpl_row(tpl)
            item = QTreeWidgetItem([tpl.get("name", "未命名"), on_text, off_text])
            item.setToolTip(1, f"✅ 已启用：{on_text}")
            item.setToolTip(2, f"❌ 已关闭：{off_text}")
            item.setForeground(1, QBrush(QColor("#4caf50")))
            item.setForeground(2, QBrush(QColor("#999999")))
            self._shared_list.addTopLevelItem(item)

    def _populate_templates(self):
        self._tpl_list.clear()
        from PySide6.QtGui import QBrush
        # 共享模板 id → name 的映射, 用于 tooltip 显示"引用来源"
        _shared_name_map = {}
        try:
            for _s in (self._shared_templates or []):
                _sid = _s.get("id")
                if _sid: _shared_name_map[_sid] = _s.get("name", "未命名")
        except Exception: pass
        for tpl in self._private_templates:
            on_text, off_text = self._format_tpl_row(tpl)
            _name = tpl.get("name", "未命名")
            _sid = tpl.get("source_id", "")
            # 🔗 = 仍跟随共享模板 (source_id 存在且指向有效共享模板)
            # ◇ = 独立私有模板 (无 source_id, 或 source_id 指向已不存在的共享模板)
            if _sid and _sid in _shared_name_map:
                _prefix = "🔗 "
                _origin_name = _shared_name_map[_sid]
                _col0_tip = f"跟随共享模板「{_origin_name}」\n共享池的「🔄 同步参数」会覆盖此副本的参数字段\n(名称、片段启用状态不会被同步)"
            elif _sid:
                # source_id 存在但指向的共享模板已被删除 → 孤儿副本, 视为独立
                _prefix = "◇ "
                _col0_tip = "独立私有模板\n(原共享模板已被删除, 此副本现已独立)"
            else:
                _prefix = "◇ "
                _col0_tip = "独立私有模板\n(新建或已切断与共享模板的关系, 不受共享同步影响)"
            item = QTreeWidgetItem([_prefix + _name, on_text, off_text])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(0, Qt.Checked if tpl.get("enabled", True) else Qt.Unchecked)
            item.setToolTip(0, _col0_tip)
            item.setToolTip(1, f"✅ 已启用:{on_text}")
            item.setToolTip(2, f"❌ 已关闭:{off_text}")
            item.setForeground(1, QBrush(QColor("#4caf50")))
            item.setForeground(2, QBrush(QColor("#999999")))
            self._tpl_list.addTopLevelItem(item)

    def _open_editor(self, tpl_data, mode):
        dlg = AutoQueueTemplateEditor(tpl_data, parent=self, seg_idx=self._seg_idx, mode=mode)
        try:
            _ss = QApplication.instance().styleSheet() or ""
            dlg.setStyleSheet(_ss + "\n" + getattr(dlg, "_tristate_css", ""))
        except Exception: pass
        _fix_combo_delegates(dlg)
        if dlg.exec() == QDialog.Accepted and dlg.result:
            return dlg.result
        return None

    # ===== 共享模板操作 =====
    def _new_shared(self):
        # 共享模板默认 6 个 segN_enabled 全为 unchecked
        seed = {f"seg{i}_enabled": "unchecked" for i in range(6)}
        result = self._open_editor(seed, mode="shared")
        if result:
            result["id"] = self._gen_id()
            self._shared_templates.append(result)
            self._populate_shared()

    def _edit_shared(self):
        item = self._shared_list.currentItem()
        if not item: return
        row = self._shared_list.indexOfTopLevelItem(item)
        if not (0 <= row < len(self._shared_templates)): return
        result = self._open_editor(self._shared_templates[row], mode="shared")
        if result:
            # 保留原 id
            result["id"] = self._shared_templates[row].get("id") or self._gen_id()
            self._shared_templates[row] = result
            self._populate_shared()

    def _delete_shared(self):
        item = self._shared_list.currentItem()
        if not item: return
        row = self._shared_list.indexOfTopLevelItem(item)
        if not (0 <= row < len(self._shared_templates)): return
        tpl = self._shared_templates[row]
        sid = tpl.get("id")
        # 统计引用数 (跨所有片段, 通过主窗口查询)
        affected_segs, total_copies = 0, 0
        try:
            mw = self.parent()
            _priv = getattr(mw, "_auto_queue_private_templates", [[] for _ in range(6)])
            for s_idx in range(6):
                cnt = sum(1 for t in _priv[s_idx] if t.get("source_id") == sid)
                if cnt > 0: affected_segs += 1
                total_copies += cnt
            # 当前对话框的私有池(尚未写回)也要算
            cur = sum(1 for t in self._private_templates if t.get("source_id") == sid)
            # 注意: 当前 seg 的主窗口副本是过期的, 用对话框工作副本覆盖
            mw_cur = sum(1 for t in _priv[self._seg_idx] if t.get("source_id") == sid) if 0 <= self._seg_idx < 6 else 0
            total_copies = total_copies - mw_cur + cur
        except Exception: pass
        from PySide6.QtWidgets import QMessageBox
        msg = (f"即将删除共享模板「{tpl.get('name','')}」。\n\n"
               f"此模板已被 {affected_segs} 个片段引用,共 {total_copies} 个私有副本。\n\n"
               f"是否同时删除所有片段中的私有副本?\n\n"
               f"  • 是  — 共享模板和所有私有副本一起删除\n"
               f"  • 否  — 只删共享模板,保留各片段已有的私有副本\n"
               f"  • 取消 — 不删除任何东西")
        # ★ 手动 addButton 以保证打包后按钮仍为中文(不依赖 Qt 翻译文件)
        _box = QMessageBox(self)
        _box.setWindowTitle("删除共享模板")
        _box.setText(msg)
        _box.setIcon(QMessageBox.Question)
        _yes_btn = _box.addButton("是", QMessageBox.YesRole)
        _no_btn = _box.addButton("否", QMessageBox.NoRole)
        _cancel_btn = _box.addButton("取消", QMessageBox.RejectRole)
        _box.setDefaultButton(_cancel_btn)
        _box.exec()
        _clicked = _box.clickedButton()
        if _clicked is _cancel_btn or _clicked is None: return
        del self._shared_templates[row]
        self._populate_shared()
        if _clicked is _yes_btn:
            # 级联删除所有片段中的私有副本
            self._private_templates = [t for t in self._private_templates if t.get("source_id") != sid]
            self._populate_templates()
            try:
                mw = self.parent()
                if hasattr(mw, "_cascade_delete_private_by_source"):
                    mw._cascade_delete_private_by_source(sid, exclude_seg=self._seg_idx)
            except Exception: pass

    def _add_shared_to_seg(self):
        item = self._shared_list.currentItem()
        if not item: return
        row = self._shared_list.indexOfTopLevelItem(item)
        if not (0 <= row < len(self._shared_templates)): return
        import copy as _copy
        src = self._shared_templates[row]
        copy = _copy.deepcopy(src)
        copy["id"] = self._gen_id()
        copy["source_id"] = src.get("id", "")
        # ★ 自动去重命名: 同名会导致 append_tpl_name 输出文件互相覆盖, 必须避免
        _base_name = f"片段{self._seg_idx+1}-{src.get('name','未命名')}"
        _existing = {t.get("name", "") for t in self._private_templates}
        _final_name = _base_name
        if _final_name in _existing:
            _i = 2
            while f"{_base_name} ({_i})" in _existing:
                _i += 1
            _final_name = f"{_base_name} ({_i})"
        copy["name"] = _final_name
        copy[f"seg{self._seg_idx}_enabled"] = "checked"  # 强制启用归属片段
        copy["enabled"] = True
        self._private_templates.append(copy)
        self._populate_templates()

    def _sync_shared_to_refs(self):
        item = self._shared_list.currentItem()
        if not item: return
        row = self._shared_list.indexOfTopLevelItem(item)
        if not (0 <= row < len(self._shared_templates)): return
        src = self._shared_templates[row]
        sid = src.get("id")
        if not sid: return
        from PySide6.QtWidgets import QMessageBox
        # ★ 手动 addButton 以保证打包后按钮仍为中文
        _box = QMessageBox(self)
        _box.setWindowTitle("同步参数")
        _box.setText(
            f"将共享模板「{src.get('name','')}」的参数同步到所有引用此模板的私有副本?\n\n"
            f"同步内容: BGM/资源/视频处理参数\n"
            f"不同步: 模板名称、片段启用状态(seg0~seg5_enabled)、enabled"
        )
        _box.setIcon(QMessageBox.Question)
        _yes_btn = _box.addButton("是", QMessageBox.YesRole)
        _no_btn = _box.addButton("否", QMessageBox.NoRole)
        _box.setDefaultButton(_no_btn)
        _box.exec()
        if _box.clickedButton() is not _yes_btn: return
        # 不同步的字段集合
        skip = {"id", "source_id", "name", "enabled"} | {f"seg{i}_enabled" for i in range(6)}
        payload = {k: v for k, v in src.items() if k not in skip}
        # 同步当前对话框工作副本
        for t in self._private_templates:
            if t.get("source_id") == sid:
                for k, v in payload.items(): t[k] = v
        self._populate_templates()
        # 同步主窗口其它片段
        try:
            mw = self.parent()
            if hasattr(mw, "_sync_shared_template_to_all_segs"):
                mw._sync_shared_template_to_all_segs(sid, payload, exclude_seg=self._seg_idx)
        except Exception: pass

    def _add_template(self):
        # 直接新建私有模板(不推荐, 但保留入口)
        dlg = AutoQueueTemplateEditor(parent=self, seg_idx=self._seg_idx, mode="private")
        try:
            _ss = QApplication.instance().styleSheet() or ""
            # ★ 合并全局样式 + 三态复选框样式（_tristate_css 现在始终有值，不再为空）
            dlg.setStyleSheet(_ss + "\n" + getattr(dlg, '_tristate_css', ''))
        except Exception: pass
        _fix_combo_delegates(dlg)  # ★ 修复：预防三级对话框 ComboBox hover 丢失
        if dlg.exec() == QDialog.Accepted and dlg.result:
            dlg.result["id"] = self._gen_id()
            self._private_templates.append(dlg.result)
            self._populate_templates()

    def _edit_template(self):
        item = self._tpl_list.currentItem()
        if not item: return
        row = self._tpl_list.indexOfTopLevelItem(item)
        if row < 0 or row >= len(self._private_templates): return
        # ★ 深拷贝原模板作为比较基准, 防止 editor 内部对 tpl 的任何引用修改污染
        import copy as _cp_edit
        _old = _cp_edit.deepcopy(self._private_templates[row])
        dlg = AutoQueueTemplateEditor(self._private_templates[row], parent=self, seg_idx=self._seg_idx, mode="private")
        try:
            _ss = QApplication.instance().styleSheet() or ""
            # ★ 合并全局样式 + 三态复选框样式(_tristate_css 现在始终有值,不再为空)
            dlg.setStyleSheet(_ss + "\n" + getattr(dlg, '_tristate_css', ''))
        except Exception: pass
        _fix_combo_delegates(dlg)  # ★ 修复:预防三级对话框 ComboBox hover 丢失
        if dlg.exec() == QDialog.Accepted and dlg.result:
            dlg.result["enabled"] = _old.get("enabled", True)
            dlg.result["id"] = _old.get("id") or self._gen_id()
            _old_sid = _old.get("source_id", "")
            if _old_sid:
                # 检测"参数字段"是否发生改动 (排除 id/source_id/name/enabled 和 segN_enabled)
                _skip = {"id", "source_id", "name", "enabled"} | {f"seg{i}_enabled" for i in range(6)}
                _changed = False
                _all_keys = set(_old.keys()) | set(dlg.result.keys())
                for _k in _all_keys:
                    if _k in _skip: continue
                    if _old.get(_k) != dlg.result.get(_k):
                        _changed = True
                        break
                if _changed:
                    # 用户改了参数, 询问是否切断与共享模板的关系
                    from PySide6.QtWidgets import QMessageBox
                    # ★ 手动 addButton 以保证打包后按钮仍为中文
                    _sev_box = QMessageBox(self)
                    _sev_box.setWindowTitle("切断共享关系?")
                    _sev_box.setText(
                        f"你修改了此私有副本「{_old.get('name','')}」的参数。\n\n"
                        f"当前它仍跟随共享模板, 以后点「🔄 同步参数到所有引用」时, "
                        f"你刚才的修改会被覆盖。\n\n"
                        f"是否切断与共享模板的关系, 让此副本独立保留你的修改?\n\n"
                        f"  • 是 — 切断关系(🔗 → ◇), 以后不再被同步\n"
                        f"  • 否 — 保留关系, 以后同步时会被覆盖"
                    )
                    _sev_box.setIcon(QMessageBox.Question)
                    _sev_yes = _sev_box.addButton("是", QMessageBox.YesRole)
                    _sev_no = _sev_box.addButton("否", QMessageBox.NoRole)
                    _sev_box.setDefaultButton(_sev_yes)
                    _sev_box.exec()
                    if _sev_box.clickedButton() is _sev_yes:
                        # ★ 关键修复: editor._on_save 会自动把 source_id 写进 dlg.result
                        # 这里必须显式删除, 才能真正切断
                        dlg.result.pop("source_id", None)
                    else:
                        # 选否 → 保留 source_id (editor 已经写入, 这里再确保一下)
                        dlg.result["source_id"] = _old_sid
                else:
                    # 没改参数 → 保留 source_id
                    dlg.result["source_id"] = _old_sid
            self._private_templates[row] = dlg.result
            self._populate_templates()

    def _del_template(self):
        item = self._tpl_list.currentItem()
        if not item: return
        row = self._tpl_list.indexOfTopLevelItem(item)
        if not (0 <= row < len(self._private_templates)): return
        tpl = self._private_templates[row]
        _name = tpl.get("name", "未命名")
        _sid = tpl.get("source_id", "")
        # 判断是 🔗 跟随共享 还是 ◇ 独立副本,给出差异化提示
        _shared_name = ""
        try:
            for _s in (self._shared_templates or []):
                if _s.get("id") == _sid:
                    _shared_name = _s.get("name", "")
                    break
        except Exception: pass
        from PySide6.QtWidgets import QMessageBox
        if _sid and _shared_name:
            msg = (f"即将从片段{self._seg_idx+1}的私有池中删除「{_name}」。\n\n"
                   f"此副本仍跟随共享模板「{_shared_name}」(🔗)。\n"
                   f"删除后共享模板本身不受影响,后续仍可从共享库重新添加到此片段。\n\n"
                   f"确定删除吗?")
        elif _sid:
            # source_id 存在但对应共享模板已被删除 — 孤儿副本
            msg = (f"即将从片段{self._seg_idx+1}的私有池中删除「{_name}」。\n\n"
                   f"此副本原先跟随的共享模板已不存在(◇ 孤儿副本)。\n"
                   f"⚠ 删除后无法恢复。\n\n"
                   f"确定删除吗?")
        else:
            msg = (f"即将从片段{self._seg_idx+1}的私有池中删除「{_name}」。\n\n"
                   f"这是独立私有模板(◇),与共享库无关联。\n"
                   f"⚠ 删除后无法恢复。\n\n"
                   f"确定删除吗?")
        # ★ 手动 addButton 以保证打包后按钮仍为中文
        _box = QMessageBox(self)
        _box.setWindowTitle("删除私有模板")
        _box.setText(msg)
        _box.setIcon(QMessageBox.Question)
        _yes_btn = _box.addButton("是", QMessageBox.YesRole)
        _no_btn = _box.addButton("否", QMessageBox.NoRole)
        _box.setDefaultButton(_no_btn)
        _box.exec()
        if _box.clickedButton() is not _yes_btn: return
        del self._private_templates[row]
        self._populate_templates()

    def _on_ok(self):
        # ★ 防御: 前半段访问 Qt 控件可能抛异常(比如某个 item 已被 GC),
        #        但后半段的 result_shared_templates 等写入必须执行到, 否则外部
        #        回写会因为 result_xxx 仍为 None 而静默跳过 → 用户看起来"保存了"
        #        但重新打开对话框时数据消失
        # ★ 确保每条规则都有稳定 rule_id（老规则兼容）
        try:
            import uuid as _uuid
            for _rs in self._rule_sets:
                if not _rs.get("rule_id"):
                    _rs["rule_id"] = str(_uuid.uuid4())[:12]
        except Exception:
            pass
        # ★ 读取对话框中每条规则的勾选态 → 写入本片段独立的启用集合 self._enabled_rule_ids
        #   不再修改规则对象的全局 enabled 字段（避免跨片段串扰）
        try:
            _new_enabled = set()
            for i in range(self._rules_list.topLevelItemCount()):
                if i < len(self._rule_sets):
                    _checked = (self._rules_list.topLevelItem(i).checkState(0) == Qt.Checked)
                    _rid = self._rule_sets[i].get("rule_id")
                    if _checked and _rid:
                        _new_enabled.add(_rid)
            self._enabled_rule_ids = _new_enabled
        except Exception as _e:
            try: print(f"[WARN] _on_ok 同步 rule_sets enabled 失败: {_e}")
            except Exception: pass
        try:
            for i in range(self._tpl_list.topLevelItemCount()):
                if i < len(self._private_templates):
                    self._private_templates[i]["enabled"] = (self._tpl_list.topLevelItem(i).checkState(0) == Qt.Checked)
        except Exception as _e:
            try: print(f"[WARN] _on_ok 同步 private_templates enabled 失败: {_e}")
            except Exception: pass
        # 兼容旧接口：result_rules 为本片段第一条启用规则（按 rule_id 匹配）
        try:
            enabled = [rs for rs in self._rule_sets
                       if rs.get("rule_id") in self._enabled_rule_ids]
            if enabled:
                rs = enabled[0]
                self.result_rules = {"source": rs.get("source",["folder"]), "sep": rs.get("sep"), "mappings": rs.get("mappings",[]), "fields": []}
            else:
                self.result_rules = {}
        except Exception:
            self.result_rules = {}
        # ★★★ 核心: 下面这 4 行是数据写回的关键, 必须无条件执行 ★★★
        self.result_rule_sets = self._rule_sets
        self.result_shared_templates = self._shared_templates
        self.result_private_templates = self._private_templates
        # ★ per-seg 启用集合回传（用于调用方按片段独立存储）
        try:
            self.result_enabled_rule_ids = set(self._enabled_rule_ids)
        except Exception:
            self.result_enabled_rule_ids = set()
        try:
            self.result_auto_queue_enabled = self._auto_queue_cb.isChecked()
        except Exception:
            self.result_auto_queue_enabled = bool(getattr(self, '_auto_queue_enabled', False))
        try:
            self.result_auto_naming_enabled = self._auto_naming_cb.isChecked()
        except Exception:
            self.result_auto_naming_enabled = bool(getattr(self, '_auto_naming_enabled', False))
        self.accept()

    # ★ 规则"清除"动作的 sentinel：main window 检测到此字符串后执行清空操作
    #   使用 null 字节保证不会与任何正常路径拆分出的文字冲突
    CLEAR_SENTINEL = "\x00__CLEAR__\x00"

    @staticmethod
    def apply_rules(path, rules, module_names):
        if not rules or not path: return {}
        sep = rules.get("sep", r"[-_~\s]")
        sources = rules.get("source", ["folder"])
        mappings = rules.get("mappings", [])
        clears = rules.get("clears", [])  # ★ 与 mappings 同索引，True = 清除该字段在下拉框里选中的那个目标模块
        if not mappings and not clears: return {}
        folder_name = file_name = ""
        path = path.strip()
        if os.path.isdir(path):
            folder_name = os.path.basename(path.rstrip("/\\"))
            try:
                fs = sorted([f for f in os.listdir(path) if os.path.isfile(os.path.join(path,f)) and not f.startswith('.')])
                if fs: file_name = os.path.splitext(fs[0])[0]
            except Exception: pass
        elif os.path.isfile(path):
            folder_name = os.path.basename(os.path.dirname(path))
            file_name = os.path.splitext(os.path.basename(path))[0]
        src_text = ""
        if "folder" in sources and folder_name: src_text = folder_name
        elif "file" in sources and file_name: src_text = file_name
        # ★ 注意：即使 src_text 为空，"清除"动作也可能需要触发；
        #   只有同时既没映射又没清除时才提前返回
        if not src_text and not any(clears):
            return {}
        try:
            fields = [s.strip() for s in re.split(sep, src_text) if s.strip()] if src_text else []
        except Exception:
            fields = [src_text] if src_text else []
        result = {}
        # ★ 清除 优先计算：下拉框选什么就清什么
        #   规则："下拉框选 目标模块 + 勾了清除" → 清空该目标模块
        #        下拉框选 "不使用" + 勾了清除 → 无目标，清除无效（与用户约定一致）
        for i, c in enumerate(clears):
            if not c: continue
            _target = mappings[i] if i < len(mappings) else "不使用"
            if _target == "不使用" or not _target: continue  # 无目标 → 忽略
            if _target in module_names:
                result[_target] = NamingRegexDialog.CLEAR_SENTINEL
        # ★ 映射写入：字段存在才写入，覆盖同目标的清除信号
        #   （让"有值→写入、无值→清空"的组合语义保持自然：
        #    字段N下拉选模块N + 勾清除 → 有字段就写入覆盖，没字段就保留清除信号。）
        for i, m in enumerate(mappings):
            if m == "不使用" or not m: continue
            if i < len(fields) and m in module_names:
                result[m] = fields[i]
        return result

    @staticmethod
    def apply_all_rule_sets(path, rule_sets, module_names):
        result = {}
        for rs in rule_sets:
            if not rs.get("enabled"): continue
            # ★ 透传 clears 给 apply_rules
            rules = {
                "source": rs.get("source",["folder"]),
                "sep": rs.get("sep"),
                "mappings": rs.get("mappings",[]),
                "clears": rs.get("clears", []),
            }
            result.update(NamingRegexDialog.apply_rules(path, rules, module_names))
        return result


# ═══════════════════════════════════════════════════════════════
#  §13 主程序 VideoMergerApp
# ═══════════════════════════════════════════════════════════════
class VideoMergerApp(QMainWindow):

    # Signals for thread-safe cross-thread communication (PySide6 必须用 Signal，QTimer.singleShot 跨线程不可靠)
    _log_signal = Signal(str)
    _update_ui_signal = Signal()       # ✅ 刷新队列和进度条
    _check_done_signal = Signal()      # ✅ 检查是否全部完成
    _preview_ready_signal = Signal(str, bool)  # ✅ 预览视频就绪(path, delete_on_close)

    def log(self, msg):
        import time as _time
        ts = _time.strftime("%H:%M:%S")
        full_msg = f"[{ts}] {msg}"

        if threading.current_thread() != threading.main_thread():
            # ✅ 使用 Signal 替代 QTimer.singleShot (跨线程安全)
            self._log_signal.emit(full_msg)
        else:
            self._do_log(full_msg)

    def _do_log(self, full_msg):
        """主线程中实际写入日志的槽函数"""
        if hasattr(self, 'log_txt') and self.log_txt:
            try:
                self.log_txt.append(full_msg)
                sb = self.log_txt.verticalScrollBar()
                sb.setValue(sb.maximum())
            except Exception: pass

        # Console output
        console_msg = full_msg
        emoji_map = {"⚙️":"[SET]","🧹":"[CLEAN]","💾":"[DATA]","✅":"[OK]","❌":"[FAIL]",
                     "🚀":"[START]","🛡️":"[SAFE]","✨":"[*]","ℹ️":"[INFO]","⏳":"[WAIT]",
                     "🔄":"[RUN]","🗑️":"[DEL]","📂":"[DIR]","💀":"[KILL]","🔧":"[TOOL]",
                     "🔴":"(O)","🟢":"(O)","📊":"[STAT]","🎉":"[DONE]","⚠️":"[WARN]",
                     "💥":"[ERR]","📥":"[DOWN]","📦":"[BOX]"}
        for emoji, text in emoji_map.items():
            if emoji in console_msg:
                console_msg = console_msg.replace(emoji, text)
        try:
            if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
            print(console_msg); sys.stdout.flush()
        except Exception: pass

    def __init__(self):
        super().__init__()
        font = self.font()
        if font.pointSize() <= 0:
            font.setPointSize(13)
            self.setFont(font)
        self.setWindowTitle("视频批量合成工具 v88.8 (Pro Max)")

        # ✅ 连接跨线程信号到主线程槽函数
        self._log_signal.connect(self._do_log)
        self._update_ui_signal.connect(self._on_update_ui)
        self._check_done_signal.connect(self._check_all_done)
        self._preview_ready_signal.connect(self._play_video_in_app)

        # 🎨 变体增强持久状态：弹窗关闭后 widget 销毁，参数存在这里
        self._variant_saved_state = {}   # 例: {"eq_enabled": True, "eq_bright_min": -0.05, ...}
        self._variant_enabled_saved = False  # 总开关
        self._variant_preset_list = []   # 选中的色彩预设列表

        # Icon
        icon_path = get_resource_path("app.ico")
        if os.path.exists(icon_path):
            try: self.setWindowIcon(QIcon(icon_path))
            except Exception: pass

        # Window size
        screen = QApplication.primaryScreen()
        if screen:
            sg = screen.availableGeometry()
            win_w = min(int(sg.width() * 0.93), 1500)
            win_h = min(int(sg.height() * 0.95), 1250)
            self.resize(win_w, win_h)
            self.move((sg.width() - win_w) // 2, max(0, (sg.height() - win_h) // 2))
        self.setMinimumSize(1180, 600)

        # Core components
        self.nvidia = NvidiaAccelerator()
        self.cfg = ConfigManager()
        self.fetcher = SmartAssetFetcher()
        # ★★★ 新增：启动时应用持久化的素材缓存目录配置 ★★★
        try:
            _cache_cfg = (self.cfg.config.get("adv_asset_cache_dir", "") or "").strip()
            if _cache_cfg:
                if not os.path.isdir(_cache_cfg):
                    try:
                        os.makedirs(_cache_cfg, exist_ok=True)
                    except Exception:
                        _cache_cfg = ""  # 创建失败 → 回退默认
                if _cache_cfg:
                    self.fetcher.cache_dir = _cache_cfg
        except Exception:
            pass  # 任何异常都不影响启动，保持默认 temp_assets
        self.presets_file = get_app_data_path("project_presets.json")
        self.presets_data = {}

        # State
        self.task_queue = []
        self.is_running = False
        self.stop_flag = False
        self.was_stopped_by_user = False
        self._dynamic_sem = None  # ★ 动态信号量，运行时由 _run_jobs 创建
        self.process_lock = threading.Lock()
        self.job_lock = threading.Lock()
        self.finished_job_count = 0
        self.failed_job_count = 0
        self.running_processes = []
        self.executor = None
        self.auto_retry_enabled = True  # ★ #18 失败自动重试 1 次的开关，默认开启

        # UI variable lists
        self.vid_vars = []
        self.vid_entries = []
        self.vid_open_btns = []
        self.res_open_btns = {}
        self.module_frames = []
        self.module_entries = []
        self.module_comboboxes = []
        self.module_history = {}
        self.module_rows = []
        self.max_modules = 10

        # Initialize naming
        self.initialize_naming_modules()

        # Build UI
        self.create_ui()

        # Restore
        try:
            thread_val = int(self.th_var.get())
            self.max_threads = max(1, thread_val)
        except Exception: self.max_threads = 3
        self.restore_settings()

        # ★ 用配置中的日志保留天数更新 handler（不重建 logger，避免重复打印初始化消息）
        try:
            _log_days = int(self.cfg.config.get("adv_log_retain_days", 30))
            import logging as _logging
            _vlog = _logging.getLogger("VideoMerger")
            for _h in _vlog.handlers:
                if hasattr(_h, 'backupCount'):
                    _h.backupCount = _log_days
            if _log_days != 30:
                self.log(f"📝 日志保留天数已按设置更新为 {_log_days} 天（配置文件读取）")
        except Exception:
            pass

        # Load queue
        try:
            backup_path = get_app_data_path("auto_queue.json")
            if os.path.exists(backup_path) and os.path.getsize(backup_path) > 0:
                with open(backup_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                for d in data:
                    task = VideoMergeTask.from_dict(d)
                    # ✅ 从磁盘加载时重新计算组合数据 (silent=True 不打印每个任务的组合信息)
                    try:
                        self.prepare_combinations(task, silent=True)
                    except Exception:
                        pass  # 路径不存在时静默跳过，不影响加载
                    self.task_queue.append(task)
                # ★ 【关键修复】task_id 唯一性校验 - 消除拖拽任务消失 bug
                # 旧版本存储的4字符ID在2000条任务规模下必然碰撞，拖拽后 dict 去重丢条目
                # 这里扫描整个队列，检测任何重复/空ID强制重新生成8字符唯一ID
                import uuid as _uuid
                _seen_ids = set()
                _fixed_count = 0
                for t in self.task_queue:
                    _tid = getattr(t, 'task_id', '') or ''
                    # 若为空、长度不足8、或与前面冲突，强制重新生成
                    if (not _tid) or len(_tid) < 8 or _tid in _seen_ids:
                        while True:
                            new_id = str(_uuid.uuid4())[:8]
                            if new_id not in _seen_ids:
                                break
                        t.task_id = new_id
                        _seen_ids.add(new_id)
                        _fixed_count += 1
                    else:
                        _seen_ids.add(_tid)
                if _fixed_count > 0:
                    self.log(f"🔧 修复了 {_fixed_count} 个重复/无效的任务ID（兼容旧版本队列数据）")
                    # ★ 立即将修复后的队列写回磁盘，下次启动就永远是干净的 8 字符 ID
                    # 没有这行的话，每次启动都要重新修复一遍
                    try:
                        self.save_queue_to_disk()
                        self.log(f"💾 修复结果已永久写入磁盘")
                    except Exception as _e:
                        self.log(f"⚠️ 修复结果写回磁盘失败: {_e}")
                self.upd_q_disp()
                self.log(f"✅ 已加载自动保存队列（{len(self.task_queue)} 个任务）")
        except Exception as e:
            self.log(f"⚠️ 启动加载历史队列失败：{e}")

        self._sync_thread_setting_to_var()
        self.log(f"⚙️ 配置加载完成：最大并发线程数设置为 {self.max_threads}")
        # ★ 打印 CPU 信息
        _cpu_core_n = os.cpu_count() or 0
        _cpu_name = "未知型号"
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as _k:
                _cpu_name = winreg.QueryValueEx(_k, "ProcessorNameString")[0].strip()
        except Exception:
            import platform
            _pn = platform.processor()
            if _pn: _cpu_name = _pn
        self.log(f"🖥️ CPU: {_cpu_name} ({_cpu_core_n} 核)")
        # 打印 GPU 信息
        if self.nvidia.is_supported:
            gpu_name_str = self.nvidia.gpu_name if self.nvidia.gpu_name else "未知型号"
            gpu_mode_str = self.gpu_mode_var.get() if hasattr(self, 'gpu_mode_var') else "GPU+CPU"
            cuda_filters = []
            if self.nvidia.has_scale_cuda: cuda_filters.append("scale_cuda")
            if self.nvidia.has_overlay_cuda: cuda_filters.append("overlay_cuda")
            cuda_info = f"，可用CUDA滤镜: {', '.join(cuda_filters)}" if cuda_filters else "，无CUDA滤镜支持"
            # ★ 显示 FFmpeg 版本和 overlay 模式
            _ffver = self.nvidia.ffmpeg_version_str if self.nvidia.ffmpeg_version_str else (
                ".".join(str(x) for x in self.nvidia.ffmpeg_version) if self.nvidia.ffmpeg_version != (0,0,0) else "未知"
            )
            _ov_mode = "GPU(overlay_cuda)" if self.nvidia.overlay_mode == "gpu" else "CPU(overlay)"
            self.log(f"🎮 显卡: {gpu_name_str}")
            self.log(f"🔧 编码器: {self.nvidia.encoder} | NVENC引擎: {self.nvidia.nvenc_engine_count}个 | GPU模式: {gpu_mode_str}")
            self.log(f"📦 FFmpeg: v{_ffver}")
            self.log(f"🎞 叠加模式: {_ov_mode} | CUDA滤镜: {', '.join(cuda_filters) if cuda_filters else '无'}")
        else:
            self.log("⚠️ 未检测到NVIDIA GPU，将使用CPU模式处理")
        self.log("🧹 启动自检：正在清理残留缓存...")
        self.fetcher.clean_cache()
        try:
            state_count = len(AssetStateManager()._state)
            if state_count > 0: self.log(f"💾 资产状态已就绪：包含 {state_count} 个文件夹的记录。")
            else: self.log("💾 资产状态已就绪：暂无历史记录。")
        except Exception as e: self.log(f"⚠️ 资产状态检查异常：{e}")

        # 加载用户主题偏好
        self._load_theme_pref()
        # 安装全局事件过滤器：所有 QDialog 显示时自动设置标题栏主题
        QApplication.instance().installEventFilter(self)
        # ★ 给所有普通 QLineEdit 安装中文右键菜单（PathEntryWithDnD/_DnDPathLineEdit 已有自己的中文菜单）
        self._zh_menu_filter = _ZhLineEditMenuFilter(self)
        for _le in self.findChildren(QLineEdit):
            if not isinstance(_le, (PathEntryWithDnD, _DnDPathLineEdit)):
                _le.installEventFilter(self._zh_menu_filter)
        # ★ #8 修复：自定义 QCheckBox::indicator 样式导致点击文字区域不响应
        #   使用 QTimer.singleShot(0) 延迟检测，避免与 Qt 自身 toggle 叠加
        self._cb_click_fixer = _CheckBoxClickFixer(self)
        for _cb in self.findChildren(QCheckBox):
            _cb.installEventFilter(self._cb_click_fixer)
        # 强制所有控件重新应用样式
        QTimer.singleShot(300, self._force_style_refresh)

    def _force_style_refresh(self):
        """延迟刷新样式，确保所有控件已完成初始化"""
        app = QApplication.instance()
        if app:
            # 递归刷新所有子控件的样式
            for widget in self.findChildren(QWidget):
                app.style().unpolish(widget)
                app.style().polish(widget)
            app.style().unpolish(self)
            app.style().polish(self)
            self.update()
            self.repaint()
        # 同步标题栏颜色（窗口此时已 show，HWND 有效）
        theme = getattr(self, '_current_theme', 'dark')
        if theme == 'light': self._set_title_bar_dark(False)
        elif theme == 'dark': self._set_title_bar_dark(True)
        else: self._set_title_bar_dark(None)

    def create_ui(self):
        # ===== MENU BAR =====
        # 主题切换 (内部保留 action 映射，底部下拉框使用)
        self._theme_actions = {}
        for theme_key, theme_label in [("dark", "深色模式"), ("light", "浅色模式"), ("system", "跟随系统")]:
            act = QAction(theme_label, self)
            act.setCheckable(True)
            self._theme_actions[theme_key] = act
        self._current_theme = "dark"
        self._theme_actions["dark"].setChecked(True)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(4, 2, 4, 10)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(4)  # ★ 左右面板间距 4px
        main_layout.addWidget(splitter, 1)

        # ===== LEFT PANEL (scrollable + fixed naming at bottom) =====
        left_container = QWidget()
        left_container_layout = QVBoxLayout(left_container)
        left_container_layout.setContentsMargins(0, 0, 0, 0)
        left_container_layout.setSpacing(4)
        
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_widget = QWidget()
        # ★ 核心修复：让 ScrollArea 内部控件完全跟随视口宽度
        #   setMinimumWidth(0) — 告诉布局"我可以无限窄"
        #   Ignored 策略 — 告诉 ScrollArea"不要参考我的 sizeHint，你给多宽我就多宽"
        #   和命名模块（不在 ScrollArea 内）的行为一致
        left_widget.setMinimumWidth(0)
        _sp = left_widget.sizePolicy()
        _sp.setHorizontalPolicy(QSizePolicy.Ignored)
        left_widget.setSizePolicy(_sp)
        L = QVBoxLayout(left_widget)
        L.setSpacing(6)
        L.setContentsMargins(0, 2, 0, 2)  # ★ 左右边距均=0，与命名模块完全对齐
        left_scroll.setWidget(left_widget)
        left_container_layout.addWidget(left_scroll, 1)  # 滚动区域占大部分空间
        splitter.addWidget(left_container)

        # ---- 视频片段 ----
        vf = QGroupBox("📹 视频片段")
        vf_layout = QVBoxLayout(vf)
        vf_layout.setSpacing(6)
        vf_layout.setContentsMargins(6, 12, 6, 6)
        # #11 正则命名：每个片段路径框的规则字典 (enabled, rules)
        self._vid_naming_enabled = [False] * 6
        self._vid_naming_rules   = [{} for _ in range(6)]
        self._naming_rule_sets = []
        # ★ per-seg 规则启用集合：每个片段独立选择启用哪些规则（按 rule_id）
        #   规则库本身全局共享（_naming_rule_sets），但每个片段独立决定勾选哪几条。
        self._vid_rule_enabled_sets = [set() for _ in range(6)]
        # ★ 需求1 (v2): 模板池全局共享，启用集合 per-segment
        # ★ 双层架构: 共享模板库 + 6 个独立的私有池
        # _auto_queue_shared_templates: 共享原料库, 每条带 id, 不直接参与运行
        # _auto_queue_private_templates: 6 个 list[dict], 每个片段独立, 私有副本带 id 和可选 source_id
        self._auto_queue_shared_templates = []
        self._auto_queue_private_templates = [[] for _ in range(6)]
        self._auto_queue_master_enabled_per_seg = [False] * 6
        self._auto_naming_enabled = [False] * 6
        self._auto_queue_seg_idx = -1  # 兼容字段，已废弃
        self._vid_naming_cbs     = []   # 复选框列表
        for i in range(6):
            row = QHBoxLayout()
            v = BooleanVar()
            cb = QCheckBox(f"片段{i+1}")
            cb.setFixedWidth(65)
            v.bind_widget(cb)
            self.vid_vars.append(v)
            row.addWidget(cb)
            cl = QLabel("0 个")
            cl.setFixedWidth(50)
            e = PathEntryWithDnD(count_label=cl, folder_type="video")
            row.addWidget(e, 1)
            self.vid_entries.append(e)
            row.addWidget(cl)
            # ── #11 正则命名控件 ──
            nm_cb = QCheckBox(); nm_cb.setFixedSize(18, 22)
            nm_cb.setToolTip("总开关：勾选后该片段的自动命名/自动队列才生效\n同一时间只有一个片段可以勾选")
            def _on_nm_cb_toggled(state, idx=i):
                if state:
                    # ★ 互斥：取消其他片段勾选 + 灰掉
                    for j, other_cb in enumerate(self._vid_naming_cbs):
                        if j != idx:
                            other_cb.blockSignals(True)
                            other_cb.setChecked(False)
                            other_cb.setEnabled(False)
                            other_cb.blockSignals(False)
                    # 日志
                    _features = []
                    if getattr(self, '_auto_naming_enabled', [False]*6)[idx]:
                        _features.append("自动命名")
                    if getattr(self, '_auto_queue_master_enabled_per_seg', [False]*6)[idx] if idx < 6 else False:
                        _features.append("自动队列")
                    if _features:
                        self.log(f"✅ 片段{idx+1} 已启用{'、'.join(_features)}")
                    else:
                        self.log(f"✅ 片段{idx+1} 总开关已启用（内部未设置自动命名或自动队列）")
                    self._apply_naming_regex(idx, self.vid_entries[idx].text())
                else:
                    # 恢复所有复选框可用
                    for j, other_cb in enumerate(self._vid_naming_cbs):
                        if j != idx:
                            other_cb.setEnabled(True)
                    _features = []
                    if getattr(self, '_auto_naming_enabled', [False]*6)[idx]:
                        _features.append("自动命名")
                    if getattr(self, '_auto_queue_master_enabled_per_seg', [False]*6)[idx] if idx < 6 else False:
                        _features.append("自动队列")
                    if _features:
                        self.log(f"⏹ 片段{idx+1} 已关闭{'、'.join(_features)}（设置保留，重新勾选即恢复）")
                    else:
                        self.log(f"⏹ 片段{idx+1} 总开关已关闭")
            nm_cb.stateChanged.connect(_on_nm_cb_toggled)
            self._vid_naming_cbs.append(nm_cb)
            nm_btn = QPushButton("🔤"); nm_btn.setFixedSize(28, 22)
            nm_btn.setToolTip("正则识别命名：从路径中提取字段并映射到命名模块")
            nm_btn.clicked.connect(lambda checked, idx=i: self._open_naming_regex(idx))
            row.addWidget(nm_cb)
            row.addWidget(nm_btn)
            # ── 原有按钮 ──
            sel_btn = QPushButton("选择"); sel_btn.setFixedSize(40, 22)
            sel_btn.clicked.connect(lambda checked, ent=e: self.sel_folder(ent))
            row.addWidget(sel_btn)
            open_btn = QPushButton("📂"); open_btn.setFixedSize(28, 22)
            open_btn.clicked.connect(lambda checked, ent=e: self.open_folder(ent))
            row.addWidget(open_btn)
            self.vid_open_btns.append(open_btn)
            # 路径变化时自动应用命名规则
            e.textChanged.connect(lambda text, idx=i: self._apply_naming_regex(idx, text))
            # ★ 路径变化时也触发自动关联（路径关键词识别）
            e.textChanged.connect(lambda text: self._auto_set_naming_by_resource() if hasattr(self, '_auto_set_naming_by_resource') else None)
            vf_layout.addLayout(row)
        L.addWidget(vf)

        # ---- 资源配置 ----
        rf = QGroupBox("🎵 资源配置")
        rf_layout = QVBoxLayout(rf)
        rf_layout.setSpacing(6)
        rf_layout.setContentsMargins(6, 12, 6, 6)

        def mk_res(lbl_text, var, mode_var, entry, cl, key):
            row = QHBoxLayout()
            cb = QCheckBox(lbl_text); cb.setFixedWidth(80); var.bind_widget(cb); row.addWidget(cb)
            row.addWidget(entry, 1); row.addWidget(cl)
            mode_combo = QComboBox(); mode_combo.addItems(["随机循环不重复","顺序循环不重复","智能均衡不重复"])
            mode_combo.setFixedWidth(120); mode_var.bind_widget(mode_combo); row.addWidget(mode_combo)
            sel_btn = QPushButton("选择"); sel_btn.setFixedSize(40, 22)
            sel_btn.clicked.connect(lambda checked, ent=entry: self.sel_folder(ent)); row.addWidget(sel_btn)
            open_btn = QPushButton("📂"); open_btn.setFixedSize(28, 22)
            open_btn.clicked.connect(lambda checked, ent=entry: self.open_folder(ent)); row.addWidget(open_btn)
            self.res_open_btns[key] = open_btn
            return row

        self.bgm_en = BooleanVar(); self.bgm_mode = StringVar(value="随机循环不重复")
        self.bgm_cl = QLabel("0 个"); self.bgm_cl.setFixedWidth(50)
        self.bgm_e = PathEntryWithDnD(count_label=self.bgm_cl, folder_type="video")
        self.bgm_db_var = StringVar(value="0")
        bgm_row = mk_res("背景音乐", self.bgm_en, self.bgm_mode, self.bgm_e, self.bgm_cl, "bgm")
        # 在BGM行开头插入dB控件
        db_lbl = QLabel("dB:"); db_lbl.setFixedWidth(22)
        db_e = QLineEdit(); db_e.setFixedWidth(40); db_e.setValidator(QDoubleValidator(-60.0, 20.0, 1, db_e)); db_e.setToolTip("BGM 音量调整: -60.0 ~ +20.0 (dB)"); self.bgm_db_var.bind_widget(db_e)
        bgm_row.insertWidget(1, db_lbl); bgm_row.insertWidget(2, db_e)
        rf_layout.addLayout(bgm_row)

        self.op_en = BooleanVar(); self.op_mode = StringVar(value="随机循环不重复")
        self.op_cl = QLabel("0 个"); self.op_cl.setFixedWidth(50)
        self.op_e = PathEntryWithDnD(count_label=self.op_cl, folder_type="video")
        rf_layout.addLayout(mk_res("片头视频", self.op_en, self.op_mode, self.op_e, self.op_cl, "opening"))

        self.ed_en = BooleanVar(); self.ed_mode = StringVar(value="随机循环不重复")
        self.ed_cl = QLabel("0 个"); self.ed_cl.setFixedWidth(50)
        self.ed_e = PathEntryWithDnD(count_label=self.ed_cl, folder_type="video")
        rf_layout.addLayout(mk_res("片尾视频", self.ed_en, self.ed_mode, self.ed_e, self.ed_cl, "ending"))

        # Stickers
        self.st_vars, self.st_modes, self.st_cls, self.st_es = [], [], [], []
        self.st_open_btns, self.st_alpha_vars = [], []
        for i in range(4):
            var = BooleanVar(); mode = StringVar(value="随机循环不重复")
            cl = QLabel("0 个"); cl.setFixedWidth(50)
            e = PathEntryWithDnD(count_label=cl, folder_type="image")
            alpha_var = StringVar(value="1.0")
            row = QHBoxLayout()
            cb = QCheckBox(f"贴纸{i+1}"); cb.setFixedWidth(65); var.bind_widget(cb); row.addWidget(cb)
            row.addWidget(QLabel("α:"))
            alpha_e = QLineEdit(); alpha_e.setFixedWidth(40); alpha_e.setValidator(QDoubleValidator(0.0, 1.0, 2, alpha_e)); alpha_e.setToolTip("贴纸透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)"); alpha_var.bind_widget(alpha_e); row.addWidget(alpha_e)
            row.addWidget(e, 1); row.addWidget(cl)
            mode_combo = QComboBox(); mode_combo.addItems(["随机循环不重复","顺序循环不重复","智能均衡不重复"])
            mode_combo.setFixedWidth(120); mode.bind_widget(mode_combo); row.addWidget(mode_combo)
            sel_btn = QPushButton("选择"); sel_btn.setFixedSize(40, 22)
            sel_btn.clicked.connect(lambda checked, ent=e: self.sel_folder(ent)); row.addWidget(sel_btn)
            open_btn = QPushButton("📂"); open_btn.setFixedSize(28, 22)
            open_btn.clicked.connect(lambda checked, ent=e: self.open_folder(ent)); row.addWidget(open_btn)
            rf_layout.addLayout(row)
            self.st_vars.append(var); self.st_modes.append(mode); self.st_cls.append(cl)
            self.st_es.append(e); self.st_open_btns.append(open_btn); self.st_alpha_vars.append(alpha_var)
        # 背景素材行
        bg_row = QHBoxLayout()
        self.bg_mat_en = BooleanVar(); bg_cb = QCheckBox("背景素材"); bg_cb.setFixedWidth(80); self.bg_mat_en.bind_widget(bg_cb); bg_row.addWidget(bg_cb)
        self.bg_mat_cl = QLabel("0 个"); self.bg_mat_cl.setFixedWidth(50)
        self.bg_mat_e = PathEntryWithDnD(count_label=self.bg_mat_cl, folder_type="image")
        bg_row.addWidget(self.bg_mat_e, 1); bg_row.addWidget(self.bg_mat_cl)
        self.bg_mat_mode = StringVar(value="随机循环不重复")
        bg_mode_combo = QComboBox(); bg_mode_combo.addItems(["随机循环不重复","顺序循环不重复","智能均衡不重复"])
        bg_mode_combo.setFixedWidth(120); self.bg_mat_mode.bind_widget(bg_mode_combo); bg_row.addWidget(bg_mode_combo)
        bg_sel = QPushButton("选择"); bg_sel.setFixedSize(40, 22)
        bg_sel.clicked.connect(lambda checked, ent=self.bg_mat_e: self.sel_folder(ent)); bg_row.addWidget(bg_sel)
        bg_open = QPushButton("📂"); bg_open.setFixedSize(28, 22)
        bg_open.clicked.connect(lambda checked, ent=self.bg_mat_e: self.open_folder(ent)); bg_row.addWidget(bg_open)
        self.res_open_btns["bg_material"] = bg_open
        rf_layout.addLayout(bg_row)
        L.addWidget(rf)

        # ---- 合成模式 & 项目配置 ----
        top_row = QHBoxLayout()
        mf = QGroupBox("⚡ 合成模式")
        mf_l = QVBoxLayout(mf)
        self.cm_var = StringVar(value="1.视频 (保留原声)【顺序最大组合】")
        cm_combo = QComboBox()
        cm_combo.addItems(["1.视频 (保留原声)【顺序最大组合】","2.视频 (保留原声)【乱序随机组合】"])
        self.cm_var.bind_widget(cm_combo)
        mf_l.addWidget(cm_combo)
        top_row.addWidget(mf)
        pf_outer = QGroupBox("📋 项目配置")
        pf_l = QHBoxLayout(pf_outer)
        self.preset_combo = QComboBox(); self.preset_combo.setEditable(False)
        self.preset_combo.activated.connect(self._on_preset_selected)
        pf_l.addWidget(self.preset_combo, 1)
        btn_add = QPushButton("+"); btn_add.setFixedSize(28, 22); btn_add.clicked.connect(self._save_current_as_preset); pf_l.addWidget(btn_add)
        btn_del = QPushButton("🗑️"); btn_del.setFixedSize(28, 22); btn_del.setProperty("cssClass", "secondary"); btn_del.clicked.connect(self._delete_selected_preset); pf_l.addWidget(btn_del)
        top_row.addWidget(pf_outer)
        L.addLayout(top_row)
        self._load_presets()

        # ---- 合成参数 ----
        pf = QGroupBox("🔧 合成参数")
        pf_l = QHBoxLayout(pf)
        pf_l.addWidget(QLabel("条数:"))
        self.cnt_var = StringVar(value="1"); cnt_e = QLineEdit(); cnt_e.setFixedWidth(40); cnt_e.setValidator(QIntValidator(1, 9999, cnt_e)); cnt_e.setToolTip("输出条数: 1 ~ 9999"); self.cnt_var.bind_widget(cnt_e); pf_l.addWidget(cnt_e)
        pf_l.addWidget(QLabel("分辨率:"))
        self.res_var = StringVar(value="1080x1920"); res_combo = QComboBox(); res_combo.addItems(["1080x1920","720x1280"]); self.res_var.bind_widget(res_combo); pf_l.addWidget(res_combo)
        pf_l.addWidget(QLabel("比特率:"))
        self.br_min = StringVar(value="4000"); br_min_e = QLineEdit(); br_min_e.setFixedWidth(50); br_min_e.setValidator(QIntValidator(100, 100000, br_min_e)); br_min_e.setToolTip("视频码率下限: 100 ~ 100000 (kbps)"); self.br_min.bind_widget(br_min_e); pf_l.addWidget(br_min_e)
        pf_l.addWidget(QLabel("-"))
        self.br_max = StringVar(value="6000"); br_max_e = QLineEdit(); br_max_e.setFixedWidth(50); br_max_e.setValidator(QIntValidator(100, 100000, br_max_e)); br_max_e.setToolTip("视频码率上限: 100 ~ 100000 (kbps)"); self.br_max.bind_widget(br_max_e); pf_l.addWidget(br_max_e)
        self.smart_br_en = BooleanVar()
        smart_cb = QCheckBox("智能码率"); self.smart_br_en.bind_widget(smart_cb)
        smart_cb.stateChanged.connect(self._on_smart_bitrate_toggle)
        pf_l.addWidget(smart_cb)
        self.br_min_widget = br_min_e; self.br_max_widget = br_max_e  # 保存引用
        self.nv_var = BooleanVar(value=self.nvidia.is_supported)
        nv_cb = QCheckBox("NVIDIA"); nv_cb.setEnabled(self.nvidia.is_supported); self.nv_var.bind_widget(nv_cb); pf_l.addWidget(nv_cb)
        self.gpu_mode_var = StringVar(value="GPU+CPU")
        self.gpu_mode_combo = QComboBox()
        # ★ 三选项带图标：显示文本含 emoji，userData 为纯文本值（用于逻辑判断）
        self.gpu_mode_combo.addItem("🟢 GPU+CPU", userData="GPU+CPU")
        self.gpu_mode_combo.addItem("⚡ GPU 加速", userData="GPU 加速")
        self.gpu_mode_combo.addItem("🔥 GPU 狂暴", userData="GPU 狂暴")
        self.gpu_mode_combo.setFixedWidth(115)
        self.gpu_mode_var.bind_widget(self.gpu_mode_combo)
        # ★ GPU 不支持时：⚡ 和 🔥 置灰（方案 C）
        if not self.nvidia.is_supported:
            _model = self.gpu_mode_combo.model()
            for _i in (1, 2):
                _item = _model.item(_i)
                if _item:
                    _item.setEnabled(False)
            # 强制选回 GPU+CPU
            self.gpu_mode_combo.setCurrentIndex(0)
        self.gpu_mode_combo.setEnabled(self.nvidia.is_supported)
        nv_cb.stateChanged.connect(lambda s: self.gpu_mode_combo.setEnabled(bool(s) and self.nvidia.is_supported))
        pf_l.addWidget(self.gpu_mode_combo)
        pf_l.addWidget(QLabel("线程:"))
        self._cpu_count = os.cpu_count() or 8
        self.th_var = StringVar(value="3")
        th_sb = QSpinBox(); th_sb.setMinimum(1); th_sb.setMaximum(self._cpu_count)
        th_sb.setFixedWidth(75); th_sb.setValue(3)
        # ★ 不设任何 inline stylesheet，走全局主题 QSS 的默认样式
        #   如需调整边框，请修改 get_stylesheet_for_theme() 里的 QSpinBox 规则
        self.th_var.bind_widget(th_sb); pf_l.addWidget(th_sb)
        self._th_sb = th_sb
        # ★ 软回弹：用户手动输入超限值后按回车/失焦时回弹并提示
        def _on_thread_editing_finished():
            val = th_sb.value()
            if val > self._cpu_count:
                self.log(f"⚠️ 线程数 {val} 超过 CPU 核心数 {self._cpu_count}，已自动回弹为 {self._cpu_count}")
                th_sb.setValue(self._cpu_count)
        th_sb.editingFinished.connect(_on_thread_editing_finished)
        # ★ 实时保护：valueChanged 时也检查（覆盖程序内部 setValue 场景）
        def _on_thread_value_changed(v):
            if v > self._cpu_count:
                QTimer.singleShot(0, lambda: th_sb.setValue(self._cpu_count))
                self.log(f"⚠️ 线程数 {v} 超过 CPU 核心数 {self._cpu_count}，已自动回弹为 {self._cpu_count}")
            # ★ 动态线程调整：运行中实时调整并发数
            if hasattr(self, '_dynamic_sem') and self._dynamic_sem is not None and self.is_running:
                new_limit = max(1, min(v, self._cpu_count))
                old_active = self._dynamic_sem.active_count
                self._dynamic_sem.set_limit(new_limit)
                self.max_threads = new_limit
                if new_limit > old_active:
                    self.log(f"🔧 线程数动态调整 → {new_limit}（增加立即生效，当前活跃: {old_active}）")
                elif new_limit < old_active:
                    self.log(f"🔧 线程数动态调整 → {new_limit}（等待当前 {old_active} 个任务逐步完成后收缩）")
                else:
                    self.log(f"🔧 线程数动态调整 → {new_limit}（当前活跃: {old_active}）")
            self._update_core_usage_label()
        th_sb.valueChanged.connect(_on_thread_value_changed)
        # ★ 核心占用标签：保留对象供 _update_core_usage_label 兼容调用，但隐藏不显示
        self._core_usage_lbl = QLabel("")
        self._core_usage_lbl.setVisible(False)
        pf_l.addWidget(self._core_usage_lbl)
        # ★ 线程框 tooltip：一次性讲清三个模式的线程调度逻辑
        self._th_sb.setToolTip(
            "<b>并发任务数</b>：同时运行几个 FFmpeg 进程<br><br>"
            "<b>🟢 GPU+CPU 模式</b><br>"
            "• 不限制每任务线程，FFmpeg 自行调度<br>"
            "• 最稳定，CPU 滤镜兼容性最好<br>"
            "• 高并发可能卡住系统，建议按 CPU 核数酌情降并发<br><br>"
            "<b>⚡ GPU 加速模式</b><br>"
            "• 每个 FFmpeg 固定使用 N 核（高级设置·性能组，默认 3）<br>"
            "• 总占用 ≈ 并发数 × N<br>"
            "• 超过 CPU 核数时可能争抢，请自行评估<br><br>"
            "<b>🔥 GPU 狂暴模式</b><br>"
            "• 不限制线程，FFmpeg 榨满 CPU + GPU<br>"
            "• 单任务最快；多并发会挤爆显存<br>"
            "• 建议 4070 / 5070 及以上显卡单并发使用"
        )
        # ★ 线程数变化时实时更新核心占用标签（GPU模式变化也触发）
        self.gpu_mode_combo.currentIndexChanged.connect(lambda _: self._update_core_usage_label())
        pf_l.addStretch()
        L.addWidget(pf)

        # ---- 视频处理参数 ----
        vpf = QGroupBox("🎬 视频处理参数")
        vpf_l = QVBoxLayout(vpf)
        vpf_l.setSpacing(6)
        vpf_l.setContentsMargins(6, 12, 6, 6)
        # Row1 - 变速
        r1 = QHBoxLayout()
        self.sp_en = BooleanVar(); cb = QCheckBox("视频变速"); self.sp_en.bind_widget(cb); r1.addWidget(cb)
        r1.addWidget(QLabel("范围:"))
        self.sp_min = StringVar(value="0.95"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QDoubleValidator(0.5, 2.0, 3, e)); e.setToolTip("变速范围: 0.5 ~ 2.0 (倍速)"); self.sp_min.bind_widget(e); r1.addWidget(e)
        r1.addWidget(QLabel("-"))
        self.sp_max = StringVar(value="1.1"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QDoubleValidator(0.5, 2.0, 3, e)); e.setToolTip("变速范围: 0.5 ~ 2.0 (倍速)"); self.sp_max.bind_widget(e); r1.addWidget(e)
        self.sp_keep = BooleanVar(); cb = QCheckBox("同步变调"); self.sp_keep.bind_widget(cb); r1.addWidget(cb)
        self.pre_en = BooleanVar(); cb = QCheckBox("前置编码"); self.pre_en.bind_widget(cb); r1.addWidget(cb)
        r1.addWidget(QLabel("比特率:"))
        self.pre_br_var = StringVar(value="6000"); e = QLineEdit(); e.setFixedWidth(50); e.setValidator(QIntValidator(100, 100000, e)); e.setToolTip("预编码码率: 100 ~ 100000 (kbps)"); self.pre_br_var.bind_widget(e); r1.addWidget(e)
        r1.addWidget(QLabel("k"))
        r1.addStretch()
        vpf_l.addLayout(r1)
        # Row2
        r2 = QHBoxLayout()
        self.dr_en = BooleanVar(); cb = QCheckBox("视频抽帧"); self.dr_en.bind_widget(cb); r2.addWidget(cb)
        r2.addWidget(QLabel("步长:"))
        self.dr_min = StringVar(value="40"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(2, 9999, e)); e.setToolTip("抽帧间隔下限: 2 ~ 9999\n含义: 每 N 帧抽一帧丢弃, 比如 40 表示每 40 帧抽走 1 帧\nN 越小丢得越多, N=2 几乎一半被丢"); self.dr_min.bind_widget(e); r2.addWidget(e)
        r2.addWidget(QLabel("-"))
        self.dr_max = StringVar(value="50"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(2, 9999, e)); e.setToolTip("抽帧间隔上限: 2 ~ 9999\n含义: 每 N 帧抽一帧丢弃, 实际间隔在 [下限, 上限] 之间随机"); self.dr_max.bind_widget(e); r2.addWidget(e)
        lbl = QLabel("抽一帧"); lbl.setStyleSheet("color: gray;"); r2.addWidget(lbl); r2.addStretch()
        vpf_l.addLayout(r2)
        # Row3
        r3 = QHBoxLayout()
        self.fp_en = BooleanVar(); cb = QCheckBox("视频帧率"); self.fp_en.bind_widget(cb); r3.addWidget(cb)
        r3.addWidget(QLabel("范围:"))
        self.fp_min = StringVar(value="25"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 240, e)); e.setToolTip("目标帧率: 1 ~ 240 (fps)"); self.fp_min.bind_widget(e); r3.addWidget(e)
        r3.addWidget(QLabel("-"))
        self.fp_max = StringVar(value="40"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 240, e)); e.setToolTip("目标帧率: 1 ~ 240 (fps)"); self.fp_max.bind_widget(e); r3.addWidget(e)
        r3.addStretch()
        vpf_l.addLayout(r3)
        # Row4 - 缩放 + 模糊 + 旋转
        r4 = QHBoxLayout()
        self.zm_en = BooleanVar(); cb = QCheckBox("视频缩放"); self.zm_en.bind_widget(cb); r4.addWidget(cb)
        r4.addWidget(QLabel("比例(%):"))
        self.zm_sc = StringVar(value="100"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(10, 500, e)); e.setToolTip("缩放比例: 10 ~ 500 (%)"); self.zm_sc.bind_widget(e); r4.addWidget(e)
        # 背景模糊
        self.blur_en = BooleanVar(); cb = QCheckBox("背景模糊"); self.blur_en.bind_widget(cb); r4.addWidget(cb)
        r4.addWidget(QLabel("模糊度:"))
        self.blur_str = StringVar(value="20"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 100, e)); e.setToolTip("模糊强度: 1 ~ 100 (越大越模糊, >50 会明显变慢)"); self.blur_str.bind_widget(e); r4.addWidget(e)
        # 旋转
        self.rot_en = BooleanVar(); cb = QCheckBox("旋转视频"); self.rot_en.bind_widget(cb); r4.addWidget(cb)
        r4.addWidget(QLabel("角度:"))
        self.rot_ang = StringVar(value="0"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QDoubleValidator(-360.0, 360.0, 2, e)); e.setToolTip("旋转角度: -360 ~ 360 (度)"); self.rot_ang.bind_widget(e); r4.addWidget(e)
        r4.addStretch()
        vpf_l.addLayout(r4)
        # Row5 border
        r5 = QHBoxLayout()
        self.bd_en = BooleanVar(); cb = QCheckBox("边框"); self.bd_en.bind_widget(cb); r5.addWidget(cb)
        self.bd_color = "#000000"
        self.bd_btn = QPushButton()
        self.bd_btn.setCursor(Qt.PointingHandCursor)
        self.bd_btn.setStyleSheet(_color_btn_ss(self.bd_color))
        self.bd_btn.clicked.connect(lambda: self.pick_color("border")); r5.addWidget(self.bd_btn)
        self.bd_rand = BooleanVar(); bd_rand_cb = QCheckBox("随机"); self.bd_rand.bind_widget(bd_rand_cb)
        bd_rand_cb.stateChanged.connect(lambda s: self.bd_btn.setEnabled(not bool(s))); r5.addWidget(bd_rand_cb)
        r5.addWidget(QLabel("宽:"))
        self.bd_w = StringVar(value="20"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 500, e)); e.setToolTip("边框宽度: 1 ~ 500 (像素)"); self.bd_w.bind_widget(e); r5.addWidget(e)
        r5.addWidget(QLabel("透明:"))
        self.bd_a = StringVar(value="1.00"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QDoubleValidator(0.0, 1.0, 2, e)); e.setToolTip("边框透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)"); self.bd_a.bind_widget(e); r5.addWidget(e)
        self.bd_s = StringVar(value="四周"); bd_combo = QComboBox(); bd_combo.addItems(["四周","上下","左右"]); bd_combo.setFixedWidth(80); self.bd_s.bind_widget(bd_combo); r5.addWidget(bd_combo)
        r5.addStretch()
        vpf_l.addLayout(r5)
        # Row6 grid
        r6 = QHBoxLayout()
        self.gr_en = BooleanVar(); cb = QCheckBox("网格"); self.gr_en.bind_widget(cb); r6.addWidget(cb)
        self.gr_color = "#FFFFFF"
        self.gr_btn = QPushButton()
        self.gr_btn.setCursor(Qt.PointingHandCursor)
        self.gr_btn.setStyleSheet(_color_btn_ss(self.gr_color))
        self.gr_btn.clicked.connect(lambda: self.pick_color("grid")); r6.addWidget(self.gr_btn)
        self.gr_rand = BooleanVar(); gr_rand_cb = QCheckBox("随机"); self.gr_rand.bind_widget(gr_rand_cb)
        gr_rand_cb.stateChanged.connect(lambda s: self.gr_btn.setEnabled(not bool(s))); r6.addWidget(gr_rand_cb)
        r6.addWidget(QLabel("W:H:"))
        self.gr_w = StringVar(value="100"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 2000, e)); e.setToolTip("网格单元宽度: 1 ~ 2000 (像素)"); self.gr_w.bind_widget(e); r6.addWidget(e)
        r6.addWidget(QLabel(":"))
        self.gr_h = StringVar(value="100"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 2000, e)); e.setToolTip("网格单元高度: 1 ~ 2000 (像素)"); self.gr_h.bind_widget(e); r6.addWidget(e)
        r6.addWidget(QLabel("线:"))
        self.gr_th = StringVar(value="2"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QIntValidator(1, 100, e)); e.setToolTip("网格线宽: 1 ~ 100 (像素)"); self.gr_th.bind_widget(e); r6.addWidget(e)
        r6.addWidget(QLabel("透明:"))
        self.gr_a = StringVar(value="0.50"); e = QLineEdit(); e.setFixedWidth(40); e.setValidator(QDoubleValidator(0.0, 1.0, 2, e)); e.setToolTip("网格透明度: 0.0 ~ 1.0 (0=完全透明, 1=不透明)"); self.gr_a.bind_widget(e); r6.addWidget(e)
        preview_btn = QPushButton("👁 预览"); preview_btn.setFixedSize(60, 22)
        preview_btn.setToolTip("预览当前视频处理参数效果(3秒)")
        preview_btn.clicked.connect(self._generate_effect_preview)
        r6.addStretch()
        # 🎨 变体参数按钮（预览按钮左边）
        _variant_btn = QPushButton("🎨 变体参数")
        _variant_btn.setFixedSize(90, 22)
        _variant_btn.setToolTip("打开变体增强配置窗口（合成后就地处理原视频）")
        _variant_btn.clicked.connect(self._open_variant_dialog_for_ui)
        r6.addWidget(_variant_btn)
        r6.addWidget(preview_btn)
        vpf_l.addLayout(r6)
        L.addWidget(vpf)

        # ---- 输出配置 ----
        of = QGroupBox("📁 输出配置")
        of_l = QHBoxLayout(of)
        self.out_e = PathEntryWithDnD(folder_type="video")
        of_l.addWidget(self.out_e, 1)
        sel_btn = QPushButton("选择"); sel_btn.setFixedSize(40, 22); sel_btn.clicked.connect(lambda: self.sel_folder(self.out_e)); of_l.addWidget(sel_btn)
        open_btn = QPushButton("📂"); open_btn.setFixedSize(28, 22); open_btn.clicked.connect(lambda: self.open_folder(self.out_e)); of_l.addWidget(open_btn)
        L.addWidget(of)

        # ---- 命名模块 ----
        naming_frame = QGroupBox("✏️ 命名模块")
        naming_layout = QVBoxLayout(naming_frame)
        nm_row = QHBoxLayout()
        nm_row.setSpacing(6)
        nm_row.addWidget(QLabel("主命名:"))
        self.nm_var = StringVar(value="output")
        self.main_name_entry = QComboBox(); self.main_name_entry.setEditable(True)
        self.nm_var.bind_widget(self.main_name_entry)
        main_history = self.naming_history.get('main_names', [])
        self.main_name_entry.addItems(main_history)
        if main_history: self.nm_var.set(main_history[-1])
        nm_row.addWidget(self.main_name_entry, 1)
        add_module_btn = QPushButton("+"); add_module_btn.setFixedSize(28, 22)
        add_module_btn.clicked.connect(self.add_naming_module); nm_row.addWidget(add_module_btn)
        nm_row.addWidget(QLabel("分隔符:"))
        self.separator_var = StringVar(value="~")
        sep_combo = QComboBox(); sep_combo.addItems(["~", "-", ".", " ", "无"]); sep_combo.setFixedWidth(60)
        self.separator_var.bind_widget(sep_combo)
        sep_combo.currentIndexChanged.connect(lambda: self.update_main_name_from_modules())
        nm_row.addWidget(sep_combo)
        naming_layout.addLayout(nm_row)
        self.modules_container = QWidget()
        self.modules_layout = QVBoxLayout(self.modules_container)
        self.modules_layout.setContentsMargins(0, 0, 0, 0)
        self.modules_layout.setSpacing(4)
        naming_layout.addWidget(self.modules_container)
        self.module_rows = []
        for i in range(7): self.add_naming_module()
        left_container_layout.addWidget(naming_frame)  # ✅ 命名模块固定在左侧底部，与缓存管理对齐

        # ★ #8 命名模块自动关联：片头/片尾勾选变化时自动更新命名模块
        try:
            if self.op_en._widget:
                self.op_en._widget.stateChanged.connect(lambda _: self._auto_set_naming_by_resource())
            if self.ed_en._widget:
                self.ed_en._widget.stateChanged.connect(lambda _: self._auto_set_naming_by_resource())
        except Exception:
            pass

        # ===== RIGHT PANEL =====
        right_widget = QWidget()
        R = QVBoxLayout(right_widget)
        R.setSpacing(6)
        R.setContentsMargins(2, 2, 2, 2)
        splitter.addWidget(right_widget)

        # ---- 队列 ----
        qf = QGroupBox("📋 任务队列")
        qf_l = QVBoxLayout(qf)
        qf_l.setSpacing(4)
        qf_l.setContentsMargins(6, 12, 6, 6)
        self.qlb = CompatTreeWidget()
        self.qlb.setMinimumHeight(250)
        self.qlb.customContextMenuRequested.connect(self._show_q_menu_at)
        self.qlb.set_drag_callback(self._on_queue_drag_drop)
        qf_l.addWidget(self.qlb, 1)
        # ★ 需求3: 把 tip 包到 HBox 里,右侧追加"已选 N / 共 M"实时显示
        _tip_row = QHBoxLayout()
        _tip_row.setContentsMargins(0, 0, 0, 0)
        _tip_row.setSpacing(8)
        tip_lbl = QLabel("💡 Ctrl/Shift 多选 | 右键更多操作")
        tip_lbl.setStyleSheet("color: gray; font-size: 10px;")
        _tip_row.addWidget(tip_lbl)
        _tip_row.addStretch(1)
        self._queue_sel_lbl = QLabel("")
        self._queue_sel_lbl.setStyleSheet("color: #2d8cf0; font-size: 10px; font-weight: bold;")
        _tip_row.addWidget(self._queue_sel_lbl)
        qf_l.addLayout(_tip_row)
        # 绑定选择变化信号 → 实时更新计数
        try:
            self.qlb.itemSelectionChanged.connect(self._update_queue_sel_count)
            QTimer.singleShot(0, self._update_queue_sel_count)
        except Exception:
            pass
        # Queue buttons
        qb = QHBoxLayout()
        for txt, cmd in [("加入队列", self.add_task), ("复制选中", self.duplicate_task),
                         ("编辑队列", self.edit_task), ("删除队列", self.del_task),
                         ("清空队列", self.clear_task), ("导出队列", self.exp_q), ("导入队列", self.imp_q)]:
            b = QPushButton(txt); b.setFixedHeight(24); b.clicked.connect(cmd); qb.addWidget(b)
        qf_l.addLayout(qb)
        mb = QHBoxLayout()
        for txt, cmd in [("⬆️ 上移", self.move_task_up), ("⬇️ 下移", self.move_task_down),
                         ("📌 置顶选中", self.pin_task_to_top),
                         ("🔄 重置选中", self.reset_selected_queue_status),
                         ("🔄 重置全部", self.reset_queue_status)]:
            b = QPushButton(txt); b.setFixedHeight(24); b.clicked.connect(cmd); mb.addWidget(b)
        qf_l.addLayout(mb)
        R.addWidget(qf, 3)  # 任务队列占更多空间

        # Right-click menu (按功能分组)
        self.q_menu = QMenu(self)
        self.q_menu.setStyleSheet("QMenu::item { padding: 5px 20px 5px 12px; }")
        # ★ 运行中需禁用的 actions 集合（会修改队列的操作）
        self._q_menu_running_disabled = []
        # ── 队列操作 ──
        _a = self.q_menu.addAction("⬆️  上移选中项"); _a.triggered.connect(self.move_task_up); self._q_menu_running_disabled.append(_a)
        _a = self.q_menu.addAction("⬇️  下移选中项"); _a.triggered.connect(self.move_task_down); self._q_menu_running_disabled.append(_a)
        _a = self.q_menu.addAction("📌  置顶选中项"); _a.triggered.connect(self.pin_task_to_top); self._q_menu_running_disabled.append(_a)
        self.q_menu.addSeparator()
        # ── 编辑 ──
        _a = self.q_menu.addAction("✏️  编辑队列"); _a.triggered.connect(self.edit_task); self._q_menu_running_disabled.append(_a)
        _a = self.q_menu.addAction("📋  复制选中"); _a.triggered.connect(self.duplicate_task); self._q_menu_running_disabled.append(_a)
        _a = self.q_menu.addAction("📝  批量修改（命名/路径）"); _a.triggered.connect(self._batch_rename_and_path); self._q_menu_running_disabled.append(_a)
        _a = self.q_menu.addAction("⚙️  批量参数修改"); _a.triggered.connect(self._batch_modify_params); self._q_menu_running_disabled.append(_a)
        self.q_menu.addSeparator()
        # ── 查看（始终可用）──
        self.q_menu.addAction("▶️  预览输出视频").triggered.connect(self._preview_output_video)
        self.q_menu.addAction("📁  打开输出文件夹").triggered.connect(self._open_output_folder)
        self.q_menu.addAction("📍  定位输出文件").triggered.connect(self._locate_output_file)
        self.q_menu.addAction("🔍  参数差异对比").triggered.connect(self._compare_task_params)
        self.q_menu.addSeparator()
        # ── 状态 ──
        self.q_menu.addAction("🔁  重试失败任务").triggered.connect(self._retry_failed_tasks)  # 始终可用
        _a = self.q_menu.addAction("🔄  重置选中状态"); _a.triggered.connect(self.reset_selected_queue_status); self._q_menu_running_disabled.append(_a)
        # #9 跳过/取消跳过（始终可用）
        self.q_menu.addAction("⏭️  跳过此任务").triggered.connect(self._toggle_skip_task)
        tag_menu = self.q_menu.addMenu("🏷️  颜色标签")
        self._q_menu_running_disabled.append(tag_menu.menuAction())
        for _tn, _tv in [("🔴  红色","red"),("🟠  橙色","orange"),("🟡  黄色","yellow"),("🟢  绿色","green"),
            ("🔵  蓝色","blue"),("🟣  紫色","purple"),("🩷  粉色","pink"),("🤎  棕色","brown"),
            ("⬛  黑色","black"),("⚪  灰色","gray"),("🩵  青色","cyan"),("⬜  清除","")]:
            _act = tag_menu.addAction(_tn); _act.triggered.connect(lambda c, v=_tv: self._set_color_tag(v))
        self.q_menu.addSeparator()
        # #13 重置列宽（始终可用，不影响队列数据）
        self.q_menu.addAction("🔄  重置列宽").triggered.connect(lambda: self.qlb.reset_all_column_widths())
        self.q_menu.addSeparator()
        # ── 删除（始终在最底部） ──
        _a = self.q_menu.addAction("🗑️  删除选中队列"); _a.triggered.connect(self.del_task); self._q_menu_running_disabled.append(_a)
        # 双击编辑
        self.qlb.itemDoubleClicked.connect(self._on_queue_double_click)

        # ---- 日志 ----
        lf = QGroupBox("📝 日志")
        lf_l = QVBoxLayout(lf)
        lf_l.setSpacing(4)
        lf_l.setContentsMargins(6, 12, 6, 6)
        self.log_txt = QTextEdit()
        self.log_txt.setReadOnly(True)
        self.log_txt.setMinimumHeight(80)
        self.log_txt.setContextMenuPolicy(Qt.CustomContextMenu)
        self.log_txt.customContextMenuRequested.connect(self._log_context_menu)
        lf_l.addWidget(self.log_txt)
        R.addWidget(lf, 2)  # 日志框占较少空间，让缓存管理贴近底部

        # ---- 缓存管理 ----
        cache_frame = QGroupBox("💾 缓存管理")
        cache_l = QHBoxLayout(cache_frame)
        self.auto_clean_var = BooleanVar(value=True)
        ac_cb = QCheckBox("退出时自动删除临时文件"); self.auto_clean_var.bind_widget(ac_cb); cache_l.addWidget(ac_cb, 1)
        hist_btn = QPushButton("📊 历史"); hist_btn.setFixedSize(60, 26)
        hist_btn.clicked.connect(self._show_history)
        # ✅ 预览时长设置
        prev_lbl = QLabel("预览(秒):"); prev_lbl.setStyleSheet("font-size: 11px;")
        cache_l.addWidget(prev_lbl)
        self.preview_duration_spin = QSpinBox(); self.preview_duration_spin.setRange(3, 120)
        self.preview_duration_spin.setValue(20); self.preview_duration_spin.setMinimumWidth(55); self.preview_duration_spin.setFixedHeight(26)
        cache_l.addWidget(self.preview_duration_spin)
        cache_l.addWidget(hist_btn)
        # ★ 缓存模式下拉框
        self.cache_mode_combo = QComboBox()
        self.cache_mode_combo.addItems(["自动缓存", "强制缓存", "不缓存"])
        self.cache_mode_combo.setFixedWidth(85); self.cache_mode_combo.setFixedHeight(26)
        self.cache_mode_combo.setToolTip(
            "自动缓存：本地素材直接读取,网络/NAS素材缓存到本地\n"
            "强制缓存：所有素材都复制到本地缓存后再合成\n"
            "不缓存：所有素材直接从原路径读取(节省硬盘空间)"
        )
        self.cache_mode_combo.currentTextChanged.connect(self._on_cache_mode_changed)
        cache_l.addWidget(self.cache_mode_combo)
        clean_btn = QPushButton("🧹 立即清理"); clean_btn.setProperty("cssClass", "warning"); clean_btn.setFixedSize(95, 26)
        clean_btn.clicked.connect(lambda: (self.fetcher.clean_cache(), self.log("🧹 缓存清理完成"))); cache_l.addWidget(clean_btn)
        R.addWidget(cache_frame)

        # ===== BOTTOM BAR =====
        bottom = QHBoxLayout()
        bottom.setContentsMargins(4, 0, 4, 0)
        self.start_btn = QPushButton("🚀 开始合成"); self.start_btn.setProperty("cssClass", "success")
        self.start_btn.setFixedSize(110, 30)
        self.start_btn.setStyleSheet(
            "QPushButton { background-color: #28a745; color: #ffffff; font-size: 13px; font-weight: bold;"
            "  border: none; border-radius: 4px; padding: 0px; text-align: center; }"
            "QPushButton:hover { background-color: #218838; }"
            "QPushButton:disabled { background-color: #1a4028; color: #487850; }"
        )
        self.start_btn.clicked.connect(self.start_synthesis); bottom.addWidget(self.start_btn)
        self.stop_btn = QPushButton("⏹ 停止"); self.stop_btn.setProperty("cssClass", "danger")
        self.stop_btn.setFixedSize(70, 30); self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet(
            "QPushButton { background-color: #dc3545; color: #ffffff; font-size: 13px;"
            "  border: none; border-radius: 4px; padding: 0px; text-align: center; }"
            "QPushButton:hover { background-color: #c82333; }"
            "QPushButton:disabled { background-color: #5a2028; color: #884048; }"
        )
        self.stop_btn.clicked.connect(self.stop_synthesis); bottom.addWidget(self.stop_btn)
        self.prog_var = DoubleVar()
        self.progress_bar = QProgressBar(); self.progress_bar.setMinimumHeight(16)
        self.progress_bar.setValue(0); self.progress_bar.setFormat("%p%")
        bottom.addWidget(self.progress_bar, 1)
        self.stat_lbl = QLabel("就绪")
        self.stat_lbl.setStyleSheet("color: #28a745; font-size: 12px; font-weight: bold;")
        bottom.addWidget(self.stat_lbl)
        
        # ★ "更多功能"下拉按钮
        bottom.addSpacing(10)
        self.more_btn = QPushButton("📦 更多功能")
        self.more_btn.setFixedHeight(26)
        self.more_btn.setStyleSheet("font-size: 11px; padding: 0 8px 0 4px;")
        _more_menu = QMenu(self)
        _act_rotator = _more_menu.addAction("🔄 批量旋转")
        _act_rotator.triggered.connect(self._open_video_rotator)
        _act_batch_tools = _more_menu.addAction("📂 批量分类")
        _act_variant = _more_menu.addAction("🎨 视频变体增强")
        _act_variant.triggered.connect(self._open_video_variant_tools)
        _act_batch_tools.triggered.connect(self._open_batch_file_tools)
        _more_menu.addSeparator()
        _act_voice_clone = _more_menu.addAction("🎤 语音克隆")
        _act_voice_clone.triggered.connect(self._open_voice_clone)
        _act_adv_settings = _more_menu.addAction("⚙️ 高级设置")
        _act_adv_settings.triggered.connect(self._open_advanced_settings)
        _more_menu.addSeparator()
        _act_about = _more_menu.addAction("ℹ️ 关于")
        _act_about.triggered.connect(self._show_about_dialog)
        self.more_btn.setMenu(_more_menu)
        bottom.addWidget(self.more_btn)
        
        # 主题切换下拉框
        bottom.addSpacing(10)
        theme_label = QLabel("🎨 主题:")
        theme_label.setStyleSheet("font-size: 11px;")
        bottom.addWidget(theme_label)
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["深色模式", "浅色模式", "跟随系统"])
        self.theme_combo.setFixedWidth(100)
        self.theme_combo.setFixedHeight(26)
        self._theme_key_map = {"深色模式": "dark", "浅色模式": "light", "跟随系统": "system"}
        self._theme_label_map = {"dark": "深色模式", "light": "浅色模式", "system": "跟随系统"}
        self.theme_combo.currentTextChanged.connect(self._on_theme_combo_changed)
        bottom.addWidget(self.theme_combo)
        main_layout.addLayout(bottom)

        splitter.setSizes([660, 440])

    def _show_q_menu_at(self, pos):
        # ★ 运行中：禁用会修改队列的项，但保留查看类操作（打开文件夹等）
        _running = self.is_running
        for _a in getattr(self, '_q_menu_running_disabled', []):
            try:
                _a.setEnabled(not _running)
            except Exception:
                pass
        item = self.qlb.itemAt(pos)
        if item:
            row = self.qlb.indexOfTopLevelItem(item)
            if row >= 0 and row not in self.qlb.curselection():
                self.qlb.clearSelection()
                item.setSelected(True)
        self.q_menu.exec(self.qlb.mapToGlobal(pos))

    # ========== 命名模块方法 ==========
    def initialize_naming_modules(self):
        """初始化命名模块系统"""
        # 创建命名模块历史记录存储
        self.naming_history_file = get_app_data_path("naming_history.json")
        self.load_naming_history()
        
        # 初始化模块历史记录
        for i in range(7):
            self.module_history[i] = self.naming_history.get(f'module_{i}', [])
        
        # 【新增代码】初始化主命名下拉框的历史记录
        # 确保 main_name_entry 已经被创建且是 Combobox 类型
        if hasattr(self, 'main_name_entry') and isinstance(self.main_name_entry, QComboBox):
            main_history = self.naming_history.get('main_names', [])
            self.main_name_entry.clear(); self.main_name_entry.addItems(list(main_history))
            
            # 如果有历史记录，默认选中最近的一条（列表第一个）
            if main_history:
                self.nm_var.set(main_history[0])

    def load_naming_history(self):
        """加载命名历史记录"""
        try:
            if os.path.exists(self.naming_history_file):
                with open(self.naming_history_file, 'r', encoding='utf-8') as f:
                    self.naming_history = json.load(f)
            else:
                self.naming_history = {}
        except Exception as e:
            logger.warning(f"加载命名历史失败: {e}")
            self.naming_history = {}

    def save_naming_history(self):
        """保存命名历史记录到文件 (仅同步内存数据到磁盘)"""
        try:
            # 1. 保存模块预设 (直接同步内存中的 module_history 到字典)
            for i in range(self.max_modules): # 遍历可能的最大模块数，或者 len(self.module_comboboxes)
                # 获取内存中的列表，过滤空值
                hist_list = self.module_history.get(i, [])
                clean_list = [x for x in hist_list if x.strip()]
                if clean_list:
                    self.naming_history[f'module_{i}'] = clean_list
                elif f'module_{i}' in self.naming_history:
                    # 如果内存为空但文件里有，也更新为空（可选）
                    del self.naming_history[f'module_{i}']
            
            # 2. 保存主命名历史 (保持原有逻辑，因为主命名框还是自动记录)
            current_main_name = self.nm_var.get().strip()
            if current_main_name:
                if 'main_names' not in self.naming_history:
                    self.naming_history['main_names'] = []
                
                # 去重并置顶
                if current_main_name in self.naming_history['main_names']:
                    self.naming_history['main_names'].remove(current_main_name)
                self.naming_history['main_names'].insert(0, current_main_name)
                
                # 限制数量 (主历史保留多一点，比如 20 条)
                if len(self.naming_history['main_names']) > 20:
                    self.naming_history['main_names'] = self.naming_history['main_names'][:20]
            
            # 3. 写入文件
            with open(self.naming_history_file, 'w', encoding='utf-8') as f:
                json.dump(self.naming_history, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            err_msg = f"保存命名历史失败: {e}"
            if 'logger' in globals():
                logger.error(err_msg)
            else:
                print(err_msg)
            # 可选：在界面日志显示错误
            if hasattr(self, 'log'):
                self.log(f"❌ {err_msg}")

    def update_main_name_from_modules(self):
        """从模块输入框更新主命名框"""
        module_values = []
        for combo in self.module_comboboxes:
            value = combo.currentText().strip()
            if value:
                module_values.append(value)
        
        # 用下划线连接所有模块值
        separator = self.separator_var.get() if hasattr(self, 'separator_var') else "_"
        main_name = separator.join(module_values) if module_values else "output"
        self.nm_var.set(main_name)

    def _auto_set_naming_by_resource(self):
        """★ #8 命名模块自动关联：片头/片尾 + 路径关键词（各自独立开关）"""
        try:
            cfg = self.cfg.config

            # ── 功能1：片头/片尾勾选 → 自动设置命名模块 ──
            if cfg.get("adv_auto_naming_enabled", False):
                mod_idx = int(cfg.get("adv_auto_naming_module_idx", 1)) - 1
                kw_opening = str(cfg.get("adv_auto_naming_opening_kw", "片头"))
                kw_ending = str(cfg.get("adv_auto_naming_ending_kw", "数字人"))
                priority = str(cfg.get("adv_auto_naming_priority", "片头优先"))

                if hasattr(self, 'module_comboboxes') and 0 <= mod_idx < len(self.module_comboboxes):
                    combo = self.module_comboboxes[mod_idx]
                    op_on = self.op_en.get()
                    ed_on = self.ed_en.get()

                    if op_on and ed_on:
                        keyword = kw_opening if priority == "片头优先" else kw_ending
                    elif op_on:
                        keyword = kw_opening
                    elif ed_on:
                        keyword = kw_ending
                    else:
                        keyword = ""
                    combo.setCurrentText(keyword)

            # ── 功能2：路径关键词识别 → 自动设置命名模块（独立开关）──
            if cfg.get("adv_auto_naming_path_enabled", False):
                path_rules_str = str(cfg.get("adv_auto_naming_path_rules", "")).strip()
                path_mod_idx = int(cfg.get("adv_auto_naming_path_module_idx", 2)) - 1
                path_default = str(cfg.get("adv_auto_naming_path_default", "精剪批量")).strip()
                if hasattr(self, 'module_comboboxes') and 0 <= path_mod_idx < len(self.module_comboboxes):
                    seg_path = ""
                    if hasattr(self, 'vid_vars') and hasattr(self, 'vid_entries'):
                        for _si in range(6):
                            if self.vid_vars[_si].get() and self.vid_entries[_si].get().strip():
                                seg_path = self.vid_entries[_si].get().strip()
                                break
                    if seg_path:
                        last_dir = os.path.basename(seg_path.rstrip("/\\"))
                        _path_matched = False
                        if path_rules_str:
                            for _rule_line in path_rules_str.split("\n"):
                                _rule_line = _rule_line.strip()
                                if "=" in _rule_line:
                                    _pk, _pv = _rule_line.split("=", 1)
                                    if _pk.strip() and _pk.strip() in last_dir:
                                        self.module_comboboxes[path_mod_idx].setCurrentText(_pv.strip())
                                        _path_matched = True
                                        break
                        if not _path_matched:
                            # ★ 无匹配 → 填入默认值（而非清空）
                            self.module_comboboxes[path_mod_idx].setCurrentText(path_default)

            # 触发主命名框更新
            self.update_main_name_from_modules()
        except Exception:
            pass

    def _compute_task_naming(self, task_opening_enabled, task_ending_enabled, seg_path):
        """★ 为自动队列计算命名：基于任务属性应用高级设置的命名关联逻辑
        返回模块值字典 {模块索引: 值}，不修改 UI 控件
        """
        module_overrides = {}  # {combo_index: value}
        try:
            cfg = self.cfg.config

            # ── 功能1：片头/片尾关联 → 设置指定命名模块 ──
            if cfg.get("adv_auto_naming_enabled", False):
                mod_idx = int(cfg.get("adv_auto_naming_module_idx", 1)) - 1
                kw_opening = str(cfg.get("adv_auto_naming_opening_kw", "片头"))
                kw_ending = str(cfg.get("adv_auto_naming_ending_kw", "数字人"))
                priority = str(cfg.get("adv_auto_naming_priority", "片头优先"))

                if 0 <= mod_idx < len(self.module_comboboxes):
                    if task_opening_enabled and task_ending_enabled:
                        module_overrides[mod_idx] = kw_opening if priority == "片头优先" else kw_ending
                    elif task_opening_enabled:
                        module_overrides[mod_idx] = kw_opening
                    elif task_ending_enabled:
                        module_overrides[mod_idx] = kw_ending
                    else:
                        module_overrides[mod_idx] = ""

            # ── 功能2：路径关键词识别 → 设置指定命名模块 ──
            if cfg.get("adv_auto_naming_path_enabled", False) and seg_path:
                path_rules_str = str(cfg.get("adv_auto_naming_path_rules", "")).strip()
                path_mod_idx = int(cfg.get("adv_auto_naming_path_module_idx", 2)) - 1
                path_default = str(cfg.get("adv_auto_naming_path_default", "精剪批量")).strip()
                if 0 <= path_mod_idx < len(self.module_comboboxes):
                    last_dir = os.path.basename(seg_path.rstrip("/\\"))
                    _matched = False
                    if path_rules_str:
                        for _rule_line in path_rules_str.split("\n"):
                            _rule_line = _rule_line.strip()
                            if "=" in _rule_line:
                                _pk, _pv = _rule_line.split("=", 1)
                                if _pk.strip() and _pk.strip() in last_dir:
                                    module_overrides[path_mod_idx] = _pv.strip()
                                    _matched = True
                                    break
                    if not _matched:
                        module_overrides[path_mod_idx] = path_default
        except Exception:
            pass
        return module_overrides
        
    def update_module_history_memory(self, combo_index):
        """
        仅更新内存中的历史记录和下拉框显示，不写入文件。
        用于实时响应用户输入。
        """
        if combo_index >= len(self.module_comboboxes):
            return
            
        combo = self.module_comboboxes[combo_index]
        current_value = combo.currentText().strip()
        
        if not current_value:
            return

        # 1. 更新内存中的历史列表
        history_list = self.module_history.get(combo_index, [])
        
        # 如果已存在，先移除（避免重复，并将其移到最前）
        if current_value in history_list:
            history_list.remove(current_value)
        
        # 插入到最前面
        history_list.insert(0, current_value)
        
        # 限制长度（从高级设置读取，默认 50）
        try:
            _max = int(self.cfg.config.get("adv_module_history_max", 50))
        except Exception:
            _max = 50
        if _max < 1: _max = 1
        if len(history_list) > _max:
            history_list = history_list[:_max]
        
        # 更新内存存储
        self.module_history[combo_index] = history_list
        
        # 2. 实时更新下拉框的显示值
        combo.clear(); combo.addItems(list(history_list))
        # 可选：自动选中当前输入的值，方便用户确认
        # combo.set(current_value) 

    def add_naming_module(self):
        """添加一个命名模块 (带预设管理功能) - PySide6版"""
        if not hasattr(self, 'module_frames'): self.module_frames = []
        if not hasattr(self, 'module_comboboxes'): self.module_comboboxes = []
        if not hasattr(self, 'max_modules'): self.max_modules = 10
        if len(self.module_frames) >= self.max_modules:
            messagebox.showwarning("提示", f"最多只能添加 {self.max_modules} 个模块")
            return

        module_num = len(self.module_comboboxes)
        
        # Create row layout
        if module_num % 2 == 0:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            self.modules_layout.addWidget(row_widget)
            self.module_rows.append(row_widget)
        
        current_row = self.module_rows[-1]
        current_row_layout = current_row.layout()
        
        # Module frame
        frame = QWidget()
        frame_layout = QHBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(4)
        
        lbl = QLabel(f"模块{module_num+1}:")
        lbl.setFixedWidth(48)
        frame_layout.addWidget(lbl)
        
        combo = QComboBox()
        combo.setEditable(True)
        combo.setMinimumWidth(80)  # ★ 确保下拉框有足够宽度显示内容
        frame_layout.addWidget(combo, 1)
        
        # Load history
        history = self.module_history.get(module_num, [])
        combo.addItems(history)
        
        # Delete preset button
        def delete_current_preset():
            current_val = combo.currentText().strip()
            if not current_val:
                messagebox.showinfo("提示", "请先选择或输入一个要删除的预设名称。")
                return
            hist_list = self.module_history.get(module_num, [])
            if current_val in hist_list:
                if messagebox.askyesno("确认删除", f"确定要从模块 {module_num+1} 的预设列表中删除\n\'{current_val}\' 吗？"):
                    hist_list.remove(current_val)
                    self.module_history[module_num] = hist_list
                    combo.clear(); combo.addItems(hist_list)
                    combo.setEditText("")
                    self.save_naming_history()
                    self.update_main_name_from_modules()
                    self.log(f"🗑️ 模块 {module_num+1} 已删除预设: {current_val}")
            else:
                messagebox.showwarning("未找到", f"预设列表中没有找到 \'{current_val}\'。")

        btn_del_preset = QPushButton("🗑️")
        btn_del_preset.setFixedSize(30, 26)
        btn_del_preset.setProperty("cssClass", "secondary")
        btn_del_preset.setToolTip("删除当前选中的预设")
        btn_del_preset.clicked.connect(delete_current_preset)
        frame_layout.addWidget(btn_del_preset)
        
        # Save preset button
        def save_current_as_preset(event=None):
            current_val = combo.currentText().strip()
            if not current_val: return
            hist_list = self.module_history.get(module_num, [])
            if current_val in hist_list: hist_list.remove(current_val)
            hist_list.insert(0, current_val)
            _max_hist = int(self.cfg.config.get("adv_module_history_max", 50))
            if len(hist_list) > _max_hist: hist_list = hist_list[:_max_hist]
            self.module_history[module_num] = hist_list
            combo.clear(); combo.addItems(hist_list)
            combo.setEditText(current_val)
            self.save_naming_history()
            self.log(f"💾 模块{module_num+1} 已保存预设: {current_val}")

        btn_add = QPushButton("+")
        btn_add.setFixedSize(30, 26)
        btn_add.clicked.connect(save_current_as_preset)
        frame_layout.addWidget(btn_add)
        
        # Delete module button
        btn_delete = QPushButton("×")
        btn_delete.setFixedSize(30, 26)
        btn_delete.setStyleSheet("background-color: #dc3545;")
        btn_delete.clicked.connect(lambda: self.remove_naming_module(frame, combo))
        frame_layout.addWidget(btn_delete)
        
        current_row_layout.addWidget(frame)
        
        # Connect signals
        combo.editTextChanged.connect(lambda: self.update_main_name_from_modules())
        combo.activated.connect(lambda: self.update_main_name_from_modules())
        
        self.module_frames.append(frame)
        self.module_comboboxes.append(combo)
        self.update_main_name_from_modules()

        self.update_main_name_from_modules()

    def remove_naming_module(self, frame, combo):
        """删除命名模块 (带确认、数据清理及索引重组)"""
        if len(self.module_comboboxes) <= 1:
            messagebox.showwarning("提示", "至少保留一个模块，无法删除。")
            return
        
        # 1. 找到要删除的模块索引
        try:
            index = self.module_comboboxes.index(combo)
        except ValueError:
            return

        # 2. 获取信息用于提示
        current_val = combo.currentText().strip()
        preset_count = len(self.module_history.get(index, []))
        
        msg = f"确定要删除 **模块{index+1}** 吗？\n\n"
        if current_val:
            msg += f"当前输入内容：'{current_val}' 将丢失。\n"
        if preset_count > 0:
            msg += f"该位置存储的 **{preset_count} 条预设** 将被移除。\n"
        
        msg += "\n⚠️ 注意：删除后，后续模块将自动前移，\n其对应的预设列表也会随之调整，确保数据不错位。"
        
        # 3. 显示确认框
        if not messagebox.askyesno("确认删除模块", msg, icon='warning'):
            return

        # --- 用户确认删除，执行核心逻辑 ---

        # A. 【关键步骤】数据重组 (Re-indexing)
        # 逻辑：从被删除的索引开始，将后一个索引的数据覆盖到前一个索引
        # 例如：删除 index=1 (模块2)，则将 module_2 的数据设为 module_3 的数据，module_3 设为 module_4...
        
        max_existing_index = len(self.naming_history) # 粗略估计最大可能索引
        # 我们遍历所有可能的后续索引，向前搬运数据
        i = index
        while True:
            current_key = f'module_{i}'
            next_key = f'module_{i+1}'
            
            if next_key in self.naming_history:
                # 如果下一个索引有数据，把它搬过来
                self.naming_history[current_key] = self.naming_history[next_key]
                # 同时更新内存中的 module_history
                self.module_history[i] = self.naming_history[next_key]
                i += 1
            else:
                # 如果下一个索引没数据了，说明到了末尾
                # 删除当前这个多余的尾巴 (如果是刚搬过来的，这里不需要删，循环会继续)
                # 实际上我们要删除的是循环结束后多出来的那个最大的索引
                break
        
        # 清理末尾多余的数据 (原来的最后一个模块前移后，它的旧索引数据要删除)
        # 假设原来有 5 个模块 (0-4)，删除了第 2 个 (index=1)。
        # 循环后：0->0, 2->1, 3->2, 4->3。此时 key 'module_4' 还在，需要删除。
        last_key_to_remove = f'module_{len(self.module_comboboxes) - 1}' # 删除前的数量减1，即新的最大索引+1
        # 注意：此时 self.module_comboboxes 还没 pop，所以长度是 N。新的最大索引应该是 N-2。
        # 也就是要删除 key = module_{N-1}
        redundant_key = f'module_{len(self.module_comboboxes) - 1}'
        
        if redundant_key in self.naming_history:
            del self.naming_history[redundant_key]
        if (len(self.module_comboboxes) - 1) in self.module_history:
            del self.module_history[len(self.module_comboboxes) - 1]

        # B. 保存更新后的配置到文件
        self.save_naming_history()
        self.log(f"🗑️ 已删除模块{index+1} 并完成数据重组。")

        # C. 销毁界面组件
        self.module_frames.pop(index)
        self.module_comboboxes.pop(index)
        frame.setParent(None); frame.deleteLater()
        
        # D. 重新排列剩余模块的序号标签
        for i, f in enumerate(self.module_frames):
            for child in f.findChildren(QWidget):
                if isinstance(child, QLabel) and str(child.text()).startswith('模块'):
                    child.setText(f"模块{i+1}:")
        
        # E. 清理空行
        # ★ 修复: PySide6 使用 parentWidget() 而非 Tkinter 的 .master
        row_frame = frame.parentWidget()
        if row_frame:
            has_modules = any(isinstance(w, QWidget) for w in row_frame.findChildren(QWidget))
            if not has_modules and hasattr(self, 'module_rows'):
                if row_frame in self.module_rows:
                    self.module_rows.remove(row_frame)
                row_frame.setParent(None)
                row_frame.deleteLater()
        
        # F. 更新主命名框
        self.update_main_name_from_modules()
        self.log("✅ 模块列表及预设数据已同步更新。")

    def open_folder(self, entry_widget):
        """安全打开文件夹 (兼容全平台)"""
        path = entry_widget.get().strip()
        
        if not path or not os.path.isdir(path):
            # 根据所在类选择日志方法 (Dialog 类没有 self.log，用 messagebox 即可)
            msg = f"路径无效或文件夹不存在:\n{path}"
            if hasattr(self, 'log'):
                self.log(f"⚠️ {msg}")
            messagebox.showwarning("提示", msg)
            return

        try:
            if sys.platform == 'win32':
                os.startfile(path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', path])
            else:
                subprocess.Popen(['xdg-open', path])
        except Exception as e:
            err_msg = f"打开文件夹失败: {e}"
            if hasattr(self, 'log'):
                self.log(f"❌ {err_msg}")
            messagebox.showerror("错误", err_msg)


    # ========== 业务逻辑方法 ==========
    def reset_queue_status(self):
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法重置状态！")
            return
            
        if not self.task_queue:
            messagebox.showinfo("提示", "队列为空，无需重置状态")
            return
            
        if messagebox.askyesno("确认", "确定要重置所有任务状态为等待中吗？"):
            for task in self.task_queue:
                task.status = "等待中"
                task.progress = 0
                task.skipped = False  # ★ 清除跳过标志，否则 skipped=True 会阻止任务执行
                # ✅ 重新计算组合数据
                try:
                    self.prepare_combinations(task)
                except Exception:
                    pass
            
            # --- 原有重置逻辑 ---
            self.was_stopped_by_user = False 
            if hasattr(self, '_notif_shown'):
                self._notif_shown = False
            
            # 🔥【关键修复】清零视频级统计数据 (防止污染下一次统计)
            if hasattr(self, 'finished_job_count'):
                self.finished_job_count = 0
            if hasattr(self, 'failed_job_count'):
                self.failed_job_count = 0
            if hasattr(self, 'total_jobs_processed'):
                self.total_jobs_processed = 0
            # 如果有 total_jobs_to_run，通常建议在 start 时重新计算，这里也可以清零
            if hasattr(self, 'total_jobs_to_run'):
                self.total_jobs_to_run = 0 

            self.upd_q_disp()
            self.log("🔄 队列已重置 (状态、标志、计数器均已清零)")

    def reset_selected_queue_status(self):
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法重置选中的任务！")
            return
            
        selections = self.qlb.curselection()
        if not selections:
            messagebox.showwarning("提示", "请先选择一个或多个任务")
            return
        
        if messagebox.askyesno("确认", "确定要重置选中的任务状态为等待中吗？"):
            for index in selections:
                if 0 <= index < len(self.task_queue):
                    self.task_queue[index].status = "等待中"
                    self.task_queue[index].progress = 0
                    self.task_queue[index].skipped = False  # ★ 清除跳过标志
                    # ✅ 重新计算组合数据
                    try:
                        self.prepare_combinations(self.task_queue[index])
                    except Exception:
                        pass
            
            self.was_stopped_by_user = False
            if hasattr(self, '_notif_shown'):
                self._notif_shown = False

            # 🔥【关键修复】同样清零计数器 (防止旧数据残留)
            # 注意：如果是部分重置，严格来说应该减去对应的数量，但为了简单且符合“重跑”直觉，直接清零最安全
            if hasattr(self, 'finished_job_count'):
                self.finished_job_count = 0
            if hasattr(self, 'failed_job_count'):
                self.failed_job_count = 0
            if hasattr(self, 'total_jobs_processed'):
                self.total_jobs_processed = 0
                
            self.upd_q_disp()
            self.log(f"🔄 选中任务已重置 (计数器已清零)")

    def move_task_up(self):
        """上移选中任务"""
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法移动！")
            return
        
        selections = self.qlb.curselection()
        if not selections:
            return
        
        # 必须转为列表并排序，防止索引错乱
        indices = list(selections)
        
        # 如果第一个元素已经被选中，无法再上移
        if 0 in indices:
            return

        selected_set = set(indices)

        # --- 标准上移逻辑 (逐个交换) ---
        # 只要有一个选中的项不在顶部，且它上面那个没被选中，就交换
        moved = False
        for i in indices:
            if i > 0:
                prev_idx = i - 1
                # 检查上一个是否也被选中了，如果是，那它们作为一个整体，不需要内部交换
                if prev_idx not in selected_set:
                    # 交换
                    self.task_queue[i], self.task_queue[prev_idx] = self.task_queue[prev_idx], self.task_queue[i]
                    moved = True
        
        if moved:
            self.upd_q_disp()
            # 重新选中原来的位置（现在内容变了，但索引位置大致对应，需微调）
            # 简单的做法：选中原来索引-1的位置
            self.qlb.selection_clear(0, "end")
            for i in indices:
                if i > 0:
                    self.qlb.selection_set(i-1)
            self.qlb.see(max(0, indices[0]-1))
            self.save_queue_to_disk()

    def move_task_down(self):
        """下移选中任务"""
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法移动！")
            return
        
        selections = self.qlb.curselection()
        if not selections:
            return
        
        indices = list(selections)
        max_idx = len(self.task_queue) - 1
        
        # 如果最后一个元素被选中，无法再下移
        if max_idx in indices:
            return

        moved = False
        # 必须**倒序**遍历，否则后面的交换会影响前面的索引
        for i in sorted(indices, reverse=True):
            if i < max_idx:
                next_idx = i + 1
                if next_idx not in indices:
                    self.task_queue[i], self.task_queue[next_idx] = self.task_queue[next_idx], self.task_queue[i]
                    moved = True
        
        if moved:
            self.upd_q_disp()
            self.qlb.selection_clear(0, "end")
            for i in indices:
                if i < max_idx:
                    self.qlb.selection_set(i+1)
            self.qlb.see(min(max_idx, indices[-1]+1))
            self.save_queue_to_disk()

    def pin_task_to_top(self):
        """置顶选中任务"""
        selected_indices = self.qlb.curselection()
        if not selected_indices:
            return
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法移动！")
            return
        
        indices = list(selected_indices)
        
        # 1. 提取选中的项 (保持原有相对顺序)
        selected_items = [self.task_queue[i] for i in sorted(indices)]
        
        # 2. 提取未选中的项
        unselected_items = [self.task_queue[i] for i in range(len(self.task_queue)) if i not in indices]
        
        # 3. 重组：选中的在前，未选中的在后
        self.task_queue = selected_items + unselected_items
        
        # 4. 刷新界面
        self.upd_q_disp()
        
        # 5. 重新选中顶部的这些项
        self.qlb.selection_clear(0, "end")
        count = len(selected_items)
        for i in range(count):
            self.qlb.selection_set(i)
        self.qlb.see(0)
        
        self.log(f"📌 已将 {count} 个任务置顶")
        self.save_queue_to_disk()

    def pick_color(self, target):
        cur = self.bd_color if target=="border" else self.gr_color
        dlg = ColorPickerDialog(self, cur)
        dlg.exec()
        if dlg.result:
            if target=="border":
                self.bd_color = dlg.result; self.bd_btn.setStyleSheet(_color_btn_ss(dlg.result))
            else:
                self.gr_color = dlg.result; self.gr_btn.setStyleSheet(_color_btn_ss(dlg.result))
            ConfigManager().add_custom_color(dlg.result)

    def sel_folder(self, e):
        p = filedialog.askdirectory()
        if p: 
            e.delete(0, "end")
            e.insert(0, p)
            # 🔥 新增：强制触发统计更新
            if hasattr(e, '_trigger_update'):
                e._trigger_update()

    def get_tags(self, t: VideoMergeTask):
        tags = []
        if t.bgm_enabled:
            db = getattr(t, "bgm_volume_db", 0)
            tags.append(f"BGM({db}dB)" if db != 0 else "BGM")
        if t.opening_enabled: tags.append("片头")
        if t.ending_enabled: tags.append("片尾")
        # 修改：检查四个贴纸启用状态
        sticker_enabled_count = sum(t.sticker_enableds)
        if sticker_enabled_count > 0:
            tags.append(f"贴纸({sticker_enabled_count})")
        if t.speed_enabled: tags.append("变速")
        if t.speed_pitch_keep: tags.append("恒调")
        if t.preencode_enabled: tags.append("预编")
        if t.frame_drop_enabled: tags.append("抽帧")
        if t.fps_enabled: tags.append("帧率")
        if t.zoom_enabled: tags.append(f"缩放{int(t.zoom_scale)}%")
        if t.blur_enabled: tags.append(f"模糊{t.blur_strength}")
        if t.rotation_enabled: tags.append(f"旋转{t.rotation_angle}°")
        if t.bg_material_enabled: tags.append("背景素材")
        if t.border_enabled: tags.append("边框(随机)" if getattr(t,"border_random_color",False) else "边框")
        if t.grid_enabled: tags.append("网格(随机)" if getattr(t,"grid_random_color",False) else "网格")
        # ★ 变体增强标签
        if getattr(t, 'variant_enabled', False):
            _vt = []
            if getattr(t, 'variant_eq_enabled', False): _vt.append("色彩")
            if getattr(t, 'variant_hue_enabled', False): _vt.append("色调")
            if getattr(t, 'variant_noise_enabled', False): _vt.append("颗粒")
            if getattr(t, 'variant_preset_enabled', False): _vt.append("预设")
            if getattr(t, 'variant_kenburns_enabled', False): _vt.append("KB")
            if getattr(t, 'variant_flip_enabled', False): _vt.append("翻转")
            if getattr(t, 'variant_trim_enabled', False): _vt.append("裁切")
            if getattr(t, 'variant_randcrop_enabled', False): _vt.append("随裁")
            if getattr(t, 'variant_volume_enabled', False): _vt.append("音量")
            if getattr(t, 'variant_pitch_enabled', False): _vt.append("音调")
            tags.append(f"变体({'+'.join(_vt)})" if _vt else "变体")
        return ",".join(tags) if tags else "无特效"

    def prepare_combinations(self, task: VideoMergeTask, silent=False):
        """✅ 核心升级：计算全局笛卡尔积 (片段 × 资源)"""
        # 1. 计算片段组合数 S_seg
        # ★ 分两步检测：先找"启用了但路径为空"的片段，再找"启用了且有路径"的片段
        _empty_seg_indices = [i for i in range(6) if task.video_enabled[i] and not task.video_segments[i]]
        enabled_indices = [i for i in range(6) if task.video_enabled[i] and task.video_segments[i]]
        
        # ★ 启用了片段但路径为空 → 标记异常
        if _empty_seg_indices:
            if not silent:
                for idx in _empty_seg_indices:
                    self.log(f"⚠️ 片段{idx+1}已启用但路径为空")
            task.total_seg_combos = 0
            task.global_total = 0
            if task.status in ("等待中", ""):
                task.status = "异常"
            return
        
        # ★ 没有任何启用的片段 → 标记异常
        if not enabled_indices:
            if not silent:
                self.log(f"⚠️ 没有启用任何视频片段，总组合数为 0")
            task.total_seg_combos = 0
            task.global_total = 0
            if task.status in ("等待中", ""):
                task.status = "异常"
            return
        
        seg_counts = []
        for idx in enabled_indices:
            files = ComboGen.get_files(task.video_segments[idx], ('.mp4','.mov','.avi','.mkv'))
            cnt = len(files)
            if cnt == 0:
                task.total_seg_combos = 0
                task.global_total = 0
                if not silent:
                    self.log(f"⚠️ 片段{idx+1}文件夹为空，总组合数为 0")
                # ★ #4 标记为异常状态（队列显示黄色）
                if task.status in ("等待中", ""):
                    task.status = "异常"
                return
            seg_counts.append(cnt)
        
        task.seg_counts = seg_counts
        task.total_seg_combos = 1
        for c in seg_counts: 
            task.total_seg_combos *= c

        # 2. 计算资源组合数 S_res (笛卡尔积)
        res_counts = {}
        res_total = 1
        
        # --- 基础资源映射 ---
        res_map = [
            ("opening", task.opening_enabled, task.opening_path, ('.mp4','.mov','.avi','.mkv')),
            ("ending", task.ending_enabled, task.ending_path, ('.mp4','.mov','.avi','.mkv')),
            ("bgm", task.bgm_enabled, task.bgm_path, ('.mp3','.wav','.m4a','.mp4','.mov')),
        ]
        
        # --- 动态添加 4 个贴纸到映射中 ---
        for i in range(4):
            res_map.append((
                f"sticker{i}", 
                task.sticker_enableds[i], 
                task.sticker_dirs[i], 
                ('.png','.jpg','.jpeg','.gif','.bmp','.mp4','.mov')
            ))
        # --- 背景素材 ---
        res_map.append(("bg_material", task.bg_material_enabled, task.bg_material_path, ('.png','.jpg','.jpeg','.gif','.bmp','.mp4','.mov')))
        
        # --- 核心计算循环 ---
        _empty_enabled_resources = []  # ★ 收集已启用但无有效素材的资源名

        for key, enabled, path, exts in res_map:
            current_count = 0
            
            if enabled and path:
                files = ComboGen.get_files(path, exts)
                cnt = len(files)
                if cnt > 0:
                    current_count = cnt
                else:
                    # 启用了但文件夹为空
                    _empty_enabled_resources.append(key)
                    if not silent:
                        self.log(f"⚠️ {key} 已启用但文件夹为空（素材数为0），将自动跳过该资源")
                    current_count = 0
            elif enabled and not path:
                # ★ 启用了但路径框为空
                _empty_enabled_resources.append(key)
                if not silent:
                    self.log(f"⚠️ {key} 已启用但路径为空，将自动跳过该资源")
                current_count = 0
            else:
                # 未启用 (复选框未勾选)
                current_count = 0
            
            # 1. 保存计数 (0 代表禁用/无文件，供 get_global_combination 判断)
            res_counts[key] = current_count
            
            # 2. 计算总组合数 (关键修复：如果 count 为 0，乘数视为 1，避免总数归零)
            multiplier = current_count if current_count > 0 else 1
            res_total *= multiplier

        task.res_counts = res_counts
        task.total_res_combos = res_total
        task.global_total = task.total_seg_combos * task.total_res_combos
        
        # ★ 资源路径异常时标记状态为"异常"（队列显示⚠️黄色）
        if _empty_enabled_resources and task.status in ("等待中", ""):
            task.status = "异常"
            if not silent:
                self.log(f"⚠️ 以下资源已启用但无有效素材，任务标记为异常: {', '.join(_empty_enabled_resources)}")
        
        # ★ #4 组合数正常且无空资源异常时,如果之前是异常状态则恢复为等待中
        if task.global_total > 0 and not _empty_enabled_resources and task.status == "异常":
            task.status = "等待中"
        
        if not silent:
            self.log(f"ℹ️ 片段组合数：{task.total_seg_combos}, 资源组合数：{task.total_res_combos}")
            self.log(f"🚀 全局理论最大不重复组合数：{task.global_total}")

    def get_global_combination(self, task, global_index, task_pools=None):
        """
        获取全局组合配置 (核心修改版)
        :param task: 任务对象
        :param global_index: 当前是队列中的第几个视频 (0, 1, 2...)
        :param task_pools: 【关键】由上层传入的字典，用于维护单次任务内的状态
        """
        if task.global_total == 0: 
            return None
        
        # 初始化全局管理器 (仅用于智能均衡模式)
        state_mgr = AssetStateManager()
        
        # 确保 task_pools 字典存在
        if task_pools is None:
            task_pools = {}

        # ================= 1. 视频片段 =================
        # 合成模式说明：
        #   【顺序最大组合】按笛卡尔积顺序依次遍历所有组合 (0,0)->(0,1)->...->(1,0)->...
        #   【乱序随机组合】同样遍历所有组合，但顺序被打乱（无冲突全排列，保证不重复）
        # 注意：这里只决定每个片段文件夹里选哪个文件，拼接顺序始终是 片段1→片段2→...→片段6
        
        seg_files = []
        enabled_indices = [i for i in range(6) if task.video_enabled[i] and task.video_segments[i]]
        if not enabled_indices: return None
            
        if task.seg_counts:
            total_combos = task.total_seg_combos
            if total_combos <= 0:
                return None
            
            # --- 步骤A：确定本次使用哪个组合编号 (combo_index) ---
            # global_index 可能超过 total_combos（生成数 > 组合数时循环使用）
            cycle_num = global_index // total_combos      # 第几轮循环
            intra_idx = global_index % total_combos       # 当前轮内的位置
            
            if "乱序" in task.combine_mode:
                # 【乱序随机组合】使用种子shuffle生成无冲突全排列
                # 同一轮内：所有 total_combos 个组合恰好各出现一次，无重复无遗漏
                # 不同轮次：shuffle种子不同，顺序完全不同
                round_seed = task.seed_seg + cycle_num * 7919  # 7919是质数，确保轮次间种子差异大
                rng = random.Random(round_seed)
                perm = list(range(total_combos))
                rng.shuffle(perm)
                combo_index = perm[intra_idx]
            else:
                # 【顺序最大组合】线性递增遍历
                combo_index = intra_idx
            
            # --- 步骤B：将组合编号解码为每个片段文件夹的文件索引 ---
            # decode_mixed_radix 实现笛卡尔积分解
            # 例如 seg_counts=[3,2], combo_index=4 -> [2,0] 表示 folder1取第3个文件, folder2取第1个文件
            per_folder_indices = MathMapper.decode_mixed_radix(combo_index, task.seg_counts)
            
            # --- 步骤C：根据索引从每个文件夹中挑选文件 ---
            for i, folder_idx in enumerate(enabled_indices):
                path = task.video_segments[folder_idx]
                files = ComboGen.get_files(path, ('.mp4','.mov','.avi','.mkv'))
                
                if not files:
                    seg_files.append(None)
                    continue

                file_count = len(files)
                
                if i < len(per_folder_indices):
                    local_idx = per_folder_indices[i] % file_count  # 安全取模
                else:
                    local_idx = 0
                
                seg_files.append(files[local_idx])
            
        else:
            return None

        # ================= 2. 资源处理 (最终修正版) =================
        res_files = {}
        
        # 资源配置列表 (建议把 enabled 也加进来，逻辑更清晰，或者用下面的 count 判断法)
        # 这里采用 count 判断法以最小化改动，但逻辑更严密
        # 资源配置列表
        res_config = [
            ("opening", task.opening_path, task.opening_mode, ('.mp4','.mov','.avi','.mkv')),
            ("ending", task.ending_path, task.ending_mode, ('.mp4','.mov','.avi','.mkv')),
            ("bgm", task.bgm_path, task.bgm_mode, ('.mp3','.wav','.m4a','.mp4','.mov'))
        ]
        
        for key, path, mode, exts in res_config:
            count_limit = task.res_counts.get(key, 0)
            
            if not path or count_limit == 0:
                res_files[key] = None
                continue
                
            files = ComboGen.get_files(path, exts)
            if not files:
                res_files[key] = None
                continue
                
            actual_count = len(files)
            selected_file = None

            # 🔥【关键修改】生成带路径的唯一 Key
            # 如果路径不同，Key 就不同，池子就隔离了
            pool_key = f"{key}:{path}" 

            if mode == "智能均衡不重复":
                selected_file = state_mgr.get_smart_balanced_file(path, files)
                
            elif mode == "顺序循环不重复":
                # 使用新的 pool_key
                if pool_key not in task_pools:
                    task_pools[pool_key] = {'type': 'seq', 'current_idx': 0}
                pool_data = task_pools[pool_key]
                
                current_idx = pool_data['current_idx']
                selected_idx = current_idx % actual_count
                selected_file = files[selected_idx]
                pool_data['current_idx'] += 1
                
            elif mode == "随机循环不重复":
                # 使用新的 pool_key
                if pool_key not in task_pools:
                    new_pool = files[:]
                    random.shuffle(new_pool)
                    task_pools[pool_key] = {'type': 'rand', 'pool': new_pool, 'current_idx': 0}
                    
                pool_data = task_pools[pool_key]
                current_idx = pool_data['current_idx']
                random_list = pool_data['pool']
                
                if current_idx < len(random_list):
                    selected_file = random_list[current_idx]
                    pool_data['current_idx'] += 1
                else:
                    random.shuffle(random_list)
                    pool_data['current_idx'] = 1
                    selected_file = random_list[0]
            else:
                selected_file = random.choice(files)

            res_files[key] = selected_file  # <--- 正确赋值，即使是单文件

        # ================= 3. 贴纸处理 (重构为统一逻辑) =================
        sticker_results = []
        
        for i in range(4):
            key = f"sticker{i}"
            s_mode = task.sticker_modes[i]
            s_path = task.sticker_dirs[i]
            
            count_limit = task.res_counts.get(key, 0)
            
            if count_limit == 0 or not s_path:
                sticker_results.append(None)
                continue
            
            files = ComboGen.get_files(s_path, ('.png','.jpg','.jpeg','.gif','.bmp','.mp4','.mov'))
            if not files:
                sticker_results.append(None)
                continue
                
            sticker_result = None
            
            # 🔥【关键修改】生成带路径的唯一 Key
            s_pool_key = f"{key}:{s_path}"

            if s_mode == "智能均衡不重复":
                sticker_result = state_mgr.get_smart_balanced_file(s_path, files)
                
            elif s_mode == "顺序循环不重复":
                if s_pool_key not in task_pools:
                    task_pools[s_pool_key] = {'type': 'seq', 'current_idx': 0}
                pool_data = task_pools[s_pool_key]
                idx = pool_data['current_idx'] % len(files)
                sticker_result = files[idx]
                pool_data['current_idx'] += 1
                
            elif s_mode == "随机循环不重复":
                if s_pool_key not in task_pools:
                    new_pool = files[:]
                    random.shuffle(new_pool)
                    task_pools[s_pool_key] = {'type': 'rand', 'pool': new_pool, 'current_idx': 0}
                
                pool_data = task_pools[s_pool_key]
                c_idx = pool_data['current_idx']
                r_list = pool_data['pool']
                
                if c_idx < len(r_list):
                    sticker_result = r_list[c_idx]
                    pool_data['current_idx'] += 1
                else:
                    random.shuffle(r_list)
                    pool_data['current_idx'] = 1
                    sticker_result = r_list[0]
            else:
                sticker_result = random.choice(files)
            
            sticker_results.append(sticker_result)

        # ================= 4. 背景素材处理 =================
        bg_material_file = None
        bg_key = "bg_material"
        bg_count = task.res_counts.get(bg_key, 0)
        if bg_count > 0 and task.bg_material_path:
            bg_files = ComboGen.get_files(task.bg_material_path, ('.png','.jpg','.jpeg','.gif','.bmp','.mp4','.mov'))
            if bg_files:
                bg_pool_key = f"{bg_key}:{task.bg_material_path}"
                bg_mode = task.bg_material_mode
                if bg_mode == "智能均衡不重复":
                    bg_material_file = state_mgr.get_smart_balanced_file(task.bg_material_path, bg_files)
                elif bg_mode == "顺序循环不重复":
                    if bg_pool_key not in task_pools:
                        task_pools[bg_pool_key] = {'type': 'seq', 'current_idx': 0}
                    pd = task_pools[bg_pool_key]
                    bg_material_file = bg_files[pd['current_idx'] % len(bg_files)]
                    pd['current_idx'] += 1
                elif bg_mode == "随机循环不重复":
                    if bg_pool_key not in task_pools:
                        pool = bg_files[:]; random.shuffle(pool)
                        task_pools[bg_pool_key] = {'type': 'rand', 'pool': pool, 'current_idx': 0}
                    pd = task_pools[bg_pool_key]
                    if pd['current_idx'] < len(pd['pool']):
                        bg_material_file = pd['pool'][pd['current_idx']]
                        pd['current_idx'] += 1
                    else:
                        random.shuffle(pd['pool'])
                        pd['current_idx'] = 1
                        bg_material_file = pd['pool'][0]
                else:
                    bg_material_file = random.choice(bg_files)

        return {
            "segments": seg_files,
            "opening": res_files.get("opening"),
            "ending": res_files.get("ending"),
            "bgm": res_files.get("bgm"),
            "stickers": sticker_results,
            "bg_material": bg_material_file
        }

    # 辅助方法：管理任务级池子 (需配合上层调用逻辑)
    # 注意：这需要你在调用 get_global_combination 的外层循环中初始化这些池子
    # 这里用一个简单的类属性字典来模拟 "当前任务上下文"
    def reset_task_pools(self):
        """
        🔥 核心：在开始生成一个新的大任务（比如一次性生成 10 个视频）前调用。
        清空旧池子，确保上一个任务的残留数据不会影响当前任务。
        """
        self.task_pools = {}
        # print("🧹 [内部] 已重置任务临时池")

    def _get_or_create_task_pool(self, task, key, file_list):
        """
        获取或创建当前任务的临时随机池。
        :param task: 当前任务对象 (用于生成唯一 ID)
        :param key: 资源类型 ('opening', 'sticker' 等)
        :param file_list: 该资源的文件列表
        :return: TaskLocalRandomPool 实例
        """
        # 确保实例上有 task_pools 字典
        if not hasattr(self, 'task_pools'):
            self.task_pools = {}
            
        # 构造唯一 Key：防止不同任务之间冲突，也防止同一任务不同资源冲突
        # 使用 id(task) 可以确保即使是同名任务，只要对象不同，池子也是隔离的
        task_id = id(task) 
        pool_key = f"{task_id}_{key}"
        
        # 如果池子不存在，则创建一个新的
        if pool_key not in self.task_pools:
            self.task_pools[pool_key] = TaskLocalRandomPool(file_list)
            
        return self.task_pools[pool_key]


    def add_task(self):
        od = self.out_e.get().strip()
        if not od or not os.path.isdir(od): messagebox.showwarning("提示", "请选择输出目录"); return
        if not any(self.vid_vars[i].get() and self.vid_entries[i].get().strip() for i in range(6)):
            messagebox.showwarning("提示", "请至少启用一个片段"); return
        
        t = VideoMergeTask()
        # 【新增】生成唯一短 ID (8字符十六进制，碰撞概率极低)
        t.task_id = str(uuid.uuid4())[:8]
        t.combine_mode = self.cm_var.get()
        for i in range(6): t.video_enabled[i]=self.vid_vars[i].get(); t.video_segments[i]=self.vid_entries[i].get().strip()
        t.opening_enabled, t.opening_path, t.opening_mode = self.op_en.get(), self.op_e.get().strip(), self.op_mode.get()
        t.ending_enabled, t.ending_path, t.ending_mode = self.ed_en.get(), self.ed_e.get().strip(), self.ed_mode.get()
        # 修改：保存四个贴纸的配置
        for i in range(4):
            t.sticker_enableds[i] = self.st_vars[i].get()
            t.sticker_dirs[i] = self.st_es[i].get().strip()
            t.sticker_modes[i] = self.st_modes[i].get()
            try:
                t.sticker_alphas[i] = max(0.0, min(1.0, float(self.st_alpha_vars[i].get())))  # ★ 钳制 0-1
            except Exception:
                t.sticker_alphas[i] = 1.0
        t.bgm_enabled, t.bgm_path, t.bgm_mode = self.bgm_en.get(), self.bgm_e.get().strip(), self.bgm_mode.get()
        t.output_dir, t.output_name = od, self.nm_var.get().strip() or "output"
        try: t.output_count = max(1, int(self.cnt_var.get()))
        except Exception: t.output_count = 1
        t.output_resolution, t.bitrate_min, t.bitrate_max = self.res_var.get(), f"{self.br_min.get().strip() or '4000'}k", f"{self.br_max.get().strip() or '6000'}k"
        t.use_nvidia = self.nv_var.get() and self.nvidia.is_supported
        _gpu_mode_raw = self.gpu_mode_var.get() if t.use_nvidia else "GPU+CPU"
        # ★ GPU 狂暴模式标志 + CPU 核数注入
        t.gpu_rage_mode = (_gpu_mode_raw == "GPU 狂暴")
        t.gpu_mode = _gpu_mode_raw if _gpu_mode_raw in ("GPU+CPU", "GPU 加速", "GPU 狂暴") else "GPU+CPU"
        try:
            import os as _os_cpu
            t.cpu_core_count = _os_cpu.cpu_count() or 8
        except Exception:
            t.cpu_core_count = 8
        try: t.thread_count = max(1, int(self.th_var.get()))
        except Exception: t.thread_count = 1
        # GPU 加速模式每任务核心数（从高级设置读取，默认 3）
        try:
            t.accel_threads_per_task = int(getattr(self, 'accel_threads_per_task', None)
                or self.cfg.config.get("adv_accel_threads_per_task", 3))
        except Exception:
            t.accel_threads_per_task = 3
        
        t.speed_enabled = self.sp_en.get()
        t.speed_min = max(0.5, min(2.0, float(self.sp_min.get() or 0.95)))  # ★ H1
        t.speed_max = max(0.5, min(2.0, float(self.sp_max.get() or 1.1)))  # ★ H1
        t.speed_pitch_keep = self.sp_keep.get()
        t.preencode_enabled = self.pre_en.get()
        t.preencode_bitrate = f"{self.pre_br_var.get().strip() or '6000'}k"
        
        t.frame_drop_enabled = self.dr_en.get()
        t.frame_drop_min = max(2, min(9999, int(self.dr_min.get() or 40)))  # ★ 钳制 2-9999
        t.frame_drop_max = max(2, min(9999, int(self.dr_max.get() or 50)))  # ★ 钳制 2-9999
        
        t.fps_enabled = self.fp_en.get()
        t.fps_min = int(self.fp_min.get() or 25)
        t.fps_max = int(self.fp_max.get() or 40)
        
        t.zoom_enabled = self.zm_en.get()
        t.zoom_scale = max(10.0, min(500.0, float(self.zm_sc.get() or 100.0)))  # ★ G5: 钳制 10%-500%
        
        t.blur_enabled = self.blur_en.get()
        t.blur_strength = max(1, min(100, int(self.blur_str.get() or 20)))  # ★ G4: 钳制 1-100
        t.rotation_enabled = self.rot_en.get()
        t.rotation_angle = float(self.rot_ang.get() or 0)
        t.bg_material_enabled = self.bg_mat_en.get()
        t.bg_material_path = self.bg_mat_e.get().strip()
        t.bg_material_mode = self.bg_mat_mode.get()
        try: t.bgm_volume_db = float(self.bgm_db_var.get() or 0)
        except Exception: t.bgm_volume_db = 0
        t.bgm_mix_mode = self.cfg.config.get("adv_bgm_mix_mode", "mix")
        
        t.border_enabled = self.bd_en.get()
        t.border_color = self.bd_color
        t.border_random_color = self.bd_rand.get()
        t.border_alpha = min(1.0, max(0.0, float(self.bd_a.get() or 1.0)))
        t.border_width = int(self.bd_w.get() or 20)
        t.border_style = self.bd_s.get()
        
        t.grid_enabled = self.gr_en.get()
        t.grid_color = self.gr_color
        t.grid_random_color = self.gr_rand.get()
        t.grid_alpha = min(1.0, max(0.0, float(self.gr_a.get() or 0.5)))
        t.grid_w = int(self.gr_w.get() or 100)
        t.grid_h = int(self.gr_h.get() or 100)
        t.grid_thickness = int(self.gr_th.get() or 2)
        
        # 🎨 变体增强字段
        self._read_variant_ui_to_task(t)
        
        self.prepare_combinations(t)
        
        # 自动应用预设颜色标签（如果从项目配置加载了颜色）
        if hasattr(self, '_preset_color_tag') and self._preset_color_tag:
            t.color_tag = self._preset_color_tag
        
        # #11 保存主窗口各片段的正则命名规则
        if hasattr(self, '_vid_naming_rules'):
            rules = {}
            for i in range(6):
                r = self._vid_naming_rules[i]
                if r:
                    rules[f"seg_{i}"] = r
            t.naming_regex_rules = rules
        
        self.task_queue.append(t)
        # 🔥 【新增】加入后立刻保存
        self.save_queue_to_disk() 
        
        # 更新界面
        self.upd_q_disp()
        self.log(f"✅ 任务加入并保存[ID:{t.task_id}]：{t.output_name} x{t.output_count} | [{self.get_tags(t)}]")

    def _on_update_ui(self):
        """槽函数：响应 _update_ui_signal，在主线程中刷新队列和进度条"""
        self.upd_q_disp()
        # ★ 任务状态变化时自动保存队列（节流：最多每 3 秒保存一次，避免磁盘抖动）
        _now = time.time()
        _last = getattr(self, '_last_auto_save_time', 0)
        if _now - _last >= 3:
            self._last_auto_save_time = _now
            try:
                self.save_queue_to_disk()
            except Exception:
                pass

    def upd_q_disp(self):
        """更新队列列表和底部进度条 (QTreeWidget版 + ETA)"""
        try:
            with getattr(self, 'job_lock', threading.Lock()):
                current_count = getattr(self, 'finished_job_count', 0)
                total_count = getattr(self, 'total_jobs_to_run', 1)
            if hasattr(self, 'progress_bar') and self.progress_bar:
                if total_count > 0:
                    percent = int((current_count / total_count) * 100)
                    self.progress_bar.setValue(percent)
                    self.progress_bar.setFormat(f"{percent}%  ({current_count}/{total_count})")
                else:
                    self.progress_bar.setValue(0); self.progress_bar.setFormat("%p%")
            # ETA (滑动窗口平均：用最近5条的平均耗时 + 全局平均加权混合 + 历史先验)
            if hasattr(self, 'stat_lbl'):
                if self.is_running and current_count > 0 and total_count > current_count:
                    elapsed = time.time() - getattr(self, '_synthesis_start_time', time.time())
                    global_avg = elapsed / current_count
                    # 如果有逐条完成时间记录，用最近 N 条的平均值（更稳定）
                    job_ts = getattr(self, '_job_finish_timestamps', [])
                    if len(job_ts) >= 3:
                        window = min(5, len(job_ts) - 1)
                        recent_durations = [job_ts[-i] - job_ts[-i-1] for i in range(1, window + 1)]
                        recent_avg = sum(recent_durations) / len(recent_durations)
                        recent_weight = min(0.7, current_count / max(total_count * 0.3, 1))
                        avg = recent_avg * recent_weight + global_avg * (1 - recent_weight)
                    else:
                        # ★ 前 1~2 条任务完成时，用历史先验值辅助估算(避免第一条的耗时偏差太大)
                        _hist_prior = getattr(self, '_hist_avg_per_job', None)
                        if _hist_prior and _hist_prior > 0:
                            # 历史权重随完成数衰减：第1条时70%历史+30%实际，之后快速切到实际
                            _h_weight = max(0.1, 0.7 - current_count * 0.3)
                            avg = _hist_prior * _h_weight + global_avg * (1 - _h_weight)
                        else:
                            avg = global_avg
                    remaining = avg * (total_count - current_count)
                    if remaining >= 3600: eta = f"{int(remaining//3600)}时{int((remaining%3600)//60)}分"
                    elif remaining >= 60: eta = f"{int(remaining//60)}分{int(remaining%60)}秒"
                    else: eta = f"{int(remaining)}秒"
                    self.stat_lbl.setText(f"⏱ 剩余 {eta} | {avg:.1f}s/条")
                    self.stat_lbl.setStyleSheet("color: #4488ff; font-size: 12px; font-weight: bold;")
                elif not self.is_running:
                    # 空闲时显示队列统计摘要
                    total_q = len(self.task_queue)
                    if total_q > 0:
                        waiting = sum(1 for t in self.task_queue if t.status == "等待中")
                        done = sum(1 for t in self.task_queue if t.status == "完成")
                        failed = sum(1 for t in self.task_queue if t.status in ("失败","错误"))
                        parts = [f"共{total_q}"]
                        if waiting: parts.append(f"等待{waiting}")
                        if done: parts.append(f"完成{done}")
                        if failed: parts.append(f"失败{failed}")
                        self.stat_lbl.setText(" | ".join(parts))
                        self.stat_lbl.setStyleSheet("color: #28a745; font-size: 12px; font-weight: bold;")
                    else:
                        self.stat_lbl.setText("就绪")
                        self.stat_lbl.setStyleSheet("color: #28a745; font-size: 12px; font-weight: bold;")
                else: self.stat_lbl.setText(f"{current_count}/{total_count}")
            # QTreeWidget
            if hasattr(self, 'qlb') and self.qlb:
                _auto_resize = self.cfg.config.get("adv_auto_resize_cols", True)
                if not _auto_resize:
                    self.qlb._suppress_resize = True  # ★ 抑制树重建期间的列宽变化
                # ★ 同步列头：预估模式切换时实时更新列头文字
                #   修复：self.qlb.HEADERS 是类常量永远 = "预估(条)"，
                #   用它做对比会导致"开→关"切换后列头卡在"预估(总)"不变。
                #   改成从 widget 当前实际列头读取。
                _eta_show_total = self.cfg.config.get("adv_eta_show_queue_total", False)
                _eta_col_label = "预估(总)" if _eta_show_total else "预估(条)"
                try:
                    _cur_hdr_text = self.qlb.headerItem().text(self.qlb.COL_ETA)
                except Exception:
                    _cur_hdr_text = self.qlb.HEADERS[self.qlb.COL_ETA]
                if _cur_hdr_text != _eta_col_label:
                    _cur_headers = list(self.qlb.HEADERS)
                    _cur_headers[self.qlb.COL_ETA] = _eta_col_label
                    self.qlb.setHeaderLabels(_cur_headers)
                self.qlb.setUpdatesEnabled(False)  # ★ 批量操作前暂停重绘，避免逐条添加触发刷新
                self.qlb.clear()
                total_tasks = len(self.task_queue)
                cri = current_count + 1 if current_count < total_count else 0
                tag_map = {"red":"🔴","orange":"🟠","yellow":"🟡","green":"🟢","blue":"🔵","purple":"🟣","pink":"🩷","brown":"🤎","black":"⬛","gray":"⚪","cyan":"🩵"}
                for i, t in enumerate(self.task_queue):
                    tid = getattr(t, 'task_id', 'no-id')
                    ctag = getattr(t, 'color_tag', '')
                    icon_map = {"等待中":"⏳","运行中":"🔄","变体中":"🎨","完成":"✅","失败":"❌","错误":"❌","已终止":"🛑","跳过":"⏭️","异常":"⚠️"}
                    icon = icon_map.get(t.status, "⏳")
                    idx_t = f"{cri}/{total_count}" if t.status=="运行中" else f"{i+1}/{total_tasks}"
                    combo = f"{t.global_total}种" if getattr(t,'global_total',0)>0 else ""
                    tags = self.get_tags(t).replace('\n',' ') if hasattr(self,'get_tags') else ""
                    name = str(t.output_name).replace('\n',' ')
                    # ★ #7 ETA列：显示每条任务的学习预估时长（可切换单条/队列总量）
                    _eta_s = self._eta_estimate(t) if hasattr(self, '_eta_estimate') else None
                    if _eta_s and t.status not in ("完成","失败","错误","已终止","跳过","变体中"):
                        _show_total = self.cfg.config.get("adv_eta_show_queue_total", False)
                        if _show_total:
                            # ★ 总预估 = ceil(条数 ÷ 并发) × 单条（与启动预估公式一致）
                            #   2条/3线程 → ceil(2/3)=1 → 1×单条 ≈ 实际墙钟
                            _combo_n = getattr(t, 'output_count', 1) or 1
                            _threads = max(1, getattr(self, 'max_threads', 1) or 1)
                            _eta_total = math.ceil(_combo_n / _threads) * _eta_s
                        else:
                            _eta_total = _eta_s
                        if _eta_total >= 3600: _eta_str = f"{int(_eta_total//3600)}h{int((_eta_total%3600)//60)}m"
                        elif _eta_total >= 60:  _eta_str = f"{int(_eta_total//60)}′{int(_eta_total%60)}″"
                        else:               _eta_str = f"{int(_eta_total)}s"
                    else:
                        _eta_str = ""
                    item = QTreeWidgetItem([tag_map.get(ctag,""), idx_t, icon, name,
                        f"x{t.output_count}", tags, combo, tid, t.status, _eta_str])
                    for c in (0,1,2,4,6,7,8,9): item.setTextAlignment(c, Qt.AlignCenter)
                    item.setTextAlignment(3, Qt.AlignLeft | Qt.AlignVCenter)
                    item.setTextAlignment(5, Qt.AlignLeft | Qt.AlignVCenter)
                    self.qlb.addTopLevelItem(item)
                    if t.status == "异常": self.qlb.itemconfig(i, fg='yellow')  # ★ #4 异常黄色
                    elif t.status in ("失败","错误","已终止"): self.qlb.itemconfig(i, fg='red')
                    elif t.status == "完成": self.qlb.itemconfig(i, fg='green')
                    elif t.status in ("运行中","变体中"): self.qlb.itemconfig(i, fg='blue')
                self.qlb.setUpdatesEnabled(True)  # ★ 恢复重绘（一次性刷新）
                # ★ 需求3: 队列重建后刷新选中计数
                try: self._update_queue_sel_count()
                except Exception: pass
            # ★ 主题刷新期间跳过 processEvents，防止事件循环重入
            if not getattr(self, '_theme_refreshing', False):
                QApplication.processEvents()
            # #13 根据高级设置决定是否自动调整列宽（重置所有列到默认宽度）
            if hasattr(self, 'qlb') and self.qlb:
                if _auto_resize:
                    self.qlb.reset_all_column_widths()
                self.qlb._suppress_resize = False  # ★ 恢复正常 resizeEvent
        except Exception as e: print(f"⚠️ 界面更新错误: {e}")


    def save_queue_to_disk(self):
        """ 【专用】将当前内存中的队列强制保存到 config/auto_queue.json """
        try:
            backup_path = get_app_data_path("auto_queue.json")
            
            # 🔥 【修改点】去掉了 if self.task_queue 的判断
            # 1. 无论队列是否为空，都尝试保存
            # 2. 复用 exp_q 的核心逻辑：将对象转为字典
            queue_data = [task.to_dict() for task in self.task_queue]
            
            with open(backup_path, 'w', encoding='utf-8') as f:
                json.dump(queue_data, f, ensure_ascii=False, indent=2)
                
            # self.log(f"💾 ✅ 实时保存：队列已更新")
            
        except Exception as e:
            self.log(f"❌ 🛑 实时保存失败：{e}")

    def _on_queue_double_click(self, item, column):
        """双击任务行进入编辑窗口"""
        if self.is_running:
            messagebox.showwarning("提示", "任务运行中无法编辑"); return
        idx = self.qlb.indexOfTopLevelItem(item)
        if 0 <= idx < len(self.task_queue):
            self.qlb.clearSelection(); item.setSelected(True)
            self.edit_task()

    def _open_output_folder(self):
        """打开选中任务的输出文件夹"""
        sel = self.qlb.curselection()
        if not sel: messagebox.showwarning("提示", "请先选择一个任务"); return
        od = getattr(self.task_queue[sel[0]], 'output_dir', '')
        if od and os.path.isdir(od):
            if sys.platform == 'win32': os.startfile(od)
            elif sys.platform == 'darwin': subprocess.Popen(['open', od])
            else: subprocess.Popen(['xdg-open', od])
        else: messagebox.showwarning("提示", f"输出目录不存在: {od}")

    def _retry_failed_tasks(self):
        """一键重试失败/已终止的任务"""
        count = 0
        for t in self.task_queue:
            if t.status in ("失败","错误","已终止","异常"):
                t.status = "等待中"; t.progress = 0; t.skipped = False; count += 1
        if count > 0:
            self.upd_q_disp(); self.save_queue_to_disk()
            self.log(f"🔄 已重置 {count} 个失败任务为等待中")
        else: messagebox.showinfo("提示", "没有找到失败的任务")

    def _locate_output_file(self):
        """在资源管理器中定位输出文件（高亮选中第一个匹配文件）"""
        sel = self.qlb.curselection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一个任务"); return
        task = self.task_queue[sel[0]]
        od = getattr(task, 'output_dir', '')
        if not od or not os.path.isdir(od):
            messagebox.showwarning("提示", f"输出目录不存在: {od}"); return
        # 查找以任务名开头的文件
        name = task.output_name
        found = None
        for f in os.listdir(od):
            if f.startswith(name) and f.lower().endswith(('.mp4','.mov','.avi','.mkv')):
                found = os.path.join(od, f)
                break
        if found and os.path.exists(found):
            # Windows: explorer /select, 高亮选中文件
            if sys.platform == 'win32':
                subprocess.Popen(['explorer', '/select,', os.path.normpath(found)])
            else:
                subprocess.Popen(['xdg-open', od])
            self.log(f"📍 已定位: {found}")
        else:
            # 没找到具体文件，打开文件夹
            if sys.platform == 'win32': os.startfile(od)
            else: subprocess.Popen(['xdg-open', od])
            self.log(f"📍 未找到以 '{name}' 开头的文件，已打开输出目录")

    def _toggle_skip_task(self):
        """#9 跳过/取消跳过选中任务"""
        sel = self.qlb.curselection()
        if not sel: return
        _skipped_names = []
        _unskipped_names = []
        for idx in sel:
            if 0 <= idx < len(self.task_queue):
                task = self.task_queue[idx]
                task.skipped = not getattr(task, 'skipped', False)
                _name = getattr(task, 'output_name', f'任务{idx+1}')
                if task.skipped:
                    task.status = "跳过"
                    _skipped_names.append(_name)
                else:
                    task.status = "等待中"
                    _unskipped_names.append(_name)
        if _skipped_names:
            self.log(f"⏭️ 已跳过 {len(_skipped_names)} 个任务：{', '.join(_skipped_names[:5])}{'...' if len(_skipped_names) > 5 else ''}")
        if _unskipped_names:
            self.log(f"▶️ 已取消跳过 {len(_unskipped_names)} 个任务：{', '.join(_unskipped_names[:5])}{'...' if len(_unskipped_names) > 5 else ''}")
        self.upd_q_disp()
        self.save_queue_to_disk()

    def _set_color_tag(self, tag_value):
        """设置选中任务的颜色标签"""
        sel = self.qlb.curselection()
        if not sel: return
        for idx in sel:
            if 0 <= idx < len(self.task_queue): self.task_queue[idx].color_tag = tag_value
        self.upd_q_disp(); self.save_queue_to_disk()

    def _compare_task_params(self):
        """参数差异对比"""
        sel = self.qlb.curselection()
        if len(sel) != 2: messagebox.showwarning("提示", "请选择恰好两个任务进行对比"); return
        t1, t2 = self.task_queue[sel[0]], self.task_queue[sel[1]]
        fields = [("输出分辨率","output_resolution"),("码率最小","bitrate_min"),("码率最大","bitrate_max"),
            ("合成模式","combine_mode"),("视频变速","speed_enabled"),("变速(小)","speed_min"),("变速(大)","speed_max"),
            ("同步变调","speed_pitch_keep"),("前置编码","preencode_enabled"),("抽帧","frame_drop_enabled"),
            ("帧率","fps_enabled"),("缩放","zoom_enabled"),("缩放比例","zoom_scale"),
            ("背景模糊","blur_enabled"),("模糊强度","blur_strength"),("旋转","rotation_enabled"),("旋转角度","rotation_angle"),
            ("边框","border_enabled"),("边框宽度","border_width"),("边框颜色","border_color"),
            ("网格","grid_enabled"),("网格线宽","grid_thickness"),("BGM","bgm_enabled"),("BGM音量","bgm_volume_db"),
            ("片头","opening_enabled"),("片尾","ending_enabled"),("背景素材","bg_material_enabled"),("颜色标签","color_tag")]
        diffs = [(l, str(getattr(t1,f,"N/A")), str(getattr(t2,f,"N/A"))) for l,f in fields if getattr(t1,f,"N/A") != getattr(t2,f,"N/A")]
        dlg = QDialog(self); dlg.setWindowTitle("参数差异对比"); dlg.resize(550, 400)
        lay = QVBoxLayout(dlg)
        if not diffs: lay.addWidget(QLabel("✅ 两个任务的参数完全相同"))
        else:
            table = QTreeWidget(); table.setHeaderLabels(["参数", f"任务1: {t1.output_name}", f"任务2: {t2.output_name}"])
            table.setRootIsDecorated(False); table.setAlternatingRowColors(True)
            for l, v1, v2 in diffs:
                it = QTreeWidgetItem([l, v1, v2]); it.setForeground(1, QColor('#ff8844')); it.setForeground(2, QColor('#4488ff'))
                table.addTopLevelItem(it)
            table.header().setSectionResizeMode(0, QHeaderView.ResizeToContents); table.header().setStretchLastSection(True)
            lay.addWidget(table); lay.addWidget(QLabel(f"共 {len(diffs)} 项差异"))
        info = QLabel(f"💡 仅显示有差异的参数项 (共{len(diffs)}项不同)")
        info.setStyleSheet("font-size: 10px; color: gray;")
        lay.addWidget(info)
        btn = QPushButton("关闭"); btn.clicked.connect(dlg.accept); lay.addWidget(btn)
        dlg.exec()

    def _batch_modify_params(self):
        """批量参数修改 - 三态逻辑 (中间态=不修改)"""
        sel = self.qlb.curselection()
        if not sel: messagebox.showwarning("提示", "请先选择要修改的任务"); return
        dlg = QDialog(self); dlg.setWindowTitle(f"批量修改参数 ({len(sel)}个任务)"); dlg.resize(560, 800)
        # ★ 三态复选框样式 - 使用统一检测函数，解决「跟随系统」模式下三态 CSS 为空的问题
        _tristate_style = _get_tristate_css()
        # 追加 disabled 状态样式
        if _get_effective_theme() == 'light':
            _tristate_style += "\nQCheckBox:disabled { color: #999999; }"
        else:
            _tristate_style += "\nQCheckBox:disabled { color: #666666; }"
        dlg.setStyleSheet(_tristate_style)
        ml = QVBoxLayout(dlg); ml.setSpacing(8); ml.setContentsMargins(12, 12, 12, 12)
        tip = QLabel("💡 🟠 橙色 = 不修改  |  ✓ 蓝色勾选 = 启用/修改  |  ⬜ 灰色空 = 禁用")
        tip.setStyleSheet("font-size: 11px; color: gray; padding: 4px;")
        ml.addWidget(tip)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        fw = QWidget(); main_grid = QHBoxLayout(fw); main_grid.setSpacing(12)
        left_col = QVBoxLayout(); left_col.setSpacing(3)
        right_col = QVBoxLayout(); right_col.setSpacing(3)
        main_grid.addLayout(left_col); main_grid.addLayout(right_col)
        ctrls = {}
        def add_section(title, col):
            lbl = QLabel(title); lbl.setStyleSheet("font-weight: bold; font-size: 12px; padding: 6px 0 2px 0; color: #4488ff;")
            col.addWidget(lbl)
        def add_bool(label, field, col):
            r = QHBoxLayout(); r.setContentsMargins(4, 0, 0, 0)
            cb = QCheckBox(label); cb.setTristate(True); cb.setCheckState(Qt.PartiallyChecked)
            r.addWidget(cb); r.addStretch(); col.addLayout(r); ctrls[field] = ('bool', cb)
        def add_val(label, field, dv, suffix, col):
            r = QHBoxLayout(); r.setContentsMargins(4, 0, 0, 0)
            cb = QCheckBox(label); cb.setTristate(True); cb.setCheckState(Qt.PartiallyChecked)
            e = QLineEdit(str(dv)); e.setFixedWidth(65); e.setEnabled(False)
            # 只有勾选(Checked)时才启用输入框，中间态和未选中都禁用
            def on_state(s, entry=e):
                sv = s.value if hasattr(s, 'value') else int(s)
                entry.setEnabled(sv == 2)
            cb.stateChanged.connect(on_state)
            r.addWidget(cb); r.addWidget(e)
            if suffix: r.addWidget(QLabel(suffix))
            r.addStretch(); col.addLayout(r); ctrls[field] = ('value', cb, e)
        # 左列: 视频处理 + 数值
        add_section("🎬 视频处理", left_col)
        for l,f in [("视频变速","speed_enabled"),("视频抽帧","frame_drop_enabled"),("视频帧率","fps_enabled"),
            ("视频缩放","zoom_enabled"),("背景模糊","blur_enabled"),("视频旋转","rotation_enabled"),
            ("前置编码","preencode_enabled"),("边框","border_enabled"),("网格","grid_enabled"),
            ("边框随机色","border_random_color"),("网格随机色","grid_random_color")]: add_bool(l, f, left_col)
        add_section("🔢 数值参数", left_col)
        for l,f,d,s in [("缩放比例","zoom_scale","100","%"),("模糊强度","blur_strength","20",""),("旋转角度","rotation_angle","0","°"),
            ("码率最小","bitrate_min","4000","k"),("码率最大","bitrate_max","6000","k"),("BGM音量","bgm_volume_db","0","dB"),
            ("合成条数","output_count","10","条")]: add_val(l, f, d, s, left_col)  # ★ #19 新增：批量修改合成条数
        left_col.addStretch()
        # 右列: 资源 + 贴纸
        add_section("📦 资源开关", right_col)
        for l,f in [("BGM","bgm_enabled"),("片头","opening_enabled"),("片尾","ending_enabled"),("背景素材","bg_material_enabled")]: add_bool(l, f, right_col)
        add_section("🏷️ 贴纸", right_col)
        for i in range(4):
            add_bool(f"贴纸{i+1}", f"sticker_enabled_{i}", right_col)
        right_col.addStretch()
        scroll.setWidget(fw); ml.addWidget(scroll, 1)
        # 颜色标签
        tag_frame = QGroupBox("颜色标签")
        tag_lay = QHBoxLayout(tag_frame)
        tc = QComboBox(); tc.addItems([
            "不修改",
            "🔴 红色","🟠 橙色","🟡 黄色","🟢 绿色","🔵 蓝色","🟣 紫色",
            "🩷 粉色","🤎 棕色","⬛ 黑色","⚪ 灰色","🩵 青色","⬜ 清除"
        ])
        tag_lay.addWidget(tc); tag_lay.addStretch()
        ml.addWidget(tag_frame)
        # 按钮 + 重置状态复选框
        br = QHBoxLayout()
        _reset_cb = QCheckBox("修改后重置任务状态为【等待中】")
        _reset_cb.setChecked(True)
        _reset_cb.setToolTip("勾选后，被修改的任务状态会重置为等待中，方便重新合成。\n如果只是改颜色标签，可以取消勾选。")
        br.addWidget(_reset_cb)
        br.addStretch()
        ab = QPushButton("✅ 应用修改"); ab.setFixedHeight(32); ab.setStyleSheet("font-weight: bold;")
        cb2 = QPushButton("取消"); cb2.setFixedHeight(32)
        cb2.clicked.connect(dlg.reject); br.addWidget(ab); br.addWidget(cb2)
        ml.addLayout(br)
        def do_apply():
            m = 0
            for idx in sel:
                if idx >= len(self.task_queue): continue
                task = self.task_queue[idx]
                for field, ci in ctrls.items():
                    if ci[0] == 'bool':
                        s = ci[1].checkState()
                        sv = s.value if hasattr(s, 'value') else int(s)
                        if sv == 1: continue
                        # 贴纸特殊处理(列表字段)
                        if field.startswith('sticker_enabled_'):
                            si = int(field.split('_')[-1])
                            task.sticker_enableds[si] = (sv == 2)
                        else:
                            setattr(task, field, sv == 2)
                    elif ci[0] == 'value':
                        _vs = ci[1].checkState(); _sv2 = _vs.value if hasattr(_vs,'value') else int(_vs)
                        if _sv2 != 2: continue  # 只有 Checked(2) 才应用，PartiallyChecked(1) 跳过
                        vs = ci[2].text().strip()
                        try:
                            if '.' in vs: setattr(task, field, float(vs))
                            elif vs.endswith('k'): setattr(task, field, vs)
                            else: setattr(task, field, int(vs))
                        except Exception: setattr(task, field, vs)
                # ★ 颜色标签索引与下拉框 12 项严格对齐
                #   0=不修改（跳过） / 1-11=11种颜色 / 12=清除
                ti = tc.currentIndex()
                tm = {1:"red", 2:"orange", 3:"yellow", 4:"green", 5:"blue", 6:"purple",
                      7:"pink", 8:"brown", 9:"black", 10:"gray", 11:"cyan", 12:""}
                if ti in tm:
                    task.color_tag = tm[ti]
                # ★ 根据复选框决定是否重置状态
                if _reset_cb.isChecked():
                    task.status = "等待中"
                    task.progress = 0
                    task.skipped = False  # ★ 清除跳过标志
                m += 1
            self.upd_q_disp(); self.save_queue_to_disk()
            _reset_msg = "，已重置状态" if _reset_cb.isChecked() else ""
            self.log(f"✅ 批量修改了 {m} 个任务的参数{_reset_msg}"); dlg.accept()
        ab.clicked.connect(do_apply); dlg.exec()

    def sync_queue_with_ui(self):
        """
        【健壮版】通过唯一 ID 同步界面和内存状态
        不再依赖文件名解析，彻底解决文件名包含特殊字符导致的同步失败
        """
        if not hasattr(self, 'task_queue') or not hasattr(self, 'qlb') or not self.qlb:
            return

        mismatch_count = 0
        ui_tasks_map = {} # 存储结构：{ "task_id": {"index": i, "status_str": "..."} }

        # 1. 扫描界面 Listbox，提取 ID 和 当前显示的状态
        for i in range(self.qlb.topLevelItemCount()):
            tw_item = self.qlb.topLevelItem(i)
            if not tw_item: continue
            task_id = tw_item.text(self.qlb.COL_ID)
            if not task_id: continue
            st = tw_item.text(self.qlb.COL_STATE)
            current_ui_status = st if st in ("等待中","运行中","变体中","完成","失败","错误","已终止","异常") else "未知"
            ui_tasks_map[task_id] = {"index": i, "status": current_ui_status}

        # 2. 遍历内存队列，对比状态并修正
        for task in self.task_queue:
            tid = getattr(task, 'task_id', None)
            if not tid:
                continue
                
            if tid in ui_tasks_map:
                ui_status = ui_tasks_map[tid]['status']
                mem_status = task.status # 假设 task 对象有 .status 属性
                
                # 🚨 核心修复逻辑：
                # 场景：用户右键重置了状态，界面变成了"等待中" (⏳)，但内存里还是"完成"
                # 此时必须以界面为准，强制将内存改回"等待中"，防止合成时跳过
                if ui_status == "等待中" and mem_status != "等待中":
                    print(f"🔧 自动校准：发现 ID [{tid}] 状态不一致 (内存:{mem_status} -> 界面:等待中)。强制重置为等待中。")
                    task.status = "等待中"
                    mismatch_count += 1
                
                # 可选反向修正：如果界面显示完成，但内存是等待中（通常不需要，除非有外部进程修改了界面）
                # elif ui_status == "完成" and mem_status == "等待中":
                #     task.status = "完成"
                #     mismatch_count += 1

        if mismatch_count > 0:
            msg = f"🔧 自动校准完成：修正了 {mismatch_count} 个任务的状态不一致问题。"
            self.log(msg)
            print(msg)
        else:
            # 静默成功，或者只在调试模式打印
            # print("✅ 状态检查：所有任务状态一致。")
            pass
            
    def show_q_menu(self, event):  # Legacy - use _show_q_menu_at instead
        # ✅ [新增] 运行中禁止删除
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法使用右键功能！")
            return
        """处理右键点击事件"""
        # 1. 获取鼠标点击位置的索引
        index = self.qlb.nearest(event.y)
        
        # 2. 获取当前所有选中的索引
        selection = self.qlb.curselection()
        
        # 3. 如果点击的行不在当前选中范围内，则只选中这一行
        if index not in selection:
            self.qlb.selection_clear(0, "end")
            self.qlb.selection_set(index)
            self.qlb.activate(index)
        
        # 4. 弹出菜单
        try:
            self.q_menu.exec()
        finally:
            pass
            
    #def copy_selected_paths(self):
        #"""复制选中任务的路径到剪贴板"""
        #selections = self.qlb.curselection()
        #if not selections:
            #return
        
        #paths = []
        #for idx in selections:
            #task = self.task_queue[idx]
            ## 假设您的任务对象有一个 input_file 或 file_path 属性
            ## 请根据实际属性名修改 task.input_file
            #if hasattr(task, 'input_file'):
                #paths.append(task.input_file)
            #elif hasattr(task, 'file_path'):
                #paths.append(task.file_path)
        
        #if paths:
            ## 使用 root 的 clipboard 功能
            #self.clipboard_clear()
            #self.clipboard_append('\n'.join(paths))
            #self.log(f"📋 已复制 {len(paths)} 个文件路径到剪贴板")
        #else:
            #messagebox.showinfo("提示", "选中的任务没有有效的文件路径")

    def edit_task(self):
        # 获取所有选中的索引
        sel = self.qlb.curselection()
        
        # 如果没有选中任何项，直接返回
        if not sel: 
            return
            
        # ✅ [新增] 全局锁检查：只要系统处于运行状态，禁止编辑任何任务
        if self.is_running:
            messagebox.showwarning("提示", "合成任务正在进行中，禁止编辑队列！\n请点击【停止】按钮后再试。")
            return
        
        # 【新增】如果选中了多个任务，提示用户一次只能编辑一个
        if len(sel) > 1:
            messagebox.showwarning("提示", "一次只能编辑一个任务，请取消多余的选择")
            return
            
        # 获取第一个选中项的索引和数据
        idx = sel[0]
        t = self.task_queue[idx]
        
        # 检查状态
        if t.status == "运行中": 
            messagebox.showwarning("提示", "运行中不可编辑")
            return
            
        # 打开编辑对话框
        dlg = QueueEditDialog(self, t)
        dlg.exec()
        
        # 如果用户确认修改
        if dlg.modified_task:
            nt = dlg.modified_task
            # 重置运行时状态
            nt.status, nt.progress = "等待中", 0
            nt.used_resources = {k:[] for k in ["bgm","opening","ending","sticker"]}
            nt.used_segment_files = {i:[] for i in range(6)}
            nt.resource_usage_count = {k:{} for k in ["bgm","opening","ending","sticker"]}
            
            # 重新准备资源组合
            self.prepare_combinations(nt)
            
            # 更新队列
            self.task_queue[idx] = nt
            # 🔥 【新增】更新后立刻保存
            self.save_queue_to_disk()    
            self.upd_q_disp()
            self.log(f"✏️ 任务 #{idx+1} 已更新并保存")
            
    def batch_replace_path(self):
        """批量替换任务中的文件夹路径"""
        if not self.task_queue:
            messagebox.showinfo("提示", "队列为空", parent=self)
            return
        selected_indices = self.qlb.curselection()
        if not selected_indices:
            messagebox.showwarning("提示", "请先选中要修改的任务", parent=self)
            return
        
        # 收集选中任务的所有路径（含输出目录）
        all_paths = set()
        for idx in selected_indices:
            if idx >= len(self.task_queue): continue
            t = self.task_queue[idx]
            for seg in t.video_segments:
                if seg: all_paths.add(seg)
            for attr in ['bgm_path', 'opening_path', 'ending_path', 'bg_material_path', 'output_dir']:
                v = getattr(t, attr, '')
                if v: all_paths.add(v)
            for d in t.sticker_dirs:
                if d: all_paths.add(d)
        
        if not all_paths:
            messagebox.showinfo("提示", "选中的任务没有任何路径可替换", parent=self)
            return
        
        find_str = simpledialog.askstring("批量替换路径", f"查找路径片段（当前共 {len(all_paths)} 个不同路径）:", parent=self)
        if not find_str: return
        replace_str = simpledialog.askstring("批量替换路径", "替换为:", parent=self)
        if replace_str is None: return
        
        updated = 0
        for idx in selected_indices:
            if idx >= len(self.task_queue): continue
            t = self.task_queue[idx]
            for i in range(6):
                if t.video_segments[i] and find_str in t.video_segments[i]:
                    t.video_segments[i] = t.video_segments[i].replace(find_str, replace_str); updated += 1
            for attr in ['bgm_path', 'opening_path', 'ending_path', 'bg_material_path', 'output_dir']:
                v = getattr(t, attr, '')
                if v and find_str in v:
                    setattr(t, attr, v.replace(find_str, replace_str)); updated += 1
            for i in range(len(t.sticker_dirs)):
                if t.sticker_dirs[i] and find_str in t.sticker_dirs[i]:
                    t.sticker_dirs[i] = t.sticker_dirs[i].replace(find_str, replace_str); updated += 1
        
        self.save_queue_to_disk()
        self.upd_q_disp()
        if updated > 0:
            # 重新计算组合数
            for idx in selected_indices:
                if idx < len(self.task_queue):
                    try: self.prepare_combinations(self.task_queue[idx])
                    except Exception: pass
            self.upd_q_disp()
            messagebox.showinfo("完成", f"批量替换成功！共修改 {updated} 个路径", parent=self)
            self.log(f"✅ 批量路径替换完成：{updated} 处修改")
        else:
            messagebox.showinfo("提示", "未找到匹配的路径内容", parent=self)

    def batch_replace_naming(self):
        """批量替换命名（字符替换）"""
        if not self.task_queue:
            messagebox.showinfo("提示", "队列为空", parent=self)
            return

        selected_indices = self.qlb.curselection()
        if not selected_indices:
            messagebox.showwarning("提示", "请先选中任务", parent=self)
            return

        # 确认弹窗
        if not messagebox.askyesno("确认批量重命名", 
                                   "即将批量修改任务名称。\n"
                                   "这将直接覆盖原有名称。\n"
                                   "确定要继续吗？", parent=self):
            return

        # 👇 把导入放回函数内部，彻底解决 NameError

        # 输入查找内容
        find_str = simpledialog.askstring("批量重命名", "查找内容 (旧文本):", parent=self)
        if find_str is None or find_str.strip() == "":
            messagebox.showwarning("提示", "查找内容不能为空", parent=self)
            return
            
        # 输入替换内容
        replace_str = simpledialog.askstring("批量重命名", "替换为 (新文本):\n（留空则删除匹配内容）", parent=self)
        if replace_str is None:
            return

        # 执行替换
        updated_count = 0
        for idx in selected_indices:
            if idx >= len(self.task_queue):
                continue
                
            task = self.task_queue[idx]
            old_name = task.output_name
            new_name = old_name.replace(find_str, replace_str)
            
            if old_name != new_name:
                task.output_name = new_name
                updated_count += 1

        # 保存刷新
        self.save_queue_to_disk()
        self.upd_q_disp()

        # 结果反馈
        if updated_count > 0:
            messagebox.showinfo("完成", f"批量重命名成功！\n共更新 {updated_count} 个任务", parent=self)
            self.log(f"✅ 批量重命名完成，共更新并保存 {updated_count} 个任务")
        else:
            messagebox.showinfo("提示", "未找到任何匹配内容，未做任何修改", parent=self)
            self.log("ℹ️ 批量重命名：未找到匹配内容，无修改")

    def _batch_rename_and_path(self):
        """批量修改（命名/路径）- 复选框选择修改内容"""
        sel = self.qlb.curselection()
        if not sel:
            messagebox.showwarning("提示", "请先选中要修改的任务"); return
        
        dlg = QDialog(self); dlg.setWindowTitle(f"批量修改 ({len(sel)}个任务)"); dlg.setFixedSize(500, 480)
        # 确保可勾选 GroupBox 在 dark/light 模式下可见（system 主题不覆盖）
        _cur_theme = getattr(self, '_current_theme', 'dark')
        if _cur_theme != 'system':
            dlg.setStyleSheet("""
                QGroupBox::indicator { width: 16px; height: 16px; }
                QGroupBox::indicator:unchecked { border: 2px solid #999; border-radius: 3px; background: transparent; }
                QGroupBox::indicator:checked { border: 2px solid #1f6aa5; border-radius: 3px; background: #1f6aa5; }
            """)
        lay = QVBoxLayout(dlg); lay.setSpacing(10); lay.setContentsMargins(16, 16, 16, 16)
        
        # 重命名区
        rename_group = QGroupBox("📝 批量重命名")
        rename_group.setCheckable(True); rename_group.setChecked(False)
        rg_lay = QGridLayout(rename_group); rg_lay.setSpacing(6)
        rg_lay.addWidget(QLabel("查找:"), 0, 0)
        rename_find = QLineEdit(); rename_find.setPlaceholderText("旧文本"); rg_lay.addWidget(rename_find, 0, 1)
        rg_lay.addWidget(QLabel("替换:"), 1, 0)
        rename_replace = QLineEdit(); rename_replace.setPlaceholderText("新文本（留空=删除）"); rg_lay.addWidget(rename_replace, 1, 1)
        lay.addWidget(rename_group)
        
        # 路径替换区
        path_group = QGroupBox("📂 批量替换路径")
        path_group.setCheckable(True); path_group.setChecked(False)
        pg_lay = QGridLayout(path_group); pg_lay.setSpacing(6)
        pg_lay.addWidget(QLabel("查找:"), 0, 0)
        path_find = _DnDPathLineEdit(); path_find.setPlaceholderText("旧路径片段（支持拖入文件夹）"); pg_lay.addWidget(path_find, 0, 1)
        pg_lay.addWidget(QLabel("替换:"), 1, 0)
        path_replace = _DnDPathLineEdit(); path_replace.setPlaceholderText("新路径片段（支持拖入文件夹）"); pg_lay.addWidget(path_replace, 1, 1)
        lay.addWidget(path_group)
        
        # ★ #5 强制替换输出目录区
        force_group = QGroupBox("📁 强制替换所有选中任务的输出目录")
        force_group.setCheckable(True); force_group.setChecked(False)
        fg_lay = QGridLayout(force_group); fg_lay.setSpacing(6)
        fg_lay.addWidget(QLabel("新输出目录:"), 0, 0)
        force_out_edit = _DnDPathLineEdit()
        force_out_edit.setPlaceholderText("拖入文件夹或点击选择 - 将覆盖所有选中任务的 output_dir")
        fg_lay.addWidget(force_out_edit, 0, 1)
        force_sel_btn = QPushButton("选择"); force_sel_btn.setFixedWidth(50)
        def _sel_force_out():
            _p = QFileDialog.getExistingDirectory(dlg, "选择新输出目录")
            if _p: force_out_edit.setText(_p)
        force_sel_btn.clicked.connect(_sel_force_out)
        fg_lay.addWidget(force_sel_btn, 0, 2)
        lay.addWidget(force_group)
        
        lay.addStretch()
        btn_row = QHBoxLayout()
        btn_apply = QPushButton("✅ 应用修改"); btn_apply.setFixedHeight(32); btn_apply.setStyleSheet("font-weight: bold;")
        btn_cancel = QPushButton("取消"); btn_cancel.setFixedHeight(32); btn_cancel.setProperty("cssClass", "secondary")
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addStretch(); btn_row.addWidget(btn_apply); btn_row.addWidget(btn_cancel)
        lay.addLayout(btn_row)
        
        def do_apply():
            total_changes = 0
            # 批量重命名
            if rename_group.isChecked():
                find_s = rename_find.text()
                if not find_s:
                    messagebox.showwarning("提示", "重命名查找内容不能为空", parent=dlg); return
                repl_s = rename_replace.text()
                for idx in sel:
                    if idx < len(self.task_queue):
                        t = self.task_queue[idx]
                        new_name = t.output_name.replace(find_s, repl_s)
                        if new_name != t.output_name:
                            t.output_name = new_name; total_changes += 1
            # 批量路径替换
            if path_group.isChecked():
                find_p = path_find.text()
                if not find_p:
                    messagebox.showwarning("提示", "路径查找内容不能为空", parent=dlg); return
                repl_p = path_replace.text() or ""
                # 预检：模拟替换后检查路径是否存在
                bad_paths = []
                for idx in sel:
                    if idx >= len(self.task_queue): continue
                    t = self.task_queue[idx]
                    for seg in t.video_segments:
                        if seg and find_p in seg:
                            new_p = seg.replace(find_p, repl_p)
                            if not os.path.exists(new_p): bad_paths.append(new_p)
                    for attr in ['bgm_path','opening_path','ending_path','bg_material_path','output_dir']:
                        v = getattr(t, attr, '')
                        if v and find_p in v:
                            new_p = v.replace(find_p, repl_p)
                            if not os.path.exists(new_p): bad_paths.append(new_p)
                if bad_paths:
                    bad_sample = "\n".join(bad_paths[:5])
                    extra = f"\n... 等共 {len(bad_paths)} 个" if len(bad_paths) > 5 else ""
                    if not messagebox.askyesno("⚠ 路径警告",
                        f"替换后以下路径不存在：\n\n{bad_sample}{extra}\n\n是否仍然继续替换？", parent=dlg):
                        return
                for idx in sel:
                    if idx >= len(self.task_queue): continue
                    t = self.task_queue[idx]
                    for i in range(6):
                        if t.video_segments[i] and find_p in t.video_segments[i]:
                            t.video_segments[i] = t.video_segments[i].replace(find_p, repl_p); total_changes += 1
                    for attr in ['bgm_path','opening_path','ending_path','bg_material_path','output_dir']:
                        v = getattr(t, attr, '')
                        if v and find_p in v:
                            setattr(t, attr, v.replace(find_p, repl_p)); total_changes += 1
                    for i in range(len(t.sticker_dirs)):
                        if t.sticker_dirs[i] and find_p in t.sticker_dirs[i]:
                            t.sticker_dirs[i] = t.sticker_dirs[i].replace(find_p, repl_p); total_changes += 1
            
            # ★ #5 强制替换输出目录
            if force_group.isChecked():
                _new_out = force_out_edit.text().strip()
                if not _new_out:
                    messagebox.showwarning("提示", "新输出目录不能为空", parent=dlg); return
                if not os.path.isdir(_new_out):
                    if not messagebox.askyesno("路径不存在", f"目录不存在:\n{_new_out}\n\n是否仍然替换?", parent=dlg):
                        return
                for idx in sel:
                    if idx < len(self.task_queue):
                        self.task_queue[idx].output_dir = _new_out
                        total_changes += 1
            
            if total_changes == 0 and (rename_group.isChecked() or path_group.isChecked() or force_group.isChecked()):
                messagebox.showinfo("提示", "未找到匹配内容，无修改", parent=dlg); return
            if not rename_group.isChecked() and not path_group.isChecked() and not force_group.isChecked():
                messagebox.showwarning("提示", "请至少勾选一个修改项", parent=dlg); return
            
            # 重算组合数
            for idx in sel:
                if idx < len(self.task_queue):
                    try: self.prepare_combinations(self.task_queue[idx])
                    except Exception: pass
            self.save_queue_to_disk(); self.upd_q_disp()
            self.log(f"✅ 批量修改完成：{total_changes} 处变更")
            dlg.accept()
        
        btn_apply.clicked.connect(do_apply)
        dlg.exec()

    def del_task(self):
        # ✅ [新增] 运行中禁止删除
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法删除任务！")
            return
            
        # 获取所有选中的索引
        selections = self.qlb.curselection()
        if not selections:
            messagebox.showwarning("提示", "请先选择要删除的任务")
            return
        
        if messagebox.askyesno("确认", f"确定要删除选中的 {len(selections)} 个任务吗？"):
            # 必须逆序删除，否则删除前面的会影响后面的索引
            for index in sorted(selections, reverse=True):
                del self.task_queue[index]
                
            # 🔥 【新增】删除后立刻保存
            self.save_queue_to_disk() 
            self.upd_q_disp()
            self.log(f"🗑️ 已删除 {len(selections)} 个任务")
    
    def duplicate_task(self):
        # ✅ [新增] 运行中禁止复制
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法复制任务！")
            return
    
        """复制选中的任务到队列末尾"""
        # 1. 获取选中的索引
        selection = self.qlb.curselection()
        if not selection:
            messagebox.showwarning("提示", "请先在队列中选择一个或多个要复制的任务")
            return
        
        # 2. 收集要复制的任务对象
        # 排序以确保按顺序复制
        tasks_to_copy = []
        for idx in sorted(selection):
            if 0 <= idx < len(self.task_queue):
                tasks_to_copy.append(self.task_queue[idx])
        
        if not tasks_to_copy:
            return

        new_count = 0
        # 3. 执行深拷贝并添加
        for original_task in tasks_to_copy:
            try:
                # 深拷贝整个任务对象
                new_task = copy.deepcopy(original_task)
                
                # 重置状态
                new_task.status = "等待中"
                new_task.progress = 0
                
                # 修改输出名称，防止文件名冲突
                # 格式：原名_副本N (例如：video_副本1)
                new_task.output_name = f"{original_task.output_name}_副本{new_count+1}"
                
                # 加入队列
                self.task_queue.append(new_task)
                new_count += 1
                
            except Exception as e:
                self.log(f"❌ 复制任务失败：{e}")
                import traceback
                traceback.print_exc()
                continue
        
        # 4. 刷新界面
        # 🔥 【新增】删除后立刻保存
        self.save_queue_to_disk() 
        self.upd_q_disp()
        self.log(f"✅ 成功复制 {new_count} 个任务")
        
        # 5. 自动选中并滚动到新添加的任务
        if new_count > 0:
            self.qlb.selection_clear(0, "end")
            start_idx = len(self.task_queue) - new_count
            for i in range(start_idx, len(self.task_queue)):
                self.qlb.selection_set(i)
            self.qlb.see(len(self.task_queue) - 1) # 滚动到底部

    def clear_task(self):
        # ✅ [新增] 运行中禁止清空
        if self.is_running:
            messagebox.showwarning("提示", "任务正在运行中，无法清空任务列表！")
            return
        _auto_save = self.cfg.config.get("adv_clear_queue_auto_save", False)
        if _auto_save:
            _msg = "确定要清空队列吗？\n\n⚠️ 清空后将立即保存，无法恢复！"
        else:
            _msg = "确定要清空队列吗？\n\n💡 当前设置：清空后不自动保存，重启程序可恢复。"
        if messagebox.askyesno("确认清空", _msg): 
            self.task_queue.clear()
            if _auto_save:
                self.save_queue_to_disk()
            self.upd_q_disp()
            self.log("🗑️ 队列已清空" + ("（已保存）" if _auto_save else "（未保存，重启可恢复）"))

    def exp_q(self):
        if not self.task_queue: return
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON","*.json")])
        if p:
            with open(p, 'w', encoding='utf-8') as f: json.dump([t.to_dict() for t in self.task_queue], f, ensure_ascii=False, indent=2)
            self.log(f"💾 导出成功：{p}")

    def imp_q(self):
        p = filedialog.askopenfilename(filetypes=[("JSON","*.json")])
        if p:
            with open(p, 'r', encoding='utf-8') as f: data = json.load(f)
            # ★ 导入前先收集当前已有的 task_id，避免与现有队列碰撞
            import uuid as _uuid
            existing_ids = {getattr(t, 'task_id', '') for t in self.task_queue if getattr(t, 'task_id', '')}
            _fixed = 0
            for d in data: 
                t = VideoMergeTask.from_dict(d)
                # ★ 导入队列状态强制为"等待中"（导入的是配置，不是运行状态）
                t.status = "等待中"
                t.progress = 0
                # 【兼容旧版本队列】校验 task_id 唯一性和有效性
                tid = getattr(t, 'task_id', '') or ''
                if (not tid) or len(tid) < 8 or tid in existing_ids:
                    while True:
                        new_id = str(_uuid.uuid4())[:8]
                        if new_id not in existing_ids:
                            break
                    t.task_id = new_id
                    _fixed += 1
                existing_ids.add(t.task_id)
                self.prepare_combinations(t)
                self.task_queue.append(t)
            self.upd_q_disp()
            if _fixed > 0:
                self.log(f"📂 导入 {len(data)} 个任务（修复了 {_fixed} 个ID冲突，兼容旧版本数据）")
            else:
                self.log(f"📂 导入 {len(data)} 个任务")

    # ========== 核心合成逻辑 (NAS 优化版) ==========
    def get_video_info(self, fp):
        cmd = [self.nvidia.ffmpeg_path, "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", fp]
        try:
            si = None
            if os.name=='nt': si=subprocess.STARTUPINFO(); si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, startupinfo=si)
            if not res.stdout.strip(): raise ValueError("Empty")
            d = json.loads(res.stdout)
            vs = next((s for s in d.get('streams',[]) if s['codec_type']=='video'), None)
            fmt = d.get('format',{})
            if vs:
                nb = vs.get('nb_frames')
                fr = int(nb) if nb and nb!='N/A' else int(float(fmt.get('duration',0)) * (eval(vs.get('r_frame_rate','30/1').replace('/','/')) if '/' in vs.get('r_frame_rate','30/1') else 30))
                return {"frames": max(1,fr), "duration": float(fmt.get('duration',10)), "w": vs.get('width',1080), "h": vs.get('height',1920)}
        except Exception: pass
        return {"frames":300, "duration":10, "w":1080, "h":1920}

    def get_drop_indices(self, total, min_s, max_s):
        idx, pos = [], 0
        while pos < total:
            step = random.randint(min_s, max_s)
            dp = pos + step
            if dp < total: idx.append(dp); pos = dp+1
            else: break
        return idx

    def process_job(self, job_idx, total_jobs, task: VideoMergeTask, vid_idx, out_path, task_pools=None, combination=None, preview_duration=None, force_cpu_encode=False, _skip_internal_fallback=False):
        """单条视频合成 (NAS 按需拉取版)
        preview_duration: 如果设置(秒), 限制每个输入的解码时长以加速预览生成
        """
        
        try:
            # ★ 第一行就检查 stop_flag，防止停止后任何重试/降级启动新的 ffmpeg
            if self.stop_flag:
                task.status = "已终止"
                return False
            
            # >>>>> 在这里插入上面那段代码 <<<<<
            task.status = "运行中"
            self._update_ui_signal.emit()
            # ★ #7 智能ETA: 记录任务开始时刻
            _eta_t0 = time.time()
            # ★ 递归重试标记：GPU Fallback/NVENC Crash 会递归调用 process_job，
            #   内层调用已完成变体/ETA/计数器，外层需跳过，防止重复执行
            _retried_ok = False
        
            # ================= 1. 初始化变量 =================
            inputs = []
            has_audio = False
            
            # ================= 3. 获取组合信息 (修复版) =================
            # ✅ 逻辑：优先使用传入的 combination 参数，如果没有则现场生成（兜底）
            # 注意：这里不再尝试访问 job_data，因为它不在本函数作用域内
            
            if combination:
                combo = combination
                # self.log(f"📦 [{job_idx+1}/{total_jobs}] 使用预生成的组合方案") # 可选日志
            else:
                # 兜底逻辑：如果是旧队列或意外情况，现场生成（但可能重复）
                self.log(f"⚠️ [{job_idx+1}/{total_jobs}] 未收到预生成组合，尝试现场生成...")
                combo = self.get_global_combination(task, vid_idx, task_pools={})
            
            if not combo:
                self.log(f"❌ [{job_idx+1}/{total_jobs}] 无法获取组合素材")
                return False

            # ================= 4. 按需拉取素材 =================
            local_paths = {}
            
            # 拉取片头
            if combo.get("opening"):
                lp = self.fetcher.get_local_path(combo["opening"])
                if lp: local_paths["opening"] = lp
            
            # 拉取片段
            local_segments = []
            for f_path in combo.get("segments", []):
                if f_path:
                    lp = self.fetcher.get_local_path(f_path)
                    if lp: local_segments.append(lp)
                    else: local_segments.append(None)
            
            # 拉取片尾
            if combo.get("ending"):
                lp = self.fetcher.get_local_path(combo["ending"])
                if lp: local_paths["ending"] = lp
            
            # 拉取 BGM
            if combo.get("bgm"):
                lp = self.fetcher.get_local_path(combo["bgm"])
                if lp: local_paths["bgm"] = lp
            
            # 拉取贴纸（修改：拉取四个贴纸）
            local_stickers = []
            for sticker_path in combo.get("stickers", []):
                if sticker_path:
                    lp = self.fetcher.get_local_path(sticker_path)
                    if lp: local_stickers.append(lp)
                    else: local_stickers.append(None)
                else:
                    local_stickers.append(None)
            
            # 拉取背景素材
            local_bg_material = None
            if combo.get("bg_material"):
                lp = self.fetcher.get_local_path(combo["bg_material"])
                if lp: local_bg_material = lp

            # ================= 5. 构建输入列表索引 =================
            if local_paths.get("opening"):
                inputs.append(local_paths["opening"])
                op_idx = len(inputs) - 1
            else:
                op_idx = -1
            
            seg_idxs = []
            for f_path in local_segments:
                if f_path:
                    inputs.append(f_path)
                    seg_idxs.append(len(inputs)-1)
                    has_audio = True
            
            if local_paths.get("ending"):
                inputs.append(local_paths["ending"])
                ed_idx = len(inputs) - 1
            else:
                ed_idx = -1
            
            if local_paths.get("bgm"):
                inputs.append(local_paths["bgm"])
                bgm_idx = len(inputs) - 1
            else:
                bgm_idx = -1
            
            # 修改：处理四个贴纸的索引
            sticker_idxs = []
            for sticker_path in local_stickers:
                if sticker_path:
                    inputs.append(sticker_path)
                    sticker_idxs.append(len(inputs) - 1)
                else:
                    sticker_idxs.append(-1)
            
            # 背景素材索引
            bg_mat_idx = -1
            if local_bg_material:
                is_bg_image = local_bg_material.lower().endswith(('.png','.jpg','.jpeg','.gif','.bmp'))
                inputs.append(local_bg_material)
                bg_mat_idx = len(inputs) - 1
            
            if not inputs: 
                self.log(f"❌ [{job_idx+1}/{total_jobs}] 无有效输入素材")
                return False

            # ================= 5b. 确定 GPU 处理模式 (含自动降级) =================
            requested_gpu_mode = getattr(task, 'gpu_mode', 'GPU+CPU')
            if not task.use_nvidia:
                requested_gpu_mode = "GPU+CPU"
            if preview_duration:
                requested_gpu_mode = "GPU+CPU"
            gpu_mode, gpu_downgraded = self.nvidia.get_effective_gpu_mode(requested_gpu_mode)
            if gpu_downgraded:
                self.log(f"⚠️ [{job_idx+1}/{total_jobs}] GPU 滤镜不可用，已自动降级至 {gpu_mode} 模式")

            # ★ 智能模式自动切换（仅在用户明确选择 GPU 加速 时生效，GPU 狂暴不降级）
            _original_requested = getattr(task, 'gpu_mode', 'GPU+CPU')
            has_bg_material = (bg_mat_idx != -1)
            if gpu_mode == "GPU 加速" and _original_requested != "GPU 狂暴" and not preview_duration:
                blur_enabled = bool(getattr(task, 'blur_enabled', False))
                rotation_enabled = bool(getattr(task, 'rotation_enabled', False))
                rotation_angle = getattr(task, 'rotation_angle', 0)
                _needs_gpu_filter = (
                    blur_enabled
                    or (rotation_enabled and rotation_angle != 0)
                    or (task.zoom_enabled and task.zoom_scale != 100.0)
                    or has_bg_material
                    or any(s != -1 for s in sticker_idxs)
                )
                if not _needs_gpu_filter:
                    # #5 日志合并：同一任务的简单任务日志只显示一次
                    _simple_task_key = f"simple_switch_{getattr(task, 'task_id', '')}"
                    if not hasattr(self, '_simple_task_logged'):
                        self._simple_task_logged = set()
                    if _simple_task_key not in self._simple_task_logged:
                        self._simple_task_logged.add(_simple_task_key)
                        self.log(f"🔀 [{task.output_name}] 含简单任务，自动切换至 GPU+CPU 模式（后续同类不再提示）")
                    gpu_mode = "GPU+CPU"

            # ================= 6-14. 使用 FFmpegCommandBuilder 构建完整命令 =================
            builder = FFmpegCommandBuilder(
                task=task,
                nvidia=self.nvidia,
                inputs=inputs,
                indices={
                    'op_idx': op_idx, 'seg_idxs': seg_idxs, 'ed_idx': ed_idx,
                    'bgm_idx': bgm_idx, 'sticker_idxs': sticker_idxs, 'bg_mat_idx': bg_mat_idx,
                },
                gpu_mode=gpu_mode,
                local_stickers=local_stickers,
                local_bg_material=local_bg_material,
                preview_duration=preview_duration,
                video_info_fn=self.get_video_info,
                drop_indices_fn=self.get_drop_indices,
                force_cpu_encode=force_cpu_encode,
            )
            cmd = builder.build(out_path)

            # ================= 13. 执行 FFmpeg =================
            si = None
            if os.name == 'nt': 
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            
            # ★ 方案B：GPU 加速 模式在启动 ffmpeg 前获取 NVENC 令牌
            # GPU+CPU 模式不走此逻辑，完全不受限制
            _nvenc_sem = getattr(self, 'nvenc_semaphore', None)
            _acquired_nvenc = False
            # 注意：acquire() 移到 try 内部，防止异常路径下信号量泄漏导致死锁

            process = None
            try:
                # ★ 先在 try 内部 acquire，确保任何异常都会被下面的 finally 捕获释放
                if gpu_mode == "GPU 加速" and _nvenc_sem is not None:
                    _nvenc_sem.acquire()
                    _acquired_nvenc = True

                # 将进程添加到正在运行的进程列表中
                with self.process_lock:
                    process = subprocess.Popen(
                        cmd,
                        stdout=subprocess.DEVNULL,  # ★ 不捕获stdout，防止管道缓冲区满导致FFmpeg卡死
                        stderr=subprocess.PIPE,
                        stdin=subprocess.PIPE,
                        universal_newlines=True,
                        encoding='utf-8',
                        errors='replace',
                        startupinfo=si,
                        env=self._build_ffmpeg_env()  # ★★★ 新增：注入自定义 FFmpeg 临时目录（None=沿用旧行为）
                    )
                    self.running_processes.append(process)
                
                # ✅ 逐行读取stderr（用于错误捕获，不做进度追踪）
                stderr_lines = []
                while True:
                    line = process.stderr.readline()
                    if not line and process.poll() is not None:
                        break
                    if line:
                        stderr_lines.append(line)
                process.wait(timeout=60)
                stderr = "".join(stderr_lines)
                stdout = ""
                
                # 从运行列表中移除进程
                with self.process_lock:
                    if process in self.running_processes:
                        self.running_processes.remove(process)
                
                # 【关键修复 2】根据执行结果更新状态
                if process.returncode == 0 and os.path.exists(out_path):
                    # ✅ 成功
                    task.progress = 100 
                    self.log(f"✅ [{job_idx+1}/{total_jobs}] 完成：{os.path.basename(out_path)}")
                    
                    # ★ 不在此处设"完成"：同一任务的多个 job 共享 task 对象，
                    #   由 process_job 末尾的计数器统一判断是否全部完成
                    
                    # ★ ETA 记录已移至 process_job 末尾（包含变体处理时间）
                        
                    result = True
                else:
                    # ==========================================
                    # 【第一部分】打印 FFmpeg 原始报错详情 (新增功能)
                    # ==========================================
                    self.log("💥 === FFmpeg 原始报错详情 (关键信息) ===")
                    
                    if stderr:
                        error_lines = stderr.splitlines()
                        critical_errors = []
                        keywords = ['Error', 'Invalid', 'Failed', 'No such file', 'Permission denied', 
                                    'Decoder not found', 'Encoder not found', 'Impossible to convert']
                        
                        for line in error_lines:
                            line_stripped = line.strip()
                            if not line_stripped: continue
                            if any(k in line for k in keywords) or line_stripped.startswith('Error'):
                                critical_errors.append(line_stripped)
                        
                        if not critical_errors:
                            critical_errors = error_lines[-15:] if len(error_lines) > 15 else error_lines
                        
                        for err_line in critical_errors[-20:]:
                            self.log(f"   {err_line}")
                    else:
                        self.log("   ⚠️ FFmpeg 未输出任何错误信息。")
                    
                    self.log("💥 ===================================")

                    # ==========================================
                    # 【第二部分】打印失败任务组成元素 (新增功能)
                    # ==========================================
                    self.log("🔍 === 失败任务组成元素 (从 FFmpeg 命令提取) ===")
                    
                    input_files = []
                    for i, arg in enumerate(cmd):
                        if arg == '-i' and (i + 1) < len(cmd):
                            input_files.append(cmd[i+1])
                    
                    if not input_files:
                        self.log("   ⚠️ 警告：FFmpeg 命令中未检测到任何输入文件 (-i)！")
                    else:
                        self.log(f"   📝 该任务共尝试合成 {len(input_files)} 个素材:")
                        for idx, f_path in enumerate(input_files):
                            if not f_path:
                                self.log(f"      [{idx+1}] ❌ 路径为空字符串")
                            elif not os.path.exists(f_path):
                                self.log(f"      [{idx+1}] ❌ 文件不存在: {f_path}")
                            else:
                                size = os.path.getsize(f_path)
                                # ★ 显示原始路径（如果有缓存映射）
                                _orig = self.fetcher.get_original_path(f_path) if hasattr(self, 'fetcher') else f_path
                                if _orig != f_path:
                                    self.log(f"      [{idx+1}] ✅ {os.path.basename(_orig)} ({size} bytes)")
                                    self.log(f"             📁 原始: {_orig}")
                                    self.log(f"             💾 缓存: {f_path}")
                                else:
                                    self.log(f"      [{idx+1}] ✅ {os.path.basename(f_path)} ({size} bytes)")
                                    self.log(f"             📁 路径: {f_path}")
                                if size == 0:
                                    self.log(f"             ⚠️ 警告：文件大小为 0！")
                    
                    # ★ 显示任务参数摘要
                    _params = []
                    if getattr(task, 'blur_enabled', False): _params.append(f"模糊(σ={getattr(task, 'blur_strength', 20)})")
                    if getattr(task, 'rotation_enabled', False) and getattr(task, 'rotation_angle', 0) != 0: _params.append(f"旋转({getattr(task, 'rotation_angle', 0)}°)")
                    if getattr(task, 'zoom_enabled', False) and getattr(task, 'zoom_scale', 100) != 100: _params.append(f"缩放({getattr(task, 'zoom_scale', 100)}%)")
                    if getattr(task, 'border_enabled', False): _params.append("边框")
                    for _si in range(4):
                        if _si < len(getattr(task, 'sticker_enableds', [])) and task.sticker_enableds[_si]:
                            _sa = task.sticker_alphas[_si] if _si < len(task.sticker_alphas) else 1.0
                            _sd = task.sticker_dirs[_si] if _si < len(task.sticker_dirs) else ""
                            self.log(f"   🖼️ 贴纸{_si+1}: {_sd} (alpha={_sa})")
                    if getattr(task, 'bg_material_enabled', False):
                        self.log(f"   🎨 背景素材: {getattr(task, 'bg_material_path', '')}")
                    if _params:
                        self.log(f"   🎨 效果参数: {' + '.join(_params)}")

                    self.log(f"   🎯 目标输出: {out_path}")
                    if os.path.exists(out_path) and os.path.getsize(out_path) == 0:
                         self.log("   ⚠️ 输出文件已创建但大小为 0")
                    
                    self.log("🔍 ===================================")

                    # ==========================================
                    # 【第三部分】核心状态更新 (原来被遗漏的关键代码！)
                    # ==========================================
                    # ❌ 失败处理逻辑还原
                    task.progress = 0 
                    
                    # 准备错误摘要 (用于日志标题)
                    if stderr:
                        err_msg = stderr[-300:] # 截取最后 300 字符
                    else:
                        signed_code = process.returncode if process.returncode < 2**31 else process.returncode - 2**31
                        err_msg = f"FFmpeg 错误 (返回码: {signed_code})"
                    
                    self.log(f"❌ [{job_idx+1}/{total_jobs}] 最终结果：失败 - {err_msg}")
                    
                    # 【🔴 最关键的一行：必须执行这行才能改变 UI 状态】
                    if hasattr(task, 'status'):
                        task.status = "失败"  # <--- 加上这个，UI 才会变红/显示失败
                    
                    result = False
                    
                    # ================= GPU Fallback 重试机制 =================
                    # 如果是 GPU 加速 / GPU 狂暴 模式失败，自动用 GPU+CPU 模式重试一次
                    # ★ 关键：先检查 stop_flag，用户已点停止则不启动新的 ffmpeg 进程
                    if gpu_mode in ("GPU 加速", "GPU 狂暴") and not preview_duration and not self.stop_flag and not _skip_internal_fallback:
                        _is_rage = getattr(task, 'gpu_rage_mode', False)
                        _mode_name = "GPU 狂暴" if _is_rage else "GPU 加速"
                        self.log(f"🔄 [{job_idx+1}/{total_jobs}] {_mode_name} 模式失败，尝试使用 GPU+CPU 模式重试...")
                        # 临时覆盖 task 的 gpu_mode / gpu_rage_mode 并递归调用自身
                        original_gpu_mode = task.gpu_mode
                        original_rage = getattr(task, 'gpu_rage_mode', False)
                        task.gpu_mode = "GPU+CPU"
                        task.gpu_rage_mode = False  # ★ 重试关闭狂暴
                        task.status = "运行中"
                        task.progress = 0
                        try:
                            retry_result = self.process_job(
                                job_idx, total_jobs, task, vid_idx, out_path,
                                task_pools=task_pools, combination=combination, preview_duration=preview_duration
                            )
                            if retry_result:
                                self.log(f"✅ [{job_idx+1}/{total_jobs}] GPU+CPU 模式重试成功")
                                result = True
                                _retried_ok = True  # ★ 内层已处理变体/ETA/计数器
                            elif self.stop_flag:
                                # ★ 重试期间用户点了停止 → 标记为"已终止"而非"失败"
                                task.status = "已终止"
                            else:
                                self.log(f"❌ [{job_idx+1}/{total_jobs}] GPU+CPU 模式重试也失败了")
                        except Exception as retry_e:
                            self.log(f"❌ [{job_idx+1}/{total_jobs}] 重试异常: {retry_e}")
                            if self.stop_flag:
                                task.status = "已终止"
                        finally:
                            task.gpu_mode = original_gpu_mode  # 恢复原始模式
                            task.gpu_rage_mode = original_rage  # 恢复狂暴标志
                    
                    # ================= NVENC 崩溃 → libx264 CPU 回退 =================
                    if not result and not self.stop_flag and not preview_duration and not force_cpu_encode and task.use_nvidia and not _skip_internal_fallback:
                        _rc = process.returncode
                        _signed_rc = _rc if _rc < 2**31 else _rc - 2**32
                        _has_ffmpeg_error = any(k in (stderr or '') for k in ['Error', 'Invalid', 'Failed', 'No such file'])
                        _is_nvenc_crash = (_signed_rc in (-1073741819, -1073740791, -11, -6)
                                           or (_rc != 0 and not _has_ffmpeg_error))
                        if _is_nvenc_crash:
                            self.log(f"🔄 [{job_idx+1}/{total_jobs}] 检测到 nvenc 异常崩溃 (退出码:{_signed_rc})，自动切换 libx264 CPU 编码重试...")
                            task.status = "运行中"
                            task.progress = 0
                            try:
                                retry_result = self.process_job(
                                    job_idx, total_jobs, task, vid_idx, out_path,
                                    task_pools=task_pools, combination=combination,
                                    preview_duration=preview_duration,
                                    force_cpu_encode=True
                                )
                                if retry_result:
                                    self.log(f"✅ [{job_idx+1}/{total_jobs}] libx264 CPU 回退成功（素材触发了 nvenc 驱动 bug）")
                                    result = True
                                    _retried_ok = True  # ★ 内层已处理变体/ETA/计数器
                                elif self.stop_flag:
                                    task.status = "已终止"
                                else:
                                    self.log(f"❌ [{job_idx+1}/{total_jobs}] libx264 CPU 回退也失败了")
                            except Exception as retry_e:
                                self.log(f"❌ [{job_idx+1}/{total_jobs}] CPU 回退异常: {retry_e}")
                                if self.stop_flag:
                                    task.status = "已终止"

            except subprocess.TimeoutExpired:
                # 超时，终止进程
                with self.process_lock:
                    if process in self.running_processes:
                        self.running_processes.remove(process)
                
                # 发送终止信号
                try:
                    if os.name == 'nt':  # Windows
                        process.kill()
                    else:  # Unix/Linux
                        process.terminate()
                        try:
                            process.wait(timeout=5)  # 等待5秒看是否正常退出
                        except subprocess.TimeoutExpired:
                            process.kill()  # 强制杀死
                except ProcessLookupError:
                    pass  # 进程已经不存在
                
                task.progress = 0
                self.log(f"❌ [{job_idx+1}/{total_jobs}] 超时：{os.path.basename(out_path)}")
                
                # 更新任务状态为失败
                if hasattr(task, 'status'):
                    task.status = "失败"
                
                result = False
                
            except Exception as e:
                # 异常处理
                with self.process_lock:
                    if process and process in self.running_processes:
                        self.running_processes.remove(process)
                
                try:
                    if process:
                        if os.name == 'nt':  # Windows
                            process.kill()
                        else:  # Unix/Linux
                            process.terminate()
                            try:
                                process.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                process.kill()
                except ProcessLookupError:
                    pass  # 进程已经不存在
                
                task.progress = 0
                self.log(f"❌ [{job_idx+1}/{total_jobs}] 异常：{str(e)}")
                
                # 更新任务状态为失败
                if hasattr(task, 'status'):
                    task.status = "失败"
                
                result = False

            finally:
                # ★ 无论成功/失败/超时/异常，都释放 NVENC 令牌，防止信号量泄漏死锁
                if _acquired_nvenc and _nvenc_sem is not None:
                    _nvenc_sem.release()

            # 【关键修复 3】通知主线程刷新界面 (线程安全操作)
            # 只调用一次，放在 return 之前
            self._update_ui_signal.emit()
            
            # 🔥 [全局保存点] 无论成功、失败还是异常，只要任务状态改变了，就保存一次
            # 这样可以确保“预占”的计数不会因崩溃丢失
            try:
                AssetStateManager().save()
            except Exception as e:
                self.log(f"⚠️ 任务结束保存状态失败: {e}")
            
            # 🎨 [变体增强] 合成成功且启用变体开关时，对输出视频做一次就地变体处理
            # 失败不影响任务状态（仅日志警告），原文件保留
            # ★ "变体中"状态：让用户能区分"主合成已完成"和"变体仍在处理"
            # ★ _retried_ok 时跳过：递归重试的内层 process_job 已执行过变体/ETA/计数器
            # ★ preview_duration 时：根据高级设置 adv_preview_with_variant 决定是否跑变体
            _allow_variant = not preview_duration or bool(
                self.cfg.config.get("adv_preview_with_variant", True))
            if result and not _retried_ok and _allow_variant and getattr(task, 'variant_enabled', False):
                try:
                    task.status = "变体中"
                    task.progress = 0
                    self._update_ui_signal.emit()
                    self._post_process_variant(task, out_path)
                except Exception as _ve:
                    self.log(f"⚠️ 变体后处理顶层异常（已忽略不影响任务）：{_ve}")
                # ★ 不在此处设"完成"：由下方计数器统一判断
            
            # ★ #7 智能ETA: 记录本次合成耗时到学习数据库
            #   移到变体处理之后，这样 ETA 预估包含"主合成 + 变体"的完整时间。
            #   无变体时 = 纯主合成时间；有变体时 = 主合成 + 变体后处理时间。
            if result and not _retried_ok and not preview_duration:
                try:
                    _eta_elapsed = time.time() - _eta_t0
                    if _eta_elapsed > 0.5:
                        self._eta_record_sample(task, _eta_elapsed, out_path)
                except Exception:
                    pass
            
            # ★ 多 job 完成计数器：同一任务可能有多个 job 并行运行，
            #   只有全部 job 完成后才将状态设为"完成"，避免第一个 job 完成时
            #   就显示"完成"而其他 job 还在跑。
            if result and not _retried_ok and not preview_duration:
                _output_count = getattr(task, 'output_count', 1) or 1
                _lock = getattr(self, '_jobs_counter_lock', None)
                if _lock:
                    with _lock:
                        task._jobs_done = getattr(task, '_jobs_done', 0) + 1
                        if task._jobs_done >= _output_count:
                            task.status = "完成"
                            task.progress = 100
                        # 未全部完成时保持当前状态（运行中/变体中）
                else:
                    # 兼容：无锁时直接设完成（单条任务或旧数据）
                    task.status = "完成"
                    task.progress = 100
                self._update_ui_signal.emit()
            
            return result

        except Exception as e:
            # 异常情况下也要更新状态
            if 'task' in locals():
                task.status = "异常"
            
            self.log(f"💥 [{job_idx+1}/{total_jobs}] 异常：{e}")
            import traceback
            traceback.print_exc()
            
            # 刷新界面显示异常状态
            self._update_ui_signal.emit()
            
            # 🔥 [双重保险] 即使发生致命异常，也尝试保存一次
            try:
                AssetStateManager().save()
            except Exception:
                pass
            
            return False

    # ═══════════════════════════════════════════════════════════════
    #  ★ 动态信号量：支持运行时调整并发线程上限
    #    增加 → 立即释放额外许可，等待中的 job 马上启动
    #    减少 → 不杀正在运行的线程，等它们完成后自然收缩到新上限
    # ═══════════════════════════════════════════════════════════════
    class DynamicSemaphore:
        def __init__(self, value=1):
            self._cond = threading.Condition(threading.Lock())
            self._value = value      # 当前可用许可数
            self._limit = value      # 上限
            self._active = 0         # 当前持有许可正在运行的线程数

        def acquire(self):
            with self._cond:
                while self._value <= 0:
                    self._cond.wait()
                self._value -= 1
                self._active += 1

        def release(self):
            with self._cond:
                self._active -= 1
                # 只有活跃数未超限时才归还许可（超限时不归还 → 自然收缩）
                if self._active < self._limit:
                    self._value = min(self._value + 1, self._limit - self._active)
                self._cond.notify()

        def set_limit(self, new_limit):
            """动态调整上限：增大立即生效，缩小等运行中线程完成后收缩"""
            with self._cond:
                new_limit = max(1, new_limit)
                old_limit = self._limit
                self._limit = new_limit
                if new_limit > old_limit:
                    # 增加：立即释放额外许可
                    delta = new_limit - old_limit
                    self._value += delta
                    self._cond.notify_all()
                elif new_limit < old_limit:
                    # 减少：削减可用许可（不会低于 0）
                    if self._active > new_limit:
                        self._value = 0
                    else:
                        self._value = max(0, new_limit - self._active)

        @property
        def active_count(self):
            with self._cond:
                return self._active

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    def get_current_thread_count(self):
        """
        【核心修复】实时从界面获取当前设置的线程数
        包含错误处理和边界检查，确保返回有效的整数
        """
        try:
            # 从界面输入框 self.th_var 实时读取
            val_str = self.th_var.get().strip()
            if not val_str:
                return 3 # 默认值
            
            count = int(val_str)
            # 确保至少为 1，最大不超过 64 (防止用户输入过大导致系统卡死)
            return max(1, min(count, 64))
        except ValueError:
            # 如果输入的不是数字，返回默认值 3
            return 3
        except Exception:
            return 3
    
    def start_synthesis(self):
        # 1. 基础检查
        if not self.task_queue:
            self.log("⚠️ 任务队列为空，无法开始。")
            return
        if self.is_running:
            self.log("⚠️ 任务正在运行中，请勿重复点击。")
            return

        # 1.5 预检: 输出目录权限和磁盘空间
        for t in self.task_queue:
            if getattr(t, 'status', '') != "等待中": continue
            od = getattr(t, 'output_dir', '')
            if od and os.path.isdir(od):
                try:
                    test_f = os.path.join(od, f".write_test_{uuid.uuid4().hex[:8]}")
                    with open(test_f, 'w') as tf: tf.write('t')
                    os.remove(test_f)
                except Exception:
                    messagebox.showwarning("预检失败", f"输出目录无写入权限:\n{od}")
                    return
                try:
                    usage = shutil.disk_usage(od)
                    free_gb = usage.free / (1024**3)
                    if free_gb < 1.0:
                        messagebox.showwarning("磁盘空间不足", f"输出目录所在磁盘剩余 {free_gb:.1f}GB\n建议至少保留1GB以上")
                        return
                except Exception: pass
        
        # 2. 重置状态
        self.stop_flag = False
        self.is_running = True
        self._notif_shown = False  # ✅ 重置弹窗锁，确保本次任务完成后能弹窗
        self._synthesis_start_time = time.time()
        self._job_finish_timestamps = [time.time()]  # 第一个时间戳作为起始点
        self.was_stopped_by_user = False
        self.finished_job_count = 0
        self.failed_job_count = 0
        self.total_request_count = 0
        self.failed_request_count = 0
        self.progress_bar.setValue(0); self.progress_bar.setFormat("%p%")  # ✅ 重置进度条
        self._simple_task_logged = set()  # #5 清除日志合并缓存
        self.log("🚀 开始分析任务命名并准备队列...")
        
        # ★ 清理资产使用状态中已不存在的文件/文件夹记录
        try:
            _cleaned = AssetStateManager().cleanup_stale_entries()
            if _cleaned > 0:
                self.log(f"🧹 已清理 {_cleaned} 条失效的素材使用记录")
        except Exception:
            pass

        # ================= 【必须添加】 =================
        # 在开始跑任务前，先根据界面校准状态！
        # 这一步能救回那些被置顶/移动后，状态卡在"完成/失败"的任务
        self.sync_queue_with_ui()
        # ================================================
        
        # ★ 关键修复：同步 GPU 模式到所有任务
        # task.gpu_mode 在任务创建时被固定（add_task 时），用户之后在 UI 切换 GPU 模式不会更新旧任务
        # 导致用户选了 GPU+CPU 但旧任务仍以 GPU 加速 运行 → 触发智能降级 → hwaccel 参数错位 → 崩溃
        _current_gpu_mode = self.gpu_mode_var.get() if hasattr(self, 'gpu_mode_var') else "GPU+CPU"
        # ★ 规范化：只接受三个合法值
        if _current_gpu_mode not in ("GPU+CPU", "GPU 加速", "GPU 狂暴"):
            _current_gpu_mode = "GPU+CPU"
        _current_rage = (_current_gpu_mode == "GPU 狂暴")
        try:
            import os as _os_sync
            _cur_cpu_cnt = _os_sync.cpu_count() or 8
        except Exception:
            _cur_cpu_cnt = 8
        for _t in self.task_queue:
            if hasattr(_t, 'use_nvidia') and _t.use_nvidia:
                _t.gpu_mode = _current_gpu_mode
                _t.gpu_rage_mode = _current_rage
            else:
                _t.gpu_mode = "GPU+CPU"
                _t.gpu_rage_mode = False
            # ★ 同步 CPU 核数（旧任务可能没有该字段）
            _t.cpu_core_count = _cur_cpu_cnt
            # ★ 多 job 完成计数器（整数，可序列化，不影响队列保存）
            _t._jobs_done = 0

        # ★ 全局计数器锁：保护所有任务的 _jobs_done 递增操作（不存在 task 上，避免序列化问题）
        self._jobs_counter_lock = threading.Lock()

        jobs = []
        global_used_paths = set() # 记录本次运行已占用的路径

        # 3. 预检查与任务生成 — ★ 使用进度对话框 + processEvents 防止界面假死
        found_waiting = False
        waiting_tasks = [(idx, t) for idx, t in enumerate(self.task_queue)
                         if getattr(t, 'status', '').strip() == "等待中"
                         and not getattr(t, 'skipped', False)
                         and getattr(t, 'status', '') != "异常"]  # ★ #4 跳过异常任务
        
        if waiting_tasks:
            found_waiting = True
        
        # ★ 大队列(≥3)时显示准备进度条，避免长时间无响应
        _show_prep_dlg = len(waiting_tasks) >= 3
        _prep_dlg = None
        if _show_prep_dlg:
            from PySide6.QtWidgets import QProgressDialog
            _prep_dlg = QProgressDialog("正在准备任务组合...", "取消", 0, len(waiting_tasks), self)
            _prep_dlg.setWindowTitle("准备中")
            _prep_dlg.setMinimumDuration(0)
            _prep_dlg.setWindowModality(Qt.WindowModal)
            try: self._apply_dialog_theme(_prep_dlg)
            except Exception: pass
            _prep_dlg.show()
            QApplication.processEvents()

        for _prep_i, (t_idx, task) in enumerate(waiting_tasks):
            # ★ 进度更新 + 响应取消
            if _prep_dlg:
                if _prep_dlg.wasCanceled():
                    self.log("⚠️ 用户取消了任务准备。")
                    self.is_running = False
                    self.start_btn.setEnabled(True); self.stop_btn.setEnabled(False)
                    self.stat_lbl.setText("就绪")
                    _prep_dlg.close()
                    return
                _prep_dlg.setValue(_prep_i)
                _prep_dlg.setLabelText(f"正在准备任务 {_prep_i+1}/{len(waiting_tasks)}...")
                QApplication.processEvents()

            # ✅ 重新计算组合数据 (从磁盘加载的任务 global_total=0，必须重算)
            self.prepare_combinations(task)

            base_name = getattr(task, 'output_name', 'Video').strip()
            out_dir = getattr(task, 'output_dir', '.').strip()
            count = getattr(task, 'output_count', 1)

            # 确保输出目录存在
            if not os.path.exists(out_dir):
                try:
                    os.makedirs(out_dir)
                except Exception as e:
                    self.log(f"❌ 无法创建目录 {out_dir}: {e}")
                    continue

            # --- A. 冲突检测 ---
            has_conflict = False
            planned_paths = [os.path.join(out_dir, f"{base_name}_{i+1}.mp4") for i in range(count)]
            
            for p in planned_paths:
                if os.path.exists(p) or p in global_used_paths:
                    has_conflict = True
                    break
            
            # --- B. 决定最终前缀 ---
            if has_conflict:
                safe_prefix = f"{base_name}_T{t_idx+1}"
                self.log(f"🛡️ 任务 [{base_name}] 发现命名冲突，自动切换安全模式 -> {safe_prefix}")
            else:
                safe_prefix = base_name
                self.log(f"✨ 任务 [{base_name}] 命名清爽，直接使用原名。")

            # --- C. 生成最终 Job 列表 ---
            task_pools = {} 
            
            for i in range(count):
                raw_path = os.path.join(out_dir, f"{safe_prefix}_{i+1}.mp4")
                final_path = get_unique_filename(raw_path, existing_files=global_used_paths)
                global_used_paths.add(final_path)

                combination = self.get_global_combination(task, i, task_pools=task_pools)
                
                if not combination:
                    self.log(f"⚠️ 任务 [{base_name}] 第 {i+1} 条无法生成组合，跳过。")
                    continue

                jobs.append({
                    "task": task,
                    "vid_idx": i,
                    "out_path": final_path,
                    "combination": combination,
                    "job_total": len(jobs) + (count - i)
                })
                
                # ★ 每生成 20 条 Job 刷新一次 UI，防止大量输出时卡顿
                if i % 20 == 19 and _prep_dlg:
                    QApplication.processEvents()

        if _prep_dlg:
            _prep_dlg.setValue(len(waiting_tasks))
            _prep_dlg.close()

        if not jobs:
            self.log("⚠️ 没有可执行的有效任务。")
            self.is_running = False
            
            # ✅ 【修复】根据实际原因显示不同的错误提示
            if not found_waiting:
                # ★ 点击"是"自动重置队列状态，点击"否"或关闭则不操作
                _do_reset = messagebox.askyesno(
                    "提示", 
                    "无法开始合成！\n\n"
                    "原因：队列中没有状态为【等待中】的任务。\n\n"
                    "是否立即重置所有任务状态为【等待中】？\n\n"
                    "点击【是】→ 重置队列并可重新开始合成\n"
                    "点击【否】→ 不做任何操作"
                )
                if _do_reset:
                    # 重置所有任务状态
                    for _t in self.task_queue:
                        _t.status = "等待中"
                        _t.progress = 0
                        _t.skipped = False  # ★ 必须清除跳过标志，否则 skipped=True 仍会阻止执行
                    self.upd_q_disp()
                    self.save_queue_to_disk()  # ★ 持久化到磁盘，防止崩溃后恢复旧状态
                    self.log("🔄 已重置所有任务状态为【等待中】（含清除跳过标志），请再次点击开始合成。")
            else:
                messagebox.showwarning(
                    "提示", 
                    "无法开始合成！\n\n原因：所有任务均无法生成素材组合。\n\n请确认：\n1. 片段文件夹路径是否正确？\n2. 文件夹中是否包含有效的视频文件？\n3. 启用的片段复选框对应的文件夹是否有内容？"
                )
            
            # 恢复按钮状态（因为上面设置了 is_running=False，但按钮可能还是禁用状态）
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.stat_lbl.setText("就绪")
            
            return

        self.log(f"✅ 准备就绪，共 {len(jobs)} 个合成任务。启动后台线程...")
        
        # ================= 【精简修复】调用统一同步方法 =================
        # 1. 同步：从界面读取最新值并更新 self.max_threads (内部已包含错误处理和范围限制)
        self._sync_thread_setting_to_var()
        
        # 2. 日志：打印当前确定的线程数 + 核心占用
        gpu_mode_str = self.gpu_mode_var.get() if hasattr(self, 'gpu_mode_var') else "GPU+CPU"
        gpu_name_str = self.nvidia.gpu_name if self.nvidia.gpu_name else "N/A"
        _cpu_n = os.cpu_count() or 8
        _rage = (gpu_mode_str == "GPU 狂暴")
        
        # ★ 启动日志：与 _core_engine.py 实际线程注入逻辑一致
        if gpu_mode_str == "GPU 加速":
            _n = int(self.cfg.config.get("adv_accel_threads_per_task", 3))
            _n = max(1, min(_n, 8))
            _total_used = min(_n * self.max_threads, _cpu_n)
            _cpu_desc = f"每任务 {_n} 核 × {self.max_threads} 并发 = 占用 {_total_used}/{_cpu_n} 核"
        elif gpu_mode_str == "GPU 狂暴":
            _cpu_desc = f"FFmpeg 自行调度（榨满 CPU+GPU） / {_cpu_n} 核"
        else:
            _cpu_desc = f"FFmpeg 自行调度（不限制） / {_cpu_n} 核"

        if self.nvidia.is_supported:
            self.log(f"⚙️ 任务启动配置：并发线程数 = {self.max_threads}, GPU模式 = {gpu_mode_str}, 显卡 = {gpu_name_str}")
        else:
            self.log(f"⚙️ 任务启动配置：并发线程数 = {self.max_threads}, GPU = 未启用")
        _mode_icon = "🔥" if _rage else ("⚡" if gpu_mode_str == "GPU 加速" else "🟢")
        self.log(f"🧮 CPU资源分配：{_mode_icon} {gpu_mode_str} | {_cpu_desc}")

        # 3. ★ NVENC 信号量：全部模式均不使用信号量
        #   4070Ti Super / 5070 等高端显卡 NVENC 并发能力足够（2引擎 5+并发会话）
        #   并发控制完全由 UI 线程数（Semaphore in _run_jobs）管理
        self.nvenc_semaphore = None
        if self.nvidia.is_supported and gpu_mode_str in ("GPU 加速", "GPU 狂暴"):
            self.log(f"{'🔥' if _rage else '⚡'} {gpu_mode_str}：NVENC 无信号量限制，并发由线程数 ({self.max_threads}) 控制")
        # ==================================================================

        # ================= 【关键修复】在此处激活停止按钮 =================
        try:
            self.stop_btn.setEnabled(True)       # 点亮停止按钮
            self.start_btn.setEnabled(False)    # 禁用开始按钮（防止重复点击）
            self.stat_lbl.setText("正在合成...")      # 更新状态栏文本
        except Exception as e:
            self.log(f"⚠️ UI 状态更新失败：{e}")
        # ================================================================

        # ★ #15 开始前任务耗时预估 - 基于历史数据或经验常数分类统计
        try:
            self._log_pre_start_estimate(jobs, gpu_mode_str)
        except Exception as _e:
            # 预估失败不影响主流程
            pass

        # ================= 启动后台线程 =================
        threading.Thread(target=self._run_jobs, args=(jobs,), daemon=True).start()
        
        # 刷新 UI
        self._update_ui_signal.emit()

    def _log_pre_start_estimate(self, jobs, gpu_mode_str):
        """★ #15 开始前任务耗时预估
        
        根据任务是否含 GPU 密集操作(模糊/旋转/缩放/贴纸/背景素材)，
        将任务分为"简单"和"复杂"两类，按经验系数估算总耗时。
        
        经验系数（基于用户 RTX 3060 + 1080p 典型场景）:
        - 简单任务 GPU+CPU 6线程:  ~12 秒/条
        - 复杂任务 GPU 加速 2线程: ~25 秒/条
        - 简单任务 GPU 加速 2线程: ~18 秒/条 (hwdownload/upload 开销)
        - 复杂任务 GPU+CPU 6线程: ~40 秒/条 (CPU gblur 重度负载)
        """
        if not jobs:
            return
        simple_count = 0
        complex_count = 0
        for j in jobs:
            t = j.get("task")
            if not t:
                continue
            # ★ 修正：必须"启用 + 有实际路径"才算复杂
            #   否则用户只勾了复选框但没设路径，process_job 里实际不会走 GPU 密集操作
            _stk_en = getattr(t, 'sticker_enableds', [False]*4)
            _stk_dirs = getattr(t, 'sticker_dirs', ['']*4)
            _has_sticker = any(e and d and os.path.isdir(d) for e, d in zip(_stk_en, _stk_dirs))
            _bg_en = getattr(t, 'bg_material_enabled', False)
            _bg_path = getattr(t, 'bg_material_path', '')
            _has_bg = _bg_en and _bg_path and os.path.isdir(_bg_path)
            is_complex = (
                getattr(t, 'blur_enabled', False)
                or (getattr(t, 'rotation_enabled', False) and getattr(t, 'rotation_angle', 0) != 0)
                or (getattr(t, 'zoom_enabled', False) and getattr(t, 'zoom_scale', 100) != 100)
                or _has_sticker
                or _has_bg
            )
            if is_complex:
                complex_count += 1
            else:
                simple_count += 1
        
        # ★ 尝试从历史记录获取更准确的经验系数
        _hist_avg_simple = None
        _hist_avg_complex = None
        try:
            _hist_path = get_app_data_path("history.json")
            if os.path.exists(_hist_path):
                with open(_hist_path, 'r', encoding='utf-8') as _hf:
                    _hist_records = json.load(_hf)
                # 取最近 10 条有 detail 的记录，计算历史平均
                _all_simple_secs = []
                _all_complex_secs = []
                for _hr in reversed(_hist_records[-30:]):
                    _hd = _hr.get("detail")
                    if not _hd: continue
                    for _q in _hd:
                        _avg = _q.get("avg_sec", 0)
                        _params = _q.get("params", "")
                        if _avg > 0:
                            if _params == "基础合成":
                                _all_simple_secs.append(_avg)
                            else:
                                _all_complex_secs.append(_avg)
                if len(_all_simple_secs) >= 3:
                    _hist_avg_simple = sum(_all_simple_secs) / len(_all_simple_secs)
                if len(_all_complex_secs) >= 3:
                    _hist_avg_complex = sum(_all_complex_secs) / len(_all_complex_secs)
        except Exception:
            pass
        
        # 根据 GPU 模式选择对应的经验系数
        if gpu_mode_str == "GPU 狂暴" and self.nvidia.is_supported:
            # 狂暴模式：并发不受 NVENC 限制，按 UI 线程数完全铺开
            simple_sec_per_job = _hist_avg_simple or 10
            complex_sec_per_job = _hist_avg_complex or 22
            avg_sec = (simple_count * simple_sec_per_job + complex_count * complex_sec_per_job) / max(1, (simple_count + complex_count))
            est_total_sec = (len(jobs) * avg_sec) / max(1, self.max_threads) * 0.85  # 狂暴额外加速系数
        elif gpu_mode_str == "GPU 加速" and self.nvidia.is_supported:
            # GPU 加速：不再受信号量限制，按 UI 线程数完全铺开
            simple_sec_per_job = _hist_avg_simple or 12
            complex_sec_per_job = _hist_avg_complex or 25
            avg_sec = (simple_count * simple_sec_per_job + complex_count * complex_sec_per_job) / max(1, (simple_count + complex_count))
            est_total_sec = math.ceil(len(jobs) / max(1, self.max_threads)) * avg_sec
        elif self.nvidia.is_supported:
            # GPU+CPU 单池模式：所有任务混跑
            _s_sec = _hist_avg_simple or 14
            _c_sec = _hist_avg_complex or 35
            avg_sec = (simple_count * _s_sec + complex_count * _c_sec) / max(1, (simple_count + complex_count))
            est_total_sec = math.ceil(len(jobs) / max(1, self.max_threads)) * avg_sec
        else:
            _s_sec = _hist_avg_simple or 20
            _c_sec = _hist_avg_complex or 55
            avg_sec = (simple_count * _s_sec + complex_count * _c_sec) / max(1, (simple_count + complex_count))
            est_total_sec = math.ceil(len(jobs) / max(1, self.max_threads)) * avg_sec
        
        def fmt(sec):
            sec = int(sec)
            if sec >= 3600:
                return f"{sec//3600}时{(sec%3600)//60}分"
            elif sec >= 60:
                return f"{sec//60}分{sec%60}秒"
            else:
                return f"{sec}秒"
        
        # ★ #7 优先使用 effect_speed_db.json 学习数据（比 history.json 更精准）
        _eta_per_task = []
        for _j in jobs:
            _t_obj = _j.get("task")
            if _t_obj:
                _est = self._eta_estimate(_t_obj)
                if _est and _est > 0:
                    _eta_per_task.append(_est)
        _eta_coverage = len(_eta_per_task) / max(1, len(jobs))

        if _eta_coverage >= 0.5:
            # 有足够的学习数据（>=50% 的任务有估算值），覆盖旧历史均值
            _eta_avg = sum(_eta_per_task) / len(_eta_per_task)
            # ★ ceil: 2任务/3线程 → 1批 × 单条均值，不再低估
            est_total_sec = math.ceil(len(jobs) / max(1, self.max_threads)) * _eta_avg
            _hist_tag = " (基于学习数据✨)"
            _weighted_avg = _eta_avg
        else:
            # 学习数据不足，回退到原有逻辑（已在上面计算好 est_total_sec）
            _weighted_avg = (simple_count * (_hist_avg_simple or 14) + complex_count * (_hist_avg_complex or 35)) / max(1, len(jobs))
            _hist_tag = ""

        # ★ 统一显示格式（不再区分简单/复杂，因为不再分池调度）
        self.log(f"📊 任务预估: 共 {len(jobs)} 条, 使用 {gpu_mode_str} 模式合成")
        self.log(f"   ⏱ 估算总耗时约 {fmt(est_total_sec)}{_hist_tag}  (仅作参考,实际取决于素材和硬件)")

        # ★ 存储预估值给 ETA 使用：任务开始初期（<3条完成），用此值作为 prior
        # ★ 语义对齐：运行中 global_avg = elapsed / finished，是"吞吐时间"
        #   （单条墙钟 ÷ 并发数），所以 prior 也必须换算成吞吐时间：
        #   - 学习数据路径：_eta_avg 是"单条在 worker 槽位内的墙钟"，需 ÷ max_threads
        #   - history.json 路径：avg_sec = total_sec/count，已经是吞吐时间，无需除
        #   - 默认常数路径：是"单条独立耗时"，需 ÷ max_threads
        _threads = max(1, getattr(self, 'max_threads', 1) or 1)
        if _eta_coverage >= 0.5:
            self._hist_avg_per_job = _weighted_avg / _threads
        elif _hist_avg_simple or _hist_avg_complex:
            # history.json avg_sec 本身就是吞吐时间（与运行中同语义）
            self._hist_avg_per_job = _weighted_avg
        else:
            # 默认常数 → 单条独立耗时 → 需除并发
            self._hist_avg_per_job = _weighted_avg / _threads
    
    def _run_jobs(self, jobs):
        """后台执行任务"""
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        total = len(jobs)
        self.total_jobs_to_run = total 
        self.finished_job_count = 0 
        self.log(f"⚙️ 开始处理 {total} 个任务...")
        
        # ★ #17 每任务耗时收集：{task_id: {"start": float, "end": float, "queue_name": str, "params": str}}
        self._job_timings = {}

        # ✅ 直接使用 start_synthesis 中设定好的值
        limit = self.max_threads 
        
        self.log(f"🔧 工作线程初始化，最大并发限制：{limit}")
        # ★ 修复：使用 DynamicSemaphore 支持运行时调整线程数
        self._dynamic_sem = self.DynamicSemaphore(limit)
        semaphore = self._dynamic_sem
        
        # ★ 所有模式统一使用主界面线程数控制并发，不再分池
        # GPU 加速模式中，简单任务仍会在 process_job 内自动降级为 GPU+CPU
        ordered_jobs = jobs

        threads = []
        for idx, job_data in enumerate(ordered_jobs):
            if self.stop_flag:
                break

            # ★★★ 修改：按队列顺序派发 + 不浪费空闲线程槽 ★★★
            # 主线程在派发前先抢许可，没有空位就阻塞，保证派发严格按 jobs 列表顺序
            #   - jobs 列表本身就是 task1→task2→… 的顺序构建（见上方第 7448 行起的循环）
            #   - 当前任务派完且仍有空槽时，自动开始派下一任务，无缝衔接
            #   - 仍由 DynamicSemaphore 管理并发数，运行时调整线程数立即生效
            semaphore.acquire()
            if self.stop_flag:
                semaphore.release()
                break

            def process_single_job(job_d, j_idx, t_total):
                # ★★★ 修改：worker 已持有许可，改用 try/finally 保证释放 ★★★
                # 异常或提前 return 时 finally 也会执行 release，避免死锁
                try:
                    if self.stop_flag:
                        return
                    
                    try:
                        # ★ #17 记录单任务开始时间
                        _job_start_t = time.time()
                        _task_obj_ref = job_d["task"]
                        
                        # 1. 执行任务 (process_job 内部已处理：日志、单任务状态、界面刷新)
                        res = self.process_job(
                            job_idx=j_idx - 1, # 注意：如果 j_idx 从 1 开始，这里要减 1 匹配列表索引
                            total_jobs=t_total,
                            task=job_d["task"],
                            vid_idx=job_d["vid_idx"],
                            out_path=job_d["out_path"],
                            task_pools=None, 
                            combination=job_d.get("combination")
                        )
                        
                        # ★ #18 失败自动重试：读取高级设置中的重试次数
                        # 只对"失败/异常/错误"触发重试，"已终止"(用户主动停止)不重试
                        # ★ Bug 5 修复：
                        #   第 1 次重试：保持原始模式（应对网络抖动、NAS 读取超时等临时故障）
                        #   第 2 次及以后：force_cpu_encode=True（应对 NVENC/驱动 bug）
                        #   且所有重试均不再触发 process_job 内部的 GPU Fallback（通过标记避免）
                        auto_retry_enabled = getattr(self, 'auto_retry_enabled', True)
                        _max_retries = 1  # 默认重试 1 次
                        try:
                            _cfg = ConfigManager()
                            _max_retries = max(0, int(_cfg.get("adv_retry_count", 1) or 1))
                        except Exception:
                            pass
                        
                        if (not res) and auto_retry_enabled and _max_retries > 0 and (not self.stop_flag):
                            _task_obj = job_d["task"]
                            _task_status = getattr(_task_obj, 'status', '')
                            if _task_status in ("失败", "错误", "异常"):
                                for _retry_i in range(1, _max_retries + 1):
                                    if self.stop_flag:
                                        break
                                    # 第 1 次重试正常模式（网络/IO 故障），第 2 次起强制 CPU
                                    _use_cpu = (_retry_i >= 2)
                                    _cpu_tag = "（CPU编码）" if _use_cpu else ""
                                    self.log(f"🔄 [{j_idx}/{t_total}] 任务失败，自动重试 {_retry_i}/{_max_retries}{_cpu_tag}：{os.path.basename(job_d['out_path'])}")
                                    _task_obj.status = "运行中"
                                    _task_obj.progress = 0
                                    try:
                                        res = self.process_job(
                                            job_idx=j_idx - 1,
                                            total_jobs=t_total,
                                            task=_task_obj,
                                            vid_idx=job_d["vid_idx"],
                                            out_path=job_d["out_path"],
                                            task_pools=None,
                                            combination=job_d.get("combination"),
                                            force_cpu_encode=_use_cpu,
                                            _skip_internal_fallback=True,
                                        )
                                        if res:
                                            self.log(f"✅ [{j_idx}/{t_total}] 第 {_retry_i} 次重试成功：{os.path.basename(job_d['out_path'])}")
                                            break  # 成功则跳出重试循环
                                        else:
                                            self.log(f"❌ [{j_idx}/{t_total}] 第 {_retry_i} 次重试仍失败")
                                    except Exception as _re:
                                        self.log(f"💥 [{j_idx}/{t_total}] 第 {_retry_i} 次重试异常：{_re}")
                        
                        # ★ #17 记录单任务耗时
                        _job_end_t = time.time()
                        _tid = getattr(_task_obj_ref, 'task_id', f'unknown_{j_idx}')
                        _qname = getattr(_task_obj_ref, 'output_name', '未命名')
                        # 收集参数摘要
                        _params_parts = []
                        if getattr(_task_obj_ref, 'blur_enabled', False): _params_parts.append("模糊")
                        if getattr(_task_obj_ref, 'rotation_enabled', False) and getattr(_task_obj_ref, 'rotation_angle', 0) != 0: _params_parts.append("旋转")
                        if getattr(_task_obj_ref, 'zoom_enabled', False) and getattr(_task_obj_ref, 'zoom_scale', 100) != 100: _params_parts.append("缩放")
                        if any(getattr(_task_obj_ref, 'sticker_enableds', [])): _params_parts.append("贴纸")
                        if getattr(_task_obj_ref, 'bg_material_enabled', False): _params_parts.append("背景素材")
                        if getattr(_task_obj_ref, 'border_enabled', False): _params_parts.append("边框")
                        # ★ 变体增强：列出启用的子滤镜
                        if getattr(_task_obj_ref, 'variant_enabled', False):
                            _v_subs = []
                            if getattr(_task_obj_ref, 'variant_eq_enabled', False): _v_subs.append("色彩")
                            if getattr(_task_obj_ref, 'variant_hue_enabled', False): _v_subs.append("色调")
                            if getattr(_task_obj_ref, 'variant_flip_enabled', False): _v_subs.append("翻转")
                            if getattr(_task_obj_ref, 'variant_noise_enabled', False): _v_subs.append("颗粒")
                            if getattr(_task_obj_ref, 'variant_preset_enabled', False): _v_subs.append("预设")
                            if getattr(_task_obj_ref, 'variant_kenburns_enabled', False): _v_subs.append("推拉")
                            if getattr(_task_obj_ref, 'variant_trim_enabled', False): _v_subs.append("裁切")
                            if getattr(_task_obj_ref, 'variant_randcrop_enabled', False): _v_subs.append("随机裁")
                            if getattr(_task_obj_ref, 'variant_volume_enabled', False): _v_subs.append("音量")
                            if getattr(_task_obj_ref, 'variant_pitch_enabled', False): _v_subs.append("音高")
                            if _v_subs:
                                _params_parts.append(f"变体({'+'.join(_v_subs)})")
                            else:
                                _params_parts.append("变体")
                        _params_str = "+".join(_params_parts) if _params_parts else "基础合成"
                        self._job_timings[f"{_tid}_{j_idx}"] = {
                            "task_id": _tid,
                            "queue_name": _qname,
                            "duration": round(_job_end_t - _job_start_t, 2),
                            "start_t": _job_start_t,
                            "end_t": _job_end_t,
                            "params": _params_str,
                            "status": getattr(_task_obj_ref, 'status', '未知'),
                            "vid_idx": job_d.get("vid_idx", 0),
                        }
                        
                        # 2. 增加全局计数器
                        with self.job_lock: 
                            self.finished_job_count += 1
                            current_count = self.finished_job_count
                            if hasattr(self, '_job_finish_timestamps'):
                                self._job_finish_timestamps.append(time.time())
                        
                        # ✅ 2.5 【关键修复】刷新进度条和队列显示
                        self._update_ui_signal.emit()
                        
                        # 3. 检查是否全部完成
                        if current_count >= t_total:
                            self._check_done_signal.emit()
                            
                    except Exception as e:
                        # 仅在发生未捕获的严重异常时记录
                        self.log(f"💥 [{j_idx}/{t_total}] 线程崩溃：{e}")
                        
                        # 即使崩溃也要增加计数，防止死锁
                        with self.job_lock:
                            self.finished_job_count += 1
                            current_count = self.finished_job_count
                            if hasattr(self, '_job_finish_timestamps'):
                                self._job_finish_timestamps.append(time.time())
                        
                        # ✅ 崩溃后也刷新UI
                        self._update_ui_signal.emit()
                        
                        if current_count >= t_total:
                            self._check_done_signal.emit()
                finally:
                    # ★★★ 修改：无论成功/失败/提前return都释放许可，防止死锁 ★★★
                    semaphore.release()

            # 启动线程 (注意传入的 j_idx 是 1-based 还是 0-based，需与 process_job 内部一致)
            # 假设您的 process_job 期望 job_idx 是 0-based 索引，但日志显示 [1/4]，所以传 idx+1
            # 在 process_single_job 内部调用 process_job 时，我们传入了 j_idx - 1
            t = threading.Thread(
                target=process_single_job, 
                args=(job_data, idx + 1, total), 
                daemon=True
            )
            threads.append(t)
            t.start()
            
            # ★ #13 素材预取：当前任务启动后，后台预取下 1~2 个任务的素材
            # 让 I/O（NAS 拉取）和计算（ffmpeg 编码）并行，减少等待
            if hasattr(self, 'fetcher') and self.fetcher is not None:
                for _lookahead in range(1, 3):  # 预取 idx+1 和 idx+2
                    _next_idx = idx + _lookahead
                    if _next_idx < len(ordered_jobs):
                        _next_task = ordered_jobs[_next_idx].get("task")
                        if _next_task:
                            _prefetch_paths = []
                            # 收集下一任务的所有素材路径
                            for _seg in getattr(_next_task, 'video_segments', []):
                                if _seg and os.path.isdir(_seg):
                                    try:
                                        for _f in os.listdir(_seg)[:5]:  # 每个片段最多预取5个
                                            _fp = os.path.join(_seg, _f)
                                            if os.path.isfile(_fp):
                                                _prefetch_paths.append(_fp)
                                    except Exception:
                                        pass
                            for _sd in getattr(_next_task, 'sticker_dirs', []):
                                if _sd and os.path.isdir(_sd):
                                    try:
                                        for _f in os.listdir(_sd)[:3]:
                                            _fp = os.path.join(_sd, _f)
                                            if os.path.isfile(_fp):
                                                _prefetch_paths.append(_fp)
                                    except Exception:
                                        pass
                            if _prefetch_paths:
                                self.fetcher.prefetch_async(_prefetch_paths)

        # 等待所有线程结束
        for t in threads:
            t.join()
        
        # 兜底检查：如果线程都结束了但 _check_all_done 没被触发（极罕见情况）
        if self.finished_job_count >= total and self.is_running:
             self._check_done_signal.emit()

    def update_progress_ui(self, task, current, total, filepath):
        """
        在主线程更新 UI 进度
        """
        # 这里需要根据您原本的 UI 变量名进行调整
        # 例如：self.progress_label.config(text=f"进度: {current}/{total}")
        # 例如：self.progress_bar['value'] = (current / total) * 100
        print(f"UI 更新: 任务 {task.output_name} 进度 {current}/{total}")
        pass 

    def on_synthesis_complete(self):
        """
        所有任务完成后的回调
        """
        print(">>> 所有队列任务已完成！")
        # 重置按钮状态等
        # self.start_button.config(state="normal")
        pass

    def _on_job_done(self, future, task):
        """单个视频合成完成后的回调 (运行在工作线程)"""
        # 1. 获取结果，捕获异常防止线程静默崩溃
        try:
            future.result()
        except Exception as e:
            # 记录错误，但不中断其他任务
            self.log(f"💥 任务发生未捕获异常：{e}")
            # 可选：将任务标记为失败
            # task.status = "失败" 

        # 2. 更新计数 (线程安全吗？Python GIL 保证简单赋值原子性，但为了严谨，最好加锁或全放 after)
        # 这里我们将所有状态更新都调度到主线程，确保绝对安全
        def update_ui():
            self.finished_job_count += 1
            
            # 更新进度条
            if self.total_jobs_to_run > 0:
                percent = (self.finished_job_count / self.total_jobs_to_run) * 100
                self.prog_var.set(percent); self.progress_bar.setValue(int((percent / 100) * 100))
            
            # 刷新列表显示
            self.upd_q_disp()
            
            # 检查是否全部完成
            self._check_all_done()

        # 调度到主线程执行
        QTimer.singleShot(0, update_ui)

    def _check_all_done(self):
        """检查是否所有视频都跑完了 (必须在主线程调用)"""
        if not hasattr(self, 'finished_job_count') or not hasattr(self, 'total_jobs_to_run'):
            return
            
        if self.finished_job_count >= self.total_jobs_to_run and self.is_running:
            self.is_running = False
            
            # ★ Bug 7 修复：只将"运行中"的任务设为"完成"，不覆盖已经是"失败"/"已终止"/"异常"的状态
            # ★ Bug 4 修复：同时统计视频级失败数，更新 failed_job_count
            _vid_failed = 0
            for t in self.task_queue:
                if t.status in ("运行中", "变体中"):
                    t.status = "完成"
                elif t.status in ("失败", "错误", "异常"):
                    _vid_failed += 1
            self.failed_job_count = _vid_failed
            
            self.log("🏁 所有任务合成完毕！")
            # ✅ _finish_synthesis 内部已包含刷新队列、重置按钮、弹窗通知
            self._finish_synthesis()

    def _show_completion_notification(self):
        """显示完成通知 (智能区分正常完成与用户终止 - 双层统计版)"""
        
        # ================= 【新增】防重复弹窗锁 =================
        if getattr(self, '_notif_shown', False):
            return
        self._notif_shown = True
        # =======================================================
        try:
            # ================= 1. 获取统计数据 =================
            
            # A. 视频级统计 (原子任务)
            total_videos = 0
            if hasattr(self, 'total_jobs_to_run') and self.total_jobs_to_run is not None:
                total_videos = self.total_jobs_to_run
            elif hasattr(self, 'total_jobs_processed') and self.total_jobs_processed is not None:
                total_videos = self.total_jobs_processed
            
            success_videos = getattr(self, 'finished_job_count', 0)
            failed_videos = getattr(self, 'failed_job_count', 0)
            
            # B. 【新增】队列级统计 (用户视角的任务行)
            # 这些变量是在 stop_synthesis 中计算并保存的
            total_requests = getattr(self, 'total_request_count', 0)
            failed_requests = getattr(self, 'failed_request_count', 0)
            
            # 如果队列级统计缺失（例如正常完成时没走 stop_synthesis 的清算逻辑），尝试推算
            # 注意：正常完成时，failed_requests 应该为 0，除非您在 _finish_synthesis 里也做了统计
            # 这里做一个简单的兜底：如果 total_requests 为 0，但我们有视频总数，暂时不显示任务行数，只显示视频数
            # 或者，如果您在正常结束时也更新了 request 计数，这里直接读取即可。
            
            # ================= 2. 判断结束原因 (核心逻辑) =================
            is_stopped = getattr(self, 'was_stopped_by_user', False)
            
            if is_stopped:
                title = "⚠️ 任务已终止"
                if total_requests > 0:
                    message = f"{failed_requests} 个合成任务失败 (共 {total_requests} 个)"
                else:
                    message = f"{failed_videos} 个视频文件合成失败 (共 {total_videos} 个)"
                
                # 【关键】确保这里只调用了一次 messagebox
                messagebox.showwarning(title, message) 
                
                # 【新增】记录日志后直接返回，防止后续逻辑继续执行导致二次弹窗
                self.log(f"🛑 终止确认：{failed_requests} 个任务失败。")
                return  # <--- 加上这个 return，确保函数在这里结束
                
            else:
                # 正常完成逻辑
                title = "✅ 任务完成"
                
                if total_requests > 0 and failed_requests == 0:
                    main_msg = f"{total_requests} 个合成任务全部成功！"
                elif total_requests > 0 and failed_requests > 0:
                    # 正常流程中出现部分失败（非用户停止，而是 FFmpeg 报错）
                    success_req = total_requests - failed_requests
                    main_msg = f"{success_req} 个任务成功，{failed_requests} 个任务失败。"
                else:
                    # 兜底：仅显示视频统计
                    main_msg = f"{total_videos} 个视频文件合成完毕！"
                
                detail_msg = ""
                if total_videos > 0:
                    detail_msg = f"\n\n视频统计：共处理 {total_videos} 个视频 (成功 {success_videos}, 失败 {failed_videos})"
                
                message = f"{main_msg}{detail_msg}"
                self.log("🎉 所有合成任务正常结束。")
            
            # ================= 3. 播放提示音 =================
            if HAS_WINSOUND:
                try:
                    if is_stopped:
                        # 停止时的提示音：短促警示
                        winsound.Beep(800, 200)
                        winsound.Beep(600, 200)
                    else:
                        # 完成时的提示音：欢快
                        winsound.Beep(1000, 150)
                        winsound.Beep(1500, 300)
                except Exception:
                    pass
            
            # ================= 4. 确保主窗口活跃 =================
            try:
                QApplication.processEvents()
                self.activateWindow()
                self.raise_()
                pass  # lower topmost
            except Exception:
                pass

            # ================= 5. 弹出对话框 =================
            messagebox.showinfo(
                title, 
                message,
                parent=self
            )
            
            # ================= 6. 【重要】重置停止标志 =================
            if hasattr(self, 'was_stopped_by_user'):
                self.was_stopped_by_user = False
                
            # 【可选】重置计数变量，防止影响下一次任务（视您的需求而定，通常建议在 start 时重置）
            # self.failed_request_count = 0
            # self.total_request_count = 0
                
        except Exception as e:
            error_msg = f"通知系统严重错误：{e}"
            self.log(f"⚠️ {error_msg}")
            print(error_msg)
            # 降级处理：直接打印
            print(f">>> 任务已结束！成功：{getattr(self, 'finished_job_count', 0)}, 失败：{getattr(self, 'failed_job_count', 0)} <<<")
        
    def _finish_synthesis(self):
        """统一结束处理逻辑 - 安全版 (含队列统计 + 进度条保护)"""
        
        # 1. 先更新状态标志
        self.is_running = False
        self._dynamic_sem = None  # ★ 清理动态信号量
        
        # ================= 【新增核心】2.5 队列级统计 (为弹窗做准备) =================
        # 无论是因为用户停止还是正常完成，都统计一次列表中的任务行数
        total_req = 0
        failed_req = 0
        
        if hasattr(self, 'task_queue'):
            try:
                total_req = len(self.task_queue)
                for t in self.task_queue:
                    # ★ 修复：加入"异常"状态，之前漏统计
                    if t.status in ("失败","错误","已终止","异常"): failed_req += 1
                self.total_request_count = total_req
                self.failed_request_count = failed_req
                self.log(f"📊 最终队列统计：{total_req} 个任务，其中 {failed_req} 个失败。")
            except Exception as e:
                self.log(f"⚠️ 队列统计出错：{e}")
                self.total_request_count = 0; self.failed_request_count = 0
        else:
            self.total_request_count = 0
            self.failed_request_count = 0
        # =======================================================================

        # 2. 更新 UI (这些必须在主线程)
        try:
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            
            # 根据是否被用户停止来显示状态文本
            is_stopped = getattr(self, 'was_stopped_by_user', False)
            
            if is_stopped:
                # === 被用户手动停止的情况 ===
                self.stat_lbl.setText("🛑 已终止")
                
                # 🔥【关键】进度条保持为 0 (由 stop_synthesis 设定)，不要设为 100%
                if hasattr(self, 'progress_bar'):
                    self.progress_bar.setValue(0)
                    self.progress_bar.setFormat("%p%")
                    
            else:
                # === 正常完成的情况 ===
                if self.failed_request_count > 0:
                    self.stat_lbl.setText("⚠️ 部分失败")
                else:
                    self.stat_lbl.setText("✅ 已完成")
                
                # 只有正常完成才把进度条拉满到 100%
                if hasattr(self, 'progress_bar'):
                    self.progress_bar.setValue(100)
                    self.progress_bar.setFormat("100%  完成")
            
            # ✅ 【修复】正常完成时刷新队列显示 (stop时由stop_synthesis已手动更新，不重复刷新)
            if not is_stopped:
                self.upd_q_disp()

        except Exception as e:
            self.log(f"⚠️ UI 更新出错：{e}")

        # 3. 清理线程池 (放在最后，且确保不阻塞)
        if hasattr(self, 'executor') and self.executor is not None:
            try:
                # wait=False 确保立即返回，不会卡住界面
                self.executor.shutdown(wait=False, cancel_futures=True)
            except Exception as e:
                self.log(f"⚠️ 线程池关闭出错：{e}")
            finally:
                self.executor = None
        
        # ★ #13 关闭素材预取线程池
        if hasattr(self, 'fetcher') and self.fetcher is not None:
            try:
                self.fetcher.shutdown_prefetch()
            except Exception:
                pass
        
        # ★ 计算总耗时并显示
        _total_elapsed = time.time() - getattr(self, '_synthesis_start_time', time.time())
        if _total_elapsed >= 3600:
            _elapsed_str = f"{int(_total_elapsed//3600)}时{int((_total_elapsed%3600)//60)}分{int(_total_elapsed%60)}秒"
        elif _total_elapsed >= 60:
            _elapsed_str = f"{int(_total_elapsed//60)}分{int(_total_elapsed%60)}秒"
        else:
            _elapsed_str = f"{int(_total_elapsed)}秒"
        self.log(f"🏁 流程结束，总耗时 {_elapsed_str}，软件运行正常。")
        
        # ★ 强制保存队列状态（确保完成/失败/已终止状态持久化）
        try:
            self.save_queue_to_disk()
        except Exception:
            pass
        # 记录合成历史
        _elapsed = time.time() - getattr(self, '_synthesis_start_time', time.time())
        if _elapsed >= 3600:
            _estr = f"{int(_elapsed//3600)}小时{int((_elapsed%3600)//60)}分{int(_elapsed%60)}秒"
        elif _elapsed >= 60:
            _estr = f"{int(_elapsed//60)}分{int(_elapsed%60)}秒"
        else:
            _estr = f"{int(_elapsed)}秒"
        _s = getattr(self, 'finished_job_count', 0)
        # ★ 修复：用从 task.status 统计的 failed_request_count，而非始终为0的 failed_job_count
        _f = getattr(self, 'failed_request_count', 0)
        _t = getattr(self, 'total_jobs_to_run', 0)
        _gmode_var = getattr(self, 'gpu_mode_var', None)
        _gmode_str = _gmode_var.get() if _gmode_var else 'GPU+CPU'
        
        # ★ #16/#17 构建队列级详情数据
        _detail = None
        _timings = getattr(self, '_job_timings', {})
        if _timings:
            # 按 task_id 聚合：每个队列(task)下有多条视频
            _queue_map = {}  # task_id -> {"name": str, "params": str, "durations": [float], "statuses": [], "start_ts": [], "end_ts": []}
            for _k, _v in _timings.items():
                _qtid = _v.get("task_id", "unknown")
                if _qtid not in _queue_map:
                    _queue_map[_qtid] = {
                        "name": _v.get("queue_name", "未命名"),
                        "params": _v.get("params", "基础合成"),
                        "durations": [],
                        "statuses": [],
                        "start_ts": [],
                        "end_ts": [],
                    }
                _queue_map[_qtid]["durations"].append(_v.get("duration", 0))
                _queue_map[_qtid]["statuses"].append(_v.get("status", "未知"))
                # ★ 收集绝对时间戳用于计算挂钟时间
                if "start_t" in _v and "end_t" in _v:
                    _queue_map[_qtid]["start_ts"].append(_v["start_t"])
                    _queue_map[_qtid]["end_ts"].append(_v["end_t"])
            
            _detail = []
            for _qtid, _qinfo in _queue_map.items():
                _q_total = len(_qinfo["durations"])
                _q_avg = sum(_qinfo["durations"]) / max(1, _q_total)
                _q_failed = sum(1 for s in _qinfo["statuses"] if s in ("失败","错误","异常","已终止"))
                # ★ 挂钟时间 = max(结束时间) - min(开始时间)，并行任务不重复计算
                #   回退：无时间戳数据时仍用累加（兼容旧记录）
                if _qinfo["start_ts"] and _qinfo["end_ts"]:
                    _q_wall = max(_qinfo["end_ts"]) - min(_qinfo["start_ts"])
                else:
                    _q_wall = sum(_qinfo["durations"])  # 旧数据回退
                _detail.append({
                    "queue_name": _qinfo["name"],
                    "count": _q_total,
                    "total_sec": round(_q_wall, 1),
                    "avg_sec": round(_q_avg, 1),
                    "params": _qinfo["params"],
                    "failed": _q_failed,
                })
        
        self._record_history(
            f"{len(self.task_queue)}个队列 共{_t}条 | 成功{_s} 失败{_f} | 耗时{_estr} | {_gmode_str}",
            detail=_detail
        )

        # 4. 【关键】调用弹窗通知
        # ✅ 注意：was_stopped_by_user 的重置移到 _show_completion_notification 内部
        # 确保通知回调能正确读取停止标志
        QTimer.singleShot(100, lambda: self._show_completion_notification())

    def stop_synthesis(self):
        """停止所有合成任务（带确认弹窗 + 强制 UI 刷新 + 精确统计 - Listbox 适配版）"""
        
        # 1. 双重检查：如果确实没在运行，强制重置 UI 并返回
        if not self.is_running:
            self.log("ℹ️ 当前没有正在运行的任务。")
            self.stop_btn.setEnabled(False)
            self.start_btn.setEnabled(True)
            return

        # 2. 用户确认（防止误触）
        try:
            if not messagebox.askyesno("确认停止", 
                "确定要停止所有正在运行的任务吗？\n\n"
                "未完成的任务将被标记为失败，\n"
                "正在生成的视频文件可能会损坏。"):
                return
        except AttributeError:
            tkm = messagebox  # use compat messagebox
            if not tkm.askyesno("确认停止", 
                "确定要停止所有正在运行的任务吗？\n\n"
                "未完成的任务将被标记为失败，\n"
                "正在生成的视频文件可能会损坏。"):
                return

        # 3. 核心停止逻辑
        self.log("🛑 用户确认停止，正在发送终止请求...")
        self.stop_flag = True
        self.was_stopped_by_user = True  # 标记为用户手动停止
        
        # 4. 立即禁用按钮
        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(False)
        self.stat_lbl.setText("正在停止...")

        # ★ 4.5 优化：先标记所有等待中/运行中的任务状态，防止新任务被调度
        #   在杀进程之前做，这样即使有新线程拿到信号量，也会因为 stop_flag 立即退出
        if hasattr(self, 'task_queue'):
            for t in self.task_queue:
                if t.status == "等待中":
                    t.status = "已终止"
                elif t.status == "运行中":
                    t.status = "已终止"
                elif t.status == "变体中":
                    t.status = "已终止"

        # 5. 第一轮：终止所有已知 FFmpeg 进程
        self._terminate_all_ffmpeg_processes()

        # 6. 关闭线程池
        if hasattr(self, 'executor') and self.executor is not None:
            try:
                self.executor.shutdown(wait=False, cancel_futures=True)
            except Exception as e:
                self.log(f"⚠️ 线程池关闭出错：{e}")
        
        # ★ 6.1 等待短暂时间让正在启动的 ffmpeg 进程有机会出现在 running_processes 里
        import time
        time.sleep(0.3)
        
        # ★ 6.2 第二轮：捕杀在第一轮和等待期间新启动的"漏网之鱼"
        self._terminate_all_ffmpeg_processes()
                
        # ================= 🔥【新增】6.2 立即重置进度条 UI =================
        # 无论后续统计如何，用户点击停止后，进度条必须立刻归零，状态变为“正在停止...”
        def reset_progress_visuals():
            if hasattr(self, 'progress_bar'):
                self.progress_bar.setValue(0)
                self.progress_bar.setFormat("%p%")
            # 此时状态标签已经是 "正在停止..."，不需要再次修改，留给后面统计完成后更新为 "已终止"
        
        # 延迟 100ms 执行，确保 UI 线程有机会刷新，让用户看到进度条消失
        QTimer.singleShot(100, reset_progress_visuals)
        # ================================================================ 

        # ================= 【核心新增】6.5 强制清算与界面更新 =================
        # ★ 任务状态已在 4.5 步统一标记,这里只做统计计算

        # A. 视频总数和失败数统计
        actual_total_videos = 0
        actual_failed_videos = 0
        
        if hasattr(self, 'task_queue'):
            actual_total_videos = getattr(self, 'total_jobs_to_run', 0)
            actual_failed_videos = actual_total_videos - getattr(self, 'finished_job_count', 0)
            if actual_failed_videos < 0: actual_failed_videos = 0

        if actual_total_videos > 0:
            self.total_jobs_to_run = actual_total_videos
            self.failed_job_count = actual_failed_videos
            self.finished_job_count = actual_total_videos - actual_failed_videos
            
            self.log(f"🧹 [强制修正] 共 {actual_total_videos} 个视频，{actual_failed_videos} 个未完成。")
        else:
            current_success = getattr(self, 'finished_job_count', 0)
            current_failed = getattr(self, 'failed_job_count', 0)
            total_videos = getattr(self, 'total_jobs_to_run', 0) or getattr(self, 'total_jobs_processed', 0)
            
            missing_videos = total_videos - (current_success + current_failed)
            if missing_videos > 0:
                self.failed_job_count += missing_videos

        # B. 队列级计数
        failed_request_count = 0
        total_request_count = 0
        
        if hasattr(self, 'task_queue'):
            total_request_count = len(self.task_queue)
            for t in self.task_queue:
                if t.status not in ("完成",):
                    failed_request_count += 1
            self.upd_q_disp()
            QApplication.processEvents()


        # 保存统计结果供弹窗使用
        self.failed_request_count = failed_request_count
        self.total_request_count = total_request_count
        
        self.log(f"📊 最终统计：{failed_request_count}/{total_request_count} 个任务失败，共 {self.failed_job_count} 个视频失败。")
        # ===================================================================

        # 7. 延迟重置 UI 并弹窗
        QTimer.singleShot(500, lambda: self._finish_synthesis())

    def _terminate_all_ffmpeg_processes(self):
        """终止所有正在运行的ffmpeg进程 - 安全版"""
        with self.process_lock:
            # 复制列表，防止遍历时修改
            processes_to_terminate = self.running_processes[:]
        
        if not processes_to_terminate:
            self.log("ℹ️ 没有正在运行的 FFmpeg 进程。")
            return

        self.log(f"🔧 正在强制终止 {len(processes_to_terminate)} 个 ffmpeg 进程...")
        
        for process in processes_to_terminate:
            try:
                if process.poll() is None:  # 确认进程还在运行
                    pid = process.pid
                    self.log(f"💀 正在杀死进程 PID: {pid}")
                    
                    if os.name == 'nt':  # Windows
                        # 【关键修改】Windows 下直接用 taskkill 强制杀，不要用 send_signal
                        # creationflags=subprocess.CREATE_NO_WINDOW 防止弹出黑框
                        subprocess.call(
                            f'taskkill /F /PID {pid}', 
                            stdout=subprocess.DEVNULL, 
                            stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW
                        )
                    else:  # Unix/Linux
                        process.kill()
                        
                    # 等待一下确保进程消失，避免资源占用
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass # 即使没退干净，taskkill /F 通常也能搞定
                        
            except ProcessLookupError:
                pass # 进程已经没了，忽略
            except Exception as e:
                self.log(f"⚠️ 终止进程 {process.pid} 时出错: {e}")
        
        # 清空列表
        with self.process_lock:
            self.running_processes.clear()
        
        self.log("✅ 所有 ffmpeg 进程已终止")
        
    def _sync_thread_setting_to_var(self):
        """
        【核心工具】从界面变量 self.th_var 读取最新值并更新 self.max_threads
        适用场景：软件启动初始化、任务开始前的最终确认
        """
        try:
            # 获取界面输入框的值
            val_str = str(self.th_var.get()).strip()
            
            if not val_str:
                raise ValueError("输入为空")
            
            new_limit = int(val_str)
            
            # 安全限制：最小 1，最大 CPU 核心数
            _cpu_limit = getattr(self, '_cpu_count', None) or os.cpu_count() or 64
            self.max_threads = max(1, min(new_limit, _cpu_limit))
            
        except Exception:
            # 如果读取失败或非数字，强制重置为默认值 3
            self.max_threads = 3
            
        # 注意：这里不打印日志，日志由调用者决定何时打印，避免启动时刷屏
        # ★ 实时刷新核心占用标签
        if hasattr(self, '_core_usage_lbl'):
            self._update_core_usage_label()

    # ... (restore_settings 和 save_settings 保持逻辑不变，但可以简化写法) ...
    
    def restore_settings(self):
        """启动时恢复所有界面设置（向后兼容旧版本配置文件）"""
        try:
            self._restore_settings_impl()
        except Exception as e:
            logger.error(f"restore_settings 整体失败 (旧版兼容): {e}", exc_info=True)
            try:
                self.log(f"⚠️ 部分旧版设置恢复失败，已使用默认值: {e}")
            except Exception:
                pass

    def _restore_settings_impl(self):
        cfg = self.cfg.config
        if not cfg: 
            return

        # 辅助函数：安全设置变量（向后兼容：旧配置中类型异常的值会被静默忽略）
        def set_var(var, key, default=""):
            try:
                val = cfg.get(key, default)
                if isinstance(var, BooleanVar):
                    if isinstance(val, str):
                        val = val.strip().lower() in ("1","true","yes","on","y","t")
                    var.set(bool(val))
                else:
                    var.set(str(val))
            except Exception as _e:
                logger.warning(f"恢复设置 {key} 失败 (旧版兼容): {_e}")

        def set_entry(entry, key, default=""):
            try:
                val = cfg.get(key, default)
                if val is None: val = default
                entry.delete(0, "end")
                entry.insert(0, str(val))
                # 如果 Entry 有统计功能，触发一次更新
                if hasattr(entry, '_trigger_update') and val:
                    entry._trigger_update()
            except Exception as _e:
                logger.warning(f"恢复路径 {key} 失败 (旧版兼容): {_e}")

        # --- 1. 恢复基础输出配置 ---
        set_entry(self.out_e, "output_dir", "")
        set_var(self.nm_var, "output_name", "output")
        set_var(self.cnt_var, "output_count", "1")
        set_var(self.res_var, "resolution", "1080x1920")
        set_var(self.br_min, "bitrate_min", "4000")
        set_var(self.br_max, "bitrate_max", "6000")
        set_var(self.th_var, "thread_count", "3")
        if "combine_mode" in cfg:
            self.cm_var.set(cfg["combine_mode"])

        # --- 2. 恢复视频处理参数 ---
        set_var(self.sp_en, "speed_en", False)
        set_var(self.sp_min, "sp_min", "0.98")
        set_var(self.sp_max, "sp_max", "1.02")
        set_var(self.sp_keep, "sp_pitch", False)
        set_var(self.pre_en, "pre_en", False)
        set_var(self.pre_br_var, "pre_br", "6000")
        set_var(self.dr_en, "dr_en", False)
        set_var(self.dr_min, "dr_min", "40")
        set_var(self.dr_max, "dr_max", "50")
        set_var(self.fp_en, "fp_en", False)
        set_var(self.fp_min, "fp_min", "25")
        set_var(self.fp_max, "fp_max", "40")
        set_var(self.zm_en, "zoom_en", False)
        set_var(self.zm_sc, "zoom_sc", "100")
        set_var(self.bd_en, "bd_en", False)
        set_var(self.bd_w, "bd_w", "20")
        set_var(self.bd_a, "bd_a", "1.00")
        set_var(self.bd_s, "bd_style", "四周")
        
        # 恢复颜色按钮背景
        bd_color = cfg.get("bd_color", "#000000")
        self.bd_color = bd_color
        if hasattr(self, 'bd_btn'): self.bd_btn.setStyleSheet(_color_btn_ss(bd_color))
        
        set_var(self.gr_en, "gr_en", False)
        set_var(self.gr_w, "gr_w", "100")
        set_var(self.gr_h, "gr_h", "100")
        set_var(self.gr_th, "gr_th", "2")
        set_var(self.gr_a, "gr_a", "0.50")
        gr_color = cfg.get("gr_color", "#FFFFFF")
        if hasattr(self, "bd_rand"): self.bd_rand.set(cfg.get("bd_rand_color", False))
        if hasattr(self, "gr_rand"): self.gr_rand.set(cfg.get("gr_rand_color", False))
        self.gr_color = gr_color
        if hasattr(self, 'gr_btn'): self.gr_btn.setStyleSheet(_color_btn_ss(gr_color))

        # 恢复新增参数
        set_var(self.blur_en, "blur_en", False)
        set_var(self.blur_str, "blur_str", "20")
        set_var(self.rot_en, "rot_en", False)
        set_var(self.rot_ang, "rot_ang", "0")
        set_var(self.bg_mat_en, "bg_mat_en", False)
        set_entry(self.bg_mat_e, "bg_mat_path", "")
        set_var(self.bg_mat_mode, "bg_mat_mode", "随机循环不重复")
        set_var(self.bgm_db_var, "bgm_db", "0")
        set_var(self.smart_br_en, "smart_bitrate", False)
        if hasattr(self, 'gpu_mode_var'):
            _cfg_gpu_mode = cfg.get("gpu_mode", "GPU+CPU")
            if _cfg_gpu_mode in ("GPU Most", "GPU Pure"):
                _cfg_gpu_mode = "GPU 加速"
            if _cfg_gpu_mode not in ("GPU+CPU", "GPU 加速", "GPU 狂暴"):
                _cfg_gpu_mode = "GPU+CPU"
            if _cfg_gpu_mode in ("GPU 加速", "GPU 狂暴") and not self.nvidia.is_supported:
                _cfg_gpu_mode = "GPU+CPU"
            self.gpu_mode_var.set(_cfg_gpu_mode)

        # 恢复缓存清理偏好
        if hasattr(self, 'auto_clean_var'):
            val = cfg.get("auto_clean_cache_on_exit", True)
            self.auto_clean_var.set(bool(val))
        if hasattr(self, 'preview_duration_spin'):
            self.preview_duration_spin.setValue(int(cfg.get("preview_duration", 20)))
        # ★ 恢复缓存模式
        if hasattr(self, 'cache_mode_combo'):
            _saved_cache_mode = cfg.get("cache_mode", "自动缓存")
            if _saved_cache_mode in ("自动缓存", "强制缓存", "不缓存"):
                self.cache_mode_combo.setCurrentText(_saved_cache_mode)
                self.fetcher.cache_mode = _saved_cache_mode
        if hasattr(self, 'qlb'):
            self.qlb.restore_column_widths(cfg.get("queue_col_widths", []))
            self.qlb.restore_column_visibility(cfg.get("queue_col_hidden", []))

        # 恢复分隔符
        if hasattr(self, 'separator_var'):
            sep = cfg.get("name_separator", "~")
            self.separator_var.set(sep)

        # --- 3. 【核心修复】恢复所有资源路径和状态 ---

        # 3.1 恢复 6 个视频片段
        for i in range(6):
            prefix = f"vid_{i}"
            path = cfg.get(f"{prefix}_path", "")
            enabled = cfg.get(f"{prefix}_enabled", False)
            
            self.vid_vars[i].set(enabled)
            self.vid_entries[i].delete(0, "end")
            self.vid_entries[i].insert(0, path)
            if path:
                self.vid_entries[i]._trigger_update() # 触发统计

        # 3.1.1 #11 恢复正则命名规则和勾选状态
        if hasattr(self, '_vid_naming_rules') and hasattr(self, '_vid_naming_cbs'):
            saved_rules = cfg.get("vid_naming_rules", [{} for _ in range(6)])
            saved_enabled = cfg.get("vid_naming_enabled", [False]*6)
            # ★ 阻塞信号防止 setChecked 触发 _on_nm_cb_toggled 导致互斥状态混乱
            for cb in self._vid_naming_cbs:
                cb.blockSignals(True)
            for i in range(6):
                r = saved_rules[i] if i < len(saved_rules) else {}
                en = saved_enabled[i] if i < len(saved_enabled) else False
                self._vid_naming_rules[i] = r if isinstance(r, dict) else {}
                self._vid_naming_enabled[i] = bool(en)
                self._vid_naming_cbs[i].setChecked(bool(en))
            for cb in self._vid_naming_cbs:
                cb.blockSignals(False)
        # ★ 恢复多套规则集 + 自动队列模板 + 开关
        self._naming_rule_sets = cfg.get("naming_rule_sets", [])
        # ★ 规则库迁移：为每条规则补上稳定 rule_id（供 per-seg 启用集合引用）
        try:
            import uuid as _uuid
            for _rs in self._naming_rule_sets:
                if isinstance(_rs, dict) and not _rs.get("rule_id"):
                    _rs["rule_id"] = str(_uuid.uuid4())[:12]
        except Exception:
            pass
        # ★ per-seg 规则启用集合（按 rule_id 引用）
        #   新字段 naming_rule_enabled_per_seg: list[list[str]]，6 个元素
        #   老配置无此字段 → 从规则的全局 enabled 字段迁移（所有片段同步到旧状态）
        _rule_en_raw = cfg.get("naming_rule_enabled_per_seg", None)
        if isinstance(_rule_en_raw, list) and len(_rule_en_raw) == 6:
            self._vid_rule_enabled_sets = [
                set(str(x) for x in (_lst or []) if x) for _lst in _rule_en_raw
            ]
        else:
            # 迁移：从旧 enabled 字段推导
            _legacy_enabled_ids = {_rs.get("rule_id") for _rs in self._naming_rule_sets
                                   if isinstance(_rs, dict) and _rs.get("enabled") and _rs.get("rule_id")}
            self._vid_rule_enabled_sets = [set(_legacy_enabled_ids) for _ in range(6)]
        # 清理孤儿 id（规则库中已不存在的 id）
        _valid_ids = {_rs.get("rule_id") for _rs in self._naming_rule_sets
                      if isinstance(_rs, dict) and _rs.get("rule_id")}
        self._vid_rule_enabled_sets = [s & _valid_ids for s in self._vid_rule_enabled_sets]
        # ★ 需求1 (v2): 加载全局模板池 + per-seg 启用集合
        _aq_tpl_raw = cfg.get("auto_queue_templates", [])
        if isinstance(_aq_tpl_raw, list) and _aq_tpl_raw and isinstance(_aq_tpl_raw[0], list):
            # 中间版格式 (六元素 list of list): 合并为全局池, 去重
            _seen_names = set(); _merged = []
            for _seg_lst in _aq_tpl_raw:
                if isinstance(_seg_lst, list):
                    for _t in _seg_lst:
                        if isinstance(_t, dict):
                            _nm = _t.get("name", "")
                            if _nm not in _seen_names:
                                _seen_names.add(_nm); _merged.append(_t)
            # 兼容旧字段加载流程: _merged 仍是单层 list, 用迁移函数转双层
            self._auto_queue_shared_templates, self._auto_queue_private_templates = self._migrate_legacy_templates(_merged, cfg)
            _legacy_loaded_via_merge = True
        elif isinstance(_aq_tpl_raw, list):
            # 旧格式或新 v2 格式: 直接当作全局池
            _legacy_list = [t for t in _aq_tpl_raw if isinstance(t, dict)]
            # 优先读新字段, 否则迁移旧字段
            _new_shared = cfg.get("auto_queue_shared_templates")
            _new_priv = cfg.get("auto_queue_private_templates")
            if isinstance(_new_shared, list) and isinstance(_new_priv, list) and len(_new_priv) == 6:
                import copy as _cp
                self._auto_queue_shared_templates = _cp.deepcopy(_new_shared)
                self._auto_queue_private_templates = _cp.deepcopy(_new_priv)
            else:
                self._auto_queue_shared_templates, self._auto_queue_private_templates = self._migrate_legacy_templates(_legacy_list, cfg)
        else:
            self._auto_queue_shared_templates = []
            self._auto_queue_private_templates = [[] for _ in range(6)]

        # per-seg 启用集合 (存为 list[list[int]],运行时转 set)
        _aq_sets_raw = cfg.get("auto_queue_enabled_seg_sets", None)
        if isinstance(_aq_sets_raw, list) and len(_aq_sets_raw) == 6:
            _UNUSED_legacy_sets = [
                set(int(i) for i in (s or []) if isinstance(i, (int, float)))
                for s in _aq_sets_raw
            ]
        else:
            # 没有新字段 → 从旧版本迁移:
            # 旧逻辑里每个模板自带 "enabled" + 全局唯一片段 _legacy_seg, 把所有 enabled 模板下标
            # 写入 _legacy_seg 的集合
            _legacy_seg = cfg.get("auto_queue_seg_idx", -1)
            self._auto_queue_enabled_seg_sets = [set() for _ in range(6)]
            if 0 <= _legacy_seg < 6:
                _enabled_idx = {i for i, t in enumerate([])  # 旧路径已弃用
                                if isinstance(t, dict) and t.get("enabled")}
                pass  # 旧路径弃用

        # 主开关 per-seg
        _aq_me_raw = cfg.get("auto_queue_master_enabled_per_seg", None)
        if isinstance(_aq_me_raw, list) and len(_aq_me_raw) == 6:
            self._auto_queue_master_enabled_per_seg = [bool(x) for x in _aq_me_raw]
        else:
            _legacy_seg = cfg.get("auto_queue_seg_idx", -1)
            self._auto_queue_master_enabled_per_seg = [False] * 6
            if 0 <= _legacy_seg < 6:
                self._auto_queue_master_enabled_per_seg[_legacy_seg] = True

        self._auto_queue_seg_idx = cfg.get("auto_queue_seg_idx", -1)  # 兼容字段
        self._auto_naming_enabled = cfg.get("auto_naming_enabled", [False]*6)

        # 🎨 变体增强主界面配置（持久化恢复）
        try:
            self._variant_enabled_saved = bool(cfg.get("variant_enabled_saved", False))
            _vs = cfg.get("variant_saved_state", {}) or {}
            self._variant_saved_state = dict(_vs) if isinstance(_vs, dict) else {}
            _vp = cfg.get("variant_preset_list", []) or []
            self._variant_preset_list = list(_vp) if isinstance(_vp, list) else []
        except Exception as _e:
            try: self.log(f"⚠️ 恢复变体配置失败：{_e}")
            except Exception: pass
            self._variant_enabled_saved = False
            self._variant_saved_state = {}
            self._variant_preset_list = []
        # ★ Bug6修复：恢复完成后手动重建互斥禁用状态
        if hasattr(self, '_vid_naming_cbs'):
            checked_idx = -1
            for i, cb in enumerate(self._vid_naming_cbs):
                if cb.isChecked():
                    checked_idx = i
                    break
            if checked_idx >= 0:
                for j, cb in enumerate(self._vid_naming_cbs):
                    if j != checked_idx:
                        cb.setEnabled(False)

        # 3.2 恢复 3 个主要资源
        res_map = [
            ("bgm", self.bgm_e, self.bgm_en, self.bgm_mode),
            ("opening", self.op_e, self.op_en, self.op_mode),
            ("ending", self.ed_e, self.ed_en, self.ed_mode)
        ]
        for key, entry, var, mode_var in res_map:
            path = cfg.get(f"{key}_path", "")
            enabled = cfg.get(f"{key}_enabled", False)
            mode = cfg.get(f"{key}_mode", "随机循环不重复")
            
            var.set(enabled)
            mode_var.set(mode)
            entry.delete(0, "end")
            entry.insert(0, path)
            if path:
                entry._trigger_update()

        # 3.3 恢复 4 个贴纸资源
        for i in range(4):
            prefix = f"sticker_{i}"
            path = cfg.get(f"{prefix}_path", "")
            enabled = cfg.get(f"{prefix}_enabled", False)
            mode = cfg.get(f"{prefix}_mode", "随机循环不重复")
            alpha = cfg.get(f"{prefix}_alpha", "1.0")
            
            self.st_vars[i].set(enabled)
            self.st_modes[i].set(mode)
            self.st_alpha_vars[i].set(str(alpha))
            self.st_es[i].delete(0, "end")
            self.st_es[i].insert(0, path)
            if path:
                self.st_es[i]._trigger_update()

        # --- 4. 【新增】恢复命名模块历史记录 ---
        # 从配置文件加载命名模块历史记录
        for i in range(7):
            module_history = cfg.get(f"module_{i}_history", [])
            self.module_history[i] = module_history
            # 如果模块下拉框已存在，更新其值
            if i < len(self.module_comboboxes):
                self.module_comboboxes[i].clear()
                self.module_comboboxes[i].addItems(module_history)

        QApplication.processEvents()

    # ====== 拖拽排序回调 (Feature 9) ======
    def _on_queue_drag_drop(self):
        """拖拽完成后，根据新ID顺序重建task_queue"""
        new_queue = []
        id_map = {getattr(t, 'task_id', ''): t for t in self.task_queue}
        # 优先使用手动计算的新顺序
        new_order = getattr(self.qlb, '_new_order_ids', None)
        if new_order:
            for tid in new_order:
                if tid in id_map:
                    new_queue.append(id_map[tid])
            self.qlb._new_order_ids = None
        else:
            for i in range(self.qlb.topLevelItemCount()):
                tw_item = self.qlb.topLevelItem(i)
                if not tw_item: continue
                tid = tw_item.text(self.qlb.COL_ID)
                if tid and tid in id_map:
                    new_queue.append(id_map[tid])
        # ★ 【关键安全网】拖拽后任务数必须与原数量一致，否则拒绝更新
        # 防止未来任何可能引入的 task_id 碰撞/丢失问题导致任务消失
        if new_queue and len(new_queue) == len(self.task_queue):
            self.task_queue = new_queue
            self.upd_q_disp()
            # #13 拖拽后根据设置决定是否自动调整列宽（重置所有列）
            _auto_resize = self.cfg.config.get("adv_auto_resize_cols", True)
            if _auto_resize:
                self.qlb.reset_all_column_widths()
            self.save_queue_to_disk()
            self.log("🔀 拖拽排序完成，队列已更新")
        else:
            # ★ 进入此分支的三种情况：
            # 1) new_queue 为空 → Qt 展示的 ID 和内存 id_map 的 key 不一致(如截断显示)
            # 2) new_queue 非空但数量少于原队列 → task_id 碰撞导致 dict 去重丢条目
            # 3) new_queue 数量多于原队列(理论不可能,但兼容)
            # 统一处理：拒绝替换 self.task_queue，强制 upd_q_disp 从内存重绘恢复视觉
            if not new_queue:
                self.log(f"⚠️ 拖拽异常：无法重建队列顺序（ID映射失败），已拒绝更新。队列视觉将自动恢复。")
            else:
                lost = len(self.task_queue) - len(new_queue)
                if lost > 0:
                    self.log(f"⚠️ 拖拽异常：重建后任务数({len(new_queue)}) < 原任务数({len(self.task_queue)})，"
                             f"检测到 {lost} 条任务ID冲突导致丢失，已拒绝更新以保护数据。")
                else:
                    self.log(f"⚠️ 拖拽异常：任务数量不一致 ({len(new_queue)} vs {len(self.task_queue)})，已拒绝更新。")
            # ★ 自动修复：扫描并重新分配所有重复/无效的 task_id
            import uuid as _uuid
            _seen = set()
            _fixed = 0
            for t in self.task_queue:
                tid = getattr(t, 'task_id', '') or ''
                if (not tid) or len(tid) < 8 or tid in _seen:
                    while True:
                        new_id = str(_uuid.uuid4())[:8]
                        if new_id not in _seen:
                            break
                    t.task_id = new_id
                    _fixed += 1
                _seen.add(t.task_id)
            if _fixed > 0:
                self.log(f"   🔧 已自动修复 {_fixed} 个冲突ID，请重新尝试拖拽")
                self.save_queue_to_disk()
            # ★ 强制从 self.task_queue 重绘，恢复 Qt 拖拽后的视觉错位
            self.upd_q_disp()

    # ====== 预览已输出视频 (Feature 4a) ======
    def _preview_output_video(self):
        """预览选中任务 - 快速实时生成预览（含片头片尾贴纸等全部元素）
        通过 preview_duration 参数限制每个输入片段的解码时长，
        FFmpeg 只处理前N秒素材，无需等整条视频合成完再裁剪。
        """
        sel = self.qlb.curselection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一个任务"); return
        task = self.task_queue[sel[0]]
        
        # 检查片段
        enabled = [i for i in range(6) if task.video_enabled[i] and task.video_segments[i]]
        if not enabled:
            messagebox.showwarning("提示", "该任务没有启用的视频片段"); return
        
        # 准备组合
        self.prepare_combinations(task)
        if task.global_total == 0:
            messagebox.showwarning("提示", "无法生成组合，请检查素材文件夹"); return
        
        task_pools = {}
        combination = self.get_global_combination(task, 0, task_pools=task_pools)
        if not combination:
            messagebox.showwarning("提示", "无法生成素材组合"); return
        
        out_path = os.path.join(tempfile.gettempdir(), f"preview_{getattr(task,'task_id','x')}_{int(time.time())}.mp4")
        preview_sec = self.preview_duration_spin.value() if hasattr(self, 'preview_duration_spin') else 20
        
        self.log(f"👁 正在为任务 [{task.output_name}] 快速生成预览 ({preview_sec}秒)...")
        
        def run():
            try:
                # 保存原始状态
                original_status = task.status
                
                # 调用 process_job 并传入 preview_duration
                # FFmpeg 会限制每个输入片段只解码 preview_sec 秒，大幅加速
                self.process_job(
                    job_idx=0, total_jobs=1, task=task,
                    vid_idx=0, out_path=out_path,
                    task_pools=task_pools, combination=combination,
                    preview_duration=preview_sec
                )
                
                # 恢复状态（process_job 会改为运行中）
                task.status = original_status
                self._update_ui_signal.emit()
                
                if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                    self._preview_ready_signal.emit(out_path, True)
                    self.log("👁 预览已生成（快速模式）")
                else:
                    self.log("❌ 预览生成失败")
            except Exception as e:
                task.status = original_status if 'original_status' in dir() else "等待中"
                self._update_ui_signal.emit()
                self.log(f"❌ 预览出错: {e}")
        
        threading.Thread(target=run, daemon=True).start()
    
    def _play_video_in_app(self, video_path, delete_on_close=False):
        """预览视频 - QMediaPlayer 内嵌播放（循环+进度条+空格暂停）"""
        if not os.path.exists(video_path):
            self.log(f"❌ 预览文件不存在: {video_path}")
            return
        
        self._setup_qt_multimedia()
        abs_path = os.path.abspath(video_path).replace("\\", "/")
        
        # 自定义 QDialog 支持空格键暂停
        class PreviewDialog(QDialog):
            def __init__(self, parent, toggle_fn):
                super().__init__(parent)
                self._toggle_fn = toggle_fn
            def keyPressEvent(self, event):
                if event.key() == Qt.Key_Space:
                    self._toggle_fn()
                elif event.key() == Qt.Key_Escape:
                    self.accept()
                else:
                    super().keyPressEvent(event)
        
        _toggle_ref = [None]  # 前向引用
        # ★ 当预览被一个已打开的模态对话框（比如变体参数弹窗）触发时，
        #   把预览窗的 parent 设为该模态对话框，确保预览窗 Z 序在其之上
        _parent_for_dlg = self
        try:
            _active_modal = QApplication.activeModalWidget()
            if _active_modal is not None and _active_modal is not self:
                _parent_for_dlg = _active_modal
        except Exception:
            pass
        dlg = PreviewDialog(_parent_for_dlg, lambda: _toggle_ref[0]() if _toggle_ref[0] else None)
        dlg.setWindowTitle(f"预览 - {os.path.basename(video_path)}")
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.setFocusPolicy(Qt.StrongFocus)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # 视频画面 - 保持比例（上下可能有极小黑边）
        video_widget = QVideoWidget()
        video_widget.setStyleSheet("background-color: black;")
        from PySide6.QtCore import Qt as QtConst
        video_widget.setAspectRatioMode(QtConst.KeepAspectRatio)
        layout.addWidget(video_widget)
        
        player = QMediaPlayer(dlg)
        audio = QAudioOutput(dlg)
        audio.setVolume(1.0)
        player.setAudioOutput(audio)
        player.setVideoOutput(video_widget)
        player.setSource(QUrl.fromLocalFile(abs_path))
        player.setLoops(QMediaPlayer.Infinite)
        
        # 进度条
        from PySide6.QtWidgets import QSlider
        progress_slider = QSlider(Qt.Horizontal)
        progress_slider.setRange(0, 1000)
        progress_slider.setFixedHeight(20)
        progress_slider.setStyleSheet(
            "QSlider::groove:horizontal { height: 4px; background: #555; border-radius: 2px; } "
            "QSlider::handle:horizontal { width: 12px; height: 12px; margin: -4px 0; background: #1f6aa5; border-radius: 6px; }")
        layout.addWidget(progress_slider)
        
        _seeking = [False]
        def on_position(pos):
            if not _seeking[0] and player.duration() > 0:
                progress_slider.setValue(int(pos * 1000 / player.duration()))
        player.positionChanged.connect(on_position)
        def on_slider_pressed(): _seeking[0] = True
        def on_slider_released():
            if player.duration() > 0:
                player.setPosition(int(progress_slider.value() * player.duration() / 1000))
            _seeking[0] = False
        progress_slider.sliderPressed.connect(on_slider_pressed)
        progress_slider.sliderReleased.connect(on_slider_released)
        
        # 控制栏（暂停 | 时间 | 拉伸 | 关闭）
        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(8, 6, 8, 6)
        ctrl.setSpacing(10)
        play_btn = QPushButton("⏸ 暂停"); play_btn.setFixedWidth(80)
        time_lbl = QLabel("00:00 / 00:00")
        time_lbl.setStyleSheet("font-size: 11px; color: gray; font-family: monospace;")
        time_lbl.setMinimumWidth(100)
        def toggle_play():
            if player.playbackState() == QMediaPlayer.PlayingState:
                player.pause(); play_btn.setText("▶ 播放")
            else:
                player.play(); play_btn.setText("⏸ 暂停")
        _toggle_ref[0] = toggle_play
        play_btn.clicked.connect(toggle_play)
        ctrl.addWidget(play_btn)
        ctrl.addWidget(time_lbl)
        ctrl.addStretch()
        close_btn = QPushButton("关闭"); close_btn.setFixedWidth(60)
        close_btn.clicked.connect(dlg.accept)
        ctrl.addWidget(close_btn)
        layout.addLayout(ctrl)
        
        def fmt_time(ms):
            s = max(0, ms // 1000)
            return f"{s//60:02d}:{s%60:02d}"
        def update_time(pos):
            time_lbl.setText(f"{fmt_time(pos)} / {fmt_time(player.duration())}")
        player.positionChanged.connect(update_time)
        
        _vp = video_path; _del = delete_on_close
        def on_close():
            player.stop()
            if _del and os.path.exists(_vp):
                try: os.remove(_vp)
                except Exception: pass
        dlg.finished.connect(on_close)
        
        # 视频区域固定 540×960 (9:16)，窗口高度 = 视频 + 进度条 + 控制栏自动叠加
        video_widget.setFixedSize(540, 960)
        dlg.adjustSize()  # 窗口自动适应内容大小
        dlg.setFixedSize(dlg.sizeHint())  # 锁定窗口大小不可拖拽
        dlg.show()
        # ★ 强制把预览窗抬到所有兄弟弹窗之上（例如变体参数弹窗打开时预览被盖住的问题）
        dlg.raise_()
        dlg.activateWindow()
        dlg.setFocus()  # 确保对话框获得焦点（空格键立即生效）
        QApplication.processEvents()
        QTimer.singleShot(200, player.play)
        dlg.exec()
    
    def _setup_qt_multimedia(self):
        """确保 Qt multimedia 后端插件在运行时可被加载
        在 Nuitka onefile 模式下，手动将插件和 FFmpeg DLL 路径加入 Qt 搜索路径
        """
        if getattr(self, '_qt_mm_ready', False):
            return
        self._qt_mm_ready = True
        
        try:
            import PySide6
            from PySide6.QtCore import QCoreApplication
            pyside6_dir = os.path.dirname(PySide6.__file__)
            
            # 搜索所有可能包含 multimedia 插件的路径
            search_roots = [
                pyside6_dir,                                    # 开发模式
                os.path.join(pyside6_dir, "Qt6"),               # 某些 PySide6 版本
                get_exe_dir(),                                  # Nuitka standalone
                os.path.join(get_exe_dir(), "PySide6"),         # Nuitka 解压后
                os.path.join(get_exe_dir(), "PySide6", "Qt6"),  # Nuitka 解压后
            ]
            
            for root in search_roots:
                plugins_dir = os.path.join(root, "plugins")
                if os.path.isdir(plugins_dir):
                    QCoreApplication.addLibraryPath(plugins_dir)
                qt_plugins_dir = os.path.join(root, "qt-plugins")
                if os.path.isdir(qt_plugins_dir):
                    QCoreApplication.addLibraryPath(qt_plugins_dir)
            
            # 确保 FFmpeg DLL 目录在 DLL 搜索路径中
            # ffmpegmediaplugin.dll 加载时需要找到 avcodec-xx.dll 等
            for dll_dir in search_roots:
                if os.path.isdir(dll_dir):
                    try:
                        os.add_dll_directory(dll_dir)
                    except (OSError, AttributeError):
                        pass
                    # 也加入 PATH（兼容旧版 Python）
                    if dll_dir not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")
        except Exception as e:
            print(f"⚠ _setup_qt_multimedia: {e}")

    # ═══════════════════════════════════════════════════════════════
    # 🎨 变体增强 (合成后处理)
    # ═══════════════════════════════════════════════════════════════
    def _build_variant_enhance_group(self, parent_layout):
        """构建变体增强分组 UI — 10 个子滤镜，紧凑横向布局，总开关控制整组启用"""
        # 外层 GroupBox（可勾选 = 总开关）
        vg = QGroupBox("🎨 变体增强（合成后就地处理）")
        vg.setCheckable(True)
        vg.setChecked(False)
        # ★ 深色主题下 checkable GroupBox 的 title 会被 checkbox 盖住顶部几像素
        #   加大顶部 padding 并用 QSS 明确 title 位置
        vg.setStyleSheet("""
            QGroupBox {
                padding-top: 18px;
                margin-top: 8px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 10px;
                padding: 0 4px;
            }
            QGroupBox::indicator {
                width: 14px; height: 14px;
            }
        """)
        self.variant_grp = vg   # 总开关
        vg_l = QVBoxLayout(vg)
        vg_l.setSpacing(4)
        vg_l.setContentsMargins(8, 6, 8, 6)

        # 提示语
        _tip = QLabel("💡 每个合成视频完成后按勾选的滤镜做二次变体处理，原视频就地替换")
        _tip.setStyleSheet("color: gray; font-size: 10px;")
        _tip.setWordWrap(True)
        vg_l.addWidget(_tip)

        # 存所有子控件的字典（按 key 存取，便于 UI ↔ task 绑定）
        self.variant_widgets = {}

        # ── 通用工具：横向一行的"勾选 + 多个小输入框"构造器 ──
        def _make_range_row(key_en, label, fields):
            """fields = [(var_attr, default, validator_spec, width, tooltip), ...]
               每个 field 产生一对（或一个）输入框；返回整行 QHBoxLayout。"""
            row = QHBoxLayout()
            row.setSpacing(4)
            cb = QCheckBox(label)
            cb.setFixedWidth(88)
            self.variant_widgets[f"{key_en}_enabled"] = cb
            row.addWidget(cb)
            for spec in fields:
                lbl_text, lo_key, hi_key, lo_def, hi_def, v_min, v_max, decimals, width = spec
                row.addWidget(QLabel(lbl_text))
                lo_e = QLineEdit(str(lo_def))
                lo_e.setFixedWidth(width)
                if decimals > 0:
                    lo_e.setValidator(QDoubleValidator(v_min, v_max, decimals, lo_e))
                else:
                    lo_e.setValidator(QIntValidator(int(v_min), int(v_max), lo_e))
                self.variant_widgets[lo_key] = lo_e
                row.addWidget(lo_e)
                row.addWidget(QLabel("~"))
                hi_e = QLineEdit(str(hi_def))
                hi_e.setFixedWidth(width)
                if decimals > 0:
                    hi_e.setValidator(QDoubleValidator(v_min, v_max, decimals, hi_e))
                else:
                    hi_e.setValidator(QIntValidator(int(v_min), int(v_max), hi_e))
                self.variant_widgets[hi_key] = hi_e
                row.addWidget(hi_e)
            row.addStretch()
            return row

        # ── 行 1: 色彩调节 eq (4 个参数 + 透明度 → 单行塞不下，拆 2 行) ──
        r_eq1 = QHBoxLayout(); r_eq1.setSpacing(4)
        cb_eq = QCheckBox("色彩调节"); cb_eq.setFixedWidth(88)
        self.variant_widgets["eq_enabled"] = cb_eq
        r_eq1.addWidget(cb_eq)
        def _add_pair(layout, lbl, lo_k, hi_k, lo_def, hi_def, v_min, v_max, dec, width):
            layout.addWidget(QLabel(lbl))
            _tip = f"范围: {v_min} ~ {v_max}  (保存时超出自动钳制)"
            lo_e = QLineEdit(str(lo_def)); lo_e.setFixedWidth(width)
            lo_e.setValidator(QDoubleValidator(v_min, v_max, dec, lo_e))
            lo_e.setToolTip(f"{lbl} 下限 · {_tip}")
            self.variant_widgets[lo_k] = lo_e
            layout.addWidget(lo_e)
            layout.addWidget(QLabel("~"))
            hi_e = QLineEdit(str(hi_def)); hi_e.setFixedWidth(width)
            hi_e.setValidator(QDoubleValidator(v_min, v_max, dec, hi_e))
            hi_e.setToolTip(f"{lbl} 上限 · {_tip}")
            self.variant_widgets[hi_k] = hi_e
            layout.addWidget(hi_e)
        _add_pair(r_eq1, "亮度", "eq_bright_min", "eq_bright_max", -0.05, 0.05, -1.0, 1.0, 2, 44)
        _add_pair(r_eq1, "对比", "eq_cont_min",   "eq_cont_max",    0.92, 1.08,  0.5, 2.0, 2, 44)
        _add_pair(r_eq1, "饱和", "eq_sat_min",    "eq_sat_max",     0.88, 1.15,  0.0, 3.0, 2, 44)
        r_eq1.addStretch()
        vg_l.addLayout(r_eq1)

        r_eq2 = QHBoxLayout(); r_eq2.setSpacing(4)
        r_eq2.addSpacing(92)  # 对齐第一行的勾选框
        _add_pair(r_eq2, "Gamma", "eq_gamma_min", "eq_gamma_max", 0.95, 1.05, 0.5, 2.0, 2, 44)
        _add_pair(r_eq2, "透明", "eq_opa_min",   "eq_opa_max",   0.70, 1.00, 0.0, 1.0, 2, 44)
        r_eq2.addStretch()
        vg_l.addLayout(r_eq2)

        # ── 行 2: 色调偏移 hue ──
        r_hue = QHBoxLayout(); r_hue.setSpacing(4)
        cb_hue = QCheckBox("色调偏移"); cb_hue.setFixedWidth(88)
        self.variant_widgets["hue_enabled"] = cb_hue
        r_hue.addWidget(cb_hue)
        _add_pair(r_hue, "角度°", "hue_min", "hue_max", -20.0, 20.0, -180.0, 180.0, 1, 50)
        _add_pair(r_hue, "透明", "hue_opa_min", "hue_opa_max", 0.70, 1.00, 0.0, 1.0, 2, 44)
        r_hue.addStretch()
        vg_l.addLayout(r_hue)

        # ── 行 3: 镜像翻转 flip + 首尾裁切 trim (共用一行) ──
        r_flip = QHBoxLayout(); r_flip.setSpacing(4)
        cb_flip = QCheckBox("镜像翻转"); cb_flip.setFixedWidth(88)
        self.variant_widgets["flip_enabled"] = cb_flip
        r_flip.addWidget(cb_flip)
        r_flip.addWidget(QLabel("方向"))
        flip_combo = QComboBox()
        flip_combo.addItems(["水平(hflip)", "垂直(vflip)", "随机"])
        flip_combo.setFixedWidth(92)
        self.variant_widgets["flip_mode"] = flip_combo
        r_flip.addWidget(flip_combo)
        cb_flip_chance = QCheckBox("50%概率")
        self.variant_widgets["flip_random_chance"] = cb_flip_chance
        r_flip.addWidget(cb_flip_chance)
        r_flip.addStretch()
        vg_l.addLayout(r_flip)

        # ── 行 4: 胶片颗粒 noise ──
        r_noise = QHBoxLayout(); r_noise.setSpacing(4)
        cb_noise = QCheckBox("胶片颗粒"); cb_noise.setFixedWidth(88)
        self.variant_widgets["noise_enabled"] = cb_noise
        r_noise.addWidget(cb_noise)
        r_noise.addWidget(QLabel("强度"))
        _noise_tip = "强度范围: 1 ~ 40  (保存时超出自动钳制)"
        ns_lo = QLineEdit("3"); ns_lo.setFixedWidth(40)
        ns_lo.setValidator(QIntValidator(1, 40, ns_lo))
        ns_lo.setToolTip(f"颗粒强度 下限 · {_noise_tip}")
        self.variant_widgets["noise_min"] = ns_lo
        r_noise.addWidget(ns_lo); r_noise.addWidget(QLabel("~"))
        ns_hi = QLineEdit("10"); ns_hi.setFixedWidth(40)
        ns_hi.setValidator(QIntValidator(1, 40, ns_hi))
        ns_hi.setToolTip(f"颗粒强度 上限 · {_noise_tip}")
        self.variant_widgets["noise_max"] = ns_hi
        r_noise.addWidget(ns_hi)
        _add_pair(r_noise, "透明", "noise_opa_min", "noise_opa_max", 0.70, 1.00, 0.0, 1.0, 2, 44)
        r_noise.addStretch()
        vg_l.addLayout(r_noise)

        # ── 行 5: 色彩预设 preset ──
        r_preset = QHBoxLayout(); r_preset.setSpacing(4)
        cb_preset = QCheckBox("色彩预设"); cb_preset.setFixedWidth(88)
        self.variant_widgets["preset_enabled"] = cb_preset
        r_preset.addWidget(cb_preset)
        # 预设多选按钮，点击弹窗选择
        preset_btn = QPushButton("选预设…")
        preset_btn.setFixedHeight(22)
        preset_btn.setFixedWidth(90)
        preset_btn.clicked.connect(self._pick_variant_presets)
        self.variant_widgets["preset_btn"] = preset_btn
        r_preset.addWidget(preset_btn)
        preset_lbl = QLabel("（未选）")
        preset_lbl.setStyleSheet("color: gray; font-size: 10px;")
        self.variant_widgets["preset_lbl"] = preset_lbl
        r_preset.addWidget(preset_lbl, 1)
        _add_pair(r_preset, "透明", "preset_opa_min", "preset_opa_max", 0.60, 1.00, 0.0, 1.0, 2, 44)
        vg_l.addLayout(r_preset)

        # ── 行 6: Ken Burns ──
        r_kb = QHBoxLayout(); r_kb.setSpacing(4)
        cb_kb = QCheckBox("Ken Burns"); cb_kb.setFixedWidth(88)
        self.variant_widgets["kenburns_enabled"] = cb_kb
        r_kb.addWidget(cb_kb)
        _add_pair(r_kb, "缩放", "kenburns_scale_min", "kenburns_scale_max", 1.02, 1.08, 1.0, 1.3, 2, 44)
        r_kb.addWidget(QLabel("方向"))
        kb_dir = QComboBox()
        kb_dir.addItems(["推进(in)", "拉远(out)", "随机"])
        kb_dir.setFixedWidth(88)
        self.variant_widgets["kenburns_dir"] = kb_dir
        r_kb.addWidget(kb_dir)
        r_kb.addStretch()
        vg_l.addLayout(r_kb)

        # ── 行 7: 首尾裁切 trim ──
        r_trim = QHBoxLayout(); r_trim.setSpacing(4)
        cb_trim = QCheckBox("首尾裁切"); cb_trim.setFixedWidth(88)
        self.variant_widgets["trim_enabled"] = cb_trim
        r_trim.addWidget(cb_trim)
        _add_pair(r_trim, "开头s", "trim_head_min", "trim_head_max", 0.0, 1.5, 0.0, 10.0, 2, 44)
        _add_pair(r_trim, "结尾s", "trim_tail_min", "trim_tail_max", 0.0, 1.5, 0.0, 10.0, 2, 44)
        r_trim.addStretch()
        vg_l.addLayout(r_trim)

        # ── 行 8: 随机裁剪 randcrop ──
        r_crop = QHBoxLayout(); r_crop.setSpacing(4)
        cb_crop = QCheckBox("随机裁剪"); cb_crop.setFixedWidth(88)
        cb_crop.setToolTip("⚠️ 与 Ken Burns 互斥：Ken Burns 启用时本项自动跳过")
        self.variant_widgets["randcrop_enabled"] = cb_crop
        r_crop.addWidget(cb_crop)
        _add_pair(r_crop, "保留%", "randcrop_min", "randcrop_max", 0.94, 0.99, 0.5, 1.0, 2, 44)
        r_crop.addStretch()
        vg_l.addLayout(r_crop)

        # ── 行 9: 音量 volume + 音高 pitch (共用一行) ──
        r_aud = QHBoxLayout(); r_aud.setSpacing(4)
        cb_vol = QCheckBox("音量 dB"); cb_vol.setFixedWidth(88)
        self.variant_widgets["volume_enabled"] = cb_vol
        r_aud.addWidget(cb_vol)
        _add_pair(r_aud, "", "vol_min", "vol_max", -2.0, 2.0, -12.0, 12.0, 1, 44)
        r_aud.addSpacing(12)
        cb_pitch = QCheckBox("音高 半音"); cb_pitch.setFixedWidth(92)
        self.variant_widgets["pitch_enabled"] = cb_pitch
        r_aud.addWidget(cb_pitch)
        _add_pair(r_aud, "", "pitch_min", "pitch_max", -1.5, 1.5, -6.0, 6.0, 1, 44)
        r_aud.addStretch()
        # 👁 预览按钮（最右）— 用当前弹窗参数对第一个启用片段的首个视频渲染并播放
        # 时长从缓存管理的"预览时间"读取（与主界面预览一致）
        _preview_btn = QPushButton("👁 预览")
        _preview_btn.setFixedSize(70, 22)
        _preview_btn.setToolTip("用当前变体参数对第一个启用片段的首个视频渲染预览并播放\n"
                                "预览时长 = 缓存管理 → 预览时间")
        _preview_btn.clicked.connect(self._preview_variant_params)
        r_aud.addWidget(_preview_btn)
        vg_l.addLayout(r_aud)

        # ── 编码策略行：NVENC + 透明度 blend 时的降级行为 ──
        from PySide6.QtWidgets import QRadioButton, QButtonGroup
        r_enc = QHBoxLayout(); r_enc.setSpacing(4)
        _enc_lbl = QLabel("NVENC+透明度时:")
        _enc_lbl.setToolTip("主任务使用 NVENC 加速时，若变体滤镜用了透明度(<1.0)，\n"
                            "需要在 CPU 内存里做 blend → GPU 往返开销可能抵消加速\n"
                            "可选择自动降级到 CPU 编码，或强制继续 NVENC")
        _enc_lbl.setStyleSheet("color: gray;")
        r_enc.addWidget(_enc_lbl)
        rb_auto = QRadioButton("自动降级 libx264 (推荐)")
        rb_auto.setToolTip("有 blend 时换 libx264（避免 GPU/CPU 数据搬家开销，通常更快）")
        rb_force = QRadioButton("强制 NVENC")
        rb_force.setToolTip("有 blend 也继续用 NVENC（会 hwdownload→blend→hwupload，可能较慢但 CPU 占用低）")
        _grp = QButtonGroup(parent_layout.parent() if hasattr(parent_layout, 'parent') else None)
        _grp.addButton(rb_auto); _grp.addButton(rb_force)
        rb_auto.setChecked(True)  # 默认选自动降级
        self.variant_widgets["nvenc_blend_auto"] = rb_auto
        self.variant_widgets["nvenc_blend_force"] = rb_force
        r_enc.addWidget(rb_auto); r_enc.addWidget(rb_force)
        r_enc.addStretch()
        vg_l.addLayout(r_enc)

        # ★ 底部 stretch — 当弹窗比内容高时，多余空间放底部而不是撑散中间
        vg_l.addStretch(1)

        # 内部用：存预设列表（Python list[str]）
        # ★ 修复：不再在此处清空 _variant_preset_list
        #   调用方（_open_variant_dialog_for_ui / _open_variant_dialog_for_task）
        #   会在 _build 之后从 saved_state 或 task 中恢复正确的列表

        parent_layout.addWidget(vg)

    # ── 变体状态字段映射表（state_key → (widget_key, type, default)）──
    _VARIANT_FIELDS = [
        ('eq_enabled',           'eq_enabled',           'cb', False),
        ('eq_bright_min',        'eq_bright_min',        'fl', -0.05),
        ('eq_bright_max',        'eq_bright_max',        'fl',  0.05),
        ('eq_cont_min',          'eq_cont_min',          'fl',  0.92),
        ('eq_cont_max',          'eq_cont_max',          'fl',  1.08),
        ('eq_sat_min',           'eq_sat_min',           'fl',  0.88),
        ('eq_sat_max',           'eq_sat_max',           'fl',  1.15),
        ('eq_gamma_min',         'eq_gamma_min',         'fl',  0.95),
        ('eq_gamma_max',         'eq_gamma_max',         'fl',  1.05),
        ('eq_opa_min',           'eq_opa_min',           'fl',  0.70),
        ('eq_opa_max',           'eq_opa_max',           'fl',  1.00),
        ('hue_enabled',          'hue_enabled',          'cb', False),
        ('hue_min',              'hue_min',              'fl', -20.0),
        ('hue_max',              'hue_max',              'fl',  20.0),
        ('hue_opa_min',          'hue_opa_min',          'fl',  0.70),
        ('hue_opa_max',          'hue_opa_max',          'fl',  1.00),
        ('flip_enabled',         'flip_enabled',         'cb', False),
        ('flip_mode',            'flip_mode',            'flipcombo', 'hflip'),
        ('flip_random_chance',   'flip_random_chance',   'cb', False),
        ('noise_enabled',        'noise_enabled',        'cb', False),
        ('noise_min',            'noise_min',            'in',  3),
        ('noise_max',            'noise_max',            'in',  10),
        ('noise_opa_min',        'noise_opa_min',        'fl',  0.70),
        ('noise_opa_max',        'noise_opa_max',        'fl',  1.00),
        ('preset_enabled',       'preset_enabled',       'cb', False),
        ('preset_opa_min',       'preset_opa_min',       'fl',  0.60),
        ('preset_opa_max',       'preset_opa_max',       'fl',  1.00),
        ('kenburns_enabled',     'kenburns_enabled',     'cb', False),
        ('kenburns_scale_min',   'kenburns_scale_min',   'fl',  1.02),
        ('kenburns_scale_max',   'kenburns_scale_max',   'fl',  1.08),
        ('kenburns_dir',         'kenburns_dir',         'kbcombo', 'random'),
        ('trim_enabled',         'trim_enabled',         'cb', False),
        ('trim_head_min',        'trim_head_min',        'fl',  0.0),
        ('trim_head_max',        'trim_head_max',        'fl',  1.5),
        ('trim_tail_min',        'trim_tail_min',        'fl',  0.0),
        ('trim_tail_max',        'trim_tail_max',        'fl',  1.5),
        ('randcrop_enabled',     'randcrop_enabled',     'cb', False),
        ('randcrop_min',         'randcrop_min',         'fl',  0.94),
        ('randcrop_max',         'randcrop_max',         'fl',  0.99),
        ('volume_enabled',       'volume_enabled',       'cb', False),
        ('vol_min',              'vol_min',              'fl', -2.0),
        ('vol_max',              'vol_max',              'fl',  2.0),
        ('pitch_enabled',        'pitch_enabled',        'cb', False),
        ('pitch_min',             'pitch_min',            'fl', -1.5),
        ('pitch_max',             'pitch_max',            'fl',  1.5),
        # 编码策略（NVENC + blend 时）：'auto' / 'force'
        ('nvenc_with_blend_mode', 'nvenc_blend_auto',     'nvenc_blend', 'auto'),
    ]

    def _variant_widgets_to_state(self, widgets, preset_list):
        """把 widgets 的当前值收集为 state dict；数值超出 validator 范围时自动钳制"""
        state = {}
        for skey, wkey, typ, default in self._VARIANT_FIELDS:
            w = widgets.get(wkey)
            if w is None:
                state[skey] = default
                continue
            try:
                if typ == 'cb':
                    state[skey] = bool(w.isChecked())
                elif typ == 'fl':
                    v = float(w.text().strip() or default)
                    # ★ 钳制到 validator 范围
                    try:
                        _vd = w.validator()
                        if _vd is not None:
                            v = max(_vd.bottom(), min(_vd.top(), v))
                    except Exception: pass
                    state[skey] = v
                elif typ == 'in':
                    v = int(float(w.text().strip() or default))
                    try:
                        _vd = w.validator()
                        if _vd is not None:
                            v = max(int(_vd.bottom()), min(int(_vd.top()), v))
                    except Exception: pass
                    state[skey] = v
                elif typ == 'flipcombo':
                    t = w.currentText()
                    state[skey] = "hflip" if "水平" in t else ("vflip" if "垂直" in t else "random")
                elif typ == 'kbcombo':
                    t = w.currentText()
                    state[skey] = "in" if "推进" in t else ("out" if "拉远" in t else "random")
                elif typ == 'nvenc_blend':
                    # w 是 "自动降级" 单选按钮；force 按钮对应 widgets["nvenc_blend_force"]
                    _auto_rb = w
                    _force_rb = widgets.get("nvenc_blend_force")
                    if _force_rb is not None and _force_rb.isChecked():
                        state[skey] = "force"
                    elif _auto_rb.isChecked():
                        state[skey] = "auto"
                    else:
                        state[skey] = "auto"  # 兜底
            except Exception:
                state[skey] = default
        state["preset_list"] = list(preset_list) if preset_list else []
        return state

    def _variant_state_to_widgets(self, widgets, state):
        """把 state dict 填入 widgets"""
        def _get(k, default): return state.get(k, default) if state else default
        for skey, wkey, typ, default in self._VARIANT_FIELDS:
            w = widgets.get(wkey)
            if w is None: continue
            v = _get(skey, default)
            try:
                if typ == 'cb':
                    w.setChecked(bool(v))
                elif typ == 'fl':
                    if 'bright' in skey: fmt = "%.3f"
                    elif any(x in skey for x in ['hue_min','hue_max','vol_','pitch_']): fmt = "%.1f"
                    else: fmt = "%.2f"
                    w.setText(fmt % float(v))
                elif typ == 'in':
                    w.setText("%d" % int(v))
                elif typ == 'flipcombo':
                    w.setCurrentIndex({"hflip":0,"vflip":1,"random":2}.get(v, 0))
                elif typ == 'kbcombo':
                    w.setCurrentIndex({"in":0,"out":1,"random":2}.get(v, 2))
                elif typ == 'nvenc_blend':
                    _auto_rb = w  # "nvenc_blend_auto"
                    _force_rb = widgets.get("nvenc_blend_force")
                    if str(v) == "force":
                        if _force_rb is not None: _force_rb.setChecked(True)
                    else:
                        _auto_rb.setChecked(True)
            except Exception:
                pass

    def _variant_state_to_task(self, state, enabled, task):
        """把 state dict + 总开关写到 task 的 variant_* 字段"""
        try:
            task.variant_enabled = bool(enabled)
        except Exception:
            task.variant_enabled = False
        for skey, _wk, _t, default in self._VARIANT_FIELDS:
            if skey in state:
                setattr(task, f"variant_{skey}", state[skey])
        task.variant_preset_list = list(state.get("preset_list", []))

    def _variant_task_to_state(self, task):
        """从 task 字段读出 state + 总开关"""
        enabled = bool(getattr(task, 'variant_enabled', False))
        state = {}
        for skey, _wk, _t, default in self._VARIANT_FIELDS:
            state[skey] = getattr(task, f"variant_{skey}", default)
        state["preset_list"] = list(getattr(task, 'variant_preset_list', []))
        return state, enabled

    def _open_variant_dialog_for_ui(self):
        """主界面"变体参数"按钮 — 编辑 self._variant_saved_state"""
        # ★ 权限检查：半年版以下禁用
        if not getattr(self, '_has_pro_features', True):
            QMessageBox.information(self, "功能升级提示",
                f"🔒 此功能需要「半年版」或以上套餐才能使用。\n\n"
                f"您当前的授权时长为 {getattr(self, '_original_days', 0)} 天，需要 180 天及以上。\n\n"
                f"请升级套餐后重新登录即可解锁。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("🎨 变体增强（合成后就地处理）")
        dlg.setMinimumWidth(680)
        # 不设 setMinimumHeight，让弹窗按内容自适应高度
        root = QVBoxLayout(dlg)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        self._build_variant_enhance_group(root)
        # 用保存的状态填充 widgets
        self._variant_state_to_widgets(self.variant_widgets, self._variant_saved_state)
        # ★ 修复：从 saved_state 恢复预设列表（_build_variant_enhance_group 不再初始化它）
        self._variant_preset_list = list(
            (self._variant_saved_state or {}).get("preset_list", [])
        )
        self.variant_grp.setChecked(bool(self._variant_enabled_saved))
        # 预设摘要
        self._refresh_variant_preset_label()
        # 按钮行：导出 / 导入 ... 取消 / 应用
        btn_row = QHBoxLayout()
        _export_btn = QPushButton("📤 导出")
        _export_btn.setToolTip("导出当前变体参数到 .variant.json 文件")
        _export_btn.setFixedHeight(26)
        _import_btn = QPushButton("📥 导入")
        _import_btn.setToolTip("从 .variant.json 文件导入变体参数（覆盖当前配置）")
        _import_btn.setFixedHeight(26)
        btn_row.addWidget(_export_btn)
        btn_row.addWidget(_import_btn)
        btn_row.addStretch()
        cancel_btn = QPushButton("取消"); cancel_btn.clicked.connect(dlg.reject)
        ok_btn = QPushButton("✅ 应用"); ok_btn.setStyleSheet("font-weight: bold;")
        btn_row.addWidget(cancel_btn); btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

        def _on_export():
            # 读当前 widgets 值（未"应用"也可导出）
            cur_state = self._variant_widgets_to_state(self.variant_widgets, self._variant_preset_list)
            cur_enabled = bool(self.variant_grp.isChecked())
            self._variant_export_json(cur_state, self._variant_preset_list, cur_enabled, "variant_main")
        _export_btn.clicked.connect(_on_export)

        def _on_import():
            res = self._variant_import_json()
            if res is None:
                return
            enabled, state, preset_list = res
            self._variant_preset_list = list(preset_list)
            self._variant_state_to_widgets(self.variant_widgets, state)
            self.variant_grp.setChecked(enabled)
            self._refresh_variant_preset_label()
        _import_btn.clicked.connect(_on_import)

        def _apply():
            self._variant_saved_state = self._variant_widgets_to_state(
                self.variant_widgets, self._variant_preset_list)
            self._variant_enabled_saved = bool(self.variant_grp.isChecked())
            dlg.accept()
        ok_btn.clicked.connect(_apply)
        try: self._apply_dialog_theme(dlg)
        except Exception: pass
        dlg.exec()

    def _open_variant_dialog_for_task(self, task):
        """队列编辑对话框"变体参数"按钮 — 直接编辑 task 的变体字段"""
        # ★ 权限检查：半年版以下禁用
        if not getattr(self, '_has_pro_features', True):
            QMessageBox.information(self, "功能升级提示",
                f"🔒 此功能需要「半年版」或以上套餐才能使用。\n\n"
                f"您当前的授权时长为 {getattr(self, '_original_days', 0)} 天，需要 180 天及以上。\n\n"
                f"请升级套餐后重新登录即可解锁。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("🎨 变体增强（当前任务）")
        dlg.setMinimumWidth(660)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        # 保存主界面的 preset_list（弹窗复用同一套 widget 所以会改 self._variant_preset_list）
        _main_preset_backup = list(getattr(self, '_variant_preset_list', []))
        self._build_variant_enhance_group(root)
        state, enabled = self._variant_task_to_state(task)
        # ★ 修复：_build 之后从 task 恢复预设列表（_build 不再初始化它）
        self._variant_preset_list = list(getattr(task, 'variant_preset_list', []))
        self._variant_state_to_widgets(self.variant_widgets, state)
        self.variant_grp.setChecked(enabled)
        self._refresh_variant_preset_label()
        # 底部按钮行: 读取主界面参数 | 导出 | 导入 | 取消 | 应用
        btn_row = QHBoxLayout()
        _load_btn = QPushButton("📥 读取主界面参数")
        _load_btn.setToolTip("把主界面变体弹窗里保存的参数一键加载到当前任务配置")
        _load_btn.setFixedHeight(26)
        btn_row.addWidget(_load_btn)
        _export_btn = QPushButton("📤 导出")
        _export_btn.setToolTip("导出当前任务变体参数到 .variant.json 文件")
        _export_btn.setFixedHeight(26)
        btn_row.addWidget(_export_btn)
        _import_btn = QPushButton("📥 导入")
        _import_btn.setToolTip("从 .variant.json 文件导入变体参数（覆盖当前配置）")
        _import_btn.setFixedHeight(26)
        btn_row.addWidget(_import_btn)
        btn_row.addStretch()
        cancel_btn = QPushButton("取消"); cancel_btn.clicked.connect(dlg.reject)
        ok_btn = QPushButton("✅ 应用"); ok_btn.setStyleSheet("font-weight: bold;")
        btn_row.addWidget(cancel_btn); btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

        def _on_export():
            cur_state = self._variant_widgets_to_state(self.variant_widgets, self._variant_preset_list)
            cur_enabled = bool(self.variant_grp.isChecked())
            self._variant_export_json(cur_state, self._variant_preset_list, cur_enabled,
                                       f"variant_task_{getattr(task, 'task_id', 'x')}")
        _export_btn.clicked.connect(_on_export)

        def _on_import():
            res = self._variant_import_json()
            if res is None: return
            en, st, pl = res
            self._variant_preset_list = list(pl)
            self._variant_state_to_widgets(self.variant_widgets, st)
            self.variant_grp.setChecked(en)
            self._refresh_variant_preset_label()
        _import_btn.clicked.connect(_on_import)

        # 读取主界面参数 — 把 self._variant_saved_state + _variant_enabled_saved 加载到当前 widgets
        def _load_from_main():
            _saved = getattr(self, '_variant_saved_state', {}) or {}
            _en = bool(getattr(self, '_variant_enabled_saved', False))
            _main_presets = list(_main_preset_backup)  # 备份里就是主界面当前的预设列表
            # 先更新预设列表（widgets 里 label 会在 _variant_state_to_widgets 后刷新）
            self._variant_preset_list = list(_main_presets)
            # 应用状态到 widgets
            self._variant_state_to_widgets(self.variant_widgets, _saved)
            self.variant_grp.setChecked(_en)
            self._refresh_variant_preset_label()
            try:
                self.log("📥 已从主界面读取变体参数到当前任务配置")
            except Exception:
                pass
        _load_btn.clicked.connect(_load_from_main)

        def _apply():
            new_state = self._variant_widgets_to_state(
                self.variant_widgets, self._variant_preset_list)
            self._variant_state_to_task(new_state, self.variant_grp.isChecked(), task)
            dlg.accept()
        ok_btn.clicked.connect(_apply)
        try: self._apply_dialog_theme(dlg)
        except Exception: pass
        dlg.exec()
        # 恢复主界面的 preset_list（避免任务编辑污染主界面配置）
        self._variant_preset_list = _main_preset_backup

    def _refresh_variant_preset_label(self):
        """用 self._variant_preset_list 刷新 variant_widgets 里的预设 label"""
        w = getattr(self, 'variant_widgets', {})
        _lbl = w.get("preset_lbl") if w else None
        if _lbl is None: return
        _list = getattr(self, '_variant_preset_list', [])
        if _list:
            txt = "、".join(_list[:3])
            if len(_list) > 3: txt += f"…({len(_list)}项)"
            _lbl.setText(f"✓ {txt}")
            _lbl.setStyleSheet("color: #4caf50; font-size: 10px;")
        else:
            _lbl.setText("（未选）")
            _lbl.setStyleSheet("color: gray; font-size: 10px;")

    def _read_variant_ui_to_task(self, t):
        """把主界面已保存的变体 state 写入 task（不再依赖活着的 widgets）"""
        self._variant_state_to_task(
            self._variant_saved_state, self._variant_enabled_saved, t)

    def _task_to_variant_cfg(self, task):
        """把 task 上的 variant_* 字段转成 variant_tools.ParamSampler 需要的 cfg dict"""
        return {
            "eq_enabled":        getattr(task, 'variant_eq_enabled', False),
            "eq_bright_min":     getattr(task, 'variant_eq_bright_min', -0.05),
            "eq_bright_max":     getattr(task, 'variant_eq_bright_max',  0.05),
            "eq_cont_min":       getattr(task, 'variant_eq_cont_min',    0.92),
            "eq_cont_max":       getattr(task, 'variant_eq_cont_max',    1.08),
            "eq_sat_min":        getattr(task, 'variant_eq_sat_min',     0.88),
            "eq_sat_max":        getattr(task, 'variant_eq_sat_max',     1.15),
            "eq_gamma_min":      getattr(task, 'variant_eq_gamma_min',   0.95),
            "eq_gamma_max":      getattr(task, 'variant_eq_gamma_max',   1.05),
            "eq_opa_min":        getattr(task, 'variant_eq_opa_min',     0.70),
            "eq_opa_max":        getattr(task, 'variant_eq_opa_max',     1.00),
            "hue_enabled":       getattr(task, 'variant_hue_enabled', False),
            "hue_min":           getattr(task, 'variant_hue_min', -20.0),
            "hue_max":           getattr(task, 'variant_hue_max',  20.0),
            "hue_opa_min":       getattr(task, 'variant_hue_opa_min', 0.70),
            "hue_opa_max":       getattr(task, 'variant_hue_opa_max', 1.00),
            "flip_enabled":      getattr(task, 'variant_flip_enabled', False),
            "flip_mode":         getattr(task, 'variant_flip_mode', 'hflip'),
            "flip_random_chance":getattr(task, 'variant_flip_random_chance', False),
            "noise_enabled":     getattr(task, 'variant_noise_enabled', False),
            "noise_min":         getattr(task, 'variant_noise_min', 3),
            "noise_max":         getattr(task, 'variant_noise_max', 10),
            "noise_opa_min":     getattr(task, 'variant_noise_opa_min', 0.70),
            "noise_opa_max":     getattr(task, 'variant_noise_opa_max', 1.00),
            "preset_enabled":    getattr(task, 'variant_preset_enabled', False),
            "preset_list":       list(getattr(task, 'variant_preset_list', [])),
            "preset_opa_min":    getattr(task, 'variant_preset_opa_min', 0.60),
            "preset_opa_max":    getattr(task, 'variant_preset_opa_max', 1.00),
            "kenburns_enabled":  getattr(task, 'variant_kenburns_enabled', False),
            "kenburns_scale_min":getattr(task, 'variant_kenburns_scale_min', 1.02),
            "kenburns_scale_max":getattr(task, 'variant_kenburns_scale_max', 1.08),
            "kenburns_dir":      getattr(task, 'variant_kenburns_dir', 'random'),
            "trim_enabled":      getattr(task, 'variant_trim_enabled', False),
            "trim_head_min":     getattr(task, 'variant_trim_head_min', 0.0),
            "trim_head_max":     getattr(task, 'variant_trim_head_max', 1.5),
            "trim_tail_min":     getattr(task, 'variant_trim_tail_min', 0.0),
            "trim_tail_max":     getattr(task, 'variant_trim_tail_max', 1.5),
            "randcrop_enabled":  getattr(task, 'variant_randcrop_enabled', False),
            "randcrop_min":      getattr(task, 'variant_randcrop_min', 0.94),
            "randcrop_max":      getattr(task, 'variant_randcrop_max', 0.99),
            "volume_enabled":    getattr(task, 'variant_volume_enabled', False),
            "vol_min":           getattr(task, 'variant_vol_min', -2.0),
            "vol_max":           getattr(task, 'variant_vol_max',  2.0),
            "pitch_enabled":     getattr(task, 'variant_pitch_enabled', False),
            "pitch_min":         getattr(task, 'variant_pitch_min', -1.5),
            "pitch_max":         getattr(task, 'variant_pitch_max',  1.5),
        }

    def _post_process_variant(self, task, out_path):
        """★ 合成成功后对 out_path 做一次变体处理，原子替换原文件。
        
        失败时：默认保留原文件（高级设置可改）；只记日志不影响任务状态。
        编码器策略：主任务用 NVENC 时，变体也用 h264_nvenc；但若变体含透明度滤镜(blend)，
        看 task.variant_nvenc_with_blend_mode 决定降级到 libx264 或继续 NVENC。
        """
        # 快速校验
        if not getattr(task, 'variant_enabled', False):
            return
        if not out_path or not os.path.exists(out_path):
            return
        # ★ 修复：用户已点停止时，跳过变体处理
        if self.stop_flag:
            return
        # 检查是否有任何子滤镜启用
        _any_enabled = any([
            getattr(task, f, False) for f in (
                'variant_eq_enabled','variant_hue_enabled','variant_flip_enabled',
                'variant_noise_enabled','variant_preset_enabled','variant_kenburns_enabled',
                'variant_trim_enabled','variant_randcrop_enabled',
                'variant_volume_enabled','variant_pitch_enabled',
            )
        ])
        if not _any_enabled:
            return

        # ★ 读取高级设置：失败时是否保留源视频（默认 True 保留）
        _keep_source_on_failure = bool(
            self.cfg.config.get("adv_variant_keep_source_on_failure", True)
        )

        def _on_failure(tmp_path_to_clean):
            """失败统一处理：清理临时文件 + 根据设置决定是否删除源视频"""
            # 清临时文件
            try:
                if tmp_path_to_clean and os.path.exists(tmp_path_to_clean):
                    os.remove(tmp_path_to_clean)
            except Exception: pass
            # 决定是否删源
            if not _keep_source_on_failure:
                try:
                    if os.path.exists(out_path):
                        os.remove(out_path)
                        self.log(f"🗑️ 按高级设置删除变体失败的源视频：{os.path.basename(out_path)}")
                        # 同时把任务标记为失败（让用户能看到状态）
                        try:
                            task.status = "异常"
                        except Exception: pass
                except Exception as _de:
                    self.log(f"⚠️ 删除源视频失败：{_de}")
        
        try:
            from video_variant_tools import (
                ParamSampler, build_ffmpeg_cmd, _probe_video
            )
        except Exception as e:
            self.log(f"⚠️ 变体模块加载失败，跳过变体处理：{e}")
            return
        
        try:
            ffmpeg_path = self.nvidia.ffmpeg_path if hasattr(self, 'nvidia') else 'ffmpeg'
            # 探测输入视频属性
            try:
                probe = _probe_video(ffmpeg_path, out_path)
            except Exception as e:
                self.log(f"⚠️ 变体探测失败（{os.path.basename(out_path)}）：{e}")
                return
            
            # 采样参数
            cfg = self._task_to_variant_cfg(task)
            p = ParamSampler(cfg).sample()
            # ★ Ken Burns + 随机裁剪 互斥提示（采样器已自动跳过 randcrop）
            if getattr(p, '_skipped_randcrop_by_kenburns', False):
                self.log(f"⚠️ [{getattr(task,'output_name','?')}] Ken Burns 启用，自动跳过随机裁剪（防止放大重叠）")
            
            # 决定编码器：
            #   主任务非 NVENC → libx264
            #   主任务 NVENC 且无 blend → h264_nvenc
            #   主任务 NVENC 且有 blend → 看用户选的 variant_nvenc_with_blend_mode
            #       "auto"  (默认) → 降级 libx264（避免 hwdownload/hwupload 开销）
            #       "force"        → 强制 h264_nvenc（走 hwdownload→blend→hwupload）
            _use_nvenc = bool(getattr(task, 'use_nvidia', False)) and bool(
                getattr(self, 'nvidia', None) and self.nvidia.is_supported
            )
            # 判断是否会进入 filter_complex 模式（透明度<1 的滤镜）
            _needs_blend = (
                (getattr(task, 'variant_eq_enabled', False) and p.eq_opacity < 0.999)
                or (getattr(task, 'variant_hue_enabled', False) and p.hue_opacity < 0.999
                    and abs(p.hue_degrees) > 0.5)
                or (getattr(task, 'variant_noise_enabled', False) and p.noise_opacity < 0.999
                    and p.noise_strength > 0)
                or (getattr(task, 'variant_preset_enabled', False) and p.preset_opacity < 0.999
                    and p.preset_name and p.preset_name != "无")
            )
            if _use_nvenc:
                if _needs_blend:
                    _blend_mode = str(getattr(task, 'variant_nvenc_with_blend_mode', 'auto') or 'auto')
                    if _blend_mode == 'force':
                        output_codec = "h264_nvenc"
                    else:  # 'auto' 或其他值 → 降级
                        output_codec = "libx264"
                else:
                    output_codec = "h264_nvenc"
            else:
                output_codec = "libx264"
            
            # 变体码率：检查是否启用独立码率设置
            if self.cfg.config.get("adv_variant_custom_bitrate", False):
                import random as _rnd_br
                _vbr_lo = int(self.cfg.config.get("adv_variant_br_min", 4000))
                _vbr_hi = int(self.cfg.config.get("adv_variant_br_max", 6000))
                if _vbr_lo > _vbr_hi:
                    _vbr_lo, _vbr_hi = _vbr_hi, _vbr_lo
                _br = f"{_rnd_br.randint(_vbr_lo, _vbr_hi)}k"
            else:
                # 默认：使用主任务的上限比特率（保持画质一致）
                _br = getattr(task, 'bitrate_max', '6000k') or '6000k'
                if not str(_br).endswith('k'):
                    _br = f"{_br}k"
            
            # 临时文件：原子替换
            tmp_path = out_path + ".variant.tmp.mp4"
            try:
                cmd = build_ffmpeg_cmd(
                    ffmpeg_path, out_path, tmp_path, p, probe,
                    output_codec=output_codec, bitrate=_br, preset_x264="fast"
                )
            except Exception as e:
                self.log(f"⚠️ 变体命令构建失败：{e}")
                return

            # 执行
            try:
                # ★ 修复：执行前再次检查停止标志
                if self.stop_flag:
                    try:
                        if os.path.exists(tmp_path): os.remove(tmp_path)
                    except Exception: pass
                    return
                _t0 = time.time()
                _si = None
                if os.name == 'nt':
                    _si = subprocess.STARTUPINFO()
                    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                # ★ 修复：使用 Popen 替代 run，以便在 stop_flag 时立即终止进程
                _proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    startupinfo=_si,
                    env=self._build_ffmpeg_env()  # ★★★ 新增：变体处理也使用自定义临时目录
                )
                # 轮询等待，每 0.5 秒检查一次 stop_flag
                while _proc.poll() is None:
                    if self.stop_flag:
                        try:
                            _proc.terminate()
                            _proc.wait(timeout=3)
                        except Exception:
                            try: _proc.kill()
                            except Exception: pass
                        try:
                            if os.path.exists(tmp_path): os.remove(tmp_path)
                        except Exception: pass
                        return
                    try:
                        _proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass
                _stdout, _stderr = _proc.communicate()
                # 构造兼容 result 对象
                class _ProcResult:
                    def __init__(self, rc, err):
                        self.returncode = rc
                        self.stderr = err
                result = _ProcResult(
                    _proc.returncode,
                    _stderr.decode('utf-8', errors='ignore') if isinstance(_stderr, bytes) else (_stderr or "")
                )
                _elapsed = time.time() - _t0
            except subprocess.TimeoutExpired:
                self.log(f"⚠️ 变体处理超时（{os.path.basename(out_path)}）")
                _on_failure(tmp_path)
                return
            except Exception as e:
                self.log(f"⚠️ 变体处理执行失败：{e}")
                _on_failure(tmp_path)
                return
            
            # 成功判定
            if result.returncode == 0 and os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                # 原子替换
                try:
                    os.replace(tmp_path, out_path)
                    # 简洁日志：只写关键点
                    _applied = []
                    if getattr(task, 'variant_eq_enabled', False): _applied.append("色彩")
                    if getattr(task, 'variant_hue_enabled', False): _applied.append("色调")
                    if getattr(task, 'variant_flip_enabled', False) and p.flip_enabled:
                        _applied.append(f"翻转{p.flip_mode}")
                    if getattr(task, 'variant_noise_enabled', False): _applied.append("颗粒")
                    if getattr(task, 'variant_preset_enabled', False) and p.preset_name and p.preset_name != "无":
                        _applied.append(f"预设{p.preset_name}")
                    if getattr(task, 'variant_kenburns_enabled', False): _applied.append("KenBurns")
                    if getattr(task, 'variant_trim_enabled', False): _applied.append("裁切")
                    if getattr(task, 'variant_randcrop_enabled', False): _applied.append("随机裁")
                    if getattr(task, 'variant_volume_enabled', False): _applied.append("音量")
                    if getattr(task, 'variant_pitch_enabled', False): _applied.append("音高")
                    _codec_tag = "[GPU]" if output_codec == "h264_nvenc" else "[CPU]"
                    self.log(f"🎨 变体已应用{_codec_tag} ({_elapsed:.1f}s, {_br}): "
                             f"{os.path.basename(out_path)} ← {'+'.join(_applied) if _applied else '(无滤镜采样)'}")
                except Exception as e:
                    self.log(f"⚠️ 变体替换失败：{e}")
                    _on_failure(tmp_path)
            else:
                # ffmpeg 失败
                _err = (result.stderr or "").strip()
                _err_last = "\n".join(_err.splitlines()[-3:]) if _err else "无错误输出"
                self.log(f"⚠️ 变体 ffmpeg 失败 (返回 {result.returncode})：{os.path.basename(out_path)}\n   {_err_last}")
                _on_failure(tmp_path)
        except Exception as e:
            # 最外层防御：任何异常都不要影响主合成流程
            import traceback
            self.log(f"⚠️ 变体处理异常：{e}")
            try:
                traceback.print_exc()
            except Exception: pass

    # ═══════════════════════════════════════════════════════════════
    # 🎨 变体配置 导出 / 导入（JSON）
    # ═══════════════════════════════════════════════════════════════
    def _variant_export_json(self, state_dict, preset_list, enabled, default_name="variant_config"):
        """把变体配置导出成 .variant.json 文件
        
        state_dict: _variant_saved_state 格式（skey→value，无 variant_ 前缀）
        preset_list: 色彩预设列表
        enabled: 总开关 bool
        """
        import json
        path, _ = QFileDialog.getSaveFileName(
            self, "导出变体配置",
            os.path.join(os.path.expanduser("~"), f"{default_name}.variant.json"),
            "Variant Config (*.variant.json);;JSON (*.json);;All (*)"
        )
        if not path:
            return False
        data = {
            "version": 1,
            "type": "variant_config",
            "enabled": bool(enabled),
            "state": dict(state_dict) if state_dict else {},
            "preset_list": list(preset_list) if preset_list else [],
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.log(f"📤 变体配置已导出：{os.path.basename(path)}")
            try:
                QMessageBox.information(self, "导出成功", f"变体配置已保存到：\n{path}")
            except Exception: pass
            return True
        except Exception as e:
            try:
                QMessageBox.warning(self, "导出失败", f"写入失败：{e}")
            except Exception: pass
            return False

    def _variant_import_json(self):
        """从 .variant.json 读取配置，返回 (enabled, state_dict, preset_list) 或 None"""
        import json
        path, _ = QFileDialog.getOpenFileName(
            self, "导入变体配置",
            os.path.expanduser("~"),
            "Variant Config (*.variant.json);;JSON (*.json);;All (*)"
        )
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("type") != "variant_config":
                try:
                    QMessageBox.warning(self, "导入失败", "文件格式无效（不是变体配置文件）")
                except Exception: pass
                return None
            enabled = bool(data.get("enabled", False))
            state = data.get("state", {}) or {}
            preset_list = data.get("preset_list", []) or []
            if not isinstance(state, dict): state = {}
            if not isinstance(preset_list, list): preset_list = []
            self.log(f"📥 已读取变体配置：{os.path.basename(path)}")
            return (enabled, state, preset_list)
        except Exception as e:
            try:
                QMessageBox.warning(self, "导入失败", f"读取失败：{e}")
            except Exception: pass
            return None

    def _preview_variant_params(self):
        """★ 变体预览：用当前弹窗参数对第一个启用片段的首个视频渲染并用主界面播放器播放
        - 时长：从缓存管理的"预览时间"读取（与主界面预览一致）
        - 播放器：复用 _play_video_in_app（进度条、空格暂停、循环）
        - 后台线程执行 ffmpeg，完成后通过 _preview_ready_signal 触发主线程播放
        """
        # 1. 找样本视频
        src_file = None
        try:
            for i in range(6):
                if self.vid_vars[i].get():
                    path = self.vid_entries[i].get().strip()
                    if not path or not os.path.isdir(path): continue
                    files = ComboGen.get_files(path, ('.mp4','.mov','.avi','.mkv'))
                    if files:
                        src_file = files[0]
                        break
        except Exception:
            pass
        if not src_file:
            QMessageBox.warning(self, "预览", "请先在主界面勾选并设置至少一个片段，且片段文件夹内有视频文件")
            return

        # 2. 采样当前弹窗 widgets 实时值
        try:
            current_state = self._variant_widgets_to_state(
                self.variant_widgets, self._variant_preset_list)
        except Exception as e:
            QMessageBox.warning(self, "预览", f"读取参数失败：{e}")
            return

        # 检查至少一个滤镜启用
        _any = any([
            current_state.get(k, False) for k in (
                'eq_enabled','hue_enabled','flip_enabled','noise_enabled',
                'preset_enabled','kenburns_enabled','trim_enabled','randcrop_enabled',
                'volume_enabled','pitch_enabled',
            )
        ])
        if not _any:
            QMessageBox.information(self, "预览", "未勾选任何变体滤镜，无法预览。请先勾选要应用的效果。")
            return

        # 3. 导入工具
        try:
            from video_variant_tools import ParamSampler, build_ffmpeg_cmd, _probe_video
        except Exception as e:
            QMessageBox.warning(self, "预览", f"变体工具加载失败：{e}")
            return

        # 4. 探测源视频 + 采样
        try:
            ffmpeg_path = self.nvidia.ffmpeg_path if hasattr(self, 'nvidia') else 'ffmpeg'
            probe = _probe_video(ffmpeg_path, src_file)
        except Exception as e:
            QMessageBox.warning(self, "预览", f"探测源视频失败：\n{src_file}\n{e}")
            return

        # ★ 预览时长：与主界面预览按钮一致（从缓存管理读取，默认 20 秒）
        try:
            preview_sec = int(self.preview_duration_spin.value()) \
                if hasattr(self, 'preview_duration_spin') else 20
        except Exception:
            preview_sec = 20
        preview_sec = max(3, min(120, preview_sec))

        # ★ bug 修复：把 probe["duration"] 裁剪到 preview_sec，这样 build_ffmpeg_cmd 里的
        #   zoompan 的 d=total_frames 计算基于预览时长而不是整个源视频时长
        try:
            _orig_dur = float(probe.get("duration", 0.0) or 0.0)
        except Exception:
            _orig_dur = 0.0
        if _orig_dur > preview_sec or _orig_dur <= 0:
            probe = dict(probe)   # 不污染探测缓存
            probe["duration"] = float(preview_sec)

        p = ParamSampler(current_state).sample()
        # ★ Ken Burns + 随机裁剪 互斥提示（采样器已自动跳过 randcrop）
        if getattr(p, '_skipped_randcrop_by_kenburns', False):
            self.log(f"⚠️ 预览：Ken Burns 启用，自动跳过随机裁剪（防止放大重叠）")

        # 5. 生成临时输出
        import tempfile, time as _time
        _tmp_dir = tempfile.gettempdir()
        _ts = int(_time.time() * 1000)
        tmp_out = os.path.join(_tmp_dir, f"variant_preview_{_ts}.mp4")

        # 6. 构建命令（预览固定 libx264 ultrafast 求快，码率 3000k）
        try:
            cmd = build_ffmpeg_cmd(
                ffmpeg_path, src_file, tmp_out, p, probe,
                output_codec="libx264", bitrate="3000k", preset_x264="ultrafast"
            )
        except Exception as e:
            QMessageBox.warning(self, "预览", f"命令构建失败：{e}")
            return

        # ★ 时长截断：用输出端 -t（紧贴输出路径之前），比输入端 -t 更可靠
        #   如果命令已有 -t（trim_enabled 注入的），保留最小值
        try:
            # 定位输出路径的位置（cmd 最后一项是输出路径；-movflags 在输出前）
            # 最简单做法：在输出路径前面插入 -t <preview_sec>
            _out_idx = len(cmd) - 1   # 最后一项是输出路径
            # 检查是否已经有 -t（在输入后的 trim 注入）
            _existing_t = None
            for _i in range(len(cmd) - 1):
                if cmd[_i] == "-t" and _i + 1 < len(cmd):
                    try:
                        _existing_t = float(cmd[_i + 1])
                    except Exception: pass
            _effective_t = preview_sec
            if _existing_t is not None:
                _effective_t = min(_effective_t, _existing_t)
            # 在输出端强制插入（即使已有 trim 也叠加一个输出端的 -t）
            cmd.insert(_out_idx, "-t")
            cmd.insert(_out_idx + 1, f"{_effective_t:.3f}")
        except Exception:
            pass

        self.log(f"👁 正在渲染 {preview_sec} 秒变体预览…")
        # 诊断: 仅输出到控制台（cmd窗口），不写入UI日志框
        try:
            if "-vf" in cmd:
                _i = cmd.index("-vf")
                print(f"[variant-preview] -vf: {cmd[_i+1][:800]}")
            elif "-filter_complex" in cmd:
                _i = cmd.index("-filter_complex")
                print(f"[variant-preview] -filter_complex: {cmd[_i+1][:800]}")
        except Exception: pass

        # 7. 后台线程执行，完成后通过 _preview_ready_signal 触发播放器
        def _run():
            try:
                _t0 = _time.time()
                _si = None
                if os.name == 'nt':
                    _si = subprocess.STARTUPINFO()
                    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                result = subprocess.run(
                    cmd, capture_output=True, text=True,
                    timeout=max(120, preview_sec * 6), encoding='utf-8', errors='ignore',
                    startupinfo=_si
                )
                _elapsed = _time.time() - _t0
                if result.returncode == 0 and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                    self.log(f"👁 变体预览生成完成 ({_elapsed:.1f}s)")
                    # 通过信号跨线程调用播放器（复用主界面 _play_video_in_app，支持进度条、空格、循环）
                    self._preview_ready_signal.emit(tmp_out, True)
                else:
                    _err_tail = "\n".join((result.stderr or "").strip().splitlines()[-5:]) or "无错误输出"
                    self.log(f"❌ 变体预览失败 (返回 {result.returncode})：\n{_err_tail}")
                    try:
                        if os.path.exists(tmp_out): os.remove(tmp_out)
                    except Exception: pass
            except subprocess.TimeoutExpired:
                self.log(f"❌ 变体预览超时（{max(120, preview_sec*6)}秒未完成）")
                try:
                    if os.path.exists(tmp_out): os.remove(tmp_out)
                except Exception: pass
            except Exception as e:
                self.log(f"❌ 变体预览异常：{e}")
                try:
                    if os.path.exists(tmp_out): os.remove(tmp_out)
                except Exception: pass

        threading.Thread(target=_run, daemon=True).start()

    def _pick_variant_presets(self):
        """弹出对话框多选色彩预设"""
        try:
            from video_variant_tools import COLOR_PRESETS
        except Exception as e:
            QMessageBox.warning(self, "提示", f"变体工具未加载：{e}")
            return
        presets = [k for k in COLOR_PRESETS.keys() if k != "无"]
        dlg = QDialog(self)
        dlg.setWindowTitle("选择色彩预设（多选）")
        dlg.setMinimumWidth(320)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("勾选参与变体的预设（每次变体随机选一个应用）："))
        cbs = {}
        current = set(getattr(self, "_variant_preset_list", []))
        for name in presets:
            cb = QCheckBox(name)
            cb.setChecked(name in current)
            lay.addWidget(cb)
            cbs[name] = cb
        btn_row = QHBoxLayout()
        ok = QPushButton("确定")
        cancel = QPushButton("取消")
        btn_row.addStretch(); btn_row.addWidget(ok); btn_row.addWidget(cancel)
        lay.addLayout(btn_row)
        def _ok():
            self._variant_preset_list = [n for n, c in cbs.items() if c.isChecked()]
            _lbl = self.variant_widgets.get("preset_lbl")
            if _lbl is not None:
                if self._variant_preset_list:
                    txt = "、".join(self._variant_preset_list[:3])
                    if len(self._variant_preset_list) > 3:
                        txt += f"…({len(self._variant_preset_list)}项)"
                    _lbl.setText(f"✓ {txt}")
                    _lbl.setStyleSheet("color: #4caf50; font-size: 10px;")
                else:
                    _lbl.setText("（未选）")
                    _lbl.setStyleSheet("color: gray; font-size: 10px;")
            dlg.accept()
        ok.clicked.connect(_ok)
        cancel.clicked.connect(dlg.reject)
        try: self._apply_dialog_theme(dlg)
        except Exception: pass
        dlg.exec()

    # ====== 效果预览 (Feature 4b) ======
    def _generate_effect_preview(self):
        """生成预览视频(含模糊/旋转/边框/网格/背景素材完整效果链)"""
        src_file = None
        for i in range(6):
            if self.vid_vars[i].get() and self.vid_entries[i].get().strip():
                path = self.vid_entries[i].get().strip()
                files = ComboGen.get_files(path, ('.mp4','.mov','.avi','.mkv'))
                if files: src_file = files[0]; break
        if not src_file:
            messagebox.showwarning("提示", "请先设置并启用至少一个视频片段"); return
        
        preview_sec = str(self.preview_duration_spin.value()) if hasattr(self, 'preview_duration_spin') else "20"
        self.log(f"👁 正在生成效果预览({preview_sec}秒)...")
        PW, PH = 540, 960
        do_blur = bool(self.blur_en.get())
        blur_s = int(self.blur_str.get() or 20)
        do_zoom = bool(self.zm_en.get()) and float(self.zm_sc.get() or 100) != 100
        zoom_sf = float(self.zm_sc.get() or 100) / 100.0
        do_rot = bool(self.rot_en.get()) and float(self.rot_ang.get() or 0) != 0
        rot_rad = float(self.rot_ang.get() or 0) * 3.14159265 / 180.0
        has_bg_mat = bool(self.bg_mat_en.get()) and bool(self.bg_mat_e.get().strip())
        bg_mat_file = None
        if has_bg_mat:
            bg_path = self.bg_mat_e.get().strip()
            bg_files = ComboGen.get_files(bg_path, ('.png','.jpg','.jpeg','.gif','.bmp','.mp4','.mov'))
            if bg_files: bg_mat_file = bg_files[0]
            else: has_bg_mat = False
        pad_color = "0x00000000" if has_bg_mat else "black"
        pad_fmt = "format=rgba," if has_bg_mat else ""
        
        inputs_cmd = ["-i", src_file]
        vid_idx = 0; bg_idx = -1
        if has_bg_mat:
            inputs_cmd.extend(["-i", bg_mat_file]); bg_idx = 1
        
        filters = []
        if do_blur:
            filters.append(f"[{vid_idx}:v]split=2[blur_src][fit_src]")
            filters.append(f"[blur_src]scale={PW}:{PH}:force_original_aspect_ratio=increase,crop={PW}:{PH},gblur=sigma={blur_s}[blurred_bg]")
            fg = f"[fit_src]scale={PW}:{PH}:force_original_aspect_ratio=decrease"
            if do_zoom:
                fg += f",scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos"
            if do_rot: fg += f",format=rgba,rotate={rot_rad}:fillcolor=0x00000000"
            fg += "[fit_fg]"
            filters.append(fg)
            filters.append(f"[blurred_bg][fit_fg]overlay=(W-w)/2:(H-h)/2:format=auto[base]")
            current = "[base]"
        else:
            chain = f"[{vid_idx}:v]{pad_fmt}scale={PW}:{PH}:force_original_aspect_ratio=decrease,pad={PW}:{PH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
            if do_zoom:
                # ★ 同步 _core_engine.py #8 修复：放大用 crop 裁剪，缩小用 pad 填充
                chain += f",scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos"
                if zoom_sf > 1.0:
                    chain += f",crop={PW}:{PH}:(iw-{PW})/2:(ih-{PH})/2"
                else:
                    chain += f",pad={PW}:{PH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
            if do_rot:
                fill = "0x00000000" if has_bg_mat else "black"
                if has_bg_mat: chain += ",format=rgba"
                chain += f",rotate={rot_rad}:ow={PW}:oh={PH}:fillcolor={fill}"
            chain += "[base]"
            filters.append(chain)
            current = "[base]"
        if has_bg_mat and bg_idx >= 0:
            filters.append(f"[{bg_idx}:v]scale={PW}:{PH}:force_original_aspect_ratio=increase,crop={PW}:{PH}[bgmat]")
            filters.append(f"[bgmat]{current}overlay=(W-w)/2:(H-h)/2:format=auto[with_bg]")
            current = "[with_bg]"
        top_parts = []
        # ★ 网格先画（底层）
        if self.gr_en.get():
            ga = format(int(float(self.gr_a.get() or 0.5)*255),'02X')
            gc = self.gr_color.replace('#','0x') + ga
            top_parts.append(f"drawgrid=w={int(self.gr_w.get() or 100)}:h={int(self.gr_h.get() or 100)}:thickness={int(self.gr_th.get() or 2)}:color={gc}")
        # ★ 边框后画（最上层）
        if self.bd_en.get():
            bw = int(self.bd_w.get() or 20); ah = format(int(float(self.bd_a.get() or 1)*255),'02X')
            col = self.bd_color.replace('#','0x') + ah; sty = self.bd_s.get()
            if sty in ["四周","上下"]:
                top_parts.append(f"drawbox=x=0:y=0:w=iw:h={bw}:color={col}:t=fill")
                top_parts.append(f"drawbox=x=0:y=ih-{bw}:w=iw:h={bw}:color={col}:t=fill")
            if sty in ["四周","左右"]:
                top_parts.append(f"drawbox=x=0:y=0:w={bw}:h=ih:color={col}:t=fill")
                top_parts.append(f"drawbox=x=iw-{bw}:y=0:w={bw}:h=ih:color={col}:t=fill")
        if top_parts:
            filters.append(f"{current}{','.join(top_parts)}[final]")
            current = "[final]"
        
        out_path = os.path.join(tempfile.gettempdir(), "preview_effect.mp4")
        cmd = [self.nvidia.ffmpeg_path, "-y"] + inputs_cmd + ["-t", preview_sec,
               "-filter_complex", ";".join(filters), "-map", current, "-an",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", out_path]
        
        def run_preview():
            try:
                si = None
                if os.name == 'nt':
                    si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, startupinfo=si)
                if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                    self._preview_ready_signal.emit(out_path, True)
                    self.log("👁 预览视频已生成")
                else:
                    self.log("❌ 预览生成失败")
                    if result.stderr:
                        for el in [l for l in result.stderr.splitlines() if 'Error' in l or 'Invalid' in l][-3:]:
                            self.log(f"  {el}")
            except Exception as e:
                self.log(f"❌ 预览生成出错: {e}")
        threading.Thread(target=run_preview, daemon=True).start()

    # ====== 线程核心占用实时指示 ======
    def _update_core_usage_label(self, *_args):
        """线程数或GPU模式变化时，实时更新核心占用标签
        ★ Bug 2 修复：使用与 _core_engine.py FFmpegCommandBuilder 完全一致的动态公式
        """
        try:
            import os as _os
            _cpu_n = _os.cpu_count() or 8
            _ui_threads = max(1, int(str(self.th_var.get()).strip() or "1"))
            _gpu_mode = self.gpu_mode_var.get() if hasattr(self, 'gpu_mode_var') else "GPU+CPU"
            _rage = (_gpu_mode == "GPU 狂暴")
            
            # ★ 与 _core_engine.py:1637-1658 完全一致的动态公式
            #   GPU+CPU: 不限制线程，让 FFmpeg 自行管理
            #   GPU 加速: 不限制线程（旧版逻辑）
            #   GPU 狂暴: 不限制线程
            if _gpu_mode in ("GPU 加速", "GPU 狂暴"):
                # GPU 加速 / 狂暴不添加 -threads，FFmpeg 自行管理全部核心
                _per_task = _cpu_n // max(1, _ui_threads)
                _per_task = max(2, min(_per_task, _cpu_n))
            else:
                # GPU+CPU 模式：保守分配，ratio = 0.5
                _ratio = 0.5
                _raw = (_cpu_n * _ratio) / _ui_threads
                _per_task = max(2, int(_raw + 0.5))
                _max_per = max(2, (_cpu_n - 2) // _ui_threads)
                _per_task = min(_per_task, _max_per)
                _per_task = max(2, _per_task)
            
            # 总占用 = 每任务核数 × 并发数，上限 CPU 总核数
            _total_used = min(_per_task * _ui_threads, _cpu_n)
            _remain = max(0, _cpu_n - _total_used)
            _pct = _total_used / _cpu_n if _cpu_n > 0 else 0
            # 颜色：绿(<50%) 黄(50~80%) 红(>80%)
            if _pct < 0.5:
                _color = "#28a745"
            elif _pct < 0.8:
                _color = "#e0a800"
            else:
                _color = "#dc3545"
            self._core_usage_lbl.setText(f"≈{_total_used}/{_cpu_n}核")
            self._core_usage_lbl.setStyleSheet(f"color: {_color}; font-size: 11px;")
            self._core_usage_lbl.setToolTip(
                f"GPU模式: {_gpu_mode}\n"
                f"并发任务: {_ui_threads} | 每任务线程: {_per_task}\n"
                f"预计占用: {_total_used}/{_cpu_n} 核 (剩余 {_remain} 核)"
            )
        except Exception:
            self._core_usage_lbl.setText("≈?/?核")

    # ====== 智能码率 (Feature 6) ======
    def _on_smart_bitrate_toggle(self, state):
        """智能码率复选框切换"""
        enabled = bool(state)
        self.br_min_widget.setEnabled(not enabled)
        self.br_max_widget.setEnabled(not enabled)
        if enabled:
            self._calc_smart_bitrate()
    
    def _calc_smart_bitrate(self):
        """扫描启用片段的码率，自动设定范围"""
        max_br = 0
        for i in range(6):
            if self.vid_vars[i].get() and self.vid_entries[i].get().strip():
                files = ComboGen.get_files(self.vid_entries[i].get().strip(), ('.mp4','.mov','.avi','.mkv'))
                for f in files[:3]:  # 每个文件夹采样前3个
                    try:
                        info = self.get_video_info(f)
                        br = int(info.get('bitrate', 0)) // 1000
                        if br > max_br: max_br = br
                    except Exception: pass
        if max_br > 0:
            low = max(1000, int(max_br * 0.7))
            high = max_br
            self.br_min.set(str(low)); self.br_max.set(str(high))
            self.log(f"🎯 智能码率: 检测到最高 {max_br}k, 设定范围 {low}k-{high}k")
        else:
            self.log("⚠️ 智能码率: 未检测到有效码率，保持当前设置")

    # ====== 合成历史 (Feature 8) ======
    def _save_history_record(self, total, success, failed, duration_sec):
        """保存一条合成历史记录"""
        try:
            history_path = get_app_data_path("history.json")
            records = []
            if os.path.exists(history_path):
                with open(history_path, 'r', encoding='utf-8') as f:
                    records = json.load(f)
            records.append({
                "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "total": total, "success": success, "failed": failed,
                "duration": round(duration_sec, 1),
                "summary": f"{success}成功/{failed}失败 耗时{int(duration_sec)}秒"
            })
            # 按天保留（从高级设置读取，默认30天）
            _days = int(self.cfg.config.get("adv_history_retain_days", 30))
            cutoff = (datetime.datetime.now() - datetime.timedelta(days=_days)).strftime("%Y-%m-%d")
            records = [r for r in records if r.get("time","") >= cutoff]
            with open(history_path, 'w', encoding='utf-8') as f:
                json.dump(records, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"⚠️ 保存历史记录失败: {e}")
    
    def _record_history(self, summary_text, detail=None):
        """★ #16/#17 记录一条合成历史（含队列级详情）"""
        try:
            history_path = get_app_data_path("history.json")
            records = []
            if os.path.exists(history_path):
                with open(history_path, 'r', encoding='utf-8') as f:
                    records = json.load(f)
            record = {
                "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "summary": summary_text,
            }
            if detail:
                record["detail"] = detail  # list of {queue_name, count, total_sec, avg_sec, params, failed}
            records.append(record)
            _days = int(self.cfg.config.get("adv_history_retain_days", 30))
            cutoff = (datetime.datetime.now() - datetime.timedelta(days=_days)).strftime("%Y-%m-%d")
            records = [r for r in records if r.get("time","") >= cutoff]
            with open(history_path, 'w', encoding='utf-8') as f:
                json.dump(records, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"⚠️ 保存历史失败: {e}")

    def _show_history(self):
        """★ #16/#17 显示合成历史：列表 + 点击查看队列级详情弹窗"""
        try:
            history_path = get_app_data_path("history.json")
            if not os.path.exists(history_path):
                messagebox.showinfo("历史记录", "暂无合成历史"); return
            with open(history_path, 'r', encoding='utf-8') as f:
                records = json.load(f)
            if not records:
                messagebox.showinfo("历史记录", "暂无合成历史"); return
            
            # 主对话框：列表显示总耗时
            dlg = QDialog(self)
            _hist_days = int(self.cfg.config.get("adv_history_retain_days", 30))
            dlg.setWindowTitle(f"合成历史 (最近{_hist_days}天)")
            dlg.resize(620, 450)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(10, 10, 10, 10)
            
            tip = QLabel("💡 双击任意一条可查看队列级详细耗时")
            tip.setStyleSheet("color: #888; font-size: 11px;")
            lay.addWidget(tip)
            
            from PySide6.QtWidgets import QListWidget, QListWidgetItem
            list_w = QListWidget()
            list_w.setAlternatingRowColors(True)
            
            # 倒序显示所有保留记录（已在写入时按天截断）
            recent = list(records)
            recent.reverse()
            for r in recent:
                item = QListWidgetItem(f"[{r['time']}]  {r['summary']}")
                item.setData(Qt.UserRole, r)  # 存储完整记录供详情弹窗使用
                list_w.addItem(item)
            
            def _on_double_click(item):
                """双击弹出队列级详情"""
                rec = item.data(Qt.UserRole)
                detail = rec.get("detail") if rec else None
                if not detail:
                    messagebox.showinfo("详情", "此条记录无队列级详情数据\n（旧版本记录或合成未完成）")
                    return
                
                # 详情弹窗
                d2 = QDialog(dlg)
                d2.setWindowTitle(f"详情 - {rec.get('time', '')}")
                d2.resize(550, 380)
                lay2 = QVBoxLayout(d2)
                lay2.setContentsMargins(10, 10, 10, 10)
                
                # 总览
                lay2.addWidget(QLabel(f"📊 {rec.get('summary', '')}"))
                lay2.addWidget(QLabel(""))
                
                # 队列明细表
                txt = QTextEdit()
                txt.setReadOnly(True)
                lines = []
                for i, q in enumerate(detail, 1):
                    _name = q.get("queue_name", "未命名")
                    _cnt = q.get("count", 0)
                    _total = q.get("total_sec", 0)
                    _avg = q.get("avg_sec", 0)
                    _params = q.get("params", "基础合成")
                    _fail = q.get("failed", 0)
                    
                    def _fmt_sec(s):
                        s = int(s)
                        # #6 增加小时显示
                        if s >= 3600: return f"{s//3600}小时{(s%3600)//60}分{s%60}秒"
                        if s >= 60: return f"{s//60}分{s%60}秒"
                        return f"{s}秒"
                    
                    lines.append(f"━━━ 队列 {i}: {_name} ━━━")
                    lines.append(f"  视频条数: {_cnt} 条")
                    lines.append(f"  总耗时: {_fmt_sec(_total)}")
                    lines.append(f"  平均每条: {_avg:.1f} 秒")
                    lines.append(f"  参数组合: {_params}")
                    if _fail > 0:
                        lines.append(f"  ⚠️ 失败: {_fail} 条")
                    lines.append("")
                
                txt.setText("\n".join(lines))
                lay2.addWidget(txt)
                
                btn2 = QPushButton("关闭")
                btn2.clicked.connect(d2.accept)
                lay2.addWidget(btn2)
                d2.exec()
            
            list_w.itemDoubleClicked.connect(_on_double_click)
            lay.addWidget(list_w)
            
            btn = QPushButton("关闭")
            btn.clicked.connect(dlg.accept)
            lay.addWidget(btn)
            dlg.exec()
        except Exception as e:
            messagebox.showerror("错误", f"读取历史失败: {e}")

    # ====== 素材预览 (Feature 7) ======
    def _show_asset_preview(self, entry_widget):
        """弹出素材文件夹的缩略图预览 — ★ 文件列表缓存 + 异步缩略图 + 可配置上限"""
        path = entry_widget.text().strip() if hasattr(entry_widget, 'text') else ""
        if not path or not os.path.isdir(path):
            messagebox.showwarning("提示", "请先设置有效的文件夹路径"); return
        
        import time as _time
        from PySide6.QtGui import QPixmap, QCursor
        
        exts = ('.mp4','.mov','.avi','.mkv','.png','.jpg','.jpeg','.gif','.bmp')
        
        # ★ 文件列表缓存
        cache_ttl = int(self.cfg.config.get("adv_preview_cache_ttl", 300))
        if not hasattr(self, '_file_list_cache'):
            self._file_list_cache = {}
        cached = self._file_list_cache.get(path)
        now = _time.time()
        files = None
        if cached and cache_ttl > 0 and (now - cached["time"]) < cache_ttl:
            try:
                if os.stat(path).st_mtime == cached["mtime"]:
                    files = cached["files"]
            except Exception:
                pass
        if files is None:
            files = sorted([os.path.join(path, f) for f in os.listdir(path) if f.lower().endswith(exts)])
            try: mtime = os.stat(path).st_mtime
            except Exception: mtime = 0
            self._file_list_cache[path] = {"files": files, "time": now, "mtime": mtime}
        
        if not files:
            messagebox.showinfo("提示", "文件夹中没有找到支持的素材文件"); return
        
        # ★ 从高级设置读取最大显示数
        max_display = int(self.cfg.config.get("adv_preview_max_display", 200))
        display_files = files[:max_display]
        
        dlg = QDialog(self); dlg.setWindowTitle(f"素材预览 ({len(files)}个文件)")
        dlg.resize(700, 500)
        main_lay = QVBoxLayout(dlg); main_lay.setContentsMargins(8, 8, 8, 8)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        grid_widget = QWidget()
        grid_layout = QGridLayout(grid_widget)
        grid_layout.setSpacing(6); grid_layout.setContentsMargins(6, 6, 6, 6)
        
        full_pixmaps = {}
        cols = 4
        thumb_labels = []
        
        for idx, fpath in enumerate(display_files):
            item_widget = QWidget()
            item_lay = QVBoxLayout(item_widget)
            item_lay.setContentsMargins(2, 2, 2, 2); item_lay.setSpacing(2)
            
            lbl = QLabel(); lbl.setFixedSize(150, 150)
            lbl.setStyleSheet("background-color: #1a1a1a; border: 1px solid #444; border-radius: 4px;")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setCursor(QCursor(Qt.PointingHandCursor))
            
            if fpath.lower().endswith(('.png','.jpg','.jpeg','.gif','.bmp')):
                pix = QPixmap(fpath)
                if not pix.isNull():
                    full_pixmaps[idx] = pix
                    lbl.setPixmap(pix.scaled(148, 148, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                else:
                    lbl.setText("🖼️"); lbl.setStyleSheet(lbl.styleSheet() + "font-size: 36px;")
            else:
                lbl.setText("⏳"); lbl.setStyleSheet(lbl.styleSheet() + "font-size: 28px; color: #666;")
                thumb_labels.append((idx, fpath, lbl))
            
            def make_click_handler(pixmap_idx, dialog_ref):
                def handler(event):
                    if pixmap_idx in full_pixmaps:
                        self._show_zoomed_image(dialog_ref, full_pixmaps[pixmap_idx])
                return handler
            lbl.mousePressEvent = make_click_handler(idx, dlg)
            
            name_lbl = QLabel(os.path.basename(fpath))
            name_lbl.setFixedWidth(150); name_lbl.setAlignment(Qt.AlignCenter)
            name_lbl.setStyleSheet("font-size: 10px; color: #aaa;")
            name_lbl.setWordWrap(True); name_lbl.setMaximumHeight(30)
            
            item_lay.addWidget(lbl); item_lay.addWidget(name_lbl)
            grid_layout.addWidget(item_widget, idx // cols, idx % cols)
        
        if display_files:
            grid_layout.setRowStretch((len(display_files) - 1) // cols + 1, 1)
        
        scroll.setWidget(grid_widget)
        main_lay.addWidget(scroll, 1)
        
        if len(files) > max_display:
            warn_lbl = QLabel(f"⚠️ 仅显示前 {max_display} 个文件（共 {len(files)} 个，可在高级设置调整上限）")
            warn_lbl.setStyleSheet("font-size: 11px; color: #ff9800; padding: 2px;")
            warn_lbl.setAlignment(Qt.AlignCenter)
            main_lay.addWidget(warn_lbl)
        
        _has_video = len(thumb_labels) > 0
        tip_lbl = QLabel("💡 点击缩略图可放大查看" + (" | 视频缩略图后台加载中..." if _has_video else ""))
        tip_lbl.setStyleSheet("font-size: 10px; color: #888; padding: 2px;")
        tip_lbl.setAlignment(Qt.AlignCenter)
        main_lay.addWidget(tip_lbl)
        
        close_btn = QPushButton("关闭"); close_btn.clicked.connect(dlg.accept); main_lay.addWidget(close_btn)
        
        # ★ 后台线程异步生成视频缩略图
        if thumb_labels:
            _stop_flag = [False]
            dlg.finished.connect(lambda: _stop_flag.__setitem__(0, True))
            
            class _ThumbWorker(QObject):
                thumb_ready = Signal(int, object)
                all_done = Signal()
                def __init__(self, labels, ffmpeg_path, stop_flag):
                    super().__init__()
                    self._labels = labels; self._ffmpeg = ffmpeg_path; self._stop = stop_flag
                def run(self):
                    for idx, fpath, _ in self._labels:
                        if self._stop[0]: return
                        thumb_path = os.path.join(tempfile.gettempdir(), f"_vmp_thumb_{idx}.jpg")
                        try:
                            si = None
                            if os.name == 'nt':
                                si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                            subprocess.run([self._ffmpeg, "-y", "-i", fpath, "-vframes", "1",
                                "-vf", "scale=300:-1", "-q:v", "5", thumb_path],
                                capture_output=True, timeout=3, startupinfo=si)
                            if os.path.exists(thumb_path):
                                pix = QPixmap(thumb_path)
                                self.thumb_ready.emit(idx, pix if not pix.isNull() else None)
                                try: os.remove(thumb_path)
                                except Exception: pass
                            else:
                                self.thumb_ready.emit(idx, None)
                        except Exception:
                            self.thumb_ready.emit(idx, None)
                    self.all_done.emit()
            
            def _on_thumb(idx, pix):
                if _stop_flag[0]: return
                for _i, _f, _l in thumb_labels:
                    if _i == idx:
                        try:
                            if pix and not pix.isNull():
                                full_pixmaps[idx] = pix
                                _l.setPixmap(pix.scaled(148, 148, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                                _l.setStyleSheet("background-color: #1a1a1a; border: 1px solid #444; border-radius: 4px;")
                            else:
                                _l.setText("🎬")
                                _l.setStyleSheet("background-color: #1a1a1a; border: 1px solid #444; border-radius: 4px; font-size: 36px;")
                        except RuntimeError: pass
                        break
            
            ffmpeg = self.nvidia.ffmpeg_path if hasattr(self, 'nvidia') else 'ffmpeg'
            worker = _ThumbWorker(thumb_labels, ffmpeg, _stop_flag)
            worker.thumb_ready.connect(_on_thumb)
            worker.all_done.connect(lambda: (tip_lbl.setText("💡 点击缩略图可放大查看") if not _stop_flag[0] else None))
            threading.Thread(target=worker.run, daemon=True).start()
        
        dlg.exec()
    
    def _show_zoomed_image(self, parent_dialog, pixmap):
        """在对话框上显示放大的图片遮罩层，点击任意位置关闭"""
        overlay = QWidget(parent_dialog)
        overlay.setGeometry(parent_dialog.rect())
        overlay.setStyleSheet("background-color: rgba(0, 0, 0, 200);")
        overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        
        max_w = int(parent_dialog.width() * 0.85)
        max_h = int(parent_dialog.height() * 0.85)
        scaled = pixmap.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        
        img_lbl = QLabel(overlay)
        img_lbl.setPixmap(scaled)
        img_lbl.setAlignment(Qt.AlignCenter)
        img_lbl.setFixedSize(scaled.width(), scaled.height())
        img_lbl.move(
            (parent_dialog.width() - scaled.width()) // 2,
            (parent_dialog.height() - scaled.height()) // 2
        )
        
        def close_overlay(event):
            overlay.close()
            overlay.deleteLater()
        overlay.mousePressEvent = close_overlay
        
        overlay.show()
        overlay.raise_()

    def save_settings(self):
        """保存所有界面设置到 settings.json"""
        cfg = self.cfg.config
        
        # --- 1. 基础输出配置 ---
        cfg["output_dir"] = self.out_e.get().strip()
        cfg["output_name"] = self.nm_var.get()
        cfg["output_count"] = self.cnt_var.get()
        cfg["resolution"] = self.res_var.get()
        cfg["bitrate_min"] = self.br_min.get()
        cfg["bitrate_max"] = self.br_max.get()
        cfg["thread_count"] = self.th_var.get()
        cfg["combine_mode"] = self.cm_var.get() # 保存合成模式
        cfg["name_separator"] = self.separator_var.get() if hasattr(self, 'separator_var') else "_"

        # --- 2. 视频处理参数 (原有逻辑保留) ---
        cfg["speed_en"] = self.sp_en.get()
        cfg["sp_min"] = self.sp_min.get()
        cfg["sp_max"] = self.sp_max.get()
        cfg["sp_pitch"] = self.sp_keep.get()
        cfg["pre_en"] = self.pre_en.get()
        cfg["pre_br"] = self.pre_br_var.get()
        cfg["dr_en"] = self.dr_en.get()
        cfg["dr_min"] = self.dr_min.get()
        cfg["dr_max"] = self.dr_max.get()
        cfg["fp_en"] = self.fp_en.get()
        cfg["fp_min"] = self.fp_min.get()
        cfg["fp_max"] = self.fp_max.get()
        cfg["zoom_en"] = self.zm_en.get()
        cfg["zoom_sc"] = self.zm_sc.get()
        cfg["bd_en"] = self.bd_en.get()
        cfg["bd_w"] = self.bd_w.get()
        cfg["bd_a"] = self.bd_a.get()
        cfg["bd_style"] = self.bd_s.get()
        cfg["bd_color"] = self.bd_color
        cfg["gr_en"] = self.gr_en.get()
        cfg["gr_w"] = self.gr_w.get()
        cfg["gr_h"] = self.gr_h.get()
        cfg["gr_th"] = self.gr_th.get()
        cfg["gr_a"] = self.gr_a.get()
        cfg["gr_color"] = self.gr_color
        cfg["bd_rand_color"] = self.bd_rand.get()
        cfg["gr_rand_color"] = self.gr_rand.get()
        
        # --- 新增参数保存 ---
        cfg["blur_en"] = self.blur_en.get()
        cfg["blur_str"] = self.blur_str.get()
        cfg["rot_en"] = self.rot_en.get()
        cfg["rot_ang"] = self.rot_ang.get()
        cfg["bg_mat_en"] = self.bg_mat_en.get()
        cfg["bg_mat_path"] = self.bg_mat_e.get().strip()
        cfg["bg_mat_mode"] = self.bg_mat_mode.get()
        cfg["bgm_db"] = self.bgm_db_var.get()
        cfg["smart_bitrate"] = self.smart_br_en.get()
        cfg["gpu_mode"] = self.gpu_mode_var.get()
        
        # --- 3. 【新增】缓存清理偏好 ---
        if hasattr(self, 'auto_clean_var'):
            cfg["auto_clean_cache_on_exit"] = self.auto_clean_var.get()
        if hasattr(self, 'preview_duration_spin'):
            cfg["preview_duration"] = self.preview_duration_spin.value()
        # ★ 缓存模式保存
        if hasattr(self, 'cache_mode_combo'):
            cfg["cache_mode"] = self.cache_mode_combo.currentText()
        if hasattr(self, 'qlb'):
            cfg["queue_col_widths"] = self.qlb.save_column_widths()
            cfg["queue_col_hidden"] = self.qlb.save_column_visibility()

        # --- 4. 【核心修复】保存所有资源路径和状态 ---
        
        # 4.1 保存 6 个视频片段 (路径 + 启用状态)
        for i in range(6):
            prefix = f"vid_{i}"
            cfg[f"{prefix}_path"] = self.vid_entries[i].get().strip()
            cfg[f"{prefix}_enabled"] = self.vid_vars[i].get()

        # 4.2 保存 3 个主要资源 (BGM, 片头, 片尾)
        res_map = [
            ("bgm", self.bgm_e, self.bgm_en, self.bgm_mode),
            ("opening", self.op_e, self.op_en, self.op_mode),
            ("ending", self.ed_e, self.ed_en, self.ed_mode)
        ]
        for key, entry, var, mode_var in res_map:
            cfg[f"{key}_path"] = entry.get().strip()
            cfg[f"{key}_enabled"] = var.get()
            cfg[f"{key}_mode"] = mode_var.get()

        # 4.3 保存 4 个贴纸资源 (路径 + 启用 + 模式 + 透明度)
        for i in range(4):
            prefix = f"sticker_{i}"
            cfg[f"{prefix}_path"] = self.st_es[i].get().strip()
            cfg[f"{prefix}_enabled"] = self.st_vars[i].get()
            cfg[f"{prefix}_mode"] = self.st_modes[i].get()
            cfg[f"{prefix}_alpha"] = self.st_alpha_vars[i].get()

        # --- 5. 【#4修改】保存命名模块历史记录（仅保存已点+号保存的内容，不自动保存当前显示） ---
        for i in range(len(self.module_comboboxes)):
            # 只保存已通过+号保存到 module_history 的内容，不自动添加当前显示的文本
            cfg[f"module_{i}_history"] = self.module_history.get(i, [])

        # --- 6. #11 保存正则命名规则和勾选状态 ---
        if hasattr(self, '_vid_naming_rules') and hasattr(self, '_vid_naming_cbs'):
            cfg["vid_naming_rules"] = self._vid_naming_rules
            cfg["vid_naming_enabled"] = [cb.isChecked() for cb in self._vid_naming_cbs]
        # ★ 保存多套规则集 + 自动队列模板 + 开关
        cfg["naming_rule_sets"] = getattr(self, '_naming_rule_sets', [])
        # ★ per-seg 规则启用集合（按 rule_id），set 不可 JSON 序列化 → 转 list
        try:
            _seg_sets = getattr(self, '_vid_rule_enabled_sets', [set() for _ in range(6)])
            cfg["naming_rule_enabled_per_seg"] = [sorted(list(s)) for s in _seg_sets]
        except Exception:
            cfg["naming_rule_enabled_per_seg"] = [[] for _ in range(6)]
        # ★ 需求1 (v2): 保存全局模板池 + per-seg 启用集合
        cfg["auto_queue_shared_templates"] = getattr(self, '_auto_queue_shared_templates', [])
        cfg["auto_queue_private_templates"] = getattr(self, '_auto_queue_private_templates', [[] for _ in range(6)])
        # set 不能 JSON 序列化, 转为 sorted list
        _sets = getattr(self, '_auto_queue_enabled_seg_sets', [set() for _ in range(6)])
        cfg["auto_queue_enabled_seg_sets"] = []  # 弃用
        cfg["auto_queue_master_enabled_per_seg"] = getattr(self, '_auto_queue_master_enabled_per_seg', [False]*6)
        cfg["auto_queue_seg_idx"] = getattr(self, '_auto_queue_seg_idx', -1)  # 兼容字段
        cfg["auto_naming_enabled"] = getattr(self, '_auto_naming_enabled', [False]*6)

        # 🎨 变体增强主界面配置（持久化）
        cfg["variant_enabled_saved"] = bool(getattr(self, '_variant_enabled_saved', False))
        cfg["variant_saved_state"] = dict(getattr(self, '_variant_saved_state', {}) or {})
        cfg["variant_preset_list"] = list(getattr(self, '_variant_preset_list', []) or [])

        # 执行保存
        self.cfg.save_settings()
        # print("💾 所有设置已保存。") # 调试用
        
        # ================= [新增] 项目预设管理逻辑 =================
    
    def _get_all_ui_vars(self):
        """收集主界面所有需要保存的配置变量"""
        config = {}
        
        # 1. 基础输出配置
        config['output_dir'] = self.out_e.get().strip()
        config['output_name'] = self.nm_var.get()
        config['output_count'] = self.cnt_var.get()
        config['resolution'] = self.res_var.get()
        config['bitrate_min'] = self.br_min.get()
        config['bitrate_max'] = self.br_max.get()
        config['thread_count'] = self.th_var.get()
        config['combine_mode'] = self.cm_var.get()
        config['gpu_mode'] = self.gpu_mode_var.get()
        
        # 2. 视频处理参数
        params = [
            ('speed_en', self.sp_en), ('sp_min', self.sp_min), ('sp_max', self.sp_max),
            ('sp_pitch', self.sp_keep), ('pre_en', self.pre_en), ('pre_br', self.pre_br_var),
            ('dr_en', self.dr_en), ('dr_min', self.dr_min), ('dr_max', self.dr_max),
            ('fp_en', self.fp_en), ('fp_min', self.fp_min), ('fp_max', self.fp_max),
            ('zoom_en', self.zm_en), ('zoom_sc', self.zm_sc),
            ('bd_en', self.bd_en), ('bd_w', self.bd_w), ('bd_a', self.bd_a), ('bd_style', self.bd_s),
            ('bd_color', None, self.bd_color), # 特殊处理颜色
            ('gr_en', self.gr_en), ('gr_w', self.gr_w), ('gr_h', self.gr_h), 
            ('gr_th', self.gr_th), ('gr_a', self.gr_a), ('gr_color', None, self.gr_color)
        ]
        for item in params:
            if len(item) == 3: # 颜色变量
                key, _, val = item
                config[key] = val
            else:
                key, var = item
                if isinstance(var, BooleanVar):
                    config[key] = var.get()
                else:
                    config[key] = var.get()

        # 3. 资源路径与状态 (视频片段)
        for i in range(6):
            config[f'vid_{i}_path'] = self.vid_entries[i].get().strip()
            config[f'vid_{i}_enabled'] = self.vid_vars[i].get()
            
        # 4. 资源路径与状态 (BGM, 片头, 片尾)
        res_map = [('bgm', self.bgm_e, self.bgm_en, self.bgm_mode),
                   ('opening', self.op_e, self.op_en, self.op_mode),
                   ('ending', self.ed_e, self.ed_en, self.ed_mode)]
        for key, entry, var, mode_var in res_map:
            config[f'{key}_path'] = entry.get().strip()
            config[f'{key}_enabled'] = var.get()
            config[f'{key}_mode'] = mode_var.get()
            
        # 5. 贴纸资源
        for i in range(4):
            config[f'sticker_{i}_path'] = self.st_es[i].get().strip()
            config[f'sticker_{i}_enabled'] = self.st_vars[i].get()
            config[f'sticker_{i}_mode'] = self.st_modes[i].get()
            config[f'sticker_{i}_alpha'] = self.st_alpha_vars[i].get()
            
        # 6. 命名模块历史 (可选，如果希望预设包含命名习惯)
        # 这里暂不保存动态历史，只保存当前主命名
        return config

    def _apply_preset_to_ui(self, config):
        """将预设配置应用到主界面"""
        if not config:
            return
            
        # 1. 基础输出
        if 'output_dir' in config:
            self.out_e.delete(0, "end"); self.out_e.insert(0, config['output_dir'])
            if hasattr(self.out_e, '_trigger_update'): self.out_e._trigger_update()
        if 'output_name' in config: self.nm_var.set(config['output_name'])
        if 'output_count' in config: self.cnt_var.set(config['output_count'])
        if 'resolution' in config: self.res_var.set(config['resolution'])
        if 'bitrate_min' in config: self.br_min.set(config['bitrate_min'])
        if 'bitrate_max' in config: self.br_max.set(config['bitrate_max'])
        if 'thread_count' in config: self.th_var.set(config['thread_count'])
        if 'combine_mode' in config: self.cm_var.set(config['combine_mode'])
        if 'gpu_mode' in config and hasattr(self, 'gpu_mode_var'):
            _saved_mode = config['gpu_mode']
            # ★ 向后兼容：旧配置中的 "GPU Most"/"GPU Pure" 映射到 "GPU 加速"
            if _saved_mode in ("GPU Most", "GPU Pure"):
                _saved_mode = "GPU 加速"
            # ★ 合法性检查：只接受三个新值
            if _saved_mode not in ("GPU+CPU", "GPU 加速", "GPU 狂暴"):
                _saved_mode = "GPU+CPU"
            # ★ GPU 不支持时，⚡/🔥 强制降级到 GPU+CPU
            if _saved_mode in ("GPU 加速", "GPU 狂暴") and not self.nvidia.is_supported:
                _saved_mode = "GPU+CPU"
            self.gpu_mode_var.set(_saved_mode)
        
        # 2. 视频处理参数
        mappings = [
            ('speed_en', self.sp_en), ('sp_min', self.sp_min), ('sp_max', self.sp_max),
            ('sp_pitch', self.sp_keep), ('pre_en', self.pre_en), ('pre_br', self.pre_br_var),
            ('dr_en', self.dr_en), ('dr_min', self.dr_min), ('dr_max', self.dr_max),
            ('fp_en', self.fp_en), ('fp_min', self.fp_min), ('fp_max', self.fp_max),
            ('zoom_en', self.zm_en), ('zoom_sc', self.zm_sc),
            ('bd_en', self.bd_en), ('bd_w', self.bd_w), ('bd_a', self.bd_a), ('bd_style', self.bd_s),
            ('gr_en', self.gr_en), ('gr_w', self.gr_w), ('gr_h', self.gr_h), 
            ('gr_th', self.gr_th), ('gr_a', self.gr_a)
        ]
        for key, var in mappings:
            if key in config:
                if isinstance(var, BooleanVar):
                    var.set(config[key])
                else:
                    var.set(str(config[key]))
        
        # 颜色特殊处理
        if 'bd_color' in config:
            self.bd_color = config['bd_color']
            if hasattr(self, 'bd_btn'): self.bd_btn.setStyleSheet(_color_btn_ss(config['bd_color']))
        if 'gr_color' in config:
            self.gr_color = config['gr_color']
            if hasattr(self, 'gr_btn'): self.gr_btn.setStyleSheet(_color_btn_ss(config['gr_color']))
            
        # 3. 资源路径与状态
        for i in range(6):
            p_key = f'vid_{i}_path'
            e_key = f'vid_{i}_enabled'
            if p_key in config:
                self.vid_entries[i].delete(0, "end")
                self.vid_entries[i].insert(0, config[p_key])
                if hasattr(self.vid_entries[i], '_trigger_update'): self.vid_entries[i]._trigger_update()
            if e_key in config:
                self.vid_vars[i].set(config[e_key])
                
        res_map = [('bgm', self.bgm_e, self.bgm_en, self.bgm_mode),
                   ('opening', self.op_e, self.op_en, self.op_mode),
                   ('ending', self.ed_e, self.ed_en, self.ed_mode)]
        for key, entry, var, mode_var in res_map:
            if f'{key}_path' in config:
                entry.delete(0, "end")
                entry.insert(0, config[f'{key}_path'])
                if hasattr(entry, '_trigger_update'): entry._trigger_update()
            if f'{key}_enabled' in config: var.set(config[f'{key}_enabled'])
            if f'{key}_mode' in config: mode_var.set(config[f'{key}_mode'])
            
        for i in range(4):
            if f'sticker_{i}_path' in config:
                self.st_es[i].delete(0, "end")
                self.st_es[i].insert(0, config[f'sticker_{i}_path'])
                if hasattr(self.st_es[i], '_trigger_update'): self.st_es[i]._trigger_update()
            if f'sticker_{i}_enabled' in config: self.st_vars[i].set(config[f'sticker_{i}_enabled'])
            if f'sticker_{i}_mode' in config: self.st_modes[i].set(config[f'sticker_{i}_mode'])
            if f'sticker_{i}_alpha' in config: self.st_alpha_vars[i].set(str(config[f'sticker_{i}_alpha']))
            
        self.log(f"✅ 已加载预设配置")

    def _load_presets(self):
        """从文件加载预设列表"""
        try:
            if os.path.exists(self.presets_file):
                with open(self.presets_file, 'r', encoding='utf-8') as f:
                    self.presets_data = json.load(f)
        except Exception as e:
            self.log(f"⚠️ 加载预设文件失败: {e}")
            self.presets_data = {}
        
        # 更新下拉框
        if hasattr(self, 'preset_combo'):
            self.preset_combo.clear()
            for pname, pdata in self.presets_data.items():
                ptype = pdata.get('__type__', 'params')
                tag = " [参数+队列]" if ptype == 'params+queue' else " [参数]"
                # #1 显示颜色标签
                color_tag = pdata.get('__color_tag__', '')
                tag_map = {"red":"🔴","orange":"🟠","yellow":"🟡","green":"🟢","blue":"🔵","purple":"🟣","pink":"🩷","brown":"🤎","black":"⬛","gray":"⚪","cyan":"🩵"}
                color_icon = tag_map.get(color_tag, "")
                display_name = f"{color_icon} {pname}{tag}" if color_icon else f"{pname}{tag}"
                self.preset_combo.addItem(display_name, pname)  # display with color+tag, data=real name
            self.preset_combo.setCurrentText("")

    def _save_presets_to_file(self):
        """保存预设列表到文件"""
        try:
            with open(self.presets_file, 'w', encoding='utf-8') as f:
                json.dump(self.presets_data, f, ensure_ascii=False, indent=2)
            self._load_presets() # 刷新下拉框
        except Exception as e:
            messagebox.showerror("错误", f"保存预设失败: {e}")
            self.log(f"❌ 保存预设失败: {e}")

    def _save_current_as_preset(self):
        """保存当前界面状态为新预设 (复选框选项 + 颜色标签)"""
        dlg = QDialog(self); dlg.setWindowTitle("保存项目配置"); dlg.setFixedSize(420, 370)
        lay = QVBoxLayout(dlg); lay.setSpacing(10); lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(QLabel("预设名称:"))
        name_edit = QLineEdit(); name_edit.setPlaceholderText("请输入项目配置名称...")
        name_edit.setMinimumHeight(32); lay.addWidget(name_edit)
        lay.addSpacing(4)
        content_group = QGroupBox("保存内容")
        cg_lay = QVBoxLayout(content_group); cg_lay.setSpacing(6)
        cb_params = QCheckBox("✅ 保存界面参数（视频处理 / 资源配置 / 输出设置）")
        cb_params.setChecked(True); cb_params.setEnabled(False)
        cb_queue = QCheckBox("📋 同时保存当前任务队列")
        cg_lay.addWidget(cb_params); cg_lay.addWidget(cb_queue)
        lay.addWidget(content_group)
        tag_group = QGroupBox("加载时自动添加颜色标签")
        tg_lay = QHBoxLayout(tag_group); tg_lay.setSpacing(6)
        tag_en = QCheckBox("启用"); tag_combo = QComboBox(); tag_combo.setEnabled(False)
        for tn, tv in [("🔴 红","red"),("🟠 橙","orange"),("🟡 黄","yellow"),("🟢 绿","green"),
            ("🔵 蓝","blue"),("🟣 紫","purple"),("🩷 粉","pink"),("🤎 棕","brown"),
            ("⬛ 黑","black"),("⚪ 灰","gray"),("🩵 青","cyan")]:
            tag_combo.addItem(tn, tv)
        tag_combo.setFixedWidth(100)
        tag_en.stateChanged.connect(lambda s: tag_combo.setEnabled(bool(s)))
        tg_lay.addWidget(tag_en); tg_lay.addWidget(tag_combo); tg_lay.addStretch()
        lay.addWidget(tag_group)
        lay.addStretch()
        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 保存"); btn_save.setFixedHeight(32); btn_save.setStyleSheet("font-weight: bold;")
        btn_cancel = QPushButton("取消"); btn_cancel.setFixedHeight(32)
        btn_cancel.setProperty("cssClass", "secondary")
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addStretch(); btn_row.addWidget(btn_save); btn_row.addWidget(btn_cancel)
        lay.addLayout(btn_row)
        def do_save():
            name = name_edit.text().strip()
            if not name:
                messagebox.showwarning("提示", "请输入预设名称", parent=dlg); return
            config = self._get_all_ui_vars()
            if cb_queue.isChecked() and self.task_queue:
                config['__queue__'] = [t.to_dict() for t in self.task_queue]
                config['__type__'] = 'params+queue'
            else:
                config['__type__'] = 'params'
            config['__color_tag__'] = tag_combo.currentData() if tag_en.isChecked() else ""
            self.presets_data[name] = config
            self._save_presets_to_file()
            self.preset_combo.setCurrentText(name)
            tag_info = f" (颜色标签: {tag_combo.currentText()})" if tag_en.isChecked() else ""
            self.log(f"💾 已保存项目预设: {name}{tag_info}")
            dlg.accept()
        btn_save.clicked.connect(do_save)
        name_edit.returnPressed.connect(do_save)
        QTimer.singleShot(50, name_edit.setFocus)
        dlg.exec()

    def _delete_selected_preset(self):
        """删除选中的预设"""
        name = self.preset_combo.currentText()
        if not name:
            messagebox.showwarning("提示", "请先选择一个预设")
            return
        
        if messagebox.askyesno("确认删除", f"确定要删除预设 '{name}' 吗？"):
            if name in self.presets_data:
                del self.presets_data[name]
                self._save_presets_to_file()
                self.log(f"🗑️ 已删除预设: {name}")

    def _on_preset_selected(self, event=None):
        """当下拉框选择变化时，应用预设"""
        display_name = self.preset_combo.currentText()
        # 从显示名中提取真实名(去掉[参数]等标签)
        name = self.preset_combo.currentData() or display_name.rsplit(' [', 1)[0]
        if name and name in self.presets_data:
            config = self.presets_data[name]
            preset_type = config.get('__type__', 'params')
            type_label = "参数+队列" if preset_type == 'params+queue' else "仅参数"
            if messagebox.askyesno("加载预设", f"加载预设 '{name}' [{type_label}]\n将覆盖当前界面设置。确定继续？"):
                self._apply_preset_to_ui(config)
                # 自动应用颜色标签到新加入的队列
                preset_color_tag = config.get('__color_tag__', '')
                # ★ 统一更新 _preset_color_tag：无论预设是否含队列、无论用户选不选"恢复队列"，
                #   后续手动添加/自动队列都按此预设的颜色标签自动染色。
                #   预设未设置颜色标签时，显式清空，避免从上一个预设遗留串色。
                if preset_color_tag:
                    self._preset_color_tag = preset_color_tag
                else:
                    # 清空，避免上一个预设的颜色继续影响新预设
                    if hasattr(self, '_preset_color_tag'):
                        self._preset_color_tag = ''
                # 如果包含队列，恢复队列
                if '__queue__' in config:
                    if messagebox.askyesno("恢复队列", "此预设包含任务队列，是否同时恢复？\n(会清空当前队列)"):
                        self.task_queue.clear()
                        # ★ 兼容旧版本预设数据：task_id 唯一性校验
                        import uuid as _uuid
                        _existing = set()
                        for d in config['__queue__']:
                            t = VideoMergeTask.from_dict(d)
                            tid = getattr(t, 'task_id', '') or ''
                            if (not tid) or len(tid) < 8 or tid in _existing:
                                while True:
                                    new_id = str(_uuid.uuid4())[:8]
                                    if new_id not in _existing:
                                        break
                                t.task_id = new_id
                            _existing.add(t.task_id)
                            try: self.prepare_combinations(t)
                            except Exception: pass
                            # 自动应用预设中保存的颜色标签
                            if preset_color_tag:
                                t.color_tag = preset_color_tag
                            self.task_queue.append(t)
                        self.save_queue_to_disk()
                        self.upd_q_disp()
                        tag_hint = f"  颜色标签: {preset_color_tag}" if preset_color_tag else ""
                        self.log(f"✅ 预设队列已恢复: {len(self.task_queue)} 个任务{tag_hint}")
                        # 后续新加入的任务也自动染色
                        if preset_color_tag:
                            self.log(f"🏷️ 后续加入队列的任务将自动添加颜色标签: {preset_color_tag}")
                else:
                    # 仅加载参数：日志提示后续行为
                    if preset_color_tag:
                        self.log(f"🏷️ 后续加入队列的任务将自动添加颜色标签: {preset_color_tag}")
    # =======================================================


    def _log_context_menu(self, pos):
        """日志框右键菜单"""
        menu = QMenu(self)
        menu.addAction("📋 复制全部日志").triggered.connect(lambda: QApplication.clipboard().setText(self.log_txt.toPlainText()))
        menu.addAction("📋 复制选中").triggered.connect(lambda: QApplication.clipboard().setText(self.log_txt.textCursor().selectedText()))
        menu.addSeparator()
        menu.addAction("🧹 清空日志").triggered.connect(lambda: self.log_txt.clear())
        menu.exec(self.log_txt.mapToGlobal(pos))

    # ==================== 更多功能 ====================
    def _open_batch_file_tools(self):
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        """#10 打开批量文件工具箱"""
        if hasattr(self, '_batch_tools_window') and self._batch_tools_window is not None:
            try:
                if self._batch_tools_window.isVisible():
                    self._batch_tools_window.activateWindow()
                    self._batch_tools_window.raise_()
                    return
            except RuntimeError:
                pass
        try:
            from batch_file_tools import BatchFileToolsWindow
            self._batch_tools_window = BatchFileToolsWindow(parent_mode=True)
            self._batch_tools_window.set_log_fn(self.log)
            self._batch_tools_window.show()
            # ★ show() 之后延迟设置标题栏（HWND 此时才确保有效）
            QTimer.singleShot(0, lambda: self._apply_dialog_theme(self._batch_tools_window))
        except ImportError as e:
            messagebox.showerror("导入失败", f"无法加载批量文件工具模块：{e}\n\n请确保 batch_file_tools.py 在程序目录下。")
        except Exception as e:
            messagebox.showerror("启动失败", f"批量文件工具启动异常：{e}")

    def _build_ffmpeg_env(self):
        """★★★ 新增：构造 FFmpeg 子进程环境变量 ★★★

        - 未设置 adv_ffmpeg_tmpdir → 返回 None（subprocess 继承父进程 env，行为同旧版）
        - 设置且目录存在 → 返回带 TEMP/TMP/TMPDIR 的 env 字典
        - 设置但目录已不存在 → 静默回退，返回 None（避免 FFmpeg 因找不到目录而报错）
        """
        try:
            _tmpdir = (self.cfg.config.get("adv_ffmpeg_tmpdir", "") or "").strip()
            if not _tmpdir:
                return None  # 未配置，沿用旧行为
            if not os.path.isdir(_tmpdir):
                return None  # 配置失效，回退默认
            _env = os.environ.copy()
            # Windows: TEMP/TMP；Unix: TMPDIR；三个都设最稳
            _env["TEMP"] = _tmpdir
            _env["TMP"] = _tmpdir
            _env["TMPDIR"] = _tmpdir
            return _env
        except Exception:
            return None

    def _open_advanced_settings(self):
        """#12 高级设置弹窗"""
        dlg = QDialog(self)
        dlg.setWindowTitle("⚙️ 高级设置")
        dlg.setMinimumWidth(560)
        dlg.setMinimumHeight(500)
        # 最大高度 = 屏幕可用高度的 90%
        _screen_h = QApplication.primaryScreen().availableGeometry().height()
        dlg.setMaximumHeight(int(_screen_h * 0.90))
        dlg.resize(580, min(760, int(_screen_h * 0.85)))  # 默认打开时足够高，显示所有分组
        dlg.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        try:
            self._apply_dialog_theme(dlg)
        except Exception:
            pass

        # 外层：垂直布局（滚动区 + 按钮行）
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(0, 0, 0, 10)
        outer.setSpacing(0)

        # 滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll_widget = QWidget()
        lay = QVBoxLayout(scroll_widget)
        lay.setSpacing(10)
        lay.setContentsMargins(16, 16, 16, 8)
        scroll.setWidget(scroll_widget)
        outer.addWidget(scroll, 1)

        cfg = self.cfg.config

        # 性能
        g1 = QGroupBox("🔧 性能")
        g1_l = QVBoxLayout(g1)
        r_preview = QHBoxLayout()
        r_preview.addWidget(QLabel("素材预览缓存过期(秒):"))
        self._adv_preview_cache_ttl = QSpinBox()
        self._adv_preview_cache_ttl.setRange(0, 86400)
        self._adv_preview_cache_ttl.setValue(int(cfg.get("adv_preview_cache_ttl", 300)))
        self._adv_preview_cache_ttl.setFixedWidth(80)
        self._adv_preview_cache_ttl.setToolTip(
            "双击路径框弹出预览时，文件列表缓存的有效时间(秒)\n"
            "缓存期内再次打开同一文件夹无需重新扫描\n"
            "设为 0 = 不缓存，建议 300（5分钟）")
        r_preview.addWidget(self._adv_preview_cache_ttl)
        r_preview.addWidget(QLabel("  预览最大显示数:"))
        self._adv_preview_max_display = QSpinBox()
        self._adv_preview_max_display.setRange(10, 9999)
        self._adv_preview_max_display.setValue(int(cfg.get("adv_preview_max_display", 200)))
        self._adv_preview_max_display.setFixedWidth(80)
        self._adv_preview_max_display.setToolTip(
            "双击路径框预览时最多显示的文件数量\n"
            "文件夹内超过此数量时只显示前 N 个\n"
            "设太大可能影响加载速度，建议 200~500")
        r_preview.addWidget(self._adv_preview_max_display)
        r_preview.addStretch()
        g1_l.addLayout(r_preview)
        # GPU 加速模式 · 每个 FFmpeg 使用核心数
        r_accel_threads = QHBoxLayout()
        r_accel_threads.addWidget(QLabel("GPU 加速模式 · 每个 FFmpeg 使用核心数:"))
        self._adv_accel_threads = QSpinBox()
        self._adv_accel_threads.setRange(1, 8)
        self._adv_accel_threads.setValue(int(cfg.get("adv_accel_threads_per_task", 3)))
        self._adv_accel_threads.setFixedWidth(80)
        self._adv_accel_threads.setToolTip(
            "仅作用于主界面「GPU 加速」模式\n"
            "控制每个 FFmpeg 进程使用的 CPU 核心数（FFmpeg -threads 参数）\n\n"
            "⚠️ 这不是主界面的「并发任务数（线程数）」：\n"
            "  • 主界面线程数 = 同时运行几个 FFmpeg 进程\n"
            "  • 此项 = 每个 FFmpeg 进程使用几个 CPU 核心\n\n"
            "GPU+CPU 和 GPU 狂暴 模式不受此项影响，由 FFmpeg 自行调度\n"
            "默认 3。建议 2~4。")
        r_accel_threads.addWidget(self._adv_accel_threads)
        r_accel_threads.addStretch()
        g1_l.addLayout(r_accel_threads)

        # ─── NVENC 崩溃回退 → libx264 CPU 编码参数 ───
        from PySide6.QtWidgets import QFrame
        _x264_sep = QFrame()
        _x264_sep.setFrameShape(QFrame.HLine)
        _x264_sep.setFrameShadow(QFrame.Sunken)
        g1_l.addWidget(_x264_sep)
        _x264_title = QLabel("🎞️ NVENC 失败时 · libx264 CPU 编码参数")
        _x264_title.setStyleSheet("font-weight: bold; color: #4caf50; margin-top: 4px;")
        g1_l.addWidget(_x264_title)
        _x264_hint = QLabel("仅在 NVENC 编码崩溃自动回退时生效，正常 GPU 编码不受影响")
        _x264_hint.setStyleSheet("color: gray; font-size: 10px;")
        g1_l.addWidget(_x264_hint)

        # 行1: 预设 + 调优
        r_x264_a = QHBoxLayout()
        r_x264_a.addWidget(QLabel("预设(preset):"))
        self._adv_x264_preset = QComboBox()
        self._adv_x264_preset.addItems([
            "ultrafast", "superfast", "veryfast", "faster",
            "fast", "medium", "slow", "slower", "veryslow"])
        _cur_preset = cfg.get("adv_x264_preset", "fast")
        _idx = self._adv_x264_preset.findText(_cur_preset)
        if _idx >= 0: self._adv_x264_preset.setCurrentIndex(_idx)
        self._adv_x264_preset.setFixedWidth(110)
        self._adv_x264_preset.setToolTip(
            "速度 ↔ 画质 平衡：\n"
            "ultrafast：最快、文件最大、画质最差\n"
            "fast (默认)：速度与质量较平衡，推荐\n"
            "medium：标准 (libx264 出厂默认)\n"
            "slow / veryslow：画质最好但 2-5 倍慢")
        r_x264_a.addWidget(self._adv_x264_preset)

        r_x264_a.addWidget(QLabel("  调优(tune):"))
        self._adv_x264_tune = QComboBox()
        self._adv_x264_tune.addItems([
            "无", "film", "animation", "grain", "stillimage", "fastdecode", "zerolatency"])
        _cur_tune = cfg.get("adv_x264_tune", "")
        _tune_idx = self._adv_x264_tune.findText(_cur_tune if _cur_tune else "无")
        if _tune_idx >= 0: self._adv_x264_tune.setCurrentIndex(_tune_idx)
        self._adv_x264_tune.setFixedWidth(110)
        self._adv_x264_tune.setToolTip(
            "针对内容类型的调优 (默认无即可)：\n"
            "film：真人电影\n"
            "animation：动画\n"
            "grain：保留胶片颗粒感\n"
            "fastdecode：降低解码复杂度\n"
            "zerolatency：低延迟直播")
        r_x264_a.addWidget(self._adv_x264_tune)
        r_x264_a.addStretch()
        g1_l.addLayout(r_x264_a)

        # 行2: profile + 音频码率
        r_x264_b = QHBoxLayout()
        r_x264_b.addWidget(QLabel("Profile:"))
        self._adv_x264_profile = QComboBox()
        self._adv_x264_profile.addItems(["baseline", "main", "high", "high10", "high422", "high444"])
        _cur_prof = cfg.get("adv_x264_profile", "high")
        _prof_idx = self._adv_x264_profile.findText(_cur_prof)
        if _prof_idx >= 0: self._adv_x264_profile.setCurrentIndex(_prof_idx)
        self._adv_x264_profile.setFixedWidth(110)
        self._adv_x264_profile.setToolTip(
            "H.264 profile：\n"
            "baseline：最广兼容(老设备)\n"
            "main：标清/早期 SD\n"
            "high (默认)：现代设备首选 (8-bit 4:2:0)\n"
            "high10/422/444：更高色深 / 色度子采样")
        r_x264_b.addWidget(self._adv_x264_profile)

        r_x264_b.addWidget(QLabel("  音频码率:"))
        self._adv_x264_audio_br = QComboBox()
        self._adv_x264_audio_br.addItems(["64k", "96k", "128k", "160k", "192k", "256k", "320k"])
        _cur_abr = cfg.get("adv_x264_audio_bitrate", "128k")
        _abr_idx = self._adv_x264_audio_br.findText(_cur_abr)
        if _abr_idx >= 0: self._adv_x264_audio_br.setCurrentIndex(_abr_idx)
        self._adv_x264_audio_br.setFixedWidth(80)
        self._adv_x264_audio_br.setToolTip(
            "AAC 音频码率：\n"
            "128k (默认)：常用平衡点\n"
            "192k+：音乐 / 高质量\n"
            "64k/96k：语音 / 极小文件")
        r_x264_b.addWidget(self._adv_x264_audio_br)
        r_x264_b.addStretch()
        g1_l.addLayout(r_x264_b)

        lay.addWidget(g1)

        # 日志
        g2 = QGroupBox("📝 日志")
        g2_l = QVBoxLayout(g2)
        r_log = QHBoxLayout()
        r_log.addWidget(QLabel("日志保留天数:"))
        self._adv_log_days = QSpinBox()
        self._adv_log_days.setRange(1, 365)
        self._adv_log_days.setValue(cfg.get("adv_log_retain_days", 30))
        self._adv_log_days.setFixedWidth(80)
        r_log.addWidget(self._adv_log_days)
        r_log.addStretch()
        g2_l.addLayout(r_log)
        self._adv_log_merge = QCheckBox("简单任务日志合并显示（同任务只显示一次）")
        self._adv_log_merge.setChecked(cfg.get("adv_log_merge_simple", True))
        g2_l.addWidget(self._adv_log_merge)
        lay.addWidget(g2)

        # 合成
        g3 = QGroupBox("🎬 合成")
        g3_l = QVBoxLayout(g3)
        r_ffmpeg = QHBoxLayout()
        r_ffmpeg.addWidget(QLabel("FFmpeg 路径:"))
        self._adv_ffmpeg_path = QLineEdit(cfg.get("adv_ffmpeg_path", ""))
        self._adv_ffmpeg_path.setPlaceholderText("留空=使用自解压版")
        r_ffmpeg.addWidget(self._adv_ffmpeg_path, 1)
        def _sel_ffmpeg():
            p, _ = QFileDialog.getOpenFileName(dlg, "选择FFmpeg", "", "可执行文件 (*.exe)")
            if p: self._adv_ffmpeg_path.setText(p)
        btn_sel = QPushButton("选择")
        btn_sel.setFixedWidth(50)
        btn_sel.clicked.connect(_sel_ffmpeg)
        r_ffmpeg.addWidget(btn_sel)
        g3_l.addLayout(r_ffmpeg)

        # ★★★ 新增：FFmpeg 临时/缓存目录 ★★★
        # 留空 = 使用系统默认（OS 决定，通常是 C:\Users\xx\AppData\Local\Temp）
        # 指定路径 = 通过环境变量 TEMP/TMP/TMPDIR 注入到 FFmpeg 子进程
        r_tmpdir = QHBoxLayout()
        r_tmpdir.addWidget(QLabel("FFmpeg 临时目录:"))
        # ★ 还原拖拽支持：用 _DnDPathLineEdit 替代普通 QLineEdit，可拖入文件夹自动填入
        self._adv_ffmpeg_tmpdir = _DnDPathLineEdit()
        self._adv_ffmpeg_tmpdir.setText(cfg.get("adv_ffmpeg_tmpdir", ""))
        self._adv_ffmpeg_tmpdir.setPlaceholderText("留空=使用系统默认临时目录（支持拖入文件夹）")
        self._adv_ffmpeg_tmpdir.setToolTip(
            "FFmpeg 子进程的临时/缓存文件目录\n\n"
            "• 留空（默认）：使用系统默认（通常是 C 盘的 Temp 目录）\n"
            "• 指定路径：通过 TEMP/TMP/TMPDIR 环境变量注入到 FFmpeg\n\n"
            "适合放在另一块固态盘上节省 C 盘空间，几乎无性能损失。\n"
            "若放在机械盘上，多并发时可能略微降速（单条延长 1~3 秒）。\n"
            "目录不存在时会在保存时自动创建。")
        r_tmpdir.addWidget(self._adv_ffmpeg_tmpdir, 1)

        def _sel_tmpdir():
            d = QFileDialog.getExistingDirectory(dlg, "选择 FFmpeg 临时目录", self._adv_ffmpeg_tmpdir.text() or "")
            if d:
                self._adv_ffmpeg_tmpdir.setText(d)
        btn_sel_tmp = QPushButton("选择")
        btn_sel_tmp.setFixedWidth(50)
        btn_sel_tmp.clicked.connect(_sel_tmpdir)
        r_tmpdir.addWidget(btn_sel_tmp)

        def _reset_tmpdir():
            self._adv_ffmpeg_tmpdir.setText("")
        btn_reset_tmp = QPushButton("恢复默认")
        btn_reset_tmp.setFixedWidth(80)
        btn_reset_tmp.setToolTip("清空输入框，恢复使用系统默认临时目录")
        btn_reset_tmp.clicked.connect(_reset_tmpdir)
        r_tmpdir.addWidget(btn_reset_tmp)
        g3_l.addLayout(r_tmpdir)

        # ★★★ 新增：素材缓存目录（temp_assets） ★★★
        # 留空 = 软件目录下的 temp_assets（旧默认行为）
        # 指定路径 = SmartAssetFetcher.cache_dir 指向该路径
        r_cachedir = QHBoxLayout()
        r_cachedir.addWidget(QLabel("素材缓存目录:"))
        # ★ 还原拖拽支持：用 _DnDPathLineEdit 替代普通 QLineEdit，可拖入文件夹自动填入
        self._adv_asset_cache_dir = _DnDPathLineEdit()
        self._adv_asset_cache_dir.setText(cfg.get("adv_asset_cache_dir", ""))
        self._adv_asset_cache_dir.setPlaceholderText("留空=软件目录下的 temp_assets（支持拖入文件夹）")
        self._adv_asset_cache_dir.setToolTip(
            "NAS / 网络素材在本地的缓存目录\n\n"
            "• 留空（默认）：软件目录下的 temp_assets/（与旧版行为一致）\n"
            "• 指定路径：所有缓存写到该目录\n\n"
            "缓存流控（自动/强制/不缓存）保持主界面下拉框设置，本项只改目录位置。\n"
            "适合放在容量大的固态盘上，避免占用 C 盘空间。\n"
            "目录不存在时会在保存时自动创建。\n"
            "切换目录后旧缓存不会被自动清理（仍在原位置，可在主界面手动清理）。")
        r_cachedir.addWidget(self._adv_asset_cache_dir, 1)

        def _sel_cachedir():
            d = QFileDialog.getExistingDirectory(dlg, "选择素材缓存目录", self._adv_asset_cache_dir.text() or "")
            if d:
                self._adv_asset_cache_dir.setText(d)
        btn_sel_cache = QPushButton("选择")
        btn_sel_cache.setFixedWidth(50)
        btn_sel_cache.clicked.connect(_sel_cachedir)
        r_cachedir.addWidget(btn_sel_cache)

        def _reset_cachedir():
            self._adv_asset_cache_dir.setText("")
        btn_reset_cache = QPushButton("恢复默认")
        btn_reset_cache.setFixedWidth(80)
        btn_reset_cache.setToolTip("清空输入框，恢复使用软件目录下的 temp_assets")
        btn_reset_cache.clicked.connect(_reset_cachedir)
        r_cachedir.addWidget(btn_reset_cache)
        g3_l.addLayout(r_cachedir)

        r_retry = QHBoxLayout()
        r_retry.addWidget(QLabel("失败自动重试次数:"))
        self._adv_retry_count = QSpinBox()
        self._adv_retry_count.setRange(0, 5)
        self._adv_retry_count.setValue(cfg.get("adv_retry_count", 1))
        self._adv_retry_count.setFixedWidth(80)
        r_retry.addWidget(self._adv_retry_count)
        r_retry.addStretch()
        g3_l.addLayout(r_retry)
        # ★ BGM 混合模式
        self._adv_bgm_mix = QCheckBox("BGM 与原声混合（不勾选则 BGM 完全替代原声）")
        self._adv_bgm_mix.setChecked(cfg.get("adv_bgm_mix_mode", "mix") == "mix")
        self._adv_bgm_mix.setToolTip(
            "勾选（默认）：BGM 和片头/片段/片尾的原始声音混合输出，可通过 BGM dB 调节音量比例\n"
            "不勾选：BGM 完全替代原声，片头/片段/片尾的声音被丢弃")
        g3_l.addWidget(self._adv_bgm_mix)
        # 🎨 变体失败时保留源视频
        self._adv_variant_keep_source = QCheckBox("🎨 变体处理失败时保留源视频")
        self._adv_variant_keep_source.setChecked(
            bool(cfg.get("adv_variant_keep_source_on_failure", True))
        )
        self._adv_variant_keep_source.setToolTip(
            "勾选（默认）：变体处理失败时保留已合成的源视频，仅在日志里提示失败\n"
            "不勾选：变体处理失败时删除源视频（任务标记为失败）")
        g3_l.addWidget(self._adv_variant_keep_source)

        self._adv_preview_with_variant = QCheckBox("🎨 预览包含变体效果")
        self._adv_preview_with_variant.setChecked(
            bool(cfg.get("adv_preview_with_variant", True))
        )
        self._adv_preview_with_variant.setToolTip(
            "勾选（默认）：右键预览输出视频时，同时应用变体增强效果（预览耗时会增加）\n"
            "不勾选：右键预览只显示基础合成效果，不含变体处理（更快）")
        g3_l.addWidget(self._adv_preview_with_variant)

        # 🎨 变体独立码率
        _vbr_row = QHBoxLayout()
        self._adv_variant_custom_bitrate = QCheckBox("🎨 变体独立码率")
        self._adv_variant_custom_bitrate.setChecked(
            bool(cfg.get("adv_variant_custom_bitrate", False))
        )
        self._adv_variant_custom_bitrate.setToolTip(
            "默认：变体编码使用主界面「比特率范围」的最大值，保证二次编码画质损失最小\n"
            "勾选后：变体编码在下方设置的码率范围内随机取值，增加变体多样性（码率越低画质损失越大）")
        _vbr_row.addWidget(self._adv_variant_custom_bitrate)

        _vbr_row.addSpacing(8)
        _lbl_min = QLabel("码率范围:")
        _lbl_min.setFixedWidth(58)
        _vbr_row.addWidget(_lbl_min)

        self._adv_variant_br_min = QSpinBox()
        self._adv_variant_br_min.setRange(500, 50000)
        self._adv_variant_br_min.setSingleStep(500)
        self._adv_variant_br_min.setValue(int(cfg.get("adv_variant_br_min", 4000)))
        self._adv_variant_br_min.setSuffix(" k")
        self._adv_variant_br_min.setFixedWidth(90)
        self._adv_variant_br_min.setToolTip("变体码率下限 (kbps)")
        _vbr_row.addWidget(self._adv_variant_br_min)

        _lbl_sep = QLabel("~")
        _lbl_sep.setFixedWidth(12)
        _lbl_sep.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _vbr_row.addWidget(_lbl_sep)

        self._adv_variant_br_max = QSpinBox()
        self._adv_variant_br_max.setRange(500, 50000)
        self._adv_variant_br_max.setSingleStep(500)
        self._adv_variant_br_max.setValue(int(cfg.get("adv_variant_br_max", 6000)))
        self._adv_variant_br_max.setSuffix(" k")
        self._adv_variant_br_max.setFixedWidth(90)
        self._adv_variant_br_max.setToolTip("变体码率上限 (kbps)")
        _vbr_row.addWidget(self._adv_variant_br_max)

        _vbr_row.addStretch()

        # 联动：勾选时启用码率输入框，取消勾选时禁用
        def _toggle_variant_br(checked):
            self._adv_variant_br_min.setEnabled(checked)
            self._adv_variant_br_max.setEnabled(checked)
            _lbl_min.setEnabled(checked)
            _lbl_sep.setEnabled(checked)
        self._adv_variant_custom_bitrate.toggled.connect(_toggle_variant_br)
        _toggle_variant_br(self._adv_variant_custom_bitrate.isChecked())

        g3_l.addLayout(_vbr_row)
        lay.addWidget(g3)

        # ETA
        g4 = QGroupBox("📊 ETA 预估")
        g4_l = QVBoxLayout(g4)
        r_eta_samples = QHBoxLayout()
        r_eta_samples.addWidget(QLabel("每种特征最大学习样本数:"))
        self._adv_eta_max_samples = QSpinBox()
        self._adv_eta_max_samples.setRange(10, 9999)
        self._adv_eta_max_samples.setValue(int(cfg.get("adv_eta_max_samples", 100)))
        self._adv_eta_max_samples.setFixedWidth(80)
        self._adv_eta_max_samples.setToolTip(
            "每种分辨率+特效组合保留的最大学习样本数\n"
            "与「合成历史保留天数」联动：优先保留天数内的样本，\n"
            "不足时用旧样本补齐到此数量\n"
            "样本越多预估越准，建议 100~500")
        r_eta_samples.addWidget(self._adv_eta_max_samples)
        r_eta_samples.addStretch()
        g4_l.addLayout(r_eta_samples)
        btn_reset_eta = QPushButton("🗑️ 重置ETA学习数据")
        btn_reset_eta.setFixedWidth(200)
        def _reset_eta():
            import os as _os
            eta_path = get_app_data_path("effect_speed_db.json")
            if _os.path.exists(eta_path):
                _os.remove(eta_path)
                # ★ 修复：同步清除内存缓存，否则关闭时 _eta_save_db 会把旧数据重新写回
                if hasattr(self, '_eta_db_cache'):
                    self._eta_db_cache = {}
                self.log("🗑️ ETA学习数据已重置")
                QMessageBox.information(dlg, "完成", "ETA学习数据已清空")
            else:
                if hasattr(self, '_eta_db_cache'):
                    self._eta_db_cache = {}
                QMessageBox.information(dlg, "提示", "无ETA数据文件")
        btn_reset_eta.clicked.connect(_reset_eta)
        g4_l.addWidget(btn_reset_eta)
        lay.addWidget(g4)

        # #13 队列列宽
        g5 = QGroupBox("📋 队列显示")
        g5_l = QVBoxLayout(g5)
        self._adv_auto_resize_cols = QCheckBox("队列变动时自动恢复默认列宽（重置所有列）")
        self._adv_auto_resize_cols.setChecked(cfg.get("adv_auto_resize_cols", True))
        g5_l.addWidget(self._adv_auto_resize_cols)
        # ★ ETA 显示模式
        self._adv_eta_show_total = QCheckBox("预估列显示任务总预估")
        self._adv_eta_show_total.setChecked(cfg.get("adv_eta_show_queue_total", False))
        self._adv_eta_show_total.setToolTip(
            "勾选：预估列 = 该任务的实际等待时间预估（考虑并发）\n"
            "不勾选（默认）：预估列 = 单条视频预估时长")
        g5_l.addWidget(self._adv_eta_show_total)
        # ★ 清空队列自动保存
        self._adv_clear_queue_auto_save = QCheckBox("清空队列时自动保存（不勾选则清空后可重启恢复）")
        self._adv_clear_queue_auto_save.setChecked(cfg.get("adv_clear_queue_auto_save", False))
        self._adv_clear_queue_auto_save.setToolTip(
            "勾选：清空队列后立即写入磁盘，不可恢复\n"
            "不勾选（默认）：清空队列后不立即保存，关闭程序前仍可重启恢复上次队列")
        g5_l.addWidget(self._adv_clear_queue_auto_save)
        lay.addWidget(g5)

        # ★ 窗口行为
        g5b = QGroupBox("🪟 窗口行为")
        g5b_l = QVBoxLayout(g5b)
        self._adv_child_follow_close = QCheckBox("关闭主窗口时自动关闭所有子窗口（语音克隆、旋转工具等）")
        self._adv_child_follow_close.setChecked(cfg.get("adv_child_follow_close", True))
        self._adv_child_follow_close.setToolTip(
            "勾选（默认）：关闭主界面时，所有已打开的子窗口一并关闭\n"
            "不勾选：关闭主界面时子窗口保持打开，可独立使用")
        g5b_l.addWidget(self._adv_child_follow_close)
        lay.addWidget(g5b)

        # ★ 命名历史保留条数（每个模块 + 按钮的历史列表最大条数）
        g6 = QGroupBox("📚 命名模块记录")
        g6_l = QHBoxLayout(g6)
        g6_l.addWidget(QLabel("每个模块的记录最多保留:"))
        self._adv_module_history_max = QSpinBox()
        self._adv_module_history_max.setRange(5, 999)
        self._adv_module_history_max.setValue(int(cfg.get("adv_module_history_max", 50)))
        self._adv_module_history_max.setFixedWidth(80)
        self._adv_module_history_max.setToolTip("限制每个命名模块点击「+」保存的历史条数，超出后自动删除最旧的记录")
        g6_l.addWidget(self._adv_module_history_max)
        g6_l.addWidget(QLabel("条 (超出自动删最旧)"))
        g6_l.addStretch()
        lay.addWidget(g6)

        # ★ 合成历史保留天数
        g7 = QGroupBox("🕑 合成历史")
        g7_l = QHBoxLayout(g7)
        g7_l.addWidget(QLabel("合成历史保留:"))
        self._adv_history_days = QSpinBox()
        self._adv_history_days.setRange(1, 3650)
        self._adv_history_days.setValue(int(cfg.get("adv_history_retain_days", 30)))
        self._adv_history_days.setFixedWidth(80)
        self._adv_history_days.setToolTip("主界面「历史」按钮中的合成记录最多保留多少天，超出日期的记录自动清除")
        g7_l.addWidget(self._adv_history_days)
        g7_l.addWidget(QLabel("天 (超出自动删除)"))
        g7_l.addStretch()
        lay.addWidget(g7)

        # ★ #8 命名模块自动关联（勾选片头/片尾时自动设置命名模块关键词）
        g8 = QGroupBox("🤖 命名模块自动关联")
        g8_l = QVBoxLayout(g8)
        self._adv_auto_naming_en = QCheckBox("勾选片头/片尾时，自动设置指定命名模块的关键词")
        self._adv_auto_naming_en.setChecked(cfg.get("adv_auto_naming_enabled", False))
        self._adv_auto_naming_en.setToolTip("开启后，勾选片头/片尾复选框会自动将指定命名模块设为对应关键词；取消勾选时自动清空")
        g8_l.addWidget(self._adv_auto_naming_en)

        r_an_idx = QHBoxLayout()
        r_an_idx.addWidget(QLabel("关联命名模块:"))
        self._adv_auto_naming_idx = QComboBox()
        _mod_count = max(7, len(getattr(self, 'module_comboboxes', [])))
        self._adv_auto_naming_idx.addItems([f"模块{i+1}" for i in range(_mod_count)])
        _saved_idx = int(cfg.get("adv_auto_naming_module_idx", 1)) - 1
        self._adv_auto_naming_idx.setCurrentIndex(max(0, min(_saved_idx, _mod_count - 1)))
        self._adv_auto_naming_idx.setFixedWidth(90)
        self._adv_auto_naming_idx.setToolTip("勾选片头/片尾时自动填写哪个命名模块")
        r_an_idx.addWidget(self._adv_auto_naming_idx)
        r_an_idx.addStretch()
        g8_l.addLayout(r_an_idx)

        r_an_op = QHBoxLayout()
        r_an_op.addWidget(QLabel("片头关键词:"))
        self._adv_auto_naming_opening = QLineEdit(str(cfg.get("adv_auto_naming_opening_kw", "片头")))
        self._adv_auto_naming_opening.setPlaceholderText("片头")
        self._adv_auto_naming_opening.setFixedWidth(120)
        r_an_op.addWidget(self._adv_auto_naming_opening)
        r_an_op.addWidget(QLabel("  片尾关键词:"))
        self._adv_auto_naming_ending = QLineEdit(str(cfg.get("adv_auto_naming_ending_kw", "数字人")))
        self._adv_auto_naming_ending.setPlaceholderText("数字人")
        self._adv_auto_naming_ending.setFixedWidth(120)
        r_an_op.addWidget(self._adv_auto_naming_ending)
        r_an_op.addStretch()
        g8_l.addLayout(r_an_op)

        r_an_pri = QHBoxLayout()
        r_an_pri.addWidget(QLabel("同时勾选时优先:"))
        self._adv_auto_naming_priority = QComboBox()
        self._adv_auto_naming_priority.addItems(["片头优先", "片尾优先"])
        self._adv_auto_naming_priority.setCurrentText(str(cfg.get("adv_auto_naming_priority", "片头优先")))
        self._adv_auto_naming_priority.setFixedWidth(120)
        r_an_pri.addWidget(self._adv_auto_naming_priority)
        r_an_pri.addStretch()
        g8_l.addLayout(r_an_pri)

        # ★ 路径关键词识别（独立开关）
        _sep = QLabel("── 路径关键词识别 ──")
        _sep.setAlignment(Qt.AlignCenter)
        _sep.setStyleSheet("color: #888; font-size: 10px; margin-top: 4px;")
        g8_l.addWidget(_sep)

        self._adv_auto_naming_path_en = QCheckBox("启用路径关键词自动识别（独立于片头/片尾开关）")
        self._adv_auto_naming_path_en.setChecked(cfg.get("adv_auto_naming_path_enabled", False))
        self._adv_auto_naming_path_en.setToolTip("开启后，片段路径最后一级目录名匹配关键词时，自动填写指定命名模块")
        g8_l.addWidget(self._adv_auto_naming_path_en)

        r_path_idx = QHBoxLayout()
        r_path_idx.addWidget(QLabel("路径关联命名模块:"))
        self._adv_auto_naming_path_idx = QComboBox()
        self._adv_auto_naming_path_idx.addItems([f"模块{i+1}" for i in range(_mod_count)])
        _saved_path_idx = int(cfg.get("adv_auto_naming_path_module_idx", 2)) - 1
        self._adv_auto_naming_path_idx.setCurrentIndex(max(0, min(_saved_path_idx, _mod_count - 1)))
        self._adv_auto_naming_path_idx.setFixedWidth(90)
        self._adv_auto_naming_path_idx.setToolTip("路径关键词匹配时写入哪个命名模块")
        r_path_idx.addWidget(self._adv_auto_naming_path_idx)
        r_path_idx.addWidget(QLabel("  无匹配默认值:"))
        self._adv_auto_naming_path_default = QLineEdit(str(cfg.get("adv_auto_naming_path_default", "精剪批量")))
        self._adv_auto_naming_path_default.setPlaceholderText("精剪批量")
        self._adv_auto_naming_path_default.setFixedWidth(100)
        self._adv_auto_naming_path_default.setToolTip("路径关键词全部不匹配时，自动填入此默认值")
        r_path_idx.addWidget(self._adv_auto_naming_path_default)
        r_path_idx.addStretch()
        g8_l.addLayout(r_path_idx)

        g8_l.addWidget(QLabel("路径关键词规则（每行一条，格式：关键词=命名值）:"))
        self._adv_auto_naming_path_rules = QTextEdit()
        self._adv_auto_naming_path_rules.setPlainText(str(cfg.get("adv_auto_naming_path_rules", "内拍=内拍批量")))
        self._adv_auto_naming_path_rules.setFixedHeight(60)
        self._adv_auto_naming_path_rules.setPlaceholderText("内拍=内拍批量\n外拍=外拍批量")
        self._adv_auto_naming_path_rules.setToolTip("当片段1路径的最后一级文件夹名包含关键词时，自动将指定模块设为对应值")
        g8_l.addWidget(self._adv_auto_naming_path_rules)

        _an_tip = QLabel("提示：上方片头/片尾功能和下方路径关键词功能各自独立，可分别开关。\n"
                         "路径关键词匹配第一条命中的规则；全部不匹配时填入默认值。")
        _an_tip.setWordWrap(True)
        _an_tip.setStyleSheet("color: #888; font-size: 10px;")
        g8_l.addWidget(_an_tip)
        lay.addWidget(g8)

        lay.addStretch()

        # 按钮行 — 放在滚动区外（固定在底部）
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(16, 6, 16, 0)
        btn_row.addStretch()
        btn_save = QPushButton("💾 保存")
        btn_save.setFixedHeight(30)
        btn_save.setStyleSheet("font-weight: bold;")
        def _do_save():
            cfg["adv_preview_cache_ttl"] = self._adv_preview_cache_ttl.value()
            cfg["adv_accel_threads_per_task"] = self._adv_accel_threads.value()
            # ★ x264 fallback 参数
            cfg["adv_x264_preset"] = self._adv_x264_preset.currentText()
            _tune_v = self._adv_x264_tune.currentText()
            cfg["adv_x264_tune"] = "" if _tune_v == "无" else _tune_v
            cfg["adv_x264_profile"] = self._adv_x264_profile.currentText()
            cfg["adv_x264_audio_bitrate"] = self._adv_x264_audio_br.currentText()
            self.accel_threads_per_task = self._adv_accel_threads.value()
            cfg["adv_preview_max_display"] = self._adv_preview_max_display.value()
            cfg["adv_eta_max_samples"] = self._adv_eta_max_samples.value()
            cfg["adv_log_retain_days"] = self._adv_log_days.value()
            cfg["adv_log_merge_simple"] = self._adv_log_merge.isChecked()
            ffmpeg_path = self._adv_ffmpeg_path.text().strip()
            if ffmpeg_path and os.path.exists(ffmpeg_path):
                cfg["adv_ffmpeg_path"] = ffmpeg_path
                self.nvidia.ffmpeg_path = ffmpeg_path
            else:
                cfg["adv_ffmpeg_path"] = ""
            cfg["adv_retry_count"] = self._adv_retry_count.value()

            # ★★★ 新增：保存 FFmpeg 临时目录配置 ★★★
            # 留空 = 使用系统默认；非空 = 验证存在（不存在则尝试创建）
            _tmpdir_input = self._adv_ffmpeg_tmpdir.text().strip()
            if _tmpdir_input:
                if not os.path.isdir(_tmpdir_input):
                    try:
                        os.makedirs(_tmpdir_input, exist_ok=True)
                        self.log(f"📁 已自动创建 FFmpeg 临时目录：{_tmpdir_input}")
                    except Exception as _e:
                        self.log(f"⚠️ FFmpeg 临时目录无效（保存为空，回退默认）：{_tmpdir_input} → {_e}")
                        _tmpdir_input = ""
            cfg["adv_ffmpeg_tmpdir"] = _tmpdir_input

            # ★★★ 新增：保存素材缓存目录配置 + 即时生效 ★★★
            # 留空 = 使用 SmartAssetFetcher 默认（软件目录下的 temp_assets）
            # 非空 = 验证存在（不存在则尝试创建），并直接覆盖 self.fetcher.cache_dir 立即生效
            _cache_input = self._adv_asset_cache_dir.text().strip()
            if _cache_input:
                if not os.path.isdir(_cache_input):
                    try:
                        os.makedirs(_cache_input, exist_ok=True)
                        self.log(f"📁 已自动创建素材缓存目录：{_cache_input}")
                    except Exception as _e:
                        self.log(f"⚠️ 素材缓存目录无效（保存为空，回退默认）：{_cache_input} → {_e}")
                        _cache_input = ""
            cfg["adv_asset_cache_dir"] = _cache_input
            # 即时生效：覆盖 fetcher 的 cache_dir，无需重启
            try:
                if hasattr(self, 'fetcher') and self.fetcher is not None:
                    if _cache_input:
                        self.fetcher.cache_dir = _cache_input
                        self.log(f"📦 素材缓存目录已切换：{_cache_input}")
                    else:
                        # 恢复默认 → 重置为软件目录下的 temp_assets
                        # （get_exe_dir 已通过文件顶部 from _core_engine import * 全局可用）
                        _default_cache = os.path.join(get_exe_dir(), "temp_assets")
                        if not os.path.exists(_default_cache):
                            try: os.makedirs(_default_cache, exist_ok=True)
                            except Exception: pass
                        self.fetcher.cache_dir = _default_cache
                        self.log(f"📦 素材缓存目录已恢复默认：{_default_cache}")
            except Exception as _e:
                self.log(f"⚠️ 素材缓存目录切换失败：{_e}")
            cfg["adv_bgm_mix_mode"] = "mix" if self._adv_bgm_mix.isChecked() else "replace"
            cfg["adv_variant_keep_source_on_failure"] = self._adv_variant_keep_source.isChecked()
            cfg["adv_preview_with_variant"] = self._adv_preview_with_variant.isChecked()
            cfg["adv_variant_custom_bitrate"] = self._adv_variant_custom_bitrate.isChecked()
            cfg["adv_variant_br_min"] = self._adv_variant_br_min.value()
            cfg["adv_variant_br_max"] = self._adv_variant_br_max.value()
            cfg["adv_auto_resize_cols"] = self._adv_auto_resize_cols.isChecked()
            cfg["adv_eta_show_queue_total"] = self._adv_eta_show_total.isChecked()
            cfg["adv_clear_queue_auto_save"] = self._adv_clear_queue_auto_save.isChecked()
            cfg["adv_child_follow_close"] = self._adv_child_follow_close.isChecked()
            cfg["adv_module_history_max"] = self._adv_module_history_max.value()
            cfg["adv_history_retain_days"] = self._adv_history_days.value()
            # ★ #8 命名模块自动关联
            cfg["adv_auto_naming_enabled"] = self._adv_auto_naming_en.isChecked()
            cfg["adv_auto_naming_module_idx"] = self._adv_auto_naming_idx.currentIndex() + 1
            cfg["adv_auto_naming_opening_kw"] = self._adv_auto_naming_opening.text().strip() or "片头"
            cfg["adv_auto_naming_ending_kw"] = self._adv_auto_naming_ending.text().strip() or "数字人"
            cfg["adv_auto_naming_priority"] = self._adv_auto_naming_priority.currentText()
            cfg["adv_auto_naming_path_rules"] = self._adv_auto_naming_path_rules.toPlainText().strip()
            cfg["adv_auto_naming_path_module_idx"] = self._adv_auto_naming_path_idx.currentIndex() + 1
            cfg["adv_auto_naming_path_enabled"] = self._adv_auto_naming_path_en.isChecked()
            cfg["adv_auto_naming_path_default"] = self._adv_auto_naming_path_default.text().strip() or "精剪批量"
            # 立即按新上限裁剪现有历史
            try:
                _max = int(cfg["adv_module_history_max"])
                for _i, _h in list(self.module_history.items()):
                    if isinstance(_h, list) and len(_h) > _max:
                        self.module_history[_i] = _h[-_max:]
            except Exception:
                pass
            # ★ 直接更新 handler 的 backupCount，避免重复打印初始化消息
            try:
                _new_days = int(cfg.get("adv_log_retain_days", 30))
                import logging as _logging
                _vlog = _logging.getLogger("VideoMerger")
                for _h in _vlog.handlers:
                    if hasattr(_h, 'backupCount'):
                        _h.backupCount = _new_days
            except Exception:
                pass
            self.cfg.save_settings()
            self.log("⚙️ 高级设置已保存")
            # ★ 立即刷新队列显示，让"预估(条)/预估(总)"切换、列宽等设置即时生效
            #   否则只有下一次队列状态变化才会按新配置重绘
            try:
                self.upd_q_disp()
            except Exception:
                pass
            dlg.accept()
        btn_save.clicked.connect(_do_save)
        btn_cancel = QPushButton("取消")
        btn_cancel.setFixedHeight(30)
        btn_cancel.setProperty("cssClass", "secondary")
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_cancel)
        outer.addLayout(btn_row)

        # 自适应高度：按内容撑开，不超过屏幕88%
        dlg.adjustSize()
        dlg.exec()

    # ============================================================
    #  #7 智能 ETA 学习系统
    # ============================================================
    def _eta_feature_key(self, task):
        """根据任务参数生成特征签名 → 同特征的任务速度相近

        ★ v2 算法要点 (B1/B2/B3 修复):
          - 加入版本号前缀 v2|  → 旧 v1 样本自动失效, 不污染新估算
          - 加入 GPU 模式维度   → rage/accel/mix 三档独立累积, 不混合
          - 加入参数强度桶     → speed 范围/zoom/blur/border 等按桶宽分组
          - 分段数量           → 多片段任务样本独立
        严格对齐 UI 的三档 GPU 模式: "GPU+CPU" / "GPU 加速" / "GPU 狂暴"
        """
        try:
            VER = "v2"  # ★ 保持 v2：非变体任务复用全部旧样本
                        #   变体任务靠 vkb/vcol/vgeo/vaud 后缀自然区分，不污染旧数据
            res = getattr(task, 'resolution', '1080x1920')
            # GPU 模式严格对齐 UI 三档
            _gpu_mode_str = getattr(task, 'gpu_mode', 'GPU+CPU') or 'GPU+CPU'
            if '狂暴' in _gpu_mode_str:
                gpu = 'rage'
            elif '加速' in _gpu_mode_str:
                gpu = 'accel'
            else:
                gpu = 'mix'  # GPU+CPU
            feats = []
            # 变速: 按范围宽度桶 (0.1 一桶)
            if getattr(task, 'speed_enabled', False):
                _sp_range = float(getattr(task, 'speed_max', 1.1)) - float(getattr(task, 'speed_min', 0.95))
                feats.append(f"sp{int(abs(_sp_range)*10)}")
            # 缩放: 按 20% 一桶
            if getattr(task, 'zoom_enabled', False):
                _zs = float(getattr(task, 'zoom_scale', 100))
                feats.append(f"zm{int(_zs // 20)}")
            # 模糊: 按 10 一桶
            if getattr(task, 'blur_enabled', False):
                _bs = int(getattr(task, 'blur_strength', 20))
                feats.append(f"bl{_bs // 10}")
            # 边框: 按 50 像素一桶
            if getattr(task, 'border_enabled', False):
                _bw = int(getattr(task, 'border_width', 5))
                feats.append(f"bd{_bw // 50}")
            # 网格: 按 200 像素一桶
            if getattr(task, 'grid_enabled', False):
                _gw = int(getattr(task, 'grid_w', 100))
                feats.append(f"gr{_gw // 200}")
            # 旋转: 只记录启用, 不细分角度 (角度对速度影响小)
            if getattr(task, 'rotation_enabled', False):
                feats.append("rot")
            # 抽帧: 按平均间隔桶 (10 一桶)
            if getattr(task, 'frame_drop_enabled', False):
                _dmin = int(getattr(task, 'frame_drop_min', 40))
                _dmax = int(getattr(task, 'frame_drop_max', 50))
                _davg = (_dmin + _dmax) // 2
                feats.append(f"dr{_davg // 10}")
            # 最大帧率: 按 15 一桶
            if getattr(task, 'fps_enabled', False):
                _fmax = int(getattr(task, 'fps_max', 30))
                feats.append(f"fp{_fmax // 15}")
            # 预编码: 按 2Mbps 一桶
            if getattr(task, 'preencode_enabled', False):
                _pbr = int(getattr(task, 'pre_bitrate', 8000))
                feats.append(f"pe{_pbr // 2000}")
            # 背景素材 (无参数强度)
            if getattr(task, 'bg_material_enabled', False):
                feats.append("bgm")
            # ★ 贴纸：按启用数量计（1~4个贴纸，逐帧 overlay 合成，性能差异大）
            _stk_en = getattr(task, 'sticker_enableds', [False]*4)
            _stk_dirs = getattr(task, 'sticker_dirs', ['']*4)
            _stk_count = sum(1 for e, d in zip(_stk_en, _stk_dirs) if e and d and os.path.isdir(d))
            if _stk_count > 0:
                feats.append(f"stk{_stk_count}")
            # ★ 片头/片尾：增加 concat 输入，影响处理时间
            if getattr(task, 'opening_enabled', False) and getattr(task, 'opening_path', ''):
                feats.append("opn")
            if getattr(task, 'ending_enabled', False) and getattr(task, 'ending_path', ''):
                feats.append("end")
            # ★ 变体增强特征（按性能影响分类聚合）
            #   kenburns 单独 → 4× 预放大性能差异大
            #   color 类 (eq/hue/noise/preset) → filter 简单，性能接近
            #   geo 类 (flip/trim/randcrop) → 非常轻量
            #   audio 类 (volume/pitch) → 仅音频，极轻量
            if getattr(task, 'variant_enabled', False):
                _v_flags = []
                if getattr(task, 'variant_kenburns_enabled', False):
                    _v_flags.append("vkb")  # Ken Burns 独立标签
                # 色彩类：任一启用即归一类
                if any(getattr(task, f, False) for f in
                       ('variant_eq_enabled','variant_hue_enabled',
                        'variant_noise_enabled','variant_preset_enabled')):
                    _v_flags.append("vcol")
                # 几何类：trim 因用 -ss/-t 几乎无开销，仅 randcrop/flip 算
                if any(getattr(task, f, False) for f in
                       ('variant_flip_enabled','variant_randcrop_enabled','variant_trim_enabled')):
                    _v_flags.append("vgeo")
                # 音频类
                if any(getattr(task, f, False) for f in
                       ('variant_volume_enabled','variant_pitch_enabled')):
                    _v_flags.append("vaud")
                feats.extend(_v_flags)
            # 分段数量
            seg_cnt = sum(1 for i in range(6) if getattr(task, f'video_{i}_enabled', False))
            return f"{VER}|{res}|{gpu}|seg{seg_cnt}|" + (",".join(sorted(feats)) if feats else "none")
        except Exception:
            return "v2|default"

    # ─────────────────────────────────────────────────────────────
    # #11 正则识别命名
    # ─────────────────────────────────────────────────────────────
    def _open_naming_regex(self, seg_idx):
        """打开正则识别命名弹窗，seg_idx 是视频片段序号 0~5"""
        path = self.vid_entries[seg_idx].text().strip() if hasattr(self, 'vid_entries') else ""
        current_rules = self._vid_naming_rules[seg_idx] if hasattr(self, '_vid_naming_rules') else {}
        module_names = self._get_naming_module_names()
        # ★ per-seg 启用集合：本片段独立勾选了哪些规则（按 rule_id）
        if not hasattr(self, '_vid_rule_enabled_sets') or len(self._vid_rule_enabled_sets) != 6:
            self._vid_rule_enabled_sets = [set() for _ in range(6)]
        _seg_enabled = self._vid_rule_enabled_sets[seg_idx]
        dlg = NamingRegexDialog(
            path, current_rules, module_names, parent=self,
            all_rule_sets=getattr(self, '_naming_rule_sets', []),
            shared_templates=getattr(self, "_auto_queue_shared_templates", []),
            private_templates=getattr(self, "_auto_queue_private_templates", [[] for _ in range(6)])[seg_idx],
            auto_queue_templates=None,
            auto_queue_enabled=(getattr(self, '_auto_queue_master_enabled_per_seg', [False]*6)[seg_idx]
                                if seg_idx < 6 else False),
            auto_naming_enabled=getattr(self, '_auto_naming_enabled', [False]*6)[seg_idx],
            seg_idx=seg_idx,
            enabled_rule_ids=_seg_enabled,
        )
        try:
            _ss = QApplication.instance().styleSheet()
            if _ss: dlg.setStyleSheet(_ss)
        except Exception: pass
        try: self._apply_dialog_theme(dlg)
        except Exception: pass
        if dlg.exec() == QDialog.Accepted:
            if dlg.result_rules is not None:
                self._vid_naming_rules[seg_idx] = dlg.result_rules
                self._vid_naming_enabled[seg_idx] = bool(dlg.result_rules)
                # ★ 修复：保存规则时不自动切换总开关复选框
                #   只静默更新内部状态，不触发 setChecked → 不触发互斥逻辑
                #   用户需要手动勾选总开关来激活自动命名/自动队列
                if dlg.result_rules and self._vid_naming_cbs[seg_idx].isChecked():
                    # 只在总开关已经是勾选状态时才立即应用规则
                    self._apply_naming_regex(seg_idx, self.vid_entries[seg_idx].text())
            if dlg.result_rule_sets is not None:
                self._naming_rule_sets = dlg.result_rule_sets
            # ★ per-seg 启用集合回写：只影响当前片段，其他片段不变
            if getattr(dlg, "result_enabled_rule_ids", None) is not None:
                # 清理孤儿 id（规则已被删除的）
                _valid_ids = {rs.get("rule_id") for rs in self._naming_rule_sets if rs.get("rule_id")}
                self._vid_rule_enabled_sets[seg_idx] = set(dlg.result_enabled_rule_ids) & _valid_ids
                # ★ 修复：规则可能被用户在对话框里删除 → 其他 5 个片段的启用集合
                #   里可能残留已删除规则的 rule_id，一并清理，避免孤儿积累
                for _other_i in range(6):
                    if _other_i == seg_idx: continue
                    if _other_i < len(self._vid_rule_enabled_sets):
                        self._vid_rule_enabled_sets[_other_i] = \
                            self._vid_rule_enabled_sets[_other_i] & _valid_ids
            # ★ 双层架构: 共享模板 + 当前片段私有模板写回
            if getattr(dlg, "result_shared_templates", None) is not None:
                self._auto_queue_shared_templates = dlg.result_shared_templates
            if getattr(dlg, "result_private_templates", None) is not None:
                if not hasattr(self, "_auto_queue_private_templates") or len(self._auto_queue_private_templates) != 6:
                    self._auto_queue_private_templates = [[] for _ in range(6)]
                self._auto_queue_private_templates[seg_idx] = dlg.result_private_templates
            # 主开关 per-seg
            if not hasattr(self, '_auto_queue_master_enabled_per_seg') or len(self._auto_queue_master_enabled_per_seg) != 6:
                self._auto_queue_master_enabled_per_seg = [False] * 6
            if dlg.result_auto_queue_enabled is not None:
                self._auto_queue_master_enabled_per_seg[seg_idx] = bool(dlg.result_auto_queue_enabled)
            # ★ 自动命名开关（per-seg 独立）
            if dlg.result_auto_naming_enabled is not None:
                self._auto_naming_enabled[seg_idx] = dlg.result_auto_naming_enabled
            # ★ 保存后日志提示
            self.log(f"✅ 片段{seg_idx+1} 命名规则与自动队列已保存")

    def _get_naming_module_names(self):
        """返回当前界面命名模块的名称列表：['主命名', '模块1', '模块2', ...]"""
        names = ["主命名"]
        try:
            n = len(self.module_comboboxes)
            names += [f"模块{j+1}" for j in range(n)]
        except Exception:
            names += [f"模块{j}" for j in range(1, 9)]
        return names

    def _apply_naming_regex(self, seg_idx, path):
        """路径变化回调：若该片段复选框勾选且有规则，自动填入命名模块
        ★ 优先使用多套规则集，回退到单条旧规则
        ★ 受总开关 + 自动命名开关双重控制
        ★ 规则库全局共享，但每个片段独立选择启用哪些规则（_vid_rule_enabled_sets）
        """
        if not hasattr(self, '_vid_naming_cbs'): return
        if seg_idx >= len(self._vid_naming_cbs): return
        # 总开关：片段右侧复选框
        if not self._vid_naming_cbs[seg_idx].isChecked(): return
        # 子开关：自动命名
        if not getattr(self, '_auto_naming_enabled', [False]*6)[seg_idx]: return
        module_names = self._get_naming_module_names()
        mapping = {}
        rule_sets = getattr(self, '_naming_rule_sets', [])
        # ★ 按本片段独立启用集合过滤规则
        _seg_sets = getattr(self, '_vid_rule_enabled_sets', None)
        if rule_sets and isinstance(_seg_sets, list) and seg_idx < len(_seg_sets):
            _enabled_ids = _seg_sets[seg_idx]
            # 构造带 enabled 字段的临时列表，供 apply_all_rule_sets 使用
            _filtered = []
            for _rs in rule_sets:
                _rid = _rs.get("rule_id")
                if _rid and _rid in _enabled_ids:
                    _copy_rs = dict(_rs)
                    _copy_rs["enabled"] = True
                    _filtered.append(_copy_rs)
            if _filtered:
                mapping = NamingRegexDialog.apply_all_rule_sets(path, _filtered, module_names)
        if not mapping:
            rules = self._vid_naming_rules[seg_idx] if hasattr(self, '_vid_naming_rules') else {}
            if rules:
                mapping = NamingRegexDialog.apply_rules(path, rules, module_names)
        if not mapping: return
        try:
            _CLEAR = getattr(NamingRegexDialog, "CLEAR_SENTINEL", "\x00__CLEAR__\x00")
            for mod_name, value in mapping.items():
                # ★ 清除 sentinel → 把目标输入框清空
                _is_clear = (value == _CLEAR)
                _write = "" if _is_clear else value
                if mod_name == "主命名":
                    # 主命名通常由模块拼接而来，原逻辑不直接清空；保持现状：
                    # 若某条规则显式把字段写入"主命名"，按原逻辑写入；清除信号对主命名忽略。
                    if _is_clear:
                        continue
                    if hasattr(self, 'nm_var'): self.nm_var.set(_write)
                    if hasattr(self, 'main_name_entry') and hasattr(self.main_name_entry, 'setCurrentText'):
                        self.main_name_entry.setCurrentText(_write)
                elif mod_name.startswith("模块"):
                    try:
                        idx = int(mod_name[2:]) - 1
                        if 0 <= idx < len(self.module_comboboxes):
                            self.module_comboboxes[idx].setCurrentText(_write)
                    except (ValueError, IndexError): pass
        except Exception: pass

    # ===== 双层架构辅助方法 =====
    def _migrate_legacy_templates(self, legacy_list, cfg):
        """把旧的单层模板池 + enabled_seg_sets 迁移成双层结构"""
        import copy as _cp, uuid as _uuid
        shared = []
        for t in legacy_list:
            if not isinstance(t, dict): continue
            t2 = _cp.deepcopy(t)
            t2["id"] = _uuid.uuid4().hex[:12]
            shared.append(t2)
        priv = [[] for _ in range(6)]
        try:
            sets_raw = cfg.get("auto_queue_enabled_seg_sets", [])
            for s_idx, s_list in enumerate(sets_raw):
                if s_idx >= 6: break
                for tpl_idx in (s_list if isinstance(s_list, (list, set, tuple)) else []):
                    if 0 <= tpl_idx < len(shared):
                        copy = _cp.deepcopy(shared[tpl_idx])
                        copy["id"] = _uuid.uuid4().hex[:12]
                        copy["source_id"] = shared[tpl_idx].get("id", "")
                        copy["name"] = f"片段{s_idx+1}-{shared[tpl_idx].get('name','未命名')}"
                        for i in range(6):
                            copy[f"seg{i}_enabled"] = "checked" if i == s_idx else "unchecked"
                        copy["enabled"] = True
                        priv[s_idx].append(copy)
        except Exception: pass
        return shared, priv

    def _sync_shared_template_to_all_segs(self, source_id, payload, exclude_seg=-1):
        if not source_id: return
        if not hasattr(self, "_auto_queue_private_templates"): return
        for s_idx in range(6):
            if s_idx == exclude_seg: continue
            for t in self._auto_queue_private_templates[s_idx]:
                if t.get("source_id") == source_id:
                    for k, v in payload.items():
                        t[k] = v

    def _cascade_delete_private_by_source(self, source_id, exclude_seg=-1):
        if not source_id: return
        if not hasattr(self, "_auto_queue_private_templates"): return
        for s_idx in range(6):
            if s_idx == exclude_seg: continue
            self._auto_queue_private_templates[s_idx] = [
                t for t in self._auto_queue_private_templates[s_idx]
                if t.get("source_id") != source_id
            ]

    def _build_seg_template_view(self, seg_idx):
        """★ [已弃用] 旧的单层模板视图构造, 保留以防其它代码引用
        把全局模板池克隆一份, 按当前片段的启用集合临时覆写每个模板的 enabled 字段
        """
        _all = getattr(self, '_auto_queue_templates', [])
        _sets = getattr(self, '_auto_queue_enabled_seg_sets', [set() for _ in range(6)])
        _enabled_idx = _sets[seg_idx] if 0 <= seg_idx < len(_sets) else set()
        view = []
        for i, t in enumerate(_all):
            if isinstance(t, dict):
                t2 = dict(t)
                t2["enabled"] = (i in _enabled_idx)
                view.append(t2)
        return view

    def _apply_seg_template_view(self, seg_idx, returned_templates):
        """★ 需求1 (v2): 把对话框返回的模板列表回写
        - 模板内容编辑 (新增/删除/重命名/规则修改) 写入全局池
        - enabled 勾选状态只更新当前片段的启用集合, 其它片段不受影响
        """
        if not isinstance(returned_templates, list):
            return
        # 1. 全局池整体替换为对话框返回值 (不带 enabled 字段, 因为它现在是片段属性)
        new_global = []
        new_enabled_set = set()
        for i, t in enumerate(returned_templates):
            if not isinstance(t, dict):
                continue
            t_clean = {k: v for k, v in t.items() if k != "enabled"}
            new_global.append(t_clean)
            if t.get("enabled"):
                new_enabled_set.add(i)
        self._auto_queue_templates = new_global

        # 2. 当前片段的启用集合直接覆盖
        if not hasattr(self, '_auto_queue_enabled_seg_sets') or len(self._auto_queue_enabled_seg_sets) != 6:
            self._auto_queue_enabled_seg_sets = [set() for _ in range(6)]
        if 0 <= seg_idx < 6:
            self._auto_queue_enabled_seg_sets[seg_idx] = new_enabled_set

        # 3. 其它片段的启用集合: 因为模板可能被新增/删除导致下标变化, 这里采用宽松策略 ——
        # 如果对话框只是修改了启用状态(模板数量没变), 其它片段保持不变;
        # 如果对话框新增/删除了模板, 其它片段的下标可能错乱, 这里做一次清理:
        # 把所有 >= len(new_global) 的下标剔除
        _max = len(new_global)
        for i in range(6):
            if i == seg_idx:
                continue
            self._auto_queue_enabled_seg_sets[i] = {
                idx for idx in self._auto_queue_enabled_seg_sets[i] if idx < _max
            }

    def _batch_create_queue_from_folders(self, folders, seg_idx=0):
        """★ 拖入文件夹自动按模板批量创建队列
        三态参数合并：checked=强制启用, unchecked=强制禁用, partial=读主界面
        """
        # ★ 双层架构: 直接读片段私有池
        _priv = getattr(self, '_auto_queue_private_templates', [[] for _ in range(6)])
        _pool = _priv[seg_idx] if 0 <= seg_idx < len(_priv) else []
        templates = [dict(_t) for _t in _pool if isinstance(_t, dict)]
        enabled_tpls = [t for t in templates if t.get("enabled")]
        if not enabled_tpls:
            self.log("⚠️ 没有勾选的自动队列模板，跳过批量创建"); return

        # ============ ★ 异常检测：拖入的源文件夹 ============
        _VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".flv", ".webm", ".ts", ".m4v", ".wmv", ".mpg", ".mpeg")
        anomaly_msgs = []
        valid_folders = []
        for folder in folders:
            if not os.path.isdir(folder):
                anomaly_msgs.append(f"   ⚠️ 路径无效或不是文件夹: {folder}")
                continue
            try:
                vids = [f for f in os.listdir(folder)
                        if os.path.isfile(os.path.join(folder, f))
                        and f.lower().endswith(_VIDEO_EXT)
                        and not f.startswith('.')]
            except Exception as _e:
                anomaly_msgs.append(f"   ⚠️ 文件夹无法访问: {os.path.basename(folder)} ({_e})")
                continue
            if not vids:
                anomaly_msgs.append(f"   ⚠️ 文件夹为空（无视频文件）: {os.path.basename(folder)}")
                continue
            valid_folders.append(folder)

        # ============ ★ 异常检测：其他片段已启用但文件夹为空 ============
        for _i in range(6):
            if _i == seg_idx: continue  # 当前拖入的片段单独处理
            if not self.vid_vars[_i].get(): continue  # 未启用
            _p = self.vid_entries[_i].get().strip()
            if not _p:
                anomaly_msgs.append(f"   ⚠️ 片段{_i+1} 已启用但路径为空")
                continue
            if not os.path.isdir(_p):
                anomaly_msgs.append(f"   ⚠️ 片段{_i+1} 路径无效: {_p}")
                continue
            try:
                _vs = [f for f in os.listdir(_p)
                       if os.path.isfile(os.path.join(_p, f))
                       and f.lower().endswith(_VIDEO_EXT)
                       and not f.startswith('.')]
                if not _vs:
                    anomaly_msgs.append(f"   ⚠️ 片段{_i+1} 文件夹为空: {os.path.basename(_p)}")
            except Exception as _e:
                anomaly_msgs.append(f"   ⚠️ 片段{_i+1} 文件夹无法访问: {_e}")

        # ============ ★ 异常检测：资源路径（片头/片尾/BGM/贴纸/背景素材） ============
        def _check_res(label, enabled_var, path_var, is_audio=False, is_image_or_video=False):
            if not enabled_var.get(): return
            _p = path_var.get().strip()
            if not _p:
                anomaly_msgs.append(f"   ⚠️ {label} 已启用但路径为空")
                return
            if not os.path.exists(_p):
                anomaly_msgs.append(f"   ⚠️ {label} 路径不存在: {_p}")
                return
            if os.path.isdir(_p):
                try:
                    if is_audio:
                        _exts = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma")
                    elif is_image_or_video:
                        _exts = _VIDEO_EXT + (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
                    else:
                        _exts = _VIDEO_EXT
                    _files = [f for f in os.listdir(_p)
                              if os.path.isfile(os.path.join(_p, f))
                              and f.lower().endswith(_exts)
                              and not f.startswith('.')]
                    if not _files:
                        anomaly_msgs.append(f"   ⚠️ {label} 文件夹为空: {os.path.basename(_p)}")
                except Exception as _e:
                    anomaly_msgs.append(f"   ⚠️ {label} 无法访问: {_e}")

        _check_res("片头", self.op_en, self.op_e)
        _check_res("片尾", self.ed_en, self.ed_e)
        _check_res("BGM", self.bgm_en, self.bgm_e, is_audio=True)
        for _i in range(4):
            _check_res(f"贴纸{_i+1}", self.st_vars[_i], self.st_es[_i], is_image_or_video=True)
        _check_res("背景素材", self.bg_mat_en, self.bg_mat_e, is_image_or_video=True)

        # ============ ★ 输出目录检测 ============
        _out = self.out_e.get().strip()
        if not _out:
            anomaly_msgs.append("   ⚠️ 输出目录为空")
        elif not os.path.isdir(_out):
            anomaly_msgs.append(f"   ⚠️ 输出目录不存在: {_out}")

        # ============ 输出异常日志 ============
        if anomaly_msgs:
            self.log(f"⚠️ === 自动队列创建：检测到 {len(anomaly_msgs)} 项异常 ===")
            for _m in anomaly_msgs:
                self.log(_m)
            self.log("⚠️ === 异常列表结束（任务仍会创建，请合成前确认） ===")

        if not valid_folders:
            self.log("❌ 没有有效的源文件夹，已取消创建")
            return

        module_names = self._get_naming_module_names()
        # ★ 按拖入片段(seg_idx)独立启用集合过滤规则，确保跨片段不串扰
        _all_rule_sets = getattr(self, '_naming_rule_sets', [])
        _seg_sets = getattr(self, '_vid_rule_enabled_sets', None)
        if _all_rule_sets and isinstance(_seg_sets, list) and seg_idx < len(_seg_sets):
            _enabled_ids = _seg_sets[seg_idx]
            rule_sets = []
            for _rs in _all_rule_sets:
                _rid = _rs.get("rule_id")
                if _rid and _rid in _enabled_ids:
                    _copy_rs = dict(_rs)
                    _copy_rs["enabled"] = True
                    rule_sets.append(_copy_rs)
        else:
            rule_sets = []
        created = 0

        for folder in valid_folders:
            for tpl in enabled_tpls:
                try:
                    t = VideoMergeTask()
                    t.task_id = str(uuid.uuid4())[:8]

                    # ★ 拖入的片段
                    for i in range(6):
                        if i == seg_idx:
                            t.video_enabled[i] = True
                            t.video_segments[i] = folder
                        else:
                            # ★ 读取模板中的片段启用三态
                            _seg_state = tpl.get(f"seg{i}_enabled", "partial")
                            if _seg_state == "checked":
                                t.video_enabled[i] = True
                            elif _seg_state == "unchecked":
                                t.video_enabled[i] = False
                            else:  # partial → 跟随主界面
                                t.video_enabled[i] = self.vid_vars[i].get()
                            t.video_segments[i] = self.vid_entries[i].get().strip()

                    # ★ 三态合并函数
                    def _tri(key, ui_val):
                        s = tpl.get(key, "partial")
                        if s == "checked": return True
                        if s == "unchecked": return False
                        return ui_val

                    def _tri_val(key, ui_val, cast=str):
                        v = tpl.get(key, "")
                        if v == "" or v is None: return ui_val
                        try: return cast(v)
                        except Exception: return ui_val

                    # ★ 路径字段合并规则:
                    #   只有当对应的复选框为 "checked" (强制启用) 且路径非空时, 才覆盖主界面路径
                    #   partial (跟随主界面) 或 unchecked (强制禁用) 时, 即使路径框有值也不覆盖
                    #   为空(无论复选框状态) 一律使用主界面路径
                    def _tri_path(path_key, enabled_key, ui_val):
                        v = tpl.get(path_key, "")
                        if not (isinstance(v, str) and v.strip()):
                            return ui_val  # 模板路径空 → 用主界面
                        _en_state = tpl.get(enabled_key, "partial")
                        if _en_state != "checked":
                            return ui_val  # 复选框非强制启用 → 不覆盖, 用主界面
                        return v.strip()  # checked + 非空 → 覆盖

                    # 资源配置
                    t.opening_enabled = _tri("opening_enabled", self.op_en.get())
                    t.opening_path = _tri_path("opening_path", "opening_enabled", self.op_e.get().strip())
                    t.opening_mode = self.op_mode.get()
                    t.ending_enabled = _tri("ending_enabled", self.ed_en.get())
                    t.ending_path = _tri_path("ending_path", "ending_enabled", self.ed_e.get().strip())
                    t.ending_mode = self.ed_mode.get()
                    t.bgm_enabled = _tri("bgm_enabled", self.bgm_en.get())
                    t.bgm_path = _tri_path("bgm_path", "bgm_enabled", self.bgm_e.get().strip())
                    t.bgm_mode = self.bgm_mode.get()
                    t.bgm_volume_db = _tri_val("bgm_volume_db", float(self.bgm_db_var.get() or 0), float)
                    t.bgm_mix_mode = self.cfg.config.get("adv_bgm_mix_mode", "mix")
                    for i in range(4):
                        t.sticker_enableds[i] = _tri(f"sticker{i}_enabled", self.st_vars[i].get())
                        t.sticker_dirs[i] = _tri_path(f"sticker{i}_path", f"sticker{i}_enabled", self.st_es[i].get().strip())
                        t.sticker_modes[i] = self.st_modes[i].get()
                        t.sticker_alphas[i] = max(0.0, min(1.0, _tri_val(f"sticker{i}_alpha", float(self.st_alpha_vars[i].get()), float)))  # ★ 钳制 0-1
                    t.bg_material_enabled = _tri("bg_material_enabled", self.bg_mat_en.get())
                    t.bg_material_path = _tri_path("bg_material_path", "bg_material_enabled", self.bg_mat_e.get().strip())
                    t.bg_material_mode = self.bg_mat_mode.get()

                    # 主界面参数（始终读主界面）
                    t.output_dir = self.out_e.get().strip()
                    t.combine_mode = self.cm_var.get()
                    t.output_resolution = self.res_var.get()
                    t.bitrate_min = f"{self.br_min.get().strip() or '4000'}k"
                    t.bitrate_max = f"{self.br_max.get().strip() or '6000'}k"
                    t.use_nvidia = self.nv_var.get() and self.nvidia.is_supported
                    _gpu_mode_raw = self.gpu_mode_var.get() if hasattr(self, 'gpu_mode_var') else "GPU+CPU"
                    t.gpu_rage_mode = (_gpu_mode_raw == "GPU 狂暴")
                    t.gpu_mode = _gpu_mode_raw if _gpu_mode_raw in ("GPU+CPU", "GPU 加速", "GPU 狂暴") else "GPU+CPU"
                    try:
                        import os as _os_cpu2
                        t.cpu_core_count = _os_cpu2.cpu_count() or 8
                    except Exception:
                        t.cpu_core_count = 8
                    try: t.thread_count = max(1, int(self.th_var.get()))
                    except Exception: t.thread_count = 1
                    try: t.output_count = max(1, int(self.cnt_var.get()))
                    except Exception: t.output_count = 1
                    if hasattr(self, '_preset_color_tag') and self._preset_color_tag:
                        t.color_tag = self._preset_color_tag

                    # 视频处理参数（三态）
                    t.speed_enabled = _tri("speed_en", self.sp_en.get())
                    t.speed_min = max(0.5, min(2.0, _tri_val("sp_min", float(self.sp_min.get() or 0.95), float)))  # ★ H1
                    t.speed_max = max(0.5, min(2.0, _tri_val("sp_max", float(self.sp_max.get() or 1.1), float)))  # ★ H1
                    t.speed_pitch_keep = _tri("sp_pitch", self.sp_keep.get())
                    t.preencode_enabled = _tri("pre_en", self.pre_en.get())
                    t.preencode_bitrate = f"{_tri_val('pre_br', self.pre_br_var.get().strip() or '6000', str).replace('k','')}k"
                    t.frame_drop_enabled = _tri("dr_en", self.dr_en.get())
                    t.frame_drop_min = max(2, min(9999, _tri_val("dr_min", int(self.dr_min.get() or 40), int)))  # ★ 钳制 2-9999
                    t.frame_drop_max = max(2, min(9999, _tri_val("dr_max", int(self.dr_max.get() or 50), int)))  # ★ 钳制 2-9999
                    t.fps_enabled = _tri("fp_en", self.fp_en.get())
                    t.fps_min = _tri_val("fp_min", int(self.fp_min.get() or 25), int)
                    t.fps_max = _tri_val("fp_max", int(self.fp_max.get() or 40), int)
                    t.zoom_enabled = _tri("zoom_en", self.zm_en.get())
                    t.zoom_scale = max(10.0, min(500.0, _tri_val("zoom_sc", float(self.zm_sc.get() or 100), float)))  # ★ G5: 钳制 10%-500%
                    t.blur_enabled = _tri("blur_en", self.blur_en.get())
                    t.blur_strength = max(1, min(100, _tri_val("blur_str", int(self.blur_str.get() or 20), int)))  # ★ G4: 钳制 1-100
                    t.rotation_enabled = _tri("rot_en", self.rot_en.get())
                    t.rotation_angle = _tri_val("rot_ang", float(self.rot_ang.get() or 0), float)
                    t.border_enabled = _tri("bd_en", self.bd_en.get())
                    t.border_color = self.bd_color
                    t.border_random_color = _tri("bd_rand", self.bd_rand.get() if hasattr(self, 'bd_rand') else False)
                    t.border_alpha = _tri_val("bd_a", float(self.bd_a.get() or 1.0), float)
                    t.border_width = _tri_val("bd_w", int(self.bd_w.get() or 20), int)
                    t.border_style = self.bd_s.get()
                    t.grid_enabled = _tri("gr_en", self.gr_en.get())
                    t.grid_color = self.gr_color
                    t.grid_random_color = _tri("gr_rand", self.gr_rand.get() if hasattr(self, 'gr_rand') else False)
                    t.grid_alpha = _tri_val("gr_a", float(self.gr_a.get() or 0.5), float)
                    t.grid_w = _tri_val("gr_w", int(self.gr_w.get() or 100), int)
                    t.grid_h = _tri_val("gr_h", int(self.gr_h.get() or 100), int)
                    t.grid_thickness = _tri_val("gr_th", int(self.gr_th.get() or 2), int)

                    # 🎨 变体增强字段（先从主界面 UI 读基础值）
                    self._read_variant_ui_to_task(t)
                    # 然后按模板的三态覆盖（与其它参数相同的语义）
                    t.variant_enabled = _tri("variant_enabled", t.variant_enabled)
                    # bool 字段（11 个：10 个子滤镜开关 + flip_random_chance）
                    _variant_bool_keys = [
                        "variant_eq_enabled", "variant_hue_enabled", "variant_flip_enabled",
                        "variant_noise_enabled", "variant_preset_enabled",
                        "variant_kenburns_enabled", "variant_trim_enabled",
                        "variant_randcrop_enabled", "variant_volume_enabled", "variant_pitch_enabled",
                        "variant_flip_random_chance",
                    ]
                    for _bk in _variant_bool_keys:
                        setattr(t, _bk, _tri(_bk, getattr(t, _bk, False)))
                    # 数值字段（float / int）
                    _variant_float_keys = [
                        "variant_eq_bright_min","variant_eq_bright_max",
                        "variant_eq_cont_min","variant_eq_cont_max",
                        "variant_eq_sat_min","variant_eq_sat_max",
                        "variant_eq_gamma_min","variant_eq_gamma_max",
                        "variant_eq_opa_min","variant_eq_opa_max",
                        "variant_hue_min","variant_hue_max",
                        "variant_hue_opa_min","variant_hue_opa_max",
                        "variant_noise_opa_min","variant_noise_opa_max",
                        "variant_preset_opa_min","variant_preset_opa_max",
                        "variant_kenburns_scale_min","variant_kenburns_scale_max",
                        "variant_trim_head_min","variant_trim_head_max",
                        "variant_trim_tail_min","variant_trim_tail_max",
                        "variant_randcrop_min","variant_randcrop_max",
                        "variant_vol_min","variant_vol_max",
                        "variant_pitch_min","variant_pitch_max",
                    ]
                    for _fk in _variant_float_keys:
                        setattr(t, _fk, _tri_val(_fk, getattr(t, _fk, 0.0), float))
                    _variant_int_keys = ["variant_noise_min", "variant_noise_max"]
                    for _ik in _variant_int_keys:
                        setattr(t, _ik, _tri_val(_ik, getattr(t, _ik, 0), int))
                    # 枚举下拉字段（空串=跟随主界面）
                    _flip_m = tpl.get("variant_flip_mode", "")
                    if _flip_m:
                        t.variant_flip_mode = _flip_m
                    _kb_m = tpl.get("variant_kenburns_dir", "")
                    if _kb_m:
                        t.variant_kenburns_dir = _kb_m
                    _enc_m = tpl.get("variant_nvenc_with_blend_mode", "")
                    if _enc_m:
                        t.variant_nvenc_with_blend_mode = _enc_m
                    # 列表字段：预设列表。空列表=跟随主界面；非空=覆盖
                    _preset_list_tpl = tpl.get("variant_preset_list", None)
                    if isinstance(_preset_list_tpl, list) and len(_preset_list_tpl) > 0:
                        t.variant_preset_list = list(_preset_list_tpl)

                    # ★ 命名（应用高级设置的命名模块自动关联）
                    # 1. 读取当前 UI 模块值作为基础
                    _mod_values = {}
                    for _mi, _combo in enumerate(self.module_comboboxes):
                        _mod_values[_mi] = _combo.currentText().strip()
                    
                    # 2. 应用高级设置的命名关联（片头/片尾关键词 + 路径关键词）
                    _naming_overrides = self._compute_task_naming(
                        task_opening_enabled=t.opening_enabled,
                        task_ending_enabled=t.ending_enabled,
                        seg_path=folder
                    )
                    for _oi, _ov in _naming_overrides.items():
                        _mod_values[_oi] = _ov
                    
                    # 3. 应用正则规则覆盖
                    if rule_sets:
                        mapping = NamingRegexDialog.apply_all_rule_sets(folder, rule_sets, module_names)
                        if mapping:
                            _CLEAR = getattr(NamingRegexDialog, "CLEAR_SENTINEL", "\x00__CLEAR__\x00")
                            for _mn, _mv in mapping.items():
                                if _mn == "主命名":
                                    pass  # 主命名由模块组合生成，不单独覆盖
                                elif _mn.startswith("模块"):
                                    try:
                                        _ri = int(_mn[2:]) - 1
                                        # ★ CLEAR sentinel → 清空该模块（空串）
                                        _mod_values[_ri] = "" if _mv == _CLEAR else _mv
                                    except (ValueError, IndexError):
                                        pass
                    
                    # 4. 用分隔符拼接模块值
                    _sep = self.separator_var.get() if hasattr(self, 'separator_var') else "_"
                    _parts = [v for _, v in sorted(_mod_values.items()) if v]
                    t.output_name = _sep.join(_parts) if _parts else "output"
                    
                    if t.output_name == "output":
                        t.output_name = os.path.basename(folder.rstrip("/\\"))
                    if tpl.get("append_tpl_name", False) and len(enabled_tpls) > 1:
                        t.output_name = f"{t.output_name}_{tpl.get('name', '')}"

                    if hasattr(self, '_vid_naming_rules'):
                        rules = {}
                        for i in range(6):
                            r = self._vid_naming_rules[i]
                            if r: rules[f"seg_{i}"] = r
                        t.naming_regex_rules = rules

                    self.prepare_combinations(t, silent=True)
                    self.task_queue.append(t)
                    created += 1
                except Exception as e:
                    self.log(f"❌ 自动创建队列失败 [{os.path.basename(folder)}]: {e}")

        if created > 0:
            self.save_queue_to_disk()
            self.upd_q_disp()
            _suffix = f"，⚠️ {len(anomaly_msgs)} 项异常待确认" if anomaly_msgs else ""
            self.log(f"✅ 自动创建 {created} 个队列任务（{len(valid_folders)} 个文件夹 × {len(enabled_tpls)} 个模板）{_suffix}")

    def _eta_load_db(self):
        """加载 ETA 学习数据库"""
        if hasattr(self, '_eta_db_cache'):
            return self._eta_db_cache
        try:
            path = get_app_data_path("effect_speed_db.json")
            if os.path.exists(path):
                with open(path, 'r', encoding='utf-8') as f:
                    db = json.load(f)
                self._eta_db_cache = db
            else:
                self._eta_db_cache = {}
        except Exception:
            self._eta_db_cache = {}
        return self._eta_db_cache

    def _eta_save_db(self):
        try:
            path = get_app_data_path("effect_speed_db.json")
            tmp = path + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self._eta_db_cache, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            logger.warning(f"ETA DB 写入失败: {e}")

    def _eta_record_sample(self, task, elapsed_sec, out_path):
        """记录一次合成耗时样本 — ★ 带时间戳，与保留天数和样本数联动"""
        import time as _time
        db = self._eta_load_db()
        key = self._eta_feature_key(task)
        bucket = db.get(key, {"samples": [], "avg": 0.0, "count": 0})
        samples = bucket.get("samples", [])
        # ★ 兼容旧格式：纯数字 → 带时间戳
        if samples and not isinstance(samples[0], dict):
            samples = [{"t": _time.time(), "v": s} for s in samples]
        now = _time.time()
        samples.append({"t": now, "v": round(elapsed_sec, 2)})
        # ★ 按保留天数 + 最大样本数裁剪
        retain_days = int(self.cfg.config.get("adv_history_retain_days", 30))
        max_samples = int(self.cfg.config.get("adv_eta_max_samples", 100))
        cutoff = now - retain_days * 86400
        fresh = [s for s in samples if s["t"] >= cutoff]
        stale = [s for s in samples if s["t"] < cutoff]
        if len(fresh) >= max_samples:
            samples = sorted(fresh, key=lambda s: s["t"])[-max_samples:]
        elif len(fresh) < max_samples and stale:
            need = max_samples - len(fresh)
            samples = sorted(stale, key=lambda s: s["t"])[-need:] + fresh
        else:
            samples = fresh
        # 计算移动平均（剔除最高最低各 10%）
        values = [s["v"] for s in samples]
        if len(values) >= 5:
            sorted_v = sorted(values)
            trim = max(1, len(sorted_v) // 10)
            trimmed = sorted_v[trim:-trim] if len(sorted_v) >= 2*trim + 1 else sorted_v
            avg = sum(trimmed) / len(trimmed)
        else:
            avg = sum(values) / len(values) if values else 0
        db[key] = {"samples": samples, "avg": round(avg, 2), "count": bucket.get("count", 0) + 1}
        self._eta_db_cache = db
        if db[key]["count"] % 5 == 1:
            self._eta_save_db()

    def _eta_estimate(self, task):
        """估算单个任务的合成时长(秒)。无数据时返回 None"""
        db = self._eta_load_db()
        key = self._eta_feature_key(task)
        if key in db and db[key].get("count", 0) >= 2:
            return db[key].get("avg", None)
        try:
            res = getattr(task, 'resolution', '1080x1920')
            # ★ v3: 回退匹配必须带 v3| 前缀, 避免拿到旧版本样本
            _prefix = f"v3|{res}"
            matches = [v.get("avg", 0) for k, v in db.items()
                       if k.startswith(_prefix) and v.get("avg", 0) > 0]
            if matches:
                return sum(matches) / len(matches)
        except Exception:
            pass
        return None

    def _open_video_variant_tools(self):
        """打开视频变体增强工具子窗口"""
        # ★ 权限检查：半年版以下禁用
        if not getattr(self, '_has_pro_features', True):
            QMessageBox.information(self, "功能升级提示",
                f"🔒 此功能需要「半年版」或以上套餐才能使用。\n\n"
                f"您当前的授权时长为 {getattr(self, '_original_days', 0)} 天，需要 180 天及以上。\n\n"
                f"请升级套餐后重新登录即可解锁。")
            return
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        if hasattr(self, '_variant_window') and self._variant_window is not None:
            try:
                if self._variant_window.isVisible():
                    self._variant_window.activateWindow()
                    self._variant_window.raise_()
                    return
            except RuntimeError:
                self._variant_window = None
        try:
            from video_variant_tools import VideoVariantToolsWindow
            self._variant_window = VideoVariantToolsWindow(parent_mode=True)
            self._variant_window.setWindowTitle("视频变体增强工具")
            self._variant_window.show()
            QTimer.singleShot(0, lambda: self._apply_dialog_theme(self._variant_window))
        except ImportError as e:
            QMessageBox.critical(
                self, "模块缺失",
                f"video_variant_tools 模块未找到：\n{e}\n\n"
                "请确认 video_variant_tools.py 或对应 .pyd 已部署在程序目录。"
            )
        except Exception as e:
            QMessageBox.critical(self, "启动失败", f"变体工具启动异常：{e}")

    def _open_video_rotator(self):
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        """★ 打开视频批量旋转工具（子窗口,关闭主窗口时自动关闭）"""
        # 避免重复打开
        if hasattr(self, '_rotator_window') and self._rotator_window is not None:
            try:
                if self._rotator_window.isVisible():
                    self._rotator_window.activateWindow()
                    self._rotator_window.raise_()
                    return
            except RuntimeError:
                pass  # 窗口已被销毁
        
        try:
            from video_rotator import MainWindow as RotatorWindow
            self._rotator_window = RotatorWindow(parent_mode=True)
            self._rotator_window.setWindowTitle("视频批量旋转工具")
            self._rotator_window.show()
            # ★ show() 之后延迟设置标题栏（HWND 此时才确保有效）
            QTimer.singleShot(0, lambda: self._apply_dialog_theme(self._rotator_window))
        except ImportError as e:
            messagebox.showerror("导入失败", f"无法加载旋转工具模块：{e}\n\n请确保 video_rotator.py 在程序目录下。")
        except Exception as e:
            messagebox.showerror("启动失败", f"旋转工具启动异常：{e}")

    def _open_voice_clone(self):
        """★ 打开 VoiceClone Pro 语音克隆工具（子窗口）"""
        # ★ 权限检查：半年版以下禁用
        if not getattr(self, '_has_pro_features', True):
            QMessageBox.information(self, "功能升级提示",
                f"🔒 此功能需要「半年版」或以上套餐才能使用。\n\n"
                f"您当前的授权时长为 {getattr(self, '_original_days', 0)} 天，需要 180 天及以上。\n\n"
                f"请升级套餐后重新登录即可解锁。")
            return
        if hasattr(self, '_voice_clone_window') and self._voice_clone_window is not None:
            try:
                if self._voice_clone_window.isVisible():
                    self._voice_clone_window.activateWindow()
                    self._voice_clone_window.raise_()
                    return
            except RuntimeError:
                self._voice_clone_window = None
        try:
            # ★ 暂时屏蔽所有警告，防止 torch CUDA 警告干扰
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                from voice_clone_tool import VoiceCloneWindow
            self._voice_clone_window = VoiceCloneWindow(parent_mode=True)
            self._voice_clone_window.set_log_fn(self.log)
            self._voice_clone_window.setWindowTitle("VoiceClone Pro 语音克隆")
            self._voice_clone_window.show()
            QTimer.singleShot(0, lambda: self._apply_dialog_theme(self._voice_clone_window))
        except ImportError as e:
            messagebox.showerror("导入失败", f"无法加载语音克隆模块：{e}\n\n请确保 voice_clone_tool.py 在程序目录下。")
        except Exception as e:
            messagebox.showerror("启动失败", f"语音克隆工具启动异常：{e}")

    def _show_about_dialog(self):
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        """★ 关于对话框 — 显示软件信息"""
        dlg = QDialog(self)
        dlg.setWindowTitle("关于 VideoMergerPro")
        dlg.setFixedSize(420, 320)
        try:
            self._apply_dialog_theme(dlg)
        except Exception:
            pass
        
        layout = QVBoxLayout(dlg)
        layout.setSpacing(12)
        layout.setContentsMargins(24, 20, 24, 20)
        
        # 标题
        title = QLabel("VideoMergerPro")
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # 版本号 — 从 build_version.json 读取 (多路径查找,兼容所有运行模式)
        ver_str = "开发版"
        try:
            _ver_search = []
            if hasattr(sys, '_MEIPASS'):
                _ver_search.append(os.path.join(sys._MEIPASS, "build_version.json"))
            try:
                _localappdata = os.environ.get("LOCALAPPDATA", "")
                if _localappdata:
                    _ver_search.append(os.path.join(_localappdata, "VideoMergerPro", "build_version.json"))
            except Exception:
                pass
            # Nuitka onefile: 数据文件解压到 __nuitka_binary_dir__
            if hasattr(sys, '__nuitka_binary_dir__'):
                _ver_search.append(os.path.join(sys.__nuitka_binary_dir__, "build_version.json"))
            _ver_search.append(os.path.join(get_exe_dir(), "build_version.json"))
            _ver_search.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_version.json"))
            _ver_search.append(os.path.join(os.path.dirname(sys.executable), "build_version.json"))
            _ver_search.append(os.path.join(os.getcwd(), "build_version.json"))
            for _vp in _ver_search:
                if _vp and os.path.exists(_vp):
                    with open(_vp, 'r', encoding='utf-8') as f:
                        _vd = json.load(f)
                    ver_str = f"v{_vd.get('major',1)}.{_vd.get('minor',0)}.{_vd.get('patch',0)}.{_vd.get('build',0)}"
                    break
        except Exception:
            pass
        
        ver_lbl = QLabel(f"版本: {ver_str}")
        ver_lbl.setStyleSheet("font-size: 13px; color: gray;")
        ver_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(ver_lbl)
        
        layout.addSpacing(8)
        
        # 读取 about.md 内容 (#1 多路径查找,兼容开发模式/Nuitka standalone/Nuitka onefile)
        about_text = "短视频批量合成工具\n\nPowered by FFmpeg + NVIDIA NVENC"
        try:
            _search_paths = []
            # PyInstaller
            if hasattr(sys, '_MEIPASS'):
                _search_paths.append(os.path.join(sys._MEIPASS, "about.md"))
            # Nuitka onefile: 数据文件解压到 %LOCALAPPDATA%/VideoMergerPro/
            try:
                _localappdata = os.environ.get("LOCALAPPDATA", "")
                if _localappdata:
                    _search_paths.append(os.path.join(_localappdata, "VideoMergerPro", "about.md"))
            except Exception:
                pass
            # Nuitka onefile: __nuitka_binary_dir__ 解压目录
            if hasattr(sys, '__nuitka_binary_dir__'):
                _search_paths.append(os.path.join(sys.__nuitka_binary_dir__, "about.md"))
            # exe 同目录 (Nuitka standalone / 开发模式)
            _search_paths.append(os.path.join(get_exe_dir(), "about.md"))
            # 当前 .py 文件同目录 (开发模式: python video_merger_core.py)
            _search_paths.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "about.md"))
            # sys.executable 同目录 (Nuitka standalone)
            _search_paths.append(os.path.join(os.path.dirname(sys.executable), "about.md"))
            # config/ 子目录
            _search_paths.append(os.path.join(get_exe_dir(), "config", "about.md"))
            # 工作目录 (兜底)
            _search_paths.append(os.path.join(os.getcwd(), "about.md"))
            try:
                _search_paths.append(get_resource_path("about.md"))
            except Exception:
                pass
            for _p in _search_paths:
                if _p and os.path.exists(_p):
                    with open(_p, 'r', encoding='utf-8') as f:
                        about_text = f.read()
                    break
        except Exception:
            pass
        
        info = QTextEdit()
        info.setReadOnly(True)
        info.setMarkdown(about_text)
        info.setStyleSheet("border: 1px solid #555; border-radius: 6px; padding: 8px;")
        layout.addWidget(info)
        
        # 关闭按钮
        close_btn = QPushButton("确定")
        close_btn.setFixedWidth(80)
        close_btn.clicked.connect(dlg.accept)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        dlg.exec()

    def _on_cache_mode_changed(self, text):
        """★ 缓存模式下拉框变更"""
        if hasattr(self, 'fetcher'):
            self.fetcher.cache_mode = text
            self.log(f"💾 缓存模式已切换为: {text}")

    def _on_theme_combo_changed(self, text):
        """底部主题下拉框变更时触发"""
        theme_key = self._theme_key_map.get(text)
        if theme_key and theme_key != self._current_theme:
            self._switch_theme(theme_key)

    def _switch_theme(self, theme_key):
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        """切换主题 — ★ 优化：减少同步阻塞，延迟非关键刷新"""
        self._current_theme = theme_key
        app = QApplication.instance()
        
        # 1. 设置样式表（这一步本身很快）
        if theme_key == "system":
            app.setStyleSheet("")
            from PySide6.QtWidgets import QStyleFactory
            app.setStyle(QStyleFactory.create("Fusion"))
            self._set_title_bar_dark(None)
            if hasattr(self, 'q_menu'):
                self.q_menu.setStyleSheet("")
        elif theme_key == "light":
            app.setStyleSheet(get_stylesheet_for_theme(theme_key))
            self._set_title_bar_dark(False)
            if hasattr(self, 'q_menu'):
                self.q_menu.setStyleSheet("QMenu::item { padding: 5px 20px 5px 12px; }")
        else:
            app.setStyleSheet(get_stylesheet_for_theme(theme_key))
            self._set_title_bar_dark(True)
            if hasattr(self, 'q_menu'):
                self.q_menu.setStyleSheet("QMenu::item { padding: 5px 20px 5px 12px; }")
        
        # 2. ★ 不需要手动 unpolish/polish — app.setStyleSheet 已自动触发全量重绘
        #    之前的 unpolish(self)+polish(self)+update() 会导致切换时明显卡顿
        
        # 3. ★ 延迟刷新 ComboBox 和队列（避免同步阻塞造成卡顿）
        QTimer.singleShot(0, self._deferred_theme_refresh)
        
        # 4. 更新菜单勾选状态（轻量操作，同步执行）
        for k, act in self._theme_actions.items():
            act.setChecked(k == theme_key)
        if hasattr(self, 'theme_combo'):
            label = self._theme_label_map.get(theme_key, "深色模式")
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentText(label)
            self.theme_combo.blockSignals(False)
        
        # 5. 保存主题偏好
        try:
            theme_cfg_path = get_app_data_path("theme_pref.json")
            with open(theme_cfg_path, 'w', encoding='utf-8') as f:
                json.dump({"theme": theme_key}, f)
        except Exception:
            pass
    
    def _deferred_theme_refresh(self):
        """★ 延迟执行的主题刷新：ComboBox hover 修复 + 队列颜色刷新 + 子窗口同步"""
        app = QApplication.instance()
        if not app:
            return
        # ComboBox 下拉视图修复 + hover 伪状态刷新
        # ★ 从"跟随系统"切回深色/浅色时，Fusion 样式对象被重建，
        #   仅 setItemDelegate 只能修复下拉列表项，QComboBox 本体的
        #   :hover 伪状态缓存不会自动失效，必须 unpolish/polish 才能生效。
        #   只针对 QComboBox（数量有限），不会造成全窗口 polish 的卡顿。
        try:
            from PySide6.QtWidgets import QStyledItemDelegate
            _style = app.style()
            for combo in self.findChildren(QComboBox):
                combo.setItemDelegate(QStyledItemDelegate(combo))
                _style.unpolish(combo)
                _style.polish(combo)
                combo.update()
        except Exception:
            pass
        # 刷新队列颜色（设标记防止 processEvents 重入）
        try:
            self._theme_refreshing = True
            self.upd_q_disp()
        except Exception:
            pass
        finally:
            self._theme_refreshing = False
        # ★ 同步所有已打开的子窗口（旋转工具 / 批量文件工具等）
        self._sync_child_windows_theme()
        # ★ 刷新颜色选择按钮的边框色（从深色 #565b5e 切到浅色 #c0c0c0 或反之）
        try:
            if hasattr(self, 'bd_btn') and hasattr(self, 'bd_color'):
                self.bd_btn.setStyleSheet(_color_btn_ss(self.bd_color))
            if hasattr(self, 'gr_btn') and hasattr(self, 'gr_color'):
                self.gr_btn.setStyleSheet(_color_btn_ss(self.gr_color))
        except Exception:
            pass

    def _set_title_bar_dark(self, dark=None, widget=None):
        """Windows 10/11: 设置标题栏深色/浅色模式（支持任意窗口）"""
        if sys.platform != 'win32':
            return
        try:
            from ctypes import windll, c_int, byref, sizeof
            target = widget or self
            hwnd = int(target.winId())
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            if dark is None:
                sys_theme = _detect_system_theme()
                value = c_int(1 if sys_theme == "dark" else 0)
            else:
                value = c_int(1 if dark else 0)
            windll.dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, byref(value), sizeof(value))
        except Exception:
            pass

    def _apply_dialog_theme(self, dlg):
        """给对话框应用当前主题的标题栏颜色"""
        theme = getattr(self, '_current_theme', 'dark')
        if theme == 'light':
            self._set_title_bar_dark(False, dlg)
        elif theme == 'dark':
            self._set_title_bar_dark(True, dlg)
        else:
            self._set_title_bar_dark(None, dlg)

    def _sync_child_windows_theme(self):
        """★ 主题切换时同步所有已打开的子窗口（标题栏 + 样式继承）
        策略：清空子窗口的窗口级样式表，让它们完全继承主程序的全局 app.setStyleSheet，
        保证颜色风格一致。然后递归 polish 所有控件 + 刷新标题栏。
        """
        app = QApplication.instance()
        if not app:
            return
        _child_attrs = ('_rotator_window', '_batch_tools_window', '_variant_window', '_voice_clone_window')
        for attr in _child_attrs:
            win = getattr(self, attr, None)
            if win is None:
                continue
            try:
                if not win.isVisible():
                    continue
            except RuntimeError:
                continue
            # 1. 清空窗口级样式表 → 让全局 app.setStyleSheet 生效
            win.setStyleSheet("")
            # 2. ★ 只刷新窗口本身（不逐个子控件 unpolish/polish，app.setStyleSheet 已自动传播）
            win.update()
            # 3. 刷新标题栏深色/浅色
            self._apply_dialog_theme(win)

    def eventFilter(self, obj, event):
        """全局事件过滤器：所有 QDialog 显示时自动设置标题栏颜色"""
        if event.type() == event.Type.Show and isinstance(obj, QDialog):
            QTimer.singleShot(0, lambda: self._apply_dialog_theme(obj))
        return super().eventFilter(obj, event)

    def _load_theme_pref(self):
        """加载保存的主题偏好"""
        try:
            theme_cfg_path = get_app_data_path("theme_pref.json")
            if os.path.exists(theme_cfg_path):
                with open(theme_cfg_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    theme_key = data.get("theme", "dark")
                    if theme_key in self._theme_actions:
                        self._switch_theme(theme_key)
                        return
        except Exception:
            pass

    def showEvent(self, event):
        """窗口首次显示时设置标题栏颜色（此时 HWND 一定有效）"""
        super().showEvent(event)
        if not getattr(self, '_show_event_done', False):
            self._show_event_done = True
            theme = getattr(self, '_current_theme', 'dark')
            if theme == 'light': self._set_title_bar_dark(False)
            elif theme == 'dark': self._set_title_bar_dark(True)
            else: self._set_title_bar_dark(None)
            # ★ 强制对线程 SpinBox 重新 polish，避免启动时未继承全局 QSS 边框样式
            try:
                if hasattr(self, '_th_sb') and self._th_sb is not None:
                    self._th_sb.style().unpolish(self._th_sb)
                    self._th_sb.style().polish(self._th_sb)
                    self._th_sb.update()
            except Exception:
                pass

    def _update_queue_sel_count(self):
        """★ 需求3: 实时更新任务队列下方的"已选 N / 共 M"提示"""
        try:
            if not hasattr(self, "_queue_sel_lbl") or self._queue_sel_lbl is None:
                return
            sel_n = len(self.qlb.selectedItems()) if hasattr(self, "qlb") else 0
            total_n = self.qlb.topLevelItemCount() if hasattr(self, "qlb") else 0
            if sel_n > 0:
                self._queue_sel_lbl.setText(f"已选 {sel_n} / 共 {total_n}")
            else:
                self._queue_sel_lbl.setText(f"共 {total_n}" if total_n > 0 else "")
        except Exception:
            pass

    def closeEvent(self, event):
        # ★ 招1: 反篡改静默校验（结果不影响后续逻辑）
        try:
            import _anti_tamper as _at
            _at.silent_recheck()
        except Exception:
            pass
        """关闭窗口时弹出确认对话框"""
        # 如果正在运行任务，给出更强的警告
        if self.is_running:
            box = QMessageBox(self)
            box.setWindowTitle("确认退出")
            box.setText("⚠️ 当前有任务正在执行中！\n\n强制退出可能导致文件损坏。\n确定要退出吗？")
            box.setIcon(QMessageBox.Warning)
            yes_btn = box.addButton("强制退出", QMessageBox.YesRole)
            no_btn = box.addButton("取消", QMessageBox.NoRole)
            box.setDefaultButton(no_btn)
            box.exec()
            reply_yes = (box.clickedButton() == yes_btn)
        else:
            box = QMessageBox(self)
            box.setWindowTitle("确认退出")
            box.setText("确定要退出程序吗？")
            box.setIcon(QMessageBox.Question)
            yes_btn = box.addButton("退出", QMessageBox.YesRole)
            no_btn = box.addButton("取消", QMessageBox.NoRole)
            box.setDefaultButton(no_btn)
            box.exec()
            reply_yes = (box.clickedButton() == yes_btn)
        
        if reply_yes:
            # ★ 根据高级设置决定是否关闭子窗口（默认跟随关闭）
            _follow_close = self.cfg.config.get("adv_child_follow_close", True)
            if _follow_close:
                _child_attrs = ('_rotator_window', '_batch_tools_window', '_variant_window', '_voice_clone_window')
                for _attr in _child_attrs:
                    try:
                        _w = getattr(self, _attr, None)
                        if _w is not None:
                            _w.close()
                            setattr(self, _attr, None)
                    except Exception:
                        pass
            try:
                self.save_settings()
                self.save_naming_history()
                self.save_queue_to_disk()  # ★ 关闭前强制保存队列状态
                # ★ 修复：关闭前刷新 ETA 学习数据，避免未满 5 条的样本丢失
                if hasattr(self, '_eta_db_cache') and self._eta_db_cache:
                    self._eta_save_db()
            except Exception:
                pass
            try:
                if hasattr(self, 'auto_clean_var') and self.auto_clean_var.get():
                    self.fetcher.clean_cache()
            except Exception:
                pass
            event.accept()
        else:
            event.ignore()


if __name__ == '__main__':
    # ★ 单实例检测：只在打包后的 exe 启用，.py 运行时跳过方便调试
    _is_packed = (
        getattr(sys, 'frozen', False)
        or '__compiled__' in globals()
        or hasattr(sys, '__nuitka_binary_dir__')
    )
    _instance_lock = None
    if _is_packed:
        _instance_lock = SingleInstanceLock("VideoMergerPro")
        if not _instance_lock.acquire():
            # 已有实例在运行 → 需要先创建 QApplication 才能弹 QMessageBox
            _tmp_app = QApplication(sys.argv)
            QMessageBox.warning(
                None, "程序已在运行",
                "检测到 VideoMerger Pro 已经在运行中！\n\n"
                "同时运行多个实例会导致设置文件和队列数据互相覆盖。\n"
                "请切换到已打开的窗口继续使用。"
            )
            sys.exit(0)

    app = QApplication(sys.argv)
    # ★ 生成箭头 PNG 图片（供 QSS image:url() 使用）
    try:
        _generate_arrow_pngs()
    except Exception as _e:
        print(f"[ArrowPNG] failed to generate: {_e}")
    app.setStyleSheet(get_stylesheet_for_theme("dark"))
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception: pass
    window = VideoMergerApp()
    window.show()
    sys.exit(app.exec())

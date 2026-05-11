"""
╔══════════════════════════════════════════════════════════════════════╗
║              _core_engine.py — 核心业务引擎（可编译为 .pyd）          ║
║            纯 Python 逻辑，不含任何 PySide6/Qt 依赖                  ║
╚══════════════════════════════════════════════════════════════════════╝

本文件从 video_merger_core.py 中拆分而出，包含以下模块：

  §1  标准库导入
  §2  工具函数          get_unique_filename / get_exe_dir / get_app_data_path 等
  §3  资产状态管理      TaskLocalRandomPool / AssetStateManager
  §4  日志系统          setup_logger / handle_exception
  §5  配置管理器        ConfigManager (JSON 读写 / 设置迁移 / 颜色预设)
  §6  NVIDIA 加速器     NvidiaAccelerator (GPU 检测 / 滤镜 / 编码参数)
  §7  FFmpeg 命令构建器  FFmpegCommandBuilder (滤镜链 / 输入 / 编码)
  §8  智能素材拉取器    SmartAssetFetcher (缓存 / NAS / 随机选择)
  §9  任务数据模型      VideoMergeTask (任务属性 / 序列化)
  §10 组合生成器        ComboGen (笛卡尔积) / MathMapper (索引映射)

安全说明：
  本文件可通过 Cython 编译为 _core_engine.pyd，反编译极其困难。
  编译后删除 .py 源文件，仅保留 .pyd 即可部署。

依赖关系：
  _core_engine.pyd  ← video_merger_core.py (UI层) ← main_verify_pyside6.py (入口)
"""
__all__ = [
    # 工具函数
    "get_unique_filename", "get_exe_dir", "get_hidden_data_path",
    "get_resource_path", "get_app_data_path", "setup_logger", "handle_exception",
    # 全局变量
    "logger", "HAS_WINSOUND", "STATE_FILE", "PRESET_COLORS",
    # 单实例锁
    "SingleInstanceLock",
    # 类
    "TaskLocalRandomPool", "AssetStateManager", "ConfigManager",
    "NvidiaAccelerator", "FFmpegCommandBuilder", "SmartAssetFetcher",
    "VideoMergeTask", "ComboGen", "MathMapper",
]

import sys
import os
try:
    import requests
    import urllib3
except ImportError:
    requests = None
    urllib3 = None
import datetime
import atexit
import traceback
import time
import threading
import subprocess
import platform
import winreg
import random
import shutil
import tempfile
import uuid
import json
import re
import itertools
import math
import hashlib
import binascii
import copy
from typing import List, Optional, Dict, Set, Any, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from logging.handlers import TimedRotatingFileHandler
import logging
import signal
import socket
import struct


# ═══════════════════════════════════════════════════════════════
#  §1  安全代码说明
# ═══════════════════════════════════════════════════════════════
# 激活码验证、机器码、盐值等安全敏感代码已编译为 _license_core.pyd
# main_verify_pyside6.py 直接导入 _license_core 进行验证




# 假设 winsound 仅在 Windows 可用，做兼容处理
try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False


def get_unique_filename(base_path, existing_files=None):
    r"""
    生成一个绝对不重复的文件路径。
    规则：
    1. 检查 base_path 是否在 existing_files (内存) 中。
    2. 检查 base_path 是否在硬盘上真实存在。
    3. 如果任意一方存在，则在文件名后追加 _1, _2, _3... 直到找到空闲位置。
    
    参数:
        base_path: 原始计划路径 (例如: D:\out\video_1.mp4)
        existing_files: set集合，包含当前任务队列已占用的路径
    """
    if existing_files is None:
        existing_files = set()

    # 如果既不在内存集合里，硬盘上也没有，直接返回原路径
    if base_path not in existing_files and not os.path.exists(base_path):
        return base_path

    # --- 开始处理冲突 ---
    dir_name = os.path.dirname(base_path)
    file_name = os.path.basename(base_path)
    name, ext = os.path.splitext(file_name)
    
    counter = 1
    while True:
        # 构造新名字：video_1_1.mp4, video_1_2.mp4 ...
        new_name = f"{name}_{counter}{ext}"
        new_path = os.path.join(dir_name, new_name)
        
        # 【核心逻辑】只有当 内存没占用 AND 硬盘没文件 时，才视为可用
        if new_path not in existing_files and not os.path.exists(new_path):
            return new_path
        
        counter += 1
        
        # 安全熔断：防止死循环（虽然理论上不会）
        if counter > 9999:
            print(f"⚠️ 警告：文件名冲突过多，已强制停止计数。当前尝试：{new_path}")
            return new_path
# ==========================================

# ==========================
# 全局状态管理 (跨天/跨队列不重复核心)
# ==========================
STATE_FILE = "asset_usage_state.json"

class TaskLocalRandomPool:
    """
    专为单个任务设计的临时随机池。
    特点：任务内不重复，抽完自动重置轮回。
    """
    def __init__(self, file_list):
        if not file_list:
            self.available_indices = []
            self.original_count = 0
            return
            
        self.original_count = len(file_list)
        # 初始化可用索引列表 [0, 1, 2, ..., n-1]
        self.available_indices = list(range(self.original_count))
        # 打乱顺序
        random.shuffle(self.available_indices) 

    def get_next_index(self):
        # 如果池子空了（或者初始就是空的）
        if not self.available_indices:
            if self.original_count == 0:
                return -1 # 彻底没资源
            # 重置池子 (重新填满并打乱)
            self.available_indices = list(range(self.original_count))
            random.shuffle(self.available_indices)
        
        # 弹出最后一个元素
        return self.available_indices.pop()

    def get_file(self, file_list):
        if not file_list:
            return None
        idx = self.get_next_index()
        if idx == -1:
            return None
        return file_list[idx]
        

class AssetStateManager:
    _instance = None
    _state = {}
    _lock = threading.RLock()  # 🔥 新增：线程锁

    # ★ 修复：节流写盘配置（每 N 次计数变更自动落盘，而非只在退出时）
    _THROTTLE_SAVE_INTERVAL = 10   # 每累积 10 次写操作触发一次磁盘写入
    _dirty_count = 0               # 未落盘的变更计数器

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(AssetStateManager, cls).__new__(cls)
                    cls._instance._state = {}
                    # 实例化瞬间强制加载磁盘数据
                    cls._instance._load_from_disk() 
        return cls._instance

    # ✅ 新增：获取真实基础路径的方法
    def _get_real_base_path(self):
        """
        获取程序运行的真实目录。
        解决打包后 os.getcwd() 指向临时目录的问题。
        """
        if getattr(sys, 'frozen', False):
            # PyInstaller / Nuitka 打包后: sys.executable 才是真实 exe 路径
            return os.path.dirname(sys.executable)
        else:
            # 开发模式
            return os.path.dirname(os.path.abspath(sys.argv[0]))

    def _load_from_disk(self):
        """强制从磁盘加载最新状态"""
        # ✅ 存放到 config/ 目录（与 settings.json / effect_speed_db.json 统一）
        abs_path = get_app_data_path(STATE_FILE)

        # ★ 迁移：旧版本文件在 exe 根目录，自动迁移到 config/
        old_path = os.path.join(self._get_real_base_path(), STATE_FILE)
        if not os.path.exists(abs_path) and os.path.exists(old_path):
            try:
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                shutil.move(old_path, abs_path)  # ★ 原子移动,避免双份残留
                print(f"📦 已迁移 {STATE_FILE} → config/(旧文件已删除)")
            except Exception as _e:
                print(f"⚠️ 迁移 {STATE_FILE} 失败: {_e},继续使用旧路径")
                abs_path = old_path  # 迁移失败则继续用旧路径

        if os.path.exists(abs_path):
            try:
                with open(abs_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._state = data
                    # ✅ 1. 成功加载的提示 (已取消注释)
                    print(f"💾 启动成功：已加载 {len(self._state)} 条历史资产记录。")
                else:
                    self._state = {}
                    print("⚠️ 警告：历史记录文件格式错误，已重置为空。")
            except Exception as e:
                self._state = {}
                # ✅ 2. 加载出错的提示
                print(f"⚠️ 启动警告：加载历史记录失败 ({e})，将从空白开始。")
        else:
            # ✅ 3. 【关键】文件不存在时的提示 (之前这里缺失了)
            print(f"ℹ️ 启动提示：未找到历史记录文件 ({STATE_FILE})，将创建新文件。")
            # 此时 self._state 保持为初始化时的 {} 即可，无需操作

    def save(self, force=False):
        """
        保存状态到磁盘 (带锁)。
        ★ 修复：支持节流写盘。
          - force=True  → 立即写盘（atexit / 手动调用）
          - force=False → 累积到 _THROTTLE_SAVE_INTERVAL 次后才写盘，
                          减少对 SSD 的频繁小写，同时保证强杀后最多丢失
                          _THROTTLE_SAVE_INTERVAL 条记录。
        """
        with self._lock:
            AssetStateManager._dirty_count += 1
            should_flush = force or (AssetStateManager._dirty_count >= self._THROTTLE_SAVE_INTERVAL)
            if not should_flush:
                return
            AssetStateManager._dirty_count = 0

        if not self._state:
            pass

        # ✅ 修改：存放到 config/ 目录
        abs_path = get_app_data_path(STATE_FILE)
        
        state_dir = os.path.dirname(abs_path)

        with self._lock:
            try:
                if state_dir and not os.path.exists(state_dir):
                    os.makedirs(state_dir, exist_ok=True)

                # 原子写入：先写临时文件，再重命名，防止损坏
                temp_file = abs_path + ".tmp"
                with open(temp_file, 'w', encoding='utf-8') as f:
                    json.dump(self._state, f, ensure_ascii=False, indent=2)
                
                os.replace(temp_file, abs_path)
                
            except Exception as e:
                print(f"❌ [系统] 保存状态失败：{e}")

    # 为了兼容旧代码调用习惯，增加一个属性映射（可选，但推荐）
    @property
    def usage_records(self):
        return self._state

    def get_next_index(self, folder_path, total_files_count):
        if total_files_count == 0:
            return -1
        
        with self._lock:
            if folder_path not in self._state:
                self._state[folder_path] = 0
            current_val = self._state.get(folder_path)
            if isinstance(current_val, dict):
                current_count = 0 
            else:
                current_count = current_val if isinstance(current_val, int) else 0
            index = current_count % total_files_count
            self._state[folder_path] = current_count + 1
            return index

    def get_next_sequential_index(self, resource_type, total_files_count):
        if total_files_count == 0:
            return -1
        
        with self._lock:
            if resource_type not in self._state:
                self._state[resource_type] = 0
            current_val = self._state[resource_type]
            if isinstance(current_val, dict):
                current_count = 0
            else:
                current_count = current_val if isinstance(current_val, int) else 0
            index = current_count % total_files_count
            self._state[resource_type] = current_count + 1
            return index

    def get_smart_balanced_file(self, folder_path, file_list):
        """
        智能均衡获取文件：优先选择使用次数最少的文件
        """
        if not file_list:
            return None
        
        # 【关键】在锁内部第一行立即初始化
        with self._lock:
            selected_file = None  # <--- 必须在这里，紧贴着 with

            # ✅ 修复：直接使用 self._state (或者通过 self.usage_records 属性访问)
            # 确保该 key 存在且是一个字典
            if folder_path not in self._state:
                self._state[folder_path] = {}
            
            current_record = self._state[folder_path]

            # 🛡️ 兼容性修复：如果记录是整数(旧格式)，强制重置为字典
            if not isinstance(current_record, dict):
                print(f"⚠️ 检测到旧格式数据 [{folder_path}] (值为: {current_record})，已自动重置为字典以适配均衡逻辑。")
                # 如果需要保留旧的计数值，可以存在一个新键里，这里直接重置
                self._state[folder_path] = {}
                current_record = self._state[folder_path]

            # 2. 提取文件名基名集合
            file_basenames = {os.path.basename(f) for f in file_list}

            # 3. 筛选有效历史记录
            valid_files_in_record = {
                name: count 
                for name, count in current_record.items() 
                if name in file_basenames
            }

            # 4. 寻找使用次数最少的文件
            selected_file = None
            min_count = float('inf')

            for fname, count in valid_files_in_record.items():
                if count < min_count:
                    min_count = count
                    for f in file_list:
                        if os.path.basename(f) == fname:
                            selected_file = f
                            break
            
            # 策略 B: 优先选新文件 (隐含 count=0)
            new_files = [f for f in file_list if os.path.basename(f) not in valid_files_in_record]
            
            if new_files:
                selected_file = random.choice(new_files)
            elif not selected_file:
                selected_file = random.choice(file_list)

            # 5. 更新计数
            if selected_file:
                bname = os.path.basename(selected_file)
                current_record[bname] = current_record.get(bname, 0) + 1
                self.save(force=False)  # ★ 节流写盘

        return selected_file

    def cleanup_stale_entries(self):
        """
        ★ 清理 state 中已不存在的文件/文件夹记录。
        - 字典类型值（智能均衡模式）：清理文件夹内已删除的文件记录，文件夹不存在则整条删除
        - 整数类型值（顺序/随机模式）：文件夹不存在则整条删除
        返回清理的条目数。
        """
        with self._lock:
            folders_to_remove = []
            cleaned_count = 0

            for key, value in list(self._state.items()):
                if isinstance(value, dict):
                    # 智能均衡模式：value 是 {filename: count}
                    if os.path.isdir(key):
                        # 文件夹存在，只清理里面已删除的文件记录
                        try:
                            existing = set(os.listdir(key))
                        except Exception:
                            continue
                        stale = [f for f in value if f not in existing]
                        for f in stale:
                            del value[f]
                            cleaned_count += 1
                    else:
                        # 整个文件夹都不存在了，标记删除
                        folders_to_remove.append(key)
                elif isinstance(value, int):
                    # 顺序/随机模式：value 是计数器整数
                    # key 可能是路径也可能是 "bgm:path" 这样的复合 key
                    _path = key.split(":", 1)[-1] if ":" in key else key
                    if _path and os.path.isabs(_path) and not os.path.isdir(_path):
                        folders_to_remove.append(key)

            for k in folders_to_remove:
                del self._state[k]
                cleaned_count += 1

            if cleaned_count > 0:
                self.save(force=True)

            return cleaned_count

# 注意：_save_state_on_exit 函数和下面的 atexit.register 应该保持在类的外面
def _save_state_on_exit():
    """程序退出时强制落盘资产使用状态（atexit 双保险）"""
    try:
        AssetStateManager().save(force=True)
    except Exception as e:
        print(f"⚠️ 退出时保存状态出错: {e}")

atexit.register(_save_state_on_exit)
# ===================================================================

        
# 强制环境变量
os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["TK_SILENCE_DEPRECATION"] = "1"


# ═══════════════════════════════════════════════════════════════
#  §4  路径与配置管理
# ═══════════════════════════════════════════════════════════════
def get_exe_dir():
    """获取 exe 或脚本所在目录（兼容 PyInstaller / Nuitka / 开发模式）"""
    if hasattr(sys, '_MEIPASS'):
        # PyInstaller: sys.executable 指向真实 exe
        return os.path.dirname(sys.executable)
    # ★ Nuitka onefile/standalone: sys.frozen=True 时 sys.argv[0] 可能指向
    #   临时解压目录（%LOCALAPPDATA%\Temp\onefile_xxx\），导致 config/ 写入临时
    #   目录，exe 退出后被删除。必须用 sys.executable 获取真实 exe 路径。
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    # 开发模式：直接用脚本路径
    return os.path.dirname(os.path.abspath(sys.argv[0]))

def get_hidden_data_path(filename):
    """
    激活码、签名等敏感文件存放在 %APPDATA%/VideoMergerPro/ 目录
    用户在 exe 旁边看不到这些文件
    """
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', os.path.expanduser('~'))
        hidden_dir = os.path.join(appdata, 'VideoMergerPro')
    else:
        hidden_dir = os.path.join(os.path.expanduser('~'), '.VideoMergerPro')
    if not os.path.exists(hidden_dir):
        try: os.makedirs(hidden_dir)
        except: hidden_dir = os.path.abspath(".")
    return os.path.join(hidden_dir, filename)

def get_resource_path(relative_path):
    """获取打包内嵌资源路径（图标等，兼容 PyInstaller / Nuitka / 开发模式）"""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    # ★ Nuitka onefile: 资源文件解压到缓存目录
    if getattr(sys, 'frozen', False):
        _nuitka_dir = os.path.dirname(sys.executable)
        candidate = os.path.join(_nuitka_dir, relative_path)
        if os.path.exists(candidate):
            return candidate
        _cache = os.path.join(os.environ.get("LOCALAPPDATA", ""), "VideoMergerPro")
        candidate2 = os.path.join(_cache, relative_path)
        if os.path.exists(candidate2):
            return candidate2
    exe_dir = get_exe_dir()
    candidate = os.path.join(exe_dir, relative_path)
    if os.path.exists(candidate):
        return candidate
    return os.path.join(os.path.abspath("."), relative_path)

def get_app_data_path(filename):
    """用户可见的配置目录（exe 同级的 config/ 目录，存放主题、设置等）"""
    base_path = get_exe_dir()
    config_dir = os.path.join(base_path, "config")
    if not os.path.exists(config_dir):
        try: os.makedirs(config_dir)
        except: config_dir = base_path
    return os.path.join(config_dir, filename)


# ═══════════════════════════════════════════════════════════════
#  §2.1  单实例锁（防止多开导致 config 文件互相覆盖）
# ═══════════════════════════════════════════════════════════════
class SingleInstanceLock:
    """
    Windows Named Mutex 单实例锁。
    
    优势（相比 lockfile / 端口占用方案）：
      - 进程崩溃 / 被 taskkill 后，OS 自动释放 Mutex，不会残留死锁
      - 不占用网络端口，不受防火墙影响
      - 不需要额外清理逻辑
    
    用法：
        lock = SingleInstanceLock("VideoMergerPro")
        if not lock.acquire():
            # 已有实例在运行 → 弹窗提示后退出
            sys.exit(0)
        # 正常运行...
        # 程序退出时自动释放（或手动调用 lock.release()）
    """
    
    def __init__(self, name="VideoMergerPro"):
        self._name = name
        self._handle = None
    
    def acquire(self):
        """
        尝试获取锁。
        返回 True = 成功（本进程是唯一实例）
        返回 False = 失败（已有另一个实例在运行）
        """
        if sys.platform != 'win32':
            return self._acquire_lockfile()
        
        try:
            import ctypes
            from ctypes import wintypes
            
            kernel32 = ctypes.windll.kernel32
            
            # CreateMutexW(lpMutexAttributes, bInitialOwner, lpName)
            mutex_name = f"Global\\{self._name}_SingleInstance"
            self._handle = kernel32.CreateMutexW(None, True, mutex_name)
            
            # GetLastError() == 183 (ERROR_ALREADY_EXISTS) → 另一个进程已持有
            ERROR_ALREADY_EXISTS = 183
            last_error = kernel32.GetLastError()
            
            if last_error == ERROR_ALREADY_EXISTS:
                if self._handle:
                    kernel32.CloseHandle(self._handle)
                    self._handle = None
                return False
            
            # 成功创建 Mutex，注册 atexit 确保退出时释放
            atexit.register(self.release)
            return True
            
        except Exception as e:
            # ctypes 不可用等极端情况 → 放行，不阻止启动
            print(f"⚠️ SingleInstanceLock failed: {e}, allowing startup")
            return True
    
    def _acquire_lockfile(self):
        """非 Windows 平台的 lockfile fallback"""
        try:
            self._lockfile_path = os.path.join(
                tempfile.gettempdir(), f"{self._name}.lock"
            )
            if os.path.exists(self._lockfile_path):
                try:
                    with open(self._lockfile_path, 'r') as f:
                        old_pid = int(f.read().strip())
                    os.kill(old_pid, 0)  # signal 0 = 只检查存在性
                    return False  # 进程还活着 → 已有实例
                except (ValueError, ProcessLookupError, PermissionError):
                    pass  # PID 无效或进程已死 → 可以接管
            
            with open(self._lockfile_path, 'w') as f:
                f.write(str(os.getpid()))
            atexit.register(self.release)
            return True
        except Exception:
            return True  # 失败时放行
    
    def release(self):
        """释放锁"""
        if sys.platform == 'win32':
            if self._handle:
                try:
                    import ctypes
                    ctypes.windll.kernel32.ReleaseMutex(self._handle)
                    ctypes.windll.kernel32.CloseHandle(self._handle)
                except Exception:
                    pass
                self._handle = None
        else:
            try:
                if hasattr(self, '_lockfile_path') and os.path.exists(self._lockfile_path):
                    os.remove(self._lockfile_path)
            except Exception:
                pass


def setup_logger(backup_count=30):
    """
    配置按日期轮转的日志系统。
    策略：
    1. 日志存入 exe同级/config/logs/ 文件夹。
    2. 按天轮转，每天一个独立文件 (videomerger-YYYY-MM-DD.log)。
    3. 保留 backup_count 天历史，超期自动删除。
    4. 启动时自动迁移旧的 exe同级/logs/ 下日志文件到新位置。
    """
    
    # 1. 确定基础目录
    if getattr(sys, 'frozen', False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    
    # ★ 新路径：exe同级/config/logs/
    log_dir = os.path.join(base_dir, "config", "logs")
    
    # 2. 确保目录存在
    if not os.path.exists(log_dir):
        try:
            os.makedirs(log_dir, exist_ok=True)
        except Exception as e:
            print(f"❌ 无法创建日志文件夹 {log_dir}: {e}")
            return logging.getLogger("VideoMerger_Fail")
    
    # 3. ★ 迁移旧日志：exe同级/logs/ → exe同级/config/logs/
    old_log_dir = os.path.join(base_dir, "logs")
    if os.path.isdir(old_log_dir):
        try:
            for fname in os.listdir(old_log_dir):
                old_path = os.path.join(old_log_dir, fname)
                new_path = os.path.join(log_dir, fname)
                if os.path.isfile(old_path) and not os.path.exists(new_path):
                    shutil.move(old_path, new_path)
            # 旧目录为空则删除
            if not os.listdir(old_log_dir):
                os.rmdir(old_log_dir)
            else:
                print(f"ℹ️ 旧日志目录 {old_log_dir} 仍有残余文件，未删除")
        except Exception as e:
            print(f"⚠️ 迁移旧日志失败: {e}")
    
    # ★ 修复：磁盘空间检查，防止小盘长期运行被撑满
    try:
        _disk = shutil.disk_usage(log_dir)
        _free_mb = _disk.free / (1024 * 1024)
        if _free_mb < 100:
            print(f"⚠️ 警告：日志所在磁盘剩余空间不足 100MB ({_free_mb:.0f}MB)，"
                  f"请及时清理 {log_dir} 或减少 backup_count")
    except Exception:
        pass

    # 4. 日志文件名：videomerger.log（TimedRotatingFileHandler 会自动添加日期后缀）
    log_file = os.path.join(log_dir, "videomerger.log")
    
    logger = logging.getLogger("VideoMerger")
    logger.setLevel(logging.INFO)
    
    # 清除旧 handler (防止多次初始化)
    if logger.hasHandlers():
        logger.handlers.clear()

    try:
        # 5. ★ 按日期轮转 Handler：每天午夜切割，保留 backup_count 天
        handler = TimedRotatingFileHandler(
            log_file,
            when='midnight',       # 每天午夜切割
            interval=1,
            backupCount=backup_count,
            encoding='utf-8',
            delay=True
        )
        # 轮转后的文件名格式：videomerger.log.2026-04-05
        handler.suffix = "%Y-%m-%d"
        
        formatter = logging.Formatter('[%(asctime)s] %(message)s', datefmt='%H:%M:%S')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        
        # 同时输出到控制台 (方便调试)
        ch = logging.StreamHandler()
        ch.setFormatter(formatter)
        logger.addHandler(ch)
        
        logger.info(f"📝 日志系统初始化成功 (按天轮转, 保留{backup_count}天, 路径: {log_dir})")
        
    except Exception as e:
        print(f"⚠️ 日志文件写入失败: {e}")
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter('[%(asctime)s] %(message)s', datefmt='%H:%M:%S'))
        logger.addHandler(ch)
        logger.error(f"日志文件配置错误: {e}")
    
    return logger

# 全局初始化
logger = setup_logger()

def handle_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    logger.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))

sys.excepthook = handle_exception



# ═══════════════════════════════════════════════════════════════
#  §5  配置管理器
# ═══════════════════════════════════════════════════════════════
class ConfigManager:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(ConfigManager, cls).__new__(cls)
                    cls._instance.config = {}
                    cls._instance.colors = []
                    cls._instance.settings_file = get_app_data_path("settings.json")
                    cls._instance.colors_file = get_app_data_path("custom_colors.json")
                    cls._instance.load_all()
        return cls._instance

    def load_all(self):
        self.load_settings()
        self.load_colors()

    # ★ 当前 settings 架构版本号 ─ 每次新增/重命名键时递增
    SETTINGS_SCHEMA_VERSION = 2

    def load_settings(self):
        """
        加载设置文件，支持向后兼容旧版本配置：
        - 旧版本文件无 __schema_version__ → 视为 v1，运行迁移
        - JSON 损坏 → 自动备份原文件 (.bak) 后重建为空配置
        - 单个键类型异常 → 跳过该键并记录警告，不影响其他设置
        """
        if not os.path.exists(self.settings_file):
            self.config = {"__schema_version__": self.SETTINGS_SCHEMA_VERSION}
            return

        # 1) 尝试读取 JSON
        raw = None
        try:
            with open(self.settings_file, 'r', encoding='utf-8') as f:
                raw = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"settings.json 损坏: {e} → 备份并重建")
            try:
                bak = self.settings_file + ".corrupt.bak"
                shutil.copy2(self.settings_file, bak)
                logger.info(f"原配置已备份: {bak}")
            except Exception:
                pass
            self.config = {"__schema_version__": self.SETTINGS_SCHEMA_VERSION}
            return
        except Exception as e:
            logger.error(f"Load settings failed: {e}")
            self.config = {"__schema_version__": self.SETTINGS_SCHEMA_VERSION}
            return

        if not isinstance(raw, dict):
            logger.warning(f"settings.json 顶层非字典 (类型={type(raw).__name__}) → 重置")
            self.config = {"__schema_version__": self.SETTINGS_SCHEMA_VERSION}
            return

        # 2) 运行迁移
        try:
            self.config = self._migrate_settings(raw)
        except Exception as e:
            logger.error(f"设置迁移失败: {e} → 使用原始数据")
            self.config = raw
            self.config.setdefault("__schema_version__", self.SETTINGS_SCHEMA_VERSION)

    def _migrate_settings(self, data):
        """
        将旧版本设置迁移到当前架构。
        每次新增字段时在此处补默认值，旧 settings 文件即可无缝兼容。
        """
        version = data.get("__schema_version__", 1)
        migrated = dict(data)  # 浅拷贝，避免改原对象

        # ── v1 → v2: 引入高级设置 + 队列列宽控制 + 跳过/正则字段 ──
        if version < 2:
            # 高级设置默认值
            migrated.setdefault("adv_cache_to_disk", False)
            migrated.setdefault("adv_cache_limit_gb", "")
            migrated.setdefault("adv_log_retain_days", 30)
            migrated.setdefault("adv_log_merge_simple", True)
            migrated.setdefault("adv_ffmpeg_path", "")
            migrated.setdefault("adv_retry_count", 1)
            migrated.setdefault("adv_auto_resize_cols", True)
            migrated.setdefault("adv_module_history_max", 50)
            migrated.setdefault("adv_history_retain_days", 30)
            # ★ #8 命名模块自动关联
            migrated.setdefault("adv_auto_naming_enabled", False)
            migrated.setdefault("adv_auto_naming_module_idx", 1)
            migrated.setdefault("adv_auto_naming_opening_kw", "片头")
            migrated.setdefault("adv_auto_naming_ending_kw", "数字人")
            migrated.setdefault("adv_auto_naming_priority", "片头优先")
            migrated.setdefault("adv_auto_naming_path_rules", "内拍=内拍批量")  # ★ 路径关键词规则
            migrated.setdefault("adv_auto_naming_path_module_idx", 2)          # ★ 路径关键词写入的模块序号
            migrated.setdefault("adv_auto_naming_path_enabled", False)         # ★ 路径关键词独立开关
            migrated.setdefault("adv_auto_naming_path_default", "精剪批量")    # ★ 无匹配时的默认值
            migrated.setdefault("queue_col_hidden", [])

            # 命名模块历史：旧版本可能保存了字符串而不是 list，统一为 list
            for i in range(7):
                k = f"module_{i}_history"
                if k in migrated:
                    v = migrated[k]
                    if isinstance(v, str):
                        migrated[k] = [v] if v else []
                    elif not isinstance(v, list):
                        migrated[k] = []

            # 队列列宽：旧版可能存的是 dict，统一成 list
            qcw = migrated.get("queue_col_widths")
            if isinstance(qcw, dict):
                try:
                    migrated["queue_col_widths"] = [int(qcw[k]) for k in sorted(qcw.keys())]
                except Exception:
                    migrated["queue_col_widths"] = []
            elif qcw is not None and not isinstance(qcw, list):
                migrated["queue_col_widths"] = []

            # 旧字段重命名兼容（如有）
            _renames = {
                # "old_key": "new_key",
            }
            for old_k, new_k in _renames.items():
                if old_k in migrated and new_k not in migrated:
                    migrated[new_k] = migrated.pop(old_k)

            logger.info("设置文件已从 v1 迁移至 v2")

        # ── 通用类型修正：布尔/数字键被存为字符串时尽力恢复 ──
        _bool_keys = {
            "speed_en","sp_pitch","pre_en","dr_en","fp_en","zoom_en","bd_en","gr_en",
            "blur_en","rot_en","bg_mat_en","smart_bitrate","bd_rand_color","gr_rand_color",
            "auto_clean_cache_on_exit","adv_cache_to_disk","adv_log_merge_simple",
            "adv_auto_resize_cols",
        }
        for k in _bool_keys:
            if k in migrated and not isinstance(migrated[k], bool):
                v = migrated[k]
                if isinstance(v, str):
                    migrated[k] = v.strip().lower() in ("1","true","yes","on","y","t")
                else:
                    try: migrated[k] = bool(v)
                    except Exception: migrated[k] = False

        migrated["__schema_version__"] = self.SETTINGS_SCHEMA_VERSION
        return migrated

    def save_settings(self):
        try:
            self.config["__schema_version__"] = self.SETTINGS_SCHEMA_VERSION
            # 原子写入：先写临时文件再替换，避免写到一半断电导致 settings.json 损坏
            tmp = self.settings_file + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.settings_file)
        except Exception as e:
            logger.error(f"Save settings failed: {e}")

    def load_colors(self):
        try:
            if os.path.exists(self.colors_file):
                with open(self.colors_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list): self.colors = data[:48]
        except Exception as e:
            logger.warning(f"加载颜色配置失败: {e}")
            self.colors = []

    def save_colors(self):
        try:
            with open(self.colors_file, 'w', encoding='utf-8') as f:
                json.dump(self.colors, f, ensure_ascii=False)
        except Exception: pass

    def add_custom_color(self, color_hex):
        if color_hex and color_hex not in self.colors:
            self.colors.insert(0, color_hex)
            if len(self.colors) > 48: self.colors = self.colors[:48]
            self.save_colors()
        return color_hex

    def get(self, key, default=None): return self.config.get(key, default)
    def set(self, key, value): self.config[key] = value

# ======================== 颜色预设 ========================

PRESET_COLORS = [
    "#FFFFFF", "#000000", "#FF0000", "#00FF00", "#0000FF", "#FFFF00", "#00FFFF", "#FF00FF",
    "#C0C0C0", "#808080", "#800000", "#808000", "#008000", "#800080", "#008080", "#000080",
    "#FFA500", "#A52A2A", "#DEB887", "#5F9EA0", "#7FFF00", "#D2691E", "#FF7F50", "#6495ED",
    "#FFF8DC", "#DC143C", "#00008B", "#00CED1", "#A9A9A9", "#00BFFF", "#1E90FF", "#B22222",
    "#FFFAF0", "#228B22", "#FF00FF", "#DCDCDC", "#F8F8FF", "#F0FFF0", "#FFEBCD", "#00FFFF",
    "#BDB76B", "#EE82EE", "#F0F8FF", "#FAEBD7", "#7FFFD4", "#696969", "#F5F5DC", "#FFFACD"
]



# ═══════════════════════════════════════════════════════════════
#  §6  NVIDIA 加速器
# ═══════════════════════════════════════════════════════════════
class NvidiaAccelerator:
    def __init__(self):
        self.ffmpeg_path = self._find_ffmpeg()
        self.is_supported = False
        self.has_hwaccel = False  # GPU 解码加速
        self.has_scale_cuda = False  # GPU scale 滤镜
        self.has_overlay_cuda = False  # GPU overlay 滤镜
        self.encoder = "libx264"
        self.gpu_name = ""  # 显卡型号
        self.nvenc_engine_count = 2  # NVENC 硬件编码引擎数量（默认2，检测后更新）
        self.ffmpeg_version = (0, 0, 0)  # ★ FFmpeg 版本元组
        self.ffmpeg_version_str = ""     # ★ FFmpeg 原始版本字符串（供日志显示）
        self.overlay_mode = "cpu"  # ★ "gpu" = overlay_cuda, "cpu" = CPU overlay
        self._detect()

    def _find_ffmpeg(self):
        """搜索 FFmpeg，兼容开发模式 / Nuitka onefile / Nuitka standalone / PyInstaller"""
        search_paths = [
            # 1. exe 同级 ffmpeg 目录 (文件夹模式 / 开发模式)
            os.path.join(get_exe_dir(), "ffmpeg", "ffmpeg.exe"),
            os.path.join(get_exe_dir(), "ffmpeg.exe"),
            # 2. Nuitka onefile 持久缓存 (%LOCALAPPDATA%\VideoMergerPro\)
            os.path.join(os.environ.get('LOCALAPPDATA', ''), 'VideoMergerPro', 'ffmpeg', 'ffmpeg.exe'),
            # 3. PyInstaller 内嵌资源
            get_resource_path("ffmpeg/ffmpeg.exe"),
            get_resource_path("ffmpeg.exe"),
            # 4. 系统 PATH
            shutil.which("ffmpeg"),
            # 5. 常见安装位置
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\ffmpeg.exe",
        ]
        for p in search_paths:
            if p and os.path.exists(p):
                return os.path.normpath(p)
        return "ffmpeg"

    def _detect(self):
        try:
            cf = subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
            smi_result = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=3, creationflags=cf)
            if smi_result.returncode != 0: return
            # 提取显卡型号
            try:
                smi_query = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=3, creationflags=cf
                )
                if smi_query.returncode == 0 and smi_query.stdout.strip():
                    self.gpu_name = smi_query.stdout.strip().split('\n')[0].strip()
            except Exception: pass
            enc = subprocess.run([self.ffmpeg_path, "-encoders"], capture_output=True, text=True, timeout=5, creationflags=cf).stdout
            if "h264_nvenc" in enc: self.encoder, self.is_supported = "h264_nvenc", True
            elif "hevc_nvenc" in enc: self.encoder, self.is_supported = "hevc_nvenc", True
            # 检测 GPU 解码能力
            dec = subprocess.run([self.ffmpeg_path, "-hwaccels"], capture_output=True, text=True, timeout=5, creationflags=cf).stdout
            if "cuda" in dec:
                self.has_hwaccel = True
            # 检测 GPU 滤镜能力 (scale_cuda / scale_npp / overlay_cuda)
            try:
                flt = subprocess.run([self.ffmpeg_path, "-filters"], capture_output=True, text=True, timeout=5, creationflags=cf).stdout
                if "scale_cuda" in flt or "scale_npp" in flt:
                    self.has_scale_cuda = True
                if "overlay_cuda" in flt:
                    self.has_overlay_cuda = True
            except Exception: pass
            
            # ★ #4 检测 FFmpeg 版本号
            try:
                ver_result = subprocess.run(
                    [self.ffmpeg_path, "-version"],
                    capture_output=True, text=True, timeout=5, creationflags=cf
                )
                if ver_result.returncode == 0:
                    import re as _re
                    _ver_match = _re.search(r"ffmpeg version (\S+)", ver_result.stdout)
                    if _ver_match:
                        _ver_str = _ver_match.group(1)
                        self.ffmpeg_version_str = _ver_str  # ★ 保存原始版本字符串
                        # 解析版本: "7.1.1-full_build" → (7,1,1), "N-118157" → (99,0,0)
                        if _ver_str.startswith("N-") or _ver_str.startswith("n"):
                            self.ffmpeg_version = (99, 0, 0)  # nightly 视为最新
                        else:
                            _vm = _re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", _ver_str)
                            if _vm:
                                self.ffmpeg_version = (int(_vm.group(1)), int(_vm.group(2)), int(_vm.group(3) or 0))
            except Exception: pass
            
            # ★ overlay_cuda 自检：用一条极短 FFmpeg 命令测试 overlay_cuda 是否能跑通
            #   3 秒内出结果，成功则自动启用 GPU overlay，失败则降级 CPU overlay
            if self.has_overlay_cuda and self.ffmpeg_version >= (7, 0, 0):
                self.overlay_mode = self._test_overlay_cuda()
            else:
                self.overlay_mode = "cpu"
            
            # ★ 检测 NVENC 引擎数量
            self.nvenc_engine_count = self._detect_nvenc_engine_count()
        except Exception: pass
    
    def _test_overlay_cuda(self):
        """★ 自检：测试 overlay_cuda 是否在当前 GPU + FFmpeg 组合下能正常工作"""
        proc = None
        try:
            cf = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            test_cmd = [
                self.ffmpeg_path, "-y",
                "-hwaccel", "cuda", "-hwaccel_output_format", "cuda",
                "-f", "lavfi", "-i", "color=c=black:s=16x16:d=0.1:r=1",
                "-f", "lavfi", "-i", "color=c=red:s=16x16:d=0.1:r=1",
                "-filter_complex",
                "[1:v]format=rgba,hwupload_cuda[stk];[0:v][stk]overlay_cuda=x=0:y=0[out]",
                "-map", "[out]", "-frames:v", "1", "-f", "null", "-"
            ]
            proc = subprocess.Popen(
                test_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=cf
            )
            try:
                # ★ 修复：3 秒软超时 + 额外 2 秒硬性 kill 兜底，防止 GPU 驱动卡死挂起
                stdout, stderr = proc.communicate(timeout=5)
                return "gpu" if proc.returncode == 0 else "cpu"
            except subprocess.TimeoutExpired:
                # 软超时触发：强制终止进程
                try:
                    proc.kill()
                    proc.communicate(timeout=2)
                except Exception:
                    pass
                return "cpu"
        except Exception:
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
            return "cpu"

    def _detect_nvenc_engine_count(self):
        """方案C：先用nvidia-smi精确查询，失败则用GPU型号名称映射兜底"""
        count = self._query_nvenc_count_via_smi()
        if count:
            return count
        return self._estimate_nvenc_count_from_name(self.gpu_name)

    def _query_nvenc_count_via_smi(self):
        """通过nvidia-smi获取完整显卡名称，再做精确映射（nvidia-smi不直接暴露NVENC数）"""
        try:
            cf = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, creationflags=cf
            )
            if result.returncode != 0 or not result.stdout.strip():
                return None
            name = result.stdout.strip().split('\n')[0].split(',')[0].strip()
            return self._estimate_nvenc_count_from_name(name) if name else None
        except Exception:
            return None

    def _estimate_nvenc_count_from_name(self, name):
        """根据GPU型号名称估算NVENC引擎数量"""
        if not name:
            return 2
        n = name.upper()
        # GTX 10xx / GTX 16xx / MX系列（笔记本集成/入门级）: 1个引擎
        if any(x in n for x in ["GTX 10", "GTX10", "GTX 16", "GTX16", "GTX 9", "MX"]):
            return 1
        # 笔记本型号（通常削减为1个）
        if any(x in n for x in ["LAPTOP", "MOBILE", "MAX-Q"]):
            return 1
        # RTX 20xx / 30xx / 40xx 消费级: 2个引擎
        if any(x in n for x in ["RTX 20", "RTX20", "RTX 30", "RTX30", "RTX 40", "RTX40"]):
            return 2
        # 专业卡 / 数据中心卡: 通常3-4个
        if any(x in n for x in ["QUADRO", "TESLA", "RTX A", "A100", "A10 ", "A30", "A40", "A6000", "A4000", "A2000", "A16", "A800"]):
            return 4
        # 其他未知型号: 保守默认2
        return 2

    def get_hwaccel_input_args(self, gpu_mode="GPU+CPU"):
        """GPU 解码加速参数，根据 gpu_mode 决定是否保留数据在显存"""
        if self.has_hwaccel:
            if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_scale_cuda:
                return ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
            return ["-hwaccel", "cuda"]
        return []

    def get_effective_gpu_mode(self, requested_mode):
        """检查实际 GPU 能力，自动降级不支持的模式，返回 (实际模式, 是否降级)
        GPU 狂暴 独立返回，不归一化为 GPU 加速；狂暴专属参数由 task.gpu_rage_mode 控制。
        """
        # ★ GPU 狂暴 独立返回，不归一化为 GPU 加速（Bug 1 修复）
        if requested_mode == "GPU+CPU":
            return requested_mode, False
        if not self.has_hwaccel:
            return "GPU+CPU", True
        if requested_mode == "GPU 狂暴":
            if not self.has_scale_cuda:
                return "GPU+CPU", True
            return "GPU 狂暴", False
        if requested_mode == "GPU 加速":
            if not self.has_scale_cuda:
                return "GPU+CPU", True
        return requested_mode, False

    def get_scale_filter(self, gpu_mode, w, h, extra=""):
        """根据 GPU 模式返回缩放滤镜"""
        extra_str = f":{extra}" if extra else ""
        if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_scale_cuda:
            return f"scale_cuda={w}:{h}{extra_str}"
        return f"scale={w}:{h}{extra_str}"

    def get_overlay_filter(self, gpu_mode):
        """根据 GPU 模式返回叠加滤镜名称"""
        if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_overlay_cuda:
            return "overlay_cuda"
        return "overlay"

    def wrap_cpu_filter(self, filter_str, gpu_mode):
        """需要 CPU 滤镜时，GPU 模式下自动加 hwdownload/hwupload"""
        if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_scale_cuda:
            return f"hwdownload,format=nv12,{filter_str},hwupload_cuda"
        return filter_str

    def hwdownload_if_needed(self, gpu_mode):
        """在需要 CPU 滤镜前下载到 CPU（不再上传回 GPU）"""
        if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_scale_cuda:
            return "hwdownload,format=nv12,"
        return ""

    def hwupload_if_needed(self, gpu_mode):
        """将 CPU 处理完的帧上传回 GPU"""
        if gpu_mode in ("GPU 加速", "GPU 狂暴") and self.has_scale_cuda:
            return ",hwupload_cuda"
        return ""

    def get_params(self, bitrate="5000k", rage_mode=False):
        """★ rage_mode=True 时为 NVENC 增加显存缓冲参数（-surfaces / -extra_hw_frames 在输入侧，此处只加 surfaces）"""
        params = ["-c:a", "aac", "-b:a", "128k"]
        if self.is_supported:
            params.extend([
                "-c:v", self.encoder, "-preset", "p7", "-tune", "hq", 
                "-b:v", bitrate, "-rc", "vbr", "-rc-lookahead", "32", 
                "-spatial-aq", "true", "-gpu", "0",
                "-pix_fmt", "yuv420p"
            ])
            # ★ 狂暴模式：NVENC 显存缓冲表面数 8 → 64，提升流水线吞吐
            if rage_mode:
                params.extend(["-surfaces", "64"])
        else:
            params.extend(["-c:v", "libx264", "-preset", "fast", "-b:v", bitrate])
        return params


# ═══════════════════════════════════════════════════════════════
#  §9  FFmpeg 命令构建器


# ═══════════════════════════════════════════════════════════════
#  §7  FFmpeg 命令构建器
# ═══════════════════════════════════════════════════════════════
class FFmpegCommandBuilder:
    """
    ★ 将 FFmpeg 命令构建逻辑从 process_job 中抽离
    职责：根据任务参数构建完整的 FFmpeg 命令（输入参数 + 滤镜链 + 编码参数）
    不负责：素材拉取、任务状态管理、进程执行、错误处理
    """
    
    def __init__(self, task, nvidia, inputs, indices, gpu_mode,
                 local_stickers=None, local_bg_material=None,
                 preview_duration=None, video_info_fn=None, drop_indices_fn=None,
                 force_cpu_encode=False):
        """
        Args:
            task: VideoMergeTask 任务对象
            nvidia: NvidiaAccelerator GPU 加速器
            inputs: list[str] 所有输入文件路径（按索引顺序）
            indices: dict 各类素材的索引映射
                {op_idx, seg_idxs, ed_idx, bgm_idx, sticker_idxs, bg_mat_idx}
            gpu_mode: str "GPU+CPU" 或 "GPU 加速"
            local_stickers: list 贴纸本地路径列表
            local_bg_material: str 背景素材本地路径
            preview_duration: float 预览时长（秒），None=正式合成
            video_info_fn: callable 获取视频信息的回调
            drop_indices_fn: callable 获取抽帧索引的回调
            force_cpu_encode: bool 强制使用 libx264 CPU 编码（nvenc 崩溃回退时使用）
        """
        self.task = task
        self.nvidia = nvidia
        self.inputs = inputs
        self.op_idx = indices.get('op_idx', -1)
        self.seg_idxs = indices.get('seg_idxs', [])
        self.ed_idx = indices.get('ed_idx', -1)
        self.bgm_idx = indices.get('bgm_idx', -1)
        self.sticker_idxs = indices.get('sticker_idxs', [])
        self.bg_mat_idx = indices.get('bg_mat_idx', -1)
        self.gpu_mode = gpu_mode
        self.local_stickers = local_stickers or []
        self.local_bg_material = local_bg_material
        self.preview_duration = preview_duration
        self._get_video_info = video_info_fn
        self._get_drop_indices = drop_indices_fn
        self.force_cpu_encode = force_cpu_encode  # ★ nvenc 崩溃回退标志
        
        # 解析目标分辨率
        self.TARGET_W, self.TARGET_H = 1080, 1920
        if hasattr(task, 'output_resolution') and task.output_resolution:
            try:
                w_str, h_str = task.output_resolution.split('x')
                self.TARGET_W, self.TARGET_H = int(w_str), int(h_str)
            except ValueError:
                pass
        
        # 随机参数（每条视频独立随机）
        self.speed = random.uniform(task.speed_min, task.speed_max) if task.speed_enabled else 1.0
        self.fps = random.randint(task.fps_min, task.fps_max) if task.fps_enabled else 30
        
        # 内部状态
        self.filters = []
        self.cmd = []
        self.final_v = ""
        self.final_a = ""
        self.has_fa = False
        
    def build(self, out_path):
        """
        构建完整的 FFmpeg 命令
        Returns: list[str] 完整的 cmd 参数列表（包含 out_path）
        """
        task = self.task
        TW, TH = self.TARGET_W, self.TARGET_H
        
        # 预计算参数
        has_bg_material = (self.bg_mat_idx != -1)
        pad_color = "0x00000000" if has_bg_material else "black"
        pad_fmt = "format=rgba," if has_bg_material else ""
        blur_enabled = bool(getattr(task, 'blur_enabled', False))
        blur_strength = max(1, min(100, getattr(task, 'blur_strength', 20)))
        rotation_enabled = bool(getattr(task, 'rotation_enabled', False))
        rotation_angle = getattr(task, 'rotation_angle', 0)
        do_zoom = task.zoom_enabled and task.zoom_scale != 100.0
        zoom_sf = task.zoom_scale / 100.0 if do_zoom else 1.0
        do_rotate = rotation_enabled and rotation_angle != 0
        angle_rad = rotation_angle * 3.14159265 / 180.0 if do_rotate else 0
        is_gpu_mode = self.gpu_mode in ("GPU 加速", "GPU 狂暴") and self.nvidia.has_scale_cuda
        
        # ========== 1. 构建输入命令 ==========
        self._build_input_cmd()
        
        # ========== 2. 构建视频滤镜链 ==========
        all_idxs = (([self.op_idx] if self.op_idx != -1 else []) 
                    + self.seg_idxs 
                    + ([self.ed_idx] if self.ed_idx != -1 else []))
        
        proc_labels = []
        for i, inp_i in enumerate(all_idxs):
            if inp_i == -1:
                continue
            label = self._build_segment_filter(
                i, inp_i, is_gpu_mode, blur_enabled, blur_strength,
                do_zoom, zoom_sf, do_rotate, angle_rad,
                has_bg_material, pad_color, pad_fmt, TW, TH
            )
            proc_labels.append(label)
        
        # ========== 3. 拼接 ==========
        self._build_concat(proc_labels, is_gpu_mode)
        
        # ========== 4. 音频 ==========
        self._build_audio(all_idxs)
        
        # ========== 5. 背景素材叠加 ==========
        if self.bg_mat_idx != -1:
            self._build_bg_material(TW, TH)
        
        # ========== 6. 贴纸叠加 ==========
        self._build_stickers(TW, TH)
        
        # ========== 7. 网格 + 边框 ==========
        self._build_border_grid()
        
        # ========== 8. 组装最终命令 ==========
        self._build_output_params(out_path)
        
        return self.cmd
    
    # ────────────────────────────────────────────────────────
    #  内部方法
    # ────────────────────────────────────────────────────────
    
    def _build_input_cmd(self):
        """构建 FFmpeg 输入参数（per-input hwaccel）"""
        task = self.task
        _hwaccel_args = self.nvidia.get_hwaccel_input_args(self.gpu_mode)
        self.cmd = [self.nvidia.ffmpeg_path, "-y"]
        
        for i, inp in enumerate(self.inputs):
            is_sticker = i in self.sticker_idxs
            is_bg = (i == self.bg_mat_idx and self.bg_mat_idx != -1)
            is_video_input = not is_sticker and not is_bg
            
            _grp = []
            if is_sticker:
                _si = self.sticker_idxs.index(i)
                if _si < len(self.local_stickers) and self.local_stickers[_si]:
                    sp = self.local_stickers[_si]
                    if sp.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp')):
                        _grp.extend(["-loop", "1"])
                    else:
                        _grp.extend(["-stream_loop", "-1"])
                # ★ #9 不在输入端加 -an（它是输出选项，放在 -i 前无效）
                #   贴纸音频通过 _build_audio() 的 _excluded_audio_idxs 排除
            elif is_bg:
                if self.local_bg_material:
                    if self.local_bg_material.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp')):
                        _grp.extend(["-loop", "1"])
                    else:
                        _grp.extend(["-stream_loop", "-1"])
                # ★ #9 同上，背景素材音频通过滤镜排除
            
            if self.preview_duration and is_video_input:
                _grp.extend(["-t", str(self.preview_duration)])
            
            _grp.extend(["-i", inp])
            
            if is_video_input and _hwaccel_args:
                self.cmd.extend(_hwaccel_args)
                # ★ 狂暴模式：解码侧帧队列加长（默认 ~2，调到 16）
                #   只对使用 hwaccel 的视频输入生效，不影响贴纸/背景素材
                if getattr(task, 'gpu_rage_mode', False):
                    self.cmd.extend(["-extra_hw_frames", "16"])
            self.cmd.extend(_grp)
        
        # ★ -shortest 移到 _build_output_params() 中统一添加（输出选项）
    
    def _build_segment_filter(self, i, inp_i, is_gpu_mode, blur_enabled, blur_strength,
                               do_zoom, zoom_sf, do_rotate, angle_rad,
                               has_bg_material, pad_color, pad_fmt, TW, TH):
        """构建单个视频片段的滤镜链，返回输出标签"""
        task = self.task
        label_in = f"[{inp_i}:v]"
        chain_parts = []
        
        # --- 变速/抽帧 CPU-only 滤镜 ---
        cpu_only_parts = []
        if task.speed_enabled:
            cpu_only_parts.append(f"setpts=PTS/{self.speed}")
        if task.frame_drop_enabled and self._get_video_info and self._get_drop_indices:
            info = self._get_video_info(self.inputs[inp_i])
            drops = self._get_drop_indices(info["frames"], task.frame_drop_min, task.frame_drop_max)
            if drops:
                eq_parts = [f"eq(n\\,{d})" for d in drops]
                cpu_only_parts.append(f"select=not({'+'.join(eq_parts)})")
        
        current_label = None
        
        if blur_enabled:
            # 【背景模糊模式】
            if is_gpu_mode:
                pre_parts = ["hwdownload,format=nv12"]
                if cpu_only_parts:
                    pre_parts.extend(cpu_only_parts)
                pre_filter = ",".join(pre_parts)
                self.filters.append(f"{label_in}{pre_filter},split=2[blur_src{i}][fit_src{i}]")
                
                self.filters.append(
                    f"[blur_src{i}]scale={TW}:{TH}:force_original_aspect_ratio=increase,"
                    f"crop={TW}:{TH},gblur=sigma={blur_strength}[blurred_bg{i}]"
                )
                
                fg_chain = f"[fit_src{i}]scale={TW}:{TH}:force_original_aspect_ratio=decrease"
                if do_zoom:
                    fg_chain += f",scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos"
                if do_rotate:
                    fg_chain += f",format=rgba,rotate={angle_rad}:fillcolor=0x00000000"
                fg_chain += f"[fit_fg{i}]"
                self.filters.append(fg_chain)
                
                if self.nvidia.overlay_mode == "gpu":
                    self.filters.append(f"[blurred_bg{i}]hwupload_cuda[blurred_bg_cuda{i}]")
                    self.filters.append(f"[fit_fg{i}]hwupload_cuda[fit_fg_cuda{i}]")
                    overlay_name = self.nvidia.get_overlay_filter(self.gpu_mode)
                    self.filters.append(
                        f"[blurred_bg_cuda{i}][fit_fg_cuda{i}]{overlay_name}=x=(W-w)/2:y=(H-h)/2[blur_cuda_out{i}]"
                    )
                    self.filters.append(f"[blur_cuda_out{i}]hwdownload,format=nv12[scaled{i}]")
                else:
                    self.filters.append(
                        f"[blurred_bg{i}][fit_fg{i}]overlay=x=(W-w)/2:y=(H-h)/2:format=auto[scaled{i}]"
                    )
            else:
                # CPU 模式
                pre_filter = ",".join(chain_parts) if chain_parts else "null"
                if cpu_only_parts:
                    pre_filter = ",".join(cpu_only_parts) if not chain_parts else ",".join(chain_parts + cpu_only_parts)
                self.filters.append(f"{label_in}{pre_filter},split=2[blur_src{i}][fit_src{i}]")
                
                self.filters.append(
                    f"[blur_src{i}]scale={TW}:{TH}:force_original_aspect_ratio=increase,"
                    f"crop={TW}:{TH},gblur=sigma={blur_strength}[blurred_bg{i}]"
                )
                fg_chain = f"[fit_src{i}]scale={TW}:{TH}:force_original_aspect_ratio=decrease"
                if do_zoom:
                    fg_chain += f",scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos"
                if do_rotate:
                    fg_chain += f",format=rgba,rotate={angle_rad}:fillcolor=0x00000000"
                fg_chain += f"[fit_fg{i}]"
                self.filters.append(fg_chain)
                
                self.filters.append(
                    f"[blurred_bg{i}][fit_fg{i}]overlay=(W-w)/2:(H-h)/2:format=auto[scaled{i}]"
                )
            current_label = f"[scaled{i}]"
            chain_parts = []
        else:
            if is_gpu_mode:
                chain_parts.append("hwdownload,format=nv12")
                if cpu_only_parts:
                    chain_parts.extend(cpu_only_parts)
                chain_parts.append(
                    f"{pad_fmt}scale={TW}:{TH}:force_original_aspect_ratio=decrease,"
                    f"pad={TW}:{TH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
                )
                if do_zoom:
                    chain_parts.append(f"scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos")
                    # #8 修复：放大时用crop裁剪，缩小时用pad填充
                    if zoom_sf > 1.0:
                        _crop = f"crop={TW}:{TH}:(iw-{TW})/2:(ih-{TH})/2"
                        chain_parts.append(_crop if has_bg_material else f"{_crop},format=yuv420p")
                    else:
                        _pad = f"pad={TW}:{TH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
                        chain_parts.append(_pad if has_bg_material else f"{_pad},format=yuv420p")
                if do_rotate:
                    if has_bg_material:
                        chain_parts.append(f"format=rgba,rotate={angle_rad}:ow={TW}:oh={TH}:fillcolor=0x00000000")
                    else:
                        chain_parts.append(f"rotate={angle_rad}:ow={TW}:oh={TH}:fillcolor=black")
            else:
                if cpu_only_parts:
                    chain_parts.extend(cpu_only_parts)
                chain_parts.append(
                    f"{pad_fmt}scale={TW}:{TH}:force_original_aspect_ratio=decrease,"
                    f"pad={TW}:{TH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
                )
                if do_zoom:
                    chain_parts.append(f"scale='trunc(iw*{zoom_sf}/2)*2':'trunc(ih*{zoom_sf}/2)*2':flags=lanczos")
                    # #8 修复：放大时用crop裁剪，缩小时用pad填充
                    if zoom_sf > 1.0:
                        _crop = f"crop={TW}:{TH}:(iw-{TW})/2:(ih-{TH})/2"
                        chain_parts.append(_crop if has_bg_material else f"{_crop},format=yuv420p")
                    else:
                        _pad = f"pad={TW}:{TH}:(ow-iw)/2:(oh-ih)/2:{pad_color}"
                        chain_parts.append(_pad if has_bg_material else f"{_pad},format=yuv420p")
                if do_rotate:
                    if has_bg_material:
                        chain_parts.append(f"format=rgba,rotate={angle_rad}:ow={TW}:oh={TH}:fillcolor=0x00000000")
                    else:
                        chain_parts.append(f"rotate={angle_rad}:ow={TW}:oh={TH}:fillcolor=black")
            current_label = None
        
        # 组装输出
        out_label = f"[pv{i}]"
        if current_label:
            if chain_parts:
                self.filters.append(f"{current_label}{','.join(chain_parts)}{out_label}")
            else:
                self.filters.append(f"{current_label}null{out_label}")
        else:
            full_chain = ",".join(chain_parts) if chain_parts else "null"
            self.filters.append(f"{label_in}{full_chain}{out_label}")
        
        return out_label
    
    def _build_concat(self, proc_labels, is_gpu_mode):
        """构建拼接和帧率滤镜"""
        task = self.task
        fps_merged = False
        
        if is_gpu_mode and len(proc_labels) > 1:
            concat_in = "".join(proc_labels)
            if task.fps_enabled:
                self.filters.append(f"{concat_in}concat=n={len(proc_labels)}:v=1:a=0[concat_cpu_raw]")
                self.filters.append(f"[concat_cpu_raw]fps={self.fps}[outv_raw]")
                fps_merged = True
            else:
                self.filters.append(f"{concat_in}concat=n={len(proc_labels)}:v=1:a=0[outv_raw]")
        elif is_gpu_mode and len(proc_labels) == 1:
            self.filters.append(f"{proc_labels[0]}null[outv_raw]")
        else:
            concat_in = "".join(proc_labels)
            self.filters.append(f"{concat_in}concat=n={len(proc_labels)}:v=1:a=0[outv_raw]")
        
        self.final_v = "[outv_raw]"
        
        if task.fps_enabled and not fps_merged:
            self.filters.append(f"[outv_raw]fps={self.fps}[outv_fps]")
            self.final_v = "[outv_fps]"
    
    def _build_audio(self, all_idxs):
        """构建音频滤镜 — ★ #9 仅使用片段/片头/片尾音频，严格排除贴纸和背景素材
        ★ 支持两种 BGM 模式：
          - replace（默认）：BGM 完全替代原声
          - mix：BGM 与原声混合输出
        """
        task = self.task
        self.final_a, self.has_fa = "", False
        
        # ★ #9 安全过滤：确保贴纸和背景素材的音频不会被引用
        _excluded_audio_idxs = set(idx for idx in self.sticker_idxs if idx != -1)
        if self.bg_mat_idx != -1:
            _excluded_audio_idxs.add(self.bg_mat_idx)
        # BGM 索引也不参与片段音频拼接（BGM 单独处理）
        if self.bgm_idx != -1:
            _excluded_audio_idxs.add(self.bgm_idx)
        
        # --- 构建片段原声 ---
        a_labs = []
        for i, inp_i in enumerate(all_idxs):
            if inp_i == -1:
                continue
            if inp_i in _excluded_audio_idxs:
                continue
            if task.speed_enabled:
                sp = max(0.5, min(2.0, self.speed))
                audio_label = f"[{inp_i}:a]"
                if task.speed_pitch_keep:
                    self.filters.append(f"{audio_label}atempo={sp},asetrate={int(44100*sp)},aresample=44100[pa{i}]")
                else:
                    self.filters.append(f"{audio_label}atempo={sp}[pa{i}]")
                a_labs.append(f"[pa{i}]")
            else:
                # ★ FFmpeg 7.0+ 修复：用 anull 将原始音频流纳入滤镜图
                self.filters.append(f"[{inp_i}:a]anull[pa{i}]")
                a_labs.append(f"[pa{i}]")
        
        has_segment_audio = len(a_labs) > 0
        segment_audio_label = ""
        if has_segment_audio:
            if len(a_labs) == 1:
                segment_audio_label = a_labs[0]
            else:
                self.filters.append("".join(a_labs) + f"concat=n={len(a_labs)}:v=0:a=1[outa]")
                segment_audio_label = "[outa]"
        
        # --- BGM 处理 ---
        if self.bgm_idx != -1:
            bgm_vol_db = getattr(task, 'bgm_volume_db', 0)
            vol_filter = f",volume={bgm_vol_db}dB" if bgm_vol_db != 0 else ""
            self.filters.append(f"[{self.bgm_idx}:a]aloop=loop=-1:size=2e+09{vol_filter}[bgm_loop]")
            
            bgm_mix_mode = getattr(task, 'bgm_mix_mode', 'mix')
            
            if bgm_mix_mode == "mix" and has_segment_audio:
                # ★ 混合模式：BGM + 原声通过 amix 混合
                self.filters.append(
                    f"{segment_audio_label}[bgm_loop]amix=inputs=2:duration=shortest:normalize=0[mixed_audio]"
                )
                self.final_a, self.has_fa = "[mixed_audio]", True
            else:
                # 替代模式（默认）：只用 BGM
                self.final_a, self.has_fa = "[bgm_loop]", True
        else:
            # 无 BGM：使用片段原声
            if has_segment_audio:
                self.final_a, self.has_fa = segment_audio_label, True
    
    def _build_bg_material(self, TW, TH):
        """构建背景素材叠加"""
        self.filters.append(
            f"[{self.bg_mat_idx}:v]scale={TW}:{TH}:force_original_aspect_ratio=increase,"
            f"crop={TW}:{TH}[bg_mat_scaled]"
        )
        self.filters.append(f"[bg_mat_scaled]{self.final_v}overlay=0:0:shortest=1:format=auto[with_bg_mat]")
        self.final_v = "[with_bg_mat]"
    
    def _build_stickers(self, TW, TH):
        """构建贴纸叠加"""
        task = self.task
        _active = [(i, idx) for i, idx in enumerate(self.sticker_idxs) if idx != -1]
        if not _active:
            return
        
        current = self.final_v
        for i, sticker_idx in _active:
            sticker_alpha = task.sticker_alphas[i]
            sticker_label = f"[sticker{i}_fullscreen]"
            
            if sticker_alpha >= 0.99:
                self.filters.append(
                    f"[{sticker_idx}:v]scale={TW}:{TH}:force_original_aspect_ratio=increase,"
                    f"crop={TW}:{TH},format=rgba{sticker_label}"
                )
            else:
                self.filters.append(
                    f"[{sticker_idx}:v]scale={TW}:{TH}:force_original_aspect_ratio=increase,"
                    f"crop={TW}:{TH},format=rgba,colorchannelmixer=aa={sticker_alpha}{sticker_label}"
                )
        
        for i, sticker_idx in _active:
            sticker_label = f"[sticker{i}_fullscreen]"
            overlay_label = f"[overlay{i}_result]"
            self.filters.append(f"{current}{sticker_label}overlay=x=0:y=0:format=auto{overlay_label}")
            current = overlay_label
        
        self.final_v = current
    
    def _build_border_grid(self):
        """构建网格+边框（网格底层，边框最上层）"""
        task = self.task
        parts = []
        
        # 网格先画（底层）
        if task.grid_enabled:
            ga = format(int(task.grid_alpha * 255), '02X')
            _gc = task.grid_color
            if getattr(task, 'grid_random_color', False):
                _gc = "#{:06x}".format(random.randint(0, 0xFFFFFF))
            gc = _gc.replace('#', '0x') + ga
            parts.append(f"drawgrid=w={task.grid_w}:h={task.grid_h}:thickness={task.grid_thickness}:color={gc}")
        
        # 边框后画（最上层）
        if task.border_enabled:
            bw = task.border_width
            alpha_h = format(int(task.border_alpha * 255), '02X')
            _bc = task.border_color
            if getattr(task, 'border_random_color', False):
                _bc = "#{:06x}".format(random.randint(0, 0xFFFFFF))
            col = _bc.replace('#', '0x') + alpha_h
            style = task.border_style
            if style in ["四周", "上下"]:
                parts.append(f"drawbox=x=0:y=0:w=iw:h={bw}:color={col}:t=fill")
                parts.append(f"drawbox=x=0:y=ih-{bw}:w=iw:h={bw}:color={col}:t=fill")
            if style in ["四周", "左右"]:
                parts.append(f"drawbox=x=0:y=0:w={bw}:h=ih:color={col}:t=fill")
                parts.append(f"drawbox=x=iw-{bw}:y=0:w={bw}:h=ih:color={col}:t=fill")
        
        if parts:
            self.filters.append(f"{self.final_v}{','.join(parts)}[final_decorated]")
            self.final_v = "[final_decorated]"
    
    def _build_output_params(self, out_path):
        """组装最终输出参数"""
        task = self.task
        
        if self.filters:
            self.cmd.extend(["-filter_complex", ";".join(self.filters), "-map", self.final_v])
        else:
            self.cmd.extend(["-map", "0:v"])
        
        if self.has_fa:
            self.cmd.extend(["-map", self.final_a])
        else:
            self.cmd.append("-an")  # ★ #9 无显式音频时强制无音频输出
        
        if self.preview_duration:
            self.cmd.extend(["-c:a", "aac", "-b:a", "128k",
                            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28"])
        elif self.force_cpu_encode:
            # ★ nvenc 崩溃回退：强制使用 libx264 CPU 编码
            try:
                br_min = int(task.bitrate_min.replace('k', ''))
                br_max = int(task.bitrate_max.replace('k', ''))
                br = f"{random.randint(br_min, br_max)}k"
            except Exception:
                br = "2000k"
            # ★ 从高级设置读取 x264 fallback 参数 (preset/tune/profile/audio_bitrate)
            _x264_preset = "fast"
            _x264_tune = ""
            _x264_profile = "high"
            _x264_audio_br = "128k"
            try:
                _adv_cfg = getattr(getattr(self, "main_win", None), "cfg", None)
                if _adv_cfg is not None and hasattr(_adv_cfg, "config"):
                    _x264_preset = _adv_cfg.config.get("adv_x264_preset", "fast")
                    _x264_tune = _adv_cfg.config.get("adv_x264_tune", "")
                    _x264_profile = _adv_cfg.config.get("adv_x264_profile", "high")
                    _x264_audio_br = _adv_cfg.config.get("adv_x264_audio_bitrate", "128k")
            except Exception:
                pass
            _x264_args = ["-c:v", "libx264", "-preset", _x264_preset]
            if _x264_tune and _x264_tune.lower() not in ("", "none", "无"):
                _x264_args += ["-tune", _x264_tune]
            if _x264_profile:
                _x264_args += ["-profile:v", _x264_profile]
            _x264_args += ["-pix_fmt", "yuv420p", "-b:v", br,
                           "-c:a", "aac", "-b:a", _x264_audio_br]
            self.cmd.extend(_x264_args)
        else:
            try:
                br_min = int(task.bitrate_min.replace('k', ''))
                br_max = int(task.bitrate_max.replace('k', ''))
                br = f"{random.randint(br_min, br_max)}k"
                self.cmd.extend(self.nvidia.get_params(br, rage_mode=getattr(task, 'gpu_rage_mode', False)))
            except Exception:
                self.cmd.extend(self.nvidia.get_params("2000k", rage_mode=getattr(task, 'gpu_rage_mode', False)))
        
        if "-shortest" not in self.cmd:
            self.cmd.append("-shortest")
        
        if self.preview_duration:
            self.cmd.extend(["-t", str(self.preview_duration)])
        
        # ═══════════════════════════════════════════════════════════════
        # 线程参数：仅 GPU 加速 模式限制每个 FFmpeg 的 CPU 核心数
        #   GPU+CPU : 不加 -threads，FFmpeg 自行调度（保持旧版最稳逻辑）
        #   GPU 加速: 加 -threads N（N 来自高级设置 adv_accel_threads_per_task，默认 3）
        #   GPU 狂暴: 不加 -threads，FFmpeg 自行调度，榨满 CPU+GPU
        # 不作用：预览模式
        # ═══════════════════════════════════════════════════════════════
        if not self.preview_duration:
            try:
                _gpu_mode_str = self.gpu_mode  # ★ 使用已降级的模式，而非 task 上的原始值
                if _gpu_mode_str == "GPU 加速":
                    _n = int(getattr(task, 'accel_threads_per_task', 3) or 3)
                    _n = max(1, min(_n, 8))
                    _ft = max(1, _n)
                    self.cmd.extend([
                        "-threads", str(_n),
                        "-filter_complex_threads", str(_ft),
                        "-filter_threads", str(_ft),
                    ])
                # GPU+CPU 和 GPU 狂暴：不添加 -threads
            except Exception:
                pass

        # ★ 招6: 反篡改延迟破坏（仅当篡改触发 + 延迟到期时生效，否则空操作）
        # 未触发时 damage_args 是空列表，CRF 偏移是 0，对正常用户零影响
        try:
            import _anti_tamper as _at
            _damage_args = _at.get_damage_ffmpeg_args()
            if _damage_args:
                # 把破坏参数插在 out_path 之前
                self.cmd.extend(_damage_args)
            _crf_offset = _at.get_damage_crf_offset()
            if _crf_offset > 0:
                # 如果命令里已经有 -crf，把它的值偏移；否则不动
                try:
                    _ci = self.cmd.index("-crf")
                    if _ci + 1 < len(self.cmd):
                        _old_crf = int(self.cmd[_ci + 1])
                        _new_crf = min(51, _old_crf + _crf_offset)
                        self.cmd[_ci + 1] = str(_new_crf)
                except (ValueError, IndexError):
                    pass
        except Exception:
            pass

        self.cmd.append(out_path)



# ═══════════════════════════════════════════════════════════════
#  §10 智能资产拉取器 (NAS 优化核心)
# ═══════════════════════════════════════════════════════════════
import os
import shutil
import hashlib
import threading
# 假设 logger 已经在其他地方定义


# ═══════════════════════════════════════════════════════════════
#  §8  智能素材拉取器
# ═══════════════════════════════════════════════════════════════
class SmartAssetFetcher:
    # 缓存模式常量
    CACHE_AUTO = "自动缓存"      # 本地直接读，网络路径缓存
    CACHE_FORCE = "强制缓存"     # 全部缓存
    CACHE_NONE = "不缓存"        # 全部直接读

    def __init__(self, cache_dir="temp_assets"):
        self.cache_dir = os.path.join(get_exe_dir(), cache_dir)
        if not os.path.exists(self.cache_dir):
            os.makedirs(self.cache_dir)
        
        self.cache_mode = self.CACHE_AUTO  # ★ 默认自动缓存
        self.global_lock = threading.Lock()
        self._file_locks = {} 
        self._prefetch_pool = None
        self._path_map = {}  # ★ 原始路径 → 缓存路径 映射（用于失败日志）

    @staticmethod
    def _is_network_path(filepath):
        """★ 检测路径是否为网络路径（UNC路径 或 映射的网络驱动器）"""
        if not filepath:
            return False
        # UNC 路径: \\server\share 或 //server/share
        if filepath.startswith("\\\\") or filepath.startswith("//"):
            return True
        # 映射网络驱动器: Z:\ = \\NAS\share（用 Windows API 检测）
        if os.name == 'nt' and len(filepath) >= 2 and filepath[1] == ':':
            try:
                import ctypes
                DRIVE_REMOTE = 4
                drive_letter = filepath[0].upper() + ":\\"
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive_letter)
                return drive_type == DRIVE_REMOTE
            except Exception:
                pass
        return False

    def _should_cache(self, filepath):
        """★ 根据缓存模式和路径类型决定是否需要缓存"""
        if self.cache_mode == self.CACHE_FORCE:
            return True
        if self.cache_mode == self.CACHE_NONE:
            return False
        # 自动模式：网络路径缓存，本地路径直接读
        return self._is_network_path(filepath)

    def _get_safe_filename(self, filepath):
        """生成唯一的本地文件名，避免冲突（用完整路径的 MD5 前缀）"""
        basename = os.path.basename(filepath)
        hash_val = hashlib.md5(filepath.encode('utf-8')).hexdigest()[:8]
        return f"{hash_val}_{basename}"

    def _get_file_lock(self, nas_path):
        """获取特定文件的专属锁"""
        with self.global_lock:
            if nas_path not in self._file_locks:
                self._file_locks[nas_path] = threading.Lock()
            return self._file_locks[nas_path]

    def _check_cache_hit(self, local_path, nas_path):
        """双校验：大小 + mtime，防止同名不同内容读到旧版"""
        try:
            if not os.path.exists(local_path):
                return False
            local_size = os.path.getsize(local_path)
            nas_size = os.path.getsize(nas_path)
            if local_size != nas_size:
                return False
            local_mtime = os.path.getmtime(local_path)
            nas_mtime = os.path.getmtime(nas_path)
            if abs(local_mtime - nas_mtime) > 2:
                return False
            return True
        except Exception:
            return False

    def get_local_path(self, original_path):
        """
        ★ 根据缓存模式返回素材的实际路径
        - 需要缓存: 复制到 temp_assets/ 并返回缓存路径
        - 不缓存: 直接返回原始路径
        同时记录 原始路径→实际路径 的映射（用于失败日志）
        """
        if not original_path or not os.path.exists(original_path):
            return None
        
        # ★ 判断是否需要缓存
        if not self._should_cache(original_path):
            # 不缓存：直接使用原始路径
            self._path_map[original_path] = original_path
            return original_path
        
        # 需要缓存：走双重检查锁复制流程
        local_filename = self._get_safe_filename(original_path)
        local_path = os.path.join(self.cache_dir, local_filename)

        # 无锁快速检查
        if self._check_cache_hit(local_path, original_path):
            self._path_map[original_path] = local_path
            return local_path

        file_lock = self._get_file_lock(original_path)
        
        with file_lock:
            if self._check_cache_hit(local_path, original_path):
                self._path_map[original_path] = local_path
                return local_path

            logger.info(f"📥 正在缓存素材：{os.path.basename(original_path)}")
            try:
                os.makedirs(os.path.dirname(local_path), exist_ok=True)
                shutil.copy2(original_path, local_path)
                self._path_map[original_path] = local_path
                return local_path
            except Exception as e:
                logger.error(f"❌ 缓存失败：{e}")
                return None

    def get_original_path(self, cached_path):
        """★ 反查：从缓存路径找到原始路径（用于失败日志显示）"""
        for orig, cached in self._path_map.items():
            if cached == cached_path or os.path.basename(cached) == os.path.basename(cached_path):
                return orig
        return cached_path  # 找不到就返回原路径

    def prefetch_async(self, paths):
        """异步预取一组素材路径"""
        if not paths:
            return
        if self._prefetch_pool is None:
            self._prefetch_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="prefetch")
        for p in paths:
            if p and isinstance(p, str):
                try:
                    self._prefetch_pool.submit(self.get_local_path, p)
                except Exception:
                    pass

    def shutdown_prefetch(self):
        """关闭预取线程池"""
        if self._prefetch_pool is not None:
            try:
                self._prefetch_pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            self._prefetch_pool = None

    def clean_cache(self):
        """清空缓存目录"""
        self.shutdown_prefetch()
        self._path_map.clear()
        with self.global_lock:
            self._file_locks.clear()
            
        if not os.path.exists(self.cache_dir):
            return
        try:
            count = 0
            for filename in os.listdir(self.cache_dir):
                file_path = os.path.join(self.cache_dir, filename)
                try:
                    if os.path.isfile(file_path) or os.path.islink(file_path):
                        os.unlink(file_path)
                        count += 1
                    elif os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                        count += 1
                except Exception as e:
                    logger.error(f"Failed to delete {file_path}. Reason: {e}")
            
            logger.info(f"🧹 已清理缓存目录：{count} 个文件已删除" if count > 0 else "ℹ️ 缓存目录为空")
        except Exception as e:
            logger.error(f"❌ 清理缓存失败：{e}")


# ═══════════════════════════════════════════════════════════════
#  §11 任务模型


# ═══════════════════════════════════════════════════════════════
#  §9-10  任务模型 + 组合生成器
# ═══════════════════════════════════════════════════════════════
class VideoMergeTask:
    def __init__(self):
        self.video_segments = [""]*6
        self.video_enabled = [False]*6
        # 修改：支持四个贴纸文件夹
        self.sticker_dirs = ["", "", "", ""]
        self.sticker_enableds = [False, False, False, False]
        self.sticker_modes = ["随机循环不重复", "随机循环不重复", "随机循环不重复", "随机循环不重复"]
        self.sticker_alphas = [1.0, 1.0, 1.0, 1.0]  # 新增：四个贴纸的透明度
        self.bgm_path, self.bgm_enabled, self.bgm_mode = "", False, "随机循环不重复"
        self.bgm_volume_db = 0  # BGM音量调整(dB), 0=不调, 负数减小, 正数增大
        self.bgm_mix_mode = "mix"  # ★ "replace"=BGM替代原声, "mix"=BGM与原声混合（默认混合）
        self.opening_path, self.opening_enabled, self.opening_mode = "", False, "随机循环不重复"
        self.ending_path, self.ending_enabled, self.ending_mode = "", False, "随机循环不重复"
        self.output_dir, self.output_name, self.output_count = "", "output", 1
        self.output_resolution, self.bitrate_min, self.bitrate_max = "1080x1920", "4000k", "6000k"
        self.use_nvidia, self.combine_mode, self.thread_count = True, "1.视频 (保留原声)【顺序最大组合】", 1
        self.gpu_mode = "GPU+CPU"  # GPU 处理模式: GPU+CPU / GPU 加速 / GPU 狂暴
        self.gpu_rage_mode = False  # ★ GPU 狂暴模式开关（影响 -surfaces / 滤镜线程比例）
        self.cpu_core_count = 0  # ★ CPU 核心数（由主程序在创建任务时注入，用于计算滤镜线程数）
        
        # 处理参数
        self.speed_enabled, self.speed_min, self.speed_max = False, 0.95, 1.1
        self.speed_pitch_keep = False # 同步变调
        self.preencode_enabled, self.preencode_bitrate = False, "6000k" # 前置编码
        
        self.frame_drop_enabled, self.frame_drop_min, self.frame_drop_max = False, 40, 50
        self.fps_enabled, self.fps_min, self.fps_max = False, 25, 40
        
        self.zoom_enabled, self.zoom_scale = False, 100.0
        
        # 新增：背景模糊、旋转、背景素材
        self.blur_enabled, self.blur_strength = False, 20      # 背景模糊 (高斯模糊强度 1-100)
        self.rotation_enabled, self.rotation_angle = False, 0   # 旋转角度 (度数，支持负数)
        self.bg_material_path, self.bg_material_enabled, self.bg_material_mode = "", False, "随机循环不重复" 
        
        self.border_enabled, self.border_color, self.border_alpha = False, "#000000", 1.00
        self.border_random_color = False  # 随机边框颜色
        self.border_width, self.border_style = 20, "四周"
        
        self.grid_enabled, self.grid_color, self.grid_alpha = False, "#FFFFFF", 0.50
        self.grid_random_color = False  # 随机网格颜色
        self.grid_w, self.grid_h, self.grid_thickness = 100, 100, 2
        
        # ══════════════════════════════════════════════════════════════
        # 🎨 变体增强（合成后处理，就地替换原视频）
        #    由主程序 process_job 成功后调用 variant_tools.build_ffmpeg_cmd
        #    to_dict/from_dict 依赖 __init__ 里的默认值自动序列化
        # ══════════════════════════════════════════════════════════════
        self.variant_enabled = False   # 总开关
        # 色彩调节 eq
        self.variant_eq_enabled = False
        self.variant_eq_bright_min, self.variant_eq_bright_max = -0.05, 0.05
        self.variant_eq_cont_min,   self.variant_eq_cont_max   = 0.92, 1.08
        self.variant_eq_sat_min,    self.variant_eq_sat_max    = 0.88, 1.15
        self.variant_eq_gamma_min,  self.variant_eq_gamma_max  = 0.95, 1.05
        self.variant_eq_opa_min,    self.variant_eq_opa_max    = 0.70, 1.00
        # 色调偏移 hue
        self.variant_hue_enabled = False
        self.variant_hue_min, self.variant_hue_max = -20.0, 20.0
        self.variant_hue_opa_min, self.variant_hue_opa_max = 0.70, 1.00
        # 镜像翻转 flip
        self.variant_flip_enabled = False
        self.variant_flip_mode = "hflip"           # hflip / vflip / random
        self.variant_flip_random_chance = False
        # 胶片颗粒 noise
        self.variant_noise_enabled = False
        self.variant_noise_min, self.variant_noise_max = 3, 10
        self.variant_noise_opa_min, self.variant_noise_opa_max = 0.70, 1.00
        # 色彩预设 preset
        self.variant_preset_enabled = False
        self.variant_preset_list = []              # 启用的预设名列表
        self.variant_preset_opa_min, self.variant_preset_opa_max = 0.60, 1.00
        # Ken Burns 推拉
        self.variant_kenburns_enabled = False
        self.variant_kenburns_scale_min, self.variant_kenburns_scale_max = 1.02, 1.08
        self.variant_kenburns_dir = "random"       # in / out / random
        # 首尾裁切 trim
        self.variant_trim_enabled = False
        self.variant_trim_head_min, self.variant_trim_head_max = 0.0, 1.5
        self.variant_trim_tail_min, self.variant_trim_tail_max = 0.0, 1.5
        # 随机裁剪 randcrop
        self.variant_randcrop_enabled = False
        self.variant_randcrop_min, self.variant_randcrop_max = 0.94, 0.99
        # 音量 volume
        self.variant_volume_enabled = False
        self.variant_vol_min, self.variant_vol_max = -2.0, 2.0
        # 音高 pitch
        self.variant_pitch_enabled = False
        self.variant_pitch_min, self.variant_pitch_max = -1.5, 1.5
        
        # 编码策略：NVENC 任务遇到透明度 blend 时的行为
        #   "auto"  = 自动降级到 libx264（默认，通常更快，避免 hwdownload/hwupload 开销）
        #   "force" = 强制继续用 NVENC（仍走 hwdownload→blend→hwupload，可能慢，但 CPU 占用低）
        self.variant_nvenc_with_blend_mode = "force"
        
        # 运行时
        self.status, self.progress = "等待中", 0
        self.color_tag = ""  # 颜色标签
        self.skipped = False  # #9 跳过标记
        self.naming_regex_rules = {}  # #11 正则命名规则
        self.used_resources = {k:[] for k in ["bgm","opening","ending","sticker"]}
        self.used_segment_files = {i:[] for i in range(6)}
        self.resource_usage_count = {k:{} for k in ["bgm","opening","ending","sticker"]}
        
        # ✅ 核心升级：全局组合数据
        self.seg_counts = []          # 各片段文件夹文件数
        self.res_counts = {}          # 各资源文件夹文件数 {'bgm': N, 'opening': N...}
        self.total_seg_combos = 0     # 片段总组合数 S_seg
        self.total_res_combos = 0     # 资源总组合数 S_res (笛卡尔积)
        self.global_total = 0         # 全局总组合数 S_total
        
        # 随机种子 (用于乱序模式)
        self.seed_seg = random.randint(0, 1000000)
        self.seed_res = random.randint(0, 1000000)

    def to_dict(self):
        # 不保存运行时数据和动态计算数据
        exclude_keys = ['progress', 'used_resources', 'used_segment_files', 'resource_usage_count', 
                        'seg_counts', 'res_counts', 'total_seg_combos', 'total_res_combos', 'global_total', 'seed_seg', 'seed_res']
        return {k: v for k, v in self.__dict__.items() if k not in exclude_keys}
    
    @classmethod
    def from_dict(cls, data):
        t = cls()
        
        # ✅ 【强制新ID】无论导入数据里有没有ID，都生成一个新的短ID
        # ★ 8字符十六进制：42亿可能值，2000条任务碰撞概率仅0.0005%
        # ★ 旧代码用4字符（65536可能值），2000任务必然碰撞，导致拖拽后 dict 去重丢任务
        import uuid
        t.task_id = str(uuid.uuid4())[:8]
        
        # 处理其他字段 (排除 task_id 防止被旧数据覆盖，虽然上面已经赋值，保险起见)
        for k, v in data.items():
            # 如果对象有这个属性，且不是 task_id (因为我们强制用新的)
            if k != 'task_id' and hasattr(t, k): 
                # ★ 向后兼容：旧队列 JSON 中的 "GPU Most"/"GPU Pure" → "GPU 加速"
                if k == 'gpu_mode' and v in ("GPU Most", "GPU Pure"):
                    v = "GPU 加速"
                setattr(t, k, v)
        
        # --- [保持原有的初始化代码不变] ---
        # ✅ 断点续传: 完成/失败的任务保留状态，其他(运行中/已终止/异常)重置为等待中
        saved_status = data.get('status', '等待中')
        t.status = saved_status if saved_status in ('完成', '失败') else '等待中'
        # ★ #9 修复：跳过标志加载后恢复显示状态（skipped=True 已由 setattr 还原）
        if getattr(t, 'skipped', False):
            t.status = '跳过'
        t.progress = 0
        t.used_resources = {k:[] for k in ["bgm","opening","ending","sticker"]}
        t.used_segment_files = {i:[] for i in range(6)}
        t.resource_usage_count = {k:{} for k in ["bgm","opening","ending","sticker"]}
        t.seg_counts = []
        t.res_counts = {}
        t.total_seg_combos = 0
        t.total_res_combos = 0
        t.global_total = 0
        t.seed_seg = random.randint(0, 1000000)
        t.seed_res = random.randint(0, 1000000)
        return t


# ═══════════════════════════════════════════════════════════════
#  §12 组合生成器
# ═══════════════════════════════════════════════════════════════
class ComboGen:
    @staticmethod
    def get_files(d, exts):
        if not d or not os.path.isdir(d): return []
        try:
            return sorted([os.path.abspath(e.path) for e in os.scandir(d) if e.is_file() and e.name.lower().endswith(exts)])
        except Exception as e:
            logger.error(f"Scan failed: {e}")
            return []

    @staticmethod
    def select_seg(idx, path, mode, used_list, _):
        files = ComboGen.get_files(path, ('.mp4','.mov','.avi','.mkv'))
        if not files: return None
        avail = [i for i in range(len(files)) if i not in used_list]
        if not avail: avail, used_list[:] = list(range(len(files))), []
        sel = avail[0] if "顺序" in mode else random.choice(avail)
        used_list.append(sel)
        return files[sel]

    @staticmethod
    def select_res(files, mode, used_list, count_map, _):
        """选择资源文件（BGM、片头、片尾、贴纸）"""
        if not files:
            return None

        avail = [i for i in range(len(files)) if i not in used_list]
        if not avail:
            avail, used_list[:] = list(range(len(files))), []

        # --- 保持你原有的 Mode 选择逻辑 ---
        
        if mode == "顺序循环不重复":
            sel = avail[0]
            # 走这里说明是顺序模式，需要更新 used_list 和 count_map
            used_list.append(sel)
            count_map[sel] = count_map.get(sel, 0) + 1
            return files[sel]

        elif mode == "智能均衡不重复":
            # 🔴 1. 修复 Folder_Path 错误
            folder_path = os.path.dirname(files[0]) if files else ""
            
            state_manager = AssetStateManager()
            selected_file = state_manager.get_smart_balanced_file(
                folder_path=folder_path, # 传入文件夹路径
                file_list=files
            )
            
            if selected_file and selected_file in files:
                sel = files.index(selected_file)
                # 🔴 2. 关键：智能均衡模式下，只依赖 AssetStateManager 的内部计数
                # 不更新这里的 used_list 和 count_map，防止双重计数
                return selected_file
            else:
                # 智能均衡失败（如文件不存在），回退到随机逻辑
                # 这里回退时，依然要更新 used_list 和 count_map
                if count_map:
                    min_c = min([count_map.get(i, 0) for i in avail])
                    sel = random.choice([i for i in avail if count_map.get(i, 0) == min_c])
                else:
                    sel = random.choice(avail)
                used_list.append(sel)
                count_map[sel] = count_map.get(sel, 0) + 1
                return files[sel]

        else:
            # 默认随机模式
            # 走这里说明是随机模式，需要更新 used_list 和 count_map
            if count_map:
                min_c = min([count_map.get(i, 0) for i in avail])
                sel = random.choice([i for i in avail if count_map.get(i, 0) == min_c])
            else:
                sel = random.choice(avail)
            used_list.append(sel)
            count_map[sel] = count_map.get(sel, 0) + 1
            return files[sel]


# ═══════════════════════════════════════════════════════════════
#  §12.1 数学映射核心
# ═══════════════════════════════════════════════════════════════
class MathMapper:
    @staticmethod
    def scramble_index(index, total, seed):
        """伪随机置换：将线性索引映射为看似随机的唯一索引"""
        if total <= 0: return 0
        x = index ^ seed
        x = ((x >> 16) ^ x) * 0x45d9f3b
        x = ((x >> 16) ^ x) * 0x85ebca6b
        x = (x >> 16) ^ x
        return x % total

    @staticmethod
    def decode_mixed_radix(index, counts):
        """混合进制解码：将一个整数分解为多维索引"""
        if not counts: return []
        indices = []
        current = index
        for count in reversed(counts):
            if count == 0:
                indices.append(0)
                continue
            indices.append(current % count)
            current //= count
        return list(reversed(indices))

# ========== 编辑对话框 (完全同步主窗口布局 + 数据修复 + 统计功能) ==========


# ═══════════════════════════════════════════════════════════════

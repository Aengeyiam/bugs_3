# capture_manager.py —— 自动化数据采集管理器
# 管理 mitmdump 子进程生命周期 + 系统代理开关（Windows 自动，Mac/Linux 提示手动）
import os
import sys
import time
import signal
import socket
import subprocess
import threading
from pathlib import Path

from config import PROJECT_DIR, RAW_CSV, PROXY_HOST, PROXY_PORT, SUPPORTS_SYSTEM_PROXY, IS_WINDOWS, IS_MAC, IS_LINUX

# ---------- 配置 ----------
SCRIPTS_DIR = PROJECT_DIR
ADDON_SCRIPT = str(SCRIPTS_DIR / "comment_crawler.py")
LISTEN_PORT = PROXY_PORT

# mitmdump 查找策略：优先 venv，其次系统 PATH
_VENV_BIN = "Scripts" if IS_WINDOWS else "bin"
_VENV_MITMDUMP = str(SCRIPTS_DIR / ".venv" / _VENV_BIN / ("mitmdump.exe" if IS_WINDOWS else "mitmdump"))
MITMDUMP = _VENV_MITMDUMP if os.path.exists(_VENV_MITMDUMP) else "mitmdump"


class CaptureManager:
    """单例管理器 — 控制 mitmdump 进程和系统代理。"""

    def __init__(self):
        self._process = None
        self._running = False
        self._start_time = None
        self._prev_proxy_enable = None
        self._prev_proxy_server = None
        self._stdout_thread = None
        self._comment_count_start = 0

    # ==================== 辅助：检测进程是否存活 ====================
    def _is_process_alive(self) -> bool:
        """检查 mitmdump 子进程是否仍在运行。"""
        if not self._process:
            return False
        return self._process.poll() is None

    def _auto_recover_if_zombie(self):
        """自动检测并清理僵尸状态：_running=True 但进程已死。"""
        if self._running and not self._is_process_alive():
            print(f"[CaptureManager] 检测到僵尸状态，自动恢复...")
            self._cleanup_process()
            self._running = False
            # 尝试恢复代理，避免代理残留
            try:
                self._set_windows_proxy(False)
            except Exception:
                pass

    # ==================== 生命周期 ====================
    def start(self) -> dict:
        """启动采集。"""
        # 先进行僵尸状态自动恢复
        self._auto_recover_if_zombie()

        if self._running:
            return {"ok": False, "error": "采集已在运行中"}

        # 检查 mitmproxy 是否安装
        if not SUPPORTS_SYSTEM_PROXY:
            # 非 Windows 平台：提示用户手动配置代理
            pass

        try:
            return self._start_impl()
        except Exception as e:
            self._cleanup_process()
            self._running = False
            if SUPPORTS_SYSTEM_PROXY:
                try:
                    self._set_windows_proxy(False)
                except Exception:
                    pass
            return {"ok": False, "error": f"启动采集失败: {str(e)}"}

    def _start_impl(self) -> dict:
        # 1) 记录采集开始时的评论数
        self._comment_count_start = self._count_csv_rows()

        # 2) 查找 mitmdump
        mdm = MITMDUMP
        if not os.path.exists(mdm):
            mdm = "mitmdump"

        # 3) 先终止可能残留的旧进程（self._process 管着的）
        self._cleanup_process()
        # 4) 再强制清除端口上任何残留的 mitmdump（不管是不是自己管的）
        self._kill_process_on_port(LISTEN_PORT)

        # 5) 启动子进程
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            self._process = subprocess.Popen(
                [mdm, "-s", ADDON_SCRIPT, "-p", str(LISTEN_PORT), "--no-http2", "--set", "block_global=false"],
                cwd=str(SCRIPTS_DIR),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except FileNotFoundError:
            return {"ok": False, "error": "找不到 mitmdump。请先安装：pip install mitmproxy"}
        except OSError as e:
            return {"ok": False, "error": f"无法启动 mitmdump (OS错误): {e}"}

        # 6) 等待端口就绪
        if not self._wait_port_ready(timeout=10):
            return_code = self._process.poll()
            err_msg = f"mitmdump 启动超时，端口 {LISTEN_PORT} 未就绪"
            if return_code is not None:
                err_msg += f" (进程已退出，返回码: {return_code})"
            self._cleanup_process()
            return {"ok": False, "error": err_msg}

        self._running = True
        self._start_time = time.time()

        # 7) 读取后台输出
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stdout_thread.start()

        # 8) 设置系统代理（仅 Windows 自动，其他平台提示手动）
        proxy_result = True
        if SUPPORTS_SYSTEM_PROXY:
            try:
                proxy_result = self._set_windows_proxy(True)
            except Exception as e:
                self.stop()
                return {"ok": False, "error": f"系统代理设置失败: {str(e)}"}
        else:
            proxy_msg = (
                f"请手动配置系统代理: {PROXY_HOST}:{LISTEN_PORT}\n"
                f"Mac: 系统偏好设置 > 网络 > 高级 > 代理 > Web代理(HTTP)\n"
                f"Linux: export http_proxy=http://{PROXY_HOST}:{LISTEN_PORT}"
            )
            print(f"[CaptureManager] {proxy_msg}")

        return {
            "ok": True,
            "port": LISTEN_PORT,
            "proxy_address": f"{PROXY_HOST}:{LISTEN_PORT}",
            "proxy_set": proxy_result,
            "proxy_auto": SUPPORTS_SYSTEM_PROXY,
            "started_at": self._start_time,
        }

    def stop(self) -> dict:
        """停止采集。即使检测到僵尸状态也彻底清理。"""
        # 自动恢复僵尸状态
        self._auto_recover_if_zombie()

        if not self._running:
            # 仍尝试恢复代理（可能上次崩溃没恢复）
            if SUPPORTS_SYSTEM_PROXY:
                self._set_windows_proxy(False)
            return {"ok": False, "error": "采集未在运行"}

        # 记录停止前的统计
        elapsed = time.time() - (self._start_time or time.time())
        new_count = self._count_csv_rows() - self._comment_count_start

        # 1) 恢复系统代理（先恢复代理，再杀进程）
        proxy_result = True
        if SUPPORTS_SYSTEM_PROXY:
            try:
                proxy_result = self._set_windows_proxy(False)
            except Exception:
                pass

        # 2) 终止 mitmdump
        self._cleanup_process()
        self._kill_process_on_port(LISTEN_PORT)

        self._running = False

        return {
            "ok": True,
            "proxy_restored": proxy_result,
            "elapsed_seconds": round(elapsed, 1),
            "new_comments_captured": max(0, new_count),
            "total_raw_comments": self._count_csv_rows(),
        }

    def status(self) -> dict:
        """返回当前采集状态。自动检测僵尸进程。"""
        if self._running and not self._is_process_alive():
            self._running = False
            self._process = None

        base = {
            "running": False,
            "port": LISTEN_PORT,
            "proxy_address": f"{PROXY_HOST}:{LISTEN_PORT}",
            "proxy_auto": SUPPORTS_SYSTEM_PROXY,
            "elapsed_seconds": 0,
            "total_raw_comments": self._count_csv_rows(),
            "new_since_start": 0,
        }
        if not self._running:
            return base
        elapsed = time.time() - (self._start_time or time.time())
        current_total = self._count_csv_rows()
        base["running"] = True
        base["elapsed_seconds"] = round(elapsed, 1)
        base["total_raw_comments"] = current_total
        base["new_since_start"] = max(0, current_total - self._comment_count_start)
        return base

    # ==================== 内部 ====================
    def _cleanup_process(self):
        """清理 self._process 管理的子进程。"""
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=3)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
        self._process = None

    def _kill_process_on_port(self, port: int):
        """强制杀掉占用指定端口的任何进程（Windows）。用于清理残留的 mitmdump。"""
        if sys.platform != "win32":
            # Unix: 使用 fuser 或 lsof
            try:
                subprocess.run(["fuser", "-k", f"{port}/tcp"], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            return
        try:
            # 用 netstat 找出占用端口的 PID
            result = subprocess.run(
                ["netstat", "-ano"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.split("\n"):
                if f":{port}" in line and "LISTENING" in line:
                    parts = line.strip().split()
                    if parts:
                        pid = parts[-1]
                        if pid.isdigit():
                            try:
                                subprocess.run(
                                    ["taskkill", "/F", "/PID", pid],
                                    capture_output=True, timeout=5
                                )
                            except Exception:
                                pass
        except Exception:
            pass

    def _count_csv_rows(self) -> int:
        """统计 raw_comments.csv 当前行数（不含表头）。逐行读取避免内存溢出。"""
        path = RAW_CSV
        if not os.path.exists(path):
            return 0
        try:
            count = 0
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for i, line in enumerate(f):
                    if i == 0:
                        if line.startswith("\ufeff"):
                            line = line[1:]
                        continue
                    if line.strip():
                        count += 1
            return count
        except Exception:
            return 0

    def _wait_port_ready(self, timeout=10) -> bool:
        """等待 mitmdump 端口就绪。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1)
                s.connect(("127.0.0.1", LISTEN_PORT))
                s.close()
                return True
            except (ConnectionRefusedError, OSError):
                time.sleep(0.5)
        return False

    def _read_stdout(self):
        """后台读取 mitmdump 输出。"""
        if not self._process:
            return
        try:
            for line in self._process.stdout:
                if not self._running:
                    break
        except Exception:
            pass

    # ==================== Windows 代理 ====================
    def _save_current_proxy(self):
        """仅在首次调用时保存当前系统代理状态。非 Windows 跳过。"""
        if self._prev_proxy_enable is not None:
            return
        if not SUPPORTS_SYSTEM_PROXY:
            self._prev_proxy_enable = 0
            self._prev_proxy_server = ""
            return
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                0, winreg.KEY_READ,
            )
            try:
                current_enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
            except FileNotFoundError:
                current_enable = 0
            try:
                current_server, _ = winreg.QueryValueEx(key, "ProxyServer")
            except FileNotFoundError:
                current_server = ""

            winreg.CloseKey(key)

            # 如果当前代理就是我们的 mitmdump 代理，不保存（这是上次崩溃的残留）
            if current_enable and f"127.0.0.1:{LISTEN_PORT}" in str(current_server):
                self._prev_proxy_enable = 0
                self._prev_proxy_server = ""
            else:
                self._prev_proxy_enable = current_enable
                self._prev_proxy_server = current_server or ""
        except Exception:
            self._prev_proxy_enable = 0
            self._prev_proxy_server = ""

    def _set_windows_proxy(self, enable: bool) -> bool:
        """通过注册表设置/取消 Windows 系统代理 (WinINET)。非 Windows 返回 True（无操作）。

        WinINET 的 InternetSetOptionW 在系统代理状态不一致时可能间歇性挂起，
        因此放在单独线程中带超时执行，避免阻塞整个 Flask 请求。
        """
        if not SUPPORTS_SYSTEM_PROXY:
            return True  # 非 Windows，无需操作
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                0, winreg.KEY_READ | winreg.KEY_SET_VALUE,
            )

            if enable:
                # 首次启用前保存原始配置（只保存一次）
                self._save_current_proxy()

                # 设置新值: 代理指向 mitmdump，绕过本地地址
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"127.0.0.1:{LISTEN_PORT}")
                # 设置绕过列表：本地地址 + Flask 自身
                try:
                    winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ,
                                      "localhost;127.*;192.168.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.20.*;172.21.*;172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;172.28.*;172.29.*;172.30.*;172.31.*;<local>")
                except Exception:
                    pass
            else:
                # 恢复旧值
                restore_enable = self._prev_proxy_enable if self._prev_proxy_enable is not None else 0
                restore_server = self._prev_proxy_server if self._prev_proxy_server is not None else ""
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, restore_enable)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, restore_server)
                # 恢复绕过列表（设为空或删除）
                try:
                    winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, "")
                except Exception:
                    pass

            winreg.CloseKey(key)

            # 通知系统配置变更 —— 带超时保护，防止 WinINET 挂起
            self._notify_wininet_proxy_change(timeout=3)
            return True

        except Exception as e:
            # 注册表操作失败
            return False

    @staticmethod
    def _notify_wininet_proxy_change(timeout: float = 3):
        """通知 Windows WinINET 代理已变更。在独立线程中执行，带超时保护。

        如果 InternetSetOptionW 挂起（系统代理状态异常时可能发生），
        超时后放弃等待，不阻塞主流程。注册表已经更新，下次浏览器重启会生效。
        """
        done = [False]

        def _call():
            try:
                import ctypes
                ctypes.windll.wininet.InternetSetOptionW(0, 39, 0, 0)
                ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)
                done[0] = True
            except Exception:
                pass

        if sys.platform != "win32":
            return

        t = threading.Thread(target=_call, daemon=True)
        t.start()
        t.join(timeout=timeout)
        if not done[0]:
            # WinINET 调用超时 —— 不严重，注册表已经更新，只是通知没送达
            pass


# ---------- 全局单例 ----------
_capture = None


def get_capture_manager() -> CaptureManager:
    global _capture
    if _capture is None:
        _capture = CaptureManager()
    return _capture

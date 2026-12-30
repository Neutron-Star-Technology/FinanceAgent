# -*- coding: utf-8 -*-
"""启停后端服务（供 gmr.cmd 调用）：python -m app.tools.service start|stop|status。"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

from .. import config
from .deps import ensure_deps


def _base_url() -> str:
    return f"http://{config.HOST}:{config.PORT}"


def _health(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(_base_url() + "/api/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _read_pid():
    p = config.RUN_DIR / "backend.pid"
    try:
        return int(p.read_text(encoding="utf-8").strip())
    except Exception:  # noqa: BLE001
        return None


def _alive(pid: int) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                 capture_output=True, text=True, timeout=10).stdout
            return str(pid) in out
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def cmd_start() -> int:
    if _health():
        print(f"[GMR] 后台已在运行：{_base_url()}" + (f"（PID {_read_pid()}）" if _read_pid() else ""))
        return 0
    if ensure_deps() != 0:
        print("[GMR] 启动失败：运行依赖未就绪")
        return 1
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    config.RUN_DIR.mkdir(parents=True, exist_ok=True)
    log_path = config.LOG_DIR / "backend.log"
    logf = open(log_path, "ab")
    logf.write(f"\n===== start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n".encode("utf-8"))
    logf.flush()
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    kwargs = dict(cwd=str(config.BACKEND_DIR), stdout=logf, stderr=subprocess.STDOUT,
                  stdin=subprocess.DEVNULL, env=env)
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    proc = subprocess.Popen([sys.executable, "-m", "app.main"], **kwargs)
    for _ in range(60):
        if _health(0.8):
            print(f"[GMR] 启动成功：{_base_url()}  日志：{log_path}")
            return 0
        if proc.poll() is not None:
            print(f"[GMR] 启动失败：后端进程已退出（退出码 {proc.returncode}），请查看日志 {log_path}")
            return 1
        time.sleep(0.5)
    print(f"[GMR] 启动失败：30 秒内健康检查未通过，请查看日志 {log_path}")
    return 1


def cmd_stop() -> int:
    pid = _read_pid()
    if not _health() and not _alive(pid):
        print("[GMR] 后台未在运行")
        try:
            (config.RUN_DIR / "backend.pid").unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        return 0
    if _health():
        try:
            req = urllib.request.Request(_base_url() + "/api/system/shutdown", data=b"{}",
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=3).read()
        except Exception:  # noqa: BLE001
            pass
        for _ in range(24):
            if not _health(0.6):
                break
            time.sleep(0.5)
    if not _health():
        try:
            (config.RUN_DIR / "backend.pid").unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        print("[GMR] 已关闭后台服务，端口已释放")
        return 0
    # 仍存活：强制结束
    if pid and _alive(pid):
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)
        else:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        time.sleep(1.0)
    if _health(0.6):
        print("[GMR] 关闭失败：端口仍在监听，请手动检查进程")
        return 1
    try:
        (config.RUN_DIR / "backend.pid").unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
    print("[GMR] 已强制关闭后台服务，端口已释放")
    return 0


def cmd_status() -> int:
    health = _health()
    pid = _read_pid()
    if health:
        print(f"[GMR] 运行中：{_base_url()}（PID {pid or '未知'}）")
        return 0
    print("[GMR] 未运行")
    return 3


def main(argv: list[str]) -> int:
    cmd = (argv[1] if len(argv) > 1 else "").lower()
    if cmd == "start":
        return cmd_start()
    if cmd == "stop":
        return cmd_stop()
    if cmd == "status":
        return cmd_status()
    print("用法: python -m app.tools.service start|stop|status")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))

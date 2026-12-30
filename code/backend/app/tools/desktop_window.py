# -*- coding: utf-8 -*-
"""桌面窗口实现：用本机 Edge/Chrome 的 --app 模式打开独立应用窗口（无地址栏/无标签页）。

由 gmr-desktop.cmd start 调用（`python -m app.tools.desktop_window`）：
- 使用独立 user-data-dir（runtime/desktop_profile_<port>），浏览器进程生命周期跟随窗口；
- 若后台由本次桌面脚本启动（GMR_STARTED_BACKEND=1），窗口关闭后自动停止后台；
- 后台原本已在运行（GMR_STARTED_BACKEND=0）时，关闭窗口不影响后台；
- 支持 --smoke / GMR_DESKTOP_SMOKE=1：打开数秒后自动关闭（自动化验证用，不常驻）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

from .. import config
from ..snapshot.png_headless import find_browser


def _log(msg: str) -> None:
    print("[GMR-Desktop] " + msg, flush=True)


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _shutdown_backend(port: int) -> bool:
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/system/shutdown", data=b"{}",
            headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:  # noqa: BLE001
        pass
    for _ in range(12):
        if not _health(port):
            return True
        time.sleep(0.5)
    return not _health(port)


def main(argv: list[str]) -> int:
    port = config.PORT
    started = os.environ.get("GMR_STARTED_BACKEND") == "1"
    smoke = os.environ.get("GMR_DESKTOP_SMOKE") == "1" or "--smoke" in argv
    browser = find_browser()
    if not browser:
        _log("未找到本机 Edge/Chrome 浏览器，无法打开桌面窗口")
        return 1
    url = os.environ.get("GMR_DESKTOP_URL") or f"http://127.0.0.1:{port}/"
    profile = config.RUNTIME_DIR / f"desktop_profile_{port}"
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        browser, "--app=" + url, f"--user-data-dir={profile}",
        "--no-first-run", "--no-default-browser-check", "--disable-extensions",
        "--window-size=1440,900",
    ]
    _log(f"opening browser app window ({os.path.basename(browser)}): {url} "
         f"startedBackend={started} smoke={smoke}")
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if smoke:
            time.sleep(4.0)
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True, timeout=15)
            else:
                proc.terminate()
        proc.wait()
    except Exception:  # noqa: BLE001
        pass
    finally:
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:  # noqa: BLE001
            pass
    _log("desktop window closed")
    if started:
        _log("closing desktop window -> stopping backend ...")
        ok = _shutdown_backend(port)
        _log("backend stopped" if ok else "backend stop timeout")
    else:
        _log("backend not started by desktop script, keep running")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

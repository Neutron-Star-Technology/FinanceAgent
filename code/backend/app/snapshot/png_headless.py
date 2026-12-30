# -*- coding: utf-8 -*-
"""PNG 截图：调用本机 Edge/Chrome 无头模式（不引入额外依赖）。"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def _candidates() -> list[str]:
    cands: list[str] = []
    if os.name == "nt":
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        cands += [
            os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
        ]
    for name in ("msedge", "google-chrome", "chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    return cands


def find_browser() -> str | None:
    for c in _candidates():
        if c and Path(c).is_file():
            return c
    return None


def capture_png(url: str, out_path: Path, viewport: str = "1600x1000") -> None:
    browser = find_browser()
    if not browser:
        raise RuntimeError("未找到本机 Edge/Chrome 浏览器，无法生成 PNG 快照；可改用 format=html")
    try:
        w, h = viewport.lower().split("x")
        width, height = int(w), int(h)
    except Exception:  # noqa: BLE001
        width, height = 1600, 1000
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_profile = tempfile.mkdtemp(prefix="gmr_headless_")
    cmd = [
        browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", "--no-default-browser-check", "--disable-extensions",
        "--disable-background-networking", "--disable-sync",
        f"--user-data-dir={tmp_profile}",
        f"--window-size={width},{height}",
        "--virtual-time-budget=8000",
        f"--screenshot={str(out_path)}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
    finally:
        shutil.rmtree(tmp_profile, ignore_errors=True)
        # 清理无头浏览器可能残留的临时输出
    if not out_path.exists() or out_path.stat().st_size == 0:
        stderr = (proc.stderr or b"").decode("utf-8", "ignore")[:400]
        raise RuntimeError(f"无头浏览器截图失败（退出码 {proc.returncode}）：{stderr}")

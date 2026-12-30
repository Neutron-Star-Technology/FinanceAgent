# -*- coding: utf-8 -*-
"""运行前依赖自检与自动安装（仅用标准库；供 gmr.cmd start / service start 调用）。

检查项：
1. Python 运行时依赖（fastapi/uvicorn/pydantic/requests）：缺失时优先从 runtime/wheels 离线安装，
   没有离线包则回退在线 pip install -r requirements.txt；
2. 前端构建产物 frontend/dist 是否存在（缺失只提中文提示，不阻断 API）。
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys

from .. import config

RUNTIME_MODULES = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("pydantic", "pydantic"),
    ("requests", "requests"),
]


def missing_packages() -> list[str]:
    missing = []
    for mod, pkg in RUNTIME_MODULES:
        try:
            if importlib.util.find_spec(mod) is None:
                missing.append(pkg)
        except Exception:  # noqa: BLE001
            missing.append(pkg)
    return missing


def check_dist(verbose: bool = True) -> bool:
    ok = config.FRONTEND_DIST.exists() and (config.FRONTEND_DIST / "index.html").exists()
    if not ok and verbose:
        print("[GMR] 提示：未找到前端构建产物 frontend/dist，页面暂不可用。"
              "开发环境请先执行：cd frontend && npm install && npm run build"
              "（绿色包应自带 dist；若缺失请重新打包）")
    return ok


def _run(cmd: list) -> int:
    print("[GMR] 执行:", " ".join(str(c) for c in cmd))
    try:
        return subprocess.call([str(c) for c in cmd])
    except Exception as e:  # noqa: BLE001
        print(f"[GMR] 执行失败: {e}")
        return 1


def ensure_deps(verbose: bool = True) -> int:
    check_dist(verbose=verbose)
    missing = missing_packages()
    if not missing:
        if verbose:
            print("[GMR] 运行环境检查通过（Python 依赖已就绪）")
        return 0
    print("[GMR] 检测到缺少 Python 依赖: " + ", ".join(missing))
    req = config.BACKEND_DIR / "requirements.txt"
    wheels = config.RUNTIME_DIR / "wheels"
    has_wheels = wheels.is_dir() and any(wheels.glob("*.whl"))
    if has_wheels:
        print(f"[GMR] 优先使用离线依赖目录: {wheels}")
        rc = _run([sys.executable, "-m", "pip", "install", "--no-index",
                   "--find-links", str(wheels), "-r", str(req)])
        if rc == 0 and not missing_packages():
            print("[GMR] 离线依赖安装完成")
            return 0
        print("[GMR] 离线安装未成功，尝试在线安装...")
    if req.exists():
        rc = _run([sys.executable, "-m", "pip", "install", "-r", str(req)])
        if rc == 0 and not missing_packages():
            print("[GMR] 依赖安装完成")
            return 0
    print("[GMR] 依赖安装失败。请手动执行: pip install -r requirements.txt（或检查 runtime/wheels 离线包）")
    return 1


if __name__ == "__main__":
    sys.exit(ensure_deps())

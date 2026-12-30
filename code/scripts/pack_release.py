# -*- coding: utf-8 -*-
"""本地一键打包（绿色包 + 离线依赖）。

用法（在任意目录执行均可）：
    py -3 code/scripts/pack_release.py [--skip-build] [--no-wheels] [--version 0.1.0]

产物：
    code/release/global-market-radar/                          绿色包目录（可直接运行）
    code/release/global-market-radar-v<version>-<时间>.zip    压缩包

说明：全流程本地执行，不探测/不连接任何业务服务器；仅前端构建调用 npm、
下载离线依赖时调用 pip download 把 wheel 拉进包内 runtime/wheels。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CODE_ROOT = SCRIPT_DIR.parent
BACKEND_SRC = CODE_ROOT / "backend"
FRONTEND_SRC = CODE_ROOT / "frontend"
RUNTIME_SRC = CODE_ROOT / "runtime"
RELEASE_DIR = CODE_ROOT / "release"
PKG_NAME = "global-market-radar"



def _safe_rmtree(path: Path) -> None:
    """删除目录；遇到被其他进程占用的文件时跳过（Windows 上偶发：崩溃的 Electron 残留锁）。"""
    try:
        shutil.rmtree(path)
        return
    except PermissionError:
        pass
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            fp = Path(root) / f
            try:
                fp.unlink()
            except PermissionError:
                log(f"WARN: 文件被占用，跳过删除（保留旧文件）: {fp}")
            except OSError:
                pass
        for d in dirs:
            try:
                (Path(root) / d).rmdir()
            except OSError:
                pass
    try:
        path.rmdir()
    except OSError:
        pass


def _safe_copytree(src: Path, dst: Path, ignore_names=()) -> None:
    """逐文件复制；目标文件被占用时若已存在则跳过并告警。"""
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in ignore_names]
        rel = Path(root).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            if f in ignore_names:
                continue
            sp = Path(root) / f
            dp = dst / rel / f
            try:
                shutil.copy2(sp, dp)
            except PermissionError:
                if dp.exists():
                    log(f"WARN: 目标文件被占用，保留已有文件: {dp}")
                else:
                    raise


def log(msg: str) -> None:
    print("[pack] " + msg, flush=True)


def run(cmd, cwd=None, env=None, shell: bool = False) -> None:
    log("run: " + " ".join(str(c) for c in cmd))
    rc = subprocess.call([str(c) for c in cmd], cwd=str(cwd) if cwd else None, env=env, shell=shell)
    if rc != 0:
        raise SystemExit(f"[pack] 命令失败（exit {rc}）: {' '.join(str(c) for c in cmd)}")


def build_frontend() -> None:
    fe = FRONTEND_SRC
    if not (fe / "package.json").exists():
        raise SystemExit("[pack] 未找到 frontend/package.json")
    if not (fe / "node_modules").exists():
        log("frontend/node_modules 不存在，执行 npm install ...")
        run(["npm", "install", "--no-audit", "--no-fund"], cwd=fe, shell=True)
    tmp = fe / ".tmp"
    tmp.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.update({"TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp)})
    try:
        run(["npm", "run", "build"], cwd=fe, env=env, shell=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not (fe / "dist" / "index.html").exists():
        raise SystemExit("[pack] 前端构建失败：frontend/dist/index.html 不存在")
    log("前端构建完成: frontend/dist")


def _ignore(dir_path, names):
    return [n for n in names if n in ("__pycache__", ".pytest_cache", ".mypy_cache") or n.endswith(".pyc")]


def checkpoint_db() -> None:
    src = RUNTIME_SRC / "gmr.db"
    if not src.exists():
        log("WARN: 未找到 runtime/gmr.db，绿色包为空库（首次启动会自动同步行情，或可切模拟模式）")
        return
    try:
        conn = sqlite3.connect(str(src))
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
        conn.close()
    except Exception as e:  # noqa: BLE001
        log(f"WARN: 数据库 checkpoint 失败（继续复制）: {e}")


def regenerate_script() -> None:
    log("生成最新启动脚本 gmr-desktop.cmd / gmr-web.cmd（含依赖自检）...")
    run([sys.executable, "-c",
         "from app.snapshot import script_gen; r=script_gen.generate_script(); print('[pack] script:', r['path'])"],
        cwd=BACKEND_SRC)


def download_wheels(wheels_dir: Path) -> None:
    req = BACKEND_SRC / "requirements.txt"
    log("下载离线依赖 wheels（pip download --only-binary=:all:）...")
    run([sys.executable, "-m", "pip", "download", "--only-binary=:all:", "-r", str(req), "-d", str(wheels_dir)])
    n = len(list(wheels_dir.glob("*.whl")))
    size = sum(p.stat().st_size for p in wheels_dir.glob("*.whl")) / 1024 / 1024
    log(f"离线依赖: {n} 个 wheel，共 {size:.1f} MB")


RELEASE_README = """# Global Market Radar · 绿色包使用说明（{pkg}）

- 版本：v{version}
- 打包时间：{built_at}
- 运行环境：Windows 10/11 x64，Python 3.14 x64（`py -3` 可用）；离线依赖 wheels 与当前 Python 版本对应（`runtime/wheels`，CPython 3.14 win_amd64），其他 Python 版本首次启动会自动回退在线 `pip install -r requirements.txt`。

## 包含内容

| 路径 | 说明 |
|---|---|
| `backend/` | FastAPI 后端源码 + 种子配置 `seed/` + `requirements.txt` + `.env.example` |
| `frontend/dist/` | 已构建的前端静态页面（由后端单端口托管） |
| `runtime/scripts/gmr-desktop.cmd` | 桌面版脚本：启动后台 + 打开浏览器应用窗口（Edge/Chrome --app 独立窗口；含 stop/status/capture/run-all 全量子命令） |
| `runtime/scripts/gmr-web.cmd` | 网页版脚本：启动后台 + 默认浏览器打开网页（含全部子命令） |
| `一键*.cmd`（包根目录） | 4 个双击一键脚本：启动（桌面版/网页版）、一键关闭（桌面版+网页版一起关）、一键启动并生成图 |
| `runtime/config/app.conf` | 端口配置（`GMR_PORT=8000`，改后对所有脚本/后台生效；`--port N` 可临时覆盖） |
| `runtime/wheels/` | 离线 Python 依赖 wheel 包（{wheel_info}） |
| `runtime/gmr.db` | 打包时的行情数据库快照（{db_info}） |
| `runtime/simulated/market_data_sim.json` | 模拟行情数据集（交付物） |
| `runtime/config/screenshot_configs.json` | 界面快照配置导出副本 |
| `runtime/exports/` | 界面快照默认输出目录 |

## 默认首页与主要页面

- 默认首页 `http://127.0.0.1:<端口>/` 为「全球总览」：6 个状态卡片、3 个雷达预览、资产/产业主题强弱榜、异常波动、背离检测、宏观事件与资金流可用性说明。
- 当前导航（以 `frontend/src/components/TopBar.tsx` 为准）：顶层「全球市场雷达 / 管理中心 / 系统设置」；雷达组子页签为「市场结论 / 市场态势驾驶舱 / 资金流动性 / 产业雷达 / 关联观察 / 历史趋势」。宏观页 `/macro` 已重定向到 `/asset-radar`（资金流动性）；旧页面名（全球总览/全球资产雷达/宏观与风险等）为历史版本说法。
- 资产标的（63 个）与宏观指标（11 个）为独立观测库，随「↻ 刷新数据」同步；模拟开关仅作用于产业雷达/产品行情，不影响资产与宏观真实数据。
- 资金流数据不可用时不编造；缺失/样本不足不按 0 处理；宏观公开源缺失发布日期/修订标记时如实标注。

## 一键脚本（位于包根目录，双击即可）

| 脚本 | 作用 |
|---|---|
| `一键启动-桌面版.cmd` | 启动后台并打开浏览器应用窗口（Edge/Chrome --app 独立窗口）；关闭窗口会自动停止后台 |
| `一键启动-网页版.cmd` | 启动后台并用默认浏览器打开 http://127.0.0.1:<端口>/ |
| `一键关闭.cmd` | 一并关闭桌面版应用窗口和后台服务并释放端口（桌面版/网页版通用） |
| `一键启动并生成图.cmd` | 启动后台 → 生成全部界面快照（HTML）到 `runtime\\exports\\` → 自动关闭后台 |

- 一键脚本可附加参数：如 `一键启动-网页版.cmd --port 8080`、`一键启动并生成图.cmd --out D:\gmr_exports`。

## 启动 / 关闭（命令行方式）

除双击一键脚本外，也可在命令行直接调用底层脚本。在资源管理器打开 `runtime\scripts\`，地址栏输入 `cmd` 回车，然后二选一：

```bat
gmr-desktop.cmd start    :: 后台启动 + 打开浏览器应用窗口（Edge/Chrome --app 独立窗口）；若后台由本次启动，关闭窗口会自动停后台
gmr-web.cmd start        :: 后台启动 + 默认浏览器打开网页版
```

常用控制命令（两个脚本都支持全部子命令）：

```bat
gmr-desktop.cmd stop                    :: 关闭后台并释放端口
gmr-desktop.cmd status                  :: 查看运行状态
gmr-desktop.cmd capture all --out D:\gmr_exports
gmr-desktop.cmd run-all --out D:\gmr_exports
gmr-desktop.cmd start --port 8080       :: 临时指定端口（不改配置文件）
```

- 默认端口 8000，可在 `runtime\config\app.conf` 修改 `GMR_PORT=8080`（改后所有脚本/后台/桌面窗口/存图统一跟随）；
- 端口优先级：`--port N` / 环境变量 `GMR_PORT` > `app.conf` > 8000。
- 启动后网页版地址：**http://127.0.0.1:<端口>/**；接口文档 `/docs`。

## 界面快照（存图）

- 产物默认 `html`（自包含离线可交互单文件，内嵌数据与 ECharts）；在系统设置页把某配置 `format` 改为 `png`/`both` 后另出 PNG（用本机 Edge/Chrome 无头）。
- 修改快照配置后，在系统设置页点击“生成启动脚本”即可刷新 `gmr-desktop.cmd` / `gmr-web.cmd`。
- 快照与网页/桌面共用同一端口配置（存图自动跟随当前端口）。

## 数据说明

- 数据库为打包时的行情快照；联网时可在“系统设置 → 立即同步行情”更新（新浪系列 + 东财数据中心等公开延迟源）。
- 右上角“模拟开关”或系统设置可切换模拟数据模式（全站及快照均标注“模拟数据”）。
- 免费公开源为延迟行情，仅供观察，不构成投资建议。
"""


_LAUNCH_HEAD = "@echo off\r\ntitle Global Market Radar\r\nsetlocal\r\n"


def _launch_fail(what: str) -> str:
    return ("if errorlevel 1 (\r\n  echo.\r\n"
            f"  echo [GMR] {what} failed. See messages above.\r\n"
            "  pause\r\n  exit /b 1\r\n)\r\n")


def launcher_scripts() -> dict[str, str]:
    """包根目录一键双击脚本（.cmd 内容纯 ASCII，中文由 Python 输出，避免 cmd 解析错位）。"""
    tail = "endlocal\r\nexit /b 0\r\n"
    wait = "timeout /t 3 /nobreak >nul 2>&1\r\n"
    kill_win = (
        '%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe '
        '-NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { '
        "($_.Name -eq 'msedge.exe' -or $_.Name -eq 'chrome.exe') -and "
        "$_.CommandLine -like '*%~dp0runtime\\desktop_profile_*' } | "
        'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"'
        "\r\n"
    )
    return {
        "一键启动-桌面版.cmd": (
            _LAUNCH_HEAD
            + 'call "%~dp0runtime\\scripts\\gmr-desktop.cmd" start %*\r\n'
            + _launch_fail("Start") + tail),
        "一键启动-网页版.cmd": (
            _LAUNCH_HEAD
            + 'call "%~dp0runtime\\scripts\\gmr-web.cmd" start %*\r\n'
            + _launch_fail("Start") + tail),
        "一键关闭.cmd": (
            _LAUNCH_HEAD
            + kill_win
            + 'call "%~dp0runtime\\scripts\\gmr-desktop.cmd" stop %*\r\n'
            + _launch_fail("Stop") + wait + tail),
        "一键启动并生成图.cmd": (
            _LAUNCH_HEAD
            + 'call "%~dp0runtime\\scripts\\gmr-desktop.cmd" run-all %*\r\n'
            + _launch_fail("Run-all")
            + "echo.\r\necho [GMR] Snapshots generated: runtime\\exports\r\n"
            + wait + tail),
    }


def write_launchers(out: Path) -> None:
    scripts = launcher_scripts()
    for name, content in scripts.items():
        (out / name).write_bytes(content.encode("ascii"))
    log("已生成一键双击脚本: " + ", ".join(scripts.keys()))


def write_release_readme(out: Path, version: str, wheel_info: str, db_info: str) -> None:
    txt = RELEASE_README.format(pkg=f"{PKG_NAME}-v{version}", version=version,
                                built_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                                wheel_info=wheel_info, db_info=db_info)
    (out / "README.md").write_text(txt, encoding="utf-8")


def make_zip(out: Path, zip_path: Path) -> None:
    log("压缩 zip ...")
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(out.rglob("*")):
            if p.is_file():
                relp = p.relative_to(out)
                if relp.parts and relp.parts[0] == "desktop":
                    continue
                z.write(p, arcname=str(PKG_NAME + "/" + relp.as_posix()))
    log(f"zip 完成: {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.1f} MB)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Global Market Radar 本地一键打包（绿色包 + 离线依赖）")
    ap.add_argument("--skip-build", action="store_true", help="跳过前端构建（直接使用现有 frontend/dist）")
    ap.add_argument("--no-wheels", action="store_true", help="跳过下载离线 wheels（绿色包需联网安装依赖）")
    ap.add_argument("--version", default="0.1.0")
    args = ap.parse_args()

    if not args.skip_build:
        build_frontend()
    elif not (FRONTEND_SRC / "dist" / "index.html").exists():
        raise SystemExit("[pack] --skip-build 但 frontend/dist 不存在，无法打包")

    out = RELEASE_DIR / PKG_NAME
    if out.exists():
        _safe_rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    _legacy_desktop = out / "desktop"
    if _legacy_desktop.exists():
        _safe_rmtree(_legacy_desktop)
        try:
            _legacy_desktop.rmdir()
        except OSError as e:
            log(f"WARN: 旧 Electron 文件被占用暂无法删除（不会打入 zip）: {e}")
    log(f"组装绿色包目录: {out}")

    # 1) 后端源码（含 seed、requirements、.env.example、tests）
    shutil.copytree(BACKEND_SRC, out / "backend", ignore=_ignore)
    # 2) 前端构建产物
    shutil.copytree(FRONTEND_SRC / "dist", out / "frontend" / "dist")
    # 3) 运行期目录与文件
    rt = out / "runtime"
    for sub in ("scripts", "exports", "logs", "run", "config", "simulated", "wheels"):
        (rt / sub).mkdir(parents=True, exist_ok=True)

    # 启动脚本（系统按当前快照配置生成，含依赖自检）
    try:
        regenerate_script()
    except SystemExit as e:
        log(f"WARN: 重新生成启动脚本失败，将复制现有脚本: {e}")
    for script_name in ("gmr-desktop.cmd", "gmr-web.cmd"):
        src_script = RUNTIME_SRC / "scripts" / script_name
        if not src_script.exists():
            raise SystemExit(f"[pack] 缺少 runtime/scripts/{script_name}")
        shutil.copy2(src_script, rt / "scripts" / script_name)

    # 端口配置文件（若不存在则写入默认）
    conf_src = RUNTIME_SRC / "config" / "app.conf"
    if not conf_src.exists():
        default_conf = (
            "# Global Market Radar runtime config (ASCII only; read by backend and gmr-*.cmd)\n"
            "# Frontend/API port shared by web page, desktop shell, snapshot capture.\n"
            "# Priority: env/--port  >  this file  >  8000\n"
            "GMR_PORT=8000\n"
        )
        conf_src.write_text(default_conf, encoding="utf-8")
    shutil.copy2(conf_src, rt / "config" / "app.conf")
    # 快照配置导出副本
    cfg_src = RUNTIME_SRC / "config" / "screenshot_configs.json"
    if cfg_src.exists():
        shutil.copy2(cfg_src, rt / "config" / "screenshot_configs.json")
    # 模拟数据交付物
    sim_src = RUNTIME_SRC / "simulated" / "market_data_sim.json"
    if sim_src.exists():
        shutil.copy2(sim_src, rt / "simulated" / "market_data_sim.json")
        log("已复制模拟行情数据集")
    else:
        log("WARN: 未找到 runtime/simulated/market_data_sim.json（可运行 python -m app.tools.gen_sim_data 生成）")

    # 数据库快照
    checkpoint_db()
    db_src = RUNTIME_SRC / "gmr.db"
    db_info = "未包含（空库首次启动自动同步）"
    if db_src.exists():
        shutil.copy2(db_src, rt / "gmr.db")
        db_info = f"含打包时行情快照，{rt.joinpath('gmr.db').stat().st_size / 1024 / 1024:.1f} MB"
        log(f"已复制数据库: {db_info}")

    # 离线 wheels
    wheel_info = "未包含（首次启动需联网 pip install）"
    if not args.no_wheels:
        download_wheels(rt / "wheels")
        wheels = list((rt / "wheels").glob("*.whl"))
        wheel_info = f"{len(wheels)} 个 wheel，{sum(p.stat().st_size for p in wheels) / 1024 / 1024:.1f} MB"

    write_release_readme(out, args.version, wheel_info, db_info)
    write_launchers(out)
    # logs/run/exports 保持为空目录（不残留源环境 PID/日志）
    for sub in ("exports", "logs", "run"):
        for f in (rt / sub).iterdir():
            if f.is_file():
                f.unlink()

    for old_zip in RELEASE_DIR.glob(f"{PKG_NAME}-v*.zip"):
        try:
            old_zip.unlink()
        except OSError as e:
            log(f"WARN: 旧 zip 删除失败 {old_zip}: {e}")
    zip_name = f"{PKG_NAME}-v{args.version}-{time.strftime('%Y%m%d_%H%M%S')}.zip"
    zip_path = RELEASE_DIR / zip_name
    make_zip(out, zip_path)

    files = [p for p in out.rglob("*") if p.is_file() and p.relative_to(out).parts[0] != "desktop"]
    log("==============================================")
    log(f"绿色包目录: {out}")
    log(f"压缩包    : {zip_path}")
    log(f"文件数    : {len(files)}，目录大小 {sum(p.stat().st_size for p in files) / 1024 / 1024:.1f} MB")
    log("目标机器用法: 解压 -> 双击 一键启动-桌面版.cmd / 一键启动-网页版.cmd -> 浏览器 http://127.0.0.1:8000")
    return 0


if __name__ == "__main__":
    sys.exit(main())

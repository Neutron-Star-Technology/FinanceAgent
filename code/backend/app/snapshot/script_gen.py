# -*- coding: utf-8 -*-
"""根据界面快照配置与运行端口配置生成两个 Windows 脚本：
  - gmr-desktop.cmd：启动后端起后台 + 打开浏览器应用窗口（Edge/Chrome --app 独立窗口，无地址栏/无标签页）；
                     若后台由本次启动，关闭窗口时自动停止后台
  - gmr-web.cmd    ：启动后端起后台 + 用默认浏览器打开网页版
两个脚本都包含全量子命令：start / stop / status / capture / run-all。
脚本内容全部保持纯 ASCII（中文由 Python/接口输出），避免 cmd.exe 多字节解析错位。
端口优先级：--port / 环境变量 GMR_PORT  >  runtime/config/app.conf  >  8000。
"""
from __future__ import annotations

import json

from .. import config, db
from ..utils import now_iso


def _ascii(text) -> str:
    return "".join(ch if ord(ch) < 128 else "?" for ch in str(text))


CAPTURE_HELPER = r"""
:cmd_capture
shift
set "TARGET=all"
set "OUT=%OUT_DIR%"
:cap_parse
if "%~1"=="" goto :cap_ready
if /i "%~1"=="--port" (
  shift
  shift
  goto :cap_parse
)
if /i "%~1"=="--out" (
  set "OUT=%~2"
  shift
  shift
  goto :cap_parse
)
set "TARGET=%~1"
shift
goto :cap_parse
:cap_ready
call :normalize_out
call :ensure_running
if errorlevel 1 exit /b 1
if /i "!TARGET!"=="all" (
  for %%C in (!CAPTURE_ALL!) do call :do_capture "%%C" "!OUT!"
) else (
  call :do_capture "!TARGET!" "!OUT!"
)
exit /b 0

:cmd_runall
shift
set "KEEP=0"
set "OUT=%OUT_DIR%"
:ra_parse
if "%~1"=="" goto :ra_ready
if /i "%~1"=="--port" (
  shift
  shift
  goto :ra_parse
)
if /i "%~1"=="--out" (
  set "OUT=%~2"
  shift
  shift
  goto :ra_parse
)
if /i "%~1"=="--keep" set "KEEP=1"
shift
goto :ra_parse
:ra_ready
call :normalize_out
call :ensure_deps
if errorlevel 1 exit /b 1
call :backend_start
if errorlevel 1 exit /b 1
for %%C in (!CAPTURE_ALL!) do call :do_capture "%%C" "!OUT!"
if "!KEEP!"=="1" (
  echo [GMR] backend kept running
  exit /b 0
)
call :cmd_stop
exit /b 0

:normalize_out
if "%OUT:~1,1%"==":" goto :out_ok
if "%OUT:~0,1%"=="\" goto :out_ok
if "%OUT:~0,1%"=="/" goto :out_ok
set "OUT=%CODE_ROOT%\%OUT%"
:out_ok
exit /b 0

:health_check
curl -s --fail -o NUL --max-time 2 "%BASE_URL%/api/health" >nul 2>&1
exit /b %errorlevel%

:ensure_deps
cd /d "%BACKEND_DIR%"
%GMR_PYTHON% -m app.tools.deps
exit /b %errorlevel%

:backend_start
cd /d "%BACKEND_DIR%"
%GMR_PYTHON% -m app.tools.service start
exit /b %errorlevel%

:ensure_running
call :health_check
if not errorlevel 1 exit /b 0
echo [GMR] backend not running, starting...
call :ensure_deps
if errorlevel 1 exit /b 1
call :backend_start
exit /b %errorlevel%

:do_capture
set "CFG=%~1"
set "TARGET_DIR=%~2"
set "TARGET_DIR_JSON=!TARGET_DIR:\=/!"
echo [GMR] capture: !CFG! -^> !TARGET_DIR!
curl -s --fail -X POST -H "Content-Type: application/json" -d "{\"configs\":[\"!CFG!\"],\"out_dir\":\"!TARGET_DIR_JSON!\"}" "%BASE_URL%/api/system/capture"
echo.
if errorlevel 1 (
  echo [GMR] capture failed: !CFG!
  exit /b 1
)
exit /b 0

:scan_port
if "%~1"=="" goto :eof
if /i "%~1"=="--port" (
  set "GMR_PORT=%~2"
  shift
  shift
  goto :scan_port
)
shift
goto :scan_port
"""


def _launch_desktop_block() -> str:
    return r"""
:do_launch
if "%GMR_NO_OPEN%"=="1" (
  echo [GMR] GMR_NO_OPEN=1, skip opening desktop window
  exit /b 0
)
cd /d "%BACKEND_DIR%"
%GMR_PYTHON% -m app.tools.desktop_window %GMR_DESKTOP_ARGS%
exit /b %errorlevel%
"""


def _launch_web_block() -> str:
    return r"""
:do_launch
if "%GMR_NO_OPEN%"=="1" (
  echo [GMR] GMR_NO_OPEN=1, skip opening browser
  exit /b 0
)
echo [GMR] opening web page in default browser: !BASE_URL!/
start "" "!BASE_URL!/"
exit /b 0
"""


def _build_one(kind: str, configs: list[dict], ids: list[str]) -> tuple[str, str]:
    is_desktop = kind == "desktop"
    mode_title = ("Desktop launcher + control script (browser app window)" if is_desktop
                  else "Web launcher + control script (default browser)")
    open_desc = ("open browser app window (Edge/Chrome --app)" if is_desktop
                 else "open web page in default browser")
    script_name = "gmr-desktop.cmd" if is_desktop else "gmr-web.cmd"
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "setlocal EnableExtensions EnableDelayedExpansion",
        "rem ============================================================",
        "rem  Global Market Radar - " + mode_title,
        "rem  AUTO-GENERATED from screenshot configs by system. DO NOT EDIT.",
        "rem  generated_at: " + now_iso(),
        "rem ============================================================",
        'set "SCRIPT_DIR=%~dp0"',
        'for %%I in ("%SCRIPT_DIR%..\\..") do set "CODE_ROOT=%%~fI"',
        'set "BACKEND_DIR=%CODE_ROOT%\\backend"',
        'set "RUNTIME_DIR=%CODE_ROOT%\\runtime"',
        'set "OUT_DIR=%RUNTIME_DIR%\\exports"',
        'set "CONF_FILE=%RUNTIME_DIR%\\config\\app.conf"',
        'if "%GMR_PYTHON%"=="" set "GMR_PYTHON=py -3"',
        'set "PYTHONIOENCODING=utf-8"',
        "",
        "rem ---- port priority: --port/env GMR_PORT > runtime\\config\\app.conf > 8000 ----",
        'set "ENV_GMR_PORT=%GMR_PORT%"',
        'set "GMR_PORT="',
        'if exist "%CONF_FILE%" (',
        '  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%CONF_FILE%") do (',
        '    if /i "%%A"=="GMR_PORT" set "GMR_PORT=%%B"',
        "  )",
        ")",
        'if not "%ENV_GMR_PORT%"=="" set "GMR_PORT=%ENV_GMR_PORT%"',
        'if "%GMR_PORT%"=="" set "GMR_PORT=8000"',
        "call :scan_port %*",
        'set "BASE_URL=http://127.0.0.1:!GMR_PORT!"',
        "",
        "rem ---- Capture commands auto-generated from screenshot configs ----",
        'set "CAPTURE_ALL=%s"' % _ascii(" ".join(ids)),
    ]
    for c in configs:
        try:
            params = json.loads(c["params_json"] or "{}")
        except Exception:  # noqa: BLE001
            params = {}
        ptext = " ".join(f"{k}={v}" for k, v in params.items()) or "-"
        lines.append("rem   [%s] format=%s route=%s params: %s" % (
            _ascii(c["config_id"]), _ascii(c["format"]), _ascii(c["route"]), _ascii(ptext)))
    lines += [
        "rem ---------------------------------------------------------------",
        "",
        'set "CMD=%~1"',
        'if "%CMD%"=="" goto :usage',
        'if /i "%CMD%"=="start" goto :cmd_start',
        'if /i "%CMD%"=="stop" goto :cmd_stop',
        'if /i "%CMD%"=="status" goto :cmd_status',
        'if /i "%CMD%"=="capture" goto :cmd_capture',
        'if /i "%CMD%"=="run-all" goto :cmd_runall',
        "goto :usage",
        "",
        ":usage",
        "echo Usage:",
        f"echo   {script_name} start [--port N]                         start backend + " + open_desc,
        f"echo   {script_name} stop [--port N]                          stop backend and release port",
        f"echo   {script_name} status [--port N]                        show backend status",
        f"echo   {script_name} capture [config_id^|all] [--out DIR] [--port N]    save UI snapshots",
        f"echo   {script_name} run-all [--out DIR] [--keep] [--port N]  start -^> capture all -^> stop",
        "echo   Port config: runtime\\config\\app.conf (GMR_PORT=8000); --port overrides temporarily.",
        "echo Available snapshot configs: !CAPTURE_ALL!",
        "exit /b 0",
        "",
        ":cmd_start",
        "call :health_check",
        "if not errorlevel 1 goto :start_already",
        "call :ensure_deps",
        "if errorlevel 1 exit /b 1",
        "call :backend_start",
        "if errorlevel 1 exit /b 1",
        'set "GMR_STARTED_BACKEND=1"',
        "goto :launch",
        ":start_already",
        'set "GMR_STARTED_BACKEND=0"',
        "echo [GMR] backend already running: !BASE_URL!",
        ":launch",
        "call :do_launch",
        "exit /b %errorlevel%",
        "",
        ":cmd_stop",
        'cd /d "%BACKEND_DIR%"',
        "%GMR_PYTHON% -m app.tools.service stop",
        "exit /b %errorlevel%",
        "",
        ":cmd_status",
        'cd /d "%BACKEND_DIR%"',
        "%GMR_PYTHON% -m app.tools.service status",
        "exit /b %errorlevel%",
    ]
    lines.append(_launch_desktop_block() if is_desktop else _launch_web_block())
    lines.append(CAPTURE_HELPER)
    return "\r\n".join(lines) + "\r\n"


def build_scripts() -> dict:
    configs = db.query(
        "SELECT * FROM screenshot_config WHERE enabled=1 ORDER BY "
        "CASE config_id WHEN 'radar_overview' THEN 1 WHEN 'themes_admin' THEN 2 "
        "WHEN 'theme_detail' THEN 3 WHEN 'product_detail' THEN 4 WHEN 'history_trend' THEN 5 ELSE 99 END, "
        "config_id")
    ids = [c["config_id"] for c in configs]
    config.SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    # 旧版单脚本 gmr.cmd 已被两个启动脚本取代，生成时清理
    old = config.SCRIPTS_DIR / "gmr.cmd"
    if old.exists():
        try:
            old.unlink()
        except OSError:
            pass
    scripts = []
    for kind, path in (("desktop", config.SCRIPT_DESKTOP_PATH), ("web", config.SCRIPT_WEB_PATH)):
        content = _build_one(kind, configs, ids)
        path.write_bytes(content.encode("utf-8"))
        scripts.append({
            "kind": kind, "name": path.name, "path": str(path),
            "content": content, "preview": content[:1600],
        })
    desktop = scripts[0]
    return {
        "scripts": scripts,
        "path": desktop["path"], "content": desktop["content"], "preview": desktop["preview"],
        "configs": ids,
    }


def generate_script() -> dict:
    return build_scripts()


def read_scripts() -> dict:
    if not (config.SCRIPT_DESKTOP_PATH.exists() and config.SCRIPT_WEB_PATH.exists()):
        return build_scripts()
    scripts = []
    for kind, path in (("desktop", config.SCRIPT_DESKTOP_PATH), ("web", config.SCRIPT_WEB_PATH)):
        content = path.read_text(encoding="utf-8")
        scripts.append({"kind": kind, "name": path.name, "path": str(path),
                        "content": content, "preview": content[:1600]})
    desktop = scripts[0]
    configs: list[str] = []
    for line in desktop["content"].splitlines():
        if line.startswith('set "CAPTURE_ALL='):
            val = line.split("=", 1)[1].rstrip('"')
            configs = [x for x in val.split() if x]
            break
    return {"scripts": scripts, "path": desktop["path"], "content": desktop["content"],
            "preview": desktop["preview"], "configs": configs}

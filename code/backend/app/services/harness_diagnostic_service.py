# -*- coding: utf-8 -*-
"""DeepSeek Harness 通路检测：逐段验证 GMR 后端 → 只读接口 → DSH 进程 → dsh-gmr 桥接 → 工具/账号，
并支持一次真实 DSH 会话测试；所有故障给出可执行解决方案。"""
from __future__ import annotations

import os
import platform
import subprocess
import time
from typing import Any

import requests

from .. import config
from ..utils import now_iso
from . import conclusion_service as cs

EXPECTED_TOOLS = ["gmr_get_snapshot", "gmr_get_liquidity", "gmr_get_rule_conclusion"]
LOCAL = requests.Session()
LOCAL.trust_env = False  # 本机回环请求不受代理环境影响


def _gmr_base() -> str:
    return f"http://127.0.0.1:{getattr(config, 'PORT', 8000)}"


def _gmr_headers() -> dict:
    token = (getattr(config, "API_TOKEN", "") or "").strip()
    return {"X-GMR-Token": token} if token else {}


def _bridge_headers() -> dict:
    return cs._harness_headers()


def _http_get(url: str, headers: dict | None = None, timeout: float = 3.0):
    t0 = time.time()
    try:
        resp = LOCAL.get(url, headers=headers or {}, timeout=timeout)
        elapsed = int((time.time() - t0) * 1000)
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = None
        return resp.status_code, body, elapsed, None
    except Exception as e:  # noqa: BLE001
        return None, None, int((time.time() - t0) * 1000), str(e)


def _http_post(url: str, payload: dict, headers: dict | None = None, timeout: float = 30.0):
    t0 = time.time()
    try:
        resp = LOCAL.post(url, json=payload, headers=headers or {}, timeout=timeout)
        elapsed = int((time.time() - t0) * 1000)
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = None
        return resp.status_code, body, elapsed, None
    except Exception as e:  # noqa: BLE001
        return None, None, int((time.time() - t0) * 1000), str(e)


def dsh_process_status() -> dict:
    """检测 DeepSeek Harness 进程（仅 Windows 使用 tasklist；其他平台返回 unknown）。"""
    if platform.system().lower() != "windows":
        return {"status": "unknown", "count": None, "detail": "非 Windows 平台未检测 DSH 进程"}
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq DeepSeek Harness.exe", "/NH"],
            capture_output=True, timeout=4)
        raw = proc.stdout or b""
        try:
            text = raw.decode("mbcs", errors="ignore")
        except Exception:  # noqa: BLE001
            text = raw.decode("utf-8", errors="ignore")
        lines = [ln for ln in text.splitlines() if "DeepSeek Harness.exe" in ln]
        return {
            "status": "running" if lines else "not_running",
            "count": len(lines),
            "detail": f"检测到 {len(lines)} 个 DeepSeek Harness.exe 进程" if lines else "未检测到 DeepSeek Harness.exe 进程",
        }
    except Exception as e:  # noqa: BLE001
        return {"status": "unknown", "count": None, "detail": f"进程检测失败：{e}"}


def gmr_endpoint_checks() -> list[dict]:
    base = _gmr_base()
    headers = _gmr_headers()
    checks = [
        ("health", "/api/health", "GMR 健康检查", lambda b: isinstance(b, dict) and b.get("status") == "ok"),
        ("snapshot", "/api/snapshot?period=1W", "压缩快照 /api/snapshot",
         lambda b: isinstance(b, dict) and isinstance(b.get("data"), dict) and bool(b["data"].get("schema") or b["data"].get("industry"))),
        ("liquidity", "/api/liquidity/radar?period=1W", "流动性雷达 /api/liquidity/radar",
         lambda b: isinstance(b, dict) and isinstance(b.get("data"), dict) and bool(b["data"].get("disclaimer") or b["data"].get("global"))),
        ("rule_conclusion", "/api/overview/conclusion?period=1W&use_ai=false", "规则结论 /api/overview/conclusion",
         lambda b: isinstance(b, dict) and isinstance(b.get("data"), dict) and isinstance(b["data"].get("rule"), dict)),
    ]
    out = []
    for cid, path, name, validator in checks:
        code, body, elapsed, err = _http_get(base + path, headers=headers, timeout=4.0)
        ok = bool(code == 200 and validator(body))
        item = {"id": cid, "name": name, "path": path, "status": "ok" if ok else "fail",
                "http_status": code, "elapsed_ms": elapsed}
        if not ok:
            if err:
                item["error"] = err[:300]
            elif body is not None:
                item["error"] = f"HTTP {code}：返回内容不符合预期（可能缺少路由或鉴权失败）" + (
                    "；" + str(body.get("detail"))[:200] if isinstance(body, dict) and body.get("detail") else "")
            else:
                item["error"] = f"HTTP {code}"
        out.append(item)
    return out


def bridge_health_snapshot() -> dict:
    url = cs.harness_url() + "/health"
    code, body, elapsed, err = _http_get(url, headers=_bridge_headers(), timeout=2.5)
    if err:
        return {"ok": False, "status": "fail", "url": url, "elapsed_ms": elapsed,
                "error": f"无法连接 DSH 桥接：{err[:240]}"}
    if code != 200 or not isinstance(body, dict) or not body.get("ok"):
        detail = body.get("error") if isinstance(body, dict) else ""
        return {"ok": False, "status": "fail", "url": url, "elapsed_ms": elapsed, "http_status": code,
                "error": f"桥接健康检查失败（HTTP {code}）{('：' + str(detail)[:200]) if detail else ''}"}
    return {"ok": True, "status": "ok", "url": url, "elapsed_ms": elapsed, "health": body}


def _fault(fid: str, title: str, reason: str, solutions: list[str], code: str = "") -> dict:
    return {"id": fid, "title": title, "reason": reason, "code": code, "solutions": solutions}


def _solution_set(fid: str) -> list[str]:
    sol = {
        "gmr_backend": [
            "确认 GMR 后端已启动：在 code/runtime/scripts 执行 gmr-web.cmd start（或双击一键启动脚本）。",
            "查看 code/runtime/logs/backend.log 是否启动失败、端口被占用或被其他进程替换。",
            "如页面可打开但检测失败，确认 GMR_PORT/app.conf 与本机端口一致（默认 8000）。",
        ],
        "gmr_insight": [
            "当前后端可能缺少 insight 路由（旧版/旧绿色包）：使用当前 code/backend 或新版绿色包并重启后端。",
            "确认 /api/snapshot、/api/liquidity/radar、/api/overview/conclusion 返回 200；404 表示路由缺失，401 表示 GMR_API_TOKEN 不一致。",
            "如设置了 GMR_API_TOKEN，请确认插件环境变量或测试请求携带相同 X-GMR-Token。",
        ],
        "dsh_process": [
            "打开 DeepSeek Harness Desktop（F:\\01-mydeepseek\\DSH Desktop\\DeepSeek Harness.exe）并保持运行。",
            "确认 DSH 已登录 DeepSeek 账号（账号认证只在 DSH 应用内生效，不支持外部 CLI headless）。",
        ],
        "dsh_bridge": [
            "在 DSH 的 Plugins（插件）中确认 dsh-gmr 已启用（依赖 package.json bundles 包含 dsh-gmr）。",
            "修改/更新 dsh-plugin 后必须从托盘完整退出 DSH 再重新打开（DSH 会缓存插件代码）。",
            "确认插件端口（cordis.patch.yml 的 port，默认 11232）与 GMR 的 GMR_HARNESS_URL 一致，且端口未被其他程序占用。",
            "若 DSH 进程在运行但桥接仍未监听：检查 DSH 插件是否加载失败/版本过旧，必要时重新在 Plugins 添加 dsh-gmr。",
        ],
        "plugin_tools": [
            "桥接未上报三个 gmr_* 工具或版本过旧：更新 code/dsh-plugin 后完整退出并重开 DSH Desktop。",
            "确认 DSH Plugins 中 dsh-gmr 处于启用状态，且没有加载失败提示。",
        ],
        "provider_config": [
            "在 DSH Desktop 登录 DeepSeek 账号；插件默认 provider=deepseek-account、model=deepseek-flash（见 dsh-plugin/cordis.patch.yml）。",
            "GMR 侧确保未禁用桥接：GMR_HARNESS_ENABLED=true 且 GMR_AI_PROVIDER=auto 或 harness（改环境变量后需重启 GMR 后端）。",
            "如必须在 GMR 内直接用 DeepSeek API，请在系统设置填写 DeepSeek API Key（可选替代方案）。",
        ],
        "session_test": [
            "点击「检测通路」查看逐段故障与解决方案。",
            "若是账号/插件注入错误：确认 DSH 已登录并完整重启 DSH 加载最新插件（v1.1.0+，已声明 agentPresets 注入）。",
            "若是 SESSION_BUSY：该周期会话正在生成，等待完成或点击「重置 GMR 会话」后再试。",
            "若是 TURN_TIMEOUT：检查 DSH 中 GMR 市场结论会话是否卡在审批/等待；可重置会话或增大 GMR_HARNESS_TIMEOUT/turnTimeoutMs。",
        ],
    }.get(fid, ["点击「检测通路」重新检查；若仍失败，查看 code/runtime/logs/backend.log 与 DSH 日志。"])
    return sol


def _bridge_fail_reason(bridge: dict, dsh: dict) -> tuple[str, str, list[str]]:
    """返回 (title, reason, solutions)，针对桥接失败细分原因。"""
    err_text = str(bridge.get("error") or "")
    low = err_text.lower()
    http_code = bridge.get("http_status")
    if http_code == 401 or "unauthorized" in low:
        return ("桥接鉴权失败（401）",
                "DSH 桥接启用了 bridgeToken，但 GMR 请求未携带或携带了不一致的令牌。",
                ["设置环境变量 GMR_HARNESS_TOKEN 与插件 cordis.patch.yml 的 bridgeToken 保持一致。",
                 "或移除插件 bridgeToken 配置（仅本机回环访问时可选），修改后重启 DSH 与 GMR 后端。"])
    if http_code == 404 or "not_found" in low:
        return ("DSH 桥接接口不存在（404）",
                "当前加载的 dsh-gmr 插件可能是旧版本（只有三个工具，没有 /conclusion 桥接）。",
                ["更新 code/dsh-plugin（v1.1.0+）并确认 desktop profile 的 dsh-gmr 链接指向最新目录。",
                 "从托盘完整退出并重新打开 DeepSeek Harness Desktop。"])
    if dsh.get("status") == "running":
        reason = "DSH Desktop 进程在运行，但本机桥接端口未监听或不可达。"
        sols = list(_solution_set("dsh_bridge"))
        if "refused" in low or "max retries" in low or "timed out" in low or "timeout" in low:
            reason += "最常见原因：插件未启用 / DSH 仍是旧插件未重启 / 端口与 GMR_HARNESS_URL 不一致。"
        return ("DSH 桥接未就绪", reason + f"（{err_text[:160]}）", sols)
    return ("DSH Desktop 未运行或桥接不可用",
            f"未检测到 DSH 进程且桥接不可达（{err_text[:160]}）。",
            _solution_set("dsh_process") + _solution_set("dsh_bridge"))


def diagnose_bridge_error(code: str, detail: str) -> list[dict]:
    """把桥接 /conclusion 返回的错误映射为故障点与解决方案。"""
    text = f"{code} {detail}".lower()
    faults = []
    if "without inject" in text or "agentpresets" in text:
        faults.append(_fault(
            "plugin_inject", "插件代码版本过旧（缺少服务注入）",
            f"DSH 返回：{detail or code}。新版桥接需要 inject 声明 agentPresets；当前加载的是未修复/旧版插件。",
            ["更新 code/dsh-plugin 为最新版（v1.1.0+）。",
             "从托盘完整退出并重新打开 DeepSeek Harness Desktop（DSH 会缓存插件代码）。",
             "重启后点击「检测通路」确认桥接版本为 1.1.0 且工具列表包含三个 gmr_* 工具。"],
            code))
    elif "account_sign_in_required" in text or "sign in" in text or "account" in text and ("auth" in text or "登录" in text):
        faults.append(_fault(
            "dsh_account", "DSH 账号未登录或账号认证不可用",
            f"DSH 返回：{detail or code}。deepseek-account 账号认证只允许在 DSH Desktop 应用内；外部 CLI/未登录会话会失败。",
            ["打开 DeepSeek Harness Desktop，确认已登录 DeepSeek 账号（不是 API Key 页面）。",
             "不要用 `dsh headless` 外部 CLI 测试——它没有桌面端账号登录态。",
             "确认插件 provider=deepseek-account、model=deepseek-flash，然后完整重启 DSH 再点击测试。"],
            code))
    elif "session_busy" in text or "正忙" in text:
        faults.append(_fault(
            "session_busy", "该周期的 GMR 结论会话正在生成",
            "同一周期的 DSH 会话上一轮尚未结束，暂时不能提交新的生成请求。",
            ["等待当前生成完成（页面显示“生成中”期间不要重复点击刷新）。",
             "若长时间卡住：查看 DSH 中“GMR 市场结论｜<周期>”会话是否停在审批/异常状态；可点击「重置 GMR 会话」后重试。",
             "避免多个页面/多人同时刷新同一周期。"],
            code))
    elif "turn_timeout" in text or "超时" in text or "timeout" in text:
        faults.append(_fault(
            "turn_timeout", "DSH 会话生成超时",
            f"在等待上限内模型未完成本轮（{detail or code}）。",
            ["检查 DSH Desktop 是否弹出权限/审批提示，或该会话持续运行未结束。",
             "点击「重置 GMR 会话」创建新一代会话后重试；避免同时多次生成。",
             "慢机器/复杂时段可调大 GMR_HARNESS_TIMEOUT（默认 130 秒）与插件 cordis.patch.yml 的 turnTimeoutMs，并重启对应进程。"],
            code))
    elif "401" in text or "unauthorized" in text:
        faults.append(_fault(
            "bridge_auth", "桥接鉴权失败",
            f"GMR 与 DSH 插件的桥接令牌不一致（{detail or code}）。",
            ["设置 GMR_HARNESS_TOKEN 与插件 cordis.patch.yml 的 bridgeToken 一致，并重启 DSH 与 GMR 后端。",
             "或移除 bridgeToken（仅限本机回环访问）。"],
            code))
    elif "404" in text or "not_found" in text:
        faults.append(_fault(
            "bridge_old", "桥接版本过旧或路由缺失",
            f"当前桥接没有 /conclusion 路由或 GMR 接口缺失（{detail or code}）。",
            ["更新 code/dsh-plugin 并完整重启 DSH；确认桌面 profile 链接到最新插件目录。",
             "确认 GMR 后端包含 /api/snapshot、/api/liquidity/radar、/api/overview/conclusion 路由（新版 backend）。"],
            code))
    elif "bridge_error" in text or "无法连接" in text or "connection" in text or "refused" in text or "不可用" in text:
        faults.append(_fault(
            "bridge_unreachable", "DSH 桥接不可达",
            f"{detail or code}",
            _solution_set("dsh_bridge"),
            code))
    else:
        faults.append(_fault(
            "session_error", "DSH 生成失败",
            f"桥接返回错误：{code} {detail}".strip()[:300],
            _solution_set("session_test") + ["查看 DSH Desktop 中“GMR 市场结论｜<周期>”会话的具体报错；必要时重置会话后重试。"],
            code))
    return faults


def get_harness_status(refresh_health: bool = True) -> dict:
    if refresh_health:
        cs._HARNESS_HEALTH["ts"] = 0.0
        cs._HARNESS_HEALTH["data"] = None
    backend_code, backend_body, backend_ms, backend_err = _http_get(_gmr_base() + "/api/health", headers=_gmr_headers(), timeout=2.0)
    backend_ok = backend_code == 200 and isinstance(backend_body, dict) and backend_body.get("status") == "ok"
    endpoints = gmr_endpoint_checks() if backend_ok else []
    insight_ok = bool(endpoints) and all(e["status"] == "ok" for e in endpoints)
    dsh = dsh_process_status()
    bridge = bridge_health_snapshot()
    health = bridge.get("health") if bridge.get("ok") else None
    plugin_version = (health or {}).get("version") or ""
    tools_reported = (health or {}).get("tools") if isinstance(health, dict) else None
    tools_ok = bool(bridge.get("ok") and isinstance(tools_reported, list) and all(t in tools_reported for t in EXPECTED_TOOLS))
    tools_unknown = bool(bridge.get("ok") and not isinstance(tools_reported, list))
    provider = (health or {}).get("provider") or ""
    model = (health or {}).get("model") or ""
    pref = (os.environ.get("GMR_AI_PROVIDER") or "auto").strip().lower()
    harness_on = cs.harness_enabled()
    key_ok = cs.deepseek_configured()

    steps: list[dict] = []
    faults: list[dict] = []

    # 1) GMR 后端
    if backend_ok:
        steps.append({"id": "gmr_backend", "name": "GMR 后端服务", "status": "ok",
                      "detail": f"http://127.0.0.1:{getattr(config, 'PORT', 8000)} 正常（PID {(backend_body or {}).get('pid')}，耗时 {backend_ms}ms）",
                      "suggestions": []})
    else:
        reason = f"无法访问 GMR 后端 /api/health：{backend_err or ('HTTP ' + str(backend_code))}"
        f = _fault("gmr_backend", "GMR 后端不可用", reason, _solution_set("gmr_backend"))
        faults.append(f)
        steps.append({"id": "gmr_backend", "name": "GMR 后端服务", "status": "fail", "detail": reason, "error": reason,
                      "suggestions": f["solutions"]})

    # 2) GMR 只读接口
    if not backend_ok:
        steps.append({"id": "gmr_insight", "name": "GMR 只读数据接口（快照/流动性/规则结论）", "status": "fail",
                      "detail": "GMR 后端不可用，跳过接口检查", "error": "backend unavailable", "endpoints": [],
                      "suggestions": _solution_set("gmr_insight")})
    elif insight_ok:
        steps.append({"id": "gmr_insight", "name": "GMR 只读数据接口（快照/流动性/规则结论）", "status": "ok",
                      "detail": "4 个接口全部返回 200：" + "、".join(f"{e['name']} {e['elapsed_ms']}ms" for e in endpoints),
                      "endpoints": endpoints, "suggestions": []})
    else:
        bad = [e for e in endpoints if e["status"] != "ok"]
        reason = "；".join(f"{e['name']}（{e['path']}）：{e.get('error') or ('HTTP ' + str(e.get('http_status')))}" for e in bad)
        f = _fault("gmr_insight", "GMR 只读接口异常", reason, _solution_set("gmr_insight"))
        faults.append(f)
        steps.append({"id": "gmr_insight", "name": "GMR 只读数据接口（快照/流动性/规则结论）", "status": "fail",
                      "detail": reason, "error": reason, "endpoints": endpoints, "suggestions": f["solutions"]})

    # 3) DSH 进程
    if dsh["status"] == "running":
        steps.append({"id": "dsh_process", "name": "DeepSeek Harness Desktop 进程", "status": "ok",
                      "detail": dsh["detail"], "suggestions": []})
    else:
        reason = dsh["detail"]
        f = _fault("dsh_process", "DeepSeek Harness Desktop 未运行", reason, _solution_set("dsh_process"))
        faults.append(f)
        steps.append({"id": "dsh_process", "name": "DeepSeek Harness Desktop 进程",
                      "status": "warn" if dsh["status"] == "unknown" else "fail",
                      "detail": reason, "error": reason, "suggestions": f["solutions"]})

    # 4) DSH 桥接
    if bridge.get("ok"):
        detail = (f"版本 {plugin_version or '未知'} · provider={provider} · model={model} · 端口 {health.get('port')} · "
                  f"待处理 {health.get('pendingTurns', 0)} · 活跃会话 {len(health.get('activeSessions') or [])} · 耗时 {bridge.get('elapsed_ms')}ms")
        steps.append({"id": "dsh_bridge", "name": "dsh-gmr 本机桥接（/health）", "status": "ok",
                      "detail": detail, "health": health, "suggestions": []})
    else:
        title, reason, sols = _bridge_fail_reason(bridge, dsh)
        f = _fault("dsh_bridge", title, reason, sols)
        faults.append(f)
        steps.append({"id": "dsh_bridge", "name": "dsh-gmr 本机桥接（/health）", "status": "fail",
                      "detail": reason, "error": bridge.get("error"), "suggestions": sols})

    # 5) 插件工具
    if not bridge.get("ok"):
        steps.append({"id": "plugin_tools", "name": "插件工具注册（3 个 gmr_* 工具）", "status": "fail",
                      "detail": "桥接不可用，无法确认工具列表", "error": "bridge unavailable",
                      "suggestions": _solution_set("plugin_tools")})
    elif tools_ok:
        steps.append({"id": "plugin_tools", "name": "插件工具注册（3 个 gmr_* 工具）", "status": "ok",
                      "detail": "已注册：" + "、".join(tools_reported), "tools": tools_reported, "suggestions": []})
    elif tools_unknown:
        reason = ("桥接 /health 未上报工具列表：可能 DSH 仍加载旧版/未修复插件或未完整重启。"
                  "若此前出现过 `cannot get property \"agentPresets\" without inject`，说明当前仍是旧插件。")
        f = _fault("plugin_tools", "插件版本较旧或未完整重启", reason,
                   ["更新 code/dsh-plugin 至最新版（v1.1.0+：声明 agentPresets 注入并在 /health 上报 tools）。",
                    "从托盘完整退出并重新打开 DeepSeek Harness Desktop。",
                    "重启后再次「检测通路」，确认工具列表显示三个 gmr_* 工具。"])
        faults.append(f)
        steps.append({"id": "plugin_tools", "name": "插件工具注册（3 个 gmr_* 工具）", "status": "warn",
                      "detail": reason, "error": "tools_not_reported", "suggestions": f["solutions"]})
    else:
        missing = [t for t in EXPECTED_TOOLS if not isinstance(tools_reported, list) or t not in tools_reported]
        reason = f"插件未注册预期工具：{', '.join(missing)}（已上报：{tools_reported}）"
        f = _fault("plugin_tools", "插件工具缺失", reason, _solution_set("plugin_tools"))
        faults.append(f)
        steps.append({"id": "plugin_tools", "name": "插件工具注册（3 个 gmr_* 工具）", "status": "fail",
                      "detail": reason, "error": reason, "tools": tools_reported, "suggestions": f["solutions"]})

    # 6) Provider / GMR 侧配置
    cfg_issues = []
    if not harness_on:
        cfg_issues.append("GMR_HARNESS_ENABLED=false：GMR 已关闭 Harness 桥接")
    if pref not in ("auto", "harness", "deepseek-harness"):
        cfg_issues.append(f"GMR_AI_PROVIDER={pref}：当前未优先使用 Harness（需 auto 或 harness）")
    if pref == "deepseek" and not key_ok:
        cfg_issues.append("GMR_AI_PROVIDER=deepseek 但未配置 DeepSeek API Key")
    if bridge.get("ok") and provider and provider != "deepseek-account":
        cfg_issues.append(f"桥接 provider={provider}（默认 deepseek-account；若账号 provider 不可用将返回 ACCOUNT_SIGN_IN_REQUIRED）")
    if bridge.get("ok") and health.get("gmrBaseUrl") and health.get("gmrBaseUrl") != _gmr_base():
        cfg_issues.append(f"插件 gmrBaseUrl={health.get('gmrBaseUrl')} 与当前 GMR 后端 {_gmr_base()} 不一致")
    if not cfg_issues:
        steps.append({"id": "provider_config", "name": "Provider 与 GMR 侧配置", "status": "ok",
                      "detail": f"GMR_AI_PROVIDER={pref} · harness_enabled={harness_on} · DeepSeek API Key={'已配置（优先 DeepSeek）' if key_ok and pref != 'harness' else '未配置（走 Harness 桥接）'} · 插件 provider={provider or '—'} / model={model or '—'}",
                      "suggestions": []})
    else:
        reason = "；".join(cfg_issues)
        sols = []
        if not harness_on or pref not in ("auto", "harness", "deepseek-harness"):
            sols.append("设置环境变量 GMR_HARNESS_ENABLED=true 且 GMR_AI_PROVIDER=auto（或 harness），然后重启 GMR 后端。")
        if "gmrBaseUrl" in reason:
            sols.append("统一插件 cordis.patch.yml 的 baseUrl 与 GMR 后端端口（app.conf/--port），重启 DSH 与 GMR 后端。")
        if provider and provider != "deepseek-account":
            sols.append("建议插件 cordis.patch.yml 使用 provider: deepseek-account、model: deepseek-flash，并确认 DSH Desktop 已登录账号。")
        if pref == "deepseek" and not key_ok:
            sols.append("设置 GMR_AI_PROVIDER=auto/harness，或在系统设置填写 DeepSeek API Key。")
        sols.extend(_solution_set("provider_config"))
        f = _fault("provider_config", "Provider / 配置需要调整", reason, sols)
        faults.append(f)
        steps.append({"id": "provider_config", "name": "Provider 与 GMR 侧配置", "status": "warn",
                      "detail": reason, "error": reason, "suggestions": sols})

    # 第 7 步：真实会话测试（仅提示入口；测试结果由 /harness-test 返回）
    steps.append({"id": "session_test", "name": "DSH 会话实测（生成结论）", "status": "not_tested",
                  "detail": "点击「实测生成结论」会创建/调用一次 DSH 原生会话（GMR 市场结论｜<周期>），消耗少量账号额度。",
                  "suggestions": []})

    core_ready = backend_ok and insight_ok and bridge.get("ok") and tools_ok and harness_on and pref in ("auto", "harness", "deepseek-harness")
    if not backend_ok or not insight_ok:
        overall = "unavailable"
        summary = "GMR 后端或只读接口异常，Harness 通路当前不可用。"
    elif not bridge.get("ok") or not tools_ok or not harness_on or pref not in ("auto", "harness", "deepseek-harness"):
        overall = "degraded"
        summary = "GMR 侧正常，但 DSH 桥接/插件/配置存在问题；AI 结论会回退为规则结论。"
    else:
        overall = "ok"
        summary = "Harness 通路各段正常，可在「市场结论」页生成 AI 结论；建议点击「实测生成结论」验证一次完整会话。"

    return {
        "checked_at": now_iso(),
        "overall": overall,
        "ready": core_ready,
        "summary": summary,
        "config": {
            "harness_url": cs.harness_url(), "harness_enabled": harness_on,
            "ai_provider_pref": pref, "deepseek_configured": key_ok,
            "gmr_api_token_configured": bool((getattr(config, "API_TOKEN", "") or "").strip()),
            "gmr_backend_url": _gmr_base(),
            "dsh_process": dsh,
            "bridge_health": health or None,
            "plugin_version": plugin_version,
            "plugin_provider": provider, "plugin_model": model,
            "plugin_tools": tools_reported if isinstance(tools_reported, list) else None,
        },
        "steps": steps,
        "faults": faults,
        "expected_tools": EXPECTED_TOOLS,
        "quick_reference": [
            {"code": "ACCOUNT_SIGN_IN_REQUIRED", "problem": "DSH 账号认证不可用",
             "solutions": ["在 DSH Desktop 登录 DeepSeek 账号并保持运行。", "不要用外部 `dsh headless` 测试；账号登录态仅在 DSH 应用内有效。", "重启 DSH 后再点「实测生成结论」。"]},
            {"code": "cannot get property \"agentPresets\" without inject", "problem": "DSH 加载的是未修复旧插件",
             "solutions": ["更新 code/dsh-plugin 至最新版（已声明 agentPresets 注入）。", "从托盘完整退出并重新打开 DSH（会缓存插件代码）。"]},
            {"code": "BRIDGE_UNAVAILABLE / connection refused", "problem": "11232 端口无监听或 DSH 未运行",
             "solutions": ["启动 DSH Desktop 并确认 Plugins 中 dsh-gmr 已启用。", "核对插件 port（默认 11232）与 GMR_HARNESS_URL 一致。", "完整重启 DSH。"]},
            {"code": "404 not_found", "problem": "桥接旧版或无 /conclusion 接口",
             "solutions": ["重新链接/更新 desktop profile 的 dsh-gmr 到最新 code/dsh-plugin。", "完整重启 DSH。"]},
            {"code": "401 unauthorized", "problem": "桥接令牌不一致",
             "solutions": ["GMR_HARNESS_TOKEN 与插件 bridgeToken 保持一致并重启两端。"]},
            {"code": "SESSION_BUSY", "problem": "同一周期会话正在生成",
             "solutions": ["等待上一轮结束；或点击「重置 GMR 会话」后重试。"]},
            {"code": "TURN_TIMEOUT", "problem": "DSH 会话超时",
             "solutions": ["检查 DSH 是否有审批/卡住会话；点击「重置 GMR 会话」。", "调大 GMR_HARNESS_TIMEOUT 与插件 turnTimeoutMs 并重启。"]},
        ],
    }


def run_harness_test(period: str = "1W") -> dict:
    """执行一次真实 DSH 会话生成测试（会消耗少量 DSH 账号额度；不写入结论缓存）。"""
    if period not in ("1D", "1W", "1M", "3M", "6M", "1Y"):
        period = "1W"
    status = get_harness_status(refresh_health=True)
    bridge_step = next((s for s in status["steps"] if s["id"] == "dsh_bridge"), None)
    if not status["config"]["harness_enabled"]:
        return {"ok": False, "period": period, "code": "HARNESS_DISABLED",
                "error": "GMR_HARNESS_ENABLED=false，GMR 侧已禁用 Harness 桥接",
                "faults": [_fault("provider_config", "Harness 桥接被关闭", "GMR_HARNESS_ENABLED=false",
                                  _solution_set("provider_config"), "HARNESS_DISABLED")],
                "status": status}
    if not bridge_step or bridge_step["status"] != "ok":
        faults = [f for f in status["faults"] if f["id"] in ("dsh_bridge", "dsh_process", "gmr_insight", "gmr_backend")]
        return {"ok": False, "period": period, "code": "BRIDGE_NOT_READY",
                "error": (bridge_step or {}).get("error") or "DSH 桥接未就绪，无法进行实测",
                "faults": faults or status["faults"], "status": status}
    url = cs.harness_url() + "/conclusion"
    timeout = max(30.0, float(os.environ.get("GMR_HARNESS_TIMEOUT", "130")))
    t0 = time.time()
    code, body, elapsed, err = _http_post(url, {"period": period}, headers=_bridge_headers(), timeout=timeout)
    elapsed = int((time.time() - t0) * 1000)
    if err:
        msg = f"调用 DSH 桥接失败：{err[:300]}"
        return {"ok": False, "period": period, "code": "BRIDGE_UNREACHABLE", "error": msg, "elapsed_ms": elapsed,
                "faults": diagnose_bridge_error("BRIDGE_UNREACHABLE", msg), "status": status}
    if not isinstance(body, dict) or not body.get("ok"):
        bcode = str((body or {}).get("code") or f"HTTP_{code}")
        detail = str((body or {}).get("detail") or (body or {}).get("error") or "")
        msg = f"DSH 生成失败（{bcode}）：{detail[:300]}"
        faults = diagnose_bridge_error(bcode, detail)
        # 更新 status 中 session_test 步骤为失败
        for s in status["steps"]:
            if s["id"] == "session_test":
                s.update({"status": "fail", "detail": msg, "error": bcode, "suggestions": faults[0]["solutions"] if faults else []})
        status["overall"] = "degraded"
        status["summary"] = "实测生成失败：" + msg
        status["faults"] = status.get("faults", []) + faults
        return {"ok": False, "period": period, "code": bcode, "error": msg, "elapsed_ms": elapsed,
                "faults": faults, "status": status}
    text = str(body.get("text") or "")
    parsed = cs._parse_ai_json(text)
    normalized = cs._normalize_ai(parsed, text, {"headline": "", "risks": [], "cannot_judge": []},
                                  {"provider": "deepseek-harness"})
    for s in status["steps"]:
        if s["id"] == "session_test":
            s.update({"status": "ok",
                      "detail": f"DSH 会话生成成功：{body.get('sessionTitle') or body.get('sessionId')}（耗时 {body.get('elapsedMs', elapsed)}ms，会话 {body.get('sessionId')}）",
                      "suggestions": []})
    status["overall"] = "ok"
    status["summary"] = "实测生成成功：DSH 原生会话已返回结论文本。"
    return {
        "ok": True, "period": period, "elapsed_ms": elapsed,
        "session_id": body.get("sessionId"), "session_title": body.get("sessionTitle"),
        "model": body.get("model"), "dsh_provider": body.get("dshProvider"),
        "usage": body.get("usage"), "parse_status": normalized.get("parse_status"),
        "headline": normalized.get("headline"), "text_preview": text[:1000],
        "faults": [], "status": status,
    }


def reset_harness_session(period: str = "1W") -> dict:
    if period not in ("1D", "1W", "1M", "3M", "6M", "1Y"):
        period = "1W"
    url = cs.harness_url() + "/session/reset"
    code, body, elapsed, err = _http_post(url, {"period": period}, headers=_bridge_headers(), timeout=8.0)
    if err:
        msg = f"重置会话失败：{err[:240]}"
        return {"ok": False, "period": period, "code": "BRIDGE_UNREACHABLE", "error": msg,
                "faults": diagnose_bridge_error("BRIDGE_UNREACHABLE", msg)}
    if code != 200 or not isinstance(body, dict) or not body.get("ok"):
        bcode = str((body or {}).get("code") or f"HTTP_{code}")
        detail = str((body or {}).get("error") or "")
        return {"ok": False, "period": period, "code": bcode, "error": detail[:300],
                "faults": diagnose_bridge_error(bcode, detail)}
    return {"ok": True, "period": period, "result": body, "elapsed_ms": elapsed}

# -*- coding: utf-8 -*-
"""总览结论：先规则、后可选 DeepSeek。无 Key 或调用失败时只返回规则结论。"""
from __future__ import annotations

import json
import os
import time
from typing import Any

import requests

from .. import db
from ..utils import now_iso
from .snapshot_service import build_snapshot

CACHE_PREFIX = "conclusion_cache:"
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_HARNESS_URL = "http://127.0.0.1:11232"
_HARNESS_HEALTH = {"ts": 0.0, "data": None}


def _fmt_theme_list(rows: list[dict]) -> str:
    if not rows:
        return "样本不足"
    return "、".join(f"{x['name']} {x['value']:+.2f}%" for x in rows)


def build_rule_conclusion(period: str = "1W", as_of: str | None = None) -> dict:
    snap = build_snapshot(period, as_of)
    cn = snap["industry"]["cn"]
    us = snap["industry"]["us"]
    liq = snap["liquidity"]
    cannot = ["当前不能判断全球产业趋势：产业样本仍偏中国，全球综合口径已下线。"]
    if us["valid"] < 8:
        cannot.append("美国产业有效主题不足，美国产业结论仅作有限观察。")
    risks = []
    if snap["anomalies"]:
        a = snap["anomalies"][0]
        risks.append(f"{a['name']} 出现统计异常（Z={a['z']}），需回到产品详情核查。")
    if snap["divergences"]:
        risks.append(snap["divergences"][0].get("title") or "存在需要核查的背离信号。")
    if (liq.get("global") or {}).get("state") == "tight":
        risks.append("全球流动性代理偏紧，需结合美元与美债利率继续观察。")
    headline = (
        f"{period} 中国产业偏强：{_fmt_theme_list(cn['top'])}；"
        f"偏弱：{_fmt_theme_list(cn['bottom'])}。"
        f"中国流动性{liq.get('cn', {}).get('state_label', '数据不足')}，"
        f"美国流动性{liq.get('us', {}).get('state_label', '数据不足')}。"
    )
    evidence = []
    for row in cn["top"] + cn["bottom"]:
        evidence.append({"id": row["id"], "text": f"中国产业 {row['name']} {row['value']:+.2f}%"})
    for scope in ("cn", "us", "global"):
        block = liq.get(scope) or {}
        for m in block.get("metrics") or []:
            evidence.append({"id": m["id"], "text": f"{m['name']} {m.get('display') or '—'}（{m.get('state_label')}）"})
    return {
        "period": period,
        "as_of": snap["as_of"],
        "mode": snap["mode"],
        "source": "rule",
        "headline": headline,
        "industry_cn": f"中国市场有效主题 {cn['valid']}/{cn['total']}。偏强 {_fmt_theme_list(cn['top'])}；偏弱 {_fmt_theme_list(cn['bottom'])}。",
        "industry_us": f"美国市场有效主题 {us['valid']}/{us['total']}。偏强 {_fmt_theme_list(us['top'])}；偏弱 {_fmt_theme_list(us['bottom'])}。",
        "liquidity_cn": f"中国流动性代理：{liq.get('cn', {}).get('state_label', '数据不足')}。",
        "liquidity_us": f"美国流动性代理：{liq.get('us', {}).get('state_label', '数据不足')}。",
        "liquidity_global": f"全球流动性代理：{liq.get('global', {}).get('state_label', '数据不足')}。",
        "risks": risks[:3],
        "cannot_judge": cannot,
        "evidence": evidence[:12],
        "disclaimer": snap["disclaimer"],
        "snapshot_hash": snap["snapshot_hash"],
        "snapshot": snap,
    }


def _api_key() -> str:
    env = (os.environ.get("GMR_DEEPSEEK_API_KEY") or "").strip()
    if env:
        return env
    return (db.get_setting("deepseek_api_key", "") or "").strip()


def deepseek_configured() -> bool:
    return bool(_api_key())


def _cache_key(period: str, snapshot_hash: str) -> str:
    return f"{CACHE_PREFIX}{period}:{snapshot_hash}"


def _load_cache(period: str, snapshot_hash: str) -> dict | None:
    raw = db.get_setting(_cache_key(period, snapshot_hash), "")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return None


def _save_cache(period: str, snapshot_hash: str, payload: dict) -> None:
    db.set_setting(_cache_key(period, snapshot_hash), json.dumps(payload, ensure_ascii=False))


def _call_deepseek(rule: dict) -> dict[str, Any]:
    key = _api_key()
    compact = {
        "rule": {k: rule[k] for k in (
            "headline", "industry_cn", "industry_us", "liquidity_cn", "liquidity_us",
            "liquidity_global", "risks", "cannot_judge", "evidence", "disclaimer")},
        "snapshot": rule["snapshot"],
    }
    prompt = (
        "你是市场观察助手。只能根据给定 JSON 归纳，不得补充外部事实，不得给出买卖或仓位建议。"
        "流动性是代理指标，不能写成真实资金流入。必须保留“不能判断全球产业趋势”。"
        "只输出 JSON：{\"headline\":\"\",\"paragraphs\":[\"\",\"\"],\"watchouts\":[\"\"],"
        "\"confidence\":\"low|medium|high\",\"limitations\":[\"\"]}。"
        f"输入：{json.dumps(compact, ensure_ascii=False, separators=(',', ':'))}"
    )
    resp = requests.post(
        DEEPSEEK_URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": os.environ.get("GMR_DEEPSEEK_MODEL", "deepseek-chat"),
            "temperature": 0.2,
            "max_tokens": 400,
            "messages": [
                {"role": "system", "content": "只根据用户提供的结构化快照写观察结论。"},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=40,
    )
    resp.raise_for_status()
    data = resp.json()
    text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    parsed = json.loads(text)
    usage = data.get("usage") or {}
    return {
        "headline": parsed.get("headline") or rule["headline"],
        "paragraphs": parsed.get("paragraphs") or [],
        "watchouts": parsed.get("watchouts") or [],
        "confidence": parsed.get("confidence") or "medium",
        "limitations": parsed.get("limitations") or rule["cannot_judge"],
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
        },
    }


def harness_enabled() -> bool:
    return str(os.environ.get("GMR_HARNESS_ENABLED", "true")).lower() not in ("0", "false", "no", "off")


def harness_url() -> str:
    return (os.environ.get("GMR_HARNESS_URL") or DEFAULT_HARNESS_URL).rstrip("/")


def _harness_headers() -> dict:
    token = (os.environ.get("GMR_HARNESS_TOKEN") or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def harness_health(force: bool = False) -> dict | None:
    """检查 DSH 内部插件桥接是否在线（缓存 3 秒）。"""
    if not harness_enabled():
        return None
    now = time.time()
    if not force and _HARNESS_HEALTH["data"] is not None and now - _HARNESS_HEALTH["ts"] < 3:
        return _HARNESS_HEALTH["data"]
    data = None
    try:
        resp = requests.get(f"{harness_url()}/health", headers=_harness_headers(), timeout=1.5)
        if resp.ok:
            body = resp.json()
            if isinstance(body, dict) and body.get("ok"):
                data = body
    except Exception:  # noqa: BLE001
        data = None
    _HARNESS_HEALTH["ts"] = now
    _HARNESS_HEALTH["data"] = data
    return data


def _parse_ai_json(text: str) -> dict | None:
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(raw[start:end + 1])
        return parsed if isinstance(parsed, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _normalize_ai(parsed: dict | None, text: str, rule: dict, meta: dict) -> dict:
    def str_list(value, fallback):
        if isinstance(value, list):
            items = [str(x).strip() for x in value if str(x).strip()]
            if items:
                return items[:8]
        return list(fallback or [])

    if parsed:
        conf = str(parsed.get("confidence") or "medium").lower()
        if conf not in ("low", "medium", "high"):
            conf = "medium"
        headline = str(parsed.get("headline") or "").strip() or rule["headline"]
        paragraphs = str_list(parsed.get("paragraphs"), [])
        watchouts = str_list(parsed.get("watchouts"), rule.get("risks") or [])
        limitations = str_list(parsed.get("limitations"), rule.get("cannot_judge") or [])
        parse_status = "json"
    else:
        lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        headline = lines[0][:200] if lines else rule["headline"]
        rest = "\n".join(lines[1:]).strip() if len(lines) > 1 else (text or "").strip()
        paragraphs = [rest[:2000]] if rest else [headline]
        watchouts = list(rule.get("risks") or [])
        limitations = list(rule.get("cannot_judge") or [])
        parse_status = "text"
    return {
        "headline": headline[:300],
        "paragraphs": paragraphs,
        "watchouts": watchouts,
        "confidence": conf if parsed else "medium",
        "limitations": limitations,
        **meta,
        "parse_status": parse_status,
    }


def _call_harness(period: str, rule: dict) -> dict:
    """调用 DSH 内部 dsh-gmr 插件桥接：由 DSH 原生会话（deepseek-account 登录态）调用 gmr_* 工具生成结论。"""
    url = harness_url()
    timeout = float(os.environ.get("GMR_HARNESS_TIMEOUT", "130"))
    resp = requests.post(f"{url}/conclusion", json={"period": period}, headers=_harness_headers(), timeout=timeout)
    try:
        body = resp.json()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Harness 桥接返回非 JSON（HTTP {resp.status_code}）") from e
    if not resp.ok or not body.get("ok"):
        code = body.get("code") or f"HTTP_{resp.status_code}"
        detail = body.get("detail") or body.get("error") or ""
        raise RuntimeError(f"Harness 桥接失败（{code}）：{str(detail)[:300]}")
    text = str(body.get("text") or "").strip()
    if not text:
        raise RuntimeError("Harness 会话未返回结论文本")
    parsed = _parse_ai_json(text)
    meta = {
        "provider": "deepseek-harness",
        "session_id": body.get("sessionId"),
        "session_title": body.get("sessionTitle"),
        "dsh_provider": body.get("dshProvider"),
        "model": body.get("model"),
        "usage": body.get("usage") or None,
        "harness_elapsed_ms": body.get("elapsedMs"),
    }
    return _normalize_ai(parsed, text, rule, meta)


def get_conclusion(period: str = "1W", use_ai: bool = True, force: bool = False,
                   as_of: str | None = None) -> dict:
    rule = build_rule_conclusion(period, as_of)
    provider_pref = (os.environ.get("GMR_AI_PROVIDER") or "auto").strip().lower()
    key_ok = deepseek_configured()
    out = {
        "period": period,
        "as_of": rule["as_of"],
        "replay_as_of": as_of or None,
        "mode": rule["mode"],
        "rule": {k: v for k, v in rule.items() if k != "snapshot"},
        "ai": None,
        "ai_status": "skipped",
        "ai_message": "未调用 AI",
        "deepseek_configured": key_ok,
        "harness_enabled": harness_enabled(),
        "harness_available": None,
        "generated_at": now_iso(),
    }
    if not use_ai:
        return out
    cached = None if force else _load_cache(period, rule["snapshot_hash"])
    if cached:
        out["ai"] = cached
        out["ai_status"] = "cached"
        out["ai_message"] = "命中本地缓存，未重复消耗模型调用（点击刷新可强制重算）。"
        out["harness_available"] = cached.get("provider") == "deepseek-harness" or harness_health() is not None
        return out
    use_deepseek = key_ok and provider_pref in ("auto", "deepseek", "deepseek-api")
    use_harness = provider_pref in ("auto", "harness", "deepseek-harness") and (not use_deepseek or provider_pref != "auto")
    if provider_pref == "auto":
        use_harness = (not use_deepseek) and harness_enabled()
    if use_deepseek:
        try:
            ai = _call_deepseek(rule)
            ai.setdefault("provider", "deepseek-api")
            _save_cache(period, rule["snapshot_hash"], ai)
            out["ai"] = ai
            out["ai_status"] = "ok"
            out["ai_message"] = "已根据压缩快照生成 AI 结论。"
            out["harness_available"] = harness_health() is not None
        except Exception as e:  # noqa: BLE001
            out["ai_status"] = "error"
            out["ai_message"] = f"AI 调用失败，已回退规则结论：{e}"
        return out
    if use_harness:
        health = harness_health()
        out["harness_available"] = health is not None
        if health is None:
            out["ai_status"] = "no_key"
            out["ai_message"] = (
                "未配置 DeepSeek API Key；DeepSeek Harness 桥接不可用"
                f"（{harness_url()} 未就绪）。请启动 DSH Desktop 并启用 dsh-gmr 插件后重试，当前仅展示规则结论。"
            )
            return out
        try:
            ai = _call_harness(period, rule)
            _save_cache(period, rule["snapshot_hash"], ai)
            out["ai"] = ai
            out["ai_status"] = "ok"
            out["ai_message"] = (
                f"已通过 DeepSeek Harness 插件会话生成结论（{ai.get('session_title') or ai.get('session_id') or 'DSH 会话'}）。"
            )
        except Exception as e:  # noqa: BLE001
            out["ai_status"] = "error"
            out["ai_message"] = f"DeepSeek Harness 生成失败，已回退规则结论：{e}"
        return out
    out["ai_status"] = "no_key"
    out["ai_message"] = "未配置 DeepSeek API Key；开启 DeepSeek Harness 桥接并启用 dsh-gmr 插件也可生成 AI 结论，当前仅展示规则结论。"
    return out

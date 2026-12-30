# -*- coding: utf-8 -*-
"""离线可交互单文件 HTML 快照渲染：按 screenshot_config 生成自包含 HTML（内嵌样式/数据/ECharts，无外链）。"""
from __future__ import annotations

import html
import json
import math

from .. import config, db
from ..services import market_service
from ..utils import now_iso

BASE_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f1f5f9;color:#0f172a;font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",sans-serif}
.page{max-width:1280px;margin:0 auto;padding:22px 24px 36px}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:16px 20px;margin-bottom:14px;box-shadow:0 1px 2px rgba(15,23,42,.05)}
.header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px}
.brand{font-weight:800;letter-spacing:.08em;color:#0f172a;font-size:13px}
h1{margin:6px 0 0;font-size:22px}
h2{margin:0 0 10px;font-size:16px}
.sub{color:#64748b;font-size:13px;margin-top:4px}
.meta{text-align:right;font-size:12px;color:#64748b;line-height:1.7;white-space:nowrap}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 10px;border-bottom:1px solid #e2e8f0;text-align:left;vertical-align:middle}
th{background:#f8fafc;color:#475569;font-weight:600;white-space:nowrap}
.muted{color:#64748b;font-size:12px}
.up{color:var(--up)} .down{color:var(--down)}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;background:#eef2ff;color:#4338ca;white-space:nowrap}
.badge.proxy{background:#fff7ed;color:#c2410c}
.badge.warn{background:#fff7ed;color:#c2410c}
.badge.ok{background:#ecfdf5;color:#047857}
.badge.bad{background:#fef2f2;color:#b91c1c}
.flex{display:flex;gap:12px;flex-wrap:wrap}
.stat{flex:1;min-width:130px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px}
.stat .k{font-size:12px;color:#64748b}
.stat .v{font-size:19px;font-weight:700;margin-top:4px}
.banner-sim{background:#f59e0b;color:#fff;text-align:center;padding:6px;font-weight:700;letter-spacing:.04em}
.watermark{position:fixed;top:36%;left:50%;transform:translate(-50%,-50%) rotate(-24deg);font-size:96px;color:rgba(245,158,11,.16);font-weight:800;pointer-events:none;z-index:99;white-space:nowrap}
.footer{margin-top:16px;color:#64748b;font-size:12px;border-top:1px solid #e2e8f0;padding-top:10px;line-height:1.7}
.chart{width:100%;height:420px}
.legend{display:flex;gap:16px;align-items:center;font-size:12px;color:#475569;margin:6px 0 8px}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:middle}
ul{margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.9}
"""


def _esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


def _echarts_js() -> str:
    p = config.STATIC_VENDOR_DIR / "echarts.min.js"
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


def _colors(settings: dict):
    if settings.get("color_scheme") == "green_up":
        return "#12A594", "#E5484D"
    return "#E5484D", "#12A594"


def _sign_class(v, up_color):
    if v is None:
        return ""
    if abs(v) < 1e-9:
        return ""
    is_up = v > 0
    red_up = up_color == "#E5484D"
    return "up" if (is_up == red_up) else "down"


def _fmt_val(v, unit=""):
    if v is None:
        return "—"
    if unit == "%":
        return f"{v:+.2f}%"
    if unit == "z":
        return f"{v:+.2f}"
    if unit == "":
        return f"{v:+.2f}"
    return f"{v:.2f}{unit}"


def _page(title: str, subtitle: str, body: str, settings: dict, *, mode: str, source: str = "",
          script: str = "", uses_echarts: bool = False, footer_extra: str = "") -> str:
    up, down = _colors(settings)
    gen = now_iso()
    sim = mode == "simulated"
    banner = ('<div class="banner-sim">模拟数据模式 — 本页所有行情与指标均为程序模拟生成，不代表真实市场</div>'
              '<div class="watermark">模拟数据</div>') if sim else ""
    echarts_block = ""
    if uses_echarts:
        echarts_block = "<script>" + _echarts_js() + "</script>" + script
    else:
        echarts_block = script
    status_txt = "模拟数据（simulated）" if sim else "真实公开延迟源（delayed）"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(title)} - Global Market Radar</title>
<style>:root{{--up:{up};--down:{down}}}{BASE_CSS}</style>
</head>
<body>
{_esc(banner) if False else banner}
<div class="page">
  <div class="card header">
    <div>
      <div class="brand">GLOBAL MARKET RADAR</div>
      <h1>{_esc(title)}</h1>
      <div class="sub">{_esc(subtitle)}</div>
    </div>
    <div class="meta">生成时间：{_esc(gen)}<br/>数据模式：{_esc('模拟数据' if sim else '真实数据（公开延迟源）')}<br/>数据状态：{_esc(status_txt)}</div>
  </div>
  {body}
  <div class="footer">
    数据来源：{_esc(source or '新浪财经 / 东方财富（公开免费接口，延迟行情）')}；数据状态：{_esc(status_txt)}。{_esc(footer_extra)}<br/>
    本页面为离线快照（自包含单文件，不依赖网络与后端服务），仅供市场观察与研究，不构成任何投资建议。
  </div>
</div>
{echarts_block}
</body>
</html>"""


def _error_page(title: str, message: str, settings: dict, mode: str) -> str:
    body = f'<div class="card"><h2>无法生成该界面快照</h2><p class="muted">{_esc(message)}</p></div>'
    return _page(title, "生成失败提示", body, settings, mode=mode)


# ---------------- SVG 雷达 ----------------

def _nice_ceil(v: float) -> float:
    if not v or v <= 0:
        return 1.0
    import math as _m
    exp = _m.floor(_m.log10(v))
    base = 10 ** exp
    f = v / base
    for step in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if f <= step + 1e-9:
            return round(step * base, 4)
    return round(10 * base, 4)


def _radar_vmax(items: list[dict], metric_meta: dict, scale_mode: str) -> float:
    fixed = float(metric_meta.get("fixed_scale") or 10.0)
    if (scale_mode or "auto") != "auto":
        return fixed
    vals = [abs(float(it["value"])) for it in items
            if it.get("has_data") and it.get("value") is not None]
    if not vals:
        return fixed
    return _nice_ceil(max(max(vals) * 1.12, fixed * 0.12))


def _radar_svg(items: list[dict], metric_meta: dict, sign_mode: str, up_color: str, down_color: str,
               scale_mode: str = "auto", width: int = 1040, height: int = 680) -> str:
    n = max(len(items), 1)
    cx, cy = width / 2.0, height / 2.0 + 4
    R = 230.0
    r_inner = 16.0
    unit = metric_meta.get("unit", "")
    vmax = _radar_vmax(items, metric_meta, scale_mode)
    near_zero = vmax * 0.03
    zero_color = "#9CA3AF"
    grid_color = "#E2E8F0"
    axis_color = "#CBD5E1"
    bidir = sign_mode == "bidirectional"
    r_zero = R * 0.45 if bidir else 0.0
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" font-family="Microsoft YaHei, PingFang SC, sans-serif">']
    out.append(f'<rect width="{width}" height="{height}" fill="#ffffff"/>')
    for k in range(1, 6):
        r = r_inner + (R - r_inner) * k / 5.0
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="{grid_color}" '
                   f'stroke-width="1" stroke-dasharray="3 4"/>')
    if bidir:
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_zero:.1f}" fill="none" stroke="#64748B" stroke-width="1.5"/>')
        out.append(f'<text x="{cx + 6:.1f}" y="{cy - r_zero + 15:.1f}" font-size="11" fill="#64748B">零轴 0{_esc(unit)}</text>')
    for k in range(1, 6):
        val = vmax * k / 5.0
        lbl = "%g%s" % (round(val, 2), unit)
        if bidir:
            rp = r_zero + (R - r_zero) * k / 5.0
            rn = r_zero - (r_zero - r_inner) * k / 5.0
            out.append(f'<text x="{cx + 5:.1f}" y="{cy - rp + 4:.1f}" font-size="10" fill="#94A3B8">+{_esc(lbl)}</text>')
            out.append(f'<text x="{cx + 5:.1f}" y="{cy - rn + 4:.1f}" font-size="10" fill="#94A3B8">-{_esc(lbl)}</text>')
        else:
            r = r_inner + (R - r_inner) * k / 5.0
            out.append(f'<text x="{cx + 5:.1f}" y="{cy - r + 4:.1f}" font-size="10" fill="#94A3B8">{_esc(lbl)}</text>')

    # 顶点闭合折线 + 半透明填充（渲染范围）
    env = []
    for i, it in enumerate(items):
        val = it.get("value")
        has = bool(it.get("has_data")) and val is not None
        if not has:
            continue
        theta = -math.pi / 2.0 + i * 2 * math.pi / n
        ct, st = math.cos(theta), math.sin(theta)
        v = max(-vmax, min(vmax, float(val)))
        if bidir:
            r_tip = (r_zero + v / vmax * (R - r_zero)) if v >= 0 else (r_zero + v / vmax * (r_zero - r_inner))
        else:
            r_tip = r_inner + abs(v) / vmax * (R - r_inner)
        env.append((cx + ct * r_tip, cy + st * r_tip, float(val)))
    if len(env) >= 3:
        mean_v = sum(p[2] for p in env) / len(env)
        ecol = up_color if mean_v >= 0 else down_color
        pts = " ".join("%.1f,%.1f" % (p[0], p[1]) for p in env)
        out.append('<polygon points="%s" fill="%s" fill-opacity="0.10" stroke="%s" '
                   'stroke-opacity="0.55" stroke-width="1.5" stroke-linejoin="round"/>' % (pts, ecol, ecol))

    placed: list[tuple] = []

    def _free(x0, y0, x1, y1):
        for a0, b0, a1, b1 in placed:
            if not (x1 < a0 or x0 > a1 or y1 < b0 or y0 > b1):
                return False
        return True

    for i, it in enumerate(items):
        theta = -math.pi / 2.0 + i * 2 * math.pi / n
        ct, st = math.cos(theta), math.sin(theta)
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx + ct * R:.1f}" y2="{cy + st * R:.1f}" '
                   f'stroke="{axis_color}" stroke-width="0.5" opacity="0.55"/>')
        val = it.get("value")
        has = bool(it.get("has_data")) and val is not None
        status = it.get("status") or ""
        if has:
            v = max(-vmax, min(vmax, float(val)))
            if bidir:
                r_start = r_zero
                r_tip = (r_zero + v / vmax * (R - r_zero)) if v >= 0 else (r_zero + v / vmax * (r_zero - r_inner))
            else:
                r_start = 0.0
                r_tip = r_inner + abs(v) / vmax * (R - r_inner)
            x0, y0 = cx + ct * r_start, cy + st * r_start
            x1, y1 = cx + ct * r_tip, cy + st * r_tip
            color = up_color if v > near_zero else (down_color if v < -near_zero else zero_color)
            if status == "异常波动":
                color = "#F59E0B"
            tip = "%s：%s（%s）" % (it.get("name"), _fmt_val(val, unit), it.get("trend_label") or status)
            out.append(
                f'<g><title>{_esc(tip)}</title>'
                f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{color}" '
                f'stroke-width="2.6" stroke-linecap="round"/>'
                f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="4.8" fill="{color}" stroke="#fff" stroke-width="1"/></g>')
        else:
            rm = (r_zero + 20) if bidir else r_inner
            xm, ym = cx + ct * rm, cy + st * rm
            out.append(f'<g><title>{_esc(it.get("name"))}：数据不足/暂无核心产品</title>'
                       f'<circle cx="{xm:.1f}" cy="{ym:.1f}" r="3" fill="#CBD5E1"/></g>')

        # label
        name = str(it.get("name") or "")
        val_txt = _fmt_val(val, unit) if has else "数据不足"
        anchor = "start" if ct > 0.22 else ("end" if ct < -0.22 else "middle")
        base_r = R + 16
        bx, by = cx + ct * base_r, cy + st * base_r
        lines = [(name, 11, "#0f172a", "700"), (val_txt, 10, (up_color if (has and (val or 0) > 0) else (down_color if (has and (val or 0) < 0) else "#64748b")), "500")]
        if status and status not in ("震荡",):
            lines.append((status, 9, "#94A3B8", "400"))
        approx_w = max(len(name) * 13, len(val_txt) * 8, 34) + 4
        placed_ok = False
        for dy in (0, -26, 26, -52, 52, -78, 78):
            for variant in (lines, lines[:2], lines[:1], []):
                if not variant:
                    continue
                lh = 13 * len(variant)
                yy = by + dy - (lh / 2 if anchor == "middle" else 0)
                if anchor == "start":
                    x0, x1 = bx, bx + approx_w
                elif anchor == "end":
                    x0, x1 = bx - approx_w, bx
                else:
                    x0, x1 = bx - approx_w / 2, bx + approx_w / 2
                y0, y1 = yy - 9, yy - 9 + lh
                if _free(x0, y0, x1, y1):
                    placed.append((x0, y0, x1, y1))
                    ty = yy
                    for txt, fs, col, fw in variant:
                        out.append(f'<text x="{bx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" font-size="{fs}" '
                                   f'fill="{col}" font-weight="{fw}">{_esc(txt)}</text>')
                        ty += 13
                    placed_ok = True
                    break
            if placed_ok:
                break
    out.append("</svg>")
    return "".join(out)


# ---------------- ECharts 片段 ----------------

def _chart_block(chart_id: str, option: dict, height: int = 420) -> str:
    opt = json.dumps(option, ensure_ascii=False).replace("</", "<\\/")
    return (f'<div id="{chart_id}" class="chart" style="height:{height}px"></div>'
            f'<script>(function(){{var el=document.getElementById("{chart_id}");'
            f'if(!el||!window.echarts)return;var c=echarts.init(el);c.setOption({opt});}})();</script>')


# ---------------- 各界面渲染 ----------------

def _render_radar(cfg: dict, settings: dict, mode: str) -> str:
    params = json.loads(cfg.get("params_json") or "{}")
    period = params.get("period") or "1W"
    metric = params.get("metric") or "return_rate"
    level = params.get("level") or "theme"
    theme_id = params.get("theme_id") or params.get("theme") or None
    sign_mode = params.get("sign_mode") or settings.get("sign_mode") or "center_out"
    market = params.get("market") or "cn"
    data = market_service.get_radar(period, metric, level, theme_id, market)
    items = data["items"]
    mmeta = data["metric_meta"]
    unit = mmeta.get("unit", "")
    up, down = _colors(settings)
    scale_mode = params.get("scale_mode") or settings.get("scale_mode") or "auto"
    svg = _radar_svg(items, mmeta, sign_mode, up, down, scale_mode)
    legend = (f'<div class="legend"><span><i class="dot" style="background:{up}"></i>上涨 / 正</span>'
              f'<span><i class="dot" style="background:{down}"></i>下跌 / 负</span>'
              f'<span><i class="dot" style="background:#9CA3AF"></i>接近零波动</span>'
              f'<span><i class="dot" style="background:#F59E0B"></i>异常波动</span>'
              f'<span class="muted">周期：{_esc(period)} · 指标：{_esc(mmeta.get("label"))} · 层级：{_esc(level)}'
              f' · 正负模式：{_esc("双向极坐标" if sign_mode == "bidirectional" else "圆心向外")}'
              f' · 市场：{_esc(market)}</span></div>')
    rows = []
    rank = sorted(items, key=lambda x: (x.get("value") is None, -(x.get("value") or 0)))
    for i, it in enumerate(rank, 1):
        v = it.get("value")
        val_txt = _fmt_val(v, unit) if v is not None else "—"
        cls = _sign_class(v, up)
        ts = it.get("trend_score")
        rows.append(
            f'<tr><td>{i}</td><td>{_esc(it.get("name"))}</td>'
            f'<td class="{cls}" style="font-weight:700">{_esc(val_txt)}</td>'
            f'<td>{_esc(it.get("status") or "—")}</td>'
            f'<td>{("%+.2f" % ts) if ts is not None else "—"}</td>'
            f'<td>{("%.0f%%" % ((it.get("coverage") or 0) * 100))}</td>'
            f'<td class="muted">{_esc(it.get("status_reason") or "")}</td></tr>')
    table = ('<div class="card"><h2>明细（共 %d 项）</h2><table><thead><tr>'
             '<th>#</th><th>名称</th><th>%s</th><th>状态</th><th>趋势评分</th><th>覆盖率</th><th>状态说明</th>'
             '</tr></thead><tbody>%s</tbody></table></div>' % (len(items), _esc(mmeta.get("label")), "".join(rows)))
    body = (f'<div class="card">{legend}<div style="text-align:center">{svg}</div></div>' + table)
    title = f"全球市场波动雷达 · {cfg.get('name') or 'radar_overview'}"
    sub = f"360° 圆形波动雷达（{level} 层级） · 周期 {period} · 指标 {mmeta.get('label')}"
    return _page(title, sub, body, settings, mode=mode)


def _render_themes_admin(cfg: dict, settings: dict, mode: str) -> str:
    tree = market_service.get_themes_tree()
    prods = market_service.get_products_admin()
    by_theme: dict[str, list] = {}
    for p in prods:
        by_theme.setdefault(p["theme_id"], []).append(p)
    parts = ['<div class="card"><h2>一级主题体系（共 %d 个一级主题）</h2>' % len(tree),
             '<table><thead><tr><th>编号</th><th>一级主题</th><th>二级分类</th><th>默认核心产品（权重）</th><th>扩展观察</th></tr></thead><tbody>']
    for t in tree:
        tid = t["theme_id"]
        subs = "、".join(s["theme_name"] for s in t["sub_themes"]) or "—"
        tprods = by_theme.get(tid, [])
        cores = [p for p in tprods if p.get("product_tier") == "core_default"]
        exts = [p for p in tprods if p.get("product_tier") == "extended"]
        core_txt = "<br/>".join(
            f"{_esc(p['product_name'])}<span class='muted'>（{p.get('weight') or 0:.2f}%，"
            f"{_esc(p.get('sub_theme_name') or '')}）</span>" for p in cores) or "—"
        ext_txt = "<br/>".join(f"{_esc(p['product_name'])}（{_esc(p.get('sub_theme_name') or '')}）" for p in exts) or "—"
        parts.append(f"<tr><td><b>{_esc(tid)}</b></td><td><b>{_esc(t['theme_name'])}</b><div class='muted'>{_esc(t.get('description') or '')}</div></td>"
                     f"<td>{_esc(subs)}</td><td>{core_txt}</td><td>{ext_txt}</td></tr>")
    parts.append("</tbody></table></div>")
    return _page("一级主题管理 · 主题与产品清单", "PRD 三级分类结构：一级主题 → 二级分类 → 核心观察产品",
                 "".join(parts), settings, mode=mode)


def _render_theme_detail(cfg: dict, settings: dict, mode: str) -> str:
    params = json.loads(cfg.get("params_json") or "{}")
    theme_id = params.get("theme_id") or "T03"
    period = params.get("period") or "1W"
    data = market_service.get_theme_detail(theme_id, period)
    if not data:
        raise ValueError(f"主题不存在: {theme_id}")
    up, down = _colors(settings)
    stat_html = (
        '<div class="flex">'
        f'<div class="stat"><div class="k">主题状态</div><div class="v">{_esc(data["status"])}</div><div class="muted">{_esc(data["status_reason"])}</div></div>'
        f'<div class="stat"><div class="k">涨跌幅（{_esc(period)}）</div><div class="v {_sign_class(data["value"], up)}">{_esc(_fmt_val(data["value"], "%"))}</div></div>'
        f'<div class="stat"><div class="k">趋势评分</div><div class="v">{("%+.2f" % data["trend_score"]) if data["trend_score"] is not None else "—"}</div><div class="muted">{_esc(data["trend_label"] or "")}</div></div>'
        f'<div class="stat"><div class="k">覆盖率 / 产品数</div><div class="v">{data["coverage"] * 100:.0f}%</div><div class="muted">{data["product_count"]} 个默认核心产品</div></div>'
        f'<div class="stat"><div class="k">波动率（20日年化）</div><div class="v">{("%.2f%%" % data["volatility"]) if data["volatility"] is not None else "—"}</div></div>'
        '</div>')
    prows = []
    for p in data["ranking"]:
        prows.append(
            f'<tr><td>{_esc(p["product_name"])} <span class="muted">{_esc(p["ticker"])}</span>'
            f'{" <span class=\"badge proxy\">代理</span>" if p["is_proxy"] else ""}</td>'
            f'<td>{_esc(p["sub_theme_name"])}</td><td>{p["weight"]:.2f}%</td>'
            f'<td class="{_sign_class(p["value"], up)}" style="font-weight:700">{_esc(_fmt_val(p["value"], "%"))}</td>'
            f'<td class="{_sign_class(p["returns"].get("1M"), up)}">{_esc(_fmt_val(p["returns"].get("1M"), "%"))}</td>'
            f'<td class="{_sign_class(p["returns"].get("3M"), up)}">{_esc(_fmt_val(p["returns"].get("3M"), "%"))}</td>'
            f'<td class="{_sign_class(p["returns"].get("1Y"), up)}">{_esc(_fmt_val(p["returns"].get("1Y"), "%"))}</td>'
            f'<td>{_esc(p["trend_label"] or "数据不足")}</td></tr>')
    ptable = ('<div class="card"><h2>核心产品表现排名</h2><table><thead><tr><th>产品</th><th>二级分类</th><th>权重</th>'
              f'<th>{_esc(period)}</th><th>1M</th><th>3M</th><th>1Y</th><th>趋势</th></tr></thead><tbody>'
              + "".join(prows) + "</tbody></table></div>")
    # theme index line chart
    idx = data.get("theme_index") or []
    chart = ""
    if idx:
        option = {
            "tooltip": {"trigger": "axis"},
            "grid": {"left": 52, "right": 20, "top": 24, "bottom": 32},
            "xAxis": {"type": "category", "data": [x["date"] for x in idx], "axisLabel": {"fontSize": 10}},
            "yAxis": {"type": "value", "scale": True, "axisLabel": {"fontSize": 10}},
            "series": [{"type": "line", "data": [x["value"] for x in idx], "smooth": True,
                        "showSymbol": False, "lineStyle": {"color": up, "width": 2},
                        "areaStyle": {"color": up, "opacity": 0.08}}],
        }
        chart = '<div class="card"><h2>主题综合走势（加权归一化，起点=100）</h2>' + _chart_block("themeChart", option, 300) + '</div>'
    extra = []
    if data.get("anomalies"):
        extra.append('<div class="card"><h2>异常信号</h2><ul>' + "".join(
            f"<li>{_esc(a['product_name'])}：{_esc(a['reason'])}（{_esc(a.get('trend_label') or '')}）</li>"
            for a in data["anomalies"]) + "</ul></div>")
    if data.get("related_themes"):
        extra.append('<div class="card"><h2>相关主题</h2><ul>' + "".join(
            f"<li>{_esc(r['theme_name'])}：{_esc(r['label'])}（{_esc(r['relation_type'])}，强度 {r['relation_strength']}）</li>"
            for r in data["related_themes"]) + "</ul></div>")
    if data.get("dispersion") is not None:
        extra.append(f'<div class="card"><h2>产品间表现差异</h2><p class="muted">默认核心产品 {period} 涨跌幅极差：{data["dispersion"]:.2f} 个百分点；1M 主题加权 {_fmt_val(data.get("ret_1m"), "%")}，3M {_fmt_val(data.get("ret_3m"), "%")}。</p></div>')
    body = '<div class="card"><h2>主题概览 · ' + _esc(data["theme_name"]) + '（' + _esc(theme_id) + '）</h2>' + stat_html + \
           f'<p class="muted" style="margin-top:10px">{_esc(data.get("description") or "")}</p></div>' + \
           chart + ptable + "".join(extra)
    uses_echarts = bool(idx)
    script = ""  # charts blocks embed their own inline <script>; echarts runtime included separately
    # note: _chart_block scripts are inside body and run after echarts runtime loaded at end -> need runtime before scripts.
    # We instead place runtime inside body top when uses_echarts; handled in _page with uses_echarts True injecting at bottom.
    # To ensure ordering, charts scripts use DOMContentLoaded-independent IIFE that checks window.echarts; runtime is included AFTER body.
    # Therefore make _render_* pass script separately is complex; simplest: _page injects echarts runtime BEFORE body when uses_echarts.
    return _page_with_charts(f"主题详情 · {data['theme_name']}", f"{theme_id} · 周期 {period}", body, settings, mode, uses_echarts)


def _page_with_charts(title: str, subtitle: str, body: str, settings: dict, mode: str, uses_echarts: bool) -> str:
    """先把 ECharts 运行时放到 body 前，再渲染页面（否则内联图表脚本执行时 echarts 未定义）。"""
    page = _page(title, subtitle, body, settings, mode=mode, uses_echarts=False)
    if uses_echarts:
        # 将 echarts 运行时脚本插入到 body 开头
        rt = "<script>" + _echarts_js() + "</script>"
        page = page.replace("<body>", "<body>" + rt, 1)
    return page


def _render_product_detail(cfg: dict, settings: dict, mode: str) -> str:
    params = json.loads(cfg.get("params_json") or "{}")
    pid = params.get("product_id") or "gc_comex"
    period = params.get("period") or "1W"
    data = market_service.get_product_detail(pid, period)
    if not data:
        raise ValueError(f"产品不存在: {pid}")
    hist = market_service.get_product_history(pid, 260)
    bars = hist["bars"]
    series = hist["series"]
    up, down = _colors(settings)
    lb = data.get("latest") or {}
    stat = (
        '<div class="flex">'
        f'<div class="stat"><div class="k">最新价（{_esc(lb.get("date") or "—")}）</div><div class="v">{lb.get("close") if lb.get("close") is not None else "—"}</div>'
        f'<div class="muted {_sign_class(lb.get("pct_chg"), up)}">当日 {_esc(_fmt_val(lb.get("pct_chg"), "%"))}</div></div>'
        f'<div class="stat"><div class="k">涨跌幅（{_esc(period)}）</div><div class="v {_sign_class(data.get("return_rate"), up)}">{_esc(_fmt_val(data.get("return_rate"), "%"))}</div></div>'
        f'<div class="stat"><div class="k">趋势状态</div><div class="v">{_esc(data.get("trend_label") or "数据不足")}</div><div class="muted">趋势评分 {("%+.2f" % data["trend_score"]) if data.get("trend_score") is not None else "—"}</div></div>'
        f'<div class="stat"><div class="k">20日年化波动率</div><div class="v">{("%.2f%%" % data["volatility"]) if data.get("volatility") is not None else "—"}</div></div>'
        f'<div class="stat"><div class="k">Z-score（{_esc(period)}）</div><div class="v">{("%+.2f" % data["z_score"]) if data.get("z_score") is not None else "—"}</div></div>'
        '</div>')
    returns_rows = "".join(
        f"<td class='{_sign_class(data['returns'].get(k), up)}'>{_esc(_fmt_val(data['returns'].get(k), '%'))}</td>"
        for k in config.PERIOD_KEYS)
    tech = data.get("technical") or {}
    macd = tech.get("macd") or {}
    info_rows = [
        ("产品名称", data["product_name"]), ("交易代码", data.get("ticker") or "—"),
        ("交易所", data.get("exchange") or "—"), ("类型", f"{data.get('market_type') or '—'} / {data.get('asset_type') or '—'}"),
        ("币种/单位", f"{data.get('currency') or '—'} · {data.get('quote_unit') or '—'}"),
        ("所属主题", f"{data.get('theme_name') or ''}（{data.get('theme_id') or ''}） / {data.get('sub_theme_name') or ''}"),
        ("产品角色", f"{data.get('product_role')}" + ("（代理观察，不代表行业整体）" if data.get("is_proxy") else "")),
        ("权重", (f"{data['weight']:.2f}%" if data.get("weight") is not None else "—（扩展观察，不参与默认权重）")),
        ("成交量 / 持仓量", f"{lb.get('volume') if lb.get('volume') is not None else '—'} / {lb.get('open_interest') if lb.get('open_interest') is not None else '—'}"),
        ("成交量变化", _fmt_val(data.get("volume_change"), "%")),
        ("持仓量变化", _fmt_val(data.get("open_interest_change"), "%") if data.get("open_interest_change") is not None else "数据不可用/不适用"),
        ("技术指标", f"MA5 {tech.get('ma5')} · MA20 {tech.get('ma20')} · MA60 {tech.get('ma60')} · RSI14 {tech.get('rsi14')} · MACD {macd.get('dif')}/{macd.get('dea')}/{macd.get('hist')}"),
        ("数据源", "、".join(f"{s['source_id']}:{s['source_symbol']}" for s in data.get("sources") or []) or "—"),
        ("数据状态", "模拟数据（simulated）" if data.get("data_status") == "simulated" else ("数据缺失" if data.get("data_status") == "missing" else "真实公开延迟源（delayed）")),
        ("备注", data.get("notes") or "—"),
    ]
    info_html = "".join(f"<tr><th style='width:160px'>{_esc(k)}</th><td>{_esc(v)}</td></tr>" for k, v in info_rows)
    # K 线 + 成交 + MACD 三图联动
    chart_html = ""
    if bars:
        dates = [b["date"] for b in bars]
        kdata = [[b.get("open"), b.get("close"), b.get("low"), b.get("high")] for b in bars]
        vol_data = []
        for i, b in enumerate(bars):
            o, c = b.get("open") or 0, b.get("close") or 0
            col = up if c >= o else down
            vol_data.append({"value": [i, b.get("volume") or 0], "itemStyle": {"color": col}})
        macd_hist = series.get("hist") or []
        macd_bars = []
        for i, v in enumerate(macd_hist):
            macd_bars.append({"value": [i, v], "itemStyle": {"color": (up if (v or 0) >= 0 else down)}})
        option = {
            "animation": False,
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
            "axisPointer": {"link": [{"xAxisIndex": "all"}]},
            "grid": [
                {"left": 60, "right": 20, "top": 16, "height": 250},
                {"left": 60, "right": 20, "top": 282, "height": 70},
                {"left": 60, "right": 20, "top": 372, "height": 64},
            ],
            "xAxis": [
                {"type": "category", "data": dates, "gridIndex": 0, "axisLabel": {"show": False}},
                {"type": "category", "data": dates, "gridIndex": 1, "axisLabel": {"show": False}},
                {"type": "category", "data": dates, "gridIndex": 2, "axisLabel": {"fontSize": 10, "interval": max(0, len(dates) // 10)}},
            ],
            "yAxis": [
                {"scale": True, "gridIndex": 0, "axisLabel": {"fontSize": 10}},
                {"gridIndex": 1, "axisLabel": {"fontSize": 9}},
                {"gridIndex": 2, "axisLabel": {"fontSize": 9}},
            ],
            "series": [
                {"name": "K线", "type": "candlestick", "data": kdata, "xAxisIndex": 0, "yAxisIndex": 0,
                 "itemStyle": {"color": up, "color0": down, "borderColor": up, "borderColor0": down}},
                {"name": "MA5", "type": "line", "data": series.get("ma5"), "showSymbol": False, "lineStyle": {"width": 1, "color": "#F59E0B"}},
                {"name": "MA20", "type": "line", "data": series.get("ma20"), "showSymbol": False, "lineStyle": {"width": 1, "color": "#3B82F6"}},
                {"name": "MA60", "type": "line", "data": series.get("ma60"), "showSymbol": False, "lineStyle": {"width": 1, "color": "#8B5CF6"}},
                {"name": "成交量", "type": "bar", "data": vol_data, "xAxisIndex": 1, "yAxisIndex": 1},
                {"name": "MACD", "type": "bar", "data": macd_bars, "xAxisIndex": 2, "yAxisIndex": 2},
                {"name": "DIF", "type": "line", "data": series.get("dif"), "showSymbol": False, "xAxisIndex": 2, "yAxisIndex": 2, "lineStyle": {"width": 1, "color": "#F59E0B"}},
                {"name": "DEA", "type": "line", "data": series.get("dea"), "showSymbol": False, "xAxisIndex": 2, "yAxisIndex": 2, "lineStyle": {"width": 1, "color": "#3B82F6"}},
            ],
        }
        chart_html = '<div class="card"><h2>K 线 / 成交量 / MACD（近 %d 个交易日）</h2>%s</div>' % (
            len(bars), _chart_block("klineChart", option, 470))
    rel_rows = "".join(
        f"<tr><td>{_esc(r['product_name'])} <span class='muted'>{_esc(r.get('ticker') or '')}</span></td><td>{_esc(r.get('product_role') or '')}</td><td>{_esc(r.get('trend_label') or '—')}</td></tr>"
        for r in data.get("related_products") or [])
    rel_html = ('<div class="card"><h2>相关产品（同主题/同分类）</h2><table><thead><tr><th>产品</th><th>角色</th><th>趋势</th></tr></thead><tbody>'
                + (rel_rows or '<tr><td colspan="3" class="muted">无</td></tr>') + "</tbody></table></div>") if rel_rows else ""
    chain = data.get("industry_chain") or []
    chain_html = ""
    if chain:
        chain_html = '<div class="card"><h2>产业链 / 关联主题</h2><ul>' + "".join(
            f"<li>{_esc(c['theme_name'])}：{_esc(c.get('label') or '')}（{_esc(c.get('relation_type'))}）</li>"
            for c in chain) + "</ul></div>"
    links = data.get("cross_theme_links") or []
    links_html = ""
    if links:
        links_html = '<div class="card"><h2>跨主题关联</h2><ul>' + "".join(
            f"<li>{_esc(l.get('theme_name') or '')} / {_esc(l.get('sub_name') or '')}（共享产品）</li>" for l in links) + "</ul></div>"
    body = (
        f'<div class="card"><h2>{_esc(data["product_name"])} <span class="muted">{_esc(data.get("ticker") or "")}</span>'
        f'{" <span class=\"badge proxy\">代理观察</span>" if data.get("is_proxy") else ""}'
        f'{" <span class=\"badge\">" + _esc(data.get("product_role")) + "</span>" if data.get("product_role") else ""}</h2>'
        + stat + f'<div class="muted" style="margin-top:8px">{_esc(data.get("notes") or "")}</div></div>'
        + chart_html
        + f'<div class="card"><h2>区间涨跌幅</h2><table><thead><tr><th>1D</th><th>1W</th><th>1M</th><th>3M</th><th>6M</th><th>1Y</th></tr></thead><tbody><tr>{returns_rows}</tr></tbody></table></div>'
        + f'<div class="card"><h2>产品信息与指标</h2><table><tbody>{info_html}</tbody></table></div>'
        + rel_html + links_html + chain_html
    )
    return _page_with_charts(f"产品详情 · {data['product_name']}", f"{data.get('ticker') or ''} · {data.get('exchange') or ''} · 周期 {period}",
                             body, settings, mode, uses_echarts=bool(bars))


def _render_history_trend(cfg: dict, settings: dict, mode: str) -> str:
    params = json.loads(cfg.get("params_json") or "{}")
    ids_raw = str(params.get("ids") or params.get("product_ids") or "gc_comex,btc")
    ids = [x.strip() for x in ids_raw.split(",") if x.strip()]
    period = params.get("period") or "1Y"
    data = market_service.get_history_trend(ids, period)
    up, down = _colors(settings)
    palette = [up, "#3B82F6", "#F59E0B", "#8B5CF6", "#0EA5E9", "#EC4899", "#14B8A6", "#64748B"]
    series = []
    for i, it in enumerate(data["items"]):
        series.append({
            "name": it["name"], "type": "line", "showSymbol": False, "smooth": True,
            "lineStyle": {"width": 2, "color": palette[i % len(palette)]},
            "itemStyle": {"color": palette[i % len(palette)]},
            "data": [[d, v] for d, v in it["series"]],
        })
    chart_html = ""
    if series:
        option = {
            "animation": False,
            "tooltip": {"trigger": "axis"},
            "legend": {"top": 0, "textStyle": {"fontSize": 11}},
            "grid": {"left": 56, "right": 24, "top": 36, "bottom": 40},
            "xAxis": {"type": "time", "axisLabel": {"fontSize": 10}},
            "yAxis": {"type": "value", "scale": True, "axisLabel": {"fontSize": 10},
                      "name": "归一化（起点=100）", "nameTextStyle": {"fontSize": 10}},
            "series": series,
        }
        chart_html = '<div class="card"><h2>多产品归一化走势对比（起点=100）</h2>' + _chart_block("histChart", option, 420) + '</div>'
    rows = "".join(
        f"<tr><td>{_esc(it['name'])} <span class='muted'>{_esc(it.get('ticker') or '')}</span></td>"
        f"<td>{_esc(it.get('exchange') or '')}</td>"
        f"<td class='{_sign_class(it.get('period_return'), up)}' style='font-weight:700'>{_esc(_fmt_val(it.get('period_return'), '%'))}</td>"
        f"<td class='muted'>{len(it['series'])} 个交易日</td></tr>" for it in data["items"])
    table = ('<div class="card"><h2>区间表现</h2><table><thead><tr><th>产品</th><th>交易所</th>'
             f'<th>{_esc(period)} 涨跌幅</th><th>样本</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class=muted>无数据</td></tr>"}</tbody></table></div>')
    body = chart_html + table
    return _page_with_charts(f"历史趋势 · {period}", f"多产品归一化价格趋势对比（{', '.join(ids)}）",
                             body, settings, mode, uses_echarts=bool(series))


def render_html(cfg: dict) -> str:
    settings = db.all_settings()
    mode = "simulated" if db.simulated_mode() else "real"
    cid = cfg["config_id"]
    try:
        if cid == "radar_overview":
            return _render_radar(cfg, settings, mode)
        if cid == "themes_admin":
            return _render_themes_admin(cfg, settings, mode)
        if cid == "theme_detail":
            return _render_theme_detail(cfg, settings, mode)
        if cid == "product_detail":
            return _render_product_detail(cfg, settings, mode)
        if cid == "history_trend":
            return _render_history_trend(cfg, settings, mode)
        # 自定义界面：输出当前系统与配置摘要
        st = market_service.get_data_status()
        body = ('<div class="card"><h2>自定义界面快照</h2>'
                f'<p class="muted">配置 ID：{_esc(cid)}；路由：{_esc(cfg.get("route"))}；当前仅内置 5 类界面导出模板'
                '（radar_overview / themes_admin / theme_detail / product_detail / history_trend），自定义配置可复用上述模板或扩展模板。</p>'
                f'<p class="muted">数据模式：{"模拟数据" if mode == "simulated" else "真实数据"}；产品数：{st.get("products_total")}；'
                f'有数据：{st.get("products_with_data")}；最近计算：{_esc(st.get("last_calc_time") or "—")}</p></div>')
        return _page(cfg.get("name") or cid, "自定义界面快照", body, settings, mode=mode)
    except Exception as e:  # noqa: BLE001
        return _error_page(cfg.get("name") or cid, str(e), settings, mode)

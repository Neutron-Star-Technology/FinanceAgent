# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import market_service
from .common import ok

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("/radar")
def radar(period: str = "1W", metric: str = "return_rate", level: str = "theme",
          theme: str | None = None, market: str = "cn", timezone: str | None = None,
          as_of: str | None = None):
    try:
        data = market_service.get_radar(period, metric, level, theme, market, as_of=as_of or None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data, metadata={"period": period, "metric": metric, "level": level,
                              "market": market, "as_of": data.get("as_of")})


@router.get("/radar/timeline")
def radar_timeline(granularity: str = "day", count: int = 5):
    try:
        data = market_service.get_radar_timeline(granularity, count)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data, metadata={"granularity": granularity, "count": data.get("count")})


@router.get("/period-changes")
def period_changes(level: str = "theme", id: str | None = None, period: str = "1W",
                   metric: str = "return_rate", granularity: str = "day", count: int = 5,
                   market: str = "cn"):
    try:
        data = market_service.get_period_changes(level, id, period, metric, granularity, count, market)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data, metadata={"level": level, "period": period, "metric": metric,
                              "granularity": granularity})


@router.get("/heatmap")
def heatmap():
    return ok({"status": "unavailable", "message": "行业热力图将在 P1 版本提供", "items": []},
              metadata={"planned": "P1"})


@router.get("/relations")
def relations():
    return ok(market_service.get_relations())


@router.get("/flows")
def flows():
    return ok({"status": "unavailable",
               "message": "资金流数据不可用：当前无可靠公开资金流数据源，不根据涨跌幅编造资金流向",
               "items": []}, metadata={"planned": "P2"})


@router.get("/trends")
def trends(period: str = "1W"):
    if period not in ("1D", "1W", "1M", "3M", "6M", "1Y"):
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(market_service.get_trends(period), metadata={"period": period})


@router.get("/history-trend")
def history_trend(ids: str = "", period: str = "1Y"):
    id_list = [x.strip() for x in ids.split(",") if x.strip()]
    return ok(market_service.get_history_trend(id_list, period), metadata={"period": period})

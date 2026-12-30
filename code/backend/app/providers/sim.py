# -*- coding: utf-8 -*-
"""模拟行情生成器：确定性几何布朗运动，按 product_id 播种，不伪装真实行情（data_status=simulated）。"""
from __future__ import annotations

import hashlib
import math
import random
from datetime import date, timedelta

from .base import BarsResult

_VOL = {"commodity": 0.012, "equity": 0.015, "rates": 0.004, "fx": 0.005, "crypto": 0.030}
_DRIFT_RANGE = (-0.0005, 0.0007)
_BASE_PRICE = {"commodity": 100.0, "equity": 100.0, "rates": 2.5, "fx": 1.1, "crypto": 100.0}

_CACHE: dict = {}


def _business_days(n: int, end: date) -> list[str]:
    out = []
    d = end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    out.reverse()
    return out


def sim_bars(product_id: str, asset_type: str | None, limit: int = 420,
             end: date | None = None) -> BarsResult:
    end = end or date.today()
    key = (product_id, asset_type, limit, end.isoformat())
    if key in _CACHE:
        return _CACHE[key]
    seed = int(hashlib.md5(f"{product_id}:{end.isoformat()}".encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed)
    at = asset_type or "equity"
    vol = _VOL.get(at, 0.015)
    drift = rng.uniform(*_DRIFT_RANGE)
    price = _BASE_PRICE.get(at, 100.0) * rng.uniform(0.7, 1.4)
    days = _business_days(limit, end)
    oi = rng.uniform(2e5, 2e6) if at == "commodity" else None
    bars = []
    for d in days:
        ret = drift + vol * rng.gauss(0, 1)
        close = max(price * math.exp(ret), 1e-4)
        open_ = price * math.exp(vol * 0.3 * rng.gauss(0, 1))
        hi = max(open_, close) * (1 + abs(vol * 0.4 * rng.gauss(0, 1)))
        lo = min(open_, close) * (1 - abs(vol * 0.4 * rng.gauss(0, 1)))
        volume = round(rng.uniform(5e4, 5e5) * (1 + abs(ret) * 20))
        if oi is not None:
            oi = max(1e4, oi * (1 + rng.uniform(-0.01, 0.012)))
        bars.append({"date": d, "open": round(open_, 4), "high": round(hi, 4),
                     "low": round(lo, 4), "close": round(close, 4),
                     "volume": float(volume),
                     "open_interest": round(oi, 0) if oi is not None else None})
        price = close
    res = BarsResult(bars=bars, source_id="sim", code=product_id, data_status="simulated")
    _CACHE[key] = res
    return res

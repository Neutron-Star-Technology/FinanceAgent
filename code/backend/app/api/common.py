# -*- coding: utf-8 -*-
"""统一响应封套：{data, timestamp, source, status, metadata}。"""
from __future__ import annotations

from .. import db
from ..utils import now_iso

DEFAULT_SOURCE = "sina+eastmoney_dc+eastmoney"


def ok(data, *, source: str = DEFAULT_SOURCE, metadata: dict | None = None, status: str = "ok"):
    meta = {"mode": "simulated" if db.simulated_mode() else "real"}
    if metadata:
        meta.update(metadata)
    return {
        "data": data,
        "timestamp": now_iso(),
        "source": source,
        "status": status,
        "metadata": meta,
    }


def err(message: str):
    return {"detail": message}

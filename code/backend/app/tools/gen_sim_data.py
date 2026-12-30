# -*- coding: utf-8 -*-
"""生成模拟行情数据集（交付物）：python -m app.tools.gen_sim_data [--days 400]
输出到 code/runtime/simulated/market_data_sim.json（data_status=simulated）。"""
from __future__ import annotations

import json
import sys

from .. import config, db
from ..providers.sim import sim_bars


def main(argv: list[str]) -> int:
    days = 400
    if "--days" in argv:
        try:
            days = int(argv[argv.index("--days") + 1])
        except Exception:  # noqa: BLE001
            pass
    db.seed_if_empty()
    products = db.query("SELECT product_id, product_name, asset_type FROM product WHERE active=1 ORDER BY theme_id, product_id")
    out = {"generated_note": "模拟行情数据（几何布朗运动，确定性种子），不代表真实市场",
           "days": days, "data_status": "simulated", "data": {}}
    for p in products:
        bars = sim_bars(p["product_id"], p.get("asset_type"), days).bars
        out["data"][p["product_id"]] = {
            "product_name": p["product_name"], "asset_type": p.get("asset_type"),
            "bars": bars,
        }
    out_dir = config.RUNTIME_DIR / "simulated"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "market_data_sim.json"
    path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"已生成 {len(products)} 个产品 × {days} 天模拟行情 -> {path} ({path.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

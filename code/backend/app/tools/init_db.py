# -*- coding: utf-8 -*-
"""初始化数据库并导入种子配置：python -m app.tools.init_db [--force]"""
from __future__ import annotations

import sys

from .. import db


def main(argv: list[str]) -> int:
    force = "--force" in argv
    imported = db.seed_if_empty(force=force)
    counts = {
        "themes": db.query_one("SELECT COUNT(*) AS n FROM theme")["n"],
        "products": db.query_one("SELECT COUNT(*) AS n FROM product")["n"],
        "weights": db.query_one("SELECT COUNT(*) AS n FROM product_weight")["n"],
        "sources": db.query_one("SELECT COUNT(*) AS n FROM product_source")["n"],
        "screenshot_configs": db.query_one("SELECT COUNT(*) AS n FROM screenshot_config")["n"],
    }
    print(("已导入种子配置" if imported else "数据库已有数据，跳过种子导入（可用 --force 强制重导）"), counts)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

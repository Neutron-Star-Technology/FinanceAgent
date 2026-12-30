# -*- coding: utf-8 -*-
"""手动同步一次行情并计算指标：python -m app.tools.sync_once"""
from __future__ import annotations

import sys
import time

from .. import db
from ..services import sync_service


def main() -> int:
    db.seed_if_empty()
    t0 = time.time()
    sync_service.run_sync("cli")
    st = sync_service.get_state()
    print(f"同步完成 用时 {time.time() - t0:.1f}s：total={st['total']} ok={st['ok']} "
          f"failed={st['failed']} fallback={st['fallback_ok']} error={st['last_error']}")
    return 0 if st["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

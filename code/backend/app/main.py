# -*- coding: utf-8 -*-
"""Global Market Radar 后端入口。运行：python -m app.main（由 gmr.cmd 启动）。"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .api import assets, dashboard, fund_flow, global_v2, insight, macro, market, network, overview, products, review, screenshots, system, themes
from .services import sync_service
from .utils import force_ipv4, now_iso


@asynccontextmanager
async def lifespan(app: FastAPI):
    force_ipv4()
    db.ensure_dirs()
    db.seed_if_empty()
    try:
        from .migrations import run_migrations
        run_migrations()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"数据库迁移失败，请检查 runtime/gmr.db 与 runtime/backups：{e}") from e
    try:
        (config.RUN_DIR / "backend.pid").write_text(str(os.getpid()), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if config.AUTO_SYNC:
        try:
            row = db.query_one("SELECT COUNT(*) AS n FROM market_data")
            empty = (not row) or row["n"] == 0
            stale = True
            last = db.query_one(
                "SELECT finished_at FROM sync_log WHERE source_id LIKE 'sync_all%' ORDER BY id DESC LIMIT 1")
            if last and last.get("finished_at"):
                try:
                    from datetime import datetime, timedelta
                    from .utils import now_cn
                    ft = datetime.strptime(last["finished_at"], "%Y-%m-%d %H:%M:%S")
                    stale = (now_cn().replace(tzinfo=None) - ft) > timedelta(hours=12)
                except Exception:  # noqa: BLE001
                    stale = True
            if empty or stale:
                sync_service.start_sync_async("startup")
        except Exception:  # noqa: BLE001
            pass
    yield
    try:
        p = config.RUN_DIR / "backend.pid"
        if p.exists() and p.read_text(encoding="utf-8").strip() == str(os.getpid()):
            p.unlink()
    except Exception:  # noqa: BLE001
        pass


app = FastAPI(title="Global Market Radar API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173",
                   "http://localhost:4173", "http://127.0.0.1:4173"],
    allow_methods=["*"], allow_headers=["*"],
)


@app.middleware("http")
async def token_guard(request: Request, call_next):
    if config.API_TOKEN and request.url.path.startswith("/api") and request.url.path != "/api/health":
        if request.headers.get("X-GMR-Token") != config.API_TOKEN:
            return JSONResponse({"detail": "未授权：缺少或错误的 X-GMR-Token"}, status_code=401)
    return await call_next(request)


@app.exception_handler(ValueError)
async def _value_error_handler(request: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(Exception)
async def _unhandled_handler(request: Request, exc: Exception):  # noqa: ARG001
    return JSONResponse({"detail": f"服务器内部错误: {exc}"}, status_code=500)


app.include_router(themes.router)
app.include_router(products.router)
app.include_router(market.router)
app.include_router(system.router)
app.include_router(screenshots.router)
app.include_router(assets.router)
app.include_router(macro.router)
app.include_router(network.router)
app.include_router(overview.router)
app.include_router(dashboard.router)
app.include_router(global_v2.router)
app.include_router(review.router)
app.include_router(insight.router)
app.include_router(fund_flow.router)


@app.get("/api/root-info")
def root_info():
    return {"name": "Global Market Radar", "time": now_iso(),
            "docs": "/docs", "frontend_built": config.FRONTEND_DIST.exists()}


# 前端静态资源托管（构建产物存在时）：/assets 静态目录 + 其余路由回退到 index.html（支持 /themes/T03 直接访问）
if config.FRONTEND_DIST.exists():
    _assets = config.FRONTEND_DIST / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        candidate = (config.FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(config.FRONTEND_DIST.resolve())
        except ValueError:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if full_path and candidate.is_file():
            headers = {"Cache-Control": "no-cache, no-store, must-revalidate"} if candidate.name == "index.html" else None
            return FileResponse(str(candidate), headers=headers)
        index = config.FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(str(index), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
        return JSONResponse({"detail": "frontend index.html missing"}, status_code=404)
else:
    @app.get("/")
    async def root_placeholder():
        return JSONResponse({"message": "GMR backend is running, but frontend is not built yet. Run: cd code/frontend && npm run build"})


def run_server() -> None:
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="info"))
    app.state.server = server
    server.run()


if __name__ == "__main__":
    run_server()

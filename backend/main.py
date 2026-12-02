import asyncio
import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.websockets import WebSocketState

from backend.config import Settings
from backend.engine.orchestrator import DAG, RunManager
from backend.models import RunRequest
from backend.scenarios import SCENARIOS, public_scenarios
from backend.storage import Store

TERMINAL = {"passed", "failed", "error", "cancelled", "interrupted"}


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    store = Store(settings.database)
    manager = RunManager(store, settings)

    @asynccontextmanager
    async def lifespan(app):
        store.recover()
        yield
        await manager.shutdown()

    app = FastAPI(title="SentinelFlow", version="1.0.0", lifespan=lifespan)
    app.state.store, app.state.manager = store, manager
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def guard_request(request: Request, call_next):
        if request.method == "POST":
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 100000:
                    return JSONResponse(
                        {"detail": "Request exceeds 100 KB limit"}, status_code=413
                    )
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def authorize(authorization: str = Header(default="")):
        if settings.api_token and not hmac.compare_digest(
            authorization, "Bearer " + settings.api_token
        ):
            raise HTTPException(401, "Valid API bearer token required")

    def get_run(run_id):
        run = store.get(run_id)
        if not run:
            raise HTTPException(404, "Run not found")
        return run

    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "version": "1.0.0",
            "engine": "live-subprocess",
            "auth_required": bool(settings.api_token),
            "active_runs": len(manager.tasks),
        }

    @app.get("/api/scenarios", dependencies=[Depends(authorize)])
    async def scenarios():
        return public_scenarios()

    @app.get("/api/dag", dependencies=[Depends(authorize)])
    async def dag():
        return DAG

    @app.get("/api/config", dependencies=[Depends(authorize)])
    async def public_config():
        return {
            "llm_base_url": settings.llm_base_url,
            "llm_model": settings.llm_model,
            "has_server_key": bool(settings.llm_api_key),
        }

    @app.post("/api/runs", status_code=202, dependencies=[Depends(authorize)])
    async def start_run(body: RunRequest):
        if body.scenario_id:
            scenario = SCENARIOS.get(body.scenario_id)
            if not scenario:
                raise HTTPException(404, "Unknown incident scenario")
            body = body.model_copy(
                update={
                    "title": scenario.title,
                    "code": scenario.code,
                    "tests": scenario.tests,
                    "logs": scenario.logs,
                    "language": scenario.language,
                }
            )
        elif body.language != "python":
            raise HTTPException(
                422,
                "Custom incidents currently support Python + pytest; use the bundled JavaScript checkout for Node verification",
            )
        try:
            run_id = manager.start(body)
        except RuntimeError as exc:
            raise HTTPException(429, str(exc), headers={"Retry-After": "5"}) from exc
        return {"id": run_id, "status": "queued", "websocket_url": f"/ws/runs/{run_id}"}

    @app.get("/api/runs", dependencies=[Depends(authorize)])
    async def list_runs(
        limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
    ):
        return store.list(limit, offset)

    @app.get("/api/metrics", dependencies=[Depends(authorize)])
    async def metrics():
        return store.metrics()

    @app.get("/api/runs/{run_id}", dependencies=[Depends(authorize)])
    async def run_detail(run_id: str):
        return get_run(run_id)

    @app.get("/api/runs/{run_id}/events", dependencies=[Depends(authorize)])
    async def run_events(
        run_id: str,
        after: int = Query(0, ge=0),
        limit: int = Query(1000, ge=1, le=1000),
    ):
        get_run(run_id)
        return store.events(run_id, after, limit)

    @app.post("/api/runs/{run_id}/cancel", dependencies=[Depends(authorize)])
    async def cancel_run(run_id: str):
        get_run(run_id)
        if not await manager.cancel(run_id):
            raise HTTPException(409, "Run has already finished")
        return {"status": "cancelled"}

    @app.get("/api/runs/{run_id}/patch", dependencies=[Depends(authorize)])
    async def download_patch(run_id: str):
        run = get_run(run_id)
        if not run["diff"]:
            raise HTTPException(409, "No patch artifact has been generated")
        return Response(
            run["diff"],
            media_type="text/x-diff",
            headers={
                "Content-Disposition": f'attachment; filename="sentinelflow-{run_id[:8]}.patch"',
                "X-Patch-Verified": str(run["status"] == "passed").lower(),
            },
        )

    @app.websocket("/ws/runs/{run_id}")
    async def websocket(websocket: WebSocket, run_id: str, after: int = Query(0, ge=0)):
        origin = websocket.headers.get("origin")
        if origin and origin not in settings.origins:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        try:
            if settings.api_token:
                try:
                    auth = await asyncio.wait_for(websocket.receive_json(), 5)
                except (asyncio.TimeoutError, ValueError):
                    await websocket.close(code=1008, reason="Authentication required")
                    return
                if not isinstance(auth, dict) or not hmac.compare_digest(
                    str(auth.get("token", "")), settings.api_token
                ):
                    await websocket.close(code=1008, reason="Invalid token")
                    return
            if not store.get(run_id):
                await websocket.close(code=1008, reason="Run not found")
                return
            cursor = after
            while True:
                events = store.events(run_id, cursor)
                for event in events:
                    await websocket.send_json(event)
                    cursor = event["seq"]
                if len(events) == 1000:
                    continue
                if store.get(run_id)["status"] in TERMINAL:
                    # Final status is committed just before run_finished; do not
                    # truncate that final event if the producer is still active.
                    task = manager.tasks.get(run_id)
                    if task is None or task.done():
                        # Re-read after the task completed to close the race.
                        for event in store.events(run_id, cursor):
                            await websocket.send_json(event)
                            cursor = event["seq"]
                        await websocket.close(code=1000)
                        return
                try:
                    await asyncio.wait_for(websocket.receive_text(), timeout=0.15)
                except asyncio.TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if websocket.application_state == WebSocketState.CONNECTED:
                try:
                    await websocket.close()
                except RuntimeError:
                    pass

    distribution = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if distribution.is_dir():
        app.mount(
            "/", StaticFiles(directory=distribution, html=True), name="mission-control"
        )
    return app


app = create_app()

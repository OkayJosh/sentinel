from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.infrastructure.observability import metrics
from app.infrastructure.repositories.job_repo import ProfileJobRepository

router = APIRouter(tags=["ops"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics() -> str:
    try:
        for status_name, count in ProfileJobRepository().queue_stats().items():
            metrics.set_gauge("sentinel_profile_queue_depth", float(count), labels={"status": status_name})
    except Exception:  # noqa: BLE001
        pass
    return metrics.render_prometheus()


@router.get("/metrics/json")
async def json_metrics() -> dict[str, Any]:
    data = metrics.snapshot()
    try:
        data["queue"] = ProfileJobRepository().queue_stats()
    except Exception:  # noqa: BLE001
        data["queue"] = {}
    return data

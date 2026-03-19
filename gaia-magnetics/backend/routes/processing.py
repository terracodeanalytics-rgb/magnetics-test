from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from backend.services.container import get_processing_service

router = APIRouter(prefix="/api/processing", tags=["processing"])


@router.post("/tasks/{task_id}/runs")
def start_processing(task_id: str, background_tasks: BackgroundTasks, service=Depends(get_processing_service)) -> dict:
    try:
        run = service.start_run(task_id)
        background_tasks.add_task(service.execute_run, run["id"])
        return run
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/runs/{run_id}")
def get_processing_run(run_id: str, service=Depends(get_processing_service)) -> dict:
    run = service.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Processing run not found.")
    return run

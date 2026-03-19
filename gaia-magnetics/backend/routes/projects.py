from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend.models import ProjectCreate
from backend.services.container import get_project_service

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("")
def list_projects(service=Depends(get_project_service)) -> list[dict]:
    return service.list_projects()


@router.post("")
def create_project(payload: ProjectCreate, service=Depends(get_project_service)) -> dict:
    return service.create_project(payload)


@router.get("/{project_id}")
def get_project(project_id: str, service=Depends(get_project_service)) -> dict:
    project = service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project

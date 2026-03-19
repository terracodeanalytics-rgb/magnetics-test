from __future__ import annotations


class PreviewService:
    def __init__(self, store, ai_service) -> None:
        self._store = store
        self._ai_service = ai_service

    def build_preview(self, project_id: str, task_id: str) -> dict:
        project = self._store.get_project(project_id)
        task = self._store.get_task(task_id)
        if not project or not task:
            raise ValueError("Project or task not found.")

        aurora = self._ai_service.generate_preview(project_id, task_id)
        return {
            "project": project,
            "task": task,
            "aurora": aurora.model_dump(mode="json"),
        }

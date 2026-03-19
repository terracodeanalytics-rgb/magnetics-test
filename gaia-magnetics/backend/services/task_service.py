from __future__ import annotations

import csv
from io import StringIO
from statistics import fmean

from backend.logging_utils import log_event
from backend.models import ColumnMapping, DatasetProfile, TaskCreatePayload, TaskRecord
from backend.models.common import MapBounds


class TaskService:
    def __init__(self, store, storage_backend) -> None:
        self._store = store
        self._storage = storage_backend

    def list_tasks(self, project_id: str) -> list[dict]:
        return self._store.list_tasks(project_id)

    def get_task(self, task_id: str) -> dict | None:
        return self._store.get_task(task_id)

    def create_task(
        self,
        *,
        project_id: str,
        payload: TaskCreatePayload,
        survey_files: list[tuple[str, str, bytes]],
        basemap_file: tuple[str, str, bytes] | None = None,
    ) -> dict:
        if not survey_files:
            raise ValueError("At least one survey CSV file is required.")
        if payload.processing_mode == "single" and len(survey_files) != 1:
            raise ValueError("Single-line mode requires exactly one survey CSV file.")

        dataset_profile = self._build_dataset_profile(
            survey_files=survey_files,
            mapping=payload.column_mapping,
        )

        task = TaskRecord(
            project_id=project_id,
            dataset_profile=dataset_profile,
            survey_files=[],
            **payload.model_dump(),
        )

        task.survey_files = [
            self._storage.upload_task_input(
                project_id=project_id,
                task_id=task.id,
                file_name=file_name,
                content_type=content_type,
                data=data,
                kind="survey",
            )
            for file_name, content_type, data in survey_files
        ]

        if basemap_file:
            file_name, content_type, data = basemap_file
            task.basemap_file = self._storage.upload_task_input(
                project_id=project_id,
                task_id=task.id,
                file_name=file_name,
                content_type=content_type,
                data=data,
                kind="basemap",
            )

        log_event(
            "INFO",
            "Task created",
            action="task.create",
            project_id=project_id,
            task_id=task.id,
        )
        return self._store.create_task(task.model_dump(mode="json"))

    def _build_dataset_profile(
        self,
        *,
        survey_files: list[tuple[str, str, bytes]],
        mapping: ColumnMapping,
    ) -> DatasetProfile:
        headers: list[str] = []
        total_rows = 0
        xs: list[float] = []
        ys: list[float] = []
        magnetic_values: list[float] = []
        preview_points: list[dict[str, float]] = []

        for file_name, _content_type, raw_bytes in survey_files:
            text = raw_bytes.decode("utf-8-sig")
            reader = csv.DictReader(StringIO(text))
            if not reader.fieldnames:
                raise ValueError(f"{file_name} does not contain a CSV header row.")
            if not headers:
                headers = list(reader.fieldnames)
            missing = {
                mapping.latitude,
                mapping.longitude,
                mapping.magnetic_field,
            } - set(reader.fieldnames)
            if missing:
                missing_list = ", ".join(sorted(missing))
                raise ValueError(f"{file_name} is missing required columns: {missing_list}.")

            for row in reader:
                total_rows += 1
                try:
                    longitude = float(row[mapping.longitude])
                    latitude = float(row[mapping.latitude])
                    magnetic = float(row[mapping.magnetic_field])
                    xs.append(longitude)
                    ys.append(latitude)
                    magnetic_values.append(magnetic)
                    if len(preview_points) < 500:
                        preview_points.append(
                            {
                                "longitude": longitude,
                                "latitude": latitude,
                                "magnetic": magnetic,
                            }
                        )
                except (TypeError, ValueError):
                    continue

        bounds = MapBounds(
            min_x=min(xs) if xs else None,
            min_y=min(ys) if ys else None,
            max_x=max(xs) if xs else None,
            max_y=max(ys) if ys else None,
        )
        return DatasetProfile(
            headers=headers,
            total_rows=total_rows,
            files_count=len(survey_files),
            column_mapping=mapping,
            preview_points=preview_points,
            bounds=bounds,
            magnetic_min=min(magnetic_values) if magnetic_values else None,
            magnetic_max=max(magnetic_values) if magnetic_values else None,
            magnetic_mean=fmean(magnetic_values) if magnetic_values else None,
        )

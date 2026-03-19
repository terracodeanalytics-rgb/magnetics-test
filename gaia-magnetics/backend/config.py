from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    infra_project_id: str = os.getenv("GAIA_INFRA_PROJECT_ID", "app-01-488817")
    ai_project_id: str = os.getenv("GAIA_AI_PROJECT_ID", "app-01-488817-ai")
    region: str = os.getenv("GAIA_REGION", "us-central1")
    firestore_database: str = os.getenv("GAIA_FIRESTORE_DATABASE", "(default)")
    uploads_bucket: str = os.getenv("GAIA_UPLOADS_BUCKET", "")
    results_bucket: str = os.getenv("GAIA_RESULTS_BUCKET", "")
    public_bucket: str = os.getenv("GAIA_PUBLIC_BUCKET", "")
    processing_topic: str = os.getenv("GAIA_PROCESSING_TOPIC", "gaia-magnetics-processing")
    export_topic: str = os.getenv("GAIA_EXPORT_TOPIC", "gaia-magnetics-export")
    processing_job: str = os.getenv("GAIA_PROCESSING_JOB", "gaia-magnetics-processing")
    export_job: str = os.getenv("GAIA_EXPORT_JOB", "gaia-magnetics-export")
    maps_api_key_secret: str = os.getenv("GAIA_MAPS_API_KEY_SECRET", "gaia-google-maps-api-key")
    maps_api_key: str = os.getenv("GAIA_MAPS_API_KEY", "")
    aurora_model: str = os.getenv("GAIA_AURORA_MODEL", "")
    service_name: str = os.getenv("GAIA_SERVICE_NAME", "gaia-magnetics")
    base_dir: Path = Path(__file__).resolve().parents[1]
    frontend_dir: Path = Path(__file__).resolve().parents[1] / "frontend"

    @property
    def ready_for_storage(self) -> bool:
        return bool(self.uploads_bucket and self.results_bucket)

    @property
    def ready_for_processing(self) -> bool:
        return bool(self.processing_topic and self.processing_job)

    @property
    def ready_for_exports(self) -> bool:
        return bool(self.export_topic and self.export_job and self.results_bucket)

    @property
    def ready_for_ai(self) -> bool:
        return bool(self.aurora_model)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

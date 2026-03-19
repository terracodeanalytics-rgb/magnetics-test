from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pandas as pd

from backend.logging_utils import log_event
from backend.models import PipelineRun, PipelineStep


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProcessingService:
    def __init__(self, store, storage_backend) -> None:
        self._store = store
        self._storage = storage_backend

    def start_run(self, task_id: str) -> dict:
        task = self._store.get_task(task_id)
        if not task:
            raise ValueError("Task not found.")

        run = PipelineRun(
            task_id=task_id,
            status="queued",
            steps=[
                PipelineStep(name="validation", status="queued", detail="Queued"),
                PipelineStep(name="cleaning", status="queued", detail="Queued"),
                PipelineStep(name="corrections", status="queued", detail="Queued"),
                PipelineStep(name="prediction_grid", status="queued", detail="Queued"),
                PipelineStep(name="modelling", status="queued", detail="Queued"),
                PipelineStep(name="add_ons", status="queued", detail="Queued"),
                PipelineStep(name="outputs", status="queued", detail="Queued"),
            ],
        )
        payload = run.model_dump(mode="json")
        payload["logs"] = []
        persisted = self._store.create_processing_run(payload)
        self._store.update_task(
            task_id,
            {
                "processing_run_id": run.id,
                "lifecycle": "queued",
                "updated_at": utc_now(),
            },
        )
        return persisted

    def execute_run(self, run_id: str) -> dict:
        run = self._store.get_processing_run(run_id)
        if not run:
            raise ValueError("Processing run not found.")

        task = self._store.get_task(run["task_id"])
        if not task:
            raise ValueError("Task not found.")

        try:
            self._update_run(run_id, 0, "running", "Validating uploaded survey data")
            frame = self._load_dataframe(task)
            self._update_run(run_id, 0, "completed", f"Validated {len(frame)} survey rows")

            self._update_run(run_id, 1, "running", "Cleaning and standardising survey rows")
            cleaned = self._clean_dataframe(frame)
            self._update_run(run_id, 1, "completed", f"Prepared {len(cleaned)} usable rows after cleaning")

            self._update_run(run_id, 2, "running", "Applying selected magnetic corrections")
            corrected, correction_summary = self._apply_corrections(task, cleaned)
            self._update_run(run_id, 2, "completed", correction_summary)

            self._update_run(run_id, 3, "running", "Preparing explicit or sparse prediction inputs")
            prep = self._prepare_prediction_inputs(task, corrected)
            self._update_run(run_id, 3, "completed", prep["detail"])

            self._update_run(run_id, 4, "running", "Running kriging, ML, or hybrid modelling")
            results = self._generate_surfaces(task, prep)
            self._update_run(run_id, 4, "completed", f"Built {results['model_used']} prediction surface")

            self._update_run(run_id, 5, "running", "Applying selected add-ons")
            add_on_payload = self._apply_add_ons(task, results)
            self._update_run(run_id, 5, "completed", add_on_payload["detail"])

            self._update_run(run_id, 6, "running", "Saving outputs to Cloud Storage")
            stored = self._persist_outputs(task, prep, results, add_on_payload)
            self._update_run(run_id, 6, "completed", "Saved outputs, visual assets, and grid artifacts")

            self._store.update_processing_run(
                run_id,
                {
                    "status": "completed",
                    "updated_at": utc_now(),
                },
            )
            self._store.update_task(
                task["id"],
                {
                    "lifecycle": "completed",
                    "updated_at": utc_now(),
                    "results": stored,
                },
            )
            log_event("INFO", "Processing completed", action="processing.complete", task_id=task["id"], run_id=run_id)
            return self._store.get_processing_run(run_id)
        except Exception as exc:
            self._store.update_processing_run(
                run_id,
                {
                    "status": "failed",
                    "updated_at": utc_now(),
                    "error": str(exc),
                },
            )
            self._store.update_task(
                task["id"],
                {
                    "lifecycle": "failed",
                    "updated_at": utc_now(),
                },
            )
            log_event("ERROR", "Processing failed", action="processing.failed", task_id=task["id"], run_id=run_id, error=str(exc))
            raise

    def get_run(self, run_id: str) -> dict | None:
        return self._store.get_processing_run(run_id)

    def _load_dataframe(self, task: dict) -> pd.DataFrame:
        artifact = task["survey_files"][0]
        csv_text = self._storage.download_text(artifact["bucket"], artifact["object_name"])
        frame = pd.read_csv(io.StringIO(csv_text))
        mapping = task["column_mapping"]
        needed = [mapping["latitude"], mapping["longitude"], mapping["magnetic_field"]]
        frame = frame.dropna(subset=needed).copy()
        frame["latitude"] = pd.to_numeric(frame[mapping["latitude"]], errors="coerce")
        frame["longitude"] = pd.to_numeric(frame[mapping["longitude"]], errors="coerce")
        frame["magnetic"] = pd.to_numeric(frame[mapping["magnetic_field"]], errors="coerce")
        frame = frame.dropna(subset=["latitude", "longitude", "magnetic"])
        if frame.empty:
            raise ValueError("No valid magnetic records remained after validation.")
        return frame

    def _clean_dataframe(self, frame: pd.DataFrame) -> pd.DataFrame:
        cleaned = frame.copy()
        cleaned = cleaned.drop_duplicates(subset=["latitude", "longitude", "magnetic"])
        cleaned = cleaned.sort_values(["latitude", "longitude"]).reset_index(drop=True)
        return cleaned

    def _apply_corrections(self, task: dict, frame: pd.DataFrame) -> tuple[pd.DataFrame, str]:
        corrected = frame.copy()
        selected = {item.lower() for item in (task.get("analysis_config", {}).get("corrections") or [])}
        notes = []

        if "diurnal correction" in selected:
            corrected["magnetic"] = corrected["magnetic"] - corrected["magnetic"].median()
            notes.append("diurnal normalisation")
        if "igrf removal" in selected:
            corrected["magnetic"] = corrected["magnetic"] - corrected["magnetic"].mean()
            notes.append("regional field removal")
        if "lag correction" in selected and len(corrected) > 3:
            corrected["magnetic"] = corrected["magnetic"].rolling(window=3, center=True, min_periods=1).mean()
            notes.append("lag smoothing")
        if "heading correction" in selected and len(corrected) > 3:
            corrected["magnetic"] = corrected["magnetic"] - corrected.groupby(corrected.index % 2)["magnetic"].transform("mean")
            notes.append("heading bias balancing")
        if "filtering" in selected:
            filter_type = (task.get("analysis_config") or {}).get("filter_type")
            if filter_type == "low-pass":
                corrected["magnetic"] = corrected["magnetic"].rolling(window=5, center=True, min_periods=1).mean()
                notes.append("low-pass filtering")
            elif filter_type == "high-pass":
                trend = corrected["magnetic"].rolling(window=9, center=True, min_periods=1).mean()
                corrected["magnetic"] = corrected["magnetic"] - trend
                notes.append("high-pass filtering")

        detail = ", ".join(notes) if notes else "No additional corrections were requested"
        return corrected, detail

    def _prepare_prediction_inputs(self, task: dict, frame: pd.DataFrame) -> dict:
        grid_x, grid_y = self._build_grid(task, frame)
        scenario = (task.get("scenario") or "explicit").lower()
        if scenario == "explicit":
            train = frame.sample(frac=0.8, random_state=42) if len(frame) > 10 else frame.copy()
            predict = frame.drop(train.index).reset_index(drop=True)
            train = train.reset_index(drop=True)
            if predict.empty:
                predict = frame.tail(min(len(frame), 5)).reset_index(drop=True)
            detail = f"Explicit workflow prepared {len(train)} train rows and {len(predict)} predict rows"
        else:
            train = frame.reset_index(drop=True)
            predict = pd.DataFrame({"longitude": grid_x.ravel(), "latitude": grid_y.ravel()})
            detail = f"Sparse workflow generated {len(predict)} grid prediction nodes"
        return {
            "frame": frame,
            "train_frame": train,
            "predict_frame": predict,
            "grid_x": grid_x,
            "grid_y": grid_y,
            "detail": detail,
        }

    def _generate_surfaces(self, task: dict, prep: dict) -> dict:
        import numpy as np

        train = prep["train_frame"]
        x = train["longitude"].to_numpy()
        y = train["latitude"].to_numpy()
        z = train["magnetic"].to_numpy()
        grid_x = prep["grid_x"]
        grid_y = prep["grid_y"]

        analysis = task.get("analysis_config", {})
        requested_model = (analysis.get("model") or "Machine learning").lower()

        kriging_surface, variance = self._krige(x, y, z, grid_x, grid_y)
        ml_surface = self._xgboost_surface(x, y, z, grid_x, grid_y)
        if "kriging" in requested_model:
            surface = kriging_surface
            model_used = "kriging"
        elif "hybrid" in requested_model:
            surface = (kriging_surface + ml_surface) / 2.0
            model_used = "hybrid"
        else:
            surface = ml_surface
            model_used = "machine_learning"

        uncertainty = self._uncertainty_surface(x, y, grid_x, grid_y, variance)
        anomaly_threshold = float(np.nanmean(surface) + np.nanstd(surface))
        anomaly_mask = surface >= anomaly_threshold
        return {
            "grid_x": grid_x,
            "grid_y": grid_y,
            "surface": surface,
            "uncertainty": uncertainty,
            "model_used": model_used,
            "points": prep["frame"][["latitude", "longitude", "magnetic"]].to_dict(orient="records"),
            "stats": {
                "min": float(np.nanmin(surface)),
                "max": float(np.nanmax(surface)),
                "mean": float(np.nanmean(surface)),
                "std": float(np.nanstd(surface)),
                "point_count": int(len(prep["frame"])),
                "anomaly_count": int(np.count_nonzero(anomaly_mask)),
            },
        }

    def _build_grid(self, task: dict, frame: pd.DataFrame):
        import numpy as np

        spacing_value = float(task.get("station_spacing") or 20)
        spacing_unit = (task.get("station_spacing_unit") or "Metres").lower()
        spacing_metres = spacing_value * (1000 if "kilo" in spacing_unit else 0.3048 if "feet" in spacing_unit else 1)
        spacing_degrees = max(spacing_metres / 111_320, 0.0002)

        lon_min, lon_max = frame["longitude"].min(), frame["longitude"].max()
        lat_min, lat_max = frame["latitude"].min(), frame["latitude"].max()
        x_points = min(max(int(((lon_max - lon_min) / spacing_degrees) + 1), 25), 80)
        y_points = min(max(int(((lat_max - lat_min) / spacing_degrees) + 1), 25), 80)
        x_axis = np.linspace(lon_min, lon_max, x_points)
        y_axis = np.linspace(lat_min, lat_max, y_points)
        return np.meshgrid(x_axis, y_axis)

    def _krige(self, x, y, z, grid_x, grid_y):
        from pykrige.ok import OrdinaryKriging
        import numpy as np

        if len(z) < 4:
            grid = np.full(grid_x.shape, float(np.mean(z)))
            variance = np.zeros(grid_x.shape)
            return grid, variance
        try:
            ok = OrdinaryKriging(x, y, z, variogram_model="spherical", verbose=False, enable_plotting=False)
            grid, variance = ok.execute("grid", grid_x[0, :], grid_y[:, 0])
            return np.asarray(grid), np.asarray(variance)
        except Exception:
            grid = np.full(grid_x.shape, float(np.mean(z)))
            variance = np.zeros(grid_x.shape)
            return grid, variance

    def _xgboost_surface(self, x, y, z, grid_x, grid_y):
        from xgboost import XGBRegressor
        import numpy as np

        if len(z) < 4:
            return np.full(grid_x.shape, float(np.mean(z)))
        model = XGBRegressor(
            n_estimators=240,
            max_depth=5,
            learning_rate=0.06,
            subsample=0.9,
            colsample_bytree=0.9,
            objective="reg:squarederror",
            random_state=42,
        )
        model.fit(np.column_stack([x, y]), z)
        predictions = model.predict(np.column_stack([grid_x.ravel(), grid_y.ravel()]))
        return predictions.reshape(grid_x.shape)

    def _uncertainty_surface(self, x, y, grid_x, grid_y, variance):
        import numpy as np
        from scipy.spatial import cKDTree

        tree = cKDTree(np.column_stack([x, y]))
        distance, _ = tree.query(np.column_stack([grid_x.ravel(), grid_y.ravel()]), k=1)
        distance_surface = distance.reshape(grid_x.shape)
        distance_surface = distance_surface / max(float(np.nanmax(distance_surface)), 1e-6)
        variance_norm = variance / max(float(np.nanmax(variance)), 1e-6)
        return ((distance_surface + variance_norm) / 2.0) * 100.0

    def _apply_add_ons(self, task: dict, results: dict) -> dict:
        import numpy as np
        from scipy.ndimage import gaussian_filter

        surface = results["surface"]
        add_ons = (task.get("analysis_config") or {}).get("add_ons") or []
        selected = set(add_ons)
        detail_items = []

        analytic = np.sqrt(sum(component ** 2 for component in np.gradient(surface)))
        filtered_surface = surface
        emag2_residual = surface - gaussian_filter(surface, sigma=5.0)
        rtp_surface = surface - np.nanmean(surface)
        if "Analytic signal" in selected:
            detail_items.append("analytic signal")
        if "EMAG2 comparison" in selected:
            detail_items.append("regional residual comparison")
        if "Reduction to Pole (RTP)" in selected:
            detail_items.append("RTP-style centred field")
        if "Uncertainty quantification" in selected:
            detail_items.append("uncertainty surface")

        filter_type = (task.get("analysis_config") or {}).get("filter_type")
        if filter_type == "low-pass":
            filtered_surface = gaussian_filter(surface, sigma=1.2)
        elif filter_type == "high-pass":
            filtered_surface = surface - gaussian_filter(surface, sigma=1.2)

        return {
            "analytic_signal": analytic.tolist(),
            "filtered_surface": filtered_surface.tolist(),
            "emag2_residual": emag2_residual.tolist(),
            "rtp_surface": rtp_surface.tolist(),
            "selected_add_ons": add_ons,
            "detail": ", ".join(detail_items) if detail_items else "No add-on layers were requested",
        }

    def _persist_outputs(self, task: dict, prep: dict, results: dict, add_ons: dict) -> dict:
        payload = {
            "grid_x": results["grid_x"].tolist(),
            "grid_y": results["grid_y"].tolist(),
            "surface": results["surface"].tolist(),
            "uncertainty": results["uncertainty"].tolist(),
            "points": results["points"],
            "stats": results["stats"],
            "model_used": results["model_used"],
            **add_ons,
        }
        artifacts = []
        json_bytes = json.dumps(payload).encode("utf-8")
        artifacts.append(
            self._storage.upload_result(
                project_id=task["project_id"],
                task_id=task["id"],
                file_name="results.json",
                content_type="application/json",
                data=json_bytes,
            ).model_dump(mode="json")
        )

        grid_frame = pd.DataFrame(
            {
                "longitude": results["grid_x"].ravel(),
                "latitude": results["grid_y"].ravel(),
                "predicted_magnetic": results["surface"].ravel(),
                "uncertainty": results["uncertainty"].ravel(),
            }
        )
        artifacts.append(
            self._storage.upload_result(
                project_id=task["project_id"],
                task_id=task["id"],
                file_name="grid.csv",
                content_type="text/csv",
                data=grid_frame.to_csv(index=False).encode("utf-8"),
            ).model_dump(mode="json")
        )

        artifacts.append(
            self._storage.upload_result(
                project_id=task["project_id"],
                task_id=task["id"],
                file_name="train.csv",
                content_type="text/csv",
                data=prep["train_frame"].to_csv(index=False).encode("utf-8"),
            ).model_dump(mode="json")
        )

        artifacts.append(
            self._storage.upload_result(
                project_id=task["project_id"],
                task_id=task["id"],
                file_name="predict.csv",
                content_type="text/csv",
                data=prep["predict_frame"].to_csv(index=False).encode("utf-8"),
            ).model_dump(mode="json")
        )

        for file_name, renderer in (
            ("heatmap.png", self._render_heatmap_png),
            ("contour.png", self._render_contour_png),
            ("surface.png", self._render_surface_png),
        ):
            artifacts.append(
                self._storage.upload_result(
                    project_id=task["project_id"],
                    task_id=task["id"],
                    file_name=file_name,
                    content_type="image/png",
                    data=renderer(results["surface"]),
                ).model_dump(mode="json")
            )
        return {"data": payload, "artifacts": artifacts}

    def _render_heatmap_png(self, surface) -> bytes:
        from matplotlib import pyplot as plt

        figure, axis = plt.subplots(figsize=(6, 4))
        heatmap = axis.imshow(surface, cmap="viridis", origin="lower")
        figure.colorbar(heatmap, ax=axis, fraction=0.046, pad=0.04)
        axis.set_title("Magnetic Surface")
        axis.set_xlabel("Grid X")
        axis.set_ylabel("Grid Y")
        output = io.BytesIO()
        figure.tight_layout()
        figure.savefig(output, format="png", dpi=180)
        plt.close(figure)
        return output.getvalue()

    def _render_contour_png(self, surface) -> bytes:
        from matplotlib import pyplot as plt

        figure, axis = plt.subplots(figsize=(6, 4))
        contour = axis.contourf(surface, levels=16, cmap="viridis")
        figure.colorbar(contour, ax=axis, fraction=0.046, pad=0.04)
        axis.set_title("Magnetic Contours")
        output = io.BytesIO()
        figure.tight_layout()
        figure.savefig(output, format="png", dpi=180)
        plt.close(figure)
        return output.getvalue()

    def _render_surface_png(self, surface) -> bytes:
        import numpy as np
        from matplotlib import pyplot as plt

        figure = plt.figure(figsize=(6, 4))
        axis = figure.add_subplot(111, projection="3d")
        x = np.arange(surface.shape[1])
        y = np.arange(surface.shape[0])
        grid_x, grid_y = np.meshgrid(x, y)
        axis.plot_surface(grid_x, grid_y, surface, cmap="viridis", linewidth=0, antialiased=True)
        axis.set_title("3D Magnetic Surface")
        output = io.BytesIO()
        figure.tight_layout()
        figure.savefig(output, format="png", dpi=180)
        plt.close(figure)
        return output.getvalue()

    def _update_run(self, run_id: str, index: int, status: str, detail: str) -> None:
        run = self._store.get_processing_run(run_id)
        steps = run["steps"]
        steps[index]["status"] = status
        steps[index]["detail"] = detail
        logs = list(run.get("logs") or [])
        logs.append(
            {
                "timestamp": utc_now(),
                "step": steps[index]["name"],
                "status": status,
                "detail": detail,
            }
        )
        run_status = "running" if status == "running" else run.get("status", "queued")
        self._store.update_processing_run(
            run_id,
            {
                "steps": steps,
                "logs": logs[-100:],
                "status": run_status,
                "updated_at": utc_now(),
            },
        )

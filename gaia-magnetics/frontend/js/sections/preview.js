import {fetchPreview} from "../api.js";
import {persistAnalysis} from "./analysis.js";
import {renderWorkflowProgress} from "./progress.js";
import {appState, setTask} from "../state.js";
import {formatNumber, titleCase} from "../shared/format.js";
import {renderStationMap} from "./maps.js";

function ensurePreviewMapHost() {
  const existing = document.getElementById("previewMapCanvas");
  if (existing) {
    return existing;
  }
  const legacy = document.getElementById("previewMap");
  const host = document.createElement("div");
  host.id = "previewMapCanvas";
  host.style.width = "100%";
  host.style.height = "100%";
  legacy.replaceWith(host);
  return host;
}

function setCardValues(cardIndex, values) {
  const valuesNodes = document.querySelectorAll(`#screen-preview .card:nth-of-type(${cardIndex}) .cv`);
  values.forEach((value, index) => {
    if (valuesNodes[index]) {
      valuesNodes[index].textContent = value ?? "—";
    }
  });
}

function renderAurora(aurora) {
  const body = document.querySelector("#screen-preview .a-body");
  if (!body) {
    return;
  }
  const highlights = (aurora.highlights || []).map((item) => `<div class="ahi">${item}</div>`).join("");
  body.innerHTML = `
    <div class="amsg">${aurora.summary || "Aurora response unavailable."}</div>
    ${highlights}
  `;
}

function renderPreview(payload) {
  const project = payload.project;
  const task = payload.task;
  setTask(task);
  renderWorkflowProgress();
  setCardValues(1, [
    project.name,
    task.name,
    task.survey_files?.map((file) => file.file_name).join(", ") || "—",
    String(task.dataset_profile?.total_rows ?? "—"),
    titleCase(task.platform),
    titleCase(task.scenario),
    titleCase(task.processing_mode),
    task.basemap_file?.file_name || "None",
  ]);
  setCardValues(2, [
    (task.analysis_config?.corrections || []).join(", ") || "None",
    task.analysis_config?.model || "Not set",
    (task.analysis_config?.add_ons || []).join(", ") || "None",
    task.dataset_profile?.total_rows ? `${Math.max(2, Math.ceil(task.dataset_profile.total_rows / 1500))} min` : "—",
  ]);
  renderAurora(payload.aurora || {});
  const legendBase = document.getElementById("leg-base");
  if (legendBase) {
    legendBase.style.display = task.basemap_file ? "flex" : "none";
  }
  const legendPred = document.getElementById("leg-pred");
  if (legendPred) {
    legendPred.style.display = "none";
  }
  const statsRows = document.querySelectorAll("#screen-preview .crow .cv");
  if (statsRows[3]) {
    statsRows[3].textContent = String(task.dataset_profile?.total_rows ?? "—");
  }
}

export async function loadPreview() {
  if (!appState.project || !appState.task) {
    throw new Error("Create a project and task before opening Preview.");
  }
  await persistAnalysis();
  const preview = await fetchPreview(appState.project.id, appState.task.id);
  renderPreview(preview);
  const host = ensurePreviewMapHost();
  await renderStationMap(host, preview.task.dataset_profile?.preview_points || preview.task.results?.data?.points || []);
  const legend = document.getElementById("mapLegend");
  if (legend) {
    legend.style.zIndex = "2";
  }
  const attribution = document.querySelector("#screen-preview .map-attribution");
  if (attribution) {
    const bounds = preview.task.dataset_profile?.bounds || {};
    attribution.textContent = `Google Maps · ${formatNumber(bounds.min_y, 4)}, ${formatNumber(bounds.min_x, 4)} to ${formatNumber(bounds.max_y, 4)}, ${formatNumber(bounds.max_x, 4)}`;
  }
}

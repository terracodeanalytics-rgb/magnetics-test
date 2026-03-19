import {saveAnalysis} from "../api.js";
import {appState} from "../state.js";

const CORRECTION_NAMES = new Set([
  "Diurnal correction",
  "IGRF removal",
  "Filtering",
  "Lag correction",
  "Heading correction",
]);

const ADD_ON_NAMES = new Set([
  "Reduction to Pole (RTP)",
  "Analytic signal",
  "EMAG2 comparison",
  "Uncertainty quantification",
]);

export function collectAnalysisConfig() {
  const checked = Array.from(document.querySelectorAll("#screen-analysis .chk.on .chk-t")).map((node) => node.textContent.trim());
  const corrections = checked.filter((name) => CORRECTION_NAMES.has(name));
  const addOns = checked.filter((name) => ADD_ON_NAMES.has(name));
  const model = document.querySelector("#screen-analysis .mc.on .mc-name")?.textContent.trim() || "Machine learning";
  const filterType = document.getElementById("filt-low")?.classList.contains("selected")
    ? "low-pass"
    : document.getElementById("filt-high")?.classList.contains("selected")
      ? "high-pass"
      : null;

  return {corrections, filter_type: filterType, model, add_ons: addOns};
}

export async function persistAnalysis() {
  if (!appState.project || !appState.task) {
    return null;
  }
  const analysis = collectAnalysisConfig();
  return saveAnalysis(appState.project.id, appState.task.id, analysis);
}

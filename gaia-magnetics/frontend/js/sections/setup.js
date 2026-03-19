import {createProject, createTask} from "../api.js";
import {renderWorkflowProgress} from "./progress.js";
import {appState, setBasemapFile, setHeaders, setProject, setSurveyFiles, setTask} from "../state.js";
import {clearFlash, ensureElement, setFlash} from "../shared/dom.js";

function splitCsvHeader(text) {
  const firstLine = (text || "").split(/\r?\n/, 1)[0] || "";
  return firstLine.split(",").map((value) => value.trim()).filter(Boolean);
}

function pickDefault(headers, keywords) {
  const lowerKeywords = keywords.map((keyword) => keyword.toLowerCase());
  return headers.find((header) =>
    lowerKeywords.some((keyword) => header.toLowerCase().includes(keyword))
  ) || headers[0] || "";
}

function buildUploadRow(name, meta, removeHandler) {
  const wrapper = document.createElement("div");
  wrapper.className = "upload-item";
  wrapper.innerHTML = `
    <div style="width:8px;height:8px;border-radius:50%;background:var(--g400);flex-shrink:0"></div>
    <div style="flex:1">
      <div class="upload-item-name"></div>
      <div class="upload-item-info"></div>
    </div>
    <button class="upload-item-rm" type="button">×</button>
  `;
  wrapper.querySelector(".upload-item-name").textContent = name;
  wrapper.querySelector(".upload-item-info").textContent = meta;
  wrapper.querySelector(".upload-item-rm").addEventListener("click", removeHandler);
  return wrapper;
}

function applySelectOptions(select, headers, preferredKeywords) {
  select.innerHTML = "";
  headers.forEach((header) => {
    const option = document.createElement("option");
    option.value = header;
    option.textContent = header;
    select.appendChild(option);
  });
  select.value = pickDefault(headers, preferredKeywords);
}

function getSetupRoots() {
  const screen = document.getElementById("screen-setup");
  const cards = screen.querySelectorAll(".card");
  const projectCard = cards[0];
  const basemapCard = cards[1];
  const taskCard = cards[2];
  const mappingCard = cards[3];
  const flash = ensureElement(screen.querySelector(".scroll"), "#setupFlash", () => {
    const node = document.createElement("div");
    node.id = "setupFlash";
    node.style.display = "none";
    node.style.marginBottom = "14px";
    node.style.padding = "11px 13px";
    node.style.borderRadius = "var(--r)";
    node.style.fontSize = "12px";
    node.style.fontWeight = "600";
    screen.querySelector(".sep.first").after(node);
    return node;
  });

  const projectName = projectCard.querySelector("input.fi");
  const projectContext = projectCard.querySelector("textarea.ftxt");
  const taskInputs = taskCard.querySelectorAll("input.fi");
  const taskName = taskInputs[0];
  const taskDescription = taskInputs[1];
  const mappingSelects = mappingCard.querySelectorAll("select");

  return {
    screen,
    flash,
    projectName,
    projectContext,
    taskName,
    taskDescription,
    uploadList: taskCard.querySelector("#uploadList"),
    surveyZone: taskCard.querySelector("#singleUpzone"),
    surveyLabel: taskCard.querySelector("label.fl"),
    addUploadBtn: taskCard.querySelector("#addUploadBtn"),
    basemapZone: basemapCard.querySelector("#basemapZone"),
    basemapDone: basemapCard.querySelector("#basemapDone"),
    latitudeSelect: mappingSelects[0],
    longitudeSelect: mappingSelects[1],
    magneticSelect: mappingSelects[2],
  };
}

function updateUploadModeUi(roots, mode) {
  const isSingle = mode === "single";
  roots.surveyZone.style.display = "block";
  roots.surveyZone.innerHTML = `
    <div style="font-size:11px;font-weight:700;color:var(--text);letter-spacing:.4px;text-transform:uppercase;margin-bottom:6px">
      ${isSingle ? "Single line CSV upload" : "Survey CSV upload"}
    </div>
    <div style="font-size:11.5px;color:var(--text3);font-weight:500">
      ${isSingle ? "Upload one CSV representing a single survey line." : "Upload one or more CSV files for the survey task."}
    </div>
  `;
  roots.addUploadBtn.style.display = isSingle ? "none" : "flex";
}

function ensureInputs(roots) {
  let surveyInput = document.getElementById("surveyFilesInput");
  if (!surveyInput) {
    surveyInput = document.createElement("input");
    surveyInput.type = "file";
    surveyInput.id = "surveyFilesInput";
    surveyInput.accept = ".csv,text/csv";
    surveyInput.multiple = true;
    surveyInput.style.display = "none";
    roots.screen.appendChild(surveyInput);
  }

  let basemapInput = document.getElementById("basemapInput");
  if (!basemapInput) {
    basemapInput = document.createElement("input");
    basemapInput.type = "file";
    basemapInput.id = "basemapInput";
    basemapInput.accept = ".kmz,.kml,.zip,.geojson,.json";
    basemapInput.style.display = "none";
    roots.screen.appendChild(basemapInput);
  }

  return {surveyInput, basemapInput};
}

function renderSurveyFiles(roots) {
  roots.uploadList.innerHTML = "";
  appState.surveyFiles.forEach((file, index) => {
    const meta = `${file.type || "text/csv"} · ${(file.size / 1024).toFixed(1)} KB`;
    roots.uploadList.appendChild(
      buildUploadRow(file.name, meta, () => {
        const nextFiles = appState.surveyFiles.filter((_item, itemIndex) => itemIndex !== index);
        setSurveyFiles(nextFiles);
        renderSurveyFiles(roots);
      })
    );
  });
}

function renderBasemap(roots) {
  roots.basemapDone.innerHTML = "";
  if (!appState.basemapFile) {
    roots.basemapDone.style.display = "none";
    roots.basemapZone.style.display = "block";
    return;
  }

  roots.basemapDone.style.display = "block";
  roots.basemapZone.style.display = "none";
  roots.basemapDone.appendChild(
    buildUploadRow(
      appState.basemapFile.name,
      `${appState.basemapFile.type || "application/octet-stream"} · ${(appState.basemapFile.size / 1024).toFixed(1)} KB`,
      () => {
        setBasemapFile(null);
        renderBasemap(roots);
      }
    )
  );
}

async function handleSurveySelection(roots, files) {
  const chosen = Array.from(files || []);
  if (!chosen.length) {
    return;
  }
  if (window.state?.mode === "single" && chosen.length > 1) {
    throw new Error("Single line mode accepts one CSV file. Switch to Multi-line to upload more.");
  }

  setSurveyFiles(window.state?.mode === "multi" ? [...appState.surveyFiles, ...chosen] : [chosen[0]]);
  renderSurveyFiles(roots);
  const headers = splitCsvHeader(await appState.surveyFiles[0].text());
  if (!headers.length) {
    throw new Error("The selected CSV file does not have a readable header row.");
  }
  setHeaders(headers);
  applySelectOptions(roots.latitudeSelect, headers, ["lat", "northing", "y"]);
  applySelectOptions(roots.longitudeSelect, headers, ["lon", "long", "easting", "x"]);
  applySelectOptions(roots.magneticSelect, headers, ["mag", "tmf", "field", "nt"]);
}

function collectColumnMapping(roots) {
  return {
    latitude: roots.latitudeSelect.value,
    longitude: roots.longitudeSelect.value,
    magnetic_field: roots.magneticSelect.value,
  };
}

async function submitTaskFlow() {
  const roots = getSetupRoots();
  clearFlash(roots.flash);

  if (!roots.projectName.value.trim() || !roots.projectContext.value.trim()) {
    setFlash(roots.flash, "Project name and project context are required.", "error");
    return;
  }
  if (!roots.taskName.value.trim() || !roots.taskDescription.value.trim()) {
    setFlash(roots.flash, "Task name and task description are required.", "error");
    return;
  }
  if (!appState.surveyFiles.length) {
    setFlash(roots.flash, "Upload at least one survey CSV file before continuing.", "error");
    return;
  }

  try {
    setFlash(roots.flash, "Creating project and uploading task files to Cloud Storage...", "info");

    if (!appState.project) {
      const project = await createProject({
        name: roots.projectName.value.trim(),
        context: roots.projectContext.value.trim(),
      });
      setProject(project);
      renderWorkflowProgress();
    }

    const formData = new FormData();
    formData.set("name", roots.taskName.value.trim());
    formData.set("description", roots.taskDescription.value.trim());
    formData.set("platform", window.state?.platform || "ground");
    formData.set("data_state", document.getElementById("state-corr")?.classList.contains("selected") ? "corrected" : "raw");
    formData.set("scenario", window.state?.scenario || "explicit");
    formData.set("processing_mode", window.state?.mode || "single");
    formData.set("station_spacing", document.getElementById("spacingInput")?.value || "");
    formData.set("station_spacing_unit", document.getElementById("spacingUnit")?.value || "");
    formData.set("corrected_corrections", JSON.stringify([]));
    formData.set("column_mapping", JSON.stringify(collectColumnMapping(roots)));
    formData.set("metadata", JSON.stringify({headers: appState.headers}));
    appState.surveyFiles.forEach((file) => formData.append("survey_files", file, file.name));
    if (appState.basemapFile) {
      formData.append("basemap_file", appState.basemapFile, appState.basemapFile.name);
    }

    const task = await createTask(appState.project.id, formData);
    setTask(task);
    document.getElementById("sb-project-name").textContent = appState.project.name;
    document.getElementById("sb-task-name").textContent = task.name;
    document.getElementById("ctxTxt").textContent = appState.project.name;
    renderWorkflowProgress();
    setFlash(roots.flash, "Project and task saved successfully.", "success");
    const analysisTab = document.querySelector("[data-s=analysis]");
    window.go(analysisTab);
  } catch (error) {
    setFlash(roots.flash, error.message || "Unable to save the task.", "error");
  }
}

export function initSetup() {
  const roots = getSetupRoots();
  const {surveyInput, basemapInput} = ensureInputs(roots);
  const legacySetMode = window.setMode?.bind(window);

  roots.uploadList.innerHTML = "";
  roots.projectName.placeholder = "";
  roots.projectContext.placeholder = "";
  roots.taskName.placeholder = "";
  roots.taskDescription.placeholder = "";
  roots.latitudeSelect.innerHTML = "<option value=''>Upload CSV to map columns</option>";
  roots.longitudeSelect.innerHTML = "<option value=''>Upload CSV to map columns</option>";
  roots.magneticSelect.innerHTML = "<option value=''>Upload CSV to map columns</option>";
  updateUploadModeUi(roots, window.state?.mode || "single");

  surveyInput.addEventListener("change", async (event) => {
    try {
      await handleSurveySelection(roots, event.target.files);
      clearFlash(roots.flash);
    } catch (error) {
      setFlash(roots.flash, error.message || "Unable to read the selected CSV.", "error");
    } finally {
      surveyInput.value = "";
    }
  });

  basemapInput.addEventListener("change", (event) => {
    const file = Array.from(event.target.files || [])[0] || null;
    setBasemapFile(file);
    renderBasemap(roots);
    basemapInput.value = "";
  });

  window.addFile = () => surveyInput.click();
  window.addBasemap = () => basemapInput.click();
  roots.surveyZone.addEventListener("click", () => surveyInput.click());
  window.removeBasemap = () => {
    setBasemapFile(null);
    renderBasemap(roots);
  };
  window.setMode = (mode) => {
    legacySetMode?.(mode);
    updateUploadModeUi(roots, mode);
    if (mode === "single" && appState.surveyFiles.length > 1) {
      setSurveyFiles(appState.surveyFiles.slice(0, 1));
      renderSurveyFiles(roots);
    }
  };
  window.submitTaskFlow = submitTaskFlow;
  renderBasemap(roots);
}

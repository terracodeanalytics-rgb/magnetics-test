import {listProjects, listTasks} from "./api.js";
import {initExport, loadExportView} from "./sections/export.js";
import {loadHomeStatus} from "./sections/home.js";
import {initNavigation} from "./sections/navigation.js";
import {loadPreview} from "./sections/preview.js";
import {initProcessing, loadProcessingView} from "./sections/processing.js";
import {initWorkflowProgress, renderWorkflowProgress} from "./sections/progress.js";
import {initSetup} from "./sections/setup.js";
import {loadVisualisation, initVisualisation} from "./sections/visualisation.js";
import {setProject, setTask} from "./state.js";

async function bootstrapLatestContext() {
  const projects = await listProjects();
  if (!projects.length) {
    return;
  }
  const project = projects[0];
  setProject(project);
  document.getElementById("sb-project-name").textContent = project.name;
  document.getElementById("ctxTxt").textContent = project.name;
  const tasks = await listTasks(project.id);
  if (!tasks.length) {
    return;
  }
  const task = tasks[0];
  setTask(task);
  document.getElementById("sb-task-name").textContent = task.name;
  renderWorkflowProgress();
}

window.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initSetup();
  initProcessing();
  initVisualisation();
  initExport();
  initWorkflowProgress();
  bootstrapLatestContext()
    .then(async () => {
      await loadHomeStatus();
      if (document.querySelector("[data-s=preview]")?.classList.contains("active")) {
        await loadPreview();
      }
      await loadProcessingView();
      await loadVisualisation();
      await loadExportView();
    })
    .catch((error) => console.error(error));
});

import {loadExportView} from "./export.js";
import {loadHomeStatus} from "./home.js";
import {loadPreview} from "./preview.js";
import {loadProcessingView} from "./processing.js";
import {loadVisualisation} from "./visualisation.js";
import {hideGlobalNotice, showGlobalNotice} from "../shared/notice.js";

export function initNavigation() {
  const legacyGo = window.go.bind(window);
  const legacyGoHome = window.goHome.bind(window);
  const legacyStartProject = window.startProject.bind(window);
  const legacyToggleDark = window.toggleDark.bind(window);
  const legacyToggleFS = window.toggleFS.bind(window);

  window.goHome = () => legacyGoHome();
  window.startProject = () => legacyStartProject();
  window.toggleDark = () => legacyToggleDark();
  window.toggleFS = () => legacyToggleFS();

  window.go = async (element) => {
    const target = element?.dataset?.s;
    const response = legacyGo(element);
    try {
      hideGlobalNotice();
      if (target === "home") {
        await loadHomeStatus();
      } else if (target === "preview") {
        await loadPreview();
      } else if (target === "processing") {
        await loadProcessingView();
      } else if (target === "visualisation") {
        await loadVisualisation();
      } else if (target === "export") {
        await loadExportView();
      }
    } catch (error) {
      console.error(error);
      showGlobalNotice(error.message || "That screen could not load.");
    }
    return response;
  };
}

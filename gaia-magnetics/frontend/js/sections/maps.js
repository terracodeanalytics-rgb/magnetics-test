import {fetchMapsKey} from "../api.js";
import {appState, setMapsApiKey} from "../state.js";
import {loadScript} from "../shared/loaders.js";

let mapsPromise = null;

function getBounds(points) {
  const bounds = new google.maps.LatLngBounds();
  points.forEach((point) => bounds.extend({lat: Number(point.latitude), lng: Number(point.longitude)}));
  return bounds;
}

export async function ensureGoogleMaps() {
  if (window.google?.maps) {
    return window.google.maps;
  }
  if (!mapsPromise) {
    mapsPromise = (async () => {
      const payload = appState.mapsApiKey ? {apiKey: appState.mapsApiKey} : await fetchMapsKey();
      if (!payload?.apiKey) {
        throw new Error("Google Maps API key is not configured.");
      }
      setMapsApiKey(payload.apiKey);
      const src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(payload.apiKey)}&libraries=visualization`;
      await loadScript(src);
      return window.google.maps;
    })();
  }
  return mapsPromise;
}

export async function renderStationMap(container, points, {weighted = false, zoom = 10} = {}) {
  if (!container) {
    return null;
  }
  const maps = await ensureGoogleMaps();
  const validPoints = (points || []).filter((point) => Number.isFinite(Number(point.latitude)) && Number.isFinite(Number(point.longitude)));
  const map = new maps.Map(container, {
    mapTypeId: "terrain",
    streetViewControl: false,
    fullscreenControl: false,
    mapTypeControl: true,
    gestureHandling: "greedy",
    center: validPoints[0] ? {lat: Number(validPoints[0].latitude), lng: Number(validPoints[0].longitude)} : {lat: 0, lng: 0},
    zoom,
  });
  if (!validPoints.length) {
    return map;
  }

  map.fitBounds(getBounds(validPoints));
  validPoints.slice(0, 600).forEach((point) => {
    new maps.Marker({
      map,
      position: {lat: Number(point.latitude), lng: Number(point.longitude)},
      icon: {
        path: maps.SymbolPath.CIRCLE,
        scale: 4,
        fillColor: "#2daa52",
        fillOpacity: 0.8,
        strokeColor: "#114d23",
        strokeWeight: 1,
      },
      title: `${Number(point.magnetic || 0).toFixed(2)} nT`,
    });
  });

  if (weighted && maps.visualization?.HeatmapLayer) {
    const heatmap = new maps.visualization.HeatmapLayer({
      map,
      radius: 24,
      opacity: 0.65,
      data: validPoints.slice(0, 1500).map((point) => ({
        location: new maps.LatLng(Number(point.latitude), Number(point.longitude)),
        weight: Math.abs(Number(point.magnetic || 1)),
      })),
    });
    heatmap.setMap(map);
  }
  return map;
}

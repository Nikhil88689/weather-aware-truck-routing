import type { ExpressionSpecification, GeoJSONSource, Map as MapLibre } from "maplibre-gl";

import type { PlanResponse, Route } from "../../api/types";
import { LEVEL_COLOR, ROUTE_COLORS } from "../../lib/risk";

export const SRC = { routes: "routes", risk: "risk", checkpoints: "checkpoints", heat: "heat" } as const;

const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

const levelColorExpr = [
  "match",
  ["get", "level"],
  ...Object.entries(LEVEL_COLOR).flatMap(([k, v]) => [k, v]),
  "#64748b",
] as unknown as ExpressionSpecification;

/** First basemap label layer: our lines go beneath it so place names stay readable. */
function firstSymbolLayer(map: MapLibre): string | undefined {
  return map.getStyle().layers?.find((l) => l.type === "symbol")?.id;
}

export function addTripLayers(map: MapLibre): void {
  const beforeLabels = firstSymbolLayer(map);
  map.addSource(SRC.routes, { type: "geojson", data: EMPTY });
  map.addSource(SRC.risk, { type: "geojson", data: EMPTY, lineMetrics: false });
  map.addSource(SRC.checkpoints, { type: "geojson", data: EMPTY });

  map.addLayer(
    {
      id: "routes-casing",
      type: "line",
      source: SRC.routes,
      layout: { "line-cap": "round", "line-join": "round", "line-sort-key": ["get", "sort"] },
      paint: {
        "line-color": ["case", ["get", "selected"], ["get", "color"], "#020617"],
        "line-width": ["interpolate", ["linear"], ["zoom"], 3, ["case", ["get", "selected"], 9, 5], 10, ["case", ["get", "selected"], 16, 9]],
        "line-opacity": ["case", ["get", "selected"], 0.35, 0.8],
        "line-blur": ["case", ["get", "selected"], 2, 0],
      },
    },
    beforeLabels,
  );
  map.addLayer(
    {
      id: "routes-line",
      type: "line",
      source: SRC.routes,
      layout: { "line-cap": "round", "line-join": "round", "line-sort-key": ["get", "sort"] },
      paint: {
        "line-color": ["get", "color"],
        "line-width": ["interpolate", ["linear"], ["zoom"], 3, ["case", ["get", "selected"], 4, 2.5], 10, ["case", ["get", "selected"], 8, 5]],
        "line-opacity": ["case", ["get", "selected"], 1, 0.6],
      },
    },
    beforeLabels,
  );
  map.addLayer(
    {
      id: "risk-line",
      type: "line",
      source: SRC.risk,
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": levelColorExpr,
        "line-width": ["interpolate", ["linear"], ["zoom"], 3, 3.5, 10, 7],
      },
    },
    beforeLabels,
  );
  // Wide invisible line so routes are easy to click.
  map.addLayer({
    id: "routes-hit",
    type: "line",
    source: SRC.routes,
    paint: { "line-color": "#000", "line-opacity": 0, "line-width": 18 },
  });
  map.addLayer({
    id: "checkpoints",
    type: "circle",
    source: SRC.checkpoints,
    paint: {
      "circle-color": levelColorExpr,
      "circle-radius": [
        "interpolate",
        ["linear"],
        ["zoom"],
        3,
        ["case", ["boolean", ["feature-state", "hover"], false], 7, ["get", "radius"]],
        10,
        ["case", ["boolean", ["feature-state", "hover"], false], 11, ["*", ["get", "radius"], 1.8]],
      ],
      "circle-stroke-color": ["case", ["boolean", ["feature-state", "hover"], false], "#ffffff", "#020617"],
      "circle-stroke-width": ["case", ["boolean", ["feature-state", "hover"], false], 2.5, 1.25],
      "circle-opacity": ["get", "opacity"],
      "circle-stroke-opacity": ["get", "opacity"],
    },
  });
}

export const checkpointFeatureId = (routeIndex: number, cpIndex: number) => routeIndex * 100_000 + cpIndex;

export function updateTripData(map: MapLibre, plan: PlanResponse | null, selectedId: string | null, allCheckpoints: boolean): void {
  const routes = plan?.routes ?? [];
  const selected = routes.find((r) => r.id === selectedId) ?? null;

  const routeFeatures: GeoJSON.Feature[] = routes.map((r) => ({
    type: "Feature",
    properties: { id: r.id, color: ROUTE_COLORS[r.id] ?? "#94a3b8", selected: r.id === selectedId, sort: r.id === selectedId ? 10 : 0 },
    geometry: { type: "LineString", coordinates: r.path.map(([lon, lat]) => [lon, lat]) },
  }));

  const riskFeatures: GeoJSON.Feature[] = (selected?.risk_segments ?? []).map((s) => ({
    type: "Feature",
    properties: { level: s.level },
    geometry: { type: "LineString", coordinates: s.coords },
  }));

  const cpFeatures: GeoJSON.Feature[] = [];
  routes.forEach((r, ri) => {
    const isSelected = r.id === selectedId;
    if (!isSelected && !allCheckpoints) return;
    r.checkpoints.forEach((cp) =>
      cpFeatures.push({
        type: "Feature",
        id: checkpointFeatureId(ri, cp.index),
        properties: {
          routeId: r.id,
          index: cp.index,
          level: cp.risk?.level ?? "unknown",
          radius: isSelected ? 4.5 : 3,
          opacity: isSelected ? 1 : 0.7,
        },
        geometry: { type: "Point", coordinates: [cp.lon, cp.lat] },
      }),
    );
  });
  // Selected route's checkpoints last so they draw on top.
  cpFeatures.sort((a, b) => Number(a.properties?.routeId === selectedId) - Number(b.properties?.routeId === selectedId));

  (map.getSource(SRC.routes) as GeoJSONSource).setData({ type: "FeatureCollection", features: routeFeatures });
  (map.getSource(SRC.risk) as GeoJSONSource).setData({ type: "FeatureCollection", features: riskFeatures });
  (map.getSource(SRC.checkpoints) as GeoJSONSource).setData({ type: "FeatureCollection", features: cpFeatures });
}

export function routeBounds(routes: Route[]): [[number, number], [number, number]] | null {
  let w = Infinity,
    s = Infinity,
    e = -Infinity,
    n = -Infinity;
  for (const r of routes)
    for (const [lon, lat] of r.path) {
      if (lon < w) w = lon;
      if (lon > e) e = lon;
      if (lat < s) s = lat;
      if (lat > n) n = lat;
    }
  return Number.isFinite(w) ? [[w, s], [e, n]] : null;
}

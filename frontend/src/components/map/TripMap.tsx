import maplibregl, { type CanvasSource, type MapGeoJSONFeature } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useMemo, useRef, useState } from "react";

import { formatDayTime } from "../../lib/format";
import { HeatmapPainter } from "../../lib/heatmapPainter";
import { ROUTE_COLORS } from "../../lib/risk";
import { positionAt } from "../../lib/track";
import { heatFrameOffsetH, useTrip } from "../../store/tripStore";
import { addTripLayers, checkpointFeatureId, routeBounds, SRC, updateTripData } from "./layers";
import { checkpointHtml, readingHtml } from "./popupHtml";

const STYLE_URL = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json";
const FIT_PADDING = { top: 60, bottom: 170, left: 60, right: 60 };

function markerEl(className: string, html = ""): HTMLDivElement {
  const el = document.createElement("div");
  el.className = className;
  el.innerHTML = html;
  return el;
}

export function TripMap() {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);

  const plan = useTrip((s) => s.plan);
  const selectedRouteId = useTrip((s) => s.selectedRouteId);
  const showAll = useTrip((s) => s.showAllCheckpoints);
  const hovered = useTrip((s) => s.hoveredCheckpoint);
  const focus = useTrip((s) => s.focusCheckpoint);
  const heatmap = useTrip((s) => s.heatmap);
  const meta = useTrip((s) => s.meta);
  const hour = useTrip((s) => s.hour);
  const heatMetric = useTrip((s) => s.heatMetric);
  const showHeatmap = useTrip((s) => s.showHeatmap);

  // Refs read by long-lived map event handlers.
  const planRef = useRef(plan);
  planRef.current = plan;
  const hourRef = useRef(hour);
  hourRef.current = hour;

  // ---------------------------------------------------------------- init
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: STYLE_URL,
      center: [-96, 38.5],
      zoom: 3.6,
      minZoom: 2,
      maxZoom: 14,
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
      keyboard: false, // arrow keys drive the forecast timeline instead of panning
      fadeDuration: 0,
      attributionControl: { compact: true },
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-right");
    mapRef.current = map;

    const hoverPopup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "map-popup", maxWidth: "300px" });
    let hoverId: number | null = null;
    const clearHover = () => {
      if (hoverId != null) map.setFeatureState({ source: SRC.checkpoints, id: hoverId }, { hover: false });
      hoverId = null;
    };

    map.on("load", () => {
      addTripLayers(map);
      setReady(true);
    });

    map.on("mousemove", (e) => {
      const features = map.getLayer("checkpoints") ? map.queryRenderedFeatures(e.point, { layers: ["checkpoints"] }) : [];
      const cp = features[0] as MapGeoJSONFeature | undefined;
      const current = planRef.current;
      if (cp && current) {
        map.getCanvas().style.cursor = "pointer";
        const route = current.routes.find((r) => r.id === cp.properties.routeId);
        const checkpoint = route?.checkpoints[cp.properties.index];
        if (route && checkpoint) {
          if (hoverId !== cp.id) {
            clearHover();
            hoverId = cp.id as number;
            map.setFeatureState({ source: SRC.checkpoints, id: hoverId }, { hover: true });
            useTrip.getState().hoverCheckpoint({ routeId: route.id, index: checkpoint.index });
          }
          hoverPopup.setLngLat([checkpoint.lon, checkpoint.lat]).setHTML(checkpointHtml(route, checkpoint)).addTo(map);
        }
        return;
      }
      if (hoverId != null) {
        clearHover();
        useTrip.getState().hoverCheckpoint(null);
      }
      const onRoute = map.getLayer("routes-hit") && map.queryRenderedFeatures(e.point, { layers: ["routes-hit"] }).length > 0;
      map.getCanvas().style.cursor = onRoute ? "pointer" : "";

      // Heatmap read-out under the cursor.
      const painter = painterRef.current;
      const state = useTrip.getState();
      const frame = state.plan ? hourRef.current + heatFrameOffsetH(state.plan) : hourRef.current;
      const reading = painter && state.showHeatmap ? painter.readingAt(e.lngLat.lng, e.lngLat.lat, frame) : null;
      if (reading && state.heatmap) {
        const when = new Date(new Date(state.heatmap.start).getTime() + Math.round(frame) * 3600_000);
        hoverPopup.setLngLat(e.lngLat).setHTML(readingHtml(reading, `Forecast · ${formatDayTime(when)}`)).addTo(map);
      } else {
        hoverPopup.remove();
      }
    });
    map.getCanvas().addEventListener("mouseleave", () => {
      hoverPopup.remove();
      clearHover();
    });

    map.on("click", (e) => {
      const cp = map.getLayer("checkpoints") ? map.queryRenderedFeatures(e.point, { layers: ["checkpoints"] })[0] : undefined;
      if (cp) {
        useTrip.getState().focusOn(cp.properties.routeId, cp.properties.index);
        return;
      }
      const route = map.getLayer("routes-hit") ? map.queryRenderedFeatures(e.point, { layers: ["routes-hit"] })[0] : undefined;
      if (route) useTrip.getState().selectRoute(route.properties.id);
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // ------------------------------------------------- routes, risk, checkpoints
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    updateTripData(map, plan, selectedRouteId, showAll);
  }, [ready, plan, selectedRouteId, showAll]);

  // Fit to a new plan.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !plan) return;
    const bounds = routeBounds(plan.routes);
    if (bounds) map.fitBounds(bounds, { padding: FIT_PADDING, duration: 900, maxZoom: 9 });
  }, [ready, plan]);

  // Origin / destination pins.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !plan) return;
    const { origin, destination } = plan.request;
    const pins = [
      new maplibregl.Marker({ element: markerEl("pin pin-origin", "<span></span>"), anchor: "bottom" }).setLngLat([origin.lon, origin.lat]),
      new maplibregl.Marker({ element: markerEl("pin pin-dest", "<span></span>"), anchor: "bottom" }).setLngLat([destination.lon, destination.lat]),
    ];
    pins.forEach((p) => p.addTo(map));
    return () => pins.forEach((p) => p.remove());
  }, [ready, plan]);

  // HOS stop markers for the selected route.
  useEffect(() => {
    const map = mapRef.current;
    const route = plan?.routes.find((r) => r.id === selectedRouteId);
    if (!ready || !map || !route) return;
    const markers = route.stops.map((s) =>
      new maplibregl.Marker({ element: markerEl(`stop stop-${s.kind}`, s.kind === "rest" ? "Z" : "P") })
        .setLngLat([s.lon, s.lat])
        .setPopup(
          new maplibregl.Popup({ offset: 10, className: "map-popup", closeButton: false }).setHTML(
            `<div class="pp pp-small"><div class="pp-title">${s.label}</div><div class="pp-eta">${formatDayTime(s.start)} → ${formatDayTime(s.end)}</div><div class="pp-desc">Mile ${Math.round(s.mile)} · FMCSA hours-of-service</div></div>`,
          ),
        )
        .addTo(map),
    );
    return () => markers.forEach((m) => m.remove());
  }, [ready, plan, selectedRouteId]);

  // Hover sync from the checkpoint list.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !plan || !hovered) return;
    const ri = plan.routes.findIndex((r) => r.id === hovered.routeId);
    if (ri < 0) return;
    const id = checkpointFeatureId(ri, hovered.index);
    map.setFeatureState({ source: SRC.checkpoints, id }, { hover: true });
    return () => {
      if (map.getSource(SRC.checkpoints)) map.setFeatureState({ source: SRC.checkpoints, id }, { hover: false });
    };
  }, [ready, plan, hovered]);

  // Fly to a checkpoint picked in the list and pin its details.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !plan || !focus) return;
    const route = plan.routes.find((r) => r.id === focus.routeId);
    const cp = route?.checkpoints[focus.index];
    if (!route || !cp) return;
    map.flyTo({ center: [cp.lon, cp.lat], zoom: Math.max(map.getZoom(), 7), duration: 800, padding: FIT_PADDING });
    const popup = new maplibregl.Popup({ offset: 12, className: "map-popup", maxWidth: "300px" })
      .setLngLat([cp.lon, cp.lat])
      .setHTML(checkpointHtml(route, cp))
      .addTo(map);
    return () => {
      popup.remove();
    };
  }, [ready, plan, focus]);

  // ------------------------------------------------------------------ heatmap
  const painter = useMemo(() => (heatmap ? new HeatmapPainter(heatmap, meta?.risk_rules.bands ?? {}) : null), [heatmap, meta]);
  const painterRef = useRef<HeatmapPainter | null>(null);
  painterRef.current = painter;

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    if (map.getLayer("heat")) map.removeLayer("heat");
    if (map.getSource(SRC.heat)) map.removeSource(SRC.heat);
    if (!painter) return;
    const state = useTrip.getState();
    painter.paint(state.hour + (state.plan ? heatFrameOffsetH(state.plan) : 0), state.heatMetric);
    // A canvas source uploads the canvas straight into a GPU texture: no PNG encode/decode per frame.
    map.addSource(SRC.heat, { type: "canvas", canvas: painter.canvas, coordinates: painter.coordinates, animate: false });
    map.addLayer(
      {
        id: "heat",
        type: "raster",
        source: SRC.heat,
        paint: { "raster-resampling": "linear", "raster-fade-duration": 0, "raster-opacity": 0.9 },
        layout: { visibility: useTrip.getState().showHeatmap ? "visible" : "none" },
      },
      "routes-casing",
    );
  }, [ready, painter]);

  // Repaint on hour/metric change — the hot path while scrubbing or playing.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !painter || !showHeatmap || !plan) return;
    const source = map.getSource(SRC.heat) as CanvasSource | undefined;
    if (!source) return;
    painter.paint(hour + heatFrameOffsetH(plan), heatMetric);
    // Re-upload the texture on the next frame only, then go static again (no continuous redraw).
    source.play();
    map.once("render", () => source.pause());
  }, [ready, painter, plan, hour, heatMetric, showHeatmap]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !map.getLayer("heat")) return;
    map.setLayoutProperty("heat", "visibility", showHeatmap ? "visible" : "none");
  }, [ready, painter, showHeatmap]);

  // ------------------------------------------------------- trucks at slider time
  const truckMarkers = useRef<Map<string, { marker: maplibregl.Marker; el: HTMLDivElement }>>(new Map());
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !plan) return;
    const markers = truckMarkers.current;
    plan.routes.forEach((r) => {
      const el = markerEl("truck", `<span>${r.id}</span>`);
      el.style.setProperty("--c", ROUTE_COLORS[r.id] ?? "#94a3b8");
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        useTrip.getState().selectRoute(r.id);
      });
      markers.set(r.id, { marker: new maplibregl.Marker({ element: el }).setLngLat([r.path[0][0], r.path[0][1]]).addTo(map), el });
    });
    return () => {
      markers.forEach(({ marker }) => marker.remove());
      markers.clear();
    };
  }, [ready, plan]);

  useEffect(() => {
    if (!plan) return;
    const elapsed = hour * 3600;
    plan.routes.forEach((r) => {
      const entry = truckMarkers.current.get(r.id);
      if (!entry) return;
      const pos = positionAt(r, elapsed);
      entry.marker.setLngLat([pos.lon, pos.lat]);
      entry.el.dataset.state = pos.state;
      entry.el.classList.toggle("selected", r.id === selectedRouteId);
      entry.el.title = `${r.name} · ${pos.state}`;
    });
  }, [plan, hour, selectedRouteId, ready]);

  return <div ref={container} className="map" aria-label="Route map" />;
}

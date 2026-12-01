import { create } from "zustand";

import { api, describeError } from "../api/client";
import type { HeatmapResponse, Meta, Place, PlanResponse } from "../api/types";
import { nextQuarterHour, toLocalInputValue } from "../lib/format";
import type { HeatMetric } from "../lib/heatmapPainter";
import { thinPath } from "../lib/track";

type Status = "idle" | "loading" | "ready" | "error";

export interface TripForm {
  origin: Place | null;
  destination: Place | null;
  departureLocal: string;
  loadLb: number;
  intervalMi: number;
  applyHos: boolean;
  simulateStorm: boolean;
}

interface TripState {
  meta: Meta | null;
  form: TripForm;
  plan: PlanResponse | null;
  planStatus: Status;
  planError: string | null;
  heatmap: HeatmapResponse | null;
  heatmapStatus: Status;
  heatmapError: string | null;

  selectedRouteId: string | null;
  hoveredCheckpoint: { routeId: string; index: number } | null;
  focusCheckpoint: { routeId: string; index: number; nonce: number } | null;

  /** Hours after departure (0–48). Fractional while scrubbing/animating. */
  hour: number;
  playing: boolean;
  heatMetric: HeatMetric;
  showHeatmap: boolean;
  showAllCheckpoints: boolean;

  loadMeta: () => Promise<void>;
  setForm: (patch: Partial<TripForm>) => void;
  swapPlaces: () => void;
  submit: () => Promise<void>;
  retryHeatmap: () => void;
  selectRoute: (id: string) => void;
  hoverCheckpoint: (value: TripState["hoveredCheckpoint"]) => void;
  focusOn: (routeId: string, index: number) => void;
  setHour: (hour: number) => void;
  setPlaying: (playing: boolean) => void;
  setHeatMetric: (metric: HeatMetric) => void;
  toggleHeatmap: () => void;
  toggleAllCheckpoints: () => void;
}

let planAbort: AbortController | null = null;
let heatAbort: AbortController | null = null;

export const useTrip = create<TripState>((set, get) => ({
  meta: null,
  form: {
    origin: null,
    destination: null,
    departureLocal: toLocalInputValue(nextQuarterHour()),
    loadLb: 38_000,
    intervalMi: 25,
    applyHos: true,
    simulateStorm: false,
  },
  plan: null,
  planStatus: "idle",
  planError: null,
  heatmap: null,
  heatmapStatus: "idle",
  heatmapError: null,
  selectedRouteId: null,
  hoveredCheckpoint: null,
  focusCheckpoint: null,
  hour: 0,
  playing: false,
  heatMetric: "risk",
  showHeatmap: true,
  showAllCheckpoints: false,

  loadMeta: async () => {
    try {
      set({ meta: await api.meta() });
    } catch {
      /* the app still works without meta; legends fall back to built-in labels */
    }
  },

  setForm: (patch) => set((s) => ({ form: { ...s.form, ...patch } })),

  swapPlaces: () => set((s) => ({ form: { ...s.form, origin: s.form.destination, destination: s.form.origin } })),

  submit: async () => {
    const { form } = get();
    if (!form.origin || !form.destination) {
      set({ planStatus: "error", planError: "Choose an origin and a destination from the suggestions." });
      return;
    }
    planAbort?.abort();
    heatAbort?.abort();
    planAbort = new AbortController();
    set({ planStatus: "loading", planError: null, playing: false });
    try {
      const plan = await api.plan(
        {
          origin: form.origin,
          destination: form.destination,
          departure: new Date(form.departureLocal).toISOString(),
          load_lb: form.loadLb,
          interval_mi: form.intervalMi,
          apply_hos: form.applyHos,
          simulate_storm: form.simulateStorm,
        },
        planAbort.signal,
      );
      set({
        plan,
        planStatus: "ready",
        selectedRouteId: plan.recommendation.route_id,
        hoveredCheckpoint: null,
        heatmap: null,
        hour: 0,
      });
      loadHeatmap(plan);
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      set({ planStatus: "error", planError: describeError(err) });
    }
  },

  retryHeatmap: () => {
    const plan = get().plan;
    if (plan) loadHeatmap(plan);
  },

  selectRoute: (id) => set({ selectedRouteId: id }),
  hoverCheckpoint: (value) => set({ hoveredCheckpoint: value }),
  focusOn: (routeId, index) => set({ focusCheckpoint: { routeId, index, nonce: Date.now() }, selectedRouteId: routeId }),
  setHour: (hour) => set({ hour }),
  setPlaying: (playing) => set({ playing }),
  setHeatMetric: (heatMetric) => set({ heatMetric }),
  toggleHeatmap: () => set((s) => ({ showHeatmap: !s.showHeatmap })),
  toggleAllCheckpoints: () => set((s) => ({ showAllCheckpoints: !s.showAllCheckpoints })),
}));

function loadHeatmap(plan: PlanResponse) {
  heatAbort?.abort();
  heatAbort = new AbortController();
  useTrip.setState({ heatmapStatus: "loading", heatmapError: null });
  api
    .heatmap(
      { routes: plan.routes.map((r) => thinPath(r)), departure: plan.request.departure, load_lb: plan.request.load_lb, scenario: plan.scenario },
      heatAbort.signal,
    )
    .then((heatmap) => useTrip.setState({ heatmap, heatmapStatus: "ready" }))
    .catch((err) => {
      if ((err as Error).name === "AbortError") return;
      useTrip.setState({ heatmapStatus: "error", heatmapError: describeError(err) });
    });
}

/**
 * Hours between heatmap frame 0 (departure floored to the UTC hour, as the backend does)
 * and departure. Slider hour h maps to heatmap frame h + this offset.
 */
export function heatFrameOffsetH(plan: PlanResponse): number {
  const dep = new Date(plan.request.departure);
  return dep.getUTCMinutes() / 60 + dep.getUTCSeconds() / 3600;
}

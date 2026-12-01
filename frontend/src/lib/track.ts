import type { Route } from "../api/types";

export type TruckState = "waiting" | "driving" | "resting" | "arrived";

export interface TruckPosition {
  lon: number;
  lat: number;
  state: TruckState;
  /** Fraction of the trip distance covered (0–1), for progress indicators. */
  progress: number;
}

/**
 * Where the truck is `elapsed` seconds after departure. The path carries elapsed time
 * per vertex (with stops as zero-distance, non-zero-time pairs), so this is one binary
 * search + linear interpolation — cheap enough to run every animation frame.
 */
export function positionAt(route: Route, elapsed: number): TruckPosition {
  const path = route.path;
  const last = path[path.length - 1];
  if (elapsed <= 0) return { lon: path[0][0], lat: path[0][1], state: "waiting", progress: 0 };
  if (elapsed >= last[2]) return { lon: last[0], lat: last[1], state: "arrived", progress: 1 };

  let lo = 0;
  let hi = path.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (path[mid][2] <= elapsed) lo = mid;
    else hi = mid;
  }
  const a = path[lo];
  const b = path[hi];
  const span = b[2] - a[2];
  const t = span > 0 ? (elapsed - a[2]) / span : 0;
  const resting = a[0] === b[0] && a[1] === b[1] && span > 60;
  const cum = cumulativeDistance(route);
  return {
    lon: a[0] + (b[0] - a[0]) * t,
    lat: a[1] + (b[1] - a[1]) * t,
    state: resting ? "resting" : "driving",
    progress: (cum[lo] + (cum[hi] - cum[lo]) * t) / cum[cum.length - 1],
  };
}

const distanceCache = new WeakMap<Route, Float64Array>();

/** Cumulative (equirectangular) distance along the path — only ratios are used, so units don't matter. */
function cumulativeDistance(route: Route): Float64Array {
  let cum = distanceCache.get(route);
  if (cum) return cum;
  const path = route.path;
  cum = new Float64Array(path.length);
  for (let i = 1; i < path.length; i++) {
    const k = Math.cos((((path[i][1] + path[i - 1][1]) / 2) * Math.PI) / 180);
    cum[i] = cum[i - 1] + Math.hypot((path[i][0] - path[i - 1][0]) * k, path[i][1] - path[i - 1][1]);
  }
  distanceCache.set(route, cum);
  return cum;
}

/** Thin a path to at most `max` points for the heatmap request (corridor only needs the shape). */
export function thinPath(route: Route, max = 400): [number, number][] {
  const step = Math.max(1, Math.ceil(route.path.length / max));
  const out: [number, number][] = [];
  for (let i = 0; i < route.path.length; i += step) out.push([route.path[i][0], route.path[i][1]]);
  const last = route.path[route.path.length - 1];
  out.push([last[0], last[1]]);
  return out;
}

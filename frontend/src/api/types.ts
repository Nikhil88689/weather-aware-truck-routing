/** Types mirroring the Django API responses (see backend/trips/services/trip_planner.py). */

export type LevelKey = "low" | "moderate" | "high" | "severe" | "no_travel";
export type SegmentLevel = LevelKey | "unknown";

export interface Place {
  lat: number;
  lon: number;
  name: string;
  short?: string;
}

export interface Weather {
  temperature_f: number | null;
  wind_mph: number;
  gust_mph: number | null;
  rain_in_hr: number;
  snow_in_hr: number;
  weather_code: number | null;
  visibility_mi: number | null;
  description: string;
}

export interface Risk {
  level: LevelKey;
  label: string;
  score: number;
  by_condition: { wind: LevelKey; rain: LevelKey; snow: LevelKey };
  load_adjusted: boolean;
  reasons: string[];
}

export interface Checkpoint {
  index: number;
  mile: number;
  lat: number;
  lon: number;
  eta: string;
  elapsed_s: number;
  covers: [number, number];
  weather: Weather | null;
  risk: Risk | null;
}

export interface Stop {
  kind: "break" | "rest";
  label: string;
  mile: number;
  lat: number;
  lon: number;
  start: string;
  end: string;
  duration_s: number;
}

export interface RiskSegment {
  level: SegmentLevel;
  from_mi: number;
  to_mi: number;
  coords: [number, number][];
}

export interface RouteSummary {
  miles_by_level: Record<LevelKey, number>;
  unknown_mi: number;
  no_travel_mi: number;
  severe_mi: number;
  high_mi: number;
  avg_risk: number;
  max_level: LevelKey;
  checkpoint_count: number;
  rank: number;
}

export interface Route {
  id: string;
  name: string;
  via: string;
  provider: string;
  distance_mi: number;
  drive_s: number;
  rest_s: number;
  total_s: number;
  departure: string;
  arrival: string;
  /** [lon, lat, seconds since departure] — stops appear as two vertices (arrive, leave). */
  path: [number, number, number][];
  risk_segments: RiskSegment[];
  checkpoints: Checkpoint[];
  stops: Stop[];
  summary: RouteSummary;
}

export interface Recommendation {
  route_id: string;
  verdict: "clear" | "tradeoff" | "caution" | "no_travel";
  headline: string;
  comparisons: { route_id: string; criterion: string; text: string }[];
}

export interface PlanRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: number;
  apply_hos: boolean;
  simulate_storm: boolean;
}

export interface StormScenario {
  kind: "storm";
  lat: number;
  lon: number;
  peak_time: string;
}

export interface PlanResponse {
  request: PlanRequest & { origin: Place; destination: Place };
  recommendation: Recommendation;
  routes: Route[];
  notes: string[];
  scenario: StormScenario | null;
}

export type HeatSeries = "risk" | "wind" | "gust" | "rain" | "snow";

export interface HeatmapResponse {
  start: string;
  hours: number;
  grid: {
    nx: number;
    ny: number;
    step_deg: number;
    bounds: { west: number; east: number; north: number; south: number };
  };
  /** [i, j, lat, lon] — i = column (west→east), j = row (north→south). */
  cells: [number, number, number, number][];
  series: Record<HeatSeries, (number | null)[][]>;
}

export interface Bands {
  condition: "wind" | "rain" | "snow";
  unit: string;
  moderate: number;
  high: number;
  severe: number;
  no_travel: number;
  no_travel_inclusive: boolean;
}

export interface Meta {
  risk_rules: {
    levels: { key: LevelKey; label: string; score: number }[];
    bands: Record<"wind" | "rain" | "snow", Bands>;
    load_rules: { wind_min_mph: number; wind_max_mph_exclusive: number; load_over_lb: number; level: LevelKey }[];
  };
  intervals_mi: number[];
  max_load_lb: number;
  tare_lb: number;
  heatmap_hours: number;
}

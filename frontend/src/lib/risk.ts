import type { Bands, LevelKey, SegmentLevel } from "../api/types";

export const LEVELS: { key: LevelKey; label: string; color: string }[] = [
  { key: "low", label: "Low", color: "#22c55e" },
  { key: "moderate", label: "Moderate", color: "#facc15" },
  { key: "high", label: "High", color: "#f97316" },
  { key: "severe", label: "Severe", color: "#ef4444" },
  { key: "no_travel", label: "No Travel", color: "#d946ef" },
];

export const LEVEL_COLOR: Record<SegmentLevel, string> = {
  ...(Object.fromEntries(LEVELS.map((l) => [l.key, l.color])) as Record<LevelKey, string>),
  unknown: "#64748b",
};

export const LEVEL_LABEL: Record<SegmentLevel, string> = {
  ...(Object.fromEntries(LEVELS.map((l) => [l.key, l.label])) as Record<LevelKey, string>),
  unknown: "No data",
};

/** Identity colours for routes A/B/C — chosen to stay distinct from the risk palette. */
export const ROUTE_COLORS: Record<string, string> = { A: "#38bdf8", B: "#a78bfa", C: "#e2e8f0" };

/**
 * Continuous 0–4 score for a raw value; floor(score) equals the discrete level.
 * Mirrors Bands.score() in backend/trips/services/risk.py.
 */
export function bandScore(bands: Bands, value: number): number {
  if (value <= 0) return 0;
  const noTravel = value > bands.no_travel || (bands.no_travel_inclusive && value >= bands.no_travel);
  if (noTravel) return 4;
  const stops = [0, bands.moderate, bands.high, bands.severe, bands.no_travel];
  for (let i = 1; i < stops.length; i++) {
    if (value < stops[i]) return Math.min(i - 1 + (value - stops[i - 1]) / (stops[i] - stops[i - 1]), 3.999);
  }
  return 3.999;
}

// ---------------------------------------------------------------------------
// Heatmap colour ramp: a 256-entry RGBA lookup table over score 0..4.
// Low (0–1) is a faint cool tint so calm corridors are still visible; from
// Moderate upward the ramp follows the risk palette with rising opacity.
// ---------------------------------------------------------------------------
type Stop = [score: number, rgb: [number, number, number], alpha: number];
const RAMP: Stop[] = [
  [0.0, [14, 165, 233], 0.0],
  [0.35, [14, 165, 233], 0.16],
  [0.99, [34, 197, 94], 0.34],
  [1.0, [250, 204, 21], 0.5],
  [2.0, [249, 115, 22], 0.62],
  [3.0, [239, 68, 68], 0.72],
  [3.999, [217, 70, 239], 0.78],
  [4.0, [217, 70, 239], 0.82],
];

export const LUT_SIZE = 256;
export const HEAT_LUT: Uint8ClampedArray = (() => {
  const lut = new Uint8ClampedArray(LUT_SIZE * 4);
  for (let k = 0; k < LUT_SIZE; k++) {
    const s = (k / (LUT_SIZE - 1)) * 4;
    let i = 1;
    while (i < RAMP.length - 1 && s > RAMP[i][0]) i++;
    const [s0, c0, a0] = RAMP[i - 1];
    const [s1, c1, a1] = RAMP[i];
    const t = s1 === s0 ? 0 : Math.min(1, Math.max(0, (s - s0) / (s1 - s0)));
    lut[k * 4] = c0[0] + (c1[0] - c0[0]) * t;
    lut[k * 4 + 1] = c0[1] + (c1[1] - c0[1]) * t;
    lut[k * 4 + 2] = c0[2] + (c1[2] - c0[2]) * t;
    lut[k * 4 + 3] = (a0 + (a1 - a0) * t) * 255;
  }
  return lut;
})();

/** CSS gradient matching the heatmap ramp, for the legend. */
export const HEAT_GRADIENT_CSS = `linear-gradient(90deg, ${RAMP.filter((_, i) => i > 0)
  .map(([s, [r, g, b], a]) => `rgba(${r},${g},${b},${Math.max(a, 0.25)}) ${(s / 4) * 100}%`)
  .join(", ")})`;

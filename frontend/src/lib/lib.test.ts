import { describe, expect, it } from "vitest";

import type { Bands, Route } from "../api/types";
import { formatDuration, nextQuarterHour } from "./format";
import { bandScore, HEAT_LUT, LUT_SIZE } from "./risk";
import { positionAt, thinPath } from "./track";

const WIND: Bands = { condition: "wind", unit: "mph", moderate: 25, high: 35, severe: 45, no_travel: 55, no_travel_inclusive: true };
const RAIN: Bands = { condition: "rain", unit: "in/hr", moderate: 0.1, high: 0.25, severe: 0.5, no_travel: 1.0, no_travel_inclusive: false };

describe("bandScore (mirrors backend Bands.score)", () => {
  it.each([
    [0, 0],
    [24.9, 0],
    [25, 1],
    [34.9, 1],
    [35, 2],
    [45, 3],
    [54.9, 3],
    [55, 4],
  ])("wind %s mph → level %s", (mph, level) => {
    expect(Math.floor(bandScore(WIND, mph))).toBe(level);
  });

  it("treats the rain No Travel bound as exclusive", () => {
    expect(Math.floor(bandScore(RAIN, 1.0))).toBe(3);
    expect(bandScore(RAIN, 1.01)).toBe(4);
  });

  it("is continuous inside a band", () => {
    expect(bandScore(WIND, 30)).toBeCloseTo(1.5);
  });
});

describe("heat colour ramp", () => {
  it("is transparent at zero and most opaque at No Travel", () => {
    expect(HEAT_LUT[3]).toBe(0);
    expect(HEAT_LUT[(LUT_SIZE - 1) * 4 + 3]).toBeGreaterThan(200);
  });
});

// A 100-mile straight route: 1 h driving, a 30-min stop at mile 50, then 1 h more.
const route = {
  distance_mi: 100,
  path: [
    [0, 0, 0],
    [0.5, 0, 1800],
    [0.5, 0, 3600],
    [1, 0, 5400],
  ],
  checkpoints: [
    { mile: 0, elapsed_s: 0 },
    { mile: 50, elapsed_s: 1800 },
    { mile: 100, elapsed_s: 5400 },
  ],
} as unknown as Route;

describe("positionAt", () => {
  it("waits at the origin before departure and parks at the destination after arrival", () => {
    expect(positionAt(route, -100)).toMatchObject({ lon: 0, state: "waiting", progress: 0 });
    expect(positionAt(route, 99_999)).toMatchObject({ lon: 1, state: "arrived", progress: 1 });
  });

  it("interpolates while driving", () => {
    const p = positionAt(route, 900);
    expect(p.lon).toBeCloseTo(0.25);
    expect(p.state).toBe("driving");
  });

  it("holds position during a rest stop", () => {
    const p = positionAt(route, 2700);
    expect(p.lon).toBeCloseTo(0.5);
    expect(p.state).toBe("resting");
    expect(p.progress).toBeCloseTo(0.5);
  });

  it("thins paths but keeps both ends", () => {
    const thin = thinPath(route, 2);
    expect(thin[0]).toEqual([0, 0]);
    expect(thin[thin.length - 1]).toEqual([1, 0]);
  });
});

describe("formatting", () => {
  it("formats durations compactly", () => {
    expect(formatDuration(45 * 60)).toBe("45m");
    expect(formatDuration(3 * 3600 + 5 * 60)).toBe("3h 5m");
    expect(formatDuration(28 * 3600)).toBe("1d 4h");
  });

  it("rounds departure up to the next quarter hour", () => {
    const d = nextQuarterHour(new Date(2026, 0, 1, 10, 7));
    expect([d.getHours(), d.getMinutes()]).toEqual([10, 15]);
  });
});

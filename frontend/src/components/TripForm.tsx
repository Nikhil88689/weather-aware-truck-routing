import type { FormEvent } from "react";

import type { Place } from "../api/types";
import { formatLb, nextQuarterHour, timeZoneLabel, toLocalInputValue } from "../lib/format";
import { useTrip } from "../store/tripStore";
import { PlaceInput } from "./PlaceInput";

const PRESETS: { label: string; origin: Place; destination: Place }[] = [
  {
    label: "Chicago → Denver",
    origin: { name: "Chicago, Illinois, USA", short: "Chicago", lat: 41.8781, lon: -87.6298 },
    destination: { name: "Denver, Colorado, USA", short: "Denver", lat: 39.7392, lon: -104.9903 },
  },
  {
    label: "Seattle → Boise",
    origin: { name: "Seattle, Washington, USA", short: "Seattle", lat: 47.6062, lon: -122.3321 },
    destination: { name: "Boise, Idaho, USA", short: "Boise", lat: 43.615, lon: -116.2023 },
  },
  {
    label: "Dallas → Atlanta",
    origin: { name: "Dallas, Texas, USA", short: "Dallas", lat: 32.7767, lon: -96.797 },
    destination: { name: "Atlanta, Georgia, USA", short: "Atlanta", lat: 33.749, lon: -84.388 },
  },
  {
    label: "Minneapolis → St. Louis",
    origin: { name: "Minneapolis, Minnesota, USA", short: "Minneapolis", lat: 44.9778, lon: -93.265 },
    destination: { name: "St. Louis, Missouri, USA", short: "St. Louis", lat: 38.627, lon: -90.1994 },
  },
];

const LOAD_STEPS = [10_000, 25_000, 35_000, 42_000];
const DEFAULT_INTERVALS = [10, 25, 50];

export function TripForm() {
  const form = useTrip((s) => s.form);
  const setForm = useTrip((s) => s.setForm);
  const swap = useTrip((s) => s.swapPlaces);
  const submit = useTrip((s) => s.submit);
  const status = useTrip((s) => s.planStatus);
  const error = useTrip((s) => s.planError);
  // Select the stable array (or undefined) — a fallback literal inside the selector would be a
  // new array on every call and make useSyncExternalStore re-render forever.
  const intervals = useTrip((s) => s.meta?.intervals_mi) ?? DEFAULT_INTERVALS;
  const maxLoad = useTrip((s) => s.meta?.max_load_lb ?? 80_000);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submit();
  };

  const loading = status === "loading";
  const min = toLocalInputValue(new Date(Date.now() - 60 * 60 * 1000));
  const max = toLocalInputValue(new Date(Date.now() + 7 * 24 * 3600 * 1000));

  return (
    <form className="card form" onSubmit={onSubmit} noValidate>
      <div className="places">
        <PlaceInput label="Origin" marker="origin" value={form.origin} onChange={(origin) => setForm({ origin })} placeholder="City, address or ZIP" />
        <button type="button" className="swap" onClick={swap} aria-label="Swap origin and destination" title="Swap">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden>
            <path d="M7 4v14m0 0-3-3m3 3 3-3M17 20V6m0 0-3 3m3-3 3 3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <PlaceInput label="Destination" marker="destination" value={form.destination} onChange={(destination) => setForm({ destination })} placeholder="City, address or ZIP" />
      </div>

      <div className="presets" aria-label="Example trips">
        {PRESETS.map((p) => (
          <button key={p.label} type="button" className="chip" onClick={() => setForm({ origin: p.origin, destination: p.destination })}>
            {p.label}
          </button>
        ))}
      </div>

      <div className="row">
        <div className="field grow">
          <label htmlFor="departure">
            Departure <span className="hint">{timeZoneLabel()}</span>
          </label>
          <div className="with-action">
            <input id="departure" type="datetime-local" value={form.departureLocal} min={min} max={max} onChange={(e) => setForm({ departureLocal: e.target.value })} />
            <button type="button" className="link" onClick={() => setForm({ departureLocal: toLocalInputValue(nextQuarterHour()) })}>
              Now
            </button>
          </div>
        </div>
      </div>

      <div className="field">
        <label htmlFor="load">
          Load weight <span className="value">{formatLb(form.loadLb)}</span>
        </label>
        <input
          id="load"
          type="range"
          min={0}
          max={Math.min(maxLoad, 48_000)}
          step={500}
          value={form.loadLb}
          onChange={(e) => setForm({ loadLb: Number(e.target.value) })}
          style={{ "--pct": `${(form.loadLb / Math.min(maxLoad, 48_000)) * 100}%` } as React.CSSProperties}
        />
        <div className="ticks">
          {LOAD_STEPS.map((lb) => (
            <button type="button" key={lb} className={`tick ${form.loadLb === lb ? "on" : ""}`} onClick={() => setForm({ loadLb: lb })}>
              {lb / 1000}k
            </button>
          ))}
          <span className="tick-note">{form.loadLb > 40_000 ? "Heavy: 35+ mph wind → Severe" : form.loadLb > 30_000 ? "45+ mph wind → No Travel" : "Standard wind thresholds"}</span>
        </div>
      </div>

      <div className="row">
        <div className="field">
          <span className="label">Weather every</span>
          <div className="segmented" role="radiogroup" aria-label="Weather sampling interval">
            {intervals.map((mi) => (
              <button type="button" role="radio" aria-checked={form.intervalMi === mi} key={mi} className={form.intervalMi === mi ? "on" : ""} onClick={() => setForm({ intervalMi: mi })}>
                {mi} mi
              </button>
            ))}
          </div>
        </div>
        <label className="toggle" title="Insert FMCSA 30-min breaks and 10-hr rests into ETAs">
          <input type="checkbox" checked={form.applyHos} onChange={(e) => setForm({ applyHos: e.target.checked })} />
          <span className="switch" aria-hidden />
          <span>HOS rest stops</span>
        </label>
      </div>

      <label className="toggle stress" title="Blend a synthetic storm into the live forecast to see the risk rules and trade-offs in action">
        <input type="checkbox" checked={form.simulateStorm} onChange={(e) => setForm({ simulateStorm: e.target.checked })} />
        <span className="switch" aria-hidden />
        <span>
          Stress test: simulate a storm on the route <em>demo</em>
        </span>
      </label>

      {error && status === "error" && (
        <div className="alert" role="alert">
          {error}
        </div>
      )}

      <button className="primary" type="submit" disabled={loading}>
        {loading ? (
          <>
            <span className="spinner" aria-hidden /> Planning routes…
          </>
        ) : (
          "Find safest route"
        )}
      </button>
    </form>
  );
}

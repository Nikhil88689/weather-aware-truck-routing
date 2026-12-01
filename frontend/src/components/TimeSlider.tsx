import { useEffect, useMemo, useRef } from "react";

import { formatDayTime } from "../lib/format";
import type { HeatMetric } from "../lib/heatmapPainter";
import { HEAT_GRADIENT_CSS } from "../lib/risk";
import { useTrip } from "../store/tripStore";

const METRICS: { key: HeatMetric; label: string }[] = [
  { key: "risk", label: "Risk" },
  { key: "wind", label: "Wind" },
  { key: "rain", label: "Rain" },
  { key: "snow", label: "Snow" },
];
const HOURS_PER_SECOND = 4; // playback speed: 48 h in 12 s

export function TimeSlider() {
  const plan = useTrip((s) => s.plan);
  const status = useTrip((s) => s.heatmapStatus);
  const error = useTrip((s) => s.heatmapError);
  const retry = useTrip((s) => s.retryHeatmap);
  const hour = useTrip((s) => s.hour);
  const setHour = useTrip((s) => s.setHour);
  const playing = useTrip((s) => s.playing);
  const setPlaying = useTrip((s) => s.setPlaying);
  const metric = useTrip((s) => s.heatMetric);
  const setMetric = useTrip((s) => s.setHeatMetric);
  const showHeatmap = useTrip((s) => s.showHeatmap);
  const toggleHeatmap = useTrip((s) => s.toggleHeatmap);
  const maxHour = 48;

  // Playback loop: advance by wall-clock time so speed is independent of frame rate.
  const raf = useRef(0);
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      const next = useTrip.getState().hour + dt * HOURS_PER_SECOND;
      if (next >= maxHour) {
        setHour(maxHour);
        setPlaying(false);
        return;
      }
      setHour(next);
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, maxHour, setHour, setPlaying]);

  // Keyboard: space toggles playback, ←/→ step one hour (when not typing in a field).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (!plan || ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(target.tagName)) return;
      if (e.key === " ") {
        e.preventDefault();
        setPlaying(!useTrip.getState().playing);
      } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        setPlaying(false);
        const h = Math.round(useTrip.getState().hour) + (e.key === "ArrowRight" ? 1 : -1);
        setHour(Math.max(0, Math.min(maxHour, h)));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [plan, maxHour, setHour, setPlaying]);

  const start = useMemo(() => (plan ? new Date(plan.request.departure) : null), [plan]);
  const arrivalMarks = useMemo(() => {
    if (!plan || !start) return [];
    return plan.routes
      .map((r) => ({ id: r.id, h: (new Date(r.arrival).getTime() - start.getTime()) / 3600_000 }))
      .filter((m) => m.h >= 0 && m.h <= maxHour);
  }, [plan, start, maxHour]);

  if (!plan) return null;
  const current = start ? new Date(start.getTime() + hour * 3600_000) : null;

  return (
    <div className="time-panel" role="group" aria-label="Forecast time">
      <div className="tp-top">
        <button type="button" className="play" onClick={() => setPlaying(!playing)} aria-label={playing ? "Pause" : "Play forecast"} disabled={status !== "ready"}>
          {playing ? (
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
              <rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor" />
              <rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
              <path d="M7 5v14l12-7z" fill="currentColor" />
            </svg>
          )}
        </button>
        <div className="tp-time">
          <b>{current ? formatDayTime(current) : "—"}</b>
          <span>
            {hour < 0.01 ? "departure" : `departure +${Math.floor(hour)}h${Math.round((hour % 1) * 60) ? ` ${Math.round((hour % 1) * 60)}m` : ""}`}
          </span>
        </div>
        {plan.scenario && <span className="sim-badge" title="A synthetic storm is blended into the live forecast">Simulated storm</span>}
        <div className="segmented small" role="radiogroup" aria-label="Heatmap layer">
          {METRICS.map((m) => (
            <button type="button" role="radio" aria-checked={metric === m.key} key={m.key} className={metric === m.key ? "on" : ""} onClick={() => setMetric(m.key)}>
              {m.label}
            </button>
          ))}
        </div>
        <label className="toggle small">
          <input type="checkbox" checked={showHeatmap} onChange={toggleHeatmap} />
          <span className="switch" aria-hidden />
          <span>Heatmap</span>
        </label>
      </div>

      <div className="tp-slider">
        <input
          type="range"
          min={0}
          max={maxHour}
          step={0.25}
          value={hour}
          onChange={(e) => {
            setPlaying(false);
            setHour(Number(e.target.value));
          }}
          aria-label="Hours after departure"
          aria-valuetext={current ? formatDayTime(current) : undefined}
          style={{ "--pct": `${(hour / maxHour) * 100}%` } as React.CSSProperties}
        />
        <div className="tp-scale" aria-hidden>
          {[0, 6, 12, 18, 24, 30, 36, 42, 48].map((h) => (
            <span key={h} style={{ left: `${(h / maxHour) * 100}%` }}>
              {h}h
            </span>
          ))}
          {arrivalMarks.map((m) => (
            <i key={m.id} className="arrival-mark" style={{ left: `${(m.h / maxHour) * 100}%` }} title={`Route ${m.id} arrives`}>
              {m.id}
            </i>
          ))}
        </div>
      </div>

      <div className="tp-bottom">
        <div className="heat-legend">
          <span>Low</span>
          <i style={{ background: HEAT_GRADIENT_CSS }} />
          <span>No Travel</span>
        </div>
        {status === "loading" && (
          <span className="tp-status">
            <span className="spinner small" aria-hidden /> Loading corridor forecast…
          </span>
        )}
        {status === "error" && (
          <span className="tp-status error">
            Heatmap unavailable: {error}{" "}
            <button type="button" className="link" onClick={retry}>
              Retry
            </button>
          </span>
        )}
        {status === "ready" && <span className="tp-status muted">Space = play · ← → = step · hover map for values</span>}
      </div>
    </div>
  );
}

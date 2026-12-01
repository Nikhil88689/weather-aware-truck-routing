import { memo, useEffect, useRef } from "react";

import type { Checkpoint, Route } from "../api/types";
import { fmt, formatDayTime } from "../lib/format";
import { LEVEL_COLOR, LEVEL_LABEL } from "../lib/risk";
import { useTrip } from "../store/tripStore";

export function CheckpointList() {
  const plan = useTrip((s) => s.plan);
  const selectedId = useTrip((s) => s.selectedRouteId);
  const showAll = useTrip((s) => s.showAllCheckpoints);
  const toggleAll = useTrip((s) => s.toggleAllCheckpoints);
  const route = plan?.routes.find((r) => r.id === selectedId);
  if (!plan || !route) return null;
  const risky = route.checkpoints.filter((c) => c.risk && c.risk.level !== "low").length;

  return (
    <section className="card checkpoints">
      <div className="cp-header">
        <h3>
          {route.name} checkpoints <span className="muted">· every {plan.request.interval_mi} mi</span>
        </h3>
        <label className="toggle small">
          <input type="checkbox" checked={showAll} onChange={toggleAll} />
          <span className="switch" aria-hidden />
          <span>All routes on map</span>
        </label>
      </div>
      <p className="muted cp-sub">
        {route.checkpoints.length} checkpoints · {risky ? `${risky} above Low risk` : "all Low risk"} · weather at the truck's ETA
      </p>
      <CheckpointRows route={route} />
    </section>
  );
}

const CheckpointRows = memo(function CheckpointRows({ route }: { route: Route }) {
  const hovered = useTrip((s) => s.hoveredCheckpoint);
  const hover = useTrip((s) => s.hoverCheckpoint);
  const focusOn = useTrip((s) => s.focusOn);
  const listRef = useRef<HTMLOListElement>(null);

  // Keep the row for a checkpoint hovered on the map in view.
  useEffect(() => {
    if (!hovered || hovered.routeId !== route.id) return;
    const row = listRef.current?.querySelector<HTMLElement>(`[data-index="${hovered.index}"]`);
    row?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [hovered, route.id]);

  return (
    <ol className="cp-list" ref={listRef}>
      {route.checkpoints.map((cp) => (
        <Row
          key={cp.index}
          cp={cp}
          last={cp.index === route.checkpoints.length - 1}
          active={hovered?.routeId === route.id && hovered.index === cp.index}
          onEnter={() => hover({ routeId: route.id, index: cp.index })}
          onLeave={() => hover(null)}
          onClick={() => focusOn(route.id, cp.index)}
        />
      ))}
    </ol>
  );
});

function Row({ cp, last, active, onEnter, onLeave, onClick }: { cp: Checkpoint; last: boolean; active: boolean; onEnter: () => void; onLeave: () => void; onClick: () => void }) {
  const level = cp.risk?.level ?? "unknown";
  const w = cp.weather;
  return (
    <li data-index={cp.index} className={active ? "active" : ""} onMouseEnter={onEnter} onMouseLeave={onLeave} onClick={onClick} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onClick()}>
      <span className="cp-rail" style={{ "--c": LEVEL_COLOR[level] } as React.CSSProperties} />
      <span className="cp-mile">{cp.index === 0 ? "Start" : last ? "End" : `${Math.round(cp.mile)} mi`}</span>
      <span className="cp-eta">{formatDayTime(cp.eta)}</span>
      <span className="cp-wx">
        {w ? (
          <>
            <span title="Wind (gusts)">
              {fmt(w.wind_mph, 0)}
              {w.gust_mph != null && <small>/{fmt(w.gust_mph, 0)}</small>} mph
            </span>
            {w.rain_in_hr >= 0.01 && <span title="Rain">{fmt(w.rain_in_hr, 2)}″ rain</span>}
            {w.snow_in_hr >= 0.01 && <span title="Snow">{fmt(w.snow_in_hr, 2)}″ snow</span>}
            {w.rain_in_hr < 0.01 && w.snow_in_hr < 0.01 && <span className="muted">{w.description}</span>}
          </>
        ) : (
          <span className="muted">No forecast</span>
        )}
      </span>
      <span className="cp-level" style={{ "--c": LEVEL_COLOR[level] } as React.CSSProperties} title={cp.risk?.reasons.join("\n") || undefined}>
        {LEVEL_LABEL[level]}
        {cp.risk?.load_adjusted && <sup title="Raised by load rule">⚖</sup>}
      </span>
    </li>
  );
}

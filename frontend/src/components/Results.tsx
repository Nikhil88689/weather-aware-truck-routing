import type { Route } from "../api/types";
import { formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { LEVEL_COLOR, LEVEL_LABEL, LEVELS, ROUTE_COLORS } from "../lib/risk";
import { positionAt } from "../lib/track";
import { useTrip } from "../store/tripStore";

const VERDICT_TITLE = {
  clear: "Clear choice",
  tradeoff: "Safety trade-off",
  caution: "Proceed with caution",
  no_travel: "Do not travel",
} as const;

export function Recommendation() {
  const plan = useTrip((s) => s.plan);
  if (!plan) return null;
  const rec = plan.recommendation;
  const route = plan.routes.find((r) => r.id === rec.route_id)!;
  return (
    <section className={`card recommendation v-${rec.verdict}`} aria-live="polite">
      <div className="rec-top">
        <span className="rec-badge">Recommended</span>
        <span className="rec-verdict">{VERDICT_TITLE[rec.verdict]}</span>
      </div>
      <h2>
        <span className="route-dot" style={{ background: ROUTE_COLORS[route.id] }} />
        {route.name} <small>{route.via}</small>
      </h2>
      <p className="rec-headline">{rec.headline}</p>
      <ul className="rec-why">
        {rec.comparisons.map((c) => (
          <li key={c.route_id}>
            <span className="why-criterion">vs {c.route_id}</span> {c.text}
          </li>
        ))}
      </ul>
      {plan.notes.map((n) => (
        <p key={n} className="note">
          {n}
        </p>
      ))}
    </section>
  );
}

export function RouteCards() {
  const plan = useTrip((s) => s.plan);
  const selected = useTrip((s) => s.selectedRouteId);
  const select = useTrip((s) => s.selectRoute);
  if (!plan) return null;
  const fastest = Math.min(...plan.routes.map((r) => r.total_s));
  return (
    <section className="route-cards" aria-label="Route options">
      {[...plan.routes]
        .sort((a, b) => a.summary.rank - b.summary.rank)
        .map((r) => (
          <RouteCard key={r.id} route={r} selected={r.id === selected} recommended={r.id === plan.recommendation.route_id} extra={r.total_s - fastest} onSelect={() => select(r.id)} />
        ))}
    </section>
  );
}

function RouteCard({ route, selected, recommended, extra, onSelect }: { route: Route; selected: boolean; recommended: boolean; extra: number; onSelect: () => void }) {
  const s = route.summary;
  return (
    <button type="button" className={`card route-card ${selected ? "selected" : ""}`} onClick={onSelect} aria-pressed={selected} style={{ "--route": ROUTE_COLORS[route.id] } as React.CSSProperties}>
      <div className="rc-head">
        <span className="rc-rank">#{s.rank}</span>
        <span className="rc-name">{route.name}</span>
        <span className="rc-via">{route.via}</span>
        {recommended && <span className="rc-best">Best</span>}
      </div>
      <div className="rc-stats">
        <Stat label="Distance" value={formatMiles(route.distance_mi)} />
        <Stat label="Trip time" value={formatDuration(route.total_s)} sub={extra > 60 ? `+${formatDuration(extra)}` : "fastest"} />
        <Stat label="Arrive" value={formatDayTime(route.arrival)} />
      </div>
      <RiskRibbon route={route} />
      <div className="rc-risk">
        <RiskStat label="Severe+" miles={s.severe_mi + s.no_travel_mi} level={s.no_travel_mi > 0 ? "no_travel" : "severe"} />
        <RiskStat label="High" miles={s.high_mi} level="high" />
        <span className="rc-avg" title="Distance-weighted average risk level (0 = Low … 4 = No Travel)">
          avg risk <b>{s.avg_risk.toFixed(2)}</b>
        </span>
        <span className="rc-max" style={{ color: LEVEL_COLOR[s.max_level] }}>
          peak {LEVEL_LABEL[s.max_level]}
        </span>
      </div>
      {route.rest_s > 0 && (
        <div className="rc-foot">
          {formatDuration(route.drive_s)} driving + {formatDuration(route.rest_s)} HOS rest ({route.stops.length} stop{route.stops.length === 1 ? "" : "s"})
        </div>
      )}
    </button>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <b>{value}</b>
      {sub && <em>{sub}</em>}
    </div>
  );
}

function RiskStat({ label, miles, level }: { label: string; miles: number; level: keyof typeof LEVEL_COLOR }) {
  return (
    <span className={`risk-stat ${miles > 0 ? "" : "zero"}`}>
      <i style={{ background: LEVEL_COLOR[level] }} />
      {label} <b>{Math.round(miles)} mi</b>
    </span>
  );
}

/** Risk along the route, proportional to distance, with the truck's position at the slider time. */
function RiskRibbon({ route }: { route: Route }) {
  const hour = useTrip((s) => s.hour);
  const progress = positionAt(route, hour * 3600).progress;
  return (
    <div className="ribbon" aria-label="Risk along route">
      {route.risk_segments.map((seg, i) => (
        <span key={i} style={{ width: `${((seg.to_mi - seg.from_mi) / route.distance_mi) * 100}%`, background: LEVEL_COLOR[seg.level] }} title={`${LEVEL_LABEL[seg.level]}: mi ${Math.round(seg.from_mi)}–${Math.round(seg.to_mi)}`} />
      ))}
      <i className="ribbon-truck" style={{ left: `${progress * 100}%` }} />
    </div>
  );
}

export function RiskLegend() {
  return (
    <div className="legend-levels">
      {LEVELS.map((l) => (
        <span key={l.key}>
          <i style={{ background: l.color }} />
          {l.label}
        </span>
      ))}
    </div>
  );
}

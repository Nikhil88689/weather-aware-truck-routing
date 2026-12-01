import { LEVELS } from "../lib/risk";
import { useTrip } from "../store/tripStore";

const fmtNum = (n: number) => (n >= 1 ? String(n) : n.toFixed(2));

/** Risk rules rendered from /api/meta — the same definitions the backend scores with. */
export function RulesPanel({ defaultOpen = false }: { defaultOpen?: boolean }) {
  const meta = useTrip((s) => s.meta);
  if (!meta) return null;
  const { bands, load_rules } = meta.risk_rules;
  const rows = [bands.wind, bands.rain, bands.snow];

  return (
    <details className="card rules" open={defaultOpen}>
      <summary>How routes are scored</summary>
      <table>
        <thead>
          <tr>
            <th />
            {LEVELS.map((l) => (
              <th key={l.key} style={{ color: l.color }}>
                {l.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((b) => (
            <tr key={b.condition}>
              <th>
                {b.condition[0].toUpperCase() + b.condition.slice(1)} <small>{b.unit}</small>
              </th>
              <td>&lt;{fmtNum(b.moderate)}</td>
              <td>
                {fmtNum(b.moderate)}–{fmtNum(b.high)}
              </td>
              <td>
                {fmtNum(b.high)}–{fmtNum(b.severe)}
              </td>
              <td>
                {fmtNum(b.severe)}–{fmtNum(b.no_travel)}
              </td>
              <td>
                {b.no_travel_inclusive ? "≥" : ">"}
                {fmtNum(b.no_travel)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ul>
        <li>Wind ≥ 55 mph → No Travel for any load.</li>
        {load_rules.map((r) => (
          <li key={r.level}>
            Wind {r.wind_min_mph}–{r.wind_max_mph_exclusive - 1} mph with load &gt; {r.load_over_lb.toLocaleString()} lb → {LEVELS.find((l) => l.key === r.level)?.label}.
          </li>
        ))}
        <li>Each checkpoint takes the worst of wind, rain and snow at the truck's ETA, and represents the road halfway to its neighbours.</li>
      </ul>
      <p className="muted">
        Recommendation order: fewest No Travel miles → fewest Severe miles → fewest High miles → lowest average risk → shortest trip time.
      </p>
    </details>
  );
}

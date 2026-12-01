import type { Checkpoint, Route } from "../../api/types";
import { fmt, formatDayTime, formatDuration } from "../../lib/format";
import type { CellReading } from "../../lib/heatmapPainter";
import { LEVEL_COLOR, LEVEL_LABEL } from "../../lib/risk";

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export function checkpointHtml(route: Route, cp: Checkpoint): string {
  const level = cp.risk?.level ?? "unknown";
  const w = cp.weather;
  const reasons = cp.risk?.reasons.length
    ? `<ul class="pp-reasons">${cp.risk.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>`
    : "";
  const isEnd = cp.index === route.checkpoints.length - 1;
  const title = cp.index === 0 ? "Departure" : isEnd ? "Arrival" : `Mile ${Math.round(cp.mile).toLocaleString()}`;
  return `
    <div class="pp">
      <div class="pp-head">
        <span class="pp-route" style="--c:${LEVEL_COLOR[level]}">${esc(route.name)}</span>
        <span class="pp-title">${title}</span>
        <span class="pp-chip" style="--c:${LEVEL_COLOR[level]}">${LEVEL_LABEL[level]}</span>
      </div>
      <div class="pp-eta">ETA ${formatDayTime(cp.eta)} <span>· +${formatDuration(cp.elapsed_s)}</span></div>
      ${
        w
          ? `<div class="pp-grid">
              <div><label>Wind</label><b>${fmt(w.wind_mph, 0)}</b> mph${w.gust_mph != null ? ` <em>gusts ${fmt(w.gust_mph, 0)}</em>` : ""}</div>
              <div><label>Rain</label><b>${fmt(w.rain_in_hr, 2)}</b> in/hr</div>
              <div><label>Snow</label><b>${fmt(w.snow_in_hr, 2)}</b> in/hr</div>
              <div><label>Temp</label><b>${fmt(w.temperature_f, 0)}</b>°F</div>
            </div>
            <div class="pp-desc">${esc(w.description)}${w.visibility_mi != null ? ` · visibility ${fmt(w.visibility_mi, 1)} mi` : ""}</div>`
          : `<div class="pp-desc">No forecast available for this ETA.</div>`
      }
      ${reasons}
    </div>`;
}

export function readingHtml(r: CellReading, when: string): string {
  return `
    <div class="pp pp-small">
      <div class="pp-eta">${esc(when)}</div>
      <div class="pp-grid">
        <div><label>Wind</label><b>${fmt(r.wind, 0)}</b> mph</div>
        <div><label>Gusts</label><b>${fmt(r.gust, 0)}</b> mph</div>
        <div><label>Rain</label><b>${fmt(r.rain, 2)}</b> in/hr</div>
        <div><label>Snow</label><b>${fmt(r.snow, 2)}</b> in/hr</div>
      </div>
    </div>`;
}

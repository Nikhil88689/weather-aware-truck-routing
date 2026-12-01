import { useEffect } from "react";

import { CheckpointList } from "./components/CheckpointList";
import { TripMap } from "./components/map/TripMap";
import { Recommendation, RiskLegend, RouteCards } from "./components/Results";
import { RulesPanel } from "./components/RulesPanel";
import { TimeSlider } from "./components/TimeSlider";
import { TripForm } from "./components/TripForm";
import { useTrip } from "./store/tripStore";

export default function App() {
  const loadMeta = useTrip((s) => s.loadMeta);
  const plan = useTrip((s) => s.plan);
  const status = useTrip((s) => s.planStatus);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="brand">
          <svg viewBox="0 0 32 32" width="30" height="30" aria-hidden>
            <rect width="32" height="32" rx="8" fill="#111c33" />
            <path d="M6 22c4-8 8-12 13-12" stroke="#38bdf8" strokeWidth="3" fill="none" strokeLinecap="round" />
            <circle cx="22" cy="10" r="4" fill="#f97316" />
            <circle cx="6" cy="22" r="2.5" fill="#22c55e" />
          </svg>
          <div>
            <h1>Weather-Aware Truck Routing</h1>
            <p>Pick the safest route for your load, timed to the forecast.</p>
          </div>
        </header>

        <TripForm />

        {status === "loading" && <ResultsSkeleton />}

        {plan && status !== "loading" && (
          <>
            <Recommendation />
            <RouteCards />
            <RiskLegend />
            <CheckpointList />
          </>
        )}

        {!plan && status !== "loading" && <Intro />}
        <RulesPanel defaultOpen={false} />

        <footer className="credits">
          Routing © <a href="https://valhalla.github.io/valhalla/">Valhalla</a> / <a href="https://project-osrm.org/">OSRM</a> · Weather{" "}
          <a href="https://open-meteo.com/">Open-Meteo</a> · Geocoding <a href="https://photon.komoot.io/">Photon</a> · Map © OpenStreetMap, CARTO
        </footer>
      </aside>

      <main className="map-wrap">
        <TripMap />
        <TimeSlider />
        {!plan && (
          <div className="map-empty">
            <b>Plan a trip to compare routes</b>
            <span>Three truck routes, forecast-timed checkpoints and a 48-hour weather heatmap will appear here.</span>
          </div>
        )}
      </main>
    </div>
  );
}

function Intro() {
  return (
    <section className="card intro">
      <h3>How it works</h3>
      <ol>
        <li>
          <b>3 truck routes</b> from a truck-aware router (weight-restricted roads respected).
        </li>
        <li>
          <b>Checkpoints every 10 / 25 / 50 mi</b>, each timed to when the truck actually gets there, including mandatory HOS rest.
        </li>
        <li>
          <b>Forecast at that ETA</b> (wind, rain, snow) scored with the risk table and your load weight.
        </li>
        <li>
          <b>Recommendation</b>: fewest Severe miles, then High miles, average risk, and travel time.
        </li>
      </ol>
      <p className="muted">Try an example trip above to see it in action.</p>
    </section>
  );
}

function ResultsSkeleton() {
  return (
    <div className="skeleton-group" aria-busy="true" aria-label="Planning routes">
      <div className="card skeleton tall">
        <span>Requesting truck routes…</span>
        <span>Timing checkpoints with hours-of-service…</span>
        <span>Sampling forecasts at each ETA…</span>
      </div>
      <div className="card skeleton" />
      <div className="card skeleton" />
      <div className="card skeleton" />
    </div>
  );
}

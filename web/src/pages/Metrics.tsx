import { useEffect, useState } from "react";
import { api, type Me } from "../api";

type Summary = {
  hours_saved_estimate: number; actions_executed: Record<string, number>;
  documents: Record<string, number>; corrections_by_field: Record<string, number>;
  pending_approvals: number; model_calls: number; cloud_cost_usd: number; local_compute_minutes: number;
};

export default function Metrics({ me }: { me: Me }) {
  const [days, setDays] = useState(30);
  const [s, setS] = useState<Summary | null>(null);
  const [clock, setClock] = useState("");
  useEffect(() => { api.summary(days).then((r) => setS(r as unknown as Summary)); }, [days, clock]);
  if (!s) return <p className="muted">Loading…</p>;

  const docsTotal = Object.values(s.documents).reduce((a, b) => a + b, 0);
  return (
    <div className="stack">
      <div className="row">
        <h2 className="grow">Work done</h2>
        <select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          <option value={7}>last 7 days</option><option value={30}>last 30 days</option><option value={90}>last 90 days</option>
        </select>
      </div>
      <div className="tiles">
        <Tile label="Staff hours saved (estimate)" value={s.hours_saved_estimate.toFixed(1)} />
        <Tile label="Documents read" value={String(docsTotal)} />
        <Tile label="Waiting for approval" value={String(s.pending_approvals)} />
        <Tile label="Cloud model cost" value={`$${s.cloud_cost_usd.toFixed(2)}`} />
      </div>
      <p className="muted small">Hours saved = actions completed × minutes each task took by hand, measured during onboarding. Local model time: {s.local_compute_minutes} min over {s.model_calls} calls.</p>
      <div className="two-col">
        <Breakdown title="Actions completed" data={s.actions_executed} />
        <Breakdown title="Documents by outcome" data={s.documents} />
        <Breakdown title="Fields staff corrected most" data={s.corrections_by_field} />
      </div>
      {me.demo && me.role === "owner" && (
        <section className="card">
          <h3>Demo clock</h3>
          <div className="row">
            {[6, 24, 72].map((h) => (
              <button key={h} className="secondary" onClick={async () => {
                const r = await api.advance(h);
                while ((await api.runWorker()).handled) { /* drain the queue */ }
                setClock(r.now);
              }}>+{h} h</button>
            ))}
            <span className="muted small">{clock && `now ${new Date(clock).toLocaleString()}`}</span>
          </div>
        </section>
      )}
    </div>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return <div className="tile"><div className="value">{value}</div><div className="muted small">{label}</div></div>;
}

function Breakdown({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, v]) => v));
  return (
    <section>
      <h3>{title}</h3>
      {entries.length === 0 && <p className="muted small">None yet.</p>}
      {entries.map(([k, v]) => (
        <div key={k} className="bar-row">
          <span className="bar-label">{k.replaceAll("_", " ")}</span>
          <span className="bar"><span style={{ width: `${(v / max) * 100}%` }} /></span>
          <span className="bar-value">{v}</span>
        </div>
      ))}
    </section>
  );
}

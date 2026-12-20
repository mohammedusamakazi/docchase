import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../api";

export default function Audit() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [check, setCheck] = useState<string>("");
  useEffect(() => { api.audit().then(setEntries); }, []);

  async function verify() {
    const r = await api.verifyAudit();
    setCheck(r.ok ? `Chain intact: ${r.checked} entries verified.` : `Chain broken at entry ${r.first_bad_id}: ${r.reason}`);
  }

  return (
    <div className="stack">
      <div className="row">
        <h2 className="grow">Audit trail</h2>
        <button className="secondary" onClick={verify}>Verify integrity</button>
        <a className="button secondary" href="/api/audit/export.csv">Export CSV</a>
      </div>
      {check && <p className={check.startsWith("Chain intact") ? "ok" : "error"} role="status">{check}</p>}
      <p className="muted small">Every model call, decision, approval and change is recorded here, each entry chained to the one before it by a hash. Personal data is masked.</p>
      <table className="small">
        <thead><tr><th>When</th><th>Who</th><th>Event</th><th>On</th><th>Details</th></tr></thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.id}>
              <td>{new Date(e.ts).toLocaleString()}</td><td>{e.actor}</td><td>{e.event}</td>
              <td>{e.entity} {e.entity_id}</td>
              <td><code>{JSON.stringify(e.data).slice(0, 160)}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type CaseRow } from "../api";

const STATES = ["", "open", "reminded", "partial", "promised", "escalated", "paused", "complete"];

export default function Cases() {
  const [state, setState] = useState("");
  const [cases, setCases] = useState<CaseRow[]>([]);
  useEffect(() => { api.cases(state || undefined).then(setCases); }, [state]);

  return (
    <div className="stack">
      <div className="row">
        <h2 className="grow">Cases</h2>
        <select value={state} onChange={(e) => setState(e.target.value)} aria-label="Filter by state">
          {STATES.map((s) => <option key={s} value={s}>{s || "all states"}</option>)}
        </select>
      </div>
      <table>
        <thead><tr><th>Counterparty</th><th>Kind</th><th>Period</th><th>State</th><th>Due</th><th>Reminders</th><th>Outstanding</th></tr></thead>
        <tbody>
          {cases.map((c) => (
            <tr key={c.id}>
              <td><Link to={`/cases/${c.id}`}>{c.counterparty}</Link></td>
              <td>{c.kind}</td><td>{c.period}</td>
              <td><span className={`state ${c.state}`}>{c.state}</span></td>
              <td>{c.due_date}</td><td>{c.reminders_sent}</td>
              <td>{c.items.filter((i) => i.status !== "received").map((i) => i.label).join(", ") || "none"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

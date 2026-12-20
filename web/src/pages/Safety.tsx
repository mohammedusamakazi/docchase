import { useCallback, useEffect, useState } from "react";
import { api, type Agreement, type Me, type Settings } from "../api";

const LEVELS = ["0 · shadow (record only)", "1 · suggest (a person approves)", "2 · act (within limits)"];
const APPROVAL_TIER = new Set(["post_voucher", "send_freeform_message", "record_payment", "waive_item", "change_due_date"]);

export default function Safety({ me }: { me: Me }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [agreement, setAgreement] = useState<Agreement[]>([]);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api.settings().then(setSettings);
    api.agreement().then(setAgreement);
  }, []);
  useEffect(load, [load]);
  const act = (p: Promise<unknown>) => { setError(""); p.then(load).catch((e) => setError(String(e.message))); };
  if (!settings) return <p className="muted">Loading…</p>;

  const byType = new Map(agreement.map((a) => [a.action_type, a]));
  return (
    <div className="stack">
      {error && <p className="error" role="alert">{error}</p>}
      <section className={`card kill ${settings.kill_switch ? "on" : ""}`}>
        <div className="row">
          <div className="grow">
            <h2>{settings.kill_switch ? "The agent is stopped" : "The agent is running"}</h2>
            <p className="muted">Stopping takes effect at once: nothing is sent or posted until the owner starts it again.</p>
          </div>
          {settings.kill_switch
            ? me.role === "owner" && <button onClick={() => act(api.killSwitch(false))}>Start again</button>
            : <button className="danger" onClick={() => act(api.killSwitch(true))}>Stop the agent</button>}
        </div>
      </section>
      <section>
        <h2>Autonomy by action</h2>
        <p className="muted">Every action starts in shadow mode. Level 2 unlocks only after 200 shadow decisions with at least 95% agreement and none harmful. Money actions stay at level 1 or below.</p>
        <table>
          <thead><tr><th>Action</th><th>Level</th><th>Shadow decisions</th><th>Agreement</th><th>Harmful</th></tr></thead>
          <tbody>
            {Object.entries(settings.autonomy).map(([type, level]) => {
              const a = byType.get(type);
              const max = APPROVAL_TIER.has(type) ? 1 : 2;
              return (
                <tr key={type}>
                  <td>{type.replaceAll("_", " ")}</td>
                  <td>
                    {me.role === "owner" ? (
                      <select aria-label={`Level for ${type}`} value={level}
                        onChange={(e) => act(api.setAutonomy(type, Number(e.target.value), "changed in the app"))}>
                        {LEVELS.slice(0, max + 1).map((label, i) => (
                          <option key={i} value={i} disabled={i === 2 && !a?.ready_for_promotion}>{label}</option>
                        ))}
                      </select>
                    ) : LEVELS[level]}
                  </td>
                  <td>{a?.decisions ?? 0}</td>
                  <td>{a ? `${Math.round(a.rate * 100)}%` : "–"}</td>
                  <td>{a?.critical ?? 0}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      <section className="muted small">
        Models: {settings.model_provider}{settings.cloud_enabled ? " + cloud second opinion" : " only (nothing leaves this machine)"} · preset {settings.preset}
      </section>
    </div>
  );
}

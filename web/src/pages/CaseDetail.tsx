import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, type CaseDetail as Detail } from "../api";

export default function CaseDetail() {
  const { id } = useParams();
  const [detail, setDetail] = useState<Detail | null>(null);
  useEffect(() => { api.caseDetail(Number(id)).then(setDetail); }, [id]);
  if (!detail) return <p className="muted">Loading…</p>;

  return (
    <div className="two-col">
      <section>
        <h2>{detail.counterparty} <span className={`state ${detail.state}`}>{detail.state}</span></h2>
        <p className="muted">{detail.kind} for {detail.period}, due {detail.due_date}
          {detail.promise_date && ` · promised by ${detail.promise_date}`}</p>
        {detail.escalation_reason && <p className="warn">Escalated: {detail.escalation_reason}</p>}
        <h3>Checklist</h3>
        <ul className="plain">
          {detail.items.map((i) => (
            <li key={i.code}><span className={`dot ${i.status}`} /> {i.label}
              {i.amount_due && <span className="muted"> · due {i.amount_due}, received {i.amount_received}</span>}
              <span className="muted small"> ({i.status})</span></li>
          ))}
        </ul>
        <h3>Agent decisions</h3>
        <ul className="plain small">
          {detail.proposals.map((p) => (
            <li key={p.id}><span className="tag">{p.status}</span> {p.summary}
              <span className="muted"> · {p.reasons.join("; ")}</span></li>
          ))}
        </ul>
      </section>
      <section>
        <h3>Conversation</h3>
        <div className="thread">
          {detail.messages.map((m) => (
            <div key={m.id} className={`bubble ${m.direction}`}>
              {m.body}
              {m.document_id && <a className="small" href={`/api/documents/${m.document_id}/file`}> attachment</a>}
              <div className="muted small">{new Date(m.at).toLocaleString()} · {m.channel}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

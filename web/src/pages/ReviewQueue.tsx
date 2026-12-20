import { useCallback, useEffect, useState } from "react";
import { api, type DocumentRow, type Me, type Proposal, type Review } from "../api";

const pct = (v: number | null | undefined) => (v == null ? "" : `${Math.round(v * 100)}%`);

export default function ReviewQueue({ me }: { me: Me }) {
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { api.review().then(setReview).catch((e) => setError(String(e.message))); }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);

  const act = (p: Promise<unknown>) => p.then(load).catch((e) => setError(String(e.message)));
  if (!review) return <p className="muted">Loading…</p>;

  return (
    <div className="stack">
      {error && <p className="error" role="alert">{error}</p>}
      <section>
        <h2>Waiting for approval <span className="count">{review.approvals.length}</span></h2>
        {review.approvals.length === 0 && <p className="muted">Nothing waiting.</p>}
        {review.approvals.map((p) => (
          <ApprovalCard key={p.id} proposal={p} me={me}
            onDecide={(ok) => act(api.decide(p.id, ok))} />
        ))}
      </section>
      <section>
        <h2>Documents to check <span className="count">{review.documents.length}</span></h2>
        {review.documents.map((d) => (
          <DocumentCard key={d.id} doc={d}
            onSave={(fields, accept) => act(api.reviewDocument(d.id, fields, accept))} />
        ))}
      </section>
      <section>
        <h2>Shadow mode: would the agent have been right? <span className="count">{review.shadow.length}</span></h2>
        <p className="muted">The agent recorded these instead of acting. Your answers decide when it may act on its own.</p>
        {review.shadow.map((p) => (
          <div className="card row" key={p.id}>
            <div className="grow">
              <strong>{p.summary}</strong>
              <div className="muted small">{p.rationale}</div>
            </div>
            <button onClick={() => act(api.verdict(p.id, "agree"))}>Right</button>
            <button className="secondary" onClick={() => act(api.verdict(p.id, "disagree"))}>Wrong</button>
            <button className="danger" onClick={() => act(api.verdict(p.id, "critical"))} title="Would have caused real harm">Harmful</button>
          </div>
        ))}
      </section>
    </div>
  );
}

function ApprovalCard({ proposal: p, me, onDecide }: { proposal: Proposal; me: Me; onDecide: (ok: boolean) => void }) {
  const ownerOnly = p.approver_role === "owner" && me.role !== "owner";
  return (
    <div className="card">
      <div className="row">
        <div className="grow">
          <span className="tag">{p.action_type.replaceAll("_", " ")}</span>
          <strong> {p.summary}</strong>
          <div className="muted small">
            Why: {p.rationale} · confidence {pct(p.confidence)} · {p.reasons.join("; ")}
          </div>
        </div>
        {ownerOnly ? <span className="muted small">Owner decides</span> : (
          <>
            <button onClick={() => onDecide(true)}>Approve</button>
            <button className="secondary" onClick={() => onDecide(false)}>Reject</button>
          </>
        )}
      </div>
    </div>
  );
}

export function DocumentCard({ doc, onSave }: { doc: DocumentRow; onSave: (f: Record<string, string>, accept: boolean) => void }) {
  const [fields, setFields] = useState<Record<string, string>>(doc.fields);
  const isImage = doc.media_type.startsWith("image/");
  return (
    <div className="card doc">
      <div className="preview">
        {isImage
          ? <img src={`/api/documents/${doc.id}/file`} alt={doc.filename} />
          : <iframe title={doc.filename} src={`/api/documents/${doc.id}/file`} />}
      </div>
      <div className="fields">
        <div className="row"><strong className="grow">{doc.filename}</strong><span className="tag">{doc.doc_type.replaceAll("_", " ")}</span></div>
        {doc.checks.problems?.map((problem) => <p className="warn small" key={problem}>{problem}</p>)}
        {Object.entries(fields).map(([name, value]) => {
          const c = doc.confidence[name] ?? 0;
          return (
            <label key={name} className={c < 0.9 ? "uncertain" : ""}>
              {name.replaceAll("_", " ")} <span className="muted small">{pct(c)}</span>
              <input value={value} onChange={(e) => setFields({ ...fields, [name]: e.target.value })} />
            </label>
          );
        })}
        <div className="row">
          <button onClick={() => onSave(fields, true)}>Confirm and file</button>
          <button className="secondary" onClick={() => onSave(fields, false)}>Not the right document</button>
        </div>
      </div>
    </div>
  );
}

import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api, type Me } from "./api";
import Audit from "./pages/Audit";
import CaseDetail from "./pages/CaseDetail";
import Cases from "./pages/Cases";
import Login from "./pages/Login";
import Metrics from "./pages/Metrics";
import ReviewQueue from "./pages/ReviewQueue";
import Safety from "./pages/Safety";

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => { api.me().then(setMe).catch(() => setMe(null)); }, []);

  if (me === undefined) return <p className="muted pad">Loading…</p>;
  if (me === null) return <Login onSignedIn={setMe} />;

  return (
    <div className="shell">
      <header className="top">
        <span className="brand">MUK Back Office</span>
        <nav>
          <NavLink to="/review">Review</NavLink>
          <NavLink to="/cases">Cases</NavLink>
          <NavLink to="/safety">Autonomy</NavLink>
          <NavLink to="/metrics">Savings</NavLink>
          <NavLink to="/audit">Audit</NavLink>
        </nav>
        <span className="who">
          {me.username} ({me.role})
          <button className="link" onClick={() => api.logout().then(() => setMe(null))}>Sign out</button>
        </span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Navigate to="/review" replace />} />
          <Route path="/review" element={<ReviewQueue me={me} />} />
          <Route path="/cases" element={<Cases />} />
          <Route path="/cases/:id" element={<CaseDetail />} />
          <Route path="/safety" element={<Safety me={me} />} />
          <Route path="/metrics" element={<Metrics me={me} />} />
          <Route path="/audit" element={<Audit />} />
        </Routes>
      </main>
    </div>
  );
}

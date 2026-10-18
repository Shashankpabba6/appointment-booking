import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Provider } from "../lib/api";

export default function HomePage() {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.providers().then(setProviders).catch((e) => setError(e.message)); }, []);

  return (
    <>
      <h1>Choose a specialist</h1>
      {error && <p className="error">{error}</p>}
      {!providers && !error && <p className="muted">Loading…</p>}
      <div className="grid">
        {providers?.map((p) => (
          <Link key={p.id} to={`/book/${p.id}`} className="card provider">
            <div className="avatar" aria-hidden>{p.name.split(" ").slice(-1)[0][0]}</div>
            <div>
              <div className="name">{p.name}</div>
              <div className="muted small">{p.specialty}</div>
              <p className="small">{p.bio}</p>
              <div className="chips">
                {p.services.map((s) => <span key={s.id} className="chip">{s.name} · {s.duration_min} min · ₹{s.price_inr}</span>)}
              </div>
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}

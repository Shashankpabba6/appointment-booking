import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import SlotPicker from "../components/SlotPicker";
import { api, fmt, type Booking, type Slot } from "../lib/api";

export default function ManagePage() {
  const token = useParams().token!;
  const [b, setB] = useState<Booking | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [moving, setMoving] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.booking(token).then(setB).catch((e) => setError(e.message)); }, [token]);

  async function act(fn: () => Promise<Booking>) {
    setBusy(true); setError(null);
    try { setB(await fn()); setMoving(false); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  if (error && !b) return <p className="error">{error}</p>;
  if (!b) return <p className="muted">Loading…</p>;
  const when = fmt(b.starts_at, b.timezone, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

  return (
    <section className="card">
      <span className={`status ${b.status}`}>{b.status}</span>
      <h1>{b.service_name}</h1>
      <p>with <b>{b.provider_name}</b> · {when}</p>
      {b.customer_name && <p className="muted small">Booked for {b.customer_name}</p>}
      {error && <p className="error">{error}</p>}
      {b.status === "confirmed" && !moving && (
        <div className="actions">
          <button className="btn ghost" onClick={() => setMoving(true)}>Reschedule</button>
          <button className="btn danger" disabled={busy} onClick={() => confirm("Cancel this appointment?") && act(() => api.cancel(token))}>Cancel appointment</button>
        </div>
      )}
      {moving && (
        <>
          <h3>Pick a new time</h3>
          <p className="muted small">Your current slot stays booked until the new one is confirmed.</p>
          <SlotPicker serviceId={b.service_id} timezone={b.timezone} busy={busy}
            onPick={(s: Slot) => act(() => api.reschedule(token, s.starts_at))} />
          <button className="btn ghost" onClick={() => setMoving(false)}>Keep current time</button>
        </>
      )}
    </section>
  );
}

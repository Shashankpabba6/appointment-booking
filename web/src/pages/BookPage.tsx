import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import SlotPicker from "../components/SlotPicker";
import { api, ApiError, fmt, type Booking, type Provider, type Slot } from "../lib/api";

export default function BookPage() {
  const providerId = Number(useParams().providerId);
  const [provider, setProvider] = useState<Provider | null>(null);
  const [serviceId, setServiceId] = useState<number | null>(null);
  const [hold, setHold] = useState<Booking | null>(null);
  const [done, setDone] = useState<Booking | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    api.providers().then((ps) => {
      const p = ps.find((x) => x.id === providerId) ?? null;
      setProvider(p);
      setServiceId(p?.services[0]?.id ?? null);
    });
  }, [providerId]);

  async function pick(s: Slot) {
    if (!serviceId) return;
    setBusy(true); setError(null);
    try {
      setHold(await api.hold(serviceId, s.starts_at));
    } catch (e) {
      setError(e instanceof ApiError && e.status === 409 ? "That time was just taken. Here are the latest times." : String((e as Error).message));
      setRefreshKey((k) => k + 1);
    } finally { setBusy(false); }
  }

  if (!provider) return <p className="muted">Loading…</p>;
  if (done) return <Confirmation b={done} />;
  const svc = provider.services.find((s) => s.id === serviceId);

  return (
    <>
      <Link to="/" className="muted small">← All specialists</Link>
      <h1>{provider.name}</h1>
      <p className="muted">{provider.specialty}</p>

      {!hold && (
        <section className="card">
          <h3>1. What do you need?</h3>
          <div className="seg">
            {provider.services.map((s) => (
              <button key={s.id} className={s.id === serviceId ? "on" : ""} onClick={() => setServiceId(s.id)}>
                {s.name}<span className="small"> · {s.duration_min} min · ₹{s.price_inr}</span>
              </button>
            ))}
          </div>
          <h3>2. Pick a time</h3>
          {error && <p className="error">{error}</p>}
          {serviceId && <SlotPicker key={`${serviceId}-${refreshKey}`} serviceId={serviceId} timezone={provider.timezone} onPick={pick} busy={busy} />}
        </section>
      )}

      {hold && svc && (
        <DetailsForm hold={hold} provider={provider} serviceName={svc.name}
          onBack={() => { setHold(null); setRefreshKey((k) => k + 1); }} onDone={setDone} />
      )}
    </>
  );
}

function Countdown({ until, onExpire }: { until: string; onExpire: () => void }) {
  const [left, setLeft] = useState(() => new Date(until).getTime() - Date.now());
  useEffect(() => {
    const t = setInterval(() => {
      const l = new Date(until).getTime() - Date.now();
      setLeft(l);
      if (l <= 0) { clearInterval(t); onExpire(); }
    }, 1000);
    return () => clearInterval(t);
  }, [until, onExpire]);
  const s = Math.max(0, Math.floor(left / 1000));
  return <span className={s < 60 ? "timer warn" : "timer"}>{Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}</span>;
}

function DetailsForm({ hold, provider, serviceName, onBack, onDone }: {
  hold: Booking; provider: Provider; serviceName: string; onBack: () => void; onDone: (b: Booking) => void;
}) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      onDone(await api.confirm(hold.manage_token, { customer_name: name, customer_email: email, customer_phone: phone, notes: notes || undefined }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 410) setExpired(true);
      else setError((err as Error).message);
    } finally { setBusy(false); }
  }

  return (
    <section className="card">
      <div className="held">
        <div>
          <b>{serviceName}</b> with {provider.name}<br />
          {fmt(hold.starts_at, provider.timezone, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}
        </div>
        {!expired && hold.hold_expires_at && <div className="small">held for you <Countdown until={hold.hold_expires_at} onExpire={() => setExpired(true)} /></div>}
      </div>
      {expired ? (
        <div className="notice">Your hold ran out and the slot was released. <button className="link" onClick={onBack}>Pick a time again</button></div>
      ) : (
        <form className="form" onSubmit={submit}>
          <h3>3. Your details</h3>
          <label>Full name<input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoComplete="name" /></label>
          <div className="row">
            <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></label>
            <label>Phone<input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} required pattern="\+?[0-9 \(\)\-]{8,20}" placeholder="+91 98765 43210" autoComplete="tel" /></label>
          </div>
          <label>Anything the doctor should know? <span className="muted">(optional)</span><textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} rows={3} /></label>
          {error && <p className="error">{error}</p>}
          <div className="actions">
            <button type="button" className="btn ghost" onClick={onBack}>Change time</button>
            <button className="btn primary" disabled={busy}>{busy ? "Booking…" : "Confirm appointment"}</button>
          </div>
        </form>
      )}
    </section>
  );
}

function Confirmation({ b }: { b: Booking }) {
  const link = `${window.location.origin}/manage/${b.manage_token}`;
  return (
    <section className="card center-card">
      <div className="tick" aria-hidden>✓</div>
      <h1>You're booked</h1>
      <p>{b.service_name} with <b>{b.provider_name}</b></p>
      <p className="big">{fmt(b.starts_at, b.timezone, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}</p>
      <p className="muted small">Keep this link to cancel or reschedule:</p>
      <Link to={`/manage/${b.manage_token}`} className="manage-link">{link}</Link>
    </section>
  );
}

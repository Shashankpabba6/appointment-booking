import { useEffect, useState } from "react";
import { api, nextDays, type Slot } from "../lib/api";

export default function SlotPicker({ serviceId, timezone, onPick, busy }: {
  serviceId: number; timezone: string; onPick: (s: Slot) => void; busy?: boolean;
}) {
  const days = nextDays(timezone);
  const [day, setDay] = useState(days[0].iso);
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSlots(null);
    setError(null);
    api.slots(serviceId, day).then((r) => setSlots(r.slots)).catch((e) => setError(e.message));
  }, [serviceId, day]);

  const morning = slots?.filter((s) => s.local < "12:00") ?? [];
  const afternoon = slots?.filter((s) => s.local >= "12:00" && s.local < "17:00") ?? [];
  const evening = slots?.filter((s) => s.local >= "17:00") ?? [];

  return (
    <div>
      <div className="days" role="tablist" aria-label="Pick a day">
        {days.map((d) => (
          <button key={d.iso} role="tab" aria-selected={d.iso === day} className={d.iso === day ? "day on" : "day"} onClick={() => setDay(d.iso)}>
            <span className="small">{d.weekday}</span><b>{d.label}</b>
          </button>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      {!slots && !error && <p className="muted">Loading times…</p>}
      {slots && slots.length === 0 && <p className="muted">No times left on this day. Try another.</p>}
      {[["Morning", morning], ["Afternoon", afternoon], ["Evening", evening]].map(([label, list]) =>
        (list as Slot[]).length ? (
          <div key={label as string} className="slot-group">
            <h4>{label as string}</h4>
            <div className="slots">
              {(list as Slot[]).map((s) => (
                <button key={s.starts_at} className="slot" disabled={busy} onClick={() => onPick(s)}>{s.local}</button>
              ))}
            </div>
          </div>
        ) : null,
      )}
      <p className="muted small">Times shown in {timezone.replace("_", " ")}.</p>
    </div>
  );
}

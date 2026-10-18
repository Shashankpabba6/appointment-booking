export interface Service { id: number; name: string; duration_min: number; buffer_after_min: number; price_inr: number }
export interface Provider { id: number; name: string; specialty: string; timezone: string; bio: string; services: Service[] }
export interface Slot { starts_at: string; local: string }
export interface Booking {
  id: string; provider_id: number; service_id: number; starts_at: string; ends_at: string;
  status: "held" | "confirmed" | "cancelled" | "expired"; hold_expires_at: string | null;
  customer_name: string | null; manage_token: string; service_name: string; provider_name: string; timezone: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d: { msg: string }) => d.msg).join("; ") : data.detail;
    throw new ApiError(res.status, detail ?? res.statusText);
  }
  return data as T;
}

export const api = {
  providers: () => req<Provider[]>("GET", "/providers"),
  slots: (serviceId: number, date: string) =>
    req<{ slots: Slot[]; timezone: string }>("GET", `/services/${serviceId}/slots?date=${date}`),
  hold: (serviceId: number, startsAt: string) => req<Booking>("POST", "/holds", { service_id: serviceId, starts_at: startsAt }),
  confirm: (token: string, customer: { customer_name: string; customer_email: string; customer_phone: string; notes?: string }) =>
    req<Booking>("POST", `/holds/${token}/confirm`, customer),
  booking: (token: string) => req<Booking>("GET", `/bookings/${token}`),
  cancel: (token: string) => req<Booking>("POST", `/bookings/${token}/cancel`),
  reschedule: (token: string, startsAt: string) => req<Booking>("POST", `/bookings/${token}/reschedule`, { starts_at: startsAt }),
};

export function fmt(iso: string, tz: string, opts: Intl.DateTimeFormatOptions) {
  return new Intl.DateTimeFormat("en-IN", { timeZone: tz, ...opts }).format(new Date(iso));
}

/** Next n calendar days as YYYY-MM-DD in the given timezone. */
export function nextDays(tz: string, n = 14): { iso: string; label: string; weekday: string }[] {
  const out = [];
  const now = Date.now();
  for (let i = 0; i < n; i++) {
    const d = new Date(now + i * 86400000);
    const parts = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
    out.push({
      iso: parts,
      label: new Intl.DateTimeFormat("en-IN", { timeZone: tz, day: "numeric", month: "short" }).format(d),
      weekday: i === 0 ? "Today" : i === 1 ? "Tomorrow" : new Intl.DateTimeFormat("en-IN", { timeZone: tz, weekday: "short" }).format(d),
    });
  }
  return out;
}

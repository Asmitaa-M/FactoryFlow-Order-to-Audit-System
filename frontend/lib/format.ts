const IST = "Asia/Kolkata";
const inrFormat = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });
const qtyFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 4 });
// Intl accepts decimal strings exactly (ES2023), so no float conversion happens when formatting.
const fmt = (f: Intl.NumberFormat, v: unknown) => f.format(v as number);

export const inr = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : fmt(inrFormat, v));
export const qty = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : fmt(qtyFormat, v));
export const pct = (v: unknown) => (v === null || v === undefined ? "—" : `${Number(v) > 0 ? "+" : ""}${fmt(qtyFormat, v)}%`);
export const date = (v?: string) => (v ? v.slice(0, 10).split("-").reverse().join("-") : "—");
export const dateTime = (v?: string) =>
  v ? new Date(v).toLocaleString("en-IN", { timeZone: IST, dateStyle: "medium", timeStyle: "short" }) : "—";
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: IST }).format(new Date());
export const monthStart = () => `${today().slice(0, 8)}01`;
export const words = (v?: string) => (v ?? "").replaceAll("_", " ");

/** crypto.randomUUID only exists on HTTPS/localhost; phones on a LAN address need this fallback. */
export function requestId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

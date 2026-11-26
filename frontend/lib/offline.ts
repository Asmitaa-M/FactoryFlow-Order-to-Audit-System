// Offline order queue. Orders carry a client_request_id, so re-sending can never create duplicates.
import { api, ApiError } from "@/services/api";

export interface QueuedOrder {
  id: string; userId: number; savedAt: string; label: string;
  body: Record<string, unknown>; status: "PENDING" | "SYNCED" | "FAILED"; message?: string;
}

const KEY = "factoryflow.orderQueue";
export const QUEUE_EVENT = "factoryflow:queue";

export function readQueue(userId: number): QueuedOrder[] {
  return readAll().filter((o) => o.userId === userId);
}
function readAll(): QueuedOrder[] {
  try { return JSON.parse(localStorage.getItem(KEY) ?? "[]"); } catch { return []; }
}
function write(all: QueuedOrder[]) {
  localStorage.setItem(KEY, JSON.stringify(all)); // throws if storage is unavailable: caller reports it
  window.dispatchEvent(new Event(QUEUE_EVENT));
}
export function enqueue(order: Omit<QueuedOrder, "status" | "savedAt">) {
  write([...readAll().filter((o) => o.id !== order.id),
    { ...order, status: "PENDING", savedAt: new Date().toISOString() }]);
}
export function discard(id: string) { write(readAll().filter((o) => o.id !== id)); }

let syncing = false;
export async function syncQueue(userId: number, retryFailed = false) {
  if (syncing) return;
  syncing = true;
  try {
    for (const order of readQueue(userId)) {
      if (order.status === "SYNCED" || (order.status === "FAILED" && !retryFailed)) continue;
      let update: Partial<QueuedOrder>;
      try {
        const saved = await api("/orders", "POST", order.body);
        update = { status: "SYNCED", message: saved.order_number };
      } catch (error) {
        const e = error as ApiError;
        if (e.status === 0 || e.status >= 500 || e.status === 401) break; // offline, server down or signed out: keep pending
        update = { status: "FAILED", message: e.message }; // e.g. price changed: needs a person
      }
      write(readAll().map((o) => (o.id === order.id ? { ...o, ...update } : o)));
    }
  } finally {
    syncing = false;
  }
}

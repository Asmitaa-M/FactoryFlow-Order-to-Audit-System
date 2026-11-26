"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Button, Card, DataTable, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, dateTime, inr, words } from "@/lib/format";
import { discard, QUEUE_EVENT, QueuedOrder, readQueue, syncQueue } from "@/lib/offline";

const STATES = ["DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "INVOICED", "PARTIALLY_DISPATCHED", "DISPATCHED"];

export default function Orders() {
  const user = useUser();
  const [status, setStatus] = useState("");
  const orders = useApi<any[]>(`/orders${status ? `?status=${status}` : ""}`);
  const [queue, setQueue] = useState<QueuedOrder[]>([]);
  const reload = orders.reload;

  useEffect(() => {
    let synced = readQueue(user.id).filter((o) => o.status === "SYNCED").length;
    const refresh = () => {
      const next = readQueue(user.id);
      setQueue(next);
      const now = next.filter((o) => o.status === "SYNCED").length;
      if (now > synced) reload();
      synced = now;
    };
    refresh();
    window.addEventListener(QUEUE_EVENT, refresh);
    return () => window.removeEventListener(QUEUE_EVENT, refresh);
  }, [user.id, reload]);

  return (
    <>
      <PageHeader title={user.role === "SALESMAN" ? "My orders" : "Orders"} />
      {queue.length > 0 && (
        <Card title="Orders saved on this device" actions={<Button variant="secondary" onClick={() => syncQueue(user.id, true)}>Sync now</Button>}>
          <ul className="divide-y divide-slate-100">
            {queue.map((q) => (
              <li key={q.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span>{q.label} <span className="text-slate-500">({dateTime(q.savedAt)})</span> {q.message && <em>{q.message}</em>}</span>
                <span className="flex items-center gap-2">
                  <Badge value={q.status} />
                  {q.status !== "PENDING" && <Button variant="secondary" onClick={() => discard(q.id)}>Remove</Button>}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card>
        <select className="input mb-3 max-w-xs" aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {STATES.map((s) => <option key={s} value={s}>{words(s)}</option>)}
        </select>
        {orders.loading ? <Loading /> : orders.error ? <Alert>{orders.error}</Alert> : (
          <DataTable rows={orders.data!} empty="No orders found." columns={[
            { key: "order_number", label: "Order", render: (r) => <Link className="link" href={`/orders/${r.id}`}>{r.order_number}</Link> },
            { key: "order_date", label: "Date", render: (r) => date(r.order_date) },
            { key: "customer", label: "Customer" },
            { key: "salesman", label: "Salesman" },
            { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
            { key: "subtotal", label: "Subtotal", right: true, render: (r) => inr(r.subtotal) },
          ]} />
        )}
      </Card>
    </>
  );
}

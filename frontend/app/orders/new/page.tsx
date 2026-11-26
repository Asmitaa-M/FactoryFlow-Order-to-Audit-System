"use client";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import OrderLines, { apiLines, emptyLine, Line, lineAmount } from "@/components/OrderLines";
import { useUser } from "@/components/Shell";
import { Alert, Button, Card, Field, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { sum } from "@/lib/decimal";
import { inr, requestId } from "@/lib/format";
import { enqueue } from "@/lib/offline";
import { api, ApiError } from "@/services/api";
import type { Row } from "@/types";

export default function NewOrder() {
  const user = useUser();
  const router = useRouter();
  const customers = useApi<Row[]>("/customers");
  const [customerId, setCustomerId] = useState("");
  const products = useApi<Row[]>(`/products${customerId ? `?customer_id=${customerId}` : ""}`);
  const [lastProducts, setLastProducts] = useState<Row[] | null>(null);
  const [lines, setLines] = useState<Line[]>([emptyLine]);
  const [notes, setNotes] = useState("");
  const [key, setKey] = useState(requestId);
  const [error, setError] = useState("");
  const [queued, setQueued] = useState("");
  const [busy, setBusy] = useState(false);

  // Keep the last loaded price list so the form stays usable if the connection drops.
  // The server re-checks every price when the order arrives.
  if (products.data && products.data !== lastProducts) setLastProducts(products.data);
  if (customers.loading || (products.loading && !lastProducts)) return <Loading />;
  if (customers.error || (products.error && !lastProducts)) return <Alert>{customers.error || products.error}</Alert>;
  const list = products.data ?? lastProducts ?? [];
  const subtotal = sum(lines.map((l) => lineAmount(l, list.find((p) => String(p.id) === l.product_id))));

  async function save(submit: boolean) {
    setBusy(true);
    setError("");
    setQueued("");
    // A salesman sends the price they saw so that a changed price is rejected, not silently applied.
    const body = { customer_id: Number(customerId), lines: apiLines(lines, true, list), notes: notes || null, submit, client_request_id: key };
    try {
      const order = await api("/orders", "POST", body);
      router.push(`/orders/${order.id}`);
    } catch (e) {
      if ((e as ApiError).status === 0) {
        try {
          const name = customers.data?.find((c) => String(c.id) === customerId)?.name ?? "";
          enqueue({ id: key, userId: user.id, label: `${name} · ${inr(subtotal)}`, body });
          setQueued("No connection. The order is saved on this device and will be sent automatically. Its status appears under Orders.");
          setCustomerId(""); setLines([emptyLine]); setNotes(""); setKey(requestId());
        } catch {
          setError("No connection, and this browser cannot store the order. Keep this page open and retry.");
        }
      } else {
        setError((e as Error).message);
      }
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void save(true);
  }

  return (
    <>
      <PageHeader title="New order" subtitle="Prices come from the price list" />
      {error && <Alert>{error}</Alert>}
      {queued && <Alert kind="warning">{queued}</Alert>}
      <form onSubmit={onSubmit} className="space-y-4">
        <Card title="Customer">
          <Field label="Customer">
            <select className="input sm:max-w-md" required value={customerId} onChange={(e) => setCustomerId(e.target.value)}>
              <option value="">Select customer</option>
              {customers.data!.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name} ({c.state})</option>)}
            </select>
          </Field>
        </Card>
        <Card title="Products">
          <OrderLines lines={lines} onChange={setLines} products={list} editableRate={user.role === "ADMIN"} />
        </Card>
        <Card>
          <div className="space-y-3">
            <Field label="Notes (optional)"><input className="input" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <p className="text-lg font-bold">Subtotal (before GST): <span data-testid="subtotal">{inr(subtotal)}</span></p>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" busy={busy} className="flex-1 sm:flex-none">Submit order</Button>
              <Button variant="secondary" disabled={busy || !customerId || lines.some((l) => !l.product_id || !l.quantity)} onClick={() => save(false)}>Save as draft</Button>
            </div>
          </div>
        </Card>
      </form>
    </>
  );
}

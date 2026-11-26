"use client";
import { FormEvent, useEffect, useState } from "react";
import { useUser } from "@/components/Shell";
import { Alert, Button, Card, DataTable, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, requestId, today, words } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

const blank = { customer_id: "", amount: "", payment_date: "", mode: "UPI", reference_number: "" };

export default function Payments() {
  const user = useUser();
  const admin = user.role === "ADMIN";
  const payments = useApi<Row[]>("/payments");
  const customers = useApi<Row[]>("/customers");
  const [form, setForm] = useState(blank);
  const [allocations, setAllocations] = useState<Record<number, string>>({});
  const [key, setKey] = useState(requestId);
  const open = useApi<Row[]>(form.customer_id ? `/customers/${form.customer_id}/open-invoices` : null);
  const action = useAction();

  useEffect(() => {
    const preselect = new URLSearchParams(window.location.search).get("customer") ?? "";
    setForm((f) => ({ ...f, customer_id: preselect, payment_date: today() }));
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const chosen = Object.entries(allocations).filter(([, v]) => v.trim()).map(([k, v]) => ({ invoice_id: Number(k), amount: v.trim() }));
    const ok = await action.run(async () => {
      const p = await api("/payments", "POST", { ...form, customer_id: Number(form.customer_id), reference_number: form.reference_number || null, allocations: chosen.length ? chosen : null, client_request_id: key });
      return `Receipt ${p.payment_number} for ${inr(p.amount)} recorded.`;
    });
    if (ok) { setForm({ ...blank, payment_date: today() }); setAllocations({}); setKey(requestId()); payments.reload(); open.reload(); }
  }
  const set = (patch: Partial<typeof blank>) => setForm({ ...form, ...patch });

  return (
    <>
      <PageHeader title="Payments and collections" />
      {action.banner}
      {admin && (
        <Card title="Record customer payment">
          <form onSubmit={submit} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Customer">
                <select className="input" required value={form.customer_id} onChange={(e) => { set({ customer_id: e.target.value }); setAllocations({}); }}>
                  <option value="">Select customer</option>
                  {(customers.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </Field>
              <Field label="Amount (₹)"><input className="input" required inputMode="decimal" pattern="\d+(\.\d{1,2})?" value={form.amount} onChange={(e) => set({ amount: e.target.value })} /></Field>
              <Field label="Payment date"><input className="input" type="date" required max={today()} value={form.payment_date} onChange={(e) => set({ payment_date: e.target.value })} /></Field>
              <Field label="Mode">
                <select className="input" value={form.mode} onChange={(e) => set({ mode: e.target.value })}>
                  {["CASH", "UPI", "BANK_TRANSFER", "CHEQUE"].map((m) => <option key={m} value={m}>{words(m)}</option>)}
                </select>
              </Field>
              <Field label="Reference number" hint={form.mode === "CASH" ? "Optional for cash" : "Required"}>
                <input className="input" required={form.mode !== "CASH"} maxLength={50} value={form.reference_number} onChange={(e) => set({ reference_number: e.target.value })} />
              </Field>
            </div>
            {form.customer_id && open.data && (open.data.length === 0 ? <Alert kind="info">This customer has no outstanding invoices.</Alert> : (
              <div>
                <p className="mb-1 text-sm font-medium">Allocation (leave blank to settle the oldest invoices first)</p>
                <div className="grid gap-3 sm:grid-cols-3">
                  {open.data.map((i) => (
                    <Field key={i.id} label={i.invoice_number} hint={`Outstanding ${inr(i.outstanding)}`}>
                      <input className="input" inputMode="decimal" value={allocations[i.id] ?? ""} onChange={(e) => setAllocations({ ...allocations, [i.id]: e.target.value })} />
                    </Field>
                  ))}
                </div>
              </div>
            ))}
            <Button type="submit" busy={action.busy}>Record payment</Button>
          </form>
        </Card>
      )}
      <Card title="Receipts">
        {payments.error ? <Alert>{payments.error}</Alert> : !payments.data ? <Loading /> : (
          <DataTable rows={payments.data} empty="No payments recorded." columns={[
            { key: "payment_number", label: "Receipt" }, { key: "payment_date", label: "Date", render: (r) => date(r.payment_date) },
            { key: "customer", label: "Customer" }, { key: "mode", label: "Mode", render: (r) => words(r.mode) },
            { key: "reference_number", label: "Reference" },
            { key: "allocations", label: "Allocated to", render: (r) => r.allocations.map((a: Row) => `${a.invoice_number}: ${inr(a.amount)}`).join(", ") },
            { key: "amount", label: "Amount", right: true, render: (r) => inr(r.amount) }]} />
        )}
      </Card>
    </>
  );
}

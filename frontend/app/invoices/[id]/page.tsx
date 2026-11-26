"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import History from "@/components/History";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Card, ConfirmButton, DataTable, Field, Loading, PageHeader, Stat, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty, requestId, today } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const user = useUser();
  const { data: invoice, error, reload } = useApi<Row>(`/invoices/${id}`);
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const [vehicle, setVehicle] = useState("");
  const [dispatchKey, setDispatchKey] = useState(requestId);
  const [credit, setCredit] = useState({ line: "", quantity: "", restock: true });
  const action = useAction();

  if (error) return <Alert>{error}</Alert>;
  if (!invoice) return <Loading />;
  const admin = user.role === "ADMIN";
  const remaining = (l: Row) => Number(l.quantity) - Number(l.dispatched_qty);
  const open = invoice.status === "POSTED" && invoice.items.some((l: Row) => remaining(l) > 0);
  const returnable = invoice.items.filter((l: Row) => Number(l.dispatched_qty) - Number(l.credited_qty) > 0);

  async function dispatch() {
    const lines = invoice!.items.filter((l: Row) => remaining(l) > 0)
      .map((l: Row) => ({ invoice_item_id: l.id, quantity: (quantities[l.id] ?? String(remaining(l))).trim() }))
      .filter((l: Row) => l.quantity !== "" && l.quantity !== "0");
    const ok = await action.run(async () => {
      const result = await api(`/invoices/${id}/dispatches`, "POST", { dispatch_date: today(), vehicle_number: vehicle || null, lines, client_request_id: dispatchKey });
      return `Dispatch ${result.dispatch_number} recorded and stock deducted.`;
    });
    if (ok) { setDispatchKey(requestId()); setQuantities({}); setVehicle(""); reload(); }
  }
  async function cancel(reason: string) {
    await action.run(async () => { await api(`/invoices/${id}/cancel`, "POST", { reason }); return "Invoice cancelled. The order is back to APPROVED."; });
    reload();
  }
  async function creditNote(reason: string) {
    await action.run(async () => {
      const note = await api(`/invoices/${id}/credit-notes`, "POST", { invoice_item_id: Number(credit.line), quantity: credit.quantity, restock: credit.restock, reason });
      return `Credit note ${note.credit_note_number} for ${inr(note.total_amount)} posted.`;
    });
    reload();
  }

  return (
    <>
      <PageHeader title={`Invoice ${invoice.invoice_number}`}
        subtitle={`${invoice.customer_name} · ${date(invoice.invoice_date)} · FY ${invoice.financial_year} · place of supply ${invoice.place_of_supply}`}
        actions={<>
          <Badge value={invoice.status} />
          <a className="rounded-md bg-slate-900 px-4 py-2 text-sm font-semibold text-white" href={`/api/invoices/${id}/pdf`} download>Download PDF</a>
        </>} />
      {action.banner}
      {invoice.status === "CANCELLED" && <Alert>Cancelled: {invoice.cancel_reason}</Alert>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Invoice total" value={inr(invoice.total_amount)} />
        <Stat label="Paid" value={inr(invoice.paid_amount)} />
        <Stat label="Credit notes" value={inr(invoice.credited_amount)} />
        <Stat label="Outstanding" value={inr(invoice.outstanding)} hint={`Due ${date(invoice.due_date)}`} />
      </div>
      <Card title="Lines" actions={<Link className="link text-sm" href={`/orders/${invoice.order_id}`}>Order {invoice.order_number}</Link>}>
        <DataTable search={false} rows={invoice.items} footer={{ taxable_amount: inr(invoice.taxable_amount), cgst_amount: inr(invoice.cgst_amount), sgst_amount: inr(invoice.sgst_amount), igst_amount: inr(invoice.igst_amount), total_amount: inr(invoice.total_amount) }} columns={[
          { key: "description", label: "Product" }, { key: "hsn_code", label: "HSN" },
          { key: "quantity", label: "Qty", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
          { key: "rate", label: "Rate", right: true, render: (r) => inr(r.rate) },
          { key: "taxable_amount", label: "Taxable", right: true, render: (r) => inr(r.taxable_amount) },
          { key: "cgst_amount", label: "CGST", right: true, render: (r) => inr(r.cgst_amount) },
          { key: "sgst_amount", label: "SGST", right: true, render: (r) => inr(r.sgst_amount) },
          { key: "igst_amount", label: "IGST", right: true, render: (r) => inr(r.igst_amount) },
          { key: "total_amount", label: "Total", right: true, render: (r) => inr(r.total_amount) },
          { key: "dispatched_qty", label: "Dispatched", right: true, render: (r) => qty(r.dispatched_qty) },
        ]} />
      </Card>

      {admin && open && (
        <Card title="Record dispatch">
          <div className="grid gap-3 sm:grid-cols-3">
            {invoice.items.filter((l: Row) => remaining(l) > 0).map((l: Row) => (
              <Field key={l.id} label={`${l.description}: quantity to dispatch`} hint={`${qty(remaining(l))} ${l.uom} remaining`}>
                <input className="input" inputMode="decimal" value={quantities[l.id] ?? String(remaining(l))} onChange={(e) => setQuantities({ ...quantities, [l.id]: e.target.value })} />
              </Field>
            ))}
            <Field label="Vehicle number (optional)"><input className="input" maxLength={20} value={vehicle} onChange={(e) => setVehicle(e.target.value)} /></Field>
          </div>
          <div className="mt-3">
            <ConfirmButton label="Dispatch goods" title="Record this dispatch?" message="Finished-goods stock will be reduced." onConfirm={dispatch} />
          </div>
        </Card>
      )}

      <Card title="Dispatch history">
        <DataTable search={false} rows={invoice.dispatches} empty="Nothing dispatched yet." columns={[
          { key: "dispatch_number", label: "Dispatch" }, { key: "dispatch_date", label: "Date", render: (r) => date(r.dispatch_date) },
          { key: "quantity", label: "Quantity", right: true, render: (r) => qty(r.quantity) }, { key: "vehicle_number", label: "Vehicle" }]} />
      </Card>

      {invoice.credit_notes.length > 0 && (
        <Card title="Credit notes">
          <DataTable search={false} rows={invoice.credit_notes} columns={[
            { key: "credit_note_number", label: "Number" }, { key: "note_date", label: "Date", render: (r) => date(r.note_date) },
            { key: "quantity", label: "Qty", right: true, render: (r) => qty(r.quantity) }, { key: "reason", label: "Reason" },
            { key: "total_amount", label: "Amount", right: true, render: (r) => inr(r.total_amount) }]} />
        </Card>
      )}

      {admin && invoice.status === "POSTED" && returnable.length > 0 && (
        <Card title="Sales return (credit note)">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Invoice line">
              <select className="input" value={credit.line} onChange={(e) => setCredit({ ...credit, line: e.target.value })}>
                <option value="">Select</option>
                {returnable.map((l: Row) => <option key={l.id} value={l.id}>{l.description}</option>)}
              </select>
            </Field>
            <Field label="Returned quantity"><input className="input" inputMode="decimal" value={credit.quantity} onChange={(e) => setCredit({ ...credit, quantity: e.target.value })} /></Field>
            <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={credit.restock} onChange={(e) => setCredit({ ...credit, restock: e.target.checked })} /> Goods are saleable: add back to stock</label>
          </div>
          <div className="mt-3">
            <ConfirmButton label="Post credit note" needsReason variant="secondary" disabled={!credit.line || !credit.quantity}
              title="Post a credit note?" message="This reduces the outstanding amount and cannot be undone." onConfirm={creditNote} />
          </div>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {admin && Number(invoice.outstanding) > 0 && <Link className="link" href={`/payments?customer=${invoice.customer_id}`}>Record payment</Link>}
        {admin && invoice.status === "POSTED" && invoice.dispatches.length === 0 && (
          <ConfirmButton label="Cancel invoice" variant="danger" needsReason title="Cancel this invoice?" message="The invoice is kept and marked cancelled; its number is not reused." onConfirm={cancel} />
        )}
      </div>
      <History entries={invoice.history} />
    </>
  );
}

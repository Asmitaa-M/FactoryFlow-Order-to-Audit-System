"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import History from "@/components/History";
import OrderLines, { apiLines, Line } from "@/components/OrderLines";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Button, Card, ConfirmButton, DataTable, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>();
  const user = useUser();
  const router = useRouter();
  const { data: order, error, loading, reload } = useApi<Row>(`/orders/${id}`);
  const products = useApi<Row[]>(order ? `/products?customer_id=${order.customer_id}` : null);
  const [edit, setEdit] = useState<Line[] | null>(null);
  const action = useAction();

  if (error) return <Alert>{error}</Alert>;
  if (!order) return <Loading />;
  const admin = user.role === "ADMIN";
  const canEdit = (admin && order.status === "SUBMITTED") || (user.role === "SALESMAN" && order.status === "DRAFT");
  const shortages: Row[] = (order.availability ?? []).filter((a: Row) => Number(a.shortage) > 0);
  const preview = order.tax_preview as Row;

  async function act(path: string, success: string, body?: unknown) {
    await action.run(async () => { await api(`/orders/${id}/${path}`, "POST", body); return success; });
    reload();
  }
  async function saveEdit() {
    const ok = await action.run(async () => {
      await api(`/orders/${id}`, "PUT", { version: order!.version, notes: order!.notes, lines: apiLines(edit!, admin, products.data ?? []) });
      return "Order updated.";
    });
    if (ok) { setEdit(null); reload(); }
  }

  return (
    <>
      <PageHeader title={order.order_number} subtitle={`${order.customer} · ${order.state} · ${date(order.order_date)} · ${order.salesman}`}
        actions={<Badge value={order.status} />} />
      {action.banner}
      {order.rejection_reason && <Alert>Rejected: {order.rejection_reason}</Alert>}
      {shortages.map((s) => (
        <Alert key={s.product_id} kind={order.status === "SUBMITTED" ? "error" : "warning"}>
          <strong>Insufficient stock</strong> of {s.product}: available {qty(s.available)} {s.uom}, required {qty(s.required)} {s.uom}, shortage {qty(s.shortage)} {s.uom}.
          {order.status === "SUBMITTED" && " This order cannot be approved until stock is available or the quantity is reduced."}
        </Alert>
      ))}

      <Card title="Items" actions={canEdit && !edit && (
        <Button variant="secondary" disabled={!products.data} onClick={() => setEdit(order.items.map((l: Row) => ({
          product_id: String(l.product_id), quantity: String(Number(l.quantity)), uom: "", rate: l.rate })))}>
          Edit {admin ? "quantities / prices" : "order"}
        </Button>)}>
        {edit ? (
          <div className="space-y-3">
            <OrderLines lines={edit} onChange={setEdit} products={products.data ?? []} editableRate={admin} />
            <div className="flex gap-2"><Button busy={action.busy} onClick={saveEdit}>Save changes</Button><Button variant="secondary" onClick={() => setEdit(null)}>Discard changes</Button></div>
          </div>
        ) : (
          <DataTable search={false} rows={order.items} footer={{ amount: inr(order.subtotal) }} columns={[
            { key: "product", label: "Product" },
            { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
            { key: "dispatched_qty", label: "Dispatched", right: true, render: (r) => qty(r.dispatched_qty) },
            { key: "rate", label: "Rate", right: true, render: (r) => inr(r.rate) },
            { key: "amount", label: "Amount", right: true, render: (r) => inr(r.amount) },
          ]} />
        )}
        {order.notes && <p className="mt-2 text-sm text-slate-600">Notes: {order.notes}</p>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        {order.availability && (
          <Card title="Finished-goods availability">
            <DataTable search={false} rows={order.availability} columns={[
              { key: "product", label: "Product" },
              { key: "on_hand", label: "On hand", right: true, render: (r) => qty(r.on_hand) },
              { key: "reserved_by_others", label: "Reserved for others", right: true, render: (r) => qty(r.reserved_by_others) },
              { key: "available", label: "Available", right: true, render: (r) => qty(r.available) },
              { key: "required", label: "Required", right: true, render: (r) => qty(r.required) },
            ]} />
          </Card>
        )}
        <Card title={`GST estimate (${preview.is_interstate ? "inter-state: IGST" : "intra-state: CGST + SGST"})`}>
          <dl className="grid grid-cols-2 gap-1 text-sm">
            {[["Taxable value", "taxable_amount"], ["CGST", "cgst_amount"], ["SGST", "sgst_amount"], ["IGST", "igst_amount"], ["Total", "total_amount"]].map(([l, k]) => (
              <div key={k} className="contents"><dt>{l}</dt><dd className="text-right tabular-nums">{inr(preview[k])}</dd></div>
            ))}
          </dl>
          <p className="mt-2 text-xs text-slate-500">Customer GSTIN: {order.customer_gstin ?? "Unregistered"} (demo values are fictional)</p>
        </Card>
      </div>

      <div className="flex flex-wrap gap-2">
        {order.status === "DRAFT" && ["SALESMAN", "ADMIN"].includes(user.role) && <Button busy={action.busy} onClick={() => act("submit", "Order submitted.")}>Submit order</Button>}
        {admin && order.status === "SUBMITTED" && !edit && (
          <ConfirmButton label="Approve" title="Approve this order?" message="Stock will be reserved for this order."
            onConfirm={() => act("approve", "Order approved and stock reserved.")} />
        )}
        {admin && ["SUBMITTED", "APPROVED"].includes(order.status) && !edit && (
          <ConfirmButton label="Reject" variant="danger" needsReason title="Reject this order?" message="The salesman will see the reason."
            onConfirm={(reason) => act("reject", "Order rejected.", { reason })} />
        )}
        {admin && order.status === "APPROVED" && (
          <ConfirmButton label="Generate invoice" title="Generate GST invoice?" message={`A tax invoice for ${inr(preview.total_amount)} will be posted. Posted invoices cannot be deleted.`}
            onConfirm={async () => {
              await action.run(async () => { const invoice = await api(`/orders/${id}/invoice`, "POST"); router.push(`/invoices/${invoice.id}`); });
            }} />
        )}
        {user.role !== "SALESMAN" && order.invoices.map((i: Row) => (
          <Link key={i.id} className="link self-center" href={`/invoices/${i.id}`}>Invoice {i.invoice_number} ({i.status.toLowerCase()})</Link>
        ))}
        {loading && <span className="self-center text-sm text-slate-500">Refreshing…</span>}
      </div>
      <History entries={order.history} />
    </>
  );
}

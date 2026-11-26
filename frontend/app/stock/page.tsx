"use client";
import { FormEvent, useState } from "react";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Button, Card, DataTable, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty, words } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

const blank = { item_id: "", kind: "ADJUSTMENT", quantity: "", unit_cost: "", reason: "" };

export default function Stock() {
  const user = useUser();
  const stock = useApi<Row[]>("/stock");
  const check = useApi<Row>("/stock/reconciliation");
  const [filter, setFilter] = useState({ item_id: "", date_from: "", date_to: "" });
  const query = new URLSearchParams(Object.entries(filter).filter(([, v]) => v)).toString();
  const ledger = useApi<Row[]>(`/stock/movements${query ? `?${query}` : ""}`);
  const [form, setForm] = useState(blank);
  const action = useAction();

  async function adjust(event: FormEvent) {
    event.preventDefault();
    const ok = await action.run(async () => {
      const r = await api("/stock/adjustments", "POST", { ...form, item_id: Number(form.item_id), unit_cost: form.unit_cost || null });
      return `Adjustment ${r.adjustment_number} posted.`;
    });
    if (ok) { setForm(blank); stock.reload(); ledger.reload(); check.reload(); }
  }

  if (stock.error) return <Alert>{stock.error}</Alert>;
  if (!stock.data) return <Loading />;
  return (
    <>
      <PageHeader title="Stock" subtitle="Balances change only through stock movements" />
      {check.data && (check.data.reconciled
        ? <Alert kind="success">Reconciled: every balance equals the sum of its ledger entries.</Alert>
        : <Alert>Ledger mismatch: {check.data.differences.map((d: Row) => d.item).join(", ")}</Alert>)}
      {action.banner}
      {["RAW", "PACKAGING", "FINISHED"].map((type) => (
        <Card key={type} title={{ RAW: "Raw materials", PACKAGING: "Packaging materials", FINISHED: "Finished goods" }[type]}>
          <DataTable search={false} rows={stock.data!.filter((s) => s.item_type === type)} columns={[
            { key: "name", label: "Item" },
            { key: "qty_on_hand", label: "On hand", right: true, render: (r) => <span data-testid={`qty-${r.code}`}>{qty(r.qty_on_hand)} {r.base_uom}</span> },
            ...(type === "FINISHED" ? [{ key: "reserved", label: "Reserved", right: true, render: (r: Row) => qty(r.reserved) }, { key: "available", label: "Available", right: true, render: (r: Row) => qty(r.available) }] : []),
            { key: "avg_cost", label: "Avg cost", right: true, render: (r) => inr(r.avg_cost) },
            { key: "stock_value", label: "Value", right: true, render: (r) => inr(r.stock_value) },
            { key: "low_stock", label: "Level", render: (r) => <Badge value={r.low_stock ? "LOW" : "OK"} /> },
          ]} />
        </Card>
      ))}
      {user.role === "ADMIN" && (
        <Card title="Stock adjustment or damaged stock">
          <form onSubmit={adjust} className="grid gap-3 sm:grid-cols-3">
            <Field label="Item"><select className="input" required value={form.item_id} onChange={(e) => setForm({ ...form, item_id: e.target.value })}><option value="">Select</option>{stock.data.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Type"><select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="ADJUSTMENT">Count adjustment</option><option value="DAMAGED">Damaged stock</option></select></Field>
            <Field label="Quantity" hint={form.kind === "ADJUSTMENT" ? "Negative to reduce" : "Quantity damaged"}><input className="input" required value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} /></Field>
            <Field label="Unit cost (₹, optional)" hint="Only for increases; defaults to average"><input className="input" inputMode="decimal" value={form.unit_cost} onChange={(e) => setForm({ ...form, unit_cost: e.target.value })} /></Field>
            <Field label="Reason"><input className="input" required maxLength={300} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
            <div className="self-end"><Button type="submit" busy={action.busy}>Post adjustment</Button></div>
          </form>
        </Card>
      )}
      <Card title="Stock ledger">
        <div className="mb-3 grid gap-3 sm:grid-cols-3">
          <Field label="Item"><select className="input" value={filter.item_id} onChange={(e) => setFilter({ ...filter, item_id: e.target.value })}><option value="">All items</option>{stock.data.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="From"><input className="input" type="date" value={filter.date_from} onChange={(e) => setFilter({ ...filter, date_from: e.target.value })} /></Field>
          <Field label="To"><input className="input" type="date" value={filter.date_to} onChange={(e) => setFilter({ ...filter, date_to: e.target.value })} /></Field>
        </div>
        {ledger.error ? <Alert>{ledger.error}</Alert> : !ledger.data ? <Loading /> : (
          <DataTable rows={ledger.data} empty="No movements in this period." columns={[
            { key: "movement_date", label: "Date", render: (r) => date(r.movement_date) }, { key: "item", label: "Item" },
            { key: "movement_type", label: "Movement", render: (r) => words(r.movement_type) },
            { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
            { key: "balance_after", label: "Balance", right: true, render: (r) => qty(r.balance_after) },
            { key: "value", label: "Value", right: true, render: (r) => inr(r.value) },
            { key: "source_number", label: "Source document", render: (r) => <span title={words(r.source_type)}>{r.source_number}</span> },
            { key: "batch_number", label: "Batch" }, { key: "user", label: "User" }]} />
        )}
      </Card>
    </>
  );
}

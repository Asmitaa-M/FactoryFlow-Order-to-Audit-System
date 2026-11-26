"use client";
import { FormEvent, useEffect, useState } from "react";
import { useUser } from "@/components/Shell";
import { Alert, Button, Card, ConfirmButton, DataTable, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty, requestId, today } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

const blankLine = { item_id: "", quantity: "", uom: "", rate: "", tax_rate_pct: "0" };

export default function Purchases() {
  const user = useUser();
  const canEnter = ["ADMIN", "PRODUCTION"].includes(user.role);
  const purchases = useApi<Row[]>("/purchases");
  const suppliers = useApi<Row[]>("/suppliers");
  const items = useApi<Row[]>("/items");
  const units = useApi<Row>("/units");
  const [head, setHead] = useState({ supplier_id: "", supplier_invoice_no: "", purchase_date: "" });
  const [lines, setLines] = useState([blankLine]);
  const [key, setKey] = useState(requestId);
  const [ret, setRet] = useState({ line: "", quantity: "" });
  const action = useAction();
  useEffect(() => setHead((h) => ({ ...h, purchase_date: today() })), []);

  const materials = (items.data ?? []).filter((i) => i.item_type !== "FINISHED" && i.is_active);
  const unitsFor = (itemId: string): string[] => {
    const item = materials.find((i) => String(i.id) === itemId);
    if (!item || !units.data) return [];
    const dimension = units.data.units.find((u: Row) => u.code === item.base_uom)?.dimension;
    const same = units.data.units.filter((u: Row) => u.dimension === dimension && dimension !== "COUNT").map((u: Row) => u.code);
    return same.length ? same : [item.base_uom];
  };
  const setLine = (i: number, patch: Partial<typeof blankLine>) => setLines(lines.map((l, n) => (n === i ? { ...l, ...patch } : l)));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const ok = await action.run(async () => {
      const p = await api("/purchases", "POST", {
        ...head, supplier_id: Number(head.supplier_id), client_request_id: key,
        lines: lines.map((l) => ({ ...l, item_id: Number(l.item_id), uom: l.uom || null, tax_rate_pct: l.tax_rate_pct || "0" })),
      });
      return `Purchase ${p.purchase_number} received into stock (${inr(p.total_amount)}).`;
    });
    if (ok) { setHead({ supplier_id: "", supplier_invoice_no: "", purchase_date: today() }); setLines([blankLine]); setKey(requestId()); purchases.reload(); items.reload(); }
  }
  async function postReturn(reason: string) {
    await action.run(async () => {
      const r = await api("/purchase-returns", "POST", { purchase_item_id: Number(ret.line), quantity: ret.quantity, reason });
      return `Purchase return ${r.return_number} posted.`;
    });
    purchases.reload();
  }

  const rows = (purchases.data ?? []).flatMap((p) => p.items.map((l: Row) => ({ ...l, number: p.purchase_number, supplier: p.supplier, bill: p.supplier_invoice_no, date: p.purchase_date })));

  return (
    <>
      <PageHeader title="Purchases" subtitle="Entry and goods receipt; stock is valued at weighted average (tax excluded)" />
      {action.banner}
      {canEnter && (
        <Card title="New purchase">
          <form onSubmit={submit} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Supplier">
                <select className="input" required value={head.supplier_id} onChange={(e) => setHead({ ...head, supplier_id: e.target.value })}>
                  <option value="">Select supplier</option>
                  {(suppliers.data ?? []).filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </Field>
              <Field label="Supplier invoice number"><input className="input" required maxLength={40} value={head.supplier_invoice_no} onChange={(e) => setHead({ ...head, supplier_invoice_no: e.target.value })} /></Field>
              <Field label="Purchase date"><input className="input" type="date" required max={today()} value={head.purchase_date} onChange={(e) => setHead({ ...head, purchase_date: e.target.value })} /></Field>
            </div>
            {lines.map((line, i) => (
              <fieldset key={i} className="grid grid-cols-2 gap-3 rounded-md border border-slate-200 p-3 sm:grid-cols-6">
                <div className="col-span-2">
                  <Field label="Material">
                    <select className="input" required value={line.item_id} onChange={(e) => setLine(i, { item_id: e.target.value, uom: "" })}>
                      <option value="">Select material</option>
                      {materials.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </select>
                  </Field>
                </div>
                <Field label="Quantity"><input className="input" required inputMode="decimal" value={line.quantity} onChange={(e) => setLine(i, { quantity: e.target.value })} /></Field>
                <Field label="Unit">
                  <select className="input" value={line.uom || materials.find((m) => String(m.id) === line.item_id)?.base_uom || ""} onChange={(e) => setLine(i, { uom: e.target.value })}>
                    {unitsFor(line.item_id).map((u) => <option key={u}>{u}</option>)}
                  </select>
                </Field>
                <Field label="Rate per unit (₹)"><input className="input" required inputMode="decimal" value={line.rate} onChange={(e) => setLine(i, { rate: e.target.value })} /></Field>
                <Field label="Tax %"><input className="input" inputMode="decimal" value={line.tax_rate_pct} onChange={(e) => setLine(i, { tax_rate_pct: e.target.value })} /></Field>
              </fieldset>
            ))}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" busy={action.busy}>Receive purchase</Button>
              <Button variant="secondary" onClick={() => setLines([...lines, blankLine])}>Add line</Button>
              {lines.length > 1 && <Button variant="secondary" onClick={() => setLines(lines.slice(0, -1))}>Remove last line</Button>}
            </div>
          </form>
        </Card>
      )}
      <Card title="Purchase lines">
        {purchases.error ? <Alert>{purchases.error}</Alert> : !purchases.data ? <Loading /> : (
          <DataTable rows={rows} empty="No purchases recorded." columns={[
            { key: "number", label: "Purchase" }, { key: "date", label: "Date", render: (r) => date(r.date) }, { key: "supplier", label: "Supplier" },
            { key: "bill", label: "Supplier invoice" }, { key: "item", label: "Item" },
            { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
            { key: "rate", label: "Rate", right: true, render: (r) => inr(r.rate) },
            { key: "taxable_amount", label: "Taxable", right: true, render: (r) => inr(r.taxable_amount) },
            { key: "tax_amount", label: "Tax", right: true, render: (r) => inr(r.tax_amount) }]} />
        )}
      </Card>
      {user.role === "ADMIN" && rows.length > 0 && (
        <Card title="Return goods to supplier">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Purchase line">
              <select className="input" value={ret.line} onChange={(e) => setRet({ ...ret, line: e.target.value })}>
                <option value="">Select</option>
                {rows.map((r) => <option key={r.id} value={r.id}>{r.number} · {r.item}</option>)}
              </select>
            </Field>
            <Field label="Quantity (stock unit)"><input className="input" inputMode="decimal" value={ret.quantity} onChange={(e) => setRet({ ...ret, quantity: e.target.value })} /></Field>
            <div className="self-end">
              <ConfirmButton label="Post return" variant="secondary" needsReason disabled={!ret.line || !ret.quantity} title="Post purchase return?" message="Stock leaves at the current weighted-average rate." onConfirm={postReturn} />
            </div>
          </div>
        </Card>
      )}
    </>
  );
}

"use client";
import { useState } from "react";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Button, Card, ConfirmButton, DataTable, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty, today } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

interface Line { item_id: string; quantity: string; standard_rate: string; one_per_output: boolean }

export default function Boms() {
  const user = useUser();
  const boms = useApi<Row[]>("/boms");
  const items = useApi<Row[]>("/items");
  const [draft, setDraft] = useState<{ product_id: string; batch_output_qty: string; expected_yield_pct: string; lines: Line[] } | null>(null);
  const action = useAction();
  const setLine = (i: number, patch: Partial<Line>) => setDraft({ ...draft!, lines: draft!.lines.map((l, n) => (n === i ? { ...l, ...patch } : l)) });

  function newVersion(b: Row) {
    setDraft({ product_id: String(b.product_id), batch_output_qty: String(Number(b.batch_output_qty)), expected_yield_pct: b.expected_yield_pct,
      lines: b.items.map((l: Row) => ({ item_id: String(l.item_id), quantity: String(Number(l.quantity)), standard_rate: String(Number(l.standard_rate)), one_per_output: l.one_per_output })) });
  }
  async function save() {
    const ok = await action.run(async () => {
      const bom = await api("/boms", "POST", { ...draft!, product_id: Number(draft!.product_id), effective_from: today(), lines: draft!.lines.map((l) => ({ ...l, item_id: Number(l.item_id) })) });
      return `BOM version ${bom.version} is now active.`;
    });
    if (ok) { setDraft(null); boms.reload(); }
  }

  if (boms.error) return <Alert>{boms.error}</Alert>;
  if (!boms.data) return <Loading />;
  const materials = (items.data ?? []).filter((i) => i.item_type !== "FINISHED");
  return (
    <>
      <PageHeader title="Bills of materials" subtitle="Versions are never edited; changes create a new version" />
      {action.banner}
      {draft && (
        <Card title="New BOM version">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Standard batch output"><input className="input" value={draft.batch_output_qty} onChange={(e) => setDraft({ ...draft, batch_output_qty: e.target.value })} /></Field>
            <Field label="Expected yield %"><input className="input" value={draft.expected_yield_pct} onChange={(e) => setDraft({ ...draft, expected_yield_pct: e.target.value })} /></Field>
          </div>
          {draft.lines.map((l, i) => (
            <fieldset key={i} className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Field label="Material"><select className="input" value={l.item_id} onChange={(e) => setLine(i, { item_id: e.target.value })}><option value="">Select</option>{materials.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.base_uom})</option>)}</select></Field>
              <Field label="Quantity per batch"><input className="input" value={l.quantity} onChange={(e) => setLine(i, { quantity: e.target.value })} /></Field>
              <Field label="Standard rate (₹)"><input className="input" value={l.standard_rate} onChange={(e) => setLine(i, { standard_rate: e.target.value })} /></Field>
              <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={l.one_per_output} onChange={(e) => setLine(i, { one_per_output: e.target.checked })} /> One per good unit</label>
            </fieldset>
          ))}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setDraft({ ...draft, lines: [...draft.lines, { item_id: "", quantity: "", standard_rate: "0", one_per_output: false }] })}>Add line</Button>
            <Button variant="secondary" disabled={draft.lines.length === 1} onClick={() => setDraft({ ...draft, lines: draft.lines.slice(0, -1) })}>Remove last line</Button>
            <ConfirmButton label="Save new version" title="Activate a new BOM version?" message="Future runs will use it. Past runs keep their version." onConfirm={save} />
            <Button variant="secondary" onClick={() => setDraft(null)}>Discard</Button>
          </div>
        </Card>
      )}
      {boms.data.map((b) => (
        <Card key={b.id} title={`${b.product} · version ${b.version} · effective ${date(b.effective_from)}`}
          actions={<span className="flex items-center gap-2"><Badge value={b.is_active ? "ACTIVE" : "SUPERSEDED"} />{user.role === "ADMIN" && b.is_active && <Button variant="secondary" onClick={() => newVersion(b)}>New version</Button>}</span>}>
          <p className="mb-2 text-sm text-slate-600">Batch {qty(b.batch_output_qty)} · expected output {qty(b.expected_output)} (yield {qty(b.expected_yield_pct)}%)</p>
          <DataTable search={false} rows={b.items} footer={{ standard_cost: inr(b.standard_material_cost) }} columns={[
            { key: "item", label: "Material" }, { key: "item_type", label: "Category" },
            { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
            { key: "standard_rate", label: "Standard rate", right: true, render: (r) => inr(r.standard_rate) },
            { key: "standard_cost", label: "Standard cost", right: true, render: (r) => inr(r.standard_cost) }]} />
        </Card>
      ))}
    </>
  );
}

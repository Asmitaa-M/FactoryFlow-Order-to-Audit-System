"use client";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { Alert, Button, Card, ConfirmButton, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { inr, qty, requestId, today } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

type Used = Record<number, { actual: string; damaged: string }>;

export default function NewRun() {
  const router = useRouter();
  const products = useApi<Row[]>("/products");
  const [head, setHead] = useState({ product_id: "", batch_size: "200", production_date: "" });
  const [plan, setPlan] = useState<Row | null>(null);
  const [used, setUsed] = useState<Used>({});
  const [out, setOut] = useState({ good_output: "", labour_cost: "", utility_cost: "", other_cost: "", notes: "" });
  const [key] = useState(requestId);
  const action = useAction();
  useEffect(() => setHead((h) => ({ ...h, production_date: today() })), []);

  const changeHead = (patch: Partial<typeof head>) => { setHead({ ...head, ...patch }); setPlan(null); };

  async function load(event: FormEvent) {
    event.preventDefault();
    await action.run(async () => {
      const result = await api<Row>("/production/plan", "POST", { ...head, product_id: Number(head.product_id) });
      setPlan(result);
      setUsed(Object.fromEntries(result.lines.map((l: Row) => [l.item_id, { actual: "", damaged: "" }])));
    });
  }

  async function post() {
    await action.run(async () => {
      const run = await api("/production-runs", "POST", {
        product_id: Number(head.product_id), batch_size: head.batch_size, production_date: head.production_date,
        good_output: out.good_output, labour_cost: out.labour_cost || "0", utility_cost: out.utility_cost || "0",
        other_cost: out.other_cost || "0", notes: out.notes || null, client_request_id: key,
        consumption: plan!.lines.map((l: Row) => ({ item_id: l.item_id, actual_qty: used[l.item_id].actual, damaged_qty: used[l.item_id].damaged || "0" })),
      });
      router.push(`/production/${run.id}`);
    });
  }

  if (products.error) return <Alert>{products.error}</Alert>;
  if (!products.data) return <Loading />;
  const complete = plan && out.good_output && plan.lines.every((l: Row) => used[l.item_id]?.actual !== "");

  return (
    <>
      <PageHeader title="New production run" subtitle="Plan from the BOM, then record what actually happened" />
      {action.banner}
      <Card title="1. Batch">
        <form onSubmit={load} className="grid gap-3 sm:grid-cols-4">
          <Field label="Product">
            <select className="input" required value={head.product_id} onChange={(e) => changeHead({ product_id: e.target.value })}>
              <option value="">Select product</option>
              {products.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label="Batch size (units)"><input className="input" required inputMode="numeric" value={head.batch_size} onChange={(e) => changeHead({ batch_size: e.target.value })} /></Field>
          <Field label="Production date"><input className="input" type="date" required max={today()} value={head.production_date} onChange={(e) => changeHead({ production_date: e.target.value })} /></Field>
          <div className="self-end"><Button type="submit" busy={action.busy}>Load BOM plan</Button></div>
        </form>
      </Card>
      {plan && (
        <>
          <Card title={`2. Actual consumption · BOM v${plan.bom_version} · expected output ${qty(plan.expected_output)}`}>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200">
                <thead><tr>{["Material", "Planned", "In stock", "Actually used", "Damaged"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {plan.lines.map((l: Row) => (
                    <tr key={l.item_id}>
                      <td className="td">{l.item}{l.one_per_output && <span className="block text-xs text-slate-500">good units only; damaged separately</span>}</td>
                      <td className="td tabular-nums">{qty(l.planned_qty)} {l.uom}</td>
                      <td className={`td tabular-nums ${Number(l.shortage_qty) > 0 ? "font-semibold text-red-700" : ""}`}>{qty(l.available_qty)}{Number(l.shortage_qty) > 0 && ` (short ${qty(l.shortage_qty)})`}</td>
                      {(["actual", "damaged"] as const).map((field) => (
                        <td key={field} className="td">
                          <input className="input min-w-24" inputMode="decimal" aria-label={`${l.item} ${field}`} placeholder={field === "damaged" ? "0" : l.uom}
                            value={used[l.item_id]?.[field] ?? ""} onChange={(e) => setUsed({ ...used, [l.item_id]: { ...used[l.item_id], [field]: e.target.value } })} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="3. Output and direct costs">
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Actual good output"><input className="input" inputMode="numeric" value={out.good_output} onChange={(e) => setOut({ ...out, good_output: e.target.value })} /></Field>
              <Field label="Labour (₹)"><input className="input" inputMode="decimal" value={out.labour_cost} onChange={(e) => setOut({ ...out, labour_cost: e.target.value })} /></Field>
              <Field label="Gas / power (₹)"><input className="input" inputMode="decimal" value={out.utility_cost} onChange={(e) => setOut({ ...out, utility_cost: e.target.value })} /></Field>
              <Field label="Other overheads (₹)"><input className="input" inputMode="decimal" value={out.other_cost} onChange={(e) => setOut({ ...out, other_cost: e.target.value })} /></Field>
            </div>
            <div className="mt-3"><Field label="Notes (optional)"><input className="input" maxLength={500} value={out.notes} onChange={(e) => setOut({ ...out, notes: e.target.value })} /></Field></div>
            <div className="mt-3">
              <ConfirmButton label="Post production run" disabled={!complete} title="Post this production run?"
                message={`Stock will be updated for ${qty(out.good_output || "0")} good units (labour ${inr(out.labour_cost || "0")}). A posted run cannot be edited.`} onConfirm={post} />
            </div>
          </Card>
        </>
      )}
    </>
  );
}

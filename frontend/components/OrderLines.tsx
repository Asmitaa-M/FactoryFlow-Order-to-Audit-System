"use client";
import { Button, Field } from "@/components/ui";
import { amount } from "@/lib/decimal";
import { inr, qty } from "@/lib/format";
import type { Row } from "@/types";

export interface Line { product_id: string; quantity: string; uom: string; rate: string }
export const emptyLine: Line = { product_id: "", quantity: "", uom: "", rate: "" };

export function lineAmount(line: Line, product?: Row): string | null {
  if (!product) return null;
  const factor = line.uom && line.uom !== product.uom ? product.conversions[line.uom] : "1";
  return amount(line.quantity, line.rate || product.price || "", String(factor));
}

/** Body lines for the API. A rate is sent only when set, so the server's price list applies otherwise. */
export function apiLines(lines: Line[], sendRate: boolean, products: Row[]) {
  return lines.map((l) => {
    const product = products.find((p) => String(p.id) === l.product_id);
    return {
      product_id: Number(l.product_id), quantity: l.quantity, ...(l.uom ? { uom: l.uom } : {}),
      ...(sendRate ? { rate: l.rate || product?.price } : {}),
    };
  });
}

export default function OrderLines({ lines, onChange, products, editableRate }:
  { lines: Line[]; onChange: (lines: Line[]) => void; products: Row[]; editableRate: boolean }) {
  const set = (i: number, patch: Partial<Line>) => onChange(lines.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  return (
    <div className="space-y-3">
      {lines.map((line, i) => {
        const product = products.find((p) => String(p.id) === line.product_id);
        return (
          <fieldset key={i} className="grid grid-cols-2 gap-3 rounded-md border border-slate-200 p-3 sm:grid-cols-6">
            <div className="col-span-2">
              <Field label="Product">
                <select className="input" required value={line.product_id} onChange={(e) => set(i, { product_id: e.target.value, uom: "", rate: "" })}>
                  <option value="">Select product</option>
                  {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </Field>
            </div>
            <Field label="Quantity">
              <input className="input" required inputMode="decimal" pattern="\d+(\.\d{1,4})?" value={line.quantity} onChange={(e) => set(i, { quantity: e.target.value })} />
            </Field>
            <Field label="Unit">
              <select className="input" value={line.uom || product?.uom || ""} onChange={(e) => set(i, { uom: e.target.value === product?.uom ? "" : e.target.value })}>
                {(product?.units ?? [""]).map((u: string) => <option key={u} value={u}>{u}{product && u && u !== product.uom ? ` (${qty(product.conversions[u])} ${product.uom})` : ""}</option>)}
              </select>
            </Field>
            <Field label={`Price per ${product?.uom ?? "unit"}`}>
              <input className="input" inputMode="decimal" readOnly={!editableRate} value={line.rate || product?.price || ""} onChange={(e) => set(i, { rate: e.target.value })} />
            </Field>
            <div className="flex items-end justify-between gap-2">
              <p className="pb-2 text-sm font-semibold tabular-nums">{inr(lineAmount(line, product))}</p>
              {lines.length > 1 && <Button variant="secondary" aria-label={`Remove line ${i + 1}`} onClick={() => onChange(lines.filter((_, n) => n !== i))}>✕</Button>}
            </div>
          </fieldset>
        );
      })}
      <Button variant="secondary" onClick={() => onChange([...lines, emptyLine])}>Add product</Button>
    </div>
  );
}

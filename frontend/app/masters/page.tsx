"use client";
import { FormEvent, useState } from "react";
import { Alert, Button, Card, DataTable, Field, Loading, PageHeader, useAction } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty, today, words } from "@/lib/format";
import { api } from "@/services/api";
import type { Row } from "@/types";

interface Spec { name: string; label: string; type?: "select" | "checkbox" | "date"; options?: [string, string][]; optional?: boolean; initial?: string | boolean; createOnly?: boolean; editOnly?: boolean }

/** One form + table for a master list. Editing is offered where the API supports PUT. */
function Master({ path, title, specs, columns, editable, onSaved }:
  { path: string; title: string; specs: Spec[]; columns: any[]; editable?: boolean; onSaved?: () => void }) {
  const list = useApi<Row[]>(path);
  const blank = () => Object.fromEntries(specs.map((s) => [s.name, s.initial ?? (s.type === "checkbox" ? false : "")]));
  const [form, setForm] = useState<Row>(blank);
  const [editing, setEditing] = useState<number | null>(null);
  const action = useAction();
  const shown = specs.filter((s) => (editing ? !s.createOnly : !s.editOnly));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = Object.fromEntries(shown.map((s) => [s.name, form[s.name] === "" && s.optional ? null : form[s.name]]));
    const ok = await action.run(async () => {
      await api(editing ? `${path}/${editing}` : path, editing ? "PUT" : "POST", body);
      return editing ? "Changes saved." : "Record created.";
    });
    if (ok) { setForm(blank()); setEditing(null); list.reload(); onSaved?.(); }
  }
  function startEdit(row: Row) {
    setEditing(row.id);
    setForm(Object.fromEntries(specs.map((s) => [s.name, s.type === "checkbox" ? row[s.name] : String(row[s.name] ?? "")])));
  }

  return (
    <Card title={title}>
      <div className="space-y-3">
        {action.banner}
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {shown.map((s) => s.type === "checkbox" ? (
            <label key={s.name} className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={!!form[s.name]} onChange={(e) => setForm({ ...form, [s.name]: e.target.checked })} /> {s.label}</label>
          ) : (
            <Field key={s.name} label={s.label}>
              {s.type === "select" ? (
                <select className="input" required={!s.optional} value={form[s.name]} onChange={(e) => setForm({ ...form, [s.name]: e.target.value })}>
                  <option value="">{s.optional ? "None / general" : "Select"}</option>
                  {s.options!.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              ) : (
                <input className="input" type={s.type ?? "text"} required={!s.optional} value={form[s.name]} onChange={(e) => setForm({ ...form, [s.name]: e.target.value })} />
              )}
            </Field>
          ))}
          <div className="flex items-end gap-2">
            <Button type="submit" busy={action.busy}>{editing ? "Save" : "Add"}</Button>
            {editing && <Button variant="secondary" onClick={() => { setEditing(null); setForm(blank()); }}>Stop editing</Button>}
          </div>
        </form>
        {list.error ? <Alert>{list.error}</Alert> : !list.data ? <Loading /> : (
          <DataTable rows={list.data} columns={editable ? [...columns, { key: "edit", label: "", render: (r: Row) => <button className="link text-sm" onClick={() => startEdit(r)}>Edit</button> }] : columns} />
        )}
      </div>
    </Card>
  );
}

const yesNo = (r: Row) => (r.is_active ? "Yes" : "No");
const TABS = ["Customers", "Suppliers", "Items", "Prices", "Unit conversions"] as const;

function Conversions({ items, units }: { items: Row[]; units: Row }) {
  const fresh = useApi<Row>("/units");
  const [form, setForm] = useState({ item_id: "", from_uom: "CTN", to_uom: "PKT", factor: "" });
  const action = useAction();
  async function submit(event: FormEvent) {
    event.preventDefault();
    const ok = await action.run(async () => { await api("/unit-conversions", "POST", { ...form, item_id: form.item_id ? Number(form.item_id) : null }); return "Conversion added."; });
    if (ok) fresh.reload();
  }
  const codes = units.units.map((u: Row) => u.code);
  return (
    <Card title="Unit conversions (1 from-unit = factor × to-unit)">
      {action.banner}
      <form onSubmit={submit} className="mb-3 grid gap-3 sm:grid-cols-5">
        <Field label="Item"><select className="input" value={form.item_id} onChange={(e) => setForm({ ...form, item_id: e.target.value })}><option value="">All items</option>{items.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</select></Field>
        {(["from_uom", "to_uom"] as const).map((k) => <Field key={k} label={k === "from_uom" ? "From" : "To"}><select className="input" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>{codes.map((c: string) => <option key={c}>{c}</option>)}</select></Field>)}
        <Field label="Factor"><input className="input" required value={form.factor} onChange={(e) => setForm({ ...form, factor: e.target.value })} /></Field>
        <div className="self-end"><Button type="submit" busy={action.busy}>Add</Button></div>
      </form>
      <DataTable rows={(fresh.data ?? units).conversions} columns={[
        { key: "item", label: "Item", render: (r) => r.item ?? "All items" }, { key: "from_uom", label: "From" }, { key: "to_uom", label: "To" },
        { key: "factor", label: "Factor", right: true, render: (r) => qty(r.factor) }]} />
    </Card>
  );
}

export default function Masters() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Customers");
  const salesmen = useApi<Row[]>("/salesmen");
  const items = useApi<Row[]>("/items");
  const units = useApi<Row>("/units");
  if (!salesmen.data || !items.data || !units.data) return salesmen.error || items.error ? <Alert>{salesmen.error || items.error}</Alert> : <Loading />;
  const party: Spec[] = [
    { name: "code", label: "Code" }, { name: "name", label: "Name" }, { name: "address", label: "Address" }, { name: "state", label: "State" },
    { name: "gstin", label: "GSTIN (dummy in demo)", optional: true }, { name: "phone", label: "Phone", optional: true },
    { name: "is_active", label: "Active", type: "checkbox", initial: true },
  ];
  const itemOptions = items.data.filter((i) => i.item_type === "FINISHED").map((i) => [String(i.id), i.name] as [string, string]);

  return (
    <>
      <PageHeader title="Masters" />
      <div className="flex flex-wrap gap-2" role="tablist">
        {TABS.map((t) => <Button key={t} role="tab" aria-selected={tab === t} variant={tab === t ? "primary" : "secondary"} onClick={() => setTab(t)}>{t}</Button>)}
      </div>
      {tab === "Customers" && <Master key="c" path="/customers" title="Customers" editable
        specs={[...party,
          { name: "state_code", label: "GST state code" },
          { name: "customer_type", label: "Type", type: "select", options: [["RETAILER", "Retailer"], ["DISTRIBUTOR", "Distributor"]] },
          { name: "payment_terms_days", label: "Payment terms (days)", initial: "30" },
          { name: "salesman_id", label: "Salesman", type: "select", optional: true, options: salesmen.data.map((s) => [String(s.id), s.full_name]) }]}
        columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "state", label: "State" }, { key: "gstin", label: "GSTIN" },
          { key: "customer_type", label: "Type" }, { key: "salesman_id", label: "Salesman", render: (r: Row) => salesmen.data!.find((s) => s.id === r.salesman_id)?.full_name ?? "—" },
          { key: "is_active", label: "Active", render: yesNo }]} />}
      {tab === "Suppliers" && <Master key="s" path="/suppliers" title="Suppliers" editable specs={party}
        columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "state", label: "State" }, { key: "gstin", label: "GSTIN" }, { key: "is_active", label: "Active", render: yesNo }]} />}
      {tab === "Items" && <Master key="i" path="/items" title="Products, raw and packaging materials" editable onSaved={items.reload}
        specs={[
          { name: "code", label: "Code", createOnly: true }, { name: "name", label: "Name" },
          { name: "item_type", label: "Category", type: "select", createOnly: true, options: [["FINISHED", "Finished product"], ["RAW", "Raw material"], ["PACKAGING", "Packaging"]] },
          { name: "base_uom", label: "Stock unit", type: "select", createOnly: true, options: units.data.units.map((u: Row) => [u.code, u.name]) },
          { name: "reorder_level", label: "Reorder level", initial: "0" },
          { name: "hsn_code", label: "HSN code (products)", optional: true, createOnly: true },
          { name: "pack_size", label: "Pack size (products)", optional: true, createOnly: true },
          { name: "is_active", label: "Active", type: "checkbox", initial: true, editOnly: true }]}
        columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "item_type", label: "Category", render: (r: Row) => words(r.item_type) },
          { key: "base_uom", label: "Unit" }, { key: "reorder_level", label: "Reorder level", render: (r: Row) => qty(r.reorder_level) }, { key: "is_active", label: "Active", render: yesNo }]} />}
      {tab === "Prices" && <Master key="p" path="/prices" title="Product price lists (new price = new effective date)"
        specs={[
          { name: "product_id", label: "Product", type: "select", options: itemOptions },
          { name: "customer_type", label: "Customer type", type: "select", optional: true, options: [["RETAILER", "Retailer"], ["DISTRIBUTOR", "Distributor"]] },
          { name: "price", label: "Price before GST (₹)" }, { name: "effective_from", label: "Effective from", type: "date", initial: today() }]}
        columns={[{ key: "product", label: "Product" }, { key: "customer_type", label: "Customer type", render: (r: Row) => r.customer_type ?? "General" },
          { key: "price", label: "Price", render: (r: Row) => inr(r.price) }, { key: "effective_from", label: "Effective from", render: (r: Row) => date(r.effective_from) }]} />}
      {tab === "Unit conversions" && <Conversions items={items.data} units={units.data} />}
    </>
  );
}

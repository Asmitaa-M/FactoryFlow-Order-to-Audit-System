"use client";
import { useEffect, useState } from "react";
import { Alert, Card, DataTable, Field, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, monthStart, pct, qty, today, words } from "@/lib/format";
import type { Row } from "@/types";

const TITLES: Record<string, string> = {
  "sales-register": "Sales register", "customer-sales": "Customer-wise sales", "product-sales": "Product-wise sales",
  "gst-summary": "GST outward supply summary", "purchase-register": "Purchase register", "stock-summary": "Stock summary",
  "stock-ledger": "Stock movement ledger", production: "Production report", consumption: "Planned vs actual consumption",
  "yield-wastage": "Yield and wastage", collections: "Payments and collections", outstanding: "Customer outstanding",
  ageing: "Outstanding ageing", costing: "Product costing",
};
const FORMATTERS: Record<string, (v: any) => string> = {
  date, money: inr, qty, pct: (v) => (v === null || v === undefined ? "—" : pct(v)), text: (v) => words(String(v ?? "")),
};

export default function Reports() {
  const available = useApi<string[]>("/reports");
  const [key, setKey] = useState("");
  const [range, setRange] = useState({ date_from: "", date_to: "" });
  useEffect(() => setRange({ date_from: monthStart(), date_to: today() }), []);
  const selected = key || available.data?.[0] || "";
  const query = new URLSearchParams(Object.entries(range).filter(([, v]) => v)).toString();
  const report = useApi<Row>(selected && range.date_to ? `/reports/${selected}?${query}` : null);

  if (available.error) return <Alert>{available.error}</Alert>;
  if (!available.data) return <Loading />;
  const columns = (report.data?.columns ?? []).map((c: Row) => ({
    key: c.key, label: c.label, right: ["money", "qty", "pct"].includes(c.type),
    render: (r: Row) => (["source", "number", "run", "invoice", "receipt", "reference", "bill", "batch", "gstin"].includes(c.key) ? r[c.key] : FORMATTERS[c.type](r[c.key])),
  }));
  const footer = report.data && Object.fromEntries(Object.entries(report.data.totals as Row).map(([k, v]) => {
    const type = report.data!.columns.find((c: Row) => c.key === k)?.type;
    return [k, FORMATTERS[type ?? "qty"](v)];
  }));

  return (
    <>
      <PageHeader title="Reports" actions={selected && ["csv", "xlsx", "pdf"].map((f) => (
        <a key={f} className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-semibold" href={`/api/reports/${selected}?${query}&format=${f}`} download>
          Export {f === "xlsx" ? "Excel" : f.toUpperCase()}
        </a>
      ))} />
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Report"><select className="input" value={selected} onChange={(e) => setKey(e.target.value)}>{available.data.map((k) => <option key={k} value={k}>{TITLES[k] ?? k}</option>)}</select></Field>
          <Field label="From"><input className="input" type="date" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} /></Field>
          <Field label="To" hint="Outstanding and ageing are as of this date"><input className="input" type="date" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} /></Field>
        </div>
      </Card>
      {report.error ? <Alert>{report.error}</Alert> : report.loading || !report.data ? <Loading /> : (
        <Card title={report.data.title}>
          <DataTable columns={columns} rows={report.data.rows} empty="No transactions in this period."
            footer={report.data.rows.length && Object.keys(report.data.totals).length ? footer! : undefined} />
          {report.data.note && <p className="mt-3 text-xs text-slate-500">{report.data.note}</p>}
        </Card>
      )}
    </>
  );
}

"use client";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useUser } from "@/components/Shell";
import { Alert, Badge, Card, DataTable, Loading, PageHeader, Stat, type Column } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, pct, qty, words } from "@/lib/format";
import type { Row } from "@/types";

const orderColumns: Column[] = [
  { key: "order_number", label: "Order", render: (r) => <Link className="link" href={`/orders/${r.id}`}>{r.order_number}</Link> },
  { key: "customer", label: "Customer" },
  { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
  { key: "subtotal", label: "Value", right: true, render: (r) => inr(r.subtotal) },
];
const stockColumns: Column[] = [
  { key: "item", label: "Item" },
  { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
  { key: "value", label: "Value", right: true, render: (r) => inr(r.value) },
];
const lowColumns: Column[] = [
  { key: "item", label: "Item" },
  { key: "quantity", label: "In stock", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
  { key: "reorder_level", label: "Reorder level", right: true, render: (r) => qty(r.reorder_level) },
];
const runColumns: Column[] = [
  { key: "run_number", label: "Run", render: (r) => <Link className="link" href={`/production/${r.id}`}>{r.run_number}</Link> },
  { key: "date", label: "Date", render: (r) => date(r.date) },
  { key: "expected", label: "Expected", right: true, render: (r) => qty(r.expected) },
  { key: "good", label: "Actual", right: true, render: (r) => qty(r.good) },
  { key: "yield_variance_pct", label: "Yield var.", right: true, render: (r) => pct(r.yield_variance_pct) },
  { key: "cost_per_unit", label: "Cost/packet", right: true, render: (r) => inr(r.cost_per_unit) },
];

function Table({ title, columns, rows, empty }: { title: string; columns: Column[]; rows: Row[]; empty?: string }) {
  return <Card title={title}><DataTable columns={columns} rows={rows} search={false} empty={empty} /></Card>;
}

function Variances({ alerts }: { alerts: Row[] }) {
  return (
    <Card title="Production variance alerts">
      {alerts.length === 0 ? <p className="text-sm text-slate-500">No deviations beyond tolerance.</p> : (
        <ul className="space-y-1 text-sm">
          {alerts.map((a, i) => (
            <li key={i}><Link className="link" href={`/production/${a.run_id}`}>{a.run_number}</Link>: {a.what} {a.variance_pct === null ? "(not in BOM)" : pct(a.variance_pct)}</li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function Dashboard() {
  const user = useUser();
  const { data, error, loading } = useApi<Row>("/dashboard");
  if (loading) return <Loading />;
  if (error || !data) return <Alert>{error}</Alert>;
  const header = <PageHeader title="Dashboard" subtitle={`${user.full_name} · as of ${date(data.as_of)}`} />;
  const grid = "grid gap-4 sm:grid-cols-2 xl:grid-cols-4";
  const two = "grid gap-4 xl:grid-cols-2";

  if (data.role === "SALESMAN") {
    return (
      <>
        {header}
        <Link href="/orders/new" className="block rounded-lg bg-blue-700 p-4 text-center font-semibold text-white sm:max-w-xs">+ New order</Link>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Object.entries(data.status_counts as Row).map(([k, v]) => <Stat key={k} label={words(k)} value={v as number} />)}
        </div>
        <Table title="Recent orders" columns={orderColumns} rows={data.recent_orders} empty="You have not placed any orders." />
      </>
    );
  }
  if (data.role === "ADMIN") {
    return (
      <>
        {header}
        <div className={grid}>
          <Stat label="Pending orders" value={data.pending_orders.length} />
          <Stat label="Approved, in progress" value={data.approved_orders.length} />
          <Stat label="Today's invoices" value={data.todays_invoices.length} />
          <Stat label="Today's dispatches" value={data.todays_dispatches.length} />
        </div>
        {data.order_shortages.map((s: Row) => (
          <Alert key={s.item} kind="warning">Insufficient stock for pending orders of {s.item}: demand {qty(s.pending_demand)}, available {qty(s.available)}, shortage {qty(s.shortage)} {s.uom}.</Alert>
        ))}
        <div className={two}>
          <Table title="Pending orders" columns={orderColumns} rows={data.pending_orders} empty="No orders are waiting." />
          <Table title="Approved orders" columns={orderColumns} rows={data.approved_orders} />
          <Table title="Today's invoices" rows={data.todays_invoices} columns={[
            { key: "number", label: "Invoice" }, { key: "customer", label: "Customer" },
            { key: "total", label: "Total", right: true, render: (r) => inr(r.total) }]} />
          <Table title="Today's dispatches" rows={data.todays_dispatches} columns={[
            { key: "number", label: "Dispatch" }, { key: "invoice", label: "Invoice" }, { key: "customer", label: "Customer" }]} />
          <Table title="Low stock" columns={lowColumns} rows={data.low_stock} empty="Nothing is below its reorder level." />
          <Table title="Recent payments" rows={data.recent_payments} columns={[
            { key: "number", label: "Receipt" }, { key: "customer", label: "Customer" },
            { key: "date", label: "Date", render: (r) => date(r.date) }, { key: "amount", label: "Amount", right: true, render: (r) => inr(r.amount) }]} />
        </div>
      </>
    );
  }
  if (data.role === "PRODUCTION") {
    return (
      <>
        {header}
        {data.low_stock.length > 0 && <Alert kind="warning">Low stock: {data.low_stock.map((s: Row) => s.item).join(", ")}</Alert>}
        <div className={two}>
          <Table title="Raw-material balances" columns={stockColumns} rows={data.raw_materials} />
          <Table title="Packaging balances" columns={stockColumns} rows={data.packaging} />
          <Table title="Production runs: expected versus actual" columns={runColumns} rows={data.runs} empty="No production runs yet." />
          <Variances alerts={data.variance_alerts} />
          <Table title="Finished goods" columns={stockColumns} rows={data.finished_goods} />
          <Table title="Low-stock alerts" columns={lowColumns} rows={data.low_stock} empty="Nothing is below its reorder level." />
        </div>
      </>
    );
  }

  const margin = data.gross_margin as Row | undefined;
  return (
    <>
      {header}
      <p className="text-sm text-slate-500">Month to date: {date(data.month_start)} to {date(data.as_of)}. Sales are net taxable values (before GST).</p>
      <div className={grid}>
        {data.role === "OWNER" && <Stat label="Today's sales" value={inr(data.today_sales)} />}
        <Stat label="Monthly sales" value={inr(data.month_sales)} />
        <Stat label="Production quantity" value={qty(data.month_production.good_units)} hint={`${data.month_production.runs} run(s), cost ${inr(data.month_production.total_cost)}`} />
        <Stat label="Outstanding receivables" value={inr(data.outstanding)} />
        {margin && <Stat label="Gross margin (dispatched)" value={inr(margin.gross_margin)} hint={margin.margin_pct === null ? "No dispatches yet" : `${margin.margin_pct}% of ${inr(margin.revenue)}`} />}
        <Stat label="Purchases (incl. tax)" value={inr(data.month_purchases.total ?? 0)} />
        <Stat label="Output GST" value={inr(data.month_gst.tax_total)}
          hint={`CGST ${inr(data.month_gst.cgst ?? 0)} · SGST ${inr(data.month_gst.sgst ?? 0)} · IGST ${inr(data.month_gst.igst ?? 0)}`} />
        {data.stock_valuation.map((v: Row) => <Stat key={v.category} label={`${v.category} stock value`} value={inr(v.value)} />)}
      </div>
      {data.role === "OWNER" && (
        <>
          <div className={two}>
            <Card title="Daily sales this month (before GST)">
              {data.daily_sales.length === 0 ? <p className="text-sm text-slate-500">No sales yet this month.</p> : (
                <div className="h-64"><ResponsiveContainer>
                  <BarChart data={data.daily_sales.map((d: Row) => ({ day: d.date.slice(8), sales: Number(d.taxable) }))}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="day" /><YAxis width={70} />
                    <Tooltip formatter={(v) => inr(v)} /><Bar dataKey="sales" name="Sales" fill="#1d4ed8" maxBarSize={48} />
                  </BarChart>
                </ResponsiveContainer></div>
              )}
            </Card>
            <Variances alerts={data.variance_alerts} />
            <Table title="Production cost per packet" columns={runColumns} rows={data.runs} empty="No production runs yet." />
            <Table title="Low-stock alerts" columns={lowColumns} rows={data.low_stock} empty="Nothing is below its reorder level." />
            <Table title="Raw-material stock" columns={stockColumns} rows={[...data.raw_materials, ...data.packaging]} />
            <Table title="Finished-goods stock" columns={stockColumns} rows={data.finished_goods} />
          </div>
        </>
      )}
      <Card title="Receivables ageing">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[["b0_30", "0–30 days"], ["b31_60", "31–60 days"], ["b61_90", "61–90 days"], ["b90", "Above 90 days"]].map(([k, l]) => <Stat key={k} label={l} value={inr(data.ageing[k] ?? 0)} />)}
        </div>
      </Card>
    </>
  );
}

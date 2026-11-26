"use client";
import { useParams } from "next/navigation";
import History from "@/components/History";
import { Alert, Badge, Card, DataTable, Loading, PageHeader, Stat } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, pct, qty, words } from "@/lib/format";
import type { Row } from "@/types";

export default function RunDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: run, error } = useApi<Row>(`/production-runs/${id}`);
  if (error) return <Alert>{error}</Alert>;
  if (!run) return <Loading />;
  const flagged = run.issues.filter((i: Row) => i.flagged);
  return (
    <>
      <PageHeader title={run.run_number} subtitle={`${run.product} · BOM v${run.bom_version} · batch ${qty(run.batch_size)} · ${date(run.production_date)} · ${run.supervisor}`} />
      {run.yield_flagged && <Alert kind="warning">Yield variance {pct(run.yield_variance_pct)} exceeds the {qty(run.tolerance_pct)}% tolerance.</Alert>}
      {flagged.map((i: Row) => <Alert key={i.id} kind="warning">{i.item} consumption variance {i.variance_pct === null ? "(not in BOM)" : pct(i.variance_pct)} exceeds the {qty(run.tolerance_pct)}% tolerance.</Alert>)}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Expected output" value={qty(run.expected_output)} />
        <Stat label="Actual good output" value={qty(run.good_output)} hint={`Yield variance ${pct(run.yield_variance_pct)}`} />
        <Stat label="Total production cost" value={inr(run.total_cost)} />
        <Stat label="Cost per good unit" value={inr(run.cost_per_unit)} />
      </div>
      <Card title="Planned versus actual">
        <DataTable search={false} rows={run.issues} columns={[
          { key: "item", label: "Material" },
          { key: "planned_qty", label: "Planned", right: true, render: (r) => `${qty(r.planned_qty)} ${r.uom}` },
          { key: "actual_qty", label: "Used", right: true, render: (r) => qty(r.actual_qty) },
          { key: "damaged_qty", label: "Damaged", right: true, render: (r) => qty(r.damaged_qty) },
          { key: "variance_pct", label: "Variance", right: true, render: (r) => pct(r.variance_pct) },
          { key: "flagged", label: "Status", render: (r) => <Badge value={r.flagged ? "FLAGGED" : "OK"} /> },
          { key: "unit_cost", label: "Avg rate", right: true, render: (r) => inr(r.unit_cost) },
          { key: "cost", label: "Cost", right: true, render: (r) => inr(r.cost) },
        ]} />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Cost build-up">
          <dl className="grid grid-cols-2 gap-1 text-sm">
            {[["Material", "material_cost"], ["Packaging", "packaging_cost"], ["Direct labour", "labour_cost"], ["Gas / power", "utility_cost"], ["Other overheads", "other_cost"], ["Total", "total_cost"]].map(([l, k]) => (
              <div key={k} className="contents"><dt>{l}</dt><dd className="text-right tabular-nums">{inr(run[k])}</dd></div>
            ))}
          </dl>
        </Card>
        <Card title="Wastage">
          <DataTable search={false} rows={run.wastage} empty="No wastage recorded." columns={[
            { key: "wastage_type", label: "Type", render: (r) => words(r.wastage_type) }, { key: "item", label: "Item" },
            { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` }]} />
        </Card>
      </div>
      <Card title="Stock ledger entries from this run">
        <DataTable search={false} rows={run.movements} columns={[
          { key: "item", label: "Item" }, { key: "movement_type", label: "Movement", render: (r) => words(r.movement_type) },
          { key: "quantity", label: "Quantity", right: true, render: (r) => `${qty(r.quantity)} ${r.uom}` },
          { key: "balance_after", label: "Balance after", right: true, render: (r) => qty(r.balance_after) },
          { key: "value", label: "Value", right: true, render: (r) => inr(r.value) }]} />
      </Card>
      <History entries={run.history} />
    </>
  );
}

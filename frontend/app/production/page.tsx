"use client";
import Link from "next/link";
import { Alert, Badge, Card, DataTable, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, pct, qty } from "@/lib/format";

export default function Production() {
  const { data, error } = useApi<any[]>("/production-runs");
  return (
    <>
      <PageHeader title="Production runs" />
      {error ? <Alert>{error}</Alert> : !data ? <Loading /> : (
        <Card>
          <DataTable rows={data} empty="No production runs yet." columns={[
            { key: "run_number", label: "Run", render: (r) => <Link className="link" href={`/production/${r.id}`}>{r.run_number}</Link> },
            { key: "production_date", label: "Date", render: (r) => date(r.production_date) },
            { key: "product", label: "Product" },
            { key: "expected_output", label: "Expected", right: true, render: (r) => qty(r.expected_output) },
            { key: "good_output", label: "Good", right: true, render: (r) => qty(r.good_output) },
            { key: "yield_variance_pct", label: "Yield var.", right: true, render: (r) => pct(r.yield_variance_pct) },
            { key: "flag", label: "Status", render: (r) => <Badge value={r.yield_flagged || r.flagged_materials.length ? "FLAGGED" : "OK"} /> },
            { key: "total_cost", label: "Total cost", right: true, render: (r) => inr(r.total_cost) },
            { key: "cost_per_unit", label: "Cost/unit", right: true, render: (r) => inr(r.cost_per_unit) },
          ]} />
        </Card>
      )}
    </>
  );
}

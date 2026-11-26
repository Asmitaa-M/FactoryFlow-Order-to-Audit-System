"use client";
import Link from "next/link";
import { Alert, Card, DataTable, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date } from "@/lib/format";

export default function Dispatches() {
  const { data, error } = useApi<any[]>("/dispatches");
  return (
    <>
      <PageHeader title="Dispatches" subtitle="Record a new dispatch from its invoice" />
      {error ? <Alert>{error}</Alert> : !data ? <Loading /> : (
        <Card>
          <DataTable rows={data} empty="No dispatches yet." columns={[
            { key: "dispatch_number", label: "Dispatch" }, { key: "dispatch_date", label: "Date", render: (r) => date(r.dispatch_date) },
            { key: "invoice_number", label: "Invoice", render: (r) => <Link className="link" href={`/invoices/${r.invoice_id}`}>{r.invoice_number}</Link> },
            { key: "customer", label: "Customer" }, { key: "goods", label: "Goods" }, { key: "vehicle_number", label: "Vehicle" }]} />
        </Card>
      )}
    </>
  );
}

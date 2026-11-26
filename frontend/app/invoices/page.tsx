"use client";
import Link from "next/link";
import { Alert, Badge, Card, DataTable, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr } from "@/lib/format";

export default function Invoices() {
  const { data, error } = useApi<any[]>("/invoices");
  return (
    <>
      <PageHeader title="Invoices" subtitle="GST tax invoices" />
      {error ? <Alert>{error}</Alert> : !data ? <Loading /> : (
        <Card>
          <DataTable rows={data} empty="No invoices yet." columns={[
            { key: "invoice_number", label: "Invoice", render: (r) => <Link className="link" href={`/invoices/${r.id}`}>{r.invoice_number}</Link> },
            { key: "invoice_date", label: "Date", render: (r) => date(r.invoice_date) },
            { key: "customer_name", label: "Customer" },
            { key: "place_of_supply", label: "Place of supply" },
            { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
            { key: "total_amount", label: "Total", right: true, render: (r) => inr(r.total_amount) },
            { key: "outstanding", label: "Outstanding", right: true, render: (r) => inr(r.outstanding) },
          ]} />
        </Card>
      )}
    </>
  );
}

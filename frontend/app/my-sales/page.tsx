"use client";
import { Alert, Card, DataTable, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { date, inr, qty } from "@/lib/format";
import type { Row } from "@/types";

export default function MySales() {
  const { data, error } = useApi<Row>("/my-sales");
  if (error) return <Alert>{error}</Alert>;
  if (!data) return <Loading />;
  return (
    <>
      <PageHeader title="My sales" subtitle="Invoiced sales from your orders" />
      <Card title="Customer-wise sales">
        <DataTable rows={data.by_customer} empty="No invoiced sales yet." columns={[
          { key: "customer", label: "Customer" }, { key: "invoices", label: "Invoices", right: true },
          { key: "taxable", label: "Taxable", right: true, render: (r) => inr(r.taxable) },
          { key: "total", label: "With GST", right: true, render: (r) => inr(r.total) }]} />
      </Card>
      <Card title="Product-wise quantity">
        <DataTable search={false} rows={data.by_product} columns={[
          { key: "product", label: "Product" }, { key: "quantity", label: "Quantity", right: true, render: (r) => qty(r.quantity) }]} />
      </Card>
      <Card title="Sales history">
        <DataTable rows={data.history} empty="No invoiced sales yet." columns={[
          { key: "invoice_number", label: "Invoice" }, { key: "date", label: "Date", render: (r) => date(r.date) },
          { key: "customer", label: "Customer" }, { key: "order_number", label: "Order" },
          { key: "total", label: "Total", right: true, render: (r) => inr(r.total) }]} />
      </Card>
    </>
  );
}

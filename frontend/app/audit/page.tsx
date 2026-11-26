"use client";
import { useState } from "react";
import { Alert, Card, DataTable, Field, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { dateTime, words } from "@/lib/format";

const ACTIONS = ["USER_LOGIN", "LOGIN_FAILED", "ORDER_CREATED", "ORDER_MODIFIED", "ORDER_APPROVED", "ORDER_REJECTED", "INVOICE_CREATED",
  "INVOICE_CANCELLED", "CREDIT_NOTE_CREATED", "PURCHASE_ENTRY", "PURCHASE_RETURN", "PRODUCTION_POSTED", "STOCK_ADJUSTMENT", "DISPATCH", "PAYMENT_ENTRY"];

export default function Audit() {
  const [action, setAction] = useState("");
  const { data, error } = useApi<any[]>(`/audit-logs?limit=500${action ? `&action=${action}` : ""}`);
  return (
    <>
      <PageHeader title="Audit trail" subtitle="Append-only; latest 500 events" />
      <Card>
        <div className="mb-3 max-w-xs"><Field label="Action"><select className="input" value={action} onChange={(e) => setAction(e.target.value)}><option value="">All actions</option>{ACTIONS.map((a) => <option key={a} value={a}>{words(a)}</option>)}</select></Field></div>
        {error ? <Alert>{error}</Alert> : !data ? <Loading /> : (
          <DataTable rows={data} columns={[
            { key: "created_at", label: "When", render: (r) => dateTime(r.created_at) },
            { key: "user", label: "User" }, { key: "action", label: "Action", render: (r) => words(r.action) },
            { key: "entity_type", label: "Entity", render: (r) => `${words(r.entity_type)} #${r.entity_id ?? "—"}` },
            { key: "values", label: "Values", render: (r) => (r.old_values || r.new_values) ? (
              <details><summary className="cursor-pointer text-xs">Show</summary><pre className="max-w-md whitespace-pre-wrap text-xs">{JSON.stringify({ before: r.old_values, after: r.new_values }, null, 1)}</pre></details>
            ) : "—" },
          ]} />
        )}
      </Card>
    </>
  );
}

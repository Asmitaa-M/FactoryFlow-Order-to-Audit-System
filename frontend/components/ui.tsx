"use client";
import { cloneElement, ReactElement, ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { words } from "@/lib/format";

export function Button({ variant = "primary", busy, children, ...props }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger"; busy?: boolean }) {
  const colours = {
    primary: "bg-blue-700 text-white hover:bg-blue-800",
    secondary: "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
    danger: "bg-red-700 text-white hover:bg-red-800",
  }[variant];
  return (
    <button type="button" {...props} disabled={props.disabled || busy}
      className={`rounded-md px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${colours} ${props.className ?? ""}`}>
      {busy ? "Working…" : children}
    </button>
  );
}

export function Card({ title, actions, children }: { title?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>{actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h1 className="text-xl font-bold">{title}</h1>{subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}</div>
      <div className="flex flex-wrap gap-2">{actions}</div>
    </div>
  );
}

/** Label, one form control and an optional hint. The label names only itself (not select options). */
export function Field({ label, children, hint }: { label: string; children: ReactElement<{ id?: string; "aria-describedby"?: string }>; hint?: string }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium text-slate-700">{label}</label>
      {cloneElement(children, { id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <span id={`${id}-hint`} className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </div>
  );
}

export function Alert({ kind = "error", children }: { kind?: "error" | "success" | "warning" | "info"; children: ReactNode }) {
  const colours = {
    error: "border-red-300 bg-red-50 text-red-800", success: "border-green-300 bg-green-50 text-green-800",
    warning: "border-amber-300 bg-amber-50 text-amber-900", info: "border-blue-200 bg-blue-50 text-blue-900",
  }[kind];
  return <div role={kind === "error" ? "alert" : "status"} className={`rounded-md border px-4 py-3 text-sm ${colours}`}>{children}</div>;
}

export const Loading = () => <p className="py-6 text-center text-sm text-slate-500" aria-busy="true">Loading…</p>;
export const Empty = ({ text = "Nothing to show yet." }) => <p className="py-6 text-center text-sm text-slate-500">{text}</p>;

export function Badge({ value }: { value: string }) {
  const green = ["ACTIVE", "DISPATCHED", "POSTED", "OK", "SYNCED", "PAID", "APPROVED"];
  const red = ["REJECTED", "CANCELLED", "FLAGGED", "FAILED", "LOW"]; // anything else, e.g. SUPERSEDED, stays grey
  const amber = ["SUBMITTED", "PARTIALLY_DISPATCHED", "PENDING"];
  const colour = green.includes(value) ? "bg-green-100 text-green-800" : red.includes(value) ? "bg-red-100 text-red-800"
    : amber.includes(value) ? "bg-amber-100 text-amber-900" : "bg-slate-200 text-slate-700";
  return <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ${colour}`}>{words(value)}</span>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">{value}</p>
      {hint && <p className="text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

export interface Column<T = any> { key: string; label: string; right?: boolean; render?: (row: T) => ReactNode }

/** Table with a text filter. Horizontal scrolling stays inside the table on small screens. */
export function DataTable({ columns, rows, search = true, empty, footer }:
  { columns: Column[]; rows: any[]; search?: boolean; empty?: string; footer?: Record<string, ReactNode> }) {
  const [term, setTerm] = useState("");
  const shown = useMemo(() => {
    const t = term.trim().toLowerCase();
    if (!t) return rows;
    return rows.filter((r) => Object.values(r).some((v) => typeof v !== "object" && String(v).toLowerCase().includes(t)));
  }, [rows, term]);
  if (!rows.length) return <Empty text={empty} />;
  return (
    <div className="space-y-2">
      {search && <input className="input max-w-xs" placeholder="Search…" aria-label="Search table" value={term} onChange={(e) => setTerm(e.target.value)} />}
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200">
          <thead><tr>{columns.map((c) => <th key={c.key} className={`th ${c.right ? "text-right" : ""}`}>{c.label}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {shown.map((row, i) => (
              <tr key={row.id ?? i} className="hover:bg-slate-50">
                {columns.map((c) => <td key={c.key} className={`td ${c.right ? "text-right tabular-nums" : ""}`}>{c.render ? c.render(row) : row[c.key] ?? "—"}</td>)}
              </tr>
            ))}
          </tbody>
          {footer && !term && (
            <tfoot><tr className="border-t-2 border-slate-300 font-semibold">
              {columns.map((c, i) => <td key={c.key} className={`td ${c.right ? "text-right tabular-nums" : ""}`}>{footer[c.key] ?? (i === 0 ? "Total" : "")}</td>)}
            </tr></tfoot>
          )}
        </table>
      </div>
      {!shown.length && <Empty text="No rows match the search." />}
    </div>
  );
}

/** Confirmation for irreversible actions, optionally collecting a reason. */
export function ConfirmButton({ label, title, message, onConfirm, variant = "primary", needsReason, disabled }: {
  label: string; title: string; message: string; onConfirm: (reason: string) => Promise<void>;
  variant?: "primary" | "secondary" | "danger"; needsReason?: boolean; disabled?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) ref.current?.showModal(); else ref.current?.close();
  }, [open]);
  async function confirm() {
    setBusy(true);
    try { await onConfirm(reason.trim()); } finally { setBusy(false); setOpen(false); setReason(""); }
  }
  return (
    <>
      <Button variant={variant} disabled={disabled} onClick={() => setOpen(true)}>{label}</Button>
      <dialog ref={ref} onClose={() => setOpen(false)} aria-label={title}
        className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg p-0 shadow-xl backdrop:bg-slate-900/50">
        {open && (
          <div className="space-y-3 p-5">
            <h3 className="font-semibold">{title}</h3>
            <p className="text-sm text-slate-600">{message}</p>
            {needsReason && <Field label="Reason"><input className="input" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} /></Field>}
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setOpen(false)}>Keep as is</Button>
              <Button variant={variant === "danger" ? "danger" : "primary"} busy={busy} disabled={needsReason && !reason.trim()} onClick={confirm}>Confirm</Button>
            </div>
          </div>
        )}
      </dialog>
    </>
  );
}

/** Run an action and keep its success or error message. */
export function useAction() {
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(action: () => Promise<string | void>) {
    setBusy(true);
    setMessage(null);
    try {
      const text = await action();
      if (text) setMessage({ kind: "success", text });
      return true;
    } catch (error) {
      setMessage({ kind: "error", text: (error as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  }
  const banner = message ? <Alert kind={message.kind}>{message.text}</Alert> : null;
  return { run, busy, banner };
}

"use client";
import { FormEvent, useState } from "react";
import { Alert, Button, Field } from "@/components/ui";
import { api } from "@/services/api";

export default function Login() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api("/auth/login", "POST", { username: form.get("username"), password: form.get("password") });
      window.location.href = "/";
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-lg border border-slate-200 bg-white p-6 shadow">
        <div><h1 className="text-2xl font-bold">FactoryFlow</h1><p className="text-sm text-slate-500">Order-to-Audit Management System</p></div>
        {error && <Alert>{error}</Alert>}
        <Field label="Username"><input className="input" name="username" autoComplete="username" autoCapitalize="none" required /></Field>
        <Field label="Password"><input className="input" name="password" type="password" autoComplete="current-password" required /></Field>
        <Button type="submit" busy={busy} className="w-full">Sign in</Button>
      </form>
    </main>
  );
}

"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/services/api";

/** Load a GET endpoint. Pass null to wait. */
export function useApi<T = any>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(path !== null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (path === null) { setData(null); setLoading(false); return; }
    let current = true;
    setLoading(true);
    setError("");
    api<T>(path)
      .then((d) => { if (current) setData(d); })
      .catch((e) => { if (current) { setData(null); setError(e.message); } })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [path, version]);

  return { data, error, loading, reload: useCallback(() => setVersion((v) => v + 1), []) };
}

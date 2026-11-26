export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

function describe(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d: any) => `${(d.loc ?? []).slice(1).join(" > ")}: ${d.msg}`).join("; ");
  }
  return "The request failed";
}

export async function api<T = any>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method, cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check your connection.", 0);
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login" && path !== "/auth/me") window.location.href = "/login";
    const gateway = response.status >= 500 && !payload?.detail;
    throw new ApiError(gateway ? "The server is unavailable. Please retry." : describe(payload?.detail),
      gateway ? 0 : response.status);
  }
  return payload as T;
}

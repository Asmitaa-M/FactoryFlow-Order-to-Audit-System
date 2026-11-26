"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { QUEUE_EVENT, readQueue, syncQueue } from "@/lib/offline";
import { api, ApiError } from "@/services/api";
import type { Role, User } from "@/types";

const UserContext = createContext<User | null>(null);
export const useUser = () => useContext(UserContext)!;

const ALL: Role[] = ["ADMIN", "SALESMAN", "PRODUCTION", "AUDITOR", "OWNER"];
const BACK: Role[] = ["ADMIN", "AUDITOR", "OWNER"];
const STOCK: Role[] = ["ADMIN", "PRODUCTION", "AUDITOR", "OWNER"];

// Menu and page guard. The backend enforces the same rules independently.
const NAV: { href: string; label: string; roles: Role[] }[] = [
  { href: "/", label: "Dashboard", roles: ALL },
  { href: "/orders/new", label: "New order", roles: ["SALESMAN", "ADMIN"] },
  { href: "/orders", label: "Orders", roles: [...BACK, "SALESMAN"] },
  { href: "/my-sales", label: "My sales", roles: ["SALESMAN"] },
  { href: "/invoices", label: "Invoices", roles: BACK },
  { href: "/dispatches", label: "Dispatches", roles: BACK },
  { href: "/payments", label: "Payments", roles: BACK },
  { href: "/purchases", label: "Purchases", roles: STOCK },
  { href: "/production/new", label: "New run", roles: ["PRODUCTION"] },
  { href: "/production", label: "Production", roles: STOCK },
  { href: "/boms", label: "BOMs", roles: STOCK },
  { href: "/stock", label: "Stock", roles: STOCK },
  { href: "/masters", label: "Masters", roles: ["ADMIN"] },
  { href: "/reports", label: "Reports", roles: STOCK },
  { href: "/audit", label: "Audit trail", roles: BACK },
];

function allowed(path: string, role: Role): boolean {
  const exact = NAV.find((n) => n.href === path);
  const parent = exact ?? NAV.filter((n) => n.href !== "/" && path.startsWith(`${n.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return parent ? parent.roles.includes(role) : true;
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");
  const [menu, setMenu] = useState(false);
  const [unsent, setUnsent] = useState({ pending: 0, failed: 0 });
  const isLogin = path === "/login";

  useEffect(() => {
    if (isLogin) { setUser(null); return; }
    if (user) return;
    api<User>("/auth/me").then(setUser).catch((e: ApiError) => {
      if (e.status === 401) router.replace("/login"); else setError(e.message);
    });
  }, [isLogin, user, router]);

  useEffect(() => setMenu(false), [path]);

  useEffect(() => {
    if (!user || !["SALESMAN", "ADMIN"].includes(user.role)) return;
    const sync = () => void syncQueue(user.id);
    sync();
    window.addEventListener("online", sync);
    const timer = window.setInterval(sync, 30000);
    return () => { window.removeEventListener("online", sync); window.clearInterval(timer); };
  }, [user]);

  useEffect(() => {
    if (!user) return;
    const count = () => {
      const queue = readQueue(user.id);
      setUnsent({ pending: queue.filter((o) => o.status === "PENDING").length, failed: queue.filter((o) => o.status === "FAILED").length });
    };
    count();
    window.addEventListener(QUEUE_EVENT, count);
    return () => window.removeEventListener(QUEUE_EVENT, count);
  }, [user]);

  if (isLogin) return <>{children}</>;
  if (error) return <div className="p-6"><Alert>{error}</Alert></div>;
  if (!user) return <Loading />;

  async function signOut() {
    await api("/auth/logout", "POST").catch(() => undefined);
    window.location.href = "/login";
  }

  return (
    <UserContext.Provider value={user}>
      <div className="min-h-screen lg:flex">
        <header className="flex items-center justify-between bg-slate-900 px-4 py-3 text-white lg:hidden">
          <span className="font-bold">FactoryFlow</span>
          <button className="rounded border border-slate-600 px-3 py-1 text-sm" aria-expanded={menu} onClick={() => setMenu(!menu)}>Menu</button>
        </header>
        <aside className={`${menu ? "block" : "hidden"} shrink-0 bg-slate-900 text-slate-300 lg:block lg:w-56`}>
          <div className="hidden px-4 py-4 text-lg font-bold text-white lg:block">FactoryFlow</div>
          <nav aria-label="Main" className="px-2 py-2">
            {NAV.filter((n) => n.roles.includes(user.role)).map((n) => (
              <Link key={n.href} href={n.href}
                className={`block rounded-md px-3 py-2 text-sm ${path === n.href ? "bg-blue-700 text-white" : "hover:bg-slate-800"}`}>
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="border-t border-slate-700 px-4 py-3 text-sm">
            <p className="font-medium text-white">{user.full_name}</p>
            <p className="text-xs">{user.role}</p>
            <button className="mt-2 text-sm underline" onClick={signOut}>Sign out</button>
          </div>
        </aside>
        <main className="min-w-0 flex-1 space-y-4 p-4 lg:p-6">
          {(unsent.pending > 0 || unsent.failed > 0) && (
            <Alert kind="warning">
              {unsent.pending > 0 && `${unsent.pending} order(s) on this device waiting to be sent. `}
              {unsent.failed > 0 && `${unsent.failed} order(s) could not be sent. `}
              <Link className="link" href="/orders">View status</Link>
            </Alert>
          )}
          {allowed(path, user.role) ? children : <Alert>You do not have permission to view this page.</Alert>}
        </main>
      </div>
    </UserContext.Provider>
  );
}

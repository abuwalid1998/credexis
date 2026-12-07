import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { Bell, BookOpenText, Bot, Boxes, ChartColumn, FileSignature, FolderKanban, Gauge, KeyRound, LogOut, Menu, PlugZap, ScrollText, Settings2, Users } from "lucide-react";
import { api } from "./api";
import { useAuth } from "./auth";
import { ago } from "./format";
import { Toaster } from "./ui";

type NavItem = { to: string; label: string; icon: React.ComponentType<{ className?: string }>; roles?: string[] };

const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Work", items: [
    { to: "/", label: "Dashboard", icon: Gauge },
    { to: "/applications", label: "Applications", icon: FolderKanban },
    { to: "/reports", label: "Reports", icon: ChartColumn, roles: ["ADMIN", "AUDITOR", "HEAD_OF_CREDIT", "CHIEF_CREDIT_OFFICER", "CREDIT_QC", "OPERATIONS"] },
  ] },
  { group: "Credit configuration", items: [
    { to: "/products", label: "Loan products", icon: Boxes, roles: ["HEAD_OF_CREDIT", "CHIEF_CREDIT_OFFICER", "ADMIN", "AUDITOR"] },
    { to: "/knowledge", label: "Credit policy library", icon: BookOpenText },
    { to: "/templates", label: "Contract templates", icon: FileSignature, roles: ["HEAD_OF_CREDIT", "ADMIN", "AUDITOR", "CREDIT_QC"] },
  ] },
  { group: "Administration", items: [
    { to: "/admin/users", label: "Users & roles", icon: Users, roles: ["ADMIN"] },
    { to: "/admin/integrations", label: "Integrations", icon: PlugZap, roles: ["ADMIN"] },
    { to: "/admin/agents", label: "AI agents", icon: Bot, roles: ["ADMIN"] },
    { to: "/admin/settings", label: "System settings", icon: Settings2, roles: ["ADMIN"] },
    { to: "/admin/audit", label: "Audit trail", icon: ScrollText, roles: ["ADMIN", "AUDITOR"] },
  ] },
];

function Notifications() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<{ unread: number; items: any[] }>({ unread: 0, items: [] });
  const nav = useNavigate();
  const load = () => api("/notifications").then(setData).catch(() => {});
  useEffect(() => { load(); const id = setInterval(load, 30000); return () => clearInterval(id); }, []);
  return (
    <div className="relative">
      <button onClick={() => setOpen(!open)} aria-label={`Notifications, ${data.unread} unread`} className="relative rounded-md p-2 text-ink-soft hover:bg-paper hover:text-ink">
        <Bell className="h-[18px] w-[18px]" />
        {data.unread > 0 && <span className="absolute right-1 top-1 min-w-4 rounded-full bg-breach px-1 text-center text-[10px] font-semibold leading-4 text-white">{data.unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-96 rounded-lg border border-line bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="font-semibold">Notifications</span>
            <button className="text-[12.5px] text-seal hover:underline" onClick={() => api("/notifications/read-all", { method: "POST" }).then(load)}>Mark all read</button>
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {data.items.length === 0 && <li className="px-4 py-6 text-center text-ink-soft">You're all caught up.</li>}
            {data.items.map((n) => (
              <li key={n.id}>
                <button className={`block w-full border-b border-line/60 px-4 py-2.5 text-left hover:bg-paper ${n.is_read ? "" : "bg-seal-tint/40"}`}
                  onClick={() => { api(`/notifications/${n.id}/read`, { method: "POST" }).then(load); setOpen(false); if (n.link) nav(n.link); }}>
                  <div className="font-medium">{n.title}</div>
                  {n.body && <div className="line-clamp-2 text-[12.5px] text-ink-soft">{n.body}</div>}
                  <div className="mt-0.5 text-[11.5px] text-ink-soft/80">{ago(n.created_at)}</div>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function Shell() {
  const { user, logout, has } = useAuth();
  const [mobile, setMobile] = useState(false);
  const [brand, setBrand] = useState<{ name: string; has_logo: boolean }>({ name: "", has_logo: false });
  useEffect(() => { api("/public/branding").then(setBrand).catch(() => {}); }, []);
  if (!user) return null;
  const sidebar = (
    <aside className="flex h-full w-64 flex-col bg-ink text-white">
      <Link to="/" className="flex items-center gap-2.5 px-5 pb-5 pt-5">
        <img src="/credexis-mark-light.svg" alt="" className="h-8 w-8" />
        <span className="text-[19px] font-semibold tracking-tight">Credexis</span>
      </Link>
      {brand.name && <div className="mx-5 mb-4 truncate border-b border-white/10 pb-4 text-[12.5px] text-white/60">{brand.name}</div>}
      <nav className="flex-1 overflow-y-auto px-3" aria-label="Main">
        {NAV.map((g) => {
          const items = g.items.filter((i) => !i.roles || has(...i.roles));
          if (!items.length) return null;
          return (
            <div key={g.group} className="mb-5">
              <div className="px-2 pb-1.5 text-[12px] text-white/45">{g.group}</div>
              {items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/"} onClick={() => setMobile(false)}
                  className={({ isActive }) => `mb-0.5 flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13.5px] ${isActive ? "bg-white/12 text-white" : "text-white/70 hover:bg-white/6 hover:text-white"}`}>
                  <i.icon className="h-4 w-4" /> {i.label}
                </NavLink>
              ))}
            </div>
          );
        })}
      </nav>
      <div className="border-t border-white/10 p-4">
        <div className="truncate text-[13.5px] font-medium">{user.full_name}</div>
        <div className="truncate text-[12px] text-white/55">{user.role_labels.join(", ")}{user.branch ? ` / ${user.branch}` : ""}</div>
        <div className="mt-3 flex gap-1">
          <Link to="/account" className="flex items-center gap-1.5 rounded px-2 py-1 text-[12.5px] text-white/70 hover:bg-white/10 hover:text-white"><KeyRound className="h-3.5 w-3.5" />Password</Link>
          <button onClick={logout} className="flex items-center gap-1.5 rounded px-2 py-1 text-[12.5px] text-white/70 hover:bg-white/10 hover:text-white"><LogOut className="h-3.5 w-3.5" />Sign out</button>
        </div>
      </div>
    </aside>
  );
  return (
    <div className="flex min-h-screen">
      <div className="sticky top-0 hidden h-screen lg:block">{sidebar}</div>
      {mobile && <div className="fixed inset-0 z-40 flex lg:hidden"><div className="h-full">{sidebar}</div><div className="flex-1 bg-ink/40" onClick={() => setMobile(false)} /></div>}
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-white/95 px-4 backdrop-blur lg:px-8">
          <button className="rounded p-2 lg:hidden" onClick={() => setMobile(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="hidden text-[13px] text-ink-soft lg:block">Retail loan origination</div>
          <Notifications />
        </header>
        <main className="mx-auto max-w-[1400px] px-4 py-7 lg:px-8">
          {user.must_change_password && (
            <div className="mb-5 rounded-md border border-caution/30 bg-caution-tint px-4 py-2.5 text-caution">
              You are using a temporary password. <Link to="/account" className="font-medium underline">Set a new password</Link> to continue securely.
            </div>
          )}
          <Outlet />
        </main>
      </div>
      <Toaster />
    </div>
  );
}

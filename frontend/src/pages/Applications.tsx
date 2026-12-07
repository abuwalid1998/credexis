import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Clock, Plus, Search } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ORIGINATOR_ROLES, ago, humanize, money } from "../format";
import { Badge, Button, Empty, Input, PageHeader, REC_TONE, STATUS_TONE, Select, Spinner, useAsync } from "../ui";

export function AppTable({ rows, compact }: { rows: any[]; compact?: boolean }) {
  const nav = useNavigate();
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13.5px]">
        <thead className="border-b border-line bg-paper/60 text-[12.5px] text-ink-soft">
          <tr>
            <th className="px-5 py-2.5 font-medium">Application</th>
            <th className="px-3 py-2.5 font-medium">Customer</th>
            <th className="px-3 py-2.5 text-right font-medium">Amount</th>
            <th className="px-3 py-2.5 font-medium">Stage</th>
            {!compact && <th className="px-3 py-2.5 font-medium">AI view</th>}
            {!compact && <th className="px-3 py-2.5 font-medium">With</th>}
            <th className="px-5 py-2.5 font-medium">In stage</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id} onClick={() => nav(`/applications/${a.id}`)} className="cursor-pointer border-b border-line/70 last:border-0 hover:bg-paper/70">
              <td className="px-5 py-3">
                <Link to={`/applications/${a.id}`} className="font-semibold text-ink hover:text-seal" onClick={(e) => e.stopPropagation()}>{a.reference}</Link>
                <div className="text-[12px] text-ink-soft">{a.product_name}</div>
              </td>
              <td className="px-3 py-3">{a.customer_name}<div className="text-[12px] text-ink-soft">{a.branch}</div></td>
              <td className="px-3 py-3 text-right font-medium">{money(a.approved_amount ?? a.requested_amount, a.currency, 0)}<div className="text-[12px] font-normal text-ink-soft">{a.tenor_months} months</div></td>
              <td className="px-3 py-3"><Badge tone={STATUS_TONE[a.status]}>{a.status_label}</Badge></td>
              {!compact && <td className="px-3 py-3">{a.ai_recommendation ? <Badge tone={REC_TONE[a.ai_recommendation]}>{humanize(a.ai_recommendation)}</Badge> : <span className="text-ink-soft">—</span>}</td>}
              {!compact && <td className="px-3 py-3 text-ink-soft">{a.assigned_analyst?.full_name || a.created_by?.full_name}</td>}
              <td className="px-5 py-3 whitespace-nowrap">
                <span className={a.overdue ? "inline-flex items-center gap-1 font-medium text-breach" : "text-ink-soft"}>
                  {a.overdue && <Clock className="h-3.5 w-3.5" />}{ago(a.stage_entered_at)}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const STATUSES = ["DRAFT", "SUBMITTED", "PENDING_ASSIGNMENT", "UNDER_ANALYSIS", "PENDING_APPROVAL", "RETURNED_FOR_INFO",
  "CONTRACT_PREPARATION", "PENDING_QC", "QC_RETURNED", "PENDING_EXECUTION", "EXECUTED", "REJECTED", "CANCELLED"];

export default function Applications() {
  const { has } = useAuth();
  const [scope, setScope] = useState("queue");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const { data, loading } = useAsync(() => api(`/applications?scope=${scope}&page=${page}&page_size=25${status ? `&status=${status}` : ""}${query ? `&q=${encodeURIComponent(query)}` : ""}`), [scope, status, query, page]);
  return (
    <>
      <PageHeader title="Applications" subtitle="Search, filter and open any loan file you are allowed to see."
        actions={has(...ORIGINATOR_ROLES) && <Link to="/applications/new"><Button><Plus className="h-4 w-4" />New application</Button></Link>} />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex rounded-md border border-line bg-white p-0.5">
          {[["queue", "My queue"], ["all", "All visible"], ...(has(...ORIGINATOR_ROLES) ? [["mine", "Created by me"]] : [])].map(([k, l]) => (
            <button key={k} onClick={() => { setScope(k); setPage(1); }} className={`rounded px-3 py-1.5 text-[13px] font-medium ${scope === k ? "bg-ink text-white" : "text-ink-soft hover:text-ink"}`}>{l}</button>
          ))}
        </div>
        <Select className="!w-56" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} options={STATUSES} placeholder="Any stage" aria-label="Stage" />
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setQuery(q); setPage(1); }}>
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-ink-soft" />
          <Input className="!w-72 pl-8" placeholder="Reference, customer, national ID" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        </form>
      </div>
      <div className="rounded-lg border border-line bg-white">
        {loading ? <div className="px-5"><Spinner /></div> : data.items.length ? <AppTable rows={data.items} /> :
          <div className="p-5"><Empty title={scope === "queue" ? "Nothing in your queue" : "No applications match"}>Try another stage or clear the search.</Empty></div>}
      </div>
      {data && data.total > 25 && (
        <div className="mt-3 flex items-center justify-end gap-2 text-[13px] text-ink-soft">
          <span>{(page - 1) * 25 + 1}–{Math.min(page * 25, data.total)} of {data.total}</span>
          <Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <Button variant="secondary" disabled={page * 25 >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </>
  );
}

import { Fragment, useState } from "react";
import { api } from "../../api";
import { dateTime } from "../../format";
import { Button, Input, PageHeader, Spinner, useAsync } from "../../ui";

export default function Audit() {
  const [f, setF] = useState({ action: "", actor: "" });
  const [applied, setApplied] = useState(f);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const qs = new URLSearchParams({ page: String(page), page_size: "50", ...(applied.action && { action: applied.action }), ...(applied.actor && { actor: applied.actor }) });
  const { data, loading } = useAsync<any>(() => api(`/admin/audit-logs?${qs}`), [qs.toString()]);
  const pages = data ? Math.max(1, Math.ceil(data.total / 50)) : 1;
  return (
    <>
      <PageHeader title="Audit trail" subtitle="Every sign-in, configuration change, workflow decision and document action, with who did it and from where." />
      <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied(f); }}>
        <div className="w-56"><Input placeholder="Action, e.g. workflow." value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} /></div>
        <div className="w-56"><Input placeholder="User e-mail" value={f.actor} onChange={(e) => setF({ ...f, actor: e.target.value })} /></div>
        <Button type="submit" variant="secondary">Filter</Button>
      </form>
      {loading || !data ? <Spinner /> : (
        <div className="overflow-hidden rounded-lg border border-line bg-white">
          <table className="w-full text-[13px]">
            <thead className="bg-paper/60 text-left text-[12px] text-ink-soft"><tr>{["When", "User", "Action", "Record", "IP address"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>{data.items.map((r: any) => (
              <Fragment key={r.id}>
                <tr className="cursor-pointer border-t border-line/70 hover:bg-paper/40" onClick={() => setOpen(open === r.id ? null : r.id)}>
                  <td className="px-4 py-2 whitespace-nowrap text-ink-soft">{dateTime(r.created_at)}</td>
                  <td className="px-4 py-2">{r.actor_email || "system"}</td>
                  <td className="px-4 py-2 font-mono text-[12px]">{r.action}</td>
                  <td className="px-4 py-2 text-ink-soft">{r.entity_type} {r.entity_id}</td>
                  <td className="px-4 py-2 text-ink-soft">{r.ip_address || "—"}</td>
                </tr>
                {open === r.id && <tr><td colSpan={5} className="bg-paper/50 px-4 py-2"><pre className="whitespace-pre-wrap break-words text-[11.5px]">{JSON.stringify(r.details, null, 2)}</pre></td></tr>}
              </Fragment>
            ))}</tbody>
          </table>
          <div className="flex items-center justify-between border-t border-line px-4 py-2 text-[12.5px] text-ink-soft">
            <span>{data.total} entries</span>
            <span className="flex items-center gap-2"><Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>Page {page} of {pages}<Button variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button></span>
          </div>
        </div>
      )}
    </>
  );
}

import { useEffect, useState } from "react";
import { KeyRound, Plus } from "lucide-react";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { ago } from "../../format";
import { Alert, Badge, Button, Field, Input, Modal, PageHeader, Spinner, toast, useAsync } from "../../ui";

const blank = { email: "", full_name: "", roles: [] as string[], branch: "", department: "", phone: "", employee_number: "" };

export default function UsersPage() {
  const { has } = useAuth();
  const isAdmin = has("ADMIN");
  const { data, setData, loading, reload } = useAsync<any[]>(() => api("/users"), []);
  const [roles, setRoles] = useState<{ value: string; label: string }[]>([]);
  const [edit, setEdit] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [temp, setTemp] = useState<{ email: string; password: string } | null>(null);
  const [q, setQ] = useState("");
  useEffect(() => { api("/users/roles").then(setRoles); }, []);

  const save = async () => {
    setBusy(true); setError(null);
    const body = { ...edit, branch: edit.branch || null, department: edit.department || null, phone: edit.phone || null, employee_number: edit.employee_number || null };
    try {
      if (edit.id) {
        const u = await api(`/users/${edit.id}`, { method: "PATCH", body: { full_name: body.full_name, roles: body.roles, branch: body.branch, department: body.department, phone: body.phone, employee_number: body.employee_number, is_active: body.is_active } });
        setData((data || []).map((x) => (x.id === u.id ? u : x))); toast("User updated");
      } else {
        const u = await api("/users", { body });
        if (u.temporary_password) setTemp({ email: u.email, password: u.temporary_password });
        reload();
      }
      setEdit(null);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const reset = async (u: any) => {
    if (!confirm(`Reset the password for ${u.full_name}? They will have to choose a new one at next sign-in.`)) return;
    const r = await api(`/users/${u.id}/reset-password`, { method: "POST" });
    setTemp({ email: u.email, password: r.temporary_password });
  };
  const shown = (data || []).filter((u) => !q || `${u.full_name} ${u.email} ${u.branch} ${u.role_labels.join(" ")}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHeader title="Users & roles" subtitle="Each user can hold several roles. Originators see their own and their branch's applications; credit and back-office roles see their queues."
        actions={isAdmin && <Button onClick={() => { setError(null); setEdit({ ...blank }); }}><Plus className="h-4 w-4" />Add user</Button>} />
      {temp && <div className="mb-4"><Alert tone="seal">Temporary password for {temp.email}: <span className="select-all font-mono font-semibold">{temp.password}</span>. Share it securely; it is shown only once and must be changed at first sign-in. <button className="ml-2 underline" onClick={() => setTemp(null)}>Dismiss</button></Alert></div>}
      <div className="mb-3 max-w-xs"><Input placeholder="Search name, e-mail, branch or role" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      {loading ? <Spinner /> : (
        <div className="overflow-hidden rounded-lg border border-line bg-white">
          <table className="w-full text-[13.5px]">
            <thead className="bg-paper/60 text-left text-[12px] text-ink-soft"><tr>{["Name", "Roles", "Branch / department", "Last sign-in", "Status", ""].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>{shown.map((u) => (
              <tr key={u.id} className="border-t border-line/70">
                <td className="px-4 py-2.5"><div className="font-medium">{u.full_name}</div><div className="text-[12px] text-ink-soft">{u.email}</div></td>
                <td className="px-4 py-2.5"><div className="flex flex-wrap gap-1">{u.role_labels.map((r: string) => <Badge key={r}>{r}</Badge>)}</div></td>
                <td className="px-4 py-2.5 text-ink-soft">{[u.branch, u.department].filter(Boolean).join(" / ") || "—"}</td>
                <td className="px-4 py-2.5 text-ink-soft">{u.last_login_at ? ago(u.last_login_at) : "Never"}</td>
                <td className="px-4 py-2.5">{u.is_active ? <Badge tone="pass">Active</Badge> : <Badge tone="neutral">Disabled</Badge>}</td>
                <td className="px-4 py-2.5 text-right whitespace-nowrap">{isAdmin && <>
                  <Button variant="ghost" onClick={() => { setError(null); setEdit({ ...u, branch: u.branch || "", department: u.department || "", phone: u.phone || "", employee_number: u.employee_number || "" }); }}>Edit</Button>
                  <Button variant="ghost" aria-label="Reset password" title="Reset password" onClick={() => reset(u)}><KeyRound className="h-4 w-4" /></Button>
                </>}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <Modal open={!!edit} title={edit?.id ? `Edit ${edit.full_name}` : "Add user"} onClose={() => setEdit(null)} footer={<><Button variant="secondary" onClick={() => setEdit(null)}>Cancel</Button><Button busy={busy} onClick={save}>{edit?.id ? "Save user" : "Create user"}</Button></>}>
        {edit && <div className="space-y-4">
          {error && <Alert>{error}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Full name"><Input value={edit.full_name} onChange={(e) => setEdit({ ...edit, full_name: e.target.value })} /></Field>
            <Field label="E-mail"><Input type="email" disabled={!!edit.id} value={edit.email} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
            <Field label="Branch"><Input value={edit.branch} onChange={(e) => setEdit({ ...edit, branch: e.target.value })} /></Field>
            <Field label="Department"><Input value={edit.department} onChange={(e) => setEdit({ ...edit, department: e.target.value })} /></Field>
            <Field label="Phone"><Input value={edit.phone} onChange={(e) => setEdit({ ...edit, phone: e.target.value })} /></Field>
            <Field label="Employee number"><Input value={edit.employee_number} onChange={(e) => setEdit({ ...edit, employee_number: e.target.value })} /></Field>
          </div>
          <Field label="Roles">
            <div className="grid gap-2 pt-1 sm:grid-cols-2">{roles.map((r) => (
              <label key={r.value} className="inline-flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-seal" checked={edit.roles.includes(r.value)} onChange={(e) => setEdit({ ...edit, roles: e.target.checked ? [...edit.roles, r.value] : edit.roles.filter((x: string) => x !== r.value) })} />{r.label}</label>
            ))}</div>
          </Field>
          {edit.id && <label className="inline-flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-seal" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} />Account active</label>}
          {!edit.id && <p className="text-[12.5px] text-ink-soft">A temporary password is generated and shown once after you create the user.</p>}
        </div>}
      </Modal>
    </>
  );
}

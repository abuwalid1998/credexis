import { useEffect, useState } from "react";
import { Plus, Trash2, Upload } from "lucide-react";
import { api } from "../../api";
import { humanize } from "../../format";
import { Alert, Button, Field, Input, PageHeader, Panel, Select, Spinner, Tabs, Toggle, toast } from "../../ui";

export default function SettingsPage() {
  const [s, setS] = useState<any>(null);
  const [roles, setRoles] = useState<{ value: string; label: string }[]>([]);
  const [tab, setTab] = useState("institution");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<any>(null);
  useEffect(() => {
    api("/admin/settings").then(setS);
    api("/users/roles").then(setRoles);
    api("/admin/system-info").then(setInfo).catch(() => {});
  }, []);
  if (!s) return <Spinner />;
  const set = (group: string, k: string, v: any) => setS({ ...s, [group]: { ...s[group], [k]: v } });
  const save = async (group: string) => {
    setBusy(true); setError(null);
    try { const v = await api(`/admin/settings/${group}`, { method: "PUT", body: s[group] }); setS({ ...s, [group]: v }); toast("Settings saved"); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const uploadLogo = async (file: File) => { const form = new FormData(); form.append("file", file); try { await api("/admin/settings/institution/logo", { form }); toast("Logo uploaded"); } catch (e: any) { toast(e.message, "breach"); } };
  const inst = s.institution, wf = s.workflow;
  const tiers: any[] = wf.approval_authority || [];
  const setTier = (i: number, k: string, v: any) => set("workflow", "approval_authority", tiers.map((t, j) => (j === i ? { ...t, [k]: v } : t)));
  const text = (group: string, k: string, label: string, hint?: string) => <Field label={label} hint={hint}><Input value={s[group][k] ?? ""} onChange={(e) => set(group, k, e.target.value)} /></Field>;
  const num = (group: string, k: string, label: string, hint?: string) => <Field label={label} hint={hint}><Input type="number" value={s[group][k] ?? ""} onChange={(e) => set(group, k, Number(e.target.value))} /></Field>;

  return (
    <>
      <PageHeader title="System settings" subtitle="Institution profile, workflow rules, approval authority, retrieval tuning and security policy." />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      <Tabs tabs={[{ key: "institution", label: "Institution" }, { key: "workflow", label: "Workflow & approvals" }, { key: "reporting", label: "Reporting" }, { key: "rag", label: "Retrieval" }, { key: "security", label: "Security" }, { key: "system", label: "System" }]} active={tab} onChange={setTab} />
      <div className="mt-5">
        {tab === "institution" && (
          <Panel title="Institution profile" actions={<Button busy={busy} onClick={() => save("institution")}>Save</Button>}>
            <p className="mb-4 text-ink-soft">These details appear in the interface and are available to contract templates as <span className="font-mono">bank.*</span>.</p>
            <div className="grid gap-4 md:grid-cols-3">
              {text("institution", "name", "Display name")}{text("institution", "legal_name", "Legal name")}{text("institution", "short_name", "Short name")}
              {text("institution", "license_number", "Licence number")}{text("institution", "address", "Address")}{text("institution", "city", "City")}
              {text("institution", "country", "Country")}{text("institution", "phone", "Phone")}{text("institution", "email", "E-mail")}
              {text("institution", "website", "Website")}{text("institution", "default_currency", "Default currency")}{text("institution", "timezone", "Time zone", "IANA name, e.g. Asia/Amman")}
              <Field label="Supported currencies" hint="Comma separated"><Input value={(inst.supported_currencies || []).join(", ")} onChange={(e) => set("institution", "supported_currencies", e.target.value.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean))} /></Field>
              <Field label="Brand colour"><div className="flex gap-2"><input type="color" aria-label="Brand colour" value={inst.primary_color} onChange={(e) => set("institution", "primary_color", e.target.value)} className="h-9 w-12 rounded border border-line" /><Input value={inst.primary_color} onChange={(e) => set("institution", "primary_color", e.target.value)} /></div></Field>
              <Field label="Logo" hint="PNG, JPG or SVG"><label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-line px-3 py-2 text-[13px] font-medium hover:border-seal"><Upload className="h-4 w-4" />Upload logo<input type="file" accept=".png,.jpg,.jpeg,.svg" className="sr-only" onChange={(e) => e.target.files?.[0] && uploadLogo(e.target.files[0])} /></label></Field>
            </div>
          </Panel>
        )}
        {tab === "workflow" && (
          <div className="space-y-5">
            <Panel title="Approval authority" actions={<Button busy={busy} onClick={() => save("workflow")}>Save</Button>}>
              <p className="mb-4 max-w-3xl text-ink-soft">The first tier whose limit covers the approved amount decides who gives final approval. The last tier must be unlimited. For example: up to 25,000 by the Head of Credit, above that by the Chief Credit Officer.</p>
              <table className="w-full max-w-3xl text-[13px]">
                <thead className="text-left text-[12px] text-ink-soft"><tr><th className="pb-2 font-medium">Up to amount</th><th className="pb-2 font-medium">Approver role</th><th className="pb-2 font-medium">Label</th><th /></tr></thead>
                <tbody>{tiers.map((t, i) => (
                  <tr key={i}>
                    <td className="pb-2 pr-2"><Input type="number" placeholder="Unlimited" value={t.up_to_amount ?? ""} onChange={(e) => setTier(i, "up_to_amount", e.target.value === "" ? null : Number(e.target.value))} /></td>
                    <td className="pb-2 pr-2"><Select value={t.role} options={roles} onChange={(e) => setTier(i, "role", e.target.value)} /></td>
                    <td className="pb-2 pr-2"><Input value={t.label || ""} onChange={(e) => setTier(i, "label", e.target.value)} /></td>
                    <td className="pb-2"><button aria-label="Remove tier" className="text-ink-soft hover:text-breach" onClick={() => set("workflow", "approval_authority", tiers.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button></td>
                  </tr>
                ))}</tbody>
              </table>
              <Button variant="secondary" onClick={() => set("workflow", "approval_authority", [{ up_to_amount: 10000, role: "HEAD_OF_CREDIT", label: "Head of Credit" }, ...tiers])}><Plus className="h-4 w-4" />Add tier</Button>
            </Panel>
            <Panel title="Service levels (hours per stage)">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Object.entries(wf.sla_hours).map(([k, v]) => (
                <Field key={k} label={humanize(k)}><Input type="number" value={v as number} onChange={(e) => set("workflow", "sla_hours", { ...wf.sla_hours, [k]: Number(e.target.value) })} /></Field>
              ))}</div>
            </Panel>
            <Panel title="Rules">
              <div className="grid gap-4 md:grid-cols-2">
                {text("workflow", "reference_prefix", "Application reference prefix", "e.g. LN gives LN-2026-000123")}
                {num("workflow", "max_qc_returns_before_escalation", "QC returns before escalation", "The Head of Credit is notified after this many returns")}
                <Field label="Policy exceptions are decided by" hint="Analysts request exceptions; this role approves or rejects them. Usually the Chief Credit Officer."><Select value={wf.exception_approver_role || "CHIEF_CREDIT_OFFICER"} options={roles} onChange={(e) => set("workflow", "exception_approver_role", e.target.value)} /></Field>
              </div>
              <div className="mt-4 space-y-3">
                <Toggle checked={wf.require_signed_contracts_for_qc} onChange={(v) => set("workflow", "require_signed_contracts_for_qc", v)} label="Signed copies of all contracts are required before sending to QC" />
                <Toggle checked={wf.require_ai_overview_before_assignment} onChange={(v) => set("workflow", "require_ai_overview_before_assignment", v)} label="The AI overview must finish before the Head of Credit can assign" />
                <Toggle checked={wf.allow_originator_cancel} onChange={(v) => set("workflow", "allow_originator_cancel", v)} label="Originators may cancel their own applications before approval" />
              </div>
            </Panel>
          </div>
        )}
        {tab === "reporting" && s.reporting && (
          <Panel title="Reporting" actions={<Button busy={busy} onClick={() => save("reporting")}>Save</Button>}>
            <p className="mb-4 max-w-3xl text-ink-soft">Late loans are grouped by days past due. Enter the upper bound of each band; anything above the last bound falls in the final band. Repayment status comes from the core banking integration.</p>
            <div className="grid gap-4 md:grid-cols-3">
              <Field label="Days-past-due bands" hint="Comma separated, e.g. 30, 60, 90"><Input value={(s.reporting.dpd_buckets || []).join(", ")} onChange={(e) => set("reporting", "dpd_buckets", e.target.value.split(",").map((x) => Number(x.trim())).filter((x) => x > 0))} /></Field>
              {num("reporting", "performance_max_age_hours", "Refresh repayment status after (hours)", "Opening the reports refreshes data older than this")}
            </div>
          </Panel>
        )}
        {tab === "rag" && (
          <Panel title="Retrieval tuning" actions={<Button busy={busy} onClick={() => save("rag")}>Save</Button>}>
            <p className="mb-4 max-w-3xl text-ink-soft">Controls how policy documents are split into passages and how many passages the agents receive. Re-index the library after changing passage size.</p>
            <div className="grid gap-4 md:grid-cols-4">{num("rag", "chunk_size", "Passage size (characters)")}{num("rag", "chunk_overlap", "Overlap (characters)")}{num("rag", "top_k", "Passages per search")}
              <Field label="Minimum relevance" hint="0 to 1"><Input type="number" step="0.01" value={s.rag.min_score} onChange={(e) => set("rag", "min_score", Number(e.target.value))} /></Field></div>
          </Panel>
        )}
        {tab === "security" && (
          <Panel title="Security policy" actions={<Button busy={busy} onClick={() => save("security")}>Save</Button>}>
            <div className="grid gap-4 md:grid-cols-3">{num("security", "password_min_length", "Minimum password length")}{num("security", "max_failed_logins", "Failed sign-ins before lockout")}{num("security", "lockout_minutes", "Lockout duration (minutes)")}</div>
          </Panel>
        )}
        {tab === "system" && info && (
          <Panel title="System information">
            <dl className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">{Object.entries(info).map(([k, v]) => <div key={k}><dt className="text-[12.5px] text-ink-soft">{humanize(k)}</dt><dd className="font-medium">{String(v)}</dd></div>)}</dl>
          </Panel>
        )}
      </div>
    </>
  );
}

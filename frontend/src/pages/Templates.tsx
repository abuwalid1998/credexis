import { useEffect, useState } from "react";
import { Eye, FileSignature, FlaskConical, Upload } from "lucide-react";
import { api, openFile } from "../api";
import { useAuth } from "../auth";
import { date, humanize } from "../format";
import { Alert, Badge, Button, Empty, Field, Input, Modal, PageHeader, Panel, Spinner, TextArea, Toggle, toast, useAsync } from "../ui";

function UploadTemplate({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ code: "", name: "", description: "", language: "en", requires_signature: true });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    if (!file) return;
    setBusy(true); setError(null);
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, String(v)));
    form.append("file", file);
    try { await api("/contract-templates", { form }); toast("Template uploaded. Map its fields next."); onDone(); onClose(); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} title="Upload a contract template" onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!file || !f.code || !f.name} onClick={submit}>Upload template</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <p className="text-ink-soft">Upload a fillable PDF (AcroForm). Name fields after the data they hold using double underscores, e.g. <span className="font-mono">customer__full_name</span> or <span className="font-mono">approved__amount</span>, and they map themselves. Any other field can be mapped with an expression.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Template code"><Input value={f.code} placeholder="LOAN_AGREEMENT" onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
          <Field label="Language"><Input value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} /></Field>
        </div>
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Description"><TextArea rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Toggle checked={f.requires_signature} onChange={(v) => setF({ ...f, requires_signature: v })} label="Customer must sign this contract" />
        <Field label="Fillable PDF"><input type="file" accept=".pdf" className="block w-full text-[13px]" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
      </div>
    </Modal>
  );
}

function TemplateDetail({ tpl, canEdit, onSaved }: { tpl: any; canEdit: boolean; onSaved: (t: any) => void }) {
  const [map, setMap] = useState<Record<string, string>>(tpl.field_mappings || {});
  const [preview, setPreview] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setMap(tpl.field_mappings || {}); setPreview(null); }, [tpl.id, tpl.version]);
  const save = async (extra: any = {}) => {
    setBusy(true);
    try { const t = await api(`/contract-templates/${tpl.id}`, { method: "PUT", body: { field_mappings: map, ...extra } }); onSaved(t); toast("Template saved"); } catch (e: any) { toast(e.message, "breach"); } finally { setBusy(false); }
  };
  const runPreview = async () => setPreview(await api(`/contract-templates/${tpl.id}/preview`, { method: "POST" }));
  const newVersion = async (file: File) => {
    const form = new FormData(); form.append("file", file);
    try { onSaved(await api(`/contract-templates/${tpl.id}/version`, { form })); toast("New version uploaded; mappings for removed fields were dropped"); } catch (e: any) { toast(e.message, "breach"); }
  };
  return (
    <Panel title={<span className="flex items-center gap-2">{tpl.name}<Badge>{tpl.code} v{tpl.version}</Badge>{!tpl.is_active && <Badge tone="caution">Inactive</Badge>}</span>}
      actions={<>
        <Button variant="ghost" onClick={() => openFile(`/contract-templates/${tpl.id}/download`)}><Eye className="h-4 w-4" />Blank PDF</Button>
        <Button variant="ghost" onClick={() => openFile(`/contract-templates/${tpl.id}/preview.pdf`)}><FlaskConical className="h-4 w-4" />Sample filled</Button>
      </>}>
      {tpl.description && <p className="mb-4 text-ink-soft">{tpl.description}</p>}
      <div className="mb-4 flex flex-wrap items-center gap-5">
        <Toggle checked={tpl.requires_signature} onChange={(v) => canEdit && save({ requires_signature: v })} label="Requires customer signature" />
        <Toggle checked={tpl.flatten_output} onChange={(v) => canEdit && save({ flatten_output: v })} label="Lock fields in generated contract" />
        <Toggle checked={tpl.is_active} onChange={(v) => canEdit && save({ is_active: v })} label="Active" />
      </div>
      <table className="w-full text-[13px]">
        <thead className="text-left text-[12px] text-ink-soft"><tr><th className="pb-2 font-medium">PDF field</th><th className="pb-2 font-medium">Type</th><th className="pb-2 font-medium">Value expression</th>{preview && <th className="pb-2 font-medium">Sample value</th>}</tr></thead>
        <tbody>
          {tpl.fields.map((f: any) => {
            const auto = f.name.includes("__") ? f.name.replace(/__/g, ".") : null;
            return (
              <tr key={f.name} className="border-t border-line/70 align-top">
                <td className="py-2 pr-3 font-mono text-[12px]">{f.name}</td>
                <td className="py-2 pr-3 text-ink-soft">{f.type}</td>
                <td className="py-2 pr-3"><input list="expr-vars" disabled={!canEdit} className="field-input font-mono text-[12px]" value={map[f.name] || ""} placeholder={auto ? `auto: ${auto}` : "not mapped"} onChange={(e) => setMap({ ...map, [f.name]: e.target.value })} /></td>
                {preview && <td className="max-w-[260px] py-2 text-[12.5px]">{preview.errors[f.name] ? <span className="text-breach">{preview.errors[f.name]}</span> : preview.unfilled.includes(f.name) ? <span className="text-caution">blank</span> : <span className="whitespace-pre-wrap">{String(preview.values[f.name] ?? "")}</span>}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="mt-4 flex flex-wrap gap-2">
        {canEdit && <Button busy={busy} onClick={() => save()}>Save mappings</Button>}
        <Button variant="secondary" onClick={runPreview}><FlaskConical className="h-4 w-4" />Check with sample data</Button>
        {canEdit && <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-line px-3 py-2 text-[13px] font-medium hover:border-seal"><Upload className="h-4 w-4" />Upload new version<input type="file" accept=".pdf" className="sr-only" onChange={(e) => e.target.files?.[0] && newVersion(e.target.files[0])} /></label>}
      </div>
      <p className="mt-3 text-[12px] text-ink-soft">Expressions use the same variables as product rules, plus helpers such as <span className="font-mono">fmt_money(approved.amount)</span>, <span className="font-mono">number_to_words(approved.amount, approved.currency)</span> and <span className="font-mono">concat(customer.address, ", ", customer.city)</span>. Last updated {date(tpl.updated_at)}.</p>
    </Panel>
  );
}

export default function Templates() {
  const { has } = useAuth();
  const canEdit = has("HEAD_OF_CREDIT", "ADMIN");
  const { data, setData, loading, reload } = useAsync<any[]>(() => api("/contract-templates"), []);
  const [vars, setVars] = useState<{ path: string; sample: any }[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [upload, setUpload] = useState(false);
  useEffect(() => { api("/products/meta").then((m) => setVars(m.variables)).catch(() => {}); }, []);
  useEffect(() => { if (data?.length && sel == null) setSel(data[0].id); }, [data]);
  const current = data?.find((t) => t.id === sel);
  return (
    <>
      <datalist id="expr-vars">{vars.map((v) => <option key={v.path} value={v.path}>{String(v.sample ?? "")}</option>)}</datalist>
      <PageHeader title="Contract templates" subtitle="Fillable PDF contracts. The Contract Agent fills them from the approved terms once the Chief of Credit approves."
        actions={canEdit && <Button onClick={() => setUpload(true)}><Upload className="h-4 w-4" />Upload template</Button>} />
      <UploadTemplate open={upload} onClose={() => setUpload(false)} onDone={reload} />
      {loading ? <Spinner /> : !data?.length ? <Empty title="No templates yet">Upload a fillable PDF to get started.</Empty> : (
        <div className="grid gap-5 lg:grid-cols-[280px_1fr]">
          <nav aria-label="Templates" className="space-y-1">
            {data.map((t) => (
              <button key={t.id} onClick={() => setSel(t.id)} className={`flex w-full items-start gap-2.5 rounded-md px-3 py-2.5 text-left ${sel === t.id ? "bg-white shadow-sm ring-1 ring-line" : "hover:bg-white/60"}`}>
                <FileSignature className={`mt-0.5 h-4 w-4 shrink-0 ${sel === t.id ? "text-seal" : "text-ink-soft"}`} />
                <span><span className="block font-medium">{t.name}</span><span className="text-[12px] text-ink-soft">{t.code} / {t.fields.length} fields / {humanize(t.language)}</span></span>
              </button>
            ))}
          </nav>
          {current && <TemplateDetail tpl={current} canEdit={canEdit} onSaved={(t) => setData(data.map((x) => (x.id === t.id ? t : x)))} />}
        </div>
      )}
    </>
  );
}

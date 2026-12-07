import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { FlaskConical, Plus, Power, Trash2 } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { humanize } from "../format";
import { Alert, Badge, Button, Field, Input, Panel, PageHeader, Select, Spinner, Tabs, TextArea, Toggle, toast } from "../ui";
import { RulesTable } from "./appTabs";

type Col = { key: string; label: string; type?: "text" | "number" | "expr" | "bool" | "select" | "list"; options?: string[]; width?: string; placeholder?: string; span?: number };

/** Expression input with variable autocomplete and a live tester. */
function ExprInput({ value, onChange, productId, placeholder }: { value: string; onChange: (v: string) => void; productId?: number; placeholder?: string }) {
  const [res, setRes] = useState<{ ok: boolean; result?: any; error?: string } | null>(null);
  const test = async () => setRes(await api("/expressions/test", { body: { expression: value, product_id: productId } }));
  return (
    <div>
      <div className="flex gap-1">
        <input list="expr-vars" className="field-input font-mono text-[12.5px]" value={value ?? ""} placeholder={placeholder} onChange={(e) => { onChange(e.target.value); setRes(null); }} />
        <button type="button" title="Test against the sample application" aria-label="Test expression" disabled={!value} onClick={test} className="rounded-md border border-line px-2 text-ink-soft hover:border-seal hover:text-seal disabled:opacity-40"><FlaskConical className="h-4 w-4" /></button>
      </div>
      {res && <div className={`mt-1 text-[11.5px] ${res.ok ? "text-pass" : "text-breach"}`}>{res.ok ? `Sample result: ${JSON.stringify(res.result)}` : res.error}</div>}
    </div>
  );
}

function cell(c: Col, r: any, set: (k: string, v: any) => void, productId?: number) {
  return c.type === "expr" ? <ExprInput value={r[c.key] ?? ""} placeholder={c.placeholder} productId={productId} onChange={(v) => set(c.key, v)} />
    : c.type === "bool" ? <input type="checkbox" className="mt-2.5 h-4 w-4 accent-seal" checked={!!r[c.key]} onChange={(e) => set(c.key, e.target.checked)} aria-label={c.label} />
    : c.type === "select" ? <Select value={r[c.key] ?? ""} options={c.options || []} onChange={(e) => set(c.key, e.target.value)} />
    : c.type === "list" ? <Input value={(r[c.key] || []).join(", ")} placeholder={c.placeholder} onChange={(e) => set(c.key, e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} />
    : <Input type={c.type === "number" ? "number" : "text"} placeholder={c.placeholder} value={r[c.key] ?? ""} onChange={(e) => set(c.key, c.type === "number" ? Number(e.target.value) : e.target.value)} />;
}

/** One bordered block per row: suits rows whose expressions need room. */
function StackedEditor({ rows, cols, onChange, blank, productId, addLabel }: { rows: any[]; cols: Col[]; onChange: (r: any[]) => void; blank: any; productId?: number; addLabel: string }) {
  const set = (i: number) => (k: string, v: any) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <div className="space-y-3">
      {rows.map((r, i) => (
        <div key={i} className="relative rounded-md border border-line bg-paper/40 p-4 pr-12">
          <button type="button" aria-label="Remove" className="absolute right-4 top-4 text-ink-soft hover:text-breach" onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
          <div className="grid gap-3 md:grid-cols-6">
            {cols.map((c) => <label key={c.key} className="block" style={{ gridColumn: `span ${c.span || 1} / span ${c.span || 1}` }}><span className="mb-1 block text-[12px] text-ink-soft">{c.label}</span>{cell(c, r, set(i), productId)}</label>)}
          </div>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...rows, { ...blank }])}><Plus className="h-4 w-4" />{addLabel}</Button>
    </div>
  );
}

function ListEditor({ rows, cols, onChange, blank, productId, addLabel }: { rows: any[]; cols: Col[]; onChange: (r: any[]) => void; blank: any; productId?: number; addLabel: string }) {
  const set = (i: number, k: string, v: any) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="text-left text-[12px] text-ink-soft"><tr>{cols.map((c) => <th key={c.key} className="pb-2 pr-2 font-medium" style={{ width: c.width }}>{c.label}</th>)}<th className="w-10" /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className="align-top">
                {cols.map((c) => (
                  <td key={c.key} className="pb-2 pr-2">
                    {cell(c, r, (k, v) => set(i, k, v), productId)}
                  </td>
                ))}
                <td className="pb-2"><button type="button" aria-label="Remove row" className="mt-2 text-ink-soft hover:text-breach" onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Button variant="secondary" className="mt-1" onClick={() => onChange([...rows, { ...blank }])}><Plus className="h-4 w-4" />{addLabel}</Button>
    </div>
  );
}

function Num({ label, value, onChange, hint, step }: { label: string; value: any; onChange: (v: number | null) => void; hint?: string; step?: string }) {
  return <Field label={label} hint={hint}><Input type="number" step={step} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} /></Field>;
}

export default function ProductEditor() {
  const { id } = useParams();
  const nav = useNavigate();
  const { has } = useAuth();
  const canEdit = has("HEAD_OF_CREDIT");
  const [meta, setMeta] = useState<any>(null);
  const [p, setP] = useState<any>(null);
  const [tab, setTab] = useState("general");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sim, setSim] = useState<any>(null);

  useEffect(() => {
    api("/products/meta").then((m) => {
      setMeta(m);
      if (!id) setP({ code: "", name: "", description: "", category: "PERSONAL", currency: "USD", status: "DRAFT", version: 1, config: m.default_config });
    });
    if (id) api(`/products/${id}`).then(setP).catch((e) => setError(e.message));
  }, [id]);

  if (!p || !meta) return error ? <Alert>{error}</Alert> : <Spinner />;
  const cfg = p.config;
  const setCfg = (k: string, v: any) => setP({ ...p, config: { ...cfg, [k]: v } });
  const setIn = (sec: string, k: string, v: any) => setCfg(sec, { ...cfg[sec], [k]: v });
  const pid = p.id as number | undefined;

  const save = async () => {
    setBusy(true); setError(null);
    try {
      const body = { code: p.code, name: p.name, description: p.description, category: p.category, currency: p.currency, config: cfg };
      const saved = id ? await api(`/products/${id}`, { method: "PUT", body }) : await api("/products", { body });
      setP(saved); toast(id ? `Saved ${saved.code} v${saved.version}` : `Created ${saved.code}`);
      if (!id) nav(`/products/${saved.id}`, { replace: true });
    } catch (e: any) { setError(e.message); window.scrollTo({ top: 0 }); } finally { setBusy(false); }
  };
  const op = async (o: string) => {
    try { setP(await api(`/products/${id}/${o}`, { method: "POST" })); toast(o === "activate" ? "Product is live for new applications" : "Product deactivated"); } catch (e: any) { setError(e.message); }
  };
  const simulate = async () => { try { setSim(await api(`/products/${id}/simulate`, { body: {} })); } catch (e: any) { toast(e.message, "breach"); } };

  const tabs = [
    { key: "general", label: "General" }, { key: "limits", label: "Limits & pricing" }, { key: "security", label: "Collateral & guarantors" },
    { key: "rules", label: `Policy rules (${cfg.rules.length})` }, { key: "documents", label: `Documents (${cfg.documents.length})` },
    { key: "contracts", label: `Contracts (${cfg.contracts.length})` }, { key: "qc", label: `QC checklist (${cfg.qc_checklist.length})` },
    { key: "fields", label: "Extra fields" }, ...(id ? [{ key: "simulate", label: "Test run" }] : []),
  ];

  return (
    <>
      <datalist id="expr-vars">{meta.variables.map((v: any) => <option key={v.path} value={v.path}>{String(v.sample ?? "")}</option>)}</datalist>
      <PageHeader
        title={id ? <span className="flex items-center gap-3">{p.code}<Badge tone={p.status === "ACTIVE" ? "pass" : p.status === "DRAFT" ? "caution" : "neutral"}>{humanize(p.status)} v{p.version}</Badge></span> : "New loan product"}
        subtitle={id ? p.name : "Define the product's code, limits, pricing and credit policy. It stays in draft until you activate it."}
        actions={canEdit && <>
          {id && p.status !== "ACTIVE" && <Button variant="secondary" onClick={() => op("activate")}><Power className="h-4 w-4" />Activate</Button>}
          {id && p.status === "ACTIVE" && <Button variant="secondary" onClick={() => op("deactivate")}>Deactivate</Button>}
          <Button busy={busy} onClick={save}>{id ? "Save changes" : "Create product"}</Button>
        </>} />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {p.status === "ACTIVE" && canEdit && <div className="mb-4"><Alert tone="seal">This product is live. Saving creates version {p.version + 1}; applications already submitted keep the version they were submitted under.</Alert></div>}
      <Tabs tabs={tabs} active={tab} onChange={setTab} />
      <fieldset disabled={!canEdit} className="mt-5 min-w-0">
        {tab === "general" && (
          <Panel>
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Product code" hint="Upper case letters, digits, _ and -. Cannot change after creation."><Input value={p.code} disabled={!!id} onChange={(e) => setP({ ...p, code: e.target.value.toUpperCase() })} /></Field>
              <Field label="Product name"><Input value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></Field>
              <Field label="Category"><Select value={p.category} options={meta.categories} onChange={(e) => setP({ ...p, category: e.target.value })} /></Field>
              <Field label="Currency" hint="ISO 4217 code"><Input maxLength={3} value={p.currency} onChange={(e) => setP({ ...p, currency: e.target.value.toUpperCase() })} /></Field>
              <Field label="Description" className="md:col-span-2"><TextArea rows={2} value={p.description || ""} onChange={(e) => setP({ ...p, description: e.target.value })} /></Field>
              <Field label="Eligible employment types" className="md:col-span-2">
                <div className="flex flex-wrap gap-x-5 gap-y-2 pt-1">{meta.employment_types.map((t: string) => (
                  <label key={t} className="inline-flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-seal" checked={cfg.eligible_employment_types.includes(t)}
                    onChange={(e) => setCfg("eligible_employment_types", e.target.checked ? [...cfg.eligible_employment_types, t] : cfg.eligible_employment_types.filter((x: string) => x !== t))} />{humanize(t)}</label>
                ))}</div>
              </Field>
              <Field label="Loan purposes" hint="Comma separated; shown as a pick list to originators" className="md:col-span-2"><Input value={cfg.loan_purposes.join(", ")} onChange={(e) => setCfg("loan_purposes", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} /></Field>
              <Field label="Standard approval conditions" hint="One per line; added to every approval for this product" className="md:col-span-2"><TextArea rows={3} value={cfg.default_conditions.join("\n")} onChange={(e) => setCfg("default_conditions", e.target.value.split("\n"))} /></Field>
              <Field label="Policy summary for the AI agents" hint="A short plain-language summary of this product's policy. The agents read it with the policy library." className="md:col-span-2"><TextArea rows={4} value={cfg.policy_summary || ""} onChange={(e) => setCfg("policy_summary", e.target.value)} /></Field>
            </div>
          </Panel>
        )}
        {tab === "limits" && (
          <div className="grid gap-5 xl:grid-cols-2">
            <Panel title="Limits">
              <div className="grid gap-4 sm:grid-cols-2">
                <Num label="Minimum amount" value={cfg.limits.min_amount} onChange={(v) => setIn("limits", "min_amount", v)} />
                <Num label="Maximum amount" value={cfg.limits.max_amount} onChange={(v) => setIn("limits", "max_amount", v)} />
                <Num label="Minimum tenor (months)" value={cfg.limits.min_tenor_months} onChange={(v) => setIn("limits", "min_tenor_months", v)} />
                <Num label="Maximum tenor (months)" value={cfg.limits.max_tenor_months} onChange={(v) => setIn("limits", "max_tenor_months", v)} />
                <Num label="Minimum age" value={cfg.limits.min_age} onChange={(v) => setIn("limits", "min_age", v)} />
                <Num label="Maximum age at maturity" value={cfg.limits.max_age_at_maturity} onChange={(v) => setIn("limits", "max_age_at_maturity", v)} />
                <Num label="Maximum debt burden ratio (%)" hint="All installments over net income" value={cfg.limits.max_dbr} onChange={(v) => setIn("limits", "max_dbr", v)} />
                <Num label="Maximum loan-to-value (%)" hint="Leave blank for unsecured products" value={cfg.limits.max_ltv} onChange={(v) => setIn("limits", "max_ltv", v)} />
                <Num label="Minimum monthly income" value={cfg.limits.min_monthly_income} onChange={(v) => setIn("limits", "min_monthly_income", v)} />
                <Num label="Minimum service (months)" value={cfg.limits.min_employment_months} onChange={(v) => setIn("limits", "min_employment_months", v)} />
              </div>
            </Panel>
            <Panel title="Pricing">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Rate type"><Select value={cfg.pricing.rate_type} options={["FIXED", "VARIABLE"]} onChange={(e) => setIn("pricing", "rate_type", e.target.value)} /></Field>
                <Num label="Standard rate (% p.a.)" step="0.01" value={cfg.pricing.interest_rate} onChange={(v) => setIn("pricing", "interest_rate", v)} />
                <Num label="Floor rate (%)" step="0.01" value={cfg.pricing.min_rate} onChange={(v) => setIn("pricing", "min_rate", v)} />
                <Num label="Ceiling rate (%)" step="0.01" value={cfg.pricing.max_rate} onChange={(v) => setIn("pricing", "max_rate", v)} />
                <Num label="Admin fee (%)" step="0.01" value={cfg.pricing.admin_fee_pct} onChange={(v) => setIn("pricing", "admin_fee_pct", v)} />
                <Num label="Minimum admin fee" value={cfg.pricing.admin_fee_min} onChange={(v) => setIn("pricing", "admin_fee_min", v)} />
                <Num label="Life insurance (% of amount)" step="0.01" value={cfg.pricing.insurance_pct} onChange={(v) => setIn("pricing", "insurance_pct", v)} />
              </div>
            </Panel>
          </div>
        )}
        {tab === "security" && (
          <div className="grid gap-5 xl:grid-cols-2">
            <Panel title="Collateral">
              <div className="space-y-4">
                <Toggle checked={cfg.collateral.required} onChange={(v) => setIn("collateral", "required", v)} label="Collateral is required" />
                <Field label="Accepted collateral types">
                  <div className="flex flex-wrap gap-x-5 gap-y-2 pt-1">{meta.collateral_types.map((t: string) => (
                    <label key={t} className="inline-flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-seal" checked={cfg.collateral.allowed_types.includes(t)}
                      onChange={(e) => setIn("collateral", "allowed_types", e.target.checked ? [...cfg.collateral.allowed_types, t] : cfg.collateral.allowed_types.filter((x: string) => x !== t))} />{humanize(t)}</label>
                  ))}</div>
                </Field>
                <Num label="Minimum coverage (% of loan)" value={cfg.collateral.min_coverage_pct} onChange={(v) => setIn("collateral", "min_coverage_pct", v)} />
              </div>
            </Panel>
            <Panel title="Guarantors">
              <div className="space-y-4">
                <Field label="Guarantor required when" hint="Expression; leave blank if never required"><ExprInput value={cfg.guarantor.required_when || ""} productId={pid} placeholder="loan.amount > 30000" onChange={(v) => setIn("guarantor", "required_when", v || null)} /></Field>
                <Num label="Minimum number of guarantors" value={cfg.guarantor.min_count} onChange={(v) => setIn("guarantor", "min_count", v)} />
              </div>
            </Panel>
          </div>
        )}
        {tab === "rules" && (
          <Panel title="Policy rules" actions={<span className="text-[12.5px] text-ink-soft">Built-in limits are always checked. Add bank-specific rules here.</span>}>
            <p className="mb-4 max-w-3xl text-ink-soft">Each rule is an expression that must be true for the application to comply, for example <code className="rounded bg-paper px-1">bureau.score &gt;= 600</code> or <code className="rounded bg-paper px-1">employment.salary_transfer or loan.amount &lt;= 10000</code>. Hard rules are breaches that need an approved exception; soft rules are advisory. Use the flask to test against the sample application.</p>
            <StackedEditor rows={cfg.rules} onChange={(r) => setCfg("rules", r)} productId={pid} addLabel="Add rule" blank={{ code: "", description: "", expression: "", severity: "HARD", applies_when: null, policy_ref: "", message: "" }}
              cols={[{ key: "code", label: "Code" }, { key: "description", label: "Description", span: 3 }, { key: "severity", label: "Severity", type: "select", options: ["HARD", "SOFT"] }, { key: "policy_ref", label: "Policy reference" },
                { key: "expression", label: "Must be true", type: "expr", span: 3 }, { key: "applies_when", label: "Only when", type: "expr", placeholder: "always", span: 3 }, { key: "message", label: "Message shown on breach", span: 6 }]} />
            <details className="mt-5 text-[12.5px] text-ink-soft"><summary className="cursor-pointer">Available variables and functions</summary>
              <div className="mt-2 columns-2 gap-6 font-mono text-[11.5px] md:columns-4">{meta.variables.map((v: any) => <div key={v.path} title={`Sample: ${JSON.stringify(v.sample)}`}>{v.path}</div>)}</div>
              <p className="mt-3">Functions: <span className="font-mono">{meta.functions.join(", ")}</span></p>
            </details>
          </Panel>
        )}
        {tab === "documents" && (
          <Panel title="Required documents">
            <ListEditor rows={cfg.documents} onChange={(r) => setCfg("documents", r)} productId={pid} addLabel="Add document" blank={{ code: "", name: "", mandatory: true, condition: null, stage: "APPLICATION" }}
              cols={[{ key: "code", label: "Code", width: "160px" }, { key: "name", label: "Name" }, { key: "stage", label: "Stage", type: "select", options: ["APPLICATION", "CONTRACT", "EXECUTION"], width: "150px" },
                { key: "condition", label: "Required when", type: "expr", placeholder: "always" }, { key: "mandatory", label: "Mandatory", type: "bool", width: "80px" }]} />
          </Panel>
        )}
        {tab === "contracts" && (
          <Panel title="Contract templates">
            <p className="mb-4 max-w-3xl text-ink-soft">After final approval, the Contract Agent fills every template bound here whose condition is true, in the order given. Templates are managed under Contract templates.</p>
            <ListEditor rows={cfg.contracts} onChange={(r) => setCfg("contracts", r)} productId={pid} addLabel="Bind template" blank={{ template_code: meta.templates[0]?.code || "", condition: null, order: cfg.contracts.length + 1 }}
              cols={[{ key: "template_code", label: "Template", type: "select", options: meta.templates.map((t: any) => t.code), width: "240px" }, { key: "condition", label: "Generate when", type: "expr", placeholder: "always" }, { key: "order", label: "Order", type: "number", width: "90px" }]} />
            <ul className="mt-4 text-[12.5px] text-ink-soft">{meta.templates.map((t: any) => <li key={t.code}><span className="font-mono">{t.code}</span> {t.name}</li>)}</ul>
          </Panel>
        )}
        {tab === "qc" && (
          <Panel title="Credit QC checklist">
            <p className="mb-4 max-w-3xl text-ink-soft">The QC Agent evaluates the automatic checks and flags the rest for the QC officer. Approval conditions, contract signatures and mandatory documents are always checked.</p>
            <StackedEditor rows={cfg.qc_checklist} onChange={(r) => setCfg("qc_checklist", r)} productId={pid} addLabel="Add check" blank={{ code: "", description: "", auto_check: null, document_type: null }}
              cols={[{ key: "code", label: "Code" }, { key: "description", label: "Check", span: 3 }, { key: "document_type", label: "Evidence document type", span: 2 }, { key: "auto_check", label: "Automatic check (leave blank for manual)", type: "expr", placeholder: "manual", span: 6 }]} />
          </Panel>
        )}
        {tab === "fields" && (
          <Panel title="Extra application fields">
            <p className="mb-4 max-w-3xl text-ink-soft">Fields the originator fills for this product only. They are available to rules and contract mappings as <span className="font-mono">extra.&lt;key&gt;</span>.</p>
            <ListEditor rows={cfg.custom_fields} onChange={(r) => setCfg("custom_fields", r)} addLabel="Add field" blank={{ key: "", label: "", type: "text", options: [], required: false, help: "" }}
              cols={[{ key: "key", label: "Key", width: "160px" }, { key: "label", label: "Label" }, { key: "type", label: "Type", type: "select", options: ["text", "number", "date", "select", "boolean"], width: "120px" },
                { key: "options", label: "Options (select)", type: "list", placeholder: "A, B, C" }, { key: "required", label: "Required", type: "bool", width: "80px" }]} />
          </Panel>
        )}
      </fieldset>
      {tab === "simulate" && id && (
        <Panel title="Test run against the sample application" actions={<Button variant="secondary" onClick={simulate}><FlaskConical className="h-4 w-4" />Run saved rules</Button>}>
          <p className="mb-4 text-ink-soft">Runs the saved version of this product against a built-in sample applicant, so you can check limits and custom rules before activating.</p>
          {sim && <>
            <div className="mb-4 grid grid-cols-2 gap-3 text-[13px] sm:grid-cols-5">{[["Installment", sim.metrics.installment], ["DBR %", sim.metrics.dbr], ["LTV %", sim.metrics.ltv ?? "—"], ["Age at maturity", sim.metrics.age_at_maturity], ["Admin fee", sim.metrics.admin_fee]].map(([k, v]) => <div key={k as string} className="rounded-md bg-paper px-3 py-2"><div className="text-[12px] text-ink-soft">{k}</div><div className="font-semibold">{v}</div></div>)}</div>
            <RulesTable rules={sim.rules} />
          </>}
        </Panel>
      )}
    </>
  );
}

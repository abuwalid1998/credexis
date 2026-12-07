import { useState } from "react";
import { CheckCircle2, PlugZap, XCircle } from "lucide-react";
import { api } from "../../api";
import { dateTime, humanize } from "../../format";
import { Badge, Button, Field, Input, PageHeader, Panel, Select, Spinner, Toggle, toast, useAsync } from "../../ui";

const CHOICES: Record<string, Record<string, { value: string; label: string }[]>> = {
  llm: { provider: [{ value: "anthropic", label: "Anthropic Claude (cloud API)" }, { value: "openai_compatible", label: "OpenAI-compatible endpoint (on-premise)" }, { value: "offline", label: "Deterministic (no AI calls)" }] },
  embeddings: { provider: [{ value: "local", label: "Built-in local model" }, { value: "openai_compatible", label: "OpenAI-compatible embeddings endpoint" }] },
  core_banking: { mode: [{ value: "mock", label: "Simulated (demo)" }, { value: "http", label: "REST adapter" }] },
  credit_bureau: { mode: [{ value: "mock", label: "Simulated (demo)" }, { value: "http", label: "REST adapter" }] },
  storage: { backend: [{ value: "local", label: "Local volume" }, { value: "s3", label: "S3-compatible object storage" }] },
};
const LABELS: Record<string, string> = {
  base_url: "Base URL", api_key: "API key", endpoint_url: "Endpoint URL", use_tls: "Use TLS", from_email: "From address",
  timeout_seconds: "Timeout (seconds)", access_key_id: "Access key ID", secret_access_key: "Secret access key", auth_header: "Auth header",
};
const label = (k: string) => LABELS[k] || humanize(k);
const HELP: Record<string, string> = {
  base_url: "Root URL of the service", default_model: "Used when an agent has no model of its own", timeout_seconds: "Request timeout",
  auth_header: "Header that carries the API key", dimensions: "Vector size; changing it requires re-indexing the policy library",
  endpoint_url: "Leave blank for AWS S3; set for MinIO or Ceph", prefix: "Key prefix inside the bucket",
};

function IntegrationCard({ item, onSaved }: { item: any; onSaved: (i: any) => void }) {
  const [config, setConfig] = useState<any>(item.config);
  const [enabled, setEnabled] = useState(item.enabled);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(item.last_test_at ? { ok: item.last_test_ok, message: item.last_test_message } : null);
  const save = async () => {
    setBusy(true);
    try { onSaved(await api(`/admin/integrations/${item.key}`, { method: "PUT", body: { enabled, config, secrets: Object.fromEntries(Object.entries(secrets).filter(([, v]) => v)) } })); setSecrets({}); toast(`${item.label} saved`); }
    catch (e: any) { toast(e.message, "breach"); } finally { setBusy(false); }
  };
  const test = async () => { setTesting(true); try { setResult(await api(`/admin/integrations/${item.key}/test`, { method: "POST" })); } finally { setTesting(false); } };
  return (
    <Panel title={<span className="flex items-center gap-2"><PlugZap className="h-4 w-4 text-seal" />{item.label}</span>} actions={<Toggle checked={enabled} onChange={setEnabled} label="Enabled" />}>
      <p className="mb-4 text-ink-soft">{item.description}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        {Object.entries(config).map(([k, v]) => (
          <Field key={k} label={label(k)} hint={HELP[k]}>
            {CHOICES[item.key]?.[k] ? <Select value={String(v)} options={CHOICES[item.key][k]} onChange={(e) => setConfig({ ...config, [k]: e.target.value })} />
              : typeof v === "boolean" ? <Toggle checked={v} onChange={(b) => setConfig({ ...config, [k]: b })} label={v ? "On" : "Off"} />
              : <Input type={typeof v === "number" ? "number" : "text"} value={String(v ?? "")} onChange={(e) => setConfig({ ...config, [k]: typeof v === "number" ? Number(e.target.value) : e.target.value })} />}
          </Field>
        ))}
        {Object.entries(item.secrets).map(([k, s]: [string, any]) => (
          <Field key={k} label={label(k)} hint={s.is_set ? `Stored encrypted (${s.masked}). Leave blank to keep it.` : "Not set"}>
            <Input type="password" autoComplete="off" value={secrets[k] || ""} placeholder={s.is_set ? "••••••••" : ""} onChange={(e) => setSecrets({ ...secrets, [k]: e.target.value })} />
          </Field>
        ))}
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button busy={busy} onClick={save}>Save</Button>
        <Button variant="secondary" busy={testing} onClick={test}>Test connection</Button>
        {result && <span className={`inline-flex items-center gap-1.5 text-[13px] ${result.ok ? "text-pass" : "text-breach"}`}>{result.ok ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}{result.message}</span>}
      </div>
      {item.last_test_at && <p className="mt-2 text-[12px] text-ink-soft">Last tested {dateTime(item.last_test_at)}</p>}
    </Panel>
  );
}

export default function Integrations() {
  const { data, setData, loading } = useAsync<any[]>(() => api("/admin/integrations"), []);
  return (
    <>
      <PageHeader title="Integrations" subtitle="Connect the AI provider, core banking, credit bureau, e-mail and document storage. Secrets are encrypted at rest and never shown again." />
      {loading || !data ? <Spinner /> : (
        <div className="grid gap-5 xl:grid-cols-2">
          {data.map((i) => <IntegrationCard key={i.key} item={i} onSaved={(n) => setData(data.map((x) => (x.key === n.key ? n : x)))} />)}
        </div>
      )}
      <p className="mt-6 text-[12.5px] text-ink-soft">The REST adapter contract for core banking and credit bureau is documented in docs/INTEGRATIONS.md. <Badge>mock</Badge> mode returns realistic simulated data so the full workflow can be demonstrated without live systems.</p>
    </>
  );
}

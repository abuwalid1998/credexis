import { useState } from "react";
import { Bot, RotateCcw } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { dateTime, humanize } from "../../format";
import { Alert, Badge, Button, Field, Input, PageHeader, Panel, Select, Spinner, Tabs, TextArea, Toggle, toast, useAsync } from "../../ui";

const ABOUT: Record<string, string> = {
  credit_overview: "Reads each submitted application, pulls bureau and core-banking data, runs the policy rules, searches the credit policy library and writes the cited credit overview the analyst starts from.",
  contract: "After final approval, drafts the special-conditions clause from the approval conditions and fills the product's contract templates.",
  qc: "Before Credit QC, checks each approval condition against the uploaded evidence, verifies signed contracts and mandatory documents, and pre-marks the QC checklist.",
  policy_assistant: "Answers staff questions about the credit policy with citations to the library.",
};

function AgentForm({ name, cfg, meta, onSaved }: { name: string; cfg: any; meta: any; onSaved: (c: any) => void }) {
  const [f, setF] = useState(cfg);
  const [busy, setBusy] = useState(false);
  const save = async () => { setBusy(true); try { onSaved(await api(`/admin/agents/${name}`, { method: "PUT", body: f })); toast(`${humanize(name)} agent saved`); } catch (e: any) { toast(e.message, "breach"); } finally { setBusy(false); } };
  const reset = async () => { if (confirm("Replace the instructions with the shipped default?")) { const c = await api(`/admin/agents/${name}/reset-prompt`, { method: "POST" }); setF(c); onSaved(c); } };
  return (
    <Panel title={<span className="flex items-center gap-2"><Bot className="h-4 w-4 text-brass" />{humanize(name)} agent</span>} actions={<Toggle checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} label="Enabled" />}>
      <p className="mb-5 max-w-3xl text-ink-soft">{ABOUT[name]}</p>
      <div className="grid gap-4 md:grid-cols-4">
        <Field label="Model"><Input list="models" value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} /></Field>
        <Field label="Effort" hint="Higher effort reasons more thoroughly and costs more"><Select value={f.effort} options={meta.effort_levels} onChange={(e) => setF({ ...f, effort: e.target.value })} /></Field>
        <Field label="Max output tokens"><Input type="number" value={f.max_tokens} onChange={(e) => setF({ ...f, max_tokens: Number(e.target.value) })} /></Field>
        <Field label="Max tool rounds"><Input type="number" value={f.max_iterations} onChange={(e) => setF({ ...f, max_iterations: Number(e.target.value) })} /></Field>
      </div>
      <div className="mt-4 flex flex-wrap gap-6">
        <Toggle checked={f.use_fallbacks} onChange={(v) => setF({ ...f, use_fallbacks: v })} label="Fall back to another model if the primary is unavailable" />
        {"draft_special_conditions" in f && <Toggle checked={f.draft_special_conditions} onChange={(v) => setF({ ...f, draft_special_conditions: v })} label="Draft special-conditions clause" />}
      </div>
      <Field label="Instructions (system prompt)" className="mt-5"><TextArea rows={16} className="font-mono text-[12px] leading-relaxed" value={f.system_prompt} onChange={(e) => setF({ ...f, system_prompt: e.target.value })} /></Field>
      <div className="mt-4 flex gap-2"><Button busy={busy} onClick={save}>Save agent</Button><Button variant="secondary" onClick={reset}><RotateCcw className="h-4 w-4" />Restore default instructions</Button></div>
    </Panel>
  );
}

export default function Agents() {
  const { data, setData, loading } = useAsync<any>(() => api("/admin/agents"), []);
  const runs = useAsync<any[]>(() => api("/admin/agent-runs?limit=50"), []);
  const [tab, setTab] = useState("credit_overview");
  if (loading || !data) return <Spinner />;
  const names = Object.keys(data.agents);
  return (
    <>
      <datalist id="models">{data.suggested_models.map((m: string) => <option key={m} value={m} />)}</datalist>
      <PageHeader title="AI agents" subtitle="Models, effort and instructions for each agent. Every agent run is recorded with its tool calls for audit." />
      {(data.llm_provider === "offline" || !data.llm_enabled) && <div className="mb-4"><Alert tone="caution">No AI provider is connected, so agents run in deterministic mode: rules, retrieval and templates still work, without written analysis. <Link className="underline" to="/admin/integrations">Connect a provider</Link>.</Alert></div>}
      <Tabs tabs={[...names.map((n) => ({ key: n, label: humanize(n) })), { key: "runs", label: "Recent runs" }]} active={tab} onChange={setTab} />
      <div className="mt-5">
        {tab !== "runs" ? <AgentForm key={tab} name={tab} cfg={data.agents[tab]} meta={data} onSaved={(c) => setData({ ...data, agents: { ...data.agents, [tab]: c } })} /> : (
          <Panel flush>
            {!runs.data ? <div className="p-5"><Spinner /></div> : (
              <table className="w-full text-[13px]">
                <thead className="text-left text-[12px] text-ink-soft"><tr>{["Started", "Agent", "Application", "Mode / model", "Tool calls", "Tokens in / out", "Status"].map((h) => <th key={h} className="border-b border-line px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
                <tbody>{runs.data.map((r) => (
                  <tr key={r.id} className="border-b border-line/60">
                    <td className="px-4 py-2 text-ink-soft">{dateTime(r.started_at)}</td>
                    <td className="px-4 py-2">{humanize(r.agent)}</td>
                    <td className="px-4 py-2">{r.application_id ? <Link className="text-seal hover:underline" to={`/applications/${r.application_id}`}>#{r.application_id}</Link> : "—"}</td>
                    <td className="px-4 py-2 text-ink-soft">{r.mode}{r.model && ` / ${r.model}`}</td>
                    <td className="px-4 py-2">{r.tool_calls}</td>
                    <td className="px-4 py-2">{r.input_tokens.toLocaleString()} / {r.output_tokens.toLocaleString()}</td>
                    <td className="px-4 py-2"><Badge tone={r.status === "COMPLETED" ? "pass" : r.status === "FAILED" ? "breach" : "caution"}>{humanize(r.status)}</Badge>{r.error && <div className="max-w-xs truncate text-[11.5px] text-breach" title={r.error}>{r.error}</div>}</td>
                  </tr>
                ))}</tbody>
              </table>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}

import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, Clock, Pencil } from "lucide-react";
import { api } from "../api";
import { money } from "../format";
import { Alert, Badge, Button, Field, Input, Modal, STATUS_TONE, Select, Spinner, Tabs, TextArea, toast } from "../ui";
import { AiOverviewTab, AnalysisTab, ContractsTab, DocumentsTab, ExecutionTab, HistoryTab, OverviewTab, QcTab, TermsEditor } from "./appTabs";
import { uncoveredRules } from "./studyPanels";

const TRACK = [
  { key: "DRAFT", label: "Origination" },
  { key: "PENDING_ASSIGNMENT", label: "Assignment", also: ["SUBMITTED"] },
  { key: "UNDER_ANALYSIS", label: "Analysis" },
  { key: "PENDING_APPROVAL", label: "Approval" },
  { key: "CONTRACT_PREPARATION", label: "Contracts" },
  { key: "PENDING_QC", label: "Quality control", also: ["QC_RETURNED"] },
  { key: "PENDING_EXECUTION", label: "Execution" },
  { key: "EXECUTED", label: "Disbursed" },
];

function StageTrack({ app }: { app: any }) {
  let idx = TRACK.findIndex((t) => t.key === app.status || t.also?.includes(app.status));
  if (app.status === "RETURNED_FOR_INFO") idx = 0;
  const ended = ["REJECTED", "CANCELLED"].includes(app.status);
  return (
    <ol className="mt-5 grid grid-cols-4 gap-y-3 sm:grid-cols-8" aria-label="Workflow stage">
      {TRACK.map((t, i) => {
        const done = !ended && i < idx;
        const current = !ended && i === idx;
        const returned = current && ["RETURNED_FOR_INFO", "QC_RETURNED"].includes(app.status);
        return (
          <li key={t.key} className="relative pr-2" aria-current={current ? "step" : undefined}>
            <div className={`h-1.5 rounded-full ${done ? "bg-seal" : current ? (returned ? "bg-caution" : "bg-ink") : "bg-line"}`} />
            <div className={`mt-1.5 text-[12px] ${current ? "font-semibold text-ink" : done ? "text-seal-dark" : "text-ink-soft/70"}`}>{t.label}</div>
          </li>
        );
      })}
    </ol>
  );
}

function ActionDialog({ app, action, onClose, onDone }: { app: any; action: any; onClose: () => void; onDone: (a: any) => void }) {
  const [payload, setPayload] = useState<any>({});
  const [analysts, setAnalysts] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const a = action.action;
  useEffect(() => {
    if (a === "assign") api("/users/lookup?role=CREDIT_ANALYST").then(setAnalysts);
    if (a === "approve") {
      const r = app.analyst_review || {};
      const extra = (app.exceptions || []).filter((e: any) => e.status === "APPROVED").flatMap((e: any) => e.decision_conditions || []);
      const base = r.conditions || [];
      setPayload({ terms: r.proposed_terms, conditions: [...new Set([...base, ...extra])], exceptions_acknowledged: false });
    }
    if (a === "execute") setPayload({ disbursement_date: new Date().toISOString().slice(0, 10), disbursed_amount: app.metrics?.net_disbursement });
  }, [a]);
  const run = async () => {
    setBusy(true); setError(null);
    try {
      const res = await api(`/applications/${app.id}/actions/${a}`, { body: { payload } });
      toast(`${action.label}: done`);
      onDone(res);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const missingDocs = (app.document_checklist || []).filter((d: any) => d.mandatory && !d.provided && d.stage === "APPLICATION");
  const breaches = uncoveredRules(app, app.analyst_review?.rule_results_at_terms, true);
  const pendingExc = (app.exceptions || []).filter((e: any) => e.status === "PENDING");
  const approvedExc = (app.exceptions || []).filter((e: any) => e.status === "APPROVED");
  return (
    <Modal open title={action.label} onClose={onClose} wide={a === "approve"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant={action.style === "danger" ? "danger" : action.style === "success" ? "success" : "primary"} busy={busy} onClick={run}>{action.label}</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {a === "submit" && (
          <>
            <p>The application goes to the Credit Overview Agent, which checks it against the product rules and the credit policy, then to the Head of Credit.</p>
            {missingDocs.length > 0 && <Alert tone="caution">Mandatory documents not yet uploaded: {missingDocs.map((d: any) => d.name).join(", ")}. You can still submit; the credit team will see the gap.</Alert>}
          </>
        )}
        {a === "assign" && (
          <Field label="Credit analyst">
            <Select value={payload.analyst_id || ""} onChange={(e) => setPayload({ analyst_id: Number(e.target.value) })} placeholder="Choose an analyst"
              options={analysts.map((u) => ({ value: String(u.id), label: u.full_name }))} />
          </Field>
        )}
        {a === "approve" && (
          <>
            <p className="text-ink-soft">Review the analyst's proposed terms and conditions. What you approve here is written into the contracts.</p>
            <TermsEditor terms={payload.terms || {}} currency={app.currency} onChange={(t) => setPayload({ ...payload, terms: t })} />
            <Field label="Approval conditions" hint="One per line. These become contract clauses and QC checks.">
              <TextArea rows={5} value={(payload.conditions || []).join("\n")} onChange={(e) => setPayload({ ...payload, conditions: e.target.value.split("\n") })} />
            </Field>
            {approvedExc.length > 0 && <Alert tone="pass">Exceptions approved by the {app.exception_authority?.label}: {approvedExc.map((e: any) => e.title).join("; ")}.</Alert>}
            {pendingExc.length > 0 && <Alert tone="caution">{pendingExc.length} exception{pendingExc.length > 1 ? "s are" : " is"} awaiting a decision by the {app.exception_authority?.label}. Decide {pendingExc.length > 1 ? "them" : "it"} in the Analysis and decision tab first.</Alert>}
            {breaches.length > 0 && pendingExc.length === 0 && (app.can_decide_exceptions ? (
              <label className="flex items-start gap-2.5 rounded-md border border-breach/25 bg-breach-tint p-3 text-breach">
                <input type="checkbox" className="mt-1" checked={!!payload.exceptions_acknowledged} onChange={(e) => setPayload({ ...payload, exceptions_acknowledged: e.target.checked })} />
                <span>No exception was requested for: {breaches.map((b: any) => b.description).join("; ")}. As {app.exception_authority?.label} I grant these exceptions.</span>
              </label>
            ) : <Alert>The terms breach {breaches.map((b: any) => b.description).join("; ")} without an approved exception. Send the file back to the analyst to request one.</Alert>)}
            <Field label="Approval notes (optional)"><TextArea value={payload.notes || ""} onChange={(e) => setPayload({ ...payload, notes: e.target.value })} /></Field>
          </>
        )}
        {a === "execute" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Loan account number" hint="Leave empty to book in the core banking system automatically"><Input value={payload.loan_account_number || ""} onChange={(e) => setPayload({ ...payload, loan_account_number: e.target.value })} /></Field>
            <Field label="Disbursement date"><Input type="date" value={payload.disbursement_date || ""} onChange={(e) => setPayload({ ...payload, disbursement_date: e.target.value })} /></Field>
            <Field label={`Net amount disbursed (${app.currency})`}><Input type="number" value={payload.disbursed_amount ?? ""} onChange={(e) => setPayload({ ...payload, disbursed_amount: Number(e.target.value) })} /></Field>
            <Field label="Credited account"><Input value={payload.disbursement_account ?? app.data?.loan?.disbursement_account ?? ""} onChange={(e) => setPayload({ ...payload, disbursement_account: e.target.value })} /></Field>
            <Field label="Notes" className="sm:col-span-2"><TextArea value={payload.notes || ""} onChange={(e) => setPayload({ ...payload, notes: e.target.value })} /></Field>
          </div>
        )}
        {a === "submit_to_qc" && <p>Credit Quality Control receives the file. The QC Agent pre-checks the approval conditions, signed contracts and documents first.</p>}
        {a === "qc_clear" && <p>All checklist items are resolved. The file moves to Operations for execution.</p>}
        {action.requires_notes && (
          <Field label={a.includes("return") ? "What needs to be corrected" : "Reason"}>
            <TextArea rows={4} value={payload.notes || ""} onChange={(e) => setPayload({ ...payload, notes: e.target.value })} autoFocus />
          </Field>
        )}
      </div>
    </Modal>
  );
}

export default function ApplicationDetail() {
  const { id } = useParams();
  const [app, setApp] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("overview");
  const [action, setAction] = useState<any>(null);

  const load = () => api(`/applications/${id}`).then(setApp).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id]);
  const busy = app && (["PENDING", "RUNNING"].includes(app.ai_overview_status) || ["PENDING", "RUNNING"].includes(app.contracts_status) || ["PENDING", "RUNNING"].includes(app.qc_status) || app.status === "SUBMITTED");
  useEffect(() => { if (!busy) return; const t = setInterval(load, 3000); return () => clearInterval(t); }, [busy]);
  useEffect(() => {
    if (!app) return;
    const byStage: Record<string, string> = { UNDER_ANALYSIS: "analysis", PENDING_APPROVAL: "analysis", CONTRACT_PREPARATION: "contracts", QC_RETURNED: "contracts", PENDING_QC: "qc", PENDING_EXECUTION: "execution", PENDING_ASSIGNMENT: "ai" };
    if (byStage[app.status]) setTab(byStage[app.status]);
  }, [app?.status]);

  if (error) return <Alert>{error}</Alert>;
  if (!app) return <Spinner />;

  const amount = app.approved_amount ?? app.requested_amount;
  const tabs = [
    { key: "overview", label: "Application" },
    { key: "ai", label: <span className="inline-flex items-center gap-1.5">AI credit overview {app.ai_overview_status === "RUNNING" && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brass" />}</span> },
    { key: "analysis", label: <span className="inline-flex items-center gap-1.5">Analysis and decision {(app.exceptions || []).some((e: any) => e.status === "PENDING") && <Badge tone="caution">{app.exceptions.filter((e: any) => e.status === "PENDING").length} exception{app.exceptions.filter((e: any) => e.status === "PENDING").length > 1 ? "s" : ""}</Badge>}</span> },
    { key: "documents", label: `Documents (${app.documents.length})` },
    { key: "contracts", label: "Contracts" },
    { key: "qc", label: "Quality control" },
    { key: "execution", label: "Execution" },
    { key: "history", label: "History" },
  ];
  const lastReturn = app.return_notes?.[app.return_notes.length - 1];

  return (
    <>
      <div className="rounded-lg border border-line bg-white px-6 pb-5 pt-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[22px] font-semibold tracking-tight">{app.customer_name}</h1>
              <Badge tone={STATUS_TONE[app.status]}>{app.status_label}</Badge>
              {app.overdue && <Badge tone="breach"><Clock className="h-3 w-3" />Past SLA</Badge>}
            </div>
            <div className="mt-1 text-ink-soft">
              {app.reference} / {app.product_name} / {money(amount, app.currency, 0)} over {app.current_terms?.tenor_months ?? app.tenor_months} months / originated by {app.created_by?.full_name}{app.assigned_analyst ? `, analyst ${app.assigned_analyst.full_name}` : ""}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {app.is_originator && ["DRAFT", "RETURNED_FOR_INFO"].includes(app.status) && <Link to={`/applications/${app.id}/edit`}><Button variant="secondary"><Pencil className="h-4 w-4" />Edit</Button></Link>}
            {app.available_actions.map((a: any) => (
              <Button key={a.action} variant={a.style === "primary" ? "primary" : a.style === "success" ? "success" : a.style === "danger" ? "danger" : a.style === "warning" ? "warning" : "secondary"}
                onClick={() => (a.action === "recommend" ? setTab("analysis") : setAction(a))}>{a.label}</Button>
            ))}
          </div>
        </div>
        <StageTrack app={app} />
      </div>

      {lastReturn && ["RETURNED_FOR_INFO", "QC_RETURNED"].includes(app.status) && (
        <div className="mt-4"><Alert tone="caution"><span className="inline-flex items-center gap-1.5 font-semibold"><AlertTriangle className="h-4 w-4" />Returned by {lastReturn.by}:</span> {lastReturn.notes}</Alert></div>
      )}

      <div className="mt-5"><Tabs tabs={tabs} active={tab} onChange={setTab} /></div>
      <div className="mt-5">
        {tab === "overview" && <OverviewTab app={app} />}
        {tab === "ai" && <AiOverviewTab app={app} reload={load} />}
        {tab === "analysis" && <AnalysisTab app={app} onDone={setApp} reload={load} />}
        {tab === "documents" && <DocumentsTab app={app} reload={load} />}
        {tab === "contracts" && <ContractsTab app={app} reload={load} />}
        {tab === "qc" && <QcTab app={app} setApp={setApp} reload={load} />}
        {tab === "execution" && <ExecutionTab app={app} />}
        {tab === "history" && <HistoryTab app={app} />}
      </div>
      {action && <ActionDialog app={app} action={action} onClose={() => setAction(null)} onDone={(a) => { setApp(a); setAction(null); }} />}
    </>
  );
}

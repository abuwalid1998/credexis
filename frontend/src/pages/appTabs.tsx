import { useEffect, useState } from "react";
import { Bot, Check, Download, FileText, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, openFile } from "../api";
import { useAuth } from "../auth";
import { ROLE_LABELS, date, dateTime, humanize, money, pct } from "../format";
import { Alert, Badge, Button, Empty, Field, Input, KV, Panel, REC_TONE, RULE_TONE, Select, Spinner, TextArea, toast } from "../ui";
import { CorrespondencePanel, ExceptionsPanel, uncoveredRules } from "./studyPanels";

// ---------------------------------------------------------------- shared ---

export function RulesTable({ rules }: { rules: any[] }) {
  if (!rules?.length) return <p className="text-ink-soft">No rules evaluated yet.</p>;
  return (
    <table className="w-full text-[13px]">
      <thead className="text-left text-[12px] text-ink-soft"><tr><th className="pb-2 font-medium">Check</th><th className="pb-2 font-medium">Actual</th><th className="pb-2 font-medium">Policy</th><th className="pb-2 text-right font-medium">Result</th></tr></thead>
      <tbody>
        {rules.map((r) => (
          <tr key={r.code} className="border-t border-line/70 align-top">
            <td className="py-2 pr-3">{r.description}{r.severity === "SOFT" && <span className="ml-1 text-[11.5px] text-ink-soft">(advisory)</span>}{r.message && <div className="text-[12px] text-ink-soft">{r.message}</div>}</td>
            <td className="py-2 pr-3 font-medium">{r.actual ?? "—"}</td>
            <td className="max-w-[260px] py-2 pr-3 text-ink-soft">{r.limit ?? "—"}{r.policy_ref && <div className="text-[11.5px]">{r.policy_ref}</div>}</td>
            <td className="py-2 text-right"><Badge tone={r.status === "FAIL" && r.severity === "SOFT" ? "caution" : RULE_TONE[r.status]}>{humanize(r.status)}</Badge></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Metrics({ m, currency }: { m: any; currency: string }) {
  if (!m) return null;
  return <KV cols={4} items={[
    ["Amount", money(m.amount, currency)], ["Tenor", `${m.tenor_months} months`], ["Interest rate", `${m.interest_rate}% p.a.`], ["Monthly installment", money(m.installment, currency)],
    ["Net monthly income", money(m.monthly_income, currency)], ["Existing obligations", money(m.existing_obligations, currency)], ["Debt burden ratio", pct(m.dbr)], ["Disposable income", money(m.disposable_income, currency)],
    ["Age / at maturity", m.age != null ? `${m.age} / ${m.age_at_maturity}` : "—"], ["Service", m.employment_months != null ? `${m.employment_months} months` : "—"], ["Collateral value", money(m.collateral_value, currency)], ["Loan-to-value", pct(m.ltv)],
  ]} />;
}

export function TermsEditor({ terms, currency, onChange, disabled }: { terms: any; currency: string; onChange: (t: any) => void; disabled?: boolean }) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <Field label={`Amount (${currency})`}><Input type="number" disabled={disabled} value={terms.amount ?? ""} onChange={(e) => onChange({ ...terms, amount: Number(e.target.value) })} /></Field>
      <Field label="Tenor (months)"><Input type="number" disabled={disabled} value={terms.tenor_months ?? ""} onChange={(e) => onChange({ ...terms, tenor_months: Number(e.target.value) })} /></Field>
      <Field label="Interest rate (% p.a.)"><Input type="number" step="0.01" disabled={disabled} value={terms.interest_rate ?? ""} onChange={(e) => onChange({ ...terms, interest_rate: Number(e.target.value) })} /></Field>
    </div>
  );
}

function AiMark({ children }: { children: React.ReactNode }) {
  return <span className="inline-flex items-center gap-1 text-[12px] font-medium text-[#7a5a14]"><Bot className="h-3.5 w-3.5" />{children}</span>;
}

// --------------------------------------------------------------- overview ---

export function OverviewTab({ app }: { app: any }) {
  const d = app.data || {};
  const c = d.customer || {}, e = d.employment || {}, f = d.financials || {}, l = d.loan || {};
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
      <Panel title="Customer" className="xl:col-span-2">
        <KV cols={4} items={[["Full name", c.full_name], ["National ID", c.national_id], ["CIF", c.cif], ["Date of birth", date(c.date_of_birth)],
          ["Marital status", humanize(c.marital_status)], ["Dependents", c.dependents], ["Mobile", c.mobile], ["E-mail", c.email],
          ["Address", [c.address, c.city].filter(Boolean).join(", ")], ["ID expiry", date(c.id_expiry_date)], ["Nationality", c.nationality], ["Branch", app.branch]]} />
      </Panel>
      <Panel title="Employment and obligations">
        <KV cols={2} items={[["Employment", humanize(e.employment_type)], ["Employer", e.employer_name], ["Job title", e.job_title], ["Employed since", date(e.employment_start_date)],
          ["Net salary", money(e.monthly_net_salary, app.currency)], ["Salary domiciled", e.salary_transfer ? "Yes" : "No"], ["Other income", money(f.other_monthly_income, app.currency)],
          ["Declared installments", money(f.existing_monthly_obligations, app.currency)], ["Card limits", money(f.credit_card_limits, app.currency)]]} />
      </Panel>
      <Panel title="Request">
        <KV cols={2} items={[["Product", `${app.product_name} (v${app.product_snapshot?.version})`], ["Purpose", l.purpose], ["Requested amount", money(l.amount, app.currency)], ["Tenor", `${l.tenor_months} months`],
          ["Requested rate", l.interest_rate ? `${l.interest_rate}%` : "Product rate"], ["Disbursement account", l.disbursement_account]]} />
        {d.notes && <p className="mt-4 border-t border-line pt-3 text-ink-soft">{d.notes}</p>}
      </Panel>
      {(d.collateral?.length > 0 || d.guarantors?.length > 0) && (
        <Panel title="Security" className="xl:col-span-2">
          {d.collateral?.map((x: any, i: number) => <div key={i} className="mb-2">{humanize(x.type)}: {x.description} / {money(x.value, app.currency)} {x.reference && `/ ${x.reference}`}</div>)}
          {d.guarantors?.map((g: any, i: number) => <div key={i} className="mb-2">Guarantor: {g.full_name} ({g.relationship}), ID {g.national_id}, income {money(g.monthly_income, app.currency)}</div>)}
        </Panel>
      )}
      <Panel title="Affordability" className="xl:col-span-2"><Metrics m={app.metrics} currency={app.currency} /></Panel>
      <Panel title="Policy checks" className="xl:col-span-2"><RulesTable rules={app.rule_results} /></Panel>
    </div>
  );
}

// ------------------------------------------------------------- AI overview ---

export function AiOverviewTab({ app, reload }: { app: any; reload: () => void }) {
  const { has } = useAuth();
  const ov = app.ai_overview;
  const running = ["PENDING", "RUNNING"].includes(app.ai_overview_status);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<any>(null);
  const [asking, setAsking] = useState(false);
  const rerun = async () => { await api(`/applications/${app.id}/rerun/credit_overview`, { method: "POST" }); reload(); };
  const ask = async () => {
    setAsking(true);
    try { setAnswer(await api("/knowledge/ask", { body: { query: question, product_code: app.product_code } })); } catch (e: any) { toast(e.message, "breach"); } finally { setAsking(false); }
  };
  if (running) return <Panel><Spinner label="The Credit Overview Agent is reading the application, the bureau and the credit policy" /></Panel>;
  if (!ov) return <Empty title="No AI overview yet">The overview is written automatically when the application is submitted.</Empty>;
  const cites: Record<string, any> = Object.fromEntries((ov.citations || []).map((c: any) => [c.ref, c]));
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
      <div className="space-y-5">
        <section className="ai-authored rounded-lg border border-line px-6 py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <AiMark>Written by the Credit Overview Agent {ov.mode === "llm" ? `(${ov.model})` : "(deterministic engine)"} on {dateTime(ov.generated_at)}</AiMark>
            <div className="flex gap-2">
              <Badge tone={REC_TONE[ov.recommendation]}>{humanize(ov.recommendation)}</Badge>
              <Badge tone={ov.risk_rating === "LOW" ? "pass" : ov.risk_rating === "MEDIUM" ? "caution" : "breach"}>{humanize(ov.risk_rating)} risk</Badge>
            </div>
          </div>
          {ov.error && <div className="mt-3"><Alert tone="caution">The AI provider was unavailable ({ov.error}). This overview was produced by the deterministic engine.</Alert></div>}
          <p className="memo mt-4">{ov.executive_summary}</p>
          <div className="mt-5 grid gap-5 md:grid-cols-3">
            {[["Applicant", ov.applicant_profile], ["Repayment capacity", ov.repayment_capacity], ["Collateral", ov.collateral_assessment]].map(([k, v]) => (
              <div key={k}><h4 className="text-[13px] font-semibold">{k}</h4><p className="mt-1 font-serif text-[14.5px] leading-relaxed text-[#2a3348]">{v}</p></div>
            ))}
          </div>
          <div className="mt-5 grid gap-5 md:grid-cols-2">
            <div>
              <h4 className="text-[13px] font-semibold">Strengths</h4>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 font-serif text-[14.5px]">{ov.strengths?.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul>
            </div>
            <div>
              <h4 className="text-[13px] font-semibold">Risks and mitigants</h4>
              {ov.risks?.length ? <ul className="mt-1.5 space-y-2">{ov.risks.map((r: any, i: number) => (
                <li key={i} className="text-[14px]"><Badge tone={r.severity === "HIGH" ? "breach" : r.severity === "MEDIUM" ? "caution" : "neutral"}>{humanize(r.severity)}</Badge> <span className="font-serif">{r.description}</span><div className="text-[12.5px] text-ink-soft">Mitigant: {r.mitigant}</div></li>
              ))}</ul> : <p className="mt-1.5 text-ink-soft">No material risks identified.</p>}
            </div>
          </div>
        </section>

        <Panel title="Policy findings">
          <table className="w-full text-[13px]">
            <tbody>
              {ov.policy_findings?.map((p: any, i: number) => (
                <tr key={i} className="border-b border-line/70 align-top last:border-0">
                  <td className="py-2 pr-3 font-medium">{p.topic}</td>
                  <td className="py-2 pr-3 text-ink-soft">{p.detail}</td>
                  <td className="py-2 pr-3">{p.citation && cites[p.citation] ? <a href={`#${p.citation}`} className="whitespace-nowrap text-seal hover:underline">{p.citation}</a> : <span className="text-ink-soft">{p.citation || ""}</span>}</td>
                  <td className="py-2 text-right"><Badge tone={p.status === "COMPLIANT" ? "pass" : p.status === "NOT_APPLICABLE" ? "neutral" : p.status === "NEEDS_REVIEW" ? "caution" : "breach"}>{humanize(p.status)}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Rule engine results"><RulesTable rules={ov.rule_results} /></Panel>
      </div>

      <aside className="space-y-5">
        <Panel title="Suggested conditions">
          {ov.suggested_conditions?.length ? <ul className="list-disc space-y-1.5 pl-5">{ov.suggested_conditions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul> : <p className="text-ink-soft">None.</p>}
          {ov.missing_information?.length > 0 && (<><h4 className="mt-4 text-[13px] font-semibold">Missing information</h4><ul className="mt-1 list-disc space-y-1 pl-5 text-caution">{ov.missing_information.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>)}
        </Panel>
        <Panel title="Bureau and exposure">
          <KV cols={2} items={[["Bureau score", ov.bureau?.score ? `${ov.bureau.score} (${ov.bureau.grade})` : ov.bureau?.error || "—"], ["Delinquencies 24m", ov.bureau?.delinquencies_24m],
            ["External installments", money(ov.bureau?.external_monthly_obligations, app.currency)], ["Inquiries 6m", ov.bureau?.inquiries_6m],
            ["Internal outstanding", money(ov.exposure?.total_outstanding, app.currency)], ["Internal installments", money(ov.exposure?.total_monthly_installments, app.currency)],
            ["Customer since", date(ov.exposure?.customer_since)], ["Max days past due", ov.exposure?.max_days_past_due_12m]]} />
          <p className="mt-3 text-[11.5px] text-ink-soft">Sources: {[ov.bureau?.source, ov.exposure?.source].filter(Boolean).join(", ")}</p>
        </Panel>
        <Panel title={`Policy sources (${ov.citations?.length || 0})`}>
          <ul className="space-y-3">
            {ov.citations?.map((c: any) => (
              <li key={c.ref} id={c.ref} className="scroll-mt-24 text-[12.5px]">
                <div className="font-semibold text-seal-dark">{c.ref} <span className="font-normal text-ink-soft">{c.document_title}</span></div>
                {c.heading && <div className="text-ink-soft">{c.heading}</div>}
                <p className="mt-0.5 line-clamp-4 font-serif text-[13px] text-[#2a3348]">{c.content}</p>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Ask the credit policy">
          <TextArea rows={2} value={question} placeholder="e.g. Is a guarantor needed above 30,000?" onChange={(e) => setQuestion(e.target.value)} />
          <Button className="mt-2" variant="secondary" busy={asking} disabled={!question.trim()} onClick={ask}>Ask</Button>
          {answer && <div className="ai-authored mt-3 whitespace-pre-wrap rounded p-3 font-serif text-[13.5px]">{answer.answer}</div>}
        </Panel>
        {has("HEAD_OF_CREDIT", "CREDIT_ANALYST") && ["PENDING_ASSIGNMENT", "UNDER_ANALYSIS"].includes(app.status) && (
          <Button variant="secondary" className="w-full" onClick={rerun}><RefreshCw className="h-4 w-4" />Refresh overview</Button>
        )}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- analysis ---

export function AnalysisTab({ app, onDone, reload }: { app: any; onDone: (a: any) => void; reload: () => void }) {
  const editable = app.status === "UNDER_ANALYSIS" && app.is_assigned_analyst;
  const r = app.analyst_review || {};
  const ov = app.ai_overview || {};
  const [form, setForm] = useState<any>({
    recommendation: r.recommendation || (ov.recommendation === "DECLINE" ? "DECLINE" : ov.recommendation === "APPROVE" ? "APPROVE" : "APPROVE_WITH_CONDITIONS"),
    proposed_terms: r.proposed_terms || { amount: app.requested_amount, tenor_months: app.tenor_months, interest_rate: app.metrics?.interest_rate },
    conditions: r.conditions || ov.suggested_conditions || [], comments: r.comments || "", ai_agreement: r.ai_agreement || "AGREE",
  });
  const [calc, setCalc] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!editable) return;
    const t = setTimeout(() => api("/applications/calculate", { body: { product_id: app.product_snapshot.id, data: app.data, terms: form.proposed_terms } }).then(setCalc).catch(() => {}), 400);
    return () => clearTimeout(t);
  }, [JSON.stringify(form.proposed_terms)]);

  const saveDraft = async () => { await api(`/applications/${app.id}/analysis-draft`, { method: "PUT", body: { review: form } }); toast("Analysis saved"); };
  const submit = async () => {
    setBusy(true); setError(null);
    try { onDone(await api(`/applications/${app.id}/actions/recommend`, { body: { payload: { ...form, conditions: form.conditions.filter((c: string) => c.trim()) } } })); toast("Recommendation submitted"); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  const extras = (rules?: any[]) => (
    <>
      <ExceptionsPanel app={app} rules={rules} reload={reload} />
      <CorrespondencePanel app={app} reload={reload} />
    </>
  );
  if (!editable && (!r.recommendation || r.draft)) {
    return (
      <div className="space-y-5">
        <Empty title="No recommendation yet">{app.status === "UNDER_ANALYSIS" ? `${app.assigned_analyst?.full_name || "The assigned analyst"} is analysing this application.` : "The analyst's recommendation appears here once submitted."}</Empty>
        {extras()}
      </div>
    );
  }
  if (!editable) {
    const ap = app.approval;
    const decideFirst = app.can_decide_exceptions && (app.exceptions || []).some((e: any) => e.status === "PENDING");
    return (
      <div className="space-y-5">
      {decideFirst && <ExceptionsPanel app={app} reload={reload} />}
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title={`Analyst recommendation by ${r.analyst_name}`} actions={<Badge tone={REC_TONE[r.recommendation]}>{humanize(r.recommendation)}</Badge>}>
          <p className="memo">{r.comments}</p>
          <div className="mt-4"><KV items={[["Proposed amount", money(r.proposed_terms?.amount, app.currency)], ["Tenor", `${r.proposed_terms?.tenor_months} months`], ["Rate", `${r.proposed_terms?.interest_rate}%`]]} /></div>
          {r.conditions?.length > 0 && <><h4 className="mt-4 text-[13px] font-semibold">Conditions</h4><ul className="mt-1 list-disc pl-5">{r.conditions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>}
          {r.policy_exceptions?.length > 0 && !app.exceptions?.length && <><h4 className="mt-4 text-[13px] font-semibold text-breach">Policy exceptions requested</h4><ul className="mt-1 list-disc pl-5">{r.policy_exceptions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>}
          <p className="mt-4 text-[12.5px] text-ink-soft">Submitted {dateTime(r.submitted_at)}. Agreement with AI overview: {humanize(r.ai_agreement)}.</p>
        </Panel>
        <Panel title="Decision">
          {!ap ? <p className="text-ink-soft">Awaiting decision by the {ROLE_LABELS[app.approver_role] || humanize(app.approver_role)}.</p> : (
            <>
              <div className="mb-3 flex items-center gap-2"><Badge tone={ap.decision === "APPROVED" ? "pass" : "breach"}>{humanize(ap.decision)}</Badge><span className="text-ink-soft">by {ap.approved_by_name} on {dateTime(ap.approved_at)}</span></div>
              {ap.terms && <KV items={[["Approved amount", money(ap.terms.amount, app.currency)], ["Tenor", `${ap.terms.tenor_months} months`], ["Rate", `${ap.terms.interest_rate}%`]]} />}
              {ap.conditions?.length > 0 && <><h4 className="mt-4 text-[13px] font-semibold">Approval conditions</h4><ul className="mt-1 list-disc pl-5">{ap.conditions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>}
              {ap.exceptions?.length > 0 && <p className="mt-3 text-breach">Approved exceptions: {ap.exceptions.join("; ")}</p>}
              {ap.comments && <p className="mt-3">{ap.comments}</p>}
            </>
          )}
          <div className="mt-5 border-t border-line pt-4"><h4 className="mb-2 text-[13px] font-semibold">Policy checks at proposed terms</h4><RulesTable rules={r.rule_results_at_terms} /></div>
        </Panel>
      </div>
      {decideFirst ? <CorrespondencePanel app={app} reload={reload} /> : extras()}
      </div>
    );
  }

  const m = calc?.metrics;
  const breaches = (calc?.rules || []).filter((x: any) => x.status === "FAIL" && x.severity === "HARD");
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
      <div className="min-w-0 space-y-5">
      <Panel title="Your recommendation">
        {error && <div className="mb-4"><Alert>{error}</Alert></div>}
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Recommendation"><Select value={form.recommendation} onChange={(e) => setForm({ ...form, recommendation: e.target.value })} options={["APPROVE", "APPROVE_WITH_CONDITIONS", "DECLINE"]} /></Field>
            <Field label="Do you agree with the AI overview?" hint="Used to measure AI quality over time"><Select value={form.ai_agreement} onChange={(e) => setForm({ ...form, ai_agreement: e.target.value })} options={["AGREE", "PARTIALLY_AGREE", "DISAGREE"]} /></Field>
          </div>
          <TermsEditor terms={form.proposed_terms} currency={app.currency} onChange={(t) => setForm({ ...form, proposed_terms: t })} />
          <Field label="Conditions" hint="One per line. Pre-filled from the AI suggestions; edit freely."><TextArea rows={5} value={form.conditions.join("\n")} onChange={(e) => setForm({ ...form, conditions: e.target.value.split("\n") })} /></Field>
          <Field label="Analyst comments" hint="Your assessment of repayment capacity, risks and mitigants (at least 20 characters)"><TextArea rows={7} value={form.comments} onChange={(e) => setForm({ ...form, comments: e.target.value })} /></Field>
          <div className="flex gap-2"><Button busy={busy} onClick={submit}>Submit recommendation</Button><Button variant="secondary" onClick={saveDraft}>Save draft</Button></div>
        </div>
      </Panel>
      {extras(calc?.rules)}
      </div>
      <aside className="space-y-5 xl:sticky xl:top-20 xl:self-start">
        <Panel title="At proposed terms">
          {!m ? <Spinner /> : <>
            <div className="text-[12.5px] text-ink-soft">Monthly installment</div>
            <div className="text-[26px] font-semibold">{money(m.installment, app.currency)}</div>
            <div className="mt-2 grid grid-cols-2 gap-2 text-[13px]"><span className="text-ink-soft">DBR</span><span className="text-right font-medium">{pct(m.dbr)}</span><span className="text-ink-soft">LTV</span><span className="text-right font-medium">{pct(m.ltv)}</span><span className="text-ink-soft">Disposable</span><span className="text-right font-medium">{money(m.disposable_income)}</span></div>
            {breaches.length > 0 ? <div className="mt-3"><Alert>{breaches.length} hard limit(s) breached: {breaches.map((b: any) => b.description).join("; ")}.{uncoveredRules(app, calc?.rules, true).length ? " Request an exception for each one below." : " Each one has an exception request."}</Alert></div> : <div className="mt-3"><Badge tone="pass">Within all hard limits</Badge></div>}
          </>}
        </Panel>
      </aside>
    </div>
  );
}

// --------------------------------------------------------------- documents ---

export function DocumentsTab({ app, reload }: { app: any; reload: () => void }) {
  const { user } = useAuth();
  const [docType, setDocType] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const checklistTypes = (app.document_checklist || []).map((d: any) => ({ value: d.code, label: d.name }));
  const upload = async () => {
    if (!file || !docType) return;
    setBusy(true);
    const form = new FormData();
    form.append("doc_type", docType);
    form.append("file", file);
    try { await api(`/applications/${app.id}/documents`, { form }); toast("Document uploaded"); setFile(null); reload(); } catch (e: any) { toast(e.message, "breach"); } finally { setBusy(false); }
  };
  const remove = async (id: number) => { try { await api(`/applications/${app.id}/documents/${id}`, { method: "DELETE" }); reload(); } catch (e: any) { toast(e.message, "breach"); } };
  const final = ["EXECUTED", "REJECTED", "CANCELLED"].includes(app.status);
  return (
    <div className="grid gap-5 xl:grid-cols-[340px_1fr]">
      <div className="space-y-5">
        <Panel title="Required documents">
          {app.document_checklist.length === 0 ? <p className="text-ink-soft">The product lists no required documents.</p> :
            <ul className="space-y-2">{app.document_checklist.map((d: any) => (
              <li key={d.code} className="flex items-start justify-between gap-2"><span>{d.name}<span className="block text-[11.5px] text-ink-soft">{humanize(d.stage)}{d.mandatory ? "" : ", optional"}</span></span>
                {d.provided ? <Badge tone="pass"><Check className="h-3 w-3" />On file</Badge> : <Badge tone={d.mandatory ? "caution" : "neutral"}>Missing</Badge>}</li>
            ))}</ul>}
        </Panel>
        {!final && (
          <Panel title="Upload a document">
            <div className="space-y-3">
              <Field label="Document type">
                <Select value={docType} onChange={(e) => setDocType(e.target.value)} placeholder="Choose type" options={[...checklistTypes, { value: "KYC_SCREENING", label: "KYC / AML screening" }, { value: "PLEDGE_REGISTRATION", label: "Pledge registration" }, { value: "CUSTOMER_LETTER", label: "Customer letter" }, { value: "OTHER", label: "Other" }]} />
              </Field>
              <Field label="File" hint="PDF, image, Word or Excel, up to 25 MB"><input type="file" className="block w-full text-[13px]" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
              <Button busy={busy} disabled={!file || !docType} onClick={upload}><Upload className="h-4 w-4" />Upload</Button>
            </div>
          </Panel>
        )}
      </div>
      <Panel title="Documents on file" flush>
        {app.documents.length === 0 ? <div className="p-5"><Empty title="No documents yet">Upload the customer's documents before submitting.</Empty></div> : (
          <table className="w-full text-[13.5px]">
            <tbody>{app.documents.map((d: any) => (
              <tr key={d.id} className="border-b border-line/70 last:border-0">
                <td className="px-5 py-2.5"><span className="inline-flex items-center gap-2 font-medium"><FileText className="h-4 w-4 text-ink-soft" />{d.filename}</span><div className="text-[12px] text-ink-soft">#{d.id} {humanize(d.doc_type)} / {humanize(d.category)}</div></td>
                <td className="px-3 py-2.5 text-ink-soft">{d.uploaded_by_name}<div className="text-[12px]">{dateTime(d.created_at)}</div></td>
                <td className="px-5 py-2.5 text-right whitespace-nowrap">
                  <Button variant="ghost" onClick={() => openFile(`/applications/${app.id}/documents/${d.id}/download`)}><Download className="h-4 w-4" />Open</Button>
                  {!final && d.uploaded_by_name === user?.full_name && d.category !== "SIGNED_CONTRACT" && <Button variant="ghost" aria-label="Delete document" onClick={() => remove(d.id)}><Trash2 className="h-4 w-4" /></Button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}

// --------------------------------------------------------------- contracts ---

export function ContractsTab({ app, reload }: { app: any; reload: () => void }) {
  const [uploading, setUploading] = useState<number | null>(null);
  const [showOld, setShowOld] = useState(false);
  const canSign = app.is_originator && ["CONTRACT_PREPARATION", "QC_RETURNED"].includes(app.status);
  const active = app.contracts.filter((c: any) => c.status !== "SUPERSEDED");
  const old = app.contracts.filter((c: any) => c.status === "SUPERSEDED");
  const uploadSigned = async (c: any, file: File) => {
    setUploading(c.id);
    const form = new FormData();
    form.append("file", file);
    try { await api(`/applications/${app.id}/contracts/${c.id}/signed`, { form }); toast(`Signed ${c.template_name} uploaded`); reload(); } catch (e: any) { toast(e.message, "breach"); } finally { setUploading(null); }
  };
  const regenerate = async () => { await api(`/applications/${app.id}/rerun/contracts`, { method: "POST" }); reload(); };
  if (["PENDING", "RUNNING"].includes(app.contracts_status)) return <Panel><Spinner label="The Contract Agent is selecting templates, drafting the special conditions and filling the contracts" /></Panel>;
  if (!app.approval || app.approval.decision !== "APPROVED") return <Empty title="Contracts are generated after final approval">The Contract Agent prepares them automatically as soon as the application is approved.</Empty>;
  return (
    <div className="space-y-5">
      {app.contracts_status === "NO_TEMPLATES" && <Alert tone="caution">No contract template matched this product's rules. Ask the Head of Credit to bind templates to the product.</Alert>}
      {app.approval.special_conditions_text && (
        <section className="ai-authored rounded-lg border border-line px-5 py-4">
          <AiMark>Special conditions drafted by the Contract Agent</AiMark>
          <p className="memo mt-2 whitespace-pre-wrap">{app.approval.special_conditions_text}</p>
        </section>
      )}
      <Panel title="Contracts for signature" actions={canSign && <Button variant="secondary" onClick={regenerate}><RefreshCw className="h-4 w-4" />Regenerate</Button>} flush>
        <table className="w-full text-[13.5px]">
          <tbody>{active.map((c: any) => (
            <tr key={c.id} className="border-b border-line/70 align-top last:border-0">
              <td className="px-5 py-3"><div className="font-medium">{c.template_name}</div><div className="text-[12px] text-ink-soft">{c.filename} / template v{c.template_version} / {c.generated_by}</div>
                {c.unfilled_fields?.length > 0 && <div className="mt-1 text-[12px] text-caution">Left blank: {c.unfilled_fields.join(", ")}</div>}</td>
              <td className="px-3 py-3">{c.signed_document_id ? <Badge tone="pass">Signed copy uploaded</Badge> : c.requires_signature ? <Badge tone="caution">Awaiting signature</Badge> : <Badge>No signature needed</Badge>}</td>
              <td className="px-5 py-3 text-right whitespace-nowrap">
                <Button variant="ghost" onClick={() => openFile(`/applications/${app.id}/contracts/${c.id}/download`)}><Download className="h-4 w-4" />Contract</Button>
                {c.signed_document_id && <Button variant="ghost" onClick={() => openFile(`/applications/${app.id}/documents/${c.signed_document_id}/download`)}>Signed copy</Button>}
                {canSign && c.requires_signature && (
                  <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-line px-3 py-2 text-[13px] font-medium hover:border-seal">
                    <Upload className="h-4 w-4" />{uploading === c.id ? "Uploading" : c.signed_document_id ? "Replace signed" : "Upload signed"}
                    <input type="file" accept=".pdf,.jpg,.jpeg,.png" className="sr-only" onChange={(e) => e.target.files?.[0] && uploadSigned(c, e.target.files[0])} />
                  </label>
                )}
              </td>
            </tr>
          ))}</tbody>
        </table>
      </Panel>
      {old.length > 0 && <button className="text-[13px] text-seal hover:underline" onClick={() => setShowOld(!showOld)}>{showOld ? "Hide" : "Show"} {old.length} superseded version(s)</button>}
      {showOld && <ul className="text-[13px] text-ink-soft">{old.map((c: any) => <li key={c.id}>{c.template_name}, {dateTime(c.created_at)} <button className="text-seal hover:underline" onClick={() => openFile(`/applications/${app.id}/contracts/${c.id}/download`)}>open</button></li>)}</ul>}
    </div>
  );
}

// ---------------------------------------------------------------------- QC ---

export function QcTab({ app, setApp, reload }: { app: any; setApp: (a: any) => void; reload: () => void }) {
  const { has } = useAuth();
  const qc = app.qc_review;
  const editable = app.status === "PENDING_QC" && has("CREDIT_QC");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [override, setOverride] = useState<Record<string, boolean>>({});
  if (["PENDING", "RUNNING"].includes(app.qc_status)) return <Panel><Spinner label="The QC Agent is checking conditions, contracts and documents" /></Panel>;
  if (!qc) return <Empty title="Not yet in quality control">The QC Agent pre-checks the file when the originator submits the signed contracts.</Empty>;
  const update = async (item: any, officer_status: string | null) => {
    try {
      const review = await api(`/applications/${app.id}/qc/items`, { method: "PUT", body: { item_id: item.id, officer_status, officer_note: notes[item.id] ?? item.officer_note } });
      setApp({ ...app, qc_review: review });
    } catch (e: any) { toast(e.message, "breach"); }
  };
  const groups = ["CONDITION", "CONTRACT", "DOCUMENT", "POLICY", "CHECKLIST"];
  const open = qc.items.filter((i: any) => i.status !== "PASS" && !["PASS", "WAIVED"].includes(i.officer_status)).length;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <AiMark>Pre-checked by the QC Agent {qc.mode === "llm" ? `(${qc.model})` : "(deterministic engine)"} on {dateTime(qc.generated_at)}</AiMark>
        <Badge tone="pass">{qc.summary.PASS} passed</Badge><Badge tone="breach">{qc.summary.FAIL} failed</Badge><Badge tone="caution">{qc.summary.MANUAL} to verify</Badge>
        {editable && <Badge tone={open ? "caution" : "pass"}>{open ? `${open} open for you` : "All items resolved"}</Badge>}
        {editable && <Button variant="ghost" onClick={async () => { await api(`/applications/${app.id}/rerun/qc`, { method: "POST" }); reload(); }}><RefreshCw className="h-4 w-4" />Re-run pre-check</Button>}
      </div>
      {qc.error && <Alert tone="caution">AI provider unavailable ({qc.error}); conditions were pre-matched heuristically.</Alert>}
      {qc.observations?.length > 0 && <section className="ai-authored rounded-lg border border-line px-5 py-3"><h4 className="text-[13px] font-semibold">Agent observations</h4><ul className="mt-1 list-disc pl-5 font-serif">{qc.observations.map((o: string, i: number) => <li key={i}>{o}</li>)}</ul></section>}
      {qc.decision && <Alert tone={qc.decision === "CLEARED" ? "pass" : "caution"}>{qc.decision === "CLEARED" ? "Cleared" : "Returned"} by {qc.decided_by} on {dateTime(qc.decided_at)}{qc.decision_notes ? `: ${qc.decision_notes}` : ""}</Alert>}
      {groups.map((g) => {
        const items = qc.items.filter((i: any) => i.category === g);
        if (!items.length) return null;
        return (
          <Panel key={g} title={{ CONDITION: "Approval conditions", CONTRACT: "Contracts", DOCUMENT: "Documents", POLICY: "Policy exceptions", CHECKLIST: "Product QC checklist" }[g]} flush>
            <ul>{items.map((i: any) => (
              <li key={i.id} className="grid gap-3 border-b border-line/70 px-5 py-3 last:border-0 lg:grid-cols-[1fr_280px]">
                <div>
                  <div className="flex flex-wrap items-center gap-2"><Badge tone={RULE_TONE[i.status]}>{i.status === "MANUAL" ? "Verify" : humanize(i.status)}</Badge><span className="font-medium">{i.description}</span></div>
                  {i.note && <p className={`mt-1 text-[13px] ${i.source === "AI" ? "font-serif text-[#5c4410]" : "text-ink-soft"}`}>{i.source === "AI" && <Bot className="mr-1 inline h-3.5 w-3.5" />}{i.note}</p>}
                  {i.evidence?.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{i.evidence.map((d: number) => <button key={d} className="text-[12px] text-seal hover:underline" onClick={() => openFile(`/applications/${app.id}/documents/${d}/download`)}>Document #{d}</button>)}</div>}
                  {i.officer_status && <div className="mt-1 text-[12.5px]"><Badge tone={i.officer_status === "PASS" ? "pass" : i.officer_status === "WAIVED" ? "neutral" : "breach"}>Officer: {humanize(i.officer_status)}</Badge> <span className="text-ink-soft">{i.officer_note} ({i.resolved_by})</span></div>}
                </div>
                {editable && i.status === "PASS" && !i.officer_status && !override[i.id] && (
                  <div className="text-right"><button className="text-[12.5px] text-ink-soft hover:text-seal hover:underline" onClick={() => setOverride({ ...override, [i.id]: true })}>Override agent result</button></div>
                )}
                {editable && (i.status !== "PASS" || i.officer_status || override[i.id]) && (
                  <div className="space-y-2">
                    <Input placeholder="Note (required to waive)" value={notes[i.id] ?? i.officer_note ?? ""} onChange={(e) => setNotes({ ...notes, [i.id]: e.target.value })} />
                    <div className="flex gap-1.5">
                      <Button variant="secondary" className="flex-1 !px-2" onClick={() => update(i, "PASS")}>Verified</Button>
                      <Button variant="secondary" className="flex-1 !px-2" onClick={() => update(i, "WAIVED")}>Waive</Button>
                      <Button variant="secondary" className="flex-1 !px-2" onClick={() => update(i, "FAIL")}>Fail</Button>
                    </div>
                  </div>
                )}
              </li>
            ))}</ul>
          </Panel>
        );
      })}
    </div>
  );
}

// --------------------------------------------------------------- execution ---

export function ExecutionTab({ app }: { app: any }) {
  const ex = app.execution;
  const [schedule, setSchedule] = useState<any>(null);
  useEffect(() => { api(`/applications/${app.id}/schedule`).then(setSchedule).catch(() => {}); }, [app.id]);
  return (
    <div className="space-y-5">
      <Panel title="Disbursement">
        {!ex ? <p className="text-ink-soft">{app.status === "PENDING_EXECUTION" ? "Ready for Operations. Use Execute & disburse above to book and disburse the loan." : "Execution happens after Credit QC clears the file."}</p> :
          <KV cols={4} items={[["Loan account", ex.loan_account_number], ["Disbursed", money(ex.disbursed_amount, app.currency)], ["Date", date(ex.disbursement_date)], ["By", ex.executed_by], ["Credited account", ex.disbursement_account], ["Notes", ex.notes]]} />}
      </Panel>
      <Panel title="Repayment schedule" flush>
        {!schedule ? <div className="px-5"><Spinner /></div> : (
          <div className="max-h-[420px] overflow-y-auto">
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 bg-white text-left text-[12px] text-ink-soft"><tr>{["No.", "Due date", "Installment", "Principal", "Interest", "Balance"].map((h) => <th key={h} className="border-b border-line px-5 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>{schedule.rows.map((r: any) => (
                <tr key={r.n} className="border-b border-line/50"><td className="px-5 py-1.5">{r.n}</td><td className="px-5 py-1.5">{date(r.due_date)}</td><td className="px-5 py-1.5">{money(r.installment)}</td><td className="px-5 py-1.5">{money(r.principal)}</td><td className="px-5 py-1.5">{money(r.interest)}</td><td className="px-5 py-1.5">{money(r.balance)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

// ----------------------------------------------------------------- history ---

export function HistoryTab({ app }: { app: any }) {
  const [runs, setRuns] = useState<any[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { api(`/applications/${app.id}/agent-runs`).then(setRuns).catch(() => setRuns([])); }, [app.id]);
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="Workflow history">
        <ol className="space-y-4">
          {[...app.events].reverse().map((e: any) => (
            <li key={e.id} className="relative border-l-2 border-line pl-4">
              <div className="font-medium">{humanize(e.action)} <span className="font-normal text-ink-soft">by {e.actor_name}{e.actor_role ? ` (${humanize(e.actor_role)})` : ""}</span></div>
              <div className="text-[12px] text-ink-soft">{dateTime(e.created_at)}{e.to_status && e.from_status !== e.to_status ? `, moved to ${humanize(e.to_status)}` : ""}</div>
              {e.notes && <p className="mt-1">{e.notes}</p>}
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="AI agent runs">
        {!runs ? <Spinner /> : runs.length === 0 ? <p className="text-ink-soft">No agent activity yet.</p> : (
          <ul className="space-y-2">{runs.map((r) => (
            <li key={r.id} className="rounded-md border border-line">
              <button className="flex w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-left" onClick={() => setOpen(open === r.id ? null : r.id)}>
                <span className="font-medium">{humanize(r.agent)} agent</span>
                <span className="flex items-center gap-2 text-[12px] text-ink-soft"><Badge tone={r.status === "COMPLETED" ? "pass" : r.status === "FAILED" ? "breach" : "caution"}>{humanize(r.status)}</Badge>{r.mode} {r.model && `/ ${r.model}`} / {r.input_tokens + r.output_tokens} tokens / {dateTime(r.started_at)}</span>
              </button>
              {open === r.id && (
                <div className="max-h-96 overflow-y-auto border-t border-line bg-paper/50 px-3 py-2 text-[12px]">
                  {r.error && <p className="mb-2 text-breach">{r.error}</p>}
                  {(r.trace || []).map((t: any, i: number) => (
                    <div key={i} className="mb-2"><span className="font-semibold">{t.type === "tool_call" ? `Tool: ${t.tool}` : humanize(t.type)}</span>{t.ms != null && <span className="text-ink-soft"> {t.ms} ms</span>}
                      <pre className="mt-0.5 whitespace-pre-wrap break-words text-[11.5px] text-ink-soft">{typeof t.output === "string" ? t.output : JSON.stringify(t.input || t.text || t.generated || t.output, null, 1)}</pre></div>
                  ))}
                </div>
              )}
            </li>
          ))}</ul>
        )}
      </Panel>
    </div>
  );
}

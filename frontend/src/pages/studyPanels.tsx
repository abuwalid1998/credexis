import { useState } from "react";
import { ChevronDown, ChevronRight, ClipboardPaste, FileText, Mail, Paperclip, ShieldAlert, Trash2, Upload } from "lucide-react";
import { api, openFile } from "../api";
import { dateTime, humanize } from "../format";
import { Alert, Badge, Button, Empty, Field, Input, Modal, Panel, Select, TextArea, Toggle, toast } from "../ui";

const EXC_TONE: Record<string, "caution" | "pass" | "breach" | "neutral"> = { PENDING: "caution", APPROVED: "pass", REJECTED: "breach", WITHDRAWN: "neutral" };
const EXC_LABEL: Record<string, string> = { PENDING: "Awaiting decision", APPROVED: "Approved", REJECTED: "Rejected", WITHDRAWN: "Withdrawn" };

/** Failing rules at the current terms that have no pending or approved exception yet. */
export function uncoveredRules(app: any, rules: any[] | undefined, hardOnly = false) {
  const open = new Set((app.exceptions || []).filter((e: any) => ["PENDING", "APPROVED"].includes(e.status)).map((e: any) => e.rule_code));
  return (rules || []).filter((r: any) => r.status === "FAIL" && (!hardOnly || r.severity === "HARD") && !open.has(r.code));
}

function fmt(v: any) {
  if (v === null || v === undefined || v === "") return "";
  return typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(v);
}

// ------------------------------------------------------------- exceptions ---

function RequestDialog({ app, seed, onClose, onDone }: { app: any; seed: any; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState<any>({ category: "POLICY", supporting_email_ids: [], ...seed });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const emails = (app.emails || []) as any[];
  const save = async () => {
    setBusy(true); setError(null);
    try { await api(`/applications/${app.id}/exceptions`, { body: form }); toast(`Exception sent to the ${app.exception_authority.label}`); onDone(); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const toggleEmail = (id: number) => setForm({ ...form, supporting_email_ids: form.supporting_email_ids.includes(id) ? form.supporting_email_ids.filter((x: number) => x !== id) : [...form.supporting_email_ids, id] });
  return (
    <Modal open wide title="Request a policy exception" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} onClick={save}>Send to {app.exception_authority.label}</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <p className="text-ink-soft">The {app.exception_authority.label} approves or rejects each exception. The facility cannot be approved while a hard-limit breach has no approved exception.</p>
        <div className="grid gap-4 sm:grid-cols-[1fr_200px]">
          <Field label="Exception"><Input value={form.title || ""} onChange={(e) => setForm({ ...form, title: e.target.value })} disabled={!!seed.rule_code} /></Field>
          <Field label="Category"><Select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} options={["POLICY", "PRICING", "DOCUMENTATION", "OTHER"]} disabled={!!seed.rule_code} /></Field>
        </div>
        {seed.rule_code && (
          <div className="grid gap-4 rounded-md border border-line bg-paper/60 p-3 sm:grid-cols-3">
            <div><div className="text-[12px] text-ink-soft">Rule</div><div className="font-medium">{seed.rule_code}{seed.severity === "SOFT" && " (advisory)"}</div></div>
            <div><div className="text-[12px] text-ink-soft">Policy</div><div className="font-medium">{seed.policy_requirement || "—"}</div></div>
            <div><div className="text-[12px] text-ink-soft">At proposed terms</div><div className="font-medium text-breach">{seed.actual_value || "—"}</div></div>
          </div>
        )}
        <Field label="Justification" hint="Why the bank should accept this deviation for this customer (at least 20 characters)">
          <TextArea rows={4} value={form.justification || ""} onChange={(e) => setForm({ ...form, justification: e.target.value })} autoFocus />
        </Field>
        <Field label="Mitigants (optional)" hint="Collateral, salary assignment, guarantor, shorter tenor and so on">
          <TextArea rows={2} value={form.mitigants || ""} onChange={(e) => setForm({ ...form, mitigants: e.target.value })} />
        </Field>
        {emails.length > 0 && (
          <fieldset>
            <legend className="mb-1.5 text-[12.5px] font-medium text-ink-soft">Supporting e-mails</legend>
            <div className="space-y-1.5">{emails.map((m) => (
              <label key={m.id} className="flex items-start gap-2.5 text-[13.5px]">
                <input type="checkbox" className="mt-1" checked={form.supporting_email_ids.includes(m.id)} onChange={() => toggleEmail(m.id)} />
                <span><span className="font-medium">{m.subject}</span> <span className="text-ink-soft">from {m.sender || "unknown sender"}</span></span>
              </label>
            ))}</div>
          </fieldset>
        )}
      </div>
    </Modal>
  );
}

function DecisionDialog({ app, exc, decision, onClose, onDone }: { app: any; exc: any; decision: "APPROVED" | "REJECTED"; onClose: () => void; onDone: () => void }) {
  const [notes, setNotes] = useState("");
  const [conditions, setConditions] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setError(null);
    try {
      await api(`/applications/${app.id}/exceptions/${exc.id}/decision`, { body: { decision, notes, conditions: conditions.split("\n") } });
      toast(decision === "APPROVED" ? "Exception approved" : "Exception rejected");
      onDone();
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const approve = decision === "APPROVED";
  return (
    <Modal open title={approve ? "Approve exception" : "Reject exception"} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant={approve ? "success" : "danger"} busy={busy} onClick={run}>{approve ? "Approve exception" : "Reject exception"}</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <p className="font-medium">{exc.title}</p>
        <Field label={approve ? "Notes (optional)" : "Reason for rejection"}><TextArea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} autoFocus /></Field>
        {approve && <Field label="Conditions of the exception (optional)" hint="One per line. They are added to the approval conditions, the contracts and the QC checklist."><TextArea rows={3} value={conditions} onChange={(e) => setConditions(e.target.value)} /></Field>}
      </div>
    </Modal>
  );
}

export function ExceptionsPanel({ app, rules, reload }: { app: any; rules?: any[]; reload: () => void }) {
  const [seed, setSeed] = useState<any>(null);
  const [deciding, setDeciding] = useState<{ exc: any; decision: "APPROVED" | "REJECTED" } | null>(null);
  const list = (app.exceptions || []) as any[];
  const emails = new Map((app.emails || []).map((m: any) => [m.id, m]));
  const editable = app.can_edit_study;
  const needed = editable ? uncoveredRules(app, rules) : [];
  if (!list.length && !needed.length && !editable) return null;
  const withdraw = async (id: number) => {
    try { await api(`/applications/${app.id}/exceptions/${id}/withdraw`, { method: "POST" }); toast("Exception withdrawn"); reload(); } catch (e: any) { toast(e.message, "breach"); }
  };
  const pending = list.filter((e) => e.status === "PENDING").length;
  return (
    <Panel title={<span className="inline-flex items-center gap-2"><ShieldAlert className="h-4 w-4 text-ink-soft" />Policy exceptions</span>}
      actions={<>
        {pending > 0 && <Badge tone="caution">{pending} awaiting the {app.exception_authority.label}</Badge>}
        {editable && <Button variant="secondary" onClick={() => setSeed({ category: "OTHER", title: "" })}>Request other exception</Button>}
      </>} flush>
      {needed.length > 0 && (
        <div className="border-b border-line bg-breach-tint/50 px-5 py-3.5">
          <p className="mb-2 text-[13px] font-medium text-breach">At your proposed terms these checks fail and have no exception yet</p>
          <ul className="space-y-2">{needed.map((r: any) => (
            <li key={r.code} className="flex flex-wrap items-center justify-between gap-3">
              <span>{r.description}{r.severity === "SOFT" ? <span className="text-ink-soft"> (advisory)</span> : ""}: <span className="font-medium">{fmt(r.actual) || "—"}</span> <span className="text-ink-soft">against {fmt(r.limit)}</span></span>
              <Button variant={r.severity === "HARD" ? "primary" : "secondary"} onClick={() => setSeed({ rule_code: r.code, title: r.description, severity: r.severity, category: r.code.startsWith("PRICING") ? "PRICING" : "POLICY", policy_requirement: fmt(r.limit), actual_value: fmt(r.actual) })}>Request exception</Button>
            </li>
          ))}</ul>
        </div>
      )}
      {list.length === 0 ? (
        <p className="px-5 py-4 text-ink-soft">{editable ? "No exceptions requested. Hard-limit breaches must have an approved exception before the facility can be approved." : "No exceptions were requested for this application."}</p>
      ) : (
        <ul>{list.map((e) => (
          <li key={e.id} className="border-b border-line/70 px-5 py-4 last:border-0">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{e.title}</span><Badge tone={EXC_TONE[e.status]}>{EXC_LABEL[e.status]}</Badge>{e.severity === "HARD" && <Badge tone="neutral">Hard limit</Badge>}</div>
                <div className="mt-0.5 text-[12.5px] text-ink-soft">{humanize(e.category)}{e.policy_requirement ? ` / limit ${e.policy_requirement}` : ""}{e.actual_value ? ` / actual ${e.actual_value}` : ""} / requested by {e.requested_by_name} {dateTime(e.requested_at)}</div>
              </div>
              <div className="flex gap-2">
                {app.can_decide_exceptions && e.status === "PENDING" && <>
                  <Button variant="success" onClick={() => setDeciding({ exc: e, decision: "APPROVED" })}>Approve</Button>
                  <Button variant="danger" onClick={() => setDeciding({ exc: e, decision: "REJECTED" })}>Reject</Button>
                </>}
                {editable && e.status === "PENDING" && <Button variant="ghost" onClick={() => withdraw(e.id)}>Withdraw</Button>}
              </div>
            </div>
            <p className="mt-2 max-w-[80ch]">{e.justification}</p>
            {e.mitigants && <p className="mt-1 max-w-[80ch] text-ink-soft">Mitigants: {e.mitigants}</p>}
            {e.supporting_email_ids?.length > 0 && (
              <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12.5px] text-ink-soft"><Mail className="h-3.5 w-3.5" />Supported by {e.supporting_email_ids.map((id: number) => (emails.get(id) as any)?.subject || `e-mail ${id}`).join("; ")}</p>
            )}
            {e.decided_at && (
              <div className={`mt-2.5 rounded-md border px-3 py-2 text-[13px] ${e.status === "APPROVED" ? "border-pass/20 bg-pass-tint" : "border-line bg-paper"}`}>
                <span className="font-medium">{e.status === "WITHDRAWN" ? "Withdrawn" : `${EXC_LABEL[e.status]} by ${e.decided_by_name}`}</span> {dateTime(e.decided_at)}{e.decision_notes ? `: ${e.decision_notes}` : ""}
                {e.decision_conditions?.length > 0 && <ul className="mt-1 list-disc pl-5">{e.decision_conditions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul>}
              </div>
            )}
            {!e.decided_at && e.status === "WITHDRAWN" && <p className="mt-1.5 text-[12.5px] text-ink-soft">Withdrawn{e.decision_notes ? `: ${e.decision_notes}` : ""}</p>}
          </li>
        ))}</ul>
      )}
      {seed && <RequestDialog app={app} seed={seed} onClose={() => setSeed(null)} onDone={() => { setSeed(null); reload(); }} />}
      {deciding && <DecisionDialog app={app} exc={deciding.exc} decision={deciding.decision} onClose={() => setDeciding(null)} onDone={() => { setDeciding(null); reload(); }} />}
    </Panel>
  );
}

// ---------------------------------------------------------- correspondence ---

function PasteDialog({ app, onClose, onDone }: { app: any; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState<any>({ subject: "", sender: "", recipients: "", sent_at: "", body_text: "", analyst_note: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    try { await api(`/applications/${app.id}/emails`, { body: { ...form, sent_at: form.sent_at ? new Date(form.sent_at).toISOString() : null } }); toast("E-mail added to the study"); onDone(); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const f = (k: string, label: string, type = "text") => <Field label={label}><Input type={type} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></Field>;
  return (
    <Modal open wide title="Paste an e-mail" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} onClick={save}>Add to study</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">{f("subject", "Subject")}{f("sent_at", "Sent", "datetime-local")}{f("sender", "From")}{f("recipients", "To")}</div>
        <Field label="Message"><TextArea rows={9} value={form.body_text} onChange={(e) => setForm({ ...form, body_text: e.target.value })} /></Field>
        <Field label="Why it matters (optional)" hint="Shown to the approver above the message"><Input value={form.analyst_note} onChange={(e) => setForm({ ...form, analyst_note: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function EmailCard({ app, m, reload }: { app: any; m: any; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState(m.analyst_note || "");
  const editable = app.can_edit_study;
  const update = async (body: any) => { try { await api(`/applications/${app.id}/emails/${m.id}`, { method: "PUT", body }); reload(); } catch (e: any) { toast(e.message, "breach"); } };
  const remove = async () => { try { await api(`/applications/${app.id}/emails/${m.id}`, { method: "DELETE" }); toast("E-mail removed"); reload(); } catch (e: any) { toast(e.message, "breach"); } };
  return (
    <li className={`border-b border-line/70 px-5 py-3.5 last:border-0 ${m.include_in_study ? "" : "opacity-60"}`}>
      <div className="flex items-start justify-between gap-3">
        <button className="flex min-w-0 flex-1 items-start gap-2 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-ink-soft" /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-ink-soft" />}
          <span className="min-w-0">
            <span className="block font-semibold">{m.subject}</span>
            <span className="block truncate text-[12.5px] text-ink-soft">{m.sender || "Unknown sender"}{m.sent_at ? `, ${dateTime(m.sent_at)}` : ""}{m.attachments?.length ? ` / ${m.attachments.length} attachment${m.attachments.length > 1 ? "s" : ""}` : ""}</span>
          </span>
        </button>
        <div className="flex shrink-0 items-center gap-2">
          {!m.include_in_study && <Badge>Not in study</Badge>}
          <Badge tone="neutral">{m.source === "PASTED" ? "Pasted" : `.${m.source.toLowerCase()}`}</Badge>
          {editable && <button aria-label="Remove e-mail" className="rounded p-1 text-ink-soft hover:text-breach" onClick={remove}><Trash2 className="h-4 w-4" /></button>}
        </div>
      </div>
      {m.analyst_note && !open && <p className="mt-1.5 pl-6 text-[13px]"><span className="text-ink-soft">Analyst note:</span> {m.analyst_note}</p>}
      {open && (
        <div className="mt-3 pl-6">
          <dl className="grid gap-x-4 gap-y-1 text-[12.5px] sm:grid-cols-[60px_1fr]">
            <dt className="text-ink-soft">From</dt><dd>{m.sender || "—"}</dd>
            <dt className="text-ink-soft">To</dt><dd>{m.recipients || "—"}</dd>
            {m.cc && <><dt className="text-ink-soft">Cc</dt><dd>{m.cc}</dd></>}
            <dt className="text-ink-soft">Sent</dt><dd>{dateTime(m.sent_at)}</dd>
          </dl>
          <pre className="mt-3 max-h-96 overflow-y-auto whitespace-pre-wrap rounded-md border border-line bg-paper/60 p-3.5 font-sans text-[13.5px] leading-relaxed">{m.body_text}</pre>
          {m.attachments?.length > 0 && (
            <ul className="mt-2.5 flex flex-wrap gap-2">{m.attachments.map((a: any, i: number) => (
              <li key={i}>{a.document_id
                ? <button className="inline-flex items-center gap-1.5 rounded border border-line px-2 py-1 text-[12.5px] hover:border-seal" onClick={() => openFile(`/applications/${app.id}/documents/${a.document_id}/download`)}><Paperclip className="h-3.5 w-3.5" />{a.filename}</button>
                : <span className="inline-flex items-center gap-1.5 rounded border border-dashed border-line px-2 py-1 text-[12.5px] text-ink-soft" title={a.skipped}><Paperclip className="h-3.5 w-3.5" />{a.filename} (not stored)</span>}</li>
            ))}</ul>
          )}
          {m.document_id && <button className="mt-2.5 inline-flex items-center gap-1.5 text-[12.5px] text-seal hover:underline" onClick={() => openFile(`/applications/${app.id}/documents/${m.document_id}/download`, `${m.subject}.${m.source.toLowerCase()}`)}><FileText className="h-3.5 w-3.5" />Download original</button>}
          {editable && (
            <div className="mt-3 flex flex-wrap items-end gap-3 border-t border-line pt-3">
              <Field label="Why it matters" className="min-w-64 flex-1"><Input value={note} onChange={(e) => setNote(e.target.value)} onBlur={() => note !== (m.analyst_note || "") && update({ analyst_note: note })} /></Field>
              <Toggle checked={m.include_in_study} onChange={(v) => update({ include_in_study: v })} label="Include in the credit study" />
            </div>
          )}
          {!editable && m.analyst_note && <p className="mt-2.5 text-[13px]"><span className="text-ink-soft">Analyst note:</span> {m.analyst_note}</p>}
        </div>
      )}
    </li>
  );
}

export function CorrespondencePanel({ app, reload }: { app: any; reload: () => void }) {
  const [pasting, setPasting] = useState(false);
  const [busy, setBusy] = useState(false);
  const editable = app.can_edit_study;
  const emails = ((app.emails || []) as any[]).filter((m) => editable || m.include_in_study);
  const upload = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    try { await api(`/applications/${app.id}/emails/upload`, { form }); toast("E-mail added to the study"); reload(); }
    catch (e: any) { toast(e.message, "breach"); } finally { setBusy(false); }
  };
  if (!editable && !emails.length) return null;
  return (
    <Panel title={<span className="inline-flex items-center gap-2"><Mail className="h-4 w-4 text-ink-soft" />Correspondence</span>}
      actions={editable && <>
        <label className={`inline-flex cursor-pointer items-center gap-2 rounded-md border border-line bg-white px-3.5 py-2 text-[13.5px] font-medium hover:border-ink-soft/50 ${busy ? "pointer-events-none opacity-50" : ""}`}>
          <Upload className="h-4 w-4" />Add .eml or .msg
          <input type="file" accept=".eml,.msg" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
        </label>
        <Button variant="secondary" onClick={() => setPasting(true)}><ClipboardPaste className="h-4 w-4" />Paste</Button>
      </>} flush>
      {emails.length === 0 ? (
        <div className="p-5"><Empty title="No e-mails in the study">Save the message from Outlook or your mail client as .msg or .eml and add it here, or paste it. Attachments are filed with the application documents.</Empty></div>
      ) : <ul>{emails.map((m) => <EmailCard key={m.id} app={app} m={m} reload={reload} />)}</ul>}
      {pasting && <PasteDialog app={app} onClose={() => setPasting(false)} onDone={() => { setPasting(false); reload(); }} />}
    </Panel>
  );
}

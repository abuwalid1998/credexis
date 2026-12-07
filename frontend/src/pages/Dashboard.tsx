import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ORIGINATOR_ROLES, ago, money } from "../format";
import { Badge, Button, Empty, PageHeader, Panel, STATUS_TONE, Spinner, useAsync } from "../ui";
import { AppTable } from "./Applications";

const PIPELINE = ["SUBMITTED", "PENDING_ASSIGNMENT", "UNDER_ANALYSIS", "PENDING_APPROVAL", "CONTRACT_PREPARATION", "PENDING_QC", "PENDING_EXECUTION"];
const SHORT: Record<string, string> = {
  SUBMITTED: "AI review", PENDING_ASSIGNMENT: "Assignment", UNDER_ANALYSIS: "Analysis", PENDING_APPROVAL: "Approval",
  CONTRACT_PREPARATION: "Contracts", PENDING_QC: "Quality control", PENDING_EXECUTION: "Execution",
};

export default function Dashboard() {
  const { user, has } = useAuth();
  const { data, loading } = useAsync(() => api("/dashboard"), []);
  if (loading || !data) return <Spinner />;
  const k = data.kpis;
  const max = Math.max(1, ...PIPELINE.map((s) => data.by_status[s] || 0));
  const hour = new Date().getHours();
  return (
    <>
      <PageHeader
        title={`Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}, ${user!.full_name.split(" ")[0]}`}
        subtitle={data.queue_count ? `${data.queue_count} application${data.queue_count > 1 ? "s" : ""} waiting for you.` : "Nothing is waiting for you right now."}
        actions={has(...ORIGINATOR_ROLES) && <Link to="/applications/new"><Button><Plus className="h-4 w-4" />New application</Button></Link>}
      />

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <Panel title="Your queue" actions={<Link to="/applications" className="text-[13px] text-seal hover:underline">Open all</Link>} flush>
          {data.queue.length ? <AppTable rows={data.queue} compact /> : <div className="p-5"><Empty title="Your queue is clear">New work appears here as soon as it reaches your stage.</Empty></div>}
        </Panel>

        <Panel title="Pipeline by stage">
          <ol className="space-y-2.5">
            {PIPELINE.map((s) => (
              <li key={s} className="grid grid-cols-[120px_1fr_32px] items-center gap-3">
                <span className="text-[13px] text-ink-soft">{SHORT[s]}</span>
                <span className="h-2.5 rounded-sm bg-paper">
                  <span className="block h-2.5 rounded-sm bg-ink-2" style={{ width: `${((data.by_status[s] || 0) / max) * 100}%` }} />
                </span>
                <span className="text-right font-semibold">{data.by_status[s] || 0}</span>
              </li>
            ))}
          </ol>
          <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4 text-[12.5px]">
            {["RETURNED_FOR_INFO", "QC_RETURNED", "EXECUTED", "REJECTED"].map((s) => (
              <Badge key={s} tone={STATUS_TONE[s]}>{data.status_labels[s].split(" ")[0]} {s === "QC_RETURNED" ? "by QC" : ""}: {data.by_status[s] || 0}</Badge>
            ))}
          </div>
        </Panel>
      </div>

      <dl className="mt-5 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 xl:grid-cols-5">
        {[
          ["In pipeline", `${k.pipeline_count}`, money(k.pipeline_amount, undefined, 0) + " requested"],
          ["Disbursed", `${k.executed_count}`, money(k.executed_amount, undefined, 0) + " total"],
          ["Approval rate", k.approval_rate == null ? "—" : `${k.approval_rate}%`, "of decided applications"],
          ["Submission to disbursement", k.avg_tat_hours == null ? "—" : `${k.avg_tat_hours} h`, "average turnaround"],
          ["Analysts agreeing with AI", k.ai_agreement_rate == null ? "—" : `${k.ai_agreement_rate}%`, `${data.overdue_count} files past SLA`],
        ].map(([label, value, sub]) => (
          <div key={label} className="bg-white px-5 py-4">
            <dt className="text-[12.5px] text-ink-soft">{label}</dt>
            <dd className="mt-1 text-[24px] font-semibold tracking-tight">{value}</dd>
            <dd className="text-[12px] text-ink-soft">{sub}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-[12px] text-ink-soft">Figures cover applications visible to your role. Updated {ago(new Date().toISOString())}.</p>
    </>
  );
}

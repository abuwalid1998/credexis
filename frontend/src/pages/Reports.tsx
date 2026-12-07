import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Download, RefreshCw, Table2 } from "lucide-react";
import { api, openFile } from "../api";
import { useAuth } from "../auth";
import { ago, date, dateTime, humanize, money } from "../format";
import { Alert, Badge, Button, Empty, Input, PageHeader, Panel, REC_TONE, STATUS_TONE, Select, Spinner, Tabs, toast } from "../ui";

// Chart colours, validated for colour-vision deficiency (dataviz validator, light surface)
const SERIES = { approved: "#257de0", declined: "#f47230" };
const ARREARS_RAMP = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]; // ordinal: later buckets darker
const GRID = "#e6e9ef";

type Filters = { preset: string; date_from: string; date_to: string; product_code: string; branch: string };

const iso = (d: Date) => d.toISOString().slice(0, 10);
function presetRange(preset: string): [string, string] {
  const now = new Date();
  const back = (days: number) => iso(new Date(now.getTime() - days * 86400000));
  switch (preset) {
    case "30d": return [back(29), iso(now)];
    case "90d": return [back(89), iso(now)];
    case "mtd": return [iso(new Date(now.getFullYear(), now.getMonth(), 1)), iso(now)];
    case "ytd": return [`${now.getFullYear()}-01-01`, iso(now)];
    case "12m": return [iso(new Date(now.getFullYear() - 1, now.getMonth(), now.getDate() + 1)), iso(now)];
    default: return ["", ""];
  }
}
const PRESETS = [{ value: "30d", label: "Last 30 days" }, { value: "90d", label: "Last 90 days" }, { value: "mtd", label: "This month" },
  { value: "ytd", label: "Year to date" }, { value: "12m", label: "Last 12 months" }, { value: "all", label: "All time" }, { value: "custom", label: "Custom range" }];

function query(f: Filters, extra: Record<string, string> = {}) {
  const p = new URLSearchParams();
  if (f.date_from) p.set("date_from", f.date_from);
  if (f.date_to) p.set("date_to", f.date_to);
  if (f.product_code) p.set("product_code", f.product_code);
  if (f.branch) p.set("branch", f.branch);
  Object.entries(extra).forEach(([k, v]) => v && p.set(k, v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

const compact = (n: number) => (Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : Math.abs(n) >= 1e4 ? `${Math.round(n / 1e3)}K` : n.toLocaleString("en-US"));
const hours = (h?: number | null) => (h == null ? "—" : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 48 ? `${h.toFixed(1)} h` : `${(h / 24).toFixed(1)} days`);

// --------------------------------------------------------------- charts ---

function Tooltip({ at, children }: { at: { x: number; y: number } | null; children: ReactNode }) {
  if (!at) return null;
  return (
    <div className="pointer-events-none absolute z-10 min-w-40 -translate-x-1/2 -translate-y-full rounded-md border border-line bg-white px-3 py-2 text-[12.5px] shadow-lg" style={{ left: at.x, top: at.y - 8 }}>
      {children}
    </div>
  );
}

function TipRow({ color, label, value }: { color?: string; label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="flex items-center gap-1.5 text-ink-soft">{color && <span className="inline-block h-0.5 w-3 rounded" style={{ background: color }} />}{label}</span>
      <span className="font-semibold text-ink [font-variant-numeric:tabular-nums]">{value}</span>
    </div>
  );
}

/** Upper bound for a count axis with four whole-number steps. */
function niceMax(v: number) {
  const raw = Math.max(1, v / 4);
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 3, 5, 10].map((s) => s * pow).find((s) => s >= raw)!;
  return Math.ceil(step) * 4;
}

/** Rounded data-end (4px) on top, square at the baseline. */
function colPath(x: number, y: number, w: number, h: number) {
  const r = Math.min(4, w / 2, h);
  if (h <= 0) return "";
  return `M${x},${y + h} L${x},${y + r} Q${x},${y} ${x + r},${y} L${x + w - r},${y} Q${x + w},${y} ${x + w},${y + r} L${x + w},${y + h} Z`;
}

function monthLabel(m: string) {
  const [y, mo] = m.split("-").map(Number);
  return new Date(y, mo - 1, 1).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });
}

function DecisionsChart({ months, currency }: { months: any[]; currency: string }) {
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const [table, setTable] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const W = 640, H = 220, L = 36, B = 26, T = 12;
  const max = niceMax(Math.max(1, ...months.map((m) => Math.max(m.approved, m.declined))));
  const band = (W - L) / Math.max(months.length, 1);
  const bw = Math.min(24, (band - 14) / 2);
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const ticks = [0, max / 4, max / 2, (3 * max) / 4, max];
  const show = (i: number, e: React.PointerEvent | React.FocusEvent) => {
    const box = wrap.current!.getBoundingClientRect();
    const target = (e.currentTarget as SVGGElement).getBoundingClientRect();
    setHover({ i, x: target.left - box.left + target.width / 2, y: target.top - box.top });
  };
  const legend = (
    <div className="flex items-center gap-4 text-[12.5px] text-ink-soft">
      <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES.approved }} />Approved</span>
      <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES.declined }} />Declined</span>
    </div>
  );
  return (
    <Panel title="Decisions by month" actions={<>{legend}<Button variant="ghost" onClick={() => setTable(!table)} aria-pressed={table}><Table2 className="h-4 w-4" />{table ? "Chart" : "Table"}</Button></>}>
      {months.length === 0 ? <Empty title="No decisions in this period" /> : table ? (
        <table className="w-full text-[13px] [font-variant-numeric:tabular-nums]">
          <thead className="text-left text-[12px] text-ink-soft"><tr><th className="pb-2 font-medium">Month</th><th className="pb-2 text-right font-medium">Approved</th><th className="pb-2 text-right font-medium">Declined</th><th className="pb-2 text-right font-medium">Approved amount</th><th className="pb-2 text-right font-medium">Disbursed</th></tr></thead>
          <tbody>{months.map((m) => <tr key={m.month} className="border-t border-line/70"><td className="py-1.5">{monthLabel(m.month)}</td><td className="text-right">{m.approved}</td><td className="text-right">{m.declined}</td><td className="text-right">{money(m.approved_amount, currency, 0)}</td><td className="text-right">{money(m.disbursed_amount, currency, 0)}</td></tr>)}</tbody>
        </table>
      ) : (
        <div ref={wrap} className="relative" onPointerLeave={() => setHover(null)}>
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Approved and declined applications by month">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={L} x2={W} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
                <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize={11} fill="#4a5878" className="[font-variant-numeric:tabular-nums]">{compact(t)}</text>
              </g>
            ))}
            {months.map((m, i) => {
              const cx = L + band * i + band / 2;
              const active = hover?.i === i;
              return (
                <g key={m.month} tabIndex={0} role="img" aria-label={`${monthLabel(m.month)}: ${m.approved} approved, ${m.declined} declined`}
                  onPointerMove={(e) => show(i, e)} onFocus={(e) => show(i, e)} onBlur={() => setHover(null)} className="cursor-default outline-none">
                  <rect x={L + band * i} y={T} width={band} height={H - T - B} fill={active ? "#f4f5f7" : "transparent"} />
                  <path d={colPath(cx - bw - 1, y(m.approved), bw, y(0) - y(m.approved))} fill={SERIES.approved} />
                  <path d={colPath(cx + 1, y(m.declined), bw, y(0) - y(m.declined))} fill={SERIES.declined} />
                  <text x={cx} y={H - 8} textAnchor="middle" fontSize={11} fill="#4a5878">{monthLabel(m.month)}</text>
                </g>
              );
            })}
            <line x1={L} x2={W} y1={y(0)} y2={y(0)} stroke="#c5ccd8" strokeWidth={1} />
          </svg>
          <Tooltip at={hover}>
            {hover && <>
              <div className="mb-1 font-medium">{monthLabel(months[hover.i].month)}</div>
              <TipRow color={SERIES.approved} label="Approved" value={String(months[hover.i].approved)} />
              <TipRow color={SERIES.declined} label="Declined" value={String(months[hover.i].declined)} />
              <TipRow label="Approved amount" value={money(months[hover.i].approved_amount, currency, 0)} />
              <TipRow label="Disbursed" value={money(months[hover.i].disbursed_amount, currency, 0)} />
            </>}
          </Tooltip>
        </div>
      )}
    </Panel>
  );
}

function ArrearsChart({ buckets, currency, onPick }: { buckets: any[]; currency: string; onPick: (b: string) => void }) {
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const max = Math.max(1, ...buckets.map((b) => b.count));
  const ramp = (i: number) => ARREARS_RAMP[Math.min(ARREARS_RAMP.length - 1, Math.round((i * (ARREARS_RAMP.length - 1)) / Math.max(1, buckets.length - 1)))];
  const total = buckets.reduce((s, b) => s + b.count, 0);
  return (
    <div ref={wrap} className="relative" onPointerLeave={() => setHover(null)}>
      {total === 0 ? <p className="py-6 text-center text-ink-soft">No loan in this selection is past due.</p> : (
        <ol className="space-y-2.5">
          {buckets.map((b, i) => (
            <li key={b.bucket}>
              <button className="grid w-full grid-cols-[92px_1fr] items-center gap-3 rounded text-left" aria-label={`${b.bucket}: ${b.count} loans, ${money(b.overdue, currency, 0)} overdue. Show these loans`}
                onClick={() => onPick(b.bucket)}
                onPointerMove={(e) => { const box = wrap.current!.getBoundingClientRect(); setHover({ i, x: e.clientX - box.left, y: (e.currentTarget as HTMLElement).getBoundingClientRect().top - box.top }); }}
                onFocus={(e) => { const box = wrap.current!.getBoundingClientRect(); const t = e.currentTarget.getBoundingClientRect(); setHover({ i, x: t.left - box.left + 160, y: t.top - box.top }); }}
                onBlur={() => setHover(null)}>
                <span className="text-[13px] text-ink-soft">{b.bucket}</span>
                <span className="flex items-center gap-2">
                  <span className="block h-4 flex-1" aria-hidden>
                    {b.count > 0 && <span className="block h-4 rounded-r-[4px]" style={{ width: `${(b.count / max) * 100}%`, maxWidth: "100%", background: ramp(i) }} />}
                  </span>
                  <span className="w-8 text-right text-[13px] font-semibold [font-variant-numeric:tabular-nums]">{b.count}</span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
      <Tooltip at={hover}>
        {hover && <>
          <div className="mb-1 font-medium">{buckets[hover.i].bucket} past due</div>
          <TipRow label="Loans" value={String(buckets[hover.i].count)} />
          <TipRow label="Overdue" value={money(buckets[hover.i].overdue, currency, 0)} />
          <TipRow label="Outstanding" value={money(buckets[hover.i].outstanding, currency, 0)} />
        </>}
      </Tooltip>
    </div>
  );
}

// --------------------------------------------------------------- tables ---

type Col = { key: string; label: string; right?: boolean; render?: (r: any) => ReactNode };

function ReportTable({ rows, cols, empty }: { rows: any[]; cols: Col[]; empty: string }) {
  const nav = useNavigate();
  if (!rows.length) return <div className="p-5"><Empty title={empty}>Widen the period or clear the product and branch filters.</Empty></div>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px]">
        <thead className="border-b border-line bg-paper/60 text-[12px] text-ink-soft">
          <tr>{cols.map((c) => <th key={c.key} className={`whitespace-nowrap px-3 py-2.5 font-medium first:pl-5 last:pr-5 ${c.right ? "text-right" : ""}`}>{c.label}</th>)}</tr>
        </thead>
        <tbody className="[font-variant-numeric:tabular-nums]">
          {rows.map((r, i) => (
            <tr key={`${r.id}-${r.exception_id ?? i}`} onClick={() => nav(`/applications/${r.id}`)} className="cursor-pointer border-b border-line/70 align-top last:border-0 hover:bg-paper/70">
              {cols.map((c) => <td key={c.key} className={`px-3 py-2.5 first:pl-5 last:pr-5 ${c.right ? "text-right whitespace-nowrap" : ""}`}>{c.render ? c.render(r) : r[c.key] ?? "—"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const ref: Col = { key: "reference", label: "Application", render: (r) => <><Link to={`/applications/${r.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold hover:text-seal">{r.reference}</Link><div className="text-[12px] text-ink-soft">{r.product_code}</div></> };
const customer: Col = { key: "customer_name", label: "Customer", render: (r) => <>{r.customer_name}<div className="text-[12px] text-ink-soft">{r.branch || "—"}</div></> };

const REPORTS: Record<string, { cols: Col[]; empty: string; note?: string }> = {
  approved: {
    empty: "No approvals in this period",
    cols: [ref, customer,
      { key: "approved_amount", label: "Approved", right: true, render: (r) => <>{money(r.approved_amount, r.currency, 0)}<div className="text-[12px] text-ink-soft">{r.tenor_months} months at {r.interest_rate}%</div></> },
      { key: "approved_by", label: "Approved by", render: (r) => <>{r.approved_by}<div className="text-[12px] text-ink-soft">{date(r.decided_at)}</div></> },
      { key: "exceptions", label: "Exceptions", right: true, render: (r) => (r.exceptions ? <Badge tone="caution">{r.exceptions}</Badge> : "0") },
      { key: "hours_to_decision", label: "Time to decision", right: true, render: (r) => hours(r.hours_to_decision) },
      { key: "status_label", label: "Now", render: (r) => <Badge tone={STATUS_TONE[r.status]}>{r.status_label}</Badge> },
      { key: "disbursed_amount", label: "Disbursed", right: true, render: (r) => (r.disbursed_amount != null ? <>{money(r.disbursed_amount, r.currency, 0)}<div className="text-[12px] text-ink-soft">{r.loan_account_number}</div></> : "—") }],
  },
  declined: {
    empty: "No declines in this period",
    cols: [ref, customer,
      { key: "requested_amount", label: "Requested", right: true, render: (r) => money(r.requested_amount, r.currency, 0) },
      { key: "declined_by", label: "Declined by", render: (r) => <>{r.declined_by}<div className="text-[12px] text-ink-soft">{date(r.decided_at)}</div></> },
      { key: "reason", label: "Reason", render: (r) => <div className="max-w-[46ch]">{r.reason || "—"}{r.policy_breaches && <div className="mt-0.5 text-[12px] text-ink-soft">Breaches: {r.policy_breaches}</div>}</div> },
      { key: "analyst_recommendation", label: "Analyst / AI", render: (r) => <div className="flex flex-wrap gap-1">{r.analyst_recommendation ? <Badge tone={REC_TONE[r.analyst_recommendation]}>{humanize(r.analyst_recommendation)}</Badge> : "—"}{r.ai_recommendation && <Badge tone="brass">AI: {humanize(r.ai_recommendation)}</Badge>}</div> },
      { key: "hours_to_decision", label: "Time to decision", right: true, render: (r) => hours(r.hours_to_decision) }],
  },
  "past-due": {
    empty: "No past-due loans",
    cols: [ref, customer,
      { key: "loan_account_number", label: "Loan account", render: (r) => <>{r.loan_account_number}<div className="text-[12px] text-ink-soft">Disbursed {date(r.executed_at)}</div></> },
      { key: "days_past_due", label: "Days past due", right: true, render: (r) => <span className="font-semibold">{r.days_past_due}</span> },
      { key: "bucket", label: "Bucket" },
      { key: "overdue_amount", label: "Overdue", right: true, render: (r) => <>{money(r.overdue_amount, r.currency, 0)}<div className="text-[12px] text-ink-soft">{r.installments_overdue} installment{r.installments_overdue === 1 ? "" : "s"}</div></> },
      { key: "outstanding_balance", label: "Outstanding", right: true, render: (r) => money(r.outstanding_balance, r.currency, 0) },
      { key: "originator", label: "Originated by" },
      { key: "exceptions", label: "Exceptions at approval", right: true, render: (r) => (r.exceptions ? <Badge tone="caution">{r.exceptions}</Badge> : "0") }],
  },
  delayed: {
    empty: "Nothing is past its service level",
    cols: [ref, customer,
      { key: "stage", label: "Stage", render: (r) => <Badge tone={STATUS_TONE[r.status]}>{r.stage}</Badge> },
      { key: "owner", label: "With" },
      { key: "hours_in_stage", label: "In stage", right: true, render: (r) => <>{hours(r.hours_in_stage)}<div className="text-[12px] text-ink-soft">since {dateTime(r.stage_entered_at)}</div></> },
      { key: "sla_hours", label: "Service level", right: true, render: (r) => hours(r.sla_hours) },
      { key: "hours_over_sla", label: "Over by", right: true, render: (r) => <span className="font-semibold text-breach">{hours(r.hours_over_sla)}</span> },
      { key: "return_count", label: "Returns", right: true }],
  },
  exceptions: {
    empty: "No exceptions requested in this period",
    cols: [ref, customer,
      { key: "title", label: "Exception", render: (r) => <div className="max-w-[40ch]">{r.title}<div className="text-[12px] text-ink-soft">{humanize(r.category)}{r.actual_value ? `: ${r.actual_value} against ${r.policy_requirement}` : ""}</div></div> },
      { key: "exception_status", label: "Status", render: (r) => <Badge tone={{ PENDING: "caution", APPROVED: "pass", REJECTED: "breach" }[r.exception_status as string] as any || "neutral"}>{humanize(r.exception_status)}</Badge> },
      { key: "requested_by", label: "Requested", render: (r) => <>{r.requested_by}<div className="text-[12px] text-ink-soft">{date(r.requested_at)}</div></> },
      { key: "decided_by", label: "Decided", render: (r) => (r.decided_by ? <>{r.decided_by}<div className="text-[12px] text-ink-soft">{date(r.decided_at)}</div></> : "—") },
      { key: "hours_to_decision", label: "Time to decide", right: true, render: (r) => hours(r.hours_to_decision) }],
  },
};

// ----------------------------------------------------------------- page ---

function Kpi({ label, value, sub, to }: { label: string; value: ReactNode; sub?: ReactNode; to?: () => void }) {
  const body = <>
    <dt className="text-[12.5px] text-ink-soft">{label}</dt>
    <dd className="mt-1 text-[24px] font-semibold tracking-tight">{value}</dd>
    {sub && <dd className="text-[12px] text-ink-soft">{sub}</dd>}
  </>;
  return to ? <button onClick={to} className="bg-white px-5 py-4 text-left hover:bg-paper/60">{body}</button> : <div className="bg-white px-5 py-4">{body}</div>;
}

function Breakdown({ title, rows, currency, showName }: { title: string; rows: any[]; currency: string; showName?: boolean }) {
  return (
    <Panel title={title} flush>
      {!rows.length ? <p className="p-5 text-ink-soft">No decisions or disbursements in this period.</p> : (
        <table className="w-full text-[13px] [font-variant-numeric:tabular-nums]">
          <thead className="border-b border-line bg-paper/60 text-left text-[12px] text-ink-soft"><tr>
            <th className="px-5 py-2 font-medium">{showName ? "Product" : "Branch"}</th><th className="px-3 py-2 text-right font-medium">Approved</th><th className="px-3 py-2 text-right font-medium">Declined</th><th className="px-3 py-2 text-right font-medium">Approval rate</th><th className="px-5 py-2 text-right font-medium">Disbursed</th>
          </tr></thead>
          <tbody>{rows.map((g) => (
            <tr key={g.key} className="border-b border-line/70 last:border-0">
              <td className="px-5 py-2">{showName ? <>{g.name || g.key}<div className="text-[12px] text-ink-soft">{g.key}</div></> : g.key}</td>
              <td className="px-3 py-2 text-right">{g.approved}<div className="text-[12px] text-ink-soft">{money(g.approved_amount, undefined, 0)}</div></td>
              <td className="px-3 py-2 text-right">{g.declined}</td>
              <td className="px-3 py-2 text-right">{g.approval_rate == null ? "—" : `${g.approval_rate}%`}</td>
              <td className="px-5 py-2 text-right">{money(g.disbursed_amount, currency, 0)}<div className="text-[12px] text-ink-soft">{g.executed} loan{g.executed === 1 ? "" : "s"}</div></td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </Panel>
  );
}

export default function Reports() {
  const { has } = useAuth();
  const [params, setParams] = useSearchParams();
  const tab = params.get("report") || "overview";
  const setTab = (t: string) => setParams((p) => { p.set("report", t); if (t !== "past-due") p.delete("bucket"); return p; });
  const bucket = params.get("bucket") || "";
  const [f, setF] = useState<Filters>(() => { const [a, b] = presetRange("12m"); return { preset: "12m", date_from: a, date_to: b, product_code: "", branch: "" }; });
  const [opts, setOpts] = useState<any>({ products: [], branches: [], dpd_buckets: [] });
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { api("/reports/options").then(setOpts).catch(() => {}); }, []);
  const path = useMemo(() => (tab === "overview" ? `/reports/summary${query(f)}` : `/reports/${tab}${query(f, { bucket: tab === "past-due" ? bucket : "" })}`), [tab, f, bucket]);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    api(path).then((d) => alive && (setData({ tab, ...d }), setError(null))).catch((e) => alive && setError(e.message)).finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [path, tick]);
  const sync = data?.performance_sync;
  useEffect(() => { if (sync?.status !== "RUNNING") return; const t = setTimeout(() => setTick((x) => x + 1), 2500); return () => clearTimeout(t); }, [sync?.status, sync?.started_at, tick]);

  const setPreset = (preset: string) => { if (preset === "custom") return setF({ ...f, preset }); const [a, b] = presetRange(preset); setF({ ...f, preset, date_from: a, date_to: b }); };
  const exportCsv = async () => {
    try { await openFile(`/reports/${tab}${query(f, { bucket: tab === "past-due" ? bucket : "", format: "csv" })}`, `credexis-${tab}-${iso(new Date())}.csv`); }
    catch (e: any) { toast(e.message, "breach"); }
  };
  const refresh = async () => { try { await api("/reports/past-due/refresh", { method: "POST" }); toast("Refreshing repayment status from core banking"); setTick((x) => x + 1); } catch (e: any) { toast(e.message, "breach"); } };

  const current = data && data.tab === tab ? data : null;
  const cur = current?.currency || "";
  const k = current?.kpis;
  const periodLabel = f.preset === "all" ? "all time" : PRESETS.find((p) => p.value === f.preset)?.label.toLowerCase() || "the period";
  const tabs = [
    { key: "overview", label: "Overview" }, { key: "approved", label: "Approved" }, { key: "declined", label: "Declined" },
    { key: "past-due", label: "Past due" }, { key: "delayed", label: "Delayed in process" }, { key: "exceptions", label: "Exceptions" },
  ];
  const syncLine = sync && (
    <span className="text-[12.5px] text-ink-soft">
      {sync.status === "RUNNING" ? "Updating repayment status from core banking…" : sync.status === "FAILED" ? <span className="text-breach">Core banking refresh failed: {sync.error}</span> : sync.finished_at ? `Repayment status from core banking, updated ${ago(sync.finished_at)}` : "Repayment status not loaded yet"}
    </span>
  );

  return (
    <>
      <PageHeader title="Reports" subtitle="Approvals, declines, late loans, process delays and policy exceptions. Every list exports to CSV."
        actions={tab !== "overview" && <Button variant="secondary" onClick={exportCsv}><Download className="h-4 w-4" />Export CSV</Button>} />

      <div className="mb-5 flex flex-wrap items-end gap-3">
        <Select aria-label="Period" className="!w-44" value={f.preset} onChange={(e) => setPreset(e.target.value)} options={PRESETS} />
        {f.preset === "custom" && <>
          <Input aria-label="From" type="date" className="!w-40" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
          <Input aria-label="To" type="date" className="!w-40" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        </>}
        <Select aria-label="Product" className="!w-44" value={f.product_code} onChange={(e) => setF({ ...f, product_code: e.target.value })} options={opts.products} placeholder="All products" />
        <Select aria-label="Branch" className="!w-44" value={f.branch} onChange={(e) => setF({ ...f, branch: e.target.value })} options={opts.branches.map((b: string) => ({ value: b, label: b }))} placeholder="All branches" />
        {tab === "past-due" && <Select aria-label="Days past due" className="!w-40" value={bucket} onChange={(e) => setParams((p) => { e.target.value ? p.set("bucket", e.target.value) : p.delete("bucket"); return p; })} options={opts.dpd_buckets.map((b: string) => ({ value: b, label: b }))} placeholder="Any days past due" />}
      </div>

      <Tabs tabs={tabs} active={tab} onChange={setTab} />
      <div className={`mt-5 transition-opacity ${loading && current ? "opacity-60" : ""}`}>
        {error && <Alert>{error}</Alert>}
        {!current && !error && <Spinner />}

        {current && tab === "overview" && k && (
          <div className="space-y-5">
            <dl className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 xl:grid-cols-4">
              <Kpi label="Approved" value={k.approved.toLocaleString("en-US")} sub={`${money(k.approved_amount, cur, 0)} in ${periodLabel}`} to={() => setTab("approved")} />
              <Kpi label="Declined" value={k.declined.toLocaleString("en-US")} sub={k.approval_rate == null ? "no decisions yet" : `${k.approval_rate}% approval rate`} to={() => setTab("declined")} />
              <Kpi label="Disbursed" value={money(k.disbursed_amount, undefined, 0)} sub={`${k.executed} loan${k.executed === 1 ? "" : "s"}, ${cur}`} />
              <Kpi label="Submission to decision" value={hours(k.avg_hours_to_decision)} sub={`decision to disbursement ${hours(k.avg_hours_to_disbursement)}`} />
              <Kpi label="Past due" value={k.past_due.toLocaleString("en-US")} sub={k.loans_on_book ? `${k.past_due_rate}% of ${k.loans_on_book} loans, ${k.par_rate ?? 0}% of balance` : "no loans disbursed"} to={() => setTab("past-due")} />
              <Kpi label="Delayed in process" value={k.delayed.toLocaleString("en-US")} sub={`of ${k.in_pipeline} applications in progress`} to={() => setTab("delayed")} />
              <Kpi label="Exceptions requested" value={k.exceptions_requested.toLocaleString("en-US")} sub={`${k.exceptions_approved} approved, ${k.exceptions_rejected} rejected`} to={() => setTab("exceptions")} />
              <Kpi label="Exceptions awaiting decision" value={k.exceptions_pending.toLocaleString("en-US")} sub="with the exception authority" to={() => setTab("exceptions")} />
            </dl>
            <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
              <DecisionsChart months={current.monthly} currency={cur} />
              <Panel title="Loans past due" actions={has("ADMIN", "HEAD_OF_CREDIT", "CHIEF_CREDIT_OFFICER", "OPERATIONS") && <Button variant="ghost" onClick={refresh} disabled={sync?.status === "RUNNING"}><RefreshCw className={`h-4 w-4 ${sync?.status === "RUNNING" ? "animate-spin" : ""}`} />Refresh</Button>}>
                <p className="mb-4 text-[12.5px] text-ink-soft">Loans disbursed in {periodLabel}, by days past due. Select a band to list the loans.</p>
                <ArrearsChart buckets={current.arrears_buckets} currency={cur} onPick={(b) => setParams((p) => { p.set("report", "past-due"); p.set("bucket", b); return p; })} />
                <div className="mt-4 border-t border-line pt-3">{syncLine}</div>
              </Panel>
            </div>
            <div className="grid gap-5 xl:grid-cols-2">
              <Breakdown title="By product" rows={current.by_product} currency={cur} showName />
              <Breakdown title="By branch" rows={current.by_branch} currency={cur} />
            </div>
          </div>
        )}

        {current && tab !== "overview" && (
          <div className="space-y-3">
            {tab === "past-due" && (
              <div className="flex flex-wrap items-center justify-between gap-3">
                {syncLine}
                {has("ADMIN", "HEAD_OF_CREDIT", "CHIEF_CREDIT_OFFICER", "OPERATIONS") && <Button variant="secondary" onClick={refresh} disabled={sync?.status === "RUNNING"}><RefreshCw className={`h-4 w-4 ${sync?.status === "RUNNING" ? "animate-spin" : ""}`} />Refresh from core banking</Button>}
              </div>
            )}
            {tab === "delayed" && <p className="text-[12.5px] text-ink-soft">Applications in progress now that have stayed at their stage longer than the service level set in System settings. The period filter does not apply.</p>}
            <div className="rounded-lg border border-line bg-white">
              <div className="flex items-center justify-between border-b border-line px-5 py-2.5 text-[12.5px] text-ink-soft">
                <span>{current.count.toLocaleString("en-US")} {current.count === 1 ? "row" : "rows"}</span>
              </div>
              <ReportTable rows={current.items} cols={REPORTS[tab].cols} empty={REPORTS[tab].empty} />
            </div>
          </div>
        )}
      </div>
    </>
  );
}

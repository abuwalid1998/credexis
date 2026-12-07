import { type ReactNode, useEffect, useState } from "react";
import { Loader2, X } from "lucide-react";

type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "success" | "warning";
const BTN: Record<BtnVariant, string> = {
  primary: "bg-seal text-white hover:bg-seal-dark",
  success: "bg-pass text-white hover:brightness-110",
  danger: "bg-breach text-white hover:brightness-110",
  warning: "bg-white text-caution border border-caution/40 hover:bg-caution-tint",
  secondary: "bg-white text-ink border border-line hover:border-ink-soft/50",
  ghost: "text-ink-soft hover:text-ink hover:bg-ink/5",
};

export function Button({ variant = "primary", busy, className = "", children, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; busy?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || busy}
      className={`inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-[13.5px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${BTN[variant]} ${className}`}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Panel({ title, actions, children, className = "", flush }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={`rounded-lg border border-line bg-white ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
          <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function Field({ label, hint, error, children, className = "" }: { label: string; hint?: string; error?: string; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-[12.5px] font-medium text-ink-soft">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[12px] text-ink-soft/80">{hint}</span>}
      {error && <span className="mt-1 block text-[12px] text-breach">{error}</span>}
    </label>
  );
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`field-input ${props.className || ""}`} />;
}
export function TextArea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea rows={3} {...props} className={`field-input ${props.className || ""}`} />;
}
export function Select({ options, placeholder, ...props }: React.SelectHTMLAttributes<HTMLSelectElement> & { options: (string | { value: string; label: string })[]; placeholder?: string }) {
  return (
    <select {...props} className={`field-input ${props.className || ""}`}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => (typeof o === "string" ? <option key={o} value={o}>{o.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase())}</option> : <option key={o.value} value={o.value}>{o.label}</option>))}
    </select>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className="inline-flex items-center gap-2.5 text-[13.5px]">
      <span className={`relative h-5 w-9 rounded-full transition-colors ${checked ? "bg-seal" : "bg-line"}`}>
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${checked ? "left-[18px]" : "left-0.5"}`} />
      </span>
      {label}
    </button>
  );
}

type Tone = "neutral" | "seal" | "pass" | "breach" | "caution" | "brass" | "ink";
const TONES: Record<Tone, string> = {
  neutral: "bg-paper text-ink-soft border-line",
  seal: "bg-seal-tint text-seal-dark border-seal/20",
  pass: "bg-pass-tint text-pass border-pass/20",
  breach: "bg-breach-tint text-breach border-breach/20",
  caution: "bg-caution-tint text-caution border-caution/25",
  brass: "bg-brass-tint text-[#7a5a14] border-brass/30",
  ink: "bg-ink text-white border-ink",
};
export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[12px] font-medium ${TONES[tone]}`}>{children}</span>;
}

export const STATUS_TONE: Record<string, Tone> = {
  DRAFT: "neutral", SUBMITTED: "brass", PENDING_ASSIGNMENT: "seal", UNDER_ANALYSIS: "seal", PENDING_APPROVAL: "seal",
  RETURNED_FOR_INFO: "caution", CONTRACT_PREPARATION: "pass", PENDING_QC: "seal", QC_RETURNED: "caution",
  PENDING_EXECUTION: "seal", EXECUTED: "ink", REJECTED: "breach", CANCELLED: "neutral",
};
export const RULE_TONE: Record<string, Tone> = { PASS: "pass", FAIL: "breach", NOT_APPLICABLE: "neutral", INSUFFICIENT_DATA: "caution", ERROR: "caution", MANUAL: "caution", WAIVED: "neutral" };
export const REC_TONE: Record<string, Tone> = { APPROVE: "pass", APPROVE_WITH_CONDITIONS: "seal", REFER: "caution", DECLINE: "breach" };

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-ink-soft" role="status">
      <Loader2 className="h-4 w-4 animate-spin" /> {label || "Loading"}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-white/60 px-6 py-10 text-center">
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-ink-soft">{children}</div>}
    </div>
  );
}

export function Alert({ tone = "breach", children }: { tone?: "breach" | "caution" | "pass" | "seal"; children: ReactNode }) {
  const cls = { breach: "bg-breach-tint text-breach border-breach/20", caution: "bg-caution-tint text-caution border-caution/25", pass: "bg-pass-tint text-pass border-pass/20", seal: "bg-seal-tint text-seal-dark border-seal/20" }[tone];
  return <div className={`rounded-md border px-3.5 py-2.5 text-[13.5px] ${cls}`} role="alert">{children}</div>;
}

export function Modal({ open, title, onClose, children, footer, wide }: { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/40 p-4 pt-[8vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} className={`w-full ${wide ? "max-w-3xl" : "max-w-lg"} rounded-lg bg-white shadow-2xl`} onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h3 className="text-[16px] font-semibold">{title}</h3>
          <button onClick={onClose} aria-label="Close" className="rounded p-1 text-ink-soft hover:bg-paper"><X className="h-4 w-4" /></button>
        </header>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

export function Tabs({ tabs, active, onChange }: { tabs: { key: string; label: ReactNode }[]; active: string; onChange: (k: string) => void }) {
  return (
    <nav className="flex gap-1 overflow-x-auto border-b border-line" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={active === t.key} onClick={() => onChange(t.key)}
          className={`-mb-px whitespace-nowrap border-b-2 px-3.5 py-2.5 text-[13.5px] font-medium ${active === t.key ? "border-seal text-ink" : "border-transparent text-ink-soft hover:text-ink"}`}>
          {t.label}
        </button>
      ))}
    </nav>
  );
}

export function KV({ items, cols = 3 }: { items: [string, ReactNode][]; cols?: number }) {
  return (
    <dl className={`grid gap-x-6 gap-y-3.5 ${cols === 2 ? "sm:grid-cols-2" : cols === 4 ? "sm:grid-cols-2 lg:grid-cols-4" : "sm:grid-cols-2 lg:grid-cols-3"}`}>
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-[12.5px] text-ink-soft">{k}</dt>
          <dd className="mt-0.5 font-medium text-ink">{v === null || v === undefined || v === "" ? "—" : v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn().then((d) => alive && (setData(d), setError(null))).catch((e) => alive && setError(e.message)).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, setData, error, loading, reload: () => setTick((t) => t + 1) };
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-ink-soft">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

let toastSetter: ((t: { msg: string; tone: "pass" | "breach" } | null) => void) | null = null;
export function toast(msg: string, tone: "pass" | "breach" = "pass") { toastSetter?.({ msg, tone }); }
export function Toaster() {
  const [t, setT] = useState<{ msg: string; tone: "pass" | "breach" } | null>(null);
  useEffect(() => { toastSetter = setT; return () => { toastSetter = null; }; }, []);
  useEffect(() => { if (t) { const id = setTimeout(() => setT(null), 4500); return () => clearTimeout(id); } }, [t]);
  if (!t) return null;
  return (
    <div role="status" className={`fixed bottom-5 right-5 z-[60] max-w-sm rounded-md px-4 py-3 text-[13.5px] text-white shadow-lg ${t.tone === "pass" ? "bg-ink" : "bg-breach"}`}>{t.msg}</div>
  );
}

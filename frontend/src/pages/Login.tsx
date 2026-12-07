import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Alert, Button, Field, Input } from "../ui";

const JOURNEY: { stage: string; who: string; ai?: string }[] = [
  { stage: "Application submitted", who: "Relationship Manager, Customer Care, Sales", ai: "Credit Overview Agent reads it against your policy" },
  { stage: "Assigned", who: "Head of Credit" },
  { stage: "Credit analysis", who: "Credit Analyst" },
  { stage: "Final approval", who: "Chief Credit Officer", ai: "Contract Agent drafts and fills the contracts" },
  { stage: "Contracts signed", who: "Originator with the customer" },
  { stage: "Quality control", who: "Credit QC", ai: "QC Agent pre-checks every condition" },
  { stage: "Execution", who: "Operations" },
];

const DEMO = [
  ["rm@credexis.local", "Relationship Manager"], ["hoc@credexis.local", "Head of Credit"],
  ["analyst@credexis.local", "Credit Analyst"], ["cco@credexis.local", "Chief Credit Officer"],
  ["qc@credexis.local", "Credit QC"], ["ops@credexis.local", "Operations"], ["admin@credexis.local", "Administrator"],
];

export default function Login() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [brand, setBrand] = useState<{ name: string; demo: boolean } | null>(null);
  useEffect(() => { api("/public/branding").then(setBrand).catch(() => {}); }, []);
  if (user) return <Navigate to="/" replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { await login(email, password); nav("/"); } catch (err: any) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden bg-ink px-14 py-12 text-white lg:flex lg:flex-col">
        <div className="flex items-center gap-3">
          <img src="/credexis-mark-light.svg" alt="" className="h-10 w-10" />
          <span className="text-[24px] font-semibold tracking-tight">Credexis</span>
        </div>
        <h1 className="mt-16 max-w-md text-[34px] font-semibold leading-[1.15] tracking-tight">
          Every retail loan, from first signature to disbursement, on one governed track.
        </h1>
        <ol className="mt-12 max-w-md">
          {JOURNEY.map((j, i) => (
            <li key={j.stage} className="relative flex gap-4 pb-5 last:pb-0">
              {i < JOURNEY.length - 1 && <span className="absolute left-[11px] top-6 h-full w-px bg-white/20" />}
              <span className="relative z-10 mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-white/40 bg-ink text-[11px] font-semibold">{i + 1}</span>
              <div>
                <div className="font-medium">{j.stage}</div>
                <div className="text-[12.5px] text-white/55">{j.who}</div>
                {j.ai && <div className="mt-1 text-[12.5px] text-[#E2BF6C]">{j.ai}</div>}
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <img src="/credexis-mark.svg" alt="" className="h-9 w-9" />
            <span className="text-[22px] font-semibold">Credexis</span>
          </div>
          <h2 className="text-[22px] font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-ink-soft">{brand?.name ? `${brand.name} loan origination` : "Loan origination system"}</p>
          <form onSubmit={submit} className="mt-7 space-y-4">
            {error && <Alert>{error}</Alert>}
            <Field label="Work e-mail"><Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
            <Button type="submit" busy={busy} className="w-full py-2.5">Sign in</Button>
          </form>
          {brand?.demo && (
            <div className="mt-8 rounded-lg border border-line bg-white p-4">
              <div className="mb-2 text-[13px] font-medium">Demo environment</div>
              <p className="mb-3 text-[12.5px] text-ink-soft">Pick a role to fill in its account. Password for staff accounts: Demo@2026 (administrator: ChangeMe!2026).</p>
              <div className="flex flex-wrap gap-1.5">
                {DEMO.map(([e, label]) => (
                  <button key={e} type="button" onClick={() => { setEmail(e); setPassword(e.startsWith("admin") ? "ChangeMe!2026" : "Demo@2026"); }}
                    className="rounded border border-line px-2 py-1 text-[12px] text-ink-soft hover:border-seal hover:text-seal">{label}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
